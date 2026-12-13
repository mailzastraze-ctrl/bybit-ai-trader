"""Research only: research/atlas/TIMEMACHINE.md – Atlas run as of past dates on the year before each date, its choices
traded forward on what followed, against random configurations of the same catalogue (atlas/timemachine.go)."""
import json
import sys
from pathlib import Path
from statistics import mean, median


def fw(x, k):
    w = (x.get("forward") or x).get(k) if isinstance(x, dict) else None
    return None if not w else w["ret"]


def agg(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    return {"n": len(vals), "avg": round(mean(vals), 2), "median": round(median(vals), 2),
            "positive": round(100 * sum(v > 0 for v in vals) / len(vals), 1)}


def main(parts, dst):
    rows = []
    for p in parts:
        rows += json.loads(Path(p).read_text())["rows"]
    ok = [r for r in rows if not r.get("error")]
    picks = [p for r in ok for p in r["picks"]]
    passed = [p for p in picks if p["passed"]]
    rand = [x for r in ok for x in r["random"]]
    s = {"rows": len(rows), "errors": [f"{r['symbol']} {r.get('date')}: {r['error']}" for r in rows if r.get("error")][:20]}
    for name, group in (("atlas", picks), ("passed", passed), ("random", rand)):
        s[name] = {k: agg([fw(x, k) for x in group]) for k in ("m3", "m6", "now")}
    s["atlas_year"] = agg([100 * p["year"]["return"] for p in picks])
    s["atlas_q4"] = agg([100 * p["q4"]["return"] for p in picks])
    by = {}
    for r in ok:
        d = by.setdefault(r["date"], {"picks": [], "random": [], "coin": []})
        d["picks"] += r["picks"]
        d["random"] += r["random"]
        d["coin"].append(r["coin3m"])
    out = {"summary": s, "by_date": {d: {"atlas": agg([fw(p, "m3") for p in v["picks"]]),
                                         "random": agg([fw(x, "m3") for x in v["random"]]),
                                         "coin": round(mean(v["coin"]), 1) if v["coin"] else None} for d, v in sorted(by.items())}}
    Path(dst).with_suffix(".json").write_text(json.dumps(out, ensure_ascii=False))

    def coin(v):
        return "—" if v["coin"] is None else f"{v['coin']:+.0f} %"

    def cell(a):
        return "—" if not a else f"{a['avg']:+.1f} % (медиана {a['median']:+.1f} %, в плюсе {a['positive']:.0f} %, {a['n']})"
    md = ["# Машина времени: что выбрал бы Atlas раньше и что было потом", "",
          "Atlas запускается на прошлую дату по году до неё (его собственный поиск, Walk-Forward и экзамен Q4 без изменений). "
          "Всё, что он отдал бы, торгуется вперёд с этой даты на реальных свечах; рядом — случайные конфигурации того же каталога "
          "(«без выбора»). 1x, вся ставка, комиссии, проскальзывание и funding как в Atlas. Взгляда в будущее нет.", "",
          "| | Следующие 3 мес. | 6 мес. | До сегодня |", "|---|---|---|---|"]
    for name, title in (("atlas", "Выбор Atlas (все находки)"), ("passed", "Только «прошедшие» по Atlas"), ("random", "Случайные")):
        md.append(f"| {title} | {cell(s[name]['m3'])} | {cell(s[name]['m6'])} | {cell(s[name]['now'])} |")
    md += ["", f"Для сравнения: у находок Atlas за год до даты {cell(s['atlas_year'])}, в последнем квартале года {cell(s['atlas_q4'])}.", "",
           "| Дата | Выбор Atlas: следующие 3 мес. | Случайные | Монеты в среднем |", "|---|---|---|---|"]
    for d, v in out["by_date"].items():
        md.append(f"| {d} | {cell(v['atlas'])} | {cell(v['random'])} | {coin(v)} |")
    if s["errors"]:
        md += ["", "Не посчитано: " + "; ".join(s["errors"])]
    Path(dst).write_text("\n".join(md) + "\n")
    print("\n".join(md[:12]))


if __name__ == "__main__":
    main(sys.argv[1:-1], sys.argv[-1])
