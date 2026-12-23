"""Statistics of the event lab: day-clustered t, Hansen SPA with the stationary bootstrap and the
Politis–White block length (Patton–Politis–White correction), Deflated Sharpe, empirical Bayes.
Numpy + stdlib only."""

from __future__ import annotations

import math
from statistics import NormalDist

import numpy as np

ND = NormalDist()
EULER = 0.5772156649015329


def daily(net_bp: np.ndarray, t: np.ndarray, rows: tuple[int, int]) -> np.ndarray:
    """Net bp summed per UTC day of the signal, every day of the period (days without trades = 0):
    one market shock that hits 50 coins at once counts as one day, not 50 observations."""
    a, b = rows
    D = max(1, -(-(b - a) // 24))
    out = np.zeros(D)
    np.add.at(out, (t - a) // 24, net_bp)
    return out


def t_day(d: np.ndarray) -> float:
    if len(d) < 3:
        return 0.0
    sd = d.std(ddof=1)
    return float(d.mean() / sd * math.sqrt(len(d))) if sd > 0 else 0.0


def sharpe(d: np.ndarray) -> float:
    sd = d.std(ddof=1) if len(d) > 2 else 0.0
    return float(d.mean() / sd) if sd > 0 else 0.0


# --------------------------------------------------------------------------- block length
def block_length(x: np.ndarray) -> float:
    """Politis & White (2004) optimal mean block length for the stationary bootstrap, with the
    Patton, Politis & White (2009) correction (D_SB = 2 g(0)²)."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    if n < 10 or x.std() == 0:
        return 1.0
    x = x - x.mean()
    kn = max(5, int(math.ceil(math.sqrt(math.log10(n)))))
    mmax = int(math.ceil(math.sqrt(n))) + kn
    mmax = min(mmax, n - 1)
    acov = np.array([np.dot(x[: n - k], x[k:]) / n for k in range(mmax + 1)])
    rho = acov / acov[0]
    crit = 2.0 * math.sqrt(math.log10(n) / n)
    mhat = mmax
    for m in range(1, mmax - kn + 1):
        if np.all(np.abs(rho[m: m + kn]) < crit):
            mhat = m - 1 if m > 1 else 1
            break
    M = min(2 * max(mhat, 1), mmax)
    k = np.arange(-M, M + 1)
    lam = np.clip(2 * (1 - np.abs(k / M)), 0, 1)
    R = acov[np.abs(k)]
    G = float(np.sum(lam * np.abs(k) * R))
    g = float(np.sum(lam * R))
    if g <= 0 or G == 0:
        return 1.0
    b = (2 * G * G / (2 * g * g)) ** (1 / 3) * n ** (1 / 3)
    return float(min(max(b, 1.0), 3 * math.sqrt(n), n / 3))


def stationary_indices(n: int, mean_block: float, B: int, rng: np.random.Generator) -> np.ndarray:
    """B × n index matrix of the Politis–Romano stationary bootstrap (circular)."""
    q = 1.0 / max(mean_block, 1.0)
    idx = np.empty((B, n), dtype=np.int64)
    idx[:, 0] = rng.integers(0, n, B)
    new = rng.random((B, n)) < q
    jump = rng.integers(0, n, (B, n))
    for i in range(1, n):
        idx[:, i] = np.where(new[:, i], jump[:, i], (idx[:, i - 1] + 1) % n)
    return idx


def spa(d: np.ndarray, B: int = 1000, seed: int = 11, mean_block: float | None = None, selected: int | None = None) -> dict:
    """Hansen (2005) SPA, consistent version: H0 = no configuration beats doing nothing.
    `d` is K × n (daily net returns of every configuration that took part in the selection)."""
    d = np.atleast_2d(np.asarray(d, dtype=float))
    K, n = d.shape
    if K == 0 or n < 10 or not np.isfinite(d).all():
        return {"p": 1.0, "p_c": 1.0, "p_u": 1.0, "stat": 0.0, "block": 0.0}
    L = mean_block or float(np.median([block_length(row) for row in d]))
    rng = np.random.default_rng(seed)
    idx = stationary_indices(n, L, B, rng)
    dbar = d.mean(axis=1)
    counts = np.zeros((B, n))
    np.add.at(counts, (np.repeat(np.arange(B), n), idx.ravel()), 1.0)
    boot = d @ counts.T / n                           # K × B bootstrap means
    zs = math.sqrt(n) * (boot - dbar[:, None])
    omega = zs.std(axis=1)
    omega[omega <= 0] = np.inf
    observed = math.sqrt(n) * dbar / omega
    stat = max(0.0, float(np.max(observed)))
    thr = -math.sqrt(2 * math.log(math.log(n)))
    g = np.where(math.sqrt(n) * dbar / omega <= thr, dbar, 0.0)
    tb = np.maximum(0.0, np.max((zs + math.sqrt(n) * g[:, None]) / omega[:, None], axis=0))
    tu = np.maximum(0.0, np.max(zs / omega[:, None], axis=0))   # no recentring (Hansen's SPA_u)
    # the gate uses the conservative p (SPA_c is slightly oversized in finite samples when many
    # configurations sit exactly at zero)
    pc = (1 + int(np.count_nonzero(tb >= stat))) / (B + 1)
    pu = (1 + int(np.count_nonzero(tu >= stat))) / (B + 1)
    result = {"p": max(pc, pu), "p_c": pc, "p_u": pu, "stat": stat, "block": L}
    if selected is not None:
        result["p_selected"] = (1 + int(np.count_nonzero(tu >= observed[selected]))) / (B + 1)
    return result


def blocked_max_p(d: np.ndarray, selected: int, blocks: int = 10, gap: int = 5) -> float:
    """Joint sign-flip sensitivity check on equal, separated blocks of daily P&L.

    Exact over all block sign assignments under independent, centrally symmetric
    block vectors. Dependence within a block and across candidates is retained.
    """
    d = np.asarray(d, dtype=float)
    width = d.shape[1] // blocks
    if width - gap < 5 or not np.isfinite(d).all():
        return 1.0
    means = d[:, :blocks * width].reshape(d.shape[0], blocks, width)[:, :, :width - gap].mean(axis=2)
    scale = np.linalg.norm(means, axis=1)
    if scale[selected] == 0:
        return 1.0
    standardized = np.divide(means, scale[:, None], out=np.zeros_like(means), where=scale[:, None] > 0)
    signs = 1 - 2 * ((np.arange(1 << blocks)[:, None] >> np.arange(blocks)) & 1)
    statistics = standardized @ signs.T
    return float(np.mean(statistics.max(axis=0) >= statistics[selected, 0] - 1e-12))


# --------------------------------------------------------------------------- deflated Sharpe
def dsr(d: np.ndarray, n_trials: int, sr_var: float, sr0: float | None = None, sr_mean: float = 0.0) -> float:
    """Bailey & López de Prado (2014): the probability that the true Sharpe is above the expected
    maximum Sharpe of `n_trials` unskilled trials (their Sharpes ~ N(`sr_mean`, `sr_var`); after costs
    an unskilled trial's mean Sharpe is below zero), or above a given benchmark `sr0` (e.g. the mean
    best Sharpe of the whole search on null markets)."""
    d = np.asarray(d, dtype=float)
    T = len(d)
    sr = sharpe(d)
    if T < 10 or n_trials < 1:
        return 0.0
    m, s = d.mean(), d.std()
    g3 = float(np.mean((d - m) ** 3) / s ** 3) if s > 0 else 0.0
    g4 = float(np.mean((d - m) ** 4) / s ** 4) if s > 0 else 3.0
    N = max(n_trials, 2)
    if sr0 is None:
        sr0 = sr_mean + math.sqrt(max(sr_var, 0.0)) * ((1 - EULER) * ND.inv_cdf(1 - 1 / N) + EULER * ND.inv_cdf(1 - 1 / (N * math.e)))
    den = 1 - g3 * sr + (g4 - 1) / 4 * sr * sr
    if den <= 0:
        return 0.0
    return float(ND.cdf((sr - sr0) * math.sqrt(T - 1) / math.sqrt(den)))


# --------------------------------------------------------------------------- empirical Bayes
def shrink(y: np.ndarray, s2: np.ndarray) -> tuple[np.ndarray, float, float]:
    """Normal–normal empirical Bayes: θ_i ~ N(μ, τ²), y_i | θ_i ~ N(θ_i, s_i²); method of moments."""
    y, s2 = np.asarray(y, dtype=float), np.asarray(s2, dtype=float)
    if len(y) == 0:
        return y, 0.0, 0.0
    w0 = 1 / np.maximum(s2, 1e-12)
    mu = float(np.sum(w0 * y) / np.sum(w0))
    tau2 = max(0.0, float(np.var(y, ddof=1) - np.mean(s2))) if len(y) > 1 else 0.0
    w = tau2 / (tau2 + s2)
    return w * y + (1 - w) * mu, mu, tau2
