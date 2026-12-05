"""The system's own result (owner, 29.11.2026): "remove every extra trade from the history and draw
the correct return curve since the coin experiment started – part of the trades were made before
the fixes, part came from other projects on the demo account".

* **Only the system's trades.** The account balance (`equity` table, Freqtrade's wallet) is the
  whole demo account: other projects on the same API key (e.g. the 2x SOL position of 23.11 the
  bot never opened), manual orders and the funding of their positions move it too. The system's
  result is built from the bot's own trades alone (`live_trades`), never from the balance.
* **Since the latest start over** (kv `system_since`, owner 01.12.2026: «Закрой все демо сделки и позиции, обнови
  историю, начинаем всё заново»), else since the coin experiment started `SYSTEM_SINCE` (23.11.2026 15:57 UTC, right after the
  flat start; owner, 29.11: "the first 8 winning trades in a row – that is the start"). Earlier
  trades belong to the previous stage.
* Out: execution tests, the monthly core (closed at the flat start) and the trades a defect made
  (`DEFECT_TRADES`, plus any id in kv `perf_exclude`): trades 28 (BTC) and 36 (DOT) of 23.11 – a guest
  entered on a candle that already carried its own exit and left on the next 15m candle, a trade its
  backtest never makes (fixed the same evening, PR #33).
* Out, and listed apart (`manual`): trades a person closed or changed by hand – on Bybit outside the
  bot (`aitrader.reconcile`) or through the bot – stored as `manual-<strategy>` (owner, 30.11: «моё
  ручное действие должно отличаться системой, не учитываться в статистику»).
* The curve is the cumulative realised P&L at each close, plus the open trades at their current
  value as the last point. Percentages are of the account value at the start (a reference only)."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from math import isfinite

from aitrader.util import iso, parse_dt

SYSTEM_SINCE = "2026-11-23T15:57:00Z"
NOT_SYSTEM = ("exec-test", "core-", "manual-")
DEFECT_TRADES = {"28": "guest entered on its own exit candle (fixed in PR #33, 23.11)",
                 "36": "guest entered on its own exit candle (fixed in PR #33, 23.11)"}


def since() -> datetime:
    """Env SYSTEM_SINCE, else the latest start over (kv `system_since`, owner 01.12.2026), else 23.11 15:57 UTC."""
    env = os.environ.get("SYSTEM_SINCE")
    if env:
        return parse_dt(env) or datetime(2026, 11, 23, 15, 57, tzinfo=UTC)
    import time
    now = time.time()
    if now - _SINCE_CACHE[0] > 60:  # a read-only look at the registry, once a minute at most
        _SINCE_CACHE[:] = [now, None]
        try:
            import json
            import sqlite3

            from aitrader.settings import get_settings
            p = get_settings().registry_path
            if p.exists():
                c = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
                try:
                    row = c.execute("SELECT value FROM kv WHERE key='system_since'").fetchone()
                finally:
                    c.close()
                if row and row[0]:
                    _SINCE_CACHE[1] = parse_dt(json.loads(row[0]))
        except Exception:  # noqa: BLE001 – the default start is better than no record
            pass
    return _SINCE_CACHE[1] or parse_dt(SYSTEM_SINCE) or datetime(2026, 11, 23, 15, 57, tzinfo=UTC)


_SINCE_CACHE: list = [0.0, None]


def is_system(tag: str | None) -> bool:
    return bool(tag) and not str(tag).startswith(NOT_SYSTEM)


def system_trades(reg, start: datetime | None = None) -> list[dict]:
    """Closed trades of the system since the clean start, oldest close first."""
    start = start or since()
    skip = set(DEFECT_TRADES) | {str(k) for k in (reg.kv_get("perf_exclude") or {})}
    out = []
    for r in reg.q("SELECT trade_id, sleeve_id, pair, is_short, open_date, close_date, open_rate, close_rate, "
                   "profit_ratio, profit_abs, exit_reason, stake_amount, leverage FROM live_trades"):
        od = parse_dt(r.get("open_date"))
        if (od is None or od < start or not r.get("close_date") or not is_system(r.get("sleeve_id"))
                or str(r.get("trade_id")) in skip):
            continue
        out.append(r)
    return sorted(out, key=lambda r: (parse_dt(r["close_date"]), r["trade_id"]))


def _pf(wins: float, losses: float) -> float | None:
    return round(wins / losses, 2) if losses > 0 else None


def entry_filled(trade: dict) -> bool:
    """Freqtrade reports requested quantity even on some unfilled entry orders."""
    entries = trade.get("nr_of_successful_entries")
    if entries is not None:
        return int(entries) > 0 or any(
            order.get("ft_is_entry") and float(order.get("filled") or 0) > 0
            for order in trade.get("orders") or []
        )
    amount = trade.get("amount")
    return amount is None or float(amount) > 0


def strategy_periods(trades: list[dict], start: datetime, now: datetime) -> dict[tuple, dict]:
    """Realized results for the exact strategy/pair, ordered by fill close in UTC."""
    from collections import defaultdict
    from datetime import timedelta

    grouped = defaultdict(list)
    for t in trades:
        grouped[t["sleeve_id"], t["pair"]].append((parse_dt(t["close_date"]), float(t.get("profit_abs") or 0)))
    periods = {"7d": max(start, now - timedelta(days=7)), "30d": max(start, now - timedelta(days=30)), "all": start}
    out = {}
    for key, rows in grouped.items():
        out[key] = {}
        for label, begin in periods.items():
            pnl = [p for dt, p in rows if begin <= dt <= now]
            closed, wins = len(pnl), [p for p in pnl if p > 0]
            losses = -sum(p for p in pnl if p < 0)
            total = peak = dd = 0.0
            for p in pnl:
                total += p
                peak = max(peak, total)
                dd = max(dd, peak - total)
            days = (now - begin).total_seconds() / 86_400
            out[key][label] = {"closed": closed, "pnl": round(total, 2), "win_rate": len(wins) / closed if closed else None,
                               "pf": _pf(sum(wins), losses), "no_losses": bool(wins) and not losses,
                               "drawdown": round(dd, 2) if closed else None,
                               "trades_month": round(closed * 30 / days, 2) if days >= 1 else None}
    return out


def summary(trades: list[dict], open_trades: list[dict] | None = None, start: datetime | None = None,
            base: float | None = None, epochs: dict | None = None) -> dict:
    """Result, hit rate, payoff, drawdown and the curve of the system's trades."""
    start = start or since()
    pnl = [float(t.get("profit_abs") or 0.0) for t in trades]
    wins = [p for p in pnl if p > 0]
    losses = [-p for p in pnl if p < 0]
    own_open = [t for t in open_trades or [] if is_system(t.get("enter_tag")) and entry_filled(t) and
                (parse_dt(t.get("open_date")) or start) >= start]
    marked = [t.get("profit_abs") for t in own_open]
    upnl = round(sum(map(float, marked)), 2) if all(p is not None and isfinite(float(p)) for p in marked) else None
    curve, cum, peak, dd = [[iso(start), 0.0]], 0.0, 0.0, 0.0
    for t, p in zip(trades, pnl, strict=True):
        cum += p
        peak = max(peak, cum)
        dd = max(dd, peak - cum)
        curve.append([iso(parse_dt(t["close_date"])), round(cum, 2)])
    if own_open and upnl is not None:
        curve.append([iso(datetime.now(UTC)), round(cum + upnl, 2)])
    by_reason: dict[str, dict] = {}
    by_side = {"long": {"n": 0, "pnl": 0.0}, "short": {"n": 0, "pnl": 0.0}}
    for t, p in zip(trades, pnl, strict=True):
        b = by_reason.setdefault(t.get("exit_reason") or "?", {"n": 0, "pnl": 0.0})
        b["n"] += 1
        b["pnl"] = round(b["pnl"] + p, 2)
        s = by_side["short" if t.get("is_short") else "long"]
        s["n"] += 1
        s["pnl"] = round(s["pnl"] + p, 2)
    n = len(pnl)
    total = sum(pnl) + upnl if upnl is not None else None
    return {
        "since": iso(start), "closed": n, "wins": len(wins), "win_rate": round(len(wins) / n, 3) if n else None,
        "pnl": round(sum(pnl), 2), "open": len(own_open), "open_pnl": upnl, "total": round(total, 2) if total is not None else None,
        "pct": round(total / base, 5) if total is not None and base else None, "base": round(base, 2) if base else None,
        "pf": _pf(sum(wins), sum(losses)), "avg_win": round(sum(wins) / len(wins), 2) if wins else None,
        "avg_loss": round(-sum(losses) / len(losses), 2) if losses else None,
        "max_dd": round(dd, 2), "by_reason": by_reason, "by_side": by_side, "curve": curve, "epochs": epochs or {},
    }


def overview(reg, open_trades: list[dict] | None = None, *, closed_trades: list[dict] | None = None) -> dict:
    """What the control room shows as the system's result (`/api/overview` → `system`)."""
    start = since()
    trades = system_trades(reg, start) if closed_trades is None else closed_trades
    row = reg.one("SELECT equity FROM equity WHERE ts <= ? ORDER BY ts DESC LIMIT 1", (iso(start)[:16],)) \
        or reg.one("SELECT equity FROM equity ORDER BY ts LIMIT 1")
    base = float(row["equity"]) if row and row.get("equity") else None
    desks = reg.kv_get("desks") or {}
    epochs = {str(desks.get("epoch")): desks.get("created")} if desks.get("epoch") else {}
    manual_closes = reg.kv_get("manual_closes") or {}
    own_open = [t for t in (open_trades or []) if not (manual_closes.get(str(t.get("trade_id"))) or {}).get("partial")]
    out = summary(trades, own_open, start, base, epochs)
    n_all = (reg.one("SELECT COUNT(*) n FROM live_trades") or {}).get("n") or 0
    out["excluded"] = int(n_all) - len(trades)
    out["manual"] = manual(reg, start)
    return out


def manual(reg, start: datetime | None = None) -> dict:
    """Trades closed or changed by hand since the clean start: out of every figure, shown apart."""
    from aitrader.reconcile import strategy_of
    start = start or since()
    rows = []
    for r in reg.q("SELECT trade_id, sleeve_id, pair, is_short, open_date, close_date, open_rate, close_rate, "
                   "profit_ratio, profit_abs, exit_reason FROM live_trades WHERE sleeve_id LIKE 'manual-%' "
                   "ORDER BY close_date DESC"):
        od = parse_dt(r.get("open_date"))
        if od is None or od < start:
            continue
        rows.append({**r, "strategy": strategy_of(r.get("sleeve_id"))})
    pending = [{"trade_id": k, **v} for k, v in ((reg.kv_get("reconcile") or {}).get("pending") or {}).items()
               if v.get("kind") in ("gone", "smaller")]
    return {"n": len(rows), "pnl": round(sum(float(r.get("profit_abs") or 0) for r in rows), 2),
            "trades": rows, "pending": pending}


def company(reg, system: dict | None, book: dict | None, positions_available: bool) -> dict:
    """Actual strategy performance, plus the exact current assignments' individual backtests."""
    book = book or {}
    confirmed = bool(book.get("manifest_loaded")) and book.get("state") in {"ready", "paused"}
    rows = []
    if confirmed:
        tested = (reg.kv_get("universe_screen") or {}).get("coins") or {}
        for row in book.get("rows") or []:
            if not row.get("admits_entry"):
                continue
            match = next((c for c in tested.get(row["pair"], []) if c.get("id") == row["id"]), {})
            main, recent = match.get("A") or {}, match.get("B") or {}
            rows.append({
                "coin": row["coin"], "id": row["id"], "method": row["method"], "timeframe": row.get("timeframe"),
                "test": {"trades_month": main.get("tpm"), "pf": main.get("pf"), "drawdown_pct": main.get("dd"),
                         "recent_trades": recent.get("trades"), "recent_pf": recent.get("pf")} if main else None,
            })
    demo = None
    if system is not None:
        outside = system.get("manual") or {}
        demo = {
            "since": system["since"], "closed": system["closed"], "wins": system["wins"],
            "closed_pnl": system["pnl"], "pf": system["pf"], "win_rate": system["win_rate"],
            "closed_drawdown": system["max_dd"] if system["closed"] else None,
            "open_positions": system["open"] if positions_available else None,
            "open_pnl": system["open_pnl"] if positions_available else None,
            "outside_count": outside.get("n") or 0, "outside_pnl": outside.get("pnl") or 0.0,
        }
    return {"demo": demo, "roster_confirmed": confirmed, "rows": rows,
            "tested": sum(row["test"] is not None for row in rows)}
