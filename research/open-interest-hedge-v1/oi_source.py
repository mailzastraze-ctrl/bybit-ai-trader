"""Archive hourly Bybit open interest with immutable timestamps and coverage."""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "cross-market-v1"
sys.path.insert(0, str(PRIOR))

from market_data import BASE, END, GRID, HOUR, TARGETS, iso, json_bytes, read, request, sha, stamp  # noqa: E402

START = stamp("2022-11-27")
PAGE_HOURS = 200


def fetch_chunk(symbol, start, end):
    raw = request("open-interest", symbol, "linear", {
        "intervalTime": "1h", "startTime": start, "endTime": end - 1, "limit": PAGE_HOURS,
    })
    rows = {}
    for item in raw:
        t, value = int(item["timestamp"]), item["openInterest"]
        if not start <= t < end or t % HOUR or t in rows:
            raise ValueError(f"Bybit OI: invalid or duplicate timestamp {symbol} {t}")
        if not isinstance(value, str) or not np.isfinite(float(value)) or float(value) <= 0:
            raise ValueError(f"Bybit OI: invalid open interest {symbol} {t}")
        rows[t] = value
    return rows


def capture(folder):
    folder.mkdir()
    all_rows = {symbol: {} for symbol in TARGETS}
    step = PAGE_HOURS * HOUR
    with ThreadPoolExecutor(max_workers=6) as pool:
        pages = [(symbol, pool.submit(fetch_chunk, symbol, t, min(t + step, END)))
                 for t in range(START, END, step) for symbol in TARGETS]
        for symbol, page in pages:
            all_rows[symbol].update(page.result())

    source = {
        "endpoint": BASE + "/open-interest", "interval": "1h",
        "start_utc": iso(START), "end_exclusive_utc": iso(END),
        "retrieved_utc": datetime.now(UTC).isoformat(), "feeds": {},
    }
    expected = set(range(START, END, HOUR))
    for symbol, by_time in all_rows.items():
        rows = sorted(by_time.items())
        raw = json_bytes(rows)
        packed = gzip.compress(raw, compresslevel=9, mtime=0)
        filename = f"{symbol}-oi.json.gz"
        (folder / filename).write_bytes(packed)
        missing = sorted(expected - by_time.keys())
        source["feeds"][symbol] = {
            "file": filename, "rows": len(rows), "missing_utc": [iso(t) for t in missing],
            "sha256": sha(packed), "json_sha256": sha(raw),
        }
        print(f"{symbol}: {len(rows)} rows, {len(missing)} missing", flush=True)
    (folder / "source.json").write_bytes(json_bytes(source))


def align(rows):
    values = np.full(len(GRID), np.nan)
    last = START - HOUR
    for t, text in rows:
        value = float(text)
        if not last < t < END or t % HOUR or not np.isfinite(value) or value <= 0:
            raise ValueError(f"Invalid OI row at {t}")
        if t in GRID:
            values[(t - GRID.start) // HOUR] = value
        last = t
    return values


def load(folder):
    manifest = json.loads((folder / "source.json").read_bytes())
    return {symbol: align(read(folder, manifest["feeds"][symbol])) for symbol in TARGETS}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    capture(cli.parse_args().out)
