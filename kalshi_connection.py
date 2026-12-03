"""Verify authenticated access to Kalshi's order API with a read-only request."""

import argparse
import base64
import json
import os
from pathlib import Path
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa


KALSHI_HOSTS = {
    "production": "https://external-api.kalshi.com",
    "demo": "https://external-api.demo.kalshi.co",
}
ORDERS_PATH = "/trade-api/v2/portfolio/orders"


class NoRedirect(HTTPRedirectHandler):
    """Keep signed request headers on the configured Kalshi host."""

    def redirect_request(self, request, file, code, message, headers, new_url):
        return None


def load_credentials():
    key_id = os.environ.get("KALSHI_API_KEY_ID", "").strip()
    key_file = os.environ.get("KALSHI_PRIVATE_KEY_PATH", "").strip()
    if not key_id or not key_file:
        raise ValueError("Set KALSHI_API_KEY_ID and KALSHI_PRIVATE_KEY_PATH before connecting.")
    if not key_id.isascii() or any(char.isspace() or not char.isprintable() for char in key_id):
        raise ValueError("KALSHI_API_KEY_ID must be the key ID shown in Kalshi API settings.")

    try:
        pem = Path(key_file).expanduser().read_bytes()
        key = serialization.load_pem_private_key(pem, password=None)
    except OSError as error:
        raise ValueError("Cannot read the file at KALSHI_PRIVATE_KEY_PATH.") from error
    except (ValueError, TypeError, UnsupportedAlgorithm) as error:
        raise ValueError("The file must be an unencrypted Kalshi private key in PEM format.") from error
    if not isinstance(key, (ed25519.Ed25519PrivateKey, rsa.RSAPrivateKey)):
        raise ValueError("Kalshi requires an Ed25519 or RSA private key.")
    return key_id, key


def signed_orders_request(environment, key_id, private_key):
    timestamp = str(time.time_ns() // 1_000_000)
    # Kalshi signs the path before the query parameters.
    message = f"{timestamp}GET{ORDERS_PATH}".encode("utf-8")
    if isinstance(private_key, ed25519.Ed25519PrivateKey):
        signature = private_key.sign(message)
    else:
        digest = hashes.SHA256()
        signature = private_key.sign(
            message, padding.PSS(mgf=padding.MGF1(digest), salt_length=digest.digest_size), digest
        )

    return Request(
        f"{KALSHI_HOSTS[environment]}{ORDERS_PATH}?limit=1",
        method="GET",
        headers={
            "Accept": "application/json",
            "KALSHI-ACCESS-KEY": key_id,
            "KALSHI-ACCESS-TIMESTAMP": timestamp,
            "KALSHI-ACCESS-SIGNATURE": base64.b64encode(signature).decode("ascii"),
        },
    )


def check_connection(environment):
    request = signed_orders_request(environment, *load_credentials())
    opener = build_opener(NoRedirect)
    with opener.open(request, timeout=12) as response:
        payload = json.load(response)
    if not isinstance(payload, dict) or not isinstance(payload.get("orders"), list):
        raise ValueError("Kalshi returned an unexpected response to the order API check.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--environment", choices=KALSHI_HOSTS, default="production")
    environment = parser.parse_args().environment
    try:
        check_connection(environment)
    except HTTPError as error:
        message = f"Kalshi {environment} returned HTTP {error.code}."
        if error.code in (401, 403):
            message += " Check the key, environment, and account access."
        print(message, file=sys.stderr)
        return 1
    except (URLError, TimeoutError):
        print(f"Could not reach Kalshi {environment}.", file=sys.stderr)
        return 1
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    print(f"Connected to the Kalshi {environment} orders API. Authenticated read access verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
