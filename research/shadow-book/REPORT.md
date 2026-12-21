# Тень: виртуальная торговля и конвейер кандидатов — данные по 2026-12-21 16:00 UTC

Каждая стратегия торгует виртуально с часа своей заморозки (без отбора задним числом): 1x, весь кошелёк; группы A–C — один кошелёк, равные доли; группа D (весь пул) — средняя по её рецептам. Открытые позиции оценены по последнему закрытому часу. PF и доля выигрышей — только по закрытым сделкам; «BTC» — изменение цены BTC за те же часы, для сравнения.

Покрытие: 3711/3722 актуальных, 0 с сохранённой записью, 0 без записи; закрытых сделок 1514 актуальных + 0 сохранённых (не участвуют в текущем отборе).
Делистинг: 11 замороженных рецептов архивированы отдельно (0 подтверждены до окончания торгов, 5 закрытых сделок; 0 открытых позиций требуют фактической расчётной цены контракта). Они не участвуют в отборе; прибыль по незавершённому расчёту не считается.

Atlas SOL: самостоятельная запись на native 15m и сигналах 45m; общий кошелёк C остаётся сопоставимым часовым портфелем и явно не включает эту 15m стратегию.

Проспективный эксперимент btc-24h-168h-v1 с 2026-12-22T00:00:00.000Z: отдельный контроль и фильтр BTC; не влияет на демо или выдвижение кандидатов.

| Группа | С | Стратегий | Доходность | BTC за то же время | Просадка | Сделок (откр.) | PF |
|---|---|---|---|---|---|---|---|
| 50 лучших по всей истории (критерии владельца) | 2026-12-13 16:00 | 50/50 | +0,3 % | -5,6 % | 2,0 % | 47 (8) | 1.07 |
| 25 лучших по последнему году | 2026-12-13 18:00 | 25/25 | -0,5 % | -5,9 % | 0,8 % | 18 (1) | 0.44 |
| текущий состав демо (виртуально) | 2026-12-13 16:00 | 11/11 | +0,6 % | -5,6 % | 1,9 % | 13 (0) | 1.49 |
| D: весь пул — кандидаты по истории | 2026-12-15 00:00 | 1032/1036 | -0,0 % в среднем | -1,2 % | — | 390 (105) | 0,65 |
| D: весь пул — контроль | 2026-12-15 00:00 | 2593/2600 | -0,2 % в среднем | -1,2 % | — | 1046 (282) | 0,54 |

## Конвейер кандидатов

Правило выдвижения (записано 15.12.2026 до первой записи): PF ≥ 1,2 (и ≥ 0,5 × PF истории), ≥ 10 закрытых сделок в тени, доходность в тени > 0, просадка в тени ≤ 1,5 × просадки истории, средняя сделка в тени выше нуля с запасом в 1,5 своей погрешности (на случайных данных такое проходят 2 из 100). Выдвигаются только рецепты с правилом по истории (A — вся история, B — последний год, D — критерии владельца или «смесь»); у остальных рецептов пула правила нет, это контрольная группа. Решение о допуске к демо — только слово владельца.

Сейчас: в тени 1106, выдвинуто 0, отсеяно 1, контроль 2593 (из них прошли бы по одной тени — 0), в составе демо 11.

### Самопроверка

Средняя доходность рецепта за месяц (в скобках — доля в плюсе среди тех, у кого была сделка):

| Месяц | A: вся история | B: последний год | C: состав демо | D: кандидаты по истории | D: контроль |
|---|---|---|---|---|---|
| 2026-12 (14–21) | +0,1 % (40 %, 50) | -0,7 % (22 %, 25) | +0,7 % (50 %, 10) | — | — |

- Выдвинутых с 30 днями после выдвижения ещё нет.

## Разбор закрытых сделок

Сделки разных рецептов могут дублировать один рыночный эпизод; суммы — результаты самостоятельных виртуальных кошельков, не результат одного портфеля.

| Сегмент | Закрыто | Прибыльных | Убыточных | PF | Чистый P/L USDT | Комиссии | Funding |
|---|---:|---:|---:|---:|---:|---:|---:|
| all | 1514 | 518 | 996 | 0,58 | -13456.05 | 1627.55 | 32.66 |
| exit:signal/time | 764 | 352 | 412 | 0,93 | -680.13 | 836.38 | -32.14 |
| exit:stop | 651 | 67 | 584 | 0,09 | -20089.22 | 717.41 | 29.15 |
| exit:tp | 99 | 99 | 0 | — | 7313.31 | 73.76 | 35.66 |
| regime:bear | 803 | 226 | 577 | 0,44 | -10152.00 | 869.54 | -5.41 |
| regime:mixed | 711 | 292 | 419 | 0,76 | -3304.05 | 758.01 | 38.07 |
| side:long | 491 | 186 | 305 | 1,09 | 805.43 | 516.09 | 280.94 |
| side:short | 1023 | 332 | 691 | 0,38 | -14261.48 | 1111.46 | -248.27 |
| side_regime:long:bear | 201 | 82 | 119 | 1,24 | 784.63 | 215.56 | 169.10 |
| side_regime:long:mixed | 290 | 104 | 186 | 1 | 20.80 | 300.53 | 111.84 |
| side_regime:short:bear | 602 | 144 | 458 | 0,27 | -10936.62 | 653.99 | -174.51 |
| side_regime:short:mixed | 421 | 188 | 233 | 0,59 | -3324.85 | 457.48 | -73.77 |

Проспективная проверка режима: 0 рецептов; закрытых сделок контроль 0, фильтр 0; отклонено входов 0; средняя разница доходности в п.п. —. Не считать копии независимыми наблюдениями.

## Лучшие в тени

| # | Группа | Монета | ТФ | Стратегия | Статус | Вперёд | Сделок | PF | История: в год / год |
|---|---|---|---|---|---|---|---|---|---|
| 1 | C | DEXE | 4h | macd {"fast": 10, "slow": 56, "signal": 8, "zero": 1} | в составе | +6,2 % | 1 (0) | 99 | — / — |
| 2 | C | CORE | 4h | external_frozen {"model": "macd_adx", "fast": 6, "slow": 34, "signal": 8, "zero": 1, "adx": 18} | в составе | +2,6 % | 1 (0) | 99 | — / — |
| 3 | C | WAL | 4h | rsi_revert {"len": 5, "lower": 45, "upper": 55, "exitL": 55, "exitS": 45, "trend": 300} | в составе | +1,4 % | 3 (0) | 3,48 | — / — |
| 4 | C | 1000000MOG | 6h | ema_cross {"fast": 5, "slow": 56, "trend": 150} | в составе | +0,0 % | 0 (0) | — | — / — |
| 5 | C | ARPA | 1h | zscore {"len": 20, "entry": 3.5, "exit": 1.25} | в составе | +0,0 % | 0 (0) | — | — / — |
| 6 | C | BNB | 12h | macd {"fast": 6, "slow": 60, "signal": 10, "zero": 1} | в составе | +0,0 % | 0 (0) | — | — / — |
| 7 | C | SOL | 15m | atlas_frozen {"frame": 45, "period": 8, "level": 0.46, "side": "short", "filters": [["flow_low", 64, 0.65]]} | в составе | +0,0 % | 0 (0) | — | — / — |
| 8 | C | UMA | 4h | zscore {"len": 10, "entry": 2.75, "exit": 1.25} | в составе | +0,0 % | 0 (0) | — | — / — |
| 9 | C | SIGN | 1h | rsi_revert {"len": 5, "lower": 20, "upper": 80, "exitL": 55, "exitS": 45, "trend": 480} | в составе | -0,1 % | 3 (0) | 0,95 | — / — |
| 10 | C | RAYDIUM | 6h | rsi_revert {"len": 3, "lower": 30, "upper": 70, "exitL": 60, "exitS": 40, "trend": 200} | в составе | -0,2 % | 1 (0) | 0 | — / — |
| 11 | C | MNT | 2h | external_frozen {"model": "macd_adx", "fast": 14, "slow": 34, "signal": 9, "zero": 1, "adx": 20} | в составе | -4,5 % | 4 (0) | 0,43 | — / — |
| 12 | D | NOT | 1h | supertrend {"len": 27, "mult": 5.25} | в тени | +36,2 % | 2 (0) | 99 | +70,4 % / +36,5 % |
| 13 | A | ENA | 4h | ema_cross {"fast": 29, "slow": 152, "trend": 150} | в тени | +21,6 % | 1 (0) | 99 | +92,3 % / +66,7 % |
| 14 | D | EGLD | 6h | supertrend {"len": 11, "mult": 4} | в тени | +19,4 % | 1 (0) | 99 | +47,6 % / +34,8 % |
| 15 | D | MEME | 12h | stoch {"k": 5, "smooth": 3, "dl": 2, "lo": 10, "hi": 90} | в тени | +16,4 % | 1 (0) | 99 | +148,1 % / +183,0 % |
| 16 | A | TAIKO | 2h | rsi_revert {"len": 29, "lower": 30, "upper": 70, "exitL": 45, "exitS": 55, "trend": 0} | в тени | +16,3 % | 1 (0) | 99 | +81,9 % / +99,3 % |
| 17 | D | ENA | 4h | ema_cross {"fast": 40, "slow": 126, "trend": 200} | в тени | +16,2 % | 1 (0) | 99 | +70,3 % / +63,1 % |
| 18 | D | MNT | 4h | macd {"fast": 8, "signal": 15, "slow": 16, "zero": 1} | в тени | +16,1 % | 1 (1) | 99 | +145,2 % / +54,7 % |
| 19 | D | JTO | 2h | rsi_revert {"len": 40, "lower": 45, "upper": 55, "exitL": 80, "exitS": 20, "trend": 350} | в тени | +14,7 % | 0 (1) | — | +73,8 % / +177,2 % |
| 20 | D | EGLD | 12h | supertrend {"len": 39, "mult": 3.5} | в тени | +14,1 % | 1 (0) | 99 | +33,2 % / +40,4 % |
| 21 | D | MNT | 2h | macd {"fast": 23, "slow": 46, "signal": 13, "zero": 1} | в тени | +12,6 % | 1 (1) | 99 | +102,7 % / +48,8 % |
| 22 | A | TAIKO | 12h | rsi_revert {"len": 9, "lower": 45, "upper": 55, "exitL": 55, "exitS": 45, "trend": 400} | в тени | +12,0 % | 1 (0) | 99 | +97,3 % / +65,6 % |
| 23 | D | REZ | 4h | bb_revert {"len": 30, "mult": 3.25} | в тени | +10,4 % | 1 (0) | 99 | +58,1 % / +61,7 % |
| 24 | D | W | 1h | ema_cross {"fast": 30, "slow": 132, "trend": 400} | в тени | +9,9 % | 0 (1) | — | +126,9 % / +53,0 % |
| 25 | A | ENA | 4h | ema_cross {"fast": 22, "slow": 120, "trend": 250} | в тени | +9,6 % | 1 (0) | 99 | +86,3 % / +73,2 % |
| 26 | D | ARKM | 4h | rsi_revert {"len": 11, "lower": 30, "upper": 70, "exitL": 80, "exitS": 20, "trend": 200} | в тени | +9,6 % | 0 (1) | — | +31,6 % / +34,1 % |
| 27 | D | GALA | 4h | macd {"fast": 30, "slow": 62, "signal": 17, "zero": 1} | в тени | +9,3 % | 1 (1) | 0 | +37,6 % / +46,4 % |
| 28 | D | GALA | 4h | macd {"fast": 22, "slow": 80, "signal": 20, "zero": 1} | в тени | +9,3 % | 1 (1) | 0 | +47,4 % / +32,4 % |
| 29 | A | ENA | 4h | ema_cross {"fast": 27, "slow": 124, "trend": 250} | в тени | +8,8 % | 1 (0) | 99 | +81,6 % / +45,0 % |
| 30 | D | VIRTUAL | 2h | supertrend {"len": 43, "mult": 3.5} | в тени | +8,7 % | 1 (1) | 99 | +69,3 % / +33,8 % |
| 31 | D | ATOM | 4h | macd {"fast": 20, "slow": 58, "signal": 6, "zero": 1} | в тени | +8,2 % | 1 (1) | 99 | +42,1 % / +29,4 % |
| 32 | D | ILV | 4h | rsi_revert {"len": 38, "lower": 45, "upper": 55, "exitL": 80, "exitS": 20, "trend": 200} | в тени | +8,1 % | 0 (1) | — | +32,3 % / +12,3 % |
| 33 | D | GALA | 4h | macd {"fast": 27, "slow": 34, "signal": 19, "zero": 1} | в тени | +7,9 % | 1 (1) | 0 | +38,4 % / +46,2 % |
| 34 | D | RPL | 2h | ema_cross {"fast": 59, "slow": 108, "trend": 50} | в тени | +7,8 % | 1 (0) | 99 | +74,7 % / +47,8 % |
| 35 | D | ARB | 4h | ema_cross {"fast": 36, "slow": 78, "trend": 0} | в тени | +7,7 % | 1 (0) | 99 | +42,3 % / +72,7 % |
| 36 | D | NOT | 1h | ema_cross {"fast": 21, "slow": 72, "trend": 350} | в тени | +7,5 % | 1 (0) | 99 | +68,2 % / +49,8 % |
| 37 | D | RARE | 12h | rsi_revert {"len": 2, "lower": 10, "upper": 90, "exitL": 65, "exitS": 35, "trend": 0} | в тени | +7,5 % | 1 (0) | 99 | +129,2 % / +48,1 % |
| 38 | D | ETHBTC | 4h | rsi_revert {"len": 8, "lower": 35, "upper": 65, "exitL": 80, "exitS": 20, "trend": 200} | в тени | +7,2 % | 0 (1) | — | +34,2 % / +26,8 % |
| 39 | D | REZ | 4h | bb_revert {"len": 30, "mult": 3.25} | в тени | +7,0 % | 1 (0) | 99 | +49,1 % / +29,9 % |
| 40 | D | REZ | 2h | zscore {"len": 70, "entry": 3.25, "exit": 1} | в тени | +6,6 % | 1 (0) | 99 | +86,1 % / +109,6 % |
| 41 | D | JUP | 12h | stoch {"k": 18, "smooth": 3, "dl": 3, "lo": 20, "hi": 80} | в тени | +6,6 % | 1 (0) | 99 | +301,1 % / +251,9 % |
| 42 | D | RPL | 4h | macd {"fast": 28, "slow": 78, "signal": 15, "zero": 1} | в тени | +6,6 % | 1 (1) | 99 | +77,3 % / +109,1 % |
| 43 | D | AAVE | 1h | ema_cross {"fast": 37, "slow": 138, "trend": 300} | в тени | +6,4 % | 1 (0) | 99 | +43,3 % / +90,8 % |
| 44 | D | REZ | 1h | zscore {"len": 100, "entry": 3.5, "exit": 1} | в тени | +6,2 % | 1 (0) | 99 | +73,9 % / +154,4 % |
| 45 | D | BAT | 2h | ema_cross {"fast": 54, "slow": 60, "trend": 200} | в тени | +6,1 % | 1 (0) | 99 | +27,1 % / +14,7 % |
| 46 | D | REZ | 2h | zscore {"len": 60, "entry": 3.5, "exit": 1.5} | в тени | +6,1 % | 1 (0) | 99 | +41,2 % / +47,2 % |
| 47 | D | UNI | 4h | supertrend {"len": 5, "mult": 6} | в тени | +6,0 % | 1 (0) | 99 | +23,0 % / +35,4 % |
| 48 | D | DEXE | 6h | rsi_revert {"len": 7, "lower": 30, "upper": 70, "exitL": 80, "exitS": 20, "trend": 200} | в тени | +6,0 % | 0 (1) | — | +213,0 % / +78,2 % |
| 49 | D | MOODENG | 4h | ema_cross {"fast": 4, "slow": 64, "trend": 400} | в тени | +6,0 % | 0 (1) | — | +168,9 % / +76,0 % |
| 50 | D | RPL | 4h | ema_cross {"fast": 30, "slow": 46, "trend": 250} | в тени | +6,0 % | 1 (0) | 99 | +52,2 % / +59,8 % |
| 51 | D | HBAR | 4h | rsi_revert {"len": 24, "lower": 45, "upper": 55, "exitL": 65, "exitS": 35, "trend": 150} | в тени | +5,7 % | 0 (1) | — | +22,3 % / +31,1 % |

## Архив делистингов

- AIOZ: 5 рецептов, завершение торгов 2026-12-19T09:00:00Z, 0 проверены до окончания торгов; 4 закрытых сделок. [Объявление Bybit](https://announcements.bybit.com/en/article/delisting-of-aiozusdt-perpetual-contract--artad578c8a2a09/).
- PNUT: 6 рецептов, завершение торгов 2026-12-17T09:00:00Z, 0 проверены до окончания торгов; 1 закрытых сделок. [Объявление Bybit](https://announcements.bybit.com/en/article/delisting-of-pnutusdt-perpetual-contract--arteeba965f7836/).

Не посчитано (11): AIOZ singlerev-mw-macd-6h-813@AIOZ: terminal archive incomplete: bybit /v5/market/risk-limit: 10001 params error: symbol is closed or invalid; AIOZ singlerev-mw-macd-12h-472@AIOZ: terminal archive incomplete: bybit /v5/market/risk-limit: 10001 params error: symbol is closed or invalid; AIOZ singlerev-mw-rsi_revert-4h-924@AIOZ: terminal archive incomplete: bybit /v5/market/risk-limit: 10001 params error: symbol is closed or invalid; AIOZ mw-macd-4h-277: terminal archive incomplete: bybit /v5/market/risk-limit: 10001 params error: symbol is closed or invalid; AIOZ mw-macd-6h-170: terminal archive incomplete: bybit /v5/market/risk-limit: 10001 params error: symbol is closed or invalid; PNUT single1h-reverse-mw-rsi_revert-1h-879@PNUT: terminal archive incomplete: bybit /v5/market/risk-limit: 10001 params error: symbol is closed or invalid; PNUT singlerev-mw-rsi_revert-2h-4@PNUT: terminal archive incomplete: bybit /v5/market/risk-limit: 10001 params error: symbol is closed or invalid; PNUT single1h-reverse-mw-zscore-1h-1448@PNUT: terminal archive incomplete: bybit /v5/market/risk-limit: 10001 params error: symbol is closed or invalid; PNUT singlerev-mw-supertrend-2h-250@PNUT: terminal archive incomplete: bybit /v5/market/risk-limit: 10001 params error: symbol is closed or invalid; PNUT single1h-reverse-mw-ema_cross-1h-344@PNUT: terminal archive incomplete: bybit /v5/market/risk-limit: 10001 params error: symbol is closed or invalid; PNUT singlerev-mw-ema_cross-2h-406@PNUT: terminal archive incomplete: bybit /v5/market/risk-limit: 10001 params error: symbol is closed or invalid
