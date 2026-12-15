import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.api import create_app
from backend.app.core.runtime import ApiRuntime
from backend.app.database import make_engine, make_session_factory
from cad_adapters.base import AdapterRegistry

# F14: the legacy routes are served in single-user local mode only, to loopback clients (no token).
# The runtime never touches its database for these routes, so an in-memory one is enough.
_runtime = ApiRuntime(session_factory=make_session_factory(make_engine("sqlite://")),
                      workspace=Path(tempfile.mkdtemp(prefix="legacy_api_")), adapters=AdapterRegistry(), auth_mode="local")
app = create_app(_runtime)
client = TestClient(app, client=("127.0.0.1", 50000))


def test_health_endpoint():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "agentic-ai-cad-automation",
    }


def test_operations_endpoint():
    response = client.get("/operations")

    assert response.status_code == 200

    data = response.json()

    assert "operations" in data
    assert "create_box" in data["operations"]
    assert "create_cylinder" in data["operations"]


def test_document_actions_endpoint():
    response = client.get("/document-actions")

    assert response.status_code == 200

    data = response.json()

    assert "document_actions" in data
    assert "inspect_document" in data["document_actions"]
    assert "append_pad" in data["document_actions"]
    assert "append_pocket" in data["document_actions"]

def test_list_documents_success(monkeypatch):
    from backend.app import api

    expected_documents = [
        {
            "name": "box",
            "filename": "box.FCStd",
            "format": "FCSTD",
            "size_bytes": 1024,
            "modified_at": "2026-12-13T10:00:00+05:30",
        },
        {
            "name": "box",
            "filename": "box.STEP",
            "format": "STEP",
            "size_bytes": 2048,
            "modified_at": "2026-12-13T10:00:00+05:30",
        },
    ]

    def fake_list_documents():
        return expected_documents

    monkeypatch.setattr(
        api.cad_service,
        "list_documents",
        fake_list_documents,
    )

    response = client.get("/documents")

    assert response.status_code == 200

    assert response.json() == {
        "success": True,
        "count": 2,
        "documents": expected_documents,
    }


def test_list_documents_empty(monkeypatch):
    from backend.app import api

    monkeypatch.setattr(
        api.cad_service,
        "list_documents",
        lambda: [],
    )

    response = client.get("/documents")

    assert response.status_code == 200

    assert response.json() == {
        "success": True,
        "count": 0,
        "documents": [],
    }


def test_list_documents_handles_service_failure(monkeypatch):
    from backend.app import api
    from cad_engine.service.cad_service import CADServiceError

    def failing_list_documents():
        raise CADServiceError("Filesystem error")

    monkeypatch.setattr(
        api.cad_service,
        "list_documents",
        failing_list_documents,
    )

    response = client.get("/documents")

    assert response.status_code == 500

    assert response.json()["detail"] == (
        "Failed to list CAD documents. Check the backend error logs."
    )



def test_create_model_success(monkeypatch):
    from backend.app import api

    captured = {}

    def fake_create_model(payload, executor=None, output_name=None):
        captured["operation"] = payload.operation
        captured["length"] = payload.parameters.length
        captured["output_name"] = output_name

        return {
            "success": True,
            "operation": payload.operation,
            "output_file": "test_box.FCStd",
        }

    monkeypatch.setattr(
        api.cad_service,
        "create_model",
        fake_create_model,
    )

    response = client.post(
        "/models?output_name=test_box.FCStd",
        json={
            "operation": "create_box",
            "parameters": {
                "length": 100,
                "width": 60,
                "height": 20,
            },
        },
    )

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert captured["operation"] == "create_box"
    assert captured["length"] == 100
    assert captured["output_name"] == "test_box.FCStd"


def test_create_model_rejects_invalid_dimensions():
    response = client.post(
        "/models",
        json={
            "operation": "create_box",
            "parameters": {
                "length": 100,
                "width": 0,
                "height": 20,
            },
        },
    )

    assert response.status_code == 422


def test_create_model_rejects_unknown_operation():
    response = client.post(
        "/models",
        json={
            "operation": "create_unknown",
            "parameters": {},
        },
    )

    assert response.status_code == 422


def test_create_model_handles_service_failure(monkeypatch):
    from backend.app import api
    from cad_engine.service.cad_service import CADServiceError

    def fake_create_model(*args, **kwargs):
        raise CADServiceError("FreeCAD execution failed")

    monkeypatch.setattr(
        api.cad_service,
        "create_model",
        fake_create_model,
    )

    response = client.post(
        "/models",
        json={
            "operation": "create_box",
            "parameters": {
                "length": 100,
                "width": 60,
                "height": 20,
            },
        },
    )

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "CAD model creation failed. Check the backend error logs."
    )



def test_inspect_document_success(monkeypatch, tmp_path):
    from backend.app import api

    document_path = tmp_path / "test_model.FCStd"
    document_path.touch()

    expected_result = {
        "success": True,
        "operation": "inspect_document",
        "document": {
            "name": "test_model",
            "label": "Test Model",
            "file_path": str(document_path),
            "object_count": 3,
            "body_count": 1,
            "objects": [],
            "bodies": [],
        },
        "execution_duration_seconds": 0.25,
    }

    captured = {}

    def fake_inspect_document(document_path):
        captured["document_path"] = document_path
        return expected_result

    monkeypatch.setattr(
        api.cad_service,
        "inspect_document",
        fake_inspect_document,
    )

    response = client.get(
        "/documents/inspect",
        params={"document_path": str(document_path)},
    )

    assert response.status_code == 200
    assert response.json() == expected_result
    assert captured["document_path"] == str(document_path)


def test_inspect_document_missing_file(monkeypatch):
    from backend.app import api
    from cad_engine.service.cad_service import CADServiceError

    def fake_inspect_document(document_path):
        cause = FileNotFoundError("Document not found")
        raise CADServiceError("Inspection failed") from cause

    monkeypatch.setattr(
        api.cad_service,
        "inspect_document",
        fake_inspect_document,
    )

    response = client.get(
        "/documents/inspect",
        params={"document_path": "/missing/model.FCStd"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "FreeCAD document not found."


def test_inspect_document_invalid_extension(monkeypatch):
    from backend.app import api
    from cad_engine.service.cad_service import CADServiceError

    def fake_inspect_document(document_path):
        cause = ValueError("Only .FCStd documents are supported.")
        raise CADServiceError("Inspection failed") from cause

    monkeypatch.setattr(
        api.cad_service,
        "inspect_document",
        fake_inspect_document,
    )

    response = client.get(
        "/documents/inspect",
        params={"document_path": "/tmp/model.step"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Only .FCStd documents are supported."
    )


def test_inspect_document_handles_service_failure(monkeypatch):
    from backend.app import api
    from cad_engine.service.cad_service import CADServiceError

    def fake_inspect_document(document_path):
        raise CADServiceError("Unexpected FreeCAD failure")

    monkeypatch.setattr(
        api.cad_service,
        "inspect_document",
        fake_inspect_document,
    )

    response = client.get(
        "/documents/inspect",
        params={"document_path": "/tmp/model.FCStd"},
    )

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Document inspection failed. Check the backend error logs."
    )



def test_append_pad_success(monkeypatch, tmp_path):
    from backend.app import api

    document_path = tmp_path / "test_model.FCStd"
    document_path.touch()

    captured = {}

    expected_result = {
        "success": True,
        "operation": "append_pad",
        "document_path": str(document_path),
    }

    def fake_append_pad(document_path, operation):
        captured["document_path"] = document_path
        captured["operation"] = operation
        return expected_result

    monkeypatch.setattr(
        api.cad_service,
        "append_pad",
        fake_append_pad,
    )

    response = client.post(
        "/documents/pad",
        params={"document_path": str(document_path)},
        json={
            "operation": "append_pad",
            "parameters": {
                "name": "RectangularPad",
                "plane": "XY",
                "geometries": [
                    {
                        "type": "rectangle",
                        "x": 0.0,
                        "y": 0.0,
                        "width": 40.0,
                        "height": 30.0,
                    }
                ],
                "constraints": [],
                "length": 20.0,
                "reversed": False,
            },
        },
    )

    assert response.status_code == 200
    assert response.json() == expected_result

    assert captured["document_path"] == str(document_path)
    assert captured["operation"].operation == "append_pad"
    assert captured["operation"].parameters.length == 20.0


def test_append_pad_rejects_invalid_parameters():
    response = client.post(
        "/documents/pad",
        params={"document_path": "/tmp/model.FCStd"},
        json={
            "operation": "append_pad",
            "parameters": {
                "geometries": [
                    {
                        "type": "rectangle",
                        "x": 0.0,
                        "y": 0.0,
                        "width": 40.0,
                        "height": 30.0,
                    }
                ],
                "length": 0.0,
            },
        },
    )

    assert response.status_code == 422


def test_append_pad_missing_document(monkeypatch):
    from backend.app import api
    from cad_engine.service.cad_service import CADServiceError

    def fake_append_pad(*args, **kwargs):
        cause = FileNotFoundError("Document not found")
        raise CADServiceError("Pad failed") from cause

    monkeypatch.setattr(
        api.cad_service,
        "append_pad",
        fake_append_pad,
    )

    response = client.post(
        "/documents/pad",
        params={"document_path": "/missing/model.FCStd"},
        json={
            "operation": "append_pad",
            "parameters": {
                "geometries": [
                    {
                        "type": "rectangle",
                        "x": 0.0,
                        "y": 0.0,
                        "width": 40.0,
                        "height": 30.0,
                    }
                ],
                "length": 20.0,
            },
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "FreeCAD document not found."


def test_append_pad_handles_invalid_document(monkeypatch):
    from backend.app import api
    from cad_engine.service.cad_service import CADServiceError

    def fake_append_pad(*args, **kwargs):
        cause = ValueError("Only .FCStd documents are supported.")
        raise CADServiceError("Pad failed") from cause

    monkeypatch.setattr(
        api.cad_service,
        "append_pad",
        fake_append_pad,
    )

    response = client.post(
        "/documents/pad",
        params={"document_path": "/tmp/model.step"},
        json={
            "operation": "append_pad",
            "parameters": {
                "geometries": [
                    {
                        "type": "rectangle",
                        "x": 0.0,
                        "y": 0.0,
                        "width": 40.0,
                        "height": 30.0,
                    }
                ],
                "length": 20.0,
            },
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Only .FCStd documents are supported."
    )


def test_append_pad_handles_service_failure(monkeypatch):
    from backend.app import api
    from cad_engine.service.cad_service import CADServiceError

    def fake_append_pad(*args, **kwargs):
        raise CADServiceError("Unexpected FreeCAD failure")

    monkeypatch.setattr(
        api.cad_service,
        "append_pad",
        fake_append_pad,
    )

    response = client.post(
        "/documents/pad",
        params={"document_path": "/tmp/model.FCStd"},
        json={
            "operation": "append_pad",
            "parameters": {
                "geometries": [
                    {
                        "type": "rectangle",
                        "x": 0.0,
                        "y": 0.0,
                        "width": 40.0,
                        "height": 30.0,
                    }
                ],
                "length": 20.0,
            },
        },
    )

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Pad operation failed. Check the backend error logs."
    )


def test_append_pocket_success(monkeypatch, tmp_path):
    from backend.app import api

    document_path = tmp_path / "test_model.FCStd"
    document_path.touch()

    captured = {}

    expected_result = {
        "success": True,
        "operation": "append_pocket",
        "document_path": str(document_path),
    }

    def fake_append_pocket(document_path, operation):
        captured["document_path"] = document_path
        captured["operation"] = operation
        return expected_result

    monkeypatch.setattr(
        api.cad_service,
        "append_pocket",
        fake_append_pocket,
    )

    response = client.post(
        "/documents/pocket",
        params={"document_path": str(document_path)},
        json={
            "operation": "create_pocket",
            "parameters": {
                "name": "AppendedPocket",
                "base_width": 100.0,
                "base_height": 60.0,
                "base_pad_length": 20.0,
                "pocket_x": 35.0,
                "pocket_y": 20.0,
                "pocket_width": 30.0,
                "pocket_height": 20.0,
                "pocket_depth": 10.0,
            },
        },
    )

    assert response.status_code == 200
    assert response.json() == expected_result
    assert captured["document_path"] == str(document_path)
    assert captured["operation"].operation == "create_pocket"
    assert captured["operation"].parameters.pocket_depth == 10.0


def test_append_pocket_rejects_invalid_parameters():
    response = client.post(
        "/documents/pocket",
        params={"document_path": "/tmp/model.FCStd"},
        json={
            "operation": "create_pocket",
            "parameters": {
                "base_width": 100.0,
                "base_height": 60.0,
                "base_pad_length": 20.0,
                "pocket_x": 35.0,
                "pocket_y": 20.0,
                "pocket_width": 30.0,
                "pocket_height": 20.0,
                "pocket_depth": 0.0,
            },
        },
    )

    assert response.status_code == 422


def test_append_pocket_missing_document(monkeypatch):
    from backend.app import api
    from cad_engine.service.cad_service import CADServiceError

    def fake_append_pocket(*args, **kwargs):
        cause = FileNotFoundError("Document not found")
        raise CADServiceError("Pocket failed") from cause

    monkeypatch.setattr(
        api.cad_service,
        "append_pocket",
        fake_append_pocket,
    )

    response = client.post(
        "/documents/pocket",
        params={"document_path": "/missing/model.FCStd"},
        json={
            "operation": "create_pocket",
            "parameters": {
                "base_width": 100.0,
                "base_height": 60.0,
                "base_pad_length": 20.0,
                "pocket_x": 35.0,
                "pocket_y": 20.0,
                "pocket_width": 30.0,
                "pocket_height": 20.0,
                "pocket_depth": 10.0,
            },
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "FreeCAD document not found."


def test_append_pocket_handles_invalid_document(monkeypatch):
    from backend.app import api
    from cad_engine.service.cad_service import CADServiceError

    def fake_append_pocket(*args, **kwargs):
        cause = ValueError("Only .FCStd documents are supported.")
        raise CADServiceError("Pocket failed") from cause

    monkeypatch.setattr(
        api.cad_service,
        "append_pocket",
        fake_append_pocket,
    )

    response = client.post(
        "/documents/pocket",
        params={"document_path": "/tmp/model.step"},
        json={
            "operation": "create_pocket",
            "parameters": {
                "base_width": 100.0,
                "base_height": 60.0,
                "base_pad_length": 20.0,
                "pocket_x": 35.0,
                "pocket_y": 20.0,
                "pocket_width": 30.0,
                "pocket_height": 20.0,
                "pocket_depth": 10.0,
            },
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Only .FCStd documents are supported."
    )


def test_append_pocket_handles_service_failure(monkeypatch):
    from backend.app import api
    from cad_engine.service.cad_service import CADServiceError

    def fake_append_pocket(*args, **kwargs):
        raise CADServiceError("Unexpected FreeCAD failure")

    monkeypatch.setattr(
        api.cad_service,
        "append_pocket",
        fake_append_pocket,
    )

    response = client.post(
        "/documents/pocket",
        params={"document_path": "/tmp/model.FCStd"},
        json={
            "operation": "create_pocket",
            "parameters": {
                "base_width": 100.0,
                "base_height": 60.0,
                "base_pad_length": 20.0,
                "pocket_x": 35.0,
                "pocket_y": 20.0,
                "pocket_width": 30.0,
                "pocket_height": 20.0,
                "pocket_depth": 10.0,
            },
        },
    )

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Pocket operation failed. Check the backend error logs."
    )
