# Market-wide event lab — report

Updated 2026-12-22T12:51:16Z. Data: 741 coins, 2024-11-29 → 2026-12-22 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-26, validation → 2026-08-24, sealed → 2026-12-22 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.651, 95th percentile **2.501**; the real search's best t 1.804.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3153 / 6.15 / +29.2 / 1.11 | 696 / 5.8 / -22.0 / -0.75 | 696 / 5.8 / -32.5 / -1.09 | 565 / 4.71 / +29.1 / 0.67 | 0.8515 | 0.0 | 273 / 0.193 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 1994 / 3.89 / +19.1 / 1.24 | 205 / 1.71 / -35.9 / -0.78 | 205 / 1.71 / -43.4 / -0.94 | 147 / 1.23 / -46.1 / -1.45 | 0.67 | 0.0 | 106 / 0.544 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1440 / 2.81 / +56.8 / 1.80 | 164 / 1.37 / +14.1 / 0.18 | 164 / 1.37 / +6.6 / 0.09 | 129 / 1.07 / +11.7 / 0.43 | 0.1225 | 0.0 | 100 / 0.333 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 8, z0 2.5 · B | 1615 / 3.15 / +42.7 / 1.11 | 346 / 2.88 / -14.7 / -0.30 | 346 / 2.88 / -25.2 / -0.52 | 335 / 2.79 / +25.1 / 0.42 | 0.699 | 0.0 | 208 / 0.326 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
