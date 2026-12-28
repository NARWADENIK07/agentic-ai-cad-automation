"""Onshape adapter behaviour against the SYNTHETIC server (see onshape_fake.py). No network."""

import base64
import hashlib
import hmac
import json
import logging

import httpx
import pytest
from onshape_fake import ACCESS, SECRET, FakeOnshape

from cad_adapters.base.models import (
    AdapterConfig,
    DocumentRef,
    ExportRequest,
    OperationRequest,
)
from cad_adapters.onshape import OnshapeAdapter, build_capabilities
from cad_adapters.onshape.client import (
    Credentials,
    OnshapeClient,
    credentials_from_environment,
    sign,
    signing_string,
)
from common.errors import ErrorCode

from conformance import BOX, SKETCH, mm


def adapter_for(
    fake: FakeOnshape, tmp_path, sleeps: list[float] | None = None
) -> OnshapeAdapter:
    sleeps = sleeps if sleeps is not None else []
    a = OnshapeAdapter(
        client_factory=lambda c, t: OnshapeClient(
            c, transport=fake.transport(), sleep=sleeps.append
        ),
        credentials=Credentials(ACCESS, SECRET),
        sleep=lambda s: None,
    )
    assert a.connect(AdapterConfig(workspace_root=str(tmp_path / "ws"))).ok
    return a


@pytest.fixture
def fake() -> FakeOnshape:
    return FakeOnshape()


def box(a: OnshapeAdapter, name: str = "b1"):
    return a.execute_operation(
        OperationRequest(operation="create_box", params=BOX, target_name=name)
    )


# ----------------------------------------------------------------- signing and client
def test_signature_matches_an_independent_computation():
    text = signing_string(
        "POST",
        "AbCdEfGhIjKlMnOpQrStUvWxY",
        "Tue, 15 Dec 2026 10:00:00 GMT",
        "application/json",
        "/api/v9/partstudios/d/1/w/2/e/3/features",
        "",
    )
    assert text == text.lower() and text.endswith("\n")
    expected = base64.b64encode(
        hmac.new(b"secret", text.encode(), hashlib.sha256).digest()
    ).decode()
    assert sign("secret", text) == expected


def test_missing_credentials_fail_without_naming_a_value(tmp_path, monkeypatch):
    monkeypatch.delenv("ONSHAPE_ACCESS_KEY", raising=False)
    monkeypatch.delenv("ONSHAPE_SECRET_KEY", raising=False)
    result = OnshapeAdapter().connect(AdapterConfig(workspace_root=str(tmp_path)))
    assert not result.ok and result.error.code == ErrorCode.SESSION_UNAVAILABLE
    assert "ONSHAPE_ACCESS_KEY" in result.error.message and not result.error.retryable


def test_credentials_repr_hides_keys():
    assert SECRET not in repr(Credentials(ACCESS, SECRET)) and ACCESS not in repr(
        Credentials(ACCESS, SECRET)
    )
    assert credentials_from_environment({"ONSHAPE_ACCESS_KEY": "a"}) is None


def test_rate_limit_retries_with_retry_after_then_succeeds(fake, tmp_path):
    sleeps: list[float] = []
    a = adapter_for(fake, tmp_path, sleeps)
    fake.rate_limit_next, fake.retry_after = 2, "3"
    assert box(a).ok
    assert sleeps == [3.0, 3.0]


def test_rate_limit_that_persists_is_retryable_rate_limited(fake, tmp_path):
    a = adapter_for(fake, tmp_path)
    fake.rate_limit_next, fake.retry_after = 99, "2"
    result = box(a)
    assert result.error.code == ErrorCode.RATE_LIMITED and result.error.retryable
    assert result.error.details["retry_after"] == 2.0
    assert a.get_capabilities().ok  # the adapter still works afterwards


@pytest.mark.parametrize(
    ("status", "code", "retryable"),
    [
        (401, ErrorCode.PERMISSION_DENIED, False),
        (403, ErrorCode.PERMISSION_DENIED, False),
        (402, ErrorCode.RATE_LIMITED, False),
        (503, ErrorCode.SESSION_UNAVAILABLE, True),
    ],
)
def test_http_statuses_map_to_c2_codes(fake, tmp_path, status, code, retryable):
    a = adapter_for(fake, tmp_path)
    fake.status_for_next = status
    result = box(a)
    assert result.error.code == code and result.error.retryable is retryable
    assert result.error.details.get("http_status") == status


def test_no_secret_in_logs_or_envelopes(fake, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    a = adapter_for(fake, tmp_path)
    fake.status_for_next = 401
    failed = box(a)
    ok = box(a, "b2")
    assert SECRET not in failed.model_dump_json() + ok.model_dump_json() + caplog.text
    assert SECRET not in (tmp_path / "ws" / "onshape_index.json").read_text()


def test_redirect_is_followed_with_a_new_signature():
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), request.headers["authorization"]))
        if "redirected" not in request.url.query.decode():
            return httpx.Response(
                307, headers={"Location": str(request.url) + "?redirected=1"}
            )
        return httpx.Response(200, json={"ok": True})

    client = OnshapeClient(
        Credentials(ACCESS, SECRET), transport=httpx.MockTransport(handler)
    )
    assert client.request("GET", "/api/v9/translations/abc") == {"ok": True}
    assert (
        len(seen) == 2 and seen[0][1] != seen[1][1]
    )  # the query is part of the signed text


# ----------------------------------------------------------------------- capabilities
def test_capability_report_is_honest_and_every_gap_has_a_reason():
    caps = build_capabilities()
    for op in (
        "add_hole",
        "create_fillet",
        "create_chamfer",
        "create_sphere",
        "modify_parameter",
        "create_assembly",
        "create_drawing",
    ):
        assert caps.operations[op] == "unsupported" and caps.reasons[op]
    assert caps.operations["add_pad"] == "native"
    assert "native" not in {
        caps.operations[o] for o in ("add_pocket", "create_sketch", "create_box")
    }
    assert caps.formats == {"export": ["STEP"], "import": []}
    assert caps.features["bounding_box"] is False


@pytest.mark.parametrize(
    "op",
    ["add_hole", "create_fillet", "create_chamfer", "create_sphere", "create_assembly"],
)
def test_unsupported_operations_are_rejected_and_no_request_is_sent(fake, tmp_path, op):
    a = adapter_for(fake, tmp_path)
    result = a.execute_operation(
        OperationRequest(operation=op, params={}, target_name="x")
    )
    assert result.error.code == ErrorCode.CAPABILITY_UNSUPPORTED
    assert fake.requests == []


@pytest.mark.parametrize(
    "geometry",
    [
        [
            {
                "type": "line",
                "start": {"x": mm(0), "y": mm(0)},
                "end": {"x": mm(5), "y": mm(0)},
            }
        ],
        [{**SKETCH["geometry"][0], "construction": True}],
        [
            {
                "type": "slot",
                "start": {"x": mm(0), "y": mm(0)},
                "end": {"x": mm(9), "y": mm(0)},
                "width": mm(4),
            }
        ],
    ],
)
def test_sketch_geometry_outside_the_mapping_is_refused_before_any_request(
    fake, tmp_path, geometry
):
    a = adapter_for(fake, tmp_path)
    result = a.execute_operation(
        OperationRequest(
            operation="create_sketch",
            params={**SKETCH, "geometry": geometry},
            target_name="s",
        )
    )
    assert result.error.code == ErrorCode.CAPABILITY_UNSUPPORTED and fake.requests == []


def test_extrude_options_without_documented_json_are_refused(fake, tmp_path):
    a = adapter_for(fake, tmp_path)
    assert a.execute_operation(
        OperationRequest(operation="create_sketch", params=SKETCH, target_name="s1")
    ).ok
    n = len(fake.requests)
    result = a.execute_operation(
        OperationRequest(
            operation="add_pad",
            params={
                "feature_id": "p",
                "sketch_id": "base_sketch",
                "length": mm(5),
                "reversed": True,
            },
            source=DocumentRef(name="s1"),
            target_name="s2",
        )
    )
    assert (
        result.error.code == ErrorCode.CAPABILITY_UNSUPPORTED
        and len(fake.requests) == n
    )


def test_a_sketch_on_a_face_and_a_length_up_to_a_face_are_refused(fake, tmp_path):
    """F38: the new options are refused, never left out silently."""
    a = adapter_for(fake, tmp_path)
    top = {"normal": "+Z", "at": "max"}
    result = a.execute_operation(
        OperationRequest(
            operation="create_sketch", params={**SKETCH, "on": top}, target_name="s"
        )
    )
    assert result.error.code == ErrorCode.CAPABILITY_UNSUPPORTED and fake.requests == []
    assert a.execute_operation(
        OperationRequest(operation="create_sketch", params=SKETCH, target_name="s1")
    ).ok
    n = len(fake.requests)
    result = a.execute_operation(
        OperationRequest(
            operation="add_pad",
            params={"feature_id": "p", "sketch_id": "base_sketch", "up_to": top},
            source=DocumentRef(name="s1"),
            target_name="s2",
        )
    )
    assert result.error.code == ErrorCode.CAPABILITY_UNSUPPORTED
    assert len(fake.requests) == n


# -------------------------------------------------------------------- modeling
def test_box_builds_a_sketch_and_a_blind_extrude_in_mm(fake, tmp_path):
    a = adapter_for(fake, tmp_path)
    assert box(a).ok
    doc = next(iter(fake.documents.values()))
    sketch, extrude = doc["features"]
    assert sketch["btType"] == "BTMSketch-151" and sketch["featureType"] == "newSketch"
    assert len(sketch["entities"]) == 4
    assert extrude["featureType"] == "extrude"
    params = {p["parameterId"]: p for p in extrude["parameters"]}
    assert params["depth"]["expression"] == "10 mm"
    assert (
        params["operationType"]["value"] == "NEW"
        and params["endBound"]["value"] == "BLIND"
    )
    assert params["entities"]["queries"][0]["featureId"] == sketch["featureId"]


def test_inspect_reports_volume_in_mm3_and_marks_the_bounding_box_unmeasured(
    fake, tmp_path
):
    a = adapter_for(fake, tmp_path)
    box(a)
    data = a.inspect_document(DocumentRef(name="b1")).data
    assert data["volume_mm3"] == pytest.approx(40 * 30 * 10, rel=1e-9)
    assert data["bbox_mm"] is None
    checks = {c["id"]: c["status"] for c in data["validation"]["checks"]}
    assert checks["onshape_bounding_box"] == "unmeasured"
    assert data["validation"]["status"] == "warn"  # unmeasured never counts as a pass


def test_pocket_removes_volume_and_never_touches_its_source(fake, tmp_path):
    a = adapter_for(fake, tmp_path)
    assert a.execute_operation(
        OperationRequest(operation="create_sketch", params=SKETCH, target_name="s1")
    ).ok
    pad = a.execute_operation(
        OperationRequest(
            operation="add_pad",
            params={
                "feature_id": "base_pad",
                "sketch_id": "base_sketch",
                "length": mm(10),
            },
            source=DocumentRef(name="s1"),
            target_name="s2",
        )
    )
    assert pad.ok
    docs_before = len(fake.documents)
    pocket = a.execute_operation(
        OperationRequest(
            operation="add_pocket",
            params={"feature_id": "cut", "sketch_id": "base_sketch", "length": mm(4)},
            source=DocumentRef(name="s2"),
            target_name="s3",
        )
    )
    assert pocket.ok and len(fake.documents) == docs_before + 1
    assert a.inspect_document(DocumentRef(name="s2")).data[
        "volume_mm3"
    ] == pytest.approx(40 * 30 * 10)
    assert a.inspect_document(DocumentRef(name="s3")).data[
        "volume_mm3"
    ] == pytest.approx(40 * 30 * 6)
    assert (
        len(next(d for d in fake.documents.values() if d["name"] == "s2")["features"])
        == 2
    )  # unchanged


def test_existing_target_is_a_conflict_and_sends_no_request(fake, tmp_path):
    a = adapter_for(fake, tmp_path)
    box(a)
    n = len(fake.requests)
    again = box(a)
    assert again.error.code == ErrorCode.CONFLICT and len(fake.requests) == n


def test_a_feature_that_does_not_regenerate_fails_and_leaves_no_document(
    fake, tmp_path
):
    a = adapter_for(fake, tmp_path)
    fake.fail_feature = "base_solid"
    result = box(a)
    assert (
        result.error.code == ErrorCode.EXECUTION_FAILED
        and result.error.details["feature"] == "base_solid"
    )
    assert fake.documents == {}  # discarded
    assert (
        a.inspect_document(DocumentRef(name="b1")).error.code
        == ErrorCode.DOCUMENT_NOT_FOUND
    )


def test_same_operation_id_is_idempotent_and_makes_one_document(fake, tmp_path):
    a = adapter_for(fake, tmp_path)
    request = OperationRequest(
        operation="create_box", params=BOX, operation_id="op_abc123", target_name="b1"
    )
    assert a.execute_operation(request).ok and a.execute_operation(request).ok
    assert len(fake.documents) == 1


# --------------------------------------------------------------------------- export
def test_step_export_polls_downloads_and_verifies_the_header(fake, tmp_path):
    a = adapter_for(fake, tmp_path)
    box(a)
    fake.translation_polls_before_done = 3
    result = a.export_document(
        ExportRequest(document=DocumentRef(name="b1"), target_format="STEP")
    )
    assert result.ok and result.data["format"] == "STEP"
    assert open(result.data["file"], "rb").read().startswith(b"ISO-10303-21")
    assert sum(1 for m, p in fake.requests if "/translations/" in p) == 4


def test_a_download_that_is_not_step_is_export_failed_and_leaves_no_file(
    fake, tmp_path
):
    a = adapter_for(fake, tmp_path)
    box(a)
    fake.step_bytes = b"<html>login</html>"
    result = a.export_document(
        ExportRequest(document=DocumentRef(name="b1"), target_format="STEP")
    )
    assert result.error.code == ErrorCode.EXPORT_FAILED
    assert not (tmp_path / "ws" / "exports" / "b1.step").exists()


def test_other_formats_are_export_unsupported_without_a_request(fake, tmp_path):
    a = adapter_for(fake, tmp_path)
    box(a)
    n = len(fake.requests)
    result = a.export_document(
        ExportRequest(document=DocumentRef(name="b1"), target_format="IGES")
    )
    assert result.error.code == ErrorCode.EXPORT_UNSUPPORTED and len(fake.requests) == n


def test_index_persists_across_adapters_and_holds_no_credentials(fake, tmp_path):
    a = adapter_for(fake, tmp_path)
    box(a)
    index = json.loads((tmp_path / "ws" / "onshape_index.json").read_text())
    assert set(index["b1"]) == {"did", "wid", "eid", "steps"}
    b = adapter_for(
        fake, tmp_path
    )  # a second adapter on the same workspace finds the document
    assert b.inspect_document(DocumentRef(name="b1")).ok
