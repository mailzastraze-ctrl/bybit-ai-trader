"""Replay explicitly named Intraday configurations over an archived panel."""
import argparse
import json
from pathlib import Path

from intraday import events, lab, panel


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget", type=int, required=True)
    parser.add_argument("--listing", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--config", action="append", required=True)
    args = parser.parse_args()
    keys = set(args.config)
    if not len(keys) <= args.budget <= 2000:
        parser.error("budget must cover unique requested configurations and be at most 2000")
    configs = [config for config in events.configs() if config.key in keys]
    if len(configs) != len(keys):
        parser.error("unknown configuration key")

    market = panel.load(args.cache, json.loads(args.listing.read_text())["coins"])
    features = events.features(market)
    windows = lab.periods(len(market.t))
    rows = []
    for config in configs:
        outcomes = {}
        for name, window in windows.items():
            if name not in {"search", "validation"}:
                continue
            trades = events.simulate(config, features, market, window)
            outcomes[name] = lab.summary(trades, window)
        rows.append({"config": config.key, "windows": outcomes})
    args.out.write_text(json.dumps({"budget": args.budget, "results": rows}) + "\n")


if __name__ == "__main__":
    main()
