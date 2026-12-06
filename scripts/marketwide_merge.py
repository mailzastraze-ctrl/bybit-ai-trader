"""Market-wide rule search, stage 1 merge (marketwide.yml; research/marketwide/protocol.json): every configuration's
results on the top-80 coins from all shards → its market-wide figures → the picks for stage 2 (the early history).

    python scripts/marketwide_merge.py RAW_DIR OUT_DIR RUN_ID
"""

from __future__ import annotations

import json
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path

PICKS, PER_FAMILY, MIN_COINS, MIN_TRADES, MIN_DAY = 40, 4, 60, 10, 0.5
NAMES = {"zscore": "Z-score: возврат к среднему", "supertrend": "SuperTrend", "macd": "MACD", "adx_di": "ADX + DI",
         "hma_trend": "Разворот Hull MA", "rsi_revert": "RSI: возврат к среднему", "stoch": "Стохастик",
         "ema_cross": "Пересечение EMA", "bb_revert": "Полосы Боллинджера: возврат", "donchian": "Пробой Дончиана"}


def merge(raw: Path) -> tuple[dict, dict]:
    defs, rows = {}, {}
    for f in sorted(raw.rglob("marketwide-*.json")):
        for j in json.loads(f.read_text()).get("jobs") or []:
            for c in j.get("configs") or []:
                defs[c["id"]] = c
            for cid, rs in (j.get("results") or {}).items():
                rows.setdefault(cid, []).extend(rs)
    return defs, rows


def figures(rs: list[list]) -> dict:
    cagr = [r[1] for r in rs]
    return {"coins": len(rs), "mean_cagr": round(statistics.fmean(cagr), 2) if cagr else None,
            "median_cagr": round(statistics.median(cagr), 2) if cagr else None,
            "profitable": round(sum(1 for r in rs if r[2] > 0) / len(rs), 3) if rs else None,
            "mean_trades": round(statistics.fmean(r[3] for r in rs), 1) if rs else 0,
            "trades_day": round(sum(r[5] for r in rs) / 30.44, 2), "mean_dd": round(statistics.fmean(r[4] for r in rs), 1) if rs else None}


def main() -> None:
    raw, out, run_id = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    defs, rows = merge(raw)
    table = []
    for cid, rs in rows.items():
        fg = figures(rs)
        ok = fg["coins"] >= MIN_COINS and fg["mean_trades"] >= MIN_TRADES and fg["trades_day"] >= MIN_DAY
        table.append(defs[cid] | {"name": NAMES.get(defs[cid]["strategy"], defs[cid]["strategy"]), "stage1": fg, "eligible": ok})
    table.sort(key=lambda x: -(x["stage1"]["mean_cagr"] if x["stage1"]["mean_cagr"] is not None else -1e9))
    picks, per = [], {}
    for x in table:
        k = (x["strategy"], x["timeframe"])
        if not x["eligible"] or per.get(k, 0) >= PER_FAMILY:
            continue
        per[k] = per.get(k, 0) + 1
        picks.append(x)
        if len(picks) >= PICKS:
            break
    fams = {}
    for x in table:
        k = f"{x['strategy']} {x['timeframe']}"
        f = fams.setdefault(k, {"name": x["name"], "timeframe": x["timeframe"], "configs": 0, "eligible": 0, "positive": 0, "best": None})
        f["configs"] += 1
        f["eligible"] += x["eligible"]
        f["positive"] += bool(x["eligible"] and (x["stage1"]["mean_cagr"] or 0) > 0)
        if x["eligible"] and f["best"] is None:
            f["best"] = x["stage1"]["mean_cagr"]
    out.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    (out / "picks.json").write_text(json.dumps({"created": now, "run_id": run_id, "picks": picks}, ensure_ascii=False, indent=0))
    (out / "stage1.json").write_text(json.dumps({"created": now, "run_id": run_id, "configs": len(table),
                                                 "eligible": sum(x["eligible"] for x in table), "families": fams,
                                                 "top": table[:300]}, ensure_ascii=False, separators=(",", ":")))
    lines = ["# Поиск правил для всего рынка — шаг 1 (последние годы Bybit, топ-80)", "",
             f"Прогон {run_id}, {now}. Только исследование. Конфигураций: {len(table)}, подходят по числу сделок: "
             f"{sum(x['eligible'] for x in table)}. Средний доход в год на монету — среднее по ~80 монетам (≈ портфель 1/80, плечо 1).", "",
             "| Правило | Таймфрейм | Вариантов | В плюсе в среднем по рынку | Лучший средний доход в год |", "|---|---|---|---|---|"]
    for _k, f in sorted(fams.items(), key=lambda kv: -(kv[1]["best"] if kv[1]["best"] is not None else -1e9)):
        lines.append(f"| {f['name']} | {f['timeframe']} | {f['configs']} | {f['positive']} из {f['eligible']} | "
                     f"{'–' if f['best'] is None else str(f['best']).replace('.', ',') + ' %'} |")
    lines += ["", f"## {len(picks)} лучших — идут на шаг 2 (ранняя история, которую этот поиск не видел)", "",
              "| Правило | Параметры | Выходы | Средний доход в год на монету | Монет в плюсе | Сделок в день (80 монет) |", "|---|---|---|---|---|---|"]
    for x in picks:
        s = x["stage1"]
        lines.append(f"| {x['name']} {x['timeframe']} | {'/'.join(str(v) for v in x['params'].values())} | "
                     f"стоп {x['exits']['sl']} ATR, цель {x['exits']['tp'] or 'нет'} R, трейлинг {x['exits']['tr'] or 'нет'} ATR | "
                     f"{str(s['mean_cagr']).replace('.', ',')} % | {round((s['profitable'] or 0) * 100)} % | {str(s['trades_day']).replace('.', ',')} |")
    (out / "REPORT.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:40]))


if __name__ == "__main__":
    main()
