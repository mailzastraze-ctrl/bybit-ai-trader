"""Forward test (shadow book): frozen strategies on unseen data, pre-registered verdict."""

import json
import random
from datetime import timedelta
from pathlib import Path

import pytest
from test_lifecycle import FakeRunner

from aitrader import forward, lab
from aitrader.registry import Registry
from aitrader.research import shadow
from aitrader.settings import Settings
from aitrader.util import iso, utcnow


@pytest.fixture
def env(tmp_path):
    s = Settings(data_dir=tmp_path, app_dir=Path(__file__).resolve().parents[1])
    s.ensure_dirs()
    return s, Registry(s.registry_path)


def _exp(reg, eid, score, hours_ago=48, folds=(0.02, 0.01, 0.01, -0.005), revalidates=None):
    fin = iso(utcnow() - timedelta(hours=hours_ago))
    reg.upsert("experiments", {"id": eid, "created": fin, "family": "trend_ema", "status": "done", "finished": fin,
                               "spec": {"family": "trend_ema", "pairs": ["BTC/USDT:USDT", "ETH/USDT:USDT"],
                                        **({"revalidates": revalidates} if revalidates else {})},
                               "result": {"params": {"fast": 10}, "pairs": ["BTC/USDT:USDT"], "score": score,
                                          "verdict": "rejected", "oos": {"profit_factor": 1.1, "trades": 40},
                                          "folds": [{"oos": {"total_return": x}} for x in folds]}})


def _rows(n, edge_top, edge_rest, days=20, per_day=2, seed=1):
    rng, now, rows = random.Random(seed), utcnow(), []
    for i in range(n):
        top = i < n // 4
        trades = []
        for d in range(days):
            for _ in range(per_day):
                ts = iso(now - timedelta(days=days - d))[:16]
                trades.append([ts, rng.gauss(edge_top if top else edge_rest, 0.002)])
        rows.append({"id": f"x{i:05d}", "score": 10 - i * 0.1, "freeze": iso(now - timedelta(days=days + 1)),
                     "trades": trades, "variant": "v"})
    return rows


def test_book_freezes_finished_experiments_but_not_revalidations(env):
    s, reg = env
    _exp(reg, "x1", 0.5)
    _exp(reg, "x2", 0.1, revalidates="prod-1")
    b = forward.book(reg)
    assert [e["id"] for e in b] == ["x1"] and b[0]["params"] == {"fast": 10} and b[0]["freeze"]
    assert lab.build_state(s, reg)["shadow"][0]["id"] == "x1"


def test_verdict_is_too_early_without_enough_evidence():
    rows = _rows(8, 0.002, 0.0, days=3, per_day=1)
    assert forward.summarize(rows)["verdict"] == "too_early"


def test_verdict_works_when_top_quartile_keeps_its_edge():
    # v2: the decision needs ≥ 90 forward days (20 days of a strong edge is still an early read)
    assert forward.summarize(_rows(40, 0.0015, -0.0005))["verdict"] == "early_positive"
    v = forward.summarize(_rows(40, 0.0015, -0.0005, days=120))
    assert v["verdict"] == "works" and v["top"]["trades"] >= 200 and v["top"]["pf"] > 1.15
    assert v["rank_corr"] > 0  # the backtest ranking predicted the forward ranking


def test_verdict_not_working_when_best_ranked_lose():
    assert forward.summarize(_rows(40, -0.001, 0.0))["verdict"] == "early_negative"  # v2: < 90 days
    v = forward.summarize(_rows(40, -0.001, 0.0, days=100))
    assert v["verdict"] == "not_working"


def test_persistence_indicator_from_walk_forward_folds(env):
    _, reg = env
    for i in range(6):
        _exp(reg, f"xp{i}", 0.1, folds=(0.02, 0.01, 0.01, 0.01))
    for i in range(4):
        _exp(reg, f"xn{i}", 0.1, folds=(-0.02, -0.01, -0.01, 0.0))
    p = forward.persistence(reg)
    assert p["experiments"] == 10 and p["p_second_pos_if_first_pos"] == 1.0 and p["p_second_pos_if_first_neg"] == 0.0


def test_apply_stores_verdict_and_promotes_forward_winners(env):
    s, reg = env
    _exp(reg, "xwin000001", 0.9)
    _exp(reg, "xlose00002", 0.8)
    now = utcnow()
    win = [[iso(now - timedelta(hours=h))[:16], 0.002 if h % 3 else -0.001] for h in range(1, 31)]
    lose = [[iso(now - timedelta(hours=h))[:16], -0.001] for h in range(1, 31)]
    res = lab.apply_import(s, reg, {"shadow": {"results": [
        {"id": "xwin000001", "score": 0.9, "freeze": iso(now - timedelta(days=2)), "pairs": ["BTC/USDT:USDT"], "trades": win},
        {"id": "xlose00002", "score": 0.8, "freeze": iso(now - timedelta(days=2)), "pairs": ["BTC/USDT:USDT"], "trades": lose}]}})
    assert res["forward"]["promoted"] == 1
    st = reg.one("SELECT stage, note FROM strategies WHERE id='fw-win00000'")
    assert st["stage"] == "exploratory" and "forward-proven" in st["note"]
    assert reg.kv_get("forward")["verdict"] == "too_early"


class _FwRunner(FakeRunner):
    def backtest(self, job, configs, strategy, timerange, fee, out_name):
        out = job.path(out_name)
        out.mkdir(parents=True, exist_ok=True)
        now = utcnow()
        trades = [{"pair": "BTC/USDT:USDT", "open_date": iso(now - timedelta(hours=h + 2)),
                   "close_date": iso(now - timedelta(hours=h)), "profit_abs": 5.0, "stake_amount": 300.0,
                   "leverage": 3.0, "exit_reason": "take_profit"} for h in (1, 10, 100)]
        trades.append(dict(trades[0], exit_reason="force_exit"))
        (out / "bt.json").write_text(json.dumps({"strategy": {"AIPortfolio": {"trades": trades}}}))
        (out / ".last_result.json").write_text(json.dumps({"latest_backtest": "bt.json"}))
        return out


def test_shadow_counts_only_trades_after_the_freeze(env, tmp_path):
    s, _ = env
    entry = {"id": "x1", "family": "trend_ema", "params": {}, "pairs": ["BTC/USDT:USDT"],
             "freeze": iso(utcnow() - timedelta(hours=50)), "score": 1.0}
    res = shadow.run(s, [entry], tmp_path / "sh", workers=1, ft=_FwRunner(True))
    tr = res[0]["trades"]
    assert len(tr) == 2  # the trade opened before the freeze and the force-exit are excluded
    assert abs(tr[0][1] - (5.0 - 900 * 0.0005 * 2) / 10_000) < 1e-9  # slippage haircut applied


def test_book_includes_imported_candidate_strategies(env):
    _, reg = env
    now = iso(utcnow() - timedelta(hours=30))
    reg.upsert("strategies", {"id": "b1-trend-00", "experiment_id": "x-not-here", "family": "trend_ema", "params": {"fast": 9},
                              "pairs": ["ETH/USDT:USDT"], "sides": ["long"], "stage": "exploratory", "score": 0.4,
                              "oos": {"profit_factor": 1.2}, "gates": {}, "live": {}, "created": now, "updated": now,
                              "stage_since": now, "history": []})
    b = forward.book(reg)
    assert b[0]["id"] == "b1-trend-00" and b[0]["kind"] == "strategy" and b[0]["freeze"] == now


def test_external_strategy_imported_frozen_and_tested_with_fixed_config(env, tmp_path, monkeypatch):
    import random as _r

    from aitrader import lab as labmod
    from aitrader.lifecycle import Lifecycle
    from aitrader.research import batch
    from aitrader.research.generator import Generator
    from aitrader.research.pipeline import Pipeline
    s, reg = env
    life = Lifecycle(s, reg)
    assert life.import_external(Path(__file__).resolve().parents[1] / "research" / "external") >= 1
    st = reg.one("SELECT * FROM strategies WHERE id='owner-sol15m-zscore'")
    assert st["stage"] == "exploratory" and st["oos"]["timeframe"] == "15m" and st["params"]["window"] == 200
    assert Lifecycle.tradable_tf(st)  # the 15m demo bot hosts 15m and 1h strategies
    assert not Lifecycle.tradable_tf({"oos": {"timeframe": "5m"}})
    assert any(e["id"] == "owner-sol15m-zscore" and e["timeframe"] == "15m" for e in forward.book(reg))
    state = labmod.build_state(s, reg)
    ext = [e for e in state["external_tests"] if e["id"] == "owner-sol15m-zscore"]
    assert ext
    pairs = ["BTC/USDT:USDT", "ETH/USDT:USDT", "SOL/USDT:USDT", "XRP/USDT:USDT", "DOGE/USDT:USDT", "ADA/USDT:USDT"]
    specs = batch.plan(Generator(s, reg, seed=1), {"external_tests": ext}, pairs, _r.Random(1))
    a, b = next(specs), next(specs)
    assert a["pairs"] == ["SOL/USDT:USDT"] and a["fixed_params"]["z_entry"] == 3.5 and a["timeframe"] == "15m"
    assert "SOL/USDT:USDT" not in b["pairs"] and b["external"] == "owner-sol15m-zscore"
    runner = FakeRunner(True)
    res = Pipeline(s, reg, runner).run(reg.new_experiment(a["family"], a), a)
    assert not any(c == "hyperopt" for c in runner.calls)  # fixed configuration: no search
    assert res["params"]["window"] == 200 and res["timeframe"] == "15m"
    labmod.apply_import(s, reg, {"batch_id": "b-ext", "experiments_full": [
        {"id": "xext000001", "spec": a, "result": res, "finished": iso()}], "candidates": []})
    assert "owner-sol15m-zscore" in reg.kv_get("external_tested")
    assert not any(e["id"] == "owner-sol15m-zscore" for e in labmod.external_tests(reg))


def test_strategy_cards_explain_every_strategy_in_russian(env):
    from aitrader.families import FAMILIES
    from aitrader.web import cards
    _, reg = env
    _exp(reg, "xcard00001", 0.5)
    reg.kv_set("screen", {"ts": iso(), "top": [{"id": "scr-1", "strategy": "zscore", "family": "zscore_revert",
                                                "pair": "SOL/USDT:USDT", "timeframe": "15m",
                                                "params": {"len": 200, "entry": 3.5, "exit": 1.5},
                                                "exits": {"sl": 3, "tp": 0, "tr": 3}, "B": {"trades": 30, "pf": 1.6, "net": 12.0},
                                                "r2": 0.8, "last90": 4.0, "curve": [[1700000000000, 1.0], [1700100000000, 1.1]]}]})
    out = cards.build(reg)
    kinds = {c["kind"] for c in out["cards"]}
    assert "screen" in kinds and "rejected" not in kinds and out["counts"]["rejected"] >= 1  # weeded out: counted, not shown
    scr = next(c for c in out["cards"] if c["kind"] == "screen")
    assert "200 свечей" in scr["idea"] and "3.5σ" in scr["idea"] and scr["exits"].startswith("стоп 3×ATR")
    for fam in FAMILIES:  # every family has a plain-language explanation
        assert cards.idea(fam, FAMILIES[fam].defaults())
    # an autopilot survivor: the ~3-year record on the card and all seven checks explained
    reg.kv_set("screen", {"ts": iso(), "swing_tested": 40, "swing_passed_checks": 9, "swing_decoy_survivors": 3.5,
                          "swing_survivors": 2, "swing_coins_covered": 11, "top": [{
                              "id": "scr-2", "strategy": "ema_cross", "family": "ema_cross", "mode": "swing", "pair": "BTC/USDT:USDT",
                              "pairs": ["BTC/USDT:USDT", "ETH/USDT:USDT"], "timeframe": "6h", "params": {"fast": 47, "slow": 76, "trend": 0},
                              "exits": {"sl": 2, "tp": 2, "tr": 0}, "A": {"trades": 39, "pf": 2.66, "net": 192.5, "dd": 14.2, "tpm": 1.1, "years": 3.0},
                              "B": {"trades": 1, "pf": 99, "net": 5.6}, "wf": {"trades": 12, "pf": 1.8, "net": 21.0},
                              "mc": {"dd95": 22.0, "ploss": 1.0}, "coins": {"tested": 15, "pass": 2}, "robust": 0.8, "r2": 0.9,
                              "last90": 5.6, "luck_share": 0.1, "holdout_from": 1700000000000, "wf_from": 1690000000000,
                              "curve": [[1600000000000, 1.0], [1700100000000, 2.9]]}]})
    out = cards.build(reg)
    ap = next(c for c in out["cards"] if c.get("autopilot"))
    assert ap["oos"]["profit_factor"] == 2.66 and ap["oos"]["total_return"] == 1.925 and len(ap["autopilot"]["checks"]) == 7
    assert out["autopilot"]["swing_survivors"] == 2 and ap["pairs"] == ["BTC/USDT:USDT", "ETH/USDT:USDT"]


def test_preregistered_hypothesis_is_shadow_only_and_reported_apart(env):
    """H1 legs (research/hypotheses): forward book from their first import, frozen across
    restarts, never a strategy (no walk-forward, demo or promotion), outside the research verdict."""
    from aitrader.lifecycle import Lifecycle
    s, reg = env
    life = Lifecycle(s, reg)
    hdir = Path(__file__).resolve().parents[1] / "research" / "hypotheses"
    assert life.import_hypotheses(hdir) == 2
    first = dict(reg.kv_get("hypotheses"))
    assert life.import_hypotheses(hdir) == 0 and reg.kv_get("hypotheses") == first  # freeze kept on restart
    assert not reg.q("SELECT id FROM strategies WHERE id LIKE 'h1-%'")  # never a tradable strategy
    legs = {e["id"]: e for e in forward.book(reg) if e.get("kind") == "hypothesis"}
    assert set(legs) == {"h1-tsmom-4h-12d", "h1-tsmom-4h-84d"}
    assert legs["h1-tsmom-4h-12d"]["params"]["lookback"] == 72 and legs["h1-tsmom-4h-84d"]["params"]["lookback"] == 504
    assert all(e["timeframe"] == "4h" and e["hypothesis"] == "H1" for e in legs.values())
    # research rows decide the verdict; H1 (+ the benchmark as its 30-day leg) is reported apart
    rows = _rows(8, 0.002, 0.0)
    hyp = [{**r, "id": hid, "hypothesis": "H1", "score": 0.0} for r, hid in zip(_rows(2, 0.01, 0.01, seed=5), sorted(legs), strict=True)]
    bench = [{**_rows(1, -0.001, -0.001, seed=7)[0], "id": "benchmark-tsmom-4h-30d", "benchmark": True}]
    plain = forward.summarize(rows + bench)
    out = forward.summarize(rows + bench + hyp)
    assert out["top"] == plain["top"] and out["verdict"] == plain["verdict"]
    h1 = out["hypotheses"]["H1"]
    assert h1["strategies"] == 3 and "benchmark-tsmom-4h-30d" in h1["legs"] and h1["pnl_pct"] > 0
    # a forward winner that is a hypothesis is never promoted to demo trading
    assert forward._promote(reg, hyp) == 0


# ---------------------------------------------------------------- audit 22.11: 60-day book vs 90-day decision
def _forward_result(eid, days_ago, per_day=2, edge=0.002, seed=3):
    """A lab forward result for a strategy frozen `days_ago` days ago, trading every day since
    (up to its 60-day book life)."""
    rng, now = random.Random(seed), utcnow()
    life = min(days_ago, forward.BOOK_MAX_AGE_DAYS)
    trades = [[iso(now - timedelta(days=days_ago - d))[:16], rng.gauss(edge, 0.002)]
              for d in range(life) for _ in range(per_day)]
    return {"id": eid, "score": 1.0, "freeze": iso(now - timedelta(days=days_ago)), "trades": trades, "ok": True,
            "variant": "v"}


@pytest.mark.parametrize("hours, in_book", [(59 * 24, True), (60 * 24 - 1, True), (60 * 24 + 1, False),
                                             (61 * 24, False), (90 * 24, False), (100 * 24, False)])
def test_book_life_is_60_days(env, hours, in_book):
    s, reg = env
    _exp(reg, "x1", 0.5, hours_ago=hours)
    assert bool(forward.book(reg)) is in_book


def test_forward_record_outlives_the_60_day_book_so_the_90_day_decision_can_happen(env):
    """Strategies leave the book (no more re-tests) at 60 days, but their forward record must
    stay: the pre-registered decision needs 90 days of forward data. Before the fix every result
    older than 60 days was deleted, so `forward_days` never exceeded 60 and the verdict was stuck
    at 'early read' forever (the 19.02.2027 decision could never fire)."""
    s, reg = env
    ages = [100, 95, 90, 80, 61, 59, 30, 10]
    for i, a in enumerate(ages):
        _exp(reg, f"x{i}", 1.0 - i * 0.1, hours_ago=a * 24)
    payload = {"results": [{**_forward_result(f"x{i}", a, seed=i), "score": 1.0 - i * 0.1} for i, a in enumerate(ages)]}
    forward.apply(reg, payload)
    kept = reg.kv_get("forward_results")
    assert set(kept) == {f"x{i}" for i in range(len(ages))}  # every record kept, re-tested or not
    summ = reg.kv_get("forward")
    assert summ["calendar_days"] >= 90  # the oldest record is still there (was deleted at 60 days)
    assert len(forward.book(reg)) == 3  # only the young ones are still re-tested: no extra lab load
    # records far past any decision window are dropped, so the store stays bounded
    payload2 = {"results": [_forward_result("x99", 200)]}
    _exp(reg, "x99", 0.1, hours_ago=200 * 24)
    forward.apply(reg, payload2)
    assert "x99" not in reg.kv_get("forward_results")


# ---------------------------------------------------------------- audit 22.11 (rev. 2): observed days, not calendar age
def _cohort(n, freeze_day, last_day, now, edge_top=0.0015, edge_rest=-0.0005, per_day=2, stamp=True, seed=11):
    """n research strategies frozen on `freeze_day` (days before `now` = 90 - freeze_day …),
    tested (and trading) only until `last_day`; days are counted from now - 90 days."""
    rng, t0, rows = random.Random(seed), now - timedelta(days=90), []
    for i in range(n):
        top = i < n // 4
        fz = t0 + timedelta(days=freeze_day, hours=1)
        trades = [[iso(t0 + timedelta(days=d, hours=12))[:16], rng.gauss(edge_top if top else edge_rest, 0.002)]
                  for d in range(freeze_day + 1, last_day) for _ in range(per_day)]
        r = {"id": f"c{freeze_day:02d}-{i:03d}", "score": 10 - i * 0.1, "freeze": iso(fz), "trades": trades, "variant": "v"}
        if stamp:
            r["tested_until"] = iso(t0 + timedelta(days=last_day))
        rows.append(r)
    return rows


@pytest.mark.parametrize("stamp", [True, False])
def test_no_final_verdict_when_observation_stopped_at_60_days_but_the_calendar_says_90(stamp):
    """The cohort left the book at day 60 (no re-tests, no new trades); the calendar reaches 90
    days. Counting calendar age, the strong edge would read as 'works' – a final verdict on 60 days
    of data. Only observed days count, so the read stays early (with or without the test stamp)."""
    now = utcnow()
    rows = _cohort(40, 0, 60, now, stamp=stamp)
    v = forward.summarize(rows, now=now)
    assert v["calendar_days"] >= 89.9
    assert 58 <= v["forward_days"] <= 61  # observed days of the top quartile
    assert v["verdict"].startswith("early_")
    assert v["verdict"] not in ("works", "not_working", "inconclusive")


def test_final_verdict_needs_90_observed_days_of_a_continuous_research_process():
    """New strategies keep being frozen and each is observed for its 60-day book life: together
    they cover 90 days, so the pre-registered decision can happen."""
    now = utcnow()
    rows = []
    for k, fday in enumerate(range(0, 90, 10)):  # a new batch every 10 days
        rows += _cohort(8, fday, min(fday + 60, 90), now, seed=k)
    v = forward.summarize(rows, now=now)
    assert v["forward_days"] >= 88
    assert v["verdict"] in ("works", "inconclusive", "not_working")


def test_a_stale_strategy_does_not_dilute_the_active_ones():
    """Equal weight across strategies *under test that day*: a record whose observation ended is not
    a zero in later days, and a strategy not yet frozen is not a zero in earlier days."""
    now = utcnow()
    a = _cohort(1, 0, 60, now, edge_top=0.01, seed=1)[0] | {"id": "a"}
    b = _cohort(1, 60, 90, now, edge_top=0.01, seed=2)[0] | {"id": "b"}
    a["trades"] = [[ts, 0.01] for ts, _ in a["trades"]]
    b["trades"] = [[ts, 0.01] for ts, _ in b["trades"]]
    series = forward._daily_series([a, b], now)
    handover = a["tested_until"][:10]  # both are under test that day (a's last, b's first)
    traded = [v for d, v in series.items() if v and d != handover]
    assert len(traded) > 50 and all(v == pytest.approx(0.02) for v in traded)  # 2 trades of 1 % a day, never halved


def test_benchmark_is_compared_on_the_same_observed_days_only():
    now = utcnow().replace(hour=12, minute=0, second=0, microsecond=0)  # mid-day: the day windows never cut a trade
    bench = _cohort(1, 0, 90, now, edge_top=0.004, seed=3)[0] | {"id": "bench", "benchmark": True}
    top = _cohort(4, 50, 90, now, edge_top=0.0, edge_rest=0.0, seed=4)
    vs = forward.versus(top[:1], [bench], now=now)
    assert 38 <= vs["days"] <= 41  # days 50–90 only, not the benchmark's 90
    in_window = sum(x for ts, x in bench["trades"] if ts >= iso(now - timedelta(days=40))[:10])
    assert vs["bench_pct"] == pytest.approx(round(in_window * 100, 3), abs=0.05)


def test_apply_stamps_the_test_time_and_stops_the_clock_when_a_record_leaves_the_book(env, monkeypatch):
    """Lab runs every 3 days; one cohort frozen on day 0, no new research. At day 90 its records are
    still kept (evidence), but their observation ended at day 60: no final verdict."""
    s, reg = env
    base = utcnow() - timedelta(days=90)
    clock = {"now": base}
    monkeypatch.setattr(forward, "utcnow", lambda: clock["now"])
    cohort = _cohort(40, 0, 90, base + timedelta(days=90))  # the full would-be trade stream
    for r in cohort:
        reg.upsert("experiments", {"id": r["id"], "created": r["freeze"], "family": "trend_ema", "status": "done",
                                   "finished": r["freeze"], "spec": {"family": "trend_ema", "pairs": ["BTC/USDT:USDT"]},
                                   "result": {"params": {"fast": 10}, "pairs": ["BTC/USDT:USDT"], "score": r["score"],
                                              "verdict": "rejected", "oos": {}}})
    for day in range(1, 91, 3):
        clock["now"] = base + timedelta(days=day)
        in_book = {e["id"] for e in forward.book(reg)}
        results = [{k: v for k, v in r.items() if k != "tested_until"}
                   | {"ok": True, "trades": [t for t in r["trades"] if t[0] <= iso(clock["now"])[:16]]}
                   for r in cohort if r["id"] in in_book]  # the lab only re-tests the book
        forward.apply(reg, {"results": results})
    kept = reg.kv_get("forward_results")
    assert len(kept) == 40  # evidence kept past the book life
    summ = reg.kv_get("forward")
    assert summ["calendar_days"] >= 88 and summ["forward_days"] <= 62
    assert summ["verdict"].startswith("early_")
