"""Report of the mass search (deep-screen.yml): what the bigger search found, next to the daily screen and the
demo's pinned roster, in plain words for the owner.

    python scripts/deep_report.py DEEP_BEST DAILY_BEST APPROVALS COMBOS DECOYS RUN_ID > research/deep/REPORT.md
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _load(path: str) -> dict:
    p = Path(path)
    try:
        return json.loads(p.read_text()) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def _rows(doc: dict) -> list[dict]:
    return [r for xs in (doc.get("coins") or {}).values() for r in xs or [] if isinstance(r, dict)]


def _coin(pair: str) -> str:
    return pair.split("/")[0]


def _num(v, nd: int = 1) -> str:
    try:
        return f"{float(v):.{nd}f}".replace(".", ",")
    except (TypeError, ValueError):
        return "–"


def _line(r: dict) -> str:
    a, b = r.get("A") or {}, r.get("B") or {}
    mark = "✓" if r.get("beats_luck") else "нет"
    return (f"| {_coin(r.get('pair', '?'))} | {r.get('name', r.get('strategy', '?'))} {r.get('timeframe', '')} | "
            f"{_num(r.get('cagr'))} % | {_num(a.get('dd'))} % | {_num(a.get('pf'), 2)} | {_num(a.get('tpm'))} | "
            f"{_num(b.get('net'))} % | {_num(r.get('luck'), 2)} | {_num(r.get('desk_score'), 2)} | {mark} |")


HEAD = ("| Монета | Правило | Доход в год | Худшая просадка | Прибыль ÷ убытки | Сделок в месяц | "
        "Последние 3 месяца | Случайных копий выше (на копию) | Надёжность × доход | Галочка |",
        "|---|---|---|---|---|---|---|---|---|---|")


def report(deep: dict, daily: dict, approvals: dict, combos: str, decoys: str, run_id: str) -> str:
    st, dst = deep.get("stats") or {}, daily.get("stats") or {}
    approved = approvals.get("approved") or {}
    champions = dict(approved)
    champ_rows = [r for r in _rows(approvals) if r.get("id") in set(approved.values())]
    bar = min((float(r.get("desk_score") or 0) for r in champ_rows), default=0.0)
    green = sorted((r for r in _rows(deep) if r.get("beats_luck")), key=lambda r: -float(r.get("desk_score") or 0))
    new = [r for r in green if r.get("pair") not in champions]
    level = [r for r in new if float(r.get("desk_score") or 0) >= bar]
    out = [
        "# Массовый поиск стратегий, похожих на чемпионов",
        "",
        f"Прогон {run_id or '–'}, {deep.get('created', '–')}. Только исследование: ничего не торгует, сервер не меняется.",
        "",
        f"Тот же поиск, что в ежедневном отборе (10 правил на свечах 2–12 часов, семь проверок, сравнение со случайными "
        f"копиями истории), но вариантов параметров на монету {combos} вместо 500, случайных копий {decoys} вместо 3.",
        "",
        "| | Массовый поиск | Ежедневный отбор |",
        "|---|---|---|",
        f"| Монет просмотрено | {st.get('crypto_screened', '–')} | {dst.get('crypto_screened', '–')} |",
        f"| Проверено бэктестов | {st.get('evaluated', '–')} | {dst.get('evaluated', '–')} |",
        f"| Прошли семь проверок | {st.get('passed_seven', '–')} | {dst.get('passed_seven', '–')} |",
        f"| Случайная копия проходит (на копию) | {st.get('decoy_survivors_per_copy', '–')} | {dst.get('decoy_survivors_per_copy', '–')} |",
        f"| С галочкой «✓ прошла» | {st.get('accepted', '–')} на {st.get('coins_beating_luck', '–')} монетах | "
        f"{dst.get('accepted', '–')} на {dst.get('coins_beating_luck', '–')} монетах |",
        "",
        "## Чемпионы демо в массовом поиске",
        "",
        *HEAD,
    ]
    for pair in sorted(champions):
        xs = sorted((r for r in _rows(deep) if r.get("pair") == pair), key=lambda r: -float(r.get("desk_score") or 0))
        g = [r for r in xs if r.get("beats_luck")]
        if g or xs:
            out.append(_line((g or xs)[0]))
        else:
            out.append(f"| {_coin(pair)} | ничего не прошло семь проверок | | | | | | | | нет |")
    out += ["", f"## Новые монеты на уровне чемпионов (надёжность × доход ≥ {_num(bar, 2)}, как у самого слабого из них)", ""]
    out += [*HEAD, *(_line(r) for r in level[:40])] if level else ["Нет."]
    rest = [r for r in new if r not in level]
    out += ["", "## Остальные новые стратегии с галочкой", ""]
    out += [*HEAD, *(_line(r) for r in rest[:40])] if rest else ["Нет."]
    out += ["",
            "Галочка здесь — то же правило, что в ежедневном отборе: стратегия входит в список, где случайные копии дают не "
            "больше 20 %. Это ещё не доказательство: следующий шаг — строгая перепроверка (200 случайных историй на монету, "
            "с поправкой на все монеты отбора). На демо ничего не попадает без решения владельца."]
    return "\n".join(out) + "\n"


def main() -> None:
    deep, daily, approvals, combos, decoys, run_id = sys.argv[1:7]
    sys.stdout.write(report(_load(deep), _load(daily), _load(approvals), combos, decoys, run_id))


if __name__ == "__main__":
    main()
