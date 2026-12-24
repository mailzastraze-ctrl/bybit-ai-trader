"""A causal funding-only screen of equal-notional USDT and USDC perpetuals."""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "cross-market-v1"))

from market_data import BASE, DAY, HOUR, download, iso, json_bytes, read, sha, stamp  # noqa: E402

PAIRS = (("BTCUSDT", "BTCPERP"), ("ETHUSDT", "ETHPERP"))
SYMBOLS = tuple(s for pair in PAIRS for s in pair)
WEEK, FUND = 7 * DAY, 8 * HOUR
START, SPLIT, END = (stamp(d) for d in ("2023-01-09", "2025-06-02", "2026-12-21"))
BASE_COST, STRESS_COST = Decimal("0.0015"), Decimal("0.0034")


def capture(folder):
    folder.mkdir()
    manifest = {"endpoint": BASE + "/funding/history", "feeds": {},
                "start_utc": iso(START), "end_utc": iso(END)}
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {s: pool.submit(download, s, "funding", [(START, END)]) for s in SYMBOLS}
        for symbol, job in jobs.items():
            rows = job.result()
            raw = json_bytes(rows)
            packed = gzip.compress(raw, mtime=0)
            filename = f"{symbol}.json.gz"
            (folder / filename).write_bytes(packed)
            manifest["feeds"][symbol] = {
                "file": filename, "rows": len(rows), "sha256": sha(packed), "json_sha256": sha(raw),
            }
    manifest["retrieved_utc"] = datetime.now(UTC).isoformat()
    (folder / "source.json").write_bytes(json_bytes(manifest))


def leg_week(series, start):
    end = start + WEEK
    missing = sorted(set(range(start, end, FUND)) - series.keys())
    income = sum((rate for t, rate in series.items() if start < t < end), Decimal())
    return income, [iso(t) for t in missing]


def decision(past):
    if len(past) < 4 or any(x is None for x in past):
        return 0, None
    if all(x > 0 for x in past):
        minimum = min(past)
        return int(minimum > STRESS_COST), minimum
    if all(x < 0 for x in past):
        minimum = min(abs(x) for x in past)
        return -int(minimum > STRESS_COST), minimum
    return 0, Decimal(0)


def bps(x):
    return float(x * 10_000) if x is not None else None


def pair_weeks(series, pair):
    history, ledger = [], []
    for start in range(START, END, WEEK):
        (a, missing_a), (b, missing_b) = (leg_week(series[s], start) for s in pair)
        delta = None if missing_a or missing_b else (a - b) / 2
        sign, conservative = decision(history[-4:])
        gross = sign * delta if sign and delta is not None else None
        ledger.append({
            "start_utc": iso(start), "window": "T" if start < SPLIT else "V",
            "missing": dict(zip(pair, (missing_a, missing_b), strict=True)),
            "spread_bp": bps(delta), "prior_lower_bound_bp": bps(conservative),
            "short": (pair[0] if sign > 0 else pair[1]) if sign else None,
            "funding_bp": bps(gross), "funding_less_stress_cost_bp": bps(gross - STRESS_COST) if gross is not None else None,
        })
        history.append(delta)
    return ledger


def stats(rows):
    known = [row for row in rows if row["spread_bp"] is not None]
    absolute = [abs(row["spread_bp"]) for row in known]
    predictions = [row["prior_lower_bound_bp"] for row in rows if row["prior_lower_bound_bp"] is not None]
    trades = [row for row in rows if row["short"]]
    return {
        "weeks": len(rows), "complete_weeks": len(known),
        "largest_absolute_spread_bp": max(absolute, default=None),
        "weeks_above_base_hindsight": sum(x > bps(BASE_COST) for x in absolute),
        "weeks_above_stress_hindsight": sum(x > bps(STRESS_COST) for x in absolute),
        "largest_prior_lower_bound_bp": max(predictions, default=None),
        "entries": len(trades), "priced_entries": sum(x["funding_bp"] is not None for x in trades),
        "entries_above_stress": sum((x["funding_less_stress_cost_bp"] or 0) > 0 for x in trades),
    }


def evaluate(snapshot, out):
    manifest = json.loads((snapshot / "source.json").read_bytes())
    series = {s: {int(t): Decimal(str(x)) for t, x in read(snapshot, manifest["feeds"][s])}
              for s in SYMBOLS}
    ledger = {"/".join(pair): pair_weeks(series, pair) for pair in PAIRS}
    report = {name: {k: stats([x for i, x in enumerate(rows) if i >= 4 and x["window"] == k])
                     for k in ("T", "V")} for name, rows in ledger.items()}
    out.mkdir()
    (out / "weeks.json").write_bytes(json_bytes(ledger))
    (out / "summary.json").write_bytes(json_bytes({
        "snapshot_sha256": sha((snapshot / "source.json").read_bytes()), "pairs": report,
    }))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    cli.add_argument("--snapshot", type=Path, default=HERE / "snapshot")
    cli.add_argument("--capture", action="store_true")
    args = cli.parse_args()
    if args.capture:
        capture(args.snapshot)
    evaluate(args.snapshot, args.out)
