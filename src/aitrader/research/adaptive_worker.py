"""Seal monthly candidates, complete forward reviews, publish a Demo-only batch."""

from __future__ import annotations

import json
import logging
import math
import time
from datetime import timedelta

import pandas as pd

from aitrader import adaptive, demo_approvals, memguard, realism
from aitrader.families import get_family
from aitrader.registry import Registry
from aitrader.research.adaptive_market import BybitMarket
from aitrader.research.adaptive_rules import choices, live_params, month, ms, run_engine
from aitrader.settings import get_settings
from aitrader.util import iso, parse_dt, read_json, setup_logging, utcnow

log = logging.getLogger(__name__)


def cost_snapshot(reg: Registry, pair: str, book: adaptive.AdaptiveBook, now) -> dict:
    """Record genuine Demo fills known at the freeze and keep the realism haircut floor."""
    ids = {book.roots[pair]["id"]} | {r["version"] for r in reg.q(
        "SELECT version FROM adaptive_versions WHERE book = ? AND pair = ?", (book.identity, pair))}
    trades = reg.q("SELECT trade_id, sleeve_id, close_date, profit_abs, raw FROM live_trades WHERE pair = ?", (pair,))
    fees, fills, gross, used = [], [], 0.0, []
    for trade in trades:
        closed = parse_dt(trade["close_date"])
        if (trade["sleeve_id"] not in ids or not closed
                or not month(now, -book.window) <= closed < now):
            continue
        used.append(trade["trade_id"])
        gross += float(trade.get("profit_abs") or 0.0)
        raw = trade.get("raw") or {}
        for field in ("fee_open", "fee_close"):
            fee = raw.get(field)
            if isinstance(fee, (int, float)) and math.isfinite(fee) and fee >= 0:
                fees.append(float(fee))
        for order in raw.get("orders") or []:
            average, limit = order.get("average"), order.get("price")
            if (isinstance(average, (int, float)) and isinstance(limit, (int, float))
                    and math.isfinite(average) and math.isfinite(limit) and min(average, limit) > 0):
                fills.append(abs(average / limit - 1))
    return {
        "fee": max([0.00055, *fees]),
        "slip": max([realism.SLIPPAGE_PER_SIDE, 0.0005, *fills]),
        "closed_demo_trade_ids": sorted(used), "closed_demo_net_usdt": round(gross, 6),
        "known_demo_fees": len(fees), "known_demo_price_deviations": len(fills),
    }


def _parity(app, payload: dict, recipe: dict, begin: int) -> bool:
    """Check that the engine's candidate has the normal live strategy's signals."""
    data = payload["market"]["candles"][recipe["timeframe"]]
    frame = pd.DataFrame({word: data[key] for key, word in {
        "o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"
    }.items()})
    frame["date"] = pd.to_datetime(data["t"], unit="ms", utc=True)
    live = live_params(recipe)
    if live is None:
        return False
    mask = frame["date"] >= pd.Timestamp(begin, unit="ms", tz="UTC")
    actual = get_family(recipe["family"]).populate(frame, live).loc[mask]
    if actual.empty:
        return False
    js = run_engine(app, payload | {"mode": "signal", "begin": begin,
                                  "row": payload["row"] | {"current": recipe}})
    return all(actual[name].fillna(False).astype(int).tolist() == js[key] for name, key in (
        ("long_sig", "longEntry"), ("short_sig", "shortEntry"),
        ("exit_long_sig", "longExit"), ("exit_short_sig", "shortExit"),
    ))


def review(s, reg: Registry, book: adaptive.AdaptiveBook, cutoff, market=None) -> bool:
    at = ms(cutoff)
    if reg.one("SELECT 1 FROM adaptive_runs WHERE book = ? AND month = ?", (book.identity, at)):
        return False
    if market is None:
        market = BybitMarket()
    earlier = reg.one("SELECT proposals FROM adaptive_runs WHERE book = ? AND month = ?",
                      (book.identity, ms(month(cutoff, -3))))
    frozen = json.loads(earlier["proposals"]) if earlier else {}
    current = adaptive.current_configs(reg, book)
    lineage = {pair: row["id"] for pair, row in current.items()}
    proposals, decisions, changes = {}, {}, {}
    wallet_items = []
    begin_times = []
    for pair, root in book.roots.items():
        snapshot = cost_snapshot(reg, pair, book, cutoff)
        if root.get("family") == "atlas_frozen":
            # The owner's Atlas recipe (45m frames from 15m candles) has no twin in the JS replay; it is fixed and
            # left out of both sides of the wallet comparison (research/atlas measures it on its own).
            decisions[pair] = {"pass": False, "reason": "owner_fixed_recipe", "modeled_costs": snapshot}
            continue
        data = market.history(pair, [root["timeframe"]], at, s.state_dir / "adaptive-market", book.leverage)
        wallet_items.append({"row": {"root": root, "current": current[pair]}, "market": data,
                             "costs": snapshot})
        if pair not in book.adaptable:
            decisions[pair] = {"pass": False, "reason": "owner_fixed_recipe", "modeled_costs": snapshot}
            continue
        row = {"root": root, "current": current[pair], "variants": [root, *choices(root)]}
        payload = {"row": row, "market": data, "costs": snapshot, "cutoff": at, "leverage": book.leverage}
        fit = run_engine(s.app_dir, payload | {"mode": "select", "window": book.window})
        # Start after the last day for which any candle was already observable when sealed.
        sealed = utcnow()
        valid_from = sealed.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        proposals[pair] = {"incumbent": lineage[pair], "freeze": iso(sealed), "validation_begin": ms(valid_from),
                           "costs": snapshot, "fit": fit,
                           "source": data["source"], "first_candle": data["candles"][root["timeframe"]]["t"][0]}
        prev = frozen.get(pair) or {}
        params = ((prev.get("fit") or {}).get("candidate") or {}).get("params")
        begin = prev.get("validation_begin")
        candidate = next((x for x in row["variants"] if x["params"] == params), None)
        reason = "no_frozen_challenger" if candidate is None else "incumbent_changed_since_freeze"
        result = {"reason": reason, "pass": False}
        comparison_costs = snapshot
        if candidate and prev.get("incumbent") == lineage[pair] and isinstance(begin, int) and begin < at:
            # Use both the frozen quote assumptions and any actual increase observed by review time.
            comparison_costs = {k: max(snapshot[k], prev["costs"][k]) for k in ("fee", "slip")}
            comparable = payload | {"costs": comparison_costs}
            result = run_engine(s.app_dir, comparable | {
                "mode": "confirm", "begin": begin, "row": row | {"candidate": candidate},
            })
            if result["pass"] and (
                not _parity(s.app_dir, comparable, current[pair], begin)
                or not _parity(s.app_dir, comparable, candidate, begin)
            ):
                result = result | {"pass": False, "reason": "live_signal_parity"}
            if result["pass"]:
                changes[pair] = candidate["params"]
                begin_times.append(begin)
        decisions[pair] = result | {"modeled_costs": comparison_costs}
        wallet_items[-1]["costs"] = comparison_costs
    wallet = None
    if changes:
        proposed_items = [x | {"row": x["row"] | {"current": x["row"]["current"] | {
            "params": changes.get(x["row"]["root"]["pair"], x["row"]["current"]["params"])
        }}} for x in wallet_items]
        capital = float(reg.kv_get("last_equity") or 0)
        if math.isfinite(capital) and capital > 0:
            options = {"mode": "wallet", "begin": max(begin_times), "cutoff": at,
                       "leverage": book.leverage, "capital": capital, "stress": 2,
                       "capitalSlots": book.capital_slots}
            old = run_engine(s.app_dir, options | {"items": wallet_items})
            new = run_engine(s.app_dir, options | {"items": proposed_items})
            wallet = {"capital": capital, "current": without_daily(old), "proposed": without_daily(new)}
            if (not old or not new or new["final"] <= old["final"] or new["ddi"] > old["ddi"]
                    or new["ddi"] >= s.lifecycle.account_kill_dd * 100
                    or new["liq"] or new["stopBeyondLiq"] > old["stopBeyondLiq"]):
                changes = {}
        else:
            changes = {}
    payload_out = {"lineage": lineage, "changes": changes, "reviews": decisions, "wallet": wallet}
    with reg.conn() as conn:
        cursor = conn.execute(
            "INSERT OR IGNORE INTO adaptive_runs (book, month, created, proposals, decisions) VALUES (?, ?, ?, ?, ?)",
            (book.identity, at, iso(), json.dumps(proposals, allow_nan=False), json.dumps(payload_out, allow_nan=False)),
        )
    if cursor.rowcount:
        reg.event("adaptive", f"Bybit Demo rolling review {cutoff:%Y-%m}: {len(changes)} approved parameter updates",
                  data={"reviews": {p: r["reason"] for p, r in decisions.items()},
                        "proposed": sorted(changes), "wallet": wallet})
    return bool(cursor.rowcount)


def without_daily(report: dict | None) -> dict | None:
    return {k: v for k, v in report.items() if k != "daily"} if report else None


def main() -> None:
    setup_logging("adaptive")
    s = get_settings()
    reg = Registry(s.registry_path)
    market = BybitMarket()
    log.info("Rolling Bybit Demo review worker started")
    while True:
        try:
            roster = adaptive.book(demo_approvals.snapshot(s.config_dir), read_json(s.config_dir / "trade.json", {}))
            if roster and s.lifecycle.demo_mode == "desks" and s.lifecycle.demo_passed_only:
                cutoff = month(utcnow())
                if not reg.one("SELECT 1 FROM adaptive_runs WHERE book = ? AND month = ?",
                               (roster.identity, ms(cutoff))) and memguard.wait_for_headroom(320, timeout_s=1):
                    log.info("Rolling Demo review %s: %s strategies eligible for parameter updates, %s in roster",
                             cutoff.strftime("%Y-%m"), len(roster.adaptable), len(roster.roots))
                    review(s, reg, roster, cutoff, market)
        except Exception as error:  # noqa: BLE001 – a failed research task is retried and cannot block the bot
            log.warning("Adaptive Demo research deferred: %s", error)
        time.sleep(900)


if __name__ == "__main__":
    main()
