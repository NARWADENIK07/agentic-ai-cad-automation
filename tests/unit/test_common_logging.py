"""F01: structured logging, correlation ids and secret redaction."""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Iterator

import pytest

from common.logging import (
    REDACTED,
    configure_logging,
    current_correlation_id,
    current_operation_id,
    get_logger,
    is_sensitive_key,
    log_context,
    redact,
)


@pytest.fixture
def restore_root_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers = list(root.handlers)
    level = root.level
    yield
    for handler in list(root.handlers):
        if handler not in handlers:
            root.removeHandler(handler)
    root.setLevel(level)


def test_redacts_secret_keys_in_nested_payload() -> None:
    payload = {
        "password": "p1",
        "nested": {
            "api_key": "k1",
            "items": [{"Authorization": "Bearer x"}, {"ok": 1}],
        },
        "access_token": "t1",
        "client-secret": "s1",
        "name": "visible",
    }
    cleaned = redact(payload)
    assert cleaned["password"] == REDACTED
    assert cleaned["nested"]["api_key"] == REDACTED
    assert cleaned["nested"]["items"][0]["Authorization"] == REDACTED
    assert cleaned["nested"]["items"][1] == {"ok": 1}
    assert cleaned["access_token"] == REDACTED
    assert cleaned["client-secret"] == REDACTED
    assert cleaned["name"] == "visible"


def test_redact_does_not_modify_input() -> None:
    payload = {"token": "abc", "inner": {"secret": "x"}}
    redact(payload)
    assert payload == {"token": "abc", "inner": {"secret": "x"}}


@pytest.mark.parametrize(
    "key", ["password", "API_KEY", "api-key", "Token", "secret", "Authorization"]
)
def test_sensitive_key_names(key: str) -> None:
    assert is_sensitive_key(key)


@pytest.mark.parametrize("key", ["name", "length", "unit", "document_path"])
def test_ordinary_key_names_are_kept(key: str) -> None:
    assert not is_sensitive_key(key)


def test_log_context_binds_and_resets_ids() -> None:
    assert current_correlation_id() is None
    with log_context(correlation_id="c-1", operation_id="op_1"):
        assert current_correlation_id() == "c-1"
        assert current_operation_id() == "op_1"
    assert current_correlation_id() is None
    assert current_operation_id() is None


def test_json_output_carries_ids_and_redacts_secrets(
    restore_root_logging: None,
) -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream=stream)
    log = get_logger("tests.common.logging")
    with log_context(correlation_id="c-42", operation_id="op_7"):
        log.info(
            "run started",
            extra={
                "fields": {
                    "api_key": "SHOULD-NOT-APPEAR",
                    "params": {"password": "hunter2", "size": 3},
                }
            },
        )
    line = stream.getvalue().strip().splitlines()[-1]
    record = json.loads(line)
    assert record["message"] == "run started"
    assert record["level"] == "INFO"
    assert record["correlation_id"] == "c-42"
    assert record["operation_id"] == "op_7"
    assert record["timestamp"].endswith("+00:00")
    assert record["fields"]["api_key"] == REDACTED
    assert record["fields"]["params"] == {"password": REDACTED, "size": 3}
    assert "SHOULD-NOT-APPEAR" not in line
    assert "hunter2" not in line


def test_exception_text_goes_to_log_field(restore_root_logging: None) -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream=stream)
    log = get_logger("tests.common.logging")
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        log.exception("failed")
    record = json.loads(stream.getvalue().strip().splitlines()[-1])
    assert "RuntimeError: boom" in record["exception"]


def test_configure_logging_replaces_its_own_handler(restore_root_logging: None) -> None:
    configure_logging("INFO", stream=io.StringIO())
    configure_logging("INFO", stream=io.StringIO())
    marked = [
        h
        for h in logging.getLogger().handlers
        if getattr(h, "_cad_studio_handler", False)
    ]
    assert len(marked) == 1
