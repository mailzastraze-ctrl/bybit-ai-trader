# Portfolio hypotheses — forward book

Updated 2026-12-15T08:32:05+00:00. Data: 820 coins (309 closed contracts), 2023-08-18 → 2026-12-14. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 15 / +3.6 % / +1.5 % / 0.09 | +4.6 % | 0.186 / -0.172 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 15 / -1.2 % / +2.1 % / -2.35 | +4.1 % | 0.385 / 0.017 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 15 / +1.8 % / +1.1 % / 0.74 | +5.9 % | 0.312 / -0.003 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 15 / -3.1 % / +4.0 % / -0.79 | +5.9 % | 0.434 / 0.004 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

154 desks (rank 1 per coin) of the universe screen 49471127926. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 149; timing loses money: 5.
- Median drift share: 0. Time in a position: long +2.7 %, short +4.2 %.
- Desk P&L from longs 14110.2 vs shorts 18546.1 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 10 | 1 | -0.004 | 0 |
| $10–50M | 15 | 0 | 0.001 | 1 |
| $2–10M | 22 | 3 | -0.001 | 1 |
| < $2M | 107 | 4 | 0.0 | 3 |
