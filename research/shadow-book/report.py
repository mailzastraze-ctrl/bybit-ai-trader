"""Research only: research/shadow-book/REPORT.md – the virtual forward record of the shadow book and the pipeline of
candidates (docs/PIPELINE.md), in Russian."""
import json
import sys
from pathlib import Path

GROUP = {"A": "50 лучших по всей истории (критерии владельца)", "B": "25 лучших по последнему году",
         "C": "текущий состав демо (виртуально)"}
CLASS_ORDER = ["A", "B", "C", "D+", "D−"]


def pct(v, sign=True):
    return "—" if v is None else (f"{v:+.1f} %" if sign else f"{v:.1f} %").replace(".", ",")


def num(v):
    return "—" if v is None else str(v).replace(".", ",")


def when(s):
    return "—" if not s else s[:16].replace("T", " ")


def rule_text(r):
    rr = r["rule"]
    return (f"PF ≥ {num(rr['minPf'])} (и ≥ {num(rr['pfShare'])} × PF истории), ≥ {rr['minTrades']} закрытых сделок в тени, "
            f"доходность в тени > 0, просадка в тени ≤ {num(rr['ddMult'])} × просадки истории, средняя сделка в тени выше нуля "
            f"с запасом в {num(rr.get('minT', 0))} своей погрешности (на случайных данных такое проходят 2 из 100)")


def main(src, dst):
    s = json.loads(Path(src).read_text())
    out = [f"# Тень: виртуальная торговля и конвейер кандидатов — данные по {s['end'][:16].replace('T', ' ')} UTC", "",
           "Каждая стратегия торгует виртуально с часа своей заморозки (без отбора задним числом): 1x, весь кошелёк; "
           "группы A–C — один кошелёк, равные доли; группа D (весь пул) — средняя по её рецептам. Открытые позиции оценены по "
           "последнему закрытому часу. PF и доля выигрышей — только по закрытым сделкам; «BTC» — изменение цены BTC за те же "
           "часы, для сравнения.", ""]
    w = out.append
    cov = s.get("coverage")
    if cov:
        w(f"Покрытие: {cov['current']}/{cov['total']} актуальных, {cov['stale']} с сохранённой записью, "
          f"{cov['never_covered']} без записи; закрытых сделок {cov['current_closed']} актуальных + "
          f"{cov['retained_closed']} сохранённых (не участвуют в текущем отборе).")
        if cov.get("delisted"):
            w(f"Делистинг: {cov['delisted']} замороженных рецептов архивированы отдельно "
              f"({cov['delisted_complete']} подтверждены до окончания торгов, "
              f"{cov['delisted_closed']} сохранённых закрытых сделок; {cov['delisted']-cov['delisted_complete']} архивов неполны; расчёт неизвестен. Из подтверждённых {cov['delisted_settlement_pending']} "
              "открытых позиций требуют фактической расчётной цены контракта). "
              "Они не участвуют в отборе; прибыль по незавершённому расчёту не считается.")
        w("")
    if (s.get("groups", {}).get("C") or {}).get("standalone_15m"):
        w("Atlas SOL: самостоятельная запись на native 15m и сигналах 45m; общий кошелёк C остаётся сопоставимым "
          "часовым портфелем и явно не включает эту 15m стратегию.")
        w("")
    policy = s.get("regime_policy")
    if policy:
        w(f"Проспективный эксперимент {policy['id']} с {policy['from']}: отдельный контроль и фильтр BTC; "
          "не влияет на демо или выдвижение кандидатов.")
        w("")
    w("| Группа | С | Стратегий | Доходность | BTC за то же время | Просадка | Сделок (откр.) | PF |")
    w("|---|---|---|---|---|---|---|---|")
    for g, x in sorted(s["groups"].items()):
        if x.get("kind") == "pool":
            for name, y in (("весь пул — кандидаты по истории", x.get("candidates") or {}), ("весь пул — контроль", x.get("control") or {})):
                w(f"| {g}: {name} | {when(x['from'])} | {y.get('usable', 0)}/{y.get('members', 0)} | {pct(y.get('mean'))} в среднем | "
                  f"{pct(x.get('btc'))} | — | {y.get('n', 0)} ({y.get('open', 0)}) | {num(y.get('pf'))} |")
            continue
        w(f"| {GROUP.get(g, g)} | {when(x['from'])} | {x['usable']}/{x['members']} | {pct(x.get('ret'))} | "
          f"{pct(x.get('btc'))} | {pct(x.get('dd'), False)} | {x.get('n', 0)} ({x.get('open', 0)}) | "
          f"{x.get('pf') if x.get('pf') is not None else '—'} |")
    p = s.get("pipeline")
    rows = [r for r in s["strategies"] if r.get("fwd")]
    if p:
        c = p.get("counts") or {}
        w("")
        w("## Конвейер кандидатов")
        w("")
        w(f"Правило выдвижения (записано 15.12.2026 до первой записи): {rule_text(p)}. Выдвигаются только рецепты с правилом по "
          "истории (A — вся история, B — последний год, D — критерии владельца или «смесь»); у остальных рецептов пула правила нет, "
          "это контрольная группа. Решение о допуске к демо — только слово владельца.")
        w("")
        w(f"Сейчас: в тени {c.get('в тени', 0)}, выдвинуто {c.get('выдвинут', 0)}, отсеяно {c.get('отсеян', 0)}, контроль "
          f"{c.get('контроль', 0) + c.get('контроль: прошёл бы по тени', 0)} (из них прошли бы по одной тени — "
          f"{c.get('контроль: прошёл бы по тени', 0)}), в составе демо {c.get('в составе', 0)}.")
        nom = [r for r in rows if r.get("status") == "выдвинут"]
        nom.sort(key=lambda r: r.get("nominated") or "")
        if nom:
            w("")
            w("| # | Монета | ТФ | Стратегия | Правило | Выдвинут | В тени | Сделок | PF | История: в год / PF |")
            w("|---|---|---|---|---|---|---|---|---|---|")
            for i, r in enumerate(nom, 1):
                f, e = r["fwd"], r.get("evidence") or {}
                w(f"| {i} | {r['coin']} | {r['timeframe']} | {r['strategy']} {json.dumps(r['params'], ensure_ascii=False)} | {r['rule']} | "
                  f"{when(r.get('nominated'))} | {pct(f['ret'])} | {f['n']} ({f['open']}) | {num(f['pf'])} | {pct(e.get('cagr'))} / {num(e.get('pf'))} |")
        w("")
        w("### Самопроверка")
        w("")
        cls = p.get("classes") or {}
        months = [m for m in p.get("monthly") or [] if m.get("classes")]
        if months:
            w("Средняя доходность рецепта за месяц (в скобках — доля в плюсе среди тех, у кого была сделка):")
            w("")
            w("| Месяц | " + " | ".join(cls.get(k, k) for k in CLASS_ORDER) + " |")
            w("|---|" + "---|" * len(CLASS_ORDER))
            for m in months:
                cells = []
                for k in CLASS_ORDER:
                    z = m["classes"].get(k)
                    cells.append("—" if not z else f"{pct(z['mean'])} ({'—' if z['positive'] is None else num(round(z['positive']))} %, {z['n']})")
                w(f"| {m['month']} ({m['from'][8:10]}–{m['to'][8:10]}) | " + " | ".join(cells) + " |")
        else:
            w("Месячной записи ещё нет: месяц считается, когда в нём есть хотя бы неделя записи.")
        w("")
        a, fo, days = p.get("after") or {}, p.get("forward_only") or {}, (p.get("rule") or {}).get("afterDays", 30)
        if a.get("n"):
            w(f"- Выдвинутые, {days} дней после выдвижения: {a['n']}, в среднем {pct(a['mean'])}, в плюсе {num(a['positive'])} %; "
              f"контроль за те же дни {pct(a.get('control'))}; лучше контроля {num(a.get('beat'))} %.")
        else:
            w(f"- Выдвинутых с {days} днями после выдвижения ещё нет.")
        if fo.get("n"):
            w(f"- Для сравнения — контроль, прошедший только по тени (без правила по истории): {fo['n']}, в среднем {pct(fo['mean'])}, "
              f"лучше контроля {num(fo.get('beat'))} %. Если выдвинутые не лучше этой строки, история при отборе ничего не добавляет.")
    w("")
    attr = (s.get("attribution") or {}).get("current") or {}
    if attr:
        w("## Разбор закрытых сделок")
        w("")
        w("Сделки разных рецептов могут дублировать один рыночный эпизод; суммы — результаты "
          "самостоятельных виртуальных кошельков, не результат одного портфеля.")
        w("")
        w("| Сегмент | Закрыто | Прибыльных | Убыточных | PF | Чистый P/L USDT | Комиссии | Funding |")
        w("|---|---:|---:|---:|---:|---:|---:|---:|")
        for key in sorted(k for k in attr if k == "all" or k.startswith(("side:", "exit:", "regime:", "side_regime:"))):
            b = attr[key]
            w(f"| {key} | {b['n']} | {b['wins']} | {b['losses']} | {num(b['pf'])} | "
              f"{b['net']:.2f} | {b['fees']:.2f} | {b['funding']:.2f} |")
        exp = s.get("regime_summary") or {}
        w("")
        w(f"Проспективная проверка режима: {exp.get('recipes', 0)} рецептов; "
          f"закрытых сделок контроль {exp.get('baseline_closed', 0)}, фильтр {exp.get('filtered_closed', 0)}; "
          f"отклонено входов {exp.get('blocked', 0)}; средняя разница доходности в п.п. "
          f"{num(exp.get('mean_return_delta'))}. Не считать копии независимыми наблюдениями.")
        w("")
    quality_present = any("quality" in r for r in rows)
    feature_path = Path(__file__).with_name("new-feature") / "shadow.json"
    if feature_path.exists():
        feature = json.loads(feature_path.read_text())
        w(f"Отдельная теневая книга [new-feature](new-feature/RESULT.md), "
          f"заморозка {feature['freeze']}, рецептов {len(feature['recipes'])}, "
          f"закрытых форвардных сделок {len(feature['closed'])}.")
        w("")
    w("## Рецепты с подтверждёнными сделками" if quality_present else "## Лучшие в тени")
    w("")
    best = sorted((r for r in rows if r.get("group") != "D" or r.get("rule")), key=lambda r: -(r["fwd"]["ret"]))
    if quality_present:
        live = [r for r in rows if (r.get("quality") or {}).get("status") == "live"]
        w(f"Живых {len(live)}, noise {len(s['strategies']) - len(live)}. "
          "Требуются ≥15 закрытых сделок, PF ≥1,30 и положительная нижняя граница среднего P/L.")
        w("")
        best = sorted(live, key=lambda r: -(r["fwd"]["ret"]))[:40]
    else:
        best = [r for r in best if r.get("group") == "C"] + [r for r in best if r.get("group") != "C"][:40]
    w("| # | Группа | Монета | ТФ | Стратегия | Статус | Вперёд | Сделок | PF | История: в год / год |")
    w("|---|---|---|---|---|---|---|---|---|---|")
    for i, r in enumerate(best, 1):
        f, e = r["fwd"], r.get("evidence") or {}
        w(f"| {i} | {r['group']} | {r['coin']} | {r['timeframe']} | {r['strategy']} {json.dumps(r['params'], ensure_ascii=False)} | "
          f"{r.get('status') or '—'} | {pct(f['ret'])} | {f['n']} ({f['open']}) | {num(f['pf'])} | {pct(e.get('cagr'))} / {pct(e.get('year'))} |")
    retired = [r for r in s["strategies"] if r.get("terminal")]
    if retired:
        w("")
        w("## Архив делистингов")
        w("")
        for coin in sorted({r["coin"] for r in retired}):
            rr = [r for r in retired if r["coin"] == coin]
            t = rr[0]["terminal"]
            w(f"- {coin}: {len(rr)} рецептов, завершение торгов {t['at']}, "
              f"{sum(r['terminal']['complete'] for r in rr)} проверены до окончания торгов; "
              f"{sum((r.get('last_good') or {}).get('fwd', {}).get('n', 0) for r in rr)} закрытых сделок. "
              f"[Объявление Bybit]({t['source']}).")
    bad = [r for r in s["strategies"] if r.get("error") and not (r.get("terminal") or {}).get("complete")]
    if bad:
        w("")
        w(f"Не посчитано ({len(bad)}): " + "; ".join(f"{r['coin']} {r['id']}: {r['error']}" for r in bad[:12]))
    other = [e for e in s.get("errors") or [] if not e.get("id")]
    if other:
        w("")
        w("Ошибки данных: " + "; ".join(f"{e.get('pair', '?')}: {e.get('error', '')}" for e in other[:6]))
    Path(dst).write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
