"""The deployed demo roster (config/demo-approvals.json) builds exactly the owner's 11 strategies.

Owner, 07.12.2026 16:48 (Осло): «Заменить только MNT на новую конфигурацию. Сохранить остальные 10 стратегий, плечо 7× и
текущую экономику. На 8× не переходить. Не трогать существующие открытые позиции.»
"""
import json
from pathlib import Path

import pytest

from aitrader import tradfi
from aitrader.families.external import MODELS
from aitrader.lifecycle import Lifecycle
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


def test_only_mnt_changed_the_other_ten_and_7x_stay():
    doc = json.loads((ROOT / "config" / "demo-approvals.json").read_text())
    assert doc["approved"] == {**TEN, "MNT/USDT:USDT": NEW_MNT}
    assert EQUAL_DEMO_LEVERAGE == 7.0
    row = doc["coins"]["MNT/USDT:USDT"][0]
    assert row["id"] == NEW_MNT and row["timeframe"] == "2h" and row["beats_luck"] is True
    assert row["params"] == {"model": "macd_adx", "fast": 14, "slow": 34, "signal": 9, "zero": 1, "adx": 20}
    assert row["exits"] == {"sl": 2, "tp": 2, "tr": 3, "hold": 500}
    p = to_params(row)
    assert MODELS[int(p["ext_model"])] == "macd_adx" and (p["sl_atr"], p["lab_tp"], p["lab_trail"], p["max_hold"]) == (2, 2, 3, 500)


def test_manifest_admits_the_eleven_and_an_open_old_mnt_trade_keeps_its_own_rules(env):
    s, reg = env
    life = Lifecycle(Settings(data_dir=s.data_dir, app_dir=ROOT), reg)
    # the old MNT strategy is known to the registry (it traded) and holds an open trade
    life.ensure_universe_strategy(OLD_ROW)
    man = life.build_manifest([{"enter_tag": OLD_MNT, "pair": "MNT/USDT:USDT"}], set(), False)
    entry = {(p, x.id) for x in man.sleeves if x.accept_entries for p in x.pairs}
    assert entry == {(p, sid) for p, sid in {**TEN, "MNT/USDT:USDT": NEW_MNT}.items()}
    assert len(man.entry_pairs()) == 11          # 1/11 of the wallet per entry, as before
    new = man.by_id(NEW_MNT)
    assert new.family == "external_frozen" and new.timeframe == "2h" and new.pairs == ["MNT/USDT:USDT"]
    held = man.by_id(OLD_MNT)                    # the open trade ends on its own entry rules' exits
    assert held is not None and held.stage == "closing" and not held.pairs and held.timeframe == "2h"
    assert held.family == "macd_cross" and held.params["macd_fast"] == 18 and held.params["sl_atr"] == 2.5
