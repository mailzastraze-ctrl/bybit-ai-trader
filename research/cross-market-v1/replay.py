"""Replay fixed three-leg Bybit trades on a common hourly clock."""

import math
from dataclasses import dataclass

import numpy as np
from market_data import FIRST, GRID, HOUR

CAPITAL = 1000.0
FULL = np.array([0.5, -0.25, -0.25])
UNHEDGED = np.array([0.5, 0.0, 0.0])
COSTS = {"base": (0.00055, 0.0002), "stress": (0.00110, 0.0006)}
COMPONENTS = ("price_target", "price_hedge", "funding", "fees", "slippage", "net")


class Unavailable(ValueError):
    """A required market path or capital value is unknown."""


def index(t):
    if t not in GRID:
        raise ValueError(f"Timestamp outside hourly calendar: {t}")
    return (t - FIRST) // HOUR


@dataclass(frozen=True)
class Basket:
    markets: tuple
    open: np.ndarray
    mark: np.ndarray
    high: np.ndarray
    funding: tuple

    @classmethod
    def build(cls, markets):
        arrays = [np.column_stack([getattr(m, key) for m in markets])
                  for key in ("trade_open", "mark_open", "mark_high")]
        flows = []
        for market in markets:
            stamps = market.settlement_ms
            prev = (stamps - FIRST) // HOUR - 1
            mark = np.where(prev >= 0, market.mark_close[np.maximum(prev, 0)], np.nan)
            flows.append((stamps, market.settlement_rates * mark))
        return cls(markets, *arrays, tuple(flows))

    def coverage(self, start, end):
        begin = start - (720 + 8) * HOUR
        return [{
            kind: [t for t in dates if (begin if kind in ("spot", "trade") else start - HOUR) <= t
                   and (t < end if kind == "funding" else t <= end)]
            for kind, dates in market.missing.items()
        } for market in self.markets]


@dataclass(frozen=True)
class Result:
    equity: np.ndarray | None
    liquidation_value: np.ndarray | None
    trades: list
    error: str | None = None


def opportunities(side, start, end, hold):
    decisions, accepted = [], []
    free_at = start
    for d in np.flatnonzero(side[start - 1:end]) + start - 1:
        direction = int(side[d])
        entry = int(d + 1)
        if entry + hold > end:
            status = "window_end"
        elif entry < free_at:
            status = "position_open"
        else:
            status = "enter"
            accepted.append((entry, entry + hold, direction))
            free_at = entry + hold
        decisions.append([GRID[entry], direction, status])
    return decisions, accepted


def execution(quantity, price, fee, slip):
    reference = price * quantity
    return (np.abs(reference * (1 + np.sign(quantity) * slip)) * fee).sum(axis=-1), (
        np.abs(reference) * slip).sum(axis=-1)


def fund_path(basket, enter, exit_, qty):
    """Cumulative funding including intrahour payments, exclusive at both endpoints."""
    flows = np.zeros((exit_ - enter + 1, len(qty)))
    left, right = GRID[enter], GRID[exit_]
    for i, (stamps, amount) in enumerate(basket.funding):
        if not qty[i]:
            continue
        lo, hi = np.searchsorted(stamps, left, side="right"), np.searchsorted(stamps, right)
        indices = (stamps[lo:hi] - left + HOUR - 1) // HOUR
        increments = -qty[i] * amount[lo:hi]
        if not np.isfinite(increments).all():
            raise Unavailable("missing settlement mark")
        np.add.at(flows[:, i], indices, increments)
    return np.cumsum(flows, axis=0)


def round_trip(basket, enter, exit_, side, weight, capital, costs):
    initial, final = basket.open[[enter, exit_]]
    qty = side * capital * weight / initial
    fee, slip = costs
    fee_in, slip_in = execution(qty, initial, fee, slip)
    fee_out, slip_out = execution(-qty, final, fee, slip)
    marks = basket.mark[enter:exit_]
    funds = fund_path(basket, enter, exit_, qty)
    short = qty < 0
    if np.any(short):
        highs = basket.high[enter:exit_, short]
        worst_funding = np.minimum(funds[:-1, short], funds[1:, short])
        initial_short = initial[short]
        cash_risk = (np.abs(qty[short])
                     * (2 * initial_short - 1.005 * highs - (initial_short + highs) * (fee + slip))
                     + worst_funding)
        if np.any(cash_risk <= 0):
            when = int(np.argwhere(cash_risk <= 0)[0, 0])
            raise Unavailable(f"modeled short collateral at {GRID[enter + when]}")
    estimated_fee, estimated_slip = execution(-qty, marks, fee, slip)
    marked = capital + (marks - initial) @ qty + funds[:-1].sum(axis=1) - fee_in - slip_in
    marked -= estimated_fee + estimated_slip
    price = qty * (final - initial)
    net = float(price.sum() + funds[-1].sum() - fee_in - fee_out - slip_in - slip_out)
    if not np.isfinite(marked).all() or marked.min() <= 0 or capital + net <= 0:
        raise Unavailable("nonpositive or unknown hedge equity")
    row = {
        "entry_ms": GRID[enter], "exit_ms": GRID[exit_], "side": side, "entry_capital": capital,
        "entry_reference": initial.tolist(), "exit_reference": final.tolist(), "quantity": qty.tolist(),
        "price_target": float(price[0]), "price_hedge": float(price[1:].sum()),
        "funding": float(funds[-1].sum()), "fees": float(fee_in + fee_out),
        "slippage": float(slip_in + slip_out), "net": net,
    }
    return marked, row


def replay(basket, positions, start, end, weight, costs):
    omitted = [{"entry_ms": GRID[a], "exit_ms": GRID[b], "side": side, "status": "unpriced_after_error"}
               for a, b, side in positions]
    if any(dates for market in basket.coverage(GRID[start], GRID[end]) for dates in market.values()):
        return Result(None, None, omitted, "incomplete native input")
    weights = np.broadcast_to(weight, (len(positions), 3))
    if not np.isfinite(weights).all() or np.any(np.abs(weights).sum(axis=1) > 1 + 1e-12):
        return Result(None, None, omitted, "missing or invalid trade weights")
    capital = CAPITAL
    equity = np.full(end - start + 1, capital)
    liquidation = equity.copy()
    last = 0
    trades = []
    for number, (enter, exit_, side) in enumerate(positions):
        i, j = enter - start, exit_ - start
        equity[last:i + 1] = capital
        liquidation[last:i] = capital
        try:
            marks, trade = round_trip(basket, enter, exit_, side, weights[number], capital, costs)
        except Unavailable as err:
            omitted[number]["status"] = str(err)
            return Result(None, None, trades + omitted[number:], str(err))
        equity[i + 1:j] = marks[1:]
        liquidation[i:j] = marks
        capital += trade["net"]
        last = j
        trades.append({**trade, "status": "ok"})
    equity[last:] = capital
    liquidation[last:] = capital
    if not math.isclose(math.fsum(t["net"] for t in trades), capital - CAPITAL, abs_tol=1e-8):
        raise RuntimeError("PnL does not reconcile with terminal equity")
    return Result(equity, liquidation, trades)


def portfolio(paths):
    trades = sorted(({**t, "market": key} for key, path in paths.items() for t in path.trades),
                    key=lambda t: (t["entry_ms"], t["market"]))
    if any(path.error is not None for path in paths.values()):
        return Result(None, None, trades, "unavailable component")
    return Result(sum(p.equity for p in paths.values()), sum(p.liquidation_value for p in paths.values()), trades)
