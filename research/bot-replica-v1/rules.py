"""All twelve fixed rule sets. Each row represents a decision after completed bars."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from panel import Panel, frame, perp, spot
from spec import CLEAN_CARRY, CLEAN_TREND, CRYPTO, PERPS


@dataclass
class Rule:
    target: pd.DataFrame
    gross: float
    band: float = 0.0
    hedge: bool = False
    adverse: float | None = None
    martingale: bool = False


def ewma(series, span):
    return series.ewm(span=span, adjust=False, min_periods=span).mean()


def volatility(returns, span=30, periods=365):
    return returns.ewm(span=span, adjust=False, min_periods=span).std(bias=False) * np.sqrt(periods)


def scores(data):
    return data.rank(axis=1, pct=True, method="average")


def unit(row):
    return row.div(row.abs().sum(axis=1).replace(0, np.nan), axis=0).fillna(0)


def target_vol(raw, returns, vol, cap, periods=365):
    daily_pnl = (raw.shift(1) * returns.reindex_like(raw)).sum(axis=1, min_count=1)
    risk = daily_pnl.rolling(60, min_periods=40).std() * np.sqrt(periods)
    scale = (vol / risk.replace(0, np.nan)).clip(upper=cap).fillna(0)
    return unit(raw).mul(scale, axis=0)


def ranked_portfolio(
    score, count, inv_vol=None, eligible_low=None, eligible_high=None, spread=None
):
    out = frame(score.columns, score.index, 0)
    for t, row in score.iterrows():
        clean = row.dropna()
        if len(clean) < 2 * count:
            continue
        lo = clean if eligible_low is None else clean[eligible_low.loc[t, clean.index].astype(bool)]
        hi = (
            clean
            if eligible_high is None
            else clean[eligible_high.loc[t, clean.index].astype(bool)]
        )
        low, high = lo.nsmallest(count).index, hi.nlargest(count).index
        if len(low) != count or len(high) != count or len(set(low) & set(high)):
            continue
        if spread is not None and spread.loc[t, high].mean() - spread.loc[t, low].mean() < 0.14:
            continue
        low_weights = inv_vol.loc[t, low] if inv_vol is not None else pd.Series(1.0, index=low)
        high_weights = inv_vol.loc[t, high] if inv_vol is not None else pd.Series(1.0, index=high)
        if (
            np.isfinite(low_weights).all()
            and np.isfinite(high_weights).all()
            and (low_weights > 0).all()
            and (high_weights > 0).all()
        ):
            out.loc[t, low] = -0.5 * low_weights / low_weights.sum()
            out.loc[t, high] = 0.5 * high_weights / high_weights.sum()
    return out


def carry(panel, symbols, rate, entry, exit_rule, slots, gross, max_share=1.0, displace=False):
    out = frame(panel.keys, panel.daily, 0)
    held = set()
    for t in panel.daily:
        prices = panel.d_close.loc[t]
        available = {
            perp(s)
            for s in symbols
            if pd.notna(prices[perp(s)])
            and pd.notna(prices[spot(s)])
            and pd.notna(rate.at[t, perp(s)])
        }
        held = {k for k in held if k in available and not exit_rule.at[t, k]}
        candidates = [
            k
            for k in rate.loc[t].sort_values(ascending=False, kind="stable").index
            if k in available and k not in held and entry.at[t, k]
        ]
        for candidate in candidates:
            if len(held) < slots:
                held.add(candidate)
            elif displace:
                weakest = min(held, key=lambda k: (rate.at[t, k], k))
                if rate.at[t, candidate] <= rate.at[t, weakest]:
                    break
                held.remove(weakest)
                held.add(candidate)
            else:
                break
        if not held:
            continue
        pair_gross = gross * min(1 / len(held), max_share)
        for p in held:
            s = spot(p.split(":")[1])
            out.at[t, p] = -pair_gross / 2
            out.at[t, s] = pair_gross / 2
    return Rule(out, gross, hedge=True)


def day_schedule(index, step):
    return ((index - index[0]).days % step) == 0


def make_rules(panel: Panel, period_scale=1.0):
    def period(days):
        return max(2, int(days * period_scale + 0.5))

    crypto = list(map(perp, CRYPTO))
    all_perps = list(map(perp, PERPS))
    close = panel.d_close
    ret = panel.d_returns
    mom7 = scores(close[all_perps].pct_change(7, fill_method=None))
    rate3, rate7 = panel.annual_funding(period(3)), panel.annual_funding(period(7))
    fade3, fade7 = panel.annual_funding(3, True), panel.annual_funding(period(7), True)
    rules = {}

    clean = list(map(perp, CLEAN_CARRY))
    clean_rates = rate3[clean]
    clean_momentum = scores(close[clean].pct_change(7, fill_method=None))
    top = clean_rates.rank(axis=1, method="first", ascending=False) <= 4
    clean_in = ((clean_rates >= 0.20) | (top & (clean_rates >= 0.14))) & (clean_momentum < 0.80)
    clean_out = (clean_rates < 0.03) | ((clean_momentum >= 0.92) & (clean_rates < 0.10))
    rules["dynamic_funding_carry"] = carry(
        panel, CLEAN_CARRY, clean_rates, clean_in, clean_out, 8, 2, 0.22
    )

    trend = list(map(perp, CLEAN_TREND))
    daily_std = volatility(ret[trend], 30) / np.sqrt(365)
    horizons = {5: 0.12, 15: 0.23, period(45): 0.35, 120: 0.30}
    oscillators = [
        (np.log(close[trend]).diff(n) / (daily_std * np.sqrt(n))).clip(-1, 1) * weight
        for n, weight in horizons.items()
    ]
    tsmom = sum(oscillators)
    rules["tsmom_vol_scaled"] = Rule(target_vol(tsmom, ret, 0.14, 2), 2, band=0.20, adverse=0.045)

    stick_in = (fade7 >= 0.08) & (fade3 > 0.02) & (panel.funding_current > 0.02)
    stick_out = (fade7 <= 0.005) | (fade3 <= -0.03)
    rules["sticky_carry"] = carry(panel, PERPS, fade7, stick_in, stick_out, 4, 2, displace=True)

    ideal = close[all_perps]
    er = ideal.diff(14).abs() / ideal.diff().abs().rolling(14).sum().replace(0, np.nan)
    ma20, ma50 = ewma(ideal, 20), ewma(ideal, 50)
    hi = panel.d_high[all_perps].shift(1).rolling(period(25)).max()
    lo = panel.d_low[all_perps].shift(1).rolling(period(25)).min()
    breadth = (ideal > ma50).where(ma50.notna()).mean(axis=1)
    vol = volatility(ret[all_perps], 20)
    relative_vol = vol / vol.rolling(90, min_periods=60).median()
    normal = (relative_vol >= 0.5) & (relative_vol <= 1.5)
    up = ((er >= 0.32) & (ideal > hi) & (ma20 > ma50) & normal).mul(breadth >= 0.50, axis=0)
    down = ((er >= 0.32) & (ideal < lo) & (ma20 < ma50) & normal).mul(breadth <= 0.50, axis=0)
    stage = persistent(up, down, (ideal < ma20) | (ma20 <= ma50), (ideal > ma20) | (ma20 >= ma50))
    rules["regime_trend"] = Rule(unit(stage / vol) * 2, 2, band=0.45)

    leaders = list(map(perp, ("BTCUSDT", "ETHUSDT")))
    alts = [k for k in all_perps if k not in leaders and k != perp("XAUTUSDT")]
    source = np.log(close[leaders]).diff(3)
    hist = source.shift(1).rolling(60)
    z = (source - hist.mean()) / hist.std().replace(0, np.nan)
    impact = frame(alts, panel.daily, np.nan)
    for k in alts:
        contributions = []
        for name in leaders:
            correlation = ret[name].rolling(period(45)).corr(ret[k])
            contributions.append(
                (correlation * z[name]).where((correlation >= 0.40) & (z[name].abs() >= 1.6))
            )
        impact[k] = pd.concat(contributions, axis=1).mean(axis=1)
    relative = ranked_portfolio(impact, 2) * 2
    rules["lead_lag"] = Rule(relative.loc[day_schedule(relative.index, 7)], 2)

    selected = list(map(perp, ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XAUTUSDT")))
    btc, gold = selected[0], selected[-1]
    bitcoin = close[btc]
    b20, b60 = ewma(bitcoin, 20), ewma(bitcoin, period(60))
    off = (
        (bitcoin < b60)
        | (bitcoin.pct_change(5, fill_method=None) <= -0.05)
        | (volatility(ret[btc], 20) > 0.85)
    )
    on = (bitcoin > b60 * 1.01) & (b20 > b60) & ~off
    rot = frame(selected, panel.daily, 0)
    rot.loc[:, selected[:-1]] = unit(close[selected[:-1]].notna().astype(float)).mul(on, axis=0)
    rot[gold] = (off & close[gold].notna()).astype(float)
    rules["crisis_rotation"] = Rule(rot.loc[day_schedule(rot.index, 5)], 1)

    extreme_rates = rate7[all_perps]
    centered = scores(extreme_rates) * 2 - 1
    top_side = (centered >= 0.60) & (mom7 <= 0.80)
    bottom_side = centered <= -0.60
    # Funding spread is the mean high-rate leg minus the mean low-rate leg.
    extremes = ranked_portfolio(
        extreme_rates, 2, eligible_low=bottom_side, eligible_high=top_side, spread=extreme_rates
    )
    rules["funding_ls"] = Rule((-2 * extremes).loc[day_schedule(extremes.index, 7)], 2)

    flags_in = (rate7 > 0.15) & (mom7.reindex_like(rate7) <= 0.80)
    flags_out = (rate7 < 0.02) | (mom7.reindex_like(rate7) > 0.92)
    rules["carry_20"] = carry(panel, PERPS, rate7[all_perps], flags_in, flags_out, 6, 2.5)

    price4 = panel.hourly_close[crypto]
    prev_hi = panel.high[crypto].shift(2).loc[price4.index]
    prev_lo = panel.low[crypto].shift(2).loc[price4.index]
    up48, down48 = prev_hi.rolling(period(48)).max(), prev_lo.rolling(period(48)).min()
    mid = (prev_hi.rolling(24).max() + prev_lo.rolling(24).min()) / 2
    active = persistent(price4 > up48, price4 < down48, price4 < mid, price4 > mid)
    scale = volatility(panel.h_returns[crypto], 180, 365 * 6)
    rules["brk_4h"] = Rule(target_vol(active / scale, panel.h_returns, 0.14, 2.5, 365 * 6), 2.5)

    gold_assets = list(map(perp, ("BTCUSDT", "ETHUSDT", "SOLUSDT", "XAUTUSDT")))
    g = close[gold_assets]
    g_hi = panel.d_high[gold_assets].shift(1).rolling(period(20)).max()
    g_lo = panel.d_low[gold_assets].shift(1).rolling(period(20)).min()
    channel = (2 * (g - g_lo) / (g_hi - g_lo).replace(0, np.nan) - 1).clip(-1, 1)
    trend_score = (
        (ewma(g, 20) / ewma(g, 60) - 1) / (volatility(ret[gold_assets], 30) * np.sqrt(20 / 365))
    ).clip(-1, 1)
    combined = (0.5 * trend_score + 0.5 * channel).clip(lower=0)
    combined[gold] = combined[gold].where(~(bitcoin < b60), combined[gold] * 2)
    smoothed = ewma(unit(combined), 3).where(g.notna(), 0)
    rules["gold_rot"] = Rule(target_vol(smoothed, ret, 0.12, 2.5), 2.5)

    annual_vol = volatility(ret[crypto], 30)
    momentum = np.log(close[crypto]).diff(14) / annual_vol
    fund_score = 0.70 * (1 - scores(rate7[crypto])) + 0.30 * scores(momentum)
    neutral = ewma(ranked_portfolio(fund_score, 5, 1 / annual_vol), 5).where(
        close[crypto].notna(), 0
    )
    longs = neutral.clip(lower=0)
    shorts = -neutral.clip(upper=0)
    preserved = np.minimum(longs.sum(axis=1), shorts.sum(axis=1))
    neutral = (unit(longs) - unit(shorts)).mul(preserved * 2.5, axis=0)
    rules["fund_ls"] = Rule(neutral, 2.5)

    m = close[crypto]
    diff = ewma(m, 15) - ewma(m, period(45))
    rules["martingale_grok"] = Rule(np.sign(diff).fillna(0), 1.6, martingale=True)
    return rules


def persistent(up, down, exit_long, exit_short):
    states = np.zeros(up.shape, dtype=np.int8)
    previous = np.zeros(up.shape[1], dtype=np.int8)
    for i, (buy, sell, xl, xs) in enumerate(
        zip(
            up.to_numpy(), down.to_numpy(), exit_long.to_numpy(), exit_short.to_numpy(), strict=True
        )
    ):
        previous[(previous > 0) & xl | (previous < 0) & xs] = 0
        previous[(previous == 0) & buy] = 1
        previous[(previous == 0) & sell] = -1
        states[i] = previous
    return pd.DataFrame(states, index=up.index, columns=up.columns)
