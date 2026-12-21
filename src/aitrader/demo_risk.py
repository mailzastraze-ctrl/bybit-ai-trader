"""Conservative Demo-only sizing. All risks are quote-currency losses, not margin."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

ORDER_HEADROOM = 0.98
COST_BUFFER = 0.002  # estimated round-trip fee/slippage allowance; not a loss guarantee
MIN_CORR_OBS = 48


def positive(value) -> float | None:
    try:
        v = float(value)
        return v if math.isfinite(v) and v > 0 else None
    except (ValueError, TypeError):
        return None


def order_cap(market: dict | None) -> float | None:
    # Bybit linear quantity is the asset quantity. No sizing on unknown metadata.
    info = (market or {}).get("info") or {}
    lot = info.get("lotSizeFilter") or {}
    cap = positive(lot.get("maxMktOrderQty"))
    if cap is None:
        return None
    step = positive(lot.get("qtyStep"))
    limit = ORDER_HEADROOM * cap
    return math.floor(limit / step) * step if step else limit


def aligned_hourly_returns(df: pd.DataFrame, now) -> pd.Series:
    """Only closed UTC hours; gaps cannot become one-hour returns."""
    if df is None or df.empty or not {"date", "close"} <= set(df):
        return pd.Series(dtype=float)
    dates = pd.to_datetime(df["date"], utc=True)
    ts = pd.Timestamp(now)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    idx = pd.DatetimeIndex(dates)
    closes = pd.Series(df["close"].to_numpy(dtype=float), index=idx)
    closes = closes[~closes.index.duplicated(keep=False)].sort_index()
    # Select the final 15m bar of each completed UTC hour.
    closes = closes[(closes.index.minute == 45) & (closes.index.second == 0)
                    & (closes.index + pd.Timedelta(minutes=15) <= ts)]
    if closes.empty or closes.index[-1] + pd.Timedelta(hours=1, minutes=15) < ts:
        return pd.Series(dtype=float)
    closes = closes.where((closes > 0) & np.isfinite(closes)).asfreq("1h")
    return np.log(closes).diff().dropna().tail(168)


def correlation_penalty(a: pd.Series, others: list[tuple[pd.Series, float]], budget: float) -> float:
    """Increase risk consumption for coincident same-direction positions.

    Unknown or stale correlation is treated as 1, never a diversification credit.
    Negative correlation does not permit increasing the base allocation.
    """
    if budget <= 0:
        return 1.0
    weighted = 0.0
    for b, risk in others:
        joined = pd.concat([a, b], axis=1, join="inner").dropna()
        rho = joined.iloc[:, 0].corr(joined.iloc[:, 1]) if len(joined) >= MIN_CORR_OBS else float("nan")
        rho = max(0.0, min(1.0, float(rho))) if math.isfinite(rho) else 1.0
        weighted += rho * max(0.0, risk)
    return 1.0 + min(1.0, weighted / budget)


def max_entry_risk(equity: float, slots: int, total: float, same: float, penalty: float,
                   max_total: float, max_side: float) -> float:
    if not positive(equity) or slots <= 0:
        return 0.0
    return max(0.0, min(equity * max_total / slots / max(1.0, penalty),
                        equity * max_total - total, equity * max_side - same))
