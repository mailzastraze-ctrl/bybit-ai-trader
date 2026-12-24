"""Fixed cross-sectional pairs following a joint BTC/ETH spot shock."""

from __future__ import annotations

import argparse
import gzip
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "cross-market-v1"
sys.path.insert(0, str(PRIOR))

from evaluation import block_max_test, pf_pass, summary  # noqa: E402
from families import change, standardize  # noqa: E402
from market_data import (  # noqa: E402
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
from replay import COSTS, Basket, index, opportunities, replay  # noqa: E402

HOLD = (24, 72)
ARMS = ("continuation", "reversion")
MONTHLY_MIN = 15


def event_sign(leader_z):
    joint = np.where((leader_z >= 1.5).all(axis=1), 1,
                     np.where((leader_z <= -1.5).all(axis=1), -1, 0))
    return np.where(joint != np.r_[0, joint[:-1]], joint, 0)


def event_features(markets):
    leaders = np.column_stack([change(np.log(markets[s].spot_close), 12) for s in ANCHORS])
    leader_z = np.column_stack([standardize(x) for x in leaders.T])
    common = leaders.mean(axis=1)
    ranks = np.column_stack([standardize(change(np.log(markets[s].spot_close), 12) - common) for s in TARGETS])
    return event_sign(leader_z), ranks


def schedule(sign, ranks, start, end, hold):
    mask = np.isfinite(ranks).all(axis=1) & (np.ptp(ranks, axis=1) >= 1)
    calendar, positions = opportunities(np.where(mask, sign, 0), start, end, hold)
    weights = np.zeros((len(positions), len(TARGETS)))
    accepted = []
    for row, (enter, exit_, shock) in enumerate(positions):
        order = np.argsort(ranks[enter - 1], kind="stable")
        weights[row, order[-1]] = 0.5
        weights[row, order[0]] = -0.5
        accepted.append([GRID[enter], GRID[exit_], shock, TARGETS[order[-1]], TARGETS[order[0]],
                         ranks[enter - 1].tolist()])
    unranked = [[GRID[d + 1], int(sign[d]), "missing_or_small_rank_gap"]
                for d in np.flatnonzero((sign != 0) & ~mask) if start <= d + 1 < end]
    return [(a, b, 1) for a, b, _ in positions], weights, {
        "decisions": sorted(calendar + unranked), "accepted": accepted,
    }


def records(path):
    positions = []
    for trade in path.trades:
        if trade["status"] != "ok":
            positions.append(trade)
            continue
        quantity = np.asarray(trade["quantity"])
        price_pnl = quantity * (np.asarray(trade["exit_reference"]) - np.asarray(trade["entry_reference"]))
        positions.append({
            **trade, "long": TARGETS[int(np.argmax(quantity))],
            "short": TARGETS[int(np.argmin(quantity))] if np.any(quantity < 0) else None,
            "price_pnl": dict(zip(TARGETS, price_pnl.tolist(), strict=True)),
        })
    return {"trades": positions, "error": path.error}


def window(basket, sign, ranks, name):
    start, end = (index(stamp(date)) for date in WINDOWS[name])
    results, ledger, tests = {}, {}, {}
    for hold in HOLD:
        positions, weights, calendar = schedule(sign, ranks, start, end, hold)
        ledger[str(hold)], results[str(hold)] = {**calendar, "replays": {}}, {}
        tests[hold] = {}
        for cost, model in COSTS.items():
            results[str(hold)][cost], ledger[str(hold)]["replays"][cost] = {}, {}
            for arm, signed in zip(ARMS, (weights, -weights), strict=True):
                for case, target in ((arm, signed), (arm + "_long_only", np.maximum(signed, 0))):
                    path = replay(basket, positions, start, end, target, model)
                    metric, daily = summary(path, start, end)
                    if name == "V" and not path.error:
                        metric["recent_slices"] = {
                            key: summary(path, start, end, index(cut))[0] for key, cut in V_CUTS.items()
                        }
                    results[str(hold)][cost][case] = metric
                    ledger[str(hold)]["replays"][cost][case] = records(path)
                    if cost == "stress" and case == arm:
                        tests[hold][arm] = daily
    return results, ledger, tests


def best_holds(training):
    choices = {}
    for arm in ARMS:
        scores = [(-m["mean_daily_log"], int(h)) for h, r in training.items()
                  if (m := r["stress"][arm])["complete"]]
        choices[arm] = min(scores)[1] if scores else None
    return choices


def v_contrasts(logs):
    contrasts = {}
    for hold, rows in logs.items():
        for arm in ARMS:
            contrasts[f"{arm}-{hold}/cash"] = rows[arm]
        a, b = (rows[arm] for arm in ARMS)
        contrasts[f"continuation-{hold}/reversion"] = (
            (np.asarray(a) - np.asarray(b)).tolist() if a is not None and b is not None else None
        )
    return block_max_test(contrasts)


def screen(runs, tests):
    verdicts = {}
    for hold in HOLD:
        for arm in ARMS:
            key = f"{arm}-{hold}"
            t, v = [runs[name][str(hold)]["stress"][arm] for name in ("T", "V")]
            if not t["complete"] or not v["complete"]:
                verdicts[key] = {"complete": False, "pass": False}
                continue
            corrected = tests[f"{key}/cash"]
            checks = {
                "net_stress": t["net"] > 0 and v["net"] > 0,
                "stress_PF": pf_pass(v, 1.2),
                "drawdown": v["max_drawdown"] <= 0.15,
                "without_best_month": v["without_best_month"] > 0,
                "frequency": v["trades_per_30_days"] >= MONTHLY_MIN,
                "multiplicity": bool(corrected) and all(x and x["p_adjusted"] <= 0.05 for x in corrected.values()),
            }
            verdicts[key] = {"complete": True, "pass": all(checks.values()), "checks": checks}
    return verdicts


def main(out):
    native = Panel(PRIOR / "snapshot")
    markets = {s: native.market(s) for s in SYMBOLS}
    basket = Basket.build(tuple(markets[s] for s in TARGETS))
    if any(markets[s].missing["spot"] for s in ANCHORS):
        raise ValueError("Incomplete BTC/ETH spot observations")
    sign, ranks = event_features(markets)
    out.mkdir()
    report = {"prices": native.src_hashes, "protocol_sha256": sha((HERE / "PROTOCOL.md").read_bytes()),
              "windows": WINDOWS, "runs": {}}
    for name in WINDOWS:
        result, ledger, tests = window(basket, sign, ranks, name)
        report["runs"][name] = result
        (out / f"{name}.json.gz").write_bytes(gzip.compress(json_bytes(ledger), compresslevel=9, mtime=0))
        if name == "T":
            report["selection"] = best_holds(result)
            (out / "selection.json").write_bytes(json_bytes(report["selection"]))
        if name == "V":
            report["V_tests"] = v_contrasts(tests)
    report["screen"] = screen(report["runs"], report["V_tests"])
    (out / "summary.json").write_bytes(json_bytes(report))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    main(cli.parse_args().out)
