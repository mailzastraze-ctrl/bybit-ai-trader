"""Run the registered controls through the existing strict historical exam."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
import json
from pathlib import Path
from shutil import copyfile
import subprocess
import sys
import time

import requests

from aitrader.research import universe


ROOT = Path(__file__).resolve().parents[2]
EXAM = ROOT / "research/top25-exam"
BASE = "08e96aac370ee55cd04ccb3097e28b7c1da29626"
END = int(datetime(2026, 12, 25, tzinfo=UTC).timestamp() * 1000)
DAY = 86_400_000


class PublicBybit:
    def __init__(self, session):
        self.session = session

    def get(self, path, params):
        for attempt in range(4):
            try:
                response = self.session.get("https://api.bytick.com" + path, params=params, timeout=25)
                response.raise_for_status()
                payload = response.json()
                if payload["retCode"] == 0:
                    return payload["result"]
                if payload["retCode"] not in (10006, 10018):
                    raise ValueError(f"{path}: Bybit {payload['retCode']} {payload['retMsg']}")
            except (requests.ConnectionError, requests.Timeout):
                if attempt == 3:
                    raise
            except requests.HTTPError as error:
                if response.status_code not in (429, 500, 502, 503, 504) or attempt == 3:
                    raise RuntimeError(f"{path}: HTTP {response.status_code}") from error
            time.sleep(attempt + 1)
        raise RuntimeError(f"{path}: Bybit rate limit")


def load(file):
    return json.loads(file.read_text())


def save(file, content):
    file.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n")


def fetch_history(relay, recipe, data):
    pair, timeframe = recipe["pair"], recipe["timeframe"]
    symbol = pair.split("/")[0] + "USDT"
    market = {"category": "linear", "symbol": symbol}
    instruments = relay.get("/v5/market/instruments-info", market)["list"]
    instrument = next(x for x in instruments if x["symbol"] == symbol)
    if instrument["contractType"] != "LinearPerpetual" or instrument["quoteCoin"] != "USDT":
        raise ValueError("instrument is not the native USDT linear perpetual")
    launch = int(instrument["launchTime"])
    if launch <= 0 or launch >= END:
        raise ValueError("invalid instrument launch date")
    coin = {"pair": pair, "symbol": symbol, "launch": launch}

    universe.download(relay, coin, timeframe, data, END)
    times = load(data / universe.series_file(pair, timeframe))["t"]
    step = universe.TIMEFRAMES[timeframe] * 60_000
    last_closed = END // step * step - step
    if len(times) <= 500 or times[-1] != last_closed or any(b - a != step for a, b in zip(times, times[1:])):
        raise ValueError("missing, incomplete or gapped candles")
    coverage = {timeframe: {"usable": True, "first": times[0], "last": times[-1],
                            "fromLaunch": times[0] <= launch + 2 * step}}

    universe.download_funding(relay, coin, data, END - 1)
    funding = load(data / universe.series_file(pair, "funding"))["t"]
    if (not funding or funding[0] > launch + 2 * DAY or funding[-1] < END - DAY or funding[-1] >= END
            or any(b - a > DAY for a, b in zip(funding, funding[1:]))):
        raise ValueError("incomplete actual funding history")

    limits = relay.get("/v5/market/risk-limit", market)["list"]
    tiers = sorted([float(x["riskLimitValue"]), float(x["maintenanceMargin"]) * 100, float(x["maxLeverage"])]
                   for x in limits if x["symbol"] == symbol)
    if not tiers:
        raise ValueError("missing exchange risk tiers")
    save(data / universe.series_file(pair, "meta"), {
        "symbol": symbol, "launch": launch, "end": END, "tiers": tiers, "coverage": coverage,
    })


def run_case(recipe, out):
    pair = recipe["pair"]
    result = out / "raw" / (pair.split("/")[0] + ".json")
    if result.is_file():
        try:
            previous = load(result)
        except json.JSONDecodeError:
            previous = {}
        if (previous.get("selected") or {}).get("c") == recipe and previous.get("full"):
            return
    if recipe["strategy"] == "efficiency":
        save(result, {"pair": pair, "id": recipe["id"], "qualified": False,
                      "error": "Atlas 45m has no exact adapter in the strict historical examiner"})
        return
    try:
        with requests.Session() as session:
            fetch_history(PublicBybit(session), recipe, out / "native")
        subprocess.run(["node", str(EXAM / "top9-strict-exam.js"), pair, str(out / "native"),
                        str(out / "inventory.json"), str(out / "raw")], cwd=ROOT, check=True)
        if not result.is_file():
            raise RuntimeError("examiner returned without a report")
    except (OSError, ValueError, KeyError, StopIteration, RuntimeError, requests.RequestException,
            subprocess.CalledProcessError) as error:
        reason = str(error) or type(error).__name__
        save(result, {"pair": pair, "id": recipe["id"], "qualified": False, "error": reason})
        print(f"BLOCKED {pair}: {reason}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    out = args.out.resolve()
    (out / "raw").mkdir(parents=True, exist_ok=True)
    (out / "results").mkdir(parents=True, exist_ok=True)
    approval = json.loads(subprocess.check_output(["git", "show", f"{BASE}:config/demo-approvals.json"], cwd=ROOT))
    pairs = {}
    for pair, identifier in sorted(approval["approved"].items()):
        record = next(row for row in approval["coins"][pair] if row["id"] == identifier)
        pairs[pair] = [{key: record[key] for key in ("pair", "id", "strategy", "timeframe", "params", "exits")}]
    save(out / "inventory.json", {"pairs": pairs, "configs": len(pairs), "source": BASE, "end": END})

    universe.TIMEFRAMES.update({"1h": 60})
    universe.HISTORY_DAYS = END // DAY
    with ThreadPoolExecutor(max_workers=3) as workers:
        list(workers.map(lambda recipe: run_case(recipe, out), (rows[0] for rows in pairs.values())))
    for raw in sorted((out / "raw").glob("*.json")):
        copyfile(raw, out / "results" / raw.name)
    subprocess.run([sys.executable, str(EXAM / "report.py"), "shard", str(out / "results")], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
