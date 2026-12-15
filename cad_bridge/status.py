"""Optional loopback status endpoint (F19, for the desktop shell). Off by default.

* binds to a loopback address only (anything else is refused at start)
* every request needs ``Authorization: Bearer <token>`` (random, printed once at start): 401 otherwise
* ``Host`` and ``Origin`` must be loopback names: 403 otherwise (DNS-rebinding and cross-site guard)
* one route, ``GET /status``; request heads over 8 KiB, other methods and paths are refused
"""

from __future__ import annotations

import asyncio
import hmac
import json
import secrets
from typing import Any
from urllib.parse import urlsplit

from cad_bridge.urls import LOOPBACK

MAX_HEAD_BYTES = 8 * 1024
LOOPBACK_BINDS = frozenset({"127.0.0.1", "::1", "localhost"})


class StatusRefused(ValueError):
    """The requested bind address is not loopback."""


def _host_ok(value: str) -> bool:
    host = value.strip().lower()
    host = (
        host[1:].split("]")[0]
        if host.startswith("[")
        else host.rsplit(":", 1)[0]
        if host.count(":") == 1
        else host
    )
    return host in LOOPBACK


def _reply(status: int, reason: str, body: dict[str, Any]) -> bytes:
    payload = json.dumps(body).encode()
    head = (
        f"HTTP/1.1 {status} {reason}\r\nContent-Type: application/json\r\nContent-Length: {len(payload)}\r\n"
        "Cache-Control: no-store\r\nConnection: close\r\n\r\n"
    )
    return head.encode() + payload


class StatusServer:
    def __init__(
        self,
        status: dict[str, Any],
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        token: str | None = None,
    ) -> None:
        if host not in LOOPBACK_BINDS:
            raise StatusRefused("The status port may bind to a loopback address only.")
        self.status, self.host, self.port = (
            status,
            ("127.0.0.1" if host == "localhost" else host),
            port,
        )
        self.token = token or secrets.token_urlsafe(24)
        self._server: asyncio.AbstractServer | None = None

    async def start(self) -> int:
        self._server = await asyncio.start_server(self._handle, self.host, self.port)
        self.port = self._server.sockets[0].getsockname()[1]
        return self.port

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()

    async def _handle(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            try:
                head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
            except (
                asyncio.LimitOverrunError,
                asyncio.IncompleteReadError,
                TimeoutError,
            ):
                return
            if len(head) > MAX_HEAD_BYTES:
                return
            lines = head.decode("latin-1").split("\r\n")
            headers = {}
            for line in lines[1:]:
                name, _, value = line.partition(":")
                if name:
                    headers[name.strip().lower()] = value.strip()
            if not _host_ok(headers.get("host", "")) or (
                "origin" in headers and not _host_ok(urlsplit(headers["origin"]).netloc)
            ):
                writer.write(_reply(403, "Forbidden", {"error": "forbidden"}))
                return
            scheme, _, supplied = headers.get("authorization", "").partition(" ")
            if scheme.lower() != "bearer" or not hmac.compare_digest(
                supplied.strip().encode(), self.token.encode()
            ):
                writer.write(_reply(401, "Unauthorized", {"error": "token_required"}))
                return
            parts = lines[0].split(" ")
            if len(parts) != 3 or parts[0] != "GET" or parts[1] != "/status":
                writer.write(_reply(404, "Not Found", {"error": "not_found"}))
                return
            writer.write(
                _reply(
                    200,
                    "OK",
                    {
                        k: v
                        for k, v in self.status.items()
                        if k
                        in ("state", "session_id", "adapter_id", "device_id", "version")
                    },
                )
            )
        finally:
            try:
                await writer.drain()
            except ConnectionError:
                pass
            writer.close()
