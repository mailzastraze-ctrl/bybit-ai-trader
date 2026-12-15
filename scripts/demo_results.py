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
    ls += ["", "Мало сделок — это направление, а не доказательство: у большинства стратегий их пока единицы."]
    return "\n".join(ls) + "\n"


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


def main() -> None:
    reg_path, out_dir, run_id = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    approvals = json.loads(APPROVALS.read_text()) if APPROVALS.exists() else {}
    reg = Registry(reg_path)
    r = build(reg, approvals)
    r["split_exits"] = split_exits(reg)
    r["run_id"] = run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "result.json").write_text(json.dumps(r, ensure_ascii=False, indent=1))
    (out_dir / "REPORT.md").write_text(report(r, run_id))
    print(report(r, run_id))


if __name__ == "__main__":
    main()
