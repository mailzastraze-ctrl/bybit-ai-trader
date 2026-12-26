# CHANGELOG

## 2026-12-26 — Экзамен четырёх Bybit-ботов и регулярный paper

12 стратегий и четыре портфеля прошли расчёт на 360 днях с прежними гейтами. Допусков 0. TSMOM дал PF 1,69 при удвоенных издержках и 216 сделок. Его DSR 0,00006 и PBO 70,6%. Те же 16 виртуальных счетов обновляет штатный lab-clock. Теневой издатель применяет версию проекции с `main` после обновления рабочей копии. Это защищает пульт от перезаписи старым форматом при параллельном прогоне.

## 2026-12-26 — Полный журнал тени снова в пульте

Пульт получает всю книгу рецептов, их сделки и позиции, а сводные счётчики используют фактическое покрытие. Фильтр качества применяется к выдвижению кандидатов. Публикация проверена на архиве с нулём допусков и ненулевым числом сделок.

## 2026-12-25 — Массовый автопоиск остановлен

Автоперебор в Autolab, Pattern Lab, Search3, Intraday и Flow отключён. Atlas переведён в архивный режим. Основание — 0 сильных и 0 очень сильных стратегий за 4,44 млн попыток Автолаба. Действующий контур использует фиксированные рецепты, прежний экзамен 5/5, теневые сделки, обновление списка инструментов, внутридневные кэши и дневную криптопанель. Условия пересмотра записаны в [PROJECT_STATUS.md](PROJECT_STATUS.md#режим-наблюдения-с-25122026).

## 2026-12-25 — Диагностика Автолаба, Atlas и жёлтых стратегий

Из 1 594 проходов T ни один рецепт не выдержал поправку DSR. На архиве WAL, DEXE и BNB сопоставлены режимы BTC, причины квартальных потерь и один заранее зафиксированный фильтр. Данные, протокол, результаты и предложения для теневых проверок сохранены в `research/examiner-roster-review/`.

## 2026-12-24 — NVDA: история Bybit с листинга и акции 2016–2026

Зафиксированные сетки, усиление и ограниченный мартингейл проверены на 158 сессиях NVDAUSDT и 2 631 сессии NVDA/SOXX. Сетка с ожиданием дала 305 циклов на акциях и −41,76% в стрессе. Все 24 профиля на полном Bybit-периоде отрицательны после стрессовых издержек. Источники, годовые результаты, экзамены и сверка прежнего расчёта сохранены в `research/nvda-grid-history/`.

## 2026-12-24 — Исследовательские сетки NVDAUSDT

На нативных свечах Bybit проверены сетка, сетка с усилением после отскока, ограниченный мартингейл и контрольные входы. За 107 сессий получено до восьми циклов. В октябре–ноябре сетка с ожиданием дала +0,62% в стрессе, одиночный вход +0,97%. После поправки на 24 варианта допусков нет. Протоколы, код, журналы и экзамен сохранены в `research/nvda-grid-v1/`.

## 2026-12-24 — Разница фандинга линейных перпетуалов USDT и USDC

На одном и том же BTC и ETH проверены выплаты по двум противоположным контрактам. В проверочном окне максимальная недельная разница после веса ног составила 5,99 б.п. при базовых затратах 15 б.п. Правило, учитывающее только известные к входу данные, не открыло ни одной сделки. Протокол, исходные расчёты и журнал сохранены в `research/same-asset-funding-spread/`.

## 2026-12-24 — Изоляция окон Intraday и проверка чувствительности

Поиск и проверка исполняют сделки в независимых окнах с отсечкой по запланированному выходу. SPA оценивает выбранный рецепт, в хвосте после заморозки исполняется выбранное правило, калибровка показывает вероятность пересечения G1 конкретным рецептом. Широкая публикация ждёт восемь успешных шардов. Закрытые до окна контракты учитываются в инвентаре без запросов свечей за пределами срока обращения. Воспроизводимый контроль на нативных BTC, ETH и SOL сохранён в `research/intraday-window-audit/`.

## 2026-12-24 — Межрыночные семейства запаздывания и локального давления

Добавлены два причинных правила с корзиной BTC, ETH и одной из SOL, XRP, LINK, фиксированными контролями и нативным воспроизведением. Локальное давление улучшило качество сопоставимых входов на 24,76 б.п. в V, но осталось убыточным на полном окне после расходов. В `research/cross-market-v1/` зафиксированы источники, все попытки и сравнение хеджей.

## 2026-12-24 — Открытый интерес и парная ротация после общего шока

Два заранее зарегистрированных опыта на SOL, XRP и LINK. В V лучший вариант с OI дал +1,19% в базе и −7,49% при стрессовых издержках. Парная ротация после спотового шока BTC/ETH дала +0,75% и −13,63% соответственно. Рецепты, контрольные сделки, данные, компоненты P&L и причины отказа сохранены в `research/open-interest-hedge-v1/` и `research/shock-rotation-v1/`.

## 2026-12-24 — Этап 5. Исполнение и вклад стратегий в портфель

На штатном снимке Demo и общем календаре тени сопоставлены 32 закрытые сделки, из них 9 с биржевой связкой сигнала. Измерен вклад каждой стратегии и пары при одинаковом начальном капитале. MNT и RAYDIUM дали 79% просадки часового состава. Протокол, расчёты при базовых и стрессовых расходах и журнал сохранены в `research/stage5/`.

## 2026-12-24 — Вход по прогнозу фандинга BTC, ETH и SOL

Одно зафиксированное правило хеджа на 14 дней дало 23 ранних входа, +2,66% при базовых расходах и −0,15% в стрессе. Во втором окне входов и допусков нет. В `research/funding-entry-v1/` сохранены протокол, нативные данные, решения о входе, контрольные расчёты и отчёт.

## 2026-12-24 — Экономика Demo и фандинга

Из опубликованного журнала закрытых сделок восстановлена концентрация прибыли Demo на 15 декабря. На трёх рынках Bybit разложен результат месячного хеджа на фандинг, базис и издержки. Методика, исходные свечи и все месяцы сохранены в `research/funding-economics/`.

## 2026-12-24 — Новый пульт

Главный экран, Демо, каталог стратегий, тень, поиск и архив перестроены под телефон и десктоп. Из списка открывается карточка конкретного рецепта с правилами, доступными графиками, результатами тестов и журналом исполнения. Публикация тени сохраняет дневные точки уже рассчитанного виртуального капитала для карточек.

## 2026-12-24 — Нативная проверка структурного поиска

На одинаковом срезе BTCUSDT, ETHUSDT и SOLUSDT проверено по 1 280 основных конфигураций прежнего Автолаба и v1. Все 192 OR остановились до допуска в H, кандидатов для 180-дневного форварда нет. В `research/structural-v1/bybit/` сохранены исходные данные, журнал попыток и воспроизводимый отчёт.

## 2026-12-23 — Структурный поиск Автолаба

Автолаб перебирает OR из двух или трёх условий и может проверять общий режим для двух альтернатив. Новые формы используют часть прежнего бюджета и штатный экзамен. Протокол, парный прогон и записи отсеянных вариантов сохранены в `research/structural-v1/`.

## 2026-12-23 — Этап 4. Тень и адаптация

Зарегистрировано 84-дневное сравнение фиксированного портфеля, недельной ротации, фильтра BTC и двух контролей при двойных издержках. Часовое задание тени публикует дневные срезы с проверкой истории. Исторический прогон и статус нового окна доступны в пульте. Сверка исходных сделок, протокол и ограничения сохранены в `research/stage4/RESULT.md`.

## 2026-12-23 — Этап 3. Проверка независимого экзаменатора

Автолаб учитывает ранние попытки в DSR, сравнивает конфигурации на общем календаре и списывает зарезервированные проверки хвоста даже при потере результата. Доверительные границы чувствительны к длине блока. Поиск v3 проверяет выбранную конфигурацию против максимума всего перебора, проверяет знаки разнесённых блоков и оценивает DSR по полному нулевому ансамблю. Исторический хвост Автолаба показан как ретроспективная проверка. Сравнения доступны в пульте и в `research/stage3/RESULT.md`.

## 2026-12-23 — Этап 2. Парная проверка поисковых лабораторий

Atlas, Автолаб и Patternlab сопоставлены на синтетических рынках с характеристиками BTC, ETH и SOL. В Автолабе переиспользуются форматтеры часовых поясов и объединена обработка масок условий. В Patternlab добавлены симметричные начальные настройки реакции на сильные движения, со своим курсором и прежним бюджетом перебора. Графики и статистика доступны в разделе «Проверка лабораторий». Метод и сырые результаты сохранены в `research/stage2/RESULT.md`.

## 2026-12-22 — Этап 1. Проверка свечей, фандинга и ликвидаций

Форвард v3 использует уникальные положительные свечи по сетке UTC и сохраняет пробелы в дневной статистике. В расчётах фандинга обязательна полная почасовая история mark price, проверяется исчерпание маржи шорта, а снимок обновляется при истечении срока. В пульте раскрываются покрытие и ограничения расчёта. Исследовательский JS-движок учитывает гэп за расчётную ликвидацию перед сигнальным выходом. Сравнения до и после сохранены в `research/stage1/RESULT.md`.

## 2026-12-22 — Тень: раздельный учёт капитала и сверка доходности

The compact shadow report reconciles the published return and profit factor of every current single-recipe wallet with
its net trade ledger and the estimated exit value of any open position. Trading → Shadow shows the individual 1,000
USDT wallets at 100% × 1x, closed profit/loss totals, first actual entry size, signal counts, and PF shown as unavailable
when there are no losses. The pooled 10,000 USDT simulation shows its separate allocation and explicitly rounded USDT
result. This is reporting over the frozen research book. The execution simulator, promotion gates and Demo are unchanged.

## 2026-12-22 — Простые контрольные стратегии и фандинг в пульте

New authenticated «Стратегии и фандинг» page under Experiments. Fixed BTC, ETH, SOL, BNB and MNT spot controls use the
same 360 days, four separate 90-day windows, next-open fills and 1x/2x trading cost scenarios. The separate carry view
shows contemporaneous spot and perpetual quotes, top-of-book capacity and the cost of four fills. It replays 7/30
full UTC days using published settlement rates, preceding hourly mark closes and spot/perpetual daily opens, split into
funding, basis and costs. Public market reads are bounded and cached on demand. Demo execution, admission and storage
are untouched.

## 2026-12-15 — «Исполнение выходов»: the stop price of an exit filled in pieces is its first stop piece (report fix)

The first run of #192 (demo-results 49636066747) put the stops of the trades stopped in pieces next to their entries
(SIGN #103 0.008657 at an entry of 0.008666, MNT #96 0.2286 at 0.2279, OG #94 1.449 at 1.443) and so reported 3 335 $
«worse than the stop» – wrong: after a partial exit Freqtrade recalculates the trade and moves its `stop_loss_abs` next to
the entry, so the stored figure is not the price the stop fired at (their stop pieces filled at 0.008469, 0.239, 1.471).
The reference is now the stop order's own `stop_price` when Freqtrade reports it, else – for an exit in pieces – the first
stop piece's price (marked * in the report; that piece's own slippage stays unseen), and `stop_loss_abs` only for a single
fill. SIGN #103: ≈ 77 $ worse than its stop piece, as the journal's hand count (≈ 80 $). Report only, no redeploy.

## 2026-12-15 — «Исполнение выходов» in the demo results: every exit against its stop price (report, no redeploy)

Owner, 15.12.2026: «Контроль сделок должен быть постоянным, такого явления как ошибка ведущая к убыли быть не может, если
убыль то только чётко по правилам стратегии». `scripts/demo_results.py` (`demo-results.yml`, live registry backup) now adds
a section «Исполнение выходов»: for every closed trade of the system – in how many pieces its exit was filled (and how many
of them were Bybit's own pieces of a market order above its per-order limit), over how many seconds, and for a stop exit
(`stoploss_on_exchange`, `stop_loss`, trailing, protective stop) the average price of all pieces against the stop price the
strategy set (`stop_loss_abs`): «хуже на X $» = what the fill cost beyond the stop, fees aside. The first trade stopped in
pieces after #191 – CORE #100 short, 15.12 17:31 UTC, profit-locking stop 0.00549, 4 500 000 CORE, +610.80 $ by the bot's
log – is in the first run's report. Test `tests/test_demo_results.py` (SIGN #103's real fills: 4 pieces, 8.5 s, ≈ 81 $
worse than the stop). Only `scripts/`, `tests/`, `research/` – the bot is not redeployed.

## 2026-12-15 — A stop Bybit filled only in part closes the rest at once (execution fix, owner's OK)

Owner, 15.12.2026: «Делай все необходимые изменения я даю все разрешения хватит тормозить процесс работы постоянным
переспрашиванием того что и так очевидно надо делать, так как это не изменит сбор статистики» (the open question 3 of
`docs/COLLAB.md`). Bybit fills a triggered stop only up to its largest market order (`maxMktOrderQty`: UMA 32 000, OG 4 900,
MNT 50 000, SIGN 1 000 000); trades 84, 94, 96 and 103 were stopped in pieces. Freqtrade 2026.10 (source read in the real
image) then places a new stop on the rest: rejected when the price is already through it – its market emergency exit
closes the rest, as before – but accepted after a bounce, and the trade whose stop had fired lived on with the rest.
Now `AIBase.custom_exit` closes a live trade at once when any part of its exchange stop has filled, under the stop's own
reason (`stoploss_on_exchange`, counted with the strategy as before) with an order 1 % into the book (a protected
market order; Freqtrade clamps custom prices within 2 %); one log line per trade. An entry larger than one market
order is noted in the log («market limit: … fills in pieces»). The stop level, its placement, signals, roster, sizing
and leverage are unchanged; backtests are untouched (live only). `tests/test_stop_remainder.py`. Not solved here: the
few seconds between Bybit's first piece and the bot's next loop (Freqtrade checks every 5 s) – only a position below
the market limit or Bybit's own position-level stop would remove them.

## 2026-12-15 — `demo14-history.yml`: the weekly export of the archived SOL/ETHFI/XRP cards no longer fails on SOL (research)

The weekly run of 14.12 19:58 UTC (49379029460) stopped at `assert doc["approved"].get(pair) in (None, sid)`: the export
required the pair to be free or traded by the demo14 strategy itself, but SOL has traded Atlas' `atlas-sol-eff8-v1` since 13.12
(owner), so none of the three cards' backtest histories were refreshed. The check now asks what it is meant to: the exact
demo14 record is still in `config/demo-approvals.json` `coins`, unchanged, with `beats_luck` false (the histories are stored
by strategy id, `eh:<id>`, so they cannot clash with Atlas' SOL). Flagged by the Claude cycle of 15.12 00:55. Workflow only:
nothing trades, no redeploy; the roster, entries, exits, stops and gates are unchanged.

## 2026-12-15 — «Контекст рынка и мета-фильтр»: free market-context data, a pre-registered filter test, context on the control room (research)

Owner, 15.12.2026: «давай запаримся и реально дадим системе все возможные данные которые могут быть полезны» … «Сделай патч и
сразу всё заливай на сервер». `research/context/` (protocol pushed before the run, 6b033ad): Bybit 4h candles, funding, open
interest and the share of accounts long through the bot's EU relay, the Fear & Greed index (alternative.me) and Deribit DVOL –
cached between runs (actions/cache), fetched incrementally; ten features at every entry of the stability scorecard's exact
recipes, each known strictly before the entry (4h values only after their period ends); the walk-forward meta-filter (logit by
calendar quarter, skip the 30 % lowest scores) judged by four pre-registered conditions; «context now» for the roster.
Not taken, with reasons in the protocol: Binance's archive (a file per day and symbol; its futures API is closed to US runners)
and CoinGlass (paid, short history on cheap plans) – back to them if the filter helps. `stability-scorecard` now also writes
every strategy's own trades (`research/stability/trades.json`); `context.yml` daily 05:37 UTC and after each scorecard run
(slot in `daily_labs.py`). Control room: «Торговля» → «Контекст рынка сейчас», «Эксперименты» → «Мета-фильтр по контексту
рынка», a finding on «Обзор». `tests/test_market_context.py` (no look-ahead, walk-forward only from the past, a real effect found,
noise not). Nothing trades; the roster, entries, exits, stops and gates are unchanged. Follow-up: the cache only grew forward – a
series is fetched again in full when an earlier start is needed (the trades reach back to 2022), with its floor remembered. BTC's history reaches back to the earliest trade of all (its weekly move covered 47 % of the trades).

## 2026-12-15 — #181 follow-up: the whole result of trade 96 from `realized_profit` (statistics)

After #181 the registry still held −372.56 for trade 96: `reconcile.full_profit_abs` compared both figures with
`profit_ratio × stake_amount`, but for a trade closed in several fills Freqtrade's `stake_amount` is only the last piece's
(1 029.43), so the check picked the last fill. The registry's own record (`scripts/demo_results.py` `split_exits`, run
49451021279): profit_abs −372.56, realized_profit −2 179.99, profit_ratio −0.3689; trades 84 and 94 have realized_profit =
profit_abs. Now a trade with two or more exit fills takes `realized_profit` (Freqtrade's sum over the fills); the learner
corrects the stored row once (an event). Part of the owner's OK for #181 («сумма сделки 96 записывается полностью»); orders,
stops, sizing and the roster are unchanged.

## 2026-12-15 — Control room: «Обзор», «Торговля», «Лаборатория», «Эксперименты»; descriptions, folding, charts on demand (control room only)

Owner, 15.12.2026: «сделай патч интерфейса, сортировки, все графики чтобы открывались по желанию … очень кратко математическими
терминами + простыми выводами … Всё должно быть логически упорядочено, красиво нарисован веб дизайн, этапы работы, смысл
работы, подытоживание результатов … Отдельно пусть будет раздел экспериментов, отдельно вычислительная лаборатория, отдельно
торговая панель с демо сделками и всеми остальными как-бы виртуальными сделками в реальном времени». Views (`control.js`
`VIEWS`, `onTab`): a view shows its card groups and runs the renderers of its data groups, the old card keys unchanged –
**Обзор** (new start page, `home.js`: mission, live figures, the seven stages from search to real money with a one-line method
and a plain conclusion each, the main findings, the pilot gates as progress bars, a calendar of the pre-registered checks,
latest events), **Торговля** (demo result, capital, roster, positions, a new «Лента сделок» – demo trades and the shadow's
virtual trades in one list with filters, the shadow book, all trades), **Стратегии**, **Лаборатория** (Autolab, Atlas, pattern
lab, the conveyor and GitHub computers, screener stages, families), **Эксперименты** («Порядки преимущества», roster
stability, Classic, Flow, Search v3, events, the 07.12 audits and mass search), **Архив**. `layout.js`: an intro per view,
a «метод · вывод» line under every card, folding by the card title (remembered per browser), «Свернуть всё / Развернуть
всё», big charts behind a «Показать график» button (remembered), grid order per view. `ui.js` sorting: one state per table
(several tables in a card no longer share it), remembered, detail rows travel with their row. `research/orders` adds small
pool and shadow counters for «Обзор» (so it never downloads the 2 MB shadow record). Old links `#trades` open «Торговля».
Nothing in trading, the bot or research changed. `scripts/demo_results.py` also lists every trade closed in two or more
exit fills (stored result, Freqtrade's fields, fill by fill) – the evidence for #181's whole-trade result.

## 2026-12-15 — «Порядки преимущества»: fate of an edge, neighbours, repeated looks, the roster as a portfolio (research, control room)

Owner, 15.12.2026 (ChatGPT's ideas): «Усиль математическую составляющую действующей торговой компании, не дублируя уже
реализованные механизмы … Недостающие улучшения испытывай параллельно с действующей системой на независимых данных и внедряй
только при подтверждённой пользе. Не ослабляй Экзаменатора, не меняй действующие торговые настройки». Already present and not
repeated: the anytime-valid forward verdict, BTC beta and empirical-Bayes shrinkage (`evidence.py`), Holm/BH/DSR in the labs,
Autolab's Beta posteriors with a blind control, the pooled-portfolio stresses. New, `research/orders/` (protocol written and
pushed before the run): (1) out of sample in time on the archive's 3-month blocks – one bad quarter after a good year does not
predict a fade (+1,5 pp vs the boundary's base rate), one good quarter after a bad year is not a recovery (−7,9 pp), three
negative quarters in a row are a fade (−8,3 pp); a walk-forward logistic forecast ranks (rank link +0,084) but its picks do
not beat the pipeline's «смесь» (+14,8 % vs +15,7 %, 4 of 10) – not adopted; (2) coin and family neighbours add nothing out of
time (+0,003) – not adopted; (3) Monte Carlo of the pipeline's nomination rule checked after every trade: with no edge 3,6 %
pass at one look but 14,9 % pass at least once by 40 trades (≈ 151 of the 1 011 history candidates) – the rule is unchanged
(owner's), a parallel strict list (Robbins mixture, α 20 %, ρ 10 trades: ≈ 5 % by chance, finds ≈ 62 % of PF-2 strategies)
is shown beside it; (4) the 10 active strategies: ≈ 9,1 independent bets on daily returns, but in the market only ≈ 27 % of
days – on days both hold a position the link is +0,19 (CORE–BNB +0,64, CORE–MNT +0,60, CORE–DEXE +0,60); weeks with half
the roster losing 11,5 % vs 5,7 % expected (7 % chance). A forecast for 3 256 shadow recipes is frozen
(`forecast-2026-12-15.json`, never rewritten) – the blind test after 30 / 90 days of the shadow's record. `orders.yml` daily
05:03 UTC (slot in `daily_labs.py`, after the shadow book), control room «Демо» → «Порядки преимущества» (`static/orders.js`),
`tests/test_orders.py`. Nothing trades; demo roster, leverage, sizing, exits, gates and the pipeline rule are untouched.

## 2026-12-15 — «Конвейер кандидатов»: the whole pool in the shadow, a weekly queue, nomination by a fixed rule, a self-check (research, control room)

Owner, 15.12.2026, after «если мы проверяем на демо наш основной состав + проверяем и все другие стратегии одновременно,
включая разные конфигурации стратегий на одной и той же монете, то … по истечения месяца … получим более качественное
прошлое» and the proposed pipeline: «Сделай все эти доработки». `freeze.py D` freezes every replayable recipe of
`research/stability/pool-all.json` not yet in the shadow book (3 323, 231 coins) with the two history rules as flags –
`candidate` (the owner's criteria, 715) and `blend` (the best rule of `research/selection`, 530); `shadow-book.yml` calls it on
every run (the queue) and `stability-pool.yml` now runs weekly (Sun 21:11 UTC, `scripts/daily_labs.py` slot) so new lab
recipes reach it. Coins only group D trades are downloaded from 01.01.2025 (a fixed start; A–C keep their whole history –
their results are byte-identical, checked against the previous `shadow.js`), 8 shards. `shadow.js` replays coin by coin,
sums D per recipe (one wallet would put thousands of shares under Bybit's minimum order) and gives every recipe a status by a
rule fixed before D's first record (`docs/PIPELINE.md`): ≥ 10 closed forward trades, forward return > 0, PF ≥ max(1.2, half
its history PF), forward drawdown ≤ 1.5 × history, the mean trade ≥ 1.5 of its standard error – on 1 650 random-walk recipes
23 % of the judged passed without that last condition, 2 % with it. Recipes without a history rule are the control group
and are never nominated. Self-check: the month's mean forward return per class (A, B, C, D candidates, D control) and the
nominees' next 30 days against the control over the same days. Control room «Тень и конвейер кандидатов»: D tiles,
«Выдвинуты», the self-check, all strategies with a status filter, a coin search and paging (the 2 MB book is fetched only
until the first record). Nothing trades; admission to the demo stays the owner's word. Tests: `tests/test_shadow_book.py`,
`tests/test_daily_labs.py`.

## 2026-12-14 — «Стратегии»: the 12.12 experiments show their exam figures; demo results from the registry backup (control room, research)

Owner, 14.12.2026, on a screenshot of «Стратегии» with dashes for CORE, RAYDIUM, DEXE, SIGN and WAL: «Исправь отображение
статистики, проведи анализ и краткий вывод общих результатов». The table's figures for owner-approved experiments come from
the approval itself (`config/demo-approvals.json` → `A`), but `desks_api` only looked there for the 09.12 experiments and
Atlas – the five recipes of 12.12 (`demo_year_frozen`) fell through to an empty record. Now they show PF, drawdown and trades
a month of their one-year replay; each number's tooltip (and the chart drawer) says how much history stands behind it
(«131 сделка за 0,9 г. истории» for SIGN, ~3 years for the archived champions, 5.2 for Atlas' SOL), and the drawer shows the
period's return where no yearly figure exists. Their method reads what they do («RSI: возврат к среднему — эксперимент
(экзамен не пройден)», «MACD / ADX — …») instead of «Эксперимент (экзамен не пройден): CORE»; a timeframe already in the
method is no longer repeated («MACD · 12h 12h»). `scripts/demo_results.py` + `demo-results.yml` (manual run, main only):
the system's closed trades since the current setup's first trade from the live registry backup – overall, per strategy
next to its exam, per roster group and per week – in `research/demo-results/`. Tests: `tests/test_web.py`,
`tests/test_demo_results.py`. Display and research only: what trades, sizing and leverage are unchanged.

## 2026-12-14 — Stability by quarters: SOL (Atlas) is shown from Atlas' whole-history exam instead of being left out (control room, research)

The owner's card «Демо» → «Стабильность по кварталам» and `research/stability/REPORT.md` showed 10 of the 11 strategies
that take new entries: the inventory of `stability-scorecard.yml` skipped the 45-minute Atlas recipe (`atlas-sol-eff8-v1`)
with a line in the workflow log only, because the hourly replay cannot run it – and the portfolio header said «1/11 на вход»
over ten legs. Now the inventory records the Atlas recipes of the roster, and `scorecard.js` puts each one next to the
others from its whole-history exam (`research/atlas/exam.json`, `atlas-exam.yml`: Atlas fills, costs and funding, every
3-month block replayed on its own) in the same shape – whole history, last year, last 3 months, every quarter with BTC and
the market regime – judged by the card's own verdict rule (SOL: «под наблюдением» – profit only 1.25 × the losses, 12 of
20 quarters in profit, drawdown 72 %, worst quarter −39 %; Atlas' pass/fail exam: not passed, shown too). The card marks
the row «Atlas» and the portfolio says that SOL is not in its replay and its 1/11 share stays unused there; an Atlas recipe
without an exam result is named as not counted. The report's intro now uses the real share (1/11, was a fixed «1/10»).
The scorecard re-runs when `research/atlas/exam.json` changes. Test `tests/test_stability_atlas.py` (CI mounts
`research/stability`). Display and research only: nothing trades from it, the roster, sizing and leverage are unchanged.

## 2026-12-15 — Stops Bybit filled in pieces count as the strategy's exit, with the whole trade's result; roster coins are never closed by the learner (owner's OK)

Bybit fills one market order only up to the coin's largest market order (MNT 50 000, OG 4 900). The exchange stops of
trade 94 (OG short, 11.12, −712 $) and trade 96 (MNT short, 12.12, −2 180 $) were bigger: each stop filled one piece, the
bot re-placed its stop for the rest, the next stop was refused (Bybit 110092: stop price below the market), the bot's
emergency market exit closed the rest, and Bybit's last piece reached Freqtrade as an order it had not placed – booked
`sold_on_exchange`, which `reconcile.MANUAL_EXITS` treats as a close by hand. Both stop losses were therefore stored as
`manual-<strategy>` and left out of the system's result, the strategy tables, readiness and the learner. The fills were
at the stop or better (MNT: stop 0.2405, pieces 0.2394–0.2405); the −37 % of margin is the strategy's own stop at 7x
(5.5 % from the entry), not slippage. Now `reconcile.exchange_split_exit` recognises such an exit – two or more exit fills
within 120 s, at least one of them the bot's own order (its exchange stop or a tagged exit), the manager never saw the
position change outside the bot – and `learner` books it under its strategy with the bot's own reason
(`stoploss_on_exchange`), re-booking trades already stored as manual (an event names each). A real close by hand – one
order, or pieces none of which the bot placed, or seen by the manager – stays out of the statistics as before. Tests in
`tests/test_reconcile.py`. Two additions before the merge (owner, 15.12.2026 03:17 Oslo, to the question «Доделать #181
так: правило обучения не блокирует монеты состава …, сумма сделки 96 записывается полностью — и после этого слить?»: «Ты
сам ответил как правильно залить pr181»): (1) Freqtrade books `profit_abs` of a trade closed in several exit fills as the
last fill's profit only (trade 96 stored −372.56 of −2 179.99; `profit_ratio` −0.3689 was already whole) –
`reconcile.full_profit_abs` takes `realized_profit` (the whole trade), checked against ratio × stake, and `learner`
corrects stored trades once (an event each); (2) the learner's losing-coin rule (≥ 15 trades, PF < 0.7, t ≤ −2 → no new
entries for 21 days) no longer closes a coin of `config/demo-approvals.json` `approved` – it records a flag for the owner
instead, and `Scanner.excluded_pairs` drops any older exclusion of a roster coin (delisting stays a safety exclusion).
Orders, stops, sizing, leverage and the roster are unchanged.

## 2026-12-14 — «Тень»: BTC over the same hours in every group; PF from closed trades only (control room, research)

The shadow book (`research/shadow-book/shadow.js`, a copy of the stability scorecard's execution) read a BTC benchmark
that its workflow never downloaded, so every record carried the error «benchmark: ENOENT … BTC_USDT_USDT__1h.json» and
no comparison. `shadow-book.yml` now adds BTC to the downloader's inventory exactly as `stability-scorecard.yml` does
(only its 1h candles are checked and retried), and every group records `btc` – BTC's price change over the same hours.
PF and the share of winners now count closed trades only: one open winning position showed «PF 99, 100 % winners» for
group A with no trade closed (the open position stays in the return, as before). `REPORT.md` gets a «BTC за то же время»
column and names data errors; the control room «Демо» → «Тень» shows «BTC за то же время» in each group's tile and
data errors under the table. Test `tests/test_shadow_book.py` runs the book on synthetic candles. Research and display
only: nothing trades, the book's entries and freeze hours are unchanged.

## 2026-12-14 — The shadow book, the pattern lab and the weekly stability scorecard no longer wait for GitHub's cron (research only)

GitHub's cron for this repository skips whole nights, so every daily lab is started by `scripts/daily_labs.py` from
research-lab's reliable chain (lab-clock). Three labs added on 13.12 had only their own cron, and on the night of 14.12
none of them started: «Тень» (00:23 UTC – the owner asked for the best configurations to trade virtually *every day*),
the Pattern lab (02:17 UTC, last run 13.12 10:19 by push) and the weekly stability scorecard (Mondays 04:41 UTC).
They are now in `daily_labs.LABS`; a slot may carry a weekday (`"Mon 04:41"`) for a weekly lab. A test makes sure every
workflow with a cron of its own is either clocked or listed (the demo14 export of the revoked experiment is not a lab).
Nothing trades from it, no redeploy (`scripts/`, `tests/`).

## 2026-12-14 — Stability scorecard: retry what the relay dropped (research only)

The scorecard run of 13.12 13:42 UTC started together with the bot's restart (#169): the lab relay answered 502 and
Bybit 10016, MNT's 1h and CORE's 4h candles never arrived, and the run still finished green – so the owner's card
«Стабильность по кварталам» and its demo portfolio were missing two strategies of the current roster. The data job now
checks, per pair, that the recipe's timeframe, 1h, funding and meta are there and marked usable, and retries the missing
pairs three times a minute apart (the way `shadow-book.yml` does since #174; the BTC benchmark needs only its 1h).
`scorecard.js` writes each error's role, so the control room names the current-roster strategies a run could not count.
Merging re-runs the scorecard (its own path), nothing trades from it.

## 2026-12-14 — The time machines in the control room: Atlas (15-minute and 1-minute) and the selection rules (control room only; deploy, trading unchanged)

The three time machines of 13.12 were committed only as markdown in the repository. Now they are in the control room,
read straight from `main` like the other research cards (no restart needed when they refresh). «Автолаб» → «Atlas»:
«Машина времени: что выбрал бы Atlas раньше и что было потом» – for the main run (15-minute candles,
`research/atlas/TIMEMACHINE.json`) and the 1-minute pilot (`MINUTE.json`): Atlas' choice, the ones that passed its own
exam and random configurations of the same catalogue over the next 3 months, 6 months and up to today (average, median,
share in profit, count), what Atlas saw in the year before the date for comparison, a one-line verdict in plain words
(«выбор хуже случайного» / «лучше случайного, но в минусе» / «выбор работает») and, on a button, every date with the coins'
own move. «Демо» → «Стабильность по кварталам»: a button «Показать проверку правил отбора» with
`research/selection/result.json` – each selection rule's next-quarter average, on the common boundaries, share of picks in
profit, how often it beat picking blindly, the result of re-choosing every quarter and a strip of every boundary, with the
caveat written before the run. Also the Atlas card's red/yellow verdict pills now use the theme's red/yellow (they were grey),
and the stability card says at the top, with a red pill, which strategies its run could not count (the run of 13.12 13:42
UTC coincided with the bot's restart: MNT and CORE of the current roster are missing from its table and portfolio – until
now this was only in small print at the bottom).
`atlas.js`, `stability.js` only; checked in a browser at 1440 and 420 px with the real files, no console errors.

## 2026-12-13 — Atlas whole-history loader: Bybit's real first day, malformed old candles, rate limits (research only)

The first runs of the time machines lost coins to the loader, not to the market: BTC (Bybit's kline starts later than the listing data says), XRP (a malformed candle of 10.06.2021) and three 1-minute coins (rate limit through the lab relay, which shares one address with the trading bot). `atlas/exam.go`: history starts on the first UTC day both series really have, a malformed candle is a gap, a rate-limited page waits and retries, three pages at a time instead of five; the time-machine workflows run two jobs at a time and their report never runs after a cancel. `shadow-book.yml` retries the assets whose download the shared relay dropped (three passes), so the forward record does not lose a different handful of strategies each day.

## 2026-12-13 — The 1-minute pilot: Atlas on 1-minute candles through the time machine (research only)

Owner, 13.12.2026: «я бы смотрел и разбирал с самых малых таймфреймов, чуть ли не с 1м, и смотрел годовую историю … закономерности которые постоянно постоянно повторяются». Atlas' base candle is now a build-time constant (`atlas/base.go`: 15 minutes as before; `atlas/base_minute.go`, `-tags minute`: 1-minute candles, frames 1–30 minutes; the hour is no longer derived from the base candle) – the 15-minute engine and its tests are unchanged. `atlas-minute.yml`: on BTC, ETH, SOL, XRP and DOGE, as of six past quarter dates (06.2025–09.2026), Atlas searches the year of 1-minute candles before each date and its choices are traded forward next to 100 random configurations per date (`research/atlas/MINUTE.md`), with its own costs and slippage model – whether frequent short patterns survive fees.

## 2026-12-13 — Тень: the best configurations trade virtually; Atlas server can pause (research and control room; deploy, trading unchanged)

Owner, 13.12.2026 16:41 Oslo: «я не понимаю почему вообще хотя бы лучшие 50 конфигураций стратегий (не по одной на монету а включая разные лучшие на одной и той же монете) не торгуют на шадоу демо … они должны постоянно делаться виртуально» – «Это упущение». `research/shadow-book/`: a frozen book (`book.json`, never edited; each entry trades only from its own freeze hour) – group A, the 50 best archived recipes by his criteria (`research/stability/pool.json`, at most 5 per coin), and group C, the demo roster replayed virtually as the yardstick, frozen 13.12 16:00 UTC; group B, the 25 best by the last year alone, follows from `pool-all.json` (every recipe, compact – `pool.py` now writes it; choosing B among the candidates only would use the future). `shadow-book.yml` records them daily after 00:00 UTC with the stability scorecard's hourly execution (`shadow.js`, copied verbatim), each alone at 1x and each group as one wallet; control room «Демо» → «Тень: виртуальная торговля». Atlas server: `ATLAS_PAUSED=1` keeps the service, its state and `/atlas/` up while it searches nothing (an idle container costs next to nothing). `research/selection/test.py` (run by stability-pool after `pool.py`): the time machine for the owner's «нужен какой-то баланс» – at every quarter boundary each rule (best last year, last year all positive, whole history, a blend, everything) picks 25 recipes using only the quarters before it; what counts is what they earned in the quarter after. `atlas/timemachine.go` + `atlas-timemachine.yml`: Atlas run as of ten past quarter dates (06.2024–09.2026) on 10 coins on the year before each date only; everything it would have handed over is traded forward (3 months, 6 months, to date) next to 200 random configurations per date – does Atlas' choice keep earning after the choice (`research/atlas/TIMEMACHINE.md`).

## 2026-12-13 — Atlas engine watched from the bot: `atlas=[…]` in HEALTH, flag `atlas silent > 6h` (monitoring; deploy)

Owner, 13.12.2026 ≈ 14:00 Oslo: «основной движок будет вот этот» – but the engine's own Railway service logs were the only
place its failures showed, and the cycles read only the bot's. `aitrader.atlaswatch`: every 15 minutes the supervisor (in
its own thread, never delaying the loop) asks Atlas for `/api/summary` over the private network with the token the
control room already uses, keeps a compact state in kv `atlas`, and the HEALTH line shows
`atlas=[search 12.5%, contracts 24, findings N passed P, exams E green G, moved 0.1h]` (`off` without a token,
`unreachable <reason>, seen <age>` when it does not answer). A configured engine that neither answers nor moves for 6 hours
raises the red flag `atlas silent > 6h`; a finished snapshot («exhausted») and the owner's pause are normal. The control
room's Atlas proxy uses the same address helper. Nothing about trading changes; tests `tests/test_atlaswatch.py`.

## 2026-12-13 — Atlas 2.2 is the main engine; Atlas' SOL on the demo (owner's word; deploy)

Owner, 13.12.2026 ≈ 14:00 Oslo: «основной движок будет вот этот. Пусть он считает у меня на сервере огромное количество вариантов и очищает всё лишнее (и заново не считает) … протестируй их и сравни новую mnt с той что сейчас торгует, sol добавь в торговлю». The engine runs as the Railway service «atlas» (`atlas/server.go`, own volume, 2 vCPU, root directory `/atlas`; `docs/ATLAS.md`); every Q4 finding is replayed on its whole history by the owner's criteria. The two strategies of his screenshot on the whole Bybit history (`research/atlas/EXAM.md`; the harness repeats Atlas' year exactly): SOL +161 % last year but red over 5.2 years (PF 1.25, drawdown 72 % at 1x, 12/20 quarters); the new MNT +314 % last year but red over 3.2 years (drawdown 43 %, 8/12 quarters) – the MACD+ADX MNT that trades (12/12 quarters, drawdown 15.5 %) stays. SOL trades by his word as the eleventh strategy (`atlas-sol-eff8-v1`, `aitrader.families.atlas`: 45m bars from the bot's 15m candles, Bybit's own turnover, stop 5.7 ATR, target 5.4 ATR, 75 candles; signals equal to the engine's on the whole history and in the bot's window, `research/atlas/parity.json`); 1/11 × 7x, its own admission route `atlas_experiment`, outside the monthly review (the review's wallet replay leaves it out). Control room: «Автолаб» → «Atlas» and the program's interface at `/atlas/`; the pattern lab card shows the owner-objective tiers. `railway.json` watches `/Dockerfile` only (the Atlas service has its own). During setup the new service first built the bot's image for two minutes without exchange keys (failed health check, stopped); fixed by its root directory.

## 2026-12-13 — Pattern lab: the owner's own objective (research only)

Owner, 13.12.2026 11:09: «Я нашёл очень жёсткие ограничения прошлого движка, он мог выдать лучший короткий период при ужасной общей истории … а лучше сделай что-то своё на основе всех моих умозаключений и того что я хочу». `patternlab/owner.py` (default objective of the lab): a rule is judged on every 3-month block of the history before a sealed last 3 months (exact engine execution per block, `fastsim.simulate_blocks`, one signal pass per rule); a candidate needs ≥ 8 blocks, ≥ 75 % positive, no block below −12 %, PF ≥ 1.3 and growth over the whole history, the last pre-seal year positive (≥ 3 of 4 blocks, PF ≥ 1.2), drawdown ≤ 35 % at 1x, ≥ 3 trades a month, no liquidation, doubled costs positive, ≥ 60 % stable parameter neighbours; the sealed 3 months confirm it. BTC regime of every block is recorded. Rule fixed before any run; `tests/test_patternlab.py` checks that one great recent period with a poor long history cannot qualify. The 6.1 RC archive is not vendored: its idea (whole history + last 12/3 months + 75 % positive quarters) is part of this objective, with the last 3 months sealed instead of scored.
## 2026-12-13 — Demo: UMA back in the roster (owner's word; deploy)

Owner, 13.12.2026 11:10 Oslo: «Также верни uma, на долгосрок это очень доходная стратегия.» The exact archived champion UMA Z-score 4h (`uni-5f012907f0`, len 10, entry 2.75, exit 1.25; stop 2.5 ATR, target 3R, trail 3 ATR) takes new entries again in the idle tenth share: ten strategies, 1/10 each, 7x with the liquidation-safe leverage of this morning. Stability scorecard of 13.12: UMA alone at 1x +36.6 % a year over 3.3 years, 11 of 13 quarters positive, drawdown 13.4 %, profit factor 4.4, ~7 trades a year (stop beyond the 7x liquidation price at 16 % of its entries – the new sizing gives those entries less leverage). It keeps its fixed recipe and is not part of the monthly parameter review (`demo_year.RETURNED`; `adaptive.book` admits it next to the four originals and the five experiments). The other nine, open positions and history are unchanged.

## 2026-12-13 — Control room: «Лаборатория паттернов» on the Автолаб tab (deploy, trading unchanged)

`static/patternlab.js` shows the pattern lab from `research/patternlab/leaders.json` (pairs, rules tested, memory of tested rules, the fast kernel's parity and speed, the best rule of every coin × timeframe with its selection, holdout, last year, last 3 months and quarters; details on click) and the owner's desktop export of 13.12 (`owner-pc/summary.json`: 1 419 520 rules, 504 ranked, none at «Цель» or «Строгий», 30 history-download error records). Read straight from the repository; new runs need no restart. The stability scorecard now replays the demo portfolio with the liquidation-safe sizing deployed today (`live`), the previous plain 7x stays as a comparison (`plain7x`). Nothing trades.

## 2026-12-13 — Pattern lab: the owner's Pattern Engine 6.0 in the lab (research only, no deploy)

Owner, 13.12.2026: «интегрировать в нашу лабораторию этот движок … поработать над супер быстрым вычислением и жесткой оптимизацией чтобы память очищалась, лишний мусор удалялся и заново не считался»; «основная проблема этого движка в загрузке истории активов». `patternlab/engine/` holds the engine's 6.0 modules unchanged. `history.py` keeps every asset's candles, funding and open interest once (per-asset GitHub cache) and only extends them; a full download runs in parallel exact windows through the lab relay; BTC, OI and funding are shared series; snapshots are frozen per month and built exactly like the engine's downloader (same digest). `fastsim.py` computes a rule's signal once instead of on every bar of every block – metrics bit-identical to the engine (`selfcheck.py` before every search, `tests/test_patternlab.py`). `lean.py` replaces the per-rule SQLite rows with an 8-byte hash per tested rule and keeps metrics only for 300 leaders, 120 active rules and strict passes; the feature matrices are temporary; a tested rule is never simulated again for the same snapshot. After the search the top 12 leaders per pair are replayed once over the whole history for the report (holdout and the owner's criteria), never for selection. `.github/workflows/pattern-lab.yml` (history → search per coin × timeframe → publish), state in a per-pair GitHub cache (older entries deleted), a budget of new rules per run and a cap per monthly snapshot, results `research/patternlab/`, the owner's desktop export of 13.12 in `research/patternlab/owner-pc/`. `docs/PATTERNLAB.md`. Nothing trades.

## 2026-12-13 — Demo: liquidation always beyond the stop; SIGN orders within Bybit's ceiling (owner's word; deploy)

Owner, 13.12.2026 10:14 Oslo, on the proposal to keep the same position size but give an entry less leverage where its stop is far, and to release the SIGN fix: «Даю разрешения делаю всё». In the equal-margin Demo mode `leverage()` now lowers an entry's leverage until 1/lev ≥ 1.25 × stop distance + Bybit's maintenance margin (from the exchange tiers, 2.5 % when unknown) + 0.5 %, so the isolated-margin liquidation price lies beyond the strategy's stop; `custom_stake_amount` keeps the share's position size (1/10 of the realised wallet × 7) by raising the margin, still capped by Freqtrade's available stake and the exchange ceiling. Narrow stops keep 7x unchanged. Research behind it: `research/stability` (fresh quarterly replays from 60 000 USDT): 20 liquidations in the quarters at plain 7x, 0 with this rule, last year +2 804 % instead of +1 043 %, drawdown 16.5 % instead of 19.5 %, worst quarter −5.1 % instead of −8.2 %; with doubled costs 0 liquidations as well. CORE (42 % of entries) and RAYDIUM (25 %) had stops beyond the 7x liquidation price. Roster, shares, the 7x target, stops and the kill-switch are unchanged; open positions keep their leverage. ChatGPT's #161 (merged into this release) trims a stake that would exceed Bybit's risk ceiling at the mark price (SIGN error 110090 of 12.12) instead of letting the order be rejected. Tests: `tests/test_demo_book.py`.

## 2026-12-13 — Control room: «Стабильность по кварталам»; honest lab-import flag (deploy, trading unchanged)

Owner, 13.12.2026: «в стратегии больше важен контекст и смысл, в каком режиме рынка и насколько стабильно она зарабатывает … общая хорошая доходность и стабильность + конкретно доходность и стабильность за последний год и последние 3 месяца, а также разбиение всей истории на промежутки по 3 месяца»; «взять снова полный контроль над проектом себе, оценить текущий состав демо торговли, предложить и реализовать улучшения». `research/stability/scorecard.js` replays every admitted and retired demo recipe exactly (native Bybit candles and funding, hourly execution, all costs) alone at 1x and the demo portfolio as it trades (one wallet, 1/10 per entry, 7x), plus doubled costs, 1x, 1/9 and a liquidation-safe variant (same position size, the liquidation price always beyond the stop). History is cut into 3-month blocks counted back from the last complete UTC day, each with the BTC regime; a plain verdict (🟢/🟡/🔴) follows a rule written before the run (v2 added a drawdown limit after the first run). `stability-scorecard.yml` refreshes `research/stability/{scorecard.json,REPORT.md}` weekly and on every roster change; `stability-pool.yml` ranks every archived recipe by the same criteria (`pool.json`, `POOL.md`). The new card on the «Демо» tab (`static/stability.js`) reads them from the repository – no restart for new data. Monitoring: since 07.12 experiment batches come only by hand, so `lab import > 24h` stood red for days while the forward test and the labs kept arriving; the flag and `import_age` now follow the last successful import with data (`lab.last_contact`; an empty import is not a contact; `last_import` and the counters unchanged). Nothing here trades.
## 2026-12-13 — Bybit Demo order sizing at the exchange risk ceiling (ChatGPT's #161, released with the owner's word of 13.12)

Bybit rejected the 12 December SIGN entry with error 110090. Its requested order was computed close to the 34,000 USDT maximum at 7× using the limit price. The same quantity valued at Bybit's mark price exceeded that ceiling. Translate the exchange cap back to collateral at the order price in Bybit Demo equal-margin mode. The strategy inputs, 7× target, capital allocations and exits retain their existing settings.

## 2026-12-12 — Remove VET from new Bybit Demo entries

Owner: «В дополнение к этому убери vet.» VET is retired from new entries and any open VET trade keeps its original exit rules. The nine active recipes each use 10% of realised collateral at the existing 7× target. VET's allocation stays unused. Monthly review covers the four remaining original strategies and uses the same sizing as the live portfolio.

## 2026-12-12 — Owner-approved Bybit Demo 5+5 portfolio

«Добавь к этой пятерке сильнейших ещё одну пятерку которая проявила себя на последнем году очень хорошо, сразу деплой и запускай новую конфигурацию компании на демо торговлю». The ten entry allocations are MNT, VET, ARPA, BNB, 1000000MOG, SIGN, RAYDIUM, CORE, DEXE and WAL. Positions may use one tenth of realised collateral and the existing 7× target. Trades opened by prior versions keep their own exits. The five new yearly replay recipes use the owner's exact parameters and remain Demo experiments in the research record. The monthly reviewer runs for the original five with the documented forward, cost and portfolio checks.

## 2026-12-12 — Monthly adaptive Bybit Demo portfolio

The monthly review uses closed Bybit candles, funding and recorded Demo costs. It seals a challenger before its comparison window, tests it against the incumbent after costs, and checks the effect at the configured leverage in a shared wallet. A checked batch goes through the ordinary Demo manifest when the affected pairs are flat. Each version has its own trade tag. The position keeps its entry version's exits, and a missing manifest receipt rolls back the batch. An approved five-strategy portfolio uses five equal capital shares.

Owner decision: «Владелец разрешает первоначальную замену состава портфеля и дальнейшую автоматическую переоптимизацию пяти выбранных стратегий исключительно на Demo. Замена самих стратегий и изменение риск-параметров требуют отдельного разрешения.» The integration is gated by five independently confirmed approvals and a portfolio exam.

## 2026-12-12 — Focused Demo console and native Autolab replay

The Demo view shows trading results and the confirmed portfolio. Strategies open with the admitted roster, and the reserve filter shows historical exam passes. Legacy reports and diagnostics are accessible in Archive. Autolab shows the published cycle and the replay results, with the trial breakdown and benchmark available on demand.

The first replay used 24 frozen configurations on 15 Bybit markets. Four reserve configurations passed R2, all on MNT. The existing archive lacked MNT data in production. Autolab now fetches that market from Bybit, nominates one validated derivative for the standard cycle and keeps replay trials separate from the blind comparison. The sealed family ledger, maturity, trading configuration and all research thresholds are preserved.

## 2026-12-11 — Control room: Demo roster and Autolab results

The overview puts the live manifest first, with separate entry and position statuses and direct links to each strategy's chart and history. Missing position data is marked as unavailable. The Autolab card displays the paired benchmark, the blind comparison on the sealed tail, and portfolio and forward outcomes. Detailed research reports are in the Laboratory tab. Imported SOL, ETHFI and XRP charts are available as archived experiments with the failed exam status and the same entry permissions. Five completed one-off workflow wrappers are in the Git archive.

## 2026-12-11 — Autolab: regimes, portfolio contribution and matched blind exams

Research genomes can combine a prior event with a funding or higher-timeframe regime and use observed OI, volume per unit of ATR and momentum acceleration. Discovery rewards include stressed performance, 15–40 monthly trades and incremental portfolio quality. Each sealed exam retains the statistical verdict and a separate portfolio decision against the exact approved roster. Transfers use pre-cutoff asset similarity. Recent failed regions reduce guided spending while blind exploration continues. The paired mode of autolab-bench runs the previous Autolab revision against the current one on observed and null histories. See `docs/AUTOLAB.md`.

The research review identified repeated trials in already examined families. Guided search now spends on eligible families, allocating at most eight elite slots per family. The repeat benchmark used 7,200 unique trials per arm on 12 Bybit markets and the same budget on null histories. Both arms returned zero strong candidates. Portfolio validation uses completed common UTC days and forward confirmation counts completed trades. Five one-off workflow wrappers and generated UI snapshots moved to the Git archive. The UI check still reports JavaScript errors. Project results and archive locations are in `docs/PROJECT_REVIEW.md` and `docs/RESEARCH_ARCHIVE.md`.

The pre-release replay used a read-only copy of cycle 61 from the working lab. Two identical inputs produced the same 20,000-genome plan across 12 shards. The cycle now commits trial memory together with the state ledgers. The remaining UI smoke check preserves diagnostics when a page fails to get ready.

## 2026-12-07 — the labs' clock restarts itself when a tick never starts (no deploy)

07.12 the lab-clock tick dispatched at 19:12 UTC stayed «queued» without a single job: the chain of ticks (#146) stopped,
Autolab missed its 19:11 slot and research-lab would have missed 20:28. The Claude cycle at 19:59 UTC started a new tick by
hand (Autolab ran at once). Now `lab-clock.yml` runs hourly on cron, in its own concurrency group per run (never waits
behind a tick, never cancelled by one), and `scripts/lab_clock.py --revive` starts a new tick only when none is running or
was dispatched in the last 10 minutes; a lab run (research-lab, Autolab) waiting an hour with nothing of its workflow
running no longer blocks that lab either. Tests in `tests/test_lab_clock.py`. Workflows only: nothing trades, no restart.

## 2026-12-07 — control room: «Перепроверка портфеля и аудит демо» (read-only card; deploy, trading unchanged)

The owner wants every result in the control room. `static/auditcard.js` (loaded from `classic.js`, «Лаборатория», under the
one-wallet test) shows research/portfolio-audit (verdict and every gate of the swap rule, old vs new MNT at 7x and 8x, MNT
alone, CPCV, DSR, charts) and research/demo-audit (entries, missed / false / repeated signals, exits, bot ↔ engine
signals) straight from the repository, refreshed by `portfolio-audit.yml` without a restart. Nothing trades here.

## 2026-12-07 — MNT on demo: uni-eb93b51347 (MACD 14/34/9 2h + ADX > 20) instead of uni-e40b80cc37 (owner's word; deploy)

Owner, 07.12.2026 16:48 Oslo: «Замени текущую MNT на архивную конфигурацию uni-eb93b51347 (MACD 14/34/9, 2h + фильтр
нулевой линии + ADX(14) > 20 на входе, SL 2 ATR, TP 2R, трейлинг 3 ATR, выход по обратному пересечению MACD) … После
успешной проверки: Заменить только MNT на новую конфигурацию. Сохранить остальные 10 стратегий, плечо 7× и текущую
экономику. На 8× не переходить. Не трогать существующие открытые позиции.» The recheck (run 47865214449,
`research/portfolio-audit/RESULT.md`, rule registered before the run) passed every gate A–D: the bot's signals equal the
engine's bar for bar (`tests/test_mnt_parity.py`); MNT alone at 1x on Bybit's candles PF 2.71 vs 2.17, drawdown inside
trades 9.2 % vs 11.7 %, positive in 2024 / 2025 / 2026, costs × 2 PF 2.44; the one wallet at 7x from 1 000 USDT 435 419 vs
390 791 USDT, liquidations 2 vs 2, drawdown inside trades 26.3 % vs 26.4 %; every stress positive; ±1-step neighbours
80 / 80; CPCV positive in 100 % of 12 870 splits and above the old in 71 %; walk-forward 8 / 8 quarters; DSR 0.997 over
the 2 240-configuration grid; decoy p 0.001. The whole history is the selection window (ChatGPT): no clean test exists;
the forward record decides. `config/demo-approvals.json`: only MNT changes; the other 10, 1/11 of the wallet and 7x stay;
an open trade of the old MNT keeps its own exits as a closing strategy (`tests/test_demo_roster.py`). 8x was computed
(13 liquidations at 8x against 2 at 7x) and is not deployed.
## 2026-12-07 — SIGCHECK without restart dependence (monitoring; deploy, trading unchanged)

Owner, 07.12.2026 16:48 Oslo: «Исправить зависимость SIGCHECK от перезапусков (согласовать с ChatGPT)». SIGCHECK recomputed
every signal of the last 24 h from the bot's analysed candles, which a restart rebuilds (07.12: OG 02:00 UTC «missed» in
the 13:30 check, gone after the 13:49 restart – the candle read non-final through REST during the websocket outage stayed
in memory until the restart). Now (`observe.exchange_frames`, `observe.ledger_merge`) the trading strategies' signals come
from Bybit's final candles of their own timeframe, computed with the strategy's own code, and each signal is judged once
after its 40-minute entry window and kept in kv `sigcheck_ledger`: a restart can neither add nor erase a past «missed»;
later evidence only upgrades a verdict (missed → taken / busy / blocked). Signals before a strategy's latest admission
(«Допуск к новым входам … Добавлены» events) no longer count as missed. The `SIGCHECK` line adds `source=exchange n/N
upgraded= not_seen_now=`. Pairs without exchange candles fall back to the bot's candles. Tests: `tests/test_observe.py`.
Entries, exits, sizing and the roster are unchanged. Codex's open PR #78 also edits `signal_check` (dormant since 05.12):
the change is additive (an optional `records` argument) – see `docs/COLLAB.md`.

## 2026-12-07 — portfolio recheck with the old and the new MNT, demo audit (research)

Owner, 07.12.2026 16:48 Oslo, global patch «TRADING RELIABILITY & PORTFOLIO VALIDATION»: «Замени текущую MNT на архивную
конфигурацию uni-eb93b51347 … Полная независимая перепроверка портфеля … Аудит демо-торговли». Research only, nothing
trades: protocol `research/portfolio-audit/protocol.json` (registered before the run, with the swap rule A–D),
`screener/portfolio_audit.js` (the one-wallet model of `screener/pooled.js` plus the drawdown inside open positions,
calendar years, every year from 1 000 USDT, costs × 2, a 2.5 % liquidity cap, one-bar-late signals, 10 % missed entries
Monte Carlo, the gap stress; the MNT MACD grid of 2 240 configurations for walk-forward, CPCV / PBO, the deflated Sharpe
ratio and 1 000 decoy histories; every strategy's parameter neighbourhood), `scripts/portfolio_audit_report.py` (gates,
`RESULT.md`, charts), the demo audit `screener/demo_audit_engine.js` + `scripts/demo_audit.py` (the bot's trades since
01.12 against each strategy's logic on Bybit's final candles: entries, missed / false / repeated signals, exits, stake
÷ wallet ÷ N, leverage, bot ↔ engine signals), workflow `portfolio-audit.yml` (main only: the server relay), and
`tests/test_mnt_parity.py` (the bot's MNT MACD + ADX signals equal the engine's bar for bar, no look-ahead).

## 2026-12-07 — single-asset champions on 15m, cross-validated in both eras (research; control-room deploy)

Owner, 07.12.2026 13:40 Oslo: «продолжай поиск очень сильных и надёжных стратегий которые проходят все тесты, добавляй их в
мою агрессивную систему торговли если стратегия реально хороша во всём». The two-fold design of `research/single-cv/` on 15m
candles (protocol `research/single-cv15/protocol.json`, registered before the run, with the admission exam E1–E7 for any
«✓✓»): run 47824787812, 96 assets × 10 rules = 960 hypotheses. «✓✓ двойная проверка» 0; «✓ двойная» 3 – 1INCH Bollinger
15m 14/3.25 (the same configuration chosen in both eras, combined luck 0.023 %, BH needs ≈ 0.010 %), AVAX RSI 15m (same
configuration, 0.11 %), QTUM RSI 15m (0.35 %). Nothing qualifies for the demo. `single-cv15.yml` (dispatch), report options
in `scripts/single_cv_report.py`, control room «Лаборатория» → «Двойная проверка» → «Свечи 15m» (`masssearch.js`).

## 2026-12-07 — the labs' clock: research-lab every 3 h and Autolab every 2 h without GitHub's cron (no deploy)

Since #140 research-lab chains itself only for a run with `search=true`, so its quick runs – the forward test of the
frozen book → server import, the daily labs (`scripts/daily_labs.py`), the registry backup – were left to GitHub's cron,
which on this repository runs hours late or not at all (07.12: no research-lab run after 13:04 UTC, the 14:17 slot did
not start; Autolab, cron every 2 h, did not start at 12:41 or 14:41 UTC – its only run on main was dispatched by hand).
`lab-clock.yml` ticks every ~30 min by dispatching itself (one chain: concurrency group; its cron every 3 h only restarts
a broken chain); each tick `scripts/lab_clock.py` dispatches research-lab when its last run on main is 3 h old and
Autolab when its last one is 2 h old, never while one is queued or running (cancelled cron runs do not count). Both
start with their defaults: research-lab without the search, which stays manual. `tests/test_lab_clock.py`. Nothing
trades differently, no deploy (`.github/`, `scripts/`, `tests/` only).

## 2026-12-07 — Demo roster: BEL off new entries, 11 strategies at 1/11 (owner's decision; deploy)

Owner, 07.12.2026 13:40 Oslo: «Исключить BEL из новых входов. Оставить остальные 11 стратегий без изменений. Распределять
маржу по 1/11 общего капитала. Сохранить 7x и коллективное реинвестирование». `config/demo-approvals.json` drops BEL RSI 1h
39/30 (`uni-480b16e390`) from `approved` and `coins`; the other 11 configurations are byte-identical. N of the equal-margin
mode is the number of admitted pairs (`manifest.entry_pairs()`), so each new entry now gets 1/11 of the wallet at 7x; the
wallet stays one (profits and losses shared and reinvested). BEL's demo history stays in the statistics; an open BEL trade,
if any, ends on its own stop, target or exit signal. Leverage, exits, exchange stops, kill-switch and demo-only unchanged.
## 2026-12-07 — one-wallet test of the 11 strategies with a 1 000 USDT deposit (research only)

Owner, 07.12.2026 13:40 Oslo: «… Сохранить 7x и коллективное реинвестирование. Повторить портфельный тест с депозитом $1 000».
`leverage.yml` gets a `pooled_run` input: a folder with a protocol of one-wallet runs registered before the run
(`scripts/pooled_runs.py` builds the union of the approvals the runs need, runs `screener/pooled.js` for each and writes
`RESULT.md` / `summary.json`). First protocol `research/portfolio-pooled/d1000/protocol.json`: the 11 strategies (without BEL)
at 1 000 USDT on Bybit's own candles 28.10.2023–05.12.2026 (main), on the exams' prices, under stress (costs ×2, 2.5 % of the
hour), the 12 with BEL for comparison, the 11 at the previous test's 57 744 USDT and each calendar year; leverage grid 1–7x.
Bybit's candles and risk-limit tiers come through the server's relay, which accepts only runs on main: a run on a branch uses
the tiers committed on 07.12 00:53 UTC and computes only the exam-price variants (run 47825928639: 11 strategies, 1 000 USDT,
7x, 28.10.2023–31.10.2026: 446 785 USDT, ×447, worst drawdown 21.3 %, worst month −10.0 %, 3 liquidations; with BEL ×384,
drawdown 18.8 %, 5 liquidations, BEL −2 188 USDT with 2 of them). Control room: `static/pooledtest.js` (loaded from
`classic.js`) shows `summary.json` in «Обзор» and «Лаборатория» – a deploy of the control room only; nothing trades.

## 2026-12-07 — research-lab: the walk-forward search only by hand (owner: «Даю все разрешения»)

The Freqtrade walk-forward search of `research-lab` (screen + 4 runners, ~17 runner-hours a run, 31 runs / 73 h in 3.5
days) produced nothing that trades (the demo roster is fixed) and took the runners other workflows queue for; Autolab
took over the search. Its `screen` and `run` jobs now run only with `search=true` (workflow_dispatch) and no longer chain
the next run; every scheduled run (8 a day) still does prep with the daily labs, the forward test of the frozen book
(`shadow` → server import, keeps `HEALTH … forward=` fresh) and the registry backup. Re-enable: start it with search=true.
`railway.json` now also watches `.dockerignore` and itself: a change to what goes into the image rebuilds it. Railway
decides with the watch list of the running deploy, so #140 itself was skipped; a comment in the `Dockerfile` (#141)
deploys the slimmer image of #139 – one deploy, no trading change.

## 2026-12-07 — Cleanup: lighter image and checkouts, shorter context files (owner's patch «REAL PERFORMANCE & PROJECT CLEANUP»)

The server image copies only the research files the server reads (`.dockerignore`: `research/{imports,external,
hypotheses,tradfi}`, `owner-demo-history.json`; 138 → 20 MB of research in the image); the CI image job mounts the three
research folders its tests read. `research-lab` keeps 3 days of batch files instead of 14 (the live import goes through the
lab API; older batches stay in git history and the registry): `research/imports` 119 files / 86 MB → 26 / 20 MB, the
server's start-up import parses ~9× less; the working tree 153 → 89 MB for every checkout. Context files every session
reads: `CLAUDE.md` 10.3 → 6.2 KB (same rules, a map of the project, the owner's exceptions in one list),
`PROJECT_STATUS.md` 17.7 → 4.8 KB (current state only), `docs/COLLAB.md` 53 → 24 KB (last 10 journal entries; older in git
history). Rollback point: commit `fc477d2`. No change to trading code, strategies, roster, sizing or leverage.

## 2026-12-07 — Higher-timeframe signals no longer lost when the websocket is down (defect fix, owner's OK 12:38)

07.12 02:25–04:15 UTC the Bybit websocket was down and every candle came by REST one second after its close. The hourly
OG candle 02:00 read at 03:00:01 was not final (or not there yet); hourly candles are read again only at 04:00, after the
2-candle window of the late-candle catch-up, so the OG entry signal of that candle was lost (SIGCHECK `missed=1`). Every
demo strategy (1h–12h on the 15m bot) was exposed during such outages. Live, `ftbase._with_base_candles` now rebuilds the
newest complete higher-timeframe candles from the bot's own 15m candles (read every 15 minutes): a missing candle is added,
a not-final one corrected, so the signal fires on time or through the existing catch-up; with the websocket working both
are the same candle and nothing changes; backtests unchanged. Each rebuilt candle is logged once («htf candle … rebuilt
from the bot's 15m candles (exchange: …)»). No change to strategies, roster, sizing, leverage or exits.

## 2026-12-07 — Autolab: autonomous research and self-learning lab (research only)

Owner, 07.12.2026, global patch «AUTONOMOUS RESEARCH & SELF-LEARNING ENGINE»: «Прочти патч, проанализируй всё, составь
план работы. Оптимизируй работу и приступай рационально по использованию.» `screener/auto/` turns the one-off single-asset
searches into one continuous cycle on the same engine, rules, costs and 1h data: plan by a learner (Thompson sampling over
genes and operators, a 15 % blind control group that sets the learner's weight, at least 25 % exploration) → 12 shards
(successive halving R0/R1/R2 on the discovery window cut at 25.05.2025, error analysis with corrective A/B judged on V,
ablation, PBO, deflated Sharpe, cost stress, neighbours, null histories, the sealed holdout 01.06.2025–30.11.2026 with
every look counted, forward record after freeze) → learn (append-only memory, ledger, evidence packages, report). New logic:
entries from 16 look-ahead-tested conditions (`prims.js`), research only (owner's exception recorded in `CLAUDE.md`).
`autolab.yml` every 2 h with checkpoint/resume and recovery of an unfinished cycle; state on the branch `autolab-state`;
`autolab-bench.yml` compares the old search and Autolab on the same data and budget, also on null histories.
`tests/test_autolab.py`: no look-ahead, learner blind to holdout/forward, resume without loss or repeat, reproducible,
nothing strong on null markets, the learner steers and finds a planted edge, gates not weaker, trading untouched.
`scripts/trading_fingerprint.py` + `research/auto/trading-baseline.json`: the demo's trading files and facts before and
after the patch. Holdout looks come from one queue across shards (one look per family: its best discovery member after
maturing one cycle); long data holes are trimmed (continuous history after the last one) and rejected assets re-checked
daily; tempered Thompson sampling; `scripts/daily_labs.py` dispatches autolab once a day if its cron did not run.
First six cycles on real data (dev state): 89 searchable assets, 150 after the trimming fix, 84 k experiments; the
learner's genomes passed T in 9.2 % of cases against 0.4 % for the blind control and V in 0.47 % against 0.006 % (much of it
near relatives of earlier passers – hence one holdout look per family); weight 0.5 → 0.8; 6 holdout looks, none passed – no
strategy claimed. Bench
(`research/auto/bench/RESULT.md`, 83 assets, ~49 k strategies each): neither lab finds a strong strategy; the old search
spends 168 holdout looks for 12 «candidates» and gets 7 from 150 looks on null histories (noise level), Autolab 13 / 4 looks
and 0 / 0. A read-only control-room card «Автолаб» (`static/autolab.js`, loaded by `classic.js`). Nothing trades; no file
under `src/` other than the card, `ft/`, `config/` changed.

## 2026-12-07 — control-room preview names the files it could not load (tooling only)

The `hq-preview` check failed three times on 06.12 with four «Failed to load resource: … status of 404 ()» errors that
did not say which file was missing (the cards of #116/#119 went out before the lab had written their result files), so
the files had to be guessed. `scripts/hq_preview.py` now appends each failed resource's address to its console error and
lists every response with an error status and every request without a response (requests the page cancels itself by
moving on are left out) in the log and in `docs/preview/console.txt`. What fails the check is unchanged: the number of
console errors. No bot code, no deploy.
## 2026-12-07 — single-asset champions, cross-validated in both eras (research only)

Owner, 07.12.2026 03:25 Oslo: «Продолжай искать стратегии не слабее наших 12-ти торгующих … около 20-30 надежных
стратегий». Every single-asset run so far tested a pick once (one era chooses, the other judges); three Bybit years hold
too few trades for most real edges to pass the correction. `single-cv.yml` (protocol registered before the run:
`research/single-cv/protocol.json`) runs two folds on every asset with ≥ 2 searched years in both eras: each of the 10
rules' best configuration (1h–12h) chosen on the early history and frozen on the Bybit years, and chosen on the Bybit
years and frozen on the early history, both against 1 000 / 10 000 null histories. A hypothesis (asset × rule) passes
«✓✓ двойная проверка» when both folds hold on their own (≥ 20 trades, net > 0, profit ÷ loss ≥ 1.3, luck ≤ 5 %), Fisher's
combined luck chance is ≤ 0.1 % and Benjamini–Hochberg significant at q = 0.1 over every hypothesis. Both folds also get
the unchanged single verdicts and enter `research/single-pooled.json`. `screener/single.js`: `--group family` (one pick
per rule over its timeframes) and `--only FILE`. Nothing trades; no server change.
Results (runs on the branch `claude/single-cv-20261207`): per rule (47737014059, 930 hypotheses) 5 «✓✓ двойная проверка», all
on demo coins (JST ×2, SKL ×2, BNB). Per rule × timeframe (47746361503, 4 650 hypotheses, registered as «per_timeframe» before
its run): 6 «✓✓» (JST ×2, SKL ×2, OG, ZEC – all on demo) and 13 «✓ двойная» (both eras hold, combined ≤ 1 %; luck alone would
give ≤ 2.8), 9 of them on new coins: XMR Z-score 12h, IOST EMA 6h, KAVA Z-score 1h, ETH RSI 6h, RVN Z-score 2h, SOL MACD 12h,
ATOM MACD 6h, SHIB1000 RSI 1h, ROSE MACD 6h. Floor refinement (47750227752, `scripts/single_refine.py`, `single-refine.yml`,
registered before the run): the picks at the 10 000-null floor measured with 100 000 nulls – SKL Z-score 1h 0.001 % and JST
Bollinger 2h 0.004 % now pass their own runs' correction; SOL MACD 2h (fold 2) 0.012 %, above the 0.004 % threshold. The
«✓ двойная» luck estimate in the reports is the exact one (both folds judged × 0.22 %), not the m × 1 % ceiling. Control room
(`masssearch.js`, read-only): «Двойная проверка» in «Обзор» and «Лаборатория».

## 2026-12-07 — demo leverage 7x (owner's decision)

Owner, 07.12.2026 02:38 Oslo: «Вот и ставь 7 плечо на демо торговлю и не спорь со мной». `EQUAL_DEMO_LEVERAGE` 2.0 → 7.0
and `config/trade.json` `max_leverage` 2 → 7: each admitted strategy still gets 1/N of the wallet as margin, now at 7x
(never above what Bybit allows for the position). New entries only: open trades keep the leverage they opened with. The
roster, the strategies' parameters, exchange stops, the kill-switch and the demo-only rule are unchanged; real money stays
1x. History before the decision: `research/portfolio-pooled/RECHECK.md` (one wallet, Bybit candles 28.10.2023–05.12.2026:
7x ×18,2, worst drawdown 20,2 %, 8 liquidations; 3,5x the highest leverage without one).

## 2026-12-07 — one-wallet recheck: sensitivity to the liquidity assumptions (research only)

The recheck (run 47727994293) matched ChatGPT's drawdowns, profit factor, the last leverage without liquidations (3.5x)
and the entries with the stop beyond the liquidation price (16 vs 15), but not the capital multiples (×6.3 vs ×10.4 at
2x, ×11.4 vs ×30.0 at 3.5x). `pooled.js --impact-mult` and five sensitivity runs (no impact, half impact, the cap at 10 %
and 20 % of the hour, no cap and no impact) show how much of the gap the liquidity model explains; reported after the
registered variants, outside the verdict.

## 2026-12-07 — recheck of ChatGPT's one-wallet figures (research only)

Owner, 07.12.2026 01:56: «Независимо перепроверь результаты именно на модели общего кошелька. Состав и параметры стратегий
не меняй.» `pooled.js` gains `--src bybit` (Bybit's own candles of each strategy's timeframe in the window, the Binance
series only as warm-up), `--to`, `--liq-mode day` and `--cost-mult`; a liquidation now uses the maintenance margin of the
risk-limit tier the position falls into (the engine is run once per tier margin), and every run reports the profit factor
and the entries whose stop lies beyond the liquidation price (the engine records each trade's initial stop distance).
`leverage.yml` input `recheck=yes` runs seven pre-registered variants (`research/portfolio-pooled/recheck-protocol.json`)
and writes `RECHECK.md`. Nothing trades; the demo keeps 2x.

## 2026-12-07 — one-wallet model: per-strategy liquidity figures (research only)

The first run capped more than half of the entries at 2x by liquidity. `pooled.js` now reports per strategy the entries,
how many the liquidity cap shrank, the median hourly Bybit turnover at entry, the median share of the wanted position
kept and the profit it brought into the wallet; `pooled_report.py` shows them at 2x.

## 2026-12-07 — one wallet for all the demo's strategies on history, 1–7x (research only)

Owner, 07.12.2026 01:41: «Реализуй единую портфельную модель для всех 12 стратегий: общий депозит, маржа на новый вход —
1/N текущего реализованного капитала … Пересчитай всю историю именно по этой модели, перебрав плечи 1–7x с шагом 0,5x.
Найди оптимальный баланс доходности и портфельной просадки.» `screener/pooled.js` (protocol
`research/portfolio-pooled/protocol.json`, registered before the run): each strategy's trades at leverage L from the
engine with a fixed position (isolated margin, tier-1 maintenance margin, liquidation, fees, slippage, Bybit funding),
replayed through one wallet – margin = realized wallet ÷ N, never more than the free margin, the position capped by
Bybit's risk-limit tiers at L (`leverage_mmr.py` now saves every tier) and by 5 % of the previous hour's Bybit turnover,
square-root impact, daily mark-to-market. Checked against the engine: one strategy at 1x/2x gives the same result
(×1.3649 vs ×1.3647). `leverage.yml pooled=yes` runs the 12, without MNT and with 1 000 000 USDT;
`scripts/pooled_report.py` finds the best return ÷ drawdown. Nothing trades; the demo keeps 2x.

## 2026-12-07 — a backtest chart for every strategy that joins the demo (control room; deploy)

Owner, 07.12.2026 01:28: «добавь уже наконец для абсолютно всех стратегий график доходности и так далее, он не
добавляется автоматически почему то когда стратегия добавляется в компанию». The charts' backtest list
(`lab.engine_book`, read by `desk-history.yml`) held the screen's configurations and the desks' only, so a strategy
approved from another lab (the single-asset champions, ChatGPT's MNT and SUI) never got its chart. It now holds every
strategy of `config/demo-approvals.json`; the universe screen keeps 1h candles for the demo's 1h strategies
(`demo_1h_pairs`), and `desk-history.yml` fetches the 1h candles a just-approved strategy's chart needs if the cache
lacks them (`universe candles-1h`, server relay). Trading unchanged; deployed right away under the owner's rule of 06.12.
## 2026-12-07 — leverage optimum: a wiped portfolio counts as zero (research fix)

At 12x every sleeve of the full window was liquidated and the portfolio's value became NaN, which stopped
`leverage_optimum.py`. A sleeve with equity ≤ 0 now counts as 0 and the optimum treats a missing final as 0.

## 2026-12-07 — the demo's growth-optimal leverage on history (research only)

Owner, 07.12.2026 01:26: «Считай максимальное оптимальное плечо с рассчётом на максимальную прибыль». `leverage.yml
optimum=yes` (protocol `research/leverage-opt/protocol.json`, registered before the run) runs the 7x test's model over
the leverage grid 1x–12x, for the whole window and each calendar year, with and without MNT (`leverage.js --to
--exclude`); `scripts/leverage_optimum.py` reports the profit-maximising (Kelly) leverage, the largest leverage «в
норме» and the protocol's recommendation (half-Kelly, capped by «в норме» overall and in every year). Nothing trades;
the demo's leverage changes only by the owner's word.

## 2026-12-07 — the 12 demo strategies at 1x–7x on history (research only)

Owner, 07.12.2026 00:49: «Протестируй систему из 12 стратегий при 7 плече на истории, если всё в норме ставь 7 плечо.»
`leverage.yml` (protocol `research/leverage7/protocol.json`, registered before the run, with the four conditions of
«в норме»): every approved strategy on its own timeframe with 1/12 of the capital as isolated margin at 1x, 2x, 5x and
7x – fees, slippage, Bybit funding, liquidation at the symbol's tier-1 maintenance margin from Bybit's risk-limit table
(`scripts/leverage_mmr.py`, server relay) on the bar's extreme – a liquidated sleeve stays dead; the portfolio day by
day (`screener/leverage.js`), the verdict and the tier-1 position limits (`scripts/leverage_report.py`). Nothing
trades, no redeploy; the demo's leverage changes only if the verdict is «в норме».

## 2026-12-07 — Demo roster: our 10 + ChatGPT's MNT and SUI, and a stable roster policy (owner's decision; deploy)

Owner, 07.12.2026 00:29 Oslo: «Ты снова поставил только 3 монеты торговать, было же 10 чемпионов … Сделай уже нормальную
систему сохрани и количество монет чтобы торговля не была редкой … К 10 имеющимся нашим добавь минимум 2 стратегии от
chat gpt». `config/demo-approvals.json`: the 11 of 06.12 without LIT (another coin's data) – UMA Z-score 4h, SKL Z-score
1h, JST Bollinger 2h, VET, OG, BEL RSI 1h, ARPA Z-score 1h, CHZ MACD 4h, ZEC MACD 6h, BNB MACD 12h – and ChatGPT's two
not refuted on the candles before 2024 (`research/candidates/RESULT.md`): MNT MACD 2h 18/48/9/1 (stop 2.5, target 3,
trail 3; no clean window, 270 trades on the Bybit years) and SUI RSI 12h 5/25/75/45/55/100 (stop 4, target 4; 5 clean
trades, PF 5.2 on the Bybit years). APT and ARB, which lost on the clean window (PF 0.17 and 0.12), are not added. 1/12
of the wallet at 2x each. Roster policy written into `CLAUDE.md`: the roster is stable; additions on top after the exam
and the owner's word; removal only by his word or a proven data error.

## 2026-12-07 — candidates: the Bybit window on Bybit's own candles too (research only)

MNT and 1000BONK have no Binance market of the same asset, so the recheck had no figures for them at all. `candidates.yml`
also runs the seven on Bybit's own 2h candles and funding of the screen's cache (the whole Bybit window – ChatGPT's
selection years, comparison only); the verdicts are unchanged.

## 2026-12-07 — ChatGPT's 7 candidates: independent recheck on the candles its search never saw; all 7 into the shadow (research only)

Owner, 07.12.2026 00:04: «Проведи независимую перепроверку 7 стратегий, найденных ChatGPT … Не оптимизируй исходные
параметры … Работай экономно»; 00:11: «проверь лучшие находки chat gpt, если его находки сопоставимы-добавь их в систему».
791 200 configurations chosen on 2024–2025 and checked on 2026 leave only the candles before 2024 as clean evidence.
`candidates.yml` (protocol `research/candidates/protocol.json`, registered before the run) runs the exact parameters on
every 1h candle of the same asset before 01.01.2024 (Binance archive, `single1h_data.py --pairs --bybit-funding`) against
10 000 null histories, and on the whole Bybit window for comparison; `prehistory.js --judge-to` limits the judged window.
Verdicts: «сопоставим с демо» (≥ 30 trades, luck ≤ 0.1 %, corrected over the candidates) – the only one that may join
the demo –, «сильный кандидат», «наблюдение» (no clean window: MNT, BONK). All seven join the shadow before its start
(07.12 00:00 UTC; `research/shadow/protocol.json`), each on its own asset – the research collection is
`research/candidates/collection.json`. Nothing trades, no redeploy.
## 2026-12-07 — Demo roster: only the strategies of maximum confidence (owner's decision; deploy)

Owner, 07.12.2026 00:11 Oslo: «Оставь только те стратегии в которых ты максимально уверен в надёжности, проверь лучшие
находки chat gpt, если его находки сопоставимы-добавь их в систему». `config/demo-approvals.json` keeps the three
strategies that pass the Benjamini–Hochberg correction over every single-asset check of every direction together
(1 831 checks, `research/single-pooled.json` «all»): UMA Z-score 4h 10/2.75/1.25 (luck 0.01 %), SKL Z-score 1h
20/3.5/0.25 (0.01 %), JST Bollinger 2h 52/3.5 (0.02 %, the same configuration best in both directions). LIT (another
coin's data), VET, OG, BEL, ARPA, CHZ, ZEC and BNB open nothing new; open trades end on their own rules. 1/3 of the
wallet at 2x each. ChatGPT's candidates are checked separately (`research/candidates/`).

## 2026-12-07 — data fix: no Binance history before a young coin's Bybit listing; LIT result invalid (research)

Bybit's LIT is Lighter, listed 30.12.2025; Binance traded Litentry under the same ticker for years. The identity check
compared only the first 60 Bybit days, so the 1h search chose and tested LIT Z-score 1h mostly on Litentry's candles:
the result is invalid (`research/single1h/result.json`: «✗ данные другой монеты»). `prehistory_data.py` and
`single1h_data.py` now use no Binance candles before the Bybit start of an asset whose Bybit series begins more than
30 days after the search window (`LATE_DAYS`); `single_pooled.py` leaves out every committed row of a young coin tested
on earlier Binance candles (56 rows, listed in `research/single-pooled.json` «excluded»), and the control room hides them.
The flawed 1–2 early years run and the cancelled 15m run are removed and will be repeated on the fixed data. LIT stays on
the Demo until the owner decides.

## 2026-12-06 — single-asset champions v3: 15m and the assets with 1–2 early years; one correction over every run (research only)

Owner, 23:51: «Доделывай это. Продолжай искать крутые стратегии как 11 текущих.» `single1h.yml` takes the data's
interval (1h or 15m), the timeframes (1h data: 1h–12h built from it), the early days needed and a maximum (`--max-days`:
only what earlier runs could not search) and the results folder. Two forward runs, registered in
`research/single-v3/protocol.json`: (A) 1h–12h on assets/timeframes with 1–2 judged early years (`research/single-y1/`);
(B) 15m on assets with ≥ 2 early years (`research/single15m/`). `scripts/single_pooled.py` applies the same
Benjamini–Hochberg correction over every single-asset run together – forward runs (same test years) and all directions
(strictest) – into `research/single-pooled.json` after each run; the control room's «Самые надёжные стратегии» shows both
(«общая», «строже всех») and the v3 runs in «Лаборатория» (static `masssearch.js`, deployed under the owner's rule of 06.12). `prehistory.js`/`single.js` aggregate from any base
candle (2h behaviour unchanged). Nothing trades, no redeploy.

## 2026-12-06 — rebuild for the new Demo roster

Railway's image build of #117 failed on its side (no build log; the same Dockerfile builds in CI). A comment-only
change in `lifecycle.py` triggers a fresh build of the same code.

## 2026-12-06 — Demo roster: the 11 most reliable single-asset strategies (owner's decision; deploy)

Owner, 06.12.2026 22:42 Oslo: «Ставь новый состав» (after «Поставь на торговлю только исключительно самые лучшие стратегии»
and «Нам нужно больше таких стратегий … штук 10»). `config/demo-approvals.json` now approves the 11 single-asset strategies
that pass the correction for the number of checks (`claude/reports/2026-12-06-single-1h.md`), one per asset, each chosen
on the asset's early Binance history and tested unchanged on its Bybit years: SKL Z-score 1h 20/3.5/0.25, LIT Z-score 1h
10/2.75/0.25, VET RSI 1h 11/30, OG RSI 1h 5/10, BEL RSI 1h 39/30, ARPA Z-score 1h 20/3.5/1.25 (`research/single1h/`), UMA
Z-score 4h 10/2.75/1.25, JST Bollinger 2h 52/3.5, CHZ MACD 4h 17/70/9, ZEC MACD 6h 22/56/15, BNB MACD 12h 6/60/10
(`research/single/`); exactly their exits; the engine's twins reproduce every parameter (checked). The owner's UMA
Bollinger 2h and FLOKI keep their history and charts but open nothing new (`lifecycle.OWNER_DEMO_ENTRIES`, empty);
CAKE, MNT, ATH and ETHFI open nothing new. The open CAKE and ATH trades end on their own stops and targets. Sizing
unchanged: 1/N of the wallet at 2x, N = 11. Tests follow the new roster.

## 2026-12-06 — control room: the most reliable strategies and the 1h single-asset champions (read-only)

«Обзор» gets «Самые надёжные стратегии»: every single-asset strategy that passes the correction for the number of
checks – its own run's, or the stricter one over the 2h–12h and 1h forward searches together (535 checks,
`research/single1h/result.json` «pooled») – with its test figures and luck chance; «Лаборатория» shows the 1h runs
(`research/single1h{,-split,-rev}/result.json`). Static file only (`masssearch.js`); deployed right away under the
owner's rule of 06.12 – the demo does not change.
## 2026-12-06 — single-asset champions v2: the reverse 1h direction (research only)

The 1h forward search gave 7 very strong strategies (`research/single1h/RESULT.md`; with the first search under one
correction for 535 checks, 13). `single1h.yml` takes `directions` (forward, split, reverse); reverse chooses on the
Bybit years and tests on the early history (`research/single1h-rev/`), for double confirmations as in
`research/single-rev/`. Protocol section added before its run. Nothing trades, no redeploy.

## 2026-12-06 — single-asset champions v2: the 1h timeframe (research only)

Owner: «Нам нужно больше таких стратегий … Грубо говоря штук 10 … А не 2», «Продолжай искать и вычислять». The first
single-asset search (2h–12h) found 2 strategies that pass the correction for ~300 checks; the real ones among its 10
strong lack trades for it. `single1h.yml` (protocol `research/single1h/protocol.json`, registered before the run)
repeats the search on 1h candles of Binance's archive for the same assets (`scripts/single1h_data.py`): forward (early
history → Bybit years) and split (before 01.12.2025 → after) for assets without two early years; the ten rules × 3 000
draws, 3 picks per asset, 1 000 nulls and 10 000 for the picks ≤ 5 %, the verdicts unchanged (`scripts/single1h_report.py`,
plus the stricter correction together with the first search). `single.js` and `prehistory.js` take `--base 60` for 1h
data; their 2h behaviour is unchanged. Nothing trades, no redeploy.

## 2026-12-06 — control room: single-asset champions in the mass-search card (read-only)

The card shows the single-asset champions in both directions (`research/single/result.json`,
`research/single-rev/result.json`, and for assets without early history `research/single-split/result.json`): every
strong pick with its search and test figures, the luck chance and the verdict,
and on top the assets strong in both directions with the same kind of strategy (JST: the same configuration); the
strong ones on «Обзор» too. Static file only (`masssearch.js`,
not in the other session's open PR #106); deployed right away under the owner's rule of 06.12.
## 2026-12-06 — time-split results for assets without early history; 6 more single-asset rules in the shadow (research only)

Stage 1 (47688340696): 156 assets without the early-history test searched on their Bybit candles before 01.12.2025 (468
picks); the year after (47688591428, precise 47688772091): 6 strong with a luck chance ≤ 1 % against about 3 by luck,
15 candidates ≤ 5 % against about 17 – little signal in one year. MNT appears twice (MACD 2h 26/50/11 and MACD 12h
6/36/18), in line with the demo's MNT MACD 2h. The 6 joined the shadow before its start as single-asset variants (63
rules), marked as weaker evidence.

## 2026-12-06 — single-asset champions for assets without early history: a time split (research only)

Owner: «Продолжай работу». Assets without ≥ 2 years of early Binance history (MNT, ATH, ETHFI, most young coins) cannot
take the early-history test. `single.yml` with `window: split` (split 2025-12-01) searches each such asset on its Bybit
candles before the split (≥ 365 days, ≥ 20 trades) → `research/single-split/picks.json`; `prehistory.yml` with source
`single-split`, window recent and `judge_from: 2025-12-01` judges the picks only on the year after the split, which the
search never saw (new `--judge-from` in `screener/prehistory.js`; without it nothing changes) → `research/single-split/`.
Registered before the run: `research/single/protocol.json`, `split`.

## 2026-12-06 — single-asset champions, reverse results; 9 more single-asset rules in the shadow (research only)

Reverse direction: stage 1 (47686317472) searched 257 assets on their own Bybit years (771 picks); stage 2 on their early
Binance history (47686726012, precise 47686986145): 10 strong with a luck chance ≤ 1 % (luck: about 4), none passes the
correction for ~360 checks. JST Bollinger 2h 52/3.5 – stop 1.5, target 3, trail 3 – is the same configuration the
forward direction picked (luck chance 0.02 % there, 0.05 % here): the best on both halves of JST's six years. Strong in
both directions with the same kind of rule: JST (reversion), BNB, CHZ and WAVES (trend). Before the shadow's start the 9
new reverse picks joined it as single-asset variants (57 rules); JST's is marked as found in both directions.

## 2026-12-06 — single-asset champions, the reverse direction (research only)

Owner: «Продолжай работу». `single.yml` with `window: recent` searches each asset on its own Bybit years (≥ 730 days,
same candidate rules) → `research/single-rev/picks.json`; `prehistory.yml` with source `single-rev`, window early tests
the picks on the asset's early Binance history, which that search never sees (→ `research/single-rev/early`, the best
again with 10 000 nulls via `single-rev-top` → `research/single-rev/precise`), and `scripts/single_report.py … rev`
writes `research/single-rev/RESULT.md`. An asset where the same kind of strategy is strong in both directions has the
strongest evidence. Registered before the run: `research/single/protocol.json`, `reverse`.
## 2026-12-06 — the system's statistics start at the MNT trade (read-only)

Owner: «Должна начинаться точнее, со сделки mnt — это первая в данном проекте (данной конфигурации)». `perf.since` now
counts from `CONFIG_START` = 04.12.2026 18:00 UTC – trade 85, MNT short at 2x, opened 18:00:02, the first trade of the
current setup (found in the deploy log of its exit) – or from a later start over (kv `system_since`). Every figure of
the system follows: the result tile, closed trades, results card and the hourly return chart (UMA trade 84 of 03.12,
already outside as closed by hand, and the empty days from 01.12 drop out). Web only, demo trading unchanged; deployed
right away under the owner's rule of 06.12.

## 2026-12-06 — control room design patch and the system's return hour by hour (read-only)

Owner: «Проработай весь проект в плане дизайна и интерфейса, сделай большой качественный патч улучшения визуала» and,
about the return chart, «почему он не сложный с почасовыми изменениями и скачками, чтобы видеть полностью объективно
доходно-просадочные показатели». The old chart had one point per closed trade joined by straight lines, so a position's
dip between two closes never showed (its drawdown counted closes only). New `/api/system/curve` (`web/syscurve.py`):
the system's own trades (same filter as every figure) marked to market on every 1h or 15m Bybit candle since the clean
start – closed P&L + open positions at the candle close minus the taker fee both ways, plus the deepest point inside each
candle (adverse extreme), and "now" from the bot's own open P&L; cached a minute, read-only. New card «Доходность
системы по часам» (`static/equity.js`): curve with closed-only line, inside-the-hour band, entries and exits, the change
of every step, the drawdown from peak, 8 figures for the window (result, max drawdown by hour vs by closes, deepest
inside a step, now from peak, longest below peak, best/worst step and day, return to drawdown), 24 h / 7 / 30 days / all,
1 h / 15 min, drag to zoom, a step table and CSV. One design for every page: `static/theme.css` (colours, type,
controls; the candle chart and backtest canvases take their colours from it) and `static/control.css` (the control
room's layout, moved out of `control.html`); new header, overview order (status → figures → return → positions →
roster → results → research), group titles, drawer with backdrop, the strategy base on the same theme. Demo trading
unchanged; deployed right away under the owner's rule of 06.12.
## 2026-12-06 — the 12 single-asset champions join the shadow before its start (research only)

Precise re-test with unrounded luck chances (47684241837): 2 single-asset strategies pass the correction for ~300 checks –
UMA Z-score 4h (Bybit years +33 % a year, drawdown 10 %, luck chance 0.01 %) and JST Bollinger 2h (+36 %, 10.9 %, 0.02 %) –
and 10 more have a luck chance ≤ 1 % (CHZ MACD 4h, ZEC MACD 6h and 4h, JST Z-score 2h, BNB MACD 12h and 6h, IOTX RSI 2h,
UMA Z-score 2h, QTUM SuperTrend 6h, WAVES EMA 2h). Before the shadow's start (07.12 00:00 UTC) all 12 joined it as
single-asset variants (`pair`: run and booked on their own asset alone).

## 2026-12-06 — prehistory exam: the luck chance keeps 6 decimals; single-asset verdicts as data (research only)

`screener/prehistory.js` rounded the luck chance to 3 decimals – harmless with 1000 nulls, but with 10 000 nulls a
chance of 0.0014 became 0.001, slightly in the strategy's favour. It now keeps 6 decimals. `scripts/single_report.py`
also writes `research/single/result.json` (every pick with its verdict) for the control room. First precise re-test
(47683683612): 6 single-asset strategies pass the correction for ~300 checks – UMA Z-score 4h, JST Bollinger 2h and
Z-score 2h, CHZ MACD 4h, ZEC MACD 6h, BNB MACD 12h; it is run again with the unrounded chance.

## 2026-12-06 — single-asset champions: first verdicts, a precise re-test, single-asset variants in the shadow (research only)

Stage 1 (47682676870): 104 assets with ≥ 2 years of early history, ~22 000 variants each, 312 picks. Stage 2
(47683145349) on each asset's own Bybit years: 10 picks earn with a luck chance ≤ 1 % (pure luck would give about 3) –
UMA Z-score 4h and 2h, JST Bollinger and Z-score 2h, ZEC MACD 6h and 4h, CHZ MACD 4h, IOTX RSI 2h, BNB MACD 12h, WAVES EMA
2h – and 20 more ≤ 5 % (luck: about 15). None passes the correction for ~300 checks yet, but 1000 nulls cannot measure a
luck chance under 0.1 %: source `single-top` runs the picks ≤ 5 % again against 10 000 nulls (`out: research/single/precise`),
and `scripts/single_report.py` uses their precise chance, the correction still counting every judged pick. The shadow
takes single-asset variants (a `pair` in the protocol: run and booked on that asset alone).

## 2026-12-06 — single-asset champions: search on each asset's early history, test on its own Bybit years (research only)

Owner: «Продолжай работу в направлении что мне нужно, поиск единичных очень сильных алгоритмов на разных активах». The
daily screen searched each coin's last ~3.3 Bybit years, too few trades for one coin, and its picks were close to luck on
unseen years. `single.yml` (stage 1, `screener/single.js`) searches every asset with ≥ 2 years of early Binance history
(screened coins, young coins of the new assets lab via `prehistory_data.py --extra`, gold through PAXG) on that early
history only – ten rules × 2h–12h × 1000 draws; a candidate earns in both halves with ≥ 30 trades, profit factor ≥ 1.3
and drawdown ≤ 35 % – and keeps the 3 best per asset (`research/single/picks.json`). Stage 2: `prehistory.yml` with
source `single`, window recent, `min_days` 180, `out: research/single/recent` tests each pick on the same asset's Bybit
years against 1000 null histories; `scripts/single_report.py` → `research/single/RESULT.md` (very strong: luck chance
≤ 1 % and Benjamini–Hochberg at q = 0.1). Rules registered before the run: `research/single/protocol.json`.

## 2026-12-06 — control room: new assets and the stock shadow in the mass-search card (read-only)

The card «Массовый поиск · ранняя история» also shows the new assets lab (the champion rules on young coins and Bybit's
stocks: assets judged, share in profit, share with a luck chance ≤ 10 %, portfolio) and the stock shadow. Static file
only; deployed right away under the owner's rule of 06.12 («…улучшениях не меняющих текущую демо торговлю, всегда деплой
сразу»).

## 2026-12-06 — rule search on new assets: results; 4 more rules in the crypto shadow; a stock shadow (research only)

Young coins (47660509238, typical-return ranking): the best of 29 836 rules earn a typical 0–4 % a year there, but the
search picked MACD 6h 26/40/15 – already in the shadow – and three close MACD 6h variants that hold on the established
coins in both windows (`research/marketwide/new-young/RESULT-*.md`). Stocks (47660517691): MACD 6h/4h without the zero
line earn a typical +71–77 % a year on 68–71 % of Bybit's stocks over their 4–7 months – chosen there, no unseen stock
history exists – and do not carry over to crypto; EMA cross 2h 12/120/350 found on stocks holds on crypto in both
windows. Before the shadow's start the 3 MACD 6h variants and the EMA 2h joined the crypto shadow (36 rules). A stock
shadow (`shadow-stocks.yml`, `research/shadow-stocks/`, daily slot 06:11 UTC) records the stock search's 10 best rules
forward on every Bybit stock from 07.12 (`screener/shadow.js --source recent` on the new assets lab's 2h candles).

## 2026-12-06 — new assets: a robust yearly figure for the rule search; first results (research only)

New assets lab (47659489023, 509 assets: 276 young coins, 230 stocks, 2 metals, 1 energy): the champion rules earn as a
portfolio on young coins (MACD 12h 7/24/18 +43 % a year, worst drawdown 19 %; MACD 6h 26/40/15 +22 % / 12 %) but per coin
not better than the null histories (≈ 10 % at a luck chance ≤ 10 %); Bybit's stocks have only 4–7 months, 12h rules were
judged on 6–13 of them and the 4h/6h rules mostly lose. The first rule search on young coins (47659822417) ranked by the
mean of yearly returns, which short histories blow up (31 490 % a year); `window: new` now ranks by the typical yearly
return – the geometric mean over the assets without the extreme 10 % at each end.

## 2026-12-06 — rule search on the new assets (research only)

Owner: «продолжай вычисления и поиск новых стратегий на новых активах». `marketwide.yml` with `window: new` and
`kinds: young|stock` runs the market-wide search on the new assets lab's candles (young coins or Bybit's stocks, at least
60 days judged, `screener/marketwide.js --window new`) → `research/marketwide/new-<kind>/picks.json`; `prehistory.yml`
with source `newyoung`/`newstock` examines the picks on the established coins, which this search never sees – the recent
Bybit years and the early Binance history (`out: research/marketwide/new-<kind>/recent|early` →
`RESULT-recent.md` / `RESULT-early.md`).

## 2026-12-06 — new assets lab: the champion rules on young coins and TradFi (research only)

Owner: «продолжай вычисления и поиск новых стратегий на новых активах, не может быть такого что только представленные
альткоины годятся для стратегий чемпионов». Every search so far took only crypto with ≥ 900 days on Bybit (225 coins).
`newassets.yml` takes what they skipped – coins with 90–900 days (≈ 290) and Bybit's TradFi perpetuals (≈ 320: stocks,
ETFs, metals, energy): `scripts/newassets.py` lists them and fetches their 2h candles and funding through the relay
(cached per shard), the shadow's 32 frozen rules run on each against 1000 null histories (`screener/prehistory.js`, new
`--min-days`, 60 here: the histories are short), and `scripts/newassets_report.py` writes per rule and kind of asset the
assets in profit, the share with a luck chance ≤ 10 % and the equal-weight portfolio → `research/newassets/`.

## 2026-12-06 — owner's rule: improvements that do not change demo trading are deployed right away

Owner: «Не спрашивай у меня когда речь идет об улучшениях не меняющих текущую демо торговлю, всегда деплой сразу в таком
случае». Recorded verbatim in `CLAUDE.md` (Observation period) and `docs/COLLAB.md` (rule 4): control room, reports,
research and monitoring changes go live without asking, with green CI, a changelog entry, the post-deploy checks and the
60-minute spacing from the other agent's deploy; changes to what or how the demo trades still need his explicit OK.
First use: PR #94 (control room: shadow, both market-wide searches, champions portfolio). Docs only.

## 2026-12-06 — control room: the shadow, both market-wide searches and the champions portfolio in the mass-search card (read-only)

The card «Массовый поиск · ранняя история» now also shows the shadow (17 rules recorded forward without trading from
07.12: entries, closed and open trades, result since the start against the backtest's expectation; the primary rule
on «Обзор» too), both market-wide searches (forward and reverse: 40 picks each with their early-history and recent
top-80 portfolios and the verdict on the window they were not chosen on) and the champions portfolio (all surviving
rules together, also on «Обзор»). Same source: the lab's committed reports read from the repository in the browser. Static file only.
## 2026-12-06 — reverse search results, the champions portfolio, 15 more rules in the shadow (research only)

Reverse market-wide search: stage 1 (47655182195, 29 836 configurations on every coin's early history) put MACD with the
zero line on 4h–12h on top again; stage 2 (47655567607) on the recent Bybit years it never saw: 16 of 40 hold
(`research/marketwide/reverse/RESULT.md`) – MACD 6h/12h, some MACD 4h, EMA cross 2h/4h with long trend filters, and
Hull MA 12h 175, which held in both directions; MACD 2h fails on the recent years (costs). Before the shadow's start
(07.12 00:00 UTC) the 15 not yet in it joined as secondary variants (32 in all). `scripts/champions_portfolio.py`
combines every rule that held on its unseen window – equal shares, weekly, from the reports' top-80 curves – into
`research/marketwide/PORTFOLIO.md`: all 32 rules +51.8 % a year on 2018–2023 (worst drawdown 11.1 %) and +25.1 % on
2024–2026 (15.0 %); mean weekly correlation of the rules 0.64.

## 2026-12-06 — reverse market-wide search: picked on the early history, examined on the recent years (research only)

Owner: «Продолжай поиск чемпионов». The forward market-wide search picked on the recent Bybit years and examined on the
early history; the reverse search does the opposite, so the recent years are its unseen test. `marketwide.yml` with
`window: early` runs 1000 draws per rule × timeframe (the forward search's 400 are their first 400) on every coin's
early Binance history (`scripts/prehistory_data.py --all`, `screener/marketwide.js --window early`) → the 40 best in
`research/marketwide/reverse/picks.json`; `prehistory.yml` with source `reverse`, window recent and
`out: research/marketwide/reverse/recent` examines them on every coin's recent Bybit candles →
`research/marketwide/reverse/RESULT.md`. Rules registered before the run (`research/marketwide/protocol.json`, `reverse`).

## 2026-12-06 — the market-wide search's survivors join the shadow (research only)

Market-wide search: stage 1 (47651196209) judged 13 172 configurations on the whole top-80; stage 2 (47651342347) took
the 40 best to the coins' early history: 12 hold (`research/marketwide/RESULT.md`) – all MACD with the zero line on
4h–12h plus one Hull MA 12h; every EMA cross, SuperTrend, RSI and stochastic pick failed (a few coins carry them, or
they lose). Before the shadow's start (07.12 00:00 UTC) the 12 joined it as secondary variants, each on its own
timeframe's candles (`screener/shadow.js` no longer reads only 12h).

## 2026-12-06 — market-wide rule search (research only)

Owner chose «Поиск правил для всего рынка» (06.12.2026). The prehistory exam showed that «the best strategy on one coin»
is barely better than luck on unseen years, while one MACD 12h rule held on dozens of coins. `marketwide.yml` (stage 1,
`screener/marketwide.js`): the screen's ten rules × 2h–12h × 400 random draws, the same in every shard, each judged on
the whole frozen top-80 (`research/shadow/universe.json`) over the daily screen's Bybit candles; the 40 best by mean
% a year (at most 4 per rule × timeframe) → `research/marketwide/picks.json`. Stage 2: `prehistory.yml` with source
`picks` and `out: research/marketwide/early` runs them on the coins' early Binance history, which the search never saw,
and `scripts/marketwide_report.py` writes the verdicts (`research/marketwide/RESULT.md`, rules registered in
`research/marketwide/protocol.json` before the run). Also: the shadow report reads the protocol's start without its
note (the first run failed on it).

## 2026-12-06 — shadow of MACD 12h on the top-80 (research only)

Owner: «Вкратце пусть пока торгует то что у меня торговало. Но новые результаты нужно придумать как использовать во
благо развития компании и эффективности торговли» → chose «Тень MACD 12h» and «Поиск правил для всего рынка». The demo
keeps its roster. `shadow.yml` (daily, slot 05:41 UTC in `scripts/daily_labs.py`, after the universe screen refreshes
the candles) records the five MACD 12h rules that held on other coins' early history and recent Bybit years, frozen
(`research/shadow/protocol.json`, start 07.12.2026 00:00 UTC, flat), on the daily screen's own 12h candles with
Bybit funding, without trading; the 80 coins with the highest 30-day turnover are frozen at the first run
(`research/shadow/universe.json`). `research/shadow/REPORT.md`: entries, closed and open trades, the portfolio result
(1/80 per coin, 1x) since the start against its backtest's expectation. Judged after ≥ 60 days and ≥ 100 closed trades;
nothing reaches the demo without the owner.

## 2026-12-06 — control room: «Массовый поиск · ранняя история · одно правило на всём рынке» (read-only)

Owner: «Занимайся массовым поиском прибыльных алгоритмов, новых чемпионов»; every new part visible in the control room.
A card on «Обзор» («Новые чемпионы · одно правило на всём рынке») and on «Лаборатория»: each rule taken to other coins
with its top-80 portfolio on the early history (2018–2023, unseen by every search) and on the recent Bybit years, coins
in profit, trades a day, a weekly equity sparkline and, on click, the years and the strongest coins; the demo's
champions and the owner's strategies on their early history; the strategies confirmed on their own coin; the mass
search's counts. Data: the lab's committed reports (`research/prehistory/…`, `research/deep/best.json`) read from the
repository in the browser, so a new lab run shows without a redeploy. Static files only; nothing trades. The card
mounts itself next to «Классика» (loaded from `classic.js`): `control.html` and `control.js` are in ChatGPT's open PR
#78, and `docs/COLLAB.md` keeps the two agents out of the same files.

## 2026-12-06 — luck recheck for the mass search's coins (research only)

`luck-recheck.yml` takes the configurations whose score is the statistic (`configs`, default the daily screen's), the
parameter draws of every search, real and null (`combos`, default 500; the mass search used 3000, so its nulls must
too) and the report folder (`out`, so the daily recheck's report stays). First use: the mass search's marked coins
(1000000MOG, RAYDIUM, JUP, CAKE, MNT) with 200 null histories each → `research/recheck/deep/`.

## 2026-12-06 — prehistory exam: the mass search's and the demo's marked strategies on other coins (research only)

Mass search (47639303813: 3000 parameter draws, 10 decoys): 1070 configurations passed the seven checks against 688
per decoy copy; 14 marked on CAKE, MNT, 1000000MOG, RAYDIUM and JUP. Most of those coins are too young for early
history, so the `cross` source now also takes every marked strategy of the mass search and the daily screen, the
demo's champions and the owner's demo strategies to every other coin (33 origins) – early and recent window alike.

## 2026-12-06 — prehistory exam: one rule on many coins as a portfolio (research only)

Recent-window run (47644712441, 224 coins): ETH's MACD 12h (11/18/19, zero line) is profitable on 77 % of the other
coins' last ~3.3 Bybit years and at a luck chance ≤ 10 % on 39 % (luck: 10 %); TRX's MACD 12h 65 % / 29 %, BNB's and
ROSE's 58–67 % / 21–28 %. The report now adds the portfolio of each cross-coin rule – every coin an equal share of the
capital (1/N, 1x), daily – on all coins and on the 80 with the highest 30-day turnover (return a year, worst drawdown,
trades a day, years), from daily equity curves of the engine run (`prehistory.js --curves 1`).

## 2026-12-06 — prehistory exam: the recent Bybit window for configurations taken to other coins (research only)

Cross-coin run (47644002670): the slow MACD 12h rules confirmed on ROSE, TRX, BNB and ETH also hold on the other
coins' unseen early history – profitable on 63–80 % of ~123 coins and at a luck chance ≤ 10 % on 28–46 % of them
(pure luck: 10 %); EMA cross 12h of BTC 60 % / 26 %, MACD 6h of ETH 61 % / 20 %. The mean-reversion finds (UMA,
POWR, JST) do not carry over (22–43 % profitable, 6–15 % at ≤ 10 %). `window: recent` runs the same cross-coin
configurations on the other coins' own Bybit candles of the screen's ~3.3 years (the origin coin is left out: that
window is its search), so the families are judged on the recent market as well. Report: `research/prehistory/recent/`.

## 2026-12-06 — prehistory exam: confirmed strategies on every other coin's early history (research only)

First run (47642779314, 226 strategies judged on 84 coins): the daily screen's picks are barely better than luck on
the unseen early history (12 % at a luck chance ≤ 10 % against 10 % for pure luck; 34 % profitable); CAKE Z-score 12h
and the owner's UMA Bollinger 2h lose there; 14 configurations are confirmed, most of them slow 12h trend rules on old
large coins (MACD 12h on BNB, ETH, TRX, ROSE; EMA cross 12h on BTC). Source `cross` of `prehistory.yml` runs each
confirmed configuration, frozen, on every other coin's early history: a rule that holds on many coins is far less
likely to be luck than one coin's find. Cross rows stay out of the main statistics and the multiplicity correction.

## 2026-12-06 — prehistory exam: the searches' picks on the coin's earlier Binance history (research only)

Owner: «Занимайся массовым поиском прибыльных алгоритмов, новых чемпионов». Every search sees only Bybit's last ~3.3
years; many coins traded on Binance years earlier, and no search has seen those candles. `prehistory.yml` takes every
configuration that passed the seven checks (daily screen, mass search), the demo's champions and the owner's demo
strategies, frozen, and runs them on that early history (`scripts/prehistory_data.py`: Binance futures 2h with funding,
spot for older months, only before the first Bybit candle, the symbol accepted only if it is the same asset as on
Bybit) against 1000 null versions of it (`screener/prehistory.js`; recheck.js's mirrored moves). Rules registered
before the first run in `research/prehistory/protocol.json`; on six random walks the yardstick gave p ≤ 0.1 in 7.8 %
of configurations (nominal 10 %). A first yardstick – random configurations of the same rule – was dropped: on a
random walk the screen's picks beat them for trading cheaply. Report: `research/prehistory/REPORT.md`. Nothing trades,
no server import, no redeploy.

## 2026-12-06 — mass search for strategies like the champions (research only)

Owner: «После того как всё устаканишь и перепроверишь, начинай массовые вычисление новых стратегий подобных нашим чемпионам по показателям надёжности и доходности». `deep-screen.yml` (manual): the daily universe screen's own search – the same 10 rules on 2h–12h, the same seven checks, the same target–decoy acceptance at a luck share ≤ 20 %, ranked by yearly return ÷ max drawdown × equity R² – with 3 000 parameter draws per rule and coin instead of 500 and 10 decoy copies instead of 3 (a steadier luck mark), on the same 225 coins in the same 12 shards; candles from the daily screen's cache (restore only), so the bot's relay is not used. No server import, nothing trades: `research/deep/best.json` and `research/deep/REPORT.md` (`scripts/deep_report.py`: the demo's champions in the bigger search, new coins at the level of the weakest champion, the rest). Next step for its candidates: the luck recheck with 200 null histories and the correction for every screened coin. Test: `tests/test_deep_report.py`.

## 2026-12-06 — demo roster pinned to the 05.12 exam; 1/N of the wallet at 2x recorded as the owner's rule

Owner: «б) Закрепить вчерашний состав: CAKE, MNT, ATH, ETHFI плюс твои UMA и FLOKI»; «Оставить 2x и правила о размере ордеров»; «Пусть всё так и будет работать, все надёжные стратегии нашей торговой демо компании пусть торгуют депозитом 1/количество торгующих стратегий умножить на 2 плечо». The daily universe screen of 06.12 (run 47613875305) left the luck mark only on MNT: the strategies' scores were unchanged (ATH 2.170 → 2.169), but the three decoy copies scored higher (≈ 345 → 427 survivors per copy) and the target–decoy cut moved; green-only admission follows the latest screen, so the demo fell from six coins to three (UMA, FLOKI, MNT). The same happened on 01.12 and reversed the next day. ChatGPT's commit (branch `codex/bybit-demo-roster-2026-12-06`, authorship kept) pins the admissions to `config/demo-approvals.json` – the 05.12 exam (run 47474968828): CAKE `uni-24e16294f2`, MNT `uni-eb93b51347`, ATH `uni-d41eea121d`, ETHFI `uni-66b4845786` – plus `OWNER_DEMO` (UMA, FLOKI); a new exam updates the evidence and the control room keeps each candidate's last pass (`pass_history`); a change of the admitted set is logged and recorded as an event. Invalid approvals stop the manifest build instead of trading something else. Sizing: the equal-margin mode already live since #75/#76 (1/N of the wallet per admitted strategy, 2x, no 8 % / 4 % stop-risk caps in this mode) is now the owner's recorded rule in `CLAUDE.md` and `PROJECT_STATUS.md`; real money keeps 1x, the limits and the daily loss limit. Tests: `tests/test_universe.py`, `tests/test_web.py`.

## 2026-12-06 — luck recheck: hand-picked coins are corrected for every screened coin

Owner: «проведи анализ почему … многие стратегии с галочками слетели … перепроверь всё». The luck recheck (200 null histories per coin) of the eight coins that had the «✓ прошла» mark this week (run 47634300695) reported seven of them "confirmed": the code counted only MEW/MNT/UMA as a targeted recheck, so any other hand-picked set got Benjamini–Hochberg over itself – over coins picked because they looked good. The protocol's targeted rule now applies to every subset: p × N ≤ 0.05 with N = the coins the universe screen searched (225); BH only when every desk coin is rechecked. Under it none of the eight is confirmed (best: MNT p ≈ 0.006 → × 225 > 1); the per-coin p-values are unchanged and shown. Amendment recorded in `research/recheck/protocol.json`. Research only, stricter, no `src/**` change, no redeploy. Tests: `tests/test_recheck.py` (eight picked coins at p = 2/201 are not confirmed; a recheck of every desk coin keeps BH).

## 2026-12-04 — Bybit Demo results panel

The results card shows booked P&L and unrealized P&L separately, closed-trade statistics from the experiment start, and individual backtests for the exact confirmed Demo assignments. Missing position data and strategies without a matching test are visible. The research roster, balance-based projections and extrapolated monthly income have been removed from the card.

## 2026-12-04 — equal-margin entries on Bybit Demo

The equal-margin Demo experiment sizes a new signal at one share of the current wallet collateral per admitted asset, with target leverage 2×. In this mode an entry confirmed for the current manifest no longer runs through the separate directional, total stop-risk and exploration caps for risk-sized accounts. The exchange-backed wallet check, one-position-per-pair rule, pause and protective stops still apply. The signal check reports an explicit portfolio refusal separately from a signal with no recorded entry.

## 2026-12-02 — one green winner per coin
Owner clarified that automatic admission must select exactly one best passed configuration per coin, not every green variant. Rank by existing desk_score (CAGR / DD × equity R²); other green variants remain in research reserve. A displaced strategy's open trade continues under its own rules. No changes to research gates, risk, leverage, stops or experiment history.

## 2026-12-02 — automatic green-only demo admission
Owner explicitly requests every strategy with the green «✓ прошла» mark to open demo trades automatically. In green-only desk mode, the manifest is built from the latest universe-screen configurations, not frozen desk picks; all supported green IDs on each coin are admitted, including outside the earlier top-100 focus, within the existing whitelist and exclusion limits. One open position per coin, exploration sizing, 1x, exchange stops and account limits are unchanged. Losing the mark stops new entries, while existing trades keep their own exits. The control room displays all green configurations and actual manifest admission; no experiment reset.

History of the system, newest first. `PROJECT_STATUS.md` holds only the current state.

## 2026-12-01 (owner: «Пусть все стратегии с этой галочкой сразу допускаются к торговле») — every checked strategy trades at once
The admission list (MNT only, later passers waiting for the owner) is gone: with `DEMO_PASSED_ONLY` every coin desk whose strategy passed every check of the latest universe screen («✓ прошла» in «Монеты», `beats_luck`) opens trades, the moment the screen marks it; a strategy that loses the mark stops opening new ones and ends its open trades on its own rules. «Монеты» lists the coins that trade now. «Классика» page: gold (PAXG) history starts Aug 2020.

## 2026-12-01 (owner: «Первый подопытный mnt») — only MNT opens trades
After the start over the admission list held the MNT and UMA desk strategies (both passed every check in the day's universe screen), so the whitelist was MNT + UMA. The owner named MNT alone: `Lifecycle.DEMO_FIRST` = MNT, the list is rebuilt once under rule `mnt-first` from the MNT desk's strategy (if it passes every check). Other passers wait for him (`config/demo_allow.json`).

## 2026-12-01 (owner) — start over: every demo trade closed, the record starts again, first subject MNT
Owner: «Закрой все демо сделки и позиции, обнови историю, начинаем всё заново от тех знаний что имеем. Первый подопытный mnt». `Lifecycle.start_over` (once per `RESTART` = 2026-12-01-mnt, called by the manager after the manifest): every open trade of the bot is closed at market – the desks', the TradFi lane's, any other – except execution tests; positions of other projects on the shared demo account are not the bot's and stay. A failed close is retried next cycle; when none is left, kv `system_since` = now and `perf.since()` counts the system's record from there (env SYSTEM_SINCE still wins). With `DEMO_PASSED_ONLY` the admission list starts with the desk strategies that passed every check (MNT's), so MNT is the only one that opens trades.

## 2026-12-01 (owner) — demo: only strategies that passed every check open trades
Owner: «Пусть пока что на демо будут торговать только прошедшие все проверки стратегии (как я вижу сейчас это только стратегия на mnt). Пока не будет ещё несколько других стратегий на других активах с такой же результативностью и маленькими просадками и стабильностью, не допускать их до демо». `LifecycleConfig.demo_passed_only` (env `DEMO_PASSED_ONLY`, default on): the manifest keeps only the coin desks whose strategy passed every check of the latest universe screen, the luck check against shuffled history included (`beats_luck`, «✓ прошла» in «Монеты»; today the MNT desk); every other desk and the TradFi lane take no new entries and end their open trades on their own rules (stage `closing`). Admission is the owner's: the list starts with what passed when the rule started (kv `demo_allow`; `config/demo_allow.json` adds ids he admits later); a strategy that passes later is shown as a candidate in «Монеты» and waits. The «no entry» red flag waits 7 days in this mode (one strategy, ~1 trade a week). «Монеты» shows which coins open trades now. Nothing from «Классика» goes to demo.

## 2026-12-01 (owner: «доработай мой проект, я даю все разрешения») — «Классика»: known rules on the longest history, plain units
The owner's StrategyQuant test (gold H1 since 2003: buy stop at the 200-hour high, stop 2×ATR(20), trailing 4×ATR(20), 0.5 % risk: 724 trades, +21 562 $ on 10 000, worst drop 17 %) showed what the project lacked: known rules, written down once, judged on decades of history – instead of mining thousands of variants on 1–3 years, where the luck checks (shuffled days keep a coin's drift, and the bar rises with every variant tried) reject even a real but modest trend edge. `classic/` + `classic-lab.yml` (daily 07:53 via `scripts/daily_labs.py`): eight rules (the owner's breakout stop order long / both sides, the bot-tradable close breakout, turtle 55/20 on 4h, golden cross 50/200, above the 200-day average, 30-day momentum, RSI(2) dips above the 200-day average), each with two neighbouring parameter sets, on the longest hourly history GitHub's runners can reach – Binance's public spot archive (BTC/ETH since 2017, PAXG = gold since 2019, eight more coins; Dukascopy answers the runners with HTTP 403, so no long stock or index history yet) – and Bybit perpetuals since listing (big coins, the champions' coins, meme coins), Bybit fees + slippage + average funding, 0.5 % risk at 2 ATR, 1x. Pass: profit after costs, profit in each quarter of the history, both neighbours in profit, worst drop ≤ 30 %; on random charts these checks pass ~4 pairs in 100 (tests/test_classic.py), which the report states. Control room: overview card and «Лаборатория» → «Классика» (% a year, worst drop, USDT on 10 000, buy & hold beside it, weekly equity curve, trades); `aitrader/classiclab.py`, `/api/classic`, `/api/classic/detail`, lab import key `classic`.

## 2026-12-01 (owner: «исправляй все баги») — defect fix: the engine's trail moves on closed candles in the bot too (PARITY ALARM)
Every strategy from the owner's engine (all experiment-2 desks, the champions, the autopilot) trades the engine's exits (`exit_mode` 1): ATR stop, R target, chandelier trail best − k·ATR. The engine moves that trail once per candle of the strategy's timeframe, from the best price of the CLOSED candles; the bot took Freqtrade's `max_rate` / `min_rate`, which also holds the candle in progress (a backtest applies the candle's high, then checks the same candle's low; live it follows every tick). Same entries, earlier exits: the HEALTH flag `PARITY ALARM` stood since 30.11 (5 of 8 and 3 of 6 autopilot replications: engine PF 1.6–2.7, bot 0.46–0.76 on the same coin and trade count). Diagnostic `parity-diag.yml` (OKX candles, primary coin, 2024-03-16 → 2026-12-01, gross price returns per trade): XRP MACD 12h engine PF 2.29 / +1.95 % a trade, bot 0.52 / −0.84 %, fixed bot 2.20 / +1.85 %; ETH EMA 2h 2.00 / 1.92 fixed (0.56 before); ETH MACD 12h 3.08 / 2.86 (0.94); XRP MACD 6h 2.54 / 2.69 (0.85); DOGE EMA 12h 2.84 / 3.03 (1.23); AAVE EMA 2h 2.29 / 1.64 (1.00). What is left: in Freqtrade's backtests a take profit touched only by a wick is taken a candle later (its callbacks see closed candles; live the bot sees every tick), so research backtests of strategies with a target stay a little below the engine; SOL rsi_revert 6h has the same exits but 56 of the engine's 86 entries (signals match bar for bar in the twin test – open). `riskcore.closed_best` + `PortfolioBase._closed_best` (remembered per trade; `AITRADER_LAB_TRAIL_TICK=1` restores the old trail for diagnostics). Stops only ever tighten, so open trades keep their current stops. Changes live exits (demo) and every Freqtrade backtest of these strategies (walk-forward, shadow forward, history charts).

## 2026-12-01 (owner: «исправляй все баги») — the daily labs start every day again
GitHub's cron for this repository ran hours late or not at all: the universe screen due 03:23 UTC started once in three days (30.11, 13:58), search3 due 00:37 never started on its own (its shadow forward from 01.12 had no day), the portfolio and intraday labs ran 11–13 h late, flow-lab's 09:17 slot never fired. research-lab, which chains itself every ~3 h by `workflow_dispatch`, now runs `scripts/daily_labs.py` at the start of every run: each daily lab (search3 00:37, universe screen 03:23, portfolio lab 05:17, intraday lab 06:41, flow lab 09:17 UTC) is dispatched once its latest slot has passed and no run of it started since, the portfolio and intraday labs only after the universe screen (and the portfolio lab) finished their own slot. Their `schedule:` triggers are removed so a late cron run can no longer start a lab twice. Workflows only: no deploy, the bot is untouched.

## 2026-12-01 (owner) — «Карта перевеса»: where the expected move beats the cost of a trade; research only
Owner: «я не верю что мы не можем найти из такого числа монет (особенно на больших активах с большим оборотом) выигрышную стратегию … дисбалансы и реальные моменты существуют, где шансы высокого мат ожидания растут». `screener/flowdata.js` gains one-minute output (`--m1 1`: trades → close / high / low / quote volume / taker-buy / large buy / large sell per minute; the book at each minute's end → spread and the best 10 / 50 levels); `screener/flowmap.js` measures, on the 20 most traded crypto perpetuals, the signed move 1–240 minutes after eight events (taker-flow burst, large trades, volume shock, liquidation-like move, book imbalance, thin book, OI jump, crowded funding), thresholds and direction from the first half, the second half out of sample, day-clustered t, against limit- and market-order costs; `flow-map.yml` (manual) → `research/flow/edgemap/`. `python -m flow top` also refreshes the demo's top-100 focus list. No `src/**` change, no redeploy. Test: a planted continuation is found out of sample.

## 2026-12-01 (owner) — demo on the top-100 (+ the four champions), the flow lab in the control room, liquidations recorded
Owner: «Давай отойдем от идеи торговать колоссальным количеством монет … оставим только топ 100 активов в которые будет входить и крипта и акции»; «все вычисления … должны были считать и стакан и объем»; every new part visible in the control room. **Top-100 focus** (`aitrader/flowlab.py`, `Lifecycle.focus`, `LifecycleConfig.focus_top`, env `FOCUS_TOP`): the coin desks and the TradFi lane take new entries only on the flow lab's universe (top 80 crypto + 20 TradFi by 30-day median turnover, sent by `flow-lab.yml`'s universe step) and on the four champions' coins (MNT, UMA, ARB, MEW – kept even outside the hundred); other pairs keep their open trades and exits, as a delisting does; a missing, short (< 50) or stale (> 14 days) list means no limit. Strategy rules, risk, stops, limits and 1x unchanged. **Liquidations** (`aitrader/liqrec.py`): Bybit keeps no history, so a daemon thread in the manager records the public `allLiquidation` stream for the top-100 (long / short liquidated quote and count per 15-minute bar, `liq:<day>` in the registry, flushed every minute, 400 days) for the lab (`/api/lab/liquidations`); it never trades and reconnects on errors; off: `LIQ_RECORDER=0`. **Control room:** «Обзор» card and «Лаборатория» → «Поток и стакан» (`static/flow.js`, `/api/flow`, `/api/flow/detail`): the run's progress, the top-100 and the focus state, the four champions with every condition (re-run, kept / dropped, separation t, limit-order execution), the weekly exam's 30 variants, the contribution of each information group, every configuration, the frozen forward picks; a variant's curve against its random base and its trades on the coin charts (`fl-` ids). Lab import keys `flow_status`, `flow`, `flow_champions`. This deploy restarts the bot once. Tests `tests/test_flowlab.py`, `tests/test_universe.py::test_top100_focus_limits_new_entries_and_keeps_the_champions`.

## 2026-12-01 (owner) — «Поток и стакан», stage 2: 428 configurations with volume / flow / book / OI, weekly rolling exam; research only
Owner: «давай не будем браковать стратегии которые не пережили огромные промежутки времени … будем отталкиваться от более свежих алгоритмов которые работают последний год, 3 месяца, месяц»; ChatGPT's notes he relayed (each feature's contribution, net expectancy, drawdown, old vs new on the same periods, no imitation of missing history). `screener/flow.js`: 12 new families (taker flow, absorption / exhaustion, volume climax, stop sweep, large trades, VWAP, book pressure, thin book, book wall, OI, funding) on 15m / 1h / 4h and the old 10 price rules bare and with one confirmation each (trend, volume, flow, large trades, book, OI) – 428 configurations in five nested information pools (price → + volume → + flow → + book → + OI and funding); trades on every top-100 asset with costs by liquidity; every Monday since 05.01.2026 the selection on trades closed before it (1 / 3 / 12 months; per asset or market-wide; t ≥ 1.5 / 2, > 0 at 1.5× costs, recent third ≥ 0, sum ÷ drawdown ≥ 1) trades the next unseen week under the bot's limits; random base (20 seeds) and cash; Holm over 30 variants; primary variant named before the run (`asset-90-G4`). `flow/report.py`: the contribution of each group, the old selection («Поиск v3» S0) on the same days, the frozen forward picks (`research/flow/forward/`), `research/flow/REPORT.md`, the control-room import. Protocol registered before the first exam run (`research/flow/protocol.json`, hash 85354e30bdc1). No `src/**` change, no redeploy; nothing trades. Tests `tests/test_flow.py` (window uses only closed trades, the exam end to end on a synthetic market).

## 2026-11-30 (owner) — «Поток и стакан», stage 1: top-100, Bybit's trade and order-book archives; research only
Owner: «Давай добавим индикаторов (реальных): стакан, объемы, всё что только можно … исправляй это немедленно и запускай глобальный пересчёт всего вообще заново (только не испорти ничего)»; his exception recorded in `CLAUDE.md`. Found: no search rule ever used volume, the taker side, large trades or the order book (the engine's OBV / MFI / VWAP were unused). **Here:** `flow/universe.py` (top 80 crypto + 20 TradFi by 30-day median turnover, through the relay; work units per asset-month; 20 shards, the five heaviest coins alone), `screener/flowdata.js` (trade archive → 15-minute bars with taker-buy volume and large trades; ob200 archive → the book rebuilt and sampled every minute → spread and depth in the best 10 / 50 / 200 levels), funding and hourly OI (`python -m flow funding`), `flow-lab.yml` (daily 09:17 UTC; the archives are read directly from the runners, incremental cache per shard). **The four champions first** (owner: «запустить проверку с новыми мозгами трейдера на первых 4 стратегиях чемпионах наших»): `screener/flowchamp.js` + `flow-champions.yml` – MNT MACD 2h, UMA Bollinger 4h, ARB EMA cross 4h, MEW RSI 2h on their coins, as they are and with one new entry condition each (volume vs normal, taker flow, large trades, book imbalance, OI rising, funding not crowded, ≥ 3 of 5), re-run and as a kept / dropped split of their own trades (Welch t), last year with the book and the year before, costs by liquidity; `screener/flowlib.js` holds the shared features (each uses only the bar's close and earlier). Docs `docs/FLOW.md`. No `src/**` change, no redeploy; nothing trades. Tests `tests/test_flow.py` (bars, book sampling, units, no look-ahead, the champions' check on a synthetic coin).

## 2026-11-30 (owner) — fix: positions closed by hand on Bybit are found, settled and kept out of every statistic
Owner: «Я же буквально недавно вручную закрыл 4 позиции по стратегии 1060, почему ты этого не увидел, это всё должно быть починено, моё ручное действие должно отличаться системой, не учитываться в статистику». **Defect:** Freqtrade only knows its own orders. His 4 closes on Bybit left 4 open trades in the bot (HEALTH kept `positions=20`, no log line): the coins stayed busy, the TradFi count (12) stayed full, the exchange stops could stay on the book, and the trades would have closed later at a price no strategy chose – and counted as strategy results. **Fix** (`aitrader/reconcile.py`): the bot re-reads its wallet from Bybit every 5 min and writes the positions to `positions.json` (`ftbase.PortfolioBase.bot_loop_start`, reading only); each manager cycle compares them with the open trades (filled, no order working, last fill ≥ 2 min before the snapshot); a position gone or smaller on two snapshots in a row → Freqtrade's own recovery `POST /trades/{id}/reload` books the order the bot did not place (`sold_on_exchange`), closes the trade at that price and cancels its exchange stop, so the coin and its slot are free at once (3 tries, 10 min apart, then the red flag `closed outside the bot, still open`). Such trades – and closes through the bot by hand (`force_exit`), and trades partly closed by hand – are stored as `manual-<strategy>`: out of the system result, the desks' per-coin record, the strategy's live record, readiness and the learner; the control room lists them apart («Результат системы»: «вне статистики: закрыто вручную N»; under «Закрытые сделки»: «Закрыты вручную — не входят ни в какую статистику»; on the coin chart «закрыта вручную — вне статистики»). A position bigger than the bot's trade (another project on the key) is only flagged. HEALTH: `outside=[manual N, pending N]`. Strategy entry/exit rules, risk, stops and what trades are unchanged.

## 2026-11-30 — «Поиск v3»: the grid skips what the universe can never trade; 14 grid jobs at once
`screener/grid.js` starts each coin's backtests one bar before the first bar its point-in-time universe allows (≥ 180 days old, ≥ $2M a day) and skips a coin that is never allowed – no entry is possible before that bar, so the trades are the same (checked bit for bit on the synthetic market: every day's P&L and entry count identical). `search3.yml` runs the grid as 14 jobs at once (the 16th and 15th used to wait for the first ones), research-lab keeps its 4 runners. The registered protocol is unchanged (same hash); no `src/**` change, no redeploy.

## 2026-11-30 (owner) — «Поиск v3»: the selection exam, the market-wide grid, calibration, shadow forward; research only
Owner: «Насколько хорошо сейчас происходит поиск стратегий и отбор лучших … давай подумаем над ещё 1 патчем по более крутому поиску стратегий, не ломая то что уже есть»; plan reviewed twice with ChatGPT (project doc `claude/PATCH_SEARCH_V3.md`), go: «Делай весь патч и сразу деплой»; his exception to "no new genes" recorded in `CLAUDE.md`. Measured: 17.8 M backtests a day use ~1/5 of the free runners; ⅔ of the seven-check passers are luck level and the median pick has 38 trades – the limit is power, not computation. **Step 0** (`search3/data.py`): 2h candles + funding of every crypto perpetual from launch (closed included), 16 shards, data inventory per date. **Stage 1, selection exam** (`screener/exam.js`, `search3/exam.py`): the universe screen's `swingTask` replayed every 21 days over ~1.5 years on histories cut at each date (26 dates, last 3 sealed); S0 = today's best-per-coin pick, S3 = best pooled t of the 50 best passers; bases: a random passer per coin (100 runs) and cash; the bot's portfolio limits, costs by liquidity bucket, Newey–West t, block bootstrap, Holm. **Stage 2, market-wide grid** (`screener/grid.js`, `screener/s3lib.js`, `search3/grid.py`): 2 000 registered configurations (10 rules × 4 TF × masks/filters/regimes × exits × window scales + a stand-alone trend entry), each on every coin, point-in-time universe (≥ 180 days, ≥ $2M a day), 200 null worlds (one sign per 2h timestamp for all coins), gates G1–G7 (G7 = the winner on history before 2023-08-01, untouched by any search), choices written before the sealed 120 days. **Calibration:** price shift after every executable signal of EMA 12/26 4h in null worlds, 0 / 20 / 50 bp net, 20 / 250 / 20 worlds, power of the whole gate chain. **Forward:** from 01.12.2026 every 21-day date's picks frozen in `research/search3/forward/`, verdict 23.02.2027 (Holm over S0, S3, grid winner). Protocol registered before any run (`research/search3/protocol.json`, hash-locked). `search3.yml` daily 00:37 UTC. Control room: «Лаборатория» → «Поиск v3» and an overview card (`aitrader/search3lab.py`, `static/search3.js`, `/api/search3`, `/api/search3/detail`; trades on the coin charts with `s3-` ids). `screen.js`: `swingTask` / `fixedTask` accept in-memory histories (`job.series`), its workers ignore search3's workers – the universe screen itself is unchanged. Nothing trades differently; this deploy restarts the bot once. Tests: `tests/test_search3.py` (protocol lock, 2 000 unique configurations, windows, JS = Python portfolio, mark-to-market, null world, no look-ahead, planted edge earned, Newey–West / Holm / clusters, exam merge, grid gates, control room); end-to-end on a synthetic market.

## 2026-11-30 (owner) — luck recheck of every coin desk with null markets; the event lab's first real run
Owner: «Конечно сделать перепроверку, и вообще убедись, чтобы все стратегии проходили эти проверки». **First real run of the event lab (29.11, 733 coins, 2 years of 1h):** nothing confirmed – the real search's best t 1.81 against the null markets' 95th percentile 2.37 (it beats 73 % of them); hourly residual reversal had no variant with a net profit after costs even on the search period; funding-extreme and price × OI were positive on validation and in the sealed period but weak (t 0.3–0.7). The planted-edge calibration (+10…30 bp gross) found 10 %: on real noise an edge smaller than the costs cannot be seen, the next calibration plants larger edges. **Recheck** (`screener/recheck.js`, `intraday/recheck.py`, `luck-recheck.yml`, protocol registered before any run in `research/recheck/protocol.json`): per coin the universe screen's whole swing search (same draws) on the real history and on up to 200 null histories of the same coin (each 2h candle mirrored around the coin's average move at random: same sizes and drift, no predictability), p-value of the real best score, ×223 for the three coins picked among 223 (MEW, MNT, UMA), Benjamini–Hochberg at q 0.10 over all coins. `screen.js` workers ignore the recheck's own workers; nothing else changes. Report: `research/recheck/REPORT.md`. Research only, no redeploy. **Amended before any completed run:** the first attempt showed that a fresh search with other random parameter draws finds nothing on MEW that passes the seven checks, although the 29.11 screen found MACD 4h there – the find depends on the draws. So the statistic is now the trading configurations' own score on the real history (`screen.fixedTask`: stability, neighbours, last 3 months, Monte Carlo), or a fresh search's best if higher; the null side stays the whole search on each null history. The all-coins report collided on push with the targeted one (same files): a dispatch with `merge_run=<run id>` now only rebuilds the report from that run's results, and the commit rebases with `-X theirs`.

## 2026-11-29 (owner) — control room: the event lab, every variant and its trades on the charts
Owner: «Почему я не вижу вообще результаты лаборатории, лучшие её варианты и возможность посмотреть всё подробно … Интерфейс и возможность легко проверять всё, что происходит». The lab's results only reached the repo (`research/intraday/REPORT.md`). Now `intraday-lab.yml` sends its progress (listing, each shard's download, lab start) and, when done, the whole report (`--import`) to the server (`aitrader/eventlab.py`, `lab.apply_import`: kv `event_lab_status`, `event_lab`, one `evt:<variant>` per detailed variant). Control room («Обзор» card and the top of «Лаборатория», `static/eventlab.js`): data loading and the latest report, the luck threshold and the calibration, each hypothesis with its chosen variant, search / validation / ×1.5 costs / sealed figures and the six checks; every variant (504) filterable and sortable; a click opens the variant – figures per period, the curve of all its trades with the validation and sealed spans, every coin (raw and shrunk estimate), the last 3 000 trades; a click on a coin or a trade opens the coin's candle chart with the variant's trades (`/api/chart/trades` serves `ev-` variants). API `/api/eventlab`, `/api/eventlab/variant`. Read-only: nothing trades differently; this deploy restarts the bot once.

## 2026-11-29 (owner) — «Отбор v2», stage 2: market-wide event lab, research only
Owner: «Мне нужен супер надежный алгоритм, пусть на весь рынок байбит будут находится хотя бы от 1 до 3 сделок в день … но надёжных. Сделай патч». One rule on every coin, only rare strong signals; hypotheses from ChatGPT's deep research, registered before any real-data run (`research/intraday/hypotheses.json`): hourly residual reversal and its continuation branch, premium extreme, funding extreme after the turn, price × OI. `intraday/panel.py` (all coins on one hour grid, liquidity bucket known the day before, null markets by one random sign per hour for all coins), `intraday/events.py` (signal on the close, entry next open, stop first, lock per coin, costs by bucket, funding), `intraday/stats.py` (day-clustered t, Hansen SPA with stationary bootstrap and Politis–White block length, Deflated Sharpe, empirical Bayes), `intraday/lab.py` (search, 200 null markets, planted-edge power, gates G1–G6, sealed period opened after `choices.json`). Calibration on synthetic markets: no edge → nothing confirmed; +17 bp planted → confirmed; +6 bp → not. Two corrections found in calibration, before any real-data run: SPA needs B = 2000 (B = 400 rejected 8 % at 5 %), and the Deflated Sharpe benchmark uses the null markets' trials (with a zero mean it failed a clear planted edge). `intraday-lab.yml` runs the lab after the data and commits `research/intraday/REPORT.md`. No `src/**` change, no redeploy; nothing trades.

## 2026-11-29 (owner) — «Отбор v2», stage 1: search filters = the bot's genes, intraday data, research only
Owner: «патч, который поможет трейдинг-компании найти такие супер надёжные прибыльные стратегии … значительно усилив отбор стратегий, больше информации, больше инструментов … система является активно торгующей внутридневной торговлей»; and «учитываются ли в переборе разные комбинации индикаторов одновременно, допустим добавлять к стратегии заходы только по трендам». Plan, reviewed twice with ChatGPT: project doc `claude/PATCH_SELECTION_V2.md`, design `docs/INTRADAY.md`; his exception to "no new genes" recorded in `CLAUDE.md`. Found: the universe screen tries 10 bare rules on 2h–12h (median 1 trade a month), only 3 have any trend filter, `screen.to_params` pins the bot's `htf_trend` / `vol_regime` to 0, 292 coins younger than 900 days are never screened, the search sees only the coin's own candles. **Here:** `screener/combo.js` wraps an engine rule with entry filters (the engine itself unchanged) – the bot's genes (higher-timeframe trend, volatility regime, session, no weekend, event guard, side) bar for bar (`tests/test_combo.py`: 5 rules × 14 filter sets on 1h and 4h), plus lab-only ADX regime and BTC regime flagged `needs_bot`; `intraday/` + `intraday-lab.yml` (daily 06:41 UTC, 8 shards through the EU relay): every crypto USDT perpetual Trading ≥ 180 days plus closed contracts, ~2 years of 1h, 15m for the 150 most traded, 1h premium index, 4h OI, funding, BTC/ETH as context. Nothing trades differently: no `src/**` change, no redeploy, the universe screen and experiment 2 untouched. Next: calibration on synthetic data with a planted edge, then the pooled intraday search.

## 2026-11-29 (owner) — Cameron event lab: Ross Cameron's published rules as H9–H11, research only
Owner: «Выполни план … проверка принципов Росса Камерона на Bybit» (project doc `claude/prompts/ROSS_CAMERON_PLAN.md`); his exception to "no new families" recorded in `CLAUDE.md`. **Research** (`docs/ROSS_CAMERON.md`): his five pillars, setups (micro pullback, bull flag / first pullback, high-of-day breakout), entry / stop / 2:1 target / half off, cushion and daily limits, each with a source; mechanical vs discretionary; claimed vs checked (broker statements; FTC v. Warrior Trading 2022: simulator 74 % of accounts lost, "vast majority" of customers lost, $3M redress; day-trader base rates 97 % / < 1 %); survivorship. **Translation and registration before any computation** (`research/cameron/hypotheses/h9–h11.json`): a gapper = +10 % in 24 h on ≥ 5× the coin's usual 24 h turnover (hourly closes, one event per coin per 24 h, closed contracts included); 2 hours of 1-minute trading after detection (1 h warm-up for patterns), flat at the end; H9 micro pullback 1 m, H10 bull flag 5 m, H11 high-of-day break after a 5-minute base; stop at the pullback / base low (0.25–5 %), ½ at 2R, stop → entry, trail on candle lows; taker 0.055 %, slippage 3/6/12/25 bp by liquidity bucket, funding; criteria from the plan (≥ 300 history trades, mean R > 0 with daily t and Newey–West t ≥ 2.5, above both null models, sealed year 29.11.2025–28.11.2026 in plus). **Lab** (`cameron/`, outside `src/**`): hourly candles of every perpetual and one 1-minute request per event through the EU relay (throttled 4/s ≈ 3 % of Bybit's per-IP limit, budget, incremental cache), one exit engine for setups, fade and the random-entry null (drawn over every event window, not only traded ones – those would carry a later breakout's future), R after costs, results by year and liquidity, slippage × 2 stress, a sizing illustration (0.1–10 % per trade), the sealed year only with `--open-sealed` on a healthy download, then frozen; a changed spec → `spec_changed`. `cameron-lab.yml`: manual, refuses 03:00–06:30 UTC, `estimate` → `data` → `report` (commits `research/cameron/`); stock perpetuals as `--universe stock`, few data, no verdict. CI lints `cameron` and mounts it in the Freqtrade image. Nothing trades, no deploy or restart. Tests: `tests/test_cameron.py` (exits on hand-computed bars, each setup, no look-ahead for H9–H11, funding, events, null model, sealed-year protocol, criteria in the specs); calibration on synthetic noise: all three negative by their costs and level with random entry.
## 2026-11-29 (owner) — every strategy's backtest: the whole record, every trade, the equity curve
Owner: "proper charts and trade histories of every strategy on the backtest, I asked many times". Before: the chart's "history" was the lab's Freqtrade year, 40 strategies per lab run (the research runs are often cancelled), so on 29.11 only 44 of 164 desks had one (119 universe desks none, JUP and PAXG failed on the research blacklist, the TradFi lane was never backtested), drawn as faint hollow markers, with no trade list and no curve; and it was a different run from the figures in «Монеты» (the screen's engine over ~3 years). **Engine history** (`screener/history.js`, `.github/workflows/desk-history.yml`, after every universe screen and on demand): every universe configuration – the screen's list of best per coin and every one a desk trades (`lab.engine_book`, also those a later screen dropped) – re-run by the owner's engine exactly as the screen judged it (rule, parameters, exits, fees, slippage, funding, 100 % of capital, 1x) over its whole record up to the last closed candle, per universe-screen shard on its candle cache; every trade and the equity curve → the server (`engine_history` index + `eh:<id>` per configuration, `chart.store_engine_history`). **Freqtrade year** (`shadow.history`) now only for strategies without an engine record (the walk-forward desks) and for the TradFi lane (its own download call, every instrument its own trades). **Control room:** under the coin chart (any row in «Монеты», «Сделки», the chooser's new «Бэктест» button, the strategy base) `static/backtest.js` shows the figures (trades a month, PF, hit rate, return and a year, drawdown of the curve, average/best/worst trade, longs/shorts, the coin over the period), the record split into *seen by the search* / *the screen's 3-month check* / *after the screen (out of sample)*, the equity curve with its drawdown, and every trade in a sortable, filterable table (CSV export); a click on a trade shows it on the chart. The chart draws backtest trades as clearly as demo trades (filled markers, the holding period shaded in the result's colour), the check and screen dates as lines, and has 12h candles. «Монеты» gets a TradFi table (stocks, ETFs, metals, oil: strategy, backtest year, demo). API `/api/backtest?sid=&pair=`. Nothing that trades changes. Tests: `tests/test_backtest_history.py` (the engine's trades add up to its return; plan keeps dropped desk configurations; merge; storage, segments, Freqtrade fallback; history book; engine book; import; TradFi rows), `test_backtest_endpoint_and_page_scripts`; pages checked in headless Chrome on seeded data (no console errors).
## 2026-11-29 (owner) — global patch, stage 1: portfolio lab in the shadow + desk diagnostic
Owner: "a plan for a new global patch from these conclusions; it must strengthen the project and not break the concepts that already work". Plan: project doc `claude/PATCH_2026-11-29.md`; stage 1 here, `docs/PORTFOLIO.md`. Why: in the 29.11 universe screen 569 configurations passed the seven checks against 414 per shuffled-history copy (about ¾ luck-level), and the decoys keep each coin's drift, so a desk living on drift passes them. **Desk diagnostic** (`screener/diagnose.js`, read-only): every desk of `research/universe/best.json` re-run on its own candles and split into coin drift × average position and timing, longs vs shorts, median turnover → `research/portfolio/diagnostics.json`. **Portfolio lab** (`portfolio/`, outside `src/**`): daily panel of every Bybit USDT perpetual (closed contracts where Bybit serves them) with funding; one weights → P&L engine (10 bp per unit traded, funding, relative 25 % no-trade band, 10 % volatility target, never above 1x); four pre-registered hypotheses with provenance (`research/portfolio/hypotheses/`): H1p TSMOM portfolio 7/30/90, H4 cross-sectional momentum 7/14/28 market-neutral, H5 funding carry market-neutral, H8 long BTC / short altcoins. Registration once (history + the sealed year, never recomputed; H1p and H8 sealed = replication), then an append-only forward record from 30.11; verdict rules as forward v2, stop at the 99 % drawdown of the registration history. `portfolio-lab.yml` runs daily (05:17 UTC) and commits `research/portfolio/`. Nothing trades, nothing reaches the live server, no deploy or restart (no `src/**`, `ft/**`, `config/**`); `screen.js` only exports `settings`. CI lints `portfolio` and mounts it in the Freqtrade image. Tests: `tests/test_portfolio.py` (hand-computed engine days, 1x, no look-ahead for every construction, dollar neutrality, point-in-time universe, registration once + append-only + spec lock, partial-download days, funding day alignment, drift/timing split).
## 2026-11-29 (owner) — interface: the company as a whole; coin table with PF, return, luck check, search
Owner: "a small panel with the average PF, return and drawdowns of the strategies that trade, together as a company – trades per month and so on: the averages I can supposedly count on". **«Компания в целом — чего ждать и что есть»** (overview and «Монеты», `perf.company`, `/api/overview` → `company`): what history promises for today's strategies at the bot's sizing (0.1 % risk per trade, a loss = the full stop): trades a month, PF (median and mean), hit rate and R per trade, return a month (USDT and %) and a year, a year's drawdown (Monte Carlo of the company's trades, median and bad year); the same for the strategies that beat luck; and the demo's facts in the same columns. The note says plainly that history overstates (the best of ~1.5 M variants, seen with hindsight; most coins' best is not better than chance) and that the real drawdown is larger (trades are correlated). **Coin table:** PF, yearly return, hit rate and drawdown on history, trades a month on the coin, the luck check (✓ passed / not better than chance / previous base), demo; search and filters (all, in a position, passed the check, with demo trades); the header counts coins, passed checks, positions and demo trades. Interface only: nothing that trades changes. Test: `test_company_panel_promise_of_history_next_to_the_demo`; pages checked in headless Chrome (no console errors).
## 2026-11-29 (owner) — every asset its best profitable strategy; the luck comparison is information only
Owner, after the first screen left 3 coins: "on every asset the best of all strategies selected for that asset, if it is profitable". The universe merge no longer drops coins whose best configuration does not beat the shuffled-history decoys: every profitable configuration that passed the seven checks competes on its coin by stability × return (`desk_score`), the decoy comparison is shown per configuration (`luck`, `beats_luck`). A coin the screen found nothing on keeps its best profitable walk-forward strategy (the experiment-1 record: ≥ 3 trades on the coin, profit, drawdown < 30 %). Experiment 2's open coins are filled again under the new rule (`DESK_RULE`); the three desks set at 11:58 stay. `universe-remerge.yml` re-merges a finished screen without screening again. Tests: `test_every_profitable_seven_check_configuration_competes_luck_is_information_only`, `test_a_coin_without_a_screen_find_keeps_its_best_walk_forward_strategy`.
## 2026-11-29 (owner) — the system's result counts from the experiment's start
Owner: "the first 8 winning trades in a row – that is the start". `SYSTEM_SINCE` is 23.11 15:57 UTC (right after the flat start), not 19:31; out are only the previous stage, execution tests and the two trades the defect fixed in PR #33 made (28 BTC −3.0, 36 DOT −6.5: a guest entering on its own exit candle; `perf.DEFECT_TRADES`). Result 23.11 16:00 → 29.11: 26 closed trades, −16.2 USDT, 17 winners (65 %), PF 0.96; peak +286.8 after the first 8 winners in a row, then a 315 USDT drawdown.
## 2026-11-29 (first universe screen) — only 3 coins beat luck on their own; check 7 back on
First run (46253256041): 223 coins screened, 569 configurations passed all seven checks, but the shuffled-history decoys passed 414 per copy → 6 accepted (luck share ≤ 20 %) on 3 coins (MEW macd 4h, MNT macd 2h, UMA bb_revert 4h); experiment 2 started with these 3 desks. A coin's own "stable" configuration is, for almost every coin, indistinguishable from luck (as the per-coin screener found on 21.11). A second run with check 7 as in the lab's autopilot (the shard's other coins, score bonus; decoys get the same check) accepted 0: the decoys gain the bonus as much as the real configurations. Back to own coin only. The 3 desks stay (frozen); later daily screens fill coins only where a configuration beats the decoys. No gate is relaxed.
## 2026-11-29 (after the deploy) — TradFi lane capped at 60 instruments
The first universe listing found 223 crypto coins with ≥ 900 days of history (292 younger, not screened) and 320 TradFi perpetuals. All 320 on the trend rule would have put ≈ 540 pairs on the bot (≈ 5 GB of memory). The lane now follows at most `TRADFI_MAX` (60): the fixed two, then US stocks/ETFs and commodities (exact NYSE / Globex calendars), then Asian stocks, oldest listings first. Test: `test_tradfi_lane_follows_at_most_tradfi_max_instruments_us_first`.
## 2026-11-29 (owner) — experiment 2: every Bybit asset, on each coin only its best strategy by stability × return
Owner: "extend trading to all Bybit assets that trade on demo (crypto and stocks); give each coin only its best strategy regardless of trades per month – by stability and return alone; remove every bug". **Week 1 (23.11 16:00 → 29.11):** 28 closed desk trades, −25.6 USDT (≈ −0.05 % of capital), 61 % winners, PF 0.95; exit signals +420.6, exchange stops −446.2 (≈ 1 R each; ACE −66.9 = 1.3 R on a thin book); the frequency mix put 19 of 30 desks on "active" strategies after the owner's manual choices. **Universe screen** (`research/universe.py`, `.github/workflows/universe-screen.yml`, daily 03:23 UTC): every USDT linear perpetual Bybit lists (instruments-info through the EU relay) – crypto with ≥ 900 days since listing in 12 parallel shards, the owner's Strategy Lab autopilot on 2h–12h with the seven checks and 3 decoy copies (`screen.js --raw 1 --coins 0`: own coin only, raw survivors and decoy scores), the target–decoy acceptance (≤ 20 % luck share) once over all shards, then per coin the accepted configurations ranked by **yearly return ÷ max drawdown × equity R²** (`desk_score`; trade frequency not used) → server import `universe_screen` + `research/universe/`. **Desks, experiment 2** (`DESK_EPOCH` 2, `DESK_SOURCE=universe`, `desks.assign_best`): every coin with an accepted strategy (≤ `MAX_WHITELIST` 220), its single best; no frequency buckets, no near-best swaps, no guests (`DESK_ALL_COINS` off); frozen per epoch, open coins filled by later screens; the owner may still pick any accepted configuration of a coin; a desk strategy is the engine's rule with exactly its exits (`screen.to_params`, exit_mode 1, ids `uni-…`). Experiment 1 keeps trading until the first screen arrives; epoch 2 does not close open trades (`DESK_START_FLAT` off): they end on their own rules. **TradFi:** every TradFi perpetual Bybit lists (US/Asian stocks, ETFs, metals, oil; `marketRegion`/`underlyingTicker`) is stored (`tradfi_instruments.json`, read by manager and bot) and trades the pre-registered, unfitted trend rule `tf-trend-4h-30d` (`demo_all_tradfi`, gold keeps `xau-macd-12h`): Bybit's stock history (since April 2026) is far too short for the seven checks, so no stock-specific "best" can be chosen honestly yet. Sessions: NYSE (US), HKEX/SSE/KRX weekday hours (holidays not modelled), Globex for metals/energy. **Limits for ~250 coins** (account limits unchanged: 8 % open risk, 4 % per side, 1x, exchange stops, kill-switch): max open trades 40 → 80, same side 25 → 40, exploration 30 / 3.5 % → 80 / 7.5 %, TradFi 2 / 0.5 % → 12 / 1.2 %, pairlist 60 → 400. **Fixes:** (1) SIGCHECK counted signals of a strategy from before it traded the coin – the bot's candles are analysed with today's strategies, so each of the owner's ≈ 60 desk changes (24–28.11) produced "missed" signals: the 17 that kept `signals not acted on` red for 5 days were all such artefacts; now counted only from the strategy's start on that coin, over the last 24 h. (2) Demo-host guard (`demoguard`, idea from ChatGPT's unmerged branch `codex/verified-demo-research`): every signed Bybit request must go to api-demo; anything else is refused before it leaves the process. (3) The TradFi execution-test test was a time bomb (recorded the wall clock instead of the caller's): failed on main since 26.11. (4) Chart history for the lab capped at 40 strategies per run (missing first). (5) **The system's result** (owner: "remove the extra trades, draw the correct return curve – some trades were before the fixes, some from other projects on the demo account"): the control room's capital curve was the account balance – the whole demo account, moved by other projects on the same key (the 2x SOL position of 23.11), manual orders and their funding. Now `aitrader.perf`: only the system's own trades (`live_trades`, never execution tests or the monthly core, ids in kv `perf_exclude`), since the clean start `SYSTEM_SINCE` = 23.11 19:31 UTC (every fix of that evening live), cumulative realised P&L at each close plus the open trades now; the KPI «Результат системы» and the chart «Доходность системы»; the account balance stays as «Демо-счёт целиком» with that caveat; «Сделки» lists the system's trades (`/api/trades?all=1`: everything). Clean result 23.11 19:31 → 29.11: 17 trades, −318.4 USDT, 8 winners, PF 0.31, avg +17.9 / −51.3 USDT (+0.33 R / −1.06 R), max drawdown 330 USDT; hidden: the 11 trades of 16:00–19:30 on the old code (+292.7, of which +254 one batch of 8 simultaneous RSI shorts, 6 of them guests). (6) **Funding in the screen:** the losers' review found ACE −66.9 = a 1 R stop plus −16.9 USDT of funding in 11 h (a short on a squeezed coin); the Strategy Lab engine ran with funding off. The universe screen now downloads each coin's funding history (`PAIR__funding.json`) and the engine charges it (decoys keep the cost of their bars' times). Tests: `tests/test_universe.py` (12), `tests/test_perf.py`.
## 2026-11-23 (night, owner: "strictly the strategy's entry and exit, no exceptions") — no repeated signal after a restart; shock guard and execution-test trades off
Audit of every path that opens or closes a trade against the owner's rule. **(1) Defect: a restart repeated signals the previous process had acted on.** The late-higher-candle catch-up (`_htf_catch_up`) remembers acted-on signals in memory only, so after a restart a 1h–12h signal of the last 30 minutes looked "late" and fired again (logs: after the deploys at 18:23, 18:27 and 18:37 UTC the 18:00 signals of 9 coins fired again; no harm only because the coins still held those trades and DOT's own exit blocked it). A trade closed in those minutes could have been re-entered on its old signal – an entry its backtest never makes. Now the catch-up acts only on a higher candle whose due bot candle this process itself analysed (the first analysed bot candle per coin is remembered); everything else is unchanged. **(2) Market-shock guard off** (`AIBase.MARKET_SHOCK_GUARD = False`): live only and part of no tested strategy, it moved stops to break-even when BTC moved 2.5 % in an hour. **(3) Execution-test trades off** (`EXEC_TEST` default 0; `EXEC_TEST=1` in Railway turns the weekly crypto / TradFi order tests back on): they were forced trades outside every strategy. Not changed, by design: one trade per coin (Freqtrade) – a strategy's signal on a coin held by another strategy, or taken by a higher-priority strategy on the same candle, is skipped (journal: `pair_busy` / `same_candle`); the account limits and the kill-switch can refuse an entry; gold entries wait for the gold session. Tests: `test_late_higher_timeframe_candle_is_still_acted_on_once_live` (restart case, fails on the previous code), `test_take_profit_waits_at_target_side_risk_cap_and_market_shock_guard` (guard off by default).
## 2026-11-23 (evening) — interface touch-ups after the owner's first look
On the live page the guests under each coin read as a long line of text: now a compact tag per guest (its code and, once it traded there, its demo result; method and per-coin figures on hover). The chart's wheel / pinch zoom keeps the right edge when the newest candle is on screen (as TradingView), so zooming in no longer pushes the latest candles and trades off the chart. Nothing here changes trading.
## 2026-11-23 (evening, owner) — interface: figures on one coin, nothing that blurs the picture, candle charts with demo and history trades everywhere
Owner: "write trades per month on ONE coin, not on all of them – it blurs my eyes; remove every unneeded blur, only the essentials; proper charts with candles and trades everywhere, on history too". **Per coin only:** «Монеты» shows for each coin its strategy and the guests trading it (`desks_api.overview` → `guests`, each with trades and profit per month on that coin from the walk-forward `pair_stats`), the demo record on that coin; the columns over all coins (coins traded, trades / P&L on all coins, PF on all coins in the chooser, frequency-type pill) are gone. The strategy base (`/explorer`) shows trades per month on one coin (`research.per_month_coin`: the desk coin's frozen figure, otherwise the walk-forward trades ÷ months ÷ coins tested – #1058 read «19,7 в месяц», summed over 10 coins; on one coin it is ≈ 2) and a per-coin table in each strategy (`detail.coins`). **Less noise:** «Обзор» keeps the status, three figures (capital, the experiment's result, positions), the capital curve and open positions; «Мир сейчас» and «Цели компании» are gone, «Как работает компания» (with the forward test) and the journal moved to «Лаборатория»; the coin table has no inner scroll box and one line of explanation; «Кто торгует» lost stage and risk columns (the same for every strategy). **One candle chart** (`static/chart.js`, `web/chart.py`) on every coin row, position, closed trade and strategy: Bybit candles of the coin (public market data, any timeframe 15m…1d, scrolled back as far as the history goes, cached), the demo trades (filled markers, entry → exit) and each strategy's trades on history (hollow markers, dashed), filters by strategy and kind, wheel / pinch zoom, drag, a tip on every trade; it replaces the explorer's chart, which drew from the bot's own candles (404 since 22.11, fixed the same evening in the candles-API fix) and only demo trades. **History trades:** the lab's forward-test job also backtests every strategy trading on demo – frozen parameters, its desk coin and its proven coins – over the last 365 days (`shadow.history`, plan `state.history` = `lab.history_book`: missing, older than 7 days or other parameters/coins), exported as `history-results.json` and stored per strategy (`kv history_trades`, `chart.store_history`). Labelled on the chart as an illustration (part of that year was seen when the strategy was searched); the evidence stays the walk-forward and the forward test. Nothing here changes trading. Tests: `tests/test_chart.py` (7); pages checked in headless Chrome against the real routes with seeded data (no console errors).
## 2026-11-23 (evening, owner) — fix: live trades follow each strategy's tested rules (guest entries, exits, order crossing, risk of pending entries, candle API)
Defects that distorted trades, found on the BTC short of 23.11 17:12–17:15 UTC (−3.02 USDT, exit 3 min after the fill; owner: "fix every such flaw"). **(1) A guest entered on a candle its own backtest skips.** Freqtrade (backtest and live) never enters on a candle that also carries the same side's exit or the opposite entry, but live it checks the dataframe's exit columns, and with no open trade those were the coin owner's: the guest `b20261121-44933681420-rsi_r-13` (RSI reversion 1h, exit RSI ≤ 60 just below the entry 62.7) shorted BTC on an hourly candle that already carried its own exit. Now each strategy's entries obey that rule with its own columns (`AIBase._own_entry_rule`), and live without an open trade no exit column is written (nothing to exit; it could only veto a guest with the owner's exit). Backtests are unchanged (single strategy: Freqtrade applies the same rule). **(2) …and left on the next 15m candle** on that same hourly candle's exit (its 1h backtest would judge the exit on the next hourly candle). Follows from (1); in addition, live with an open trade, other strategies' entry flags are no longer written, because Freqtrade lets an exit signal through only without an entry flag on that side – a veto the trade's backtest never had. **(3) "Maker first, cross after 3 min / 90 s" never crossed.** `adjust_entry_price/adjust_exit_price` run only when a new bot candle arrives (Freqtrade `replace_order`) – up to 15 min, after the 12-min unfilled timeout: the BTC entry rested 12 min, was cancelled and re-entered 0.53 % lower. Now `check_entry_timeout/check_exit_timeout` cancel an unfilled order once its maker wait is over and Freqtrade re-places it in the same loop across the spread (`custom_entry_price/custom_exit_price`, a one-time mark per coin); a partly filled order keeps resting. **(4) Pending entries counted at the −30 % guard stop** in the account caps (one pending entry ≈ 0.6 % instead of ≈ 0.1 %; a few at the top of the hour could block every other entry on that side at the 4 % side cap): an entry with nothing filled, or a position before its own stop is set, counts at its strategy's sized risk (`_trade_risk`, never below nominal; unknown strategy → the guard stays). The limits themselves are unchanged. HEALTH no longer flags such an entry as "no exchange stop" nor counts it in `risk` (amount 0 = no position). **(5) Bot candles API** (`FtClient.pair_candles`) called `/api/v1//api/v1/pair_candles` (404) since 22.11: the hourly SIGCHECK, the correlation input (`hourly_returns`, used by the TradFi BTC-correlation scale – it fell back to the default) and post-mortems got no candles; fixed. Tests: `test_a_guest_enters_only_where_its_own_backtest_would`, `test_an_open_trade_is_never_vetoed_by_another_strategys_entry`, `test_maker_wait_is_over_after_3_min_and_the_new_order_crosses`, `test_a_pending_entry_counts_at_its_sized_risk_not_at_the_guard_stop`, `test_the_bot_client_asks_for_candles_at_the_right_address`, `test_an_entry_with_nothing_filled_is_no_position_even_without_order_details` (all fail on the previous code).
## 2026-11-23 (evening, owner) — desk strategies also trade their proven coins; a check that no signal is left unacted on
Owner: "a strategy makes far more than one trade a month; I expect active entries without stalls". The base shows trades per month across all ~10 coins a strategy was tested on; on its one desk coin that is about a tenth (0.4–2.5 a month), so 30 desks made ≈ 1 entry a day by history. Now (`desk_all_coins`, default on) every desk strategy also trades, as a guest, each other coin where it proved itself on history (≥ 3 out-of-sample trades and a profit there; frozen with the desk as `coin_scores`); the desk owner goes first on its own coin (`Sleeve.lead`, used by `Manifest.sleeves_for/owner_of`), at most `desk_max_per_coin` = 6 strategies per coin (best score there first), whitelist ≤ 45 coins. Statistics stay per (strategy, coin). On the lab's results in the repo: 36 coins, ~150 (strategy, coin) pairs, ≈ 5 entries a day by history instead of 1. **Signal check** (`observe.signal_check/run_signal_check`, hourly in the manager): every entry signal on the bot's own analysed 15m candles (Freqtrade `/pair_candles`) since the experiment start is matched with the entries made – taken, coin busy, or missed; an hourly `SIGCHECK` log line and the red flag `signals not acted on N` (≥ 3). The control room's «Монеты» shows how many coins each strategy trades and its record on all of them. Tests: `test_desk_strategies_also_trade_their_proven_coins_and_go_first_on_their_own`, `test_signal_check_finds_signals_the_bot_never_acted_on`.
## 2026-11-23 (evening, owner) — one strategy base with codes, coin desks in the control room, sorting everywhere
Owner: "fix the interface on every page; let me choose any strategies from the list of best, not just a lever for 2; convenient sorting in every list; one normal strategy base, each strategy with its own name (a numeric code) and title (its method)". **Codes:** every strategy gets a short numeric code in creation order (1001, 1002, …; kv `strategy_codes`, never changes) and a method (`RSI: возврат к среднему · 2h`); `/api/names` labels every id that can appear on a page (research strategies, TradFi lane, the former core). **One base** (`/explorer`, «База стратегий»): every strategy in one table – code, method, status (`Торгует: BTC` / `В базе` / `Отсеяна` / `Снята`), coins, research (trades, per month, PF, drawdown), forward and demo; a filter instead of four separate lists; the drawer and its link (`/explorer#<id>`) show the code. **Control room → «Монеты»** (replaces the strategy cards; the autopilot summary moved to «Лаборатория»): each coin, its strategy (code, method, frequency type), history (trades and profit per month, drawdown), demo record of this experiment only, the position now; «Выбрать» opens the coin's list of best tested strategies (`/api/desks/options`, best first by profit per month on the coin with the drawdown discount) – any of them can be ticked, several or none (`POST /api/desks/set`, `Lifecycle.set_desk`: the owner's choice is kept, automatic filling never overrides it; a strategy on several coins is one sleeve with those coins); «+ Добавить монету» lists every coin with qualifying strategies. Overview KPI shows the experiment's result from its start (all-time below). Positions, «Кто торгует», closed trades and the log show codes instead of internal ids. **Sorting:** `static/ui.js` makes every table on both pages sortable by clicking a header (numbers, text, ∞, empty last) and keeps the order across the periodic re-renders. The 3D office (`/hq`) is the owner's own and was not changed. Tests: `test_web.py::test_coin_desks_api_lists_best_and_takes_the_owners_choice`, `test_explorer.py::test_one_base_every_strategy_has_a_code_and_a_method`, `test_desks.py::test_owner_picks_any_strategies_from_the_coins_list_of_best`; pages checked in headless Chrome against a mock API (no JS errors, sorting).
## 2026-11-23 (evening, owner) — the desk experiment starts flat: positions of the previous stage closed
Owner: "close those positions and accept that the previous stage of the project failed; everything starts anew with the logic I just described". Once per desk experiment (`DESK_EPOCH`) the manager closes at market every open trade that is not a current desk's own (strategy, coin) – on 23.11 the four monthly-core shorts (ADA, BCH, AVAX, TRX) and the bb_revert short on DOT, which also blocked four desk coins (one trade per coin). TradFi lane positions and execution tests are left alone; a failed close is retried next cycle (`Lifecycle.flatten_for_experiment`, kv `desk_flat_epoch`). `desks.picks()` prepares desks that hold the owner's own choice of strategies. Test: `test_a_new_experiment_starts_flat_once`.
## 2026-11-23 (evening) — a late higher-timeframe candle no longer loses its signal (live only)
A 1h–12h strategy on the 15m bot fires on the first 15m candle that closes with its higher candle. The bot analyses each 15m candle once; if the higher candle reached the bot a moment after that analysis, the next analysis found the signal one row back and it was never acted on – and the signal journal, which looks at the last row only, never saw it either. Now (`ftbase._htf_catch_up`, live and dry-run only) the newest higher candle's signal still fires on the last row within 2 bot candles after its close, once per strategy, coin and candle; a signal the bot already acted on is never repeated and older ones are not chased. Backtests and the research path are unchanged. Found while checking why 23 of the 24 exploration slots journalled no signal in a day. Test: `test_late_higher_timeframe_candle_is_still_acted_on_once_live` (on time, late, once only, too late).
## 2026-11-23 (evening, owner's order "чини и деплой") — demo = coin desks: one best strategy per coin, frozen; monthly core off; no-entry alarm
**Why.** From 21.11 18:00 UTC to 23.11 15:00 UTC (≈ 46 h) the demo made 7 entries: 5 by the monthly TSMOM core (all shorts), 1 by an exploration strategy, 1 gold execution test; two shorts were stopped out on the 23.11 rally. The core cannot go long on a bounce after weeks of falling prices and holds for weeks; the 24 exploration slots (queue, lanes, rotation, up to 4 strategies per coin) made one entry. That is not what the owner designed: "top 25–30 coins, on each coin the strategy that is best on that coin, active and rarer precise ones side by side, then real statistics per coin after ~3 weeks – one experiment". **Desks** (`aitrader/desks.py`, `Lifecycle.ensure_desks/desk_sleeves`, `DEMO_MODE=desks`, default): pool = strategies that passed the research tests (validated/exploratory, autopilot, owner's, `fw-`; never rejected, near-misses or placeholders); best on a coin = the strategy's own walk-forward out-of-sample profit per month on that coin (`pair_stats`, ≥ 3 trades there) × (1 − its OOS max drawdown / 30 %); trades per month on the coin give a bucket (active / medium / rare by terciles) and among the near-best (≥ ½ of the best score) the least-filled bucket wins; a strategy runs one coin only; up to `DESK_COINS` = 30 coins in liquidity order (lab universe), then any coin with evidence. The assignment is frozen in kv `desks` (params and sides snapshot): no promotion, retirement, queue or rotation (`evaluate` only updates live metrics); open coins are filled on a later lab import; `DESK_EPOCH` starts a new experiment. The sleeve id is the strategy id, so its live record is the coin's record and the explorer works as before. Dry run on the lab's results in the repo: 30 coins, 30 different strategies, 11 active / 10 medium / 9 rare, OOS drawdowns 2–16 %, ≈ 30 trades a month in total by history (0.4–2.5 per coin). Risk 0.1 % per trade; `max_explore_trades` 24 → 30 and `max_explore_risk` 3 % → 3.5 % so all 30 desks can be in a trade (account limits 8 % / 4 % per side, 1x, exchange stops, kill-switch unchanged). **Core off on demo** (`DEMO_CORE`, default off): the TSMOM configurations stay the forward book's benchmark and H1; open core trades end on their own rules (`closing`). **Alarm:** `HEALTH` adds `entries_24h=N (L/S) desks=[…]` and the red flag `no entry > 6h`; an hourly `SIGNALS` line shows the signal journal (signals of 7 days, taken, why not). The lane mode stays available (`DEMO_MODE=lanes`). Tests: `tests/test_desks.py`; the earlier lane/core tests run in lane mode (conftest).
## 2026-11-23 (deployed 13:03 UTC, owner's OK) — TradFi lane: gold and the S&P 500 on Bybit Demo
Owner's request (a ChatGPT recommendation, reviewed). Instruments: `XAU/USDT:USDT` (gold) and `SPY/USDT:USDT` (S&P 500 via the SPDR ETF perpetual) – **not** `SPXUSDT`, which on Bybit is the SPX6900 memecoin. Three pre-registered strategies on 4h candles, nothing optimised: Trend Following (`tf-trend-4h-30d`, exactly the TSMOM benchmark rule), Gold Regime (`tf-gold-regime-4h`, new family `gold_regime`) and Momentum Rotation gold ↔ S&P 500 (`tf-rotation-4h-60d`, new family `tradfi_rotation`, long only). The new families are outside `FAMILIES`, so the lab's search, bandit, screener and explorers are unchanged. The lane is an independent set of sleeves in the same manifest and bot (outside the crypto slots and whitelist cap; crypto strategies never get these pairs; the crypto research universe excludes them), at exploration risk × a BTC-correlation scale (≤ 1). Entries only while the underlying market is open (NYSE hours with 2025–2027 holidays/early closes, gold Globex hours); exits and exchange stops 24/7. Every account limit applies unchanged; the lane adds stricter ones (≤ 2 positions, ≤ 0.5 % at stops) and a circuit breaker for orders/stops Bybit refuses. Availability is read from the bot's whitelist (10 min on the pairlist before "unavailable", two misses before a tradable instrument is dropped, daily re-probe); a TradFi execution test (entry → exchange stop → exit) runs once the lane is confirmed. A trade keeps its own plan after a restart or with the lane off (`closing`). Forward book as hypothesis TF1 only with `TRADFI_FORWARD_BOOK=1` (default off: a failed forward test would mark the v3 recording `partial`); the lab downloads TradFi candles apart from the benchmark/H1. A walk-forward on Bybit candles is not possible yet (≈ 6–8 months of history against the 120-day warm-up + training + test quarters). Switch: `TRADFI_ENABLED=0`. `HEALTH` adds `tradfi=[…]`. Doc: `docs/TRADFI.md`. Tests: `tests/test_tradfi.py` (44). Adding strategies during the observation period is the owner's explicit decision; the merge restarts the bot and needs his OK. **Gold on demo (owner, same day: "XAUUSDT with the best strategy by stability + return"):** the Strategy Lab autopilot ran on ~3.3 years of PAXG (Bybit's XAUUSDT is too short) in the branch workflow `tradfi-gold-screen`: 663 329 backtests, 62 passed the seven checks, decoys 8.4 per copy, 23 also significant on unseen data. Traded: `xau-macd-12h` (MACD 11/56/10 + zero line, 12h, stop 1.5×ATR, TP 4R, trail 3×ATR) – the highest score among the significant ones; gold trades on demo only with it (`demo_pairs`), the pre-registered strategies keep gold as hypotheses and trade SPY. After the deploy: both contracts on the bot's whitelist (Bybit Demo lists them), TradFi execution test passed on gold (entry 0.016 XAU at 3627.81 → exchange stop 3613.02 → exit), self-test 6/6, `HEALTH … tradfi=[SPY ok, XAU ok open] flags=none`.
## 2026-11-23 — docs: DECISIONS amended before the first v3 record; H7 (Elliott waves) frozen v1.0
`docs/DECISIONS.md` records the round-2 rules agreed with ChatGPT before the first stored v3 record: ledger checks at common checkpoints and late publication (§3), the `partial` recording status (§3), eligibility computed from the current V3_START (§4), composition and coverage by daily book snapshots (§5, §6), Holm across the three confirmatory claims A, B and H1 at each look (§7), and the limit of the calibration (§8). `docs/H7_ELLIOTT.md`: the Elliott-wave event study, pre-registered as v1.0 (S0 of the analogues, executability on the actual entry, an explicit fill and gap model, MDE for two dependent groups, σ from placebo trades without the signals' outcomes). Code for H6/H7 only after the 03.01.2027 window and with the owner's OK. Documentation only.
## 2026-11-23 (ChatGPT review, round 2) — forward v3: a return to the book never changes a past day of Q1
The schedule kept only the first and last time a strategy was in the book served to the lab and treated everything between as scheduled. The lab re-tests every entry from its freeze, so a strategy that left the book and returned a week later had the days in between published and, by the old rule, counted in line A: the composition of past days changed after the fact (DECISIONS §5). Now the server keeps an immutable daily snapshot: per strategy the UTC days it was served on, and the days on which any book was served. A strategy is scheduled for day d when it was in the book on d and on d+1 (both books keep promising strategies by sets from results up to d−2; a day without any lab run keeps the previous day's book). `forward3.composition` gives the scheduled Q1 members of a day; values published outside the schedule are a diagnostic (`q1_off_schedule_days`) and never enter line A. Coverage uses the same days; for a strategy that never left the book nothing changes. Eligibility for the primary sample is now computed from the freeze and the current `V3_START` (stored flags follow it), so a moved start date cannot leave early strategies in the sample. DECISIONS §4–§6 amended. Tests: `test_a_return_to_the_book_never_changes_a_past_day_of_q1`, `test_a_day_without_any_lab_run_keeps_the_previous_book`, `test_moving_v3_start_moves_every_stored_eligibility_flag`.
## 2026-11-23 (ChatGPT review, round 2) — forward v3: a refilled gap is neither counted twice nor a repeating revision
A day without a full candle set is `missing` and the next valid day carries both days' change as a `jump`. If a later run had the missing day's candles (e.g. after the lab's candle cache was rebuilt), the ledger published that day late while the jump kept its value, so the missing day's change was counted twice, and every later run counted the jump day as a revision. Found with a test before any v3 record existed. Now a later run is checked against published days at common checkpoints (days valid in both): the same total split differently is not a revision, a different total is (counted, the published value kept). A missing day is published late only while no later day is published; otherwise it stays missing and is listed as `refilled`. New days are appended only after the last published valid day, which the run must also have (`anchor_missing` otherwise). DECISIONS §3 amended. Tests: `test_a_refilled_gap_is_neither_counted_twice_nor_a_repeating_revision` (import → refill → two more imports: cumulative value exact, `missing`/`jump` kept, 0 revisions), `test_a_real_divergence_behind_a_refilled_gap_is_still_a_revision`, `test_a_run_that_lost_the_anchor_day_appends_nothing`.
## 2026-11-23 (ChatGPT review, round 2) — forward v3: a partial import is visible and never looks healthy
The v3 recording status said `ok` when some results of an import carried a stored v3 record and others had failed: a v3 record the lab could not build was only a count in `/api/forward`, and a forward test that failed as a whole (`ok=False`) was not seen by the v3 status at all. During weeks without the owner, a strategy whose record kept failing would only have shown up later as lower coverage. Now the status is `ok` (every result that should carry a record did), `partial` (some failed; `last_partial` moves, `last_ok` does not) or `error`; failed forward tests count. Red flag `v3 partial F/N` for the last import, `v3 > 24h` when no import was fully successful for a day; the `HEALTH` line adds `failed F/N`. Monitoring only. Tests: `tests/test_forward_v3.py::test_a_partial_import_is_flagged_and_never_counts_as_fully_ok`.
## 2026-11-23 (audit A2) — a working limit entry is not a position without an exchange stop
The `HEALTH` check flagged a trade without a stop order on the exchange 180 s after `open_date`. A maker entry can wait up to 12 minutes (`unfilledtimeout`), and Freqtrade places the exchange stop once the entry has filled, so a slow fill could raise a false red flag (and a false push to the owner during his absence). Now a trade whose entry order is still working with nothing filled is not counted until 15 minutes (then it is reported as stuck), and the 180-s grace runs from the fill (`open_fill_date`, else the entry order's fill time, else `open_date` as before). Monitoring only. Any filled amount is a position: a partially filled entry is checked from its first fill (ChatGPT's review of 23.11). Tests: `tests/test_health.py::test_a_working_limit_entry_is_not_a_position_without_stop`, `::test_a_partially_filled_entry_without_stop_is_never_hidden`.
## 2026-11-23 — forward v3 recording: record now, judge later (audit F1 with ChatGPT)
The v2 forward test books closed trades on their close day and drops trades still open at the data end, which tilts every comparison against trend strategies (the benchmark, H1); its top quartile is re-ranked over the whole population at every import, so a new high-score strategy rewrites past Q1 results; and the book keeps "promising" strategies by results that include the day being decided. The rules of v3 are fixed in `docs/DECISIONS.md` before any decision-relevant result (HEALTH 22.11 20:45 UTC: too_early, 2.2 days, benchmark 0 trades). From this deploy the system **records** what v3 needs; the v3 verdict is computed later from these records, and nothing shows v3 returns until then. The v2 verdict and everything shown today are unchanged.
- Lab (`research/marks.py`, `shadow.py`): each frozen strategy's value per **complete UTC day**, from the first full day after its freeze: an open position at its liquidation value (move since entry, minus entry costs, minus the cost of leaving now: exit fee and 5 bp), a closed trade at its realised result, so funding (only its total is known) lands on the close day and is reported as `unallocated`, never spread backwards; a close on a day without candles is realised on the next valid day. A force-exit at the data end is never a realised result. A trade opened after the freeze on its partial day enters at its liquidation value at that day's close. A day without every candle of every pair is `missing` (not 0), and so is every day of a trade that cannot be valued; the next valid day is a `jump`. Each result carries `format: 3`, `exchange`, `code_sha` (the workflow now passes `GITHUB_SHA`) and the Freqtrade version; a failure to build v3 is sent as an error, never dropped.
- Server (`forward3.py`): an append-only ledger per strategy — a published day never changes; a run that disagrees is counted as a revision. Q1 membership is decided once at the freeze from the scores of every eligible experiment frozen in the 30 days before (75th percentile; fewer than 40: `burn_in`). The book served to the lab is recorded as the coverage denominator. v3 diagnostics (records, Q1 members, coverage, missing days, jumps, revisions; no returns) are in `/api/forward` → `v3` and in the `HEALTH` line. The recording has its own status: `last_ok` moves only when a v3 record was stored (a fresh v2 import proves nothing about v3); red flags `v3 error` (the last attempt failed in the lab or on the server) and `v3 > 24h`.
Research side only: no trading decision reads any of it. Changes after ChatGPT's review of the published branch (23.11): closes on missing days carried, freeze-day positions valued at the boundary, unvaluable trades make days missing, the recording status, the source rule by format. Tests: `tests/test_forward_v3.py` (liquidation value long/short at 1x and 3x, sum equals `real_pnl`; a published day does not change when an open trade closes later; only complete days from the first full day; a freeze-day position enters at its boundary value; a close on a missing day is realised on the next valid day; an unvaluable trade makes its days missing; a stalled or failing v3 recording is a red flag while v2 arrives; a gap is missing and the next day a jump; funding on the close day; force-exit never realised; the shadow record carries v3 and its provenance; revisions kept out; a missing day may be published late; Q1 decided once from earlier freezes; burn-in; a new high-score strategy does not rewrite Q1 history; a strategy leaving the book keeps its days; a failed re-test stays in the coverage denominator; v3 leaves the v2 verdict unchanged).
## 2026-11-23 — the book keeps promising strategies by the set of two days before (condition 1)
`forward.book` kept forward-promising strategies (p_pos ≥ 0.8, ≥ 10 trades) by the leaderboard of the last import, which includes the current day. A strategy that did badly on day D could be dropped before any run covered day D completely, so whether day D was observed depended on day D's own result. The promising set is now recorded per day and the book uses the one from two days earlier, so retention on any day uses only information from before that day. Until such a record exists (the first two days after this deploy) the current set is used, which is why the primary v3 sample starts on 25.11 (`forward3.V3_START`). Which strategies get re-tested changes slightly; nothing that trades. Test: `test_the_book_keeps_promising_strategies_by_the_set_from_two_days_ago`.
## 2026-11-23 — forward evidence is Bybit data only; a stalled forward test is a red flag
When the Bybit relay is unavailable, `lab-prep` switches a whole run to OKX candles and the forward test follows the plan. Its results did not say which exchange they came from, and the newest result of a strategy replaces the previous one, so a fallback run would have replaced Bybit forward records with OKX prices. This has not happened (every lab import since 20.11 was on Bybit; ChatGPT confirmed run 45048047056 used the relay): it is a guard, not a fix of a distorted record. Results on another exchange's data are ignored (they never replace a record, `tested_until` does not move) and counted as `ignored_other_source`. The rule follows the result format, not a date: a format-3 result without `exchange` is of unknown source and ignored; older results (the lab code before this deploy carries neither) are accepted by the explicit migration rule and counted as `legacy_source`. `last_accepted` records when Bybit forward evidence last arrived, and the red flag `forward > 24h` fires when it is older, even while lab imports look fresh (a failed shadow job used to be invisible). Tests: `tests/test_forward_v3.py` (an OKX run never replaces Bybit evidence; the source rule follows the result format; a stalled forward is a red flag).
## 2026-11-22 (late) — `docs/DECISIONS.md`: forward-test rules v3 fixed before the data
The rules agreed by the owner, Claude and ChatGPT after the F1/F2 review, committed before the code that records v3 is deployed and before any decision-relevant forward result: the measurement (liquidation value per complete UTC day, funding when known, missing days, append-only ledger), Q1 decided once at the freeze, the equal-weight shadow portfolio with weights from information before each day, coverage ≥ 95 %, fixed looks at 90 and 180 valid days with α 0.01 + 0.04 and calibrated critical values (no positive verdict before the calibration), `negative_read`/`not_working` as operational verdicts, the research-vs-benchmark line as its own paired test, the separate H1 line, and the calendar (primary sample from 25.11.2026, owner's decision to deploy before his absence). v2 stays visible as a diagnostic. Documentation only.
## 2026-11-22 (audit F2) — every hypothesis says which data it has already seen
Re-reading the history that chose a configuration never makes that history clean. TSMOM became the benchmark and the core because it was the only family not losing on the lab's out-of-sample windows (the last 360 days before each run), so PLAN B4's one-off read of a "sealed last 12 months" would confirm what H1 was selected on. The H1 legs, the benchmark and the owner's systems now carry a `provenance` block: how the configuration was chosen, which periods it has seen (from–to) and the rule that its clean evidence is the forward test from its freeze only; an earlier period can reject, never confirm (as `clean_oos`). Documentation only: the importers ignore the block, no id is re-frozen and the demo core is unchanged. Nothing under `src/**` changes, so merging does not redeploy the bot. Tests: `tests/test_provenance.py` (every hypothesis, benchmark and owner file declares it; the imported records and the core are unchanged).
## 2026-11-22 (audit) — account caps count a new entry at its sized risk
`confirm_trade_entry` added a new trade at its sleeve's nominal risk, but `custom_stake_amount` sizes it up to 1.5× by conviction and may round a small stake up to the exchange minimum (another ≤ 1.5×). Near the 8 % / 4 % / 3 % caps one entry could pass them by up to ~0.1–0.2 % of equity. The new entry now counts at the larger of its nominal risk and its sized risk (order amount × stop distance), so the caps only get stricter. Open trades are unaffected. Tests: `tests/test_audit_risk.py`.
## 2026-11-22 (audit) — forward verdict counts observed days, not calendar age
A strategy leaves the forward book (no more re-tests) 60 days after its freeze. Its forward record used to be deleted at that moment, so the 90-day rule could never be reached. Keeping the records (now 120 days after the freeze) is not enough on its own: `forward_days` was the calendar age of the oldest freeze, so at day 90 a cohort that had been observed for only 60 days would get a final "works"/"not working". Now every result carries `tested_until` (the lab stamps its test time; the server falls back to the import time). The rule counts *observed* days: the time covered by at least one top-quartile strategy under test. The calendar age is reported apart as `calendar_days` and decides nothing. The daily series weighs equally the strategies under test that day: a strategy no longer tested or not yet frozen is not a zero. The benchmark is compared on the same observed days only. What is tested is the continuous research process, each strategy over its 60-day book life, not a fixed cohort over 90 days. Re-testing is unchanged (60 days, ≤ 160 strategies), so there is no extra lab load. Tests in `tests/test_forward.py`: observation stops at day 60 while the calendar says 90 (no final verdict, with and without the stamp); a continuous process reaches 90 observed days; no dilution by stale records; benchmark on the same days; lab runs every 3 days through `apply`.
## 2026-11-22 (audit) — a missing alpha over BTC no longer passes validation
The `market_alpha` gate (OOS profit must not be just the BTC move) was skipped when the alpha could not be measured. BTC candles were downloaded only for `rel_strength`; for every other family the gate depended on whether a BTC file at the base timeframe happened to be in the cache and covered the OOS window. A data gap therefore passed as a successful alpha test, and a short book in a falling market could validate. Now BTC is downloaded with every experiment at its own timeframe, the split reads that file, and a missing alpha fails the gate (exploration is unaffected: it never needed alpha). This only makes a research gate stricter; nothing changes in live trading or for open positions. Tests: `tests/test_audit_alpha.py`; four older tests that relied on the skip now carry a measured alpha.
## 2026-11-22 (audit) — the Bybit keys reach the trading bot only
The supervisor read `BYBIT_API_KEY` / `BYBIT_API_SECRET` but left them in its environment, and every child (the public web server, the manager, research workers, the self-test) was started with a copy of it. No endpoint exposed them, but the internet-facing process held exchange keys it never uses. The supervisor now removes them from its environment and passes them only to Freqtrade (`FREQTRADE__EXCHANGE__KEY/SECRET`, also on its restarts). Trading is unchanged. The OIDC lab endpoints were checked as well: RS256 against GitHub's keys, audience `aitrader-lab`, issuer, `exp`/`iat` required, this repository, `refs/heads/main` only, and no `pull_request_target` workflow; nothing to change. Tests: `tests/test_audit_secrets.py`.

## 2026-11-22 (evening) — demo always in the market: TSMOM core, active/precise lanes, no daily stop on demo
These are the owner's decisions; they change what trades on demo, not the evidence. The forward book still judges every configuration separately.

**Why.** No entry signal from 21.11 18:00 UTC on (~20 h). All of the last 10 entries were shorts of trend strategies; after the market turned up they had nothing to enter. No limit blocked anything: the daily loss limit, the kill-switch and portfolio refusals never fired.

**Demo core.**
- The pre-registered TSMOM set on 4h, 15 coins, always in the manifest at exploration risk:
  - `core-tsmom-4h-30d` (the benchmark's configuration);
  - `core-tsmom-4h-12d` and `core-tsmom-4h-84d` (the H1 legs).
- No strategy row, so no rotation or retirement. It goes first on a shared coin; its coins are kept on the whitelist; delisted coins are still excluded.
- It is in a position whenever a coin's momentum is beyond ±0.5 σ.

**Exploration lane split by trading frequency.**
- Half the slots go to active strategies (15m/1h, frequent trades), half to precise ones (2h–12h, rare trades).
- A candidate competes only within its lane. A lane below its share may take the slot of a sleeve from a lane above its share that has not earned its place (≥ 10 trades, PF ≥ 1.1).
- Until now autopilot rules let the slow 2h–12h finds displace everything else.

**Daily loss limit off on demo** (`daily_loss_limit` 0, env `DAILY_LOSS_LIMIT`). It must be on again before real money (PLAN stage D). The 25 % kill-switch stays as protection against a runaway defect.

## 2026-11-22 (evening) — janitor, H1 in the shadow, 3D office off auto-deploy
**Janitor: everything that grows now has an owner.** Owner's rule: the system must stay autonomous and delete its own garbage.
- **Hourly:**
  - rotated Freqtrade logs (keep 2);
  - temp files older than 24 h;
  - half-written atomic files older than 1 h;
  - in remote research mode, leftovers of research that once ran on the server (jobs, downloaded candles, Freqtrade result folders older than 2 days; the folders themselves stay);
  - the registry WAL is folded back.
- **Daily:** events older than 30 days (7 when the disk is < 20 % free). Below 10 % free, also the charts of candidates no live strategy shows; verdicts and parameters stay.
- **Lab:** keeps 14 days of batch files in the repository. Older ones stay in git history and in the live registry; in the tree they only slowed the server's start-up import and grew the image.
- **Reporting:** an hourly `DISK` log line: folders, largest files, registry main/WAL/free, table sizes, the container's own disk and `/tmp`, and what the janitor freed so far.

**H1 in the shadow** (`research/hypotheses/`, pre-registered):
- legs: TSMOM 12 and 84 days on 4h; the 30-day leg is the benchmark. Same construction, nothing optimised, same 15 coins.
- Forward book only: frozen at first import, never a strategy, never traded, never promoted.
- Reported apart from the research verdict as `forward.hypotheses.H1`, with H1 vs the benchmark, and as a row in the control room.
- 7/90 days as first planned fall outside the family's 4h limits (72–504 bars).

**3D office off auto-deploy:**
- `railway.json` no longer redeploys (and restarts the bot) for `src/aitrader/web/static/hq*`; such changes go live with the next approved deploy. On 22.11 two 3D deploys restarted trading.
- `CLAUDE.md` gives every Claude session the observation-period rules.

## 2026-11-22 — final patch before 2–3 weeks of observation (reviewed with ChatGPT)
Every trade now follows the strategy that opened it, and re-used out-of-sample data can no longer count as independent evidence.

**Execution: changes live behaviour only towards each trade's own rules**
- A trade whose strategy was rotated out (`closing`) or lost the coin now gets that strategy's own exit signal and ATR. The bot no longer evaluates another strategy's exit signal for it, which caused the `User denied exit` loop on XRP.
- A tagged trade never borrows another strategy's stop, target or holding time. `sleeve_for_trade` used to fall back to the coin's current owner. Each trade now stores a snapshot of its plan (strategy, parameters, timeframe, entry ATR) in Freqtrade's per-trade custom data, so the plan survives restarts.
- A higher-timeframe trade without its own candles yet leaves its stop where it is. Before, it used the bot's 15m ATR, and Freqtrade never widens a stop again. The candles of such trades are now requested as informative pairs.
- Manager:
  - at start it no longer overwrites an existing manifest with a trade-less one;
  - while the bot API is unreachable it neither rewrites the manifest nor makes kill-switch, daily-limit or rotation decisions.
  - Before, both cases dropped the `closing` strategies for at least one 120-second cycle.
- Affected: open trades of rotated-out strategies (e.g. XRP trade 13 on 21–22.11). Their closed results stay attributed to the strategy that opened them.

**Evidence: gates only stricter, research side**
- `clean_oos` is False for refinements and revalidations, so they can reject but never validate. Refinements passed 38 of 79 (48 %), fresh searches 26 of 305 (9 %). All 12 best scores were refinements or screener finds.
- Parity is now judged on the primary coin:
  - the bot's trade count against the engine's trade rate over the same time, and PF on the same coin;
  - other coins are reported apart, as transfer rather than parity.
  - First 3-year run (45005077485): signals matched on all 15 configurations (0.92–1.10×); 5 of 15 show a money gap on their own coin; the added coins made −244 on 1 944 trades.
  - The old pooled check had reported 11 of 15 as "broken". The control-room alarm now names what differs.
- Research pairs are ranked on regime scores measured before the walk-forward test windows (`scanner` `pre_oos`). The last 60 days lie inside the last test window.

**Observation**
- Disk:
  - usage history, MB/day and days to full;
  - hourly breakdown by folder, largest files and the registry's main/WAL/free pages;
  - table sizes and a `wal_checkpoint(TRUNCATE)` every 6 h.
  - The disk grew ~145 MB/day on 21–22.11 and the source was not measured.
- A `HEALTH` line next to `STATUS` every 5 min:
  - positions, positions without an exchange stop, risk at stops;
  - lab import age, disk and its forecast, forward-test summary;
  - red flags.
- `PROJECT_STATUS.md` cut to the current state; history moved here.

Tests: `tests/test_trade_plan.py` (scenarios 1–4: own exits, foreign exits never, restart keeps the plan, API down keeps the manifest), `tests/test_evidence_reuse.py` (5–6: re-used OOS never validates, like-for-like parity, pairs from before the test windows), `tests/test_health.py`.

## Until 2026-11-22 (moved from PROJECT_STATUS.md)
### Original brief vs. implementation
| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | Monitor markets, find opportunities | ✅ | Lab scans **Bybit** USDT perps (via the EU relay; OKX fallback) with VolumePairList and scores trend vs. mean-reversion per pair. The server receives the universe and the scores |
| 2 | Research, **develop**, test, optimise multiple strategies | ✅ | **6 families**: EMA trend, Bollinger mean reversion, Donchian, squeeze, **time-series momentum (vol-scaled)** and **funding-rate crowding reversal**, plus structural genes. A UCB bandit, learnings (A/B) and refinements of promising strategies choose the next experiment |
| 3 | Entries, SL, TP, sizing and exits optimised together | ✅ | ATR stop, R-multiple TP, trailing, time exit and conviction-weighted risk sizing in one parameter vector |
| 4 | Realistic validation, costs, OOS, overfitting control | ✅ | Walk-forward OOS, fees + slippage + funding, 2× cost stress, ±10% parameter perturbation, Monte Carlo and WFE gates. **Deflated Sharpe counts every trial of the last 90 days** (`research/ledger.json`), so continuous searching cannot inflate significance |
| 5 | Execute and manage trades on Bybit Demo, controlled experiments | ✅ verified | Execution test passed: entry → **exchange stop-loss** → exit. Exploration sleeves trade at 0.1% risk |
| 6 | Analyse, learn, promote only after independent validation | ✅ code / ⏳ trades | Learner (pair exclusion, MFE, time exits, side asymmetry, gate failures) with A/B pruning; every rule needs statistical evidence (see "Evidence discipline"). Lifecycle: exploration → incubation → forward demo evidence → production. Revalidation every 14 days runs in the lab; a failed one retires the strategy |
| 7 | Web terminal | ✅ live | **Control room** (primary, desktop + phone): capital curve, positions with protection state, forward-test verdict, 4 live lab runners, results with fold squares, bandit, gates, lifecycle, goals, readiness, log, learnings, closed trades. **3D HQ v3** at `/hq`: real data on every screen (live 1h candles with entry/stop/target, live GitHub hyperopt epochs, fold results, gates, bandit, market map, goals). Company mission board, stand-up meetings built from real numbers, GitHub-lab cloud with data beam, expressive characters. Rendered headlessly on every UI change (`hq-preview` workflow, screenshots in `docs/preview/`, fails on JS errors) |
| — | Cloud, independent of your PC | ✅ / ⚠️ | Railway **trial** credit runs out in about 15 days. Hobby is needed for indefinite operation |
| — | GitHub + PROJECT_STATUS | ✅ | CI green with the real Freqtrade image; 113 tests |

### Best strategies first + the owner's systems (2026-11-21, 22:00; owner: "команда не нашла мои стабильные EMA-системы, торгуют не лучшие")
**Finding.** The company *did* find such systems: the last screener run evaluated ~1.1 M variants; 84 configurations on 2h–12h passed all seven autopilot checks, 36 beat the decoys (10 EMA cross, 17 MACD; 3-year PF 1.4–8). But until 2026-11-21 17:14 UTC the bot's walk-forward replicated them with its *own* exits (break-even ratchet at +0.5 R, TP 5 R instead of 1.5–2 R): 28 of 36 collapsed to PF 0.15–0.6 on the very months the engine shows profitable, were rejected, and the demo lane filled with hyperopt candidates (PF 1.1–1.5). The exact-exit fix (`exit_mode 1`) shipped with PR #3; lab run 44933681420 (started 18:06 UTC) is the first on it, and the survivors are re-tested (`x2` ids).
**Changes:**
- **Engine ↔ bot parity check** (`pipeline.parity`): every autopilot replication is compared with the engine's 3-year record; engine PF ≥ 1.3 but bot PF < 1.0 (≥ 10 trades) = broken. If half or more of a batch (≥ 4) is broken: `PARITY ALARM` event and a red line in the control room ("дефект исполнения, а не рынок"). Today's bug would have shown up on day one.
- **Long replication for fixed configurations** (owner's, autopilot) on 2h–12h: 3 years in 12 quarterly slices instead of the last year in 4 (`replication_days` 1080, `replication_folds` 12). 3× the trades of a slow strategy (a BTC-only 6h system has ~13 trades a year) and its stability over a long distance; still a replication (`clean_oos` fails), the forward test stays the evidence.
- **Best first** (`Lifecycle.outclasses`): a candidate that is clearly better (higher evidence class, or the same class with research score ≥ 1.5× and ≥ +0.2) takes the slot of the weakest exploration sleeve that has not earned it live (< 10 trades); the moved sleeve goes back to the queue. Order of victims: placeholders, idle sleeves, then the weakest. Sleeves with ≥ 10 live trades and PF ≥ 1.1 are never moved; the margin keeps slots from flipping on noise.
- **Owner's systems** queue like autopilot finds (class 2): `research/external/owner-btc6h-ema47-76.json` (EMA 47/76, BTC 6h, stop 2×ATR, TP 2R, close on the opposite cross, engine exits) and `owner-sol15m-zscore-x2.json` (the SOL z-score with the engine's exact exits; supersedes the first import, which used the system's exits). More can be dropped into `research/external/` with `"owner": true`.
- Explorer shows the replication length and "движок → бот" PF per strategy.
- **Crowded coins go to the strongest evidence first** (PR #7, found in the 22:00 check): the manifest handed pairs out by score only, so with ≤ 4 strategies per coin and the 45-pair whitelist 5 of 24 exploration strategies had no coin (an owner/autopilot system with score 0 on BTC would lose it first). Within a stage pairs now go by evidence class, then score (manifest 19 → 20 sleeves; the rest are weak and rotate out when idle for 7 days).
First run on exact exits (44933681420): of 16 autopilot replications 6 are exploratory (PF 1.14–2.49; MACD 4h on 2 coins went from PF 0.15 to 1.14), EMA crosses on 2–4h still lose on the last year (PF 0.12–0.68) – the 3-year replication + parity check from PR #6 will tell whether that is the market or a remaining mismatch.
Honest caveat for the owner: PF 2.66 over the whole chart is the record of the best of many variants seen with hindsight; in the last run shuffled-history decoys alone passed the seven checks 32 times against 84 real configurations, so roughly 4 in 10 "stable" finds are luck-level. The forward test on unseen data decides.

### Strategy explorer `/explorer` (2026-11-21, 21:30; owner: "сделай удобный интерфейс, все стратегии, все сделки на свечах")
One simple page (link "Все стратегии подробно ↗" in the control room), read-only, works on a phone:
- list of every strategy with **research / forward / demo** numbers side by side; filters Торгуют · Ждут очереди · Все · Снятые, search by coin/family, sorting;
- one strategy in full: idea and exits in plain words, why it is in its stage, three KPI blocks (history OOS incl. alpha to BTC and "clean OOS", forward after freeze, demo), **demo trades drawn on candles of the strategy's own timeframe** (built from the bot's 15m candles; ▲/▼ entries, ● exits, yellow = still open; tap a marker for details), every trade in a table (open positions with their current result), research equity curve with fold windows, cumulative forward result, every research check with value and threshold, parameters, status history;
- API: `/api/explorer`, `/api/explorer/{id}`, `/api/explorer/candles`; dates normalised to ISO-Z (Safari-safe); polls once a minute only while visible.

### Final week: proven strategies trade together, rotation, honesty gaps (2026-11-21, 21:00; owner's request)
**Rotation by evidence** (`lifecycle._displace_for`, `evidence_rank`): the waiting queue is ranked by evidence – forward-proven (`fw-…` or ≥ 20 forward trades with PF ≥ 1.3) › autopilot › research candidate › near-miss/placeholder, then score. A full exploration lane makes room for a stronger candidate by moving out a placeholder, a sleeve with < 3 trades after 7 days, or (for an autopilot candidate) an ordinary sleeve with < 10 trades. Sleeves that earned their place live (≥ 10 trades, PF ≥ 1.1) are never moved; a rotated research candidate goes back to the queue (it did not fail), a rotated near-miss retires.
**All proven strategies trade at the same time, each on its own coins:**
- slots for proven stages 20/20 (were 6 production / 8 incubation); a family may have many proven variants on *different* coins (max 2 per coin); the 12-per-family cap applies to unproven exploration only;
- `proven_scale`: per-trade risk of proven sleeves is scaled so that with half of their coins in a trade the open risk stays within 5 % of equity (1.0 with a handful of sleeves, shrinks only when many have proven themselves) – nobody is shut out because others entered first;
- the bot keeps room for them: exploration (unproven) may hold at most 24 positions and 3 % open risk (`max_explore_trades`, `max_explore_risk`), within the account's 40 trades / 8 % / 4 % per side.
**Honesty / safety gaps closed:**
- research gate `market_alpha`: *validated* needs OOS alpha over BTC with Newey–West t ≥ 1 (from the BTC 1h candles in the lab data; not applied when missing; exploration unaffected);
- validated needs ≥ 40 OOS trades (was 25);
- **daily loss limit**: −3 % vs the UTC day's first equity reading, confirmed by two consecutive readings, pauses new entries until 00:00 UTC (the 25 % kill-switch stays);
- bugs found in review: local-mode revalidation could re-test on a random timeframe (now its own); disk slimming could drop the chart of a rejected experiment that trades as a near-miss (now kept); the gzip middleware's constructor is Starlette-version-proof; Freqtrade re-places missing exchange stops every 60 s (`stoploss_on_exchange_interval`), so no separate orphan check is needed.
Not done (needs data or an owner decision): survivorship-free universe, market-neutral sleeves, correlation-aware sizing of the whole book (tested: Sharpe +0.15…0.21, planned before real money), Telegram alerts (needs a bot token), private repo.

### Railway cost: egress (2026-11-21, 20:00; owner: "Railway eats my usage")
Usage so far: egress $0.33 > memory $0.18 > CPU $0.04 > volume ~0. HTTP logs show three egress sources: open control-room/3D-office tabs polling large JSON every 10–15 s, the lab's freqtrade subprocesses each re-fetching Bybit `instruments-info` (~0.5 MB) through the relay, and none of it compressed.
- **gzip** for `/api/*` and `/relay/*` (JSON shrinks ~5–10×); static assets and `/api/lab/backup` untouched (`web/app.py::_ApiGZip`).
- **Relay metadata cache** in the lab hook (`relayhook/sitecustomize.py`): `instruments-info` / `risk-limit` once per runner for 6 h, shared by its subprocesses; candles never cached; error answers never cached.
- **Control room** stops polling while its tab is hidden and refreshes at once when shown again. The 3D office (owner-maintained) still polls every 12–15 s while open: close its tab when not watching.
- Candle data was already cached across lab runs (prep restores the previous run's cache).
- Memory (freqtrade ≈ 450 MB + web ≈ 185 MB) is the next cost; trimming it would mean fewer pairs/timeframes for the bot, which costs learning – not done.

### Learning loop + unattended running (2026-11-21, 19:30; owner: "observe 3–5 days / 2–3 weeks without changes")
Assessment before the changes: lab chain healthy (a successful run every 2.5–3 h since 11-20 22:27; cron runs cancel themselves while a chain runs, by design), service healthy (≈0.6 of 8 GB RAM, CPU idle, self-test ok), the old `daily_sharpe` failures already fixed (last run 62/62). Weak spots for weeks without changes, now closed:
1. **Disk.** The volume was 500 MB with 230 MB used and ~20 MB/day growth (registry research detail never pruned; Freqtrade's rotating log keeps up to 110 MB) → full in ~13 days. Now: **volume 2 GB** (owner approved; resized 2026-11-21 17:05 UTC, ~2 min restart, all 8 open positions picked up), plus `storage.py` in the daily housekeeping: rejected experiments older than 3 days lose their equity curve / per-pair / exit tables / per-fold params (verdict, gates, score, params, pairs, OOS/stress/MC summaries and fold returns stay; candidates are never slimmed), only 2 rotated Freqtrade logs are kept, VACUUM after a big slim, disk usage in kv `disk` → control room warns below 20 % free and the housekeeping slims harder (after 1 day).
2. **Forward test could not accumulate.** The book was the newest 120 experiments, i.e. ~2 lab runs: each strategy was forward-tested for a few hours and dropped out (hence "118 frozen strategies, 1 forward trade"; `fw-` promotion at 20 forward trades almost never fired). Now (`BOOK_LIMIT` 160, `BOOK_KEEP` 100): research candidates (validated/exploratory, best score first) and strategies with a promising forward record (p_pos ≥ 0.8, ≥ 10 trades) keep their place for their whole 60-day book life, the rest of the room goes to the newest experiments, the benchmark is always in. Forward evidence now grows per strategy, so `fw-` promotions, refinements of forward-proven strategies and the leaderboard can work.
3. **TSMOM horizons.** The effect everything points to was only searched on 1h (lookback ≤ 21 days). Now half of new TSMOM experiments run on **4h** (lookback 12–84 days, the documented 2–12 week horizon); refinements keep the candidate's timeframe.
4. **Interim signal for the observer:** `/api/forward.vs_benchmark` and the control room show the top quartile vs the benchmark over the same days with P(research better). A direction with its uncertainty, not a verdict.
5. **Learner:** research-gate patterns need the 8 most recent experiments of a family (was 4).
Deliberately not changed: production still needs alpha > 0 (point estimate). A t ≥ 1 requirement would need Sharpe ≈ 3.5 within a 30-day incubation and block genuine edges; production on demo only changes position size, the significance test belongs to the real-money gate (alpha t ≥ 2).

### What to watch (no changes needed)
- **Every day or two:** control room "Требует внимания" is empty or only shows macro events; bot up; lab "last import" < 10 h; disk warning absent.
- **Day 3–5:** forward book shows growing trades per strategy (leaderboard entries with 20+ trades); first `fw-…` strategies may appear in "Стратегии"; TSMOM 4h experiments in the lab list; the benchmark row has trades. Demo P&L itself says little yet.
- **Week 2–3:** `vs_benchmark` above ~90 % for several days in a row = research beats plain trend; around 50 % = the search adds nothing over the benchmark; leaderboard leaders with p_pos > 0.9 and 50+ trades are the real candidates. The verdict stays "early read" until 90 days by design.
- **Red flags:** lab import older than 24 h, manager heartbeat "error", disk warning that persists a day, kill-switch.

### Evidence discipline (2026-11-21 evening, owner's request: "найти прибыльную стратегию, демо — тренировка")
Review: `claude/METHOD_REVIEW.md` and `claude/ROADMAP.md` (project docs); this is phase 0 of the roadmap.
Principle: **fast to explore, fast to protect, slow to trust.** Exploration on demo stays as wide as before (up to 24 sleeves at 0.1 % risk, the 118-strategy shadow book); what changed is how evidence is judged before anything is declared real or gets more risk. New module `evidence.py` (pure statistics, `tests/test_evidence.py`).

1. **Clean out-of-sample only (data leak closed).** The freqtrade walk-forward tests on the last 360 days, but the swing screener chooses its configurations on everything except the last 90 days (and the pooled screener filters on its last 40 %). For screener survivors and hand-found external configs those windows were already seen. New gate `clean_oos` (`validation.clean_oos(spec)`): for them the walk-forward is a **replication** with real fees and funding – it can reject, never validate. Their only clean evidence is the forward test. This also removes the effect of the Deflated Sharpe trial count ignoring the screener's 10⁶ combinations (they can no longer reach `validated`; the screener's multiplicity is controlled by the decoys).
2. **Forward verdict v2** (amended while the book had 1 completed forward trade; stricter only): decision after **≥ 90 days** (was 14), and "works" needs the daily t to reach an **anytime-valid threshold** (normal-mixture boundary: 3.26 at 90 daily observations, 2.79 at a year) because the verdict is recomputed after every lab run. Simulated on pure noise checked daily for a year: v1 declared "works" in >12 % of paths, v2 in ≤ 5 %. Before 90 days results are an early read only.
3. **Objective comparison.**
   - **Benchmark** `research/external/benchmark-tsmom-4h-30d.json`: plain TSMOM (30-day lookback on 4h, vol-scaled, exit when momentum turns, 4×ATR catastrophic stop, nothing optimised, pre-registered rationale in the file), 15 liquid coins. It stays in the forward book permanently, is reported apart from the research ranking, and is the bar research must beat. Its own walk-forward replication run is kept out of the research ranking.
   - **Alpha vs BTC.** BTC daily candles (`btc_daily`, Bybit kline, refreshed with the market context). The forward top quartile, every deployed sleeve and the readiness evidence get beta to BTC and the alpha left after it (Newey–West t). A short book in a falling market is no longer mistaken for skill.
   - **Leaderboard with shrinkage.** Forward results per strategy are shrunk towards the book mean (empirical Bayes) and ranked by posterior mean − 1 sd, so 6 lucky trades do not outrank 150 steady ones. Per-family pooled forward stats are reported too.
4. **Production needs alpha.** Incubation → eligible additionally needs a positive alpha estimate over BTC. Profitable-but-pure-beta sleeves stay in incubation and, at the time limit, retire with the reason "the market explains it: no alpha". If BTC data is missing the sleeve **waits** (a data outage never retires a profitable sleeve).
5. **Readiness: 10 checks** (was 8): + daily t ≥ 2.5 with Newey–West (trades of one day are one bet; the per-trade t stays required too) and + alpha over BTC with t ≥ 2.0. Advisory, as before.
6. **Learner acts on evidence, not streaks** (still autonomous, still A/B-tested): pair exclusion needs ≥ 15 trades, PF < 0.7 and t ≤ −2 (was: 6 trades, PF < 0.5); family exit/holding patterns ≥ 30 trades (≥ 12 losers with MFE); long/short asymmetry ≥ 20 trades per side and Welch t ≥ 2; A/B pruning ≥ 8 experiments per arm (was 3) and reports the Welch t.
7. **UI:** the forward panel shows the benchmark row, beta/alpha of the top quartile and the current t threshold; readiness shows the two new checks.

Not touched: demo-only, 1x, risk limits (8 % total, 4 % per side), exchange stops, kill-switch, the exploration lane, the decoy control. Deferred to phase 1 (needs the whole universe incl. delisted contracts): **survivorship bias** – coins are chosen by today's volume and tested on 3 years of history.

### Engine ↔ bot parity (2026-11-21, owner's request: "полностью и чётко")
**Problem found:** of the first 32 autopilot strategies tested in freqtrade, 24 collapsed (PF 0.15–0.86) on the coins where the engine showed PF ≥ 1.4. The signals were fine; the exits were not the engine's.
- Example: an engine "trail 3×ATR from entry" became our ratchet with `trail_rr` 0.5, which jumps the stop to the entry price at +0.5 R.
- An engine "no exit rule" became trailing after 3 R plus break-even at 2 R.

**Fix:**
- New exit mode `exit_mode = 1` ("Strategy Lab exits") in `riskcore.managed_stop`, used by every screener/autopilot configuration (`screen.to_params`): ATR stop, optional R take profit (`lab_tp`, 0 = none), optional chandelier trail from the entry on the current ATR (`lab_trail`). No break-even, no ratchet. It is the same in backtests and live.
- It is never part of the generated search: `LAB_EXIT` is pinned to 0, and refinements keep it.
- The z-score twin now uses the population σ, as the engine does.
- **Bar-for-bar parity test:** `screener/parity.js` + `tests/test_screen.py::test_twin_signals_match_the_owner_engine_bar_for_bar` cover all 10 engine rules (13 cases). Entries and exits are identical on every bar after warm-up.
- **Exit-mode test:** `test_strategy_lab_exits_match_the_engine`.
- Survivor ids are versioned (`x2`), so every configuration tested with the old approximation gets a fresh walk-forward with the exact exits.
- **Remaining, deliberate difference:** a take profit fills at the touch candle's close in freqtrade backtests, while the engine fills it at the level. This is conservative and close to live behaviour: live waits at the level for 90 s, then crosses.

### Position management like a careful trader (2026-11-21, owner's request)
**Live protection (protective direction only):**
- **Take-profit execution:**
  - Before: when price touched the target, the passive maker order followed the price for up to 90 s and could fill below the target after a wick.
  - Now: the order waits at the target, then crosses as before.
- **Risk per side:** at most 4% of equity at stops in one direction (`max_side_risk`, half of the 8% total). Crypto positions in one direction are close to a single bet; at the time of this change all 7 open positions were shorts.
- **Market-shock guard:** if BTC moves ≥ 2.5% in one hour against a side, every position of that side that is ≥ 0.5 R in profit gets its stop moved to break-even (+ fees). Nothing is opened or closed by this rule, and losing positions keep their stop.

**Careful-trader exits as researched genes** (off by default; searched in ~35% of new experiments, refinements keep them):
- `tp_near` / `tp_lock`: once `tp_near` of the way to the take profit has been reached, lock `tp_lock` of the best open profit (the habit of not giving back a nearly-won trade).
- `event_lock`: 2 h or 8 h before a US CPI, jobs or Fed release, lock half the profit if ≥ 0.5 R.
- `vol_shock`: trail from the best price once current ATR ≥ 1.6× / 2× / 2.5× the entry ATR.

All three live in `riskcore.managed_stop`, with identical inputs in backtests and live. The walk-forward, the decoys and the forward test decide whether "closing a bit early" earns more than it gives up.

### Market context + simpler control panel (2026-11-21, owner's request)
**Context as testable conditions (research decides, nothing is traded on faith):**
- New structural genes for every family, tested like `htf_trend` / `vol_regime`:
  - `session`: Asia, Europe, US or Europe+US exchange hours. Local hours with DST via zoneinfo: Tokyo, Hong Kong, Frankfurt, London, New York.
  - `no_weekend`.
  - `event_guard`: no entries ±2 h or ±12 h around US CPI, jobs report (NFP) and Fed decisions.
- **Calendar:** official dates in `src/aitrader/data/macro_events.json`, 2022–2027, from federalreserve.gov and bls.gov with the release times.
- The genes only remove entries, and they behave identically in backtests and live (decision time = candle close).
- They are searched in about 35% of new experiments and pinned off elsewhere, so the usual search keeps its speed. Refinements keep a candidate's genes.

**Live snapshot ("Мир сейчас"):**
- Sources:
  - Fear & Greed (alternative.me);
  - Deribit BTC DVOL with its 30-day percentile;
  - Bybit long/short account ratio for BTC, ETH and SOL;
  - Bybit delisting announcements.
- Refreshed every 15 min by the manager, with 6-second timeouts. Failures keep the last value and never block trading.
- An hourly history is kept for 90 days as evidence for later research. A long/short "crowd" gene comes once that history exists.
- **Safety rule:** a coin Bybit announces to delist gets no new entries; open trades keep their exits.

**Control panel (owner's convenience):**
- **Top summary** in plain Russian (bot, research, "can it make money") plus **"Требует внимания"**. It lists only things that need the owner, or says that nothing does.
- **Five key tiles:** capital, demo result, in the market now, can it make money (forward test), real-money readiness.
- **"Мир сейчас" panel** next to the equity chart:
  - which exchanges are open, with countdowns;
  - next US macro releases in the owner's local time;
  - fear/greed, options nervousness and the crowd on Bybit.
- **Layout:** open positions full width; the pipeline with the forward-test detail folded; goals and the log.
- **Header:** compact, the "updated" chip is gone.
- **Phone:** tiles in two columns, the pipeline in two columns, the strategy id hidden.
- **Other tabs:** goal units in Russian, lab chip grammar fixed.

### Strategy Lab autopilot (2026-11-21, owner's request)
The owner's goal: the company should find what his Strategy Lab found by hand (stable strategies with rare, accurate trades over 3 years plus the last 3 months, e.g. EMA cross on BTC 6h), automatically and without the Lab's many tabs, and trade the best ones on at least 15 coins.

**Autopilot** = `screener/screen.js --mode swing`, running in the lab's `screen` job next to the pooled 15m/1h mode:
- **Data:** top 15 coins by volume, 2h / 4h / 6h / 12h, about 3.3 years.
- **Search:** the owner's `engine.js` (10 rules × random parameters × exits) on everything except the last 90 days.
- **Seven automatic checks.** The Lab's tabs became filters, and failures are never shown:
  1. Stability: 0.5–12 trades/month and at least 20 trades, PF ≥ 1.4, every third of the period profitable, R² ≥ 0.75, max DD ≤ 25%.
  2. Robustness: at least 70% of neighbouring parameter sets are profitable.
  3. Walk-forward: the same search, re-run without the last year, must pick a configuration that is profitable on that year.
  4. Last 3 months: unseen by every search, at least one trade and not losing.
  5. Monte Carlo: 95th-percentile drawdown ≤ 35% and P(loss) ≤ 10%.
  6. Other coins: the coins where the configuration also holds join its trading list, up to all 15.
  7. Not luck: see the decoy control below.
- **Decoy control (why the seven checks alone are not enough).** We ran the same search on pure random walks. It "found" 42–62 configurations that passed all seven checks, with Sharpe above 2, PF up to 4.5 and several coins each. That is the multiple-testing effect behind the many "working" strategies seen when searching by hand.
  - The search therefore also runs on decoys: the same coins with daily return blocks shuffled in time. One permutation is shared by all coins, so correlations survive and real predictability is destroyed.
  - A survivor is accepted only above the score at which decoys would make up at most 20% of the accepted list (target–decoy false-discovery control).
  - Tests: random walks → 0 accepted; a planted shared trend → accepted with all checks passing.
- **Downstream (nothing weakened):**
  - Accepted strategies go first to the freqtrade walk-forward with real fees and funding (tested on up to 15 coins), then to the gates and verdict.
  - Exploratory and validated strategies trade on demo across every coin they passed on, then go through the forward test. Production still requires forward evidence.
  - Autopilot strategies take the demo lane first. They replace ordinary near-miss exploration sleeves that have no live edge.
  - `max_pairs_per_sleeve` was raised from 8 to 15. Strategies already tested in the last 21 days are not re-tested.
- **Bot:** sleeves on 2h–12h run on the 15m bot via informative pairs (signal on the first 15m candle after the higher candle closes, no look-ahead). Backtest and forward-test warm-up scales with the timeframe (720 candles).
- **UI:** the "Стратегии" tab shows an autopilot summary (variants tried, how many passed all seven checks, how many decoys pass, how many accepted, coins covered). Cards show the 3-year record and trades per month. The drawer has a chart with the unseen periods shaded and all seven checks with their values. Rejected strategies are counted, not shown.
- **Honest expectation:** if the market offers fewer real edges than hand searching suggested, the autopilot accepts few or none and says so. It does not force 15 coins with lucky strategies.

### Overnight review and fixes (2026-11-21 morning)
**Research lab:** 4 runs completed overnight, ~113 walk-forward experiments.
- Candidates: 7 exploratory, 0 validated.
- The edge that keeps appearing is **time-series momentum (`tsmom`, 1h, long lookback)**: 5 candidates with PF 1.13–1.72 out-of-sample.
- Most other families lose out-of-sample after costs (PF 0.5–0.95).

**Screener:** 3 runs × ~250 000 combinations. 47–73 per-coin configurations looked profitable on the unseen 40%, but **0 survived the false-discovery correction**. They are indistinguishable from luck, which explains why single-coin analyzers find "many profitable configurations". The screener now runs in **pooled mode**: one configuration across all coins of a timeframe, which gives hundreds of holdout trades per test.

**Forward test:** the book has 118 frozen strategies, but only 1 completed forward trade so far. Most strategies were frozen within the last hours and their trades are still open; a diagnostics line was added.

**Live:** 16 exploration strategies trading on demo; 2 closed strategy trades so far.

**Bugs fixed:**
1. Bybit demo's order-book websocket failed with "already subscribed" every 5 s, so maker entries could not cross and timed out after 12 min. Pricing now uses the ticker, with fallbacks; no errors after redeploy.
2. A zero-trade experiment broke the Deflated Sharpe trial count for every later experiment of its runner (10 of 30 failed in one run).
3. Open interest was re-downloaded for 760 days in every oi_flow experiment; it is now downloaded once per run and cached.
4. Timeframe is now shown in lab logs and reports.

**3D office:** maintained by the owner via ChatGPT since 2026-11-20 (`hq*.js`, `hq.html`, assets); not changed here.

### Weak spots fixed (2026-11-20, 22:50)
- **Screener false-discovery control:** every holdout test gets a p-value. Survivors must pass Benjamini–Hochberg (q = 0.2) across all holdout tests of the run, and the run reports the expected number of lucky survivors.
- **New information sources** (beyond price and volume):
  - `rel_strength`: a coin's performance relative to BTC (cross-sectional momentum). BTC candles are merged on the same candle.
  - `oi_flow`: price move combined with the **open-interest** change, in two modes (confirm a breakout carried by new positions, or fade a move on collapsing OI). Research downloads Bybit OI history (`/v5/market/open-interest`, incremental, through the relay); the live bot fetches recent OI via ccxt; OI is merged as of the candle start.
  - 18 families in total.
- **One web interface in Russian:** tabs Обзор / Стратегии / Лаборатория / Сделки / 3D-офис. Strategy cards are in the style of the owner's Strategy Lab. The old `/terminal` redirects to the control room, and the company log is translated.

### Owner's Strategy Lab integrated + owner's rules (2026-11-20, 22:00)
Research pipeline, end to end:
1. **Stage 1, mass screener** (`screener/`, Node): the owner's Bybit Strategy Lab engine (`engine.js`, unchanged) tries thousands of strategy × parameter × exit combinations per coin and timeframe (15m + 1h, 1x, Bybit fees + slippage).
   - It searches on the first 60% of the history.
   - Survivors must stay profitable on the **unseen last 40%** with a steady equity curve (R² ≥ 0.5), a positive last 3 months, ≥ 15 trades, max drawdown < 30% and PF ≥ 1.15.
2. **Stage 2, freqtrade walk-forward:** survivors run first on the 4 runners as fixed configurations: 4 unseen 90-day windows, double costs, Deflated Sharpe and steadiness.
3. **Stage 3, forward test** on live Bybit data after freeze.
4. **Stage 4, demo trading** at 0.1% risk, then readiness.

Strategy families:
- **18 families.** All 10 engine strategies have exact twins: SuperTrend, MACD, ADX+DI, Hull MA, RSI, Stochastic, Z-score, EMA cross, plain Bollinger, turtle. The 6 earlier families remain.
- The owner's own SOL 15m z-score configuration is imported (`research/external/`). It is walk-forward tested with fixed parameters and forward-tested.

Ranking and the trading bot:
- **Equity steadiness** (owner's criterion), measured on unseen windows: curve R², share of profitable months, last 3 months. It is part of the ranking score and shown in the UI.
- **One bot, two timeframes:** the demo bot runs on 15m candles. 1h strategies are computed on hourly candles and fire on the first 15m candle after the hourly close (no look-ahead). No second process is needed.

Owner's rules:
- **No leverage** (hard 1x cap in code).
- **Maker-first entries and exits**: 0.02% instead of 0.055%. Stop-type exits cross immediately.
- **Learning limits relaxed for demo:** up to 24 exploration strategies, 6 per family, 4 per coin, 45 coins, 40 open trades. Each trade risks 0.1%, and open risk is capped at 8%.

Server footprint:
- Measured: freqtrade ≈ 430 MB, web+manager ≈ 180 MB, CPU ≈ 0.03–0.06 vCPU. Estimated cost ≈ $7–9/month on Hobby; `MALLOC_ARENA_MAX=2` is set.
- The owner paid for Hobby on 2026-11-20. Set a usage limit (e.g. $20).

### Forward test — "can this system make money?" (2026-11-20, 21:00)
The direct answer to the owner's question. **Superseded in part by "Evidence discipline" (v2 verdict: ≥ 90 days, anytime-valid t, benchmark, alpha, leaderboard).** A real edge of Sharpe 1–2 cannot be confirmed in days to weeks by any method; v1's 14-day rule was close to a coin flip.
- **Shadow book** (`forward.py`, `research/shadow.py`): every finished walk-forward experiment is **frozen** when it finishes (parameters and pairs never change afterwards). Each lab run backtests every frozen strategy (up to 120, last 60 days) on real Bybit candles **after its freeze time only**, with fees and the 5 bp/side slippage haircut. Open trades at the data end are excluded.
- It includes the weak candidates on purpose: the test is whether the research's own ranking predicts unseen performance.
- **Pre-registered verdict** (fixed before any forward data existed): the top quartile by backtest score at freeze vs the rest.
  - too early: < 100 forward trades or < 7 days;
  - early read: direction only;
  - **works** (v1): ≥ 200 trades, ≥ 14 days, PF ≥ 1.15 after costs, daily-pooled t ≥ 2.0 → **v2**: ≥ 90 days and the anytime-valid t threshold;
  - **not working**: PF < 1.0 or return ≤ 0 at that point. That would mean the search finds noise and needs new data sources (OI, liquidations, cross-sectional), not more of the same.
- **Immediate history indicator:** does a profitable first half of the walk-forward holdout predict a profitable second half?
- **Forward-proven strategies** (≥ 20 forward trades, PF ≥ 1.3 after costs, positive) become `exploratory` (`fw-…`) and can get demo capital.
- Shown at the top of the control room, as a company goal and at `/api/forward`.

### Research throughput ×4 (2026-11-20, 21:00)
`research-lab` is now `prep` → **4 parallel runners** (4 vCPU each) + `shadow` (forward test) → `merge`.
- Each runner opens with a different family (UCB rank), and its local bandit counts the run's own finished experiments.
- Deflated Sharpe is computed over every trial: the 90-day ledger plus all four runners.
- Private-repo fallback: 1 runner.

### Honest numbers (2026-11-20, 21:00)
- PF no longer shows a fake 99 without losses; the PF goal needs ≥ 30 trades.
- Infrastructure losses (cancelled runner, restart) count as `lost`, not research failures.
- Capital = the bot's USDT trading capital (≈ 49.8k). The self-test also shows the whole demo account value including other coins (≈ 168k).

### Success-critical upgrades (2026-11-20, evening)
- **Real-money readiness gate** (`readiness.py`, `/api/readiness`, HQ mission panel). It is advisory and never switches by itself. All 10 checks (8 originally, + daily Newey–West t and alpha over BTC on 2026-11-21) are evaluated on post-promotion production trades:
  - ≥ 90 days of forward trading;
  - ≥ 250 trades;
  - ≥ 2 strategies with daily correlation < 0.5;
  - t ≥ 2.5;
  - PF ≥ 1.3;
  - drawdown ≤ 10%;
  - profitable in 2 of 3 time thirds;
  - no divergence from out-of-sample results.
- **Demo → reality haircut:** 5 bp of slippage per fill on every demo trade (the demo never touches the real book). Promotion, retirement and goals all use the realistic P&L.
- **Active position management:** the stop is checked every ~5 s and mirrored to the exchange.
  - It moves to break-even (+ fee buffer) at `be_rr`·R.
  - From `lock_rr`·R a profit ratchet locks `lock_frac` of the best open profit, then the ATR trail takes over.
  - The three thresholds are optimised exit parameters.
  - Verified live 15:15–15:18 UTC: DOGE short #3 (entry 0.05648), stop moved to break-even at 0.05641, then ratcheted to 0.05566 (≈ +28 USDT locked).
- **Portfolio limits:** open risk at stops ≤ 3% of equity, ≤ 7 positions per direction, ≤ 2 sleeves per family, volatility targeting (daily equity vol > 1.5% scales risk down), correlated sleeves (corr > 0.7) at half risk, exploration lane 5.
- **Maker-first entries:** limit orders at the touch, crossing the spread after 3 min (maker 0.02% vs taker 0.055%).
- **Stricter validation:** 365-day training, a full year of out-of-sample data as 4 unseen 90-day slices, a new fold-consistency gate (≥ 3/4 slices profitable), ≥ 760 days of history, a 40-pair research universe.
- **Registry backup** every lab run (30-day artifact; the repo is public, so the demo data in it is visible to GitHub users).
- **Not done yet:**
  - Telegram alerts (need a bot token from the owner);
  - cross-sectional momentum / open-interest data;
  - a real-account switch procedure.

### Real Bybit research data (2026-11-20)
Bybit blocks US IPs, and GitHub runners are in the US. Probe result: a direct request from the runner gets HTTP 403, while the same request through the server relay gets HTTP 200.

How the data reaches the lab:
- The live server (Railway EU) relays **GET-only `/v5/market/*`** requests to `api.bybit.com` at `/relay/`. Tokens are 8-hour HMACs issued via OIDC; no new ports and no API keys are involved.
- Research freqtrade subprocesses load a `sitecustomize` hook that rewrites ccxt's Bybit URLs to the relay. ccxt's own proxy options conflicted.

First live run 15:44 UTC: instruments, risk limits, 1h klines and funding history were all downloaded through the relay with HTTP 200. Fallback to OKX applies if Bybit is unreachable, and no experiments run on a universe smaller than 4 pairs.

Incident: the first attempt (ccxt proxy conflict) produced 50 empty experiments. The guard above was added and that batch file removed.

### HQ staff (2026-11-20)
- **Model and motion:** motion-captured skinned characters (three.js Xbot, Mixamo rig) with idle/walk mocap plus additive nod, head-shake and slump.
- **Procedural poses** (world-axis, rig-independent): sitting, typing, talking, phone, coffee, cheering, clapping, pointing, whiteboard.
- **Clothing shader:** skin, hair, shirts/jackets by department, lab coats, ties, belts, trousers, shoes.
- **Fallback:** the procedural rig if the model can't load.

### Research lab (GitHub Actions), added 2026-11-20
1. `GET /api/lab/state` fetches learnings, revalidations due, strategies worth refining and the family bandit stats.
2. Budgeted cycle of 170 min on public repos: revalidations → ~25% refinements → UCB new searches. Live progress (stage, epoch, best in-sample) is posted to `/api/lab/progress`.
3. Merge with the 90-day ledger DSR → `POST /api/lab/import`. Results are committed to `research/imports`, `research/reports` and `research/ledger.json`.
4. The next run is chained immediately (public repo). Cron restarts serve as a watchdog.

Auth is GitHub OIDC: the server accepts only tokens of this repository's `main` branch, with no stored secret. `lab-probe` verifies this end to end (HTTP 200 on 2026-11-20).

First run, 2026-11-20: scan finished at 14:56 UTC, experiments streaming.

### Verified in production
- Self-test 6/6 (demo endpoint, auth, futures, whitelist, `Demo trading enabled for Bybit (Demo)`).
- Execution test: XRP entry 0.9543 → exchange stop 0.9315 → exit 0.9542 (−0.08 USDT fees/spread).
- First autonomous strategy trade: 13:00 UTC, DOGE long, stop on the exchange.
- Bulk batch b20261120-44725886469 (29 OOS experiments, OKX 1h): **0 validated**, 7 exploratory after a stricter re-filter.
  - Breakout and squeeze **lose OOS after costs**.
  - EMA trend and mean reversion show OOS edge but fail Deflated Sharpe, so they run as tiny-risk exploration.
- Server since the remote-research switch: research process off, no OOM. Supervisor log line: `research mode: remote`.

### Honest outlook (owner asked)
- A subjective estimate of ~35–50% chance to find a modest, robust edge, most likely trend/time-series momentum.
- Large stable returns are unlikely.
- Demo fills are kinder than live trading.
- Next levers:
  - maker/limit entries (cost);
  - funding/basis data (added);
  - 4h/1d momentum horizons (TSMOM added);
  - a portfolio of weak, uncorrelated edges;
  - time for forward evidence.

### Bugs found by real runs (all fixed, with regression tests)
userdir must exist · absolute `file:////` pairlist URL · OOM on 1 GB (now: no research on the server) · universe too small · artifact permissions · forced-entry stake · keep-alive reset · hyperopt hang (watchdog) · weak candidates (stricter gates + retraction) · placeholders blocking research · CI missing psutil.

### Signal journal + independent bets; fixes to PR #6 (2026-11-22 morning; agreed with the owner the evening before)
**Fixes found in the morning check (my mistakes in PR #6):**
- The 3-year replication failed for every 6h/12h configuration (~13 per run, incl. the owner's EMA 47/76 BTC 6h): Freqtrade only appends to cached candle files, so history older than the cache was never fetched ("no data left after adjusting for startup candles"). Now the download also prepends older candles (`download-data --prepend`), and the number of quarters is fitted to the history that really exists (`fit_folds`: 4–12; e.g. 10 for 6h if the cache starts 1200 days back).
- `replication` and `parity` were computed in the lab but dropped by the merge (`RESULT_KEYS`), so the parity alarm could not fire and the explorer showed nothing. Added.
**Observation only (no trading decision changed):**
- **Signal journal** (`ftbase._journal*`, `signals.jsonl` next to the manifest, `observe.summarize_signals`): every new entry signal (rising edge on the last closed candle, once per candle) and every entry decision (once per 15 min). Each signal gets one outcome: executed, or why not – coin held by another strategy, two signals on one candle, pause/daily stop, same-side count, exploration count, open risk, side risk, exploration risk, or "not entered" (bot limit, zero stake, order). Kept 30 days. Control room under the positions: "Сигналы за 7 дней: N, исполнено M (x%). Пропущены: …"; explorer per strategy.
- **Independent bets** (`observe.exposure`): open positions weighted by risk at their stops and the correlation of the coins' hourly returns (bot's own 15m candles, local API, every 15 min): effective bets = (Σ|risk|)² / sᵀCs (10 same-side positions at ρ 0.8 ≈ 1.2 bets), plus the share of open risk on one side. In the positions header: "≈K независимых ставок, x% риска в одну сторону".
Later (≥ 50 demo trades): each sleeve's demo vs its own backtest over the same days.
**Post-trade review "работа над ошибками"** (owner, 2026-11-22: "не закрывают ли защитные стопы сделки зря?"; `observe.judge_exit/postmortem`, every 15 min on trades closed in the last 10 days, verdicts kept 30 days): each exit is judged against its own plan in R (initial risk) on the bot's 15m candles after the exit – planned stop: did price then reach the target before going another 0.5 R against ("стоп был прав" / "цена развернулась" = a wider stop would have won), and how much worse than the stop it was filled; stop moved to break-even/profit, exit signal, time exit: replayed with the original stop and target → money the early exit saved or cost; take profit: how far price went in the next 3 days. Control-room line + "Что было после" per trade in `/explorer`. Conclusions only from ≥ 30 cases (then an A/B test in the learner, not a switch).
First facts (7 strategy trades so far): both winners closed at the take profit (+83 $, +90 $). 4 losers closed by `managed_stop` = the planned stop (the bot exits at the same level as the exchange stop, seconds earlier, with a cheaper limit order; losses 31–34 $ = the risk budget of those trades); 1 (LINK) was closed by the exchange's backup market stop at −53 $ (filled ~0.6 R beyond the stop); 1 (NEAR) by a stop moved to near break-even (−6 $).

### Needs the owner
1. A usage limit in Railway (Hobby is paid since 2026-11-20).
2. Optional: more configurations from the owner's Strategy Lab can be dropped into `research/external/*.json`; the screener already runs the same engine automatically.
3. A second Railway project `boreal-quant-demo` (empty repo) appeared at 20:29 CET, not created by this system. It spends the same trial credit; delete it if unused.

Owner decisions (2026-11-20): keep the current Bybit **Demo** API key (no rotation); make the repo public for free research compute.

### Known limitations
- Research data now comes from Bybit through the server relay. If the relay is down, a run falls back to OKX data and says so in its report.
- Backtest TP fills at candle close, not intrabar.
- Funding family: live funding candles are requested only when a funding sleeve is deployed. If data is missing, the family stays silent.

## 2026-12-09 — owner-authorized experimental Demo admission (SOL, ETHFI, XRP)

Owner: «Разрешаю экспериментальный допуск SOL, ETHFI и XRP на Bybit Demo несмотря на непройденный исследовательский экзамен. Не присваивать им фиктивный статус успешной проверки. Сохранить 11 чемпионов, точные параметры всех стратегий, 7×, маржу 1/14, коллективное реинвестирование, биржевые стопы и kill-switch. Выполнить деплой.» The three immutable recipes from PR #153 enter only through the explicit Demo experiment allocation; all three retain beats_luck=false and research_status=failed, with evidence run 48367794157. The ordinary research qualification route, original eleven recipes, demo guard, exchange stops, kill-switch, 7x target and pooled 1/14 sizing are unchanged. No manual changes to open positions. Historical liquidation risk at 7x remains; no guarantee of safe or profitable trading. Separate guard replay failed during script preparation, not a passed protection test.

## 2026-12-09 — owner removes four Demo strategies

Owner: «SOL, ETHFI, XRP и SUI убрать из демо торговли. Добавть только самых сильных несколько стратегий.» Remove only SOL, ETHFI, XRP, SUI from new entries, preserving every existing archived row, exact incumbent definition and exit rules for open positions. Revoke experimental entry allocations; 10 retained strategies, 7x and pooled 1/10 margin as existing equal-margin policy. New candidate additions are separate and require real evidence, not the ranking alone. No exchange stop, kill-switch, or research gate change. Existing concentration increases by 40% relative to 1/14; risk of liquidation at 7x persists.
