"""F33 Step 4 part 6: ``PUT /{drawing}/layout`` and its security tests (mock adapter, temporary database)."""

from __future__ import annotations

import threading
import xml.etree.ElementTree as ET

import pytest
from api_support import V1
from drawing_support import NOTES, Shop

from backend.app.auth.permissions import Role
from backend.app.database.base import utc_now
from backend.app.database.models import AuditLog, CadDocument
from cad_adapters.mock import drawing as mock_drawing
from tests.unit.test_drawing_build import FIELDS, ungrouped

SVG = "{http://www.w3.org/2000/svg}"
EVIL = "<script>alert(1)</script>"
IMAGE = '"><image href="http://evil.test/x" onload="alert(2)"/>'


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


def sheet(shop, revision: str = "") -> dict:
    query = f"?revision={revision}" if revision else ""
    return shop.client.get(f"{shop.documents}/plate_drw/sheet{query}").json()


def moved(shop, by: float = -5.0) -> dict:
    """A patch that moves the isometric view of the current revision."""
    now = sheet(shop)
    x, y = now["layout"]["iso"]
    return {"base_revision_id": now["revision"]["id"], "positions": {"iso": [x + by, y]}}  # fmt: skip


def put(shop, patch: dict, client=None, name="plate_drw", key: str | None = None):
    return (client or shop.client).put(
        f"{shop.documents}/{name}/layout",
        json=patch,
        headers={"Idempotency-Key": key} if key else {},
    )


def apply(shop, patch: dict) -> dict:
    out = put(shop, patch)
    assert out.status_code == 202, out.text
    job = shop.finished(out.json()["job_id"])
    assert job["status"] == "completed", job
    return job


def revisions(shop) -> list[str]:
    items = shop.client.get(f"{shop.documents}/plate_drw/revisions").json()["items"]
    return [r["id"] for r in items]


def jobs(shop) -> int:
    return len(shop.client.get(f"{V1}/projects/{shop.project}/jobs").json()["items"])


def unchanged(shop, call) -> None:
    before = revisions(shop), jobs(shop)
    call()
    assert (revisions(shop), jobs(shop)) == before


# ---- what it does ----------------------------------------------------------------------------
def test_a_moved_view_is_a_new_revision_and_the_old_one_stays(shop) -> None:
    old = sheet(shop)
    old_svg = shop.client.get(old["preview_url"]).content
    patch = moved(shop)
    out = put(shop, patch)
    assert out.status_code == 202, out.text
    accepted = out.json()
    assert set(accepted) == {"job_id", "drawing_name", "base_revision_id", "spec_hash", "placed_again", "warnings"}  # fmt: skip
    assert accepted["placed_again"] == [] == accepted["warnings"]
    job = shop.finished(accepted["job_id"])
    assert (job["kind"], job["status"]) == ("drawing_build", "completed"), job
    new = sheet(shop)
    assert new["revision"]["id"] == job["result"]["revision_id"]
    assert (new["revision"]["number"], new["revision"]["parent_revision_id"]) == (2, old["revision"]["id"])  # fmt: skip
    assert new["layout"] == {**old["layout"], "iso": patch["positions"]["iso"]}
    assert new["scale"] == {"requested": 1.0, "drawn": "1:1"}
    assert new["source"] == old["source"] and new["dimensions"] == old["dimensions"]
    assert new["spec_hash"] == accepted["spec_hash"] != old["spec_hash"]
    assert new["validation"]["status"] == "pass"
    # The stored revision is as it was.
    again = sheet(shop, old["revision"]["id"])
    assert {k: v for k, v in again.items() if k != "is_head"} == {
        k: v for k, v in old.items() if k != "is_head"
    }
    assert shop.client.get(old["preview_url"]).content == old_svg
    assert shop.client.get(new["preview_url"]).content != old_svg
    with shop.api.runtime.session_factory() as session:
        kinds = [r.kind for r in session.query(AuditLog)]
    assert kinds.count("drawing.layout_applied") == 1
    assert kinds.count("drawing.created") == 1
    root = shop.api.runtime.workspace
    assert not list((root / "cad" / "sheets").iterdir())
    assert not list((root / "store").rglob("staging/*"))


def test_scale_views_title_and_notes_change_together(shop) -> None:
    base = sheet(shop)["revision"]["id"]
    apply(
        shop,
        {
            "base_revision_id": base,
            "scale": 0.5,
            "visible": {"sec_a": False},
            "title_block": {"revision": "B", "material": "S235JR"},
            "notes": ["One note."],
        },
    )
    now = sheet(shop)
    assert now["scale"]["drawn"] == "1:2"
    assert "sec_a" not in {v["id"] for v in now["views"]}
    assert now["title_block"] == {**FIELDS, "revision": "B", "material": "S235JR"}
    assert now["notes"] == ["One note."]
    # The hidden section comes back with the definition it had two revisions ago.
    apply(shop, {"base_revision_id": now["revision"]["id"], "notes": NOTES})
    apply(shop, {"base_revision_id": sheet(shop)["revision"]["id"], "visible": {"sec_a": True}})  # fmt: skip
    first = next(v for v in sheet(shop, base)["requested_views"] if v["id"] == "sec_a")
    assert first in sheet(shop)["requested_views"]


def test_an_edit_draws_the_part_revision_of_the_drawing_not_the_new_one(shop) -> None:
    from backend.app.repositories.revision_store import DbRevisionStore

    runtime = shop.api.runtime
    store = DbRevisionStore(runtime.session_factory, runtime.workspace / "store", "x")
    source = sheet(shop)["source"]["revision_id"]
    area = store.stage(shop.project, "plate")
    with open(area.working_path, "ab") as handle:
        handle.write(b"changed")
    store.promote(area, actor="x", validation_report={"status": "pass", "checks": []})
    apply(shop, moved(shop))
    now = sheet(shop)
    assert now["source"]["revision_id"] == source
    assert (now["stale"], now["stale_reason"]) == (True, "source_changed")
    with runtime.session_factory.begin() as session:
        session.query(CadDocument).filter_by(name="plate").one().deleted_at = utc_now()
    message = error(put(shop, moved(shop)), 404, "DOCUMENT_NOT_FOUND")
    assert "no longer exists" in message


def test_more_notes_move_only_views_the_app_placed(shop) -> None:
    """More notes take room at the top, where the app put a view."""
    old = sheet(shop)
    more = [f"Note {k}." for k in range(1, 9)]
    out = put(shop, {"base_revision_id": old["revision"]["id"], "notes": more})
    assert out.status_code == 202, out.text
    (top,) = out.json()["placed_again"]
    assert shop.finished(out.json()["job_id"])["status"] == "completed"
    new = sheet(shop)
    assert new["layout"][top][1] < old["layout"][top][1]
    assert {k: v for k, v in new["layout"].items() if k != top} == {
        k: v for k, v in old["layout"].items() if k != top
    }
    # The same view, placed by a person: refused with its name, not moved. Two edits later it still counts.
    apply(shop, {"base_revision_id": new["revision"]["id"], "notes": []})
    x, y = old["layout"][top]
    apply(shop, {"base_revision_id": sheet(shop)["revision"]["id"], "positions": {top: [x - 1, y]}})  # fmt: skip
    apply(shop, {"base_revision_id": sheet(shop)["revision"]["id"], "title_block": {"revision": "C"}})  # fmt: skip
    patch = {"base_revision_id": sheet(shop)["revision"]["id"], "notes": more}
    unchanged(shop, lambda: error(put(shop, patch), 422, "INVALID_PARAMETERS"))
    message = put(shop, patch).json()["error"]["message"]
    assert top == "sec_a"
    assert message.startswith("Section A is too close to the edge of the sheet")
    assert message.endswith("does not move what a person has placed: section A.")
    apply(shop, {**patch, "positions": {top: None}})  # unless the person lets go of it


def test_a_new_scale_keeps_hand_placed_views_or_names_them(shop) -> None:
    """Owner's change to D-054: they stay in place; when one does not fit, the edit is refused."""
    apply(shop, moved(shop))
    by_hand = sheet(shop)
    spot = by_hand["layout"]["iso"]
    apply(shop, {"base_revision_id": by_hand["revision"]["id"], "scale": 0.5})
    small = sheet(shop)
    assert small["scale"]["drawn"] == "1:2"
    assert small["layout"]["iso"] == spot
    assert small["layout"]["v_front"] != by_hand["layout"]["v_front"]  # the app's own

    # Near the edge it fits at 1:2, but not at 1:1. Two revisions later it still counts as placed by hand.
    edge = [spot[0] + 40, spot[1]]
    apply(shop, {"base_revision_id": small["revision"]["id"], "positions": {"iso": edge}})  # fmt: skip
    apply(shop, {"base_revision_id": sheet(shop)["revision"]["id"], "title_block": {"revision": "C"}})  # fmt: skip
    patch = {"base_revision_id": sheet(shop)["revision"]["id"], "scale": 1.0}

    def call():
        message = error(put(shop, patch), 422, "INVALID_PARAMETERS")
        assert message == (
            "The isometric view is too close to the edge of the sheet or to its title block or notes. Move it, or let "
            "the app place it. The app does not move what a person has placed: the isometric view."
        )

    unchanged(shop, call)
    apply(shop, {**patch, "positions": {"iso": None}})  # the person lets go of it
    assert sheet(shop)["scale"]["drawn"] == "1:1"


def test_the_refusal_names_the_view_that_blocks_the_line_up(shop) -> None:
    """D-054 (e): the front view has one place, above the top view. The isometric view has nothing to do with it."""
    patch = {
        "base_revision_id": sheet(shop)["revision"]["id"],
        "scale": 0.5,
        "positions": {"v_top": [200, 235], "iso": [60, 60]},
    }

    def call():
        message = error(put(shop, patch), 422, "INVALID_PARAMETERS")
        assert message == (
            "The front and left views must line up with the top view, and there is no room for them there. "
            "Move the top view, or let the app place it."
        )

    unchanged(shop, call)
    # A new drawing with a given position says the same; there the job is refused.
    out = shop.create(drawing_name="n2", scale=0.5, layout={"v_top": [200, 235]})
    job = shop.finished(out.json()["job_id"])
    assert job["status"] == "failed", job
    assert "must line up with the top view" in job["error"]["message"]
    assert "n2" not in shop.names()


# ---- what it refuses --------------------------------------------------------------------------
def test_a_stale_base_is_refused_in_the_request(shop) -> None:
    first = moved(shop)
    apply(shop, first)
    unchanged(shop, lambda: error(put(shop, {**first, "notes": ["x"]}), 409, "CONFLICT"))  # fmt: skip
    unknown = {**moved(shop), "base_revision_id": "rev_" + "0" * 32}
    unchanged(shop, lambda: error(put(shop, unknown), 404, "NOT_FOUND"))
    part = shop.client.get(f"{shop.documents}/plate").json()["head_revision_id"]
    unchanged(shop, lambda: error(put(shop, {**unknown, "base_revision_id": part}), 404, "NOT_FOUND"))  # fmt: skip


def test_a_base_that_got_stale_during_the_build_is_refused_when_saving(shop, monkeypatch) -> None:  # fmt: skip
    """Two edits of one base pass the request together; one is saved, the other saves nothing."""
    gate = threading.Barrier(2, timeout=20)
    real = mock_drawing.run

    def run(name, *args):
        if name == "export_drawing":
            gate.wait()
        return real(name, *args)

    monkeypatch.setattr(mock_drawing, "run", run)
    outs = [put(shop, moved(shop, by)) for by in (-5.0, -10.0)]
    done = [shop.finished(o.json()["job_id"]) for o in outs]
    assert sorted(j["status"] for j in done) == ["completed", "failed"], done
    (lost,) = [j for j in done if j["status"] == "failed"]
    assert lost["error"]["code"] in ("CONFLICT", "DOCUMENT_LOCKED")
    assert len(revisions(shop)) == 2
    root = shop.api.runtime.workspace
    assert len(list((root / "artifacts").rglob("*.svg"))) == 2  # one per revision
    assert not list((root / "store").rglob("staging/*"))
    monkeypatch.undo()
    apply(shop, moved(shop))  # the loser can load the new revision and go on


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"scale": 0.3}, "scale must be one of 10:1"),
        ({"scale": "auto"}, ""),
        ({"visible": {v: False for v in ("v_front", "v_top", "v_left", "iso", "sec_a", "det_b")}}, "At least one view"),
        ({"visible": {"v_top": False}}, "is hidden"),
        ({"visible": {"nothing": True}}, "never had"),
        ({"notes": ["x"] * 11}, ""),
        ({"notes": ["x" * 201]}, ""),
        ({"notes": ["line\nbreak"]}, "control character"),
        ({"positions": {"iso": [-50, 100]}}, "The isometric view is too close to the edge"),
        ({"positions": {"iso": [5000, 100]}}, "The isometric view is too close to the edge"),
        ({"positions": {"iso": [420, 150]}}, "The isometric view is too close to the edge"),
        ({"positions": {"../../x": [1, 1]}}, ""),
        ({"title_block": {"logo": "/etc/passwd"}}, "no field 'logo'"),
        ({"title_block": {"title": ""}}, "title block needs title"),
        ({"template": "/etc/passwd"}, ""),
        ({"source_revision_id": "rev_x"}, ""),
        ({}, "as it is"),
    ],
)  # fmt: skip
def test_a_bad_change_is_refused_before_a_job_exists(shop, change, words) -> None:
    patch = {"base_revision_id": sheet(shop)["revision"]["id"], **change}

    def call():
        assert words in error(put(shop, patch), 422, "INVALID_PARAMETERS")

    unchanged(shop, call)


def test_overlapping_views_are_refused_with_their_names(shop) -> None:
    now = sheet(shop)
    patch = {"base_revision_id": now["revision"]["id"], "positions": {"iso": now["layout"]["v_top"]}}  # fmt: skip

    def call():
        message = error(put(shop, patch), 422, "INVALID_PARAMETERS")
        assert message == (
            "The isometric and top views overlap. Move one of them, or let the app place it."
        )

    unchanged(shop, call)


def test_a_view_on_the_wrong_side_fails_the_checks_and_saves_nothing(shop) -> None:
    """It fits on the sheet, but first angle puts the top view below the front view."""
    base = sheet(shop)["revision"]["id"]
    keep = {v: False for v in ("v_left", "iso", "sec_a", "det_b")}
    job = put(
        shop,
        {
            "base_revision_id": base,
            "scale": 0.5,
            "visible": keep,
            "positions": {"v_front": [200, 60], "v_top": [200, 180]},
        },
    )
    assert job.status_code == 202, job.text
    done = shop.finished(job.json()["job_id"])
    assert done["status"] == "failed", done
    assert done["error"]["code"] == "GEOMETRY_VALIDATION_FAILED"
    message = done["error"]["message"]
    assert "states FIRST ANGLE PROJECTION" in message and "'v_top' is above" in message
    assert "place 'v_top' below the front view" in message
    assert revisions(shop) == [base]
    assert len(list((shop.api.runtime.workspace / "artifacts").rglob("*.svg"))) == 1


# ---- security ----------------------------------------------------------------------------------
@pytest.mark.parametrize("role", [r.value for r in Role])
def test_every_role(shop, role) -> None:
    client = shop.api.add_member(shop.project, f"{role}@example.test", role)
    if role in ("viewer", "reviewer"):
        unchanged(shop, lambda: error(put(shop, moved(shop), client), 403, "PERMISSION_DENIED"))  # fmt: skip
    else:
        out = put(shop, moved(shop), client)
        assert out.status_code == 202, out.text
        assert shop.finished(out.json()["job_id"])["status"] == "completed"
        assert len(revisions(shop)) == 2


def test_no_token_and_another_organization(shop) -> None:
    patch = moved(shop)
    created = len(shop.made)

    def call():
        error(put(shop, patch, shop.api.anonymous()), 401, "AUTHENTICATION_REQUIRED")
        bob = shop.api.sign_in("bob@example.test")
        message = error(put(shop, patch, bob), 404, "NOT_FOUND")
        assert "plate" not in message
        own = bob.post(f"{V1}/projects", json={"name": "bobs"}).json()["id"]
        url = f"{shop.documents}/plate_drw/layout".replace(shop.project, own)
        error(bob.put(url, json=patch), 404, "DOCUMENT_NOT_FOUND")

    unchanged(shop, call)
    assert len(shop.made) == created  # no CAD adapter was started


def test_only_a_drawing_has_a_layout(shop) -> None:
    part = shop.client.get(f"{shop.documents}/plate").json()["head_revision_id"]
    out = put(shop, {"base_revision_id": part, "notes": ["x"]}, name="plate")
    assert "not a drawing" in error(out, 404, "NOT_FOUND")
    out = put(shop, {"base_revision_id": part, "notes": ["x"]}, name="nothing")
    error(out, 404, "DOCUMENT_NOT_FOUND")


def test_a_repeated_idempotency_key(shop) -> None:
    patch = moved(shop)
    first = put(shop, patch, key="k-1")
    shop.finished(first.json()["job_id"])
    again = put(shop, patch, key="k-1")  # the base is stale by now; the answer is the first one  # fmt: skip
    assert again.status_code == 200 and again.headers["idempotent-replay"] == "true"
    assert again.json() == first.json()
    message = error(put(shop, {**patch, "notes": ["other"]}, key="k-1"), 409, "CONFLICT")  # fmt: skip
    assert "Idempotency-Key" in message
    error(put(shop, patch, name="plate", key="k-1"), 409, "CONFLICT")
    assert len(revisions(shop)) == 2 and jobs(shop) == 2


def test_markup_in_a_changed_title_and_note_is_text(shop) -> None:
    base = sheet(shop)["revision"]["id"]
    apply(shop, {"base_revision_id": base, "title_block": {"title": EVIL, "legal_owner": IMAGE}, "notes": [EVIL, IMAGE]})  # fmt: skip
    preview = shop.client.get(f"{shop.documents}/plate_drw/sheet/preview.svg")
    assert preview.headers["content-security-policy"].startswith("default-src 'none'")
    root = ET.fromstring(preview.content)
    tags = {e.tag.removeprefix(SVG) for e in root.iter()}
    assert not tags & {"script", "image", "a", "foreignObject", "style", "use"}
    for element in root.iter():
        assert not [k for k in element.attrib if k.lower().startswith("on") or "href" in k]  # fmt: skip
    shown = [t.text or "" for t in root.iter(f"{SVG}text")]
    for typed in (EVIL, IMAGE):
        assert sum(typed in line for line in shown) == 2, typed  # title block and note


def test_a_change_of_an_older_drawing_groups_its_callouts_and_says_so(
    shop, monkeypatch
) -> None:
    """D-056 point 8: the one exception to "what the change does not name stays as drawn"."""
    with monkeypatch.context() as before:
        ungrouped(before)
        shop.drawing(drawing_name="old_drw")
    url = f"{shop.documents}/old_drw"

    def read(revision: str = "") -> dict:
        query = f"?revision={revision}" if revision else ""
        return shop.client.get(f"{url}/sheet{query}").json()

    old = read()
    assert len(old["dimensions"]) == 16
    assert not any("hole_indexes" in d for d in old["dimensions"])
    old_svg = shop.client.get(old["preview_url"]).content
    # Exports of the old revision are made and checked against the plan it was drawn with.
    for fmt in ("SVG", "PDF", "DXF"):
        out = shop.client.post(f"{url}/export", json={"format": fmt})
        assert out.status_code == 200, out.text
        assert out.json()["validation"]["status"] == "pass"

    def edit() -> dict:
        now = read()
        x, y = now["layout"]["iso"]
        patch = {"base_revision_id": now["revision"]["id"], "positions": {"iso": [x - 5, y]}}  # fmt: skip
        out = put(shop, patch, name="old_drw")
        assert out.status_code == 202, out.text
        assert shop.finished(out.json()["job_id"])["status"] == "completed"
        return out.json()

    (warning,) = edit()["warnings"]
    assert warning["code"] == "DIMENSIONS_REGROUPED" and "4× Ø8" in warning["message"]
    new = read()
    assert "4× Ø8" in [d["text"] for d in new["dimensions"]]
    assert len(new["dimensions"]) == 9
    assert edit()["warnings"] == []  # once only

    # The first revision is untouched, and a rollback brings the ungrouped drawing back.
    first = old["revision"]["id"]
    assert shop.client.get(read(first)["preview_url"]).content == old_svg
    out = shop.client.post(f"{url}/revisions/{first}/rollback", json={"confirm_name": "old_drw"})  # fmt: skip
    assert out.status_code in (200, 201), out.text
    assert len(read()["dimensions"]) == 16


# ---- D-059: the hole limit a drawing was made with ----------------------------------------------
def test_a_layout_edit_keeps_the_limit_of_an_old_drawing(tmp_path, monkeypatch) -> None:
    """20 holes, drawn when the limit was 16 and no limit was stored. A new drawing of the part gets 32."""
    from sqlalchemy import select

    from backend.app.database.models import DrawingSpecRow
    from backend.app.services import drawing_sheets
    from tests.unit.test_drawing_hole_limit import grid

    shop = Shop(tmp_path)
    try:
        shop.part = grid(5, 4)
        with monkeypatch.context() as before:
            before.setattr(drawing_sheets, "MAX_HOLES_DIMENSIONED", 16)
            before.setattr(drawing_sheets, "LAYOUT_RULES", 1)
            shop.drawing(notes=[])
        with shop.api.runtime.session_factory() as session:
            (row,) = session.scalars(select(DrawingSpecRow))
            spec = {k: v for k, v in row.spec.items() if k not in ("hole_limit", "layout_rules")}  # fmt: skip
            assert len(spec) == len(row.spec) - 2
            row.spec = spec  # as it was stored before D-059 and D-060
            session.commit()

        def omitted(name: str) -> list[str]:
            out = shop.client.get(f"{shop.documents}/{name}/sheet").json()
            return [w["message"] for w in out["warnings"] if w["code"] == "DRAWING_OMITS_HOLES"]  # fmt: skip

        first = sheet(shop)
        assert "at most 16 holes" in omitted("plate_drw")[0]
        apply(shop, moved(shop))
        second = sheet(shop)
        assert second["revision"]["id"] != first["revision"]["id"]
        assert second["dimensions"] == first["dimensions"]
        assert second["skipped"] == first["skipped"]
        assert "at most 16 holes" in omitted("plate_drw")[0]

        shop.drawing(drawing_name="new_drw", notes=[])
        assert omitted("new_drw") == []
        new = shop.client.get(f"{shop.documents}/new_drw/sheet").json()
        assert "20× Ø8" in [d["text"] for d in new["dimensions"]]
        with shop.api.runtime.session_factory() as session:
            specs = [r.spec for r in session.scalars(select(DrawingSpecRow))]
        limits = [s.get("hole_limit") for s in specs]
        rules = [s.get("layout_rules") for s in specs]
        assert sorted(map(str, rules)) == ["1", "3", "None"]
        assert sorted(map(str, limits)) == [
            "16",
            "32",
            "None",
        ]  # the edit, the new one, the old one
    finally:
        shop.api.runtime.close()


def test_a_request_cannot_choose_the_limit_or_the_layout_rules(shop) -> None:
    for extra in ({"hole_limit": 500}, {"layout_rules": 1}):
        out = shop.create(drawing_name="x", **extra)
        assert out.status_code == 422, out.text
