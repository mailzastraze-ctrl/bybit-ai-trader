import json
import unittest

from run import demo_row, group_rows, shadow_rows


def record(**changes):
    row = {
        "trade_id": 1,
        "pair": "TEST/USDT:USDT",
        "sleeve_id": "fixed",
        "is_short": 0,
        "open_date": "2026-12-25T10:00:00Z",
        "close_date": "2026-12-25T12:00:00Z",
        "open_rate": 10,
        "close_rate": 9.7,
        "profit_abs": -26,
        "exit_reason": "stoploss_on_exchange",
    }
    raw = changes.pop("raw", {})
    return {**row, **changes, "raw": json.dumps(raw)}


def fill(qty, average, ts, **kwargs):
    return {
        "filled": qty,
        "average": average,
        "order_filled_timestamp": ts,
        "ft_is_entry": False,
        **kwargs,
    }


class CostTests(unittest.TestCase):
    def test_weighted_split_stop_uses_trigger_and_records_the_remainder(self):
        raw = {
            "is_short": False,
            "stop_loss_abs": 10,
            "funding_fees": 0.2,
            "orders": [
                fill(25, 9.9, 1000, ft_order_side="stoploss", stop_price=9.8),
                fill(75, 9.7, 3000),
            ],
        }
        row = demo_row(record(raw=raw))
        self.assertEqual(row["reference_price"], 9.8)
        self.assertAlmostEqual(row["exit_price"], 9.75)
        self.assertAlmostEqual(row["worse_bps"], 51.020408, places=5)
        self.assertAlmostEqual(row["remainder_vwap"], 9.7)
        self.assertEqual(row["last_fill_price"], 9.7)
        self.assertEqual(row["fill_span_s"], 2)
        self.assertAlmostEqual(row["gross_price"], -25)
        self.assertAlmostEqual(row["after_haircut"], -26.5)
        self.assertIsNone(row["commissions"])

    def test_short_take_profit_improvement_and_cost_identity(self):
        raw = {
            "is_short": True,
            "take_profit_price": 99,
            "funding_fees": -0.01,
            "fee_open_cost": 0.05,
            "fee_close_cost": 0.049,
            "fee_open_currency": "USDT",
            "fee_close_currency": "USDT",
            "orders": [fill(1, 98, 1000)],
        }
        row = demo_row(
            record(
                raw=raw,
                is_short=1,
                open_rate=100,
                close_rate=98,
                profit_abs=1.891,
                exit_reason="take_profit",
            )
        )
        self.assertLess(row["worse_bps"], 0)
        self.assertAlmostEqual(row["unexplained"], 0)
        self.assertAlmostEqual(row["after_haircut"], 1.841)

    def test_missing_fill_and_archived_shadow_records(self):
        row = demo_row(record(raw={"amount": 4}))
        self.assertIsNone(row["fill_count"])
        self.assertIsNone(row["split"])
        self.assertIsNone(row["reference_price"])
        t = {
            "reason": "signal/time",
            "dir": 1,
            "entryPrice": 100,
            "exitPrice": 101,
            "qty": 1,
            "pnl": 0.9,
            "gross": 1,
            "entryFee": 0.05,
            "exitFee": 0.05,
            "funding": 0,
            "exit_details": {"trigger": "time"},
        }
        s = {
            "strategies": [
                {
                    "id": "x",
                    "pair": "TEST/USDT:USDT",
                    "group": "D",
                    "rank": 1,
                    "error": "stale",
                    "last_good": {"trade_history": [t, {**t, "reason": "end"}]},
                }
            ]
        }
        rows = list(shadow_rows(s))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["exit_type"], "time")
        self.assertEqual(rows[0]["class"], "retained")
        self.assertEqual(group_rows(rows)["all"]["ref_known"], 0)


if __name__ == "__main__":
    unittest.main()
