"""Portfolio diagnostics and paired, selection-adjusted historical comparisons."""

import math
from datetime import UTC, datetime

import numpy as np
from market_data import DAY, GRID
from replay import COMPONENTS


def trade_pf(profit):
    wins = math.fsum(max(p, 0) for p in profit)
    losses = -math.fsum(min(p, 0) for p in profit)
    return wins / losses if losses else None, bool(wins and not losses)


def summary(result, start, end, cut=None):
    if result.error:
        return {"complete": False, "error": result.error,
                "priced": sum(t["status"] == "ok" for t in result.trades)}, None
    left = start if cut is None else cut
    eq = result.equity[left - start:]
    held = result.liquidation_value[left - start:]
    # Two values per hour retain observed losses between marking and the next fill.
    whole = np.column_stack((eq, held)).ravel()
    peak = np.maximum.accumulate(whole)
    dd = float(np.max(1 - whole / peak))
    trades = [t for t in result.trades if GRID[left] < t["exit_ms"] <= GRID[end]]
    profit = [t["net"] for t in trades]
    pf, infinite = trade_pf(profit)
    start_eq = float(eq[0])
    net = float(eq[-1] / start_eq - 1)
    components = {k: math.fsum(t[k] for t in trades) / start_eq for k in COMPONENTS}
    if cut is None and not math.isclose(net, components["net"], abs_tol=1e-10):
        raise RuntimeError("Portfolio or sleeve return differs from the ledger")
    days = np.diff(np.log(eq[::24]))
    bounds = [left, *[i for i in range(left + 24, end, 24)
                      if datetime.fromtimestamp(GRID[i] / 1000, UTC).day == 1], end]
    monthly = [math.log(float(result.equity[b - start] / result.equity[a - start]))
               for a, b in zip(bounds, bounds[1:], strict=False)]
    return {
        "complete": True, "trades": len(trades), "trades_per_30_days": 30 * DAY * len(trades) / (GRID[end] - GRID[left]),
        "net": net, "pf": pf, "pf_infinite": infinite, "max_drawdown": dd,
        "components_for_closed_trades": components,
        "without_best_trade": net - max(0, max(profit, default=0)) / start_eq,
        "without_best_month": math.expm1(math.log1p(net) - max(0, *monthly)),
        "monthly_log_returns": [[GRID[i], r] for i, r in zip(bounds[:-1], monthly, strict=True)],
        "mean_daily_log": float(days.mean()) if len(days) else None,
    }, days.tolist()


def pf_pass(metric, minimum):
    return metric["complete"] and (metric["pf_infinite"] or metric["pf"] is not None and metric["pf"] >= minimum)


def pass_profit(metric, gate):
    return (metric["complete"] and metric["trades"] >= gate["trades"] and 100 * metric["net"] > gate["net_gt"]
            and pf_pass(metric, gate["pf"]))


def gate_numeric(train, val, stress_train, stress_val, blocks, rows, protocol):
    if not all(x["complete"] for x in (train, val, stress_train, stress_val)):
        return {"status": "incomplete", "R0": False, "R1": False, "R2_numeric": False}
    p = protocol["rungs"]
    results = [math.fsum(row["net"] / row["entry_capital"] for row in rows if a <= row["entry_ms"] < b)
               for a, b in zip(blocks, blocks[1:], strict=False)]
    last = [r["net"] for r in rows if blocks[-2] <= r["entry_ms"] and r["exit_ms"] <= blocks[-1]]
    last_pf, inf = trade_pf(last)
    r0 = len(last) >= p["R0"]["trades"] and math.fsum(last) > 0 and (inf or last_pf is not None and last_pf >= p["R0"]["pf"])
    checks_r1 = {
        "trades": train["trades"] >= p["R1"]["trades"],
        "return": 100 * train["net"] > p["R1"]["net_gt"],
        "pf": pf_pass(train, p["R1"]["pf"]),
        "drawdown": 100 * train["max_drawdown"] <= p["R1"]["dd"],
        "three_positive_blocks": sum(r > 0 for r in results) >= p["R1"]["blocks_positive"],
    }
    stress_net = (1 + stress_train["net"]) * (1 + stress_val["net"]) - 1
    r1 = all(checks_r1.values())
    r2 = pass_profit(val, p["R2"]) and 100 * stress_net > p["R2"]["stress_net_gt"]
    return {
        "status": "diagnostic", "R0": r0, "R0_trades": len(last), "R0_pf": last_pf, "R0_pf_infinite": inf,
        "R1": r1, "R1_checks": checks_r1, "T_blocks_sum_trade_returns": results,
        "R2_numeric": r2, "all_numeric": r0 and r1 and r2, "stress_T_V": stress_net,
    }


def block_max_test(series, lengths=(5, 10, 20), draws=2000, seed=7301):
    """Shared circular blocks for all cash and control contrasts under a centered null."""
    keys = list(series)
    if not keys or any(series[k] is None for k in keys):
        return {k: None for k in keys}
    x = np.asarray([series[k] for k in keys], dtype=float).T
    n = len(x)
    if n < max(lengths) or not np.isfinite(x).all():
        return {k: None for k in keys}
    mean = x.mean(axis=0)
    centered = x - mean
    results = {k: {} for k in keys}
    for length in lengths:
        rng = np.random.default_rng(seed)
        origins = rng.integers(0, n, size=(draws, math.ceil(n / length)))
        samples = np.empty((draws, x.shape[1]))
        for start in range(0, draws, 64):
            stop = min(start + 64, draws)
            idx = (origins[start:stop, :, None] + np.arange(length)) % n
            samples[start:stop] = centered[idx.reshape(stop - start, -1)[:, :n]].mean(axis=1)
        sd = samples.std(axis=0, ddof=1)
        valid = sd > 1e-15
        max_t = (samples[:, valid] / sd[valid]).max(axis=1) if np.any(valid) else np.zeros(draws)
        for i, k in enumerate(keys):
            results[k][str(length)] = ({
                "p_adjusted": (1 + np.count_nonzero(max_t >= mean[i] / sd[i])) / (draws + 1),
                "lower_95": float(mean[i] + np.quantile(samples[:, i], 0.05)),
                "mean": float(mean[i]),
            } if valid[i] else None)
    return results
