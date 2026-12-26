"""Multi-sleeve native Bybit mark, funding and fill ledger for research and paper."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import ROUND_DOWN, Decimal
from math import isfinite, lcm

import numpy as np
import pandas as pd
from spec import CAPITAL

EPS = 1e-10
BELLS = (1.0, 1.3, 1.6, 1.3, 0.8)


@dataclass
class Position:
    qty: float
    price: float
    fees: float
    funding: float
    opened: str


@dataclass
class SeriesRisk:
    level: int = 0
    realized: float = 0.0
    start: float = 0.0
    paused: int = 0


class Replay:
    def __init__(
        self,
        panel,
        rules,
        weights,
        max_gross,
        cost,
        *,
        adaptive=None,
        max_position=None,
        brake=None,
        quote_spreads=None,
        funding_after=None,
        use_lots=False,
    ):
        self.panel, self.rules = panel, rules
        self.weights = weights
        self.cap, self.fee, self.slip = max_gross, *cost
        self.adaptive = adaptive
        self.position_cap, self.brake = max_position, brake
        self.quote_spreads = quote_spreads or {}
        self.funding_after = funding_after
        self.use_lots = use_lots
        self.cash = self.peak = CAPITAL
        self.paused = False
        self.prior_scale = 1.0
        self.positions = {}
        self.series = {}
        self.adverse = {}
        self.trades = []
        self.orders = []
        self.marks = {}
        self.history = []
        self.active = {}
        self.funding_net = self.fees = self.slippage = 0.0
        self.maximum_gross = self.maximum_position = 0.0
        self.skips = self.brake_hits = 0

    def mark(self, prices):
        for key, p in self.positions.items():
            price = prices.get(key[1], np.nan)
            if np.isfinite(price):
                self.cash += p.qty * (price - self.marks[key])
                self.marks[key] = price

    def fund(self, rates):
        for key, p in self.positions.items():
            amount = -p.qty * self.marks[key] * rates.get(key[1], 0)
            p.funding += amount
            self.cash += amount
            self.funding_net += amount

    def lot(self, key):
        limits = self.panel.filters.get(key, {})
        step = limits.get("qtyStep") or limits.get("basePrecision") or "0.00000001"
        return Decimal(step)

    @staticmethod
    def quantize(qty, step):
        value = Decimal(str(abs(qty)))
        rounded = (value / step).to_integral_value(rounding=ROUND_DOWN) * step
        return float(rounded) * np.sign(qty)

    def min_order(self, key, qty, price):
        limits = self.panel.filters.get(key, {})
        minimum = float(limits.get("minOrderQty") or 0)
        notional = float(limits.get("minNotionalValue") or limits.get("minOrderAmt") or 0)
        return abs(qty) >= minimum and abs(qty) * price >= notional

    def trade(self, at, key, qty, raw, reason):
        old = self.positions.get(key)
        q0 = old.qty if old else 0.0
        if self.use_lots and abs(qty) > EPS:
            qty = self.quantize(qty, self.lot(key[1]))
            if not self.min_order(key[1], qty - q0, raw):
                return
        delta = qty - q0
        if abs(delta) < EPS:
            return
        if not isfinite(raw) or raw <= 0:
            self.skips += 1
            return
        if old:
            self.cash += q0 * (raw - self.marks[key])
            self.marks[key] = raw
        executable = raw + np.sign(delta) * self.quote_spreads.get(key[1], 0.0)
        fill = executable * (1 + np.sign(delta) * self.slip)
        fee = abs(delta) * fill * self.fee
        slip = delta * (fill - raw)
        self.cash -= fee + slip
        self.fees += fee
        self.slippage += slip
        self.orders.append(
            {
                "at": at.isoformat(),
                "sleeve": key[0],
                "instrument": key[1],
                "qty": delta,
                "fill": fill,
                "reference": raw,
                "fee": fee,
                "reason": reason,
            }
        )

        reduce = min(abs(delta), abs(q0)) if old and delta * q0 < 0 else 0.0
        if reduce:
            frac = reduce / abs(q0)
            entry_fee = old.fees * frac
            funding = old.funding * frac
            exit_fee = fee * reduce / abs(delta)
            pnl = np.sign(q0) * reduce * (fill - old.price) - entry_fee - exit_fee + funding
            self.trades.append(
                {
                    "at": at.isoformat(),
                    "sleeve": key[0],
                    "instrument": key[1],
                    "qty": reduce,
                    "direction": int(np.sign(q0)),
                    "entry": old.price,
                    "exit": fill,
                    "funding": funding,
                    "fees": entry_fee + exit_fee,
                    "pnl": pnl,
                    "reason": reason,
                    "opened": old.opened,
                    "flat": bool(abs(qty) < EPS or qty * q0 < 0),
                }
            )
            if self.rules[key[0]].martingale and abs(qty) < EPS:
                state = self.series.setdefault(key, SeriesRisk())
                if pnl > 0:
                    state.level, state.realized, state.start = 0, 0, 0
                else:
                    state.realized += pnl
                    state.level = min(state.level + 1, len(BELLS) - 1)
            old.fees -= entry_fee
            old.funding -= funding
        if abs(qty) < EPS:
            self.positions.pop(key, None)
            self.marks.pop(key, None)
        elif old and q0 * qty > 0:
            if abs(qty) > abs(q0):
                old.price = (abs(q0) * old.price + abs(delta) * fill) / abs(qty)
                old.fees += fee
            old.qty = qty
        else:
            opening_fee = fee * abs(qty) / abs(delta)
            self.positions[key] = Position(qty, fill, opening_fee, 0.0, at.isoformat())
            self.marks[key] = raw

    def restricted(self, sleeve, desired, prices):
        rule = self.rules[sleeve]
        targets = {
            k: v for k, v in desired.items() if abs(v) > EPS or (sleeve, k) in self.positions
        }
        if rule.hedge:
            for key in list(targets):
                if not key.startswith("linear:"):
                    continue
                asset = key.split(":")[1]
                other = "spot:" + asset
                left, right = prices.get(key, np.nan), prices.get(other, np.nan)
                if not (isfinite(left) and isfinite(right)):
                    targets.pop(key, None)
                    targets.pop(other, None)
                    continue
                notional = abs(targets.get(key, 0)) + abs(targets.get(other, 0))
                common = notional / (left + right)
                targets[key], targets[other] = -common * left, common * right
        for key, value in list(targets.items()):
            stopped = self.adverse.get((sleeve, key), 0)
            if stopped and np.sign(value) == stopped:
                targets[key] = 0.0
            elif stopped:
                self.adverse.pop((sleeve, key), None)
        return targets

    def adjust(self, at, goals, prices, force=False):
        if not goals or self.cash <= 0:
            return
        positions = {}
        for sleeve, goal in goals.items():
            positions.update(
                {
                    (sleeve, key): value
                    for key, value in self.restricted(sleeve, goal, prices).items()
                }
            )
        if not positions:
            return
        exposure = {}
        held_total = 0.0
        for key, p in self.positions.items():
            if key not in positions:
                held = abs(p.qty * self.marks[key]) / self.cash
                held_total += held
                exposure[key[1]] = exposure.get(key[1], 0.0) + held
        planned = {}
        for key, value in positions.items():
            if not np.isfinite(prices.get(key[1], np.nan)) and key in self.positions:
                actual = abs(self.positions[key].qty * self.marks[key]) / self.cash
                held_total += actual
                exposure[key[1]] = exposure.get(key[1], 0.0) + actual
            elif np.isfinite(prices.get(key[1], np.nan)):
                planned[key] = value
        by_market = {}
        gross = sum(abs(value) for value in planned.values())
        scale = min(1.0, max(0.0, self.cap - held_total) / gross) if gross else 1.0
        for key, value in planned.items():
            by_market[key[1]] = by_market.get(key[1], 0.0) + abs(value)
        spot_total = sum(v for k, v in by_market.items() if k.startswith("spot:"))
        existing_spot = sum(v for k, v in exposure.items() if k.startswith("spot:"))
        if spot_total:
            scale = min(scale, max(0.0, 1.0 - existing_spot) / spot_total)
        if self.position_cap is not None:
            for symbol, value in by_market.items():
                if value:
                    scale = min(
                        scale, (max(0.0, self.position_cap - exposure.get(symbol, 0.0))) / value
                    )
        # Freeze the cash reference so each leg uses the same starting equity.
        cash = self.cash
        quantities = {}
        for key, value in planned.items():
            price = prices[key[1]]
            goal = value * scale
            p = self.positions.get(key)
            actual = p.qty * price / cash if p else 0.0
            band = self.rules[key[0]].band
            if (
                not force
                and scale == 1
                and actual * goal > 0
                and abs(goal - actual) <= band * abs(goal)
            ):
                continue
            quantities[key] = cash * goal / price
        if self.use_lots:
            for sleeve, instrument in list(quantities):
                if not (self.rules[sleeve].hedge and instrument.startswith("linear:")):
                    continue
                other = "spot:" + instrument.split(":")[1]
                a, b = (sleeve, instrument), (sleeve, other)
                if b not in quantities:
                    quantities.pop(a, None)
                    continue
                pa, pb = self.lot(instrument), self.lot(other)
                unit = Decimal(10) ** min(pa.as_tuple().exponent, pb.as_tuple().exponent)
                joined = unit * lcm(int(pa / unit), int(pb / unit))
                qty = self.quantize(min(abs(quantities[a]), abs(quantities[b])), joined)
                target = {a: -qty, b: qty}
                if qty and any(
                    k in self.positions
                    and not self.min_order(k[1], v - self.positions[k].qty, prices[k[1]])
                    or k not in self.positions
                    and not self.min_order(k[1], v, prices[k[1]])
                    for k, v in target.items()
                ):
                    quantities.pop(a, None)
                    quantities.pop(b, None)
                else:
                    quantities.update(target)
        for key, qty in quantities.items():
            self.trade(at, key, qty, prices[key[1]], "rebalance")

    def enforce_open_limits(self, at, prices):
        if not self.positions or self.cash <= 0:
            return
        gross, by_market = 0.0, {}
        for key, p in self.positions.items():
            nominal = abs(p.qty * self.marks[key])
            gross += nominal
            by_market[key[1]] = by_market.get(key[1], 0.0) + nominal
        spot_total = sum(v for k, v in by_market.items() if k.startswith("spot:"))
        exposure = gross / self.cash
        position = max(by_market.values()) / self.cash
        spot_share = spot_total / self.cash
        cap_ratios = [self.cap / exposure, 1 / spot_share if spot_share else 1.0]
        if self.position_cap is not None:
            cap_ratios.append(self.position_cap / position)
        scale = min(1.0, *cap_ratios)
        if scale < 1.0:
            scale *= 1.0 - min(0.01, (self.fee + self.slip) * exposure)
            for key, p in list(self.positions.items()):
                self.trade(at, key, p.qty * scale, prices.get(key[1], np.nan), "risk_trim")

    def martingale(self, at, sleeve, row, prices, weight):
        nominal = max(0.0, self.cash) * weight / len(row)
        for symbol, target in row.items():
            key = (sleeve, symbol)
            p = self.positions.get(key)
            state = self.series.setdefault(key, SeriesRisk())
            side = int(np.sign(target))
            price = prices.get(symbol, np.nan)
            if not np.isfinite(price):
                continue
            if state.paused and side != state.paused:
                state.level, state.realized, state.start, state.paused = 0, 0.0, 0.0, 0
            if p and np.sign(p.qty) != side:
                self.trade(at, key, 0, price, "ema_cross")
                p = None
            if side and not p and not state.paused and nominal > 0:
                if state.start and state.realized <= -0.35 * state.start:
                    state.paused = side
                    continue
                if not state.start:
                    state.start = nominal
                self.trade(at, key, side * nominal * BELLS[state.level] / price, price, "ema_cross")

    def stop_orders(self, at, prices, highs, lows):
        for key, p in list(self.positions.items()):
            rule = self.rules[key[0]]
            direction = int(np.sign(p.qty))
            price = prices.get(key[1], np.nan)
            if not np.isfinite(price):
                continue
            stop = None
            reason = None
            if rule.adverse is not None:
                stop = p.price * (1 - direction * rule.adverse)
                reason = "adverse_move"
            if rule.martingale:
                series = self.series[key]
                floor = -0.35 * series.start
                distance = (floor - series.realized - p.funding + p.fees) / (p.qty)
                stop = p.price + distance
                reason = "series_limit"
            if stop is None or stop <= 0:
                continue
            worst = lows.get(key[1], np.nan) if direction > 0 else highs.get(key[1], np.nan)
            if not np.isfinite(worst) or direction * (worst - stop) > 0:
                continue
            reference = min(stop, price) if direction > 0 else max(stop, price)
            if rule.martingale:
                self.series[key].paused = direction
            else:
                self.adverse[key] = direction
            self.trade(at, key, 0, reference, reason)

    def risk_scale(self, at):
        if self.adaptive is None:
            return 1.0
        dd = 1 - self.cash / self.peak
        throttle = 1 - 0.65 * float(np.clip((dd - 0.03) / 0.05, 0, 1))
        return throttle * self.adaptive.loc[at, "guard"] if at in self.adaptive.index else throttle

    def run(self, start, end):
        index = self.panel.decisions[(self.panel.decisions >= start) & (self.panel.decisions < end)]
        opens, highs, lows, closes = [
            values.loc[index].to_dict("records")
            for values in (self.panel.open, self.panel.high, self.panel.low, self.panel.close)
        ]
        rates = self.panel.pay.loc[index].to_dict("records")
        signals = {
            name: rule.target.loc[(rule.target.index >= start) & (rule.target.index < end)]
            for name, rule in self.rules.items()
        }
        for i, at in enumerate(index):
            before = len(self.orders)
            self.mark(opens[i])
            flows = rates[i]
            if self.funding_after is not None and at - pd.Timedelta(hours=4) < self.funding_after:
                flows = {
                    key: float(
                        rows.loc[(rows.index > self.funding_after) & (rows.index <= at)].sum()
                    )
                    for key, rows in self.panel.funding_events.items()
                }
            self.fund(flows)
            self.peak = max(self.peak, self.cash)
            if (
                self.brake is not None
                and self.cash < self.peak * (1 - self.brake)
                and not self.paused
            ):
                self.paused = True
                self.brake_hits += 1
            if self.paused or self.cash <= 0:
                for key in list(self.positions):
                    self.trade(at, key, 0, opens[i].get(key[1], np.nan), "portfolio_brake")
            else:
                due = set()
                for name, series in signals.items():
                    if at in series.index:
                        self.active[name] = series.loc[at].fillna(0).to_dict()
                        due.add(name)
                scale = self.risk_scale(at)
                if self.adaptive is not None:
                    weights = self.adaptive.loc[at] if at in self.adaptive.index else self.weights
                    if at.hour == 0 or scale < self.prior_scale - EPS:
                        due = set(self.active)
                else:
                    weights = self.weights
                self.prior_scale = scale
                goals = {}
                for name in signals:
                    if name not in due:
                        continue
                    ratio = weights[name] * scale
                    if self.rules[name].martingale:
                        self.martingale(at, name, self.active[name], opens[i], ratio)
                    else:
                        goals[name] = {k: v * ratio for k, v in self.active[name].items()}
                self.adjust(at, goals, opens[i], force=(scale < 1))
                self.enforce_open_limits(at, opens[i])
                self.stop_orders(at, opens[i], highs[i], lows[i])
            self.mark(closes[i])
            self.peak = max(self.peak, self.cash)
            weights = {}
            for key, p in self.positions.items():
                weights[key[1]] = weights.get(key[1], 0.0) + abs(p.qty * self.marks[key]) / max(
                    self.cash, EPS
                )
            self.maximum_gross = max(self.maximum_gross, sum(weights.values()))
            self.maximum_position = max(self.maximum_position, max(weights.values(), default=0))
            turnover = sum(abs(order["qty"]) * order["fill"] for order in self.orders[before:])
            self.history.append(
                (at + pd.Timedelta(hours=4), self.cash, turnover / max(self.cash, EPS))
            )
        return {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "history": self.history,
            "trades": self.trades,
            "orders": self.orders,
            "positions": {"/".join(k): asdict(p) for k, p in self.positions.items()},
            "net_funding": self.funding_net,
            "fees": self.fees,
            "slippage": self.slippage,
            "max_gross_marked": self.maximum_gross,
            "max_position_marked": self.maximum_position,
            "missing_quotes": self.skips,
            "brakes": self.brake_hits,
        }
