

def test_equal_margin_one_wallet_free_stake_and_liquidity():
    """Owner, 07.12.2026: 1/N of the wallet, never above the free stake, the position ≤ the liquidity cap."""
    from aitrader.riskcore import hour_turnover, stake_for_equal_margin
    assert stake_for_equal_margin(12_000, 12, None, 5_000) == 1_000                     # 1/N
    assert stake_for_equal_margin(12_000, 12, None, 400) == 400                          # free stake left
    assert stake_for_equal_margin(12_000, 12, None, 5_000, leverage=2, max_notional=1_200) == 600   # liquidity: 1 200 / 2x
    assert stake_for_equal_margin(12_000, 12, 50, 5_000, leverage=2, max_notional=80) == 0        # below the minimum: skip
    assert stake_for_equal_margin(12_000, 12, None, 5_000, leverage=2, max_notional=None) == 1_000
    assert hour_turnover([10, 20, 30, 40, 50], [1, 1, 2, 2, 2], 4) == 20 + 60 + 80 + 100
    assert hour_turnover([10], [1], 4) is None
