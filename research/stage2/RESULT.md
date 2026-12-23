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

## Second exploratory interaction study (2026-12-17)

Normalized 6h momentum, EMA48 price deviation and 6h/48h realized-volatility ratio; nested ridge models of orders 1–3 with one fixed fit per arm and identical observations (not equal FLOPs because feature counts differ). 29 complete markets, 10,174 training examples Jan–Mar 2025, 5,394 validation examples Apr 8–May 24 2025. Nonoverlapping next-open 6h returns; 15 bp round-trip proxy and funding, conservatively charged at interval boundaries. Standardization uses training rows only. Validation PF 0.658772 / 0.636815 / 0.623338, mean net -40.4135 / -42.5365 / -44.1864 bp, zero profitable markets in each arm. Rejected, no strategy changes. Validation is reused discovery data, not a new independent test or examiner result. No sealed holdout used for fitting or evaluation. Reproduce: python research/stage2/interaction.py <artifact.zip>. Exact results in interaction-result.json.

## Сравнение лабораторий на парных рынках, 23 декабря

Код до изменений совпадает с `main` `0d171c2d1b6940fa8d732d88ec75efea46078710`. Локальная копия `80ab3a4` отличается от этой ревизии только 10 файлами автоматических отчётов, вне лабораторного кода и протоколов. [Отчёт этапа №1](../stage1/RESULT.md), [PR №206](https://github.com/mailzastraze-ctrl/bybit-ai-trader/pull/206) и Railway подтвердили релиз `7ccf739`. Контрольные 53 теста по данным, ликвидации и Atlas прошли, `/healthz` подтвердил загрузку Demo-манифеста.

### Данные и метрики

Взяты три профиля ликвидных USDT-перпетуалов Bybit: BTC, ETH и SOL. Медианный дневной оборот за 30 дней округлён до 5,54 млрд, 1,85 млрд и 396 млн USDT, часовая волатильность до 0,84%, 0,88% и 0,88%. Это калибровочные параметры. Цены в тесте сгенерированы, объём меняется, фактических стаканов и выплат фандинга в синтетике нет. Каждая траектория длится 576 дней. Для каждого профиля четыре независимо сгенерированных шума имеют три версии с одинаковым исходным шумом. Знак импульса независим от прошлого. Нулевой рынок имеет те же импульсы и переменную волатильность, а условная средняя доходность следующей свечи равна нулю. В двух положительных контролях после закрытия импульсной свечи ещё 24 последовательных 15-минутных бара получают добавку ±22 б. п. в направлении импульса или против него. Интервал между импульсами 24–55 часов. Цена входа берётся на следующем открытии. Запуск не читает архивы независимого экзаменатора.

- Ложное срабатывание — хотя бы один прошедший поисковый порог вариант на нулевом рынке. Чувствительность — доля рынков с хотя бы одним таким вариантом при наличии заданного эффекта. Отдельно сохранено, сколько рынков дали вариант, отсутствующий среди находок парного контроля. Это мера обнаружения, которая не доказывает причинную связь каждой открытой сделки с искусственным импульсом.
- Atlas: 96 распределённых по каталогу шаблонов × 48 вариантов выхода на сценарий, фактически 33 744 вычисленных конфигурации по 36 сценариям и 132 144 отсеянных по штатному фильтру. Проверены три обучающих блока, внутренняя проверка Walk-Forward и устойчивость соседних параметров. Семейств в предложенном наборе 24.
- Автолаб: 192 предложения штатного планировщика на сценарий, 6 912 всего. Измерены R1 и пороги прибыльности, числа сделок и PF на V из R2. Полный R2, проверка множественного перебора и экзамен не открывались. Синтетический тест использует оригинальные пороги качества результата. Минимум дней разрешён на длинных таймфреймах после их собственного прогрева, чтобы сравнить те же 576 календарных дней.
- Patternlab: 192 предложения на сценарий, 6 912 всего. Половина бюджета выделена для начальной сетки, половина для стратифицированного исследователя. Применены родной симулятор и поисковый порог 15 сделок в месяц, PF ≥ 1,2, прибыльность каждого блока и ограничения просадки. Сочетания категорий признаков: медиана 93 на сценарий.

| Лаборатория | Ложные срабатывания до → после | Продолжение до → после | Разворот до → после | Прогретое время на рынок до → после |
|---|---:|---:|---:|---:|
| Atlas | 2/12 → 2/12 | 10/12 → 10/12 | 6/12 → 6/12 | 121,12 → 110,60 мс |
| Автолаб | 7/12 → 7/12 | 12/12 → 12/12 | 9/12 → 9/12 | 235,74 → 230,21 мс |
| Patternlab | 0/12 → 0/12 | 12/12 → 12/12 | 0/12 → 0/12 | 138,50 → 140,58 мс |

Время — медиана 72 наблюдений на версию, включая расчёт признаков и поиск, после одного прогрева, по два прогона на версию в порядке A–B–B–A. Лаборатории использовали по одному выделенному процессору. Atlas служит контролем повторяемости таймингов на одном коде. Эффект 8,7% у этого контроля показывает, что различия в несколько процентов по полному прогретому проходу нельзя уверенно приписывать изменению кода. Сравнивать лаборатории только по скорости или ранним ложным срабатываниям некорректно из-за разных объёмов и порогов.

### Внедрённые изменения

- **Автолаб.** Форматтеры часовых поясов переиспользуются по зоне. Холодный расчёт четырёх торговых сессий и рабочих дней на 6 600 часовых свечах с переходами летнего времени ускорился с 1 226,58 до 142,18 мс, в 8,63 раза. Все 33 000 флагов совпали в пяти парных прогонах. Объединение условий, фильтров и обнаружения переходов в один проход сократило временные массивы. На 192 сочетаниях совпали 10 616 832 флага. Изолированная медиана CPU 46,00 → 43,86 мс, выигрыш по медиане пар 2,2%. В 36 парных рынках совпали все сохранённые записи отбора.
- **Patternlab.** В начальную сетку добавлены 72 зеркальные настройки продолжения и разворота после хвостового движения. Пороги оцениваются на обучении, длины возврата 3, 6 и 12 баров, проверяются оба знака и три горизонта удержания. Максимум четверть начальных предложений временно выделяется под этот набор, общий бюджет сохраняется. Старая сетка и новый набор имеют независимые курсоры, которые записываются вместе с журналом попыток. На продолжении число прошедших настроек выросло с 44 до 68, включая прирост различных правил входа, но в обоих случаях найдено 12/12 рынков. Частый разворот не прошёл на 12/12 рынках. При близком к 18 сигналам в месяц на обе стороны одностороннее правило имеет в среднем около девяти потенциальных входов, ниже порога 15, пока не участвуют дополнительные сигналы. Порог оставлен.
- **Atlas.** Эксперимент с переиспользованием заполнений ордеров отклонён. В пилоте медиана по всем наблюдениям ухудшилась, находки совпали. В рабочей версии остаётся уже подтверждённое на реальном историческом архиве ускорение DMI/ADX из предыдущего прохода этапа №2.

### Сохранённые отрицательные результаты

Пилот с паузами 72–119 часов и добавкой ±14 б. п. на 15-минутный бар дал Atlas 0/12, 3/12, 0/12, Автолабу 9/12, 9/12, 5/12 и Patternlab 0/12, 0/12, 0/12 на контроле, продолжении и развороте соответственно. Пилот использовал одни и те же базовые зерна для трёх профилей, поэтому наблюдения между профилями зависимы. Две оптимизации в пилоте отклонены: переиспользование заполнений Atlas и материализация масок на каждом блоке Patternlab. Ни одна не изменила результаты и обе ухудшили измеренное время. Альтернативное объединение булевых условий побитовыми операциями в Автолабе не показало устойчивого выигрыша и не вошло в код.

### Воспроизведение и ограничения

- Основной прогон: `python research/stage2/run_paired.py <чекаут-до> <новая-папка>`. Нужны Go 1.24+, Node.js, NumPy, pandas, numba, scipy, requests. Для выделенных процессоров можно передать `--cpus 1 2 3`.
- Календарь: `node research/stage2/autolab-calendar.cjs <чекаут-до> <папка-замеров>/autolab-calendar.json`. Маски: `node --expose-gc research/stage2/autolab-signals.cjs <чекаут-до> <папка-замеров>/fixtures <папка-замеров>/autolab-kernel.json`.
- Архивы `synthetic-dense.json.gz` и `synthetic-pilot.json.gz` содержат результат по каждому рынку, время всех повторов, идентификаторы находок, фактический объём перебора и контрольные суммы входов и результатов. Пульт показывает сводку и раскрываемые графики. Семейства определяются по-разному в каждой лаборатории. Пилот и основной прогон являются исследованием этапа №2, на результатах которых нельзя строить торговый допуск.
- 12 рынков на сценарий дают грубую оценку частоты. Остаются слабые и более редкие преимущества, разворот в Patternlab, и ложные ранние находки Автолаба. Отдельные ограничения этапа №1 — 11 неполных архивов делистинга и внутрибарная последовательность исполнения.

### Выкладка и наблюдение

- [PR #207](https://github.com/mailzastraze-ctrl/bybit-ai-trader/pull/207), ревизия `78119e8570f7bd18357c5ecb2f9947cdee5c970a`. Railway production `aitrader`, выкладка `448149eb-5586-427f-9ce1-716ac80a1b32`, SUCCESS. [CI PR](https://github.com/mailzastraze-ctrl/bybit-ai-trader/actions/runs/51256212263) и [CI main](https://github.com/mailzastraze-ctrl/bybit-ai-trader/actions/runs/51256947295), по три задания.
- В Chromium раскрытие отчётов, графики и отсутствие горизонтального переполнения проверены на 375, 390, 430 и 1440 px. На действующем сервере JS и CSS совпали с ревизией побайтно. `/healthz` вернул 200 и принятый Demo-манифест. Отчёт и API вернули 401 без авторизации. [Пульт](https://aitrader-production-cf456409.up.railway.app/control-lab#search-validation).
- Самопроверка Freqtrade прошла 6/6. Четыре цикла HEALTH за первые 15 минут имели `no_exchange_stop=0 flags=none`. SIGCHECK сопоставил 5 из 5 сигналов, свечи биржи использованы для 11 из 11 инструментов. В проверенном окне нет Traceback, denied exit и manager loop error.
- Старый отдельный сценарий Patternlab `test_v6.py` требует отсутствующего GPU-модуля `gpu_screen`. Новый курсор покрыт штатным CI и парный прогон выполнен на настоящем Numba.
