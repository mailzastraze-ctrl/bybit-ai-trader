"""Mass search report (scripts/deep_report.py): champions, new coins at the champions' level, the rest."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

deep_report = pytest.importorskip("deep_report")   # the Freqtrade image carries no scripts/


def _row(pair, sid, score, green=True):
    return {"pair": pair, "id": sid, "name": "Z-score", "timeframe": "4h", "cagr": 50, "desk_score": score,
            "beats_luck": green, "luck": 0.3, "A": {"dd": 10, "pf": 2, "tpm": 1}, "B": {"net": 3}}


def test_new_coins_are_split_by_the_weakest_champion():
    approvals = {"approved": {"ATH/USDT:USDT": "a", "MNT/USDT:USDT": "m"},
                 "coins": {"ATH/USDT:USDT": [_row("ATH/USDT:USDT", "a", 4.5)], "MNT/USDT:USDT": [_row("MNT/USDT:USDT", "m", 8.0)]}}
    deep = {"stats": {"accepted": 3}, "coins": {
        "ATH/USDT:USDT": [_row("ATH/USDT:USDT", "a", 4.6)],
        "SOL/USDT:USDT": [_row("SOL/USDT:USDT", "s", 5.0)],
        "DOGE/USDT:USDT": [_row("DOGE/USDT:USDT", "d", 2.0)],
        "XRP/USDT:USDT": [_row("XRP/USDT:USDT", "x", 9.0, green=False)]}}
    md = deep_report.report(deep, {"stats": {}}, approvals, "3000", "10", "1")
    level = md.split("## Новые монеты")[1].split("## Остальные")[0]
    rest = md.split("## Остальные")[1]
    assert "| SOL |" in level and "| DOGE |" not in level
    assert "| DOGE |" in rest and "| XRP |" not in md.split("## Чемпионы")[1]   # no mark → not listed as new
    assert "| MNT | ничего не прошло" in md and "4,50" in md.split("## Новые монеты")[1].split("\n")[0]
