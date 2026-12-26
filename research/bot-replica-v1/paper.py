"""Persist isolated virtual accounts seeded at public Bybit bid/ask prices."""

from __future__ import annotations

import argparse
import fcntl
import gzip
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from engine import Position, Replay, SeriesRisk
from fetch import coverage, funding_row, get, paginate, price_row, relay
from panel import Panel, time_index
from rules import make_rules
from run import adaptive_weights, closed_episodes, scopes
from spec import BOT_SLEEVES, CAPITAL, COSTS, END, FOUR_HOURS, GROSS, IS, LINEAR, OOS, SPOT


def observe_market():
    prices, spread, times = {}, {}, []
    for category, symbols in (("linear", LINEAR), ("spot", SPOT)):
        response = get("tickers", category=category)
        if response["retCode"] != 0:
            raise RuntimeError(response.get("retMsg"))
        times.append(int(response["time"]))
        for row in response["result"]["list"]:
            if row["symbol"] not in symbols:
                continue
            try:
                bid, ask = float(row["bid1Price"]), float(row["ask1Price"])
            except (ValueError, KeyError):
                continue
            if 0 < bid <= ask and np.isfinite(bid + ask):
                key = category + ":" + row["symbol"]
                prices[key], spread[key] = (bid + ask) / 2, (ask - bid) / 2
    if not prices or max(times) - min(times) > 60_000:
        raise ValueError("No mutually current public bid/ask data")
    return min(times), prices, spread


def extend_data(source, target, cutoff):
    index = json.loads((source / "coverage.json").read_text())
    if index["end"] == cutoff:
        return source
    if index["end"] > cutoff:
        raise ValueError("Paper quote time precedes the historical snapshot")
    target.mkdir(parents=True, exist_ok=True)

    def extend(record):
        category, symbol = record["category"], record["symbol"]
        with gzip.open(source / record["file"], "rt") as f:
            raw = json.load(f)
        name = target / record["file"]
        if raw.get("error"):
            shutil.copyfile(source / record["file"], name)
            return record
        start = raw["prices"][-1][0] + FOUR_HOURS
        bars = paginate(
            "kline",
            price_row,
            {"category": category, "symbol": symbol, "interval": "240", "limit": 1000},
            "end",
            cutoff,
            start,
        )
        expected = range(start, cutoff, FOUR_HOURS)
        if [bar[0] for bar in bars] != list(expected):
            raise ValueError(f"Incomplete closed candles for {category} {symbol}")
        raw["prices"] += bars
        if category == "linear":
            start = raw["funding"][-1][0] + 1
            raw["funding"] += paginate(
                "funding/history",
                funding_row,
                {"category": category, "symbol": symbol, "limit": 200},
                "endTime",
                cutoff + 1,
                start,
            )
        raw["requested_end"] = cutoff
        name.write_bytes(gzip.compress(json.dumps(raw, separators=(",", ":")).encode(), mtime=0))
        return coverage(raw, name)

    with ThreadPoolExecutor(6 if relay() else 12) as workers:
        index["instruments"] = list(workers.map(extend, index["instruments"]))
    index["end"] = cutoff
    (target / "coverage.json").write_text(json.dumps(index, indent=2) + "\n")
    return target


def profiles(rules):
    source = scopes()
    out = {
        f"sleeve/{name}": (
            {name: r},
            {name: 1.0},
            min(r.gross, GROSS[source[name]]),
            0.15 if r.martingale else None,
        )
        for name, r in rules.items()
    }
    for name, weights in BOT_SLEEVES.items():
        out[name] = (
            {k: rules[k] for k in weights},
            weights,
            GROSS[name],
            0.12 if name == "idealalpha" else 0.15 if name == "martingale_grok" else None,
        )
    return out


def refresh_weights(panel, rules, report, cutoff):
    if cutoff <= END:
        weights = report["last_adaptive"]
        return pd.DataFrame(weights, index=panel.grid)
    prior = {}
    for name in BOT_SLEEVES["idealalpha"]:
        selected = {name: rules[name]}
        slices = {}
        for tag, start, end in (("IS", IS, OOS), ("OOS", OOS, cutoff)):
            slices[tag] = Replay(
                panel, selected, {name: 1.0}, rules[name].gross, COSTS["base"]
            ).run(time_index(start), time_index(end))
        prior[name] = slices
    return adaptive_weights(panel, prior).reindex(panel.grid).ffill().fillna(0.0)


def encode(book, next_bar):
    def keyed(values):
        return {
            "/".join(key): asdict(value) if hasattr(value, "__dataclass_fields__") else value
            for key, value in values.items()
        }

    orders = book.orders
    return {
        "next_bar": next_bar,
        "equity": book.cash,
        "peak": book.peak,
        "paused": book.paused,
        "prior_scale": book.prior_scale,
        "positions": keyed(book.positions),
        "marks": keyed(book.marks),
        "series": keyed(book.series),
        "adverse": keyed(book.adverse),
        "targets": book.active,
        "executions": orders,
        "trades": book.trades,
        "fees": book.fees,
        "funding": book.funding_net,
        "slippage": book.slippage,
        "brakes": book.brake_hits,
    }


def restore(book, state):
    book.cash, book.peak, book.paused = state["equity"], state["peak"], state["paused"]
    book.prior_scale = state.get("prior_scale", 1.0)
    book.positions = {
        tuple(key.split("/", 1)): Position(**row) for key, row in state["positions"].items()
    }
    book.marks = {tuple(key.split("/", 1)): value for key, value in state["marks"].items()}
    book.series = {
        tuple(key.split("/", 1)): SeriesRisk(**row) for key, row in state["series"].items()
    }
    book.adverse = {tuple(key.split("/", 1)): value for key, value in state["adverse"].items()}
    book.active = state["targets"]
    book.orders, book.trades = state["executions"], state["trades"]
    book.fees, book.funding_net, book.slippage = state["fees"], state["funding"], state["slippage"]
    book.brake_hits = state["brakes"]


def seed(book, rules, weights, closed, quoted_at, quotes, adaptive):
    book.active = {
        key: rule.target.loc[rule.target.index <= closed].iloc[-1].fillna(0).to_dict()
        for key, rule in rules.items()
        if (rule.target.index <= closed).any()
    }
    if adaptive is not None:
        weights = adaptive.loc[closed].to_dict()
        weights["funding_ls"] = 0.0
        book.prior_scale = weights.get("guard", 1.0)
    goals = {}
    for name, positions in book.active.items():
        if rules[name].martingale:
            book.martingale(quoted_at, name, positions, quotes, weights[name])
        else:
            guard = weights.get("guard", 1.0)
            goals[name] = {k: v * weights[name] * guard for k, v in positions.items()}
    book.adjust(quoted_at, goals, quotes)
    book.enforce_open_limits(quoted_at, quotes)


def verify_extension(old, new):
    if new["seeded_at_ms"] != old["seeded_at_ms"] or new["accounts"].keys() != old["accounts"].keys():
        raise ValueError("Paper account identity changed")
    if new["through_bar_ms"] <= old["through_bar_ms"] or new["observed_at_ms"] <= old["observed_at_ms"]:
        raise ValueError("Paper clock did not advance")
    for name, previous in old["accounts"].items():
        account = new["accounts"][name]
        if account["next_bar"] < previous["next_bar"]:
            raise ValueError(f"Paper cursor moved backwards on {name}")
        for key in ("executions", "trades"):
            if account[key][:len(previous[key])] != previous[key]:
                raise ValueError(f"Paper {key} history changed on {name}")


def run(data, report, statefile):
    now, quotes, spreads = observe_market()
    boundary = now // FOUR_HOURS * FOUR_HOURS
    prior = json.loads(statefile.read_text()) if statefile.exists() else None
    if prior and boundary <= prior["through_bar_ms"]:
        return prior
    with TemporaryDirectory(prefix="bybit-paper-data-") as tmp:
        path = extend_data(data, Path(tmp), boundary)
        panel = Panel(path, boundary)
        rules = make_rules(panel)
        full = profiles(rules)
        weights = refresh_weights(panel, rules, report, boundary)
        accounts = {}
        for name, (selected, allocation, cap, brake) in full.items():
            curve = weights if name == "idealalpha" else None
            runner = Replay(
                panel,
                selected,
                allocation,
                cap,
                COSTS["base"],
                adaptive=curve,
                max_position=0.35 if curve is not None else None,
                brake=brake,
                quote_spreads=spreads if not prior else None,
                funding_after=time_index(prior["seeded_at_ms"]) if prior else None,
                use_lots=True,
            )
            if prior:
                previous = prior["accounts"][name]
                restore(runner, previous)
                first = previous["next_bar"]
                if first < boundary:
                    runner.run(time_index(first), time_index(boundary))
                elif first == boundary:
                    # The seed may be inside a candle. Only its final close is observable
                    # for repricing the seed positions, because the range may predate the seed.
                    runner.mark(panel.close.loc[time_index(boundary - FOUR_HOURS)].to_dict())
                    runner.peak = max(runner.peak, runner.cash)
                accounts[name] = encode(runner, max(first, boundary))
            else:
                seed(
                    runner,
                    selected,
                    allocation,
                    time_index(boundary),
                    time_index(now),
                    quotes,
                    curve,
                )
                accounts[name] = encode(runner, boundary + FOUR_HOURS)
    state = {
        "mode": "virtual_public_bybit_quotes",
        "seeded_at_ms": prior["seeded_at_ms"] if prior else now,
        "observed_at_ms": now,
        "through_bar_ms": boundary,
        "accounts": accounts,
    }
    if prior:
        verify_extension(prior, state)
    tmp = statefile.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, allow_nan=False) + "\n")
    tmp.replace(statefile)
    return state


def report_markdown(state, rules):
    def local_time(value):
        return time_index(value).tz_convert("Asia/Tbilisi").strftime("%d.%m.%Y %H:%M")

    rows = [
        "# Форвард Bybit Paper",
        "",
        f"Первый снимок {local_time(state['seeded_at_ms'])}. Последняя полностью закрытая свеча до "
        f"{local_time(state['through_bar_ms'])}. Время Тбилиси.",
        "",
        "Виртуальный капитал каждого счёта 10 000 USDT. Первый снимок использует bid/ask, "
        "дальнейшие исполнения моделируются на закрытых нативных свечах. "
        "[Журнал исполнений и позиций](paper.json)",
        "",
        "| Счёт | Исполнений | Закрытых сделок | Открытых ног | P/L с открытыми, USDT | PF |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, account in state["accounts"].items():
        pnl = closed_episodes(account["trades"], rules)
        losses = -pnl[pnl < 0].sum()
        pf = f"{pnl[pnl > 0].sum() / losses:.3f}" if losses else "—"
        rows.append(f"| `{name}` | {len(account['executions'])} | {len(pnl)} | {len(account['positions'])} | "
                    f"{account['equity'] - CAPITAL:+.2f} | {pf} |")
    return "\n".join(rows) + "\n"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("data", type=Path)
    cli.add_argument("backtest", type=Path)
    cli.add_argument("state", type=Path)
    cli.add_argument("--report", type=Path)
    args = cli.parse_args()
    args.state.parent.mkdir(parents=True, exist_ok=True)
    with args.state.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        s = run(args.data, json.loads(args.backtest.read_text()), args.state)
        if args.report:
            # Only the carry metadata is needed to group completed hedge legs.
            from types import SimpleNamespace

            hedges = {"dynamic_funding_carry", "sticky_carry", "carry_20"}
            rules = {name: SimpleNamespace(hedge=name in hedges) for book in BOT_SLEEVES.values() for name in book}
            args.report.write_text(report_markdown(s, rules))
    print(
        time_index(s["observed_at_ms"]),
        len(s["accounts"]),
        "virtual accounts",
        sum(len(x["executions"]) for x in s["accounts"].values()),
        "virtual fills",
    )


if __name__ == "__main__":
    main()
