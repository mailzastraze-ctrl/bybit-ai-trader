"""The 7x test's verdict (research/leverage7/protocol.json): RESULT.md and verdict.json.

    python scripts/leverage_report.py RESULT_JSON RISK_LIMITS_JSON OUT_DIR RUN_ID WALLET_USDT
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prehistory_report import _num  # noqa: E402


def normal(p: dict | None, base: dict | None, lev: int) -> dict:
    if not p:
        return {"ok": False, "why": ["нет результата"]}
    why = []
    if p["liquidations"] > 0:
        why.append(f"ликвидаций: {p['liquidations']}")
    if p["maxdd"] > 50:
        why.append(f"просадка портфеля {_num(p['maxdd'])} % > 50 %")
    if base and lev > 2 and p["final"] <= base["final"]:
        why.append(f"итог ×{_num(p['final'], 2)} не выше, чем при 2x (×{_num(base['final'], 2)})")
    if p["sleeves_wiped"]:
        why.append("стратегия теряет ≥ 90 % своей доли: " + ", ".join(x.split("/")[0] for x in p["sleeves_wiped"]))
    return {"ok": not why, "why": why}


def main() -> None:
    res = json.loads(Path(sys.argv[1]).read_text())
    rl_path = Path(sys.argv[2])
    rl = json.loads(rl_path.read_text()) if rl_path.exists() else {}
    out, run_id, wallet = Path(sys.argv[3]), sys.argv[4], float(sys.argv[5])
    pf = {int(k): v for k, v in (res.get("portfolio") or {}).items()}
    levs = sorted(pf)
    verdicts = {L: normal(pf[L], pf.get(2), L) for L in levs}
    best = max((L for L in levs if verdicts[L]["ok"]), default=None)
    n = len([s for s in res["strategies"] if not s.get("missing")])
    lines = ["# 12 стратегий демо при плече 7x на истории — итог", "",
             f"Прогон {run_id}. Каждая стратегия — на своём таймфрейме, 1/{n} капитала залогом (изолированная маржа), выходы и параметры "
             "как на демо. Комиссии, проскальзывание, фандинг Bybit; ликвидация, когда экстремум свечи доходит до цены ликвидации при марже "
             "поддержания из таблицы Bybit (экстремум цены жёстче, чем цена маркировки). Ликвидированная доля не восстанавливается "
             "(жёстче, чем общий кошелёк бота).", ""]
    if res.get("missing"):
        lines += [f"Нет данных: {', '.join(x.split('/')[0] for x in res['missing'])}.", ""]
    p0 = pf.get(levs[0]) if levs else None
    if p0:
        lines += [f"Окно: {p0['from_day']} — {p0['to_day']} ({_num(p0['years'], 1)} года).", ""]
    lines += ["| Плечо | Капитал × | Доход в год | Худшая просадка | Худший месяц | Месяцев в минусе | Ликвидаций | В норме |",
              "|---|---|---|---|---|---|---|---|"]
    for L in levs:
        p = pf[L]
        lines.append(f"| {L}x | ×{_num(p['final'], 2)} | {_num(p['cagr'])} % | {_num(p['maxdd'])} % | {_num(p['worst_month'])} % | "
                     f"{p['neg_months']} из {p['months']} | {p['liquidations']} | {'да' if verdicts[L]['ok'] else 'нет: ' + '; '.join(verdicts[L]['why'])} |")
    lines += ["", "| Стратегия | Сделок | 2x: × / просадка | 7x: × / просадка | Ликвидаций при 7x | Стоп дальше ликвидации при 7x | Маржа поддержания | Лимит Bybit (ур. 1) |",
              "|---|---|---|---|---|---|---|---|"]
    for s in res["strategies"]:
        if s.get("missing"):
            continue
        b2, b7 = s["by"].get("2") or {}, s["by"].get("7") or {}
        r = rl.get(s["pair"]) or {}
        lim = f"плечо до {_num(r.get('max_leverage'), 0)}x, позиция до {_num(r.get('tier1_notional'), 0)} USDT" if r else "—"
        lines.append(f"| {s['pair'].split('/')[0]} {s['strategy']} {s['timeframe']} | {b7.get('trades')} | ×{_num(b2.get('final'), 2)} / {_num(b2.get('maxdd'))} % | "
                     f"×{_num(b7.get('final'), 2)} / {_num(b7.get('maxdd'))} % | {b7.get('liq')} | {b7.get('stop_beyond_liq')} из {b7.get('trades')} | "
                     f"{_num(s.get('mmr_pct'), 2)} % | {lim} |")
    pos7 = wallet * 7 / max(n, 1)
    over = [p.split("/")[0] for p, r in rl.items() if r.get("tier1_notional") and pos7 > r["tier1_notional"]]
    lowlev = [p.split("/")[0] for p, r in rl.items() if r.get("max_leverage") and r["max_leverage"] < 7]
    lines += ["", f"Позиция при 7x и депозите {_num(wallet, 0)} USDT: около {_num(pos7, 0)} USDT на стратегию."
              + (f" Больше лимита уровня 1 у: {', '.join(over)}." if over else " В пределах лимита уровня 1 у всех, чьи лимиты известны.")
              + (f" Плечо 7x недоступно у: {', '.join(lowlev)}." if lowlev else ""), ""]
    ok7 = verdicts.get(7, {}).get("ok") and not lowlev
    if ok7:
        lines.append("**Итог: при 7x всё в норме по всем четырём условиям протокола — плечо демо можно ставить 7x (слово владельца).**")
    else:
        lines.append("**Итог: 7x не в норме** — " + "; ".join(verdicts.get(7, {}).get("why", []) + ([f"плечо 7x недоступно у {', '.join(lowlev)}"] if lowlev else []))
                     + (f". Наибольшее плечо, при котором все условия выполнены: **{best}x**." if best else ". Ни одно проверенное плечо не выполняет все условия."))
    out.mkdir(parents=True, exist_ok=True)
    (out / "RESULT.md").write_text("\n".join(lines) + "\n")
    (out / "verdict.json").write_text(json.dumps({"run": run_id, "ok_7x": bool(ok7), "best_ok": best, "verdicts": verdicts,
                                                  "position_7x_usdt": round(pos7), "over_tier1": over, "max_lev_below_7": lowlev},
                                                 ensure_ascii=False))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
