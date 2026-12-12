from fastapi.testclient import TestClient

from backend.app.api import app


client = TestClient(app)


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
