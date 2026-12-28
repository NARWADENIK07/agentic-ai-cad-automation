"""Executor <-> FreeCAD runtime protocol models (CONTRACTS C13).

App side only. The runtime (``cad_engine/runtime/cad_runtime``)
speaks the same JSON but never imports this module.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

PROTOCOL_VERSION = 1
REQUEST_FILE_NAME = "request.json"
RESPONSE_FILE_NAME = "response.json"
REQUEST_ENV_VAR = "CADSTUDIO_REQUEST_FILE"
RUNTIME_PATH_ENV_VAR = "CADSTUDIO_RUNTIME_PATH"


class RuntimeRequest(BaseModel):
    """``request.json``. Lengths in mm. Tolerances are an additive C13 field (D-013)."""

    model_config = ConfigDict(extra="forbid")

    protocol_version: int = PROTOCOL_VERSION
    operation_id: str
    operation: str
    params: dict[str, Any]
    document_path: str
    workspace_root: str
    source_document_path: str | None = None
    tolerances: dict[str, float] = Field(default_factory=dict)


class RuntimeErrorInfo(BaseModel):
    """Error part of ``response.json``."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class RuntimeResponse(BaseModel):
    """``response.json``. Anything that does not parse into this is CAD_PROCESS_FAILED."""

    model_config = ConfigDict(extra="forbid")

    protocol_version: int
    ok: bool
    data: dict[str, Any] | None = None
    error: RuntimeErrorInfo | None = None
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    diagnostics: dict[str, Any] = Field(default_factory=dict)
