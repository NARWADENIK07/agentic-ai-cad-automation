"""Helpers for the F19 bridge tests: a real uvicorn server on 127.0.0.1, the real bridge client in a thread."""

from __future__ import annotations

import asyncio
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import uvicorn

sys.path.insert(0, str(Path(__file__).parents[1] / "api"))
sys.path.insert(0, str(Path(__file__).parents[1] / "e2e"))

from api_support import ANSWERS, FLAGSHIP, Api, flagship_script  # noqa: E402,F401
from web_backend import GeometryStubAdapter  # noqa: E402

from cad_bridge.client import BridgeClient, Fatal  # noqa: E402
from cad_bridge.credentials import Credentials  # noqa: E402
from cad_bridge.executor import BridgeExecutor  # noqa: E402
from common import bridge_protocol as proto  # noqa: E402

V1 = "/api/v1"
FAST = {"hello_timeout": 0.5, "heartbeat_seconds": 0.2}


class Live:
    """The API app of an ``Api`` served on a real loopback port (so WebSockets are real)."""

    def __init__(self, api: Api) -> None:
        self.api = api
        config = uvicorn.Config(
            api.app,
            host="127.0.0.1",
            port=0,
            log_level="warning",
            ws_max_size=proto.MAX_FRAME_BYTES,
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self) -> Live:
        self.thread.start()
        deadline = time.monotonic() + 10
        while not self.server.started:
            assert time.monotonic() < deadline, "server did not start"
            time.sleep(0.02)
        self.port = self.server.servers[0].sockets[0].getsockname()[1]
        return self

    def __exit__(self, *exc: object) -> None:
        self.api.runtime.close()
        self.server.should_exit = True
        self.thread.join(timeout=10)

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def ws(self) -> str:
        return f"ws://127.0.0.1:{self.port}{V1}/bridge/connect"

    def http(self, email: str = "alice@example.test") -> httpx.Client:
        client = self.api.sign_in(email)
        return httpx.Client(
            base_url=self.base + V1,
            headers={"Authorization": f"Bearer {client.tokens['access_token']}"},
            timeout=20,
        )

    def anonymous(self) -> httpx.Client:
        return httpx.Client(base_url=self.base + V1, timeout=20)

    def pair(self, http: httpx.Client, name: str = "Office PC") -> dict[str, Any]:
        code = http.post("/bridge/pairings").json()["code"]
        response = self.anonymous().post(
            "/bridge/pair", json={"code": code, "name": name}
        )
        assert response.status_code == 201, response.text
        return response.json()


class RunningBridge:
    """The real ``BridgeClient`` on its own event loop in a thread."""

    def __init__(
        self,
        live: Live,
        paired: dict[str, Any],
        folder: Path,
        *,
        adapter: Callable[[str], Any] | None = None,
        run_forever: bool = False,
    ) -> None:
        self.credentials = Credentials(
            live.base,
            paired["device_id"],
            paired["device_secret"],
            paired["expires_at"],
        )
        self.folder = folder
        self.adapters: dict[str, GeometryStubAdapter] = {}

        def factory(project: str) -> Any:
            return (
                self.adapters.setdefault(
                    project, GeometryStubAdapter(folder / "files" / project)
                )
                if adapter is None
                else adapter(project)
            )

        self.executor = BridgeExecutor(folder / "ws", factory)
        self.status: dict[str, Any] = {}
        self.client = BridgeClient(self.credentials, self.executor, status=self.status)
        self.stop = None
        self.error: BaseException | None = None
        self.run_forever = run_forever
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.stop = asyncio.Event()
        try:
            if self.run_forever:
                self.loop.run_until_complete(self.client.run_forever(self.stop))
            else:
                self.loop.run_until_complete(self.client.run_once(self.stop))
        except Fatal as exc:
            self.error = exc
        except BaseException as exc:  # noqa: BLE001 - a dropped connection ends a single run
            self.error = exc

    def __enter__(self) -> RunningBridge:
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.shutdown()

    def wait_for(self, state: str, timeout: float = 10.0) -> None:
        deadline = time.monotonic() + timeout
        while self.status.get("state") != state:
            assert time.monotonic() < deadline, (
                f"bridge state {self.status.get('state')!r}, wanted {state!r}; error={self.error!r}"
            )
            time.sleep(0.02)

    def shutdown(self) -> None:
        if self.stop is not None and self.thread.is_alive():
            self.loop.call_soon_threadsafe(self.stop.set)
        self.thread.join(timeout=10)
        self.executor.close()


def eventually(
    check: Callable[[], bool], timeout: float = 10.0, what: str = "condition"
) -> None:
    deadline = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.02)


def auth_events(api: Api, kind: str) -> list[Any]:
    from sqlalchemy import select

    from backend.app.database.models import AuthEvent

    with api.runtime.session_factory() as session:
        return list(session.scalars(select(AuthEvent).where(AuthEvent.kind == kind)))
