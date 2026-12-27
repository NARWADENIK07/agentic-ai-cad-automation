"""The HTTP calls to ``/api/v1``. Only the routes an assistant token may use."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from mcp_server.settings import Settings, SetupError

TIMEOUT_SECONDS = 30.0
LOCAL_MODE = (
    "This CAD Studio server runs in local mode, where every program on the computer may approve plans, also an "
    "assistant. The MCP server does not work with it. Start the server with CADSTUDIO_AUTH_MODE=required."
)
BAD_TOKEN = (
    "CAD Studio does not accept the assistant token. It may be expired or revoked. "
    "Create a new one in the web app: Settings, Assistants."
)


class ApiError(Exception):
    """An error answer of the API (C11 envelope), or no answer (``SESSION_UNAVAILABLE``)."""

    def __init__(self, code: str, message: str, retryable: bool = False) -> None:
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.retryable = code, message, retryable


class Api:
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.settings = settings
        self._checked = False
        self._http = httpx.AsyncClient(
            base_url=settings.url,
            timeout=TIMEOUT_SECONDS,
            follow_redirects=False,  # the token goes to the configured address only
            trust_env=not settings.is_loopback,  # no proxy for a call to this computer
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _send(
        self,
        method: str,
        path: str,
        *,
        token: bool = True,
        body: dict[str, Any] | None = None,
        key: str | None = None,
        query: dict[str, Any] | None = None,
    ) -> httpx.Response:
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {self.settings.token}"
        if key is not None:
            headers["Idempotency-Key"] = key
        try:
            return await self._http.request(
                method, f"/api/v1{path}", json=body, headers=headers, params=query
            )
        except httpx.HTTPError as exc:
            raise ApiError(
                "SESSION_UNAVAILABLE",
                "The CAD Studio server did not answer. Is it running?",
                retryable=True,
            ) from exc

    async def check(self) -> None:
        """Refuse a server in local mode, and a token that does not work. Asked before the first call that succeeds.

        A project list without a token is the test: only a server in local mode answers it.
        """
        if self._checked:
            return
        open_door = await self._send(
            "GET", "/projects", token=False, query={"limit": 1}
        )
        if open_door.status_code != 401:
            if open_door.is_success or open_door.status_code == 403:
                raise SetupError(LOCAL_MODE)
            raise ApiError(
                "SESSION_UNAVAILABLE",
                f"{self.settings.url} does not answer like a CAD Studio server.",
            )
        mine = await self._send("GET", "/projects", query={"limit": 1})
        if mine.status_code == 401:
            raise SetupError(BAD_TOKEN)
        self._read(mine)
        self._checked = True

    @staticmethod
    def _read(response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json()
        except ValueError:
            data = None
        if response.is_success and isinstance(data, dict):
            return data
        error = data.get("error") if isinstance(data, dict) else None
        if not isinstance(error, dict):
            raise ApiError(
                "INTERNAL_ERROR", f"The server answered {response.status_code}."
            )
        raise ApiError(
            str(error.get("code")),
            str(error.get("message")),
            bool(error.get("retryable")),
        )

    async def _call(self, method: str, path: str, **options: Any) -> dict[str, Any]:
        await self.check()
        response = await self._send(method, path, **options)
        if response.status_code == 401:
            raise SetupError(BAD_TOKEN)
        return self._read(response)

    async def _all(self, path: str) -> list[dict[str, Any]]:
        """Every item of a paginated list (at most 1000)."""
        items: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(5):
            query = {"limit": 200, **({"cursor": cursor} if cursor else {})}
            page = await self._call("GET", path, query=query)
            items += page["items"]
            cursor = page.get("next_cursor")
            if not cursor:
                break
        return items

    # ---- the routes --------------------------------------------------------------------
    async def projects(self) -> list[dict[str, Any]]:
        return await self._all("/projects")

    async def parts(self, project: str) -> list[dict[str, Any]]:
        return await self._all(f"/projects/{quote(project, safe='')}/documents")

    async def inspect(self, project: str, name: str) -> dict[str, Any]:
        path = f"/projects/{quote(project, safe='')}/documents/{quote(name, safe='')}"
        return await self._call("GET", f"{path}/inspect")

    async def propose(
        self, project: str, text: str, adapter: str | None, key: str
    ) -> dict[str, Any]:
        """The key makes a repeat safe, so a lost answer is asked for once more."""
        path = f"/projects/{quote(project, safe='')}/requests"
        body = {"text": text, **({"adapter_id": adapter} if adapter else {})}
        try:
            return await self._call("POST", path, body=body, key=key)
        except ApiError as exc:
            if exc.code != "SESSION_UNAVAILABLE":
                raise
            return await self._call("POST", path, body=body, key=key)

    async def request(self, project: str, request: str) -> dict[str, Any]:
        return await self._call(
            "GET",
            f"/projects/{quote(project, safe='')}/requests/{quote(request, safe='')}",
        )

    async def answer(
        self, project: str, request: str, answers: dict[str, str]
    ) -> dict[str, Any]:
        return await self._call(
            "POST",
            f"/projects/{quote(project, safe='')}/requests/{quote(request, safe='')}/clarifications",
            body={"answers": answers},
        )
