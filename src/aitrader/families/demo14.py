"""Exact frozen signals from compare-two-years run 48270991701; not a search family."""
from __future__ import annotations

import numpy as np
import pandas as pd

from aitrader import indicators as ta
from aitrader.families.base import Family, Param

NAME = "demo14_frozen"
# Keep IDs and definitions immutable; no approvals are granted by this module.
FROZEN = (
    ("XRP/USDT:USDT", "2h", "demo14-xrp-z52-v1", (52, 3.5, 0, "plain"), (2.5, 4, 0)),
    ("SOL/USDT:USDT", "6h", "demo14-sol-rsi5-v1", (5, 25, 45, 100, "plain"), (4, 2, 0)),
    ("ETHFI/USDT:USDT", "4h", "demo14-ethfi-climax-v1", (10, 2.5, 0, "climax"), (1.5, 2, 0)),
)


def cross(a: pd.Series, b: float) -> pd.Series:
    return (a > b) & (a.shift() <= b)


def signals(df: pd.DataFrame, p: dict) -> pd.DataFrame:
    variant = int(p["d14_variant"])
    c = df.close
    if variant == 1:
        # Original pandas EWM initialization, not the existing SMA-filter RSI family.
        delta = c.diff()
        up = delta.clip(lower=0).ewm(alpha=1 / 5, adjust=False).mean()
        down = (-delta.clip(upper=0)).ewm(alpha=1 / 5, adjust=False).mean()
        r = 100 - 100 / (1 + up / down)
        ema = c.ewm(span=100, adjust=False).mean()
        le, se = cross(r, 25) & (c > ema), cross(-r, -75) & (c < ema)
        lx, sx = cross(r, 45), cross(-r, -55)
    else:
        n, threshold = (52, 3.5) if variant == 0 else (10, 2.5)
        z = (c - c.rolling(n).mean()) / c.rolling(n).std(ddof=0).replace(0, np.nan)
        le, se = cross(z, -threshold), cross(-z, -threshold)
        lx, sx = cross(z, 0), cross(-z, 0)
        if variant == 2:
            # The archive q is quote turnover, NOT base volume * close.
            q = df.get("quote_turnover", pd.Series(np.nan, index=df.index))
            q = pd.to_numeric(q, errors="coerce").where(lambda x: np.isfinite(x) & (x >= 0))
            median = q.rolling(48).median().replace(0, np.nan)
            climax = (q / median).rolling(3).max() > 1.5
            # Missing data disables entries only, including gaps in the full 50-bar window.
            if "date" in df:
                dates = pd.to_datetime(df.date, utc=True)
                contiguous = dates.diff().eq(pd.Timedelta(hours=4)).rolling(49).sum().eq(49)
                climax &= contiguous
            le, se = le & climax, se & climax
    le, se, lx, sx = (x.fillna(False).astype(bool) for x in (le, se, lx, sx))
    le.iloc[:100] = False
    se.iloc[:100] = False
    # Original signed encoding: simultaneous opposite signals cancel.
    return pd.DataFrame({"long_sig": le & ~se, "short_sig": se & ~le,
                         "exit_long_sig": lx & ~sx, "exit_short_sig": sx & ~lx,
                         "conviction": 1.0}, index=df.index)


class FrozenFamily(Family):
    def populate(self, df: pd.DataFrame, params: dict) -> pd.DataFrame:
        out = super().populate(df, params)
        # JS backtest uses Wilder ATR seeded with the mean of the first 14 TRs.
        tr = ta.true_range(df).to_numpy(dtype=float)
        atr = np.full(len(tr), np.nan)
        if len(tr) >= 14 and np.isfinite(tr[:14]).all():
            prev = float(tr[:14].mean())
            atr[13] = prev
            for i in range(14, len(tr)):
                if np.isfinite(tr[i]):
                    prev = tr[i] / 14 + (13 / 14) * prev
                atr[i] = prev
        out["atr"] = atr
        out.loc[~np.isfinite(atr) | (atr <= 0), ["long_sig", "short_sig"]] = False
        return out


DEMO14 = FrozenFamily(name=NAME, title="Exact demo14 frozen candidate",
                      description="Opt-in immutable native signals; not automatically searched or admitted.",
                      entry_params=(Param("d14_variant", "int", 0, 2, 0, "buy"),),
                      signal_fn=signals, affinity="revert")


def candidate_rows() -> list[dict]:
    """Exact configuration records, deliberately without beats_luck or approval."""
    return [{"pair": pair, "timeframe": tf, "id": sid, "family": NAME, "strategy": NAME,
             "params": {"recipe": list(recipe)}, "exits": dict(zip(("sl", "tp", "tr"), exits, strict=True))}
            for pair, tf, sid, recipe, exits in FROZEN]


def to_params(row: dict) -> dict | None:
    for i, exact in enumerate(candidate_rows()):
        if all(row.get(k) == v for k, v in exact.items()):
            x = exact["exits"]
            return DEMO14.normalize({"d14_variant": i, "exit_mode": 1, "sl_atr": x["sl"],
                                    "lab_tp": x["tp"], "lab_trail": x["tr"], "max_hold": 500,
                                    "conv_w": 0, "htf_trend": 0, "vol_regime": 0, "session": 0,
                                    "no_weekend": 0, "event_guard": 0})
    return None
