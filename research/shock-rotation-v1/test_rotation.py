import numpy as np
from rotation import event_sign, schedule


def test_joint_shock_rearms_after_calm_or_a_change_of_direction():
    z = np.array([[0, 0], [2, 2], [2, 2], [-2, -2], [-2, -2],
                  [-2, 2], [2, 2], [0, 0], [-1.5, -1.5]])
    assert event_sign(z).tolist() == [0, 1, 0, -1, 0, 0, 1, 0, -1]


def test_rotation_uses_closed_rank_and_respects_the_common_calendar():
    sign = np.zeros(90, dtype=int)
    sign[[1, 12, 35, 70]] = [1, -1, -1, 1]
    rank = np.zeros((90, 3))
    rank[[1, 12, 35, 70]] = [[-2, 0, 2], [0, 2, -2], [2, -2, 0], [-2, 2, 0]]
    positions, weights, ledger = schedule(sign, rank, 1, 80, 24)
    assert positions == [(2, 26, 1), (36, 60, 1)]
    np.testing.assert_equal(weights, [[-0.5, 0.0, 0.5], [0.5, -0.5, 0.0]])
    assert [r[2] for r in ledger["decisions"]] == ["enter", "position_open", "enter", "window_end"]
