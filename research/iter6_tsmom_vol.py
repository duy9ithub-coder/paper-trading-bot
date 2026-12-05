#!/usr/bin/env python3
"""LUOT 6 — TSMOM-VOL: Time-Series Momentum ROC(120) + sizing theo
ngan sach bien dong cua CEH.

Huong 6 trong hang doi JOURNAL.md: momentum chuoi thoi gian co
sizing theo bien dong (vol-scaled TSMOM). Khac solo lab o hai diem:
lookback dai hon (ROC(120) thay vi ROC(60)) va sizing theo ATR%
thay vi sizing co dinh 2%/stop 5%.

Luat (long-only):
- Vao: ROC(120) cat len qua 0 (close / close[120] - 1 doi dau am
  sang duong) -> mua o open nen ke tiep; giu mien ROC(120) > 0.
- Ra: ROC(120) cat xuong qua 0 -> ban o open nen ke tiep; hoac
  stop cung; hoac het du lieu.
- Sizing: qty = (1% x equity) / (2 x ATR(14) Wilder tai nen tin
  hieu); stop cung = gia khop - 2 x ATR(14) tai nen tin hieu; stop
  cham trong nen (tu nen sau nen vao) -> thoat o gia stop (gap qua
  thi o open). Day la sizing CEH, da chung minh tot doc lap qua
  ablation (cung bo tin hieu, sizing ATR doi -1,44% thanh +0,37%
  va cat DD con 1/3).
- KHONG RSI / Bollinger / MACD. ROC la do momentum thuan tuy tren
  gia dong cua, cung lop chi bao ngoai bai nhu Supertrend/Donchian/
  ADX da dung o solo lab va cac luot truoc (duoc coi la hop le
  theo rang buoc cua vong lap).

Quy uoc chung cua ban gop: phi 0,1%/chieu; BTC nen 1h gop tu 1m;
co phieu nen ngay; danh muc chia deu 20k/ma.

Kiem chung: (a) TSMOM ROC(60) + sizing co dinh 2%/stop cung 5%
phai khop tuyet doi solo lab (danh muc +22,56% / 161 lenh /
DD -10,47% / Sharpe 0,63); (b) Supertrend co dinh phai khop solo
lab (+36,20% / 94 lenh) de lay moc Sharpe 0,88 cho dieu kien 1;
(c) danh gia theo dung 5 dieu kien "vua y" trong JOURNAL.md (chia
doi cua so cat 2024-05-01, dem so ma thang MA).

Chay: python3 research/iter6_tsmom_vol.py
Xuat: research/iter6_tsmom_vol/{results.json,summary.csv}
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
from solo_lab import (  # noqa: E402
    ma_events, simulate_solo, slice_events, supertrend_events,
    tsmom_events)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "research", "iter6_tsmom_vol")
START_EQUITY = 100_000.0
SYMBOLS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"]
SPLIT_TS = int(datetime(2024, 5, 1, tzinfo=timezone.utc).timestamp())
ROC_N = 120          # lookback momentum (kinh dien: 12 thang ~ 252
                     # ngay; 120 ngay ~ 6 thang, nua chu ky thuong dung)
ATR_N = 14           # ATR Wilder cho sizing (nhu CEH)
RISK_PCT_VOL = 1.0   # CEH: rui ro 1% von/lenh
STOP_ATR_MULT = 2.0  # CEH: khoang stop = 2*ATR tai diem vao
LABEL = "TSMOM-VOL"


def slim(m):
    keys = ("total_return_pct", "max_drawdown_pct", "sharpe", "sortino",
            "profit_factor", "trades", "win_rate_pct", "exposure_pct",
            "total_fees_usd")
    return {k: m[k] for k in keys}


def simulate_tsmom_vol(bars, entries, exits, atr, start_equity, label):
    """TSMOM + sizing ngan sach bien dong (CEH). Quyet dinh o close
    nen i -> khop open nen i+1. Stop cung = gia khop - 2*ATR(tin
    hieu), cham trong nen (tu nen sau nen vao) thi thoat o gia stop
    (gap qua thi o open)."""
    fee = backtest.FEE_PCT / 100.0
    cash = start_equity
    qty = 0.0
    entry_price = entry_ts = entry_bar = None
    entry_cost = 0.0
    hard_stop = None
    pending_entry = None
    pending_exit = None
    trades = []
    equity_series = []

    def close_position(price, ts, reason):
        nonlocal cash, qty, entry_price, entry_ts, entry_bar, hard_stop
        gross = qty * price
        f = gross * fee
        cash += gross - f
        trades.append({
            "mode": label, "strategy": label,
            "entry_ts": entry_ts, "entry_price": round(entry_price, 4),
            "exit_ts": ts, "exit_price": round(price, 4),
            "qty": round(qty, 6),
            "pnl": round((gross - f) - entry_cost, 2),
            "reason": reason,
        })
        qty = 0.0
        entry_price = entry_ts = entry_bar = hard_stop = None

    for i, (t, o, h, l, c) in enumerate(bars):
        if pending_exit is not None and qty > 0.0:
            close_position(o, t, pending_exit)
        pending_exit = None
        if pending_entry is not None and qty == 0.0:
            atr_sig = pending_entry["atr"]
            q = (cash * RISK_PCT_VOL / 100.0) / (STOP_ATR_MULT * atr_sig)
            q = min(q, cash / (o * (1 + fee)))
            if q > 0:
                gross = q * o
                f = gross * fee
                cash -= gross + f
                entry_cost = gross + f
                qty = q
                entry_price, entry_ts, entry_bar = o, t, i
                hard_stop = o - STOP_ATR_MULT * atr_sig
        pending_entry = None
        if qty > 0.0 and entry_bar is not None and i > entry_bar \
                and l <= hard_stop:
            px = o if o < hard_stop else hard_stop
            close_position(px, t, "hard-stop-2atr")
        if i in exits and qty > 0.0:
            pending_exit = exits[i]
        if i in entries and atr[i] is not None and atr[i] > 0:
            pending_entry = {"bar": i, "ts": t, "atr": atr[i]}
        equity_series.append((t, cash + qty * c))

    if qty > 0.0:
        t, _, _, _, c = bars[-1]
        close_position(c, t, "end-of-data")
        equity_series[-1] = (t, cash)
    return equity_series, trades


def main():
    os.makedirs(OUT, exist_ok=True)
    results = {
        "meta": {
            "iteration": 6,
            "candidate": LABEL,
            "desc": "Time-Series Momentum ROC(120) > 0 thi giu + sizing "
                    "CEH (rui ro 1%/lenh, stop 2xATR(14) tai nen tin "
                    "hieu, stop cung cham trong nen). Khong RSI/"
                    "Bollinger/MACD.",
            "assumptions": {
                "fee_pct_per_side": backtest.FEE_PCT,
                "roc_lookback": ROC_N,
                "atr_period": ATR_N,
                "risk_pct_per_trade": RISK_PCT_VOL,
                "stop_atr_mult": STOP_ATR_MULT,
                "execution": "signal at close of bar i, fill at open "
                             "of bar i+1; hard stop intra-bar from bar "
                             "after entry",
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

    leg_start = START_EQUITY / len(SYMBOLS)
    ref_bars = stock_data[SYMBOLS[0]]
    port_bench = round(sum((stock_data[s][-1][4] - stock_data[s][0][4])
                           / stock_data[s][0][4] * 100.0
                           for s in SYMBOLS) / len(SYMBOLS), 2)

    # ---- KIEM CHUNG (a): TSMOM ROC(60) + sizing co dinh 2%/stop 5%
    # phai khop solo lab (PORTFOLIO +22,56% / 161 lenh / DD -10,47%).
    verification = {}
    leg_s, leg_t, leg_e = [], [], []
    for sym in SYMBOLS:
        b = stock_data[sym]
        bench = (b[-1][4] - b[0][4]) / b[0][4] * 100.0
        e, x = tsmom_events(b, 60)
        s, t = simulate_solo(b, e, x, True, START_EQUITY,
                             f"{sym}-TSMOM60-CHK")
        m = metrics_for(s, t, b, bench, 252, START_EQUITY)
        verification[sym] = {"lab": slim(m)}
        s2, t2 = simulate_solo(b, e, x, True, leg_start,
                               f"{sym}-TSMOM60-CHK")
        leg_s.append(dict(s2))
        leg_t.extend(t2)
        leg_e.append(leg_exposure_pct(t2, b))
    combined = combine_legs(leg_s, leg_start)
    expo = round(sum(leg_e) / len(SYMBOLS), 2)
    m_port = metrics_for(combined, leg_t, ref_bars, port_bench, 252,
                         START_EQUITY, exposure_override=expo)
    verification["PORTFOLIO"] = {"lab": slim(m_port)}
    verification["match_solo_lab"] = (
        m_port["total_return_pct"] == 22.56
        and m_port["trades"] == 161
        and m_port["max_drawdown_pct"] == -10.47)
    results["meta"]["verification_tsmom60_fixed_vs_solo_lab"] = verification
    print(f"[chk] TSMOM(60) co dinh: danh muc "
          f"{m_port['total_return_pct']:+.2f}% DD "
          f"{m_port['max_drawdown_pct']:.2f}% Sharpe {m_port['sharpe']} "
          f"PF {m_port['profit_factor']} lenh {m_port['trades']} | "
          f"match solo lab (+22,56% / 161 lenh) = "
          f"{verification['match_solo_lab']}")

    # ---- KIEM CHUNG (b): Supertrend co dinh phai khop solo lab
    # (+36,20% / 94 lenh / DD -8,75%) — moc Sharpe 0,88 cho dieu kien 1.
    verification_st = {}
    leg_s, leg_t, leg_e = [], [], []
    for sym in SYMBOLS:
        b = stock_data[sym]
        bench = (b[-1][4] - b[0][4]) / b[0][4] * 100.0
        e, x = supertrend_events(b, atr_wilder(b, 10))
        s, t = simulate_solo(b, e, x, False, START_EQUITY,
                             f"{sym}-ST-CHK")
        m = metrics_for(s, t, b, bench, 252, START_EQUITY)
        verification_st[sym] = {"lab": slim(m)}
        s2, t2 = simulate_solo(b, e, x, False, leg_start,
                               f"{sym}-ST-CHK")
        leg_s.append(dict(s2))
        leg_t.extend(t2)
        leg_e.append(leg_exposure_pct(t2, b))
    combined = combine_legs(leg_s, leg_start)
    expo = round(sum(leg_e) / len(SYMBOLS), 2)
    m_port_st = metrics_for(combined, leg_t, ref_bars, port_bench, 252,
                            START_EQUITY, exposure_override=expo)
    verification_st["PORTFOLIO"] = {"lab": slim(m_port_st)}
    verification_st["match_solo_lab"] = (
        m_port_st["total_return_pct"] == 36.20
        and m_port_st["trades"] == 94
        and m_port_st["max_drawdown_pct"] == -8.75)
    results["meta"]["verification_supertrend_fixed_vs_solo_lab"] = \
        verification_st
    results["meta"]["supertrend_solo_reference"]["PORTFOLIO"] = \
        slim(m_port_st)
    print(f"[chk] Supertrend co dinh: danh muc "
          f"{m_port_st['total_return_pct']:+.2f}% DD "
          f"{m_port_st['max_drawdown_pct']:.2f}% Sharpe "
          f"{m_port_st['sharpe']} PF {m_port_st['profit_factor']} lenh "
          f"{m_port_st['trades']} | match solo lab (+36,20% / 94 lenh) "
          f"= {verification_st['match_solo_lab']}")

    # ---- THAM CHIEU: ROC(120) + sizing co dinh (tach tac dung cua
    # sizing khoi tac dung cua lookback 120).
    ref120 = {}
    leg_s, leg_t, leg_e = [], [], []
    for sym in SYMBOLS:
        b = stock_data[sym]
        bench = (b[-1][4] - b[0][4]) / b[0][4] * 100.0
        e, x = tsmom_events(b, ROC_N)
        s, t = simulate_solo(b, e, x, True, START_EQUITY,
                             f"{sym}-TSMOM120-FIXED")
        m = metrics_for(s, t, b, bench, 252, START_EQUITY)
        ref120[sym] = {"lab": slim(m)}
        s2, t2 = simulate_solo(b, e, x, True, leg_start,
                               f"{sym}-TSMOM120-FIXED")
        leg_s.append(dict(s2))
        leg_t.extend(t2)
        leg_e.append(leg_exposure_pct(t2, b))
    combined = combine_legs(leg_s, leg_start)
    expo = round(sum(leg_e) / len(SYMBOLS), 2)
    m_port_120f = metrics_for(combined, leg_t, ref_bars, port_bench, 252,
                              START_EQUITY, exposure_override=expo)
    ref120["PORTFOLIO"] = {"lab": slim(m_port_120f)}
    results["meta"]["reference_tsmom120_fixed_sizing"] = ref120
    print(f"[ref] TSMOM(120) co dinh: danh muc "
          f"{m_port_120f['total_return_pct']:+.2f}% DD "
          f"{m_port_120f['max_drawdown_pct']:.2f}% Sharpe "
          f"{m_port_120f['sharpe']} PF {m_port_120f['profit_factor']} "
          f"lenh {m_port_120f['trades']}")

    # ---- chay TSMOM-VOL toan cua so
    events_cache = {}
    leg_series, leg_trades, leg_expo = [], [], []
    for name, bars, bench, bpy, tf in assets_def:
        atr = atr_wilder(bars, ATR_N)
        e, x = tsmom_events(bars, ROC_N)
        events_cache[name] = (e, x, atr)
        s, t = simulate_tsmom_vol(bars, e, x, atr, START_EQUITY,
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
        print(f"[tsmom] {name:6s} {m['total_return_pct']:+8.2f}%  DD "
              f"{m['max_drawdown_pct']:7.2f}%  Sharpe {m['sharpe']}  PF "
              f"{m['profit_factor']}  lenh {m['trades']:3d}  win "
              f"{m['win_rate_pct']:5.1f}%  expo {m['exposure_pct']}%  "
              f"vao {len(e)} / ra {len(x)}")
        if name in stock_data:
            s2, t2 = simulate_tsmom_vol(bars, e, x, atr, leg_start,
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
    print(f"[tsmom] PORTFOLIO {m_port['total_return_pct']:+.2f}%  DD "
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
    print(f"[tsmom] so ma thang MA (toan cua so): {win_count}/5")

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
            e_full, x_full, atr_full = events_cache[sym]
            e, x = slice_events(full, bars_h, e_full, x_full)
            # ATR lay tu lich su day du (khong tinh lai tren nua cua so)
            # de dung quy tac "chi bao tinh tren toan bo lich su".
            atr_by_ts = {full[k][0]: atr_full[k] for k in range(len(full))}
            atr_h = [atr_by_ts[b[0]] for b in bars_h]
            s, t = simulate_tsmom_vol(bars_h, e, x, atr_h, START_EQUITY,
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
            s2, t2 = simulate_tsmom_vol(bars_h, e, x, atr_h, leg_start,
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
    c5 = True  # khong RSI/Bollinger/MACD; chi ROC (gia dong cua) +
               # ATR cho sizing, cung lop ngoai bai nhu cac luot truoc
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
    print(f"[tsmom] -> {OUT}/results.json, summary.csv")


if __name__ == "__main__":
    main()
