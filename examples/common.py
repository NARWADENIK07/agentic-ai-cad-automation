"""Shared helpers for the examples (F31). Public interfaces only: the HTTP API (``/api/v1``) or an adapter.

``Studio`` talks to a running server (``--base-url``) or to anything with the ``httpx.Client`` interface (the tests
pass a Starlette ``TestClient``). Numbers come from each example's ``input.json``; nothing is invented here (rule 5).
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any, Protocol

V1 = "/api/v1"


class Http(Protocol):
    """The part of ``httpx.Client`` that the examples use."""

    headers: Any

    def get(self, url: str, **kw: Any) -> Any: ...
    def post(self, url: str, **kw: Any) -> Any: ...


class ExampleError(RuntimeError):
    """A step of the example failed. The message names the step and the server's error code, never a secret."""


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


class Studio:
    """A signed-in session on one server."""

    def __init__(self, http: Http) -> None:
        self.http = http

    @staticmethod
    def open_url(base_url: str) -> Studio:
        import httpx

        return Studio(httpx.Client(base_url=base_url, timeout=60.0))

    def _check(self, reply: Any, step: str, *ok: int) -> Any:
        if reply.status_code not in ok:
            code = ""
            try:
                code = reply.json().get("error", {}).get("code", "")
            except ValueError:
                pass
            raise ExampleError(f"{step}: HTTP {reply.status_code} {code}".strip())
        return reply

    def sign_in(self, email: str, password: str) -> None:
        """Register (the first time) and log in; the example account is created if it does not exist."""
        body = {"email": email, "password": password}
        reply = self.http.post(
            f"{V1}/auth/register", json={**body, "display_name": "Example"}
        )
        self._check(
            reply, "register", 201, 409
        )  # 409: the account exists from an earlier run
        tokens = self._check(
            self.http.post(f"{V1}/auth/login", json=body), "login", 200
        ).json()
        self.http.headers["Authorization"] = f"Bearer {tokens['access_token']}"

    def version(self) -> str:
        return str(
            self._check(self.http.get(f"{V1}/diagnostics"), "diagnostics", 200).json()[
                "version"
            ]
        )

    def project(self, name: str) -> str:
        return str(
            self._check(
                self.http.post(f"{V1}/projects", json={"name": name}), "project", 201
            ).json()["id"]
        )

    def workflow(self, project: str, definition: dict[str, Any]) -> str:
        reply = self.http.post(
            f"{V1}/projects/{project}/workflows", json={"definition": definition}
        )
        return str(self._check(reply, "create workflow", 201).json()["id"])

    def _wait(
        self, project: str, job: str, want: str, timeout: float
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while True:
            view = self.http.get(f"{V1}/projects/{project}/workflow-runs/{job}").json()
            if view["status"] == want:
                return view  # type: ignore[no-any-return]
            if view["status"] in ("failed", "cancelled", "rejected"):
                raise ExampleError(
                    f"run {view['status']}: {view.get('error', {}).get('code', '')}".strip()
                )
            if time.monotonic() > deadline:
                raise ExampleError(f"run still {view['status']} after {timeout:.0f} s")
            time.sleep(0.2)

    def run_workflow(
        self,
        project: str,
        workflow: str,
        values: dict[str, float],
        document: str,
        adapter: str = "freecad",
        timeout: float = 240.0,
    ) -> dict[str, Any]:
        """Run a workflow with values, approve its plan as the signed-in person, return the finished run view."""
        body = {"values": values, "document_name": document, "adapter_id": adapter}
        accepted = self._check(
            self.http.post(
                f"{V1}/projects/{project}/workflows/{workflow}/runs", json=body
            ),
            "run",
            202,
        )
        job = accepted.json()["job_id"]
        waiting = self._wait(project, job, "approval_required", timeout)
        approve = {"plan_hash": waiting["approval"]["plan_hash"]}
        self._check(
            self.http.post(
                f"{V1}/projects/{project}/workflow-runs/{job}/approve", json=approve
            ),
            "approve",
            202,
        )
        return self._wait(project, job, "completed", timeout)


def checks_by_id(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Independent plan-expectation checks of a finished run, by check id."""
    return {
        c["id"]: c
        for v in result["result"]["report"]["validated"]
        if v["source"] == "plan_expectations"
        for c in v["checks"]
    }


def volume_mm3(result: dict[str, Any]) -> float:
    return float(result["result"]["report"]["inspection"]["body"]["volume_mm3"])


def within(measured: float, expected: float, tolerance: float) -> bool:
    return abs(measured - expected) <= tolerance


def fresh_workspace(name: str) -> Path:
    """A new, empty folder ``output/examples/<name>/<id>`` under the current directory (documents are never overwritten)."""
    return Path("output") / "examples" / name / uuid.uuid4().hex[:8]
