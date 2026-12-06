# Portfolio hypotheses — forward book

Updated 2026-12-06T08:40:24+00:00. Data: 817 coins (303 closed contracts), 2023-08-18 → 2026-12-05. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 6 / +4.0 % / +0.4 % / -2.74 | +4.6 % | 0.177 / -0.167 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 6 / +0.1 % / +1.2 % / -2.42 | +3.0 % | 0.386 / -0.014 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 6 / +0.8 % / +1.1 % / 0.53 | +5.0 % | 0.351 / 0.003 |
| H8 Alt drift: long BTC / short altcoins **STOPPED** | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 6 / -4.0 % / +4.0 % / -2.52 | +3.8 % | 0.454 / -0.037 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

155 desks (rank 1 per coin) of the universe screen 47613875305. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 150; timing loses money: 5.
- Median drift share: 0.002. Time in a position: long +2.5 %, short +4.4 %.
- Desk P&L from longs 13432.3 vs shorts 19655.4 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 12 | 0 | -0.002 | 0 |
| $10–50M | 17 | 0 | 0.0 | 3 |
| $2–10M | 21 | 1 | -0.001 | 0 |
| < $2M | 105 | 0 | 0.004 | 2 |
