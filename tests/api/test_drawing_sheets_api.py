"""F33 Step 4 part 5: the drawing-sheet routes and their security tests (mock adapter, temporary database)."""

from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from copy import deepcopy

import pytest
from api_support import V1, fcstd_bytes
from drawing_support import NOTES, Shop, body

from backend.app.auth.permissions import Action, Role, allows
from backend.app.database.models import AuditLog, CadDocument, CadRevision
from cad_adapters.mock import MockAdapter
from engineering.drawing_engine.build import STAGES
from tests.unit.test_drawing_build import FIELDS, VIEWS

SVG = "{http://www.w3.org/2000/svg}"


@pytest.fixture
def shop(tmp_path):
    made = Shop(tmp_path)
    yield made
    made.api.runtime.close()


def error(response, status: int, code: str) -> str:
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    return response.json()["error"]["message"]


# ---- permissions ---------------------------------------------------------------------------
def test_only_engineer_admin_and_owner_make_and_edit_drawings() -> None:
    makers = {Role.ENGINEER, Role.ADMIN, Role.OWNER}
    for role in Role:
        assert allows(role, Action.DRAWING_CREATE) == (role in makers)
        assert allows(role, Action.DRAWING_EDIT) == (role in makers)
        assert allows(role, Action.DOCUMENT_READ)
        assert allows(role, Action.ARTIFACT_DOWNLOAD)


@pytest.mark.parametrize("role", [r.value for r in Role])
def test_every_role_on_every_route(shop, role) -> None:
    shop.drawing()
    client = shop.api.add_member(shop.project, f"{role}@example.test", role)
    assert client.get(f"{shop.documents}/plate/drawing-options").status_code == 200
    assert client.get(f"{shop.documents}/plate_drw/sheet").status_code == 200
    assert client.get(f"{shop.documents}/plate_drw/sheet/preview.svg").status_code == 200  # fmt: skip
    out = shop.create(client, drawing_name="second")
    if role in ("viewer", "reviewer"):
        error(out, 403, "PERMISSION_DENIED")
        assert shop.names() == ["plate", "plate_drw"]
        jobs = shop.client.get(f"{V1}/projects/{shop.project}/jobs").json()["items"]
        assert len(jobs) == 1  # nothing was queued
    else:
        assert out.status_code == 202, out.text
        assert shop.finished(out.json()["job_id"])["status"] == "completed"
        assert "second" in shop.names()


ROUTES = [
    ("GET", "plate/drawing-options"),
    ("POST", "plate/drawing-sheets"),
    ("GET", "plate_drw/sheet"),
    ("GET", "plate_drw/sheet/preview.svg"),
]


@pytest.mark.parametrize(("method", "route"), ROUTES)
def test_no_token_and_another_organization(shop, method, route) -> None:
    shop.drawing()
    created = len(shop.made)
    send = {"json": body(drawing_name="x")} if method == "POST" else {}
    url = f"{shop.documents}/{route}"
    error(shop.api.anonymous().request(method, url, **send), 401, "AUTHENTICATION_REQUIRED")  # fmt: skip
    bob = shop.api.sign_in("bob@example.test")  # owner of an organization of his own
    out = bob.request(method, url, **send)
    message = error(out, 404, "NOT_FOUND")
    assert "plate" not in message
    # The real document name in bob's own project is simply not there.
    own = bob.post(f"{V1}/projects", json={"name": "bobs"}).json()["id"]
    out = bob.request(method, url.replace(shop.project, own), **send)
    error(out, 404, "DOCUMENT_NOT_FOUND")
    assert shop.names() == ["plate", "plate_drw"]
    assert len(shop.made) == created  # no CAD adapter was started for any of them


# ---- options -------------------------------------------------------------------------------
def test_options_measure_the_part_and_propose_views_with_reasons(shop) -> None:
    out = shop.client.get(f"{shop.documents}/plate/drawing-options").json()
    assert out["part"] == {
        "size_mm": [120, 80, 10],
        "solid_count": 1,
        "holes_dimensioned_max": 16,
        "holes_truncated": None,
        "hole_count": 4,
    }
    assert out["source"]["document_type"] == "unknown"  # an upload is not measured
    projections = {s["id"]: s["projections"] for s in out["standards"]}
    assert projections == {"ISO": ["first_angle", "third_angle"], "ASME": ["third_angle"]}  # fmt: skip
    assert [s["id"] for s in out["sheets"]] == ["A4", "A3", "A2", "A1", "A0"]
    assert out["proposed"]["scale"] == {"value": 1.0, "label": "1:1"}
    assert [v["direction"] for v in out["proposed"]["views"]] == ["front", "top", "left", "isometric"]  # fmt: skip
    assert all(p["reason"] for p in out["proposed"]["proposals"])
    on_sheet = [v["direction"] for v in out["proposed"]["views"] if v["kind"] == "orthographic"]  # fmt: skip
    (hidden,) = [p for p in out["proposed"]["proposals"] if p["kind"] == "hidden_lines"]
    assert hidden["params"]["views"] == on_sheet == ["front", "top", "left"]
    assert out["title_block"]["required"] == list(FIELDS)
    assert out["drawing_name"] == "plate_drw"
    # A revision never changes, so it is measured once.
    before = len(shop.made)
    shop.client.get(f"{shop.documents}/plate/drawing-options?sheet=A0")
    assert len(shop.made) == before
    assert shop.leftovers() == []


def test_options_propose_a_section_for_a_blind_hole(shop) -> None:
    shop.part["body"]["holes"][0]["depth_mm"] = 6.0
    out = shop.client.get(f"{shop.documents}/plate/drawing-options").json()
    (section,) = [p for p in out["proposed"]["proposals"] if p["kind"] == "section" and p["status"] == "proposed"]  # fmt: skip
    assert section["feature"] == "hole_0" and "blind hole" in section["reason"]


def test_options_refuse_what_cannot_be_drawn(shop) -> None:
    shop.part["body"]["solid_count"] = 2
    out = shop.client.get(f"{shop.documents}/plate/drawing-options")
    assert "more than one solid" in error(out, 422, "INVALID_PARAMETERS")
    out = shop.client.get(f"{shop.documents}/nothing/drawing-options")
    error(out, 404, "DOCUMENT_NOT_FOUND")
    out = shop.client.get(f"{shop.documents}/plate/drawing-options?sheet=A9")
    error(out, 422, "INVALID_PARAMETERS")
    out = shop.client.get(f"{shop.documents}/plate/drawing-options?adapter_id=bridge")
    error(out, 422, "CAPABILITY_UNSUPPORTED")
    assert shop.leftovers() == []


# ---- create, sheet, preview ------------------------------------------------------------------
def test_a_drawing_is_created_read_and_shown(shop) -> None:
    out = shop.create()
    assert out.status_code == 202, out.text
    accepted = out.json()
    assert accepted["drawing_name"] == "plate_drw"
    job = shop.finished(accepted["job_id"])
    assert (job["kind"], job["status"], job["error"]) == ("drawing_build", "completed", None)  # fmt: skip
    result = job["result"]
    assert result["document"] == "plate_drw" and result["validation_status"] == "pass"
    assert result["spec_hash"] == accepted["spec_hash"]

    view = shop.client.get(f"{shop.documents}/plate_drw").json()
    assert view["document_type"] == "drawing"
    sheet = shop.client.get(f"{shop.documents}/plate_drw/sheet").json()
    part = shop.client.get(f"{shop.documents}/plate/inspect").json()["revision"]
    assert sheet["source"] == {
        "document": "plate", "revision_id": part["id"], "sha256": part["sha256"],
        "current_revision_id": part["id"],
    }  # fmt: skip
    assert (sheet["stale"], sheet["stale_reason"], sheet["is_head"]) == (False, None, True)  # fmt: skip
    assert sheet["scale"] == {"requested": "auto", "drawn": "1:1"}
    assert {v["id"] for v in sheet["views"]} == {v["id"] for v in VIEWS} == set(sheet["layout"])  # fmt: skip
    assert len(sheet["dimensions"]) == 9
    (callout,) = [d for d in sheet["dimensions"] if d["kind"] == "diameter"]
    assert (callout["text"], callout["count"], callout["hole_indexes"]) == ("4× Ø8", 4, [0, 1, 2, 3])  # fmt: skip
    assert {d["source"] for d in sheet["dimensions"]} <= {"measured", "feature_parameter", "derived"}  # fmt: skip
    assert sheet["title_block"]["drawing_number"] == "SAMPLE-001"
    assert sheet["notes"] == NOTES
    assert sheet["validation"]["status"] == "pass" and sheet["validation"]["checks"]

    preview = shop.client.get(sheet["preview_url"])
    assert preview.status_code == 200
    assert preview.headers["content-type"] == "image/svg+xml"
    assert preview.headers["x-content-type-options"] == "nosniff"
    policy = preview.headers["content-security-policy"]
    assert policy.startswith("default-src 'none'") and "script-src" not in policy
    assert hashlib.sha256(preview.content).hexdigest() == preview.headers["x-preview-sha256"]  # fmt: skip
    assert ET.fromstring(preview.content).tag == f"{SVG}svg"
    # No file path of the server in any answer, and the build workspace is gone.
    for text in (str(sheet), str(job), str(view)):
        assert str(shop.api.runtime.workspace) not in text
    assert not list((shop.api.runtime.workspace / "cad" / "sheets").iterdir())
    with shop.api.runtime.session_factory() as session:
        kinds = [r.kind for r in session.query(AuditLog)]
        assert kinds.count("drawing.created") == 1


def test_markup_in_titles_and_notes_is_text_and_nothing_else(shop) -> None:
    evil = "<script>alert(1)</script>"
    image = '"><image href="http://evil.test/x" onload="alert(2)"/>'
    shop.drawing(
        title_block={**FIELDS, "title": evil, "legal_owner": image},
        notes=[evil, image, "]]> &amp; <!-- x -->", "${7*7} {{7*7}} %s"],
    )
    preview = shop.client.get(f"{shop.documents}/plate_drw/sheet/preview.svg")
    root = ET.fromstring(preview.content)  # still well-formed
    tags = {e.tag.removeprefix(SVG) for e in root.iter()}
    assert tags <= {"svg", "g", "title", "desc", "polyline", "polygon", "path", "text", "rect", "circle", "line"}  # fmt: skip
    for element in root.iter():
        for name, value in element.attrib.items():
            assert not name.lower().startswith("on") and "href" not in name.lower()
            assert "evil.test" not in value
    shown = [t.text or "" for t in root.iter(f"{SVG}text")]
    for typed in (evil, image, "]]> &amp; <!-- x -->", "${7*7} {{7*7}} %s"):
        assert any(typed in line for line in shown), typed
    sheet = shop.client.get(f"{shop.documents}/plate_drw/sheet")
    assert sheet.headers["content-type"] == "application/json"
    assert sheet.json()["title_block"]["title"] == evil


@pytest.mark.parametrize(
    ("over", "words"),
    [
        ({"title_block": {}}, "title block needs"),
        ({"title_block": {**FIELDS, "logo": "x"}}, "no field 'logo'"),
        ({"title_block": {**FIELDS, "title": "a\u0000b"}}, "control character"),
        ({"notes": ["line\nbreak"]}, "control character"),
        ({"notes": ["x" * 5000]}, "longer than"),
        ({"notes": ["x"] * 21}, ""),
        ({"standard": "ASME"}, "third-angle"),
        ({"scale": 0}, "scale"),
        ({"views": []}, ""),
        ({"views": VIEWS * 3}, ""),
        ({"views": [{**VIEWS[0], "id": "../../x"}]}, ""),
        ({"views": [{**VIEWS[0], "id": "a"}, {**VIEWS[0], "id": "b"}]}, "twice"),
        ({"drawing_name": "../../evil"}, "name"),
        ({"drawing_name": "a/b"}, "name"),
        ({"timeout_seconds": 0}, "timeout_seconds"),
        ({"source_sha256": "0" * 64}, ""),  # only the server says what the source is
        ({"source_document": "/etc/passwd"}, ""),
    ],
)
def test_a_bad_request_is_refused_before_a_job_exists(shop, over, words) -> None:
    message = error(shop.create(**over), 422, "INVALID_PARAMETERS")
    assert words in message
    assert shop.client.get(f"{V1}/projects/{shop.project}/jobs").json()["items"] == []
    shop.nothing_saved()


def test_other_refusals_of_create(shop) -> None:
    error(shop.create(name="nothing"), 404, "DOCUMENT_NOT_FOUND")
    error(shop.create(revision_id="rev_" + "0" * 32), 404, "NOT_FOUND")
    error(shop.create(adapter_id="bridge"), 422, "CAPABILITY_UNSUPPORTED")
    error(shop.create(drawing_name="plate"), 409, "CONFLICT")
    other = shop.upload("other")
    error(shop.create(revision_id=other["revision_id"]), 404, "NOT_FOUND")
    shop.drawing()
    message = error(shop.create(name="plate_drw", drawing_name="x"), 422, "INVALID_PARAMETERS")  # fmt: skip
    assert "is a drawing" in message


def test_an_adapter_without_sections_is_refused_before_a_job_exists(tmp_path) -> None:
    operations = dict(MockAdapter()._operations)
    operations["add_section_view"] = "unsupported"
    shop = Shop(tmp_path, lambda: MockAdapter(operations=operations, export_formats=["FCStd"], writes_files=True))  # fmt: skip
    try:
        message = error(shop.create(), 422, "CAPABILITY_UNSUPPORTED")
        assert "add_section_view" in message
        shop.drawing(views=VIEWS[:4])  # without a section it can
    finally:
        shop.api.runtime.close()


def test_a_repeated_idempotency_key_returns_the_same_job(shop) -> None:
    first = shop.create(key="k-1")
    shop.finished(first.json()["job_id"])
    again = shop.create(key="k-1")
    assert again.status_code == 200 and again.headers["idempotent-replay"] == "true"
    assert again.json() == first.json()
    assert shop.names() == ["plate", "plate_drw"]


def test_repeated_idempotency_key_with_another_body_is_a_conflict(shop) -> None:
    shop.finished(shop.create(key="k-1").json()["job_id"])
    shop.upload("other")
    error(shop.create(key="k-1", sheet="A2"), 409, "CONFLICT")
    error(shop.create(key="k-1", name="other"), 409, "CONFLICT")  # another part
    jobs = shop.client.get(f"{V1}/projects/{shop.project}/jobs").json()["items"]
    assert len(jobs) == 1
    assert shop.names() == ["other", "plate", "plate_drw"]


# ---- stale ---------------------------------------------------------------------------------
def test_a_drawing_is_stale_while_the_part_has_other_content(shop, tmp_path) -> None:
    from backend.app.database.base import utc_now
    from backend.app.repositories.revision_store import DbRevisionStore

    shop.drawing()
    runtime = shop.api.runtime
    store = DbRevisionStore(runtime.session_factory, runtime.workspace / "store", "x")
    first = store.get_manifest(shop.project, "plate").head_revision_id

    def state() -> tuple:
        sheet = shop.client.get(f"{shop.documents}/plate_drw/sheet").json()
        return sheet["stale"], sheet["stale_reason"], sheet["source"]["revision_id"]

    assert state() == (False, None, first)
    area = store.stage(shop.project, "plate")
    with open(area.working_path, "ab") as handle:
        handle.write(b"changed")
    changed = store.promote(area, actor="x", validation_report={"status": "pass", "checks": []})  # fmt: skip
    assert state() == (True, "source_changed", first)
    sheet = shop.client.get(f"{shop.documents}/plate_drw/sheet").json()
    assert sheet["source"]["current_revision_id"] == changed.revision_id
    # The same content again, under a new revision id, is not stale.
    store.rollback_to(shop.project, "plate", first, actor="x")
    assert state() == (False, None, first)
    with runtime.session_factory.begin() as session:
        part = session.query(CadDocument).filter_by(name="plate").one()
        part.deleted_at = utc_now()
    assert state() == (True, "source_missing", first)
    assert shop.client.get(f"{shop.documents}/plate_drw/sheet/preview.svg").status_code == 200  # fmt: skip


# ---- reading what is not a drawing, or was tampered with -----------------------------------
def test_a_part_has_no_sheet_and_no_preview(shop) -> None:
    for route in ("sheet", "sheet/preview.svg"):
        message = error(shop.client.get(f"{shop.documents}/plate/{route}"), 404, "NOT_FOUND")  # fmt: skip
        assert "not a drawing" in message
    shop.drawing()
    part = shop.client.get(f"{shop.documents}/plate").json()["head_revision_id"]
    for route in ("sheet", "sheet/preview.svg"):  # a revision of another document
        out = shop.client.get(f"{shop.documents}/plate_drw/{route}?revision={part}")
        error(out, 404, "NOT_FOUND")


def test_a_tampered_or_missing_preview_is_not_served(shop) -> None:
    shop.drawing()
    (stored,) = (shop.api.runtime.workspace / "artifacts").rglob("*.svg")
    url = f"{shop.documents}/plate_drw/sheet/preview.svg"
    good = stored.read_bytes()
    stored.write_bytes(good.replace(b"</svg>", b"<script/></svg>"))
    out = shop.client.get(url)
    error(out, 500, "INTERNAL_ERROR")
    assert b"<script" not in out.content
    stored.unlink()
    error(shop.client.get(url), 500, "INTERNAL_ERROR")
    stored.write_bytes(good)
    assert shop.client.get(url).status_code == 200


# ---- owner's points on D-051 ------------------------------------------------------------------
def test_rolling_back_a_drawing_copies_its_spec_and_link(shop) -> None:
    """Replaces the refusal test of part 4 (owner, 2026-12-23)."""
    first = shop.drawing()["result"]["revision_id"]
    url = f"{shop.documents}/plate_drw/revisions"
    second = _second_drawing_revision(shop)

    def sheet(revision: str = "") -> dict:
        query = f"?revision={revision}" if revision else ""
        return shop.client.get(f"{shop.documents}/plate_drw/sheet{query}").json()

    old = sheet(first)
    assert sheet()["revision"]["id"] == second
    out = shop.client.post(f"{url}/{first}/rollback", json={"confirm_name": "plate_drw"})  # fmt: skip
    assert out.status_code == 201, out.text
    new = sheet()
    third = out.json()["revision"]["revision_id"]
    assert new["revision"]["id"] == third and third not in (first, second)
    assert (new["revision"]["number"], new["revision"]["kind"]) == (3, "rollback")
    assert new["revision"]["sha256"] == old["revision"]["sha256"]
    own = ("revision", "is_head", "preview_url")
    assert {k: v for k, v in new.items() if k not in own} == {
        k: v for k, v in old.items() if k not in own
    }
    assert new["dimensions"] and new["source"]["document"] == "plate"
    pictures = [shop.client.get(s["preview_url"]) for s in (old, new)]
    assert [p.status_code for p in pictures] == [200, 200]
    assert pictures[0].content == pictures[1].content
    # Going back to the current revision is still refused, and creates nothing.
    out = shop.client.post(f"{url}/{third}/rollback", json={"confirm_name": "plate_drw"})  # fmt: skip
    error(out, 400, "INVALID_OPERATION")
    assert len(shop.client.get(url).json()["items"]) == 3


def _second_drawing_revision(shop) -> str:
    """Promote a second revision of the drawing through the store (the layout route is part 6)."""
    from backend.app.repositories.revision_store import DbRevisionStore, DrawingSave
    from engineering.drawing_engine.spec import DrawingSpec

    runtime = shop.api.runtime
    store = DbRevisionStore(runtime.session_factory, runtime.workspace / "store", "x")
    with runtime.session_factory() as session:
        from backend.app.database.models import DrawingSpecRow

        spec = DrawingSpec.model_validate(session.query(DrawingSpecRow).one().spec)
    area = store.stage(shop.project, "plate_drw")
    with open(area.working_path, "ab") as handle:
        handle.write(b"moved")
    report = {"status": "pass", "checks": []}
    return store.promote(area, actor="x", validation_report=report, drawing=DrawingSave(spec, 1.0)).revision_id  # fmt: skip


def test_an_agent_run_that_measured_no_solids_makes_an_unknown_document(api) -> None:
    """The mock measures nothing, so nothing is claimed (FreeCAD: tests/adapters/test_drawing_job_freecad.py)."""
    project = api.project()
    pending = api.to_approval(project)
    api.post_settled(project, pending["id"], "approve")
    for doc in api.client.get(f"{V1}/projects/{project}/documents").json()["items"]:
        assert doc["document_type"] == "unknown"


def test_stage_names_are_the_builds(shop) -> None:
    job = shop.drawing()
    nodes = [e["payload"]["node"] for e in shop.events(job["id"]) if e["type"] == "progress"]  # fmt: skip
    assert nodes == [*STAGES, "save"]
    assert deepcopy(body()) == body()


def test_the_options_say_when_the_inspection_was_cut_short(shop) -> None:
    """D-056: what was not measured stays unknown, and the person sees it."""
    cut = {"field": "visible_from", "measured": 16, "total": 20}
    hole = shop.part["body"]["holes"][0]
    shop.part["body"].update(holes=[hole] * 20, holes_truncated=cut)
    url = f"{shop.documents}/plate/drawing-options"
    part = shop.client.get(url).json()["part"]
    assert (part["hole_count"], part["holes_dimensioned_max"]) == (20, 16)
    assert part["holes_truncated"] == cut


# ---- D-058: view frames in the sheet, the source part in the document list ----------------------
def frame_box(sheet: dict, view: str, room: bool) -> tuple[float, float, float, float]:
    (x, y), frame = sheet["layout"][view], sheet["layout_frames"][view]
    (w, h), need = frame["size_mm"], frame["room_mm"]
    k = 1 if room else 0
    return (
        x - w / 2 - k * need["left"], y - h / 2 - k * need["bottom"],
        x + w / 2 + k * need["right"], y + h / 2 + k * need["top"],
    )  # fmt: skip


def test_the_sheet_has_the_frame_of_every_view(shop) -> None:
    shop.drawing(scale=0.5)
    sheet = shop.client.get(f"{shop.documents}/plate_drw/sheet").json()
    frames = sheet["layout_frames"]
    assert set(frames) == set(sheet["layout"])
    # By hand, 120 x 80 x 10 at 1:2; the detail is a circle of 2 x radius x its own ratio.
    assert frames["v_front"]["size_mm"] == [60, 5] and frames["v_top"]["size_mm"] == [
        60,
        40,
    ]
    assert frames["v_left"]["size_mm"] == [40, 5]
    detail = next(v for v in VIEWS if v["kind"] == "detail")
    across = 2 * detail["radius_mm"] * detail["scale"]
    assert frames[detail["id"]]["size_mm"] == pytest.approx([across, across])
    x0, y0, x1, y1 = sheet["layout_area"]
    assert 0 < x0 < x1 < 420 and 0 < y0 < y1 < 297
    # The rules a page can check itself: inside the area with the room, no two views on each other.
    for view in frames:
        a = frame_box(sheet, view, room=True)
        assert a[0] >= x0 - 1e-3 and a[1] >= y0 - 1e-3 and a[2] <= x1 + 1e-3 and a[3] <= y1 + 1e-3  # fmt: skip
        assert set(frames[view]["room_mm"]) == {"left", "bottom", "right", "top"}
        a = frame_box(sheet, view, room=False)
        for other in set(frames) - {view}:
            b = frame_box(sheet, other, room=False)
            assert a[0] >= b[2] or b[0] >= a[2] or a[1] >= b[3] or b[1] >= a[3]


def _change_report(shop, change) -> None:
    with shop.api.runtime.session_factory.begin() as session:
        doc = session.query(CadDocument).filter_by(name="plate_drw").one()
        row = session.get(CadRevision, doc.head_revision_id)
        report = deepcopy(row.validation_report)
        change(report["sheet"])
        row.validation_report = report


def test_frames_come_from_the_stored_report_also_when_the_drawing_is_stale(
    shop,
) -> None:
    from backend.app.database.base import utc_now

    shop.drawing()
    url = f"{shop.documents}/plate_drw/sheet"
    before, started = shop.client.get(url).json(), len(shop.made)
    # The part is now another size, and then it is gone: the drawing still shows what was drawn.
    shop.part["body"]["bounding_box_mm"] = {"min": [0, 0, 0], "max": [50, 50, 50], "size": [50, 50, 50]}  # fmt: skip
    with shop.api.runtime.session_factory.begin() as session:
        session.query(CadDocument).filter_by(name="plate").one().deleted_at = utc_now()
    after = shop.client.get(url).json()
    assert (before["stale"], after["stale"], after["stale_reason"]) == (False, True, "source_missing")  # fmt: skip
    assert after["layout_frames"] == before["layout_frames"] and after["layout_frames"]
    assert after["layout_area"] == before["layout_area"]
    assert len(shop.made) == started  # nothing was measured for it
    _change_report(shop, lambda s: s["layout_frames"]["v_top"].update(size_mm=[1, 2]))
    assert shop.client.get(url).json()["layout_frames"]["v_top"]["size_mm"] == [1, 2]


def test_a_drawing_saved_before_has_no_frames(shop) -> None:
    shop.drawing()
    _change_report(shop, lambda s: (s.pop("layout_frames"), s.pop("layout_area")))
    sheet = shop.client.get(f"{shop.documents}/plate_drw/sheet")
    assert sheet.status_code == 200
    assert sheet.json()["layout_frames"] is None and sheet.json()["layout_area"] is None
    assert sheet.json()["layout"]


def test_the_document_list_names_the_part_of_each_drawing(shop) -> None:
    shop.upload("bracket")
    shop.drawing()
    shop.drawing(drawing_name="second")
    items = shop.client.get(shop.documents).json()["items"]
    assert {d["name"]: d["source_document"] for d in items} == {
        "bracket": None, "plate": None, "plate_drw": "plate", "second": "plate",
    }  # fmt: skip
    for d in items:
        one = shop.client.get(f"{shop.documents}/{d['name']}").json()
        assert one["source_document"] == d["source_document"]


def test_the_document_list_never_shows_another_organization(shop) -> None:
    from backend.app.repositories.base import Scope
    from backend.app.repositories.runs import DrawingSpecRepository

    shop.drawing()
    bob = shop.api.sign_in("bob@example.test")  # owner of an organization of his own
    own = bob.post(f"{V1}/projects", json={"name": "bobs"}).json()["id"]
    theirs = f"{V1}/projects/{own}/documents"
    # The same names in both organizations.
    for name in ("plate", "plate_drw"):
        assert bob.post(f"{theirs}/{name}/import", content=fcstd_bytes(b"bob")).status_code == 201  # fmt: skip

    seen = {d["name"]: d for d in bob.get(theirs).json()["items"]}
    assert set(seen) == {"plate", "plate_drw"}
    assert [d["source_document"] for d in seen.values()] == [None, None]
    mine = {d["name"]: d for d in shop.client.get(shop.documents).json()["items"]}
    assert mine["plate_drw"]["source_document"] == "plate"
    assert not {d["id"] for d in seen.values()} & {d["id"] for d in mine.values()}
    message = error(bob.get(shop.documents), 404, "NOT_FOUND")
    assert "plate" not in message
    error(bob.get(f"{shop.documents}/plate_drw"), 404, "NOT_FOUND")
    error(shop.api.anonymous().get(shop.documents), 401, "AUTHENTICATION_REQUIRED")
    # Even with the revision id of the other organization, the query answers nothing.
    head = mine["plate_drw"]["head_revision_id"]
    with shop.api.runtime.session_factory() as session:
        for project, names in ((shop.project, {head: "plate"}), (own, {})):
            found = DrawingSpecRepository(session, Scope("x", project)).source_names([head])  # fmt: skip
            assert found == names
