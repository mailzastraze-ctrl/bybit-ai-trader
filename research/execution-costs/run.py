"""Per-trade execution accounting from the read-only Demo registry and shadow archive."""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from aitrader.reconcile import _exit_fills

HAIRCUT = 0.0005
STOP = {
    "sl",
    "trail",
    "stop",
    "stoploss",
    "stop_loss",
    "stoploss_on_exchange",
    "trailing_stop_loss",
    "managed_stop",
    "exchange_stop_remainder",
}
GROUPS = ("stop", "signal", "time", "tp", "signal/time", "other")
COMPONENTS = (
    "gross_price",
    "funding",
    "commissions",
    "haircut",
    "net",
    "after_haircut",
    "unexplained",
)


def num(value):
    try:
        x = float(value)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError, OverflowError):
        return None


def price(value):
    x = num(value)
    return x if x is not None and x > 0 else None


def kind(reason, trigger=None):
    if trigger in {"signal", "time"} and reason == "signal/time":
        return trigger
    if reason in STOP:
        return "stop"
    if reason in {"take_profit", "tp", "roi"}:
        return "tp"
    if reason in {"time_exit", "timeout", "time"}:
        return "time"
    if reason in {"exit_signal", "signal"}:
        return "signal"
    return reason if reason == "signal/time" else "other"


def ref_bps(direction, actual, reference):
    if actual is None or reference is None:
        return None
    return 10_000 * direction * (reference - actual) / reference


def weighted(fills):
    if not fills or any(f["price"] is None for f in fills):
        return None
    return sum(f["qty"] * f["price"] for f in fills) / sum(f["qty"] for f in fills)


def close_orders(raw):
    try:
        orders = _exit_fills(raw)
    except (TypeError, ValueError, OverflowError):
        return [], []
    if any(price(order.get("filled")) is None for order in orders):
        return [], []
    fills = [
        {
            "qty": float(order["filled"]),
            "price": price(order.get("average")),
            "at_ms": num(order.get("order_filled_timestamp")),
        }
        for order in orders
    ]
    return orders, fills


def exit_reference(raw, orders, exit_kind):
    if exit_kind == "stop":
        stops = [o for o in orders if o.get("ft_order_side") == "stoploss"]
        for order in stops:
            for name in ("stop_price", "trigger_price", "triggerPrice"):
                if (value := price(order.get(name))) is not None:
                    return value, "exchange_stop_trigger"
        # The registry's final stop can change after the first leg of a split exit.
        if len(orders) == 1 and (value := price(raw.get("stop_loss_abs"))) is not None:
            return value, "stored_stop_at_close"
    elif exit_kind == "tp":
        for name in ("take_profit_abs", "take_profit_price", "target_price"):
            if (value := price(raw.get(name))) is not None:
                return value, "recorded_take_profit_target"
        if len(orders) == 1:
            order = orders[0]
            if (
                order.get("ft_order_tag") == "take_profit"
                and str(order.get("order_type") or order.get("type")).lower() == "limit"
                and (value := price(order.get("price"))) is not None
            ):
                return value, "posted_take_profit_limit"
    return None, None


def fees_quote(raw, quote, count):
    # Fee rate and amount are distinct. A split exit's last reported fee is not the trade total.
    if count != 1:
        return None
    amounts = []
    for side in ("open", "close"):
        value = num(raw.get(f"fee_{side}_cost"))
        currency = raw.get(f"fee_{side}_currency")
        if value is None or (value != 0 and currency != quote):
            return None
        amounts.append(value)
    return sum(amounts)


def breakdown(net, gross, funding, commissions, notional):
    haircut = notional * HAIRCUT if notional is not None else None
    residual = (
        net - gross - funding + commissions
        if None not in (net, gross, funding, commissions)
        else None
    )
    return {
        "net": net,
        "gross_price": gross,
        "funding": funding,
        "commissions": commissions,
        "haircut": haircut,
        "after_haircut": net - haircut if None not in (net, haircut) else None,
        "unexplained": residual,
    }


def demo_row(record):
    try:
        raw = json.loads(record["raw"] or "{}")
    except (TypeError, ValueError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    direction = -1 if record["is_short"] else 1
    reason = record["exit_reason"] or raw.get("exit_reason") or "unknown"
    exit_kind = kind(reason)
    orders, fills = close_orders(raw)
    qty = sum(fill["qty"] for fill in fills) or None
    source = "filled_exit_orders" if fills else None
    avg = weighted(fills)
    if avg is None and len(fills) == 1:
        avg = price(record["close_rate"])
        source = "registry_close_rate" if avg is not None else None
        fills[0]["price"] = avg
    if not fills:
        qty = price(raw.get("amount"))
        avg = price(record["close_rate"])
        source = "registry_without_order_details" if avg is not None else None
    entry = price(record["open_rate"])
    ref, ref_source = exit_reference(raw, orders, exit_kind)
    notional = qty * entry if qty is not None and entry is not None else None
    gross = direction * qty * (avg - entry) if None not in (qty, avg, entry) else None
    pair = record["pair"] or ""
    coin = pair.split("/")[0]
    quote = pair.partition("/")[2].split(":")[0]
    fees = fees_quote(raw, quote, len(fills))
    fund = num(raw.get("funding_fees"))
    net = num(record["profit_abs"])
    tail = weighted(fills[1:]) if len(fills) > 1 else None
    start, end = (fills[0]["at_ms"], fills[-1]["at_ms"]) if fills else (None, None)
    sleeve = record["sleeve_id"] or ""
    return {
        "id": record["trade_id"],
        "recipe": sleeve,
        "pair": pair,
        "coin": coin,
        "direction": direction,
        "open": record["open_date"],
        "close": record["close_date"],
        "reason": reason,
        "exit_type": exit_kind,
        "class": "manual" if sleeve.startswith("manual-") else "recorded",
        "entry_price": entry,
        "exit_price": avg,
        "exit_price_source": source,
        "reference_price": ref,
        "reference_source": ref_source,
        "worse_bps": ref_bps(direction, avg, ref),
        "qty": qty,
        "entry_notional": notional,
        "fill_count": len(fills) or None,
        "fills": fills,
        "split": len(fills) > 1 if fills else None,
        "last_fill_price": fills[-1]["price"] if fills else None,
        "remainder_vwap": tail,
        "remainder_worse_bps": ref_bps(direction, tail, ref),
        "fill_span_s": (end - start) / 1000 if None not in (start, end) else None,
        **breakdown(net, gross, fund, fees, notional),
    }


def read_demo(db):
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro") as conn:
        conn.row_factory = sqlite3.Row
        sql = """SELECT trade_id, sleeve_id, pair, is_short, open_date, close_date, open_rate,
                        close_rate, profit_abs, exit_reason, raw
                 FROM live_trades WHERE close_date IS NOT NULL AND close_date != ''
                 ORDER BY close_date, trade_id"""
        return [demo_row(row) for row in conn.execute(sql)]


def shadow_rows(state):
    for row in state["strategies"]:
        record = (row.get("last_good") or {}) if row.get("error") else row
        for i, t in enumerate(record.get("trade_history", [])):
            if t.get("reason") == "end":
                continue
            details = t.get("exit_details") or {}
            exit_kind = kind(t.get("reason"), details.get("trigger"))
            direction = t["dir"]
            entry, avg, qty = (price(t.get(key)) for key in ("entryPrice", "exitPrice", "qty"))
            notional = entry * qty if None not in (entry, qty) else None
            ref = price(details.get("reference"))
            fee_in, fee_out = num(t.get("entryFee")), num(t.get("exitFee"))
            fees = fee_in + fee_out if None not in (fee_in, fee_out) else None
            yield {
                "id": [row["id"], row["pair"], row["group"], row["rank"], i],
                "recipe": row["id"],
                "pair": row["pair"],
                "coin": row["pair"].split("/")[0],
                "direction": direction,
                "class": "delisted"
                if row.get("terminal")
                else "retained"
                if row.get("error")
                else "current",
                "open_ms": t.get("entry"),
                "close_ms": t.get("exit"),
                "reason": t.get("reason"),
                "exit_type": exit_kind,
                "entry_price": entry,
                "exit_price": avg,
                "exit_price_source": "shadow_simulation",
                "reference_price": ref,
                "reference_source": "shadow_" + exit_kind if ref else None,
                "worse_bps": ref_bps(direction, avg, ref),
                "qty": qty,
                "entry_notional": notional,
                "fill_count": 1,
                "split": False,
                "last_fill_price": avg,
                "remainder_vwap": None,
                "remainder_worse_bps": None,
                "fill_span_s": 0,
                **breakdown(
                    num(t.get("pnl")), num(t.get("gross")), num(t.get("funding")), fees, notional
                ),
            }


def summarize(rows):
    result = {"n": len(rows)}
    splits = [r["split"] for r in rows if r["split"] is not None]
    bps = [r["worse_bps"] for r in rows if r["worse_bps"] is not None]
    rest = [r["remainder_vwap"] for r in rows if r["remainder_vwap"] is not None]
    result.update(
        split=sum(splits),
        fill_known=len(splits),
        ref_known=len(bps),
        worse_bps_mean=sum(bps) / len(bps) if bps else None,
        worse=sum(x > 1e-8 for x in bps),
        better=sum(x < -1e-8 for x in bps),
        rest_priced=len(rest),
    )
    for field in COMPONENTS:
        known = [r[field] for r in rows if r[field] is not None]
        result[field] = {"n": len(known), "sum": sum(known) if known else None}
    return result


def group_rows(rows):
    by_coin, by_kind = defaultdict(list), defaultdict(list)
    for row in rows:
        by_coin[row["coin"], row["exit_type"]].append(row)
        by_kind[row["exit_type"]].append(row)
    return {
        "all": summarize(rows),
        "by_exit": [{"exit": k, **summarize(by_kind[k])} for k in GROUPS],
        "by_coin_exit": [
            {"coin": c, "exit": k, **summarize(rs)} for (c, k), rs in sorted(by_coin.items())
        ],
    }


def number(x):
    return "—" if x is None else f"{x:.2f}"


def table(rows, coin):
    columns = ("Монета | " if coin else "") + (
        "Выход | Закрыто | Отклонение, среднее б.п. | Хуже / лучше | Частичных / известно | Цена остатка, n | "
        "Движение | Funding | Комиссии | Haircut | Чистый | После haircut | Остаток сверки"
    )
    yield "| " + columns + " |"
    yield "|" + "---:|" * len(columns.split(" | "))
    for row in rows:
        key = [row["coin"], row["exit"]] if coin else [row["exit"]]
        cells = key + [
            row["n"],
            f"{number(row['worse_bps_mean'])} ({row['ref_known']})",
            f"{row['worse']} / {row['better']}",
            f"{row['split']} / {row['fill_known']}",
            row["rest_priced"],
        ]
        cells += [f"{number(row[key]['sum'])} ({row[key]['n']})" for key in COMPONENTS]
        yield "| " + " | ".join(map(str, cells)) + " |"


def export(out, demo, shadow, demo_end, shadow_end):
    totals = {"demo": group_rows(demo), "shadow": group_rows(shadow)}
    out.mkdir(parents=True, exist_ok=True)

    def write(name, data):
        target = out / name
        tmp = target.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
        )
        tmp.replace(target)

    write("demo.json", {"through": demo_end, "trades": demo})
    write("shadow.json", {"through": shadow_end, "trades": shadow})
    write(
        "summary.json",
        {"demo_through": demo_end, "shadow_through": shadow_end, "haircut_rate": HAIRCUT, **totals},
    )
    lines = [
        "# Исполнение и издержки закрытых сделок",
        "",
        f"Демо до {demo_end or '—'}, тень до {shadow_end or '—'}. Haircut 5 б.п. входного номинала.",
        "Круглые скобки содержат количество измеренных сделок. Плюс в б.п. означает исполнение хуже ориентира.",
        "Суммы в расчётной валюте соответствующего линейного контракта. Источники и покрытие полей описаны в [методике](README.md).",
    ]
    for source, title in (("demo", "Демо"), ("shadow", "Тень")):
        if source == "demo" and demo_end is None:
            lines += ["", "## Демо", "", "Срез реестра ещё не приложен."]
            continue
        group = totals[source]
        lines += [
            "",
            f"## {title}",
            "",
            f"Закрыто {group['all']['n']}.",
            "",
            *table(group["by_exit"], False),
            "",
            "### По монетам и выходам",
            "",
            *table(group["by_coin_exit"], True),
        ]
    (out / "RESULT.md").write_text("\n".join(lines) + "\n")
    return {k: v["all"] for k, v in totals.items()}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--registry", type=Path)
    p.add_argument("--demo-json", type=Path, help="Reuse an exported Demo snapshot")
    p.add_argument("--shadow", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.registry and args.demo_json:
        p.error("choose one Demo source")
    if args.registry:
        demo = read_demo(args.registry)
        demo_end = datetime.now(timezone.utc).isoformat()
    elif args.demo_json:
        data = json.loads(args.demo_json.read_text())
        demo, demo_end = data["trades"], data["through"]
    else:
        demo, demo_end = [], None
    state = json.loads(args.shadow.read_text())
    output = export(args.out, demo, list(shadow_rows(state)), demo_end, state["end"])
    print(json.dumps(output, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
