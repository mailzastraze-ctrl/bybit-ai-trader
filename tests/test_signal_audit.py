"""Execution audit tests; no orders, wallets, or live calls."""
from datetime import UTC, datetime, timedelta

from aitrader import observe, signal_audit
from aitrader.util import iso

NOW = datetime(2026, 12, 22, 3, tzinfo=UTC)
PAIR = "MNT/USDT:USDT"
CLOSE = NOW - timedelta(hours=2)
TAG = "strategy"


def frame(*signals, source="exchange"):
    return {PAIR: {"columns": ["date", "enter_long", "enter_short", "enter_tag"],
                   "data": [[iso(c - timedelta(minutes=15)), int(s == "long"), int(s == "short"), TAG]
                            for c, s in signals], "source": source}}


def trade(id=7, side=False, opened=CLOSE + timedelta(minutes=20), closed=CLOSE + timedelta(minutes=30)):
    return {"trade_id": id, "pair": PAIR, "enter_tag": TAG, "is_short": side,
            "open_date": iso(opened), "close_date": iso(closed) if closed else None}


def check(f, trades, prior=None):
    records = []
    result = observe.signal_check(f, trades, NOW - timedelta(days=1), NOW,
                                  records=records, prior_ledger=prior if prior is not None else {})
    return result, records


def test_unique_directional_claim_and_duplicates():
    f = frame((CLOSE, "long"), (CLOSE, "long"), (CLOSE + timedelta(minutes=15), "long"),
              (CLOSE + timedelta(minutes=15), "short"))
    r, rows = check(f, [trade(), trade()])
    assert r["signals"] == 3 and r["taken"] == 1
    taken = next(x for x in rows if x["v"] == "taken")
    assert taken["side"] == "long" and taken["trade_id"] == "7" and taken["delay_s"] == 300
    assert taken["candidates"] == 2
    assert next(x for x in rows if x["side"] == "short")["v"] != "taken"


def test_unknown_identity_and_known_opposite_side():
    f = frame((CLOSE, "long"))
    assert check(f, [trade(side=True)])[0]["missed"] == 1
    assert check(f, [trade(side=None)])[0]["unknown"] == 1
    assert check(f, [trade(id=None)])[0]["unknown"] == 1
    assert check(frame((CLOSE, "long"), source="bot"), [])[0]["unknown"] == 1
    assert check(f, [trade(opened=CLOSE-timedelta(days=3), closed=None)])[0]["busy"] == 1


def test_archive_preserves_claim_after_rollover():
    f = frame((CLOSE, "long"))
    r, rows = check(f, [trade()])
    assert r["taken"] == 1
    ledger, _ = observe.ledger_merge({}, rows, NOW, NOW-timedelta(days=1))
    links = signal_audit.archive_links({}, ledger)
    assert len(links) == 1
    later = frame((CLOSE + timedelta(minutes=15), "long"))
    r, _ = check(later, [trade()], links)
    assert r["taken"] == 0
    assert signal_audit.archive_links(links, {}) == links
    item = next(iter(links.values()))
    assert len(signal_audit.archive_links(links, {"other": item})) == 1


def test_exact_trade_link_not_legacy_and_basis_points():
    row = {"pair": PAIR, "strategy": TAG, "side": "long", "open": trade()["open_date"], "entry_price": 102}
    old = {"7": {"entry_signal_status": "matched", "entry_signal_evidence": iso(CLOSE)}}
    out = {"7": dict(row)}
    signal_audit.entry_evidence(out, {}, old)
    assert out["7"]["entry_signal_status"] == "legacy_unverified"
    key = f"{PAIR}|{TAG}|{iso(CLOSE)}|long"
    ledger = {key: {"pair": PAIR, "tag": TAG, "close": iso(CLOSE), "v": "taken", "trade_id": "7",
                    "entry": row["open"], "signal_reference": 100, "source": "exchange", "delay_s": 1200}}
    signal_audit.entry_evidence(out, ledger, old)
    assert out["7"]["entry_match_version"] == 2 and out["7"]["entry_signal_status"] == "matched"
    assert out["7"]["entry_reference_move_bps"] == 200
    bad = {"7": {**row, "side": "short"}}
    signal_audit.entry_evidence(bad, ledger, old)
    assert bad["7"]["entry_signal_status"] == "conflict"
    other = {"8": dict(row)}
    signal_audit.entry_evidence(other, ledger, {})
    assert other["8"]["entry_signal_status"] == "unverified"


def test_atlas_requires_native_turnover_and_contiguous_closed_data():
    from aitrader.families.atlas import FAMILY
    from aitrader.manifest import Sleeve

    # Atlas variant identity is immaterial to the transport check.
    sl = Sleeve(id="atlas-test", family=FAMILY.name, params={"atlas_variant": 0},
                pairs=["SOL/USDT:USDT"], timeframe="15m")
    step = 900_000
    end = int(NOW.timestamp() * 1000)
    rows = [[end - i * step, 100, 101, 99, 100, 1000, 123456] for i in range(1, 601)]
    coverage = {}
    observe.exchange_frames([sl], sl.pairs, NOW, fetch=lambda *a: rows, coverage=coverage)
    assert coverage[(sl.pairs[0], sl.id)] == "exchange"
    for bad in ([r[:6] for r in rows], rows[:5] + rows[6:], rows[1:]):
        coverage = {}
        assert observe.exchange_frames([sl], sl.pairs, NOW, fetch=lambda *a, bad=bad: bad, coverage=coverage) == {}
        assert coverage[(sl.pairs[0], sl.id)] == "unavailable"
