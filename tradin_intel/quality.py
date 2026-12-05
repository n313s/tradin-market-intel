from __future__ import annotations

import math
from typing import Any


def validate_tick(price: Any, timestamp: Any, now: float | None = None,
                  max_future_seconds: float = 1.0) -> tuple[bool, str]:
    """Validate a received price/time pair without fabricating missing data."""
    import time
    now = time.time() if now is None else float(now)
    try:
        p = float(price)
        ts = float(timestamp)
    except (TypeError, ValueError):
        return False, "PRICE_OR_TIMESTAMP_MISSING"
    if not math.isfinite(p) or p <= 0:
        return False, "PRICE_NOT_FINITE_OR_POSITIVE"
    if not math.isfinite(ts) or ts <= 0:
        return False, "TIMESTAMP_NOT_FINITE_OR_POSITIVE"
    if ts > now + max_future_seconds:
        return False, "TIMESTAMP_IN_FUTURE"
    return True, "OK"


def get_data_quality_score(snapshot: dict[str, Any], stale_after_seconds: float = 12.0,
                            minimum_history_seconds: float = 60.0, max_spread_bps: float = 20.0) -> dict[str, Any]:
    """Transparent 0-100 diagnostic score; not a probability or a trade signal."""
    try:
        age_ms = float(snapshot.get("quote_age_ms"))
        history = float(snapshot.get("history_seconds", 0))
        groups = int(snapshot.get("active_groups", 0))
        agreement = float(snapshot.get("agreement_index", 0))
        spread_bps = snapshot.get("spread_bps")
        spread = float(spread_bps) if spread_bps is not None else None
        spread_limit = float(max_spread_bps)
    except (TypeError, ValueError):
        return {"score": 0.0, "components": {}, "status": "UNAVAILABLE"}

    if not all(math.isfinite(x) for x in (age_ms, history, agreement)):
        return {"score": 0.0, "components": {}, "status": "INVALID"}

    freshness = max(0.0, min(100.0, 100.0 * (1.0 - age_ms / max(1.0, stale_after_seconds * 1000.0))))
    history_score = max(0.0, min(100.0, 100.0 * history / max(1.0, minimum_history_seconds)))
    diversity = 100.0 if groups >= 2 else (50.0 if groups == 1 else 0.0)
    consensus = max(0.0, min(100.0, agreement))
    if spread is None or not math.isfinite(spread) or spread < 0 or not math.isfinite(spread_limit) or spread_limit <= 0:
        spread_score = 0.0
    else:
        spread_score = max(0.0, min(100.0, 100.0 * (1.0 - spread / spread_limit)))

    components = {
        "freshness": round(freshness, 2),
        "history": round(history_score, 2),
        "source_diversity": round(diversity, 2),
        "consensus": round(consensus, 2),
        "spread": round(spread_score, 2),
    }
    score = (
        0.25 * freshness + 0.20 * history_score + 0.20 * diversity
        + 0.25 * consensus + 0.10 * spread_score
    )
    status = "GOOD" if score >= 80 else ("DEGRADED" if score >= 55 else "POOR")
    return {"score": round(score, 2), "components": components, "status": status}


def get_layout_config(viewport_width: int) -> dict[str, Any]:
    """Breakpoint policy used by responsive dashboard presentation."""
    width = max(0, int(viewport_width))
    if width < 768:
        return {"columns": 1, "sidebar_mode": "collapsed", "chart_mode": "2d"}
    if width < 1024:
        return {"columns": 2, "sidebar_mode": "collapsed", "chart_mode": "2d"}
    if width < 1440:
        return {"columns": 2, "sidebar_mode": "expanded", "chart_mode": "3d"}
    if width < 2560:
        return {"columns": 3, "sidebar_mode": "expanded", "chart_mode": "3d"}
    return {"columns": 4, "sidebar_mode": "expanded", "chart_mode": "3d"}


def format_price_ar(value: Any, currency: str = "", digits: int = 5) -> str:
    """Format a numeric price with Latin digits inside an RTL interface."""
    try:
        number = float(value)
        if not math.isfinite(number):
            return "—"
        formatted = f"{number:,.{max(0, min(10, int(digits)))}f}"
        return f"{formatted} {currency}".strip()
    except (TypeError, ValueError):
        return "—"
