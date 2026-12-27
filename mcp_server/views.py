"""What the tools return, and how it is read from the API's answers.

``message`` holds only texts written here. Everything a person or a document wrote (names, request texts, reports) is in
the other fields, as data.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

Status = Literal[
    "working",
    "questions",
    "waiting_for_approval",
    "needs_person",
    "completed",
    "rejected",
    "cancelled",
    "failed",
]
FINAL = frozenset({"completed", "rejected", "cancelled", "failed"})
MESSAGES: dict[str, str] = {
    "working": "CAD Studio is working on it. Call get_request to wait for the next step.",
    "questions": "CAD Studio needs these values. Ask the person; do not make up a value. Then call answer_questions.",
    "waiting_for_approval": "Nothing is drawn yet. A person must read the plan and approve it at approve_url. You cannot "
    "approve it. Give the person the link, then call get_request to wait for the result.",
    "needs_person": "A person must go on with this request in the web app, at approve_url.",
    "completed": "Finished. Report the outcome, the checks and the limits as they are.",
    "rejected": "A person rejected the plan. Nothing was drawn.",
    "cancelled": "The request was cancelled.",
    "failed": "The request failed. See error.",
}


class Project(BaseModel):
    id: str
    name: str
    description: str = ""


class Projects(BaseModel):
    projects: list[Project]


class Part(BaseModel):
    name: str
    type: str
    revision: int | None
    validation_status: str | None


class Parts(BaseModel):
    parts: list[Part]


class Feature(BaseModel):
    id: str
    operation: str


class Check(BaseModel):
    """One measured value. Lengths are mm."""

    id: str
    expected: Any = None
    measured: Any = None
    unit: str | None = None
    status: str | None = None


class PartDetails(BaseModel):
    name: str
    revision: int
    validation_status: str
    size_mm: list[float] | None
    features: list[Feature]
    checks: list[Check]
    history: str  # "unknown", or how the document came in ("none": geometry only)


class Question(BaseModel):
    field: str
    question: str
    choices: list[str] = []


class Dimension(BaseModel):
    id: str
    name: str
    value: float | None
    unit: str
    source: str  # user | extracted | derived | default (an assumption)


class Plan(BaseModel):
    summary: str
    document: str
    steps: list[str]
    dimensions: list[Dimension]
    assumptions: list[str]
    limits: list[str]


class Result(BaseModel):
    outcome: str
    document: str | None
    revision: int | None
    size_mm: list[float] | None
    checks: list[Check]
    limits: list[str]
    disclaimer: str | None = None


class Problem(BaseModel):
    code: str
    message: str
    retryable: bool = False


class RequestState(BaseModel):
    """The answer of propose_part, answer_questions and get_request."""

    status: Status
    message: str
    project_id: str
    request_id: str
    questions: list[Question] = []
    plan: Plan | None = None
    approve_url: str | None = None
    result: Result | None = None
    error: Problem | None = None


def part(row: dict[str, Any]) -> Part:
    return Part(
        name=row["name"],
        type=row["document_type"],
        revision=row.get("head_revision_number"),
        validation_status=row.get("validation_status"),
    )


def _checks(rows: list[dict[str, Any]]) -> list[Check]:
    return [
        Check(**{k: c.get(k) for k in ("id", "expected", "measured", "unit", "status")})
        for c in rows
        if isinstance(c, dict) and c.get("id")
    ]


def _size(checks: list[Check]) -> list[float] | None:
    found = {c.id.removeprefix("exp_"): c.measured for c in checks}
    size = [found.get(f"bbox_{axis}") for axis in "xyz"]
    return size if all(isinstance(v, int | float) for v in size) else None  # type: ignore[return-value]


def details(data: dict[str, Any]) -> PartDetails:
    checks = _checks((data.get("validation_report") or {}).get("checks") or [])
    return PartDetails(
        name=data["document"],
        revision=data["revision"]["number"],
        validation_status=data["revision"]["validation_status"],
        size_mm=_size(checks),
        features=[Feature(**f) for f in data.get("features") or []],
        checks=checks,
        history=str((data.get("provenance") or {}).get("feature_history", "unknown")),
    )


def _plan(raw: dict[str, Any]) -> Plan:
    return Plan(
        summary=raw["summary"],
        document=raw["document_name"],
        steps=[s["description"] for s in raw.get("steps") or []]
        or list(raw.get("expected_outputs") or []),
        dimensions=[
            Dimension(**{k: p[k] for k in ("id", "name", "value", "unit", "source")})
            for p in raw.get("parameters") or []
        ],
        assumptions=list(raw.get("assumptions") or []),
        limits=list(raw.get("limitations") or []),
    )


def _result(report: dict[str, Any], plan: dict[str, Any] | None) -> Result:
    body = (report.get("inspection") or {}).get("body") or {}
    revision = report.get("revision") or {}
    return Result(
        outcome=report["outcome"],
        document=(plan or {}).get("document_name"),
        revision=revision.get("number"),
        size_mm=(body.get("bounding_box_mm") or {}).get("size"),
        checks=_checks(
            [c for v in report.get("validated") or [] for c in v.get("checks") or []]
        ),
        limits=list(report.get("limitations") or []),
        disclaimer=report.get("disclaimer"),
    )


def _status(view: dict[str, Any]) -> Status:
    job, awaiting = view.get("job_status"), view.get("awaiting")
    if job in ("queued", "started"):
        return "working"
    if awaiting == "approval":
        return "waiting_for_approval"
    if awaiting == "clarification":
        return "questions"
    if awaiting is not None:
        return "needs_person"
    if job == "completed":
        return "rejected" if view.get("status") == "rejected" else "completed"
    return "cancelled" if job == "cancelled" else "failed"


def request_state(view: dict[str, Any], web_url: str) -> RequestState:
    status = _status(view)
    waiting = status in ("waiting_for_approval", "needs_person")
    plan = (view.get("approval") or {}).get("plan") or view.get("plan")
    error = view.get("error")
    # The state of a run that goes on still holds what it asked before.
    return RequestState(
        status=status,
        message=MESSAGES[status],
        project_id=view["project_id"],
        request_id=view["id"],
        questions=[
            Question(
                field=q["field"], question=q["question"], choices=q.get("choices") or []
            )
            for q in view.get("questions") or []
        ]
        if status == "questions"
        else [],
        plan=_plan(plan) if plan and status not in ("working", "questions") else None,
        approve_url=f"{web_url}/c/{view['conversation_id']}?project={view['project_id']}"
        if waiting
        else None,
        result=_result(view["report"], plan)
        if status in FINAL and view.get("report")
        else None,
        error=Problem(
            code=str(error.get("code")),
            message=str(error.get("message")),
            retryable=bool(error.get("retryable")),
        )
        if error
        else None,
    )
