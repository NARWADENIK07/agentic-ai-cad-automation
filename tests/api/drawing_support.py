"""Helpers for the F33 drawing-sheet tests: an ``Api`` whose adapters are new per build and write real files."""

from __future__ import annotations

import time
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any

from api_support import V1, Api, fcstd_bytes

from cad_adapters.base import AdapterRegistry
from cad_adapters.mock import MockAdapter
from tests.unit.test_drawing_build import FIELDS, VIEWS, _plate  # noqa: F401 - FIELDS is shared

NOTES = ["Remove burrs and sharp edges.", "All holes Ø8 through."]


def body(**over: Any) -> dict[str, Any]:
    """The flagship request as a client would send it."""
    base = {
        "standard": "ISO",
        "projection": "first_angle",
        "sheet": "A3",
        "views": VIEWS,
        "title_block": FIELDS,
        "notes": NOTES,
    }
    return deepcopy({**base, **over})


class Shop:
    """A project of alice with the part ``plate``. ``made`` holds every adapter that was created."""

    def __init__(
        self,
        tmp_path: Path,
        make: Callable[[], MockAdapter] | None = None,
        **runtime: Any,
    ) -> None:
        self.api = Api(tmp_path, **runtime)
        self.made: list[MockAdapter] = []
        self.make = make or (
            lambda: MockAdapter(export_formats=["FCStd"], writes_files=True)
        )
        self.part = _plate()

        def factory() -> MockAdapter:
            adapter = self.make()
            adapter.inspections["plate"] = deepcopy(self.part)
            self.made.append(adapter)
            return adapter

        registry = AdapterRegistry()
        registry.register("mock", factory)
        self.api.runtime.adapters = registry
        self.client = self.api.client
        self.project = self.api.project()
        self.documents = f"{V1}/projects/{self.project}/documents"
        self.upload("plate")

    def upload(self, name: str, content: bytes = b"") -> dict[str, Any]:
        out = self.client.post(f"{self.documents}/{name}/import", content=fcstd_bytes(content))  # fmt: skip
        assert out.status_code == 201, out.text
        return out.json()["revision"]

    def create(self, client: Any = None, name: str = "plate", key: str | None = None, **over: Any) -> Any:  # fmt: skip
        return (client or self.client).post(
            f"{self.documents}/{name}/drawing-sheets",
            json=body(**over),
            headers={"Idempotency-Key": key} if key else {},
        )

    def job(self, job_id: str) -> dict[str, Any]:
        return self.client.get(f"{V1}/projects/{self.project}/jobs/{job_id}").json()

    def events(self, job_id: str) -> list[dict[str, Any]]:
        return self.client.get(
            f"{V1}/projects/{self.project}/jobs/{job_id}/events"
        ).json()["items"]

    def finished(self, job_id: str, timeout: float = 30) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while (view := self.job(job_id))["status"] in ("queued", "started"):
            assert time.monotonic() < deadline, view
            time.sleep(0.02)
        return view

    def drawing(self, **over: Any) -> dict[str, Any]:
        """Create a drawing and wait for it; returns the finished job."""
        out = self.create(**over)
        assert out.status_code == 202, out.text
        job = self.finished(out.json()["job_id"])
        assert job["status"] == "completed", job
        return job

    def names(self) -> list[str]:
        return [d["name"] for d in self.client.get(self.documents).json()["items"]]

    def leftovers(self) -> list[str]:
        """Files of a drawing that exist outside a saved revision: build workspaces and previews."""
        root = self.api.runtime.workspace
        found = [p for p in (root / "cad" / "sheets").rglob("*")]
        found += [p for p in (root / "artifacts").rglob("*.svg")]
        found += [p for p in (root / "store").rglob("*.FCStd") if "plate_drw" in p.parts]  # fmt: skip
        return [p.relative_to(root).as_posix() for p in found]

    def nothing_saved(self) -> None:
        from sqlalchemy import text

        assert self.names() == ["plate"]
        assert self.leftovers() == []
        with self.api.runtime.session_factory() as session:
            for table in ("drawing_specs", "revision_links"):
                assert session.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0  # fmt: skip
