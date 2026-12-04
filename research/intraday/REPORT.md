# Market-wide event lab — report

Updated 2026-12-04T11:09:45Z. Data: 735 coins, 2024-11-29 → 2026-12-04 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-08, validation → 2026-08-06, sealed → 2026-12-04 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.502, 95th percentile **2.384**; the real search's best t 1.759.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3340 / 6.75 / +27.2 / 1.06 | 647 / 5.39 / -24.7 / -0.73 | 647 / 5.39 / -35.2 / -1.03 | 611 / 5.09 / +13.3 / 0.38 | 0.865 | 0.0 | 285 / 0.21 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2165 / 4.38 / +15.6 / 1.09 | 204 / 1.7 / -31.8 / -0.72 | 204 / 1.7 / -39.3 / -0.89 | 158 / 1.32 / -44.1 / -1.22 | 0.713 | 0.0 | 113 / 0.613 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1467 / 2.97 / +54.9 / 1.76 | 178 / 1.48 / +13.6 / 0.19 | 178 / 1.48 / +6.1 / 0.09 | 126 / 1.05 / +29.2 / 0.80 | 0.1175 | 0.0 | 104 / 0.338 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1882 / 3.81 / +31.9 / 1.17 | 354 / 2.95 / +2.5 / 0.05 | 354 / 2.95 / -8.0 / -0.17 | 393 / 3.27 / -10.7 / -0.31 | 0.6655 | 0.0 | 221 / 0.304 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
