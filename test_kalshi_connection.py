import base64
from io import BytesIO
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa

import kalshi_connection as connection


class KalshiConnectionTests(unittest.TestCase):
    def test_ed25519_signs_order_path_without_query(self):
        key = ed25519.Ed25519PrivateKey.generate()
        request = connection.signed_orders_request("production", "test-id", key)
        headers = {name.lower(): value for name, value in request.header_items()}
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.full_url, "https://external-api.kalshi.com/trade-api/v2/portfolio/orders?limit=1")
        self.assertEqual(headers["kalshi-access-key"], "test-id")
        message = f"{headers['kalshi-access-timestamp']}GET/trade-api/v2/portfolio/orders".encode()
        key.public_key().verify(base64.b64decode(headers["kalshi-access-signature"]), message)

    def test_rsa_signature_uses_sha256_with_digest_length_salt(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        request = connection.signed_orders_request("demo", "test-id", key)
        headers = {name.lower(): value for name, value in request.header_items()}
        self.assertEqual(request.host, "external-api.demo.kalshi.co")
        message = f"{headers['kalshi-access-timestamp']}GET/trade-api/v2/portfolio/orders".encode()
        digest = hashes.SHA256()
        key.public_key().verify(
            base64.b64decode(headers["kalshi-access-signature"]),
            message,
            padding.PSS(mgf=padding.MGF1(digest), salt_length=32),
            digest,
        )

    def test_empty_order_list_still_verifies_authenticated_access(self):
        key = ed25519.Ed25519PrivateKey.generate()
        with patch.object(connection, "load_credentials", return_value=("test-id", key)):
            with patch.object(connection, "build_opener") as build_opener:
                opener = build_opener.return_value
                opener.open.return_value = BytesIO(b'{"orders": [], "cursor": ""}')
                connection.check_connection("production")
                opener.open.assert_called_once()
                self.assertEqual(opener.open.call_args.args[0].get_method(), "GET")

    def test_missing_key_stops_before_network_access(self):
        with patch.dict(connection.os.environ, {}, clear=True):
            with patch.object(connection, "build_opener") as build_opener:
                with self.assertRaisesRegex(ValueError, "Set KALSHI_API_KEY_ID"):
                    connection.check_connection("production")
                build_opener.assert_not_called()


if __name__ == "__main__":
    unittest.main()
