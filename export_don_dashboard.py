#!/usr/bin/env python3
"""Xuat chien luoc chinh DON-REENTRY-NOWIN vao du lieu dashboard.

backtest_merged.py chi xuat 4 che do MA/RSI/BB/COMBINED. File nay chay
SAU backtest_merged.py (run_all.sh goi theo thu tu nay) va bo sung:

1. Che do "DON" (DON-REENTRY-NOWIN, module don_reentry.py) ngang hang
   cac che do khac trong dashboard/public/data/:
   - metrics.json: assets[X].modes.DON.plain = metrics day du tinh boi
     metrics.compute_metrics (cung bo metrics voi cac che do khac).
     Chi co bien the "plain" — DON dung luat thoat trailing ATR rieng,
     khong ap hang rao guarded/article.
   - equity_<ASSET>.json: series.DON.plain = duong equity (downsample).
   - signals_<ASSET>.json: them tin hieu DON — BUY tai diem vao (pha
     dinh Donchian / vao lai SMA20) va SELL tai diem thoat cua tung
     lenh (trailing ATR / thanh ly cuoi du lieu), co ly do tieng Viet.
   Tai san: BTC (nen 1h gop tu 1m — khung chay cua DON cho BTC,
   bars_per_year 365*24), 5 ma co phieu (nen ngay, 252) va PORTFOLIO
   (chan 20k USD/ma gop bang combine_legs nhu don_reentry.py).
   Von 100k USD/tai san nhu cac che do khac.
2. Nen BTC theo 3 khung hien thi cho chart tuong tac:
   candles_BTC_1h.json / candles_BTC_4h.json / candles_BTC_1d.json
   (gop tu data/btc_1m.csv, kem SMA20/SMA50 + volume). File
   candles_BTC.json cu (4h) giu nguyen.

Kiem chung trong main: PORTFOLIO DON phai tai lap +46,81% / 105 lenh
(so chuan cua don_reentry.py luot 11 vong nghien cuu).

Chay: python3 export_don_dashboard.py  (sau backtest_merged.py)
"""
import json
import os
import sys
from datetime import datetime, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import backtest            # noqa: E402
import don_reentry         # noqa: E402
import metrics             # noqa: E402
from backtest_merged import (  # noqa: E402
    aggregate_bars, downsample, load_bars_vol, sma_series)
from backtest_stocks import combine_legs  # noqa: E402
from new_strategy2 import aggregate_1h, atr_wilder, leg_exposure_pct  # noqa: E402

START_EQUITY = 100_000.0
SYMBOLS = don_reentry.SYMBOLS
DASH_DATA = os.path.join(BASE, "dashboard", "public", "data")
BARS_PER_YEAR = {"BTC": 365 * 24, "stocks": 252}
EXPECTED_PORTFOLIO = {"total_return_pct": 46.81, "trades": 105}


def don_signals(bars, entries, reentry_idx, trades):
    """Tin hieu DON cho dashboard: BUY o diem vao + SELL o diem thoat."""
    out = []
    for i in sorted(entries):
        t, _o, _h, _l, c = bars[i]
        if i in reentry_idx:
            reason = ("Vao lai DON: gia cham SMA20 roi bat len "
                      "(close > SMA20, > gia truoc, > SMA50)")
        else:
            reason = "Vao DON: close pha dinh Donchian 20 nen truoc"
        out.append({"ts": t,
                    "iso": datetime.fromtimestamp(t, timezone.utc)
                    .strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "strategy": "DON", "side": "BUY", "price": c,
                    "reason": reason})
    for tr in trades:
        reason = ("Thoat DON: trailing 3xATR(14) cham"
                  if tr["reason"] == "trailing-atr-exit"
                  else "Thoat DON: thanh ly cuoi du lieu")
        out.append({"ts": tr["exit_ts"],
                    "iso": datetime.fromtimestamp(tr["exit_ts"],
                                                  timezone.utc)
                    .strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "strategy": "DON", "side": "SELL",
                    "price": tr["exit_price"], "reason": reason})
    out.sort(key=lambda s: s["ts"])
    return out


def full_metrics(series, trades, bars, bench_pct, bpy):
    idx = {b[0]: i for i, b in enumerate(bars)}
    return metrics.compute_metrics(series, trades, idx, bench_pct, bpy,
                                   START_EQUITY)


def merge_into_dashboard(asset, metrics_don, series, don_sigs):
    """Ghi che do DON vao metrics.json + equity_<A>.json + signals_<A>.json."""
    mpath = os.path.join(DASH_DATA, "metrics.json")
    with open(mpath, encoding="utf-8") as f:
        all_metrics = json.load(f)
    all_metrics["assets"][asset]["modes"]["DON"] = {"plain": metrics_don}
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump(all_metrics, f, ensure_ascii=False)

    epath = os.path.join(DASH_DATA, f"equity_{asset}.json")
    with open(epath, encoding="utf-8") as f:
        eq = json.load(f)
    eq["series"]["DON"] = {"plain": downsample(series)}
    with open(epath, "w", encoding="utf-8") as f:
        json.dump(eq, f)

    if don_sigs is not None:
        spath = os.path.join(DASH_DATA, f"signals_{asset}.json")
        with open(spath, encoding="utf-8") as f:
            sig = json.load(f)
        kept = [s for s in sig["signals"] if s["strategy"] != "DON"]
        sig["signals"] = sorted(kept + don_sigs, key=lambda s: s["ts"])
        with open(spath, "w", encoding="utf-8") as f:
            json.dump(sig, f)


def main():
    # ---------- tai san don le ----------
    raw_bars, raw_vols = don_reentry.load_bars_vol(
        os.path.join(BASE, "data", "btc_1m.csv"))
    btc_bars, _ = aggregate_1h(raw_bars, raw_vols)
    btc_bench = (raw_bars[-1][4] - raw_bars[0][4]) / raw_bars[0][4] * 100.0

    stock_bars = {}
    for sym in SYMBOLS:
        b, _v = don_reentry.load_bars_vol(
            os.path.join(BASE, "data", "stocks", f"{sym}.csv"))
        stock_bars[sym] = b

    assets_def = [("BTC", btc_bars, btc_bench, BARS_PER_YEAR["BTC"])]
    for sym in SYMBOLS:
        b = stock_bars[sym]
        bench = (b[-1][4] - b[0][4]) / b[0][4] * 100.0
        assets_def.append((sym, b, bench, BARS_PER_YEAR["stocks"]))

    leg_start = START_EQUITY / len(SYMBOLS)
    leg_series, leg_trades, leg_expo = [], [], []
    for name, bars, bench, bpy in assets_def:
        atr = atr_wilder(bars, don_reentry.ATR_PERIOD)
        entries, re_idx, _stats = don_reentry.don_reentry_entries(bars)
        series, trades = don_reentry.simulate_trailing(
            bars, atr, entries, START_EQUITY, f"{name}-DON-EXPORT")
        m = full_metrics(series, trades, bars, bench, bpy)
        merge_into_dashboard(name, m, series,
                             don_signals(bars, entries, re_idx, trades))
        print(f"[don-export] {name:6s} DON plain {m['total_return_pct']:+8.2f}% "
              f"DD {m['max_drawdown_pct']:.2f}% Sharpe {m['sharpe']} "
              f"lenh {m['trades']}")
        if name in stock_bars:
            s2, t2 = don_reentry.simulate_trailing(
                bars, atr, entries, leg_start, f"{name}-DON-EXPORT")
            leg_series.append(dict(s2))
            leg_trades.extend(t2)
            leg_expo.append(leg_exposure_pct(t2, bars))

    # ---------- danh muc ----------
    ref_bars = stock_bars[SYMBOLS[0]]
    port_bench = round(sum((stock_bars[s][-1][4] - stock_bars[s][0][4])
                           / stock_bars[s][0][4] * 100.0
                           for s in SYMBOLS) / len(SYMBOLS), 2)
    combined = combine_legs(leg_series, leg_start)
    idx = {b[0]: i for i, b in enumerate(ref_bars)}
    m_port = metrics.compute_metrics(
        combined, leg_trades, idx, port_bench, BARS_PER_YEAR["stocks"],
        START_EQUITY,
        exposure_override=round(sum(leg_expo) / len(SYMBOLS), 2))
    merge_into_dashboard("PORTFOLIO", m_port, combined, None)
    print(f"[don-export] PORTFOLIO DON plain {m_port['total_return_pct']:+.2f}% "
          f"DD {m_port['max_drawdown_pct']:.2f}% Sharpe {m_port['sharpe']} "
          f"lenh {m_port['trades']}")
    assert m_port["total_return_pct"] == EXPECTED_PORTFOLIO["total_return_pct"] \
        and m_port["trades"] == EXPECTED_PORTFOLIO["trades"], \
        "DON PORTFOLIO lech so chuan +46,81% / 105 lenh cua don_reentry.py!"
    print("[don-export] kiem chung PORTFOLIO == +46,81% / 105 lenh: OK")

    # ---------- nen BTC da khung cho chart tuong tac ----------
    btc_vol_bars = load_bars_vol(os.path.join(BASE, "data", "btc_1m.csv"))
    for tf, bucket in (("1h", 3600), ("4h", 4 * 3600), ("1d", 86400)):
        chart_bars = aggregate_bars(btc_vol_bars, bucket)
        payload = {
            "symbol": "BTC", "timeframe": tf,
            "candles": [[t, o, h, l, c, v] for t, o, h, l, c, v in chart_bars],
            "sma20": sma_series(chart_bars, 20),
            "sma50": sma_series(chart_bars, 50),
        }
        path = os.path.join(DASH_DATA, f"candles_BTC_{tf}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        print(f"[don-export] candles_BTC_{tf}.json: {len(chart_bars)} nen")


if __name__ == "__main__":
    main()
