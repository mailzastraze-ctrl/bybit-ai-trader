import math

import pytest
from collect import HOUR, stamp
from execution import fill_values, normalized, propose
from portfolio_replay import PathResult, audit_book, path

START = stamp("2026-12-13T16:00:00Z")


def test_certified_signal_and_same_time_are_separate():
    link_key = "BTC/USDT:USDT|r|2026-12-13T16:00:00Z|short"
    signal = {"source": "exchange", "pair": "BTC/USDT:USDT", "tag": "r", "candidates": 1,
              "entry": "2026-12-13T16:01:00Z", "close": "2026-12-13T16:00:00Z"}
    shadow = {"entry": START, "dir": -1}
    frozen = {"frozen": "2026-12-13T16:00:00Z", "trade_history": [shadow]}
    live = {"sleeve_id": "r", "pair": "BTC/USDT:USDT", "side": -1, "open_ms": START + 60_000}
    assert propose(live, frozen, [(link_key, signal)], []) == ("signal-linked", shadow)
    assert propose(live, frozen, [], []) == ("time-only", shadow)
    assert propose(live, frozen, [(link_key, {**signal, "close": signal["entry"]})], []) == (
        "signal_time_differs", None)
    assert propose(live, frozen, [(link_key, {**signal, "candidates": 2})], []) == ("ambiguous", None)
    assert propose(live, frozen, [], [{"pair": live["pair"], "applied_ms": START}]) == ("changed_version", None)


def test_prices_use_filled_quantity_and_reconcile_short_pnl():
    raw = {"is_short": True, "orders": [
        {"ft_is_entry": True, "average": 99, "filled": 2},
        {"ft_is_entry": False, "average": 105, "filled": 1, "order_filled_timestamp": START + HOUR},
        {"ft_is_entry": False, "average": 107, "filled": 1, "order_filled_timestamp": START + HOUR + 10},
    ]}
    fill = fill_values(raw)
    assert fill == (198, 99, 106)
    row = {"side": -1, "profit_abs": -14.5, "close_ms": START + HOUR}
    shadow = {"entryPrice": 100, "exitPrice": 105, "qty": 2, "pnl": -10.25,
              "reason": "signal/time", "exit": START + HOUR}
    result = normalized(row, fill, shadow)
    assert result["entry_bp"] < 0
    assert result["exit_bp"] < 0
    assert result["demo_minus_shadow_bp"] == pytest.approx(
        math.fsum(result[k] for k in ("entry_bp", "exit_bp", "cash_residual_bp")))
    assert fill_values({**raw, "orders": raw["orders"][:-1]}) is None


def test_replay_values_the_signal_exit_after_the_opening_of_its_bar():
    pair = "BTC/USDT:USDT"
    end = START + 3 * HOUR
    trade = {"entry": START, "exit": START + HOUR, "coin": pair, "dir": 1, "lev": 1,
             "qty": 5, "entryPrice": 100, "exitPrice": 104, "gross": 20, "entryFee": 0.275,
             "exitFee": 0.286, "funding": 0.0, "pnl": 19.439, "reason": "signal/time"}
    row = {"frozen": "2026-12-13T16:00:00Z", "through": "2026-12-13T19:00:00Z",
           "id": "x", "pair": pair, "timeframe": "1h", "trade_history": [trade],
           "fwd": {"n": 1, "open": 0, "ret": 1.94}, "equity_curve": [[START, 0], [end, 1.94]]}
    market = {"interval_minutes": 60, "candles": [[t, 104, 104, 104, 104] for t in range(START, end, HOUR)],
              "funding": [[START, 0]], "missing_ms": []}
    result = path(row, market, end, None)
    assert result.equity == pytest.approx([1000, 1019.725, 1019.439, 1019.439])
    with pytest.raises(ValueError, match="Missing market candles"):
        path(row, {**market, "candles": market["candles"][1:]}, end, None)


def test_leave_one_out_retains_cash_or_redistributes_and_reconciles_drawdown():
    def fixture(end, side):
        return PathResult(START, HOUR, [1000] + [end] * 24, [0] + [side * 1000] * 24, [], 0)

    paths = {"loser": fixture(900, -1), "winner": fixture(1040, -1), "idle": fixture(1000, 0)}
    measured = audit_book(paths, START, START + 24 * HOUR)
    assert measured["base"]["net"] == pytest.approx(-0.02)
    assert measured["base"]["max_drawdown"] == pytest.approx(0.02)
    assert sum(measured["base"]["drawdown_contributions"].values()) == pytest.approx(-0.02)
    assert measured["singles"]["loser"]["rest_equal"]["net"] == pytest.approx(0.02)
    assert measured["singles"]["loser"]["rest_cash"]["net"] == pytest.approx(0.04 / 3)
    assert measured["pairs"]["loser+winner"]["same_side_hours"] == 24
