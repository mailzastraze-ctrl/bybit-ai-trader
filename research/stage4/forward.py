"""Paired portfolio overlay over the already running shadow opportunity streams."""
import argparse
import hashlib
import json
import math
import random
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

HOUR = 3_600_000
DAY = 24 * HOUR
HERE = Path(__file__).resolve().parent
BTC = "BTC/USDT:USDT"
ARMS = ("fixed", "regime", "rotation", "both", "calendar", "cash")
RECIPE_FIELDS = ("id", "pair", "group", "rank", "strategy", "timeframe", "params", "exits", "frozen", "evidence")


class Unavailable(ValueError):
    """A required stream has incomplete coverage or inconsistent provenance."""


def read(path):
    return json.loads(path.read_text())


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def stamp(value):
    when = datetime.fromisoformat(value)
    if when.tzinfo is None:
        raise Unavailable("timezone required")
    return int(when.timestamp() * 1000)


def iso(value):
    return datetime.fromtimestamp(value / 1000, UTC).isoformat().replace("+00:00", "Z")


class Market:
    def __init__(self, native, pair, start, end, funding=True):
        prefix = pair.replace("/", "_").replace(":", "_") + "__"
        try:
            bars = read(native / (prefix + "1h.json"))
            first = bars["t"][0]
            offset, count = (start - first) // HOUR, (end - start) // HOUR
            dates = bars["t"][offset:offset + count]
            self.opens = bars["o"][offset:offset + count]
            self.closes = bars["c"][offset:offset + count]
            if (offset < 0 or dates != list(range(start, end, HOUR))
                    or len(self.opens) != count or len(self.closes) != count
                    or not all(math.isfinite(p) and p > 0 for p in self.opens + self.closes)):
                raise Unavailable(f"{pair}: hourly coverage")
            self.start = start
            self.rates = {}
            if not funding:
                return
            fund = read(native / (prefix + "funding.json"))
            times, rates = fund["t"], fund["r"]
            if (len(times) != len(rates) or not times or times[0] > start
                    or times[-1] < end - DAY
                    or any(not 0 < b - a <= DAY for a, b in zip(times, times[1:], strict=False))):
                raise Unavailable(f"{pair}: funding coverage")
            for t, rate in zip(times, rates, strict=True):
                if not math.isfinite(rate):
                    raise Unavailable(f"{pair}: funding rate")
                hour = t // HOUR * HOUR
                if start <= hour < end:
                    i = (hour - start) // HOUR
                    self.rates[hour] = self.rates.get(hour, 0) + self.opens[i] * rate
        except (OSError, KeyError, IndexError, TypeError) as exc:
            raise Unavailable(f"{pair}: native input unavailable") from exc

    def close_before(self, t):
        i = (t - self.start) // HOUR - 1
        if not 0 <= i < len(self.closes):
            raise Unavailable("mark outside coverage")
        return self.closes[i]


def btc_regime(market, t, p):
    close = market.close_before(t)
    short = close / market.close_before(t - DAY) - 1
    long = close / market.close_before(t - 7 * DAY) - 1
    a, b = p["btc_thresholds"]
    if short >= a and long >= b:
        return 1
    if short <= -a and long <= -b:
        return -1
    return 0


def opportunities(state, p, start, end):
    rows = {(r["pair"], r["group"], r["rank"], r["id"]): r for r in state["strategies"]}
    pool = {}
    for pair, configs in p["cohort"].items():
        pool[pair] = []
        for ref in configs:
            row = rows.get((pair, ref["group"], ref["rank"], ref["id"]))
            if (not row or row.get("error") or row.get("terminal")
                    or stamp(row["through"]) < end or stamp(row["frozen"]) > start
                    or digest({k: row[k] for k in RECIPE_FIELDS}) != ref["sha256"]):
                raise Unavailable(f"{pair}: incomplete or changed recipe {ref['id']}")
            history = row["trade_history"]
            open_trade = row.get("open_position")
            if row["fwd"]["n"] != len(history) or row["fwd"]["open"] != int(open_trade is not None):
                raise Unavailable(f"{pair}: trade counts")
            stream = [t for t in [*history, *([open_trade] if open_trade else [])] if start <= t["entry"] < end]
            prev_exit = start
            checked = {}
            for trade in stream:
                entry, exit_ = trade["entry"], trade["exit"]
                if (not start <= prev_exit <= entry <= exit_ <= stamp(row["through"])
                        or entry % HOUR or exit_ % HOUR or trade["dir"] not in (-1, 1)
                        or entry in checked or trade["coin"] != pair
                        or any(not math.isfinite(trade[k]) for k in ("entryFee", "exitFee", "funding", "pnl"))
                        or not all(math.isfinite(trade[k]) and trade[k] > 0 for k in ("entryPrice", "exitPrice", "qty"))):
                    raise Unavailable(f"{pair}: invalid opportunity")
                checked[entry] = trade
                prev_exit = exit_
            pool[pair].append(checked)
    return pool


def stress_return(trade, p):
    """Stress execution price as a cash charge on the recorded fill path."""
    if trade["reason"] == "liq":
        return -1.0
    entry = trade["entryPrice"] * trade["qty"]
    exit_ = trade["exitPrice"] * trade["qty"]
    extra_fee = (p["fee_multiplier"] - 1) * (trade["entryFee"] + trade["exitFee"])
    slip, direction = p["base_slippage"], trade["dir"]
    raw_entry = entry / (1 + direction * slip)
    raw_exit = 0 if trade["reason"] == "tp" else exit_ / (1 - direction * slip)
    extra_slip = (p["slippage_multiplier"] - 1) * slip * (raw_entry + raw_exit)
    extra_funding = (p["paid_funding_multiplier"] - 1) * min(0, trade["funding"])
    return (trade["pnl"] - extra_fee - extra_slip + extra_funding) / entry


def choose(streams, at, p):
    best = (0.0, 0)
    lower = at - p["lookback_days"] * DAY
    for i, stream in enumerate(streams):
        returns = [stress_return(t, p) for t in stream.values()
                   if t["reason"] != "end" and lower <= t["entry"] <= t["exit"] < at]
        gross = sum(max(0, r) for r in returns)
        losses = sum(max(0, -r) for r in returns)
        net = gross - losses
        if len(returns) >= p["minimum_closes"] and net > 0 and gross >= p["minimum_pf"] * losses:
            best = max(best, (net, -i))
    return -best[1]


def open_return(trade, price, fund_per_unit, p):
    entry = trade["entryPrice"]
    exit_ = price * (1 - trade["dir"] * p["base_slippage"])
    entry_fee = trade["entryFee"] / trade["qty"] * p["fee_multiplier"]
    exit_fee = exit_ * p["base_taker"] * p["fee_multiplier"]
    base_slip = p["base_slippage"]
    raw_entry = entry / (1 + trade["dir"] * base_slip)
    slip = (p["slippage_multiplier"] - 1) * base_slip * (raw_entry + price)
    funding = fund_per_unit + (p["paid_funding_multiplier"] - 1) * min(0, fund_per_unit)
    return (trade["dir"] * (exit_ - entry) - entry_fee - exit_fee - slip + funding) / entry


def sleeve(streams, market, regimes, arm, p, start, end):
    cash = p["capital_per_market"]
    capital = cash
    pos = None
    fund = 0
    won = lost = closed = changes = blocked = 0
    selected = 0
    weekly = {}
    history = []
    for t in range(start, end + HOUR, HOUR):
        # At a boundary value the portfolio before processing events stamped at that hour.
        eq = cash if pos is None else cash + capital * open_return(pos, market.close_before(t), fund, p)
        history.append((eq, won, lost, closed, int(pos is not None), changes, blocked))
        if t == end:
            break
        if (t - start) % (p["rotation_days"] * DAY) == 0:
            choice = 0
            if arm in ("rotation", "both"):
                choice = choose(streams, t, p)
            elif arm == "calendar":
                choice = (t - start) // (p["rotation_days"] * DAY) % len(streams)
            changes += choice != selected
            selected = choice
            weekly[iso(t)] = choice
        if pos is not None and pos["exit"] == t and pos["reason"] != "end":
            pnl = capital * stress_return(pos, p)
            cash += pnl
            won += max(pnl, 0)
            lost += max(-pnl, 0)
            closed += 1
            pos = None
        if pos is None and cash > 0 and arm != "cash":
            signal = streams[selected].get(t)
            if signal is not None:
                if arm in ("regime", "both") and regimes[t] == -signal["dir"]:
                    blocked += 1
                else:
                    pos, fund, capital = signal, 0, cash
                    if signal["exit"] == t and signal["reason"] != "end":
                        pnl = capital * stress_return(pos, p)
                        cash += pnl
                        won += max(pnl, 0)
                        lost += max(-pnl, 0)
                        closed += 1
                        pos = None
        if pos is not None and pos["entry"] < t:
            fund -= pos["dir"] * market.rates.get(t, 0)
    return history, weekly


def aggregate(histories, capital, start, end):
    curve = []
    peak = capital
    max_dd = 0
    values = None
    for i, row in enumerate(zip(*histories, strict=True)):
        equity, won, lost, closed, opened, changes, blocked = map(sum, zip(*row, strict=True))
        peak = max(peak, equity)
        max_dd = max(max_dd, 1 - equity / peak)
        values = {"equity": round(equity, 8), "ret": equity / capital - 1, "dd": max_dd,
                  "closed": closed, "open": opened, "pf": won / lost if lost else None,
                  "winning_pnl": won, "losing_pnl": lost, "switches": changes, "blocked": blocked}
        if i % 24 == 0:
            curve.append([iso(start + i * HOUR), {k: round(v, 8) if isinstance(v, float) else v
                                                  for k, v in values.items()}])
    days = (end - start) / DAY
    values["per_30d"] = values["closed"] * 30 / days if days else None
    return {"metrics": values, "daily": curve}


def intervals(arms, p):
    base = [v["equity"] for _, v in arms["fixed"]["daily"]]
    n = len(base) - 1
    if n < p["bootstrap_min_days"] or min(base) <= 0:
        return {}
    result = {}
    for arm in ("regime", "rotation", "both", "calendar"):
        eq = [v["equity"] for _, v in arms[arm]["daily"]]
        if min(eq) <= 0:
            continue
        delta = [math.log(eq[i] / eq[i-1]) - math.log(base[i] / base[i-1]) for i in range(1, n+1)]
        alpha = .025 if arm in ("regime", "rotation") else .05
        result[arm] = {}
        for block in p["bootstrap_blocks"]:
            rng = random.Random(20261223 + block)
            blocks = [sum(delta[(i+j) % n] for j in range(block)) for i in range(n)]
            full, remainder = divmod(n, block)
            draws = sorted((
                sum(blocks[rng.randrange(n)] for _ in range(full))
                + sum(delta[(i+j) % n] for j in range(remainder))
            ) / n for i in (rng.randrange(n) for _ in range(p["bootstrap_samples"])))
            edge = int(len(draws) * alpha / 2)
            result[arm][str(block)] = [draws[edge], draws[-1-edge]]
    return result


def replay(state, native, p, start, end, mode):
    if start % DAY or end % HOUR or end <= start or end > stamp(state["end"]):
        raise Unavailable("invalid replay interval")
    pool = opportunities(state, p, start, end)
    btc = Market(native, BTC, start - 7 * DAY - HOUR, end, funding=False)
    regimes = {t: btc_regime(btc, t, p) for t in range(start, end, HOUR)}
    markets = {pair: Market(native, pair, start, end) for pair in pool}
    arms = {}
    for arm in ARMS:
        paths, choices = zip(*(sleeve(streams, markets[pair], regimes, arm, p, start, end)
                               for pair, streams in pool.items()), strict=True)
        arms[arm] = aggregate(paths, len(pool) * p["capital_per_market"], start, end)
        arms[arm]["weekly"] = dict(zip(pool, choices, strict=True))
    return {"mode": mode, "from": iso(start), "through": iso(end), "days": (end - start) / DAY,
            "coverage": len(pool), "recipes": sum(map(len, pool.values())), "arms": arms,
            "regime_hours": dict(Counter(regimes.values())), "intervals": intervals(arms, p)}


def verify_prefix(previous, current):
    if any(current[k] != previous[k] for k in ("protocol_sha256", "implementation_sha256")):
        raise Unavailable("protocol changed within forward version")
    before, after = previous.get("result"), current.get("result")
    if before is None:
        return
    if after is None or before["through"] > after["through"]:
        raise Unavailable("lost published forward")
    for key in ARMS:
        old, new = before["arms"][key], after["arms"][key]
        if new["daily"][:len(old["daily"])] != old["daily"]:
            raise Unavailable(f"{key}: published daily history changed")
        for pair, choices in old["weekly"].items():
            if any(new["weekly"][pair].get(t) != i for t, i in choices.items()):
                raise Unavailable(f"{key}: published rotation changed")


def forward(state, native, p):
    start = stamp(p["from"])
    source = stamp(state["end"])
    final = start + p["days"] * DAY
    end = min(final, source // DAY * DAY)
    result = None if end <= start else replay(state, native, p, start, end, "prospective")
    status = "complete" if end >= final else "running" if source >= start else "registered"
    return {"id": p["id"], "protocol_sha256": digest(p),
            "implementation_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "from": p["from"], "until": iso(final),
            "source_through": iso(source), "status": status, "result": result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("state", type=Path)
    parser.add_argument("native", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--replay-from")
    args = parser.parse_args()
    protocol = read(HERE / "protocol-v1.json")
    raw = read(args.state)
    if args.replay_from:
        result = replay(raw, args.native, protocol, stamp(args.replay_from), stamp(raw["end"]), "retrospective")
    else:
        result = forward(raw, args.native, protocol)
    args.output.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
