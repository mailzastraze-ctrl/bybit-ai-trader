"""Research-only incremental acquisition for the frozen shadow book.

Previous-run native artifacts are a seed, never evidence of a current endpoint.
Each pair retains its fixed launch/anchor, validates its seed and fetches only
new closed candles and settled funding. A missing or invalid seed is rebuilt.
"""
import json
import math
import os
import sys
from pathlib import Path

H = 3_600_000
D = 24 * H
ANCHOR = 1_735_689_600_000


def load(p):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {}


def prefix(pair):
    return pair.replace("/", "_").replace(":", "_") + "__"


def file(folder, pair, kind):
    return folder / (prefix(pair) + kind + ".json")


def prune(folder, pairs):
    allowed = {file(folder, p, k) for p, recipes in pairs.items()
               for k in {"1h", "meta", "funding", "error", "seed"} | {c["timeframe"] for c in recipes}
               | {c["id"] + "-atlas" for c in recipes if c.get("strategy") == "atlas_frozen"}}
    for p in folder.glob("*.json"):
        if p not in allowed:
            p.unlink()


def valid_series(d, step, old_end):
    try:
        ts = d["t"]
        return (bool(ts) and ts[0] % step == 0 and ts[-1] + step == old_end // step * step
                and all(b - a == step for a, b in zip(ts, ts[1:]))
                and all(len(d[k]) == len(ts) for k in "ohlcv"))
    except (KeyError, TypeError, IndexError):
        return False


def valid_funding(d, launch, end):
    try:
        ts, rates = d["t"], d["r"]
        return (bool(ts) and len(ts) == len(rates) and launch <= ts[0] <= launch + 2 * D
                and end - D <= ts[-1] < end and all(0 < b - a <= D for a, b in zip(ts, ts[1:]))
                and all(math.isfinite(x) for x in rates))
    except (KeyError, TypeError, IndexError, ValueError):
        return False


def prepare_seed(folder, pair, launch, end, tfset, intervals):
    """Remove only untrusted seed files. A changed launch/anchor invalidates all."""
    meta = load(file(folder, pair, "meta")) or load(file(folder, pair, "seed"))
    old_end = meta.get("end")
    if (meta.get("launch") != launch or not isinstance(old_end, int)
            or old_end % H or old_end > end):
        for p in folder.glob(prefix(pair) + "*.json"):
            p.unlink()
        return
    coverage = meta.get("coverage") or {}
    for tf in tfset:
        p = file(folder, pair, tf)
        series = load(p)
        cov = coverage.get(tf) or {}
        if (not cov.get("usable") or not valid_series(series, intervals[tf] * 60_000, old_end)
                or cov.get("first") != series["t"][0] or cov.get("last") != series["t"][-1]):
            p.unlink(missing_ok=True)
    p = file(folder, pair, "funding")
    if not valid_funding(load(p), launch, old_end):
        p.unlink(missing_ok=True)


def funding_rows(relay, symbol, launch, end, old):
    """Paginate backwards only until the last settled cached observation.

    Require overlap with the old endpoint; detect a rewritten historical rate
    or previously missing event rather than silently altering recorded history.
    """
    prev = dict(zip(old.get("t", []), old.get("r", [])))
    last = max(prev, default=None)
    rates, cursor, overlap = [], end - 1, last is None
    while cursor >= launch:
        page = relay.get("/v5/market/funding/history",
                         {"category": "linear", "symbol": symbol, "endTime": cursor, "limit": 200}).get("list", [])
        if not page:
            break
        times = [int(x["fundingRateTimestamp"]) for x in page]
        if max(times) > cursor or min(times) - 1 >= cursor:
            raise ValueError("non-progressing or future funding cursor")
        for x, t in zip(page, times):
            if t < launch:
                continue
            rate = float(x["fundingRate"])
            if last is not None and t <= last:
                if t in prev:
                    if prev[t] != rate:
                        raise ValueError("cached funding revision")
                    if t == last:
                        overlap = True
                elif t >= min(prev):
                    raise ValueError("cached funding gap")
            else:
                rates.append(x)
        cursor = min(times) - 1
        if (last is not None and cursor < last) or len(page) < 200:
            break
    if not overlap:
        raise ValueError("funding seed has no verified overlap")
    return rates


def repair_gaps(relay, coin, tf, folder, end, *, max_requests=30):
    """Refetch exact missing closed intervals. Never impute prices or turnover."""
    from aitrader.research import universe as U
    step = U.TIMEFRAMES[tf] * 60_000
    p = file(folder, coin["pair"], tf)
    old = load(p)
    ts = old.get("t") or []
    if not ts:
        return
    expected = end // step * step - step
    ranges = [(a + step, b - step) for a, b in zip(ts, ts[1:]) if b - a > step]
    if ts[-1] < expected:
        ranges.append((ts[-1] + step, expected))
    rows = []
    requests = 0
    for low, high in ranges:
        while low <= high and requests < max_requests:
            upper = min(high, low + 999 * step)
            result = relay.get("/v5/market/kline", {"category": "linear", "symbol": coin["symbol"],
                               "interval": str(U.TIMEFRAMES[tf]), "start": low, "end": upper, "limit": 1000})
            rows.extend(r for r in result.get("list", []) if low <= int(r[0]) <= upper)
            low = upper + step
            requests += 1
    if rows:
        U._write_series(p, U.merge_rows(old, rows, ts[0]))


def atlas_candles(relay, coin, folder, end):
    """Native 15m with exact quote turnover. Incremental overlap and closed bars only."""
    from aitrader.research import universe as U
    step = 900000
    p = file(folder, coin["pair"], "15m")
    old = load(p)
    ts = old.get("t") or []
    if len(old.get("q", [])) != len(ts):
        old, ts = {}, []
    start = max(coin["launch"] // step * step, ts[-1] + step if ts else 0)
    last = end // step * step - step
    rows = []
    while start <= last:
        high = min(start + 999 * step, last)
        page = relay.get("/v5/market/kline", {"category": "linear", "symbol": coin["symbol"],
                         "interval": "15", "start": start, "end": high, "limit": 1000})
        rows.extend(r for r in page.get("list", []) if start <= int(r[0]) <= high and len(r) >= 7)
        start = high + step
    quotes = dict(zip(ts, old.get("q", [])))
    quotes.update({int(r[0]): float(r[6]) for r in rows})
    result = U.merge_rows(old, rows, coin["launch"] // step * step)
    result["q"] = [quotes[t] for t in result["t"]]
    if not valid_series(result, step, end) or not all(math.isfinite(q) and q >= 0 for q in result["q"]):
        raise ValueError("Atlas: incomplete 15m candle/turnover history")
    U._write_series(p, result)


def atlas_signals(folder, pair, recipe):
    import pandas as pd
    from aitrader.families import atlas
    from aitrader.research import universe as U
    r = next(x for x in atlas.RECIPES if x.id == recipe["id"])
    data = load(file(folder, pair, "15m"))
    df = pd.DataFrame({long: data[short] for short, long in zip("ohlcvq",
         ("open", "high", "low", "close", "volume", "quote"))})
    df["date"] = pd.to_datetime(data["t"], unit="ms", utc=True)
    sig = atlas.recipe_signals(df, r)
    U._write_series(file(folder, pair, r.id + "-atlas"), {
        "t": data["t"], "sig": sig["sig"].astype(bool).tolist(), "side": r.side,
        "atr": [float(a) if math.isfinite(a) else None for a in sig["atr"]]})

def fetch(shard, n):
    from aitrader.research import universe as U

    relay = U.Relay(os.environ["LAB_SERVER"], os.environ["GITHUB_RUN_ID"])
    U.TIMEFRAMES.update({"15m": 15, "1h": 60, "1d": 1440})
    inv = json.loads(Path("work/inventory.json").read_text())
    pairs, full, end = inv["pairs"], set(inv.get("full") or []), inv["end"]
    folder, results = Path("work/native"), Path("work/results")
    folder.mkdir(parents=True, exist_ok=True)
    results.mkdir(parents=True, exist_ok=True)
    retry = Path("work/retry-pairs.json")
    selected = sorted(set(json.loads(retry.read_text())) & set(pairs)) if retry.exists() else sorted(pairs)
    mine = selected[shard::n]
    if not retry.exists():
        prune(folder, {p: pairs[p] for p in mine})
    for pair in mine:
        err = results / (pair.split("/")[0] + ".error.json")
        try:
            symbol = pair.split("/")[0] + "USDT"
            rows = relay.get("/v5/market/instruments-info", {"category": "linear", "symbol": symbol}).get("list", [])
            row = next(x for x in rows if x.get("symbol") == symbol and x.get("contractType") == "LinearPerpetual"
                       and x.get("quoteCoin") == "USDT")
            launch = int(row.get("launchTime") or 0)
            if launch and pair not in full:
                launch = max(launch, ANCHOR)
            if not launch or end - launch < 120 * D:
                raise ValueError("launch missing or history too short")
            U.HISTORY_DAYS = math.ceil((end - launch) / D) + 2
            coin = {"pair": pair, "symbol": symbol, "launch": launch}
            tfset = sorted({c["timeframe"] for c in pairs[pair]} | {"1h"})
            prepare_seed(folder, pair, launch, end, tfset, U.TIMEFRAMES)
            coverage = {}
            for tf in tfset:
                try:
                    atlas_recipes = [c for c in pairs[pair] if c.get("strategy") == "atlas_frozen"]
                    if tf == "15m" and atlas_recipes:
                        atlas_candles(relay, coin, folder, end)
                        for recipe in atlas_recipes:
                            atlas_signals(folder, pair, recipe)
                    else:
                        U.download(relay, coin, tf, folder, end)
                        repair_gaps(relay, coin, tf, folder, end)
                    series = load(file(folder, pair, tf))
                    step = U.TIMEFRAMES[tf] * 60_000
                    if not valid_series(series, step, end) or len(series["t"]) <= 500:
                        raise ValueError("incomplete/gapped candle history")
                    ts = series["t"]
                    coverage[tf] = {"usable": True, "first": ts[0], "last": ts[-1],
                                    "launchGapMs": max(0, ts[0] - launch), "fromLaunch": ts[0] <= launch + 2 * step}
                except Exception as exc:
                    coverage[tf] = {"usable": False, "error": str(exc)}
                    print("TIMEFRAME UNAVAILABLE", pair, tf, str(exc), flush=True)
            if not any(x["usable"] for x in coverage.values()):
                raise ValueError("no continuous usable timeframe")
            old = load(file(folder, pair, "funding"))
            rates = funding_rows(relay, symbol, launch, end, old)
            funding = U.merge_funding(old, rates, launch)
            if not valid_funding(funding, launch, end):
                raise ValueError("incomplete funding")
            U._write_series(file(folder, pair, "funding"), funding)
            tiers = relay.get("/v5/market/risk-limit", {"category": "linear", "symbol": symbol}).get("list", [])
            tiers = sorted([[float(x["riskLimitValue"]), float(x["maintenanceMargin"]) * 100, float(x["maxLeverage"])]
                            for x in tiers if x.get("symbol") == symbol])
            if not tiers:
                raise ValueError("missing risk tiers")
            U._write_series(file(folder, pair, "meta"), {"launch": launch, "end": end, "symbol": symbol,
                            "tiers": tiers, "coverage": coverage, "qty": row.get("lotSizeFilter") or {}})
            err.unlink(missing_ok=True)
            file(folder, pair, "error").unlink(missing_ok=True)
            file(folder, pair, "seed").unlink(missing_ok=True)
            print("DATA OK", pair, tfset, "funding appended", len(rates), flush=True)
        except Exception as exc:
            print("DATA FAIL", pair, str(exc), flush=True)
            error = {"pair": pair, "error": str(exc), "end": end}
            err.write_text(json.dumps(error))
            U._write_series(file(folder, pair, "error"), error)
            # Never allow metadata from a previous run to masquerade as current.
            current = file(folder, pair, "meta")
            if current.exists():
                current.replace(file(folder, pair, "seed"))


if __name__ == "__main__":
    fetch(int(sys.argv[1]), int(sys.argv[2]))
