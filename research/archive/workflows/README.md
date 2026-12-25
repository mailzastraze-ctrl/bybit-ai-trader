# Ручное воспроизведение архивных поисков

Пять прежних определений GitHub Actions сохранены здесь для воспроизведения истории. GitHub их не регистрирует. Atlas использует архивный сервер и локальный CLI. Два прежних исторических Atlas workflow предназначены для ручного запуска.

Для Автолаба используйте `node screener/auto/cycle.js local --state STATE --data DATA --report REPORT --budget N --cycles 1` с явным положительным N. Для Pattern Lab используйте `python patternlab/lean.py SYMBOL INTERVAL --state STATE --out OUT --budget N` с тем же ограничением. Для Atlas запустите `go run . -cli SYMBOL -budget N` из `atlas/` с явным списком инструментов и бюджетом на контракт.

Search3 и Flow запускаются по явному списку зарегистрированных ID через `node research/archive/workflows/replay.js search3|flow N INPUT OUTPUT CONFIG_ID[,ID] [FLOW_SYMBOL]`. Search3 принимает архивную панель и считает один реальный сценарий. Для Flow INPUT — архивный рабочий каталог, OUTPUT — JSON, а FLOW_SYMBOL — один контракт.

Intraday запускается из корня через `PYTHONPATH=. python research/archive/workflows/replay_intraday.py --budget N --listing LISTING --cache CACHE --out OUT.json --config 'KEY'`. Для нескольких рецептов повторите `--config`. Расчёт использует окна поиска и валидации.

Точечные прогоны архивных движков служат диагностике. Для допуска используются действующие независимые проверки.
