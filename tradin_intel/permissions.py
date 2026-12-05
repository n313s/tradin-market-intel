from __future__ import annotations

TIERS = ("visitor", "free", "starter", "pro", "elite", "admin")

FEATURES = {
    "overview": {"visitor", "free", "starter", "pro", "elite", "admin"},
    "global_indicators": {"free", "starter", "pro", "elite", "admin"},
    "limited_export": {"free", "starter", "pro", "elite", "admin"},
    "advanced_analysis": {"starter", "pro", "elite", "admin"},
    "interpretation": {"starter", "pro", "elite", "admin"},
    "correlation_matrix": {"pro", "elite", "admin"},
    "scenario_simulation": {"pro", "elite", "admin"},
    "alerts": {"pro", "elite", "admin"},
    "out_of_sample_testing": {"pro", "elite", "admin"},
    "full_export": {"elite", "admin"},
    "reports": {"elite", "admin"},
    "membership_admin": {"admin"},
    "user_management": {"admin"},
}


def check_permission(user_tier: str, feature: str) -> bool:
    """Server-side entitlement decision. Unknown features fail closed."""
    tier = str(user_tier or "visitor").strip().lower()
    allowed = FEATURES.get(str(feature or "").strip().lower(), set())
    return tier in allowed
