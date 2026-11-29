"""Data of the Cameron event lab, through the live server's EU relay (Bybit public market data only).

  CACHE/hourly/PAIR__1h.json   hourly candles t, o, h, l, c, v (~3.3 years, the forming hour never kept)
  CACHE/hourly/coins.json      the listing of the last run (symbol, launch, status, kind)
  CACHE/minute/PAIR__1m.json   {"windows": {T: {t, o, h, l, c, v}}}: 1-minute bars only in each event's
                               window [T − warmup, T + minutes) – one request of ≤ 1000 bars per event

Closed contracts are listed and downloaded like the others while Bybit serves their candles (the
portfolio lab found 304 of 816). A shared throttle keeps the lab far below Bybit's per-IP limit,
which the live bot shares (600 requests / 5 s per IP).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from aitrader.research.universe import merge_rows, pair_of, series_file, tradfi_kind
from portfolio.data import STATUSES, crypto_perps

log = logging.getLogger("cameron.data")

HOUR = 3_600_000
MIN = 60_000
HISTORY_DAYS = 1200


class Throttled:
    """At most `rate` requests per second over all threads, and a hard budget per run."""

    def __init__(self, relay, rate: float = 4.0, budget: int = 10**9):
        self.relay, self.gap, self.budget = relay, 1.0 / max(rate, 0.1), budget
        self.lock, self.next, self.count = threading.Lock(), 0.0, 0

    def get(self, path: str, params: dict) -> dict:
        with self.lock:
            if self.count >= self.budget:
                raise BudgetSpent(f"request budget {self.budget} spent")
            self.count += 1
            now = time.monotonic()
            wait = self.next - now
            self.next = max(now, self.next) + self.gap
        if wait > 0:
            time.sleep(wait)
        return self.relay.get(path, params)


class BudgetSpent(RuntimeError):
    pass


def stock_perps(items: list[dict]) -> list[dict]:
    out, seen = [], set()
    for it in items:
        if it.get("contractType") != "LinearPerpetual" or it.get("quoteCoin") != "USDT" or it.get("isPreListing"):
            continue
        status, base, sym = str(it.get("status") or ""), str(it.get("baseCoin") or ""), str(it.get("symbol") or "")
        if status not in STATUSES or not base or sym in seen or tradfi_kind(it) != "stock":
            continue
        if str(it.get("marketRegion") or "").strip().upper() != "US":
            continue
        try:
            launch = int(it.get("launchTime") or 0)
        except ValueError:
            launch = 0
        seen.add(sym)
        out.append({"pair": pair_of(base), "symbol": sym, "base": base, "launch": launch, "status": status})
    return sorted(out, key=lambda r: r["symbol"])


def list_all(relay, kind: str = "crypto") -> list[dict]:
    rows: list[dict] = []
    for status in STATUSES:
        cursor = ""
        try:
            for _ in range(20):
                params = {"category": "linear", "limit": 1000, "status": status}
                if cursor:
                    params["cursor"] = cursor
                res = relay.get("/v5/market/instruments-info", params)
                for it in res.get("list") or []:
                    it.setdefault("status", status)
                    rows.append(it)
                cursor = res.get("nextPageCursor") or ""
                if not cursor:
                    break
        except RuntimeError as e:          # the Closed filter is best effort
            log.warning("instruments %s: %s", status, e)
    return crypto_perps(rows) if kind == "crypto" else stock_perps(rows)


def download_hourly(relay, coin: dict, folder: Path, now_ms: int) -> int:
    f = folder / series_file(coin["pair"], "1h")
    old = json.loads(f.read_text()) if f.exists() else None
    since = now_ms - HISTORY_DAYS * 86_400_000
    start = max(since, coin.get("launch") or 0)
    if old and old.get("t"):
        start = max(start, int(old["t"][-1]) + HOUR)
    last_closed = (now_ms // HOUR) * HOUR - HOUR
    rows: list[list] = []
    s = (start // HOUR) * HOUR
    while s <= last_closed:
        e = min(s + 999 * HOUR, last_closed)
        res = relay.get("/v5/market/kline", {"category": "linear", "symbol": coin["symbol"], "interval": "60",
                                              "start": s, "end": e, "limit": 1000})
        rows += res.get("list") or []
        s = e + HOUR
    if not rows and old:
        return len(old["t"])
    d = merge_rows(old, [r for r in rows if int(r[0]) <= last_closed], since)
    folder.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, separators=(",", ":")))
    return len(d["t"])


def refresh_hourly(relay, folder: Path, now_ms: int, kind: str = "crypto", workers: int = 2) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    coins = list_all(relay, kind)
    done = {"coins": len(coins), "closed": sum(c["status"] != "Trading" for c in coins), "failed": [],
            "empty": 0, "budget_spent": False}
    lock = threading.Lock()

    def one(c: dict) -> None:
        if c["status"] != "Trading" and (folder / series_file(c["pair"], "1h")).exists():
            return
        try:
            if not download_hourly(relay, c, folder, now_ms):
                with lock:
                    done["empty"] += 1
        except BudgetSpent:
            with lock:
                done["budget_spent"] = True
                done["failed"].append(c["symbol"])
        except Exception as e:  # one coin never stops the panel
            log.warning("%s: %s", c["symbol"], e)
            with lock:
                done["failed"].append(c["symbol"])

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(one, coins))
    (folder / "coins.json").write_text(json.dumps({"now": now_ms, "kind": kind, "coins": coins, "refresh": done}, indent=0))
    return done


def load_hourly(folder: Path, pair: str) -> dict | None:
    f = folder / series_file(pair, "1h")
    return json.loads(f.read_text()) if f.exists() else None


def window_bounds(T: int, warmup: int, minutes: int) -> tuple[int, int]:
    return T - warmup * MIN, T + minutes * MIN


def load_windows(folder: Path, pair: str) -> dict:
    f = folder / series_file(pair, "1m")
    return json.loads(f.read_text()).get("windows", {}) if f.exists() else {}


def fetch_windows(relay, coin: dict, events: list[dict], folder: Path, warmup: int, minutes: int, now_ms: int) -> dict:
    """1-minute bars of each event's window not yet cached (a window still forming is skipped)."""
    have = load_windows(folder, coin["pair"])
    got = {"asked": 0, "new": 0}
    for ev in events:
        key = str(ev["T"])
        if key in have:
            continue
        a, b = window_bounds(ev["T"], warmup, minutes)
        if b > now_ms - MIN:
            continue
        got["asked"] += 1
        res = relay.get("/v5/market/kline", {"category": "linear", "symbol": coin["symbol"], "interval": "1",
                                              "start": a, "end": b - MIN, "limit": 1000})
        d = merge_rows(None, [r for r in (res.get("list") or []) if a <= int(r[0]) < b], a)
        have[key] = d
        got["new"] += 1
    if got["new"]:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / series_file(coin["pair"], "1m")).write_text(json.dumps({"windows": have}, separators=(",", ":")))
    return got


def load_funding(folder: Path | None, pair: str) -> tuple[list[int], list[float]]:
    if folder is None:
        return [], []
    f = folder / series_file(pair, "funding")
    if not f.exists():
        return [], []
    d = json.loads(f.read_text())
    return [int(x) for x in d.get("t") or []], [float(x) for x in d.get("r") or []]
