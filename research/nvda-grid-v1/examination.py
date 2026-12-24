"""Statistical exams shared with Autolab and the intraday lab."""

import json
import math
import subprocess
from itertools import combinations
from pathlib import Path

import numpy as np

from intraday.stats import spa

ROOT = Path(__file__).resolve().parents[2]


def selected_on(stress, indices, variants):
    totals = {k: math.fsum(stress[k][indices]) for k in variants}
    best = max(totals, key=totals.get)
    return best if totals[best] > 0 else "cash"


def fold_record(dates, ret, stress, train, val, participants):
    candidate = selected_on(stress, train, participants)
    return {
        "training_sessions": int(len(train)),
        "tested_sessions": [dates[i] for i in val],
        "selected": candidate,
        "selected_validation": math.expm1(math.fsum(ret[candidate][val])),
        "selected_stress_validation": math.expm1(math.fsum(stress[candidate][val])),
        "variants_stress": {k: math.expm1(math.fsum(stress[k][val])) for k in participants},
    }


def cross_validation(dates, ret, stress, protocol):
    cfg = protocol["exams"]
    n = len(dates)
    participants = tuple(protocol["variants"])
    wf, cpcv = [], []
    train_n, val_n, embargo = (cfg["walk_forward"][k] for k in ("train_sessions", "test_sessions", "embargo_sessions"))
    for start in range(train_n + embargo, n - val_n + 1, val_n):
        train = np.arange(start - embargo - train_n, start - embargo)
        val = np.arange(start, start + val_n)
        wf.append(fold_record(dates, ret, stress, train, val, participants))

    k, ntest, embargo = (cfg["cpcv"][key] for key in ("groups", "test_groups", "embargo_sessions"))
    blocks = np.array_split(np.arange(n), k)
    if all(len(block) >= 5 for block in blocks):
        for test in combinations(range(k), ntest):
            validation = np.concatenate([blocks[i] for i in test])
            allowed = np.ones(n, dtype=bool)
            for i in test:
                left, right = blocks[i][0], blocks[i][-1]
                allowed[max(0, left - embargo):right + embargo + 1] = False
            train = np.flatnonzero(allowed)
            cpcv.append({"test_blocks": list(test), **fold_record(dates, ret, stress, train, validation, participants)})
    return {"walk_forward": wf, "cpcv": cpcv}


def autolab(dense, session_ordinals, protocol):
    """Use Autolab's existing implementations on the common trading-session axis."""
    keys = list(dense)
    req = protocol["exams"]["monte_carlo"]
    js = """
const fs = require('node:fs');
const lib = require(process.argv[1]);
const {keys, samples, ordinals, draws, seed, block, thresholds} = JSON.parse(fs.readFileSync(0, 'utf8'));
const xs = samples.map(x => lib.dsr(x, 1, 0).sr);
const mean = xs.reduce((sum,x) => sum + x, 0) / xs.length;
const variance = xs.reduce((sum,x) => sum + (x - mean)**2, 0) / (xs.length - 1);
const stats = {};
for (let i = 0; i < keys.length; i++) {
  const x = samples[i];
  const informed = x.some(v => v !== x[0]);
  const paths = x.map(v => 100 * Math.expm1(v));
  stats[keys[i]] = {
    psr: informed ? lib.dsr(x, 1, 0).dsr : null,
    dsr: informed ? lib.dsr(x, keys.length, variance) : null,
    boot: lib.bootCI(x, {B:draws, block, seed}),
    monte_carlo: Object.fromEntries(thresholds.map(ddLimit => [
      ddLimit, lib.ruin(paths, {perYear:252, paths:draws, seed, block, ddLimit})
    ]))
  };
}
const pbo = lib.alignedPbo(samples.map(x => ({_tvDays:ordinals, _tv:x})));
console.log(JSON.stringify({trials:keys.length, variance, pbo, variants:stats}));
"""
    args = {
        "keys": keys, "samples": [dense[k].tolist() for k in keys], "ordinals": session_ordinals, "draws": req["draws"],
        "seed": req["seed"], "block": req["block_sessions"], "thresholds": req["thresholds"],
    }
    result = subprocess.run(
        ["node", "-e", js, str(ROOT / "screener/auto/stats.js")],
        input=json.dumps(args), text=True, capture_output=True, check=True,
    )
    return json.loads(result.stdout)


def superiority(base, stress, protocol):
    cfg = protocol["exams"]["spa"]
    group_matrices = {
        "base_vs_cash": base,
        "stress_vs_cash": stress,
        "paired_stress": {
            "grid_minus_single": stress["grid"] - stress["single"],
            "boost_minus_grid": stress["boost"] - stress["grid"],
            "bounded_martingale_minus_grid": stress["bounded_martingale"] - stress["grid"],
        },
    }
    result = {}
    for group, series in group_matrices.items():
        labels = list(series)
        matrix = np.array(list(series.values()))
        selected = labels if group == "paired_stress" else list(protocol["variants"])
        result[group] = {}
        for block in cfg["block_lengths"]:
            opts = {"B": cfg["draws"], "seed": cfg["seed"], "mean_block": block}
            result[group][str(block)] = {name: spa(matrix, **opts, selected=labels.index(name)) for name in selected}
    return result


def pass_pf(result, threshold):
    return result.get("pf_infinite", False) or (result["pf"] is not None and result["pf"] >= threshold)


def gates(protocol, repo_protocol, trial_stats, reports, logs, nulls, missing, cross, superiority_results):
    rungs = repo_protocol["rungs"]
    extra = protocol["exams"]["additional_gate"]
    pbo = trial_stats["pbo"]["pbo"]
    results = {}
    for name in protocol["variants"]:
        report = reports[name]
        train = report["T"]["base"]
        val = report["V"]["base"]
        stable = [math.fsum(r) > 0 for k, r in logs.items() if k.startswith(f"{name}@")]
        statistic = trial_stats["variants"][name]["dsr"]
        stress_val = report["V"]["stress"]["return"]
        r1 = {
            "T_min_trades": train["trades"] >= rungs["R1"]["trades"],
            "T_positive": 100 * train["return"] > rungs["R1"]["net_gt"],
            "T_pf": pass_pf(train, rungs["R1"]["pf"]),
            "T_drawdown": 100 * train["drawdown"] <= rungs["R1"]["dd"],
            "T_blocks": sum(x > 0 for x in report["T"]["base_training_thirds"]) >= rungs["R1"]["blocks_positive"],
        }
        # The Autolab's own synthetic null and independent H remain separate from this diagnostic.
        r2 = {
            "V_min_trades": val["trades"] >= rungs["R2"]["trades"],
            "V_positive": 100 * val["return"] > rungs["R2"]["net_gt"],
            "V_pf": pass_pf(val, rungs["R2"]["pf"]),
            "TV_stress_positive": 100 * math.expm1(math.fsum(logs[name])) > rungs["R2"]["stress_net_gt"],
            "neighbors": bool(stable) and sum(stable) / len(stable) >= rungs["R2"]["neighbors_positive_share"],
            "dsr": statistic is not None and statistic["dsr"] >= rungs["R2"]["dsr_tv"],
            "pbo": pbo is not None and pbo <= rungs["R2"]["pbo_max"],
            "sector_null": nulls[name]["p_one_sided"] <= rungs["R2"]["null_tv"]["p_max"],
        }
        supplemental = {
            "complete_data": not missing,
            "100_closed_TV": train["trades"] + val["trades"] >= extra["min_total_closed_cycles"],
            "V_pf": pass_pf(val, extra["min_validation_trade_pf"]),
            "V_drawdown": val["drawdown"] <= extra["max_validation_drawdown"],
            "V_stress": stress_val > extra["validation_stress_log_gt"],
            "V_stress_beats_single": name == "single" or stress_val > reports["single"]["V"]["stress"]["return"],
            "V_spa_cash_p_0.05": all(
                length[name]["p_selected"] <= 0.05 for length in superiority_results["stress_vs_cash"].values()
            ),
            "WFO_majority_positive": sum(f["variants_stress"][name] > 0 for f in cross["walk_forward"]) > len(cross["walk_forward"]) / 2,
            "CPCV_majority_positive": sum(f["variants_stress"][name] > 0 for f in cross["cpcv"]) > len(cross["cpcv"]) / 2,
            "independent_H": False,
        }
        r0 = report["T"]["base_last_third"]
        results[name] = {
            "R0": r0["trades"] >= rungs["R0"]["trades"] and 100 * r0["return"] > rungs["R0"]["net_gt"] and pass_pf(r0, rungs["R0"]["pf"]),
            "R1": all(r1.values()), "R1_checks": r1, "R2_analog": all(r2.values()), "R2_checks": r2,
            "supplemental": supplemental, "admitted": False,
        }
    return results
