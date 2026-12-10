# Market-wide event lab — report

Updated 2026-12-10T12:01:28Z. Data: 736 coins, 2024-11-29 → 2026-12-10 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-14, validation → 2026-08-12, sealed → 2026-12-10 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.58, 95th percentile **2.542**; the real search's best t 1.818.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3427 / 6.85 / +25.8 / 1.04 | 627 / 5.22 / -14.0 / -0.40 | 627 / 5.22 / -24.5 / -0.69 | 653 / 5.44 / +24.4 / 0.66 | 0.8715 | 0.0 | 289 / 0.197 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2100 / 4.2 / +18.4 / 1.25 | 197 / 1.64 / -44.4 / -1.00 | 197 / 1.64 / -51.9 / -1.17 | 160 / 1.33 / -39.4 / -1.09 | 0.6715 | 0.0 | 110 / 0.559 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1463 / 2.92 / +56.8 / 1.82 | 166 / 1.38 / +12.2 / 0.16 | 166 / 1.38 / +4.7 / 0.06 | 131 / 1.09 / +35.0 / 0.96 | 0.125 | 0.0 | 103 / 0.329 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1881 / 3.76 / +26.5 / 0.96 | 351 / 2.92 / +36.5 / 0.79 | 351 / 2.92 / +25.9 / 0.56 | 420 / 3.5 / +3.0 / 0.07 | 0.7735 | 0.0 | 219 / 0.295 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
