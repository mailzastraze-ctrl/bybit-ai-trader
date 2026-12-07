# Market-wide event lab — report

Updated 2026-12-07T10:40:32Z. Data: 736 coins, 2024-11-29 → 2026-12-07 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-11, validation → 2026-08-09, sealed → 2026-12-07 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.552, 95th percentile **2.527**; the real search's best t 1.776.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3400 / 6.83 / +26.0 / 1.04 | 631 / 5.26 / -20.1 / -0.58 | 631 / 5.26 / -30.6 / -0.88 | 657 / 5.47 / +30.9 / 0.84 | 0.877 | 0.0 | 290 / 0.207 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2140 / 4.3 / +16.1 / 1.12 | 200 / 1.67 / -37.8 / -0.84 | 200 / 1.67 / -45.3 / -1.01 | 161 / 1.34 / -35.7 / -0.99 | 0.7125 | 0.0 | 111 / 0.617 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1476 / 2.97 / +55.0 / 1.78 | 168 / 1.4 / +10.0 / 0.14 | 168 / 1.4 / +2.5 / 0.03 | 128 / 1.07 / +39.5 / 1.06 | 0.127 | 0.0 | 104 / 0.338 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1883 / 3.78 / +27.7 / 1.00 | 348 / 2.9 / +24.2 / 0.55 | 348 / 2.9 / +13.7 / 0.31 | 423 / 3.52 / +21.8 / 0.53 | 0.7685 | 0.0 | 220 / 0.305 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
