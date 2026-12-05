#!/usr/bin/env python3
"""Chien luoc MOI "Trend-Pullback Ensemble" cho flink-topic4-merged.

Thay bo 3 chien luoc goc cua Topic 4 (MA / RSI / BB chay doc lap) bang
MOT ensemble bo phieu nhu cach bai Gaddam tron nhieu strategy, nhung:
- "confidence" khong con la so gan cung (0,6-0,7) ma la STRENGTH do that
  tai diem cat (khoang cach % giua hai duong, do doc histogram MACD,
  so diem RSI vuot nguong) — ghi vao log tin hieu.
- Them MACD — chi bao bai goc nhac toi trong muc mo rong ma chua tung
  dung — lam mot phieu rieng.

Thiet ke (long-only):
- Chi bao: EMA20, EMA50, SMA200, MACD(12,26,9), RSI(14) Wilder, ATR(14)
  Wilder.
- Regime: close > SMA200 = uptrend (chi xet mua).
- 3 PHIEU su kien (cat, khong phai trang thai):
  * Trend:    EMA20 cat len EMA50.
              strength = (EMA20-EMA50)/close * 100 (%).
  * Momentum: MACD cat len signal (histogram chuyen - sang +).
              strength = (hist[i]-hist[i-1])/close * 100 (%).
  * Pullback: RSI Wilder cat len qua 50 KHI close > SMA200.
              strength = RSI - 50 (diem).
- VAO: trong cua so 3 nen lien tiep xuat hien >= N phieu KHAC NHAU
  (mac dinh N=2) va regime up tai nen quyet dinh -> mua o OPEN nen ke.
  Chi phat tin hieu khi dieu kien chuyen tu chua-dat sang dat (tranh
  phat lap khi cua so con giu du phieu).
- THOAT (su kien dau tien xay ra, khop open nen ke):
  EMA20 cat xuong EMA50 / MACD cat xuong signal / close cat xuong
  SMA200 (gay regime). Cong stop trong nen: stop cung 5% duoi gia vao
  (cung la khoang stop de tinh sizing) va TRAILING stop 3*ATR(14) tinh
  tu dinh ke tu khi vao lenh (stop cho nen i chi dung dinh/ATR den het
  nen i-1 — khong nhin truoc trong nen).

Quy uoc backtest KEO NGUYEN tu ban da hieu chinh (backtest.py):
- Phi 0,1%/chieu; sizing rui ro 2% equity / khoang stop 5%;
  qty = min((equity*2%)/(entry*5%), cash/(entry*(1+phi))).
- Tin hieu o close nen i -> khop OPEN nen i+1; stop trong nen cham low
  thi thoat o gia stop (gap qua stop thi thoat o open); cuoi du lieu
  thanh ly o close nen cuoi.
- BTC: gop nen 1m thanh nen 1 GIO (SMA200 gio) — KHAC khung 1m cua cac
  so cu, README co ghi ro khi doi chieu.

4 cau hinh chay doi chung (chong cherry-picking):
- MAIN:        2/3 phieu + regime + trailing ATR.
- A_3OF3:      3/3 phieu + regime + trailing ATR.
- B_NO_REGIME: 2/3 phieu, TAT regime (khong dung SMA200 o bat cu dau:
               khong loc vao, phieu Pullback khong can gia tren SMA200,
               khong thoat theo gay SMA200) + trailing ATR.
- C_NO_TRAIL:  2/3 phieu + regime, TAT trailing ATR (chi thoat theo
               su kien + stop cung 5%).

Xuat output/new_strategy/: results.json, summary.csv,
signals_<ASSET>.jsonl (cau hinh MAIN), trades_<ASSET>_<CONFIG>.csv.

Chay: python3 new_strategy.py
"""
import csv
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backtest  # noqa: E402  (load_bars + hang so FEE/RISK/STOP)
import metrics as metrics_mod  # noqa: E402

BASE = os.path.dirname(os.path.abspath(__file__))
START_EQUITY = 100_000.0
SYMBOLS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"]
TRAIL_ATR_MULT = 3.0
VOTE_WINDOW = 3

CONFIGS = {
    "MAIN":        {"threshold": 2, "regime": True,  "trailing": True},
    "A_3OF3":      {"threshold": 3, "regime": True,  "trailing": True},
    "B_NO_REGIME": {"threshold": 2, "regime": False, "trailing": True},
    "C_NO_TRAIL":  {"threshold": 2, "regime": True,  "trailing": False},
}


# ---------------------------------------------------------------- chi bao
def sma_series(values, n):
    out = [None] * len(values)
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= n:
            s -= values[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def ema_series(values, n):
    """EMA seed bang SMA cua n gia tri dau (chuan thong dung)."""
    out = [None] * len(values)
    if len(values) < n:
        return out
    prev = sum(values[:n]) / n
    out[n - 1] = prev
    k = 2.0 / (n + 1)
    for i in range(n, len(values)):
        prev = values[i] * k + prev * (1 - k)
        out[i] = prev
    return out


def rsi_wilder(closes, n=14):
    out = [None] * len(closes)
    if len(closes) <= n:
        return out
    avg_g = sum(max(closes[i] - closes[i - 1], 0.0) for i in range(1, n + 1)) / n
    avg_l = sum(max(closes[i - 1] - closes[i], 0.0) for i in range(1, n + 1)) / n
    out[n] = 100.0 if avg_l == 0 else 100.0 - 100.0 / (1.0 + avg_g / avg_l)
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        avg_g = (avg_g * (n - 1) + max(d, 0.0)) / n
        avg_l = (avg_l * (n - 1) + max(-d, 0.0)) / n
        out[i] = 100.0 if avg_l == 0 else 100.0 - 100.0 / (1.0 + avg_g / avg_l)
    return out


def atr_wilder(bars, n=14):
    out = [None] * len(bars)
    if len(bars) <= n:
        return out
    trs = []
    for i in range(1, len(bars)):
        h, l, pc = bars[i][2], bars[i][3], bars[i - 1][4]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    atr = sum(trs[:n]) / n
    out[n] = atr
    for i in range(n + 1, len(bars)):
        atr = (atr * (n - 1) + trs[i - 1]) / n
        out[i] = atr
    return out


def macd_series(closes, fast=12, slow=26, signal_n=9):
    ef = ema_series(closes, fast)
    es = ema_series(closes, slow)
    line = [None] * len(closes)
    for i in range(len(closes)):
        if ef[i] is not None and es[i] is not None:
            line[i] = ef[i] - es[i]
    idx = [i for i, v in enumerate(line) if v is not None]
    sig = [None] * len(closes)
    if len(idx) > signal_n:
        vals = [line[i] for i in idx]
        esig = ema_series(vals, signal_n)
        for j, i in enumerate(idx):
            sig[i] = esig[j]
    hist = [None] * len(closes)
    for i in range(len(closes)):
        if line[i] is not None and sig[i] is not None:
            hist[i] = line[i] - sig[i]
    return line, sig, hist


def compute_indicators(bars):
    closes = [b[4] for b in bars]
    line, sig, hist = macd_series(closes)
    return {
        "ema20": ema_series(closes, 20),
        "ema50": ema_series(closes, 50),
        "sma200": sma_series(closes, 200),
        "macd": line, "macd_signal": sig, "macd_hist": hist,
        "rsi": rsi_wilder(closes, 14),
        "atr": atr_wilder(bars, 14),
    }


# ------------------------------------------------------- phieu + tin hieu
def generate_votes(bars, ind, cfg):
    """Tra ve votes[i] = list[(loai, strength)] tai nen i (su kien cat)."""
    closes = [b[4] for b in bars]
    e20, e50, s200 = ind["ema20"], ind["ema50"], ind["sma200"]
    hist, rsi = ind["macd_hist"], ind["rsi"]
    votes = [[] for _ in bars]
    for i in range(1, len(bars)):
        c = closes[i]
        if None not in (e20[i - 1], e50[i - 1], e20[i], e50[i]):
            if e20[i - 1] <= e50[i - 1] and e20[i] > e50[i]:
                votes[i].append(("TREND", (e20[i] - e50[i]) / c * 100.0))
        if hist[i - 1] is not None and hist[i] is not None:
            if hist[i - 1] <= 0 and hist[i] > 0:
                votes[i].append(("MOMENTUM", (hist[i] - hist[i - 1]) / c * 100.0))
        if rsi[i - 1] is not None and rsi[i] is not None:
            if rsi[i - 1] <= 50 and rsi[i] > 50:
                if not cfg["regime"] or (s200[i] is not None and c > s200[i]):
                    votes[i].append(("PULLBACK", rsi[i] - 50.0))
    return votes


def generate_entries(bars, ind, votes, cfg):
    """entries: dict bar_idx -> chi tiet tin hieu vao (quyet dinh o close
    nen do, khop open nen ke). Phat khi dieu kien chuyen chua-dat -> dat."""
    closes = [b[4] for b in bars]
    s200 = ind["sma200"]
    entries = {}
    prev_ok = False
    for i in range(len(bars)):
        seen = {}
        for j in range(max(0, i - VOTE_WINDOW + 1), i + 1):
            for kind, strength in votes[j]:
                seen[kind] = (j, strength)  # phieu moi nhat cua tung loai
        regime_ok = True
        if cfg["regime"]:
            regime_ok = s200[i] is not None and closes[i] > s200[i]
        ok = len(seen) >= cfg["threshold"] and regime_ok
        if ok and not prev_ok:
            entries[i] = {
                "bar": i, "ts": bars[i][0],
                "votes": [{"type": k, "bar_offset": i - j,
                           "strength": round(s, 4)}
                          for k, (j, s) in sorted(seen.items())],
                "total_strength": round(sum(s for _, s in seen.values()), 4),
            }
        prev_ok = ok
    return entries


def generate_exit_events(bars, ind, cfg):
    """exit_events: dict bar_idx -> ly do (su kien cat xuong)."""
    closes = [b[4] for b in bars]
    e20, e50, s200 = ind["ema20"], ind["ema50"], ind["sma200"]
    hist = ind["macd_hist"]
    events = {}
    for i in range(1, len(bars)):
        if None not in (e20[i - 1], e50[i - 1], e20[i], e50[i]):
            if e20[i - 1] >= e50[i - 1] and e20[i] < e50[i]:
                events.setdefault(i, "ema-cross-down")
                continue
        if hist[i - 1] is not None and hist[i] is not None:
            if hist[i - 1] >= 0 and hist[i] < 0:
                events.setdefault(i, "macd-cross-down")
                continue
        if cfg["regime"] and s200[i - 1] is not None and s200[i] is not None:
            if closes[i - 1] >= s200[i - 1] and closes[i] < s200[i]:
                events.setdefault(i, "regime-break")
    return events


# ---------------------------------------------------------------- mo phong
def simulate_new(bars, ind, entries, exit_events, cfg, start_equity, label):
    """Cung sizing/phi/khop lenh voi backtest.simulate cua ban B, cong:
    thoat theo su kien (open nen ke) + trailing stop 3*ATR (trong nen)."""
    fee = backtest.FEE_PCT / 100.0
    cash = start_equity
    qty = 0.0
    entry_price = entry_ts = entry_bar = None
    entry_cost = 0.0
    fixed_stop = None
    peak_high = None
    pending_entry = None
    pending_exit = None
    trades = []
    equity_series = []
    atr = ind["atr"]

    def close_position(price, ts, reason):
        nonlocal cash, qty, entry_price, entry_ts, entry_bar
        nonlocal fixed_stop, peak_high
        gross = qty * price
        f = gross * fee
        cash += gross - f
        trades.append({
            "mode": label, "strategy": "ENSEMBLE",
            "entry_ts": entry_ts, "entry_price": round(entry_price, 2),
            "exit_ts": ts, "exit_price": round(price, 2),
            "qty": round(qty, 6), "pnl": round((gross - f) - entry_cost, 2),
            "reason": reason,
        })
        qty = 0.0
        entry_price = entry_ts = entry_bar = fixed_stop = peak_high = None

    for i, (t, o, h, l, c) in enumerate(bars):
        # 1) khop lenh cho o open (thoat truoc, vao sau)
        if pending_exit is not None and qty > 0.0:
            close_position(o, t, pending_exit)
        pending_exit = None
        if pending_entry is not None and qty == 0.0:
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
                fixed_stop = o * (1 - backtest.STOP_PCT / 100.0)
                peak_high = h
        pending_entry = None
        # 2) stop trong nen (chi tu nen sau nen vao; stop cua nen i dung
        #    dinh + ATR den het nen i-1)
        if qty > 0.0 and entry_bar is not None and i > entry_bar:
            active = fixed_stop
            reason = "stop-loss"
            if cfg["trailing"] and atr[i - 1] is not None and peak_high is not None:
                tstop = peak_high - TRAIL_ATR_MULT * atr[i - 1]
                if tstop > active:
                    active = tstop
                    reason = "trailing-atr"
            if l <= active:
                px = o if o < active else active
                close_position(px, t, reason)
            else:
                peak_high = max(peak_high, h)
        # 3) quyet dinh o close: su kien thoat + tin hieu vao cho nen ke
        if i in exit_events and qty > 0.0:
            pending_exit = exit_events[i]
        if i in entries:
            pending_entry = entries[i]
        # 4) mark-to-market
        equity_series.append((t, cash + qty * c))

    if qty > 0.0:
        t, _, _, _, c = bars[-1]
        close_position(c, t, "end-of-data")
        equity_series[-1] = (t, cash)
    return equity_series, trades


# ------------------------------------------------------------------ tien ich
def aggregate_1h(bars):
    buckets = {}
    order = []
    for t, o, h, l, c in bars:
        k = t // 3600 * 3600
        if k not in buckets:
            buckets[k] = [k, o, h, l, c]
            order.append(k)
        else:
            b = buckets[k]
            b[2] = max(b[2], h)
            b[3] = min(b[3], l)
            b[4] = c
    return [tuple(buckets[k]) for k in order]


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_asset(bars, cfg, start_equity, label):
    ind = compute_indicators(bars)
    votes = generate_votes(bars, ind, cfg)
    entries = generate_entries(bars, ind, votes, cfg)
    exits = generate_exit_events(bars, ind, cfg)
    series, trades = simulate_new(bars, ind, entries, exits, cfg,
                                  start_equity, label)
    return series, trades, entries, ind, votes


def metrics_for(series, trades, bars, benchmark_pct, bars_per_year, capital,
                exposure_override=None):
    idx = {b[0]: i for i, b in enumerate(bars)}
    return metrics_mod.compute_metrics(series, trades, idx, benchmark_pct,
                                       bars_per_year, capital,
                                       exposure_override=exposure_override)


def leg_exposure_pct(trades, bars):
    """Exposure cua mot chan = tong so nen nam giu / tong so nen (%),
    dung ngu nghia cua backtest_merged cho danh muc."""
    idx = {b[0]: i for i, b in enumerate(bars)}
    hb = 0
    for t in trades:
        ei, xi = idx.get(t["entry_ts"]), idx.get(t["exit_ts"])
        if ei is not None and xi is not None:
            hb += max(0, xi - ei)
    return hb / len(bars) * 100.0 if bars else 0.0


def plain_comparison(asset):
    """So plain MA/RSI/BB/COMBINED tu output/merged/results.json cua ban gop."""
    path = os.path.join(BASE, "output", "merged", "results.json")
    with open(path, encoding="utf-8") as f:
        merged = json.load(f)
    out = {}
    modes = merged["assets"][asset]["modes"]
    keys = ("total_return_pct", "max_drawdown_pct", "sharpe", "sortino",
            "profit_factor", "trades", "win_rate_pct", "exposure_pct")
    for m in ("MA", "RSI", "BB", "COMBINED"):
        p = modes[m]["plain"]
        out[m] = {k: p.get(k) for k in keys}
    return out


def write_trades(path, trades):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["mode", "strategy", "entry_ts",
                                          "entry_price", "exit_ts",
                                          "exit_price", "qty", "pnl",
                                          "reason"])
        w.writeheader()
        w.writerows(trades)


# ---------------------------------------------------------------------- main
def main():
    out_dir = os.path.join(BASE, "output", "new_strategy")
    os.makedirs(out_dir, exist_ok=True)
    results = {
        "meta": {
            "strategy": "Trend-Pullback Ensemble",
            "design": {
                "indicators": "EMA20, EMA50, SMA200, MACD(12,26,9), "
                              "RSI(14) Wilder, ATR(14) Wilder",
                "votes": "TREND (EMA20 cat len EMA50), MOMENTUM (MACD cat "
                         "len signal), PULLBACK (RSI cat len qua 50 khi "
                         "gia tren SMA200) — deu la su kien cat",
                "entry": ">= threshold phieu khac nhau trong cua so 3 nen "
                         "+ regime up (close > SMA200) -> open nen ke",
                "exits": "EMA20 cat xuong EMA50 / MACD cat xuong signal / "
                         "close cat xuong SMA200 / stop cung 5% / "
                         "trailing 3*ATR(14) tu dinh",
                "strength": "do that tai diem cat, ghi trong signals_*.jsonl",
            },
            "configs": CONFIGS,
            "assumptions": {
                "start_equity": START_EQUITY, "fee_pct_per_side": backtest.FEE_PCT,
                "risk_pct_per_trade": backtest.RISK_PCT,
                "stop_loss_pct": backtest.STOP_PCT,
                "execution": "signal at close of bar i, fill at open of bar i+1",
                "long_only": True,
                "btc_timeframe": "1h aggregated from 1m (old merged BTC "
                                 "numbers are 1m — different timeframe)",
                "bars_per_year": {"stocks_daily": 252, "btc_1h": 365 * 24},
            },
        },
        "assets": {},
    }
    summary_rows = []

    # ---- BTC: gop 1m -> 1h
    raw = backtest.load_bars(os.path.join(BASE, "data", "btc_1m.csv"))
    btc_bars = aggregate_1h(raw)
    btc_bench = (raw[-1][4] - raw[0][4]) / raw[0][4] * 100.0
    assets_def = [("BTC", btc_bars, btc_bench, 365 * 24, "1h (gop tu 1m)")]
    stock_bars = {}
    for sym in SYMBOLS:
        b = backtest.load_bars(os.path.join(BASE, "data", "stocks", f"{sym}.csv"))
        stock_bars[sym] = b
        bench = (b[-1][4] - b[0][4]) / b[0][4] * 100.0
        assets_def.append((sym, b, bench, 252, "1d"))

    leg_series = {c: [] for c in CONFIGS}
    leg_trades = {c: [] for c in CONFIGS}
    leg_expo = {c: [] for c in CONFIGS}
    leg_start = START_EQUITY / len(SYMBOLS)

    for name, bars, bench, bpy, tf in assets_def:
        entry = {"timeframe": tf, "bars": len(bars),
                 "from": iso(bars[0][0]), "to": iso(bars[-1][0]),
                 "benchmark_pct": round(bench, 2), "configs": {},
                 "comparison_plain_merged": plain_comparison(name)}
        for cname, cfg in CONFIGS.items():
            series, trades, entries, ind, votes = run_asset(
                bars, cfg, START_EQUITY, f"{name}-{cname}")
            m = metrics_for(series, trades, bars, bench, bpy, START_EQUITY)
            entry["configs"][cname] = m
            write_trades(os.path.join(out_dir, f"trades_{name}_{cname}.csv"),
                         trades)
            summary_rows.append({"asset": name, "config": cname, **{
                k: m[k] for k in ("total_return_pct", "max_drawdown_pct",
                                  "sharpe", "sortino", "profit_factor",
                                  "trades", "win_rate_pct", "exposure_pct",
                                  "total_fees_usd")}})
            print(f"[ens] {name:6s} {cname:11s} lai/lo {m['total_return_pct']:+8.2f}%  "
                  f"DD {m['max_drawdown_pct']:7.2f}%  Sharpe {m['sharpe']}  "
                  f"PF {m['profit_factor']}  lenh {m['trades']:3d}  "
                  f"win {m['win_rate_pct']:5.1f}%  expo {m['exposure_pct']}%")
            if cname == "MAIN":
                with open(os.path.join(out_dir, f"signals_{name}.jsonl"),
                          "w", encoding="utf-8") as f:
                    for i in sorted(entries):
                        e = entries[i]
                        f.write(json.dumps({
                            "ts": e["ts"], "iso": iso(e["ts"]),
                            "symbol": name, "strategy": "ENSEMBLE",
                            "side": "BUY", "price": bars[i][4],
                            "details": {"votes": e["votes"],
                                        "total_strength": e["total_strength"]},
                        }, ensure_ascii=False) + "\n")
            if name in stock_bars:
                s2, t2, _, _, _ = run_asset(bars, cfg, leg_start,
                                            f"{name}-{cname}")
                leg_series[cname].append(dict(s2))
                leg_trades[cname].extend(t2)
                leg_expo[cname].append(leg_exposure_pct(t2, bars))
        results["assets"][name] = entry

    # ---- Danh muc co phieu chia deu (chan 20k/ma nhu backtest_stocks)
    sys.path.insert(0, BASE)
    from backtest_stocks import combine_legs  # noqa: E402
    port_bench = results["assets"][SYMBOLS[0]]["benchmark_pct"] * 0  # placeholder
    port_bench = round(sum(results["assets"][s]["benchmark_pct"]
                           for s in SYMBOLS) / len(SYMBOLS), 2)
    ref_bars = stock_bars[SYMBOLS[0]]
    pentry = {"timeframe": "1d", "bars": len(ref_bars),
              "from": iso(ref_bars[0][0]), "to": iso(ref_bars[-1][0]),
              "benchmark_pct": port_bench, "configs": {},
              "comparison_plain_merged": plain_comparison("PORTFOLIO")}
    for cname in CONFIGS:
        combined = combine_legs(leg_series[cname], leg_start)
        expo = round(sum(leg_expo[cname]) / len(SYMBOLS), 2)
        m = metrics_for(combined, leg_trades[cname], ref_bars, port_bench,
                        252, START_EQUITY, exposure_override=expo)
        pentry["configs"][cname] = m
        summary_rows.append({"asset": "PORTFOLIO", "config": cname, **{
            k: m[k] for k in ("total_return_pct", "max_drawdown_pct",
                              "sharpe", "sortino", "profit_factor",
                              "trades", "win_rate_pct", "exposure_pct",
                              "total_fees_usd")}})
        print(f"[ens] PORTFOLIO {cname:11s} lai/lo {m['total_return_pct']:+8.2f}%  "
              f"DD {m['max_drawdown_pct']:7.2f}%  Sharpe {m['sharpe']}  "
              f"PF {m['profit_factor']}  lenh {m['trades']:3d}  "
              f"win {m['win_rate_pct']:5.1f}%  expo {m['exposure_pct']}%")
    results["assets"]["PORTFOLIO"] = pentry

    with open(os.path.join(out_dir, "results.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    with open(os.path.join(out_dir, "summary.csv"), "w", newline="",
              encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["asset", "config",
                                          "total_return_pct",
                                          "max_drawdown_pct", "sharpe",
                                          "sortino", "profit_factor",
                                          "trades", "win_rate_pct",
                                          "exposure_pct", "total_fees_usd"])
        w.writeheader()
        w.writerows(summary_rows)
    print(f"[ens] -> {out_dir}/results.json, summary.csv, signals_*.jsonl, "
          f"trades_*.csv")


if __name__ == "__main__":
    main()
