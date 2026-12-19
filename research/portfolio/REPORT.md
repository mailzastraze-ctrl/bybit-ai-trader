# Portfolio hypotheses — forward book

Updated 2026-12-19T08:03:13+00:00. Data: 820 coins (311 closed contracts), 2023-08-18 → 2026-12-18. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 19 / +2.4 % / +1.5 % / -0.76 | +8.9 % | 0.168 / -0.132 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 19 / -1.4 % / +2.1 % / -2.28 | +4.5 % | 0.441 / -0.008 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 19 / +0.4 % / +1.4 % / -0.09 | +7.7 % | 0.333 / -0.009 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 19 / -4.9 % / +4.9 % / -1.78 | +6.3 % | 0.46 / -0.013 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

146 desks (rank 1 per coin) of the universe screen 50450954785. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 1; timing ≥ half: 142; timing loses money: 3.
- Median drift share: 0. Time in a position: long +2.7 %, short +4.2 %.
- Desk P&L from longs 13200.6 vs shorts 17862.2 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 11 | 0 | -0.006 | 0 |
| $10–50M | 14 | 0 | 0 | 0 |
| $2–10M | 22 | 2 | 0.001 | 2 |
| < $2M | 99 | 2 | 0.0 | 1 |
