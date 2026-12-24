"""Intraday data for every Bybit USDT perpetual (patch «Отбор v2», stage 2).

The universe screen only sees 2h–12h candles of coins older than 900 days (223 screened, 292
skipped as young on 29.11). The intraday lane needs shorter candles, younger coins and information
beyond the coin's own price. Per coin, cached incrementally between runs (`series_file` names):

  PAIR__1h.json         1h candles t, o, h, l, c, v (≈ 2 years; 30m/4h/1D are built from them)
  PAIR__15m.json        15m candles, only for the most traded coins (`FIFTEEN_TOP`) – on thin
                        coins a 15-minute trade cannot pay its costs
  PAIR__premium.json    1h premium index (perpetual vs index) t, o, h, l, c
  PAIR__oi.json         open interest every 4h t, oi
  PAIR__funding.json    funding history t, r (shared format with the universe screen)
  listing.json          coins with launch, status, funding interval, 24h turnover, shard

Coins Bybit has closed are kept when its API still serves them (survivorship). BTC and ETH are in
every shard's cache: they are the market context of every coin. Public endpoints only, through the
live server's relay (`aitrader.research.universe.Relay`; Bybit blocks US runners).
"""

from __future__ import annotations

import json
import logging
import zlib
from pathlib import Path

from aitrader.research.universe import (
    DAY_MS,
    STABLE,
    download_funding,
    pair_of,
    series_file,
    tradfi_kind,
)

log = logging.getLogger("intraday.data")

HISTORY_DAYS = 730            # search + check + a sealed final period of 4 months
MIN_DAYS = 180                # younger coins have too little history for any unseen period
FIFTEEN_TOP = 150             # 15m candles for the most traded coins only
SHARDS = 8
CONTEXT = ("BTCUSDT", "ETHUSDT")
STATUSES = ("Trading", "Closed")
H = 3_600_000
KLINE = {"1h": ("/v5/market/kline", 60), "15m": ("/v5/market/kline", 15), "premium": ("/v5/market/premium-index-price-kline", 60)}
OI_INTERVAL, OI_STEP = "4h", 4 * H


def shard_of(symbol: str, shards: int = SHARDS) -> int:
    return zlib.crc32(symbol.encode()) % shards


def _instruments(relay) -> list[dict]:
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
    return rows


def classify(items: list[dict], turnover: dict[str, float], now_ms: int, shards: int = SHARDS,
             top15: int = FIFTEEN_TOP) -> dict:
    """instruments-info rows (+ 24h turnover by symbol) → the lab's coins, one row per symbol."""
    coins, seen, skipped = [], set(), {"young": 0, "stable": 0, "tradfi": 0, "other": 0}
    for it in items:
        sym, base, status = str(it.get("symbol") or ""), str(it.get("baseCoin") or ""), str(it.get("status") or "")
        if it.get("contractType") != "LinearPerpetual" or it.get("quoteCoin") != "USDT" or it.get("settleCoin") != "USDT" \
                or it.get("isPreListing") or status not in STATUSES or not sym or not base or sym in seen:
            skipped["other"] += 1
            continue
        if base.upper() in STABLE or any(x in base.upper() for x in ("BULL", "BEAR")):
            skipped["stable"] += 1
            continue
        if tradfi_kind(it):
            skipped["tradfi"] += 1
            continue
        try:
            launch = int(it.get("launchTime") or 0)
        except ValueError:
            launch = 0
        try:
            delivery = int(it.get("deliveryTime") or 0)
        except (TypeError, ValueError):
            delivery = 0
        if status == "Trading" and (not launch or now_ms - launch < MIN_DAYS * DAY_MS):
            skipped["young"] += 1
            continue
        try:
            fund_min = int(it.get("fundingInterval") or 480)
        except ValueError:
            fund_min = 480
        seen.add(sym)
        coins.append({"pair": pair_of(base), "symbol": sym, "base": base, "launch": launch, "delivery": delivery, "status": status,
                      "funding_minutes": fund_min, "turnover24h": round(float(turnover.get(sym, 0.0)), 0),
                      "shard": shard_of(sym, shards)})
    ranked = sorted((c for c in coins if c["status"] == "Trading"), key=lambda c: -c["turnover24h"])
    fifteen = {c["symbol"] for c in ranked[:top15]} | set(CONTEXT)
    for c in coins:
        c["tf"] = ["1h", "15m"] if c["symbol"] in fifteen else ["1h"]
    coins.sort(key=lambda c: c["symbol"])
    return {"coins": coins, "skipped": skipped, "shards": shards, "fifteen": len(fifteen)}


def listing(relay, now_ms: int, shards: int = SHARDS) -> dict:
    turnover = {}
    try:
        for x in relay.get("/v5/market/tickers", {"category": "linear"}).get("list") or []:
            try:
                turnover[x["symbol"]] = float(x.get("turnover24h") or 0)
            except (KeyError, ValueError):
                continue
    except RuntimeError as e:
        log.warning("tickers: %s", e)
    return classify(_instruments(relay), turnover, now_ms, shards)


def outside_window(coin: dict, start_ms: int) -> bool:
    """A closed market with verified delivery before the first eligible candle."""
    delivery = coin.get("delivery") or 0
    return coin.get("status") == "Closed" and 0 < delivery <= start_ms


def _merge(old: dict | None, rows: list[list], since_ms: int, fields: tuple[str, ...]) -> dict:
    """Append Bybit kline-like rows ([start, f1, f2, …] strings) → sorted, unique, trimmed series."""
    by = {}
    if old and old.get("t"):
        for i, t in enumerate(old["t"]):
            by[int(t)] = tuple(old[k][i] for k in fields)
    for r in rows:
        try:
            by[int(r[0])] = tuple(float(r[1 + j]) for j in range(len(fields)))
        except (TypeError, ValueError, IndexError):
            continue
    ts = sorted(t for t in by if t >= since_ms)
    return {"t": ts, **{k: [by[t][j] for t in ts] for j, k in enumerate(fields)}}


def download_kline(relay, coin: dict, kind: str, folder: Path, now_ms: int, days: int = HISTORY_DAYS) -> int:
    """Incremental candles (`1h`, `15m` or `premium`); the forming candle is never kept."""
    path, minutes = KLINE[kind]
    iv = minutes * 60_000
    fields = ("o", "h", "l", "c", "v") if kind != "premium" else ("o", "h", "l", "c")
    f = folder / series_file(coin["pair"], kind)
    old = json.loads(f.read_text()) if f.exists() else None
    since = now_ms - days * DAY_MS
    start = max(since, coin.get("launch") or 0)
    if old and old.get("t"):
        start = max(start, int(old["t"][-1]) + iv)
    delivery = coin.get("delivery") if coin.get("status") == "Closed" else None
    stop = min(now_ms, delivery) if delivery else now_ms
    last_closed = (stop // iv) * iv - iv
    rows: list[list] = []
    s = (start // iv) * iv
    while s <= last_closed:
        e = min(s + 999 * iv, last_closed)
        res = relay.get(path, {"category": "linear", "symbol": coin["symbol"], "interval": str(minutes),
                               "start": s, "end": e, "limit": 1000})
        page = res.get("list") or []
        rows += page
        if not page and rows and coin.get("status") != "Trading":
            break                          # a closed contract: nothing after its last candle
        s = e + iv
    if not rows and old:
        return len(old["t"])
    d = _merge(old, [r for r in rows if int(r[0]) <= last_closed], since, fields)
    if not d["t"]:
        return 0
    folder.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, separators=(",", ":")))
    return len(d["t"])


def download_oi(relay, coin: dict, folder: Path, now_ms: int, days: int = HISTORY_DAYS, max_pages: int = 60) -> int:
    """Open interest every 4h (newest page first, back to the cached end or `days`)."""
    f = folder / series_file(coin["pair"], "oi")
    old = json.loads(f.read_text()) if f.exists() else None
    since = now_ms - days * DAY_MS
    stop = max(since, coin.get("launch") or 0, int(old["t"][-1]) + 1 if old and old.get("t") else 0)
    by = dict(zip((old or {}).get("t") or [], (old or {}).get("oi") or [], strict=False))
    cursor = ""
    for _ in range(max_pages):
        params = {"category": "linear", "symbol": coin["symbol"], "intervalTime": OI_INTERVAL, "startTime": stop,
                  "endTime": now_ms, "limit": 200}
        if cursor:
            params["cursor"] = cursor
        res = relay.get("/v5/market/open-interest", params)
        page = res.get("list") or []
        for x in page:
            try:
                by[int(x["timestamp"])] = float(x["openInterest"])
            except (KeyError, TypeError, ValueError):
                continue
        cursor = res.get("nextPageCursor") or ""
        if not page or not cursor:
            break
    ts = sorted(t for t in by if t >= since)
    if not ts:
        return 0
    folder.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"t": ts, "oi": [by[t] for t in ts]}, separators=(",", ":")))
    return len(ts)


def refresh_shard(relay, doc: dict, shard: int, folder: Path, now_ms: int) -> dict:
    """Everything of one shard's coins (+ BTC and ETH as context). One failure never stops the shard."""
    coins = [c for c in doc["coins"] if c["shard"] == shard or c["symbol"] in CONTEXT]
    start = now_ms - HISTORY_DAYS * DAY_MS
    expired = {c["symbol"] for c in coins if outside_window(c, start)}
    done = {"shard": shard, "coins": len(coins) - len(expired), "outside_window": sorted(expired),
            "series": 0, "failed": [], "empty": []}
    for c in coins:
        if c["symbol"] in expired:
            continue
        if c["status"] != "Trading" and (folder / series_file(c["pair"], "1h")).exists():
            continue                       # a closed contract never changes again
        n1 = 0
        for kind in ("1h", *(["15m"] if "15m" in c.get("tf", []) else []), "premium"):
            try:
                n = download_kline(relay, c, kind, folder, now_ms)
                done["series"] += n > 0
                n1 = n if kind == "1h" else n1
            except Exception as e:  # noqa: BLE001
                done["failed"].append(f"{c['symbol']} {kind}")
                log.warning("%s %s: %s", c["symbol"], kind, e)
        if not n1:
            done["empty"].append(c["symbol"])
            continue
        for what, fn in (("oi", download_oi), ("funding", download_funding)):
            try:
                done["series"] += fn(relay, c, folder, now_ms) > 0
            except Exception as e:  # noqa: BLE001
                done["failed"].append(f"{c['symbol']} {what}")
                log.warning("%s %s: %s", c["symbol"], what, e)
    keep = {series_file(c["pair"], k) for c in coins for k in ("1h", "15m", "premium", "oi", "funding")}
    for f in folder.glob("*__*.json"):     # a coin that left this shard is not kept
        if f.name not in keep:
            f.unlink()
    return done


def resample(d: dict, minutes: int) -> dict:
    """Candles → N-minute candles aligned to UTC (complete buckets only): 15m → 30m, 1h → 4h / 1D."""
    if len(d["t"]) < 2:
        return {k: [] for k in ("t", "o", "h", "l", "c", "v")}
    base = min(b - a for a, b in zip(d["t"], d["t"][1:], strict=False))
    step, need = minutes * 60_000, max(1, minutes * 60_000 // max(base, 1))
    out = {"t": [], "o": [], "h": [], "l": [], "c": [], "v": []}
    i, n = 0, len(d["t"])
    while i < n:
        b = d["t"][i] // step * step
        j = i
        while j < n and d["t"][j] < b + step:
            j += 1
        if j - i == need:
            out["t"].append(b)
            out["o"].append(d["o"][i])
            out["h"].append(max(d["h"][i:j]))
            out["l"].append(min(d["l"][i:j]))
            out["c"].append(d["c"][j - 1])
            out["v"].append(sum(d["v"][i:j]))
        i = j
    return out
