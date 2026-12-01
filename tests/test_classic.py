"""«Классика»: the simulator passes nothing on a random walk, the control-room store round-trips."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from aitrader import classiclab
from aitrader.registry import Registry

ROOT = Path(__file__).parents[1]
SIM = ROOT / "classic" / "sim.js"


def _series(path: Path, seed: int, mu: float = 0.0, stay: float = 1.0, n: int = 24 * 365 * 4) -> None:
    """Hourly bars of a minute-level walk (highs and lows are the path's real extremes). mu = 0: a martingale,
    no pattern at all; mu > 0: trends that persist (each lasts ~1/(1−stay) minutes of 5), what trend rules live on."""
    rng = np.random.default_rng(seed)
    sd, k = 0.006 / np.sqrt(12), n * 12
    flips = rng.random(k) > stay
    state = np.where(np.cumsum(flips) % 2 == 0, 1.0, -1.0)
    m = np.exp(np.cumsum(rng.normal(state * mu / 12 - sd * sd / 2, sd))).reshape(n, 12) * 100
    o = np.r_[100.0, m[:-1, -1]]
    c, h, low = m[:, -1], np.maximum(m.max(axis=1), o), np.minimum(m.min(axis=1), o)
    t = [1514764800000 + i * 3_600_000 for i in range(n)]
    path.write_text(json.dumps({"t": t, "o": o.tolist(), "h": h.tolist(), "l": low.tolist(), "c": c.tolist(), "v": [1] * n}))


@pytest.mark.skipif(shutil.which("node") is None or not SIM.exists(), reason="node or classic/ not here")
def test_random_charts_rarely_pass_and_persistent_trends_do(tmp_path):
    assets = []
    for k in range(10):
        _series(tmp_path / f"w{k}.json", 100 + k)
        assets.append({"id": f"W{k}", "name": "walk", "file": f"w{k}.json", "source": "test"})
    for k in range(3):
        _series(tmp_path / f"t{k}.json", 300 + k, mu=0.0006, stay=1 - 1 / (12 * 24 * 20))
        assets.append({"id": f"T{k}", "name": "trend", "file": f"t{k}.json", "source": "test"})
    (tmp_path / "assets.json").write_text(json.dumps(assets))
    subprocess.run(["node", str(SIM), "--data", str(tmp_path), "--out", str(tmp_path / "r.json")], check=True,
                   capture_output=True, timeout=300)
    doc = json.loads((tmp_path / "r.json").read_text())
    walk = [r for r in doc["results"] if r["asset"].startswith("W")]
    trend = [r for r in doc["results"] if r["asset"].startswith("T")]
    assert len(walk) == 80 and sum(r["passed"] for r in walk) <= 8          # luck: ~4 in 100 (LUCK_PASS)
    assert all(r["passed"] for r in trend if r["rule"] in ("breakout_stop_long", "turtle_4h"))
    for r in doc["results"]:  # plain units, a reason for every refusal
        assert r["passed"] == (not r["why"]) and r["max_dd"] >= 0 and len(r["quarters"]) == 4 and r["hold"]["cagr"] is not None


def test_control_room_store_round_trip(tmp_path):
    reg = Registry(tmp_path / "r.sqlite")
    doc = {"made": "2026-12-01T12:00:00Z", "tested": 2, "passed": 1,
           "results": [{"id": "XAUUSD:breakout_stop_long", "passed": True, "cagr": 4.2},
                       {"id": "BTC:rsi2_dip_daily", "passed": False, "cagr": float("nan")}],
           "details": {"XAUUSD:breakout_stop_long": {"curve": [[1, 10000], [2, 10500]], "trades": []},
                       "BTC:rsi2_dip_daily": {"curve": [[1, 10000]]}}}
    assert classiclab.store_report(reg, doc) == 2
    ov = classiclab.overview(reg)
    assert ov["passed"] == 1 and "details" not in ov and ov["results"][1]["cagr"] is None
    d = classiclab.detail(reg, "XAUUSD:breakout_stop_long")
    assert d["meta"]["cagr"] == 4.2 and d["detail"]["curve"][-1] == [2, 10500]
    assert classiclab.detail(reg, "nope") is None
    classiclab.store_report(reg, {**doc, "details": {"XAUUSD:breakout_stop_long": {"curve": []}}})
    assert reg.kv_get("cld:BTC:rsi2_dip_daily") is None  # results of earlier runs that are gone
