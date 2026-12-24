from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
from evaluation import block_max_test
from families import RECIPES, Features, features, lag, pressure, signals
from hedge_diagnostic import trailing_beta, weights
from market_data import GRID, HOUR
from matching import choose
from replay import FULL, Basket, Unavailable, opportunities, round_trip


def test_every_signal_preserves_prefix_after_mutating_future_data():
    rng = np.random.default_rng(2026)

    def market():
        close = np.exp(np.cumsum(rng.normal(0, 0.007, 2400)))
        return SimpleNamespace(spot_close=close, trade_close=close * np.exp(rng.normal(0, 0.001, len(close))),
                               turnover=np.exp(rng.normal(8, 0.4, len(close))))

    data = [market() for _ in range(3)]
    left = features(*data)
    altered = [SimpleNamespace(**{key: np.r_[a[:1600], a[1600:] * 100] for key, a in vars(x).items()}) for x in data]
    right = features(*altered)
    for recipe in RECIPES:
        for control in (False, True):
            np.testing.assert_array_equal(signals(recipe, left, control)[:1600], signals(recipe, right, control)[:1600])


def test_requires_second_anchor_and_basis_confirmation():
    z = np.array([np.nan, 0, 0, 0], dtype=float)
    f = Features(z.copy(), z.copy(), z.copy(), z.copy(), z.copy(), z.copy(),
                 z.copy(), z.copy(), z.copy(), z.copy())
    lead = replace(f, btc=np.array([0, 2, 2, 0]), eth=np.array([0, -2, 2, 0]),
                   joint_spot_residual=np.array([0, -2, -2, 0]), btc_spot_residual=np.array([0, -2, -2, 0]),
                   spot_hour=np.array([0, 1, 1, 0]))
    assert lag(lead, 1.75, False).tolist() == [0, 0, 1, 0]
    assert lag(lead, 1.75, True).tolist() == [0, 1, 1, 0]
    flow = replace(f, btc=np.zeros(4), eth=np.zeros(4), perp_hour=np.array([0, 1, 1, 0]),
                   perp_residual=np.array([0, -2, -2, 0]), basis_shock=np.array([0, 0, -2, 0]),
                   basis_hour=np.array([0, 1, 1, 0]), turnover_relative=np.array([0, 2, 2, 0]))
    assert pressure(flow, 1.75, False).tolist() == [0, 0, 1, 0]
    assert pressure(flow, 1.75, True).tolist() == [0, 1, 1, 0]


def test_entry_schedule_uses_next_open_and_retains_blocked_signals():
    signal = np.array([0, 1, -1, 0, 1, -1, 1, 0])
    decisions, positions = opportunities(signal, 1, 7, 3)
    assert positions == [(2, 5, 1)]
    assert decisions == [
        [GRID[2], 1, "enter"], [GRID[3], -1, "position_open"],
        [GRID[5], 1, "window_end"], [GRID[6], -1, "window_end"], [GRID[7], 1, "window_end"],
    ]


def test_funding_pricing_and_margin_are_per_leg():
    trade = np.full((5, 3), 100.0)
    trade[4, 0] = 110
    stamps = np.array([GRID[1], GRID[2] + 60_000, GRID[4]])
    zero = np.zeros(3)
    basket = Basket((), trade, trade, trade,
                    ((stamps, np.array([10.0, 0.5, 10.0])), (stamps, zero), (stamps, zero)))
    _, result = round_trip(basket, 1, 4, 1, FULL, 1000, (0, 0))
    assert result["funding"] == pytest.approx(-2.5)
    assert result["net"] == pytest.approx(47.5)
    high = trade.copy()
    high[2, 1] = 210
    with pytest.raises(Unavailable, match="short collateral"):
        round_trip(replace(basket, high=high), 1, 4, 1, FULL, 1000, (0, 0))


def test_joint_max_test_and_matched_eligibility():
    dates = np.arange(81)
    report = block_max_test({"positive": (0.01 + 0.001 * np.sin(dates)).tolist(), "cash": [0] * 81},
                            draws=100)
    assert report["positive"]["20"]["p_adjusted"] <= 0.02
    assert report["cash"]["5"] is None

    def t(i, side=1):
        return {"entry_ms": GRID[i], "exit_ms": GRID[i] + 12 * HOUR, "side": side, "status": "ok"}

    chosen, unmatched = choose([t(4), t(6)], [t(3), t(5, -1), t(7), t(8)],
                                [[GRID[7], 1, "position_open"]])
    assert chosen == [((GRID[4], 1), (GRID[3], 1)), ((GRID[6], 1), (GRID[8], 1))]
    assert not unmatched


def test_beta_uses_past_spot_and_preserves_one_times_gross():
    trend = np.sin(np.arange(1000) / 20) / 100
    target = np.exp(1.6 * trend)
    btc, eth = np.exp(trend * 1.2), np.exp(trend * 0.8)
    raw, hedge = trailing_beta(target, btc, eth)
    assert raw[-1] == pytest.approx(1.6)
    target[900:] *= 3
    _, changed = trailing_beta(target, btc, eth)
    np.testing.assert_allclose(hedge[:901], changed[:901], equal_nan=True)
    allocation = weights(hedge[-1:])
    assert np.abs(allocation).sum() == pytest.approx(1)
    assert allocation[0, 0] == pytest.approx(1 / 2.6)
