"""Report of the portfolio recheck and the MNT swap rule (research/portfolio-audit/protocol.json).

    python scripts/portfolio_audit_report.py research/portfolio-audit RUN_ID

Reads result-old.json, result-new.json (screener/portfolio_audit.js --mode pooled), family.json (--mode family),
robust-old.json / robust-new.json (--mode robust) and the parity test's outcome (work/parity.txt: "ok" or the failure);
writes verdict.json, summary.json, RESULT.md and charts/*.png. The gates are the protocol's, evaluated as written.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path


def num(x, k: int = 1) -> str:
    if x is None:
        return "—"
    return f"{float(x):,.{k}f}".replace(",", " ").replace(".", ",").replace("-", "−")


def usd(x) -> str:
    return "—" if x is None else f"{round(float(x)):,}".replace(",", " ").replace("-", "−")


def day(d: int) -> str:
    return (dt.date(1970, 1, 1) + dt.timedelta(days=int(d))).isoformat()


def gates(old: dict, new: dict, fam: dict, parity: str) -> dict:
    g: dict[str, tuple[bool, str]] = {}
    g["A"] = (parity.strip() == "ok", f"паритет бот ↔ движок: {parity.strip()[:120]}")
    n, o = fam["single"]["new"], fam["single"]["old"]
    nb, ob = n["base"], o["base"]
    g["B1"] = ((nb["pf"] or 0) >= (ob["pf"] or 0), f"PF новой {num(nb['pf'], 2)} против старой {num(ob['pf'], 2)}")
    g["B2"] = (nb["dd_intra"] <= ob["dd_intra"], f"просадка внутри сделок новой {num(nb['dd_intra'])} % против {num(ob['dd_intra'])} %")
    yrs = {y: v for y, v in nb["years"].items() if y in ("2024", "2025", "2026")}
    g["B3"] = (len(yrs) == 3 and all(v["net"] > 0 for v in yrs.values()),
               "новая по годам: " + ", ".join(f"{y} {num(v['net'])} %" for y, v in sorted(yrs.items())))
    c2, late = n["costs_x2"], n["late_1bar"]
    g["B4"] = ((c2["pf"] or 0) >= 1.5 and c2["net"] > 0 and late["net"] > 0,
               f"издержки ×2: PF {num(c2['pf'], 2)}, {num(c2['net'])} %; на свечу позже: {num(late['net'])} %")
    a, b = old["by"]["7"], new["by"]["7"]
    g["C1"] = (b["liquidations"] <= a["liquidations"], f"ликвидаций 7x: новая {b['liquidations']}, старая {a['liquidations']}")
    g["C2"] = (b["maxdd_intra"] <= a["maxdd_intra"] + 1, f"просадка внутри сделок 7x: новая {num(b['maxdd_intra'])} %, старая {num(a['maxdd_intra'])} %")
    yr_in = {x["year"]: x["ret"] for x in b["years_in_run"] if x["year"] in (2024, 2025, 2026)}
    yr_sc = {x["year"]: x["final_usdt"] for x in new["scratch"]["7"] if x["year"] in (2024, 2025, 2026)}
    g["C3"] = (len(yr_in) == 3 and all(v > 0 for v in yr_in.values()) and len(yr_sc) == 3 and all(v > new["capital"] for v in yr_sc.values()),
               "годы в одном прогоне: " + ", ".join(f"{y} {num(v)} %" for y, v in sorted(yr_in.items()))
               + "; с нуля: " + ", ".join(f"{y} {usd(v)}" for y, v in sorted(yr_sc.items())))
    c4 = []
    ok4 = True
    for k in ("costs_x2", "costs_x2_liq2_5", "late_1bar"):
        sn, so = new["stress"][k]["7"], old["stress"][k]["7"]
        ok4 &= sn["final_usdt"] > new["capital"] and sn["liquidations"] <= so["liquidations"]
        c4.append(f"{k}: {usd(sn['final_usdt'])} USDT, ликв. {sn['liquidations']} (старая {so['liquidations']})")
    g["C4"] = (ok4, "; ".join(c4))
    mc = new["mc"].get("7") or {}
    g["C5"] = (bool(mc) and mc["p_loss"] <= 5 and mc["dd_intra_q95"] <= 40,
               f"10 % пропущенных входов: убыток в {num(mc.get('p_loss'))} % кошельков, 95-й процентиль просадки {num(mc.get('dd_intra_q95'))} %")
    g["C6"] = (b["final_usdt"] >= 0.75 * a["final_usdt"], f"итог 7x: новая {usd(b['final_usdt'])}, старая {usd(a['final_usdt'])} USDT")
    st = n["stability"]
    g["D1"] = (st["share"] >= 0.7, f"соседей с PF ≥ 1,3 и в плюсе: {st['ok']} из {st['n']} ({num(st['share'] * 100, 0)} %)")
    cp = fam["cpcv"]
    g["D2"] = (cp["p_new_oos_positive"] >= 0.9 and cp["p_new_beats_old_oos"] >= 0.5,
               f"CPCV: вне выборки в плюсе {num(cp['p_new_oos_positive'] * 100, 0)} % разбиений, лучше старой — {num(cp['p_new_beats_old_oos'] * 100, 0)} %")
    wf = fam["walk_forward"]
    nq = len(wf["quarters"])
    g["D3"] = (nq > 0 and wf["new_positive_quarters"] / nq >= 0.6, f"walk-forward: в плюсе {wf['new_positive_quarters']} из {nq} кварталов")
    ds = fam["dsr"]["new"]["grid"]
    g["D4"] = (ds["dsr"] >= 0.95, f"DSR при {ds['trials']} попытках: {num(ds['dsr'], 3)}")
    dc = fam["decoys"]
    g["D5"] = (dc["p_new"] <= 0.01, f"«пустые» истории: p = {num(dc['p_new'], 4)} ({dc['histories']} копий)")
    return {k: {"pass": bool(v[0]), "detail": v[1]} for k, v in g.items()}


def charts(d: Path, old: dict, new: dict, fam: dict) -> list[str]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as e:  # noqa: BLE001 – no charts is not a failed audit
        print("charts skipped:", e)
        return []
    out = d / "charts"
    out.mkdir(exist_ok=True)
    made = []
    C_OLD, C_NEW = "#8a8f98", "#2f6fdb"

    def dates(curve):
        return [dt.date(1970, 1, 1) + dt.timedelta(days=int(x[0])) for x in curve]

    fig, axes = plt.subplots(1, 2, figsize=(13, 4.6), sharey=False)
    for ax, L in zip(axes, ("7", "8"), strict=True):
        for doc, name, col in ((old, "старая MNT", C_OLD), (new, "новая MNT", C_NEW)):
            c = doc["by"][L]["curve"]
            ax.plot(dates(c), [x[1] for x in c], color=col, lw=1.6, label=name)
        ax.set_yscale("log")
        ax.set_title(f"Общий кошелёк, 1 000 USDT, {L}x")
        ax.grid(alpha=0.25)
        ax.legend(frameon=False)
        ax.set_ylabel("USDT (лог. шкала)")
    fig.tight_layout()
    fig.savefig(out / "equity.png", dpi=110)
    plt.close(fig)
    made.append("charts/equity.png")

    fig, ax = plt.subplots(figsize=(13, 4))
    for doc, name, col in ((old, "старая", C_OLD), (new, "новая", C_NEW)):
        c = doc["by"]["7"]["curve"]
        peak, dc, di = -1e18, [], []
        for _, v, w in c:
            peak = max(peak, v)
            dc.append(-(1 - v / peak) * 100)
            di.append(-(1 - w / peak) * 100)
        ax.plot(dates(c), di, color=col, lw=1.0, alpha=0.9, label=f"{name}: внутри сделок")
        ax.plot(dates(c), dc, color=col, lw=1.0, ls="--", alpha=0.7, label=f"{name}: по закрытию дня")
    ax.set_title("Просадка общего кошелька при 7x, %")
    ax.grid(alpha=0.25)
    ax.legend(frameon=False, ncol=2)
    fig.tight_layout()
    fig.savefig(out / "drawdown7.png", dpi=110)
    plt.close(fig)
    made.append("charts/drawdown7.png")

    fig, axes = plt.subplots(1, 2, figsize=(13, 4))
    for ax, L in zip(axes, ("7", "8"), strict=True):
        ys = [x["year"] for x in new["scratch"][L]]
        w = 0.38
        for k, (doc, name, col) in enumerate(((old, "старая", C_OLD), (new, "новая", C_NEW))):
            vals = [next((x["final_usdt"] for x in doc["scratch"][L] if x["year"] == y), 0) for y in ys]
            ax.bar([i + (k - 0.5) * w for i in range(len(ys))], vals, w, color=col, label=name)
        ax.set_xticks(range(len(ys)), [str(y) for y in ys])
        ax.set_yscale("log")
        ax.set_title(f"Каждый год с 1 000 USDT, {L}x: итог, USDT")
        ax.grid(alpha=0.25, axis="y")
        ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(out / "years.png", dpi=110)
    plt.close(fig)
    made.append("charts/years.png")

    heat = fam.get("heat") or []
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.2))
    for ax, adx in zip(axes, (0, 20), strict=True):
        fs = sorted({h["fast"] for h in heat})
        ss = sorted({h["slow"] for h in heat})
        grid = [[next((h["pf"] or 0 for h in heat if h["fast"] == f and h["slow"] == s and h["adx"] == adx), 0) for s in ss] for f in fs]
        im = ax.imshow(grid, cmap="RdYlGn", vmin=0.8, vmax=3, aspect="auto", origin="lower")
        ax.set_xticks(range(len(ss)), ss)
        ax.set_yticks(range(len(fs)), fs)
        ax.set_xlabel("медленная EMA")
        ax.set_ylabel("быстрая EMA")
        ax.set_title(f"MNT 2h, сигнальная 9, выходы 2/2R/3: PF, ADX {'выкл.' if adx == 0 else '> 20'}")
        for i, row in enumerate(grid):
            for j, v in enumerate(row):
                ax.text(j, i, f"{v:.1f}", ha="center", va="center", fontsize=7)
        fig.colorbar(im, ax=ax, shrink=0.8)
    fig.tight_layout()
    fig.savefig(out / "mnt_heat.png", dpi=110)
    plt.close(fig)
    made.append("charts/mnt_heat.png")

    wf = fam["walk_forward"]["quarters"]
    fig, ax = plt.subplots(figsize=(13, 3.8))
    xs = list(range(len(wf)))
    for k, (key, name, col) in enumerate((("old_ret", "старая", C_OLD), ("new_ret", "новая", C_NEW), ("chosen_ret", "выбор по прошлому году", "#e3a21a"))):
        ax.bar([x + (k - 1) * 0.27 for x in xs], [q[key] for q in wf], 0.27, color=col, label=name)
    ax.set_xticks(xs, [q["quarter"] for q in wf])
    ax.axhline(0, color="black", lw=0.6)
    ax.set_title("Walk-forward MNT: доход за квартал вне выборки, % (1x)")
    ax.grid(alpha=0.25, axis="y")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(out / "mnt_walkforward.png", dpi=110)
    plt.close(fig)
    made.append("charts/mnt_walkforward.png")
    return made


def main(d: Path, run_id: str) -> None:
    old = json.loads((d / "result-old.json").read_text())
    new = json.loads((d / "result-new.json").read_text())
    fam = json.loads((d / "family.json").read_text())
    rob = {}
    for f in ("robust-old.json", "robust-new.json"):
        if (d / f).exists():
            for s in json.loads((d / f).read_text())["strategies"]:
                rob[s["id"]] = s
    parity = Path("work/parity.txt").read_text() if Path("work/parity.txt").exists() else "not run"
    g = gates(old, new, fam, parity)
    swap = all(v["pass"] for v in g.values())
    made = charts(d, old, new, fam)
    verdict = {"run_id": run_id, "created": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "swap": swap,
               "failed": [k for k, v in g.items() if not v["pass"]], "gates": g}
    (d / "verdict.json").write_text(json.dumps(verdict, ensure_ascii=False, indent=1))

    L = ["# Перепроверка портфеля и замены MNT", "",
         f"Прогон {run_id}. Протокол записан до прогона: `research/portfolio-audit/protocol.json`.", "",
         f"**Итог по правилу замены: {'все проверки пройдены — MNT заменяется на uni-eb93b51347' if swap else 'замена НЕ проходит: ' + ', '.join(verdict['failed'])}.**", "",
         "Окно — вся история Bybit 11 стратегий до 06.12.2026, старт 1 000 USDT, общий кошелёк, маржа 1/11 реализованного капитала, "
         "реинвестирование, комиссии, проскальзывание, влияние на цену, фандинг, лимиты и ступени маржи Bybit, ликвидации, "
         "просадка внутри сделок (каждая открытая позиция на худшей цене свечи).", "",
         "**Эта история не независима:** годы Bybit — окно отбора обеих MNT (ChatGPT) и SUI, а для наших 9 стратегий — окно "
         "проверки, на которое уже смотрели несколько раз. Чистое доказательство для MNT — только запись вперёд с 02.12.2026.", "",
         "## Правило замены (записано до прогона)", "", "| Проверка | Итог | Что показал прогон |", "|---|---|---|"]
    names = {"A": "Точная логика (бот = движок)", "B1": "MNT: PF не хуже", "B2": "MNT: просадка не больше", "B3": "MNT: плюс в 2024, 2025, 2026",
             "B4": "MNT: издержки ×2 и опоздание", "C1": "Портфель 7x: ликвидаций не больше", "C2": "Портфель 7x: просадка не больше (+1 п.)",
             "C3": "Портфель 7x: каждый год в плюсе", "C4": "Портфель 7x: стрессы", "C5": "Монте-Карло: пропуски входов",
             "C6": "Итог не ниже 75 % старого", "D1": "Устойчивость параметров", "D2": "CPCV", "D3": "Walk-forward", "D4": "DSR (сетка)", "D5": "«Пустые» истории"}
    for k, v in g.items():
        L.append(f"| {names.get(k, k)} | {'✓' if v['pass'] else '✗'} | {v['detail']} |")

    L += ["", "## Портфель: старая и новая MNT", "", "| Вариант | Плечо | Итог, USDT | Доход в год | Просадка по закрытию | Просадка внутри сделок | "
          "Худший месяц | PF | Ликвидаций | Стоп дальше ликвидации | Одновременно открыто (макс.) |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, doc in (("старая", old), ("новая", new)):
        for Lv in sorted(doc["by"], key=float):
            b = doc["by"][Lv]
            L.append(f"| {name} | {Lv}x | {usd(b['final_usdt'])} | {num(b['cagr'])} % | {num(b['maxdd'])} % | {num(b['maxdd_intra'])} % | "
                     f"{num(b['worst_month'])} % | {num(b['profit_factor'], 2)} | {b['liquidations']} | {b['stop_beyond_liq']} | {b['max_open']} |")
    for Lv in ("7", "8"):
        L += ["", f"### По годам при {Lv}x (в одном прогоне и каждый год с 1 000 USDT)", "",
              "| Год | Вариант | Доход в прогоне | Просадка внутри сделок | PF | Ликвидаций | С нуля: итог, USDT | С нуля: просадка | С нуля: ликвидаций |",
              "|---|---|---|---|---|---|---|---|---|"]
        for name, doc in (("старая", old), ("новая", new)):
            sc = {x["year"]: x for x in doc["scratch"][Lv]}
            for y in doc["by"][Lv]["years_in_run"]:
                s = sc.get(y["year"]) or {}
                L.append(f"| {y['year']} | {name} | {num(y['ret'])} % | {num(y['maxdd_intra'])} % | {num(y['profit_factor'], 2)} | {y['liquidations']} | "
                         f"{usd(s.get('final_usdt'))} | {num(s.get('maxdd_intra'))} % | {s.get('liquidations', '—')} |")
    L += ["", "### Стрессы", "", "| Стресс | Плечо | Вариант | Итог, USDT | Просадка внутри сделок | PF | Ликвидаций |", "|---|---|---|---|---|---|---|"]
    labels = {"costs_x2": "издержки ×2", "costs_x2_liq2_5": "издержки ×2, потолок 2,5 % часа", "late_1bar": "каждый сигнал на свечу позже"}
    for k in labels:
        for Lv in ("7", "8"):
            for name, doc in (("старая", old), ("новая", new)):
                s = doc["stress"][k][Lv]
                L.append(f"| {labels[k]} | {Lv}x | {name} | {usd(s['final_usdt'])} | {num(s['maxdd_intra'])} % | {num(s['profit_factor'], 2)} | {s['liquidations']} |")
    L += ["", "| Монте-Карло: 10 % входов пропущены | Плечо | Вариант | Кошельков | Итог × (5 % / медиана / 95 %) | Просадка внутри сделок (медиана / 95 % / макс.) | В убытке | Ликвидаций (медиана / макс.) |",
          "|---|---|---|---|---|---|---|---|"]
    for Lv in ("7", "8"):
        for name, doc in (("старая", old), ("новая", new)):
            m = doc["mc"].get(Lv)
            if m:
                L.append(f"| | {Lv}x | {name} | {m['sims']} | ×{num(m['final_q05'])} / ×{num(m['final_q50'])} / ×{num(m['final_q95'])} | "
                         f"{num(m['dd_intra_q50'])} / {num(m['dd_intra_q95'])} / {num(m['dd_intra_max'])} % | {num(m['p_loss'])} % | {m['liq_q50']} / {m['liq_max']} |")
    L += ["", "| Все открытые позиции разом против нас (худший момент истории) | Плечо | Вариант | −10 % | −15 % | −20 % |", "|---|---|---|---|---|---|"]
    for Lv in ("7", "8"):
        for name, doc in (("старая", old), ("новая", new)):
            gl = doc["by"][Lv]["gap_loss"]
            L.append(f"| потеря кошелька | {Lv}x | {name} | {num(gl['10'])} % | {num(gl['15'])} % | {num(gl['20'])} % |")
    L += ["", "| Обвалы рынка (±3 дня) | Вариант | Плечо | Итог за окно | Худшая точка |", "|---|---|---|---|---|"]
    for Lv in ("7", "8"):
        for name, doc in (("старая", old), ("новая", new)):
            for e in doc["by"][Lv]["events"]:
                if e.get("covered"):
                    L.append(f"| {e['label']} | {name} | {Lv}x | {num(e['ret'])} % | {num(e['worst'])} % |")
    L += ["", "### Вклад стратегий при 7x (новая MNT)", "", "| Стратегия | Входов | Прибыль в кошелёк, USDT | PF | Ликвидаций | Стоп дальше ликвидации | Урезано ликвидностью |",
          "|---|---|---|---|---|---|---|"]
    for p in sorted(new["by"]["7"]["per"], key=lambda x: -x["pnl"]):
        L.append(f"| {p['pair'].split('/')[0]} | {p['entries']} | {usd(p['pnl'])} | {num(p['profit_factor'], 2)} | {p['liquidations']} | {p['stop_beyond_liq']} | {p['capped_liquidity']} |")

    n, o = fam["single"]["new"], fam["single"]["old"]
    L += ["", "## MNT отдельно (1x, свечи Bybit 2h, все издержки)", "", f"Окно {fam['from']} — {fam['to']}, {fam['days']} дней.", "",
          "| | Сделок | Доход | PF | Просадка по закрытию | Просадка внутри сделок | Выигрышных | Издержки ×2: доход / PF | На свечу позже: доход / PF |",
          "|---|---|---|---|---|---|---|---|---|"]
    for name, s in (("новая 14/34/9 + ADX > 20, 2/2R/3", n), ("старая 18/48/9, 2,5/3R/3", o)):
        b = s["base"]
        L.append(f"| {name} | {b['trades']} | {num(b['net'])} % | {num(b['pf'], 2)} | {num(b['dd_close'])} % | {num(b['dd_intra'])} % | {num(b['win'])} % | "
                 f"{num(s['costs_x2']['net'])} % / {num(s['costs_x2']['pf'], 2)} | {num(s['late_1bar']['net'])} % / {num(s['late_1bar']['pf'], 2)} |")
    L += ["", "| Год | Новая: сделок / доход / PF | Старая: сделок / доход / PF |", "|---|---|---|"]
    for y in sorted(set(n["base"]["years"]) | set(o["base"]["years"])):
        a, b = n["base"]["years"].get(y) or {}, o["base"]["years"].get(y) or {}
        L.append(f"| {y} | {a.get('trades', 0)} / {num(a.get('net'))} % / {num(a.get('pf'), 2)} | {b.get('trades', 0)} / {num(b.get('net'))} % / {num(b.get('pf'), 2)} |")
    L += ["", "Порог ADX (MACD 14/34/9, выходы 2/2R/3): " + "; ".join(f"{x['adx'] or 'выкл.'}: {x['trades']} сд., PF {num(x['pf'], 2)}, {num(x['net'])} %" for x in fam["adx_sweep"]) + ".",
          "", f"Выходы (SL 1,5–3 ATR × TP 1,5–4R × трейлинг 0–4 ATR, 64 варианта): в плюсе {sum(1 for x in fam['exit_sweep'] if x['net'] > 0)}, "
          f"PF ≥ 1,3 — {sum(1 for x in fam['exit_sweep'] if (x['pf'] or 0) >= 1.3)}, медианный PF {num(sorted(x['pf'] or 0 for x in fam['exit_sweep'])[32], 2)}.", "",
          f"Место по Sharpe среди {fam['configurations']} вариантов сетки MNT: новая — {fam['rank_of_new_by_sharpe']}, старая — {fam['rank_of_old_by_sharpe']}."]
    cp, wf, dc = fam["cpcv"], fam["walk_forward"], fam["decoys"]
    L += ["", "## Статистика отбора", "",
          f"- **CPCV** ({cp['splits']} разбиений: {cp['blocks']} блоков, {cp['in_sample']} в выборке, по {cp['purge_days']} дня вычищены у краёв): "
          f"вероятность переподгонки выбора по сетке (PBO) {num(cp['pbo'] * 100, 0)} %; новая вне выборки в плюсе в {num(cp['p_new_oos_positive'] * 100, 0)} % разбиений, "
          f"старая — в {num(cp['p_old_oos_positive'] * 100, 0)} %; новая лучше старой в {num(cp['p_new_beats_old_oos'] * 100, 0)} %; медианное место новой вне выборки — "
          f"выше {num(cp['new_oos_percentile_median'] * 100, 0)} % сетки.",
          f"- **Walk-forward** (каждый квартал — лучший вариант прошлых 12 месяцев): выбор {num(wf['chosen']['ret'])} % (Sharpe {num(wf['chosen']['sharpe'], 2)}), "
          f"новая {num(wf['new']['ret'])} % (Sharpe {num(wf['new']['sharpe'], 2)}), старая {num(wf['old']['ret'])} % (Sharpe {num(wf['old']['sharpe'], 2)}); "
          f"новая в плюсе в {wf['new_positive_quarters']} из {len(wf['quarters'])} кварталов, ADX выбран в {wf['chosen_with_adx']} кварталах.",
          f"- **DSR** (Sharpe в год новой {num(fam['dsr']['new']['grid']['sr_ann'], 2)}, старой {num(fam['dsr']['old']['grid']['sr_ann'], 2)}): при {fam['configurations']} попытках — "
          f"новая {num(fam['dsr']['new']['grid']['dsr'], 3)}, старая {num(fam['dsr']['old']['grid']['dsr'], 3)}; при 791 200 попытках ChatGPT — новая "
          f"{num(fam['dsr']['new']['chatgpt']['dsr'], 3)}, старая {num(fam['dsr']['old']['chatgpt']['dsr'], 3)} (для справки).",
          f"- **«Пустые» истории** ({dc['histories']} копий MNT, перемешаны неделями): p новой {num(dc['p_new'], 4)}, старой {num(dc['p_old'], 4)}; "
          f"с поправкой на сетку — {num(dc['holm_new_grid'], 3)}, на поиск ChatGPT — {num(dc['bonferroni_new_chatgpt'], 3)} (для справки: на использованной истории "
          "такую поправку не проходит ни одна стратегия)."]
    if rob:
        L += ["", "## Устойчивость параметров и DSR всех стратегий (1x, свечи Bybit)", "",
              "| Стратегия | ТФ | Сделок | PF | Соседей | В плюсе с PF ≥ 1,3 | В плюсе | Худший PF соседа | DSR | Попыток поиска |", "|---|---|---|---|---|---|---|---|---|---|"]
        for s in rob.values():
            if s.get("missing"):
                continue
            L.append(f"| {s['pair'].split('/')[0]} {s['id']} | {s['timeframe']} | {s['trades']} | {num(s['pf'], 2)} | {s['neighbours']} | {num(s['share_ok'] * 100, 0)} % | "
                     f"{num(s['share_profitable'] * 100, 0)} % | {num(s['worst_pf'], 2)} | {num(s['dsr']['dsr'], 3)} | {s['dsr']['trials']} |")
        L += ["", "DSR здесь оптимистичен: разброс Sharpe взят по соседям, а не по всему поиску."]
    if made:
        L += ["", "## Графики", ""] + [f"![{m}]({m})" for m in made]
    L += ["", "## Оговорки", "",
          "- История не независима (см. выше); цифры кошелька при 7x–8x — это рост с 1 000 USDT при полном реинвестировании на годах отбора, не прогноз.",
          "- Минимальные размеры ордеров Bybit не моделируются; потолок ликвидности — 5 % оборота прошлого часа.",
          "- 8x посчитано для сравнения и на демо не ставится."]
    (d / "RESULT.md").write_text("\n".join(L) + "\n")
    summary = {"run_id": run_id, "swap": swap, "failed": verdict["failed"],
               "old_7x": {k: old["by"]["7"][k] for k in ("final_usdt", "cagr", "maxdd", "maxdd_intra", "liquidations", "profit_factor", "worst_month")},
               "new_7x": {k: new["by"]["7"][k] for k in ("final_usdt", "cagr", "maxdd", "maxdd_intra", "liquidations", "profit_factor", "worst_month")},
               "old_8x": {k: old["by"]["8"][k] for k in ("final_usdt", "maxdd_intra", "liquidations")},
               "new_8x": {k: new["by"]["8"][k] for k in ("final_usdt", "maxdd_intra", "liquidations")},
               "mnt_new": fam["single"]["new"]["base"], "mnt_old": fam["single"]["old"]["base"], "cpcv": fam["cpcv"], "dsr": fam["dsr"], "charts": made}
    (d / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print("\n".join(L[:30]))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "local")
