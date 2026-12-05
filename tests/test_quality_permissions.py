import unittest
from tradin_intel.quality import get_data_quality_score, get_layout_config, format_price_ar, validate_tick
from tradin_intel.permissions import check_permission


class QualityTests(unittest.TestCase):
    def test_good_quality_requires_two_sources_and_consensus(self):
        result = get_data_quality_score({
            "quote_age_ms": 100, "history_seconds": 90, "active_groups": 2,
            "agreement_index": 95, "spread_bps": 1,
        })
        self.assertGreater(result["score"], 80)
        self.assertEqual(result["status"], "GOOD")

    def test_missing_spread_lowers_quality(self):
        result = get_data_quality_score({
            "quote_age_ms": 100, "history_seconds": 90, "active_groups": 2,
            "agreement_index": 95,
        })
        self.assertLess(result["score"], 90)

    def test_tick_validation_rejects_future_and_invalid_price(self):
        self.assertFalse(validate_tick(-1, 100, now=100)[0])
        self.assertFalse(validate_tick(1, 105, now=100)[0])
        self.assertTrue(validate_tick(1, 100, now=100)[0])

    def test_responsive_breakpoints(self):
        self.assertEqual(get_layout_config(360)["columns"], 1)
        self.assertEqual(get_layout_config(768)["columns"], 2)
        self.assertEqual(get_layout_config(1440)["columns"], 3)
        self.assertEqual(get_layout_config(2560)["columns"], 4)

    def test_latin_price_formatting(self):
        self.assertEqual(format_price_ar(1234.5, "USD", 2), "1,234.50 USD")

    def test_permission_defaults_fail_closed(self):
        self.assertTrue(check_permission("visitor", "overview"))
        self.assertFalse(check_permission("visitor", "advanced_analysis"))
        self.assertTrue(check_permission("pro", "scenario_simulation"))
        self.assertFalse(check_permission("starter", "scenario_simulation"))
        self.assertFalse(check_permission("elite", "unknown_feature"))


if __name__ == "__main__":
    unittest.main()
