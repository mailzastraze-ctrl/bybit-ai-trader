"""Portfolio lab CLI (workflow `portfolio-lab.yml`).

  python -m portfolio data --cache DIR                 refresh the daily panel through the relay
  python -m portfolio diag-merge --raw DIR --out DIR   merge the desk diagnostic shards
  python -m portfolio run --cache DIR --specs DIR --out DIR
                                                       register new hypotheses once, append the
                                                       forward days, write record.json + REPORT.md
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import statistics
import sys
import time
from pathlib import Path

from portfolio import book, data

log = logging.getLogger("portfolio")

MAX_FAILED = 0.05        # a refresh with more failed coins than this never registers a hypothesis
MIN_COINS = 100

BUCKETS = [("≥ $50M", 50e6), ("$10–50M", 10e6), ("$2–10M", 2e6), ("< $2M", 0.0)]


def diag_summary(rows: list[dict], screen_run: str = "") -> dict:
    desks = [r for r in rows if r.get("rank") == 0]
    pos = [r for r in desks if r["path_total"] > 0]

    def count(sel):
        return sum(1 for r in desks if sel(r))

    summary = {
        "desks": len(desks),
        "drift_led": sum(1 for r in pos if r["drift"] >= 0.5 * r["path_total"]),
        "timing_led": sum(1 for r in pos if r["timing"] >= 0.5 * r["path_total"]),
        "timing_negative": count(lambda r: r["timing"] < 0),
        "median_drift_share": round(statistics.median([r["drift_share"] for r in pos]), 3) if pos else None,
        "time_long": round(statistics.mean([r["time_long"] for r in desks]), 3) if desks else None,
        "time_short": round(statistics.mean([r["time_short"] for r in desks]), 3) if desks else None,
        "pnl_long": round(sum(r["pnl_long_pct"] for r in desks), 1),
        "pnl_short": round(sum(r["pnl_short_pct"] for r in desks), 1),
    }
    buckets = []
    for i, (name, lo) in enumerate(BUCKETS):
        hi = BUCKETS[i - 1][1] if i else float("inf")
        sel = [r for r in desks if lo <= r.get("turnover_usd_day", 0) < hi]
        sp = [r["drift_share"] for r in sel if r["path_total"] > 0]
        buckets.append({"bucket": name, "desks": len(sel), "beats_luck": sum(r["beats_luck"] for r in sel),
                        "median_drift_share": round(statistics.median(sp), 3) if sp else None,
                        "timing_negative": sum(1 for r in sel if r["timing"] < 0)})
    return {"screen_run": screen_run, "summary": summary, "buckets": buckets, "rows": rows}


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    ap = argparse.ArgumentParser(prog="portfolio")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("data")
    a.add_argument("--cache", required=True)
    a.add_argument("--workers", type=int, default=3)
    b = sub.add_parser("run")
    b.add_argument("--cache", required=True)
    b.add_argument("--specs", required=True)
    b.add_argument("--out", required=True)
    c = sub.add_parser("diag-merge")
    c.add_argument("--raw", required=True)
    c.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    now = int(time.time() * 1000)

    if args.cmd == "data":
        from aitrader.research.universe import Relay
        relay = Relay(os.environ.get("LAB_SERVER", ""), os.environ.get("GITHUB_RUN_ID", ""))
        done = data.refresh(relay, Path(args.cache), now, args.workers)
        log.info("panel refresh: %s", {k: (len(v) if isinstance(v, list) else v) for k, v in done.items()})
        return 0

    if args.cmd == "diag-merge":
        rows, run = [], ""
        for f in sorted(Path(args.raw).rglob("*.json")):
            d = json.loads(f.read_text())
            rows += d.get("rows") or []
            run = run or d.get("screen_run") or ""
        if not rows:                      # no candle cache reached: keep the last good diagnostic
            log.warning("desk diagnostic: no rows, nothing written")
            return 0
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "diagnostics.json").write_text(json.dumps(diag_summary(rows, run), indent=1, ensure_ascii=False))
        log.info("desk diagnostic: %d configurations", len(rows))
        return 0

    out = Path(args.out)
    panel = data.load_panel(Path(args.cache))
    ref = panel.get("refresh") or {}
    failed = len(ref.get("failed") or [])
    healthy = len(panel["pairs"]) >= MIN_COINS and failed <= MAX_FAILED * max(1, ref.get("coins", 0))
    specs = book.load_specs(Path(args.specs))
    rec_f = out / "record.json"
    rec = json.loads(rec_f.read_text()) if rec_f.exists() else None
    if not healthy:
        known = set((rec or {}).get("hypotheses", {}))
        specs = [s for s in specs if s["id"] in known]   # never register on a broken download
        log.warning("panel not healthy (%d coins, %d failed): no new registration", len(panel["pairs"]), failed)
    rec = book.run_book(panel, specs, rec, now)
    diag_f = out / "diagnostics.json"
    diag = json.loads(diag_f.read_text()) if diag_f.exists() else None
    book.save(rec, out, diag)
    for hid, h in sorted(rec["hypotheses"].items()):
        log.info("%s sealed %s forward %s stop %s", hid, (h.get("registration") or {}).get("sealed"),
                 h.get("forward_stats"), h.get("stop"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
