"""Intraday lab data (intraday/data.py): listing, incremental candles, OI pages, resampling."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:      # the package lives outside src/** (no bot redeploy)
    sys.path.insert(0, str(ROOT))

from intraday import data  # noqa: E402

H = 3_600_000
DAY = 86_400_000
NOW = 1_764_000_000_000 // H * H + 17 * 60_000          # 17 minutes into an hour


class FakeRelay:
    """Bybit v5 public endpoints on a synthetic price path; pages newest first, like Bybit."""

    def __init__(self, launch: int, fail: set | None = None):
        self.launch, self.calls, self.fail = launch, [], fail or set()

    def get(self, path, params):
        self.calls.append((path, dict(params)))
        if params.get("symbol") in self.fail:
            raise RuntimeError("bybit: boom")
        if path in ("/v5/market/kline", "/v5/market/premium-index-price-kline"):
            iv = int(params["interval"]) * 60_000
            s, e = max(int(params["start"]), self.launch // iv * iv), int(params["end"])
            rows = []
            t = (s + iv - 1) // iv * iv
            while t <= e and len(rows) < int(params["limit"]):
                p = 100 + (t // iv) % 50
                rows.append([str(t), str(p), str(p + 1), str(p - 1), str(p + 0.5)] + (["10"] if "kline" == path[-5:] else []))
                t += iv
            return {"list": rows[::-1]}
        if path == "/v5/market/open-interest":
            step, lo, hi = 4 * H, int(params["startTime"]), int(params["endTime"])
            ts = list(range((max(lo, self.launch) + step - 1) // step * step, hi + 1, step))[::-1]
            k = int(params.get("cursor") or 0)
            page = ts[k:k + int(params["limit"])]
            nxt = str(k + len(page)) if k + len(page) < len(ts) else ""
            return {"list": [{"timestamp": str(t), "openInterest": str(1000 + i)} for i, t in enumerate(page)], "nextPageCursor": nxt}
        if path == "/v5/market/funding/history":
            return {"list": []}
        raise AssertionError(path)


def inst(sym, status="Trading", launch=NOW - 400 * DAY, **kw):
    return {"symbol": sym, "baseCoin": sym[:-4], "contractType": "LinearPerpetual", "quoteCoin": "USDT", "settleCoin": "USDT",
            "status": status, "launchTime": str(launch), "fundingInterval": kw.get("fi", 480), **kw.get("extra", {})}


def test_listing_keeps_young_and_closed_coins_and_gives_15m_to_the_most_traded():
    items = [inst("BTCUSDT"), inst("ETHUSDT"), inst("SOLUSDT", fi=240), inst("NEWUSDT", launch=NOW - 200 * DAY),
             inst("BABYUSDT", launch=NOW - 30 * DAY), inst("USDCUSDT"), inst("OLDUSDT", status="Closed", launch=NOW - 900 * DAY),
             inst("AAPLUSDT", extra={"marketRegion": "US", "underlyingTicker": "AAPL"})]
    doc = data.classify(items, {"SOLUSDT": 9e8, "NEWUSDT": 5e8, "BTCUSDT": 1e9, "ETHUSDT": 2e8}, NOW, shards=4, top15=1)
    by = {c["symbol"]: c for c in doc["coins"]}
    assert set(by) == {"BTCUSDT", "ETHUSDT", "SOLUSDT", "NEWUSDT", "OLDUSDT"}     # 200-day coin in, 30-day coin out
    assert doc["skipped"] == {"young": 1, "stable": 1, "tradfi": 1, "other": 0}
    assert by["BTCUSDT"]["tf"] == ["1h", "15m"] and by["ETHUSDT"]["tf"] == ["1h", "15m"]   # context always
    assert by["SOLUSDT"]["tf"] == ["1h"] and by["SOLUSDT"]["funding_minutes"] == 240          # top15=1 → BTC only
    assert all(0 <= c["shard"] < 4 for c in doc["coins"])


def test_candles_are_incremental_and_never_keep_the_forming_candle(tmp_path):
    coin = {"pair": "SOL/USDT:USDT", "symbol": "SOLUSDT", "launch": NOW - 60 * DAY, "status": "Trading"}
    r = FakeRelay(coin["launch"])
    n = data.download_kline(r, coin, "1h", tmp_path, NOW)
    d = json.loads((tmp_path / "SOL_USDT_USDT__1h.json").read_text())
    assert d["t"][-1] == NOW // H * H - H and n == len(d["t"])
    assert d["t"] == sorted(set(d["t"])) and all(b - a == H for a, b in zip(d["t"], d["t"][1:], strict=False))
    calls = len(r.calls)
    data.download_kline(r, coin, "1h", tmp_path, NOW + 3 * H)
    assert len(r.calls) == calls + 1 and int(r.calls[-1][1]["start"]) == d["t"][-1] + H
    assert json.loads((tmp_path / "SOL_USDT_USDT__1h.json").read_text())["t"][-1] == NOW // H * H + 2 * H
    data.download_kline(r, coin, "premium", tmp_path, NOW)
    p = json.loads((tmp_path / "SOL_USDT_USDT__premium.json").read_text())
    assert set(p) == {"t", "o", "h", "l", "c"} and len(p["t"]) == n


def test_open_interest_follows_the_cursor_and_appends(tmp_path):
    coin = {"pair": "SOL/USDT:USDT", "symbol": "SOLUSDT", "launch": NOW - 200 * DAY, "status": "Trading"}
    r = FakeRelay(coin["launch"])
    n = data.download_oi(r, coin, tmp_path, NOW)
    assert n >= 200 * 6 - 1 and sum(c[0] == "/v5/market/open-interest" for c in r.calls) >= 6
    d = json.loads((tmp_path / "SOL_USDT_USDT__oi.json").read_text())
    assert d["t"] == sorted(d["t"]) and d["t"][-1] <= NOW


def test_resample_builds_complete_buckets_only():
    t = [i * H for i in range(2, 2 + 10)]          # 02:00 … 11:00 → 4h buckets 04 and 08 complete, 00 partial
    d = {"t": t, "o": list(range(10)), "h": [x + 1 for x in range(10)], "l": [x - 1 for x in range(10)],
         "c": [x + 0.5 for x in range(10)], "v": [1] * 10}
    out = data.resample(d, 240)
    assert out["t"] == [4 * H, 8 * H] and out["o"] == [2, 6] and out["c"] == [5.5, 9.5] and out["h"] == [6, 10]
    assert out["v"] == [4, 4]
    q = {"t": [i * 900_000 for i in range(8)], "o": [1] * 8, "h": [2] * 8, "l": [0] * 8, "c": [1] * 8, "v": [1] * 8}
    assert data.resample(q, 30)["t"] == [0, 1_800_000, 3_600_000, 5_400_000]


def test_a_failing_coin_never_stops_the_shard_and_closed_contracts_are_fetched_once(tmp_path):
    doc = data.classify([inst("BTCUSDT"), inst("ETHUSDT"), inst("BADUSDT"), inst("GONEUSDT", status="Closed")],
                        {}, NOW, shards=1)
    r = FakeRelay(NOW - 20 * DAY, fail={"BADUSDT"})
    done = data.refresh_shard(r, doc, 0, tmp_path, NOW)
    assert any(f.startswith("BADUSDT") for f in done["failed"]) and (tmp_path / "BTC_USDT_USDT__15m.json").exists()
    assert (tmp_path / "GONE_USDT_USDT__1h.json").exists()
    before = len(r.calls)
    data.refresh_shard(r, doc, 0, tmp_path, NOW + H)
    assert not any(c[1].get("symbol") == "GONEUSDT" for c in r.calls[before:])


def test_closed_before_history_is_skipped_without_deleting_cache(tmp_path):
    delivery = NOW - 731 * DAY
    doc = data.classify([
        inst("OLDUSDT", status="Closed", launch=NOW - 900 * DAY, extra={"deliveryTime": str(delivery)}),
        inst("NEWUSDT", status="Closed", launch=NOW - 800 * DAY, extra={"deliveryTime": "0"}),
    ], {}, NOW, shards=1)
    archive = tmp_path / "OLD_USDT_USDT__1h.json"
    archive.write_text('{"t":[1]}')
    relay = FakeRelay(NOW - 10 * DAY, fail={"OLDUSDT"})
    done = data.refresh_shard(relay, doc, 0, tmp_path, NOW)
    assert done["outside_window"] == ["OLDUSDT"]
    assert done["coins"] == 1 and not done["failed"]
    assert archive.read_text() == '{"t":[1]}'
    assert not any(params["symbol"] == "OLDUSDT" for _, params in relay.calls)


def test_closed_inside_history_downloads_until_last_complete_bar(tmp_path):
    delivery = NOW - 2 * H
    coin = {"pair": "OLD/USDT:USDT", "symbol": "OLDUSDT", "launch": NOW - 10 * H,
            "status": "Closed", "delivery": delivery}
    relay = FakeRelay(coin["launch"])
    assert data.download_kline(relay, coin, "1h", tmp_path, NOW) == 8
    assert relay.calls[-1][1]["end"] + H <= delivery
