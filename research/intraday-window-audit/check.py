"""Repeat the boundary and G1 calibration checks on three frozen native markets."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from aitrader.research.universe import series_file
from intraday import events, lab, panel

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "structural-v1" / "bybit"
COINS = ("BTC", "ETH", "SOL")
START = int(datetime(2024, 12, 1, tzinfo=UTC).timestamp() * 1000)
END = int(datetime(2026, 12, 1, tzinfo=UTC).timestamp() * 1000)
KINDS = {"trade": "1h", "funding": "funding"}


def source_rows(manifest, symbol, kind):
    spec = manifest["markets"][symbol + "USDT"]["feeds"][kind]
    raw = gzip.decompress((SOURCE / "snapshot" / spec["file"]).read_bytes())
    if hashlib.sha256(raw).hexdigest() != spec["json_sha256"]:
        raise ValueError(f"Snapshot checksum mismatch: {spec['file']}")
    return [r for r in json.loads(raw) if START <= r[0] < END]


def main(out):
    out.mkdir()
    cache = out / "cache"
    cache.mkdir()
    manifest = json.loads((SOURCE / "snapshot.json").read_bytes())
    for symbol in COINS:
        for kind, suffix in KINDS.items():
            cols = ("t", "o", "h", "l", "c", "v", "turnover") if kind == "trade" else ("t", "r")
            rows = source_rows(manifest, symbol, kind)
            cols_data = {k: list(column) for k, column in zip(cols, zip(*rows, strict=True), strict=True)}
            if kind == "trade" and cols_data["t"] != list(range(START, END, panel.H)):
                raise ValueError(f"Missing hour in {symbol}")
            (cache / series_file(f"{symbol}/USDT:USDT", suffix)).write_text(json.dumps(cols_data))
    p = panel.load(cache, [{"pair": f"{s}/USDT:USDT", "symbol": s + "USDT"} for s in COINS])
    cfgs = [c for c in events.configs() if c.hyp in ("REV", "MOM", "FUND")]
    boundaries = lab.periods(len(p.t))
    f = events.features(p)
    crossers = {"search": 0, "validation": 0}
    for c in cfgs:
        whole = events.simulate(c, f, p, (0, len(p.t)))
        for name in crossers:
            start, end = boundaries[name]
            crossers[name] += int(((start <= whole.t) & (whole.t < end) & (whole.exit_t >= end)).sum())
    rep = lab.run(p, out, nulls=200, workers=4, cfgs=cfgs)
    (out / "audit.json").write_text(json.dumps({
        "source_sha256": hashlib.sha256((SOURCE / "snapshot.json").read_bytes()).hexdigest(),
        "symbols": COINS, "cross_boundary_trades_in_continuous_replay": crossers,
        **{k: rep[k] for k in ("data", "search", "null", "calibration", "confirmed")},
    }, indent=1) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    main(cli.parse_args().out)
