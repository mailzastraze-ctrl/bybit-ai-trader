"""A stop Bybit filled only in part (its per-order market limit) closes the rest at once (owner, 15.12.2026).

Trades 84 UMA, 94 OG, 96 MNT and 103 SIGN: the triggered exchange stop filled one market order's worth; Freqtrade then
places a new stop on the rest – accepted after a bounce, and the stopped trade would live on with the rest."""

import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from aitrader.manifest import Manifest, Sleeve

PAIR = "SIGN/USDT:USDT"
T0 = datetime(2026, 12, 15, 8, 5, tzinfo=UTC)


@pytest.fixture
def st(tmp_path):
    from AIPortfolio import AIPortfolio
    m = Manifest(sleeves=[Sleeve(id="s1", family="trend_ema", params={}, pairs=[PAIR], stage="production",
                                 risk=0.01, leverage=7.0)])
    path = tmp_path / "manifest.json"
    m.save(path)
    s = AIPortfolio({"aitrader": {"manifest_path": str(path)}, "runmode": "live", "exchange": {"demo_trading": True}})
    s.bot_start()
    s.dp = SimpleNamespace(ticker=lambda pair: {"bid": 0.008478, "ask": 0.008480})
    return s


def _order(side, filled, status="closed"):
    return SimpleNamespace(ft_order_side=side, filled=filled, status=status)


def _trade(orders, amount=2_921_560.0, is_short=False, is_open=True):
    return SimpleNamespace(id=103, pair=PAIR, amount=amount, is_short=is_short, is_open=is_open, orders=orders,
                           enter_tag="s1", open_rate=0.008666, open_date_utc=T0 - timedelta(hours=2), leverage=7.0,
                           max_rate=0.0088, min_rate=0.0084)


def test_part_filled_stop_closes_the_rest_whatever_the_price(st, caplog):
    tr = _trade([_order("buy", 3_921_560.0), _order("stoploss", 1_000_000.0)])
    with caplog.at_level(logging.WARNING):
        # after a bounce the price is back above the stop (0.00847): the stopped trade still goes, under the stop's name
        assert st.custom_exit(PAIR, tr, T0, 0.0089, 0.02) == "stoploss_on_exchange"
        assert st.custom_exit(PAIR, tr, T0, 0.0084, -0.2) == "stoploss_on_exchange"
    assert sum("filled only in part" in r.message for r in caplog.records) == 1  # one line per trade, not per loop


def test_stop_not_fired_changes_nothing(st):
    tr = _trade([_order("buy", 3_921_560.0), _order("stoploss", 0.0, "open")], amount=3_921_560.0)
    assert st._stop_remainder(PAIR, tr) is False
    no_orders = _trade([], amount=3_921_560.0)
    assert st._stop_remainder(PAIR, no_orders) is False
    assert st._stop_remainder(PAIR, SimpleNamespace(id=1, is_open=True)) is False  # no orders attribute at all


def test_backtests_and_closed_trades_untouched(st):
    tr = _trade([_order("stoploss", 1_000_000.0)])
    assert st._stop_remainder(PAIR, _trade([_order("stoploss", 1_000_000.0)], is_open=False)) is False
    st.config["runmode"] = "backtest"
    assert st._stop_remainder(PAIR, tr) is False


def test_the_rest_crosses_one_percent_into_the_book(st):
    long_tr = _trade([_order("stoploss", 1.0)])
    short_tr = _trade([_order("stoploss", 1.0)], is_short=True)
    px = st.custom_exit_price(PAIR, long_tr, T0, 0.00848, -0.2, "stoploss_on_exchange")
    assert px == pytest.approx(0.008478 * 0.99)                      # selling: 1 % below the bid
    px = st.custom_exit_price(PAIR, short_tr, T0, 0.00848, -0.2, "stoploss_on_exchange")
    assert px == pytest.approx(0.008480 * 1.01)                      # buying back: 1 % above the ask
    st.dp = SimpleNamespace(ticker=lambda pair: {}, orderbook=lambda pair, n: {"bids": [], "asks": []})
    assert st.custom_exit_price(PAIR, long_tr, T0, 0.00848, -0.2, "stoploss_on_exchange") == pytest.approx(0.00848 * 0.99)
    # other urgent exits keep their small cross
    st.dp = SimpleNamespace(ticker=lambda pair: {"bid": 0.008478, "ask": 0.008480})
    assert st.custom_exit_price(PAIR, long_tr, T0, 0.00848, -0.2, "managed_stop") == pytest.approx(0.008478 * 0.9995)


def test_host_strategy_passes_the_reason_through(st, monkeypatch):
    """AIPortfolio only drops `time_exit` for its untimed recipes; the stop's rest is never suppressed."""
    monkeypatch.setattr(st, "sleeve_for_trade", lambda trade: SimpleNamespace(family="demo14", id="x"))
    tr = _trade([_order("stoploss", 1_000_000.0)])
    assert st.custom_exit(PAIR, tr, T0, 0.0089, 0.02) == "stoploss_on_exchange"


def test_entry_larger_than_one_market_order_is_noted(st, caplog):
    st.dp = SimpleNamespace(market=lambda pair: {"info": {"lotSizeFilter": {"maxMktOrderQty": "1000000"}}})
    assert st._market_limit(PAIR) == 1_000_000.0
    with caplog.at_level(logging.INFO):
        st._note_market_limit(PAIR, 3_921_560.0)
        st._note_market_limit(PAIR, 900_000.0)
    notes = [r.message for r in caplog.records if "market limit" in r.message]
    assert len(notes) == 1 and "3.9×" in notes[0]
    st.dp = SimpleNamespace(market=lambda pair: None)
    assert st._market_limit(PAIR) is None
    st.dp = SimpleNamespace(market=lambda pair: (_ for _ in ()).throw(RuntimeError("no markets")))
    assert st._market_limit(PAIR) is None
    st._note_market_limit(PAIR, 3_921_560.0)  # never raises
