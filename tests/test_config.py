import unittest
from tradin_intel.config import load_config


class ConfigTests(unittest.TestCase):
    def test_crypto_finnhub_binance_tape_is_not_counted_as_independent_source(self):
        cfg = load_config()
        crypto = [s for s in cfg["symbols"] if s.get("asset_class") == "crypto"]
        self.assertTrue(crypto)
        self.assertTrue(all(not s.get("finnhub") for s in crypto))

    def test_index_cfds_are_not_claimed_to_have_external_confirmation(self):
        cfg = load_config()
        indexes = [s for s in cfg["symbols"] if s.get("asset_class") == "index_cfd"]
        self.assertGreaterEqual(len(indexes), 1)
        self.assertTrue(all(not s.get("binance") and not s.get("twelvedata") and not s.get("finnhub") for s in indexes))


if __name__ == "__main__":
    unittest.main()
