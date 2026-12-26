"""F58: a real ``python -m mcp_server`` process over stdio against a real local server (MockAdapter that writes files)."""

from __future__ import annotations

import asyncio
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn

pytest.importorskip("mcp", reason="optional: requirements-mcp.txt")
from mcp import Client, StdioServerParameters  # noqa: E402

from backend.app.api import create_app  # noqa: E402
from backend.app.core.environment_check import OUTPUT_DIR  # noqa: E402
from backend.app.core.runtime import ApiRuntime, ensure_local_actor  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from web_backend import build_runtime  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PLATE = "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes, equally spaced from the edges."
ANSWERS = {"hole_edge_offset": "10 mm", "hole_reference": "corner"}


class Server:
    def __init__(self, runtime: ApiRuntime, mode: str = "required") -> None:
        self.runtime = runtime
        self.runtime.auth_mode = mode
        if mode == "local":
            ensure_local_actor(self.runtime.session_factory)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        config = uvicorn.Config(create_app(self.runtime), host="127.0.0.1", port=self.port, log_level="warning")  # fmt: skip
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.url = f"http://127.0.0.1:{self.port}"

    def __enter__(self) -> Server:
        self.thread.start()
        deadline = time.monotonic() + 15
        while not self.server.started:
            assert time.monotonic() < deadline
            time.sleep(0.02)
        return self

    def __exit__(self, *_: object) -> None:
        self.server.should_exit = True
        self.thread.join(15)
        self.runtime.close()


def person(url: str) -> httpx.Client:
    client = httpx.Client(base_url=f"{url}/api/v1", trust_env=False)
    who = {"email": "ada@example.test", "password": "correct horse battery"}
    client.post("/auth/register", json={**who, "display_name": "Ada"})
    token = client.post("/auth/login", json=who).json()["access_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client


def environment(url: str, token: str) -> dict[str, str]:
    return {
        "PYTHONPATH": str(ROOT),
        "CADSTUDIO_URL": url,
        "CADSTUDIO_ASSISTANT_TOKEN": token,
    }


def make_a_plate(server: Server, folder: Path, live: bool = False) -> dict[str, Any]:
    """The whole way: propose, questions, answers, plan, refused approval, a person's approval, result, reading the part.
    Returns what ``inspect_part`` says about it."""
    with closing(person(server.url)) as ada:
        project = ada.post("/projects", json={"name": "Plates"}).json()["id"]
        made = ada.post("/assistant-tokens", json={"name": "Claude"}).json()

        async def run() -> dict[str, Any]:
            params = StdioServerParameters(
                command=sys.executable,
                args=["-m", "mcp_server"],
                env=environment(server.url, made["token"]),
                cwd=str(folder),
            )
            async with Client(params) as client:

                async def call(tool: str, **args: Any) -> dict[str, Any]:
                    result = await client.call_tool(tool, args)
                    assert not result.is_error, result.content
                    return result.structured_content or {}

                assert (await call("list_projects"))["projects"][0]["id"] == project
                asked = await call("propose_part", project_id=project, text=PLATE, live=live)  # fmt: skip
                assert asked["status"] == "questions", asked
                assert {q["field"] for q in asked["questions"]} == set(ANSWERS)
                ids = {"project_id": project, "request_id": asked["request_id"]}
                plan = await call("answer_questions", **ids, answers=ANSWERS)
                assert plan["status"] == "waiting_for_approval"
                assert plan["approve_url"].startswith(f"{server.url}/c/conv_")
                assert (await call("list_parts", project_id=project))["parts"] == []

                # The assistant holds the token. It cannot approve with it, whatever it calls.
                base = f"/projects/{project}/requests/{asked['request_id']}"
                own = {"Authorization": f"Bearer {made['token']}"}
                for action in ("approve", "edit", "reject"):
                    body = {"answers": {"plate_length": "1 mm"}} if action == "edit" else {}  # fmt: skip
                    refused = ada.post(f"{base}/{action}", json=body, headers=own)
                    assert refused.status_code == 403

                waiting = asyncio.create_task(call("get_request", **ids, wait_seconds=30))  # fmt: skip
                await asyncio.sleep(0.3)
                approved = await asyncio.to_thread(ada.post, f"{base}/approve", json={})
                assert approved.status_code == 202
                done = await waiting
                while done["status"] == "working":
                    done = await call("get_request", **ids)
                assert done["status"] == "completed", done
                assert done["result"]["size_mm"] == pytest.approx([120, 80, 10])
                assert done["result"]["revision"] == 1
                part = (await call("list_parts", project_id=project))["parts"][0]
                assert part["revision"] == 1 and part["name"] == "mounting_plate"
                seen = await call("inspect_part", project_id=project, name=part["name"])

                ada.delete(f"/assistant-tokens/{made['id']}")
                dead = await client.call_tool("list_projects", {})
                assert dead.is_error and made["token"] not in str(dead.content)
                return seen

        seen = asyncio.run(asyncio.wait_for(run(), 110))
        listed = ada.get(f"/projects/{project}/requests").json()["items"]
        assert listed[0]["proposed_by"]["name"] == "Claude"
    assert [f["operation"] for f in seen["features"]] == ["create_sketch", "add_pad", "add_hole"]  # fmt: skip
    assert seen["size_mm"] == pytest.approx([120, 80, 10])
    return seen


def test_propose_answer_and_a_person_approves(tmp_path: Path):
    with Server(build_runtime(tmp_path)) as server:
        make_a_plate(server, tmp_path)


@pytest.mark.freecad
def test_the_same_with_freecad():
    from cad_adapters.freecad import FreeCADAdapter

    root = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    root.mkdir(parents=True)  # the Snap build of FreeCAD cannot read /tmp
    try:
        runtime = build_runtime(root)
        runtime.adapters.register_instance(FreeCADAdapter())
        runtime.default_adapter = "freecad"
        with Server(runtime) as server:
            seen = make_a_plate(server, root)
        assert seen["validation_status"] == "pass"
    finally:
        shutil.rmtree(root, ignore_errors=True)


@pytest.mark.parametrize(("mode", "says"), [("local", "local mode"), ("required", "does not accept")])  # fmt: skip
def test_it_does_not_start_in_local_mode_or_with_a_dead_token(
    tmp_path: Path, mode: str, says: str
):
    with Server(build_runtime(tmp_path), mode) as server:
        done = subprocess.run(
            [sys.executable, "-m", "mcp_server"],
            env={**os.environ, **environment(server.url, "cas_dead-token-value")},
            cwd=tmp_path,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
        )
    assert done.returncode == 2 and done.stdout == ""
    assert says in done.stderr and "cas_dead" not in done.stderr
