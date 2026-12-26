"""Read-only snapshot of the exact published shadow book; no nomination input."""
import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

DAY = 86_400_000
SOLO_CAPITAL = 1_000
PORTFOLIO_CAPITAL = 10_000
ROUNDING = 0.005001  # shadow.js publishes ret and PF to two decimal places.
SIGNAL_REASONS = {
    "blockedPosition": "position_open",
    "insufficientWallet": "insufficient_wallet",
    "invalidAtr": "invalid_atr",
    "ambiguous": "ambiguous",
    "sizeRejected": "size_rejected",
}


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



def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def count(value):
    return type(value) is int and value >= 0


def same_rounded(calculated, published):
    return numeric(published) and abs(calculated - published) <= ROUNDING


def solo_ledger(row):
    """Reconcile a single frozen recipe with the actual published net trade P&L."""
    fwd = row.get("fwd")
    if row.get("error") or row.get("terminal") or not isinstance(fwd, dict):
        return {"status": "unavailable"}
    past, current = row.get("trade_history"), row.get("open_position")
    if not isinstance(past, list) or not count(fwd.get("n")) or not isinstance(current, (dict, type(None))):
        return {"status": "mismatch"}
    if len(past) != fwd["n"] or not count(fwd.get("open")) or fwd["open"] != int(current is not None):
        return {"status": "mismatch"}
    if any(not isinstance(t, dict) or t.get("reason") == "end" or not numeric(t.get("pnl")) for t in past):
        return {"status": "mismatch"}
    if current is not None and (current.get("reason") != "end" or not numeric(current.get("pnl"))):
        return {"status": "mismatch"}
    if not numeric(fwd.get("hours")) or fwd["hours"] < 0:
        return {"status": "mismatch"}
    won = math.fsum(t["pnl"] for t in past if t["pnl"] > 0)
    lost = math.fsum(-t["pnl"] for t in past if t["pnl"] < 0)
    open_pnl = current["pnl"] if current else 0.0
    pnl = (won - lost) + open_pnl
    ret = 100 * pnl / SOLO_CAPITAL
    pf = won / lost if lost else None
    # A winner-only ledger uses 99 as the engine's legacy sortable marker.
    expected_pf = pf if lost else 99 if won else None
    published_pf = fwd.get("pf")
    pf_matches = (published_pf is None if expected_pf is None
                  else same_rounded(expected_pf, published_pf))
    if not same_rounded(ret, fwd.get("ret")) or not pf_matches:
        return {"status": "mismatch"}
    if fwd["hours"] == 0:
        return {"status": "pending"} if not (past or current) else {"status": "mismatch"}
    first = past[0] if past else current
    nominal = (first["entryPrice"] * first["qty"] if first and numeric(first.get("entryPrice"))
               and numeric(first.get("qty")) else None)
    execution = row.get("execution") or {}
    signals, entries = execution.get("signalBars"), execution.get("entries")
    skipped = {name: execution.get(key) for key, name in SIGNAL_REASONS.items()}
    if (not count(signals) or not count(entries) or not all(count(v) for v in skipped.values())
            or entries != len(past) + fwd["open"] or signals != entries + sum(skipped.values())):
        signals = entries = None
        skipped = {}
    return {
        "status": "verified", "hours": fwd["hours"], "closed": len(past), "open": fwd["open"],
        "return_pct": round(ret, 8), "equity_usdt": round(SOLO_CAPITAL + pnl, 8),
        "winning_pnl_usdt": round(won, 8), "losing_pnl_usdt": round(lost, 8),
        "closed_pnl_usdt": round(won - lost, 8), "open_pnl_usdt": round(open_pnl, 8),
        "profit_factor": round(pf, 8) if pf is not None else None,
        "first_trade_notional_usdt": round(nominal, 8) if numeric(nominal) and nominal > 0 else None,
        "signals": signals, "entries": entries, "skips": {k: v for k, v in skipped.items() if v},
    }


def wallet_accounting(state):
    """Add a small accounting view; leave the book, trades and promotion decisions intact."""
    counts = Counter()
    composition = []
    for row in state["strategies"]:
        if row.get("terminal"):
            continue
        ledger = solo_ledger(row)
        counts[ledger["status"]] += 1
        if row.get("group") == "C":
            frame = (row.get("params") or {}).get("frame") if row.get("strategy") == "atlas_frozen" else None
            composition.append({
                "id": row.get("id"), "coin": row.get("coin"), "timeframe": row.get("timeframe"),
                "signal_frame_minutes": frame, "frozen": row.get("frozen"), "through": row.get("through"),
                **ledger,
            })
    group = state.get("groups", {}).get("C", {})
    count_c = group.get("pooled_members")
    ret = group.get("ret")
    portfolio = None
    if count(count_c) and count_c > 0 and numeric(ret):
        portfolio = {
            "start_usdt": PORTFOLIO_CAPITAL, "leverage": 1, "members": count_c,
            "target_share_pct": 100 / count_c, "start_target_usdt": PORTFOLIO_CAPITAL / count_c,
            "return_pct": ret, "pnl_usdt_approx": round(PORTFOLIO_CAPITAL * ret / 100, 2),
            "equity_usdt_approx": round(PORTFOLIO_CAPITAL * (1 + ret / 100), 2),
            "closed": group.get("n"), "open": group.get("open"),
            "profit_factor": group.get("pf") if numeric(group.get("pf")) and group["pf"] != 99 else None,
            "through": group.get("through"),
            "separate": group.get("standalone_15m"),
        }
        pf = portfolio["profit_factor"]
        # With everything closed, W-L=equity-start and W/L=PF.
        # Do not estimate the split with open P&L or an ill-conditioned denominator.
        if group.get("open") == 0 and pf is not None and abs(pf - 1) >= 0.05:
            lost = (PORTFOLIO_CAPITAL * ret / 100) / (pf - 1)
            if lost > 0 and pf >= 0:
                portfolio["winning_pnl_usdt_approx"] = round(lost * pf, 2)
                portfolio["losing_pnl_usdt_approx"] = round(lost, 2)
    return {
        "initial_usdt": SOLO_CAPITAL, "target_share_pct": 100, "leverage": 1,
        "checks": {s: counts[s] for s in ("verified", "pending", "unavailable", "mismatch")},
        "composition": composition, "portfolio": portfolio,
    }


def qualified_rows(state):
    return [r for r in state["strategies"] if r.get("fwd") and not r.get("error") and not r.get("terminal")
            and (r.get("quality") or {}).get("status") == "live"]


def public_view(state):
    rows = state["strategies"]
    qualified = qualified_rows(state)
    pipeline = state.get("pipeline", {})
    selected = {r["id"] + "|" + r["pair"] for r in qualified}
    return {"schema": 2, "end": state["end"], "generated": state["generated"],
            "archive": "archive.json", "quality": {"live": len(qualified), "noise": len(rows) - len(qualified)},
            "coverage": state.get("coverage", {}), "groups": state.get("groups", {}),
            "pipeline": {**pipeline, "nominated": [key for key in pipeline.get("nominated", []) if key in selected]},
            "strategies": rows}


def build(state):
    view = public_view(state)
    rows = [r for r in view["strategies"] if r.get("fwd") and not r.get("error") and not r.get("terminal")]
    keys = ["all", "side:long", "side:short"]
    attribution = {}
    for row in rows:
        for key in keys:
            source = row.get("trade_analysis", {}).get(key)
            if not source:
                continue
            bucket = attribution.setdefault(key, {name: 0 for name in source if name != "pf"})
            for name in bucket:
                bucket[name] += source[name]
    for bucket in attribution.values():
        bucket["pf"] = bucket["gp"] / bucket["gl"] if bucket["gl"] > 0 else None
    return {
        "schema": 1, "end": state["end"], "generated": state["generated"],
        "archive": view["archive"], "quality": view["quality"],
        "coverage": view["coverage"],
        "groups": {g: {k: v for k, v in x.items() if k not in ("daily", "candidates", "control")}
                   for g, x in state.get("groups", {}).items()},
        "counts": state.get("pipeline", {}).get("counts", {}),
        "attribution": attribution,
        "wallets": wallet_accounting(state),
        "dependence": {"method": "recipe-event/pair-entry-day-side-v1",
                       "all": dependence(rows), "long": dependence(rows, 1), "short": dependence(rows, -1)},
    }


def wallet_self_test():
    fwd = dict(ret=0.85, n=2, open=1, pf=1.6, hours=48)
    row = dict(id="test-v1", coin="TEST", group="C", fwd=fwd,
               trade_history=[dict(pnl=16, reason="stop", entryPrice=10, qty=99.94), dict(pnl=-10)],
               open_position=dict(pnl=2.5, reason="end"),
               execution=dict(signalBars=4, entries=3, blockedPosition=1, insufficientWallet=0,
                              invalidAtr=0, ambiguous=0, sizeRejected=0))
    a = solo_ledger(row)
    assert a["status"] == "verified" and a["equity_usdt"] == 1008.5
    assert a["profit_factor"] == 1.6 and a["winning_pnl_usdt"] == 16 and a["losing_pnl_usdt"] == 10
    assert (a["closed_pnl_usdt"], a["open_pnl_usdt"], a["first_trade_notional_usdt"]) == (6, 2.5, 999.4)
    assert a["signals"] == 4 and a["skips"] == {"position_open": 1}
    winner = {**row, "trade_history": [{"pnl": 16}], "open_position": None,
              "fwd": {**fwd, "n": 1, "open": 0, "ret": 1.6, "pf": 99}}
    assert solo_ledger(winner)["profit_factor"] is None
    assert solo_ledger({**row, "fwd": {**fwd, "ret": 8.5}})["status"] == "mismatch"
    assert solo_ledger({**row, "fwd": {**fwd, "pf": 1.45}})["status"] == "mismatch"
    assert solo_ledger({**row, "error": "missing candles"})["status"] == "unavailable"
    zero = {**row, "fwd": dict(ret=0, n=0, open=0, pf=None, hours=12),
            "trade_history": [], "open_position": None}
    assert solo_ledger(zero)["status"] == "verified" and solo_ledger(zero)["equity_usdt"] == 1000
    assert solo_ledger({**zero, "fwd": {**zero["fwd"], "hours": 0}})["status"] == "pending"
    assert solo_ledger({**row, "open_position": None})["status"] == "mismatch"
    assert solo_ledger({**row, "trade_history": [{"pnl": float("inf")}, {"pnl": 0}]})["status"] == "mismatch"
    state = dict(strategies=[row, {**row, "group": "D"}, {**row, "error": "stale"}],
                 groups={"C": dict(pooled_members=10, n=14, open=0, ret=0.62, pf=1.56)})
    w = wallet_accounting(state)
    assert w["checks"] == {"verified": 2, "unavailable": 1, "pending": 0, "mismatch": 0}
    assert len(w["composition"]) == 2 and w["initial_usdt"] == 1000
    assert w["portfolio"]["start_usdt"] == 10_000 and w["portfolio"]["target_share_pct"] == 10
    assert w["portfolio"]["pnl_usdt_approx"] == 62
    assert w["portfolio"]["winning_pnl_usdt_approx"] == 172.71
    assert w["portfolio"]["losing_pnl_usdt_approx"] == 110.71
    state["groups"]["C"]["open"] = 1
    assert "winning_pnl_usdt_approx" not in wallet_accounting(state)["portfolio"]
    state["groups"]["C"].update(open=0, pf=1)
    assert "winning_pnl_usdt_approx" not in wallet_accounting(state)["portfolio"]
    assert wallet_accounting({"strategies": [], "groups": {"C": {"pooled_members": 0}}})["portfolio"] is None
    print("wallet accounting: fixture reconciled; stale data, zero losses, missing valuation and sizing checked")


def self_test():
    wallet_self_test()
    r = dict(id="x", pair="X", strategy="a", timeframe="1h", params={"a": 1}, exits={}, fwd={"n": 2}, quality={"status": "live"},
             trade_history=[dict(dir=1, entry=1, exit=2, ret=2, reason="tp"),
                            dict(dir=-1, entry=DAY, exit=DAY+1, ret=-1, reason="stop")])
    a = dependence([r, r])
    assert (a["raw_trades"], a["unique_events"], a["clusters"], a["entry_days"]) == (4, 2, 2, 2)
    assert a["day_mean_ret_pct"] == .5 and a["largest_cluster_share_pct"] == 50
    assert dependence([r], 1)["raw_trades"] == 1
    assert dependence([])["day_mean_ret_pct"] is None
    noise = {**r, "id": "noise", "quality": {"status": "noise"}}
    st = dict(end="now", generated="now", coverage={"current": 2, "current_closed": 4},
              pipeline={"nominated": ["x|X", "noise|X"]},
              strategies=[r, {**r, "error": "stale"}, {**r, "terminal": {"complete": True}}, noise])
    view = public_view(st)
    assert view["strategies"] == st["strategies"]
    assert view["quality"] == {"live": 1, "noise": 3}
    assert view["pipeline"]["nominated"] == ["x|X"]
    st["strategies"][0] = {**r, "quality": {"status": "noise"}}
    data = build(st)
    assert data["quality"]["live"] == 0 and data["coverage"] == st["coverage"]
    assert public_view(st)["pipeline"]["nominated"] == []
    assert data["dependence"]["all"]["raw_trades"] == 4
    invalid = {**r, "trade_history": [dict(dir=1, entry=2, exit=1, ret=2)]}
    assert dependence([invalid])["invalid"] == 1
    print("compact: coverage, candidate filtering and trade dependence checked")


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
