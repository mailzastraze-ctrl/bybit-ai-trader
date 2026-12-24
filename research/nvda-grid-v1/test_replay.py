"""Regression checks for exchange timing, stop ordering and accounting."""

import math
from dataclasses import replace

import numpy as np
from collect import MINUTE, registered
from replay import Bar, Cost, Feature, Session, strategy
from run import cross_validation

PROTOCOL = registered()
BASE = Cost.for_mode(PROTOCOL["execution"], PROTOCOL["inputs"]["price_tick"], False)
MAINTENANCE = 0.005


def synthetic(trades=None, marks=None, signals=None, sectors=None, funding=None):
    bars, values = [], []
    for index in range(125):
        stamp = index * MINUTE
        template = Bar(stamp, 100.00, 100.10, 99.90, 100.00, 250)
        bars.append(replace(template, **(trades or {}).get(index, {})))
        values.append(replace(template, **(marks or {}).get(index, {})))
    features = {30 * MINUTE: Feature(99, 100, True, -0.012, 0.3)}
    features.update({minute * MINUTE: f for minute, f in (signals or {}).items()})
    sector = {30 * MINUTE: 0.001} if sectors is None else {i * MINUTE: value for i, value in sectors.items()}
    rates = {i * MINUTE: rate for i, rate in (funding or {}).items()}
    return Session("2026-10-01", 0, 125 * MINUTE, tuple(bars), tuple(values), features, sector, rates)


def run_trial(session, name="grid", cost=BASE):
    return strategy(session, 1000, PROTOCOL, name, 1, cost, MAINTENANCE)


def test_sector_filter_and_closed_signal_fill():
    assert not run_trial(synthetic(sectors={30: -0.0041})).trades
    result = run_trial(synthetic())
    assert len(result.trades) == 1
    assert result.trades[0]["entry_ms"] == 30 * MINUTE
    assert result.trades[0]["entries"][0]["price"] > 100
    assert result.trades[0]["exit_ms"] == 115 * MINUTE


def test_gap_worse_than_stop_and_loss_overrides_daily_budget():
    scenario = synthetic(trades={32: {"open": 96.0, "low": 95.9}}, marks={32: {"open": 96.0, "low": 95.9}})
    trade, = run_trial(scenario).trades
    assert trade["exit_ms"] == 32 * MINUTE
    assert trade["exit_price"] < 96
    assert trade["net"] < -15
    assert trade["exit_reason"] == "stop"


def test_passive_touch_requires_penetration_and_confirmation():
    touches = {31: {"low": 99.43}, 36: {"low": 99.43}}
    features = {35: Feature(99.35, 99.85, False, -0.005, 0.3)}
    sector = {30: 0.001, 35: 0.001}
    base, = run_trial(synthetic(trades=touches, signals=features, sectors=sector)).trades
    assert [t["role"] for t in base["entries"]] == ["first"]
    crossed = {31: {"low": 99.40}, 36: {"low": 99.39}}
    filled, = run_trial(synthetic(trades=crossed, signals=features, sectors=sector)).trades
    assert [t["role"] for t in filled["entries"]] == ["first", "add"]
    assert filled["entries"][1]["t"] == 36 * MINUTE


def test_martingale_is_capped_and_uses_adverse_resting_levels():
    touches = {31: {"low": 99.40}, 32: {"low": 98.80}, 33: {"low": 98.75}}
    row, = run_trial(synthetic(trades=touches), "bounded_martingale").trades
    legs = row["entries"]
    assert [fill["role"] for fill in legs] == ["first", "add", "add"]
    nominals = [f["quantity"] * f["price"] for f in legs]
    assert nominals[0] < nominals[1] < nominals[2]
    assert sum(nominals) <= 1500


def test_boost_protects_raised_stop_and_honors_entry_cap():
    features = {35: Feature(100.53, 100.74, True, -0.004, 0.3)}
    shifted = {35: {"open": 100.65, "high": 100.78, "low": 100.54, "close": 100.70}}
    marks = {35: {"open": 100.65, "high": 100.78, "low": 100.55, "close": 100.70}}
    row, = run_trial(synthetic(trades=shifted, marks=marks, signals=features, sectors={30: 0.001, 35: 0.004}), "boost").trades
    assert [f["role"] for f in row["entries"]] == ["first", "boost"]
    assert row["exit_reason"] == "stop"
    assert row["exit_ms"] == 36 * MINUTE
    assert sum(f["quantity"] * f["price"] for f in row["entries"]) <= 1500
    too_high = {35: {"open": 100.90, "high": 101.0, "low": 100.65, "close": 100.8}}
    row, = run_trial(synthetic(trades=too_high, marks=marks, signals=features, sectors={30: 0.001, 35: 0.004}), "boost").trades
    assert [f["role"] for f in row["entries"]] == ["first"]


def test_funding_uses_preceding_mark_and_trade_net_reconciles():
    session = synthetic(marks={39: {"close": 100.05}}, funding={40: 0.001})
    result = run_trial(session)
    row, = result.trades
    expected = -row["quantity"] * 100.05 * 0.001
    assert math.isclose(row["funding"], expected)
    assert row["funded"] == 1
    assert math.isclose(result.end - result.start, row["price_pnl_after_slippage"] + row["funding"] - row["fees"])


def test_future_execution_prices_cannot_change_existing_decision():
    original = run_trial(synthetic()).trades[0]
    changed = run_trial(synthetic(trades={35: {"open": 102, "high": 102.2}})).trades[0]
    assert original["entries"] == changed["entries"]
    assert original["exit_ms"] > changed["exit_ms"]


def test_rolling_and_purged_test_windows_are_distinct():
    dates = [str(i).zfill(3) for i in range(91)]
    rows = {k: np.full(len(dates), v) for k, v in {"grid": 0.001, "boost": -0.001, "single": 0, "bounded_martingale": -0.001, "cash": 0}.items()}
    tests = cross_validation(dates, rows, rows, PROTOCOL)
    assert len(tests["walk_forward"]) == 6
    assert len(tests["cpcv"]) == 15
    assert tests["walk_forward"][0]["tested_sessions"][0] == "031"
    assert all(r["selected"] == "grid" for family in tests.values() for r in family)


def test_staged_recovery_uses_only_a_previous_unexpired_event():
    staged = {**PROTOCOL, "signal": {**PROTOCOL["signal"], "entry_mode": "staged", "confirmation_wait_bars": 3}}
    no_reclaim = Feature(99, 99.65, False, -0.012, 0.3)
    recovery = Feature(99.70, 100.20, True, -0.003, 0.3)
    early = synthetic(signals={30: no_reclaim, 40: recovery}, sectors={30: 0.001, 40: 0.002})
    late = synthetic(signals={30: no_reclaim, 50: recovery}, sectors={30: 0.001, 50: 0.002})
    assert not run_trial(early).trades
    row, = strategy(early, 1000, staged, "grid", 1, BASE, MAINTENANCE).trades
    assert row["entry_ms"] == 40 * MINUTE
    assert not strategy(late, 1000, staged, "grid", 1, BASE, MAINTENANCE).trades
