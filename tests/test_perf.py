"""The system's own result (owner, 29.11): only its own trades since the clean start, never the
account balance (other projects on the same demo key move it), no trades from before the fixes."""

from pathlib import Path

from aitrader import perf
from aitrader.registry import Registry
from aitrader.settings import Settings


def trade(reg, tid, tag, opened, closed, pnl, short=True, reason="exit_signal"):
    reg.upsert("live_trades", {"trade_id": tid, "sleeve_id": tag, "pair": "BTC/USDT:USDT", "is_short": int(short),
                               "open_date": opened, "close_date": closed, "open_rate": 1.0, "close_rate": 1.0,
                               "profit_ratio": 0.0, "profit_abs": pnl, "exit_reason": reason, "stake_amount": 100.0},
               key="trade_id")


def test_only_the_systems_trades_since_the_clean_start(tmp_path, monkeypatch):
    monkeypatch.setenv("SYSTEM_SINCE", perf.SYSTEM_SINCE)  # the filter rules, on the November stage's trades
    s = Settings(data_dir=tmp_path, app_dir=Path(__file__).resolve().parents[1])
    s.ensure_dirs()
    reg = Registry(s.registry_path)
    trade(reg, 1, "core-tsmom-4h-30d", "2026-11-23 04:00:00", "2026-11-23 15:56:00", -27.3, reason="force_exit")  # previous stage
    trade(reg, 2, "b-rsi", "2026-11-23 12:00:00", "2026-11-24 10:00:00", 59.3)              # before the experiment started
    trade(reg, 3, "exec-test-1", "2026-11-24 10:00:00", "2026-11-24 10:01:00", 0.0)          # order test
    trade(reg, 28, "b-guest", "2026-11-23 17:12:00", "2026-11-23 17:15:00", -3.0)            # made by the defect fixed in #33
    trade(reg, 4, "b-tsmom", "2026-11-24 09:00:00", "2026-11-26 00:17:00", -52.5, reason="stoploss_on_exchange")
    trade(reg, 5, "b-rsi", "2026-11-26 03:00:00", "2026-11-27 15:00:00", 26.7)
    trade(reg, 6, "b-rsi", "2026-11-27 16:00:00", "2026-11-28 06:00:00", 14.4, short=False)
    trade(reg, 7, "b-rsi", "2026-11-28 02:00:00", "2026-11-28 12:54:00", -66.9, reason="stoploss_on_exchange")
    reg.kv_set("perf_exclude", {"7": "test: excluded by hand"})
    reg.upsert("equity", {"ts": "2026-11-23T15:50", "equity": 50_000.0, "free": 0.0, "open_trades": 0}, key="ts")
    rows = perf.system_trades(reg)
    assert [r["trade_id"] for r in rows] == [4, 5, 6]
    open_trades = [{"enter_tag": "b-x", "open_date": "2026-11-28 20:00:00", "profit_abs": 10.0},
                   {"enter_tag": "exec-test-2", "open_date": "2026-11-28 20:00:00", "profit_abs": 99.0}]
    sm = perf.summary(rows, open_trades, base=50_000.0)
    assert (sm["closed"], sm["wins"], sm["pnl"], sm["open"], sm["open_pnl"], sm["total"]) == (3, 2, -11.4, 1, 10.0, -1.4)
    assert sm["pf"] == round(41.1 / 52.5, 2) and sm["max_dd"] == 52.5 and sm["pct"] == round(-1.4 / 50_000, 5)
    assert [p[1] for p in sm["curve"]] == [0.0, -52.5, -25.8, -11.4, -1.4]  # start, closes, open trades now
    assert sm["by_side"] == {"long": {"n": 1, "pnl": 14.4}, "short": {"n": 2, "pnl": -25.8}}
    ov = perf.overview(reg, open_trades)
    assert ov["base"] == 50_000.0 and ov["excluded"] == 5 and ov["closed"] == 3


def test_results_panel_uses_actual_demo_positions_and_the_exact_admitted_assignments(tmp_path):
    reg = Registry(tmp_path / "db.sqlite")
    a, b, c = "A/USDT:USDT", "B/USDT:USDT", "C/USDT:USDT"
    good = {"id": "uni-a", "A": {"tpm": 1.2, "pf": 2.0, "dd": 12.3}, "B": {"trades": 3, "pf": 1.5}}
    other = {"id": "uni-b", "A": {"tpm": 55.0, "pf": 8.0, "dd": 15.0}}
    reg.kv_set("universe_screen", {"coins": {a: [other, good], b: [other], c: [other]}})
    book = {"manifest_loaded": True, "state": "ready", "rows": [
        {"id": "uni-a", "pair": a, "coin": "A", "admits_entry": True, "timeframe": "4h", "method": "MACD"},
        {"id": "owner", "pair": b, "coin": "B", "admits_entry": True, "method": "Bollinger"},
        {"id": "uni-b", "pair": c, "coin": "C", "admits_entry": False, "method": "MACD"},
    ]}
    system = perf.summary([], [
        {"enter_tag": "uni-a", "profit_abs": 88.0, "nr_of_successful_entries": 1},
        # Unfilled entries can still have a requested quantity.
        {"enter_tag": "owner", "profit_abs": 44.0, "amount": 300.0, "nr_of_successful_entries": 0},
        {"enter_tag": "exec-test-1", "profit_abs": 999.0, "nr_of_successful_entries": 1},
    ])
    system["manual"] = {"n": 1, "pnl": -27.6}
    co = perf.company(reg, system, book, positions_available=True)
    demo = co["demo"]
    assert set(co) == {"demo", "roster_confirmed", "rows", "tested"}
    assert (demo["closed"], demo["closed_pnl"], demo["open_positions"], demo["open_pnl"]) == (0, 0, 1, 88)
    assert demo["pf"] is None and demo["closed_drawdown"] is None and (demo["outside_count"], demo["outside_pnl"]) == (1, -27.6)
    assert co["tested"] == 1 and [row["coin"] for row in co["rows"]] == ["A", "B"]
    assert co["rows"][0]["test"] == {"trades_month": 1.2, "pf": 2.0, "drawdown_pct": 12.3,
                                       "recent_trades": 3, "recent_pf": 1.5}
    assert co["rows"][1]["test"] is None
    unavailable = perf.company(reg, system, {**book, "state": "offline"}, positions_available=False)
    assert unavailable["rows"] == [] and not unavailable["roster_confirmed"]
    assert unavailable["demo"]["open_pnl"] is None and unavailable["demo"]["open_positions"] is None
    assert unavailable["demo"]["closed_pnl"] == 0
    assert perf.entry_filled({"nr_of_successful_entries": 0,
                             "orders": [{"ft_is_entry": True, "filled": 2.0}]})


def test_statistics_start_at_the_first_trade_of_the_current_setup(tmp_path, monkeypatch):
    """Owner, 06.12: «Должна начинаться точнее, со сделки mnt — это первая в данном проекте (данной конфигурации)»."""
    monkeypatch.delenv("SYSTEM_SINCE", raising=False)
    monkeypatch.setattr(perf, "_SINCE_CACHE", [1e18, None])           # no start over recorded
    assert perf.since().isoformat() == "2026-12-04T18:00:00+00:00"
    reg = Registry(tmp_path / "db.sqlite")
    trade(reg, 84, "owner-uma-2h-bb20-275", "2026-12-03 01:40:00", "2026-12-03 12:10:00", -924.2)   # before MNT
    trade(reg, 85, "uni-mnt", "2026-12-04 18:00:02", "2026-12-04 22:47:06", 1426.48)              # the first one
    trade(reg, 86, "owner-uma-2h-bb20-275", "2026-12-04 23:00:00", "2026-12-05 12:55:00", -1311.64)
    assert [r["trade_id"] for r in perf.system_trades(reg)] == [85, 86]
    later = perf.parse_dt("2026-12-05T00:00:00Z")
    monkeypatch.setattr(perf, "_SINCE_CACHE", [1e18, later])          # a later start over still moves it later
    assert perf.since() == later
