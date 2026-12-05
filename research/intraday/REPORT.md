# Market-wide event lab — report

Updated 2026-12-05T10:09:22Z. Data: 735 coins, 2024-11-29 → 2026-12-05 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-09, validation → 2026-08-07, sealed → 2026-12-05 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.573, 95th percentile **2.542**; the real search's best t 1.757.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3362 / 6.79 / +27.0 / 1.06 | 646 / 5.38 / -23.2 / -0.77 | 646 / 5.38 / -33.7 / -1.10 | 638 / 5.32 / +32.0 / 0.81 | 0.85 | 0.0 | 285 / 0.207 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2150 / 4.34 / +15.9 / 1.11 | 204 / 1.7 / -31.8 / -0.72 | 204 / 1.7 / -39.3 / -0.89 | 159 / 1.32 / -39.7 / -1.19 | 0.723 | 0.0 | 112 / 0.599 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1470 / 2.97 / +54.7 / 1.76 | 174 / 1.45 / +14.7 / 0.21 | 174 / 1.45 / +7.2 / 0.10 | 126 / 1.05 / +29.2 / 0.78 | 0.1355 | 0.0 | 104 / 0.338 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1882 / 3.8 / +31.7 / 1.16 | 351 / 2.92 / +3.6 / 0.07 | 351 / 2.92 / -6.9 / -0.14 | 415 / 3.46 / +25.2 / 0.60 | 0.66 | 0.0 | 221 / 0.304 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
