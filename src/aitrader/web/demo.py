"""Read model for the bot's live assignments, shared by the Overview and Coins pages."""

from aitrader.desks import coin_name
from aitrader.lifecycle import OWNER_UMA_BB
from aitrader.manifest import Manifest
from aitrader.observe import has_exchange_stop
from aitrader.perf import entry_filled
from aitrader.settings import EQUAL_DEMO_LEVERAGE, equal_demo_margin
from aitrader.web.names import names


def overview(reg, manifest: Manifest, positions: list[dict] | None, bot_up: bool, loaded: bool,
             config: dict, equity: float | None = None) -> dict:
    current = {
        (trade.get("enter_tag"), trade["pair"]): trade for trade in (positions or [])
        if isinstance(trade, dict) and trade.get("pair")
    }
    equal = equal_demo_margin(config)
    pairs = manifest.entry_pairs()
    slots = len(pairs)
    leverage = min(EQUAL_DEMO_LEVERAGE, float(config.get("aitrader", {}).get("max_leverage", EQUAL_DEMO_LEVERAGE)))
    state = "offline" if not bot_up else "paused" if manifest.entries_paused else "syncing" if not loaded else "ready"
    labels = names(reg, {sl.id for sl in manifest.sleeves if sl.accept_entries} | {sid for sid, _ in current if sid})
    rows = []

    def assignment(sid: str | None, pair: str, sleeve, admits_entry: bool, position: dict | None) -> dict:
        label = labels.get(sid) or {}
        method = "Bollinger 20 / 2,75σ" if sid == OWNER_UMA_BB else label.get("method") or sid or "Позиция без стратегии"
        return {
            "id": sid, "pair": pair, "coin": coin_name(pair), "code": label.get("code"), "method": method,
            "timeframe": sleeve.timeframe if sleeve else None, "manual": sid == OWNER_UMA_BB,
            "sides": sleeve.sides if sleeve else [],
            "admits_entry": admits_entry, "status": state if admits_entry else "closing",
            "leverage": (leverage if equal else sleeve.leverage) if admits_entry else None,
            "position": None if position is None else {
                "side": "short" if position.get("is_short") else "long", "leverage": position.get("leverage"),
                "profit_abs": position.get("profit_abs"), "is_filled": entry_filled(position),
            },
        }

    for sleeve in manifest.sleeves:
        if not sleeve.accept_entries:
            continue
        for pair in sleeve.pairs:
            rows.append(assignment(sleeve.id, pair, sleeve, True, current.pop((sleeve.id, pair), None)))
    for (sid, pair), position in current.items():
        rows.append(assignment(sid, pair, manifest.by_id(sid), False, position))
    rows.sort(key=lambda r: (not r["admits_entry"], r["coin"], r["id"] or ""))
    margin = equity / slots if equal and slots and equity is not None and equity > 0 else None
    return {
        "state": state, "manifest_loaded": loaded, "version": manifest.version, "updated": manifest.updated,
        "pairs": slots, "strategies": len({r["id"] for r in rows if r["admits_entry"]}),
        "closing": sum(not r["admits_entry"] for r in rows),
        "open_positions": None if positions is None else sum(entry_filled(t) for t in positions if isinstance(t, dict)),
        "funding_mode": "equal_margin" if equal else "risk", "margin_fraction": 1 / slots if equal and slots else None,
        "target_margin": margin, "target_notional": margin * leverage if margin is not None else None,
        "target_leverage": leverage if equal else None, "rows": rows,
    }


def positions(rows: list[dict], manual_closes: dict) -> list[dict]:
    out = []
    for t in rows:
        exit_order = next((o for o in t.get("orders") or [] if o.get("is_open") and not o.get("ft_is_entry")
                           and o.get("ft_order_side") != "stoploss"), {})
        out.append({key: t.get(key) for key in ("trade_id", "pair", "enter_tag", "is_short", "leverage", "stake_amount",
                    "profit_abs", "profit_ratio", "open_date", "open_rate", "amount", "stop_loss_abs", "funding_fees")} | {
            "is_filled": entry_filled(t), "exchange_stop": has_exchange_stop(t),
            "exit_order_price": exit_order.get("price") or exit_order.get("safe_price"),
            "exit_order_reason": (exit_order.get("ft_order_tag") or t.get("exit_reason")) if exit_order else None,
            "external_intervention": bool((manual_closes.get(str(t.get("trade_id"))) or {}).get("partial")),
        })
    return out


def add_costs(reg, rows: list[dict]) -> None:
    """Expose Freqtrade's recorded fees/funding and its requested prices; null means unavailable."""
    if not rows:
        return
    ids = tuple(t["trade_id"] for t in rows)
    raw = {t["trade_id"]: t["raw"] or {} for t in reg.q(
        "SELECT trade_id, raw FROM live_trades WHERE trade_id IN (" + ",".join("?" for _ in ids) + ")", ids
    )}
    for trade in rows:
        t = raw.get(trade["trade_id"], {})
        trade["costs"] = {key: t.get(key) for key in ("fee_open_cost", "fee_open_currency", "fee_close_cost",
                                                     "fee_close_currency", "funding_fees", "open_rate_requested",
                                                     "close_rate_requested")}
