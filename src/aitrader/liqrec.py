"""Liquidation recorder for the flow lab «Поток и стакан» (owner, 30.11.2026: стакан, объёмы, «всё абсолютно»; ChatGPT's
note he relayed: «не имитируй отсутствующие исторические данные»). Bybit keeps no history of liquidations, so they are
recorded from now on: Bybit's public stream `allLiquidation.<SYMBOL>` for the flow lab's top-100 (or a fixed fallback
list) → per UTC day and symbol, per 15-minute bar: long positions liquidated (quote), short positions liquidated (quote),
count. Stored in the registry as `liq:<YYYY-MM-DD>` (flushed every minute) and served to the lab (`/api/lab/liquidations`).

Research data only: nothing here trades, places orders or reads the account. A daemon thread in the manager's process; any
error is logged and the stream reconnects with a back-off – it can never stop the manager loop. Off: env LIQ_RECORDER=0.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from datetime import UTC, datetime

log = logging.getLogger("aitrader.liqrec")

URL = "wss://stream.bybit.com/v5/public/linear"
BAR_MS = 900_000
KEEP_DAYS = 400
FALLBACK = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "BNBUSDT", "ADAUSDT", "LINKUSDT", "AVAXUSDT", "SUIUSDT")


def day_of(ms: float) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%d")


class Book:
    """In-memory sums per day / symbol / bar → `liq:<day>` = {symbol: {bar: [long_q, short_q, n]}}."""

    def __init__(self, reg):
        self.reg, self.days, self.dirty, self.lock = reg, {}, set(), threading.Lock()

    def add(self, sym: str, side: str, qty: float, price: float, ts_ms: float) -> None:
        if not (qty > 0 and price > 0 and ts_ms > 0):
            return
        d, bar = day_of(ts_ms), str(int(ts_ms % 86_400_000 // BAR_MS))
        with self.lock:
            doc = self.days.get(d)
            if doc is None:
                doc = self.reg.kv_get("liq:" + d) or {}
                self.days[d] = doc
            row = doc.setdefault(sym, {}).setdefault(bar, [0.0, 0.0, 0])
            # Bybit: side "Buy" = a long position was liquidated, "Sell" = a short one
            row[0 if side == "Buy" else 1] += qty * price
            row[2] += 1
            self.dirty.add(d)

    def flush(self) -> int:
        with self.lock:
            out = {d: json.loads(json.dumps(self.days[d])) for d in self.dirty}
            self.dirty.clear()
            today = day_of(time.time() * 1000)
            for d in [d for d in self.days if d < today]:
                if d not in out:
                    self.days.pop(d, None)
        for d, doc in out.items():
            self.reg.kv_set("liq:" + d, doc)
        return len(out)


def symbols(reg) -> list[str]:
    try:
        from aitrader import flowlab
        f = reg.kv_get(flowlab.FOCUS) or {}
        out = [r["pair"].split("/")[0] + "USDT" for r in f.get("assets") or [] if r.get("pair")]
        if len(out) >= 10:
            return sorted(set(out))
    except Exception:  # noqa: BLE001
        pass
    return list(FALLBACK)


def parse(msg: dict) -> list[tuple[str, str, float, float, float]]:
    out = []
    if not str(msg.get("topic") or "").startswith("allLiquidation."):
        return out
    data = msg.get("data") or []
    for x in data if isinstance(data, list) else [data]:
        try:
            out.append((str(x["s"]), str(x["S"]), float(x["v"]), float(x["p"]), float(x.get("T") or msg.get("ts") or 0)))
        except (KeyError, TypeError, ValueError):
            continue
    return out


async def _stream(reg, book: Book, stop: threading.Event) -> None:
    import websockets  # in the Freqtrade image; absent elsewhere → the thread ends quietly
    backoff = 5
    while not stop.is_set():
        syms, started = symbols(reg), time.time()
        try:
            async with websockets.connect(URL, ping_interval=None, open_timeout=20, close_timeout=5, max_size=2 ** 22) as ws:
                for i in range(0, len(syms), 10):
                    await ws.send(json.dumps({"op": "subscribe", "args": [f"allLiquidation.{s}" for s in syms[i:i + 10]]}))
                log.info("LIQ recorder: %d symbols", len(syms))
                backoff, last_ping, last_flush = 5, time.time(), time.time()
                while not stop.is_set():
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=5)
                        for row in parse(json.loads(raw)):
                            book.add(*row)
                    except TimeoutError:
                        pass
                    now = time.time()
                    if now - last_ping >= 20:
                        await ws.send(json.dumps({"op": "ping"}))
                        last_ping = now
                    if now - last_flush >= 60:
                        book.flush()
                        last_flush = now
                    if now - started >= 3600 and set(symbols(reg)) != set(syms):
                        break                      # the top-100 changed: resubscribe
        except Exception as e:  # noqa: BLE001 – network errors: reconnect
            log.info("LIQ recorder: %s; reconnect in %ds", e, backoff)
            book.flush()
            await asyncio.sleep(backoff)
            backoff = min(300, backoff * 2)


def prune(reg, keep_days: int = KEEP_DAYS) -> int:
    cutoff = day_of((time.time() - keep_days * 86400) * 1000)
    with reg.conn() as c:
        cur = c.execute("DELETE FROM kv WHERE key LIKE 'liq:%' AND key < ?", ("liq:" + cutoff,))
        return cur.rowcount or 0


def days(reg, since: str) -> dict:
    with reg.conn() as c:
        rows = c.execute("SELECT key, value FROM kv WHERE key LIKE 'liq:%' AND key >= ? ORDER BY key", ("liq:" + since,)).fetchall()
    return {k[4:]: json.loads(v) for k, v in rows}


def start(reg) -> threading.Thread | None:
    if os.environ.get("LIQ_RECORDER", "1").strip().lower() in ("0", "false", "no", "off"):
        return None
    try:
        import websockets  # noqa: F401
    except ImportError:
        log.info("LIQ recorder: websockets not installed, off")
        return None
    stop = threading.Event()
    book = Book(reg)

    def run() -> None:
        try:
            prune(reg)
        except Exception as e:  # noqa: BLE001
            log.info("LIQ prune: %s", e)
        try:
            asyncio.run(_stream(reg, book, stop))
        except Exception as e:  # noqa: BLE001 – never propagate into the manager
            log.warning("LIQ recorder stopped: %s", e)

    t = threading.Thread(target=run, name="liq-recorder", daemon=True)
    t.start()
    return t
