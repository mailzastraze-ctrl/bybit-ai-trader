# Stage 2: first measured changes (2026-12-16)

Baseline: `f86b1d2a59b57a206d3c572f3dbc8d6fae261a64`. Source data: GitHub Actions shadow-book run 49887057160, artifact 17046230282 (shadow-native-6). All 30 hourly OHLCV histories, 567,104 candles. Node v22.16.0. Isolated operations, not full lab throughput. No changes to exam, protocol, approved strategies or trading.

* Rank: exact rolling strict percentile of Bollinger bandwidth, 6 lengths (10,20,30,40,50,60), window 250. 3,402,624 outputs compared exactly, no differences. Old median 2584.824 ms, new 597.106 ms, 4.329x. Includes parity for ties, invalid observations and prefixes.
* Bollinger reversion: reuse rolling mean and standard deviation for each length. 6 lengths, all 9 multipliers from 1.5 to 3.5, 30,623,616 pairs of masks; no differences. Old median 597.138 ms, new 163.084 ms, 3.662x in isolated kernel. Regression test compares directly against engine.js.
* Exploratory hierarchical interaction study, not an examiner result: 29 complete markets, 10,150 training and 5,423 validation examples. Training Jan–Mar 2025, validation Apr 8–May 24 2025; no sealed holdout. Signs of disjoint 12h and 24h past returns and volume relative to trailing 48h median; nested ridge regressions, 6h nonoverlapping next-open returns; fixed 15 bp round-trip cost and funding events inside the position interval. Order 1 MSE 0.0007460442, order 2 0.0007464682, order 3 0.0007469207; PF 0.675531 for all three, 3011 trades, mean -38.4355 bp. This particular hypothesis was rejected and not integrated. Funding at exact entry/exit timestamps was excluded in this exploratory proxy; no claims about profitability or examiner eligibility.

Remaining: full paired lab benchmarks, other engines (Atlas, Patternlab and independent labs), discovery-only higher-order hypotheses, operational verification. No claim that Stage 2 is complete.

## Continuation: acceleration masks (2026-12-17)

CI 49924202660 and 49924605085: both unit and real-image jobs successful. Latest logs show 695 passed / 6 skipped and 680 passed / 14 skipped respectively. Main had advanced ten research-output-only commits as of inspection.

Source: same immutable artifact 17046230282; 30 hourly assets, cut physically before 2025-05-25 UTC, 156,134 candles. Compare all 128 acceleration/deceleration configurations (8 lags x 2 modes x 8 thresholds), 39,970,304 individual real-data mask values exactly equal; additional invalid-input parity checked. Node 22.16.0, five alternating paired timed runs, identical configuration count and output checksum, one warmup per arm. Median 749.082 ms vs 183.382 ms, 4.085x isolated kernel speedup. The benchmark includes mask creation and checksum; it does not measure full lab throughput or search quality. Reproduction: node research/stage2/bench-accel.js <extracted artifact directory>. New integration regression exercises all parameter combinations and prefix invariance. No holdout is used and no trading or examiner code changed.

## Atlas and Patternlab continuation (2026-12-17)

Both exploratory kernel tests use the same artifact 17046230282 and the same 30 hourly histories physically cut before 2025-05-25 UTC (156,134 candles). No sealed holdout or examiner results used.

* Atlas DMI/ADX: share directional-movement and true-range smoothing in one packed, read-only cache entry; original formulas and operation order preserved. All 16 DMI catalogue periods, 4,996,288 values exactly equal (NaNs compared as NaNs). Go 1.23.2 local isolated kernel, seven alternating pairs: median 209.212 ms old, 144.293 ms new, 1.450x. Full Atlas Go regression added to unit CI; deployment not implied by the kernel result.
* Patternlab: hoist common causal series and reuse only repeated rolling windows; legacy feature names, index ordering, threshold calculations and formulas unchanged. 26,759,465 numeric values (feature matrices, calibration thresholds and ATR) exactly equal across 30 assets in the final bounded-window version; one timed paired pass 4509.546 ms vs 3632.406 ms, 1.241x. pandas 2.2.3, numpy 2.3.5. Single timed pair is preliminary; not a stable speed estimate and does not quantify peak RAM or whole-search throughput. Additional synthetic auxiliary-data parity test added. No change to search policy, simulator, gates or trading.
