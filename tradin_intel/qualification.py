from __future__ import annotations

"""Deterministic closed-candle qualification gates for Tradin Finance v2.4.

This module evaluates evidence only. It never sends orders or invents prices.
Until real, timestamped OHLC candles and independent source quotes are wired
into the engine, the caller must omit qualification and the trade plan remains WAIT.
"""

import math
import statistics
import time
from typing import Any, Iterable


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _valid_bars(rows: Iterable[dict], now: float) -> list[dict]:
    valid = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get("closed") is not True:
            continue
        ts = _number(row.get("timestamp"))
        o, h, low, c = (_number(row.get(k)) for k in ("open", "high", "low", "close"))
        volume = _number(row.get("volume"))
        if (ts is None or ts <= 0 or ts >= now or h is None or low is None
                or o is None or c is None or h < max(o, c, low) or low > min(o, c)
                or c <= 0 or volume is None or volume < 0):
            continue
        valid.append({"timestamp": ts, "open": o, "high": h, "low": low,
                      "close": c, "volume": volume})
    valid.sort(key=lambda x: x["timestamp"])
    # A duplicated timestamp cannot count as another candle.
    deduped = {}
    for row in valid:
        deduped[row["timestamp"]] = row
    return list(deduped.values())


def _ema(values: list[float], period: int) -> float | None:
    if len(values) < period:
        return None
    alpha = 2.0 / (period + 1.0)
    result = sum(values[:period]) / period
    for value in values[period:]:
        result = alpha * value + (1.0 - alpha) * result
    return result


def _rsi(values: list[float], period: int = 14) -> float | None:
    if len(values) < period + 1:
        return None
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(0.0, x) for x in changes]
    losses = [max(0.0, -x) for x in changes]
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0:
        return 100.0 if avg_gain else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def _macd(values: list[float]) -> tuple[float | None, float | None, float | None]:
    if len(values) < 35:
        return None, None, None
    fast = _ema(values, 12)
    slow = _ema(values, 26)
    if fast is None or slow is None:
        return None, None, None
    # Build a MACD series using trailing prefixes so signal-line evidence is real.
    series = []
    for end in range(26, len(values) + 1):
        f = _ema(values[:end], 12)
        s = _ema(values[:end], 26)
        if f is not None and s is not None:
            series.append(f - s)
    signal = _ema(series, 9)
    if signal is None:
        return None, None, None
    line = series[-1]
    previous_signal = _ema(series[:-1], 9) if len(series) > 9 else None
    histogram = line - signal
    previous_histogram = (series[-2] - previous_signal
                          if previous_signal is not None else None)
    return line, signal, histogram if previous_histogram is not None else None


def _entry_direction(rows: list[dict]) -> str | None:
    closes = [x["close"] for x in rows]
    ema20 = _ema(closes, 20)
    ema20_previous = _ema(closes[:-1], 20) if len(closes) > 20 else None
    macd, signal, _ = _macd(closes)
    if None in (ema20, ema20_previous, macd, signal):
        return None
    if closes[-1] > ema20 and ema20 > ema20_previous and macd > signal:
        return "BUY"
    if closes[-1] < ema20 and ema20 < ema20_previous and macd < signal:
        return "SELL"
    return None


def _trend(rows: list[dict]) -> tuple[str | None, dict]:
    closes = [x["close"] for x in rows]
    ema50 = _ema(closes, 50)
    ema200 = _ema(closes, 200)
    ema50_prev = _ema(closes[:-1], 50) if len(closes) > 200 else None
    rsi = _rsi(closes)
    macd, signal, histogram = _macd(closes)
    if None in (ema50, ema200, ema50_prev, rsi, macd, signal, histogram):
        return None, {"reason": "INDICATOR_HISTORY_INSUFFICIENT"}
    slope_up = ema50 > ema50_prev
    slope_down = ema50 < ema50_prev
    if closes[-1] > ema200 and slope_up and 50 <= rsi <= 65 and macd > signal:
        direction = "BUY"
    elif closes[-1] < ema200 and slope_down and 35 <= rsi <= 50 and macd < signal:
        direction = "SELL"
    else:
        direction = None
    return direction, {
        "close": closes[-1], "ema50": ema50, "ema50_previous": ema50_prev,
        "ema200": ema200, "ema50_slope": ema50 - ema50_prev,
        "rsi_14": rsi, "macd": macd, "macd_signal": signal,
        "macd_histogram": histogram,
    }


def evaluate_closed_candle_qualification(
    primary_bars: Iterable[dict],
    higher_timeframe_bars: Iterable[dict],
    lower_timeframe_bars: Iterable[dict],
    source_quotes: Iterable[dict],
    *,
    now: float | None = None,
    stale_after_seconds: float = 12.0,
    price_tolerance_bps: float = 10.0,
    max_spread_bps: float = 3.0,
    data_quality_score: float = 0.0,
    news_clear: bool = False,
    macro_context: dict | None = None,
    asset_class: str = "forex",
    risk_fraction: float = 0.01,
) -> dict:
    """Return a BUY/SELL qualification only when every evidence gate passes.

    Candle dictionaries require timestamp (Unix seconds), OHLC, volume and
    closed=True. Quotes require provider, group, price, bid, ask, timestamp,
    and direction ('BUY' or 'SELL'). Distinct group names are mandatory.
    """
    now = time.time() if now is None else float(now)
    failures: list[str] = []
    try:
        quality = float(data_quality_score)
        risk = float(risk_fraction)
        tolerance = float(price_tolerance_bps)
        spread_limit = float(max_spread_bps)
        stale = float(stale_after_seconds)
    except (TypeError, ValueError):
        quality, risk, tolerance, spread_limit, stale = 0, 0, 0, 0, 0
        failures.append("INVALID_GATE_CONFIGURATION")
    if not all(math.isfinite(x) for x in (now, quality, risk, tolerance, spread_limit, stale)):
        failures.append("NON_FINITE_GATE_CONFIGURATION")
    if not 0.0 < risk <= 0.02:
        failures.append("RISK_FRACTION_MUST_BE_WITHIN_0_TO_2_PERCENT")
    if quality < 80:
        failures.append("DATA_QUALITY_BELOW_80")

    primary = _valid_bars(primary_bars, now)
    higher = _valid_bars(higher_timeframe_bars, now)
    lower = _valid_bars(lower_timeframe_bars, now)
    if len(primary) < 220 or len(higher) < 220 or len(lower) < 25:
        failures.append("CLOSED_CANDLE_HISTORY_INSUFFICIENT")
        primary_direction = higher_direction = lower_direction = None
        indicators = {}
    else:
        primary_direction, indicators = _trend(primary)
        higher_direction, higher_indicators = _trend(higher)
        lower_direction = _entry_direction(lower)
        lower_indicators = {"entry_direction": lower_direction}
        indicators["higher_timeframe"] = higher_indicators
        indicators["lower_timeframe"] = lower_indicators
        if primary_direction is None:
            failures.append("PRIMARY_TREND_OR_MOMENTUM_NOT_CONFIRMED")
        if higher_direction is None or higher_direction != primary_direction:
            failures.append("HIGHER_TIMEFRAME_DISAGREEMENT")
        if lower_direction is None or lower_direction != primary_direction:
            failures.append("LOWER_TIMEFRAME_ENTRY_NOT_CONFIRMED")

    if primary_direction and len(primary) >= 221:
        previous = primary[-21:-1]
        last = primary[-1]
        prior_resistance = max(x["high"] for x in previous)
        prior_support = min(x["low"] for x in previous)
        average_volume = statistics.fmean(x["volume"] for x in previous)
        volume_confirmed = average_volume > 0 and last["volume"] >= average_volume * 1.2
        momentum_confirmed = abs(indicators.get("macd_histogram") or 0) > 0
        if primary_direction == "BUY":
            breakout = last["close"] > prior_resistance and (volume_confirmed or momentum_confirmed)
        else:
            breakout = last["close"] < prior_support and (volume_confirmed or momentum_confirmed)
        if not breakout:
            failures.append("CLOSED_CANDLE_BREAKOUT_NOT_CONFIRMED")
        indicators.update({"prior_resistance": prior_resistance,
                           "prior_support": prior_support,
                           "volume_confirmed": volume_confirmed,
                           "breakout_confirmed": breakout})
    else:
        failures.append("BREAKOUT_EVIDENCE_UNAVAILABLE")

    quotes = [q for q in (source_quotes or []) if isinstance(q, dict)]
    live = []
    for q in quotes:
        price, bid, ask, ts = (_number(q.get(k)) for k in ("price", "bid", "ask", "timestamp"))
        if (price is None or bid is None or ask is None or ts is None or bid <= 0
                or ask < bid or price <= 0 or now - ts < -1 or now - ts > stale):
            continue
        group = str(q.get("group", "")).strip()
        direction = str(q.get("direction", "")).upper()
        if group and direction in {"BUY", "SELL"}:
            live.append({**q, "price": price, "bid": bid, "ask": ask, "timestamp": ts,
                         "group": group, "direction": direction})
    by_group = {}
    for quote in live:
        by_group.setdefault(quote["group"], quote)
    if len(by_group) < 2:
        failures.append("TWO_INDEPENDENT_LIVE_SOURCE_GROUPS_REQUIRED")
    if primary_direction and any(q["direction"] != primary_direction for q in by_group.values()):
        failures.append("SOURCE_DIRECTION_DISAGREEMENT")
    prices = [q["price"] for q in by_group.values()]
    if len(prices) >= 2:
        median = statistics.median(prices)
        divergence = ((max(prices) - min(prices)) / median * 10000) if median else math.inf
        if divergence > tolerance:
            failures.append("SOURCE_PRICE_DIVERGENCE")
    else:
        divergence = None
    spreads = [((q["ask"] - q["bid"]) / ((q["ask"] + q["bid"]) / 2) * 10000)
               for q in by_group.values()]
    if not spreads or max(spreads) > spread_limit:
        failures.append("SPREAD_ABOVE_LIMIT_OR_UNAVAILABLE")

    if news_clear is not True:
        failures.append("HIGH_IMPACT_NEWS_NOT_CLEARED")
    macro = macro_context or {}
    if asset_class in {"forex", "metal"}:
        if macro.get("dxy_confirmed") is not True or macro.get("us10y_confirmed") is not True:
            failures.append("DXY_AND_US10Y_CONTEXT_REQUIRED")
    if asset_class == "metal":
        if macro.get("gold_context_confirmed") is not True:
            failures.append("GOLD_MACRO_CONTEXT_REQUIRED")
        if primary_direction and macro.get("gold_context_direction") != primary_direction:
            failures.append("GOLD_MACRO_DIRECTION_DISAGREEMENT")

    direction = primary_direction if not failures else None
    ema_slope = indicators.get("ema50_slope")
    macro = macro_context or {}
    return {
        "status": "QUALIFIED" if direction else "WAIT",
        "direction": direction,
        # Adapter fields consumed by build_trade_plan; all are explicit booleans.
        "trend_confirmed": primary_direction is not None,
        "ema50_slope_confirmed": bool(
            ema_slope is not None and
            ((primary_direction == "BUY" and ema_slope > 0) or
             (primary_direction == "SELL" and ema_slope < 0))
        ),
        "macd_confirmed": bool(
            indicators.get("macd") is not None and indicators.get("macd_signal") is not None and
            ((primary_direction == "BUY" and indicators["macd"] > indicators["macd_signal"]) or
             (primary_direction == "SELL" and indicators["macd"] < indicators["macd_signal"]))
        ),
        "breakout_confirmed": indicators.get("breakout_confirmed") is True,
        "higher_timeframe_confirmed": higher_direction == primary_direction and primary_direction is not None,
        "lower_timeframe_entry_confirmed": lower_direction == primary_direction and primary_direction is not None,
        "closed_candle_confirmed": bool(primary and higher and lower),
        "news_clear": news_clear is True,
        "spread_normal": bool(spreads and max(spreads) <= spread_limit),
        "trend_direction": primary_direction,
        "confirmation_direction": lower_direction,
        "rsi_14": indicators.get("rsi_14"),
        "ema50_slope": ema_slope,
        "macro_context": macro,
        "reason": "ALL_RULE_GATES_PASSED" if direction else failures[0],
        "failures": failures,
        "data_quality_score": quality,
        "source_groups": sorted(by_group),
        "source_divergence_bps": round(divergence, 4) if divergence is not None else None,
        "spread_bps_max": round(max(spreads), 4) if spreads else None,
        "risk_fraction": risk,
        "indicators": indicators,
        "checks": {
            "closed_candles": bool(primary and higher and lower),
            "primary_trend": primary_direction,
            "higher_timeframe": higher_direction,
            "lower_timeframe": lower_direction,
            "news_clear": news_clear is True,
            "two_sources": len(by_group) >= 2,
        },
    }
