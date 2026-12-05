import time
import unittest

from tradin_intel.qualification import evaluate_closed_candle_qualification


class QualificationTests(unittest.TestCase):
    def test_missing_closed_candles_always_wait(self):
        result = evaluate_closed_candle_qualification(
            [], [], [], [], now=2_000_000_000, data_quality_score=100,
            news_clear=True, asset_class="crypto", risk_fraction=0.01,
        )
        self.assertEqual(result["status"], "WAIT")
        self.assertIsNone(result["direction"])
        self.assertIn("CLOSED_CANDLE_HISTORY_INSUFFICIENT", result["failures"])

    def test_one_provider_group_never_qualifies(self):
        now = time.time()
        result = evaluate_closed_candle_qualification(
            [], [], [], [{
                "provider": "feed-a", "group": "vendor-a", "price": 100,
                "bid": 99.999, "ask": 100.001, "timestamp": now, "direction": "BUY",
            }],
            now=now, data_quality_score=100, news_clear=True,
            asset_class="crypto", risk_fraction=0.01,
        )
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("TWO_INDEPENDENT_LIVE_SOURCE_GROUPS_REQUIRED", result["failures"])

    def test_stale_quotes_are_not_counted_as_sources(self):
        now = time.time()
        quotes = [
            {"provider": "a", "group": "a", "price": 100, "bid": 99.99,
             "ask": 100.01, "timestamp": now - 30, "direction": "BUY"},
            {"provider": "b", "group": "b", "price": 100, "bid": 99.99,
             "ask": 100.01, "timestamp": now - 30, "direction": "BUY"},
        ]
        result = evaluate_closed_candle_qualification(
            [], [], [], quotes, now=now, data_quality_score=100,
            news_clear=True, asset_class="crypto", risk_fraction=0.01,
        )
        self.assertEqual(result["status"], "WAIT")
        self.assertEqual(result["source_groups"], [])

    def test_risk_above_two_percent_is_rejected(self):
        result = evaluate_closed_candle_qualification(
            [], [], [], [], now=2_000_000_000, data_quality_score=100,
            news_clear=True, asset_class="crypto", risk_fraction=0.03,
        )
        self.assertIn("RISK_FRACTION_MUST_BE_WITHIN_0_TO_2_PERCENT", result["failures"])

    def test_forex_requires_dxy_and_us10y_context(self):
        result = evaluate_closed_candle_qualification(
            [], [], [], [], now=2_000_000_000, data_quality_score=100,
            news_clear=True, asset_class="forex", risk_fraction=0.01,
        )
        self.assertIn("DXY_AND_US10Y_CONTEXT_REQUIRED", result["failures"])

    def test_gold_requires_directional_macro_context(self):
        result = evaluate_closed_candle_qualification(
            [], [], [], [], now=2_000_000_000, data_quality_score=100,
            news_clear=True, asset_class="metal", risk_fraction=0.01,
        )
        self.assertIn("GOLD_MACRO_CONTEXT_REQUIRED", result["failures"])


if __name__ == "__main__":
    unittest.main()
