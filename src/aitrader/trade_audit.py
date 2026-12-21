"""Read-only, all-history Demo trade attribution and prospective regime diagnostics."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import timedelta

from aitrader import reconcile
from aitrader.util import iso, parse_dt, utcnow

POLICY = "btc-24h-168h-v1"
POLICY_START = "2026-12-22T00:00:00Z"


def num(v) -> float | None:
    try:
        v = float(v)
        return v if math.isfinite(v) else None
    except (ValueError, TypeError):
        return None


def regime(closes: dict[int, float], entry_ms: int) -> str:
    """BTC close at the last completed UTC hour; no current/forward bars."""
    hour = 3600000
    at = entry_ms // hour * hour - hour
    v = [num(closes.get(at - n * hour)) for n in range(169)]
    if any(x is None or x <= 0 for x in v):
        return "unknown"
    r24, r168 = v[0] / v[24] - 1, v[0] / v[168] - 1
    if r24 >= .01 and r168 >= .02:
        return "bull"
    if r24 <= -.01 and r168 <= -.02:
        return "bear"
    return "mixed"


def audit(trade: dict, btc: dict[int, float], old: dict | None = None) -> dict:
    raw = trade.get("raw")
    raw = raw if isinstance(raw, dict) else {}
    pnl = num(trade.get("profit_abs"))
    sign = -1 if trade.get("is_short") else 1
    side = "short" if sign < 0 else "long"
    try:
        fills = reconcile._exit_fills(raw)
    except (TypeError, ValueError):
        fills = []
    qty = sum(num(x.get("filled")) or 0 for x in fills)
    prices = [num(x.get("average") or x.get("safe_price") or x.get("price")) for x in fills]
    close = sum(float(x["filled"]) * p for x, p in zip(fills, prices, strict=True)) / qty if qty > 0 and all(
        p is not None and p > 0 for p in prices) else None
    entry = num(trade.get("open_rate"))
    initial = num(raw.get("initial_stop_loss_abs"))
    stop = num(raw.get("stop_loss_abs"))
    risk = abs(entry - initial) if entry and initial and entry != initial else None
    first = num(fills[0].get("order_filled_timestamp")) if fills else None
    last = num(fills[-1].get("order_filled_timestamp")) if fills else None
    span = (last - first) / 1000 if first is not None and last is not None else None
    reason = str(trade.get("exit_reason") or "unknown")
    manual = str(trade.get("sleeve_id") or "").startswith(reconcile.MANUAL_PREFIX)
    is_stop = reason in {"stoploss_on_exchange", "stop_loss", "trailing_stop_loss", "managed_stop"}
    r = sign * (close - entry) / risk if close is not None and risk else None
    gross = sign * qty * (close - entry) if close is not None and entry and qty > 0 else None
    # The difference is not labelled fees: it can include funding, rounding and other accounting.
    residual = gross - pnl if gross is not None and pnl is not None else None
    slip = max(0.0, sign * (stop - close) * qty) if is_stop and stop and close is not None and qty else None
    split = max(0.0, sign * (prices[0] - close) * qty) if is_stop and len(fills) > 1 and close is not None else None
    opened = parse_dt(trade.get("open_date"))
    reg = (old or {}).get("regime", "unknown")
    if reg == "unknown" and opened:
        reg = regime(btc, int(opened.timestamp() * 1000))
    policy_start = parse_dt(POLICY_START)
    evidence = "prospective" if opened and opened >= policy_start else "diagnostic_only"
    adverse = (reg == "bull" and side == "short") or (reg == "bear" and side == "long")
    best = num(trade.get("min_rate" if sign < 0 else "max_rate"))
    worst = num(trade.get("max_rate" if sign < 0 else "min_rate"))
    return {"id": trade.get("trade_id"), "pair": trade.get("pair"), "strategy": trade.get("sleeve_id"),
            "side": side, "open": trade.get("open_date"), "close": trade.get("close_date"), "pnl": pnl,
            "outcome": "unknown" if pnl is None else "win" if pnl > 0 else "loss" if pnl < 0 else "flat",
            "reason": reason, "manual": manual, "exit_fills": len(fills), "exit_qty": qty or None,
            "exit_span_s": span, "weighted_exit": close, "gross": gross, "gross_minus_net": residual,
            "initial_r": r, "stop_slippage_quote": slip, "split_adverse_quote": split,
            "observed_mfe_r": sign * (best - entry) / risk if best and risk else None,
            "observed_mae_r": sign * (worst - entry) / risk if worst and risk else None,
            "fee_open_cost": num(raw.get("fee_open_cost")), "fee_close_cost": num(raw.get("fee_close_cost")),
            "reported_funding": num(raw.get("funding_fees")),
            "regime": reg, "regime_policy": POLICY, "evidence": evidence,
            "filter_would_skip": adverse if reg != "unknown" else None,
            "data_complete": close is not None and risk is not None and pnl is not None}


def summarize(rows: list[dict]) -> dict:
    groups = defaultdict(list)
    for r in rows:
        if r["manual"]:
            continue
        for key in ("all", "pair:" + str(r["pair"]), "side:" + r["side"],
                    "exit:" + r["reason"], "regime:" + r["regime"],
                    "pair_regime:" + str(r["pair"]) + ":" + r["side"] + ":" + r["regime"]):
            groups[key].append(r)
    out = {}
    for key, rs in groups.items():
        p = [r["pnl"] for r in rs if r["pnl"] is not None]
        gp, gl = sum(max(0, x) for x in p), -sum(min(0, x) for x in p)
        out[key] = {"n": len(rs), "known_pnl": len(p), "wins": sum(x > 0 for x in p),
                    "losses": sum(x < 0 for x in p), "net": round(sum(p), 2),
                    "pf": round(gp / gl, 4) if gl else None,
                    "incomplete": sum(not r["data_complete"] for r in rs),
                    "split_stops": sum(r["split_adverse_quote"] is not None for r in rs),
                    "split_cost": round(sum(r["split_adverse_quote"] or 0 for r in rs), 2)}
    return out


def update(reg, ft, now=None) -> dict:
    now = now or utcnow()
    old = (reg.kv_get("trade_audit") or {}).get("trades") or {}
    btc = {}
    try:
        reply = ft.pair_candles("BTC/USDT:USDT", "1h", 1000) or {}
        cols = reply["columns"]
        ci = cols.index("close")
        ti = cols.index("__date_ts")
        btc = {int(row[ti]): float(row[ci]) for row in reply["data"]
               if num(row[ti]) is not None and num(row[ci]) is not None and row[ti] + 3600000 <= now.timestamp() * 1000}
    except Exception:  # noqa: BLE001 – unavailable data stays unknown
        pass
    if len(btc) < 169:
        try:
            from aitrader.demo14_data import fetch_rows
            cutoff = int(now.timestamp() * 1000) // 3600000 * 3600000
            btc = {int(r[0]): float(r[4]) for r in fetch_rows("BTCUSDT", "60", cutoff - 1, 1000)
                   if int(r[0]) + 3600000 <= cutoff and num(r[4]) is not None}
        except Exception:  # noqa: BLE001
            pass
    rows = reg.q("SELECT * FROM live_trades ORDER BY trade_id")
    results = {str(r["trade_id"]): audit(r, btc, old.get(str(r["trade_id"]))) for r in rows}
    ledger = reg.kv_get("sigcheck_ledger") or {}
    matched = defaultdict(list)
    for key, v in ledger.items():
        if isinstance(v, dict) and v.get("v") == "taken":
            matched[(v.get("pair"), v.get("tag"), key.rsplit("|", 1)[-1])].append(parse_dt(v.get("close")))
    for tid, r in results.items():
        opened = parse_dt(r["open"])
        matches = [t for t in matched[(r["pair"], reconcile.strategy_of(r["strategy"]), r["side"])]
                   if opened and t and t - timedelta(minutes=1) <= opened <= t + timedelta(minutes=40)]
        previous = old.get(tid) or {}
        r["entry_signal_evidence"] = (iso(max(matches)) if matches else previous.get("entry_signal_evidence"))
        r["entry_signal_status"] = "matched" if r["entry_signal_evidence"] else "unverified"
    prospective = [r for r in results.values() if r["evidence"] == "prospective" and r["filter_would_skip"] is not None]
    out = {"ts": iso(now), "policy": POLICY, "policy_start": POLICY_START, "trades": results,
           "summary": summarize(list(results.values())), "prospective": {
               "baseline": summarize(prospective).get("all"),
               "filtered": summarize([r for r in prospective if not r["filter_would_skip"]]).get("all"),
               "skipped": sum(r["filter_would_skip"] for r in prospective if not r["manual"]),
               "mode": "observation_only", "warning": "trade-level counterfactual, not a portfolio replay"}}
    reg.kv_set("trade_audit", out)
    return out
