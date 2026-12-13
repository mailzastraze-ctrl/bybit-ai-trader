# Portfolio hypotheses — forward book

Updated 2026-12-13T07:05:37+00:00. Data: 820 coins (309 closed contracts), 2023-08-18 → 2026-12-12. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 13 / +3.0 % / +1.5 % / 0.1 | +8.9 % | 0.17 / -0.15 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 13 / -2.0 % / +2.1 % / -4.1 | +4.2 % | 0.408 / -0.008 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 13 / +1.3 % / +1.1 % / 0.5 | +7.1 % | 0.317 / -0.016 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 13 / -2.7 % / +4.0 % / -0.73 | +5.2 % | 0.452 / 0.003 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

149 desks (rank 1 per coin) of the universe screen 49069601531. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 146; timing loses money: 3.
- Median drift share: 0.001. Time in a position: long +2.8 %, short +4.1 %.
- Desk P&L from longs 14070.2 vs shorts 17646.6 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 10 | 1 | -0.005 | 0 |
| $10–50M | 14 | 0 | 0.001 | 1 |
| $2–10M | 21 | 2 | 0.001 | 0 |
| < $2M | 104 | 2 | 0.001 | 2 |
