# Intraday lab — «Отбор v2» (owner, 29.11.2026)

Plan and the two review rounds with ChatGPT: project doc `claude/PATCH_SELECTION_V2.md`. Research only, outside `src/**`: nothing here trades or restarts the bot; anything that reaches demo needs the owner's explicit OK in the chat.

## Why
The universe screen that picks experiment 2's desks searches 10 bare rules on 2h–12h, 0.5–12 trades a month, one coin at a time (~80 000 variants per coin, the winner has ~34 trades). On 34 trades no test can tell an edge from luck: 569 configurations passed the seven checks against 414 per decoy copy, 3 coins beat luck. Only 3 of 10 rules have any trend filter, the bot's entry genes and exits are never tried (`screen.to_params` pins `htf_trend` and `vol_regime` to 0), 292 coins younger than 900 days are never screened, and the search sees only the coin's own candles. The owner's main idea stays: an actively trading intraday system with regular demo trades.

## Built so far
1. **Entry filters for the search** (`screener/combo.js`, the owner's engine unchanged). Filters only remove entries.
   - Twins of the bot's genes, bar for bar (`tests/test_combo.py`, 5 rules × 14 filter sets, 1h and 4h): higher-timeframe trend, volatility regime, session (Asia / Europe / US / Europe-or-US), no weekend, macro-event guard, side (long only / short only = the sleeve's `sides`).
   - Lab only until the bot gets them (`needs_bot`): ADX trend / range, BTC regime.
2. **Data** (`intraday/data.py`, workflow `intraday-lab.yml`, daily 06:41 UTC, 8 shards through the EU relay): every crypto USDT perpetual Trading ≥ 180 days plus closed contracts; ~2 years of 1h candles (30m / 4h / 1D built from them), 15m for the 150 most traded, 1h premium index, 4h open interest, funding; BTC and ETH in every shard as context. Incremental cache per shard.

## Market-wide event lab (owner, 29.11 late: «супер надежный алгоритм … на весь рынок Bybit хотя бы 1–3 сделки в день, но надёжных»)
The goal changed from "a strategy on every coin" to **a few reliable trades a day across the whole market**: one rule on every coin at once, trading only rare strong signals, so each rule has thousands of past trades and the luck control has real power.
- **Registered before any real-data run:** `research/intraday/hypotheses.json` – REV hourly residual reversal (priority 1 of the deep research), MOM its opposite branch, PREM premium-index extreme, FUND funding extreme after the price turns, OI price × open interest; 126 configurations × 4 liquidity groups = 504 tests.
- **Execution** (`intraday/events.py`): signal on the close of hour t from strictly past estimates; entry at the open of t+1; exit at the open of t+1+hold or the stop 3σ√hold (stop first, gaps at the open); a coin is locked for `hold` hours after a signal; taker 5.5 bp/side + slippage 2 / 5 / 10 bp by bucket A / B / C, bucket D (< $2M a day) never trades; funding at every settlement held; stress × 1.5.
- **Luck control** (`intraday/lab.py`, `intraday/stats.py`): the whole search repeated on 200 null markets (each hour's moves × one random sign shared by all coins: volatility, tails and co-movement stay, predictability goes); a hypothesis must beat the null markets' 95th percentile of the best t (G1), hold on validation at t ≥ 2 and at 1.5× costs (G2), pass Hansen SPA over all its configurations (G3, conservative p, B = 2000, Politis–White block length), Deflated Sharpe ≥ 0.95 against the null markets' trials (G4), ≥ 20 coins with no coin > 25 % of the profit (G5), and be positive in the sealed last 120 days, opened only after `choices.json` is written (G6).
- **Calibration** (synthetic markets, `tests/test_intraday_lab.py`): no edge → nothing confirmed (2 of 2 markets); a planted reversal worth +17 bp a trade after costs → confirmed; +6 bp → not confirmed (too weak to call reliable). Each real run also reports its power on null markets with +10 / +20 / +30 bp planted.
- **Workflow:** `intraday-lab.yml` (daily): data → lab → `research/intraday/REPORT.md` and the control room (progress while it loads, then the whole report: `aitrader/eventlab.py`, `static/eventlab.js`). A confirmed hypothesis goes to demo only as its own sleeve with the owner's explicit OK.

## Agreed design (before any run on real data)
- **Lane:** entries 15m / 30m / 1h, context 4h / 1D, holding ≤ 24 h (separately ≤ 48 h), 10–40 trades a month per coin; 0.1 % risk, 1x.
- **Pooled search:** groups by liquidity, volatility, beta to BTC and age, recomputed monthly on point-in-time data; per-coin estimate shrunk to the group (normal–normal empirical Bayes, day-clustered, block bootstrap over days); the final pick per coin is individual.
- **Grammar:** signal + regime first (no filter / 4h trend / ADX range / BTC regime – regimes inside the budget), then ≤ 1 more filter, then exits. Budget per family and group 50–150 configurations: 40 % signal + regime, 30 % extra filter, 20 % exits, 10 % neighbours; Sobol sampling; every attempt journaled; a family's budget grows only after a stable edge.
- **Hypotheses (priority, subject to the deep research):** BTC lead–lag; residual relative strength; breakout / false breakout; price × volume × OI; funding and premium; volatility squeeze; intraday seasonality. Deferred for data: CVD (Bybit candles have no aggressor volume) and liquidation cascades (no history in Bybit's API).
- **Luck control (all of it, at the level of the final coin–strategy assignment):**
  - decoys run the same search and the same "best per coin" pick; block length fixed in advance from the autocorrelation of returns and features and the holding time (≥ 3× median holding as the starting rule), 6 / 24 / 72 / 144 h as sensitivity; synchronous across coins;
  - external features tested by a circular shift ≥ 7 days (multiple of 24 h, seam excluded), BTC shifted for all coins at once, OI / funding / premium also shifted jointly; block shuffles within regime buckets;
  - random entries with the same side, frequency, regime and exits;
  - FDR ≤ 10 %; Hansen SPA over every configuration in the selection on synchronised daily net returns, across families too; Deflated Sharpe ≥ 0.95 for the winners with all attempts (N_eff = 1 + (N − 1)(1 − ρ̄), checked at full N and against a block bootstrap of the maximum Sharpe);
  - nested purged walk-forward with embargo, a sealed final period opened once.
- **Calibration first:** the whole procedure on synthetic data without any edge and with a planted edge of known size (e.g. +0.1R on 300 trades). If it cannot find a planted edge, the selection is broken; if it can, scarcity in real data is real.
- **Execution:** taker / taker 0.11 % a round trip plus slippage by liquidity bucket, stress at 150 %; a limit order counts as filled only when price trades through the level (an approximation); 1-minute re-simulation of the finalists, identical for real strategies and decoys.
- **Targets:** ≥ 300–500 unseen trades per group, ≥ 100 per coin for its own estimate, net ≥ 0.10R, PF ≥ 1.2. No R² / thirds gate in this lane (regime robustness instead); R² stays in the owner's ranking. The swing lane keeps its seven checks unchanged and stays the control.
- **Owner's rules stay:** every coin gets its best profitable strategy; "confirmed" and "positive history without confirmation" are separate labels, never a filter; limits 8 % / 4 %, no cluster limit, no automatic switching (a new choice is the owner's `DESK_EPOCH`).
- **Parity before demo:** entries, exits, size, stops and the order of events, engine = bot. One trade per coin in the bot, so an intraday and a swing strategy never trade the same coin at once; how intraday reaches demo is the owner's decision on the results.

## Cross-market families

The [cross-market replay](../research/cross-market-v1/RESULT.md) defines hourly spot lag and local perpetual pressure with a BTC/ETH hedge, uses native Bybit data, and compares joint signals against simpler controls. The report links the registered variants, full journals, turnover-matched comparisons, beta hedge diagnostic, and repeatable entry point.
