"""Make the prior ETH/BTC check input from the published historical Bybit archive."""

import argparse
import gzip
import hashlib
import json
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parent / "structural-v1" / "bybit"
HOUR = 3_600_000


def timestamp(value):
    return round(datetime.fromisoformat(value).timestamp() * 1000)


def write(file, row):
    file.write_text(json.dumps(row, separators=(",", ":")) + "\n")


def read_feed(details):
    data = (ARCHIVE / "snapshot" / details["file"]).read_bytes()
    if hashlib.sha256(data).hexdigest() != details["sha256"]:
        raise ValueError("Native archive checksum mismatch")
    return json.loads(gzip.decompress(data))


def make_input(recent, work, protocol):
    start = timestamp("2024-01-01T00:00:00Z")
    end = timestamp(protocol["exam_end"])
    source = json.loads((ARCHIVE / "snapshot.json").read_text())
    native = work / "native"
    native.mkdir(parents=True, exist_ok=True)
    pairs = {}
    for coin in ("ETH", "BTC"):
        symbol = coin + "USDT"
        pair = coin + "/USDT:USDT"
        stem = coin + "_USDT_USDT__"
        pairs[pair] = [{"strategy": "benchmark" if coin == "BTC" else "online_rules_v1"}]
        feeds = source["markets"][symbol]["feeds"]
        bars = [row for row in read_feed(feeds["trade"]) if start <= row[0] < end]
        if len(bars) != (end - start) // HOUR or any(row[0] != start + i * HOUR for i, row in enumerate(bars)):
            raise ValueError(f"Incomplete candle series for {symbol}")
        fund = [row for row in read_feed(feeds["funding"]) if start <= row[0] < end]
        grid = set(range(start, end, 8 * HOUR))
        if not grid <= {r[0] for r in fund}:
            raise ValueError(f"Incomplete 8h funding grid for {symbol}")
        candles = {"t": [row[0] for row in bars]}
        for index, field in enumerate("ohlcv", 1):
            candles[field] = [float(row[index]) for row in bars]
        write(native / (stem + "1h.json"), candles)
        write(native / (stem + "funding.json"), {"t": [r[0] for r in fund], "r": [float(r[1]) for r in fund]})
        meta = json.loads((recent / "native" / (stem + "meta.json")).read_text())
        meta.update(launch=start, end=end, coverage={"1h": {"usable": True, "first": start, "last": end - HOUR}})
        write(native / (stem + "meta.json"), meta)
    write(work / "inventory.json", {"pairs": pairs, "benchmark": "BTC/USDT:USDT", "end": end})


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("recent", type=Path)
    args.add_argument("work", type=Path)
    cli = args.parse_args()
    make_input(cli.recent, cli.work, json.loads((HERE / "confirmation.json").read_text()))
