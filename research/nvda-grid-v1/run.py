"""Replay and examine the pre-registered NVDAUSDT grid families."""

import argparse
import gzip
import json
import math
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

import numpy as np
from collect import calendar, registered
from replay import Cost, Result, panel, passive_long, strategy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from examination import autolab, cross_validation, gates, superiority  # noqa: E402


def metrics(results):
    if not results:
        return {"sessions": 0, "trades": 0, "return": 0.0, "pf": None, "drawdown": 0.0}
    trades = [trade for row in results for trade in row.trades]
    states = np.asarray([x for row in results for x in row.points])
    dd = np.max(1 - states / np.maximum.accumulate(states))
    cash = [row["net"] for row in trades]
    wins, losses = sum(max(x, 0) for x in cash), -sum(min(x, 0) for x in cash)
    if not math.isclose(results[-1].end - results[0].start, sum(cash), abs_tol=1e-7) and all(row.end > 0 for row in results):
        raise ValueError("Trade ledger does not reconcile to the capital path")
    return {
        "sessions": len(results), "trades": len(trades), "wins": sum(x > 0 for x in cash),
        "return": results[-1].end / results[0].start - 1, "pf": wins / losses if losses else None,
        "pf_infinite": bool(wins and not losses), "drawdown": float(dd), "equity_end": results[-1].end,
        "gross_price_pnl_before_slippage": sum(row["price_pnl_after_slippage"] + row["slippage_in_price_pnl"] for row in trades),
        "fees": sum(row["fees"] for row in trades), "slippage": sum(row["slippage_in_price_pnl"] for row in trades),
        "funding": sum(row["funding"] for row in trades), "funding_events_in_position": sum(row["funded"] for row in trades),
        "without_best_trade": (sum(cash) - max(0.0, *cash)) / results[0].start if cash else 0.0,
        "boosts": sum(any(f["role"] == "boost" for f in trade["entries"]) for trade in trades),
        "cycles_with_grid_add": sum(any(f["role"] == "add" for f in trade["entries"]) for trade in trades),
        "exit_reasons": dict(Counter(row["exit_reason"] for row in trades)),
    }


def simulate(sessions, protocol, variant, step, mode, maintenance, sector_map=None):
    equity = protocol["risk"]["initial_usdt"]
    cost = Cost.for_mode(protocol["execution"], protocol["inputs"]["price_tick"], mode == "stress")
    rows = []
    for session in sessions:
        if variant == "cash" or equity < protocol["inputs"]["min_notional"]:
            row = Result(equity, equity, [equity], [])
        elif variant == "long_3x":
            row = passive_long(session, equity, protocol, cost, maintenance)
        else:
            sector = sector_map.get(session.date) if sector_map is not None else None
            row = strategy(session, equity, protocol, variant, step, cost, maintenance, sector)
        rows.append(row)
        equity = row.end
    return rows


def calendar_log(rows):
    return np.asarray([row.log_return() if row.start > 0 else 0.0 for row in rows])


def groups_for(sessions, protocol):
    return {
        k: [s for s in sessions if value[0] <= s.date < value[1]]
        for k, value in protocol["windows"].items() if isinstance(value, list)
    }


def logs_by_variant(records, split_names, mode):
    return {
        k: np.concatenate([calendar_log(sets[split][mode]) for split in split_names])
        for k, sets in records.items()
    }


def rotated_sectors(sessions, protocol, maintenance, original):
    """Preserve each sector session's path and break its pairing with NVDA."""
    by_length = defaultdict(list)
    for session in sessions:
        by_length[len(session.bars)].append(session)
    largest = max(map(len, by_length.values()))
    cfg = protocol["exams"]["randomness"]
    rng = np.random.default_rng(cfg["seed"])
    offsets = rng.permutation(np.arange(1, largest))[:cfg["draws"]].tolist()
    observations = defaultdict(list)
    split = protocol["windows"]["V"][0]
    for offset in offsets:
        mapping = {
            row.date: cohort[(i + offset) % len(cohort)].sector
            for cohort in by_length.values() for i, row in enumerate(cohort)
        }
        for name in protocol["variants"]:
            # Use the same capital resets at the window boundary as the real replay.
            shifted = [simulate([s for s in sessions if (s.date < split) == train],
                                protocol, name, 1, "stress", maintenance, mapping) for train in (True, False)]
            observations[name].append(sum(math.fsum(calendar_log(rows)) for rows in shifted))
    reports = {}
    for name, draws in observations.items():
        observed = math.fsum(original[name])
        reports[name] = {
            "draws": len(draws), "offsets": offsets, "rotated_log_returns": draws,
            "p_one_sided": (1 + sum(x >= observed for x in draws)) / (len(draws) + 1),
            "observed_return": math.expm1(observed), "median_rotated_return": math.expm1(float(np.median(draws))),
        }
    return reports


def save_json(path, obj):
    body = json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n"
    path.write_text(body, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--protocol", type=Path, default=HERE / "protocol.json")
    args = parser.parse_args()
    protocol = registered(args.protocol)
    repo_file = ROOT / "research/auto/protocol.json"
    repo_protocol = json.loads(repo_file.read_bytes())
    source = gzip.decompress(args.source.read_bytes())
    manifest = json.loads(args.manifest.read_bytes())
    if sha256(source).hexdigest() != manifest["uncompressed_sha256"]:
        raise ValueError("Snapshot digest differs from the supplied manifest")
    payload = json.loads(source)
    sessions, excluded = panel(payload, protocol)
    groups = groups_for(sessions, protocol)
    if not all(len(group) >= 10 for group in groups.values()):
        raise ValueError("Too few complete dates in a registered reporting window")
    maintenance = float(payload["first_margin_tier"]["maintenanceMargin"])
    configs = {
        **{k: (k, 1) for k in (*protocol["variants"], "cash", "long_3x")},
        **{f"{k}@{s:g}": (k, s) for k in protocol["variants"]
           for s in protocol["exams"]["sensitivity_step_multipliers"] if s != 1},
    }
    records = {
        k: {
            epoch: {mode: simulate(rows, protocol, family, step, mode, maintenance)
                    for mode in ("base", "stress")}
            for epoch, rows in groups.items()
        }
        for k, (family, step) in configs.items()
    }
    reports = {
        k: {epoch: {mode: metrics(rows) for mode, rows in modes.items()} for epoch, modes in sets.items()}
        for k, sets in records.items()
    }
    for k in configs:
        thirds = np.array_split(np.arange(len(groups["T"])), 3)
        train = records[k]["T"]["base"]
        reports[k]["T"]["base_training_thirds"] = [math.fsum(calendar_log([train[i] for i in sub])) for sub in thirds]
        reports[k]["T"]["base_last_third"] = metrics([train[i] for i in thirds[-1]])

    base = logs_by_variant(records, ("T", "V"), "base")
    stress = logs_by_variant(records, ("T", "V"), "stress")
    active = {k: v for k, v in base.items() if configs[k][0] in protocol["variants"]}
    common = groups["T"] + groups["V"]
    expected_calendar = {day: i for i, (day, _, _) in enumerate(
        x for x in calendar(protocol) if x[0] not in protocol["calendar"]["exclude_after_earnings"]
    )}
    standard = autolab(active, [expected_calendar[s.date] for s in common], protocol)
    cross = cross_validation([r.date for r in common], base, stress, protocol)
    vs = {
        mode: {k: v for k, v in logs_by_variant(records, ("V",), mode).items() if k in active}
        for mode in ("base", "stress")
    }
    sup = superiority(vs["base"], vs["stress"], protocol)
    rotation = rotated_sectors(common, protocol, maintenance, stress)
    missing = {k: v for k, v in excluded.items() if v != ["registered_earnings"]}
    verdict = gates(protocol, repo_protocol, standard, reports, stress, rotation, missing, cross, sup)
    journal = {
        k: {epoch: {mode: [
            {"date": day.date, "start": r.start, "end": r.end, "log_return": r.log_return() if r.start > 0 else 0,
             "trades": r.trades}
            for day, r in zip(groups[epoch], rows, strict=True)
        ] for mode, rows in modes.items()} for epoch, modes in sets.items()} for k, sets in records.items()
    }
    summary = {
        "research_only": True, "windows": {k: [s.date for s in rows] for k, rows in groups.items()},
        "excluded": excluded, "snapshot": manifest, "autolab_protocol_sha256": sha256(repo_file.read_bytes()).hexdigest(),
        "grid_protocol_sha256": sha256(args.protocol.read_bytes()).hexdigest(), "reports": reports,
        "common": standard, "cross_validation": cross, "superiority": sup, "sector_rotation": rotation, "gates": verdict,
        "forward": {"state": "sealed_unobserved", "first_session": protocol["windows"]["H_prospective_first_session"]},
    }
    args.output.mkdir(parents=True, exist_ok=True)
    save_json(args.output / "summary.json", summary)
    raw = (json.dumps(journal, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n").encode()
    (args.output / "journal.json.gz").write_bytes(gzip.compress(raw, mtime=0))
    print(json.dumps({k: {epoch: {mode: out[mode]["return"] for mode in ("base", "stress")}
                          for epoch, out in reports[k].items()} for k in protocol["variants"]}, indent=2))


if __name__ == "__main__":
    main()
