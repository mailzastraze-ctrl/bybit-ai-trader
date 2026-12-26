"""Point-in-time inputs for the native Bybit 4h and daily replays."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd
from spec import DAY, END, FOUR_HOURS, LINEAR, SPOT, WARMUP


def perp(symbol):
    return "linear:" + symbol


def spot(symbol):
    return "spot:" + symbol


def time_index(ms):
    return pd.to_datetime(ms, unit="ms", utc=True)


def frame(keys, index, value=np.nan):
    return pd.DataFrame(value, index=index, columns=keys, dtype=float)


class Panel:
    def __init__(self, folder: Path, end=END):
        self.end = end
        self.keys = [perp(s) for s in LINEAR] + [spot(s) for s in SPOT]
        self.grid = time_index(np.arange(WARMUP, end + FOUR_HOURS, FOUR_HOURS))
        self.decisions = self.grid[:-1]
        self.daily = self.grid[(self.grid.hour == 0) & (self.grid > self.grid[0])]
        self.open, self.high, self.low, self.close = (frame(self.keys, self.grid) for _ in range(4))
        self.pay = frame(self.keys, self.grid, 0)
        self.apr_instant = frame([perp(s) for s in LINEAR], self.grid)
        self.funding_first = {}
        self.funding_last = {}
        self.funding_events = {}
        self.usable_to = {}
        self.filters = {}
        self.coverage = json.loads((folder / "coverage.json").read_text())
        for entry in self.coverage["instruments"]:
            self._load(folder, entry)
        self.d_close = self._daily(self.close, "last")
        self.d_high = self._daily(self.high, "max")
        self.d_low = self._daily(self.low, "min")
        self.d_returns = np.log(self.d_close).diff()
        self.hourly_close = self.close.shift(1)
        self.h_returns = np.log(self.hourly_close).diff()
        self.d_pay = self.pay.resample("D", label="right", closed="right").sum().reindex(self.daily)
        for key in self.apr_instant.columns:
            first, last = self.funding_first.get(key), self.funding_last.get(key)
            if first is None:
                self.d_pay[key] = np.nan
            else:
                clear = (self.daily - pd.Timedelta(days=1) >= first - pd.Timedelta(days=1)) & (
                    self.daily <= last + pd.Timedelta(days=1)
                )
                self.d_pay[key] = self.d_pay[key].where(clear)
        self.funding_current = self.apr_instant.reindex(self.daily)

    def _daily(self, values, function):
        r = values.iloc[:-1].resample("D", label="right", closed="left")
        observed = r.count().reindex(self.daily)
        return r.agg(function).reindex(self.daily).where(observed == 6)

    def _load(self, folder, metadata):
        key = f"{metadata['category']}:{metadata['symbol']}"
        with gzip.open(folder / metadata["file"], "rt") as fd:
            raw = json.load(fd)
        if metadata["error"] or not raw["prices"]:
            return
        prices = pd.DataFrame(
            raw["prices"], columns=["time", "open", "high", "low", "close", "volume"]
        )
        stamps = prices["time"].to_numpy(dtype=np.int64)
        if (
            np.any(np.diff(stamps) <= 0)
            or np.any(stamps % FOUR_HOURS)
            or np.any(prices[["open", "high", "low", "close"]].to_numpy() <= 0)
        ):
            raise ValueError(f"Invalid native candles for {key}")
        prices.index = time_index(stamps)
        prices = prices.loc[prices.index.intersection(self.grid)]
        self.usable_to[key] = prices.index[-1] + pd.Timedelta(hours=4)
        self.filters[key] = raw.get("instrument", {}).get("lotSizeFilter", {})
        for field in ("open", "high", "low", "close"):
            getattr(self, field).loc[prices.index, key] = prices[field]
        if not raw["funding"]:
            return
        funding = pd.DataFrame(raw["funding"], columns=["time", "rate"])
        times = funding["time"].to_numpy(dtype=np.int64)
        if np.any(np.diff(times) <= 0):
            raise ValueError(f"Invalid funding events for {key}")
        self.funding_first[key], self.funding_last[key] = time_index(times[[0, -1]])
        self.funding_events[key] = pd.Series(funding["rate"].to_numpy(), index=time_index(times))
        slots = time_index((times + FOUR_HOURS - 1) // FOUR_HOURS * FOUR_HOURS)
        totals = funding["rate"].groupby(slots).sum()
        present = totals.index.intersection(self.grid)
        self.pay.loc[present, key] = totals.loc[present]
        distances = np.diff(times)
        apr = funding["rate"].iloc[1:].to_numpy() * 365 * DAY / distances
        apr[distances > DAY] = np.nan
        events = pd.Series(apr, index=time_index(times[1:]))
        self.apr_instant[key] = events.reindex(
            self.grid, method="ffill", tolerance=pd.Timedelta(days=1)
        )

    def annual_funding(self, length, ema=False):
        flows = self.d_pay.loc[:, self.apr_instant.columns]
        if ema:
            return 365 * flows.ewm(
                span=length, adjust=False, min_periods=length, ignore_na=False
            ).mean().where(flows.notna())
        return 365 * flows.rolling(length).mean()
