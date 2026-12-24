# Portfolio hypotheses — forward book

Updated 2026-12-24T06:52:47+00:00. Data: 820 coins (316 closed contracts), 2023-08-18 → 2026-12-23. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 24 / +2.5 % / +1.8 % / -0.22 | +8.9 % | 0.181 / -0.113 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 24 / -0.2 % / +2.1 % / -0.7 | +5.1 % | 0.364 / -0.018 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 24 / +1.3 % / +1.4 % / 0.49 | +9.1 % | 0.322 / -0.015 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 24 / -4.0 % / +4.9 % / -1.13 | +8.1 % | 0.442 / 0.014 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

138 desks (rank 1 per coin) of the universe screen 51502348081. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 134; timing loses money: 4.
- Median drift share: 0.0. Time in a position: long +3.0 %, short +4.7 %.
- Desk P&L from longs 12417.3 vs shorts 18169.5 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 6 | 0 | -0.01 | 0 |
| $10–50M | 17 | 0 | 0.0 | 1 |
| $2–10M | 17 | 0 | 0.003 | 1 |
| < $2M | 98 | 0 | 0.0 | 2 |
