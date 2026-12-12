# Market-wide event lab — report

Updated 2026-12-12T11:06:37Z. Data: 736 coins, 2024-11-29 → 2026-12-12 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-16, validation → 2026-08-14, sealed → 2026-12-12 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.608, 95th percentile **2.568**; the real search's best t 1.822.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3419 / 6.8 / +27.4 / 1.10 | 622 / 5.18 / -20.8 / -0.59 | 622 / 5.18 / -31.3 / -0.88 | 656 / 5.47 / +25.4 / 0.69 | 0.849 | 0.0 | 289 / 0.194 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2059 / 4.1 / +18.8 / 1.26 | 198 / 1.65 / -27.9 / -0.59 | 198 / 1.65 / -35.5 / -0.74 | 157 / 1.31 / -54.8 / -1.78 | 0.6655 | 0.0 | 110 / 0.501 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1458 / 2.9 / +57.1 / 1.82 | 166 / 1.38 / +28.6 / 0.37 | 166 / 1.38 / +21.1 / 0.27 | 132 / 1.1 / +4.0 / 0.14 | 0.1155 | 0.0 | 102 / 0.319 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1879 / 3.74 / +28.6 / 1.03 | 353 / 2.94 / +28.2 / 0.62 | 353 / 2.94 / +17.7 / 0.39 | 419 / 3.49 / +11.1 / 0.27 | 0.734 | 0.0 | 219 / 0.29 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
