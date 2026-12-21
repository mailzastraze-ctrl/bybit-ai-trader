"""Incremental shadow data seed/funding contracts; no network."""
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "research/shadow-book/data.py"
spec = importlib.util.spec_from_file_location("shadow_data", SCRIPT)
sd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sd)

H, D = sd.H, sd.D


def test_bad_seed_and_changed_anchor_are_rebuilt(tmp_path):
    import json

    pair, other = "AAA/USDT:USDT", "BBB/USDT:USDT"
    start, end = 100 * D, 102 * D
    ts = list(range(start, end, H))
    candles = {"t": ts, **{k: [1.0] * len(ts) for k in "ohlcv"}}
    meta = {"launch": start, "end": end, "coverage": {"1h": {"usable": True, "first": ts[0], "last": ts[-1]}}}
    def put(p, k, x):
        sd.file(tmp_path, p, k).write_text(json.dumps(x))
    put(pair, "meta", meta)
    put(pair, "1h", candles)
    put(pair, "funding", {"t": [start, start + D], "r": [.001, .001]})
    put(other, "meta", meta)
    sd.prune(tmp_path, {pair: [{"timeframe": "1h"}]})
    assert not sd.file(tmp_path, other, "meta").exists()
    sd.prepare_seed(tmp_path, pair, start, end + H, ["1h"], {"1h": 60})
    assert sd.file(tmp_path, pair, "1h").exists()
    assert sd.file(tmp_path, pair, "funding").exists()
    candles["t"][1] += 1
    put(pair, "1h", candles)
    sd.prepare_seed(tmp_path, pair, start, end + H, ["1h"], {"1h": 60})
    assert not sd.file(tmp_path, pair, "1h").exists()
    put(pair, "1h", candles)
    sd.prepare_seed(tmp_path, pair, start - H, end + H, ["1h"], {"1h": 60})
    assert not list(tmp_path.glob("*.json"))


class Relay:
    def __init__(self, ts):
        self.ts = ts
        self.calls = 0

    def get(self, _path, params):
        self.calls += 1
        return {"list": [{"fundingRateTimestamp": str(t), "fundingRate": str(r)}
                         for t, r in reversed(self.ts) if t <= params["endTime"]][:200]}


def test_incremental_funding_exactly_matches_full_history_and_saves_pages():
    start = 100 * D
    full = [(start + i * 8 * H, i / 1e6) for i in range(650)]
    end = full[-1][0] + H
    seed = {"t": [t for t, _ in full[:-3]], "r": [r for _, r in full[:-3]]}
    cold, warm = Relay(full), Relay(full)
    all_rows = sd.funding_rows(cold, "AAAUSDT", start, end, {})
    incremental = sd.funding_rows(warm, "AAAUSDT", start, end, seed)
    expected = {int(x["fundingRateTimestamp"]): float(x["fundingRate"]) for x in all_rows}
    merged = dict(zip(seed["t"], seed["r"], strict=True))
    merged.update({int(x["fundingRateTimestamp"]): float(x["fundingRate"]) for x in incremental})
    assert merged == expected == dict(full)
    assert warm.calls == 1 < cold.calls
    assert len(incremental) == 3


def test_funding_revisions_and_missing_overlap_are_rejected():
    start = 100 * D
    seed = {"t": [start, start + H], "r": [.001, .002]}
    with pytest.raises(ValueError, match="revision"):
        sd.funding_rows(Relay([(start, .001), (start + H, .003)]), "AAAUSDT", start, start + 2 * H, seed)
    with pytest.raises(ValueError, match="overlap"):
        sd.funding_rows(Relay([(start + 2 * H, .004)]), "AAAUSDT", start, start + 3 * H, seed)


def test_targeted_repair_does_not_invent_missing_candles(tmp_path):
    import json

    from aitrader.research import universe as U
    step = H
    pair = "AAA/USDT:USDT"
    times = [100 * D, 100 * D + 2 * step]
    p = sd.file(tmp_path, pair, "1h")
    p.write_text(json.dumps({"t": times, **{k: [1., 1.] for k in "ohlcv"}}))
    class Klines:
        def get(self, _, params):
            assert params["start"] == params["end"] == times[0] + step
            return {"list": [[str(params["start"]), "1", "2", "1", "2", "3", "4"]]}
    U.TIMEFRAMES["1h"] = 60
    sd.repair_gaps(Klines(), {"pair": pair, "symbol": "AAAUSDT"}, "1h", tmp_path, times[-1] + step)
    assert sd.valid_series(sd.load(p), step, times[-1] + step)
    assert sd.load(p)["c"] == [1., 2., 1.]


def test_atlas_fixed_anchor_and_range_split(tmp_path):
    from aitrader.research import universe as U

    step = H // 4
    start = 100 * D
    end = start + 1001 * step
    pair = "SOL/USDT:USDT"

    class Klines:
        def __init__(self):
            self.calls = 0

        def get(self, _, params):
            self.calls += 1
            if params["end"] - params["start"] >= 500 * step:
                raise RuntimeError("bybit /v5/market/kline: 10016 svc error")
            return {"list": [[str(t), "1", "2", "1", "2", "3", "4"]
                             for t in range(params["start"], params["end"] + step, step)]}

    relay = Klines()
    coin = {"pair": pair, "symbol": "SOLUSDT", "launch": start-D, "atlas_anchor": start}
    sd.atlas_candles(relay, coin, tmp_path, end)
    result = sd.load(sd.file(tmp_path, pair, "15m"))
    assert result["t"] == list(range(start, end, step))
    assert result["q"] == [4.0] * 1001
    assert relay.calls == 4
    U.TIMEFRAMES["15m"] = 15
    assert sd.valid_series(result, step, end)
    assert sd.atlas_anchor(0, [{"frozen": "1971-01-01T12:00:00Z"}]) == 185 * D
    sd.atlas_candles(relay, coin, tmp_path, end + step)
    assert relay.calls == 5


def test_atlas_missing_first_bar_is_not_silently_accepted(tmp_path):
    start = 100 * D
    pair = "SOL/USDT:USDT"

    class Klines:
        def get(self, _, p):
            return {"list": [[str(t), "1", "2", "1", "2", "3", "4"]
                             for t in range(p["start"] + H // 4, p["end"] + H // 4, H // 4)]}

    with pytest.raises(ValueError, match="incomplete"):
        sd.atlas_candles(Klines(), {"pair": pair, "symbol": "SOLUSDT", "launch": start}, tmp_path, start + 2 * H)


def test_permanent_delisting_refusal_only_for_exact_registered_cutoff():
    terminal = {"end": 123, "at": "cutoff", "source": "announcement"}
    exc = RuntimeError("bybit /v5/market/risk-limit: 10001 params error: symbol is closed or invalid")
    assert sd.is_permanent_tier_refusal(exc, terminal)
    assert not sd.is_permanent_tier_refusal(exc, None)
    assert not sd.is_permanent_tier_refusal(RuntimeError("timeout"), terminal)
    assert not sd.is_permanent_tier_refusal(ValueError(str(exc)), terminal)
    marker = {"end": 123, "terminal_blocked": terminal}
    assert sd.is_terminal_blocked(marker, terminal, 123)
    assert not sd.is_terminal_blocked(marker, terminal, 124)
    assert not sd.is_terminal_blocked(marker, {**terminal, "source": "new"}, 123)
    assert not sd.is_terminal_blocked(marker, None, 123)
