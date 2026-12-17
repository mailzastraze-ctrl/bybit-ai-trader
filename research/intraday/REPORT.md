# Market-wide event lab — report

Updated 2026-12-17T09:07:22Z. Data: 737 coins, 2024-11-29 → 2026-12-17 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-21, validation → 2026-08-19, sealed → 2026-12-17 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.639, 95th percentile **2.555**; the real search's best t 1.743.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3394 / 6.69 / +28.2 / 1.12 | 602 / 5.02 / -17.7 / -0.58 | 602 / 5.02 / -28.2 / -0.91 | 653 / 5.44 / +23.8 / 0.62 | 0.842 | 0.0 | 286 / 0.185 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2042 / 4.02 / +19.8 / 1.31 | 189 / 1.57 / -28.5 / -0.56 | 189 / 1.57 / -36.0 / -0.71 | 156 / 1.3 / -55.5 / -1.79 | 0.6295 | 0.0 | 108 / 0.475 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1450 / 2.86 / +54.8 / 1.74 | 164 / 1.37 / +28.4 / 0.38 | 164 / 1.37 / +20.9 / 0.28 | 132 / 1.1 / +9.3 / 0.32 | 0.1405 | 0.0 | 102 / 0.333 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1859 / 3.66 / +28.4 / 1.01 | 346 / 2.88 / +33.3 / 0.75 | 346 / 2.88 / +22.8 / 0.51 | 417 / 3.48 / +8.7 / 0.18 | 0.7435 | 0.0 | 217 / 0.288 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
