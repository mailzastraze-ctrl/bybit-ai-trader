"""Signals and trades of the pre-registered market-wide hypotheses (research/intraday/hypotheses.json).

Every estimate a signal uses at hour t comes from hours before t (rolling windows end at t−1), the
signal is taken on the close of hour t, the trade enters at the open of t+1 and leaves at the open
of t+1+hold or at its stop (checked first in every bar; a gap fills at the open). After a signal a
coin takes no new signal for `hold` hours – the bot can do exactly the same.
"""

from __future__ import annotations

import itertools
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from intraday.panel import Panel

REG = Path(__file__).resolve().parents[1] / "research" / "intraday" / "hypotheses.json"
FEE_BP = 5.5
SLIP_BP = np.array([2.0, 5.0, 10.0, 25.0])        # per side, buckets A, B, C, (D never trades)
STOP_K = 3.0
SIGMA_H = 168
MIN_COUNT = 0.5                                     # a rolling estimate needs half its window


def registry() -> dict:
    return json.loads(REG.read_text())


@dataclass(frozen=True)
class Config:
    hyp: str
    params: tuple                                   # sorted (key, value) pairs

    @property
    def p(self) -> dict:
        return dict(self.params)

    @property
    def hold(self) -> int:
        return int(self.p["hold_h"])

    @property
    def key(self) -> str:
        return self.hyp + "|" + ",".join(f"{k}={v}" for k, v in self.params)


def configs(reg: dict | None = None) -> list[Config]:
    """Every configuration of every hypothesis – exactly the registered grids."""
    reg = reg or registry()
    out = []
    for hyp, spec in reg["hypotheses"].items():
        keys = sorted(spec["grid"])
        for vals in itertools.product(*(spec["grid"][k] for k in keys)):
            out.append(Config(hyp, tuple(zip(keys, vals, strict=True))))
    return out


# --------------------------------------------------------------------------- rolling (prior) stats
def _prior_sum(x: np.ndarray, w: int) -> tuple[np.ndarray, np.ndarray]:
    """Sum and count of finite x over the window [t−w, t−1] (NaN-safe, column-wise)."""
    v = np.where(np.isfinite(x), x, 0.0)
    n = np.isfinite(x).astype(float)
    cs = np.vstack([np.zeros((1, x.shape[1])), np.cumsum(v, axis=0)])
    cn = np.vstack([np.zeros((1, x.shape[1])), np.cumsum(n, axis=0)])
    T = x.shape[0]
    hi = np.arange(T)                               # rows t: window ends at t−1 → cumsum index t
    lo = np.maximum(hi - w, 0)
    return cs[hi] - cs[lo], cn[hi] - cn[lo]


def prior_mean_std(x: np.ndarray, w: int) -> tuple[np.ndarray, np.ndarray]:
    s, n = _prior_sum(x, w)
    s2, _ = _prior_sum(x * x, w)
    ok = n >= MIN_COUNT * w
    with np.errstate(all="ignore"):
        m = s / n
        var = np.maximum(s2 / n - m * m, 0.0) * n / np.maximum(n - 1, 1)
    m[~ok], var[~ok] = np.nan, np.nan
    return m, np.sqrt(var)


PRICE_FREE = ("zprem", "fund_hi", "fund_lo", "zoi", "elig", "cf")


def features(p: Panel, base: dict | None = None) -> dict:
    """Everything the hypotheses look at, once per market (real or null). A null market only changes
    prices, so the premium, funding, OI and eligibility features of `base` (the real market) are reused."""
    c = p.c
    prev = np.vstack([np.full((1, c.shape[1]), np.nan), c[:-1]])
    with np.errstate(all="ignore"):
        r = np.log(c / prev)
    rb = r[:, [p.btc]]
    rbb = np.broadcast_to(rb, r.shape)
    both = np.isfinite(r) & np.isfinite(rbb)
    f: dict = {"r": r}
    _, sb = prior_mean_std(rb, SIGMA_H)
    with np.errstate(all="ignore"):
        f["zb"] = (rb / sb)[:, 0]
    _, f["sig"] = prior_mean_std(r, SIGMA_H)
    for w in (168, 720):
        x, y = np.where(both, r, np.nan), np.where(both, rbb, np.nan)
        sxy, n = _prior_sum(x * y, w)
        sx, _ = _prior_sum(x, w)
        sy, _ = _prior_sum(y, w)
        syy, _ = _prior_sum(y * y, w)
        with np.errstate(all="ignore"):
            beta = (sxy / n - sx / n * sy / n) / (syy / n - (sy / n) ** 2)
        beta[n < MIN_COUNT * w] = np.nan
        u = r - beta * rbb
        u[:, p.btc] = np.nan                          # BTC has no residual against itself
        _, su = prior_mean_std(u, w)
        with np.errstate(all="ignore"):
            f[f"z{w}"] = u / su
    # 4h price move against its trailing 30 days
    c4 = np.vstack([np.full((4, c.shape[1]), np.nan), c[:-4]])
    with np.errstate(all="ignore"):
        r4 = np.log(c / c4)
    _, s4 = prior_mean_std(r4, 720)
    with np.errstate(all="ignore"):
        f["zr4"] = r4 / s4
    if base is not None:
        f.update({k: base[k] for k in PRICE_FREE})
        return f
    pm, ps = prior_mean_std(p.prem, 168)
    with np.errstate(all="ignore"):
        f["zprem"] = (p.prem - pm) / ps
    # funding: the last settled rate per interval-hour against its trailing 90 settlements
    f["fund_hi"], f["fund_lo"] = _fund_bands(p)
    # 4h OI change against its trailing 30 days
    o4 = np.vstack([np.full((4, c.shape[1]), np.nan), p.oi[:-4]])
    with np.errstate(all="ignore"):
        d4 = np.log(p.oi / o4)
    m4, so = prior_mean_std(d4, 720)
    with np.errstate(all="ignore"):
        f["zoi"] = (d4 - m4) / so
    f["elig"] = p.eligible()
    f["cf"] = np.cumsum(p.fund, axis=0)
    return f


def _fund_bands(p: Panel) -> tuple[dict, dict]:
    """Per pct: the 30-day (90-settlement) upper and lower percentile of the coin's per-hour funding,
    as of each hour (from settlements strictly before the current one)."""
    T, N = p.fund.shape
    hi = {pc: np.full((T, N), np.nan) for pc in (95, 99)}
    lo = {pc: np.full((T, N), np.nan) for pc in (95, 99)}
    for j in range(N):
        k = np.flatnonzero(p.fund[:, j] != 0)
        if len(k) < 91:
            continue
        vals = p.fund_h[k, j]
        win = np.lib.stride_tricks.sliding_window_view(vals[:-1], 90)   # the 90 before settlement i+90
        for pc in (95, 99):
            qh, ql = np.percentile(win, pc, axis=1), np.percentile(win, 100 - pc, axis=1)
            at = k[90:]
            hi[pc][at, j], lo[pc][at, j] = qh, ql
    for pc in (95, 99):            # carry each settlement's bands until the next settlement
        for arr in (hi[pc], lo[pc]):
            idx = np.where(np.isfinite(arr), np.arange(T)[:, None], -1)
            np.maximum.accumulate(idx, axis=0, out=idx)
            arr[:] = np.where(idx >= 0, arr[np.clip(idx, 0, None), np.arange(N)], np.nan)
    return hi, lo


# --------------------------------------------------------------------------- signals
def signal(cfg: Config, f: dict, p: Panel, rows: tuple[int, int] | None = None) -> np.ndarray:
    """Side per (hour, coin) on rows [a, b): +1 long, −1 short, 0 none."""
    a, b = rows or (0, len(p.t))
    q = cfg.p
    sl = slice(a, b)

    def two_sided(z: np.ndarray, z0: float, sign: int) -> np.ndarray:
        out = np.zeros(z.shape, dtype=np.int8)
        out[z > z0] = -sign
        out[z < -z0] = sign
        return out

    with np.errstate(invalid="ignore"):
        if cfg.hyp in ("REV", "MOM"):
            s = two_sided(f[f"z{q['window_h']}"][sl], q["z0"], 1 if cfg.hyp == "REV" else -1)
        elif cfg.hyp == "PREM":
            s = two_sided(f["zprem"][sl], q["z0"], 1)
        elif cfg.hyp == "FUND":
            pc, r, fh = q["pct"], f["r"][sl], p.fund_h[sl]
            s = np.zeros(r.shape, dtype=np.int8)
            s[(fh > f["fund_hi"][pc][sl]) & (r < 0)] = -1
            s[(fh < f["fund_lo"][pc][sl]) & (r > 0)] = 1
        elif cfg.hyp == "OI":
            zr, zo = f["zr4"][sl], f["zoi"][sl]
            big = np.abs(zr) > q["z0"]
            d = np.sign(zr).astype(np.int8)
            s = np.zeros(zr.shape, dtype=np.int8)
            m = big & (zo > 1) if q["branch"] == "momentum" else big & (zo < -1)
            s[m] = d[m] if q["branch"] == "momentum" else -d[m]
        else:
            raise ValueError(cfg.hyp)
        if q.get("regime") == "btc_calm":
            s[~(np.abs(f["zb"][sl]) < 1)] = 0
    s[~f["elig"][sl]] = 0
    return s


def lock(s: np.ndarray, hold: int, a: int = 0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Signals (rows offset by `a`) → accepted (t, j, side): a coin takes no new signal for `hold` hours."""
    jj, tt = np.nonzero(s.T)                        # column-major: sorted by coin, then hour
    if not len(tt):
        return tt, jj, tt.astype(np.int8)
    side = s[tt, jj]
    keep = np.zeros(len(tt), dtype=bool)
    last_j, free = -1, -1
    for i, (j, t) in enumerate(zip(jj.tolist(), tt.tolist(), strict=True)):
        if j != last_j:
            last_j, free = j, -1
        if t >= free:
            keep[i] = True
            free = t + hold
    return tt[keep] + a, jj[keep], side[keep]


FIELDS = ("t", "j", "side", "gross", "cost", "fund", "bucket", "exit_t", "p0", "p1", "stopped")


@dataclass
class Trades:
    t: np.ndarray            # signal hour
    j: np.ndarray            # coin
    side: np.ndarray
    gross: np.ndarray        # bp
    cost: np.ndarray         # bp (fees + slippage, both sides)
    fund: np.ndarray         # bp paid (+) or received (−)
    bucket: np.ndarray
    exit_t: np.ndarray       # hour of the exit
    p0: np.ndarray           # entry price
    p1: np.ndarray           # exit price
    stopped: np.ndarray      # left at the stop (else at the time exit)

    @property
    def net(self) -> np.ndarray:
        return self.gross - self.cost - self.fund

    def net_at(self, stress: float = 1.0) -> np.ndarray:
        return self.gross - stress * self.cost - self.fund

    def take(self, m: np.ndarray) -> Trades:
        return Trades(*(getattr(self, k)[m] for k in FIELDS))

    def __len__(self) -> int:
        return len(self.t)


def simulate(cfg: Config, f: dict, p: Panel, rows: tuple[int, int]) -> Trades:
    """Replay an independent window, using only trades due to close before its boundary."""
    start, end = rows
    if not 0 <= start <= end <= len(p.t):
        raise ValueError("invalid execution window")
    hold = cfg.hold
    signal_end = max(start, end - 1 - hold)
    tt, jj, side = lock(signal(cfg, f, p, (start, signal_end)), hold, start)
    side = side.astype(float)
    entry = p.o[tt + 1, jj]
    sig = f["sig"][tt, jj]
    stop = entry * np.exp(-side * STOP_K * sig * np.sqrt(hold))
    exit_px = p.o[tt + 1 + hold, jj].copy()
    exit_t = tt + 1 + hold
    done = np.zeros(len(tt), dtype=bool)
    for k in range(1, hold + 1):
        o, hh, ll = p.o[tt + k, jj], p.h[tt + k, jj], p.lo[tt + k, jj]
        gap = ~done & (k > 1) & np.where(side > 0, o <= stop, o >= stop)
        hit = ~done & ~gap & np.where(side > 0, ll <= stop, hh >= stop)
        exit_px = np.where(gap, o, np.where(hit, stop, exit_px))
        exit_t = np.where(gap | hit, tt + k, exit_t)
        done |= gap | hit
    good = np.isfinite(entry) & np.isfinite(exit_px) & np.isfinite(stop) & (entry > 0)
    tt, jj, side, entry, exit_px, exit_t, done = tt[good], jj[good], side[good], entry[good], exit_px[good], exit_t[good], done[good]
    gross = side * (exit_px / entry - 1.0) * 1e4
    b = p.bucket[tt, jj].astype(int)
    cost = 2 * (FEE_BP + SLIP_BP[np.clip(b, 0, 3)])
    cf = f["cf"]
    fund = side * (cf[exit_t, jj] - cf[tt + 1, jj]) * 1e4
    return Trades(tt, jj, side.astype(np.int8), gross, cost, fund, b.astype(np.int8), exit_t, entry, exit_px, done)
