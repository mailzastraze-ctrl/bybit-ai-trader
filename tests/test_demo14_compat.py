"""Compatibility tests; no approval, no exchange orders, no existing strategy changes."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from aitrader.demo14_data import closed_frame
from aitrader.families import FAMILIES, get_family
from aitrader.families.demo14 import FROZEN, NAME, candidate_rows
from aitrader.research.screen import to_params


def frame(tf, n=1600):
    rng = np.random.default_rng(171)
    c = 100 * np.exp(np.cumsum(rng.normal(0, .035, n)))
    # An isolated extreme and return guarantees a real z=3.5 crossing in the fixture.
    c[600] *= .25
    c[900] *= 4
    return pd.DataFrame({"date": pd.date_range("2024-01-01", periods=n, freq=tf, tz="UTC"),
                         "close": c, "open": c, "high": c * 1.01, "low": c * .99,
                         "volume": rng.uniform(10, 200, n),
                         "quote_turnover": rng.lognormal(12, .9, n)})


def reference(df, i):
    # The frozen prepare.py formulas, intentionally separate from the adapter.
    c = df.close

    def cr(a, b):
        return (a > b) & (a.shift() <= b)

    if i == 1:
        d = c.diff()
        r = 100 - 100 / (1 + d.clip(lower=0).ewm(alpha=1/5, adjust=False).mean()
                         / (-d.clip(upper=0)).ewm(alpha=1/5, adjust=False).mean())
        trend = c.ewm(span=100, adjust=False).mean()
        le, se = cr(r, 25) & (c > trend), cr(-r, -75) & (c < trend)
        lx, sx = cr(r, 45), cr(-r, -55)
    else:
        n, th = (52, 3.5) if i == 0 else (10, 2.5)
        z = (c-c.rolling(n).mean())/c.rolling(n).std(ddof=0)
        le, se, lx, sx = cr(z, -th), cr(-z, -th), cr(z, 0), cr(-z, 0)
        if i == 2:
            q = df.quote_turnover
            filt = (q/q.rolling(48).median()).rolling(3).max() > 1.5
            le &= filt
            se &= filt
    le.iloc[:100] = False
    se.iloc[:100] = False
    en, ex = le.astype(int)-se.astype(int), lx.astype(int)-sx.astype(int)
    return pd.DataFrame({"long_sig": en == 1, "short_sig": en == -1,
                         "exit_long_sig": ex == 1, "exit_short_sig": ex == -1})


@pytest.mark.parametrize("i", range(3))
def test_exact_frozen_signals_and_no_lookahead(i):
    row = candidate_rows()[i]
    p = to_params(row)
    assert p is not None and NAME not in FAMILIES
    assert "beats_luck" not in row
    assert (p["sl_atr"], p["lab_tp"], p["lab_trail"]) == tuple(FROZEN[i][4])
    d = frame(row["timeframe"])
    family = get_family(NAME)
    want = reference(d, i)
    actual = family.populate(d, p)
    pd.testing.assert_frame_equal(actual[want.columns], want)
    assert actual[["long_sig", "short_sig"]].any().any()
    pd.testing.assert_frame_equal(actual.iloc[:700], family.populate(d.iloc[:700], p))
    changed = copy.deepcopy(row)
    changed["params"]["recipe"][0] += 1
    assert to_params(changed) is None


def test_missing_quote_turnover_blocks_only_entries():
    d = frame("4h")
    p = to_params(candidate_rows()[2])
    fam = get_family(NAME)
    orig = fam.populate(d, p)
    bad = fam.populate(d.drop(columns=["quote_turnover"]), p)
    assert not bad[["long_sig", "short_sig"]].any().any()
    pd.testing.assert_frame_equal(orig[["exit_long_sig", "exit_short_sig"]],
                                  bad[["exit_long_sig", "exit_short_sig"]])


def test_quote_turnover_closed_and_not_estimated():
    step = 4 * 3600_000
    end = 400 * step
    rows = [[i*step, "10", "11", "9", "10", "7", str(1000+i)] for i in range(401)]

    def fetch(symbol, interval, until, limit):
        assert (symbol, interval, until, limit) == ("ETHFIUSDT", "240", end-1, 1000)
        return rows[::-1]

    d = closed_frame("ETHFI/USDT:USDT", "4h", end, fetch)
    assert len(d) == 400 and d.quote_turnover.iloc[-1] == 1399
    assert d.quote_turnover.iloc[-1] != d.volume.iloc[-1] * d.close.iloc[-1]
    for invalid in (rows[:399], rows[:200] + rows[201:], [r[:6] for r in rows]):
        with pytest.raises(ValueError):
            closed_frame("ETHFI/USDT:USDT", "4h", end, lambda *args, invalid=invalid: invalid)


def test_existing_roster_untouched():
    path = Path(__file__).resolve().parents[1] / "config" / "demo-approvals.json"
    doc = json.loads(path.read_text())
    approved = doc["approved"]
    removed = (doc.get("removals") or {}).get("retired_from_entries") or {}
    assert all(approved.get(pair) != sid for pair, sid in removed.items())  # SOL: Atlas' strategy since 13.12
    # Compatibility itself cannot approve a substitute configuration.
    for pair, _, sid, *_ in FROZEN:
        assert pair not in approved or approved[pair] == sid or not approved[pair].startswith("demo14-")


def test_host_does_not_change_existing_strategy_or_suppress_protective_exit(monkeypatch):
    from AIPortfolio import AIPortfolio

    from aitrader.ftbase import PortfolioBase

    obj = AIPortfolio({"runmode": "backtest"})
    sentinel = object()
    monkeypatch.setattr(PortfolioBase, "_sleeve_signals", lambda *args: sentinel)
    assert obj._sleeve_signals(None, "X", SimpleNamespace(family="trend_ema"), []) is sentinel
    for family in (NAME, "trend_ema"):
        monkeypatch.setattr(obj, "sleeve_for_trade", lambda trade, family=family: SimpleNamespace(family=family))
        for reason in ("managed_stop", "take_profit", "time_exit", None):
            monkeypatch.setattr(PortfolioBase, "custom_exit", lambda *args, reason=reason, **kwargs: reason)
            actual = obj.custom_exit("X", object(), None, 1, 0)
            assert actual == (None if family == NAME and reason == "time_exit" else reason)


@pytest.mark.parametrize("i", range(3))
def test_host_alignment_on_15m_bars(i):
    from AIPortfolio import AIPortfolio

    row = candidate_rows()[i]
    p = to_params(row)
    tf = row["timeframe"]
    d = frame(tf, 1000)
    base = pd.DataFrame({"date": pd.date_range(d.date.iloc[0],
                        d.date.iloc[-1] + pd.Timedelta(tf) - pd.Timedelta(minutes=15),
                        freq="15min")})
    obj = AIPortfolio({"runmode": "backtest"})
    obj.timeframe = "15m"
    obj.dp = SimpleNamespace(get_pair_dataframe=lambda pair, timeframe: d)
    sleeve = SimpleNamespace(family=NAME, id=row["id"], params=p, timeframe=tf)
    actual = obj._sleeve_signals(base, row["pair"], sleeve, ["date"])
    want = reference(d, i)
    for col in ("long_sig", "short_sig"):
        expected = d.loc[want[col], "date"] + pd.Timedelta(tf) - pd.Timedelta(minutes=15)
        assert list(base.loc[actual[col], "date"]) == list(expected)
    if i == 2:
        obj.dp = SimpleNamespace(get_pair_dataframe=lambda pair, timeframe: d.drop(columns=["quote_turnover"]))
        missing = obj._sleeve_signals(base, row["pair"], sleeve, ["date"])
        assert not missing[["long_sig", "short_sig"]].any().any()
        pd.testing.assert_frame_equal(actual[["exit_long_sig", "exit_short_sig"]],
                                      missing[["exit_long_sig", "exit_short_sig"]])


def test_sigcheck_reads_native_quote_turnover():
    from aitrader.observe import exchange_frames

    row = candidate_rows()[2]
    d = frame("4h", 1000)
    p = to_params(row)
    sleeve = SimpleNamespace(family=NAME, id=row["id"], params=p, timeframe="4h", pairs=[row["pair"]])
    raw = [[int(x.date.timestamp() * 1000), x.open, x.high, x.low, x.close, x.volume, x.quote_turnover]
           for x in d.itertuples()]
    now = (d.date.iloc[-1] + pd.Timedelta(hours=4)).to_pydatetime()
    result = exchange_frames([sleeve], [row["pair"]], now=now, fetch=lambda *args: raw[::-1])
    expected = reference(d, 2)
    assert result[row["pair"]]["source"] == "exchange"
    assert len(result[row["pair"]]["data"]) == int(expected.long_sig.sum() + expected.short_sig.sum())
    missing = exchange_frames([sleeve], [row["pair"]], now=now, fetch=lambda *args: [r[:6] for r in raw])
    assert row["pair"] not in missing


@pytest.mark.parametrize("short", [False, True])
def test_same_candle_entry_and_exit_uses_position_state(monkeypatch, short):
    from AIPortfolio import AIPortfolio

    from aitrader.ftbase import PortfolioBase

    row = candidate_rows()[1]
    sid = row["id"]
    sleeve = SimpleNamespace(family=NAME, id=sid, timeframe="6h", sides=["long", "short"])
    obj = AIPortfolio({"runmode": "backtest"})
    obj.timeframe = "15m"
    yes, no = pd.Series([True]), pd.Series([False])
    ls, ss = (no, yes) if short else (yes, no)
    # Flat, same-side entry is valid despite a coincident exit.
    a, b = obj._own_entry_rule(sleeve, ls, ss, ls, ss)
    assert a.equals(ls) and b.equals(ss)
    side = "short" if short else "long"
    raw = f"{'xs' if short else 'xl'}:{sid}"
    candle = pd.Timestamp("2026-01-01 05:45", tz="UTC")
    df = pd.DataFrame({"date": [candle], "enter_tag": [sid], f"enter_{side}": [1],
                       f"exit_{side}": [1], raw: [True]})
    monkeypatch.setattr(PortfolioBase, "populate_exit_trend", lambda self, d, metadata: d)
    out = obj.populate_exit_trend(df, {"pair": row["pair"]})
    assert out[f"exit_{side}"].iloc[0] == 0 and bool(out[raw].iloc[0])
    # Exact trade position state, evaluated by the same host callback as real execution.
    monkeypatch.setattr(obj, "sleeve_for_trade", lambda trade: sleeve)
    monkeypatch.setattr(PortfolioBase, "should_exit",
                        lambda self, trade, rate, current_time, *, enter, exit_, **kw: (enter, exit_, kw),
                        raising=False)
    obj.dp = SimpleNamespace(get_analyzed_dataframe=lambda pair, tf: (out, None))
    close = candle + pd.Timedelta(minutes=15)
    trade = SimpleNamespace(pair=row["pair"], enter_tag=sid, is_short=short,
                            open_date_utc=close - pd.Timedelta(hours=6))
    assert obj.should_exit(trade, 100, close, enter=True, exit_=False, force_stoploss=.01) == (
        False, True, {"force_stoploss": .01})
    trade.open_date_utc = close
    assert obj.should_exit(trade, 100, close, enter=True, exit_=True) == (True, False, {})
    # Existing strategy still sees exactly the arguments originally passed to Freqtrade.
    trade.enter_tag = "old"
    assert obj.should_exit(trade, 100, close, enter=True, exit_=True) == (True, True, {})
    # Opposing entries are never both permitted.
    a, b = obj._own_entry_rule(sleeve, yes, yes, no, no)
    assert not a.any() and not b.any()
