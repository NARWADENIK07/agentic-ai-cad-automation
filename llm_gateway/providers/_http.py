"""What the cloud providers share (F36): address and key checks, one POST, and the meaning of failures.

Messages and details never hold the key, the request, or the vendor's error text (it can quote the request).
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

import httpx

from common.errors import CADError, ErrorCode
from llm_gateway.models import Message, ModelInfo, Usage
from llm_gateway.providers.ollama import is_loopback_url

_CODE = re.compile(r"[a-z][a-z0-9_]{0,59}")
_KEY = re.compile(r"[\x21-\x7e]+")
_MODEL = re.compile(r"[A-Za-z0-9._:/@-]{1,120}")
_TRANSIENT = frozenset({408, 429})
_EXHAUSTED = frozenset({"insufficient_quota", "billing_error"})
_REASONS = {401: "key_refused", 403: "key_refused", 404: "model_not_found"}
_MESSAGES = {
    "key_refused": "{p} refused the API key. Check the {k} environment variable on the server.",
    "model_not_found": "{p} does not know the configured model.",
    "request_rejected": "{p} rejected the request (check the model name and settings).",
    "account_exhausted": "The account at {p} has no credit left.",
}
_OUTPUT_MESSAGES = {
    "model_refused": "The model refused to answer this request.",
    "output_truncated": "The model's answer was cut off because it was too long.",
    "schema_not_met": "The model did not return a valid structured answer.",
}


def checked_base_url(url: str) -> str:
    """``url`` without its last slash. It must be https, or http to this machine, and hold no credentials."""
    try:
        parts = urlsplit(url)
        ok = bool(parts.hostname) and parts.username is None and not parts.query
    except ValueError:
        ok = False
    if not ok or not (
        parts.scheme == "https" or (parts.scheme == "http" and is_loopback_url(url))
    ):
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The address of a model server must start with https:// (http:// only for this machine) and hold no credentials.",
        )
    return url.rstrip("/")


class HttpProvider:
    """Base of the HTTP providers. A subclass sets ``kind_name`` and ``default_key_env`` and implements ``chat``."""

    kind_name = "The model provider"
    default_key_env = ""

    def __init__(
        self,
        *,
        model: str,
        base_url: str,
        is_local: bool,
        provider_id: str,
        context_size: int = 200_000,
        api_key_env: str | None = None,
        environ: Mapping[str, str] | None = None,
        transport: httpx.BaseTransport | None = None,
        max_output_tokens: int = 4096,
        effort: str | None = None,
        vision: bool = False,
    ) -> None:
        self._base_url = checked_base_url(base_url)
        self._key_env = api_key_env or self.default_key_env
        self._environ = environ if environ is not None else os.environ
        self._transport = transport
        self._max_output_tokens = max_output_tokens
        self._effort = effort
        self._vision = vision
        self._info = ModelInfo(
            provider_id=provider_id,
            model_id=model,
            context_size=context_size,
            is_local=is_local,
        )

    @property
    def info(self) -> ModelInfo:
        return self._info

    @property
    def configured(self) -> bool:
        """True when a call can be made: the key variable is set, or no key is needed."""
        return self._info.is_local or bool(self._raw_key())

    def _raw_key(self) -> str:
        return (self._environ.get(self._key_env) or "").strip() if self._key_env else ""

    def _key(self) -> str | None:
        """The API key. ``None`` only for a server on this machine that needs none."""
        key = self._raw_key()
        if not key:
            if self._info.is_local:
                return None
            raise self._unavailable(
                "not_configured",
                f"{self._info.provider_id} is not configured: set the {self._key_env or 'api_key_env'} environment variable.",
            )
        if not _KEY.fullmatch(key):
            raise self._unavailable(
                "key_unreadable",
                f"The value of {self._key_env} is not a usable API key.",
            )
        return key

    def _check_images(self, messages: list[Message]) -> None:
        if not self._vision and any(m.images for m in messages):
            raise CADError(
                ErrorCode.CAPABILITY_UNSUPPORTED,
                f"{self._info.provider_id} does not read images here.",
                retryable=False,
                details={
                    "provider": self._info.provider_id,
                    "reason": "images_unsupported",
                },
            )

    def _unavailable(
        self, reason: str, message: str, *, retryable: bool = False, **details: Any
    ) -> CADError:
        return CADError(
            ErrorCode.LLM_UNAVAILABLE,
            message,
            retryable=retryable,
            details={
                "provider": self._info.provider_id,
                "reason": reason,
                **details,
            },
        )

    def _unreadable(self) -> CADError:
        return self._unavailable(
            "unreadable_answer", "The model server returned an unreadable answer."
        )

    def _no_answer(self, reason: str, usage: Usage) -> CADError:
        """The call worked and is billed, but there is no answer to use. ``usage`` goes into the details."""
        return CADError(
            ErrorCode.LLM_OUTPUT_INVALID,
            _OUTPUT_MESSAGES[reason],
            retryable=False,
            details={
                "provider": self._info.provider_id,
                "reason": reason,
                "usage": usage.model_dump(exclude={"calls"}),
            },
        )

    def _served_model(self, payload: dict[str, Any]) -> str:
        """The model id the server reports (it can be a dated version of the configured one)."""
        named = payload.get("model")
        if isinstance(named, str) and _MODEL.fullmatch(named):
            return named
        return self._info.model_id

    def _post(
        self,
        path: str,
        body: dict[str, Any],
        headers: dict[str, str],
        timeout_seconds: float,
    ) -> dict[str, Any]:
        """One POST. Returns the JSON object, or raises ``CADError`` (``retryable`` only for transient failures)."""
        try:
            with httpx.Client(
                transport=self._transport,
                timeout=timeout_seconds,
                follow_redirects=False,
            ) as client:
                response = client.post(
                    f"{self._base_url}{path}", json=body, headers=headers
                )
        except httpx.TransportError as exc:
            raise self._unavailable(
                type(exc).__name__,
                "The model server did not answer.",
                retryable=True,
            ) from None  # the exception holds the request with its headers
        if response.status_code != 200:
            raise self._failure(response)
        try:
            payload = response.json()
        except ValueError:
            raise self._unreadable() from None
        if not isinstance(payload, dict):
            raise self._unreadable()
        return payload

    def _failure(self, response: httpx.Response) -> CADError:
        status, vendor = response.status_code, _vendor_error(response)
        details: dict[str, Any] = {"status": status}
        if vendor:
            details["vendor_error"] = vendor
        if vendor not in _EXHAUSTED and (status in _TRANSIENT or status >= 500):
            wait = _retry_after(response)
            if wait is not None:
                details["retry_after_seconds"] = wait
            return self._unavailable(
                "temporarily_unavailable",
                "The model server is temporarily unavailable.",
                retryable=True,
                **details,
            )
        reason = (
            "account_exhausted"
            if vendor in _EXHAUSTED
            else _REASONS.get(status, "request_rejected")
        )
        text = _MESSAGES[reason].format(p=self.kind_name, k=self._key_env)
        return self._unavailable(reason, text, **details)


def _vendor_error(response: httpx.Response) -> str | None:
    """The vendor's error code (a fixed word such as ``rate_limit_error``), never its message."""
    try:
        error = response.json()["error"]
        found = [error.get("code"), error.get("type")]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return next((c for c in found if isinstance(c, str) and _CODE.fullmatch(c)), None)


def _retry_after(response: httpx.Response) -> float | None:
    """``Retry-After`` in seconds. A date is ignored."""
    raw = response.headers.get("retry-after", "").strip()
    return float(raw) if re.fullmatch(r"\d{1,6}(?:\.\d+)?", raw) else None


def tokens(usage: Any, *names: str) -> int:
    """The sum of the named counts of a vendor's ``usage`` object; what is missing counts as 0."""
    if not isinstance(usage, dict):
        return 0
    values = (usage.get(n) for n in names)
    return sum(v for v in values if isinstance(v, int) and v > 0)
