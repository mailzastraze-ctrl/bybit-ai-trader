# Market-wide event lab — report

Updated 2026-12-13T10:36:51Z. Data: 736 coins, 2024-11-29 → 2026-12-13 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-17, validation → 2026-08-15, sealed → 2026-12-13 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.626, 95th percentile **2.528**; the real search's best t 1.822.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 4, regime none, window_h 168, z0 3.5 · B | 5576 / 11.07 / +20.2 / 1.09 | 906 / 7.55 / -49.8 / -2.17 | 906 / 7.55 / -60.2 / -2.60 | 917 / 7.64 / +4.2 / 0.14 | 0.8595 | 0.0 | 357 / 0.2 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2051 / 4.07 / +19.5 / 1.30 | 196 / 1.63 / -29.7 / -0.62 | 196 / 1.63 / -37.2 / -0.77 | 156 / 1.3 / -55.5 / -1.79 | 0.66 | 0.0 | 110 / 0.487 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1459 / 2.9 / +57.1 / 1.82 | 167 / 1.39 / +23.1 / 0.30 | 167 / 1.39 / +15.7 / 0.20 | 132 / 1.1 / +11.1 / 0.39 | 0.12 | 0.0 | 103 / 0.322 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1883 / 3.74 / +28.6 / 1.03 | 351 / 2.92 / +30.8 / 0.67 | 351 / 2.92 / +20.3 / 0.44 | 416 / 3.47 / +9.7 / 0.23 | 0.7365 | 0.0 | 219 / 0.286 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
