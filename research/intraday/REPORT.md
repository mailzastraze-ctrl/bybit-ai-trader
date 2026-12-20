# Market-wide event lab — report

Updated 2026-12-20T11:37:29Z. Data: 741 coins, 2024-11-29 → 2026-12-20 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-24, validation → 2026-08-22, sealed → 2026-12-20 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.628, 95th percentile **2.544**; the real search's best t 1.79.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3236 / 6.34 / +31.4 / 1.20 | 693 / 5.78 / -21.6 / -0.68 | 693 / 5.78 / -32.1 / -1.00 | 563 / 4.69 / +34.9 / 0.82 | 0.811 | 0.0 | 279 / 0.171 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2022 / 3.96 / +20.1 / 1.32 | 204 / 1.7 / -35.2 / -0.77 | 204 / 1.7 / -42.8 / -0.93 | 145 / 1.21 / -47.5 / -1.48 | 0.625 | 0.0 | 107 / 0.498 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1444 / 2.83 / +56.3 / 1.79 | 164 / 1.37 / +21.6 / 0.28 | 164 / 1.37 / +14.1 / 0.18 | 129 / 1.07 / +14.4 / 0.52 | 0.139 | 0.0 | 100 / 0.33 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1837 / 3.6 / +25.4 / 0.90 | 387 / 3.23 / +19.7 / 0.44 | 387 / 3.23 / +9.2 / 0.21 | 375 / 3.12 / +21.4 / 0.50 | 0.7885 | 0.0 | 216 / 0.341 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
