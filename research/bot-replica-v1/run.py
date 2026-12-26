"""Run the fixed bot reconstructions, IS/OOS and execution-cost stress."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from engine import Replay
from panel import Panel, frame, spot, time_index
from rules import Rule, make_rules
from spec import BOT_SLEEVES, CAPITAL, COSTS, END, GROSS, IS, MAKER_FEE, OOS

WINDOWS = {"IS": (IS, OOS), "OOS": (OOS, END)}


def daily_series(book):
    date, equity, turnover = zip(*book["history"], strict=True)
    values = pd.DataFrame({"equity": equity, "turnover": turnover}, index=pd.DatetimeIndex(date))
    dates = values.resample("D", label="right", closed="right")
    daily = dates["equity"].last()
    # Some pandas versions emit an empty endpoint bin at the start of the replay.
    daily.loc[pd.Timestamp(book["start"])] = CAPITAL
    daily = daily.sort_index()
    return daily.pct_change(fill_method=None).dropna(), dates["turnover"].sum()


def adaptive_weights(panel, standalone):
    names = list(BOT_SLEEVES["idealalpha"])
    ret, turnover = {}, {}
    for name in names:
        early, late = [daily_series(standalone[name][window]) for window in WINDOWS]
        ret[name] = pd.concat([early[0], late[0]])
        turnover[name] = pd.concat([early[1], late[1]]).groupby(level=0).last()
    ret = pd.DataFrame(ret).reindex(panel.daily)
    turnover = pd.DataFrame(turnover).reindex(panel.daily).fillna(0)
    output = frame(names + ["guard"], panel.daily, 0.0)
    smooth = np.zeros(len(names))
    pnl = []
    previous = np.zeros(len(names))
    annual = turnover.rolling(90, min_periods=90).sum() * 365 / 90
    for i, t in enumerate(panel.daily):
        recent = ret.iloc[max(0, i - 89) : i + 1].dropna()
        long = ret.iloc[max(0, i - 179) : i + 1].dropna()
        observed = ret.iloc[i].fillna(0).to_numpy()
        pnl.append(float(previous @ observed))
        if len(long) < 180 or len(recent) < 90:
            output.at[t, "guard"] = 1.0
            continue
        long_vol = long.std().to_numpy()
        sr = np.divide(
            long.mean().to_numpy() * np.sqrt(365),
            long_vol,
            out=np.zeros(len(names)),
            where=long_vol > 0,
        )
        live = sr > 0.15
        risk = recent.std().to_numpy() * np.sqrt(365)
        if not live.any():
            smooth[:] = 0.0
            previous[:] = 0.0
            output.at[t, "guard"] = 1.0
            continue
        corr = recent.corr().fillna(0).to_numpy(copy=True)
        np.fill_diagonal(corr, 1.0)
        diversity = np.zeros(len(names))
        selection = np.flatnonzero(live)
        for k in selection:
            mean_corr = np.maximum(corr[k, selection], 0.0).mean()
            diversity[k] = 1 / np.sqrt(max(1 / len(selection), mean_corr))
        churn = annual.iloc[i].to_numpy()
        penalty = 4.0 / np.maximum(4.0, churn)
        raw = np.divide(diversity * penalty, risk, out=np.zeros(len(names)), where=risk > 0)
        if raw.sum() > 0:
            raw /= raw.sum()
        smooth = (smooth + 2.0 / 22 * (raw - smooth)) * live
        if smooth.sum() <= 0:
            output.at[t, "guard"] = 1.0
            continue
        allocation = smooth / smooth.sum()
        cov = recent.cov().fillna(0).to_numpy() * 365
        book_risk = np.sqrt(max(float(allocation @ cov @ allocation), 0.0))
        weight = allocation * min(2.5, 0.12 / book_risk) if book_risk > 0 else allocation * 0.0
        guard = 1.0
        if len(selection) > 1:
            c20 = recent.iloc[-20:, selection].corr().to_numpy()
            off = c20[np.triu_indices(len(selection), 1)]
            off = off[np.isfinite(off)]
            if len(off) and off.mean() > 0.55:
                guard *= 0.75
        vol90 = np.std(pnl[-90:], ddof=1)
        if vol90 > 0 and np.std(pnl[-10:], ddof=1) > 1.85 * vol90:
            guard *= 0.75
        output.loc[t, names] = weight
        output.at[t, "guard"] = guard
        previous = weight * guard
    return output.reindex(panel.decisions).ffill().fillna(0.0)


def closed_episodes(trades, rules):
    pnl = defaultdict(float)
    completed = defaultdict(set)
    for t in trades:
        sid = t["sleeve"]
        instrument = t["instrument"]
        token = instrument.split(":")[1] if rules[sid].hedge else instrument
        group = (sid, token, t["opened"])
        pnl[group] += t["pnl"]
        if t["flat"]:
            completed[group].add(instrument)
    return np.asarray(
        [v for key, v in pnl.items() if len(completed[key]) == (2 if rules[key[0]].hedge else 1)],
        dtype=float,
    )


def summarize(book, rules, fee):
    returns, _ = daily_series(book)
    values = closed_episodes(book["trades"], rules)
    won, lost = values[values > 0].sum(), -values[values < 0].sum()
    equity = np.asarray([CAPITAL, *(x[1] for x in book["history"])])
    dd = 1 - equity / np.maximum.accumulate(equity)
    ret = equity[-1] / CAPITAL - 1
    years = (pd.Timestamp(book["end"]) - pd.Timestamp(book["start"])).days / 365.25
    total_nominal = sum(abs(o["qty"]) * o["fill"] for o in book["orders"])
    return {
        "total_return": ret,
        "cagr": (1 + ret) ** (1 / years) - 1 if ret > -1 else -1.0,
        "max_dd": float(dd.max()),
        "sharpe": float(returns.mean() / returns.std() * np.sqrt(365))
        if returns.std() > 0
        else 0.0,
        "pf": float(won / lost) if lost else None,
        "win_rate": float((values > 0).mean()) if len(values) else None,
        "trades": len(values),
        "closed_pnl": float(values.sum()),
        "marked_equity": float(equity[-1]),
        "partial_and_full_exit_fills": len(book["trades"]),
        "realized_with_partial_exits": float(sum(t["pnl"] for t in book["trades"])),
        "open_positions": len(book["positions"]),
        "funding": book["net_funding"],
        "fees": book["fees"],
        "slippage": book["slippage"],
        "orders": len(book["orders"]),
        "maker_fee_same_fills": total_nominal * MAKER_FEE,
        "turnover_per_year": total_nominal / float(equity.mean()) / years,
        "max_gross_marked": book["max_gross_marked"],
        "max_position_marked": book["max_position_marked"],
        "missing_quotes": book["missing_quotes"],
        "brakes": book["brakes"],
        "fee_rate": fee,
    }


def benchmark(panel, start, symbol_weights):
    target = pd.DataFrame(
        [list(symbol_weights.values())], index=[start], columns=list(symbol_weights)
    )
    return Rule(target, 1.0)


def scopes():
    return {name: key for key, sleeves in BOT_SLEEVES.items() for name in sleeves}


def run(panel):
    rules = make_rules(panel)
    source = scopes()
    base_books = {}
    records = {"individual": {}, "portfolios": {}, "benchmarks": {}}
    for name, rule in rules.items():
        owner = source[name]
        base_books[name] = {}
        verdict = {}
        for window, (lo, hi) in WINDOWS.items():
            start, end = time_index([lo, hi])
            arms = {}
            for arm, cost in COSTS.items():
                sub = {name: rule}
                replay = Replay(
                    panel,
                    sub,
                    {name: 1.0},
                    min(rule.gross, GROSS[owner]),
                    cost,
                    brake=0.15 if rule.martingale else None,
                ).run(start, end)
                arms[arm] = summarize(replay, sub, cost[0])
                if arm == "base":
                    base_books[name][window] = replay
            verdict[window] = arms
        records["individual"][name] = verdict
        print(name, f"OOS {verdict['OOS']['base']['total_return']:.2%}", flush=True)
    adaptive = adaptive_weights(panel, base_books)
    for name, weights in BOT_SLEEVES.items():
        bank = {sid: rules[sid] for sid in weights}
        result = {}
        for window, (lo, hi) in WINDOWS.items():
            start, end = time_index([lo, hi])
            arms = {}
            for arm, cost in COSTS.items():
                # Cost stress uses the same base component histories for allocation.
                curve = adaptive if name == "idealalpha" else None
                replay = Replay(
                    panel,
                    bank,
                    weights,
                    GROSS[name],
                    cost,
                    adaptive=curve,
                    max_position=0.35 if curve is not None else None,
                    brake=0.12
                    if curve is not None
                    else 0.15
                    if name == "martingale_grok"
                    else None,
                ).run(start, end)
                arms[arm] = summarize(replay, bank, cost[0])
            result[window] = arms
        records["portfolios"][name] = result
    for window, (lo, hi) in WINDOWS.items():
        start, end = time_index([lo, hi])
        eligible = [
            k for k in panel.keys if k.startswith("spot:") and pd.notna(panel.open.at[start, k])
        ]
        references = {
            "BTC spot B&H": (start, {spot("BTCUSDT"): 1.0}),
            "Equal-weight available spots B&H": (start, {k: 1 / len(eligible) for k in eligible}),
        }
        gold = panel.open.loc[start:end, spot("XAUTUSDT")].first_valid_index()
        if gold is not None and gold < end:
            references["XAUT spot B&H after listing"] = (gold, {spot("XAUTUSDT"): 1.0})
        for name, (entry, weights) in references.items():
            sub = {name: benchmark(panel, entry, weights)}
            cost = COSTS["base"]
            result = Replay(panel, sub, {name: 1.0}, 1.0, cost).run(start, end)
            records["benchmarks"].setdefault(name, {})[window] = summarize(result, sub, cost[0])
    records["windows"] = {
        k: [time_index(lo).isoformat(), time_index(hi).isoformat()]
        for k, (lo, hi) in WINDOWS.items()
    }
    records["coverage"] = panel.coverage
    records["last_adaptive"] = adaptive.iloc[-1].to_dict()
    return records


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("data", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    output = run(Panel(args.data))
    args.output.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
