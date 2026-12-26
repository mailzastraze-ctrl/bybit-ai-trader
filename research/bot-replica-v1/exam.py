"""Run the existing gates on the frozen sleeves and portfolios, without parameter selection."""

import argparse
import json
from dataclasses import asdict
from functools import partial
from pathlib import Path
from statistics import mean, variance

import numpy as np
import pandas as pd
from engine import Replay
from panel import Panel, perp, time_index
from paper import profiles
from rules import make_rules
from run import WINDOWS, adaptive_weights, closed_episodes, daily_series, summarize
from spec import BOT_SLEEVES, CAPITAL, COSTS, END

from aitrader import evidence
from aitrader.research import metrics
from aitrader.research.validation import evaluate_gates, walk_forward_efficiency, walk_forward_folds
from aitrader.settings import Gates
from intraday.stats import spa, stationary_indices
from patternlab.engine.research_stats import pbo

PERIODS = (0.8, 1.0, 1.2)
BASE = COSTS["base"]
STRESS = tuple(2 * value for value in BASE)
FOLDS = walk_forward_folds(time_index(END), train_days=180, holdout_days=360, folds=4)
SEED = 20261226
SAMPLES = 2000


def simulate(panel, name, config, adaptive, start, end, cost=BASE):
    rules, weights, cap, brake = config
    adaptive = adaptive if name == "idealalpha" else None
    return Replay(panel, rules, weights, cap, cost, adaptive=adaptive, brake=brake,
                  max_position=0.35 if adaptive is not None else None).run(start, end)


def replay_profiles(panel, scale):
    rules = make_rules(panel, scale)
    accounts = profiles(rules)
    standalone = {
        name: {
            window: simulate(panel, f"sleeve/{name}", accounts[f"sleeve/{name}"], None,
                             time_index(start), time_index(end))
            for window, (start, end) in WINDOWS.items()
        }
        for name in BOT_SLEEVES["idealalpha"]
    }
    return accounts, adaptive_weights(panel, standalone)


def measure(book, rules, cost=BASE):
    result = summarize(book, rules, cost[0])
    result.update(total_return=float(result["total_return"]), annual_return=float(result["cagr"]),
                  max_drawdown=result["max_dd"],
                  profit_factor=result["pf"] if result["pf"] is not None else 99.0 if result["trades"] else 0.0)
    return result


def dependence(returns, roster):
    index = pd.date_range(time_index(roster["start"]) + pd.Timedelta(days=1),
                          periods=len(roster["returns"]), freq="D")
    comparison = pd.Series(roster["returns"], index=index)
    aligned = pd.concat([returns, comparison], axis=1, join="inner")
    rho = aligned.iloc[:, 0].corr(aligned.iloc[:, 1]) if len(aligned) >= 90 else np.nan
    return {"correlation": float(rho) if np.isfinite(rho) else None, "days": len(aligned)}


def admission(verdict, checks, stats, overfit, correlation, stress):
    failures = [key for key, row in checks.items() if not row["pass"] and key != "clean_oos"]
    near = len(failures) == 1 and failures[0] not in ("stress_pf", "max_drawdown")
    if near:
        row = checks[failures[0]]
        near = row["threshold"] > 0 and row["value"] >= 0.9 * row["threshold"]
    eligible = (verdict in ("validated", "exploratory") and (not failures or near)
                and overfit is not None and overfit <= 0.5
                and correlation is not None and abs(correlation) <= 0.35
                and stress["total_return"] > 0 and stats["missing_quotes"] == 0)
    return {"eligible": eligible, "failed": failures, "near": near}


def collect(panel):
    first, end = FOLDS[0].test_start, FOLDS[-1].test_end
    baseline, daily, training_sharpes, robustness = {}, {}, [], {}
    for scale in PERIODS:
        plans, adaptive = replay_profiles(panel, scale)
        for name, config in plans.items():
            replay = partial(simulate, panel, name, config, adaptive)
            rules = config[0]
            book = replay(first, end)
            returns, _ = daily_series(book)
            if len(returns) != 360 or not np.isfinite(returns).all():
                raise ValueError(f"Incomplete examination calendar for {name}")
            daily[(name, scale)] = returns
            first_train = replay(FOLDS[0].train_start, FOLDS[0].train_end)
            training_sharpes.append(metrics.sharpe(daily_series(first_train)[0], periods=1))
            last_fold = replay(FOLDS[-1].test_start, FOLDS[-1].test_end)
            robustness[(name, scale)] = measure(last_fold, rules)["total_return"]
            if scale == 1:
                stress = replay(first, end, STRESS)
                fold_rows = []
                for i, fold in enumerate(FOLDS):
                    train = first_train if i == 0 else replay(fold.train_start, fold.train_end)
                    test = last_fold if i == len(FOLDS) - 1 else replay(fold.test_start, fold.test_end)
                    fold_rows.append({"train": measure(train, rules), "test": measure(test, rules)})
                baseline[name] = (measure(book, rules), measure(stress, rules, STRESS), fold_rows,
                                  closed_episodes(book["trades"], rules))
            print(f"{name} period={scale:.1f} complete", flush=True)

    return baseline, daily, training_sharpes, robustness


def grade(panel, roster, replays):
    first, end = FOLDS[0].test_start, FOLDS[-1].test_end
    baseline, daily, training_sharpes, robustness = replays
    cohort = pd.DataFrame(daily).T.drop_duplicates().T
    market = panel.d_close[perp("BTCUSDT")].pct_change(fill_method=None)
    sharpe_variance = variance(training_sharpes)
    trials = len(training_sharpes)
    gates = Gates()
    rng = np.random.default_rng(SEED)
    samples = stationary_indices(360, mean_block=10, B=SAMPLES, rng=rng)
    results = {}
    for name, (base, stress, folds, trades) in baseline.items():
        ret = daily[(name, 1.0)]
        sr = metrics.sharpe(ret, periods=1)
        dsr = psr = 0.0
        if ret.nunique() > 1:
            skew, kurt = float(ret.skew()), float(ret.kurt() + 3)
            dsr = metrics.deflated_sharpe(sr, len(ret), trials, sharpe_variance, skew, kurt)
            psr = metrics.probabilistic_sharpe(sr, 0, len(ret), skew, kurt)
        mc = metrics.monte_carlo(trades, CAPITAL, SAMPLES, SEED)
        block_profit = float((np.log1p(ret.to_numpy())[samples].sum(axis=1) > 0).mean())
        mc.update(trade_prob_profit=mc["prob_profit"], block_prob_profit=block_profit,
                  prob_profit=min(mc["prob_profit"], block_profit))
        alpha = evidence.alpha_beta(ret, market, min_days=30)
        neighbors = {str(p): robustness[(name, p)] for p in PERIODS if p != 1.0}
        statistics = {
            "oos": base, "stress": stress,
            "wfe": walk_forward_efficiency(mean(f["train"]["annual_return"] for f in folds), base["annual_return"]),
            "robust_frac": mean(v > 0 for v in neighbors.values()), "mc": mc, "dsr": dsr,
            "fold_pos": mean(f["test"]["total_return"] > 0 for f in folds), "clean_oos": False,
            "alpha": alpha["alpha"], "alpha_t": alpha["alpha_t"],
        }
        verdict, checks = evaluate_gates(gates, statistics)
        local = np.asarray([daily[(name, p)] for p in PERIODS]).T
        try:
            overfit, splits = pbo(local, blocks=10)
        except ValueError:
            overfit, splits = None, 0
        selected = np.flatnonzero((cohort.to_numpy() == ret.to_numpy()[:, None]).all(axis=0))[0]
        spa_result = spa(cohort.to_numpy().T, B=SAMPLES, seed=SEED, selected=int(selected))
        corr = dependence(ret, roster)
        results[name] = {"verdict": verdict, "gates": checks, "metrics": statistics, "psr": psr,
                         "spa": spa_result, "pbo": overfit, "cscv_splits": splits, "roster": corr,
                         "folds": folds, "perturbations": neighbors,
                         "admission": admission(verdict, checks, base, overfit, corr["correlation"], stress)}
    return {"test_start": first.isoformat(), "test_end": end.isoformat(), "trials": trials,
            "unique_spa_returns": cohort.shape[1], "train_sharpe_variance": sharpe_variance,
            "thresholds": asdict(gates), "cost_base": BASE, "cost_stress": STRESS,
            "roster_native_run": roster["native_run"], "results": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("roster", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    panel = Panel(args.data)
    if any(row["error"] or row["missing_internal_bars"] for row in panel.coverage["instruments"]):
        raise SystemExit("Examination requires complete native inputs")
    result = grade(panel, json.loads(args.roster.read_text()), collect(panel))
    args.output.write_text(json.dumps(result, allow_nan=False, separators=(",", ":")) + "\n")
