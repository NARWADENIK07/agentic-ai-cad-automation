"""Executor <-> FreeCAD runtime protocol models (CONTRACTS C13).

App side only. The runtime (``cad_engine/runtime/cad_runtime``)
speaks the same JSON but never imports this module.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    TypeAdapter,
    field_validator,
    model_validator,
)

from cad_engine.schemas.drawing import DRAWING_OPERATIONS, DRAWING_READ_ONLY
from cad_engine.schemas.features import ALL_MODELING_PARAMS
from common.ids import IdPrefix, parse_id

PROTOCOL_VERSION = 1
BATCH_PROTOCOL_VERSION = 2
MAX_BATCH_STEPS = 200
RESULTS_FILE_NAME = "results.jsonl"
# The only operations a batch may hold (D-088, point 5): they edit a Body or a drawing and write a new document.
BATCH_OPERATIONS: tuple[str, ...] = (
    *(name for name in ALL_MODELING_PARAMS if name != "inspect_document"),
    *(name for name in DRAWING_OPERATIONS if name not in DRAWING_READ_ONLY),
)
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


# ---- protocol v2: a chain of steps in one process (F37, D-088)


class BatchTolerances(BaseModel):
    """Validation tolerances of a batch: mm, and a relative volume."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    linear_mm: float = Field(gt=0)
    volume_relative: float = Field(gt=0)


class BatchStep(BaseModel):
    """One step: a registered operation and plain JSON data. There is no field for code, and none can be added."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    operation_id: str
    operation: str
    params: dict[str, JsonValue]
    document_path: str
    source_document_path: str | None = None

    @field_validator("operation_id")
    @classmethod
    def _an_operation_id(cls, value: str) -> str:
        parse_id(value, IdPrefix.OPERATION)
        return value

    @field_validator("operation")
    @classmethod
    def _a_batched_operation(cls, value: str) -> str:
        if value not in BATCH_OPERATIONS:
            raise ValueError("this operation cannot run in a batch")
        return value


class BatchRequest(BaseModel):
    """``request.json`` of protocol v2. Every path lies inside the one workspace of the request."""

    model_config = ConfigDict(extra="forbid")

    protocol_version: Literal[2] = BATCH_PROTOCOL_VERSION
    workspace_root: str = Field(min_length=1)
    tolerances: BatchTolerances
    steps: list[BatchStep] = Field(min_length=1, max_length=MAX_BATCH_STEPS)

    @model_validator(mode="after")
    def _one_workspace(self) -> BatchRequest:
        root = Path(self.workspace_root)
        if not root.is_absolute():
            raise ValueError("the workspace must be an absolute path")
        root = root.resolve()
        written: set[Path] = set()
        for step in self.steps:
            target = Path(step.document_path).resolve()
            paths = [target]
            if step.source_document_path is not None:
                paths.append(Path(step.source_document_path).resolve())
            if any(p == root or not p.is_relative_to(root) for p in paths):
                raise ValueError("a document is outside the workspace of the batch")
            if target in written:
                raise ValueError("two steps write the same document")
            written.add(target)
        return self


class BatchResultLine(BaseModel):
    """One line of ``results.jsonl``: a finished step (counted from 0) and its v1 response."""

    model_config = ConfigDict(extra="forbid")

    step: int = Field(ge=0, strict=True)
    response: RuntimeResponse


class BatchEndLine(BaseModel):
    """The last line: the runtime came to the end of its work."""

    model_config = ConfigDict(extra="forbid")

    end: Literal[True]


_LINE: TypeAdapter[BatchResultLine | BatchEndLine] = TypeAdapter(
    BatchResultLine | BatchEndLine
)


class ResultLines:
    """Reads ``results.jsonl`` while it grows. Only whole lines count; a half-written last line waits.

    Raises:
        ValueError: a line that is not valid, a step out of order, or a line after the end.
    """

    def __init__(self, count: int) -> None:
        self.count = count
        self.next_step = 0
        self.ended = False
        self._rest = b""

    def feed(self, chunk: bytes) -> list[RuntimeResponse]:
        """The responses completed by ``chunk``, in the order of the steps."""
        *lines, self._rest = (self._rest + chunk).split(b"\n")
        found: list[RuntimeResponse] = []
        for line in lines:
            if self.ended:
                raise ValueError("a line after the end")
            item = _LINE.validate_json(line)
            if isinstance(item, BatchEndLine):
                self.ended = True
                continue
            if item.step != self.next_step or item.step >= self.count:
                raise ValueError("a result of a step that was not expected")
            if item.response.protocol_version != PROTOCOL_VERSION:
                raise ValueError("protocol version of a response")
            self.next_step += 1
            found.append(item.response)
        return found
