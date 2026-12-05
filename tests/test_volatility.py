import unittest
from collections import deque

from tradin_intel.analytics import _volatility_60s_bps
from tradin_intel.models import Tick


class VolatilitySamplingTests(unittest.TestCase):
    def test_contiguous_second_bars_produce_volatility(self):
        history = deque()
        price = 100.0
        for second in range(60):
            price *= 1.0001 if second % 2 else 0.9999
            history.append(Tick("TEST", "feed", float(second), last=price))
        value = _volatility_60s_bps(history, now=60.0)
        self.assertIsNotNone(value)
        self.assertGreater(value, 0.0)

    def test_gapped_bars_do_not_masquerade_as_one_second_returns(self):
        history = deque()
        price = 100.0
        for second in range(0, 60, 3):
            price *= 1.0003 if second % 2 else 0.9997
            history.append(Tick("TEST", "feed", float(second), last=price))
        self.assertIsNone(_volatility_60s_bps(history, now=60.0))

    def test_incomplete_recent_window_fails_closed(self):
        history = deque(Tick("TEST", "feed", float(second), last=100.0 + second * 0.01)
                        for second in range(30, 60))
        self.assertIsNone(_volatility_60s_bps(history, now=60.0))


if __name__ == "__main__":
    unittest.main()
