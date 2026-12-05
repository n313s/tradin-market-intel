import unittest
from unittest.mock import patch
from tradin_intel.supabase_auth import active_membership, signin, signup

class Response:
    status = 200
    def __init__(self, payload): self.payload = payload
    def read(self):
        import json
        return json.dumps(self.payload).encode()
    def __enter__(self): return self
    def __exit__(self, *args): return False

class SupabaseAuthTests(unittest.TestCase):
    def test_signup_uses_auth_endpoint(self):
        with patch("tradin_intel.supabase_auth.urlopen", return_value=Response({"user":{"id":"u1"}})) as opener:
            ok, data, _ = signup("https://demo.supabase.co", "anon", "a@b.com", "StrongPass123!")
        self.assertTrue(ok)
        self.assertEqual(data["user"]["id"], "u1")
        self.assertTrue(opener.call_args.args[0].full_url.endswith("/auth/v1/signup"))

    def test_signin_uses_password_grant(self):
        with patch("tradin_intel.supabase_auth.urlopen", return_value=Response({"access_token":"jwt"})) as opener:
            ok, data, _ = signin("https://demo.supabase.co", "anon", "a@b.com", "pass")
        self.assertTrue(ok)
        self.assertEqual(data["access_token"], "jwt")
        self.assertIn("grant_type=password", opener.call_args.args[0].full_url)

    def test_no_membership_is_not_error(self):
        with patch("tradin_intel.supabase_auth.urlopen", return_value=Response([])):
            ok, membership, message = active_membership("https://demo.supabase.co", "anon", "jwt", "00000000-0000-0000-0000-000000000001")
        self.assertTrue(ok)
        self.assertIsNone(membership)
        self.assertEqual(message, "")

if __name__ == "__main__":
    unittest.main()
