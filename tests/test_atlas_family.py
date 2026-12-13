"""The bot's Atlas family (aitrader.families.atlas) – exact signals of the Go engine, live window, admission.

Owner 13.12.2026: «основной движок будет вот этот … sol добавь в торговлю». The golden signals below were produced by
atlas/golden_test.go (the engine itself) on the deterministic synthetic candles of `synthetic()`; the whole-history
check on real Bybit candles is research/atlas/parity.json.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from aitrader import adaptive, demo_approvals
from aitrader.families import atlas, demo_year, get_family
from aitrader.lifecycle import Lifecycle
from aitrader.registry import Registry
from aitrader.settings import Settings
from aitrader.util import read_json

ROOT = Path(__file__).resolve().parents[1]
T0 = 1735689600000

# entry candles (15m steps from T0) of the engine: SOL Kaufman efficiency 45m short, MNT squeeze 45m short
GOLDEN = {
  "atlas-sol-eff8-v1": [
    360, 573, 924, 978, 1068, 1542, 2442, 2781, 3015, 3090, 3189, 4020, 4374, 4581, 4662, 4722, 4998, 5058,
    5091, 5364, 5553, 5709, 5793, 6000, 6075, 6267, 6324, 6678, 6705, 6837, 7056, 7080, 7092, 7176, 7449,
    7611, 7617, 7815, 8016, 8097, 8295, 8583, 8634, 8661, 8673, 8712, 8727, 8907, 8943, 8985, 9138, 9201,
    9255, 9270, 9327, 9339, 9825, 10092, 10464, 10779, 10818, 10851, 10866, 11064, 11076, 11250, 11445, 11601,
    11640, 11835, 11895, 11946, 12006, 12150, 12381, 12471, 12687, 12729, 12909, 12939, 12957, 13056, 13128,
    13410, 14100, 14373, 14526, 14643, 14691, 14919, 15435, 15516, 15801, 15837, 15933, 15942, 16089, 16497,
    16674, 16890, 16971, 17346, 17376, 17613, 17634, 17649, 17760, 17862, 18225, 18288, 18618, 18687, 18753
  ],
  "atlas-mnt-sqz23-v1": [
    501, 1332, 1875, 2172, 2478, 2505, 3204, 3612, 3858, 4032, 4221, 4653, 4962, 5262, 5292, 5361, 5490, 5523,
    5562, 5598, 5925, 5994, 6318, 6975, 7182, 7350, 7395, 7983, 8190, 8433, 8619, 8646, 8682, 8694, 8847,
    8976, 9219, 9258, 9831, 10131, 10248, 10263, 10359, 11268, 11655, 11901, 12003, 12081, 12306, 12717,
    12960, 12990, 13203, 13398, 13848, 13995, 14394, 15183, 15189, 16224, 16230, 16494, 16503, 16647, 17244,
    17682, 18294, 18615, 19140, 19158
  ],
}


def synthetic(n=96 * 200, seed=2026):
    rs = np.random.RandomState(seed)
    t0 = 1735689600000  # 2025-01-01 00:00 UTC
    out = []
    p, vol = 100.0, 0.004
    for i in range(n):
        if i % 500 == 0:
            vol = 0.002 + 0.006 * rs.rand()
        o = p
        c = o * np.exp(vol * rs.randn())
        h = max(o, c) * (1 + vol * abs(rs.randn()) / 2)
        lo = min(o, c) * (1 - vol * abs(rs.randn()) / 2)
        v = 1000 * np.exp(rs.randn())
        q = v * (h + lo + c) / 3 * (1 + 0.01 * rs.randn())
        out.append((t0 + i * 900000, round(o, 6), round(h, 6), round(lo, 6), round(c, 6), round(v, 4), round(q, 4)))
        p = round(c, 6)
    return out


def frame(with_quote=True):
    rows = synthetic()
    df = pd.DataFrame(rows, columns=["t", "open", "high", "low", "close", "volume", "quote"])
    df.insert(0, "date", pd.to_datetime(df.pop("t"), unit="ms", utc=True))
    return df if with_quote else df.drop(columns=["quote"])


def entries(df, recipe):
    sig = atlas.recipe_signals(df, recipe)["sig"].to_numpy()
    start = df["date"].iloc[0]
    return [int((d - start) / pd.Timedelta(minutes=15)) + 1 for d in df["date"][sig]]


@pytest.mark.parametrize("recipe", atlas.RECIPES, ids=lambda r: r.id)
def test_signals_equal_the_engine(recipe):
    assert entries(frame(), recipe) == GOLDEN[recipe.id]


@pytest.mark.parametrize("recipe", atlas.RECIPES, ids=lambda r: r.id)
def test_signal_on_last_candle_of_a_complete_frame_and_live_window(recipe):
    df = frame(with_quote=False)
    res = atlas.recipe_signals(df, recipe)
    dates = df["date"][res["sig"].to_numpy()]
    assert len(dates) > 10
    assert all((d + pd.Timedelta(minutes=15)).value // 60_000_000_000 % 45 == 0 for d in dates)  # bar close = 45m boundary
    assert res["atr"].iloc[-1] > 0 and not res["atr"].iloc[-300:].isna().any()
    full = set(dates)
    for d in list(dates)[-12:]:                       # the bot sees its last 1000 candles only
        i = int(df.index[df["date"] == d][0])
        part = df.iloc[i - 999: i + 1].reset_index(drop=True)
        assert bool(atlas.recipe_signals(part, recipe)["sig"].iloc[-1]) == (d in full)
    # an incomplete newest frame bar never signals
    cut = df.iloc[: len(df) - 1]
    sig = atlas.recipe_signals(cut, recipe)["sig"].to_numpy()
    last_complete = cut["date"].iloc[-1] + pd.Timedelta(minutes=15)
    assert not sig[-1] or last_complete.value // 60_000_000_000 % 45 == 0


def test_family_exits_are_atlas_exits():
    row = atlas.candidate_rows()[0]
    p = atlas.to_params(row)
    assert row["pair"] == "SOL/USDT:USDT" and row["timeframe"] == "15m" and row["frame"] == "45m"
    assert p["sl_atr"] == 5.7 and abs(p["lab_tp"] * p["sl_atr"] - 5.4) < 1e-5 and p["lab_trail"] == 0
    assert p["max_hold"] == 75 and p["exit_mode"] == 1
    df = get_family(atlas.NAME).populate(frame(with_quote=False), p)
    assert df["short_sig"].sum() > 10 and not df["long_sig"].any()
    assert (df["atr"].iloc[-100:] > df["close"].iloc[-100:] * 1e-4).all()


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("DEMO_CORE", raising=False)
    monkeypatch.setenv("DEMO_PASSED_ONLY", "1")
    s = Settings(data_dir=tmp_path, app_dir=ROOT)
    s.ensure_dirs()
    return s, Registry(s.registry_path)


def test_sol_is_admitted_with_its_exact_recipe_and_eleven_shares(env):
    s, reg = env
    man = Lifecycle(s, reg).build_manifest([], set(), False)
    sol = man.owner_of("SOL/USDT:USDT")
    assert sol.id == "atlas-sol-eff8-v1" and sol.family == atlas.NAME and sol.timeframe == "15m"
    assert sol.params == atlas.to_params(atlas.candidate_rows()[0])
    assert len(man.entry_pairs()) == 11 and man.capital_slots == 11
    doc = demo_approvals.snapshot(s.config_dir)
    roster = adaptive.book(doc, read_json(s.config_dir / "trade.json"))
    assert roster is not None and roster.capital_slots == 11 and "SOL/USDT:USDT" not in roster.adaptable
    assert set(roster.adaptable) == set(demo_year.ORIGINALS)


@pytest.mark.parametrize("corrupt", ["decision", "recipe", "fake_green", "other_id"])
def test_atlas_route_needs_the_exact_owner_record(env, monkeypatch, corrupt):
    s, reg = env
    doc = json.loads((ROOT / "config" / "demo-approvals.json").read_text())
    row = next(r for r in doc["coins"]["SOL/USDT:USDT"] if r["id"] == "atlas-sol-eff8-v1")
    if corrupt == "decision":
        doc["atlas_experiment"]["owner_decision"] = ""
    elif corrupt == "recipe":
        row["params"]["period"] = 9
    elif corrupt == "fake_green":
        row["beats_luck"] = True
    else:
        row["id"] = "atlas-other"
        doc["approved"]["SOL/USDT:USDT"] = "atlas-other"
    monkeypatch.setattr(demo_approvals, "snapshot", lambda _: doc)
    with pytest.raises(ValueError):
        Lifecycle(s, reg).build_manifest([], set(), False)


def test_native_turnover_replaces_the_fallback_by_candle():
    df = frame()
    tail = df.iloc[-1000:].reset_index(drop=True)
    calls = []

    def fetch(symbol, interval, end, limit):
        calls.append((symbol, interval, end, limit))
        rows = [[str(int(d.timestamp() * 1000)), "0", "0", "0", "0", "0", str(q)] for d, q in zip(tail["date"], tail["quote"], strict=True)]
        return list(reversed(rows[1:]))  # Bybit: newest first; the oldest candle is missing here

    atlas._quote_cache.clear()
    q = atlas.native_quote("SOL/USDT:USDT", tail["date"], fetch=fetch)
    assert calls == [("SOLUSDT", "15", int(tail["date"].iloc[-1].timestamp() * 1000) + 15 * 60_000 - 1, 1000)]
    assert np.isnan(q.iloc[0]) and np.allclose(q.iloc[1:], tail["quote"].iloc[1:])
    live = tail.drop(columns=["quote"]).assign(quote=q.to_numpy())
    r = atlas.RECIPES[0]
    assert (atlas.recipe_signals(live, r)["sig"].iloc[-200:] == atlas.recipe_signals(tail, r)["sig"].iloc[-200:]).all()
