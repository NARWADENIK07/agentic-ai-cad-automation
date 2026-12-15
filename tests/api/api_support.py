"""Helpers for the F12 API tests: a runtime on a temp SQLite database with the MockAdapter and a scripted model."""

from __future__ import annotations

import io
import time
import zipfile
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from backend.app.api import create_app
from backend.app.core.runtime import ApiRuntime, ensure_local_actor
from backend.app.database import make_engine, make_session_factory
from backend.app.database.migrate import upgrade
from cad_adapters.base import AdapterRegistry
from cad_adapters.mock import MockAdapter
from llm_gateway import FakeProvider, LLMGateway

FLAGSHIP = "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes, equally spaced from the edges."
ANSWERS = {"hole_edge_offset": "10 mm", "hole_reference": "corner"}
V1 = "/api/v1"


def _field(field: str, value: Any, unit: str | None, span: str) -> dict[str, Any]:
    return {"field": field, "value": value, "unit": unit, "source_span": span}


def flagship_script() -> list[dict[str, Any]]:
    """What a model would answer for ``FLAGSHIP`` (two calls)."""
    return [
        {"intent": "create_mounting_plate", "confidence": 0.9, "reason": "test"},
        {"fields": [
            _field("plate_length", 120, "mm", "120 × 80 × 10 mm"), _field("plate_width", 80, "mm", "80 × 10 mm"),
            _field("plate_thickness", 10, "mm", "10 mm"), _field("hole_count", 4, None, "four"),
            _field("hole_diameter", 8, "mm", "8 mm holes"),
        ]},
    ]


def fcstd_bytes(extra: bytes = b"") -> bytes:
    """A minimal zip that passes the ``.FCStd`` content check (not a real model)."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("Document.xml", "<Document/>" + extra.decode())
    return buffer.getvalue()


class Api:
    def __init__(self, tmp_path: Path, max_upload_bytes: int = 64 * 1024, adapter: Any = None, **runtime: Any) -> None:
        url = f"sqlite:///{(tmp_path / 'api.sqlite3').as_posix()}"
        upgrade(url)
        factory = make_session_factory(make_engine(url))
        ensure_local_actor(factory)
        self.provider = FakeProvider([])
        self.adapter = adapter or MockAdapter()
        registry = AdapterRegistry()
        registry.register_instance(self.adapter)
        self.runtime = ApiRuntime(
            session_factory=factory, workspace=tmp_path / "ws", adapters=registry,
            gateway_factory=lambda: LLMGateway(self.provider), max_upload_bytes=max_upload_bytes,
            **{"default_adapter": "mock", "event_poll_seconds": 0.02, **runtime})
        self.client = TestClient(create_app(self.runtime), raise_server_exceptions=False)

    def project(self, name: str = "Plates") -> str:
        response = self.client.post(f"{V1}/projects", json={"name": name})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def submit(self, project: str, text: str = FLAGSHIP, script: bool = True, **headers: str):  # noqa: ANN201
        if script:
            self.provider.queue(*flagship_script())
        return self.client.post(f"{V1}/projects/{project}/requests", json={"text": text}, headers=headers)

    def settle(self, project: str, request_id: str, timeout: float = 15.0) -> dict[str, Any]:
        """Wait until the job of the request is paused or finished; return the request view."""
        deadline = time.monotonic() + timeout
        while True:
            view = self.client.get(f"{V1}/projects/{project}/requests/{request_id}").json()
            if view.get("job_status") not in ("queued", "started"):
                return view
            assert time.monotonic() < deadline, f"job did not settle: {view}"
            time.sleep(0.02)

    def post_settled(self, project: str, request_id: str, action: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        """POST an action (``approve``, ``clarifications``...), expect 202, wait, return the request view."""
        response = self.client.post(f"{V1}/projects/{project}/requests/{request_id}/{action}", json=body if body is not None else {})
        assert response.status_code == 202, response.text
        return self.settle(project, request_id)

    def submit_settled(self, project: str, **kwargs: Any) -> dict[str, Any]:
        response = self.submit(project, **kwargs)
        assert response.status_code == 202, response.text
        return self.settle(project, response.json()["id"])

    def to_approval(self, project: str) -> dict[str, Any]:
        first = self.submit_settled(project)
        assert first["awaiting"] == "clarification", first
        second = self.post_settled(project, first["id"], "clarifications", {"answers": ANSWERS})
        assert second["awaiting"] == "approval", second
        return second
