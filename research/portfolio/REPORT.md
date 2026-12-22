# Portfolio hypotheses — forward book

Updated 2026-12-22T09:04:49+00:00. Data: 820 coins (316 closed contracts), 2023-08-18 → 2026-12-21. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 22 / +2.9 % / +1.8 % / -0.59 | +8.9 % | 0.162 / -0.106 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 22 / +0.0 % / +2.1 % / -0.68 | +5.0 % | 0.41 / 0.035 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 22 / +0.7 % / +1.4 % / 0.06 | +8.0 % | 0.313 / -0.016 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 22 / -4.3 % / +4.9 % / -1.18 | +6.8 % | 0.437 / 0.0 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

150 desks (rank 1 per coin) of the universe screen 50988382841. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 148; timing loses money: 2.
- Median drift share: 0.0. Time in a position: long +2.9 %, short +4.7 %.
- Desk P&L from longs 13014.1 vs shorts 20041.1 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 10 | 0 | -0.009 | 0 |
| $10–50M | 15 | 0 | 0 | 0 |
| $2–10M | 20 | 1 | 0.003 | 1 |
| < $2M | 105 | 0 | 0.0 | 1 |
