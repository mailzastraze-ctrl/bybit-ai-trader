"""Reproduce the pinned stage 5 audit without accessing the trading server."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path

from collect import ROOT, stamp
from execution import compare
from portfolio_replay import STAGE4, audit_book, path

HERE = Path(__file__).resolve().parent
DEMO_START = "2026-12-04T18:00:00Z"
START_HOURLY = stamp("2026-12-13T16:00:00Z")
START_ALL = stamp("2026-12-21T16:00:00Z")
END = stamp("2026-12-24T11:00:00Z")
SHADOW_SHA = "bdddf8b3c6581cde7b72a3717e282d0aaf4f8136a617d99637a5d62b5c86d90c"
APPROVAL_SHA = "904596e971e53335af9b896281c22137dbffeebe35353703e6cdd122c1e5f99a"
REGISTRY_SHA = "8315c86ef771400170fa4b1e8e43bfb8f391b6aab7785a5803a40f9254ab0d66"
NATIVE_SHA = "b067fdc956d1ebe7be31a5a479713c075a75137c2b240b3ccf556efa57f5576b"


def digest(file):
    with file.open("rb") as reader:
        return hashlib.file_digest(reader, "sha256").hexdigest()


def load(file):
    return json.loads(file.read_bytes())


def run(shadow, registry, native, approvals):
    hashes = {
        "shadow_sha256": digest(shadow), "approvals_sha256": digest(approvals),
        "registry_sha256": digest(registry) if registry is not None else None, "native_sha256": digest(native),
        "protocol_sha256": digest(HERE / "PROTOCOL.md"),
    }
    if ((hashes["shadow_sha256"], hashes["approvals_sha256"], hashes["native_sha256"])
            != (SHADOW_SHA, APPROVAL_SHA, NATIVE_SHA) or hashes["registry_sha256"] not in (None, REGISTRY_SHA)):
        raise ValueError("Input differs from the pinned stage 5 snapshots")
    state, manifest = load(shadow), load(approvals)
    markets = json.loads(gzip.decompress(native.read_bytes()))
    if stamp(state["end"]) != END or markets["end_ms"] != END:
        raise ValueError("Input calendar differs from the registered window")
    cohort = {r["id"]: r for r in state["strategies"] if r["group"] == "C"}
    active = {r["pair"]: tag for tag, r in cohort.items()}
    if len(cohort) != 11 or active != manifest["approved"]:
        raise ValueError("Frozen roster and Demo approvals differ")
    hourly = [tag for tag, r in cohort.items() if r["timeframe"] != "15m"]
    if (len(hourly) != 10 or set(cohort) - set(hourly) != {"atlas-sol-eff8-v1"}
            or any(stamp(cohort[key]["frozen"]) != START_HOURLY for key in hourly)
            or stamp(cohort["atlas-sol-eff8-v1"]["frozen"]) != START_ALL):
        raise ValueError("Frozen roster does not match the clock split")
    stress = load(STAGE4 / "protocol-v1.json")
    models, coverage = {}, {}
    for label, costs in (("base", None), ("stress", stress)):
        by_id = {}
        for tag, row in cohort.items():
            source = markets["markets"][row["pair"]]
            by_id[tag] = path(row, source, END, costs)
            if costs is None:
                coverage[tag] = {
                    "candles": len(source["candles"]), "funding_events": len(source["funding"]),
                    "missing_ms": source["missing_ms"],
                    "largest_curve_reconciliation_error_pp": by_id[tag].max_daily_error_pp,
                }
        models[label] = {
            "ten_hourly": audit_book({k: by_id[k] for k in hourly}, START_HOURLY, END),
            "eleven_common": audit_book(by_id, START_ALL, END),
        }
    return {
        "inputs": hashes, "roster": {tag: r["coin"] for tag, r in cohort.items()},
        "coverage": coverage, "execution": compare(registry, cohort, DEMO_START, END) if registry is not None else None,
        "portfolio": models,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--registry", type=Path, help="private, uncompressed backup from run 51584076248")
    shadow_dir = ROOT / "research" / "shadow-book"
    archive = shadow_dir / "archive.json"
    parser.add_argument("--shadow", type=Path, default=archive if archive.exists() else shadow_dir / "state.json")
    parser.add_argument("--approvals", type=Path, default=ROOT / "config" / "demo-approvals.json")
    parser.add_argument("--native", type=Path, default=HERE / "native.json.gz")
    args = parser.parse_args()
    output = run(args.shadow, args.registry, args.native, args.approvals)
    with args.output.open("x") as file:
        file.write(json.dumps(output, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
