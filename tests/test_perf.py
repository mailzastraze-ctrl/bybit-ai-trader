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


def test_company_panel_promise_of_history_next_to_the_demo(tmp_path):
    """Owner, 29.11: the averages the company of traded strategies promises (trades a month, PF,
    return, drawdown), with those that beat luck apart, next to the demo's facts."""
    s = Settings(data_dir=tmp_path, app_dir=Path(__file__).resolve().parents[1])
    s.ensure_dirs()
    reg = Registry(s.registry_path)
    reg.upsert("equity", {"ts": "2026-11-29T10:00", "equity": 50_000.0, "free": 0.0, "open_trades": 0}, key="ts")
    a = {"id": "uni-a", "A": {"tpm": 2.0, "pf": 2.0, "win": 50.0, "dd": 10.0}, "cagr": 20.0, "beats_luck": True}
    b = {"id": "uni-b", "A": {"tpm": 4.0, "pf": 1.5, "win": 60.0, "dd": 20.0}, "cagr": 30.0, "beats_luck": False}
    reg.kv_set("universe_screen", {"ts": "t", "coins": {"A/USDT:USDT": [a], "B/USDT:USDT": [b]}})
    reg.upsert("strategies", {"id": "wf", "experiment_id": "", "family": "rsi_revert", "params": {}, "pairs": [], "sides": [],
                              "stage": "exploration", "score": 1.0, "oos": {"profit_factor": 1.2, "win_rate": 0.7}, "gates": {},
                              "live": {}, "created": "x", "updated": "x", "stage_since": "x", "history": []})
    reg.kv_set("desks", {"epoch": 2, "updated": "u", "coins": {
        "A/USDT:USDT": {"pair": "A/USDT:USDT", "strategy": "uni-a", "per_month": 2.0},
        "B/USDT:USDT": {"pair": "B/USDT:USDT", "strategy": "uni-b", "per_month": 4.0},
        "C/USDT:USDT": {"pair": "C/USDT:USDT", "strategy": "wf", "per_month": 1.0, "max_dd": 0.05}}})
    system = {"since": "2026-11-23T15:57:00Z", "closed": 26, "pf": 0.96, "win_rate": 0.654, "total": -16.2, "max_dd": 315.0,
              "avg_win": 24.7, "avg_loss": -51.3}
    co = perf.company(reg, system, risk=0.001)
    al, lu, de = co["all"], co["lucky"], co["demo"]
    assert co["coins"] == 3 and co["luck_ok"] == 1 and al["strategies"] == 3 and lu["strategies"] == 1
    assert al["trades_month"] == 7.0 and al["risk_usdt"] == 50.0
    # expected R per trade (1−p)(PF−1): a 0.5, b 0.2, wf 0.06 → per month 2·0.5 + 4·0.2 + 1·0.06 = 1.86 R
    assert al["month_usdt"] == round(1.86 * 50) and al["r_per_trade"] == round(1.86 / 7, 3)
    assert lu["month_usdt"] == 50 and lu["pf_median"] == 2.0 and al["dd95_usdt"] >= al["dd_median_usdt"] > 0
    assert de["closed"] == 26 and de["pf"] == 0.96 and de["trades_month"] > 26 and de["max_dd_pct"] == round(315 / 50_000, 4)


def test_company_green_projection_uses_manifest_not_frozen_desks(tmp_path):
    s = Settings(data_dir=tmp_path, app_dir=Path(__file__).resolve().parents[1])
    s.ensure_dirs()
    reg = Registry(s.registry_path)
    a, b = "A/USDT:USDT", "B/USDT:USDT"
    def candidate(sid, tpm, green=True):
        return {"id": sid, "A": {"tpm": tpm, "pf": 2, "win": 50, "dd": 10}, "beats_luck": green}
    reg.kv_set("universe_screen", {"ts": "same", "coins": {
        a: [candidate("old", 20, False), candidate("winner", 2), candidate("reserve", 100)],
        b: [candidate("new-coin", 3)]}})
    reg.kv_set("desks", {"updated": "same", "coins": {a: {"strategy": "old"}}})
    co = perf.company(reg, active={(a, "winner"), (b, "new-coin")})
    assert co["active_count"] == co["active_covered"] == co["lucky"]["strategies"] == 2
    assert co["lucky"]["trades_month"] == 5
    assert co["all"]["trades_month"] == 20
    # Cache invalidation must follow the manifest even when the research timestamp is unchanged.
    co = perf.company(reg, active={(a, "winner")})
    assert co["lucky"]["trades_month"] == 2
    co = perf.company(reg, active=set())
    assert co["active_count"] == 0 and co["lucky"] is None
