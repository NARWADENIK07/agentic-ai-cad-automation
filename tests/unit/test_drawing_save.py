"""F33 Step 4 part 4: a drawing revision, its spec row and its link are saved together or not at all."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.database.models import CadRevision
from backend.app.repositories import Scope
from backend.app.repositories.revision_store import DbRevisionStore, DrawingSave
from backend.app.repositories.runs import (
    DocumentRepository,
    DrawingSpecRepository,
    RevisionLinkRepository,
)
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, parse_id
from engineering.drawing_engine.spec import DrawingSpec
from tests.unit.test_persistence import factory, world  # noqa: F401

PASS = {"status": "pass", "checks": []}
WARN = {"status": "warn", "checks": []}
FAIL = {"status": "fail", "checks": []}
TABLES = ("cad_documents", "cad_revisions", "drawing_specs", "revision_links", "validation_reports")  # fmt: skip


def fcstd(folder: Path, name: str, content: bytes) -> Path:
    path = folder / "src" / f"{name}.FCStd"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def drawing_of(part_name: str, part, **over) -> DrawingSave:
    """A spec for the stored revision ``part``, drawn at 1:2."""
    top = {"id": "top", "kind": "orthographic", "direction": "top", "show_hidden": False}  # fmt: skip
    data = {
        "drawing_spec_version": "1",
        "source_document": part_name,
        "source_revision_id": part.revision_id,
        "source_sha256": part.sha256,
        "standard": "ISO",
        "projection": "first_angle",
        "sheet": "A3",
        "scale": "auto",
        "views": [top],
        "title_block": {"title": "Plate Ø8"},
        "notes": ["Remove burrs."],
    }
    return DrawingSave(DrawingSpec.model_validate({**data, **over}), scale=0.5)


class World:
    def __init__(self, session_factory, project: str, tmp_path: Path) -> None:
        self.factory, self.project, self.tmp = session_factory, project, tmp_path
        self.root = tmp_path / "store"
        self.store = DbRevisionStore(session_factory, self.root, actor="ann")
        self.scope = Scope("ann", project)
        self.part = self.store.init_document(
            project, "plate", fcstd(tmp_path, "part", b"part"), actor="ann"
        )

    def save(self, drawing, name="plate_drw", report=PASS, content=b"sheet", **kw):
        return self.store.init_document(
            self.project, name, fcstd(self.tmp, "sheet", content), actor="ann",
            validation_report=report, drawing=drawing, **kw,
        )  # fmt: skip

    def staged(self, content: bytes, name: str = "plate_drw"):
        area = self.store.stage(self.project, name)
        Path(area.working_path).write_bytes(content)
        return area

    def state(self) -> tuple:
        with self.factory() as s:
            rows = {
                t: [tuple(r) for r in s.execute(text(f"SELECT * FROM {t}"))]
                for t in TABLES
            }
        files = {
            p.relative_to(self.root).as_posix(): p.read_bytes()
            for p in (self.root / self.project).glob("*/revisions/*")
        }
        return rows, files

    def refused(self, call, code: ErrorCode, reason: str | None = None) -> None:
        before = self.state()
        with pytest.raises(CADError) as err:
            call()
        assert err.value.code == code
        if reason:
            assert err.value.details["reason"] == reason
        assert self.state() == before


@pytest.fixture
def w(factory, world, tmp_path) -> World:  # noqa: F811
    return World(factory, world["a"], tmp_path)


def test_a_drawing_is_saved_with_its_spec_and_its_link(w) -> None:
    drawing = drawing_of("plate", w.part)
    record = w.save(drawing, report=WARN)
    assert (record.kind, record.number, record.validation_status) == ("initial", 1, "warn")  # fmt: skip
    with w.factory() as s:
        documents = {d.name: d for d in DocumentRepository(s, w.scope).list()}
        assert documents["plate_drw"].document_type == "drawing"
        assert documents["plate"].document_type == "unknown"
        row = DrawingSpecRepository(s, w.scope).for_revision(record.revision_id)
        assert parse_id(row.id, IdPrefix.DRAWING_SPEC)
        assert row.document_id == documents["plate_drw"].id
        assert row.source_document_id == documents["plate"].id
        assert (row.source_revision_id, row.source_sha256) == (w.part.revision_id, w.part.sha256)  # fmt: skip
        assert (row.standard, row.projection, row.sheet) == ("ISO", "first_angle", "A3")
        assert row.scale_text == "1:2"  # what was drawn; the spec still says "auto"
        assert row.spec["scale"] == "auto" and row.created_by == "ann"
        # The stored spec is the whole request: it loads again and has the same hash.
        assert DrawingSpec.model_validate(row.spec) == drawing.spec
        assert DrawingSpec.model_validate(row.spec).spec_hash == row.spec_hash
        (link,) = RevisionLinkRepository(s, w.scope).for_revision(record.revision_id)
        assert (link.target_revision_id, link.kind, link.target_sha256) == (
            w.part.revision_id, "drawing_of", w.part.sha256,
        )  # fmt: skip
        assert DrawingSpecRepository(s, w.scope).for_revision(w.part.revision_id) is None  # fmt: skip


def test_a_new_drawing_revision_gets_its_own_spec(w) -> None:
    first = w.save(drawing_of("plate", w.part))
    second = w.store.promote(
        w.staged(b"sheet 2"), actor="ann", validation_report=PASS,
        drawing=drawing_of("plate", w.part, sheet="A2"),
    )  # fmt: skip
    with w.factory() as s:
        specs = DrawingSpecRepository(s, w.scope)
        assert specs.for_revision(first.revision_id).sheet == "A3"
        assert specs.for_revision(second.revision_id).sheet == "A2"
        links = RevisionLinkRepository(s, w.scope)
        assert len(links.for_revision(second.revision_id)) == 1


@pytest.mark.parametrize("save", ["first", "promote"])
@pytest.mark.parametrize("fails", ["revision", "spec", "link", "commit"])
def test_a_failure_at_any_point_saves_nothing(w, monkeypatch, save, fails) -> None:
    from backend.app.repositories.runs import RevisionRepository

    drawing = drawing_of("plate", w.part)
    if save == "promote":
        w.save(drawing)
        area = w.staged(b"sheet 2")

    def call():
        if save == "first":
            return w.save(drawing)
        return w.store.promote(
            area, actor="ann", validation_report=PASS, drawing=drawing
        )

    before = w.state()

    def boom(*_a, **_k):
        raise RuntimeError("injected")

    owner = {
        "revision": RevisionRepository,
        "spec": DrawingSpecRepository,
        "link": RevisionLinkRepository,
        "commit": Session,
    }[fails]
    monkeypatch.setattr(owner, "commit" if fails == "commit" else "add", boom)
    with pytest.raises(RuntimeError):
        call()
    monkeypatch.undo()
    assert w.state() == before
    assert call().number == (1 if save == "first" else 2)  # and it can be repeated


def test_a_source_that_is_not_the_stored_revision_is_refused(w, world) -> None:  # noqa: F811
    good = w.part
    cases = [
        (drawing_of("plate", good, source_sha256="0" * 64), ErrorCode.CONFLICT, "source_checksum"),
        (drawing_of("plate", good, source_revision_id="rev_" + "0" * 32), ErrorCode.NOT_FOUND, None),
        (drawing_of("nothing", good), ErrorCode.DOCUMENT_NOT_FOUND, None),
    ]  # fmt: skip
    for drawing, code, reason in cases:
        w.refused(lambda d=drawing: w.save(d), code, reason)
    # A revision of another document in the project, and one of another project.
    other = w.store.init_document(w.project, "other", fcstd(w.tmp, "o", b"o"), actor="ann")  # fmt: skip
    w.refused(lambda: w.save(drawing_of("plate", other)), ErrorCode.NOT_FOUND)
    foreign = w.store.init_document(world["b"], "plate", fcstd(w.tmp, "f", b"f"), actor="bob")  # fmt: skip
    w.refused(lambda: w.save(drawing_of("plate", foreign)), ErrorCode.NOT_FOUND)


def test_a_drawing_whose_checks_failed_is_never_saved(w) -> None:
    drawing = drawing_of("plate", w.part)
    for report in (FAIL, None, {"status": "unmeasured"}):
        w.refused(lambda r=report: w.save(drawing, report=r), ErrorCode.VALIDATION_FAILED)  # fmt: skip
    w.save(drawing)
    area = w.staged(b"sheet 2")
    w.refused(  # an override reason is for parts, not for drawings
        lambda: w.store.promote(
            area, actor="ann", validation_report=FAIL, override_reason="please", drawing=drawing,
        ),
        ErrorCode.VALIDATION_FAILED,
    )  # fmt: skip


def test_a_drawing_takes_no_revision_without_a_spec(w) -> None:
    w.save(drawing_of("plate", w.part))
    area = w.staged(b"sheet 2")
    reason = "drawing_needs_spec"
    w.refused(
        lambda: w.store.promote(area, actor="ann", validation_report=PASS),
        ErrorCode.INVALID_OPERATION,
        reason,
    )
    w.refused(lambda: w.save(None, overwrite=True), ErrorCode.INVALID_OPERATION, reason)


def _two_revisions(w):
    """A drawing drawn at 1:2 on A3, then changed to A2 with another report."""
    old = {**WARN, "checks": [{"id": "c", "status": "warn"}], "preview": {"id": "art_1"}}  # fmt: skip
    first = w.save(drawing_of("plate", w.part), report=old)
    second = w.store.promote(
        w.staged(b"sheet 2"), actor="ann", validation_report=PASS,
        drawing=drawing_of("plate", w.part, sheet="A2"),
    )  # fmt: skip
    return first, second, old


def test_a_rollback_of_a_drawing_copies_its_spec_its_link_and_its_report(w) -> None:
    first, second, old = _two_revisions(w)
    before = w.state()
    back = w.store.rollback_to(w.project, "plate_drw", first.revision_id, actor="ben")
    assert (back.kind, back.number, back.rolled_back_to) == ("rollback", 3, first.revision_id)  # fmt: skip
    assert back.sha256 == first.sha256 != second.sha256
    assert back.validation_status == "warn"
    with w.factory() as s:
        specs = DrawingSpecRepository(s, w.scope)
        copy, origin = specs.for_revision(back.revision_id), specs.for_revision(first.revision_id)  # fmt: skip
        assert copy.id != origin.id
        for name in ("document_id", "source_document_id", "source_revision_id", "source_sha256",
                     "standard", "projection", "sheet", "scale_text", "spec", "spec_hash"):  # fmt: skip
            assert getattr(copy, name) == getattr(origin, name), name
        assert (copy.sheet, copy.scale_text, copy.created_by) == ("A3", "1:2", "ben")
        links = RevisionLinkRepository(s, w.scope)
        (link,) = links.for_revision(back.revision_id)
        assert (link.target_revision_id, link.kind, link.target_sha256) == (
            w.part.revision_id, "drawing_of", w.part.sha256,
        )  # fmt: skip
        report = s.get(CadRevision, back.revision_id).validation_report
        assert report == old
    # The older revisions are as they were.
    rows, files = w.state()
    for table in ("cad_revisions", "drawing_specs", "revision_links"):
        assert set(map(str, before[0][table])) <= set(map(str, rows[table]))
        assert len(rows[table]) == len(before[0][table]) + 1
    assert before[1].items() <= files.items()


@pytest.mark.parametrize("fails", ["spec", "link", "commit"])
def test_a_failed_rollback_of_a_drawing_saves_nothing(w, monkeypatch, fails) -> None:
    first, _, _ = _two_revisions(w)
    before = w.state()

    def boom(*_a, **_k):
        raise RuntimeError("injected")

    owner = {"spec": DrawingSpecRepository, "link": RevisionLinkRepository, "commit": Session}[fails]  # fmt: skip
    monkeypatch.setattr(owner, "commit" if fails == "commit" else "add", boom)
    with pytest.raises(RuntimeError):
        w.store.rollback_to(w.project, "plate_drw", first.revision_id, actor="ann")
    monkeypatch.undo()
    assert w.state() == before


def test_a_part_never_gets_a_drawing_spec(w) -> None:
    drawing = drawing_of("plate", w.part)
    area = w.staged(b"part 2", "plate")
    w.refused(
        lambda: w.store.promote(area, actor="ann", validation_report=PASS, drawing=drawing),
        ErrorCode.CONFLICT,
        "not_a_drawing",
    )  # fmt: skip
    w.refused(
        lambda: w.save(drawing, name="plate", overwrite=True),
        ErrorCode.CONFLICT,
        "not_a_drawing",
    )
    sheet = w.save(drawing)
    w.refused(
        lambda: w.save(drawing_of("plate_drw", sheet), name="copy"),
        ErrorCode.INVALID_PARAMETERS,
        "source_is_a_drawing",
    )


def test_the_spec_is_stored_as_json_with_its_own_values(w) -> None:
    w.save(drawing_of("plate", w.part))
    with w.factory() as s:
        raw = s.execute(text("SELECT spec FROM drawing_specs")).scalar_one()
    assert json.loads(raw)["title_block"] == {"title": "Plate Ø8"}


def _solids(*measured, key="solid_count") -> dict:
    return {"status": "pass", "checks": [{"id": key, "status": "pass", "measured": m} for m in measured]}  # fmt: skip


@pytest.mark.parametrize(
    ("report", "expected"),
    [
        (_solids(1), "part"),
        (_solids(1.0), "part"),
        (_solids(1, key="exp_solid_count"), "part"),
        (_solids(2, 1), "part"),  # the last step measured the finished document
        (_solids(1, 2), "unknown"),
        (_solids(3), "unknown"),  # several solids: maybe an assembly, never a guess
        (_solids(0), "unknown"),
        (_solids(None), "unknown"),  # unmeasured
        (_solids(True), "unknown"),
        (_solids("1"), "unknown"),
        (PASS, "unknown"),
        (None, "unknown"),
        ({"checks": [*_solids(1)["checks"], *_solids(2, key="exp_solid_count")["checks"]]}, "unknown"),
    ],
)  # fmt: skip
def test_a_new_document_is_a_part_only_with_one_measured_solid(
    w, report, expected
) -> None:
    source = fcstd(w.tmp, "x", b"x")
    w.store.init_document(
        w.project, "fresh", source, actor="ann", validation_report=report
    )
    with w.factory() as s:
        found = DocumentRepository(s, w.scope).by_name("fresh").document_type
    assert found == expected
