"""Entry filters of the search (screener/combo.js) = the bot's entry genes, bar for bar.

Owner, 29.11.2026: the search must try combinations («сигнал + заходы только по тренду» and the
like). A combination found by the lab may only trade if the bot removes exactly the same entries,
so every filter that has a bot twin is checked here against `Family.populate` (families/base.py
`_apply_genes`, context.py `entry_filter`) and the sleeve's `sides`.
"""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from aitrader.families import FAMILIES
from aitrader.research import screen

ROOT = Path(__file__).resolve().parents[1]
node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
FAM = {"macd": "macd_cross", "hma_trend": "hull_turn", "stoch": "stoch_cross", "donchian": "turtle", "zscore": "zscore_revert"}
RULES = [
    ("rsi_revert", {"len": 14, "lower": 30, "upper": 70, "exitL": 55, "exitS": 45, "trend": 0}),
    ("ema_cross", {"fast": 9, "slow": 30, "trend": 0}),
    ("donchian", {"entry": 20, "exit": 10}),
    ("macd", {"fast": 12, "slow": 26, "signal": 9, "zero": 0}),
    ("zscore", {"len": 40, "entry": 1.75, "exit": 0.25}),
]
FILTERS = [
    {"htf": 200}, {"htf": 350}, {"vol": 1}, {"vol": 2}, {"session": 1}, {"session": 2}, {"session": 3},
    {"session": 4}, {"weekend": 1}, {"event": 1}, {"event": 2}, {"side": 1}, {"side": 2},
    {"htf": 150, "vol": 2, "session": 4, "weekend": 1, "event": 1},
]


def candles(n: int, freq: str, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    drift = 0.002 * np.sin(np.arange(n) / 90) + 0.0015 * np.sin(np.arange(n) / 23)
    vol = 0.006 + 0.006 * (np.sin(np.arange(n) / 300) > 0)        # calm and wild spells for vol_regime
    c = 100 * np.exp(np.cumsum(drift + rng.normal(0, 1, n) * vol))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.003, n)))
    low = np.minimum(o, c) * (1 - np.abs(rng.normal(0, 0.003, n)))
    # spans US DST changes (Mar/Nov 2024) and many CPI / jobs / Fed releases
    date = pd.date_range("2024-02-01", periods=n, freq=freq, tz="UTC")
    return pd.DataFrame({"date": date, "open": o, "high": h, "low": low, "close": c, "volume": 1.0})


def engine(tmp_path: Path, df: pd.DataFrame, rule: str, params: dict, filters: dict) -> dict:
    f = tmp_path / "c.json"
    t = (df["date"].dt.as_unit("ns").astype("int64") // 1_000_000).tolist()
    f.write_text(json.dumps({"t": t, "o": df["open"].tolist(), "h": df["high"].tolist(), "l": df["low"].tolist(),
                             "c": df["close"].tolist(), "v": [1] * len(df)}))
    out = subprocess.run(["node", str(ROOT / "screener" / "parity.js"), str(f), rule, json.dumps(params), json.dumps(filters)],
                         check=True, capture_output=True, text=True, timeout=120)
    return json.loads(out.stdout)


def bot_mapping(filters: dict) -> dict:
    out = subprocess.run(["node", "-e", "const C=require(process.argv[1]);process.stdout.write(JSON.stringify(C.toBot(JSON.parse(process.argv[2]))))",
                          str(ROOT / "screener" / "combo.js"), json.dumps(filters)], check=True, capture_output=True, text=True, timeout=30)
    return json.loads(out.stdout)


def bot(df: pd.DataFrame, rule: str, params: dict, filters: dict) -> pd.DataFrame:
    sv = {"strategy": rule, "family": FAM.get(rule, rule), "params": params, "exits": {"sl": 2, "tp": 0, "tr": 0}}
    m = bot_mapping(filters)
    assert not m["needs_bot"]
    p = {**screen.to_params(sv), **m["params"]}
    out = FAMILIES[sv["family"]].populate(df, p)
    # the live host takes an entry side only if it is in the sleeve's sides (ftbase.py)
    if "long" not in m["sides"]:
        out["long_sig"] = False
    if "short" not in m["sides"]:
        out["short_sig"] = False
    return out


def compare(eng: dict, ours: pd.DataFrame, warm: int, what: str) -> int:
    for key, col in (("le", "long_sig"), ("se", "short_sig"), ("lx", "exit_long_sig"), ("sx", "exit_short_sig")):
        a = np.array(eng[key][warm:], dtype=bool)
        b = ours[col].fillna(False).to_numpy(dtype=bool)[warm:]
        mism = np.flatnonzero(a != b)
        assert len(mism) == 0, f"{what} {key}: {len(mism)} bars differ, first at {warm + mism[0]} (engine {a[mism[0]]})"
    return int(sum(eng["le"][warm:]) + sum(eng["se"][warm:]))


@node
@pytest.mark.parametrize("rule,params", RULES)
def test_filtered_entries_match_the_bot_genes_bar_for_bar(tmp_path, rule, params):
    df = candles(3000, "1h", 5)
    warm = 600
    base = compare(engine(tmp_path, df, rule, params, {}), bot(df, rule, params, {}), warm, f"{rule} bare")
    assert base > 10, f"{rule}: the sample produced too few entries"
    for f in FILTERS:
        n = compare(engine(tmp_path, df, rule, params, f), bot(df, rule, params, f), warm, f"{rule} {f}")
        assert n <= base, f"{rule} {f}: a filter may only remove entries"


@node
def test_filters_on_a_4h_series_use_the_candle_close_as_decision_time(tmp_path):
    """Sessions and the event guard are judged at the candle's close (open + 4 h on a 4h desk)."""
    df = candles(1500, "4h", 9)
    for f in ({"session": 3}, {"session": 1}, {"event": 2}, {"weekend": 1}, {"htf": 100, "vol": 1}):
        compare(engine(tmp_path, df, "rsi_revert", RULES[0][1], f), bot(df, "rsi_revert", RULES[0][1], f), 400, f"4h {f}")


@node
def test_filters_remove_entries_never_exits_and_lab_only_filters_are_flagged(tmp_path):
    df = candles(2000, "1h", 13)
    bare = engine(tmp_path, df, "ema_cross", RULES[1][1], {})
    for f in ({"adx": 1}, {"adx": 2}, {"htf": 200, "adx": 2}):
        got = engine(tmp_path, df, "ema_cross", RULES[1][1], f)
        assert got["lx"] == bare["lx"] and got["sx"] == bare["sx"]
        assert all(a <= b for a, b in zip(got["le"], bare["le"], strict=True))
        assert bot_mapping(f)["needs_bot"]
    assert not bot_mapping({"htf": 200, "side": 1})["needs_bot"]
    assert bot_mapping({"side": 2})["sides"] == ["short"]
