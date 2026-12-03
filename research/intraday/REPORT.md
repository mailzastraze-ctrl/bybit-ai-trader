# Market-wide event lab — report

Updated 2026-12-03T11:58:27Z. Data: 735 coins, 2024-11-29 → 2026-12-03 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-07, validation → 2026-08-05, sealed → 2026-12-03 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.511, 95th percentile **2.384**; the real search's best t 1.735.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3330 / 6.75 / +27.3 / 1.07 | 659 / 5.49 / -22.5 / -0.67 | 659 / 5.49 / -33.0 / -0.97 | 574 / 4.78 / +6.5 / 0.18 | 0.87 | 0.0 | 286 / 0.206 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2170 / 4.4 / +14.8 / 1.04 | 208 / 1.73 / -30.4 / -0.72 | 208 / 1.73 / -38.0 / -0.89 | 156 / 1.3 / -47.0 / -1.30 | 0.7415 | 0.0 | 113 / 0.646 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1465 / 2.97 / +54.2 / 1.74 | 180 / 1.5 / +19.6 / 0.28 | 180 / 1.5 / +12.1 / 0.17 | 125 / 1.04 / +27.6 / 0.76 | 0.121 | 0.0 | 104 / 0.338 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1872 / 3.79 / +31.6 / 1.15 | 364 / 3.03 / +11.3 / 0.24 | 364 / 3.03 / +0.8 / 0.02 | 382 / 3.18 / -22.6 / -0.65 | 0.646 | 0.0 | 221 / 0.292 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
