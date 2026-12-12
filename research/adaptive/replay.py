"""Reproduce a native monthly replay and its portfolio comparison.

Usage:
  PYTHONPATH=src python research/adaptive/replay.py --recipes FILE --cache DIR --cutoff DATE --out FILE
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from aitrader.research.adaptive_market import BybitMarket
from aitrader.research.adaptive_rules import FAMILY, choices, ms, run_engine
from aitrader.util import write_json_atomic

REF_COSTS = {"fee": 0.00055, "slip": 0.0005}
POLICIES = (0, 6, 12, 24)
APP = Path(__file__).resolve().parents[2]


def analyse(rows: list[dict], cache: Path, cutoff: int, capital: float, leverage: float, workers: int) -> dict:
    markets = {}
    active = json.loads((APP / "config" / "demo-approvals.json").read_text())["approved"]
    roots = {row["id"]: row | {"family": row.get("family") or FAMILY.get(row["strategy"])} for row in rows}
    tasks = {}
    for row in roots.values():
        tasks.setdefault(row["pair"], set()).add(row["timeframe"])

    def fetch(item):
        pair, frames = item
        try:
            market = BybitMarket().history(pair, sorted(frames), cutoff, cache, leverage)
            return pair, market
        except Exception as error:
            return pair, {"error": str(error)}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        markets.update(pool.map(fetch, tasks.items()))

    def per_strategy(root):
        market = markets[root["pair"]]
        if market.get("error"):
            return {"root": root, "error": market["error"]}
        payload = {"mode": "report", "row": {"root": root, "variants": [root, *choices(root)]},
                   "market": market, "costs": REF_COSTS, "leverage": leverage, "cutoff": cutoff}
        try:
            return run_engine(APP, payload)
        except RuntimeError as error:
            return {"root": root, "error": str(error)}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        replays = list(pool.map(per_strategy, roots.values()))

    incumbent = [x for x in replays if x["root"]["id"] == active.get(x["root"]["pair"]) and x.get("policies")]
    portfolio = {}
    if len(incumbent) == len(active):
        begin = max(s["common"] for s in incumbent)
        for window in POLICIES:
            items = [{"row": {"root": record["root"], "changes": record["policies"][str(window)]["changes"]},
                      "market": markets[record["root"]["pair"]], "costs": REF_COSTS} for record in incumbent]
            portfolio[window] = run_engine(APP, {"mode": "wallet", "items": items, "leverage": leverage,
                                                "capital": capital, "stress": 2, "begin": begin, "cutoff": cutoff})
    return {"cutoff": cutoff, "capital": capital, "leverage": leverage, "costs": REF_COSTS,
            "replays": replays, "portfolio": portfolio}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recipes", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--cutoff", type=datetime.fromisoformat, required=True)
    parser.add_argument("--capital", type=float, default=1000)
    parser.add_argument("--leverage", type=float, default=7)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    doc = json.loads(args.recipes.read_text())
    output = analyse(doc, args.cache, ms(args.cutoff.replace(tzinfo=UTC)), args.capital, args.leverage, args.workers)
    write_json_atomic(args.out, output)


if __name__ == "__main__":
    main()
