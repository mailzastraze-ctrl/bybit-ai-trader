"""The registered protocol of the flow lab «Поток и стакан» (owner, 30.11.2026; docs/FLOW.md). Written once to
`research/flow/protocol.json` before the first exam run; a later run with a different specification refuses (`spec_changed`).
The specification is what `screener/flow.js --spec` prints: every configuration, the exits, costs, the exam's dates,
lookbacks, pools, scopes, selection rule, base and the primary variant."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "research/flow/protocol.json"

META = {
    "name": "flow",
    "registered": "2026-12-01",
    "owner_go": "«исправляй это немедленно и запускай глобальный пересчёт всего вообще заново (только не испорти ничего)» (30.11.2026)",
    "question": "With volume, taker flow, large trades, the order book, OI and funding – and selection on fresh windows (1, 3, 12 "
                "months) – does a weekly re-selection earn after costs on the next, unseen week; how much does each group of "
                "information add over price alone",
    "verdict": "a variant works if its daily P&L over the exam beats cash and its random base with one-sided Newey–West p, the "
               "larger of the two, below 5 % after Holm over all 30 variants; the primary variant (per asset, 3 months, all "
               "information) is named before any run",
    "honesty": ["no imitation of missing history: book configurations trade only where the book archive exists (from "
                "01.12.2025), OI ones where hourly OI exists (~400 days); liquidations are recorded from now on",
                "universe = today's top 100 for the whole history (survivorship); entries still need the day's liquidity "
                "bucket A–C known the day before",
                "the selection's week is out of sample by construction; which variant is best is chosen on the exam, so the "
                "forward from 01.12.2026 (frozen picks) is the clean test"],
}


def spec() -> dict:
    out = subprocess.run(["node", str(ROOT / "screener/flow.js"), "--spec"], capture_output=True, text=True, check=True)
    s = json.loads(out.stdout)
    body = json.dumps(s, sort_keys=True, ensure_ascii=False)
    return {**META, "spec": s, "spec_hash": hashlib.sha256(body.encode()).hexdigest(), "n_configs": len(s["configs"]),
            "variants": [f"{sc}-{lb}-G{g}" for sc in s["scopes"] for lb in s["lookbacks"] for g in s["pools"]]}


def check(write: bool = False) -> dict:
    """The protocol on disk must match the code; `write` registers it the first time."""
    cur = spec()
    if not FILE.exists():
        if not write:
            raise SystemExit("protocol not registered")
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps(cur, indent=1, ensure_ascii=False))
        return cur
    reg = json.loads(FILE.read_text())
    if reg.get("spec_hash") != cur["spec_hash"]:
        raise SystemExit("spec_changed: the protocol in the code differs from research/flow/protocol.json")
    return reg
