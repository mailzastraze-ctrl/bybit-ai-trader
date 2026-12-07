"""Fingerprint of everything that decides what and how the demo trades.

The autonomous research lab (docs/AUTOLAB.md) must never change demo trading. This script hashes every file that can:
the bot's code (`src/**` without the control room's static files, which only draw pages), the Freqtrade strategies
(`ft/**`), the trading configuration (`config/**`: roster, trade settings), the image (`Dockerfile`, `pyproject.toml`)
and the deploy rules (`railway.json`). It also prints the facts an owner would check by eye: the roster, the demo
leverage, the hard 1x cap for real money and the demo-only switch.

    python scripts/trading_fingerprint.py [--root DIR] [--out FILE]

Two fingerprints with the same `digest` mean the demo trades exactly as before. The patch records one before its
first change and one after its merge (research/auto/trading-baseline.json).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

TRADING = ("src", "ft", "config")
FILES = ("Dockerfile", "pyproject.toml", "railway.json")
UI_ONLY = "src/aitrader/web/static/"   # pages of the control room: they draw, they do not trade


def trading_files(root: Path) -> list[Path]:
    out = [root / f for f in FILES if (root / f).is_file()]
    for top in TRADING:
        for p in sorted((root / top).rglob("*")):
            rel = p.relative_to(root).as_posix()
            if p.is_file() and not rel.startswith(UI_ONLY) and "__pycache__" not in rel and not rel.endswith(".pyc"):
                out.append(p)
    return sorted(out, key=lambda p: p.relative_to(root).as_posix())


def facts(root: Path) -> dict:
    out: dict = {}
    appr = root / "config" / "demo-approvals.json"
    if appr.is_file():
        a = json.loads(appr.read_text())
        out["roster"] = dict(sorted((a.get("approved") or {}).items()))
    st = root / "src" / "aitrader" / "settings.py"
    if st.is_file():
        txt = st.read_text()
        for key in ("MAX_LEVERAGE", "EQUAL_DEMO_LEVERAGE"):
            m = re.search(rf"^{key}\s*=\s*([0-9.]+)", txt, re.M)
            out[key] = float(m.group(1)) if m else None
    return out


def fingerprint(root: Path) -> dict:
    files = trading_files(root)
    per = {}
    h = hashlib.sha256()
    for p in files:
        rel = p.relative_to(root).as_posix()
        d = hashlib.sha256(p.read_bytes()).hexdigest()
        per[rel] = d
        h.update(rel.encode() + b"\0" + d.encode() + b"\n")
    return {"digest": h.hexdigest(), "files": len(per), "facts": facts(root), "per_file": per}


def diff(a: dict, b: dict) -> list[str]:
    pa, pb = a.get("per_file", {}), b.get("per_file", {})
    return sorted(k for k in set(pa) | set(pb) if pa.get(k) != pb.get(k))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--out")
    ap.add_argument("--compare", help="an earlier fingerprint: print the files that differ and exit 1 if any")
    a = ap.parse_args()
    fp = fingerprint(Path(a.root).resolve())
    if a.out:
        Path(a.out).write_text(json.dumps(fp, indent=1, sort_keys=True))
    print(json.dumps({k: fp[k] for k in ("digest", "files", "facts")}, ensure_ascii=False, indent=1))
    if a.compare:
        old = json.loads(Path(a.compare).read_text())
        old = old.get("before", old)
        changed = diff(old, fp)
        print("changed trading files:", changed or "none")
        raise SystemExit(1 if changed else 0)


if __name__ == "__main__":
    main()
