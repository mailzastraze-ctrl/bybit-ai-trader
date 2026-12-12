"""Download and audit an isolated public Bybit panel for the short-timeframe pilot."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from hashlib import sha256
import json
import math
from pathlib import Path
import time
from urllib.parse import urlencode
from urllib.request import urlopen

PILOT = Path(__file__).parent
SPEC = json.loads((PILOT / "protocol.json").read_text())
EPOCHS = json.loads((PILOT.parent / "auto" / "protocol.json").read_text())["epochs"]
HOUR = 3_600_000
DAY = 24 * HOUR
BASE_URL = "https://api.bytick.com/v5/market/"
KEYS = ("t", "o", "h", "l", "c", "v")


def timestamp(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=UTC).timestamp() * 1000)


def write(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False))
    tmp.replace(path)


def symbol(coin):
    return SPEC["symbolOverrides"].get(coin, coin + "USDT")


def request(endpoint, **params):
    url = BASE_URL + endpoint + "?" + urlencode({"category": "linear", **params})
    for attempt in range(6):
        try:
            with urlopen(url, timeout=22) as response:
                body = json.load(response)
            if body["retCode"] != 0:
                raise ValueError(f'{body["retCode"]}: {body["retMsg"]}')
            return body["result"]["list"]
        except (OSError, KeyError, ValueError) as error:
            if attempt == 5:
                raise RuntimeError(f"{endpoint} {params}: {error}") from error
            time.sleep(0.5 * (attempt + 1))


def instrument(coin):
    contract = symbol(coin)
    rows = request("instruments-info", symbol=contract)
    return next(row for row in rows
                if row["symbol"] == contract and row["contractType"] == "LinearPerpetual"
                and row["quoteCoin"] == "USDT")


def page(cache, coin, minutes, lower, upper):
    target = cache / coin / f"{minutes}-{lower}-{upper}.json"
    if target.exists():
        return json.loads(target.read_text())
    rows = request("kline", symbol=symbol(coin), interval=minutes,
                   start=lower, end=upper - 1, limit=1000)
    write(target, rows)
    return rows


def observations(cache, coin, lower, upper, field):
    target = cache / coin / f"{field}-{lower}-{upper}.json"
    if target.exists():
        return json.loads(target.read_text())
    is_funding = field == "fund"
    route = "funding/history" if is_funding else "open-interest"
    time_key = "fundingRateTimestamp" if is_funding else "timestamp"
    value_key = "fundingRate" if is_funding else "openInterest"
    params = {} if is_funding else {"intervalTime": "1d"}
    cursor = upper - 1
    rows = {}
    dup = 0
    while cursor >= lower:
        result = request(route, symbol=symbol(coin), startTime=lower,
                         endTime=cursor, limit=200, **params)
        if not result:
            break
        earliest = cursor + 1
        for record in result:
            stamp = int(record[time_key])
            value = float(record[value_key])
            earliest = min(earliest, stamp)
            if lower <= stamp <= cursor:
                dup += stamp in rows
                if stamp in rows and rows[stamp] != value:
                    raise ValueError(f"Conflicting {field} duplicate for {coin} at {stamp}")
                rows[stamp] = value
        if earliest > cursor:
            raise ValueError(f"Pagination did not advance for {coin} {field}")
        cursor = earliest - 1
    stamps = sorted(rows)
    shift = 0 if is_funding else DAY
    data = {"t": [t + shift for t in stamps],
            "r" if is_funding else "v": [rows[t] for t in stamps], "duplicates": dup}
    write(target, data)
    return data


def reconcile_candles(cache, coin, minutes, rows, end):
    step = minutes * 60_000
    ordered = {}
    duplicates = 0

    def merge(records):
        nonlocal duplicates
        for row in records:
            t = int(row[0])
            if t % step or t >= end:
                raise ValueError(f"Off-grid or out-of-period candle for {coin}: {t}")
            candle = [float(value) for value in row[1:6]]
            o, h, low, c, v = candle
            if not all(math.isfinite(value) for value in candle):
                raise ValueError(f"Nonfinite candle for {coin}: {t}")
            if low <= 0 or low > min(o, c) or h < max(o, c) or v < 0:
                raise ValueError(f"Invalid OHLCV for {coin}: {t}")
            if t in ordered:
                duplicates += 1
                if ordered[t] != candle:
                    raise ValueError(f"Conflicting candle for {coin}: {t}")
            ordered[t] = candle

    merge(rows)
    if not ordered:
        raise ValueError(f"No candles for {coin}")
    first = min(ordered)
    missing = [t for t in range(first, end, step) if t not in ordered]
    # Recover missing bars directly from the exchange. Never pad prices or volumes.
    repairs = []
    for t in missing:
        if repairs and t == repairs[-1][1] and t - repairs[-1][0] < step * 1000:
            repairs[-1][1] += step
        else:
            repairs.append([t, t + step])
    for lo, hi in repairs:
        merge(page(cache / "recheck", coin, minutes, lo, hi))
    stamps = sorted(ordered)
    data = {"t": stamps, **{k: [ordered[t][i] for t in stamps]
                             for i, k in enumerate(KEYS[1:])}}
    audit = {"first": first, "last": stamps[-1], "bars": len(stamps),
             "missingInitial": len(missing), "missingUnresolved": (end - first) // step - len(stamps),
             "duplicates": duplicates, "zeroVolume": sum(v == 0 for v in data["v"])}
    return data, audit


def funding_coverage(funding, first, end, interval_minutes):
    stamps = funding["t"]
    if not stamps:
        return {"ok": False, "events": 0, "gapHours": None}
    # Historical intervals can change. A jump above the standard eight-hour ceiling
    # needs confirmation before it is safe to treat intervening settlements as absent.
    gap = max((b - a for a, b in zip(stamps, stamps[1:])), default=0)
    max_gap = max(8 * HOUR, interval_minutes * 60_000) + 120_000
    on_grid = all(min(t % 60_000, 60_000 - t % 60_000) <= 2_000 for t in stamps)
    values_ok = all(math.isfinite(r) for r in funding["r"])
    return {"events": len(stamps), "first": stamps[0], "last": stamps[-1],
            "gapHours": round(gap / HOUR, 4), "intervalMinutesNow": interval_minutes,
            "duplicates": funding["duplicates"], "minuteGrid": on_grid,
            "ok": on_grid and values_ok and gap <= max_gap
            and stamps[0] - first <= max_gap and end - stamps[-1] <= max_gap}


def fetch(out, phase):
    start = timestamp(SPEC["start"])
    end = timestamp(EPOCHS["disc_end"] if phase == "discovery" else EPOCHS["h_end"])
    cache = out / "pages"
    target = out / phase
    target.mkdir(parents=True, exist_ok=True)
    markets = SPEC["markets"] + SPEC["rosterOnly"]
    audits = {}
    with ThreadPoolExecutor(max_workers=16) as pool:
        meta = dict(zip(markets, pool.map(instrument, markets)))
        print("Instruments:", ", ".join(
            f'{coin} {datetime.fromtimestamp(int(meta[coin]["launchTime"]) / 1000, UTC).date()}'
            for coin in markets), flush=True)
        run = {}
        all_pages = {}
        for coin in markets:
            info = meta[coin]
            launch = int(info["launchTime"])
            minutes = 15 if coin in SPEC["markets"] else 60
            step = minutes * 60_000
            # Include the week before the metadata launch timestamp to verify the real first candle.
            lower = math.ceil(max(start, launch - 7 * DAY) / step) * step
            jobs = [pool.submit(page, cache, coin, minutes, lo, min(end, lo + step * 1000))
                    for lo in range(lower, end, step * 1000)]
            all_pages.update({job: coin for job in jobs})
            rates = pool.submit(observations, cache, coin, lower, end, "fund")
            oi = pool.submit(observations, cache, coin, lower, end, "oi")
            run[coin] = (rates, oi, launch, minutes, int(info["fundingInterval"]))
        rows = {coin: [] for coin in markets}
        for count, job in enumerate(as_completed(all_pages), 1):
            rows[all_pages[job]].extend(job.result())
            if count % 100 == 0 or count == len(all_pages):
                print(f"Candle pages {count}/{len(all_pages)}", flush=True)
        for coin in markets:
            rates_job, oi_job, launch, minutes, funding_interval = run[coin]
            data, audit = reconcile_candles(cache, coin, minutes, rows[coin], end)
            rates = rates_job.result()
            try:
                oi = oi_job.result()
            except RuntimeError:
                oi = {"t": [], "v": []}
            oi_days = [(t, v) for t, v in zip(oi["t"], oi["v"]) if t < end and math.isfinite(v) and v > 0]
            audit.update({"launch": launch, "baseMinutes": minutes, "funding": funding_coverage(
                rates, data["t"][0], end, funding_interval), "oiEvents": len(oi_days)})
            if data["t"][0] > max(start, launch) + 2 * minutes * 60_000:
                audit["lateFirstCandleMs"] = data["t"][0] - max(start, launch)
            pair = f"{symbol(coin)[:-4]}/USDT:USDT"
            data.update(pair=pair, base_minutes=minutes,
                        fund={k: rates[k] for k in ("t", "r")},
                        oi={"t": [t for t, _ in oi_days], "v": [v for _, v in oi_days]})
            dest = target / f"{pair.replace('/', '_').replace(':', '_')}__recent.json"
            write(dest, data)
            audits[coin] = {**audit, "symbol": symbol(coin), "sha256": sha256(dest.read_bytes()).hexdigest()}
            print(coin, json.dumps(audits[coin], ensure_ascii=False), flush=True)
    write(target / "audit.json", {"source": BASE_URL, "phase": phase, "start": start,
                                  "end": end, "symbols": audits})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--phase", choices=("discovery", "holdout"), default="discovery")
    args = cli.parse_args()
    fetch(args.out, args.phase)
