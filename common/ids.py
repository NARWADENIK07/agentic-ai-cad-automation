"""Prefixed identifiers (CONTRACTS C4).

An ID is ``<prefix><uuid4 hex>``, for example ``op_3f2a...``. Correlation ids
are plain UUID4 strings with no prefix; they travel in the
``X-Correlation-ID`` header and in every log line.
"""

from __future__ import annotations

import re
import uuid
from enum import StrEnum
from typing import NamedTuple

from common.errors import CADError, ErrorCode

_UUID_HEX_RE = re.compile(r"^[0-9a-f]{32}$")


class IdPrefix(StrEnum):
    """Every C4 prefix. Values include the trailing underscore."""

    USER = "usr_"
    ORGANIZATION = "org_"
    PROJECT = "proj_"
    DOCUMENT = "doc_"
    REVISION = "rev_"
    CONVERSATION = "conv_"
    REQUEST = "req_"
    PLAN = "plan_"
    OPERATION = "op_"
    JOB = "job_"
    ARTIFACT = "art_"
    CHANGE = "chg_"
    IMPACT = "imp_"  # impact report (F21, D-032); the prefix was reserved in C4 without a meaning
    AUDIT = "aud_"
    WORKFLOW = "wf_"  # saved workflow (F27, D-038)
    BATCH = "bat_"  # batch run (F27, D-038)
    LLM_CALL = "llm_"  # one model call in the ledger (F36, D-079)
    ASSISTANT_TOKEN = "ast_"  # the id of an assistant token, not the token (F58, D-080)
    DRAWING_SPEC = "drw_"  # the spec that made a drawing revision (F33, D-051)


class ParsedId(NamedTuple):
    """A parsed prefixed id."""

    prefix: IdPrefix
    uuid_hex: str


def new_id(prefix: IdPrefix) -> str:
    """Return a new prefixed id such as ``op_<32 hex digits>``."""
    return f"{IdPrefix(prefix).value}{uuid.uuid4().hex}"


def new_correlation_id() -> str:
    """Return a new correlation id (UUID4 string, no prefix)."""
    return str(uuid.uuid4())


def parse_id(value: str, expected: IdPrefix | None = None) -> ParsedId:
    """Parse a prefixed id.

    Args:
        value: The id to parse.
        expected: If given, the prefix must match.

    Raises:
        CADError: ``INVALID_PARAMETERS`` for an unknown prefix, a malformed
            UUID part, or a prefix that differs from ``expected``.
    """
    for prefix in IdPrefix:
        if value.startswith(prefix.value):
            uuid_part = value[len(prefix.value) :]
            if not _UUID_HEX_RE.fullmatch(uuid_part):
                break
            if expected is not None and prefix is not IdPrefix(expected):
                break
            return ParsedId(prefix=prefix, uuid_hex=uuid_part)
    raise CADError(
        ErrorCode.INVALID_PARAMETERS,
        "The identifier is not valid.",
        details={"expected_prefix": expected.value if expected else None},
    )
