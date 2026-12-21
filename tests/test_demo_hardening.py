"""Regression contracts for the 21 Dec Demo execution and trade attribution audit."""
from datetime import UTC, datetime
from types import SimpleNamespace

import numpy as np
import pandas as pd

from aitrader import demo_risk, trade_audit
from aitrader.manifest import Manifest, Sleeve


def test_market_quantity_cap_and_risk_budget(tmp_path, monkeypatch):
    from AIPortfolio import AIPortfolio
    from freqtrade.persistence import Trade

    pair = "MNT/USDT:USDT"
    path = tmp_path / "manifest.json"
    Manifest(sleeves=[Sleeve(id="mnt", family="trend_ema", params={"sl_atr": 2},
                             pairs=[pair], stage="production")]).save(path)
    st = AIPortfolio({"runmode": "live", "exchange": {"demo_trading": True},
                     "aitrader": {"manifest_path": str(path), "stake_mode": "equal_demo_margin",
                                  "max_open_risk": .08, "max_side_risk": .04}})
    st.bot_start()
    st.wallets = SimpleNamespace(get_total_stake_amount=lambda: 100000.)
    market = {"info": {"lotSizeFilter": {"maxMktOrderQty": "50000", "qtyStep": "1"}}}
    st.dp = SimpleNamespace(market=lambda p: market, get_analyzed_dataframe=lambda p, tf:
                            (pd.DataFrame({"at:mnt": [.01], "atr": [.01]}), None))
    monkeypatch.setattr(Trade, "get_open_trades", staticmethod(lambda: []), raising=False)
    now = datetime(2026, 12, 21, tzinfo=UTC)
    stake = st.custom_stake_amount(pair, now, 1., 1., None, 100000., 7., "mnt", "short")
    assert 0 < stake * 7 <= 49000
    assert st.confirm_trade_entry(pair, "limit", stake * 7, 1., "GTC", now, "mnt", "short")
    assert not st.confirm_trade_entry(pair, "limit", 181619, 1., "GTC", now, "mnt", "short")
    monkeypatch.setattr(Trade, "get_open_trades", staticmethod(lambda: [
        SimpleNamespace(pair="OTHER", is_short=True, open_rate=1., amount=100000.,
                        stake_amount=100000., leverage=1., stop_loss=1.05)]), raising=False)
    assert st.custom_stake_amount(pair, now, 1., 1., None, 100000., 7., "mnt", "short") == 0
    assert not st.confirm_trade_entry(pair, "limit", 1., 1., "GTC", now, "mnt", "short")
    st.dp.market = lambda p: None
    assert st.custom_stake_amount(pair, now, 1., 1., None, 100000., 7., "mnt", "short") == 0


def test_correlations_aligned_by_time_and_missing_conservative():
    times = pd.date_range("2026-12-01", periods=200, freq="h", tz="UTC")
    a = pd.Series(np.sin(np.arange(200)), index=times)
    assert demo_risk.correlation_penalty(a, [(a, 100)], 100) == 2
    assert demo_risk.correlation_penalty(a, [(-a, 100)], 100) == 1
    shifted = a.copy()
    shifted.index += pd.Timedelta(days=30)
    assert demo_risk.correlation_penalty(a, [(shifted, 100)], 100) == 2
    dates = pd.date_range("2026-12-01", periods=12, freq="15min", tz="UTC")
    df = pd.DataFrame({"date": dates, "close": np.arange(12) + 1}).drop(index=7)
    assert demo_risk.aligned_hourly_returns(df, dates[-1] + pd.Timedelta(minutes=15)).empty


def test_trade_audit_weighted_exit_and_regime_no_future_leak():
    h = 3600000
    entry = 1000 * h
    btc = {entry - i*h: 100 - i*.1 for i in range(1, 170)}
    assert trade_audit.regime(btc, entry) == "bull"
    btc[entry] = 1.0
    assert trade_audit.regime(btc, entry) == "bull"
    raw = {"is_short": True, "initial_stop_loss_abs": 105, "stop_loss_abs": 105,
           "orders": [{"ft_is_entry": False, "filled": 50, "safe_price": 105, "order_filled_timestamp": 1},
                      {"ft_is_entry": False, "filled": 150, "safe_price": 106, "order_filled_timestamp": 20001}]}
    r = trade_audit.audit({"trade_id": 1, "is_short": True, "pair": "MNT", "sleeve_id": "x",
                           "open_rate": 100, "profit_abs": -1170, "exit_reason": "stoploss_on_exchange", "raw": raw}, {})
    assert r["weighted_exit"] == 105.75 and r["split_adverse_quote"] == 150
    assert r["gross"] == -1150 and r["gross_minus_net"] == 20
    assert r["exit_span_s"] == 20 and r["outcome"] == "loss"
    assert trade_audit.summarize([r])["all"]["net"] == -1170
