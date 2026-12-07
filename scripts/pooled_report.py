"""The one-wallet model's report (research/portfolio-pooled/protocol.json): RESULT.md and optimum.json.

    python scripts/pooled_report.py DIR RUN_ID     # DIR: result-main.json, result-no_mnt.json, result-big.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prehistory_report import _num  # noqa: E402

RUNS = {"main": "12 стратегий, депозит 57 744 USDT", "no_mnt": "без MNT", "big": "12 стратегий, депозит 1 000 000 USDT"}


def pick(by: dict) -> dict:
    levs = sorted(by, key=float)
    calmar = max(levs, key=lambda L: ((by[L].get("calmar") or -1e9), -float(L)))
    ret = max(levs, key=lambda L: by[L]["final"])
    d30 = [L for L in levs if by[L]["maxdd"] <= 30]
    d50 = [L for L in levs if by[L]["maxdd"] <= 50]
    return {"calmar": calmar, "max_return": ret, "dd30": max(d30, key=float) if d30 else None, "dd50": max(d50, key=float) if d50 else None}


def main() -> None:
    d, run_id = Path(sys.argv[1]), sys.argv[2]
    docs = {k: json.loads((d / f"result-{k}.json").read_text()) for k in RUNS if (d / f"result-{k}.json").exists()}
    lines = ["# Единая портфельная модель — итог", "",
             f"Прогон {run_id}. Общий кошелёк: новый вход получает 1/N реализованного капитала (без нереализованной прибыли и убытков), "
             "не больше свободной маржи; позиция = маржа × плечо, не больше лимитов Bybit при этом плече и 5 % оборота Bybit за прошлый час; "
             "комиссии, проскальзывание, влияние на цену (квадратный корень), фандинг Bybit, ликвидации. Результат каждой сделки — в общий "
             "кошелёк; после убытка или ликвидации следующий вход снова получает 1/N.", ""]
    best = {}
    for k, name in RUNS.items():
        doc = docs.get(k)
        if not doc:
            continue
        by = doc["by"]
        b = best[k] = pick(by)
        first = by[sorted(by, key=float)[0]]
        lines += [f"## {name}", "", f"Окно {first['from_day']} — {first['to_day']}, стратегий {doc['n']}.", "",
                  "| Плечо | Капитал × | Доход в год | Худшая просадка | Доход ÷ просадка | Шарп | Худший месяц | Ликвидаций | Урезано лимитом Bybit | Урезано ликвидностью | Нет свободной маржи |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
        for L in sorted(by, key=float):
            x = by[L]
            mark = []
            if L == b["calmar"]:
                mark.append("баланс")
            if L == b["max_return"]:
                mark.append("макс. доход")
            lines.append(f"| {float(L):g}x{' ← ' + ', '.join(mark) if mark else ''} | ×{_num(x['final'], 2)} | {_num(x['cagr'])} % | {_num(x['maxdd'])} % | "
                         f"{_num(x.get('calmar'), 2)} | {_num(x.get('sharpe'), 2)} | {_num(x['worst_month'])} % | {x['liquidations']} | "
                         f"{x['capped_exchange']} | {x['capped_liquidity']} | {x['skipped_no_margin']} из {x['entries'] + x['skipped_no_margin']} |")
        L2 = "2" if "2" in by else sorted(by, key=float)[0]
        per = by[L2].get("per") or []
        if per:
            lines += ["", f"По стратегиям при {float(L2):g}x: оборот Bybit за час (медиана в момент входа) и какая доля желаемой позиции досталась "
                      "после потолка ликвидности (медиана).", "",
                      "| Стратегия | Входов | Урезано ликвидностью | Оборот за час, USDT | Доля позиции | Прибыль в кошелёк, USDT |", "|---|---|---|---|---|---|"]
            for x in sorted(per, key=lambda r: -r["pnl"]):
                lines.append(f"| {x['pair'].split('/')[0]} | {x['entries']} | {x['capped_liquidity']} | {_num(x['median_hour_turnover'], 0)} | "
                             f"{_num(x['median_size_used'] * 100, 0)} % | {_num(x['pnl'], 0)} |")
        d30 = f"{float(b['dd30']):g}x" if b["dd30"] else "нет"
        d50 = f"{float(b['dd50']):g}x" if b["dd50"] else "нет"
        lines += ["", f"Лучший баланс доходности и просадки: **{float(b['calmar']):g}x**; наибольший доход: {float(b['max_return']):g}x; "
                  f"наибольшее плечо с просадкой ≤ 30 %: {d30}; ≤ 50 %: {d50}.", ""]
    m = best.get("main")
    if m:
        lines.append(f"**Итог: оптимальный баланс доходности и просадки — {float(m['calmar']):g}x** (наибольшее отношение годового дохода к худшей "
                     "просадке). История завышает результат: окно содержит годы проверки наших стратегий и годы отбора стратегий ChatGPT. "
                     "Плечо демо пока 2x, меняется только по слову владельца.")
    (d / "RESULT.md").write_text("\n".join(lines) + "\n")
    (d / "optimum.json").write_text(json.dumps({"run": run_id, "best": best}, ensure_ascii=False))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
