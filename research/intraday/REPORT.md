# Market-wide event lab — report

Updated 2026-12-14T12:44:45Z. Data: 736 coins, 2024-11-29 → 2026-12-14 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-18, validation → 2026-08-16, sealed → 2026-12-14 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.609, 95th percentile **2.526**; the real search's best t 1.823.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 4, regime none, window_h 168, z0 3.5 · B | 5578 / 11.05 / +20.5 / 1.10 | 894 / 7.45 / -50.0 / -2.30 | 894 / 7.45 / -60.5 / -2.75 | 919 / 7.66 / +3.7 / 0.13 | 0.861 | 0.0 | 357 / 0.194 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2050 / 4.06 / +19.9 / 1.32 | 191 / 1.59 / -28.8 / -0.59 | 191 / 1.59 / -36.3 / -0.74 | 157 / 1.31 / -55.2 / -1.78 | 0.6335 | 0.0 | 109 / 0.473 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1459 / 2.89 / +57.1 / 1.82 | 166 / 1.38 / +24.4 / 0.32 | 166 / 1.38 / +16.9 / 0.22 | 132 / 1.1 / +11.1 / 0.41 | 0.129 | 0.0 | 102 / 0.321 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1885 / 3.74 / +28.8 / 1.04 | 347 / 2.89 / +32.9 / 0.70 | 347 / 2.89 / +22.4 / 0.48 | 416 / 3.47 / +9.7 / 0.23 | 0.724 | 0.0 | 219 / 0.281 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
