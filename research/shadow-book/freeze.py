"""Research only: freeze the shadow book (owner, 13.12.2026: «хотя бы лучшие 50 конфигураций стратегий (не по одной на
монету, а включая разные лучшие на одной и той же монете) … должны постоянно делаться виртуально»).

Groups (each entry keeps its own freeze hour; a strategy trades virtually only after it):
  A – the 50 best archived recipes by the owner's criteria (research/stability/pool.json «top»: every 3-month block,
      the last year, the last 3 months, doubled costs), at most 5 per coin so the book is not 15 clones of one MNT rule;
  B – the 25 best by the last year alone (return per drawdown, ≥ 8 trades, drawdown ≤ 25 %, doubled costs still
      positive), from every recipe (research/stability/pool-all.json), not already in A – the owner's «стратегии которые
      работают последний год тоже интересны»;
  C – the demo roster (config/demo-approvals.json), the same rules replayed virtually, as the yardstick.
Usage: python research/shadow-book/freeze.py [A|B|C ...]  – adds only groups not yet in the book; never edits entries.
"""
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

BOOK = Path("research/shadow-book/book.json")
REPLAYABLE = {"1h", "2h", "4h", "6h", "12h", "1d"}


def hour_ahead() -> str:
    t = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def recipe(r: dict, group: str, rank: int, frozen: str, evidence: dict) -> dict:
    return {"id": r["id"], "pair": r["pair"], "strategy": r["strategy"], "timeframe": r["timeframe"],
            "params": r["params"], "exits": r["exits"], "group": group, "rank": rank, "frozen": frozen,
            "evidence": evidence}


def ev(r: dict) -> dict:
    f, y, q = r.get("full") or {}, r.get("year") or {}, r.get("q") or {}
    return {"cagr": f.get("cagr"), "dd": f.get("dd"), "blocks": f"{f.get('positiveBlocks')}/{f.get('blocks')}",
            "year": y.get("ret"), "year_dd": y.get("dd"), "year_n": y.get("n"), "q": q.get("ret")}


def group_a(frozen):
    top = json.loads(Path("research/stability/pool.json").read_text())["top"]
    out, per = [], Counter()
    for r in top:
        if r["timeframe"] not in REPLAYABLE or per[r["pair"]] >= 5:
            continue
        per[r["pair"]] += 1
        out.append(recipe(r, "A", len(out) + 1, frozen, ev(r)))
        if len(out) == 50:
            break
    return out


def group_b(frozen, taken):
    rows = json.loads(Path("research/stability/pool-all.json").read_text())["rows"]
    pick = [r for r in rows if r["id"] not in taken and r["timeframe"] in REPLAYABLE
            and (r["year"].get("n") or 0) >= 8 and (r["year"].get("dd") or 99) <= 25 and (r["year"].get("ret") or 0) > 0
            and (r.get("s2year") or -1) > 0]
    pick.sort(key=lambda r: -(r["year"]["ret"] / max(r["year"]["dd"], 3)))
    out, per = [], Counter()
    for r in pick:
        if per[r["pair"]] >= 3:
            continue
        per[r["pair"]] += 1
        out.append(recipe(r, "B", len(out) + 1, frozen, ev(r)))
        if len(out) == 25:
            break
    return out


def group_c(frozen):
    doc = json.loads(Path("config/demo-approvals.json").read_text())
    out = []
    for pair, sid in doc["approved"].items():
        r = next((c for c in doc["coins"].get(pair, []) if c["id"] == sid), None)
        if not r or r.get("family") == "atlas_frozen" or r["timeframe"] not in REPLAYABLE:
            continue  # Atlas' 45m recipe has no twin in the hourly replay (research/atlas measures it)
        out.append(recipe({**r, "pair": pair}, "C", len(out) + 1, frozen, {}))
    return out


if __name__ == "__main__":
    want = sys.argv[1:] or ["A", "B", "C"]
    book = json.loads(BOOK.read_text()) if BOOK.exists() else {
        "created": hour_ahead(), "owner": "«хотя бы лучшие 50 конфигураций стратегий … должны постоянно делаться виртуально» (13.12.2026)",
        "rules": "each entry trades virtually only from its own «frozen» hour; entries are never edited or removed", "entries": []}
    have = {e["group"] for e in book["entries"]}
    frozen = hour_ahead()
    for g in want:
        if g in have:
            print("group", g, "already frozen – skipped")
            continue
        if g == "A":
            add = group_a(frozen)
        elif g == "B":
            add = group_b(frozen, {e["id"] for e in book["entries"]})
        else:
            add = group_c(frozen)
        book["entries"] += add
        print("group", g, len(add), "entries frozen at", frozen)
    BOOK.write_text(json.dumps(book, ensure_ascii=False, indent=1) + "\n")
