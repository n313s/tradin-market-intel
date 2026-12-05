from __future__ import annotations

import asyncio
import json
import time
import websockets

from ..models import Tick


async def run_finnhub(symbols: list[dict], api_key: str, on_tick, on_status):
    mapping = {s["finnhub"]: s["canonical"] for s in symbols if s.get("finnhub")}
    if not api_key or not mapping:
        return
    url = f"wss://ws.finnhub.io?token={api_key}"
    delay = 2
    while True:
        try:
            on_status("finnhub", "CONNECTING", f"symbols={len(mapping)}")
            async with websockets.connect(url, ping_interval=20, ping_timeout=20, close_timeout=5, max_size=2**20) as ws:
                for symbol in mapping:
                    await ws.send(json.dumps({"type": "subscribe", "symbol": symbol}))
                on_status("finnhub", "CONNECTED", f"subscribed={len(mapping)}")
                delay = 2
                async for raw in ws:
                    received = time.time()
                    msg = json.loads(raw)
                    if msg.get("type") == "error":
                        on_status("finnhub", "FEED_ERROR", json.dumps(msg)[:450])
                        continue
                    if msg.get("type") != "trade":
                        continue
                    for trade in msg.get("data", []):
                        canonical = mapping.get(trade.get("s"))
                        price = _positive(trade.get("p"))
                        if not canonical or not price:
                            continue
                        try:
                            event_ts = float(trade.get("t")) / 1000.0
                        except (TypeError, ValueError):
                            event_ts = None
                        on_tick(Tick(symbol=canonical, source="finnhub", received_ts=received,
                                     event_ts=event_ts, last=price, volume=_positive(trade.get("v"))))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            on_status("finnhub", "DISCONNECTED", f"{type(exc).__name__}: {exc}")
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)


def _positive(value):
    try:
        n = float(value)
        return n if n > 0 else None
    except (TypeError, ValueError):
        return None
