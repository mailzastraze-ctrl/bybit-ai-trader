"""Evaluate the four preregistered shadow rules with the project's validation gates."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
from dataclasses import asdict
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from statistics import mean, variance
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from aitrader import evidence
from aitrader.research import metrics
from aitrader.research.validation import evaluate_gates, walk_forward_efficiency, walk_forward_folds
from aitrader.settings import Gates

HERE = Path(__file__).resolve().parent
PROTOCOL = json.loads((HERE / "protocol.json").read_text())
MS_PER_SECOND = 1000
STARTING_BALANCE = PROTOCOL["wallet_usdt"]


def timestamp(ms) -> datetime:
    return datetime.fromtimestamp(ms / MS_PER_SECOND, tz=timezone.utc)


def summarize(run: dict, starting_balance=STARTING_BALANCE) -> dict:
    trades = run["trades"]
    result = metrics.summarize(
        trades, starting_balance, timestamp(run["start"]), timestamp(run["end"])
    )
    result.update(
        max_drawdown=max(result["max_drawdown"], run["drawdown"]),
        closed_pnl=sum(t["profit_abs"] for t in trades),
        marked_pnl=run["final_value"] - starting_balance,
        avg_r=mean(t["profit_abs"] / t["risk"] for t in trades) if trades else None,
        unclosed=run["unclosed"],
        liquidations=run["liquidations"],
    )
    return result


def corr(a, b) -> float | None:
    if len(a) != len(b) or len(a) < 2:
        return None
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    if not np.isfinite(a).all() or not np.isfinite(b).all() or min(a.std(), b.std()) <= 0:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def roster_comparison(rule_returns: list, roster: dict, limits: dict) -> dict:
    days = roster["days"]
    if days < limits["min_roster_days"]:
        return {"days": days, "correlation": None, "members": {}}
    common = rule_returns[-days:]
    return {
        "days": days,
        "correlation": corr(common, roster["returns"]),
        "members": {leg["id"]: corr(common, leg["returns"]) for leg in roster["legs"]},
    }


def admission(verdict, checks, values, pbo_value, correlation, stress_return, limits) -> dict:
    numeric_fails = [key for key, gate in checks.items() if key != "clean_oos" and not gate["pass"]]
    numeric_pass = not numeric_fails
    near = False
    if len(numeric_fails) == 1:
        key = numeric_fails[0]
        threshold = checks[key]["threshold"]
        value = values[key]
        near = (key not in {"max_drawdown", "stress_pf"} and value is not None
                and math.isfinite(value) and threshold > 0
                and value >= threshold * (1 - limits["near_gap_fraction"]))
    pbo_ok = pbo_value is not None and pbo_value <= limits["max_pbo"]
    corr_ok = correlation is not None and abs(correlation) <= limits["max_abs_roster_corr"]
    stress_ok = stress_return > 0
    eligible = (
        verdict in {"validated", "exploratory"} and (numeric_pass or near)
        and pbo_ok and corr_ok and stress_ok
    )
    return {"eligible": eligible, "numeric_fails": numeric_fails, "near": near, "pbo_pass": pbo_ok,
            "correlation_pass": corr_ok, "stress_return_pass": stress_ok}


def evaluate(raw: dict, windows: list, gates: Gates, protocol=PROTOCOL) -> dict:
    stats = partial(summarize, starting_balance=protocol["wallet_usdt"])
    index = pd.date_range(timestamp(raw["first"]), periods=len(raw["btc"]), freq="D")
    market = pd.Series(raw["btc"], index=index)
    sharpe_samples = [
        stats(variant["train"])["daily_sharpe"] for rule in raw["tests"] for variant in rule["variants"]
    ]
    configurations = sum(len(recipe.get("variants", protocol.get("diagnostic_lookbacks", ())))
                         for recipe in protocol["recipes"])
    if len(sharpe_samples) != configurations:
        raise ValueError("Wrong trial count")
    trials = max(configurations, protocol.get("dsr_trial_floor", 0))
    sr_var = max(variance(sharpe_samples), protocol.get("dsr_variance_floor", 0))
    results = []
    for rule in raw["tests"]:
        anchor = rule["recipe"].get("anchor", protocol.get("entry_lookback"))
        oos = stats(rule["base"])
        stress = stats(rule["stress"])
        folds = [{"train": stats(row["train"]), "test": stats(row["test"])} for row in rule["folds"]]
        perturb = {
            row["lookback"]: stats(row["final_fold"])
            for row in rule["variants"] if row["lookback"] != anchor
        }
        robust_frac = mean(stats["total_return"] > 0 for stats in perturb.values())
        wfe = walk_forward_efficiency(
            mean(row["train"]["annual_return"] for row in folds), oos["annual_return"]
        )
        fold_pos = mean(row["test"]["total_return"] > 0 for row in folds)
        dsr = metrics.deflated_sharpe(
            oos["daily_sharpe"], oos["n_days"], trials, sr_var, oos["skew"], oos["kurtosis"]
        )
        mc = metrics.monte_carlo(np.array([t["profit_abs"] for t in rule["base"]["trades"]]),
                                 protocol["wallet_usdt"], protocol["monte_carlo_samples"],
                                 protocol["monte_carlo_seed"])
        alpha = evidence.alpha_beta(pd.Series(rule["base"]["returns"], index=index), market, min_days=30)
        statistics = dict(oos=oos, stress=stress, wfe=wfe, robust_frac=robust_frac, mc=mc, dsr=dsr,
                          fold_pos=fold_pos, clean_oos=False, alpha=alpha["alpha"], alpha_t=alpha["alpha_t"])
        verdict, checks = evaluate_gates(gates, statistics)
        limits = protocol["shadow_admission"]
        comparison = roster_comparison(rule["base"]["returns"], raw["roster"], limits)
        decision = admission(
            verdict, checks,
            {**oos, "wfe": wfe, "stress_pf": stress["profit_factor"], "robustness": robust_frac,
             "monte_carlo": mc["prob_profit"], "deflated_sharpe": dsr, "fold_consistency": fold_pos,
             "market_alpha": alpha["alpha_t"]},
            rule["pbo"]["pbo"], comparison["correlation"], stress["total_return"], limits,
        )
        results.append({
            "recipe": {**rule["recipe"], "timeframe": protocol["timeframe"],
                       "lookback": anchor, "exits": protocol["exits"]},
            "verdict": verdict, "checks": checks, "admission": decision,
            "metrics": statistics, "pbo": rule["pbo"], "alpha": alpha, "roster": comparison,
            "folds": folds, "perturbations": perturb,
        })

    roster = raw["roster"]
    return {
        "native_workflow_run": protocol["native_workflow_run"],
        "test_start": timestamp(raw["first"]).isoformat(),
        "test_end": timestamp(raw["end"]).isoformat(),
        "windows": [{k: timestamp(v).isoformat() for k, v in row.items()} for row in windows],
        "trials": trials, "daily_sharpe_variance": sr_var, "gates": asdict(gates),
        "roster": {"days": roster["days"], "errors": roster["errors"],
                   "members": [{k: v for k, v in row.items() if k != "returns"} for row in roster["legs"]]},
        "results": results,
    }


def add_execution_summary(result: dict, raw: dict, days: int) -> None:
    for row, run in zip(result["results"], raw["tests"], strict=True):
        trades = run["base"]["trades"]
        base_pnl = [t["profit_abs"] for t in trades]
        stress_pnl = [t["profit_abs"] for t in run["stress"]["trades"]]
        haircuts = np.array([t["profit_abs"] - 0.0005 * t["nominal"] for t in trades])
        after = metrics.profit_factor(haircuts)
        row["execution"] = {
            "audit": run["base"]["audit"],
            "trades_per_30d": len(trades) * 30 / days,
            "closed_pnl_without_largest_win": sum(base_pnl) - max([0.0, *base_pnl]),
            "stress_pnl_without_largest_win": sum(stress_pnl) - max([0.0, *stress_pnl]),
            "closed_pnl_after_haircut": float(haircuts.sum()),
            "pf_after_haircut": after if math.isfinite(after) else None,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="Shadow inventory and native candle/funding directory")
    parser.add_argument("output", type=Path)
    parser.add_argument("--rules", type=Path, help="Registered JS experiment with an adjacent protocol.json")
    parser.add_argument("--protocol", type=Path, help="Registered alternate protocol for the same rules")
    args = parser.parse_args()
    if args.protocol and not args.rules:
        parser.error("--protocol requires --rules")
    protocol_file = args.protocol or (args.rules.with_name("protocol.json") if args.rules else None)
    protocol = json.loads(protocol_file.read_text()) if protocol_file else PROTOCOL
    end = datetime.fromisoformat(protocol["exam_end"])
    folds = walk_forward_folds(end, protocol["train_days"], protocol["test_days"], protocol["folds"])
    windows = [{key: round(value.timestamp() * MS_PER_SECOND) for key, value in asdict(fold).items()} for fold in folds]

    with TemporaryDirectory(prefix="bybit-structural-") as temp:
        params = Path(temp) / "windows.json"
        raw = Path(temp) / "simulations.json"
        params.write_text(json.dumps(windows))
        command = ["node", str(HERE / "evaluate.js"), str(args.work.resolve()), str(params), str(raw)]
        if args.rules:
            command.extend([str(args.rules.resolve()), str(protocol_file.resolve())])
        subprocess.run(command, check=True)
        simulations = json.loads(raw.read_text())
        result = evaluate(simulations, windows, Gates(), protocol)
        if args.rules:
            add_execution_summary(result, simulations, protocol["test_days"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")

    for row in result["results"]:
        oos = row["metrics"]["oos"]
        print(row["recipe"]["id"], oos["trades"], oos["profit_factor"], row["verdict"],
              "admission", row["admission"]["eligible"])


if __name__ == "__main__":
    main()
