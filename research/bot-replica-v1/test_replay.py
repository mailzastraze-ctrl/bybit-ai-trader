import unittest
from copy import deepcopy

import pandas as pd
from engine import Replay
from paper import verify_extension
from rules import Rule, ranked_portfolio


class ReplayTest(unittest.TestCase):
    def setUp(self):
        self.now = pd.Timestamp("2025-01-01T00:00:00Z")
        self.key = ("test", "linear:ETHUSDT")

    def make(self, rule):
        return Replay(None, {"test": rule}, {"test": 1.0}, 1.0, (0.0, 0.0))

    def test_intrabar_stop_marks_move_and_cash_matches_trade(self):
        book = self.make(Rule(pd.DataFrame(), 1.0, adverse=0.045))
        book.trade(self.now, self.key, 10, 100, "entry")
        book.stop_orders(
            self.now, {"linear:ETHUSDT": 100}, {"linear:ETHUSDT": 112}, {"linear:ETHUSDT": 90}
        )
        self.assertFalse(book.positions)
        self.assertAlmostEqual(book.cash, 9955.0)
        self.assertAlmostEqual(book.trades[0]["pnl"], -45.0)
        self.assertTrue(book.trades[0]["flat"])

    def test_funding_credited_to_short_and_assigned_to_closed_cycle(self):
        book = self.make(Rule(pd.DataFrame(), 1.0))
        book.trade(self.now, self.key, -10, 100, "entry")
        book.fund({"linear:ETHUSDT": 0.001})
        book.trade(self.now, self.key, 0, 100, "exit")
        self.assertEqual(book.cash, 10001.0)
        self.assertEqual(book.trades[0]["funding"], 1.0)
        self.assertEqual(book.trades[0]["pnl"], 1.0)

    def test_collateral_and_bell_risk(self):
        book = self.make(Rule(pd.DataFrame(), 1.6, martingale=True))
        book.trade(self.now, self.key, 10, 100, "entry")
        book.trade(self.now, self.key, 0, 95, "ema_cross")
        self.assertEqual(book.series[self.key].level, 1)
        book.trade(self.now, self.key, -10, 100, "entry")
        book.trade(self.now, self.key, 0, 90, "ema_cross")
        self.assertEqual(book.series[self.key].level, 0)
        self.assertEqual(book.series[self.key].realized, 0.0)

    def test_ranked_long_short_has_zero_net_and_never_overlaps(self):
        score = pd.DataFrame([[1.0, 2.0, 3.0, 4.0]], index=[self.now], columns=list("ABCD"))
        weights = ranked_portfolio(score, 2).iloc[0]
        self.assertEqual(weights.sum(), 0.0)
        self.assertEqual(weights.abs().sum(), 1.0)
        self.assertListEqual(weights.to_list(), [-0.25, -0.25, 0.25, 0.25])

    def test_paper_update_retains_seed_and_execution_history(self):
        old = {"seeded_at_ms": 1, "observed_at_ms": 2, "through_bar_ms": 2, "accounts": {
            "one": {"next_bar": 3, "executions": [{"fill": 100}], "trades": []},
        }}
        new = deepcopy(old)
        new.update(observed_at_ms=3, through_bar_ms=3)
        new["accounts"]["one"]["executions"].append({"fill": 110})
        verify_extension(old, new)
        new["accounts"]["one"]["executions"][0]["fill"] = 99
        with self.assertRaisesRegex(ValueError, "history changed"):
            verify_extension(old, new)
