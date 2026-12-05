#!/usr/bin/env python3
"""LUOT 5 — ENS-SMA-ST: Ensemble 2 phieu SMA20/50 + Supertrend (10,3).

Huong 5 trong hang doi JOURNAL.md: ca hai thanh phan deu hop le
(SMA20/50 cua bai bao + Supertrend chi dung ATR, nhu solo lab).

Luat (long-only):
- Vao: nen dau tien ma CA HAI dieu kien cung dung — tuc la nen ma
  dieu kien thu hai trong hai dieu kien chuyen sang dung:
  (a) SMA20 cat len SMA50 trong khi Supertrend dang up, hoac
  (b) Supertrend lat len trong khi SMA20 dang tren SMA50.
  Mua o open nen ke tiep.
- Ra: su kien dau tien trong hai: SMA20 cat xuong SMA50, hoac
  Supertrend lat xuong -> ban o open nen ke tiep; hoac het du lieu.
- Sizing co dinh 2%/stop 5% cua solo lab; KHONG stop cung (ca hai
  tin hieu ra deu la co che thoat rieng, nhu Supertrend solo va
  Donchian trong solo lab). KHONG RSI / Bollinger / MACD.
- Quyet dinh o close nen i, khop open nen i+1. Chi bao tinh tren
  toan bo lich su, khong lookahead.

Quy uoc chung cua ban gop: phi 0,1%/chieu; BTC nen 1h gop tu 1m;
co phieu nen ngay; danh muc chia deu 20k/ma.

Kiem chung: (1) bo dieu kien SMA (chi Supertrend) phai khop tuyet
doi solo lab (danh muc +36,20% / 94 lenh / DD -8,75%); (2) chi
SMA (cat len/cat xuong, stop cung) phai khop MA plain ban gop
(danh muc +17,36% / 70 lenh / DD -8,55%).

Chay: python3 research/iter5_ensemble_sma_st.py
Xuat: research/iter5_ensemble_sma_st/{results.json,summary.csv}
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
    merged_ma_plain, metrics_for, sma_series)
from solo_lab import ma_events, simulate_solo, slice_events, supertrend_events  # noqa: E402

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "research", "iter5_ensemble_sma_st")
START_EQUITY = 100_000.0
SYMBOLS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"]
SPLIT_TS = int(datetime(2024, 5, 1, tzinfo=timezone.utc).timestamp())
LABEL = "ENS-SMA-ST"


def slim(m):
    keys = ("total_return_pct", "max_drawdown_pct", "sharpe", "sortino",
            "profit_factor", "trades", "win_rate_pct", "exposure_pct",
            "total_fees_usd")
    return {k: m[k] for k in keys}


def supertrend_direction(bars, atr, period_mult=3.0):
    """Huong Supertrend tai close moi nen (1 = up, -1 = down, None =
    chua xac dinh). Cung vong lap voi solo_lab.supertrend_events —
    chi ghi them huong sau moi nen thay vi chi ghi diem lat."""
    n = len(bars)
    direction = [None] * n
    fub = flb = None
    d = None
    for i in range(n):
        if atr[i] is None:
            continue
        mid = (bars[i][2] + bars[i][3]) / 2.0
        bub = mid + period_mult * atr[i]
        blb = mid - period_mult * atr[i]
        if fub is None:
            fub, flb = bub, blb
            continue
        prev_close = bars[i - 1][4]
        new_fub = bub if (bub < fub or prev_close > fub) else fub
        new_flb = blb if (blb > flb or prev_close < flb) else flb
        c = bars[i][4]
        if d is None:
            d = 1 if c > new_flb else -1
        elif c > fub:
            d = 1
        elif c < flb:
            d = -1
        direction[i] = d
        fub, flb = new_fub, new_flb
    return direction


def ensemble_events(bars, require_sma=True):
    """Su kien vao/ra cua ensemble 2 phieu.

    require_sma=True: vao khi ca hai dong thuan (nen ma dieu kien
    thu hai chuyen sang dung); ra khi mot trong hai dao chieu.
    require_sma=False: chi Supertrend (dung de kiem chung engine
    phai khop solo lab).
    """
    closes = [b[4] for b in bars]
    s20 = sma_series(closes, 20)
    s50 = sma_series(closes, 50)
    st_dir = supertrend_direction(bars, atr_wilder(bars, 10))
    entries, exits = set(), {}
    for i in range(1, len(bars)):
        if st_dir[i] is None:
            continue
        sma_up = (s20[i] is not None and s50[i] is not None
                  and s20[i] > s50[i])
        sma_cross_up = (None not in (s20[i - 1], s50[i - 1], s20[i],
                                     s50[i])
                        and s20[i - 1] <= s50[i - 1] and s20[i] > s50[i])
        sma_cross_down = (None not in (s20[i - 1], s50[i - 1], s20[i],
                                       s50[i])
                          and s20[i - 1] >= s50[i - 1]
                          and s20[i] < s50[i])
        st_flip_up = st_dir[i - 1] is not None and st_dir[i - 1] == -1 \
            and st_dir[i] == 1
        st_flip_down = st_dir[i - 1] is not None and st_dir[i - 1] == 1 \
            and st_dir[i] == -1
        if require_sma:
            if (sma_cross_up and st_dir[i] == 1) \
                    or (st_flip_up and sma_up):
                entries.add(i)
            if sma_cross_down:
                exits[i] = "sma-cross-down"
            elif st_flip_down:
                exits[i] = "supertrend-down"
        else:
            if st_flip_up:
                entries.add(i)
            if st_flip_down:
                exits[i] = "supertrend-down"
    return entries, exits


def main():
    os.makedirs(OUT, exist_ok=True)
    results = {
        "meta": {
            "iteration": 5,
            "candidate": LABEL,
            "desc": "Ensemble 2 phieu: SMA20 cat len SMA50 + Supertrend "
                    "ATR(10)x3 dang up (vao khi ca hai dong thuan — nen "
                    "ma dieu kien thu hai chuyen sang dung; ra khi mot "
                    "trong hai dao chieu). Sizing co dinh 2%/stop 5% cua "
                    "solo lab, khong stop cung. Khong RSI/Bollinger/MACD.",
            "assumptions": {
                "fee_pct_per_side": backtest.FEE_PCT,
                "supertrend_atr_period": 10,
                "supertrend_mult": 3.0,
                "sma_fast": 20,
                "sma_slow": 50,
                "use_hard_stop": False,
                "execution": "signal at close of bar i, fill at open "
                             "of bar i+1; entry = bar where the second "
                             "of the two conditions turns true",
                "long_only": True,
                "btc_timeframe": "1h aggregated from 1m",
                "bars_per_year": {"stocks_daily": 252, "btc_1h": 365 * 24},
                "split_ts": SPLIT_TS,
                "split_note": "Hai nua cua so co phieu cat tai "
                              "2024-05-01 UTC; chi bao tinh tren toan bo "
                              "lich su, von khoi diem lai 100k moi nua.",
            },
            "ma_plain_reference_merged": {},
            "supertrend_solo_reference": {},
        },
        "assets": {},
        "split_window_check": {},
        "verdict_5_conditions": {},
    }
    summary_rows = []

    raw_bars, raw_vols = load_bars_vol(os.path.join(BASE, "data",
                                                    "btc_1m.csv"))
    btc_bars, _ = aggregate_1h(raw_bars, raw_vols)
    btc_bench = (raw_bars[-1][4] - raw_bars[0][4]) / raw_bars[0][4] * 100.0
    stock_data = {}
    for sym in SYMBOLS:
        b, _v = load_bars_vol(os.path.join(BASE, "data", "stocks",
                                           f"{sym}.csv"))
        stock_data[sym] = b
    assets_def = [("BTC", btc_bars, btc_bench, 365 * 24, "1h (gop tu 1m)")]
    for sym in SYMBOLS:
        b = stock_data[sym]
        bench = (b[-1][4] - b[0][4]) / b[0][4] * 100.0
        assets_def.append((sym, b, bench, 252, "1d"))

    for name in ["BTC"] + SYMBOLS + ["PORTFOLIO"]:
        results["meta"]["ma_plain_reference_merged"][name] = \
            merged_ma_plain(name)

    ref_bars = stock_data[SYMBOLS[0]]
    port_bench = round(sum((stock_data[s][-1][4] - stock_data[s][0][4])
                           / stock_data[s][0][4] * 100.0
                           for s in SYMBOLS) / len(SYMBOLS), 2)
    leg_start = START_EQUITY / len(SYMBOLS)

    # ---- KIEM CHUNG 1: chi Supertrend phai khop solo lab
    # (+36,20% / 94 lenh / DD -8,75%).
    verification = {}
    leg_s, leg_t, leg_e = [], [], []
    for sym in SYMBOLS:
        b = stock_data[sym]
        bench = (b[-1][4] - b[0][4]) / b[0][4] * 100.0
        e, x = ensemble_events(b, require_sma=False)
        s, t = simulate_solo(b, e, x, False, START_EQUITY,
                             f"{sym}-ST-CHK")
        m = metrics_for(s, t, b, bench, 252, START_EQUITY)
        verification[sym] = {"lab": slim(m)}
        s2, t2 = simulate_solo(b, e, x, False, leg_start,
                               f"{sym}-ST-CHK")
        leg_s.append(dict(s2))
        leg_t.extend(t2)
        leg_e.append(leg_exposure_pct(t2, b))
    combined = combine_legs(leg_s, leg_start)
    expo = round(sum(leg_e) / len(SYMBOLS), 2)
    m_port = metrics_for(combined, leg_t, ref_bars, port_bench, 252,
                         START_EQUITY, exposure_override=expo)
    verification["PORTFOLIO"] = {"lab": slim(m_port)}
    verification["match_solo_lab"] = (
        m_port["total_return_pct"] == 36.20
        and m_port["trades"] == 94
        and m_port["max_drawdown_pct"] == -8.75)
    results["meta"]["verification_supertrend_only_vs_solo_lab"] = \
        verification
    results["meta"]["supertrend_solo_reference"]["PORTFOLIO"] = slim(m_port)
    print(f"[chk] Supertrend-only: danh muc "
          f"{m_port['total_return_pct']:+.2f}% DD "
          f"{m_port['max_drawdown_pct']:.2f}% Sharpe {m_port['sharpe']} "
          f"PF {m_port['profit_factor']} lenh {m_port['trades']} | "
          f"match solo lab (+36,20% / 94 lenh) = "
          f"{verification['match_solo_lab']}")

    # ---- KIEM CHUNG 2: chi SMA (stop cung) phai khop MA plain ban gop
    # (+17,36% / 70 lenh / DD -8,55%).
    verification_ma = {}
    leg_s, leg_t, leg_e = [], [], []
    for sym in SYMBOLS:
        b = stock_data[sym]
        bench = (b[-1][4] - b[0][4]) / b[0][4] * 100.0
        em, xm = ma_events(b)
        s, t = simulate_solo(b, em, xm, True, START_EQUITY,
                             f"{sym}-MA-CHK")
        m = metrics_for(s, t, b, bench, 252, START_EQUITY)
        verification_ma[sym] = {"lab": slim(m)}
        s2, t2 = simulate_solo(b, em, xm, True, leg_start,
                               f"{sym}-MA-CHK")
        leg_s.append(dict(s2))
        leg_t.extend(t2)
        leg_e.append(leg_exposure_pct(t2, b))
    combined = combine_legs(leg_s, leg_start)
    expo = round(sum(leg_e) / len(SYMBOLS), 2)
    m_port_ma = metrics_for(combined, leg_t, ref_bars, port_bench, 252,
                            START_EQUITY, exposure_override=expo)
    verification_ma["PORTFOLIO"] = {"lab": slim(m_port_ma)}
    verification_ma["match_merged_ma_plain"] = (
        m_port_ma["total_return_pct"] == 17.36
        and m_port_ma["trades"] == 70
        and m_port_ma["max_drawdown_pct"] == -8.55)
    results["meta"]["verification_ma_only_vs_merged"] = verification_ma
    print(f"[chk] MA-only: danh muc {m_port_ma['total_return_pct']:+.2f}% "
          f"DD {m_port_ma['max_drawdown_pct']:.2f}% Sharpe "
          f"{m_port_ma['sharpe']} PF {m_port_ma['profit_factor']} lenh "
          f"{m_port_ma['trades']} | match MA plain (+17,36% / 70 lenh) = "
          f"{verification_ma['match_merged_ma_plain']}")

    # ---- chay ENS-SMA-ST toan cua so
    events_cache = {}
    leg_series, leg_trades, leg_expo = [], [], []
    for name, bars, bench, bpy, tf in assets_def:
        e, x = ensemble_events(bars, require_sma=True)
        events_cache[name] = (e, x)
        s, t = simulate_solo(bars, e, x, False, START_EQUITY,
                             f"{name}-{LABEL}")
        m = metrics_for(s, t, bars, bench, bpy, START_EQUITY)
        results["assets"][name] = {
            "timeframe": tf, "bars": len(bars),
            "from": iso(bars[0][0]), "to": iso(bars[-1][0]),
            "benchmark_pct": round(bench, 2),
            "ma_plain_merged": merged_ma_plain(name),
            "candidate": slim(m),
            "signals_entries": len(e),
            "signals_exits": len(x),
            "exit_reasons": {r: sum(1 for tr in t if tr["reason"] == r)
                             for r in sorted({tr["reason"] for tr in t})},
        }
        summary_rows.append({"asset": name, "candidate": LABEL, **slim(m)})
        print(f"[ens] {name:6s} {m['total_return_pct']:+8.2f}%  DD "
              f"{m['max_drawdown_pct']:7.2f}%  Sharpe {m['sharpe']}  PF "
              f"{m['profit_factor']}  lenh {m['trades']:3d}  win "
              f"{m['win_rate_pct']:5.1f}%  expo {m['exposure_pct']}%  "
              f"vao {len(e)} / ra {len(x)}")
        if name in stock_data:
            s2, t2 = simulate_solo(bars, e, x, False, leg_start,
                                   f"{name}-{LABEL}")
            leg_series.append(dict(s2))
            leg_trades.extend(t2)
            leg_expo.append(leg_exposure_pct(t2, bars))

    combined = combine_legs(leg_series, leg_start)
    expo = round(sum(leg_expo) / len(SYMBOLS), 2)
    m_port = metrics_for(combined, leg_trades, ref_bars, port_bench, 252,
                         START_EQUITY, exposure_override=expo)
    results["assets"]["PORTFOLIO"] = {
        "timeframe": "1d", "bars": len(ref_bars),
        "from": iso(ref_bars[0][0]), "to": iso(ref_bars[-1][0]),
        "benchmark_pct": port_bench,
        "ma_plain_merged": merged_ma_plain("PORTFOLIO"),
        "candidate": slim(m_port),
        "signals_entries": sum(
            results["assets"][s]["signals_entries"] for s in SYMBOLS),
        "signals_exits": sum(
            results["assets"][s]["signals_exits"] for s in SYMBOLS),
        "exit_reasons": {r: sum(1 for tr in leg_trades if tr["reason"] == r)
                         for r in sorted({tr["reason"]
                                          for tr in leg_trades})},
    }
    summary_rows.append({"asset": "PORTFOLIO", "candidate": LABEL,
                         **slim(m_port)})
    print(f"[ens] PORTFOLIO {m_port['total_return_pct']:+.2f}%  DD "
          f"{m_port['max_drawdown_pct']:.2f}%  Sharpe {m_port['sharpe']}  "
          f"PF {m_port['profit_factor']}  lenh {m_port['trades']}")

    # ---- dem so ma thang MA (toan cua so, theo lai/lo)
    win_count = 0
    per_sym = {}
    for sym in SYMBOLS:
        cand = results["assets"][sym]["candidate"]
        ref = results["assets"][sym]["ma_plain_merged"]
        beat = cand["total_return_pct"] > ref["total_return_pct"]
        win_count += beat
        per_sym[sym] = {"candidate_pct": cand["total_return_pct"],
                        "ma_plain_pct": ref["total_return_pct"],
                        "beats_ma": beat}
    results["meta"]["symbols_beating_ma_full_window"] = {
        "count": win_count, "per_symbol": per_sym}
    print(f"[ens] so ma thang MA (toan cua so): {win_count}/5")

    # ---- KIEM CHUNG CHIA DOI CUA SO (danh muc + tung ma)
    halves = {"H1": lambda b: [x for x in b if x[0] < SPLIT_TS],
              "H2": lambda b: [x for x in b if x[0] >= SPLIT_TS]}
    check = {"candidate": LABEL, "halves": {}}
    for hname, pick in halves.items():
        leg_s, leg_t, leg_e = [], [], []
        ma_leg_s, ma_leg_t, ma_leg_e = [], [], []
        per_sym_h = {}
        for sym in SYMBOLS:
            full = stock_data[sym]
            bars_h = pick(full)
            bench_h = (bars_h[-1][4] - bars_h[0][4]) / bars_h[0][4] * 100.0
            e_full, x_full = events_cache[sym]
            e, x = slice_events(full, bars_h, e_full, x_full)
            s, t = simulate_solo(bars_h, e, x, False, START_EQUITY,
                                 f"{sym}-{LABEL}-{hname}")
            m_c = metrics_for(s, t, bars_h, bench_h, 252, START_EQUITY)
            em, xm = ma_events(full)
            em, xm = slice_events(full, bars_h, em, xm)
            s_m, t_m = simulate_solo(bars_h, em, xm, True, START_EQUITY,
                                     f"{sym}-MA-{hname}")
            m_ma = metrics_for(s_m, t_m, bars_h, bench_h, 252,
                               START_EQUITY)
            per_sym_h[sym] = {"candidate": slim(m_c), "ma_lab": slim(m_ma),
                              "buy_and_hold_pct": round(bench_h, 2),
                              "beats_ma": m_c["total_return_pct"]
                              > m_ma["total_return_pct"]}
            s2, t2 = simulate_solo(bars_h, e, x, False, leg_start,
                                   f"{sym}-{LABEL}-{hname}")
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
        m_p_ma = metrics_for(combined_ma, ma_leg_t, pick(ref_bars), bh_h,
                             252, START_EQUITY,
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
        summary_rows.append({"asset": f"PORTFOLIO_{hname}",
                             "candidate": LABEL, **slim(m_p)})
        summary_rows.append({"asset": f"PORTFOLIO_{hname}",
                             "candidate": "MA_LAB", **slim(m_p_ma)})
        print(f"[split] {LABEL} {hname}: ung vien "
              f"{m_p['total_return_pct']:+.2f}% vs MA "
              f"{m_p_ma['total_return_pct']:+.2f}% | thang {n_beat}/5 ma")
    check["beats_ma_both_halves"] = all(
        check["halves"][h]["beats_ma_portfolio"] for h in halves)
    results["split_window_check"][LABEL] = check

    # ---- danh gia 5 dieu kien "vua y"
    ma_port = merged_ma_plain("PORTFOLIO")
    st_solo = results["meta"]["supertrend_solo_reference"]["PORTFOLIO"]
    c1 = (m_port["total_return_pct"] > ma_port["total_return_pct"]
          and m_port["sharpe"] > st_solo["sharpe"])
    c2 = m_port["max_drawdown_pct"] >= -10.0
    c3 = check["beats_ma_both_halves"]
    c4 = win_count >= 3
    c5 = True  # khong RSI/Bollinger/MACD; chi SMA (bai bao) + Supertrend
    verdict = {"1_return_gt_ma_and_sharpe_gt_supertrend": {
                   "pass": c1, "candidate_return_pct":
                   m_port["total_return_pct"],
                   "ma_plain_return_pct": ma_port["total_return_pct"],
                   "candidate_sharpe": m_port["sharpe"],
                   "supertrend_solo_sharpe": st_solo["sharpe"]},
               "2_max_dd_not_worse_than_minus_10pct": {
                   "pass": c2, "candidate_max_dd_pct":
                   m_port["max_drawdown_pct"]},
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
    results["verdict_5_conditions"] = verdict
    print(f"[verdict] {verdict['conditions_met']}/5 — {verdict['verdict']}")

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
    print(f"[ens] -> {OUT}/results.json, summary.csv")


if __name__ == "__main__":
    main()
