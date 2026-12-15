"""Request bodies for ``/api/v1`` (F12). Responses are plain JSON built by the services."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from engineering.drawing_intake import Confirmation


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectCreate(_Body):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)


class RequestCreate(_Body):
    text: str = Field(min_length=1, max_length=20000, description="The engineering request in plain language.")
    adapter_id: str | None = Field(default=None, max_length=64)
    conversation_id: str | None = Field(default=None, max_length=48)
    timeout_seconds: float | None = Field(default=None, description="Time limit for each run segment of the job (1 s to 24 h).")
    drawing_id: str | None = Field(
        default=None, max_length=48,
        description="A drawing uploaded with `POST /drawings` (F25). The request then waits for every critical or uncertain "
                    "drawing value to be confirmed before anything is planned.")


class DrawingConfirmations(_Body):
    unit: Literal["mm", "in"] | None = Field(
        default=None, description="The sheet unit, only when the drawing gave none (`unit: null` in the drawing). It confirms no value.")
    confirmations: list[Confirmation] | None = Field(
        description="One decision per pending item (`accept`, `correct` with `value_mm`, `reject`; optional `field` and `kind`). "
                    "`null` cancels the request.")


class ClarificationAnswers(_Body):
    answers: dict[str, str] | None = Field(
        description="Answers keyed by the field name of each question. `null` cancels the request.")


class ApprovalBody(_Body):
    plan_hash: str | None = Field(default=None, max_length=64, description="Hash of the plan the user saw; a mismatch is refused.")


class EditBody(_Body):
    answers: dict[str, str] = Field(min_length=1, description="Changed values keyed by field name; the plan is rebuilt.")


class RejectBody(_Body):
    reason: str = Field(default="", max_length=2000)


class ExportBody(_Body):
    format: Literal["FCStd", "STEP", "IGES", "STL"] = "FCStd"
    revision_id: str | None = Field(default=None, max_length=48)


class JobCreate(RequestCreate):
    """A job is an agent request run in the background; this creates both (same body as a request)."""


class Registration(_Body):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256, repr=False, description="10-256 characters.")
    display_name: str = Field(default="", max_length=200)


class Credentials(_Body):
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=256, repr=False)


class RefreshBody(_Body):
    refresh_token: str = Field(min_length=1, max_length=256, repr=False)


class RollbackBody(_Body):
    confirm_name: str = Field(min_length=1, max_length=200, description="The document name, typed by the user.")


class ChangeCreate(_Body):
    document: str = Field(min_length=1, max_length=80)
    feature_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_]+$")
    parameter: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_]+$")
    new_value: dict[str, float | str] = Field(description='A C3 length, e.g. `{"value": 10, "unit": "mm"}`.')


class KnowledgeSearch(_Body):
    query: str = Field(min_length=1, max_length=500, description="Words describing what to look for.")
    k: int = Field(default=5, ge=1, le=20, description="How many passages to return at most.")


class ChangeApprove(_Body):
    report_hash: str = Field(min_length=8, max_length=80, description="`report_hash` of the impact report the reviewer saw.")


class ChangeReject(_Body):
    reason: str = Field(default="", max_length=500)


class MemberAdd(_Body):
    email: str = Field(min_length=3, max_length=320)
    role: str = Field(max_length=32)


class MemberRole(_Body):
    role: str = Field(max_length=32)
