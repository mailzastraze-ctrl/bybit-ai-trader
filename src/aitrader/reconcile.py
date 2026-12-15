"""Positions changed outside the bot (owner, 30.11.2026: «я вручную закрыл 4 позиции по стратегии 1060 …
моё ручное действие должно отличаться системой, не учитываться в статистику»).

Freqtrade only knows the orders it placed itself. A position closed by hand on Bybit stays an open
trade in the bot: the coin stays busy (one position per coin), the TradFi count stays full, the
exchange stop can stay on the book, and the trade would later close at a price no strategy chose –
and be counted as that strategy's result.

* The bot (`ftbase.PortfolioBase.bot_loop_start`) re-reads its wallet from the exchange every few
  minutes and writes the positions it sees to `positions.json` next to the manifest.
* Every manager cycle (`run`): an open trade – filled, no order working, its last fill well before the
  snapshot – whose position is gone or smaller on two snapshots in a row was changed outside the bot.
  The manager asks Freqtrade to reload it from the exchange (`POST /trades/{id}/reload`, Freqtrade's
  own recovery): it finds the order the bot did not place, closes the trade at that order's price
  (exit reason `sold_on_exchange`) and cancels the trade's exchange stop. The coin and its place in
  the limits are free again at once.
* `learner.sync_trades` stores such a trade as `manual-<strategy>` (`is_manual`): no strategy, desk,
  system, readiness or learning figure counts it. The control room lists them apart (`perf.manual`).
  So does a trade closed through the bot by hand (`force_exit`: Freqtrade UI, Telegram, API).
* A position bigger than the bot's trade (another project on the same key, or an add by hand) is
  only reported – nothing is closed or changed for it.
* `sold_on_exchange` is also how Freqtrade books Bybit's own pieces of the bot's exit: Bybit fills one
  market order only up to the coin's largest market order (MNT 50 000, OG 4 900), so a bigger stop or
  market exit is filled in pieces and the last pieces reach Freqtrade as orders it did not place
  (trades 94 OG of 11.12 and 96 MNT of 12.12 – their strategies' exchange stops, −712 $ and −2 180 $,
  were booked as closed by hand and left out of every figure). `exchange_split_exit` tells them apart:
  two or more exit fills within `SPLIT_WINDOW_S`, at least one of them the bot's own order (its exchange
  stop or a tagged exit), and the manager never saw the position change outside the bot. Such a trade is
  its strategy's, booked with the bot's own exit reason; `learner` re-books one stored as manual."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from aitrader.util import iso, parse_dt, read_json, utcnow

log = logging.getLogger(__name__)

MANUAL_PREFIX = "manual-"
# exit reasons that are never a strategy's decision: an order the bot did not place, a close by hand
MANUAL_EXITS = ("sold_on_exchange", "force_exit")
SNAPSHOT_FILE = "positions.json"
SNAPSHOT_EVERY_S = 300        # the bot re-reads positions from Bybit this often
SNAPSHOT_MAX_AGE_S = 900      # an older snapshot is not trusted
AFTER_FILL_S = 120            # the snapshot must be taken this long after the trade's last fill
CONFIRM = 2                   # snapshots in a row that must show the same change
GONE, SMALLER, BIGGER = 0.02, 0.98, 1.02  # held / trade amount
MAX_RELOADS = 3
RELOAD_GAP_S = 600
SPLIT_WINDOW_S = 120          # Bybit's pieces of one exit fill within seconds of each other


def strategy_of(sleeve_id: str | None) -> str:
    """The strategy behind a stored trade (`manual-<id>` → `<id>`)."""
    s = str(sleeve_id or "")
    return s[len(MANUAL_PREFIX):] if s.startswith(MANUAL_PREFIX) else s


def _exit_fills(trade: dict) -> list[dict]:
    """The trade's filled exit orders (its exchange stops included), oldest fill first."""
    entry_side = "sell" if trade.get("is_short") else "buy"
    out = []
    for o in trade.get("orders") or []:
        if not isinstance(o, dict):
            continue
        is_entry = o.get("ft_is_entry")
        if is_entry is None:
            is_entry = o.get("ft_order_side") == entry_side
        if is_entry or float(o.get("filled") or 0) <= 0 or not o.get("order_filled_timestamp"):
            continue
        out.append(o)
    return sorted(out, key=lambda o: float(o["order_filled_timestamp"]))


def _bots_own(order: dict) -> bool:
    """An order the bot placed itself: its exchange stop, or an exit it tagged with its reason.
    An order Freqtrade found on the exchange (`sold_on_exchange`) has neither."""
    return order.get("ft_order_side") == "stoploss" or bool(order.get("ft_order_tag"))


def exchange_split_exit(trade: dict, manual_closes: dict | None = None) -> bool:
    """A `sold_on_exchange` close made of Bybit's pieces of the bot's own exit, not a close by hand."""
    if str(trade.get("exit_reason") or "") != "sold_on_exchange":
        return False
    if str(trade.get("trade_id")) in (manual_closes or {}):
        return False  # the manager saw the position change outside the bot: a person's close
    fills = _exit_fills(trade)
    if len(fills) < 2 or not any(_bots_own(o) for o in fills):
        return False
    span_ms = float(fills[-1]["order_filled_timestamp"]) - float(fills[0]["order_filled_timestamp"])
    return span_ms <= SPLIT_WINDOW_S * 1000


def split_exit_reason(trade: dict) -> str:
    """The bot's own reason for an exit Bybit filled in pieces: its exchange stop, or the exit's tag."""
    own = [o for o in _exit_fills(trade) if _bots_own(o)]
    if not own or own[0].get("ft_order_side") == "stoploss":
        return "stoploss_on_exchange"
    return str(own[0].get("ft_order_tag"))


def _num(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def full_profit_abs(trade: dict) -> float | None:
    """The whole trade's profit. Freqtrade books `profit_abs` (close_profit_abs) of a trade closed in two or more exit
    fills as the LAST fill's profit; the whole trade's is `realized_profit`, and `profit_ratio` is already the whole
    trade's (trade 96: −372.56 stored, −2 179.99 real, ratio −0.3689 × stake 5 909). Picks the figure that agrees with
    ratio × stake; with one exit fill nothing changes."""
    pa = _num(trade.get("profit_abs"))
    if len(_exit_fills(trade)) < 2:
        return pa
    rp = _num(trade.get("realized_profit"))
    ratio, stake = _num(trade.get("profit_ratio")), _num(trade.get("stake_amount"))
    ref = ratio * stake if ratio is not None and stake else None
    if rp is not None and (ref is None or pa is None or abs(rp - ref) <= abs(pa - ref)):
        return rp
    if ref is not None and (pa is None or abs(pa - ref) > max(1.0, 0.05 * abs(ref))):
        return round(ref, 2)  # no realized_profit in the record: the whole trade from its ratio
    return pa


def is_manual(trade: dict, manual_closes: dict | None = None) -> bool:
    """A closed trade that a person (not its strategy) ended or changed."""
    if str(trade.get("exit_reason") or "") in MANUAL_EXITS and not exchange_split_exit(trade, manual_closes):
        return True
    rec = (manual_closes or {}).get(str(trade.get("trade_id")))
    return bool(rec and rec.get("partial"))


def snapshot_path(state_dir: Path) -> Path:
    return Path(state_dir) / SNAPSHOT_FILE


def make_snapshot(positions: dict, now: datetime | None = None) -> dict:
    """What the bot writes: `positions` = Freqtrade's `wallets.get_all_positions()` (symbol → wallet)."""
    out = {}
    for sym, p in (positions or {}).items():
        size = float(getattr(p, "position", 0) or 0)
        if size > 0:
            out[sym] = {"side": getattr(p, "side", None), "size": size}
    return {"ts": iso(now or utcnow()), "positions": out}


def read_snapshot(path: Path) -> dict | None:
    d = read_json(Path(path))
    return d if isinstance(d, dict) and parse_dt(d.get("ts")) and isinstance(d.get("positions"), dict) else None


def _last_fill(t: dict) -> datetime | None:
    ts = [o.get("order_filled_timestamp") for o in t.get("orders") or [] if isinstance(o, dict)]
    ts = [x for x in ts if x]
    if ts:
        return datetime.fromtimestamp(max(ts) / 1000, tz=UTC)
    return parse_dt(t.get("open_fill_date")) or parse_dt(t.get("open_date"))


def compare(open_trades: list[dict], snap: dict) -> dict[str, dict]:
    """Open trades whose position on the exchange differs from the bot's record, by trade id."""
    st = parse_dt(snap.get("ts"))
    pos = snap.get("positions") or {}
    out: dict[str, dict] = {}
    for t in open_trades or []:
        tag = str(t.get("enter_tag") or "")
        amount = float(t.get("amount") or 0)
        if tag.startswith("exec-test") or amount <= 0 or t.get("has_open_orders"):
            continue  # an execution test, an entry still working, an exit being placed
        lf = _last_fill(t)
        if st is None or lf is None or (st - lf).total_seconds() < AFTER_FILL_S:
            continue  # the snapshot may predate the fill
        side = "short" if t.get("is_short") else "long"
        p = pos.get(t.get("pair")) or {}
        held = float(p.get("size") or 0) if p.get("side") == side else 0.0
        r = held / amount
        kind = "gone" if r < GONE else "smaller" if r < SMALLER else "bigger" if r > BIGGER else None
        if kind:
            out[str(t.get("trade_id"))] = {"kind": kind, "pair": t.get("pair"), "side": side, "amount": amount,
                                           "held": round(held, 8), "strategy": tag}
    return out


def _coin(pair: str | None) -> str:
    return str(pair or "?").split("/")[0]


def run(reg, ft, path: Path, open_trades: list[dict], now: datetime | None = None) -> dict:
    """One check. kv `reconcile` = the last result (control room, HEALTH); kv `manual_closes` = every
    trade changed outside the bot, by trade id, with what the reload found."""
    now = now or utcnow()
    snap = read_snapshot(path)
    prev = reg.kv_get("reconcile") or {}
    manual = reg.kv_get("manual_closes") or {}
    out: dict = {"ts": iso(now), "snapshot": snap.get("ts") if snap else None, "checked": len(open_trades or []),
                 "pending": {}, "unresolved": [], "bigger": [], "acted": []}
    age = (now - parse_dt(snap["ts"])).total_seconds() if snap else None
    if snap is None or age is None or age > SNAPSHOT_MAX_AGE_S:
        out["stale"] = True
        reg.kv_set("reconcile", out)
        return out
    seen_before = prev.get("pending") or {}
    for tid, m in compare(open_trades, snap).items():
        p = dict(seen_before.get(tid) or {})
        snaps = list(p.get("snaps") or []) if p.get("kind") == m["kind"] else []
        if snap["ts"] not in snaps:
            snaps = (snaps + [snap["ts"]])[-CONFIRM:]
        out["pending"][tid] = {**m, "snaps": snaps, "since": p.get("since") or iso(now)}
    for tid, m in out["pending"].items():
        if m["kind"] == "bigger":
            out["bigger"].append(f"{_coin(m['pair'])} {m['side']} {m['held']}/{m['amount']}")
            continue
        if len(m["snaps"]) < CONFIRM:
            continue
        rec = manual.get(tid) or {"pair": m["pair"], "side": m["side"], "strategy": m["strategy"], "kind": m["kind"],
                                  "amount": m["amount"], "held": m["held"], "detected": iso(now), "reloads": 0}
        last = parse_dt(rec.get("last_reload"))
        if rec.get("reloads", 0) >= MAX_RELOADS:
            out["unresolved"].append(f"{_coin(m['pair'])} (trade {tid})")
            manual[tid] = rec
            continue
        if last is not None and (now - last).total_seconds() < RELOAD_GAP_S:
            continue
        first = not rec.get("reloads")
        rec["reloads"] = int(rec.get("reloads") or 0) + 1
        rec["last_reload"] = iso(now)
        try:
            res = ft.reload_trade(int(tid)) or {}
        except Exception as e:  # noqa: BLE001 – tried again after RELOAD_GAP_S
            rec["error"] = str(e)[:300]
            log.warning("reconcile: reload of trade %s (%s) failed: %s", tid, m["pair"], e)
            res = {}
        if res:
            rec.pop("error", None)
            if not res.get("is_open", True):
                rec.update(closed=True, exit_reason=res.get("exit_reason"), close_rate=res.get("close_rate"),
                           close_date=res.get("close_date"), profit_abs=res.get("profit_abs"))
            elif float(res.get("amount") or m["amount"]) < m["amount"] * SMALLER:
                rec.update(partial=True, amount_after=res.get("amount"))
        manual[tid] = rec
        out["acted"].append(tid)
        what = {"gone": "closed", "smaller": "reduced"}[m["kind"]]
        result = (f"Freqtrade closed it at {rec.get('close_rate')} ({rec.get('exit_reason')})" if rec.get("closed")
                  else "the part closed by hand is booked" if rec.get("partial") else "nothing found yet, will retry")
        if first or rec.get("closed") or rec.get("partial"):
            reg.event("reconcile", f"{_coin(m['pair'])} {m['side']} (trade {tid}, {m['strategy']}): position {what} "
                      f"on Bybit outside the bot – reloaded from the exchange, {result}; not counted in any statistics",
                      "warning", data={"trade_id": tid, **rec})
        log.warning("RECONCILE trade %s %s %s: position %s outside the bot (held %s of %s) – %s",
                    tid, m["pair"], m["side"], what, m["held"], m["amount"], result)
    open_ids = {str(t.get("trade_id")) for t in open_trades or []}
    for tid, rec in manual.items():
        if tid not in open_ids and not rec.get("resolved"):
            rec["resolved"] = iso(now)
    reg.kv_set("manual_closes", manual)
    reg.kv_set("reconcile", out)
    return out


def flags(reg, now: datetime | None = None) -> list[str]:
    """Red flags for the HEALTH line: a check that stopped, a trade the reload could not settle."""
    now = now or utcnow()
    r = reg.kv_get("reconcile") or {}
    out = []
    ts = parse_dt(r.get("ts"))
    if ts is not None and (now - ts) < timedelta(minutes=30):
        if r.get("stale"):
            out.append("positions snapshot stale")
        if r.get("unresolved"):
            out.append("closed outside the bot, still open: " + ", ".join(r["unresolved"]))
        if r.get("bigger"):
            out.append("position bigger than the bot's trade: " + ", ".join(r["bigger"]))
    return out


def summary_part(reg) -> str:
    """`outside=[…]` for the HEALTH line."""
    r = reg.kv_get("reconcile") or {}
    m = reg.kv_get("manual_closes") or {}
    pend = [v for v in (r.get("pending") or {}).values() if v.get("kind") != "bigger"]
    return f"outside=[manual {len(m)}, pending {len(pend)}{', stale' if r.get('stale') else ''}]"
