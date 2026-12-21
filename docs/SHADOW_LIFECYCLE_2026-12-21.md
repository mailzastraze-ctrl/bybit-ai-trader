# Shadow continuation — verified delistings and Atlas data recovery

Scope: shadow research only. No modifications to Demo execution, active roster,
Examiner, strategy params, or historical frozen entries.

## Observed production evidence

The completed shadow run 50838262435 reported 3710/3722 current records,
11 retained records, and one never covered (Atlas SOL).
Native artifacts (IDs 17452484248, 17454526462 and 17453717904) showed
the AIOZ and PNUT hourly series were continuous from 2025-01-01 to,
respectively, December 19 and 17 at 09:00 UTC. The final reported candles
start at the very hour of delisting. Official derivatives announcements
confirm both contracts ceased trading at those times (sources in
research/shadow-book/delistings.json). The SOL hourly series is continuous;
the native 15m request repeatedly returned Bybit application error 10016.

## Changes

- Verified delistings are explicitly registered, excluded from new freezes
  at/after the cutoff, and not treated as active data outages. Frozen entries
  remain in the book. Replay through the last fully tradable candle and
  retain the last valid immutable trade ledger if archive recovery fails.
  Any position left at delisting remains an unresolved settlement, NOT
  a realized close based on the contract candle. Bybit uses an index-based
  settlement; this patch does not invent that price. Complete archive data
  is cached without requesting post-delisting candles.
- New Atlas shadow record uses a fixed 180-day 15m warmup before its original
  freeze (more than 5700 complete 45m frames vs the 96-frame Atlas warmup).
  This is not a restriction to the historical strategy search or test period,
  and does not move the freeze. Fetch exact native quote turnover and split
  a 10016 failing range in up to four levels, reject missing bars including
  the first one, and retain an immutable warmup anchor in metadata.
- Explicit terminal audit counts, separate delisted attribution, no
  nominations for delisted contracts, and stricter price/benchmark validation.
  Independent reference replay checks complete archived trade ledgers.
- Registry entries require verified official notices; automatic discovery
  and actual settlement-price reconciliation remain follow-up work.

## Verification

Regression cases cover the exact terminal endpoint, historical ledger
preservation, unresolved settlement, exclusion from the active wallet,
prospective exclusion from new freezes, exact 15m pagination with range
splitting and rejection of a missing first candle. The immutable audit uses
the last published archive, not a retrospective fit. Live data fetch and
publication still have to demonstrate current coverage in the next run.
