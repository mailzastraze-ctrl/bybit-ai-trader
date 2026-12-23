"""Paired family-wide and selected-rule SPA calibration on serially dependent data."""
import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np

from intraday.stats import blocked_max_p, spa
from search3.grid import nw_rows

parser = argparse.ArgumentParser()
parser.add_argument("baseline", type=Path)
parser.add_argument("output", type=Path)
parser.add_argument("--first-seed", type=int, default=51830)
args = parser.parse_args()
module_spec = importlib.util.spec_from_file_location("before", args.baseline / "intraday/stats.py")
before = importlib.util.module_from_spec(module_spec)
module_spec.loader.exec_module(before)

results = {"null": [], "edge": []}
for seed in range(300):
    rng = np.random.default_rng(args.first_seed + seed)
    shocks = np.sqrt(0.5) * (rng.standard_normal((1, 252)) + rng.standard_normal((30, 252)))
    for j in range(1, 252):
        shocks[:, j] += 0.35 * shocks[:, j - 1]
    planted = shocks.copy()
    planted[0] += 0.30
    for label, returns in (("null", shocks), ("edge", planted)):
        chosen = int(np.argmax(nw_rows(returns)[0]))
        old = before.spa(returns, B=500, seed=seed, mean_block=8)
        new = spa(returns, B=500, seed=seed, mean_block=8, selected=chosen)
        results[label].append({"seed": seed, "winner": chosen, "before": old["p"],
                               "after_family": new["p"], "after_selected": new["p_selected"],
                               "after_blocks": blocked_max_p(returns, chosen)})

args.output.write_text(json.dumps(results, separators=(",", ":")) + "\n")
for label, rows in results.items():
    old = sum(r["before"] <= 0.05 for r in rows)
    new = sum(max(r["after_family"], r["after_selected"]) <= 0.05 for r in rows)
    full = sum(max(r["after_family"], r["after_selected"], r["after_blocks"]) <= 0.05 for r in rows)
    print(label, "old/selected/full", old, new, full, "of", len(rows))
