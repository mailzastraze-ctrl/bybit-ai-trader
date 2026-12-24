"""Replay the preregistered hedge and its cash and monthly controls."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import statistics
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from aitrader.research.control_lab import (
    DAY,
    HOUR,
    PERP_FEE,
    SLIP,
    SPOT_FEE,
    Bar,
    DataUnavailable,
    bars_from_rows,
    number,
)

HERE = Path(__file__).resolve().parent
NATIVE = HERE.parent / "structural-v1" / "bybit"
MONTHLY = HERE.parent / "funding-economics"
EXAM = HERE.parent / "auto" / "protocol.json"
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
PORTFOLIO = "portfolio"
MODES = {"base": (1, 1), "stress": (2, 3)}
START_EQUITY = 1000.0
HOLD = 14 * DAY
THRESHOLD = 40.5 / 10_000
MAINTENANCE = 0.005
DD_LIMIT = 0.05
COMPONENTS = ("funding", "basis", "fees", "slippage", "net", "funding_surplus")


def stamp(date):
    return int(datetime.fromisoformat(f"{date}T00:00:00+00:00").timestamp()) * 1000


T_BLOCKS = [stamp(d) for d in ("2023-01-01", "2023-10-01", "2024-08-01", "2025-06-01")]
WINDOWS = {"T": (T_BLOCKS[0], T_BLOCKS[-1]), "V": (T_BLOCKS[-1], stamp("2026-12-01"))}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def serialized(data):
    return (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()


def rows(root, spec):
    packed = (root / spec["file"]).read_bytes()
    raw = gzip.decompress(packed)
    if sha(packed) != spec["sha256"] or sha(raw) != spec["json_sha256"]:
        raise DataUnavailable(f"source checksum mismatch for {spec['file']}")
    return json.loads(raw)


@dataclass(frozen=True)
class Market:
    spot: dict[int, Bar]
    perp: dict[int, Bar]
    mark: dict[int, Bar]
    rates: dict[int, float]


def load_market(symbol, early, native_index, monthly_index, early_index):
    md = monthly_index["markets"][symbol]
    native_root = NATIVE / "snapshot"
    monthly_root = MONTHLY / "snapshot"
    feeds = native_index["markets"][symbol]["feeds"]
    spot = rows(early, early_index["markets"][symbol]) + rows(monthly_root, md["spot"])
    perp = rows(native_root, feeds["trade"]) + rows(monthly_root, md["end_perp"])
    mark = rows(native_root, feeds["mark"])
    rates = {}
    for ts, raw_rate in rows(native_root, feeds["funding"]):
        t = int(ts)
        if t % HOUR or t in rates:
            raise DataUnavailable(f"{symbol}: repeated or off-hour settlement {t}")
        rates[t] = number(raw_rate)
    return Market(*(bars_from_rows(feed, HOUR) for feed in (spot, perp, mark)), rates)


def regular_settlement(ts):
    return ts % (8 * HOUR) == 0


def coverage(market, start, end):
    missing = {
        "spot": [t for t in range(start, end + HOUR, HOUR) if t not in market.spot],
        "perp": [t for t in range(start, end + HOUR, HOUR) if t not in market.perp],
        "mark": [t for t in range(start, end, HOUR) if t not in market.mark],
        "funding_grid": [t for t in range(start, end, 8 * HOUR) if t not in market.rates],
    }
    stamps = [t for t in market.rates if start <= t < end]
    return {
        "missing_ms": missing, "settlements": len(stamps),
        "off_grid_settlements": sum(not regular_settlement(t) for t in stamps),
    }


def forecast(market, decision):
    """The left end is included and the decision timestamp is excluded."""
    horizons = range(decision - 7 * DAY, decision, HOUR)
    for t in horizons:
        if regular_settlement(t) and t not in market.rates:
            raise DataUnavailable(f"forecast funding gap at {t}", "forecast_funding_gap")
    previous = decision - HOUR
    if previous not in market.spot or previous not in market.perp:
        raise DataUnavailable(f"forecast price gap at {previous}", "forecast_price_gap")
    s, p = market.spot[previous].close, market.perp[previous].close
    avg3 = math.fsum(market.rates[t] for t in range(decision - 3 * DAY, decision, HOUR) if t in market.rates) / 3
    avg7 = math.fsum(market.rates[t] for t in horizons if t in market.rates) / 7
    return {
        "avg_3d_daily_rate": avg3,
        "avg_7d_daily_rate": avg7,
        "perp_share": p / (p + s),
        "predicted_funding": 14 * min(avg3, avg7) * p / (p + s),
    }


def schedule(market, start, end):
    decisions, positions = [], []
    busy_until = start
    for d in range(start + HOUR, end, DAY):
        entry, close = d + HOUR, d + HOUR + HOLD
        row = {"decision_ms": d, "entry_ms": entry, "exit_ms": close}
        if close > end:
            reason = "window_end"
        elif d < busy_until:
            reason = "position_open"
        else:
            try:
                value = forecast(market, d)
            except DataUnavailable as err:
                reason = err.code
                row["detail"] = str(err)
            else:
                row.update(value)
                reason = "below_or_at_threshold"
                if value["predicted_funding"] > THRESHOLD:
                    positions.append((entry, close))
                    busy_until = close
                    reason = "enter"
        decisions.append({**row, "decision": reason})
    return decisions, positions


def month_boundaries(start, end):
    days = range(start, end + DAY, DAY)
    return [t for t in days if datetime.fromtimestamp(t / 1000, tz=UTC).day == 1]


def round_trip(market, entry, exit_, fee_multiple, slip_multiple):
    """One unit of entry capital, even when a previous trade's capital is unknown."""
    fees_s, fees_p, slip = SPOT_FEE * fee_multiple, PERP_FEE * fee_multiple, SLIP * slip_multiple
    if entry not in market.spot or entry not in market.perp:
        raise DataUnavailable(f"missing entry price at {entry}", "execution_gap")
    s0, p0 = market.spot[entry].open, market.perp[entry].open
    gross = s0 + p0
    funding, payments, positive_payments = 0.0, 0, 0
    minimum_margin = math.inf
    net_path = []
    for t in range(entry, exit_ + HOUR, HOUR):
        if t not in market.spot or t not in market.perp:
            raise DataUnavailable(f"missing spot/perp price at {t}", "execution_gap")
        if entry < t < exit_:
            if regular_settlement(t) and t not in market.rates:
                raise DataUnavailable(f"missing funding at {t}", "funding_gap")
            if t in market.rates:
                previous = t - HOUR
                if previous not in market.mark:
                    raise DataUnavailable(f"missing previous mark at {previous}", "mark_gap")
                rate = market.rates[t]
                funding += rate * market.mark[previous].close
                payments += 1
                positive_payments += rate > 0
        if t < exit_:
            if t not in market.mark:
                raise DataUnavailable(f"missing mark at {t}", "mark_gap")
            high = market.mark[t].high
            margin = (2 * p0 + funding - (1 + MAINTENANCE) * high
                      - (p0 + high) * (fees_p + slip))
            minimum_margin = min(minimum_margin, margin / p0)
            if margin <= 0:
                raise DataUnavailable(f"nonpositive short margin buffer at {t}", "margin_buffer")
        s, p = market.spot[t].open, market.perp[t].open
        basis = (s - s0) + (p0 - p)
        fees = (s0 + s) * fees_s + (p0 + p) * fees_p
        slippage = (s0 + p0 + s + p) * slip
        net = (basis + funding - fees - slippage) / gross
        if net <= -1:
            raise DataUnavailable(f"nonpositive hedge equity at {t}", "equity_exhausted")
        net_path.append(net)
    unit = {
        "funding": funding / gross,
        "basis": basis / gross,
        "fees": fees / gross,
        "slippage": slippage / gross,
        "net": net_path[-1],
        "funding_surplus": (funding + min(basis, 0) - fees - slippage) / gross,
    }
    return net_path, {
        "unit": unit, "payments": payments, "positive_payments": positive_payments,
        "min_short_buffer": minimum_margin, "entry_spot": s0, "entry_perp": p0,
        "exit_spot": s, "exit_perp": p,
    }


@dataclass
class PathResult:
    before: list[float] | None
    after: list[float] | None
    trades: list[dict]
    reasons: dict
    seed_equity: float


def replay(market, start, end, positions, multiples, decisions=()):
    seed = START_EQUITY
    equity = seed
    n = (end - start) // HOUR + 1
    before, after = [seed] * n, [seed] * n
    ledger = []
    reasons = {
        "forecast_gaps_ms": [r["decision_ms"] for r in decisions if r["decision"].startswith("forecast_")],
        "unresolved_trades": [],
    }
    last = 0
    first_forecast_gap = min(reasons["forecast_gaps_ms"], default=end)
    path_known = True
    # Even after an unresolved fill, preserve individually priced trades at unit capital in the ledger.
    for entry, exit_ in positions:
        path_known = path_known and entry < first_forecast_gap
        details = {"entry_ms": entry, "exit_ms": exit_}
        try:
            net_path, result = round_trip(market, entry, exit_, *multiples)
        except DataUnavailable as err:
            details.update(status=err.code, detail=str(err))
            reasons["unresolved_trades"].append(details.copy())
            ledger.append(details)
            path_known = False
            continue
        pnl = None
        size = None
        if path_known:
            i, j = (entry - start) // HOUR, (exit_ - start) // HOUR
            before[last:i + 1] = [equity] * (i - last + 1)
            after[last:i] = [equity] * (i - last)
            valuations = [equity * (1 + r) for r in net_path]
            before[i + 1:j + 1] = valuations[1:]
            after[i:j + 1] = valuations
            size = equity / (result["entry_spot"] + result["entry_perp"])
            pnl = {k: equity * result["unit"][k] for k in COMPONENTS}
            equity = valuations[-1]
            last = j
        ledger.append({**details, "status": "ok", **result, "quantity": size, "pnl_usdt": pnl})
    if not path_known or reasons["forecast_gaps_ms"]:
        return PathResult(None, None, ledger, reasons, seed)
    before[last:] = [equity] * (n - last)
    after[last:] = [equity] * (n - last)
    return PathResult(before, after, ledger, reasons, seed)


def portfolio(paths):
    if any(path.before is None for path in paths.values()):
        before, after = None, None
    else:
        before = list(map(sum, zip(*(p.before for p in paths.values()), strict=True)))
        after = list(map(sum, zip(*(p.after for p in paths.values()), strict=True)))
    trades = [{**trade, "symbol": symbol} for symbol, p in paths.items() for trade in p.trades]
    trades.sort(key=lambda trade: (trade["entry_ms"], trade["symbol"]))
    reasons = {symbol: p.reasons for symbol, p in paths.items()}
    return PathResult(before, after, trades, reasons, sum(p.seed_equity for p in paths.values()))


def drawdown(before, after):
    peak = before[0]
    worst = 0.0
    for pair in zip(before, after, strict=True):
        for equity in pair:
            peak = max(peak, equity)
            worst = max(worst, 1 - equity / peak)
    return worst


def describe(path, start, end):
    good = [t for t in path.trades if t["status"] == "ok"]
    m = {
        "complete": path.before is not None, "scheduled_trades": len(path.trades),
        "priced_trades": len(good), "trades": None, "net": None, "pf": None, "pf_infinite": False,
        "drawdown": None, "components": None, "without_best_trade": None, "without_best_month": None,
        "fully_cost_covered_trades": sum(t["unit"]["funding_surplus"] > 0 for t in good),
        "min_short_buffer": min((t["min_short_buffer"] for t in good), default=None),
    }
    if not m["complete"]:
        return m, None
    before = path.before
    seed = path.seed_equity
    daily = before[::24]
    daily_logs = [math.log(b / a) for a, b in zip(daily, daily[1:], strict=False)]
    dates = month_boundaries(start, end)
    monthly = [
        {"start_ms": a, "log_return": math.log(before[(b - start) // HOUR] / before[(a - start) // HOUR])}
        for a, b in zip(dates, dates[1:], strict=False)
    ]
    comps = {k: math.fsum(t["pnl_usdt"][k] for t in good) / seed for k in COMPONENTS}
    net = before[-1] / seed - 1
    if not math.isclose(net, comps["net"], abs_tol=1e-12):
        raise RuntimeError("trade ledger and equity do not reconcile")
    wins = [t["pnl_usdt"]["net"] for t in good if t["pnl_usdt"]["net"] > 0]
    losses = -math.fsum(min(t["pnl_usdt"]["net"], 0) for t in good)
    top_trade = max(wins, default=0)
    top_month = max(monthly, key=lambda r: r["log_return"])
    omit_month = max(0, top_month["log_return"])
    m.update(
        trades=len(good), net=net, pf=math.fsum(wins) / losses if losses else None,
        pf_infinite=bool(wins and not losses), drawdown=drawdown(before, path.after),
        components=comps, without_best_trade=net - top_trade / seed,
        best_trade=top_trade / seed, best_month=top_month if omit_month else None,
        without_best_month=math.expm1(math.log1p(net) - omit_month),
        monthly=monthly, mean_daily_log=statistics.mean(daily_logs),
    )
    return m, daily_logs


def paired_stats(r0, r1, v, t_path, combined_stress, protocol):
    rungs = protocol["rungs"]
    p0, p1, p2 = (rungs[key] for key in ("R0", "R1", "R2"))
    blocks = [
        math.fsum(t["unit"]["net"] for t in t_path.trades
                  if t["status"] == "ok" and a <= t["entry_ms"] < b)
        if r1["complete"] else None
        for a, b in zip(T_BLOCKS, T_BLOCKS[1:], strict=False)
    ]

    def checks(m, p):
        pf = math.inf if m["pf_infinite"] else m["pf"]
        return {
            "complete": m["complete"],
            "trades": m["trades"] is not None and m["trades"] >= p["trades"],
            "net": m["net"] is not None and 100 * m["net"] > p["net_gt"],
            "pf": pf is not None and pf >= p["pf"],
        }

    r1_checks = {
        **checks(r1, p1), "drawdown": r1["drawdown"] is not None and 100 * r1["drawdown"] <= p1["dd"],
        "positive_blocks": sum(x is not None and x > 0 for x in blocks) >= p1["blocks_positive"],
    }
    r2_checks = {
        **checks(v, p2), "stress": combined_stress is not None and 100 * combined_stress > p2["stress_net_gt"],
    }
    r0_checks = checks(r0, p0)
    stages = {"R0": r0_checks, "R1": r1_checks, "R2_numerical": r2_checks}
    blocking = next((stage for stage, values in stages.items() if not all(values.values())), "independent_evidence")
    return {
        "r0": r0_checks, "r1": r1_checks, "r1_blocks": blocks, "r2_numeric": r2_checks,
        "r0_metrics": {key: r0[key] for key in ("complete", "trades", "net", "pf", "pf_infinite")},
        "status": "not_admitted",
        "first_blocking_stage": blocking,
        "unavailable": ["same-asset candidate cohort for CPCV/PBO", "complete trial history for DSR",
                        "preregistered parameter neighbors", "paired null histories", "independent holdout"],
    }


BOOTSTRAP = """
const fs = require('node:fs');
const stats = require(process.argv[1]);
const series = JSON.parse(fs.readFileSync(0, 'utf8'));
const output = series.map(x => x === null ? null : Object.fromEntries(
  [5, 10, 20].map(block => [block, stats.bootCI(x, {B: 2000, block, alpha: 0.10, seed: 7}).lo])
));
process.stdout.write(JSON.stringify(output));
"""


def combine(t, v):
    if t.before is None or v.before is None:
        return {"net": None, "drawdown": None}
    scale = t.before[-1] / v.seed_equity
    before = t.before + [e * scale for e in v.before[1:]]
    after = t.after[:-1] + [e * scale for e in v.after]
    return {"net": before[-1] / t.seed_equity - 1, "drawdown": drawdown(before, after)}


def run(early, output):
    early_index = read(early / "source.json")
    native_index = read(NATIVE / "snapshot.json")
    monthly_index = read(MONTHLY / "snapshot" / "source.json")
    prior = read(MONTHLY / "results.json")
    protocol = read(EXAM)
    targets = (*SYMBOLS, PORTFOLIO)
    strategies = ("conditional", "monthly", "cash")
    report = {
        "protocol_sha256": sha((HERE / "PROTOCOL.md").read_bytes()),
        "exam_protocol_sha256": sha(EXAM.read_bytes()),
        "source_index_hashes": {
            "early_spot": sha((early / "source.json").read_bytes()),
            "native": sha((NATIVE / "snapshot.json").read_bytes()),
            "monthly": sha((MONTHLY / "snapshot" / "source.json").read_bytes()),
        },
        "windows_ms": WINDOWS,
        "coverage": {},
        "results": {},
        "combined": {},
        "exam": {},
        "threshold": THRESHOLD,
        "drawdown_limit": DD_LIMIT,
    }
    journal = {"decisions": {}, "trades": {}, "daily_log_returns": {}, "incomplete": {}, "r0": {}}
    boot_items = []
    markets = {s: load_market(s, early, native_index, monthly_index, early_index) for s in SYMBOLS}
    all_paths = {}
    for window, (start, end) in WINDOWS.items():
        by_window = all_paths[window] = {}
        journal["decisions"][window] = {}
        report["coverage"][window] = {s: coverage(m, start, end) for s, m in markets.items()}
        dates = month_boundaries(start, end)
        monthly_positions = list(zip(dates, dates[1:], strict=False))
        decisions = {s: schedule(m, start, end) for s, m in markets.items()}
        journal["decisions"][window] = {s: values[0] for s, values in decisions.items()}
        for strategy in strategies:
            for cost, multipliers in MODES.items():
                paths = {}
                for s, m in markets.items():
                    if strategy == "conditional":
                        logs, positions = decisions[s]
                    else:
                        logs, positions = (), monthly_positions if strategy == "monthly" else ()
                    paths[s] = replay(m, start, end, positions, multipliers, logs)
                paths[PORTFOLIO] = portfolio(paths)
                for s, path in paths.items():
                    key = f"{window}/{strategy}/{cost}/{s}"
                    metrics, daily = describe(path, start, end)
                    report["results"][key] = metrics
                    journal["daily_log_returns"][key] = daily
                    journal["trades"][key] = path.trades
                    if not metrics["complete"]:
                        journal["incomplete"][key] = path.reasons
                    if cost == "base" and strategy == "conditional":
                        eligible = daily if metrics["trades"] is not None and metrics["trades"] >= 10 else None
                        boot_items.append((metrics, eligible))
                    by_window[strategy, cost, s] = path
                    if window == "V" and strategy == "monthly" and cost == "base" and s in SYMBOLS:
                        for observed, frozen in zip(path.trades, prior["markets"][s]["rows"], strict=True):
                            if observed["status"] != "ok" or not math.isclose(
                                observed["unit"]["net"], frozen["return"], abs_tol=1e-12,
                            ):
                                raise RuntimeError(f"monthly reference replay differs for {s}")

    t3, tend = T_BLOCKS[-2:]
    r0_paths = {}
    for s, m in markets.items():
        logs, positions = schedule(m, t3, tend)
        path = r0_paths[s] = replay(m, t3, tend, positions, MODES["base"], logs)
        journal["r0"][s] = {"decisions": logs, "trades": path.trades, "incomplete": path.reasons}
    r0_paths[PORTFOLIO] = portfolio(r0_paths)
    for strategy in strategies:
        for cost in MODES:
            for s in targets:
                key = (strategy, cost, s)
                report["combined"]["/".join(key)] = combine(*(all_paths[w][key] for w in WINDOWS))
    for s in targets:
        t_path = all_paths["T"]["conditional", "base", s]
        r0, _ = describe(r0_paths[s], t3, tend)
        result = report["results"]
        report["exam"][s] = paired_stats(
            r0, result[f"T/conditional/base/{s}"], result[f"V/conditional/base/{s}"], t_path,
            report["combined"][f"conditional/stress/{s}"]["net"], protocol,
        )
    bound_result = subprocess.run(
        ["node", "-e", BOOTSTRAP, str(HERE.parents[1] / "screener" / "auto" / "stats.js")],
        input=json.dumps([x for _, x in boot_items]), text=True, capture_output=True, check=True,
    )
    for (metric, _), value in zip(boot_items, json.loads(bound_result.stdout), strict=True):
        metric["daily_log_lower_95"] = value
    report["monthly_reference_v_simple"] = prior["portfolio"]["summary"]
    output.mkdir()
    journal_bytes = gzip.compress(serialized(journal), compresslevel=9, mtime=0)
    (output / "journal.json.gz").write_bytes(journal_bytes)
    report["journal_sha256"] = sha(journal_bytes)
    (output / "summary.json").write_bytes(serialized(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for the result and all attempts")
    parser.add_argument("--snapshot", type=Path, default=HERE / "snapshot")
    options = parser.parse_args()
    run(options.snapshot, options.output)
