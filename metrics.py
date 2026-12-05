#!/usr/bin/env python3
"""Bo metrics hieu qua backtest cho ban gop flink-topic4-merged.

Hoc tu backtest/metrics.py cua AlgoTrading-ref (ban Topic 4 cua
KhanhAnnnn): Sharpe, Sortino, profit factor, exposure %, turnover %,
alpha so voi benchmark mua-va-giu, CAGR, tong phi. VIET LAI hoan toan
bang thu vien chuan (khong pandas/numpy) cho khung du lieu cua project
nay, va SUA diem yeu cua ban goc: he so annualization KHONG con co dinh
252*390 (chi dung cho nen 1m phien My) ma nhan bars_per_year theo khung:
  - nen ngay co phieu: 252
  - nen 1m crypto 24/7: 365*1440 = 525600
Sharpe/Sortino tinh tu loi suat theo nen cua duong equity mark-to-market,
nhan sqrt(bars_per_year). CAGR chi bao cao khi cua so >= ~1 thang
(duration_years >= 0.08, cung nguong ban goc) — cua so ngan hon tra None.
"""
import math

FEE_PCT = 0.1  # %/chieu, cung gia dinh voi backtest.py cua ban B


def _bar_returns(equity):
    rets = []
    for i in range(1, len(equity)):
        prev = equity[i - 1]
        if prev > 0:
            rets.append(equity[i] / prev - 1.0)
    return rets


def compute_metrics(equity_series, trades, bars_ts_index, benchmark_return_pct,
                    bars_per_year, initial_capital, fee_pct=FEE_PCT,
                    exposure_override=None):
    """equity_series: list[(ts, equity)] mark-to-market tung nen.
    trades: list dict {entry_ts, exit_ts, entry_price, exit_price, qty, pnl}.
    bars_ts_index: dict ts -> chi so nen (de tinh so nen nam giu/exposure).
    Tra ve dict metrics day du (None o cac chi so khong tinh duoc)."""
    n_bars = len(equity_series)
    eq = [e for _, e in equity_series]
    final = eq[-1] if eq else initial_capital
    total_return = (final - initial_capital) / initial_capital * 100.0

    # Max drawdown
    peak = -1.0
    max_dd = 0.0
    for e in eq:
        peak = max(peak, e)
        if peak > 0:
            max_dd = min(max_dd, (e - peak) / peak * 100.0)

    # CAGR
    cagr = None
    if bars_per_year > 0 and n_bars > 0:
        years = n_bars / bars_per_year
        if years >= 0.08 and final > 0:
            cagr = ((final / initial_capital) ** (1.0 / years) - 1.0) * 100.0

    # Sharpe / Sortino tu loi suat theo nen
    rets = _bar_returns(eq)
    sharpe = sortino = None
    if len(rets) >= 2:
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
        std = math.sqrt(var)
        if std > 1e-12:
            sharpe = mean / std * math.sqrt(bars_per_year)
        downside = [r for r in rets if r < 0]
        if len(downside) >= 2:
            dmean = sum(downside) / len(downside)
            dvar = sum((r - dmean) ** 2 for r in downside) / (len(downside) - 1)
            dstd = math.sqrt(dvar)
            if dstd > 1e-12:
                sortino = mean / dstd * math.sqrt(bars_per_year)

    # Phan tich lenh
    n_trades = len(trades)
    wins = sum(1 for t in trades if t["pnl"] > 0)
    gross_profit = sum(t["pnl"] for t in trades if t["pnl"] > 0)
    gross_loss = abs(sum(t["pnl"] for t in trades if t["pnl"] < 0))
    if n_trades:
        profit_factor = (gross_profit / gross_loss) if gross_loss > 1e-9 else None
    else:
        profit_factor = None

    total_fees = 0.0
    entry_notional = 0.0
    holding_bars = 0
    for t in trades:
        total_fees += t["qty"] * (t["entry_price"] + t["exit_price"]) * fee_pct / 100.0
        entry_notional += t["qty"] * t["entry_price"]
        ei = bars_ts_index.get(t["entry_ts"])
        xi = bars_ts_index.get(t["exit_ts"])
        if ei is not None and xi is not None:
            holding_bars += max(0, xi - ei)
    turnover = entry_notional / initial_capital * 100.0 if initial_capital > 0 else 0.0
    exposure = (holding_bars / n_bars * 100.0) if n_bars > 0 else 0.0
    if exposure_override is not None:
        exposure = exposure_override

    def r2(x):
        return round(x, 2) if x is not None else None

    return {
        "final_equity": round(final, 2),
        "total_return_pct": r2(total_return),
        "benchmark_return_pct": r2(benchmark_return_pct),
        "alpha_pct": r2(total_return - benchmark_return_pct),
        "cagr_pct": r2(cagr),
        "max_drawdown_pct": r2(max_dd),
        "sharpe": r2(sharpe),
        "sortino": r2(sortino),
        "trades": n_trades,
        "wins": wins,
        "win_rate_pct": r2(wins / n_trades * 100.0) if n_trades else 0.0,
        "profit_factor": r2(profit_factor),
        "exposure_pct": r2(min(100.0, exposure)),
        "turnover_pct": r2(turnover),
        "total_fees_usd": round(total_fees, 2),
        "avg_holding_bars": r2(holding_bars / n_trades) if n_trades else 0.0,
        "bars": n_bars,
    }
