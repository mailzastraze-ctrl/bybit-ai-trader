# Тень: виртуальная торговля и конвейер кандидатов — данные по 2026-12-19 15:00 UTC

Каждая стратегия торгует виртуально с часа своей заморозки (без отбора задним числом): 1x, весь кошелёк; группы A–C — один кошелёк, равные доли; группа D (весь пул) — средняя по её рецептам. Открытые позиции оценены по последнему закрытому часу. PF и доля выигрышей — только по закрытым сделкам; «BTC» — изменение цены BTC за те же часы, для сравнения.

| Группа | С | Стратегий | Доходность | BTC за то же время | Просадка | Сделок (откр.) | PF |
|---|---|---|---|---|---|---|---|
| 50 лучших по всей истории (критерии владельца) | 2026-12-13 16:00 | 50/50 | -0,2 % | -1,2 % | 2,0 % | 33 (8) | 0.49 |
| 25 лучших по последнему году | 2026-12-13 18:00 | 25/25 | -0,2 % | -1,5 % | 0,7 % | 12 (0) | 0.68 |
| текущий состав демо (виртуально) | 2026-12-13 16:00 | 10/10 | +0,4 % | -1,2 % | 1,5 % | 10 (0) | 1.4 |
| D: весь пул — кандидаты по истории | 2026-12-15 00:00 | 1024/1028 | -0,2 % в среднем | +3,4 % | — | 261 (73) | 0,55 |
| D: весь пул — контроль | 2026-12-15 00:00 | 2573/2580 | -0,3 % в среднем | +3,4 % | — | 643 (224) | 0,38 |

## Конвейер кандидатов

Правило выдвижения (записано 15.12.2026 до первой записи): PF ≥ 1,2 (и ≥ 0,5 × PF истории), ≥ 10 закрытых сделок в тени, доходность в тени > 0, просадка в тени ≤ 1,5 × просадки истории, средняя сделка в тени выше нуля с запасом в 1,5 своей погрешности (на случайных данных такое проходят 2 из 100). Выдвигаются только рецепты с правилом по истории (A — вся история, B — последний год, D — критерии владельца или «смесь»); у остальных рецептов пула правила нет, это контрольная группа. Решение о допуске к демо — только слово владельца.

Сейчас: в тени 1099, выдвинуто 0, отсеяно 0, контроль 2573 (из них прошли бы по одной тени — 0), в составе демо 10.

### Самопроверка

Месячной записи ещё нет: месяц считается, когда в нём есть хотя бы неделя записи.

- Выдвинутых с 30 днями после выдвижения ещё нет.

## Лучшие в тени

| # | Группа | Монета | ТФ | Стратегия | Статус | Вперёд | Сделок | PF | История: в год / год |
|---|---|---|---|---|---|---|---|---|---|
| 1 | C | DEXE | 4h | macd {"fast": 10, "slow": 56, "signal": 8, "zero": 1} | в составе | +6,2 % | 1 (0) | 99 | — / — |
| 2 | C | CORE | 4h | external_frozen {"model": "macd_adx", "fast": 6, "slow": 34, "signal": 8, "zero": 1, "adx": 18} | в составе | +2,6 % | 1 (0) | 99 | — / — |
| 3 | C | WAL | 4h | rsi_revert {"len": 5, "lower": 45, "upper": 55, "exitL": 55, "exitS": 45, "trend": 300} | в составе | +0,7 % | 2 (0) | 2,18 | — / — |
| 4 | C | 1000000MOG | 6h | ema_cross {"fast": 5, "slow": 56, "trend": 150} | в составе | +0,0 % | 0 (0) | — | — / — |
| 5 | C | ARPA | 1h | zscore {"len": 20, "entry": 3.5, "exit": 1.25} | в составе | +0,0 % | 0 (0) | — | — / — |
| 6 | C | BNB | 12h | macd {"fast": 6, "slow": 60, "signal": 10, "zero": 1} | в составе | +0,0 % | 0 (0) | — | — / — |
| 7 | C | RAYDIUM | 6h | rsi_revert {"len": 3, "lower": 30, "upper": 70, "exitL": 60, "exitS": 40, "trend": 200} | в составе | +0,0 % | 0 (0) | — | — / — |
| 8 | C | UMA | 4h | zscore {"len": 10, "entry": 2.75, "exit": 1.25} | в составе | +0,0 % | 0 (0) | — | — / — |
| 9 | C | SIGN | 1h | rsi_revert {"len": 5, "lower": 20, "upper": 80, "exitL": 55, "exitS": 45, "trend": 480} | в составе | -0,7 % | 2 (0) | 0,71 | — / — |
| 10 | C | MNT | 2h | external_frozen {"model": "macd_adx", "fast": 14, "slow": 34, "signal": 9, "zero": 1, "adx": 20} | в составе | -4,5 % | 4 (0) | 0,43 | — / — |
| 11 | D | NOT | 1h | supertrend {"len": 27, "mult": 5.25} | в тени | +36,2 % | 2 (0) | 99 | +70,4 % / +36,5 % |
| 12 | D | EGLD | 6h | supertrend {"len": 11, "mult": 4} | в тени | +19,4 % | 1 (0) | 99 | +47,6 % / +34,8 % |
| 13 | D | MEME | 12h | stoch {"k": 5, "smooth": 3, "dl": 2, "lo": 10, "hi": 90} | в тени | +16,4 % | 1 (0) | 99 | +148,1 % / +183,0 % |
| 14 | A | TAIKO | 2h | rsi_revert {"len": 29, "lower": 30, "upper": 70, "exitL": 45, "exitS": 55, "trend": 0} | в тени | +16,3 % | 1 (0) | 99 | +81,9 % / +99,3 % |
| 15 | D | EGLD | 12h | supertrend {"len": 39, "mult": 3.5} | в тени | +14,1 % | 1 (0) | 99 | +33,2 % / +40,4 % |
| 16 | D | MNT | 4h | macd {"fast": 8, "signal": 15, "slow": 16, "zero": 1} | в тени | +13,4 % | 1 (0) | 99 | +145,2 % / +54,7 % |
| 17 | D | JUP | 12h | stoch {"k": 18, "smooth": 3, "dl": 3, "lo": 20, "hi": 80} | в тени | +10,6 % | 0 (1) | — | +301,1 % / +251,9 % |
| 18 | D | REZ | 4h | bb_revert {"len": 30, "mult": 3.25} | в тени | +10,4 % | 1 (0) | 99 | +58,1 % / +61,7 % |
| 19 | D | MNT | 2h | macd {"fast": 23, "slow": 46, "signal": 13, "zero": 1} | в тени | +10,0 % | 1 (0) | 99 | +102,7 % / +48,8 % |
| 20 | A | ENA | 4h | ema_cross {"fast": 29, "slow": 152, "trend": 150} | в тени | +9,1 % | 0 (1) | — | +92,3 % / +66,7 % |
| 21 | D | RPL | 2h | ema_cross {"fast": 59, "slow": 108, "trend": 50} | в тени | +7,8 % | 1 (0) | 99 | +74,7 % / +47,8 % |
| 22 | D | ETHBTC | 4h | rsi_revert {"len": 8, "lower": 35, "upper": 65, "exitL": 80, "exitS": 20, "trend": 200} | в тени | +7,7 % | 0 (1) | — | +34,2 % / +26,8 % |
| 23 | D | NOT | 1h | ema_cross {"fast": 21, "slow": 72, "trend": 350} | в тени | +7,5 % | 1 (0) | 99 | +68,2 % / +49,8 % |
| 24 | D | RARE | 12h | rsi_revert {"len": 2, "lower": 10, "upper": 90, "exitL": 65, "exitS": 35, "trend": 0} | в тени | +7,5 % | 1 (0) | 99 | +129,2 % / +48,1 % |
| 25 | D | BAT | 2h | ema_cross {"fast": 54, "slow": 60, "trend": 200} | в тени | +7,1 % | 0 (1) | — | +27,1 % / +14,7 % |
| 26 | D | REZ | 4h | bb_revert {"len": 30, "mult": 3.25} | в тени | +7,0 % | 1 (0) | 99 | +49,1 % / +29,9 % |
| 27 | D | REZ | 2h | zscore {"len": 70, "entry": 3.25, "exit": 1} | в тени | +6,6 % | 1 (0) | 99 | +86,1 % / +109,6 % |
| 28 | D | AAVE | 1h | ema_cross {"fast": 37, "slow": 138, "trend": 300} | в тени | +6,4 % | 1 (0) | 99 | +43,3 % / +90,8 % |
| 29 | D | ENA | 4h | ema_cross {"fast": 40, "slow": 126, "trend": 200} | в тени | +6,4 % | 0 (1) | — | +70,3 % / +63,1 % |
| 30 | D | REZ | 1h | zscore {"len": 100, "entry": 3.5, "exit": 1} | в тени | +6,2 % | 1 (0) | 99 | +73,9 % / +154,4 % |
| 31 | D | REZ | 2h | zscore {"len": 60, "entry": 3.5, "exit": 1.5} | в тени | +6,1 % | 1 (0) | 99 | +41,2 % / +47,2 % |
| 32 | D | UNI | 4h | supertrend {"len": 5, "mult": 6} | в тени | +6,0 % | 1 (0) | 99 | +23,0 % / +35,4 % |
| 33 | D | RPL | 4h | ema_cross {"fast": 30, "slow": 46, "trend": 250} | в тени | +6,0 % | 1 (0) | 99 | +52,2 % / +59,8 % |
| 34 | A | ENA | 4h | ema_cross {"fast": 22, "slow": 120, "trend": 250} | в тени | +5,9 % | 0 (1) | — | +86,3 % / +73,2 % |
| 35 | D | VIRTUAL | 2h | supertrend {"len": 43, "mult": 3.5} | в тени | +5,7 % | 1 (0) | 99 | +69,3 % / +33,8 % |
| 36 | D | MOCA | 4h | zscore {"len": 30, "entry": 2.75, "exit": 1.25} | в тени | +5,5 % | 1 (0) | 99 | +96,9 % / +37,9 % |
| 37 | A | TAIKO | 12h | rsi_revert {"len": 9, "lower": 45, "upper": 55, "exitL": 55, "exitS": 45, "trend": 400} | в тени | +5,2 % | 0 (1) | — | +97,3 % / +65,6 % |
| 38 | D | MANTA | 1h | zscore {"len": 150, "entry": 2, "exit": 0} | в тени | +5,1 % | 3 (0) | 3,19 | +99,9 % / +153,0 % |
| 39 | A | ENA | 4h | ema_cross {"fast": 27, "slow": 124, "trend": 250} | в тени | +5,0 % | 0 (1) | — | +81,6 % / +45,0 % |
| 40 | D | 1000PEPE | 12h | ema_cross {"fast": 3, "slow": 180, "trend": 200} | в тени | +5,0 % | 0 (1) | — | +58,8 % / +41,0 % |
| 41 | D | REZ | 4h | bb_revert {"len": 28, "mult": 3} | в тени | +4,8 % | 2 (0) | 1,95 | +79,3 % / +41,7 % |
| 42 | D | ATOM | 4h | macd {"fast": 20, "slow": 58, "signal": 6, "zero": 1} | в тени | +4,8 % | 1 (0) | 99 | +42,1 % / +29,4 % |
| 43 | D | ACT | 2h | zscore {"len": 130, "entry": 2, "exit": 0.25} | в тени | +4,7 % | 1 (0) | 99 | +145,4 % / +108,7 % |
| 44 | D | MNT | 12h | macd {"fast": 6, "slow": 36, "signal": 18, "zero": 1} | в тени | +4,5 % | 1 (0) | 99 | +118,4 % / +89,3 % |
| 45 | D | RPL | 4h | ema_cross {"fast": 42, "slow": 44, "trend": 350} | в тени | +4,4 % | 1 (0) | 99 | +42,6 % / +58,3 % |
| 46 | D | RPL | 4h | ema_cross {"fast": 33, "slow": 42, "trend": 350} | в тени | +4,3 % | 1 (0) | 99 | +37,2 % / +22,0 % |
| 47 | D | MANTA | 1h | ema_cross {"fast": 42, "slow": 138, "trend": 250} | в тени | +3,9 % | 1 (0) | 99 | +49,3 % / +72,2 % |
| 48 | D | SPX | 2h | rsi_revert {"len": 26, "lower": 45, "upper": 55, "exitL": 50, "exitS": 50, "trend": 400} | в тени | +3,8 % | 2 (0) | 99 | +73,2 % / +22,6 % |
| 49 | D | LRC | 2h | rsi_revert {"len": 3, "lower": 10, "upper": 90, "exitL": 70, "exitS": 30, "trend": 100} | в тени | +3,4 % | 1 (0) | 99 | +20,4 % / +34,2 % |
| 50 | D | ATH | 4h | rsi_revert {"len": 4, "lower": 25, "upper": 75, "exitL": 55, "exitS": 45, "trend": 50} | в тени | +3,2 % | 1 (0) | 99 | +50,3 % / +24,0 % |

Не посчитано (11): AIOZ singlerev-mw-macd-6h-813@AIOZ: ENOENT: no such file or directory, open 'work/native/AIOZ_USDT_USDT__meta.json'; AIOZ singlerev-mw-macd-12h-472@AIOZ: ENOENT: no such file or directory, open 'work/native/AIOZ_USDT_USDT__meta.json'; AIOZ singlerev-mw-rsi_revert-4h-924@AIOZ: ENOENT: no such file or directory, open 'work/native/AIOZ_USDT_USDT__meta.json'; AIOZ mw-macd-4h-277: ENOENT: no such file or directory, open 'work/native/AIOZ_USDT_USDT__meta.json'; AIOZ mw-macd-6h-170: ENOENT: no such file or directory, open 'work/native/AIOZ_USDT_USDT__meta.json'; PNUT single1h-reverse-mw-rsi_revert-1h-879@PNUT: ENOENT: no such file or directory, open 'work/native/PNUT_USDT_USDT__meta.json'; PNUT singlerev-mw-rsi_revert-2h-4@PNUT: ENOENT: no such file or directory, open 'work/native/PNUT_USDT_USDT__meta.json'; PNUT single1h-reverse-mw-zscore-1h-1448@PNUT: ENOENT: no such file or directory, open 'work/native/PNUT_USDT_USDT__meta.json'; PNUT singlerev-mw-supertrend-2h-250@PNUT: ENOENT: no such file or directory, open 'work/native/PNUT_USDT_USDT__meta.json'; PNUT single1h-reverse-mw-ema_cross-1h-344@PNUT: ENOENT: no such file or directory, open 'work/native/PNUT_USDT_USDT__meta.json'; PNUT singlerev-mw-ema_cross-2h-406@PNUT: ENOENT: no such file or directory, open 'work/native/PNUT_USDT_USDT__meta.json'
