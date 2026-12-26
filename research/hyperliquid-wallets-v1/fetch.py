"""Collect a fixed cohort using only the public Hyperliquid endpoints."""

from __future__ import annotations

import argparse
import gzip
import json
import time
from collections import Counter, deque
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
SPEC = json.loads((HERE / "protocol.json").read_text())
API = "https://api.hyperliquid.xyz/info"
RANKING = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"
PAGE = 2000
MS = 1000


def timestamp(value):
    return round(datetime.fromisoformat(value).timestamp() * MS)


def request(url, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = Request(url, data=data, headers={"Content-Type": "application/json"})
    for retry in range(3):
        try:
            with urlopen(req, timeout=25) as response:
                return json.load(response), dict(response.headers)
        except (OSError, URLError, TimeoutError):
            if retry == 2:
                raise
            time.sleep(2 ** retry)
    raise RuntimeError("Public API retries exhausted")


class ReadBudget:
    def __init__(self):
        self.recent = deque()

    def reserve(self, units=102):
        while self.recent:
            now = time.monotonic()
            while self.recent and self.recent[0][0] + 60 <= now:
                self.recent.popleft()
            if sum(weight for _, weight in self.recent) + units <= 1100:
                break
            time.sleep(max(.1, self.recent[0][0] + 60 - now))
        self.recent.append((time.monotonic(), units))


def current_leader():
    ranking, headers = request(RANKING)
    active = []
    for row in ranking["leaderboardRows"]:
        windows = dict(row["windowPerformances"])
        month = windows["month"]
        pnl = Decimal(month["pnl"])
        if (pnl > 0 and Decimal(windows["allTime"]["pnl"]) > 0
                and Decimal(month["vlm"]) >= 100000 and Decimal(row["accountValue"]) > 0):
            active.append((pnl, row["ethAddress"].lower()))
    pnl, address = min(active, key=lambda r: (-r[0], r[1]))
    return {"id": "l1", "address": address, "pnl_month_usdc": str(pnl),
            "as_of": next((v for k, v in headers.items() if k.lower() == "last-modified"), None),
            "leaderboard_rows": len(ranking["leaderboardRows"])}


def fills(wallet, start, end, budget, max_pages=9):
    cursor = start
    answers = {}
    for count in range(1, max_pages + 1):
        budget.reserve()
        rows, _ = request(API, {"type": "userFillsByTime", "user": wallet, "startTime": cursor,
                                "endTime": end - 1, "aggregateByTime": False})
        if not isinstance(rows, list) or len(rows) > PAGE or any(not cursor <= r["time"] < end for r in rows):
            raise ValueError("Invalid page from Hyperliquid")
        for row in rows:
            key = (row["coin"], row["tid"], row["time"], row["oid"], row["startPosition"])
            if key in answers and answers[key] != row:
                raise ValueError("Fill changed across pages")
            answers[key] = row
        if len(rows) < PAGE:
            return sorted(answers.values(), key=lambda r: r["time"]), count
        next_cursor = max(r["time"] for r in rows)
        if next_cursor <= cursor:
            raise ValueError("Pagination stuck on one event time")
        cursor = next_cursor
    raise ValueError("Page budget reached before the requested end")


def signal_history(fills_rows, markets):
    states = {}
    transitions = []
    gaps = Counter()
    sells = {"A": -1, "B": 1}
    for stamp, rows in groupby(fills_rows, key=lambda r: r["time"]):
        batch = {}
        for row in rows:
            if row["coin"] in markets:
                batch.setdefault(row["coin"], []).append(row)
        for coin, fills_at_time in batch.items():
            initial = Decimal(fills_at_time[0]["startPosition"])
            position = states.get(coin, initial)
            for row in fills_at_time:
                before = Decimal(row["startPosition"])
                if position != before:
                    gaps[coin] += 1
                position = before + sells[row["side"]] * Decimal(row["sz"])
            before_sign = (initial > 0) - (initial < 0)
            sign = (position > 0) - (position < 0)
            if coin not in states or sign != before_sign:
                transitions.append([stamp, coin, sign, sign != before_sign])
            states[coin] = position
    return transitions, gaps


def collect(output, diagnostic, bounded):
    start, end = timestamp(SPEC["start"]), timestamp(SPEC["end"])
    budget = ReadBudget()
    wallets = SPEC["historical_wallets"][:]
    errors = []
    try:
        leader = diagnostic or current_leader()
    except (OSError, ValueError, KeyError) as error:
        errors.append({"id": "l1", "error": str(error)})
    else:
        if leader["address"] not in {w["address"] for w in wallets}:
            wallets.append(leader)
    cohorts = {}
    cache = output.parent / "hyperliquid-raw"
    cache.mkdir(parents=True, exist_ok=True)
    for wallet in wallets:
        name = wallet["id"]
        try:
            path = cache / (name + ".json.gz")
            if path.exists():
                with gzip.open(path, "rt") as source:
                    saved = json.load(source)
                if (saved["address"], saved["start"], saved["end"]) != (wallet["address"], start, end):
                    raise ValueError("Cached input does not match the registered window")
                rows, pages, query_start = saved["rows"], saved["pages"], saved["query_start"]
            else:
                query_start = end - 7 * 86400 * MS if name in bounded else start
                try:
                    rows, pages = fills(wallet["address"], query_start, end, budget, 6)
                except ValueError as error:
                    if "budget reached" not in str(error) or query_start != start:
                        raise
                    # A finite recent slice remains useful as a coverage diagnostic.
                    query_start = end - 7 * 86400 * MS
                    rows, pages = fills(wallet["address"], query_start, end, budget, 4)
                with gzip.open(path, "wt") as target:
                    json.dump({"address": wallet["address"], "start": start, "end": end,
                               "rows": rows, "pages": pages, "query_start": query_start}, target)
            transitions, gaps = signal_history(rows, SPEC["markets"])
            digest = sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            cohorts[name] = {
                **wallet, "pages": pages, "fills": len(rows), "query_start": query_start,
                "tracked_fills": sum(row["coin"] in SPEC["markets"] for row in rows),
                "first_fill": rows[0]["time"] if rows else None,
                "last_fill": rows[-1]["time"] if rows else None,
                "transitions": transitions, "gaps": dict(gaps), "fills_digest": digest,
            }
            print(name, "fills", len(rows), "signal states", len(transitions), "position gaps", dict(gaps), flush=True)
        except (OSError, ValueError, KeyError) as error:
            errors.append({"id": name, "error": str(error)})
            print(name, "unavailable", error, flush=True)
        output.write_text(json.dumps({"start": start, "end": end, "cohorts": cohorts, "errors": errors},
                                    indent=2) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--ranking-snapshot", type=Path, help="Reuse the same leaderboard selection")
    args = cli.parse_args()
    frozen = None
    bounded = set()
    if args.ranking_snapshot:
        previous = json.loads(args.ranking_snapshot.read_text())
        leader = previous.get("cohorts", {}).get("l1")
        if leader:
            frozen = {k: leader[k] for k in ("id", "address", "pnl_month_usdc", "as_of", "leaderboard_rows")}
        bounded = {r["id"] for r in previous["errors"] if "budget reached" in r["error"]}
    collect(args.output, frozen, bounded)
