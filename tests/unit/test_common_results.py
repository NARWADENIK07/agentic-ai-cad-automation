"""F01: result envelope invariant, JSON round trip and legacy conversion (CONTRACTS C1)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from common.errors import CADError, ErrorCode
from common.results import (
    Diagnostics,
    ErrorInfo,
    ResultEnvelope,
    Warning,
    from_legacy_result,
)


def test_ok_result_has_no_error_and_round_trips_json() -> None:
    envelope = ResultEnvelope[dict[str, int]].ok_result(
        {"solids": 1},
        warnings=[Warning(code="W1", message="Small hole.")],
        diagnostics=Diagnostics(
            operation_id="op_1", adapter_id="freecad", duration_ms=12
        ),
    )
    assert envelope.ok is True
    assert envelope.error is None
    restored = ResultEnvelope[dict[str, int]].model_validate_json(
        envelope.model_dump_json()
    )
    assert restored == envelope


def test_fail_uses_code_default_retryable_and_round_trips() -> None:
    envelope = ResultEnvelope[dict[str, int]].fail(
        ErrorCode.EXECUTION_TIMEOUT,
        "The CAD operation exceeded its time limit.",
        correlation_id="c-9",
    )
    assert envelope.ok is False
    assert envelope.data is None
    assert envelope.error is not None
    assert envelope.error.retryable is True
    restored = ResultEnvelope[dict[str, int]].model_validate_json(
        envelope.model_dump_json()
    )
    assert restored == envelope


def test_failure_json_matches_contract_c1_shape() -> None:
    envelope = ResultEnvelope.fail(ErrorCode.NOT_FOUND, "Missing.")
    payload = envelope.model_dump(mode="json")
    assert set(payload) == {"ok", "data", "error", "warnings", "diagnostics"}
    assert set(payload["error"]) == {
        "code",
        "message",
        "retryable",
        "details",
        "correlation_id",
    }
    assert payload["error"]["code"] == "NOT_FOUND"


def test_ok_true_with_error_raises() -> None:
    with pytest.raises(ValidationError):
        ResultEnvelope(
            ok=True,
            data={},
            error=ErrorInfo(code=ErrorCode.NOT_FOUND, message="x", retryable=False),
        )


def test_ok_false_without_error_raises() -> None:
    with pytest.raises(ValidationError):
        ResultEnvelope(ok=False, data=None, error=None)


def test_failure_with_data_raises() -> None:
    with pytest.raises(ValidationError):
        ResultEnvelope(
            ok=False,
            data={"x": 1},
            error=ErrorInfo(code=ErrorCode.NOT_FOUND, message="x", retryable=False),
        )


def test_extra_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        ResultEnvelope(ok=True, data=None, error=None, surprise=1)  # type: ignore[call-arg]


def test_from_error_copies_code_message_and_details() -> None:
    exc = CADError(
        ErrorCode.PERMISSION_DENIED, "Not allowed.", details={"scope": "doc"}
    )
    envelope = ResultEnvelope.from_error(exc)
    assert envelope.error is not None
    assert envelope.error.code is ErrorCode.PERMISSION_DENIED
    assert envelope.error.details == {"scope": "doc"}
    assert envelope.error.retryable is False


def test_legacy_success_sample_converts_to_ok_without_raw_output() -> None:
    legacy = {
        "success": True,
        "status": "SUCCESS",
        "return_code": 0,
        "macro": "create_box.FCMacro",
        "duration_seconds": 1.2,
        "stdout": "raw output",
        "stderr": "",
        "timed_out": False,
    }
    envelope = from_legacy_result(legacy, operation_id="op_abc", adapter_id="freecad")
    assert envelope.ok is True
    assert envelope.data is not None
    assert "stdout" not in envelope.data
    assert envelope.data["status"] == "SUCCESS"
    assert envelope.diagnostics.operation_id == "op_abc"
    assert envelope.diagnostics.adapter_id == "freecad"
    assert envelope.diagnostics.duration_ms == 1200


def test_legacy_nonzero_exit_converts_to_cad_process_failed() -> None:
    legacy = {
        "success": False,
        "status": "FAILED",
        "return_code": 3,
        "macro": "/home/user/secret/create_box.FCMacro",
        "duration_seconds": 0.4,
        "stdout": "",
        "stderr": "Traceback ...",
        "timed_out": False,
    }
    envelope = from_legacy_result(legacy, correlation_id="c-1")
    assert envelope.ok is False
    assert envelope.error is not None
    assert envelope.error.code is ErrorCode.CAD_PROCESS_FAILED
    assert envelope.error.message == "The CAD process exited with code 3."
    assert envelope.error.details == {"status": "FAILED", "return_code": 3}
    assert envelope.error.correlation_id == "c-1"
    assert "/home/user" not in envelope.error.message
    assert "Traceback" not in envelope.error.message


def test_legacy_timeout_converts_to_retryable_execution_timeout() -> None:
    legacy = {
        "success": False,
        "status": "TIMEOUT",
        "return_code": None,
        "timed_out": True,
        "timeout_seconds": 60,
        "duration_seconds": 60.0,
    }
    envelope = from_legacy_result(legacy)
    assert envelope.error is not None
    assert envelope.error.code is ErrorCode.EXECUTION_TIMEOUT
    assert envelope.error.retryable is True


def test_legacy_failure_without_exit_code_converts_to_execution_failed() -> None:
    envelope = from_legacy_result(
        {"success": False, "status": "FAILED", "return_code": None}
    )
    assert envelope.error is not None
    assert envelope.error.code is ErrorCode.EXECUTION_FAILED


def test_legacy_without_boolean_success_is_internal_error() -> None:
    envelope = from_legacy_result({"status": "SUCCESS"})
    assert envelope.ok is False
    assert envelope.error is not None
    assert envelope.error.code is ErrorCode.INTERNAL_ERROR
