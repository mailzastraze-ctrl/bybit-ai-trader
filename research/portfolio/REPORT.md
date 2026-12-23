# Portfolio hypotheses — forward book

Updated 2026-12-23T07:05:25+00:00. Data: 820 coins (316 closed contracts), 2023-08-18 → 2026-12-22. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 23 / +2.4 % / +1.8 % / -0.13 | +8.9 % | 0.162 / -0.095 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 23 / -0.8 % / +2.1 % / -0.98 | +5.2 % | 0.399 / 0.012 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 23 / +1.1 % / +1.4 % / 0.4 | +9.5 % | 0.326 / -0.012 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 23 / -3.6 % / +4.9 % / -0.98 | +7.2 % | 0.446 / 0.017 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

145 desks (rank 1 per coin) of the universe screen 51239260181. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 143; timing loses money: 2.
- Median drift share: 0. Time in a position: long +3.0 %, short +4.6 %.
- Desk P&L from longs 13009.4 vs shorts 19212.1 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 8 | 0 | -0.017 | 0 |
| $10–50M | 15 | 0 | 0 | 0 |
| $2–10M | 18 | 1 | 0.002 | 1 |
| < $2M | 104 | 0 | 0 | 1 |
