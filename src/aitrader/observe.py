"""Observation only – nothing here changes what the bot trades.

1. Signal journal. The bot appends one line per new entry signal of a strategy and per entry
   decision (`signals.jsonl` next to the manifest). Here it is summarised per strategy: how
   many signals, how many became positions, and why the others did not (coin held by another
   strategy, two signals on one candle, portfolio limits, pause). A backtest assumes every
   signal is traded; this shows how far the live book is from that.
2. Exposure. Open positions weighted by risk at their stops and by the correlation of the
   coins: ten shorts on coins that move together are about one bet, not ten.
"""

from __future__ import annotations

import json
import logging
import math
import os
from datetime import timedelta
from pathlib import Path

from aitrader import atlaswatch, reconcile, signal_audit
from aitrader import desks as D
from aitrader.util import iso, parse_dt, utcnow

log = logging.getLogger(__name__)

# why a signal did not become a position (journal codes → owner-facing Russian)
MISSED_RU = {
    "pair_busy": "монета занята другой стратегией",
    "same_candle": "два сигнала на одной свече",
    "paused": "пауза / дневной стоп",
    "side_count": "лимит позиций в одну сторону",
    "explore_count": "лимит позиций разведки",
    "open_risk": "лимит общего риска",
    "side_risk": "лимит риска на сторону",
    "explore_risk": "лимит риска разведки",
    "inactive_pair": "стратегия больше не допущена к входу",
    "market_qty_cap": "лимит одной рыночной заявки Bybit",
    "demo_risk_budget": "лимит рисков демо и корреляции",
    "not_entered": "не вошёл (лимит бота, размер, заявка)",
}
REJECTS = {"paused", "side_count", "explore_count", "open_risk", "side_risk", "explore_risk", "inactive_pair", "market_qty_cap", "demo_risk_budget"}


# ---------------------------------------------------------------------- signal journal
def read_journal(path: Path, since=None) -> list[dict]:
    if not path.exists():
        return []
    out = []
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not isinstance(r, dict) or "s" not in r:
                continue
            if since is not None:
                t = parse_dt(r.get("ts"))
                if t is None or t < since:
                    continue
            out.append(r)
    return out


def summarize_signals(path: Path, days: int = 7, now=None, window_min: int = 30) -> dict:
    """Per strategy and in total: signals, executed, missed by reason (last `days` days).
    Each new signal gets one outcome: executed if the bot accepted it within `window_min`
    minutes, else the last refusal, else 'not entered'. An accepted entry without a new signal
    (a signal state that lasted until the coin was free) counts as a signal that was executed."""
    now = now or utcnow()
    rows = read_journal(path, now - timedelta(days=days))
    sigs, seen = [], set()
    for r in rows:
        if r.get("k") != "sig":
            continue
        key = (r["s"], r.get("p"), r.get("d"), r.get("c"))  # a restart may re-log a candle
        if key not in seen:
            seen.add(key)
            sigs.append(r)
    cfm: dict[tuple, list[tuple]] = {}
    for r in rows:
        if r.get("k") == "cfm" and parse_dt(r.get("ts")):
            cfm.setdefault((r["s"], r.get("p"), r.get("d")), []).append((parse_dt(r["ts"]), r.get("o")))
    per: dict[str, dict] = {}
    used: set[tuple] = set()

    def bucket(sid: str) -> dict:
        return per.setdefault(sid, {"signals": 0, "executed": 0, "missed": {}})

    for r in sigs:
        b = bucket(r["s"])
        b["signals"] += 1
        o = r.get("o") or "emitted"
        if o == "emitted":
            t0 = parse_dt(r.get("ts"))
            hits = [(t, x) for t, x in cfm.get((r["s"], r.get("p"), r.get("d")), [])
                    if t0 and t0 - timedelta(minutes=1) <= t <= t0 + timedelta(minutes=window_min)]
            used.update((r["s"], r.get("p"), r.get("d"), t) for t, _ in hits)
            outs = [x for _, x in sorted(hits)]
            o = "executed" if "accepted" in outs else next((x for x in reversed(outs) if x in REJECTS), "not_entered")
        if o == "executed":
            b["executed"] += 1
        else:
            b["missed"][o] = b["missed"].get(o, 0) + 1
    for (sid, p, d), evs in cfm.items():  # entries the bot made on a lasting signal state
        for t, x in evs:
            if x == "accepted" and (sid, p, d, t) not in used:
                b = bucket(sid)
                b["signals"] += 1
                b["executed"] += 1
    total = {"signals": 0, "executed": 0, "missed": {}}
    for b in per.values():
        total["signals"] += b["signals"]
        total["executed"] += b["executed"]
        for k, v in b["missed"].items():
            total["missed"][k] = total["missed"].get(k, 0) + v
    first = min((r.get("ts") for r in rows if r.get("ts")), default=None)
    return {"ts": iso(now), "days": days, "since": first, "total": total, "per_sleeve": per}


def trim_journal(path: Path, keep_days: int = 30, now=None) -> int:
    """Keep the last `keep_days` days (atomic rewrite); returns the number of lines kept."""
    if not path.exists():
        return 0
    rows = read_journal(path, (now or utcnow()) - timedelta(days=keep_days))
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows), encoding="utf-8")
    os.replace(tmp, path)
    return len(rows)


# ---------------------------------------------------------------------- exposure
def _risk(t: dict) -> float:
    """Money at risk to the stop (≥ 0)."""
    try:
        o, sl, stake = float(t.get("open_rate") or 0), float(t.get("stop_loss_abs") or 0), float(t.get("stake_amount") or 0)
    except (TypeError, ValueError):
        return 0.0
    if o <= 0 or sl <= 0 or stake <= 0:
        return 0.0
    frac = (sl - o) / o if t.get("is_short") else (o - sl) / o
    return max(frac, 0.0) * stake * float(t.get("leverage") or 1)


def _corr(a: list[float], b: list[float]) -> float | None:
    n = min(len(a), len(b))
    if n < 24:
        return None
    a, b = a[-n:], b[-n:]
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va <= 0 or vb <= 0:
        return None
    return sum((x - ma) * (y - mb) for x, y in zip(a, b, strict=True)) / math.sqrt(va * vb)


def returns(closes: list[float]) -> list[float]:
    return [math.log(b / a) for a, b in zip(closes, closes[1:], strict=False) if a > 0 and b > 0]


def exposure(open_trades: list[dict], rets: dict[str, list[float]], equity: float | None = None) -> dict:
    """Effective number of independent bets = (Σ|risk|)² / (sᵀ C s), s = risk signed by side,
    C = correlation of the coins' hourly returns (unknown pairs: 0.6, a typical crypto level).
    n equal same-side positions with correlation ρ give n / (1 + (n−1)ρ); capped at n."""
    pos = [(t.get("pair"), -1.0 if t.get("is_short") else 1.0, _risk(t)) for t in open_trades or []]
    pos = [p for p in pos if p[0] and p[2] > 0]
    n = len(pos)
    long_r = sum(r for _, s, r in pos if s > 0)
    short_r = sum(r for _, s, r in pos if s < 0)
    out = {"positions": n, "long": sum(1 for p in pos if p[1] > 0), "short": sum(1 for p in pos if p[1] < 0),
           "risk_long": round(long_r, 2), "risk_short": round(short_r, 2), "eff_bets": None, "avg_corr": None,
           "one_side_share": round(max(long_r, short_r) / (long_r + short_r), 3) if long_r + short_r > 0 else None}
    if equity:
        out["risk_pct"] = round(100 * (long_r + short_r) / equity, 2)
    if not n:
        return out
    cache: dict[tuple, float] = {}
    pairs_c = []

    def c(a: str, b: str) -> float:
        if a == b:
            return 1.0
        k = tuple(sorted((a, b)))
        if k not in cache:
            v = _corr(rets.get(a) or [], rets.get(b) or [])
            cache[k] = 0.6 if v is None else v
            if v is not None:
                pairs_c.append(v)
        return cache[k]

    var = 0.0
    for pa, sa, ra in pos:
        for pb, sb, rb in pos:
            var += sa * ra * sb * rb * c(pa, pb)
    gross = sum(r for *_, r in pos)
    eff = n if var <= 1e-12 else min(float(n), gross * gross / var)
    out["eff_bets"] = round(eff, 2)
    if pairs_c:
        out["avg_corr"] = round(sum(pairs_c) / len(pairs_c), 2)
    return out


def hourly_returns(ft, pairs: list[str], limit: int = 1000) -> dict[str, list[float]]:
    """Hourly log returns of each coin from the bot's own 15m candles (local API, no egress)."""
    out = {}
    for p in sorted(set(pairs)):
        try:
            d = ft.pair_candles(p, "15m", limit) or {}
            cols = d.get("columns") or []
            i = cols.index("close")
            closes = [float(r[i]) for r in d.get("data") or [] if r[i] is not None]
        except Exception:  # noqa: BLE001 – a coin without candles just gets the default correlation
            continue
        out[p] = returns(closes[::4])  # every 4th 15m close = hourly
    return out


def journal_path(state_dir: Path) -> Path:
    return state_dir / "signals.jsonl"

# ---------------------------------------------------------------------- post-mortem ("работа над ошибками")
STOP_EXITS = ("managed_stop", "stoploss_on_exchange", "stop_loss", "stoploss", "trailing_stop_loss", "liquidation")
PM_KEEP_DAYS = 30   # results kept
PM_WINDOW_DAYS = 10  # the bot keeps ~10 days of 15m candles: a trade is judged on what followed within it


def _f(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def judge_exit(trade: dict, params: dict, candles: list[list], now=None) -> dict | None:
    """What happened after one closed trade, in R (its initial risk):
    - stop: the planned stop. 'reversed' if price then reached the target (or +1 R without
      one) before going another 0.5 R against – a wider stop would have won; 'confirmed' if it
      went the 0.5 R against first.
    - protective / rule (stop moved to break-even/profit, exit signal, time exit, locks): the
      trade is replayed with its original stop and target – `hold_r` – and the money the early
      exit saved (> 0) or cost (< 0): `saved_usd` = (exit − hold) × risk.
    - take_profit: how much further price went in the next 3 days (`further_r`).
    Candles: [[ts_ms, open, high, low, close], ...]; 'open' while neither level has been hit."""
    raw = trade.get("raw") if isinstance(trade.get("raw"), dict) else {}
    o, isl = _f(trade.get("open_rate")), _f(raw.get("initial_stop_loss_abs"))
    c, amt = _f(trade.get("close_rate")), _f(raw.get("amount"))
    closed = parse_dt(trade.get("close_date"))
    if not o or not isl or not c or not closed or abs(o - isl) <= 0:
        return None
    short = bool(trade.get("is_short"))
    sgn = -1.0 if short else 1.0
    risk = abs(o - isl)
    r_exit = sgn * (c - o) / risk
    reason = str(trade.get("exit_reason") or "")
    p = params or {}
    rr = _f(p.get("tp_rr")) or 2.0
    if int(p.get("exit_mode") or 0) == 1:
        rr = _f(p.get("lab_tp")) or 0.0  # Strategy Lab: no target when 0
    tp = o + sgn * rr * risk if rr > 0 else None
    if reason == "take_profit":
        kind = "take_profit"
    elif reason in STOP_EXITS and r_exit <= -0.8:
        kind = "stop"
    elif reason in STOP_EXITS:
        kind = "protective"  # the stop had been moved (break-even, profit lock, trail, market shock)
    else:
        kind = "rule"        # exit signal, time exit, event/profit locks
    out = {"trade_id": trade.get("trade_id"), "sleeve": trade.get("sleeve_id"), "pair": trade.get("pair"),
           "kind": kind, "reason": reason, "r_exit": round(r_exit, 2), "close_date": trade.get("close_date"),
           "status": "open"}
    usd_per_r = risk * amt if amt else None
    if kind == "stop" and r_exit < -1.05 and usd_per_r:  # filled beyond the stop (gap, market stop, restart)
        out["slip_usd"] = round((-1.0 - r_exit) * usd_per_r, 2)
    t0 = closed.timestamp() * 1000
    after = [x for x in candles or [] if _f(x[0]) is not None and float(x[0]) > t0]
    if not after:
        return out
    if kind == "take_profit":
        horizon = t0 + 3 * 86400e3
        best = max((sgn * ((x[3] if short else x[2]) - o) / risk for x in after if float(x[0]) <= horizon), default=None)
        if best is not None:
            out["further_r"] = round(max(best - r_exit, 0.0), 2)
            out["status"] = "done" if after[-1][0] >= horizon else "open"
        return out
    if kind == "stop":
        target = tp if tp is not None else o + sgn * risk
        worse = isl + sgn * -0.5 * risk  # another half R against
        for x in after:
            hi, lo = float(x[2]), float(x[3])
            hit_worse = hi >= worse if short else lo <= worse
            hit_target = lo <= target if short else hi >= target
            if hit_worse:  # conservative: a candle touching both counts as the stop being right
                out["status"] = "confirmed"
                return out
            if hit_target:
                out["status"] = "reversed"
                return out
        return out
    # protective / rule: replay with the original stop and target
    hold = None
    for x in after:
        hi, lo = float(x[2]), float(x[3])
        if (hi >= isl) if short else (lo <= isl):
            hold = -1.0
            break
        if tp is not None and ((lo <= tp) if short else (hi >= tp)):
            hold = rr
            break
    if hold is None:
        last = float(after[-1][4])
        out["hold_r_now"] = round(sgn * (last - o) / risk, 2)
        return out
    out["status"] = "done"
    out["hold_r"] = round(hold, 2)
    if usd_per_r:
        out["saved_usd"] = round((r_exit - hold) * usd_per_r, 2)
    return out


def summarize_postmortem(results: list[dict]) -> dict:
    """Totals over the kept results: is the early-exit logic paying for itself, are stops too
    tight, is the target too close? Small numbers are anecdotes – the learner needs ≥ 30."""
    s = {"stop": {"n": 0, "reversed": 0, "confirmed": 0, "open": 0, "slipped": 0, "slip_usd": 0.0},
         "protective": {"n": 0, "done": 0, "saved_usd": 0.0, "better": 0, "worse": 0, "open": 0},
         "rule": {"n": 0, "done": 0, "saved_usd": 0.0, "better": 0, "worse": 0, "open": 0},
         "take_profit": {"n": 0, "done": 0, "further_r_sum": 0.0}}
    for r in results:
        k = r.get("kind")
        if k not in s:
            continue
        b = s[k]
        b["n"] += 1
        st = r.get("status")
        if k == "stop":
            b[st if st in ("reversed", "confirmed") else "open"] += 1
            if r.get("slip_usd"):
                b["slipped"] += 1
                b["slip_usd"] = round(b["slip_usd"] + r["slip_usd"], 2)
        elif k == "take_profit":
            if r.get("further_r") is not None:
                b["done"] += 1
                b["further_r_sum"] += r["further_r"]
        elif st == "done":
            b["done"] += 1
            v = r.get("saved_usd") or 0.0
            b["saved_usd"] += v
            b["better" if v > 0 else "worse"] += 1 if v != 0 else 0
        else:
            b["open"] += 1
    tp = s["take_profit"]
    tp["avg_further_r"] = round(tp.pop("further_r_sum") / tp["done"], 2) if tp["done"] else None
    for k in ("protective", "rule"):
        s[k]["saved_usd"] = round(s[k]["saved_usd"], 2)
    return s


def postmortem(reg, ft, now=None) -> dict:
    """Judge trades closed in the last PM_WINDOW_DAYS days (finished verdicts are kept for
    PM_KEEP_DAYS days) → kv 'postmortem'."""
    now = now or utcnow()
    prev = (reg.kv_get("postmortem") or {}).get("trades") or {}
    keep = {k: v for k, v in prev.items() if (parse_dt(v.get("close_date")) or now) >= now - timedelta(days=PM_KEEP_DAYS)}
    rows = reg.q("SELECT trade_id, sleeve_id, pair, is_short, open_rate, close_rate, close_date, exit_reason, profit_abs, raw "
                 "FROM live_trades WHERE close_date >= ?", (iso(now - timedelta(days=PM_WINDOW_DAYS)),))
    params = {r["id"]: r.get("params") or {} for r in reg.q("SELECT id, params FROM strategies")}
    todo = [r for r in rows if (keep.get(str(r["trade_id"])) or {}).get("status") in (None, "open")]
    candles: dict[str, list] = {}
    for p in sorted({r["pair"] for r in todo}):
        try:
            d = ft.pair_candles(p, "15m", 1000) or {}
            cols = d.get("columns") or []
            ts = cols.index("__date_ts") if "__date_ts" in cols else None
            ix = [cols.index(k) for k in ("open", "high", "low", "close")]
            rows_ = []
            for x in d.get("data") or []:
                t = _f(x[ts]) if ts is not None else (parse_dt(x[cols.index("date")]).timestamp() * 1000)
                vals = [_f(x[i]) for i in ix]
                if t is not None and all(v is not None for v in vals):
                    rows_.append([t, *vals])
            candles[p] = rows_
        except Exception:  # noqa: BLE001 – a coin the bot no longer follows stays 'open'
            candles[p] = []
    for r in todo:
        res = judge_exit(r, params.get(r["sleeve_id"]) or {}, candles.get(r["pair"]) or [], now)
        if res:
            keep[str(r["trade_id"])] = res
    out = {"ts": iso(now), "trades": keep, "summary": summarize_postmortem(list(keep.values()))}
    reg.kv_set("postmortem", out)
    return out


# ---------------------------------------------------------------------------- health line
STOP_GRACE_S = 180  # a fresh position gets its exchange stop within a minute or two
ENTRY_STUCK_S = 15 * 60  # config/trade.json unfilledtimeout entry 12 min + the stop grace


def _has_exchange_stop(t: dict) -> bool:
    return any(o.get("ft_order_side") == "stoploss" and o.get("status") in ("open", "new", None)
               for o in t.get("orders") or [])


def _entry_state(t: dict) -> tuple[bool, object]:
    """(entry working with nothing filled, time the position began). A limit entry can wait up to 12
    minutes (unfilledtimeout) and Freqtrade places the exchange stop once it has filled, so while
    nothing is filled there is no position to protect (audit 22.11, A2). Any filled amount is a
    position: the grace runs from the first fill. Without Freqtrade's entry flags: as before."""
    entries = [o for o in t.get("orders") or [] if o.get("ft_is_entry")]
    filled = [o for o in entries if (o.get("filled") or 0) > 0]
    # only an entry with nothing filled yet is "no position": a partial fill is a position to protect
    working = not filled and any(o.get("is_open") or o.get("status") in ("open", "new") for o in entries)
    if not filled and t.get("amount") is not None and float(t.get("amount") or 0) <= 0:
        working = True  # nothing filled (amount 0) even if the order list is missing or unlabelled (23.11: a
        # pending BTC entry was flagged "no exchange stop" and counted at Freqtrade's −30 % guard)
    fills = [parse_dt(o.get("order_filled_date") or o.get("order_filled_timestamp") or o.get("order_date")
                      or o.get("order_timestamp")) for o in filled]
    began = parse_dt(t.get("open_fill_date") or t.get("open_fill_timestamp")) or \
        min((f for f in fills if f is not None), default=None) or parse_dt(t.get("open_date") or t.get("open_timestamp"))
    return working, began


def health(open_trades: list[dict], equity: float | None, now=None) -> dict:
    """Positions, how many lack a stop order on the exchange (after a short grace period), and
    the money at risk to the stops as % of equity. Observation only."""
    now = now or utcnow()
    bare, risk = [], 0.0
    for t in open_trades or []:
        od = parse_dt(t.get("open_date") or t.get("open_timestamp"))
        working, began = _entry_state(t)
        if not working:
            risk += _risk(t)  # an entry still working is no position: nothing at risk yet
        if working and not (od is not None and (now - od).total_seconds() > ENTRY_STUCK_S):
            continue  # the entry order is still working: no position yet (or a stuck one after 15 min)
        young = began is not None and (now - began).total_seconds() < STOP_GRACE_S
        if not young and not _has_exchange_stop(t):
            bare.append(t.get("pair"))
    return {"ts": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "positions": len(open_trades or []), "no_exchange_stop": bare,
            "risk_pct": round(100 * risk / equity, 2) if equity else None}


NO_ENTRY_ALARM_H = 6  # owner, 23.11: a demo that stops entering must be noticed by the system, not by him
NO_ENTRY_ALARM_PASSED_ONLY_H = 168  # with DEMO_PASSED_ONLY (owner, 01.12.2026) few strategies trade


def _passed_only() -> bool:
    import os
    return os.environ.get("DEMO_PASSED_ONLY", "1").strip().lower() not in ("0", "false", "no", "off")


def activity(reg, open_trades: list[dict], now=None) -> dict:
    """New entries in the last 24 h (long / short) and the time of the newest one, from the
    bot's closed and open trades. Execution tests are not entries. Observation only."""
    now = now or utcnow()
    since = now - timedelta(hours=24)
    seen: dict = {}
    for r in reg.q("SELECT trade_id, sleeve_id, is_short, open_date FROM live_trades WHERE open_date >= ?",
                   (iso(now - timedelta(days=30)),)):
        seen[("c", r["trade_id"])] = (r.get("sleeve_id"), bool(r.get("is_short")), parse_dt(r.get("open_date")))
    for t in open_trades or []:
        seen[("c", t.get("trade_id"))] = (t.get("enter_tag"), bool(t.get("is_short")),
                                          parse_dt(t.get("open_date") or t.get("open_timestamp")))
    out = {"ts": iso(now), "entries_24h": 0, "long_24h": 0, "short_24h": 0, "last_entry": None}
    last = None
    for tag, short, od in seen.values():
        if od is None or str(tag or "").startswith("exec-test"):
            continue
        last = od if last is None or od > last else last
        if od >= since:
            out["entries_24h"] += 1
            out["short_24h" if short else "long_24h"] += 1
    out["last_entry"] = iso(last) if last else None
    return out


SIGNAL_GAP_ALARM = 3  # entry signals the bot's own strategy shows on its own candles but never acted on


def signal_check(candles: dict[str, dict], trades: list[dict], since, now=None, grace_min: int = 40,
                 active_since: dict | None = None, journal: list[dict] | None = None,
                 records: list[dict] | None = None, prior_ledger: dict | None = None) -> dict:
    """Observe closed-candle signals, matching actual trade IDs one-to-one and by direction.
    Time matching is evidence of consistency, not proof of causation. Missing provenance is
    unknown, not execution failure. Signals from before admission are excluded.
    """
    now = now or utcnow()
    active_since = active_since or {}
    since = parse_dt(since) or now - timedelta(days=1)
    decisions: dict[tuple, list[tuple]] = {}
    for entry in journal or []:
        if entry.get("k") == "cfm" and (ts := signal_audit.dt(entry.get("ts"))) is not None:
            key = (entry.get("s"), entry.get("p"), entry.get("d"))
            decisions.setdefault(key, []).append((ts, entry.get("o")))
    spans = signal_audit.trade_spans(trades, now)
    by_pair = {}
    for t in spans:
        by_pair.setdefault(t["pair"], []).append(t)
    out = {"ts": iso(now), "since": iso(since), "signals": 0, "taken": 0, "busy": 0, "blocked": 0,
           "blocked_by": {}, "missed": 0, "missed_by": {}, "unknown": 0, "coins": len(candles)}
    unique = {}
    for pair, data in (candles or {}).items():
        cols = (data or {}).get("columns") or []
        if not {"date", "enter_tag"} <= set(cols):
            continue
        ix = {c: cols.index(c) for c in cols}
        for row in (data or {}).get("data") or []:
            try:
                d = signal_audit.dt(row[ix["date"]])
                el = ix.get("enter_long") is not None and row[ix["enter_long"]] == 1
                es = ix.get("enter_short") is not None and row[ix["enter_short"]] == 1
                tag = row[ix["enter_tag"]]
            except (TypeError, ValueError, IndexError):
                continue
            if d is None or not tag or not (el or es):
                continue
            close = d + timedelta(minutes=15)
            if close < since or close > now - timedelta(minutes=5):
                continue
            started = active_since.get((tag, pair))
            if started is not None and close < started:
                continue
            # Both sides on the same candle are separate events, not arbitrarily
            # turned into a long. Normal strategy code emits only one.
            for side in (["long"] if el and not es else ["short"] if es and not el else ["long", "short"]):
                key = f"{pair}|{tag}|{iso(close)}|{side}"
                ref = (data.get("references") or {}).get(key) or {}
                source = ref.get("source") or data.get("source") or "bot"
                rec = {"key": key, "close": iso(close), "at": close, "pair": pair,
                       "tag": tag, "side": side, "source": source,
                       "signal_reference": signal_audit.signal_ref(ref.get("price")),
                       "timeframe": ref.get("timeframe"), "dual_signal": bool(el and es)}
                if key not in unique or source == "exchange":
                    unique[key] = rec
    matched = signal_audit.match(list(unique.values()), spans, prior_ledger, grace_min)
    for key, signal in sorted(unique.items(), key=lambda item: (item[1]["at"], item[0])):
        rec = {k: v for k, v in signal.items() if k != "at"}
        close, pair, tag, side = signal["at"], rec["pair"], rec["tag"], rec["side"]
        sp = by_pair.get(pair, [])
        out["signals"] += 1
        start, end = close - timedelta(minutes=1), close + timedelta(minutes=grace_min)
        if key in matched:
            rec.update(v="taken", **matched[key])
        elif any(t["open"] < close <= t["close"] for t in sp):
            rec["v"] = "busy"
        else:
            events = decisions.get((tag, pair, side), ())
            recent = sorted((ts, reason) for ts, reason in events if close <= ts < close + timedelta(minutes=15)
                            and (reason in REJECTS or reason == "accepted"))
            if recent and recent[-1][1] in REJECTS and not any(reason == "accepted" for _, reason in recent):
                rec.update(v="blocked", why=recent[-1][1])
            elif any(t["tag"] == tag and start <= t["open"] <= end and
                     (t["side"] is None or t["id"] is None) for t in sp):
                rec.update(v="unknown", why="entry_identity_missing")
            elif rec.get("dual_signal"):
                rec.update(v="unknown", why="contradictory_candle")
            elif rec["source"] != "exchange" and prior_ledger is not None:
                rec.update(v="unknown", why="fallback_candles")
            else:
                rec["v"] = "missed"
        v = rec["v"]
        out[v] += 1
        if v == "blocked":
            reason = rec["why"]
            out["blocked_by"][reason] = out["blocked_by"].get(reason, 0) + 1
        if v == "missed":
            k = f"{str(pair).split('/')[0]}:{tag}"
            out["missed_by"][k] = out["missed_by"].get(k, 0) + 1
        if records is not None:
            records.append(rec)
    return out


def desk_starts(reg) -> dict:
    """(strategy, coin) → when it started trading there in the current desk experiment."""
    st = reg.kv_get("desks") or {}
    created = parse_dt(st.get("created"))
    out = {}
    for pair, d in (st.get("coins") or {}).items():
        for x in D.picks(d):
            t = parse_dt(x.get("assigned")) or parse_dt(d.get("updated") if x.get("manual") else None) or created
            if t is not None and x.get("strategy"):
                out[(x["strategy"], pair)] = t
    return out


TF_MIN = {"15m": 15, "30m": 30, "1h": 60, "2h": 120, "4h": 240, "6h": 360, "12h": 720, "1d": 1440}
SIGCHECK_GRACE_MIN = 40   # a signal is judged once its entry window has passed (signal_check's grace)
LEDGER_KEY = signal_audit.LEDGER_KEY


def exchange_frames(sleeves, pairs: list[str], now=None, fetch=None, coverage=None) -> dict[str, dict]:
    """Owner, 07.12.2026: «Исправить зависимость SIGCHECK от перезапусков». The bot's analysed candles are rebuilt at every
    restart (a candle read non-final through REST during a websocket outage stays in memory until then), so a signal
    recomputed from them could appear or vanish with a restart (07.12: OG 02:00 UTC «missed» before the 13:49 restart,
    gone after it). Here every trading strategy's entry signals come from Bybit's final candles of its own timeframe
    (public market data, the prices the demo trades on), computed with the strategy's own code – the same input before
    and after any restart. The result has the shape of the bot's /pair_candles frame that `signal_check` reads: one row
    per signal candle dated 15 minutes before its close. A strategy whose candles or inputs are not available is left
    out (its pair then falls back to the bot's candles)."""
    import pandas as pd

    from aitrader.families import get_family
    from aitrader.web import chart

    now = now or utcnow()
    now_ms = int(now.timestamp() * 1000)
    want = set(pairs)
    out: dict[str, dict] = {}
    for sl in sleeves or []:
        tf = getattr(sl, "timeframe", "") or "15m"
        step = TF_MIN.get(tf)
        if step is None:
            continue
        for pair in sl.pairs:
            if pair not in want:
                continue
            if coverage is not None:
                coverage[(pair, sl.id)] = "unavailable"
            try:
                if sl.family == "demo14_frozen":
                    from aitrader.demo14_data import closed_frame
                    df = closed_frame(pair, tf, now_ms, fetch=fetch)
                elif sl.family == "atlas_frozen":
                    # Atlas explicitly uses native quote turnover, not close × base volume.
                    # Rebuild from the same final native 15m candles in one request.
                    from aitrader.demo14_data import fetch_rows
                    if tf != "15m":
                        raise ValueError("unexpected Atlas input timeframe")
                    step_ms = step * 60_000
                    boundary = now_ms // step_ms * step_ms
                    symbol = pair.split("/")[0] + "USDT"
                    native = (fetch or fetch_rows)(symbol, "15", boundary - 1, 1000)
                    rows = []
                    for row in native:
                        t = int(row[0])
                        if t + step_ms > boundary:
                            continue
                        if len(row) < 7:
                            raise ValueError("missing Atlas native turnover")
                        vals = [float(v) for v in row[1:7]]
                        o, h, low, c, volume, quote = vals
                        if (not all(math.isfinite(v) for v in vals) or min(o, h, low, c) <= 0
                                or low > min(o, c) or h < max(o, c) or min(volume, quote) < 0):
                            raise ValueError("invalid Atlas native candle")
                        rows.append([t, *vals])
                    rows.sort(key=lambda r: r[0])
                    if len(rows) < 300:
                        raise ValueError("insufficient Atlas warmup")
                    df = pd.DataFrame(rows, columns=["t", "open", "high", "low", "close", "volume", "quote"])
                    df["date"] = pd.to_datetime(df["t"], unit="ms", utc=True)
                else:
                    rows = chart.candles(pair, tf, limit=1000, fetch=fetch)["candles"]
                    rows = [r for r in rows if r[0] + step * 60_000 <= now_ms]   # closed candles only
                    if len(rows) < 50:
                        continue
                    df = pd.DataFrame(rows, columns=["t", "open", "high", "low", "close", "volume"])
                    df["date"] = pd.to_datetime(df["t"], unit="ms", utc=True)
                step_ms = step * 60_000
                expected = now_ms // step_ms * step_ms - step_ms
                times = [int(t) for t in df["t"]]
                if (not times or times[-1] != expected or any(b - a != step_ms for a, b in zip(times, times[1:], strict=False))
                        or any(t % step_ms for t in times)):
                    raise ValueError("stale/gapped exchange signal candles")
                res = get_family(sl.family).populate(df, sl.params)
            except Exception as e:  # noqa: BLE001 – one strategy failing never stops the check
                log.info("signal check: exchange candles for %s %s unavailable: %s", pair, sl.id, e)
                continue
            if coverage is not None:
                coverage[(pair, sl.id)] = "exchange"
            frame = out.setdefault(pair, {"columns": ["date", "enter_long", "enter_short", "enter_tag"], "data": [],
                                          "source": "exchange", "references": {}})
            for i in range(len(df)):
                lv, sv = res["long_sig"].iat[i], res["short_sig"].iat[i]
                lo, sh = bool(pd.notna(lv) and lv == 1), bool(pd.notna(sv) and sv == 1)
                if lo or sh:
                    close = (df["date"].iat[i] + pd.Timedelta(minutes=step)).to_pydatetime()
                    frame["data"].append([iso(close - timedelta(minutes=15)), int(lo), int(sh), sl.id])
                    for side in (["long"] if lo and not sh else ["short"] if sh and not lo else ["long", "short"]):
                        key = f"{pair}|{sl.id}|{iso(close)}|{side}"
                        frame["references"][key] = {"source": "exchange", "timeframe": tf,
                                                      "price": signal_audit.signal_ref(df["close"].iat[i])}
    return out


def admission_starts(reg, sleeves, days: int = 7) -> dict:
    """(strategy, coin) → when it was last admitted to new entries (lifecycle «Допуск к новым входам … Добавлены» events).
    Signals before that are not the strategy's on this coin yet (05:55 07.12: desk_starts() knew only the desks)."""
    import re
    out: dict = {}
    by_id = {sl.id: sl for sl in sleeves or []}
    since = iso(utcnow() - timedelta(days=days))
    for r in reg.q("SELECT ts, message FROM events WHERE ts >= ? AND message LIKE ? ORDER BY ts",
                   (since, "%Допуск к новым входам%")):
        added = str(r.get("message") or "").partition("Сняты")[0]
        for sid in re.findall(r"\(([A-Za-z0-9-]+)\)", added):
            for p in (by_id[sid].pairs if sid in by_id else []):
                out[(sid, p)] = parse_dt(r.get("ts"))
    return out


def ledger_merge(ledger: dict, records: list[dict], now, since, grace_min: int = SIGCHECK_GRACE_MIN) -> tuple[dict, dict]:
    """Each signal is judged once, after its entry window has passed, and the verdict is kept: a restart that rebuilds
    the candles can neither add a past «missed» nor erase one. Only later evidence upgrades a verdict (a trade or a
    refusal recorded after the first look: missed → taken / busy / blocked); never the other way. Returns the ledger
    (signals since `since` minus one day) and the totals since `since`."""
    cut = now - timedelta(minutes=grace_min)
    keep_from = since - timedelta(days=1)
    led = {k: v for k, v in (ledger or {}).items() if (parse_dt(v.get("close")) or now) >= keep_from}
    seen = set()
    for r in records:
        close = parse_dt(r["close"])
        if close is None or close > cut:
            continue   # still inside its entry window: judged next time
        seen.add(r["key"])
        old = led.get(r["key"])
        why = {"why": r["why"]} if r.get("why") else {}
        if old is None:
            fields = ("close", "pair", "tag", "v", "source", "signal_reference", "timeframe", "dual_signal",
                      "trade_id", "entry", "delay_s", "candidates")
            led[r["key"]] = {k: r[k] for k in fields if k in r} | why | {"at": iso(now)}
        elif ((old["v"] in ("missed", "unknown") and r["v"] not in ("missed", "unknown"))
              or (old["v"] == "unknown" and r["v"] == "missed" and r.get("source") == "exchange")
              or (old["v"] != "taken" and r["v"] == "taken")):
            fields = ("v", "source", "signal_reference", "timeframe", "trade_id", "entry", "delay_s", "candidates")
            led[r["key"]] = {**{k: v for k, v in old.items() if k != "why"},
                             **{k: r[k] for k in fields if k in r}, "upgraded": iso(now)} | why
    tot = {"signals": 0, "taken": 0, "busy": 0, "blocked": 0, "blocked_by": {}, "missed": 0, "missed_by": {},
           "not_seen_now": 0, "upgraded": 0, "unknown": 0}
    for k, v in led.items():
        if (parse_dt(v.get("close")) or now) < since:
            continue
        tot["signals"] += 1
        tot[v["v"]] = tot.get(v["v"], 0) + 1
        if v["v"] == "blocked":
            tot["blocked_by"][v.get("why") or "?"] = tot["blocked_by"].get(v.get("why") or "?", 0) + 1
        if v["v"] == "missed":
            m = f"{str(v.get('pair')).split('/')[0]}:{v.get('tag')}"
            tot["missed_by"][m] = tot["missed_by"].get(m, 0) + 1
        tot["not_seen_now"] += k not in seen
        tot["upgraded"] += bool(v.get("upgraded"))
    return led, tot


def run_signal_check(reg, ft, pairs: list[str], open_trades: list[dict], now=None, sleeves=None, fetch=None) -> dict:
    """Every signal of the last 24 hours (since the experiment start if later) against the entries made
    (`signal_check`); stored in kv `sigcheck`. 24 h, not 7 days: the flag is about stalls now.

    With `sleeves` (the trading strategies, owner 07.12.2026) the signals come from Bybit's final candles
    (`exchange_frames`) and every verdict is kept in kv `sigcheck_ledger_v2` (`ledger_merge`), so the counts no longer
    depend on when the bot was restarted; pairs without exchange candles use the bot's analysed candles as before."""
    now = now or utcnow()
    start = parse_dt((reg.kv_get("desks") or {}).get("created")) or now - timedelta(days=1)
    since = max(start, now - timedelta(days=1))
    rows = min(700, int((now - since).total_seconds() // 900) + 8)
    coverage = {(p, sl.id): "unavailable" for sl in (sleeves or []) for p in sl.pairs if p in pairs}
    candles = exchange_frames(sleeves, pairs, now, fetch, coverage=coverage) if sleeves is not None else {}
    exchange_pairs = sum(c.get("source") == "exchange" for c in candles.values())
    for p in pairs if sleeves is None else sorted({p for p, _ in coverage}):
        missing = {sid for (pair, sid), state in coverage.items() if pair == p and state != "exchange"}
        if p in candles and not missing:
            continue
        try:
            fallback = ft.pair_candles(p, "15m", rows) or {}
            cols = fallback.get("columns") or []
            if not {"date", "enter_tag", "enter_long", "enter_short"} <= set(cols):
                continue
            if sleeves is not None:
                ix = {c: cols.index(c) for c in cols}
                frame = candles.setdefault(p, {"columns": ["date", "enter_long", "enter_short", "enter_tag"],
                                                "data": [], "source": "bot", "references": {}})
                # Fallback can observe missing strategies on the same pair, but cannot
                # certify coverage or fabricate a canonical exchange signal.
                for row in fallback.get("data") or []:
                    try:
                        tag = row[ix["enter_tag"]]
                        if tag not in missing:
                            continue
                        d = signal_audit.dt(row[ix["date"]])
                        if d is None:
                            continue
                        lo, sh = int(row[ix["enter_long"]] == 1), int(row[ix["enter_short"]] == 1)
                        frame["data"].append([row[ix["date"]], lo, sh, tag])
                        for side in (["long"] if lo and not sh else ["short"] if sh and not lo else
                                     ["long", "short"] if lo and sh else []):
                            key = f"{p}|{tag}|{iso(d + timedelta(minutes=15))}|{side}"
                            frame["references"][key] = {"source": "bot", "timeframe": None}
                    except (ValueError, TypeError, IndexError):
                        continue
                for sid in missing:
                    coverage[(p, sid)] = "fallback"
            else:
                candles[p] = fallback
        except Exception as e:  # noqa: BLE001 – one coin failing never stops the check
            log.info("signal check: candles for %s unavailable: %s", p, e)
    prior = (reg.kv_get(LEDGER_KEY) or {}) if sleeves is not None else None
    links = (reg.kv_get(signal_audit.ENTRY_LINKS_KEY) or {}) if sleeves is not None else {}
    trades = [dict(r) for r in reg.q(
        "SELECT trade_id, sleeve_id, pair, is_short, open_date, close_date FROM live_trades "
        "WHERE julianday(close_date) >= julianday(?) OR julianday(open_date) >= julianday(?)",
        (iso(since - timedelta(days=1)), iso(since - timedelta(days=1))))]
    trades += [{"trade_id": t.get("trade_id"), "is_short": t.get("is_short"), "enter_tag": t.get("enter_tag"),
                "pair": t.get("pair"), "open_date": t.get("open_date"), "close_date": None}
               for t in open_trades or [] if t.get("nr_of_successful_entries") != 0
               and (t.get("amount") is None or signal_audit.signal_ref(t.get("amount")) is not None)]
    journal = read_journal(journal_path(reg.path.parent), since)
    active = desk_starts(reg)
    if sleeves is not None:
        for k, t in admission_starts(reg, sleeves).items():
            if t is not None and (active.get(k) is None or t > active[k]):
                active[k] = t
    records: list[dict] = []
    out = signal_check(candles, trades, since, now, active_since=active, journal=journal, records=records,
                       prior_ledger=(links | prior) if prior is not None else None)
    if sleeves is not None:
        led, tot = ledger_merge(prior, records, now, since)
        reg.kv_set(LEDGER_KEY, led)
        reg.kv_set(signal_audit.ENTRY_LINKS_KEY, signal_audit.archive_links(links, led))
        out.update(tot)
        out["version"] = signal_audit.VERSION
        out["source"] = f"exchange {exchange_pairs}/{len(candles)}"
        out["coverage"] = {"expected": len(coverage),
                           **{state: sum(x == state for x in coverage.values())
                              for state in ("exchange", "fallback", "unavailable")}}
        out["coverage_rows"] = [{"pair": p, "strategy": sid, "source": state}
                                for (p, sid), state in sorted(coverage.items())]
        reg.kv_set("signal_audit", {**out, **signal_audit.group_report(led, since)})
    reg.kv_set("sigcheck", out)
    return out


def sigcheck_line(reg) -> str:
    s = reg.kv_get("sigcheck") or {}
    top = ", ".join(f"{k} {v}" for k, v in sorted((s.get("missed_by") or {}).items(), key=lambda kv: -kv[1])[:8])
    blocked = ", ".join(f"{k} {v}" for k, v in sorted((s.get("blocked_by") or {}).items()))
    return (f"SIGCHECK since={s.get('since')} coins={s.get('coins', 0)} signals={s.get('signals', 0)} taken={s.get('taken', 0)} "
            f"busy={s.get('busy', 0)} blocked={s.get('blocked', 0)} blocked_by=[{blocked or 'none'}] "
            f"missed={s.get('missed', 0)} unknown={s.get('unknown', 0)} missed_by=[{top or 'none'}]"
            + (f" source={s['source']} upgraded={s.get('upgraded', 0)} not_seen_now={s.get('not_seen_now', 0)}"
               if s.get("source") else ""))


def red_flags(reg, now=None) -> list[str]:
    """The owner's red flags (PLAN §5) from what the registry already knows."""
    now = now or utcnow()
    out = []
    hb = {h["service"]: h for h in reg.q("SELECT service, status, ts FROM heartbeats")}
    m = hb.get("manager")
    if m is None or m.get("status") != "ok":
        out.append(f"manager {m.get('status') if m else 'missing'}")
    elif (age := parse_dt(m.get("ts"))) is not None and (now - age).total_seconds() > 900:
        out.append("manager silent > 15 min")
    h = reg.kv_get("health") or {}
    if h.get("no_exchange_stop"):
        out.append("no exchange stop: " + ",".join(str(p).split("/")[0] for p in h["no_exchange_stop"]))
    lab = reg.kv_get("lab") or {}
    li = lab_contact(lab)
    if li is None or (now - li).total_seconds() > 24 * 3600:
        out.append("lab import > 24h")
    if lab.get("last_batch_total") and lab.get("last_batch_failed", 0) > 0.2 * lab["last_batch_total"]:
        out.append(f"lab failures {lab['last_batch_failed']}/{lab['last_batch_total']}")
    fw = reg.kv_get("forward") or {}
    fa = parse_dt(fw.get("last_accepted") or fw.get("ts"))  # imports can be fresh while the forward test stalls
    if fa is not None and (now - fa).total_seconds() > 24 * 3600:
        out.append("forward > 24h")
    try:
        from aitrader import forward3
        out += forward3.status_flags(reg, now)  # the v3 recording can stop while v2 still arrives
    except Exception:  # noqa: BLE001
        out.append("v3 status unreadable")
    d = reg.kv_get("disk") or {}
    if d.get("free_pct") is not None and d["free_pct"] < 0.2:
        out.append(f"disk free {d['free_pct']:.0%}")
    left = (d.get("growth") or {}).get("days_to_full")
    if left is not None and left < 14:
        out.append(f"disk full in ~{left:.0f} d")
    if reg.kv_get("kill_since"):
        out.append("kill-switch")
    day = reg.kv_get("day_open") or {}
    if day.get("hit") and day.get("day") == now.strftime("%Y-%m-%d"):
        out.append("daily loss limit")
    p = reg.kv_get("parity") or {}
    if p.get("alarm") and p.get("like_for_like"):
        out.append("PARITY ALARM")
    a = reg.kv_get("activity") or {}
    if a and not reg.kv_get("kill_since"):
        le = parse_dt(a.get("last_entry"))
        # owner 01.12: only strategies that passed every check trade (one today, ~1 trade a week) → a week of quiet is normal
        h = NO_ENTRY_ALARM_PASSED_ONLY_H if _passed_only() else NO_ENTRY_ALARM_H
        if le is None or (now - le).total_seconds() > h * 3600:
            out.append(f"no entry > {h}h")
    sc = reg.kv_get("sigcheck") or {}
    if (sc.get("missed") or 0) >= SIGNAL_GAP_ALARM and sc.get("version") == signal_audit.VERSION:
        out.append(f"signals not acted on {sc['missed']}")
    if sc.get("version") == signal_audit.VERSION:
        c = sc.get("coverage") or {}
        if (c.get("fallback") or 0) + (c.get("unavailable") or 0):
            out.append("signal coverage incomplete")
    out += reconcile.flags(reg, now)  # positions changed by hand on Bybit that the reload could not settle
    out += atlaswatch.flags(reg, now)  # the owner's main engine (13.12): neither answering nor moving for hours
    return out


def lab_contact(lab: dict):
    """The newest successful lab import: an experiment batch or any other lab data (``lab.CONTACT_PARTS``)."""
    ts = [t for t in (parse_dt(lab.get("last_import")), parse_dt(lab.get("last_contact"))) if t is not None]
    return max(ts) if ts else None


def activity_part(reg) -> str:
    """Entries in the last 24 h and the coin desks in the HEALTH line."""
    a, d = reg.kv_get("activity") or {}, reg.kv_get("desks") or {}
    ent = (f"{a.get('entries_24h', 0)} (L {a.get('long_24h', 0)}/S {a.get('short_24h', 0)})" if a else "?")
    sm = D.summary(d.get("coins") or {})
    desk = (f"{sm['coins']}: active {sm['active']}, medium {sm['medium']}, rare {sm['rare']}" if d else "off")
    return f"entries_24h={ent} desks=[{desk}]"


def status_line(reg, now=None) -> str:
    """Compact health for the supervisor's STATUS log line (readable without passwords)."""
    now = now or utcnow()
    h, d, lab, fw = (reg.kv_get(k) or {} for k in ("health", "disk", "lab", "forward"))
    li = lab_contact(lab)
    imp = f"{(now - li).total_seconds() / 3600:.1f}h" if li else "never"
    g = d.get("growth") or {}
    disk = (f"{d.get('free_pct', 0):.0%} free" if d.get("free_pct") is not None else "?") + \
        (f", {g['mb_per_day']:+.0f} MB/d, full in {g['days_to_full']:.0f} d" if g.get("days_to_full") else "")
    bench = (fw.get("benchmark") or {}).get("trades")
    vs = (fw.get("vs_benchmark") or {}).get("p_top_better")
    v3 = fw.get("v3") or {}
    v3st = v3.get("status") or {}
    ok = parse_dt(v3st.get("last_ok"))
    age = f"{(now - ok).total_seconds() / 3600:.1f}h" if ok else "never"
    part = f", failed {v3st['last_failures']}" if v3st.get("last_failures") else ""  # this import only
    v3s = ("error" if v3.get("error") else
           f"records {v3.get('records', 0)}, q1 {v3.get('q1_members', 0)}, cov {v3.get('coverage_q1')}, "
           f"rev {v3.get('revisions', 0)}, ok {age}{part}") if v3 else "none"
    flags = red_flags(reg, now)
    return (f"HEALTH positions={h.get('positions', '?')} no_exchange_stop={len(h.get('no_exchange_stop') or [])} "
            f"risk={h.get('risk_pct', '?')}% {activity_part(reg)} {reconcile.summary_part(reg)} import_age={imp} disk=[{disk}] "
            f"forward=[{fw.get('verdict', '?')}, days {fw.get('forward_days', '?')}, benchmark trades {bench}, "
            f"P(top>bench) {vs}] v3=[{v3s}] tradfi=[{tradfi_part(reg)}] atlas=[{atlaswatch.part(reg, now)}] "
            f"flags={flags or 'none'}")


def tradfi_part(reg) -> str:
    """TradFi lane in the HEALTH line: per instrument tradable on the account (ok / n/a / ?) and
    whether its underlying market is open now; 'off' when the lane is switched off."""
    t = reg.kv_get("tradfi") or {}
    if not t:
        return "?"
    if not t.get("enabled"):
        return "off"
    out = []
    for p in t.get("pairs") or []:
        a = (t.get("available") or {}).get(p)
        st = "ok" if a else ("n/a" if a is False else "?")
        out.append(f"{p.split('/')[0]} {st}{' open' if (t.get('open_now') or {}).get(p) else ''}")
    return ", ".join(out) or "none"


def signals_line(reg, top: int = 8) -> str:
    """Hourly SIGNALS log line: entry signals of the live book over the last 7 days, how many the
    bot took, why the rest were not taken, and the busiest strategies (readable without passwords)."""
    s = reg.kv_get("signals") or {}
    t = s.get("total") or {}
    missed = ", ".join(f"{k} {v}" for k, v in sorted((t.get("missed") or {}).items(), key=lambda kv: -kv[1]))
    per = sorted((s.get("per_sleeve") or {}).items(), key=lambda kv: -kv[1].get("signals", 0))[:top]
    busy = ", ".join(f"{k} {v.get('executed', 0)}/{v.get('signals', 0)}" for k, v in per)
    return (f"SIGNALS days={s.get('days', '?')} since={s.get('since')} signals={t.get('signals', 0)} "
            f"executed={t.get('executed', 0)} missed=[{missed or 'none'}] by_strategy=[{busy or 'none'}]")


def disk_line(reg) -> str:
    """Hourly DISK log line: what fills the volume and what the janitor freed."""
    d, j = reg.kv_get("disk") or {}, reg.kv_get("janitor") or {}
    b = d.get("breakdown") or {}
    top = ", ".join(f"{k} {v}" for k, v in list((b.get("folders_mb") or {}).items())[:5])
    big = ", ".join(f"{x['file']} {x['mb']}" for x in (b.get("largest") or [])[:3])
    tabs = ", ".join(f"{k} {v}" for k, v in list((d.get("tables_mb") or {}).items())[:4])
    g = d.get("growth") or {}
    return (f"DISK used={d.get('used_mb')}MB of {d.get('total_mb')}MB growth={g.get('mb_per_day')}MB/d "
            f"full_in={g.get('days_to_full')}d folders_mb=[{top}] largest_mb=[{big}] registry_mb={b.get('registry')} "
            f"tables_mb=[{tabs}] container={b.get('container')} janitor_freed_mb={j.get('freed_total_mb', 0)}")
