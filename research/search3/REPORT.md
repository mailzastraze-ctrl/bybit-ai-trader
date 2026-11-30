# «Поиск v3» — selection exam and market-wide grid

Updated 2026-11-30T21:25:32Z. Protocol `research/search3/protocol.json` (hash `6542844a8e26`). Research only: nothing here trades.

## Step 0 — data inventory

| Date | contracts with ≥ 900 days | with ≥ 180 days |
|---|---|---|
| 2021-01-01 | 0 | 1 |
| 2021-04-01 | 0 | 1 |
| 2021-07-01 | 0 | 5 |
| 2021-10-01 | 0 | 8 |
| 2022-01-01 | 0 | 16 |
| 2022-04-01 | 0 | 25 |
| 2022-07-01 | 0 | 100 |
| 2022-10-01 | 1 | 142 |
| 2023-01-01 | 1 | 168 |
| 2023-04-01 | 1 | 175 |
| 2023-07-01 | 5 | 180 |
| 2023-10-01 | 8 | 203 |
| 2024-01-01 | 16 | 217 |
| 2024-04-01 | 33 | 246 |
| 2024-07-01 | 102 | 282 |
| 2024-10-01 | 141 | 314 |
| 2025-01-01 | 154 | 350 |
| 2025-04-01 | 155 | 370 |
| 2025-06-03 | 158 | 397 |
| 2025-06-24 | 157 | 414 |
| 2025-07-01 | 158 | 417 |
| 2025-07-15 | 158 | 423 |
| 2025-08-05 | 160 | 432 |
| 2025-08-26 | 167 | 446 |
| 2025-09-16 | 174 | 453 |
| 2025-10-01 | 174 | 459 |
| 2025-10-07 | 174 | 458 |
| 2025-10-28 | 172 | 439 |
| 2025-11-18 | 169 | 433 |
| 2025-12-09 | 166 | 429 |
| 2025-12-30 | 169 | 432 |
| 2026-01-01 | 169 | 433 |
| 2026-01-20 | 172 | 444 |
| 2026-02-10 | 174 | 448 |
| 2026-03-03 | 178 | 454 |
| 2026-03-24 | 177 | 461 |
| 2026-04-01 | 181 | 471 |
| 2026-04-14 | 179 | 469 |
| 2026-05-05 | 182 | 473 |
| 2026-05-26 | 191 | 478 |
| 2026-06-16 | 189 | 475 |
| 2026-07-01 | 192 | 474 |
| 2026-07-07 | 193 | 476 |
| 2026-07-28 | 199 | 479 |
| 2026-08-18 | 202 | 479 |
| 2026-09-08 | 204 | 476 |
| 2026-09-29 | 209 | 480 |
| 2026-10-01 | 209 | 480 |
| 2026-10-20 | 213 | 478 |
| 2026-11-10 | 219 | 479 |

## Stage 1 — selection exam (the frozen universe screen every 21 days)

Daily P&L in bp of capital (equal notional 1/80, the bot's limits). t = Newey–West. «vs base» = minus one random passer per coin (100 runs).

| Stage | Rule | P&L bp | base bp | t vs base | t vs cash | net bp/trade (95 % CI) | ×1.5 costs | trades | entries/day | empty days | MDE bp/trade |
|---|---|---|---|---|---|---|---|---|---|---|---|
| open | S0 | -1162.72 | -1307.47 | 0.64 | -2.27 | -37.0 (-63.2 … -8.4) | -59.8 | 2606 | 5.41 | 2% | 19.7 |
| open | S3 | -61.70 | -1307.47 | 3.02 | -1.18 | -79.6 (-215.0 … +48.8) | -103.2 | 62 | 0.13 | 90% | 1512.2 |
| sealed | – | closed until complete (not complete) | | | | | | | | | |

- **S0**: open stage fails (Holm p 1.000); sealed pending → verdict pending.
- **S3**: open stage fails (Holm p 1.000); sealed pending → verdict pending.

## Stage 2 — market-wide grid (2 000 configurations, one on every coin)

Null worlds: 200 full searches, best t median 1.9972631191113104, 95th percentile **2.9554973070605435**.
Chosen on the search period: **Разворот Hull MA 4h (len 110) + тренд EMA 200 · выход целевой** — t 2.334, +86.7 bp/trade, 7691 trades.

| Gate | Result |
|---|---|
| G1 | ✗ |
| G2 | ✗ |
| G3 | ✗ |
| G4 | ✗ |
| G5 | ✗ |
| G6 | ✗ |
| G7 | ✗ |

Validation: t -0.636, -30.8 bp/trade (×1.5 costs -44.0), 958 trades. Sealed: +363.4 bp, 839 trades. External (before 2023-08-01): -52.2 bp, 2442 trades.
SPA p 0.5465, DSR 0.3573 / 0.5363. **Not confirmed.**

### Calibration (planted worlds, the whole gate chain)

| Planted net bp | worlds | confirmed | power (95 % CI) | G1 | chosen = planted | realized net bp |
|---|---|---|---|---|---|---|
| 0 | 20 | 0 | 0.0 (0.0–0.161) | 0.15 | 0.0 | -12.03 |
| 20 | 250 | 0 | 0.0 (0.0–0.015) | 0.044 | 0.0 | 0.07 |
| 50 | 20 | 0 | 0.0 (0.0–0.161) | 0.1 | 0.0 | 15.07 |

## Forward (shadow)

Start 2026-12-01, evaluation 2027-02-23; frozen dates: none yet. 

