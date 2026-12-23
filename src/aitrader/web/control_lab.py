"""Authenticated, cached research views over public Bybit market GET endpoints."""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import APIRouter
from fastapi.responses import FileResponse

from aitrader.research import control_lab as lab

router = APIRouter()
log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"
BYBIT = "https://api.bybit.com/v5/market/"
# One bounded cache/lock per supported symbol plus the shared ticker snapshot.
_locks = {key: Lock() for key in (*lab.SYMBOLS, "tickers")}
_cache: dict[str, tuple[int, float, dict]] = {}
Symbol = Literal["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "MNTUSDT"]


def _cached(key: str, period: int, ttl: int, load) -> dict:
    with _locks[key]:
        previous = _cache.get(key)
        if previous and previous[0] == period and time.monotonic() < previous[1]:
            expires = previous[2].get("expires_ms")
            if expires is None or time.time() * 1000 < expires:
                return previous[2]
        try:
            data = load()
        except lab.DataUnavailable as error:
            log.warning("control lab %s: %s", key, error)
            data = {"available": False}
        _cache[key] = (period, time.monotonic() + (ttl if data["available"] else 30), data)
        return data


def _market(path: str, category: str, **params) -> tuple[list, int]:
    import requests

    try:
        response = requests.get(BYBIT + path, params={"category": category, **params}, timeout=(3, 5))
        response.raise_for_status()
        payload = response.json()
        result = payload["result"]
        rows, stamp = result["list"], int(payload["time"])
        symbol = params.get("symbol")
        if (payload["retCode"] != 0 or result["category"] != category or not isinstance(rows, list)
                or (symbol and "symbol" in result and result["symbol"] != symbol)):
            raise lab.DataUnavailable("unexpected market response")
        return rows, stamp
    except (requests.RequestException, KeyError, ValueError, TypeError) as error:
        raise lab.DataUnavailable(f"Bybit {path}/{category}: {type(error).__name__}") from error


def _candles(path: str, category: str, symbol: str, interval: str, step: int, **params) -> dict:
    rows, _ = _market(path, category, symbol=symbol, interval=interval, **params)
    return lab.bars_from_rows(rows, step)


def _tickers() -> dict:
    with ThreadPoolExecutor(max_workers=2) as pool:
        spot = pool.submit(_market, "tickers", "spot")
        linear = pool.submit(_market, "tickers", "linear")
        s, st = spot.result()
        p, pt = linear.result()
    now = int(time.time() * 1000)
    if abs(st - pt) > 10_000 or max(abs(now - st), abs(now - pt)) > 30_000:
        raise lab.DataUnavailable("ticker snapshot stale or out of sync")
    spot_rows = {t.get("symbol"): t for t in s if isinstance(t, dict)}
    perp_rows = {t.get("symbol"): t for t in p if isinstance(t, dict)}
    markets = {}
    for symbol in lab.SYMBOLS:
        try:
            markets[symbol] = lab.funding_snapshot(spot_rows[symbol], perp_rows[symbol], max(st, pt))
        except (lab.DataUnavailable, KeyError):
            markets[symbol] = None
    expiry = min([min(st, pt) + 90_000, *(v["next_ms"] for v in markets.values() if v)])
    return {"available": any(v is not None for v in markets.values()), "markets": markets,
            "as_of_ms": min(st, pt), "expires_ms": expiry}


def _funding_rates(symbol: str, start: int, end: int) -> dict[int, float]:
    result = {}
    cursor = end - 1
    for _ in range(5):  # 30 days × up to 24 settlements/day
        page, _ = _market("funding/history", "linear", symbol=symbol, endTime=cursor, limit=200)
        for row in page:
            try:
                stamp = int(row["fundingRateTimestamp"])
                if row["symbol"] != symbol or stamp in result or not 0 < stamp <= cursor or stamp % lab.HOUR:
                    raise lab.DataUnavailable("invalid funding row")
                result[stamp] = lab.number(row["fundingRate"])
            except (KeyError, TypeError, ValueError) as error:
                raise lab.DataUnavailable("invalid funding history") from error
        if len(page) < 200 or min(result) <= start:
            return result
        cursor = min(result) - 1
    raise lab.DataUnavailable("funding pagination incomplete")


def _history(symbol: str, end: int) -> dict:
    start = end - 30 * lab.DAY
    with ThreadPoolExecutor(max_workers=4) as pool:
        spot = pool.submit(_candles, "kline", "spot", symbol, "D", lab.DAY,
                           end=end + 1, limit=lab.DAYS + lab.WARMUP + 1)
        perp = pool.submit(_candles, "kline", "linear", symbol, "D", lab.DAY,
                           start=start, end=end + 1, limit=31)
        marks = pool.submit(_candles, "mark-price-kline", "linear", symbol, "60", lab.HOUR,
                            start=start, end=end - 1, limit=999)
        rates = pool.submit(_funding_rates, symbol, start, end)
        data = {"available": False, "symbol": symbol, "benchmarks": None, "hedge": {}, "hedge_errors": {}}
        try:
            spot_bars = spot.result()
        except lab.DataUnavailable as error:
            log.warning("control lab %s: %s", symbol, error)
            return data
        try:
            data["benchmarks"] = lab.benchmarks(spot_bars, end)
        except lab.DataUnavailable as error:
            log.warning("control lab %s benchmarks: %s", symbol, error)
        try:
            perp_bars, mark_bars, funding = perp.result(), marks.result(), rates.result()
        except lab.DataUnavailable as error:
            log.warning("control lab %s hedge: %s", symbol, error)
        else:
            for days in (7, 30):
                try:
                    data["hedge"][str(days)] = lab.replay_hedge(
                        spot_bars, perp_bars, mark_bars, funding, end - days * lab.DAY, end,
                    )
                except lab.DataUnavailable as error:
                    data["hedge_errors"][str(days)] = error.code
                    log.warning("control lab %s hedge %sd: %s", symbol, days, error)
        data["available"] = bool(data["benchmarks"] or data["hedge"])
        return data


@router.get("/control-lab")
def control_lab_page() -> FileResponse:
    return FileResponse(STATIC / "control-lab.html", headers={"Cache-Control": "no-store"})


@router.get("/api/control-lab/funding")
def funding() -> dict:
    return _cached("tickers", 0, 60, _tickers)


@router.get("/api/control-lab/history")
def history(symbol: Symbol = "BTCUSDT") -> dict:
    end = int(time.time() // (lab.DAY / 1000)) * lab.DAY
    return _cached(symbol, end, 600, lambda: _history(symbol, end))


@router.get("/api/control-lab/search-validation")
def search_validation() -> FileResponse:
    report = STATIC.parent.parent / "data" / "stage2-validation.json"
    return FileResponse(report, media_type="application/json", headers={"Cache-Control": "no-cache"})


@router.get("/api/control-lab/exam-validation")
def exam_validation() -> FileResponse:
    report = STATIC.parent.parent / "data" / "stage3-validation.json"
    return FileResponse(report, media_type="application/json", headers={"Cache-Control": "no-cache"})


@router.get("/api/control-lab/shadow-pilot")
def shadow_pilot() -> FileResponse:
    report = STATIC.parent.parent / "data" / "stage4-pilot.json"
    return FileResponse(report, media_type="application/json", headers={"Cache-Control": "no-cache"})
