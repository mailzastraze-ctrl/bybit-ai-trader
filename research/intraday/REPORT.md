# Market-wide event lab — report

Updated 2026-12-09T08:28:08Z. Data: 736 coins, 2024-11-29 → 2026-12-09 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-13, validation → 2026-08-11, sealed → 2026-12-09 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.56, 95th percentile **2.565**; the real search's best t 1.799.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3417 / 6.84 / +25.9 / 1.04 | 628 / 5.23 / -17.3 / -0.60 | 628 / 5.23 / -27.8 / -0.95 | 657 / 5.47 / +26.7 / 0.71 | 0.87 | 0.0 | 291 / 0.202 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2116 / 4.24 / +17.5 / 1.20 | 198 / 1.65 / -41.7 / -0.89 | 198 / 1.65 / -49.2 / -1.05 | 160 / 1.33 / -39.7 / -1.11 | 0.678 | 0.0 | 110 / 0.579 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1472 / 2.95 / +55.9 / 1.80 | 166 / 1.38 / +12.2 / 0.17 | 166 / 1.38 / +4.7 / 0.07 | 131 / 1.09 / +35.0 / 0.92 | 0.126 | 0.0 | 104 / 0.333 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1879 / 3.76 / +26.6 / 0.96 | 349 / 2.91 / +31.4 / 0.72 | 349 / 2.91 / +20.9 / 0.48 | 424 / 3.53 / +6.9 / 0.15 | 0.7835 | 0.0 | 219 / 0.303 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
