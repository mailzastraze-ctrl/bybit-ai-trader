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


# ---------------------------------------------------------------------------- the company as a whole
# Owner, 29.11: "a small panel with the average PF, return and drawdowns of the strategies that trade,
# taken together as a company – trades per month and so on: the averages I can supposedly count on".
# What history promises for today's desks, next to what the demo has delivered.
_company_cache: dict = {}


def _desk_inputs(reg) -> list[dict]:
    """Per traded strategy: trades a month on its coin, PF and hit rate on history, whether it beat
    the shuffled-history decoys (universe screen) – from the desks of the current experiment."""
    from aitrader import desks as D
    st = reg.kv_get("desks") or {}
    uni = {c["id"]: c for xs in ((reg.kv_get("universe_screen") or {}).get("coins") or {}).values()
           for c in xs or [] if isinstance(c, dict) and c.get("id")}
    out = []
    for pair, d in (st.get("coins") or {}).items():
        for x in D.picks(d):
            sid = x.get("strategy")
            c = uni.get(sid)
            if c:
                a = c.get("A") or {}
                out.append({"pair": pair, "id": sid, "tpm": float(a.get("tpm") or x.get("per_month") or 0),
                            "pf": float(a.get("pf") or 0), "win": float(a.get("win") or 0) / 100.0,
                            "dd": float(a.get("dd") or 0) / 100.0, "ret_year": c.get("cagr"),
                            "luck": bool(c.get("beats_luck")), "source": "screen"})
                continue
            r = reg.one("SELECT oos FROM strategies WHERE id=?", (sid,)) or {}
            o = r.get("oos") or {}
            out.append({"pair": pair, "id": sid, "tpm": float(x.get("per_month") or 0), "pf": float(o.get("profit_factor") or 0),
                        "win": float(o.get("win_rate") or 0), "dd": float(x.get("max_dd") or o.get("max_drawdown") or 0),
                        "ret_year": None, "luck": False, "source": "walkforward"})
    return [x for x in out if x["tpm"] > 0 and x["pf"] > 0 and 0 < x["win"] < 1]


def _active_screen_inputs(reg, active: set[tuple[str, str]]) -> list[dict]:
    """Use the manifest's actual (pair, strategy) assignments, never the frozen desks."""
    out = []
    coins = (reg.kv_get("universe_screen") or {}).get("coins") or {}
    for pair, configs in coins.items():
        for c in configs or []:
            if not isinstance(c, dict) or (pair, c.get("id")) not in active or c.get("beats_luck") is not True:
                continue
            a = c.get("A") or {}
            out.append({"pair": pair, "id": c["id"], "tpm": float(a.get("tpm") or 0),
                        "pf": float(a.get("pf") or 0), "win": float(a.get("win") or 0) / 100,
                        "dd": float(a.get("dd") or 0) / 100, "ret_year": c.get("cagr"),
                        "luck": True, "source": "screen"})
    return [x for x in out if x["tpm"] > 0 and x["pf"] > 0 and 0 < x["win"] < 1]


def promise(inputs: list[dict], risk_usdt: float, equity: float | None, sims: int = 400, seed: int = 7) -> dict | None:
    """What history promises at the bot's sizing (every trade risks `risk_usdt` at its stop):
    a loss is taken as the full stop (−1 R, as on the demo: −1.06 R on average), a win then follows
    from PF and hit rate (W = PF·(1−p)/p R). Expected R per trade (1−p)(PF−1). The drawdown is a
    Monte Carlo over a year of the company's trades, strategies independent – real trades are
    correlated (several coins enter the same direction together), so the real drawdown is larger."""
    import numpy as np
    if not inputs:
        return None
    tpm = np.array([x["tpm"] for x in inputs])
    p = np.array([x["win"] for x in inputs])
    pf = np.array([x["pf"] for x in inputs])
    w = pf * (1 - p) / p
    e_r = (1 - p) * (pf - 1)
    lam = float(tpm.sum())
    month_r = float((tpm * e_r).sum())
    rng = np.random.default_rng(seed)
    n = min(int(lam * 12) + 1, 30_000)
    probs = tpm / lam
    dds = []
    for _ in range(sims):
        k = rng.choice(len(inputs), size=n, p=probs)
        r = np.where(rng.random(n) < p[k], w[k], -1.0)
        cum = np.cumsum(r)
        dds.append(float((np.maximum.accumulate(np.maximum(cum, 0)) - cum).max()))
    dd_med, dd95 = float(np.median(dds)), float(np.percentile(dds, 95))
    pct = (lambda v: round(v / equity, 4)) if equity else (lambda v: None)
    return {"strategies": len(inputs), "trades_month": round(lam, 1), "pf_avg": round(float(pf.mean()), 2),
            "pf_median": round(float(np.median(pf)), 2), "win_rate": round(float((p * tpm).sum() / lam), 3),
            "r_per_trade": round(month_r / lam, 3), "month_usdt": round(month_r * risk_usdt, 0),
            "month_pct": pct(month_r * risk_usdt), "year_pct": pct(month_r * risk_usdt * 12),
            "dd_avg_strategy": round(float(np.mean([x["dd"] for x in inputs])), 4),
            "dd_median_usdt": round(dd_med * risk_usdt, 0), "dd95_usdt": round(dd95 * risk_usdt, 0),
            "dd95_pct": pct(dd95 * risk_usdt), "risk_usdt": round(risk_usdt, 2)}


def actual(system: dict | None, equity: float | None) -> dict | None:
    """The demo so far, in the same terms."""
    if not system or not system.get("since"):
        return None
    days = max((datetime.now(UTC) - parse_dt(system["since"])).total_seconds() / 86400, 1.0)
    m = 30.44 / days
    total = float(system.get("total") or 0)
    return {"days": round(days, 1), "trades_month": round((system.get("closed") or 0) * m, 1), "pf": system.get("pf"),
            "win_rate": system.get("win_rate"), "month_usdt": round(total * m, 0),
            "month_pct": round(total * m / equity, 4) if equity else None, "total": total,
            "max_dd_usdt": system.get("max_dd"), "max_dd_pct": round(system["max_dd"] / equity, 4) if equity and system.get("max_dd") else None,
            "avg_win": system.get("avg_win"), "avg_loss": system.get("avg_loss"), "closed": system.get("closed")}


def company(reg, system: dict | None = None, risk: float = 0.001,
            active: set[tuple[str, str]] | None = None) -> dict:
    """The panel: history's promise for all traded strategies, for those that beat luck, and the demo."""
    st = reg.kv_get("desks") or {}
    uni = reg.kv_get("universe_screen") or {}
    row = reg.one("SELECT equity FROM equity ORDER BY ts DESC LIMIT 1")
    equity = float(row["equity"]) if row and row.get("equity") else None
    key = (st.get("updated"), uni.get("ts"), round(equity or 0, -2), risk,
           tuple(sorted(active)) if active is not None else None)
    hit = _company_cache.get("v")
    if hit and hit[0] == key and (datetime.now(UTC) - hit[1]).total_seconds() < 600:
        res = dict(hit[2])
    else:
        inputs = _desk_inputs(reg)
        risk_usdt = (equity or 50_000.0) * risk
        green = _active_screen_inputs(reg, active) if active is not None else [x for x in inputs if x["luck"]]
        res = {"all": promise(inputs, risk_usdt, equity), "lucky": promise(green, risk_usdt, equity),
               "coins": len({x["pair"] for x in inputs}), "luck_ok": len({x["pair"] for x in green}),
               "equity": equity, "risk": risk, "active_only": active is not None,
               "active_count": len(active) if active is not None else None,
               "active_covered": len(green) if active is not None else None}
        _company_cache["v"] = (key, datetime.now(UTC), res)
    res["demo"] = actual(system, equity)
    return res
