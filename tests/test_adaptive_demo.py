import json
from datetime import timedelta
from pathlib import Path

import pytest
from AIPortfolio import AIPortfolio
from freqtrade.enums import RunMode

from aitrader import adaptive, demo_approvals
from aitrader.families import demo_year
from aitrader.lifecycle import Lifecycle
from aitrader.manifest import ManifestWatcher
from aitrader.registry import Registry
from aitrader.research import adaptive_worker
from aitrader.research.adaptive_rules import choices, month, ms, run_engine
from aitrader.settings import Settings
from aitrader.util import iso, utcnow

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def setup(tmp_path, monkeypatch):
    s = Settings(app_dir=ROOT, data_dir=tmp_path)
    s.lifecycle.demo_mode = "desks"
    s.lifecycle.demo_passed_only = True
    s.ensure_dirs()
    r = Registry(s.registry_path)
    doc = demo_approvals.snapshot(s.config_dir)
    doc["approved"] = demo_year.ORIGINALS | {"VET/USDT:USDT": "uni-0050e75726"}
    for pair, rows in doc["coins"].items():
        if pair in doc["approved"]:
            rows[0]["adaptive_exam"] = {"strict_pass": True, "independent_forward": True, "evidence": "fixture"}
    doc["adaptive"] = {"protocol": 1, "window_months": 12, "portfolio_exam": "fixture"}
    monkeypatch.setattr(demo_approvals, "snapshot", lambda _: doc)
    trade = json.loads((s.config_dir / "trade.json").read_text())
    return s, r, doc, trade


def ack(s):
    watcher = ManifestWatcher(s.manifest_path)
    assert watcher.refresh()
    watcher.acknowledge()


def stage(reg, book, pair, t):
    params = choices(book.roots[pair])[0]["params"]
    with reg.conn() as conn:
        conn.execute(
            "INSERT INTO adaptive_runs VALUES (?, ?, ?, ?, ?)",
            (book.identity, ms(month(t)), iso(t), "{}",
             json.dumps({"lineage": {p: c["id"] for p, c in book.roots.items()}, "changes": {pair: params}})),
        )
    return params


def test_manifest_applies_review_only_when_flat_and_keeps_20_percent(setup):
    s, reg, doc, trade = setup
    book = adaptive.book(doc, trade)
    assert book is not None and book.leverage == 7
    life = Lifecycle(s, reg)
    pair, root = next(iter(book.roots.items()))
    skipped = next(x for x in book.roots if x != pair)
    opened = [{"pair": pair, "enter_tag": root["id"]}]
    old = life.build_manifest(opened, {skipped}, False)
    life.write(old, opened)
    ack(s)
    reg.kv_set("health", {"no_exchange_stop": [], "positions": 1})
    params = stage(reg, book, pair, utcnow())

    assert life.build_manifest(opened, {skipped}, False).owner_of(pair).id == root["id"]
    assert life.build_manifest([], {skipped}, True).owner_of(pair).id == root["id"]
    after = life.build_manifest([], {skipped}, False)
    new = after.owner_of(pair)
    assert new.id.startswith(adaptive.VERSION_PREFIX)
    assert after.capital_slots == 5 and len(after.entry_pairs()) == 4
    assert (new.family, new.timeframe, new.params["sl_atr"]) == (root["family"], root["timeframe"], root["exits"]["sl"])
    assert adaptive.current_configs(reg, book)[pair]["params"] == params
    life.write(after, [])
    ack(s)
    held = life.build_manifest(opened, {skipped}, False).by_id(root["id"])
    assert held.stage == "closing" and held.risk == 0 and held.params == life.ensure_universe_strategy(root)["params"]
    assert reg.one("SELECT loaded FROM adaptive_versions")["loaded"]

    strategy = AIPortfolio(trade | {"runmode": RunMode.LIVE, "aitrader": trade["aitrader"] | {
        "manifest_path": str(s.manifest_path)}})
    strategy._watcher().refresh()
    assert strategy._equal_margin_pair_count() == 5
    assert strategy.leverage(pair, utcnow(), 1.0, 1.0, 20, new.id, "long") == 7


def test_missing_manifest_receipt_rolls_back_once_and_keeps_archive(setup):
    s, reg, doc, trade = setup
    book = adaptive.book(doc, trade)
    life = Lifecycle(s, reg)
    now = utcnow()
    pair, root = next(iter(book.roots.items()))
    life.write(life.build_manifest([], set(), False), [])
    ack(s)
    stage(reg, book, pair, now)
    first = adaptive.resolve(reg, book, s.manifest_path, paused=False, blocked=set(), now=now)
    assert first[pair]["id"] != root["id"]
    life.ensure_universe_strategy(first[pair])
    rolled = adaptive.resolve(reg, book, s.manifest_path, paused=False, blocked=set(),
                              now=now + timedelta(seconds=adaptive.ACK_TIMEOUT + 1))
    assert rolled[pair]["id"] == root["id"]
    assert reg.one("SELECT rollback FROM adaptive_versions")["rollback"]
    assert reg.one("SELECT id FROM strategies WHERE id = ?", (first[pair]["id"],))
    assert adaptive.resolve(reg, book, s.manifest_path, paused=False, blocked=set(),
                            now=now)[pair]["id"] == root["id"]


def test_approval_fails_closed_on_unconfirmed_strategy_or_live_bit(setup):
    s, reg, doc, trade = setup
    assert adaptive.book(doc, trade | {"exchange": trade["exchange"] | {"demo_trading": False}}) is None
    pair = next(iter(doc["approved"]))
    doc["coins"][pair][0]["adaptive_exam"]["independent_forward"] = False
    with pytest.raises(ValueError, match="Invalid adaptive Demo approvals"):
        Lifecycle(s, reg).build_manifest([], set(), False)


def test_monthly_runner_freezes_once_and_only_uses_a_subsequent_holdout(setup, monkeypatch):
    s, reg, doc, trade = setup
    book = adaptive.book(doc, trade)
    cutoff = month(utcnow(), -3)
    pair = next(iter(book.roots))
    chosen = choices(book.roots[pair])[0]
    frozen = []
    monkeypatch.setattr(adaptive_worker, "utcnow", lambda: cutoff + timedelta(minutes=10))
    monkeypatch.setattr(adaptive_worker, "_parity", lambda *_: True)
    reg.kv_set("last_equity", 1000)

    def engine(_, payload):
        mode = payload["mode"]
        if mode == "select":
            return {"candidate": chosen if payload["row"]["root"]["pair"] == pair else None}
        if mode == "confirm":
            assert payload["begin"] == ms(cutoff + timedelta(days=1))
            assert payload["cutoff"] == ms(month(cutoff, 3))
            return {"pass": True, "reason": "confirmed"}
        assert mode == "wallet"
        assert payload["capitalSlots"] == book.capital_slots
        frozen.append(payload)
        return {"final": 1.05 + 0.05 * (len(frozen) == 2), "ddi": 7, "liq": 0, "stopBeyondLiq": 0}

    class Data:
        def history(self, _, tf, *args):
            return {"source": "Bybit fixture", "candles": {tf[0]: {"t": [1]}}}

    monkeypatch.setattr(adaptive_worker, "run_engine", engine)
    assert adaptive_worker.review(s, reg, book, cutoff, Data())
    assert not adaptive_worker.review(s, reg, book, cutoff, Data())
    assert not json.loads(reg.one("SELECT decisions FROM adaptive_runs")["decisions"])["changes"]
    monkeypatch.setattr(adaptive_worker, "utcnow", lambda: month(cutoff, 3) + timedelta(minutes=10))
    assert adaptive_worker.review(s, reg, book, month(cutoff, 3), Data())
    result = reg.one("SELECT decisions FROM adaptive_runs ORDER BY month DESC LIMIT 1")
    assert json.loads(result["decisions"])["changes"] == {pair: chosen["params"]}


def test_node_replay_keeps_entry_version_exit_and_marks_unclosed_trade():
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("Node is required for the replay engine")
    code = """
    const assert = require('node:assert/strict'), E = require('./screener/engine.js');
    const t = [0, 1, 2, 3, 4, 5], c = [100, 100, 105, 109, 111, 120];
    const d = {t,o:c,h:c,l:c,c,v:c};
    const flags = () => new Uint8Array(6);
    const a = Object.fromEntries(['longEntry','shortEntry','longExit','shortExit'].map(k=>[k,flags()]));
    const b = Object.fromEntries(['longEntry','shortEntry','longExit','shortExit'].map(k=>[k,flags()]));
    a.longEntry[0] = 1; a.longExit[3] = 1; b.longExit[2] = 1; b.longEntry[4] = 1;
    const opts = {from:0,to:5,signalsAt:i=>i<2?a:b,markEnd:true,equity:true};
    const r = E.backtest(d, a, {capital:1000, sizing:'pct', sizeValue:100}, opts);
    assert.deepEqual(r.trades.map(x=>[x.ei,x.xi,x.reason]), [[1,4,'signal']]);
    assert(r.eq[5] < r.eq[4]);
    """
    subprocess.run(["node", "-e", code], cwd=ROOT, check=True, capture_output=True)

    # The actual worker entry point accepts a whole screen batch on native input.
    assert run_engine(ROOT, {"mode": "screen", "rows": []}) == []


def test_wallet_stress_keeps_unallocated_margin_out_of_remaining_positions():
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("Node is required for the replay engine")
    code = """
    const assert = require('node:assert/strict');
    const {simulate} = require('./screener/portfolio_audit.js');
    const day = 86400000;
    const trade = {et:day, xt:day + 1, ep:1, r:0.02, dir:1};
    const strategy = {from:0, to:2*day, tiers:[], mmr:0.005, by:{7:{base:[trade]}}};
    const options = {fromMs:0, toMs:3*day, capital:1000};
    assert.equal(simulate([strategy], 7, options).done[0].margin, 1000);
    assert.equal(simulate([strategy], 7, {...options, capitalSlots:10}).done[0].margin, 100);
    """
    subprocess.run(["node", "-e", code], cwd=ROOT, check=True, capture_output=True)


def test_exact_year_signals_match_the_native_replay():
    import shutil

    import numpy as np
    import pandas as pd

    from aitrader.families import demo_year

    if not shutil.which("node"):
        pytest.skip("Node is required for the execution parity check")
    rng = np.random.default_rng(20261212)
    c = 100 * np.exp(rng.normal(0, 0.015, 1100).cumsum())
    o = np.r_[c[0], c[:-1]]
    data = {"o": o, "h": np.maximum(o, c) * 1.003, "l": np.minimum(o, c) * 0.997,
            "c": c, "v": np.full(len(c), 1000)}
    columns = {"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"}
    for row in demo_year.candidate_rows():
        interval = int(row["timeframe"][0]) * 3_600_000
        t = 1767225600000 + np.arange(len(c)) * interval
        df = pd.DataFrame({columns[key]: x for key, x in data.items()})
        df["date"] = pd.to_datetime(t, unit="ms", utc=True)
        market = {"candles": {row["timeframe"]: {key: a.tolist() for key, a in data.items()} | {"t": t.tolist()}},
                  "funding": {"t": [int(t[0])], "r": [0.]}}
        assert adaptive_worker._parity(ROOT, {"row": {"root": row}, "market": market,
                                              "costs": {}, "cutoff": int(t[-1])}, row, int(t[500]))
