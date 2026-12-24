import numpy as np
from hedge_replay import conditioned, oi_score
from oi_source import END, GRID, HOUR, START, align


def test_oi_signal_uses_a_lagged_print_and_is_invariant_to_future_revisions():
    rng = np.random.default_rng(8)
    oi = np.exp(np.cumsum(rng.normal(0, 0.002, 900)))
    hour = 800
    earlier = oi_score(oi)
    changed = oi.copy()
    changed[hour:] *= 5
    updated = oi_score(changed)
    np.testing.assert_array_equal(earlier[:hour + 1], updated[:hour + 1])
    assert earlier[hour + 1] != updated[hour + 1]


def test_filter_reverses_on_unwind_and_follows_when_oi_builds():
    score = np.array([0.0, -0.75, 0.75, np.nan])
    events = [(2, 14, 1), (3, 15, 1), (4, 16, -1)]
    unwind, _ = conditioned(events, score, "unwind")
    build, details = conditioned(events, score, "build")
    assert unwind == [(2, 14, 1)]
    assert build == [(3, 15, -1)]
    assert details[-1][-2:] == [None, 0]


def test_missing_oi_remains_unknown():
    data = align([(START, "100"), (GRID[0], "102"), (GRID[2], "104"), (END - HOUR, "99")])
    assert data[0] == 102
    assert np.isnan(data[1])
    assert data[2] == 104
    assert data[-2] == 99
