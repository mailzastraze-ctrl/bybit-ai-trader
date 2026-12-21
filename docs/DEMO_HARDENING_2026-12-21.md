# Demo execution audit — 21 December 2026

Scope: Bybit **Demo**, no keys, real account, roster changes or forced closures. Signal formulas, approval/Examiner and frozen historical shadow records are not changed.

## Execution and capital

* The previous equal-margin mode bypassed account risk checks and logged excessive market quantity without preventing it. New entries are limited to 98% of Bybit's current `maxMktOrderQty` rounded down by quantity step, additionally limited by the wallet, initial ATR stop plus 0.2% cost allowance, the existing 8% book/4% side risk limits and per-slot risk allocation. A second check at confirmation rejects oversize or missing metadata. The liquidation-safe leverage ceiling is unchanged. Unused collateral stays unused; equal margin is a maximum target, not a promise to deploy all capital.
* Same-direction positions use correlations of aligned completed UTC hourly returns (up to 168 observations, at least 48 overlaps); unknown correlation is conservatively 1. No opposite-side credit or negative correlation is used to enlarge the base size. A concentration penalty reduces the new per-slot risk, not existing positions. Existing oversized positions keep their protective stops and remainder-exit recovery; no forcibly closed positions.
* The entry plan, once persisted, wins over the changing manifest. Missing ATR history is not replaced with today's ATR in live trading. Higher-frame reconstruction rejects ambiguous duplicate or off-grid base candles.

## Audit

Authenticated `GET /api/trade-audit` contains all recorded closed Demo trades, weighted exit price and fill count/window, net and gross when reconstructible, residual costs, observed price excursions, stop and split execution loss estimates, strategy/coin/side/reason/regime aggregates. Manual trades are visible but excluded from strategy evidence. Missing execution/ATR/benchmark data is explicitly unknown; no causal conclusion is inferred from a single trade. Existing exchange signal check and postmortem are retained.

## Prospective regime policy

Before 22 December 2026 00:00 UTC, register a single simple rule: bull if BTC's last **closed** hourly close is ≥1% above 24 hours earlier and ≥2% above 168 hours earlier; bear if ≤−1% and ≤−2%; otherwise mixed. Compare both policies at the same start and execution model; the variant blocks opposing entries. No live signal change or automatic promotions. Demo audit also reports a trade-level comparison (not a replay). Earlier trades are diagnostic only. The independent Examiner and genuinely prospective evidence must decide whether a strategy should adopt a filter. Do not optimize thresholds on this loss cluster.

## Shadow

Repair exact missing candle ranges without fabricating them. Retain last valid trade evidence separately from the current epoch; report current/stale/never-covered counts and specific source errors. Append current roster recipes without modifying any historical freeze. Atlas SOL runs its native 15m execution with 45m aggregated signals and actual Bybit quote turnover; the existing group C pooled hourly result remains hourly-only and labels the separately simulated Atlas member. A missing API range is still unavailable, not a claimed successful replay. Current report includes per-recipe P/L, fees, funding and regime/exit/side attribution and a paired prospective regime experiment. The timebase and results of the previously frozen hourly controls are unchanged.

## Verification

Direct local checks: single-order quantity, aggregate cap, unknown metadata, correlation alignment, split-fill attribution, causal regime classification, shadow endpoint rejection, benchmark, signal accounting, pool nomination, gap recovery, 15m execution and stable hourly result. Existing publication self-test covers nine validation cases. Full framework and actual deployment separately verified through CI and Railway.
