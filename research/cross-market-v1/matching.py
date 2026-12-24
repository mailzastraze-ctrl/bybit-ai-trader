"""Match joint and control trades at fixed turnover without selecting on P&L."""

import argparse
import gzip
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean, median

from market_data import DAY, HERE, TARGETS, sha

MODES = ("base", "stress")
BP = 10_000


def calendar(t):
    return datetime.fromtimestamp(t / 1000, UTC)


def month(t):
    return calendar(t).strftime("%Y-%m")


def week(t):
    c = calendar(t).isocalendar()
    return f"{c.year}-W{c.week:02d}"


def key(t):
    return t["entry_ms"], t["side"]


def choose(joint, controls, triggers):
    blocked = {(t, side) for t, side, _ in triggers}
    pool = {key(trade): trade for trade in controls if trade["status"] == "ok" and key(trade) not in blocked}
    matches, missing = [], []
    for model in sorted((t for t in joint if t["status"] == "ok"), key=key):
        entry, direction = key(model)
        available = [c for c, control in pool.items() if c[1] == direction and month(c[0]) == month(entry)
                     and abs(c[0] - entry) <= 7 * DAY
                     and model["exit_ms"] - entry == control["exit_ms"] - c[0]]
        if not available:
            missing.append(key(model))
            continue
        selected = min(available, key=lambda c: (abs(c[0] - entry), c[0]))
        matches.append((key(model), selected))
        del pool[selected]
    return matches, missing


def attributed(t):
    factor = BP / t["entry_capital"]
    return {
        "gross": (t["price_target"] + t["price_hedge"]) * factor,
        "funding": t["funding"] * factor, "costs": (t["fees"] + t["slippage"]) * factor,
        "net": t["net"] * factor,
    }


def compare(ledger):
    pairs = {mode: [] for mode in MODES}
    unmatched = {}
    for target in TARGETS:
        model = ledger["simulations"]["base/joint"][target]["trades"]
        control = ledger["simulations"]["base/signal_control"][target]["trades"]
        links, unmatched[target] = choose(model, control, ledger["triggers"]["joint"][target])
        for mode in MODES:
            full = {key(t): t for t in ledger["simulations"][f"{mode}/joint"][target]["trades"] if t["status"] == "ok"}
            cmp = {key(t): t for t in ledger["simulations"][f"{mode}/signal_control"][target]["trades"] if t["status"] == "ok"}
            for a, b in links:
                if a not in full or b not in cmp:
                    raise ValueError("The stress replay cannot price a matched trade")
                x, y = attributed(full[a]), attributed(cmp[b])
                pairs[mode].append({"target": target, "joint": a[0], "control": b[0], "side": a[1],
                                    "joint_bp": x, "control_bp": y,
                                    "delta_bp": {name: x[name] - y[name] for name in x}})
    result = {}
    for mode, rows in pairs.items():
        weeks = defaultdict(list)
        for row in rows:
            weeks[week(row["joint"])].append(row["delta_bp"]["net"])
        best = max(weeks, key=lambda k: sum(weeks[k])) if weeks else None
        if best is not None and sum(weeks[best]) <= 0:
            best = None
        kept = [x["delta_bp"]["net"] for x in rows if week(x["joint"]) != best]
        result[mode] = {
            "matches": len(rows), "positive_weeks": sum(sum(x) > 0 for x in weeks.values()),
            "weeks": len(weeks), "best_week": best, "pairs": rows,
            "mean_joint_bp": mean(x["joint_bp"]["net"] for x in rows) if rows else None,
            "mean_control_bp": mean(x["control_bp"]["net"] for x in rows) if rows else None,
            "mean_difference_bp": {k: mean(x["delta_bp"][k] for x in rows)
                                   for k in ("net", "gross", "funding", "costs")} if rows else None,
            "median_abs_match_hours": median(abs(x["joint"] - x["control"]) / (DAY / 24) for x in rows) if rows else None,
            "mean_delta_without_best_week_bp": mean(kept) if kept else None,
        }
    return {"matched": result, "unmatched_joint": unmatched}


def read_ledger(folder, name, recipe):
    return json.loads(gzip.decompress((folder / "journals" / f"{name}-{recipe}.json.gz").read_bytes()))


def run(folder, out):
    rules = json.loads((folder / "selection.json").read_bytes())
    report = {"registration_sha256": sha((HERE / "MATCHING.md").read_bytes()), "results": {}}
    for name in ("T", "V", "recent"):
        report["results"][name] = {}
        for family, recipe in rules.items():
            if recipe is None:
                report["results"][name][family] = None
                continue
            ledger = read_ledger(folder, name, recipe)
            paired = compare(ledger)
            if name == "recent":
                paired["joint_trades"] = {
                    t: ledger["simulations"]["stress/joint"][t]["trades"] for t in TARGETS
                }
            report["results"][name][family] = {"recipe": recipe, **paired}
    with out.open("x") as file:
        file.write(json.dumps(report, separators=(",", ":"), allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.replay, args.output)
