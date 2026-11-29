"""Cameron event lab CLI (workflow `cameron-lab.yml`, docs/ROSS_CAMERON.md).

  python -m cameron estimate --panel DIR [--rate R]     relay/Railway load before any download, from
                                                        the portfolio lab's daily panel (no requests)
  python -m cameron hourly --cache DIR --universe crypto|stock [--rate R --budget N]
                                                        hourly candles of every perpetual (incremental)
  python -m cameron windows --cache DIR --universe U --specs DIR [--rate R --budget N]
                                                        events on the hourly candles → 1-minute windows
  python -m cameron run --cache DIR --universe U --specs DIR --out DIR [--funding DIR] [--open-sealed]
                                                        trades, null models, record.json + REPORT.md
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from cameron import data, events, lab

log = logging.getLogger("cameron")

BYTES_HOURLY = 80_000       # one kline page of 1000 hourly bars, JSON as Bybit sends it
BYTES_MINUTE = 15_000       # one window of 180 minute bars
EGRESS_USD_GB = 0.05        # Railway network egress


def estimate(panel: Path, rate: float) -> dict:
    """Upper-bound request count from the daily panel: hourly pages per coin, and 'event days'
    (daily close ≥ +10 % on ≥ 5× the 30-day mean turnover) × 1.5 for the rolling 24 h windows."""
    meta = json.loads((panel / "coins.json").read_text())
    hourly_req, event_days, coins = 0, 0, 0
    for c in meta.get("coins") or []:
        f = panel / data.series_file(c["pair"], "1d")
        if not f.exists():
            continue
        d = json.loads(f.read_text())
        cl, vol = np.asarray(d.get("c") or [], dtype=float), np.asarray(d.get("v") or [], dtype=float)
        if len(cl) < 31:
            continue
        coins += 1
        hourly_req += math.ceil(len(cl) * 24 / 1000)
        qv = cl * vol
        base = np.convolve(qv, np.ones(30) / 30, mode="full")[:len(qv)]
        r = cl[1:] / cl[:-1] - 1
        hit = (r[29:] >= 0.10) & (qv[30:] >= 5 * base[29:-1])
        event_days += int(hit.sum())
    minute_req = int(event_days * 1.5)
    total = hourly_req + minute_req + 4
    gb = (hourly_req * BYTES_HOURLY + minute_req * BYTES_MINUTE) / 1e9
    return {"coins": coins, "hourly_requests": hourly_req, "event_days": event_days, "minute_requests_est": minute_req,
            "total_requests": total, "hours_at_rate": round(total / rate / 3600, 2), "rate_per_s": rate,
            "share_of_bybit_ip_limit": round(rate / 120, 3), "relay_egress_gb": round(gb, 2),
            "railway_egress_usd": round(gb * EGRESS_USD_GB, 2),
            "note": "Bybit → server is ingress (free); server → GitHub runner is egress"}


def _relay(rate: float, budget: int):
    from aitrader.research.universe import Relay
    return data.Throttled(Relay(os.environ.get("LAB_SERVER", ""), os.environ.get("GITHUB_RUN_ID", "")), rate, budget)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    ap = argparse.ArgumentParser(prog="cameron")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("estimate")
    e.add_argument("--panel", required=True)
    e.add_argument("--rate", type=float, default=4.0)
    for name in ("hourly", "windows", "run"):
        p = sub.add_parser(name)
        p.add_argument("--cache", required=True)
        p.add_argument("--universe", choices=["crypto", "stock"], default="crypto")
        p.add_argument("--rate", type=float, default=4.0)
        p.add_argument("--budget", type=int, default=60_000)
        p.add_argument("--workers", type=int, default=2)
        if name != "hourly":
            p.add_argument("--specs", required=True)
        if name == "run":
            p.add_argument("--out", required=True)
            p.add_argument("--funding")
            p.add_argument("--open-sealed", action="store_true")
    a = ap.parse_args(argv)
    now = int(time.time() * 1000)

    if a.cmd == "estimate":
        print(json.dumps(estimate(Path(a.panel), a.rate), indent=1))
        return 0

    root = Path(a.cache) / a.universe
    hourly, minute = root / "hourly", root / "minute"
    if a.cmd == "hourly":
        relay = _relay(a.rate, a.budget)
        done = data.refresh_hourly(relay, hourly, now, a.universe, a.workers)
        log.info("hourly %s: %s, %d requests", a.universe,
                 {k: (len(v) if isinstance(v, list) else v) for k, v in done.items()}, relay.count)
        return 0

    specs = lab.load_specs(Path(a.specs))
    if a.cmd == "windows":
        relay = _relay(a.rate, a.budget)
        meta = json.loads((hourly / "coins.json").read_text())
        ev_specs = {json.dumps([s["event"], s["session"]], sort_keys=True): s for s in specs}
        warm = max(int(s["session"]["warmup_minutes"]) for s in specs)
        mins = max(int(s["session"]["minutes"]) for s in specs)
        tot = {"events": 0, "asked": 0, "new": 0, "failed": 0, "budget_spent": False}
        lock = threading.Lock()

        def one(c: dict) -> None:
            d = data.load_hourly(hourly, c["pair"])
            if not d or not d.get("t"):
                return
            g = events.grid(d)
            evs = {ev["T"]: ev for s in ev_specs.values() for ev in events.detect(g, s["event"])}
            try:
                got = data.fetch_windows(relay, c, list(evs.values()), minute, warm, mins, now)
            except data.BudgetSpent:
                with lock:
                    tot["budget_spent"] = True
                return
            except Exception as ex:  # one coin never stops the run
                log.warning("%s: %s", c["symbol"], ex)
                with lock:
                    tot["failed"] += 1
                return
            with lock:
                tot["events"] += len(evs)
                tot["asked"] += got["asked"]
                tot["new"] += got["new"]

        with ThreadPoolExecutor(max_workers=a.workers) as ex:
            list(ex.map(one, meta.get("coins") or []))
        minute.mkdir(parents=True, exist_ok=True)
        (minute / "summary.json").write_text(json.dumps(tot | {"requests": relay.count}, indent=1))
        log.info("windows %s: %s, %d requests", a.universe, tot, relay.count)
        return 0

    out = Path(a.out)
    rec_f = out / "record.json"
    rec = json.loads(rec_f.read_text()) if rec_f.exists() else None
    rec = lab.run(specs, a.universe, hourly, minute, Path(a.funding) if a.funding else None, rec, now, a.open_sealed)
    lab.save(rec, out)
    for hid, h in sorted(rec["universes"][a.universe]["hypotheses"].items()):
        log.info("%s %s: history %s | sealed %s | %s", a.universe, hid,
                 {k: h.get("history", {}).get(k) for k in ("trades", "mean_R", "pf")},
                 (h.get("sealed") or {}).get("total_R"), (h.get("verdict") or {}).get("text"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
