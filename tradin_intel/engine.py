from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path

from .analytics import SignalEngine
from .ai_model import ModelRegistry
from .config import ROOT, env_settings, load_config
from .models import Tick
from .quality import validate_tick
from .storage import Store
from .trade_plan import build_trade_plan
from .providers.binance import run_binance
from .providers.twelvedata import run_twelvedata
from .providers.finnhub import run_finnhub
from .providers.mt5_bridge import run_mt5, get_trade_context

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
LOG = logging.getLogger("tradin-intel")


async def main() -> None:
    cfg = load_config()
    env = env_settings()
    db_path = env["database_path"]
    if not Path(db_path).is_absolute():
        db_path = str((ROOT / db_path).resolve())
    store = Store(db_path)
    analyzer = SignalEngine(
        symbols=cfg["symbols"],
        source_weights=cfg.get("source_weights", {}),
        source_priority=cfg.get("source_priority", []),
        source_groups=cfg.get("source_groups", {}),
        stale_after=env["stale_after_seconds"],
        minimum_history=env["signal_min_history_seconds"],
    )
    model_registry = ModelRegistry()
    last_saved: dict[str, float] = {}
    last_logged: dict[str, str] = {}
    broker_context: dict | None = None
    last_context_refresh = 0.0
    last_model_reload = time.time()

    def on_status(source: str, status: str, detail: str = "") -> None:
        store.set_source_health(source, status, detail)
        LOG.info("source=%s status=%s detail=%s", source, status, detail)

    def on_tick(tick: Tick) -> None:
        valid, reason = validate_tick(tick.price, tick.received_ts)
        if not valid:
            LOG.warning("Rejected invalid tick symbol=%s source=%s reason=%s", tick.symbol, tick.source, reason)
            return
        try:
            store.insert_tick(tick)
            snapshot = analyzer.ingest(tick)
            if snapshot is None:
                return
            signature = f"{snapshot['signal']}:{round(snapshot['directional_score']/5)}:{snapshot.get('active_groups',0)}"
            if signature != last_logged.get(tick.symbol):
                LOG.info(
                    "symbol=%s signal=%s score=%s agreement=%s sources=%s groups=%s quote=%s via=%s",
                    tick.symbol, snapshot["signal"], snapshot["directional_score"],
                    snapshot["agreement_index"], snapshot["active_sources"], snapshot.get("active_groups"),
                    snapshot["reference_price"], snapshot["reference_source"],
                )
                last_logged[tick.symbol] = signature
        except Exception:
            LOG.exception("Failed processing tick symbol=%s source=%s", tick.symbol, tick.source)

    tasks = []
    if any(s.get("binance") for s in cfg["symbols"]):
        tasks.append(asyncio.create_task(run_binance(cfg["symbols"], on_tick, on_status), name="binance"))
    if env["twelve_data_api_key"]:
        tasks.append(asyncio.create_task(run_twelvedata(cfg["symbols"], env["twelve_data_api_key"], on_tick, on_status, env["twelve_data_max_symbols"]), name="twelvedata"))
    else:
        on_status("twelvedata", "NOT_CONFIGURED", "Set TWELVE_DATA_API_KEY in .env")
    if env["finnhub_api_key"]:
        tasks.append(asyncio.create_task(run_finnhub(cfg["symbols"], env["finnhub_api_key"], on_tick, on_status), name="finnhub"))
    else:
        on_status("finnhub", "NOT_CONFIGURED", "Set FINNHUB_API_KEY in .env")
    if env["enable_mt5"]:
        tasks.append(asyncio.create_task(run_mt5(
            cfg["symbols"], env["mt5_path"], env["mt5_poll_interval"], on_tick, on_status
        ), name="mt5"))
    else:
        on_status("mt5", "DISABLED", "Enable only on a Windows machine with MT5 desktop terminal")

    if not tasks:
        store.close()
        raise RuntimeError("No data providers are active. Configure at least one provider.")

    async def refresh_loop():
        nonlocal broker_context, last_context_refresh, last_model_reload
        while True:
            now = time.time()
            if env["enable_mt5"] and now - last_context_refresh >= 1.0:
                broker_context = get_trade_context(cfg["symbols"])
                last_context_refresh = now
            if now - last_model_reload >= 60.0:
                model_registry.reload()
                last_model_reload = now
            for item in cfg["symbols"]:
                symbol = item["canonical"]
                snapshot = analyzer.snapshot(symbol, now)
                predictions = model_registry.predict(snapshot)
                plan = build_trade_plan(
                    snapshot=snapshot,
                    predictions=predictions,
                    broker_context=broker_context,
                    symbol_cfg=item,
                    risk_fraction=env["risk_fraction"],
                    cost_reserve_fraction=env["cost_reserve_fraction"],
                )
                snapshot["ai_predictions"] = predictions
                snapshot["ai_model_count"] = len(predictions)
                snapshot["trade_plan"] = plan
                if now - last_saved.get(symbol, 0.0) >= 1.0:
                    store.save_signal(symbol, now, snapshot)
                    last_saved[symbol] = now
            store.flush()
            await asyncio.sleep(0.5)

    tasks.append(asyncio.create_task(refresh_loop(), name="signal-refresh"))
    LOG.info("Engine started. SQLite=%s symbols=%s approved_models=%s", db_path, len(cfg["symbols"]), len(model_registry.models))
    try:
        await asyncio.gather(*tasks)
    except asyncio.CancelledError:
        pass
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        store.close()
        LOG.info("Engine stopped")


def main_sync() -> None:
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Stopped by user")


if __name__ == "__main__":
    main_sync()
