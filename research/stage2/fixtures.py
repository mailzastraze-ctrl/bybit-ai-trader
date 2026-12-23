"""Generate paired synthetic OHLCV with a known conditional return."""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

BAR_MS = 900_000
DAYS = 576
START = int(datetime(2023, 10, 27, tzinfo=timezone.utc).timestamp() * 1000)
# Rounded Bybit linear turnover median and hourly close-to-close volatility.
# Calibration window: 30 days ending near 2026-12-22 02:00 UTC.
PROFILES = {
    "BTCUSDT": (5_540_000_000, .0084, .1),
    "ETHUSDT": (1_850_000_000, .0088, .01),
    "SOLUSDT": (396_000_000, .0088, .001),
}
DESIGNS = {
    "pilot": (72, 120, .0014),
    "dense": (24, 56, .0022),
}


def make(out, design):
    gap_low, gap_high, strength = DESIGNS[design]
    effects = {"null": 0., "continuation": strength, "reversal": -strength}
    out.mkdir(parents=True, exist_ok=True)
    n = DAYS * 96
    stamp = START + np.arange(n) * BAR_MS
    cases = []
    for i, (symbol, (daily_turnover, hourly_sigma, tick)) in enumerate(PROFILES.items()):
        for seed in (71, 103, 207, 311):
            rng = np.random.default_rng(seed if design == "pilot" else np.random.SeedSequence([seed, i]))
            regime = np.repeat(rng.choice([.6, 1., 1.5], n // 96), 96)
            noise = rng.normal(0, hourly_sigma / 2, n) * regime
            wiggle = rng.uniform(.06, .22, n) * hourly_sigma
            turnover = daily_turnover / 96 * rng.lognormal(-.125, .5, n)
            # Space cues out so their six-hour outcomes cannot overlap. Direction is an independent fair sign.
            cue = np.zeros(n)
            carry = np.zeros(n)
            hour = 36
            while (hour + 7) * 4 < n:
                bar = hour * 4 + 3
                direction = rng.choice([-1, 1])
                cue[bar] = .021 * direction
                carry[bar + 1:bar + 25] = direction
                hour += int(rng.integers(gap_low, gap_high))
            for case, effect in effects.items():
                close = 100 * np.cumprod(1 + noise + cue + effect * carry)
                opened = np.r_[100, close[:-1]]
                rows = np.column_stack((stamp, opened, np.maximum(opened, close) * (1 + wiggle),
                                        np.minimum(opened, close) * (1 - wiggle), close,
                                        turnover / opened, turnover))
                key = f"{symbol}-{seed}-{case}"
                binary = out / (key + ".f64")
                rows.astype("<f8", copy=False).tofile(binary)
                hour = rows.reshape(-1, 4, 7)
                hourly = dict(zip("tohlcv", [hour[:, 0, 0], hour[:, 0, 1], hour[:, :, 2].max(1),
                                              hour[:, :, 3].min(1), hour[:, -1, 4], hour[:, :, 5].sum(1)]))
                (out / (key + ".json")).write_text(json.dumps({k: v.tolist() for k, v in hourly.items()}))
                cases.append({"key": key, "symbol": symbol, "seed": seed, "scenario": case,
                              "tick": tick, "design": design, "expected_move_bps_per_bar": 10_000 * effect,
                              "sha256": hashlib.sha256(binary.read_bytes()).hexdigest()})
    (out / "cases.json").write_text(json.dumps(cases, indent=2) + "\n")


if __name__ == "__main__":
    make(Path(sys.argv[1]), sys.argv[2])
