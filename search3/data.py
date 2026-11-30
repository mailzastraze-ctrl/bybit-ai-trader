"""2h candles and funding of every crypto USDT perpetual from its launch (closed contracts included where Bybit
still serves them), the panel the grid reads, and the data inventory (step 0 of the protocol).

Cache per shard (`PAIR__2h.json` t/o/h/l/c/v, `PAIR__funding.json` t/r – the universe screen's formats), filled
incrementally through the live server's EU relay; a closed contract is fetched once."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np

from aitrader.research.universe import DAY_MS, merge_funding, merge_rows, series_file

log = logging.getLogger("search3.data")

SHARDS = 16
IV = 120 * 60_000
NO_LAUNCH_DAYS = 2600            # a contract without a launch time: from ~7 years back


def download_2h(relay, coin: dict, folder: Path, now_ms: int) -> int:
    f = folder / series_file(coin["pair"], "2h")
    old = json.loads(f.read_text()) if f.exists() else None
    since = int(coin.get("launch") or 0) or now_ms - NO_LAUNCH_DAYS * DAY_MS
    start = since
    if old and old.get("t"):
        start = max(start, int(old["t"][-1]) + IV)
    last_closed = (now_ms // IV) * IV - IV
    rows: list[list] = []
    s = (start // IV) * IV
    while s <= last_closed:
        e = min(s + 999 * IV, last_closed)
        res = relay.get("/v5/market/kline", {"category": "linear", "symbol": coin["symbol"], "interval": "120",
                                              "start": s, "end": e, "limit": 1000})
        page = res.get("list") or []
        rows += page
        if not page and rows and coin.get("status") != "Trading":
            break                                  # a closed contract: nothing after its last candle
        s = e + IV
    if not rows and old:
        return len(old["t"])
    d = merge_rows(old, [r for r in rows if int(r[0]) <= last_closed], 0)
    if not d["t"]:
        return 0
    folder.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, separators=(",", ":")))
    return len(d["t"])


def download_funding(relay, coin: dict, folder: Path, now_ms: int, max_pages: int = 300) -> int:
    f = folder / series_file(coin["pair"], "funding")
    old = json.loads(f.read_text()) if f.exists() else None
    since = int(coin.get("launch") or 0) or now_ms - NO_LAUNCH_DAYS * DAY_MS
    stop = max(since, int(old["t"][-1]) + 1 if old and old.get("t") else 0)
    rows, end = [], now_ms
    for _ in range(max_pages):
        res = relay.get("/v5/market/funding/history", {"category": "linear", "symbol": coin["symbol"], "endTime": end, "limit": 200})
        page = res.get("list") or []
        if not page:
            break
        rows += page
        first = min(int(x["fundingRateTimestamp"]) for x in page)
        if first <= stop or len(page) < 200:
            break
        end = first - 1
    d = merge_funding(old, rows, 0)
    folder.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, separators=(",", ":")))
    return len(d["t"])


def refresh_shard(relay, doc: dict, shard: int, folder: Path, now_ms: int) -> dict:
    coins = [c for c in doc["coins"] if c["shard"] == shard]
    done = {"shard": shard, "coins": len(coins), "series": 0, "failed": [], "empty": [], "first": {}}
    for c in coins:
        f2 = folder / series_file(c["pair"], "2h")
        if c["status"] != "Trading" and f2.exists():
            n = 1
        else:
            try:
                n = download_2h(relay, c, folder, now_ms)
            except Exception as e:  # noqa: BLE001
                done["failed"].append(f"{c['symbol']} 2h")
                log.warning("%s 2h: %s", c["symbol"], e)
                n = 0
            if n:
                try:
                    download_funding(relay, c, folder, now_ms)
                except Exception as e:  # noqa: BLE001 – without funding the engine leaves the cost out
                    done["failed"].append(f"{c['symbol']} funding")
                    log.warning("%s funding: %s", c["symbol"], e)
        if not n:
            done["empty"].append(c["symbol"])
            continue
        done["series"] += 1
        try:
            t = json.loads(f2.read_text())["t"]
            done["first"][c["pair"]] = [int(t[0]), int(t[-1]), len(t)]
        except (OSError, ValueError, KeyError, IndexError):
            pass
    keep = {series_file(c["pair"], k) for c in coins for k in ("2h", "funding")}
    for f in folder.glob("*__*.json"):
        if f.name not in keep:
            f.unlink()
    return done


# ---------------------------------------------------------------------------- panel (grid input)
def build_panel(caches: list[Path], listing: dict, out: Path, now_ms: int, ext_ms: int, val_days: int, sealed_days: int,
                min_days: int = 180) -> dict:
    """Every coin's 2h candles in one binary file (t float64, o/h/l/c/v float32 per coin) + funding + the day axis and
    the grid's periods (day indices): external [start, ext), search [ext, T − val − sealed), validation, sealed (T =
    the last complete UTC day)."""
    files = {}
    for d in caches:
        for f in Path(d).glob("*__2h.json"):
            files[f.name] = f
    rows, fund = [], {}
    for c in sorted(listing["coins"], key=lambda x: x["symbol"]):
        f = files.get(series_file(c["pair"], "2h"))
        if not f:
            continue
        d = json.loads(f.read_text())
        if len(d.get("t") or []) < 12 * 30 or d["t"][0] > now_ms - min_days * DAY_MS:
            continue
        rows.append((c, d))
        ff = f.with_name(series_file(c["pair"], "funding"))
        if ff.exists():
            try:
                fund[c["pair"]] = json.loads(ff.read_text())
            except ValueError:
                pass
    out.mkdir(parents=True, exist_ok=True)
    coins, off = [], 0
    last = max(int(d["t"][-1]) for _, d in rows) + IV if rows else now_ms
    day0 = min(int(d["t"][0]) for _, d in rows) // DAY_MS if rows else now_ms // DAY_MS
    t_day = last // DAY_MS - 1                     # the last complete UTC day
    nd = t_day - day0 + 1
    with (out / "panel.bin").open("wb") as fh:
        for c, d in rows:
            n = len(d["t"])
            blk = np.asarray(d["t"], dtype=np.float64).tobytes() + b"".join(
                np.asarray(d[k], dtype=np.float32).tobytes() for k in ("o", "h", "l", "c", "v"))
            pad = (-len(blk)) % 8
            fh.write(blk + b"\0" * pad)
            coins.append({"pair": c["pair"], "symbol": c["symbol"], "status": c["status"], "n": n, "off": off, "first": int(d["t"][0]),
                          "last": int(d["t"][-1])})
            off += len(blk) + pad
    ext = ext_ms // DAY_MS - day0
    sealed0 = nd - sealed_days
    val0 = sealed0 - val_days
    periods = {"external": [0, ext], "search": [ext, val0], "validation": [val0, sealed0], "sealed": [sealed0, nd]}
    meta = {"coins": coins, "day0": int(day0), "nd": int(nd), "end_ms": int(last), "periods": periods}
    (out / "panel.json").write_text(json.dumps(meta))
    (out / "panel_fund.json").write_text(json.dumps(fund, separators=(",", ":")))
    return meta


def inventory(firsts: dict[str, list[int]], statuses: dict[str, str], dates: list[int], now_ms: int) -> list[dict]:
    """Per date: contracts whose 2h candles really cover ≥ 900 and ≥ 180 days before it and that still traded then."""
    out = []
    for a in dates:
        n900 = n180 = 0
        for first, last, _n in firsts.values():
            if first > a or last < a - 2 * DAY_MS:
                continue
            if first <= a - 900 * DAY_MS:
                n900 += 1
            if first <= a - 180 * DAY_MS:
                n180 += 1
        out.append({"date": int(a), "coins_900d": n900, "coins_180d": n180})
    return out
