# Portfolio hypotheses — forward book

Updated 2026-12-03T08:39:26+00:00. Data: 817 coins (304 closed contracts), 2023-08-18 → 2026-12-02. Shadow only: nothing here trades.

Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.

| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |
|---|---|---|---|---|
| H1p TSMOM portfolio 7/30/90 d | +6.8 % / 0.67 / +7.4 % / -0.101 / 0.41 | 3 / -0.1 % / +0.4 % / – | +2.5 % | 0.237 / -0.215 |
| H4 Cross-sectional momentum 7/14/28 d, market-neutral | +2.1 % / 0.26 / +7.2 % / -0.053 / 0.1 | 3 / -0.7 % / +1.2 % / – | +2.4 % | 0.399 / -0.022 |
| H5 Funding carry, market-neutral | -8.1 % / -0.74 / +12.4 % / -0.022 / -0.86 | 3 / -0.5 % / +1.1 % / – | +2.5 % | 0.355 / -0.001 |
| H8 Alt drift: long BTC / short altcoins | -5.0 % / -0.46 / +11.4 % / -0.03 / -0.6 | 3 / -0.5 % / +0.8 % / – | +2.7 % | 0.586 / -0.036 |

Sealed year = the 365 days before registration, opened once. For H1p it is a replication (TSMOM was chosen on this history). History before it is in `record.json` for reference.

## Desk diagnostic: what the experiment-2 desks earn on (their own history)

153 desks (rank 1 per coin) of the universe screen 47045537057. Profit on the bar path = coin drift × average position + timing.

- Drift explains ≥ half of the profit: 0; timing ≥ half: 149; timing loses money: 4.
- Median drift share: 0.001. Time in a position: long +2.5 %, short +4.4 %.
- Desk P&L from longs 13020.1 vs shorts 18574.9 (engine %, all desks).

| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |
|---|---|---|---|---|
| ≥ $50M | 12 | 0 | -0.007 | 0 |
| $10–50M | 16 | 0 | 0.001 | 3 |
| $2–10M | 20 | 1 | -0.003 | 0 |
| < $2M | 105 | 4 | 0.001 | 1 |
