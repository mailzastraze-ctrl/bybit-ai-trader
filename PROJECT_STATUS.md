# PROJECT_STATUS

_Last updated: 2026-12-07 (demo leverage 7x, owner 07.12 02:38; demo roster: the 11 single-asset strategies that pass the correction for the number of checks, 1/N of the wallet at 2x per strategy; flow lab «Поток и стакан»; demo limited to the top-100 + the four champions; experiment 2: every Bybit asset, on each coin only its best strategy by stability × return; every TradFi perpetual on the trend rule). History: `CHANGELOG.md`. Forward-test rules: `docs/DECISIONS.md`. Rules for Claude sessions: `CLAUDE.md`._

## What runs
- **Railway** (one container, volume `/data`, EU West, Hobby plan): Freqtrade on **Bybit Demo only** (`demo_trading` is hard-required; 7x equal margin on demo since 07.12 02:38 Oslo, owner (2x from 06.12)), the manager (lifecycle, learning, manifest) and the web control room. No research on the server.
- **GitHub Actions research lab** (`research-lab`, public repo, 4 runners, a run every ~3 h): walk-forward, screener/autopilot, forward test of frozen strategies. It sends compact results to the server.
- Web: https://aitrader-production-cf456409.up.railway.app (basic auth: `WEB_USER` / `WEB_PASSWORD` in Railway). `/` control room («Монеты»: coin desks and the owner's choice, every figure on that coin; a click opens the coin's candle chart with demo and backtest trades and, under it, the strategy's whole backtest: figures, seen-by-search / check / after-the-screen split, equity curve, every trade; a TradFi table), `/explorer` the one strategy base (codes, trades per month on one coin), `/hq` 3D office (owner-maintained).
- No profitability is claimed. Numbers come from demo fills or walk-forward / forward tests after costs.
- **The system's result** = its own trades since the experiment's start 23.11 15:57 UTC (`aitrader.perf`, `SYSTEM_SINCE`; without the 2 trades of the defect fixed in #33), never the account balance (other projects use the same demo key). At 29.11: 26 closed, −16.2 USDT, PF 0.96.

## What trades on demo (06.12, owner)
- **Roster** (owner 07.12 00:29 Oslo: «Сделай уже нормальную систему … К 10 имеющимся нашим добавь минимум 2 стратегии от chat gpt»): new entries only for `config/demo-approvals.json` – 12 strategies, 1/12 of the wallet at 7x each (since 07.12 02:38; 2x before): our 10 (the 11 below without LIT) and ChatGPT's MNT MACD 2h 18/48/9 and SUI RSI 12h 5/25 (`research/candidates/`). The roster is stable: additions on top after the exam and the owner's word; removal only by his word or a proven data error. Before (06.12 22:42, «Ставь новый состав»): the 11 single-asset strategies that pass the correction for the number of checks (`claude/reports/2026-12-06-single-1h.md`), one per asset: SKL Z-score 1h, LIT Z-score 1h, VET RSI 1h, OG RSI 1h, BEL RSI 1h, ARPA Z-score 1h (`research/single1h/`), UMA Z-score 4h, JST Bollinger 2h, CHZ MACD 4h, ZEC MACD 6h, BNB MACD 12h (`research/single/`). Each chosen on the asset's early history and tested unchanged on its Bybit years. The owner's UMA Bollinger 2h and FLOKI stay known but open nothing new (`OWNER_DEMO_ENTRIES` empty); CAKE, MNT, ATH, ETHFI open nothing new; open trades end on their own rules. 1/11 of the wallet at 2x each.
- **Leverage** (owner 07.12 02:38 Oslo: «Вот и ставь 7 плечо на демо торговлю и не спорь со мной»): 7x on demo for new entries; open trades keep the leverage they opened with; real money stays 1x. Research: `research/portfolio-pooled/RECHECK.md` (one wallet, Bybit candles 28.10.2023–05.12.2026: 7x ×18,2, worst drawdown 20,2 %, 8 liquidations; 3,5x the highest without one).
- **Size** (owner 06.12: «Оставить 2x и правила о размере ордеров»; «Пусть всё так и будет работать, все надёжные стратегии нашей торговой демо компании пусть торгуют депозитом 1/количество торгующих стратегий умножить на 2 плечо»): each admitted strategy gets 1/N of the wallet at 2x; the 8 % / 4 % stop-risk caps do not apply in this mode. Exchange stops and the kill-switch stay.

### Before 06.12
- **Start over 01.12** (owner: «начинаем всё заново … первый подопытный mnt»): every bot trade closed at market, the system's record counts from that moment (kv `system_since`).
- **Only strategies that passed every check open trades** (owner 01.12, `DEMO_PASSED_ONLY`): the coin desks whose strategy beat luck in the latest universe screen (today MNT); all others, the TradFi lane included, only finish their open trades. A strategy that gets the mark later trades at once (owner 01.12 13:43; reaffirmed 02.12): only the highest-ranked latest green configuration per coin (desk_score = CAGR / DD × equity R²) is admitted independently of frozen picks and the old top-100 focus, within the existing hard whitelist and exclusions; other passers remain in reserve. One open position per coin, 1x and exploration sizing unchanged.

## What traded on demo before 01.12 (29.11, owner)
- **Coin desks – experiment 2** (`aitrader/desks.py`, `research/universe.py`): every Bybit USDT perpetual with ≥ 900 days of history is screened daily by the Strategy Lab autopilot (2h–12h, seven checks, decoys, 12 shards, `universe-screen.yml`); every coin gets **its single best profitable strategy by yearly return ÷ max drawdown × equity R²** among the configurations that passed the seven checks (the decoy comparison is shown, not a filter); a coin the screen found nothing on keeps its best profitable walk-forward strategy. Trade frequency plays no part. 0.1 % risk, ≤ 220 coins (`MAX_WHITELIST`).
  - Frozen per experiment: open coins are filled by later screens; a new choice only with the owner (`DESK_EPOCH`). The owner can pick any accepted configuration of a coin in «Монеты».
  - No guests: one strategy per coin. Open trades of experiment 1 end on their own rules.
  - Until the first universe screen is imported, experiment 1's desks keep trading.
- **Monthly TSMOM core:** off on demo (owner, 23.11); stays the forward benchmark and H1.
- **Fresh start (owner, 23.11: "the previous stage failed, everything starts anew"):** the experiment started flat – the previous stage's 5 positions were closed at market at 15:56 UTC; the first desk entry followed at 16:00 UTC (BNB). The control room counts the experiment's result from its start.
- **TradFi lane** (owner, 23.11 / 29.11; `docs/TRADFI.md`): every TradFi perpetual Bybit lists (US and Asian stocks, ETFs, metals, oil; found by the universe screen) in the same bot, entries only while the underlying market is open (NYSE, HKEX/SSE/KRX weekday hours, Globex), ≤ 12 positions, ≤ 1.2 % at stops, 0.1 % risk × BTC-correlation scale.
  - **Stocks, ETFs, silver, oil:** the pre-registered, unfitted trend rule `tf-trend-4h-30d` (their Bybit history is too short for the seven checks).
  - **XAUUSDT:** only `xau-macd-12h` (MACD 11/56/10 + zero line, 12h; the Strategy Lab autopilot's best by stability + return on ~3.3 years of PAXG, decoy-controlled; not clean evidence).
  - **SPYUSDT** (S&P 500; `SPXUSDT` is a memecoin): Trend Following (the TSMOM benchmark rule) and Momentum Rotation vs gold.
  - Whether the demo account lists them: `HEALTH … tradfi=[XAU ok open, SPY …]`; the TradFi execution test runs once they are confirmed. Off: `TRADFI_ENABLED=0`.
- **Strictly by strategy** (owner, 23.11 night): every entry is a strategy's signal and every exit its own stop, target, trail, time or exit signal; no market-shock guard, no execution-test trades (`EXEC_TEST=1` to run them), a restart never repeats a signal. Skipped, by design: a signal on a coin another strategy holds or takes on the same candle (one trade per coin), entries refused by the limits below.
- **Limits:**
  - no daily loss limit on demo (owner); up to 80 open trades, 40 per side, exploration 80 / 7.5 %;
  - account limits before 06.12: 8 % open risk, 4 % per side (a new entry counts at its sized risk), 1x, exchange stops, 25 % kill-switch (since 06.12: 1/N of the wallet at 2x, see above).

## Where the evidence stands (23.11)
- **Autolab** (07.12, owner's global patch; `docs/AUTOLAB.md`, research only): one continuous self-learning search every 2 h on GitHub Actions (`autolab.yml`): learner-planned rules and new condition logic, discovery before 25.05.2025, sealed holdout 01.06.2025–30.11.2026 with every look counted, forward after freeze; state on the branch `autolab-state`; `research/auto/REPORT.md`, control room «Лаборатория» → «Автолаб». Nothing of it trades without the owner.
- **«Классика»** (01.12, owner: «доработай мой проект»; `classic/`, `classic-lab.yml` daily): known rules written down once on the longest history (Binance archive: BTC/ETH since 2017, gold/PAXG since 2019; Bybit coins since listing) with Bybit costs; pass = profit in each quarter of the history and with the neighbouring parameters, worst drop ≤ 30 %; random charts pass ~4 in 100. Control room «Классика» in plain units.
- 0 validated strategies. "Exploratory" means it may trade at 0.1 % risk; it is not proof of an edge. Most exploratory strategies are refinements or screener finds, and those can no longer validate (`clean_oos`).
- **Portfolio lab** (29.11, owner; `docs/PORTFOLIO.md`, shadow only, no deploy): H1p/H4/H5/H8 on every Bybit USDT perpetual, registered once, forward from 30.11 in `research/portfolio/REPORT.md`; plus the desk diagnostic (coin drift vs timing). Plan of the whole patch: project doc `claude/PATCH_2026-11-29.md`.
- **Cameron event lab** (29.11, owner; `docs/ROSS_CAMERON.md`, research only, no deploy): Ross Cameron's published rules as pre-registered H9 micro pullback / H10 bull flag / H11 high-of-day break on the 1-minute windows of every Bybit gapper (+10 % in 24 h on 5× turnover, closed contracts included); null models random entry + fade; sealed year opened once. Not run yet: `cameron-lab.yml` (manual) needs `main`.
- **Top-100 focus** (owner, 30.11: «оставим только топ 100 активов … крипта и акции»; `aitrader/flowlab.py`): new entries on the coin desks and the TradFi lane only on the flow lab's top 80 crypto + 20 TradFi by 30-day turnover (refreshed by its daily universe step) and the four champions' coins (MNT, UMA, ARB, MEW); other positions end on their own rules. No list / a list older than 14 days → no limit. Off: `FOCUS_TOP=0`.
- **Flow lab «Поток и стакан»** (30.11–01.12, owner; `docs/FLOW.md`, research and shadow only, protocol locked before the first exam): Bybit's trade archive (taker side, large trades) and ob200 order-book archive → 15-minute features with funding and hourly OI; 428 configurations in five nested information pools; weekly rolling exam since 05.01.2026 on fresh windows (1 / 3 / 12 months), random base and cash, Holm; the champions' check (`flow-champions.yml`, `research/flow/champions/`); liquidations recorded from 01.12.2026 (`aitrader/liqrec.py`, `/api/lab/liquidations`). `flow-lab.yml` daily 09:17 UTC → `research/flow/REPORT.md` and the control room («Лаборатория» → «Поток и стакан», overview card).
- **«Поиск v3»** (30.11, owner; `docs/SEARCH3.md`, research and shadow only, protocol locked before any run): the selection exam (today's universe screen replayed every 21 days over ~1.5 years: does «best strategy per coin» beat a random passer and cash after costs?) and 2 000 market-wide 2h–12h configurations on every coin with 200 null worlds, gates G1–G7 and a calibrated power; shadow forward from 01.12, verdict 23.02.2027. `search3.yml` daily → `research/search3/REPORT.md` and the control room («Лаборатория» → «Поиск v3»).
- **Intraday lab «Отбор v2»** (29.11, owner; `docs/INTRADAY.md`, research only, no deploy): the owner's goal now is 1–3 reliable trades a day across the whole market. Market-wide event lab: 5 registered hypotheses (hourly residual reversal first), 200 null markets, gates G1–G6, calibrated on synthetic markets; daily `intraday-lab.yml` → `research/intraday/REPORT.md` and the control room («Лаборатория»: progress, hypotheses with the six checks, every variant, a variant's curve / coins / trades on the coin charts). A confirmed rule reaches demo only as its own sleeve with his OK.
- Pre-registered hypothesis **H1** (TSMOM 12/30/84 days on 4h; the 30-day leg is the benchmark) is judged in the forward book from 22.11. From 22.11 to 23.11 the same configurations also traded on demo as the core; demo results never replace the forward record.
- **Forward v3** (`docs/DECISIONS.md`, deployed 23.11): the system now records each frozen strategy's value per complete UTC day (open positions at liquidation value), append-only, with Q1 decided at the freeze and the composition of each day fixed by daily snapshots of the book (a later return to the book never changes a past day). Record now, judge later: no v3 return is computed or shown until the v3 verdict code exists; the `HEALTH` line shows only its data quality (`v3=[records, q1, coverage, revisions, ok age, failed F/N]`).
- **Pre-registered, not coded:** H6 chart patterns (`docs/H6_PATTERNS.md`) and H7 Elliott waves (`docs/H7_ELLIOTT.md`). Code only after the 03.01.2027 window with the owner's OK; neither becomes a trading strategy by itself.
- Calendar (DECISIONS §10): primary v3 sample from 25.11.2026; research Q1 and research-vs-benchmark looks at 90 / 180 valid days ≈ 23.02 / 24.05.2027; H1 ≈ 20.02 / 21.05.2027; no positive verdict before the calibration. 19.02.2027 is an interim resource decision on diagnostics only.
- v2 (closed trades, population quartile) stays visible as a diagnostic and still drives the demo promotion of `fw-` strategies; it is not evidence for v3. A missing alpha over BTC fails validation.
- The autopilot's "also works on other coins" did not hold in the 3-year replication (−244 on 1 944 trades). On the coin a configuration was found on, the bot repeats the engine's signals, and since 01.12 its trail (on closed candles, as the engine).

## What to watch (no changes needed)
- **`HEALTH` log line every 5 min** (next to `STATUS`):
  - positions, positions without an exchange stop, risk at stops;
  - lab import age, disk free + MB/day + days to full;
  - forward summary and `v3=[…]` (data quality of the v3 recording, no returns);
  - `flags=` red flags.
- **Closed by hand** (owner, 30.11; `aitrader/reconcile.py`): a position closed or reduced on Bybit outside the bot is found within ~10 min, the trade is settled from the exchange (coin and limits free, its stop cancelled) and kept out of every statistic; listed apart in the control room. `HEALTH … outside=[manual N, pending N]`; red flags `closed outside the bot, still open: …`, `position bigger than the bot's trade: …`, `positions snapshot stale`.
- **Activity:** `HEALTH … entries_24h=N (L/S) desks=[…]`; hourly `SIGNALS` line (signal journal: signals of 7 days, taken, why not) and `SIGCHECK` line (every signal on the bot's own candles since the experiment start: taken / coin busy / missed).
- **Red flags:**
  - `no entry > 6h` (the demo stopped entering); `signals not acted on N` (≥ 3 signals on the bot's own candles without an entry or a busy coin);
  - manager not `ok` / silent > 15 min;
  - a position without an exchange stop;
  - lab import > 24 h or > 20 % failed experiments in a run;
  - `forward > 24h` (no accepted Bybit forward result), `v3 error`, `v3 partial F/N` (some records of the last import failed), `v3 > 24h` (no fully successful v3 import for a day, while v2 may still arrive);
  - disk < 20 % free or full in < 14 days;
  - kill-switch or daily loss limit;
  - `PARITY ALARM` (half of the autopilot configurations differ from the engine on their own coin; the cause found 01.12 – the bot trailed from the candle in progress – is fixed, the flag clears with the next replications).
- **Week 1–3:**
  - forward book trades per strategy grow; the benchmark has trades;
  - control room "Требует внимания" empty or only macro events;
  - `vs_benchmark` is a direction, not a verdict.

## Runs by itself
- **Janitor** (`storage.py`):
  - hourly: logs, temp files, research leftovers, WAL;
  - daily: old events, slimmed research detail, signal journal, VACUUM;
  - harder on a low disk.
- **Lab:** keeps 14 days of batch files in the repo.
- **Backtest history** (`desk-history.yml`, after every universe screen): every universe configuration's whole engine backtest → the charts; the walk-forward desks and the TradFi lane get the lab's Freqtrade year.
- **`DISK` log line** every hour.
- **3D office files** (`static/hq*`) do not redeploy the bot.

## Needs the owner
1. A Railway usage limit.
2. Delete the second Railway project `boreal-quant-demo` if unused (it still exists).
3. Optional: more Strategy Lab configurations as `research/external/*.json`.

## Known limitations
- Survivorship: coins are chosen by today's volume and tested on up to 3 years of history (phase B2).
- The screener runs without funding and with 2 decoy copies; its finds can only be confirmed by the forward test.
- Backtest take profits fill at the candle close; live waits at the level for 90 s, then crosses.
- Demo fills are kinder than a real book; a 5 bp/side haircut is applied.
- The repo is public: anything found is published.
- Deferred to after the observation period (audit 22.11, project doc `claude/AUDIT_2026-11-22.md`): production gate without clean OOS, coin choice on the same OOS, drawdown from closed trades only, core legs sharing one trade per coin.
