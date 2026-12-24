import math
from dataclasses import replace

import pytest
from run import (
    DAY,
    HOLD,
    HOUR,
    MODES,
    Bar,
    DataUnavailable,
    Market,
    forecast,
    replay,
    round_trip,
    schedule,
    stamp,
)

START, END = stamp("2025-01-01"), stamp("2025-03-01")
ENTRY = START + 2 * HOUR


def flat_market():
    bars = {t: Bar(100, 100, 100) for t in range(START - 7 * DAY, END + HOUR, HOUR)}
    rates = {t: 0.0003 for t in bars if t % (8 * HOUR) == 0}
    return Market(bars, bars, bars, rates)


def test_entry_uses_only_prior_published_funding_and_prices():
    market = flat_market()
    t = START + HOUR
    f = forecast(market, t)
    assert f["predicted_funding"] == pytest.approx(0.0063)
    future_rates = {k: v if k < t else -v for k, v in market.rates.items()}
    future_rates[t] = 0.9
    future_prices = {k: v if k < t else Bar(500, 500, 500) for k, v in market.perp.items()}
    changed = replace(market, rates=future_rates, perp=future_prices)
    assert forecast(changed, t) == f
    decisions, positions = schedule(changed, START, END)
    assert positions[0] == (ENTRY, ENTRY + HOLD)
    assert decisions[0]["decision"] == "enter"


def test_settlement_attribution_and_stress():
    market = flat_market()
    exit_ = ENTRY + HOLD
    between = ENTRY + HOUR
    mark = {**market.mark, ENTRY: Bar(100, 120, 120)}
    rates = {**market.rates, ENTRY: 0.1, exit_: 0.1, between: -0.0002}
    adjusted = replace(market, mark=mark, rates=rates)
    _, base = round_trip(adjusted, ENTRY, exit_, *MODES["base"])
    _, stress = round_trip(adjusted, ENTRY, exit_, *MODES["stress"])
    expected_funding = (42 * 100 * 0.0003 - 120 * 0.0002) / 200
    assert base["payments"] == 43
    assert base["unit"]["funding"] == pytest.approx(expected_funding)
    assert base["unit"]["fees"] == pytest.approx(0.00155)
    assert base["unit"]["slippage"] == pytest.approx(0.001)
    assert base["unit"]["net"] == pytest.approx(expected_funding - 0.00255)
    assert stress["unit"]["net"] == pytest.approx(expected_funding - 0.00610)


def test_future_gap_preserves_earlier_attempt_and_leaves_path_unknown():
    market = flat_market()
    prices = market.perp.copy()
    del prices[ENTRY + HOUR]
    broken = replace(market, perp=prices)
    decisions, positions = schedule(broken, START, END)
    assert decisions[0]["decision"] == "enter"
    result = replay(broken, START, END, positions, MODES["base"], decisions)
    assert result.before is None
    assert result.trades[0]["status"] == "execution_gap"
    assert result.trades[1]["status"] == "ok"
    assert result.trades[1]["pnl_usdt"] is None


def test_missing_funding_decision_preserves_the_priced_prefix():
    market = flat_market()
    gap = START + 15 * DAY
    rates = market.rates.copy()
    del rates[gap]
    broken = replace(market, rates=rates)
    decisions, positions = schedule(broken, START, END)
    assert decisions[15]["decision"] == "forecast_funding_gap"
    result = replay(broken, START, END, positions, MODES["base"], decisions)
    assert result.before is None
    assert math.isclose(result.trades[0]["pnl_usdt"]["net"], 3.75)


def test_margin_breach_stops_valuing_the_path():
    market = flat_market()
    mark = {**market.mark, ENTRY + HOUR: Bar(100, 100, 205)}
    with pytest.raises(DataUnavailable, match="short margin buffer"):
        round_trip(replace(market, mark=mark), ENTRY, ENTRY + HOLD, *MODES["base"])
