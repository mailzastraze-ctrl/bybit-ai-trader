"""«Контекст рынка и мета-фильтр» (research/context/context.py, 15.12.2026): features use only what was known before the entry; the
walk-forward model learns only from trades closed before its quarter; a real context effect is found, noise is not."""
import gzip
import importlib.util
import json
import math
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "research" / "context" / "context.py"
pytestmark = pytest.mark.skipif(not SRC.exists(), reason="research/context is not mounted")
H4 = 4 * 3600 * 1000
T0 = 1_640_995_200_000   # 2022-01-01


@pytest.fixture(scope="module")
def cx():
    spec = importlib.util.spec_from_file_location("context", SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _coin(n=6000, seed=1, crowd=None):
    rng = np.random.default_rng(seed)
    t = [T0 + i * H4 for i in range(n)]
    px = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    ls = crowd if crowd is not None else 0.5 + 0.1 * np.sin(np.arange(n) / 37)
    return {"kline": [[t[i], px[i], px[i], px[i], px[i], 1.0] for i in range(n)],
            "funding": [[t[i], 0.0001 * math.sin(i / 11)] for i in range(0, n, 2)],
            "oi": [[t[i], 1e6 * (1 + 0.1 * math.sin(i / 29))] for i in range(n)],
            "ls": [[t[i], float(ls[i])] for i in range(n)]}


def test_values_are_used_only_after_they_are_known(cx):
    s = cx.Series([[T0, 1.0], [T0 + H4, 2.0]], ts_offset=H4)
    assert math.isnan(s.last(T0 + H4))             # the first value is known exactly at T0 + 4h: not before
    assert s.last(T0 + H4 + 1) == 1.0
    assert s.last(T0 + 2 * H4 + 1) == 2.0


def test_features_never_see_the_entry_candle(cx):
    c = _coin(800)
    cs = cx.coin_series(c)
    glob = {"fng": cx.Series([[T0, 50.0]], cx.DAY), "dvol": cx.Series([])}
    at = T0 + 600 * H4
    f1 = cx.features_at(cs, cs, glob, at, 1)
    for k in ("kline", "oi", "ls"):            # a wild value in the 4h period that ends at the entry and later
        for r in c[k]:
            if r[0] >= at - H4:
                r[1:] = [1e9] * (len(r) - 1)
    f2 = cx.features_at(cx.coin_series(c), cx.coin_series(c), glob, at, 1)
    assert all((math.isnan(f1[n]) and math.isnan(f2[n])) or abs(f1[n] - f2[n]) < 1e-12 for n in cx.NAMES)
    assert f1["crowd"] == pytest.approx(-cx.features_at(cs, cs, glob, at, -1)["crowd"])   # by the trade's direction


def _trades(rng, n, effect):
    """Trades whose result depends on the crowd (effect) or on nothing."""
    rows = []
    for i in range(n):
        e = T0 + 200 * H4 + int(i * 4.5 * H4)
        d = 1 if rng.random() < 0.5 else -1
        crowd = rng.uniform(-0.2, 0.2)
        ret = rng.normal(0.3 - effect * 30 * crowd, 2.0)
        f = {k: rng.normal() for k in ("funding", "funding_z", "oi_1d", "oi_7d", "vol_ratio", "mom_7d", "btc_7d", "fng", "dvol_z")}
        f["crowd"] = crowd
        rows.append({"id": "s", "pair": "X/USDT:USDT", "role": "active" if i % 2 else "retired", "entry": e, "exit": e + 3 * H4,
                     "dir": d, "ret": float(ret), "f": f})
    return rows


def test_the_walk_forward_learns_only_from_the_past(cx):
    rng = np.random.default_rng(3)
    rows = _trades(rng, 1500, 1.0)
    wf = cx.walk_forward(rows)
    first_q = wf["per_q"][0]
    assert first_q["train"] >= cx.MIN_TRAIN
    a = cx.quarter_start(first_q["quarter"])
    assert sum(1 for r in rows if r["exit"] < a) == first_q["train"]


def test_a_real_context_effect_is_found_and_noise_is_not(cx):
    good_rows = _trades(np.random.default_rng(5), 1600, 1.0)
    good = cx.judge(sorted(good_rows, key=lambda r: r["entry"]), cx.walk_forward(good_rows))
    assert good["status"] == "есть" and good["criteria"]["a"] and good["mean_kept"] > good["mean_skipped"]
    noise_rows = _trades(np.random.default_rng(9), 1600, 0.0)
    noise = cx.judge(sorted(noise_rows, key=lambda r: r["entry"]), cx.walk_forward(noise_rows))
    assert not noise["passed"]


def test_offline_run_writes_the_result(cx, tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    for sym, seed in (("XUSDT", 1), ("BTCUSDT", 2)):
        (cache / f"{sym}.json.gz").write_bytes(gzip.compress(json.dumps(_coin(3000, seed)).encode()))
    (cache / "global.json.gz").write_bytes(gzip.compress(json.dumps({"fng": [[T0, 40.0]], "dvol": [[T0, 60.0]]}).encode()))
    rng = np.random.default_rng(1)
    tr = [[T0 + 300 * H4 + i * 6 * H4, T0 + 300 * H4 + i * 6 * H4 + 3 * H4, 1 if i % 2 else -1, float(rng.normal()), "stop"]
          for i in range(400)]
    (tmp_path / "trades.json").write_text(json.dumps({"strategies": {"s": {"pair": "X/USDT:USDT", "role": "active", "trades": tr}}}))
    (tmp_path / "appr.json").write_text(json.dumps({"approved": {"X/USDT:USDT": "s"}}))
    cx.main(["--cache", str(cache), "--out", str(tmp_path / "out"), "--trades", str(tmp_path / "trades.json"),
             "--approvals", str(tmp_path / "appr.json"), "--offline"])
    res = json.loads((tmp_path / "out" / "result.json").read_text())
    assert res["data"]["trades"] == 400 and res["test"]["status"] == "есть" and res["now"]["coins"][0]["coin"] == "X"
    assert (tmp_path / "out" / "REPORT.md").read_text().startswith("# Контекст рынка")


class _FakeRelay:
    """Bybit answers from one in-memory 4h history (newest first), counting calls."""
    def __init__(self, t0, n):
        self.t = [t0 + i * H4 for i in range(n)]
        self.calls = 0

    def get(self, path, p):
        self.calls += 1
        lo, hi = int(p.get("startTime", p.get("start", 0)) or 0), int(p.get("endTime", p.get("end", 10 ** 15)))
        ts = [t for t in self.t if lo <= t <= hi][::-1][: int(p.get("limit", 200))]
        if path.endswith("kline"):
            return {"list": [[str(t), "1", "1", "1", "1", "1"] for t in ts]}
        if path.endswith("funding/history"):
            return {"list": [{"fundingRateTimestamp": str(t), "fundingRate": "0.0001"} for t in ts]}
        if path.endswith("open-interest"):
            return {"list": [{"timestamp": str(t), "openInterest": "5"} for t in ts], "nextPageCursor": ""}
        return {"list": [{"timestamp": str(t), "buyRatio": "0.5"} for t in ts]}


def test_an_earlier_start_refetches_the_history_the_cache_never_had(cx):
    r = _FakeRelay(T0, 3000)
    late = cx.fetch_coin(r, "X/USDT:USDT", T0 + 2000 * H4, {})
    assert late["kline"][0][0] == T0 + 2000 * H4 and late["floor"]["kline"] == T0 + 2000 * H4
    again = cx.fetch_coin(r, "X/USDT:USDT", T0 + 2000 * H4, late)       # same start: only the new end is asked for
    assert again["kline"][0][0] == T0 + 2000 * H4
    early = cx.fetch_coin(r, "X/USDT:USDT", T0, again)                   # an earlier start: the whole history
    assert early["kline"][0][0] == T0 and len(early["kline"]) == 3000 and early["floor"]["kline"] == T0
