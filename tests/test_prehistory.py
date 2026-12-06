"""Prehistory exam helpers (scripts/prehistory_data.py, scripts/prehistory_report.py)."""

import math
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
pdata = pytest.importorskip("prehistory_data", reason="scripts/ is not in the Freqtrade image")
prep = pytest.importorskip("prehistory_report", reason="scripts/ is not in the Freqtrade image")


def test_candidates_cover_the_thousand_prefixes():
    assert pdata.candidates("1000FLOKI")[:2] == ["1000FLOKIUSDT", "FLOKIUSDT"]
    assert "1000SHIBUSDT" in pdata.candidates("SHIB1000")
    assert pdata.candidates("CAKE")[0] == "CAKEUSDT"


def _bybit(n=800, seed=1):
    random.seed(seed)
    t0 = 1_692_835_200_000
    c = [1.0]
    for _ in range(n - 1):
        c.append(c[-1] * math.exp(random.gauss(0, 0.01)))
    return t0, {"t": [t0 + i * pdata.H2 for i in range(n)], "c": c}


def test_same_asset_finds_the_price_scale():
    t0, by = _bybit()
    rows = [(t, 0, 0, 0, x / 1000, 1) for t, x in zip(by["t"], by["c"], strict=True)]
    chk = pdata.same_asset(rows, by, t0)
    assert chk["ok"] and chk["scale"] == 1000.0


def test_same_asset_rejects_another_coin():
    t0, by = _bybit()
    _, other = _bybit(seed=2)
    rows = [(t, 0, 0, 0, x, 1) for t, x in zip(by["t"], other["c"], strict=True)]
    chk = pdata.same_asset(rows, by, t0)
    assert chk is None or not chk["ok"]


def test_verdicts():
    ok = {"status": "ok", "pre": {"trades": 40, "net": 30.0, "pf": 1.5}, "p_null": 0.01}
    assert prep.verdict(ok) == "✓ подтверждена"
    assert prep.verdict(ok | {"p_null": 0.15}) == "~ держится"
    assert prep.verdict(ok | {"pre": {"trades": 40, "net": -5.0, "pf": 0.9}}) == "✗ не держится"
    assert prep.verdict(ok | {"pre": {"trades": 5, "net": 30.0, "pf": 2}}) == "мало сделок"
    assert prep.verdict({"status": "short"}) == "ранней истории меньше года"
    assert prep.verdict({"status": "nodata"}) == "нет ранней истории"
