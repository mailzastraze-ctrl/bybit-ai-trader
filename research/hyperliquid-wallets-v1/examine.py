"""Price Hyperliquid-derived signals on frozen Bybit data and apply project gates."""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, variance
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from aitrader import evidence
from aitrader.research import metrics
from aitrader.research.validation import evaluate_gates, walk_forward_efficiency
from aitrader.settings import Gates

HERE = Path(__file__).resolve().parent
SPEC = json.loads((HERE / "protocol.json").read_text())
DAY = 86_400_000
CAPITAL = SPEC["capital_usdt"]


def date(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)


def summarize(run):
    trades = run["trades"]
    stats = metrics.summarize(trades, CAPITAL, date(run["start"]), date(run["end"]))
    stats["max_drawdown"] = max(run["drawdown"], stats["max_drawdown"])
    pnl = [t["profit_abs"] for t in trades]
    stats.update(
        closed_pnl=sum(pnl),
        marked_pnl=run["final_value"] - CAPITAL,
        closed_without_largest_win=sum(pnl) - max([0.0, *pnl]),
        unclosed=run["unclosed"],
        liquidations=run["liquidations"],
    )
    return stats


def compare(series, run_start, ref):
    if not ref:
        return {"days": 0, "corr": None}
    common = max(run_start, ref["start"])
    target = series[(common - run_start) // DAY:]
    reference = ref["returns"][(common - ref["start"]) // DAY:]
    if len(target) >= 90 and len(target) == len(reference) and min(np.std(target), np.std(reference)) > 0:
        return {"days": len(target), "corr": float(np.corrcoef(target, reference)[0, 1])}
    return {"days": len(target), "corr": None}


def examine_study(study, raw, floor_n, sr_var, gate):
    first, end = study["start"], study["end"]
    oos, stress = summarize(study["base"]), summarize(study["stress"])
    folds = []
    for fold in study["folds"]:
        training = summarize(fold["train"]) if fold["train"] else None
        folds.append({"test": summarize(fold["test"]), "train": training})
    wfe = None
    if all(f["train"] is not None for f in folds):
        wfe = walk_forward_efficiency(mean(f["train"]["annual_return"] for f in folds), oos["annual_return"])
    fold_pos = mean(f["test"]["total_return"] > 0 for f in folds)
    dsr = metrics.deflated_sharpe(
        oos["daily_sharpe"], oos["n_days"], floor_n, sr_var, oos["skew"], oos["kurtosis"]
    ) if study["days"] >= SPEC["min_history_days"] and oos["n_days"] >= 10 and sr_var > 0 else None
    bootstrap = metrics.monte_carlo(
        np.array([t["profit_abs"] for t in study["base"]["trades"]]), CAPITAL, 2000, 20261226
    )
    closes = range(first, end, DAY)
    frame = pd.Series(study["base"]["returns"], index=list(closes))
    btc = pd.Series({int(t): rate for t, rate in raw["btc"].items()})
    alpha = evidence.alpha_beta(frame, btc, min_days=30)
    perturb = [summarize(r["final"])["total_return"]
               for i, r in enumerate(study["variants"]) if i != study["anchor"]]
    values = dict(oos=oos, stress=stress, wfe=wfe if wfe is not None else 0.0,
                  dsr=dsr if dsr is not None else 0.0, robust_frac=mean(v > 0 for v in perturb),
                  fold_pos=fold_pos, mc=bootstrap, alpha=alpha["alpha"], alpha_t=alpha["alpha_t"],
                  clean_oos=False)
    verdict, checks = evaluate_gates(gate, values)
    if wfe is None:
        checks["wfe"]["status"] = "insufficient_training_coverage"
    if dsr is None:
        checks["deflated_sharpe"]["status"] = "insufficient_history"
    comparison = compare(study["base"]["returns"], first, raw["roster"])
    pbo_value = study["pbo"]["pbo"]
    enough = study["days"] >= SPEC["full_exam_days"] and wfe is not None
    return {
        "start": date(first).isoformat(), "end": date(end).isoformat(), "days": study["days"],
        "oos": oos, "stress": stress, "wfe": wfe, "dsr": dsr, "pbo": study["pbo"], "alpha": alpha,
        "mc": bootstrap, "positive_folds": sum(f["test"]["total_return"] > 0 for f in folds),
        "gate_verdict": verdict, "gates": checks, "full_calendar": enough,
        "roster": comparison, "folds": folds, "variants": [
            {"parameter": r["value"], "oos": summarize(r["oos"])} for r in study["variants"]
        ],
        "eligible": enough and all(v["pass"] for k, v in checks.items() if k != "clean_oos")
        and pbo_value is not None and pbo_value <= .5
        and comparison["corr"] is not None and abs(comparison["corr"]) <= .35,
    }


def results(raw, state):
    studies = [row[k] for row in raw["reports"].values() for k in ("copy", "style") if row.get(k)]
    observed = [summarize(variant["oos"])["daily_sharpe"]
                for study in studies if study["days"] >= SPEC["min_history_days"] for variant in study["variants"]]
    sr_var = variance(observed) if len(observed) > 1 else 0.0
    # Budget includes every registered wallet/latency and wallet/learner variant.
    n = (len(SPEC["historical_wallets"]) + 1) * (len(SPEC["latencies_hours"]) + len(SPEC["model_confidences"]))
    rows = {}
    for name, replay in raw["reports"].items():
        row = {"status": replay["status"]}
        if replay["status"] == "verified":
            row.update(train_actions=replay["trainActions"], cells=replay["cells"],
                       coverage_start=date(replay["available"]).isoformat())
            covered = replay["covered"]
            if covered:
                row["covered_copy"] = {key: summarize(run) for key, run in covered.items()}
                row["covered_copy"]["from"] = date(covered["base"]["start"]).isoformat()
                row["covered_copy"]["hours"] = round((covered["base"]["end"] - covered["base"]["start"]) / 3_600_000)
            for kind in ("copy", "style"):
                if replay[kind]:
                    row[kind] = examine_study(replay[kind], raw, n, sr_var, Gates())
                    # The current ranking is a diagnostic picked after the historical test.
                    if name == "l1":
                        row[kind]["eligible"] = False
        source = state["cohorts"][name]
        rows[name] = row | {k: v for k, v in source.items() if k not in {"transitions", "calibration"}}
        if "calibration" in source:
            rows[name]["calibration"] = {k: v for k, v in source["calibration"].items() if k != "transitions"}
    return {"multiplicity": n, "daily_sharpe_variance_on_comparable_tests": sr_var,
            "rows": rows, "errors": state["errors"]}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("work", type=Path)
    cli.add_argument("inputs", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    with TemporaryDirectory(prefix="wallet-exam-") as temp:
        raw = Path(temp) / "simulations.json"
        subprocess.run(["node", str(HERE / "replay.js"), str(args.work.resolve()),
                        str(args.inputs.resolve()), str(raw)], check=True)
        output = results(json.loads(raw.read_text()), json.loads(args.inputs.read_text()))
    args.output.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n")
    for wallet, row in output["rows"].items():
        for field in ("copy", "style"):
            if field in row:
                m = row[field]
                print(wallet, field, m["days"], m["oos"]["trades"], m["oos"]["profit_factor"],
                      m["stress"]["profit_factor"], m["gate_verdict"], "eligible", m["eligible"])


if __name__ == "__main__":
    main()
