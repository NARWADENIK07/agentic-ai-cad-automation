"""Request bodies for ``/api/v1`` (F12). Responses are plain JSON built by the services."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from engineering.drawing_engine.models import Projection, SheetName, Standard
from engineering.drawing_engine.spec import ViewSpec
from engineering.drawing_intake import Confirmation


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectCreate(_Body):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)


class RequestCreate(_Body):
    text: str = Field(
        min_length=1,
        max_length=20000,
        description="The engineering request in plain language.",
    )
    adapter_id: str | None = Field(default=None, max_length=64)
    conversation_id: str | None = Field(default=None, max_length=48)
    timeout_seconds: float | None = Field(
        default=None,
        description="Time limit for each run segment of the job (1 s to 24 h).",
    )
    drawing_id: str | None = Field(
        default=None,
        max_length=48,
        description="A drawing uploaded with `POST /drawings` (F25). The request then waits for every critical or uncertain "
        "drawing value to be confirmed before anything is planned.",
    )


class DrawingConfirmations(_Body):
    unit: Literal["mm", "in"] | None = Field(
        default=None,
        description="The sheet unit, only when the drawing gave none (`unit: null` in the drawing). It confirms no value.",
    )
    confirmations: list[Confirmation] | None = Field(
        description="One decision per pending item (`accept`, `correct` with `value_mm`, `reject`; optional `field` and `kind`). "
        "`null` cancels the request."
    )


class ClarificationAnswers(_Body):
    answers: dict[str, str] | None = Field(
        description="Answers keyed by the field name of each question. `null` cancels the request."
    )


class ApprovalBody(_Body):
    plan_hash: str | None = Field(
        default=None,
        max_length=64,
        description="Hash of the plan the user saw; a mismatch is refused.",
    )


class EditBody(_Body):
    answers: dict[str, str] = Field(
        min_length=1,
        description="Changed values keyed by field name; the plan is rebuilt.",
    )


class RejectBody(_Body):
    reason: str = Field(default="", max_length=2000)


class ExportBody(_Body):
    format: Literal["FCStd", "STEP", "IGES", "STL", "PDF", "SVG", "DXF"] = "FCStd"
    revision_id: str | None = Field(default=None, max_length=48)


class JobCreate(RequestCreate):
    """A job is an agent request run in the background; this creates both (same body as a request)."""


class Registration(_Body):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(
        min_length=1, max_length=256, repr=False, description="10-256 characters."
    )
    display_name: str = Field(default="", max_length=200)


class Credentials(_Body):
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=256, repr=False)


class RefreshBody(_Body):
    refresh_token: str = Field(min_length=1, max_length=256, repr=False)


class DrawingSheetCreate(_Body):
    """A drawing of a part. The server fills in the source revision and its checksum (F33, CONTRACTS C22)."""

    drawing_name: str | None = Field(
        default=None, max_length=80, description="Default: `<part>_drw`."
    )
    revision_id: str | None = Field(
        default=None, max_length=48, description="Part revision; default: the head."
    )
    adapter_id: str | None = Field(default=None, max_length=64)
    timeout_seconds: float | None = None
    standard: Standard
    projection: Projection
    sheet: SheetName
    scale: Literal["auto"] | float = "auto"
    views: list[ViewSpec] = Field(min_length=1, max_length=12)
    title_block: dict[str, str] = Field(default_factory=dict, max_length=20)
    notes: list[str] = Field(default_factory=list, max_length=20)
    layout: dict[str, tuple[float, float]] = Field(
        default_factory=dict,
        max_length=12,
        description="View id to its centre on the sheet, mm. Views without one are placed by the app.",
    )


class RollbackBody(_Body):
    confirm_name: str = Field(
        min_length=1,
        max_length=200,
        description="The document name, typed by the user.",
    )


class ChangeItem(_Body):
    feature_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_]+$")
    parameter: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_]+$")
    new_value: dict[str, float | str] = Field(
        description='A C3 length, e.g. `{"value": 10, "unit": "mm"}`.'
    )


class ChangeCreate(_Body):
    """One change in the three single fields, or 1 to 20 in `changes`; the document is one."""

    document: str = Field(min_length=1, max_length=80)
    feature_id: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_]+$"
    )
    parameter: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_]+$"
    )
    new_value: dict[str, float | str] | None = Field(
        default=None, description='A C3 length, e.g. `{"value": 10, "unit": "mm"}`.'
    )
    changes: list[ChangeItem] | None = Field(
        default=None,
        min_length=1,
        max_length=20,
        description="Several changes that are analyzed, approved and saved as one.",
    )

    @model_validator(mode="after")
    def _one_form(self) -> ChangeCreate:
        single = (self.feature_id, self.parameter, self.new_value)
        given = [v is not None for v in single]
        if (self.changes is None and not all(given)) or (
            self.changes is not None and any(given)
        ):
            raise ValueError(
                "send either `changes`, or `feature_id`, `parameter` and `new_value`"
            )
        return self


class KnowledgeSearch(_Body):
    query: str = Field(
        min_length=1, max_length=500, description="Words describing what to look for."
    )
    k: int = Field(
        default=5, ge=1, le=20, description="How many passages to return at most."
    )


class ChangeApprove(_Body):
    report_hash: str = Field(
        min_length=8,
        max_length=80,
        description="`report_hash` of the impact report the reviewer saw.",
    )


class ChangeReject(_Body):
    reason: str = Field(default="", max_length=500)


class MemberAdd(_Body):
    email: str = Field(min_length=3, max_length=320)
    role: str = Field(max_length=32)


class MemberRole(_Body):
    role: str = Field(max_length=32)


class WorkflowCreate(_Body):
    definition: dict | None = Field(
        default=None, description="A complete workflow definition (CONTRACTS C21)."
    )
    from_request_id: str | None = Field(
        default=None,
        max_length=48,
        description="A finished request whose plan becomes the workflow.",
    )
    name: str | None = Field(default=None, max_length=80)
    description: str = Field(default="", max_length=500)
    parameters: list[dict] = Field(
        default_factory=list,
        description="With `from_request_id`: the parameters to declare (id, label, kind, unit, default, min, max).",
    )
    replacements: list[dict] = Field(
        default_factory=list,
        description="With `from_request_id`: `{pointer, ref}` pairs naming where each parameter goes.",
    )
    original_values: dict[str, float] = Field(
        default_factory=dict,
        description="With `from_request_id`: the values the finished run used; the workflow must reproduce it.",
    )


class WorkflowUpdate(_Body):
    definition: dict


class WorkflowValues(_Body):
    values: dict[str, float] = Field(
        default_factory=dict,
        description="Parameter id to number. A parameter without a default must be given.",
    )
    adapter_id: str | None = Field(default=None, max_length=64)
    document_name: str | None = Field(
        default=None,
        max_length=80,
        description="Name of the new document; generated when omitted.",
    )
    version: int | None = Field(default=None, ge=1)


class WorkflowRunBody(WorkflowValues):
    timeout_seconds: float | None = Field(
        default=None,
        description="Time limit for each segment of the job (1 s to 24 h).",
    )
    run_at: str | None = Field(
        default=None,
        description="Deferred start: an ISO-8601 time with a zone, at most 30 days ahead. "
        "Approval is still asked for when it starts.",
    )


class WorkflowDecision(_Body):
    plan_hash: str | None = Field(
        default=None,
        min_length=8,
        max_length=80,
        description="`plan_hash` of the plan you reviewed (required to approve).",
    )


class BatchItemBody(_Body):
    values: dict[str, float] = Field(default_factory=dict)
    document_name: str | None = Field(default=None, max_length=80)


class BatchCreate(_Body):
    workflow_id: str = Field(max_length=48)
    version: int | None = Field(default=None, ge=1)
    items: list[BatchItemBody] = Field(
        description="1 to 200 parameter sets. Every item creates a new document."
    )
    stop_on_first_failure: bool = False
    adapter_id: str | None = Field(default=None, max_length=64)
    document_prefix: str | None = Field(
        default=None,
        max_length=70,
        description="Documents are named `<prefix>_001`, `_002`, ... unless an item names its own.",
    )
    run_at: str | None = Field(
        default=None,
        description="Deferred start, at most 30 days ahead; the batch still needs confirmation first.",
    )
    timeout_seconds: float | None = Field(default=None)


class BatchConfirm(_Body):
    batch_hash: str = Field(
        min_length=8,
        max_length=80,
        description="`batch_hash` of the batch you reviewed.",
    )
    confirm_item_count: int = Field(
        ge=0,
        description="The number of items you are confirming; it must equal the real count.",
    )
