"""Daily data panel of every Bybit USDT perpetual (PLAN stage B2, patch 29.11.2026).

Crypto only (stablecoins, leveraged tokens and TradFi perpetuals are left out). Contracts Bybit has
closed are included when its API still lists them and serves their candles – the report says how
many – so a delisted coin's last months stay in the history instead of silently vanishing
(survivorship). Data come through the live server's EU relay (`aitrader.research.universe.Relay`,
GitHub OIDC on main only), cached incrementally between runs:

  CACHE/PAIR__1d.json        daily candles t, o, h, l, c, v (the forming day is never kept)
  CACHE/PAIR__funding.json   funding history t, r
  CACHE/coins.json           the listing of the last run (symbol, launch, status)
"""

from __future__ import annotations

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from aitrader.research.universe import (
    DAY_MS,
    STABLE,
    download_funding,
    merge_rows,
    pair_of,
    series_file,
    tradfi_kind,
)

log = logging.getLogger("portfolio.data")

HISTORY_DAYS = 1200            # ~3.3 years, as the universe screen
STATUSES = ("Trading", "Closed")


def crypto_perps(items: list[dict]) -> list[dict]:
    """instruments-info rows → crypto USDT perpetuals (Trading or Closed), one row per symbol."""
    out, seen = [], set()
    for it in items:
        if it.get("contractType") != "LinearPerpetual" or it.get("quoteCoin") != "USDT" \
                or it.get("settleCoin") != "USDT" or it.get("isPreListing"):
            continue
        status = str(it.get("status") or "")
        base, sym = str(it.get("baseCoin") or ""), str(it.get("symbol") or "")
        if status not in STATUSES or not base or not sym or sym in seen:
            continue
        if base.upper() in STABLE or any(x in base.upper() for x in ("BULL", "BEAR")) or tradfi_kind(it):
            continue
        try:
            launch = int(it.get("launchTime") or 0)
        except ValueError:
            launch = 0
        seen.add(sym)
        out.append({"pair": pair_of(base), "symbol": sym, "base": base, "launch": launch, "status": status})
    out.sort(key=lambda r: r["symbol"])
    return out


def list_all(relay) -> list[dict]:
    """Every linear instrument in status Trading, plus Closed ones if Bybit serves that filter."""
    rows: list[dict] = []
    for status in STATUSES:
        cursor = ""
        try:
            for _ in range(20):
                params = {"category": "linear", "limit": 1000, "status": status}
                if cursor:
                    params["cursor"] = cursor
                res = relay.get("/v5/market/instruments-info", params)
                page = res.get("list") or []
                for it in page:
                    it.setdefault("status", status)
                rows += page
                cursor = res.get("nextPageCursor") or ""
                if not cursor:
                    break
        except RuntimeError as e:          # the Closed filter is best effort
            log.warning("instruments %s: %s", status, e)
    return crypto_perps(rows)


def download_daily(relay, coin: dict, folder: Path, now_ms: int) -> int:
    """Incremental daily candles; the forming day is never stored."""
    f = folder / series_file(coin["pair"], "1d")
    old = json.loads(f.read_text()) if f.exists() else None
    since = now_ms - HISTORY_DAYS * DAY_MS
    start = max(since, coin.get("launch") or 0)
    if old and old.get("t"):
        start = max(start, int(old["t"][-1]) + DAY_MS)
    last_closed = (now_ms // DAY_MS) * DAY_MS - DAY_MS
    rows: list[list] = []
    s = (start // DAY_MS) * DAY_MS
    while s <= last_closed:
        e = min(s + 999 * DAY_MS, last_closed)
        res = relay.get("/v5/market/kline", {"category": "linear", "symbol": coin["symbol"], "interval": "D",
                                              "start": s, "end": e, "limit": 1000})
        rows += res.get("list") or []
        s = e + DAY_MS
    if not rows and old:
        return len(old["t"])
    d = merge_rows(old, [r for r in rows if int(r[0]) <= last_closed], since)
    folder.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, separators=(",", ":")))
    return len(d["t"])


def refresh(relay, folder: Path, now_ms: int, workers: int = 4) -> dict:
    """Update the cache for every coin. A closed contract already in the cache is not asked again."""
    folder.mkdir(parents=True, exist_ok=True)
    coins = list_all(relay)
    done = {"coins": len(coins), "closed": sum(c["status"] != "Trading" for c in coins), "failed": [], "empty": 0}
    lock = threading.Lock()

    def one(c: dict) -> None:
        have = (folder / series_file(c["pair"], "1d")).exists()
        if c["status"] != "Trading" and have:
            return
        try:
            n = download_daily(relay, c, folder, now_ms)
            if n:
                download_funding(relay, c, folder, now_ms)
            else:
                with lock:
                    done["empty"] += 1
        except Exception as e:  # one coin never stops the panel
            log.warning("%s: %s", c["symbol"], e)
            with lock:
                done["failed"].append(c["symbol"])

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(one, coins))
    (folder / "coins.json").write_text(json.dumps({"now": now_ms, "coins": coins, "refresh": done}, indent=0))
    return done


def load_panel(folder: Path, min_days: int = 30) -> dict:
    """The cache → aligned T×N arrays on a continuous UTC day grid.

    close / qvol (close × volume) are NaN where a coin has no candle; fund[t, j] is the sum of the
    coin's funding rates paid during day t (timestamps in (start of t, start of t+1]) and
    fund_obs[t, j] whether any funding was recorded that day.
    """
    meta = json.loads((folder / "coins.json").read_text())
    series = []
    for c in meta["coins"]:
        f = folder / series_file(c["pair"], "1d")
        if not f.exists():
            continue
        d = json.loads(f.read_text())
        if len(d.get("t") or []) < min_days:
            continue
        series.append((c, d))
    if not series:
        raise RuntimeError("empty panel")
    t0 = min(int(d["t"][0]) for _, d in series)
    t1 = max(int(d["t"][-1]) for _, d in series)
    T, N = (t1 - t0) // DAY_MS + 1, len(series)
    close, qvol = np.full((T, N), np.nan), np.full((T, N), np.nan)
    fund, fund_obs = np.zeros((T, N)), np.zeros((T, N), dtype=bool)
    for j, (c, d) in enumerate(series):
        idx = (np.asarray(d["t"], dtype=np.int64) - t0) // DAY_MS
        cl = np.asarray(d["c"], dtype=float)
        close[idx, j] = cl
        qvol[idx, j] = cl * np.asarray(d["v"], dtype=float)
        ff = folder / series_file(c["pair"], "funding")
        if ff.exists():
            fr = json.loads(ff.read_text())
            ts = np.asarray(fr.get("t") or [], dtype=np.int64)
            rs = np.asarray(fr.get("r") or [], dtype=float)
            if len(ts):
                day = ((ts - 1) // DAY_MS * DAY_MS - t0) // DAY_MS
                keep = (day >= 0) & (day < T)
                np.add.at(fund[:, j], day[keep], rs[keep])
                fund_obs[day[keep], j] = True
    close[close <= 0] = np.nan
    return {"t": t0 + np.arange(T, dtype=np.int64) * DAY_MS, "pairs": [c["pair"] for c, _ in series],
            "status": [c["status"] for c, _ in series], "close": close, "qvol": qvol, "fund": fund,
            "fund_obs": fund_obs, "refresh": meta.get("refresh") or {}}
