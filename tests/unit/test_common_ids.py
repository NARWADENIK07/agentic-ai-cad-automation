"""F01: prefixed identifiers and correlation ids (CONTRACTS C4)."""

from __future__ import annotations

import uuid

import pytest

from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_correlation_id, new_id, parse_id

C4_PREFIXES = {
    "usr_", "org_", "proj_", "doc_", "rev_", "conv_", "req_",
    "plan_", "op_", "job_", "art_", "chg_", "imp_", "aud_", "wf_", "bat_", "drw_",
    "llm_", "ast_",
}  # fmt: skip


def test_prefixes_match_contract_c4() -> None:
    assert {prefix.value for prefix in IdPrefix} == C4_PREFIXES


@pytest.mark.parametrize("prefix", list(IdPrefix))
def test_new_id_has_prefix_and_parses_back(prefix: IdPrefix) -> None:
    value = new_id(prefix)
    assert value.startswith(prefix.value)
    parsed = parse_id(value, expected=prefix)
    assert parsed.prefix is prefix
    assert len(parsed.uuid_hex) == 32


def test_new_ids_are_unique() -> None:
    assert len({new_id(IdPrefix.OPERATION) for _ in range(200)}) == 200


def test_parse_without_expected_prefix_detects_prefix() -> None:
    value = new_id(IdPrefix.DOCUMENT)
    assert parse_id(value).prefix is IdPrefix.DOCUMENT


def test_parse_rejects_wrong_expected_prefix() -> None:
    value = new_id(IdPrefix.OPERATION)
    with pytest.raises(CADError) as info:
        parse_id(value, expected=IdPrefix.DOCUMENT)
    assert info.value.code is ErrorCode.INVALID_PARAMETERS


@pytest.mark.parametrize(
    "value",
    ["", "op_", "op_xyz", "zz_" + "0" * 32, "op_" + "A" * 32, "op_" + "0" * 31],
)
def test_parse_rejects_malformed_ids(value: str) -> None:
    with pytest.raises(CADError) as info:
        parse_id(value)
    assert info.value.code is ErrorCode.INVALID_PARAMETERS


def test_correlation_id_is_a_uuid_string() -> None:
    value = new_correlation_id()
    assert str(uuid.UUID(value)) == value
