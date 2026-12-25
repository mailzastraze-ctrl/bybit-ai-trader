"""Check archived equity input timing and backwards-compatible strict replay."""

import numpy as np
from history import panel, registered, settings
from sources import MINUTE, Series, exchange_schedule


def test_sparse_sector_never_invents_a_fresh_observation():
    schedule = exchange_schedule("2026-07-22", "2026-07-23")
    day, start, end = schedule[0]
    trades = [[t, 100, 101, 99, 100, 10, 1000] for t in range(start, end, MINUTE)]
    missing = 9
    sector = [[t, 100, 101, 99, 100] for i, t in enumerate(range(start, end, 5 * MINUTE)) if i != missing]
    feed = {"sessions": {day: {"open_ms": start, "close_ms": end, "trade": trades, "mark": trades, "sector": sector}},
            "funding": []}
    protocol = registered()
    protocol["calendar"] = settings(schedule, day, "2026-07-23", [], True, True)
    protocol["inputs"]["scheduled_funding_hours_utc"] = []
    rows, excluded = panel(feed, protocol)
    assert len(rows) == 1 and not excluded
    assert rows[0].bars is rows[0].marks
    assert (missing + 1) * 5 * MINUTE not in rows[0].sector
    assert (missing + 7) * 5 * MINUTE not in rows[0].sector
    assert (missing + 2) * 5 * MINUTE in rows[0].sector
    protocol["calendar"]["allow_sparse_sector"] = False
    rows, excluded = panel(feed, protocol)
    assert not rows and excluded == {day: ["sector"]}


def test_five_minute_sector_close_requires_a_real_recent_minute():
    series = Series.__new__(Series)
    series.t = np.array([0, 3 * MINUTE, 5 * MINUTE, 7 * MINUTE, 10 * MINUTE, 14 * MINUTE])
    series.values = np.array([[p, p, p, p, 10] for p in range(100, 106)], dtype=float)
    buckets = series.sector_bars(0, 15 * MINUTE)
    assert [row[0] for row in buckets] == [0, 10 * MINUTE]
    assert [row[4] for row in buckets] == [101, 105]


def test_reverse_split_adjustment_recovers_price_units_before_each_split():
    schedule = [
        ("2021-07-19", 0, MINUTE), ("2021-07-20", 2 * MINUTE, 3 * MINUTE),
        ("2024-06-07", 4 * MINUTE, 5 * MINUTE), ("2024-06-10", 6 * MINUTE, 7 * MINUTE),
    ]
    series = Series.__new__(Series)
    series.t = np.array([0, 2 * MINUTE, 4 * MINUTE, 6 * MINUTE])
    series.values = np.array([[100, 101, 99, 100, 10] for _ in range(4)], dtype=float)
    series.split_checks = {}
    series.undo_split_adjustment(schedule)
    assert series.values[:, 0].tolist() == [4000, 1000, 1000, 100]
    assert series.values[:, 4].tolist() == [10] * 4
