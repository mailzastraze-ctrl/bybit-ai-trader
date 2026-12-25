"""Run the unchanged grid families on equity and full native histories."""

import argparse
import copy
import gzip
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parent / "nvda-grid-v1"
sys.path[:0] = [str(ORIGINAL), str(HERE.parents[1])]
from collect import registered  # noqa: E402
from examination import autolab, cross_validation, pass_pf  # noqa: E402
from replay import panel  # noqa: E402
from run import calendar_log, metrics, simulate  # noqa: E402
from sources import (  # noqa: E402
    MINUTE,
    PROTOCOL,
    EquitySessions,
    Series,
    exchange_schedule,
    release_dates,
    settings,
)

from intraday.stats import blocked_max_p, spa  # noqa: E402

MODES = ("base", "stress")
COHORTS = {"same_bar": "protocol.json", "staged": "protocol-staged.json"}


def canonical(obj, path):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def between(sessions, limits):
    return [row for row in sessions if limits[0] <= row.date < limits[1]]


def build_data(directory, desired):
    equity = PROTOCOL["equity"]
    start, end = equity["windows"]["T"][0], equity["windows"]["historical_2023_plus"][1]
    equity_schedule = exchange_schedule(start, end)
    soxx = Series(directory / "SOXX.parquet", "SOXX")
    releases = release_dates(directory)
    equity_payload = None
    if "equity" in desired:
        nvda = Series(directory / "NVDA.parquet", "NVDA")
        nvda.undo_split_adjustment(equity_schedule)
        equity_payload = {
            "sessions": EquitySessions(equity_schedule, nvda, soxx), "funding": [],
            "first_margin_tier": {"maintenanceMargin": "0.005"},
        }
        yield ("equity", equity_payload, equity_schedule, settings(equity_schedule, start, end, releases, True, True),
               {"provider": equity["source"], "revision": equity["revision"], "trade": nvda.metadata(), "sector": soxx.metadata()})
    if "native" in desired:
        cfg = PROTOCOL["native"]
        start, end = cfg["launch_utc"][:10], cfg["data_end_exclusive"]
        schedule = exchange_schedule(start, end)
        raw = gzip.decompress((directory / "native.json.gz").read_bytes())
        source = json.loads((directory / "native-source.json").read_bytes())
        if hashlib.sha256(raw).hexdigest() != source["uncompressed_sha256"]:
            raise ValueError("The saved Bybit inputs differ from the source manifest")
        payload = json.loads(raw)
        native_start = cfg["sector_perp_launch_utc"][:10]
        for day, first, last in schedule:
            if day < native_start:
                payload["sessions"][day]["sector"] = soxx.sector_bars(first, last)
        yield ("native", payload, schedule, settings(schedule, start, end, releases, True, False),
               {**source, "early_sector": soxx.metadata(), "regular_session_listing": cfg["launch_utc"]})


def coverage(sessions, schedule, config, excluded, windows):
    after_release = set(config["calendar"]["exclude_after_earnings"])
    counts = {}
    for name, (a, b) in windows.items():
        eligible = [day for day, _, _ in schedule if a <= day < b and day not in after_release]
        observed = between(sessions, (a, b))
        expected, fresh = 0, 0
        for row in observed:
            offsets = range(35 * MINUTE, row.end - row.start - 30 * MINUTE, 5 * MINUTE)
            expected += len(offsets)
            fresh += sum(offset in row.sector for offset in offsets)
        counts[name] = {
            "scheduled": len(eligible), "complete_Nvda_sessions": len(observed),
            "missing_sessions": {d: causes for d, causes in excluded.items() if a <= d < b and d not in after_release},
            "calendar_exclusions": sorted(d for d in after_release if a <= d < b),
            "fresh_sector_pairs": fresh, "eligible_sector_pairs": expected,
            "fresh_share": fresh / expected if expected else 0,
            "session_coverage": len(observed) / len(eligible) if eligible else 0,
        }
    return counts


def variants_for(cohorts):
    return {
        f"{label}/{name}" + (f"@{step:g}" if step != 1 else ""): (config, name, step)
        for label, config in cohorts.items() for name in config["variants"]
        for step in config["exams"]["sensitivity_step_multipliers"]
    }


def account_book(sessions, trials, maintenance):
    return {
        label: {mode: simulate(sessions, config, name, step, mode, maintenance) for mode in MODES}
        for label, (config, name, step) in trials.items()
    }


def annual_from_book(sessions, entries):
    by_year = {}
    for i, row in enumerate(sessions):
        by_year.setdefault(row.date[:4], []).append(i)
    return {year: metrics([entries[i] for i in indices]) for year, indices in by_year.items()}


def packed_metrics(book):
    return {name: {mode: metrics(days) for mode, days in pair.items()} for name, pair in book.items()}


def return_vectors(books, names, modes):
    return {
        mode: {k: np.concatenate([calendar_log(books[period][k][mode]) for period in names]) for k in books[names[0]]}
        for mode in modes
    }


def spa_exam(vectors, active, config):
    spa_cfg = config["exams"]["spa"]
    keys = list(active)
    notes = {}
    for mode, vector in vectors.items():
        pnl = np.asarray([vector[key] for key in keys])
        notes[mode] = {}
        for block in spa_cfg["block_lengths"]:
            options = {"B": spa_cfg["draws"], "seed": spa_cfg["seed"], "mean_block": block}
            notes[mode][str(block)] = {
                key: spa(pnl, **options, selected=keys.index(key)) for key in keys if "@" not in key
            }
    stress = np.asarray([vectors["stress"][key] for key in keys])
    notes["stress_joint_sign_flip"] = {
        key: blocked_max_p(stress, keys.index(key), blocks=10, gap=2) for key in keys if "@" not in key
    }
    return notes


def folds_by_rule(dates, vec, cohorts):
    output = {}
    for label, conf in cohorts.items():
        args = {}
        for mode in MODES:
            source = vec[mode]
            args[mode] = {"cash": source["cash"], **{name: source[f"{label}/{name}"] for name in conf["variants"]}}
        output[label] = cross_validation(dates, args["base"], args["stress"], conf)
    return output


def numerical_gates(venue, all_cuts, full, samples, variants, stats, config, ordinary):
    repo = json.loads((HERE.parent / "auto/protocol.json").read_bytes())["rungs"]
    result = {}
    for key in variants:
        if "@" in key:
            continue
        train = all_cuts["T"][key]["base"]
        val = all_cuts["V"][key]["base"]
        stress = all_cuts["V"][key]["stress"]
        recent_label = next(cut for cut in all_cuts if cut.startswith("historical"))
        recent = all_cuts[recent_label][key]["stress"]
        full_base, full_stress = full[key]["base"], full[key]["stress"]
        pbo = stats["pbo"].get("pbo")
        dsr = stats["variants"][key]["dsr"]
        thirds = np.array_split(np.asarray(samples["T"][key]["base"], dtype=object), 3)
        late = metrics(list(thirds[-1]))
        r1 = repo["R1"]
        result[key] = {
            "R0": late["trades"] >= repo["R0"]["trades"] and late["return"] > 0 and pass_pf(late, repo["R0"]["pf"]),
            "R1": (train["trades"] >= r1["trades"] and train["return"] > 0 and pass_pf(train, r1["pf"])
                   and train["drawdown"] <= r1["dd"] / 100 and all(calendar_log(period).sum() > 0 for period in thirds)),
            "V_min_trades": val["trades"] >= repo["R2"]["trades"],
            "V_profit_factor": pass_pf(val, config["exams"]["additional_gate"]["min_validation_trade_pf"]),
            "max_drawdown_12_percent": val["drawdown"] <= config["exams"]["additional_gate"]["max_validation_drawdown"],
            "100_full_trades": full_base["trades"] >= config["exams"]["additional_gate"]["min_total_closed_cycles"],
            "full_stress_positive": full_stress["return"] > 0,
            "V_stress_positive": stress["return"] > 0,
            "last_historical_stress_positive": recent["return"] > 0,
            "V_spa_at_all_lengths": all(depth[key]["p_selected"] <= 0.05 for depth in ordinary["V"]["stress"].values()),
            "V_sign_flip_corrected": ordinary["V"]["stress_joint_sign_flip"][key] <= 0.05,
            "pbo": pbo is not None and pbo <= repo["R2"]["pbo_max"],
            "dsr": dsr is not None and dsr["dsr"] >= repo["R2"]["dsr_tv"],
            "independent_prospective_H": False, "admitted": False, "venue": venue,
        }
    return result


def old_parity(native_payload, maintenance):
    """Reproduce the five-month primary variants from the previous project report."""
    checks = {}
    for label, filename in COHORTS.items():
        original = registered(ORIGINAL / filename)
        sessions, _ = panel(native_payload, original)
        recorded = "same-bar" if label == "same_bar" else "staged"
        reference = json.loads((ORIGINAL / recorded / "summary.json").read_bytes())
        matches, total = 0, 0
        max_difference = 0.0
        for name in original["variants"]:
            for period, limits in original["windows"].items():
                if not isinstance(limits, list):
                    continue
                for mode in MODES:
                    replay = metrics(simulate(between(sessions, limits), original, name, 1, mode, maintenance))
                    expected = reference["reports"][name][period][mode]
                    delta = abs(replay["return"] - expected["return"])
                    max_difference = max(max_difference, delta)
                    matches += replay["trades"] == expected["trades"] and delta < 1e-12
                    total += 1
        checks[label] = {"matched": matches, "total": total, "max_return_deviation": max_difference}
    return checks


def venue_book(venue, payload, schedule, calendar, source):
    metadata = PROTOCOL[venue]
    cohorts = {label: copy.deepcopy(registered(ORIGINAL / filename)) for label, filename in COHORTS.items()}
    for config in cohorts.values():
        config["calendar"] = calendar
        config["windows"] = metadata["windows"]
        config["exams"]["walk_forward"] = metadata["walk_forward"]
        config["exams"]["cpcv"] = PROTOCOL["exam"]["cpcv"]
        if venue == "equity":
            config["inputs"]["scheduled_funding_hours_utc"] = []
    config = cohorts["staged"]
    sessions, excluded = panel(payload, config)
    if not sessions:
        raise ValueError(f"{venue}: no complete sessions")
    maintenance = float(payload["first_margin_tier"]["maintenanceMargin"])
    checks = coverage(sessions, schedule, config, excluded, metadata["windows"])
    trials = variants_for(cohorts)
    models = {**trials, "cash": (config, "cash", 1), "long_3x": (config, "long_3x", 1)}
    split_dates = {key: between(sessions, limits) for key, limits in metadata["windows"].items()}
    books = {key: account_book(split, models, maintenance) for key, split in split_dates.items()}
    full = account_book(sessions, models, maintenance)
    report = {name: packed_metrics(book) for name, book in books.items()}
    total = packed_metrics(full)
    quick = {
        key: {mode: annual_from_book(sessions, rows[mode]) for mode in MODES}
        for key, rows in full.items() if "@" not in key
    }
    joined = split_dates["T"] + split_dates["V"]
    vectors = return_vectors(books, ("T", "V"), MODES)
    ordinal = {day: ix for ix, day in enumerate(row[0] for row in schedule if row[0] not in calendar["exclude_after_earnings"])}
    stats = autolab({k: vectors["base"][k] for k in trials}, [ordinal[s.date] for s in joined], config)
    folds = folds_by_rule([s.date for s in joined], vectors, cohorts)
    significance = {
        cut: spa_exam(return_vectors(books, (cut,), MODES), trials, config)
        for cut in split_dates if cut != "T"
    }
    gates = numerical_gates(venue, report, total, books, trials, stats, config, significance)
    year_returns = {}
    for label, entries in quick.items():
        pieces = entries["stress"]
        year_returns[label] = {"positive": sum(item["return"] > 0 for item in pieces.values()), "years": len(pieces)}

    journal = {
        name: {
            mode: [
                {"date": day.date, "start": entry.start, "end": entry.end, "trades": entry.trades}
                for day, entry in zip(sessions, full[name][mode], strict=True) if entry.trades
            ] for mode in MODES
        } for name in full
    }
    output = {
        "venue": venue, "source": source, "windows": metadata["windows"],
        "first_complete": sessions[0].date, "last_complete": sessions[-1].date,
        "covered_sessions": len(sessions), "coverage": checks,
        "coverage_gate": all(item["session_coverage"] >= 0.9 and item["fresh_share"] >= 0.9 for item in checks.values()),
        "full": total, "annual": quick, "annual_stress_consistency": year_returns, "segments": report,
        "statistical": stats, "cross_validation": folds, "significance": significance, "gates": gates, "admitted": 0,
    }
    if venue == "native":
        output["v1_parity"] = old_parity(payload, maintenance)
        launch = metadata["sector_perp_launch_utc"][:10]
        early = between(sessions, (metadata["launch_utc"][:10], launch))
        early_trials = {k: v for k, v in models.items() if "@" not in k}
        output["before_SOXX_index"] = {
            "sessions": len(early), "period": [metadata["launch_utc"][:10], launch],
            "modeled_with_SOXX_USD": packed_metrics(account_book(early, early_trials, maintenance)),
        }
    output["trial_count"] = len(trials)
    return output, journal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--venue", choices=("equity", "native", "both"), default="both")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    desired = ("equity", "native") if args.venue == "both" else (args.venue,)
    for name, payload, schedule, calendar, source in build_data(args.data, desired):
        result, journal = venue_book(name, payload, schedule, calendar, source)
        canonical(result, args.output / f"{name}.json")
        ledger = json.dumps(journal, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        (args.output / f"{name}-journal.json.gz").write_bytes(gzip.compress(ledger, mtime=0))
        print(json.dumps({"venue": name, "sessions": result["covered_sessions"], "coverage_gate": result["coverage_gate"],
                          "pbo": result["statistical"]["pbo"], "admitted": result["admitted"]}, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
