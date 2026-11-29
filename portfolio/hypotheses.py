"""Pre-registered portfolio hypotheses: panel → target weights (patch 29.11.2026).

Each construction maps the daily panel to raw weights with Σ|w| = 1 on every day it holds a book,
using information up to the decision day only. `targets()` then scales the raw book to its yearly
volatility target (never above 1x). Parameters live in `research/portfolio/hypotheses/*.json`,
fixed at registration and taken from the literature, not fitted to this data:

  tsmom_portfolio  H1p  sign of the 7/30/90-day trend, inverse-volatility weights, directional
  xs_momentum      H4   rank of the 7/14/28-day return (skipping the last day), long the top
                        quintile, short the bottom one, inverse volatility, dollar-neutral
  funding_carry    H5   7-day mean funding: short the top quintile (longs pay them), long the
                        bottom one (shorts pay them), inverse volatility, dollar-neutral
  alt_drift        H8   long BTC, short an inverse-volatility basket of the other coins except
                        ETH, dollar-neutral: do altcoins drift down against BTC?

The universe on each day is point-in-time: listed for at least `min_days` and among the `top`
coins by median quote turnover over the last `liq_days` days.
"""

from __future__ import annotations

import warnings

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from portfolio.engine import daily_returns, vol_target

BTC = "BTC/USDT:USDT"
ETH = "ETH/USDT:USDT"


# ------------------------------------------------------------------ helpers
def shift(a: np.ndarray, k: int) -> np.ndarray:
    """Rows moved down by k (row t holds row t-k), NaN on top."""
    out = np.full_like(a, np.nan, dtype=float)
    if k < a.shape[0]:
        out[k:] = a[:a.shape[0] - k]
    return out


def _windows(a: np.ndarray, window: int) -> np.ndarray:
    pad = np.full((window - 1, a.shape[1]), np.nan)
    return sliding_window_view(np.vstack([pad, a]), window, axis=0)   # T×N×window, ends at row t


def rolling_nanmedian(a: np.ndarray, window: int, min_obs: int) -> np.ndarray:
    w = _windows(np.asarray(a, dtype=float), window)
    n = np.sum(np.isfinite(w), axis=2)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        m = np.nanmedian(w, axis=2)
    m[n < min_obs] = np.nan
    return m


def rolling_nanstd(a: np.ndarray, window: int, min_obs: int) -> np.ndarray:
    w = _windows(np.asarray(a, dtype=float), window)
    n = np.sum(np.isfinite(w), axis=2)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        s = np.nanstd(w, axis=2, ddof=1)
    s[n < min_obs] = np.nan
    return s


def rolling_nanmean(a: np.ndarray, window: int, min_obs: int) -> np.ndarray:
    w = _windows(np.asarray(a, dtype=float), window)
    n = np.sum(np.isfinite(w), axis=2)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        m = np.nanmean(w, axis=2)
    m[n < min_obs] = np.nan
    return m


def nan_returns(close: np.ndarray) -> np.ndarray:
    c = np.asarray(close, dtype=float)
    r = np.full_like(c, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        r[1:] = c[1:] / c[:-1] - 1.0
    r[~np.isfinite(r)] = np.nan
    return r


def eligible(panel: dict, top: int = 50, min_days: int = 90, liq_days: int = 30) -> np.ndarray:
    """T×N: the coin has today's close, has traded at least `min_days` days and is among the `top`
    by median quote turnover over the last `liq_days` days (all known at today's close)."""
    close = panel["close"]
    have = np.isfinite(close)
    listed = np.cumsum(have, axis=0)
    liq = rolling_nanmedian(panel["qvol"], liq_days, max(1, int(liq_days * 2 / 3)))
    cand = have & (listed >= min_days) & np.isfinite(liq)
    out = np.zeros_like(cand)
    for t in range(close.shape[0]):
        idx = np.flatnonzero(cand[t])
        if len(idx) == 0:
            continue
        best = idx[np.argsort(-liq[t, idx], kind="stable")[:top]]
        out[t, best] = True
    return out


def _legs(score: np.ndarray, vol: np.ndarray, ok: np.ndarray, quantile: float, min_names: int) -> np.ndarray:
    """Long the top quantile, short the bottom one, inverse-volatility weights, each leg 0.5."""
    T, N = score.shape
    raw = np.zeros((T, N))
    for t in range(T):
        idx = np.flatnonzero(ok[t] & np.isfinite(score[t]) & np.isfinite(vol[t]) & (vol[t] > 0))
        if len(idx) < min_names:
            continue
        k = max(1, int(np.floor(len(idx) * quantile)))
        order = idx[np.argsort(score[t, idx], kind="stable")]
        lo, hi = order[:k], order[-k:]
        for leg, sign in ((hi, 1.0), (lo, -1.0)):
            iv = 1.0 / vol[t, leg]
            raw[t, leg] = sign * 0.5 * iv / iv.sum()
    return raw


def _normalise(raw: np.ndarray) -> np.ndarray:
    g = np.abs(raw).sum(axis=1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.where(g > 0, raw / g, 0.0)
    return out


# ------------------------------------------------------------------ constructions
def tsmom_portfolio(panel: dict, p: dict, ok: np.ndarray) -> np.ndarray:
    lp = np.log(panel["close"])
    vol = rolling_nanstd(nan_returns(panel["close"]), p.get("vol_window", 30), 20)
    sig = np.zeros_like(lp)
    valid = np.ones_like(ok)
    for L in p.get("lookbacks", [7, 30, 90]):
        m = lp - shift(lp, L)
        valid &= np.isfinite(m)
        sig += np.sign(np.nan_to_num(m))
    sig /= len(p.get("lookbacks", [7, 30, 90]))
    use = ok & valid & np.isfinite(vol) & (vol > 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        raw = np.where(use, sig / vol, 0.0)
    return _normalise(np.nan_to_num(raw))


def xs_momentum(panel: dict, p: dict, ok: np.ndarray) -> np.ndarray:
    lp = np.log(panel["close"])
    skip = int(p.get("skip", 1))
    ranks, valid = np.zeros_like(lp), np.ones_like(ok)
    for L in p.get("lookbacks", [7, 14, 28]):
        m = shift(lp, skip) - shift(lp, skip + L)
        m = np.where(ok, m, np.nan)
        valid &= np.isfinite(m)
        ranks += _row_ranks(m)
    score = np.where(valid, ranks, np.nan)
    vol = rolling_nanstd(nan_returns(panel["close"]), p.get("vol_window", 30), 20)
    return _legs(score, vol, ok & valid, p.get("quantile", 0.2), p.get("min_names", 10))


def funding_carry(panel: dict, p: dict, ok: np.ndarray) -> np.ndarray:
    days = int(p.get("funding_days", 7))
    f = np.where(panel["fund_obs"], panel["fund"], np.nan)
    mean_f = rolling_nanmean(f, days, max(1, days - 2))
    # short the highest funding, long the lowest: score = −funding
    score = np.where(ok, -mean_f, np.nan)
    vol = rolling_nanstd(nan_returns(panel["close"]), p.get("vol_window", 30), 20)
    return _legs(score, vol, ok & np.isfinite(score), p.get("quantile", 0.2), p.get("min_names", 10))


def alt_drift(panel: dict, p: dict, ok: np.ndarray) -> np.ndarray:
    pairs = list(panel["pairs"])
    T, N = panel["close"].shape
    raw = np.zeros((T, N))
    if BTC not in pairs:
        return raw
    b = pairs.index(BTC)
    skip = {b} | ({pairs.index(x) for x in p.get("exclude", [ETH]) if x in pairs})
    vol = rolling_nanstd(nan_returns(panel["close"]), p.get("vol_window", 30), 20)
    for t in range(T):
        if not ok[t, b]:
            continue
        idx = np.array([j for j in np.flatnonzero(ok[t]) if j not in skip and np.isfinite(vol[t, j]) and vol[t, j] > 0])
        if len(idx) < p.get("min_names", 10):
            continue
        iv = 1.0 / vol[t, idx]
        raw[t, idx] = -0.5 * iv / iv.sum()
        raw[t, b] = 0.5
    return raw


def _row_ranks(m: np.ndarray) -> np.ndarray:
    """Per row: percentile rank in [0, 1] among finite values, NaN elsewhere."""
    out = np.full_like(m, np.nan)
    for t in range(m.shape[0]):
        idx = np.flatnonzero(np.isfinite(m[t]))
        if len(idx) < 2:
            continue
        order = np.argsort(m[t, idx], kind="stable")
        r = np.empty(len(idx))
        r[order] = np.arange(len(idx)) / (len(idx) - 1)
        out[t, idx] = r
    return out


BUILDERS = {
    "tsmom_portfolio": tsmom_portfolio,
    "xs_momentum": xs_momentum,
    "funding_carry": funding_carry,
    "alt_drift": alt_drift,
}


def targets(panel: dict, spec: dict) -> np.ndarray:
    """The hypothesis' final weights: construction on the point-in-time universe, then the book's
    volatility target (≤ 1x)."""
    u = spec.get("universe") or {}
    ok = eligible(panel, u.get("top", 50), u.get("min_days", 90), u.get("liq_days", 30))
    raw = BUILDERS[spec["construction"]](panel, spec.get("params") or {}, ok)
    b = spec.get("book") or {}
    ret = daily_returns(panel["close"])
    return vol_target(raw, ret, b.get("target_vol", 0.10), b.get("vol_window", 60))
