"""Read-only native Bybit candles with the actual USDT quote turnover (seventh field)."""
from __future__ import annotations

import math
import threading
import time

import pandas as pd

URL = "https://api.bybit.com/v5/market/kline"
INTERVAL = {"2h": 120, "4h": 240, "6h": 360}
PAIRS = {"XRP/USDT:USDT", "SOL/USDT:USDT", "ETHFI/USDT:USDT"}
COLS = ["t", "open", "high", "low", "close", "volume", "quote_turnover"]
_cache: dict = {}
_lock = threading.Lock()


def fetch_rows(symbol: str, interval: str, end: int, limit: int) -> list:
    import requests

    res = requests.get(URL, params={"category": "linear", "symbol": symbol, "interval": interval,
                                   "end": end, "limit": limit}, timeout=8)
    res.raise_for_status()
    payload = res.json()
    result = payload.get("result") or {}
    if payload.get("retCode") != 0 or result.get("symbol") != symbol or result.get("category") != "linear":
        raise ValueError("unexpected Bybit native linear candle response")
    return result["list"]


def closed_frame(pair: str, tf: str, cutoff_ms: int, fetch=None) -> pd.DataFrame:
    """Strict closed-page coverage; fail rather than substitute quote turnover or a stale bar."""
    if pair not in PAIRS or tf not in INTERVAL:
        raise ValueError("unsupported demo14 contract/timeframe")
    step = INTERVAL[tf] * 60_000
    boundary = int(cutoff_ms) // step * step
    key = (pair, tf, boundary)
    if fetch is None:
        with _lock:
            hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < 300:
            return hit[1].copy()
    symbol = pair.split("/")[0] + "USDT"
    rows = (fetch or fetch_rows)(symbol, str(INTERVAL[tf]), boundary - 1, 1000)
    parsed = []
    for row in rows:
        if len(row) < 7:
            raise ValueError("missing native quote turnover")
        t = int(row[0])
        if t + step > boundary:
            continue
        values = [float(v) for v in row[1:7]]
        if (t % step or not all(math.isfinite(v) for v in values)
                or min(values[:4]) <= 0 or min(values[4:]) < 0):
            raise ValueError("invalid candle data")
        o, h, low, c, _, _ = values
        if low > min(o, c) or h < max(o, c):
            raise ValueError("invalid OHLC")
        parsed.append([t, *values])
    parsed.sort(key=lambda r: r[0])
    if (len(parsed) < 300 or parsed[-1][0] != boundary - step
            or any(b[0] - a[0] != step for a, b in zip(parsed, parsed[1:], strict=False))):
        raise ValueError("missing, duplicated or stale closed native candles")
    df = pd.DataFrame(parsed, columns=COLS)
    df["date"] = pd.to_datetime(df.t, unit="ms", utc=True)
    if fetch is None:
        with _lock:
            if len(_cache) >= 12:
                _cache.clear()
            _cache[key] = (time.monotonic(), df.copy())
    return df
