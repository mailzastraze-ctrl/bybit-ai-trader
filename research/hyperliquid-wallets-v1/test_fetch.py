import unittest

from fetch import signal_history


class SignalHistoryTest(unittest.TestCase):
    def test_same_millisecond_uses_tape_order_and_one_net_transition(self):
        rows = [
            {"time": 10, "coin": "BTC", "tid": 200, "startPosition": "0", "side": "B", "sz": "0.1"},
            {"time": 10, "coin": "BTC", "tid": 100, "startPosition": "0.1", "side": "B", "sz": "0.2"},
            {"time": 20, "coin": "BTC", "tid": 300, "startPosition": "0.3", "side": "A", "sz": "0.3"},
        ]
        events, gaps = signal_history(rows, ["BTC"])
        self.assertEqual(events, [[10, "BTC", 1, True], [20, "BTC", 0, True]])
        self.assertFalse(gaps)

    def test_missing_fill_breaks_chain(self):
        rows = [
            {"time": 10, "coin": "BTC", "startPosition": "0", "side": "B", "sz": "0.1"},
            {"time": 20, "coin": "BTC", "startPosition": "0.3", "side": "A", "sz": "0.3"},
        ]
        _, gaps = signal_history(rows, ["BTC"])
        self.assertEqual(gaps["BTC"], 1)
