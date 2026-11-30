# «Поиск v3» — selection exam and market-wide grid (owner, 30.11.2026)

Plan and the two review rounds with ChatGPT: project doc `claude/PATCH_SEARCH_V3.md`. Owner's go: «Делай весь патч и сразу деплой». Research and shadow forward only: nothing here trades, nothing changes the desks of experiment 2; the control-room page is read-only. A confirmed result reaches demo only as its own sleeve with the owner's explicit OK.

## Why
The owner asked how good the strategy search and selection are and whether more computation would find more profitable algorithms. Measured on 30.11: the daily universe screen runs ~17.8 M backtests in ~10 minutes on 12 runners; 580 configurations passed the seven checks against ~387 per shuffled-history copy (≈ ⅔ luck level); the null-history recheck confirmed 0 of 148 coins; the median selected configuration has 38 trades in 2.8 years. GitHub runners are free for this public repository (20 jobs × 4 vCPU) and ~80 % idle. **The limit is statistical power, not computation**: more variants on one coin raise the luck ceiling as fast as the finds. Power comes from more trades per hypothesis and from testing the selection procedure itself.

Correction (ChatGPT): «p ≤ 0.0007» is what one coin alone needs under Benjamini–Hochberg (q 0.10, 148 coins); with 200 nulls a group of ≥ 8 coins that each beat every null passes together. Today there are 3 (MNT, UMA, ARB).

## Protocol (registered before any run: `research/search3/protocol.json`, locked by its hash)
**Step 0 — data.** 2h candles + funding of every crypto USDT perpetual from its launch, closed contracts included where Bybit serves them (`search3/data.py`); 4h / 6h / 12h built from 2h. The inventory gives, per date, the contracts with ≥ 900 and ≥ 180 days of real candles.

**Stage 1 — selection exam** (`screener/exam.js`, `search3/exam.py`). Every 21 days over ~1.5 years (26 dates, the last 3 sealed until the choices are written) the universe screen's procedure is replayed exactly (`swingTask`: 10 rules × 2h–12h, 500 draws, seven checks, own coin) on the coin's last 1 200 days of 2h candles before the date; eligible = ≥ 900 days of candles and still trading.
- **S0** = today's rule: per coin the passer with the highest yearly return ÷ drawdown × R² (profitable).
- **S3** = two stages: the 50 best passers over all coins → each on every eligible coin before the date → highest pooled Newey–West t; traded only where the pair passes the per-configuration checks (`fixedTask`). Control: a random one of the same 50.
- **Bases:** one random S0-eligible passer per coin for the window (100 portfolio runs); cash.
- **Portfolio as the bot:** equal notional 1/80, ≤ 80 open, ≤ 40 per side, one position per coin; a position lives by its own rules across a window boundary and blocks the coin's new pick until it closes.
- **Costs:** 5.5 bp taker per side + slippage by the entry day's liquidity bucket (trailing 30-day median daily turnover known the day before: A ≥ $50M 2 bp, B ≥ $10M 5, C ≥ $2M 10, D 25), funding at its settlements; stress × 1.5.
- **Statistics:** paired difference of daily portfolio P&L incl. days without trades; Newey–West t; stationary block bootstrap (Politis–White) for p and the bp-per-trade interval; MDE = 2.84 × SE. No null markets in the exam itself: the inference is out of sample.
- **Verdict:** S can select if its daily P&L beats the random base and cash with t ≥ 2 on the open windows (Holm over S0, S3) and on the sealed windows.

**Stage 2 — market-wide grid** (`screener/grid.js`, `search3/grid.py`). 2 000 configurations (`s3lib.gridConfigs`), each one on every coin at once:
- 1 600 = 10 rules × 4 TF × 4 masks (none / trend EMA 200 / high volatility / both) × 2 exits × 5 window scales {0.5, 0.75, 1, 1.5, 2} of the textbook defaults; 200 = single filters (EU+US session, no weekend, macro event ±2 h, long only, short only); 120 = ADX trend / ADX range / BTC regime; 80 = stand-alone trend entry (EMA cross with its 24-bar slope / slope turn) × 4 TF × 2 exits × 5 lengths. Exits: trend (stop 2.5 ATR, trail 3 ATR) and target (stop 2 ATR, 2R). Trail as in `engine.js` (updated after the bar's exit checks, active from the next bar); sessions by exchange time zones with DST (`combo.js`); macro events `src/aitrader/data/macro_events.json`.
- Point-in-time universe: entries ≥ 180 days after a coin's first candle and in bucket A–C; the same costs and portfolio as the exam.
- Periods: external = before 2023-08-01 (the winner's external run only), search = 2023-08-01 → T − 240 days, validation 120 days, sealed 120 days.
- Gates: G1 best search t above the 95th percentile of 200 null-world searches (one random sign per 2h timestamp for all coins); G2 validation t ≥ 2, positive per trade and at 1.5× costs; G3 SPA over all 2 000; G4 Deflated Sharpe ≥ 0.95 against the null worlds; G5 ≥ 20 coins, no coin > 25 %, positive without the best coin cluster (1 − Pearson, average linkage, k = 8, ≥ 120 common days; younger coins one extra cluster) and without the best UTC month, on search and on validation; G6 sealed positive, also without the best cluster and month; G7 external ≥ 60 trades and positive. `grid/choices.json` is written before G6/G7; the grid runs once.
- **Calibration:** in null worlds the 2h prices move in the trade's direction for 12 4h bars after every executable signal of EMA 12/26 4h (trend exit), by X bp + the round trip's cost; later signals recomputed. X = 0 / 20 / 50 bp net with 20 / 250 / 20 worlds; power = share where the whole gate chain confirms (Wilson interval), plus the net bp the strategy really earned.

**Forward (shadow).** From 01.12.2026 every 21-day date's picks are frozen in `research/search3/forward/` at the first run after the date and never recomputed. Evaluation on 23.02.2027: S0, S3 (each must beat base and cash) and the grid winner (from its first date after the choice), Holm over the three at 5 %.

## Workflow and control room
`search3.yml` (daily 00:37 UTC + manual): plan → list → fetch ×16 → panel → exam a/b/c ×16 → grid ×16 (≤ 14 at a time, a deadline inside the 6 h limit) → merge → `research/search3/REPORT.md`, `report.json`, choices, forward picks → the control room («Лаборатория» → «Поиск v3»; overview card): verdicts, stages, every date, the grid's chosen configuration with its 7 gates, the calibration, all 2 000 configurations, the forward; a click opens a portfolio's or configuration's curve, coins and trades on the coin charts (`aitrader/search3lab.py`, `static/search3.js`, `/api/search3`, `/api/search3/detail`).

## Not done on purpose
No optimizer (genetic or Bayesian search raises the luck ceiling as much as the finds); no hundred new indicators; PBO/CSCV, GPD tails, per-coin null catch-up, shorter timeframes and new feeds deferred.
