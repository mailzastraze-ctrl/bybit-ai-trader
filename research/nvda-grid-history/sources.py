"""Fetch and validate the frozen equity, event and Bybit inputs."""

import argparse
import gzip
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import exchange_calendars as xc
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parent / "nvda-grid-v1"
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(ORIGINAL))
from collect import MINUTE, SOURCES, download, funding, margin_rate  # noqa: E402

PROTOCOL = json.loads((HERE / "protocol.json").read_bytes())
NY = ZoneInfo("America/New_York")
SEC = "https://data.sec.gov/submissions/"
ISSUER = "CIK0001045810"
SPLITS = {"2021-07-20": 4, "2024-06-10": 10}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch(url, path, sec=False):
    if path.is_file():
        return
    headers = {"User-Agent": "Historical Market Research research@openai.com"} if sec else {}
    temporary = path.with_suffix(path.suffix + ".part")
    with urlopen(Request(url, headers=headers), timeout=60) as response, temporary.open("wb") as out:
        while data := response.read(1024 * 1024):
            out.write(data)
    temporary.replace(path)


def fetch_equities(directory):
    directory.mkdir(parents=True, exist_ok=True)
    dataset = PROTOCOL["equity"]
    url = f"{dataset['source']}/resolve/{dataset['revision']}/"
    sources = {url + file: directory / Path(file).name for file in dataset["files"]}
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda item: fetch(*item), sources.items()))


def exchange_schedule(start, end):
    exchange = xc.get_calendar("XNAS", start=start, end=end)
    planned = exchange.schedule
    result = []
    for day, row in planned.loc[start:end].iterrows():
        stamp = day.date().isoformat()
        if stamp < end:
            result.append((stamp, int(row["open"].timestamp() * 1000), int(row["close"].timestamp() * 1000)))
    return result


def release_dates(directory):
    path = directory / "nvda-sec.json"
    fetch(SEC + ISSUER + ".json", path, sec=True)
    data = json.loads(path.read_bytes())["filings"]
    sources = [data["recent"]]
    for idx, part in enumerate(data["files"], 1):
        if part["filingTo"] < "2016-01-01":
            continue
        old = directory / ("nvda-sec-old.json" if idx == 1 else f"nvda-sec-old-{idx}.json")
        fetch(SEC + part["name"], old, sec=True)
        sources.append(json.loads(old.read_bytes()))
    dates = set()
    for source in sources:
        for form, items, accepted in zip(source["form"], source["items"], source["acceptanceDateTime"], strict=True):
            if form == "8-K" and "2.02" in items.split(","):
                dates.add(datetime.fromisoformat(accepted.replace("Z", "+00:00")).astimezone(NY).date().isoformat())
    return sorted(dates)


def skipped_sessions(schedule, releases):
    trading_days = np.array([r[0] for r in schedule])
    result = set()
    for release in releases:
        if trading_days[0] <= release < trading_days[-1]:
            cut = trading_days.searchsorted(release, side="right")
            result.add(str(trading_days[cut]))
    return sorted(result)


def settings(schedule, start, end, releases, sparse, equity):
    expected = {day for day, _, _ in schedule}
    day = date.fromisoformat(start)
    closed = []
    while day.isoformat() < end:
        if day.weekday() < 5 and day.isoformat() not in expected:
            closed.append(day.isoformat())
        day += timedelta(days=1)
    shortened = {}
    for stamp, _, close_ms in schedule:
        local = datetime.fromtimestamp(close_ms / 1000, NY).strftime("%H:%M")
        if local != "16:00":
            shortened[stamp] = local
    return {
        "timezone": NY.key, "open": "09:30", "ordinary_close": "16:00",
        "closed": closed, "early_close": shortened, "exclude_after_earnings": skipped_sessions(schedule, releases),
        "atr_reset_dates": sorted(SPLITS) if equity else [],
        "data_start": start, "data_end_exclusive": end, "allow_sparse_sector": sparse,
    }


class Series:
    """One validated minute-price pane; select regular sessions without copying the archive."""

    def __init__(self, path, symbol):
        table = pq.read_table(path, columns=["ts", "symbol", "open", "high", "low", "close", "volume"])
        symbols = table["symbol"].unique().to_pylist()
        if symbols != [symbol]:
            raise ValueError(f"Unexpected symbol in {path.name}: {symbols}")
        self.t = table["ts"].cast(pa.timestamp("ms", tz="UTC")).cast(pa.int64()).to_numpy()
        self.values = np.column_stack([table[name].to_numpy() for name in ("open", "high", "low", "close", "volume")])
        if np.any(np.diff(self.t) <= 0) or np.any(self.t % MINUTE) or not np.isfinite(self.values).all():
            raise ValueError(f"Invalid or duplicate timestamp or value: {symbol}")
        o, h, low, c, volume = self.values.T
        if np.any(low <= 0) or np.any(low > np.minimum(o, c)) or np.any(h < np.maximum(o, c)) or np.any(volume < 0):
            raise ValueError(f"Invalid OHLC or volume: {symbol}")
        self.digest = digest(path)
        self.symbol = symbol
        self.split_checks = {}

    def undo_split_adjustment(self, schedule):
        bounds = {day: i for i, (day, _, _) in enumerate(schedule)}
        for day, divisor in SPLITS.items():
            if day not in bounds:
                continue
            i = bounds[day]
            previous = self.between(schedule[i - 1][1], schedule[i - 1][2])[1]
            current = self.between(schedule[i][1], schedule[i][2])[1]
            ratio = float(current[0, 0] / previous[-1, 3])
            if 0.70 <= ratio <= 1.30:
                flag = "adjusted_reconstructed"
                cut = self.t.searchsorted(schedule[i][1])
                self.values[:cut, :4] *= divisor
            elif 0.70 <= ratio * divisor <= 1.30:
                flag = "as_traded"
            else:
                raise ValueError(f"Unresolved price scale around {day}. Ratio {ratio:.5f}")
            self.split_checks[day] = {"original_open_vs_previous_close": ratio, "input_scale": flag, "factor": divisor}

    def between(self, start, end):
        a, b = self.t.searchsorted([start, end])
        return self.t[a:b], self.values[a:b]

    def sector_bars(self, start, end):
        ts, arr = self.between(start, end)
        edges = np.arange(start, end + 1, 5 * MINUTE, dtype=np.int64)
        idx = ts.searchsorted(edges)
        rows = []
        for i, (a, b) in enumerate(zip(idx[:-1], idx[1:], strict=True)):
            if b <= a or edges[i + 1] - ts[b - 1] > 2 * MINUTE:
                continue
            part = arr[a:b]
            rows.append([int(edges[i]), part[0, 0], float(part[:, 1].max()), float(part[:, 2].min()), part[-1, 3]])
        return rows

    def metadata(self):
        return {
            "symbol": self.symbol, "rows": int(len(self.t)), "sha256": self.digest, "split_checks": self.split_checks,
            "first_utc": datetime.fromtimestamp(self.t[0] / 1000, UTC).isoformat(),
            "last_utc": datetime.fromtimestamp(self.t[-1] / 1000, UTC).isoformat(),
        }


class EquitySessions:
    def __init__(self, schedule, nvda, soxx):
        self.bounds = {day: (a, b) for day, a, b in schedule}
        self.nvda = nvda
        self.soxx = soxx

    def get(self, day, fallback):
        if day not in self.bounds:
            return fallback
        start, end = self.bounds[day]
        stamps, prices = self.nvda.between(start, end)
        bars = [[int(t), *values, values[3] * values[4]] for t, values in zip(stamps, prices, strict=True)]
        return {
            "open_ms": start, "close_ms": end, "trade": bars, "mark": bars,
            "sector": self.soxx.sector_bars(start, end),
        }


def capture_native(directory):
    cfg = PROTOCOL["native"]
    start, end = cfg["launch_utc"][:10], cfg["data_end_exclusive"]
    sessions = exchange_schedule(start, end)
    sector_start = cfg["sector_perp_launch_utc"][:10]
    observations = {
        day: {"open_ms": a, "close_ms": b, "sector": []}
        for day, a, b in sessions
    }
    requests = [(kind, span) for span in sessions for kind in SOURCES if kind != "sector" or span[0] >= sector_start]
    with ThreadPoolExecutor(max_workers=12) as pool:
        events = pool.submit(funding, sessions[0][1], sessions[-1][2])
        tier = pool.submit(margin_rate)
        for day, kind, rows in pool.map(download, requests):
            observations[day][kind] = rows
    raw = json.dumps({"sessions": observations, "funding": events.result(), "first_margin_tier": tier.result()},
                     separators=(",", ":"), sort_keys=True, allow_nan=False).encode()
    path = directory / "native.json.gz"
    path.write_bytes(gzip.compress(raw, mtime=0))
    manifest = {"uncompressed_sha256": hashlib.sha256(raw).hexdigest(), "retrieved_utc": datetime.now(UTC).isoformat(),
                "sessions": len(sessions), "funding_rows": len(events.result()),
                "rows": {k: sum(len(v[k]) for v in observations.values()) for k in SOURCES}}
    (directory / "native-source.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("equity", "native", "events", "all"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    if args.kind in ("equity", "all"):
        fetch_equities(args.directory)
    if args.kind in ("native", "all"):
        capture_native(args.directory)
    if args.kind in ("events", "all"):
        release_dates(args.directory)
