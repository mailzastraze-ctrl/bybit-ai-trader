# Cameron event lab — Ross Cameron's published rules on Bybit gappers

Updated 2026-11-29T22:21:13+00:00. Pre-registered H9–H11 (`research/cameron/hypotheses/`, docs/ROSS_CAMERON.md). Research only: nothing here trades.

R = profit in units of the risk to the stop, after taker fees, slippage by liquidity and funding. Null models: random entry in the same event windows (95th percentile of 200 replicas) and the fade (short at the same moment).

## Universe: crypto

Coins 833 (closed 318), hourly download ok: True.

| Hypothesis | Period | Events | Trades | Mean R | PF | Win | Daily t / NW | Random p95 | Fade R | Slip ×2 R |
|---|---|---|---|---|---|---|---|---|---|---|
| H9 | history | 5655 | 3084 | -0.383 | 0.57 | 30% | -13.03 / -11.61 | -0.464 | -0.537 | -0.617 |
| H9 | sealed | – | – | closed | – | – | – | – | – | – |
| H10 | history | 5655 | 864 | -0.289 | 0.62 | 30% | -5.87 / -5.5 | -0.241 | -0.295 | -0.440 |
| H10 | sealed | – | – | closed | – | – | – | – | – | – |
| H11 | history | 5655 | 1883 | -0.117 | 0.81 | 36% | -3.96 / -3.85 | -0.184 | -0.260 | -0.241 |
| H11 | sealed | – | – | closed | – | – | – | – | – | – |

**H9 Cameron micro pullback (1m) on crypto gappers** — history only: a direction, not a verdict (the sealed year is still closed)

Criteria: trades_300 ✓, mean_R_positive ✗, daily_t_2.5 ✗, beats_random ✓, beats_fade ✓.

By year (history): 2023 295 tr, -0.561 R; 2024 1322 tr, -0.374 R; 2025 1467 tr, -0.355 R.
By liquidity (history): ≥ $50M 47 tr, -0.071 R; $10–50M 335 tr, -0.225 R; $2–10M 1038 tr, -0.314 R; < $2M 1664 tr, -0.467 R.
Sizing illustration (history, not traded): 0.1% risk → ×0.306, max DD 70%; 1.0% risk → ×0, max DD 100%; 2.5% risk → ×0, max DD 100% (ruin); 10.0% risk → ×0, max DD 100% (ruin).

**H10 Cameron bull flag (5m) on crypto gappers** — history only: a direction, not a verdict (the sealed year is still closed)

Criteria: trades_300 ✓, mean_R_positive ✗, daily_t_2.5 ✗, beats_random ✗, beats_fade ✓.

By year (history): 2023 84 tr, -0.514 R; 2024 380 tr, -0.301 R; 2025 400 tr, -0.230 R.
By liquidity (history): ≥ $50M 12 tr, -0.127 R; $10–50M 91 tr, -0.112 R; $2–10M 281 tr, -0.245 R; < $2M 480 tr, -0.352 R.
Sizing illustration (history, not traded): 0.1% risk → ×0.778, max DD 22%; 1.0% risk → ×0.0747, max DD 93%; 2.5% risk → ×0.0011, max DD 100%; 10.0% risk → ×0, max DD 100% (ruin).

**H11 Cameron high-of-day breakout (1m) on crypto gappers** — history only: a direction, not a verdict (the sealed year is still closed)

Criteria: trades_300 ✓, mean_R_positive ✗, daily_t_2.5 ✗, beats_random ✓, beats_fade ✓.

By year (history): 2023 202 tr, -0.132 R; 2024 841 tr, -0.144 R; 2025 840 tr, -0.086 R.
By liquidity (history): ≥ $50M 35 tr, +0.100 R; $10–50M 207 tr, +0.029 R; $2–10M 668 tr, -0.105 R; < $2M 973 tr, -0.165 R.
Sizing illustration (history, not traded): 0.1% risk → ×0.801, max DD 20%; 1.0% risk → ×0.0946, max DD 91%; 2.5% risk → ×0.0016, max DD 100%; 10.0% risk → ×0, max DD 100% (ruin).

