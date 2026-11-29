"""Hourly panel of every coin (event lab, research/intraday/hypotheses.json).

All coins on one UTC hour grid (T × N, NaN where a coin has no candle), plus what the hypotheses
need: premium index, open interest as of each hour, funding at its settlements, the liquidity
bucket known the day before, and the eligibility mask. Null markets (`flipped`) keep every coin's
volatility, tails and co-movement but remove any predictability of returns.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from aitrader.research.universe import series_file

log = logging.getLogger("intraday.panel")

H = 3_600_000
DAY_H = 24
WARM_DAYS = 30                       # a coin trades only from 30 days after its first candle
BUCKETS = (("A", 50e6), ("B", 10e6), ("C", 2e6))   # trailing 30-day median daily quote volume
BUCKET_D = 3                         # < $2M a day: never eligible


@dataclass
class Panel:
    t: np.ndarray                    # T hour starts (ms)
    pairs: list[str]
    o: np.ndarray
    h: np.ndarray
    lo: np.ndarray
    c: np.ndarray
    qv: np.ndarray                   # quote volume per hour (close × base volume)
    prem: np.ndarray                 # premium index close (NaN without data)
    oi: np.ndarray                   # open interest as of the hour's start (NaN without data)
    fund: np.ndarray                 # funding rate settled at this hour's start (0 elsewhere)
    fund_h: np.ndarray               # last settled funding per hour of its interval, as of the hour
    bucket: np.ndarray               # int8 0=A 1=B 2=C 3=D (or not yet known)
    btc: int
    extra: dict = field(default_factory=dict)

    @property
    def shape(self) -> tuple[int, int]:
        return self.c.shape

    def eligible(self) -> np.ndarray:
        """Bars a signal may be taken on: a known bucket A–C, ≥ 30 days of history, a candle now."""
        first = np.argmax(np.isfinite(self.c), axis=0)
        age = np.arange(len(self.t))[:, None] - first[None, :]
        return (self.bucket < BUCKET_D) & (age >= WARM_DAYS * DAY_H) & np.isfinite(self.c)


def _read(f: Path) -> dict | None:
    try:
        return json.loads(f.read_text()) if f.exists() else None
    except (OSError, ValueError):
        return None


def load(cache: Path, coins: list[dict], min_hours: int = 24 * 60) -> Panel:
    """The cache (all shards in one folder) → aligned panel. BTC must be present."""
    series = []
    for c in coins:
        d = _read(cache / series_file(c["pair"], "1h"))
        if d and len(d.get("t") or []) >= min_hours:
            series.append((c, d))
    if not series or not any(c["symbol"] == "BTCUSDT" for c, _ in series):
        raise RuntimeError("panel: no BTC or no coins")
    t0 = min(int(d["t"][0]) for _, d in series) // H * H
    t1 = max(int(d["t"][-1]) for _, d in series) // H * H
    T, N = (t1 - t0) // H + 1, len(series)
    arr = {k: np.full((T, N), np.nan) for k in ("o", "h", "lo", "c", "qv", "prem", "oi", "fund_h")}
    fund = np.zeros((T, N))
    for j, (coin, d) in enumerate(series):
        idx = (np.asarray(d["t"], dtype=np.int64) - t0) // H
        for k, src in (("o", "o"), ("h", "h"), ("lo", "l"), ("c", "c")):
            arr[k][idx, j] = np.asarray(d[src], dtype=float)
        arr["qv"][idx, j] = arr["c"][idx, j] * np.asarray(d["v"], dtype=float)
        p = _read(cache / series_file(coin["pair"], "premium"))
        if p and p.get("t"):
            pi = (np.asarray(p["t"], dtype=np.int64) - t0) // H
            ok = (pi >= 0) & (pi < T)
            arr["prem"][pi[ok], j] = np.asarray(p["c"], dtype=float)[ok]
        oi = _read(cache / series_file(coin["pair"], "oi"))
        if oi and oi.get("t"):
            arr["oi"][:, j] = asof(np.asarray(oi["t"], dtype=np.int64), np.asarray(oi["oi"], dtype=float), t0, T)
        fr = _read(cache / series_file(coin["pair"], "funding"))
        if fr and fr.get("t"):
            ts, rs = np.asarray(fr["t"], dtype=np.int64), np.asarray(fr["r"], dtype=float)
            k = (ts - t0) // H                      # settlement at the start of hour k
            ok = (k >= 0) & (k < T) & (ts % H < 60_000)
            np.add.at(fund[:, j], k[ok], rs[ok])
            # normalised per hour of the interval it covers (Bybit has 1/2/4/8 h intervals and
            # changed the formula for short intervals from 24.11.2026): rate / interval hours
            gap = np.diff(ts, prepend=ts[0] - 8 * H) / H
            gap = np.clip(np.where(gap <= 0, 8, gap), 1, 8)
            arr["fund_h"][:, j] = asof(ts, rs / gap, t0, T)
    c = arr["c"]
    bad = ~(c > 0)
    for k in ("o", "h", "lo", "c"):
        arr[k][bad] = np.nan
    pairs = [c_["pair"] for c_, _ in series]
    btc = next(j for j, (c_, _) in enumerate(series) if c_["symbol"] == "BTCUSDT")
    pn = Panel(t=t0 + np.arange(T, dtype=np.int64) * H, pairs=pairs, o=arr["o"], h=arr["h"], lo=arr["lo"], c=c,
               qv=arr["qv"], prem=arr["prem"], oi=arr["oi"], fund=fund, fund_h=arr["fund_h"],
               bucket=np.full((T, N), BUCKET_D, dtype=np.int8), btc=btc)
    pn.bucket = buckets(pn)
    log.info("panel: %d hours × %d coins (%s … %s)", T, N, t0, t1)
    return pn


def asof(ts: np.ndarray, vals: np.ndarray, t0: int, T: int) -> np.ndarray:
    """Values at timestamps → each hour start's latest value at or before it (NaN before the first)."""
    order = np.argsort(ts)
    ts, vals = ts[order], vals[order]
    hours = t0 + np.arange(T, dtype=np.int64) * H
    k = np.searchsorted(ts, hours, side="right") - 1
    out = np.where(k >= 0, vals[np.clip(k, 0, len(vals) - 1)], np.nan)
    return out


def buckets(p: Panel) -> np.ndarray:
    """Liquidity bucket per hour: the trailing 30-day median of daily quote volume, known at the
    start of the day (computed from complete earlier days only)."""
    T, N = p.c.shape
    day = (p.t - p.t[0]) // (24 * H)
    D = int(day[-1]) + 1
    dq = np.full((D, N), np.nan)
    for d in range(D):
        rows = p.qv[day == d]
        have = np.isfinite(rows).sum(axis=0)
        s = np.nansum(rows, axis=0)
        dq[d] = np.where(have >= 20, s, np.nan)          # a day with ≥ 20 candles counts
    med = np.full((D, N), np.nan)
    for d in range(1, D):
        w = dq[max(0, d - 30):d]
        enough = np.isfinite(w).sum(axis=0) >= 20
        with np.errstate(all="ignore"):
            m = np.nanmedian(np.where(np.isfinite(w), w, np.nan), axis=0) if w.size else np.full(N, np.nan)
        med[d] = np.where(enough, m, np.nan)
    b = np.full((D, N), BUCKET_D, dtype=np.int8)
    for i, (_, lim) in reversed(list(enumerate(BUCKETS))):
        b[med >= lim] = i
    return b[day]


def flipped(p: Panel, seed: int) -> Panel:
    """A null market: every hour's price move (gap to the open, high, low, close against the previous
    close) multiplied by one random sign shared by all coins. Volatility, fat tails, co-movement and
    volume stay; any predictability of returns from the past (or from premium, OI, funding) goes."""
    rng = np.random.default_rng(seed)
    s = rng.choice(np.array([-1.0, 1.0]), size=len(p.t))[:, None]
    c = p.c
    prev = np.vstack([np.full((1, c.shape[1]), np.nan), c[:-1]])
    with np.errstate(all="ignore"):
        lr = np.log(c / prev)
        lo_, lh, ll = np.log(p.o / prev), np.log(p.h / prev), np.log(p.lo / prev)
    step = np.where(np.isfinite(lr), s * lr, 0.0)
    first = np.argmax(np.isfinite(c), axis=0)
    base = c[first, np.arange(c.shape[1])]
    cum = np.cumsum(step, axis=0)
    cum -= cum[first, np.arange(c.shape[1])]
    c2 = base[None, :] * np.exp(cum)
    c2[~np.isfinite(c)] = np.nan
    prev2 = np.vstack([np.full((1, c.shape[1]), np.nan), c2[:-1]])
    up = s > 0
    o2 = prev2 * np.exp(s * lo_)
    h2 = prev2 * np.exp(np.where(up, lh, -ll))
    l2 = prev2 * np.exp(np.where(up, ll, -lh))
    first_row = np.isnan(prev2) & np.isfinite(c2)    # a coin's first candle keeps its own shape
    o2[first_row], h2[first_row], l2[first_row] = p.o[first_row], p.h[first_row], p.lo[first_row]
    return replace(p, o=o2, h=h2, lo=l2, c=c2, extra={"null_seed": seed})
