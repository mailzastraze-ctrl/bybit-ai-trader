"""Materialize the fixed Bybit panel for the paired Autolab benchmark. No account access."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
import json
from pathlib import Path
import time
from urllib.parse import urlencode
from urllib.request import urlopen

MARKETS = "ARPA BNB BTC CHZ ETH JST MNT OG SKL UMA VET ZEC".split()
START = int(datetime(2022, 1, 1, tzinfo=UTC).timestamp() * 1000)
END = int(datetime(2026, 12, 1, tzinfo=UTC).timestamp() * 1000)
DAY = 86_400_000
FEEDS = {
    "px": ("kline", {"interval": "60", "limit": 1000}, 0),
    "fund": ("funding/history", {"limit": 200}, "fundingRateTimestamp"),
    "oi": ("open-interest", {"intervalTime": "1d", "limit": 200}, "timestamp"),
}


def request(endpoint, params):
    url = f"https://api.bytick.com/v5/market/{endpoint}?{urlencode(params)}"
    for attempt in range(5):
        try:
            with urlopen(url, timeout=30) as response:
                body = json.load(response)
            if body["retCode"] != 0:
                raise RuntimeError(body["retMsg"])
            return body["result"]["list"]
        except (OSError, ValueError, RuntimeError):
            if attempt == 4:
                raise
            time.sleep(1 + attempt)


def fetch(coin, kind, out):
    cache = out / f"{coin}_{kind}.cache"
    if cache.exists():
        return json.loads(cache.read_text())
    endpoint, options, key = FEEDS[kind]
    limit = END - 1
    rows = {}
    while limit >= START:
        time_bounds = {"start": START, "end": limit} if kind == "px" else {"startTime": START, "endTime": limit}
        page = request(endpoint, {"category": "linear", "symbol": coin + "USDT", **options, **time_bounds})
        if not page:
            break
        earliest = limit + 1
        for row in page:
            stamp = int(row[key])
            earliest = min(earliest, stamp)
            if START <= stamp <= limit:
                rows[stamp] = row
        if earliest > limit:
            raise RuntimeError(f"Pagination did not advance for {coin} {kind}")
        limit = earliest - 1
    ordered = [rows[t] for t in sorted(rows)]
    write(cache, ordered)
    return ordered


def write(path, content):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(content, separators=(",", ":")))
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=12) as executor:
        jobs = {(coin, k): executor.submit(fetch, coin, k, out) for coin in MARKETS for k in FEEDS}
        for coin in MARKETS:
            px, fund, oi = [jobs[coin, k].result() for k in FEEDS]
            if not px:
                raise RuntimeError(f"Missing 1h history for {coin}")
            data = {k: [(int if i == 0 else float)(r[i]) for r in px] for i, k in enumerate(("t", "o", "h", "l", "c", "v"))}
            data.update(pair=f"{coin}/USDT:USDT", base_minutes=60)
            data["fund"] = {"t": [int(r["fundingRateTimestamp"]) for r in fund], "r": [float(r["fundingRate"]) for r in fund]}
            data["oi"] = {"t": [int(r["timestamp"]) + DAY for r in oi], "v": [float(r["openInterest"]) for r in oi]}
            write(out / f"{coin}_USDT_USDT__recent.json", data)
            print(coin, len(px), len(fund), len(oi))


if __name__ == "__main__":
    main()
