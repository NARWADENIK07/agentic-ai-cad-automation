"""Roles and actions (F14). Pure data: no database, no web framework.

A role belongs to one *organization membership*. It grants actions only inside projects of that
organization; it never grants access to another organization's projects, and a person who is not a
member sees such a project as nonexistent (``NOT_FOUND``). ``PERMISSION_DENIED`` means "you are a
member, but your role does not allow this action".
"""

from __future__ import annotations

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


_READ = frozenset({Action.PROJECT_READ, Action.DOCUMENT_READ, Action.DOCUMENT_DOWNLOAD, Action.REQUEST_READ,
                   Action.ARTIFACT_DOWNLOAD, Action.JOB_READ})
_REVIEW = _READ | {Action.REQUEST_APPROVE, Action.REQUEST_REJECT}
_ENGINEER = _REVIEW | {Action.PROJECT_CREATE, Action.DOCUMENT_IMPORT, Action.REQUEST_CREATE, Action.REQUEST_CLARIFY,
                       Action.REQUEST_EDIT, Action.JOB_CANCEL}

# Reviewer: reads and decides (approve / reject), changes nothing. Viewer: reads only.
# Admin and owner have every action today; organization administration (members, billing) is later work.
ROLE_ACTIONS: dict[Role, frozenset[Action]] = {
    Role.VIEWER: _READ,
    Role.REVIEWER: _REVIEW,
    Role.ENGINEER: _ENGINEER,
    Role.ADMIN: frozenset(Action),
    Role.OWNER: frozenset(Action),
}


def allows(role: str | None, action: Action) -> bool:
    """True when ``role`` (a string from ``memberships.role``) may perform ``action``. Unknown roles allow nothing."""
    try:
        return action in ROLE_ACTIONS[Role(role)]
    except (ValueError, KeyError):
        return False
