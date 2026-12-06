"""Single-asset champions v2 (1h) – the verdicts (research/single1h/protocol.json).

Every shard of single1h.yml searched its assets (screener/single.js --base 60 --tfs 1h), tested the picks on the unseen
window (screener/prehistory.js --base 60, 1 000 nulls) and the picks with a luck chance ≤ 5 % again with 10 000 nulls.
The verdicts are those of the first search (scripts/single_report.py), unchanged:

  ✓✓ очень сильный – ≥ 20 trades in the test, net > 0, profit ÷ loss ≥ 1.3, luck ≤ 1 % and Benjamini–Hochberg at
                     q = 0.1 over every judged pick of this run;
  ✓ сильный        – the same without the correction;  ~ кандидат – net > 0, luck ≤ 5 %;  ✗ не держится – otherwise.

Extra, stricter view for the forward direction: the correction over this run and the first search's forward picks together
(research/single/result.json) – the same years were the test there.

    python scripts/single1h_report.py WORK_DIR OUT_DIR RUN_ID forward|split|reverse [INTERVAL] [LABEL]

INTERVAL: the data's candles (1h or 15m); LABEL: the run's name in the title (default «v2 (1h)»). The correction over
every single-asset run together is scripts/single_pooled.py.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prehistory_report import _day, _num, bh  # noqa: E402

STRONG_P, CAND_P, MIN_TRADES, PF, Q = 0.01, 0.05, 20, 1.3, 0.1
NAMES = {"zscore": "Z-score: возврат к среднему", "bb_revert": "Полосы Боллинджера: возврат", "macd": "MACD",
         "rsi_revert": "RSI: возврат к среднему", "supertrend": "SuperTrend", "ema_cross": "Пересечение EMA",
         "stoch": "Стохастик", "donchian": "Пробой Дончиана", "adx_di": "ADX + DI", "hma_trend": "Разворот Hull MA"}
ORDER = {"✓✓ очень сильный": 0, "✓ сильный": 1, "~ кандидат": 2, "✗ не держится": 3, "мало данных": 4}


def coin(pair: str) -> str:
    return pair.split("/")[0]


def load(work: Path, mode: str, prefix: str = "single1h") -> tuple[list[dict], dict, list[dict]]:
    picks, exam, precise, cover = [], {}, {}, []
    for f in sorted(work.rglob(f"picks-{mode}-*.json")):
        for c in json.loads(f.read_text()).get("coins") or []:
            for p in c.get("picks") or []:
                picks.append({**p, "id": f"{prefix}-{mode}-{p['id']}@{coin(p['pair'])}"})
    for name, into in ((f"exam-{mode}-", exam), (f"precise-{mode}-", precise)):
        for f in sorted(work.rglob(f"{name}*.json")):
            doc = json.loads(f.read_text())
            for job in doc.get("jobs") or []:
                for r in job.get("results") or []:
                    into[f"{prefix}-{mode}-{r['id']}@{coin(job['pair'])}"] = r | {"nulls_used": doc.get("nulls")}
    for f in sorted(work.rglob("coverage-*.json")):
        cover += json.loads(f.read_text())
    for p in picks:
        r = precise.get(p["id"]) or exam.get(p["id"])
        p["test"] = r or {"status": "missing"}
        p["precise"] = p["id"] in precise
    return picks, {"precise": len(precise)}, cover


def judge(rows: list[dict]) -> tuple[list[dict], float]:
    judged = [r for r in rows if r["test"].get("status") == "ok" and (r["test"].get("pre") or {}).get("trades", 0) >= MIN_TRADES
              and r["test"].get("p_null") is not None]
    thr = bh([r["test"]["p_null"] for r in judged], Q) if judged else -1
    ids = {r["id"] for r in judged}
    for r in rows:
        pre, p = r["test"].get("pre") or {}, r["test"].get("p_null")
        ok = r["id"] in ids
        if ok and (pre.get("net") or 0) > 0 and (pre.get("pf") or 0) >= PF and p <= STRONG_P:
            r["single"] = "✓✓ очень сильный" if p <= thr else "✓ сильный"
        elif ok and (pre.get("net") or 0) > 0 and p <= CAND_P:
            r["single"] = "~ кандидат"
        elif ok:
            r["single"] = "✗ не держится"
        else:
            r["single"] = "мало данных"
    return judged, thr


def pooled(judged: list[dict]) -> dict | None:
    """The correction over this run and the first search's forward picks together (the same test years)."""
    f = Path("research/single/result.json")
    if not f.exists():
        return None
    old = [r for r in json.loads(f.read_text()).get("rows") or []
           if (r.get("bybit") or {}).get("p_null") is not None and ((r["bybit"].get("pre") or {}).get("trades") or 0) >= MIN_TRADES]
    ps = [r["bybit"]["p_null"] for r in old] + [r["test"]["p_null"] for r in judged]
    thr = bh(ps, Q)

    def strong(pre: dict, p: float) -> bool:
        return (pre.get("net") or 0) > 0 and (pre.get("pf") or 0) >= PF and p <= STRONG_P and p <= thr
    new = [r for r in judged if strong(r["test"].get("pre") or {}, r["test"]["p_null"])]
    first = [r for r in old if strong(r["bybit"].get("pre") or {}, r["bybit"]["p_null"])]
    return {"checks": len(ps), "threshold": thr, "new": [r["id"] for r in new],
            "first": [f"{coin(r['pair'])} {r.get('name')} {r['timeframe']}" for r in first]}


def main() -> None:
    work, out, run_id, mode = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
    interval = sys.argv[5] if len(sys.argv) > 5 else "1h"
    label = sys.argv[6] if len(sys.argv) > 6 else "v2 (1h)"
    rows, info, cover = load(work, mode, out.name.removesuffix("-split").removesuffix("-rev"))
    judged, thr = judge(rows)
    n = len(judged)
    cnt = {k: sum(1 for r in rows if r["single"] == k) for k in ORDER}
    pool = pooled(judged) if mode == "forward" and label == "v2 (1h)" else None   # later runs: scripts/single_pooled.py
    have = [c for c in cover if c.get("ok")]
    split, rev = mode == "split", mode == "reverse"
    chose = (f"его свечам {interval} до 01.12.2025" if split else "его годам Bybit (на ценах Binance, тот же актив)" if rev
             else "его ранней истории (Binance, до Bybit)")
    test = (f"свечах {interval} после 01.12.2025" if split else "ранней истории Binance" if rev
            else "годах Bybit (на ценах Binance, тот же актив)")
    out.mkdir(parents=True, exist_ok=True)
    lines = [f"# Одиночные чемпионы {label}{' без ранней истории' if split else ', обратное направление' if rev else ''} — итог", "",
             f"Прогон {run_id}. Данные {interval} с Binance есть у {len(have)} активов. На каждом активе поиск выбрал до 3 стратегий "
             f"по {chose}; каждая без изменений проверена на {test} того же актива, которых поиск не видел, против 1000 "
             f"«пустых» копий истории (лучшие {info['precise']} — ещё раз против 10 000). Проверено {n} стратегий на "
             f"{len({r['pair'] for r in judged})} активах. Правила вердиктов — те же, что в первом поиске.", "",
             f"- **✓✓ очень сильный** — в плюсе, прибыль ÷ убытки ≥ 1,3, шанс везения ≤ 1 % и проходит поправку на число проверок: **{cnt['✓✓ очень сильный']}**;",
             f"- ✓ сильный — то же без поправки: {cnt['✓ сильный']} (одно везение дало бы около {_num(n * STRONG_P, 0)});",
             f"- ~ кандидат — в плюсе, шанс везения ≤ 5 %: {cnt['~ кандидат']} (везение — около {_num(n * CAND_P, 0)});",
             f"- ✗ не держится: {cnt['✗ не держится']}; мало сделок в проверке: {cnt['мало данных']}."]
    if pool:
        lines += ["", f"Строже: поправка сразу на {pool['checks']} проверок — этот прогон вместе с первым поиском (те же годы проверки). "
                  f"Её проходят новых {len(pool['new'])}" + (f"; из первого поиска — {', '.join(pool['first'])}" if pool["first"] else "") + "."]
    period = "Последний год (проверка)" if split else "Ранняя история (проверка)" if rev else "Bybit (проверка)"
    lines += ["", f"| Актив | Стратегия | Выбор: доход в год / просадка | {period}: период | Сделок | Доход в год | Прибыль ÷ убытки | "
              "Просадка | Шанс везения | Итог |", "|---|---|---|---|---|---|---|---|---|---|"]
    show = sorted((r for r in rows if ORDER[r["single"]] <= 2), key=lambda r: (ORDER[r["single"]], r["test"]["p_null"]))
    for r in show:
        e, t = r.get("early") or {}, r["test"]
        pre = t.get("pre") or {}
        x = r["exits"]
        lines.append(f"| {coin(r['pair'])} | {NAMES.get(r['strategy'], r['strategy'])} {r['timeframe']} {'/'.join(str(v) for v in r['params'].values())}; "
                     f"стоп {x['sl']}" + (f", цель {x['tp']}" if x.get("tp") else "") + (f", трейлинг {x['tr']}" if x.get("tr") else "") +
                     f" | {_num(e.get('cagr'))} % / {_num(e.get('dd'))} % | {_day(t.get('judged_from'))}–{_day(t.get('to'))} | {pre.get('trades')} | "
                     f"{_num(pre.get('cagr'))} % | {_num(pre.get('pf'), 2)} | {_num(pre.get('dd'))} % | "
                     f"{('< 0,01' if t['p_null'] < 0.0001 else _num(t['p_null'] * 100, 2))} % | {r['single']} |")
    if not show:
        lines.append("| – | ни одна стратегия не держится | | | | | | | | |")
    lines += ["", "На демо ничего не попадает без решения владельца."]
    (out / "RESULT.md").write_text("\n".join(lines) + "\n")
    keep = ("id", "pair", "strategy", "timeframe", "params", "exits", "early", "single")
    (out / "result.json").write_text(json.dumps({
        "run": run_id, "mode": mode, "label": label, "interval": interval, "judged": n, "counts": cnt, "bh_threshold": thr, "pooled": pool, "assets_with_data": len(have),
        "rows": [{k: r.get(k) for k in keep} | {"name": NAMES.get(r["strategy"], r["strategy"]),
                                               "bybit": {k: r["test"].get(k) for k in ("pre", "p_null", "judged_from", "to", "years")}}
                 for r in sorted(rows, key=lambda r: (ORDER[r["single"]], r["test"].get("p_null") or 1))]},
        ensure_ascii=False, separators=(",", ":")))
    print("\n".join(lines[:60]))


if __name__ == "__main__":
    main()
