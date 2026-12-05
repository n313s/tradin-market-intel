import asyncio
import json
import unittest
from unittest.mock import patch

from tradin_intel.providers.binance import (
    MARKET_DATA_REST_BASE,
    MARKET_DATA_WS_BASE,
    _fetch_book_ticker,
    run_binance,
)


class _OneMessageSocket:
    def __init__(self):
        self.messages = [json.dumps({
            "stream": "btcusdt@bookTicker",
            "data": {
                "s": "BTCUSDT", "b": "65000.0", "B": "1.5",
                "a": "65001.0", "A": "2.0",
            },
        })]

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.messages:
            return self.messages.pop(0)
        raise asyncio.CancelledError


class BinanceProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_public_market_data_websocket_and_book_ticker_mapping(self):
        ticks = []
        statuses = []
        socket = _OneMessageSocket()

        with patch("tradin_intel.providers.binance.websockets.connect", return_value=socket) as connect:
            with self.assertRaises(asyncio.CancelledError):
                await run_binance(
                    [{"canonical": "BTCUSDT", "binance": "btcusdt"}],
                    ticks.append,
                    lambda *args: statuses.append(args),
                )

        self.assertEqual(len(ticks), 1)
        self.assertEqual(ticks[0].symbol, "BTCUSDT")
        self.assertEqual(ticks[0].source, "binance")
        self.assertAlmostEqual(ticks[0].price, 65000.5)
        self.assertEqual(ticks[0].bid_size, 1.5)
        self.assertEqual(ticks[0].ask_size, 2.0)
        self.assertTrue(connect.call_args.args[0].startswith(MARKET_DATA_WS_BASE))
        self.assertIn("btcusdt@bookTicker", connect.call_args.args[0])
        self.assertEqual(statuses[0][1], "CONNECTING")
        self.assertEqual(statuses[1][1], "CONNECTED")

    async def test_http_451_switches_to_public_rest_polling(self):
        ticks = []
        statuses = []

        async def stop_after_first_poll(_seconds):
            raise asyncio.CancelledError

        with (
            patch("tradin_intel.providers.binance.websockets.connect",
                  side_effect=RuntimeError("server rejected WebSocket connection: HTTP 451")),
            patch("tradin_intel.providers.binance._fetch_book_ticker", return_value={
                "symbol": "BTCUSDT", "bidPrice": "65000.0", "bidQty": "1.5",
                "askPrice": "65001.0", "askQty": "2.0",
            }),
            patch("tradin_intel.providers.binance.asyncio.sleep", side_effect=stop_after_first_poll),
        ):
            with self.assertRaises(asyncio.CancelledError):
                await run_binance(
                    [{"canonical": "BTCUSDT", "binance": "btcusdt"}],
                    ticks.append,
                    lambda *args: statuses.append(args),
                )

        self.assertEqual(len(ticks), 1)
        self.assertAlmostEqual(ticks[0].price, 65000.5)
        self.assertIn(("binance", "REST_FALLBACK",
                       "WebSocket HTTP 451; switching to public REST bookTicker polling every 5s"), statuses)
        self.assertEqual(statuses[-1][1], "CONNECTED_REST_POLL")

    def test_fetch_book_ticker_uses_official_public_rest_domain(self):
        class _Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"symbol":"BTCUSDT","bidPrice":"1","bidQty":"2","askPrice":"3","askQty":"4"}'

        with patch("tradin_intel.providers.binance.urlopen", return_value=_Response()) as opener:
            data = _fetch_book_ticker("BTCUSDT")

        self.assertEqual(data["symbol"], "BTCUSDT")
        request_url = opener.call_args.args[0].full_url
        self.assertTrue(request_url.startswith(MARKET_DATA_REST_BASE))
        self.assertIn("/api/v3/ticker/bookTicker?symbol=BTCUSDT", request_url)


if __name__ == "__main__":
    unittest.main()
