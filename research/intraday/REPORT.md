# Market-wide event lab — report

Updated 2026-11-29T22:56:10Z. Data: 733 coins, 2024-11-29 → 2026-11-29 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-03, validation → 2026-08-01, sealed → 2026-11-29 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.514, 95th percentile **2.373**; the real search's best t 1.81.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 4, regime none, window_h 168, z0 4.0 · A | 1628 / 3.32 / +22.3 / 1.04 | 238 / 1.98 / -26.8 / -0.60 | 238 / 1.98 / -34.3 / -0.76 | 217 / 1.81 / -97.8 / -3.82 | 0.8695 | 0.0 | 107 / 0.579 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2201 / 4.49 / +14.3 / 1.01 | 213 / 1.77 / -37.1 / -0.88 | 213 / 1.77 / -44.6 / -1.05 | 155 / 1.29 / -35.0 / -1.05 | 0.756 | 0.0 | 115 / 0.709 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1488 / 3.04 / +55.7 / 1.81 | 181 / 1.51 / +27.1 / 0.44 | 181 / 1.51 / +19.6 / 0.32 | 125 / 1.04 / +20.9 / 0.69 | 0.1125 | 0.0001 | 108 / 0.319 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1876 / 3.83 / +28.0 / 1.03 | 360 / 3.0 / +35.0 / 0.75 | 360 / 3.0 / +24.5 / 0.52 | 375 / 3.12 / +10.2 / 0.31 | 0.732 | 0.0 | 224 / 0.284 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
