# Архив исследовательских обёрток и снимков

Исходники доступны в [коммите до уборки](https://github.com/mailzastraze-ctrl/bybit-ai-trader/tree/1744dcfeaf308bd688c4180b9c28f57902b0fcf3). Из рабочего дерева удалены только перечисленные файлы. Указанный коммит остаётся в истории репозитория. Для восстановления одного файла можно выполнить `git restore --source=1744dcfeaf308bd688c4180b9c28f57902b0fcf3 -- путь`.

| Архивный путь | Назначение и где хранится результат |
|---|---|
| `.github/workflows/champion-comparable-retry.yml` | Повтор фиксированного набора после ошибок данных. [Сводка точных экзаменов](../research/quant-diagnostics/champion-threshold-2026-12-10.json). |
| `.github/workflows/top25-retry.yml` | Повтор был привязан к артефактам запуска 48282718253. [Исходный протокол и код основного экзамена](../research/top25-exam). |
| `.github/workflows/external-candidate-exam-dec02.yml` | Предварительный экзамен фиксированного списка от 2 декабря. [Сценарий для воспроизведения](../screener/external-candidate-exam.js) и [исходные данные экзамена](../research/market-audit-next). |
| `.github/workflows/frequency-exam.yml` | Шесть фиксированных добавлений XVG, LTC, SAND, PAXG, SLP, AAVE. Ни одно не улучшило портфель по всем критериям. Вместе они дали 1 247 сделок против 555 у базовой десятки, PF 1,784 против 2,220 и 2 ликвидации против 1 в исторической симуляции при 7×. [Прогон и артефакт frequency-portfolio](https://github.com/mailzastraze-ctrl/bybit-ai-trader/actions/runs/48409674128). |
| `.github/workflows/lab-probe.yml` | Разовый диагностический запуск проверки OIDC. Проверки лабораторий, которые используют доступ к серверу, остаются в своих workflow. |
| `docs/preview/console.txt`, `control-room-phone.png`, `control-room.png`, `hq-analysts.png`, `hq-mission.png`, `hq-overview.png`, `hq-person-ceo.png`, `hq-person-research.png`, `hq-person-trader.png`, `hq-research.png`, `hq-trading.png` | Генерируемые файлы `docs/preview/`, около 6,4 МиБ в рабочем дереве. Новый прогон сохраняет только лог ошибок как артефакт CI на неделю. [Исходные файлы](https://github.com/mailzastraze-ctrl/bybit-ai-trader/tree/1744dcfeaf308bd688c4180b9c28f57902b0fcf3/docs/preview). |

Запланированные лаборатории, торговые тесты, история сделок и результаты экзаменов продолжают обслуживать свои исходные сценарии. Изменения не переписывают историю Git.

## Разовые прогоны декабря

Обёртки завершённых запусков сняты с рабочего дерева. Их исходники доступны в [Git](https://github.com/mailzastraze-ctrl/bybit-ai-trader/tree/916c0caae2258a6b8a990d22864799b1a682729f/.github/workflows).

| Путь | Результат |
|---|---|
| `compare-two-years.yml` | Историческое сравнение фиксированных составов и плеч. [Запуск](https://github.com/mailzastraze-ctrl/bybit-ai-trader/actions/runs/48270991701) |
| `demo14-exact-gates.yml` | Замороженный исследовательский экзамен SOL, ETHFI и XRP. [Запуск](https://github.com/mailzastraze-ctrl/bybit-ai-trader/actions/runs/48367794157) |
| `demo14-guard-replay.yml` | Разовая перепроверка портфеля. Прогон завершился ошибкой. [Запуск](https://github.com/mailzastraze-ctrl/bybit-ai-trader/actions/runs/48367892174) |
| `demo14-native-parity.yml` | Сверка точных сигналов исследовательского и торгового движков. [Запуск](https://github.com/mailzastraze-ctrl/bybit-ai-trader/actions/runs/48355594370) |
| `demo14-preflight.yml` | Проверка экспериментальной конфигурации, закрытой для новых входов. [Запуск](https://github.com/mailzastraze-ctrl/bybit-ai-trader/actions/runs/48301802010) |
