"""Luck recheck of the coin desks with null markets (research/recheck/protocol.json; the search runs in
`screener/recheck.js`). Here: the 2h candles of the coins to recheck, and the merge → p-values, the
multiplicity rules and the report."""

from __future__ import annotations

import json
import math
from pathlib import Path

from aitrader.research.universe import download, download_funding

ROOT = Path(__file__).resolve().parents[1]
SCREENED = 223            # coins in the 29.11 universe screen (the floor of the targeted correction)
BEST = ROOT / "research/universe/best.json"


def screened_count() -> int:
    """Coins the universe screen searched – the family a hand-picked coin was chosen from."""
    try:
        return max(SCREENED, int(json.loads(BEST.read_text())["stats"]["crypto_screened"]))
    except (OSError, KeyError, TypeError, ValueError):
        return SCREENED


def desk_pairs() -> set[str]:
    """Every coin with a desk in the universe screen – what `--pairs all` rechecks."""
    try:
        return set(json.loads(BEST.read_text())["coins"])
    except (OSError, KeyError, TypeError, ValueError):
        return set()


def coins(spec: str) -> list[dict]:
    """'MEW,MNT,UMA' or 'all' (every coin with a desk from the universe screen) → instrument rows."""
    inst = {c["pair"]: c for c in json.loads((ROOT / "research/universe/instruments.json").read_text())["crypto"]}
    if spec.strip() == "all":
        pairs = list(json.loads((ROOT / "research/universe/best.json").read_text())["coins"])
    else:
        pairs = [p.strip() if "/" in p else f"{p.strip()}/USDT:USDT" for p in spec.split(",") if p.strip()]
    return [inst[p] for p in pairs if p in inst]


def fetch(relay, rows: list[dict], folder: Path, now_ms: int) -> int:
    n = 0
    for c in rows:
        if download(relay, c, "2h", folder, now_ms) > 0:
            n += 1
        try:
            download_funding(relay, c, folder, now_ms)
        except Exception:  # noqa: BLE001 – without funding the engine leaves the cost out
            pass
    return n


def tail_p(null_best: list[float], real: float) -> float | None:
    """P(null best ≥ real) from a Gumbel fitted (moments) to the positive null bests × their share."""
    pos = [x for x in null_best if x > 0]
    if len(null_best) < 100 or len(pos) < 20:
        return None
    m = sum(pos) / len(pos)
    sd = math.sqrt(sum((x - m) ** 2 for x in pos) / (len(pos) - 1))
    if sd <= 0:
        return None
    beta = sd * math.sqrt(6) / math.pi
    mu = m - 0.5772156649 * beta
    surv = 1 - math.exp(-math.exp(-(real - mu) / beta))
    return len(pos) / len(null_best) * surv


def merge(docs: list[dict], desks: set[str] | None = None, screened: int | None = None) -> dict:
    """Protocol (amended 06.12.2026, stricter): a recheck of hand-picked coins is targeted – the coins were chosen
    among all screened coins, so p × screened ≤ 0.05; Benjamini–Hochberg at q 0.10 only when every desk coin of the
    universe screen is rechecked. Before, only MEW/MNT/UMA counted as targeted and any other subset got BH over
    itself – a selection the subset was picked for."""
    desks = desk_pairs() if desks is None else desks
    screened = screened or screened_count()
    rows = []
    for d in docs:
        for pair, c in (d.get("coins") or {}).items():
            if c.get("error"):
                rows.append({"pair": pair, "error": c["error"]})
                continue
            k, e, real = c["nulls"], c["exceed"], c["real_best"]
            p_emp = (1 + e) / (1 + k) if real > 0 else 1.0
            pt = tail_p(c["null_best"], real) if real > 0 and e == 0 else None
            p = pt if pt is not None else p_emp
            fx = sorted(c.get("fixed") or [], key=lambda f: -(f.get("score") or 0))
            top = fx[0] if fx and (fx[0].get("score") or 0) >= real else (c.get("real_survivors") or [{}])[0]
            rows.append({"pair": pair, "real_best": real, "nulls": k, "exceed": e, "stopped_early": c.get("stopped_early"),
                         "p_emp": round(p_emp, 5), "p_tail": None if pt is None else float(f"{pt:.3g}"), "p": p,
                         "best": {kk: top.get(kk) for kk in ("name", "strategy", "timeframe", "params", "exits", "score", "A", "B")} if top else None,
                         "fixed": [{k: f.get(k) for k in ("name", "timeframe", "score", "raw", "robust", "stable")} for f in fx],
                         "seconds": c.get("seconds")})
    ok = [r for r in rows if "p" in r]
    ok.sort(key=lambda r: r["p"])
    m = len(ok)
    cut = 0
    for i, r in enumerate(ok, 1):              # Benjamini–Hochberg at q = 0.10
        if r["p"] <= i / m * 0.10:
            cut = i
    every = bool(desks) and desks <= {r["pair"] for r in rows}
    for i, r in enumerate(ok, 1):
        r["bh"] = i <= cut
        r["p_adj"] = min(1.0, screened * r["p"])
        r["confirmed"] = r["bh"] if every else r["p_adj"] <= 0.05
    return {"coins": rows, "rechecked": m, "confirmed": [r["pair"] for r in ok if r["confirmed"]],
            "rule": "all" if every else "targeted", "screened": screened,
            "protocol": json.loads((ROOT / "research/recheck/protocol.json").read_text())}


def markdown(doc: dict, created: str) -> str:
    rows = sorted([r for r in doc["coins"] if "p" in r], key=lambda r: r["p"])
    out = ["# Luck recheck of the coin desks — null markets", "",
           f"Updated {created}. Protocol: `research/recheck/protocol.json`. Coins rechecked: {doc['rechecked']}. "
           f"Confirmed: **{', '.join(p.split('/')[0] for p in doc['confirmed']) or 'none'}**.", "",
           ("Rule: every desk coin rechecked → Benjamini–Hochberg at q 0.10 over them." if doc.get("rule") == "all" else
            f"Rule: these coins were picked among the {doc.get('screened', SCREENED)} coins the universe screen searched → "
            f"a coin is confirmed only if p × {doc.get('screened', SCREENED)} ≤ 0.05 (BH over the picked coins alone is "
            "shown for information: they were picked because they looked good)."), "",
           f"| Coin | Real best score | Best configuration (real search) | Null searches | ≥ real | p (emp / tail) | ×{doc.get('screened', SCREENED)} | BH q 0.10 | Confirmed |",
           "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        b = r.get("best") or {}
        cfg = f"{b.get('name', '–')} {b.get('timeframe', '')}" if b else "nothing passes the seven checks"
        out.append(f"| {r['pair'].split('/')[0]} | {r['real_best']:.3f} | {cfg} | {r['nulls']}{' (stopped)' if r.get('stopped_early') else ''} | "
                   f"{r['exceed']} | {r['p_emp']} / {r['p_tail'] if r['p_tail'] is not None else '–'} | {r['p_adj']:.3g} | {'✓' if r['bh'] else '✗'} | "
                   f"{'**yes**' if r['confirmed'] else 'no'} |")
    out += ["", "A null history is the same coin with every 2h candle's move mirrored around its average at random: the same "
            "volatility, tails and drift, no predictability. The same whole search runs on it."]
    return "\n".join(out) + "\n"
