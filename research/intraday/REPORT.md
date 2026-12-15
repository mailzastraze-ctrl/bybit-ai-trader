# Market-wide event lab — report

Updated 2026-12-15T11:58:50Z. Data: 736 coins, 2024-11-29 → 2026-12-15 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-19, validation → 2026-08-17, sealed → 2026-12-15 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.618, 95th percentile **2.528**; the real search's best t 1.765.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3418 / 6.76 / +28.3 / 1.13 | 603 / 5.03 / -18.6 / -0.51 | 603 / 5.03 / -29.1 / -0.79 | 653 / 5.44 / +23.1 / 0.63 | 0.8205 | 0.0 | 289 / 0.184 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2045 / 4.05 / +20.2 / 1.34 | 190 / 1.58 / -28.7 / -0.59 | 190 / 1.58 / -36.2 / -0.74 | 157 / 1.31 / -55.2 / -1.79 | 0.6235 | 0.0 | 109 / 0.465 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1450 / 2.87 / +55.5 / 1.76 | 166 / 1.38 / +24.4 / 0.32 | 166 / 1.38 / +16.9 / 0.22 | 132 / 1.1 / +11.1 / 0.40 | 0.1135 | 0.0 | 102 / 0.332 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1881 / 3.72 / +29.4 / 1.06 | 347 / 2.89 / +32.9 / 0.71 | 347 / 2.89 / +22.4 / 0.48 | 416 / 3.47 / +9.7 / 0.23 | 0.721 | 0.0 | 218 / 0.278 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
