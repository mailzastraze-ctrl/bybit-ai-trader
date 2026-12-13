"""Public Bybit market history, with resumable downloads and immutable snapshots."""
from contextlib import closing, contextmanager
from pathlib import Path
import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import uuid
import zipfile

import numpy as np
import pandas as pd
import requests

from auxiliary import aligned, series
from market_integrity import array_hash, price_mask, validate


BASE = os.environ.get("BPE_BYBIT_BASE", "https://api.bytick.com").rstrip("/")
HTTP = threading.local()
HOUR = 3_600_000
INTERVALS = ("5", "15", "30", "60", "120", "240", "360", "720", "D")
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS candles(t INTEGER PRIMARY KEY, o REAL,h REAL,l REAL,c REAL,v REAL);
CREATE TABLE IF NOT EXISTS funding(t INTEGER PRIMARY KEY, r REAL);
CREATE TABLE IF NOT EXISTS oi(t INTEGER PRIMARY KEY, x REAL);
CREATE TABLE IF NOT EXISTS btc(t INTEGER PRIMARY KEY, x REAL);
CREATE TABLE IF NOT EXISTS market_revision(id INTEGER PRIMARY KEY, value INTEGER NOT NULL);
INSERT OR IGNORE INTO market_revision VALUES (1, 0);
"""

CANDLES = "/v5/market/kline"
FUNDING = "/v5/market/funding/history"
MIN_BARS = 1500
TRANSIENT = {429, 500, 502, 503, 504}
TRANSIENT_RETCODES = {429, 10000, 10006, 10016, 10018}


class MarketError(RuntimeError):
    pass


class ApiError(MarketError):
    def __init__(self, message, retryable=False):
        super().__init__(message)
        self.retryable = retryable

    def __reduce__(self):
        return type(self), (str(self), self.retryable)


def api(path, params, stop):
    """Public GET with bounded retries, cancellation and actionable errors."""
    last = None
    for attempt in range(5):
        check_stop(stop)
        retry_after = 0
        try:
            if not hasattr(HTTP, "session"):
                HTTP.session = requests.Session()
            res = HTTP.session.get(BASE + path, params=params, timeout=(5, 12))
            if res.status_code == 403:
                reason = "доступ ограничен для текущего подключения"
                if b"access too frequent" in res.content.lower():
                    reason = "достигнут лимит запросов, повторите позже"
                raise ApiError(f"Bybit HTTP 403: {reason} ({BASE})")
            if res.status_code >= 400:
                try:
                    retry_after = max(0, float(res.headers.get("Retry-After", 0)))
                except ValueError:
                    retry_after = 0
                raise ApiError(f"Bybit HTTP {res.status_code} ({path})", res.status_code in TRANSIENT)
            data = res.json()
            if not isinstance(data, dict):
                raise ApiError(f"Неожиданный ответ Bybit ({path})", True)
            code = data.get("retCode")
            if code != 0:
                raise ApiError(f"Bybit {code} ({path}): {data.get('retMsg', '')}",
                               code is None or code in TRANSIENT_RETCODES)
            if not isinstance(data.get("result"), dict):
                raise ApiError(f"Bybit вернул неполный результат ({path})", True)
            return data["result"]
        except ApiError as exc:
            if not exc.retryable:
                raise
            last = exc
        except (requests.ConnectionError, requests.Timeout, ValueError) as exc:
            last = exc
        if attempt < 4 and stop.wait(min(30, max(2 ** attempt, retry_after))):
            check_stop(stop)
    raise ApiError(f"Bybit недоступен ({BASE}, {path}): {last}", True) from last


def check_stop(stop):
    if stop.is_set():
        raise InterruptedError("Остановлено")


def interval_ms(interval):
    return (1440 if interval == "D" else int(interval)) * 60_000


def dbopen(path):
    db = sqlite3.connect(path, timeout=20)
    db.execute("PRAGMA journal_mode=WAL")
    return db


@contextmanager
def snapshot_lock(folder, stop):
    # Separate database: locking the snapshot survives crashes and leaves the data DB free
    # to commit each page. Windows and Linux release the lock when the process closes.
    with closing(sqlite3.connect(folder / "snapshot_guard.sqlite", timeout=.2)) as guard:
        while True:
            check_stop(stop)
            try:
                guard.execute("BEGIN IMMEDIATE")
                break
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc):
                    raise
        try:
            yield
        finally:
            guard.rollback()


def get(db, key, fallback=None):
    row = db.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
    return row[0] if row else fallback


def put(db, key, value):
    db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, str(value)))


def revision(db):
    return db.execute("SELECT value FROM market_revision WHERE id=1").fetchone()[0]


def init_db(db):
    db.executescript(SCHEMA)
    if get(db, "revision_v1") != "1":
        with db:
            for table in ("candles", "funding", "oi", "btc"):
                for action in ("INSERT", "UPDATE", "DELETE"):
                    db.execute(f"""CREATE TRIGGER IF NOT EXISTS revision_{table}_{action.lower()}
                                AFTER {action} ON {table}
                                BEGIN UPDATE market_revision SET value=value+1 WHERE id=1; END""")
            put(db, "revision_v1", 1)


def rows_from(request, path, params, stop, empty_attempts=2):
    """Bybit can briefly return OK with an empty page at a valid boundary."""
    for attempt in range(empty_attempts):
        result = request(path, params, stop)
        rows = result.get("list")
        if not isinstance(rows, list):
            raise ApiError(f"Нет списка строк в ответе Bybit ({path})", True)
        if rows:
            return rows
        if attempt + 1 < empty_attempts and stop.wait(.24):
            check_stop(stop)
    return []


def parse_prices(rows, lower, upper, step):
    result = {}
    for row in rows:
        try:
            ts = int(row[0])
            if not lower <= ts <= upper:
                continue
            values = tuple(map(float, row[1:6]))
            o, h, l, c, v = values
        except (ValueError, TypeError, IndexError) as exc:
            raise ApiError("Bybit вернул повреждённую строку OHLCV", True) from exc
        if ts % step or not all(map(math.isfinite, values)) or min(o, h, l, c) <= 0 or h < max(o, c) or l > min(o, c) or v < 0:
            raise ApiError(f"Некорректная OHLCV-свеча Bybit в {utc(ts)}", True)
        if ts in result and result[ts] != values:
            raise ApiError(f"Bybit вернул разные значения свечи в {utc(ts)}", True)
        result[ts] = values
    return [(ts, *values) for ts, values in sorted(result.items())]


def parse_funding(rows, lower, upper):
    result = {}
    for row in rows:
        try:
            ts = int(row["fundingRateTimestamp"])
            if not lower <= ts <= upper:
                continue
            rate = float(row["fundingRate"])
        except (ValueError, TypeError, KeyError) as exc:
            raise ApiError("Bybit вернул повреждённую строку funding", True) from exc
        if not math.isfinite(rate) or (ts in result and result[ts] != rate):
            raise ApiError(f"Некорректная ставка funding в {utc(ts)}", True)
        result[ts] = rate
    return sorted(result.items())


def utc(ms):
    return pd.Timestamp(int(ms), unit="ms", tz="UTC").isoformat()


def pages(db, kind, cursor, low, base, request, stop, log, step):
    price = kind == "candles"
    path = CANDLES if price else FUNDING
    bound_key = "end" if price else "endTime"
    cursor_key = kind + "_cursor"
    placeholders = "?,?,?,?,?,?" if price else "?,?"
    for pg in range(1, 100_001):
        check_stop(stop)
        if cursor < low:
            return True
        rows = rows_from(request, path, {**base, bound_key: cursor}, stop)
        if not rows:
            return True
        if price:
            values = parse_prices(rows, low, cursor, step)
            times = [int(row[0]) for row in rows]
        else:
            values = parse_funding(rows, low, cursor)
            times = [int(row["fundingRateTimestamp"]) for row in rows]
        older = [t for t in times if t <= cursor]
        if not older:
            raise ApiError(f"Bybit перестал листать {kind} около {utc(cursor)}", True)
        cursor = min(older) - 1
        with db:
            db.executemany(f"INSERT OR REPLACE INTO {kind} VALUES ({placeholders})", values)
            put(db, cursor_key, cursor)
        if pg == 1 or pg % 12 == 0:
            label = "Свечи" if price else "Funding"
            log(f"{label}: сохранено до {utc(min(older))[:16]} UTC · страница {pg:,}")
        if stop.wait(.10):
            check_stop(stop)
    raise MarketError(f"Слишком много страниц {kind} для одного снимка")


def fetch_price_range(db, start, end, base, request, stop, step):
    for left in range(start, end + 1, 1000 * step):
        check_stop(stop)
        right = min(end, left + 999 * step)
        params = {**base, "start": left, "end": right}
        rows = rows_from(request, CANDLES, params, stop)
        values = parse_prices(rows, left, right, step)
        with db:
            db.executemany("INSERT OR REPLACE INTO candles VALUES (?,?,?,?,?,?)", values)
        if stop.wait(.10):
            check_stop(stop)


def candle_rows(db, cutoff):
    return pd.read_sql_query("SELECT * FROM candles WHERE t<=? ORDER BY t", db, params=(cutoff,))


def candle_gaps(t, a, step, cutoff):
    gaps = [(int(t[j] + step), int(t[j + 1] - step)) for j in np.flatnonzero(np.diff(t) > step)]
    if t[-1] + step - 1 < cutoff:
        gaps.append((int(t[-1] + step), cutoff - step + 1))
    gaps.extend((int(ts), int(ts)) for ts in t[~price_mask(a)])
    if not gaps:
        return []
    merged = []
    for start, end in sorted(gaps):
        if merged and start <= merged[-1][1] + step:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def candle_arrays(db, launch, cutoff, base, request, stop, log, step):
    if get(db, "candles_done") != "1":
        cursor = int(get(db, "candles_cursor", cutoff))
        pages(db, "candles", cursor, 0, base, request, stop, log, step)
        if db.execute("SELECT min(t) FROM candles WHERE t<=?", (cutoff,)).fetchone()[0] is None:
            with db:
                put(db, "awaiting_more_bars", 1)
                db.execute("DELETE FROM meta WHERE k='candles_cursor'")
            raise MarketError("Bybit вернул пустую историю свечей. Повторите загрузку позже.")
        with db:
            put(db, "candles_done", 1)
    first = db.execute("SELECT min(t) FROM candles WHERE t<=?", (cutoff,)).fetchone()[0]
    if first is None:
        with db:
            db.execute("DELETE FROM meta WHERE k IN ('candles_done', 'candles_cursor', 'edge_checked')")
        raise MarketError("Пустой кэш свечей сброшен. Запустите дозагрузку.")
    if first > launch + 2 * step and get(db, "edge_checked") != str(first):
        # Compare the metadata with actual availability. Test the full earlier interval
        # for at least one candle, then resume backwards if Bybit returns older data.
        log(f"Проверяем начало истории: {utc(first)[:16]} UTC, листинг {utc(launch)[:16]} UTC")
        edge = first - step
        probe = {**base, "start": launch // step * step, "end": edge}
        previous = parse_prices(rows_from(request, CANDLES, probe, stop), probe["start"], edge, step)
        if previous:
            with db:
                db.executemany("INSERT OR REPLACE INTO candles VALUES (?,?,?,?,?,?)", previous)
            pages(db, "candles", previous[0][0]-1, 0, base, request, stop, log, step)
        else:
            # Check the actual boundary as well. Do not treat a broken API as proof
            # that listing-to-first-candle was empty.
            known = {**base, "start": first, "end": first, "limit": 1}
            if not parse_prices(rows_from(request, CANDLES, known, stop), first, first, step):
                raise MarketError(f"Bybit не подтвердил первую доступную свечу {utc(first)}. Нужна повторная загрузка.")
        with db:
            first = db.execute("SELECT min(t) FROM candles WHERE t<=?", (cutoff,)).fetchone()[0]
            put(db, "edge_checked", first)

    for attempt in range(3):
        d = candle_rows(db, cutoff)
        if d.empty:
            raise MarketError("Свечи отсутствуют в пределах снимка.")
        t = d.t.to_numpy(np.int64)
        a = np.ascontiguousarray(d[["o", "h", "l", "c", "v"]].to_numpy(float))
        if np.any(t % step):
            with db:
                db.execute("DELETE FROM candles WHERE t % ? != 0", (step,))
            continue
        gaps = candle_gaps(t, a, step, cutoff)
        if not gaps:
            if len(t) < MIN_BARS:
                with db:
                    put(db, "awaiting_more_bars", 1)
                raise ValueError(f"Доступно {len(t):,} свечей. Для четырёх периодов теста нужно минимум {MIN_BARS:,}.")
            validate(t, a, step, cutoff)
            return t, a
        if attempt == 2:
            lo, hi = gaps[0]
            raise ValueError(f"Bybit не восстановил разрыв OHLCV {utc(lo)} — {utc(hi)}. "
                             f"Неполных диапазонов: {len(gaps)}. Повторите загрузку позже.")
        if attempt and stop.wait(1.2):
            check_stop(stop)
        log(f"Восстановление свечей: {len(gaps)} диапазонов · попытка {attempt + 1}/2")
        for lo, hi in gaps:
            fetch_price_range(db, lo, hi, base, request, stop, step)
    raise MarketError("Свечи имеют неверное выравнивание по времени.")


def funding_rows(db, first, cutoff):
    return pd.read_sql_query("SELECT * FROM funding WHERE t BETWEEN ? AND ? ORDER BY t",
                             db, params=(first, cutoff))


def funding_holes(ft, first, cutoff):
    if not len(ft):
        return [(first, cutoff)]
    ranges = []
    if ft[0] - first > 24 * HOUR:
        ranges.append((first, int(ft[0]) - 1))
    diffs = np.diff(ft)
    for i, diff in enumerate(diffs):
        # Funding cadence can change historically. Recover unusually long intervals
        # against the neighbouring cadence only when both sides agree.
        repeated_cadence = 0 < i < len(diffs) - 1 and diffs[i - 1] == diffs[i + 1]
        if diff > 24 * HOUR or (repeated_cadence and diff >= 2 * diffs[i - 1]):
            ranges.append((int(ft[i]) + 1, int(ft[i + 1]) - 1))
    if cutoff - ft[-1] > 24 * HOUR:
        ranges.append((int(ft[-1]) + 1, cutoff))
    return ranges


def fund_history(db, t, cutoff, base, request, stop, log, step):
    first = int(t[0])
    if get(db, "funding_done") != "1":
        paging = dict(category=base["category"], symbol=base["symbol"], limit=200)
        pages(db, "funding", int(get(db, "funding_cursor", cutoff)), first, paging, request, stop, log, step)
        with db:
            put(db, "funding_done", 1)
    f = funding_rows(db, first, cutoff)
    if f.empty:
        with db:
            db.execute("DELETE FROM meta WHERE k IN ('funding_done', 'funding_cursor')")
        raise ValueError("Bybit пока не вернул ставки funding. Повторный запуск заново запросит ставки.")
    verified_name = "funding_ranges_checked_v2"
    if get(db, verified_name) != f"{first}:{cutoff}":
        holes = funding_holes(f.t.to_numpy(np.int64), first, cutoff)
        if holes:
            log(f"Проверяем funding: {len(holes)} подозрительных промежутков")
        for lo, hi in holes:
            if lo == first:
                params = dict(category=base["category"], symbol=base["symbol"], limit=200,
                              startTime=lo, endTime=hi)
                earlier = rows_from(request, FUNDING, params, stop)
                if earlier:
                    with db:
                        db.executemany("INSERT OR REPLACE INTO funding VALUES (?,?)",
                                       parse_funding(earlier, lo, hi))
                    paging = {k: v for k,v in params.items() if k not in ("startTime", "endTime")}
                    pages(db, "funding", min(int(row["fundingRateTimestamp"]) for row in earlier)-1,
                          first, paging, request, stop, log, step)
                continue
            for start in range(lo, hi + 1, 7 * 24 * HOUR):
                check_stop(stop)
                end = min(hi, start + 7 * 24 * HOUR - 1)
                params = dict(category=base["category"], symbol=base["symbol"], limit=200,
                              startTime=start, endTime=end)
                rows = rows_from(request, FUNDING, params, stop)
                with db:
                    db.executemany("INSERT OR REPLACE INTO funding VALUES (?,?)",
                                   parse_funding(rows, start, end))
                if stop.wait(.10):
                    check_stop(stop)
        f = funding_rows(db, first, cutoff)
    if f.empty or not np.isfinite(f.r.to_numpy(float)).all():
        raise ValueError("Bybit не вернул пригодные ставки funding. Историю можно дозагрузить повторным запуском.")
    ft = f.t.to_numpy(np.int64)
    if cutoff - ft[-1] > 24 * HOUR or np.any(np.diff(ft) > 24 * HOUR):
        raise ValueError("Внутри истории funding остался разрыв больше 24 ч. Повторите загрузку позже.")
    start = int(np.searchsorted(t, ft[0], side="right") - 1) if ft[0] - first > 24 * HOUR else 0
    if start and len(t) - start < MIN_BARS:
        raise ValueError("Слишком короткий общий период свечей и funding.")
    with db:
        put(db, verified_name, f"{first}:{cutoff}")
    return f, start


def load_snapshot(folder, digest=None):
    """Read atomically written immutable arrays, optionally checking their snapshot ID."""
    with np.load(folder / "snapshot_arrays.npz", allow_pickle=False) as f:
        info = str(f["digest"].item())
        if digest is not None and info != digest:
            raise ValueError("Выбранная стратегия относится к другому снимку.")
        aux = {k[4:]: f[k] for k in f.files if k.startswith("aux_")}
        return f["t"], f["a"], f["funding"], info, aux


def snapshot_info(folder):
    try:
        return json.loads((folder / "coverage.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_snapshot(folder, arrays, info):
    t, a, funding, digest, aux = arrays
    token = uuid.uuid4().hex
    tmp = folder / (token + ".npz")
    summary = folder / (token + ".json")
    try:
        np.savez(tmp, t=t, a=a, funding=funding, digest=np.array(digest),
                 **{"aux_" + k: v for k, v in aux.items()})
        summary.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, folder / "snapshot_arrays.npz")
        os.replace(summary, folder / "coverage.json")
    finally:
        tmp.unlink(missing_ok=True)
        summary.unlink(missing_ok=True)


def download(data_dir, symbol, interval, stop, log, request, connect=dbopen):
    if not re.fullmatch(r"[A-Z0-9]{1,30}USDT", symbol) or interval not in INTERVALS:
        raise ValueError("Неверный тикер или таймфрейм Bybit USDT perpetual.")
    folder = Path(data_dir) / f"{symbol}_{interval}"
    folder.mkdir(parents=True, exist_ok=True)
    step = interval_ms(interval)
    base = dict(category="linear", symbol=symbol, interval=interval, limit=1000)
    with snapshot_lock(folder, stop), closing(connect(folder / "market.sqlite")) as db:
        init_db(db)
        if get(db, "cutoff") is None:
            info = request("/v5/market/instruments-info", {"category": "linear", "symbol": symbol}, stop)
            instrument = next((i for i in info.get("list", []) if i.get("symbol", symbol) == symbol
                               and i.get("contractType") == "LinearPerpetual"
                               and i.get("settleCoin") == "USDT"), None)
            if instrument is None:
                raise ValueError(f"{symbol} отсутствует в списке линейных бессрочных USDT-контрактов Bybit.")
            launch = int(instrument.get("launchTime") or 0)
            if launch <= 0:
                raise MarketError("Bybit не вернул дату листинга.")
            server = request("/v5/market/time", {}, stop)
            now = int(server.get("timeNano") or 0) // 1_000_000 or int(server["timeSecond"]) * 1000
            cutoff = now // step * step - 1
            with db:
                put(db, "launch", launch)
                put(db, "cutoff", cutoff)
        if get(db, "awaiting_more_bars") == "1":
            server = request("/v5/market/time", {}, stop)
            now = int(server.get("timeNano") or 0) // 1_000_000 or int(server["timeSecond"]) * 1000
            cutoff = now // step * step - 1
            with db:
                put(db, "cutoff", max(cutoff, int(get(db, "cutoff"))))
        launch, cutoff = int(get(db, "launch")), int(get(db, "cutoff"))
        meta = get(db, "array_cache_v2")
        if meta:
            try:
                meta = json.loads(meta)
                if (meta["revision"], meta["launch"], meta["cutoff"]) != (revision(db), launch, cutoff):
                    raise ValueError("snapshot metadata changed")
                t, a, funding, digest, aux = load_snapshot(folder, meta["digest"])
                if meta["array_sha256"] != array_hash(t, a, funding, aux):
                    raise ValueError("snapshot checksum mismatch")
                validate(t, a, step, cutoff)
                if funding.shape != t.shape or not np.isfinite(funding).all() or any(v.shape != t.shape for v in aux.values()):
                    raise ValueError("invalid funding/auxiliary series layout")
                log(f"Снимок {digest}: raw cache hit · {len(t):,} свечей")
                return folder, t, a, funding, digest, aux
            except (OSError, ValueError, KeyError, TypeError, EOFError, zipfile.BadZipFile) as exc:
                log(f"Восстанавливаем кэш ({exc})")

        t, a = candle_arrays(db, launch, cutoff, base, request, stop, log, step)
        if get(db, "awaiting_more_bars") == "1":
            with db:
                db.execute("DELETE FROM meta WHERE k='awaiting_more_bars'")
        candles_first, count = int(t[0]), len(t)
        f, start = fund_history(db, t, cutoff, base, request, stop, log, step)
        if start:
            t, a = t[start:], a[start:]
            log(f"Тесты со свечи {utc(t[0])[:16]} UTC: более ранние свечи сохранены, но там нет ставок funding.")
        ft, rates = f.t.to_numpy(np.int64), f.r.to_numpy(float)
        funding = np.zeros(len(t))
        inds = np.searchsorted(t, ft, side="right") - 1
        mask = (inds >= 0) & (inds < len(t))
        np.add.at(funding, inds[mask], rates[mask])
        aux = {}
        for kind in (("oi",) if symbol == "BTCUSDT" else ("oi", "btc")):
            try:
                raw = series(db, kind, symbol, interval, launch, cutoff, stop, log, request, step)
                aux[kind] = aligned(raw, t, step, kind)
                coverage = float(np.isfinite(aux[kind]).mean())
                log(f"{kind.upper()}: покрытие {coverage:.1%}")
            except InterruptedError:
                raise
            except (RuntimeError, ValueError, KeyError, requests.RequestException) as exc:
                log(f"{kind.upper()}: источник недоступен, тесты продолжатся на доступных признаках ({exc})")
        idx = np.searchsorted(ft, t, side="left") - 1
        aux["funding"] = np.where(idx >= 0, rates[np.maximum(idx, 0)], np.nan)
        digest_builder = hashlib.sha256(a.tobytes())
        for part in (t, ft, rates):
            digest_builder.update(part.tobytes())
        for k, v in sorted(aux.items()):
            digest_builder.update(k.encode())
            digest_builder.update(v.tobytes())
        digest = digest_builder.hexdigest()[:20]
        arrays = (t, a, funding, digest, aux)
        info = {"symbol": symbol, "interval": interval, "digest": digest, "launch": launch,
                "candle_start": candles_first, "start": int(t[0]), "end": int(t[-1]),
                "cutoff": cutoff, "candle_count": count, "tested_candles": len(t),
                "funding_start": int(ft[0]), "funding_end": int(ft[-1]), "funding_count": len(ft),
                "starts_after_listing": candles_first > launch + 2 * step,
                "sliced_for_funding": bool(start),
                "aux_coverage": {k: float(np.isfinite(v).mean()) for k, v in aux.items()}}
        save_snapshot(folder, arrays, info)
        with db:
            put(db, "array_cache_v2", json.dumps({"revision": revision(db), "launch": launch, "cutoff": cutoff,
                                                  "digest": digest, "array_sha256": array_hash(t, a, funding, aux)}))
        log(f"История проверена · {len(t):,} свечей · {utc(t[0])[:10]} — {utc(t[-1])[:10]} UTC")
        return folder, *arrays
