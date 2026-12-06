"""Market-wide rule search, stage 1 merge (marketwide.yml; research/marketwide/protocol.json): every configuration's
results on the top-80 coins from all shards → its market-wide figures → the picks for stage 2 (the early history).

    python scripts/marketwide_merge.py RAW_DIR OUT_DIR RUN_ID [recent|early]

early = the reverse search: the draws judged on every coin's early Binance history (2018–2023), the picks then go to
the recent Bybit years (prehistory.yml, window recent, source reverse).
"""

from __future__ import annotations

import json
import math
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


def typical(cagr: list[float], trim: float = 0.1) -> float | None:
    """Short histories (new assets) annualise into absurd numbers for a few coins; the typical yearly return is the
    geometric mean of (1 + % a year) over the coins with the extreme 10 % at each end left out."""
    logs = sorted(math.log(max(1 + c / 100, 1e-6)) for c in cagr)
    k = int(len(logs) * trim)
    core = logs[k:len(logs) - k] or logs
    return round((math.exp(statistics.fmean(core)) - 1) * 100, 2) if core else None


def figures(rs: list[list], robust: bool = False) -> dict:
    cagr = [r[1] for r in rs]
    mean = typical(cagr) if robust else (round(statistics.fmean(cagr), 2) if cagr else None)
    return {"coins": len(rs), "mean_cagr": mean,
            "median_cagr": round(statistics.median(cagr), 2) if cagr else None,
            "profitable": round(sum(1 for r in rs if r[2] > 0) / len(rs), 3) if rs else None,
            "mean_trades": round(statistics.fmean(r[3] for r in rs), 1) if rs else 0,
            "trades_day": round(sum(r[5] for r in rs) / 30.44, 2), "mean_dd": round(statistics.fmean(r[4] for r in rs), 1) if rs else None}


def main() -> None:
    raw, out, run_id = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    window = sys.argv[4] if len(sys.argv) > 4 else "recent"
    early = window in ("early", "new")
    min_coins = {"early": 40, "new": 30}.get(window, MIN_COINS)
    defs, rows = merge(raw)
    table = []
    for cid, rs in rows.items():
        fg = figures(rs, robust=window == "new")
        day = fg["trades_day"] * (80 / fg["coins"]) if early and fg["coins"] else fg["trades_day"]   # as on 80 coins
        ok = fg["coins"] >= min_coins and fg["mean_trades"] >= MIN_TRADES and day >= MIN_DAY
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
    title = {"early": "# Обратный поиск правил для всего рынка — шаг 1 (ранняя история Binance, все монеты)",
             "new": "# Поиск правил на новых активах — шаг 1 (молодые монеты или акции Bybit)"}.get(
        window, "# Поиск правил для всего рынка — шаг 1 (последние годы Bybit, топ-80)")
    where = {"early": "по всем монетам с ранней историей (≈ портфель 1/N, плечо 1); шаг 2 — последние годы Bybit, которых этот поиск не видел",
             "new": "по новым активам (≈ портфель 1/N, плечо 1); шаг 2 — устоявшиеся монеты (последние годы Bybit и ранняя история), "
                    "которых этот поиск не видел"}.get(window, "по ~80 монетам (≈ портфель 1/80, плечо 1)")
    lines = [title, "",
             f"Прогон {run_id}, {now}. Только исследование. Конфигураций: {len(table)}, подходят по числу сделок: "
             f"{sum(x['eligible'] for x in table)}. " + ("Типичный доход в год на актив (без 10 % крайних с каждой стороны: короткие "
             "истории дают абсурдные годовые цифры) — " if window == "new" else "Средний доход в год на монету — среднее ") + f"{where}.", "",
             "| Правило | Таймфрейм | Вариантов | В плюсе в среднем по рынку | Лучший средний доход в год |", "|---|---|---|---|---|"]
    for _k, f in sorted(fams.items(), key=lambda kv: -(kv[1]["best"] if kv[1]["best"] is not None else -1e9)):
        lines.append(f"| {f['name']} | {f['timeframe']} | {f['configs']} | {f['positive']} из {f['eligible']} | "
                     f"{'–' if f['best'] is None else str(f['best']).replace('.', ',') + ' %'} |")
    step2 = {"early": "последние годы Bybit", "new": "устоявшиеся монеты"}.get(window, "ранняя история")
    lines += ["", f"## {len(picks)} лучших — идут на шаг 2 ({step2}, которых этот поиск не видел)", "",
              "| Правило | Параметры | Выходы | Средний доход в год на монету | Монет в плюсе | Сделок в день (все монеты шага) |", "|---|---|---|---|---|---|"]
    for x in picks:
        s = x["stage1"]
        lines.append(f"| {x['name']} {x['timeframe']} | {'/'.join(str(v) for v in x['params'].values())} | "
                     f"стоп {x['exits']['sl']} ATR" + (f", цель {x['exits']['tp']} R" if x['exits']['tp'] else "") +
                     (f", трейлинг {x['exits']['tr']} ATR" if x['exits']['tr'] else "") + " | "
                     f"{str(s['mean_cagr']).replace('.', ',')} % | {round((s['profitable'] or 0) * 100)} % | {str(s['trades_day']).replace('.', ',')} |")
    (out / "REPORT.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:40]))


if __name__ == "__main__":
    main()
