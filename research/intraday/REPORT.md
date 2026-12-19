# Market-wide event lab — report

Updated 2026-12-19T11:33:11Z. Data: 739 coins, 2024-11-29 → 2026-12-19 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-23, validation → 2026-08-21, sealed → 2026-12-19 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.65, 95th percentile **2.572**; the real search's best t 1.752.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3275 / 6.43 / +30.1 / 1.16 | 645 / 5.38 / -19.4 / -0.57 | 645 / 5.38 / -29.9 / -0.88 | 610 / 5.08 / +28.7 / 0.72 | 0.83 | 0.0 | 280 / 0.182 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2034 / 3.99 / +19.5 / 1.29 | 199 / 1.66 / -35.8 / -0.75 | 199 / 1.66 / -43.3 / -0.90 | 146 / 1.22 / -48.7 / -1.54 | 0.6405 | 0.0 | 108 / 0.512 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1448 / 2.84 / +55.1 / 1.75 | 162 / 1.35 / +25.6 / 0.32 | 162 / 1.35 / +18.1 / 0.23 | 132 / 1.1 / +9.3 / 0.33 | 0.1555 | 0.0 | 102 / 0.334 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1846 / 3.62 / +26.0 / 0.93 | 364 / 3.03 / +36.6 / 0.83 | 364 / 3.03 / +26.1 / 0.59 | 398 / 3.32 / +5.8 / 0.14 | 0.807 | 0.0 | 217 / 0.301 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
