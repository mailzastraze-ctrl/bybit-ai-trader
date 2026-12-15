"""scripts/demo_results.py – the system's closed demo trades per strategy, group and week (owner, 14.12.2026:
«проведи анализ и краткий вывод общих результатов»): the same trades as the control room, nothing else."""
import datetime as dt
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "demo_results.py"
if not SCRIPT.exists():  # the Freqtrade image mounts tests/ but not scripts/
    pytest.skip("scripts/ not mounted", allow_module_level=True)


def _load():
    spec = importlib.util.spec_from_file_location("demo_results", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_counts_only_the_systems_trades_since_the_setup_start(tmp_path):
    from aitrader.registry import Registry

    mod = _load()
    reg = Registry(tmp_path / "r.sqlite")
    reg.upsert("equity", {"ts": "2026-12-04T17:00", "equity": 50_000.0, "free": 50_000.0, "open_trades": 0}, key="ts")
    rows = [
        (1, "uni-eb93b51347", "MNT/USDT:USDT", 1, "2026-12-05T10:00:00Z", "2026-12-06T10:00:00Z", 900.0, "roi"),
        (2, "uni-eb93b51347", "MNT/USDT:USDT", 0, "2026-12-08T10:00:00Z", "2026-12-08T20:00:00Z", -300.0, "stop_loss"),
        (3, "demo-year-core-v1", "CORE/USDT:USDT", 1, "2026-12-12T10:00:00Z", "2026-12-13T10:00:00Z", 450.0, "exit_signal"),
        (4, "manual-uni-9a82e0b46f", "BNB/USDT:USDT", 0, "2026-12-09T10:00:00Z", "2026-12-09T12:00:00Z", -99.0, "manual"),
        (5, "exec-test", "BTC/USDT:USDT", 0, "2026-12-09T10:00:00Z", "2026-12-09T12:00:00Z", -1.0, "test"),
        (6, "uni-9a82e0b46f", "BNB/USDT:USDT", 0, "2026-12-01T10:00:00Z", "2026-12-02T12:00:00Z", 77.0, "roi"),
    ]
    for tid, sid, pair, short, od, cd, pnl, why in rows:
        reg.upsert("live_trades", {"trade_id": tid, "sleeve_id": sid, "pair": pair, "is_short": short, "open_date": od,
                                   "close_date": cd, "profit_abs": pnl, "profit_ratio": pnl / 5000, "exit_reason": why},
                   key="trade_id")
    approvals = {"approved": {"MNT/USDT:USDT": "uni-eb93b51347", "CORE/USDT:USDT": "demo-year-core-v1"},
                 "year_experiment": {"approved": {"CORE/USDT:USDT": "demo-year-core-v1"}},
                 "coins": {"MNT/USDT:USDT": [{"id": "uni-eb93b51347", "timeframe": "2h", "name": "MACD + ADX",
                                               "family": "external_frozen", "A": {"pf": 2.66, "win": 47.7}}],
                           "CORE/USDT:USDT": [{"id": "demo-year-core-v1", "timeframe": "4h", "name": "MACD / ADX",
                                                "family": "demo_year_frozen", "A": {"pf": 3.09, "win": 52.5}}]}}
    r = mod.build(reg, approvals, now=dt.datetime(2026, 12, 14, 12, tzinfo=dt.UTC))
    assert r["closed"] == 3 and r["pnl"] == 1050.0 and r["base"] == 50_000.0 and r["pct"] == 2.1
    assert r["pf"] == 4.5 and r["max_dd"] == 300.0 and r["manual"] == {"n": 1, "pnl": -99.0}
    by = {s["id"]: s for s in r["strategies"]}
    assert set(by) == {"uni-eb93b51347", "demo-year-core-v1"}
    assert by["uni-eb93b51347"]["pnl"] == 600.0 and by["uni-eb93b51347"]["pf"] == 3.0
    assert by["uni-eb93b51347"]["group"] == "архивный чемпион" and by["uni-eb93b51347"]["exam"]["pf"] == 2.66
    assert by["demo-year-core-v1"]["group"] == "эксперимент 12.12" and by["demo-year-core-v1"]["active"]
    assert sum(w["trades"] for w in r["weeks"]) == 3
    text = mod.report(r, "test")
    assert "Закрытых сделок: **3**" in text and "MACD / ADX" in text


def _fill(side, filled, avg, ts, tag=None):
    return {"ft_order_side": side, "ft_is_entry": False, "ft_order_tag": tag, "filled": filled, "average": avg,
            "safe_price": avg, "order_filled_timestamp": ts}


def test_exit_execution_against_the_stop_price(tmp_path):
    """Owner, 15.12.2026: «Контроль сделок должен быть постоянным … если убыль то только чётко по правилам стратегии».
    Every exit's pieces, seconds and – for a stop – the average exit price of all pieces against the stop's price."""
    from aitrader.registry import Registry

    mod = _load()
    reg = Registry(tmp_path / "r.sqlite")
    entry = {"ft_order_side": "buy", "ft_is_entry": True, "filled": 3_921_560, "average": 0.008666,
             "order_filled_timestamp": 1797300000000}
    # the stored stop_loss_abs of a trade stopped in pieces is next to the entry (Freqtrade's recalculation), not the stop
    sign = {"is_short": False, "stop_loss_abs": 0.008657, "exit_reason": "sold_on_exchange", "orders": [
        entry, _fill("stoploss", 1_000_000, 0.008469, 1797321905863),
        _fill("sell", 1_000_000, 0.008434, 1797321914113, "emergency_exit"),
        _fill("sell", 1_000_000, 0.008447, 1797321914220), _fill("sell", 921_560, 0.008447, 1797321914341)]}
    core = {"is_short": True, "stop_loss_abs": 0.00549, "exit_reason": "sold_on_exchange", "orders": [
        {"ft_order_side": "sell", "ft_is_entry": True, "filled": 4_500_000, "average": 0.00563,
         "order_filled_timestamp": 1797250000000},
        _fill("stoploss", 810_000, 0.00549, 1797355866654), _fill("buy", 810_000, 0.00549, 1797355873689, "emergency_exit"),
        *[_fill("buy", q, 0.00549, 1797355879000 + i) for i, q in enumerate((810_000, 810_000, 810_000, 450_000))]]}
    mnt = {"is_short": True, "stop_loss_abs": 0.25, "exit_reason": "exit_signal",
           "orders": [_fill("buy", 100_000, 0.2394, 1797088423095, "exit_signal")]}
    rows = [(103, "demo-year-sign-v1", "SIGN/USDT:USDT", 0, "2026-12-15T08:05:14Z", -879.02, "stoploss_on_exchange", sign),
            (100, "demo-year-core-v1", "CORE/USDT:USDT", 1, "2026-12-15T17:31:12Z", 610.8, "stoploss_on_exchange", core),
            (99, "uni-eb93b51347", "MNT/USDT:USDT", 1, "2026-12-15T10:00:00Z", 1283.43, "exit_signal", mnt),
            (98, "manual-uni-eb93b51347", "MNT/USDT:USDT", 1, "2026-12-15T11:00:00Z", -5.0, "sold_on_exchange", mnt)]
    for tid, sid, pair, short, cd, pnl, why, raw in rows:
        reg.upsert("live_trades", {"trade_id": tid, "sleeve_id": sid, "pair": pair, "is_short": short,
                                   "open_date": "2026-12-14T12:00:00Z", "close_date": cd, "profit_abs": pnl,
                                   "exit_reason": why, "raw": raw}, key="trade_id")
    trades = [{"trade_id": t} for t in (103, 100, 99)]  # the system's trades: the manual one is not among them
    e = mod.exit_execution(reg, trades)
    by = {x["trade_id"]: x for x in e["trades"]}
    assert set(by) == {103, 100, 99}
    s = by[103]
    assert s["pieces"] == 4 and s["bybit_pieces"] == 2 and s["seconds"] == 8.5 and s["amount"] == 3_921_560
    assert s["stop"] == 0.008469 and s["stop_source"] == "first_piece"
    assert s["beyond_stop_usd"] == pytest.approx(77.3, abs=0.1) and s["beyond_stop_pct"] == pytest.approx(0.233, abs=0.001)
    c = by[100]
    assert c["pieces"] == 6 and c["bybit_pieces"] == 4 and c["beyond_stop_usd"] == 0.0 and c["amount"] == 4_500_000
    assert by[99]["stop"] is None and by[99]["beyond_stop_usd"] is None and by[99]["pieces"] == 1
    assert e["stop_exits"] == 2 and e["split"] == 2 and e["max_pieces"] == 6 and e["worst"]["trade_id"] == 103
    assert e["beyond_stop_usd"] == pytest.approx(77.3, abs=0.1)
    text = mod.execution_report(e)
    assert "## Исполнение выходов" in text and "хуже на 77,27 $" in text and "ровно по цене стопа" in text
    assert "0,008469 *" in text
    assert "стоп на бирже" in text and "сигнал выхода" in text


def test_stop_reference_one_fill_and_the_orders_own_stop_price():
    mod = _load()
    one = [_fill("stoploss", 100.0, 1.3347, 1)]
    assert mod._stop_reference({"stop_loss_abs": 1.3347}, one) == (1.3347, "stop_loss_abs")
    two = [{**_fill("stoploss", 50.0, 0.239, 1), "stop_price": 0.2385}, _fill("buy", 50.0, 0.2406, 2)]
    assert mod._stop_reference({"stop_loss_abs": 0.2286}, two) == (0.2385, "stop_price")
    assert mod._stop_reference({}, [_fill("sell", 1.0, 2.0, 1, "exit_signal")]) == (0.0, None)
