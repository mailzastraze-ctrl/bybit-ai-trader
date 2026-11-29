"""Intraday lab CLI (workflow `intraday-lab.yml`).

  python -m intraday list  --out DIR [--shards 8]      every USDT perpetual (+ closed) → listing.json
  python -m intraday fetch --out DIR --shard K         the shard's candles, premium, OI, funding (incremental)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from pathlib import Path

from intraday import data

log = logging.getLogger("intraday")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(prog="intraday")
    ap.add_argument("cmd", choices=["list", "fetch"])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--server", default=os.environ.get("LAB_SERVER", ""))
    ap.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", ""))
    ap.add_argument("--shards", type=int, default=data.SHARDS)
    ap.add_argument("--shard", type=int, default=0)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    now_ms = int(time.time() * 1000)
    from aitrader.research.universe import Relay
    relay = Relay(a.server, a.run_id)
    if a.cmd == "list":
        doc = data.listing(relay, now_ms, a.shards)
        doc["now"] = now_ms
        (a.out / "listing.json").write_text(json.dumps(doc, indent=0))
        log.info("intraday listing: %d coins (%d closed, %d with 15m), skipped %s", len(doc["coins"]),
                 sum(c["status"] != "Trading" for c in doc["coins"]), doc["fifteen"], doc["skipped"])
        return 0
    doc = json.loads((a.out / "listing.json").read_text())
    done = data.refresh_shard(relay, doc, a.shard, a.out / "cache", now_ms)
    (a.out / f"fetch-{a.shard}.json").write_text(json.dumps(done))
    log.info("intraday shard %d: %d coins, %d series, %d failed, %d empty", a.shard, done["coins"], done["series"],
             len(done["failed"]), len(done["empty"]))
    return 0 if len(done["failed"]) <= max(3, done["coins"] // 10) else 1


if __name__ == "__main__":
    raise SystemExit(main())
