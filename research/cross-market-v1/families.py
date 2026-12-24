"""Causal hourly signals for the two preregistered cross-market families."""

from dataclasses import dataclass
from itertools import product

import numpy as np
import pandas as pd

LOOKBACK = 720
FAMILIES = ("spot_lag", "perp_pressure")


@dataclass(frozen=True)
class Recipe:
    family: str
    threshold: float
    hold: int

    @property
    def key(self):
        return f"{self.family}-z{self.threshold:.2f}-h{self.hold}"


RECIPES = tuple(Recipe(*args) for args in product(FAMILIES, (1.25, 1.75), (12, 36)))


def change(values, hours):
    diff = np.full(len(values), np.nan)
    diff[hours:] = values[hours:] - values[:-hours]
    return diff


def past_scale(values):
    return pd.Series(values).rolling(LOOKBACK, min_periods=LOOKBACK).std(ddof=1).shift(1).to_numpy()


def standardize(values):
    scale = past_scale(values)
    return np.divide(values, scale, out=np.full(len(values), np.nan), where=scale > 0)


def previous(values):
    return np.r_[np.nan, values[:-1]]


@dataclass(frozen=True)
class Features:
    btc: np.ndarray
    eth: np.ndarray
    joint_spot_residual: np.ndarray
    btc_spot_residual: np.ndarray
    spot_hour: np.ndarray
    perp_hour: np.ndarray
    perp_residual: np.ndarray
    basis_shock: np.ndarray
    basis_hour: np.ndarray
    turnover_relative: np.ndarray


def features(target, btc, eth):
    target_spot = np.log(target.spot_close)
    target_perp = np.log(target.trade_close)
    btc_four = change(np.log(btc.spot_close), 4)
    eth_four = change(np.log(eth.spot_close), 4)
    factor = (btc_four + eth_four) / 2
    four = change(target_spot, 4)
    basis = target_perp - target_spot
    turnover = pd.Series(target.turnover).rolling(4, min_periods=4).sum()
    median = turnover.rolling(LOOKBACK, min_periods=LOOKBACK).median().shift(1)
    return Features(
        standardize(btc_four), standardize(eth_four), standardize(four - factor),
        standardize(four - btc_four), change(target_spot, 1), change(target_perp, 1),
        previous(standardize(change(target_perp, 4) - factor)), previous(standardize(change(basis, 4))),
        change(basis, 1), previous((turnover / median.where(median > 0)).to_numpy()),
    )


def lag(feature, threshold, control):
    direction = np.sign(feature.btc)
    residual = feature.btc_spot_residual if control else feature.joint_spot_residual
    leaders = np.abs(feature.btc) > threshold
    if not control:
        leaders &= direction * feature.eth > threshold
    allowed = leaders & (direction * residual <= -1) & (direction * feature.spot_hour > 0)
    return np.where(allowed, direction, 0).astype(np.int8)


def pressure(feature, threshold, control):
    shock = feature.perp_residual
    direction = -np.sign(shock)
    allowed = (np.abs(shock) > threshold) & (direction * feature.perp_hour > 0)
    if not control:
        allowed &= (
            (np.abs(previous(feature.btc)) <= 1) & (np.abs(previous(feature.eth)) <= 1)
            & (direction * feature.basis_shock <= -1) & (feature.turnover_relative >= 1.5)
            & (direction * feature.basis_hour > 0)
        )
    return np.where(allowed, direction, 0).astype(np.int8)


def signals(recipe, feature, control=False):
    return {"spot_lag": lag, "perp_pressure": pressure}[recipe.family](feature, recipe.threshold, control)
