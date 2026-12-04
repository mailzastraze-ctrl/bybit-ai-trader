# Portfolio hypotheses — forward book

Updated 2026-12-04T08:02:46+00:00. Data: 817 coins (304 closed contracts), 2023-08-18 → 2026-12-03. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 4 / +0.1 % / +0.4 % / – | +2.9 % | 0.248 / -0.225 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 4 / -1.2 % / +1.2 % / – | +2.5 % | 0.416 / 0.016 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 4 / -0.9 % / +1.1 % / – | +3.1 % | 0.352 / -0.027 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 4 / -3.0 % / +3.0 % / – | +3.2 % | 0.533 / -0.027 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

157 desks (rank 1 per coin) of the universe screen 47272936434. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 153; timing loses money: 4.
- Median drift share: 0.001. Time in a position: long +2.5 %, short +4.3 %.
- Desk P&L from longs 12662.2 vs shorts 18617.1 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 11 | 0 | -0.007 | 0 |
| $10–50M | 16 | 0 | 0.002 | 3 |
| $2–10M | 22 | 2 | 0.0 | 0 |
| < $2M | 108 | 3 | 0.001 | 1 |
