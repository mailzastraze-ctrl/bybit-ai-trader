# Ross Cameron's rules on Bybit (H9–H11)

Plan: project doc `claude/prompts/ROSS_CAMERON_PLAN.md` (owner, 29.11.2026). Lab: `cameron/`,
`research/cameron/`, `.github/workflows/cameron-lab.yml`. **Research only:** nothing here trades,
nothing reaches the live server, and none of these paths redeploys Railway.

The question: do the trading rules Ross Cameron (Warrior Trading) publishes have an edge when they are
written down as an algorithm and tested on similar Bybit assets — or is the money in the media and the
courses? This document answers what can be answered before any computation: what his rules are (each
with a source), what can be mechanised, what is claimed and what was checked independently, and the
pre-registered test. The numbers come from the lab run (`research/cameron/REPORT.md`).

## 1. Who and what

- Founder of Warrior Trading (2012), a day-trading education business: courses, a live chat room,
  scanners, a simulator; book *How to Day Trade: The Plain Truth* (2023, 218 pp., "20 guardrails").
- Style: long-only momentum in US small caps that are already moving ("buy high, sell higher"),
  mostly in the first hours of the session, holding minutes.
- Headline claims: $583.15 → $100,000 in 44 days (2017 small-account challenge), later "over $10M",
  "$12.5M", "$18.5M" of profit; 2016 +$222,244.91; 2023 over $300k; monthly broker statements on his
  site and an "independent accountant's report" of them.

## 2. His rules, with sources

### 2.1 Stock selection — the "five pillars"
| Pillar | Rule | Source |
|---|---|---|
| Relative volume | ≥ 5× average (30–50-day); older page: ≥ 2× "for this time of day". He says ~98 % of $3.3M came from RVOL ≥ 5 | Warrior PDF "Stock Selection"; FTC complaint ¶42; warriortrading.com momentum page |
| Up on the day | ≥ 10 % (scanners sort by % gain) | five-pillar descriptions, Warrior scanner material |
| News | a catalyst (FDA, earnings, contracts…) | watch-list videos, five pillars |
| Price | $2–$20, sweet spot $5–$10 | blog, five pillars |
| Float | < 10M shares (some versions < 20M); "float rotation" (volume ≥ float) a plus | five pillars, Entrepreneur article |

Bonus signs: recent reverse split, "blue sky" (no resistance above), a hot theme. He trades "the most
obvious stock" — the top of the gainers list.

### 2.2 Setups
- **Micro pullback** (his core scalp since ~2020): in a strong move the stock pauses for 1–3 candles
  (1-minute or 10-second chart); "I enter when the first 1-minute candle breaks its own high after the
  pullback"; "my stop always goes just under the pullback low"; works in hot markets, "if you're seeing
  choppy price action or weak volume, stay out". (warriortrading.com micro-pullback / pull-back pages;
  SAC "Micro Pullback" PDF: stop at the low of the micro pullback, wait for volume and a break of the
  highs.)
- **Bull flag / first pullback**: a squeeze of tall green candles, then "2–3 red candles to form a
  pullback"; entry = "the first candle to make a new high"; max loss = "the lowest point of the
  pullback"; target = "retest of the high of the day and then continuation". On 1-minute and 5-minute
  charts; after 11:30 ET only the 5-minute chart. (bull-flag pages, momentum-strategy page.)
- **Pullback to 9 EMA / VWAP** (older page): after 5+ green candles, a pullback to the 9 EMA or VWAP
  shaped like a bull flag or flat top; buy the first 5-minute candle to make a new high; add on the
  break of the high of day; stop at the pullback low; on the rest "raise that stop to the low of the
  last 5-minute candle".
- **Breakouts**: "I exclusively focused on breakout trades for nearly a decade" (before 2020); high of
  day and pre-market high as levels; "breakout or bailout".
- **1-minute scalp**: buy the micro dip, sell into the next half- or whole-dollar level; exit on
  exhaustion (smaller green candles, topping tails, shooting stars).

### 2.3 Entry, stop, target, scaling
- Entry: a buy-stop above the previous candle's high ("first candle to make a new high").
- Stop: just under the pullback low; typical 10–20 cents on a $5 stock (2–4 %).
- Target: profit-loss ratio 2:1 ("20 cent stop and 40 cent target"); "I will sell 1/2 when I hit my
  first profit target … I then adjust my stop to my entry price on the balance".

### 2.4 Size, daily limits, time
- Position size from the stop: "not more than $200/trade" with a 20-cent stop (older page); later
  thousands of shares; "take 2× size on A-quality setups" (2016 review).
- **Cushion**: start the day at a quarter of normal size, "don't size up until you're already up at
  least $1,000 on the day"; after a max-loss day, cap shares until a cushion is built.
- **Max daily loss**: a hard stop for the day; stop when the day's profit is given back by half after
  the daily goal; small-account challenge leg 2: at most 10 % of the account at risk per day.
- **Time**: mostly the first two hours of the session ("focus on those two hours"); 1-minute charts in
  the morning, only 5-minute after 11:30 ET.
- **Trades**: several per day; "over 24,268 day trades" by October 2023.

### 2.5 What he says his numbers are
- 71.4 % accuracy, average winner ≈ $1,800 vs average loser ≈ $761 in a "$1 million in 51 days"
  episode; months at "about 60 %" accuracy; red days at 25 %.
- 2017: $583.15 (1 Jan) → $41,970.41 (6 Feb), $100k in 44 days, offshore broker (PDT rule); $1M of
  profit by May 2019.
- 2019: "big wins followed by slightly smaller losses … throughout 2019", account reset to a new
  small-account challenge.

## 3. What can be an algorithm and what cannot

| Mechanical (tested here) | Discretionary (not reproducible) |
|---|---|
| % up on the day, relative volume, high of day, VWAP | reading the tape and the Level 2 book, hidden sellers, "the ask is thinning" |
| pullback length, first candle to make a new high, stop at the pullback low | "the most obvious stock" among several, A vs B quality, conviction ("99 %") |
| 2:1 target, half off, stop to entry, trailing on candle lows | exits on "exhaustion", topping tails, whole/half-dollar feel |
| time window, flat at the end | news quality, halts, offerings risk, the market's "hot" or "cold" phase |
| fixed risk per trade | cushion, sizing up on A setups, stopping after giving back half |

The test therefore checks **his published rules in mechanical form**, not his personal skill.

## 4. Claimed vs independently checked

- **His own results** are documented by monthly broker statements and an accountant's report on his
  site. That supports that *he* made the money in *his* accounts; it does not show what the method does
  in other hands, and it is published by the business that sells the method.
- **FTC v. Warrior Trading, Inc., Warrior Operating Inc. and Ross Cameron** (D. Mass., 3:22-cv-30048,
  April 2022; allegations, settled by a stipulated order):
  - ads showcased Cameron's results as "profitable" and "scalable"; "the vast majority of customer
    accounts actually lost money";
  - simulator data Nov 2020–Mar 2021: 74 % of accounts lost money, 10 % earned more than $90 (¶82);
    broker-rebate data May 2018–May 2021: "the vast majority of customers made no money or lost
    money" (¶85); the company did not track typical results (¶¶53, 60, 78–80);
  - revenue "tens of millions of dollars" Jan 2018–Mar 2021, > $12.8M spent on advertising (¶¶25, 28);
    customers told to open several small accounts to get around the PDT rule (¶48);
  - order: $3M consumer redress (the FTC later returned ≈ $2.9M), ban on unsubstantiated earnings
    claims. Warrior Trading's statement: the settlement is "regarding consumer disclaimers", the
    truthfulness of Cameron's earnings "is not in question".
- **Base rates for day traders** (independent, peer-reviewed or official data):
  - Brazil, every individual who started day trading mini-index futures 2013–2015 and persisted >
    300 days: 97 % lost money, 1.1 % earned more than the minimum wage, no evidence of learning
    (Chague, De-Losso & Giovannetti 2020);
  - Taiwan 1992–2006: less than 1 % of day traders predictably earn positive abnormal returns net of
    fees (Barber, Lee, Liu & Odean, *J. Financial Markets* 2014).
- **Survivorship in what we see:** challenges that went well are the ones that are retold; a reset
  ("starting over") follows weak stretches (2019), and at least one small account was blown up (a hotkey
  error, by his own account). One famous trader out of very many is not evidence that the method works
  for the many.
- **Scale of the business vs the trading:** by the FTC's figures the business took in tens of millions
  in Jan 2018–Mar 2021, while his reported trading profit crossed $1M in May 2019 and $3.3M over ~3.5–4
  years. Both can be true at once; neither number is the method's expected value for a student.
- **Crypto priors cut both ways:** big coins show momentum within days of abnormal returns (Caporale &
  Plastun 2020, BTC/ETH/LTC); small-coin pump-and-dumps show "dramatic increases in prices, volume, and
  volatility, followed by quick reversals" (Li, Shin & Wang, *JFQA* 2025). Hence both null models.

## 5. Translation to Bybit (written before the first run)

| His rule | On Bybit perpetuals | Why |
|---|---|---|
| up ≥ 10 % on the day | close ≥ +10 % vs 24 h earlier, at an hourly close | 24/7 market: the last 24 h are the "day" |
| RVOL ≥ 5× | 24 h quote turnover ≥ 5× the coin's average 24 h turnover of the 30 days before (≥ 95 % of those hours present) | a 24 h sum holds every clock hour once = "normal for this time" |
| news | none — its trace is price and volume | no news feed |
| price $2–$20 | dropped | a coin's unit price is arbitrary |
| low float | not a filter; results by liquidity bucket (30-day median daily turnover ≥ $50M / 10–50M / 2–10M / < $2M) | no float data; turnover is the nearest proxy |
| the morning, two hours | the 2 hours after detection, entries only then, flat at the end; 60 minutes before detection only as chart history | his "two hours"; a day trader is flat |
| high of day, VWAP | 24 h high; VWAP anchored 24 h before detection | his are the day's |
| 10-second chart, tape, L2, halts | not reproduced | Bybit klines are ≥ 1 minute, no L2 history |

One event per coin per 24 h. Every Bybit USDT perpetual, closed contracts included (the portfolio
lab's listing: 816 coins, 304 closed; history from 2023-08-18).

### Hypotheses (`research/cameron/hypotheses/`, registered 29.11.2026, no parameter fitted)
| Id | Setup | Entry | Stop | Exits |
|---|---|---|---|---|
| H9 | micro pullback, 1 m | after a new high of day, a pause of 1–3 candles (≥ 1 red, above VWAP); buy-stop at the previous candle's high | the pause's low | ½ at 2R, stop → entry, rest trails the last 1-minute low; flat after 2 h |
| H10 | bull flag, 5 m | after a new high of day, 2–3 red 5-minute candles above VWAP; first 5-minute candle to make a new high (crossed on 1-minute bars) | the pullback low | ½ at 2R, stop → entry, rest trails the last completed 5-minute low |
| H11 | high-of-day breakout, 1 m | after a completed 5-minute candle entirely below the high of day (above VWAP), the first 1-minute candle above it | the base's low | as H9 |

Common: a stop must be 0.25–5 % from the fill (inside 0.25 % the round-trip fee alone is ~½ R; his
own stops were 2–4 %). Same-bar rules are conservative: a stop before a target; on the entry bar only
what its close proves.

### Costs, in R
- Taker 0.055 % per side on every fill (targets too), slippage per side by bucket: 3 / 6 / 12 / 25 bp,
  funding at every funding time inside the trade. R = (gross − fees − funding) ÷ risk at the fill.
  A stress line repeats the history with slippage × 2.
- **His 100× account growth is a sizing fact, not an edge**: the report shows what the same trades do
  at 0.1 %, 1 %, 2.5 % and 10 % of equity per trade (illustration only; the demo would risk 0.1 % at 1x).

### Null models (instead of shuffled days)
1. **Random entry in the same event windows:** as many longs as the hypothesis made, each at a random
   minute of a random event window of the period (every window, traded or not), with a risk drawn from
   the hypothesis' own trades and the same exits; 200 replicas. Drawing only from the windows the
   hypothesis traded in would be biased: those windows were chosen by a breakout that came later, and
   a random entry before it would "know" it.
2. **The fade:** a short at the same moment and price, the risk mirrored above, the same exits mirrored.

### Criteria (owner's plan §5, written before the run)
"His principles work on Bybit" only if **all** hold:
1. history (before the sealed year) ≥ 300 trades;
2. mean R after costs > 0, with the daily t ≥ 2.5 (R summed per UTC day, every calendar day, days
   without a trade = 0) — and the Newey–West t ≥ 2.5 as well;
3. better than both null models (above the random replicas' 95th percentile and above the fade);
4. the sealed year (29.11.2025–28.11.2026), opened once, in plus (total R > 0).

Then a shadow (signal journal ≥ 7 days, bot signals = engine signals) and a demo sleeve only with the
owner's explicit OK, judged by forward v2 after ≥ 90 days. Otherwise: **does not work** — a statement
about his published rules in mechanical form on Bybit, not about his personal discretionary skill.
H9–H11 are judged separately; none is picked after the fact.

## 6. Data and load (before the run)
- Hourly candles of every perpetual (~3.3 years): one request per 1,000 bars → about 12–13k
  requests (816 coins: 223 with ≥ 900 days, ~290 younger, 304 closed; upper bound 23.7k if every coin
  had 1,200 days). Then **one request per event** for its 180 one-minute bars (1,000 allowed per
  request): an estimated 10–30k events. The `estimate` job prints the figure from the portfolio
  panel before any download.
- Throttle 4 requests/s over all threads (`--rate`), a budget per step, incremental caches: ≈ 2–3 h
  in total (≤ 4.5 h at the upper bounds), resumable.
- **Bybit's limit is per IP: 600 requests / 5 s = 120/s, shared with the live bot** (the relay is the
  bot's server). 4/s is ≈ 3 % of it. Not while the universe screen (12 shards, 03:23 UTC) or the
  portfolio lab (05:17) run — the workflow refuses 03:00–06:30 UTC.
- Railway: the relay is a GET proxy (one thread per request, no CPU to speak of). Data
  ≈ 12.5k × 80 KB + 20k × 15 KB ≈ 1.3 GB from the server to GitHub = **≈ $0.07 of egress** at
  $0.05/GB; Bybit → server is ingress (free).
- GitHub cache: ≈ 0.2–0.3 GB compressed for the crypto lab (10 GB per repository, shared with the
  screen and portfolio caches).

## 7. How fast the bot can be
- The bot is Freqtrade on **15-minute candles**. His entries are seconds to a minute (10-second and
  1-minute charts). A 15-minute bot cannot take a 1-minute micro pullback or a 5-minute flag; H9–H11
  are tested on 1-minute bars here.
- What could be reproduced, if history gives a reason: a separate light loop — the hourly scan finds
  the gappers, 1-minute klines over Bybit's websocket only for those few coins, and the entry as a
  **conditional (trigger) order resting on the exchange** at the trigger level, with the stop on the
  exchange. That reacts in seconds, at the 1-minute bar level of the test.
- Not reproducible: 10-second charts, tape and Level 2 reading, halts, news judgement.

## 8. Bybit US-stock perpetuals
- 286 US stocks and ETFs (listed since April 2026, median ≈ 122 days). Same test (`--universe stock`),
  marked **few data, no verdict**: 30 days go to the volume baseline, no sealed year exists.
- They are not the stocks he trades: Bybit lists large, liquid names, not $2–$20 low-float gappers.
- A fair test on his actual universe needs US intraday data with delisted names:
  - **Massive (Polygon.io) Stocks Starter, $29/month**: minute aggregates (also as flat files),
    5 years, all US tickers incl. delisted — one month is enough to download;
  - Stocks Developer $79/month: 10 years and trades;
  - Alpaca free plan: SIP minute bars since 2016 (delisted coverage unclear);
  - FirstRate Data: one-time ≈ $300–500, 1-minute bars since 2000 for ~16k tickers incl. ~7k delisted.
  - Float history is in none of these (shares outstanding at best); news catalysts would need a news
    feed. The owner decides.

## 9. Lab checks before any real data
- Exits and costs on hand-computed bars; each setup on a hand-made session; entries never depend on
  later bars (H9–H11, random paths cut and changed); sealed year closed until opened once, then frozen;
  a changed spec is never re-registered (`tests/test_cameron.py`).
- Calibration on synthetic data (not in the repo): on pure-noise minute paths around injected gapper
  events all three come out negative by about their costs (H9 −0.68 R, H10 −0.28 R, H11 −0.18 R per
  trade) and indistinguishable from random entry; with an injected drift after the events H10 and H11
  pass every history criterion, H9 is eaten by its costs. Against an exact tick path the bar-based exits
  agree to the cent, except H9's entry bar (≈ −0.05 R, against the setup).

## 10. Status
- 29.11.2026: research, translation, H9–H11 and criteria registered; the lab is written and tested.
  The first run needs the workflow on `main` (the relay accepts GitHub OIDC from `main` only).
- Order: `estimate` → `data` (crypto) → `report` without the sealed year → check coverage → once, the
  report with `open_sealed` → the stock universe.

## Sources
- Warrior Trading: micro pullback / pull-back strategy pages, bull-flag pages, momentum day-trading
  strategy page, 1-minute scalping page, "How Being a Great Loser…" (quarter size until up $1,000),
  max-loss and cushion posts, verified-earnings pages (2016–2026), FTC settlement statement
  (warriortrading.com/ross-cameron-ftc-lawsuit-settlement).
- FTC: complaint (ftc.gov …/2023198WarriorTradingComplaint_0.pdf), press release and business blog
  (April 2022), final order, refunds notice (≈ $2.9M).
- Chague, De-Losso, Giovannetti, "Day Trading for a Living?" (SSRN 3423101, 2020).
- Barber, Lee, Liu, Odean, "The Cross-Section of Speculator Skill: Evidence from Day Trading",
  *Journal of Financial Markets* 18 (2014).
- Caporale, Plastun, "Momentum effects in the cryptocurrency market after one-day abnormal returns",
  *Financial Markets and Portfolio Management* 34 (2020).
- Li, Shin, Wang, "Cryptocurrency Pump-and-Dump Schemes", *JFQA* (2025).
- Bybit API rate limits (bybit-exchange.github.io/docs/v5/rate-limit); Railway pricing
  (docs.railway.com/pricing); Massive / Alpaca / FirstRate pricing pages (checked 29.11.2026).
