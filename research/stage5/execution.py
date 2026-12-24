"""Compare closed Demo trades to identified entries in the same frozen shadow recipes."""

import math
import runpy
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from aitrader import perf, signal_audit
from aitrader.reconcile import _exit_fills
from aitrader.registry import _dec
from aitrader.util import parse_dt

ROOT = Path(__file__).resolve().parents[2]
DEMO = runpy.run_path(str(ROOT / "scripts" / "demo_results.py"))
BP = 10_000


class ReadRegistry:
    """The production snapshot is opened immutable and is never published."""

    def __init__(self, path):
        self.db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
        self.db.row_factory = sqlite3.Row

    def q(self, sql, params=()):
        return [_dec(row) for row in self.db.execute(sql, params)]

    def kv_get(self, key):
        import json

        row = self.db.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row is not None else None


def ms(value):
    parsed = parse_dt(value)
    return int(parsed.timestamp() * 1000) if parsed is not None else None


def stop_price_diff(stop_row, entry_value):
    if stop_row is None or stop_row["beyond_stop_usd"] is None or entry_value is None:
        return None
    return stop_row["beyond_stop_usd"] / entry_value * BP


def fill_values(raw):
    entry_side = "sell" if raw.get("is_short") else "buy"
    entry_orders = [o for o in raw.get("orders") or [] if o.get("ft_is_entry", o.get("ft_order_side") == entry_side)
                    and float(o.get("filled") or 0) > 0]
    exit_orders = _exit_fills(raw)

    def weighted(orders):
        quantity, notional = 0.0, 0.0
        for order in orders:
            px = signal_audit.signal_ref(order.get("average") or order.get("safe_price"))
            qty = signal_audit.signal_ref(order.get("filled"))
            if px is None or qty is None:
                return 0.0, 0.0
            quantity += qty
            notional += px * qty
        return quantity, notional

    q_in, entry_value = weighted(entry_orders)
    q_out, exit_value = weighted(exit_orders)
    if min(q_in, q_out) <= 0 or not math.isclose(q_in, q_out, rel_tol=1e-5):
        return None
    return entry_value, entry_value / q_in, exit_value / q_out


def links_by_id(archive, rolling):
    by_id = defaultdict(list)
    for key, link in {**archive, **rolling}.items():
        if link.get("v") == "taken" and link.get("trade_id") is not None:
            by_id[str(link["trade_id"])].append((key, link))
    return by_id


def propose(row, frozen, signals, versions):
    tag, pair, direction = row["sleeve_id"], row["pair"], row["side"]
    if row["open_ms"] < ms(frozen["frozen"]):
        return "before_freeze", None
    if any(v["pair"] == pair and ms(frozen["frozen"]) <= v["applied_ms"] <= row["open_ms"]
           for v in versions):
        return "changed_version", None
    options = [t for t in frozen["trade_history"] if t["dir"] == direction]
    opened = frozen.get("open_position")
    if opened is not None and opened["dir"] == direction:
        options.append(opened)
    verified = [(key, v) for key, v in signals if v.get("source") == "exchange"
                and v.get("tag") == tag and v.get("pair") == pair
                and key.rsplit("|", 1)[-1] == ("short" if direction < 0 else "long")
                and ms(v.get("entry")) is not None and abs(ms(v["entry"]) - row["open_ms"]) < 1000]
    if verified:
        found = [t for t in options if t["entry"] == ms(verified[0][1]["close"])]
        if len(verified) > 1 or (verified[0][1].get("candidates") or 1) > 1 or len(found) > 1:
            return "ambiguous", None
        return ("signal-linked", found[0]) if found else ("signal_time_differs", None)
    found = [t for t in options if 0 <= row["open_ms"] - t["entry"] < 15 * 60_000]
    if len(found) != 1:
        return ("ambiguous" if found else "no_shadow_match"), None
    return "time-only", found[0]


def normalized(row, fill, match):
    if match is None or match["reason"] == "end" or fill is None:
        return None
    value, live_in, live_out = fill
    direction = row["side"]
    sim_in, sim_out = match["entryPrice"], match["exitPrice"]
    live_price = direction * (live_out / live_in - 1)
    sim_price = direction * (sim_out / sim_in - 1)
    live_net = row["profit_abs"] / value
    sim_net = match["pnl"] / (sim_in * match["qty"])
    impact_in = direction * sim_out * (1 / live_in - 1 / sim_in)
    impact_out = direction * (live_out - sim_out) / live_in
    cash_difference = (live_net - live_price) - (sim_net - sim_price)
    if not math.isclose(live_net - sim_net, impact_in + impact_out + cash_difference, abs_tol=1e-12):
        raise ValueError("Entry and exit contributions do not reconcile")
    return {
        "shadow_net_bp": sim_net * BP, "demo_net_bp": live_net * BP,
        "demo_minus_shadow_bp": (live_net - sim_net) * BP,
        "entry_bp": impact_in * BP, "exit_bp": impact_out * BP,
        "cash_residual_bp": cash_difference * BP,
        "shadow_exit": match["reason"],
        "exit_delay_minutes": (row["close_ms"] - match["exit"]) / 60_000,
    }


def compare(registry, cohort, start, end):
    reg = ReadRegistry(registry)
    try:
        return _compare(reg, cohort, start, end)
    finally:
        reg.db.close()


def _compare(reg, cohort, start, end):
    actual = [r for r in perf.system_trades(reg, parse_dt(start))
              if r["sleeve_id"] in cohort and r["pair"] == cohort[r["sleeve_id"]]["pair"]
              and ms(r["close_date"]) is not None and ms(r["close_date"]) <= end]
    details = {r["trade_id"]: r["raw"] for r in reg.q("SELECT trade_id,raw FROM live_trades")}
    stops = {r["trade_id"]: r for r in DEMO["exit_execution"](reg, actual)["trades"]}
    postmortem = (reg.kv_get("postmortem") or {}).get("trades") or {}
    links = links_by_id(reg.kv_get(signal_audit.ENTRY_LINKS_KEY) or {}, reg.kv_get(signal_audit.LEDGER_KEY) or {})
    versions = [{"pair": v["pair"], "applied_ms": ms(v["applied"])}
                for v in reg.q("SELECT pair,applied FROM adaptive_versions WHERE applied IS NOT NULL")
                if ms(v["applied"]) is not None]
    claimed = defaultdict(list)
    proposals = []
    for row in actual:
        row.update(open_ms=ms(row["open_date"]), close_ms=ms(row["close_date"]),
                   side=-1 if row["is_short"] else 1)
        id_ = row["trade_id"]
        status, shadow = propose(row, cohort[row["sleeve_id"]], links[str(id_)], versions)
        if shadow is not None:
            claimed[row["sleeve_id"], shadow["entry"]].append(id_)
        proposals.append((row, status, shadow))
    output = []
    for row, status, shadow in proposals:
        id_ = row["trade_id"]
        if shadow is not None and len(claimed[row["sleeve_id"], shadow["entry"]]) != 1:
            status, shadow = "duplicate_shadow_claim", None
        fill = fill_values(details.get(id_) or {})
        entry_value = fill[0] if fill is not None else None
        stop = stops.get(id_)
        note = postmortem.get(str(id_)) or {}
        note = {k: note[k] for k in ("kind", "r_exit", "status") if k in note}
        output.append({
            "trade": id_, "recipe": row["sleeve_id"], "market": row["pair"].split("/")[0],
            "direction": row["side"], "closed_day_utc": row["close_date"][:10],
            "net_per_nominal_bp": row["profit_abs"] / entry_value * BP if entry_value is not None else None,
            "reason": row["exit_reason"], "negative": row["profit_abs"] < 0,
            "entry_pairing": status,
            "shadow_entry_ms": shadow["entry"] if shadow is not None else None,
            "price_comparison": normalized(row, fill, shadow),
            "stop_shortfall_bp": stop_price_diff(stop, entry_value),
            "exit_pieces": stop["pieces"] if stop else None,
            "exit_span_s": stop["seconds"] if stop else None,
            "stop_reference": stop["stop_source"] if stop else None,
            "archived_postmortem": note,
        })
    losses = sorted((row for row in actual if row["profit_abs"] < 0),
                    key=lambda row: (row["profit_abs"], row["trade_id"]))
    all_losses = -math.fsum(row["profit_abs"] for row in losses)
    top_loss = -math.fsum(row["profit_abs"] for row in losses[:5])
    stop_cost = math.fsum(max(0, row["beyond_stop_usd"] or 0) for row in stops.values())
    typed = {}
    for status in ("signal-linked", "time-only"):
        values = [row["price_comparison"] for row in output if row["entry_pairing"] == status
                  and row["price_comparison"] is not None]
        typed[status] = {"closed_comparisons": len(values),
                         "median_delta_bp": median(v["demo_minus_shadow_bp"] for v in values) if values else None}
    return {
        "trades": output, "match_counts": dict(Counter(row["entry_pairing"] for row in output)),
        "comparisons": typed, "loss_count": len(losses),
        "top_five_loss_ids": [row["trade_id"] for row in losses[:5]],
        "top_five_loss_share": top_loss / all_losses if all_losses else None,
        "stop_references": sum(row["stop_shortfall_bp"] is not None for row in output),
        "adverse_stop_shortfall_over_all_losses": stop_cost / all_losses if all_losses else None,
    }
