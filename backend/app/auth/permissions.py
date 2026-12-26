"""Roles and actions (F14). Pure data: no database, no web framework.

A role belongs to one *organization membership*. It grants actions only inside projects of that
organization; it never grants access to another organization's projects, and a person who is not a
member sees such a project as nonexistent (``NOT_FOUND``). ``PERMISSION_DENIED`` means "you are a
member, but your role does not allow this action".
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    ENGINEER = "engineer"
    REVIEWER = "reviewer"
    VIEWER = "viewer"


class Action(StrEnum):
    PROJECT_READ = "project.read"
    PROJECT_CREATE = "project.create"  # checked against the organization, not a project
    DOCUMENT_READ = "document.read"
    DOCUMENT_IMPORT = "document.import"
    DOCUMENT_DOWNLOAD = "document.download"
    REQUEST_READ = "request.read"
    REQUEST_CREATE = "request.create"
    REQUEST_CLARIFY = "request.clarify"
    REQUEST_EDIT = "request.edit"
    REQUEST_APPROVE = "request.approve"
    REQUEST_REJECT = "request.reject"
    ARTIFACT_DOWNLOAD = "artifact.download"
    JOB_READ = "job.read"
    JOB_CANCEL = "job.cancel"
    DOCUMENT_ROLLBACK = "document.rollback"  # F18: new revision from an older one
    AUDIT_READ = "audit.read"  # F18
    MEMBER_READ = "member.read"  # F18, checked against the organization
    MEMBER_MANAGE = "member.manage"  # F18, admin and owner only
    CHANGE_READ = "change.read"  # F21
    CHANGE_CREATE = "change.create"  # F21: start a change request (runs the dry run)
    CHANGE_DECIDE = "change.decide"  # F21: approve (and apply) or reject
    KNOWLEDGE_READ = (
        "knowledge.read"  # F26: search and list project knowledge and rule packs
    )
    KNOWLEDGE_WRITE = "knowledge.write"  # F26: upload or delete knowledge, add or deactivate rule packs
    WORKFLOW_READ = "workflow.read"  # F27
    WORKFLOW_WRITE = "workflow.write"  # F27: create, edit, import, delete workflows
    WORKFLOW_RUN = "workflow.run"  # F27: dry run, run, create a batch
    BATCH_CONFIRM = (
        "batch.confirm"  # F27 (D-038 D-2): confirm a batch; engineers do not have it
    )

    DRAWING_CREATE = "drawing.create"  # F33: make a drawing document from a part
    DRAWING_EDIT = "drawing.edit"  # F33: change a drawing's layout and texts
    SETTINGS_READ = "settings.read"  # F36: model policy; admin and owner only
    SETTINGS_WRITE = "settings.write"  # F36, admin and owner only
    USAGE_READ = "usage.read"  # F36: model calls and cost; engineers do not have it


_READ = frozenset(
    {
        Action.PROJECT_READ,
        Action.DOCUMENT_READ,
        Action.DOCUMENT_DOWNLOAD,
        Action.REQUEST_READ,
        Action.ARTIFACT_DOWNLOAD,
        Action.JOB_READ,
        Action.MEMBER_READ,
        Action.CHANGE_READ,
        Action.KNOWLEDGE_READ,
        Action.WORKFLOW_READ,
    }
)
_REVIEW = _READ | {
    Action.REQUEST_APPROVE,
    Action.REQUEST_REJECT,
    Action.AUDIT_READ,
    Action.CHANGE_DECIDE,
    Action.BATCH_CONFIRM,
    Action.USAGE_READ,
}
# An engineer starts batches but cannot confirm them (D-038 D-2); reviewer, admin and owner can.
_ENGINEER = (_REVIEW - {Action.BATCH_CONFIRM, Action.USAGE_READ}) | {
    Action.PROJECT_CREATE,
    Action.DOCUMENT_IMPORT,
    Action.REQUEST_CREATE,
    Action.REQUEST_CLARIFY,
    Action.REQUEST_EDIT,
    Action.JOB_CANCEL,
    Action.DOCUMENT_ROLLBACK,
    Action.CHANGE_CREATE,
    Action.KNOWLEDGE_WRITE,
    Action.WORKFLOW_WRITE,
    Action.WORKFLOW_RUN,
    Action.DRAWING_CREATE,
    Action.DRAWING_EDIT,
}

# Reviewer: reads and decides (approve / reject), changes nothing. Viewer: reads only.
# Admin and owner have every action today; organization administration (members, billing) is later work.
ROLE_ACTIONS: dict[Role, frozenset[Action]] = {
    Role.VIEWER: _READ,
    Role.REVIEWER: _REVIEW,
    Role.ENGINEER: _ENGINEER,
    Role.ADMIN: frozenset(Action),
    Role.OWNER: frozenset(Action),
}


# F58 (D-080): all that an assistant token may do, together with the role of its user. A new action is refused until it
# is added here. Approving, editing, confirming and applying stay with a person.
ASSISTANT_ACTIONS = frozenset(
    {
        Action.PROJECT_READ,
        Action.DOCUMENT_READ,
        Action.REQUEST_READ,
        Action.REQUEST_CREATE,
        Action.REQUEST_CLARIFY,
        Action.JOB_READ,
    }
)


@dataclass(frozen=True)
class AssistantGrant:
    """A call made with an assistant token: the user it acts for, in this organization only."""

    token_id: str
    name: str
    user_id: str
    organization_id: str


def allows(role: str | None, action: Action) -> bool:
    """True when ``role`` (a string from ``memberships.role``) may perform ``action``. Unknown roles allow nothing."""
    try:
        return action in ROLE_ACTIONS[Role(role)]
    except (ValueError, KeyError):
        return False
