# Market-wide event lab — report

Updated 2026-12-24T09:18:11Z. Data: 661 coins, 2024-11-29 → 2026-12-24 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-28, validation → 2026-08-26, sealed → 2026-12-24 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.631, 95th percentile **2.528**; the real search's best t 2.033.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 0%, 20 bp → 0%, 30 bp → 0% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 1, regime none, window_h 720, z0 4.0 · A | 1332 / 2.59 / +20.6 / 1.13 | 296 / 2.47 / -43.7 / -1.95 | 296 / 2.47 / -51.2 / -2.24 | 218 / 1.82 / -13.7 / -0.71 | 0.8620689655172413 | 0.0 | 77 / 0.477 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.5 · A | 972 / 1.89 / +32.5 / 1.34 | 121 / 1.01 / -40.1 / -0.49 | 121 / 1.01 / -47.6 / -0.58 | 69 / 0.57 / -41.8 / -0.72 | 0.6506746626686657 | 0.0 | 94 / 0.536 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1374 / 2.67 / +65.8 / 2.03 | 161 / 1.34 / +14.8 / 0.20 | 161 / 1.34 / +7.3 / 0.10 | 130 / 1.08 / +15.6 / 0.52 | 0.08295852073963018 | 0.0 | 94 / 0.302 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 8, z0 2.5 · B | 1412 / 2.74 / +49.6 / 1.25 | 321 / 2.67 / -11.4 / -0.26 | 321 / 2.67 / -21.9 / -0.50 | 307 / 2.56 / +14.3 / 0.19 | 0.6511744127936032 | 0.0 | 183 / 0.314 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
