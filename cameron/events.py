"""Gapper events on hourly candles: Cameron's 'up ≥ 10 % on the day on ≥ 5× relative volume', with
the 24 h before the hour's close as the 'day' and the coin's usual 24 h turnover of the 30 days
before that as 'normal for this time' (a 24 h sum holds every hour of the day once). Only closed
hourly bars are used; an event is known at the close of its hour."""

from __future__ import annotations

import numpy as np

HOUR = 3_600_000
DAY_H = 24
BUCKETS = [("≥ $50M", 50e6), ("$10–50M", 10e6), ("$2–10M", 2e6), ("< $2M", 0.0)]


def bucket_of(turnover: float) -> str:
    for name, lo in BUCKETS:
        if turnover >= lo:
            return name
    return BUCKETS[-1][0]


def grid(d: dict) -> dict:
    """Cached hourly series (t, o, h, l, c, v; gaps possible) → a continuous hourly grid, NaN where a
    bar is missing."""
    t = np.asarray(d["t"], dtype=np.int64)
    if len(t) == 0:
        return {"t": t, **{k: np.zeros(0) for k in "ohlcv"}}
    idx = (t - t[0]) // HOUR
    n = int(idx[-1]) + 1
    out = {"t": t[0] + np.arange(n, dtype=np.int64) * HOUR}
    for k in "ohlcv":
        a = np.full(n, np.nan)
        a[idx] = np.asarray(d[k], dtype=float)
        out[k] = a
    return out


def _window_sum(x: np.ndarray, w: int) -> tuple[np.ndarray, np.ndarray]:
    """Rolling sum and count of non-NaN values over the last w bars (ending at each bar)."""
    ok = ~np.isnan(x)
    cs = np.concatenate([[0.0], np.cumsum(np.where(ok, x, 0.0))])
    cn = np.concatenate([[0], np.cumsum(ok)])
    s, n = np.full(len(x), np.nan), np.zeros(len(x), dtype=int)
    if len(x) >= w:
        s[w - 1:] = cs[w:] - cs[:-w]
        n[w - 1:] = cn[w:] - cn[:-w]
    return s, n


def detect(g: dict, ev: dict) -> list[dict]:
    """Event hours of one coin. `ev`: the spec's `event` block."""
    c, v = g["c"], g["v"]
    n = len(c)
    W, base_d = int(ev["ret_hours"]), int(ev["rvol_base_days"])
    B = base_d * DAY_H
    if n < W + B + 1:
        return []
    qv = c * v
    s24, n24 = _window_sum(qv, int(ev["rvol_hours"]))
    sb, nb = _window_sum(qv, B)
    base = np.full(n, np.nan)       # usual 24 h turnover: the B hours before the 24 h window, per 24 h
    ok_b = nb[:-W] >= float(ev["min_base_coverage"]) * B
    base[W:] = np.where(ok_b & (nb[:-W] > 0), sb[:-W] / np.maximum(nb[:-W], 1) * DAY_H, np.nan)
    ret = np.full(n, np.nan)
    ret[W:] = c[W:] / c[:-W] - 1.0
    with np.errstate(invalid="ignore", divide="ignore"):
        rvol = s24 / base
        cond = (n24 == int(ev["rvol_hours"])) & (ret >= float(ev["min_ret"])) & (rvol >= float(ev["min_rvol"])) \
            & (base > 0) & ~np.isnan(c)
    out, last = [], -10**9
    cool = int(ev["cooldown_hours"])
    for i in np.flatnonzero(cond):
        if i - last < cool:
            continue
        last = i
        # liquidity: median daily turnover of the base_d days before the 24 h window
        a = i - W - B + 1
        days = qv[a:i - W + 1].reshape(base_d, DAY_H)
        daily = np.nansum(days, axis=1) * DAY_H / np.maximum((~np.isnan(days)).sum(axis=1), 1)
        turnover = float(np.median(daily))
        out.append({"i": int(i), "t_hour": int(g["t"][i]), "T": int(g["t"][i]) + HOUR,
                    "ret24": round(float(ret[i]), 4), "rvol": round(float(rvol[i]), 2),
                    "turnover": round(turnover, 0), "bucket": bucket_of(turnover)})
    return out


def context(g: dict, i: int, hours: int = DAY_H) -> dict | None:
    """The hourly part of a session's anchor window: the `hours − 1` bars before the event hour
    (the event hour itself is covered by the minute warm-up). High of day and the VWAP sums."""
    a = i - (hours - 1)
    if a < 0:
        return None
    h, lo, c, v = g["h"][a:i], g["l"][a:i], g["c"][a:i], g["v"][a:i]
    if np.isnan(c).any():
        return None
    tp = (h + lo + c) / 3.0
    return {"hod0": float(h.max()), "pv0": float((tp * v).sum()), "v0": float(v.sum())}
