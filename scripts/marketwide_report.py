"""Market-wide rule search, stage 2 verdicts (research/marketwide/protocol.json): each pick of stage 1 (the top-80 over
the recent Bybit years) against its result on the coins' early history, which the search never saw.

    python scripts/marketwide_report.py PICKS EXAM_REPORT OUT_MD [early|recent]

recent = the reverse search: picks chosen on the early history, examined on the recent Bybit years.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _num(v, nd: int = 1) -> str:
    try:
        return f"{float(v):.{nd}f}".replace(".", ",").replace("-", "−")
    except (TypeError, ValueError):
        return "–"


def verdict(f: dict | None) -> str:
    if not f or not f.get("coins"):
        return "нет данных"
    pt = f.get("portfolio_top") or {}
    ok = (pt.get("cagr") or 0) > 0 and f["profitable"] / f["coins"] >= 0.55 and f["p10"] / f["coins"] >= 0.2
    return "✓ держится" if ok else "✗ не держится"


def main() -> None:
    picks = json.loads(Path(sys.argv[1]).read_text()).get("picks") or []
    early = json.loads(Path(sys.argv[2]).read_text())
    mode = sys.argv[4] if len(sys.argv) > 4 else "early"
    reverse = mode == "recent"
    fam = {f["origin"]: f for f in early.get("families") or []}
    rows = []
    for p in picks:
        f = fam.get(p["id"])
        rows.append((p, f, verdict(f)))
    rows.sort(key=lambda r: (not r[2].startswith("✓"), -((r[1] or {}).get("portfolio_top") or {}).get("cagr", -1e9)))
    held = sum(1 for r in rows if r[2].startswith("✓"))
    if mode.startswith("new-"):
        where = "последних годах Bybit устоявшихся монет" if mode.endswith("recent") else "ранней истории устоявшихся монет (Binance, 2018–2023)"
        out = [f"# Поиск правил на новых активах — проверка на {where}", "",
               f"Шаг 1 выбрал {len(picks)} правил на новых активах (молодые монеты или акции Bybit); проверка (прогон {early.get('run_id')}) — "
               f"на {where}, которых этот поиск не видел. «Держится» — портфель топ-80 в плюсе, ≥ 55 % монет в плюсе и ≥ 20 % монет "
               "с шансом везения ≤ 10 % (одно везение — около 10 %).", "",
               f"**Держатся: {held} из {len(picks)}.**", "",
               "| Правило | Параметры | Новые активы: средний доход в год | Проверка: топ-80, доход в год | Худшая просадка | "
               "Монет в плюсе | Шанс везения ≤ 10 % | Итог |", "|---|---|---|---|---|---|---|---|"]
    elif reverse:
        out = ["# Обратный поиск правил для всего рынка — итог", "",
               f"Шаг 1 выбрал {len(picks)} правил по ранней истории всех монет (Binance, 2018–2023); шаг 2 (прогон {early.get('run_id')}) "
               "проверил их на последних годах Bybit, которых этот поиск не видел. «Держится» — портфель топ-80 в плюсе, ≥ 55 % монет "
               "в плюсе и ≥ 20 % монет с шансом везения ≤ 10 % (одно везение — около 10 %).", "",
               f"**Держатся на последних годах Bybit: {held} из {len(picks)}.**", "",
               "| Правило | Параметры | Ранняя история: средний доход в год на монету | Bybit 2024–2026: топ-80, доход в год | Худшая просадка | "
               "Монет в плюсе | Шанс везения ≤ 10 % | Итог |", "|---|---|---|---|---|---|---|---|"]
    else:
        out = ["# Поиск правил для всего рынка — итог", "",
               f"Шаг 1 выбрал {len(picks)} правил по последним годам Bybit на топ-80; шаг 2 (прогон {early.get('run_id')}) проверил их "
               "на ранней истории монет (Binance до Bybit), которую поиск не видел. «Держится» — портфель топ-80 в плюсе, ≥ 55 % монет "
               "в плюсе и ≥ 20 % монет с шансом везения ≤ 10 % (одно везение — около 10 %).", "",
               f"**Держатся на ранней истории: {held} из {len(picks)}.**", "",
               "| Правило | Параметры | Bybit 2024–2026: средний доход в год на монету | Ранняя история: топ-80, доход в год | Худшая просадка | "
               "Монет в плюсе | Шанс везения ≤ 10 % | Итог |", "|---|---|---|---|---|---|---|---|"]
    for p, f, v in rows:
        f = f or {}
        pt = f.get("portfolio_top") or {}
        n = f.get("coins") or 0
        out.append(f"| {p.get('name')} {p['timeframe']} | {'/'.join(str(x) for x in p['params'].values())}; стоп {p['exits']['sl']}, "
                   f"цель {p['exits']['tp'] or 'нет'}, трейлинг {p['exits']['tr'] or 'нет'} | {_num(p['stage1'].get('mean_cagr'))} % | "
                   f"{_num(pt.get('cagr'))} % | {_num(pt.get('dd'))} % | {f.get('profitable', '–')} из {n} | {f.get('p10', '–')} из {n} | {v} |")
    out += ["", "Для сравнения — тень MACD 12h (research/shadow/): на ранней истории её основной вариант дал +19 % в год на топ-80 при "
            "просадке 15 %. На демо ничего не попадает без решения владельца."]
    Path(sys.argv[3]).write_text("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
