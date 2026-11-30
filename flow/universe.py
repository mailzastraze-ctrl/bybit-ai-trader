"""The flow lab's universe and its work units (docs/FLOW.md).

Owner, 30.11.2026: «оставим только топ 100 активов в которые будет входить и крипта и акции». The 100 = the 80 crypto
USDT perpetuals and the 20 TradFi perpetuals (stocks, ETFs, metals, energy) with the highest median daily quote turnover
over the last 30 complete UTC days (Bybit daily candles through the live server's EU relay; Bybit blocks US runners).
Stablecoins and leveraged tokens are left out. Today's list is used for the whole history (survivorship: stated in the
report; entries still need the day's liquidity bucket A–C known the day before).

Work units for the archive jobs: one asset-month of trades (2 years) or of order book (from 01.12.2025, ob200 throughout).
Shards: the five heaviest coins have their own shard, the rest by a stable hash, so each shard's cache keeps its assets.
"""

from __future__ import annotations

import logging
import statistics
import zlib
from datetime import UTC, datetime, timedelta

from aitrader.research.universe import STABLE, pair_of, tradfi_kind

log = logging.getLogger("flow.universe")

N_CRYPTO, N_TRADFI = 80, 20
CANDIDATES = 260                   # crypto candidates by 24h turnover before the 30-day median
SHARDS = 20
HEAVY = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT")
TRADES_DAYS = 760                 # 2 years + a month of warm-up for the indicators
BOOK_FROM = "2025-12-01"           # ob200 for every day since (ob500 before 21.08.2025)
DAY_MS = 86_400_000


def shard_of(symbol: str) -> int:
    if symbol in HEAVY:
        return HEAVY.index(symbol)
    return len(HEAVY) + zlib.crc32(symbol.encode()) % (SHARDS - len(HEAVY))


def _f(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def median_turnover(relay, symbol: str, today_ms: int) -> tuple[float, int]:
    """Median quote turnover of the last 30 complete UTC days and the number of such days."""
    res = relay.get("/v5/market/kline", {"category": "linear", "symbol": symbol, "interval": "D", "limit": 32})
    rows = [r for r in res.get("list") or [] if int(r[0]) < today_ms]
    vals = [_f(r[6]) for r in sorted(rows, key=lambda r: int(r[0]))[-30:]]
    return (statistics.median(vals) if vals else 0.0), len(vals)


def build(relay, instruments: list[dict], now_ms: int) -> dict:
    today = now_ms // DAY_MS * DAY_MS
    tick = {}
    for x in relay.get("/v5/market/tickers", {"category": "linear"}).get("list") or []:
        tick[x.get("symbol")] = _f(x.get("turnover24h"))
    crypto, tradfi, seen = [], [], set()
    for it in instruments:
        sym, base = str(it.get("symbol") or ""), str(it.get("baseCoin") or "")
        if it.get("contractType") != "LinearPerpetual" or it.get("quoteCoin") != "USDT" or it.get("settleCoin") != "USDT" \
                or it.get("status") != "Trading" or it.get("isPreListing") or not sym or sym in seen:
            continue
        if base.upper() in STABLE or any(x in base.upper() for x in ("BULL", "BEAR")):
            continue
        seen.add(sym)
        kind = tradfi_kind(it)
        row = {"symbol": sym, "pair": pair_of(base), "base": base, "kind": kind or "crypto",
               "launch": int(_f(it.get("launchTime"))), "turnover24h": round(tick.get(sym, 0.0))}
        (tradfi if kind else crypto).append(row)
    crypto.sort(key=lambda r: -r["turnover24h"])
    cands = crypto[:CANDIDATES] + tradfi
    for r in cands:
        try:
            med, nd = median_turnover(relay, r["symbol"], today)
        except RuntimeError as e:
            log.warning("kline %s: %s", r["symbol"], e)
            med, nd = 0.0, 0
        r["turnover30"], r["days30"] = round(med), nd
    pick = lambda rows, n: sorted((r for r in rows if r.get("days30", 0) >= 20), key=lambda r: -r["turnover30"])[:n]  # noqa: E731
    assets = pick(crypto[:CANDIDATES], N_CRYPTO) + pick(tradfi, N_TRADFI)
    for i, r in enumerate(sorted(assets, key=lambda r: -r["turnover30"])):
        r["rank"] = i + 1
        r["shard"] = shard_of(r["symbol"])
    assets.sort(key=lambda r: r["rank"])
    return {"created": now_ms, "assets": assets, "n_crypto": sum(r["kind"] == "crypto" for r in assets),
            "n_tradfi": sum(r["kind"] != "crypto" for r in assets), "shards": SHARDS,
            "rule": f"top {N_CRYPTO} crypto + top {N_TRADFI} TradFi by the median daily turnover of the last 30 complete days"}


def _months(a: datetime, b: datetime) -> list[tuple[str, str]]:
    out, cur = [], a.replace(day=1)
    while cur <= b:
        nxt = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
        lo, hi = max(cur, a), min(nxt - timedelta(days=1), b)
        out.append((lo.strftime("%Y-%m-%d"), hi.strftime("%Y-%m-%d")))
        cur = nxt
    return out


def units(doc: dict, now_ms: int) -> dict[int, list[str]]:
    """Per shard the command lines of `screener/flowdata.js` (trades first, then the book; newest months first so a
    cut-off run still has the recent data)."""
    yday = datetime.fromtimestamp(now_ms / 1000, UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    out: dict[int, list[str]] = {s: [] for s in range(SHARDS)}
    book: dict[int, list[str]] = {s: [] for s in range(SHARDS)}
    for r in doc["assets"]:
        launch = datetime.fromtimestamp(max(r.get("launch") or 0, 0) / 1000, UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        t0 = max(yday - timedelta(days=TRADES_DAYS - 1), launch)
        b0 = max(datetime.fromisoformat(BOOK_FROM).replace(tzinfo=UTC), launch)
        s = r["shard"]
        for lo, hi in reversed(_months(t0, yday)):
            out[s].append(f"trades --symbol {r['symbol']} --from {lo} --to {hi} --first {t0.strftime('%Y-%m-%d')}")
        for lo, hi in reversed(_months(b0, yday)):
            book[s].append(f"book --symbol {r['symbol']} --from {lo} --to {hi}")
    return {s: out[s] + book[s] for s in range(SHARDS)}
