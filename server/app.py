#!/usr/bin/env python3
"""Backend FastAPI cho dashboard flink-topic4-merged: backtest NGAY
tren web bang du lieu that keo tu Alpaca Market Data API (paper keys).

Endpoint:
  GET  /api/health    -> {status, alpaca_keys_configured}
  POST /api/backtest  -> {symbol, timeframe, start, end, strategies[]}
       Keo bars tu Alpaca (co phieu + crypto BTC/USD), tinh tin hieu
       bang CHINH code cua project (strategy_signals.py cho MA/RSI/BB
       — trich xuat tu flink_job.py, da kiem chung khop 100% output
       job Flink; don_reentry.py cho DON-REENTRY-NOWIN), chay broker
       giay cua project (backtest.simulate / don_reentry.
       simulate_trailing: phi 0,1%/chieu, sizing 2%/stop 5%, khop
       open nen sau) va tra bars + tin hieu + equity + metrics
       (metrics.py) + danh sach lenh dang JSON.

KEY ALPACA: chi doc tu bien moi truong ALPACA_API_KEY /
ALPACA_SECRET_KEY (hoac file server/.env cung dinh dang KEY=VALUE —
xem .env.example). TUYET DOI khong ghi key vao code. Thieu key ->
HTTP 400 voi huong dan set env, khong crash.

Chay (terminal 1):
  cd flink-topic4-merged/server
  pip install -r requirements.txt        # hoac dung venv cua project
  export ALPACA_API_KEY=... ALPACA_SECRET_KEY=...   # key PAPER
  uvicorn app:app --port 8005
Dashboard tinh (terminal 2) tu goi http://localhost:8005.
"""
import os
import sys
from datetime import datetime, timezone

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
sys.path.insert(0, SERVER_DIR)

# --- nap server/.env (neu co) vao env, khong ghi de bien da set san
_env_path = os.path.join(SERVER_DIR, ".env")
if os.path.exists(_env_path):
    with open(_env_path, encoding="utf-8") as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _v = _line.split("=", 1)
                os.environ.setdefault(_k.strip(), _v.strip())
if os.environ.get("ALPACA_API_SECRET", "").strip():
    os.environ.setdefault(
        "ALPACA_SECRET_KEY",
        os.environ["ALPACA_API_SECRET"].strip(),
    )

import backtest            # noqa: E402
import don_reentry         # noqa: E402
import metrics             # noqa: E402
import strategy_signals    # noqa: E402
from alpaca_client import AlpacaError, fetch_bars  # noqa: E402
from backtest_merged import downsample, signal_reason  # noqa: E402
from export_don_dashboard import don_signals  # noqa: E402
from new_strategy2 import atr_wilder  # noqa: E402

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from pydantic import BaseModel  # noqa: E402

START_EQUITY = 100_000.0
MAX_BARS = 30_000
MIN_BARS = 60
ALL_STRATEGIES = ("MA", "RSI", "BB", "COMBINED", "DON")
TIMEFRAMES = ("1Min", "5Min", "15Min", "1Hour", "1Day")
BARS_PER_YEAR = {
    "crypto": {"1Min": 365 * 1440, "5Min": 365 * 288, "15Min": 365 * 96,
               "1Hour": 365 * 24, "1Day": 365},
    "stocks": {"1Min": 252 * 390, "5Min": 252 * 78, "15Min": 252 * 26,
               "1Hour": 1638, "1Day": 252},
}

app = FastAPI(title="flink-topic4-merged — Alpaca backtest backend")
app.add_middleware(
    CORSMiddleware,
    # Moi cong localhost (5173 cua Vite, 8080 cua http.server tinh, ...)
    # + origin 'null' cua trang mo tu file:// — backend chi chay local.
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?|null",
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class BacktestRequest(BaseModel):
    symbol: str
    timeframe: str = "1Day"
    start: str
    end: str | None = None
    strategies: list[str] = ["DON", "MA"]


def _keys():
    return (os.environ.get("ALPACA_API_KEY", "").strip(),
            (os.environ.get("ALPACA_SECRET_KEY", "").strip()
             or os.environ.get("ALPACA_API_SECRET", "").strip()))


def _norm_dt(value, is_end):
    """'2024-01-01' -> RFC3339; chuoi ISO day du giu nguyen (them Z)."""
    v = value.strip()
    if len(v) == 10:
        return v + ("T23:59:59Z" if is_end else "T00:00:00Z")
    return v if (v.endswith("Z") or "+" in v[10:]) else v + "Z"


@app.get("/api/health")
def health():
    key, secret = _keys()
    return {"status": "ok", "alpaca_keys_configured": bool(key and secret),
            "strategies": list(ALL_STRATEGIES),
            "timeframes": list(TIMEFRAMES)}


def run_backtest(bars6, symbol, timeframe, strategies):
    """Chay backtest tren bars6 [(t,o,h,l,c,v)] bang code cua project.
    Tach rieng khoi endpoint de kiem thu khong can Alpaca."""
    is_crypto = "/" in symbol
    kind = "crypto" if is_crypto else "stocks"
    bpy = BARS_PER_YEAR[kind][timeframe]
    bars = [(t, o, h, l, c) for t, o, h, l, c, _v in bars6]
    bench = (bars[-1][4] - bars[0][4]) / bars[0][4] * 100.0
    idx = {b[0]: i for i, b in enumerate(bars)}
    all_signals = strategy_signals.generate_signals(bars, symbol)

    results = {}
    for strat in strategies:
        if strat == "DON":
            entries, re_idx, _st = don_reentry.don_reentry_entries(bars)
            atr = atr_wilder(bars, don_reentry.ATR_PERIOD)
            series, trades = don_reentry.simulate_trailing(
                bars, atr, entries, START_EQUITY, "DON")
            sigs = don_signals(bars, entries, re_idx, trades)
        else:
            sigs_in = (list(all_signals) if strat == "COMBINED"
                       else [s for s in all_signals
                             if s["strategy"] == strat])
            backtest.START_EQUITY = START_EQUITY
            _stats, series, trades = backtest.simulate(bars, sigs_in, strat)
            sigs = [{"ts": s["ts"], "iso": s["iso"], "strategy": s["strategy"],
                     "side": s["side"], "price": s["price"],
                     "reason": signal_reason(s)} for s in sigs_in]
        m = metrics.compute_metrics(series, trades, idx, bench, bpy,
                                     START_EQUITY)
        results[strat] = {
            "metrics": m,
            "signals": sigs,
            "equity": downsample(series),
            "trades": trades,
        }
    return {
        "symbol": symbol,
        "asset_class": kind,
        "timeframe": timeframe,
        "bars": [[t, o, h, l, c, v] for t, o, h, l, c, v in bars6],
        "benchmark_pct": round(bench, 2),
        "assumptions": {
            "start_equity": START_EQUITY,
            "fee_pct_per_side": backtest.FEE_PCT,
            "risk_pct_per_trade": backtest.RISK_PCT,
            "stop_loss_pct": backtest.STOP_PCT,
            "execution": "signal at close of bar i, fill at open of bar i+1",
            "bars_per_year": bpy,
        },
        "results": results,
    }


@app.post("/api/backtest")
def backtest_endpoint(req: BacktestRequest):
    symbol = req.symbol.strip().upper()
    if not symbol:
        raise HTTPException(400, "Thieu symbol.")
    if req.timeframe not in TIMEFRAMES:
        raise HTTPException(
            400, f"timeframe phai la mot trong {list(TIMEFRAMES)}.")
    strategies = [s.strip().upper() for s in req.strategies]
    bad = [s for s in strategies if s not in ALL_STRATEGIES]
    if bad or not strategies:
        raise HTTPException(
            400, f"strategies khong hop le: {bad or strategies}. "
                 f"Chon trong {list(ALL_STRATEGIES)}.")
    key, secret = _keys()
    if not key or not secret:
        raise HTTPException(
            400,
            "Chua co key Alpaca. Dat bien moi truong truoc khi chay "
            "backend (key PAPER, lay o app.alpaca.markets -> Paper "
            "Trading -> API Keys):\n"
            "  Linux/macOS:  export ALPACA_API_KEY='...' "
            "ALPACA_SECRET_KEY='...'\n"
            "  Windows PowerShell:  $env:ALPACA_API_KEY='...'; "
            "$env:ALPACA_SECRET_KEY='...'\n"
            "hoac tao file server/.env theo mau server/.env.example. "
            "Khong dan key vao code/chat.")
    start_iso = _norm_dt(req.start, is_end=False)
    end_iso = (_norm_dt(req.end, is_end=True) if req.end
               else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    try:
        bars6 = fetch_bars(symbol, req.timeframe, start_iso, end_iso,
                           key, secret)
    except AlpacaError as e:
        if "HTTP 401" in str(e):
            raise HTTPException(
                502,
                "Alpaca tu choi key API (HTTP 401: Unauthorized). "
                "Kiem tra key PAPER tai app.alpaca.markets -> "
                "Paper Trading -> API Keys; day co the la key cu, "
                "bị thu hoi, hoac ID/secret khong khop.",
            ) from e
        raise HTTPException(502, str(e)) from e
    if len(bars6) < MIN_BARS:
        raise HTTPException(
            400, f"Chi keo duoc {len(bars6)} nen cho {symbol} "
                 f"({req.timeframe}, {start_iso} -> {end_iso}) — can "
                 f"it nhat {MIN_BARS} nen de tinh chi bao. Tang khoang "
                 "ngay hoac doi khung thoi gian.")
    if len(bars6) > MAX_BARS:
        raise HTTPException(
            400, f"Keo duoc {len(bars6)} nen — vuot gioi han {MAX_BARS}. "
                 "Thu hep khoang ngay hoac dung khung thoi gian lon hon.")
    return run_backtest(bars6, symbol, req.timeframe, strategies)
