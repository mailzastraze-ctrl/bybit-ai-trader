"""Portfolio lab (patch 29.11.2026): engine on hand-computed examples, no look-ahead, 1x, market
neutrality, registration once + append-only forward, data alignment, desk diagnostic."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:      # the package lives outside src/** (no bot redeploy)
    sys.path.insert(0, str(ROOT))

from portfolio import book, data, engine, hypotheses  # noqa: E402
from portfolio.__main__ import diag_summary  # noqa: E402

DAY = 86_400_000


# ------------------------------------------------------------------ engine
def test_engine_hand_example_fee_return_funding_and_drift():
    # day 0: buy coin A with the whole book; day 1: A +10 %, funding 0.03 %; target unchanged
    target = np.array([[1.0, 0.0], [1.0, 0.0], [0.0, 0.0]])
    ret = np.array([[0.0, 0.0], [0.10, 0.0], [-0.05, 0.0]])
    fund = np.array([[0.0, 0.0], [0.0003, 0.0], [0.0, 0.0]])
    s = engine.simulate(target, ret, fund, cost=0.001, band=0.0)
    assert s["costs"][0] == pytest.approx(-0.001)            # turnover 1.0 × 10 bp
    assert s["net"][0] == pytest.approx(-0.001)
    assert s["gross"][1] == pytest.approx(0.10)
    assert s["funding"][1] == pytest.approx(-0.0003)          # a long pays positive funding
    # drift: 1.1 / 1.0997 = 1.000273 of equity > 1x → trimmed back to 1.0, and the trim is a trade
    assert s["turnover"][1] == pytest.approx(1.1 / 1.0997 - 1.0)
    assert s["gross_exp"][1] == pytest.approx(1.0)
    # day 2: −5 % on the full book, then closed (turnover 1.0)
    assert s["gross"][2] == pytest.approx(-0.05)
    assert s["turnover"][2] == pytest.approx(1.0)
    assert s["gross_exp"][2] == 0


def test_short_receives_positive_funding_and_band_skips_small_trades():
    target = np.array([[-0.5, 0.5], [-0.502, 0.498], [-0.5, 0.5]])
    ret = np.zeros((3, 2))
    fund = np.array([[0, 0], [0.001, 0.001], [0, 0]], dtype=float)
    s = engine.simulate(target, ret, fund, cost=0.001, band=0.25)
    assert s["funding"][1] == pytest.approx(0.0)              # −0.5·(−0.001) + −(0.5·0.001) = 0
    s2 = engine.simulate(np.array([[-1.0], [-1.0]]), np.zeros((2, 1)), np.array([[0.0], [0.001]]))
    assert s2["funding"][1] == pytest.approx(0.001)           # the short collects
    assert s["turnover"][1] == 0                              # 0.4 % off target < 25 % band
    assert s["turnover"][0] == pytest.approx(1.0)
    # a small new name still opens, a 30 % deviation is corrected, a reversal always trades
    s3 = engine.simulate(np.array([[0.002, 0.5], [0.002, 0.35], [-0.002, 0.35]]), np.zeros((3, 2)), None, band=0.25)
    assert s3["turnover"][0] == pytest.approx(0.502)
    assert s3["turnover"][1] == pytest.approx(0.15)
    assert s3["turnover"][2] == pytest.approx(0.004)


def test_book_never_exceeds_1x():
    rng = np.random.default_rng(1)
    target = rng.normal(0, 1.5, (200, 8))                     # gross up to ~10x asked
    ret = rng.normal(0, 0.05, (200, 8))
    s = engine.simulate(target, ret, None, band=0.0)
    assert s["gross_exp"].max() <= 1.0 + 1e-9


def test_vol_target_uses_only_the_past_and_stays_within_1x():
    rng = np.random.default_rng(2)
    ret = rng.normal(0, 0.04, (150, 3))
    raw = np.tile([0.5, -0.25, 0.25], (150, 1))
    w = engine.vol_target(raw, ret, 0.10, 60, 40)
    assert np.all(w[:40] == 0)                                # no history → no position
    assert np.abs(w).sum(axis=1).max() <= 1.0 + 1e-9
    ret2 = ret.copy()
    ret2[100:] *= 5                                           # change the future
    w2 = engine.vol_target(raw, ret2, 0.10, 60, 40)
    assert np.allclose(w[:100], w2[:100])


# ------------------------------------------------------------------ hypotheses
def _panel(T=320, N=30, seed=3):
    rng = np.random.default_rng(seed)
    r = rng.normal(0.0, 0.04, (T, N)) + rng.normal(0, 0.02, (T, 1))
    close = 100 * np.exp(np.cumsum(r, axis=0))
    close[:60, 25:] = np.nan                                  # five late listings
    qvol = close * np.sort(rng.uniform(1e5, 1e7, (1, N)))[:, ::-1]   # BTC, ETH the most traded
    fund = rng.normal(0.0001, 0.0003, (T, N))
    fund_obs = np.isfinite(close)
    fund[~fund_obs] = 0.0
    pairs = ["BTC/USDT:USDT", "ETH/USDT:USDT"] + [f"C{i}/USDT:USDT" for i in range(N - 2)]
    return {"t": 1_700_000_000_000 // DAY * DAY + np.arange(T) * DAY, "pairs": pairs, "status": ["Trading"] * N,
            "close": close, "qvol": qvol, "fund": fund, "fund_obs": fund_obs}


def _spec(construction, **params):
    return {"id": "HX", "construction": construction, "params": params, "registered": "2023-11-01",
            "universe": {"top": 20, "min_days": 90, "liq_days": 30},
            "book": {"target_vol": 0.10, "vol_window": 60, "cost": 0.001, "band": 0.25}}


@pytest.mark.parametrize("construction", sorted(hypotheses.BUILDERS))
def test_no_look_ahead(construction):
    p = _panel()
    w = hypotheses.targets(p, _spec(construction))
    q = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in p.items()}
    k = 250
    rng = np.random.default_rng(9)
    q["close"][k + 1:] *= np.exp(rng.normal(0, 0.3, q["close"][k + 1:].shape))
    q["qvol"][k + 1:] *= 50
    q["fund"][k + 1:] = rng.normal(0, 0.01, q["fund"][k + 1:].shape)
    w2 = hypotheses.targets(q, _spec(construction))
    assert np.allclose(w[:k + 1], w2[:k + 1]), "a weight depends on later data"
    assert np.abs(w).sum(axis=1).max() <= 1.0 + 1e-9
    assert np.abs(w[-60:]).sum() > 0, "the hypothesis never trades"


@pytest.mark.parametrize("construction", ["xs_momentum", "funding_carry", "alt_drift"])
def test_market_neutral_constructions_are_dollar_neutral(construction):
    p = _panel()
    ok = hypotheses.eligible(p, 20, 90, 30)
    raw = hypotheses.BUILDERS[construction](p, {}, ok)
    live = np.abs(raw).sum(axis=1) > 0
    assert live.sum() > 100
    assert np.allclose(raw[live].sum(axis=1), 0.0, atol=1e-9)
    assert np.allclose(np.abs(raw[live]).sum(axis=1), 1.0)
    assert not np.any((raw != 0) & ~ok), "a weight outside the point-in-time universe"


def test_alt_drift_is_long_btc_and_short_the_rest_without_eth():
    p = _panel()
    ok = hypotheses.eligible(p, 20, 90, 30)
    raw = hypotheses.alt_drift(p, {"exclude": ["ETH/USDT:USDT"]}, ok)
    live = np.abs(raw).sum(axis=1) > 0
    assert np.allclose(raw[live, 0], 0.5) and np.all(raw[live, 1] == 0) and np.all(raw[live, 2:] <= 0)


def test_universe_is_point_in_time():
    p = _panel()
    ok = hypotheses.eligible(p, 20, 90, 30)
    assert ok.sum(axis=1).max() <= 20
    assert not ok[:150, 25:].any()                            # listed on day 60, eligible from day 149


# ------------------------------------------------------------------ book
def test_registration_once_forward_append_only_and_spec_lock():
    p = _panel(T=600)
    reg = book.day_str(int(p["t"][570]))
    spec = _spec("xs_momentum") | {"id": "H4", "registered": reg, "title": "x"}
    now = int(p["t"][-1]) + 2 * DAY
    q = {k: (v[:590].copy() if isinstance(v, np.ndarray) else v) for k, v in p.items()}
    rec = book.run_book(q, [spec], None, now)
    h = rec["hypotheses"]["H4"]
    assert h["registration"]["sealed"]["days"] > 0 and h["registration"]["history"]["days"] > 0
    assert [r[0] for r in h["forward"]["days"]][0] == book.day_str(int(p["t"][571]))
    assert len(h["forward"]["days"]) == 590 - 571
    sealed = json.dumps(h["registration"]["sealed"], sort_keys=True)
    rec = json.loads(json.dumps(rec))                         # as stored on disk
    p2 = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in p.items()}
    p2["close"][500:585] *= 1.01 ** np.arange(85)[:, None]    # history "revised" afterwards
    rec2 = book.run_book(p2, [spec], rec, now)
    h2 = rec2["hypotheses"]["H4"]
    assert json.dumps(h2["registration"]["sealed"], sort_keys=True) == sealed   # never recomputed
    assert len(h2["forward"]["days"]) == 600 - 571            # new days appended
    assert h2["forward"]["revisions"] > 0                     # old days kept, the change counted
    assert h2["forward"]["days"][:5] == rec["hypotheses"]["H4"]["forward"]["days"][:5]
    changed = spec | {"params": {"lookbacks": [3]}}
    n = len(h2["forward"]["days"])
    rec3 = book.run_book(p2, [changed], json.loads(json.dumps(rec2)), now + DAY)
    assert rec3["hypotheses"]["H4"]["spec_changed"] and len(rec3["hypotheses"]["H4"]["forward"]["days"]) == n
    assert "H4" in book.report(rec3)


def test_partial_download_day_is_not_recorded():
    p = _panel(T=400)
    p["close"][395:, 5:] = np.nan                            # most coins missing from day 395
    reg = book.day_str(int(p["t"][370]))
    rec = book.run_book(p, [_spec("tsmom_portfolio") | {"id": "H1p", "registered": reg}], None, int(p["t"][-1]))
    assert book.day_str(int(p["t"][394])) == rec["hypotheses"]["H1p"]["forward"]["days"][-1][0]


def test_dd_limit_quantile_grows_with_horizon():
    rng = np.random.default_rng(5)
    h = rng.normal(0.0003, 0.01, 500)
    a, b = book.dd_limit(h, 10), book.dd_limit(h, 120)
    assert a is not None and b is not None and 0 < a < b < 1


# ------------------------------------------------------------------ data
def test_panel_alignment_and_funding_days(tmp_path):
    t0 = 1_767_225_600_000                                    # 2026-01-01 00:00 UTC
    coins = [{"pair": "AAA/USDT:USDT", "symbol": "AAAUSDT", "status": "Trading"},
             {"pair": "BBB/USDT:USDT", "symbol": "BBBUSDT", "status": "Closed"}]
    (tmp_path / "coins.json").write_text(json.dumps({"coins": coins, "refresh": {"coins": 2}}))
    for c, start, n in ((coins[0], t0, 40), (coins[1], t0 + 5 * DAY, 35)):
        ts = [start + i * DAY for i in range(n)]
        d = {"t": ts, "o": [1.0] * n, "h": [1.0] * n, "l": [1.0] * n, "c": [float(i + 1) for i in range(n)], "v": [2.0] * n}
        (tmp_path / data.series_file(c["pair"], "1d")).write_text(json.dumps(d))
    # AAA: funding at 08:00 and 16:00 of day 0 and at 00:00 of day 1 → all paid during day 0
    f = {"t": [t0 + 8 * 3_600_000, t0 + 16 * 3_600_000, t0 + DAY], "r": [0.001, 0.002, 0.003]}
    (tmp_path / data.series_file("AAA/USDT:USDT", "funding")).write_text(json.dumps(f))
    p = data.load_panel(tmp_path)
    assert p["close"].shape == (40, 2) and np.isnan(p["close"][4, 1]) and p["close"][5, 1] == 1.0
    assert p["fund"][0, 0] == pytest.approx(0.006) and p["fund"][1, 0] == 0
    assert p["fund_obs"][0, 0] and not p["fund_obs"][1, 0]
    assert p["qvol"][2, 0] == pytest.approx(6.0)
    assert p["status"] == ["Trading", "Closed"]


def test_crypto_perps_filters_stables_tradfi_and_other_contracts():
    rows = [
        {"contractType": "LinearPerpetual", "quoteCoin": "USDT", "settleCoin": "USDT", "status": "Trading", "baseCoin": "SOL", "symbol": "SOLUSDT", "launchTime": "1"},
        {"contractType": "LinearPerpetual", "quoteCoin": "USDT", "settleCoin": "USDT", "status": "Closed", "baseCoin": "OLD", "symbol": "OLDUSDT"},
        {"contractType": "LinearPerpetual", "quoteCoin": "USDT", "settleCoin": "USDT", "status": "Trading", "baseCoin": "USDC", "symbol": "USDCUSDT"},
        {"contractType": "LinearPerpetual", "quoteCoin": "USDT", "settleCoin": "USDT", "status": "Trading", "baseCoin": "AAPL", "symbol": "AAPLUSDT", "marketRegion": "US"},
        {"contractType": "LinearFutures", "quoteCoin": "USDT", "settleCoin": "USDT", "status": "Trading", "baseCoin": "BTC", "symbol": "BTCUSDT-26DEC"},
        {"contractType": "LinearPerpetual", "quoteCoin": "USDT", "settleCoin": "USDT", "status": "Trading", "baseCoin": "SOL", "symbol": "SOLUSDT"},
    ]
    out = data.crypto_perps(rows)
    assert [(r["symbol"], r["status"]) for r in out] == [("OLDUSDT", "Closed"), ("SOLUSDT", "Trading")]


# ------------------------------------------------------------------ desk diagnostic
def _row(rank, total, drift, turnover, luck=False):
    return {"rank": rank, "path_total": total, "drift": drift, "timing": total - drift,
            "drift_share": drift / total if total > 0 else None, "time_long": 0.2, "time_short": 0.3,
            "pnl_long_pct": 1.0, "pnl_short_pct": 3.0, "turnover_usd_day": turnover, "beats_luck": luck}


def test_diag_summary_counts_and_buckets():
    rows = [_row(0, 1.0, 0.8, 60e6, True), _row(0, 1.0, 0.2, 20e6), _row(0, 0.5, 0.9, 1e6), _row(1, 1.0, 1.0, 1e6)]
    d = diag_summary(rows, "r1")
    s = d["summary"]
    assert (s["desks"], s["drift_led"], s["timing_led"], s["timing_negative"]) == (3, 2, 1, 1)
    assert [b["desks"] for b in d["buckets"]] == [1, 1, 0, 1]
    assert d["buckets"][0]["beats_luck"] == 1
    assert "Desk diagnostic" in book.diagnostics_md(d)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_node_drift_timing_split():
    js = ("const D=require(process.argv[1]);"
          "const c=[100,110,121,133.1,146.41];"            # +10 % every bar
          "const r=D.decompose({c},[{dir:1,ei:0,xi:4}],0);"
          "const s=D.decompose({c},[{dir:-1,ei:0,xi:2}],0);"
          "console.log(JSON.stringify([r,s]))")
    out = subprocess.run(["node", "-e", js, str(ROOT / "screener" / "diagnose.js")], capture_output=True, text=True, check=True)
    long_all, short_half = json.loads(out.stdout)
    assert long_all["total"] == pytest.approx(0.4) and long_all["drift"] == pytest.approx(0.4)
    assert long_all["timing"] == pytest.approx(0.0, abs=1e-12)                  # constant drift: no timing
    assert short_half["total"] == pytest.approx(-0.2) and short_half["drift"] == pytest.approx(-0.2)
    assert short_half["timeShort"] == pytest.approx(0.5)
