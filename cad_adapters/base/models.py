"""Typed request models and the C8 capability report for the CADAdapter contract (C7).

Lengths in parameters are C3 quantities; reported measurements are mm, mm^2, mm^3.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Support = Literal["native", "translated", "limited", "unsupported"]
SUPPORT_LEVELS: tuple[str, ...] = ("native", "translated", "limited", "unsupported")


class AdapterConfig(BaseModel):
    """Connection settings. ``workspace_root`` is where documents live."""

    model_config = ConfigDict(extra="forbid")

    workspace_root: str
    cad_executable: str | None = None
    timeout_seconds: float = Field(default=60, gt=0)


class DocumentRef(BaseModel):
    """A document in the adapter's workspace, by bare name (``plate``, not ``plate.FCStd``)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")


class OperationRequest(BaseModel):
    """One registered operation (C5). Nothing outside the registry executes."""

    model_config = ConfigDict(extra="forbid")

    operation: str
    params: dict[str, Any] = Field(default_factory=dict)
    operation_id: str | None = None  # C4 ``op_``; generated when omitted
    source: DocumentRef | None = None  # never modified
    target_name: str | None = None  # name of the new document the operation writes


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document: DocumentRef
    target_format: str


class CapabilityReport(BaseModel):
    """C8. Detected at runtime; never hard-coded as universal support."""

    model_config = ConfigDict(extra="forbid")

    adapter_id: str
    adapter_version: str
    cad_version: str
    operations: dict[str, Support]
    features: dict[str, Any] = Field(default_factory=dict)
    formats: dict[str, list[str]] = Field(
        default_factory=lambda: {"export": [], "import": []}
    )
    # Why an operation is limited or unsupported, by operation name.
    reasons: dict[str, str] = Field(default_factory=dict)

    def supports(self, operation: str) -> bool:
        return self.operations.get(operation, "unsupported") != "unsupported"
