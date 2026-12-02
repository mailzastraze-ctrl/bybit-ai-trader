# Market-wide event lab — report

Updated 2026-12-02T12:49:37Z. Data: 735 coins, 2024-11-29 → 2026-12-02 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-06, validation → 2026-08-04, sealed → 2026-12-02 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.501, 95th percentile **2.374**; the real search's best t 1.791.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3327 / 6.75 / +27.2 / 1.06 | 661 / 5.51 / -21.9 / -0.71 | 661 / 5.51 / -32.4 / -1.04 | 574 / 4.78 / +4.7 / 0.12 | 0.878 | 0.0 | 286 / 0.206 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2182 / 4.43 / +15.2 / 1.07 | 209 / 1.74 / -29.9 / -0.70 | 209 / 1.74 / -37.5 / -0.88 | 156 / 1.3 / -47.0 / -1.29 | 0.7355 | 0.0 | 113 / 0.62 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1467 / 2.98 / +55.9 / 1.79 | 182 / 1.52 / +21.8 / 0.31 | 182 / 1.52 / +14.3 / 0.21 | 125 / 1.04 / +27.6 / 0.78 | 0.1255 | 0.0 | 105 / 0.326 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1873 / 3.8 / +31.4 / 1.14 | 363 / 3.02 / +12.9 / 0.27 | 363 / 3.02 / +2.4 / 0.05 | 383 / 3.19 / -24.1 / -0.69 | 0.682 | 0.0 | 222 / 0.292 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
