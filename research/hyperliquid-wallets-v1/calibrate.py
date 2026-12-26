"""Recover earlier training events for the highest historical rank, once."""

import argparse
import json
from pathlib import Path

from fetch import SPEC, ReadBudget, fills, signal_history, timestamp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    state = json.loads(args.snapshot.read_text())
    top = SPEC["historical_wallets"][0]["id"]
    row = state["cohorts"][top]
    start = timestamp("2025-05-01T00:00:00Z")
    end = state["start"]
    try:
        source, pages = fills(row["address"], start, end, ReadBudget(), 6)
        events, gaps = signal_history(source, SPEC["markets"])
        row["calibration"] = {
            "start": start, "end": end, "pages": pages, "fills": len(source), "gaps": dict(gaps),
            "transitions": events if not gaps else [],
        }
    except (OSError, ValueError, KeyError) as error:
        row["calibration"] = {"start": start, "end": end, "error": str(error), "transitions": []}
    args.snapshot.write_text(json.dumps(state, indent=2) + "\n")
    print({k: v for k, v in row["calibration"].items() if k != "transitions"})
    print("early open or flip observations",
          sum(changed and side != 0 for _, _, side, changed in row["calibration"]["transitions"]))


if __name__ == "__main__":
    main()
