"""The flow lab's merge (docs/FLOW.md): statistics of every exam variant, Holm, the contribution of each group of
information, the old selection on the same days, the frozen forward picks, REPORT.md and the control room import."""

from __future__ import annotations

import json
import logging
import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from search3 import stats as ST

log = logging.getLogger("flow.report")
ROOT = Path(__file__).resolve().parents[1]
DAY_MS = 86_400_000
GROUP_RU = ["только цена", "+ объём", "+ поток сделок", "+ стакан", "+ OI и фандинг"]
SCOPE_RU = {"asset": "своя стратегия на каждом активе", "market": "3 лучших правила на весь рынок"}
LOOK_RU = {30: "1 месяц", 90: "3 месяца", 365: "12 месяцев"}


def _date(ms: float) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%d")


def _r(x, k=2):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), k)


def variant_stats(v: dict) -> dict:
    x, b = np.asarray(v["pnl"], float), np.asarray(v["base"], float)
    cash, diff = ST.nw(x), ST.nw(x - b)
    cum = np.cumsum(x)
    dd = float(np.max(np.maximum.accumulate(np.concatenate([[0.0], cum]))[1:] - cum)) if len(cum) else 0.0
    net = [t[7] for t in v["trades"]]
    total = float(x.sum())
    beat = sum(1 for s in v["base_totals"] if s >= total)
    p = max(ST.p_one_sided(cash["t"]), ST.p_one_sided(diff["t"])) if len(net) else 1.0
    return {"id": v["id"], "scope": v["scope"], "lookback": v["lookback"], "pool": v["pool"], "primary": v["primary"],
            "total_pct": _r(total / 100), "base_pct": _r(float(b.sum()) / 100), "t_cash": _r(cash["t"]), "t_vs_base": _r(diff["t"]),
            "seeds_better": f"{beat}/{len(v['base_totals'])}", "dd_pct": _r(dd / 100), "trades": len(net),
            "per_day": _r(len(net) / max(1, len(x)), 2), "bp_per_trade": _r(float(np.mean(net)) if net else None, 1),
            "win": _r(100 * float(np.mean([n > 0 for n in net])) if net else None, 1), "picks": v["picks"], "p": p}


def old_selection(days0: int, ndays: int) -> dict | None:
    """«Поиск v3» exam S0 (today's universe screen replayed every 21 days, all coins) on the same days, if they overlap."""
    f = ROOT / "research/search3/exam/retro.json"
    try:
        curve = json.loads(f.read_text())["curve"]["S0"]
    except (OSError, ValueError, KeyError):
        return None
    days = [int(t // DAY_MS) for t, _ in curve]
    vals = np.diff(np.concatenate([[0.0], np.asarray([c for _, c in curve], float)]))
    daily = dict(zip(days, vals, strict=False))
    return {"days": daily, "from": _date(days[0] * DAY_MS), "to": _date(days[-1] * DAY_MS)} if days else None


def compare(x: np.ndarray, day0: int, old: dict | None) -> dict | None:
    if not old:
        return None
    idx = [k for k in range(len(x)) if (day0 + k) in old["days"]]
    if len(idx) < 30:
        return None
    a = np.asarray([x[k] for k in idx], float)
    o = np.asarray([old["days"][day0 + k] for k in idx], float)
    d = ST.nw(a - o)
    return {"days": len(idx), "from": _date((day0 + idx[0]) * DAY_MS), "to": _date((day0 + idx[-1]) * DAY_MS),
            "new_pct": _r(a.sum() / 100), "old_pct": _r(o.sum() / 100), "t_new_minus_old": _r(d["t"])}


def merge(work: Path, out: Path, now_ms: int, do_import: bool = False, server: str = "", run_id: str = "") -> int:
    doc = json.loads((work / "out/exam.json").read_text())
    uni = json.loads((work / "universe.json").read_text()) if (work / "universe.json").exists() else {"assets": []}
    cfgs = {c["id"]: c for c in doc["configs"]}
    cfg_list = doc["configs"]
    assets = [a["symbol"] for a in doc["assets"]]
    rows = [variant_stats(v) for v in doc["variants"]]
    H = ST.holm({r["id"]: r["p"] for r in rows})
    for r in rows:
        r["p_holm"], r["confirmed"] = _r(H[r["id"]]["p_holm"], 4), bool(H[r["id"]]["reject"])
        r["p"] = _r(r["p"], 4)
    by = {v["id"]: v for v in doc["variants"]}
    # the contribution of each group: G_k against G_{k−1} on the same days
    ablation = []
    for sc in doc["scopes"]:
        for lb in doc["lookbacks"]:
            for g in doc["pools"][1:]:
                a, b = by[f"{sc}-{lb}-G{g}"], by[f"{sc}-{lb}-G{g - 1}"]
                d = ST.nw(np.asarray(a["pnl"], float) - np.asarray(b["pnl"], float))
                ablation.append({"scope": sc, "lookback": lb, "group": g, "added": GROUP_RU[g],
                                 "delta_pct": _r((sum(a["pnl"]) - sum(b["pnl"])) / 100), "t": _r(d["t"])})
    old = old_selection(doc["day_axis"]["day0"], doc["day_axis"]["days"])
    for r in rows:
        r["vs_old"] = compare(np.asarray(by[r["id"]]["pnl"], float), doc["day_axis"]["day0"], old)
    # frozen forward picks (written once per date, never recomputed)
    fdate = _date(doc["forward_date"])
    fdir = out / "forward"
    fdir.mkdir(parents=True, exist_ok=True)
    ffile = fdir / f"{fdate}.json"
    if not ffile.exists():
        ffile.write_text(json.dumps({"date": fdate, "frozen": _date(now_ms), "picks": doc["forward"]}, ensure_ascii=False, indent=0))
    frozen = json.loads(ffile.read_text())
    # every configuration over the exam (all assets)
    top_cfg = sorted((c for c in cfg_list if c["n"] >= 30), key=lambda c: -c["t"])[:40]
    groups = []
    for g in doc["pools"]:
        xs = [c for c in cfg_list if c["group"] == g and c["n"] >= 30]
        groups.append({"group": g, "name": GROUP_RU[g], "configs": len(xs), "positive": sum(c["mean"] > 0 for c in xs),
                       "t_ge_2": sum(c["t"] >= 2 for c in xs), "best": max((c["t"] for c in xs), default=None)})
    primary = next(r for r in rows if r["primary"])
    rep = {"created": _date(now_ms), "run_id": run_id, "exam": {"from": _date(doc["exam_start"]), "to": _date((doc["day_axis"]["day0"] + doc["day_axis"]["days"] - 1) * DAY_MS),
           "weeks": len(doc["dates"]), "days": doc["day_axis"]["days"]},
           "universe": {"assets": len(assets), "missing": doc["missing"], "crypto": sum(a.get("kind") == "crypto" for a in uni["assets"]),
                        "tradfi": sum(a.get("kind") != "crypto" for a in uni["assets"])},
           "data": doc["assets"], "variants": rows, "primary": primary, "confirmed": [r["id"] for r in rows if r["confirmed"]],
           "ablation": ablation, "groups": groups, "top_configs": top_cfg, "old_selection": {k: old[k] for k in ("from", "to")} if old else None,
           "forward": {"date": fdate, "frozen": frozen.get("frozen"), "counts": {k: len(v) for k, v in frozen["picks"].items()},
                       "primary": frozen["picks"].get(primary["id"], [])},
           "configs": [{k: c[k] for k in ("id", "label", "group", "tf", "n", "assets", "mean", "t", "cost")} for c in cfg_list]}
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=0))
    (out / "REPORT.md").write_text(markdown(rep, cfgs))
    log.info("flow: primary %s total %s %% (t cash %s, t vs base %s); confirmed %s", primary["id"], primary["total_pct"],
             primary["t_cash"], primary["t_vs_base"], rep["confirmed"] or "none")
    if do_import and server:
        details = {}
        for v in doc["variants"]:
            details["fl-" + v["id"]] = {"from": doc["exam_start"], "pairs": assets, "curve": v["pnl"], "base": v["base"], "day0": doc["day_axis"]["day0"],
                                        "trades": v["trades"][-4000:], "configs": {str(t[4]): cfg_list[t[4]]["label"] for t in v["trades"][-4000:]}}
        payload = {**rep, "details": details, "config_ids": [c["id"] for c in cfg_list]}
        from aitrader.research.labclient import LabClient
        batch = {"flow": payload}
        champs = ROOT / "research/flow/champions/champions.json"
        if champs.exists():
            batch["flow_champions"] = json.loads(champs.read_text())
        res = LabClient(server, run_id).import_batch(batch)
        log.info("server import: %s", res)
    return 0


def markdown(rep: dict, cfgs: dict) -> str:
    p = rep["primary"]
    L = [f"# «Поток и стакан» — недельный скользящий экзамен ({rep['created']})", "",
         f"Экзамен: {rep['exam']['from']} → {rep['exam']['to']}, {rep['exam']['weeks']} недель. Активов с данными: {rep['universe']['assets']} "
         f"(крипто {rep['universe']['crypto']}, TradFi {rep['universe']['tradfi']}).", "",
         "Каждый понедельник отбор смотрит только на закрытые сделки до этой даты (окно 1 / 3 / 12 месяцев) и торгует выбранное "
         "следующую неделю, которую не видел. Издержки: 5,5 bp комиссия на сторону + проскальзывание по ликвидности, фандинг. "
         "Сравнение: с «не торговать» и со случайным выбором из того же набора (20 повторов).", "",
         f"**Главный вариант (назван заранее): {p['id']}** — итог {p['total_pct']} % капитала, {p['trades']} сделок "
         f"({p['per_day']} в день), {p['bp_per_trade']} bp на сделку, t против нуля {p['t_cash']}, t против случайного выбора {p['t_vs_base']}, "
         f"просадка {p['dd_pct']} %. {'Подтверждён' if p['confirmed'] else 'Не подтверждён'} (Holm p {p['p_holm']}).", "",
         f"Подтверждено вариантов: {', '.join(rep['confirmed']) or 'ни одного'} из {len(rep['variants'])}.", "",
         "| Вариант | Окно | Данные | Итог % | Случайный % | t vs 0 | t vs случайного | Сделок | bp/сделку | Просадка % | Holm p |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rep["variants"]:
        L.append(f"| {SCOPE_RU[r['scope']]} | {LOOK_RU[r['lookback']]} | {GROUP_RU[r['pool']]} | {r['total_pct']} | {r['base_pct']} | {r['t_cash']} | "
                 f"{r['t_vs_base']} | {r['trades']} | {r['bp_per_trade']} | {r['dd_pct']} | {r['p_holm']} |")
    L += ["", "## Что добавляет каждая группа данных (тот же вариант с группой и без неё, те же дни)", "",
          "| Отбор | Окно | Добавлено | Разница % | t |", "|---|---|---|---|---|"]
    for a in rep["ablation"]:
        L.append(f"| {SCOPE_RU[a['scope']]} | {LOOK_RU[a['lookback']]} | {a['added']} | {a['delta_pct']} | {a['t']} |")
    if rep.get("old_selection"):
        L += ["", f"## Старый отбор на тех же днях («Поиск v3», S0, все монеты: {rep['old_selection']['from']} → {rep['old_selection']['to']})", "",
              "| Вариант | Дней | Новый % | Старый % | t (новый − старый) |", "|---|---|---|---|---|"]
        for r in rep["variants"]:
            c = r.get("vs_old")
            if c:
                L.append(f"| {r['id']} | {c['days']} | {c['new_pct']} | {c['old_pct']} | {c['t_new_minus_old']} |")
    L += ["", "## Конфигурации за весь экзамен (все активы, ≥ 30 сделок), лучшие по t", "",
          "| Конфигурация | Данные | Сделок | Активов | bp/сделку | t |", "|---|---|---|---|---|---|"]
    for c in rep["top_configs"][:25]:
        L.append(f"| {c['label']} | {GROUP_RU[c['group']]} | {c['n']} | {c['assets']} | {c['mean']} | {c['t']} |")
    L += ["", "По группам: " + "; ".join(f"{g['name']} — {g['positive']} из {g['configs']} в плюсе, t ≥ 2: {g['t_ge_2']}" for g in rep["groups"]),
          "", f"## Прогон вперёд\nВыбор на {rep['forward']['date']} заморожен {rep['forward']['frozen']}: `research/flow/forward/{rep['forward']['date']}.json`.",
          "Главный вариант на эту неделю: " + (", ".join(f"{x['asset']} — {cfgs[x['cfg']]['label']}" for x in rep["forward"]["primary"][:30]) or "ничего не прошло отбор"),
          "", "Оговорки: состав — сегодняшний топ-100 на всю историю; стакан — с 01.12.2025, OI — около 400 дней, ликвидации пишутся с 01.12.2026; "
          "какой вариант лучше, выбрано на этом же экзамене, поэтому чистая проверка — прогон вперёд."]
    return "\n".join(L) + "\n"
