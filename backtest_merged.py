#!/usr/bin/env python3
"""Engine backtest cua ban gop flink-topic4-merged.

Gop diem manh cua hai ban Topic 4:
- Ban B (flink-topic4): 3 chien luoc da hieu chinh (SMA 20/50 su kien,
  RSI Wilder cat nguong, Bollinger Bands 20/2sigma) + tin hieu Flink that
  + backtest broker giay (simulate cua B duoc dung lai nguyen van cho
  bien the "plain").
- Ban A (AlgoTrading-ref, libs/bot/risk/config.py): HANG RAO RUI RO —
  daily loss limit 5%/ngay va khoa giao dich khi drawdown cham 10%
  (lockout fail-closed), cong bo metrics Sharpe/Sortino/PF/exposure/
  turnover/alpha (metrics.py viet lai, annualization dung theo khung).

Bien the chay doi chieu cho moi che do (MA/RSI/BB/COMBINED):
  plain   = simulate goc cua B: sizing rui ro 2% theo stop cung 5%,
            khong gioi han ngay, khong khoa drawdown.
  guarded = plain + daily loss limit 5% (dong vi the + ngung mo lenh moi
            het ngay do) + drawdown lockout 10% (dong vi the + khoa mo
            lenh moi den het cua so backtest).
  article = (chi mode stocks) logic goc bai Gaddam: cua so 100 ngay lich,
            RSI Cutler theo trang thai, sizing tran 1.000 USD, khong
            stop — do backtest_article.py cua B chay, file nay chi doc
            lai ket qua de tinh metrics thong nhat.

Quy uoc khop lenh giu nguyen cua B: tin hieu o close nen i -> khop open
nen i+1; phi 0,1%/chieu; long-only; 1 vi the/che do.

Xuat:
  output/merged/results.json        — ma tran day du kem metrics
  dashboard/public/data/*.json      — du lieu tinh cho dashboard
Chay: python3 backtest_merged.py
"""
import csv
import json
import math
import os
import subprocess
import sys
from datetime import datetime, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import backtest          # noqa: E402  (ban B: simulate/load_bars/load_signals)
import backtest_stocks   # noqa: E402  (ban B: combine_legs, SYMBOLS)
import metrics           # noqa: E402  (viet lai theo ban A, sua annualization)

START_EQUITY = 100_000.0
FEE_PCT = backtest.FEE_PCT
RISK_PCT = backtest.RISK_PCT
STOP_PCT = backtest.STOP_PCT
DAILY_LOSS_LIMIT_PCT = 5.0    # libs/bot/risk/config.py cua A: 0.05
DD_LOCKOUT_PCT = 10.0         # libs/bot/risk/config.py cua A: 0.10
MODES = ("MA", "RSI", "BB", "COMBINED")
SYMBOLS = backtest_stocks.SYMBOLS
BARS_PER_YEAR = {"crypto": 365 * 1440, "stocks": 252}
OUT_DIR = os.path.join(BASE, "output", "merged")
DASH_DATA = os.path.join(BASE, "dashboard", "public", "data")


# ---------------------------------------------------------------- simulate2
def simulate2(bars, signals, mode, start_equity,
              daily_loss_limit_pct=None, dd_lockout_pct=None):
    """Ban mo rong cua backtest.simulate (B) them hang rao rui ro cua A.
    Khi ca hai tham so hang rao = None, hanh vi trung khop simulate goc
    (co kiem chung tu dong trong main). Hang rao danh gia o close moi nen:
    - daily loss: equity trong ngay <= equity dau ngay * (1 - DLL) ->
      dong vi the o close, chan mo lenh moi den het ngay (UTC).
    - drawdown lockout: DD tu dinh <= -lockout -> dong vi the o close,
      khoa mo lenh moi den het cua so (fail-closed nhu A).
    Tra ve (equity_series, trades, guard_info)."""
    idx_by_ts = {b[0]: i for i, b in enumerate(bars)}
    pending = {}
    for s in signals:
        i = idx_by_ts.get(s["ts"])
        if i is None or i + 1 >= len(bars):
            continue
        pending.setdefault(i + 1, []).append((s["strategy"], s["side"]))

    cash = start_equity
    qty = 0.0
    entry_price = entry_ts = entry_strategy = stop_price = None
    entry_cost = [0.0]
    trades = []
    equity_series = []

    cur_day = None
    day_start_equity = start_equity
    day_blocked = False
    dll_events = 0
    locked = False
    lockout_ts = None
    peak_eq = start_equity

    def close_position(price, ts, reason):
        nonlocal cash, qty, entry_price, entry_ts, entry_strategy, stop_price
        gross = qty * price
        fee = gross * FEE_PCT / 100.0
        cash += gross - fee
        pnl = (gross - fee) - entry_cost[0]
        trades.append({
            "mode": mode, "strategy": entry_strategy,
            "entry_ts": entry_ts, "entry_price": round(entry_price, 2),
            "exit_ts": ts, "exit_price": round(price, 2),
            "qty": round(qty, 6), "pnl": round(pnl, 2), "reason": reason,
        })
        qty = 0.0
        entry_price = entry_ts = entry_strategy = stop_price = None

    prev_eq_close = start_equity
    for i, (t, o, h, l, c) in enumerate(bars):
        day = datetime.fromtimestamp(t, timezone.utc).date()
        if day != cur_day:
            cur_day = day
            day_start_equity = prev_eq_close
            day_blocked = False
        # 1) khop lenh cho o open
        for strat, side in pending.get(i, []):
            if side == "BUY" and qty == 0.0:
                if day_blocked or locked:
                    continue
                risk_amount = cash * RISK_PCT / 100.0
                q = risk_amount / (o * STOP_PCT / 100.0)
                q = min(q, cash / (o * (1 + FEE_PCT / 100.0)))
                if q > 0:
                    gross = q * o
                    fee = gross * FEE_PCT / 100.0
                    cash -= gross + fee
                    entry_cost[0] = gross + fee
                    qty = q
                    entry_price, entry_ts, entry_strategy = o, t, strat
                    stop_price = o * (1 - STOP_PCT / 100.0)
            elif side == "SELL" and qty > 0.0:
                close_position(o, t, f"signal-{strat}")
        # 2) stop-loss cung trong nen
        if qty > 0.0 and entry_ts != t and l <= stop_price:
            px = o if o < stop_price else stop_price
            close_position(px, t, "stop-loss")
        # 3) hang rao rui ro danh gia o close
        eq_close = cash + qty * c
        if daily_loss_limit_pct is not None and not day_blocked:
            if eq_close <= day_start_equity * (1 - daily_loss_limit_pct / 100.0):
                if qty > 0.0:
                    close_position(c, t, "daily-loss-limit")
                dll_events += 1
                day_blocked = True
                eq_close = cash
        if dd_lockout_pct is not None and not locked:
            peak_eq = max(peak_eq, eq_close)
            if peak_eq > 0 and (eq_close - peak_eq) / peak_eq * 100.0 <= -dd_lockout_pct:
                if qty > 0.0:
                    close_position(c, t, "dd-lockout")
                locked = True
                lockout_ts = t
                eq_close = cash
        # 4) mark-to-market
        equity_series.append((t, cash + qty * c))
        prev_eq_close = equity_series[-1][1]

    if qty > 0.0:
        t, _, _, _, c = bars[-1]
        close_position(c, t, "end-of-data")
        equity_series[-1] = (t, cash)

    guard = {"dll_events": dll_events, "lockout_triggered": locked,
             "lockout_ts": lockout_ts}
    return equity_series, trades, guard


# ------------------------------------------------------------------- helpers
def mode_signals(signals, mode):
    if mode == "COMBINED":
        return list(signals)
    return [s for s in signals if s["strategy"] == mode]


def run_plain(bars, signals, mode, capital):
    backtest.START_EQUITY = capital
    _stats, series, trades = backtest.simulate(bars, signals, mode)
    return series, trades


def run_guarded(bars, signals, mode, capital):
    return simulate2(bars, signals, mode, capital,
                     daily_loss_limit_pct=DAILY_LOSS_LIMIT_PCT,
                     dd_lockout_pct=DD_LOCKOUT_PCT)


def metrics_of(series, trades, bars, benchmark_pct, kind, capital,
               exposure_override=None):
    idx = {b[0]: i for i, b in enumerate(bars)}
    return metrics.compute_metrics(series, trades, idx, benchmark_pct,
                                   BARS_PER_YEAR[kind], capital,
                                   exposure_override=exposure_override)


def downsample(series, max_points=1600):
    if len(series) <= max_points:
        return [[t, round(e, 2)] for t, e in series]
    step = math.ceil(len(series) / max_points)
    pts = [[t, round(e, 2)] for t, e in series[::step]]
    if pts[-1][0] != series[-1][0]:
        pts.append([series[-1][0], round(series[-1][1], 2)])
    return pts


def sma_series(bars, window):
    closes = [b[4] for b in bars]
    out = []
    s = 0.0
    for i, cl in enumerate(closes):
        s += cl
        if i >= window:
            s -= closes[i - window]
        if i >= window - 1:
            out.append([bars[i][0], round(s / window, 4)])
    return out


def aggregate_bars(bars, bucket_seconds):
    out = []
    cur = None
    for t, o, h, l, c, *rest in bars:
        hour = t - (t % bucket_seconds)
        v = rest[0] if rest else 0.0
        if cur is None or cur[0] != hour:
            cur = [hour, o, h, l, c, v]
            out.append(cur)
        else:
            cur[2] = max(cur[2], h)
            cur[3] = min(cur[3], l)
            cur[4] = c
            cur[5] += v
    return [tuple(x) for x in out]


def load_bars_vol(path):
    bars = []
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            bars.append((int(row["t"]), float(row["open"]), float(row["high"]),
                         float(row["low"]), float(row["close"]),
                         float(row.get("volume") or 0)))
    bars.sort(key=lambda b: b[0])
    return bars


def signal_reason(s):
    d = s.get("details") or {}
    strat, side = s["strategy"], s["side"]
    if strat == "MA" and "sma20" in d:
        verb = "cat len" if side == "BUY" else "cat xuong"
        return f"SMA20 {d['sma20']:,.2f} {verb} SMA50 {d['sma50']:,.2f}"
    if strat == "RSI" and "rsi" in d:
        if side == "BUY":
            return f"RSI Wilder {d.get('prev_rsi', 0):.1f} -> {d['rsi']:.1f}: cat len qua 30 (thoat vung qua ban)"
        return f"RSI Wilder {d.get('prev_rsi', 0):.1f} -> {d['rsi']:.1f}: cat xuong qua 70 (thoat vung qua mua)"
    if strat == "BB" and "lower" in d:
        if side == "BUY":
            return f"Gia cat len lai qua dai duoi Bollinger {d['lower']:,.2f} (mid {d['mid']:,.2f})"
        return f"Gia cat xuong lai qua dai tren Bollinger {d['upper']:,.2f} (mid {d['mid']:,.2f})"
    return f"{strat} {side}"


# ---------------------------------------------------------------------- main
def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(DASH_DATA, exist_ok=True)
    results = {"assets": {}, "assumptions": {
        "start_equity": START_EQUITY, "fee_pct_per_side": FEE_PCT,
        "risk_pct_per_trade": RISK_PCT, "stop_loss_pct": STOP_PCT,
        "guarded": {"daily_loss_limit_pct": DAILY_LOSS_LIMIT_PCT,
                    "dd_lockout_pct": DD_LOCKOUT_PCT},
        "execution": "signal at close of bar i, fill at open of bar i+1",
        "long_only": True,
        "bars_per_year": BARS_PER_YEAR,
    }}

    # ---- kiem chung: simulate2 khong hang rao == simulate goc cua B
    btc_bars5 = backtest.load_bars(os.path.join(BASE, "data", "btc_1m.csv"))
    btc_signals = backtest.load_signals(os.path.join(BASE, "output", "signals.jsonl"))
    backtest.START_EQUITY = START_EQUITY
    _s0, ser0, tr0 = backtest.simulate(btc_bars5, mode_signals(btc_signals, "MA"), "MA")
    ser1, tr1, _g = simulate2(btc_bars5, mode_signals(btc_signals, "MA"), "MA",
                              START_EQUITY)
    assert [e for _, e in ser0] == [e for _, e in ser1] and len(tr0) == len(tr1), \
        "simulate2 lech khoi simulate goc cua B!"
    print("[merged] kiem chung simulate2 == simulate(B): OK")

    # ================= CRYPTO (BTC 1m) =================
    bars = btc_bars5
    bh = (bars[-1][4] - bars[0][4]) / bars[0][4] * 100.0
    asset = {"label": "Bitcoin — BTCUSDT 1 phut (Binance Vision)",
             "kind": "crypto", "timeframe": "1m", "bars": len(bars),
             "from": datetime.fromtimestamp(bars[0][0], timezone.utc).isoformat(),
             "to": datetime.fromtimestamp(bars[-1][0], timezone.utc).isoformat(),
             "benchmark_pct": round(bh, 2), "modes": {}}
    eq_export = {}
    for mode in MODES:
        sigs = mode_signals(btc_signals, mode)
        ser_p, tr_p = run_plain(bars, sigs, mode, START_EQUITY)
        ser_g, tr_g, guard = run_guarded(bars, sigs, mode, START_EQUITY)
        asset["modes"][mode] = {
            "plain": metrics_of(ser_p, tr_p, bars, bh, "crypto", START_EQUITY),
            "guarded": {**metrics_of(ser_g, tr_g, bars, bh, "crypto", START_EQUITY),
                        "guard": guard},
        }
        eq_export[mode] = {"plain": downsample(ser_p), "guarded": downsample(ser_g)}
        m = asset["modes"][mode]
        print(f"[merged] BTC {mode:9s} plain {m['plain']['total_return_pct']:+8.2f}% "
              f"(DD {m['plain']['max_drawdown_pct']:.2f}%, Sharpe {m['plain']['sharpe']}) | "
              f"guarded {m['guarded']['total_return_pct']:+8.2f}% "
              f"(DD {m['guarded']['max_drawdown_pct']:.2f}%, lockout={guard['lockout_triggered']}, "
              f"DLL {guard['dll_events']} lan)")
    results["assets"]["BTC"] = asset
    export_asset_dashboard("BTC", bars, btc_signals, eq_export, chart_tf="4h")

    # ================= STOCKS (5 ma, nen ngay) =================
    stock_signals = backtest.load_signals(
        os.path.join(BASE, "output", "stocks", "signals.jsonl"))
    leg_series = {m: {"plain": [], "guarded": []} for m in MODES}
    leg_trades = {m: {"plain": [], "guarded": []} for m in MODES}
    leg_exposure = {m: {"plain": [], "guarded": []} for m in MODES}
    leg_capital = START_EQUITY / len(SYMBOLS)
    bh_list = []
    for sym in SYMBOLS:
        bars_s = backtest.load_bars(os.path.join(BASE, "data", "stocks", f"{sym}.csv"))
        sigs_sym = [s for s in stock_signals if s.get("symbol") == sym]
        bh_s = (bars_s[-1][4] - bars_s[0][4]) / bars_s[0][4] * 100.0
        bh_list.append(bh_s)
        a = {"label": f"{sym} — nen ngay (yfinance, gia dieu chinh)",
             "kind": "stocks", "timeframe": "1d", "bars": len(bars_s),
             "from": datetime.fromtimestamp(bars_s[0][0], timezone.utc).isoformat(),
             "to": datetime.fromtimestamp(bars_s[-1][0], timezone.utc).isoformat(),
             "benchmark_pct": round(bh_s, 2), "modes": {}}
        eq_export = {}
        for mode in MODES:
            sigs = mode_signals(sigs_sym, mode)
            ser_p, tr_p = run_plain(bars_s, sigs, mode, START_EQUITY)
            ser_g, tr_g, guard = run_guarded(bars_s, sigs, mode, START_EQUITY)
            a["modes"][mode] = {
                "plain": metrics_of(ser_p, tr_p, bars_s, bh_s, "stocks", START_EQUITY),
                "guarded": {**metrics_of(ser_g, tr_g, bars_s, bh_s, "stocks",
                                         START_EQUITY), "guard": guard},
            }
            eq_export[mode] = {"plain": downsample(ser_p), "guarded": downsample(ser_g)}
            # chan danh muc 20k/ma
            ser_lp, tr_lp = run_plain(bars_s, sigs, mode, leg_capital)
            ser_lg, tr_lg, _ = run_guarded(bars_s, sigs, mode, leg_capital)
            leg_series[mode]["plain"].append(dict(ser_lp))
            leg_series[mode]["guarded"].append(dict(ser_lg))
            leg_trades[mode]["plain"].extend(tr_lp)
            leg_trades[mode]["guarded"].extend(tr_lg)
            idx_s = {b[0]: i for i, b in enumerate(bars_s)}
            for var, trs in (("plain", tr_lp), ("guarded", tr_lg)):
                hb = sum(max(0, idx_s[t["exit_ts"]] - idx_s[t["entry_ts"]])
                         for t in trs if t["entry_ts"] in idx_s and t["exit_ts"] in idx_s)
                leg_exposure[mode][var].append(hb / len(bars_s) * 100.0)
            m = a["modes"][mode]
            print(f"[merged] {sym} {mode:9s} plain {m['plain']['total_return_pct']:+8.2f}% | "
                  f"guarded {m['guarded']['total_return_pct']:+8.2f}% "
                  f"(lockout={guard['lockout_triggered']}, DLL {guard['dll_events']})")
        results["assets"][sym] = a
        export_asset_dashboard(sym, bars_s, sigs_sym, eq_export, chart_tf="1d")

    # ---- danh muc co phieu chia deu
    ref_bars = backtest.load_bars(os.path.join(BASE, "data", "stocks", "AAPL.csv"))
    bh_port = sum(bh_list) / len(bh_list)
    port = {"label": "Danh muc 5 ma chia deu von (20.000 USD/ma)",
            "kind": "stocks", "timeframe": "1d", "bars": len(ref_bars),
            "from": datetime.fromtimestamp(ref_bars[0][0], timezone.utc).isoformat(),
            "to": datetime.fromtimestamp(ref_bars[-1][0], timezone.utc).isoformat(),
            "benchmark_pct": round(bh_port, 2), "modes": {}}
    eq_export = {}
    for mode in MODES:
        entry = {}
        eqm = {}
        for var in ("plain", "guarded"):
            combined = backtest_stocks.combine_legs(leg_series[mode][var], leg_capital)
            expo = sum(leg_exposure[mode][var]) / len(SYMBOLS)
            entry[var] = metrics_of(combined, leg_trades[mode][var], ref_bars,
                                    bh_port, "stocks", START_EQUITY,
                                    exposure_override=round(expo, 2))
            eqm[var] = downsample(combined)
        port["modes"][mode] = entry
        eq_export[mode] = eqm
        print(f"[merged] PORTFOLIO {mode:9s} plain {entry['plain']['total_return_pct']:+8.2f}% | "
              f"guarded {entry['guarded']['total_return_pct']:+8.2f}%")
    results["assets"]["PORTFOLIO"] = port
    with open(os.path.join(DASH_DATA, "equity_PORTFOLIO.json"), "w", encoding="utf-8") as f:
        json.dump({"symbol": "PORTFOLIO", "series": eq_export}, f)

    # ================= ARTICLE-FAITHFUL (logic goc bai) =================
    art_dir = os.path.join(BASE, "output", "article")
    if not os.path.exists(os.path.join(art_dir, "results_summary.json")):
        print("[merged] chay backtest_article.py (logic goc) ...")
        subprocess.run([sys.executable, os.path.join(BASE, "backtest_article.py")],
                       cwd=BASE, check=True)
    add_article_metrics(results, art_dir)

    with open(os.path.join(OUT_DIR, "results.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    with open(os.path.join(DASH_DATA, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False)
    print(f"[merged] -> {OUT_DIR}/results.json + {DASH_DATA}/metrics.json")


def add_article_metrics(results, art_dir):
    """Doc output cua backtest_article.py (B) va tinh metrics thong nhat."""
    def read_curve(path):
        series = {}
        with open(path, encoding="utf-8") as f:
            r = csv.DictReader(f)
            cols = [c for c in r.fieldnames if c not in ("ts", "date")]
            tmp = {c: [] for c in cols}
            for row in r:
                for c in cols:
                    tmp[c].append((int(row["ts"]), float(row[c])))
        return tmp

    def read_trades(path):
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            out = []
            for row in csv.DictReader(f):
                out.append({"entry_ts": int(row["entry_ts"]),
                            "exit_ts": int(row["exit_ts"]),
                            "entry_price": float(row["entry_price"]),
                            "exit_price": float(row["exit_price"]),
                            "qty": float(row["qty"]), "pnl": float(row["pnl"])})
            return out

    for sym in SYMBOLS:
        bars = backtest.load_bars(os.path.join(BASE, "data", "stocks", f"{sym}.csv"))
        bh = (bars[-1][4] - bars[0][4]) / bars[0][4] * 100.0
        curves = read_curve(os.path.join(art_dir, f"equity_{sym}.csv"))
        for mode, series in curves.items():
            trades = read_trades(os.path.join(art_dir, f"trades_{sym}_{mode}.csv"))
            results["assets"][sym]["modes"][mode]["article"] = metrics_of(
                series, trades, bars, bh, "stocks", START_EQUITY)
        # bo sung duong equity article vao file dashboard cua ma
        eq_path = os.path.join(DASH_DATA, f"equity_{sym}.json")
        with open(eq_path, encoding="utf-8") as f:
            eq = json.load(f)
        for mode, series in curves.items():
            eq["series"][mode]["article"] = downsample(series)
        with open(eq_path, "w", encoding="utf-8") as f:
            json.dump(eq, f)
    # danh muc article
    curves = read_curve(os.path.join(art_dir, "equity_PORTFOLIO.csv"))
    ref_bars = backtest.load_bars(os.path.join(BASE, "data", "stocks", "AAPL.csv"))
    bh_port = results["assets"]["PORTFOLIO"]["benchmark_pct"]
    eq_path = os.path.join(DASH_DATA, "equity_PORTFOLIO.json")
    with open(eq_path, encoding="utf-8") as f:
        eq = json.load(f)
    for mode, series in curves.items():
        trades = []
        leg_exposures = []
        for sym in SYMBOLS:
            tr_s = read_trades(os.path.join(art_dir, f"trades_{sym}_{mode}.csv"))
            trades += tr_s
            bars_s = backtest.load_bars(os.path.join(BASE, "data", "stocks", f"{sym}.csv"))
            idx_s = {b[0]: i for i, b in enumerate(bars_s)}
            hb = sum(max(0, idx_s[t["exit_ts"]] - idx_s[t["entry_ts"]])
                     for t in tr_s if t["entry_ts"] in idx_s and t["exit_ts"] in idx_s)
            leg_exposures.append(hb / len(bars_s) * 100.0)
        results["assets"]["PORTFOLIO"]["modes"][mode]["article"] = metrics_of(
            series, trades, ref_bars, bh_port, "stocks", START_EQUITY,
            exposure_override=round(sum(leg_exposures) / len(SYMBOLS), 2))
        eq["series"][mode]["article"] = downsample(series)
    with open(eq_path, "w", encoding="utf-8") as f:
        json.dump(eq, f)
    print("[merged] da ghep metrics + equity article-faithful (MA/RSI/COMBINED, stocks)")


def export_asset_dashboard(sym, bars, signals, eq_export, chart_tf):
    """Xuat candles/signals/equity JSON cho mot tai san."""
    if chart_tf == "4h":
        chart_bars = aggregate_bars(load_bars_vol(os.path.join(BASE, "data", "btc_1m.csv")), 4 * 3600)
    else:
        chart_bars = load_bars_vol(os.path.join(BASE, "data", "stocks", f"{sym}.csv"))
    candles = {
        "symbol": sym, "timeframe": chart_tf,
        "candles": [[t, o, h, l, c, v] for t, o, h, l, c, v in chart_bars],
        "sma20": sma_series(chart_bars, 20),
        "sma50": sma_series(chart_bars, 50),
    }
    with open(os.path.join(DASH_DATA, f"candles_{sym}.json"), "w", encoding="utf-8") as f:
        json.dump(candles, f)
    sig_out = [{"ts": s["ts"], "iso": s.get("iso", ""), "strategy": s["strategy"],
                "side": s["side"], "price": s["price"], "reason": signal_reason(s)}
               for s in sorted(signals, key=lambda x: x["ts"])]
    with open(os.path.join(DASH_DATA, f"signals_{sym}.json"), "w", encoding="utf-8") as f:
        json.dump({"symbol": sym, "signals": sig_out}, f)
    with open(os.path.join(DASH_DATA, f"equity_{sym}.json"), "w", encoding="utf-8") as f:
        json.dump({"symbol": sym, "series": eq_export}, f)


if __name__ == "__main__":
    main()
