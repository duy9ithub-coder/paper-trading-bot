#!/usr/bin/env python3
"""LUOT 7 — Donchian breakout + loc pha nen cua CEH (DON-SQZ).

Huong 7 trong hang doi JOURNAL.md: chi pha dinh sau pha nen moi vao.

Luat (long-only, tham so mac dinh kinh dien — KHONG tinh chinh):
- Pha nen theo dinh nghia CEH (my_strategy.py): ATR%(t) = ATR(14)/close;
  nguong nen dong = phan vi 25 cua ATR% trong 100 nen gan nhat cua chinh
  tai san do; "da nen" = ATR% < nguong trong it nhat 5 nen lien tiep.
- Vao: close pha len tren dinh cao nhat cua 20 nen truoc (Donchian
  high 20, nhu solo lab) VA mot lan nen da hoan thanh trong 20 nen
  gan nhat (nen dang dien ra cung tinh; qua 20 nen thi het hieu luc).
  Mua o open nen ke tiep.
- Ra: close pha xuong duoi day thap nhat cua 10 nen truoc (Donchian
  low 10, nhu solo lab). Ban o open nen ke tiep.
- Sizing CO DINH 2%/stop 5% nhu Donchian solo lab (simulate_solo,
  use_hard_stop=False — thoat theo Donchian thay stop) de moi chenh
  lech so voi Donchian 20/10 (+18,80%) quy dung ve bo loc nen.
- KHONG RSI / Bollinger / MACD. Donchian + ATR + phan vi la lop chi
  bao ngoai bai nhu da dung o solo lab / SMA-Core v2 / CEH.

Quy uoc chung cua ban gop: phi 0,1%/chieu; BTC nen 1h gop tu 1m;
co phieu nen ngay; danh muc chia deu 20k/ma.

Kiem chung: Donchian 20/10 khong loc phai khop solo lab (+18,80% danh
muc / 105 lenh). Danh gia theo dung 5 dieu kien "vua y" trong
JOURNAL.md (chia doi cua so cat 2024-05-01, dem so ma thang MA).

Chay: python3 research/iter7_donchian_squeeze.py
Xuat: research/iter7_donchian_squeeze/{results.json,summary.csv}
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
    aggregate_1h, atr_wilder, donchian_high, donchian_low, iso,
    leg_exposure_pct, load_bars_vol, merged_ma_plain, metrics_for)
from solo_lab import ma_events, simulate_solo, slice_events  # noqa: E402
from solo_lab import donchian_events as donchian_20_10_events  # noqa: E402

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "research", "iter7_donchian_squeeze")
START_EQUITY = 100_000.0
SYMBOLS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"]
SPLIT_TS = int(datetime(2024, 5, 1, tzinfo=timezone.utc).timestamp())
ENTRY_N = 20          # Donchian high 20 (solo lab)
EXIT_N = 10           # Donchian low 10 (solo lab)
ATR_PERIOD = 14       # CEH: ATR(14)
SQUEEZE_LOOKBACK = 100  # CEH: phan vi 25 cua ATR% trong 100 nen
SQUEEZE_MIN_BARS = 5    # CEH: it nhat 5 nen lien tiep duoi nguong
SQUEEZE_FRESH_BARS = 20  # pha nen phai hoan thanh trong 20 nen gan nhat
LABEL = "DON-SQZ"


def slim(m):
    keys = ("total_return_pct", "max_drawdown_pct", "sharpe", "sortino",
            "profit_factor", "trades", "win_rate_pct", "exposure_pct",
            "total_fees_usd")
    return {k: m[k] for k in keys}


def _p25(values):
    s = sorted(values)
    return s[int(0.25 * (len(s) - 1))]


def squeeze_ends(bars, atr):
    """last_squeeze_end[i] = chi so nen cuoi cung cua lan nen gan nhat
    (lan nen = >=5 nen lien tiep co ATR% < phan vi 25 cua ATR% trong
    100 nen gan nhat), tinh den nen i. None neu chua tung co lan nen."""
    n = len(bars)
    atr_pct = [None] * n
    for i in range(n):
        if atr[i] is not None and bars[i][4] > 0:
            atr_pct[i] = atr[i] / bars[i][4]
    out = [None] * n
    streak = 0
    last_end = None
    for i in range(n):
        if i >= SQUEEZE_LOOKBACK and atr_pct[i] is not None:
            win = [v for v in atr_pct[i - SQUEEZE_LOOKBACK:i] if v is not None]
            if len(win) >= SQUEEZE_LOOKBACK - 1 and atr_pct[i] < _p25(win):
                streak += 1
            else:
                streak = 0
        else:
            streak = 0
        if streak >= SQUEEZE_MIN_BARS:
            last_end = i
        out[i] = last_end
    return out


def donchian_squeeze_events(bars):
    """(entries:set idx, exits:dict idx->reason, stats) — Donchian 20/10
    chi vao khi pha dinh sau pha nen (lan nen hoan thanh trong 20 nen
    gan nhat). Quyet dinh o close nen i, khop open nen i+1."""
    dh = donchian_high(bars, ENTRY_N)
    dl = donchian_low(bars, EXIT_N)
    atr = atr_wilder(bars, ATR_PERIOD)
    sq_end = squeeze_ends(bars, atr)
    entries, exits = set(), {}
    n_breakouts = n_filtered = 0
    for i in range(len(bars)):
        c = bars[i][4]
        if dh[i] is not None and c > dh[i]:
            n_breakouts += 1
            if sq_end[i] is not None and i - sq_end[i] <= SQUEEZE_FRESH_BARS:
                entries.add(i)
            else:
                n_filtered += 1
        if dl[i] is not None and c < dl[i]:
            exits[i] = "donchian10-exit"
    stats = {"breakouts_total": n_breakouts,
             "breakouts_filtered_by_squeeze": n_filtered,
             "entries_kept": len(entries)}
    return entries, exits, stats


def main():
    os.makedirs(OUT, exist_ok=True)
    results = {
        "meta": {
            "iteration": 7,
            "candidate": LABEL,
            "desc": "Donchian 20/10 + loc pha nen CEH: chi pha dinh sau "
                    "pha nen (ATR% < p25(100) it nhat 5 nen lien tiep, "
                    "hoan thanh trong 20 nen gan nhat). Sizing co dinh "
                    "2%/stop 5% nhu Donchian solo lab. Khong "
                    "RSI/Bollinger/MACD.",
            "assumptions": {
                "fee_pct_per_side": backtest.FEE_PCT,
                "entry_donchian_high": ENTRY_N,
                "exit_donchian_low": EXIT_N,
                "atr_period": ATR_PERIOD,
                "squeeze_lookback": SQUEEZE_LOOKBACK,
                "squeeze_min_bars": SQUEEZE_MIN_BARS,
                "squeeze_fresh_bars": SQUEEZE_FRESH_BARS,
                "sizing": "co dinh 2%/stop 5% (simulate_solo, "
                          "use_hard_stop=False)",
                "execution": "signal at close of bar i, fill at open "
                             "of bar i+1",
                "long_only": True,
                "btc_timeframe": "1h aggregated from 1m",
                "bars_per_year": {"stocks_daily": 252, "btc_1h": 365 * 24},
                "split_ts": SPLIT_TS,
                "split_note": "Hai nua cua so co phieu cat tai "
                              "2024-05-01 UTC; chi bao tinh tren toan bo "
                              "lich su, von khoi diem lai 100k moi nua.",
            },
            "ma_plain_reference_merged": {},
            "donchian_20_10_solo_reference": {},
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

    # ---- KIEM CHUNG engine: Donchian 20/10 khong loc phai khop solo lab
    # (PORTFOLIO +18,80% / 105 lenh).
    verification = {}
    leg_s, leg_t, leg_e = [], [], []
    leg_start = START_EQUITY / len(SYMBOLS)
    for sym in SYMBOLS:
        b = stock_data[sym]
        bench = (b[-1][4] - b[0][4]) / b[0][4] * 100.0
        e, x = donchian_20_10_events(b)
        s, t = simulate_solo(b, e, x, False, START_EQUITY,
                             f"{sym}-D2010-CHK")
        m = metrics_for(s, t, b, bench, 252, START_EQUITY)
        verification[sym] = {"lab": slim(m)}
        s2, t2 = simulate_solo(b, e, x, False, leg_start,
                               f"{sym}-D2010-CHK")
        leg_s.append(dict(s2))
        leg_t.extend(t2)
        leg_e.append(leg_exposure_pct(t2, b))
    combined = combine_legs(leg_s, leg_start)
    ref_bars = stock_data[SYMBOLS[0]]
    port_bench = round(sum((stock_data[s][-1][4] - stock_data[s][0][4])
                           / stock_data[s][0][4] * 100.0
                           for s in SYMBOLS) / len(SYMBOLS), 2)
    expo = round(sum(leg_e) / len(SYMBOLS), 2)
    m_port = metrics_for(combined, leg_t, ref_bars, port_bench, 252,
                         START_EQUITY, exposure_override=expo)
    verification["PORTFOLIO"] = {"lab": slim(m_port)}
    verification["match_solo_lab"] = (
        m_port["total_return_pct"] == 18.80
        and m_port["trades"] == 105)
    results["meta"]["verification_donchian_20_10_vs_solo_lab"] = \
        verification
    results["meta"]["donchian_20_10_solo_reference"]["PORTFOLIO"] = \
        slim(m_port)
    print(f"[chk] Donchian 20/10 khong loc: danh muc "
          f"{m_port['total_return_pct']:+.2f}% DD "
          f"{m_port['max_drawdown_pct']:.2f}% Sharpe {m_port['sharpe']} "
          f"PF {m_port['profit_factor']} lenh {m_port['trades']} | "
          f"match solo lab (+18,80% / 105 lenh) = "
          f"{verification['match_solo_lab']}")

    # ---- chay DON-SQZ toan cua so
    events_cache = {}
    leg_series, leg_trades, leg_expo = [], [], []
    for name, bars, bench, bpy, tf in assets_def:
        e, x, stats = donchian_squeeze_events(bars)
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
            "squeeze_stats": stats,
            "exit_reasons": {r: sum(1 for tr in t if tr["reason"] == r)
                             for r in sorted({tr["reason"] for tr in t})},
        }
        summary_rows.append({"asset": name, "candidate": LABEL, **slim(m)})
        print(f"[donsqz] {name:6s} {m['total_return_pct']:+8.2f}%  DD "
              f"{m['max_drawdown_pct']:7.2f}%  Sharpe {m['sharpe']}  PF "
              f"{m['profit_factor']}  lenh {m['trades']:3d}  win "
              f"{m['win_rate_pct']:5.1f}%  expo {m['exposure_pct']}%  "
              f"pha dinh {stats['breakouts_total']} loc "
              f"{stats['breakouts_filtered_by_squeeze']} giu "
              f"{stats['entries_kept']}")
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
        "squeeze_stats": {k: sum(results["assets"][s]["squeeze_stats"][k]
                                 for s in SYMBOLS)
                          for k in ("breakouts_total",
                                    "breakouts_filtered_by_squeeze",
                                    "entries_kept")},
        "exit_reasons": {r: sum(1 for tr in leg_trades if tr["reason"] == r)
                         for r in sorted({tr["reason"]
                                          for tr in leg_trades})},
    }
    summary_rows.append({"asset": "PORTFOLIO", "candidate": LABEL,
                         **slim(m_port)})
    print(f"[donsqz] PORTFOLIO {m_port['total_return_pct']:+.2f}%  DD "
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
    print(f"[donsqz] so ma thang MA (toan cua so): {win_count}/5")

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
    st_solo_sharpe = 0.88
    c1 = (m_port["total_return_pct"] > ma_port["total_return_pct"]
          and m_port["sharpe"] > st_solo_sharpe)
    c2 = m_port["max_drawdown_pct"] >= -10.0
    c3 = check["beats_ma_both_halves"]
    c4 = win_count >= 3
    c5 = True  # khong RSI/Bollinger/MACD; chi Donchian + ATR + phan vi
    verdict = {"1_return_gt_ma_and_sharpe_gt_supertrend": {
                   "pass": c1, "candidate_return_pct":
                   m_port["total_return_pct"],
                   "ma_plain_return_pct": ma_port["total_return_pct"],
                   "candidate_sharpe": m_port["sharpe"],
                   "supertrend_solo_sharpe": st_solo_sharpe},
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
    print(f"[donsqz] -> {OUT}/results.json, summary.csv")


if __name__ == "__main__":
    main()
