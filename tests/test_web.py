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
    home = client.get("/", auth=a).text
    assert "Пульт управления" in home and "/static/desk.js" in home and 'id="strategy-dialog"' in home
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
    assert "TBacktest" in client.get("/static/backtest.js").text and "/static/backtest.js" in client.get("/control-classic", auth=a).text


def test_owner_backtests_show_up_under_the_active_demo_rules(client, monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace

    import aitrader.web.app as webapp
    from aitrader import demo_approvals
    from aitrader.lifecycle import OWNER_DEMO, Lifecycle
    from aitrader.manifest import manifest_receipt_path
    from aitrader.util import iso, read_json, write_json_atomic
    from aitrader.web.chart import store_engine_history

    monkeypatch.setattr(webapp.S, "app_dir", Path(__file__).resolve().parents[1])
    monkeypatch.setattr(webapp.S.lifecycle, "demo_mode", "desks")
    monkeypatch.setattr(webapp.S.lifecycle, "demo_passed_only", True)
    stub = SimpleNamespace(ping=lambda: True, status=list, balance=dict, profit=dict, daily=lambda _days: [])
    monkeypatch.setattr(webapp, "ft", lambda: stub)
    reg = webapp.reg()
    life = Lifecycle(webapp.S, reg)
    life.import_external(webapp.S.app_dir / "research" / "external")
    manifest = life.build_manifest([], set(), False)
    life.write(manifest, [])
    write_json_atomic(manifest_receipt_path(webapp.S.manifest_path),
                      {"version": manifest.version, "updated": manifest.updated, "ts": iso()})
    seed = read_json(webapp.S.app_dir / "research" / "owner-demo-history.json")
    assert store_engine_history(reg, seed, only_missing=True) == len(OWNER_DEMO)
    expected = {r["id"]: r for r in seed["results"]}
    auth = ("admin", "pw")
    view = client.get("/api/overview", auth=auth).json()
    approvals = demo_approvals.snapshot(webapp.S.config_dir)
    assert view["demo_book"]["state"] == "ready" and view["company"]["tested"] == len(approvals["approved"]) == 11
    assert view["demo_book"]["strategies"] == 11  # UMA back, Atlas' SOL the eleventh (owner 13.12)
    assert view["demo_book"]["target_leverage"] == 7
    assert view["demo_book"]["margin_fraction"] == 1 / 11
    # owner, 06.12.2026 22:42: «Ставь новый состав» – only the approvals open Demo trades, his UMA and FLOKI do not
    assert manifest.entry_pairs() == set(approvals["approved"])
    desks = client.get("/api/desks", auth=auth).json()
    picks = {p["id"]: p for d in desks["desks"] for p in d["picks"]}
    company = {r["id"]: r for r in view["company"]["rows"]}
    for pair, sid in approvals["approved"].items():
        exam = next(r for r in approvals["coins"][pair] if r["id"] == sid)
        assert company[sid]["test"]["pf"] == exam["A"]["pf"]
        assert picks[sid]["demo_active"]
        if exam.get("admission") == "owner_demo_experiment":
            assert picks[sid]["passed_at"] is None and picks[sid]["research_status"] == "failed"
            assert company[sid]["experimental"] and company[sid]["research_status"] == "failed"
        else:
            assert picks[sid]["passed_at"] == approvals["created"]
        assert not picks[sid]["manual"] and not picks[sid]["luck"]
        if exam.get("family") in ("demo_year_frozen", "atlas_frozen"):
            # owner, 14.12: «Исправь отображение статистики» – the experiments show their exam figures, not dashes
            a = exam["A"]
            assert picks[sid]["pf"] == a["pf"] and picks[sid]["per_month"] == a["tpm"]
            assert abs(picks[sid]["max_dd"] - a["dd"] / 100) < 1e-9 and picks[sid]["years"] == a["years"]
            assert picks[sid]["backtest_trades"] == a["trades"]
        if exam.get("family") == "demo_year_frozen":
            assert picks[sid]["method"].endswith("— эксперимент (экзамен не пройден)")
            assert not picks[sid]["method"].startswith("Эксперимент")
    for sid, data in expected.items():
        assert sid not in company and not (picks.get(sid) or {}).get("demo_active")
        result = client.get("/api/backtest", params={"sid": sid, "pair": data["pair"]}, auth=auth).json()
        assert result["source"] == "engine" and len(result["trades"]) == data["metrics"]["trades"] and result["curve"]

    retired = [row for rows in approvals["coins"].values() for row in rows if row.get("family") == "demo14_frozen"]
    assert len(retired) == 3
    imported = [
        {**row, "strategy": row["family"], "ok": True, "from": 1000, "to": 86400000 * 400, "holdout_from": 2000,
         "metrics": {"trades": 1, "pf": 2.5, "tpm": 3.2, "dd": 8.4, "win": 60, "cagr": 21},
         "trades": [[1000, 2000, 0, 100, 101, 1, "tp", .1, .01, 1]], "curve": [[1000, 0], [2000, 1]]}
        for row in retired
    ]
    assert store_engine_history(reg, {"results": imported}) == 3
    desks = client.get("/api/desks", auth=auth).json()
    picks = {p["id"]: p for d in desks["desks"] for p in d["picks"]}
    assert set(desks["trading_now"]) == set(approvals["approved"])
    for row in retired:
        pick = picks[row["id"]]
        assert pick["experimental"] and pick["research_status"] == "failed"
        assert not pick["demo_active"] and not pick["luck"] and pick["passed_at"] is None
        assert pick["pf"] == 2.5 and pick["per_month"] == 3.2 and pick["timeframe"] == row["timeframe"]
        backtest = client.get("/api/backtest", params={"sid": row["id"], "pair": row["pair"]}, auth=auth).json()
        assert backtest["experimental"] and not backtest["segments"]
        assert backtest["trades"] and backtest["curve"] and backtest["params"] == row["params"]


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
    html = client.get("/control-classic", auth=a).text
    assert 'id="evLab"' in html and "/static/eventlab.js" in html
    assert "openVariant" in client.get("/static/eventlab.js").text


def test_system_curve_and_shared_design(client):
    a = ("admin", "pw")
    assert client.get("/api/system/curve").status_code == 401
    r = client.get("/api/system/curve?tf=1h", auth=a)
    assert r.status_code == 200
    body = r.json()
    assert body["tf"] == "1h" and body["points"] and body["trades"] == [] and body["missing"] == []
    assert client.get("/api/system/curve?tf=3h", auth=a).status_code == 400
    assert "EquityChart" in client.get("/static/equity.js").text
    assert "--surface" in client.get("/static/theme.css").text
    page = client.get("/control-classic", auth=a).text
    assert "/static/theme.css" in page and "/static/equity.js" in page
    assert "/static/theme.css" in client.get("/explorer", auth=a).text


def test_atlas_card_and_interface_go_through_the_owner_login(client, monkeypatch):
    import requests

    a = ("admin", "pw")
    assert client.get("/api/atlas").status_code == 401 and client.get("/atlas/").status_code == 401
    monkeypatch.delenv("ATLAS_TOKEN", raising=False)
    assert client.get("/api/atlas", auth=a).json()["available"] is False
    assert client.get("/atlas/", auth=a).status_code == 404
    monkeypatch.setenv("ATLAS_TOKEN", "t" * 20)
    monkeypatch.setenv("ATLAS_URL", "http://atlas.test:8080")
    seen = []

    class R:
        status_code, content = 200, b'{"running": true}'
        headers = {"Content-Type": "application/json", "Set-Cookie": "x=1"}

        def raise_for_status(self):
            pass

        def json(self):
            return {"running": True}

    monkeypatch.setattr(requests, "get", lambda url, timeout: seen.append(url) or R())
    monkeypatch.setattr(requests, "request", lambda m, url, **kw: seen.append((m, url, kw.get("data"))) or R())
    assert client.get("/api/atlas", auth=a).json() == {"available": True, "running": True}
    r = client.post("/atlas/api/stop", auth=a, content=b"{}", headers={"Content-Type": "application/json"})
    assert r.status_code == 200 and "set-cookie" not in r.headers
    assert seen == ["http://atlas.test:8080/" + "t" * 20 + "/api/summary",
                    ("POST", "http://atlas.test:8080/" + "t" * 20 + "/api/stop", b"{}")]
