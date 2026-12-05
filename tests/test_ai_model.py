import os
import tempfile
import unittest

from tradin_intel.ai_model import build_training_rows, FEATURES
from tradin_intel.models import Tick
from tradin_intel.storage import Store


class AIModelDataTests(unittest.TestCase):
    def test_training_labels_use_executable_sides_and_features(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "model.db")
            store = Store(db)
            feature_values = {name: 0.0 for name in FEATURES}
            feature_values.update({"directional_score": 25.0, "active_groups": 2})
            # Signal at 100; long would enter at 100.02 and exit at future Bid 100.20.
            store.insert_tick(Tick("TEST", "mt5", 100.0, 100.0, bid=100.0, ask=100.02))
            store.save_signal("TEST", 100.0, {
                "signal": "BULLISH_PRESSURE", "directional_score": 25,
                "agreement_index": 75, "reference_price": 100.01,
                "bid": 100.0, "ask": 100.02, "reference_source": "mt5",
                "active_sources": 2, "features": feature_values,
            })
            store.insert_tick(Tick("TEST", "mt5", 110.0, 110.0, bid=100.20, ask=100.22))
            store.flush()
            store.close()
            X, y, times = build_training_rows(db, "TEST", 10, cost_bps=0, min_edge_bps=1)
            self.assertEqual(X.shape, (1, len(FEATURES)))
            self.assertEqual(y.tolist(), [1])
            self.assertEqual(times, [100.0])


if __name__ == "__main__":
    unittest.main()
