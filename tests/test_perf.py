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


def test_only_the_systems_trades_since_the_clean_start(tmp_path):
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
