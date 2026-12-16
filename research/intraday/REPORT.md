# Market-wide event lab — report

Updated 2026-12-16T08:34:47Z. Data: 737 coins, 2024-11-29 → 2026-12-16 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-20, validation → 2026-08-18, sealed → 2026-12-16 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.636, 95th percentile **2.547**; the real search's best t 1.757.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 4, regime none, window_h 168, z0 3.5 · B | 5561 / 10.98 / +20.9 / 1.12 | 898 / 7.48 / -49.7 / -2.26 | 898 / 7.48 / -60.2 / -2.71 | 920 / 7.67 / +2.4 / 0.09 | 0.8445 | 0.0 | 358 / 0.19 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2042 / 4.03 / +20.1 / 1.33 | 192 / 1.6 / -28.5 / -0.57 | 192 / 1.6 / -36.0 / -0.72 | 156 / 1.3 / -55.5 / -1.79 | 0.62 | 0.0 | 108 / 0.469 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1449 / 2.86 / +55.3 / 1.76 | 165 / 1.38 / +28.8 / 0.39 | 165 / 1.38 / +21.3 / 0.29 | 133 / 1.11 / +9.6 / 0.33 | 0.139 | 0.0 | 102 / 0.33 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1884 / 3.72 / +29.3 / 1.06 | 346 / 2.88 / +33.5 / 0.76 | 346 / 2.88 / +23.1 / 0.52 | 416 / 3.47 / +8.7 / 0.18 | 0.719 | 0.0 | 218 / 0.277 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
