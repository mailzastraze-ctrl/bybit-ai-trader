"""Fetch public Bybit inputs for a pinned shadow snapshot."""
import concurrent.futures
import datetime
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HOUR = 3_600_000
DAY = 24 * HOUR
BTC = "BTC/USDT:USDT"
ROOT = Path(__file__).resolve().parents[1] / "shadow-book"


def request(endpoint, params):
    url = "https://api.bybitglobal.com/v5/market/" + endpoint + "?" + urllib.parse.urlencode(
        {"category": "linear", **params}
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=20) as response:
                result = json.load(response)
            if result["retCode"] != 0:
                raise ValueError(result["retMsg"])
            return result["result"]["list"]
        except (OSError, ValueError):
            if attempt == 2:
                raise
            time.sleep(attempt + 1)


def minutes_of(tf):
    return int(tf[:-1]) * {"h": 60, "d": 1440}[tf[-1]]


def series(symbol, minutes, start, end):
    step = minutes * 60_000
    first = start // step * step
    last = end // step * step - step
    rows = {}
    for begin in range(first, last + 1, step * 1000):
        finish = min(last, begin + 999 * step)
        page = request("kline", dict(symbol=symbol, interval="D" if minutes == 1440 else minutes, start=begin, end=finish, limit=1000))
        rows.update((int(row[0]), tuple(map(float, row[1:6]))) for row in page)
    stamps = sorted(t for t in rows if first <= t <= last)
    if not stamps or stamps[-1] != last or len(stamps) != (last - stamps[0]) // step + 1:
        raise ValueError("missing or gapped candles")
    data = {"t": stamps}
    data.update({key: [rows[t][i] for t in stamps] for i, key in enumerate("ohlcv")})
    return data


def funding(symbol, start, end):
    rows = {}
    cursor = end - 1
    while cursor >= start - DAY:
        page = request("funding/history", dict(symbol=symbol, endTime=cursor, limit=200))
        if not page:
            break
        batch = {int(row["fundingRateTimestamp"]): float(row["fundingRate"]) for row in page}
        rows.update(batch)
        cursor = min(batch) - 1
    stamps = sorted(t for t in rows if t >= start - DAY)
    return {"t": stamps, "r": [rows[t] for t in stamps]}


def acquire(folder, pair, recipes, end):
    symbol = pair.split("/")[0] + "USDT"
    def save(kind, value):
        prefix = pair.replace("/", "_").replace(":", "_")
        target = folder / f"{prefix}__{kind}.json"
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(value, separators=(",", ":")))
        temp.replace(target)

    if all(row["strategy"] == "benchmark" for row in recipes):
        save("1h", series(symbol, 60, end - 55 * DAY, end))
        return

    info = next(row for row in request("instruments-info", dict(symbol=symbol)) if row["symbol"] == symbol)
    launch = int(info["launchTime"])
    supported = {row["timeframe"] for row in recipes if row["strategy"] != "atlas_frozen"} | {"1h"}
    largest = max(minutes_of(tf) for tf in supported)
    start = max(launch, end - 45 * DAY - 520 * largest * 60_000)
    coverage = {}
    for tf in sorted(supported):
        try:
            save(tf, series(symbol, minutes_of(tf), start, end))
            coverage[tf] = {"usable": True}
        except (OSError, ValueError) as exc:
            coverage[tf] = {"usable": False, "error": str(exc)}
    save("funding", funding(symbol, start, end))
    tiers = sorted([float(row["riskLimitValue"]), float(row["maintenanceMargin"]) * 100, float(row["maxLeverage"])]
                   for row in request("risk-limit", dict(symbol=symbol)) if row["symbol"] == symbol)
    if not tiers:
        raise ValueError("missing Bybit risk tiers")
    save("meta", dict(launch=start, end=end, tiers=tiers, coverage=coverage, qty=info["lotSizeFilter"]))


def main():
    work = Path(sys.argv[1])
    selected = set(sys.argv[2:])
    archive = ROOT / "archive.json"
    state = json.loads((archive if archive.exists() else ROOT / "state.json").read_text())
    book = json.loads((ROOT / "book.json").read_text())
    end = int(datetime.datetime.fromisoformat(state["end"]).timestamp() * 1000)
    folder = work / "native"
    folder.mkdir(parents=True, exist_ok=True)
    pairs = {}
    for row in book["entries"]:
        pairs.setdefault(row["pair"], []).append(row)
    pairs.setdefault(BTC, []).append({"strategy": "benchmark", "timeframe": "1h"})
    delistings = json.loads((ROOT / "delistings.json").read_text())
    (work / "inventory.json").write_text(json.dumps(dict(
        pairs=pairs, end=end, delistings=delistings, source="bybit-public-bounded-warmup")))
    workers = int(os.environ.get("SHADOW_REPLAY_DOWNLOAD_WORKERS", "12"))
    if not 1 <= workers <= 48:
        raise ValueError("SHADOW_REPLAY_DOWNLOAD_WORKERS must be in 1..48")
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        jobs = {executor.submit(acquire, folder, pair, rows, end): pair for pair, rows in pairs.items()
                if pair not in delistings and (not selected or pair.split("/")[0] in selected or pair == BTC)}
        for job in concurrent.futures.as_completed(jobs):
            pair = jobs[job]
            try:
                job.result()
                print("DATA OK", pair, flush=True)
            except (OSError, ValueError, StopIteration) as exc:
                print("DATA FAIL", pair, str(exc), flush=True)


if __name__ == "__main__":
    main()
