"""Run the preregistered cross-market families and retain every attempted entry."""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

from evaluation import block_max_test, gate_numeric, summary
from families import FAMILIES, RECIPES, features, signals
from market_data import (
    ANCHORS,
    BLOCKS,
    HERE,
    HOUR,
    SYMBOLS,
    TARGETS,
    V_CUTS,
    WINDOWS,
    Panel,
    json_bytes,
    sha,
    stamp,
)
from replay import COSTS, FULL, UNHEDGED, Basket, index, opportunities, portfolio, replay

ARMS = ("joint", "signal_control", "target_only")
EXAM = HERE.parent / "auto" / "protocol.json"


def train_choices(results):
    choices = {}
    for family in FAMILIES:
        choices[family] = next(iter(sorted(
            (r.key for r in RECIPES if r.family == family
             and results[r.key]["stress"]["joint"]["portfolio"]["complete"]),
            key=lambda key: (-results[key]["stress"]["joint"]["portfolio"]["mean_daily_log"], key),
        )), None)
    return choices


def run_window(name, start, end, masks, baskets):
    begin, finish = index(start), index(end)
    results, ledger, raw, daily = {}, {}, {}, {}
    for recipe in RECIPES:
        key = recipe.key
        results[key], raw[key], daily[key] = {}, {}, {}
        decisions, positions = {}, {}
        for arm in ("joint", "signal_control"):
            decisions[arm], positions[arm] = {}, {}
            for target in TARGETS:
                decisions[arm][target], positions[arm][target] = opportunities(
                    masks[key][arm][target], begin, finish, recipe.hold,
                )
        ledger[key] = {"triggers": decisions, "simulations": {}}
        for mode, prices in COSTS.items():
            results[key][mode], daily[key][mode] = {}, {}
            for arm in ARMS:
                mask_key = "joint" if arm == "target_only" else arm
                weight = UNHEDGED if arm == "target_only" else FULL
                paths = {t: replay(baskets[t], positions[mask_key][t], begin, finish, weight, prices) for t in TARGETS}
                paths["portfolio"] = portfolio(paths)
                metrics = {}
                for symbol, path in paths.items():
                    metrics[symbol], logs = summary(path, begin, finish)
                    if symbol == "portfolio":
                        daily[key][mode][arm] = logs
                    if name == "V" and arm == "joint" and metrics[symbol]["complete"]:
                        metrics[symbol]["recent_slices"] = {
                            sub: summary(path, begin, finish, index(cut))[0] for sub, cut in V_CUTS.items()
                        }
                results[key][mode][arm] = metrics
                ledger[key]["simulations"][f"{mode}/{arm}"] = {
                    target: {"trades": paths[target].trades, "error": paths[target].error} for target in TARGETS
                }
                if arm == "joint" and mode == "base":
                    raw[key] = paths
        ledger[key]["portfolio_daily_log"] = daily[key]
    return results, ledger, raw, daily


def validation_tests(runs, logs, training):
    exam = json.loads(EXAM.read_bytes())
    adjusted = {}
    scores = {}
    for r in RECIPES:
        x = r.key
        test_logs = logs[x]["stress"]
        joint = test_logs["joint"]
        control = test_logs["signal_control"]
        adjusted[f"{x}/cash"] = joint
        adjusted[f"{x}/signal_control"] = (
            [a - b for a, b in zip(joint, control, strict=True)] if joint is not None and control is not None else None
        )
        train = runs["T"][x]
        test = runs["V"][x]
        scores[x] = {}
        for symbol in (*TARGETS, "portfolio"):
            a, b = (r["base"]["joint"][symbol] for r in (train, test))
            s, v = (r["stress"]["joint"][symbol] for r in (train, test))
            scores[x][symbol] = gate_numeric(a, b, s, v, BLOCKS, training[x][symbol].trades, exam)
    tests = block_max_test(adjusted)
    for r in RECIPES:
        key = r.key
        v = runs["V"][key]["stress"]["joint"]["portfolio"]
        checks = [tests[f"{key}/{ref}"] for ref in ("cash", "signal_control")]
        supported = all(
            result and all(test and test["p_adjusted"] <= 0.05 and test["mean"] > 0
                           for test in result.values()) for result in checks
        )
        record = scores[key]["portfolio"]
        record["historical_support"] = bool(
            supported and record.get("stress_T_V", 0) > 0 and v.get("without_best_month", 0) > 0
        )
        record["admission"] = "not_evaluated_on_independent_evidence"
    return scores, tests


def run(folder, output):
    output.mkdir()
    journal_folder = output / "journals"
    journal_folder.mkdir()
    data = Panel(folder)
    markets = {s: data.market(s) for s in SYMBOLS}
    baskets, panels = {}, {}
    for target in TARGETS:
        trio = tuple(markets[k] for k in (target, *ANCHORS))
        baskets[target] = Basket.build(trio)
        panels[target] = features(*trio)
    masks = {r.key: {
        arm: {t: signals(r, panels[t], control=arm == "signal_control") for t in TARGETS}
        for arm in ("joint", "signal_control")
    } for r in RECIPES}

    report = {
        "protocol_sha256": sha((HERE / "PROTOCOL.md").read_bytes()),
        "exam_sha256": sha(EXAM.read_bytes()),
        "sources": data.src_hashes,
        "markets": {
            s: {"missing_ms": m.missing, "settlements": len(m.settlement_ms),
                "off_standard_settlements": int((m.settlement_ms % (8 * HOUR) != 0).sum())}
            for s, m in markets.items()
        },
        "windows": WINDOWS, "results": {}, "journal_sha256": {},
    }
    training = val_logs = None
    for name, (start, end) in WINDOWS.items():
        metrics, ledger, paths, daily = run_window(name, stamp(start), stamp(end), masks, baskets)
        report["results"][name] = metrics
        for recipe, record in ledger.items():
            archived = gzip.compress(json_bytes(record), compresslevel=9, mtime=0)
            filename = f"{name}-{recipe}.json.gz"
            (journal_folder / filename).write_bytes(archived)
            report["journal_sha256"][filename] = sha(archived)
        if name == "T":
            training = paths
            report["selected_on_T"] = train_choices(metrics)
            (output / "selection.json").write_bytes(json_bytes(report["selected_on_T"]))
        if name == "V":
            val_logs = daily
    report["numeric_exam"], report["V_block_max_tests"] = validation_tests(report["results"], val_logs, training)
    (output / "summary.json").write_bytes(json_bytes(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--snapshot", type=Path, default=HERE / "snapshot")
    args = parser.parse_args()
    run(args.snapshot, args.output)
