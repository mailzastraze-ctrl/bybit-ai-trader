"""Materialize the Bybit panel for a reproducible Autolab experiment."""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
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


def request(endpoint, params, relay=None):
    if relay:
        return relay.get(f"/v5/market/{endpoint}", params).get("list", [])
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


def fetch(coin, kind, out, end, relay):
    cache = out / f"{coin}_{kind}.cache"
    endpoint, options, key = FEEDS[kind]
    rows = {}
    if cache.exists():
        rows = {int(r[key]): r for r in json.loads(cache.read_text())}
    lower = max(rows, default=START - 1) + 1
    limit = end - 1
    while limit >= lower:
        time_bounds = {"start": lower, "end": limit} if kind == "px" else {"startTime": lower, "endTime": limit}
        page = request(endpoint, {"category": "linear", "symbol": coin + "USDT", **options, **time_bounds}, relay)
        if not page:
            break
        earliest = limit + 1
        for row in page:
            stamp = int(row[key])
            earliest = min(earliest, stamp)
            if lower <= stamp <= limit:
                rows[stamp] = row
        if earliest > limit:
            raise RuntimeError(f"Pagination did not advance for {coin} {kind}")
        limit = earliest - 1
    ordered = [rows[t] for t in sorted(rows)]
    write(cache, ordered)
    return [r for r in ordered if int(r[key]) < end]


def write(path, content):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(content, separators=(",", ":")))
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--markets", nargs="+", default=MARKETS, help="Bybit USDT base symbols")
    parser.add_argument("--until", type=datetime.fromisoformat, help="Exclusive UTC cutoff, YYYY-MM-DD")
    parser.add_argument("--relay", help="Existing GitHub OIDC market-data relay")
    options = parser.parse_args()
    markets = sorted(set(options.markets))
    if any(not re.fullmatch(r"[A-Z0-9]+", market) for market in markets):
        parser.error("markets must be uppercase Bybit base symbols")
    end = END if options.until is None else int(options.until.replace(tzinfo=UTC).timestamp() * 1000)
    relay = None
    if options.relay:
        from aitrader.research.universe import Relay
        relay = Relay(options.relay, os.environ["GITHUB_RUN_ID"])
    out = options.out
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=12) as executor:
        jobs = {(coin, k): executor.submit(fetch, coin, k, out, end, relay) for coin in markets for k in FEEDS}
        for coin in markets:
            px, fund = [jobs[coin, k].result() for k in ("px", "fund")]
            if not px:
                raise RuntimeError(f"Missing 1h history for {coin}")
            if not fund:
                raise RuntimeError(f"Missing funding history for {coin}")
            try:
                oi = jobs[coin, "oi"].result()
            except (OSError, ValueError, RuntimeError) as error:
                print(f"{coin}: open interest unavailable ({type(error).__name__})", flush=True)
                oi = []
            data = {k: [(int if i == 0 else float)(r[i]) for r in px] for i, k in enumerate(("t", "o", "h", "l", "c", "v"))}
            data.update(pair=f"{coin}/USDT:USDT", base_minutes=60)
            data["fund"] = {"t": [int(r["fundingRateTimestamp"]) for r in fund], "r": [float(r["fundingRate"]) for r in fund]}
            data["oi"] = {"t": [int(r["timestamp"]) + DAY for r in oi], "v": [float(r["openInterest"]) for r in oi]}
            write(out / f"{coin}_USDT_USDT__recent.json", data)
            print(coin, len(px), len(fund), len(oi))


if __name__ == "__main__":
    main()
