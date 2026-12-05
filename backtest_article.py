#!/usr/bin/env python3
"""Backtest TRUNG THUC VOI LOGIC GOC cua bai Topic 4 (Anil Gaddam) — de doi
chieu voi ban Flink da hieu chinh (backtest_stocks.py). Chi chay MA, RSI va
ket hop MA+RSI (Bollinger bai chi co khung rong nen khong co "ban goc").

Logic goc tai hien dung (da kiem chung tu PDF bai goc):
1. DataManager: moi ngay quyet dinh chi lay cua so truot **100 NGAY LICH**
   gan nhat (end = hom nay, start = end - timedelta(days=100)) cua nen ngay;
   chi bao chi tinh tren cac nen nam trong cua so do, KHONG dung toan lich su.
2. MA Crossover: SMA20/SMA50, tin hieu theo SU KIEN CAT tren cua so
   (latest vs previous), confidence co dinh 0.7.
3. RSI theo cong thuc GOC: trung binh truot don gian (rolling mean) cua
   gain/loss chu ky 14 (ban Cutler, KHONG phai Wilder); tin hieu theo
   TRANG THAI nhu bai: RSI < 30 -> BUY, RSI > 70 -> SELL (phat MOI NGAY con
   thoa dieu kien; tang thuc thi xu ly trung).
4. Tang thuc thi nhu bai: BUY chi khi chua co vi the, SELL chi khi dang giu;
   loc confidence theo NHOM >= 0.5 (MA 0.7, RSI 0.65 — nam trong khoang
   0.6-0.7 bai neu; ve thuc chat khong loc duoc gi).
5. Position sizing theo cong thuc GOC: qty = max(1, floor(min(buying_power
   x 2%, 1000 USD) / gia)); KHONG co stop-loss (bai khong co).
6. Phi giu 0.1%/chieu nhu cac ban hien tai de doi chieu cong bang (ghi ro:
   day la gia dinh cua project, khong phai cua bai).

Quy uoc khop lenh giu giong ban da hieu chinh de doi chieu cong bang: tin
hieu o close nen i -> khop o OPEN nen i+1; long-only; 1 vi the/che do; cuoi
du lieu thanh ly o close nen cuoi. (Bot goc chay polling 30 phut tren nen
ngay chua dong — khong tai hien duoc trong backtest nen ngay, va do la mot
diem yeu da ghi trong phan danh gia bai.)

Kem theo PHAN TICH CUA SO 100 NGAY:
- Dem so nen thuc te trong moi cua so 100 ngay lich (min/trung binh/max).
- So sanh tap tin hieu TINH TREN CUA SO vs TINH TREN TOAN LICH SU (cung cong
  thuc) de kiem chung cua so co lam thay doi tin hieu hay khong.

Du lieu: data/stocks/ (AAPL, MSFT, NVDA, AMZN, GOOGL, nen ngay
24/11/2021-24/11/2026, gia da dieu chinh). Chay tung ma (von 100.000 USD/ma)
+ danh muc chia deu von nhu backtest_stocks.py.

Xuat vao output/article/: results_summary.json (gom ca window_analysis),
signals_article.jsonl, equity_<SYM>.csv, equity_PORTFOLIO.csv,
trades_<SYM>_<MODE>.csv.

Chay: python3 backtest_article.py [stocks_dir] [out_dir]
"""
import bisect
import csv
import json
import math
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backtest  # noqa: E402  (load_bars + FEE_PCT)
import backtest_stocks  # noqa: E402  (combine_legs + portfolio_stats)

SYMBOLS = backtest_stocks.SYMBOLS
MODES = ("MA", "RSI", "COMBINED")
TOTAL_EQUITY = 100_000.0
FEE_PCT = backtest.FEE_PCT            # 0.1 %/chieu, giu de doi chieu cong bang
WINDOW_DAYS = 100                     # cua so DataManager cua bai goc
MA_SHORT, MA_LONG, RSI_PERIOD = 20, 50, 14
CONFIDENCE = {"MA": 0.7, "RSI": 0.65}  # bai: MA 0.7, RSI ~0.6-0.7
CONF_THRESHOLD = 0.5
RISK_PCT = 2.0                        # bai: risk_per_trade = 0.02
MAX_POSITION_USD = 1000.0             # bai: max_position_size = 1000.0


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- chi bao
def sma_at(closes, i, w):
    """SMA(w) tai bar i tren day closes (dung i-w+1..i); None neu chua du."""
    if i + 1 < w:
        return None
    return sum(closes[i - w + 1:i + 1]) / w


def rsi_cutler_at(closes, i, period=RSI_PERIOD):
    """RSI Cutler (rolling mean gain/loss) tai bar i; None neu chua du
    period doan tang/gia. Giong code goc: delta -> gain/loss -> rolling mean."""
    if i < period:
        return None
    gains = losses = 0.0
    for k in range(i - period + 1, i + 1):
        d = closes[k] - closes[k - 1]
        if d > 0:
            gains += d
        else:
            losses -= d
    avg_gain, avg_loss = gains / period, losses / period
    if avg_loss == 0.0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def window_start_idx(ts, i):
    """Chi so bar dau tien nam trong cua so 100 ngay lich ket thuc o bar i."""
    return bisect.bisect_left(ts, ts[i] - WINDOW_DAYS * 86400, 0, i + 1)


def gen_signals(bars, windowed):
    """Sinh tin hieu MA + RSI cho tung bar.

    windowed=True  -> logic bai goc: chi bao chi tinh khi cua so 100 ngay
                      lich chua du so nen (SMA50 can >=50 nen trong cua so,
                      SMA50 cua bar truoc can >=51, RSI can >=15).
    windowed=False -> cung cong thuc nhung tinh tren toan bo lich su toi bar i
                      (de doi chieu: cua so co lam khac tin hieu khong).
    Tra ve (signals, window_counts): signals la list dict
    {bar, strategy, side, confidence}; window_counts chi co khi windowed.
    """
    closes = [b[4] for b in bars]
    ts = [b[0] for b in bars]
    signals = []
    window_counts = []
    for i in range(len(bars)):
        if windowed:
            start = window_start_idx(ts, i)
            n_win = i - start + 1
            window_counts.append(n_win)
        else:
            n_win = i + 1  # toan lich su toi bar i

        # --- MA Crossover: su kien cat (latest vs previous) ---
        s_now = sma_at(closes, i, MA_SHORT)
        l_now = sma_at(closes, i, MA_LONG)
        s_prev = sma_at(closes, i - 1, MA_SHORT) if i >= 1 else None
        l_prev = sma_at(closes, i - 1, MA_LONG) if i >= 1 else None
        # Trong che do cua so, gia tri tai bar i chi hop le neu cua so chua
        # du nen; gia tri tai bar i-1 can cua so (ket thuc o i) co >= w+1 nen.
        if n_win < MA_LONG:
            l_now = None
        if n_win < MA_LONG + 1:
            l_prev = None
        if n_win < MA_SHORT:
            s_now = None
        if n_win < MA_SHORT + 1:
            s_prev = None
        if None not in (s_now, l_now, s_prev, l_prev):
            if s_now > l_now and s_prev <= l_prev:
                signals.append({"bar": i, "strategy": "MA", "side": "BUY",
                                "confidence": CONFIDENCE["MA"]})
            elif s_now < l_now and s_prev >= l_prev:
                signals.append({"bar": i, "strategy": "MA", "side": "SELL",
                                "confidence": CONFIDENCE["MA"]})

        # --- RSI Cutler: tin hieu theo TRANG THAI (bai goc) ---
        if n_win >= RSI_PERIOD + 1:
            rsi = rsi_cutler_at(closes, i)
            if rsi is not None:
                if rsi < 30:
                    signals.append({"bar": i, "strategy": "RSI", "side": "BUY",
                                    "confidence": CONFIDENCE["RSI"]})
                elif rsi > 70:
                    signals.append({"bar": i, "strategy": "RSI", "side": "SELL",
                                    "confidence": CONFIDENCE["RSI"]})
    return signals, window_counts


# ---------------------------------------------------------------- thuc thi
def simulate_article(bars, signals, mode, start_equity):
    """Thuc thi nhu bai: BUY chi khi chua co vi the, SELL chi khi dang giu;
    loc confidence theo nhom >= 0.5; sizing goc khong stop-loss.
    signals: list dict co khoa 'bar'. Tra ve (stats, equity_series, trades)."""
    pending = {}
    for s in signals:
        if s["bar"] + 1 < len(bars):
            pending.setdefault(s["bar"] + 1, []).append(s)

    cash = start_equity
    qty = 0.0
    entry_price = entry_ts = None
    entry_strategy = None
    entry_cost = 0.0
    trades = []
    equity_series = []

    def close_position(price, t, reason):
        nonlocal cash, qty, entry_price, entry_ts, entry_strategy, entry_cost
        gross = qty * price
        fee = gross * FEE_PCT / 100.0
        cash += gross - fee
        trades.append({
            "mode": mode, "strategy": entry_strategy,
            "entry_ts": entry_ts, "entry_price": round(entry_price, 2),
            "exit_ts": t, "exit_price": round(price, 2),
            "qty": round(qty, 6), "pnl": round((gross - fee) - entry_cost, 2),
            "reason": reason,
        })
        qty = 0.0
        entry_price = entry_ts = entry_strategy = None
        entry_cost = 0.0

    for j, (t, o, h, l, c) in enumerate(bars):
        todays = pending.get(j, [])
        if todays:
            buys = [s for s in todays if s["side"] == "BUY"]
            sells = [s for s in todays if s["side"] == "SELL"]
            if qty == 0.0 and buys:
                avg_conf = sum(s["confidence"] for s in buys) / len(buys)
                if avg_conf >= CONF_THRESHOLD:
                    # sizing GOC: qty = max(1, floor(min(buying_power*2%,
                    # $1000) / gia)); buying_power = tien mat hien co.
                    budget = min(cash * RISK_PCT / 100.0, MAX_POSITION_USD)
                    q = math.floor(budget / o)
                    if q < 1:
                        q = 1 if o * (1 + FEE_PCT / 100.0) <= cash else 0
                    while q > 0 and q * o * (1 + FEE_PCT / 100.0) > cash:
                        q -= 1
                    if q > 0:
                        gross = q * o
                        fee = gross * FEE_PCT / 100.0
                        cash -= gross + fee
                        entry_cost = gross + fee
                        qty = float(q)
                        entry_price, entry_ts = o, t
                        entry_strategy = "+".join(
                            sorted({s["strategy"] for s in buys}))
            elif qty > 0.0 and sells:
                avg_conf = sum(s["confidence"] for s in sells) / len(sells)
                if avg_conf >= CONF_THRESHOLD:
                    close_position(o, t, "signal-" + "+".join(
                        sorted({s["strategy"] for s in sells})))
        equity_series.append((t, cash + qty * c))

    if qty > 0.0:
        t, _, _, _, c = bars[-1]
        close_position(c, t, "end-of-data")
        equity_series[-1] = (t, cash)

    wins = sum(1 for tr in trades if tr["pnl"] > 0)
    peak = -1.0
    max_dd = 0.0
    for _, eq in equity_series:
        peak = max(peak, eq)
        if peak > 0:
            max_dd = min(max_dd, (eq - peak) / peak * 100.0)
    final = equity_series[-1][1] if equity_series else start_equity
    stats = {
        "mode": mode,
        "final_equity": round(final, 2),
        "total_return_pct": round((final - start_equity) / start_equity * 100.0, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "trades": len(trades),
        "wins": wins,
        "win_rate_pct": round(wins / len(trades) * 100.0, 1) if trades else 0.0,
    }
    return stats, equity_series, trades


# ---------------------------------------------------------------- phan tich
def compare_signal_sets(win_sigs, full_sigs):
    """So sanh tap tin hieu (bar, strategy, side) giua cua so va toan lich su."""
    def key(s):
        return (s["bar"], s["strategy"], s["side"])
    w, f = {key(s) for s in win_sigs}, {key(s) for s in full_sigs}
    matched = len(w & f)
    total = len(w | f)
    return {
        "windowed_signals": len(w),
        "full_history_signals": len(f),
        "matched": matched,
        "windowed_only": len(w - f),
        "full_history_only": len(f - w),
        "agreement_pct": round(matched / total * 100.0, 2) if total else 100.0,
    }


def write_trades(path, trades):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["mode", "strategy", "entry_ts",
                                           "entry_price", "exit_ts",
                                           "exit_price", "qty", "pnl",
                                           "reason"])
        w.writeheader()
        w.writerows(trades)


def write_curve(path, bars_ts, curves):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ts", "date"] + list(MODES))
        for t in bars_ts:
            w.writerow([t, iso(t)] + [round(curves[m][t], 2) for m in MODES])


def main():
    base = os.environ.get("TOPIC4_HOME", os.path.dirname(os.path.abspath(__file__)))
    stocks_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(base, "data", "stocks")
    out_dir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(base, "output", "article")
    os.makedirs(out_dir, exist_ok=True)

    summary = {
        "symbols": {}, "portfolio": {}, "signal_counts": {},
        "window_analysis": {"per_symbol": {}},
        "meta": {
            "mode": "article-faithful",
            "logic": {
                "data_window": "100 ngay LICH truot (DataManager cua bai)",
                "ma": "SMA20/SMA50, su kien cat, confidence 0.7",
                "rsi": "Cutler (rolling mean gain/loss, period 14), theo "
                       "TRANG THAI: <30 BUY, >70 SELL, confidence 0.65",
                "confidence_filter": "trung binh nhom >= 0.5",
                "sizing": "qty = max(1, floor(min(buying_power*2%, $1000)/gia))",
                "stop_loss": None,
                "bollinger": "bo qua — bai chi co khung rong",
            },
            "assumptions": {
                "start_equity_per_symbol_standalone": TOTAL_EQUITY,
                "portfolio": "100k chia deu 5 ma (20k/ma), equity = tong 5 chan",
                "fee_pct_per_side": FEE_PCT,
                "fee_note": "phi 0.1%/chieu la gia dinh cua project de doi "
                            "chieu cong bang, khong phai cua bai goc",
                "execution": "signal at close of bar i, fill at open of bar i+1",
                "long_only": True,
            },
        },
    }
    leg_series = {m: [] for m in MODES}
    leg_trades = {m: [] for m in MODES}
    leg_start = TOTAL_EQUITY / len(SYMBOLS)
    bh_changes = []
    all_window_counts = []
    all_signals_out = []

    for sym in SYMBOLS:
        bars = backtest.load_bars(os.path.join(stocks_dir, f"{sym}.csv"))
        win_sigs, win_counts = gen_signals(bars, windowed=True)
        full_sigs, _ = gen_signals(bars, windowed=False)
        cmp_all = compare_signal_sets(win_sigs, full_sigs)
        cmp_by_strat = {}
        for strat in ("MA", "RSI"):
            cmp_by_strat[strat] = compare_signal_sets(
                [s for s in win_sigs if s["strategy"] == strat],
                [s for s in full_sigs if s["strategy"] == strat])
        wc = {
            "bars_in_100d_window_min": min(win_counts),
            "bars_in_100d_window_mean": round(sum(win_counts) / len(win_counts), 1),
            "bars_in_100d_window_max": max(win_counts),
            "signal_comparison_windowed_vs_full": cmp_all,
            "by_strategy": cmp_by_strat,
        }
        summary["window_analysis"]["per_symbol"][sym] = wc
        all_window_counts.extend(win_counts)

        counts = {st: sum(1 for s in win_sigs if s["strategy"] == st)
                  for st in ("MA", "RSI")}
        summary["signal_counts"][sym] = counts
        for s in win_sigs:
            all_signals_out.append({
                "ts": bars[s["bar"]][0], "date": iso(bars[s["bar"]][0]),
                "symbol": sym, "strategy": s["strategy"], "side": s["side"],
                "confidence": s["confidence"],
                "window_bars": win_counts[s["bar"]],
                "price": bars[s["bar"]][4],
            })
        bh = (bars[-1][4] - bars[0][4]) / bars[0][4] * 100.0
        bh_changes.append(bh)
        print(f"[bt-article] {sym}: {len(bars)} nen, cua so 100 ngay chua "
              f"{wc['bars_in_100d_window_min']}-{wc['bars_in_100d_window_max']} nen "
              f"(TB {wc['bars_in_100d_window_mean']}), tin hieu MA {counts['MA']} / "
              f"RSI {counts['RSI']}, khop cua-so-vs-toan-lich-su "
              f"{cmp_all['agreement_pct']}% ({cmp_all['matched']}/{cmp_all['windowed_signals'] + cmp_all['full_history_only']})")

        mode_sigs = {
            "MA": [s for s in win_sigs if s["strategy"] == "MA"],
            "RSI": [s for s in win_sigs if s["strategy"] == "RSI"],
            "COMBINED": list(win_sigs),
        }
        sym_stats = {}
        curves_100k = {}
        for mode in MODES:
            stats, series, trades = simulate_article(
                bars, mode_sigs[mode], mode, TOTAL_EQUITY)
            sym_stats[mode] = stats
            curves_100k[mode] = dict(series)
            write_trades(os.path.join(out_dir, f"trades_{sym}_{mode}.csv"), trades)
            print(f"[bt-article]   {sym} {mode:9s} lai/lo {stats['total_return_pct']:+7.2f}%  "
                  f"DD {stats['max_drawdown_pct']:6.2f}%  lenh {stats['trades']:3d}  "
                  f"win {stats['win_rate_pct']:5.1f}%")
        write_curve(os.path.join(out_dir, f"equity_{sym}.csv"),
                    [b[0] for b in bars], curves_100k)
        sym_stats["_buy_hold_pct"] = round(bh, 2)
        sym_stats["_bars"] = len(bars)
        sym_stats["_from"] = iso(bars[0][0])
        sym_stats["_to"] = iso(bars[-1][0])
        summary["symbols"][sym] = sym_stats

        for mode in MODES:
            _st, series, trades = simulate_article(
                bars, mode_sigs[mode], mode, leg_start)
            leg_series[mode].append(dict(series))
            leg_trades[mode].extend(trades)

    port_curves = {}
    for mode in MODES:
        combined = backtest_stocks.combine_legs(leg_series[mode], leg_start)
        port_curves[mode] = dict(combined)
        stats = backtest_stocks.portfolio_stats(mode, combined, leg_trades[mode])
        summary["portfolio"][mode] = stats
        print(f"[bt-article] PORTFOLIO {mode:9s} lai/lo {stats['total_return_pct']:+7.2f}%  "
              f"DD {stats['max_drawdown_pct']:6.2f}%  lenh {stats['trades']:3d}  "
              f"win {stats['win_rate_pct']:5.1f}%  equity {stats['final_equity']:,.2f}")
    ref_bars = backtest.load_bars(os.path.join(stocks_dir, f"{SYMBOLS[0]}.csv"))
    write_curve(os.path.join(out_dir, "equity_PORTFOLIO.csv"),
                [b[0] for b in ref_bars], port_curves)
    summary["portfolio"]["_buy_hold_pct_equal_weight"] = round(
        sum(bh_changes) / len(bh_changes), 2)
    summary["window_analysis"]["overall"] = {
        "bars_in_100d_window_min": min(all_window_counts),
        "bars_in_100d_window_mean": round(
            sum(all_window_counts) / len(all_window_counts), 1),
        "bars_in_100d_window_max": max(all_window_counts),
        "decision_days_total": len(all_window_counts),
    }

    with open(os.path.join(out_dir, "signals_article.jsonl"), "w",
              encoding="utf-8") as fh:
        for s in sorted(all_signals_out, key=lambda x: (x["ts"], x["symbol"])):
            fh.write(json.dumps(s, ensure_ascii=False) + "\n")
    with open(os.path.join(out_dir, "results_summary.json"), "w",
              encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2, ensure_ascii=False)
    print(f"[bt-article] -> {out_dir}/results_summary.json, "
          f"signals_article.jsonl, equity_*.csv, trades_*.csv")


if __name__ == "__main__":
    main()
