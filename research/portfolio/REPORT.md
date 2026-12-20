# Portfolio hypotheses — forward book

Updated 2026-12-20T08:20:36+00:00. Data: 820 coins (316 closed contracts), 2023-08-18 → 2026-12-19. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 20 / +2.1 % / +1.8 % / -0.69 | +8.9 % | 0.156 / -0.099 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 20 / -1.4 % / +2.1 % / -1.95 | +4.7 % | 0.416 / -0.008 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 20 / +0.4 % / +1.4 % / 0.0 | +7.8 % | 0.311 / -0.009 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 20 / -4.9 % / +4.9 % / -1.9 | +6.8 % | 0.469 / -0.009 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

151 desks (rank 1 per coin) of the universe screen 50586786696. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 1; timing ≥ half: 147; timing loses money: 4.
- Median drift share: 0.0. Time in a position: long +2.8 %, short +4.3 %.
- Desk P&L from longs 13586.5 vs shorts 18874.9 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 10 | 0 | -0.011 | 0 |
| $10–50M | 14 | 0 | 0 | 1 |
| $2–10M | 22 | 1 | 0.002 | 2 |
| < $2M | 105 | 0 | 0.0 | 1 |
