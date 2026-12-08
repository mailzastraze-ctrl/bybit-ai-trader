# Market-wide event lab — report

Updated 2026-12-08T09:35:03Z. Data: 736 coins, 2024-11-29 → 2026-12-08 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-12, validation → 2026-08-10, sealed → 2026-12-08 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.559, 95th percentile **2.533**; the real search's best t 1.766.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3397 / 6.82 / +26.0 / 1.04 | 628 / 5.23 / -18.3 / -0.60 | 628 / 5.23 / -28.8 / -0.92 | 658 / 5.48 / +27.4 / 0.71 | 0.86 | 0.0 | 290 / 0.204 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2136 / 4.29 / +16.6 / 1.14 | 197 / 1.64 / -42.2 / -0.93 | 197 / 1.64 / -49.7 / -1.10 | 161 / 1.34 / -35.7 / -1.07 | 0.701 | 0.0 | 111 / 0.616 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1476 / 2.96 / +54.7 / 1.77 | 167 / 1.39 / +12.4 / 0.17 | 167 / 1.39 / +5.0 / 0.07 | 130 / 1.08 / +34.3 / 0.94 | 0.1205 | 0.0 | 104 / 0.338 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1885 / 3.78 / +27.7 / 1.00 | 347 / 2.89 / +23.6 / 0.54 | 347 / 2.89 / +13.1 / 0.30 | 424 / 3.53 / +17.0 / 0.41 | 0.754 | 0.0 | 220 / 0.306 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
