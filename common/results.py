"""Result envelope (CONTRACTS C1) and conversion of legacy result dicts.

Every service, adapter and executor call returns ``ResultEnvelope[T]``.
Invariant: ``ok`` is true exactly when ``error`` is None, and ``data`` is
None on failure.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Generic, Self, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from common.errors import CADError, ErrorCode, is_retryable_by_default

T = TypeVar("T")


class Warning(BaseModel):  # noqa: A001 - name fixed by the F01 spec
    """A non-fatal notice attached to a result. Safe for users."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str


class Diagnostics(BaseModel):
    """Non-secret call metadata. All fields optional."""

    model_config = ConfigDict(extra="forbid")

    operation_id: str | None = None
    adapter_id: str | None = None
    duration_ms: int | None = Field(default=None, ge=0)


class ErrorInfo(BaseModel):
    """Error part of a failed envelope (CONTRACTS C1)."""

    model_config = ConfigDict(extra="forbid")

    code: ErrorCode
    message: str
    retryable: bool
    details: dict[str, Any] = Field(default_factory=dict)
    correlation_id: str | None = None


class ResultEnvelope(BaseModel, Generic[T]):
    """Generic C1 envelope. Build instances with ``ok()`` or ``fail()``."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    data: T | None = None
    error: ErrorInfo | None = None
    warnings: list[Warning] = Field(default_factory=list)
    diagnostics: Diagnostics = Field(default_factory=Diagnostics)

    @model_validator(mode="after")
    def _check_invariant(self) -> Self:
        if self.ok != (self.error is None):
            raise ValueError("ok must be true exactly when error is None")
        if not self.ok and self.data is not None:
            raise ValueError("data must be None when the result is a failure")
        return self

    @classmethod
    def ok_result(
        cls,
        data: T,
        *,
        warnings: Iterable[Warning] = (),
        diagnostics: Diagnostics | None = None,
    ) -> Self:
        """Build a success envelope."""
        return cls(
            ok=True,
            data=data,
            error=None,
            warnings=list(warnings),
            diagnostics=diagnostics or Diagnostics(),
        )

    @classmethod
    def fail(
        cls,
        code: ErrorCode,
        message: str,
        *,
        retryable: bool | None = None,
        details: dict[str, Any] | None = None,
        correlation_id: str | None = None,
        warnings: Iterable[Warning] = (),
        diagnostics: Diagnostics | None = None,
    ) -> Self:
        """Build a failure envelope. ``retryable`` defaults to the code's flag."""
        code = ErrorCode(code)
        return cls(
            ok=False,
            data=None,
            error=ErrorInfo(
                code=code,
                message=message,
                retryable=(
                    is_retryable_by_default(code) if retryable is None else retryable
                ),
                details=dict(details or {}),
                correlation_id=correlation_id,
            ),
            warnings=list(warnings),
            diagnostics=diagnostics or Diagnostics(),
        )

    @classmethod
    def from_error(
        cls,
        exc: CADError,
        *,
        diagnostics: Diagnostics | None = None,
    ) -> Self:
        """Build a failure envelope from a ``CADError``."""
        return cls.fail(
            exc.code,
            exc.message,
            retryable=exc.retryable,
            details=exc.details,
            correlation_id=exc.correlation_id,
            diagnostics=diagnostics,
        )


# Keys of the legacy executor report that carry raw process output. They stay
# out of ``data``; the executor already writes them to its protected log.
_LEGACY_RAW_OUTPUT_KEYS = frozenset({"stdout", "stderr"})


def from_legacy_result(
    legacy: Mapping[str, Any],
    *,
    operation_id: str | None = None,
    adapter_id: str | None = None,
    correlation_id: str | None = None,
) -> ResultEnvelope[dict[str, Any]]:
    """Convert a legacy executor/service report dict into a C1 envelope.

    Expected legacy shape (``CADExecutor.run_macro`` report): ``success`` (bool),
    ``status`` (``SUCCESS``/``FAILED``/``TIMEOUT``), ``return_code`` (int or None),
    ``timed_out`` (bool), ``duration_seconds`` (float), plus other keys.

    On success, ``data`` is the report without ``stdout``/``stderr``. On failure,
    the message is generic text built from the status and exit code, so no raw
    process output or filesystem path reaches the user.

    Args:
        legacy: The legacy report dict.
        operation_id: Copied into ``diagnostics.operation_id``.
        adapter_id: Copied into ``diagnostics.adapter_id``.
        correlation_id: Copied into ``error.correlation_id`` on failure.

    Returns:
        A success envelope, a failure envelope, or ``INTERNAL_ERROR`` when the
        input has no boolean ``success`` key.
    """
    duration_seconds = legacy.get("duration_seconds")
    duration_ms: int | None = None
    if isinstance(duration_seconds, (int, float)) and not isinstance(
        duration_seconds, bool
    ):
        duration_ms = max(0, round(float(duration_seconds) * 1000))
    diagnostics = Diagnostics(
        operation_id=operation_id,
        adapter_id=adapter_id,
        duration_ms=duration_ms,
    )

    success = legacy.get("success")
    if not isinstance(success, bool):
        return ResultEnvelope.fail(
            ErrorCode.INTERNAL_ERROR,
            "The CAD engine returned an unrecognised result.",
            correlation_id=correlation_id,
            diagnostics=diagnostics,
        )

    if success:
        data = {
            key: value
            for key, value in legacy.items()
            if key not in _LEGACY_RAW_OUTPUT_KEYS
        }
        return ResultEnvelope.ok_result(data, diagnostics=diagnostics)

    status = legacy.get("status")
    return_code = legacy.get("return_code")
    timed_out = legacy.get("timed_out") is True or status == "TIMEOUT"

    details: dict[str, Any] = {}
    if isinstance(status, str):
        details["status"] = status
    if isinstance(return_code, int) and not isinstance(return_code, bool):
        details["return_code"] = return_code

    if timed_out:
        return ResultEnvelope.fail(
            ErrorCode.EXECUTION_TIMEOUT,
            "The CAD operation exceeded its time limit.",
            details=details,
            correlation_id=correlation_id,
            diagnostics=diagnostics,
        )
    if "return_code" in details and details["return_code"] != 0:
        return ResultEnvelope.fail(
            ErrorCode.CAD_PROCESS_FAILED,
            f"The CAD process exited with code {details['return_code']}.",
            details=details,
            correlation_id=correlation_id,
            diagnostics=diagnostics,
        )
    return ResultEnvelope.fail(
        ErrorCode.EXECUTION_FAILED,
        "The CAD operation failed.",
        details=details,
        correlation_id=correlation_id,
        diagnostics=diagnostics,
    )
