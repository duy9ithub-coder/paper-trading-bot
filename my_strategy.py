#!/usr/bin/env python3
"""Chien luoc TU THIET KE cua Minewa: "Nén–Bùng–Giữ"
(Compression–Expansion–Hold, CEH) cho flink-topic4-merged.

LUAN DIEM: thi truong luan phien giua pha NEN (bien dong thap, khong
huong — noi cac chi bao xu huong chet vi whipsaw va phi) va pha BUNG
(bien dong vot len mang theo huong). CEH chi giao dich tai diem bung
phat MOI, co vi the theo ngan sach bien dong, va CAM duoi theo giua
song (khoa vao lai: sau khi thoat phai qua mot pha nen MOI).
CEH dua tren y tuong chung ve cum bien dong (volatility clustering),
nhung toan bo luat cu the duoi day la thiet ke rieng, khong sao chep
chien luoc co ten nao. Khong dung RSI/Bollinger/MACD/SMA-crossover lam
tin hieu — chi can ATR va phan vi.

LUAT (long-only):
- Bien dong: ATR%(t) = ATR(14)/close. Nguong nen DONG = phan vi 25
  cua ATR% trong 100 nen gan nhat (tinh tren ATR% cua chinh tai san).
- PHA NEN: ATR% < nguong nen trong it nhat 5 nen lien tiep -> trang
  thai "da nen" (armed, khoa cho den khi bung kich hoat).
- KICH HOAT BUNG: nen dau tien SAU khi da nen thoa CA BA:
  (1) bien do high-low > 1,8 * ATR(14);
  (2) close nam trong 25% tren cung cua bien do nen
      (close >= low + 0,75*(high-low));
  (3) close > open.
  -> BUY tai open nen ke tiep.
- SIZING theo ngan sach bien dong: rui ro co dinh 1% von/lenh,
  khoang stop = 2*ATR tai diem vao (ATR cua nen tin hieu)
  -> qty = (1% * equity) / (2*ATR). KHAC sizing 2%/stop 5% co dinh
  cua cac ban truoc — day la mot phan ban sac cua CEH.
- THOAT (su kien dau tien):
  (a) trailing stop: close < dinh close ke tu khi vao - 2,5*ATR(14)
      hien tai (quyet dinh o close -> thoat o open nen ke);
  (b) can bung: ATR% roi lai duoi nguong nen 5 nen lien tiep
      (quyet dinh o close -> thoat o open nen ke);
  (c) stop cung ban dau: 2*ATR (ATR nen tin hieu) duoi gia vao,
      trong nen, cham low thi thoat o gia stop (gap qua thi o open),
      chi tu nen sau nen vao — lop bao ve truoc khi trailing vuot len.
- KHOA VAO LAI: sau khi thoat, bat buoc qua mot pha nen MOI (du 5
  nen, dem lai tu nen sau nen khop thoat) moi duoc vao lai.

QUY UOC: phi 0,1%/chieu (metrics.py cua ban gop); quyet dinh o close
nen i -> khop OPEN nen i+1; cuoi du lieu thanh ly o close nen cuoi.
Du lieu: BTC nen 1h gop tu 1m; 5 blue-chip nen ngay + danh muc chia
deu 20k/ma (combine_legs nhu backtest_stocks).

KIEM CHUNG DO BEN:
- Chia doi cua so co phieu tai 2024-05-01 UTC nhu solo lab: chi bao
  va tin hieu vao sinh tren TOAN BO lich su (trang thai nen/khoa theo
  quy dao toan cuc cua lan chay day du), moi nua mo phong lai voi von
  100k (chan danh muc 20k/ma), luat thoat tinh lai trong nua. Gioi han
  cua phuong phap (ke nguyen solo lab): neu trong nua, mot thoat xay
  ra tre hon lan chay day du, tin hieu vao ke tiep co the bi bo qua vi
  con dang nam giu — chap nhan va ghi ro.
- Ablation (chi chay toan cua so):
  A_NO_LOCK:        bo khoa vao lai (thoat xong chi can nen bung ke).
  B_NO_COMPRESSION: bo yeu cau pha nen (vao o MOI nen bung thoa 3
                    dieu kien khi dang trong).
  C_FIXED_SIZING:   sizing co dinh kieu cu (rui ro 2% / stop 5% —
                    ca khoang tinh sizing lan stop cung) thay ngan
                    sach bien dong; cac luat vao/thoat con lai giu.

Xuat output/my_strategy/: results.json, summary.csv,
signals_<ASSET>.jsonl (cau hinh MAIN, kem trang thai nen/bung),
trades_<ASSET>_<CONFIG>.csv.
Chay: python3 my_strategy.py
"""
import csv
import json
import math
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backtest  # noqa: E402  (hang so FEE_PCT)
import metrics as metrics_mod  # noqa: E402  (chi de ghi nguon; dung metrics_for)
from backtest_stocks import combine_legs  # noqa: E402
from new_strategy2 import (  # noqa: E402  (tien ich da kiem chung)
    aggregate_1h, atr_wilder, iso, leg_exposure_pct, load_bars_vol,
    merged_ma_plain, metrics_for)

BASE = os.path.dirname(os.path.abspath(__file__))
START_EQUITY = 100_000.0
SYMBOLS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"]
SPLIT_TS = int(datetime(2024, 5, 1, tzinfo=timezone.utc).timestamp())

ATR_N = 14
PCTL_WINDOW = 100
PCTL_Q = 0.25
COMP_BARS = 5          # so nen nen lien tiep de "da nen"
EXP_RANGE_MULT = 1.8   # bien do nen bung > 1,8 * ATR
EXP_CLOSE_POS = 0.75   # close trong 25% tren cung cua bien do
RISK_PCT_VOL = 1.0     # ngan sach bien dong: rui ro 1% von/lenh
STOP_ATR_MULT = 2.0    # khoang stop = 2*ATR tai diem vao
TRAIL_ATR_MULT = 2.5   # trailing: dinh close - 2,5*ATR hien tai
EXH_BARS = 5           # ATR% duoi nguong 5 nen lien tiep -> can bung

CONFIGS = {
    "MAIN":           {"lock": True,  "need_compression": True,
                       "sizing": "vol"},
    "A_NO_LOCK":      {"lock": False, "need_compression": True,
                       "sizing": "vol"},
    "B_NO_COMPRESSION": {"lock": True, "need_compression": False,
                         "sizing": "vol"},
    "C_FIXED_SIZING": {"lock": True,  "need_compression": True,
                       "sizing": "fixed"},
}


# ---------------------------------------------------------------- chi bao
def percentile(sorted_vals, q):
    """Phan vi theo noi suy tuyen tinh (kieu numpy 'linear')."""
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def compute_ceh_indicators(bars):
    """ATR(14) Wilder, ATR% = ATR/close, nguong nen = phan vi 25 cua
    ATR% trong 100 nen gan nhat (gom nen hien tai), compressed[i] =
    ATR%(i) < nguong(i). Tat ca can theo chi so nen cua bars."""
    atr = atr_wilder(bars, ATR_N)
    n = len(bars)
    atr_pct = [None] * n
    for i in range(n):
        if atr[i] is not None and bars[i][4] > 0:
            atr_pct[i] = atr[i] / bars[i][4] * 100.0
    threshold = [None] * n
    compressed = [False] * n
    for i in range(n):
        if i + 1 >= PCTL_WINDOW:
            window = atr_pct[i + 1 - PCTL_WINDOW:i + 1]
            if all(v is not None for v in window):
                threshold[i] = percentile(sorted(window), PCTL_Q)
                compressed[i] = atr_pct[i] < threshold[i]
    return {"atr": atr, "atr_pct": atr_pct, "threshold": threshold,
            "compressed": compressed}


def slice_ind(ind, idx_list):
    return {k: [v[i] for i in idx_list] for k, v in ind.items()}


def is_expansion(bars, ind, i):
    """Ba dieu kien bung tai nen i (dung ATR cua chinh nen i)."""
    atr = ind["atr"][i]
    if atr is None or atr <= 0:
        return False
    _t, o, h, l, c = bars[i]
    rng = h - l
    if rng <= 0:
        return False
    return (rng > EXP_RANGE_MULT * atr
            and c >= l + EXP_CLOSE_POS * rng
            and c > o)


# ---------------------------------------------------------------- mo phong
def simulate_ceh(bars, ind, cfg, start_equity, label,
                 entries_override=None):
    """Mo phong CEH. Khi entries_override is None: may trang thai
    nen/bung/khoa chay truc tiep trong vong lap (tin hieu vao phu
    thuoc diem thoat that). Khi co entries_override (tap chi so nen
    QUYET DINH vao cua lan chay day du): dung cac tin hieu do, luat
    thoat van tinh lai trong lan chay nay (dung cho chia doi cua so).

    Tra ve (equity_series, trades, signals) — signals chi co o lan
    chay day du (entries_override is None)."""
    fee = backtest.FEE_PCT / 100.0
    atr = ind["atr"]
    cash = start_equity
    qty = 0.0
    entry_price = entry_ts = entry_bar = None
    entry_cost = 0.0
    hard_stop = None
    peak_close = None
    exh_count = 0
    pending_entry = None
    pending_exit = None
    trades = []
    signals = []
    equity_series = []

    # trang thai nen (chi dung khi khong co entries_override)
    armed = not cfg["need_compression"]  # B: khong can nen -> luon san sang
    comp_run = 0
    comp_blocked_through = -1  # nen <= chi so nay khong dem vao pha nen

    def close_position(price, ts, reason):
        nonlocal cash, qty, entry_price, entry_ts, entry_bar
        nonlocal hard_stop, peak_close, exh_count
        gross = qty * price
        f = gross * fee
        cash += gross - f
        trades.append({
            "mode": label, "strategy": "CEH",
            "entry_ts": entry_ts, "entry_price": round(entry_price, 4),
            "exit_ts": ts, "exit_price": round(price, 4),
            "qty": round(qty, 6),
            "pnl": round((gross - f) - entry_cost, 2),
            "reason": reason,
        })
        qty = 0.0
        entry_price = entry_ts = entry_bar = hard_stop = peak_close = None
        exh_count = 0

    def on_exit(bar_idx):
        """Cap nhat khoa vao lai sau khi mot thoat vua khop tai nen
        bar_idx."""
        nonlocal armed, comp_run, comp_blocked_through
        if not cfg["need_compression"]:
            armed = True
        elif cfg["lock"]:
            armed = False
            comp_run = 0
            comp_blocked_through = bar_idx
        else:  # A_NO_LOCK: san sang ngay cho nen bung ke tiep
            armed = True

    for i, (t, o, h, l, c) in enumerate(bars):
        # 1) khop thoat cho o open
        if pending_exit is not None and qty > 0.0:
            close_position(o, t, pending_exit)
            on_exit(i)
        pending_exit = None
        # 2) khop vao o open
        if pending_entry is not None and qty == 0.0:
            atr_sig = pending_entry["atr"]
            if cfg["sizing"] == "vol":
                q = (cash * RISK_PCT_VOL / 100.0) / (STOP_ATR_MULT * atr_sig)
                stop = o - STOP_ATR_MULT * atr_sig
            else:  # fixed: rui ro 2% / stop 5% nhu cac ban truoc
                q = (cash * backtest.RISK_PCT / 100.0) / \
                    (o * backtest.STOP_PCT / 100.0)
                stop = o * (1 - backtest.STOP_PCT / 100.0)
            q = min(q, cash / (o * (1 + fee)))
            if q > 0:
                gross = q * o
                f = gross * fee
                cash -= gross + f
                entry_cost = gross + f
                qty = q
                entry_price, entry_ts, entry_bar = o, t, i
                hard_stop = stop
                peak_close = None
                exh_count = 0
                armed = False
        pending_entry = None
        # 3) stop cung trong nen (chi tu nen sau nen vao)
        if qty > 0.0 and entry_bar is not None and i > entry_bar \
                and l <= hard_stop:
            px = o if o < hard_stop else hard_stop
            close_position(px, t, "hard-stop")
            on_exit(i)
        # 4) quyet dinh o close
        if qty > 0.0:
            peak_close = c if peak_close is None else max(peak_close, c)
            if atr[i] is not None and \
                    c < peak_close - TRAIL_ATR_MULT * atr[i]:
                pending_exit = "trailing-atr"
            if ind["compressed"][i]:
                exh_count += 1
            else:
                exh_count = 0
            if exh_count >= EXH_BARS and pending_exit is None:
                pending_exit = "vol-exhaustion"
        else:
            if entries_override is not None:
                if i in entries_override and atr[i] is not None:
                    pending_entry = {"bar": i, "ts": t, "atr": atr[i]}
            else:
                # kich hoat bung: dung trang thai armed khoa tu TRUOC
                # nen i (pha nen phai hoan thanh o nen truoc do)
                if armed and is_expansion(bars, ind, i):
                    rng = h - l
                    sig = {
                        "bar": i, "ts": t, "atr": atr[i],
                        "atr_pct": round(ind["atr_pct"][i], 4),
                        "threshold_pct": round(ind["threshold"][i], 4)
                        if ind["threshold"][i] is not None else None,
                        "compressed_at_signal": ind["compressed"][i],
                        "comp_run_before_signal": comp_run,
                        "range_over_atr": round(rng / atr[i], 3),
                        "close_pos_in_range": round((c - l) / rng, 3),
                        "state": "EXPANSION_TRIGGER",
                    }
                    signals.append(sig)
                    pending_entry = sig
                # cap nhat dem nen (chi khi dang trong va khong bi khoa
                # boi nen khop thoat)
                if i > comp_blocked_through:
                    if ind["compressed"][i]:
                        comp_run += 1
                    else:
                        comp_run = 0
                    if cfg["need_compression"] and comp_run >= COMP_BARS:
                        armed = True
        # 5) mark-to-market
        equity_series.append((t, cash + qty * c))

    if qty > 0.0:
        t, _, _, _, c = bars[-1]
        close_position(c, t, "end-of-data")
        equity_series[-1] = (t, cash)
    return equity_series, trades, signals


# ------------------------------------------------------------------ tien ich
def slim(m):
    keys = ("total_return_pct", "max_drawdown_pct", "sharpe", "sortino",
            "profit_factor", "trades", "win_rate_pct", "exposure_pct",
            "total_fees_usd")
    return {k: m[k] for k in keys}


def solo_ref(asset):
    """So Supertrend solo (va MA lab cung khung BTC) tu solo_lab."""
    path = os.path.join(BASE, "output", "solo_lab", "results.json")
    with open(path, encoding="utf-8") as f:
        solo = json.load(f)
    return solo["assets"][asset]["candidates"]["SUPERTREND"]


def write_trades(path, trades):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["mode", "strategy", "entry_ts",
                                          "entry_price", "exit_ts",
                                          "exit_price", "qty", "pnl",
                                          "reason"])
        w.writeheader()
        w.writerows(trades)


def main():
    out_dir = os.path.join(BASE, "output", "my_strategy")
    os.makedirs(out_dir, exist_ok=True)
    results = {
        "meta": {
            "strategy": "Nen-Bung-Giu (Compression-Expansion-Hold, CEH) "
                        "— chien luoc tu thiet ke cua Minewa",
            "thesis": "Thi truong luan phien pha nen (bien dong thap, "
                      "khong huong — chi bao xu huong chet vi whipsaw/phi) "
                      "va pha bung (bien dong vot len mang theo huong). "
                      "CEH chi vao tai diem bung phat moi, sizing theo "
                      "ngan sach bien dong, khoa vao lai cho den pha nen "
                      "moi. Dua tren y tuong chung ve cum bien dong; "
                      "toan bo luat cu the la thiet ke rieng.",
            "rules": {
                "volatility": "ATR%(t) = ATR(14)/close; nguong nen = phan "
                              "vi 25 cua ATR% trong 100 nen gan nhat",
                "compression": "ATR% < nguong trong >= 5 nen lien tiep "
                               "-> trang thai 'da nen' (khoa cho)",
                "expansion_trigger": "nen dau tien sau khi da nen thoa: "
                                     "range > 1,8*ATR(14); close trong "
                                     "25% tren cung cua bien do; close > "
                                     "open -> BUY open nen ke",
                "sizing_vol_budget": "rui ro 1% von/lenh, khoang stop "
                                     "2*ATR tai diem vao -> qty = "
                                     "(1%*equity)/(2*ATR). KHAC sizing "
                                     "2%/stop 5% cua cac ban truoc.",
                "exits": "(a) trailing: close < dinh close ke tu khi "
                         "vao - 2,5*ATR hien tai; (b) can bung: ATR% "
                         "duoi nguong 5 nen lien tiep; (c) stop cung "
                         "2*ATR duoi gia vao (trong nen)",
                "reentry_lock": "sau thoat bat buoc qua pha nen MOI (du "
                                "5 nen, dem lai tu nen sau nen khop "
                                "thoat) moi vao lai",
            },
            "configs": {
                "MAIN": "Ban chinh thuc cua CEH",
                "A_NO_LOCK": "Ablation: bo khoa vao lai",
                "B_NO_COMPRESSION": "Ablation: bo yeu cau pha nen (vao "
                                    "moi nen bung thoa 3 dieu kien)",
                "C_FIXED_SIZING": "Ablation: sizing co dinh 2%/stop 5% "
                                  "thay ngan sach bien dong",
            },
            "assumptions": {
                "start_equity": START_EQUITY,
                "fee_pct_per_side": backtest.FEE_PCT,
                "execution": "signal at close of bar i, fill at open of "
                             "bar i+1; trailing/exhaustion exits decided "
                             "at close, filled next open; hard stop "
                             "intraday at stop price (gap -> open)",
                "long_only": True,
                "btc_timeframe": "1h aggregated from 1m",
                "bars_per_year": {"stocks_daily": 252, "btc_1h": 365 * 24},
                "split_ts": SPLIT_TS,
                "split_method": "Chi bao + tin hieu vao (MAIN) sinh tren "
                                "toan bo lich su; moi nua mo phong lai "
                                "von 100k (chan 20k/ma), thoat tinh lai "
                                "trong nua — cung phuong phap solo lab.",
            },
            "references": {},
        },
        "assets": {},
        "split_window_check": {},
    }
    summary_rows = []

    # ---- moc doi chieu tu cac lan chay truoc (doc file, khong tinh lai)
    for name in ["BTC"] + SYMBOLS + ["PORTFOLIO"]:
        results["meta"]["references"][name] = {
            "MA_plain_merged": merged_ma_plain(name),
            "SUPERTREND_solo": solo_ref(name),
        }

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

    leg_start = START_EQUITY / len(SYMBOLS)
    leg_series = {c: [] for c in CONFIGS}
    leg_trades = {c: [] for c in CONFIGS}
    leg_expo = {c: [] for c in CONFIGS}
    main_entry_bars = {}   # sym -> set chi so nen quyet dinh vao (MAIN)
    main_ind = {}          # sym -> indicators tren toan bo lich su

    for name, bars, bench, bpy, tf in assets_def:
        ind = compute_ceh_indicators(bars)
        entry = {"timeframe": tf, "bars": len(bars),
                 "from": iso(bars[0][0]), "to": iso(bars[-1][0]),
                 "benchmark_pct": round(bench, 2),
                 "comparison": results["meta"]["references"][name],
                 "configs": {}}
        for cname, cfg in CONFIGS.items():
            series, trades, signals = simulate_ceh(
                bars, ind, cfg, START_EQUITY, f"{name}-{cname}")
            m = metrics_for(series, trades, bars, bench, bpy, START_EQUITY)
            entry["configs"][cname] = slim(m)
            write_trades(os.path.join(out_dir,
                                      f"trades_{name}_{cname}.csv"), trades)
            summary_rows.append({"asset": name, "config": cname,
                                 **slim(m)})
            print(f"[ceh] {name:6s} {cname:16s} "
                  f"{m['total_return_pct']:+8.2f}%  DD "
                  f"{m['max_drawdown_pct']:7.2f}%  Sharpe {m['sharpe']}  "
                  f"PF {m['profit_factor']}  lenh {m['trades']:3d}  "
                  f"win {m['win_rate_pct']:5.1f}%  expo {m['exposure_pct']}%")
            if cname == "MAIN":
                with open(os.path.join(out_dir, f"signals_{name}.jsonl"),
                          "w", encoding="utf-8") as f:
                    for s in signals:
                        f.write(json.dumps({
                            "ts": s["ts"], "iso": iso(s["ts"]),
                            "symbol": name, "strategy": "CEH",
                            "side": "BUY",
                            "price": bars[s["bar"]][4],
                            "details": {
                                "state": s["state"],
                                "atr": round(s["atr"], 4),
                                "atr_pct": s["atr_pct"],
                                "compression_threshold_pct":
                                    s["threshold_pct"],
                                "compressed_at_signal":
                                    s["compressed_at_signal"],
                                "comp_run_before_signal":
                                    s["comp_run_before_signal"],
                                "range_over_atr": s["range_over_atr"],
                                "close_pos_in_range":
                                    s["close_pos_in_range"],
                            },
                        }, ensure_ascii=False) + "\n")
                if name in stock_data:
                    main_entry_bars[name] = {s["bar"] for s in signals}
                    main_ind[name] = ind
            if name in stock_data:
                s2, t2, _ = simulate_ceh(bars, ind, cfg, leg_start,
                                         f"{name}-{cname}")
                leg_series[cname].append(dict(s2))
                leg_trades[cname].extend(t2)
                leg_expo[cname].append(leg_exposure_pct(t2, bars))
        results["assets"][name] = entry

    # ---- danh muc chia deu (toan cua so)
    ref_bars = stock_data[SYMBOLS[0]]
    port_bench = round(sum(results["assets"][s]["benchmark_pct"]
                           for s in SYMBOLS) / len(SYMBOLS), 2)
    pentry = {"timeframe": "1d", "bars": len(ref_bars),
              "from": iso(ref_bars[0][0]), "to": iso(ref_bars[-1][0]),
              "benchmark_pct": port_bench,
              "comparison": results["meta"]["references"]["PORTFOLIO"],
              "configs": {}}
    for cname in CONFIGS:
        combined = combine_legs(leg_series[cname], leg_start)
        expo = round(sum(leg_expo[cname]) / len(SYMBOLS), 2)
        m = metrics_for(combined, leg_trades[cname], ref_bars, port_bench,
                        252, START_EQUITY, exposure_override=expo)
        pentry["configs"][cname] = slim(m)
        summary_rows.append({"asset": "PORTFOLIO", "config": cname,
                             **slim(m)})
        print(f"[ceh] PORTFOLIO {cname:16s} "
              f"{m['total_return_pct']:+8.2f}%  DD "
              f"{m['max_drawdown_pct']:7.2f}%  Sharpe {m['sharpe']}  "
              f"PF {m['profit_factor']}  lenh {m['trades']:3d}  "
              f"win {m['win_rate_pct']:5.1f}%  expo {m['exposure_pct']}%")
    results["assets"]["PORTFOLIO"] = pentry

    # ---- CHIA DOI CUA SO (chi MAIN) — phuong phap nhu solo lab
    halves = {"H1": lambda b: [i for i, x in enumerate(b) if x[0] < SPLIT_TS],
              "H2": lambda b: [i for i, x in enumerate(b)
                               if x[0] >= SPLIT_TS]}
    check = {"config": "MAIN", "halves": {}}
    for hname, pick in halves.items():
        leg_s, leg_t, leg_e = [], [], []
        per_sym = {}
        for sym in SYMBOLS:
            full = stock_data[sym]
            idx_list = pick(full)
            bars_h = [full[i] for i in idx_list]
            ind_h = slice_ind(main_ind[sym], idx_list)
            pos = {g: j for j, g in enumerate(idx_list)}
            e_over = {pos[g] for g in main_entry_bars[sym]
                      if g in pos and pos[g] + 1 < len(bars_h)}
            bench_h = (bars_h[-1][4] - bars_h[0][4]) / bars_h[0][4] * 100.0
            s, t, _ = simulate_ceh(bars_h, ind_h, CONFIGS["MAIN"],
                                   START_EQUITY, f"{sym}-CEH-{hname}",
                                   entries_override=e_over)
            m = metrics_for(s, t, bars_h, bench_h, 252, START_EQUITY)
            per_sym[sym] = {"ceh_main": slim(m),
                            "buy_and_hold_pct": round(bench_h, 2)}
            s2, t2, _ = simulate_ceh(bars_h, ind_h, CONFIGS["MAIN"],
                                     leg_start, f"{sym}-CEH-{hname}",
                                     entries_override=e_over)
            leg_s.append(dict(s2))
            leg_t.extend(t2)
            leg_e.append(leg_exposure_pct(t2, bars_h))
        combined = combine_legs(leg_s, leg_start)
        expo = round(sum(leg_e) / len(SYMBOLS), 2)
        bh_h = round(sum(per_sym[s]["buy_and_hold_pct"]
                         for s in SYMBOLS) / len(SYMBOLS), 2)
        bars_ref_h = [ref_bars[i] for i in pick(ref_bars)]
        m_port = metrics_for(combined, leg_t, bars_ref_h, bh_h, 252,
                             START_EQUITY, exposure_override=expo)
        check["halves"][hname] = {
            "portfolio_ceh_main": slim(m_port),
            "buy_and_hold_pct": bh_h,
            "per_symbol": per_sym,
        }
        summary_rows.append({"asset": f"PORTFOLIO_{hname}",
                             "config": "MAIN", **slim(m_port)})
        print(f"[ceh-split] {hname}: CEH MAIN danh muc "
              f"{m_port['total_return_pct']:+.2f}%  DD "
              f"{m_port['max_drawdown_pct']:.2f}%  Sharpe {m_port['sharpe']}  "
              f"lenh {m_port['trades']}  (mua & giu {bh_h:+.2f}%)")
    # boi canh: so nua cua so cua Supertrend/MA lab tu solo lab
    solo_path = os.path.join(BASE, "output", "solo_lab", "results.json")
    with open(solo_path, encoding="utf-8") as f:
        solo = json.load(f)
    ctx = {}
    for cand in ("SUPERTREND",):
        if cand in solo.get("split_window_check", {}):
            ctx[cand] = {
                h: {"portfolio_candidate":
                    solo["split_window_check"][cand]["halves"][h]
                        ["portfolio_candidate"],
                    "portfolio_ma_lab":
                    solo["split_window_check"][cand]["halves"][h]
                        ["portfolio_ma_lab"]}
                for h in ("H1", "H2")}
    check["reference_from_solo_lab"] = ctx
    results["split_window_check"] = check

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
    print(f"[ceh] -> {out_dir}/results.json, summary.csv, "
          f"signals_*.jsonl, trades_*.csv")


if __name__ == "__main__":
    main()
