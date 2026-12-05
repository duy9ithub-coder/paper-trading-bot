#!/usr/bin/env python3
"""Client keo bars tu Alpaca Market Data API (chi thu vien chuan).

Ho tro ca co phieu (v2/stocks) va crypto (v1beta3/crypto/us), co
phan trang next_page_token. Key doc tu bien moi truong o tang app —
file nay chi nhan key qua tham so, KHONG tu doc env, KHONG ghi log key.

Loi mang/loi HTTP duoc goi thanh AlpacaError voi thong diep doc duoc
de app.py tra ve cho frontend (khong crash, khong lo key).
"""
import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

DATA_HOST = "https://data.alpaca.markets"
PAGE_LIMIT = 10000


class AlpacaError(Exception):
    """Loi khi goi Alpaca (HTTP, mang, dinh dang du lieu)."""


def _parse_ts(s):
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def _get_json(url, params, headers):
    qs = urllib.parse.urlencode(params)
    req = urllib.request.Request(f"{url}?{qs}", headers=headers,
                                 method="GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            body = json.loads(e.read().decode("utf-8"))
            detail = body.get("message") or str(body)
        except Exception:
            detail = e.reason or ""
        raise AlpacaError(
            f"Alpaca tra loi HTTP {e.code}: {detail}".strip()) from e
    except urllib.error.URLError as e:
        raise AlpacaError(
            f"Khong ket noi duoc toi {DATA_HOST}: {e.reason}") from e


def fetch_bars(symbol, timeframe, start_iso, end_iso, api_key, secret_key):
    """Tra ve list (ts, open, high, low, close, volume) tang dan theo ts.

    symbol chua '/' (vd 'BTC/USD') -> crypto; con lai -> co phieu My
    (feed iex — feed mien phi cho key paper; adjustment=all de khop
    gia da dieu chinh nhu du lieu yfinance cua project).
    """
    headers = {
        "APCA-API-KEY-ID": api_key,
        "APCA-API-SECRET-KEY": secret_key,
        "Accept": "application/json",
    }
    is_crypto = "/" in symbol
    if is_crypto:
        url = f"{DATA_HOST}/v1beta3/crypto/us/bars"
        base_params = {"symbols": symbol, "timeframe": timeframe,
                       "start": start_iso, "end": end_iso,
                       "limit": PAGE_LIMIT, "sort": "asc"}
    else:
        url = f"{DATA_HOST}/v2/stocks/{urllib.parse.quote(symbol)}/bars"
        base_params = {"timeframe": timeframe, "start": start_iso,
                       "end": end_iso, "limit": PAGE_LIMIT,
                       "feed": "iex", "adjustment": "all", "sort": "asc"}

    bars = []
    page_token = None
    while True:
        params = dict(base_params)
        if page_token:
            params["page_token"] = page_token
        data = _get_json(url, params, headers)
        raw = data.get("bars")
        if is_crypto:
            raw = (raw or {}).get(symbol) or []
        for b in raw or []:
            bars.append((_parse_ts(b["t"]), float(b["o"]), float(b["h"]),
                         float(b["l"]), float(b["c"]),
                         float(b.get("v") or 0.0)))
        page_token = data.get("next_page_token")
        if not page_token:
            break
    bars.sort(key=lambda x: x[0])
    return bars
