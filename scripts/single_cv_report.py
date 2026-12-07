"""Single-asset champions, cross-validated in both eras – the verdicts (research/single-cv/protocol.json).

Every shard of single-cv.yml ran two folds on its assets: fold 1 chose each rule's best configuration on the early history
and froze it on the Bybit years («forward»); fold 2 chose on the Bybit years of the same assets and froze it on the early
history («reverse»). Both against 1 000 null histories, the picks ≤ 5 % again against 10 000.

Hypotheses (fixed before any test): every asset fold 1 and fold 2 both searched × the screen's 10 rules. A fold holds with
≥ 20 trades in its test, net > 0, profit ÷ loss ≥ 1.3 and luck ≤ 5 %. When both hold, p_cv is Fisher's combination of the
two luck chances; otherwise p_cv = 1. Benjamini–Hochberg at q = 0.1 runs over every hypothesis.

  ✓✓ двойная проверка – both folds hold, p_cv ≤ 0.1 % and BH significant;
  ✓ двойная           – both folds hold, p_cv ≤ 1 %;
  одна эпоха          – only one fold holds;  ✗ – neither.

Each fold is also judged alone with the unchanged single-asset verdicts (scripts/single1h_report.judge) and written where
scripts/single_pooled.py counts it: research/single-cv/result.json (mode forward), research/single-cv-rev/result.json
(mode reverse).

    python scripts/single_cv_report.py WORK_DIR RESEARCH_DIR RUN_ID [family|tf]

«tf» (research/single-cv/protocol.json «per_timeframe»): the hypothesis is asset × rule × timeframe (the full grid of the
5 timeframes), results in research/single-cv-tf/ and research/single-cv-tf-rev/.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prehistory_report import _num, bh  # noqa: E402
from single1h_report import NAMES, ORDER, coin, judge, load  # noqa: E402

TFS = ("1h", "2h", "4h", "6h", "12h")
RULES = ("zscore", "bb_revert", "rsi_revert", "macd", "ema_cross", "supertrend", "adx_di", "stoch", "hma_trend", "donchian")
FOLD_P, MIN_TRADES, PF, Q, CV_STRONG, CV_VERY = 0.05, 20, 1.3, 0.1, 0.01, 0.001
# under no edge (two independent uniform luck chances): P(both ≤ 5 % and Fisher ≤ 1 %) = c·(1 + ln(0.0025 / c)), c = 0.00131
P_DOUBLE = 0.00216
CV_ORDER = {"✓✓ двойная проверка": 0, "✓ двойная": 1, "одна эпоха": 2, "✗": 3}


def fisher(p1: float, p2: float) -> float:
    """Fisher's combination of two p-values: χ² with 4 degrees of freedom, survival e^(−x/2)·(1 + x/2)."""
    x = -2.0 * (math.log(max(p1, 1e-12)) + math.log(max(p2, 1e-12)))
    return min(1.0, math.exp(-x / 2) * (1 + x / 2))


def holds(r: dict | None) -> bool:
    if not r:
        return False
    t = r.get("test") or {}
    pre, p = t.get("pre") or {}, t.get("p_null")
    return (t.get("status") == "ok" and p is not None and (pre.get("trades") or 0) >= MIN_TRADES
            and (pre.get("net") or 0) > 0 and (pre.get("pf") or 0) >= PF and p <= FOLD_P)


def searched(work: Path, mode: str) -> set[str]:
    out = set()
    for f in sorted(work.rglob(f"picks-{mode}-*.json")):
        for c in json.loads(f.read_text()).get("coins") or []:
            if c.get("tested"):
                out.add(c["pair"])
    return out


def demo_pairs(root: Path) -> set[str]:
    f = root.parent / "config" / "demo-approvals.json"
    return set((json.loads(f.read_text()).get("approved") or {}).keys()) if f.exists() else set()


def cfg(r: dict) -> str:
    x = r["exits"]
    return (f"{NAMES.get(r['strategy'], r['strategy'])} {r['timeframe']} {'/'.join(str(v) for v in r['params'].values())}; стоп {x['sl']}"
            + (f", цель {x['tp']}" if x.get("tp") else "") + (f", трейлинг {x['tr']}" if x.get("tr") else ""))


def pct(p: float | None) -> str:
    if p is None:
        return "–"
    return "< 0,01" if p < 0.0001 else _num(p * 100, 2)


def fold_doc(rows: list[dict], run_id: str, mode: str, judged: list[dict], thr: float, cover: list[dict]) -> dict:
    keep = ("id", "pair", "strategy", "timeframe", "params", "exits", "early", "single")
    cnt = {k: sum(1 for r in rows if r["single"] == k) for k in ORDER}
    return {"run": run_id, "mode": mode, "label": "перекрёстная проверка", "interval": "1h", "judged": len(judged), "counts": cnt,
            "bh_threshold": thr, "assets_with_data": len([c for c in cover if c.get("ok")]),
            "rows": [{k: r.get(k) for k in keep} | {"name": NAMES.get(r["strategy"], r["strategy"]),
                                                   "bybit": {k: r["test"].get(k) for k in ("pre", "p_null", "judged_from", "to", "years")}}
                     for r in sorted(rows, key=lambda r: (ORDER[r["single"]], r["test"].get("p_null") or 1))]}


def main() -> None:
    work, root, run_id = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    by_tf = len(sys.argv) > 4 and sys.argv[4] == "tf"
    name = "single-cv-tf" if by_tf else "single-cv"
    global TFS
    interval = "1h"
    if len(sys.argv) > 5:   # another run of the same design: NAME TFS INTERVAL (research/single-cv15/protocol.json)
        name, TFS, interval = sys.argv[5], tuple(sys.argv[6].split(",")), sys.argv[7]
    f1, info1, cover = load(work, "forward", name)
    f2, info2, _ = load(work, "reverse", name)
    j1, thr1 = judge(f1)
    j2, thr2 = judge(f2)
    assets = sorted(searched(work, "forward") & searched(work, "reverse"))
    key = (lambda r: (r["pair"], r["strategy"], r["timeframe"])) if by_tf else (lambda r: (r["pair"], r["strategy"]))
    by1 = {key(r): r for r in f1}
    by2 = {key(r): r for r in f2}
    demo = demo_pairs(root)
    hyp = []
    for pair in assets:
        for rule in RULES:
            for tf in (TFS if by_tf else (None,)):
                k = (pair, rule, tf) if by_tf else (pair, rule)
                a, b = by1.get(k), by2.get(k)
                h1, h2 = holds(a), holds(b)
                p_cv = fisher(a["test"]["p_null"], b["test"]["p_null"]) if h1 and h2 else 1.0
                hyp.append({"pair": pair, "rule": rule, "tf": tf, "a": a, "b": b, "h1": h1, "h2": h2, "p_cv": p_cv})
    thr = bh([h["p_cv"] for h in hyp], Q) if hyp else -1
    for h in hyp:
        if h["h1"] and h["h2"] and h["p_cv"] <= CV_VERY and h["p_cv"] <= thr:
            h["verdict"] = "✓✓ двойная проверка"
        elif h["h1"] and h["h2"] and h["p_cv"] <= CV_STRONG:
            h["verdict"] = "✓ двойная"
        elif h["h1"] or h["h2"]:
            h["verdict"] = "одна эпоха"
        else:
            h["verdict"] = "✗"
    cnt = {k: sum(1 for h in hyp if h["verdict"] == k) for k in CV_ORDER}
    m = len(hyp)

    def judged_fold(r: dict | None) -> bool:
        t = (r or {}).get("test") or {}
        return t.get("status") == "ok" and t.get("p_null") is not None and ((t.get("pre") or {}).get("trades") or 0) >= MIN_TRADES
    both = sum(1 for h in hyp if judged_fold(h["a"]) and judged_fold(h["b"]))
    # luck alone: each fold holds with ≤ 5 % (and needs net > 0, PF ≥ 1.3), both ≤ 0.25 %; p_cv ≤ 1 % needs both lower
    show = sorted((h for h in hyp if CV_ORDER[h["verdict"]] <= 1), key=lambda h: (CV_ORDER[h["verdict"]], h["p_cv"]))
    best_new: dict[str, dict] = {}
    for h in show:   # one strategy per coin on demo: the strongest per asset
        best_new.setdefault(h["pair"], h)

    grid = "актив × тип × таймфрейм" if by_tf else "актив × тип"
    lines = ["# Одиночные чемпионы: перекрёстная проверка в обе эпохи" + (" по каждому таймфрейму" if by_tf else "") + " — итог", "",
             f"Прогон {run_id}. Протокол записан до прогона: `research/{'single-cv15' if interval == '15m' else 'single-cv'}/protocol.json`. Данные {interval} с Binance (тот же актив, что "
             f"на Bybit). Активов, где поиск видел ≥ 2 лет в обеих эпохах: **{len(assets)}**. На каждом активе для каждого из 10 типов "
             + (f"стратегий и каждого таймфрейма ({', '.join(TFS)}) отдельно:" if by_tf else "стратегий (таймфреймы 1h–12h):"),
             "- **проверка 1** — лучшая настройка на ранней истории (Binance, до Bybit) без изменений проверена на годах Bybit;",
             "- **проверка 2** — лучшая настройка на годах Bybit без изменений проверена на ранней истории.", "",
             "Мерило каждой проверки — 1000 «пустых» копий истории (лучшие — 10 000). Проверка держится: ≥ 20 сделок, в плюсе, "
             "прибыль ÷ убытки ≥ 1,3, шанс везения ≤ 5 %. Если держатся обе — общий шанс везения считается по Фишеру.", "",
             f"Гипотез ({grid}): **{m}**.",
             f"- **✓✓ двойная проверка** — держатся обе, общий шанс везения ≤ 0,1 % и проходит поправку на {m} гипотез: "
             f"**{cnt['✓✓ двойная проверка']}**;",
             f"- ✓ двойная — держатся обе, общий шанс ≤ 1 % без поправки: {cnt['✓ двойная']} (одно везение дало бы не больше "
             f"{_num(both * P_DOUBLE, 1)}: проверены обе эпохи у {both} гипотез, у каждой везение проходит так с шансом 0,22 %);",
             f"- держится только одна эпоха: {cnt['одна эпоха']}; ни одна: {cnt['✗']}.", "",
             "Для торговли берётся настройка проверки 1: она выбрана на ранних годах и проверена на последних годах Bybit.", "",
             "| Актив | На демо | Стратегия для торговли (проверка 1) | Годы Bybit: сделок, доход в год, прибыль ÷ убытки, просадка | "
             "Шанс 1 | Проверка 2: настройка | Ранние годы: сделок, доход в год, прибыль ÷ убытки | Шанс 2 | Общий шанс | Итог |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for h in show:
        a, b = h["a"], h["b"]
        ta, tb = a["test"].get("pre") or {}, b["test"].get("pre") or {}
        lines.append(f"| {coin(h['pair'])} | {'да' if h['pair'] in demo else 'нет'} | {cfg(a)} | {ta.get('trades')}, {_num(ta.get('cagr'))} %, "
                     f"{_num(ta.get('pf'), 2)}, {_num(ta.get('dd'))} % | {pct(a['test']['p_null'])} % | {cfg(b)} | {tb.get('trades')}, "
                     f"{_num(tb.get('cagr'))} %, {_num(tb.get('pf'), 2)} | {pct(b['test']['p_null'])} % | {pct(h['p_cv'])} % | {h['verdict']} |")
    if not show:
        lines.append("| – | | ни одна гипотеза не держится в обе эпохи | | | | | | | |")
    new = [h for p, h in best_new.items() if p not in demo]
    lines += ["", f"Новых монет (ещё не торгуются на демо) с «✓✓ двойная проверка»: **{sum(1 for h in new if h['verdict'].startswith('✓✓'))}**, "
              f"с «✓ двойная»: {sum(1 for h in new if h['verdict'] == '✓ двойная')}.", "",
              "## Каждая проверка по отдельности (прежние правила вердиктов)",
              f"- Проверка 1 (выбор на ранней истории, проверка на годах Bybit): {len(j1)} стратегий, «✓✓ очень сильный» — "
              f"{sum(1 for r in f1 if r['single'] == '✓✓ очень сильный')}, «✓ сильный» — {sum(1 for r in f1 if r['single'] == '✓ сильный')} "
              f"(одно везение дало бы около {_num(len(j1) * 0.01, 0)}). Строки: `research/{name}/result.json`.",
              f"- Проверка 2 (выбор на годах Bybit, проверка на ранней истории): {len(j2)} стратегий, «✓✓ очень сильный» — "
              f"{sum(1 for r in f2 if r['single'] == '✓✓ очень сильный')}, «✓ сильный» — {sum(1 for r in f2 if r['single'] == '✓ сильный')} "
              f"(одно везение дало бы около {_num(len(j2) * 0.01, 0)}). Строки: `research/{name}-rev/result.json`.",
              "- Обе проверки входят в общую поправку на все одиночные поиски (`research/single-pooled.json`).", "",
              "## Оговорки",
              "- Годы Bybit уже были проверкой прежних поисков (для других стратегий), а ранние годы — их окном выбора.",
              "- Фишер считает две проверки независимыми; поэтому общий порог 0,1 % (в 10 раз строже одиночной проверки), и каждая "
              "проверка должна держаться сама.",
              "- Цены Binance вместо Bybit; список монет — сегодняшний (выжившие); у неликвидных монет издержки могут быть выше.",
              "", "На демо ничего не попадает без решения владельца."]
    out = root / name
    out.mkdir(parents=True, exist_ok=True)
    (out / "RESULT.md").write_text("\n".join(lines) + "\n")
    (out / "result.json").write_text(json.dumps(fold_doc(f1, run_id, "forward", j1, thr1, cover), ensure_ascii=False, separators=(",", ":")))
    rev = root / f"{name}-rev"
    rev.mkdir(parents=True, exist_ok=True)
    (rev / "result.json").write_text(json.dumps(fold_doc(f2, run_id, "reverse", j2, thr2, cover), ensure_ascii=False, separators=(",", ":")))
    (rev / "RESULT.md").write_text(f"# Перекрёстная проверка, проверка 2 (выбор на годах Bybit, проверка на ранней истории)\n\n"
                                   f"Прогон {run_id}. Итог и таблица — `research/{name}/RESULT.md`.\n")

    def brief(r: dict | None) -> dict | None:
        if not r:
            return None
        t = r["test"]
        return {"id": r["id"], "timeframe": r["timeframe"], "params": r["params"], "exits": r["exits"], "early": r.get("early"),
                "test": {k: t.get(k) for k in ("status", "pre", "p_null", "judged_from", "to", "years", "nulls_used")}, "single": r.get("single")}
    (out / "cv.json").write_text(json.dumps({
        "run": run_id, "q": Q, "grid": "tf" if by_tf else "family", "assets": len(assets), "hypotheses": m, "both_judged": both,
        "luck_double": round(both * P_DOUBLE, 2), "bh_threshold": thr, "counts": cnt,
        "demo": sorted(demo),
        "rows": [{"pair": h["pair"], "rule": h["rule"], "tf": h["tf"], "name": NAMES.get(h["rule"], h["rule"]), "verdict": h["verdict"],
                  "p_cv": h["p_cv"], "fold1_holds": h["h1"], "fold2_holds": h["h2"], "on_demo": h["pair"] in demo,
                  "fold1": brief(h["a"]), "fold2": brief(h["b"])}
                 for h in sorted(hyp, key=lambda h: (CV_ORDER[h["verdict"]], h["p_cv"])) if h["a"] or h["b"]]},
        ensure_ascii=False, separators=(",", ":")))
    print("\n".join(lines[:80]))
    print(f"precise: fold1 {info1['precise']}, fold2 {info2['precise']}")


if __name__ == "__main__":
    main()
