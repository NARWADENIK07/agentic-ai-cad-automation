"""Structured JSON logging with correlation ids and secret redaction.

Usage::

    from common.logging import get_logger, log_context, configure_logging

    configure_logging()
    log = get_logger("cad_engine.executor")
    with log_context(correlation_id=cid, operation_id=op):
        log.info("run started", extra={"fields": {"api_key": "x", "n": 3}})

``extra={"fields": {...}}`` is the only supported way to attach structured data.
Every ``fields`` payload passes through ``redact()``, so keys such as
``password``, ``token``, ``api_key``, ``secret`` and ``authorization`` (at any
depth) are replaced by ``[REDACTED]``.

Importing this module has no side effects. Call ``configure_logging()`` once at
process start.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import IO, Any, Final

REDACTED: Final[str] = "[REDACTED]"

# Matched against a key with case, "-", "_" and spaces removed, as a substring.
_SENSITIVE_KEY_PARTS: Final[tuple[str, ...]] = (
    "password",
    "passwd",
    "token",
    "apikey",
    "secret",
    "authorization",
    "grant",  # F19: bridge command grants and the session grant key
    "pairing",  # F19: pairing codes
)
_NON_ALNUM_RE: Final = re.compile(r"[^a-z0-9]")

# F30-06: secrets that travel inside text have no key name. Order matters: URL credentials and bearer tokens first, so the
# generic ``name=value`` rule does not eat the word "Bearer" and leave the token behind.
_TEXT_RULES: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    (re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9._~+/=\-]{4,}"), r"\1 [REDACTED]"),
    (
        re.compile(r"(?i)\b([a-z][a-z0-9+.\-]*://[^\s:/@]+):[^\s@/]+@"),
        r"\1:[REDACTED]@",
    ),
    (
        re.compile(r"\beyJ[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]*"),
        "[REDACTED]",
    ),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"), "[REDACTED]"),
    (re.compile(r"\bcbs_[A-Za-z0-9_\-]{16,}"), "[REDACTED]"),
    (re.compile(r"\bcas_[A-Za-z0-9_\-]{16,}"), "[REDACTED]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), "[REDACTED]"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "[REDACTED]"),
    (
        re.compile(
            r"(?i)\b(api[_-]?key|token|secret|password|passwd|authorization)\b(\s*[=:]\s*)(?!\[REDACTED\])[^\s,;]+"
        ),
        r"\1\2[REDACTED]",
    ),
)

_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)
_operation_id: ContextVar[str | None] = ContextVar("operation_id", default=None)

_HANDLER_MARK: Final[str] = "_cad_studio_handler"


def is_sensitive_key(key: object) -> bool:
    """Return True when a key name looks like it holds a secret."""
    normalized = _NON_ALNUM_RE.sub("", str(key).lower())
    return any(part in normalized for part in _SENSITIVE_KEY_PARTS)


def scrub_text(text: str) -> str:
    """Mask secret-shaped substrings (bearer tokens, JWTs, provider keys, device secrets, URL passwords, ``key=value``)."""
    for pattern, replacement in _TEXT_RULES:
        text = pattern.sub(replacement, text)
    return text


def redact(value: Any) -> Any:
    """Return a copy of ``value`` with secret-looking entries replaced.

    Recurses into mappings, lists, tuples and sets. The input is not modified.
    """
    if isinstance(value, Mapping):
        return {
            key: (REDACTED if is_sensitive_key(key) else redact(item))
            for key, item in value.items()
        }
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact(item) for item in value)
    if isinstance(value, set):
        return {redact(item) for item in value}
    return value


@contextmanager
def log_context(
    *,
    correlation_id: str | None = None,
    operation_id: str | None = None,
) -> Iterator[None]:
    """Attach correlation and operation ids to every record logged inside the block."""
    correlation_token = _correlation_id.set(correlation_id)
    operation_token = _operation_id.set(operation_id)
    try:
        yield
    finally:
        _operation_id.reset(operation_token)
        _correlation_id.reset(correlation_token)


def current_correlation_id() -> str | None:
    """Return the correlation id bound by the innermost ``log_context``."""
    return _correlation_id.get()


def current_operation_id() -> str | None:
    """Return the operation id bound by the innermost ``log_context``."""
    return _operation_id.get()


class ContextFilter(logging.Filter):
    """Copies the bound correlation and operation ids onto each record."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "correlation_id"):
            record.correlation_id = _correlation_id.get()
        if not hasattr(record, "operation_id"):
            record.operation_id = _operation_id.get()
        return True


class RedactionFilter(logging.Filter):
    """Redacts secret-looking keys in ``record.fields`` before any formatter sees it."""

    def filter(self, record: logging.LogRecord) -> bool:
        fields = getattr(record, "fields", None)
        if fields is not None:
            record.fields = redact(fields)
        return True


class JsonFormatter(logging.Formatter):
    """Formats each record as one JSON object per line (UTC timestamp)."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname,
            "logger": record.name,
            "message": scrub_text(record.getMessage()),
            "correlation_id": getattr(record, "correlation_id", None),
            "operation_id": getattr(record, "operation_id", None),
        }
        fields = getattr(record, "fields", None)
        if fields is not None:
            payload["fields"] = fields
        if record.exc_info:
            # Tracebacks belong in protected logs only; never in user-facing text.
            payload["exception"] = scrub_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str, ensure_ascii=False)


def get_logger(name: str) -> logging.Logger:
    """Return a standard library logger. Configure output with ``configure_logging``."""
    return logging.getLogger(name)


def configure_logging(
    level: str | int = "INFO",
    *,
    stream: IO[str] | None = None,
) -> logging.Handler:
    """Install a JSON handler with the context and redaction filters on the root logger.

    Calling it again replaces the previous handler instead of adding another.

    Returns:
        The installed handler.
    """
    root = logging.getLogger()
    for existing in list(root.handlers):
        if getattr(existing, _HANDLER_MARK, False):
            root.removeHandler(existing)

    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(ContextFilter())
    handler.addFilter(RedactionFilter())
    setattr(handler, _HANDLER_MARK, True)
    root.addHandler(handler)
    root.setLevel(level)
    return handler
