import unittest
from unittest.mock import patch

from tradin_intel.subscriptions import (
    submit_subscription_request,
    transaction_explorer_url,
    valid_transaction_hash,
)


class SubscriptionPaymentTests(unittest.TestCase):
    def test_transaction_hash_shapes(self):
        self.assertTrue(valid_transaction_hash("Bitcoin Mainnet", "a" * 64))
        self.assertTrue(valid_transaction_hash("Ethereum ERC-20", "0x" + "b" * 64))
        self.assertTrue(valid_transaction_hash("BNB Smart Chain BEP-20", "0x" + "c" * 64))
        self.assertTrue(valid_transaction_hash("Solana SPL", "1" * 88))
        self.assertFalse(valid_transaction_hash("Ethereum ERC-20", "0x123"))
        self.assertFalse(valid_transaction_hash("unknown", "a" * 64))

    def test_explorer_url_uses_the_selected_chain(self):
        txid = "0x" + "a" * 64
        self.assertEqual(
            transaction_explorer_url("Ethereum ERC-20", txid),
            f"https://etherscan.io/tx/{txid}",
        )
        self.assertIsNone(transaction_explorer_url("Solana SPL", txid))

    def test_missing_database_config_does_not_claim_request_saved(self):
        ok, message = submit_subscription_request("", "", {})
        self.assertFalse(ok)
        self.assertIn("لم يتم إعداد", message)

    def test_supabase_insert_uses_only_insert_request(self):
        class Response:
            status = 201
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        with patch("tradin_intel.subscriptions.urlopen", return_value=Response()) as opener:
            ok, _ = submit_subscription_request(
                "https://example.supabase.co", "anon-key",
                {"status": "PENDING_REVIEW"},
                access_token="user-jwt",
            )
        self.assertTrue(ok)
        request = opener.call_args.args[0]
        self.assertEqual(request.method, "POST")
        self.assertTrue(request.full_url.endswith("/rest/v1/subscription_requests"))
        self.assertEqual(request.get_header("Prefer"), "return=minimal")
        self.assertEqual(request.get_header("Authorization"), "Bearer user-jwt")
        self.assertEqual(request.get_header("Apikey"), "anon-key")


if __name__ == "__main__":
    unittest.main()
