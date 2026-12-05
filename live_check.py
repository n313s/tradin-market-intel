from __future__ import annotations

import argparse
import asyncio
import json
import socket
import time
from pathlib import Path

import websockets

from tradin_intel.config import ROOT, env_settings, load_config


async def probe_binance(symbol: str, seconds: float) -> dict:
    host = "stream.binance.com"
    started = time.perf_counter()
    try:
        socket.getaddrinfo(host, 9443)
        dns_ms = (time.perf_counter() - started) * 1000
        url = f"wss://{host}:9443/ws/{symbol.lower()}@bookTicker"
        connect_start = time.perf_counter()
        async with websockets.connect(url, open_timeout=8, close_timeout=2, ping_interval=15) as ws:
            connect_ms = (time.perf_counter() - connect_start) * 1000
            first = None
            count = 0
            last_message = None
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=max(0.1, end-time.monotonic()))
                except asyncio.TimeoutError:
                    break
                msg = json.loads(raw)
                if first is None:
                    first = (time.perf_counter() - connect_start) * 1000
                count += 1
                last_message = {"symbol": msg.get("s"), "bid": msg.get("b"), "ask": msg.get("a")}
            return {"source": "binance", "status": "OK" if count else "CONNECTED_NO_TICKS",
                    "dns_ms": round(dns_ms, 1), "connect_ms": round(connect_ms, 1),
                    "first_message_ms": round(first, 1) if first else None,
                    "messages": count, "sample": last_message}
    except Exception as exc:
        return {"source": "binance", "status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}


async def probe_twelvedata(api_key: str, symbol: str, seconds: float) -> dict:
    host = "ws.twelvedata.com"
    try:
        socket.getaddrinfo(host, 443)
        url = f"wss://{host}/v1/quotes/price?apikey={api_key}"
        started = time.perf_counter()
        async with websockets.connect(url, open_timeout=8, close_timeout=2, ping_interval=15) as ws:
            await ws.send(json.dumps({"action": "subscribe", "params": {"symbols": symbol}}))
            first = None
            count = 0
            sample = None
            warnings = []
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=max(0.1, end-time.monotonic()))
                except asyncio.TimeoutError:
                    await ws.send(json.dumps({"action": "heartbeat"}))
                    break
                msg = json.loads(raw)
                if first is None:
                    first = (time.perf_counter() - started) * 1000
                if msg.get("event") == "price":
                    count += 1
                    sample = {k: msg.get(k) for k in ("symbol", "price", "bid", "ask", "timestamp")}
                elif msg.get("event") in {"error", "subscribe-status"} or msg.get("status") == "error":
                    warnings.append(str(msg)[:250])
            return {"source": "twelvedata", "status": "OK" if count else "CONNECTED_NO_PRICE_EVENTS",
                    "first_message_ms": round(first, 1) if first else None,
                    "price_events": count, "sample": sample, "warnings": warnings[:3]}
    except Exception as exc:
        return {"source": "twelvedata", "status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}


async def probe_finnhub(api_key: str, symbols: list[str], seconds: float) -> dict:
    host = "ws.finnhub.io"
    try:
        socket.getaddrinfo(host, 443)
        url = f"wss://{host}?token={api_key}"
        started = time.perf_counter()
        async with websockets.connect(url, open_timeout=8, close_timeout=2, ping_interval=15) as ws:
            for symbol in symbols[:3]:
                await ws.send(json.dumps({"type": "subscribe", "symbol": symbol}))
            first = None
            count = 0
            sample = None
            warnings = []
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=max(0.1, end-time.monotonic()))
                except asyncio.TimeoutError:
                    break
                msg = json.loads(raw)
                if first is None:
                    first = (time.perf_counter() - started) * 1000
                if msg.get("type") == "trade":
                    for item in msg.get("data", []):
                        count += 1
                        sample = {k: item.get(k) for k in ("s", "p", "t", "v")}
                elif msg.get("type") == "error":
                    warnings.append(str(msg)[:250])
            return {"source": "finnhub", "status": "OK" if count else "CONNECTED_NO_TRADES",
                    "first_message_ms": round(first, 1) if first else None,
                    "trade_events": count, "sample": sample, "warnings": warnings[:3]}
    except Exception as exc:
        return {"source": "finnhub", "status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}


def probe_mt5(cfg: dict) -> dict:
    try:
        import MetaTrader5 as mt5
    except ImportError:
        return {"source": "mt5", "status": "PACKAGE_MISSING"}
    env = env_settings()
    initialized = mt5.initialize(env["mt5_path"]) if env["mt5_path"] else mt5.initialize()
    if not initialized:
        return {"source": "mt5", "status": "FAILED", "error": str(mt5.last_error())}
    try:
        present = []
        missing = []
        for item in cfg["symbols"]:
            name = item.get("mt5")
            if not name:
                continue
            info = mt5.symbol_info(name)
            tick = mt5.symbol_info_tick(name) if info is not None else None
            if info is not None and tick is not None and (tick.bid > 0 or tick.ask > 0):
                present.append({"canonical": item["canonical"], "broker_symbol": name,
                                "bid": float(tick.bid), "ask": float(tick.ask),
                                "digits": int(info.digits), "volume_min": float(info.volume_min),
                                "volume_step": float(info.volume_step)})
            else:
                missing.append(name)
        return {"source": "mt5", "status": "OK" if present else "NO_SYMBOL_QUOTES",
                "available_symbols": present, "missing_symbols": missing}
    finally:
        mt5.shutdown()


async def main() -> None:
    parser = argparse.ArgumentParser(description="Live connection smoke test. Never sends orders.")
    parser.add_argument("--seconds", type=float, default=12.0)
    parser.add_argument("--binance-symbol", default="btcusdt")
    args = parser.parse_args()
    cfg = load_config()
    env = env_settings()
    results = [await probe_binance(args.binance_symbol, args.seconds)]
    if env["twelve_data_api_key"]:
        # Probe one symbol from the configured list to avoid consuming a full subscription quota.
        item = next((s for s in cfg["symbols"] if s.get("twelvedata")), None)
        if item:
            results.append(await probe_twelvedata(env["twelve_data_api_key"], item["twelvedata"], args.seconds))
    else:
        results.append({"source": "twelvedata", "status": "NOT_CONFIGURED"})
    if env["finnhub_api_key"]:
        candidates = [s["finnhub"] for s in cfg["symbols"] if s.get("finnhub")]
        results.append(await probe_finnhub(env["finnhub_api_key"], candidates, args.seconds))
    else:
        results.append({"source": "finnhub", "status": "NOT_CONFIGURED"})
    if env["enable_mt5"]:
        results.append(probe_mt5(cfg))
    else:
        results.append({"source": "mt5", "status": "DISABLED", "detail": "Set ENABLE_MT5=1 on Windows with MT5 Desktop."})
    print(json.dumps({"test": "live_connection_smoke_test", "duration_seconds": args.seconds,
                      "results": results,
                      "note": "Connection smoke test only; it does not validate prediction accuracy or execute trades."},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
