"""Recompute trial counts, Deflated Sharpe and outcome totals from the archived journal."""

import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path
from statistics import NormalDist

NORMAL = NormalDist()
EULER = 0.5772156649015329
TOLERANCE = 1e-6  # The runner uses approximations for the normal CDF and its inverse.


def dsr(moments, trials, variance):
    n, mean, sd = (moments[k] for k in ("n", "mean", "sd"))
    if n < 10 or sd <= 0:
        return 0.0
    sr = mean / sd
    expected_max = 0.0
    if trials > 1:
        expected_max = (
            (1 - EULER) * NORMAL.inv_cdf(1 - 1 / trials)
            + EULER * NORMAL.inv_cdf(1 - 1 / (trials * math.e))
        )
    benchmark = math.sqrt(variance) * expected_max
    variance_of_sr = max(
        1e-12, 1 - moments["skew"] * sr + (moments["kurt"] - 1) / 4 * sr**2
    )
    return NORMAL.cdf((sr - benchmark) * math.sqrt((n - 1) / variance_of_sr))


def close(left, right, tolerance=TOLERANCE):
    if left is None or right is None:
        assert left is right, (left, right)
    else:
        assert abs(left - right) <= tolerance, (left, right)


def audit_asset(asset, summary, threshold):
    audit = asset["dsrAudit"]
    recs = asset["recs"]
    start = [r for r in recs if r["grp"] != "ablate"]
    evaluated = sum("r0" in r for r in start)
    historical = audit["archive"]

    n, s, s2 = (audit["initial"][key] for key in ("n", "s", "s2"))
    for r in start:
        if "r1" in r:
            value = r["r1"]["sharpe"] / math.sqrt(365)
            n += 1
            s += value
            s2 += value * value
    assert n == audit["training"]["n"]
    close(s, audit["training"]["s"], 1e-10)
    close(s2, audit["training"]["s2"], 1e-10)
    variance = max(1e-8, (s2 - s * s / n) / (n - 1)) if n > 1 else 1 / 365
    close(variance, audit["srVar"], 1e-12)

    base = audit["priorNeighbors"] + audit["reserve"]
    stock_n = max(n, max(audit["initial"]["n"], historical["r0"]) + base + evaluated)
    complete_n = max(n, max(audit["initial"]["n"], historical["trials"]) + base + len(start))
    assert evaluated == audit["newR0"] and len(start) == audit["newBeforeAblations"]
    neighbors = sum(len(r.get("neighborLog", ())) for r in recs)
    assert neighbors == asset["neighbor_trials"]
    assert neighbors + len(recs) - len(start) <= audit["reserve"]
    assert stock_n == summary["stock_trials"] and complete_n == summary["full_trials"]
    assert len(recs) == len({r["k"] for r in recs})
    assert sum(r["primary"] for r in recs) == summary["primary"]

    scored, passed_v = [], []
    for r in recs:
        if r["stage"] < 2:
            continue
        m = r["dsrAudit"]
        legacy = dsr(m["legacy"], n, variance)
        stock = min(legacy, dsr(m["aligned"], stock_n, variance))
        full = min(stock, dsr(m["aligned"], complete_n, variance))
        assert r["dsr"]["trials"] == stock_n and r["dsr"]["training_sharpes"] == n
        close(r["dsr"]["p"], stock)
        close(m["full"], full)
        scored.append((r, stock, full))
        if not {"V trades", "V profit"}.intersection(r["r2fails"]):
            passed_v.append((r, stock, full))
    counts = {
        "trials": len(recs),
        "blind": sum(r["grp"] == "control" for r in recs),
        "r0": sum("r0" in r for r in recs),
        "r1": len(scored),
        "v": len(passed_v),
        "v_stress": sum("cost stress" not in r["r2fails"] for r, _, _ in passed_v),
        "r2": sum(r["stage"] >= 3 for r, _, _ in scored),
        "r2_full": sum(r["stage"] >= 3 and r["dsrAudit"]["full"] >= threshold for r, _, _ in scored),
    }
    for key, count in counts.items():
        assert summary[key] == count, (asset["pair"], key, count, summary[key])
    for label, cohort in (("", scored), ("_after_v", passed_v)):
        close(max((row[1] for row in cohort), default=None), summary["max_dsr" + label])
        close(max((row[2] for row in cohort), default=None), summary["max_full_dsr" + label])
    return counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    outcome = json.loads((args.run_dir / "result.json").read_bytes())
    frozen = json.loads((args.run_dir / "frozen-before-H.json").read_bytes())
    archive = (args.run_dir / "trials.json.gz").read_bytes()
    assert outcome["trial_sha256"] == frozen["trial_sha256"] == hashlib.sha256(archive).hexdigest()
    assert outcome["arms"] == frozen["arms"] and outcome["decision"] == frozen["decision"]
    trial_arms = json.loads(gzip.decompress(archive))["trials"]
    spec = outcome["spec"]
    for name, arm in trial_arms.items():
        totals = outcome["arms"][name]
        assert sorted(a["pair"] for a in arm) == sorted(totals["per_asset"])
        audited = [
            audit_asset(asset, totals["per_asset"][asset["pair"]], spec["criteria"]["r2_dsr"])
            for asset in arm
        ]
        for key in audited[0]:
            assert totals[key] == sum(row[key] for row in audited), (name, key)
        assert totals["primary"] == spec["budget"] and totals["blind"] == spec["blind"]
        print(name, {key: totals[key] for key in (
            "primary", "blind", "trials", "r1", "v", "v_stress", "r2", "r2_full", "max_full_dsr"
        )})
    for reserved in frozen["reservations"]:
        for name in reserved["arms"]:
            assert any(
                r["k"] == reserved["k"] and r["stage"] >= 3
                and r["dsrAudit"]["full"] >= spec["criteria"]["r2_dsr"]
                for a in trial_arms[name] for r in a["recs"]
            )
    print("Trial counts, DSR, outcome totals and H eligibility verified")


if __name__ == "__main__":
    main()
