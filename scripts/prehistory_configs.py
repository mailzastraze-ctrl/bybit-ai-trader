"""The configurations for the prehistory exam (screener/prehistory.js): every configuration that passed the seven
checks in the daily universe screen and in the mass search, the demo's approved champions and the owner's own demo
strategies. One row per configuration id, with the sources it came from.

    python scripts/prehistory_configs.py OUT [universe,deep,champions,cross,picks,reverse,newyoung,newstock,single,single-rev,single-split (+ -top)]

cross: every configuration the last report confirmed on its own coin («✓ подтверждена»), every marked one of the mass
search and the daily screen, the demo's champions and the owner's demo strategies, frozen, on every other coin of the
screen – a rule that holds on many coins' unseen history is far less likely to be luck than one coin's find.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

KEEP = ("id", "pair", "timeframe", "strategy", "family", "name", "params", "exits", "A", "B", "cagr", "calmar",
        "desk_score", "beats_luck", "luck", "r2", "robust", "early")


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
    for d, pre, exam_p in (("single", "single", "research/single/recent/report.json"),
                           ("single-rev", "singlerev", "research/single-rev/early/report.json"),
                           ("single-split", "singlesplit", "research/single-split/test/report.json")):
        if f"{d}-top" in sources:   # the picks with a luck chance ≤ 5 % in the first exam: again, with more nulls
            exam = {r["id"]: r for r in _load(exam_p).get("rows") or []}
            for r in _load(f"research/{d}/picks.json").get("picks") or []:
                cid = f"{pre}-{r['id']}@{r['pair'].split('/')[0]}"
                p = ((exam.get(cid) or {}).get("prehistory") or {}).get("p_null")
                if p is not None and p <= 0.05:
                    add(r | {"id": cid}, "single")
        if d in sources:   # the single-asset champions' picks, each on its own asset
            for r in _load(f"research/{d}/picks.json").get("picks") or []:
                add(r | {"id": f"{pre}-{r['id']}@{r['pair'].split('/')[0]}"}, "single")
    if "universe" in sources:
        for xs in (_load("research/universe/best.json").get("coins") or {}).values():
            for r in xs or []:
                add(r, "daily")
    if "cross" in sources:
        pairs = [c["pair"] for c in _load("research/universe/instruments.json").get("crypto") or []]
        seen = set()
        # origins: confirmed on their own coin's early history; the mass search's and the daily screen's marked
        # strategies («✓ прошла») and the demo's champions and owner strategies – most of those coins are too young
        # for early history, so other coins are their only unseen test
        origins = [r for r in _load("research/prehistory/report.json").get("rows") or []
                   if r.get("verdict") == "✓ подтверждена" and "cross" not in r.get("sources", [])]
        for doc in (_load("research/deep/best.json"), _load("research/universe/best.json")):
            origins += [r for xs in (doc.get("coins") or {}).values() for r in xs or [] if r.get("beats_luck")]
        origins += [r for xs in (approvals.get("coins") or {}).values() for r in xs or [] if r.get("id") in approved]
        origins += _load("research/owner-demo-history.json").get("results") or []
        for r in origins:
            if not r.get("id") or not r.get("pair") or not r.get("timeframe"):
                continue
            key = json.dumps([r.get("strategy"), r.get("timeframe"), r.get("params"), r.get("exits")], sort_keys=True)
            if key in seen:
                continue
            seen.add(key)
            for pair in pairs:
                if pair == r["pair"]:
                    continue
                cid = f"{r['id']}@{pair.split('/')[0]}"
                if cid not in rows:
                    rows[cid] = {k: r[k] for k in ("strategy", "family", "name", "timeframe", "params", "exits") if k in r} | {
                        "id": cid, "pair": pair, "sources": ["cross"], "origin": r["id"], "origin_pair": r["pair"]}
    for src, path in (("picks", "research/marketwide/picks.json"), ("reverse", "research/marketwide/reverse/picks.json"),
                      ("newyoung", "research/marketwide/new-young/picks.json"), ("newstock", "research/marketwide/new-stock/picks.json")):
        if src not in sources:   # the market-wide searches' picks on every coin
            continue
        pairs = [c["pair"] for c in _load("research/universe/instruments.json").get("crypto") or []]
        for r in _load(path).get("picks") or []:
            for pair in pairs:
                cid = f"{r['id']}@{pair.split('/')[0]}"
                rows[cid] = {k: r[k] for k in ("strategy", "name", "timeframe", "params", "exits") if k in r} | {
                    "id": cid, "pair": pair, "sources": ["cross"], "origin": r["id"], "origin_pair": "весь рынок"}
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
