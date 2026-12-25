"""Research only: freeze the shadow book (owner, 13.12.2026: «хотя бы лучшие 50 конфигураций стратегий (не по одной на
монету, а включая разные лучшие на одной и той же монете) … должны постоянно делаться виртуально»).

Groups (each entry keeps its own freeze hour; a strategy trades virtually only after it):
  A – the 50 best archived recipes by the owner's criteria (research/stability/pool.json «top»: every 3-month block,
      the last year, the last 3 months, doubled costs), at most 5 per coin so the book is not 15 clones of one MNT rule;
  B – the 25 best by the last year alone (return per drawdown, ≥ 8 trades, drawdown ≤ 25 %, doubled costs still
      positive), from every recipe (research/stability/pool-all.json), not already in A – the owner's «стратегии которые
      работают последний год тоже интересны»;
  C – the demo roster (config/demo-approvals.json), the same rules replayed virtually, as the yardstick;
  D – «Конвейер» (owner, 15.12.2026: «Сделай все эти доработки»): every other replayable recipe of the pool
      (research/stability/pool-all.json). Each carries the two history rules as flags – `candidate` (the owner's criteria,
      research/stability/pool.py) and `blend` (the best rule of research/selection: the last 4 quarters all positive and
      ≥ 60 % of the earlier ones) – a recipe with either flag may be nominated by its forward record, the rest are the
      control group. D is the queue: every call adds the pool's recipes not yet in the book with a new freeze hour
      (shadow-book.yml calls it on every run, the weekly pool brings new recipes); nothing already frozen changes.
Usage: python research/shadow-book/freeze.py [A|B|C|D ...]  – adds only groups not yet in the book (D: only recipes not
yet in it); never edits entries.
"""
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

BOOK = Path("research/shadow-book/book.json")
REPLAYABLE = {"1h", "2h", "4h", "6h", "12h", "1d"}


def delisted(pair, frozen):
    registry = Path(__file__).with_name("delistings.json")
    rows = json.loads(registry.read_text()) if registry.exists() else {}
    info = rows.get(pair)
    return bool(info and datetime.fromisoformat(info["at"].replace("Z", "+00:00"))
                <= datetime.fromisoformat(frozen.replace("Z", "+00:00")))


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
        if r["timeframe"] not in REPLAYABLE or per[r["pair"]] >= 5 or delisted(r["pair"], frozen):
            continue
        per[r["pair"]] += 1
        out.append(recipe(r, "A", len(out) + 1, frozen, ev(r)))
        if len(out) == 50:
            break
    return out


def group_b(frozen, taken):
    rows = json.loads(Path("research/stability/pool-all.json").read_text())["rows"]
    pick = [r for r in rows if r["id"] not in taken and r["timeframe"] in REPLAYABLE and not delisted(r["pair"], frozen)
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


def blend(r: dict) -> bool:
    """research/selection/test.py «смесь»: the last 4 complete quarters all positive, ≥ 60 % of the ≥ 2 earlier ones."""
    full = [b for b in r.get("blocks") or [] if not b[4]]
    last, older = full[-4:], full[:-4]
    return (len(last) == 4 and len(older) >= 2 and all(b[1] > 0 for b in last)
            and sum(b[1] > 0 for b in older) / len(older) >= 0.6)


def group_d(frozen, taken, start_rank):
    rows = json.loads(Path("research/stability/pool-all.json").read_text())["rows"]
    out = []
    for r in rows:
        k = r["id"] + "|" + r["pair"]
        if k in taken or r["timeframe"] not in REPLAYABLE or delisted(r["pair"], frozen):
            continue
        taken.add(k)
        f = r.get("full") or {}
        e = {**ev(r), "pf": f.get("pf"), "n": f.get("n"), "candidate": bool(r.get("candidate")), "blend": blend(r),
             "level": r.get("level")}
        out.append(recipe(r, "D", start_rank + len(out) + 1, frozen, e))
    return out


def local_controls(frozen, taken, start_rank):
    result = Path("research/local-mutate/result.json")
    if not result.is_file():
        return []
    doc = json.loads(result.read_text())
    through = datetime.fromisoformat(doc["end"])
    if through >= datetime.fromisoformat(frozen):
        raise ValueError("local mutations must be frozen after evaluation")
    out = []
    for row in doc["accepted"]:
        key = row["id"] + "|" + row["pair"]
        if key in taken or row["timeframe"] not in REPLAYABLE or delisted(row["pair"], frozen):
            continue
        taken.add(key)
        out.append(recipe(row, "D", start_rank + len(out) + 1, frozen, {
            "source": "local-mutate", "parent": row["parent"], "evaluated_through": doc["end"],
        }))
    return out


def group_c(frozen):
    doc = json.loads(Path("config/demo-approvals.json").read_text())
    out = []
    for pair, sid in doc["approved"].items():
        if delisted(pair, frozen):
            continue
        r = next((c for c in doc["coins"].get(pair, []) if c["id"] == sid), None)
        if not r:
            continue
        if r.get("family") == "atlas_frozen":
            # Atlas uses exact 15m execution, full 45m frames and native quote turnover.
            r = {**r, "strategy": "atlas_frozen", "timeframe": "15m",
                 "exits": {**r["exits"], "tp": r["exits"]["tp_atr"] / r["exits"]["sl"]}}
        elif r["timeframe"] not in REPLAYABLE:
            continue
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
        if g == "D":
            add = group_d(frozen, {e["id"] + "|" + e["pair"] for e in book["entries"]},
                          sum(e["group"] == "D" for e in book["entries"]))
            taken = {e["id"] + "|" + e["pair"] for e in book["entries"] + add}
            last_rank = max((e["rank"] for e in book["entries"] + add if e["group"] == "D"), default=0)
            add += local_controls(frozen, taken, last_rank)
            book["entries"] += add
            print("group D (queue):", len(add), "new entries frozen at", frozen)
            continue
        if g == "C":
            # Append newly approved recipes prospectively, never move an existing freeze.
            taken = {(e["id"], e["pair"]) for e in book["entries"] if e["group"] == "C"}
            rank = max((e["rank"] for e in book["entries"] if e["group"] == "C"), default=0)
            add = [e for e in group_c(frozen) if (e["id"], e["pair"]) not in taken]
            for i, e in enumerate(add, rank + 1):
                e["rank"] = i
            book["entries"] += add
            print("group C:", len(add), "new recipes frozen at", frozen)
            continue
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
