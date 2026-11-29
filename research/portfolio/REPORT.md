# Portfolio hypotheses — forward book

Updated 2026-11-29T14:08:31+00:00. Data: 816 coins (304 closed contracts), 2023-08-18 → 2026-11-28. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 0 / – / – / – | – | 0.241 / -0.193 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 0 / – / – / – | – | 0.398 / -0.023 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 0 / – / – / – | – | 0.433 / -0.004 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 0 / – / – / – | – | 0.596 / -0.045 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

148 desks (rank 1 per coin) of the universe screen 46253256041. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 143; timing loses money: 5.
- Median drift share: 0. Time in a position: long +2.6 %, short +4.4 %.
- Desk P&L from longs 13611.7 vs shorts 18742.5 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 12 | 0 | -0.005 | 0 |
| $10–50M | 15 | 0 | 0.002 | 3 |
| $2–10M | 20 | 1 | 0.0 | 0 |
| < $2M | 101 | 2 | 0 | 2 |
