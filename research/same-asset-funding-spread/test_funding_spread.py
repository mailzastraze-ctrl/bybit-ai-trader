from decimal import Decimal

from funding_spread import FUND, START, WEEK, decision, leg_week


def test_only_strictly_interior_settlements_are_counted():
    week = {t: Decimal("0.0001") for t in range(START, START + WEEK, FUND)}
    week[START] = Decimal("0.99")
    week[START + WEEK] = Decimal("0.99")
    assert leg_week(week, START) == (Decimal("0.0020"), [])
    del week[START + FUND]
    assert leg_week(week, START)[1]


def test_four_complete_consistent_weeks_are_required_to_trade():
    rich = Decimal("0.004")
    assert decision([rich] * 4) == (1, rich)
    assert decision([-rich] * 4) == (-1, rich)
    assert decision([rich, rich, rich, -rich]) == (0, Decimal(0))
    assert decision([rich, rich, None, rich]) == (0, None)
    assert decision([rich, rich, rich, Decimal("0.0034")]) == (0, Decimal("0.0034"))
