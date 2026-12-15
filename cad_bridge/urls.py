"""Server URL rules for the bridge (F19): TLS everywhere except loopback development."""

from __future__ import annotations

from urllib.parse import urlsplit

LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})
CONNECT_PATH = "/api/v1/bridge/connect"
PAIR_PATH = "/api/v1/bridge/pair"


class InsecureServerError(ValueError):
    """The URL is not allowed: plain text to a non-loopback host, or not an http(s)/ws(s) URL."""


def _split(server: str) -> tuple[str, str, str]:
    parts = urlsplit(server.strip())
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https", "ws", "wss") or not parts.hostname:
        raise InsecureServerError("The server must be an https:// (or wss://) URL.")
    secure = scheme in ("https", "wss")
    if not secure and parts.hostname.lower() not in LOOPBACK:
        raise InsecureServerError(
            "Plain http:// or ws:// is allowed for localhost only. Use https://."
        )
    if parts.username or parts.password:
        raise InsecureServerError("Do not put credentials in the server URL.")
    return ("https" if secure else "http"), parts.netloc, parts.path.rstrip("/")


def http_base(server: str) -> str:
    scheme, netloc, path = _split(server)
    return f"{scheme}://{netloc}{path}"


def websocket_url(server: str) -> str:
    scheme, netloc, path = _split(server)
    return f"{'wss' if scheme == 'https' else 'ws'}://{netloc}{path}{CONNECT_PATH}"


def pair_url(server: str) -> str:
    return http_base(server) + PAIR_PATH
