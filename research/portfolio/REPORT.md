# Portfolio hypotheses — forward book

Updated 2026-12-16T07:12:25+00:00. Data: 820 coins (309 closed contracts), 2023-08-18 → 2026-12-15. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 16 / +3.7 % / +1.5 % / -0.19 | +8.9 % | 0.182 / -0.168 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 16 / -1.5 % / +2.1 % / -2.87 | +4.2 % | 0.354 / -0.017 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 16 / +1.2 % / +1.1 % / 0.38 | +7.4 % | 0.309 / -0.015 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 16 / -3.6 % / +4.0 % / -1.03 | +6.0 % | 0.43 / -0.003 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

152 desks (rank 1 per coin) of the universe screen 49715747832. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 148; timing loses money: 4.
- Median drift share: 0.0. Time in a position: long +2.7 %, short +4.0 %.
- Desk P&L from longs 14153.8 vs shorts 18313.1 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 10 | 0 | -0.004 | 0 |
| $10–50M | 15 | 0 | 0.001 | 1 |
| $2–10M | 21 | 1 | -0.001 | 0 |
| < $2M | 106 | 0 | 0 | 3 |
