"""Fail-closed parity checks on the actual exam candles, before admission."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from aitrader.families import get_family
from aitrader.research.screen import to_params

raw_file, parity_dir = map(Path, sys.argv[1:])
raw = json.loads(raw_file.read_text())
valid = set()
for result in raw.get("external_results", []):
    if result.get("status") != "awaiting_luck_and_parity":
        continue
    try:
        z = json.loads((parity_dir / (result["id"]+".json")).read_text())
        row, data = z["row"], z["data"]
        p = to_params(row)
        if p is None:
            raise ValueError("unsupported or clipped configuration")
        df = pd.DataFrame({k: data[v] for k,v in (("open","o"),("high","h"),("low","l"),("close","c"),("volume","v"))})
        ours = get_family("external_frozen").populate(df,p)
        mismatch = {k:int(np.count_nonzero(ours[k].to_numpy(dtype=bool)[300:] != np.asarray(a,dtype=bool)[300:]))
                    for k,a in z["signals"].items()}
        result["parity_mismatches"] = mismatch
        if any(mismatch.values()):
            raise ValueError("native vs bot signal mismatch")
        valid.add(result["id"])
        result["parity"] = True
    except (OSError,ValueError,KeyError,TypeError) as e:
        result["parity"] = False
        result["status"] = "failed_parity"
        result["error"] = str(e)
raw["external_survivors"] = [r for r in raw.get("external_survivors",[]) if r["candidate_id"] in valid]
raw_file.write_text(json.dumps(raw))
