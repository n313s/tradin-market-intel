from __future__ import annotations

import asyncio
import json
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

import websockets

from ..models import Tick

# Binance documents these hosts for public market data only. Account/user streams
# are deliberately not used by this read-only cloud application.
MARKET_DATA_WS_BASE = "wss://data-stream.binance.vision:443"
MARKET_DATA_REST_BASE = "https://data-api.binance.vision"
REST_POLL_SECONDS = 5.0


async def run_binance(symbols: list[dict], on_tick, on_status):
    mapping = {s["binance"].lower(): s["canonical"] for s in symbols if s.get("binance")}
    if not mapping:
        return
    streams = "/".join(f"{symbol}@bookTicker" for symbol in mapping)
    url = f"{MARKET_DATA_WS_BASE}/stream?streams={streams}"
    delay = 1
    while True:
        try:
            on_status("binance", "CONNECTING", url)
            async with websockets.connect(
                url, ping_interval=20, ping_timeout=20, close_timeout=5, max_size=2**20
            ) as ws:
                on_status("binance", "CONNECTED", f"public_market_data_only; subscribed={len(mapping)}")
                delay = 1
                async for raw in ws:
                    received = time.time()
                    msg = json.loads(raw)
                    data = msg.get("data", msg)
                    raw_symbol = str(data.get("s", "")).lower()
                    canonical = mapping.get(raw_symbol)
                    if not canonical:
                        continue
                    on_tick(_book_tick(canonical, data, received))
            on_status("binance", "DISCONNECTED", "stream closed; reconnecting")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Streamlit Community Cloud may be served from an IP range rejected
            # by Binance's streaming edge. Use the official public REST market-data
            # endpoint only for the documented 451 restriction; never route orders.
            if "HTTP 451" in str(exc):
                on_status(
                    "binance", "REST_FALLBACK",
                    "WebSocket HTTP 451; switching to public REST bookTicker polling every 5s",
                )
                await _run_rest_polling(mapping, on_tick, on_status)
                return
            on_status("binance", "DISCONNECTED", f"{type(exc).__name__}: {exc}")
        await asyncio.sleep(delay)
        delay = min(delay * 2, 30)


async def _run_rest_polling(mapping: dict[str, str], on_tick, on_status):
    while True:
        results = await asyncio.gather(
            *(asyncio.to_thread(_fetch_book_ticker, raw_symbol) for raw_symbol in mapping),
            return_exceptions=True,
        )
        received = time.time()
        successful = 0
        errors = []
        for (raw_symbol, canonical), result in zip(mapping.items(), results):
            if isinstance(result, Exception):
                errors.append(f"{raw_symbol}:{type(result).__name__}")
                continue
            on_tick(_book_tick(canonical, result, received))
            successful += 1
        if successful:
            on_status(
                "binance", "CONNECTED_REST_POLL",
                f"public REST market data; symbols={successful}/{len(mapping)}; poll={REST_POLL_SECONDS:.0f}s; "
                "exchange event timestamp unavailable",
            )
        else:
            on_status("binance", "DISCONNECTED", "REST market-data polling failed: " + ", ".join(errors[:3]))
        await asyncio.sleep(REST_POLL_SECONDS)


def _fetch_book_ticker(symbol: str) -> dict:
    url = f"{MARKET_DATA_REST_BASE}/api/v3/ticker/bookTicker?symbol={symbol.upper()}"
    request = Request(url, headers={"User-Agent": "TradinMarketIntel/2.2 market-data-monitor"})
    try:
        with urlopen(request, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Binance public REST request failed for {symbol}: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("code") is not None:
        raise RuntimeError(f"Unexpected Binance response for {symbol}: {payload}")
    return payload


def _book_tick(canonical: str, data: dict, received: float) -> Tick:
    return Tick(
        symbol=canonical,
        source="binance",
        received_ts=received,
        # bookTicker has no event-time field; never fabricate one.
        event_ts=None,
        bid=_positive(data.get("b", data.get("bidPrice"))),
        ask=_positive(data.get("a", data.get("askPrice"))),
        bid_size=_positive(data.get("B", data.get("bidQty"))),
        ask_size=_positive(data.get("A", data.get("askQty"))),
    )


def _positive(value):
    try:
        number = float(value)
        return number if number > 0 else None
    except (TypeError, ValueError):
        return None
