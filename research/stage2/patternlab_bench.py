"""Use Patternlab's batch simulator and its frequency/PF discovery tier."""
import hashlib
import json
import random
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

root, data, output = map(Path, sys.argv[1:])
sys.path.insert(0, str(root / "patternlab/engine"))

from discovery import assess, evaluate_all
from engine import config_key, features
from search_space import Explorer, feature_group, seeds
import search_space
from settings import liq_threshold, slippage_atr_mult


def scan(case):
    rows = np.fromfile(data / (case["key"] + ".f64"), dtype="<f8").reshape(-1, 4, 7)
    a = np.column_stack((rows[:, 0, 1], rows[:, :, 2].max(1), rows[:, :, 3].min(1),
                         rows[:, -1, 4], rows[:, :, 5].sum(1)))
    bounds = np.array([0, 6_000, 8_608, 11_216, len(a)])
    months = np.diff(bounds) / (24 * 30.44)
    funding = np.zeros(len(a))
    started = time.perf_counter()
    names, X, Q, atr = features(a, bounds[1])
    allowed = np.flatnonzero(np.isfinite(Q[:, :11]).all(axis=1)).tolist()
    pool = SimpleNamespace(names=names, allowed=allowed)
    plan = {}
    original = iter(seeds(pool))
    tail = iter(search_space.tail_seeds(pool)) if hasattr(search_space, "tail_seeds") else iter(())
    explorer = Explorer(names, allowed, [])
    rng = random.Random(case["seed"])
    for target in (128, 64):
        end = len(plan) + target
        quota = target // 2
        chosen = []
        for _ in range(quota // 4):
            recipe = next(tail, None)
            if recipe is not None:
                chosen.append(recipe)
        chosen.extend(next(original) for _ in range(quota - len(chosen)))
        plan.update((config_key(c), c) for c in chosen)
        while len(plan) < end:
            recipe = explorer.propose(rng)
            plan[config_key(recipe)] = recipe
    C = np.asarray(list(plan.values()), dtype=np.int64)
    digest = hashlib.sha256()
    found = []
    groups = {tuple(sorted(feature_group(names[c[2 + 3 * j]]) for j in range(c[1]))) for c in C}
    for start in range(0, len(C), 128):
        metrics = evaluate_all(a, X, Q, atr, funding, C[start:start + 128], bounds, .00055,
                               slippage_atr_mult, liq_threshold)
        digest.update(C[start:start + 128].astype("<i8", copy=False).tobytes())
        digest.update(metrics.astype("<f8", copy=False).tobytes())
        for c, m in zip(C[start:start + 128], metrics, strict=True):
            result = assess(m, months, 15, 1.2)
            if result and result[1]:
                freq, _, pf, _, growth, trades, *_ = result[2]["summary"]
                found.append(dict(id=config_key(c), pf=pf, trades=trades, growth=growth, freq=freq))
    return dict(key=case["key"], tested=len(C), families=len(groups), discoveries=found,
                digest=digest.hexdigest(), ms=1000 * (time.perf_counter() - started))


cases = json.loads((data / "cases.json").read_text())
scan(cases[0])
output.write_text(json.dumps([scan(c) for c in cases]) + "\n")
