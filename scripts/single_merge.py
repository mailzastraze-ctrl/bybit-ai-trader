"""Single-asset champions, stage 1 merge (single.yml; research/single/protocol.json): the per-asset picks of every
shard → research/single/picks.json and the stage-1 report.

    python scripts/single_merge.py RAW_DIR OUT_DIR RUN_ID
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

NAMES = {"zscore": "Z-score: возврат к среднему", "supertrend": "SuperTrend", "macd": "MACD", "adx_di": "ADX + DI",
         "hma_trend": "Разворот Hull MA", "rsi_revert": "RSI: возврат к среднему", "stoch": "Стохастик",
         "ema_cross": "Пересечение EMA", "bb_revert": "Полосы Боллинджера: возврат", "donchian": "Пробой Дончиана"}


def _num(v, nd: int = 1) -> str:
    try:
        return f"{float(v):.{nd}f}".replace(".", ",").replace("-", "−")
    except (TypeError, ValueError):
        return "–"


def main() -> None:
    raw, out, run_id = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    rev = len(sys.argv) > 4 and sys.argv[4] == "recent"
    split = len(sys.argv) > 4 and sys.argv[4] == "split"
    coins = []
    for f in sorted(raw.rglob("single-*.json")):
        coins += json.loads(f.read_text()).get("coins") or []
    picks = [p | {"name": NAMES.get(p["strategy"], p["strategy"])} for c in coins for p in c.get("picks") or []]
    searched = [c for c in coins if c.get("tested")]
    now = datetime.now(UTC).isoformat(timespec="seconds")
    out.mkdir(parents=True, exist_ok=True)
    (out / "picks.json").write_text(json.dumps({"created": now, "run_id": run_id, "picks": picks,
                                                "coins": [{k: c.get(k) for k in ("pair", "days", "tested", "passed")} for c in coins]},
                                               ensure_ascii=False, indent=0))
    title = ("# Одиночные чемпионы, обратное направление — шаг 1: поиск на годах Bybit каждого актива" if rev else
             "# Одиночные чемпионы без ранней истории — шаг 1: поиск на годах Bybit до 01.12.2025" if split else
             "# Одиночные чемпионы — шаг 1: поиск на ранней истории каждого актива")
    lines = [title, "",
             f"Прогон {run_id}, {now}. Только исследование. Активов с ≥ 2 годами {'на Bybit' if rev else 'ранней истории'}: {len(searched)} "
             f"(из {len(coins)}). На каждом — {searched[0]['tested'] if searched else 0} вариантов. "
             "Кандидат: ≥ 30 сделок, в плюсе, прибыль ÷ убытки ≥ 1,3, просадка ≤ 35 %, в плюсе в обеих половинах периода. "
             f"На шаг 2 ({'ранняя история Binance' if rev else 'годы Bybit'} этого же актива, которых поиск не видел) идут {len(picks)} — до 3 лучших на актив.", "",
             f"| Актив | {'Годы Bybit' if rev else 'Ранняя история'}, дней | Кандидатов | Лучшее правило | Доход в год | Просадка | Сделок |", "|---|---|---|---|---|---|---|"]
    for c in sorted(searched, key=lambda c: -(c["picks"][0]["early"]["sharpe"] if c.get("picks") else -1e9)):
        p = (c.get("picks") or [None])[0]
        lines.append(f"| {c['pair'].split('/')[0]} | {c['days']} | {c['passed']} | " + (
            f"{NAMES.get(p['strategy'], p['strategy'])} {p['timeframe']} {'/'.join(str(v) for v in p['params'].values())} | "
            f"{_num(p['early']['cagr'])} % | {_num(p['early']['dd'])} % | {p['early']['trades']} |" if p else "– | – | – | – |"))
    (out / "REPORT.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:30]))


if __name__ == "__main__":
    main()
