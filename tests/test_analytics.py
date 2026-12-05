import unittest

from tradin_intel.analytics import SignalEngine
from tradin_intel.models import Tick


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.engine = SignalEngine(
            symbols=[{"canonical": "TEST", "asset_class": "test", "compare_prices": True}],
            source_weights={"feed_a": 1.0, "feed_b": 1.0},
            source_priority=["feed_a", "feed_b"],
            stale_after=20,
            minimum_history=10,
        )

    def test_tick_rejected_for_unknown_symbol(self):
        result = self.engine.ingest(Tick("OTHER", "feed_a", 100.0, last=10.0))
        self.assertIsNone(result)

    def test_no_live_data_snapshot(self):
        result = self.engine.snapshot("TEST", now=100.0)
        self.assertEqual(result["signal"], "NO_LIVE_DATA")
        self.assertEqual(result["active_sources"], 0)

    def test_uptrend_creates_bullish_pressure(self):
        # A synthetic monotonic test stream, not market data.
        for i in range(40):
            t = 100.0 + i
            price = 100.0 + i * 0.10
            self.engine.ingest(Tick("TEST", "feed_a", t, event_ts=t, last=price))
            self.engine.ingest(Tick("TEST", "feed_b", t + 0.001, event_ts=t, last=price * 1.00001))
        result = self.engine.snapshot("TEST", now=140.0)
        self.assertEqual(result["signal"], "BULLISH_PRESSURE")
        self.assertGreater(result["directional_score"], 25)
        self.assertGreaterEqual(result["agreement_index"], 60)

    def test_stale_source_is_excluded(self):
        self.engine.ingest(Tick("TEST", "feed_a", 100.0, event_ts=100.0, last=100.0))
        result = self.engine.snapshot("TEST", now=130.0)
        self.assertEqual(result["active_sources"], 0)

    def test_duplicate_sources_in_same_group_do_not_inflate_consensus(self):
        engine = SignalEngine(
            symbols=[{"canonical": "TEST", "asset_class": "test"}],
            source_weights={"a1": 1.0, "a2": 1.0, "b": 1.0},
            source_priority=["a1", "a2", "b"],
            source_groups={"a1": "vendor_a", "a2": "vendor_a", "b": "vendor_b"},
            stale_after=20, minimum_history=10,
        )
        for i in range(40):
            t = 100.0 + i
            p = 100.0 + i * 0.1
            engine.ingest(Tick("TEST", "a1", t, last=p))
            engine.ingest(Tick("TEST", "a2", t + 0.001, last=p * 1.00001))
            engine.ingest(Tick("TEST", "b", t + 0.002, last=p * 1.00002))
        result = engine.snapshot("TEST", now=140.0)
        self.assertEqual(result["active_sources"], 3)
        self.assertEqual(result["active_groups"], 2)

    def test_neutral_provider_does_not_count_as_directional_confirmation(self):
        engine = SignalEngine(
            symbols=[{"canonical": "TEST", "asset_class": "test"}],
            source_weights={"feed_a": 1.0, "feed_b": 1.0},
            source_priority=["feed_a", "feed_b"],
            source_groups={"feed_a": "vendor_a", "feed_b": "vendor_b"},
            stale_after=20, minimum_history=10,
        )
        for i in range(40):
            t = 200.0 + i
            # Strong upward movement on feed A; flat price on feed B.
            engine.ingest(Tick("TEST", "feed_a", t, last=100.0 + i * 0.2))
            engine.ingest(Tick("TEST", "feed_b", t + 0.001, last=100.0))
        result = engine.snapshot("TEST", now=240.0)
        self.assertEqual(result["active_groups"], 2)
        self.assertEqual(result["directional_groups"], 1)
        self.assertEqual(result["aligned_groups"], 1)
        self.assertLess(result["agreement_index"], 65)
        self.assertEqual(result["signal"], "SOURCE_DISAGREEMENT")

    def test_single_source_is_not_reported_as_source_consensus(self):
        engine = SignalEngine(
            symbols=[{"canonical": "TEST", "asset_class": "test"}],
            source_weights={"feed_a": 1.0}, source_priority=["feed_a"],
            stale_after=20, minimum_history=10,
        )
        for i in range(40):
            t = 300.0 + i
            engine.ingest(Tick("TEST", "feed_a", t, last=100.0 + i * 0.2))
        result = engine.snapshot("TEST", now=340.0)
        self.assertEqual(result["active_groups"], 1)
        self.assertEqual(result["agreement_index"], 0.0)


if __name__ == "__main__":
    unittest.main()
