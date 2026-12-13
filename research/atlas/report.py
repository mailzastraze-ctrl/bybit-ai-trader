"""Research only: research/atlas/EXAM.md – the Atlas strategies on their whole history by the owner's criteria,
the new MNT next to the MNT that trades (research/stability/scorecard.json), the reproduction of Atlas' own
year (atlas/validation) and the bot's signal parity (parity.json)."""
import json
import pathlib

P = pathlib.Path
exam = json.loads(P("research/atlas/exam.json").read_text())
parity = json.loads(P("research/atlas/parity.json").read_text()) if P("research/atlas/parity.json").exists() else {}
card = json.loads(P("research/stability/scorecard.json").read_text())
valid = json.loads(P("atlas/validation/SOL_MNT_Q4_replay.json").read_text())
VERDICT = {"green": "зелёный", "yellow": "жёлтый", "red": "красный"}


def f(x, d=1):
    return "—" if x is None else f"{x:+.{d}f} %"


def win(w):
    return "—" if not w else f"{w['ret']:+.1f} % · PF {w['pf']:.2f} · просадка {w['dd']:.1f} % · {w['n']} сделок"


lines = [f"# Atlas: две стратегии на всей истории Bybit ({exam['end']})", "",
         "Атлас выбирает по последнему году. Здесь та же конфигурация тем же движком (сигналы, исполнение, комиссии, "
         "проскальзывание, funding) прогнана на всей истории контракта и разбита на 3-месячные кварталы — "
         "критерии владельца. 1x, вся ставка в сделке, каждый квартал считается отдельно (как кварталы Атласа).", ""]
mnt_now = next((s for s in card.get("strategies", []) if s.get("coin") == "MNT" and s.get("role") == "active"), None)
for r in exam["results"]:
    lines += [f"## {r['name']} (`{r['id']}`)", "",
              f"* Вся история {r['from']} → {r['to']} ({r['years']:.1f} г.): **{r['full']['ret']:+.0f} %**, "
              f"в год {r['cagr']:+.1f} %, PF {r['full']['pf']:.2f}, просадка {r['full']['dd']:.1f} %, {r['full']['n']} сделок",
              f"* Кварталы в плюсе: **{r['positive']}**, худший квартал {r['worstBlock']:+.1f} %",
              f"* Последний год: {win(r['year'])}", f"* Последние 3 месяца: {win(r['q'])}",
              f"* С удвоенными издержками: {r['stress']['ret']:+.0f} %, PF {r['stress']['pf']:.2f}",
              f"* Вердикт по правилу владельца: **{VERDICT.get(r['verdict'], r['verdict'])}**"
              + (f" — {', '.join(r['reasons'])}" if r["reasons"] else ""), "",
              "| Квартал | Доходность | PF | Просадка | Сделок | Монета |", "|---|---|---|---|---|---|"]
    for b in r["blocks"]:
        lines.append(f"| {b['from']} → {b['to']}{' (неполный)' if b.get('partial') else ''} | {b['ret']:+.1f} % | "
                     f"{b['pf']:.2f} | {b['dd']:.1f} % | {b['n']} | {b['coin']:+.0f} % |")
    v = next((x["result"] for x in valid["results"] if x["result"]["id"] == r["id"]), None)
    if v and r.get("atlasYear"):
        lines += ["", "Проверка движка: год Атласа заново (наш прогон / отчёт Атласа):"]
        for i, (mine, theirs) in enumerate(zip(r["atlasYear"], v["quarters"], strict=False)):
            lines.append(f"* Q{i + 1}: {mine['ret']:+.1f} % / {100 * theirs['return']:+.1f} %, сделок {mine['n']} / {theirs['trades']}, "
                         f"PF {mine['pf']:.2f} / {theirs['pf']:.2f}")
    lines.append("")
    if r["symbol"] == "MNTUSDT" and mnt_now:
        full, by = mnt_now["full"], {b["from"]: b for b in mnt_now["blocks"]}
        lines += ["### Новая MNT рядом с той, что торгует", "",
                  f"Торгует: {mnt_now['name']} — с {full['from']}: в год {full['cagr']:+.1f} %, PF {full['pf']:.2f}, "
                  f"просадка {full['dd']:.1f} %, кварталы {full['positiveBlocks']}/{full['blocks']}; год {win(mnt_now['year'])}; "
                  f"3 месяца {win(mnt_now['q'])}.", "",
                  "| Квартал | Новая (Atlas 45m) | Текущая (MACD 2h) |", "|---|---|---|"]
        for b in r["blocks"]:
            o = by.get(b["from"])
            lines.append(f"| {b['from']} → {b['to']} | {b['ret']:+.1f} % | {f(o and o['ret'])} |")
        lines += ["", "Методика текущей — часовой прогон research/stability (комиссии и проскальзывание свои), "
                  "новой — прогон Атласа на 15-минутных свечах; обе 1x, вся ставка, те же календарные кварталы.", ""]
if parity:
    lines += ["## Совпадение сигналов бота с движком", ""]
    for p in parity.get("results", []):
        lines.append(f"* {p['symbol']} `{p['id']}`: сигналов {p['go']}; с точным оборотом совпало всё — "
                     f"{'да' if p['exact_equal'] else 'НЕТ'}; с оборотом бота (объём × цена) изменилось {p['approx_changed']} "
                     f"({p['approx_changed_pct']} %); окно бота 720/1000 свечей — расхождений "
                     f"{p['live720']['differ']}/{p['live1000']['differ']} из {p['live1000']['checked']}")
P("research/atlas/EXAM.md").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
