from types import SimpleNamespace

import pandas as pd
import pytest
from freqtrade.enums import RunMode
from freqtrade.persistence import Trade

from aitrader.manifest import Manifest, ManifestWatcher, Sleeve, manifest_loaded
from aitrader.registry import Registry
from aitrader.web import demo, desks_api


def sleeve(i: int, pair: str, stage: str = "exploration") -> Sleeve:
    return Sleeve(f"s{i}", "trend_ema", {}, [pair] if pair else [], stage=stage, timeframe="2h")


def test_equal_margin_uses_unique_pairs_and_reloads_as_assignments_change(tmp_path, monkeypatch):
    from AIPortfolio import AIPortfolio

    pairs = [f"COIN{i}/USDT:USDT" for i in range(7)]
    m = Manifest(sleeves=[sleeve(i, pair) for i, pair in enumerate(pairs)]
                 + [sleeve(7, pairs[0]), sleeve(8, "OLD/USDT:USDT", "closing")])
    path = tmp_path / "manifest.json"
    m.save(path)
    st = AIPortfolio({"aitrader": {"manifest_path": str(path), "stake_mode": "equal_demo_margin", "max_leverage": 2},
                      "runmode": RunMode.LIVE, "exchange": {"demo_trading": True}})
    monkeypatch.setattr(Trade, "get_open_trades", staticmethod(lambda: []), raising=False)
    st.dp = SimpleNamespace(get_analyzed_dataframe=lambda *args: (pd.DataFrame({"atr": [.1], "at:s0": [.1]}), None),
                            market=lambda _: {"info": {"lotSizeFilter": {"maxMktOrderQty": "1000000"}}})
    st.wallets = SimpleNamespace(get_total_stake_amount=lambda: 49_000.)

    def stake(cap=100_000., minimum=None):
        return st.custom_stake_amount(pairs[0], None, 100, 10, minimum, cap, 2, "s0", "long")

    assert stake() == pytest.approx(7000.)
    assert stake(4000.) == pytest.approx(4000.)
    assert stake(minimum=7100) == 0
    assert st.leverage(pairs[0], None, 100, 1, 50, "s0", "long") == 2
    assert st.leverage(pairs[0], None, 100, 1, 1.5, "s0", "long") == 1.5
    st7 = AIPortfolio({"aitrader": {"manifest_path": str(path), "stake_mode": "equal_demo_margin", "max_leverage": 7},
                       "runmode": RunMode.LIVE, "exchange": {"demo_trading": True}})
    assert st7.leverage(pairs[0], None, 100, 1, 50, "s0", "long") == 7      # owner 07.12: 7x on demo
    assert st7.leverage(pairs[0], None, 100, 1, 5, "s0", "long") == 5       # never above what Bybit allows
    assert st.leverage(pairs[0], None, 100, 1, 50, "exec-test-1", "long") == 1

    m.sleeves.append(sleeve(9, "NEW/USDT:USDT"))
    m.save(path)
    st.bot_loop_start(None)
    assert stake() == pytest.approx(6125.)
    st.wallets.get_total_stake_amount = lambda: 56_000.
    assert stake() == pytest.approx(7000.)
    assert manifest_loaded(path, m)

    m.entries_paused = True
    m.save(path)
    assert not manifest_loaded(path, m)
    st.bot_loop_start(None)
    assert stake() == 0
    st.config["runmode"] = RunMode.BACKTEST
    assert st._equal_margin_pair_count() is None
    assert st.leverage(pairs[0], None, 100, 1, 50, "s0", "long") == 1


@pytest.mark.parametrize("count", [6, 20, 30])
def test_equal_demo_entries_respect_same_side_limit(tmp_path, monkeypatch, count):
    from AIPortfolio import AIPortfolio

    pairs = ["1000000MOG/USDT:USDT"] + [f"COIN{i}/USDT:USDT" for i in range(1, count)]
    path = tmp_path / "manifest.json"
    manifest = Manifest(sleeves=[sleeve(i, pair) for i, pair in enumerate(pairs)])
    manifest.save(path)
    st = AIPortfolio({"aitrader": {"manifest_path": str(path), "stake_mode": "equal_demo_margin",
                                   "max_leverage": 2, "max_same_side": 1, "max_explore_trades": 1,
                                   "max_side_risk": 0.04, "max_open_risk": 0.08},
                      "runmode": RunMode.LIVE, "exchange": {"demo_trading": True}})
    st.dp = SimpleNamespace(get_analyzed_dataframe=lambda *args:
                            (pd.DataFrame({f"at:s{i}": [.005] for i in range(count)} | {"atr": [.005]}), None),
                            market=lambda _: {"info": {"lotSizeFilter": {"maxMktOrderQty": "1000000"}}})
    equity, price = 54_000.0, 0.0772
    st.wallets = SimpleNamespace(get_total_stake_amount=lambda: equity)
    # Missing position risk and the explicit count cap must not be bypassed.
    opened = []
    monkeypatch.setattr(Trade, "get_open_trades", staticmethod(lambda: opened), raising=False)

    def confirm(pair, tag, amount):
        return st.confirm_trade_entry(pair, "limit", amount, price, "GTC", None, tag, "long")

    leverage = st.leverage(pairs[0], None, price, 1.0, 25.0, "s0", "long")
    amount = st.custom_stake_amount(pairs[0], None, price, 0.0, 5.0, equity, leverage, "s0", "long")
    size = amount * leverage / price
    assert 0 < amount < equity / count
    assert confirm(pairs[0], "s0", size)
    opened.append(SimpleNamespace(is_short=False))
    for i, pair in enumerate(pairs[1:], 1):
        tag = f"s{i}"
        assert st.custom_stake_amount(pair, None, price, 0.0, 5.0, equity, leverage, tag, "long") == 0
        assert not confirm(pair, tag, 10.)
    opened.clear()
    assert not confirm(pairs[0], "old-tag", 100)
    manifest.entries_paused = True
    manifest.save(path)
    st.bot_loop_start(None)
    assert not confirm(pairs[0], "s0", 100)
    st.config["runmode"] = RunMode.DRY_RUN
    assert not confirm(pairs[0], "s0", 100)


def test_demo_tier_limit_uses_mark_price_without_increasing_margin(tmp_path, monkeypatch):
    from AIPortfolio import AIPortfolio

    pair = "SIGN/USDT:USDT"
    price, mark, leverage, max_notional = 0.008916, 0.008926, 7, 34_000
    path = tmp_path / "manifest.json"
    Manifest(sleeves=[sleeve(0, pair)], capital_slots=10).save(path)
    st = AIPortfolio({"aitrader": {"manifest_path": str(path), "stake_mode": "equal_demo_margin", "max_leverage": 7},
                      "runmode": RunMode.LIVE, "exchange": {"name": "bybit", "demo_trading": True}})
    quotes = []

    def exchange_max_market_stake(symbol, rate, lev):
        quotes.append((symbol, rate, lev))
        return max_notional / lev

    monkeypatch.setattr(Trade, "get_open_trades", staticmethod(lambda: []), raising=False)
    st.dp = SimpleNamespace(get_analyzed_dataframe=lambda *_: (pd.DataFrame({"atr": [0.000001], "at:s0": [0.000001]}), None),
                            market=lambda _: {"info": {"lotSizeFilter": {"maxMktOrderQty": "100000000"}}},
                            ticker=lambda _: {"info": {"markPrice": str(mark)}},
                            _exchange=SimpleNamespace(get_max_pair_stake_amount=exchange_max_market_stake))
    st.wallets = SimpleNamespace(get_total_stake_amount=lambda: 49_000.)

    def stake(max_stake=max_notional / leverage, min_stake=None):
        return st.custom_stake_amount(pair, None, price, 10, min_stake, max_stake, leverage, "s0", "long")

    requested = max_notional / leverage
    assert requested * leverage * mark / price > max_notional
    capped = stake()
    assert capped < requested
    assert capped * leverage * mark / price <= max_notional
    assert quotes == [(pair, mark, leverage)]
    assert stake(max_stake=1000) == 1000
    assert stake(min_stake=capped + 0.1) == 0
    assert st.leverage(pair, None, price, 1, 25, "s0", "long") == leverage
    st.dp.ticker = lambda _: {}
    assert stake() == requested


def test_demo_book_exposes_active_coin_with_no_trades_and_old_exit_owner(tmp_path):
    path = tmp_path / "manifest.json"
    pair = "AAA/USDT:USDT"
    active, closing = sleeve(0, pair), sleeve(1, "", "closing")
    m = Manifest(sleeves=[active, closing])
    m.save(path)
    watcher = ManifestWatcher(path)
    assert watcher.refresh()
    assert not manifest_loaded(path, m)
    watcher.acknowledge()
    assert manifest_loaded(path, m)
    reg = Registry(tmp_path / "registry.sqlite")
    positions = [{"pair": pair, "enter_tag": "s1", "amount": 1.0, "is_short": False, "profit_abs": 12}]
    options = {"exchange": {"demo_trading": True}, "aitrader": {"stake_mode": "equal_demo_margin"}}
    book = demo.overview(reg, m, positions, True, True, options, 1000.)
    assert (book["state"], book["pairs"], book["strategies"], book["closing"], book["open_positions"]) == ("ready", 1, 1, 1, 1)
    assert book["target_margin"] == 1000. and book["target_notional"] == 7000.   # 7x on demo (owner 07.12)
    a, b = book["rows"]
    assert a["id"] == "s0" and a["admits_entry"] and a["position"] is None
    assert b["id"] == "s1" and b["status"] == "closing" and b["position"]["profit_abs"] == 12
    coin = desks_api.overview(reg, positions, {active.id: active.pairs}, passed_only=True, assignments=book["rows"])["desks"][0]
    assert coin["picks"][0]["id"] == "s0" and coin["picks"][0]["demo"]["trades"] == 0
    assert coin["picks"][1]["demo_position"]["profit_abs"] == 12
    assert demo.overview(reg, m, None, False, False, options)["open_positions"] is None
    assert demo.overview(reg, m, [], True, False, options)["state"] == "syncing"
    m.entries_paused = True
    assert demo.overview(reg, m, [], True, True, options)["rows"][0]["status"] == "paused"


def test_equal_demo_leverage_keeps_liquidation_beyond_the_stop(tmp_path, monkeypatch):
    """Lower leverage for wide stops; new portfolio stop-risk cap must still constrain notional."""
    from AIPortfolio import AIPortfolio

    from aitrader.families import get_family

    pairs = [f"COIN{i}/USDT:USDT" for i in range(10)]
    path = tmp_path / "manifest.json"
    Manifest(sleeves=[sleeve(i, pair) for i, pair in enumerate(pairs)]).save(path)
    st = AIPortfolio({"aitrader": {"manifest_path": str(path), "stake_mode": "equal_demo_margin", "max_leverage": 7},
                      "runmode": RunMode.LIVE, "exchange": {"demo_trading": True}})
    st.wallets = SimpleNamespace(get_total_stake_amount=lambda: 60_000.)
    sl = float(get_family("trend_ema").normalize({})["sl_atr"])
    monkeypatch.setattr(Trade, "get_open_trades", staticmethod(lambda: []), raising=False)

    def entry(atr, price=100.0, max_leverage=25.0):
        st.dp = SimpleNamespace(get_analyzed_dataframe=lambda *args:
                                (pd.DataFrame({"atr": [atr], "at:s0": [atr]}), None),
                                market=lambda _: {"info": {"lotSizeFilter": {"maxMktOrderQty": "1000000"}}})
        lev = st.leverage(pairs[0], None, price, 1.0, max_leverage, "s0", "long")
        stake = st.custom_stake_amount(pairs[0], None, price, 0.0, None, 1e9, lev, "s0", "long")
        return lev, stake

    # Very narrow stop: original margin is legal, 7x remains the ceiling.
    lev, stake = entry(.5 / sl)
    assert lev == 7 and stake == pytest.approx(6000.)
    # Wider stop: lower leverage AND constrain position risk, never buy a fixed notional regardless of stop.
    lev, stake = entry(12.0 / sl)
    assert lev == pytest.approx(1 / (1.25 * 0.12 + 0.03))
    assert stake * lev * .122 == pytest.approx(.998 * 480.)
    long_liq = 100 * (1 - 1 / lev + 0.025)
    assert long_liq < 100 * (1 - 0.12)                    # the stop is hit before the liquidation price
    # Bybit's own maintenance margin from the tiers when the exchange knows it.
    st.dp._exchange = SimpleNamespace(get_maintenance_ratio_and_amt=lambda pair, notional: (0.01, 0.0))
    lev = st.leverage(pairs[0], None, 100.0, 1.0, 25.0, "s0", "long")
    assert lev == pytest.approx(1 / (1.25 * 0.12 + 0.015))
    # Never above what Bybit allows for the pair, never below 1x, and the exchange cap still binds the margin.
    assert entry(1.0 / sl, max_leverage=5)[0] == 5
    assert entry(200.0 / sl)[0] == 1.0
    lev, _ = entry(.5 / sl)
    assert st.custom_stake_amount(pairs[0], None, 100.0, 0.0, None, 5_000., lev, "s0", "long") == pytest.approx(5_000.)

