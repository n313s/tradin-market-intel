from __future__ import annotations

import argparse
import json
from pathlib import Path

from tradin_intel.ai_model import train_one
from tradin_intel.config import ROOT, env_settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Train and chronologically validate MT5 market-direction models.")
    parser.add_argument("--symbol", required=True, help="Canonical symbol, e.g. XAUUSD")
    parser.add_argument("--horizons", nargs="+", type=int, default=[60, 180, 300])
    parser.add_argument("--cost-bps", type=float, default=1.0, help="Extra round-trip costs beyond observed broker spread")
    parser.add_argument("--min-samples", type=int, default=500)
    parser.add_argument("--min-edge-bps", type=float, default=0.5)
    args = parser.parse_args()

    db = Path(env_settings()["database_path"])
    if not db.is_absolute():
        db = (ROOT / db).resolve()
    if not db.exists():
        raise SystemExit(f"Database not found: {db}. Start the market engine first.")

    results = []
    for horizon in args.horizons:
        if horizon < 30 or horizon > 3600:
            raise SystemExit("Horizons must be between 30 and 3600 seconds.")
        result = train_one(db, args.symbol.upper(), horizon,
                           cost_bps=args.cost_bps, min_samples=args.min_samples,
                           min_edge_bps=args.min_edge_bps)
        results.append(result.to_dict())
    print(json.dumps({"symbol": args.symbol.upper(), "results": results}, indent=2))


if __name__ == "__main__":
    main()
