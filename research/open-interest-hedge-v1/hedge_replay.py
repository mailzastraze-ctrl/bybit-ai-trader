"""Reproduce the preregistered hourly open-interest experiment."""

from __future__ import annotations

import argparse
import gzip
from pathlib import Path

import numpy as np
import oi_source

# The source loader locates the preceding research modules.
# isort: split
from evaluation import block_max_test, pf_pass, summary
from families import LOOKBACK, change, features, pressure, previous, standardize
from market_data import (
    ANCHORS,
    GRID,
    SYMBOLS,
    TARGETS,
    V_CUTS,
    WINDOWS,
    Panel,
    json_bytes,
    sha,
    stamp,
)
from replay import COSTS, FULL, Basket, Result, index, opportunities, portfolio, replay

HERE = Path(__file__).resolve().parent
HOLD = (12, 36)
FAMILIES = ("unwind", "build")
THRESHOLD = 0.75
ARMS = ("oi", "mirror")


def oi_score(values):
    return previous(standardize(change(np.log(values), 4)))


def conditioned(scheduled, score, family):
    positions = []
    events = []
    for enter, exit_, reversal in scheduled:
        z = score[enter - 1]
        use = z <= -THRESHOLD if family == "unwind" else z >= THRESHOLD
        side = reversal if family == "unwind" else -reversal
        events.append([GRID[enter], GRID[exit_], reversal, float(z) if np.isfinite(z) else None, side if use else 0])
        if use:
            positions.append((enter, exit_, side))
    return positions, events


def evaluate(baskets, positions, costs, start, end, missing=()):
    paths = {}
    for symbol in TARGETS:
        if symbol in missing:
            paths[symbol] = Result(None, None, [], "incomplete open interest")
        else:
            paths[symbol] = replay(baskets[symbol], positions[symbol], start, end, FULL, costs)
    paths["portfolio"] = portfolio(paths)
    return paths


def describe(paths, start, end, name):
    shapes, logs = {}, {}
    for symbol, path in paths.items():
        shapes[symbol], logs[symbol] = summary(path, start, end)
        if name == "V" and path.error is None:
            shapes[symbol]["recent_slices"] = {
                key: summary(path, start, end, index(cut))[0] for key, cut in V_CUTS.items()
            }
    ledger = {s: {"trades": paths[s].trades, "error": paths[s].error} for s in TARGETS}
    return shapes, logs["portfolio"], ledger


def compare_window(name, baskets, signal, values, scores):
    start, end = (index(stamp(x)) for x in WINDOWS[name])
    missing = [s for s in TARGETS if not np.isfinite(values[s][start - LOOKBACK - 6:end]).all()]
    results, logs, ledger = {}, {}, {"oi_missing": missing, "calendar": {}, "variants": {}}
    for hold in HOLD:
        calendar = {s: opportunities(signal[s], start, end, hold) for s in TARGETS}
        broad = {s: calendar[s][1] for s in TARGETS}
        ledger["calendar"][hold] = {"triggers": {s: calendar[s][0] for s in TARGETS}, "trades": {}}
        results[f"control-{hold}"] = {}
        for cost, model in COSTS.items():
            stats, _, trades = describe(evaluate(baskets, broad, model, start, end), start, end, name)
            results[f"control-{hold}"][cost] = stats
            ledger["calendar"][hold]["trades"][cost] = trades

        for family in FAMILIES:
            key = f"{family}-{hold}"
            events = {s: conditioned(broad[s], scores[s], family) for s in TARGETS}
            positions = {s: events[s][0] for s in TARGETS}
            mirror = {s: [(a, b, -direction) for a, b, direction in positions[s]] for s in TARGETS}
            ledger["variants"][key] = {"events": {s: events[s][1] for s in TARGETS}, "trades": {}}
            results[key], logs[key] = {}, {}
            for cost, model in COSTS.items():
                results[key][cost] = {}
                for arm, scheduled in zip(ARMS, (positions, mirror), strict=True):
                    paths = evaluate(baskets, scheduled, model, start, end, missing)
                    stats, daily, trades = describe(paths, start, end, name)
                    results[key][cost][arm] = stats
                    ledger["variants"][key]["trades"][f"{cost}/{arm}"] = trades
                    if cost == "stress":
                        logs[key][arm] = daily
    return results, logs, ledger


def select(results):
    chosen = {}
    for family in FAMILIES:
        candidates = []
        for hold in HOLD:
            key = f"{family}-{hold}"
            metric = results[key]["stress"]["oi"]["portfolio"]
            if metric["complete"]:
                candidates.append((-metric["mean_daily_log"], hold, key))
        best = min(candidates, default=None)
        chosen[family] = best[-1] if best is not None else None
    return chosen


def test_v(logs):
    contrasts = {}
    for key, paths in logs.items():
        oi, mirror = paths["oi"], paths["mirror"]
        contrasts[f"{key}/cash"] = oi
        contrasts[f"{key}/mirror"] = (
            (np.asarray(oi) - np.asarray(mirror)).tolist() if oi is not None and mirror is not None else None
        )
    return block_max_test(contrasts)


def screen(t, v, tests):
    screens = {}
    for key in (f"{f}-{h}" for f in FAMILIES for h in HOLD):
        a, b = [rows[key]["stress"]["oi"]["portfolio"] for rows in (t, v)]
        if not a["complete"] or not b["complete"]:
            screens[key] = {"complete": False, "pass": False}
            continue
        corrected = [tests[f"{key}/{arm}"] for arm in ("cash", "mirror")]
        checks = {
            "positive_stress_T_V": a["net"] > 0 and b["net"] > 0,
            "stress_V_PF": pf_pass(b, 1.2),
            "stress_V_without_best_month": b["without_best_month"] > 0,
            "stress_V_drawdown": b["max_drawdown"] <= 0.15,
            "stress_V_frequency": b["trades_per_30_days"] >= 15,
            "multiplicity": all(result and all(row and row["p_adjusted"] <= 0.05 for row in result.values())
                                for result in corrected),
        }
        screens[key] = {"complete": True, "pass": all(checks.values()), "checks": checks}
    return screens


def main(out, folder):
    native = Panel(oi_source.PRIOR / "snapshot")
    markets = {s: native.market(s) for s in SYMBOLS}
    baskets = {s: Basket.build((markets[s], *(markets[x] for x in ANCHORS))) for s in TARGETS}
    signal = {s: pressure(features(markets[s], *(markets[x] for x in ANCHORS)), 1.25, control=True)
              for s in TARGETS}
    values = oi_source.load(folder)
    scores = {symbol: oi_score(series) for symbol, series in values.items()}

    out.mkdir()
    report = {"data": {"prices": native.src_hashes, "open_interest": sha((folder / "source.json").read_bytes())},
              "protocol_sha256": sha((HERE / "PROTOCOL.md").read_bytes()), "windows": WINDOWS, "runs": {}}
    for name in WINDOWS:
        result, logs, ledger = compare_window(name, baskets, signal, values, scores)
        report["runs"][name] = result
        (out / f"{name}.json.gz").write_bytes(gzip.compress(json_bytes(ledger), compresslevel=9, mtime=0))
        if name == "T":
            report["selection"] = select(result)
            (out / "selection.json").write_bytes(json_bytes(report["selection"]))
        if name == "V":
            report["V_tests"] = test_v(logs)
    report["screen"] = screen(report["runs"]["T"], report["runs"]["V"], report["V_tests"])
    (out / "summary.json").write_bytes(json_bytes(report))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    cli.add_argument("--snapshot", type=Path, default=HERE / "snapshot")
    args = cli.parse_args()
    main(args.out, args.snapshot)
