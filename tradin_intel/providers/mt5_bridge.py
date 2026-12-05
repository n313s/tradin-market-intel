from __future__ import annotations

import asyncio
import time

from ..models import Tick


def get_trade_context(symbols: list[dict]) -> dict | None:
    """Read-only account/symbol metadata from an already initialized MT5 terminal."""
    try:
        import MetaTrader5 as mt5
        account = mt5.account_info()
        if account is None:
            return None
        account_data = {
            "equity": float(getattr(account, "equity", 0.0) or 0.0),
            "balance": float(getattr(account, "balance", 0.0) or 0.0),
            "free_margin": float(getattr(account, "margin_free", 0.0) or 0.0),
            "currency": str(getattr(account, "currency", "")),
            "server": str(getattr(account, "server", "")),
            "trade_allowed": bool(getattr(account, "trade_allowed", False)),
            "trade_expert": bool(getattr(account, "trade_expert", False)),
        }
        specs = {}
        for item in symbols:
            broker_symbol = item.get("mt5")
            if not broker_symbol:
                continue
            info = mt5.symbol_info(broker_symbol)
            if info is None:
                continue
            specs[item["canonical"]] = {
                "broker_symbol": broker_symbol,
                "digits": int(getattr(info, "digits", 5)),
                "point": float(getattr(info, "point", 0.0) or 0.0),
                "trade_tick_size": float(getattr(info, "trade_tick_size", 0.0) or 0.0),
                "trade_tick_value": float(getattr(info, "trade_tick_value", 0.0) or 0.0),
                "volume_min": float(getattr(info, "volume_min", 0.01) or 0.01),
                "volume_max": float(getattr(info, "volume_max", 100.0) or 100.0),
                "volume_step": float(getattr(info, "volume_step", 0.01) or 0.01),
                "trade_stops_level": int(getattr(info, "trade_stops_level", 0) or 0),
                "trade_mode": int(getattr(info, "trade_mode", 0) or 0),
                "currency_profit": str(getattr(info, "currency_profit", "")),
                "currency_margin": str(getattr(info, "currency_margin", "")),
                "trade_contract_size": float(getattr(info, "trade_contract_size", 0.0) or 0.0),
            }
        return {"captured_ts": time.time(), "account": account_data, "symbols": specs}
    except Exception:
        return None


async def run_mt5(symbols: list[dict], path: str | None, poll_interval: float, on_tick, on_status):
    """Read-only, reconnecting bridge to a locally installed Windows MT5 terminal."""
    try:
        import MetaTrader5 as mt5
    except ImportError:
        on_status("mt5", "UNAVAILABLE", "Install requirements-mt5.txt on Windows with MT5 desktop installed")
        return

    mapping = {s["mt5"]: s["canonical"] for s in symbols if s.get("mt5")}
    retry_delay = 5.0
    while True:
        initialized = mt5.initialize(path) if path else mt5.initialize()
        if not initialized:
            on_status("mt5", "ERROR", f"initialize failed: {mt5.last_error()}")
            await asyncio.sleep(retry_delay)
            continue
        try:
            selectable = []
            for broker_symbol in mapping:
                info = mt5.symbol_info(broker_symbol)
                if info is not None and (info.visible or mt5.symbol_select(broker_symbol, True)):
                    selectable.append(broker_symbol)
                else:
                    on_status("mt5", "SYMBOL_MISSING", broker_symbol)
            if not selectable:
                on_status("mt5", "NO_SYMBOLS", "No configured broker symbols are available in Market Watch")
            else:
                on_status("mt5", "CONNECTED", f"terminal_symbols={len(selectable)}")
            retry_delay = 5.0
            last_seen: dict[str, tuple] = {}
            while True:
                for broker_symbol in selectable:
                    tick = mt5.symbol_info_tick(broker_symbol)
                    if tick is None:
                        continue
                    signature = (getattr(tick, "time_msc", 0), getattr(tick, "bid", 0),
                                 getattr(tick, "ask", 0), getattr(tick, "last", 0))
                    if last_seen.get(broker_symbol) == signature:
                        continue
                    last_seen[broker_symbol] = signature
                    received = time.time()
                    event_ts = (tick.time_msc / 1000.0) if getattr(tick, "time_msc", 0) else float(tick.time)
                    on_tick(Tick(
                        symbol=mapping[broker_symbol], source="mt5", received_ts=received,
                        event_ts=event_ts, bid=_positive(tick.bid), ask=_positive(tick.ask),
                        last=_positive(tick.last),
                    ))
                await asyncio.sleep(poll_interval)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            on_status("mt5", "ERROR", f"{type(exc).__name__}: {exc}; reconnecting")
        finally:
            mt5.shutdown()
        await asyncio.sleep(retry_delay)
        retry_delay = min(retry_delay * 2.0, 30.0)


def _positive(value):
    try:
        n = float(value)
        return n if n > 0 else None
    except (TypeError, ValueError):
        return None
