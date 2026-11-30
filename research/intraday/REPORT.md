# Market-wide event lab — report

Updated 2026-11-30T20:12:41Z. Data: 733 coins, 2024-11-29 → 2026-11-30 (1h). Research only: nothing here trades.
Periods: search 2024-11-29 → 2026-04-04, validation → 2026-08-02, sealed → 2026-11-30 (opened after the choices, `choices.json`).

**Luck control:** the whole search (504 tests) on 200 null markets: best t median 1.524, 95th percentile **2.366**; the real search's best t 1.797.
**Calibration** (edge planted after `REV|hold_h=2,regime=none,window_h=720,z0=3.0`): found in 10 bp → 10%, 20 bp → 10%, 30 bp → 10% of markets.

| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |
|---|---|---|---|---|---|---|---|---|---|---|
| REV — Hourly residual reversal: a coin that moved far more than BTC explains in the last hour tends to come back | – | – | – | – | – | – | – | – / – | G1✗ | no |
| MOM — Hourly residual continuation (the opposite branch, its own hypothesis) | hold_h 2, regime none, window_h 720, z0 4.0 · B | 3331 / 6.79 / +27.2 / 1.06 | 661 / 5.51 / -21.4 / -0.73 | 661 / 5.51 / -31.9 / -1.07 | 552 / 4.6 / +31.6 / 0.82 | 0.8565 | 0.0 | 289 / 0.204 | G1✗ G2✗ G3✗ G4✗ G5✓ G6✓ | no |
| PREM — Premium-index extreme: a perpetual far above / below its index tends to converge | hold_h 4, regime btc_calm, z0 3.0 · A | 2195 / 4.47 / +14.9 / 1.06 | 211 / 1.76 / -31.4 / -0.77 | 211 / 1.76 / -38.9 / -0.95 | 154 / 1.28 / -46.2 / -1.29 | 0.7315 | 0.0 | 115 / 0.638 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✗ | no |
| FUND — Funding extreme against the crowd, only after the price turns | hold_h 8, pct 99 · A | 1476 / 3.01 / +55.8 / 1.80 | 181 / 1.51 / +27.1 / 0.45 | 181 / 1.51 / +19.6 / 0.32 | 125 / 1.04 / +20.9 / 0.65 | 0.115 | 0.0001 | 106 / 0.321 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |
| OI — Price × open interest: a move carried by new positions continues; a move with falling OI reverses | branch momentum, hold_h 4, z0 2.5 · B | 1876 / 3.82 / +31.9 / 1.16 | 363 / 3.02 / +14.4 / 0.33 | 363 / 3.02 / +3.9 / 0.09 | 371 / 3.09 / +9.1 / 0.25 | 0.6295 | 0.0 | 223 / 0.284 | G1✗ G2✗ G3✗ G4✗ G5✗ G6✓ | no |

Confirmed: **none**.
Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.
Registration and gates: `research/intraday/hypotheses.json`.
