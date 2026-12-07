"""Backtest history of every strategy (owner, 29.11.2026: "proper charts and trade histories of every
strategy on the backtest"): the engine re-runs each universe configuration over its whole record
(screener/history.js, desk-history.yml), the server keeps every trade and the equity curve, and the
control room shows the figures, the curve and the trade list – plus the TradFi lane's Freqtrade year."""

import json
import math
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from aitrader import lab
from aitrader.registry import Registry
from aitrader.research import universe
from aitrader.settings import Settings
from aitrader.util import iso
from aitrader.web import chart, desks_api

ROOT = Path(__file__).resolve().parents[1]
AAA, BBB, XAU = "AAA/USDT:USDT", "BBB/USDT:USDT", "XAU/USDT:USDT"
DAY = 86_400_000


def _ms(s: str) -> int:
    from datetime import datetime
    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000)


@pytest.fixture
def reg(tmp_path, monkeypatch):
    monkeypatch.delenv("DEMO_MODE", raising=False)
    s = Settings(data_dir=tmp_path, app_dir=ROOT)
    s.ensure_dirs()
    return Registry(s.registry_path)


def series(n=3000, seed=3):
    random.seed(seed)
    t0, iv = 1_700_000_000_000, 4 * 3_600_000
    c, p = [], 100.0
    for i in range(n):
        p *= math.exp(0.02 * math.sin(i / 40) + random.gauss(0, 0.01))
        c.append(p)
    o = [c[0], *c[:-1]]
    return {"t": [t0 + i * iv for i in range(n)], "o": o, "h": [max(a, b) * 1.004 for a, b in zip(o, c, strict=True)],
            "l": [min(a, b) * 0.996 for a, b in zip(o, c, strict=True)], "c": c, "v": [1000.0] * n}


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_engine_history_every_trade_adds_up_to_the_engines_figures(tmp_path):
    d = series()
    (tmp_path / "candles").mkdir()
    (tmp_path / "candles" / "AAA_USDT_USDT__4h.json").write_text(json.dumps(d))
    (tmp_path / "candles" / "AAA_USDT_USDT__funding.json").write_text(
        json.dumps({"t": [d["t"][0] + k * 8 * 3_600_000 for k in range(1500)], "r": [0.0001] * 1500}))
    best = {"created": "2026-11-29T11:26:13Z", "run_id": "7", "coins": {
        AAA: [{"id": "uni-a", "strategy": "macd", "name": "MACD", "timeframe": "4h", "params": {"fast": 9, "slow": 24, "signal": 18},
               "exits": {"sl": 2, "tp": 3, "tr": 3}, "holdout_from": d["t"][-500]},
              {"id": "uni-b", "strategy": "rsi_revert", "timeframe": "4h", "params": {}, "exits": {"sl": 2, "tp": 0, "tr": 0},
               "screen_at": d["t"][-100]}],
        BBB: [{"id": "uni-c", "strategy": "macd", "timeframe": "4h", "params": {}, "exits": {"sl": 2, "tp": 0, "tr": 0}}]}}
    (tmp_path / "best.json").write_text(json.dumps(best))
    out = tmp_path / "out" / "hist-0.json"
    subprocess.run(["node", str(ROOT / "screener" / "history.js"), "--best", str(tmp_path / "best.json"),
                    "--data", str(tmp_path / "candles"), "--out", str(out)], check=True, capture_output=True)
    res = {r["id"]: r for r in json.loads(out.read_text())["results"]}
    assert set(res) == {"uni-a", "uni-b"}  # BBB has no candles in this shard: another shard's coin
    a = res["uni-a"]
    assert a["ok"] and a["from"] == d["t"][300] and a["to"] == d["t"][-1]  # the screen's whole record
    assert a["screen_at"] == _ms("2026-11-29T11:26:13Z")  # the screen's date
    assert res["uni-b"]["screen_at"] == d["t"][-100]  # a configuration's own screen date wins
    trades = a["trades"]
    assert len(trades) == a["metrics"]["trades"] > 0
    eq = 1.0
    for tr in trades:
        assert tr[0] < tr[1] and tr[2] in (0, 1) and tr[3] > 0 and tr[4] > 0 and tr[6] in ("sl", "trail", "tp", "signal", "end")
        eq *= 1 + tr[5] / 100
    assert (eq - 1) * 100 == pytest.approx(a["metrics"]["net"], abs=0.05)  # the trades add up to the engine's return
    assert a["curve"][0][0] == d["t"][300] and a["curve"][-1][1] == pytest.approx(a["metrics"]["net"], abs=0.01)


def test_plan_takes_the_screen_list_and_every_desk_configuration():
    best = {"created": "c", "run_id": "1", "coins": {AAA: [{"id": "uni-a", "pair": AAA, "strategy": "macd", "timeframe": "4h",
                                                             "params": {}, "exits": {}, "A": {"trades": 3}}]}}
    book = [{"id": "uni-a", "pair": AAA, "strategy": "macd", "timeframe": "4h", "params": {"x": 1}},  # same id: the screen's wins
            {"id": "uni-old", "pair": BBB, "strategy": "stoch", "timeframe": "2h", "params": {}, "exits": {}, "screen_at": "2026-11-28"},
            {"id": "broken", "pair": BBB}]
    plan = universe.history_plan(best, book)
    assert plan["coins"][AAA] == [{"id": "uni-a", "pair": AAA, "strategy": "macd", "timeframe": "4h", "params": {}, "exits": {}}]
    assert [c["id"] for c in plan["coins"][BBB]] == ["uni-old"]  # a desk keeps a configuration a later screen dropped


def test_merge_never_replaces_a_good_result_with_a_failed_one():
    doc = universe.history_merge([{"best_created": "b", "results": [{"id": "x", "ok": True, "trades": [[1, 2, 0, 1, 1, 0.5, "tp"]]}]},
                                  {"results": [{"id": "x", "ok": False, "error": "e"}, {"id": "y", "ok": False}]}])
    assert doc["stats"] == {"configs": 2, "ok": 1, "failed": 1, "trades": 1} and doc["best_created"] == "b"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_owner_time_exit_at_open_keeps_earlier_stop_and_legacy_close(tmp_path):
    js = """
    const engine = require(process.argv[1]);
    const bars = {t: [0, 1, 2, 3, 4], o: [100, 100, 102, 105, 110], h: [101, 101, 104, 130, 111],
      l: [99, 99, 101, 92, 109], c: [100, 100, 102, 115, 110], v: [1, 1, 1, 1, 1]};
    const strategy = {signals: () => ({longEntry: [1, 0, 0, 0, 0]})};
    const cfg = {maxBars: 2, takerFee: 0, slippage: 0};
    const old = engine.run(bars, strategy, {}, cfg, {}).bt.trades[0];
    const timed = engine.run(bars, strategy, {}, {...cfg, timeExitAtOpen: true}, {}).bt.trades[0];
    const gap = {...bars, o: [100, 100, 102, 95, 110]};
    const stopped = engine.run(gap, strategy, {}, {...cfg, timeExitAtOpen: true, slType: 'pct', slValue: 4}, {}).bt.trades[0];
    console.log(JSON.stringify([old, timed, stopped].map(t => [t.xt, t.xp, t.reason])));
    """
    out = subprocess.check_output(["node", "-e", js, str(ROOT / "screener" / "engine.js")], cwd=tmp_path, text=True)
    assert json.loads(out) == [[3, 115, "time"], [3, 105, "time"], [3, 95, "sl"]]


def eh_doc(holdout, screen, t0=1_000 * DAY, t1=1_400 * DAY):
    trades = [[t0 + 10 * DAY, t0 + 12 * DAY, 0, 100.0, 110.0, 10.0, "tp", 0.11, 0.0, 12],    # search
              [holdout + DAY, holdout + 2 * DAY, 1, 110.0, 115.5, -5.0, "sl", 0.11, -0.01, 6],  # the 3-month check
              [screen + DAY, screen + 3 * DAY, 0, 100.0, 120.0, 20.0, "signal", 0.11, 0.0, 12]]  # after the screen
    return {"created": "now", "best_created": "b", "results": [
        {"id": "uni-a", "ok": True, "pair": AAA, "timeframe": "4h", "strategy": "macd", "name": "MACD", "params": {"f": 9},
         "exits": {"sl": 2}, "from": t0, "to": t1, "holdout_from": holdout, "screen_at": screen,
         "metrics": {"trades": 3, "pf": 6.0, "net": 24.74, "dd": 5.5, "cagr": 22.0}, "trades": trades,
         "curve": [[t0, 0.0], [t1, 24.74]]},
        {"id": "uni-bad", "ok": False}]}


def test_server_keeps_every_trade_and_serves_the_whole_backtest(reg):
    hold, scr = 1_300 * DAY, 1_390 * DAY
    assert chart.store_engine_history(reg, eh_doc(hold, scr)) == 1
    assert chart.store_engine_history(reg, {"results": []}) == 0
    seed = eh_doc(hold, scr)
    seed["results"][0]["metrics"]["pf"] = 1.0
    assert chart.store_engine_history(reg, seed, only_missing=True) == 0
    assert chart.backtest(reg, "uni-a", AAA)["engine"]["pf"] == 6.0
    h = chart.history_trades(reg, AAA, ["uni-a", "other"])
    assert h["uni-a"]["source"] == "engine" and len(h["uni-a"]["trades"]) == 3  # the whole record, not one year
    assert h["uni-a"]["trades"][1] == {"sid": "uni-a", "short": True, "t0": hold + DAY, "t1": hold + 2 * DAY, "p0": 110.0,
                                       "p1": 115.5, "ret": -0.05, "why": "sl", "hist": True, "fees": 0.11, "funding": -0.01,
                                       "bars": 6}
    assert h["uni-a"]["screen_at"] == scr and h["uni-a"]["holdout_from"] == hold
    assert h["other"]["trades"] == [] and chart.history_trades(reg, BBB, ["uni-a"])["uni-a"]["trades"] == []  # its own coin only
    b = chart.backtest(reg, "uni-a", AAA)
    assert b["source"] == "engine" and b["engine"]["pf"] == 6.0 and len(b["trades"]) == 3 and b["curve"][-1][1] == pytest.approx(0.2474)
    st = b["stats"]
    assert (st["trades"], st["wins"], st["net"], st["pf"]) == (3, 2, pytest.approx(25.4), pytest.approx(6.0))  # 1.1 × 0.95 × 1.2
    seg = {g["key"]: g for g in b["segments"]}
    assert [seg[k]["trades"] for k in ("search", "check", "after")] == [1, 1, 1]
    assert seg["after"]["net"] == 20.0 and seg["check"]["net"] == -5.0 and seg["search"]["to"] == hold
    # a later run keeps configurations it did not compute (a desk's dropped configuration, a missing candle file)
    doc = eh_doc(hold, scr)
    doc["results"][0]["id"] = "uni-z"
    chart.store_engine_history(reg, doc)
    assert {"uni-a", "uni-z"} <= set(reg.kv_get(chart.EH_INDEX)["configs"])


def test_without_an_engine_record_the_freqtrade_year_and_its_figures(reg):
    chart.store_history(reg, [{"id": "wf", "ok": True, "from": "2025-11-29T00:00:00Z", "to": "2026-11-29T00:00:00Z",
                               "params_key": "k", "pairs": {AAA: [[1, 2, 0, 1.0, 1.1, 0.1, "exit_signal"]],
                                                            BBB: [[3, 4, 1, 1.0, 1.05, -0.05, "stop_loss"]]}}])
    b = chart.backtest(reg, "wf", AAA)
    assert b["source"] == "freqtrade" and [t["ret"] for t in b["trades"]] == [0.1] and b["stats"]["net"] == 10.0
    every = chart.backtest(reg, "wf")
    assert len(every["trades"]) == 2 and every["pairs"] == [AAA, BBB]
    assert chart.backtest(reg, "nothing")["source"] is None
    assert chart.stats([]) == {"trades": 0}
    assert chart.stats([0.1, -0.1, 0.1], days=365.25)["dd"] == 10.0


def desk(reg, sid, pair, family="macd_cross"):
    d = reg.kv_get("desks") or {"epoch": 2, "created": iso(), "coins": {}}
    d["coins"][pair] = {"strategy": sid, "family": family, "timeframe": "4h", "params": {"a": 1}, "sides": ["long", "short"]}
    reg.kv_set("desks", d)


def test_lab_runs_freqtrade_only_where_the_engine_has_no_record_and_for_the_tradfi_lane(reg):
    desk(reg, "uni-a", AAA)
    desk(reg, "b2026-wf", BBB, "rsi_revert")
    reg.kv_set("tradfi_cfg", {"xau-macd-12h": {"id": "xau-macd-12h", "family": "macd_cross", "params": {}, "timeframe": "12h",
                                               "pairs": [XAU], "demo_pairs": [XAU]}})
    assert {e["id"] for e in lab.history_book(reg)} == {"uni-a", "b2026-wf", "xau-macd-12h"}
    chart.store_engine_history(reg, eh_doc(1_300 * DAY, 1_390 * DAY))
    book = {e["id"]: e for e in lab.history_book(reg)}
    assert set(book) == {"b2026-wf", "xau-macd-12h"}  # uni-a: its whole record comes from the engine
    assert book["xau-macd-12h"]["pairs"] == [XAU] and book["xau-macd-12h"]["timeframe"] == "12h"


def test_engine_book_screen_list_plus_what_the_desks_trade(reg):
    reg.kv_set("universe_screen", {"created": "2026-11-29T11:26:13Z", "coins": {AAA: [
        {"id": "uni-a", "pair": AAA, "strategy": "macd", "timeframe": "4h", "params": {"f": 9}, "exits": {"sl": 2}, "A": {}}]}})
    desk(reg, "uni-a", AAA)
    desk(reg, "uni-old", BBB)
    reg.upsert("strategies", {"id": "uni-old", "experiment_id": "", "family": "stoch_cross", "params": {}, "pairs": [BBB],
                              "sides": ["long", "short"], "stage": "exploratory", "score": 1.0,
                              "oos": {"timeframe": "2h", "engine": {"strategy": "stoch", "name": "Stoch", "params": {"k": 14},
                                                                    "exits": {"sl": 3}}},
                              "gates": {}, "live": {}, "created": "2026-11-28T10:00:00Z", "updated": iso(), "stage_since": iso(),
                              "history": []})
    desk(reg, "b2026-wf", "CCC/USDT:USDT", "rsi_revert")
    book = {c["id"]: c for c in lab.engine_book(reg)}
    assert set(book) == {"uni-a", "uni-old"}
    assert book["uni-a"]["screen_at"] == "2026-11-29T11:26:13Z" and book["uni-a"]["exits"] == {"sl": 2}
    assert book["uni-old"] == {"id": "uni-old", "pair": BBB, "timeframe": "2h", "strategy": "stoch", "name": "Stoch",
                               "params": {"k": 14}, "exits": {"sl": 3}, "screen_at": "2026-11-28T10:00:00Z"}


def test_lab_import_stores_the_engine_history(reg, tmp_path):
    s = Settings(data_dir=tmp_path, app_dir=ROOT)
    lab.apply_import(s, reg, {"engine_history": eh_doc(1_300 * DAY, 1_390 * DAY)})
    assert "uni-a" in reg.kv_get(chart.EH_INDEX)["configs"]
    assert any("whole backtest of 1 universe configurations" in e["message"] for e in reg.q("SELECT message FROM events"))


def test_tradfi_lane_rows_with_their_backtest_year(reg):
    reg.kv_set("tradfi_cfg", {"xau-macd-12h": {"id": "xau-macd-12h", "family": "macd_cross", "params": {}, "timeframe": "12h",
                                               "pairs": [XAU], "demo_pairs": [XAU], "title": "MACD"}})
    chart.store_history(reg, [{"id": "xau-macd-12h", "ok": True, "from": "2025-11-29T00:00:00Z", "to": "2026-11-29T00:00:00Z",
                               "params_key": "k", "pairs": {XAU: [[1, 2, 0, 1.0, 1.1, 0.1, "exit_signal"],
                                                               [3, 4, 1, 1.0, 1.02, -0.02, "stop_loss"]]}}])
    d = desks_api.overview(reg, [{"pair": XAU, "is_short": True, "profit_abs": 1.5}], {"xau-macd-12h": [XAU], "uni-a": [AAA]})
    [row] = d["tradfi"]
    assert row["pair"] == XAU and row["id"] == "xau-macd-12h" and row["timeframe"] == "12h"
    assert row["bt"]["trades"] == 2 and row["bt"]["pf"] == 5.0 and row["position"]["side"] == "short"
    assert row["name"].startswith("Золото")


def test_engine_book_includes_every_approved_demo_strategy(reg):
    """Owner, 07.12.2026: every strategy that joins the company gets its backtest chart (desk-history.yml)."""
    approvals = {"created": "2026-12-07T00:00:00Z", "approved": {AAA: "uni-new"}, "coins": {AAA: [
        {"id": "uni-new", "pair": AAA, "strategy": "zscore", "name": "Z-score", "timeframe": "1h",
         "params": {"len": 20, "entry": 3.5, "exit": 0.25}, "exits": {"sl": 3, "tp": 4, "tr": 0}}]}}
    book = {c["id"]: c for c in lab.engine_book(reg, approvals)}
    assert book["uni-new"]["timeframe"] == "1h" and book["uni-new"]["pair"] == AAA
    assert book["uni-new"]["params"] == {"len": 20, "entry": 3.5, "exit": 0.25} and book["uni-new"]["screen_at"] == "2026-12-07T00:00:00Z"
    assert "uni-new" not in {c["id"] for c in lab.engine_book(reg)}
