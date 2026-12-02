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
