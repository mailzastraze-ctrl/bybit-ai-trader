"""The deployed Demo roster admits nine strategies and retains retired configurations for exits.

Owner, 07.12.2026 16:48 (Осло): «Заменить только MNT на новую конфигурацию. Сохранить остальные 10 стратегий, плечо 7× и
текущую экономику. На 8× не переходить. Не трогать существующие открытые позиции.»
"""
import json
from pathlib import Path

import pytest

from aitrader import demo_approvals, tradfi
from aitrader.families import demo_year
from aitrader.families.demo14 import candidate_rows
from aitrader.families.external import MODELS
from aitrader.lifecycle import Lifecycle
from aitrader.manifest import Manifest
from aitrader.registry import Registry
from aitrader.research.screen import to_params
from aitrader.settings import EQUAL_DEMO_LEVERAGE, Settings

ROOT = Path(__file__).resolve().parents[1]
OLD_MNT = "uni-e40b80cc37"
NEW_MNT = "uni-eb93b51347"
OLD_ROW = {"id": "uni-e40b80cc37", "pair": "MNT/USDT:USDT", "family": "macd_cross", "strategy": "macd", "name": "MACD", "timeframe": "2h", "params": {"fast": 18, "slow": 48, "signal": 9, "zero": 1}, "exits": {"sl": 2.5, "tp": 3, "tr": 3}, "beats_luck": True}  # config/demo-approvals.json of 07.12 13:40
TEN = {"SKL/USDT:USDT": "uni-eb6b2d45c0", "VET/USDT:USDT": "uni-0050e75726", "OG/USDT:USDT": "uni-70ec7b4d36",
       "ARPA/USDT:USDT": "uni-0d81fda780", "UMA/USDT:USDT": "uni-5f012907f0", "JST/USDT:USDT": "uni-a88461bdce",
       "CHZ/USDT:USDT": "uni-37e8f3e735", "ZEC/USDT:USDT": "uni-2aa1811082", "BNB/USDT:USDT": "uni-9a82e0b46f",
       "SUI/USDT:USDT": "uni-b5a61aa27d"}
EXPERIMENTS = {r["pair"]: r["id"] for r in candidate_rows()}
REMOVED = {**EXPERIMENTS, **{p: sid for p, sid in TEN.items()
                             if p not in demo_year.ORIGINALS and p not in demo_year.RETURNED}}
# UMA back by the owner's word, 13.12; Atlas' SOL added by his word the same day (aitrader.families.atlas)
ROSTER = demo_year.ORIGINALS | demo_year.APPROVED | demo_year.RETURNED | demo_year.ATLAS


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("DEMO_CORE", raising=False)
    monkeypatch.setenv("DEMO_PASSED_ONLY", "1")
    monkeypatch.setenv("AITRADER_TRADFI_FILE", str(tmp_path / "aitrader" / "tradfi_instruments.json"))
    s = Settings(data_dir=tmp_path, app_dir=ROOT)
    s.ensure_dirs()
    yield s, Registry(s.registry_path)
    tradfi._apply({})


def test_exact_owner_roster_and_7x():
    doc = json.loads((ROOT / "config" / "demo-approvals.json").read_text())
    assert doc["approved"] == ROSTER
    assert doc["experimental"]["approved"] == {}
    assert doc["removals"]["retired_from_entries"] == REMOVED
    for exact in candidate_rows():
        row = doc["coins"][exact["pair"]][0]
        assert all(row[k] == v for k, v in exact.items())
        assert row["beats_luck"] is False and row["research_status"] == "failed"
        assert row["id"] not in demo_approvals.pass_history({}, doc)
    assert EQUAL_DEMO_LEVERAGE == 7.0
    row = doc["coins"]["MNT/USDT:USDT"][0]
    assert row["id"] == NEW_MNT and row["timeframe"] == "2h" and row["beats_luck"] is True
    assert row["params"] == {"model": "macd_adx", "fast": 14, "slow": 34, "signal": 9, "zero": 1, "adx": 20}
    assert row["exits"] == {"sl": 2, "tp": 2, "tr": 3, "hold": 500}
    p = to_params(row)
    assert MODELS[int(p["ext_model"])] == "macd_adx" and (p["sl_atr"], p["lab_tp"], p["lab_trail"], p["max_hold"]) == (2, 2, 3, 500)


def test_manifest_admits_ten_and_an_open_old_mnt_trade_keeps_its_own_rules(env):
    s, reg = env
    life = Lifecycle(Settings(data_dir=s.data_dir, app_dir=ROOT), reg)
    # the old MNT strategy is known to the registry (it traded) and holds an open trade
    life.ensure_universe_strategy(OLD_ROW)
    man = life.build_manifest([{"enter_tag": OLD_MNT, "pair": "MNT/USDT:USDT"}], set(), False)
    entry = {(p, x.id) for x in man.sleeves if x.accept_entries for p in x.pairs}
    assert entry == set(ROSTER.items())
    assert len(man.entry_pairs()) == 11 and man.capital_slots == 11  # UMA back (13.12), Atlas SOL the eleventh
    assert Manifest.from_dict(man.to_dict()).capital_slots == 11
    for pair, sid in REMOVED.items():
        assert pair not in man.entry_pairs() or ROSTER.get(pair) not in (None, sid)  # SOL: Atlas' strategy since 13.12
        assert man.by_id(sid) is None or not man.by_id(sid).accept_entries
    new = man.by_id(NEW_MNT)
    assert new.family == "external_frozen" and new.timeframe == "2h" and new.pairs == ["MNT/USDT:USDT"]
    held = man.by_id(OLD_MNT)                    # the open trade ends on its own entry rules' exits
    assert held is not None and held.stage == "closing" and not held.pairs and held.timeframe == "2h"
    assert held.family == "macd_cross" and held.params["macd_fast"] == 18 and held.params["sl_atr"] == 2.5


@pytest.mark.parametrize("corrupt", ["remove", "recipe", "fake_green", "other_id"])
def test_experiment_does_not_generalize_research_gate(env, monkeypatch, corrupt):
    s, reg = env
    doc = json.loads((ROOT / "config" / "demo-approvals.json").read_text())
    doc.pop("adaptive", None)
    pair = "SOL/USDT:USDT"
    row = doc["coins"][pair][0]
    doc["approved"][pair] = row["id"]
    doc["experimental"]["approved"][pair] = row["id"]
    if corrupt == "remove":
        doc["experimental"]["approved"].pop(pair)
    elif corrupt == "recipe":
        row["params"]["recipe"][0] += 1
    elif corrupt == "fake_green":
        row["beats_luck"] = True
    else:
        row["id"] = "unapproved-other"
        doc["approved"][pair] = row["id"]
        doc["experimental"]["approved"][pair] = row["id"]
    monkeypatch.setattr(demo_approvals, "snapshot", lambda _: doc)
    with pytest.raises(ValueError, match="Invalid approval"):
        Lifecycle(s, reg).build_manifest([], set(), False)


@pytest.mark.parametrize("pair,sid", list(REMOVED.items()))
def test_removed_strategy_retains_open_position_exit_rules(env, pair, sid):
    s, reg = env
    life = Lifecycle(s, reg)
    doc = demo_approvals.snapshot(s.config_dir)
    row = next(c for c in doc["coins"][pair] if c["id"] == sid)
    frozen = life.ensure_universe_strategy(row)
    man = life.build_manifest([{"enter_tag": sid, "pair": pair}], set(), False)
    held = man.by_id(sid)
    assert held is not None and held.stage == "closing" and not held.accept_entries
    assert held.params == frozen["params"] and held.timeframe == row["timeframe"]
    assert pair not in man.entry_pairs() or ROSTER.get(pair) not in (None, sid)  # SOL: Atlas' strategy since 13.12
    assert set(man.entry_pairs()) == set(ROSTER)


@pytest.mark.parametrize("candidate", demo_year.candidate_rows(), ids=lambda row: row["pair"])
def test_year_recipe_keeps_exact_exits_and_has_no_research_pass(candidate, env):
    from aitrader import adaptive
    from aitrader.util import read_json

    s, reg = env
    doc = demo_approvals.snapshot(s.config_dir)
    trade = read_json(s.config_dir / "trade.json")
    live = Lifecycle(s, reg).build_manifest([], set(), False)
    row = next(x for x in doc["coins"][candidate["pair"]] if x["id"] == candidate["id"])
    sleeve = live.owner_of(candidate["pair"])
    assert sleeve.id == candidate["id"] and sleeve.timeframe == candidate["timeframe"]
    x = candidate["exits"]
    assert (sleeve.params["sl_atr"], sleeve.params["lab_tp"], sleeve.params["lab_trail"]) == (x["sl"], x["tp"], x["tr"])
    assert sleeve.params["max_hold"] == (x["hold"] or 500)
    assert demo_year.unlimited_hold(sleeve.id) is (x["hold"] == 0)
    assert demo_approvals.year_experiment(row, doc, trade)
    assert not demo_approvals.year_experiment(row, doc, trade | {"exchange": {"name": "bybit", "demo_trading": False}})
    assert not demo_approvals.year_experiment(row | {"exits": x | {"sl": x["sl"] + 0.1}}, doc, trade)
    assert set(adaptive.book(doc, trade).adaptable) == set(demo_year.ORIGINALS)
    assert row["id"] not in demo_approvals.pass_history({}, doc)
