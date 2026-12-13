"""Parity and speed of the fast kernel against the engine's own simulate_batch (exact equality of every metric).

Run in the lab before each search (real numba) and by tests/test_patternlab.py (a pure-Python numba stand-in when
numba is not installed). Exit code 1 if any metric differs.
"""
import json
import os
import random
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("BPE_DATA_DIR", tempfile.mkdtemp(prefix="bpe-"))
sys.path[:0] = [str(HERE / "engine"), str(HERE)]

import numpy as np  # noqa: E402

import discovery  # noqa: E402
import engine  # noqa: E402
import fastsim  # noqa: E402
from search_space import SEARCH_HORIZONS, Explorer  # noqa: E402


def main(rules=200, bars=1400, seed=1):
    rng = np.random.default_rng(seed)
    c = np.cumprod(1 + rng.normal(0, .01, bars)) * 100
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) * (1 + abs(rng.normal(0, .004, bars)))
    lo = np.minimum(o, c) * (1 - abs(rng.normal(0, .004, bars)))
    a = np.ascontiguousarray(np.column_stack([o, h, lo, c, rng.uniform(1, 2, bars)]))
    train, lock = int(bars * .6), int(bars * .8)
    names, X, Q, atr = engine.features(a, train)
    X = np.array(X)
    X[3, 500:520] = np.nan  # missing values inside the series
    funding = np.where(np.arange(bars) % 8 == 0, rng.normal(0, 1e-4, bars), 0.)
    bounds = np.array([200, train, train + (lock - train) // 3, train + 2 * (lock - train) // 3, lock], np.int64)
    cost = .00085
    explorer = Explorer(names, [i for i in range(len(names)) if np.isfinite(Q[i, 0])], [])
    pyr = random.Random(seed)
    C = np.array([explorer.propose(pyr) for _ in range(rules)], np.int64)
    hz = np.unique(np.r_[SEARCH_HORIZONS, C[:, 11]]).astype(np.int64)
    base = discovery.directional_baselines(a, hz, bounds, cost)
    args = (a, X, Q, atr, funding, C, bounds, cost, .2, .009, base)
    discovery.simulate_batch(*args[:5], C[:2], *args[6:])  # compile both before timing
    fastsim.simulate_batch(*args[:5], C[:2], *args[6:])
    t0 = time.perf_counter()
    m0 = discovery.simulate_batch(*args)
    t1 = time.perf_counter()
    m1 = fastsim.simulate_batch(*args)
    t2 = time.perf_counter()
    same = bool(np.array_equal(m0, m1, equal_nan=True))
    out = {"rules": rules, "trades": int(m0[:, :, 0].sum()), "identical": same, "engine_s": round(t1 - t0, 4),
           "fast_s": round(t2 - t1, 4), "speedup": round((t1 - t0) / max(t2 - t1, 1e-9), 2)}
    print(json.dumps(out))
    return out


if __name__ == "__main__":
    res = main(*(int(x) for x in sys.argv[1:]))
    sys.exit(0 if res["identical"] and res["trades"] > 0 else 1)
