from __future__ import annotations

import math
import statistics
import time
from collections import defaultdict, deque

from .models import Tick
from .quality import get_data_quality_score, validate_tick


def _return_bps(history: deque[Tick], now: float, window_seconds: float) -> float | None:
    current = history[-1].price if history else None
    if current is None or current <= 0:
        return None
    target = now - window_seconds
    old = next((t.price for t in reversed(history)
                if t.received_ts <= target and t.price and t.price > 0), None)
    if old is None:
        return None
    return (current / old - 1.0) * 10_000.0


def _second_bars(history: deque[Tick], now: float, lookback: int = 240) -> list[float]:
    """One last-observation price per UTC/local epoch second; no synthetic future ticks."""
    cutoff = int(now) - lookback
    buckets: dict[int, float] = {}
    for tick in history:
        if tick.received_ts >= cutoff and tick.price is not None and tick.price > 0:
            buckets[int(tick.received_ts)] = tick.price
    return [buckets[k] for k in sorted(buckets)]


def _volatility_60s_bps(history: deque[Tick], now: float, lookback_seconds: int = 60,
                        min_coverage: float = 0.50) -> float | None:
    """Calculate one-second realized volatility only from adjacent epoch seconds."""
    start = int(now) - int(lookback_seconds)
    end = int(now)
    buckets: dict[int, float] = {}
    for tick in history:
        second = int(tick.received_ts)
        if start <= second < end and tick.price is not None and tick.price > 0:
            buckets[second] = float(tick.price)
    ordered = sorted(buckets.items())
    returns = [
        math.log(price / previous_price) * 10_000.0
        for (second, price), (previous_second, previous_price)
        in zip(ordered[1:], ordered[:-1])
        if second - previous_second == 1 and price > 0 and previous_price > 0
    ]
    expected = max(1, lookback_seconds - 1)
    required = max(30, int(expected * min_coverage))
    return statistics.pstdev(returns) if len(returns) >= required else None


def _ema(values: list[float], period: int) -> float | None:
    if len(values) < max(3, period):
        return None
    alpha = 2.0 / (period + 1.0)
    value = values[0]
    for item in values[1:]:
        value = alpha * item + (1.0 - alpha) * value
    return value


def _rsi(values: list[float], period: int = 14) -> float | None:
    if len(values) < period + 1:
        return None
    changes = [values[i] - values[i - 1] for i in range(len(values) - period, len(values))]
    gains = [max(0.0, x) for x in changes]
    losses = [max(0.0, -x) for x in changes]
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def _tanh_scaled(value: float | None, scale: float) -> float:
    if value is None:
        return 0.0
    return math.tanh(value / max(scale, 1e-9))


def _source_features(history: deque[Tick], now: float) -> dict:
    r30 = _return_bps(history, now, 30.0)
    r180 = _return_bps(history, now, 180.0)
    bars = _second_bars(history, now, 240)
    ema12 = _ema(bars[-90:], 12)
    ema36 = _ema(bars[-180:], 36)
    ema_gap = ((ema12 / ema36) - 1.0) * 10_000.0 if ema12 and ema36 and ema36 > 0 else None
    rsi = _rsi(bars[-60:], 14)
    volatility = _volatility_60s_bps(history, now)
    latest = history[-1] if history else None
    imbalance = None
    if latest and latest.bid_size is not None and latest.ask_size is not None:
        denom = latest.bid_size + latest.ask_size
        if denom > 0:
            imbalance = (latest.bid_size - latest.ask_size) / denom

    # Components are clipped to prevent an outlier from dominating the composite score.
    score = 100.0 * (
        0.30 * _tanh_scaled(r30, 8.0)
        + 0.30 * _tanh_scaled(r180, 22.0)
        + 0.25 * _tanh_scaled(ema_gap, 7.0)
        + 0.15 * _tanh_scaled((rsi - 50.0) if rsi is not None else None, 12.0)
    )
    if imbalance is not None:
        score = 0.90 * score + 10.0 * imbalance
    return {
        "return_30s_bps": r30,
        "return_180s_bps": r180,
        "ema_gap_bps": ema_gap,
        "rsi_14": rsi,
        "volatility_60s_bps": volatility,
        "book_imbalance": imbalance,
        "momentum_score": max(-100.0, min(100.0, score)),
    }


class SignalEngine:
    """Multi-provider quantitative monitor. Scores are features, not win probabilities."""

    def __init__(self, symbols: list[dict], source_weights: dict[str, float],
                 source_priority: list[str], source_groups: dict[str, str] | None = None,
                 stale_after: float = 12.0, minimum_history: float = 30.0):
        self.symbols = {s["canonical"]: s for s in symbols}
        self.source_weights = source_weights
        self.source_priority = source_priority
        self.source_groups = source_groups or {}
        self.source_rank = {name: i for i, name in enumerate(source_priority)}
        self.stale_after = stale_after
        self.minimum_history = minimum_history
        self.histories: dict[tuple[str, str], deque[Tick]] = defaultdict(lambda: deque(maxlen=12000))
        self.latest: dict[tuple[str, str], Tick] = {}
        self.last_signal: dict[str, dict] = {}

    def ingest(self, tick: Tick) -> dict | None:
        valid, _ = validate_tick(tick.price, tick.received_ts)
        if tick.symbol not in self.symbols or not valid:
            return None
        key = (tick.symbol, tick.source)
        hist = self.histories[key]
        if hist and tick.received_ts < hist[-1].received_ts:
            return None
        hist.append(tick)
        self.latest[key] = tick
        signal = self.snapshot(tick.symbol, tick.received_ts)
        self.last_signal[tick.symbol] = signal
        return signal

    def snapshot(self, symbol: str, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        cfg = self.symbols[symbol]
        candidates = []
        source_details = []
        known_sources = set(self.source_priority) | {k[1] for k in self.latest if k[0] == symbol}
        for source in sorted(known_sources):
            tick = self.latest.get((symbol, source))
            if tick is None:
                continue
            age = max(0.0, now - tick.received_ts)
            group = self.source_groups.get(source, source)
            if age > self.stale_after:
                source_details.append({"source": source, "group": group, "status": "STALE", "age_ms": round(age * 1000)})
                continue
            hist = self.histories[(symbol, source)]
            features = _source_features(hist, now)
            weight = max(0.01, float(self.source_weights.get(source, 1.0)))
            freshness = max(0.0, 1.0 - age / self.stale_after)
            effective_weight = weight * freshness
            candidates.append((source, group, tick, features, effective_weight, age, weight))
            event_latency = (tick.received_ts - tick.event_ts) * 1000 if tick.event_ts else None
            spread_bps = None
            if tick.bid is not None and tick.ask is not None and tick.bid > 0 and tick.ask >= tick.bid:
                mid = (tick.ask + tick.bid) / 2.0
                spread_bps = (tick.ask - tick.bid) / mid * 10_000.0 if mid else None
            source_details.append({
                "source": source, "group": group, "status": "LIVE",
                "age_ms": round(age * 1000),
                "event_to_receive_ms": round(event_latency, 1) if event_latency is not None and event_latency >= 0 else None,
                "spread_bps": round(spread_bps, 3) if spread_bps is not None else None,
                **{k: round(v, 3) if v is not None else None for k, v in features.items()},
                "effective_weight": round(effective_weight, 3),
            })

        # One representative feed per configured vendor/group prevents duplicate feeds
        # from the same group from manufacturing artificial consensus.
        group_best = {}
        for candidate in candidates:
            source, group = candidate[0], candidate[1]
            previous = group_best.get(group)
            rank = self.source_rank.get(source, 10_000)
            candidate_key = (candidate[4], -rank)
            previous_key = ((previous[4], -self.source_rank.get(previous[0], 10_000))
                            if previous else None)
            if previous is None or candidate_key > previous_key:
                group_best[group] = candidate
        representatives = list(group_best.values())
        total_weight = sum(c[4] for c in representatives)
        score = (sum(c[3]["momentum_score"] * c[4] for c in representatives) / total_weight
                 if total_weight else 0.0)
        direction = 1 if score > 0 else (-1 if score < 0 else 0)
        directional = [c for c in representatives if abs(c[3]["momentum_score"]) >= 5]
        # Consensus is measured against ALL live provider-group weight. Neutral feeds
        # must not disappear from the denominator and accidentally make one directional
        # provider look like unanimous confirmation.
        aligned = [c for c in directional
                   if direction and ((c[3]["momentum_score"] > 0) == (direction > 0))]
        directional_weight = sum(c[4] for c in directional)
        aligned_weight = sum(c[4] for c in aligned)
        agreement = (aligned_weight / total_weight
                     if total_weight and len(representatives) >= 2 else 0.0)

        base_weight = sum(c[6] for c in representatives)
        freshness = total_weight / base_weight if base_weight else 0.0
        diversity_factor = min(1.0, len(representatives) / 2.0)

        chosen = None
        for preferred in self.source_priority:
            chosen = next((c for c in candidates if c[0] == preferred), None)
            if chosen:
                break
        if chosen is None and candidates:
            chosen = max(candidates, key=lambda c: (c[4], -c[5]))

        divergence_bps = None
        if cfg.get("compare_prices") and len(representatives) >= 2:
            prices = [c[2].price for c in representatives if c[2].price and c[2].price > 0]
            if len(prices) >= 2:
                median = statistics.median(prices)
                divergence_bps = (max(prices) - min(prices)) / median * 10_000.0

        first_times = [self.histories[(symbol, c[0])][0].received_ts
                       for c in representatives if self.histories[(symbol, c[0])]]
        history_age = max(0.0, now - min(first_times)) if first_times else 0.0
        warmed = history_age >= self.minimum_history

        if not candidates:
            label = "NO_LIVE_DATA"
        elif not warmed:
            label = "WARMING_UP"
        elif freshness < 0.35:
            label = "LOW_DATA_QUALITY"
        elif len(representatives) == 1 and score >= 25:
            label = "SINGLE_SOURCE_BULLISH"
        elif len(representatives) == 1 and score <= -25:
            label = "SINGLE_SOURCE_BEARISH"
        elif len(representatives) >= 2 and score >= 25 and agreement >= 0.60:
            label = "BULLISH_PRESSURE"
        elif len(representatives) >= 2 and score <= -25 and agreement >= 0.60:
            label = "BEARISH_PRESSURE"
        elif len(representatives) >= 2 and abs(score) >= 25:
            label = "SOURCE_DISAGREEMENT"
        else:
            label = "NEUTRAL_OR_MIXED"

        conviction = min(100.0, abs(score) * agreement * max(0.0, min(1.0, freshness)) * diversity_factor)
        quote = chosen[2] if chosen else None

        def aggregate(feature: str):
            pairs = [(c[3][feature], c[4]) for c in representatives
                     if c[3][feature] is not None and c[4] > 0]
            denom = sum(w for _, w in pairs)
            return sum(v * w for v, w in pairs) / denom if denom else None

        vol = aggregate("volatility_60s_bps")
        risk_note = "HIGH_SHORT_TERM_VOLATILITY" if vol is not None and vol > 20 else "NORMAL_OR_UNKNOWN_VOLATILITY"
        spread = (quote.ask - quote.bid) if quote and quote.ask is not None and quote.bid is not None else None
        spread_bps = (spread / quote.price * 10_000.0) if spread is not None and quote and quote.price else None
        quote_event_age_ms = (max(0.0, now - quote.event_ts) * 1000.0
                              if quote and quote.event_ts and quote.event_ts <= now + 1.0 else None)
        features = {
            "directional_score": round(score, 3),
            "agreement_index": round(agreement * 100.0, 3),
            "conviction_index": round(conviction, 3),
            "return_30s_bps": aggregate("return_30s_bps"),
            "return_180s_bps": aggregate("return_180s_bps"),
            "ema_gap_bps": aggregate("ema_gap_bps"),
            "rsi_14": aggregate("rsi_14"),
            "volatility_60s_bps": vol,
            "active_groups": len(representatives),
            "directional_groups": len(directional),
            "aligned_groups": len(aligned),
            "quote_age_ms": round(chosen[5] * 1000) if chosen else None,
            "quote_event_age_ms": round(quote_event_age_ms) if quote_event_age_ms is not None else None,
            "price_divergence_bps": divergence_bps,
            "spread_bps": spread_bps,
        }
        result = {
            "symbol": symbol,
            "asset_class": cfg.get("asset_class", "unknown"),
            "updated_ts": now,
            "signal": label,
            "directional_score": round(score, 1),
            "agreement_index": round(agreement * 100.0, 1),
            "conviction_index": round(conviction, 1),
            "active_sources": len(candidates),
            "active_groups": len(representatives),
            "directional_groups": len(directional),
            "aligned_groups": len(aligned),
            "history_seconds": round(history_age, 1),
            "warmed_up": warmed,
            "reference_source": chosen[0] if chosen else None,
            "reference_price": round(quote.price, 8) if quote and quote.price is not None else None,
            "bid": quote.bid if quote else None,
            "ask": quote.ask if quote else None,
            "spread": spread,
            "spread_bps": round(spread_bps, 4) if spread_bps is not None else None,
            "quote_age_ms": round(chosen[5] * 1000) if chosen else None,
            "price_divergence_bps": round(divergence_bps, 2) if divergence_bps is not None else None,
            "return_30s_bps": round(features["return_30s_bps"], 3) if features["return_30s_bps"] is not None else None,
            "return_180s_bps": round(features["return_180s_bps"], 3) if features["return_180s_bps"] is not None else None,
            "ema_gap_bps": round(features["ema_gap_bps"], 3) if features["ema_gap_bps"] is not None else None,
            "rsi_14": round(features["rsi_14"], 2) if features["rsi_14"] is not None else None,
            "volatility_60s_bps": round(vol, 3) if vol is not None else None,
            "risk_note": risk_note,
            "features": {k: (round(v, 6) if isinstance(v, float) and math.isfinite(v) else v)
                         for k, v in features.items()},
            "sources": source_details,
            "interpretation": "مؤشر اتجاهي؛ لا يمثل احتمال ربح قبل تدريب نموذج معاير واختباره خارج العينة.",
        }
        quality = get_data_quality_score(result, self.stale_after, self.minimum_history, float(cfg.get("max_spread_bps", 20.0)))
        result["data_quality_score"] = quality["score"]
        result["data_quality_status"] = quality["status"]
        result["data_quality_components"] = quality["components"]
        return result
