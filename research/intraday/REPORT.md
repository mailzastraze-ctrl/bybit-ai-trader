# Market-wide event lab — report

Updated 2026-12-18T12:05:45Z. Data: 737 coins, 2024-11-29 → 2026-12-18 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-22, validation → 2026-08-20, sealed → 2026-12-18 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.643, 95th percentile **2.552**; the real search's best t 1.752.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3371 / 6.63 / +29.5 / 1.17 | 625 / 5.21 / -17.8 / -0.51 | 625 / 5.21 / -28.2 / -0.80 | 630 / 5.25 / +25.5 / 0.67 | 0.8185 | 0.0 | 286 / 0.178 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2043 / 4.02 / +19.6 / 1.30 | 197 / 1.64 / -30.9 / -0.65 | 197 / 1.64 / -38.4 / -0.81 | 146 / 1.22 / -53.0 / -1.64 | 0.647 | 0.0 | 108 / 0.491 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1449 / 2.85 / +55.2 / 1.75 | 163 / 1.36 / +26.0 / 0.33 | 163 / 1.36 / +18.5 / 0.24 | 132 / 1.1 / +9.3 / 0.34 | 0.1415 | 0.0 | 102 / 0.333 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1858 / 3.65 / +28.3 / 1.01 | 347 / 2.89 / +35.9 / 0.77 | 347 / 2.89 / +25.4 / 0.55 | 413 / 3.44 / +7.1 / 0.17 | 0.7545 | 0.0 | 217 / 0.285 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
