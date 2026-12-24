"""Capture extra native Bybit fields and verify the frozen research panel."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import runpy
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

import numpy as np

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parent
ARCHIVE = RESEARCH / "structural-v1" / "bybit"
ORIGINAL_SPOT = RESEARCH / "funding-economics" / "snapshot"
EARLY_SPOT = RESEARCH / "funding-entry-v1" / "snapshot"
NORMALIZE = runpy.run_path(str(ARCHIVE / "snapshot.py"))["normalize"]
BASE = "https://api.bytick.com/v5/market"
HOUR = 3_600_000
DAY = 24 * HOUR
ANCHORS = ("BTCUSDT", "ETHUSDT")
TARGETS = ("SOLUSDT", "XRPUSDT", "LINKUSDT")
OLD = (*ANCHORS, "SOLUSDT")
SYMBOLS = (*ANCHORS, *TARGETS)
KINDS = ("trade", "mark", "spot", "funding")
ROLES = {
    "trade": ("kline", "linear", "start", "end", 1000, 1000),
    "mark": ("mark-price-kline", "linear", "start", "end", 1000, 1000),
    "spot": ("kline", "spot", "start", "end", 1000, 1000),
    "funding": ("funding/history", "linear", "startTime", "endTime", 200, 1500),
}


def stamp(value):
    return int(datetime.fromisoformat(value).replace(tzinfo=UTC).timestamp() * 1000)


def iso(stamp_ms):
    return datetime.fromtimestamp(stamp_ms / 1000, UTC).isoformat().replace("+00:00", "Z")


FIRST = stamp("2022-11-30")
SPOT_START = stamp("2023-01-01")
RECENT = stamp("2026-12-01")
END = stamp("2026-12-24")
GRID = range(FIRST, END + HOUR, HOUR)
WINDOWS = {
    "T": ("2023-01-01", "2025-05-25"),
    "V": ("2025-06-01", "2026-12-01"),
    "recent": ("2026-12-01", "2026-12-24"),
}
BLOCKS = [stamp(date) for date in ("2023-01-01", "2023-10-01", "2024-08-01", "2025-05-25")]
V_CUTS = {"last_year": stamp("2025-12-01"), "last_three_months": stamp("2026-09-01")}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode() + b"\n"


def projected(kind, row):
    if kind == "trade":
        return [row[0], row[1], row[4], row[6]]
    if kind == "spot":
        return [row[0], row[4]]
    return row


def request(endpoint, symbol, category, options):
    url = BASE + "/" + endpoint + "?" + urlencode({"symbol": symbol, "category": category, **options})
    for attempt in range(4):
        try:
            with urlopen(url, timeout=18) as response:
                result = json.load(response)
            data = result["result"]
            if (result["retCode"] or data.get("category", category) != category
                    or data.get("symbol", symbol) != symbol):
                raise ValueError(f"Bybit response {result['retCode']} for {symbol} {endpoint}")
            return data["list"]
        except (OSError, KeyError, ValueError):
            if attempt == 3:
                raise
            time.sleep(attempt + 1)


def download(symbol, kind, parts):
    endpoint, category, a, b, limit, chunk = ROLES[kind]
    stored = {}
    for left, right in parts:
        for start in range(left, right, chunk * HOUR):
            cursor = min(right, start + chunk * HOUR) - 1
            while cursor >= start:
                params = {a: start, b: cursor, "limit": limit}
                if kind != "funding":
                    params["interval"] = 60
                page = request(endpoint, symbol, category, params)
                first_seen = cursor + 1
                for raw in page:
                    row = NORMALIZE("trade" if kind == "spot" else kind, symbol, raw)
                    key = row[0]
                    if not start <= key <= cursor or key in stored:
                        raise ValueError(f"Unexpected timestamp or duplicate in {symbol} {kind}: {key}")
                    stored[key] = projected(kind, row)
                    first_seen = min(first_seen, key)
                if len(page) < limit:
                    break
                cursor = first_seen - 1
    return [stored[key] for key in sorted(stored)]


def parts(symbol, kind):
    right = END if kind == "funding" else END + HOUR
    if symbol not in OLD:
        return [(FIRST, right)]
    return ([(FIRST, SPOT_START)] if kind == "spot" else []) + [(RECENT, right)]


def collect(folder):
    folder.mkdir()
    index = {"endpoint": BASE, "retrieved_utc": datetime.now(UTC).isoformat(), "feeds": {}}
    with ThreadPoolExecutor(max_workers=7) as pool:
        jobs = {(s, k): pool.submit(download, s, k, parts(s, k)) for s in SYMBOLS for k in KINDS}
        for (symbol, kind), job in jobs.items():
            rows = job.result()
            raw = json_bytes(rows)
            packed = gzip.compress(raw, compresslevel=9, mtime=0)
            filename = f"{symbol}-{kind}.json.gz"
            (folder / filename).write_bytes(packed)
            index["feeds"].setdefault(symbol, {})[kind] = {
                "file": filename, "rows": len(rows), "intervals_ms": parts(symbol, kind),
                "sha256": sha(packed), "json_sha256": sha(raw),
            }
            print(symbol, kind, len(rows), flush=True)
    index["retrieved_utc"] = datetime.now(UTC).isoformat()
    (folder / "source.json").write_bytes(json_bytes(index))


def read(folder, spec):
    compressed = (folder / spec["file"]).read_bytes()
    raw = gzip.decompress(compressed)
    if sha(compressed) != spec["sha256"] or sha(raw) != spec["json_sha256"]:
        raise ValueError(f"Bybit snapshot checksum mismatch: {spec['file']}")
    rows = json.loads(raw)
    if len(rows) != spec.get("rows", spec.get("observed")):
        raise ValueError(f"Bybit snapshot row count mismatch: {spec['file']}")
    return rows


@dataclass(frozen=True)
class Market:
    trade_open: np.ndarray
    trade_close: np.ndarray
    turnover: np.ndarray
    mark_open: np.ndarray
    mark_high: np.ndarray
    mark_low: np.ndarray
    mark_close: np.ndarray
    spot_close: np.ndarray
    settlement_ms: np.ndarray
    settlement_rates: np.ndarray
    missing: dict[str, list[int]]


class Panel:
    def __init__(self, folder):
        self.folder = folder
        self.new = self.manifest(folder / "source.json")
        self.original = self.manifest(ARCHIVE / "snapshot.json")
        self.spot = self.manifest(ORIGINAL_SPOT / "source.json")
        self.early = self.manifest(EARLY_SPOT / "source.json")
        self.src_hashes = {
            "new": sha((folder / "source.json").read_bytes()),
            "original": sha((ARCHIVE / "snapshot.json").read_bytes()),
            "monthly_spot": sha((ORIGINAL_SPOT / "source.json").read_bytes()),
            "early_spot": sha((EARLY_SPOT / "source.json").read_bytes()),
        }

    @staticmethod
    def manifest(path):
        return json.loads(path.read_bytes())

    def historical(self, symbol, kind):
        if kind != "spot":
            return read(ARCHIVE / "snapshot", self.original["markets"][symbol]["feeds"][kind])
        return (read(EARLY_SPOT, self.early["markets"][symbol])
                + read(ORIGINAL_SPOT, self.spot["markets"][symbol]["spot"]))

    def feeds(self, symbol, kind):
        new = read(self.folder, self.new["feeds"][symbol][kind])
        if symbol in OLD:
            new += [projected(kind, row) for row in self.historical(symbol, kind)
                    if FIRST <= int(row[0]) < RECENT]
        return sorted(new, key=lambda row: int(row[0]))

    def market(self, symbol):
        missing = {}
        arrays = []
        for kind, columns in (("trade", 3), ("mark", 4), ("spot", 1)):
            data = self.feeds(symbol, kind)
            t = [int(row[0]) for row in data]
            if len(t) != len(set(t)) or any(x not in GRID for x in t):
                raise ValueError(f"Invalid or duplicate {symbol} {kind}")
            values = np.asarray([row[1:] for row in data], dtype=float).reshape((-1, columns))
            prices = values[:, :2] if kind == "trade" else values
            if not np.isfinite(values).all() or np.any(prices <= 0) or np.any(values < 0):
                raise ValueError(f"Invalid numeric fields in {symbol} {kind}")
            grid = np.full((len(GRID), columns), np.nan)
            indices = [(x - FIRST) // HOUR for x in t]
            grid[indices] = values
            missing[kind] = [GRID[i] for i in np.flatnonzero(np.isnan(grid[:, 0]))]
            arrays.extend(grid.T)
        rate_rows = self.feeds(symbol, "funding")
        times = np.asarray([x[0] for x in rate_rows], dtype=np.int64)
        rates = np.asarray([x[1] for x in rate_rows], dtype=float)
        if np.any(np.diff(times) <= 0) or np.any((times < FIRST) | (times >= END)) or not np.isfinite(rates).all():
            raise ValueError(f"Invalid {symbol} funding")
        missing["funding"] = sorted(set(range(FIRST, END, 8 * HOUR)) - set(times))
        return Market(*arrays, times, rates, missing)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    collect(cli.parse_args().out)
