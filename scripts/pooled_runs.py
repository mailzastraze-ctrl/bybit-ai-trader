"""Registered one-wallet runs (screener/pooled.js) from a protocol file, and their report.

    python scripts/pooled_runs.py union DIR OUT_JSON     # the approvals whose candles the runs need (demo + each run's own)
    python scripts/pooled_runs.py run DIR RUN_ID         # every run of DIR/protocol.json, then DIR/RESULT.md

DIR/protocol.json: {"grid": [...], "runs": {name: {"label": str, "args": [...], "approvals": optional file}}}.
Each run: node screener/pooled.js --approvals A --h1 work/h1 --bybit work/bybit --cache work/uni/candles
--limits work/risk_limits.json --from CUTOFF --lev GRID ARGS --out DIR/result-NAME.json (a later --from in ARGS wins).
"""

from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

DEMO = Path("config/demo-approvals.json")


def _num(x, digits: int = 1) -> str:
    if x is None:
        return "—"
    return f"{float(x):,.{digits}f}".replace(",", " ").replace(".", ",").replace("-", "−")


def union(d: Path, out: Path) -> None:
    proto = json.loads((d / "protocol.json").read_text())
    doc = json.loads(DEMO.read_text())
    for run in proto["runs"].values():
        if run.get("approvals"):
            extra = json.loads(Path(run["approvals"]).read_text())
            for pair, sid in extra["approved"].items():
                doc["approved"].setdefault(pair, sid)
                have = {c["id"] for c in doc["coins"].get(pair) or []}
                doc["coins"].setdefault(pair, []).extend(c for c in extra["coins"].get(pair) or [] if c["id"] not in have)
    out.write_text(json.dumps(doc, ensure_ascii=False))
    print(len(doc["approved"]), "pairs:", ",".join(p.split("/")[0] for p in doc["approved"]))


def run(d: Path, run_id: str) -> None:
    proto = json.loads((d / "protocol.json").read_text())
    cutoff = int(Path("work/cutoff.txt").read_text().strip())
    frm = dt.datetime.fromtimestamp(cutoff / 1000, dt.UTC).strftime("%Y-%m-%d")
    grid = ",".join(f"{x:g}" for x in proto["grid"])
    no_relay = Path("work/no_relay").exists()
    for name, r in proto["runs"].items():
        if no_relay and "bybit" in r["args"]:
            print(f"{name}: Bybit's candles need the relay (main only) – skipped")
            continue
        cmd = ["node", "screener/pooled.js", "--approvals", r.get("approvals") or str(DEMO), "--h1", "work/h1", "--bybit", "work/bybit",
               "--cache", "work/uni/candles", "--m15", "work/m15", "--limits", "work/risk_limits.json", "--from", frm, "--lev", grid, *r["args"],
               "--out", str(d / f"result-{name}.json")]
        print("::group::" + name, flush=True)
        subprocess.run(cmd, check=True)
        print("::endgroup::", flush=True)
    report(d, run_id)


def _row(L: str, x: dict, capital: float) -> str:
    return (f"| {float(L):g}x | {_num(x['final_usdt'], 0)} | ×{_num(x['final'], 2)} | {_num(x['cagr'])} % | {_num(x['maxdd'])} % | "
            f"{_num(x['worst_month'])} % | {x.get('neg_months', '—')} из {x.get('months', '—')} | {_num(x.get('profit_factor'), 2)} | "
            f"{x['liquidations']} | {x.get('stop_beyond_liq', 0)} | {x['capped_liquidity']} | {x['entries']} |")


HEAD = ("| Плечо | Итог, USDT | Капитал × | Доход в год | Худшая просадка | Худший месяц | Месяцев в минусе | Прибыль ÷ убытки | "
        "Ликвидаций | Стоп дальше ликвидации | Урезано ликвидностью | Входов |\n|---|---|---|---|---|---|---|---|---|---|---|---|")


def report(d: Path, run_id: str) -> None:
    proto = json.loads((d / "protocol.json").read_text())
    docs = {k: json.loads((d / f"result-{k}.json").read_text()) for k in proto["runs"] if (d / f"result-{k}.json").exists()}
    lines = [f"# {proto['name']}", "", f"Прогон {run_id}. Протокол записан до прогона: `{d}/protocol.json`.", "",
             "Модель — общий кошелёк (`screener/pooled.js`): новый вход получает 1/N реализованного капитала, не больше свободной маржи; "
             "позиция = маржа × плечо, не больше лимитов Bybit и 5 % оборота Bybit за прошлый час; комиссии, проскальзывание, влияние на цену, "
             "фандинг Bybit; ликвидация по поддерживающей марже ступени лимита риска на экстремуме свечи. Результат каждой сделки — в общий "
             "кошелёк и в следующие входы.", ""]
    m = docs.get("main")
    if m and "7" in m["by"]:
        x, first = m["by"]["7"], m["by"][sorted(m["by"], key=float)[0]]
        lines += ["## Итог при 7x (основной вариант)", "",
                  f"Окно {first['from_day']} — {first['to_day']}, стратегий {m['n']}, депозит {_num(m['capital'], 0)} USDT.", "",
                  f"- Итог: **{_num(x['final_usdt'], 0)} USDT** (×{_num(x['final'], 2)}), доход {_num(x['cagr'])} % в год.",
                  f"- Худшая просадка {_num(x['maxdd'])} %, худший месяц {_num(x['worst_month'])} %, месяцев в минусе {x.get('neg_months')} из {x.get('months')}.",
                  f"- Ликвидаций {x['liquidations']}; входов со стопом дальше цены ликвидации {x.get('stop_beyond_liq', 0)} из {x['entries']}.",
                  f"- Прибыль ÷ убытки {_num(x.get('profit_factor'), 2)}, выигрышных сделок {_num(x.get('win_rate'))} %.", ""]
    cmp = []
    for k, doc in docs.items():
        if "7" in doc["by"]:
            x = doc["by"]["7"]
            cmp.append(f"| {proto['runs'][k]['label']} | {doc['n']} | {_num(x['final_usdt'], 0)} | ×{_num(x['final'], 2)} | {_num(x['cagr'])} % | "
                       f"{_num(x['maxdd'])} % | {_num(x['worst_month'])} % | {x['liquidations']} | {_num(x.get('profit_factor'), 2)} |")
    if cmp:
        lines += ["## Все варианты при 7x", "", "| Вариант | Стратегий | Итог, USDT | Капитал × | Доход в год | Худшая просадка | Худший месяц | "
                  "Ликвидаций | Прибыль ÷ убытки |", "|---|---|---|---|---|---|---|---|---|", *cmp, ""]
    for k, doc in docs.items():
        by = doc["by"]
        first = by[sorted(by, key=float)[0]]
        lines += [f"## {proto['runs'][k]['label']}", "", f"Окно {first['from_day']} — {first['to_day']}, стратегий {doc['n']}"
                  + (f", нет данных: {', '.join(doc['missing'])}" if doc.get("missing") else "") + ".", "", HEAD]
        lines += [_row(L, by[L], doc["capital"]) for L in sorted(by, key=float)]
        if (k in ("main", "with_bel") or proto["runs"][k].get("per")) and "7" in by:
            per = by["7"].get("per") or []
            lines += ["", "По стратегиям при 7x:", "", "| Стратегия | Входов | Ликвидаций | Стоп дальше ликвидации | Урезано ликвидностью | "
                      "Прибыль в кошелёк, USDT |", "|---|---|---|---|---|---|"]
            for p in sorted(per, key=lambda r: -r["pnl"]):
                lines.append(f"| {p['pair'].split('/')[0]} | {p['entries']} | {p.get('liquidations', 0)} | {p.get('stop_beyond_liq', 0)} | "
                             f"{p['capped_liquidity']} | {_num(p['pnl'], 0)} |")
        lines.append("")
    waiting = [proto["runs"][k]["label"] for k in proto["runs"] if k not in docs]
    if waiting:
        lines += ["## Ещё не посчитано", "", "Свечи и лимиты Bybit идут через сервер бота, а он принимает только прогоны из main. "
                  "Эти варианты посчитаются после слияния:", "", *[f"- {x}" for x in waiting], ""]
    lines += ["## Оговорки", "", proto["caveats"], "", "Решения о торговле этот прогон не принимает: состав, 1/11 и 7x владелец задал до прогона."]
    (d / "RESULT.md").write_text("\n".join(lines) + "\n")
    summary = {k: {"label": proto["runs"][k]["label"], "n": doc["n"], "capital": doc["capital"],
                   "from": doc["by"][min(doc["by"], key=float)]["from_day"], "to": doc["by"][min(doc["by"], key=float)]["to_day"],
                   "by": {L: {f: doc["by"][L].get(f) for f in ("final", "final_usdt", "cagr", "maxdd", "worst_month", "neg_months", "months",
                                                                "liquidations", "stop_beyond_liq", "profit_factor", "entries")} for L in doc["by"]},
                   "per7": [{f: p.get(f) for f in ("pair", "entries", "pnl", "liquidations", "stop_beyond_liq", "capped_liquidity",
                                                   "median_size_used")} for p in (doc["by"].get("7") or {}).get("per") or []],
                   "curve7": (doc["by"].get("7") or {}).get("curve") or []}
               for k, doc in docs.items()}
    waiting = {k: proto["runs"][k]["label"] for k in proto["runs"] if k not in docs}
    (d / "summary.json").write_text(json.dumps({"run": run_id, "name": proto["name"], "runs": summary, "waiting": waiting},
                                               ensure_ascii=False, separators=(",", ":")))
    print("\n".join(lines))


if __name__ == "__main__":
    what, d = sys.argv[1], Path(sys.argv[2])
    if what == "union":
        union(d, Path(sys.argv[3]))
    elif what == "run":
        run(d, sys.argv[3])
    else:
        report(d, sys.argv[3])
