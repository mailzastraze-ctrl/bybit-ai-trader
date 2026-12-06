"""ChatGPT's 7 candidates – the verdicts of the independent recheck (research/candidates/protocol.json).

    python scripts/candidates_report.py WORK_DIR OUT_DIR RUN_ID

WORK_DIR holds the exam outputs of screener/prehistory.js: clean.json (every candle before 01.01.2024 – the clean window)
and full.json (the whole Bybit window, ChatGPT's selection years included: comparison only). OUT_DIR gets RESULT.md and result.json; collection.json keeps every candidate with its
status (the research collection).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prehistory_report import _day, _num, bh  # noqa: E402

Q = 0.1
ORDER = {"сопоставим с демо": 0, "сильный кандидат": 1, "не держится": 2, "наблюдение": 3}


def load(path: Path) -> dict:
    out = {}
    if not path.exists():
        return out
    for job in json.loads(path.read_text()).get("jobs") or []:
        for r in job.get("results") or []:
            out[r["id"]] = r
    return out


def fine(r: dict | None, trades: int, p: float) -> bool:
    if not r or r.get("status") != "ok" or r.get("p_null") is None:
        return False
    pre = r.get("pre") or {}
    return (pre.get("trades") or 0) >= trades and (pre.get("net") or 0) > 0 and (pre.get("pf") or 0) >= 1.3 and r["p_null"] <= p


def main() -> None:
    work, out, run_id = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    cfgs = json.loads(Path("research/candidates/configs.json").read_text())
    clean, full, bybit = load(work / "clean.json"), load(work / "full.json"), load(work / "bybit.json")
    rows = []
    for c in cfgs:
        cr = clean.get(c["id"])
        ok = cr and cr.get("status") == "ok" and ((cr.get("pre") or {}).get("trades") or 0) >= 20 and cr.get("p_null") is not None
        rows.append({**c, "clean": cr, "full": full.get(c["id"]), "bybit": bybit.get(c["id"]), "clean_result": cr if ok else None})
    # the correction counts every candidate with a clean window long enough to judge
    judged = [r for r in rows if r["clean_result"]]
    thr = bh([r["clean_result"]["p_null"] for r in judged], Q) if judged else -1
    for r in rows:
        cr = r["clean_result"]
        if cr is None:
            r["verdict"] = "наблюдение"
        elif fine(cr, 30, 0.001) and cr["p_null"] <= thr:
            r["verdict"] = "сопоставим с демо"
        elif fine(cr, 20, 0.01) and cr["p_null"] <= thr:
            r["verdict"] = "сильный кандидат"
        else:
            r["verdict"] = "не держится"
    rows.sort(key=lambda r: (ORDER[r["verdict"]], (r["clean_result"] or {}).get("p_null") or 1))

    def cell(r: dict | None) -> str:
        if not r or r.get("status") != "ok":
            return "нет данных" if not r else ("мало истории" if r.get("status") == "short" else r.get("status") or "—")
        pre = r.get("pre") or {}
        p = r.get("p_null")
        return (f"{_day(r.get('judged_from'))}–{_day(r.get('to'))}: {pre.get('trades')} сделок, {_num(pre.get('cagr'))} % в год, "
                f"PF {_num(pre.get('pf'), 2)}, просадка {_num(pre.get('dd'))} %, везение {_num((p or 0) * 100, 2)} %")
    counts = {k: sum(1 for r in rows if r["verdict"] == k) for k in ORDER}
    lines = ["# Кандидаты ChatGPT — независимая перепроверка", "",
             f"Прогон {run_id}. Параметры — ровно как даны, ничего не подбиралось. ChatGPT выбирал на 2024–2025 и проверял на 2026 среди "
             "791 200 конфигураций, поэтому эти годы для них не доказательство. Чистое окно — все свечи актива до 01.01.2024, которых его "
             "поиск не видел (тот же актив на Binance, 1h; 2h–12h собраны из них). Мерило — 10 000 «пустых» копий того же окна.", "",
             f"- **сопоставим с демо** (≥ 30 сделок, в плюсе, прибыль ÷ убытки ≥ 1,3, везение ≤ 0,1 %, поправка на 7): **{counts['сопоставим с демо']}**;",
             f"- сильный кандидат (≥ 20 сделок, везение ≤ 1 %): {counts['сильный кандидат']};",
             f"- не держится: {counts['не держится']}; наблюдение (нет чистого окна): {counts['наблюдение']}.", "",
             "| Актив | Стратегия | Чистое окно: до 2024 | Годы Bybit, цены Binance (здесь выбирал ChatGPT) | Годы Bybit, свечи и фандинг Bybit | Итог |",
             "|---|---|---|---|---|---|"]
    for r in rows:
        x = r["exits"]
        lines.append(f"| {r['pair'].split('/')[0]} | {r['name']} {r['timeframe']} {'/'.join(str(v) for v in r['params'].values())}; стоп {x['sl']}"
                     + (f", цель {x['tp']}" if x.get("tp") else "") + (f", трейлинг {x['tr']}" if x.get("tr") else "")
                     + f" | {cell(r['clean'])} | {cell(r['full'])} | {cell(r['bybit'])} | {r['verdict']} |")
    lines += ["", "Все семь записываются в тени с 07.12.2026 (запись вперёд без сделок): для MNT и BONK это единственное чистое "
              "доказательство. На демо — только «сопоставим с демо» (условие владельца от 07.12 00:11)."]
    out.mkdir(parents=True, exist_ok=True)
    (out / "RESULT.md").write_text("\n".join(lines) + "\n")
    keep = ("id", "pair", "strategy", "name", "timeframe", "params", "exits", "source", "verdict")
    doc = {"run": run_id, "bh_threshold": thr, "counts": counts,
           "rows": [{k: r.get(k) for k in keep} | {w: {k: (r[w] or {}).get(k) for k in ("status", "pre", "p_null", "judged_from", "to", "years")}
                                                    for w in ("clean", "full", "bybit")} for r in rows]}
    (out / "result.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    (out / "collection.json").write_text(json.dumps({"updated": run_id, "strategies": [
        {k: r.get(k) for k in ("id", "pair", "strategy", "timeframe", "params", "exits", "source", "verdict")} | {"shadow": True}
        for r in rows]}, ensure_ascii=False, indent=1) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
