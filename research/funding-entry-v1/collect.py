"""Freeze the additional Bybit V5 spot history required by the protocol."""

import json
import runpy
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
OP = runpy.run_path(str(HERE.parent / "funding-economics" / "study.py"))
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")


def collect(out):
    out.mkdir()
    start, end = OP["ms"](2023, 1), OP["ms"](2025, 6)
    capture = OP["capture"]
    with ThreadPoolExecutor(max_workers=len(SYMBOLS)) as pool:
        jobs = {s: pool.submit(capture, out, s, "spot", start, end) for s in SYMBOLS}
        markets = {s: job.result() for s, job in jobs.items()}
    source = {
        "retrieved_at": datetime.now(UTC).isoformat(),
        "endpoint": OP["BASE"],
        "interval_minutes": 60,
        "markets": markets,
    }
    (out / "source.json").write_text(json.dumps(source, indent=2) + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(f"Usage: {sys.argv[0]} <new snapshot directory>")
    collect(Path(sys.argv[1]))
