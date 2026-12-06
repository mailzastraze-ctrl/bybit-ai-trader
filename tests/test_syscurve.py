"""The system's curve hour by hour (owner, 06.12): closed trades plus open positions marked to market on
every candle, and the deepest point inside each candle – so a dip between two closes is visible."""

from datetime import UTC, datetime

import pytest

from aitrader.registry import Registry
from aitrader.web import chart, syscurve

H = 3_600_000
T0 = int(datetime(2026, 12, 1, 12, tzinfo=UTC).timestamp() * 1000)


def candles_of(rows_by_symbol):
    def fetch(sym, interval, end_ms, limit):
        rows = rows_by_symbol.get(sym, [])
        return [r for r in rows if end_ms is None or r[0] <= end_ms][-limit:]
    return fetch


def trade(reg, tid, tag, pair, opened, closed, pnl, short=False, rate=100.0, amount=10.0):
    reg.upsert("live_trades", {"trade_id": tid, "sleeve_id": tag, "pair": pair, "is_short": int(short),
                               "open_date": opened, "close_date": closed, "open_rate": rate, "close_rate": rate,
                               "profit_ratio": 0.0, "profit_abs": pnl, "exit_reason": "exit_signal",
                               "leverage": 2.0, "stake_amount": rate * amount / 2,
                               "raw": {"amount": amount}}, key="trade_id")


@pytest.fixture(autouse=True)
def _fresh_cache():
    chart._cache.clear()
    syscurve._cache.clear()
    yield
    chart._cache.clear()


def test_open_position_is_marked_every_hour_and_its_dip_inside_the_hour_counts(tmp_path):
    reg = Registry(tmp_path / "db.sqlite")
    trade(reg, 1, "uni-x", "XCURVE/USDT:USDT", "2026-12-01 12:30:00", "2026-12-01 15:10:00", 50.0)
    trade(reg, 2, "manual-uni-x", "XCURVE/USDT:USDT", "2026-12-01 12:30:00", "2026-12-01 13:10:00", -999.0)  # by hand
    rows = {"XCURVEUSDT": [[T0, 100, 101, 99, 101, 1], [T0 + H, 101, 101, 90, 95, 1],
                           [T0 + 2 * H, 95, 105, 94, 104, 1], [T0 + 3 * H, 104, 107, 103, 106, 1],
                           [T0 + 4 * H, 106, 106, 106, 106, 1]]}
    start = datetime(2026, 12, 1, 12, tzinfo=UTC)
    now = datetime(2026, 12, 1, 16, 30, tzinfo=UTC)
    c = syscurve.build(reg, [], "1h", now=now, fetch=candles_of(rows), start=start)
    pts = {p[0]: p for p in c["points"]}
    fee = syscurve.FEE
    assert pts[T0][1:4] == [0.0, 0.0, 0.0]                                   # not in the market yet
    assert pts[T0 + H][3] == round(10 * 1 - fee * 10 * 201, 2)                # 12:00 candle closed at 101
    assert pts[T0 + H][4] == pts[T0 + H][1]                                   # entered inside that candle
    dip = pts[T0 + 2 * H]
    assert dip[1] == round(10 * -5 - fee * 10 * 195, 2) and dip[5] == 1      # 13:00 candle closed at 95
    assert dip[4] == round(10 * -10 - fee * 10 * 190, 2)                      # its low was 90
    assert pts[T0 + 4 * H][1:4] == [50.0, 50.0, 0.0]                          # closed at 15:10 with +50
    assert c["points"][-1][0] == int(now.timestamp() * 1000) and c["points"][-1][1] == 50.0
    assert c["closed"] == 1 and c["missing"] == [] and c["trades"][0]["coin"] == "XCURVE"


def test_short_open_now_and_missing_candles(tmp_path):
    reg = Registry(tmp_path / "db.sqlite")
    start = datetime(2026, 12, 1, 12, tzinfo=UTC)
    now = datetime(2026, 12, 1, 14, 20, tzinfo=UTC)
    rows = {"YCURVEUSDT": [[T0, 100, 100, 100, 100, 1], [T0 + H, 100, 112, 99, 110, 1], [T0 + 2 * H, 110, 111, 108, 109, 1]]}
    open_trades = [{"trade_id": 7, "enter_tag": "uni-y", "pair": "YCURVE/USDT:USDT", "is_short": True,
                    "open_date": "2026-12-01 12:00:00", "open_rate": 100.0, "amount": 5.0, "leverage": 2.0,
                    "profit_abs": -46.0, "nr_of_successful_entries": 1},
                   {"trade_id": 8, "enter_tag": "uni-z", "pair": "ZNONE/USDT:USDT", "is_short": False,
                    "open_date": "2026-12-01 12:00:00", "open_rate": 1.0, "amount": 5.0, "profit_abs": 0.0,
                    "nr_of_successful_entries": 1}]
    c = syscurve.build(reg, open_trades, "1h", now=now, fetch=candles_of(rows), start=start)
    pts = {p[0]: p for p in c["points"]}
    fee = syscurve.FEE
    flat = -fee * 5 * 2                                                       # ZNONE: no candles, stays at entry
    assert pts[T0 + 2 * H][3] == round(-5 * 10 - fee * 5 * 210 + flat, 2)     # short, 13:00 candle closed at 110
    assert pts[T0 + 2 * H][4] == round(-5 * 12 - fee * 5 * 212 + flat, 2)     # its high was 112
    last = c["points"][-1]
    assert last[1] == -46.0 and last[3] == -46.0 and last[5] == 2             # now: the bot's own open P&L
    assert last[4] <= last[1]
    assert c["missing"] == ["ZNONE"] and c["open"] == 2


def test_rejects_unknown_step(tmp_path):
    with pytest.raises(ValueError):
        syscurve.build(Registry(tmp_path / "db.sqlite"), [], "3h")
