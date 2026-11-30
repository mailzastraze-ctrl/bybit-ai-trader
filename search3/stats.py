"""Statistics of «Поиск v3»: Newey–West t, stationary block bootstrap (p of a mean, interval of a ratio), Holm,
the minimum detectable effect, average-linkage clusters of coins, the G5 residual checks. Numpy only (the SPA,
the block length and the Deflated Sharpe come from the event lab, intraday/stats.py)."""

from __future__ import annotations

import math
import time
from statistics import NormalDist

import numpy as np

from intraday import stats as IS

ND = NormalDist()


def nw_lag(n: int) -> int:
    return max(1, int(math.floor(4 * (n / 100) ** (2 / 9))))


def nw(x: np.ndarray, lag: int | None = None) -> dict:
    """Mean, Newey–West (Bartlett) standard error and t of a daily series."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    if n < 10:
        return {"mean": float(x.mean()) if n else 0.0, "se": 0.0, "t": 0.0, "n": n}
    m = x.mean()
    e = x - m
    L = nw_lag(n) if lag is None else lag
    s = float(np.dot(e, e)) / n
    for k in range(1, min(L, n - 1) + 1):
        s += 2 * (1 - k / (L + 1)) * float(np.dot(e[k:], e[:-k])) / n
    se = math.sqrt(max(s, 0.0) / n)
    return {"mean": float(m), "se": se, "t": float(m / se) if se > 0 else 0.0, "n": n}


def p_one_sided(t: float) -> float:
    return float(1 - ND.cdf(t))


def boot_indices(n: int, B: int, seed: int, block: float | None = None, x: np.ndarray | None = None) -> np.ndarray:
    L = block or (IS.block_length(x) if x is not None else max(1.0, n ** (1 / 3)))
    return IS.stationary_indices(n, max(L, 1.0), B, np.random.default_rng(seed))


def boot_p(x: np.ndarray, B: int = 2000, seed: int = 5) -> float:
    """One-sided p of mean ≤ 0 by the stationary bootstrap of the centred series."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    if n < 10:
        return 1.0
    idx = boot_indices(n, B, seed, x=x)
    m = x.mean()
    bm = (x - m)[idx].mean(axis=1)
    return float((1 + np.sum(bm >= m)) / (B + 1))


def ratio_ci(num: np.ndarray, den: np.ndarray, B: int = 2000, seed: int = 7, q: float = 0.05) -> tuple[float, float, float]:
    """Σ num / Σ den with a stationary block bootstrap interval over the same days (bp per trade: net bp of trades
    closed that day / trades closed that day)."""
    num, den = np.asarray(num, dtype=float), np.asarray(den, dtype=float)
    tot = den.sum()
    if tot <= 0 or len(num) < 10:
        return (float(num.sum() / tot) if tot > 0 else 0.0, float("nan"), float("nan"))
    idx = boot_indices(len(num), B, seed, x=num)
    bn, bd = num[idx].sum(axis=1), den[idx].sum(axis=1)
    r = bn[bd > 0] / bd[bd > 0]
    return float(num.sum() / tot), float(np.quantile(r, q / 2)), float(np.quantile(r, 1 - q / 2))


def holm(p: dict[str, float], alpha: float = 0.05) -> dict[str, dict]:
    """Holm step-down: adjusted p and rejection per hypothesis."""
    keys = sorted(p, key=lambda k: p[k])
    m, out, run, stop = len(keys), {}, 0.0, False
    for i, k in enumerate(keys):
        adj = min(1.0, (m - i) * p[k])
        run = max(run, adj)
        rej = not stop and p[k] <= alpha / (m - i)
        stop = stop or not rej
        out[k] = {"p": p[k], "p_holm": run, "reject": rej}
    return out


def mde(se: float) -> float:
    return 2.84 * se


# ---------------------------------------------------------------------------- clusters
def average_linkage(dist: np.ndarray, k: int) -> np.ndarray:
    """Agglomerative clustering with average linkage on a full distance matrix → labels 0..k−1."""
    n = len(dist)
    if n <= k:
        return np.arange(n)
    D = dist.astype(float).copy()
    np.fill_diagonal(D, np.inf)
    size = np.ones(n)
    label = np.arange(n)
    alive = np.ones(n, dtype=bool)
    for _ in range(n - k):
        sub = np.where(alive[:, None] & alive[None, :], D, np.inf)
        i, j = np.unravel_index(int(np.argmin(sub)), sub.shape)
        if i > j:
            i, j = j, i
        D[i, :] = (D[i, :] * size[i] + D[j, :] * size[j]) / (size[i] + size[j])
        D[:, i] = D[i, :]
        D[i, i] = np.inf
        size[i] += size[j]
        alive[j] = False
        D[j, :] = np.inf
        D[:, j] = np.inf
        label[label == j] = i
    uniq = {v: t for t, v in enumerate(sorted(set(label.tolist())))}
    return np.array([uniq[v] for v in label])


def coin_clusters(closes: np.ndarray, days: tuple[int, int], k: int = 8, min_common: int = 120) -> np.ndarray:
    """closes: coins × days (NaN where none). Daily log returns on `days`; coins with < `min_common` days of returns
    get the extra label k ("new"); the rest: distance 1 − Pearson over common days, average linkage, k clusters."""
    a, b = days
    c = np.asarray(closes[:, a:b], dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.diff(np.log(c), axis=1)
    ok = np.isfinite(r)
    good = ok.sum(axis=1) >= min_common
    lab = np.full(len(c), k, dtype=int)
    idx = np.where(good)[0]
    if len(idx) < 2:
        lab[idx] = 0
        return lab
    R, M = np.where(ok[idx], r[idx], 0.0), ok[idx].astype(float)
    n = M @ M.T
    s1 = R @ M.T
    s2 = (R * R) @ M.T
    sxy = R @ R.T
    with np.errstate(divide="ignore", invalid="ignore"):
        mx, my = s1 / n, s1.T / n
        vx, vy = s2 / n - mx * mx, s2.T / n - my * my
        corr = (sxy / n - mx * my) / np.sqrt(vx * vy)
    corr = np.where((n >= min_common) & np.isfinite(corr), corr, 0.0)
    dist = 1 - corr
    np.fill_diagonal(dist, 0.0)
    lab[idx] = average_linkage(dist, min(k, len(idx)))
    return lab


def residuals(coin_net: np.ndarray, labels: np.ndarray, daily: np.ndarray, day_ms: list[int], scale: float = 1 / 80) -> dict:
    """P&L of one stage without the best cluster and without the best UTC month (coin_net: per coin net bp of notional
    on the stage; daily: the stage's daily P&L in bp of capital; scale: notional per position as a share of capital)."""
    tot = float(daily.sum())
    by_cl: dict[int, float] = {}
    for v, lab in zip(coin_net.tolist(), labels.tolist(), strict=True):
        by_cl[lab] = by_cl.get(lab, 0.0) + v
    best_cl = max(by_cl.items(), key=lambda kv: kv[1]) if by_cl else (None, 0.0)
    months: dict[str, float] = {}
    for v, t in zip(daily.tolist(), day_ms, strict=True):
        key = time.strftime("%Y-%m", time.gmtime(t / 1000))
        months[key] = months.get(key, 0.0) + v
    best_m = max(months.items(), key=lambda kv: kv[1]) if months else (None, 0.0)
    return {"total": round(tot, 3), "best_cluster": best_cl[0], "without_cluster": round(tot - max(best_cl[1], 0.0) * scale, 3),
            "best_month": best_m[0], "without_month": round(tot - max(best_m[1], 0.0), 3)}
