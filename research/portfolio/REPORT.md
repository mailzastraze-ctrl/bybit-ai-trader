# Portfolio hypotheses — forward book

Updated 2026-12-09T07:20:48+00:00. Data: 817 coins (303 closed contracts), 2023-08-18 → 2026-12-08. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 9 / +2.8 % / +1.1 % / -0.57 | +4.3 % | 0.18 / -0.165 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 9 / -1.1 % / +1.4 % / -3.17 | +3.5 % | 0.372 / -0.011 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 9 / +0.6 % / +1.1 % / 0.23 | +5.2 % | 0.327 / -0.018 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 9 / -3.1 % / +4.0 % / -1.41 | +4.8 % | 0.462 / -0.008 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

159 desks (rank 1 per coin) of the universe screen 48227183686. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 156; timing loses money: 3.
- Median drift share: 0.0. Time in a position: long +2.5 %, short +4.1 %.
- Desk P&L from longs 14697.8 vs shorts 20199.0 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 12 | 0 | -0.005 | 0 |
| $10–50M | 16 | 0 | 0.001 | 2 |
| $2–10M | 22 | 1 | -0.002 | 0 |
| < $2M | 109 | 1 | 0.001 | 1 |
