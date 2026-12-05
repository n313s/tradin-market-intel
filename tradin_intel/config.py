from __future__ import annotations

import json
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def load_config(path: str | Path | None = None) -> dict:
    configured_path = path if path is not None else os.getenv("CONFIG_PATH", "config.json")
    cfg_path = Path(configured_path)
    if not cfg_path.is_absolute():
        cfg_path = ROOT / cfg_path
    with cfg_path.open("r", encoding="utf-8") as f:
        cfg = json.load(f)
    if not isinstance(cfg.get("symbols"), list) or not cfg["symbols"]:
        raise ValueError("config.json must contain a non-empty 'symbols' list")
    seen = set()
    for item in cfg["symbols"]:
        symbol = str(item.get("canonical", "")).strip().upper()
        if not symbol or symbol in seen:
            raise ValueError(f"Invalid or duplicate canonical symbol: {symbol!r}")
        seen.add(symbol)
        item["canonical"] = symbol
    return cfg


def env_settings() -> dict:
    return {
        "twelve_data_api_key": os.getenv("TWELVE_DATA_API_KEY", "").strip(),
        "finnhub_api_key": os.getenv("FINNHUB_API_KEY", "").strip(),
        "twelve_data_max_symbols": max(1, min(100, int(os.getenv("TWELVE_DATA_MAX_SYMBOLS", "8")))),
        "enable_mt5": os.getenv("ENABLE_MT5", "0").strip() == "1",
        "mt5_path": os.getenv("MT5_PATH", "").strip() or None,
        "mt5_poll_interval": max(0.05, float(os.getenv("MT5_POLL_INTERVAL_SECONDS", "0.20"))),
        "database_path": os.getenv("DATABASE_PATH", "./data/market.db"),
        "stale_after_seconds": max(2.0, float(os.getenv("STALE_AFTER_SECONDS", "12"))),
        "signal_min_history_seconds": max(10.0, float(os.getenv("SIGNAL_MIN_HISTORY_SECONDS", "60"))),
        "risk_fraction": min(0.01, max(0.0005, float(os.getenv("RISK_FRACTION", "0.0025")))),
        "cost_reserve_fraction": min(0.50, max(0.0, float(os.getenv("COST_RESERVE_FRACTION", "0.15")))),
    }
