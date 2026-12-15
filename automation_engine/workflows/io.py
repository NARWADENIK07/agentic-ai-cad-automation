"""Import and export of workflow files (F27). An imported file is untrusted data."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from automation_engine.workflows.check import parse_workflow
from automation_engine.workflows.models import MAX_BYTES, WorkflowDefinition
from common.errors import CADError, ErrorCode


def content_hash(defn: WorkflowDefinition) -> str:
    """SHA-256 of the canonical JSON of the definition."""
    data = json.dumps(
        defn.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(data.encode()).hexdigest()


def export_workflow(defn: WorkflowDefinition) -> str:
    """Canonical JSON text: ``{"workflow": ..., "content_hash": ...}``. No ids, paths or request text."""
    clean = defn.model_copy(
        update={"source": defn.source.model_copy(update={"request_id": None})}
    )
    return (
        json.dumps(
            {
                "workflow": clean.model_dump(mode="json"),
                "content_hash": content_hash(clean),
            },
            sort_keys=True,
            indent=2,
        )
        + "\n"
    )


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate key")
    return dict(pairs)


def _refuse(constant: str) -> Any:
    raise ValueError("non-finite number")


def import_workflow(raw: bytes | str) -> WorkflowDefinition:
    """Decode, validate and hash-check a workflow file. Raises ``CADError`` and stores nothing."""
    data = raw.encode() if isinstance(raw, str) else raw
    if len(data) > MAX_BYTES:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The workflow file is too large.",
            details={"reason": "too_large", "max_bytes": MAX_BYTES},
        )
    try:
        doc = json.loads(
            data.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_refuse
        )
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The workflow file is not valid JSON.",
            details={"reason": "not_json"},
        ) from exc
    if (
        not isinstance(doc, dict)
        or set(doc) - {"workflow", "content_hash"}
        or "workflow" not in doc
    ):
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The workflow file has the wrong shape.",
            details={"reason": "shape"},
        )
    defn = parse_workflow(doc["workflow"])
    claimed = doc.get("content_hash")
    if claimed is not None and claimed != content_hash(defn):
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The workflow does not match its content hash.",
            details={"reason": "hash_mismatch"},
        )
    return defn
