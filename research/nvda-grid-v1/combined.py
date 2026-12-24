"""Apply the search correction jointly to both registered NVDA entry cohorts."""

import argparse
import gzip
import json
import sys
from pathlib import Path

import numpy as np
from collect import calendar, registered

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from examination import autolab  # noqa: E402

from intraday.stats import spa  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("simultaneous", type=Path)
    parser.add_argument("staged", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    protocol = registered(HERE / "protocol-staged.json")
    originals = [json.loads((directory / "summary.json").read_bytes()) for directory in (args.simultaneous, args.staged)]
    first, second = originals
    if first["windows"] != second["windows"] or first["snapshot"]["uncompressed_sha256"] != second["snapshot"]["uncompressed_sha256"]:
        raise ValueError("Joint correction requires the identical observed calendar and snapshot")
    all_dates = first["windows"]["T"] + first["windows"]["V"]
    ordinal = {day: i for i, (day, _, _) in enumerate(
        row for row in calendar(protocol) if row[0] not in protocol["calendar"]["exclude_after_earnings"]
    )}
    tv = {}
    v = {"base": {}, "stress": {}}
    for label, directory in (("same_bar", args.simultaneous), ("staged", args.staged)):
        data = json.loads(gzip.decompress((directory / "journal.json.gz").read_bytes()))
        for name, windows in data.items():
            if name.split("@")[0] not in protocol["variants"]:
                continue
            label_name = f"{label}/{name}"
            tv[label_name] = np.asarray([row["log_return"] for epoch in ("T", "V") for row in windows[epoch]["base"]])
            for mode in v:
                v[mode][label_name] = [row["log_return"] for row in windows["V"][mode]]
    if len(tv) != protocol["exams"]["cross_cohort"]["trials"]:
        raise ValueError("The joint test is missing one or more of the 24 registered trials")
    joint = autolab(tv, [ordinal[day] for day in all_dates], protocol)
    cfg = protocol["exams"]["spa"]
    group_spa = {}
    for mode, outcomes in v.items():
        keys = list(outcomes)
        matrix = np.asarray(list(outcomes.values()))
        group_spa[mode] = {
            str(block): {
                key: spa(matrix, B=cfg["draws"], seed=cfg["seed"], mean_block=block, selected=keys.index(key))
                for key in keys if "@" not in key
            }
            for block in cfg["block_lengths"]
        }
    summary = {
        "historical": True, "trials": len(tv), "windows": first["windows"],
        "correction": joint, "spa": group_spa, "family": "Both entry interpretations and all fixed step perturbations",
    }
    args.output.write_text(json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
