"""The growth-optimal leverage on history (research/leverage-opt/protocol.json): RESULT.md and optimum.json.

    python scripts/leverage_optimum.py DIR RUN_ID     # DIR: result-<variant>-<window>.json of screener/leverage.js
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prehistory_report import _num  # noqa: E402

WINDOWS = ("full", "2024", "2025", "2026")
VARIANTS = {"all": "12 стратегий", "no_mnt": "без MNT"}


def summary(doc: dict) -> dict:
    pf = {float(k): v for k, v in (doc.get("portfolio") or {}).items()}
    if not pf:
        return {}
    star = max(pf, key=lambda L: pf[L]["final"] or 0)
    normal = [L for L, p in pf.items() if p["liquidations"] == 0 and p["maxdd"] <= 50 and not p["sleeves_wiped"]]
    return {"L_star": star, "L_normal": max(normal) if normal else None, "by": pf}


def main() -> None:
    d, run_id = Path(sys.argv[1]), sys.argv[2]
    res = {}
    for v in VARIANTS:
        for w in WINDOWS:
            f = d / f"result-{v}-{w}.json"
            if f.exists():
                res[(v, w)] = summary(json.loads(f.read_text()))
    full = res.get(("all", "full")) or {}
    grid = sorted(full.get("by") or {})
    years = [res[("all", w)]["L_normal"] for w in WINDOWS[1:] if res.get(("all", w)) and res[("all", w)].get("L_normal") is not None]
    cands = [x for x in (full.get("L_star") and full["L_star"] / 2, full.get("L_normal"), min(years) if years else None) if x]
    rec = max((L for L in grid if L <= min(cands)), default=grid[0] if grid else None) if cands else None
    lines = ["# Оптимальное плечо демо на истории — итог", "",
             f"Прогон {run_id}. Модель — как в тесте 7x (`research/leverage7/`): 12 стратегий, 1/12 капитала залогом, комиссии, фандинг Bybit, "
             "ликвидации по марже поддержания Bybit. «Оптимум по прибыли» — плечо с наибольшим итоговым капиталом (по Келли); "
             "«в норме» — без ликвидаций, просадка ≤ 50 %, ни одна стратегия не теряет ≥ 90 %.", ""]
    for v, name in VARIANTS.items():
        s = res.get((v, "full"))
        if not s:
            continue
        lines += [f"## {name}, 28.10.2023 — 31.10.2026", "", "| Плечо | Капитал × | Доход в год | Худшая просадка | Худший месяц | Ликвидаций | Доли ≥ 90 % потерь |",
                  "|---|---|---|---|---|---|---|"]
        for L in sorted(s["by"]):
            p = s["by"][L]
            mark = " ← оптимум по прибыли" if L == s["L_star"] else (" ← предел «в норме»" if L == s["L_normal"] else "")
            lines.append(f"| {L:g}x{mark} | ×{_num(p['final'], 2)} | {_num(p['cagr'])} % | {_num(p['maxdd'])} % | {_num(p['worst_month'])} % | "
                         f"{p['liquidations']} | {', '.join(x.split('/')[0] for x in p['sleeves_wiped']) or '—'} |")
        lines.append("")
    lines += ["## Устойчивость по годам", "", "| Вариант | Окно | Оптимум по прибыли | Предел «в норме» |", "|---|---|---|---|"]
    for (v, w), s in sorted(res.items()):
        if s:
            lines.append(f"| {VARIANTS[v]} | {'28.10.2023 — 31.10.2026' if w == 'full' else w} | {s['L_star']:g}x | "
                         f"{(str(round(s['L_normal'], 2)).rstrip('0').rstrip('.') + 'x') if s['L_normal'] else 'нет'} |")
    lines += ["", f"**Рекомендация по протоколу: {rec:g}x**" if rec else "**Рекомендация: нет плеча, которое проходит все условия.**",
              "— половина оптимума по прибыли (по Келли), но не выше предела «в норме» за весь период и за каждый год. "
              "История завышает преимущество стратегий (они отбирались на этих данных), а плечо выше истинного оптимума теряет больше, "
              "чем столько же ниже. Плечо демо меняется только по слову владельца."]
    (d / "RESULT.md").write_text("\n".join(lines) + "\n")
    (d / "optimum.json").write_text(json.dumps({"run": run_id, "recommended": rec,
        "summary": {f"{v}-{w}": {"L_star": s.get("L_star"), "L_normal": s.get("L_normal")} for (v, w), s in res.items() if s}}, ensure_ascii=False))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
