"""Bybit Atlas 2.2 recipes on the bot's own 15m candles (owner, 13.12.2026).

Owner 13.12.2026 ≈ 14:00 Oslo: «основной движок будет вот этот … sol добавь в торговлю». Atlas searches on
15m Bybit candles grouped into longer bars (45m = three 15m candles, counted from UTC midnight). This module
rebuilds those bars from the bot's 15m dataframe and computes the signal, the filters and the ATR exactly as
atlas/signals.go, atlas/indicators.go and atlas/catalog.go do (same recursions, same warm-up, same NaN
behaviour), so what trades is what Atlas found. research/atlas/parity.json compares the signals of this
module with the Go engine on the whole history.

A signal of bar i (45m) becomes the entry flag of the last 15m candle of that bar: Freqtrade enters at the open
of the next 15m candle – where Atlas enters (`signal.at = (i+1)·factor`). The ATR of the signal bar is the
strategy's ATR (stop 5.7 ATR, target 5.4 ATR); max hold is counted in 15m candles (25 bars of 45m = 75).

Turnover: Atlas filters on Bybit's quote turnover. Freqtrade candles carry only the base volume, so live the bot
reads the native turnover of its last 1000 15m candles from Bybit (`native_quote`, like demo14_data); a candle
without it falls back to volume × typical price (research/atlas/parity.json measures how often that fallback
would change a signal).
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

import numpy as np
import pandas as pd

from aitrader.families.base import EXIT_PARAMS, GENE_PARAMS, Family, Param

NAME = "atlas_frozen"
ENGINE = "Bybit Atlas 2.2"
WARMUP = 96  # signalWarmup in atlas/signals.go (bars of the strategy's frame)


@dataclass(frozen=True)
class Recipe:
    id: str
    symbol: str
    frame: int            # minutes, a multiple of 15 that divides a day
    signal: str           # "efficiency" | "squeeze"
    period: int
    level: float
    side: int             # +1 long, −1 short
    filters: tuple        # (("trend", n, ±1) | ("flow_low"/"flow_high"/"vol_low"/"vol_high", n, cut) | ("slope", n, cut), …)
    stop: float           # ATR
    target: float         # ATR
    hold: int             # bars of the frame
    atlas_id: str
    title: str


RECIPES = (
    Recipe("atlas-sol-eff8-v1", "SOL", 45, "efficiency", 8, 0.46, -1, (("flow_low", 64, 0.65),), 5.7, 5.4, 25,
           "173183c8917dcd", "Импульс эффективности Кауфмана 45m, шорт"),
    # Compared with the MNT strategy that trades (owner: «сравни новую mnt с той что сейчас торгует»); not traded.
    Recipe("atlas-mnt-sqz23-v1", "MNT", 45, "squeeze", 23, 1.18, -1, (("trend", 54, 1), ("flow_high", 24, 1.1)),
           1.55, 7.0, 84, "f31fe013050a83", "Пробой после сжатия 45m, шорт"),
)
TRADED = ("atlas-sol-eff8-v1",)
APPROVED = {f"{r.symbol}/USDT:USDT": r.id for r in RECIPES if r.id in TRADED}


# ------------------------------------------------------------------ Atlas indicators (exact)
def _rma(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    count, value, alpha = 0, 0.0, 1.0 / n
    for i, v in enumerate(x):
        if not np.isfinite(v):
            continue
        if count < n:
            value += v
            count += 1
            if count < n:
                continue
            value /= n
        else:
            value = alpha * v + (1 - alpha) * value
        out[i] = value
    return out


def _ema(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    prev, alpha = np.nan, 2.0 / (n + 1)
    for i, v in enumerate(x):
        if not np.isfinite(v):
            continue
        prev = v if not np.isfinite(prev) else alpha * v + (1 - alpha) * prev
        out[i] = prev
    return out


def _sma(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    total = 0.0
    for i, v in enumerate(x):
        total += v
        if i >= n:
            total -= x[i - n]
        if i >= n - 1:
            out[i] = total / n
    return out


def _rolling_sum(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    total, valid = 0.0, 0
    for i, v in enumerate(x):
        if np.isfinite(v):
            total += v
            valid += 1
        if i >= n and np.isfinite(x[i - n]):
            total -= x[i - n]
            valid -= 1
        if valid == n:
            out[i] = total
    return out


def _previous_extreme(x: np.ndarray, n: int, maximum: bool) -> np.ndarray:
    """min/max of the n bars before i (atlas previousExtreme)."""
    s = pd.Series(x)
    r = (s.rolling(n).max() if maximum else s.rolling(n).min()).shift(1).to_numpy(copy=True)
    r[:n] = np.nan
    return r


def _efficiency(close: np.ndarray, n: int) -> np.ndarray:
    steps = np.full(len(close), np.nan)
    steps[1:] = np.abs(np.diff(close))
    total = _rolling_sum(steps, n)
    out = total.copy()
    for i in range(n, len(out)):
        if total[i] > 0:
            out[i] = (close[i] - close[i - n]) / total[i]
        else:
            out[i] = 0.0
    return out


def frame_bars(df: pd.DataFrame, minutes: int) -> pd.DataFrame:
    """Complete bars of `minutes` from 15m candles, aligned to UTC midnight like Atlas (`makeFrame`)."""
    k = minutes // 15
    t = pd.to_datetime(df["date"], utc=True)
    key = t.dt.floor(f"{minutes}min")
    approx = df["volume"] * (df["high"] + df["low"] + df["close"]) / 3.0
    quote = df["quote"].where(df["quote"].notna(), approx) if "quote" in df else approx
    work = pd.DataFrame({"key": key.to_numpy(), "date": t.to_numpy(), "open": df["open"].to_numpy(),
                         "high": df["high"].to_numpy(), "low": df["low"].to_numpy(), "close": df["close"].to_numpy(),
                         "volume": df["volume"].to_numpy(), "quote": np.asarray(quote, dtype=float),
                         "row": np.arange(len(df))})
    g = work.groupby("key", sort=True)
    bars = g.agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"),
                 volume=("volume", "sum"), quote=("quote", "sum"), n=("row", "count"), first=("date", "min"),
                 last=("date", "max"), row=("row", "max"))
    keys = bars.index
    complete = (bars["n"] == k) & (bars["first"] == keys) & (bars["last"] == keys + pd.Timedelta(minutes=minutes - 15))
    return bars[complete.to_numpy()].reset_index(names="start")


def _filter(term: tuple, side: int, close, atr, quote, ema_cache) -> np.ndarray:
    kind, n, cut = term
    d = float(side)
    with np.errstate(invalid="ignore"):
        if kind == "trend":
            ref = ema_cache(n)
            return d * cut * (close - ref) > 0
        if kind in ("vol_high", "vol_low"):
            ref = _ema(atr, n)
            return atr > cut * ref if kind == "vol_high" else atr < cut * ref
        if kind in ("flow_high", "flow_low"):
            ref = _sma(quote, n)
            return quote > cut * ref if kind == "flow_high" else quote < cut * ref
        if kind == "slope":
            ref = ema_cache(n)
            prev = np.concatenate([np.full(3, np.nan), ref[:-3]])
            return d * (ref - prev) > cut * atr
    raise ValueError(f"unknown Atlas filter {kind!r}")


def bar_signals(bars: pd.DataFrame, r: Recipe) -> tuple[np.ndarray, np.ndarray]:
    """(signal flag per bar, ATR per bar) on complete frame bars – atlas `(*frameData).signals`."""
    close, high, low = (bars[c].to_numpy(dtype=float) for c in ("close", "high", "low"))
    quote = bars["quote"].to_numpy(dtype=float)
    n = len(close)
    tr = high - low
    if n > 1:
        prev = close[:-1]
        tr[1:] = np.maximum.reduce([tr[1:], np.abs(high[1:] - prev), np.abs(low[1:] - prev)])
    atr = _rma(tr, 14)
    emas: dict[int, np.ndarray] = {}

    def ema_cache(k: int) -> np.ndarray:
        if k not in emas:
            emas[k] = _ema(close, k)
        return emas[k]

    d = float(r.side)
    test = np.zeros(n, dtype=bool)
    with np.errstate(invalid="ignore"):
        if r.signal == "efficiency":
            v = _efficiency(close, r.period)
            prev = np.concatenate([[np.nan], v[:-1]])
            test = (d * prev <= r.level) & (d * v > r.level)
        elif r.signal == "squeeze":
            cur = _previous_extreme(high if r.side > 0 else low, r.period, r.side > 0)
            ref = _ema(atr, 48)
            atr1 = np.concatenate([[np.nan], atr[:-1]])
            ref1 = np.concatenate([[np.nan], ref[:-1]])
            cur1 = np.concatenate([[np.nan], cur[:-1]])
            close1 = np.concatenate([[np.nan], close[:-1]])
            atr2 = np.concatenate([[np.nan, np.nan], atr[:-2]])
            test = (atr1 <= r.level * ref1) & (d * (close1 - cur1) <= 0.0 * atr2) & (d * (close - cur) > 0.0 * atr1)
        else:
            raise ValueError(f"unknown Atlas signal {r.signal!r}")
        ok = test & (atr > 0)
        for term in r.filters:
            ok &= _filter(term, r.side, close, atr, quote, ema_cache)
    ok[:max(WARMUP, 2)] = False
    return ok, atr


def recipe_signals(df: pd.DataFrame, r: Recipe) -> pd.DataFrame:
    """Entry flags and the strategy's ATR on the 15m rows of `df`."""
    out = pd.DataFrame(index=df.index)
    out["sig"] = False
    out["atr"] = np.nan
    bars = frame_bars(df, r.frame)
    if len(bars) < 3:
        return out
    ok, atr = bar_signals(bars, r)
    rows = bars["row"].to_numpy()
    sig = np.zeros(len(df), dtype=bool)
    sig[rows[ok]] = True
    a = np.full(len(df), np.nan)
    a[rows] = atr
    out["sig"] = sig
    out["atr"] = pd.Series(a, index=df.index).ffill().to_numpy()
    return out


# ------------------------------------------------------------------ the family
def _signals(df: pd.DataFrame, p: dict) -> pd.DataFrame:
    r = RECIPES[int(p["atlas_variant"])]
    res = recipe_signals(df, r)
    none = pd.Series(False, index=df.index)
    sig = pd.Series(res["sig"].to_numpy(), index=df.index)
    return pd.DataFrame({"long_sig": sig if r.side > 0 else none, "short_sig": sig if r.side < 0 else none,
                         "exit_long_sig": none, "exit_short_sig": none, "conviction": 1.0, "atr": res["atr"].to_numpy()},
                        index=df.index)


class AtlasFamily(Family):
    """Exact Atlas recipes: the strategy's own ATR (of its frame) and Atlas' stop/target range."""

    def __post_init__(self) -> None:
        wide = {"sl_atr": Param("sl_atr", "float", 0.5, 9.0, 2.0, "sell", 2),
                "lab_tp": Param("lab_tp", "float", 0.0, 20.0, 0.0, "sell", 6),
                "max_hold": Param("max_hold", "int", 1, 2000, 72, "sell")}
        params = tuple(self.entry_params) + GENE_PARAMS + tuple(wide.get(p.name, p) for p in EXIT_PARAMS)
        object.__setattr__(self, "params", params)

    def populate(self, df: pd.DataFrame, params: dict) -> pd.DataFrame:
        p = self.normalize(params)
        df = df.copy()
        sig = self.signal_fn(df, p)
        for col in ("long_sig", "short_sig", "exit_long_sig", "exit_short_sig"):
            df[col] = sig[col].fillna(False).astype(bool).to_numpy()
        df["atr"] = sig["atr"].to_numpy()
        df["conviction"] = 1.0
        warm = df["atr"].isna() | (df["atr"] <= 0)
        df.loc[warm, ["long_sig", "short_sig"]] = False
        return df


FAMILY = AtlasFamily(
    name=NAME, title="Bybit Atlas 2.2 configurations",
    description="Immutable recipes found by the owner's Atlas engine, computed on frames rebuilt from 15m candles.",
    entry_params=(Param("atlas_variant", "int", 0, len(RECIPES) - 1, 0, "buy"),),
    signal_fn=_signals,
)


def _row(i: int, r: Recipe) -> dict:
    return {"id": r.id, "pair": f"{r.symbol}/USDT:USDT", "timeframe": "15m", "frame": f"{r.frame}m",
            "family": NAME, "strategy": r.signal, "name": f"Atlas: {r.title}",
            "params": {"frame": r.frame, "period": r.period, "level": r.level, "side": "short" if r.side < 0 else "long",
                       "filters": [list(f) for f in r.filters]},
            "exits": {"sl": r.stop, "tp_atr": r.target, "tr": 0, "hold": r.hold * r.frame // 15},
            "source_id": f"atlas-{r.atlas_id}", "atlas_id": r.atlas_id}


ROWS = tuple(_row(i, r) for i, r in enumerate(RECIPES))


def candidate_rows() -> list[dict]:
    return deepcopy([row for row in ROWS if row["id"] in TRADED])


def to_params(row: dict) -> dict | None:
    for i, exact in enumerate(ROWS):
        if all(row.get(k) == v for k, v in exact.items()):
            r = RECIPES[i]
            return FAMILY.normalize({"atlas_variant": i, "exit_mode": 1, "sl_atr": r.stop,
                                     "lab_tp": round(r.target / r.stop, 6), "lab_trail": 0,
                                     "max_hold": r.hold * r.frame // 15, "conv_w": 0})
    return None


_quote_cache: dict = {}


def native_quote(pair: str, dates: pd.Series, fetch=None) -> pd.Series:
    """Bybit's own USDT turnover of the bot's 15m candles (NaN where Bybit has none); cached per closed candle."""
    from aitrader.demo14_data import fetch_rows

    t = pd.to_datetime(dates, utc=True)
    last = int(t.iloc[-1].timestamp() * 1000)
    key = (pair, last)
    hit = _quote_cache.get(key)
    if hit is None:
        rows = (fetch or fetch_rows)(pair.split("/")[0] + "USDT", "15", last + 15 * 60_000 - 1, 1000)
        hit = {int(r[0]): float(r[6]) for r in rows if len(r) >= 7}
        if len(_quote_cache) > 32:
            _quote_cache.clear()
        _quote_cache[key] = hit
    return pd.Series([hit.get(int(x.timestamp() * 1000), np.nan) for x in t], index=dates.index, dtype=float)


def matches(pair: str, timeframe: str, sid: str, params: dict) -> bool:
    for row in ROWS:
        if (pair, timeframe, sid) == (row["pair"], row["timeframe"], row["id"]):
            return params == to_params(row)
    return False
