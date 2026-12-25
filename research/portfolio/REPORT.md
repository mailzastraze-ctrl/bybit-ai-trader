# Portfolio hypotheses — forward book

Updated 2026-12-25T09:10:06+00:00. Data: 820 coins (320 closed contracts), 2023-08-18 → 2026-12-24. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 25 / +2.3 % / +1.8 % / 0.08 | +8.9 % | 0.164 / -0.071 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 25 / -0.2 % / +2.1 % / -0.56 | +5.3 % | 0.372 / -0.002 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 25 / +1.2 % / +1.4 % / 0.46 | +9.5 % | 0.314 / -0.005 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 25 / -3.6 % / +4.9 % / -1.09 | +7.6 % | 0.456 / 0.019 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

139 desks (rank 1 per coin) of the universe screen 51740656300. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 136; timing loses money: 3.
- Median drift share: -0.001. Time in a position: long +3.1 %, short +4.9 %.
- Desk P&L from longs 12705.6 vs shorts 18461.0 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 7 | 0 | -0.009 | 0 |
| $10–50M | 16 | 0 | 0.001 | 1 |
| $2–10M | 17 | 0 | 0.001 | 1 |
| < $2M | 99 | 0 | -0.001 | 1 |
