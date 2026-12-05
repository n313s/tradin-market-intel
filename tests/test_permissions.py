import unittest

from tradin_intel.permissions import check_permission


class PermissionTests(unittest.TestCase):
    def test_visitor_only_gets_overview(self):
        self.assertTrue(check_permission("visitor", "overview"))
        self.assertFalse(check_permission("visitor", "global_indicators"))
        self.assertFalse(check_permission("visitor", "advanced_analysis"))

    def test_starter_gets_advanced_analysis_but_not_pro_tools(self):
        self.assertTrue(check_permission("starter", "advanced_analysis"))
        self.assertFalse(check_permission("starter", "correlation_matrix"))
        self.assertFalse(check_permission("starter", "full_export"))

    def test_pro_gets_analysis_tools_but_not_elite_export(self):
        self.assertTrue(check_permission("pro", "correlation_matrix"))
        self.assertTrue(check_permission("pro", "scenario_simulation"))
        self.assertFalse(check_permission("pro", "full_export"))

    def test_elite_gets_full_exports_and_reports(self):
        self.assertTrue(check_permission("elite", "full_export"))
        self.assertTrue(check_permission("elite", "reports"))

    def test_unknown_tier_and_feature_fail_closed(self):
        self.assertFalse(check_permission("unknown", "overview"))
        self.assertFalse(check_permission("admin", "not-a-feature"))


if __name__ == "__main__":
    unittest.main()
