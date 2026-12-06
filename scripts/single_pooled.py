"""One correction over every single-asset run («одиночные чемпионы»): research/single-pooled.json.

Each run judges its own picks with Benjamini–Hochberg at q = 0.1 (scripts/single_report.py, scripts/single1h_report.py).
Every further search adds checks, so this file applies the same correction over all of them together, in two views:

  forward – every run that chose on the early history and tested on the Bybit years (the same test years);
  all     – every run of every direction (the strictest view).

A strategy passes a view with ≥ 20 trades in its test, net > 0, profit ÷ loss ≥ 1.3, luck ≤ 1 % and p ≤ the view's
threshold. Nothing here trades; the demo roster is the owner's.

    python scripts/single_pooled.py            # reads research/single*/result.json, writes research/single-pooled.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prehistory_report import bh  # noqa: E402

Q, STRONG_P, MIN_TRADES, PF = 0.1, 0.01, 20, 1.3
OLD_MODES = {"single": "forward", "single-rev": "reverse", "single-split": "split"}   # the first runs have no «mode»


def runs(root: Path) -> list[dict]:
    out = []
    for f in sorted(root.glob("single*/result.json")):
        if f.parent.name == "single-pooled":
            continue
        d = json.loads(f.read_text())
        mode = d.get("mode") or OLD_MODES.get(f.parent.name)
        if mode:
            out.append({"run": f.parent.name, "mode": mode, "rows": d.get("rows") or []})
    return out


def judged(run: dict) -> list[dict]:
    keep = []
    for r in run["rows"]:
        b = r.get("bybit") or {}
        if b.get("p_null") is not None and ((b.get("pre") or {}).get("trades") or 0) >= MIN_TRADES:
            keep.append(r | {"run": run["run"], "mode": run["mode"]})
    return keep


def view(rows: list[dict]) -> dict:
    thr = bh([r["bybit"]["p_null"] for r in rows], Q) if rows else -1

    def ok(r: dict) -> bool:
        pre, p = r["bybit"].get("pre") or {}, r["bybit"]["p_null"]
        return (pre.get("net") or 0) > 0 and (pre.get("pf") or 0) >= PF and p <= STRONG_P and p <= thr
    keys = ("id", "pair", "strategy", "name", "timeframe", "params", "exits", "bybit", "run", "mode")
    passing = sorted(({k: r.get(k) for k in keys} for r in rows if ok(r)), key=lambda r: r["bybit"]["p_null"])
    return {"checks": len(rows), "threshold": thr, "passing": passing}


def main() -> None:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("research")
    rs = runs(root)
    rows = [r for run in rs for r in judged(run)]
    doc = {"q": Q, "runs": [{"run": r["run"], "mode": r["mode"], "judged": len(judged(r))} for r in rs],
           "forward": view([r for r in rows if r["mode"] == "forward"]), "all": view(rows)}
    (root / "single-pooled.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    for k in ("forward", "all"):
        v = doc[k]
        print(f"{k}: {v['checks']} checks, threshold {v['threshold']}, {len(v['passing'])} pass: "
              + ", ".join(f"{r['pair'].split('/')[0]} {r['strategy']} {r['timeframe']}" for r in v["passing"]))


if __name__ == "__main__":
    main()
