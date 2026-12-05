import os
import tempfile
import unittest

from backtest import evaluate_horizon, wilson_interval
from tradin_intel.models import Tick
from tradin_intel.storage import Store


class StorageBacktestTests(unittest.TestCase):
    def test_store_persists_ticks_and_compact_signal_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "test.db")
            store = Store(db)
            store.insert_tick(Tick("EURUSD", "mt5", 100.0, 100.0, bid=1.1, ask=1.1002))
            payload = {
                "signal": "BULLISH_PRESSURE", "directional_score": 45,
                "agreement_index": 80, "reference_price": 1.1001,
                "bid": 1.1, "ask": 1.1002,
                "reference_source": "mt5", "active_sources": 2,
                "features": {"directional_score": 45.0, "active_groups": 2},
            }
            store.save_signal("EURUSD", 100.0, payload)
            store.close()

            import sqlite3
            conn = sqlite3.connect(db)
            try:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM ticks").fetchone()[0], 1)
                row = conn.execute("SELECT reference_bid, reference_ask, features_json FROM signal_history").fetchone()
                self.assertEqual(row[:2], (1.1, 1.1002))
                self.assertIn("directional_score", row[2])
            finally:
                conn.close()

    def test_backtest_uses_executable_sides_for_long(self):
        signals = [{
            "signal": "BULLISH_PRESSURE", "updated_ts": 100.0,
            "reference_source": "mt5", "reference_price": 100.05,
            "reference_bid": 100.0, "reference_ask": 100.1,
        }]
        tick_map = {"mt5": [
            {"received_ts": 130.0, "price": 101.0, "bid": 100.9, "ask": 101.1}
        ]}
        result = evaluate_horizon(signals, tick_map, 30)
        self.assertEqual(result["samples"], 1)
        self.assertGreater(result["mean_net_forward_bps"], 0)

    def test_wilson_interval_is_bounded(self):
        lo, hi = wilson_interval(8, 10)
        self.assertGreaterEqual(lo, 0)
        self.assertLessEqual(hi, 1)
        self.assertLess(lo, hi)


if __name__ == "__main__":
    unittest.main()
