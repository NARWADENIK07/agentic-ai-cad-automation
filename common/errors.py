"""Stable error codes, HTTP mapping and the CADError exception (CONTRACTS C2, C11).

Messages on ``CADError`` are safe for users: no stack traces, secrets or
filesystem details. Put diagnostic detail in logs, not in ``message``.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Final


class ErrorCode(StrEnum):
    """Stable error code strings. The values are the contract; do not rename them."""

    UNKNOWN_OPERATION = "UNKNOWN_OPERATION"
    INVALID_OPERATION = "INVALID_OPERATION"
    INVALID_PARAMETERS = "INVALID_PARAMETERS"
    MISSING_REQUIRED_PARAMETER = "MISSING_REQUIRED_PARAMETER"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    PLAN_INVALID = "PLAN_INVALID"
    CAD_IR_INVALID = "CAD_IR_INVALID"
    ADAPTER_NOT_FOUND = "ADAPTER_NOT_FOUND"
    CAPABILITY_UNSUPPORTED = "CAPABILITY_UNSUPPORTED"
    CAD_NOT_INSTALLED = "CAD_NOT_INSTALLED"
    CAD_VERSION_UNSUPPORTED = "CAD_VERSION_UNSUPPORTED"
    LICENSE_UNAVAILABLE = "LICENSE_UNAVAILABLE"
    SESSION_UNAVAILABLE = "SESSION_UNAVAILABLE"
    CAD_PROCESS_FAILED = "CAD_PROCESS_FAILED"
    EXECUTION_FAILED = "EXECUTION_FAILED"
    EXECUTION_TIMEOUT = "EXECUTION_TIMEOUT"
    DOCUMENT_NOT_FOUND = "DOCUMENT_NOT_FOUND"
    DOCUMENT_LOCKED = "DOCUMENT_LOCKED"
    GEOMETRY_VALIDATION_FAILED = "GEOMETRY_VALIDATION_FAILED"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    IMPORT_FAILED = "IMPORT_FAILED"
    EXPORT_FAILED = "EXPORT_FAILED"
    EXPORT_UNSUPPORTED = "EXPORT_UNSUPPORTED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    AUTHENTICATION_REQUIRED = "AUTHENTICATION_REQUIRED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    LLM_OUTPUT_INVALID = "LLM_OUTPUT_INVALID"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    RATE_LIMITED = "RATE_LIMITED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


# HTTP status for each code (ADR D-011). Every ErrorCode must appear here.
HTTP_STATUS: Final[dict[ErrorCode, int]] = {
    ErrorCode.UNKNOWN_OPERATION: 404,
    ErrorCode.INVALID_OPERATION: 400,
    ErrorCode.INVALID_PARAMETERS: 422,
    ErrorCode.MISSING_REQUIRED_PARAMETER: 422,
    ErrorCode.CLARIFICATION_REQUIRED: 422,
    ErrorCode.PLAN_INVALID: 422,
    ErrorCode.CAD_IR_INVALID: 422,
    ErrorCode.ADAPTER_NOT_FOUND: 404,
    ErrorCode.CAPABILITY_UNSUPPORTED: 422,
    ErrorCode.CAD_NOT_INSTALLED: 503,
    ErrorCode.CAD_VERSION_UNSUPPORTED: 503,
    ErrorCode.LICENSE_UNAVAILABLE: 503,
    ErrorCode.SESSION_UNAVAILABLE: 503,
    ErrorCode.CAD_PROCESS_FAILED: 500,
    ErrorCode.EXECUTION_FAILED: 500,
    ErrorCode.EXECUTION_TIMEOUT: 504,
    ErrorCode.DOCUMENT_NOT_FOUND: 404,
    ErrorCode.DOCUMENT_LOCKED: 423,
    ErrorCode.GEOMETRY_VALIDATION_FAILED: 422,
    ErrorCode.VALIDATION_FAILED: 422,
    ErrorCode.IMPORT_FAILED: 422,
    ErrorCode.EXPORT_FAILED: 500,
    ErrorCode.EXPORT_UNSUPPORTED: 422,
    ErrorCode.APPROVAL_REQUIRED: 409,
    ErrorCode.AUTHENTICATION_REQUIRED: 401,
    ErrorCode.PERMISSION_DENIED: 403,
    ErrorCode.LLM_UNAVAILABLE: 503,
    ErrorCode.LLM_OUTPUT_INVALID: 502,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.CONFLICT: 409,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.INTERNAL_ERROR: 500,
}

# Only transient failures may be retryable (CONTRACTS C2).
RETRYABLE_BY_DEFAULT: Final[frozenset[ErrorCode]] = frozenset(
    {
        ErrorCode.EXECUTION_TIMEOUT,
        ErrorCode.LLM_UNAVAILABLE,
        ErrorCode.SESSION_UNAVAILABLE,
        ErrorCode.RATE_LIMITED,
    }
)


def http_status(code: ErrorCode) -> int:
    """Return the HTTP status for an error code."""
    return HTTP_STATUS[ErrorCode(code)]


def is_retryable_by_default(code: ErrorCode) -> bool:
    """Return the default ``retryable`` flag for an error code."""
    return ErrorCode(code) in RETRYABLE_BY_DEFAULT


class CADError(Exception):
    """Base exception carrying a C2 error code and a user-safe message.

    Args:
        code: Stable error code.
        message: Safe, user-facing text. No stack traces, secrets or paths.
        retryable: Overrides the code's default retryable flag when given.
        details: Structured, non-secret extra information.
        correlation_id: Request correlation id, if known.
    """

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        retryable: bool | None = None,
        details: dict[str, Any] | None = None,
        correlation_id: str | None = None,
    ) -> None:
        self.code: ErrorCode = ErrorCode(code)
        self.message: str = message
        self.retryable: bool = (
            is_retryable_by_default(self.code) if retryable is None else retryable
        )
        self.details: dict[str, Any] = dict(details or {})
        self.correlation_id: str | None = correlation_id
        super().__init__(f"{self.code.value}: {message}")

    @property
    def http_status(self) -> int:
        """HTTP status for this error's code."""
        return http_status(self.code)
