from copy import deepcopy

import pytest
from forward import (
    ARMS,
    BTC,
    DAY,
    HERE,
    HOUR,
    RECIPE_FIELDS,
    Unavailable,
    choose,
    digest,
    forward,
    iso,
    read,
    stamp,
    stress_return,
    verify_prefix,
)

PAIR = "TEST/USDT:USDT"


def trade(entry, exit_, pnl, *, direction=-1):
    return {"coin": PAIR, "entry": entry, "exit": exit_, "dir": direction, "reason": "signal/time",
            "entryPrice": 100, "exitPrice": 100 - pnl, "qty": 1.0, "pnl": pnl,
            "entryFee": .055, "exitFee": .055, "funding": -.01}


def fixture(tmp_path, days, *, alter_future=False, gap=False):
    import json

    policy = read(HERE / "protocol-v1.json")
    start = stamp(policy["from"])
    end = start + days * DAY
    hist = [trade(start + DAY, start + DAY + HOUR, 1), trade(start + 2*DAY, start + 2*DAY + HOUR, 2),
            trade(start + 7*DAY, start + 7*DAY + HOUR, -10 if alter_future else 3)]
    rows = []
    for i, ledger in enumerate(([trade(start + DAY, start + 2*DAY, -1, direction=1)], hist)):
        past = [t for t in ledger if t["exit"] < end]
        rows.append({"id": "r" + str(i), "pair": PAIR, "group": "C", "rank": i, "strategy": "test",
                     "timeframe": "1h", "params": {}, "exits": {}, "frozen": iso(start - DAY), "evidence": {},
                     "through": iso(end), "trade_history": past, "fwd": {"n": len(past), "open": 0}})
    policy["cohort"] = {PAIR: [{k: r[k] for k in ("id", "group", "rank")} |
                              {"sha256": digest({k: r[k] for k in RECIPE_FIELDS})} for r in rows]}
    begin = start - 8*DAY
    dates = list(range(begin, end, HOUR))
    for pair, rising in ((PAIR, False), (BTC, True)):
        prefix = pair.replace("/", "_").replace(":", "_") + "__"
        prices = [100 * (1.0005 ** i if rising else 1) for i in range(len(dates))]
        times = dates[:-1] if gap and pair == BTC else dates
        doc = {"t": times, "o": prices, "c": prices}
        (tmp_path / (prefix + "1h.json")).write_text(json.dumps(doc))
        (tmp_path / (prefix + "funding.json")).write_text(json.dumps({"t": dates[::8], "r": [0] * len(dates[::8])}))
    return {"end": iso(end), "strategies": rows}, policy


def test_paired_arms_and_immutable_prefix(tmp_path):
    first, policy = fixture(tmp_path, 7)
    registered = forward(first, tmp_path, policy)
    second, _ = fixture(tmp_path, 9)
    observed = forward(second, tmp_path, policy)
    verify_prefix(registered, observed)
    arms = observed["result"]["arms"]
    assert set(arms) == set(ARMS)
    assert arms["rotation"]["metrics"]["switches"] == 1
    assert arms["rotation"]["metrics"]["closed"] == 2
    assert arms["both"]["metrics"]["blocked"] == 1
    assert arms["both"]["metrics"]["closed"] == 1
    assert arms["cash"]["metrics"]["ret"] == 0
    assert arms["cash"]["metrics"]["pf"] is None
    assert observed["result"]["intervals"] == {}
    changed, _ = fixture(tmp_path, 9, alter_future=True)
    later = forward(changed, tmp_path, policy)
    assert observed["result"]["arms"]["rotation"]["weekly"] == later["result"]["arms"]["rotation"]["weekly"]
    assert later["result"]["arms"]["rotation"]["metrics"]["ret"] < arms["rotation"]["metrics"]["ret"]
    broken = deepcopy(observed)
    broken["result"]["arms"]["rotation"]["daily"][1][1]["ret"] = 0.9
    with pytest.raises(Unavailable, match="published daily history changed"):
        verify_prefix(observed, broken)
    revised = deepcopy(policy)
    revised["minimum_pf"] = 2
    with pytest.raises(Unavailable, match="protocol changed"):
        verify_prefix(registered, forward(second, tmp_path, revised))


def test_cutoff_cost_and_missing_market_data(tmp_path):
    p = read(HERE / "protocol-v1.json")
    t = stamp(p["from"]) + 7*DAY
    sample = trade(t - 3*HOUR, t - HOUR, 2)
    boundary = trade(t - HOUR, t, 1)
    assert choose([{}, {sample["entry"]: sample, boundary["entry"]: boundary}], t, p) == 0
    assert choose([{}, {sample["entry"]: sample, boundary["entry"]: boundary}], t + HOUR, p) == 1
    assert stress_return(sample, p) < stress_return(
        sample, p | {"fee_multiplier": 1, "slippage_multiplier": 1, "paid_funding_multiplier": 1}
    )
    source, p = fixture(tmp_path, 9, gap=True)
    with pytest.raises(Unavailable, match="hourly coverage"):
        forward(source, tmp_path, p)
