# Market-wide event lab — report

Updated 2026-12-01T11:49:43Z. Data: 733 coins, 2024-11-29 → 2026-12-01 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-05, validation → 2026-08-03, sealed → 2026-12-01 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.508, 95th percentile **2.36**; the real search's best t 1.777.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3331 / 6.78 / +27.1 / 1.06 | 662 / 5.52 / -22.0 / -0.66 | 662 / 5.52 / -32.5 / -0.96 | 553 / 4.61 / +32.3 / 0.84 | 0.858 | 0.0 | 288 / 0.207 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2191 / 4.46 / +14.8 / 1.05 | 211 / 1.76 / -31.4 / -0.75 | 211 / 1.76 / -38.9 / -0.93 | 155 / 1.29 / -46.4 / -1.28 | 0.733 | 0.0 | 114 / 0.644 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1471 / 2.99 / +55.3 / 1.78 | 182 / 1.52 / +21.8 / 0.32 | 182 / 1.52 / +14.3 / 0.21 | 124 / 1.03 / +28.6 / 0.79 | 0.114 | 0.0 | 106 / 0.328 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1874 / 3.81 / +32.2 / 1.17 | 363 / 3.02 / +14.4 / 0.31 | 363 / 3.02 / +3.9 / 0.08 | 373 / 3.11 / +9.3 / 0.25 | 0.651 | 0.0 | 223 / 0.282 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
