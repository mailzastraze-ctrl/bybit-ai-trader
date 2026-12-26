"""Download native 4h Bybit prices and all published perpetual funding events."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from spec import END, FOUR_HOURS, LINEAR, SPOT, WARMUP

API = "https://api.bytick.com/v5/market/"
HOST = "https://api.bybit.com/v5/market/"


@lru_cache(maxsize=1)
def relay():
    if not os.environ.get("LAB_SERVER") or not os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL"):
        return None
    from aitrader.research.labclient import LabClient

    return LabClient(os.environ["LAB_SERVER"]).relay()


def get(method, **params):
    query = method + "?" + urlencode(params)
    proxy = relay()
    sources = [(API, {}), (HOST, {})]
    if proxy:
        root, token = proxy
        sources.insert(0, (root.rstrip('/') + '/' + API, {"x-lab-token": token}))
    last = None
    for attempt in range(4):
        for base, headers in sources:
            try:
                with urlopen(Request(base + query, headers=headers), timeout=14) as response:
                    payload = json.load(response)
                if payload["retCode"] == 0:
                    return payload
                if payload["retCode"] == 10001:
                    return payload
                last = RuntimeError(f"{payload['retCode']}: {payload.get('retMsg')}")
            except (OSError, ValueError, KeyError, HTTPError) as error:
                last = error
        time.sleep(0.3 * 2**attempt)
    raise RuntimeError(str(last))


def paginate(method, rows, keys, clock, end, start):
    cursor = end - 1
    found = {}
    while cursor >= start:
        page = get(method, **keys, **{clock: cursor})
        if page["retCode"] != 0:
            raise ValueError(page.get("retMsg", "Market unavailable"))
        page_rows = page["result"]["list"]
        if not page_rows:
            break
        normalized = [rows(row) for row in page_rows]
        earliest = min(row[0] for row in normalized)
        if earliest > cursor:
            raise ValueError("Bybit pagination cursor did not move")
        for row in normalized:
            if start <= row[0] < end:
                if row[0] in found and found[row[0]] != row:
                    raise ValueError(f"Source changed at timestamp {row[0]}")
                found[row[0]] = row
        cursor = earliest - 1
    return [found[t] for t in sorted(found)]


def price_row(row):
    return [int(row[0]), *(float(v) for v in row[1:6])]


def funding_row(row):
    return [int(row["fundingRateTimestamp"]), float(row["fundingRate"])]


def acquire(task):
    category, symbol, start, end, folder = task
    name = f"{category}-{symbol}.json.gz"
    out = folder / name
    if out.exists():
        with gzip.open(out, "rt") as f:
            old = json.load(f)
        if (old["requested_start"], old["requested_end"]) == (start, end) and not old.get("error"):
            return coverage(old, out)
    data = {
        "category": category,
        "symbol": symbol,
        "requested_start": start,
        "requested_end": end,
        "retrieved_at_utc": datetime.now(UTC).isoformat(),
        "prices": [],
        "funding": [],
    }
    try:
        answer = get("instruments-info", category=category, symbol=symbol)
        records = answer.get("result", {}).get("list", [])
        if not records:
            raise ValueError(answer.get("retMsg") or "Unknown instrument")
        info = records[0]
        data["instrument"] = {
            k: info[k]
            for k in (
                "symbol",
                "status",
                "launchTime",
                "fundingInterval",
                "lotSizeFilter",
                "priceFilter",
                "leverageFilter",
            )
            if k in info
        }
        listed = int(info.get("launchTime") or start)
        candle_start = max(start, listed // FOUR_HOURS * FOUR_HOURS)
        data["prices"] = paginate(
            "kline",
            price_row,
            {"category": category, "symbol": symbol, "interval": "240", "limit": 1000},
            "end",
            end,
            candle_start,
        )
        if not data["prices"]:
            raise ValueError("No native candles in the requested period")
        if category == "linear":
            data["funding"] = paginate(
                "funding/history",
                funding_row,
                {"category": category, "symbol": symbol, "limit": 200},
                "endTime",
                end,
                max(start, listed),
            )
            if not data["funding"]:
                raise ValueError("No published funding rows in the requested period")
    except (RuntimeError, OSError, ValueError, KeyError) as error:
        data["error"] = str(error)
    tmp = out.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
    tmp.replace(out)
    return coverage(data, out)


def coverage(data, file):
    prices = data["prices"]
    funding = data["funding"]
    return {
        "file": file.name,
        "category": data["category"],
        "symbol": data["symbol"],
        "sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
        "launch": data.get("instrument", {}).get("launchTime"),
        "bars": len(prices),
        "from": prices[0][0] if prices else None,
        "through": prices[-1][0] + FOUR_HOURS if prices else None,
        "missing_internal_bars": sum((b[0] - a[0]) // FOUR_HOURS - 1 for a, b in pairwise(prices)),
        "funding": len(funding),
        "funding_from": funding[0][0] if funding else None,
        "funding_through": funding[-1][0] if funding else None,
        "error": data.get("error"),
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    folder = args.output
    folder.mkdir(parents=True, exist_ok=True)
    jobs = [
        (category, symbol, WARMUP, END, folder)
        for block in zip(
            LINEAR, (*SPOT, *(None for _ in range(len(LINEAR) - len(SPOT)))), strict=True
        )
        for category, symbol in zip(("linear", "spot"), block, strict=True)
        if symbol
    ]
    using_relay = relay() is not None
    with ThreadPoolExecutor(max_workers=6 if using_relay else 12) as pool:
        records = []
        for row in pool.map(acquire, jobs):
            records.append(row)
            print(
                row["category"],
                row["symbol"],
                row["bars"],
                row["funding"],
                row["error"],
                flush=True,
            )
    source = {"api": API, "warmup": WARMUP, "end": END, "instruments": records}
    if any(row["error"] or row["missing_internal_bars"] for row in records):
        raise SystemExit("Incomplete native history, refusing to certify the snapshot")
    (folder / "coverage.json").write_text(json.dumps(source, indent=2) + "\n")


if __name__ == "__main__":
    main()
