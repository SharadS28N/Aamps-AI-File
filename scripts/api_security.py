"""Authentication helpers for the Jarvis HTTP API."""

import hmac
import ipaddress


def is_loopback_address(address: str) -> bool:
    if address.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(address.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def is_api_request_authorized(remote_address: str, authorization: str, token: str) -> bool:
    if is_loopback_address(remote_address):
        return True
    if not token or not token.isascii() or not authorization.isascii():
        return False
    return hmac.compare_digest(authorization, f"Bearer {token}")


def validate_bind_host(host: str, token: str) -> None:
    if is_loopback_address(host):
        return
    if len(token) < 32 or not token.isascii() or not token.isprintable():
        raise ValueError(
            "CLOCK_BIND_HOST must be loopback unless JARVIS_API_TOKEN is an ASCII token of at least 32 characters"
        )
