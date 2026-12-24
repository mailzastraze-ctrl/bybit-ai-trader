"""Replay frozen shadow positions and attribute their joint risk."""

import math
import runpy
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from statistics import mean

from collect import DAY, HOUR, stamp

from aitrader.research.control_lab import bars_from_rows, number

STAGE4 = Path(__file__).resolve().parents[1] / "stage4"
STRESS_RETURN = runpy.run_path(str(STAGE4 / "forward.py"))["stress_return"]
START_CAPITAL = 1000.0
SLIP = 0.0002


@dataclass
class PathResult:
    start: int
    step: int
    equity: list[float]
    exposure: list[float]
    closures: list[tuple[int, float]]
    max_daily_error_pp: float

    def hourly(self, start, end):
        if (start < self.start or (start - self.start) % self.step or (end - start) % HOUR
                or end > self.start + (len(self.equity) - 1) * self.step):
            raise ValueError("portfolio clock is outside the verified path")
        lo, hi = (start - self.start) // self.step, (end - self.start) // self.step
        every = HOUR // self.step
        scale = self.equity[lo]
        return ([x / scale for x in self.equity[lo:hi + 1:every]],
                [x / scale for x in self.exposure[lo:hi + 1:every]])


def funding_by_bar(raw, start, end, step):
    rates = {}
    previous = None
    seen = []
    for value, rate in raw:
        t = int(value)
        if previous is not None and not 0 < t - previous <= DAY:
            raise ValueError("funding chronology or coverage")
        previous = t
        seen.append(t)
        hour = t // step * step
        if start <= hour < end:
            rates[hour] = rates.get(hour, 0) + number(rate)
    if not seen or seen[0] > start or seen[-1] < end - DAY:
        raise ValueError("funding does not span the window")
    return rates


def priced_exit(trade, bars, step, end):
    """Signal/time is processed at bar open, intrabar exits are stamped at bar end."""
    t = trade["exit"]
    if t >= end or trade["reason"] == "end":
        return min(t, end)
    if trade["entry"] == t or trade["reason"] == "signal/time":
        return t + step
    raw = trade["exitPrice"]
    if trade["reason"] == "stop":
        raw /= 1 - trade["dir"] * SLIP
    # The engine records a gap execution at the open, also for a take profit or liquidation.
    if t in bars and math.isclose(raw, bars[t].open, rel_tol=1e-12):
        return t + step
    return t


def path(row, market, end, stress):
    start = stamp(row["frozen"])
    step = market["interval_minutes"] * 60_000
    expected_step = 15 * 60_000 if row["timeframe"] == "15m" else HOUR
    if (step != expected_step or stamp(row["through"]) != end or end <= start
            or (end - start) % step or row.get("error") or row.get("terminal")):
        raise ValueError(f"Unavailable shadow clock for {row['id']}")
    bars = bars_from_rows(market["candles"], step)
    if market["missing_ms"] or set(bars) != set(range(start, end, step)):
        raise ValueError(f"Missing market candles for {row['id']}")
    rates = funding_by_bar(market["funding"], start, end, step)
    closed = row["trade_history"]
    opened = row.get("open_position")
    if row["fwd"]["n"] != len(closed) or row["fwd"]["open"] != int(opened is not None):
        raise ValueError(f"Trade counts differ for {row['id']}")
    trades = closed + ([opened] if opened is not None else [])
    count = (end - start) // step + 1
    equity, exposure = [START_CAPITAL] * count, [0.0] * count
    base_cash = cash = START_CAPITAL
    closures = []
    last, previous = 0, start
    for trade in trades:
        en, ex = trade["entry"], trade["exit"]
        if (not previous <= en <= ex <= end or (en - start) % step or (ex - start) % step
                or trade["coin"] != row["pair"] or trade["dir"] not in (-1, 1)
                or trade["lev"] != 1 or min(trade["qty"], trade["entryPrice"], trade["exitPrice"]) <= 0):
            raise ValueError(f"Invalid frozen trade in {row['id']}")
        notional = trade["qty"] * trade["entryPrice"]
        if notional > base_cash * (1 + 1e-10):
            raise ValueError(f"Frozen trade exceeds 1× in {row['id']}")
        net = trade["gross"] - trade["entryFee"] - trade["exitFee"] + trade["funding"]
        if not math.isclose(net, trade["pnl"], abs_tol=1e-8):
            raise ValueError(f"Frozen P&L does not reconcile in {row['id']}")
        base_exit = priced_exit(trade, bars, step, end)
        start_i, stop_i = (en - start) // step, (base_exit - start) // step
        if start_i + 1 < last:
            raise ValueError(f"Overlapping shadow path in {row['id']}")
        equity[last:start_i + 1] = [cash] * (start_i + 1 - last)
        quantity = trade["qty"] * cash / base_cash
        entry = trade["entryPrice"]
        side = trade["dir"]
        fee = trade["entryFee"] * cash / base_cash
        extra_open = 0.0
        if stress is not None:
            extra_open = (stress["slippage_multiplier"] - 1) * SLIP * entry / (1 + side * SLIP)
            fee *= stress["fee_multiplier"]
        fund = 0.0
        for i in range(start_i + 1, stop_i):
            bar_time = start + (i - 1) * step
            bar = bars[bar_time]
            if bar_time > en:
                fund -= side * quantity * bar.open * rates.get(bar_time, 0)
            paid = fund
            if stress is not None:
                paid += (stress["paid_funding_multiplier"] - 1) * min(0, paid)
            equity[i] = cash + side * quantity * (bar.close - entry) - quantity * extra_open - fee + paid
            exposure[i] = side * quantity * bar.close
        pnl = net * cash / base_cash if stress is None else STRESS_RETURN(trade, stress) * notional * cash / base_cash
        base_cash += net
        cash += pnl
        equity[stop_i] = cash
        last, previous = stop_i, ex
        if trade["reason"] != "end":
            closures.append((ex, pnl))
    equity[last:] = [cash] * (count - last)
    error_pp = max(abs(100 * (equity[(t - start) // step] / START_CAPITAL - 1) - value)
                   for t, value in row["equity_curve"]) if stress is None else 0.0
    if stress is None and abs(100 * (equity[-1] / START_CAPITAL - 1) - row["fwd"]["ret"]) > 0.005001:
        raise ValueError(f"Final published result diverges for {row['id']}")
    if not all(math.isfinite(x) and x > 0 for x in equity):
        raise ValueError(f"Invalid equity for {row['id']}")
    return PathResult(start, step, equity, exposure, closures, error_pp)


def metrics(equity, start):
    peak, peak_i, dd, high, low = equity[0], 0, 0.0, 0, 0
    for i, e in enumerate(equity):
        if e > peak:
            peak, peak_i = e, i
        current = 1 - e / peak
        if current > dd:
            dd, high, low = current, peak_i, i
    daily = equity[::24]
    logs = [math.log(b / a) for a, b in zip(daily, daily[1:], strict=False)]
    return {
        "net": equity[-1] / equity[0] - 1, "max_drawdown": dd,
        "mean_daily_log": mean(logs) if logs else None, "days": len(logs),
        "peak_ms": start + high * HOUR, "trough_ms": start + low * HOUR,
    }


def combine(equity, weights, start):
    result = [math.fsum(equity[k][i] * weight for k, weight in weights.items()) + (1 - math.fsum(weights.values()))
              for i in range(len(next(iter(equity.values()))))]
    return result, metrics(result, start)


def equal(keys):
    return {k: 1 / len(keys) for k in keys}


def deltas(reference, alternative):
    return {k: alternative[k] - reference[k] if reference[k] is not None and alternative[k] is not None else None
            for k in ("net", "mean_daily_log", "max_drawdown")}


def audit_book(paths, start, end):
    keys = sorted(paths)
    eq, exp = {}, {}
    for key, history in paths.items():
        eq[key], exp[key] = history.hourly(start, end)
    portfolio, base = combine(eq, equal(keys), start)
    hi, lo = ((base[k] - start) // HOUR for k in ("peak_ms", "trough_ms"))
    attribution = {k: (eq[k][lo] - eq[k][hi]) / len(keys) / portfolio[hi] for k in keys}
    if not math.isclose(math.fsum(attribution.values()), -base["max_drawdown"], abs_tol=1e-12):
        raise ValueError("portfolio drawdown does not reconcile")
    base["drawdown_contributions"] = attribution
    base["closings"] = sum(start <= t <= end for h in paths.values() for t, _ in h.closures)
    base["same_side_hours"] = sum(sum(x > 0 for x in bars) >= 2 or sum(x < 0 for x in bars) >= 2
                                  for bars in zip(*exp.values(), strict=True))
    base["peak_gross"] = max(math.fsum(abs(x) for x in bars) / e
                             for bars, e in zip(zip(*exp.values(), strict=True), portfolio, strict=True)) / len(keys)
    solo = {k: metrics(eq[k], start) for k in keys}
    singles = {}
    for key in keys:
        retained = [k for k in keys if k != key]
        _, reallocated = combine(eq, equal(retained), start)
        _, cash = combine(eq, {k: 1 / len(keys) for k in retained}, start)
        singles[key] = {"alone": solo[key], "rest_equal": reallocated, "rest_cash": cash,
                        "delta_equal": deltas(base, reallocated), "delta_cash": deltas(base, cash)}
    pairs = {}
    for a, b in combinations(keys, 2):
        retained = [k for k in keys if k not in (a, b)]
        _, reallocated = combine(eq, equal(retained), start)
        _, joint = combine(eq, {a: 0.5, b: 0.5}, start)
        times = [(x, y) for x, y in zip(exp[a], exp[b], strict=True) if x and y]
        pairs[f"{a}+{b}"] = {"rest_equal": reallocated, "joint": joint, "delta_equal": deltas(base, reallocated),
                             "same_side_hours": sum(x * y > 0 for x, y in times),
                             "opposite_side_hours": sum(x * y < 0 for x, y in times)}
    return {"start": start, "end": end, "base": base, "cash": metrics([1.0] * len(portfolio), start),
            "singles": singles, "pairs": pairs, "equity_hourly": portfolio}
