# Portfolio lab (patch 29.11.2026)

Plan: project doc `claude/PATCH_2026-11-29.md` (stages 1–4). This file describes stage 1, which is
live in the lab. **Shadow only:** nothing here trades, nothing is imported into the live server, and
none of its paths (`portfolio/**`, `screener/diagnose.js`, `research/portfolio/**`,
`.github/workflows/portfolio-lab.yml`) redeploys Railway or restarts the bot.

## Why
- The universe screen of 29.11 passed 569 configurations through the seven checks; each shuffled-history
  copy passed 414. About three quarters of the per-coin finds are luck-level; 3 coins beat the decoys.
- The decoys shuffle daily blocks of returns, which keeps each coin's drift. A desk that earns on a coin
  drifting down passes them as easily as the real history.
- The lab's own walk-forward data support one premium (TSMOM). The project's simulation gives
  market-neutral books ×1.8–2.9 in Sharpe against ×1.2–1.4 from adding correlated coins.

## What runs (`portfolio-lab.yml`, daily 05:17 UTC and on a push of its files)
1. **Desk diagnostic** (`screener/diagnose.js`, per universe-screen shard, read-only): each desk's
   history split into coin drift × average position and timing (Σe·r = n·ē·r̄ + Σ(e−ē)(r−r̄)), longs vs
   shorts, and median quote turnover. → `research/portfolio/diagnostics.json`.
2. **Panel** (`portfolio/data.py`): every Bybit USDT perpetual (crypto), closed contracts included
   where Bybit still lists them, daily candles and funding for ~3.3 years, cached incrementally.
3. **Book** (`portfolio/engine.py`, `hypotheses.py`, `book.py`): one weights → P&L function for
   history, the sealed year and the forward record. 10 bp per unit of turnover, funding charged
   (a long pays positive funding), a relative no-trade band of 25 %, a 10 % yearly volatility target,
   and never more than 1x (Σ|w| ≤ 1). Universe per day: top 50 by 30-day median turnover, listed ≥ 90
   days.

## Hypotheses (`research/portfolio/hypotheses/*.json`, registered 29.11.2026)
| Id | Construction | Sealed year |
|---|---|---|
| H1p | TSMOM portfolio: sign of the 7/30/90-day trend, inverse volatility, directional | replication (TSMOM was chosen on this history) |
| H4 | cross-sectional momentum 7/14/28 days (skip 1), top vs bottom quintile, dollar-neutral | one-time hold-out |
| H5 | funding carry: short the highest 7-day funding quintile, long the lowest, dollar-neutral | one-time hold-out |
| H8 | alt drift: long BTC, short the other top-50 coins except ETH, dollar-neutral | replication (suggested by this history) |

## Rules
- Registration once: `history` and `sealed` (the 365 days before 29.11) are computed the first time a
  hypothesis is seen and never again. A changed spec is never re-registered: its record stops
  (`spec_changed`).
- Forward: one row per complete UTC day from 30.11, appended, never rewritten; a later difference is a
  `revision`. A day with < 80 % of the previous day's coins is not recorded (partial download).
- Verdict: before 90 valid days a direction only; "works" = forward v2 (≥ 90 days, daily t above the
  anytime-valid boundary, alpha over BTC > 0). Stop: forward drawdown beyond the 99th percentile of
  the registration history's drawdowns over the same number of days.
- These results never replace the forward record of the benchmark or H1. Demo execution needs the
  owner's decision and ≥ 7 forward days without divergence (PATCH stage 4).
