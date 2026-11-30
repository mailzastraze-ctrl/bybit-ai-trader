# «Поток и стакан» — top-100, trade + order-book archives, fresh windows, weekly rolling exam (owner, 30.11.2026)

Owner, 30.11.2026: «Давай отойдем от идеи торговать колоссальным количеством монет. Давай сделаем патч в котором оставим
только топ 100 активов … Давай добавим индикаторов (реальных): стакан, объемы, всё что только можно»; «давай не будем
браковать стратегии которые не пережили огромные промежутки времени … будем отталкиваться от более свежих алгоритмов которые
работают последний год, 3 месяца, месяц»; «исправляй это немедленно и запускай глобальный пересчёт всего вообще заново
(только не испорти ничего)». ChatGPT's notes the owner relayed: real volume / CVD / book / liquidity imbalance / OI /
funding / liquidations; re-examine rejected strategies with the new features; measure each feature's contribution; select
by net expectancy, recent return, drawdown and out-of-sample stability; compare old and new on the same periods with
costs; never imitate missing history; keep the working core, replace only on proven improvement.

Research and shadow forward only. Nothing here trades; a confirmed result reaches demo only with the owner's explicit OK.

## Why
Until now every search (universe screen, intraday lab, «Поиск v3») saw only candles, funding, OI and premium. The engine has
OBV / MFI / VWAP but no search rule used them; nobody looked at who traded (taker side), large trades or the order book.

## Data (stage 1, `screener/flowdata.js`, `flow/universe.py`, `flow-lab.yml`)
- **Universe:** top 80 crypto + top 20 TradFi USDT perpetuals by the median daily turnover of the last 30 complete days.
- **Trades:** `public.bybit.com/trading` – every trade with its taker side, 2 years → 15-minute bars: OHLC, base and quote
  volume, taker-buy quote, trades, taker-buy trades, large taker buy / sell quote (≥ the previous day's 99th percentile).
- **Order book:** Bybit's daily ob200 archive (snapshots + deltas every 100 ms) from 01.12.2025 → the book rebuilt message
  by message, sampled at every minute's end → per 15-minute bar the mean spread and bid / ask quote in the best 10 / 50 / 200
  levels.
- **Funding and hourly open interest:** through the server's EU relay.
- **Liquidations:** Bybit keeps no history; they are recorded from now on (no imitation of the past).
The runners read the archives directly (checked 30.11: BTC's trades of one day 41 MB in 0.6 s; ARB's book 44 MB).

## The four champions first (`screener/flowchamp.js`, `flow-champions.yml`, manual)
Owner: «Для того чтобы было проще, лучше было бы запустить проверку с новыми мозгами трейдера на первых 4 стратегиях
чемпионах наших». MNT MACD 2h, UMA Bollinger reversion 4h, ARB EMA cross 4h, MEW RSI reversion 2h (the universe screen's
configurations, `research/recheck/report.json`), each on its own coin from the trade archive's bars: as it is, and with one
new entry condition at the signal bar – volume ≥ usual (and ≥ 1.5×), taker flow of the last 4 bars on the trade's side,
large taker trades on the trade's side, book imbalance (best 50 levels) on the trade's side, OI up over 24 h, funding not
crowded (≤ +0.01 % for a long, ≥ −0.01 % for a short), and ≥ 3 of 5 agreeing. Two readings: the strategy re-run with the
condition, and its own trades split into kept / dropped (Welch t: does the condition separate good from bad trades or
only trade less?). Periods by entry: 01.12.2024–30.11.2025 (no book) and 01.12.2025 → now. 64 rows: |t| > 2 about 3
times by chance. Report: `research/flow/champions/CHAMPIONS.md`.

The exam, the registered rules and the report follow in stage 2 (this document is extended before the first exam run).
