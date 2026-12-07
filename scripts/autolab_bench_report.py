"""Merge the shards of autolab-bench (screener/auto/bench.js) into research/auto/bench/{result.json,RESULT.md}.

    python scripts/autolab_bench_report.py work/bench research/auto/bench RUN_ID
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

LEVELS = ("very_strong", "strong", "candidate", "fail")


def merge(files: list[Path]) -> dict:
    out = {}
    for lab in ("old", "new"):
        t = {"tests": 0, "planned": 0, "unique": 0, "looks": 0, "cpu_s": 0.0, "wall_s": 0, "levels": dict.fromkeys(LEVELS, 0), "found": [], "assets": 0}
        for f in files:
            x = json.loads(f.read_text())
            y = x[lab]
            t["assets"] += len(x["assets"])
            for k in ("tests", "unique", "looks", "cpu_s", "planned"):
                t[k] += y.get(k) or 0
            t["wall_s"] = max(t["wall_s"], y.get("wall_s") or 0)
            for lv in LEVELS:
                t["levels"][lv] += y["levels"].get(lv, 0)
            t["found"] += y.get("found", [])
        good = t["levels"]["very_strong"] + t["levels"]["strong"]
        t["rates"] = {
            "strong_per_1000_tests": round(good / max(1, t["tests"]) * 1000, 3),
            "strong_per_cpu_hour": round(good / max(1e-9, t["cpu_s"] / 3600), 3),
            "candidates_per_1000_tests": round((good + t["levels"]["candidate"]) / max(1, t["tests"]) * 1000, 3),
            "tests_per_cpu_hour": round(t["tests"] / max(1e-9, t["cpu_s"] / 3600)),
            "unique_share": round(t["unique"] / max(1, t["tests"]), 4),
        }
        out[lab] = t
    return out


def table(r: dict) -> list[str]:
    o, n = r["old"], r["new"]
    rows = [
        ("Новых стратегий по плану (бюджет)", o["tests"], n.get("planned", n["tests"])),
        ("Экспериментов всего (с детьми, соседями, исправлениями)", o["tests"], n["tests"]),
        ("Уникальных", o["unique"], n["unique"]),
        ("Проверок на хвосте", o["looks"], n["looks"]),
        ("Процессор, часов", round(o["cpu_s"] / 3600, 2), round(n["cpu_s"] / 3600, 2)),
        ("Экспериментов на час процессора", o["rates"]["tests_per_cpu_hour"], n["rates"]["tests_per_cpu_hour"]),
        ("✓✓ очень сильных", o["levels"]["very_strong"], n["levels"]["very_strong"]),
        ("✓ сильных", o["levels"]["strong"], n["levels"]["strong"]),
        ("кандидатов", o["levels"]["candidate"], n["levels"]["candidate"]),
        ("Сильных на 1000 тестов", o["rates"]["strong_per_1000_tests"], n["rates"]["strong_per_1000_tests"]),
        ("Сильных на час процессора", o["rates"]["strong_per_cpu_hour"], n["rates"]["strong_per_cpu_hour"]),
    ]
    return ["| | Старая лаборатория | Автолаб |", "|---|---|---|"] + [f"| {a} | {b} | {c} |" for a, b, c in rows]


def main() -> None:
    src, dst, run = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else ""
    real = merge(sorted(src.rglob("real-*.json")))
    null = merge(sorted(src.rglob("null-*.json")))
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "result.json").write_text(json.dumps({"run": run, "real": real, "null": null}, ensure_ascii=False))
    md = ["# Старая и новая лаборатория на одних данных и одном бюджете", "",
          f"Прогон {run}. Каждая лаборатория получила одинаковое число новых стратегий на актив; обе судятся одним экзаменом "
          "на запечатанном хвосте истории (01.06.2025–30.11.2026). Старая — поиск, который нашёл чемпионов демо (screener/single.js); "
          "новая — Автолаб с учителем. Протокол: research/auto/protocol.json.", "",
          f"## Реальные свечи ({real['old']['assets']} активов)", "", *table(real), "",
          "## «Пустые» истории тех же активов (предсказуемость убрана)", "",
          "Всё, что здесь названо сильным, — ложное доказательство прибыльности.", "", *table(null), ""]
    found = [("старая", f) for f in real["old"]["found"]] + [("Автолаб", f) for f in real["new"]["found"]]
    if found:
        md += ["## Что прошло хвост на реальных свечах", "", "| Лаборатория | Актив | Логика | Уровень | Сделок | Доход | PF | Шанс везения |", "|---|---|---|---|---|---|---|---|"]
        for lab, f in found:
            h = f.get("h") or {}
            md.append(f"| {lab} | {f['pair'].split('/')[0]} | {f['desc'][:100]} | {f['level']} | {h.get('trades')} | {h.get('net')} % | {h.get('pf')} | {f.get('p_null')} |")
    (dst / "RESULT.md").write_text("\n".join(md) + "\n")


if __name__ == "__main__":
    main()
