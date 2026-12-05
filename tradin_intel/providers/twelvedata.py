from __future__ import annotations

import asyncio
import json
import time
import websockets

from ..models import Tick


async def run_twelvedata(symbols: list[dict], api_key: str, on_tick, on_status, max_symbols: int = 8):
    mapping_all = {s["twelvedata"]: s["canonical"] for s in symbols if s.get("twelvedata")}
    mapping = dict(list(mapping_all.items())[:max(1, int(max_symbols))])
    if not api_key or not mapping:
        return
    url = f"wss://ws.twelvedata.com/v1/quotes/price?apikey={api_key}"
    delay = 2
    while True:
        try:
            on_status("twelvedata", "CONNECTING", f"symbols={len(mapping)}")
            async with websockets.connect(url, ping_interval=20, ping_timeout=20, close_timeout=5, max_size=2**20) as ws:
                await ws.send(json.dumps({"action": "subscribe", "params": {"symbols": ",".join(mapping)}}))
                on_status("twelvedata", "CONNECTED", f"subscribed={len(mapping)}; configured={len(mapping_all)}; max={max_symbols}")
                delay = 2
                while True:
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=10.0)
                    except asyncio.TimeoutError:
                        # Twelve Data recommends an application heartbeat about every 10 seconds.
                        await ws.send(json.dumps({"action": "heartbeat"}))
                        continue
                    received = time.time()
                    msg = json.loads(raw)
                    event = msg.get("event")
                    if event in {"status", "subscribe-status"}:
                        status_text = str(msg.get("status", "")).lower()
                        if status_text in {"error", "failed"} or msg.get("fails"):
                            on_status("twelvedata", "SUBSCRIPTION_WARNING", json.dumps(msg)[:450])
                        continue
                    if event == "error" or msg.get("status") == "error":
                        on_status("twelvedata", "FEED_ERROR", json.dumps(msg)[:450])
                        continue
                    source_symbol = msg.get("symbol")
                    canonical = mapping.get(source_symbol)
                    price = _positive(msg.get("price"))
                    if canonical and price:
                        ts = msg.get("timestamp")
                        try:
                            event_ts = float(ts) if ts is not None else None
                        except (TypeError, ValueError):
                            event_ts = None
                        on_tick(Tick(symbol=canonical, source="twelvedata", received_ts=received,
                                     event_ts=event_ts, bid=_positive(msg.get("bid")), ask=_positive(msg.get("ask")),
                                     last=price, volume=_positive(msg.get("day_volume"))))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            on_status("twelvedata", "DISCONNECTED", f"{type(exc).__name__}: {exc}")
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)


def _positive(value):
    try:
        n = float(value)
        return n if n > 0 else None
    except (TypeError, ValueError):
        return None
