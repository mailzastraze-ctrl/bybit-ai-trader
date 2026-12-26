"""Reproduce the fixed Autolab and roster audit from its immutable inputs."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from math import fsum, isfinite
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
DAY_MS = 86_400_000


def read_json(path):
    return json.loads(path.read_text())


def utc_ms(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return int(parsed.timestamp() * 1000)


def tally(rows, fields):
    return {key: sum(row[key] for row in rows) for key in fields}


def audit_autolab(research, source, cfg):
    snapshot = read_json(research / "auto/summary.json")
    if snapshot["cycle"] != cfg["published_cycle"]:
        raise ValueError("Use the pinned Autolab snapshot from protocol.json")
    cycles = snapshot["cycles"]
    source_cycles = {row["cycle"]: row for row in cycles}
    recent = []
    for cycle in cfg["memory_cycles"]:
        with gzip.open(source / f"c{cycle:06d}.jsonl.gz", "rt") as stream:
            rows = [json.loads(line) for line in stream]
        counts = (len(rows), sum(r["s"] >= 2 for r in rows), sum(r["s"] >= 3 for r in rows))
        summary_counts = tuple(source_cycles[cycle][key] for key in ("evaluated", "r1", "r2"))
        if counts != summary_counts or {row["c"] for row in rows} != {cycle}:
            raise ValueError(f"Compact memory disagrees with the published cycle {cycle}")
        recent.extend(row for row in rows if row["s"] >= 2)

    first_failure = Counter(row["w"] for row in recent)
    nominal_v = [
        r for r in recent if r["v"][0] >= 10 and r["v"][1] > 0 and r["v"][2] >= 1.2
    ]
    dsr = [r["dsr"]["p"] for r in recent if r.get("dsr") and isfinite(r["dsr"]["p"])]
    dsr_v = [r["dsr"]["p"] for r in nominal_v if r.get("dsr") and isfinite(r["dsr"]["p"])]
    trials = [r["dsr"]["trials"] for r in recent if r.get("dsr")]
    holdout = read_json(source / "holdout.json")
    levels = Counter(r["verdict"]["level"] for r in holdout)
    if {r["k"] for r in holdout} != {r["k"] for r in snapshot["holdout"]}:
        raise ValueError("Holdout snapshot does not agree with Autolab")
    last_r2 = max((r for r in cycles if r["r2"]), key=lambda r: r["cycle"])

    windows = {}
    for size in (6, 20, 60):
        selected = cycles[-size:]
        groups = {
            group: tally(
                [r["groups"][group] for r in selected if group in r["groups"]],
                ("n", "r1", "r2"),
            )
            for group in {key for r in selected for key in r["groups"]}
        }
        windows[str(size)] = {
            "from_cycle": selected[0]["cycle"],
            **tally(selected, ("evaluated", "r1", "r2", "cpu_s")),
            "groups": groups,
        }
    return {
        "updated": snapshot["updated"],
        "totals": snapshot["totals"],
        "windows": windows,
        "last_nonzero_r2": {k: last_r2[k] for k in ("cycle", "at", "r2")},
        "zero_r2_run": snapshot["cycle"] - last_r2["cycle"],
        "compact_memory": {
            "first_reported_failure": dict(first_failure),
            "nominal_v_qualified": len(nominal_v),
            "nominal_v_by_group": dict(Counter(r["g2"] for r in nominal_v)),
            "nominal_v_first_failure": dict(Counter(r["w"] for r in nominal_v)),
            "dsr_available": len(dsr),
            "dsr_passing": sum(p >= 0.8 for p in dsr),
            "dsr_nominal_v_tested": len(dsr_v),
            "dsr_max": max(dsr),
            "dsr_median": median(dsr),
            "dsr_nominal_v_max": max(dsr_v),
            "dsr_trials_range": [min(trials), max(trials)],
        },
        "last_cycle_transfer_proposals": cycles[-1]["proposals"]["transfer"],
        "holdout_levels_observed": dict(levels),
        "holdout_failure_reasons": dict(Counter(
            why for row in holdout if row["verdict"]["level"] == "fail"
            for why in row["verdict"]["why"]
        )),
        "forward_count": len(snapshot["forward"]),
        "blind_audit": snapshot["blindAudit"],
        "learner": cycles[-1]["learner"],
    }


@dataclass(frozen=True)
class Trade:
    entry_ms: int
    exit_ms: int
    side: str
    net_pct: float
    exit_reason: str
    btc_regime: str


def load_btc(path):
    rows = read_json(path)
    starts = [row[0] for row in rows]
    if starts != list(range(starts[0], starts[-1] + DAY_MS, DAY_MS)):
        raise ValueError("BTC benchmark contains a missing or duplicate UTC day")
    return {timestamp: Decimal(close) for timestamp, close in rows}


def closed_btc_move(closes, start_ms, end_ms):
    """Use only daily closes available immediately before each timestamp."""
    start_day = (start_ms // DAY_MS - 1) * DAY_MS
    end_day = (end_ms // DAY_MS - 1) * DAY_MS
    return (closes[end_day] / closes[start_day] - 1) * 100


def label_trade(row, closes):
    entry, exit_, side, net, reason = row
    move = closed_btc_move(closes, entry - 30 * DAY_MS, entry)
    regime = "up" if move > 10 else "down" if move < -10 else "neutral"
    return Trade(entry, exit_, {1: "long", -1: "short"}[side], net, reason, regime)


def aligned(trade):
    return (trade.btc_regime, trade.side) not in {("down", "long"), ("up", "short")}


def trade_metrics(trades):
    equity = peak = 1.0
    closed_dd = 0.0
    for trade in trades:
        equity *= 1 + trade.net_pct / 100
        peak = max(peak, equity)
        closed_dd = max(closed_dd, 1 - equity / peak)
    wins = fsum(t.net_pct for t in trades if t.net_pct > 0)
    losses = -fsum(t.net_pct for t in trades if t.net_pct < 0)
    return {
        "n": len(trades),
        "net_pct": round((equity - 1) * 100, 4),
        "pf": round(wins / losses, 4) if losses else None,
        "closed_dd_pct": round(closed_dd * 100, 4),
        "sum_pct": round(fsum(t.net_pct for t in trades), 4),
        "gross_wins_pct": round(wins, 4),
        "gross_losses_pct": round(losses, 4),
    }


def cut(trades, start, end):
    return [trade for trade in trades if start <= trade.exit_ms < end]


def group_trades(trades, *fields):
    groups = defaultdict(list)
    for trade in trades:
        groups["/".join(getattr(trade, field) for field in fields)].append(trade)
    return {key: trade_metrics(rows) for key, rows in groups.items()}


def describe_trades(trades):
    highest = max((t for t in trades if t.net_pct > 0), key=lambda t: t.net_pct, default=None)
    return {
        "original": trade_metrics(trades),
        "retained_by_fixed_filter": trade_metrics([t for t in trades if aligned(t)]),
        "removed_by_fixed_filter": trade_metrics([t for t in trades if not aligned(t)]),
        "largest_trade_pct": highest.net_pct if highest else None,
        "without_largest_winner": trade_metrics([t for t in trades if t is not highest]),
        "by_regime_side": group_trades(trades, "btc_regime", "side"),
        "by_side": group_trades(trades, "side"),
        "by_exit": group_trades(trades, "exit_reason"),
    }


def audit_roster(research, closes, cfg):
    score = read_json(research / "stability/scorecard.json")
    journal = read_json(research / "stability/trades.json")
    demo = read_json(research / "stage5/summary.json")["execution"]["trades"]
    archive = research / "shadow-book/archive.json"
    shadow = read_json(archive if archive.exists() else research / "shadow-book/state.json")
    end = utc_ms(cfg["historical_cut_utc"])
    year = utc_ms(cfg["last_year_from_utc"])
    if score["end"] != cfg["historical_cut_utc"][:10] or journal["end"] != score["end"]:
        raise ValueError("The scorecard and journal must have the registered cutoff")
    cards = {s["id"]: s for s in score["strategies"]}
    shadows = {s["id"]: s for s in shadow["strategies"]}
    strategies = {}
    for recipe in cfg["ids"]:
        card = cards[recipe]
        raw_trades = journal["strategies"][recipe]["trades"]
        trades = [label_trade(row, closes) for row in sorted(raw_trades, key=lambda r: r[1])]
        if len(trades) != card["full"]["n"] or any(t.exit_ms >= end for t in trades):
            raise ValueError(f"Unexpected journal coverage for {recipe}")
        quarter = utc_ms(card["q"]["from"])
        blocks = []
        for block in card["blocks"]:
            start, stop = map(utc_ms, (block["from"], block["to"]))
            rows = cut(trades, start, stop)
            blocks.append({
                "independent_replay": block,
                "btc_period_move_pct": round(float(closed_btc_move(closes, start, stop)), 4),
                "archive": describe_trades(rows),
            })
        strategies[recipe] = {
            "coin": card["coin"],
            "verdict": card["verdict"],
            "recipe": {k: card[k] for k in ("strategy", "timeframe", "params", "exits")},
            "independent_replay": {k: card[k] for k in ("full", "year", "q", "stress2")},
            "archived_full": describe_trades(trades),
            "archived_pre_year": describe_trades(cut(trades, 0, year)),
            "archived_year": describe_trades(cut(trades, year, end)),
            "archived_quarter": describe_trades(cut(trades, quarter, end)),
            "quarters": blocks,
            "stage5_demo_trades": [
                {k: r[k] for k in ("trade", "closed_day_utc", "net_per_nominal_bp", "reason")}
                for r in demo if r["recipe"] == recipe
            ],
            "shadow": shadows[recipe]["fwd"],
        }
    return {
        "strategies": strategies,
        "benchmark_coverage": {"rows": len(closes), "first_ms": min(closes), "last_ms": max(closes)},
        "original_btc_count": len(score["btc"]),
        "original_scorecard_errors": score["errors"],
        "stage5_registry_count": len(demo),
        "stage5_registry_last_close_date": max(r["closed_day_utc"] for r in demo),
        "shadow_end": shadow["end"],
        "shadow_total": len(shadow["strategies"]),
        "shadow_nominated": len(shadow["pipeline"]["nominated"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path, help="Project tree at source_revision")
    parser.add_argument("--memory", required=True, type=Path, help="Pinned Autolab state files")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    cfg = read_json(ROOT / "protocol.json")
    research = args.repo / "research"
    btc_path = ROOT / "BTCUSDT-daily-close.json"
    files = {
        "main/research/" + path: research / path
        for path in (
            "auto/summary.json", "stability/scorecard.json", "stability/trades.json",
            "shadow-book/archive.json" if (research / "shadow-book/archive.json").exists() else "shadow-book/state.json",
            "stage5/summary.json", "atlas/TIMEMACHINE.json",
            "atlas/MINUTE.json", "stage4/forward-v1.json",
        )
    }
    for cycle in cfg["autolab"]["memory_cycles"]:
        name = f"c{cycle:06d}.jsonl.gz"
        files["autolab-state/memory/" + name] = args.memory / name
    files["autolab-state/holdout.json"] = args.memory / "holdout.json"
    files[btc_path.name] = btc_path
    result = {
        "source_sha256": {k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in files.items()},
        "autolab": audit_autolab(research, args.memory, cfg["autolab"]),
        "roster": audit_roster(research, load_btc(btc_path), cfg["roster"]),
        "atlas": {
            name: read_json(research / f"atlas/{name}.json")["summary"]
            for name in ("TIMEMACHINE", "MINUTE")
        },
    }
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
