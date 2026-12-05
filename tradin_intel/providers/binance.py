from __future__ import annotations

import asyncio
import json
import time
import websockets

from ..models import Tick


async def run_binance(symbols: list[dict], on_tick, on_status):
    mapping = {s["binance"].lower(): s["canonical"] for s in symbols if s.get("binance")}
    if not mapping:
        return
    streams = "/".join(f"{s}@bookTicker" for s in mapping)
    url = f"wss://stream.binance.com:9443/stream?streams={streams}"
    delay = 1
    while True:
        try:
            on_status("binance", "CONNECTING", url)
            async with websockets.connect(url, ping_interval=20, ping_timeout=20, close_timeout=5, max_size=2**20) as ws:
                on_status("binance", "CONNECTED", f"subscribed={len(mapping)}")
                delay = 1
                async for raw in ws:
                    received = time.time()
                    msg = json.loads(raw)
                    data = msg.get("data", msg)
                    raw_symbol = str(data.get("s", "")).lower()
                    canonical = mapping.get(raw_symbol)
                    if not canonical:
                        continue
                    tick = Tick(
                        symbol=canonical, source="binance", received_ts=received,
                        event_ts=None,  # bookTicker does not provide a trustworthy event timestamp
                        bid=_positive(data.get("b")), ask=_positive(data.get("a")),
                        bid_size=_positive(data.get("B")), ask_size=_positive(data.get("A")),
                    )
                    on_tick(tick)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            on_status("binance", "DISCONNECTED", f"{type(exc).__name__}: {exc}")
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)


def _positive(value):
    try:
        n = float(value)
        return n if n > 0 else None
    except (TypeError, ValueError):
        return None
