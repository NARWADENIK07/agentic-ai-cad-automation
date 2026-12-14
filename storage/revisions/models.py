"""Manifest and staging models (documented in CODEMAP, ADR D-016).

All timestamps are UTC ISO-8601. ``sha256`` is a lower-case hex digest of the
revision file bytes.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MANIFEST_VERSION = 1


class RevisionRecord(BaseModel):
    """One immutable entry of ``manifest.json``."""

    model_config = ConfigDict(extra="forbid")

    revision_id: str  # C4 ``rev_<hex>``
    number: int = Field(ge=1)  # file is ``r<number:04d>.FCStd``
    parent_revision_id: str | None
    file: str  # relative to the document folder, forward slashes
    sha256: str
    size_bytes: int
    kind: Literal["initial", "promote", "rollback", "overwrite"]
    adapter_id: str | None = None
    adapter_version: str | None = None
    operation_ids: list[str] = Field(default_factory=list)
    validation_status: Literal["pass", "warn", "fail", "none"] = "none"
    validation_report_ref: str | None = None  # relative path of the stored report
    validation_override_reason: str | None = None
    rolled_back_to: str | None = None  # revision_id, for kind == "rollback"
    created_at: str
    actor: str


class DocumentManifest(BaseModel):
    """``manifest.json``: append-only list of revisions plus the head pointer."""

    model_config = ConfigDict(extra="forbid")

    manifest_version: int = MANIFEST_VERSION
    project: str
    document: str
    head_revision_id: str | None = None
    revisions: list[RevisionRecord] = Field(default_factory=list)


class StagingArea(BaseModel):
    """A private working copy of one revision. Operations run on ``working_path``."""

    model_config = ConfigDict(extra="forbid")

    staging_id: str
    project: str
    document: str
    base_revision_id: str
    base_sha256: str
    directory: str  # absolute path, staging folder
    working_path: str  # absolute path of the working copy
    created_at: str
