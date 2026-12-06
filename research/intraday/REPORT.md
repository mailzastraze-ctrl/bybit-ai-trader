# Market-wide event lab — report

Updated 2026-12-06T12:38:16Z. Data: 736 coins, 2024-11-29 → 2026-12-06 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-10, validation → 2026-08-08, sealed → 2026-12-06 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.557, 95th percentile **2.518**; the real search's best t 1.794.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 4, regime none, window_h 168, z0 3.5 · B | 5584 / 11.24 / +18.9 / 1.02 | 928 / 7.73 / -44.6 / -2.08 | 928 / 7.73 / -55.1 / -2.54 | 930 / 7.75 / +10.0 / 0.36 | 0.8825 | 0.0 | 360 / 0.211 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2144 / 4.32 / +16.1 / 1.12 | 201 / 1.68 / -37.3 / -0.85 | 201 / 1.68 / -44.8 / -1.02 | 161 / 1.34 / -35.7 / -0.99 | 0.715 | 0.0 | 112 / 0.615 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1473 / 2.97 / +55.7 / 1.79 | 171 / 1.43 / +5.0 / 0.07 | 171 / 1.43 / -2.5 / -0.03 | 126 / 1.05 / +29.2 / 0.83 | 0.108 | 0.0 | 104 / 0.338 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1884 / 3.79 / +27.5 / 0.99 | 346 / 2.88 / +25.0 / 0.56 | 346 / 2.88 / +14.5 / 0.32 | 422 / 3.52 / +20.2 / 0.48 | 0.7685 | 0.0 | 220 / 0.306 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
