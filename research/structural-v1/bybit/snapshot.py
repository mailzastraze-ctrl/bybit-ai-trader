"""Freeze the registered native Bybit panel. No candles or funding are imputed."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

BASE = "https://api.bytick.com/v5/market"
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
HOUR = 3_600_000


def ms(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=UTC).timestamp() * 1000)


def iso(stamp):
    return datetime.fromtimestamp(stamp / 1000, UTC).isoformat().replace("+00:00", "Z")


START = ms("2021-06-01")
END = ms("2026-12-01")
FEEDS = {
    "trade": ("kline", {"interval": 60, "limit": 1000}, "start", "end", 1000),
    "mark": ("mark-price-kline", {"interval": 60, "limit": 1000}, "start", "end", 1000),
    "funding": ("funding/history", {"limit": 200}, "startTime", "endTime", 24 * 60),
}


def request(endpoint, symbol, options):
    url = f"{BASE}/{endpoint}?" + urlencode({"category": "linear", "symbol": symbol, **options})
    for attempt in range(5):
        try:
            with urlopen(url, timeout=25) as response:
                body = json.load(response)
            result = body.get("result", {})
            if body["retCode"] or result.get("category", "linear") != "linear":
                raise ValueError(f"{body['retCode']}: {body['retMsg']}")
            if result.get("symbol", symbol) != symbol:
                raise ValueError(f"unexpected symbol: {result.get('symbol')}")
            return result["list"]
        except (OSError, ValueError) as error:
            if attempt == 4:
                raise RuntimeError(f"{url}: {error}") from error
            time.sleep(1 + attempt)


def normalize(kind, symbol, row):
    if kind == "funding":
        if row["symbol"] != symbol or not Decimal(row["fundingRate"]).is_finite():
            raise ValueError(f"invalid {symbol} settlement: {row}")
        return [int(row["fundingRateTimestamp"]), row["fundingRate"]]
    length = 5 if kind == "mark" else 7
    stamp = int(row[0])
    open_, high, low, close = map(Decimal, row[1:5])
    if (len(row) != length or stamp % HOUR or not all(v.is_finite() for v in (open_, high, low, close))
            or not 0 < low <= min(open_, close) <= max(open_, close) <= high):
        raise ValueError(f"invalid {symbol} {kind} candle: {row}")
    if kind == "trade" and not all(Decimal(v).is_finite() and Decimal(v) >= 0 for v in row[5:]):
        raise ValueError(f"invalid {symbol} trade volume/turnover: {row}")
    return [stamp, *row[1:]]


def download(symbol, kind):
    endpoint, options, lo_key, hi_key, hours = FEEDS[kind]
    rows, pages, duplicates = {}, 0, 0
    for lower in range(START, END, hours * HOUR):
        cursor = min(END, lower + hours * HOUR) - 1
        while cursor >= lower:
            page = request(endpoint, symbol, {**options, lo_key: lower, hi_key: cursor})
            pages += 1
            earlier = cursor + 1
            for raw in page:
                row = normalize(kind, symbol, raw)
                stamp = row[0]
                if not lower <= stamp <= cursor:
                    raise ValueError(f"{symbol} {kind} returned timestamp outside request: {iso(stamp)}")
                if stamp in rows:
                    if rows[stamp] != row:
                        raise ValueError(f"{symbol} {kind} conflicting records at {iso(stamp)}")
                    duplicates += 1
                rows[stamp] = row
                earlier = min(earlier, stamp)
            if len(page) < options["limit"]:
                break
            if earlier > cursor:
                raise ValueError(f"{symbol} {kind} pagination did not advance")
            cursor = earlier - 1
    ordered = [rows[stamp] for stamp in sorted(rows)]
    print(symbol, kind, len(ordered), "rows in", pages, "requests", flush=True)
    return ordered, pages, duplicates


def ranges(stamps, step):
    """Return missing timestamp runs with an exclusive end."""
    result = []
    for stamp in stamps:
        if result and result[-1][1] == stamp:
            result[-1][1] += step
        else:
            result.append([stamp, stamp + step])
    return [[iso(a), iso(b)] for a, b in result]


def coverage(rows, first, last, step):
    timestamps = {row[0] for row in rows if first <= row[0] < last}
    calendar = range(first, last, step)
    missing = [stamp for stamp in calendar if stamp not in timestamps]
    off_grid = sorted(timestamps.difference(calendar))
    return {"expected": len(calendar), "observed": len(timestamps), "missing": len(missing),
            "missing_ranges": ranges(missing, step), "off_grid": list(map(iso, off_grid))}


def archive(out, symbol, kind, rows):
    name = f"{symbol}-{kind}.json.gz"
    payload = json.dumps(rows, separators=(",", ":")).encode() + b"\n"
    compressed = gzip.compress(payload, mtime=0)
    (out / name).write_bytes(compressed)
    return {"file": name, "bytes": len(compressed), "sha256": hashlib.sha256(compressed).hexdigest(),
            "json_sha256": hashlib.sha256(payload).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    out.mkdir(parents=True)
    epochs = json.loads((Path(__file__).resolve().parents[2] / "auto/protocol.json").read_text())["epochs"]
    windows = {"T_V_input": (START, ms(epochs["disc_end"])),
               "between_discovery_and_H": (ms(epochs["disc_end"]), ms(epochs["h_start"])),
               "H": (ms(epochs["h_start"]), END)}
    assert END == ms(epochs["h_end"])
    snapshot = {"retrieved_at_utc": datetime.now(UTC).isoformat(), "category": "linear", "base": BASE,
                "from": iso(START), "until_exclusive": iso(END),
                "window_inputs": {name: [iso(a), iso(b)] for name, (a, b) in windows.items()},
                "funding_grid": "00:00, 08:00, 16:00 UTC coverage reference, all returned events retained",
                "markets": {}}
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs = {(s, k): pool.submit(download, s, k) for s in SYMBOLS for k in FEEDS}
        for symbol in SYMBOLS:
            matches = [r for r in request("instruments-info", symbol, {}) if r["symbol"] == symbol]
            if len(matches) != 1 or matches[0]["contractType"] != "LinearPerpetual":
                raise ValueError(f"No unique linear perpetual for {symbol}")
            instrument = matches[0]
            launched = int(instrument["launchTime"])
            market = {"instrument": instrument, "pre_listing_hours": max(0, (launched - START) // HOUR),
                      "feeds": {}}
            for kind, (endpoint, options, *_pagination) in FEEDS.items():
                rows, pages, duplicates = jobs[symbol, kind].result()
                step = 8 * HOUR if kind == "funding" else HOUR
                by_window = {}
                for name, (first, last) in windows.items():
                    first_slot = max(first, (launched + step - 1) // step * step)
                    by_window[name] = coverage(rows, first_slot, last, step)
                market["feeds"][kind] = {
                    **archive(out, symbol, kind, rows), "endpoint": f"{BASE}/{endpoint}", "parameters": options,
                    "rows": len(rows), "pages": pages, "duplicates_identical": duplicates,
                    "first": iso(rows[0][0]) if rows else None, "last": iso(rows[-1][0]) if rows else None,
                    "coverage_after_listing": by_window,
                }
            snapshot["markets"][symbol] = market
    (out / "snapshot.json").write_text(json.dumps(snapshot, indent=2) + "\n")


if __name__ == "__main__":
    main()
