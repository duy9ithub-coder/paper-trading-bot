#!/usr/bin/env python3
"""LUOT 10 — Keltner breakout + sizing theo ATR (KELT-VOL).

Huong 8 trong hang doi JOURNAL.md: Keltner co DD nong nhat o solo
lab (-4,31%, Sharpe 0,78, +18,00% / 93 lenh) nhung chi thang nua 1
(H1 +10,46% vs MA +5,49%; H2 +6,00% vs MA +11,25%). Kiem chung xem
sizing theo ngan sach bien dong cua CEH (rui ro 1%/lenh, stop 2xATR)
— luat da chung minh tot doc lap qua ablation C cua CEH va luot 1/6
— co nang Keltner len khong: DD da nong san thi sizing ATR co giu
duoc lai trong khi cat sau DD / nang Sharpe vuot 0,88 hay khong,
hay lai lap dung mau luot 1/6 (stop 2xATR quet lenh giua song, an
mat 2/3 lai cua tin hieu goc).

Luat (long-only, tham so mac dinh kinh dien — KHONG tinh chinh):
- Cua vao: close cat len qua dai tren Keltner (EMA20 + 2xATR(10)),
  nhu solo lab. Mua o open nen ke tiep.
- Cua ra chinh: close cat xuong duoi EMA20 (solo lab), ban o open
  nen ke tiep.
- Sizing CEH (thay sizing co dinh 2%/stop 5% cua solo lab): rui ro
  1% von/lenh, khoang stop = 2xATR(10) tai nen tin hieu -> qty =
  (1% x equity) / (2xATR). Stop cung cham trong nen (tu nen sau
  nen vao) thi thoat o gia stop (gap qua thi o open).
- ATR dung ATR(10) — ATR rieng cua Keltner, giong luot 1 dung
  ATR(10) cua Supertrend cho sizing/stop.
- KHONG RSI / Bollinger / MACD. Keltner + ATR la lop chi bao ngoai
  bai nhu da dung o solo lab / CEH.

Ablation kem theo (cung luot): KELT-TRAIL — cung cua vao + sizing
ATR, nhung thoat theo trailing 3xATR(10) tu dinh close (nhu
DON-TRAIL-3X, ung vien lai cao thu hai toan vong) thay vi close
duoi EMA20. Kiem chung xem diem yeu H2 cua Keltner co phai do cua
ra EMA20 qua chat (cat lenh thang som giua song tang 2024-2026)
hay do chinh cua vao.

Quy uoc chung cua ban gop: phi 0,1%/chieu; BTC nen 1h gop tu 1m;
co phieu nen ngay; danh muc chia deu 20k/ma.

Kiem chung: (1) Keltner + sizing co dinh phai khop solo lab
(+18,00% danh muc / 93 lenh / DD -4,31%); (2) replay doc lap
luat vao/ra/stop/trailing (khong dung sizing/equity) phai cho
danh sach lenh TRUNG KHOP tuyet doi voi simulate_kelt_vol o ca
hai che do (entry_ts, exit_ts, exit_price, reason).
Danh gia theo dung 5 dieu kien "vua y" trong JOURNAL.md (chia doi
cua so cat 2024-05-01, dem so ma thang MA).

Chay: python3 research/iter10_keltner_volsizing.py
Xuat: research/iter10_keltner_volsizing/{results.json,summary.csv}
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
    keltner_events, ma_events, simulate_solo, slice_events)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "research", "iter10_keltner_volsizing")
START_EQUITY = 100_000.0
SYMBOLS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"]
SPLIT_TS = int(datetime(2024, 5, 1, tzinfo=timezone.utc).timestamp())
ATR_PERIOD = 10       # ATR rieng cua Keltner (EMA20 +- 2xATR10)
RISK_PCT_VOL = 1.0    # CEH: rui ro 1% von/lenh
STOP_ATR_MULT = 2.0   # CEH: khoang stop = 2*ATR tai diem vao
TRAIL_MULT = 3.0      # ablation: trailing 3xATR nhu DON-TRAIL-3X
LABEL = "KELT-VOL"
LABEL_ABL = "KELT-TRAIL"


def slim(m):
    keys = ("total_return_pct", "max_drawdown_pct", "sharpe", "sortino",
            "profit_factor", "trades", "win_rate_pct", "exposure_pct",
            "total_fees_usd")
    return {k: m[k] for k in keys}


def simulate_kelt_vol(bars, entries, exits, atr, start_equity, label,
                      trail_mult=None):
    """Keltner + sizing ngan sach bien dong (CEH).
    Quyet dinh o close nen i -> khop open nen i+1. Sizing: qty =
    (1% x equity) / (2xATR tai nen tin hieu). Stop cung = gia khop
    - 2xATR, cham trong nen (tu nen sau nen vao) thi thoat o gia stop
    (gap qua thi o open). Cua ra: trail_mult=None -> close cat xuong
    duoi EMA20 (exits dict); trail_mult=k -> trailing k*ATR tu dinh
    close (quyet o close, khop open nen ke)."""
    fee = backtest.FEE_PCT / 100.0
    cash = start_equity
    qty = 0.0
    entry_price = entry_ts = entry_bar = None
    entry_cost = 0.0
    hard_stop = None
    peak_close = None
    pending_entry = None
    pending_exit = None
    trades = []
    equity_series = []

    def close_position(price, ts, reason):
        nonlocal cash, qty, entry_price, entry_ts, entry_bar
        nonlocal hard_stop, peak_close
        gross = qty * price
        f = gross * fee
        cash += gross - f
        trades.append({
            "mode": label, "strategy": label,
            "entry_ts": entry_ts, "entry_price": round(entry_price, 4),
            "exit_ts": ts, "exit_price": round(price, 4),
            "qty": round(qty, 6), "pnl": round((gross - f) - entry_cost, 2),
            "reason": reason,
        })
        qty = 0.0
        entry_price = entry_ts = entry_bar = hard_stop = peak_close = None

    for i, (t, o, h, l, c) in enumerate(bars):
        # 1) khop lenh cho o open (thoat truoc, vao sau)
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
                peak_close = None
        pending_entry = None
        # 2) stop cung trong nen (tu nen sau nen vao)
        if qty > 0.0 and entry_bar is not None and i > entry_bar \
                and l <= hard_stop:
            px = o if o < hard_stop else hard_stop
            close_position(px, t, "hard-stop-2atr")
        # 3) quyet dinh thoat o close cho nen ke
        if qty > 0.0 and entry_bar is not None:
            if trail_mult is None:
                if i in exits:
                    pending_exit = exits[i]
            else:
                if peak_close is None or c > peak_close:
                    peak_close = c
                if (i > entry_bar and atr[i] is not None
                        and c < peak_close - trail_mult * atr[i]):
                    pending_exit = "trailing-atr-exit"
        # 4) quyet dinh vao o close cho nen ke
        if i in entries and atr[i] is not None and atr[i] > 0:
            pending_entry = {"bar": i, "ts": t, "atr": atr[i]}
        # 5) mark-to-market
        equity_series.append((t, cash + qty * c))

    if qty > 0.0:
        t, _, _, _, c = bars[-1]
        close_position(c, t, "end-of-data")
        equity_series[-1] = (t, cash)
    return equity_series, trades


def replay_kelt_trades(bars, entries, exits, atr, trail_mult=None):
    """Tai lai doc lap luat vao/ra/stop/trailing cua KELT-VOL — chi
    dung du lieu nen + tin hieu, khong dung sizing/equity. Tra ve
    list (entry_ts, exit_ts, exit_price, reason) de doi chieu voi
    simulate_kelt_vol."""
    out = []
    pos = None          # {"entry_ts","fill_bar","stop","peak"}
    pend_entry = None   # (signal_bar)
    pend_exit = None    # reason
    for i, (t, o, h, l, c) in enumerate(bars):
        if pend_exit is not None and pos is not None:
            out.append((pos["entry_ts"], t, round(o, 4), pend_exit))
            pos = None
        pend_exit = None
        if pend_entry is not None and pos is None:
            sb = pend_entry
            pos = {"entry_ts": t, "fill_bar": i,
                   "stop": o - STOP_ATR_MULT * atr[sb], "peak": None}
        pend_entry = None
        if pos is not None and i > pos["fill_bar"] and l <= pos["stop"]:
            px = o if o < pos["stop"] else pos["stop"]
            out.append((pos["entry_ts"], t, round(px, 4),
                        "hard-stop-2atr"))
            pos = None
        elif pos is not None:
            if trail_mult is None:
                if i in exits:
                    pend_exit = exits[i]
            else:
                if pos["peak"] is None or c > pos["peak"]:
                    pos["peak"] = c
                if (i > pos["fill_bar"] and atr[i] is not None
                        and c < pos["peak"] - trail_mult * atr[i]):
                    pend_exit = "trailing-atr-exit"
        if i in entries and atr[i] is not None and atr[i] > 0:
            pend_entry = i
    if pos is not None:
        t, _, _, _, cl = bars[-1]
        out.append((pos["entry_ts"], t, round(cl, 4), "end-of-data"))
    return out


def slice_entries(bars_full, bars_slice, entry_idx):
    idx = {b[0]: i for i, b in enumerate(bars_full)}
    a = idx[bars_slice[0][0]]
    return {i - a for i in entry_idx if a <= i <= idx[bars_slice[-1][0]]}


def slice_atr(bars_full, bars_slice, atr):
    idx = {b[0]: i for i, b in enumerate(bars_full)}
    a = idx[bars_slice[0][0]]
    b = idx[bars_slice[-1][0]]
    return atr[a:b + 1]


def evaluate_candidate(label, trail_mult, assets_def, stock_data,
                       ref_bars, port_bench, results, summary_rows):
    entries_cache = {}
    exits_cache = {}
    atr_cache = {}
    leg_series, leg_trades, leg_expo = [], [], []
    for name, bars, bench, bpy, tf in assets_def:
        atr = atr_wilder(bars, ATR_PERIOD)
        e, x = keltner_events(bars)
        entries_cache[name] = e
        exits_cache[name] = x
        atr_cache[name] = atr
        s, t = simulate_kelt_vol(bars, e, x, atr, START_EQUITY,
                                 f"{name}-{label}", trail_mult)
        m = metrics_for(s, t, bars, bench, bpy, START_EQUITY)
        results["assets"].setdefault(name, {})
        results["assets"][name][label] = {
            "timeframe": tf, "bars": len(bars),
            "from": iso(bars[0][0]), "to": iso(bars[-1][0]),
            "benchmark_pct": round(bench, 2),
            "ma_plain_merged": merged_ma_plain(name),
            "candidate": slim(m),
            "entry_stats": {"entries": len(e), "exits": len(x)},
            "exit_reasons": {r: sum(1 for tr in t if tr["reason"] == r)
                             for r in sorted({tr["reason"] for tr in t})},
        }
        summary_rows.append({"asset": name, "candidate": label, **slim(m)})
        print(f"[{label}] {name:6s} {m['total_return_pct']:+8.2f}%  DD "
              f"{m['max_drawdown_pct']:7.2f}%  Sharpe {m['sharpe']}  PF "
              f"{m['profit_factor']}  lenh {m['trades']:3d}  win "
              f"{m['win_rate_pct']:5.1f}%  expo {m['exposure_pct']}%  "
              f"diem vao {len(e)}")
        if name in stock_data:
            leg_start = START_EQUITY / len(SYMBOLS)
            s2, t2 = simulate_kelt_vol(bars, e, x, atr, leg_start,
                                       f"{name}-{label}", trail_mult)
            leg_series.append(dict(s2))
            leg_trades.extend(t2)
            leg_expo.append(leg_exposure_pct(t2, bars))

    combined = combine_legs(leg_series, START_EQUITY / len(SYMBOLS))
    expo = round(sum(leg_expo) / len(SYMBOLS), 2)
    m_port = metrics_for(combined, leg_trades, ref_bars, port_bench, 252,
                         START_EQUITY, exposure_override=expo)
    results["assets"].setdefault("PORTFOLIO", {})
    results["assets"]["PORTFOLIO"][label] = {
        "timeframe": "1d", "bars": len(ref_bars),
        "from": iso(ref_bars[0][0]), "to": iso(ref_bars[-1][0]),
        "benchmark_pct": port_bench,
        "ma_plain_merged": merged_ma_plain("PORTFOLIO"),
        "candidate": slim(m_port),
        "entry_stats": {"entries": sum(len(entries_cache[s])
                                       for s in SYMBOLS),
                        "exits": sum(len(exits_cache[s]) for s in SYMBOLS)},
        "exit_reasons": {r: sum(1 for tr in leg_trades if tr["reason"] == r)
                         for r in sorted({tr["reason"]
                                          for tr in leg_trades})},
    }
    summary_rows.append({"asset": "PORTFOLIO", "candidate": label,
                         **slim(m_port)})
    print(f"[{label}] PORTFOLIO {m_port['total_return_pct']:+.2f}%  DD "
          f"{m_port['max_drawdown_pct']:.2f}%  Sharpe {m_port['sharpe']}  "
          f"PF {m_port['profit_factor']}  lenh {m_port['trades']}")

    win_count = 0
    per_sym = {}
    for sym in SYMBOLS:
        cand = results["assets"][sym][label]["candidate"]
        ref = results["assets"][sym][label]["ma_plain_merged"]
        beat = cand["total_return_pct"] > ref["total_return_pct"]
        win_count += beat
        per_sym[sym] = {"candidate_pct": cand["total_return_pct"],
                        "ma_plain_pct": ref["total_return_pct"],
                        "beats_ma": beat}
    print(f"[{label}] so ma thang MA (toan cua so): {win_count}/5")

    halves = {"H1": lambda b: [x for x in b if x[0] < SPLIT_TS],
              "H2": lambda b: [x for x in b if x[0] >= SPLIT_TS]}
    check = {"candidate": label, "halves": {}}
    for hname, pick in halves.items():
        leg_s, leg_t, leg_e = [], [], []
        ma_leg_s, ma_leg_t, ma_leg_e = [], [], []
        per_sym_h = {}
        for sym in SYMBOLS:
            full = stock_data[sym]
            bars_h = pick(full)
            bench_h = (bars_h[-1][4] - bars_h[0][4]) / bars_h[0][4] * 100.0
            e = slice_entries(full, bars_h, entries_cache[sym])
            x = slice_events(full, bars_h, entries_cache[sym],
                             exits_cache[sym])[1]
            atr_h = slice_atr(full, bars_h, atr_cache[sym])
            s, t = simulate_kelt_vol(bars_h, e, x, atr_h, START_EQUITY,
                                     f"{sym}-{label}-{hname}", trail_mult)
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
            leg_start = START_EQUITY / len(SYMBOLS)
            s2, t2 = simulate_kelt_vol(bars_h, e, x, atr_h, leg_start,
                                       f"{sym}-{label}-{hname}", trail_mult)
            leg_s.append(dict(s2))
            leg_t.extend(t2)
            leg_e.append(leg_exposure_pct(t2, bars_h))
            s3, t3 = simulate_solo(bars_h, em, xm, True, leg_start,
                                   f"{sym}-MA-{hname}")
            ma_leg_s.append(dict(s3))
            ma_leg_t.extend(t3)
            ma_leg_e.append(leg_exposure_pct(t3, bars_h))
        combined = combine_legs(leg_s, START_EQUITY / len(SYMBOLS))
        expo = round(sum(leg_e) / len(SYMBOLS), 2)
        bh_h = round(sum(per_sym_h[s]["buy_and_hold_pct"]
                         for s in SYMBOLS) / len(SYMBOLS), 2)
        m_p = metrics_for(combined, leg_t, pick(ref_bars), bh_h, 252,
                          START_EQUITY, exposure_override=expo)
        combined_ma = combine_legs(ma_leg_s, START_EQUITY / len(SYMBOLS))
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
                             "candidate": label, **slim(m_p)})
        summary_rows.append({"asset": f"PORTFOLIO_{hname}",
                             "candidate": "MA_LAB", **slim(m_p_ma)})
        print(f"[split] {label} {hname}: ung vien "
              f"{m_p['total_return_pct']:+.2f}% vs MA "
              f"{m_p_ma['total_return_pct']:+.2f}% | thang {n_beat}/5 ma")
    check["beats_ma_both_halves"] = all(
        check["halves"][h]["beats_ma_portfolio"] for h in halves)
    results.setdefault("split_window_check", {})[label] = check

    ma_port = merged_ma_plain("PORTFOLIO")
    st_solo_sharpe = 0.88
    c1 = (m_port["total_return_pct"] > ma_port["total_return_pct"]
          and m_port["sharpe"] > st_solo_sharpe)
    c2 = m_port["max_drawdown_pct"] >= -10.0
    c3 = check["beats_ma_both_halves"]
    c4 = win_count >= 3
    c5 = True  # khong RSI/Bollinger/MACD; chi Keltner (EMA+ATR)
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
    results.setdefault("verdict_5_conditions", {})[label] = verdict
    print(f"[verdict] {label}: {verdict['conditions_met']}/5 — "
          f"{verdict['verdict']}")
    return {"portfolio": slim(m_port), "symbols_beating_ma": win_count,
            "per_symbol": per_sym, "split": check, "verdict": verdict}


def main():
    os.makedirs(OUT, exist_ok=True)
    results = {
        "meta": {
            "iteration": 10,
            "candidate": LABEL,
            "ablation": LABEL_ABL,
            "desc": "Keltner breakout (EMA20 +- 2xATR10) + sizing CEH "
                    "(rui ro 1%/lenh, stop 2xATR(10) tai nen tin hieu, "
                    "stop cung cham trong nen). Thoat: close cat xuong "
                    "duoi EMA20. Khong RSI/Bollinger/MACD.",
            "assumptions": {
                "fee_pct_per_side": backtest.FEE_PCT,
                "entry": "close cat len qua EMA20 + 2xATR(10)",
                "exit_main": "close cat xuong duoi EMA20, khop open "
                             "nen ke",
                "exit_ablation": "trailing 3xATR(10) tu dinh close",
                "atr_period": ATR_PERIOD,
                "risk_pct_per_trade": RISK_PCT_VOL,
                "stop_atr_mult": STOP_ATR_MULT,
                "trail_mult_ablation": TRAIL_MULT,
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
            "keltner_solo_reference": {},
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

    # ---- KIEM CHUNG 1: Keltner + sizing co dinh phai khop solo lab
    # (PORTFOLIO +18,00% / 93 lenh / DD -4,31%).
    verification = {}
    leg_s, leg_t, leg_e = [], [], []
    leg_start = START_EQUITY / len(SYMBOLS)
    for sym in SYMBOLS:
        b = stock_data[sym]
        bench = (b[-1][4] - b[0][4]) / b[0][4] * 100.0
        e, x = keltner_events(b)
        s, t = simulate_solo(b, e, x, True, START_EQUITY,
                             f"{sym}-KELT-CHK")
        m = metrics_for(s, t, b, bench, 252, START_EQUITY)
        verification[sym] = {"lab": slim(m)}
        s2, t2 = simulate_solo(b, e, x, True, leg_start,
                               f"{sym}-KELT-CHK")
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
        m_port["total_return_pct"] == 18.00
        and m_port["trades"] == 93
        and m_port["max_drawdown_pct"] == -4.31)
    results["meta"]["verification_keltner_vs_solo_lab"] = verification
    results["meta"]["keltner_solo_reference"]["PORTFOLIO"] = slim(m_port)
    print(f"[chk1] Keltner co dinh: danh muc "
          f"{m_port['total_return_pct']:+.2f}% DD "
          f"{m_port['max_drawdown_pct']:.2f}% Sharpe {m_port['sharpe']} "
          f"PF {m_port['profit_factor']} lenh {m_port['trades']} | "
          f"match solo lab (+18,00% / 93 lenh / DD -4,31%) = "
          f"{verification['match_solo_lab']}")

    # ---- KIEM CHUNG 2: replay doc lap phai trung khop tuyet doi voi
    # simulate_kelt_vol o ca hai che do (ema-exit va trailing 3x).
    chk2 = {}
    chk2_all = True
    for sym in SYMBOLS:
        b = stock_data[sym]
        atr = atr_wilder(b, ATR_PERIOD)
        e, x = keltner_events(b)
        for mode, tm in (("ema", None), ("trail", TRAIL_MULT)):
            _s, t = simulate_kelt_vol(b, e, x, atr, START_EQUITY,
                                      f"{sym}-CHK2-{mode}", tm)
            rp = replay_kelt_trades(b, e, x, atr, tm)
            same = (len(t) == len(rp) and all(
                a["entry_ts"] == c[0] and a["exit_ts"] == c[1]
                and a["exit_price"] == c[2] and a["reason"] == c[3]
                for a, c in zip(t, rp)))
            chk2[f"{sym}-{mode}"] = {"trades_sim": len(t),
                                     "trades_replay": len(rp),
                                     "identical": same}
            chk2_all = chk2_all and same
    chk2["all_identical"] = chk2_all
    results["meta"]["verification_replay_vs_simulate"] = chk2
    print(f"[chk2] replay doc lap vs simulate_kelt_vol (ca 2 che do, "
          f"5 ma): trung khop tuyet doi = {chk2_all}")

    # ---- chay ung vien chinh + ablation
    out_main = evaluate_candidate(LABEL, None, assets_def, stock_data,
                                  ref_bars, port_bench, results,
                                  summary_rows)
    out_abl = evaluate_candidate(LABEL_ABL, TRAIL_MULT, assets_def,
                                 stock_data, ref_bars, port_bench,
                                 results, summary_rows)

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
    print(f"[{LABEL}] -> {OUT}/results.json, summary.csv")
    print(f"[summary] {LABEL}: {out_main['verdict']['conditions_met']}/5; "
          f"{LABEL_ABL}: {out_abl['verdict']['conditions_met']}/5")


if __name__ == "__main__":
    main()
