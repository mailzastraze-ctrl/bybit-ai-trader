from types import SimpleNamespace

import pytest

from aitrader import demo_allocation as da


@pytest.mark.parametrize(("balance", "expected"), [(1000, 200), (1100, 220), (950, 190)])
def test_shared_compounding(balance, expected):
    assert da.target_margin(balance * 0.99, 0.99) == pytest.approx(expected)
    assert da.margin(balance * 0.99, 0.99, balance, balance, 5) == pytest.approx(expected)


def test_fee_reserve_and_exchange_limits():
    assert da.margin(990, 0.99, 190, 200, 5) == 190
    assert da.margin(990, 0.99, 800, 120, 5) == 120
    assert da.margin(990, 0.99, 800, 1000, 201) == 0
    assert da.margin(float("nan"), 0.99, 800, 1000, 5) == 0
    assert da.target_margin(990, 0) == 0


def test_only_five_green_desks_and_opt_in(monkeypatch):
    monkeypatch.delenv("AITRADER_FIVE_CHAMPIONS_2X", raising=False)
    assert not da.enabled()
    monkeypatch.setenv("AITRADER_FIVE_CHAMPIONS_2X", "1")
    assert da.enabled()
    assert len(da.PAIRS) == da.SLOTS == 5
    for pair in da.PAIRS:
        sleeve = SimpleNamespace(accept_entries=True, pairs=[pair], note="green exam: test")
        assert da.admitted(pair, sleeve)
        sleeve.accept_entries = False
        assert not da.admitted(pair, sleeve)
        sleeve.accept_entries = True
        sleeve.note = "unproven"
        assert not da.admitted(pair, sleeve)
    assert not da.admitted("BTC/USDT:USDT", None)
