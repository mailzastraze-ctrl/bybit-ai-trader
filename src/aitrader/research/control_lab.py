"""Fixed spot controls and historical spot/short funding attribution.

Research only. The functions take public market data and return independent simulations.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

HOUR = 3_600_000
DAY = 24 * HOUR
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "MNTUSDT")
DAYS = 360
WARMUP = 31
SPOT_FEE = 0.001
PERP_FEE = 0.00055
SLIP = 0.0005
CONTROLS = ("hold", "momentum", "reversion")


class DataUnavailable(ValueError):
    """Missing, stale or inconsistent public market data."""

    def __init__(self, message: str, code: str = "incomplete"):
        super().__init__(message)
        self.code = code


def number(raw: object) -> float:
    try:
        result = float(raw)
    except (TypeError, ValueError, OverflowError) as error:
        raise DataUnavailable("invalid number") from error
    if not math.isfinite(result):
        raise DataUnavailable("non-finite number")
    return result


def positive(raw: object) -> float:
    result = number(raw)
    if result <= 0:
        raise DataUnavailable("non-positive price or quantity")
    return result


@dataclass(frozen=True)
class Bar:
    open: float
    close: float
    high: float | None = None


def bars_from_rows(rows: list, step: int) -> dict[int, Bar]:
    bars = {}
    for row in rows:
        if not isinstance(row, list) or len(row) < 5:
            raise DataUnavailable("malformed kline")
        try:
            stamp = int(row[0])
        except (TypeError, ValueError, OverflowError) as error:
            raise DataUnavailable("invalid kline timestamp") from error
        if stamp <= 0 or stamp % step or stamp in bars:
            raise DataUnavailable("invalid or duplicate kline timestamp")
        opening, high, low, closing = (positive(raw) for raw in row[1:5])
        if not low <= min(opening, closing) <= max(opening, closing) <= high:
            raise DataUnavailable("inconsistent OHLC prices")
        bars[stamp] = Bar(opening, closing, high)
    return bars


def control_signals(bars: list[Bar]) -> dict[str, list[bool]]:
    """Exposure at each day's open. A signal reads only earlier closes."""
    close = [bar.close for bar in bars]
    positions = {rule: [] for rule in CONTROLS}
    revert = False
    for i in range(len(bars)):
        if i >= 20:
            mean = sum(close[i - 20:i]) / 20
            if close[i - 1] < mean * 0.95:
                revert = True
            elif close[i - 1] >= mean:
                revert = False
        positions["hold"].append(True)
        positions["momentum"].append(i >= WARMUP and close[i - 1] > close[i - WARMUP])
        positions["reversion"].append(revert)
    return positions


def run_spot(
    bars: list[Bar], signals: list[bool], start: int, end: int, multiplier: int,
    *, curve: bool = False,
) -> dict:
    """Start with cash, fill at the open, and liquidate at the common end open."""
    cost = (SPOT_FEE + SLIP) * multiplier
    cash, units, entry = 1.0, 0.0, 0.0
    peak, drawdown = 1.0, 0.0
    trade_pnl, path = [], []
    days_in = 0
    for i in range(start, end + 1):
        price = bars[i].open
        want = i < end and signals[i]
        if want and not units:
            entry = cash
            units, cash = cash / (price * (1 + cost)), 0.0
        elif not want and units:
            cash, units = units * price * (1 - cost), 0.0
            trade_pnl.append(cash - entry)
        days_in += int(want)
        # Mark at each daily close, net of a hypothetical exit cost.
        equity = cash + units * bars[i].close * (1 - cost)
        peak = max(peak, equity)
        drawdown = max(drawdown, 1 - equity / peak)
        if curve and ((i - start + 1) % 7 == 0 or i == end):
            path.append({"day": min(end - start, i - start + 1), "return": equity - 1})
    profit = sum(x for x in trade_pnl if x > 0)
    loss = -sum(x for x in trade_pnl if x < 0)
    return {
        "return": cash - 1, "drawdown": drawdown, "closed_trades": len(trade_pnl),
        "profit_factor": profit / loss if loss else None, "exposure": days_in / (end - start),
        "curve": path,
    }


def benchmarks(bars: dict[int, Bar], end_ms: int) -> dict:
    stamps = list(range(end_ms - (DAYS + WARMUP) * DAY, end_ms + 1, DAY))
    missing = sum(stamp not in bars for stamp in stamps)
    if missing:
        raise DataUnavailable(f"incomplete spot history ({missing} daily bars missing)")
    daily = [bars[stamp] for stamp in stamps]
    positions = control_signals(daily)
    rows = {}
    for rule, signals in positions.items():
        full = run_spot(daily, signals, WARMUP, len(daily) - 1, 1, curve=True)
        stress = run_spot(daily, signals, WARMUP, len(daily) - 1, 2)
        blocks = [
            run_spot(daily, signals, WARMUP + i, WARMUP + i + 90, 1)
            for i in range(0, DAYS, 90)
        ]
        rows[rule] = {**full, "stress_return": stress["return"], "blocks": blocks}
    return {
        "start_ms": end_ms - DAYS * DAY, "end_ms": end_ms,
        "fee": SPOT_FEE, "slippage": SLIP, "rules": rows,
    }


def _quote(row: dict) -> tuple[float, float, float]:
    bid, ask = positive(row.get("bid1Price")), positive(row.get("ask1Price"))
    if bid > ask:
        raise DataUnavailable("crossed quotes")
    size = min(positive(row.get("bid1Size")), positive(row.get("ask1Size")))
    return bid, ask, size


def funding_snapshot(spot: dict, perp: dict, snapshot_ms: int) -> dict:
    """Round-trip at current best prices, plus a conditional short-side funding payment."""
    sb, sa, ss = _quote(spot)
    pb, pa, ps = _quote(perp)
    try:
        next_ms = int(perp["nextFundingTime"])
        interval = int(perp["fundingIntervalHour"])
        delivery = int(perp["deliveryTime"])
    except (KeyError, TypeError, ValueError) as error:
        raise DataUnavailable("missing funding schedule") from error
    if delivery or not 1 <= interval <= 24 or not 0 < next_ms - snapshot_ms <= interval * HOUR:
        raise DataUnavailable("invalid funding schedule")
    rate = number(perp.get("fundingRate"))
    mark = positive(perp.get("markPrice"))
    capital = sa + pb  # buy spot and fully collateralize an equal-base-quantity short
    spread = (sa - sb) + (pa - pb)
    fees = (sa + sb) * SPOT_FEE + (pa + pb) * PERP_FEE
    extra = (sa + sb + pa + pb) * SLIP
    friction = spread + fees + extra
    receipt = mark * rate
    return {
        "rate": rate, "interval_hours": interval, "next_ms": next_ms,
        "basis": (pb + pa) / (sb + sa) - 1,
        "max_capital": min(ss, ps) * capital,
        "cost": friction / capital, "spread": spread / capital, "fees": fees / capital,
        "slippage": extra / capital, "one_payment_net": (receipt - friction) / capital,
        "payments_to_break_even": math.ceil(friction / receipt) if receipt > 0 else None,
    }


def replay_hedge(
    spot: dict[int, Bar], perp: dict[int, Bar], mark: dict[int, Bar],
    rates: dict[int, float], start: int, end: int,
) -> dict:
    """Equal base quantity, 1x collateral, both period opens, realized funding rates.

    The mark is approximated by the close of the hour preceding each settlement.
    Boundary payments are excluded because the simulated entry/exit uses that instant.
    """
    if start % HOUR or end % HOUR or end <= start:
        raise DataUnavailable("invalid hedge time window")
    stamps = sorted(t for t in rates if start < t < end)
    timeline = [start, *stamps, end]
    if (not stamps or any(t % HOUR for t in stamps)
            or any(b - a > 12 * HOUR for a, b in zip(timeline, timeline[1:], strict=False))):
        raise DataUnavailable("funding gap exceeds 12 hours")
    expected = range(start, end, HOUR)
    missing = sum(t not in mark for t in expected)
    if missing:
        raise DataUnavailable(f"incomplete hourly mark history ({missing} missing)", "mark_gap")
    try:
        so, sc = spot[start].open, spot[end].open
        po, pc = perp[start].open, perp[end].open
        funding = sum(mark[t - HOUR].close * number(rates[t]) for t in stamps)
    except KeyError as error:
        raise DataUnavailable("missing settlement mark or boundary price") from error
    maximum_mark = max(mark[t].high if mark[t].high is not None else max(mark[t].open, mark[t].close)
                       for t in expected)
    # A fully collateralized short loses its initial collateral by 2× the executed entry.
    # This is an upper bound on liquidation, not the venue's trigger (maintenance moves it closer).
    if maximum_mark >= 2 * po * (1 - 2 * SLIP):
        raise DataUnavailable("short can exhaust 1x collateral on the observed mark path", "margin_exhausted")
    basis = (sc - so) + (po - pc)
    fees = (so + sc) * SPOT_FEE + (po + pc) * PERP_FEE
    slippage = (so + sc + po + pc) * SLIP
    capital = so + po
    return {
        "start_ms": start, "end_ms": end, "payments": len(stamps), "mark_hours": len(expected),
        "max_mark_rise": maximum_mark / po - 1,
        "positive_payments": sum(rates[t] > 0 for t in stamps),
        "funding": funding / capital, "basis": basis / capital,
        "fees": fees / capital, "slippage": slippage / capital,
        "return": (funding + basis - fees - slippage) / capital,
        "stress_return": (funding + basis - 2 * (fees + slippage)) / capital,
    }
