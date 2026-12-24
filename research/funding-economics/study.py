"""Reproduce the dated Demo attribution and the registered Bybit funding study."""
from __future__ import annotations

import argparse
import calendar
import gzip
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from statistics import mean
from urllib.parse import urlencode
from urllib.request import urlopen

from aitrader.research.control_lab import (
    HOUR,
    PERP_FEE,
    SLIP,
    DataUnavailable,
    bars_from_rows,
    replay_hedge,
)

BASE = "https://api.bytick.com/v5/market/kline"
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
DEMO_REVISION = "6512c58ff29c61a17b7a15646601a8a016da3920"
CONTRIBUTIONS = ("funding", "basis", "fees", "slippage", "return", "stress_return")
MAINTENANCE = 0.005


def ms(year, month, day=1):
    return calendar.timegm((year, month, day, 0, 0, 0)) * 1000


def iso(stamp):
    return datetime.fromtimestamp(stamp / 1000, UTC).isoformat()


# Calendar windows remain identical for all instruments and cost cases.
MONTHS = [ms(y, m) for y, start, stop in ((2025, 6, 13), (2026, 1, 13)) for m in range(start, stop)]
START, END = MONTHS[0], MONTHS[-1]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def request(symbol, category, start, end):
    url = BASE + "?" + urlencode({"symbol": symbol, "category": category, "interval": 60,
                                 "start": start, "end": end - 1, "limit": 1000})
    for attempt in range(4):
        try:
            with urlopen(url, timeout=25) as response:
                data = json.load(response)
            result = data["result"]
            if data["retCode"] or result["symbol"] != symbol or result["category"] != category:
                raise ValueError(f"Bybit returned {data['retCode']} {data['retMsg']}")
            return result["list"]
        except (OSError, ValueError, KeyError):
            if attempt == 3:
                raise
            time.sleep(attempt + 1)


def capture(out, symbol, category, start, end):
    keys = range(start, end, HOUR)
    rows = []
    for left in range(start, end, 1000 * HOUR):
        right = min(end, left + 1000 * HOUR)
        page = request(symbol, category, left, right)
        if any(not left <= int(row[0]) < right for row in page):
            raise DataUnavailable(f"{symbol} {category}: out-of-range kline")
        rows.extend(page)
    rows.sort(key=lambda row: int(row[0]))
    bars = bars_from_rows(rows, HOUR)
    missing = [iso(t) for t in keys if t not in bars]
    file = f"{symbol}-{category}.json.gz"
    raw = json.dumps(rows, separators=(",", ":")).encode() + b"\n"
    packed = gzip.compress(raw, mtime=0)
    (out / file).write_bytes(packed)
    return {"file": file, "symbol": symbol, "category": category, "expected": len(keys),
            "observed": len(rows), "start": iso(start), "until_exclusive": iso(end),
            "missing": missing, "sha256": sha(packed), "json_sha256": sha(raw)}


def collect(out):
    out.mkdir()
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [(symbol, pool.submit(capture, out, symbol, "spot", START, END + HOUR),
                 pool.submit(capture, out, symbol, "linear", END, END + HOUR)) for symbol in SYMBOLS]
        data = {symbol: {"spot": spot.result(), "end_perp": linear.result()} for symbol, spot, linear in jobs}
    write(out / "source.json", {"retrieved_at": datetime.now(UTC).isoformat(), "endpoint": BASE,
                                "interval_minutes": 60, "markets": data})


def load(root, spec):
    packed = (root / spec["file"]).read_bytes()
    raw = gzip.decompress(packed)
    if sha(packed) != spec["sha256"] or sha(raw) != spec["json_sha256"]:
        raise DataUnavailable(f"SHA-256 mismatch: {spec['file']}")
    return json.loads(raw)


def demo(path):
    raw = path.read_bytes()
    original = json.loads(raw)
    rows = original["execution"]["trades"]
    assert len(rows) == original["closed"]
    as_money = lambda n: Decimal(str(n))  # noqa: E731
    base = as_money(original["base"])

    def stats(sample):
        pnl = [as_money(x["pnl"]) for x in sample]
        gain = sum(p for p in pnl if p > 0)
        loss = -sum(p for p in pnl if p < 0)
        return {"n": len(sample), "pnl": float(sum(pnl)), "pct_base": float(sum(pnl) / base * 100),
                "gross_profit": float(gain), "gross_loss": float(loss), "pf": float(gain / loss) if loss else None}

    all_stats = stats(rows)
    assert abs(all_stats["pnl"] - original["pnl"]) <= 0.011
    winners = sorted((t for t in rows if t["pnl"] > 0), key=lambda t: (-t["pnl"], t["trade_id"]))
    top = winners[0]
    return {"revision": DEMO_REVISION, "source_sha256": sha(raw), "since": original["since"], "until": original["until"],
            "starting_equity": original["base"], "all": all_stats,
            "largest_gain": {k: top[k] for k in ("coin", "side", "trade_id", "closed", "pnl")},
            "largest_share_net": top["pnl"] / all_stats["pnl"] if all_stats["pnl"] > 0 else None,
            "largest_share_gross": top["pnl"] / all_stats["gross_profit"],
            "without_top": stats([t for t in rows if t["trade_id"] != top["trade_id"]]),
            "without_top_two": stats([t for t in rows if t["trade_id"] not in {w["trade_id"] for w in winners[:2]}]),
            "without_uma": stats([t for t in rows if t["coin"] != "UMA"])}


def month(spot, perp, mark, rates, start, end):
    for which, series in (("spot", spot), ("perp", perp)):
        if any(t not in series for t in range(start, end + HOUR, HOUR)):
            raise DataUnavailable(f"gap in {which} prices")
    values = replay_hedge(spot, perp, mark, rates, start, end)
    funding = 0.0
    worst_margin = float("inf")
    entry = perp[start].open
    cash = entry * (1 - 2 * PERP_FEE)
    fill = entry * (1 - 2 * SLIP)
    for t in range(start, end, HOUR):
        if t != start and t in rates:
            funding += mark[t - HOUR].close * rates[t]
        high = mark[t].high
        equity = cash + funding + fill - high
        worst_margin = min(worst_margin, equity - MAINTENANCE * high)
    if worst_margin <= 0:
        raise DataUnavailable("short collateral falls below modeled maintenance", "margin_buffer")
    return {**values, "min_short_buffer_as_entry_notional": worst_margin / entry}


def summarize(rows):
    if not rows or any(r["status"] != "ok" for r in rows):
        return {"months": len(rows), "complete": sum(r["status"] == "ok" for r in rows)}
    best = max(rows, key=lambda r: r["return"])
    worst = min(rows, key=lambda r: r["return"])
    return {**{key: sum(r[key] for r in rows) for key in CONTRIBUTIONS},
            "months": len(rows), "complete": len(rows),
            "positive_months": sum(r["return"] > 0 for r in rows),
            "positive_stress_months": sum(r["stress_return"] > 0 for r in rows),
            "worst_month": worst["month"], "worst_return": worst["return"],
            "best_month": best["month"], "best_return": best["return"],
            "without_best": sum(r["return"] for r in rows if r is not best)}


def study(source, native, demo_path, out):
    source_index = json.loads((source / "source.json").read_bytes())
    frozen = json.loads((native / "snapshot.json").read_bytes())
    markets = {}
    for symbol, sources in source_index["markets"].items():
        spot = bars_from_rows(load(source, sources["spot"]), HOUR)
        feeds = frozen["markets"][symbol]["feeds"]
        trade = load(native / "snapshot", feeds["trade"])
        perp = bars_from_rows(trade + load(source, sources["end_perp"]), HOUR)
        mark = bars_from_rows(load(native / "snapshot", feeds["mark"]), HOUR)
        rates = {int(t): float(rate) for t, rate in load(native / "snapshot", feeds["funding"])}
        rows = []
        for start, end in zip(MONTHS, MONTHS[1:], strict=False):
            label = iso(start)[:7]
            try:
                value = month(spot, perp, mark, rates, start, end)
            except DataUnavailable as error:
                rows.append({"month": label, "status": error.code, "reason": str(error)})
            else:
                rows.append({"month": label, "status": "ok", **value})
        markets[symbol] = {"summary": summarize(rows), "rows": rows}
    portfolio = []
    for group in zip(*(m["rows"] for m in markets.values()), strict=True):
        label = group[0]["month"]
        assert all(r["month"] == label for r in group)
        if any(r["status"] != "ok" for r in group):
            portfolio.append({"month": label, "status": "incomplete"})
        else:
            portfolio.append({"month": label, "status": "ok", **{key: mean(r[key] for r in group) for key in CONTRIBUTIONS}})
    write(out, {"from": iso(START), "to": iso(END), "demo": demo(demo_path),
                "markets": markets, "portfolio": {"summary": summarize(portfolio), "rows": portfolio}})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    fetch_parser = sub.add_parser("fetch")
    fetch_parser.add_argument("out", type=Path)
    result_parser = sub.add_parser("analyze")
    for name in ("source", "native", "demo", "out"):
        result_parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.command == "fetch":
        collect(args.out)
    else:
        study(args.source, args.native, args.demo, args.out)
