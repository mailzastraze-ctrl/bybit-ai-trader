# Market-wide event lab — report

Updated 2026-12-11T11:45:45Z. Data: 736 coins, 2024-11-29 → 2026-12-11 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-15, validation → 2026-08-13, sealed → 2026-12-11 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.597, 95th percentile **2.535**; the real search's best t 1.822.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3424 / 6.83 / +27.4 / 1.10 | 626 / 5.22 / -19.1 / -0.54 | 626 / 5.22 / -29.6 / -0.83 | 651 / 5.42 / +26.6 / 0.72 | 0.861 | 0.0 | 289 / 0.192 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2068 / 4.12 / +18.3 / 1.23 | 196 / 1.63 / -27.2 / -0.58 | 196 / 1.63 / -34.7 / -0.73 | 159 / 1.32 / -58.7 / -1.91 | 0.6945 | 0.0 | 110 / 0.512 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1460 / 2.91 / +57.0 / 1.82 | 165 / 1.38 / +11.9 / 0.16 | 165 / 1.38 / +4.4 / 0.06 | 133 / 1.11 / +28.5 / 0.79 | 0.13 | 0.0 | 102 / 0.329 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1879 / 3.75 / +28.2 / 1.02 | 352 / 2.93 / +32.2 / 0.70 | 352 / 2.93 / +21.7 / 0.47 | 420 / 3.5 / +9.2 / 0.23 | 0.7405 | 0.0 | 219 / 0.287 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
