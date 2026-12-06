"""Report of the prehistory exam (prehistory.yml; research/prehistory/protocol.json) in plain words for the owner.

    python scripts/prehistory_report.py CONFIGS RAW_DIR OUT_DIR RUN_ID NULLS [early|recent]
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

MIN_TRADES = 10
CONFIRM_P, HOLD_P, CONFIRM_PF, STRICT_Q = 0.05, 0.2, 1.2, 0.1


def _num(v, nd: int = 1) -> str:
    try:
        return f"{float(v):.{nd}f}".replace(".", ",").replace("-", "−")
    except (TypeError, ValueError):
        return "–"


def _day(ms) -> str:
    try:
        return datetime.fromtimestamp(ms / 1000, UTC).strftime("%m.%Y")
    except (TypeError, ValueError, OSError):
        return "–"


def verdict(r: dict) -> str:
    if not r or r.get("status") in (None, "nodata"):
        return "нет ранней истории"
    if r["status"] == "short":
        return "ранней истории меньше года"
    if r["status"] != "ok":
        return "ошибка"
    pre, p = r.get("pre") or {}, r.get("p_null")
    if (pre.get("trades") or 0) < MIN_TRADES:
        return "мало сделок"
    net, pf = pre.get("net") or 0, pre.get("pf") or 0
    if p is not None and net > 0 and pf >= CONFIRM_PF and p <= CONFIRM_P:
        return "✓ подтверждена"
    if p is not None and net > 0 and p <= HOLD_P:
        return "~ держится"
    return "✗ не держится"


def bh(ps: list[float], q: float) -> float:
    s, m, thr = sorted(ps), len(ps), -1.0
    for k in range(1, m + 1):
        if s[k - 1] <= k / m * q:
            thr = s[k - 1]
    return thr


def build(configs: list[dict], raw_dir: Path, run_id: str, nulls: str, window: str = "early") -> dict:
    res: dict[str, dict] = {}
    cover: dict[str, dict] = {}
    for f in sorted(raw_dir.rglob("prehistory-*.json")):
        for job in json.loads(f.read_text()).get("jobs") or []:
            for r in job.get("results") or []:
                res[r["id"]] = r
    for f in sorted(raw_dir.rglob("coverage-*.json")):
        for c in json.loads(f.read_text()):
            cover[c["pair"]] = c
    rows = []
    for c in configs:
        r = res.get(c["id"]) or {"status": "nodata"}
        rows.append(c | {"prehistory": r, "verdict": verdict(r), "coverage": {k: v for k, v in (cover.get(c["pair"]) or {}).items()
                                                                             if k in ("ok", "why", "source", "first", "bars", "cutoff")}})
    def is_judged(x: dict) -> bool:
        return (x["prehistory"].get("status") == "ok" and (x["prehistory"].get("pre") or {}).get("trades", 0) >= MIN_TRADES
                and x["prehistory"].get("p_null") is not None)
    cross = [x for x in rows if "cross" in x.get("sources", [])]
    rows = [x for x in rows if "cross" not in x.get("sources", [])]
    judged = [x for x in rows if is_judged(x)]
    thr = bh([x["prehistory"]["p_null"] for x in judged], STRICT_Q) if judged else -1
    judged_ids = {x["id"] for x in judged}
    for x in rows:
        p = x["prehistory"].get("p_null")
        x["strict"] = bool(x["id"] in judged_ids and x["verdict"] == "✓ подтверждена" and p is not None and p <= thr)
    n = len(judged)
    stats = {
        "configs": len(rows), "coins": len({x["pair"] for x in rows}),
        "coins_with_history": len({p for p, c in cover.items() if c.get("ok")}),
        "judged": n, "judged_coins": len({x["pair"] for x in judged}),
        "p10": sum(1 for x in judged if x["prehistory"]["p_null"] <= 0.1),
        "p05": sum(1 for x in judged if x["prehistory"]["p_null"] <= 0.05),
        "profitable": sum(1 for x in judged if (x["prehistory"]["pre"].get("net") or 0) > 0),
        "confirmed": sum(1 for x in rows if x["verdict"] == "✓ подтверждена"),
        "holding": sum(1 for x in rows if x["verdict"] == "~ держится"),
        "strict": sum(1 for x in rows if x["strict"]), "bh_threshold": thr,
    }
    by_source = {}
    for src in ("champion", "owner", "deep", "daily"):
        js = [x for x in judged if src in x.get("sources", [])]
        by_source[src] = {"judged": len(js), "p10": sum(1 for x in js if x["prehistory"]["p_null"] <= 0.1),
                          "profitable": sum(1 for x in js if (x["prehistory"]["pre"].get("net") or 0) > 0),
                          "confirmed": sum(1 for x in js if x["verdict"] == "✓ подтверждена")}
    stats["by_source"] = by_source
    # the same frozen configuration on the other coins' early history
    families = []
    for origin in dict.fromkeys(x["origin"] for x in cross):
        xs = [x for x in cross if x["origin"] == origin and is_judged(x)]
        o = next((r for r in rows if r["id"] == origin), None) or next(x for x in cross if x["origin"] == origin)
        ps = sorted(x["prehistory"]["p_null"] for x in xs)
        families.append({
            "origin": origin, "pair": o.get("origin_pair") or o.get("pair") or "", "strategy": o.get("strategy"),
            "name": o.get("name"), "timeframe": o.get("timeframe"), "params": o.get("params"), "exits": o.get("exits"),
            "own_p": (o.get("prehistory") or {}).get("p_null") if o.get("id") == origin else None, "coins": len(xs),
            "profitable": sum(1 for x in xs if (x["prehistory"]["pre"].get("net") or 0) > 0),
            "p10": sum(1 for p in ps if p <= 0.1), "median_p": ps[len(ps) // 2] if ps else None,
            "mean_cagr": (sum(x["prehistory"]["pre"].get("cagr") or 0 for x in xs) / len(xs)) if xs else None,
            "best": [{"pair": x["pair"], "p": x["prehistory"]["p_null"], "cagr": x["prehistory"]["pre"].get("cagr"),
                      "pf": x["prehistory"]["pre"].get("pf"), "trades": x["prehistory"]["pre"].get("trades")}
                     for x in sorted(xs, key=lambda x: x["prehistory"]["p_null"])[:8]]})
    families.sort(key=lambda f: -(f["p10"] / f["coins"] if f["coins"] else 0))
    stats["cross"] = {"configs": len(cross), "judged": sum(1 for x in cross if is_judged(x))}
    return {"created": datetime.now(UTC).isoformat(timespec="seconds"), "run_id": run_id, "nulls": nulls, "window": window,
            "stats": stats, "rows": rows, "families": families,
            "cross_rows": [{k: x.get(k) for k in ("id", "pair", "origin", "origin_pair")} | {
                "prehistory": {k: (x.get("prehistory") or {}).get(k) for k in ("status", "pre", "p_null", "years", "judged_from", "to")}}
                for x in cross]}


def _years(r: dict) -> str:
    ys = (r.get("prehistory") or {}).get("years") or {}
    return ", ".join(f"{y}: {_num(v, 0)} %" for y, v in sorted(ys.items())) or "–"


HEAD = ("| Монета | Правило | Откуда | На Bybit: доход в год | Ранняя история | Сделок | Доход в год | "
        "Прибыль ÷ убытки | Худшая просадка | По годам (сумма сделок) | Шанс, что это везение | Итог |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|")
SRC = {"champion": "чемпион демо", "owner": "твоя (демо)", "deep": "массовый поиск", "daily": "ежедневный отбор",
       "demo-list": "список демо"}


def line(x: dict) -> str:
    r = x.get("prehistory") or {}
    pre = r.get("pre") or {}
    src = ", ".join(dict.fromkeys(SRC.get(s, s) for s in x.get("sources", [])))
    span = f"{_day(r.get('judged_from'))}–{_day(r.get('to'))}" if r.get("status") in ("ok", "short") else "–"
    p = r.get("p_null")
    mark = x["verdict"] + (" (строго)" if x.get("strict") else "")
    return (f"| {x['pair'].split('/')[0]} | {x.get('name') or x.get('strategy')} {x.get('timeframe', '')} | {src} | "
            f"{_num(x.get('cagr'))} % | {span} | {pre.get('trades', '–')} | {_num(pre.get('cagr'))} % | {_num(pre.get('pf'), 2)} | "
            f"{_num(pre.get('dd'))} % | {_years(x)} | {_num(p * 100 if p is not None else None, 1)} % | {mark} |")


def _params(f: dict) -> str:
    p = f.get("params") or {}
    return "(" + ", ".join(f"{k} {v}" for k, v in p.items() if k not in ("model",)) + ")"


def markdown_recent(doc: dict) -> str:
    out = [
        "# Подтверждённые стратегии на других монетах: последние ~3,3 года Bybit",
        "",
        f"Прогон {doc['run_id'] or '–'}, {doc['created']}. Только исследование: ничего не торгует, сервер не меняется.",
        "",
        "Стратегии, подтверждённые на ранней истории своей монеты, без изменений на свечах Bybit всех остальных монет за "
        "те же ~3,3 года, что видит поиск (на своей монете это окно поиска, поэтому её здесь нет). Мерило то же: "
        f"{doc['nulls']} «пустых» копий истории каждой монеты. Одно везение дало бы «шанс везения ≤ 10 %» примерно на 1 "
        "монете из 10.",
        "",
        "| Стратегия | Найдена на | Монет | В плюсе | Шанс везения ≤ 10 % | Средний доход в год на монету | Лучшие монеты (шанс везения) |",
        "|---|---|---|---|---|---|---|",
    ]
    for f in doc.get("families") or []:
        if not f["coins"]:
            continue
        best = ", ".join(f"{b['pair'].split('/')[0]} {_num(b['p'] * 100, 1)} %" for b in f["best"][:5] if b["p"] <= 0.1) or "–"
        out.append(f"| {f.get('name') or f.get('strategy')} {f.get('timeframe', '')} {_params(f)} | {f['pair'].split('/')[0]} | "
                   f"{f['coins']} | {f['profitable']} ({_num(f['profitable'] / f['coins'] * 100, 0)} %) | "
                   f"{f['p10']} ({_num(f['p10'] / f['coins'] * 100, 0)} %) | {_num(f.get('mean_cagr'))} % | {best} |")
    out += ["", "На демо ничего не попадает без решения владельца."]
    return "\n".join(out) + "\n"


def markdown(doc: dict) -> str:
    if doc.get("window") == "recent":
        return markdown_recent(doc)
    st, rows = doc["stats"], doc["rows"]
    n = st["judged"]
    out = [
        "# Проверка на ранней истории (до Bybit)",
        "",
        f"Прогон {doc['run_id'] or '–'}, {doc['created']}. Только исследование: ничего не торгует, сервер не меняется.",
        "",
        "Каждый поиск проекта видит только последние ~3,3 года Bybit. Многие монеты годами торговались на Binance раньше. "
        "Эти свечи не видел ни один поиск, поэтому это самая честная проверка: та же стратегия, те же параметры и выходы, "
        "ничего не подбирается заново. Мерило — та же стратегия на "
        f"{doc['nulls']} «пустых» копиях той же ранней истории (те же размахи, тот же рост или падение монеты, те же "
        "комиссии, но без закономерностей). «Шанс, что это везение» — доля пустых копий, где стратегия заработала не меньше.",
        "",
        "## Главное",
        "",
        f"- Стратегий проверено: {st['configs']} на {st['coins']} монетах; ранняя история нашлась для {st['coins_with_history']} монет, "
        f"оценено {n} стратегий на {st['judged_coins']} монетах (у остальных монета моложе или истории меньше года).",
    ]
    if n:
        out += [
            f"- Если бы поиск находил одно везение, около 10 % стратегий случайно показали бы шанс везения ≤ 10 %. "
            f"У нас таких {st['p10']} из {n} ({_num(st['p10'] / n * 100, 0)} %).",
            f"- В плюсе на ранней истории: {st['profitable']} из {n} ({_num(st['profitable'] / n * 100, 0)} %).",
            f"- «✓ подтверждена» (в плюсе, прибыль ÷ убытки ≥ 1,2, шанс везения ≤ 5 %): {st['confirmed']}; "
            f"одно везение дало бы не больше ≈ {_num(n * 0.05, 0)}. "
            f"С поправкой на число проверок («строго»): {st['strict']}.",
        ]
    out += ["", "| Откуда | Оценено | Шанс везения ≤ 10 % | В плюсе | Подтверждены |", "|---|---|---|---|---|"]
    for src, s in st["by_source"].items():
        if s["judged"]:
            out.append(f"| {SRC.get(src, src)} | {s['judged']} | {s['p10']} | {s['profitable']} | {s['confirmed']} |")
    champs = [x for x in rows if {"champion", "owner"} & set(x.get("sources", []))]
    out += ["", "## Чемпионы демо и твои стратегии", "", *HEAD, *(line(x) for x in champs)]
    conf = sorted((x for x in rows if x["verdict"] == "✓ подтверждена"), key=lambda x: x["prehistory"]["p_null"])
    out += ["", "## Подтверждены ранней историей", ""]
    out += [*HEAD, *(line(x) for x in conf[:60])] if conf else ["Нет."]
    hold = sorted((x for x in rows if x["verdict"] == "~ держится"), key=lambda x: x["prehistory"]["p_null"])
    out += ["", "## Держатся, но уверенности мало", ""]
    out += [*HEAD, *(line(x) for x in hold[:40])] if hold else ["Нет."]
    fams = doc.get("families") or []
    if fams:
        out += ["", "## Та же стратегия на других монетах", "",
                "Подтверждённая стратегия без изменений на ранней истории всех остальных монет. Одно везение дало бы "
                "«шанс везения ≤ 10 %» примерно на 1 монете из 10.", "",
                "| Стратегия | Найдена на | Монет с ранней историей | В плюсе | Шанс везения ≤ 10 % | Лучшие монеты (шанс везения) |",
                "|---|---|---|---|---|---|"]
        for f in fams:
            if not f["coins"]:
                continue
            best = ", ".join(f"{b['pair'].split('/')[0]} {_num(b['p'] * 100, 1)} %" for b in f["best"][:5] if b["p"] <= 0.1) or "–"
            out.append(f"| {f.get('name') or f.get('strategy')} {f.get('timeframe', '')} {_params(f)} | {f['pair'].split('/')[0]} | "
                       f"{f['coins']} | {f['profitable']} ({_num(f['profitable'] / f['coins'] * 100, 0)} %) | "
                       f"{f['p10']} ({_num(f['p10'] / f['coins'] * 100, 0)} %) | {best} |")
    out += ["",
            "Правила записаны до прогона (`research/prehistory/protocol.json`). «✓ подтверждена» — ещё не допуск: на демо "
            "ничего не попадает без решения владельца. Стратегии одной монеты похожи друг на друга, поэтому их успехи "
            "и провалы идут вместе — смотри и на число разных монет."]
    return "\n".join(out) + "\n"


def main() -> None:
    configs, raw, out, run_id, nulls = sys.argv[1:6]
    window = sys.argv[6] if len(sys.argv) > 6 else "early"
    doc = build(json.loads(Path(configs).read_text()), Path(raw), run_id, nulls, window)
    o = Path(out)
    o.mkdir(parents=True, exist_ok=True)
    (o / "report.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    (o / "REPORT.md").write_text(markdown(doc))
    print(markdown(doc)[:3000])


if __name__ == "__main__":
    main()
