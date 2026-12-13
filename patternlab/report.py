"""Merge the pattern-lab jobs into research/patternlab/{leaders.json,REPORT.md} (research only, nothing trades)."""
import json
import sys
import time
from pathlib import Path


def pct(v, sign=True):
    if v is None:
        return "—"
    return (f"{v:+.1f}" if sign else f"{v:.1f}").replace(".", ",") + " %"


def num(v, d=2):
    return "—" if v is None else f"{v:.{d}f}".replace(".", ",")


def build(results):
    jobs, errors, leaders = [], [], []
    for f in sorted(Path(results).glob("*.json")):
        d = json.loads(f.read_text())
        if f.name.endswith(".error.json"):
            errors.append(d)
            continue
        jobs.append({k: d.get(k) for k in ("symbol", "interval", "digest", "trials", "added", "seconds", "rate",
                                            "seen_bytes", "strict", "history", "objective", "candidates")})
        for x in d.get("leaders", []):
            leaders.append({"symbol": d["symbol"], "interval": d["interval"], "digest": d["digest"], **x})

    checks = []
    for f in sorted(Path(results).glob("*.selfcheck.txt")):
        try:
            checks.append(json.loads(f.read_text().strip().splitlines()[-1]))
        except (ValueError, IndexError):
            pass

    def key(x):
        h, o = x.get("holdout") or {}, x.get("owner") or {}
        # Selection decides the order; the holdout and the owner's view are shown, never used to pick.
        return (x.get("level", 0), x.get("score") or -9)
    leaders.sort(key=key, reverse=True)
    best = {}
    for x in leaders:
        best.setdefault((x["symbol"], x["interval"]), x)
    return {"generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "jobs": jobs, "errors": errors,
            "trials": sum(j["trials"] or 0 for j in jobs), "added": sum(j["added"] or 0 for j in jobs),
            "state_bytes": sum(j["seen_bytes"] or 0 for j in jobs), "strict": sum(j["strict"] or 0 for j in jobs),
            "objective": next((j["objective"] for j in jobs if j.get("objective")), None),
            "candidates": sum(j.get("candidates") or 0 for j in jobs),
            "confirmed": sum(1 for x in leaders if x.get("tier") == "CONFIRMED"),
            "leaders": leaders[:200], "best_per_job": list(best.values()),
            "kernel": {"checks": len(checks), "identical": all(c.get("identical") for c in checks) if checks else None,
                       "speedup": round(sorted(c["speedup"] for c in checks)[len(checks) // 2], 2) if checks else None}}


def render(p):
    w = []
    w.append("# Лаборатория паттернов (Pattern Engine 6.0) — итог прогона")
    w.append("")
    n = lambda v: f"{v:,}".replace(",", " ")  # noqa: E731
    w.append(f"Пар монета × таймфрейм: {len(p['jobs'])}; проверено правил всего {n(p['trials'])}, за этот прогон {n(p['added'])}; "
             f"память проверенных правил {num(p['state_bytes'] / 1e6, 1)} МБ; строгих {p['strict']}.")
    k = p.get("kernel") or {}
    if k.get("checks"):
        w.append(f"Быстрое ядро: результаты совпадают с движком {'во всех' if k['identical'] else 'НЕ во всех'} {k['checks']} проверках, "
                 f"в {num(k['speedup'], 1)} раза быстрее (медиана).")
    w.append("")
    if p.get("objective") == "owner-v1":
        w.append(f"Цель поиска — критерии владельца (`patternlab/owner.py`): каждый квартал истории до проверки, ≥ 75 % кварталов в плюсе, "
                 f"сильный последний год, просадка, частота, издержки ×2, соседние параметры. Последние 3 месяца закрыты и проверяют лидеров. "
                 f"Кандидатов {p['candidates']}, подтверждено закрытыми 3 месяцами {p['confirmed']}.")
    else:
        w.append("Отбор — на обучении и трёх блоках отбора (первые 80 % снимка). Последние 20 % (holdout) в поиске не участвуют: "
                 "они и вся история по кварталам показаны для лидеров после отбора, только для проверки.")
    w.append("")
    w.append("## Лучший на каждой паре")
    w.append("")
    w.append("| Пара | Уровень | Правило | До проверки: сделок/мес, прибыль/убыток | Проверка: сделок, PF, доходность | Год | 3 мес. | Кварталов в плюсе |")
    w.append("|---|---|---|---|---|---|---|---|")
    for x in p["best_per_job"]:
        s, h, o = x["selection"], x["holdout"], x["owner"]
        w.append(f"| {x['symbol']} {x['interval']}m | {x['tier']} | {x['rule'].replace('|', '·')} | {num(s['trades_month'], 1)}, {num(s['worst_block_pf'])} | "
                 f"{h['trades']}, {num(h['pf'])}, {pct(h['growth'])} | {pct(o['year']['ret'])} | {pct(o['q']['ret'])} | "
                 f"{o['positive_blocks']} из {o['whole_blocks']} |")
    if p["errors"]:
        w.append("")
        w.append("## Ошибки")
        for e in p["errors"]:
            w.append(f"- {e.get('symbol')} {e.get('interval')}: {e.get('error')}")
    return "\n".join(w) + "\n"


if __name__ == "__main__":
    res, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    p = build(res)
    (out / "leaders.json").write_text(json.dumps(p, ensure_ascii=False, separators=(",", ":")))
    (out / "REPORT.md").write_text(render(p))
    print("PATTERNLAB", len(p["jobs"]), "jobs", p["trials"], "rules", len(p["errors"]), "errors")
