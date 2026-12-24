"""Read model for the bot's live assignments, shared by the Overview and Coins pages."""

from aitrader.desks import coin_name
from aitrader.families import demo_year
from aitrader.lifecycle import OWNER_DEMO
from aitrader.manifest import Manifest
from aitrader.perf import entry_filled
from aitrader.settings import EQUAL_DEMO_LEVERAGE, equal_demo_margin
from aitrader.web.cards import TITLE
from aitrader.web.names import names


def describe_recipe(source: dict | None) -> dict | None:
    if source is None:
        return None
    keys = ("strategy", "name", "frame", "params", "filters", "exits", "verdict",
            "test_window", "chosen_on", "annual_replay", "atlas_report", "A", "B")
    return {key: source[key] for key in keys if key in source}


def overview(reg, manifest: Manifest, positions: list[dict] | None, bot_up: bool, loaded: bool,
             config: dict, equity: float | None = None, approvals: dict | None = None) -> dict:
    current = {
        (trade.get("enter_tag"), trade["pair"]): trade for trade in (positions or [])
        if isinstance(trade, dict) and trade.get("pair")
    }
    equal = equal_demo_margin(config)
    pairs = manifest.entry_pairs()
    slots = manifest.capital_slots if equal and manifest.capital_slots else len(pairs)
    leverage = min(EQUAL_DEMO_LEVERAGE, float(config.get("aitrader", {}).get("max_leverage", EQUAL_DEMO_LEVERAGE)))
    state = "offline" if not bot_up else "paused" if manifest.entries_paused else "syncing" if not loaded else "ready"
    labels = names(reg)
    recipes = {(r.get("id"), pair): r for pair, records in (approvals or {}).get("coins", {}).items() for r in records}
    frozen_names = {(r.get("id"), pair): r.get("name") for pair, rows in (approvals or {}).get("coins", {}).items()
                    for r in rows if r.get("strategy") == "external_frozen" or r.get("family") == "atlas_frozen"}
    # the 12.12 experiments by what they do (owner, 14.12: «Исправь отображение статистики»), not just the coin
    year_names = {(r.get("id"), pair): TITLE.get(r.get("strategy")) or r.get("name")
                  for pair, rows in (approvals or {}).get("coins", {}).items()
                  for r in rows if r.get("family") == demo_year.NAME}
    rows = []

    def assignment(sid: str | None, pair: str, sleeve, admits_entry: bool, position: dict | None) -> dict:
        label = labels.get(sid) or {}
        source = recipes.get((sid, pair))
        owner = OWNER_DEMO.get(sid)
        if owner and (pair != owner[0] or sleeve is None or sleeve.timeframe != owner[1]):
            owner = None
        method = owner[2] if owner else frozen_names.get((sid, pair)) or label.get("method") or sid or "Позиция без стратегии"
        experimental = sleeve is not None and sleeve.family in {"demo14_frozen", demo_year.NAME, "atlas_frozen"}
        if experimental and sleeve.family == "atlas_frozen":
            method = frozen_names.get((sid, pair)) or "Atlas: " + coin_name(pair)
        elif experimental and year_names.get((sid, pair)):
            method = year_names[(sid, pair)] + " — эксперимент (экзамен не пройден)"
        elif experimental:
            method = "Эксперимент (экзамен не пройден): " + coin_name(pair)
        return {
            "id": sid, "pair": pair, "coin": coin_name(pair), "code": label.get("code"), "method": method,
            "experimental": experimental, "research_status": "failed" if experimental else None,
            "recipe": describe_recipe(source),
            "timeframe": sleeve.timeframe if sleeve else None, "manual": owner is not None,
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
        "pairs": len(pairs), "strategies": len({r["id"] for r in rows if r["admits_entry"]}),
        "closing": sum(not r["admits_entry"] for r in rows),
        "open_positions": None if positions is None else sum(entry_filled(t) for t in positions if isinstance(t, dict)),
        "funding_mode": "equal_margin" if equal else "risk", "margin_fraction": 1 / slots if equal and slots else None,
        "target_margin": margin, "target_notional": margin * leverage if margin is not None else None,
        "target_leverage": leverage if equal else None, "rows": rows,
    }
