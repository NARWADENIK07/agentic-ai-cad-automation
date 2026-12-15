"""F17: the preview route and the preview artifact record, with a stub adapter that writes a real GLB."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from typing import Any

from api_support import ANSWERS, FLAGSHIP, V1, Api, flagship_script

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from glb_support import load_runtime, read_glb  # noqa: E402

from cad_adapters.mock import MockAdapter  # noqa: E402
from common.results import ResultEnvelope  # noqa: E402


def plate_glb() -> bytes:
    run = load_runtime()
    p = {
        (i, j, k): (i * 120.0, j * 80.0, k * 10.0)
        for i in (0, 1)
        for j in (0, 1)
        for k in (0, 1)
    }
    quads = [
        ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)),
        ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)),
    ]
    tris = [t for a, b, c, d in quads for t in ((p[a], p[b], p[c]), (p[a], p[c], p[d]))]
    return run._glb_bytes(tris, [0, 0, 0], [120, 80, 10])


class PreviewMock(MockAdapter):
    """Mock that reports a preview mesh and writes a real GLB file for it (no CAD geometry exists)."""

    def __init__(self, root: Path) -> None:
        super().__init__(export_formats=["FCStd", "GLB"])
        self.root = root

    def get_capabilities(self):
        result = super().get_capabilities()
        result.data.features["preview_mesh"] = True
        return result

    def export_document(self, request) -> ResultEnvelope[dict[str, Any]]:
        if request.target_format == "GLB":
            path = self.root / f"{request.document.name}.glb"
            path.write_bytes(plate_glb())
            return ResultEnvelope.ok_result(
                {
                    "format": "GLB",
                    "file": path.as_posix(),
                    "triangle_count": 4,
                    "bounds_mm": {"min": [0, 0, 0], "max": [120, 80, 10]},
                }
            )
        return super().export_document(request)


def run_flagship(api: Api) -> tuple[str, str, dict[str, Any]]:
    project = api.project()
    api.provider.queue(*flagship_script())
    accepted = api.client.post(
        f"{V1}/projects/{project}/requests", json={"text": FLAGSHIP}
    )
    rid = accepted.json()["id"]
    api.settle(project, rid)
    api.post_settled(project, rid, "clarifications", {"answers": ANSWERS})
    done = api.post_settled(project, rid, "approve")
    assert done["job_status"] == "completed", done
    return project, rid, done


def test_preview_artifact_is_recorded_with_checksum_and_served(tmp_path):
    api = Api(tmp_path, adapter=PreviewMock(tmp_path))
    project, rid, done = run_flagship(api)
    previews = [a for a in done["artifacts"] if a["kind"] == "preview_mesh"]
    assert len(previews) == 1
    art = previews[0]
    assert (
        art["format"] == "GLB"
        and art["units"] == "mm"
        and art["up_axis"] == "Z"
        and art["triangle_count"] == 4
    )
    assert art["bounds_mm"]["max"] == [120, 80, 10] and art["preview_url"].endswith(
        f"/{art['id']}/preview"
    )

    response = api.client.get(art["preview_url"])
    assert (
        response.status_code == 200
        and response.headers["content-type"] == "model/gltf-binary"
    )
    assert (
        hashlib.sha256(response.content).hexdigest()
        == art["sha256"]
        == response.headers["x-preview-sha256"]
    )
    assert read_glb(response.content)["document"]["accessors"][0]["max"] == [
        120,
        80,
        10,
    ]
    assert done["report"]["inspection"][
        "features"
    ]  # the feature tree has its source in the report


def test_preview_of_an_unknown_artifact_and_of_another_project_is_not_found(tmp_path):
    api = Api(tmp_path, adapter=PreviewMock(tmp_path))
    project, rid, done = run_flagship(api)
    missing = api.client.get(
        f"{V1}/projects/{project}/requests/{rid}/artifacts/art_00000000000000000000000000000000/preview"
    )
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "NOT_FOUND"
    bad_project = api.client.get(
        done["artifacts"][0]["preview_url"].replace(project, "proj_" + "0" * 32)
    )
    assert bad_project.status_code == 404


def test_adapter_without_preview_says_so_and_the_route_is_not_found(tmp_path):
    api = Api(tmp_path)  # plain MockAdapter: simulated, no geometry
    project, rid, done = run_flagship(api)
    assert not [a for a in done["artifacts"] if a["kind"] == "preview_mesh"]
    assert any("No 3D preview" in line for line in done["report"]["limitations"])


def test_tampered_preview_fails_the_integrity_check(tmp_path):
    api = Api(tmp_path, adapter=PreviewMock(tmp_path))
    project, rid, done = run_flagship(api)
    art = next(a for a in done["artifacts"] if a["kind"] == "preview_mesh")
    stored = next(p for p in api.runtime.workspace.rglob("*.glb"))
    stored.write_bytes(stored.read_bytes() + b"x")
    response = api.client.get(art["preview_url"])
    assert (
        response.status_code == 500
        and response.json()["error"]["code"] == "INTERNAL_ERROR"
    )
