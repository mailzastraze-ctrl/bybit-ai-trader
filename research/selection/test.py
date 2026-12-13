"""Research only: which way of choosing strategies keeps earning AFTER the choice (owner, 13.12.2026: «стратегии которые
работают последний год тоже интересны … а стратегии что работали на протяжении 5 лет могли … сейчас тупо быть нерабочими,
тут нужен какой-то баланс»).

The time machine on the archive: research/stability/pool-all.json holds every archived recipe's 3-month blocks (the same
calendar blocks for all, counted back from the last complete day). At every block boundary T each rule chooses 25
recipes (at most 3 per coin) using ONLY the blocks before T; what counts is what the chosen ones earned in the block
after T (and in the two blocks after T). Rules:
  year      – the best last year: compounded return of the 4 blocks before T per their worst drawdown
  year_all4 – the last year with all 4 blocks positive, by return
  whole     – the whole history before T: share of positive blocks ≥ 70 % (≥ 6 blocks), then return per drawdown
  blend     – all 4 last blocks positive AND the older blocks ≥ 60 % positive (≥ 2 older blocks), by last-year return
  all       – every recipe that existed (what picking blindly gives)
Caveat written before the run: the archive's recipes were found by searches that saw much of this history, so every
level is flattered; the comparison BETWEEN rules is the point, and only forward records can confirm it.
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

PICKS, PER_COIN = 25, 3


def comp(rets):
    g = 1.0
    for r in rets:
        g *= 1 + r / 100
    return 100 * (g - 1)


def load(path):
    rows = json.loads(Path(path).read_text())["rows"]
    out = []
    for r in rows:
        bl = [b for b in r.get("blocks") or [] if len(b) >= 5]
        if bl:
            out.append({"id": r["id"], "pair": r["pair"], "tf": r["timeframe"], "strategy": r["strategy"],
                        "blocks": {b[0]: {"ret": b[1], "dd": b[2], "n": b[3], "partial": bool(b[4])} for b in bl}})
    return out


def choose(rows, dates, k, rule):
    """Rank with the blocks strictly before dates[k]; return [(score, row)]."""
    prior = dates[:k]
    cands = []
    for r in rows:
        hist = [r["blocks"][d] for d in prior if d in r["blocks"] and not r["blocks"][d]["partial"]]
        if dates[k] not in r["blocks"] or r["blocks"][dates[k]]["partial"] or len(hist) < 4:
            continue
        last = hist[-4:]
        yret, ydd, yn = comp([b["ret"] for b in last]), max(b["dd"] for b in last), sum(b["n"] for b in last)
        older = hist[:-4]
        if rule == "all":
            score = 0.0
        elif rule == "year":
            if yn < 8 or yret <= 0:
                continue
            score = yret / max(ydd, 3)
        elif rule == "year_all4":
            if yn < 8 or not all(b["ret"] > 0 for b in last):
                continue
            score = yret
        elif rule == "whole":
            if len(hist) < 6:
                continue
            share = sum(b["ret"] > 0 for b in hist) / len(hist)
            if share < 0.7:
                continue
            score = share * 1000 + comp([b["ret"] for b in hist]) / max(max(b["dd"] for b in hist), 3)
        elif rule == "blend":
            if len(older) < 2 or not all(b["ret"] > 0 for b in last) or sum(b["ret"] > 0 for b in older) / len(older) < 0.6:
                continue
            score = yret
        cands.append((score, r))
    if rule == "all":
        return cands
    cands.sort(key=lambda x: -x[0])
    out, per = [], Counter()
    for s, r in cands:
        if per[r["pair"]] >= PER_COIN:
            continue
        per[r["pair"]] += 1
        out.append((s, r))
        if len(out) == PICKS:
            break
    return out


def main(src, dst_dir):
    rows = load(src)
    seen = Counter(d for r in rows for d, b in r["blocks"].items() if not b["partial"])
    dates = sorted(d for d, c in seen.items() if c >= 50)  # the shared calendar blocks, not a recipe's partial first one
    rules = ["year", "year_all4", "whole", "blend", "all"]
    res = defaultdict(list)
    for k in range(4, len(dates)):
        for rule in rules:
            picks = choose(rows, dates, k, rule)
            if not picks:
                continue
            nxt = [r["blocks"][dates[k]]["ret"] for _, r in picks]
            two = [comp([r["blocks"][d]["ret"] for d in dates[k:k + 2]]) for _, r in picks
                   if all(d in r["blocks"] and not r["blocks"][d]["partial"] for d in dates[k:k + 2])] if k + 1 < len(dates) else []
            res[rule].append({"T": dates[k], "picked": len(picks), "next": round(sum(nxt) / len(nxt), 2),
                              "positive": round(100 * sum(x > 0 for x in nxt) / len(nxt), 1),
                              "median": round(sorted(nxt)[len(nxt) // 2], 2),
                              "next2": round(sum(two) / len(two), 2) if two else None,
                              "ids": [r["id"] for _, r in picks[:PICKS]] if rule != "all" else []})
    common = set.intersection(*(set(x["T"] for x in xs) for xs in res.values())) if res else set()
    summary = {}
    for rule, xs in res.items():
        cx = [x for x in xs if x["T"] in common]
        g = 1.0
        for x in xs:
            g *= 1 + x["next"] / 100
        summary[rule] = {"boundaries": len(xs), "avg_next": round(sum(x["next"] for x in xs) / len(xs), 2),
                         "avg_positive": round(sum(x["positive"] for x in xs) / len(xs), 1),
                         "rotating": round(100 * (g - 1), 1),
                         "beats_all": sum(1 for x in xs for a in res["all"] if a["T"] == x["T"] and x["next"] > a["next"]),
                         "common_boundaries": len(cx),
                         "common_avg_next": round(sum(x["next"] for x in cx) / len(cx), 2) if cx else None}
    out = {"source": src, "recipes": len(rows), "dates": dates, "picks": PICKS, "per_coin": PER_COIN,
           "summary": summary, "by_boundary": res}
    dst = Path(dst_dir)
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "result.json").write_text(json.dumps(out, ensure_ascii=False))
    name = {"year": "лучшие за последний год (доходность / просадка)", "year_all4": "последний год, все 4 квартала в плюсе",
            "whole": "вся история (≥ 70 % кварталов в плюсе)", "blend": "смесь: год весь в плюсе и раньше ≥ 60 % кварталов",
            "all": "все подряд (без отбора)"}
    md = ["# Какой способ отбора зарабатывает после выбора", "",
          f"Архив: {len(rows)} рецептов. На каждой границе квартала каждое правило выбирает {PICKS} рецептов (≤ {PER_COIN} на монету) "
          "только по кварталам до неё; считается доходность выбранных в следующем квартале (1x, весь кошелёк на рецепт).", "",
          "| Правило | Границ | В среднем за следующий квартал | На общих границах | Доля выбранных в плюсе | Лучше «всех подряд» | Ротация раз в квартал |",
          "|---|---|---|---|---|---|---|"]
    for rule in rules:
        s = summary.get(rule)
        if s:
            ca = "—" if s["common_avg_next"] is None else f"{s['common_avg_next']:+.1f} % ({s['common_boundaries']})"
            md.append(f"| {name[rule]} | {s['boundaries']} | {s['avg_next']:+.1f} % | {ca} | {s['avg_positive']:.0f} % | "
                      f"{s['beats_all']} из {s['boundaries']} | {s['rotating']:+.0f} % |")
    md += ["", "## По границам (средняя доходность выбранных в следующем квартале)", "",
           "| Граница | " + " | ".join(name[r].split(" (")[0] for r in rules) + " |", "|---" * (len(rules) + 1) + "|"]
    for d in dates[4:]:
        cells = []
        for rule in rules:
            x = next((x for x in res.get(rule, []) if x["T"] == d), None)
            cells.append("—" if not x else f"{x['next']:+.1f} % ({x['positive']:.0f} % в плюсе)")
        md.append(f"| {d} | " + " | ".join(cells) + " |")
    md += ["", "Оговорка (записана до прогона): рецепты архива найдены поисками, которые видели большую часть этой истории, "
           "поэтому уровни завышены у всех правил; смысл — в сравнении правил между собой. Подтвердить может только запись вперёд."]
    (dst / "REPORT.md").write_text("\n".join(md) + "\n")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "research/stability/pool-all.json",
         sys.argv[2] if len(sys.argv) > 2 else "research/selection")
