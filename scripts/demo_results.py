"""Итоги демо (owner, 14.12.2026: «проведи анализ и краткий вывод общих результатов»): the system's own closed trades
since the first trade of the current setup (`aitrader.perf`, the same rules as the control room), per strategy, per
group of the roster and per week, next to each strategy's own exam figures, from the live registry backup.

    python scripts/demo_results.py REGISTRY.sqlite OUT_DIR RUN_ID

Read-only: nothing on the server changes. Open positions are not in the backup; the control room shows them.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, "src")
from aitrader import perf  # noqa: E402
from aitrader.registry import Registry  # noqa: E402
from aitrader.util import iso, parse_dt  # noqa: E402

APPROVALS = Path("config/demo-approvals.json")


def _pf(xs: list[float]) -> float | None:
    g, lo = sum(x for x in xs if x > 0), -sum(x for x in xs if x < 0)
    return round(g / lo, 2) if lo > 0 else None


def _coin(pair: str) -> str:
    return str(pair).split("/")[0]


def start_of(reg: Registry) -> dt.datetime:
    """`perf.since()` without the server settings: the current setup's first trade or a later start over."""
    floor = parse_dt(perf.CONFIG_START)
    kv = parse_dt(reg.kv_get("system_since")) if reg.kv_get("system_since") else None
    return max(kv, floor) if kv else floor


def catalogue(approvals: dict) -> dict[str, dict]:
    """Every configuration the approvals file names: coin, name, exam figures and whether it takes entries now."""
    now = set((approvals.get("approved") or {}).values())
    year = set(((approvals.get("year_experiment") or {}).get("approved") or {}).values())
    out = {}
    for pair, rows in (approvals.get("coins") or {}).items():
        for r in rows:
            a = r.get("A") or {}
            group = ("Atlas" if r.get("family") == "atlas_frozen" else "эксперимент 12.12" if r.get("id") in year
                     else "эксперимент 09.12" if r.get("family") == "demo14_frozen" else "архивный чемпион")
            out[r["id"]] = {"coin": _coin(pair), "timeframe": r.get("timeframe"), "name": r.get("name"),
                            "group": group, "active": r.get("id") in now,
                            "exam": {"pf": a.get("pf"), "win": a.get("win"), "tpm": a.get("tpm"), "dd": a.get("dd"),
                                     "trades": a.get("trades"), "years": a.get("years")}}
    return out


def build(reg: Registry, approvals: dict, now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now(dt.UTC)
    start = start_of(reg)
    trades = perf.system_trades(reg, start)
    row = reg.one("SELECT equity FROM equity WHERE ts <= ? ORDER BY ts DESC LIMIT 1", (iso(start)[:16],)) \
        or reg.one("SELECT equity FROM equity ORDER BY ts LIMIT 1")
    base = float(row["equity"]) if row and row.get("equity") else None
    s = perf.summary(trades, None, start, base)
    cat = catalogue(approvals)
    days = max((now - start).total_seconds() / 86400, 1e-9)

    per: dict[str, dict] = {}
    for t in trades:
        sid = t.get("sleeve_id") or "?"
        p = per.setdefault(sid, {"id": sid, "coin": _coin(t.get("pair")), "pnl": [], "ratio": [], "long": 0, "short": 0,
                                 "reasons": {}, "first": t.get("open_date"), "last": t.get("close_date")})
        v = float(t.get("profit_abs") or 0)
        p["pnl"].append(v)
        p["ratio"].append(float(t.get("profit_ratio") or 0))
        p["short" if t.get("is_short") else "long"] += 1
        r = t.get("exit_reason") or "?"
        p["reasons"][r] = p["reasons"].get(r, 0) + 1
        p["last"] = t.get("close_date")
    strategies = []
    for sid, p in per.items():
        info = cat.get(sid) or {"coin": p["coin"], "group": "снятая / вне файла допуска", "active": False, "exam": {}}
        xs = p["pnl"]
        strategies.append({
            "id": sid, "coin": info["coin"], "name": info.get("name"), "timeframe": info.get("timeframe"),
            "group": info["group"], "active": info["active"], "trades": len(xs), "wins": sum(v > 0 for v in xs),
            "win_rate": round(sum(v > 0 for v in xs) / len(xs), 3), "pnl": round(sum(xs), 2), "pf": _pf(xs),
            "best": round(max(xs), 2), "worst": round(min(xs), 2),
            "avg_on_margin_pct": round(100 * sum(p["ratio"]) / len(xs), 2), "long": p["long"], "short": p["short"],
            "reasons": p["reasons"], "first_open": p["first"], "last_close": p["last"], "exam": info.get("exam") or {}})
    strategies.sort(key=lambda r: -r["pnl"])

    groups: dict[str, dict] = {}
    for r in strategies:
        g = groups.setdefault(r["group"], {"group": r["group"], "strategies": 0, "trades": 0, "pnl": 0.0, "xs": []})
        g["strategies"] += 1
        g["trades"] += r["trades"]
        g["pnl"] = round(g["pnl"] + r["pnl"], 2)
    for t in trades:
        g = groups.get((cat.get(t.get("sleeve_id")) or {}).get("group") or "снятая / вне файла допуска")
        if g is not None:
            g["xs"].append(float(t.get("profit_abs") or 0))
    group_rows = []
    for g in groups.values():
        xs = g.pop("xs")
        group_rows.append({**g, "pf": _pf(xs), "win_rate": round(sum(v > 0 for v in xs) / len(xs), 3) if xs else None})
    group_rows.sort(key=lambda r: -r["pnl"])

    weeks: dict[str, dict] = {}
    for t in trades:
        c = parse_dt(t.get("close_date"))
        y, w, _ = c.isocalendar()
        monday = (c - dt.timedelta(days=c.weekday())).strftime("%d.%m")
        b = weeks.setdefault(f"{y}-W{w:02d}", {"week": f"{y}-W{w:02d}", "from": monday, "trades": 0, "pnl": 0.0, "wins": 0})
        b["trades"] += 1
        b["wins"] += float(t.get("profit_abs") or 0) > 0
        b["pnl"] = round(b["pnl"] + float(t.get("profit_abs") or 0), 2)

    last_eq = reg.one("SELECT ts, equity FROM equity ORDER BY ts DESC LIMIT 1") or {}
    manual = perf.manual(reg, start)
    excluded = (reg.one("SELECT COUNT(*) n FROM live_trades") or {}).get("n") or 0
    return {
        "since": iso(start), "until": iso(now), "days": round(days, 1),
        "base": s["base"], "closed": s["closed"], "wins": s["wins"], "win_rate": s["win_rate"], "pnl": s["pnl"],
        "pct": round(100 * s["pnl"] / base, 2) if base else None, "pf": s["pf"], "avg_win": s["avg_win"],
        "avg_loss": s["avg_loss"], "max_dd": s["max_dd"],
        "max_dd_pct_of_base": round(100 * s["max_dd"] / base, 2) if base else None,
        "trades_per_week": round(s["closed"] / days * 7, 1), "by_side": s["by_side"], "by_reason": s["by_reason"],
        "curve": s["curve"], "strategies": strategies, "groups": group_rows, "weeks": sorted(weeks.values(), key=lambda b: b["week"]),
        "manual": {"n": manual["n"], "pnl": manual["pnl"]}, "registry_trades_total": int(excluded),
        "account_equity_last": {"ts": last_eq.get("ts"), "equity": last_eq.get("equity")},
    }


def _n(v, d=2) -> str:
    return "—" if v is None else f"{v:,.{d}f}".replace(",", " ").replace(".", ",")


def _usd(v) -> str:
    return "—" if v is None else ("+" if v > 0 else "") + _n(v) + " $"


def report(r: dict, run_id: str) -> str:
    ls = [f"# Итоги демо: закрытые сделки системы с {r['since'][:16].replace('T', ' ')} UTC",
          "",
          f"Прогон {run_id}, данные реестра до {r['until'][:16].replace('T', ' ')} UTC ({_n(r['days'], 1)} дн.). Считаются только "
          "сделки системы, как на пульте: без ручных, тестов исполнения и сделок других проектов на этом счёте. Открытые позиции "
          "в резервной копии реестра нет — их показывает пульт.",
          "",
          "## Главное",
          f"- Закрытых сделок: **{r['closed']}**, в плюсе {r['wins']} ({_n(100 * (r['win_rate'] or 0), 0)} %), "
          f"≈ {_n(r['trades_per_week'], 1)} в неделю.",
          f"- Результат закрытых сделок: **{_usd(r['pnl'])}**" + (f" = {_n(r['pct'], 1)} % от капитала на старте ({_n(r['base'])} $)." if r["pct"] is not None else "."),
          f"- Прибыль больше убытков в **{_n(r['pf'])}** раза; средний плюс {_usd(r['avg_win'])}, средний минус {_usd(r['avg_loss'])}.",
          f"- Самое глубокое падение по закрытым сделкам: {_usd(-r['max_dd'])}"
          + (f" ({_n(r['max_dd_pct_of_base'], 1)} % от стартового капитала)." if r["max_dd_pct_of_base"] is not None else "."),
          f"- Лонги: {r['by_side']['long']['n']} сделок, {_usd(r['by_side']['long']['pnl'])}; шорты: {r['by_side']['short']['n']}, "
          f"{_usd(r['by_side']['short']['pnl'])}.",
          f"- Ручные сделки (вне статистики): {r['manual']['n']}, {_usd(r['manual']['pnl'])}.",
          "",
          "## По группам состава",
          "| Группа | Стратегий | Сделок | В плюсе | Прибыль/убыток | Результат |",
          "|---|---|---|---|---|---|"]
    for g in r["groups"]:
        ls.append(f"| {g['group']} | {g['strategies']} | {g['trades']} | {_n(100 * (g['win_rate'] or 0), 0)} % | {_n(g['pf'])} | {_usd(g['pnl'])} |")
    ls += ["", "## По стратегиям (лучшие сверху)",
           "| Монета | Стратегия | Сейчас | Сделок | В плюсе | Прибыль/убыток | Результат | На экзамене: прибыль/убыток · в плюсе |",
           "|---|---|---|---|---|---|---|---|"]
    for s in r["strategies"]:
        e = s["exam"]
        exam = f"{_n(e.get('pf'))} · {_n(e.get('win'), 0)} %" if e.get("pf") is not None else "—"
        ls.append(f"| {s['coin']} | {s.get('name') or s['id']} {s.get('timeframe') or ''} | {'торгует' if s['active'] else 'снята'} | "
                  f"{s['trades']} | {_n(100 * s['win_rate'], 0)} % | {_n(s['pf'])} | {_usd(s['pnl'])} | {exam} |")
    ls += ["", "## По неделям (по дате закрытия)", "| Неделя с | Сделок | В плюсе | Результат |", "|---|---|---|---|"]
    for w in r["weeks"]:
        ls.append(f"| {w['from']} | {w['trades']} | {w['wins']} | {_usd(w['pnl'])} |")
    ls += ["", "## Причины выхода", "| Причина | Сделок | Результат |", "|---|---|---|"]
    for k, v in sorted(r["by_reason"].items(), key=lambda kv: -kv[1]["n"]):
        ls.append(f"| {k} | {v['n']} | {_usd(v['pnl'])} |")
    text = "\n".join(ls) + "\n"
    if r.get("execution"):
        text += execution_report(r["execution"])
    return text + "\nМало сделок — это направление, а не доказательство: у большинства стратегий их пока единицы.\n"


def split_exits(reg: Registry) -> list[dict]:
    """Trades closed in two or more exit fills (Bybit's largest market order, partial exits): what the registry stores against
    what Freqtrade reported, fill by fill – the evidence for `reconcile.full_profit_abs` (#181, 15.12.2026)."""
    from aitrader.reconcile import _exit_fills
    out = []
    for r in reg.q("SELECT trade_id, sleeve_id, pair, profit_abs, raw FROM live_trades ORDER BY trade_id"):
        raw = r.get("raw")
        if not isinstance(raw, dict) or len(_exit_fills(raw)) < 2:
            continue
        keys = ("profit_abs", "realized_profit", "profit_ratio", "close_profit", "close_profit_abs", "stake_amount", "amount",
                "leverage", "open_rate", "close_rate", "exit_reason")
        out.append({"trade_id": r["trade_id"], "pair": r["pair"], "sleeve_id": r["sleeve_id"], "stored": r["profit_abs"],
                    "raw": {k: raw.get(k) for k in keys},
                    "fills": [{k: o.get(k) for k in ("ft_order_side", "ft_order_tag", "filled", "average", "safe_price", "price",
                                                     "order_filled_timestamp")} for o in _exit_fills(raw)]})
    return out


# exits at a stop price the strategy set: the bot's own stop, the exchange stop, a trailing stop
STOP_EXITS = ("stoploss_on_exchange", "stop_loss", "stoploss", "trailing_stop_loss", "managed_stop")
REASON_WORDS = {"stoploss_on_exchange": "стоп на бирже", "stop_loss": "стоп", "stoploss": "стоп",
                "trailing_stop_loss": "трейлинг-стоп", "managed_stop": "защитный стоп", "exit_signal": "сигнал выхода",
                "roi": "тейк-профит", "take_profit": "тейк-профит", "custom_exit": "фиксация прибыли",
                "time_exit": "по времени", "emergency_exit": "аварийный выход", "liquidation": "ликвидация"}


def _stop_reference(raw: dict, fills: list[dict]) -> tuple[float, str | None]:
    """The price the stop fired at. The exchange stop order's own `stop_price` when Freqtrade reports it; else, for an exit
    filled in pieces, the first stop piece's price: after a partial exit Freqtrade recalculates the trade and moves its
    `stop_loss_abs` next to the entry (registry 15.12.2026: SIGN #103 0.008657 at an entry of 0.008666, its stop piece
    0.008469; MNT #96 0.2286 at 0.2279, piece 0.239; OG #94 1.449 at 1.443, piece 1.471), so that figure is no stop
    price. With one fill nothing was recalculated and `stop_loss_abs` is the stop."""
    stops = [o for o in fills if o.get("ft_order_side") == "stoploss"]
    for o in stops:
        if float(o.get("stop_price") or 0) > 0:
            return float(o["stop_price"]), "stop_price"
    if len(fills) > 1 and stops:
        return float(stops[0].get("average") or stops[0].get("safe_price") or 0), "first_piece"
    sl = float(raw.get("stop_loss_abs") or 0)
    return (sl, "stop_loss_abs") if sl > 0 else (0.0, None)


def exit_execution(reg: Registry, trades: list[dict]) -> dict:
    """Owner, 15.12.2026: «Контроль сделок должен быть постоянным, такого явления как ошибка ведущая к убыли быть не может,
    если убыль то только чётко по правилам стратегии». How every closed trade of the system was filled on the way out:
    in how many pieces (Bybit fills one market order only up to the coin's largest – MNT 50 000, SIGN 1 000 000), over how
    many seconds, and for a stop exit the average exit price of all pieces against the stop price the strategy set
    (`stop_loss_abs`): what the exit cost beyond the stop. Positive = worse than the stop; fees are not part of it."""
    from aitrader.reconcile import _bots_own, _exit_fills
    ids = {str(t.get("trade_id")) for t in trades}
    rows = []
    for r in reg.q("SELECT trade_id, pair, is_short, close_date, profit_abs, exit_reason, raw FROM live_trades "
                   "ORDER BY close_date"):
        raw = r.get("raw")
        if str(r.get("trade_id")) not in ids or not isinstance(raw, dict):
            continue
        fills = _exit_fills(raw)
        qty = sum(float(o.get("filled") or 0) for o in fills)
        if not fills or qty <= 0:
            continue
        avg = sum(float(o.get("filled") or 0) * float(o.get("average") or o.get("safe_price") or 0) for o in fills) / qty
        span = (float(fills[-1]["order_filled_timestamp"]) - float(fills[0]["order_filled_timestamp"])) / 1000
        reason = str(r.get("exit_reason") or raw.get("exit_reason") or "?")
        stop, source = (_stop_reference(raw, fills) if reason in STOP_EXITS else (0.0, None))
        short = bool(r.get("is_short") if r.get("is_short") is not None else raw.get("is_short"))
        worse = ((avg - stop) if short else (stop - avg)) if stop > 0 else None
        rows.append({"trade_id": r["trade_id"], "coin": _coin(r["pair"]), "side": "шорт" if short else "лонг",
                     "closed": r.get("close_date"), "reason": reason, "pnl": round(float(r.get("profit_abs") or 0), 2),
                     "pieces": len(fills), "bybit_pieces": sum(not _bots_own(o) for o in fills), "seconds": round(span, 1),
                     "amount": qty, "avg_exit": round(avg, 10), "stop": stop or None, "stop_source": source,
                     "beyond_stop_pct": round(100 * worse / stop, 3) if worse is not None else None,
                     "beyond_stop_usd": round(worse * qty, 2) if worse is not None else None})
    stops = [x for x in rows if x["beyond_stop_usd"] is not None]
    split = [x for x in rows if x["pieces"] > 1]
    return {"trades": rows, "stop_exits": len(stops),
            "beyond_stop_usd": round(sum(x["beyond_stop_usd"] for x in stops), 2),
            "worst": max(stops, key=lambda x: x["beyond_stop_usd"]) if stops else None,
            "split": len(split), "max_pieces": max((x["pieces"] for x in rows), default=0),
            "max_seconds": max((x["seconds"] for x in split), default=0.0)}


def _price(v) -> str:
    return "—" if not v else f"{v:.10g}".replace(".", ",")


def _vs_stop(usd, pct=None) -> str:
    """An exit against its stop price in plain words: worse (it cost more than the stop) or better."""
    if usd is None:
        return "—"
    tail = f" ({_n(abs(pct), 2)} % цены)" if pct is not None else ""
    if abs(usd) < 0.005:
        return "ровно по цене стопа"
    return (f"хуже на {_n(usd)} $" if usd > 0 else f"лучше на {_n(-usd)} $") + tail


def execution_report(e: dict) -> str:
    ls = ["", "## Исполнение выходов",
          "Как закрылась каждая сделка: сколькими кусками (Bybit исполняет один рыночный ордер только до своего предела по "
          "монете), за сколько секунд и — у выхода по стопу — средняя цена всех кусков против цены стопа, которую поставила "
          "стратегия: «хуже» — сколько исполнение стоило сверх цены стопа (без комиссий), «лучше» — исполнено выгоднее стопа. "
          "У выхода кусками цена стопа — цена первого куска стопа на бирже (*): после первого куска Freqtrade пересчитывает "
          "сделку и переносит свою цену стопа к цене входа, поэтому записанная в сделке цена стопа здесь не годится; "
          "проскальзывание самого первого куска в такой сделке не видно.",
          "",
          f"- Выходов по стопу: {e['stop_exits']}; все вместе против цены стопа: **{_vs_stop(e['beyond_stop_usd'])}**"
          + (f"; больше всего — сделка {e['worst']['trade_id']} {e['worst']['coin']}: "
             f"{_vs_stop(e['worst']['beyond_stop_usd'], e['worst']['beyond_stop_pct'])}."
             if e["worst"] and e["worst"]["beyond_stop_usd"] > 0 else "."),
          f"- Сделок, закрытых кусками: {e['split']}"
          + (f", до {e['max_pieces']} кусков, все куски одной сделки — за {_n(e['max_seconds'], 1)} с или быстрее." if e["split"] else "."),
          "",
          "| Сделка | Монета | Закрыта (UTC) | Причина | Кусков (из них Bybit) | Секунд | Цена стопа | Средняя цена выхода | "
          "Против цены стопа | Результат |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for x in reversed(e["trades"]):
        beyond = _vs_stop(x["beyond_stop_usd"], x["beyond_stop_pct"])
        ls.append(f"| {x['trade_id']} | {x['coin']} {x['side']} | {str(x['closed'] or '')[:16].replace('T', ' ')} | "
                  f"{REASON_WORDS.get(x['reason'], x['reason'])} | {x['pieces']} ({x['bybit_pieces']}) | {_n(x['seconds'], 1)} | "
                  f"{_price(x['stop'])}{' *' if x.get('stop_source') == 'first_piece' else ''} | {_price(x['avg_exit'])} | "
                  f"{beyond} | {_usd(x['pnl'])} |")
    return "\n".join(ls) + "\n"


def main() -> None:
    reg_path, out_dir, run_id = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    approvals = json.loads(APPROVALS.read_text()) if APPROVALS.exists() else {}
    reg = Registry(reg_path)
    r = build(reg, approvals)
    start = parse_dt(r["since"])
    r["execution"] = exit_execution(reg, perf.system_trades(reg, start))
    r["split_exits"] = split_exits(reg)
    r["run_id"] = run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "result.json").write_text(json.dumps(r, ensure_ascii=False, indent=1))
    (out_dir / "REPORT.md").write_text(report(r, run_id))
    print(report(r, run_id))


if __name__ == "__main__":
    main()
