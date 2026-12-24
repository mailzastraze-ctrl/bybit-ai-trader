"""Collect complete, regular-session Bybit V5 inputs for the frozen NVDA study."""

import argparse
import gzip
import hashlib
import json
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from time import sleep
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
BASE = "https://api.bytick.com/v5/market"
MINUTE = 60_000
SOURCES = {
    "trade": ("kline", "NVDAUSDT", 1),
    "mark": ("mark-price-kline", "NVDAUSDT", 1),
    "sector": ("index-price-kline", "SOXXUSDT", 5),
}


def registered(path=HERE / "protocol.json"):
    return json.loads(path.read_bytes())


def calendar(protocol):
    settings = protocol["calendar"]
    zone = ZoneInfo(settings["timezone"])
    day = date.fromisoformat(settings["data_start"])
    end = date.fromisoformat(settings["data_end_exclusive"])
    sessions = []
    while day < end:
        stamp = day.isoformat()
        if day.weekday() < 5 and stamp not in settings["closed"]:
            hours = (settings["open"], settings["early_close"].get(stamp, settings["ordinary_close"]))
            open_ms, close_ms = [
                int(datetime.combine(day, time.fromisoformat(hour), zone).timestamp() * 1000)
                for hour in hours
            ]
            sessions.append((stamp, open_ms, close_ms))
        day += timedelta(days=1)
    return sessions


def query(endpoint, **params):
    url = f"{BASE}/{endpoint}?{urlencode({'category': 'linear', **params})}"
    request = Request(url, headers={"User-Agent": "bybit-ai-trader/nvda-grid-research"})
    for attempt in range(5):
        try:
            with urlopen(request, timeout=20) as response:
                data = json.load(response)
            if data["retCode"] == 0:
                return data["result"]["list"]
            raise RuntimeError(f"{endpoint}: {data['retCode']} {data['retMsg']}")
        except (URLError, TimeoutError, ValueError, RuntimeError):
            if attempt == 4:
                raise
            sleep(0.5 * 2 ** attempt)


def download(item):
    name, (day, start, end) = item
    endpoint, symbol, interval = SOURCES[name]
    raw = query(endpoint, symbol=symbol, interval=interval, start=start, end=end - 1, limit=1000)
    rows = []
    for row in raw:
        stamp = int(row[0])
        if not start <= stamp < end or (stamp - start) % (interval * MINUTE):
            raise ValueError(f"{day} {name}: candle is outside its expected grid")
        prices = tuple(map(float, row[1:5]))
        if not all(math.isfinite(p) and p > 0 for p in prices):
            raise ValueError(f"{day} {name}: invalid OHLC")
        opening, high, low, close = prices
        if not low <= min(opening, close) <= max(opening, close) <= high:
            raise ValueError(f"{day} {name}: inconsistent OHLC")
        measure = list(row[5:7]) if name == "trade" else []
        if name == "trade" and (len(measure) != 2 or any(not math.isfinite(float(x)) or float(x) < 0 for x in measure)):
            raise ValueError(f"{day} {name}: invalid volume or turnover")
        rows.append([stamp, *row[1:5], *measure])
    rows.sort()
    if len({row[0] for row in rows}) != len(rows):
        raise ValueError(f"{day} {name}: duplicate candle")
    return day, name, rows


def funding(start, end):
    output = {}
    while start < end:
        stop = min(end, start + 25 * 24 * 60 * MINUTE)
        rows = query("funding/history", symbol="NVDAUSDT", startTime=start, endTime=stop - 1, limit=200)
        if len(rows) == 200:
            raise ValueError("funding window saturated at the endpoint limit")
        for row in rows:
            stamp, rate = int(row["fundingRateTimestamp"]), row["fundingRate"]
            if (row["symbol"] != "NVDAUSDT" or not start <= stamp < stop or stamp in output
                    or stamp % MINUTE or not math.isfinite(float(rate))):
                raise ValueError("invalid or duplicate NVDA funding event")
            output[stamp] = rate
        start = stop
    return sorted(output.items())


def margin_rate():
    rows = query("risk-limit", symbol="NVDAUSDT")
    tier = min(rows, key=lambda row: float(row["riskLimitValue"]))
    rate = float(tier["maintenanceMargin"])
    if not 0 < rate < 1:
        raise ValueError("invalid maintenance margin")
    return tier


def capture(out):
    protocol = registered()
    sessions = calendar(protocol)
    observations = {
        day: {"open_ms": start, "close_ms": end}
        for day, start, end in sessions
    }
    with ThreadPoolExecutor(max_workers=10) as pool:
        work = pool.map(download, ((name, session) for session in sessions for name in SOURCES))
        events = pool.submit(funding, sessions[0][1], sessions[-1][2])
        margin = pool.submit(margin_rate)
        for day, name, rows in work:
            observations[day][name] = rows
    payload = {"sessions": observations, "funding": events.result(), "first_margin_tier": margin.result()}
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(gzip.compress(raw, mtime=0))
    report = {
        "source": BASE,
        "sources": {name: list(source) for name, source in SOURCES.items()},
        "retrieved_utc": datetime.now(UTC).isoformat(),
        "sessions": len(sessions),
        "rows": {name: sum(len(s[name]) for s in observations.values()) for name in SOURCES},
        "funding_rows": len(payload["funding"]),
        "first_margin_tier": payload["first_margin_tier"],
        "uncompressed_sha256": hashlib.sha256(raw).hexdigest(),
    }
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    capture(parser.parse_args().output)

