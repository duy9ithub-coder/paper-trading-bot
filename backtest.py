#!/usr/bin/env python3
"""Backtest broker giay cho 4 che do chay tu signals.jsonl cua job Flink.

Gia dinh (ghi ro trong README-VI.md):
- Von khoi diem 100.000 USD, long-only spot (nhu bot giay Alpaca cua bai).
- Tin hieu phat o close nen i -> khop o OPEN nen i+1 (khong nhin truoc).
- Phi 0,1%/chieu tinh tren gia tri danh nghia.
- Position sizing CO stop-loss cung (ban da sua so voi bai goc):
    rui ro moi lenh = 2% equity; stop = 5% duoi gia vao
    qty = min( (equity * 2%) / (entry * 5%), cash / entry )  (khong don bay)
- Stop-loss: trong thoi gian nam giu, low cua nen cham stop -> thoat o gia
  stop (gap mo duoi stop thi thoat o open).
- SELL thoat toan bo vi the o open nen ke tiep; cuoi du lieu thanh ly o
  close nen cuoi.
- Che do COMBINED: ca 3 chien luoc dung chung 1 vi the — BUY cua bat ky
  chien luoc nao (khi dang trong) thi mo, SELL cua bat ky chien luoc nao
  (khi dang long) thi dong.

Xuat: output/results_summary.json, output/equity_curves.csv,
      output/trades_<mode>.csv
Chay: python3 backtest.py [btc_csv] [signals_jsonl] [out_dir]
"""
import csv
import json
import os
import sys
from datetime import datetime, timezone

START_EQUITY = 100_000.0
FEE_PCT = 0.1          # %/chieu
RISK_PCT = 2.0         # % equity moi lenh
STOP_PCT = 5.0         # % duoi gia vao


def load_bars(path):
    bars = []
    with open(path, encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            bars.append((int(row["t"]), float(row["open"]), float(row["high"]),
                         float(row["low"]), float(row["close"])))
    bars.sort(key=lambda b: b[0])
    return bars


def load_signals(path):
    sigs = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                sigs.append(json.loads(line))
    return sigs


def simulate(bars, signals, mode):
    """signals: list dict da loc theo che do. Tra ve (stats, equity_series, trades)."""
    idx_by_ts = {b[0]: i for i, b in enumerate(bars)}
    # tin hieu o nen i -> lenh cho khop o open nen i+1
    pending = {}  # candle_index -> list[(strategy, side)]
    for s in signals:
        i = idx_by_ts.get(s["ts"])
        if i is None or i + 1 >= len(bars):
            continue
        pending.setdefault(i + 1, []).append((s["strategy"], s["side"]))

    cash = START_EQUITY
    qty = 0.0
    entry_price = entry_ts = None
    entry_strategy = None
    stop_price = None
    trades = []
    equity_series = []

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

    entry_cost = [0.0]
    for i, (t, o, h, l, c) in enumerate(bars):
        # 1) khop lenh cho o open cua nen nay
        for strat, side in pending.get(i, []):
            if side == "BUY" and qty == 0.0:
                equity_now = cash
                risk_amount = equity_now * RISK_PCT / 100.0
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
        # 2) stop-loss cung trong nen (chi voi nen sau nen vao lenh)
        if qty > 0.0 and entry_ts != t and l <= stop_price:
            px = o if o < stop_price else stop_price
            close_position(px, t, "stop-loss")
        # 3) mark-to-market o close
        equity_series.append((t, cash + qty * c))

    # thanh ly cuoi ky
    if qty > 0.0:
        t, _, _, _, c = bars[-1]
        close_position(c, t, "end-of-data")
        equity_series[-1] = (t, cash)

    wins = sum(1 for tr in trades if tr["pnl"] > 0)
    peak = -1.0
    max_dd = 0.0
    for _, eq in equity_series:
        peak = max(peak, eq)
        if peak > 0:
            max_dd = min(max_dd, (eq - peak) / peak * 100.0)
    final = equity_series[-1][1] if equity_series else START_EQUITY
    stats = {
        "mode": mode,
        "final_equity": round(final, 2),
        "total_return_pct": round((final - START_EQUITY) / START_EQUITY * 100.0, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "trades": len(trades),
        "wins": wins,
        "win_rate_pct": round(wins / len(trades) * 100.0, 1) if trades else 0.0,
    }
    return stats, equity_series, trades


def main():
    csv_in = sys.argv[1] if len(sys.argv) > 1 else "data/btc_1m.csv"
    sig_in = sys.argv[2] if len(sys.argv) > 2 else "output/signals.jsonl"
    out_dir = sys.argv[3] if len(sys.argv) > 3 else "output"
    os.makedirs(out_dir, exist_ok=True)

    bars = load_bars(csv_in)
    signals = load_signals(sig_in)
    print(f"[bt] {len(bars)} nen, {len(signals)} tin hieu")
    for strat in ("MA", "RSI", "BB"):
        n = sum(1 for s in signals if s["strategy"] == strat)
        print(f"[bt]   {strat}: {n} tin hieu")

    modes = {
        "MA": [s for s in signals if s["strategy"] == "MA"],
        "RSI": [s for s in signals if s["strategy"] == "RSI"],
        "BB": [s for s in signals if s["strategy"] == "BB"],
        "COMBINED": list(signals),
    }
    all_stats, curves = [], {}
    for mode, sigs in modes.items():
        stats, series, trades = simulate(bars, sigs, mode)
        all_stats.append(stats)
        curves[mode] = dict(series)
        with open(os.path.join(out_dir, f"trades_{mode}.csv"), "w", newline="",
                  encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["mode", "strategy", "entry_ts",
                                              "entry_price", "exit_ts",
                                              "exit_price", "qty", "pnl", "reason"])
            w.writeheader()
            w.writerows(trades)
        print(f"[bt] {mode:9s} lai/lo {stats['total_return_pct']:+7.2f}%  "
              f"DD {stats['max_drawdown_pct']:6.2f}%  lenh {stats['trades']:3d}  "
              f"win {stats['win_rate_pct']:5.1f}%  equity {stats['final_equity']:,.2f}")

    with open(os.path.join(out_dir, "equity_curves.csv"), "w", newline="",
              encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ts", "iso"] + list(modes.keys()))
        for t, *_ in bars:
            iso = datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            w.writerow([t, iso] + [round(curves[m][t], 2) for m in modes])

    meta = {
        "bars": len(bars),
        "from": datetime.fromtimestamp(bars[0][0], timezone.utc).isoformat(),
        "to": datetime.fromtimestamp(bars[-1][0], timezone.utc).isoformat(),
        "btc_start": bars[0][4], "btc_end": bars[-1][4],
        "btc_change_pct": round((bars[-1][4] - bars[0][4]) / bars[0][4] * 100.0, 2),
        "assumptions": {
            "start_equity": START_EQUITY, "fee_pct_per_side": FEE_PCT,
            "risk_pct_per_trade": RISK_PCT, "stop_loss_pct": STOP_PCT,
            "execution": "signal at close of bar i, fill at open of bar i+1",
            "long_only": True,
        },
        "results": all_stats,
    }
    with open(os.path.join(out_dir, "results_summary.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    print(f"[bt] -> {out_dir}/results_summary.json, equity_curves.csv, trades_*.csv")


if __name__ == "__main__":
    main()
