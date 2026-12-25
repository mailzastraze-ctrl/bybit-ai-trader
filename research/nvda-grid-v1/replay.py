"""Causal one-minute OHLC execution for the registered NVDAUSDT baskets."""

import math
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime

from collect import MINUTE, SOURCES, calendar


@dataclass(frozen=True)
class Bar:
    t: int
    open: float
    high: float
    low: float
    close: float
    volume: float = 0


@dataclass(frozen=True)
class Feature:
    low: float
    close: float
    reclaim: bool
    move: float | None
    atr: float | None


@dataclass(frozen=True)
class Session:
    date: str
    start: int
    end: int
    bars: tuple
    marks: tuple
    features: dict
    sector: dict
    funding: dict


def panel(payload, protocol):
    funding = {int(stamp): float(rate) for stamp, rate in payload["funding"]}
    supplied = payload["sessions"]
    atr_history = deque(maxlen=14)
    sessions, excluded = [], {}
    funding_hours = {f"{hour:02d}:00" for hour in protocol["inputs"]["scheduled_funding_hours_utc"]}
    sparse_sector = protocol["calendar"].get("allow_sparse_sector", False)
    atr_resets = set(protocol["calendar"].get("atr_reset_dates", ()))
    for day, start, end in calendar(protocol):
        if day in atr_resets:
            atr_history.clear()
        row = supplied.get(day, {})
        problems = []
        if row.get("open_ms") != start or row.get("close_ms") != end:
            problems.append("session_bounds")
        for name, (_, _, interval) in SOURCES.items():
            stamps = [r[0] for r in row.get(name, [])]
            expected = range(start, end, interval * MINUTE)
            if name == "sector" and sparse_sector:
                if stamps != sorted(set(stamps)) or any(t not in expected for t in stamps):
                    problems.append(name)
            elif stamps != list(expected):
                problems.append(name)
        if problems:
            excluded[day] = problems
            continue
        expected_funding = {
            stamp for stamp in (range(start, end, MINUTE) if funding_hours else ())
            if datetime.fromtimestamp(stamp / 1000, UTC).strftime("%H:%M")
            in funding_hours
        }
        if not expected_funding.issubset(funding):
            excluded[day] = ["funding"]
            continue

        bars = tuple(Bar(r[0], *map(float, r[1:6])) for r in row["trade"])
        marks = bars if row["trade"] is row["mark"] else tuple(Bar(r[0], *map(float, r[1:5])) for r in row["mark"])
        sector_prices = {(r[0] - start) // (5 * MINUTE): float(r[4]) for r in row["sector"]}
        prior_high, prior_close = math.inf, None
        closes, features, sector = [], {}, {}
        for index in range(len(bars) // 5):
            block = bars[index * 5:index * 5 + 5]
            hi, lo, close = max(b.high for b in block), min(b.low for b in block), block[-1].close
            tr = hi - lo if prior_close is None else max(hi - lo, abs(hi - prior_close), abs(lo - prior_close))
            atr_history.append(tr)
            t = block[-1].t + MINUTE
            move = close / closes[index - 6] - 1 if index >= 6 else None
            atr = sum(atr_history) / 14 if len(atr_history) == 14 else None
            features[t] = Feature(lo, close, close > prior_high, move, atr)
            if index >= 6 and index in sector_prices and index - 6 in sector_prices:
                sector[t - start] = sector_prices[index] / sector_prices[index - 6] - 1
            closes.append(close)
            prior_high, prior_close = hi, close
        if day in protocol["calendar"]["exclude_after_earnings"]:
            excluded[day] = ["registered_earnings"]
            continue
        in_session = {bar.t: funding[bar.t] for bar in bars if bar.t in funding}
        sessions.append(Session(day, start, end, bars, marks, features, sector, in_session))
    return sessions, excluded


@dataclass(frozen=True)
class Cost:
    taker: float
    maker: float
    slip: float
    penetration: float

    @classmethod
    def for_mode(cls, config, tick, stress):
        fee = config["stress_fee_multiple"] if stress else 1
        slip = config["stress_slippage_multiple"] if stress else 1
        ticks = config["stress_penetration_ticks"] if stress else config["passive_penetration_ticks"]
        return cls(config["taker_fee"] * fee, config["maker_fee"] * fee, config["market_slippage"] * slip, ticks * tick)


@dataclass(frozen=True)
class Fill:
    t: int
    quantity: float
    price: float
    reference: float
    fee: float
    role: str


@dataclass
class Basket:
    start: int
    equity: float
    anchor: float
    step: float
    stop: float
    target: float
    plan: tuple
    entries: list = field(default_factory=list)
    funding: float = 0
    funded: int = 0
    pending_until: int | None = None
    boosted: bool = False

    @property
    def quantity(self):
        return sum(fill.quantity for fill in self.entries)

    def value(self, mark):
        return self.equity + self.funding + sum(
            fill.quantity * (mark - fill.price) - fill.fee for fill in self.entries
        )

    def daily_floor_price(self, floor, fee):
        quantity = self.quantity
        return (floor - self.value(0)) / (quantity * (1 - fee))


@dataclass
class Result:
    start: float
    end: float
    points: list
    trades: list

    def log_return(self):
        return math.log(max(self.end / self.start, 1e-9))


def quantize(value, tick, up=False):
    units = value / tick
    integer = math.ceil(units - 1e-9) if up else math.floor(units + 1e-9)
    return round(integer * tick, 8)


def initial_basket(bar, equity, floor, atr, protocol, variant, multiplier, cost):
    inputs, risk, execution = (protocol[key] for key in ("inputs", "risk", "execution"))
    tick = inputs["price_tick"]
    anchor = quantize(bar.open * (1 + cost.slip), tick, up=True)
    step = max(0.006 * anchor, atr) * multiplier
    stop = quantize(anchor - risk["stop_steps"] * step, tick)
    target = quantize(anchor + risk["take_steps"] * step, tick, up=True)
    weights = protocol["variants"][variant]["weights"]
    levels = [quantize(anchor - index * step, tick) for index in range(len(weights))]
    if stop <= 0 or len(set(levels)) != len(levels):
        return None
    shares = [weight / sum(weights) for weight in weights]
    all_in_cost = 2 * (execution["taker_fee"] + execution["market_slippage"])
    stop_fraction = sum(share * ((level - stop) / level + all_in_cost) for share, level in zip(shares, levels, strict=True))
    budget = min(equity * risk["cycle_planned_loss_fraction"], equity - floor)
    nominal = min(equity * risk["max_gross_exposure"], budget / stop_fraction)
    plan = tuple((level, quantize(nominal * share / level, inputs["quantity_tick"]))
                 for level, share in zip(levels, shares, strict=True))
    if plan[0][1] * anchor < inputs["min_notional"]:
        return None
    basket = Basket(bar.t, equity, anchor, step, stop, target, plan)
    buy(basket, bar.t, anchor, plan[0][1], bar.open, cost.taker, "first")
    return basket


def buy(basket, stamp, price, quantity, reference, fee, role):
    basket.entries.append(Fill(stamp, quantity, price, reference, quantity * price * fee, role))


def sell(basket, stamp, reference, reason, cost, tick):
    price = max(tick, quantize(reference * (1 - cost.slip), tick))
    proceeds = basket.quantity * price
    gross = proceeds - sum(fill.quantity * fill.price for fill in basket.entries)
    fees = basket.quantity * price * cost.taker + sum(fill.fee for fill in basket.entries)
    slip = basket.quantity * (reference - price) + sum(fill.quantity * (fill.price - fill.reference) for fill in basket.entries)
    net = gross + basket.funding - fees
    return {
        "entry_ms": basket.start, "exit_ms": stamp, "entry_equity": basket.equity,
        "entries": [vars(fill) for fill in basket.entries], "exit_price": price, "exit_reference": reference,
        "quantity": basket.quantity, "exit_reason": reason, "price_pnl_after_slippage": gross,
        "slippage_in_price_pnl": slip, "fees": fees, "funding": basket.funding, "funded": basket.funded,
        "net": net,
    }


def entry_signals(session, rules, sectors):
    ready = set()
    staged = rules.get("entry_mode") == "staged"
    wait = rules.get("confirmation_wait_bars", 0) * 5 * MINUTE
    armed = None
    previous = False
    for stamp, feature in sorted(session.features.items()):
        sector = sectors.get(stamp - session.start)
        sector_ok = sector is not None and sector >= rules["sector_30m_return_at_least"]
        falling = sector_ok and feature.move is not None and feature.move <= rules["nvda_30m_return_at_most"]
        if staged:
            if armed is not None and stamp > armed + wait:
                armed = None
            if armed is not None and stamp > armed and sector_ok and feature.reclaim and feature.atr is not None:
                ready.add(stamp)
                armed = None
            elif falling and not previous:
                armed = stamp
        elif falling and feature.reclaim and feature.atr is not None:
            ready.add(stamp)
        previous = falling
    return ready


def strategy(session, equity, protocol, variant, multiplier, cost, maintenance_rate, sector_override=None):
    risk, rules, inputs = (protocol[key] for key in ("risk", "signal", "inputs"))
    start, points, trades = equity, [equity], []
    floor = start * (1 - risk["session_loss_fraction"])
    cutoff = session.end - risk["flatten_minutes_before_market_close"] * MINUTE
    allowed_from = session.start + rules["first_minutes_skip"] * MINUTE
    allowed_until = session.end - rules["last_minutes_for_entry"] * MINUTE
    tick = inputs["price_tick"]
    variant_rule = protocol["variants"][variant]
    pure_martingale = variant == "bounded_martingale"
    sectors = session.sector if sector_override is None else sector_override
    signals = entry_signals(session, rules, sectors)
    if not signals:
        return Result(start, equity, points, trades)
    basket = None
    stopped = False
    last_mark = None

    def exit_basket(stamp, reference, reason):
        nonlocal basket, equity, stopped
        row = sell(basket, stamp, reference, reason, cost, tick)
        equity = max(0, equity + row["net"])
        points.append(equity)
        trades.append(row)
        basket = None
        stopped = stopped or equity <= floor or reason in ("day_stop", "margin")

    for bar, mark in zip(session.bars, session.marks, strict=True):
        t = bar.t
        feature = session.features.get(t)
        sector = sectors.get(t - session.start) if feature else None
        if basket is not None:
            if t in session.funding and last_mark is not None:
                basket.funding -= basket.quantity * last_mark * session.funding[t]
                basket.funded += 1
        last_mark = mark.close

        if basket is not None:
            daily_price = basket.daily_floor_price(floor, cost.taker)
            stop = max(basket.stop, daily_price)
            sector_exit = sector is not None and sector <= rules["sector_exit_30m_at_most"]
            timed = t >= cutoff or t - basket.start >= risk["max_holding_minutes"] * MINUTE
            if mark.open <= stop or sector_exit or timed:
                reason = ("day_stop" if daily_price >= basket.stop else "stop") if mark.open <= stop else (
                    "sector" if sector_exit else "time"
                )
                exit_basket(t, bar.open, reason)
                continue
            if bar.open >= basket.target:
                exit_basket(t, bar.open, "target")
                continue

        if basket is None:
            if stopped or not allowed_from <= t < allowed_until or t not in signals:
                continue
            basket = initial_basket(bar, equity, floor, feature.atr, protocol, variant, multiplier, cost)
            if basket is None:
                continue

        if (variant_rule["boost"] and not basket.boosted and feature is not None and sector is not None
                and sector >= risk["boost_sector_min"] and feature.close >= basket.anchor + risk["boost_activate_steps"] * basket.step):
            price = quantize(bar.open * (1 + cost.slip), tick, up=True)
            cap = basket.anchor + risk["boost_limit_steps"] * basket.step
            if basket.anchor < min(bar.open, mark.open) and price <= cap:
                budget = min(basket.equity * risk["boost_size_fraction"],
                             max(0, risk["max_gross_exposure"] * basket.value(mark.open) - basket.quantity * price))
                quantity = quantize(budget / price, inputs["quantity_tick"])
                if quantity * price >= inputs["min_notional"]:
                    basket.stop = max(basket.stop, basket.anchor)
                    basket.target = quantize(basket.anchor + risk["boost_target_steps"] * basket.step, tick, up=True)
                    basket.pending_until = None
                    basket.boosted = True
                    buy(basket, t, price, quantity, bar.open, cost.taker, "boost")

        # A previously rested limit and a stop in the same minute are ordered against the basket.
        # A passive fill cannot earn a take profit in that minute without recorded event ordering.
        added = False
        index = len(basket.entries)
        if not basket.boosted and 0 < index < len(basket.plan) and t > basket.start:
            level, quantity = basket.plan[index]
            reclaim = feature is not None and sector is not None and (
                sector >= rules["sector_30m_return_at_least"] and feature.low <= level < feature.close and bar.open > level
            )
            if reclaim:
                basket.pending_until = t + 5 * MINUTE
            resting = pure_martingale or (basket.pending_until is not None and t < basket.pending_until)
            if resting and quantity * level >= inputs["min_notional"] and bar.volume > 0 and bar.low <= level - cost.penetration + 1e-9:
                buy(basket, t, level, quantity, level, cost.maker, "add")
                basket.pending_until = None
                added = True

        daily_price = basket.daily_floor_price(floor, cost.taker)
        stop = max(basket.stop, daily_price)
        margin = basket.value(mark.low) <= basket.quantity * mark.low * maintenance_rate
        if margin or mark.low <= stop:
            reason = "margin" if margin else "day_stop" if daily_price >= basket.stop else "stop"
            exit_basket(t, min(bar.open, bar.low if margin else stop), reason)
        elif not added and bar.high >= basket.target:
            points.append(basket.value(mark.low))
            exit_basket(t, max(bar.open, basket.target), "target")
        else:
            points.extend((basket.value(mark.low), basket.value(mark.close)))
    if basket is not None:
        raise ValueError(f"{session.date}: position still open after session")
    return Result(start, equity, points, trades)


def passive_long(session, equity, protocol, cost, maintenance_rate):
    """Daily fixed-quantity directional comparator, with the same intraday data."""
    inputs, risk = protocol["inputs"], protocol["risk"]
    tick = inputs["price_tick"]
    first = protocol["signal"]["first_minutes_skip"]
    last = len(session.bars) - risk["flatten_minutes_before_market_close"]
    bar = session.bars[first]
    anchor = quantize(bar.open * (1 + cost.slip), tick, up=True)
    quantity = quantize(equity / ((1 / 3 + cost.taker) * anchor), inputs["quantity_tick"])
    basket = Basket(bar.t, equity, anchor, 0, 0, 0, ())
    buy(basket, bar.t, anchor, quantity, bar.open, cost.taker, "first")
    points = [equity]
    prev = session.marks[first - 1].close
    for index in range(first, last + 1):
        bar, mark = session.bars[index], session.marks[index]
        if index > first and bar.t in session.funding:
            basket.funding -= quantity * prev * session.funding[bar.t]
            basket.funded += 1
        prev = mark.close
        margin_price = -basket.value(0) / (quantity * (1 - maintenance_rate))
        if index == last or mark.low <= margin_price:
            margin = index < last
            row = sell(basket, bar.t, min(bar.open, margin_price) if margin else bar.open,
                       "margin" if margin else "session_close", cost, tick)
            end = max(0, equity + row["net"])
            return Result(equity, end, [*points, end], [row])
        points.extend((basket.value(mark.low), basket.value(mark.close)))
    raise ValueError(f"{session.date}: missing benchmark session exit")
