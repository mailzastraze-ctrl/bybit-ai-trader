# Market-wide event lab — report

Updated 2026-12-23T09:15:56Z. Data: 661 coins, 2024-11-29 → 2026-12-23 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-27, validation → 2026-08-25, sealed → 2026-12-23 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.622, 95th percentile **2.519**; the real search's best t 2.034.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 0%, 20 bp → 0%, 30 bp → 0% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 2757 / 5.37 / +29.7 / 1.10 | 649 / 5.41 / -16.7 / -0.59 | 649 / 5.41 / -27.2 / -0.94 | 525 / 4.38 / +26.5 / 0.55 | 0.8735632183908046 | 0.0 | 243 / 0.209 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.5 · A | 973 / 1.9 / +32.5 / 1.34 | 123 / 1.02 / -40.3 / -0.50 | 123 / 1.02 / -47.8 / -0.59 | 67 / 0.56 / -47.3 / -0.79 | 0.6401799100449775 | 0.0 | 94 / 0.537 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1372 / 2.67 / +66.0 / 2.03 | 163 / 1.36 / +14.3 / 0.19 | 163 / 1.36 / +6.8 / 0.09 | 130 / 1.08 / +15.6 / 0.52 | 0.07646176911544228 | 0.0 | 94 / 0.302 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 8, z0 2.5 · B | 1411 / 2.75 / +49.7 / 1.25 | 319 / 2.66 / -12.8 / -0.29 | 319 / 2.66 / -23.3 / -0.53 | 308 / 2.57 / +33.6 / 0.47 | 0.617191404297851 | 0.0 | 183 / 0.316 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
