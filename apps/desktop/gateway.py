"""Loopback gateway of the desktop shell (F20).

Serves the built web app (``apps/web/dist``) and forwards ``/api/**`` (HTTP and WebSocket) to the configured
server, so the web UI runs unchanged with relative URLs from one origin. Binds ``127.0.0.1`` only. Request and
response bodies, tokens and headers are never logged.
"""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import uvicorn
import websockets
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from common.errors import ErrorCode

HOST = "127.0.0.1"
PORT_FALLBACK_NOTICE = (
    "Port {preferred} is already in use, so CAD Studio is using port {actual} for this session. "
    "A different port is a different origin, so you need to sign in again. "
    "Your saved sign-in returns when port {preferred} is free."
)
HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
        "host",
        "content-length",
        "accept-encoding",
        "origin",
        "referer",
    }
)
_RESPONSE_DROP = HOP_BY_HOP | {"content-encoding"}


def _error(status: int, code: ErrorCode, message: str) -> JSONResponse:
    """C11 envelope; the message has no URL, host or path."""
    return JSONResponse(
        {
            "error": {
                "code": code.value,
                "message": message,
                "correlation_id": None,
                "retryable": True,
            }
        },
        status_code=status,
    )


def build_gateway_app(
    dist: Path, server_url: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> Starlette:
    upstream = server_url.rstrip("/")
    root = dist.resolve()
    client = httpx.AsyncClient(
        base_url=upstream,
        timeout=httpx.Timeout(60, connect=5),
        follow_redirects=False,
        transport=transport,
    )

    async def proxy(request: Request) -> Response:
        headers = {
            k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP
        }
        headers["accept-encoding"] = "identity"
        try:
            outgoing = client.build_request(
                request.method,
                "/api/" + request.path_params["path"],
                params=request.query_params,
                headers=headers,
                content=request.stream(),
            )
            reply = await client.send(outgoing, stream=True)
        except httpx.HTTPError:
            return _error(
                502, ErrorCode.SESSION_UNAVAILABLE, "The server could not be reached."
            )
        out_headers = {
            k: v for k, v in reply.headers.items() if k.lower() not in _RESPONSE_DROP
        }
        return StreamingResponse(
            reply.aiter_raw(),
            status_code=reply.status_code,
            headers=out_headers,
            background=BackgroundTask(reply.aclose),
        )

    async def proxy_ws(ws: WebSocket) -> None:
        target = "ws" + upstream[4:] + "/api/" + ws.path_params["path"]
        if ws.url.query:
            target += "?" + ws.url.query
        auth = ws.headers.get("authorization")
        extra = {"Authorization": auth} if auth else None
        try:
            remote = await websockets.connect(
                target, additional_headers=extra, open_timeout=5, max_size=2**20
            )
        except (OSError, websockets.WebSocketException, TimeoutError):
            await ws.close(code=1011)
            return
        await ws.accept()

        async def up() -> None:
            try:
                while True:
                    message = await ws.receive()
                    if message["type"] == "websocket.disconnect":
                        return
                    await remote.send(
                        message["text"]
                        if message.get("text") is not None
                        else message["bytes"]
                    )
            except (WebSocketDisconnect, websockets.ConnectionClosed):
                return

        async def down() -> None:
            try:
                async for message in remote:
                    if isinstance(message, str):
                        await ws.send_text(message)
                    else:
                        await ws.send_bytes(message)
            except (websockets.ConnectionClosed, RuntimeError):
                return

        tasks = [asyncio.create_task(up()), asyncio.create_task(down())]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in tasks:
            task.cancel()
        await remote.close()
        try:
            await ws.close(
                code=remote.close_code
                if remote.close_code and 1000 <= remote.close_code < 5000
                else 1000
            )
        except RuntimeError:
            pass

    async def static(request: Request) -> Response:
        relative = request.path_params.get("path", "")
        if relative.startswith("api/") or relative == "api":
            return _error(404, ErrorCode.NOT_FOUND, "Not found.")
        target = (root / relative).resolve() if relative else root / "index.html"
        inside = target == root or root in target.parents
        if inside and target.is_file():
            cache = (
                "no-cache"
                if target.name == "index.html"
                else "public, max-age=31536000, immutable"
            )
            return FileResponse(
                target,
                headers={"Cache-Control": cache, "X-Content-Type-Options": "nosniff"},
            )
        if "." in Path(relative).name:  # a missing asset is a 404, not the app shell
            return _error(404, ErrorCode.NOT_FOUND, "Not found.")
        return FileResponse(
            root / "index.html",
            headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"},
        )

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        yield
        await client.aclose()

    return Starlette(
        routes=[
            Route(
                "/api/{path:path}",
                proxy,
                methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
            ),
            WebSocketRoute("/api/{path:path}", proxy_ws),
            Route("/{path:path}", static, methods=["GET", "HEAD"]),
        ],
        lifespan=lifespan,
    )


@dataclass(frozen=True)
class GatewayInfo:
    port: int
    preferred_port: int
    fell_back: bool

    @property
    def origin(self) -> str:
        return f"http://{HOST}:{self.port}"

    @property
    def notice(self) -> str | None:
        return (
            PORT_FALLBACK_NOTICE.format(preferred=self.preferred_port, actual=self.port)
            if self.fell_back
            else None
        )


def bind_loopback(preferred: int) -> tuple[socket.socket, GatewayInfo]:
    """Bind the preferred port, or any free port when it is taken. Never raises because a port is busy."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((HOST, preferred))
        fell_back = False
    except OSError:
        sock.close()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind((HOST, 0))
        fell_back = True
    sock.listen(128)
    port = sock.getsockname()[1]
    return sock, GatewayInfo(port=port, preferred_port=preferred, fell_back=fell_back)


class GatewayServer:
    """The gateway on a background thread. ``start()`` returns once it accepts connections."""

    def __init__(
        self,
        dist: Path,
        server_url: str,
        preferred_port: int,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if urlsplit(server_url).scheme not in ("http", "https"):
            raise ValueError("The server URL must be http or https.")
        self._app = build_gateway_app(dist, server_url, transport=transport)
        self._preferred = preferred_port
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self.info: GatewayInfo | None = None

    def start(self, timeout: float = 10.0) -> GatewayInfo:
        sock, info = bind_loopback(self._preferred)
        config = uvicorn.Config(
            self._app,
            log_level="warning",
            access_log=False,
            ws_max_size=2**20,
            lifespan="on",
        )
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(
            target=self._server.run,
            kwargs={"sockets": [sock]},
            name="cadstudio-gateway",
            daemon=True,
        )
        self._thread.start()
        deadline = time.monotonic() + timeout
        while not self._server.started:
            if time.monotonic() > deadline or not self._thread.is_alive():
                raise RuntimeError("The local gateway did not start.")
            time.sleep(0.02)
        self.info = info
        return info

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=5)
