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
