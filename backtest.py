from __future__ import annotations

import argparse
import bisect
import math
import sqlite3
import statistics
from pathlib import Path

from tradin_intel.config import ROOT, env_settings


def wilson_interval(wins: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n <= 0:
        return None
    p = wins / n
    den = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / den
    radius = z * math.sqrt((p * (1 - p) / n) + z * z / (4 * n * n)) / den
    return max(0.0, center - radius), min(1.0, center + radius)


def load_history(db_path: str, symbol: str):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        signals = conn.execute(
            "SELECT * FROM signal_history WHERE symbol=? ORDER BY updated_ts", (symbol,)
        ).fetchall()
        sources = sorted({r["reference_source"] for r in signals if r["reference_source"]})
        tick_map = {}
        for source in sources:
            tick_map[source] = conn.execute(
                "SELECT received_ts, price, bid, ask FROM ticks WHERE symbol=? AND source=? AND price IS NOT NULL ORDER BY received_ts",
                (symbol, source),
            ).fetchall()
        return signals, tick_map
    finally:
        conn.close()


def evaluate_horizon(signals, tick_map, horizon: int, cost_bps: float = 0.0,
                     include_single_source: bool = False, non_overlapping: bool = True) -> dict:
    samples = []
    next_allowed = float("-inf")
    tick_times = {source: [float(t["received_ts"]) for t in rows]
                  for source, rows in tick_map.items()}
    for row in signals:
        label = row["signal"]
        if label in ("BULLISH_PRESSURE",):
            direction = 1
        elif label in ("BEARISH_PRESSURE",):
            direction = -1
        elif include_single_source and label == "SINGLE_SOURCE_BULLISH":
            direction = 1
        elif include_single_source and label == "SINGLE_SOURCE_BEARISH":
            direction = -1
        else:
            continue

        ts = float(row["updated_ts"])
        if non_overlapping and ts < next_allowed:
            continue
        source = row["reference_source"]
        ticks = tick_map.get(source, [])
        target_ts = ts + horizon
        time_index = tick_times.get(source, [])
        pos = bisect.bisect_left(time_index, target_ts)
        future = ticks[pos] if pos < len(ticks) else None
        if future is None or float(future["received_ts"]) - target_ts > 5.0:
            continue
        # Use executable sides whenever the feed supplies bid/ask. For trade-only feeds,
        # fall back to the observed price and let --cost-bps model the missing spread/fees.
        if direction > 0:
            entry = float(row["reference_ask"] or row["reference_price"])
            exit_price = float(future["bid"] or future["price"])
        else:
            entry = float(row["reference_bid"] or row["reference_price"])
            exit_price = float(future["ask"] or future["price"])
        if entry <= 0 or exit_price <= 0:
            continue
        gross_bps = direction * (exit_price / entry - 1.0) * 10_000.0
        net_bps = gross_bps - cost_bps
        samples.append({"timestamp": ts, "direction": direction, "gross_bps": gross_bps, "net_bps": net_bps})
        if non_overlapping:
            next_allowed = ts + horizon

    if not samples:
        return {"horizon_seconds": horizon, "samples": 0}
    wins = sum(1 for s in samples if s["net_bps"] > 0)
    interval = wilson_interval(wins, len(samples))
    values = [s["net_bps"] for s in samples]
    split = max(1, int(len(samples) * 0.7))
    holdout = samples[split:]
    holdout_wins = sum(1 for s in holdout if s["net_bps"] > 0)
    return {
        "horizon_seconds": horizon,
        "samples": len(samples),
        "directional_hit_rate_pct": round(wins / len(samples) * 100, 2),
        "hit_rate_95ci_pct": [round(interval[0] * 100, 2), round(interval[1] * 100, 2)],
        "mean_net_forward_bps": round(statistics.fmean(values), 3),
        "median_net_forward_bps": round(statistics.median(values), 3),
        "holdout_samples_last_30pct": len(holdout),
        "holdout_hit_rate_pct": round(holdout_wins / len(holdout) * 100, 2) if holdout else None,
        "note": "Gross/no-cost estimates unless --cost-bps is supplied; overlapping outcomes are disabled by default. Holdout is chronological and not a guarantee of future performance.",
    }


def main():
    parser = argparse.ArgumentParser(description="Evaluate stored Tradin Market Intel signals against later prices.")
    parser.add_argument("--symbol", required=True, help="Canonical symbol from config.json, e.g. EURUSD")
    parser.add_argument("--horizon", nargs="+", type=int, default=[30, 180], help="Forward horizons in seconds")
    parser.add_argument("--cost-bps", type=float, default=0.0, help="Estimated round-trip cost in basis points")
    parser.add_argument("--include-single-source", action="store_true", help="Include single-source directional signals")
    parser.add_argument("--allow-overlap", action="store_true", help="Allow overlapping forward-return windows")
    parser.add_argument("--db", default=None, help="SQLite path; defaults to DATABASE_PATH in .env")
    args = parser.parse_args()

    db = args.db or env_settings()["database_path"]
    db_path = Path(db)
    if not db_path.is_absolute():
        db_path = (ROOT / db_path).resolve()
    if not db_path.exists():
        raise SystemExit(f"Database not found: {db_path}")

    signals, tick_map = load_history(str(db_path), args.symbol.upper())
    if not signals:
        raise SystemExit("No signal history for this symbol yet. Run the engine first and collect data.")
    import json
    results = [evaluate_horizon(signals, tick_map, h, args.cost_bps,
                                args.include_single_source, not args.allow_overlap)
               for h in args.horizon]
    print(json.dumps({"symbol": args.symbol.upper(), "signal_rows": len(signals), "results": results}, indent=2))


if __name__ == "__main__":
    main()
