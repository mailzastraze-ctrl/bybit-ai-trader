"""Replay the same pressure entries with a preregistered trailing beta hedge."""

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from evaluation import summary
from families import LOOKBACK, change
from market_data import ANCHORS, HERE, TARGETS, V_CUTS, WINDOWS, Panel, sha, stamp
from matching import read_ledger
from replay import COSTS, FULL, Basket, index, portfolio, replay

RECIPE = "perp_pressure-z1.25-h36"


def trailing_beta(target, btc, eth):
    response = pd.Series(change(np.log(target), 1))
    factor = pd.Series((change(np.log(btc), 1) + change(np.log(eth), 1)) / 2)
    cov = response.rolling(LOOKBACK, min_periods=LOOKBACK).cov(factor).shift(1)
    variance = factor.rolling(LOOKBACK, min_periods=LOOKBACK).var().shift(1)
    beta = (cov / variance.where(variance > 0)).to_numpy()
    return beta, np.clip(beta, 0.25, 3)


def weights(beta):
    return np.column_stack((np.ones(len(beta)), -beta / 2, -beta / 2)) / (1 + beta[:, None])


def decompose(trades, beta):
    details = []
    for trade, (raw, capped) in zip(trades, beta, strict=True):
        if trade["status"] != "ok":
            continue
        a = np.asarray(trade["exit_reference"]) / trade["entry_reference"] - 1
        factor = float(a[1:].mean())
        size = trade["side"] * 0.5 * trade["entry_capital"]
        residual = size * (a[0] - capped * factor)
        mismatch = size * (capped - 1) * factor
        if not math.isclose(residual + mismatch, trade["price_target"] + trade["price_hedge"], abs_tol=1e-8):
            raise ValueError("Beta attribution fails price reconciliation")
        details.append({"entry_ms": trade["entry_ms"], "raw_beta": float(raw), "beta": float(capped),
                        "price_residual_usdt": float(residual), "factor_mismatch_usdt": float(mismatch)})
    return details


def run(folder, snapshot, output):
    archive = json.loads((folder / "summary.json").read_bytes())
    if archive["selected_on_T"]["perp_pressure"] != RECIPE:
        raise ValueError("Recipe differs from the frozen T selection")
    data = Panel(snapshot)
    if archive["sources"] != data.src_hashes:
        raise ValueError("Market data differs from the original replay")
    anchors = tuple(data.market(s) for s in ANCHORS)
    markets = {s: data.market(s) for s in TARGETS}
    baskets = {s: Basket.build((m, *anchors)) for s, m in markets.items()}
    beta = {s: trailing_beta(m.spot_close, *(a.spot_close for a in anchors)) for s, m in markets.items()}
    report = {"registration_sha256": sha((HERE / "BETA.md").read_bytes()), "recipe": RECIPE, "windows": {}}
    for name, (start, end) in WINDOWS.items():
        a, b = index(stamp(start)), index(stamp(end))
        source = read_ledger(folder, name, RECIPE)["simulations"]["base/joint"]
        positions = {s: [(index(x["entry_ms"]), index(x["exit_ms"]), x["side"]) for x in v["trades"]
                         if x["status"] == "ok"] for s, v in source.items()}
        values = {s: [(beta[s][0][en - 1], beta[s][1][en - 1]) for en, _, _ in x] for s, x in positions.items()}
        report["windows"][name] = {}
        for mode, cost in COSTS.items():
            paths, attributes, fixed = {}, {}, {}
            for s, entries in positions.items():
                previous = replay(baskets[s], entries, a, b, FULL, cost)
                fixed[s] = previous
                selected = np.asarray([x[1] for x in values[s]], dtype=float)
                paths[s] = replay(baskets[s], entries, a, b, weights(selected), cost)
                if previous.error is None and paths[s].error is None:
                    attributes[s] = decompose(previous.trades, values[s])
            previous_book = portfolio(fixed)
            revised_book = portfolio(paths)
            new, _ = summary(revised_book, a, b)
            old, _ = summary(previous_book, a, b)
            registered = archive["results"][name][RECIPE][mode]["joint"]["portfolio"]
            if not old["complete"] or not math.isclose(old["net"], registered["net"], abs_tol=1e-12):
                raise ValueError("Frozen fixed-hedge result was not reproduced")
            if name == "V" and new["complete"]:
                new["last_three_months"], _ = summary(revised_book, a, b, index(V_CUTS["last_three_months"]))
            report["windows"][name][mode] = {
                "fixed_portfolio": old, "beta_portfolio": new,
                "beta_by_market": {s: summary(x, a, b)[0] for s, x in paths.items()},
                "beta_estimates": {s: [{
                    "entry_ms": source[s]["trades"][i]["entry_ms"],
                    "raw": float(z[0]) if np.isfinite(z[0]) else None,
                    "used": float(z[1]) if np.isfinite(z[1]) else None,
                } for i, z in enumerate(v)] for s, v in values.items()},
                "fixed_price_attribution": attributes,
            }
    with output.open("x") as file:
        json.dump(report, file, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        file.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--snapshot", type=Path, default=HERE / "snapshot")
    args = parser.parse_args()
    run(args.replay, args.snapshot, args.output)
