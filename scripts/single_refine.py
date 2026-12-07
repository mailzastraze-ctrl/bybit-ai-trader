"""Floor refinement for the cross-validated runs (research/single-cv/protocol.json «floor_refine»).

10 000 null histories cannot show a luck chance below 0.01 %. Every judged pick of research/single-cv-tf/ and
research/single-cv-tf-rev/ at that floor is measured again on its own test window against 100 000 nulls; the refined
value replaces the old one and the run's verdicts are recomputed (Benjamini–Hochberg at q = 0.1 over all its judged
picks, the unchanged rules of scripts/single1h_report.py).

    python scripts/single_refine.py list RESEARCH_DIR WORK_DIR        # → WORK_DIR/refine-{forward,reverse}.json, pairs.txt
    python scripts/single_refine.py apply RESEARCH_DIR EXAM_DIR RUN_ID   # EXAM_DIR/refine-{forward,reverse}-exam.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prehistory_report import bh  # noqa: E402

RUNS = {"forward": "single-cv-tf", "reverse": "single-cv-tf-rev"}
FLOOR, MIN_TRADES, PF, STRONG_P, CAND_P, Q = 0.0001, 20, 1.3, 0.01, 0.05, 0.1


def at_floor(r: dict) -> bool:
    b = r.get("bybit") or {}
    pre = b.get("pre") or {}
    return b.get("p_null") is not None and b["p_null"] <= FLOOR and (pre.get("trades") or 0) >= MIN_TRADES and (pre.get("net") or 0) > 0


def coin(pair: str) -> str:
    return pair.split("/")[0]


def raw_id(r: dict) -> str:
    """The stage-1 id (mw-…) the exam engine knows: the row id without its run prefix and @COIN suffix."""
    rid = r["id"].rsplit("@", 1)[0]
    return rid[rid.index("mw-"):]


def cmd_list(root: Path, work: Path) -> None:
    work.mkdir(parents=True, exist_ok=True)
    pairs = set()
    for mode, run in RUNS.items():
        rows = [r for r in json.loads((root / run / "result.json").read_text())["rows"] if at_floor(r)]
        cfgs = [{"id": raw_id(r), "pair": r["pair"], "strategy": r["strategy"], "timeframe": r["timeframe"], "params": r["params"],
                 "exits": r["exits"]} for r in rows]
        (work / f"refine-{mode}.json").write_text(json.dumps(cfgs))
        pairs |= {r["pair"] for r in rows}
        print(mode, [f"{coin(r['pair'])} {r['strategy']} {r['timeframe']}" for r in rows])
    (work / "pairs.txt").write_text(",".join(sorted(pairs)))


def verdict(pre: dict, p: float, thr: float) -> str:
    if (pre.get("net") or 0) > 0 and (pre.get("pf") or 0) >= PF and p <= STRONG_P:
        return "✓✓ очень сильный" if p <= thr else "✓ сильный"
    if (pre.get("net") or 0) > 0 and p <= CAND_P:
        return "~ кандидат"
    return "✗ не держится"


def cmd_apply(root: Path, exams: Path, run_id: str) -> None:
    log = {"run": run_id, "nulls": 100000, "runs": {}}
    for mode, run in RUNS.items():
        f = root / run / "result.json"
        doc = json.loads(f.read_text())
        ex = exams / f"refine-{mode}-exam.json"
        got = {}
        if ex.exists():
            for job in json.loads(ex.read_text()).get("jobs") or []:
                for r in job.get("results") or []:
                    if r.get("status") == "ok" and r.get("p_null") is not None:
                        got[(job["pair"], r["id"])] = r
        changed = []
        for r in doc["rows"]:
            x = got.get((r["pair"], raw_id(r))) if at_floor(r) else None
            if not x:
                continue
            b = r["bybit"]
            if (x.get("pre") or {}).get("trades") != (b.get("pre") or {}).get("trades"):
                raise SystemExit(f"{r['id']}: the refined test does not match the run's ({x.get('pre')} vs {b.get('pre')})")
            b["p_null_10k"], b["p_null"], b["nulls"] = b["p_null"], x["p_null"], x.get("nulls")
            changed.append({"id": r["id"], "p_10k": b["p_null_10k"], "p_100k": b["p_null"]})
        judged = [r for r in doc["rows"] if (r["bybit"].get("p_null") is not None
                                             and ((r["bybit"].get("pre") or {}).get("trades") or 0) >= MIN_TRADES)]
        thr = bh([r["bybit"]["p_null"] for r in judged], Q) if judged else -1
        ids = {r["id"] for r in judged}
        for r in doc["rows"]:
            if r["id"] in ids and r.get("single") != "✗ данные другой монеты":
                r["single"] = verdict(r["bybit"].get("pre") or {}, r["bybit"]["p_null"], thr)
        order = ("✓✓ очень сильный", "✓ сильный", "~ кандидат", "✗ не держится", "мало данных")
        doc["counts"] = {k: sum(1 for r in doc["rows"] if r.get("single") == k) for k in order}
        doc["bh_threshold"], doc["refined"] = thr, {"run": run_id, "nulls": 100000, "rows": changed}
        f.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
        log["runs"][run] = {"threshold": thr, "changed": changed, "very_strong": [r["id"] for r in doc["rows"] if r.get("single") == "✓✓ очень сильный"]}
        print(run, "threshold", thr, changed, log["runs"][run]["very_strong"])
    (root / "single-cv" / "refine.json").write_text(json.dumps(log, ensure_ascii=False, indent=1))


def main() -> None:
    if sys.argv[1] == "list":
        cmd_list(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        cmd_apply(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])


if __name__ == "__main__":
    main()
