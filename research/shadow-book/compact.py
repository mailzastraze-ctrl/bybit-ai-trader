"""Read-only snapshot of the exact published shadow book; no nomination input."""
import argparse
import json
import math
from collections import defaultdict, Counter
from pathlib import Path
from statistics import mean

DAY = 86_400_000


def canonical(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False)


def dependence(rows, side=None):
    """Exact recipe/event duplicates collapsed; equal-weight pair/UTC entry day/side.
    The resulting clusters are still dependent; these are descriptive statistics only.
    """
    events = defaultdict(list)
    raw_clusters = Counter()
    missing = 0
    for r in rows:
        for t in r.get("trade_history", []):
            if side is not None and t.get("dir") != side:
                continue
            direction, at, end, ret = (t.get(k) for k in ("dir", "entry", "exit", "ret"))
            if (direction not in (-1, 1) or not isinstance(at, int) or
                    not isinstance(end, int) or end < at or not isinstance(ret, (int, float)) or
                    not math.isfinite(ret) or t.get("reason") == "end"):
                missing += 1
                continue
            cluster = (r["pair"], at // DAY, direction)
            recipe = canonical([r["strategy"], r["timeframe"], r["params"], r["exits"]])
            event = (cluster, recipe, at, end, t.get("reason"))
            raw_clusters[cluster] += 1
            events[event].append(ret)
    clusters = defaultdict(list)
    for key, values in events.items():
        clusters[key[0]].append(mean(values))
    daily = defaultdict(list)
    for key, values in clusters.items():
        daily[key[1]].append(mean(values))
    n = sum(raw_clusters.values())
    return {
        "raw_trades": n, "invalid": missing, "unique_events": len(events),
        "clusters": len(clusters), "entry_days": len(daily),
        "largest_cluster_share_pct": round(100 * max(raw_clusters.values()) / n, 2) if n else None,
        "cluster_mean_ret_pct": round(mean(mean(v) for v in clusters.values()), 4) if clusters else None,
        "day_mean_ret_pct": round(mean(mean(v) for v in daily.values()), 4) if daily else None,
    }


def build(state):
    rows = [r for r in state["strategies"] if r.get("fwd") and not r.get("error") and not r.get("terminal")]
    attribution = state.get("attribution", {}).get("current", {})
    keys = ["all", "side:long", "side:short"]
    return {
        "schema": 1,
        "end": state["end"], "generated": state["generated"],
        "coverage": state.get("coverage", {}),
        "groups": {g: {k: v for k, v in x.items() if k not in ("daily", "candidates", "control")}
                   for g, x in state.get("groups", {}).items()},
        "counts": state.get("pipeline", {}).get("counts", {}),
        "attribution": {k: attribution[k] for k in keys if k in attribution},
        "dependence": {"method": "recipe-event/pair-entry-day-side-v1",
                       "all": dependence(rows), "long": dependence(rows, 1), "short": dependence(rows, -1)},
    }


def self_test():
    r = dict(pair="X", strategy="a", timeframe="1h", params={"a": 1}, exits={}, fwd={"n": 2},
             trade_history=[dict(dir=1, entry=1, exit=2, ret=2, reason="tp"),
                            dict(dir=-1, entry=DAY, exit=DAY+1, ret=-1, reason="stop")])
    a = dependence([r, r])
    assert (a["raw_trades"], a["unique_events"], a["clusters"], a["entry_days"]) == (4, 2, 2, 2)
    assert a["day_mean_ret_pct"] == .5 and a["largest_cluster_share_pct"] == 50
    assert dependence([r], 1)["raw_trades"] == 1
    assert dependence([])["day_mean_ret_pct"] is None
    st = dict(end="now", generated="now", strategies=[r, {**r, "error": "stale"}, {**r, "terminal": {"complete": True}}])
    assert build(st)["dependence"]["all"]["raw_trades"] == 2
    invalid = {**r, "trade_history": [dict(dir=1, entry=2, exit=1, ret=2)]}
    assert dependence([invalid])["invalid"] == 1
    print("compact: 7 assertions passed")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("state", type=Path, nargs="?")
    p.add_argument("output", type=Path, nargs="?")
    p.add_argument("--self-test", action="store_true")
    args = p.parse_args()
    if args.self_test:
        self_test()
    else:
        args.output.write_text(json.dumps(build(json.loads(args.state.read_text())), ensure_ascii=False,
                                          separators=(",", ":"), allow_nan=False) + "\n")
