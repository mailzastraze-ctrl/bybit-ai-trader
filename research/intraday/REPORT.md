# Market-wide event lab — report

Updated 2026-12-21T09:36:49Z. Data: 741 coins, 2024-11-29 → 2026-12-21 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-25, validation → 2026-08-23, sealed → 2026-12-21 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.654, 95th percentile **2.538**; the real search's best t 1.763.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 1, regime none, window_h 720, z0 4.0 · A | 1393 / 2.72 / +21.1 / 1.16 | 293 / 2.44 / -43.2 / -1.93 | 293 / 2.44 / -50.7 / -2.22 | 218 / 1.82 / -24.5 / -1.47 | 0.837 | 0.0 | 85 / 0.412 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2008 / 3.93 / +19.3 / 1.26 | 205 / 1.71 / -35.9 / -0.79 | 205 / 1.71 / -43.4 / -0.96 | 145 / 1.21 / -44.7 / -1.40 | 0.6395 | 0.0 | 107 / 0.531 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1440 / 2.82 / +55.5 / 1.76 | 166 / 1.38 / +22.4 / 0.29 | 166 / 1.38 / +14.9 / 0.20 | 127 / 1.06 / +13.3 / 0.47 | 0.124 | 0.0 | 100 / 0.335 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 8, z0 2.5 · B | 1618 / 3.16 / +42.7 / 1.11 | 343 / 2.86 / -14.8 / -0.32 | 343 / 2.86 / -25.3 / -0.54 | 338 / 2.82 / +24.7 / 0.40 | 0.7135 | 0.0 | 208 / 0.326 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
