from __future__ import annotations

import math
import time
from typing import Any


def _round_price(value: float, digits: int) -> float:
    return round(float(value), max(0, min(10, int(digits))))


def _volume_floor(volume: float, step: float) -> float:
    if step <= 0:
        return volume
    return math.floor((volume + 1e-12) / step) * step


def _tick_round(value: float, tick_size: float, digits: int, mode: str = "nearest") -> float:
    if tick_size <= 0:
        return _round_price(value, digits)
    scaled = value / tick_size
    if mode == "down":
        units = math.floor(scaled + 1e-10)
    elif mode == "up":
        units = math.ceil(scaled - 1e-10)
    else:
        units = round(scaled)
    return _round_price(units * tick_size, digits)


def _wait(reason: str, diagnostics: dict | None = None) -> dict:
    return {
        "status": "WAIT", "action": "NO_TRADE", "reason": reason,
        "direction": "NONE", "order_type": None, "trade_style": None,
        "holding_seconds": None, "entry": None, "stop_loss": None,
        "take_profit": None, "lot": None, "risk_cash": None,
        "risk_pct": None, "reward_risk": None,
        "probability": None, "model_horizon": None,
        "manual_confirmation_required": True,
        "diagnostics": diagnostics or {},
    }



def is_trade_plan_fresh(plan: dict[str, Any], snapshot_updated_ts: float | None,
                        now: float | None = None, max_age_seconds: float = 3.0) -> bool:
    """Fail closed when a cached candidate outlives its quote or expiry window."""
    now = time.time() if now is None else float(now)
    if not isinstance(plan, dict) or plan.get("status") != "CANDIDATE":
        return False
    try:
        generated = float(plan.get("generated_ts"))
        expires = float(plan.get("expires_at"))
        snapshot_ts = float(snapshot_updated_ts)
    except (TypeError, ValueError):
        return False
    return (generated <= now + 0.5 and expires >= now
            and 0.0 <= now - snapshot_ts <= max_age_seconds
            and 0.0 <= now - generated <= max_age_seconds)

def build_trade_plan(snapshot: dict[str, Any], predictions: dict[int, dict[str, Any]],
                     broker_context: dict[str, Any] | None, symbol_cfg: dict[str, Any],
                     risk_fraction: float = 0.0025, min_probability: float = 0.68,
                     min_probability_margin: float = 0.18,
                     max_margin_usage: float = 0.20,
                     cost_reserve_fraction: float = 0.15) -> dict[str, Any]:
    """Build a read-only candidate. Never transmits an order."""
    diagnostics: dict[str, Any] = {
        "source_count": snapshot.get("active_sources", 0),
        "provider_groups": snapshot.get("active_groups", 0),
        "quote_age_ms": snapshot.get("quote_age_ms"),
        "agreement_index": snapshot.get("agreement_index"),
    }
    try:
        risk_fraction = float(risk_fraction)
        max_margin_usage = float(max_margin_usage)
        min_probability = float(min_probability)
        min_probability_margin = float(min_probability_margin)
    except (TypeError, ValueError):
        return _wait("INVALID_RISK_OR_MODEL_CONFIGURATION.", diagnostics)
    if (not all(math.isfinite(x) for x in
                (risk_fraction, max_margin_usage, min_probability, min_probability_margin))
            or not 0 < risk_fraction <= 0.01
            or not 0 < max_margin_usage <= 1.0
            or not 0.5 <= min_probability <= 1.0
            or not 0 <= min_probability_margin <= 1.0):
        return _wait("INVALID_RISK_OR_MODEL_CONFIGURATION.", diagnostics)
    # v2.4 fail-closed gate: never infer missing closed-candle, multi-timeframe,
    # breakout, news or macro evidence from tick-only data.
    try:
        quality_score = float(snapshot.get("data_quality_score", 0))
    except (TypeError, ValueError):
        quality_score = 0.0
    diagnostics["data_quality_score"] = quality_score
    if not math.isfinite(quality_score) or quality_score < 80:
        return _wait("DATA_QUALITY_BELOW_80.", diagnostics)
    qualification = snapshot.get("qualification")
    if not isinstance(qualification, dict):
        return _wait("RULE_BASED_CONFIRMATION_UNAVAILABLE: closed candles, EMA50/200, MACD, breakout, multi-timeframe and news checks are not integrated.", diagnostics)
    required_flags = (
        "trend_confirmed", "ema50_slope_confirmed", "macd_confirmed",
        "breakout_confirmed", "higher_timeframe_confirmed",
        "lower_timeframe_entry_confirmed", "closed_candle_confirmed",
        "news_clear", "spread_normal",
    )
    missing = [flag for flag in required_flags if qualification.get(flag) is not True]
    if missing:
        diagnostics["qualification_failures"] = missing
        return _wait("RULE_BASED_QUALIFICATION_FAILED.", diagnostics)
    if symbol_cfg.get("asset_class") in {"forex", "metal"}:
        macro = qualification.get("macro_context")
        if not isinstance(macro, dict) or macro.get("dxy_confirmed") is not True or macro.get("us10y_confirmed") is not True:
            return _wait("DXY_US10Y_MACRO_CONFIRMATION_UNAVAILABLE.", diagnostics)
    if symbol_cfg.get("asset_class") == "metal":
        macro = qualification.get("macro_context") or {}
        if macro.get("gold_context_confirmed") is not True:
            return _wait("GOLD_MACRO_CONTEXT_UNCONFIRMED.", diagnostics)
    if snapshot.get("reference_source") != "mt5":
        return _wait("NO_BROKER_QUOTE: require a current quote from the connected Tradin MT5 terminal.", diagnostics)
    if not snapshot.get("warmed_up"):
        return _wait("WARMING_UP: insufficient live price history.", diagnostics)
    if int(snapshot.get("active_groups", 0) or 0) < 2:
        return _wait("INSUFFICIENT_PROVIDER_DIVERSITY: require at least two configured provider groups.", diagnostics)
    if int(snapshot.get("directional_groups", 0) or 0) < 2:
        return _wait("INSUFFICIENT_DIRECTIONAL_CONFIRMATION: fewer than two provider groups have directional evidence.", diagnostics)
    if float(snapshot.get("agreement_index", 0) or 0) < 65:
        return _wait("SOURCE_CONSENSUS_TOO_LOW.", diagnostics)
    try:
        quote_age = float(snapshot.get("quote_age_ms"))
        event_age = snapshot.get("quote_event_age_ms")
        event_age = float(event_age) if event_age is not None else None
    except (TypeError, ValueError):
        return _wait("INVALID_BROKER_QUOTE_AGE.", diagnostics)
    if not math.isfinite(quote_age) or quote_age < 0 or quote_age > 2500:
        return _wait("BROKER_QUOTE_STALE: local quote receipt age exceeds 2500 ms.", diagnostics)
    if event_age is not None and (not math.isfinite(event_age) or event_age < 0 or event_age > 2500):
        return _wait("BROKER_MARKET_TICK_STALE: MT5 event timestamp is older than 2500 ms.", diagnostics)
    bid, ask = snapshot.get("bid"), snapshot.get("ask")
    if (not isinstance(bid, (float, int)) or not isinstance(ask, (float, int))
            or not math.isfinite(float(bid)) or not math.isfinite(float(ask))
            or bid <= 0 or ask < bid):
        return _wait("INVALID_BROKER_BID_ASK.", diagnostics)
    mid = (float(bid) + float(ask)) / 2.0
    spread_bps = (float(ask) - float(bid)) / mid * 10_000.0 if mid else None
    diagnostics["spread_bps"] = round(spread_bps, 4) if spread_bps is not None else None
    limits = {"forex": 3.0, "metal": 12.0, "crypto": 20.0, "equity": 15.0, "index_cfd": 15.0}
    max_spread = float(symbol_cfg.get("max_spread_bps", limits.get(symbol_cfg.get("asset_class"), 10.0)))
    if spread_bps is None or spread_bps > max_spread:
        return _wait(f"SPREAD_TOO_WIDE: {spread_bps:.3f} bps exceeds configured {max_spread:.3f} bps.", diagnostics)
    if not predictions:
        return _wait("NO_VALIDATED_AI_MODEL: train a model on sufficient Tradin MT5 history first.", diagnostics)

    candidates = []
    for horizon, pred in predictions.items():
        if not isinstance(pred, dict) or pred.get("model_status") != "APPROVED":
            continue
        try:
            buy_p = float(pred.get("buy_probability"))
            sell_p = float(pred.get("sell_probability"))
            hold_p = float(pred.get("hold_probability"))
            brier_value = float(pred.get("holdout_brier"))
            horizon_value = int(horizon)
        except (TypeError, ValueError):
            continue
        probabilities = (buy_p, sell_p, hold_p)
        if (not all(math.isfinite(x) and 0.0 <= x <= 1.0 for x in probabilities)
                or not 0.98 <= sum(probabilities) <= 1.02
                or not math.isfinite(brier_value) or not 0.0 <= brier_value <= 1.0
                or horizon_value <= 0):
            continue
        direction = "BUY" if buy_p > sell_p else "SELL"
        best = max(buy_p, sell_p)
        second = max(hold_p, min(buy_p, sell_p))
        margin = best - second
        quality_score = best * margin * max(0.01, 1.0 - brier_value)
        candidates.append((quality_score, best, margin, -brier_value, horizon_value,
                           direction, buy_p, sell_p, hold_p))
    if not candidates:
        return _wait("NO_APPROVED_HORIZON_MODEL.", diagnostics)
    chosen = max(candidates)
    _, best, margin, _, horizon, direction, buy_p, sell_p, hold_p = chosen
    try:
        rsi_value = float(qualification.get("rsi_14"))
        ema50_slope = float(qualification.get("ema50_slope"))
    except (TypeError, ValueError):
        return _wait("RSI_OR_EMA50_CONFIRMATION_UNAVAILABLE.", diagnostics)
    if qualification.get("trend_direction") != direction or qualification.get("confirmation_direction") != direction:
        return _wait("RULE_DIRECTION_DISAGREEMENT.", diagnostics)
    if direction == "BUY" and (not 50.0 <= rsi_value <= 65.0 or ema50_slope <= 0):
        return _wait("BUY_TREND_RSI_OR_EMA50_GATE_FAILED.", diagnostics)
    if direction == "SELL" and (not 35.0 <= rsi_value <= 50.0 or ema50_slope >= 0):
        return _wait("SELL_TREND_RSI_OR_EMA50_GATE_FAILED.", diagnostics)
    if symbol_cfg.get("asset_class") == "metal":
        macro = qualification.get("macro_context") or {}
        if macro.get("gold_context_direction") != direction:
            return _wait("GOLD_MACRO_CONTEXT_DIRECTION_MISMATCH.", diagnostics)
    diagnostics.update({"buy_probability": round(buy_p, 4), "sell_probability": round(sell_p, 4),
                        "hold_probability": round(hold_p, 4), "probability_margin": round(margin, 4)})
    if best < min_probability or margin < min_probability_margin or hold_p > 0.30:
        return _wait("MODEL_CONFIDENCE_GATE_NOT_MET.", diagnostics)
    score = float(snapshot.get("directional_score", 0) or 0)
    if (direction == "BUY" and score <= 0) or (direction == "SELL" and score >= 0):
        return _wait("MODEL_AND_MULTI_SOURCE_MOMENTUM_DISAGREE.", diagnostics)

    if not isinstance(broker_context, dict) or not broker_context.get("account") or not broker_context.get("symbols", {}).get(snapshot["symbol"]):
        return _wait("MT5_ACCOUNT_OR_SYMBOL_SPEC_UNAVAILABLE: exact lot sizing is disabled.", diagnostics)
    try:
        captured_ts = float(broker_context.get("captured_ts"))
        context_age = time.time() - captured_ts
    except (TypeError, ValueError):
        return _wait("MT5_CONTEXT_TIMESTAMP_UNAVAILABLE.", diagnostics)
    diagnostics["broker_context_age_ms"] = round(context_age * 1000.0, 1)
    if not math.isfinite(context_age) or context_age < -0.5 or context_age > 2.5:
        return _wait("MT5_ACCOUNT_CONTEXT_STALE_OR_INVALID.", diagnostics)
    account = broker_context["account"]
    spec = broker_context["symbols"][snapshot["symbol"]]
    if account.get("trade_allowed") is not True:
        return _wait("BROKER_ACCOUNT_TRADING_DISABLED.", diagnostics)
    try:
        equity = float(account.get("equity", 0) or 0)
        free_margin = float(account.get("free_margin", 0) or 0)
    except (TypeError, ValueError):
        return _wait("INVALID_ACCOUNT_EQUITY_OR_FREE_MARGIN.", diagnostics)
    if (not math.isfinite(equity) or not math.isfinite(free_margin)
            or equity <= 0 or free_margin <= 0):
        return _wait("INVALID_ACCOUNT_EQUITY_OR_FREE_MARGIN.", diagnostics)

    try:
        volatility = float(snapshot.get("volatility_60s_bps"))
    except (TypeError, ValueError):
        return _wait("VOLATILITY_ESTIMATE_UNAVAILABLE.", diagnostics)
    if not math.isfinite(volatility) or volatility <= 0:
        return _wait("VOLATILITY_ESTIMATE_UNAVAILABLE.", diagnostics)
    # Short-horizon stop distance based on measured one-second return volatility;
    # capped to avoid oversized stops during feed glitches or extreme spikes.
    try:
        min_stop_bps = float(symbol_cfg.get("min_stop_bps", 2.0 if symbol_cfg.get("asset_class") == "forex" else 8.0))
        max_stop_bps = float(symbol_cfg.get("max_stop_bps", 250.0 if symbol_cfg.get("asset_class") == "crypto" else 120.0))
    except (TypeError, ValueError):
        return _wait("INVALID_STOP_CONFIGURATION.", diagnostics)
    if (not math.isfinite(min_stop_bps) or not math.isfinite(max_stop_bps)
            or min_stop_bps <= 0 or max_stop_bps < min_stop_bps):
        return _wait("INVALID_STOP_CONFIGURATION.", diagnostics)
    stop_bps = max(min_stop_bps, 2.0 * volatility * math.sqrt(horizon), 2.2 * spread_bps)
    if not math.isfinite(stop_bps) or stop_bps > max_stop_bps:
        return _wait("VOLATILITY_TOO_HIGH_FOR_CONFIGURED_STOP_LIMIT.", diagnostics)

    try:
        trade_mode = int(spec.get("trade_mode"))
    except (TypeError, ValueError):
        return _wait("BROKER_SYMBOL_TRADE_MODE_UNAVAILABLE.", diagnostics)
    if trade_mode not in (0, 1, 2, 3, 4):
        return _wait("BROKER_SYMBOL_TRADE_MODE_INVALID.", diagnostics)
    # MetaTrader 5: 0 disabled, 1 long-only, 2 short-only, 3 close-only, 4 full.
    if direction == "BUY" and trade_mode in (0, 2, 3):
        return _wait("BROKER_SYMBOL_MODE_DOES_NOT_ALLOW_BUY.", diagnostics)
    if direction == "SELL" and trade_mode in (0, 1, 3):
        return _wait("BROKER_SYMBOL_MODE_DOES_NOT_ALLOW_SELL.", diagnostics)
    symbol_name = str(spec.get("broker_symbol", "")).strip()
    if not symbol_name:
        return _wait("BROKER_SYMBOL_NAME_UNAVAILABLE.", diagnostics)
    try:
        digits = int(spec.get("digits", 5))
        point = float(spec.get("point", 0) or 0)
        stops_level = int(spec.get("trade_stops_level", 0) or 0)
        tick_size = float(spec.get("trade_tick_size", 0.0) or 0.0)
    except (TypeError, ValueError):
        return _wait("BROKER_SYMBOL_SPEC_INVALID.", diagnostics)
    if not 0 <= digits <= 10 or not math.isfinite(point) or point <= 0:
        return _wait("BROKER_SYMBOL_POINT_INVALID.", diagnostics)
    if stops_level < 0 or not math.isfinite(tick_size) or tick_size < 0:
        return _wait("BROKER_SYMBOL_TICK_SPEC_INVALID.", diagnostics)
    entry = _tick_round(float(ask if direction == "BUY" else bid), tick_size, digits, "nearest")
    distance = max(entry * stop_bps / 10_000.0,
                   point * max(stops_level * 1.5, 2.0))
    raw_stop = entry - distance if direction == "BUY" else entry + distance
    raw_target = entry + 1.6 * distance if direction == "BUY" else entry - 1.6 * distance
    if direction == "BUY":
        stop = _tick_round(raw_stop, tick_size, digits, "down")
        target = _tick_round(raw_target, tick_size, digits, "up")
    else:
        stop = _tick_round(raw_stop, tick_size, digits, "up")
        target = _tick_round(raw_target, tick_size, digits, "down")
    if min(entry, stop, target) <= 0 or (direction == "BUY" and not stop < entry < target) or (direction == "SELL" and not target < entry < stop):
        return _wait("INVALID_ROUNDED_TRADE_LEVELS.", diagnostics)

    try:
        import MetaTrader5 as mt5
        order_type = mt5.ORDER_TYPE_BUY if direction == "BUY" else mt5.ORDER_TYPE_SELL
        # Fail closed if exposure queries fail or the terminal API is incomplete.
        positions_get = getattr(mt5, "positions_get", None)
        orders_get = getattr(mt5, "orders_get", None)
        if not callable(positions_get) or not callable(orders_get):
            return _wait("MT5_EXPOSURE_QUERY_UNAVAILABLE.", diagnostics)
        current_positions = positions_get(symbol=symbol_name)
        if current_positions is None:
            return _wait(f"MT5_POSITIONS_QUERY_FAILED: {mt5.last_error()}", diagnostics)
        if current_positions:
            return _wait("EXISTING_POSITION_REQUIRES_MANUAL_REVIEW.", diagnostics)
        pending_orders = orders_get(symbol=symbol_name)
        if pending_orders is None:
            return _wait(f"MT5_ORDERS_QUERY_FAILED: {mt5.last_error()}", diagnostics)
        if pending_orders:
            return _wait("EXISTING_PENDING_ORDER_REQUIRES_MANUAL_REVIEW.", diagnostics)
        one_lot_loss = mt5.order_calc_profit(order_type, symbol_name, 1.0, entry, stop)
        if one_lot_loss is None or not math.isfinite(float(one_lot_loss)) or float(one_lot_loss) >= 0:
            return _wait(f"MT5_ORDER_CALC_PROFIT_FAILED: {mt5.last_error()}", diagnostics)
        risk_cash_limit = equity * risk_fraction
        reserve_fraction = float(cost_reserve_fraction)
        if not math.isfinite(reserve_fraction) or not 0.0 <= reserve_fraction <= 0.50:
            return _wait("INVALID_COST_RESERVE_CONFIGURATION.", diagnostics)
        risk_for_stop = risk_cash_limit * (1.0 - reserve_fraction)
        raw_volume = risk_for_stop / abs(float(one_lot_loss))
        vol_min = float(spec.get("volume_min", 0.01))
        vol_max = float(spec.get("volume_max", 100.0))
        vol_step = float(spec.get("volume_step", 0.01))
        if (not all(math.isfinite(v) for v in (risk_cash_limit, raw_volume, vol_min, vol_max, vol_step))
                or risk_cash_limit <= 0 or raw_volume <= 0
                or vol_min <= 0 or vol_max < vol_min or vol_step <= 0):
            return _wait("BROKER_VOLUME_SPEC_OR_RISK_CALCULATION_INVALID.", diagnostics)
        volume = min(vol_max, _volume_floor(raw_volume, vol_step))
        volume = round(volume, 8)
        if volume < vol_min:
            return _wait("MINIMUM_BROKER_VOLUME_EXCEEDS_RISK_BUDGET: refusing to round lot upward.",
                         {**diagnostics, "risk_cash_limit": round(risk_cash_limit, 2),
                          "one_lot_stop_loss": round(abs(float(one_lot_loss)), 2),
                          "minimum_volume": vol_min})
        actual_loss = mt5.order_calc_profit(order_type, symbol_name, volume, entry, stop)
        if (actual_loss is None or not math.isfinite(float(actual_loss))
                or float(actual_loss) >= 0 or abs(float(actual_loss)) > risk_cash_limit * 1.005):
            return _wait("RISK_BUDGET_VALIDATION_FAILED.", diagnostics)
        margin = mt5.order_calc_margin(order_type, symbol_name, volume, entry)
        if margin is None or not math.isfinite(float(margin)) or float(margin) <= 0:
            return _wait(f"MT5_ORDER_CALC_MARGIN_FAILED: {mt5.last_error()}", diagnostics)
        if float(margin) > free_margin * max_margin_usage:
            return _wait("MARGIN_USAGE_GATE_FAILED.", {**diagnostics, "estimated_margin": round(float(margin), 2),
                                                          "free_margin": round(free_margin, 2)})
    except ImportError:
        return _wait("METATRADER5_PYTHON_PACKAGE_UNAVAILABLE.", diagnostics)
    except Exception as exc:
        return _wait(f"LOT_CALCULATION_ERROR: {type(exc).__name__}: {exc}", diagnostics)

    generated_ts = float(snapshot.get("updated_ts") or time.time())
    return {
        "status": "CANDIDATE", "action": direction, "reason": "All configured data, model, spread and risk gates passed.",
        "direction": direction, "order_type": "MARKET", "trade_style": "SCALP",
        # This is a maximum model horizon/time stop, not a guaranteed trade duration.
        "holding_seconds": horizon, "time_stop_seconds": horizon,
        "generated_ts": generated_ts, "expires_at": generated_ts + 3.0,
        "prediction_target": "NET_DIRECTION_AT_HORIZON_NOT_TRADE_WIN_PROBABILITY",
        "entry": entry, "stop_loss": stop, "take_profit": target,
        "lot": volume, "risk_cash": round(abs(float(actual_loss)), 2),
        "risk_pct": round(abs(float(actual_loss)) / equity * 100.0, 4),
        "risk_budget_cash": round(risk_cash_limit, 2),
        "cost_reserve_cash": round(max(0.0, risk_cash_limit - abs(float(actual_loss))), 2),
        "cost_reserve_fraction": reserve_fraction,
        "estimated_margin": round(float(margin), 2), "reward_risk": 1.6,
        "probability": round(best, 4), "model_horizon": horizon,
        "signal_expires_seconds": 3,
        "manual_confirmation_required": True,
        "diagnostics": diagnostics,
        "disclaimer": "A model-estimated probability, not a guarantee. Recheck live quote and levels before any manual order.",
    }
