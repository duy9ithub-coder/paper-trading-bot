#!/usr/bin/env python3
"""Job PyFlink: 3 chien luoc cua bai Topic 4 (Anil Gaddam) chay tren stream
nen (BTC 1m hoac nen ngay co phieu My tuy CSV dau vao), phat tin hieu su
kien ra signals.jsonl. CSV co them cot symbol o dau thi keyBy theo ma do,
khong co thi mac dinh BTC.

Chien luoc:
- MA Crossover: SMA20 cat len SMA50 = BUY, cat xuong = SELL.
- RSI(14) Wilder: RSI cat len qua 30 = BUY, cat xuong qua 70 = SELL
  (tin hieu theo SU KIEN cat nguong, khong phai theo trang thai).
- Bollinger Bands(20, 2 sigma): close cat len tro lai qua dai duoi = BUY,
  cat xuong tro lai qua dai tren = SELL (hoi quy ve trung binh).

Trang thai nam trong KeyedProcessFunction (ValueState/ListState), khoa = symbol.
Chay: .venv/bin/python flink_job.py [csv_in] [signals_out]
"""
import json
import math
import sys
from datetime import datetime, timezone

from pyflink.common import Types
from pyflink.datastream import StreamExecutionEnvironment
from pyflink.datastream.functions import KeyedProcessFunction, MapFunction, SinkFunction
from pyflink.datastream.state import ListStateDescriptor, ValueStateDescriptor


class ParseCandle(MapFunction):
    """CSV -> (symbol, ts, close). 2 dinh dang:
    - crypto: 't,open,high,low,close,volume'          -> symbol = BTC
    - stocks: 'symbol,t,open,high,low,close,volume'   -> symbol o cot 0
    """

    def map(self, line):
        p = line.split(",")
        try:
            return ("BTC", int(p[0]), float(p[4]))
        except ValueError:
            return (p[0], int(p[1]), float(p[5]))


class StrategyFunction(KeyedProcessFunction):
    """Tinh SMA/RSI/Bollinger bang state, phat tin hieu khi co su kien cat."""

    def open(self, runtime_context):
        self.closes = runtime_context.get_list_state(
            ListStateDescriptor("closes", Types.DOUBLE()))
        self.prev_diff = runtime_context.get_state(
            ValueStateDescriptor("prev_diff", Types.DOUBLE()))
        # RSI Wilder
        self.rsi_prev_close = runtime_context.get_state(
            ValueStateDescriptor("rsi_prev_close", Types.DOUBLE()))
        self.rsi_avg_gain = runtime_context.get_state(
            ValueStateDescriptor("rsi_avg_gain", Types.DOUBLE()))
        self.rsi_avg_loss = runtime_context.get_state(
            ValueStateDescriptor("rsi_avg_loss", Types.DOUBLE()))
        self.rsi_seed_n = runtime_context.get_state(
            ValueStateDescriptor("rsi_seed_n", Types.LONG()))
        self.rsi_seed_gain = runtime_context.get_state(
            ValueStateDescriptor("rsi_seed_gain", Types.DOUBLE()))
        self.rsi_seed_loss = runtime_context.get_state(
            ValueStateDescriptor("rsi_seed_loss", Types.DOUBLE()))
        self.rsi_prev = runtime_context.get_state(
            ValueStateDescriptor("rsi_prev", Types.DOUBLE()))
        # Bollinger: vi tri nen truoc so voi dai
        self.bb_prev_below = runtime_context.get_state(
            ValueStateDescriptor("bb_prev_below", Types.BOOLEAN()))
        self.bb_prev_above = runtime_context.get_state(
            ValueStateDescriptor("bb_prev_above", Types.BOOLEAN()))

    def _emit(self, collector, symbol, ts, strategy, side, price, details):
        rec = {
            "ts": ts,
            "iso": datetime.fromtimestamp(ts, timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"),
            "symbol": symbol,
            "strategy": strategy,
            "side": side,
            "price": price,
            "details": details,
        }
        collector.collect(json.dumps(rec))

    def process_element(self, value, ctx):
        sym, ts, close = value

        closes = list(self.closes.get() or [])
        closes.append(close)
        if len(closes) > 50:
            closes = closes[-50:]
        self.closes.clear()
        self.closes.add_all(closes)

        # ---------- MA Crossover (SMA20 / SMA50) ----------
        if len(closes) >= 50:
            sma20 = sum(closes[-20:]) / 20.0
            sma50 = sum(closes) / 50.0
            diff = sma20 - sma50
            prev = self.prev_diff.value()
            if prev is not None:
                if prev <= 0 < diff:
                    self._emit(ctx, sym, ts, "MA", "BUY", close,
                               {"sma20": round(sma20, 2), "sma50": round(sma50, 2)})
                elif prev >= 0 > diff:
                    self._emit(ctx, sym, ts, "MA", "SELL", close,
                               {"sma20": round(sma20, 2), "sma50": round(sma50, 2)})
            self.prev_diff.update(diff)

        # ---------- RSI(14) Wilder, su kien cat nguong ----------
        prev_close = self.rsi_prev_close.value()
        if prev_close is not None:
            change = close - prev_close
            gain = max(change, 0.0)
            loss = max(-change, 0.0)
            avg_gain = self.rsi_avg_gain.value()
            if avg_gain is None:
                # Giai doan gieo hat: trung binh don gian 14 thay doi dau
                n = (self.rsi_seed_n.value() or 0) + 1
                g = (self.rsi_seed_gain.value() or 0.0) + gain
                l = (self.rsi_seed_loss.value() or 0.0) + loss
                self.rsi_seed_n.update(n)
                self.rsi_seed_gain.update(g)
                self.rsi_seed_loss.update(l)
                if n == 14:
                    self.rsi_avg_gain.update(g / 14.0)
                    self.rsi_avg_loss.update(l / 14.0)
            else:
                # Lam muot Wilder: avg = (avg*13 + hien tai)/14
                self.rsi_avg_gain.update((avg_gain * 13.0 + gain) / 14.0)
                avg_loss = self.rsi_avg_loss.value()
                self.rsi_avg_loss.update((avg_loss * 13.0 + loss) / 14.0)
            avg_gain = self.rsi_avg_gain.value()
            avg_loss = self.rsi_avg_loss.value()
            if avg_gain is not None:
                if avg_loss == 0.0:
                    rsi = 100.0
                else:
                    rs = avg_gain / avg_loss
                    rsi = 100.0 - 100.0 / (1.0 + rs)
                prev_rsi = self.rsi_prev.value()
                if prev_rsi is not None:
                    if prev_rsi <= 30.0 < rsi:
                        self._emit(ctx, sym, ts, "RSI", "BUY", close,
                                   {"rsi": round(rsi, 2), "prev_rsi": round(prev_rsi, 2)})
                    elif prev_rsi >= 70.0 > rsi:
                        self._emit(ctx, sym, ts, "RSI", "SELL", close,
                                   {"rsi": round(rsi, 2), "prev_rsi": round(prev_rsi, 2)})
                self.rsi_prev.update(rsi)
        self.rsi_prev_close.update(close)

        # ---------- Bollinger Bands (20, 2 sigma), hoi quy ve trung binh ----------
        if len(closes) >= 20:
            window = closes[-20:]
            mid = sum(window) / 20.0
            var = sum((x - mid) ** 2 for x in window) / 20.0
            sd = math.sqrt(var)
            upper = mid + 2.0 * sd
            lower = mid - 2.0 * sd
            prev_below = self.bb_prev_below.value() or False
            prev_above = self.bb_prev_above.value() or False
            if prev_below and close >= lower:
                self._emit(ctx, sym, ts, "BB", "BUY", close,
                           {"mid": round(mid, 2), "upper": round(upper, 2),
                            "lower": round(lower, 2)})
            elif prev_above and close <= upper:
                self._emit(ctx, sym, ts, "BB", "SELL", close,
                           {"mid": round(mid, 2), "upper": round(upper, 2),
                            "lower": round(lower, 2)})
            self.bb_prev_below.update(close < lower)
            self.bb_prev_above.update(close > upper)


class JsonlFileSink(SinkFunction):
    """Ghi moi tin hieu thanh 1 dong JSONL (song song = 1 nen thu tu giu nguyen).
    PyFlink 1.19 khong co RichSinkFunction — mo file luoi trong invoke va
    flush tung dong de khong phu thuoc vao close()."""

    def __init__(self, path):
        super().__init__()
        self.path = path
        self._fh = None

    def invoke(self, value, context):
        if self._fh is None:
            self._fh = open(self.path, "w", encoding="utf-8")
        self._fh.write(value + "\n")
        self._fh.flush()


def main():
    import os
    base = os.environ.get("TOPIC4_HOME", "/home/hatch/workspace/flink-topic4")
    csv_in = sys.argv[1] if len(sys.argv) > 1 else os.path.join(base, "data/btc_1m.csv")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(base, "output/signals.jsonl")

    with open(csv_in, encoding="utf-8") as f:
        lines = [ln.strip() for ln in f if ln.strip()]
    header, rows = lines[0], lines[1:]
    assert header.startswith("t,open") or header.startswith("symbol,t,open"), f"header la: {header}"
    print(f"[job] {len(rows)} nen tu {csv_in}", flush=True)

    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(1)
    ds = env.from_collection(collection=rows)
    signals = (
        ds.map(ParseCandle(),
               output_type=Types.TUPLE([Types.STRING(), Types.LONG(), Types.DOUBLE()]))
          .key_by(lambda x: x[0])
          .process(StrategyFunction(), output_type=Types.STRING())
    )
    signals.add_sink(JsonlFileSink(out))
    env.execute("flink-topic4-strategies")
    print(f"[job] xong -> {out}", flush=True)


if __name__ == "__main__":
    main()
