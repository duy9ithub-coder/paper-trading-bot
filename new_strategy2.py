#!/usr/bin/env python3
"""Chien luoc MOI v2 "SMA-Core Ensemble" cho flink-topic4-merged.

RANG BUOC CUNG (Xierry chot 26/11/2026): tu bai bao Topic 4 CHI duoc
dung SMA 20/50. RSI, Bollinger va MACD (bai chi nhac MACD mot dong o
muc mo rong) deu KHONG duoc dung. Moi thanh phan con lai phai la thanh
phan NGOAI bai bao:
- Kenh Donchian (dinh 20 nen / day 10 nen) — Turtle trading, ngoai bai.
- ADX(14) Wilder — ngoai bai.
- ATR(14) Wilder — ngoai bai.
- SMA20 cua khoi luong — ngoai bai (chi dung o bien the D_VOLUME).

Thiet ke (long-only):
- BOI CANH: uptrend khi SMA20 > SMA50 (chi tu cap SMA duoc phep);
  khong mua khi SMA20 < SMA50.
- SU KIEN LOI (cua bai): SMA20 cat len SMA50 tai nen k -> mo CUA SO
  vao lenh 3 nen (k, k+1, k+2).
- XAC NHAN (ngoai bai, can >= 1 xuat hien trong cua so, khong som hon
  su kien loi):
  (a) Donchian breakout: close pha dinh cao nhat cua 20 nen TRUOC do.
      strength = (close - dinh20)/close * 100 (%).
  (b) ADX(14) cat len qua 20 va dang tang (adx[j] > adx[j-1]).
      strength = adx[j] - 20 (diem ADX vuot nguong).
- VAO: su kien loi + du xac nhan trong cua so -> mua o OPEN nen ke
  tiep nen quyet dinh. Su kien loi bi "tieu thu" sau khi da dung (mo
  lenh hoac het cua so).
- THOAT (su kien dau tien xay ra):
  * close pha day Donchian 10 nen truoc do (channel exit kieu Turtle)
    -> thoat o open nen ke;
  * SMA20 cat xuong SMA50 -> thoat o open nen ke;
  * trailing stop 3*ATR(14) tu dinh ke tu khi vao (trong nen; stop cua
    nen i chi dung dinh/ATR den het nen i-1 — khong nhin truoc);
  * stop cung 5% duoi gia vao (luon bat; cung la khoang stop tinh
    sizing nhu cac ban truoc).
  QUY TAC NOI THOAT (rieng cau hinh chinh, rut tu bai hoc ensemble
  v1): khi lai chua thuc hien tinh o close nen truoc > 2*ATR thi VO
  HIEU trailing ATR cho phan con lai cua lenh ( khoa trang thai) —
  chi con channel exit + SMA cross quan ly, de lenh thang chay tiep.

Quy uoc backtest ke nguyen tu ban da hieu chinh (backtest.py):
- Phi 0,1%/chieu; sizing rui ro 2% equity / khoang stop 5%;
  qty = min((equity*2%)/(entry*5%), cash/(entry*(1+phi))).
- Quyet dinh o close nen i -> khop OPEN nen i+1; stop trong nen cham
  low thi thoat o gia stop (gap qua stop thi thoat o open); cuoi du
  lieu thanh ly o close nen cuoi.
- BTC: gop nen 1m thanh nen 1 GIO nhu ensemble v1 (de doi chieu truc
  tiep duoc voi v1); co phieu nen ngay.

5 cau hinh chay doi chung (bao cao TAT CA, chong cherry-picking):
- MAIN:       loi + >=1 xac nhan + channel exit + trailing ATR +
              quy tac noi thoat.
- A_CORE_ONLY: chi loi SMA (vao khi cat len, thoat khi cat xuong +
              stop cung) — chinh la MA goc; so phai khop MA plain cua
              ban gop (co kiem chung tu dong trong main(), gom ca BTC
              khung 1m de doi chieu voi MA plain 1m da biet).
- B_BOTH:     bat buoc CA HAI xac nhan trong cua so; con lai nhu MAIN.
- C_NO_RELAX: nhu MAIN nhung TAT quy tac noi thoat (trailing ATR
              luon bat).
- D_VOLUME:   nhu MAIN + dieu kien khoi luong tai nen quyet dinh:
              volume > SMA20(volume).

Xuat output/new_strategy2/: results.json, summary.csv,
signals_<ASSET>.jsonl (cau hinh MAIN, co strength do that),
trades_<ASSET>_<CONFIG>.csv.

Chay: python3 new_strategy2.py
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
RELAX_ATR_MULT = 2.0
ENTRY_WINDOW = 3
ADX_PERIOD = 14
ADX_THRESHOLD = 20.0
DONCHIAN_ENTRY = 20
DONCHIAN_EXIT = 10

CONFIGS = {
    "MAIN":        {"confirm": 1, "vol_filter": False, "trailing": True,
                    "relax": True,  "donchian_exit": True},
    "A_CORE_ONLY": {"confirm": 0, "vol_filter": False, "trailing": False,
                    "relax": False, "donchian_exit": False},
    "B_BOTH":      {"confirm": 2, "vol_filter": False, "trailing": True,
                    "relax": True,  "donchian_exit": True},
    "C_NO_RELAX":  {"confirm": 1, "vol_filter": False, "trailing": True,
                    "relax": False, "donchian_exit": True},
    "D_VOLUME":    {"confirm": 1, "vol_filter": True,  "trailing": True,
                    "relax": True,  "donchian_exit": True},
}


# ------------------------------------------------------------------ du lieu
def load_bars_vol(path):
    """Nhu backtest.load_bars nhung giu them volume (cot 6 neu co)."""
    bars, vols = [], []
    with open(path, encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            bars.append((int(row["t"]), float(row["open"]),
                         float(row["high"]), float(row["low"]),
                         float(row["close"])))
            vols.append(float(row.get("volume") or 0.0))
    order = sorted(range(len(bars)), key=lambda i: bars[i][0])
    return [bars[i] for i in order], [vols[i] for i in order]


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


def adx_wilder(bars, n=14):
    """ADX Wilder chuan: lam tron +DM/-DM/TR bang Wilder smoothing,
    DX = 100*|(+DI)-(-DI)|/((+DI)+(-DI)), ADX = Wilder smoothing cua DX.
    out[i] la ADX tai close nen i (None khi chua du du lieu)."""
    n_bars = len(bars)
    out = [None] * n_bars
    if n_bars <= 2 * n:
        return out
    tr = [0.0] * n_bars
    pdm = [0.0] * n_bars
    mdm = [0.0] * n_bars
    for i in range(1, n_bars):
        h, l, ph, pl, pc = (bars[i][2], bars[i][3], bars[i - 1][2],
                            bars[i - 1][3], bars[i - 1][4])
        tr[i] = max(h - l, abs(h - pc), abs(l - pc))
        up, dn = h - ph, pl - l
        pdm[i] = up if (up > dn and up > 0) else 0.0
        mdm[i] = dn if (dn > up and dn > 0) else 0.0
    # Wilder smoothing: seed = tong n gia tri dau (i = 1..n)
    s_tr = sum(tr[1:n + 1])
    s_p = sum(pdm[1:n + 1])
    s_m = sum(mdm[1:n + 1])
    dx = [None] * n_bars

    def dx_at(i):
        if s_tr <= 0:
            return 0.0
        pdi = 100.0 * s_p / s_tr
        mdi = 100.0 * s_m / s_tr
        return 100.0 * abs(pdi - mdi) / (pdi + mdi) if (pdi + mdi) > 0 else 0.0

    dx[n] = dx_at(n)
    for i in range(n + 1, n_bars):
        s_tr = s_tr - s_tr / n + tr[i]
        s_p = s_p - s_p / n + pdm[i]
        s_m = s_m - s_m / n + mdm[i]
        dx[i] = dx_at(i)
    # ADX: seed = trung binh DX o i = n .. 2n-1, dat tai i = 2n-1
    seed = [dx[i] for i in range(n, 2 * n)]
    if any(v is None for v in seed):
        return out
    adx = sum(seed) / n
    out[2 * n - 1] = adx
    for i in range(2 * n, n_bars):
        adx = (adx * (n - 1) + dx[i]) / n
        out[i] = adx
    return out


def donchian_high(bars, n):
    """Dinh cao nhat cua n nen TRUOC nen i (khong gom nen i)."""
    out = [None] * len(bars)
    for i in range(n, len(bars)):
        out[i] = max(b[2] for b in bars[i - n:i])
    return out


def donchian_low(bars, n):
    """Day thap nhat cua n nen TRUOC nen i (khong gom nen i)."""
    out = [None] * len(bars)
    for i in range(n, len(bars)):
        out[i] = min(b[3] for b in bars[i - n:i])
    return out


def compute_indicators(bars, vols):
    closes = [b[4] for b in bars]
    return {
        "sma20": sma_series(closes, 20),
        "sma50": sma_series(closes, 50),
        "atr": atr_wilder(bars, 14),
        "adx": adx_wilder(bars, ADX_PERIOD),
        "dhigh20": donchian_high(bars, DONCHIAN_ENTRY),
        "dlow10": donchian_low(bars, DONCHIAN_EXIT),
        "vol_sma20": sma_series(vols, 20),
    }


# ------------------------------------------------------- su kien + tin hieu
def compute_events(bars, ind):
    """Tra ve (core_up, core_down, confirm) — cac dict theo chi so nen.
    confirm[i] = list[(loai, strength)] cua cac xac nhan tai nen i."""
    closes = [b[4] for b in bars]
    s20, s50 = ind["sma20"], ind["sma50"]
    adx, dh = ind["adx"], ind["dhigh20"]
    core_up, core_down, confirm = {}, {}, {}
    for i in range(1, len(bars)):
        if None not in (s20[i - 1], s50[i - 1], s20[i], s50[i]):
            if s20[i - 1] <= s50[i - 1] and s20[i] > s50[i]:
                core_up[i] = (s20[i] - s50[i]) / closes[i] * 100.0
            elif s20[i - 1] >= s50[i - 1] and s20[i] < s50[i]:
                core_down[i] = (s50[i] - s20[i]) / closes[i] * 100.0
        confs = []
        if dh[i] is not None and closes[i] > dh[i]:
            confs.append(("DONCHIAN_BREAKOUT",
                          (closes[i] - dh[i]) / closes[i] * 100.0))
        if adx[i - 1] is not None and adx[i] is not None:
            if adx[i - 1] <= ADX_THRESHOLD < adx[i] and adx[i] > adx[i - 1]:
                confs.append(("ADX_CROSS_UP", adx[i] - ADX_THRESHOLD))
        if confs:
            confirm[i] = confs
    return core_up, core_down, confirm


def generate_entries(bars, ind, vols, core_up, confirm, cfg):
    """entries: dict bar_idx -> chi tiet tin hieu (quyet dinh o close nen
    do, khop open nen ke). Mo phong khong biet vi the nen tin hieu duoc
    phat doc lap; mo phong bo qua tin hieu khi dang nam giu."""
    entries = {}
    if cfg["confirm"] == 0:
        for i, strength in core_up.items():
            entries[i] = {
                "bar": i, "ts": bars[i][0],
                "core_strength": round(strength, 4),
                "confirmations": [],
                "total_strength": round(strength, 4),
            }
        return entries
    core_bar = None  # su kien loi gan nhat chua tieu thu
    for i in range(len(bars)):
        if i in core_up:
            core_bar = i
        if core_bar is None:
            continue
        if i - core_bar >= ENTRY_WINDOW:
            core_bar = None  # het cua so
            continue
        # xac nhan trong [core_bar, i]
        seen = {}
        for j in range(core_bar, i + 1):
            for kind, strength in confirm.get(j, []):
                seen[kind] = (j, strength)
        if len(seen) < cfg["confirm"]:
            continue
        # boi canh: khong mua khi SMA20 < SMA50
        s20, s50 = ind["sma20"][i], ind["sma50"][i]
        if s20 is None or s50 is None or s20 < s50:
            continue
        if cfg["vol_filter"]:
            vs = ind["vol_sma20"][i]
            if vs is None or not (vols[i] > vs):
                continue
        entries[i] = {
            "bar": i, "ts": bars[i][0],
            "core_bar_offset": i - core_bar,
            "core_strength": round(core_up[core_bar], 4),
            "confirmations": [
                {"type": k, "bar_offset": i - j, "strength": round(s, 4)}
                for k, (j, s) in sorted(seen.items())],
            "total_strength": round(
                core_up[core_bar] + sum(s for _, s in seen.values()), 4),
        }
        core_bar = None  # tieu thu su kien loi
    return entries


def generate_exit_events(bars, ind, core_down, cfg):
    """exit_events: dict bar_idx -> ly do (quyet dinh o close, khop open
    nen ke)."""
    closes = [b[4] for b in bars]
    dl = ind["dlow10"]
    events = {}
    for i in range(len(bars)):
        if i in core_down:
            events.setdefault(i, "sma-cross-down")
            continue
        if cfg["donchian_exit"] and dl[i] is not None and closes[i] < dl[i]:
            events.setdefault(i, "donchian-exit")
    return events


# ---------------------------------------------------------------- mo phong
def simulate_sma_core(bars, ind, entries, exit_events, cfg, start_equity,
                      label):
    """Cung sizing/phi/khop lenh voi backtest.simulate cua ban B, cong:
    thoat theo su kien (open nen ke) + trailing stop 3*ATR (trong nen)
    + quy tac noi thoat (khoa trang thai khi lai > 2*ATR o close truoc).
    """
    fee = backtest.FEE_PCT / 100.0
    cash = start_equity
    qty = 0.0
    entry_price = entry_ts = entry_bar = None
    entry_cost = 0.0
    fixed_stop = None
    peak_high = None
    relaxed = False
    pending_entry = None
    pending_exit = None
    trades = []
    equity_series = []
    atr = ind["atr"]
    closes = [b[4] for b in bars]

    def close_position(price, ts, reason):
        nonlocal cash, qty, entry_price, entry_ts, entry_bar
        nonlocal fixed_stop, peak_high, relaxed
        gross = qty * price
        f = gross * fee
        cash += gross - f
        trades.append({
            "mode": label, "strategy": "SMA_CORE",
            "entry_ts": entry_ts, "entry_price": round(entry_price, 2),
            "exit_ts": ts, "exit_price": round(price, 2),
            "qty": round(qty, 6), "pnl": round((gross - f) - entry_cost, 2),
            "reason": reason,
        })
        qty = 0.0
        entry_price = entry_ts = entry_bar = fixed_stop = peak_high = None
        relaxed = False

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
                relaxed = False
        pending_entry = None
        # 2) stop trong nen (chi tu nen sau nen vao; stop cua nen i dung
        #    dinh + ATR den het nen i-1, lai chua thuc hien o close i-1)
        if qty > 0.0 and entry_bar is not None and i > entry_bar:
            if (cfg["relax"] and not relaxed and atr[i - 1] is not None
                    and closes[i - 1] - entry_price
                    > RELAX_ATR_MULT * atr[i - 1]):
                relaxed = True
            active = fixed_stop
            reason = "stop-loss"
            if (cfg["trailing"] and not relaxed and atr[i - 1] is not None
                    and peak_high is not None):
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
def aggregate_1h(bars, vols):
    buckets = {}
    order = []
    for (t, o, h, l, c), v in zip(bars, vols):
        k = t // 3600 * 3600
        if k not in buckets:
            buckets[k] = [[k, o, h, l, c], v]
            order.append(k)
        else:
            b = buckets[k]
            b[0][2] = max(b[0][2], h)
            b[0][3] = min(b[0][3], l)
            b[0][4] = c
            b[1] += v
    return ([tuple(buckets[k][0]) for k in order],
            [buckets[k][1] for k in order])


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_asset(bars, vols, cfg, start_equity, label):
    ind = compute_indicators(bars, vols)
    core_up, core_down, confirm = compute_events(bars, ind)
    entries = generate_entries(bars, ind, vols, core_up, confirm, cfg)
    exits = generate_exit_events(bars, ind, core_down, cfg)
    series, trades = simulate_sma_core(bars, ind, entries, exits, cfg,
                                       start_equity, label)
    return series, trades, entries, ind


def metrics_for(series, trades, bars, benchmark_pct, bars_per_year, capital,
                exposure_override=None):
    idx = {b[0]: i for i, b in enumerate(bars)}
    return metrics_mod.compute_metrics(series, trades, idx, benchmark_pct,
                                       bars_per_year, capital,
                                       exposure_override=exposure_override)


def leg_exposure_pct(trades, bars):
    idx = {b[0]: i for i, b in enumerate(bars)}
    hb = 0
    for t in trades:
        ei, xi = idx.get(t["entry_ts"]), idx.get(t["exit_ts"])
        if ei is not None and xi is not None:
            hb += max(0, xi - ei)
    return hb / len(bars) * 100.0 if bars else 0.0


def merged_ma_plain(asset):
    path = os.path.join(BASE, "output", "merged", "results.json")
    with open(path, encoding="utf-8") as f:
        merged = json.load(f)
    p = merged["assets"][asset]["modes"]["MA"]["plain"]
    keys = ("total_return_pct", "max_drawdown_pct", "sharpe", "sortino",
            "profit_factor", "trades", "win_rate_pct", "exposure_pct")
    return {k: p.get(k) for k in keys}


def v1_main(asset):
    path = os.path.join(BASE, "output", "new_strategy", "results.json")
    with open(path, encoding="utf-8") as f:
        v1 = json.load(f)
    m = v1["assets"][asset]["configs"]["MAIN"]
    keys = ("total_return_pct", "max_drawdown_pct", "sharpe", "sortino",
            "profit_factor", "trades", "win_rate_pct", "exposure_pct")
    return {k: m.get(k) for k in keys}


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
    out_dir = os.path.join(BASE, "output", "new_strategy2")
    os.makedirs(out_dir, exist_ok=True)
    results = {
        "meta": {
            "strategy": "SMA-Core Ensemble (v2)",
            "constraint": "Tu bai Topic 4 chi dung SMA 20/50; RSI, "
                          "Bollinger, MACD khong duoc dung.",
            "design": {
                "from_article": "SMA20/SMA50 crossover (su kien loi + boi "
                                "canh SMA20 > SMA50)",
                "external": "Donchian channel (20/10, Turtle), ADX(14) "
                            "Wilder, ATR(14) Wilder, SMA20(volume)",
                "entry": "SMA20 cat len SMA50 mo cua so 3 nen; can >= 1 "
                         "xac nhan (Donchian breakout dinh 20 nen truoc, "
                         "hoac ADX cat len qua 20 dang tang) trong cua so "
                         "-> mua o open nen ke",
                "exits": "close pha day Donchian 10 nen truoc / SMA20 cat "
                         "xuong SMA50 / trailing 3*ATR tu dinh / stop "
                         "cung 5%",
                "relax_rule": "MAIN: lai chua thuc hien o close nen truoc "
                              "> 2*ATR -> vo hieu trailing ATR cho phan "
                              "con lai cua lenh (khoa trang thai)",
                "strength": "do that tai diem cat/xac nhan, ghi trong "
                            "signals_*.jsonl",
            },
            "configs": CONFIGS,
            "assumptions": {
                "start_equity": START_EQUITY,
                "fee_pct_per_side": backtest.FEE_PCT,
                "risk_pct_per_trade": backtest.RISK_PCT,
                "stop_loss_pct": backtest.STOP_PCT,
                "execution": "signal at close of bar i, fill at open of bar i+1",
                "long_only": True,
                "btc_timeframe": "1h aggregated from 1m (same as ensemble "
                                 "v1; merged BTC MA plain is 1m)",
                "bars_per_year": {"stocks_daily": 252, "btc_1h": 365 * 24},
            },
        },
        "assets": {},
    }
    summary_rows = []

    # ---- tai du lieu
    raw_bars, raw_vols = load_bars_vol(os.path.join(BASE, "data",
                                                    "btc_1m.csv"))
    btc_bars, btc_vols = aggregate_1h(raw_bars, raw_vols)
    btc_bench = (raw_bars[-1][4] - raw_bars[0][4]) / raw_bars[0][4] * 100.0
    assets_def = [("BTC", btc_bars, btc_vols, btc_bench, 365 * 24,
                   "1h (gop tu 1m)")]
    stock_data = {}
    for sym in SYMBOLS:
        b, v = load_bars_vol(os.path.join(BASE, "data", "stocks",
                                          f"{sym}.csv"))
        stock_data[sym] = (b, v)
        bench = (b[-1][4] - b[0][4]) / b[0][4] * 100.0
        assets_def.append((sym, b, v, bench, 252, "1d"))

    # ---- KIEM CHUNG: A_CORE_ONLY phai khop MA plain cua ban gop.
    # Co phieu: cung khung ngay. BTC: MA plain cua ban gop la khung 1m
    # nen chay kiem chung rieng tren nen 1m goc.
    verification = {}
    cfg_core = CONFIGS["A_CORE_ONLY"]
    s, t, _, _ = run_asset(raw_bars, raw_vols, cfg_core, START_EQUITY,
                           "BTC-1m-CORE-CHECK")
    m_chk = metrics_for(s, t, raw_bars, btc_bench, 365 * 1440, START_EQUITY)
    ref = merged_ma_plain("BTC")
    verification["BTC_1m_core_only_vs_MA_plain"] = {
        "core_only": {k: m_chk[k] for k in
                      ("total_return_pct", "max_drawdown_pct", "trades")},
        "ma_plain_merged": {k: ref[k] for k in
                            ("total_return_pct", "max_drawdown_pct",
                             "trades")},
        "match": (m_chk["total_return_pct"] == ref["total_return_pct"]
                  and m_chk["trades"] == ref["trades"]),
    }
    print(f"[chk] BTC 1m CORE_ONLY: lai/lo {m_chk['total_return_pct']:+.2f}% "
          f"lenh {m_chk['trades']} | MA plain: {ref['total_return_pct']:+.2f}% "
          f"lenh {ref['trades']} | match={verification['BTC_1m_core_only_vs_MA_plain']['match']}")
    for sym in SYMBOLS:
        b, v = stock_data[sym]
        bench = (b[-1][4] - b[0][4]) / b[0][4] * 100.0
        s, t, _, _ = run_asset(b, v, cfg_core, START_EQUITY, f"{sym}-CHK")
        m_chk = metrics_for(s, t, b, bench, 252, START_EQUITY)
        ref = merged_ma_plain(sym)
        ok = (m_chk["total_return_pct"] == ref["total_return_pct"]
              and m_chk["trades"] == ref["trades"])
        verification[f"{sym}_core_only_vs_MA_plain"] = {
            "core_only": {k: m_chk[k] for k in
                          ("total_return_pct", "max_drawdown_pct", "trades")},
            "ma_plain_merged": {k: ref[k] for k in
                                ("total_return_pct", "max_drawdown_pct",
                                 "trades")},
            "match": ok,
        }
        print(f"[chk] {sym} CORE_ONLY: {m_chk['total_return_pct']:+.2f}% "
              f"lenh {m_chk['trades']} | MA plain: "
              f"{ref['total_return_pct']:+.2f}% lenh {ref['trades']} | "
              f"match={ok}")
    results["meta"]["verification_core_only_vs_ma_plain"] = verification

    leg_series = {c: [] for c in CONFIGS}
    leg_trades = {c: [] for c in CONFIGS}
    leg_expo = {c: [] for c in CONFIGS}
    leg_start = START_EQUITY / len(SYMBOLS)

    for name, bars, vols, bench, bpy, tf in assets_def:
        entry = {"timeframe": tf, "bars": len(bars),
                 "from": iso(bars[0][0]), "to": iso(bars[-1][0]),
                 "benchmark_pct": round(bench, 2), "configs": {},
                 "comparison": {
                     "MA_plain_merged": merged_ma_plain(name),
                     "ENSEMBLE_V1_MAIN": v1_main(name),
                     "buy_and_hold_pct": round(bench, 2)}}
        for cname, cfg in CONFIGS.items():
            series, trades, entries, ind = run_asset(
                bars, vols, cfg, START_EQUITY, f"{name}-{cname}")
            m = metrics_for(series, trades, bars, bench, bpy, START_EQUITY)
            entry["configs"][cname] = m
            write_trades(os.path.join(out_dir, f"trades_{name}_{cname}.csv"),
                         trades)
            summary_rows.append({"asset": name, "config": cname, **{
                k: m[k] for k in ("total_return_pct", "max_drawdown_pct",
                                  "sharpe", "sortino", "profit_factor",
                                  "trades", "win_rate_pct", "exposure_pct",
                                  "total_fees_usd")}})
            print(f"[ens2] {name:6s} {cname:11s} lai/lo "
                  f"{m['total_return_pct']:+8.2f}%  DD "
                  f"{m['max_drawdown_pct']:7.2f}%  Sharpe {m['sharpe']}  "
                  f"PF {m['profit_factor']}  lenh {m['trades']:3d}  "
                  f"win {m['win_rate_pct']:5.1f}%  expo {m['exposure_pct']}%")
            if cname == "MAIN":
                with open(os.path.join(out_dir, f"signals_{name}.jsonl"),
                          "w", encoding="utf-8") as f:
                    for i in sorted(entries):
                        e = entries[i]
                        f.write(json.dumps({
                            "ts": e["ts"], "iso": iso(e["ts"]),
                            "symbol": name, "strategy": "SMA_CORE",
                            "side": "BUY", "price": bars[i][4],
                            "details": {
                                "core": "SMA20 cross up SMA50",
                                "core_strength": e["core_strength"],
                                "confirmations": e["confirmations"],
                                "total_strength": e["total_strength"]},
                        }, ensure_ascii=False) + "\n")
            if name in stock_data:
                s2, t2, _, _ = run_asset(bars, vols, cfg, leg_start,
                                         f"{name}-{cname}")
                leg_series[cname].append(dict(s2))
                leg_trades[cname].extend(t2)
                leg_expo[cname].append(leg_exposure_pct(t2, bars))
        results["assets"][name] = entry

    # ---- Danh muc co phieu chia deu (chan 20k/ma nhu backtest_stocks)
    from backtest_stocks import combine_legs  # noqa: E402
    port_bench = round(sum(results["assets"][s]["benchmark_pct"]
                           for s in SYMBOLS) / len(SYMBOLS), 2)
    ref_bars = stock_data[SYMBOLS[0]][0]
    pentry = {"timeframe": "1d", "bars": len(ref_bars),
              "from": iso(ref_bars[0][0]), "to": iso(ref_bars[-1][0]),
              "benchmark_pct": port_bench, "configs": {},
              "comparison": {
                  "MA_plain_merged": merged_ma_plain("PORTFOLIO"),
                  "ENSEMBLE_V1_MAIN": v1_main("PORTFOLIO"),
                  "buy_and_hold_pct": port_bench}}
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
        print(f"[ens2] PORTFOLIO {cname:11s} lai/lo "
              f"{m['total_return_pct']:+8.2f}%  DD {m['max_drawdown_pct']:7.2f}%  "
              f"Sharpe {m['sharpe']}  PF {m['profit_factor']}  "
              f"lenh {m['trades']:3d}  win {m['win_rate_pct']:5.1f}%  "
              f"expo {m['exposure_pct']}%")
    results["assets"]["PORTFOLIO"] = pentry

    with open(os.path.join(out_dir, "results.json"), "w",
              encoding="utf-8") as f:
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
    print(f"[ens2] -> {out_dir}/results.json, summary.csv, "
          f"signals_*.jsonl, trades_*.csv")


if __name__ == "__main__":
    main()
