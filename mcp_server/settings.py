"""Settings from the environment. The token is never printed."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

URL_ENV = "CADSTUDIO_URL"
WEB_URL_ENV = "CADSTUDIO_WEB_URL"
TOKEN_ENV = "CADSTUDIO_ASSISTANT_TOKEN"
TOKEN_PREFIX = "cas_"
LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})


class SetupError(Exception):
    """The server must not start, or must not go on. The text is for the person who set it up."""


@dataclass(frozen=True)
class Settings:
    url: str
    web_url: str
    token: str = field(repr=False)

    @property
    def is_loopback(self) -> bool:
        return urlsplit(self.url).hostname in LOOPBACK


def _origin(name: str, value: str) -> str:
    """``scheme://host[:port]``. Plain ``http`` only to this computer, because the token travels with every call."""
    try:
        parts = urlsplit(value.strip())
        host, _ = parts.hostname, parts.port  # .port raises on a bad number
    except ValueError:
        host = None
    if (
        host is None
        or parts.username is not None
        or parts.password is not None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
    ):
        raise SetupError(f"{name} must look like http://127.0.0.1:8000.")
    if parts.scheme != "https" and not (parts.scheme == "http" and host in LOOPBACK):
        raise SetupError(f"{name} must use https, except for this computer.")
    return f"{parts.scheme}://{parts.netloc}"


def load(environ: Mapping[str, str]) -> Settings:
    url = _origin(URL_ENV, environ.get(URL_ENV, "") or "http://127.0.0.1:8000")
    token = environ.get(TOKEN_ENV, "").strip()
    if not token.startswith(TOKEN_PREFIX) or not token.isascii():
        raise SetupError(
            f"{TOKEN_ENV} must hold an assistant token ({TOKEN_PREFIX}...). Create one in the web app: Settings, Assistants."
        )
    web = environ.get(WEB_URL_ENV, "")
    return Settings(url, _origin(WEB_URL_ENV, web) if web else url, token)
