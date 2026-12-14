"""Research only: plain-language report of research/stability/scorecard.json (owner's criteria, 13.12.2026)."""
import json
import sys
from pathlib import Path

ICON = {"green": "🟢", "yellow": "🟡", "red": "🔴"}


def pct(v, sign=True):
    if v is None:
        return "—"
    s = f"{v:+.1f}" if sign else f"{v:.1f}"
    return s.replace(".", ",") + " %"


def num(v):
    return "—" if v is None else str(v).replace(".", ",")


def block_label(b):
    return f"{b['from'][8:10]}.{b['from'][5:7]}.{b['from'][2:4]}–{b['to'][8:10]}.{b['to'][5:7]}.{b['to'][2:4]}"


def render(sc):
    out = []
    w = out.append
    w(f"# Карта стабильности стратегий — данные по {sc['end']}")
    w("")
    w("Критерии владельца (13.12.2026): общая доходность и стабильность за всю историю, доходность и стабильность за "
      "последний год и за последние 3 месяца, вся история по кварталам (по 3 месяца, отсчёт от последнего полного дня). "
      "Точные рецепты, свечи и фандинг Bybit, исполнение по часу, комиссии и проскальзывание. Каждая стратегия — одна на "
      "своей монете, весь кошелёк, без плеча. Портфель — как на демо: общий кошелёк, "
      f"1/{(sc.get('portfolio', {}).get('live') or {}).get('shares', 10)} на вход, 7x, ликвидация всегда дальше стопа (с 13.12).")
    w("")
    w(f"Правило вердикта (зафиксировано до прогона): 🟢 стабильная — за всю историю прибыль ≥ {num(sc['rule']['fullPF'])} убытков, "
      f"в плюсе ≥ {sc['rule']['positiveShare']} % кварталов, просадка ≤ {sc['rule'].get('maxDD', 35)} %, худший квартал не хуже {sc['rule'].get('worstBlock', -15)} %, последний год в плюсе, последние 3 месяца не в минусе, история ≥ 1,5 лет; "
      "🔴 слабая — вся история или последний год в минусе, либо в плюсе меньше половины кварталов; иначе 🟡 под наблюдением.")
    w("")
    p = sc.get("portfolio", {}).get("live")
    if p:
        fr = p["fresh"]
        y, q, f = fr["year"], fr["q"], p["full"]
        cap = f"{fr['capital']:,}".replace(",", " ")
        w(f"## Портфель демо ({', '.join(p['strategies'])}; 1/{p['shares']} на вход, {p['leverage']}x)")
        w("")
        w(f"Год, 3 месяца и каждый квартал — отдельный прогон с депозита {cap} USDT (как если бы компания стартовала в начале периода).")
        w("")
        off = [s["coin"] for s in sc.get("atlas") or [] if s["role"] == "active"]
        if off:
            w(f"Без {', '.join(off)} (рецепт Atlas на 45-минутных свечах: этот прогон по часам его не считает, его история — в таблице "
              f"ниже по экзамену Atlas): в этом портфеле его доля 1/{p['shares']} не используется.")
            w("")
        w("| | Доходность | Худшая просадка | Сделок | Прибыль/убыток | Ликвидаций |")
        w("|---|---|---|---|---|---|")
        w(f"| Последний год | {pct(y['ret'])} | {pct(y['dd'], False)} | {y['n']} | {num(y['pf'])} | {y['liqs']} |")
        w(f"| Последние 3 месяца | {pct(q['ret'])} | {pct(q['dd'], False)} | {q['n']} | {num(q['pf'])} | {q['liqs']} |")
        w(f"| Вся история подряд ({f['from']} → {f['to']}, с реинвестированием) | в год {pct(f['cagr'])} | {pct(f['dd'], False)} | {f['n']} | {num(f['pf'])} | {p['liqs']} |")
        w("")
        w(f"Кварталов в плюсе: {fr['positiveBlocks']} из {fr['wholeBlocks']}; худший квартал {pct(fr['worstBlock'])}; ликвидаций во всех кварталах {fr['liqs']}.")
        for key, label in (("live_stress2", "издержки ×2"), ("live_1x", "без плеча (1x)"), ("even_shares", f"1/{len(p['strategies'])} вместо 1/{p['shares']}"),
                           ("plain7x", "как было до 13.12: 7x без защиты от ликвидации")):
            v = sc["portfolio"].get(key)
            if v:
                vf = v["fresh"]
                w(f"- {label}: год {pct(vf['year']['ret'])} (просадка {pct(vf['year']['dd'], False)}), 3 месяца {pct(vf['q']['ret'])}; кварталов в плюсе {vf['positiveBlocks']} из {vf['wholeBlocks']}, худший {pct(vf['worstBlock'])}; ликвидаций в кварталах {vf['liqs']}.")
        w("")
        w("| Квартал | Портфель | Просадка | Ликвидаций | Стратегий с историей | BTC | Рынок |")
        w("|---|---|---|---|---|---|---|")
        for b in fr["blocks"]:
            w(f"| {block_label(b)}{' (неполный)' if b['partial'] else ''} | {pct(b['ret'])} | {pct(b['dd'], False)} | {b['liqs']} | {b.get('live', '—')} | {pct(b['btc'])} | {b['regime']} |")
        w("")
    for role, title in (("active", "Стратегии в торговле"), ("retired", "Снятые с новых входов (для сравнения)")):
        rows = [s for s in sc["strategies"] + (sc.get("atlas") or []) if s["role"] == role]
        if not rows:
            continue
        w(f"## {title}")
        w("")
        w("| | Монета | Вся история: в год / просадка / кварталов в плюсе | Последний год: доходность / просадка / сделок | 3 месяца: доходность / сделок | Издержки ×2, год |")
        w("|---|---|---|---|---|---|")
        for s in rows:
            f, y, q = s["full"], s["year"], s["q"]
            w(f"| {ICON[s['verdict']['level']]} | {s['coin']} {s['timeframe']}{' (Atlas)' if s.get('source') == 'atlas' else ''} | {pct(f['cagr'])} / {pct(f['dd'], False)} / {f['positiveBlocks']} из {f['blocks']} "
              f"| {pct(y['ret'])} / {pct(y['dd'], False)} / {y['n']} | {pct(q['ret']) if q else '—'} / {q['n'] if q else 0} "
              f"| {pct(s['stress2']['year']['ret']) if s['stress2'].get('year') else '—'} |")
        w("")
        for s in rows:
            w(f"### {ICON[s['verdict']['level']]} {s['coin']} — {s['name']}, {s['timeframe']} ({s['verdict']['text']})")
            if s["verdict"]["why"]:
                w("Почему: " + "; ".join(s["verdict"]["why"]) + ".")
            if s.get("source") == "atlas":
                passed = "прошёл" if s["atlas_verdict"]["level"] == "green" else "не прошёл"
                w(f"Считал движок Atlas {s.get('engine') or ''} на всей истории Bybit (экзамен по {s.get('exam_end') or '—'}): 45-минутные свечи, "
                  f"комиссии, проскальзывание и фандинг; каждый квартал — отдельный прогон. История с {s['first']} ({num(s['full']['years'])} г.), "
                  f"прибыль/убыток {num(s['full']['pf'])}, сделок {s['full']['n']}; издержки ×2 за всю историю "
                  f"{pct((s['stress2'].get('full') or {}).get('ret'))}. Экзамен Atlas (те же пороги, только «прошёл / не прошёл»): {passed}. "
                  "В портфель выше не входит.")
            else:
                w(f"История с {s['first']} ({num(s['full']['years'])} г.), прибыль/убыток {num(s['full']['pf'])}, ровность роста {num(s['full'].get('r2'))}; "
                  f"стоп в среднем в {num(s.get('medianStop'))} % от входа, при 7x стоп дальше ликвидации у {num(s.get('stopBeyondLiq7'))} % входов.")
            w("")
            w("| Квартал | Стратегия | Просадка | Сделок | Монета | BTC | Рынок |")
            w("|---|---|---|---|---|---|---|")
            for b in s["blocks"]:
                w(f"| {block_label(b)}{' (неполный)' if b['partial'] else ''} | {pct(b['ret'])} | {pct(b['dd'], False)} | {b['n']} | {pct(b['coin'])} | {pct(b['btc'])} | {b['regime']} |")
            reg = s.get("regimes") or {}
            if reg:
                parts = [f"{k}: {v['n']} сделок, в среднем {pct(v['avg'])}, прибыль/убыток {num(v['pf'])}" for k, v in sorted(reg.items())]
                w("")
                w("Рынок за 30 дней до входа (BTC) — " + "; ".join(parts) + ".")
            w("")
    if sc.get("errors"):
        w("## Не посчитано")
        for e in sc["errors"]:
            w(f"- {e['pair']}: {e['error']}")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    dst.write_text(render(json.loads(src.read_text())))
