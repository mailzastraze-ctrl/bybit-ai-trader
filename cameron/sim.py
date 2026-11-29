"""One event session on 1-minute bars: the H9–H11 setups, the exits, the null models and R after costs.

A session is the minute bars [T − warmup, T + minutes) around an event detected at T (the close of
the event hour). Index s0 = warmup is the first minute an entry may happen; the last bar's close
ends the session (a day trader is flat). The setups look only at completed bars and at the current
bar's high crossing a level that completed bars fixed (a resting buy-stop), so nothing is known
before it happened.

One exit implementation (`manage`) serves the setups, the fade and the random-entry null model, so
the three can only differ by their entries.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

MIN = 60_000


@dataclass
class Session:
    t: np.ndarray                 # bar start, ms
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray  # noqa: E741
    c: np.ndarray
    v: np.ndarray
    s0: int                       # first tradable bar (T)
    hod0: float                   # high of day before bar 0 (the hourly bars of the anchor window)
    pv0: float = 0.0              # Σ typical price × volume before bar 0 (VWAP anchor)
    v0: float = 0.0
    slip: float = 0.0             # per side, by the event's liquidity bucket
    taker: float = 0.00055
    fund_t: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    fund_r: np.ndarray = field(default_factory=lambda: np.zeros(0))

    def __post_init__(self):
        for k in ("o", "h", "l", "c", "v"):
            setattr(self, k, np.asarray(getattr(self, k), dtype=float))
        self.t = np.asarray(self.t, dtype=np.int64)
        self.n = len(self.c)
        tp = (self.h + self.l + self.c) / 3.0
        pv, vv = self.pv0 + np.cumsum(tp * self.v), self.v0 + np.cumsum(self.v)
        with np.errstate(invalid="ignore", divide="ignore"):
            self.vwap = np.where(vv > 0, pv / np.where(vv > 0, vv, 1.0), self.c)
        run = np.maximum.accumulate(self.h) if self.n else self.h
        self.hod_before = np.maximum(self.hod0, np.concatenate([[-np.inf], run[:-1]])) if self.n else run


# ------------------------------------------------------------------------------------------- exits
def manage(s: Session, k, F, S, side: int, tf: int, on_open, first_target_r: float = 2.0) -> dict:
    """Exits for K positions entered at bar k[j] at fill F[j] (slippage included) with stop S[j].

    Half at `first_target_r` R (a resting limit: the target or a better open), then the stop moves to
    the entry and trails the low (short: high) of each completed `tf`-minute bar; the rest at the
    stop or at the session's last close. A stop before a target in the same bar. On a signal's own
    entry bar (on_open False) only what the bar's close proves counts: the stop if it closes beyond
    the fill, the target if it closes beyond the target. Returns leg prices (slippage included) and
    bar indices; `x1` is NaN when the first target was never reached.
    """
    k = np.atleast_1d(np.asarray(k, dtype=int))
    F = np.atleast_1d(np.asarray(F, dtype=float))
    S = np.atleast_1d(np.asarray(S, dtype=float)).copy()
    on_open = np.broadcast_to(np.asarray(on_open, dtype=bool), k.shape)
    K, n, sl = len(k), s.n, s.slip
    stop, t1 = S.copy(), F + first_target_r * (F - S)
    active, half = np.ones(K, dtype=bool), np.zeros(K, dtype=bool)
    x1, i1 = np.full(K, np.nan), np.full(K, -1)
    x2, i2 = np.full(K, np.nan), np.full(K, -1)
    up = side > 0
    for i in range(int(k.min()) if K else n, n):
        live = active & (k <= i)
        if not live.any():
            if not (active & (k > i)).any():
                break
            continue
        o, h, lo, c = s.o[i], s.h[i], s.l[i], s.c[i]
        ebar = live & (k == i) & ~on_open
        norm = live & ~ebar
        if up:
            gap = norm & (o <= stop)
            hit = (norm & ~gap & (lo < stop)) | (ebar & (lo < stop) & (c < F))
        else:
            gap = norm & (o >= stop)
            hit = (norm & ~gap & (h > stop)) | (ebar & (h > stop) & (c > F))
        px = np.where(gap, o, stop)
        out = gap | hit
        x2[out], i2[out] = px[out] * (1 - side * sl), i
        active &= ~out
        still = live & active & ~half
        if up:
            tn, te = still & ~ebar & (h >= t1), still & ebar & (c >= t1)
            tp = np.where(tn, np.maximum(o, t1), t1)
        else:
            tn, te = still & ~ebar & (lo <= t1), still & ebar & (c <= t1)
            tp = np.where(tn, np.minimum(o, t1), t1)
        got = tn | te
        x1[got], i1[got] = tp[got] * (1 - side * sl), i
        half |= got
        stop[got] = np.maximum(stop[got], F[got]) if up else np.minimum(stop[got], F[got])
        if (i + 1) % tf == 0:
            a = i + 1 - tf
            trail = active & half & (k <= i)
            if trail.any():
                if up:
                    stop[trail] = np.maximum(stop[trail], s.l[a:i + 1].min())
                else:
                    stop[trail] = np.minimum(stop[trail], s.h[a:i + 1].max())
        if i == n - 1:
            last = active.copy()
            x2[last], i2[last] = c * (1 - side * sl), i
            active[:] = False
    return {"k": k, "F": F, "S": S, "side": side, "x1": x1, "i1": i1, "x2": x2, "i2": i2}


def r_multiples(s: Session, m: dict) -> dict:
    """R after costs: (gross − taker fees − funding) / risk, risk = |F − S| / F at the fill."""
    F, S, side = m["F"], m["S"], m["side"]
    half = ~np.isnan(m["x1"])
    x1 = np.where(half, m["x1"], F)
    rem = np.where(half, 0.5, 1.0)
    gross = side * (np.where(half, 0.5, 0.0) * (x1 / F - 1.0) + rem * (m["x2"] / F - 1.0))
    fees = s.taker * (1.0 + np.where(half, 0.5 * x1 / F, 0.0) + rem * m["x2"] / F)
    fund = np.zeros(len(F))
    if len(s.fund_t):
        t_in = s.t[m["k"]]
        t_out1 = np.where(half, s.t[np.maximum(m["i1"], 0)] + MIN, 0)
        t_out2 = s.t[np.maximum(m["i2"], 0)] + MIN
        for tau, rate in zip(s.fund_t, s.fund_r, strict=False):
            open_frac = np.where(half, 0.5 * ((t_in < tau) & (tau <= t_out1)), 0.0) + rem * ((t_in < tau) & (tau <= t_out2))
            fund += side * rate * open_frac
    risk = np.abs(F - S) / F
    gross_r = gross / risk
    return {"R": (gross - fees - fund) / risk, "R_gross": gross_r, "risk": risk, "fund": fund / risk,
            "first_target": half}


# ------------------------------------------------------------------------------------------ setups
def _enter(s: Session, i: int, level: float, stop: float, bounds: dict, tf: int, trades: list) -> int:
    """A resting buy-stop at `level` crossed in bar i. Returns the exit bar (or i if skipped)."""
    raw = max(s.o[i], level)
    F = raw * (1 + s.slip)
    risk = (F - stop) / F
    if not (bounds["min"] <= risk <= bounds["max"]):
        return i
    m = manage(s, i, F, stop, +1, tf, on_open=False)
    trades.append({"k": i, "raw": raw, "F": F, "S": stop, "risk": risk, "tf": tf, "exit": int(m["i2"][0]), "m": m})
    return int(m["i2"][0])


def scan_pullback(s: Session, p: dict, bounds: dict) -> list[dict]:
    """H9 / H10: a new high of day on `tf`-minute bars, then a pause of `pullback_bars` bars (at
    least `min_red` red) that never breaks the previous bar's high and holds above VWAP; the entry
    is the first bar to break the previous bar's high (a buy-stop at it); the stop is the pause's
    low (and the current bar's lows before the break)."""
    tf, (min_pb, max_pb), min_red = int(p["timeframe_min"]), p["pullback_bars"], int(p["min_red"])
    hold = bool(p.get("hold_vwap", True))
    trades: list[dict] = []
    armed, pb, red, pbl, last_h, busy = False, 0, 0, np.inf, None, -1
    for i in range(s.n):
        fb = (i // tf) * tf
        if (i > busy and i >= s.s0 and armed and last_h is not None and min_pb <= pb <= max_pb
                and red >= min_red and s.h[i] > last_h):
            cur_low = s.l[fb:i].min() if i > fb else np.inf
            busy = _enter(s, i, last_h, min(pbl, cur_low), bounds, tf, trades)
            armed, pb, red, pbl = False, 0, 0, np.inf
        if (i + 1) % tf == 0:
            hb, lb = s.h[fb:i + 1].max(), s.l[fb:i + 1].min()
            if hb > s.hod_before[fb]:
                armed, pb, red, pbl = True, 0, 0, np.inf
            elif armed:
                if last_h is not None and hb > last_h:
                    armed = False
                else:
                    pb += 1
                    red += int(s.c[i] < s.o[fb])
                    pbl = min(pbl, lb)
                    if pb > max_pb or (hold and lb < s.vwap[i]):
                        armed = False
            last_h = hb
    return trades


def scan_hod_break(s: Session, p: dict, bounds: dict) -> list[dict]:
    """H11: after a completed `base_minutes` bar entirely below the high of day (made before that bar
    and not exceeded since), the first 1-minute bar to trade above the high of day (a buy-stop at
    it); the stop is the base bar's low and the lows of the current base bar's minutes before."""
    base, hold = int(p.get("base_minutes", 5)), bool(p.get("hold_vwap", True))
    trades: list[dict] = []
    busy = -1
    for i in range(max(s.s0, base), s.n):
        if i <= busy:
            continue
        fb = (i // base) * base            # first minute of the current base-sized bar
        a = fb - base                      # the last completed one: [a, fb)
        if a < 0:
            continue
        hod = s.hod_before[i]
        if s.hod_before[fb] != hod or not (s.h[a:fb].max() < s.hod_before[a] == hod):
            continue
        low = min(s.l[a:fb].min(), s.l[fb:i].min() if i > fb else np.inf)
        if hold and s.l[a:fb].min() < s.vwap[fb - 1]:
            continue
        if s.h[i] > hod:
            busy = _enter(s, i, hod, low, bounds, 1, trades)
    return trades


SCANNERS = {"pullback": scan_pullback, "hod_break": scan_hod_break}


def run_setup(s: Session, spec: dict) -> list[dict]:
    """The hypothesis' trades in this session, with R after costs, plus the fade of each trade."""
    trades = SCANNERS[spec["construction"]](s, spec["params"], spec["risk_bounds"])
    for tr in trades:
        r = r_multiples(s, tr.pop("m"))
        tr |= {"R": float(r["R"][0]), "R_gross": float(r["R_gross"][0]), "fund_R": float(r["fund"][0]),
               "first_target": bool(r["first_target"][0])}
        # the fade: a short at the same moment and price, the same risk fraction above
        Fs = tr["raw"] * (1 - s.slip)
        fm = manage(s, tr["k"], Fs, Fs * (1 + tr["risk"]), -1, tr["tf"], on_open=False)
        tr["R_fade"] = float(r_multiples(s, fm)["R"][0])
    return trades


def trail_tf(spec: dict) -> int:
    return int(spec["params"].get("timeframe_min", 1)) if spec["construction"] == "pullback" else 1


def random_entries(s: Session, ks, risks, tf: int) -> np.ndarray:
    """Null model: longs at the open of the given minutes with the given risk fractions and the
    hypothesis' own exits. The lab draws the minutes over EVERY event window of the period, not only
    the windows the hypothesis traded in: a window chosen because a breakout happened later in it
    would hand a random entry before that breakout a future it could not know."""
    ks = np.asarray(ks, dtype=int)
    if len(ks) == 0:
        return np.zeros(0)
    F = s.o[ks] * (1 + s.slip)
    m = manage(s, ks, F, F * (1 - np.asarray(risks, dtype=float)), +1, tf, on_open=True)
    return r_multiples(s, m)["R"]
