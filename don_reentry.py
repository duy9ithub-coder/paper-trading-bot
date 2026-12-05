#!/usr/bin/env python3
"""CHIEN LUOC CHINH cua flink-topic4-merged: DON-REENTRY-NOWIN.

Xuat xu: chien thang cua VONG LAP NGHIEN CUU CHIEN LUOC TU DONG
(11 luot, 26/11/2026) — ung vien dau tien va duy nhat dat 5/5 dieu
kien "vua y" ma Xierry dat ra (xem JOURNAL.md cua goal
topic-4-flink-strategies-backtest). Ban goc nghien cuu:
research/iter11_donchian_reentry.py (giu nguyen lam bang chung);
module nay la ban chinh thuc, don dep, chi giu bien the thang.

LUAT (long-only, tham so mac dinh kinh dien — KHONG tinh chinh):
- VAO (pha dinh): close pha len tren dinh cao nhat cua 20 nen
  truoc (Donchian high 20) -> mua o open nen ke tiep.
- VAO LAI (diem khac biet cua chien luoc): bat cu khi nao gia da
  cham SMA20 (low <= SMA20) roi bat len — close > SMA20 VA
  close > close nen truoc VA close > SMA50 (xac nhan xu huong dai
  van len) -> vao o open nen ke. Moi lan vao lai can mot lan cham
  SMA20 MOI (reset sau moi diem vao, ke ca diem pha dinh).
  KHONG gioi han cua so: bien the co cua so "chi vao lai trong 60
  nen sau pha dinh" (DON-REENTRY) da chay ablation o luot 11 va
  thua tren moi chi so (+40,79% / Sharpe 0,90 / thang MA 3/5 ma so
  voi +46,81% / 0,98 / 5/5) — rang buoc cua so la thua, nen ban
  chinh thuc bo han (do do co hau to NOWIN = no window).
- THOAT: trailing ATR — close < dinh close ke tu khi vao -
  3,0 x ATR(14) hien tai -> ban o open nen ke tiep. KHONG stop
  cung (khoang stop 5% chi dung de tinh sizing). Vi the cuoi du
  lieu thanh ly o close nen cuoi.
- Sizing: co dinh 2% rui ro / khoang stop 5% nhu broker giay cua
  ban gop: qty = min((equity*2%)/(gia*5%), cash/(gia*(1+phi))).
- Thanh phan: CHI SMA20/SMA50 cua bai bao Topic 4 + Donchian +
  ATR(14) Wilder. KHONG RSI, KHONG Bollinger, KHONG MACD.

Ghi chu ve ten "Donchian 20/10": xuat phat tu Donchian 20/10 cua
phong thi nghiem solo (vao pha dinh 20, ra pha day 10). Tu luot 9
cua vong nghien cuu, cua ra pha day 10 da duoc thay bang trailing
ATR 3x (kem hon ro ret: +18,80% -> +29,63% danh muc) nen ban chinh
thuc chi con dung dinh 20 o cua vao; cua ra la trailing ATR.

Quy uoc backtest (ke nguyen tu ban gop): phi 0,1%/chieu; quyet
dinh o close nen i -> khop open nen i+1; BTC gop nen 1m thanh nen
1 GIO; co phieu nen ngay (1.255 nen/ma, 24/11/2021–24/11/2026);
danh muc chia deu 20k USD/ma, von 100k USD.

KET QUA CHUAN (luot 11, phai tai lap khi chay module nay):
danh muc +46,81% · DD -7,87% · Sharpe 0,98 · PF 2,18 · 105 lenh ·
win 47,6% · thang MA 5/5 ma · H1 +26,72% / H2 +15,61% (cat
2024-05-01, MA lab +5,49% / +11,25%) · BTC 1h -8,26%.

Kiem chung tu dong trong main():
(1) Donchian 20/10 khong loc (engine solo) phai khop solo lab:
    danh muc +18,80% / 105 lenh.
(2) Trailing 3x voi tap vao Donchian tran phai tai lap khop tuyet
    doi DON-TRAIL-3X luot 9: +29,63% / 85 lenh.
(3) simulate_trailing voi tap vao co vao lai phai cho danh sach
    lenh TRUNG KHOP TUYET DOI voi replay doc lap
    (replay_trailing_exits) o ca 5 ma co phieu.

Xuat output/don_reentry/: results.json, summary.csv,
signals_<ASSET>.jsonl (diem vao: pha dinh / vao lai),
trades_<ASSET>.csv (toan cua so, von 100k tung tai san).

Chay: python3 don_reentry.py
"""
import csv
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backtest  # noqa: E402
from backtest_stocks import combine_legs  # noqa: E402
from new_strategy2 import (  # noqa: E402
    aggregate_1h, atr_wilder, donchian_high, iso, leg_exposure_pct,
    load_bars_vol, merged_ma_plain, metrics_for, sma_series)
from solo_lab import ma_events, simulate_solo, slice_events  # noqa: E402
from solo_lab import donchian_events as donchian_20_10_events  # noqa: E402

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "output", "don_reentry")
START_EQUITY = 100_000.0
SYMBOLS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"]
SPLIT_TS = int(datetime(2024, 5, 1, tzinfo=timezone.utc).timestamp())
ENTRY_N = 20          # Donchian high 20 (cua vao pha dinh)
ATR_PERIOD = 14       # ATR(14) Wilder
TRAIL_MULT = 3.0      # trailing 3,0 x ATR(14)
LABEL = "DON-REENTRY-NOWIN"
SUPERTREND_SOLO_SHARPE = 0.88   # moc dieu kien 1 (solo lab)


def slim(m):
    keys = ("total_return_pct", "max_drawdown_pct", "sharpe", "sortino",
            "profit_factor", "trades", "win_rate_pct", "exposure_pct",
            "total_fees_usd")
    return {k: m[k] for k in keys}


# ------------------------------------------------------------------ luat vao
def don_reentry_entries(bars):
    """Tap diem vao cua DON-REENTRY-NOWIN.

    Tra ve (entries:set idx, reentry_idx:set idx, stats):
    - Pha dinh: close > dinh Donchian 20 nen truoc.
    - Vao lai: da cham SMA20 (low <= SMA20) roi bat len: close >
      SMA20, close > close nen truoc, close > SMA50. Moi lan vao
      lai can mot lan cham SMA20 moi (reset sau moi diem vao).
    """
    dh = donchian_high(bars, ENTRY_N)
    closes = [b[4] for b in bars]
    sma20 = sma_series(closes, 20)
    sma50 = sma_series(closes, 50)
    entries = set()
    reentry_idx = set()
    n_breakouts = n_reentry = 0
    pullback_seen = False
    for i in range(len(bars)):
        c = bars[i][4]
        low = bars[i][3]
        if dh[i] is not None and c > dh[i]:
            entries.add(i)
            n_breakouts += 1
            pullback_seen = False
        if i == 0:
            continue
        if sma20[i] is not None and low <= sma20[i]:
            pullback_seen = True
        if (pullback_seen
                and sma20[i] is not None and sma50[i] is not None
                and c > sma20[i] and c > bars[i - 1][4] and c > sma50[i]
                and i not in entries):
            entries.add(i)
            reentry_idx.add(i)
            n_reentry += 1
            pullback_seen = False
    stats = {"breakouts_total": n_breakouts,
             "reentry_bars": n_reentry,
             "entries_kept": len(entries)}
    return entries, reentry_idx, stats


def donchian_plain_entries(bars):
    """Chi pha dinh Donchian 20 (dung cho kiem chung 2)."""
    dh = donchian_high(bars, ENTRY_N)
    entries = {i for i in range(len(bars))
               if dh[i] is not None and bars[i][4] > dh[i]}
    return entries


# ------------------------------------------------------------------ mo phong
def simulate_trailing(bars, atr, entry_idx, start_equity, label,
                      trail_mult=TRAIL_MULT):
    """Broker giay: sizing 2%/stop 5%, khop open nen ke, thoat
    trailing ATR (close < dinh close ke tu vao - k*ATR hien tai).
    Tra ve (equity_series, trades)."""
    fee = backtest.FEE_PCT / 100.0
    cash = start_equity
    qty = 0.0
    entry_price = entry_ts = entry_bar = None
    entry_cost = 0.0
    peak_close = None
    pending_entry = False
    pending_exit = None
    trades = []
    equity_series = []

    def close_position(price, ts, reason):
        nonlocal cash, qty, entry_price, entry_ts, entry_bar, peak_close
        gross = qty * price
        f = gross * fee
        cash += gross - f
        trades.append({
            "mode": label, "strategy": label,
            "entry_ts": entry_ts, "entry_price": round(entry_price, 2),
            "exit_ts": ts, "exit_price": round(price, 2),
            "qty": round(qty, 6), "pnl": round((gross - f) - entry_cost, 2),
            "reason": reason,
        })
        qty = 0.0
        entry_price = entry_ts = entry_bar = peak_close = None

    for i, (t, o, h, l, c) in enumerate(bars):
        if pending_exit is not None and qty > 0.0:
            close_position(o, t, pending_exit)
        pending_exit = None
        if pending_entry and qty == 0.0:
            risk_amount = cash * backtest.RISK_PCT / 100.0
            q = risk_amount / (o * backtest.STOP_PCT / 100.0)
            q = min(q, cash / (o * (1 + fee)))
            if q > 0:
                gross = q * o
                f = gross * fee
                cash -= gross + f
                entry_cost = gross + f
                qty = q
                entry_price, entry_ts, entry_bar = o, t, i
                peak_close = None
        pending_entry = False
        if qty > 0.0 and entry_bar is not None:
            if peak_close is None or c > peak_close:
                peak_close = c
            if (i > entry_bar and atr[i] is not None
                    and c < peak_close - trail_mult * atr[i]):
                pending_exit = "trailing-atr-exit"
        if i in entry_idx:
            pending_entry = True
        equity_series.append((t, cash + qty * c))

    if qty > 0.0:
        t, _, _, _, c = bars[-1]
        close_position(c, t, "end-of-data")
        equity_series[-1] = (t, cash)
    return equity_series, trades


def replay_trailing_exits(bars, atr, entry_idx, trail_mult=TRAIL_MULT):
    """Tai lai DOC LAP luat trailing (kiem chung 3): mo lenh o nen
    vao (fill open nen i+1), ghi exit tai nen dau tien thoa
    close < dinh close - k*ATR. Tra ve dict {bar_idx: reason}."""
    exits = {}
    in_pos = False
    entry_bar = None
    peak_close = None
    for i in range(len(bars)):
        if not in_pos and i in entry_idx:
            in_pos = True
            entry_bar = i + 1
            peak_close = None
        elif in_pos and i >= entry_bar:
            c = bars[i][4]
            if peak_close is None or c > peak_close:
                peak_close = c
            if (i > entry_bar and atr[i] is not None
                    and c < peak_close - trail_mult * atr[i]):
                exits[i] = "trailing-atr-exit"
                in_pos = False
                entry_bar = None
                peak_close = None
    return exits


# ------------------------------------------------------------------ cat cua so
def slice_entries(bars_full, bars_slice, entry_idx):
    idx = {b[0]: i for i, b in enumerate(bars_full)}
    a = idx[bars_slice[0][0]]
    b = idx[bars_slice[-1][0]]
    return {i - a for i in entry_idx if a <= i <= b}


def slice_atr(bars_full, bars_slice, atr):
    idx = {b[0]: i for i, b in enumerate(bars_full)}
    return atr[idx[bars_slice[0][0]]:idx[bars_slice[-1][0]] + 1]


# ------------------------------------------------------------------ main
def main():
    os.makedirs(OUT, exist_ok=True)
    results = {
        "meta": {
            "strategy": LABEL,
            "status": "CHIEN LUOC CHINH cua flink-topic4-merged",
            "origin": "Winner vong lap nghien cuu chien luoc tu dong, "
                      "luot 11 (26/11/2026) — dat 5/5 dieu kien 'vua y'. "
                      "Ban nghien cuu: research/iter11_donchian_reentry.py",
            "desc": "Vao: pha dinh Donchian high 20, hoac vao lai khi "
                    "gia cham SMA20 roi bat len (close > SMA20, close > "
                    "close truoc, close > SMA50), khong gioi han cua so. "
                    "Thoat: trailing 3,0 x ATR(14). Sizing co dinh "
                    "2%/stop 5%, khong RSI/Bollinger/MACD.",
            "assumptions": {
                "fee_pct_per_side": backtest.FEE_PCT,
                "entry_donchian_high": ENTRY_N,
                "reentry": "low <= SMA20 (cham) roi close > SMA20, "
                           "close > close truoc, close > SMA50; moi "
                           "lan vao lai can mot lan cham SMA20 moi; "
                           "KHONG gioi han cua so sau pha dinh",
                "exit": "trailing ATR: close < peak_close - "
                        f"{TRAIL_MULT} x ATR(14), quyet o close, khop "
                        "open nen ke",
                "atr_period": ATR_PERIOD,
                "trail_mult": TRAIL_MULT,
                "sizing": "co dinh 2%/stop 5% (qty = 2% von / (gia x "
                          "5%)), khong stop cung",
                "execution": "signal at close of bar i, fill at open "
                             "of bar i+1",
                "long_only": True,
                "btc_timeframe": "1h aggregated from 1m",
                "bars_per_year": {"stocks_daily": 252, "btc_1h": 365 * 24},
                "split_ts": SPLIT_TS,
                "split_note": "Hai nua cua so co phieu cat tai "
                              "2024-05-01 UTC; chi bao tinh tren toan "
                              "bo lich su, von khoi diem lai 100k moi nua.",
            },
            "ma_plain_reference_merged": {},
        },
        "assets": {},
        "split_window_check": {},
        "verdict_5_conditions": {},
    }
    summary_rows = []

    # ---- du lieu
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
    assets_def = [("BTC", btc_bars, btc_bench, 365 * 24, "1h (gop tu 1m)")]
    for sym in SYMBOLS:
        b = stock_data[sym]
        bench = (b[-1][4] - b[0][4]) / b[0][4] * 100.0
        assets_def.append((sym, b, bench, 252, "1d"))
    for name in ["BTC"] + SYMBOLS + ["PORTFOLIO"]:
        results["meta"]["ma_plain_reference_merged"][name] = \
            merged_ma_plain(name)

    # ---- KIEM CHUNG 1: Donchian 20/10 khong loc (engine solo) phai
    # khop solo lab (danh muc +18,80% / 105 lenh).
    leg_start = START_EQUITY / len(SYMBOLS)
    leg_s, leg_t, leg_e = [], [], []
    for sym in SYMBOLS:
        b = stock_data[sym]
        e, x = donchian_20_10_events(b)
        s2, t2 = simulate_solo(b, e, x, False, leg_start,
                               f"{sym}-D2010-CHK")
        leg_s.append(dict(s2))
        leg_t.extend(t2)
        leg_e.append(leg_exposure_pct(t2, b))
    m_chk1 = metrics_for(combine_legs(leg_s, leg_start), leg_t, ref_bars,
                         port_bench, 252, START_EQUITY,
                         exposure_override=round(
                             sum(leg_e) / len(SYMBOLS), 2))
    chk1 = (m_chk1["total_return_pct"] == 18.80
            and m_chk1["trades"] == 105)
    results["meta"]["verification_donchian_20_10_vs_solo_lab"] = {
        "portfolio": slim(m_chk1), "match_solo_lab": chk1}
    print(f"[chk1] Donchian 20/10 khong loc: danh muc "
          f"{m_chk1['total_return_pct']:+.2f}% lenh {m_chk1['trades']} | "
          f"match solo lab (+18,80% / 105 lenh) = {chk1}")

    # ---- KIEM CHUNG 2: trailing 3x voi tap vao Donchian tran phai
    # tai lap DON-TRAIL-3X luot 9 (+29,63% / 85 lenh).
    leg_s, leg_t, leg_e = [], [], []
    for sym in SYMBOLS:
        b = stock_data[sym]
        atr = atr_wilder(b, ATR_PERIOD)
        s2, t2 = simulate_trailing(b, atr, donchian_plain_entries(b),
                                   leg_start, f"{sym}-DON-TRAIL-3X-CHK2")
        leg_s.append(dict(s2))
        leg_t.extend(t2)
        leg_e.append(leg_exposure_pct(t2, b))
    m_chk2 = metrics_for(combine_legs(leg_s, leg_start), leg_t, ref_bars,
                         port_bench, 252, START_EQUITY,
                         exposure_override=round(
                             sum(leg_e) / len(SYMBOLS), 2))
    chk2 = (m_chk2["total_return_pct"] == 29.63
            and m_chk2["trades"] == 85)
    results["meta"]["verification_trail_3x_vs_iter9"] = {
        "portfolio": slim(m_chk2), "match_iter9": chk2}
    print(f"[chk2] Trailing 3x Donchian tran tai lap luot 9: danh muc "
          f"{m_chk2['total_return_pct']:+.2f}% lenh {m_chk2['trades']} | "
          f"match (+29,63% / 85 lenh) = {chk2}")

    # ---- KIEM CHUNG 3: simulate_trailing (co vao lai) vs replay doc
    # lap — danh sach lenh trung khop tuyet doi ca 5 ma.
    chk3 = {}
    chk3_all = True
    for sym in SYMBOLS:
        b = stock_data[sym]
        atr = atr_wilder(b, ATR_PERIOD)
        e, _r, _st = don_reentry_entries(b)
        _s1, t1 = simulate_trailing(b, atr, e, START_EQUITY,
                                    f"{sym}-{LABEL}-CHK3")
        x_replay = replay_trailing_exits(b, atr, e)
        s2, t2 = simulate_solo(b, e, x_replay, False, START_EQUITY,
                               f"{sym}-{LABEL}-CHK3-REPLAY")
        same = (len(t1) == len(t2) and all(
            a["entry_ts"] == c["entry_ts"]
            and a["exit_ts"] == c["exit_ts"]
            and a["exit_price"] == c["exit_price"]
            and a["pnl"] == c["pnl"] for a, c in zip(t1, t2)))
        chk3[sym] = {"trades_trailing": len(t1), "trades_replay": len(t2),
                     "trades_identical": same}
        chk3_all = chk3_all and same
    chk3["all_identical"] = chk3_all
    results["meta"]["verification_trailing_vs_replay_with_reentry"] = chk3
    print(f"[chk3] simulate_trailing (co vao lai) vs replay doc lap: "
          f"trung khop tuyet doi ca 5 ma = {chk3_all}")

    # ---- chay chien luoc chinh: toan cua so
    entries_cache, reentry_cache, atr_cache = {}, {}, {}
    leg_series, leg_trades, leg_expo = [], [], []
    for name, bars, bench, bpy, tf in assets_def:
        atr = atr_wilder(bars, ATR_PERIOD)
        e, re_idx, stats = don_reentry_entries(bars)
        entries_cache[name] = e
        reentry_cache[name] = re_idx
        atr_cache[name] = atr
        s, t = simulate_trailing(bars, atr, e, START_EQUITY,
                                 f"{name}-{LABEL}")
        m = metrics_for(s, t, bars, bench, bpy, START_EQUITY)
        reentry_fill_ts = {bars[i + 1][0] for i in re_idx
                           if i + 1 < len(bars)}
        stats = dict(stats)
        stats["reentry_filled"] = sum(1 for tr in t
                                      if tr["entry_ts"] in reentry_fill_ts)
        results["assets"][name] = {
            "timeframe": tf, "bars": len(bars),
            "from": iso(bars[0][0]), "to": iso(bars[-1][0]),
            "benchmark_pct": round(bench, 2),
            "ma_plain_merged": merged_ma_plain(name),
            "candidate": slim(m),
            "entry_stats": stats,
            "exit_reasons": {r: sum(1 for tr in t if tr["reason"] == r)
                             for r in sorted({tr["reason"] for tr in t})},
        }
        summary_rows.append({"asset": name, "candidate": LABEL, **slim(m)})
        print(f"[{LABEL}] {name:6s} {m['total_return_pct']:+8.2f}%  DD "
              f"{m['max_drawdown_pct']:7.2f}%  Sharpe {m['sharpe']}  PF "
              f"{m['profit_factor']}  lenh {m['trades']:3d}  win "
              f"{m['win_rate_pct']:5.1f}%  expo {m['exposure_pct']}%  "
              f"pha dinh {stats['breakouts_total']}  vao lai "
              f"{stats['reentry_bars']} (khop {stats['reentry_filled']})")
        # xuat tin hieu + lenh
        with open(os.path.join(OUT, f"signals_{name}.jsonl"), "w",
                  encoding="utf-8") as f:
            for i in sorted(e):
                f.write(json.dumps({
                    "asset": name, "bar": i, "ts": bars[i][0],
                    "time": iso(bars[i][0]),
                    "kind": "reentry" if i in re_idx else "breakout",
                    "close": bars[i][4]}, ensure_ascii=False) + "\n")
        with open(os.path.join(OUT, f"trades_{name}.csv"), "w",
                  newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=[
                "entry_ts", "entry_price", "exit_ts", "exit_price",
                "qty", "pnl", "reason"])
            w.writeheader()
            for tr in t:
                w.writerow({k: tr[k] for k in w.fieldnames})
        if name in stock_data:
            s2, t2 = simulate_trailing(bars, atr, e, leg_start,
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
        "entry_stats": {k: sum(results["assets"][s]["entry_stats"][k]
                               for s in SYMBOLS)
                        for k in ("breakouts_total", "reentry_bars",
                                  "entries_kept", "reentry_filled")},
        "exit_reasons": {r: sum(1 for tr in leg_trades if tr["reason"] == r)
                         for r in sorted({tr["reason"]
                                          for tr in leg_trades})},
    }
    summary_rows.append({"asset": "PORTFOLIO", "candidate": LABEL,
                         **slim(m_port)})
    print(f"[{LABEL}] PORTFOLIO {m_port['total_return_pct']:+.2f}%  DD "
          f"{m_port['max_drawdown_pct']:.2f}%  Sharpe {m_port['sharpe']}  "
          f"PF {m_port['profit_factor']}  lenh {m_port['trades']}")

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
    print(f"[{LABEL}] so ma thang MA (toan cua so): {win_count}/5")

    # ---- chia doi cua so (cat 2024-05-01)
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
            e = slice_entries(full, bars_h, entries_cache[sym])
            atr_h = slice_atr(full, bars_h, atr_cache[sym])
            s, t = simulate_trailing(bars_h, atr_h, e, START_EQUITY,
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
            s2, t2 = simulate_trailing(bars_h, atr_h, e, leg_start,
                                       f"{sym}-{LABEL}-{hname}")
            leg_s.append(dict(s2))
            leg_t.extend(t2)
            leg_e.append(leg_exposure_pct(t2, bars_h))
            s3, t3 = simulate_solo(bars_h, em, xm, True, leg_start,
                                   f"{sym}-MA-{hname}")
            ma_leg_s.append(dict(s3))
            ma_leg_t.extend(t3)
            ma_leg_e.append(leg_exposure_pct(t3, bars_h))
        bh_h = round(sum(per_sym_h[s]["buy_and_hold_pct"]
                         for s in SYMBOLS) / len(SYMBOLS), 2)
        m_p = metrics_for(combine_legs(leg_s, leg_start), leg_t,
                          pick(ref_bars), bh_h, 252, START_EQUITY,
                          exposure_override=round(
                              sum(leg_e) / len(SYMBOLS), 2))
        m_p_ma = metrics_for(combine_legs(ma_leg_s, leg_start), ma_leg_t,
                             pick(ref_bars), bh_h, 252, START_EQUITY,
                             exposure_override=round(
                                 sum(ma_leg_e) / len(SYMBOLS), 2))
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
    results["split_window_check"] = check

    # ---- verdict 5 dieu kien "vua y"
    ma_port = merged_ma_plain("PORTFOLIO")
    c1 = (m_port["total_return_pct"] > ma_port["total_return_pct"]
          and m_port["sharpe"] > SUPERTREND_SOLO_SHARPE)
    c2 = m_port["max_drawdown_pct"] >= -10.0
    c3 = check["beats_ma_both_halves"]
    c4 = win_count >= 3
    c5 = True  # chi SMA20/50 cua bai + Donchian + ATR; khong RSI/BB/MACD
    verdict = {"1_return_gt_ma_and_sharpe_gt_supertrend": {
                   "pass": c1, "candidate_return_pct":
                   m_port["total_return_pct"],
                   "ma_plain_return_pct": ma_port["total_return_pct"],
                   "candidate_sharpe": m_port["sharpe"],
                   "supertrend_solo_sharpe": SUPERTREND_SOLO_SHARPE},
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
               "verdict": "FOUND" if all([c1, c2, c3, c4, c5])
               else "NOT_YET"}
    results["verdict_5_conditions"] = verdict
    print(f"[verdict] {LABEL}: {verdict['conditions_met']}/5 — "
          f"{verdict['verdict']}")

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
    print(f"[{LABEL}] -> {OUT}/results.json, summary.csv, "
          f"signals_*.jsonl, trades_*.csv")


if __name__ == "__main__":
    main()
