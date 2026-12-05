import asyncio
import json
import unittest
from unittest.mock import patch

from tradin_intel.providers.binance import MARKET_DATA_WS_BASE, run_binance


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
    async def test_public_market_data_endpoint_and_book_ticker_mapping(self):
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


if __name__ == "__main__":
    unittest.main()
