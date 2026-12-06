"""Single-asset champions, stage 2 verdicts (research/single/protocol.json): each pick of stage 1 (chosen on the
asset's early Binance history) on the same asset's Bybit years, which the search never saw.

    python scripts/single_report.py PICKS EXAM_REPORT OUT_MD [PRECISE_REPORT] [rev|split]

PRECISE_REPORT: the picks with a luck chance ≤ 5 % run again against 10 000 nulls (prehistory.yml, source single-top);
1 000 nulls cannot show a luck chance under 0.1 %, which the correction for ~300 checks needs. Their precise luck chance
replaces the first one; the correction still counts every judged pick.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prehistory_report import _day, _num, bh  # noqa: E402

# a row is judged once; the comparison below is by id (rows are dicts)

STRONG_P, CAND_P, MIN_TRADES, PF, Q = 0.01, 0.05, 20, 1.3, 0.1


def main() -> None:
    picks = json.loads(Path(sys.argv[1]).read_text())
    exam = json.loads(Path(sys.argv[2]).read_text())
    rows = [r for r in exam.get("rows") or [] if "single" in r.get("sources", [])]
    rev = len(sys.argv) > 5 and sys.argv[5] == "rev"
    split = len(sys.argv) > 5 and sys.argv[5] == "split"
    precise = {}
    if len(sys.argv) > 4 and Path(sys.argv[4]).exists():
        doc = json.loads(Path(sys.argv[4]).read_text())
        precise = {r["id"]: r for r in doc.get("rows") or [] if (r.get("prehistory") or {}).get("p_null") is not None}
        for r in rows:
            if r["id"] in precise:
                r["prehistory"] = precise[r["id"]]["prehistory"] | {"nulls_used": doc.get("nulls")}
    judged = [r for r in rows if (r.get("prehistory") or {}).get("status") == "ok"
              and (r["prehistory"].get("pre") or {}).get("trades", 0) >= MIN_TRADES and r["prehistory"].get("p_null") is not None]
    thr = bh([r["prehistory"]["p_null"] for r in judged], Q) if judged else -1
    judged_ids = {r["id"] for r in judged}
    for r in rows:
        pre, p = (r.get("prehistory") or {}).get("pre") or {}, (r.get("prehistory") or {}).get("p_null")
        ok = r["id"] in judged_ids
        if ok and (pre.get("net") or 0) > 0 and (pre.get("pf") or 0) >= PF and p <= STRONG_P:
            r["single"] = "✓✓ очень сильный" if p <= thr else "✓ сильный"
        elif ok and (pre.get("net") or 0) > 0 and p <= CAND_P:
            r["single"] = "~ кандидат"
        elif ok:
            r["single"] = "✗ не держится"
        else:
            r["single"] = "мало данных"
    n = len(judged)
    cnt = {k: sum(1 for r in rows if r["single"] == k) for k in ("✓✓ очень сильный", "✓ сильный", "~ кандидат", "✗ не держится", "мало данных")}
    title = ("# Одиночные чемпионы, обратное направление — итог" if rev else
             "# Одиночные чемпионы без ранней истории — итог" if split else "# Одиночные чемпионы — итог")
    chose = "его годам Bybit" if rev else "его годам Bybit до 01.12.2025" if split else "его ранней истории (Binance, до Bybit)"
    test = "ранней истории Binance" if rev else "последнем годе (12.2025–12.2026)" if split else "годах Bybit"
    out = [title, "",
           f"Шаг 1 ({picks.get('run_id')}) выбрал до 3 стратегий на каждом активе по {chose}. Шаг 2 (прогон {exam.get('run_id')}) "
           f"проверил каждую на {test} этого же актива, которых поиск не видел, против "
           f"{exam.get('nulls')} «пустых» копий истории" + (f" (лучшие {len(precise)} — ещё раз против 10 000 копий, чтобы шанс везения "
           "можно было измерить точнее 0,1 %)" if precise else "") + f". Проверено {n} стратегий на {len({r['pair'] for r in judged})} активах.", "",
           f"- **✓✓ очень сильный** — в плюсе, прибыль ÷ убытки ≥ 1,3, шанс везения ≤ 1 % и проходит поправку на число проверок: **{cnt['✓✓ очень сильный']}**;",
           f"- ✓ сильный — то же без поправки: {cnt['✓ сильный']} (одно везение дало бы около {_num(n * STRONG_P, 0)});",
           f"- ~ кандидат — в плюсе, шанс везения ≤ 5 %: {cnt['~ кандидат']} (везение — около {_num(n * CAND_P, 0)});",
           f"- ✗ не держится: {cnt['✗ не держится']}; мало сделок на Bybit: {cnt['мало данных']}.", "",
           ("| Актив | Стратегия | Bybit (выбор): доход в год / просадка | Ранняя история (проверка): период | Сделок | Доход в год | Прибыль ÷ убытки | "
            if rev else "| Актив | Стратегия | Bybit до 12.2025 (выбор): доход в год / просадка | Последний год (проверка): период | Сделок | Доход в год | Прибыль ÷ убытки | "
            if split else "| Актив | Стратегия | Ранняя история: доход в год / просадка | Bybit (проверка): период | Сделок | Доход в год | Прибыль ÷ убытки | ")
           + "Просадка | Шанс везения | Итог |", "|---|---|---|---|---|---|---|---|---|---|"]
    order = {"✓✓ очень сильный": 0, "✓ сильный": 1, "~ кандидат": 2, "✗ не держится": 3, "мало данных": 4}
    show = sorted((r for r in rows if order[r["single"]] <= 2), key=lambda r: (order[r["single"]], r["prehistory"]["p_null"]))
    for r in show:
        e, ph = r.get("early") or {}, r["prehistory"]
        pre = ph.get("pre") or {}
        out.append(f"| {r['pair'].split('/')[0]} | {r.get('name') or r['strategy']} {r['timeframe']} {'/'.join(str(v) for v in r['params'].values())}; "
                   f"стоп {r['exits']['sl']}" + (f", цель {r['exits']['tp']}" if r['exits'].get('tp') else "") + (f", трейлинг {r['exits']['tr']}" if r['exits'].get('tr') else "") +
                   f" | {_num(e.get('cagr'))} % / {_num(e.get('dd'))} % | {_day(ph.get('judged_from'))}–{_day(ph.get('to'))} | {pre.get('trades')} | "
                   f"{_num(pre.get('cagr'))} % | {_num(pre.get('pf'), 2)} | {_num(pre.get('dd'))} % | {('< 0,01' if ph['p_null'] < 0.0001 else _num(ph['p_null'] * 100, 2))} % | {r['single']} |")
    if not show:
        out.append("| – | ни одна стратегия не держится | | | | | | | | |")
    out += ["", "На демо ничего не попадает без решения владельца."]
    Path(sys.argv[3]).write_text("\n".join(out) + "\n")
    keep = ("id", "pair", "strategy", "name", "timeframe", "params", "exits", "early", "single")
    Path(sys.argv[3]).with_name("result.json").write_text(json.dumps({
        "picks_run": picks.get("run_id"), "exam_run": exam.get("run_id"), "judged": n, "counts": cnt, "bh_threshold": thr,
        "rows": [{k: r.get(k) for k in keep} | {"bybit": {k: (r.get("prehistory") or {}).get(k) for k in ("pre", "p_null", "judged_from", "to", "years")}}
                 for r in sorted(rows, key=lambda r: (order[r["single"]], (r.get("prehistory") or {}).get("p_null") or 1))]},
        ensure_ascii=False, separators=(",", ":")))
    print("\n".join(out[:40]))


if __name__ == "__main__":
    main()
