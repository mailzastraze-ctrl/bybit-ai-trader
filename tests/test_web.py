"""Web terminal API (runs where fastapi+httpx exist, i.e. inside the freqtrade image in CI)."""

import importlib

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AITRADER_DATA", str(tmp_path))
    monkeypatch.setenv("WEB_PASSWORD", "pw")
    monkeypatch.setenv("FT_API_URL", "http://127.0.0.1:9")  # nothing listens → bot "down"
    import aitrader.settings as settings
    settings._settings = None
    import aitrader.web.app as webapp
    importlib.reload(webapp)
    from fastapi.testclient import TestClient
    return TestClient(webapp.app)


def test_auth_and_endpoints(client):
    assert client.get("/healthz").json() == {"ok": True, "demo_manifest_loaded": False}
    assert client.get("/api/overview").status_code == 401
    assert client.get("/api/overview", auth=("admin", "wrong")).status_code == 401
    a = ("admin", "pw")
    assert "Пульт управления" in client.get("/", auth=a).text
    assert "AI TRADER HQ" in client.get("/hq", auth=a).text
    assert "renderForward" in client.get("/static/control.js").text
    assert "class Person" in client.get("/static/hq-people.js").text
    assert "Пульт управления" in client.get("/terminal", auth=a).text  # old page → the one control room
    ov = client.get("/api/overview", auth=a).json()
    assert ov["bot_up"] is False and ov["open_trades"] == []
    for path in ("/api/trades", "/api/strategies", "/api/research", "/api/market",
                 "/api/learnings", "/api/events", "/api/health", "/api/forward", "/api/goals", "/api/screen", "/api/cards"):
        r = client.get(path, auth=a)
        assert r.status_code == 200, path
    assert client.get("/api/lab/state").status_code == 401
    assert client.get("/api/lab/backup").status_code == 401
    assert client.get("/relay/https://api.bybit.com/v5/market/time").status_code == 401
    assert client.get("/api/readiness", auth=a).json()["total"] == 10  # + daily Newey–West t, alpha over BTC
    assert client.post("/api/lab/import", json={}, headers={"Authorization": "Bearer junk"}).status_code == 401
    g = client.get("/api/goals", auth=a).json()
    assert g["mission"] and len(g["goals"]) >= 5
    assert client.get("/api/candles", params={"pair": "BTC/USDT:USDT"}, auth=a).json()["candles"] == []
    assert client.post("/api/control/pause_research", auth=a).json()["ok"]
    assert client.get("/api/research", auth=a).json()["paused"] is True


def test_api_json_is_gzipped_static_is_not(client):
    """Railway bills egress: the JSON API (polled by the control room and the 3D office) and
    the lab relay are gzip-compressed; static assets and the registry backup are left alone."""
    import aitrader.web.app as webapp
    from aitrader.registry import Registry
    from aitrader.util import iso
    reg = Registry(webapp.S.registry_path)
    for i in range(400):  # enough events for a response well above the 1 KB threshold
        reg.event("test", f"event {i} " + "x" * 50)
    a = ("admin", "pw")
    r = client.get("/api/events?limit=300", auth=a, headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers.get("content-encoding") == "gzip" and len(r.json()) > 0
    # JS/CSS are gzipped since ae01b3d (they are re-validated on every load); other static files are not
    r = client.get("/static/control.js", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers.get("content-encoding") == "gzip"
    r = client.get("/static/explorer.html", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers.get("content-encoding") is None
    assert iso()  # registry + app share the test data dir


def test_compact_dashboard_uses_sizing_wallet_and_distinguishes_pending_orders(client, monkeypatch):
    from datetime import timedelta
    from pathlib import Path
    from types import SimpleNamespace

    import aitrader.web.app as webapp
    from aitrader import reconcile
    from aitrader.manifest import Manifest, ManifestWatcher, Sleeve
    from aitrader.util import iso, utcnow, write_json_atomic

    webapp.S.app_dir = Path(__file__).resolve().parents[1]
    now = utcnow()
    monkeypatch.setenv("SYSTEM_SINCE", iso(now - timedelta(days=8)))
    symbol = "MNT/USDT:USDT"
    sid = "uni-a"
    man = Manifest(sleeves=[Sleeve(sid, "macd_cross", {}, [symbol], timeframe="2h"),
                            Sleeve("uni-b", "ema_cross", {}, ["CAKE/USDT:USDT"])])
    man.save(webapp.S.manifest_path)
    watcher = ManifestWatcher(webapp.S.manifest_path)
    watcher.refresh()
    watcher.acknowledge()
    write_json_atomic(reconcile.snapshot_path(webapp.S.state_dir), {"ts": iso(now), "positions": {}, "sizing_capital": 6000})
    reg = webapp.reg()
    reg.kv_set("dashboard_balance", {"ts": iso(now), "account_equity": 12_500, "bot_equity": 7000, "free": 3000})
    reg.kv_set("signals", {"latest": {symbol: {sid: {"ts": iso(now), "d": "long", "o": "accepted"}}}})
    for i, delta in enumerate((3, 2, 1), 1):
        closed = now - timedelta(days=delta)
        reg.upsert("live_trades", {"trade_id": i, "sleeve_id": sid, "pair": symbol,
                                   "open_date": iso(closed - timedelta(hours=1)), "close_date": iso(closed),
                                   "profit_abs": {1: 16, 2: -8, 3: 4}[i]}, key="trade_id")
    working = {"trade_id": 9, "pair": symbol, "enter_tag": sid, "profit_abs": 93, "amount": 5,
               "open_date": iso(now), "nr_of_successful_entries": 0}
    calls = []

    def status():
        calls.append("status")
        return [working]

    monkeypatch.setattr(webapp, "ft", lambda: SimpleNamespace(status=status))
    auth = ("admin", "pw")
    data = client.get("/api/overview?compact=true", auth=auth).json()
    assert calls == ["status"]
    assert data["positions_available"] and not data["open_trades"][0]["is_filled"]
    assert data["company"]["demo"]["open_pnl"] == 0
    assert data["balance"]["account_equity"] == 12_500
    assert data["demo_book"]["target_margin"] == 3000 and data["demo_book"]["target_notional"] == 6000
    strategy = next(x for x in data["demo_book"]["rows"] if x["id"] == sid)
    assert strategy["signal"]["o"] == "accepted"
    assert strategy["periods"]["7d"] == {"closed": 3, "pnl": 12, "pf": 2.5, "win_rate": 2 / 3,
                                         "no_losses": False, "drawdown": 8, "trades_month": 12.86}

    def unavailable():
        raise RuntimeError("bot offline")

    monkeypatch.setattr(webapp, "ft", lambda: SimpleNamespace(status=unavailable))
    offline = client.get("/api/overview?compact=true", auth=auth).json()
    assert not offline["positions_available"] and offline["company"]["demo"]["open_pnl"] is None
    assert offline["company"]["demo"]["closed_pnl"] == 12


def test_trade_history_pages_preserve_manual_records_and_fill_costs(client, monkeypatch):
    import aitrader.web.app as webapp

    monkeypatch.setenv("SYSTEM_SINCE", "2026-11-20T00:00:00Z")
    reg = webapp.reg()
    a = ("admin", "pw")
    for tid, (tag, closed) in enumerate([("uni-mnt", "2026-11-30T08:30:00Z"), ("manual-uni-mnt", "2026-11-30 21:15:00")], 1):
        reg.upsert("live_trades", {"trade_id": tid, "sleeve_id": tag, "pair": "MNT/USDT:USDT",
                                   "open_date": "2026-11-29 20:00:00", "close_date": closed,
                                   "raw": {"fee_open_cost": 0.25, "fee_open_currency": "USDT", "funding_fees": -0.1}}, key="trade_id")
    params = "&include_open=false&costs=true&limit=1"
    manual = client.get("/api/trades?all=1" + params, auth=a).json()
    assert manual["total"] == 2 and manual["closed"][0]["trade_id"] == 2
    second = client.get("/api/trades?all=1&offset=1" + params, auth=a).json()
    assert second["closed"][0]["trade_id"] == 1
    system = client.get("/api/trades?all=0" + params, auth=a).json()
    assert system["total"] == 1 and system["hidden"] == 1
    assert system["closed"][0]["costs"]["funding_fees"] == -0.1
    assert system["closed"][0]["costs"]["fee_open_currency"] == "USDT"


def test_explorer_page_and_api(client):
    a = ("admin", "pw")
    assert client.get("/explorer").status_code == 401
    r = client.get("/explorer", auth=a)
    assert r.status_code == 200 and "База стратегий" in r.text
    out = client.get("/api/explorer", auth=a).json()
    assert "strategies" in out and "groups" in out
    assert client.get("/api/explorer/no-such-id", auth=a).status_code == 404
    c = client.get("/api/explorer/candles?pair=BTC/USDT:USDT&tf=4h", auth=a).json()
    assert c["candles"] == []  # bot down in tests → empty, not an error


def test_coin_desks_api_lists_best_and_takes_the_owners_choice(client):
    """Control room → Монеты: each coin's strategies with their live record in this experiment,
    the coin's list of best tested strategies, and the owner's choice from that list (experiment 1:
    walk-forward evidence; experiment 2's universe options: tests/test_universe.py)."""
    import aitrader.web.app as webapp
    from aitrader.registry import Registry
    from aitrader.util import iso
    webapp.S.lifecycle.desk_source = "walkforward"
    reg = Registry(webapp.S.registry_path)
    a = ("admin", "pw")
    for sid, pnl, trades, dd in (("good", 300, 20, 0.03), ("ok", 200, 12, 0.05), ("thin", 900, 2, 0.01)):
        reg.upsert("experiments", {"id": f"x-{sid}", "created": iso(), "family": "rsi_revert", "spec": {}, "status": "done",
                                   "result": {"pair_stats": {"BTC/USDT:USDT": {"pnl": pnl, "trades": trades}},
                                              "oos": {"n_days": 360, "max_drawdown": dd, "profit_factor": 1.5}}})
        reg.upsert("strategies", {"id": sid, "experiment_id": f"x-{sid}", "family": "rsi_revert", "params": {"p": 1},
                                  "pairs": ["BTC/USDT:USDT"], "sides": ["long", "short"], "stage": "exploratory", "score": 1.0,
                                  "oos": {"timeframe": "1h", "profit_factor": 1.5}, "gates": {}, "live": {},
                                  "created": iso(), "updated": iso(), "stage_since": iso(), "history": []})
    reg.kv_set("desks", {"epoch": 1, "created": "2026-11-23T15:39:48Z", "cuts": [0.5, 1.5], "coins": {
        "BTC/USDT:USDT": {"pair": "BTC/USDT:USDT", "strategy": "good", "family": "rsi_revert", "timeframe": "1h",
                          "bucket": "active", "per_month": 1.7, "pnl_month": 25.0, "max_dd": 0.03}}})
    reg.upsert("live_trades", {"trade_id": 1, "sleeve_id": "good", "pair": "BTC/USDT:USDT", "is_short": 0,
                               "open_date": "2026-11-22T10:00:00Z", "close_date": "2026-11-22T12:00:00Z", "profit_abs": -9.0},
               key="trade_id")  # before the experiment: not counted
    reg.upsert("live_trades", {"trade_id": 2, "sleeve_id": "good", "pair": "BTC/USDT:USDT", "is_short": 1,
                               "open_date": "2026-11-23T18:00:00Z", "close_date": "2026-11-23T20:00:00Z", "profit_abs": 7.5},
               key="trade_id")
    names = client.get("/api/names", auth=a).json()
    assert names["good"]["code"] and names["good"]["method"].startswith("RSI")
    d = client.get("/api/desks", auth=a).json()
    btc = d["desks"][0]
    assert btc["coin"] == "BTC" and btc["picks"][0]["id"] == "good" and btc["picks"][0]["code"] == names["good"]["code"]
    assert btc["picks"][0]["demo"] == {"trades": 1, "pnl": 7.5, "pf": 99.0, "wins": 1}
    assert "demo_all" not in btc["picks"][0] and btc["guests"] == []  # every figure on this coin only (owner, 23.11)
    o = client.get("/api/desks/options", params={"pair": "BTC/USDT:USDT"}, auth=a).json()
    assert [x["id"] for x in o["options"]] == ["good", "ok"]  # "thin" has too few trades on BTC
    assert o["options"][0]["chosen"] and not o["options"][1]["chosen"]
    assert client.post("/api/desks/set", json={"pair": "BTC/USDT:USDT", "strategies": ["thin"]}, auth=a).status_code == 400
    r = client.post("/api/desks/set", json={"pair": "BTC/USDT:USDT", "strategies": ["ok", "good"]}, auth=a)
    assert r.status_code == 200 and [x["strategy"] for x in r.json()["desk"]["picks"]] == ["ok", "good"]
    st = {x["id"]: x["stage"] for x in reg.strategies()}
    assert st["ok"] == st["good"] == "exploration" and st["thin"] == "exploratory"
    assert [x["id"] for x in client.get("/api/desks", auth=a).json()["desks"][0]["picks"]] == ["ok", "good"]
    coins = client.get("/api/desks/coins", auth=a).json()["coins"]
    assert coins[0]["coin"] == "BTC" and coins[0]["options"] == 2 and coins[0]["desk"]
    ov = client.get("/api/overview", auth=a).json()
    assert ov["experiment"]["closed_count"] == 1 and ov["experiment"]["closed_pnl"] == 7.5


def test_chart_endpoints_candles_and_every_trade_on_a_coin(client, monkeypatch):
    """One chart everywhere: Bybit candles of any timeframe (bad ones refused) and the coin's trades."""
    import aitrader.web.app as webapp
    from aitrader.registry import Registry
    from aitrader.web import chart
    a = ("admin", "pw")
    chart._cache.clear()
    monkeypatch.setattr(chart, "_fetch", lambda sym, iv, end, limit: [[1000 * i, 1, 2, 0.5, 1.5, 1] for i in range(limit)])
    r = client.get("/api/chart/candles", params={"pair": "BTC/USDT:USDT", "tf": "4h", "limit": 20}, auth=a)
    assert r.status_code == 200 and len(r.json()["candles"]) == 20
    assert client.get("/api/chart/candles", params={"pair": "BTC/USDT:USDT", "tf": "7m"}, auth=a).status_code == 400
    reg = Registry(webapp.S.registry_path)
    reg.upsert("live_trades", {"trade_id": 5, "sleeve_id": "s", "pair": "BTC/USDT:USDT", "is_short": 1, "open_date": "2026-11-23T17:12:11Z",
                               "close_date": "2026-11-23T17:15:06Z", "open_rate": 61883.0, "close_rate": 62032.9, "profit_abs": -3.02}, key="trade_id")
    d = client.get("/api/chart/trades", params={"pair": "BTC/USDT:USDT", "sid": "s"}, auth=a).json()
    assert [t["id"] for t in d["demo"]] == [5] and "s" in d["history"] and d["strategies"] == ["s"]


def test_backtest_endpoint_and_page_scripts(client):
    """A strategy's whole backtest for the drawer under the chart (static/backtest.js)."""
    import aitrader.web.app as webapp
    from aitrader.registry import Registry
    from aitrader.web import chart
    a = ("admin", "pw")
    assert client.get("/api/backtest", params={"sid": "x"}).status_code == 401
    assert client.get("/api/backtest", params={"sid": "x"}, auth=a).json()["source"] is None  # not computed yet
    reg = Registry(webapp.S.registry_path)
    chart.store_engine_history(reg, {"results": [{"id": "uni-a", "ok": True, "pair": "BTC/USDT:USDT", "timeframe": "4h", "from": 0,
                                                  "to": 86_400_000 * 400, "metrics": {"trades": 1, "pf": 99},
                                                  "trades": [[86_400_000, 86_400_000 * 2, 0, 1.0, 1.1, 10.0, "tp"]],
                                                  "curve": [[0, 0.0], [86_400_000 * 400, 10.0]]}]})
    d = client.get("/api/backtest", params={"sid": "uni-a", "pair": "BTC/USDT:USDT"}, auth=a).json()
    assert d["source"] == "engine" and d["trades"][0]["ret"] == 0.1 and d["stats"]["net"] == 10.0
    assert "TBacktest" in client.get("/static/backtest.js").text and "/static/backtest.js" in client.get("/", auth=a).text


def test_event_lab_page_api_and_chart(client):
    """Owner, 29.11: every result of the market-wide event lab in the control room – hypotheses,
    every variant, a variant's curve, coins and trades, and its trades on the coin's candle chart."""
    import aitrader.web.app as webapp
    from aitrader import eventlab
    from aitrader.registry import Registry
    a = ("admin", "pw")
    assert client.get("/api/eventlab", auth=a).json() == {"status": {}, "report": {}}
    reg = Registry(webapp.S.registry_path)
    trade = [1_000_000, 4_600_000, 0, 1, 10.0, 10.2, 200.0, 15.0, 0.0, 185.0, True]
    eventlab.store_report(reg, {"created": "2026-11-30T00:00:00Z", "confirmed": [],
                                "variants": [{"vid": "ev-1", "hyp": "REV", "group": "all", "label": "Разворот · x", "detail": True}],
                                "details": {"ev-1": {"pairs": ["SOL/USDT:USDT"], "trades": [trade], "curve": [[0, 1.0]]}}})
    ov = client.get("/api/eventlab", auth=a).json()
    assert ov["report"]["variants"][0]["vid"] == "ev-1" and "details" not in ov["report"]
    v = client.get("/api/eventlab/variant", params={"vid": "ev-1"}, auth=a).json()
    assert v["detail"]["trades"][0][9] == 185.0
    assert client.get("/api/eventlab/variant", params={"vid": "ev-x"}, auth=a).status_code == 404
    ch = client.get("/api/chart/trades", params={"pair": "SOL/USDT:USDT", "sid": "ev-1"}, auth=a).json()
    assert ch["history"]["ev-1"]["trades"][0]["why"] == "sl" and ch["labels"]["ev-1"]["method"] == "Разворот · x"
    html = client.get("/", auth=a).text
    assert 'id="evLab"' in html and "/static/eventlab.js" in html
    assert "openVariant" in client.get("/static/eventlab.js").text
