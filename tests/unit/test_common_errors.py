"""F01: error codes, HTTP mapping, retryable defaults and CADError (CONTRACTS C2)."""

from __future__ import annotations

import pytest

from common.errors import (
    HTTP_STATUS,
    RETRYABLE_BY_DEFAULT,
    CADError,
    ErrorCode,
    http_status,
    is_retryable_by_default,
)

# Verbatim from CONTRACTS.md C2. The enum must match this list exactly.
C2_CODES = {
    "UNKNOWN_OPERATION", "INVALID_OPERATION", "INVALID_PARAMETERS",
    "MISSING_REQUIRED_PARAMETER", "CLARIFICATION_REQUIRED", "PLAN_INVALID",
    "CAD_IR_INVALID", "ADAPTER_NOT_FOUND", "CAPABILITY_UNSUPPORTED",
    "CAD_NOT_INSTALLED", "CAD_VERSION_UNSUPPORTED", "LICENSE_UNAVAILABLE",
    "SESSION_UNAVAILABLE", "CAD_PROCESS_FAILED", "EXECUTION_FAILED",
    "EXECUTION_TIMEOUT", "DOCUMENT_NOT_FOUND", "DOCUMENT_LOCKED",
    "GEOMETRY_VALIDATION_FAILED", "VALIDATION_FAILED", "IMPORT_FAILED",
    "EXPORT_FAILED", "EXPORT_UNSUPPORTED", "APPROVAL_REQUIRED",
    "AUTHENTICATION_REQUIRED", "PERMISSION_DENIED", "LLM_UNAVAILABLE",
    "LLM_OUTPUT_INVALID", "NOT_FOUND", "CONFLICT", "RATE_LIMITED",
    "INTERNAL_ERROR",
}  # fmt: skip


def test_enum_matches_contract_c2_exactly() -> None:
    assert {code.value for code in ErrorCode} == C2_CODES
    assert len(ErrorCode) == 32


def test_every_code_has_an_http_status() -> None:
    assert set(HTTP_STATUS) == set(ErrorCode)
    for code in ErrorCode:
        status = http_status(code)
        assert isinstance(status, int)
        assert 400 <= status <= 599, code


def test_every_code_has_a_retryable_default() -> None:
    for code in ErrorCode:
        assert isinstance(is_retryable_by_default(code), bool)


def test_only_transient_codes_are_retryable_by_default() -> None:
    assert {code.value for code in RETRYABLE_BY_DEFAULT} == {
        "EXECUTION_TIMEOUT",
        "LLM_UNAVAILABLE",
        "SESSION_UNAVAILABLE",
        "RATE_LIMITED",
    }
    assert not is_retryable_by_default(ErrorCode.INVALID_PARAMETERS)


def test_cad_error_takes_default_retryable_from_code() -> None:
    error = CADError(ErrorCode.EXECUTION_TIMEOUT, "Timed out.")
    assert error.retryable is True
    assert error.http_status == 504


def test_cad_error_retryable_override_wins() -> None:
    error = CADError(ErrorCode.EXECUTION_TIMEOUT, "Timed out.", retryable=False)
    assert error.retryable is False


def test_cad_error_carries_code_message_details_and_correlation() -> None:
    error = CADError(
        ErrorCode.NOT_FOUND,
        "Missing.",
        details={"field": "doc"},
        correlation_id="c-1",
    )
    assert error.code is ErrorCode.NOT_FOUND
    assert error.message == "Missing."
    assert error.details == {"field": "doc"}
    assert error.correlation_id == "c-1"
    assert "NOT_FOUND" in str(error)


def test_unknown_code_string_is_rejected() -> None:
    with pytest.raises(ValueError):
        CADError("NOT_A_CODE", "x")  # type: ignore[arg-type]
