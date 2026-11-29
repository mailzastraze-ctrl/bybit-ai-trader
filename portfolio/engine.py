"""Portfolio engine: target weights → daily P&L (PLAN stage B3, patch 29.11.2026).

One function for history, the sealed year and the forward record, so all three are computed the
same way. Conventions (UTC daily candles, crypto trades every day):

  close[t]       close of the daily candle that starts at day t (known at 24:00 UTC of day t)
  ret[t]         close[t] / close[t-1] - 1 (0 where either is missing)
  fund[t]        sum of funding rates paid during day t: timestamps in (start of t, start of t+1]
  target[t]      weights decided at the close of day t with information up to day t only,
                 held over day t+1 (so day t+1 earns ret[t+1] and pays fund[t+1])

A long pays positive funding, a short receives it. Weights are fractions of equity; the book never
holds more than 1.0 of equity in absolute notional (1x, the owner's rule). Rebalancing costs
`cost` per unit of turnover (taker fee + slippage). A relative no-trade band skips adjustments of a
position that is within `band` (25 %) of its target; opening, closing and reversing always trade.
(An absolute band would never open the small names of a wide basket.)
"""

from __future__ import annotations

import numpy as np

MAX_GROSS = 1.0          # Σ|w| ≤ 1: no leverage, ever
COST = 0.0010            # 10 bp per unit traded: 5.5 bp taker + 4.5 bp slippage (conservative)
BAND = 0.25              # adjust a position only when it is more than 25 % off its target


def daily_returns(close: np.ndarray) -> np.ndarray:
    """T×N closes (NaN = no candle) → T×N simple returns, 0 where a return is undefined."""
    c = np.asarray(close, dtype=float)
    r = np.zeros_like(c)
    with np.errstate(divide="ignore", invalid="ignore"):
        r[1:] = c[1:] / c[:-1] - 1.0
    r[~np.isfinite(r)] = 0.0
    return r


def cap_gross(w: np.ndarray, cap: float = MAX_GROSS) -> np.ndarray:
    g = float(np.abs(w).sum())
    return w * (cap / g) if g > cap else w


def simulate(target: np.ndarray, ret: np.ndarray, fund: np.ndarray | None = None,
             cost: float = COST, band: float = BAND) -> dict[str, np.ndarray]:
    """Run the book. Every output array has length T; index t is day t (close t-1 → close t),
    including the rebalance at the close of day t.

    net = gross + funding + costs (costs and funding are ≤ 0 or ≥ 0 cash flows in equity units).
    """
    tgt = np.nan_to_num(np.asarray(target, dtype=float))
    r = np.asarray(ret, dtype=float)
    f = np.zeros_like(r) if fund is None else np.nan_to_num(np.asarray(fund, dtype=float))
    T, N = tgt.shape
    out = {k: np.zeros(T) for k in ("net", "gross", "funding", "costs", "turnover", "gross_exp", "net_exp", "positions")}
    w = np.zeros(N)
    for t in range(T):
        if t > 0 and w.any():
            g = float(w @ r[t])
            fu = -float(w @ f[t])
            out["gross"][t], out["funding"][t] = g, fu
            growth = 1.0 + g + fu
            if growth > 0:
                w = w * (1.0 + r[t]) / growth   # weights drift with prices
            else:                               # the book is wiped out: nothing left to hold
                w = np.zeros(N)
        goal = cap_gross(tgt[t])
        d = goal - w
        trade = ((w == 0) & (goal != 0)) | ((goal == 0) & (w != 0)) | (np.sign(w) * np.sign(goal) < 0) \
            | (np.abs(d) > band * np.abs(goal))
        new = cap_gross(np.where(trade, goal, w))   # drift may not lever the book: a trim is a trade
        to = float(np.abs(new - w).sum())
        out["turnover"][t] = to
        out["costs"][t] = -to * cost
        w = new
        out["gross_exp"][t] = float(np.abs(w).sum())
        out["net_exp"][t] = float(w.sum())
        out["positions"][t] = float(np.count_nonzero(w))
        out["net"][t] = out["gross"][t] + out["funding"][t] + out["costs"][t]
    return out


def vol_target(raw: np.ndarray, ret: np.ndarray, target_vol: float = 0.10, window: int = 60,
               min_obs: int = 40, periods: int = 365) -> np.ndarray:
    """Scale unit-gross raw weights to a yearly book volatility, using only the past.

    The scale at day t comes from the raw book's returns up to day t (raw[s-1]·ret[s], s ≤ t), so it
    never looks ahead; it is capped so the scaled book stays within 1x. No history → no position.
    """
    raw = np.nan_to_num(np.asarray(raw, dtype=float))
    T = raw.shape[0]
    book = np.zeros(T)
    book[1:] = np.einsum("ij,ij->i", raw[:-1], ret[1:])
    out = np.zeros_like(raw)
    for t in range(T):
        lo = max(1, t - window + 1)
        x = book[lo:t + 1]
        gross = float(np.abs(raw[t]).sum())
        if len(x) < min_obs or gross <= 0:
            continue
        sd = float(np.std(x, ddof=1)) * np.sqrt(periods)
        if not sd > 0:
            continue
        out[t] = raw[t] * min(target_vol / sd, MAX_GROSS / gross)
    return out
