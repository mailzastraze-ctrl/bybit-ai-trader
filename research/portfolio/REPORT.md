# Portfolio hypotheses — forward book

Updated 2026-12-10T09:03:57+00:00. Data: 817 coins (303 closed contracts), 2023-08-18 → 2026-12-09. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 10 / +2.4 % / +1.5 % / 0.13 | +4.1 % | 0.177 / -0.159 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 10 / -1.7 % / +1.7 % / -3.3 | +3.5 % | 0.382 / -0.018 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 10 / +0.3 % / +1.1 % / 0.01 | +5.8 % | 0.337 / -0.02 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 10 / -2.1 % / +4.0 % / -0.67 | +5.0 % | 0.474 / 0.005 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

155 desks (rank 1 per coin) of the universe screen 48483708679. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 152; timing loses money: 3.
- Median drift share: 0.001. Time in a position: long +2.6 %, short +4.1 %.
- Desk P&L from longs 14346.5 vs shorts 19631.6 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 12 | 0 | -0.005 | 0 |
| $10–50M | 15 | 0 | 0.001 | 1 |
| $2–10M | 21 | 2 | -0.001 | 0 |
| < $2M | 107 | 3 | 0.001 | 2 |
