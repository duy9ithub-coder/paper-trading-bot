#!/usr/bin/env python3
"""Tai nen NGAY cua 5 ma blue-chip My (AAPL, MSFT, NVDA, AMZN, GOOGL),
cua so ~5 nam toi ngay moi nhat lay duoc.

Nguon: uu tien yfinance (auto_adjust=True — gia da dieu chinh split/co tuc);
neu yfinance khong tra du lieu thi fallback sang Nasdaq API cong khai
(api.nasdaq.com/api/quote/<SYM>/historical — gia da dieu chinh split,
chua dieu chinh co tuc), cuoi cung moi thu Stooq CSV (hien bi chan boi
man hinh kiem tra JavaScript nen thuong khong lay duoc tu sandbox).

Xuat:
- data/stocks/<SYM>.csv   : header 't,open,high,low,close,volume'
                            (t = epoch giay 00:00 UTC cua ngay giao dich)
                            — cung dinh dang job Flink dang doc.
- data/stocks/all_stocks.csv : header 'symbol,t,open,high,low,close,volume',
                            sap xep theo t roi symbol (stream theo thoi gian).

Chay: .venv/bin/python fetch_stocks.py
"""
import csv
import io
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

SYMBOLS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"]
BASE = os.environ.get("TOPIC4_HOME", os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(BASE, "data", "stocks")
YEARS = 5


def to_epoch(date_str):
    """'YYYY-MM-DD' -> epoch giay 00:00 UTC."""
    dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def fetch_yfinance(symbols, start, end):
    import yfinance as yf

    data = {}
    for sym in symbols:
        hist = yf.Ticker(sym).history(start=start, end=end, auto_adjust=True)
        if hist is None or hist.empty:
            print(f"[fetch] yfinance: {sym} rong")
            return None
        rows = []
        for idx, row in hist.iterrows():
            d = idx.strftime("%Y-%m-%d")
            rows.append((to_epoch(d), float(row["Open"]), float(row["High"]),
                         float(row["Low"]), float(row["Close"]),
                         float(row["Volume"])))
        rows.sort()
        data[sym] = rows
        print(f"[fetch] yfinance {sym}: {len(rows)} nen "
              f"{hist.index[0].date()} -> {hist.index[-1].date()}")
    return data, "yfinance (auto_adjust=True, gia da dieu chinh split + co tuc)"


def fetch_nasdaq(symbols, start_date, end_date):
    """Nasdaq API cong khai. start/end la 'YYYY-MM-DD' (API nhan MM-DD-YYYY)."""
    import json as _json

    def mdy(d):
        y, m, dd = d.split("-")
        return f"{m}-{dd}-{y}"

    data = {}
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0 Safari/537.36",
        "Accept": "application/json",
    }
    for sym in symbols:
        url = (f"https://api.nasdaq.com/api/quote/{sym}/historical"
               f"?assetclass=stocks&fromdate={mdy(start_date)}&limit=9999")
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = _json.loads(resp.read().decode("utf-8"))
        rows = []
        for row in payload["data"]["tradesTable"]["rows"]:
            mm, dd, yyyy = row["date"].split("/")
            d = f"{yyyy}-{mm}-{dd}"
            t = to_epoch(d)
            rows.append((t,
                         float(row["open"].replace("$", "").replace(",", "")),
                         float(row["high"].replace("$", "").replace(",", "")),
                         float(row["low"].replace("$", "").replace(",", "")),
                         float(row["close"].replace("$", "").replace(",", "")),
                         float(row["volume"].replace(",", ""))))
        rows.sort()
        if not rows:
            print(f"[fetch] nasdaq: {sym} rong")
            return None
        data[sym] = rows
        print(f"[fetch] nasdaq {sym}: {len(rows)} nen")
    return data, ("nasdaq api (api.nasdaq.com, gia dieu chinh split, "
                  "chua dieu chinh co tuc)")


def fetch_stooq(symbols, start_epoch):
    data = {}
    for sym in symbols:
        url = f"https://stooq.com/q/d/l/?s={sym.lower()}.us&i=d"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            text = resp.read().decode("utf-8")
        rows = []
        for row in csv.DictReader(io.StringIO(text)):
            if not row.get("Date") or row.get("Close") in (None, "", "N/D"):
                continue
            t = to_epoch(row["Date"])
            if t < start_epoch:
                continue
            rows.append((t, float(row["Open"]), float(row["High"]),
                         float(row["Low"]), float(row["Close"]),
                         float(row["Volume"])))
        rows.sort()
        if not rows:
            print(f"[fetch] stooq: {sym} rong")
            return None
        data[sym] = rows
        print(f"[fetch] stooq {sym}: {len(rows)} nen")
    return data, "stooq (CSV cong khai, gia dieu chinh split, chua dieu chinh co tuc)"


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    today = datetime.now(timezone.utc).date()
    start_date = today - timedelta(days=YEARS * 365 + 2)
    start_str = start_date.isoformat()
    end_str = (today + timedelta(days=1)).isoformat()
    start_epoch = to_epoch(start_str)

    result = None
    try:
        result = fetch_yfinance(SYMBOLS, start_str, end_str)
    except Exception as e:  # noqa: BLE001
        print(f"[fetch] yfinance loi: {e!r}")
    if result is None:
        print("[fetch] fallback sang nasdaq api...")
        try:
            result = fetch_nasdaq(SYMBOLS, start_str, end_str)
        except Exception as e:  # noqa: BLE001
            print(f"[fetch] nasdaq loi: {e!r}")
    if result is None:
        print("[fetch] fallback sang stooq...")
        result = fetch_stooq(SYMBOLS, start_epoch)
    if result is None:
        print("[fetch] THAT BAI: khong lay duoc du lieu tu ca 2 nguon")
        sys.exit(1)
    data, source = result
    # Bo nen cua phien hom nay neu chua dong cua (du lieu giua phien se lam
    # sai tin hieu/backtest): chi giu cac nen co ngay < hom nay (UTC).
    today_epoch = to_epoch(today.isoformat())
    for sym in SYMBOLS:
        before = len(data[sym])
        data[sym] = [r for r in data[sym] if r[0] < today_epoch]
        if len(data[sym]) < before:
            print(f"[fetch] {sym}: bo {before - len(data[sym])} nen phien "
                  f"chua dong cua (hom nay)")
    print(f"[fetch] nguon dung: {source}")

    combined = []
    for sym in SYMBOLS:
        path = os.path.join(OUT_DIR, f"{sym}.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["t", "open", "high", "low", "close", "volume"])
            for t, o, h, l, c, v in data[sym]:
                w.writerow([t, f"{o:.4f}", f"{h:.4f}", f"{l:.4f}",
                            f"{c:.4f}", f"{v:.0f}"])
                combined.append((t, sym, o, h, l, c, v))
        d0 = datetime.fromtimestamp(data[sym][0][0], timezone.utc).date()
        d1 = datetime.fromtimestamp(data[sym][-1][0], timezone.utc).date()
        print(f"[fetch] {sym}: {len(data[sym])} nen {d0} -> {d1} -> {path}")

    combined.sort(key=lambda r: (r[0], r[1]))
    all_path = os.path.join(OUT_DIR, "all_stocks.csv")
    with open(all_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "t", "open", "high", "low", "close", "volume"])
        for t, sym, o, h, l, c, v in combined:
            w.writerow([sym, t, f"{o:.4f}", f"{h:.4f}", f"{l:.4f}",
                        f"{c:.4f}", f"{v:.0f}"])
    print(f"[fetch] gop {len(combined)} nen -> {all_path}")
    with open(os.path.join(OUT_DIR, "SOURCE.txt"), "w", encoding="utf-8") as f:
        f.write(f"source: {source}\n")
        f.write(f"window: {start_str} -> {end_str}\n")
        f.write(f"fetched_at_utc: {datetime.now(timezone.utc).isoformat()}\n")


if __name__ == "__main__":
    main()
