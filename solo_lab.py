#!/usr/bin/env python3
"""Phong thi nghiem SOLO cho flink-topic4-merged.

Cau hoi: co chien luoc DON LE (solo, khong ensemble, khong phai cua
bai bao Topic 4) nao danh bai duoc MA Crossover SMA 20/50 plain cua
ban gop hay khong?

MOC PHAI THANG (so MA plain da kiem chung cua ban gop,
output/merged/results.json):
- Danh muc co phieu: +17,36%, DD -8,55%, Sharpe 0,59, PF 1,87, 70 lenh.
- Tung ma: AAPL +6,16 / MSFT -7,46 / NVDA +54,54 / AMZN +5,14 /
  GOOGL +28,40.
- BTC: MA plain cua ban gop la khung 1m (-54,15%) — KHAC khung; o
  khung 1h doi chieu, ensemble v1/v2 deu ~-0,5% voi 2 lenh (dung ngoai
  cua so giam). Lab nay chay BTC o khung 1h gop tu 1m nhu v1/v2, va
  tinh them MA SMA 20/50 ngay tren nen 1h lam moc cung khung.

UNG VIEN SOLO (moi cai chay MOT MINH, long-only, tham so mac dinh
kinh dien — KHONG tinh chinh theo du lieu; khong dung RSI/BB/MACD):
1. DONCHIAN  — Turtle: vao khi close pha dinh 20 nen truoc, ra khi
   close pha day 10 nen truoc. Co che thoat rieng -> TAT stop cung 5%
   (chi giu sizing rui ro 2%/khoang 5% + phi nhu cac ban khac).
2. SUPERTREND — ATR(10) x 3: vao khi Supertrend chuyen len, ra khi
   chuyen xuong. Co che thoat rieng -> TAT stop cung 5% (nhu tren).
3. TSMOM     — Time-Series Momentum: ROC(60) cat len qua 0 thi vao,
   cat xuong qua 0 thi ra. Khong co stop rieng -> GIU stop cung 5%.
4. KELTNER   — vao khi close pha dai tren Keltner (EMA20 + 2*ATR10),
   ra khi close ve duoi EMA20. GIU stop cung 5%.
5. ICHIMOKU  — vao khi close pha len tren may (Senkou A/B) va
   Tenkan > Kijun; ra khi close pha xuong duoi may hoac Tenkan cat
   xuong Kijun. GIU stop cung 5%. (Chon Ichimoku thay vi phuong an
   Stochastic du phong — cai dat tron ven bang thu vien chuan.)

QUY UOC CHUNG (ke nguyen ban gop): quyet dinh o close nen i -> khop
OPEN nen i+1; phi 0,1%/chieu; sizing qty = min((equity*2%)/(entry*5%),
cash/(entry*(1+phi))); cuoi du lieu thanh ly o close nen cuoi.
Du lieu: BTC nen 1h gop tu 1m; 5 blue-chip nen ngay + danh muc chia
deu 20k/ma (combine_legs nhu backtest_stocks).

KIEM CHUNG DO BEN (bat buoc cho ung vien thang SMA o cap danh muc
theo lai/lo): chay lai tren HAI NUA cua so co phieu (nua 1:
2021-11-24 -> 2024-05-01, nua 2: 2024-05-01 -> 2026-11-25; cat theo
moc thoi gian 2024-05-01 UTC, chi bao van tinh tren toan bo lich su
de tranh lanh warm-up, von khoi diem lai 100k moi nua) kem moc MA
trong lab tren cung nua cua so. Thang ca hai nua moi co co so; thang
nho mot nua = an may theo giai doan. Dong thoi dem so ma thang SMA.

Xuat output/solo_lab/: results.json, summary.csv.
Chay: python3 solo_lab.py
"""
import csv
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backtest  # noqa: E402  (hang so FEE/RISK/STOP + load_signals)
import metrics as metrics_mod  # noqa: E402
from backtest_stocks import combine_legs  # noqa: E402
from new_strategy2 import (  # noqa: E402  (chi bao + tien ich da kiem chung)
    aggregate_1h, atr_wilder, donchian_high, donchian_low, iso,
    leg_exposure_pct, load_bars_vol, merged_ma_plain, metrics_for,
    sma_series)

BASE = os.path.dirname(os.path.abspath(__file__))
START_EQUITY = 100_000.0
SYMBOLS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"]
SPLIT_TS = int(datetime(2024, 5, 1, tzinfo=timezone.utc).timestamp())

# use_hard_stop: False voi ung vien co co che thoat rieng (Donchian,
# Supertrend) — tin hieu ra cua chinh chung thay stop cung; sizing/phi
# giu nguyen. True voi cac ung vien con lai (nhu MA plain cua ban gop).
CANDIDATES = {
    "DONCHIAN":   {"use_hard_stop": False,
                   "desc": "Turtle: close pha dinh 20 nen truoc -> vao; "
                           "close pha day 10 nen truoc -> ra"},
    "SUPERTREND": {"use_hard_stop": False,
                   "desc": "ATR(10) x 3: Supertrend chuyen len -> vao; "
                           "chuyen xuong -> ra"},
    "TSMOM":      {"use_hard_stop": True,
                   "desc": "ROC(60) cat len qua 0 -> vao; cat xuong "
                           "qua 0 -> ra"},
    "KELTNER":    {"use_hard_stop": True,
                   "desc": "Close pha dai tren EMA20 + 2*ATR10 -> vao; "
                           "close duoi EMA20 -> ra"},
    "ICHIMOKU":   {"use_hard_stop": True,
                   "desc": "Close pha len tren may + Tenkan > Kijun -> "
                           "vao; close duoi may hoac Tenkan cat xuong "
                           "Kijun -> ra"},
}


# ------------------------------------------------------------------ chi bao
def ema_series(values, n):
    out = [None] * len(values)
    if len(values) < n:
        return out
    seed = sum(values[:n]) / n
    out[n - 1] = seed
    k = 2.0 / (n + 1)
    prev = seed
    for i in range(n, len(values)):
        prev = values[i] * k + prev * (1 - k)
        out[i] = prev
    return out


def supertrend_events(bars, atr, period_mult=3.0):
    """Tra ve (entries:set idx, exits:dict idx->reason). Supertrend
    chuan: basic band = trung diem +- mult*ATR, final band ratchet,
    direction lật khi close pha final band cua nen truoc."""
    n = len(bars)
    entries, exits = set(), {}
    fub = flb = None
    direction = None  # 1 = up (gia tren supertrend), -1 = down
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
        if direction is None:
            direction = 1 if c > new_flb else -1
        elif c > fub:
            if direction != 1:
                entries.add(i)
            direction = 1
        elif c < flb:
            if direction == 1:
                exits[i] = "supertrend-down"
            direction = -1
        fub, flb = new_fub, new_flb
    return entries, exits


def donchian_events(bars):
    dh = donchian_high(bars, 20)
    dl = donchian_low(bars, 10)
    entries, exits = set(), {}
    for i in range(len(bars)):
        c = bars[i][4]
        if dh[i] is not None and c > dh[i]:
            entries.add(i)
        if dl[i] is not None and c < dl[i]:
            exits[i] = "donchian-exit"
    return entries, exits


def tsmom_events(bars, n=60):
    closes = [b[4] for b in bars]
    entries, exits = set(), {}
    for i in range(n + 1, len(bars)):
        roc_prev = closes[i - 1] / closes[i - 1 - n] - 1.0
        roc = closes[i] / closes[i - n] - 1.0
        if roc_prev <= 0 < roc:
            entries.add(i)
        elif roc_prev >= 0 > roc:
            exits[i] = "roc-cross-down"
    return entries, exits


def keltner_events(bars):
    closes = [b[4] for b in bars]
    ema20 = ema_series(closes, 20)
    atr10 = atr_wilder(bars, 10)
    entries, exits = set(), {}
    for i in range(1, len(bars)):
        if None in (ema20[i], atr10[i], ema20[i - 1], atr10[i - 1]):
            continue
        up = ema20[i] + 2.0 * atr10[i]
        up_prev = ema20[i - 1] + 2.0 * atr10[i - 1]
        if closes[i - 1] <= up_prev and closes[i] > up:
            entries.add(i)
        if closes[i - 1] >= ema20[i - 1] and closes[i] < ema20[i]:
            exits[i] = "close-below-ema20"
    return entries, exits


def _hh_ll(bars, i, n):
    """(dinh cao nhat, day thap nhat) cua n nen ket thuc tai nen i."""
    seg = bars[i - n + 1:i + 1]
    return max(b[2] for b in seg), min(b[3] for b in seg)


def ichimoku_events(bars):
    n = len(bars)
    tenkan = [None] * n
    kijun = [None] * n
    for i in range(n):
        if i >= 8:
            h, l = _hh_ll(bars, i, 9)
            tenkan[i] = (h + l) / 2.0
        if i >= 25:
            h, l = _hh_ll(bars, i, 26)
            kijun[i] = (h + l) / 2.0
    senkou_a = [None] * n  # (Tenkan+Kijun)/2 cua 26 nen truoc
    senkou_b = [None] * n  # (HH52+LL52)/2 cua 26 nen truoc
    for i in range(n):
        j = i - 26
        if j >= 25 and tenkan[j] is not None and kijun[j] is not None:
            senkou_a[i] = (tenkan[j] + kijun[j]) / 2.0
        if j >= 51:
            h, l = _hh_ll(bars, j, 52)
            senkou_b[i] = (h + l) / 2.0
    entries, exits = set(), {}
    closes = [b[4] for b in bars]
    for i in range(1, n):
        if None in (senkou_a[i], senkou_b[i], tenkan[i], kijun[i],
                    senkou_a[i - 1], senkou_b[i - 1]):
            continue
        top = max(senkou_a[i], senkou_b[i])
        bot = min(senkou_a[i], senkou_b[i])
        top_prev = max(senkou_a[i - 1], senkou_b[i - 1])
        bot_prev = min(senkou_a[i - 1], senkou_b[i - 1])
        if closes[i - 1] <= top_prev and closes[i] > top \
                and tenkan[i] > kijun[i]:
            entries.add(i)
        if (closes[i - 1] >= bot_prev and closes[i] < bot) or \
                (tenkan[i - 1] is not None and kijun[i - 1] is not None
                 and tenkan[i - 1] >= kijun[i - 1]
                 and tenkan[i] < kijun[i]):
            exits[i] = "ichimoku-exit"
    return entries, exits


def ma_events(bars):
    """Su kien SMA 20/50 trong lab (moc MA cho kiem chung + nua cua so;
    new_strategy2 da chung minh khop tuyet doi MA plain cua ban gop)."""
    closes = [b[4] for b in bars]
    s20 = sma_series(closes, 20)
    s50 = sma_series(closes, 50)
    entries, exits = set(), {}
    for i in range(1, len(bars)):
        if None in (s20[i - 1], s50[i - 1], s20[i], s50[i]):
            continue
        if s20[i - 1] <= s50[i - 1] and s20[i] > s50[i]:
            entries.add(i)
        elif s20[i - 1] >= s50[i - 1] and s20[i] < s50[i]:
            exits[i] = "sma-cross-down"
    return entries, exits


def candidate_events(name, bars):
    if name == "DONCHIAN":
        return donchian_events(bars)
    if name == "SUPERTREND":
        return supertrend_events(bars, atr_wilder(bars, 10))
    if name == "TSMOM":
        return tsmom_events(bars)
    if name == "KELTNER":
        return keltner_events(bars)
    if name == "ICHIMOKU":
        return ichimoku_events(bars)
    raise ValueError(name)


# ---------------------------------------------------------------- mo phong
def simulate_solo(bars, entry_idx, exit_idx, use_hard_stop, start_equity,
                  label):
    """Cung quy uoc voi backtest.simulate cua ban B (sizing/phi/khop
    open nen ke), nhung nhan su kien theo chi so nen va cho phep TAT
    stop cung 5% (ung vien co co che thoat rieng). Stop cung — khi
    bat — cham low thi thoat o gia stop (gap qua thi o open), chi tu
    nen sau nen vao."""
    fee = backtest.FEE_PCT / 100.0
    cash = start_equity
    qty = 0.0
    entry_price = entry_ts = entry_bar = None
    entry_cost = 0.0
    stop_price = None
    pending_entry = False
    pending_exit = None
    trades = []
    equity_series = []

    def close_position(price, ts, reason):
        nonlocal cash, qty, entry_price, entry_ts, entry_bar, stop_price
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
        entry_price = entry_ts = entry_bar = stop_price = None

    for i, (t, o, h, l, c) in enumerate(bars):
        # 1) khop lenh cho o open (thoat truoc, vao sau)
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
                stop_price = o * (1 - backtest.STOP_PCT / 100.0)
        pending_entry = False
        # 2) stop cung trong nen
        if use_hard_stop and qty > 0.0 and entry_bar is not None \
                and i > entry_bar and l <= stop_price:
            px = o if o < stop_price else stop_price
            close_position(px, t, "stop-loss")
        # 3) quyet dinh o close cho nen ke
        if i in exit_idx and qty > 0.0:
            pending_exit = exit_idx[i]
        if i in entry_idx:
            pending_entry = True
        # 4) mark-to-market
        equity_series.append((t, cash + qty * c))

    if qty > 0.0:
        t, _, _, _, c = bars[-1]
        close_position(c, t, "end-of-data")
        equity_series[-1] = (t, cash)
    return equity_series, trades


def slice_events(bars_full, bars_slice, entry_idx, exit_idx):
    """Chuyen su kien (theo chi so tren bars_full) sang chi so tren
    bars_slice theo timestamp; chi giu su kien ma nen quyet dinh nam
    trong slice va con nen ke de khop."""
    idx = {b[0]: i for i, b in enumerate(bars_slice)}
    e_out, x_out = set(), {}
    for i in entry_idx:
        j = idx.get(bars_full[i][0])
        if j is not None and j + 1 < len(bars_slice):
            e_out.add(j)
    for i, r in exit_idx.items():
        j = idx.get(bars_full[i][0])
        if j is not None and j + 1 < len(bars_slice):
            x_out[j] = r
    return e_out, x_out


# ------------------------------------------------------------------ tien ich
def run_metrics(series, trades, bars, bench, bpy, capital,
                exposure_override=None):
    return metrics_for(series, trades, bars, bench, bpy, capital,
                       exposure_override=exposure_override)


def slim(m):
    keys = ("total_return_pct", "max_drawdown_pct", "sharpe", "sortino",
            "profit_factor", "trades", "win_rate_pct", "exposure_pct",
            "total_fees_usd")
    return {k: m[k] for k in keys}


def main():
    out_dir = os.path.join(BASE, "output", "solo_lab")
    os.makedirs(out_dir, exist_ok=True)
    results = {
        "meta": {
            "question": "Co chien luoc solo (don le, khong ensemble, "
                        "khong phai cua bai Topic 4) nao thang MA "
                        "Crossover SMA 20/50 plain khong?",
            "ichimoku_chosen": "Ung vien 5 chon ICHIMOKU (khong dung "
                               "phuong an Stochastic du phong).",
            "candidates": {k: v["desc"] for k, v in CANDIDATES.items()},
            "hard_stop_rule": "Donchian va Supertrend co co che thoat "
                              "rieng -> tat stop cung 5% (sizing/phi "
                              "giu nguyen); TSMOM/Keltner/Ichimoku giu "
                              "stop cung nhu MA plain.",
            "assumptions": {
                "start_equity": START_EQUITY,
                "fee_pct_per_side": backtest.FEE_PCT,
                "risk_pct_per_trade": backtest.RISK_PCT,
                "stop_loss_pct_for_sizing": backtest.STOP_PCT,
                "execution": "signal at close of bar i, fill at open of bar i+1",
                "long_only": True,
                "params": "mac dinh kinh dien, khong tinh chinh",
                "btc_timeframe": "1h aggregated from 1m (same frame as "
                                 "ensemble v1/v2; merged BTC MA plain is "
                                 "1m — different frame, not comparable)",
                "bars_per_year": {"stocks_daily": 252, "btc_1h": 365 * 24},
                "split_ts": SPLIT_TS,
                "split_note": "Hai nua cua so co phieu cat tai "
                              "2024-05-01 UTC; chi bao tinh tren toan bo "
                              "lich su (khong lanh warm-up), von khoi "
                              "diem lai 100k moi nua.",
            },
            "ma_plain_reference_merged": {},
        },
        "assets": {},
        "split_window_check": {},
    }
    summary_rows = []

    # ---- tai du lieu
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

    # ---- moc MA plain cua ban gop (de doi chieu)
    for name in ["BTC"] + SYMBOLS + ["PORTFOLIO"]:
        results["meta"]["ma_plain_reference_merged"][name] = \
            merged_ma_plain(name)

    # ---- KIEM CHUNG engine: su kien MA trong lab + stop cung phai
    # khop MA plain cua ban gop tren co phieu (khung ngay).
    verification = {}
    for sym in SYMBOLS:
        b = stock_data[sym]
        bench = (b[-1][4] - b[0][4]) / b[0][4] * 100.0
        e, x = ma_events(b)
        s, t = simulate_solo(b, e, x, True, START_EQUITY, f"{sym}-MA-CHK")
        m = run_metrics(s, t, b, bench, 252, START_EQUITY)
        ref = merged_ma_plain(sym)
        ok = (m["total_return_pct"] == ref["total_return_pct"]
              and m["trades"] == ref["trades"])
        verification[sym] = {"lab_ma": slim(m), "merged_ma_plain": ref,
                             "match": ok}
        print(f"[chk] {sym} lab-MA {m['total_return_pct']:+.2f}% lenh "
              f"{m['trades']} | merged MA plain "
              f"{ref['total_return_pct']:+.2f}% lenh {ref['trades']} | "
              f"match={ok}")
    results["meta"]["verification_lab_ma_vs_merged"] = verification

    # ---- chay toan cua so: tung tai san + danh muc
    events_cache = {}   # (candidate, asset) -> (entries, exits) tren full bars
    leg_series = {c: [] for c in CANDIDATES}
    leg_trades = {c: [] for c in CANDIDATES}
    leg_expo = {c: [] for c in CANDIDATES}
    leg_start = START_EQUITY / len(SYMBOLS)

    for name, bars, bench, bpy, tf in assets_def:
        entry = {"timeframe": tf, "bars": len(bars),
                 "from": iso(bars[0][0]), "to": iso(bars[-1][0]),
                 "benchmark_pct": round(bench, 2),
                 "ma_plain_merged": merged_ma_plain(name),
                 "candidates": {}}
        if name == "BTC":
            e, x = ma_events(bars)
            s, t = simulate_solo(bars, e, x, True, START_EQUITY, "BTC-MA-1H")
            entry["ma_lab_same_frame_1h"] = slim(
                run_metrics(s, t, bars, bench, bpy, START_EQUITY))
            print(f"[solo] BTC    MA-1h(lab)  "
                  f"{entry['ma_lab_same_frame_1h']['total_return_pct']:+8.2f}%  "
                  f"DD {entry['ma_lab_same_frame_1h']['max_drawdown_pct']:7.2f}%  "
                  f"lenh {entry['ma_lab_same_frame_1h']['trades']}")
        for cname, cfg in CANDIDATES.items():
            e, x = candidate_events(cname, bars)
            events_cache[(cname, name)] = (e, x)
            s, t = simulate_solo(bars, e, x, cfg["use_hard_stop"],
                                 START_EQUITY, f"{name}-{cname}")
            m = run_metrics(s, t, bars, bench, bpy, START_EQUITY)
            entry["candidates"][cname] = slim(m)
            summary_rows.append({"asset": name, "candidate": cname,
                                 **slim(m)})
            print(f"[solo] {name:6s} {cname:10s} "
                  f"{m['total_return_pct']:+8.2f}%  DD "
                  f"{m['max_drawdown_pct']:7.2f}%  Sharpe {m['sharpe']}  "
                  f"PF {m['profit_factor']}  lenh {m['trades']:3d}  "
                  f"win {m['win_rate_pct']:5.1f}%  expo {m['exposure_pct']}%")
            if name in stock_data:
                s2, t2 = simulate_solo(bars, e, x, cfg["use_hard_stop"],
                                       leg_start, f"{name}-{cname}")
                leg_series[cname].append(dict(s2))
                leg_trades[cname].extend(t2)
                leg_expo[cname].append(leg_exposure_pct(t2, bars))
        results["assets"][name] = entry

    # ---- danh muc chia deu
    ref_bars = stock_data[SYMBOLS[0]]
    port_bench = round(sum(results["assets"][s]["benchmark_pct"]
                           for s in SYMBOLS) / len(SYMBOLS), 2)
    ma_port = merged_ma_plain("PORTFOLIO")
    pentry = {"timeframe": "1d", "bars": len(ref_bars),
              "from": iso(ref_bars[0][0]), "to": iso(ref_bars[-1][0]),
              "benchmark_pct": port_bench, "ma_plain_merged": ma_port,
              "candidates": {}}
    winners = []
    for cname in CANDIDATES:
        combined = combine_legs(leg_series[cname], leg_start)
        expo = round(sum(leg_expo[cname]) / len(SYMBOLS), 2)
        m = run_metrics(combined, leg_trades[cname], ref_bars, port_bench,
                        252, START_EQUITY, exposure_override=expo)
        pentry["candidates"][cname] = slim(m)
        summary_rows.append({"asset": "PORTFOLIO", "candidate": cname,
                             **slim(m)})
        beat_ret = m["total_return_pct"] > ma_port["total_return_pct"]
        if beat_ret:
            winners.append(cname)
        print(f"[solo] PORTFOLIO {cname:10s} "
              f"{m['total_return_pct']:+8.2f}%  DD "
              f"{m['max_drawdown_pct']:7.2f}%  Sharpe {m['sharpe']}  "
              f"PF {m['profit_factor']}  lenh {m['trades']:3d}  "
              f"| thang MA ve lai: {beat_ret}")
    results["assets"]["PORTFOLIO"] = pentry

    # ---- dem so ma thang MA (toan cua so, theo lai/lo)
    win_counts = {}
    for cname in CANDIDATES:
        cnt = 0
        for sym in SYMBOLS:
            cand = results["assets"][sym]["candidates"][cname]
            ref = results["assets"][sym]["ma_plain_merged"]
            if cand["total_return_pct"] > ref["total_return_pct"]:
                cnt += 1
        win_counts[cname] = cnt
    results["meta"]["symbols_beating_ma_full_window"] = win_counts
    print(f"[solo] so ma thang MA (toan cua so): {win_counts}")
    print(f"[solo] ung vien thang MA cap danh muc (lai/lo): {winners}")

    # ---- KIEM CHUNG CHIA DOI CUA SO cho ung vien thang danh muc
    halves = {"H1": lambda b: [x for x in b if x[0] < SPLIT_TS],
              "H2": lambda b: [x for x in b if x[0] >= SPLIT_TS]}
    for cname in winners:
        cfg = CANDIDATES[cname]
        check = {"candidate": cname, "halves": {}}
        for hname, pick in halves.items():
            leg_s, leg_t, leg_e = [], [], []
            per_sym = {}
            for sym in SYMBOLS:
                full = stock_data[sym]
                bars_h = pick(full)
                bench_h = (bars_h[-1][4] - bars_h[0][4]) / bars_h[0][4] * 100.0
                e, x = slice_events(full, bars_h, *events_cache[(cname, sym)])
                s, t = simulate_solo(bars_h, e, x, cfg["use_hard_stop"],
                                     START_EQUITY, f"{sym}-{cname}-{hname}")
                m_c = run_metrics(s, t, bars_h, bench_h, 252, START_EQUITY)
                em, xm = ma_events(full)
                em, xm = slice_events(full, bars_h, em, xm)
                s_m, t_m = simulate_solo(bars_h, em, xm, True,
                                         START_EQUITY, f"{sym}-MA-{hname}")
                m_ma = run_metrics(s_m, t_m, bars_h, bench_h, 252,
                                   START_EQUITY)
                per_sym[sym] = {"candidate": slim(m_c), "ma_lab": slim(m_ma),
                                "buy_and_hold_pct": round(bench_h, 2),
                                "beats_ma": m_c["total_return_pct"]
                                > m_ma["total_return_pct"]}
                s2, t2 = simulate_solo(bars_h, e, x, cfg["use_hard_stop"],
                                       leg_start, f"{sym}-{cname}-{hname}")
                leg_s.append(dict(s2))
                leg_t.extend(t2)
                leg_e.append(leg_exposure_pct(t2, bars_h))
                # chan MA cho danh muc nua cua so
                s3, t3 = simulate_solo(bars_h, em, xm, True, leg_start,
                                       f"{sym}-MA-{hname}")
                if hname == "H1":
                    pass
                per_sym[sym]["_ma_leg"] = (dict(s3), t3,
                                           leg_exposure_pct(t3, bars_h))
            combined = combine_legs(leg_s, leg_start)
            expo = round(sum(leg_e) / len(SYMBOLS), 2)
            bh_h = round(sum(per_sym[s]["buy_and_hold_pct"]
                             for s in SYMBOLS) / len(SYMBOLS), 2)
            m_port = run_metrics(combined, leg_t, pick(ref_bars), bh_h,
                                 252, START_EQUITY, exposure_override=expo)
            ma_legs_s = [per_sym[s]["_ma_leg"][0] for s in SYMBOLS]
            ma_legs_t = [tr for s in SYMBOLS for tr in per_sym[s]["_ma_leg"][1]]
            ma_expo = round(sum(per_sym[s]["_ma_leg"][2]
                                for s in SYMBOLS) / len(SYMBOLS), 2)
            combined_ma = combine_legs(ma_legs_s, leg_start)
            m_port_ma = run_metrics(combined_ma, ma_legs_t, pick(ref_bars),
                                    bh_h, 252, START_EQUITY,
                                    exposure_override=ma_expo)
            for s in SYMBOLS:
                del per_sym[s]["_ma_leg"]
            n_beat = sum(1 for s in SYMBOLS if per_sym[s]["beats_ma"])
            check["halves"][hname] = {
                "portfolio_candidate": slim(m_port),
                "portfolio_ma_lab": slim(m_port_ma),
                "buy_and_hold_pct": bh_h,
                "beats_ma_portfolio": m_port["total_return_pct"]
                > m_port_ma["total_return_pct"],
                "symbols_beating_ma": n_beat,
                "per_symbol": per_sym,
            }
            summary_rows.append({"asset": f"PORTFOLIO_{hname}",
                                 "candidate": cname, **slim(m_port)})
            summary_rows.append({"asset": f"PORTFOLIO_{hname}",
                                 "candidate": "MA_LAB", **slim(m_port_ma)})
            print(f"[split] {cname} {hname}: ung vien "
                  f"{m_port['total_return_pct']:+.2f}% vs MA "
                  f"{m_port_ma['total_return_pct']:+.2f}% | thang "
                  f"{n_beat}/5 ma")
        check["beats_ma_both_halves"] = all(
            check["halves"][h]["beats_ma_portfolio"] for h in halves)
        results["split_window_check"][cname] = check

    with open(os.path.join(out_dir, "results.json"), "w",
              encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    with open(os.path.join(out_dir, "summary.csv"), "w", newline="",
              encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["asset", "candidate",
                                          "total_return_pct",
                                          "max_drawdown_pct", "sharpe",
                                          "sortino", "profit_factor",
                                          "trades", "win_rate_pct",
                                          "exposure_pct", "total_fees_usd"])
        w.writeheader()
        w.writerows(summary_rows)
    print(f"[solo] -> {out_dir}/results.json, summary.csv")


if __name__ == "__main__":
    main()
