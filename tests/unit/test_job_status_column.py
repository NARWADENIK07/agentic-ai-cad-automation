"""F36-PG-STATUS: a column with a fixed list of values is wide enough for the longest one.

PostgreSQL refuses a longer text; SQLite does not check, so only a test like this one notices. A new column with a
name such as ``status`` or ``kind`` fails ``test_every_column_with_a_fixed_list_is_named_here`` until it is added.
"""

from __future__ import annotations

from typing import get_args

import pytest
from sqlalchemy import String, inspect

from automation_engine.batches import BATCH_STATUSES, ITEM_STATUSES
from backend.app.auth.permissions import Role
from backend.app.database import make_engine
from backend.app.database.migrate import upgrade
from backend.app.database.models import DOCUMENT_TYPES, Base
from backend.app.jobs.states import EventType, JobStatus

from engineering.change_intelligence.states import TRANSITIONS
from engineering.drawing_engine.spec import DrawingSpec

CHECKED = ("none", "pass", "warn", "fail")
# From the code where it has a list; written out where it uses single words.
FIXED = {
    "memberships.role": tuple(Role),
    "cad_documents.document_type": DOCUMENT_TYPES,
    "cad_revisions.kind": ("initial", "promote", "rollback", "overwrite"),
    "cad_revisions.validation_status": CHECKED,
    "drawing_specs.standard": get_args(DrawingSpec.model_fields["standard"].annotation),
    "drawing_specs.projection": get_args(
        DrawingSpec.model_fields["projection"].annotation
    ),
    "drawing_specs.sheet": get_args(DrawingSpec.model_fields["sheet"].annotation),
    "revision_links.kind": ("drawing_of",),
    "messages.role": ("user", "assistant", "system", "tool"),
    "approvals.decision": ("approved", "auto_approved", "rejected", "edit"),
    "cad_operations.validation_status": CHECKED,
    "validation_reports.status": CHECKED,
    "execution_jobs.status": tuple(JobStatus),
    "execution_jobs.kind": (
        "agent_request",
        "drawing_build",
        "batch_run",
        "workflow_run",
    ),
    "job_events.type": tuple(EventType),
    "change_requests.status": tuple(TRANSITIONS),
    "knowledge_documents.kind": ("pdf", "docx", "markdown", "text"),
    "knowledge_documents.status": ("indexed", "deleted"),
    "workflows.origin": ("created", "from_request", "imported"),
    "batch_runs.status": BATCH_STATUSES,
    "batch_items.status": ITEM_STATUSES,
    "batch_items.validation_status": CHECKED,
}
# Open lists: any part of the app may add a kind of event.
OPEN = {"audit_logs.kind", "auth_events.kind"}
NAMES = (
    "status", "kind", "type", "role", "decision", "origin", "standard", "projection", "sheet",
)  # fmt: skip


@pytest.fixture(scope="module")
def migrated(tmp_path_factory) -> dict[str, int]:
    url = f"sqlite:///{(tmp_path_factory.mktemp('db') / 'm.sqlite3').as_posix()}"
    upgrade(url)
    engine = make_engine(url)
    inspector = inspect(engine)
    found = {
        f"{table}.{c['name']}": c["type"].length
        for table in inspector.get_table_names()
        for c in inspector.get_columns(table)
        if isinstance(c["type"], String)
    }
    engine.dispose()
    return found


@pytest.mark.parametrize("column", sorted(FIXED))
def test_the_column_holds_the_longest_value_of_its_list(column, migrated):
    longest = max((str(v) for v in FIXED[column]), key=len)
    table, name = column.split(".")
    for where, length in (
        ("model", Base.metadata.tables[table].c[name].type.length),
        ("migrated", migrated[column]),
    ):
        assert length >= len(longest), (
            f"{column} ({where}): {longest!r} has {len(longest)} characters, the column {length}"
        )


def test_every_column_with_a_fixed_list_is_named_here():
    found = {
        f"{table}.{c.name}"
        for table, t in Base.metadata.tables.items()
        for c in t.c
        if isinstance(c.type, String)
        and (c.name in NAMES or c.name.endswith(("_status", "_type")))
    }
    assert found == set(FIXED) | OPEN
