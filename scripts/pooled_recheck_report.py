"""Independent recheck of ChatGPT's one-wallet results (research/portfolio-pooled/recheck-protocol.json): RECHECK.md.

    python scripts/pooled_recheck_report.py DIR RUN_ID     # DIR: research/portfolio-pooled/recheck/*.json
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prehistory_report import _num  # noqa: E402

NAMES = {
    "bybit": "основной: свечи Bybit, 28.10.2023 — 05.12.2026",
    "binance": "цены экзаменов (Binance в годы Bybit), до 31.10.2026",
    "bybit_oct": "свечи Bybit, до 31.10.2026",
    "bybit_nocap": "свечи Bybit, без потолка ликвидности",
    "bybit_daycap": "свечи Bybit, потолок по среднему часу за сутки",
    "bybit_stress": "свечи Bybit, стресс: издержки ×2, потолок 2,5 %",
    "bybit_no_mnt": "свечи Bybit, без MNT",
}
SENS = {
    "sens_noimpact": "потолок 5 % часа, без влияния на цену",
    "sens_halfimpact": "потолок 5 % часа, влияние на цену ×0,5",
    "sens_cap10": "потолок 10 % часа",
    "sens_cap20_half": "потолок 20 % часа, влияние ×0,5",
    "sens_free": "без потолка и без влияния на цену (только комиссии и проскальзывание)",
}
KEY_LEVS = ["2", "3", "3.5", "7"]


def lev(by: dict, L: str) -> dict | None:
    for k, v in by.items():
        if math.isclose(float(k), float(L)):
            return v
    return None


def verdict(ours: dict | None, claim: dict) -> str:
    if not ours:
        return "нет расчёта"
    ratio = ours["final"] / claim["final"] if claim.get("final") else None
    ok = ratio is not None and 0.8 <= ratio <= 1.25 and ("maxdd" not in claim or abs(ours["maxdd"] - claim["maxdd"]) <= 3)
    return "сходится" if ok else "не сходится"


def cell(x: dict | None) -> str:
    if not x:
        return "—"
    return f"×{_num(x['final'], 2)}, просадка {_num(x['maxdd'])} %, ликв. {x['liquidations']}"


def main() -> None:
    d, run_id = Path(sys.argv[1]), sys.argv[2]
    proto = json.loads((d.parent / "recheck-protocol.json").read_text())
    claims = proto["claims"]
    docs = {k: json.loads((d / f"{k}.json").read_text()) for k in NAMES if (d / f"{k}.json").exists()}
    main_doc = docs.get("bybit") or {}
    mb = main_doc.get("by") or {}
    first = mb[sorted(mb, key=float)[0]] if mb else {}
    lines = ["# Перепроверка результатов ChatGPT на модели общего кошелька", "",
             f"Прогон {run_id}. Модель — `screener/pooled.js`: общий кошелёк, новый вход получает 1/N реализованного капитала, не больше "
             "свободной маржи; позиция не больше лимитов Bybit при этом плече и 5 % оборота Bybit за прошлый час; комиссии, проскальзывание, "
             "влияние на цену, фандинг Bybit. Ликвидация — по поддерживающей марже той ступени лимита риска, в которую попала позиция, по "
             "экстремуму свечи (цена сделки, а не Mark Price — строже). Состав и параметры 12 стратегий не менялись.", "",
             f"Основной вариант: окно {first.get('from_day', '—')} — {first.get('to_day', '—')}, стратегий {main_doc.get('n', '—')}"
             + (f", без данных: {', '.join(main_doc['missing'])}" if main_doc.get("missing") else "") + ".", "",
             "## Сравнение с цифрами ChatGPT", "",
             "| Плечо | ChatGPT | Наш расчёт (свечи Bybit) | Итог |", "|---|---|---|---|"]
    for L in KEY_LEVS:
        c = claims.get(L)
        if not c:
            continue
        o = lev(mb, L)
        cl = f"×{_num(c['final'], 2)}, просадка {_num(c['maxdd'])} %, ликв. {c['liquidations']}"
        extra = ""
        if o and "profit_factor" in c:
            extra = f"; PF {_num(o.get('profit_factor'), 2)} (у ChatGPT {_num(c['profit_factor'], 2)})"
        if o and "stop_beyond_liq" in c:
            extra += f"; стоп дальше ликвидации: {o.get('stop_beyond_liq')} входов (у ChatGPT {c['stop_beyond_liq']})"
        lines.append(f"| {float(L):g}x | {cl} | {cell(o)}{extra} | {verdict(o, c)} |")
    st = claims.get("stress_3.5")
    if st:
        o = lev((docs.get("bybit_stress") or {}).get("by") or {}, "3.5")
        lines.append(f"| 3.5x, стресс | ×{_num(st['final'], 2)}, просадка {_num(st['maxdd'])} %, PF {_num(st['profit_factor'], 2)} | "
                     f"{cell(o)}{'; PF ' + _num(o.get('profit_factor'), 2) if o else ''} | {verdict(o, st)} (стресс определён по-разному) |")
    nm = claims.get("no_mnt_3.5")
    if nm:
        o = lev((docs.get("bybit_no_mnt") or {}).get("by") or {}, "3.5")
        lines.append(f"| 3.5x, без MNT | ×{_num(nm['final'], 2)}, просадка {_num(nm['maxdd'])} % | {cell(o)} | {verdict(o, nm)} |")
    lines += ["", "## Откуда разница: варианты", "",
              "| Вариант | " + " | ".join(f"{float(L):g}x" for L in KEY_LEVS) + " |", "|---|" + "---|" * len(KEY_LEVS)]
    for k, name in NAMES.items():
        doc = docs.get(k)
        if not doc:
            continue
        by = doc["by"]
        lines.append(f"| {name} | " + " | ".join(cell(lev(by, L)) for L in KEY_LEVS) + " |")
    sens = {k: json.loads((d / f"{k}.json").read_text()) for k in SENS if (d / f"{k}.json").exists()}
    if sens:
        lines += ["", "## Чувствительность к допущениям о ликвидности (после зарегистрированных вариантов, в вердикт не входит)", "",
                  "| Допущение | " + " | ".join(f"{float(L):g}x" for L in KEY_LEVS) + " |", "|---|" + "---|" * len(KEY_LEVS)]
        for k, doc in sens.items():
            lines.append(f"| {SENS[k]} | " + " | ".join(cell(lev(doc["by"], L)) for L in KEY_LEVS) + " |")
    if mb:
        lines += ["", "## Основной вариант по всем плечам", "",
                  "| Плечо | Капитал × | Доход в год | Худшая просадка | Доход ÷ просадка | PF | Ликвидаций | Стоп дальше ликвидации | "
                  "Выше 1-й ступени лимита | Урезано лимитом Bybit | Урезано ликвидностью | Входов |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        levs = sorted(mb, key=float)
        best = max(levs, key=lambda L: ((mb[L].get("calmar") or -1e9), -float(L)))
        safe = [L for L in levs if mb[L]["liquidations"] == 0]
        top_safe = max(safe, key=float) if safe else None
        for L in levs:
            x = mb[L]
            mark = []
            if L == best:
                mark.append("баланс")
            if L == top_safe:
                mark.append("макс. без ликвидаций")
            lines.append(f"| {float(L):g}x{' ← ' + ', '.join(mark) if mark else ''} | ×{_num(x['final'], 2)} | {_num(x['cagr'])} % | "
                         f"{_num(x['maxdd'])} % | {_num(x.get('calmar'), 2)} | {_num(x.get('profit_factor'), 2)} | {x['liquidations']} | "
                         f"{x.get('stop_beyond_liq', 0)} | {x.get('higher_tier', 0)} | {x['capped_exchange']} | {x['capped_liquidity']} | {x['entries']} |")
        L35 = next((L for L in levs if math.isclose(float(L), 3.5)), None)
        per = (mb.get(L35) or {}).get("per") or []
        if per:
            lines += ["", "По стратегиям при 3.5x:", "",
                      "| Стратегия | Входов | Урезано ликвидностью | Доля позиции | Ликвидаций | Стоп дальше ликвидации | Прибыль в кошелёк, USDT |",
                      "|---|---|---|---|---|---|---|"]
            for p in sorted(per, key=lambda r: -r["pnl"]):
                lines.append(f"| {p['pair'].split('/')[0]} | {p['entries']} | {p['capped_liquidity']} | {round(p['median_size_used'] * 100)} % | "
                             f"{p.get('liquidations', 0)} | {p.get('stop_beyond_liq', 0)} | {p['pnl']} |")
        src = main_doc.get("strategies") or []
        if src:
            lines += ["", "Данные основного варианта: " + "; ".join(f"{s['pair'].split('/')[0]} {s['timeframe']} — {s['source']} до {s['data_to']}"
                                                              for s in src) + "."]
    lines += ["", "Плечо демо остаётся 2x: перепроверка ничего не меняет в торговле.", ""]
    (d.parent / "RECHECK.md").write_text("\n".join(lines), encoding="utf-8")
    summary = {"run": run_id, "variants": {k: {L: {f: lev(doc["by"], L).get(f) for f in ("final", "cagr", "maxdd", "calmar", "profit_factor",
                                                                                   "liquidations", "stop_beyond_liq", "entries")}
                                               for L in KEY_LEVS if lev(doc["by"], L)} for k, doc in {**docs, **sens}.items()}}
    (d.parent / "recheck.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
