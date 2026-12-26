"""Capture the public Bybit inputs for the fixed stage 5 shadow windows."""

import argparse
import gzip
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
BASE = "https://api.bytick.com/v5/market/"
HOUR = 3_600_000
DAY = 24 * HOUR


def stamp(iso):
    return int(datetime.fromisoformat(iso).timestamp() * 1000)


def request(endpoint, params):
    url = BASE + endpoint + "?" + urlencode(params)
    for attempt in range(3):
        try:
            with urlopen(url, timeout=20) as response:
                result = json.load(response)
            if (result["retCode"] or result["result"]["category"] != "linear"
                    or result["result"].get("symbol", params["symbol"]) != params["symbol"]):
                raise ValueError(f"Bybit did not return the requested market: {params['symbol']}")
            return result["result"]["list"]
        except (OSError, ValueError, KeyError):
            if attempt == 2:
                raise
            time.sleep(attempt + 1)


def market(row, end):
    symbol = row["pair"].split("/")[0] + "USDT"
    start = stamp(row["frozen"])
    minutes = 15 if row["timeframe"] == "15m" else 60
    step = minutes * 60_000
    candles = request("kline", {
        "category": "linear", "symbol": symbol, "interval": minutes,
        "start": start, "end": end - 1, "limit": 1000,
    })
    candles.sort(key=lambda data: int(data[0]))
    expected = set(range(start, end, step))
    observed = [int(data[0]) for data in candles]
    if len(set(observed)) != len(observed) or not set(observed) <= expected:
        raise ValueError(f"Invalid timestamps for {symbol}")
    right = end - 1
    funding = []
    while right >= start - DAY:
        page = request("funding/history", {
            "category": "linear", "symbol": symbol,
            "startTime": start - DAY, "endTime": right, "limit": 200,
        })
        if not page:
            break
        times = [int(x["fundingRateTimestamp"]) for x in page]
        if any(x["symbol"] != symbol for x in page) or not all(start - DAY <= t <= right for t in times):
            raise ValueError(f"Invalid funding response for {symbol}")
        funding.extend([[x["fundingRateTimestamp"], x["fundingRate"]] for x in page])
        right = min(times) - 1
        if len(page) < 200:
            break
    funding.sort(key=lambda data: int(data[0]))
    return {"interval_minutes": minutes, "candles": candles, "funding": funding,
            "missing_ms": sorted(expected - set(observed))}


def collect(state, out):
    saved = json.loads(state.read_bytes())
    end = stamp(saved["end"])
    rows = [row for row in saved["strategies"] if row["group"] == "C"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {row["pair"]: pool.submit(market, row, end) for row in rows}
        markets = {pair: job.result() for pair, job in jobs.items()}
    snap = {"endpoint": BASE, "collected_at": datetime.now(UTC).isoformat(),
            "end_ms": end, "markets": markets}
    with out.open("xb") as file:
        file.write(gzip.compress(json.dumps(snap, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    shadow_dir = ROOT / "research" / "shadow-book"
    archive = shadow_dir / "archive.json"
    parser.add_argument("--shadow", type=Path, default=archive if archive.exists() else shadow_dir / "state.json")
    args = parser.parse_args()
    collect(args.shadow, args.output)
