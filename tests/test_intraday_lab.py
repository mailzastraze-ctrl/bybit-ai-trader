"""Market-wide event lab (intraday/lab.py): no look-ahead, the registered execution, null markets,
statistics, and the whole pipeline on synthetic markets without and with a planted edge."""

import sys
import warnings
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:      # the package lives outside src/** (no bot redeploy)
    sys.path.insert(0, str(ROOT))

from intraday import events as E  # noqa: E402
from intraday import lab as L  # noqa: E402
from intraday import stats as S  # noqa: E402
from intraday.panel import Panel, buckets, flipped  # noqa: E402

H = 3_600_000


def synth(T=24 * 450, N=40, seed=0, rev=0.0, qv=3e6) -> Panel:
    """Heavy-tailed coins on a market factor; `rev` > 0 makes each coin's own shock revert next hour."""
    rng = np.random.default_rng(seed)
    vol = np.exp(rng.normal(np.log(0.008), 0.3, N))
    m = rng.standard_t(4, T) * 0.004
    beta = rng.uniform(0.6, 1.4, N)
    beta[0] = 1
    e = rng.standard_t(4, (T, N)) * vol * 0.7
    r = m[:, None] * beta + e
    r[:, 0] = m
    if rev:
        r[1:] -= rev * e[:-1]
    c = 100 * np.exp(np.cumsum(r, 0))
    prev = np.vstack([c[:1], c[:-1]])
    o = prev * np.exp(rng.normal(0, 0.0005, (T, N)))
    h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, 0.003, (T, N))))
    lo = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, 0.003, (T, N))))
    fund = np.zeros((T, N))
    fund[::8] = rng.normal(0.0001, 0.0002, (len(range(0, T, 8)), N))
    fund_h = np.repeat(fund[::8], 8, axis=0)[:T] / 8
    p = Panel(t=np.arange(T, dtype=np.int64) * H + 1_700_000_000_000 // H * H, pairs=[f"C{j}/USDT:USDT" for j in range(N)],
              o=o, h=h, lo=lo, c=c, qv=np.full((T, N), qv / 24), prem=rng.normal(0, 5e-4, (T, N)),
              oi=np.exp(np.cumsum(rng.normal(0, 0.01, (T, N)), 0)), fund=fund, fund_h=fund_h,
              bucket=np.zeros((T, N), dtype=np.int8), btc=0)
    p.bucket = buckets(p)
    return p


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        yield


def test_every_feature_uses_only_the_past():
    p = synth(T=24 * 120, N=8, seed=1)
    f = E.features(p)
    cut = 24 * 90
    q = synth(T=24 * 120, N=8, seed=1)
    rng = np.random.default_rng(5)
    for k in ("o", "h", "lo", "c", "prem", "oi"):
        getattr(q, k)[cut + 1:] *= np.exp(rng.normal(0, 0.05, getattr(q, k)[cut + 1:].shape))
    g = E.features(q)
    for k in ("r", "zb", "sig", "z168", "z720", "zprem", "zr4", "zoi"):
        a, b = np.asarray(f[k])[: cut + 1], np.asarray(g[k])[: cut + 1]
        assert np.allclose(np.nan_to_num(a, nan=7.7), np.nan_to_num(b, nan=7.7)), k


def test_a_coin_takes_no_new_signal_while_its_trade_runs():
    s = np.zeros((20, 2), dtype=np.int8)
    s[[2, 3, 5, 6, 9], 0] = [1, 1, -1, 1, 1]
    s[[2, 4], 1] = [-1, 1]
    tt, jj, side = E.lock(s, 4, a=100)
    got = sorted(zip(jj.tolist(), tt.tolist(), side.tolist(), strict=True))
    assert got == [(0, 102, 1), (0, 106, 1), (1, 102, -1)]   # 103/105 locked, 106 free (102 + 4)


def test_trade_enters_next_open_stop_first_and_pays_costs_and_funding():
    T, N = 40, 2
    c = np.full((T, N), 100.0)
    p = Panel(t=np.arange(T, dtype=np.int64) * H, pairs=["BTC/USDT:USDT", "X/USDT:USDT"], o=c.copy(), h=c * 1.001,
              lo=c * 0.999, c=c.copy(), qv=np.full((T, N), 1e9), prem=np.zeros((T, N)), oi=np.ones((T, N)),
              fund=np.zeros((T, N)), fund_h=np.zeros((T, N)), bucket=np.zeros((T, N), dtype=np.int8), btc=0)
    p.o[11, 1], p.h[11, 1], p.lo[11, 1], p.c[11, 1] = 100.0, 101.0, 99.5, 100.5     # entry bar
    p.o[12, 1], p.h[12, 1], p.lo[12, 1] = 100.5, 103.0, 100.0
    p.o[13, 1] = 102.0                                                                  # exit open (hold 2)
    p.fund[12, 1] = 0.0001                                                              # settled while held
    f = {"sig": np.full((T, N), 0.01), "cf": np.cumsum(p.fund, axis=0), "elig": np.ones((T, N), dtype=bool)}
    cfg = E.Config("PREM", (("hold_h", 2), ("regime", "none"), ("z0", 1.0)))
    f["zprem"] = np.zeros((T, N))
    f["zprem"][10, 1] = -5.0                                                            # long signal at hour 10
    tr = E.simulate(cfg, f, p, (0, T))
    assert len(tr) == 1 and tr.t[0] == 10 and tr.side[0] == 1
    assert tr.gross[0] == pytest.approx((102.0 / 100.0 - 1) * 1e4)
    assert tr.cost[0] == pytest.approx(2 * (5.5 + 2.0)) and tr.fund[0] == pytest.approx(1.0)
    # the same trade stopped: 3σ√2 ≈ 4.24 % below the entry, the low of bar 12 goes through it
    p.lo[12, 1] = 95.0
    tr = E.simulate(cfg, f, p, (0, T))
    stop = 100.0 * np.exp(-3 * 0.01 * np.sqrt(2))
    assert tr.gross[0] == pytest.approx((stop / 100.0 - 1) * 1e4) and tr.exit_t[0] == 12


    # The scheduled exit at 13 makes the trade ineligible for [0, 13), even
    # if the stop happens to fire earlier. The boundary decision is causal.
    assert len(E.simulate(cfg, f, p, (0, 13))) == 0
    assert len(E.simulate(cfg, f, p, (0, 14))) == 1
    f["zprem"][9, 1] = -5.0
    f["zprem"][10, 1] = 0.0
    f["zprem"][11, 1] = -5.0
    # On a new window only its own signals can open or lock out a position.
    later = E.simulate(cfg, f, p, (11, 20))
    assert later.t.tolist() == [11]


def test_calibration_counts_only_the_planted_rule():
    rows = (0, 24 * 60)
    days = np.arange(60)
    gross = np.where(days % 2 == 0, -60.0, 10.0)
    trades = E.Trades(
        days * 24, days * 0, days * 0 + 1, gross, days * 0 + 15.0, days * 0,
        days * 0, days * 24 + 1, days * 0 + 1.0, days * 0 + 1.0, days * 0 > 0,
    )
    planted = L.planted_scores(trades, rows)
    too_few = L.planted_scores(trades.take(days < 10), rows)
    results = [{"seed": 1, "max": 3.0}, {"seed": 10_001, "plant": planted},
               {"seed": 10_002, "plant": too_few}]
    report = L.calibration(results, 3.0)
    assert report["eligible_markets"] == 1
    assert report["detected_by_bp"]["30.0"] == 0
    assert report["detected_by_bp"]["60.0"] == 1
    assert report["power_by_bp"]["60.0"] == 0.5


def test_null_market_keeps_volatility_and_comovement_but_not_direction():
    p = synth(T=24 * 60, N=6, seed=3)
    q = flipped(p, 7)
    r = np.diff(np.log(p.c), axis=0)
    rq = np.diff(np.log(q.c), axis=0)
    assert np.allclose(np.abs(r), np.abs(rq))
    sign = np.sign(rq / r)
    assert np.all(sign == sign[:, :1])                       # one sign per hour for every coin
    assert np.all(q.h >= np.maximum(q.o, q.c) - 1e-9) and np.all(q.lo <= np.minimum(q.o, q.c) + 1e-9)
    assert 0.4 < np.mean(sign[:, 0] > 0) < 0.6


def test_statistics():
    rng = np.random.default_rng(2)
    d = rng.normal(0, 1, (20, 300))
    d[4] += 0.4
    assert S.spa(d, B=500)["p"] < 0.01
    assert S.spa(rng.normal(-0.05, 1, (20, 300)), B=500)["p"] > 0.2
    x = np.zeros(1500)
    e = rng.normal(size=1500)
    for i in range(1, 1500):
        x[i] = 0.6 * x[i - 1] + e[i]
    assert S.block_length(x) > 3 * S.block_length(e)
    assert S.dsr(rng.normal(0.3, 1, 300), 100, 0.004) > 0.95 > S.dsr(rng.normal(0.0, 1, 300), 100, 0.004)
    y, mu, tau2 = S.shrink(np.array([10.0, -5, 3, 40]), np.array([25.0, 25, 25, 400]))
    assert abs(y[3] - mu) < abs(40 - mu)                    # the noisy estimate is pulled hardest


def test_registered_grid_is_what_the_lab_searches():
    cfgs = E.configs()
    reg = E.registry()
    assert len(cfgs) == sum(int(np.prod([len(v) for v in h["grid"].values()])) for h in reg["hypotheses"].values())
    assert L.PLANT in cfgs


@pytest.mark.parametrize("rev,expect", [(0.0, False), (0.3, True)])
def test_pipeline_rejects_noise_and_confirms_a_real_edge(tmp_path, rev, expect):
    p = synth(T=24 * 450, N=40, seed=11, rev=rev)
    rep = L.run(p, tmp_path, nulls=10, workers=1)
    assert (tmp_path / "REPORT.md").exists() and (tmp_path / "choices.json").exists()
    assert ("REV" in rep["confirmed"]) is expect
    import json
    ex = json.loads((tmp_path / "export.json").read_text())     # what the control room shows
    assert len(ex["variants"]) == len(E.configs()) * len(L.GROUPS) and ex["details"]
    vid = next(iter(ex["details"]))
    d = ex["details"][vid]
    assert {"curve", "coins", "trades", "pairs", "periods"} <= set(d) and len(d["trades"][0]) == 11
    assert next(v for v in ex["variants"] if v["vid"] == vid)["detail"] is True
    assert rep["calibration"]["gate"] == "G1"
    assert ex["execution_windows"] == "flat-purged-v1"
    for variant in ex["variants"]:
        if variant.get("detail"):
            data = ex["details"][variant["vid"]]
            assert ("sealed" in data["periods"]) == variant["chosen"]
    if not expect:
        assert rep["confirmed"] == []


def test_spa_selected_rule_must_beat_the_family_maximum():
    rng = np.random.default_rng(8)
    d = rng.normal(size=(20, 300))
    d[0] += 0.7
    d[1] -= 0.2
    leader = S.spa(d, B=500, mean_block=5, selected=0)
    weaker = S.spa(d, B=500, mean_block=5, selected=1)
    assert leader["p"] == weaker["p"] == leader["p_selected"] == 1 / 501
    assert weaker["p_selected"] > 0.95
    assert S.blocked_max_p(d, 0) < 0.05 < S.blocked_max_p(d, 1)
    d[1, 5] = np.nan
    assert S.spa(d, B=500)["p"] == 1
