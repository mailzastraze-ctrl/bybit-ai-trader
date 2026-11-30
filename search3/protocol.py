"""The registered protocol of «Поиск v3» (two rounds with ChatGPT, owner's go 30.11.2026). Written once to
`research/search3/protocol.json` before any run; a later run with a different protocol refuses (`spec_changed`)."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "research/search3/protocol.json"
DAY_MS = 86_400_000


def ms(s: str) -> int:
    return int(datetime.fromisoformat(s).replace(tzinfo=UTC).timestamp() * 1000)


F0 = ms("2026-12-01T00:00:00")          # forward start; retro dates are F0 − 21 k
WINDOW_DAYS = 21
RETRO = 26                               # ≈ 1.5 years of dates
SEALED_K = (1, 2, 3)                     # the last three retro windows stay closed until the choices are written
FORWARD_EVAL = ms("2027-02-23T00:00:00")  # F0 + 84 days = 4 forward windows
EXT = ms("2023-08-01T00:00:00")          # the grid: history before this date only for the winner's external run

PROTOCOL = {
    "name": "search3",
    "registered": "2026-11-30",
    "owner_go": "«Делай весь патч и сразу деплой» (30.11.2026)",
    "question": "Does the frozen selection procedure earn after costs at ≥ 1–3 entries a day; does any of 2 000 market-wide "
                "2h–12h configurations beat luck",
    "exam": {
        "procedure": "screen.js swingTask exactly as the universe screen (10 rules × 2h/4h/6h/12h, 500 random draws, seven "
                     "checks, own coin only) on the coin's last 1 200 days of 2h candles before the date (4h–12h built from 2h); "
                     "eligible: ≥ 900 days of candles before the date and a candle in the 2 days before it",
        "schedule": {"forward_start": F0, "window_days": WINDOW_DAYS, "retro_windows": RETRO, "sealed_windows": list(SEALED_K)},
        "selections": {"S0": "per coin the passer with the highest yearly return ÷ max drawdown × R² (universe desk_score), "
                             "profitable on its search years",
                       "S3": "the 50 unique best passers by S0 score over all coins → each on every eligible coin before the "
                             "date (engine costs, realized by exit day) → the highest pooled Newey–West t; traded only on coins "
                             "where the pair passes the per-configuration checks (screen.js fixedTask)"},
        "bases": {"random": "one random S0-eligible passer per coin for the whole window, 100 full portfolio runs, mean daily "
                            "P&L", "cash": "no trades", "s3_control": "a random one of the same 50, 100 runs"},
        "portfolio": "equal notional 1/80, ≤ 80 open, ≤ 40 per side, one position per coin; a position lives by its own rules "
                     "across a window boundary and blocks the coin's new pick until it closes",
        "costs": "out of sample: 5.5 bp taker per side + slippage per side by the entry day's liquidity bucket (trailing 30-day "
                 "median daily turnover, known the day before): A ≥ $50M 2 bp, B ≥ $10M 5, C ≥ $2M 10, D 25; funding at its "
                 "settlements; stress × 1.5 on fees and slippage",
        "statistics": "paired daily difference of portfolio P&L incl. days without trades; Newey–West t (lag 4(T/100)^(2/9)); "
                      "stationary block bootstrap (Politis–White block) for p and the bp-per-trade interval; MDE = 2.84 × SE",
        "verdict": "S can select if, on the open windows AND on the sealed windows, its daily P&L beats the random base and "
                   "cash with t ≥ 2; Holm over S0 and S3 at 5 % on the open stage",
        "nulls": "none in the exam itself: the inference is the out-of-sample paired comparison",
    },
    "grid": {
        "configs": 2000,
        "groups": {"main": "10 rules × 4 TF × 4 masks (none / trend EMA 200 / high volatility / trend + volatility) × 2 exits × "
                           "5 window scales {0.5, 0.75, 1, 1.5, 2} of the textbook defaults",
                   "single": "10 × 4 × 5 single filters (EU+US session, no weekend, no macro event ±2 h, long only, short only), "
                             "defaults, trend rules trend exit / reversal rules target exit",
                   "regime": "10 × 4 × 3 (ADX trend, ADX range, BTC above/below EMA 200)",
                   "trend": "stand-alone trend entry × 4 TF × 2 exits × 5 EMA lengths × 2 forms (cross with the slope / slope turn)"},
        "exits": {"trend": "stop 2.5 ATR, no target, trail 3 ATR", "target": "stop 2 ATR, target 2R, no trail"},
        "universe": "point in time: every crypto USDT perpetual incl. closed; entries only ≥ 180 days after the first candle and in "
                    "bucket A–C (≥ $2M a day, known the day before)",
        "periods": {"external": f"before {EXT} (2023-08-01): the winner's external run only", "search": "2023-08-01 → T − 240 days",
                    "validation": "120 days", "sealed": "the last 120 days, opened after choices.json"},
        "statistic": "Newey–West t of the configuration's daily portfolio P&L on the search period (≥ 60 trades, mean > 0)",
        "gates": {"G1": "the real search's best t > the 95th percentile of the best t of 200 full null-world searches",
                  "G2": "validation: Newey–West t ≥ 2, mean net bp per trade > 0, and > 0 with costs × 1.5",
                  "G3": "Hansen SPA over all 2 000 configurations (stationary bootstrap, B = 2 000): p ≤ 0.05",
                  "G4": "Deflated Sharpe ≥ 0.95 against the null worlds' trials (variance and mean best Sharpe)",
                  "G5": "≥ 20 coins, no coin > 25 % of the profit; on search and on validation separately the P&L stays > 0 "
                        "without the best coin cluster (1 − Pearson of daily log returns, average linkage, k = 8, ≥ 120 common "
                        "days in the search period, younger coins one extra cluster) and without the best UTC month",
                  "G6": "sealed: P&L > 0, also without the best cluster and without the best month",
                  "G7": "external (before 2023-08-01, point-in-time coins): ≥ 60 trades and P&L > 0"},
        "null_worlds": 200,
        "null_model": "every 2h candle's move mirrored around the coin's average with one random sign per timestamp for all coins",
        "calibration": {"strategy": "EMA cross 12/26, 4h, trend exit, no filter, every coin", "shift": "after every executable "
                        "signal the next 12 4h bars move in the trade's direction by X bp + the round trip's cost; later signals "
                        "recomputed", "levels_bp": {"0": 20, "20": 250, "50": 20}, "power": "share of planted worlds where the "
                        "whole gate chain confirms"},
    },
    "forward": {"start": F0, "windows_days": WINDOW_DAYS, "evaluation": FORWARD_EVAL,
                "hypotheses": {"S0": "S0 beats the random base and cash (intersection: p = max of both)",
                               "S3": "the same for S3", "G": "the grid winner's daily P&L > 0 from its first window after the choice"},
                "multiplicity": "Holm over S0, S3, G at 5 %",
                "rule": "picks of every forward date frozen in research/search3/forward/ the first run after the date, never "
                        "recomputed"},
}


def windows(now_ms: int | None = None) -> list[dict]:
    """Retro windows k = RETRO … 1 (anchor F0 − 21 k) and forward windows j = 0, 1, … (k = −j) whose date has passed."""
    out = []
    for k in range(RETRO, 0, -1):
        a = F0 - k * WINDOW_DAYS * DAY_MS
        out.append({"k": k, "anchor": a, "end": a + WINDOW_DAYS * DAY_MS, "stage": "sealed" if k in SEALED_K else "open"})
    j = 0
    while now_ms is not None and F0 + j * WINDOW_DAYS * DAY_MS <= now_ms:
        a = F0 + j * WINDOW_DAYS * DAY_MS
        out.append({"k": -j, "anchor": a, "end": a + WINDOW_DAYS * DAY_MS, "stage": "forward"})
        j += 1
    return out


def grid_configs() -> list[dict]:
    out = subprocess.run(["node", "-e", "console.log(JSON.stringify(require('./screener/s3lib.js').gridConfigs()))"],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def spec() -> dict:
    cfg = grid_configs()
    h = hashlib.sha256(json.dumps([PROTOCOL, [[c["id"], c["rule"], c["tf"], c["params"], c["filters"], c["exit"]] for c in cfg]],
                                  sort_keys=True).encode()).hexdigest()
    return {**PROTOCOL, "spec_hash": h, "grid_list": [[c["id"], c["rule"], c["tf"], c["params"], c["mask"], c["exit"]] for c in cfg]}


def check(write: bool = False) -> dict:
    """The protocol on disk must match the code; `write` registers it the first time."""
    cur = spec()
    if not FILE.exists():
        if not write:
            raise SystemExit("protocol not registered")
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps(cur, indent=1, ensure_ascii=False))
        return cur
    reg = json.loads(FILE.read_text())
    if reg.get("spec_hash") != cur["spec_hash"]:
        raise SystemExit("spec_changed: the protocol in the code differs from research/search3/protocol.json")
    return reg
