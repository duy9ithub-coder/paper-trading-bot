#!/usr/bin/env python3
"""LUOT 2 — Kiem tra cao nguyen tham so Supertrend.

Huong 2 trong hang doi JOURNAL.md: (10,3) la tham so mac dinh kinh
dien cua Supertrend solo (danh muc +36,20%, Sharpe 0,88, thang ca
hai nua). Luot nay kiem tra xem do la cao nguyen hay dinh nhon:
chay them (10,2), (10,4), (14,3) bang Y HET engine solo lab
(sizing co dinh 2%/stop 5%, khong stop cung, khop open nen sau,
phi 0,1%/chieu) va danh gia moi bo tham so theo dung 5 dieu kien
"vua y" trong JOURNAL.md (chia doi cua so cat 2024-05-01, dem so
ma thang MA).

Day la kiem tra do ben — khong phai grid-search toi uu (chi 3 bo
tham so lan can mac dinh, chon truoc khi chay, khong leo doi).

KHONG RSI / Bollinger / MACD. Supertrend chi dung ATR.

Chay: python3 research/iter2_supertrend_plateau.py
Xuat: research/iter2_supertrend_plateau/{results.json,summary.csv}
"""
import csv
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import backtest  # noqa: E402
from backtest_stocks import combine_legs  # noqa: E402
from new_strategy2 import (  # noqa: E402
    aggregate_1h, atr_wilder, iso, leg_exposure_pct, load_bars_vol,
    merged_ma_plain, metrics_for)
from solo_lab import ma_events, simulate_solo, slice_events, supertrend_events  # noqa: E402

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "research", "iter2_supertrend_plateau")
START_EQUITY = 100_000.0
SYMBOLS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"]
SPLIT_TS = int(datetime(2024, 5, 1, tzinfo=timezone.utc).timestamp())
# (atr_period, mult) — (10,3) la goc, 3 bo lan can kiem tra cao nguyen.
PARAM_SETS = [(10, 3.0), (10, 2.0), (10, 4.0), (14, 3.0)]


def slim(m):
    keys = ("total_return_pct", "max_drawdown_pct", "sharpe", "sortino",
            "profit_factor", "trades", "win_rate_pct", "exposure_pct",
            "total_fees_usd")
    return {k: m[k] for k in keys}


def label_for(period, mult):
    return f"ST({period},{mult:g})"


def run_param_set(period, mult, stock_data, btc_bars, btc_bench,
                  ref_bars, port_bench, ma_ref):
    """Chay mot bo tham so: toan cua so + chia doi. Tra dict ket qua."""
    label = label_for(period, mult)
    res = {"label": label, "atr_period": period, "multiplier": mult,
           "assets": {}, "split_window_check": {}}
    leg_start = START_EQUITY / len(SYMBOLS)
    leg_series, leg_trades, leg_expo = [], [], []
    events_cache = {}

    for name, bars, bench, bpy, tf in (
            [("BTC", btc_bars, btc_bench, 365 * 24, "1h (gop tu 1m)")]
            + [(s, stock_data[s],
                (stock_data[s][-1][4] - stock_data[s][0][4])
                / stock_data[s][0][4] * 100.0, 252, "1d")
               for s in SYMBOLS]):
        atr = atr_wilder(bars, period)
        e, x = supertrend_events(bars, atr, mult)
        events_cache[name] = (e, x, atr)
        s, t = simulate_solo(bars, e, x, False, START_EQUITY,
                             f"{name}-{label}")
        m = metrics_for(s, t, bars, bench, bpy, START_EQUITY)
        res["assets"][name] = {
            "timeframe": tf, "bars": len(bars),
            "from": iso(bars[0][0]), "to": iso(bars[-1][0]),
            "benchmark_pct": round(bench, 2),
            "ma_plain_merged": merged_ma_plain(name),
            "candidate": slim(m),
            "exit_reasons": {r: sum(1 for tr in t if tr["reason"] == r)
                             for r in sorted({tr["reason"] for tr in t})},
        }
        if name in stock_data:
            s2, t2 = simulate_solo(bars, e, x, False, leg_start,
                                   f"{name}-{label}")
            leg_series.append(dict(s2))
            leg_trades.extend(t2)
            leg_expo.append(leg_exposure_pct(t2, bars))

    combined = combine_legs(leg_series, leg_start)
    expo = round(sum(leg_expo) / len(SYMBOLS), 2)
    m_port = metrics_for(combined, leg_trades, ref_bars, port_bench,
                         252, START_EQUITY, exposure_override=expo)
    res["assets"]["PORTFOLIO"] = {
        "timeframe": "1d", "bars": len(ref_bars),
        "from": iso(ref_bars[0][0]), "to": iso(ref_bars[-1][0]),
        "benchmark_pct": port_bench,
        "ma_plain_merged": merged_ma_plain("PORTFOLIO"),
        "candidate": slim(m_port),
        "exit_reasons": {r: sum(1 for tr in leg_trades if tr["reason"] == r)
                         for r in sorted({tr["reason"]
                                          for tr in leg_trades})},
    }

    # dem so ma thang MA (toan cua so)
    win_count = 0
    per_sym = {}
    for sym in SYMBOLS:
        cand = res["assets"][sym]["candidate"]
        ref = res["assets"][sym]["ma_plain_merged"]
        beat = cand["total_return_pct"] > ref["total_return_pct"]
        win_count += bool(beat)
        per_sym[sym] = {"candidate_pct": cand["total_return_pct"],
                        "ma_plain_pct": ref["total_return_pct"],
                        "beats_ma": beat}
    res["symbols_beating_ma_full_window"] = {"count": win_count,
                                             "per_symbol": per_sym}

    # ---- chia doi cua so
    halves = {"H1": lambda b: [x for x in b if x[0] < SPLIT_TS],
              "H2": lambda b: [x for x in b if x[0] >= SPLIT_TS]}
    check = {"halves": {}}
    for hname, pick in halves.items():
        leg_s, leg_t, leg_e = [], [], []
        ma_leg_s, ma_leg_t, ma_leg_e = [], [], []
        per_sym_h = {}
        for sym in SYMBOLS:
            full = stock_data[sym]
            bars_h = pick(full)
            bench_h = (bars_h[-1][4] - bars_h[0][4]) / bars_h[0][4] * 100.0
            e_full, x_full, atr_full = events_cache[sym]
            e, x = slice_events(full, bars_h, e_full, x_full)
            atr_by_ts = {full[k][0]: atr_full[k]
                         for k in range(len(full))}
            atr_h = [atr_by_ts[b[0]] for b in bars_h]
            s, t = simulate_solo(bars_h, e, x, False, START_EQUITY,
                                 f"{sym}-{label}-{hname}")
            m_c = metrics_for(s, t, bars_h, bench_h, 252, START_EQUITY)
            em, xm = ma_events(full)
            em, xm = slice_events(full, bars_h, em, xm)
            s_m, t_m = simulate_solo(bars_h, em, xm, True, START_EQUITY,
                                     f"{sym}-MA-{hname}")
            m_ma = metrics_for(s_m, t_m, bars_h, bench_h, 252,
                               START_EQUITY)
            per_sym_h[sym] = {"candidate": slim(m_c),
                              "ma_lab": slim(m_ma),
                              "buy_and_hold_pct": round(bench_h, 2),
                              "beats_ma": m_c["total_return_pct"]
                              > m_ma["total_return_pct"]}
            s2, t2 = simulate_solo(bars_h, e, x, False, leg_start,
                                   f"{sym}-{label}-{hname}")
            leg_s.append(dict(s2))
            leg_t.extend(t2)
            leg_e.append(leg_exposure_pct(t2, bars_h))
            s3, t3 = simulate_solo(bars_h, em, xm, True, leg_start,
                                   f"{sym}-MA-{hname}")
            ma_leg_s.append(dict(s3))
            ma_leg_t.extend(t3)
            ma_leg_e.append(leg_exposure_pct(t3, bars_h))
        combined = combine_legs(leg_s, leg_start)
        expo = round(sum(leg_e) / len(SYMBOLS), 2)
        bh_h = round(sum(per_sym_h[s]["buy_and_hold_pct"]
                         for s in SYMBOLS) / len(SYMBOLS), 2)
        m_p = metrics_for(combined, leg_t, pick(ref_bars), bh_h, 252,
                          START_EQUITY, exposure_override=expo)
        combined_ma = combine_legs(ma_leg_s, leg_start)
        ma_expo = round(sum(ma_leg_e) / len(SYMBOLS), 2)
        m_p_ma = metrics_for(combined_ma, ma_leg_t, pick(ref_bars),
                             bh_h, 252, START_EQUITY,
                             exposure_override=ma_expo)
        n_beat = sum(1 for s in SYMBOLS if per_sym_h[s]["beats_ma"])
        check["halves"][hname] = {
            "portfolio_candidate": slim(m_p),
            "portfolio_ma_lab": slim(m_p_ma),
            "buy_and_hold_pct": bh_h,
            "beats_ma_portfolio": m_p["total_return_pct"]
            > m_p_ma["total_return_pct"],
            "symbols_beating_ma": n_beat,
            "per_symbol": per_sym_h,
        }
    check["beats_ma_both_halves"] = all(
        check["halves"][h]["beats_ma_portfolio"] for h in halves)
    res["split_window_check"] = check

    # ---- 5 dieu kien "vua y" (moc: MA plain +17,36% / Supertrend
    # solo (10,3) Sharpe 0,88 — voi chinh (10,3), dieu kien Sharpe
    # la so voi chinh no nen hieu la ">= 0,88" trong phan ket luan).
    ma_port = ma_ref["PORTFOLIO"]
    st_solo_sharpe = 0.88
    c1 = (m_port["total_return_pct"] > ma_port["total_return_pct"]
          and m_port["sharpe"] > st_solo_sharpe)
    c2 = m_port["max_drawdown_pct"] >= -10.0
    c3 = check["beats_ma_both_halves"]
    c4 = win_count >= 3
    c5 = True
    res["verdict_5_conditions"] = {
        "1_return_gt_ma_and_sharpe_gt_supertrend_solo": {
            "pass": c1,
            "candidate_return_pct": m_port["total_return_pct"],
            "ma_plain_return_pct": ma_port["total_return_pct"],
            "candidate_sharpe": m_port["sharpe"],
            "supertrend_solo_sharpe": st_solo_sharpe},
        "2_max_dd_not_worse_than_minus_10pct": {
            "pass": c2,
            "candidate_max_dd_pct": m_port["max_drawdown_pct"]},
        "3_beats_ma_both_halves": {
            "pass": c3,
            "h1": check["halves"]["H1"]["portfolio_candidate"]
            ["total_return_pct"],
            "h1_ma": check["halves"]["H1"]["portfolio_ma_lab"]
            ["total_return_pct"],
            "h2": check["halves"]["H2"]["portfolio_candidate"]
            ["total_return_pct"],
            "h2_ma": check["halves"]["H2"]["portfolio_ma_lab"]
            ["total_return_pct"]},
        "4_beats_ma_at_least_3_of_5_symbols": {
            "pass": c4, "symbols_beating_ma": win_count},
        "5_valid_no_rsi_bb_macd": {"pass": c5},
        "conditions_met": sum([c1, c2, c3, c4, c5]),
        "verdict": "FOUND" if all([c1, c2, c3, c4, c5]) else "NOT_YET"}
    return res


def main():
    os.makedirs(OUT, exist_ok=True)
    raw_bars, raw_vols = load_bars_vol(os.path.join(BASE, "data",
                                                    "btc_1m.csv"))
    btc_bars, _ = aggregate_1h(raw_bars, raw_vols)
    btc_bench = (raw_bars[-1][4] - raw_bars[0][4]) / raw_bars[0][4] * 100.0
    stock_data = {}
    for sym in SYMBOLS:
        b, _v = load_bars_vol(os.path.join(BASE, "data", "stocks",
                                           f"{sym}.csv"))
        stock_data[sym] = b
    ref_bars = stock_data[SYMBOLS[0]]
    port_bench = round(sum((stock_data[s][-1][4] - stock_data[s][0][4])
                           / stock_data[s][0][4] * 100.0
                           for s in SYMBOLS) / len(SYMBOLS), 2)
    ma_ref = {n: merged_ma_plain(n) for n in ["BTC"] + SYMBOLS
              + ["PORTFOLIO"]}

    results = {
        "meta": {
            "iteration": 2,
            "candidate": "ST-PLATEAU",
            "desc": "Kiem tra cao nguyen tham so Supertrend: (10,3) goc "
                    "vs (10,2), (10,4), (14,3) — cung engine solo lab, "
                    "khong leo doi tham so.",
            "assumptions": {
                "fee_pct_per_side": backtest.FEE_PCT,
                "execution": "signal at close of bar i, fill at open "
                             "of bar i+1; sizing co dinh 2%/stop 5%, "
                             "khong stop cung rieng (thoat theo tin "
                             "hieu Supertrend)",
                "long_only": True,
                "btc_timeframe": "1h aggregated from 1m",
                "bars_per_year": {"stocks_daily": 252, "btc_1h": 365 * 24},
                "split_ts": SPLIT_TS,
                "split_note": "Hai nua cua so co phieu cat tai "
                              "2024-05-01 UTC; chi bao tinh tren toan bo "
                              "lich su, von khoi diem lai 100k moi nua.",
            },
            "ma_plain_reference_merged": ma_ref,
        },
        "param_sets": {},
    }
    summary_rows = []

    for period, mult in PARAM_SETS:
        res = run_param_set(period, mult, stock_data, btc_bars,
                            btc_bench, ref_bars, port_bench, ma_ref)
        results["param_sets"][label_for(period, mult)] = res
        p = res["assets"]["PORTFOLIO"]["candidate"]
        v = res["verdict_5_conditions"]
        h1 = res["split_window_check"]["halves"]["H1"]
        h2 = res["split_window_check"]["halves"]["H2"]
        summary_rows.append({"asset": "PORTFOLIO",
                             "candidate": label_for(period, mult), **slim(p)})
        summary_rows.append({"asset": "BTC",
                             "candidate": label_for(period, mult),
                             **slim(res["assets"]["BTC"]["candidate"])})
        for sym in SYMBOLS:
            summary_rows.append({"asset": sym,
                                 "candidate": label_for(period, mult),
                                 **slim(res["assets"][sym]["candidate"])})
        print(f"[{label_for(period, mult)}] danh muc "
              f"{p['total_return_pct']:+.2f}% DD {p['max_drawdown_pct']:.2f}% "
              f"Sharpe {p['sharpe']} PF {p['profit_factor']} lenh "
              f"{p['trades']} | thang MA "
              f"{res['symbols_beating_ma_full_window']['count']}/5 ma | "
              f"H1 {h1['portfolio_candidate']['total_return_pct']:+.2f}% "
              f"vs MA {h1['portfolio_ma_lab']['total_return_pct']:+.2f}% | "
              f"H2 {h2['portfolio_candidate']['total_return_pct']:+.2f}% "
              f"vs MA {h2['portfolio_ma_lab']['total_return_pct']:+.2f}% | "
              f"dat {v['conditions_met']}/5")

    # kiem chung goc (10,3) khop solo lab
    base = results["param_sets"]["ST(10,3)"]["assets"]["PORTFOLIO"]["candidate"]
    results["meta"]["verification_baseline_vs_solo_lab"] = {
        "expected": {"total_return_pct": 36.20,
                     "max_drawdown_pct": -8.75, "sharpe": 0.88,
                     "profit_factor": 2.05, "trades": 94},
        "actual": base,
        "match": (base["total_return_pct"] == 36.20
                  and base["trades"] == 94
                  and base["max_drawdown_pct"] == -8.75)}
    print(f"[chk] goc (10,3) khop solo lab = "
          f"{results['meta']['verification_baseline_vs_solo_lab']['match']}")

    # ket luan cao nguyen: pham vi lai danh muc cua 4 bo tham so
    rets = [results["param_sets"][label_for(p, m)]["assets"]["PORTFOLIO"]
            ["candidate"]["total_return_pct"] for p, m in PARAM_SETS]
    results["meta"]["plateau_conclusion"] = {
        "portfolio_returns_pct": rets,
        "range_pct": round(max(rets) - min(rets), 2),
        "all_beat_ma_plain_pct_17_36": all(r > 17.36 for r in rets),
        "all_beat_ma_both_halves": all(
            results["param_sets"][label_for(p, m)]
            ["split_window_check"]["beats_ma_both_halves"]
            for p, m in PARAM_SETS),
    }
    print(f"[plateau] lai danh muc 4 bo: {rets} | bien do "
          f"{results['meta']['plateau_conclusion']['range_pct']} diem %")

    with open(os.path.join(OUT, "results.json"), "w",
              encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    with open(os.path.join(OUT, "summary.csv"), "w", newline="",
              encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["asset", "candidate",
                                          "total_return_pct",
                                          "max_drawdown_pct", "sharpe",
                                          "sortino", "profit_factor",
                                          "trades", "win_rate_pct",
                                          "exposure_pct", "total_fees_usd"])
        w.writeheader()
        w.writerows(summary_rows)
    print(f"[plateau] -> {OUT}/results.json, summary.csv")


if __name__ == "__main__":
    main()
