# Portfolio hypotheses — forward book

Updated 2026-12-26T08:48:03+00:00. Data: 820 coins (320 closed contracts), 2023-08-18 → 2026-12-25. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 26 / +2.2 % / +1.8 % / 0.15 | +8.9 % | 0.179 / -0.121 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 26 / -0.3 % / +2.1 % / -0.57 | +5.6 % | 0.391 / 0.026 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 26 / +0.9 % / +1.4 % / 0.3 | +8.3 % | 0.323 / -0.014 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 26 / -3.3 % / +4.9 % / -0.98 | +7.8 % | 0.458 / 0.022 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

139 desks (rank 1 per coin) of the universe screen 51740656300. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 136; timing loses money: 3.
- Median drift share: 0.0. Time in a position: long +3.1 %, short +4.9 %.
- Desk P&L from longs 12564.0 vs shorts 18355.0 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 6 | 0 | -0.01 | 0 |
| $10–50M | 17 | 0 | 0.001 | 1 |
| $2–10M | 17 | 0 | 0.002 | 1 |
| < $2M | 99 | 0 | 0.0 | 1 |
