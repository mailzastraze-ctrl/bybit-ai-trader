"""Frozen candidates never modify the existing family/parameter identities."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from aitrader.families import FAMILIES, get_family
from aitrader.research.screen import to_params


def test_frozen_candidates_map_without_clipping():
    registry = json.loads(Path("research/market-audit-next/candidates.json").read_text())
    assert "external_frozen" not in FAMILIES
    for c in registry["candidates"]:
        x = {"sl": c["sl_atr"], "tp": round(c["tp_atr"]/c["sl_atr"],6),
             "tr": c["trail_atr"], "hold": c["params"].get("hold",500)}
        row = {"strategy":"external_frozen","family":"external_frozen","params":{"model":c["model"],**c["params"]},"exits":x}
        p = to_params(row)
        assert p is not None, c["id"]
        assert p["exit_mode"] == 1 and p["sl_atr"] == x["sl"] and p["lab_tp"] == x["tp"]
        assert p["max_hold"] == x["hold"]
        t = np.arange(1000)
        v = 100+0.03*t+10*np.sin(t/17)
        d = pd.DataFrame({"close":v,"open":v-0.1,"high":v+0.5,"low":v-0.5,"volume":100+np.sin(t/5)})
        s = get_family("external_frozen").populate(d,p)
        assert len(s) == len(d)
        assert all(k in s for k in ("long_sig","short_sig","exit_long_sig","exit_short_sig"))


def test_demo_uma_uses_native_bollinger_signals_and_preserves_hold():
    from aitrader.families.external import MODELS

    data = json.loads(Path("research/external/owner-uma-2h-bb20-275.json").read_text())
    family = get_family(data["family"])
    p = family.normalize(data["params"])
    assert {name: p[name] for name in data["params"]} == data["params"]
    assert MODELS[p["ext_model"]] == "bb_revert_275"
    close = pd.Series(100.0 + np.sin(np.arange(100) / 3))
    close.iloc[31], close.iloc[67] = 88, 111
    frame = pd.DataFrame({"close": close, "open": close, "high": close + 0.5, "low": close - 0.5})
    actual = family.populate(frame, p)
    want = get_family("bb_revert").populate(frame, {"br_len": 20, "br_mult": 2.75})
    cols = ["long_sig", "short_sig", "exit_long_sig", "exit_short_sig"]
    pd.testing.assert_frame_equal(actual[cols], want[cols])
    assert actual["long_sig"].any() and actual["short_sig"].any()


def test_floki_adaptive_frozen_entry_and_hold():
    from aitrader.families.external import MODELS
    c = next(x for x in json.loads(Path("research/market-audit-next/candidates.json").read_text())["candidates"]
             if x["id"] == "dec05-floki-adaptive-adx-6h")
    row = {"strategy":"external_frozen","family":"external_frozen","timeframe":"6h",
           "params":{"model":c["model"],**c["params"]},"exits":{"sl":1.5,"tp":2,"tr":2,"hold":8}}
    p = to_params(row)
    assert p is not None and p["max_hold"] == 8
    assert MODELS[p["ext_model"]] == "macd_adaptive_adx"
    owner = json.loads(Path("research/external/owner-floki-6h-adaptive-adx.json").read_text())
    assert owner["engine"]["params"] == row["params"]
    assert owner["engine"]["exits"] == {**row["exits"], "hold_at_open": True}
    assert get_family(owner["family"]).normalize(owner["params"]) == p
    t = np.arange(1600)
    v = 100 + 0.02*t + 10*np.sin(t/17) + 3*np.sin(t/5)
    df = pd.DataFrame({"close":v,"open":v-0.1,"high":v+0.5,"low":v-0.5,"volume":1e5})
    family = get_family("external_frozen")
    out = family.populate(df,p)
    assert not out["exit_long_sig"].any() and not out["exit_short_sig"].any()
    # Future candles must not change any already emitted signal.
    pd.testing.assert_frame_equal(out.iloc[:1000],family.populate(df.iloc[:1000],p))
    assert not out.iloc[:100]["long_sig"].any() and not out.iloc[:100]["short_sig"].any()
