import pytest

from aitrader.research import control_lab as lab

END = 18_000 * lab.DAY


def test_signals_use_only_previous_closes_and_trade_next_open():
    bars = [lab.Bar(100, 100)] * 34
    bars[31] = lab.Bar(100, 130)
    bars[32] = lab.Bar(101, 130)
    bars[33] = lab.Bar(110, 1_000_000)  # current day's close cannot change the boundary exit
    signals = lab.control_signals(bars)
    assert not signals["momentum"][31]
    assert signals["momentum"][32]
    metrics = lab.run_spot(bars, signals["momentum"], 31, 33, 1, curve=True)
    c = lab.SPOT_FEE + lab.SLIP
    expected = 110 * (1 - c) / (101 * (1 + c)) - 1
    assert metrics["return"] == pytest.approx(expected)
    assert metrics["curve"][-1] == {"day": 2, "return": pytest.approx(expected)}
    assert metrics["closed_trades"] == 1
    assert metrics["exposure"] == 0.5
    assert metrics["profit_factor"] is None


def test_full_benchmark_uses_same_360_days_and_stresses_four_nonoverlapping_windows():
    first = END - (lab.DAYS + lab.WARMUP) * lab.DAY
    bars = {stamp: lab.Bar(100, 100) for stamp in range(first, END + 1, lab.DAY)}
    result = lab.benchmarks(bars, END)
    assert result["start_ms"] == END - 360 * lab.DAY
    assert result["end_ms"] == END
    assert set(result["rules"]) == {"hold", "momentum", "reversion"}
    hold = result["rules"]["hold"]
    cost = lab.SPOT_FEE + lab.SLIP
    assert hold["return"] == pytest.approx((1 - cost) / (1 + cost) - 1)
    assert hold["stress_return"] < hold["return"] < 0
    assert len(hold["blocks"]) == 4
    assert all(x["return"] == pytest.approx(hold["return"]) for x in hold["blocks"])
    assert result["rules"]["momentum"]["closed_trades"] == 0
    assert result["rules"]["reversion"]["return"] == 0
    del bars[END - lab.DAY]
    with pytest.raises(lab.DataUnavailable, match="incomplete spot history"):
        lab.benchmarks(bars, END)


def _tickers(rate="0.001"):
    spot = {"bid1Price": "99", "ask1Price": "101", "bid1Size": "5", "ask1Size": "3"}
    perp = {"bid1Price": "102", "ask1Price": "103", "bid1Size": "4", "ask1Size": "2",
            "nextFundingTime": str(END + lab.HOUR), "fundingIntervalHour": "8",
            "deliveryTime": "0", "fundingRate": rate, "markPrice": "102.5"}
    return spot, perp


@pytest.mark.parametrize("rate", ["0.001", "-0.001", "0"])
def test_funding_models_four_taker_fills_and_cost_of_both_legs(rate):
    spot, perp = _tickers(rate)
    data = lab.funding_snapshot(spot, perp, END)
    cost = 3 + 200 * lab.SPOT_FEE + 205 * lab.PERP_FEE + 405 * lab.SLIP
    assert data["max_capital"] == 406
    assert data["basis"] == pytest.approx(205 / 200 - 1)
    assert data["cost"] == pytest.approx(cost / 203)
    assert data["one_payment_net"] == pytest.approx((102.5 * float(rate) - cost) / 203)
    assert (data["payments_to_break_even"] is not None) == (float(rate) > 0)


def test_funding_drops_malformed_books_and_already_settled_quotes():
    spot, perp = _tickers()
    with pytest.raises(lab.DataUnavailable, match="schedule"):
        lab.funding_snapshot(spot, perp, END + lab.HOUR)
    spot["bid1Price"] = "102"
    with pytest.raises(lab.DataUnavailable, match="crossed"):
        lab.funding_snapshot(spot, perp, END)


def test_hedge_has_actual_short_side_funding_basis_and_cost_without_boundary_payments():
    t = END - lab.DAY
    spot = {t: lab.Bar(100, 100), END: lab.Bar(110, 110)}
    perp = {t: lab.Bar(101, 101), END: lab.Bar(109, 109)}
    rates = {t: 0.1, t + 8 * lab.HOUR: 0.002, t + 16 * lab.HOUR: -0.001, END: 0.1}
    marks = {stamp: lab.Bar(100, 100) for stamp in range(t, END, lab.HOUR)}
    marks[t + 15 * lab.HOUR] = lab.Bar(100, 120)
    result = lab.replay_hedge(spot, perp, marks, rates, t, END)
    fees, slip = 210 * (lab.SPOT_FEE + lab.PERP_FEE), 420 * lab.SLIP
    actual_funding = 100 * 0.002 - 120 * 0.001
    assert result["payments"] == 2
    assert result["mark_hours"] == 24
    assert result["max_mark_rise"] == pytest.approx(120 / 101 - 1)
    assert result["positive_payments"] == 1
    assert result["funding"] == pytest.approx(actual_funding / 201)
    assert result["basis"] == pytest.approx(2 / 201)
    assert result["return"] == pytest.approx((actual_funding + 2 - fees - slip) / 201)
    assert result["stress_return"] < result["return"]
    # No funding event needs this candle, but its absence invalidates the margin path.
    del marks[t + 3 * lab.HOUR]
    with pytest.raises(lab.DataUnavailable, match="incomplete hourly mark") as missing:
        lab.replay_hedge(spot, perp, marks, rates, t, END)
    assert missing.value.code == "mark_gap"
    marks[t + 3 * lab.HOUR] = lab.Bar(100, 100, 202)
    with pytest.raises(lab.DataUnavailable, match="exhaust 1x collateral") as exhausted:
        lab.replay_hedge(spot, perp, marks, rates, t, END)
    assert exhausted.value.code == "margin_exhausted"
    del rates[t + 8 * lab.HOUR]
    with pytest.raises(lab.DataUnavailable, match="funding gap"):
        lab.replay_hedge(spot, perp, marks, rates, t, END)


def test_daily_parser_does_not_silently_repair_duplicates_or_nonfinite_close():
    candle = [str(END), "100", "101", "99", "100"]
    with pytest.raises(lab.DataUnavailable, match="duplicate"):
        lab.bars_from_rows([candle, candle], lab.DAY)
    candle[-1] = "NaN"
    with pytest.raises(lab.DataUnavailable, match="non-finite"):
        lab.bars_from_rows([candle], lab.DAY)
    candle[-1] = "102"
    with pytest.raises(lab.DataUnavailable, match="inconsistent OHLC"):
        lab.bars_from_rows([candle], lab.DAY)


def test_ticker_cache_refreshes_at_the_snapshot_expiry_even_with_ttl_left(monkeypatch):
    pytest.importorskip("fastapi")
    from aitrader.web import control_lab as routes

    monkeypatch.setattr(routes, "_cache", {})
    clock = [100.0]
    monkeypatch.setattr(routes.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(routes.time, "time", lambda: clock[0])
    calls = []

    def load():
        calls.append(clock[0])
        return {"available": True, "expires_ms": (clock[0] + 10) * 1000}

    assert routes._cached("tickers", 0, 60, load)["expires_ms"] == 110_000
    clock[0] = 109.0
    assert routes._cached("tickers", 0, 60, load)["expires_ms"] == 110_000
    clock[0] = 110.0
    assert routes._cached("tickers", 0, 60, load)["expires_ms"] == 120_000
    assert calls == [100.0, 110.0]


def test_lab_routes_require_auth_and_reject_untracked_assets(monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from aitrader.web import app as web
    from aitrader.web import control_lab as routes

    monkeypatch.setattr(web.S, "web_password", "lab-test")
    monkeypatch.setattr(web.S, "web_user", "admin")
    monkeypatch.setattr(routes, "_cache", {})
    monkeypatch.setattr(routes, "_tickers", lambda: {"available": True, "markets": {}})
    monkeypatch.setattr(routes, "_history", lambda symbol, _: {"available": True, "symbol": symbol})
    client = TestClient(web.app)
    for path in ("/control-lab", "/api/control-lab/funding", "/api/control-lab/history",
                 "/api/control-lab/search-validation", "/api/control-lab/shadow-pilot"):
        assert client.get(path).status_code == 401
    creds = ("admin", "lab-test")
    assert client.get("/control-lab", auth=creds).status_code == 200
    report = client.get("/api/control-lab/search-validation", auth=creds)
    assert report.status_code == 200
    assert {row["name"] for row in report.json()["labs"]} == {"Atlas", "Автолаб", "Patternlab"}
    for row in report.json()["labs"]:
        for arm in ("old", "new"):
            for stats in row[arm]["scenarios"].values():
                assert stats["total"] == 12
                assert 0 <= stats["markets"] <= stats["total"]

    pilot = client.get("/api/control-lab/shadow-pilot", auth=creds)
    assert pilot.status_code == 200 and pilot.json()["mode"] == "retrospective"
    assert pilot.json()["arms"]["cash"]["metrics"]["ret"] == 0
    assert client.get("/api/control-lab/funding", auth=creds).json()["available"]
    assert client.get("/api/control-lab/history?symbol=MNTUSDT", auth=creds).json()["symbol"] == "MNTUSDT"
    assert client.get("/api/control-lab/history?symbol=UNKNOWNUSDT", auth=creds).status_code == 422
    assert client.post("/api/control-lab/history", auth=creds).status_code == 405


def test_history_paginates_without_duplicate_or_future_rows(monkeypatch):
    pytest.importorskip("fastapi")
    from aitrader.web import control_lab as routes

    start, end = END - 10 * lab.DAY, END
    hourly = [end - i * lab.HOUR for i in range(1, 243)]
    cursors = []

    def mock(path, category, **params):
        assert (path, category, params["symbol"]) == ("funding/history", "linear", "MNTUSDT")
        cursors.append(params["endTime"])
        page = [t for t in hourly if t <= params["endTime"]][:params["limit"]]
        return [{"symbol": "MNTUSDT", "fundingRateTimestamp": str(t), "fundingRate": "-0.001"}
                for t in page], end

    monkeypatch.setattr(routes, "_market", mock)
    funding = routes._funding_rates("MNTUSDT", start, end)
    assert len(cursors) == 2
    assert cursors[1] == end - 200 * lab.HOUR - 1
    assert set(funding) == set(hourly)
    assert funding[start] == -0.001
