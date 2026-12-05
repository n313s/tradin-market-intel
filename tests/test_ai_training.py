import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tradin_intel.ai_model import FEATURES, train_one


class AITrainingTests(unittest.TestCase):
    def test_chronological_training_and_validation_pipeline_runs(self):
        # Synthetic data only tests model plumbing; it is not evidence of market predictability.
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "synthetic.db"
            conn = sqlite3.connect(db)
            conn.executescript("""
                CREATE TABLE signal_history (
                    symbol TEXT, updated_ts REAL, reference_bid REAL, reference_ask REAL,
                    reference_source TEXT, features_json TEXT
                );
                CREATE TABLE ticks (
                    symbol TEXT, source TEXT, received_ts REAL, bid REAL, ask REAL
                );
            """)
            for i in range(620):
                label = (-1, 0, 1)[i % 3]
                ts = 1000.0 + i * 40.0
                features = {name: 0.0 for name in FEATURES}
                features.update({
                    "directional_score": label * 75.0 + (i % 5 - 2),
                    "agreement_index": 80.0 if label else 50.0,
                    "conviction_index": 60.0 if label else 10.0,
                    "return_30s_bps": label * 4.0,
                    "return_180s_bps": label * 8.0,
                    "ema_gap_bps": label * 3.0,
                    "rsi_14": 50.0 + label * 20.0,
                    "volatility_60s_bps": 1.0,
                    "active_groups": 2.0,
                    "quote_age_ms": 100.0,
                    "spread_bps": 0.5,
                })
                conn.execute("INSERT INTO signal_history VALUES(?,?,?,?,?,?)",
                             ("TEST", ts, 100.0, 100.001, "mt5", json.dumps(features)))
                conn.execute("INSERT INTO ticks VALUES(?,?,?,?,?)",
                             ("TEST", "mt5", ts, 100.0, 100.001))
                if label > 0:
                    future_bid, future_ask = 100.10, 100.101
                elif label < 0:
                    future_bid, future_ask = 99.899, 99.900
                else:
                    future_bid, future_ask = 100.000, 100.001
                conn.execute("INSERT INTO ticks VALUES(?,?,?,?,?)",
                             ("TEST", "mt5", ts + 30, future_bid, future_ask))
            conn.commit()
            conn.close()
            result = train_one(db, "TEST", 30, model_dir=Path(tmp) / "models",
                               cost_bps=0.0, min_samples=500, min_edge_bps=1.0)
            self.assertIn(result.status, {"APPROVED", "REJECTED"})
            self.assertEqual(result.samples, 620)
            self.assertGreaterEqual(result.holdout_samples, 100)


if __name__ == "__main__":
    unittest.main()
