# PROJECT_STATUS

_Last updated: 2026-12-25._ One screen of current state. History in `CHANGELOG.md`, forward-test rules `docs/DECISIONS.md`,
rules for sessions `CLAUDE.md`, joint work `docs/COLLAB.md`._

## What runs
- **Railway** (one container, volume `/data`, EU West, Hobby plan): Freqtrade on **Bybit Demo only** (`demo_trading` is
  hard-required), the manager (lifecycle, learning, manifest) and the web control room. No research on the server.
- **GitHub Actions** (public repo) runs the frozen-book forward checks, registry backup, shadow books,
  the fixed-roster stability scorecard and registered portfolio benchmarks. The daily universe workflow feeds them Bybit candles.
- **Массовый автопоиск остановлен 25.12.2026.** Autolab, Pattern Lab, Search3, Intraday и Flow сняты с расписаний.
  Atlas на Railway показывает архив в режиме чтения. Основание — 0 сильных и 0 очень сильных стратегий за
  4,44 млн попыток Автолаба. Архив и ручное воспроизведение сохранены. `universe-screen` обновляет список инструментов
  и 12 шардов внутридневных кэшей для рынков по штатным фильтрам. `portfolio-lab` обновляет дневную криптопанель.
- Web: https://aitrader-production-cf456409.up.railway.app (basic auth `WEB_USER` / `WEB_PASSWORD` in Railway): `/` control
  room (15.12: views Обзор · Торговля · Стратегии · Лаборатория · Эксперименты · Архив; `home.js`, `layout.js`), `/explorer` the strategy base, `/hq` 3D office.
- No profitability is claimed. **The system's result** = its own trades since 23.11 15:57 UTC (`aitrader.perf`,
  `SYSTEM_SINCE`), never the account balance (other projects use the same demo key); the owner's manual closes are kept out.

## Режим наблюдения с 25.12.2026

- На ближайшие 2–4 недели — только фиксированные рецепты с протоколом до прогона, действующий экзамен 5/5,
  новые сделки `shadow-book` и обновление рыночных данных. Пороги действующего экзаменатора обязательны.
  Широкий пересчёт пула, «Классика» и историческая проверка контекстных фильтров переведены на ручной запуск.
- Ежедневно сверять `HEALTH` и `SIGCHECK`, новые закрытые сделки, PF и чистый P/L тени с контролем на тех же датах,
  а также количество проходов экзамена и причины отказов. Срезы на 7-й и 14-й день — 01.01 и 08.01.2027.
  Демо продолжает наблюдение на действующей ревизии. [Исходный срез и результаты экзамена](research/fixed-recipes-2026-12-25/RESULT.md).
- Возврат поиска возможен только по решению владельца при выполнении всех условий: 2–3 фиксированных рецепта прошли
  полный 5/5 и опередили контроль в тени на новых данных, вклад конкретного правила или фильтра подтверждён,
  согласован бюджет на целевое расширение вокруг этого элемента. До такого решения массовый поиск выключен.

## What trades on demo
- **Roster** (owner 12.12: 5+5, «убери vet»; 13.12: UMA back, SOL from Atlas): eleven strategies take new entries – MNT
  MACD+ADX 2h, ARPA Z-score 1h, BNB MACD 12h, 1000000MOG EMA 6h (the original champions), UMA Z-score 4h (returned), the
  owner's yearly-replay experiments SIGN RSI 1h, RAYDIUM RSI 6h, CORE MACD+ADX 4h, DEXE MACD 4h, WAL RSI 4h and Atlas' SOL
  Kaufman efficiency 45m short (`research_status=failed`/owner's Atlas experiment, admitted by his word; SOL's whole history
  is red by his criteria, `research/atlas/EXAM.md`). Each entry 1/11 of the realised wallet. Removed configurations keep
  their own exits. Monthly parameter review only for MNT, ARPA, BNB, 1000000MOG (`research/adaptive/PROTOCOL.md`).
- **Stability by the owner's criteria** (13.12): control room «Демо» → «Стабильность по кварталам»; whole history, last
  year, last 3 months and every 3-month block with the market regime (`research/stability/REPORT.md`, refreshed weekly and
  on roster changes; SOL from Atlas' whole-history exam, outside the card's portfolio replay); archive reserve by the same criteria (`research/stability/POOL.md`).
- **Size and leverage** (owner 07.12 02:38; 12.12; 13.12 liquidation-safe): each admitted strategy 1/11 of the realised wallet × 7x
  as position size; an entry whose stop would lie beyond the 7x liquidation price gets less leverage and more margin (equal margin, one
  wallet: every result is shared and reinvested); open trades keep
  their leverage; real money stays 1x. Research behind it: `research/portfolio-pooled/RECHECK.md`.
- **Strictly by strategy:** every entry is a strategy's signal, every exit its own stop, target, trail, time or exit
  signal; one trade per coin; a restart never repeats a signal. Higher-timeframe candles are rebuilt from the bot's 15m
  candles when the exchange's are missing or not final (#138, 07.12). A stop Bybit fills only in part (its per-order
  market limit, e.g. SIGN 1 000 000) closes the rest at once (#191, 15.12, owner's OK).
- **Limits:** exchange stops, 25 % kill-switch, no daily loss limit on demo (owner), up to 80 open trades / 40 per side.

## Research (nothing of it trades without the owner)
- **Тень и конвейер кандидатов** (13.12 / 15.12, `research/shadow-book/`, `docs/PIPELINE.md`): A (50 best by the whole history),
  B (25 best of the last year), C (demo roster) and D – the last published pool from `stability-pool.yml`
  trade virtually from their freeze hour, recorded daily; a fixed rule nominates history candidates by their forward record,
  the rest is the control group, a monthly self-check compares them; control room «Демо» → «Тень и конвейер кандидатов».
- **Контекст рынка и мета-фильтр** (15.12, `research/context/`, protocol before the run): Bybit funding, OI, long share,
  Fear & Greed, DVOL; can context skip a champion's worst signals (walk-forward, pre-registered). Control room «Торговля» /
  «Эксперименты». Nothing adopted without proof and the owner.
- **Порядки преимущества** (15.12, `research/orders/`, protocol before the run): fate of an edge by quarters, neighbours, the
  pipeline rule under repeated looks (+ a parallel strict list), the roster as a portfolio; a frozen forecast judged by the
  shadow after 30 / 90 days. Control room «Демо» → «Порядки преимущества». Nothing adopted without proof and the owner.
- **Saved research** includes Atlas results in the read-only Railway service and the reports of Autolab, Pattern Lab,
  Search3, Intraday and Flow. Exact recipe checks and the prospective nomination criteria are documented in `docs/PIPELINE.md`.
- **Labs** (owner's exceptions, see `CLAUDE.md`): «Классика» `classic/`, intraday «Отбор v2», «Поиск v3», flow «Поток и
  стакан», portfolio H1p/H4/H5/H8, Cameron H9–H11, TradFi lane – each with its doc in `docs/`; summary of all finds:
  project doc `claude/reports/2026-12-07-top-all.md`.
- **Forward v3** (`docs/DECISIONS.md`): per-day values of frozen strategies, record now, judge later (90 / 180 valid days
  ≈ 23.02 / 24.05.2027); H1 (TSMOM benchmark) judged in the forward book; H6/H7 pre-registered, not coded.

## What to watch
- `HEALTH` every 5 min: positions, `no_exchange_stop`, risk at stops, `entries_24h`, lab import age, disk, forward, `v3=[…]`,
  `atlas=[…]` (the Atlas engine: phase, share searched, findings, exams, last movement),
  `flags=`. `SIGNALS` hourly (signal journal) and `SIGCHECK` (signals on the bot's own candles: taken / busy / missed).
- **Red flags:** `no entry > 6h`; `signals not acted on N` (≥ 3); manager silent > 15 min; a position without an exchange
  stop; lab import > 24 h or > 20 % failed; `forward > 24h`, `v3 error`, `v3 partial F/N`; disk < 20 % or full in < 14 days;
  kill-switch; `PARITY ALARM`; `atlas silent > 6h`; `closed outside the bot, still open: …`, `position bigger than the
  bot's trade: …`.
- **Closed by hand** (`aitrader/reconcile.py`): found within ~10 min, settled from the exchange, kept out of statistics.

## Runs by itself
- Janitor (`storage.py`): hourly logs / temp / WAL, daily old events and VACUUM, harder on a low disk; `DISK` line hourly.
- `research-lab` keeps 3 days of batch files in the repo (older: git history and the live registry).
- `desk-history.yml` refreshes the charts from existing recipes after the Bybit candle refresh.

## Needs the owner
- A Railway usage limit.

## Known limitations
- Survivorship: coins chosen by today's volume. Backtest take profits fill at the candle close (live waits 90 s at the
  level). Demo fills are kinder than a real book (a haircut of 0.05 % per side is applied). The repo is public.
- Deferred after the observation period (project doc `claude/AUDIT_2026-11-22.md`): production gate without clean OOS,
  coin choice on the same OOS, drawdown from closed trades only, core legs sharing one trade per coin.
