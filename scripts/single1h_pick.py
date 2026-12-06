"""Glue for single1h.yml: the configurations for screener/prehistory.js.

    python scripts/single1h_pick.py picks PICKS_JSON OUT_JSON          # every stage-1 pick
    python scripts/single1h_pick.py precise PICKS_JSON EXAM_JSON OUT    # the picks with a luck chance ≤ 5 %
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def flat(path: str) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    return [x for c in json.loads(p.read_text()).get("coins") or [] for x in c.get("picks") or []]


def main() -> None:
    cmd = sys.argv[1]
    picks = flat(sys.argv[2])
    if cmd == "picks":
        Path(sys.argv[3]).write_text(json.dumps(picks))
        print(f"{len(picks)} picks")
        return
    exam = Path(sys.argv[3])
    good = set()
    if exam.exists():
        for job in json.loads(exam.read_text()).get("jobs") or []:
            for r in job.get("results") or []:
                if r.get("status") == "ok" and r.get("p_null") is not None and r["p_null"] <= 0.05:
                    good.add((job["pair"], r["id"]))
    out = [x for x in picks if (x["pair"], x["id"]) in good]
    Path(sys.argv[4]).write_text(json.dumps(out))
    print(f"{len(out)} picks for 10 000 nulls")


if __name__ == "__main__":
    main()
