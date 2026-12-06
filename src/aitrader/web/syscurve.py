"""The system's return curve hour by hour (owner, 06.12.2026: «почему он не сложный с почасовыми изменениями и
скачками, чтобы видеть полностью объективно доходно-просадочные показатели»).

The old curve had one point per closed trade and a straight line between them, so a position that went
deep into the red and then closed with a small loss never showed its dip. This curve is marked to market
on every candle of the step (1h or 15m) since the clean start (`perf.since`):

* **realised** – the system's closed trades (`perf.system_trades`, the same filter as every other figure:
  no other projects on the demo key, no manual closes, no defect trades), summed at their close time;
* **open** – each of its positions that is open at that moment, valued at the candle's close on Bybit
  (`chart.candles`, the same prices the demo trades on), minus the taker fee both ways;
* **worst** – the same, with each position that was open for the whole candle valued at the candle's
  adverse extreme (low for a long, high for a short): the deepest the result went inside the step;
* the last point is "now" with the bot's own open P&L.

Read-only: nothing here changes trading. A coin whose candles cannot be fetched keeps its entry price
(flat) and is listed in `missing`, so the page says the curve is partial instead of guessing."""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime

from aitrader import perf
from aitrader.util import iso, parse_dt

STEPS = {"15m": 900_000, "1h": 3_600_000}
FEE = 0.00055          # Bybit taker fee per side, what a market exit would cost
TTL_S = 60
PAGE = 1000
_cache: dict[tuple, tuple[float, dict]] = {}
_lock = threading.Lock()


def _ms(v) -> int | None:
    d = parse_dt(v) if v not in (None, "") else None
    return int(d.timestamp() * 1000) if d else None


def _f(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def _leg(t: dict, raw: dict | None, is_open: bool) -> dict | None:
    """One position of the system: side, size and the time it was in the market."""
    raw = raw if isinstance(raw, dict) else {}
    o = _f(t.get("open_rate")) or _f(raw.get("open_rate"))
    t0 = _ms(t.get("open_date")) or _ms(raw.get("open_timestamp"))
    if not o or t0 is None:
        return None
    lev = _f(t.get("leverage")) or _f(raw.get("leverage")) or 1.0
    amount = _f(raw.get("amount")) or _f(t.get("amount"))
    if not amount:
        stake = _f(t.get("stake_amount")) or _f(raw.get("stake_amount"))
        amount = stake * lev / o if stake else None
    if not amount:
        return None
    pair = t.get("pair") or raw.get("pair") or ""
    return {"id": t.get("trade_id"), "pair": pair, "coin": pair.split("/")[0], "short": bool(t.get("is_short")),
            "open_rate": o, "amount": amount, "lev": lev, "t0": t0,
            "t1": None if is_open else _ms(t.get("close_date")),
            "pnl": _f(t.get("profit_abs")) or 0.0, "reason": None if is_open else t.get("exit_reason"),
            "tag": t.get("sleeve_id") or t.get("enter_tag")}


def upnl(leg: dict, price: float) -> float:
    """What closing the position at `price` would add: price move × size, minus the taker fee both ways."""
    side = -1.0 if leg["short"] else 1.0
    gross = side * leg["amount"] * (price - leg["open_rate"])
    return gross - FEE * leg["amount"] * (leg["open_rate"] + price)


def _candles(pair: str, tf: str, t_from: int, t_to: int, fetch=None) -> dict[int, tuple]:
    """Candles of one coin from `t_from` to `t_to` (ms), oldest page last fetched first, keyed by start."""
    from aitrader.web import chart
    out: dict[int, tuple] = {}
    end = None
    for _ in range(40):  # 40 pages = 40 000 steps, far more than any start over needs
        page = chart.candles(pair, tf, end, PAGE, fetch=fetch)["candles"]
        if not page:
            break
        for r in page:
            out[int(r[0])] = (float(r[1]), float(r[2]), float(r[3]), float(r[4]))
        first = int(page[0][0])
        if first <= t_from or len(page) < PAGE:
            break
        end = first - 1
    return {k: v for k, v in out.items() if t_from - STEPS[tf] <= k <= t_to}


def build(reg, open_trades: list[dict] | None = None, tf: str = "1h", now: datetime | None = None,
          fetch=None, start: datetime | None = None) -> dict:
    """The curve: one point per step since the clean start, plus "now"."""
    if tf not in STEPS:
        raise ValueError(f"step must be one of {', '.join(STEPS)}")
    step = STEPS[tf]
    start = start or perf.since()
    now = now or datetime.now(UTC)
    now_ms = int(now.timestamp() * 1000)
    closed = perf.system_trades(reg, start)
    ids = [r["trade_id"] for r in closed]
    raws = {}
    for i in range(0, len(ids), 400):
        chunk = ids[i:i + 400]
        for r in reg.q(f"SELECT trade_id, raw FROM live_trades WHERE trade_id IN ({','.join('?' * len(chunk))})",
                       tuple(chunk)):
            raws[r["trade_id"]] = r.get("raw")
    legs = [lg for lg in (_leg(t, raws.get(t["trade_id"]), False) for t in closed) if lg and lg["t1"]]
    own_open = [t for t in open_trades or [] if isinstance(t, dict) and perf.is_system(t.get("enter_tag"))
                and perf.entry_filled(t) and (parse_dt(t.get("open_date")) or start) >= start]
    open_legs = [lg for lg in (_leg(t, t, True) for t in own_open) if lg]
    everything = legs + open_legs

    start_ms = int(start.timestamp() * 1000)
    t_first = start_ms // step * step
    prices: dict[str, dict[int, tuple]] = {}
    missing = []
    for pair in sorted({lg["pair"] for lg in everything}):
        mine = [lg for lg in everything if lg["pair"] == pair]
        t_from = min(lg["t0"] for lg in mine) // step * step
        t_to = max(lg["t1"] or now_ms for lg in mine)
        try:
            prices[pair] = _candles(pair, tf, t_from, t_to, fetch)
        except Exception:  # noqa: BLE001 – a partial curve, marked as such, beats no curve
            prices[pair] = {}
        if not prices[pair]:
            missing.append(pair.split("/")[0])

    closes = sorted((lg["t1"], lg["pnl"]) for lg in legs)
    last_px: dict[str, float] = {}

    def mark(at: int, c_start: int) -> tuple[float, float, int]:
        """Open positions at `at`, valued at the close and at the adverse extreme of the candle from `c_start`."""
        o_val = w_val = 0.0
        n = 0
        for lg in everything:
            if not (lg["t0"] <= at and (lg["t1"] is None or lg["t1"] > at)):
                continue
            n += 1
            bar = prices.get(lg["pair"], {}).get(c_start)
            if bar:
                last_px[lg["pair"]] = bar[3]
            v = upnl(lg, bar[3] if bar else last_px.get(lg["pair"], lg["open_rate"]))
            o_val += v
            if bar and lg["t0"] <= c_start:   # in the market for the whole candle: its extreme counts
                v = min(v, upnl(lg, bar[1] if lg["short"] else bar[2]))
            w_val += v
        return o_val, w_val, n

    points, ci, realised = [], 0, 0.0
    t = t_first
    while t <= now_ms:
        while ci < len(closes) and closes[ci][0] <= t:
            realised += closes[ci][1]
            ci += 1
        o_val, w_val, n_open = mark(t, t - step)   # the candle that closes at t
        points.append([t, round(realised + o_val, 2), round(realised, 2), round(o_val, 2),
                       round(realised + w_val, 2), n_open])
        t += step
    # "now": every close so far and the bot's own open P&L (exact, the same as the result tile); the dip
    # inside the unfinished candle comes from that candle's extremes
    realised_now = round(sum(p for _, p in closes), 2)
    open_now = round(sum(_f(x.get("profit_abs")) or 0.0 for x in own_open), 2)
    if not points or now_ms > points[-1][0]:
        o_est, w_est, _ = mark(now_ms, now_ms // step * step)
        total = round(realised_now + open_now, 2)
        points.append([now_ms, total, realised_now, open_now, round(total + min(0.0, w_est - o_est), 2),
                       len(open_legs)])

    row = reg.one("SELECT equity FROM equity WHERE ts <= ? ORDER BY ts DESC LIMIT 1", (iso(start)[:16],)) \
        or reg.one("SELECT equity FROM equity ORDER BY ts LIMIT 1")
    base = _f(row.get("equity")) if row else None
    trades = [{"id": lg["id"], "coin": lg["coin"], "short": lg["short"], "t0": lg["t0"], "t1": lg["t1"],
               "pnl": round(lg["pnl"], 2), "reason": lg["reason"], "lev": lg["lev"], "open": lg["t1"] is None}
              for lg in sorted(everything, key=lambda x: x["t0"])]
    return {"since": iso(start), "tf": tf, "step_ms": step, "base": round(base, 2) if base else None,
            "points": points, "trades": trades, "missing": missing, "fee": FEE,
            "closed": len(legs), "open": len(open_legs), "updated": iso(now)}


def cached(reg, open_trades: list[dict] | None, tf: str = "1h") -> dict:
    """`build` at most once a minute per step (the curve changes with each candle, not each request)."""
    key = (tf, tuple(sorted((t.get("trade_id"), round(_f(t.get("profit_abs")) or 0, 0)) for t in open_trades or []
                           if isinstance(t, dict))))
    with _lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL_S:
        return hit[1]
    out = build(reg, open_trades, tf)
    with _lock:
        if len(_cache) > 8:
            _cache.clear()
        _cache[key] = (time.time(), out)
    return out
