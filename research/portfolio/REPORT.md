# Portfolio hypotheses — forward book

Updated 2026-12-14T09:18:40+00:00. Data: 820 coins (309 closed contracts), 2023-08-18 → 2026-12-13. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 14 / +3.0 % / +1.5 % / 0.05 | +8.9 % | 0.195 / -0.174 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 14 / -1.8 % / +2.1 % / -3.3 | +3.9 % | 0.412 / -0.01 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 14 / +1.3 % / +1.1 % / 0.52 | +7.0 % | 0.312 / -0.016 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 14 / -3.0 % / +4.0 % / -0.97 | +5.9 % | 0.449 / 0.007 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

152 desks (rank 1 per coin) of the universe screen 49225328671. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 147; timing loses money: 5.
- Median drift share: 0.001. Time in a position: long +2.7 %, short +4.1 %.
- Desk P&L from longs 13892.7 vs shorts 17504.0 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 10 | 1 | -0.004 | 0 |
| $10–50M | 15 | 0 | 0.001 | 1 |
| $2–10M | 22 | 3 | 0.001 | 1 |
| < $2M | 105 | 5 | 0.001 | 3 |
