#!/usr/bin/env python3
"""Backtest mode STOCKS cho flink-topic4: 5 ma blue-chip My (nen ngay),
tin hieu tu output/stocks/signals.jsonl cua job Flink.

Cung quy uoc nhu ban crypto (backtest.py):
- Phi 0,1%/chieu (gia dinh don gian hoa cho co phieu My — thuc te nhieu
  broker My 0 phi hoa hong nhung con spread/truot gia).
- Position sizing rui ro 2% equity/lenh, stop cung 5% duoi gia vao.
- Tin hieu o close nen i -> khop o OPEN nen i+1; long-only; 1 vi the/che do.
- 4 che do: MA, RSI, BB, COMBINED — chay cho TUNG MA (von 100.000 USD/ma,
  de doi chieu doc lap) va them danh muc PORTFOLIO chia deu von 100.000 USD
  cho 5 ma (20.000 USD/ma), equity danh muc = tong equity 5 chan.

Xuat vao output/stocks/: results_summary.json, equity_<SYM>.csv,
equity_PORTFOLIO.csv, trades_<SYM>_<MODE>.csv.

Chay: python3 backtest_stocks.py [stocks_dir] [signals_jsonl] [out_dir]
"""
import csv
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backtest  # noqa: E402  (dung lai simulate/load_* + cac hang so)

SYMBOLS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"]
MODES = ("MA", "RSI", "BB", "COMBINED")
TOTAL_EQUITY = 100_000.0


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")


def write_trades(path, trades):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["mode", "strategy", "entry_ts",
                                          "entry_price", "exit_ts",
                                          "exit_price", "qty", "pnl", "reason"])
        w.writeheader()
        w.writerows(trades)


def write_curve(path, bars_ts, curves):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ts", "date"] + list(MODES))
        for t in bars_ts:
            w.writerow([t, iso(t)] + [round(curves[m][t], 2) for m in MODES])


def combine_legs(leg_series, leg_start):
    """leg_series: list[dict ts->equity]. Gop theo union thoi gian,
    forward-fill gia tri gan nhat (truoc nen dau tien = von chan)."""
    all_ts = sorted(set().union(*[set(s) for s in leg_series]))
    last = [leg_start] * len(leg_series)
    combined = []
    for t in all_ts:
        total = 0.0
        for i, s in enumerate(leg_series):
            if t in s:
                last[i] = s[t]
            total += last[i]
        combined.append((t, total))
    return combined


def portfolio_stats(mode, combined, trades_all):
    peak = -1.0
    max_dd = 0.0
    for _, eq in combined:
        peak = max(peak, eq)
        if peak > 0:
            max_dd = min(max_dd, (eq - peak) / peak * 100.0)
    final = combined[-1][1] if combined else TOTAL_EQUITY
    wins = sum(1 for tr in trades_all if tr["pnl"] > 0)
    return {
        "mode": mode,
        "final_equity": round(final, 2),
        "total_return_pct": round((final - TOTAL_EQUITY) / TOTAL_EQUITY * 100.0, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "trades": len(trades_all),
        "wins": wins,
        "win_rate_pct": round(wins / len(trades_all) * 100.0, 1) if trades_all else 0.0,
    }


def main():
    base = os.environ.get("TOPIC4_HOME", os.path.dirname(os.path.abspath(__file__)))
    stocks_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(base, "data", "stocks")
    sig_in = sys.argv[2] if len(sys.argv) > 2 else os.path.join(base, "output", "stocks", "signals.jsonl")
    out_dir = sys.argv[3] if len(sys.argv) > 3 else os.path.join(base, "output", "stocks")
    os.makedirs(out_dir, exist_ok=True)

    signals = backtest.load_signals(sig_in)
    print(f"[bt-stocks] {len(signals)} tin hieu tu {sig_in}")

    summary = {"symbols": {}, "portfolio": {}, "signal_counts": {}}
    # series cua tung chan danh muc (von 20k/ma) theo che do
    leg_series = {m: [] for m in MODES}
    leg_trades = {m: [] for m in MODES}
    leg_start = TOTAL_EQUITY / len(SYMBOLS)
    bh_changes = []

    for sym in SYMBOLS:
        bars = backtest.load_bars(os.path.join(stocks_dir, f"{sym}.csv"))
        sigs_sym = [s for s in signals if s.get("symbol") == sym]
        counts = {st: sum(1 for s in sigs_sym if s["strategy"] == st)
                  for st in ("MA", "RSI", "BB")}
        summary["signal_counts"][sym] = counts
        bh = (bars[-1][4] - bars[0][4]) / bars[0][4] * 100.0
        bh_changes.append(bh)
        print(f"[bt-stocks] {sym}: {len(bars)} nen ngay "
              f"{iso(bars[0][0])} -> {iso(bars[-1][0])}, "
              f"tin hieu MA {counts['MA']} / RSI {counts['RSI']} / BB {counts['BB']}, "
              f"mua-va-giu {bh:+.2f}%")

        mode_sigs = {
            "MA": [s for s in sigs_sym if s["strategy"] == "MA"],
            "RSI": [s for s in sigs_sym if s["strategy"] == "RSI"],
            "BB": [s for s in sigs_sym if s["strategy"] == "BB"],
            "COMBINED": list(sigs_sym),
        }
        sym_stats = {}
        curves_100k = {}
        # (a) chay doc lap tung ma voi von 100k
        backtest.START_EQUITY = TOTAL_EQUITY
        for mode in MODES:
            stats, series, trades = backtest.simulate(bars, mode_sigs[mode], mode)
            sym_stats[mode] = stats
            curves_100k[mode] = dict(series)
            write_trades(os.path.join(out_dir, f"trades_{sym}_{mode}.csv"), trades)
            print(f"[bt-stocks]   {sym} {mode:9s} lai/lo {stats['total_return_pct']:+7.2f}%  "
                  f"DD {stats['max_drawdown_pct']:6.2f}%  lenh {stats['trades']:3d}  "
                  f"win {stats['win_rate_pct']:5.1f}%")
        write_curve(os.path.join(out_dir, f"equity_{sym}.csv"),
                    [b[0] for b in bars], curves_100k)
        sym_stats["_buy_hold_pct"] = round(bh, 2)
        sym_stats["_bars"] = len(bars)
        sym_stats["_from"] = iso(bars[0][0])
        sym_stats["_to"] = iso(bars[-1][0])
        summary["symbols"][sym] = sym_stats

        # (b) chan danh muc: von chia deu 20k/ma
        backtest.START_EQUITY = leg_start
        for mode in MODES:
            _stats, series, trades = backtest.simulate(bars, mode_sigs[mode], mode)
            leg_series[mode].append(dict(series))
            leg_trades[mode].extend(trades)

    backtest.START_EQUITY = TOTAL_EQUITY
    port_curves = {}
    for mode in MODES:
        combined = combine_legs(leg_series[mode], leg_start)
        port_curves[mode] = dict(combined)
        stats = portfolio_stats(mode, combined, leg_trades[mode])
        summary["portfolio"][mode] = stats
        print(f"[bt-stocks] PORTFOLIO {mode:9s} lai/lo {stats['total_return_pct']:+7.2f}%  "
              f"DD {stats['max_drawdown_pct']:6.2f}%  lenh {stats['trades']:3d}  "
              f"win {stats['win_rate_pct']:5.1f}%  equity {stats['final_equity']:,.2f}")
    # duong cong danh muc theo lich cua ma dau tien (cac ma trung lich NYSE)
    ref_bars = backtest.load_bars(os.path.join(stocks_dir, f"{SYMBOLS[0]}.csv"))
    write_curve(os.path.join(out_dir, "equity_PORTFOLIO.csv"),
                [b[0] for b in ref_bars], port_curves)
    summary["portfolio"]["_buy_hold_pct_equal_weight"] = round(
        sum(bh_changes) / len(bh_changes), 2)

    src_file = os.path.join(stocks_dir, "SOURCE.txt")
    source = ""
    if os.path.exists(src_file):
        with open(src_file, encoding="utf-8") as f:
            source = f.read().strip()
    summary["meta"] = {
        "mode": "stocks-daily",
        "symbols": SYMBOLS,
        "data_source": source,
        "assumptions": {
            "start_equity_per_symbol_standalone": TOTAL_EQUITY,
            "portfolio": "100k chia deu 5 ma (20k/ma), equity = tong 5 chan",
            "fee_pct_per_side": backtest.FEE_PCT,
            "risk_pct_per_trade": backtest.RISK_PCT,
            "stop_loss_pct": backtest.STOP_PCT,
            "execution": "signal at close of bar i, fill at open of bar i+1",
            "long_only": True,
        },
    }
    with open(os.path.join(out_dir, "results_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print(f"[bt-stocks] -> {out_dir}/results_summary.json, equity_*.csv, trades_*.csv")


if __name__ == "__main__":
    main()
