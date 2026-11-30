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

## Stage 2 — every configuration, the weekly rolling exam (`screener/flow.js`, `flow/report.py`, `flow/protocol.py`)
Registered before the first exam run: `research/flow/protocol.json` (hash-locked; a changed spec refuses to run).

**Information groups** (each configuration is tagged with the highest it uses; pools are nested): G0 price · G1 + volume ·
G2 + order flow (taker side, large trades) · G3 + order book · G4 + OI and funding.

**428 configurations.**
- 12 families on 15m / 1h / 4h with their two natural exits (quick: stop 1.5 ATR, 8 bars; target: stop 1.5 ATR, 2R, 32 bars;
  trend: stop 2 ATR, trail 2.5 ATR, 96 bars): taker-flow continuation with volume; flow against price (absorption /
  exhaustion, both directions); volume climax with rejection; stop sweep and reclaim with aggressive flow; large trades;
  reversion to the daily VWAP; VWAP break with volume and flow; book pressure; break in a thin book; bounce off a book wall;
  price move with rising OI; against crowded funding after the turn.
- The old search's 10 price rules (textbook parameters) on 1h / 4h, bare and with one confirmation each: trend regime
  (EMA 200), volume ≥ 1.5× usual, taker flow, large trades, book imbalance, OI rising.

**Trades.** The owner's engine without fees (funding charged); entries only ≥ 30 days into the asset's data and in liquidity
bucket A–C known the day before; costs per trade by that bucket (5.5 bp taker per side + slippage 2 / 5 / 10 / 25 bp).

**Weekly rolling exam** (Mondays from 05.01.2026). For lookback 30 / 90 / 365 days, pool G0…G4 and scope (per asset /
market-wide): the selection sees only trades closed before the Monday and trades the next 7 days under the bot's limits
(one position per asset, ≤ 80 open, ≤ 40 per side, 1/80 each). Selection: n ≥ 6 / 12 / 25 (market ×4); t of net bp ≥ 1.5
(market ≥ 2); still > 0 at 1.5× costs; last third of the window not negative; sum ÷ max drawdown ≥ 1; per asset the highest
t, market-wide the 3 highest. Base: a random configuration of the same pool for the same (date, asset) pairs, 20 seeds; and
cash. **Verdict:** a variant works if its daily P&L beats cash and its base (one-sided Newey–West, the larger p) after Holm
over the 30 variants. **Primary variant, named before the run:** per asset, 3 months, all information (`asset-90-G4`).

**Contribution of each group:** G_k − G_{k−1} on the same days (Newey–West t). **Old selection on the same days:** «Поиск
v3» exam S0 (the universe screen replayed, all coins). **Forward:** every Monday's picks frozen in `research/flow/forward/`.

**Honesty:** no imitation of missing history (book from 01.12.2025, OI ~400 days, liquidations recorded from now); today's
top 100 for the whole history (survivorship); the best variant is picked on the exam itself, so the forward is the clean test.

## On the server (`aitrader/flowlab.py`, `aitrader/liqrec.py`, `static/flow.js`) — owner's go 01.12.2026
- **Top-100 on demo** (owner: «оставим только топ 100 активов»): the coin desks and the TradFi lane take new entries only on
  the latest universe the lab sent (`flow_status` with the universe step) and on the four champions' coins (MNT, UMA, ARB,
  MEW, kept even outside the hundred). Other positions end on their own rules. A missing, short (< 50) or stale (> 14 days)
  list → no limit. Off: env `FOCUS_TOP=0`.
- **Liquidations from now on:** a daemon thread in the manager records Bybit's public `allLiquidation` stream for the
  top-100 (per 15-minute bar: long / short liquidated quote, count) → `liq:<day>`, `/api/lab/liquidations` for the lab.
  Never trades; reconnects on errors; off: `LIQ_RECORDER=0`. Liquidation features enter the lab only once enough days exist.
- **Control room:** «Обзор» card and «Лаборатория» → «Поток и стакан»: progress, the focus, the champions (every condition,
  limit-order execution), the exam's 30 variants, each information group's contribution, every configuration, the frozen
  forward; a variant's curve against its random base and its trades on the coin charts (`fl-` ids).

## «Карта перевеса» — where the expected move beats the cost (`screener/flowmap.js`, `flow-map.yml`, manual)
Owner, 01.12.2026: «я не верю что мы не можем найти … выигрышную стратегию … дисбалансы и реальные моменты существуют, где
шансы высокого мат ожидания растут». Instead of another rule search: on the 20 most traded crypto perpetuals, from the trade
archive at one-minute resolution (2 years) and the book at every minute's end (from 01.12.2025), eight events (taker-flow
burst, large-trade burst, volume shock with a move, a liquidation-like move on 3× volume, extreme book imbalance, thin book
with a move, an OI jump, crowded funding at settlement) and the signed price move after 1 / 5 / 15 / 60 / 240 minutes.
Thresholds per asset from the first half (search), the trade direction from its sign, the second half out of sample;
day-clustered t; against ≈ 4 bp (limit orders) and ≈ 15 bp (market orders) per round trip. Report
`research/flow/edgemap/EDGEMAP.md`. A strategy is built only where the out-of-sample move clears the cost.
