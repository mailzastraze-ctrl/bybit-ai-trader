"""Native, closed Bybit perpetual candles and funding for monthly Demo replays."""

from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path

import requests

from aitrader.research.universe import merge_funding, merge_rows, series_file, tradfi_kind
from aitrader.util import write_json_atomic

TIMEFRAMES = {"15m": 15, "1h": 60, "2h": 120, "4h": 240, "6h": 360, "12h": 720}
BYTICK_PUBLIC = "https://api.bytick.com"


class BybitMarket:
    def __init__(self, session=None):
        self.session = session or requests.Session()
        self.last_request = 0.0

    def get(self, resource: str, **params) -> list:
        for attempt in range(4):
            # Research shares the public traffic budget with the trading process.
            time.sleep(max(0.0, 0.2 - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            try:
                reply = self.session.get(f"{BYTICK_PUBLIC}/v5/market/{resource}", params={
                    "category": "linear", **params
                }, timeout=(6, 20))
                if reply.status_code not in {429, 500, 502, 503, 504}:
                    reply.raise_for_status()
                    body = reply.json()
                    if body.get("retCode") == 0:
                        result = body["result"]
                        if "symbol" in result and result["symbol"] != params.get("symbol"):
                            raise ValueError(f"{resource}: wrong market in reply")
                        return result["list"]
                    if body.get("retCode") not in {10006, 10018}:
                        raise ValueError(f"{resource}: {body.get('retCode')} {body.get('retMsg')}")
            except (requests.ConnectionError, requests.Timeout):
                if attempt == 3:
                    raise
            time.sleep(1 + 2 * attempt)
        raise RuntimeError(f"{resource}: Bybit unavailable")

    def instrument(self, pair: str) -> dict:
        if not re.fullmatch(r"[A-Z0-9]+/USDT:USDT", pair) or pair.startswith("LIT/"):
            raise ValueError(f"{pair}: unsupported contract identity")
        base = pair.split("/")[0]
        symbol = base + "USDT"
        for x in self.get("instruments-info", symbol=symbol):
            if (x.get("symbol"), x.get("baseCoin"), x.get("settleCoin"), x.get("contractType"), x.get("status")) == (
                symbol, base, "USDT", "LinearPerpetual", "Trading"
            ) and not tradfi_kind(x) and int(x.get("launchTime") or 0) > 0:
                return x
        raise ValueError(f"{pair}: no trading native perpetual")

    def candles(self, inst: dict, minutes: int, cutoff: int, old=None) -> dict:
        step = minutes * 60_000
        launch = int(inst["launchTime"])
        start = (launch // step) * step
        rows = []
        end = (cutoff // step) * step - step
        if old and old["t"]:
            start = max(start, old["t"][-1] + step)
        while start <= end:
            high = min(start + 999 * step, end)
            batch = self.get("kline", symbol=inst["symbol"], interval=str(minutes), start=start, end=high, limit=1000)
            rows.extend(row for row in batch if start <= int(row[0]) <= high)
            start = high + step
        data = merge_rows(old, rows, launch // step * step)
        keys = ("t", "o", "h", "l", "c", "v")
        good = all(0 < low <= min(open_, close) <= max(open_, close) <= high and volume >= 0
                   and all(math.isfinite(x) for x in (low, open_, close, high, volume))
                   for _, open_, high, low, close, volume in zip(*(data[k] for k in keys), strict=True))
        t = data["t"]
        if (not t or t[-1] != end or t[0] % step or not good):
            raise ValueError(f"candle coverage for {inst['symbol']} {minutes}m: "
                             f"{len(t)} rows, first={t[:1]}, last={t[-1:]}, expected={launch}…{end}")
        return data

    def funding(self, inst: dict, cutoff: int, old=None) -> dict:
        launch = int(inst["launchTime"])
        stop = max(launch, old["t"][-1] + 1 if old and old["t"] else launch)
        end = cutoff - 1
        rows = []
        while end >= stop:
            batch = self.get("funding/history", symbol=inst["symbol"], endTime=end, limit=200)
            if not batch:
                break
            times = [int(x["fundingRateTimestamp"]) for x in batch]
            if max(times) > end:
                raise ValueError("funding cursor did not progress")
            rows.extend(x for x in batch if launch <= int(x["fundingRateTimestamp"]) < cutoff)
            end = min(times) - 1
        data = merge_funding(old, rows, launch)
        ts, rates = data["t"], data["r"]
        gaps = [b - a for a, b in zip(ts, ts[1:], strict=False)]
        # Bybit may change the settlement frequency. Reject gaps beyond the eight-hour
        # standard plus timestamp tolerance and isolated gaps in an unchanged cadence.
        max_gap = 8 * 3_600_000 + 60_000
        if not ts or cutoff - ts[-1] > max_gap or not all(math.isfinite(x) for x in rates):
            raise ValueError(f"funding coverage for {inst['symbol']}: {len(ts)} points, "
                             f"first={ts[:1]}, last={ts[-1:]}")
        data["gaps"] = [ts[i + 1] for i, gap in enumerate(gaps)
                        if gap > max_gap or (0 < i < len(gaps) - 1
                        and abs(gaps[i - 1] - gaps[i + 1]) <= 60_000
                        and min(gaps[i - 1], gaps[i + 1]) + 60_000 < gap)]
        return data

    def history(self, pair: str, frames: list[str], cutoff: int, cache: Path, leverage: float) -> dict:
        inst = self.instrument(pair)
        symbol = inst["symbol"]
        tiers = [x for x in self.get("risk-limit", symbol=symbol)
                 if x.get("symbol") == symbol and float(x["maxLeverage"]) >= leverage]
        if not tiers:
            raise ValueError(f"{pair}: no compatible maintenance-margin tier")
        mmr = max(float(x["maintenanceMargin"]) for x in tiers)
        if not 0 < mmr < 1 / leverage:
            raise ValueError(f"{pair}: invalid maintenance margin")
        cache.mkdir(parents=True, exist_ok=True)

        def save(tf, obtain):
            path = cache / series_file(pair, tf)
            old = json.loads(path.read_text()) if path.exists() else None
            if old and old["t"] and old["t"][-1] >= cutoff:
                count = sum(t < cutoff for t in old["t"])
                old = {key: values[:count] for key, values in old.items() if key != "gaps"}
            result = obtain(old)
            write_json_atomic(path, result)
            return result

        result = {"funding": save("funding", lambda old: self.funding(inst, cutoff, old)), "candles": {},
                  "launch": int(inst["launchTime"]), "source": BYTICK_PUBLIC, "maintenance": mmr,
                  "tiers": sorted([float(t["riskLimitValue"]), float(t["maintenanceMargin"]) * 100,
                                   float(t["maxLeverage"])] for t in tiers),
                  "qty_step": float(inst["lotSizeFilter"]["qtyStep"]),
                  "min_qty": float(inst["lotSizeFilter"]["minOrderQty"])}
        for tf in frames:
            result["candles"][tf] = save(tf, lambda old, minutes=TIMEFRAMES[tf]: self.candles(inst, minutes, cutoff, old))
        return result
