import unittest

from api_security import (
    is_api_request_authorized,
    is_loopback_address,
    validate_bind_host,
)


class ApiSecurityTests(unittest.TestCase):
    def test_loopback_access_does_not_require_a_token(self):
        self.assertTrue(is_api_request_authorized("127.0.0.1", "", ""))
        self.assertTrue(is_api_request_authorized("::1", "", ""))
        self.assertTrue(is_loopback_address("localhost"))

    def test_remote_access_requires_matching_bearer_token(self):
        token = "a" * 32
        self.assertTrue(
            is_api_request_authorized("192.0.2.10", f"Bearer {token}", token)
        )
        self.assertFalse(is_api_request_authorized("192.0.2.10", "", token))
        self.assertFalse(
            is_api_request_authorized("192.0.2.10", f"Bearer {token}x", token)
        )
        self.assertFalse(
            is_api_request_authorized("192.0.2.10", "Bearer \u00e9", token)
        )
        self.assertFalse(is_api_request_authorized("192.0.2.10", "", ""))

    def test_non_loopback_bind_requires_a_strong_token(self):
        validate_bind_host("127.0.0.1", "")
        validate_bind_host("localhost", "")
        with self.assertRaises(ValueError):
            validate_bind_host("0.0.0.0", "")
        with self.assertRaises(ValueError):
            validate_bind_host("192.0.2.10", "short")
        with self.assertRaises(ValueError):
            validate_bind_host("192.0.2.10", "\u00e9" * 32)
        validate_bind_host("192.0.2.10", "a" * 32)


if __name__ == "__main__":
    unittest.main()
