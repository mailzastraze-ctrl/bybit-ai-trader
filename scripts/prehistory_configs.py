"""The configurations for the prehistory exam (screener/prehistory.js): every configuration that passed the seven
checks in the daily universe screen and in the mass search, the demo's approved champions and the owner's own demo
strategies. One row per configuration id, with the sources it came from.

    python scripts/prehistory_configs.py OUT [universe,deep,champions]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

KEEP = ("id", "pair", "timeframe", "strategy", "family", "name", "params", "exits", "A", "B", "cagr", "calmar",
        "desk_score", "beats_luck", "luck", "r2", "robust")


def _load(path: str) -> dict:
    p = Path(path)
    try:
        return json.loads(p.read_text()) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def collect(sources: set[str]) -> list[dict]:
    rows: dict[str, dict] = {}

    def add(r: dict, src: str) -> None:
        if not isinstance(r, dict) or not r.get("id") or not r.get("pair"):
            return
        if r["id"] in rows:
            rows[r["id"]]["sources"].append(src)
            return
        rows[r["id"]] = {k: r[k] for k in KEEP if k in r} | {"sources": [src]}

    approvals = _load("config/demo-approvals.json")
    approved = set((approvals.get("approved") or {}).values())
    if "champions" in sources:
        for xs in (approvals.get("coins") or {}).values():
            for r in xs or []:
                add(r, "champion" if r.get("id") in approved else "demo-list")
        for r in _load("research/owner-demo-history.json").get("results") or []:
            add(r, "owner")
    if "deep" in sources:
        for xs in (_load("research/deep/best.json").get("coins") or {}).values():
            for r in xs or []:
                add(r, "deep")
    if "universe" in sources:
        for xs in (_load("research/universe/best.json").get("coins") or {}).values():
            for r in xs or []:
                add(r, "daily")
    return list(rows.values())


def main() -> None:
    out = sys.argv[1]
    sources = set((sys.argv[2] if len(sys.argv) > 2 else "universe,deep,champions").split(","))
    rows = collect(sources)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(rows, ensure_ascii=False))
    print(f"{len(rows)} configurations on {len({r['pair'] for r in rows})} coins from {sorted(sources)}")


if __name__ == "__main__":
    main()
