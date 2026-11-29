"""Cameron event lab (docs/ROSS_CAMERON.md): exits on hand-computed bars, each setup on a hand-made
session, no look-ahead, R after costs and funding, gapper events on hourly bars, the null models,
and the sealed-year protocol (closed until opened once, then frozen; a changed spec is never
re-registered)."""

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:      # the package lives outside src/** (no bot redeploy)
    sys.path.insert(0, str(ROOT))

from cameron import data, events, lab, sim  # noqa: E402
from cameron.__main__ import estimate  # noqa: E402

SPECS = ROOT / "research" / "cameron" / "hypotheses"
MIN, HOUR, DAY = 60_000, 3_600_000, 86_400_000


def spec(hid: str) -> dict:
    return json.loads((SPECS / f"{hid.lower()}.json").read_text())


def session(bars, s0=0, hod0=0.0, slip=0.0, taker=0.0, t0=1_700_000_000_000 // HOUR * HOUR, **kw):
    a = np.asarray(bars, dtype=float)
    n = len(a)
    v = a[:, 4] if a.shape[1] > 4 else np.ones(n)
    return sim.Session(t=t0 + np.arange(n) * MIN, o=a[:, 0], h=a[:, 1], l=a[:, 2], c=a[:, 3], v=v, s0=s0,
                       hod0=hod0, slip=slip, taker=taker, **kw)


# ------------------------------------------------------------------ exits
def test_half_at_2r_then_breakeven_and_r_after_fees():
    s = session([[100, 100.5, 99.8, 100.2], [100.2, 102.5, 100.1, 102.0], [101.0, 101.2, 99.5, 99.6]], taker=0.00055)
    m = sim.manage(s, 0, 100.0, 99.0, +1, 1, on_open=True)
    assert m["x1"][0] == pytest.approx(102.0) and m["i1"][0] == 1          # target 100 + 2 × 1
    # stop → max(entry 100, low of the completed bar 1 = 100.1); bar 2 trades below it
    assert m["x2"][0] == pytest.approx(100.1) and m["i2"][0] == 2
    r = sim.r_multiples(s, m)
    assert r["R_gross"][0] == pytest.approx(1.05)                          # ½ × 2R + ½ × 0.1R
    fees = 0.00055 * (1 + 0.5 * 1.02 + 0.5 * 1.001)
    assert r["R"][0] == pytest.approx((0.0105 - fees) / 0.01)
    # on 5-minute trailing the stop stays at the entry until a 5m bar completes
    m5 = sim.manage(s, 0, 100.0, 99.0, +1, 5, on_open=True)
    assert m5["x2"][0] == pytest.approx(100.0) and m5["i2"][0] == 2


def test_stop_before_target_in_the_same_bar_and_gap_through_the_stop():
    s = session([[100, 100.1, 99.9, 100], [100, 103, 98.5, 102]])
    m = sim.manage(s, 0, 100.0, 99.0, +1, 1, on_open=True)
    assert np.isnan(m["x1"][0]) and m["x2"][0] == pytest.approx(99.0)       # conservative: the stop first
    s2 = session([[100, 100.1, 99.9, 100], [98.0, 98.5, 97.0, 98.2]], slip=0.001)
    m2 = sim.manage(s2, 0, 100.0, 99.0, +1, 1, on_open=True)
    assert m2["x2"][0] == pytest.approx(98.0 * 0.999)                      # gap: the open, minus slippage
    assert sim.r_multiples(s2, m2)["R_gross"][0] == pytest.approx(-2.098)                  # (97.902 / 100 − 1) / 1 %


def test_entry_bar_counts_only_what_its_close_proves():
    # broke out to 101 (fill 100.5), low 98 – but closed above the fill: the low came first
    s = session([[99.5, 101, 98, 100.8], [100.8, 101, 100.6, 100.9]])
    m = sim.manage(s, 0, 100.5, 99.5, +1, 1, on_open=False)
    assert m["i2"][0] == 1 and m["x2"][0] == pytest.approx(100.9)          # session end, not the stop
    # closed below the fill and the low went through the stop: stopped in the entry bar
    s2 = session([[99.5, 101, 98, 99.0], [99, 99, 99, 99]])
    m2 = sim.manage(s2, 0, 100.5, 99.5, +1, 1, on_open=False)
    assert m2["i2"][0] == 0 and m2["x2"][0] == pytest.approx(99.5)


def test_trail_on_completed_5m_lows_and_the_short_mirror():
    bars = [[100, 100.2, 99.9, 100.1]] * 5 + [[100.1, 102.5, 100.0, 102.2]] + [[102.2, 102.6, 101.6, 102.4]] * 4 \
        + [[102.4, 102.5, 101.5, 101.6]] * 3
    s = session(bars)
    m = sim.manage(s, 0, 100.0, 99.0, +1, 5, on_open=True)
    assert m["i1"][0] == 5                                                 # 2R = 102
    # after the second 5m bar (minutes 5–9, low 100.0) the stop is max(entry 100, 100.0) = 100;
    # minutes 10–12 never trade below it → closed at the session end
    assert m["i2"][0] == 12 and m["x2"][0] == pytest.approx(101.6)
    bars2 = [[100, 100.1, 99.8, 99.9]] * 5 + [[99.9, 100, 97.5, 97.8]] + [[97.8, 98.6, 97.7, 98.0]] * 4 + [[98.0, 98.7, 97.9, 98.6]]
    s2 = session(bars2)
    m2 = sim.manage(s2, 0, 100.0, 101.0, -1, 5, on_open=True)
    assert m2["x1"][0] == pytest.approx(98.0)                              # short target 100 − 2 × 1
    assert m2["x2"][0] == pytest.approx(98.6) and m2["i2"][0] == 10        # trail = high of minutes 5–9


def test_funding_inside_the_trade_is_paid_by_the_long_and_received_by_the_short():
    t0 = 1_700_000_000_000 // HOUR * HOUR
    bars = [[100, 100.1, 99.9, 100]] * 10
    s = session(bars, t0=t0, fund_t=np.asarray([t0 + 5 * MIN]), fund_r=np.asarray([0.001]))
    lg = sim.r_multiples(s, sim.manage(s, 0, 100.0, 99.0, +1, 1, on_open=True))
    sh = sim.r_multiples(s, sim.manage(s, 0, 100.0, 101.0, -1, 1, on_open=True))
    assert lg["fund"][0] == pytest.approx(0.1) and lg["R"][0] == pytest.approx(-0.1)    # 0.1 % of a 1 % risk
    assert sh["fund"][0] == pytest.approx(-0.1) and sh["R"][0] == pytest.approx(0.1)


def test_vectorized_exits_equal_one_by_one():
    rng = np.random.default_rng(3)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.003, 200)))
    o = np.concatenate([[100], c[:-1]])
    h, lo = np.maximum(o, c) * (1 + rng.uniform(0, 0.002, 200)), np.minimum(o, c) * (1 - rng.uniform(0, 0.002, 200))
    s = session(np.c_[o, h, lo, c], slip=0.0005, taker=0.00055)
    ks = rng.integers(0, 199, 40)
    F = s.o[ks] * 1.0005
    for tf in (1, 5):
        mv = sim.manage(s, ks, F, F * 0.99, +1, tf, on_open=True)
        for j in range(len(ks)):
            m1 = sim.manage(s, ks[j], F[j], F[j] * 0.99, +1, tf, on_open=True)
            assert m1["i2"][0] == mv["i2"][j] and m1["x2"][0] == pytest.approx(mv["x2"][j])
            assert np.isnan(m1["x1"][0]) == np.isnan(mv["x1"][j])


# ------------------------------------------------------------------ setups
def flat(n, p=100.0):
    return [[p, p + 0.05, p - 0.05, p]] * n


def test_h9_micro_pullback_hand_example():
    sp = spec("H9")
    bars = flat(5) + [[100, 101.0, 99.95, 100.9],      # 5: new high of day 101
                      [100.9, 100.95, 100.3, 100.4],   # 6: red pause, low 100.3, high 100.95
                      [100.4, 101.3, 100.35, 101.2],   # 7: breaks 100.95 → entry, stop 100.3
                      [101.2, 103.5, 101.1, 103.2]] + flat(3, 103.2)
    s = session(bars, s0=0, hod0=100.05, slip=0.0)
    trades = sim.scan_pullback(s, sp["params"], sp["risk_bounds"])
    assert len(trades) == 1
    tr = trades[0]
    assert tr["k"] == 7 and tr["F"] == pytest.approx(100.95) and tr["S"] == pytest.approx(100.3)
    assert tr["m"]["x1"][0] == pytest.approx(100.95 + 2 * 0.65)            # 2R hit on bar 8
    # the same pause below VWAP is no setup
    s_low = session(bars, s0=0, hod0=100.05, pv0=1e9 * 102.0, v0=1e9)
    assert sim.scan_pullback(s_low, sp["params"], sp["risk_bounds"]) == []
    # no entry before s0 (warm-up)
    assert sim.scan_pullback(session(bars, s0=8, hod0=100.05), sp["params"], sp["risk_bounds"]) == []


def test_h10_bull_flag_needs_two_or_three_red_5m_candles():
    sp = spec("H10")
    up = [[100, 100.6, 99.9, 100.5], [100.5, 101.2, 100.4, 101.1], [101.1, 101.8, 101.0, 101.7],
          [101.7, 102.4, 101.6, 102.3], [102.3, 103.0, 102.2, 102.9]]                # 5m bar 0: high 103 (HOD)
    red1 = [[102.9, 102.95, 102.2, 102.4]] + [[102.4, 102.5, 102.1, 102.2]] * 4      # 5m bar 1: red, high 102.95
    red2 = [[102.2, 102.3, 101.6, 101.8]] + [[101.8, 101.9, 101.5, 101.6]] * 4       # 5m bar 2: red, high 102.3, low 101.5
    brk = [[101.6, 101.9, 101.55, 101.8], [101.8, 102.4, 101.7, 102.35]] + [[102.35, 104.0, 102.3, 103.9]] * 3
    vw = {"pv0": 100.0 * 1e4, "v0": 1e4}                  # the day's VWAP from the hours before: ~100
    s = session(up + red1 + red2 + brk + flat(5, 103.9), hod0=100.0, **vw)
    trades = sim.scan_pullback(s, sp["params"], sp["risk_bounds"])
    assert len(trades) == 1
    tr = trades[0]
    assert tr["k"] == 16                       # minute 16 crosses 102.3 (the last pullback bar's high)
    assert tr["F"] == pytest.approx(102.3) and tr["S"] == pytest.approx(101.5)
    # with only one red 5m candle the same break is no bull flag
    s1 = session(up + red1 + [[102.2, 103.2, 102.1, 103.1]] * 5 + flat(5, 103.1), hod0=100.0, **vw)
    assert sim.scan_pullback(s1, sp["params"], sp["risk_bounds"]) == []


def test_h11_breaks_the_high_of_day_after_a_5m_base():
    sp = spec("H11")
    run = [[100, 100.6, 99.9, 100.5], [100.5, 101.2, 100.4, 101.1], [101.1, 102.0, 101.0, 101.8],
           [101.8, 101.9, 101.4, 101.5], [101.5, 101.7, 101.3, 101.6]]               # minutes 0–4: HOD 102
    base = [[101.6, 101.8, 101.2, 101.7]] * 5                                         # 5–9 below 102, low 101.2
    vw = {"pv0": 100.0 * 1e4, "v0": 1e4}
    s = session(run + base + [[101.7, 101.9, 101.5, 101.8], [101.8, 102.6, 101.7, 102.5]] + flat(4, 102.5), hod0=101.0, **vw)
    trades = sim.scan_hod_break(s, sp["params"], sp["risk_bounds"])
    assert len(trades) == 1 and trades[0]["k"] == 11
    assert trades[0]["F"] == pytest.approx(102.0) and trades[0]["S"] == pytest.approx(101.2)
    # a break inside the bar that set the high (no completed base below it) is no entry
    s2 = session(run[:2] + [[101.1, 102.0, 101.0, 101.9], [101.9, 102.5, 101.8, 102.4]] + flat(6, 102.4), hod0=101.0, **vw)
    assert all(t["k"] >= 10 for t in sim.scan_hod_break(s2, sp["params"], sp["risk_bounds"]))


def test_risk_bounds_skip_a_stop_inside_the_costs():
    sp = spec("H9")
    bars = flat(3) + [[100, 101.0, 99.95, 100.9], [100.9, 100.95, 100.8, 100.85], [100.85, 101.3, 100.84, 101.2]] + flat(2, 101.2)
    s = session(bars, hod0=100.05)
    assert sim.scan_pullback(s, sp["params"], sp["risk_bounds"]) == []      # 0.15 % < 0.25 % minimum


@pytest.mark.parametrize("hid", ["H9", "H10", "H11"])
def test_no_look_ahead_entries_never_depend_on_later_bars(hid):
    sp = spec(hid)
    scan = sim.SCANNERS[sp["construction"]]
    rng = np.random.default_rng(11)
    for rep in range(15):
        ret = rng.normal(0.0004, 0.004, 180)
        c = 100 * np.exp(np.cumsum(ret))
        o = np.concatenate([[100], c[:-1]])
        h = np.maximum(o, c) * (1 + rng.uniform(0, 0.003, 180))
        lo = np.minimum(o, c) * (1 - rng.uniform(0, 0.003, 180))
        s = session(np.c_[o, h, lo, c, rng.uniform(1, 5, 180)], s0=60, hod0=float(c[:5].max()), slip=0.0003)
        full = scan(s, sp["params"], sp["risk_bounds"])
        cut = int(rng.integers(70, 170))
        o2, h2, l2, c2 = o.copy(), h.copy(), lo.copy(), c.copy()
        c2[cut:] = c[cut:] * np.exp(rng.normal(0, 0.02, 180 - cut))
        o2[cut:] = c2[cut:] * 1.001
        h2[cut:], l2[cut:] = np.maximum(o2[cut:], c2[cut:]) * 1.003, np.minimum(o2[cut:], c2[cut:]) * 0.997
        s2 = session(np.c_[o2, h2, l2, c2, rng.uniform(1, 5, 180)], s0=60, hod0=float(c[:5].max()), slip=0.0003)
        s2.v[:cut] = s.v[:cut]
        s2.__post_init__()
        other = scan(s2, sp["params"], sp["risk_bounds"])
        a = [(t["k"], round(t["F"], 9), round(t["S"], 9)) for t in full if t["k"] < cut]
        b = [(t["k"], round(t["F"], 9), round(t["S"], 9)) for t in other if t["k"] < cut]
        assert a == b, (hid, rep, cut)


def test_run_setup_adds_r_and_the_fade_of_every_trade():
    sp = spec("H9")
    bars = flat(5) + [[100, 101.0, 99.95, 100.9], [100.9, 100.95, 100.3, 100.4], [100.4, 101.3, 100.35, 101.2],
                      [101.2, 101.25, 99.0, 99.1]] + flat(3, 99.1)
    s = session(bars, hod0=100.05, slip=0.0003, taker=0.00055)
    tr = sim.run_setup(s, sp)
    assert len(tr) == 1
    assert tr[0]["R"] < -1.0                  # stopped (gap below 100.3 at the open? no: low) – loss plus costs
    assert tr[0]["R_fade"] > 0                # the short at the same moment won


def test_random_null_draws_over_every_window_with_the_hypothesis_risks():
    s = session(flat(70) + [[100, 100.05, 99.0, 99.1]] * 10, s0=60)
    R = sim.random_entries(s, [60, 65, 75], [0.005, 0.02, 0.005], 1)
    assert R.shape == (3,) and R[0] == pytest.approx(-1.0) and R[2] == pytest.approx(-1.0)
    assert R[1] == pytest.approx((99.1 / 100 - 1) / 0.02)                  # 2 % stop never hit: the last close
    up, down = session(flat(60) + [[100 + i * 0.1, 100.2 + i * 0.1, 99.95 + i * 0.1, 100.1 + i * 0.1] for i in range(20)], s0=60), \
        session(flat(60) + [[100 - i * 0.1, 100.05 - i * 0.1, 99.8 - i * 0.1, 99.9 - i * 0.1] for i in range(20)], s0=60)
    means = lab.random_null([up, down], np.array([0.01] * 40), 300, 1, np.random.default_rng(2))
    assert means.shape == (300,) and abs(means.mean()) < 0.5          # both windows, not only the winning one
    assert lab.random_null([], np.array([0.01]), 5, 1, np.random.default_rng(2)).tolist() == [0.0] * 5


# ------------------------------------------------------------------ events
def hourly(n=40 * 24, jump_at=None, vol_mult=6.0, ret=0.12):
    t0 = 1_690_000_000_000 // HOUR * HOUR
    c = np.full(n, 10.0)
    v = np.full(n, 100.0)
    if jump_at is not None:
        c[jump_at:] = 10.0 * (1 + ret)
        v[jump_at - 23:jump_at + 1] = 100.0 * vol_mult
    return {"t": list(t0 + np.arange(n) * HOUR), "o": list(c), "h": list(c * 1.001), "l": list(c * 0.999), "c": list(c), "v": list(v)}


def test_gapper_event_up_10_percent_on_5x_turnover_once_per_24h():
    ev = spec("H9")["event"]
    g = events.grid(hourly(jump_at=35 * 24))
    found = events.detect(g, ev)
    assert [e["i"] for e in found] == [35 * 24]       # the first hour both hold; the cooldown swallows the next 23
    e = found[0]
    assert e["T"] == g["t"][35 * 24] + HOUR and e["ret24"] == pytest.approx(0.12) and e["rvol"] == pytest.approx((23 * 6000 + 6720) / 24000, abs=0.01)
    assert e["bucket"] == "< $2M" and e["turnover"] == pytest.approx(10.0 * 100 * 24)
    assert events.detect(events.grid(hourly(jump_at=35 * 24, vol_mult=4.0)), ev) == []     # 4× volume: no
    assert events.detect(events.grid(hourly(jump_at=35 * 24, ret=0.08)), ev) == []         # +8 %: no
    assert events.detect(events.grid(hourly(jump_at=20 * 24)), ev) == []                   # no 30-day base yet
    d = hourly(jump_at=35 * 24)
    for k in "tohlcv":                               # a hole in the base: below 95 % coverage → no event
        del d[k][5 * 24:7 * 24]
    assert events.detect(events.grid(d), ev) == []
    ctx = events.context(g, 35 * 24)
    assert ctx["hod0"] == pytest.approx(10.01) and ctx["v0"] == pytest.approx(23 * 100 * 6)


def test_stock_listing_keeps_us_stocks_only():
    rows = [{"contractType": "LinearPerpetual", "quoteCoin": "USDT", "status": "Trading", "baseCoin": "AAL", "symbol": "AALUSDT",
             "marketRegion": "US", "launchTime": "1"},
            {"contractType": "LinearPerpetual", "quoteCoin": "USDT", "status": "Trading", "baseCoin": "700", "symbol": "700USDT",
             "marketRegion": "HK", "launchTime": "1"},
            {"contractType": "LinearPerpetual", "quoteCoin": "USDT", "status": "Trading", "baseCoin": "DOGE", "symbol": "DOGEUSDT"}]
    assert [r["symbol"] for r in data.stock_perps(rows)] == ["AALUSDT"]


def test_throttle_spends_its_budget_and_spaces_requests():
    class R:
        def get(self, path, params):
            return {}
    t = data.Throttled(R(), rate=1000.0, budget=3)
    for _ in range(3):
        t.get("/v5/market/kline", {})
    with pytest.raises(data.BudgetSpent):
        t.get("/v5/market/kline", {})


# ------------------------------------------------------------------ protocol
def build_cache(tmp: Path, sealed_start: str, n_days=60):
    """One coin, hourly bars and one event in the history and one in the sealed year, each with a
    minute window containing a clean micro pullback."""
    hourly_dir, minute_dir = tmp / "crypto" / "hourly", tmp / "crypto" / "minute"
    hourly_dir.mkdir(parents=True)
    s_ms = lab.day_ms(sealed_start)
    t0 = s_ms - 40 * DAY
    n = n_days * 24 + 40 * 24
    c, v = np.full(n, 10.0), np.full(n, 100.0)
    jumps = [35 * 24, 35 * 24 + 40 * 24]            # 35 days after t0, and 35 days after the sealed start
    for j in jumps:
        c[j:] *= 1.12
        v[j - 23:j + 1] *= 6
    t = t0 + np.arange(n) * HOUR
    d = {"t": t.tolist(), "o": c.tolist(), "h": (c * 1.001).tolist(), "l": (c * 0.999).tolist(), "c": c.tolist(), "v": v.tolist()}
    pair = "TST/USDT:USDT"
    (hourly_dir / data.series_file(pair, "1h")).write_text(json.dumps(d))
    coins = [{"pair": pair, "symbol": "TSTUSDT", "status": "Trading", "launch": 0}]
    (hourly_dir / "coins.json").write_text(json.dumps({"coins": coins, "refresh": {"coins": 1, "failed": []}}))
    windows = {}
    for j in jumps:
        T = int(t[j]) + HOUR
        a = T - 60 * MIN
        p = float(c[j])
        bars = [[p, p * 1.0005, p * 0.9995, p]] * 62 + [[p, p * 1.03, p * 0.999, p * 1.025],
                                                       [p * 1.025, p * 1.0255, p * 1.015, p * 1.016],
                                                       [p * 1.016, p * 1.035, p * 1.0155, p * 1.034],
                                                       [p * 1.034, p * 1.06, p * 1.033, p * 1.058]]
        bars += [[p * 1.058] * 4] * (180 - len(bars))
        b = np.asarray(bars)
        windows[str(T)] = {"t": (a + np.arange(180) * MIN).tolist(), "o": b[:, 0].tolist(), "h": b[:, 1].tolist(),
                           "l": b[:, 2].tolist(), "c": b[:, 3].tolist(), "v": [50.0] * 180}
    minute_dir.mkdir(parents=True)
    (minute_dir / data.series_file(pair, "1m")).write_text(json.dumps({"windows": windows}))
    return hourly_dir, minute_dir


def test_sealed_year_stays_closed_until_opened_once_then_frozen_and_spec_lock(tmp_path):
    specs = [spec("H9")]
    hd, md = build_cache(tmp_path, specs[0]["split"]["sealed_start"])
    now = lab.day_ms("2026-11-29")
    rec = lab.run(specs, "crypto", hd, md, None, None, now)
    h = rec["universes"]["crypto"]["hypotheses"]["H9"]
    assert h["events"] == {"history": 1} and h["history"]["trades"] == 1 and h.get("sealed") is None
    assert h["verdict"]["works"] is None and "closed" in h["verdict"]["text"]
    assert h["history"]["mean_R"] > 0 and h["history"]["random"]["replicas"] == 200
    rec = lab.run(specs, "crypto", hd, md, None, rec, now, open_sealed=True)
    h = rec["universes"]["crypto"]["hypotheses"]["H9"]
    assert h["events"] == {"history": 1, "sealed": 1} and h["sealed"]["trades"] == 1 and h["sealed_opened"]
    assert h["verdict"]["works"] is False                       # 1 trade < 300
    frozen = json.dumps(h, sort_keys=True)
    shutil.rmtree(md)                                           # later data never changes a frozen registration
    md.mkdir()
    rec = lab.run(specs, "crypto", hd, md, None, rec, now, open_sealed=True)
    assert json.dumps(rec["universes"]["crypto"]["hypotheses"]["H9"], sort_keys=True) == frozen
    changed = [dict(specs[0], params=dict(specs[0]["params"], min_red=2))]
    rec = lab.run(changed, "crypto", hd, md, None, rec, now, open_sealed=True)
    assert rec["universes"]["crypto"]["hypotheses"]["H9"]["status"] == "spec_changed"
    lab.save(rec, tmp_path / "out")
    assert "H9" in (tmp_path / "out" / "REPORT.md").read_text()


def test_an_unhealthy_download_never_opens_the_sealed_year(tmp_path):
    specs = [spec("H9")]
    hd, md = build_cache(tmp_path, specs[0]["split"]["sealed_start"])
    shutil.rmtree(md)
    md.mkdir()                                                  # no minute windows at all
    rec = lab.run(specs, "crypto", hd, md, None, None, lab.day_ms("2026-11-29"), open_sealed=True)
    h = rec["universes"]["crypto"]["hypotheses"]["H9"]
    assert not h["healthy"] and h.get("sealed") is None and not h.get("sealed_opened")
    assert h["sessions"] == {"no_window": 2}                    # history and sealed event, neither downloaded
    # a window Bybit served empty is a data fact, reported, not a download failure
    pair = "TST/USDT:USDT"
    T = next(iter(json.loads((tmp_path / "crypto" / "hourly" / "coins.json").read_text())["coins"]))["pair"]
    assert T == pair
    ev = lab.scan_events(hd, [{"pair": pair}], specs[0]["event"], specs[0]["session"])[0][1]
    (md / data.series_file(pair, "1m")).write_text(json.dumps({"windows": {str(ev["T"]): {"t": []}}}))
    rec = lab.run(specs, "crypto", hd, md, None, None, lab.day_ms("2026-11-29"))
    h = rec["universes"]["crypto"]["hypotheses"]["H9"]
    assert h["sessions"] == {"empty_window": 1} and h["window_coverage"] == 1.0


def test_daily_t_counts_days_without_trades_and_sizing_is_an_illustration():
    d = lab.daily_t([0, 0, DAY * 2], np.array([1.0, 1.0, -1.0]), 0, 4 * DAY)
    x = np.array([2.0, 0.0, -1.0, 0.0])
    assert d["days"] == 4 and d["t"] == pytest.approx(round(x.mean() / x.std(ddof=1) * 2, 2))
    ill = lab.sizing_illustration(np.array([2.0, -1.0] * 10))
    assert ill[0]["multiple"] == pytest.approx((1.002 * 0.999) ** 10, abs=1e-4)
    assert lab.sizing_illustration(np.array([-1.0] * 12))[-1]["max_dd"] > 0.7


def test_specs_are_preregistered_with_his_parameters_and_the_owners_criteria():
    for hid in ("H9", "H10", "H11"):
        s = spec(hid)
        assert s["event"]["min_ret"] == 0.10 and s["event"]["min_rvol"] == 5.0          # his pillars
        assert s["exits"]["first_target_r"] == 2.0 and s["exits"]["first_part"] == 0.5   # 2:1, sell half
        assert s["costs"]["taker_per_side"] == 0.00055 and s["shadow_only"] is True
        assert s["split"]["sealed_start"] == "2025-11-29" and s["registered"] == "2026-11-29"
        text = " ".join(s["criteria"]["works_on_history"])
        assert ">= 300" in text and ">= 2.5" in text and "null" in text and "sealed" in text
    assert lab.spec_hash(spec("H9")) != lab.spec_hash(spec("H10"))


def test_estimate_reads_the_daily_panel_without_requests(tmp_path):
    t0 = 1_690_000_000_000 // DAY * DAY
    c, v = np.full(100, 10.0), np.full(100, 100.0)
    c[60:], v[60] = 11.5, 1000.0
    pair = "TST/USDT:USDT"
    (tmp_path / data.series_file(pair, "1d")).write_text(json.dumps({"t": (t0 + np.arange(100) * DAY).tolist(), "c": c.tolist(), "v": v.tolist()}))
    (tmp_path / "coins.json").write_text(json.dumps({"coins": [{"pair": pair}]}))
    e = estimate(tmp_path, 4.0)
    assert e["coins"] == 1 and e["hourly_requests"] == 3 and e["event_days"] == 1 and e["share_of_bybit_ip_limit"] < 0.05


class FakeBybit:
    """/v5/market/instruments-info and /v5/market/kline as Bybit answers them (newest first, ≤ limit)."""

    def __init__(self, launch: int):
        self.launch, self.calls = launch, []

    def get(self, path, params):
        self.calls.append((path, dict(params)))
        if path.endswith("instruments-info"):
            if params.get("status") == "Closed":
                return {"list": [{"contractType": "LinearPerpetual", "quoteCoin": "USDT", "settleCoin": "USDT",
                                  "baseCoin": "OLD", "symbol": "OLDUSDT", "status": "Closed", "launchTime": str(self.launch)}]}
            return {"list": [{"contractType": "LinearPerpetual", "quoteCoin": "USDT", "settleCoin": "USDT",
                              "baseCoin": "TST", "symbol": "TSTUSDT", "status": "Trading", "launchTime": str(self.launch)}]}
        iv = int(params["interval"]) * MIN
        s, e = int(params["start"]) // iv * iv, int(params["end"])
        ts = list(range(max(s, self.launch // iv * iv), e + 1, iv))[: int(params["limit"])]
        return {"list": [[str(t), "10", "10.1", "9.9", "10", "100", "1000"] for t in reversed(ts)]}


def test_hourly_download_is_incremental_and_minute_windows_one_request_each(tmp_path):
    now = lab.day_ms("2026-11-29") + 5 * HOUR + 123
    fake = FakeBybit(launch=now - 50 * DAY)
    folder = tmp_path / "hourly"
    done = data.refresh_hourly(data.Throttled(fake, rate=1e6), folder, now)
    assert done["coins"] == 2 and done["closed"] == 1 and not done["failed"]
    d = data.load_hourly(folder, "TST/USDT:USDT")
    assert d["t"][-1] == (now // HOUR) * HOUR - HOUR                       # the forming hour is never kept
    assert len(d["t"]) == len(set(d["t"])) and d["t"] == sorted(d["t"])
    n_first = len(fake.calls)
    data.refresh_hourly(data.Throttled(fake, rate=1e6), folder, now + HOUR)
    klines = [p for path, p in fake.calls[n_first:] if path.endswith("kline")]
    assert len(klines) == 1 and klines[0]["symbol"] == "TSTUSDT"           # one new hour; the closed coin not asked again
    h0 = now // HOUR * HOUR
    evs = [{"T": h0 - 10 * HOUR}, {"T": h0}]                                # the second window is still forming
    got = data.fetch_windows(fake, {"pair": "TST/USDT:USDT", "symbol": "TSTUSDT"}, evs, tmp_path / "minute", 60, 120, now)
    assert got == {"asked": 1, "new": 1}
    w = data.load_windows(tmp_path / "minute", "TST/USDT:USDT")[str(h0 - 10 * HOUR)]
    assert len(w["t"]) == 180 and w["t"][0] == h0 - 10 * HOUR - 60 * MIN and w["t"][-1] == h0 - 8 * HOUR - MIN
    assert data.fetch_windows(fake, {"pair": "TST/USDT:USDT", "symbol": "TSTUSDT"}, evs[:1], tmp_path / "minute", 60, 120, now)["asked"] == 0
