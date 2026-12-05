import unittest

from tradin_intel.visuals import build_3d_market_frame


class Market3DFrameTests(unittest.TestCase):
    def test_builds_price_momentum_volatility_coordinates(self):
        ticks = [
            {"symbol": "BTCUSDT", "received_ts": 100.0 + i * 5, "price": 100.0 + i, "source": "binance"}
            for i in range(12)
        ]
        frame = build_3d_market_frame(ticks, "BTCUSDT")
        self.assertEqual(len(frame), 12)
        self.assertIn("relative_price_bps", frame)
        self.assertIn("momentum_bps", frame)
        self.assertIn("rolling_volatility_bps", frame)
        self.assertAlmostEqual(frame["relative_price_bps"].iloc[0], 0.0)
        self.assertGreater(frame["relative_price_bps"].iloc[-1], 0.0)

    def test_filters_other_symbols_invalid_and_nonpositive_prices(self):
        ticks = [
            {"symbol": "ETHUSDT", "received_ts": i, "price": 10.0}
            for i in range(3)
        ] + [
            {"symbol": "BTCUSDT", "received_ts": 10 + i, "price": [100, -1, 102, 103][i]}
            for i in range(4)
        ] + [
            {"symbol": "BTCUSDT", "received_ts": "bad", "price": 100}
        ]
        frame = build_3d_market_frame(ticks, "BTCUSDT")
        self.assertEqual(len(frame), 3)
        self.assertTrue((frame["price"] > 0).all())

    def test_returns_empty_when_history_is_too_short(self):
        ticks = [
            {"symbol": "BTCUSDT", "received_ts": i, "price": 100 + i}
            for i in range(2)
        ]
        self.assertTrue(build_3d_market_frame(ticks, "BTCUSDT").empty)


if __name__ == "__main__":
    unittest.main()
