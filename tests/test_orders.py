"""«Порядки преимущества» (research/orders, 15.12.2026): no look-ahead at a boundary, neighbours without the recipe itself,
the anytime-valid threshold as in aitrader.evidence, repeated looks ≥ a single look, the frozen forecast never rewritten."""
import importlib.util
import json
import math
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "research" / "orders" / "orders.py"
pytestmark = pytest.mark.skipif(not SRC.exists(), reason="research/orders is not mounted")


@pytest.fixture(scope="module")
def od():
    spec = importlib.util.spec_from_file_location("orders", SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _months(n):
    out, y, m = [], 2021, 3
    for _ in range(n):
        out.append(f"{y}-{m:02d}")
        m += 3
        if m > 12:
            y, m = y + 1, m - 12
    return out


def _archive(n_coins=40, per_coin=6, n_q=14, seed=1):
    """Recipes with a persistent quality q: each quarter = q + noise; neighbours on a coin share a coin effect."""
    rng = np.random.default_rng(seed)
    months = _months(n_q)
    Q, meta = {}, {}
    for c in range(n_coins):
        coin_fx = rng.normal(0, 2, n_q)
        for k in range(per_coin):
            q = rng.normal(0, 3)
            key = (f"r{c}-{k}", f"C{c}/USDT:USDT")
            Q[key] = {m: float(q + coin_fx[i] + rng.normal(0, 6)) for i, m in enumerate(months)}
            meta[key] = {"strategy": ["macd", "rsi_revert"][k % 2], "tf": "4h", "coin": f"C{c}"}
    return Q, meta, months


def test_anytime_threshold_matches_evidence(od):
    from aitrader.evidence import anytime_t_boundary
    for n in (90, 180, 365):
        assert abs(float(od.anytime_t(np.array([float(n)]), 90.0, 0.05)[0]) - anytime_t_boundary(n)) < 1e-3


def test_rank01_ties_and_missing(od):
    r = od.rank01(np.array([3.0, 1.0, 1.0, np.nan, 5.0]))
    assert r[1] == r[2] and r[3] == 0.5 and r[4] == 1.0 and r[1] < r[0] < r[4]


def test_boundary_uses_only_the_past_and_excludes_itself(od):
    Q, meta, months = _archive(n_coins=3, per_coin=3)
    t = 8
    key = next(iter(Q))
    Q[key][months[t]] = 1e6  # the target quarter: must never reach a feature
    rows, _ = od.boundary(Q, meta, months, t)
    me = next(r for r in rows if r["key"] == key)
    assert me["y"] == 1e6
    assert all(abs(r[f]) < 1e5 for r in rows for f in ("y4", "last", "coin_f", "fam_f"))
    coin = meta[key]["coin"]
    others = [Q[k][months[t - 1]] for k in Q if meta[k]["coin"] == coin and k != key]
    assert math.isclose(me["coin_f"], sum(others) / len(others))
    hist = [Q[key][m] for m in months[:t]]
    assert math.isclose(me["y4"], od.comp(hist[-4:]))


def test_walk_forward_finds_a_persistent_quality_and_caps_coins(od):
    Q, meta, months = _archive()
    od.MIN_ROWS, od.MIN_TRAIN = 50, 4
    walk = od.walk_forward(Q, meta, months)
    assert walk and np.mean([w["ic_m3"] for w in walk]) > 0.05
    rows, _ = od.boundary(Q, meta, months, 10)
    assert od.picks(rows, [1.0] * len(rows)) is not None  # ≤ 3 per coin keeps working with ties


def test_repeated_looks_fire_more_often_than_one_look(od):
    rng = np.random.default_rng(3)
    res = od.simulate(2.0, "без преимущества, с издержками", 4000, 60, rng)
    for h in (20, 40, 60):
        assert res[h]["ever"] >= res[h]["end"]
        assert res[h]["strict_ever"] <= res[h]["list_ever"] <= res[h]["ever"]
    assert res[40]["ever"] < 0.4
    edge = od.simulate(2.0, "прибыль/убыток 2,0", 4000, 60, np.random.default_rng(4))
    assert edge[40]["ever"] > res[40]["ever"] * 2


def test_frozen_forecast_is_never_rewritten(od, tmp_path):
    Q, meta, months = _archive()
    od.MIN_ROWS = 50
    p = tmp_path / "forecast.json"
    doc = od.freeze(Q, meta, months, p, None)
    assert doc["rows"] and doc["frozen"] == od.FROZEN_AT
    p.write_text(json.dumps({**doc, "marker": 1}))
    assert od.freeze(Q, meta, months, p, None)["marker"] == 1


def test_portfolio_sees_twins(od):
    D = 86400000
    end = 1_797_206_400_000
    rng = np.random.default_rng(5)
    base = np.cumprod(1 + rng.normal(0, 0.01, 400))
    mk = lambda coin, eq: {"role": "active", "coin": coin, "timeframe": "4h", "blocks": [],  # noqa: E731
                           "curve": [[end - (len(eq) - 1 - i) * D, float(v)] for i, v in enumerate(eq)]}
    card = {"strategies": [mk("A", base), mk("B", base), mk("C", np.cumprod(1 + rng.normal(0, 0.01, 400))),
                           mk("D", np.cumprod(1 + rng.normal(0, 0.01, 400)))]}
    p = od.portfolio(card)
    assert p["status"] == "есть" and p["enb"] < 4 and p["both"]["top"][0]["corr"] > 0.99
