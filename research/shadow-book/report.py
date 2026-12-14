"""Research only: research/shadow-book/REPORT.md – the virtual forward record of the shadow book, in Russian."""
import json
import sys
from pathlib import Path

GROUP = {"A": "50 лучших по всей истории (критерии владельца)", "B": "25 лучших по последнему году",
         "C": "текущий состав демо (виртуально)"}


def pct(v, sign=True):
    return "—" if v is None else (f"{v:+.1f} %" if sign else f"{v:.1f} %").replace(".", ",")


def main(src, dst):
    s = json.loads(Path(src).read_text())
    out = [f"# Тень: виртуальная торговля — данные по {s['end'][:16].replace('T', ' ')} UTC", "",
           "Каждая стратегия торгует виртуально с часа своей заморозки (без отбора задним числом): 1x, весь кошелёк; "
           "группа — один кошелёк, равные доли. Открытые позиции оценены по последнему закрытому часу. "
           "PF и доля выигрышей — только по закрытым сделкам; «BTC» — изменение цены BTC за те же часы, для сравнения.", ""]
    w = out.append
    w("| Группа | С | Стратегий | Доходность | BTC за то же время | Просадка | Сделок (откр.) | PF |")
    w("|---|---|---|---|---|---|---|---|")
    for g, x in sorted(s["groups"].items()):
        w(f"| {GROUP.get(g, g)} | {x['from'][:16].replace('T', ' ')} | {x['usable']}/{x['members']} | {pct(x.get('ret'))} | "
          f"{pct(x.get('btc'))} | {pct(x.get('dd'), False)} | {x.get('n', 0)} ({x.get('open', 0)}) | "
          f"{x.get('pf') if x.get('pf') is not None else '—'} |")
    w("")
    rows = sorted((r for r in s["strategies"] if r.get("fwd")), key=lambda r: -(r["fwd"]["ret"]))
    w("| # | Группа | Монета | ТФ | Стратегия | Вперёд | Сделок | PF | История: в год / год |")
    w("|---|---|---|---|---|---|---|---|---|")
    for i, r in enumerate(rows, 1):
        f, e = r["fwd"], r.get("evidence") or {}
        w(f"| {i} | {r['group']} | {r['coin']} | {r['timeframe']} | {r['strategy']} {json.dumps(r['params'], ensure_ascii=False)} | "
          f"{pct(f['ret'])} | {f['n']} ({f['open']}) | {f['pf'] if f['pf'] is not None else '—'} | {pct(e.get('cagr'))} / {pct(e.get('year'))} |")
    bad = [r for r in s["strategies"] if r.get("error")]
    if bad:
        w("")
        w("Не посчитано: " + "; ".join(f"{r['coin']} {r['id']}: {r['error']}" for r in bad[:12]))
    other = [e for e in s.get("errors") or [] if not e.get("id")]
    if other:
        w("")
        w("Ошибки данных: " + "; ".join(f"{e.get('pair', '?')}: {e.get('error', '')}" for e in other[:6]))
    Path(dst).write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
