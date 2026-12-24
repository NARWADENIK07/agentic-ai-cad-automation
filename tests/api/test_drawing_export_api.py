"""F33 Step 4 part 6: exports and rollback of a drawing, and their security tests. Each file is read back."""

from __future__ import annotations

import hashlib
import io
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest
from api_support import V1
from drawing_support import Shop

from backend.app.auth.permissions import Role
from backend.app.database.base import utc_now
from backend.app.database.models import AuditLog, CadDocument, CadRevision
from backend.app.repositories.revision_store import DbRevisionStore
from cad_adapters.mock import drawing as mock_drawing
from engineering.drawing_engine import read_dxf, read_pdf
from engineering.drawing_engine.dxf import plain_text
from tests.unit.test_drawing_build import FIELDS

SVG = "{http://www.w3.org/2000/svg}"
OLD_DRAWINGS = Path(__file__).parents[1] / "fixtures" / "drawings"
FORMATS = ["PDF", "SVG", "DXF", "FCStd"]
DXF_WARNINGS = {"DXF_OMITS_DIMENSIONS", "DXF_OMITS_TITLE_BLOCK", "DXF_OMITS_CENTER_MARKS", "DXF_OMITS_VIEW_GRAPHICS", "DXF_HIDDEN_EDGES_SOLID"}  # fmt: skip
FCSTD_WARNINGS = {"FCSTD_PAGE_NOT_READABLE"}
EVIL = "<script>alert(1)</script>"
BREAK = "x) Tj ET Q /JS (app.alert\\(1\\)) (<b>&amp;"


@pytest.fixture
def shop(tmp_path):
    made = Shop(tmp_path)
    made.drawing()
    yield made
    made.api.runtime.close()


def error(response, status: int, code: str) -> str:
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    return response.json()["error"]["message"]


def export(shop, fmt: str, client=None, name="plate_drw", key=None, **more):
    return (client or shop.client).post(
        f"{shop.documents}/{name}/export",
        json={"format": fmt, **more},
        headers={"Idempotency-Key": key} if key else {},
    )


def download(shop, view: dict) -> bytes:
    out = shop.client.get(view["download_url"])
    assert out.status_code == 200, out.text
    assert "attachment" in out.headers["content-disposition"]
    assert hashlib.sha256(out.content).hexdigest() == view["sha256"]
    assert len(out.content) == view["size_bytes"] > 0
    return out.content


def codes(view: dict) -> set[str]:
    return {w["code"] for w in view["warnings"]}


def exports_on_disk(shop) -> list[str]:
    root = shop.api.runtime.workspace
    return sorted(p.name for p in (root / "conversions").rglob("*") if p.is_file())


def change_part(shop) -> None:
    from backend.app.repositories.revision_store import DbRevisionStore

    runtime = shop.api.runtime
    store = DbRevisionStore(runtime.session_factory, runtime.workspace / "store", "x")
    area = store.stage(shop.project, "plate")
    with open(area.working_path, "ab") as handle:
        handle.write(b"changed")
    store.promote(area, actor="x", validation_report={"status": "pass", "checks": []})


def pdf_page(data: bytes):
    from pypdf import PdfReader

    (page,) = PdfReader(io.BytesIO(data), strict=True).pages
    return page


# ---- the files, read back -----------------------------------------------------------------------
def test_the_pdf_is_one_vector_page_with_every_dimension(shop) -> None:
    view = export(shop, "PDF").json()
    data = download(shop, view)
    facts = read_pdf(data)
    assert (facts["header_ok"], facts["eof_ok"], facts["xref_ok"], facts["pages"]) == (True, True, True, 1)  # fmt: skip
    page = pdf_page(data)
    assert not page.images
    text = page.extract_text()
    for d in shop.client.get(f"{shop.documents}/plate_drw/sheet").json()["dimensions"]:
        assert d["text"].lstrip("Ø") in text, d
    assert FIELDS["drawing_number"] in text
    assert codes(view) == set() and view["stale"] is False
    assert "pdf_vector_only" in {c["id"] for c in view["validation"]["checks"]}


def test_the_svg_is_the_stored_drawing(shop) -> None:
    view = export(shop, "SVG").json()
    data = download(shop, view)
    assert ET.fromstring(data).tag == f"{SVG}svg"
    assert data == shop.client.get(f"{shop.documents}/plate_drw/sheet/preview.svg").content  # fmt: skip
    assert codes(view) == set()


def test_the_dxf_says_what_it_leaves_out(shop) -> None:
    view = export(shop, "DXF").json()
    facts = read_dxf(download(shop, view))
    assert facts.entities
    drawn = shop.client.get(f"{shop.documents}/plate_drw/sheet").json()["dimensions"]
    assert "4× Ø8" in [plain_text(t) for t in facts.texts]
    assert all(t.isascii() for t in facts.texts)
    for d in drawn:
        if d["kind"] not in ("position", "diameter"):
            assert any(str(f"{d['value_mm']:.2f}") in t for t in facts.texts) or any(
                abs(n - d["value_mm"]) < 0.01 for n in facts.numbers
            ), d
    assert codes(view) == DXF_WARNINGS
    assert view["limits"]["loses"] == [
        "title block", "center marks", "hole position dimensions",
        "view labels", "section hatch", "cutting-plane lines", "detail circles",
    ]  # fmt: skip


def test_the_native_file_is_the_stored_revision(shop) -> None:
    view = export(shop, "FCStd").json()
    head = shop.client.get(f"{shop.documents}/plate_drw").json()["head_revision_id"]
    assert view["revision_id"] == head and head in view["download_url"]
    assert zipfile.ZipFile(io.BytesIO(download(shop, view))).testzip() is None
    assert view["validation"]["status"] == "pass" and view["validation"]["checks"]


def replace_stored(shop, change) -> bytes:
    """Make the stored head revision another file, as if it had been saved so. Returns its bytes."""
    head = shop.client.get(f"{shop.documents}/plate_drw").json()["head_revision_id"]
    runtime = shop.api.runtime
    files = DbRevisionStore(runtime.session_factory, runtime.workspace / "store", "x")
    stored = files.revision_path(shop.project, "plate_drw", head)
    stored.chmod(0o644)
    change(stored)
    data = stored.read_bytes()
    with runtime.session_factory.begin() as session:
        row = session.get(CadRevision, head)
        row.sha256, row.size_bytes = hashlib.sha256(data).hexdigest(), len(data)
    return data


@pytest.mark.parametrize("name", ["limit16", "rules1/flagship", "rules1/plate20", "rules2/flagship", "rules2/plate20"])  # fmt: skip
def test_the_fcstd_of_an_old_drawing_warns_and_is_handed_out_unchanged(
    shop, name
) -> None:
    """D-066: the files are drawings that earlier versions of the app saved on real FreeCAD."""
    old = OLD_DRAWINGS / name / "drawing.FCStd"
    data = replace_stored(shop, lambda stored: stored.write_bytes(old.read_bytes()))
    view = export(shop, "FCStd").json()
    (page, warning) = view["warnings"]
    assert page["code"] == "FCSTD_PAGE_NOT_READABLE"
    assert warning["code"] == "FCSTD_SAMPLE_TITLE_BLOCK"
    assert "does not show your values" in warning["message"]
    assert "title block" in view["limits"]["loses"]
    assert download(shop, view) == data == old.read_bytes()
    change_part(shop)
    assert codes(export(shop, "FCStd").json()) == {*FCSTD_WARNINGS, "FCSTD_SAMPLE_TITLE_BLOCK", "DRAWING_SOURCE_CHANGED"}  # fmt: skip


@pytest.mark.parametrize(
    ("files", "old"),
    [
        (["cadstudio_sheet.svg"], False),
        (
            ["cadstudio_sheet.svg", "simple.svg"],
            False,
        ),  # simple.svg: hatch of a section
        (["simple.svg", "A3_Landscape_ISO5457_advanced.svg"], True),
        (["Default_Template_A4_Landscape.svg"], True),
    ],
)
def test_only_a_sheet_that_is_not_ours_warns(shop, files, old) -> None:
    def add(stored) -> None:
        with zipfile.ZipFile(stored, "a") as archive:
            for name in files:
                archive.writestr(name, "<svg/>")

    replace_stored(shop, add)
    view = export(shop, "FCStd").json()
    assert codes(view) == FCSTD_WARNINGS | (
        {"FCSTD_SAMPLE_TITLE_BLOCK"} if old else set()
    )
    assert ("title block" in view["limits"]["loses"]) is old


def test_the_fcstd_says_what_is_wrong_with_the_page_of_freecad(shop) -> None:
    """F33-NATIVE-LOOK: only the FCStd, and with the faults a person will see."""
    (warning,) = export(shop, "FCStd").json()["warnings"]
    assert warning["code"] == "FCSTD_PAGE_NOT_READABLE"
    for fault in ("not a readable drawing", "dimensions", "notes", "solid colour", "cutting line", "view names", "PDF or SVG"):  # fmt: skip
        assert fault in warning["message"]
    for fmt in ("PDF", "SVG", "DXF"):
        assert "FCSTD_PAGE_NOT_READABLE" not in codes(export(shop, fmt).json())


@pytest.mark.parametrize("fmt", FORMATS)
def test_every_answer_has_the_same_facts_and_every_warning(shop, fmt) -> None:
    fresh = export(shop, fmt).json()
    keys = {"document", "revision_id", "format", "limits", "stale", "stale_reason", "sha256",
            "size_bytes", "validation", "warnings", "download_url"}  # fmt: skip
    assert set(fresh) - {"export_id"} == keys
    assert (fresh["stale"], fresh["stale_reason"]) == (False, None)
    expected = {"DXF": DXF_WARNINGS, "FCStd": FCSTD_WARNINGS}.get(fmt, set())
    assert codes(fresh) == expected

    change_part(shop)
    stale = export(shop, fmt).json()
    assert (stale["stale"], stale["stale_reason"]) == (True, "source_changed")
    assert codes(stale) == {*expected, "DRAWING_SOURCE_CHANGED"}
    download(shop, stale)
    with shop.api.runtime.session_factory.begin() as session:
        session.query(CadDocument).filter_by(name="plate").one().deleted_at = utc_now()
    gone = export(shop, fmt).json()
    assert (gone["stale"], gone["stale_reason"]) == (True, "source_missing")
    (warning,) = [w for w in gone["warnings"] if w["code"] == "DRAWING_SOURCE_CHANGED"]
    assert "no longer exists" in warning["message"]
    assert str(shop.api.runtime.workspace) not in str([fresh, stale, gone])
    with shop.api.runtime.session_factory() as session:
        kinds = [r.kind for r in session.query(AuditLog)]
    assert kinds.count("drawing.exported") == 3


@pytest.mark.parametrize("fmt", FORMATS)
def test_a_hole_the_drawing_cannot_show_is_in_every_export(tmp_path, fmt) -> None:
    shop = Shop(tmp_path)
    try:
        shop.part["body"]["holes"][0] |= {"depth_mm": 6.0, "visible_from": ["-z"]}
        shop.drawing(views=[v for v in _plain()])
        view = export(shop, fmt).json()
        assert "DRAWING_OMITS_HOLES" in codes(view), view["warnings"]
    finally:
        shop.api.runtime.close()


def _plain() -> list[dict]:
    from tests.unit.test_drawing_build import VIEWS

    return VIEWS[:4]


def test_an_older_revision_can_be_exported(shop) -> None:
    first = shop.client.get(f"{shop.documents}/plate_drw/sheet").json()
    x, y = first["layout"]["iso"]
    out = shop.client.put(
        f"{shop.documents}/plate_drw/layout",
        json={"base_revision_id": first["revision"]["id"], "positions": {"iso": [x - 5, y]}},
    )  # fmt: skip
    assert shop.finished(out.json()["job_id"])["status"] == "completed"
    old = export(shop, "SVG", revision_id=first["revision"]["id"]).json()
    new = export(shop, "SVG").json()
    assert old["revision_id"] == first["revision"]["id"] != new["revision_id"]
    assert download(shop, old) == shop.client.get(first["preview_url"]).content
    assert download(shop, old) != download(shop, new)


@pytest.mark.parametrize("fmt", ["PDF", "SVG", "DXF"])
def test_markup_in_titles_and_notes_is_text_in_the_file(tmp_path, fmt) -> None:
    shop = Shop(tmp_path)
    try:
        shop.drawing(title_block={**FIELDS, "title": EVIL, "legal_owner": BREAK}, notes=[EVIL, BREAK])  # fmt: skip
        out = export(shop, fmt)
        assert out.status_code == 200, out.text
        data = download(shop, out.json())
        if fmt == "SVG":
            root = ET.fromstring(data)
            tags = {e.tag.removeprefix(SVG) for e in root.iter()}
            assert not tags & {"script", "image", "a", "b", "foreignObject", "style"}
            shown = [t.text or "" for t in root.iter(f"{SVG}text")]
            for typed in (EVIL, BREAK):
                assert sum(typed in line for line in shown) == 2, typed
        elif fmt == "PDF":
            page = pdf_page(data)
            assert not page.get("/Annots") and not page.get("/AA")
            catalog = page.indirect_reference.pdf.trailer["/Root"]
            assert not set(catalog) & {"/OpenAction", "/AA", "/Names", "/AcroForm"}
            text = page.extract_text()
            for typed in (EVIL, BREAK):
                assert text.count(typed) == 2, (typed, text)
        else:
            facts = read_dxf(data)
            for typed in (EVIL, BREAK):
                assert any(typed in t for t in facts.texts), typed
    finally:
        shop.api.runtime.close()


# ---- what is refused ------------------------------------------------------------------------------
@pytest.mark.parametrize("fmt", ["STEP", "IGES", "STL"])
def test_a_drawing_is_not_exported_as_a_part(shop, fmt) -> None:
    assert "PDF, SVG, DXF, FCStd" in error(export(shop, fmt), 422, "EXPORT_UNSUPPORTED")
    assert exports_on_disk(shop) == []


@pytest.mark.parametrize("fmt", ["PDF", "SVG", "DXF"])
def test_a_part_is_not_exported_as_a_drawing(shop, fmt) -> None:
    message = error(export(shop, fmt, name="plate"), 422, "EXPORT_UNSUPPORTED")
    assert "Only a drawing" in message
    assert exports_on_disk(shop) == []


def test_a_failed_check_keeps_no_file(shop, monkeypatch) -> None:
    broken = [{"id": "broken", "status": "fail"}]
    monkeypatch.setattr(mock_drawing, "sheet_checks", lambda *_: broken)
    error(export(shop, "PDF"), 422, "GEOMETRY_VALIDATION_FAILED")
    assert exports_on_disk(shop) == []
    assert not list((shop.api.runtime.workspace / "cad" / "sheets").iterdir())


def test_a_tampered_export_or_drawing_is_not_served(shop) -> None:
    view = export(shop, "SVG").json()
    root = shop.api.runtime.workspace
    (stored,) = (root / "conversions").rglob("*.svg")
    stored.write_bytes(stored.read_bytes() + b"<!-- -->")
    error(shop.client.get(view["download_url"]), 404, "NOT_FOUND")
    (native,) = (root / "store").rglob("plate_drw/revisions/r0001.FCStd")
    native.write_bytes(native.read_bytes() + b"x")
    for fmt in FORMATS:
        error(export(shop, fmt), 500, "INTERNAL_ERROR")


# ---- security of the export route ------------------------------------------------------------------
@pytest.mark.parametrize("role", [r.value for r in Role])
def test_every_role_exports_and_only_engineers_and_above_roll_back(shop, role) -> None:
    client = shop.api.add_member(shop.project, f"{role}@example.test", role)
    for fmt in FORMATS:  # every role has ``document.download``
        view = export(shop, fmt, client)
        assert view.status_code == 200, view.text
        assert client.get(view.json()["download_url"]).status_code == 200
    first = _second_revision(shop)
    out = _roll_back(shop, first, client)
    if role in ("viewer", "reviewer"):
        error(out, 403, "PERMISSION_DENIED")
        assert len(_revisions(shop)) == 2
    else:
        assert out.status_code == 201, out.text
        assert len(_revisions(shop)) == 3


def test_no_token_and_another_organization(shop) -> None:
    view = export(shop, "PDF").json()
    first = _second_revision(shop)
    before, files = len(shop.made), exports_on_disk(shop)
    anon = shop.api.anonymous()
    bob = shop.api.sign_in("bob@example.test")
    own = bob.post(f"{V1}/projects", json={"name": "bobs"}).json()["id"]
    for fmt in FORMATS:
        error(export(shop, fmt, anon), 401, "AUTHENTICATION_REQUIRED")
        assert "plate" not in error(export(shop, fmt, bob), 404, "NOT_FOUND")
        url = f"{shop.documents}/plate_drw/export".replace(shop.project, own)
        error(bob.post(url, json={"format": fmt}), 404, "DOCUMENT_NOT_FOUND")
    error(anon.get(view["download_url"]), 401, "AUTHENTICATION_REQUIRED")
    error(bob.get(view["download_url"]), 404, "NOT_FOUND")
    error(bob.get(view["download_url"].replace(shop.project, own)), 404, "NOT_FOUND")
    error(_roll_back(shop, first, anon), 401, "AUTHENTICATION_REQUIRED")
    error(_roll_back(shop, first, bob), 404, "NOT_FOUND")
    assert (len(shop.made), exports_on_disk(shop)) == (before, files)
    assert len(_revisions(shop)) == 2


def test_a_repeated_idempotency_key_on_export(shop) -> None:
    first = export(shop, "PDF", key="k-1")
    again = export(shop, "PDF", key="k-1")
    assert again.json() == first.json() and again.headers["idempotent-replay"] == "true"
    assert len(exports_on_disk(shop)) == 2  # one file and its facts
    error(export(shop, "SVG", key="k-1"), 409, "CONFLICT")
    error(export(shop, "FCStd", name="plate", key="k-1"), 409, "CONFLICT")
    # The key does not open the answer to someone without access.
    bob = shop.api.sign_in("bob@example.test")
    error(export(shop, "PDF", bob, key="k-1"), 404, "NOT_FOUND")


# ---- rollback ----------------------------------------------------------------------------------------
def _revisions(shop) -> list[str]:
    items = shop.client.get(f"{shop.documents}/plate_drw/revisions").json()["items"]
    return [r["id"] for r in items]


def _second_revision(shop) -> str:
    """Change the drawing once; returns the first revision's id."""
    (first,) = _revisions(shop)
    out = shop.client.put(
        f"{shop.documents}/plate_drw/layout",
        json={"base_revision_id": first, "notes": ["Changed."]},
    )
    assert shop.finished(out.json()["job_id"])["status"] == "completed"
    return first


def _roll_back(shop, revision: str, client=None, key=None):
    return (client or shop.client).post(
        f"{shop.documents}/plate_drw/revisions/{revision}/rollback",
        json={"confirm_name": "plate_drw"},
        headers={"Idempotency-Key": key} if key else {},
    )


def test_a_rolled_back_drawing_can_be_edited_and_exported(shop) -> None:
    first = _second_revision(shop)
    changed = _revisions(shop)[-1]
    out = _roll_back(shop, first, key="r-1")
    assert out.status_code == 201, out.text
    assert _roll_back(shop, first, key="r-1").headers["idempotent-replay"] == "true"
    error(_roll_back(shop, changed, key="r-1"), 409, "CONFLICT")
    now = shop.client.get(f"{shop.documents}/plate_drw/sheet").json()
    assert now["revision"]["number"] == 3 and now["notes"] != ["Changed."]
    old = export(shop, "SVG", revision_id=first).json()
    assert download(shop, export(shop, "SVG").json()) == download(shop, old)
    # The base of an edit must be the new current revision, not the one it is a copy of.
    url = f"{shop.documents}/plate_drw/layout"
    error(shop.client.put(url, json={"base_revision_id": first, "notes": []}), 409, "CONFLICT")  # fmt: skip
    out = shop.client.put(url, json={"base_revision_id": now["revision"]["id"], "notes": []})  # fmt: skip
    assert shop.finished(out.json()["job_id"])["status"] == "completed"
    assert len(_revisions(shop)) == 4


def test_a_rollback_to_a_drawing_of_an_older_part_is_stale(shop) -> None:
    first = _second_revision(shop)
    change_part(shop)
    assert _roll_back(shop, first).status_code == 201
    view = export(shop, "PDF").json()
    assert view["stale"] is True and "DRAWING_SOURCE_CHANGED" in codes(view)


def test_a_rollback_without_its_part_is_refused_and_creates_nothing(shop) -> None:
    first = _second_revision(shop)
    with shop.api.runtime.session_factory.begin() as session:
        session.query(CadDocument).filter_by(name="plate").one().deleted_at = utc_now()
    error(_roll_back(shop, first), 404, "DOCUMENT_NOT_FOUND")
    assert len(_revisions(shop)) == 2
