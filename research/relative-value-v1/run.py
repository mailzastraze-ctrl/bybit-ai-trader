"""Replay the frozen two-leg Bybit hypotheses and write the complete trade ledger."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SNAPSHOT = HERE.parent / "structural-v1" / "bybit"
HOUR = 3_600_000
DAY = 24 * HOUR
FIRST = "2022-10-01"
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
WINDOWS = (
    ("early", "2023-01-01", "2025-05-25"),
    ("late", "2025-06-01", "2026-12-01"),
)
FEES = {"base": (0.00055, 0.0002), "stress": (0.00110, 0.0006)}
STARTING_CAPITAL = 1_000.0


def stamp(date: str) -> int:
    return int(datetime.fromisoformat(date).replace(tzinfo=timezone.utc).timestamp() * 1_000)


def iso(stamp_ms: int) -> str:
    return datetime.fromtimestamp(stamp_ms / 1_000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rows(snapshot: Path, artifact: dict) -> list:
    compressed = (snapshot / "snapshot" / artifact["file"]).read_bytes()
    payload = gzip.decompress(compressed)
    if (hashlib.sha256(compressed).hexdigest() != artifact["sha256"]
            or hashlib.sha256(payload).hexdigest() != artifact["json_sha256"]):
        raise ValueError(f"Snapshot hash mismatch in {artifact['file']}")
    data = json.loads(payload)
    if len(data) != artifact["rows"]:
        raise ValueError(f"Snapshot row count mismatch in {artifact['file']}")
    return data


@dataclass
class Market:
    trade_open: np.ndarray
    trade_close: np.ndarray
    mark_open: np.ndarray
    mark_close: np.ndarray
    funding_open: np.ndarray
    funding_later: np.ndarray


def load_market(snapshot: Path, feeds: dict, hours: range) -> Market:
    candles = {}
    for kind in ("trade", "mark"):
        data = [row for row in rows(snapshot, feeds[kind]) if row[0] in hours]
        if [row[0] for row in data] != list(hours):
            raise ValueError(f"Missing or misordered hours in {feeds[kind]['file']}")
        candles[kind] = np.asarray([(row[1], row[4]) for row in data], dtype=float).T

    payments = {}
    for time, rate in rows(snapshot, feeds["funding"]):
        hour = time - time % HOUR
        if hour in hours:
            if time in payments:
                raise ValueError(f"Duplicate settlement in {feeds['funding']['file']}")
            payments[time] = float(rate)
    expected = range(hours.start, hours.stop, 8 * HOUR)
    if any(time not in payments for time in expected):
        raise ValueError(f"Missing scheduled settlements in {feeds['funding']['file']}")
    funding_open = np.zeros(len(hours))
    funding_later = np.zeros(len(hours))
    for time, rate in payments.items():
        hour, minute_offset = divmod(time - hours.start, HOUR)
        (funding_later if minute_offset else funding_open)[hour] += rate
    return Market(*candles["trade"], *candles["mark"], funding_open, funding_later)


@dataclass
class Position:
    hour: int
    direction: int
    beta: float
    center: float
    scale: float
    start_z: float
    price: np.ndarray
    qty: np.ndarray
    capital_at_entry: float
    fee: float
    slip: float
    funding: np.ndarray


def formation(daily_log: np.ndarray, day: int) -> tuple[float, float, float, float] | None:
    returns = np.diff(daily_log[day - 61:day], axis=0)
    cov = np.cov(returns, rowvar=False, ddof=1)
    if cov[1, 1] <= 0:
        return None
    beta = float(cov[0, 1] / cov[1, 1])
    if beta <= 0:
        return None
    prior = daily_log[day - 30:day]
    spread = prior[:, 0] - beta * prior[:, 1]
    center, scale = float(spread.mean()), float(spread.std(ddof=1))
    if scale <= 0:
        return None
    a, b = daily_log[day]
    return beta, center, scale, float((a - beta * b - center) / scale)


def execution(qty: np.ndarray, price: np.ndarray, fee_rate: float, slip_rate: float) -> tuple[float, float]:
    traded = qty * price
    slip = float(slip_rate * np.abs(traded).sum())
    fee = float(fee_rate * np.abs(traded * (1 + np.sign(qty) * slip_rate)).sum())
    return fee, slip


def replay(a: Market, b: Market, start: int, end: int, mirror: int, costs: tuple,
           first: int) -> tuple[np.ndarray, list[dict], np.ndarray]:
    market = Market(*(np.column_stack((getattr(a, name), getattr(b, name))) for name in Market.__annotations__))
    daily_log = np.log(market.trade_close[23::24])
    fee_rate, slip_rate = costs
    capital = STARTING_CAPITAL
    equity = np.empty(2 * (end - start) + 2)
    equity[0] = capital
    active = np.zeros(end - start, dtype=bool)
    trades = []
    pos = None

    def pay_funding(rate: np.ndarray, previous_mark: np.ndarray) -> None:
        nonlocal capital
        flow = -pos.qty * previous_mark * rate
        pos.funding += flow
        capital += float(flow.sum())

    def close(hour: int, price: np.ndarray, reason: str, exit_z: float, offset: int = 0) -> None:
        nonlocal pos, capital
        pnl = pos.qty * (price - pos.price)
        fee, slip = execution(-pos.qty, price, fee_rate, slip_rate)
        capital += float(pnl.sum()) - fee - slip
        trades.append({
            "entry_utc": iso(first + pos.hour * HOUR),
            "exit_utc": iso(first + hour * HOUR + offset),
            "exit_reason": reason,
            "side_a": "long" if pos.qty[0] > 0 else "short",
            "beta": pos.beta, "entry_z": pos.start_z, "exit_z": exit_z,
            "entry_reference_a": float(pos.price[0]), "entry_reference_b": float(pos.price[1]),
            "exit_reference_a": float(price[0]), "exit_reference_b": float(price[1]),
            "qty_a": float(pos.qty[0]), "qty_b": float(pos.qty[1]),
            "price_a": float(pnl[0]), "price_b": float(pnl[1]),
            "funding_a": float(pos.funding[0]), "funding_b": float(pos.funding[1]),
            "fees": pos.fee + fee, "slippage": pos.slip + slip, "net": capital - pos.capital_at_entry,
        })
        pos = None

    for hour in range(start, end):
        index = hour - start
        if pos is not None:
            pay_funding(market.funding_open[hour], market.mark_close[hour - 1])
        if hour % 24 == 0:
            day = hour // 24 - 1
            if pos is not None:
                log_a, log_b = daily_log[day]
                z = float((log_a - pos.beta * log_b - pos.center) / pos.scale)
                if -pos.direction * z <= 0.5:
                    close(hour, market.trade_open[hour], "inner_band", z)
                elif hour - pos.hour >= 240:
                    close(hour, market.trade_open[hour], "time_limit", z)
            else:
                signal = formation(daily_log, day)
                if signal is not None and abs(signal[-1]) >= 2:
                    beta, center, scale, z = signal
                    direction = -1 if z > 0 else 1
                    price = market.trade_open[hour]
                    qty = mirror * direction * capital * np.array([1., -beta]) / ((1. + beta) * price)
                    fee, slip = execution(qty, price, fee_rate, slip_rate)
                    pos = Position(hour, direction, beta, center, scale, z, price, qty,
                                   capital, fee, slip, np.zeros(2))
                    capital -= fee + slip

        active[index] = pos is not None
        at_open = at_close = capital
        if pos is not None:
            at_open += float(pos.qty @ (market.mark_open[hour] - pos.price))
            pay_funding(market.funding_later[hour], market.mark_close[hour - 1])
            at_close = capital + float(pos.qty @ (market.mark_close[hour] - pos.price))
        equity[2 * index + 1:2 * index + 3] = (at_open, at_close)
        if min(at_open, at_close) <= 0:
            raise ValueError(f"Nonpositive equity at {iso(first + hour * HOUR)}")

    if pos is not None:
        price = market.trade_close[end - 1]
        log_a, log_b = np.log(price)
        z = float((log_a - pos.beta * log_b - pos.center) / pos.scale)
        close(end - 1, price, "window_end", z, HOUR)
    if capital <= 0:
        raise ValueError("Nonpositive terminal capital")
    equity[-1] = capital
    return equity, trades, active


def summarize(equity: np.ndarray, trades: list[dict]) -> dict:
    totals = {key: math.fsum(row[key] for row in trades)
              for key in ("price_a", "price_b", "funding_a", "funding_b", "fees", "slippage", "net")}
    net = equity[-1] - equity[0]
    attributed = (totals["price_a"] + totals["price_b"] + totals["funding_a"] + totals["funding_b"]
                  - totals["fees"] - totals["slippage"])
    if not all(math.isclose(net, amount, abs_tol=1e-8) for amount in (totals["net"], attributed)):
        raise ValueError("The trade ledger does not reconcile with equity")
    wins = math.fsum(row["net"] for row in trades if row["net"] > 0)
    losses = -math.fsum(row["net"] for row in trades if row["net"] < 0)
    best = max((row["net"] for row in trades), default=0.)
    return {"trades": len(trades), "net_pct": 100 * net / equity[0], "pf": wins / losses if losses else None,
            "max_drawdown_pct": 100 * float((1 - equity / np.maximum.accumulate(equity)).max()),
            "without_best_pct": 100 * (net - best) / equity[0], "best_trade_usdt": best,
            "pnl_usdt": totals}


def run(snapshot: Path) -> tuple[dict, list[dict]]:
    manifest = (snapshot / "snapshot.json").read_bytes()
    markets = json.loads(manifest)["markets"]
    first = stamp(FIRST)
    hours = range(first, stamp(WINDOWS[-1][2]), HOUR)
    inputs = {symbol: load_market(snapshot, markets[symbol]["feeds"], hours) for symbol in SYMBOLS}
    summary = {"source_sha256": hashlib.sha256(manifest).hexdigest(), "windows": {}}
    ledger = []
    for window, date_from, date_until in WINDOWS:
        start, end = ((stamp(date) - first) // HOUR for date in (date_from, date_until))
        result = {"start": date_from, "end_exclusive": date_until, "correlations": {}, "cases": {}}
        summary["windows"][window] = result
        for symbol_a, symbol_b in combinations(SYMBOLS, 2):
            x, y = (inputs[symbol].trade_close[start:end] for symbol in (symbol_a, symbol_b))
            label = f"{symbol_a.removesuffix('USDT')}/{symbol_b.removesuffix('USDT')}"
            result["correlations"][label] = {
                "1h": float(np.corrcoef(np.diff(np.log(x)), np.diff(np.log(y)))[0, 1]),
                "1d": float(np.corrcoef(np.diff(np.log(x[23::24])), np.diff(np.log(y[23::24])))[0, 1]),
            }
        for mode, mirror in (("reversion", 1), ("continuation", -1)):
            for costs, rates in FEES.items():
                results = {}
                result["cases"][f"{mode}_{costs}"] = results
                equities, trades_all, active_all = [], [], []
                for symbol_a, symbol_b in combinations(SYMBOLS, 2):
                    label = f"{symbol_a.removesuffix('USDT')}/{symbol_b.removesuffix('USDT')}"
                    equity, trades, active = replay(inputs[symbol_a], inputs[symbol_b], start, end,
                                                    mirror, rates, first)
                    results[label] = summarize(equity, trades)
                    equities.append(equity)
                    trades_all += trades
                    active_all.append(active)
                    ledger.extend({"window": window, "variant": mode, "costs": costs, "pair": label, **row}
                                  for row in trades)
                results["portfolio"] = summarize(np.sum(equities, axis=0), trades_all)
                results["portfolio"]["hours_two_or_more_active"] = int((np.sum(active_all, axis=0) >= 2).sum())
    return summary, ledger


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    args = parser.parse_args()
    result, trades = run(args.snapshot)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "summary.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    with (args.output / "trades.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(trades[0]), lineterminator="\n")
        writer.writeheader()
        for row in trades:
            writer.writerow({k: format(v, ".10g") if isinstance(v, float) else v for k, v in row.items()})


if __name__ == "__main__":
    main()
