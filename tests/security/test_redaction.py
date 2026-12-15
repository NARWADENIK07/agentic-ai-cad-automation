"""F30: secrets must not survive in log text, error text or process output, whatever key they travel under.

``common.logging.redact`` hides values by key name only (F01 issue). A secret inside a message, an exception text or a
free-text value has no key. These tests put secret-shaped values in those places and read what a log handler writes.
"""

from __future__ import annotations

import io
import json
import logging

import pytest

from cad_engine.executor.process import sanitize_output
from common.logging import configure_logging, redact

JWT = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6ImFjY2VzcyJ9.eyJzdWIiOiJ1c3JfMSJ9.c2lnbmF0dXJlLXZhbHVl"
)
SECRETS = [
    "sk-live-abcdef1234567890",
    "sk-ant-api03-AbCdEf_1234567890-xyz",
    "Bearer abc.DEF-123_456",
    "cbs_" + "A1b2C3d4" * 6,
    JWT,
    "ghp_" + "a1B2c3D4" * 5,
    "AKIA" + "ABCDEFGHIJKLMNOP",
    "s3cr3t-db-pass",
]
TEXTS = [
    "call failed: Authorization: Bearer abc.DEF-123_456",
    "provider said invalid key sk-live-abcdef1234567890",
    "provider said invalid key sk-ant-api03-AbCdEf_1234567890-xyz",
    "device secret cbs_" + "A1b2C3d4" * 6 + " rejected",
    "token " + JWT + " expired",
    "clone https://user:s3cr3t-db-pass@db.example.test/cad failed",
    "postgresql://cad:s3cr3t-db-pass@db/cad refused",
    "key ghp_" + "a1B2c3D4" * 5 + " leaked",
    "aws AKIA" + "ABCDEFGHIJKLMNOP" + " leaked",
]
LEAKS = [
    "abcdef1234567890",
    "AbCdEf_1234567890",
    "abc.DEF-123_456",
    "A1b2C3d4A1b2C3d4",
    "c2lnbmF0dXJlLXZhbHVl",
    "s3cr3t-db-pass",
    "a1B2c3D4a1B2c3D4",
    "ABCDEFGHIJKLMNOP",
]


def written(emit) -> str:  # noqa: ANN001
    stream = io.StringIO()
    handler = configure_logging(level="DEBUG", stream=stream)
    try:
        emit(logging.getLogger("security.redaction.test"))
    finally:
        logging.getLogger().removeHandler(handler)
    return stream.getvalue()


@pytest.mark.parametrize("text", TEXTS)
def test_a_secret_inside_a_log_message_is_not_written(text: str):
    out = written(lambda log: log.error("upstream: %s", text))
    assert not [leak for leak in LEAKS if leak in out], out


@pytest.mark.parametrize("text", TEXTS)
def test_a_secret_inside_an_exception_text_is_not_written(text: str):
    def emit(log: logging.Logger) -> None:
        try:
            raise RuntimeError(text)
        except RuntimeError:
            log.exception("job failed")

    out = written(emit)
    assert not [leak for leak in LEAKS if leak in out], out


@pytest.mark.parametrize("text", TEXTS)
def test_a_secret_inside_a_free_text_field_is_redacted(text: str):
    cleaned = redact({"outer": [{"note": text}], "error": text})
    blob = json.dumps(cleaned)
    assert not [leak for leak in LEAKS if leak in blob], blob


@pytest.mark.parametrize("text", TEXTS)
def test_cad_process_output_is_scrubbed_by_value(text: str):
    cleaned = sanitize_output(f"Traceback...\n{text}\n")
    assert not [leak for leak in LEAKS if leak in cleaned], cleaned


def test_ordinary_messages_are_left_alone():
    plain = "Plate 120 x 80 x 10 mm with 4 holes; operation op_ab12 finished in 1.3 s (tokens: 0 used by the model)"
    assert redact({"message": plain})["message"] == plain
    out = written(
        lambda log: log.info(
            "saved revision rev_0001 of plate to %s", "/ws/plate.FCStd"
        )
    )
    assert "rev_0001" in out and "/ws/plate.FCStd" in out


def test_key_based_redaction_still_works():
    assert redact({"password": "x", "nested": {"api_key": "y", "ok": 1}}) == {
        "password": "[REDACTED]",
        "nested": {"api_key": "[REDACTED]", "ok": 1},
    }
