"""Research only: rank every archived recipe by the owner's criteria (13.12.2026) – merges the per-asset pool results.

A recipe is a «кандидат по критериям владельца» when its verdict is green (whole history, last year, last 3 months,
≥ 70 % of 3-month blocks positive, ≥ 1.5 years), it stays positive with doubled costs over the whole history and the last
year, and it has enough trades to judge (≥ 30 in all, ≥ 6 in the last year). Ranking: share of positive blocks, then
return per unit of drawdown. Selection uses the same history it is measured on: a ranking, not a proof – only the
forward record (demo) can confirm a candidate, and admission to the demo stays the owner's word.
"""
import json
import sys
from pathlib import Path

ICON = {"green": "🟢", "yellow": "🟡", "red": "🔴"}


def pct(v, sign=True):
    if v is None:
        return "—"
    return (f"{v:+.1f}" if sign else f"{v:.1f}").replace(".", ",") + " %"


def candidate(r):
    s2 = r.get("stress2") or {}
    return (r["verdict"]["level"] == "green" and (s2.get("full") or {}).get("ret", -1) > 0
            and (s2.get("year") or {}).get("ret", -1) > 0 and r["full"]["n"] >= 30 and (r.get("year") or {}).get("n", 0) >= 6)


def key(r):
    f = r["full"]
    return (-(f.get("positiveShare") or 0), -(f.get("calmar") or 0))


def build(results_dir, approvals):
    roster = set(json.loads(Path(approvals).read_text()).get("approved", {}))
    rows, errors, assets, end = [], [], 0, None
    for f in sorted(Path(results_dir).glob("*.json")):
        if f.name.endswith(".error.json"):
            errors.append(json.loads(f.read_text()))
            continue
        d = json.loads(f.read_text())
        assets += 1
        end = end or d.get("end")
        errors += d.get("errors", [])
        rows += d.get("rows", [])
    for r in rows:
        r["in_roster"] = r["pair"] in roster
        r["candidate"] = candidate(r)
    rows.sort(key=key)
    cands = [r for r in rows if r["candidate"]]
    best, seen = [], set()
    for r in cands:
        if r["pair"] not in seen:
            seen.add(r["pair"])
            best.append(r)
    count = {lv: sum(r["verdict"]["level"] == lv for r in rows) for lv in ("green", "yellow", "red")}
    return {"end": end, "assets": assets, "recipes": len(rows), "count": count, "candidates": len(cands),
            "best_per_asset": best[:60], "top": cands[:150], "errors": errors[:200], "_rows": rows}


def compact(rows):
    """Every recipe, compact (13.12.2026): the shadow book's «last year» group and the test of selection rules need
    all recipes, not only the candidates (choosing among candidates would use the future)."""
    keep = ("ret", "dd", "n", "pf")
    out = []
    for r in rows:
        f, y, q = r.get("full") or {}, r.get("year") or {}, r.get("q") or {}
        out.append({"id": r["id"], "pair": r["pair"], "strategy": r["strategy"], "timeframe": r["timeframe"],
                    "params": r["params"], "exits": r["exits"], "first": r.get("first"), "level": r["verdict"]["level"],
                    "candidate": r["candidate"],
                    "full": {k: f.get(k) for k in (*keep, "cagr", "blocks", "positiveBlocks", "worstBlock")},
                    "year": {k: y.get(k) for k in keep}, "q": {k: q.get(k) for k in keep},
                    "s2year": ((r.get("stress2") or {}).get("year") or {}).get("ret"),
                    "blocks": [b[:4] + [b[5] if len(b) > 5 else 0] for b in r.get("blocks") or []]})
    return out


def render(p):
    out = [f"# Архив стратегий по критериям владельца — данные по {p['end']}", ""]
    w = out.append
    w(f"Проверено {p['recipes']} точных рецептов на {p['assets']} активах (каждый — один на своей монете, 1x, весь кошелёк, свечи и фандинг Bybit). "
      f"🟢 {p['count']['green']}, 🟡 {p['count']['yellow']}, 🔴 {p['count']['red']}. Кандидатов по критериям владельца: {p['candidates']} "
      "(🟢 + плюс при издержках ×2 за всю историю и за год, ≥ 30 сделок, ≥ 6 сделок за год).")
    w("")
    w("Важно: рецепты выбраны из истории, на которой здесь же и измерены, — это сортировка, а не доказательство. Подтвердить кандидата может только "
      "запись вперёд; допуск на демо — только словом владельца.")
    w("")
    w("## Лучший рецепт на каждом активе")
    w("")
    w("| Монета | ТФ | Стратегия | Кварталов в плюсе | Вся история: в год / просадка | Год: доходность / сделок | 3 мес. | Издержки ×2, год | В составе |")
    w("|---|---|---|---|---|---|---|---|---|")
    for r in p["best_per_asset"]:
        f, y, q, s2 = r["full"], r["year"] or {}, r["q"] or {}, r["stress2"]["year"] or {}
        w(f"| {r['coin']} | {r['timeframe']} | {r['strategy']} {json.dumps(r['params'], ensure_ascii=False)} | {f['positiveBlocks']} из {f['blocks']} | "
          f"{pct(f['cagr'])} / {pct(f['dd'], False)} | {pct(y.get('ret'))} / {y.get('n', 0)} | {pct(q.get('ret'))} | {pct(s2.get('ret'))} | {'да' if r['in_roster'] else ''} |")
    w("")
    if p["errors"]:
        w(f"Не посчитано: {len(p['errors'])} (первые: " + "; ".join(f"{e.get('pair')}: {e.get('error')}" for e in p["errors"][:8]) + ").")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    res, approvals, dst = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    pool = build(res, approvals)
    rows = pool.pop("_rows")
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "pool.json").write_text(json.dumps(pool, ensure_ascii=False))
    (dst / "pool-all.json").write_text(json.dumps({"end": pool["end"], "rows": compact(rows)}, ensure_ascii=False,
                                                  separators=(",", ":")))
    (dst / "POOL.md").write_text(render(pool))
    print("POOL", pool["recipes"], "recipes", pool["candidates"], "candidates", len(pool["best_per_asset"]), "assets")
