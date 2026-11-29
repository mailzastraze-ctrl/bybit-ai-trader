"""The system's own result (owner, 29.11.2026): "remove every extra trade from the history and draw
the correct return curve since the coin experiment started – part of the trades were made before
the fixes, part came from other projects on the demo account".

* **Only the system's trades.** The account balance (`equity` table, Freqtrade's wallet) is the
  whole demo account: other projects on the same API key (e.g. the 2x SOL position of 23.11 the
  bot never opened), manual orders and the funding of their positions move it too. The system's
  result is built from the bot's own trades alone (`live_trades`), never from the balance.
* **Since the clean start** `SYSTEM_SINCE` (default 23.11.2026 19:31 UTC: the coin experiment
  with every fix of that evening live – PR #33 guest entries on their own exit candle, #36 signals
  repeated after a restart). Earlier trades (the previous stage, the flat start, the first three
  hours of the experiment on the old code) are not the system that trades now.
* Out as well: execution tests and the monthly core (closed at the flat start), and any trade id
  listed in kv `perf_exclude` (with a reason).
* The curve is the cumulative realised P&L at each close, plus the open trades at their current
  value as the last point. Percentages are of the account value at the start (a reference only)."""

from __future__ import annotations

import os
from datetime import UTC, datetime

from aitrader.util import iso, parse_dt

SYSTEM_SINCE = "2026-11-23T19:31:00Z"
NOT_SYSTEM = ("exec-test", "core-")


def since() -> datetime:
    return parse_dt(os.environ.get("SYSTEM_SINCE") or SYSTEM_SINCE) or datetime(2026, 11, 23, 19, 31, tzinfo=UTC)


def is_system(tag: str | None) -> bool:
    return bool(tag) and not str(tag).startswith(NOT_SYSTEM)


def system_trades(reg, start: datetime | None = None) -> list[dict]:
    """Closed trades of the system since the clean start, oldest close first."""
    start = start or since()
    skip = {str(k) for k in (reg.kv_get("perf_exclude") or {})}
    out = []
    for r in reg.q("SELECT trade_id, sleeve_id, pair, is_short, open_date, close_date, open_rate, close_rate, "
                   "profit_ratio, profit_abs, exit_reason, stake_amount FROM live_trades ORDER BY close_date"):
        od = parse_dt(r.get("open_date"))
        if od is None or od < start or not is_system(r.get("sleeve_id")) or str(r.get("trade_id")) in skip:
            continue
        out.append(r)
    return out


def _pf(wins: float, losses: float) -> float | None:
    return round(wins / losses, 2) if losses > 0 else None


def summary(trades: list[dict], open_trades: list[dict] | None = None, start: datetime | None = None,
            base: float | None = None, epochs: dict | None = None) -> dict:
    """Result, hit rate, payoff, drawdown and the curve of the system's trades."""
    start = start or since()
    pnl = [float(t.get("profit_abs") or 0.0) for t in trades]
    wins = [p for p in pnl if p > 0]
    losses = [-p for p in pnl if p < 0]
    own_open = [t for t in open_trades or [] if is_system(t.get("enter_tag")) and
                (parse_dt(t.get("open_date")) or start) >= start]
    upnl = round(sum(float(t.get("profit_abs") or 0.0) for t in own_open), 2)
    curve, cum, peak, dd = [[iso(start), 0.0]], 0.0, 0.0, 0.0
    for t, p in zip(trades, pnl, strict=True):
        cum += p
        peak = max(peak, cum)
        dd = max(dd, peak - cum)
        curve.append([iso(parse_dt(t["close_date"])), round(cum, 2)])
    if own_open:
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
    return {
        "since": iso(start), "closed": n, "wins": len(wins), "win_rate": round(len(wins) / n, 3) if n else None,
        "pnl": round(sum(pnl), 2), "open": len(own_open), "open_pnl": upnl, "total": round(sum(pnl) + upnl, 2),
        "pct": round((sum(pnl) + upnl) / base, 5) if base else None, "base": round(base, 2) if base else None,
        "pf": _pf(sum(wins), sum(losses)), "avg_win": round(sum(wins) / len(wins), 2) if wins else None,
        "avg_loss": round(-sum(losses) / len(losses), 2) if losses else None,
        "max_dd": round(dd, 2), "by_reason": by_reason, "by_side": by_side, "curve": curve, "epochs": epochs or {},
    }


def overview(reg, open_trades: list[dict] | None = None) -> dict:
    """What the control room shows as the system's result (`/api/overview` → `system`)."""
    start = since()
    trades = system_trades(reg, start)
    row = reg.one("SELECT equity FROM equity WHERE ts <= ? ORDER BY ts DESC LIMIT 1", (iso(start)[:16],)) \
        or reg.one("SELECT equity FROM equity ORDER BY ts LIMIT 1")
    base = float(row["equity"]) if row and row.get("equity") else None
    desks = reg.kv_get("desks") or {}
    epochs = {str(desks.get("epoch")): desks.get("created")} if desks.get("epoch") else {}
    out = summary(trades, open_trades, start, base, epochs)
    n_all = (reg.one("SELECT COUNT(*) n FROM live_trades") or {}).get("n") or 0
    out["excluded"] = int(n_all) - len(trades)
    return out
