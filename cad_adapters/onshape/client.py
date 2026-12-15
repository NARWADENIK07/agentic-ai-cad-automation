"""Thin Onshape REST client (F28): request signing, retries and C2 error mapping.

Credentials come from the environment only (``ONSHAPE_ACCESS_KEY``, ``ONSHAPE_SECRET_KEY``,
optional ``ONSHAPE_BASE_URL``). They never appear in a message, a detail or a log.
The transport is injectable so tests replay fixtures and never use the network.

Signing follows Onshape's "request signature" scheme (checked 2026-12-15 against
https://onshape-public.github.io/docs/auth/apikeys/): headers ``Date``, ``On-Nonce``,
``Content-Type`` and ``Authorization: On <key>:HmacSHA256:<base64 signature>``; the signed string is
``method \\n nonce \\n date \\n content-type \\n path \\n query \\n`` in lower case.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import string
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from email.utils import formatdate
from typing import Any
from urllib.parse import urlsplit

import httpx

from common.errors import CADError, ErrorCode
from common.logging import get_logger

logger = get_logger(__name__)
DEFAULT_BASE_URL = "https://cad.onshape.com"
ENV_ACCESS = "ONSHAPE_ACCESS_KEY"
ENV_SECRET = "ONSHAPE_SECRET_KEY"
ENV_BASE = "ONSHAPE_BASE_URL"
MAX_RATE_RETRIES = 2
MAX_RETRY_AFTER_SECONDS = 30.0
MAX_REDIRECTS = 3
_NONCE_CHARS = string.ascii_letters + string.digits


@dataclass(frozen=True)
class Credentials:
    access_key: str
    secret_key: str
    base_url: str = DEFAULT_BASE_URL

    def __repr__(self) -> str:  # never print the keys
        return f"Credentials(base_url={self.base_url!r}, keys=<hidden>)"


def credentials_from_environment(
    env: Mapping[str, str] | None = None,
) -> Credentials | None:
    """Read credentials; ``None`` when either key is missing."""
    env = os.environ if env is None else env
    access, secret = env.get(ENV_ACCESS, "").strip(), env.get(ENV_SECRET, "").strip()
    if not access or not secret:
        return None
    return Credentials(
        access, secret, (env.get(ENV_BASE) or DEFAULT_BASE_URL).rstrip("/")
    )


def signing_string(
    method: str, nonce: str, date: str, content_type: str, path: str, query: str
) -> str:
    return f"{method}\n{nonce}\n{date}\n{content_type}\n{path}\n{query}\n".lower()


def sign(secret_key: str, text: str) -> str:
    return base64.b64encode(
        hmac.new(secret_key.encode(), text.encode(), hashlib.sha256).digest()
    ).decode()


class OnshapeClient:
    """Signed JSON requests. Every failure is a ``CADError`` with a C2 code."""

    def __init__(
        self,
        credentials: Credentials,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout_seconds: float = 30.0,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._credentials = credentials
        self._http = httpx.Client(
            transport=transport, timeout=timeout_seconds, follow_redirects=False
        )
        self._sleep = sleep
        self._now = now
        self.calls = 0  # every HTTP request sent; the annual quota counts them

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------------ signing
    def _headers(
        self, method: str, url: str, content_type: str, accept: str
    ) -> dict[str, str]:
        parts = urlsplit(url)
        nonce = "".join(secrets.choice(_NONCE_CHARS) for _ in range(25))
        date = formatdate(self._now(), usegmt=True)
        text = signing_string(
            method, nonce, date, content_type, parts.path, parts.query
        )
        signature = sign(self._credentials.secret_key, text)
        return {
            "Date": date,
            "On-Nonce": nonce,
            "Content-Type": content_type,
            "Accept": accept,
            "Authorization": f"On {self._credentials.access_key}:HmacSHA256:{signature}",
        }

    # ------------------------------------------------------------ requests
    def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: Mapping[str, Any] | None = None,
        accept: str = "application/json",
        raw: bool = False,
    ) -> Any:
        """Send one signed request. Returns parsed JSON, or bytes when ``raw``."""
        url = self._credentials.base_url + path
        if params:
            url = str(httpx.URL(url, params=dict(params)))
        rate_retries = 0
        redirects = 0
        while True:
            headers = self._headers(method, url, "application/json", accept)
            self.calls += 1
            try:
                response = self._http.request(method, url, headers=headers, json=json)
            except httpx.TimeoutException as exc:
                raise CADError(
                    ErrorCode.EXECUTION_TIMEOUT,
                    "Onshape did not answer in time.",
                    retryable=True,
                ) from exc
            except httpx.HTTPError as exc:
                raise CADError(
                    ErrorCode.SESSION_UNAVAILABLE,
                    "Onshape could not be reached.",
                    retryable=True,
                    details={"reason": type(exc).__name__},
                ) from exc
            status = response.status_code
            if status in (301, 302, 303, 307, 308) and redirects < MAX_REDIRECTS:
                location = response.headers.get("Location")
                if (
                    location
                ):  # the redirect needs a fresh signature (host and query differ)
                    url = str(httpx.URL(url).join(location))
                    redirects += 1
                    continue
            if status == 429:
                wait = _retry_after(response)
                if rate_retries < MAX_RATE_RETRIES and wait <= MAX_RETRY_AFTER_SECONDS:
                    rate_retries += 1
                    self._sleep(wait)
                    continue
                raise CADError(
                    ErrorCode.RATE_LIMITED,
                    "Onshape is rate limiting this client.",
                    retryable=True,
                    details={"retry_after": wait},
                )
            if 200 <= status < 300:
                if raw:
                    return response.content
                if not response.content:
                    return {}
                try:
                    return response.json()
                except ValueError as exc:
                    raise CADError(
                        ErrorCode.EXECUTION_FAILED,
                        "Onshape sent a reply that is not JSON.",
                    ) from exc
            raise _error_for(status)


def _retry_after(response: httpx.Response) -> float:
    try:
        return max(0.0, float(response.headers.get("Retry-After", "1")))
    except ValueError:
        return 1.0


def _error_for(status: int) -> CADError:
    details = {"http_status": status}
    if status in (401, 403):
        return CADError(
            ErrorCode.PERMISSION_DENIED,
            "Onshape refused the credentials or the access.",
            details=details,
        )
    if status == 402:
        return CADError(
            ErrorCode.RATE_LIMITED,
            "The Onshape annual API call quota is used up.",
            retryable=False,
            details=details,
        )
    if status == 404:
        return CADError(
            ErrorCode.DOCUMENT_NOT_FOUND,
            "Onshape has no such document or element.",
            details=details,
        )
    if status in (400, 409, 422):
        return CADError(
            ErrorCode.EXECUTION_FAILED, "Onshape rejected the request.", details=details
        )
    if status >= 500:
        return CADError(
            ErrorCode.SESSION_UNAVAILABLE,
            "Onshape had a server error.",
            retryable=True,
            details=details,
        )
    return CADError(
        ErrorCode.EXECUTION_FAILED,
        f"Onshape answered with status {status}.",
        details=details,
    )
