#!/usr/bin/env python3
"""Module tinh tin hieu DUNG CHUNG cho flink-topic4-merged.

Trich xuat nguyen van thuat toan cua StrategyFunction trong flink_job.py
(job PyFlink cua ban B) thanh ham thuan Python — KHONG doi thuat toan:
- MA Crossover: SMA20 cat len SMA50 = BUY, cat xuong = SELL (chi khi
  da co >= 50 gia dong cua; diff dau tien chi lam moc so sanh).
- RSI(14) Wilder: gieo hat bang trung binh don gian 14 thay doi dau,
  sau do lam muot Wilder (avg*13 + moi)/14; RSI cat len qua 30 = BUY,
  cat xuong qua 70 = SELL (su kien cat nguong).
- Bollinger Bands(20, 2 sigma, do lech chuan mau/population nhu ban
  goc): close cat len tro lai qua dai duoi sau khi da o duoi dai = BUY,
  cat xuong tro lai qua dai tren sau khi da o tren dai = SELL.

Dung boi:
- server/app.py (backend Alpaca — backtest tren web) de tinh tin hieu
  tren bat ky chuoi nen nao keo tu Alpaca.
- Kiem chung tu dong (main cua file nay): chay tren data/btc_1m.csv
  va data/stocks/*.csv roi doi chieu voi output/signals.jsonl +
  output/stocks/signals.jsonl do job Flink that (Java) phat ra —
  phai khop ve (ts, strategy, side).

bars: list tuple (t, open, high, low, close[, volume]) — chi dung
close va ts, giong job goc (job chi doc cot close).
Tra ve: list dict {ts, iso, symbol, strategy, side, price, details}
giong dinh dang signals.jsonl.
"""
import json
import math
import os
import sys
from datetime import datetime, timezone


def _iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def generate_signals(bars, symbol):
    """Sinh tin hieu MA/RSI/BB cho mot ma. bars tang dan theo ts."""
    signals = []

    def emit(ts, strategy, side, price, details):
        signals.append({
            "ts": ts, "iso": _iso(ts), "symbol": symbol,
            "strategy": strategy, "side": side, "price": price,
            "details": details,
        })

    closes = []            # toi da 50 gia gan nhat (nhu ListState cua job)
    prev_diff = None
    # RSI Wilder
    rsi_prev_close = None
    rsi_avg_gain = None
    rsi_avg_loss = None
    rsi_seed_n = 0
    rsi_seed_gain = 0.0
    rsi_seed_loss = 0.0
    rsi_prev = None
    # Bollinger
    bb_prev_below = False
    bb_prev_above = False

    for bar in bars:
        ts, close = bar[0], bar[4]
        closes.append(close)
        if len(closes) > 50:
            closes = closes[-50:]

        # ---------- MA Crossover (SMA20 / SMA50) ----------
        if len(closes) >= 50:
            sma20 = sum(closes[-20:]) / 20.0
            sma50 = sum(closes) / 50.0
            diff = sma20 - sma50
            if prev_diff is not None:
                if prev_diff <= 0 < diff:
                    emit(ts, "MA", "BUY", close,
                         {"sma20": round(sma20, 2), "sma50": round(sma50, 2)})
                elif prev_diff >= 0 > diff:
                    emit(ts, "MA", "SELL", close,
                         {"sma20": round(sma20, 2), "sma50": round(sma50, 2)})
            prev_diff = diff

        # ---------- RSI(14) Wilder, su kien cat nguong ----------
        if rsi_prev_close is not None:
            change = close - rsi_prev_close
            gain = max(change, 0.0)
            loss = max(-change, 0.0)
            if rsi_avg_gain is None:
                rsi_seed_n += 1
                rsi_seed_gain += gain
                rsi_seed_loss += loss
                if rsi_seed_n == 14:
                    rsi_avg_gain = rsi_seed_gain / 14.0
                    rsi_avg_loss = rsi_seed_loss / 14.0
            else:
                rsi_avg_gain = (rsi_avg_gain * 13.0 + gain) / 14.0
                rsi_avg_loss = (rsi_avg_loss * 13.0 + loss) / 14.0
            if rsi_avg_gain is not None:
                if rsi_avg_loss == 0.0:
                    rsi = 100.0
                else:
                    rs = rsi_avg_gain / rsi_avg_loss
                    rsi = 100.0 - 100.0 / (1.0 + rs)
                if rsi_prev is not None:
                    if rsi_prev <= 30.0 < rsi:
                        emit(ts, "RSI", "BUY", close,
                             {"rsi": round(rsi, 2), "prev_rsi": round(rsi_prev, 2)})
                    elif rsi_prev >= 70.0 > rsi:
                        emit(ts, "RSI", "SELL", close,
                             {"rsi": round(rsi, 2), "prev_rsi": round(rsi_prev, 2)})
                rsi_prev = rsi
        rsi_prev_close = close

        # ---------- Bollinger Bands (20, 2 sigma) ----------
        if len(closes) >= 20:
            window = closes[-20:]
            mid = sum(window) / 20.0
            var = sum((x - mid) ** 2 for x in window) / 20.0
            sd = math.sqrt(var)
            upper = mid + 2.0 * sd
            lower = mid - 2.0 * sd
            if bb_prev_below and close >= lower:
                emit(ts, "BB", "BUY", close,
                     {"mid": round(mid, 2), "upper": round(upper, 2),
                      "lower": round(lower, 2)})
            elif bb_prev_above and close <= upper:
                emit(ts, "BB", "SELL", close,
                     {"mid": round(mid, 2), "upper": round(upper, 2),
                      "lower": round(lower, 2)})
            bb_prev_below = close < lower
            bb_prev_above = close > upper

    return signals


def _selftest():
    """Doi chieu voi signals.jsonl do job Flink that phat ra."""
    base = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, base)
    import backtest

    def keyset(sigs):
        return [(s["ts"], s["strategy"], s["side"]) for s in sigs]

    ok = True
    # BTC 1m
    bars = backtest.load_bars(os.path.join(base, "data", "btc_1m.csv"))
    ref = backtest.load_signals(os.path.join(base, "output", "signals.jsonl"))
    mine = generate_signals(bars, "BTC")
    same = keyset(mine) == keyset(ref)
    print(f"[signals] BTC 1m: mine={len(mine)} ref={len(ref)} khop={same}")
    ok = ok and same
    # Stocks (job chay keyBy theo symbol, moi ma mot luong doc lap)
    ref_all = backtest.load_signals(
        os.path.join(base, "output", "stocks", "signals.jsonl"))
    for sym in ("AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"):
        bars_s = backtest.load_bars(
            os.path.join(base, "data", "stocks", f"{sym}.csv"))
        ref_s = [s for s in ref_all if s.get("symbol") == sym]
        mine_s = generate_signals(bars_s, sym)
        same_s = keyset(mine_s) == keyset(ref_s)
        print(f"[signals] {sym}: mine={len(mine_s)} ref={len(ref_s)} khop={same_s}")
        if not same_s:
            ok = False
            for a, b in zip(keyset(mine_s), keyset(ref_s)):
                if a != b:
                    print(f"  lech dau tien: mine={a} ref={b}")
                    break
    print("[signals] SELFTEST", "OK" if ok else "THAT BAI")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(_selftest())
