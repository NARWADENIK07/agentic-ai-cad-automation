"""The outbound WebSocket client (F19, CONTRACTS C16).

Dials the server, sends ``hello`` (the device secret is in this first frame, never in the URL), receives
``welcome`` and then runs commands one at a time on the local CAD. In-flight commands do not survive a
disconnect: the server fails them and the job's recovery policy decides. Reconnects with capped, jittered backoff.
"""

from __future__ import annotations

import asyncio
import base64
import random
from collections.abc import Callable
from typing import Any

import websockets
from websockets.asyncio.client import ClientConnection

from cad_bridge import __version__
from cad_bridge.credentials import Credentials
from cad_bridge.executor import BridgeExecutor, Outcome
from cad_bridge.urls import websocket_url
from common import bridge_protocol as proto
from common.cancellation import CancelToken
from common.logging import get_logger

log = get_logger(__name__)


class Fatal(Exception):
    """Reconnecting cannot help (revoked, expired, wrong credentials, no common protocol version)."""


class BridgeClient:
    def __init__(
        self,
        credentials: Credentials,
        executor: BridgeExecutor,
        *,
        status: dict[str, Any] | None = None,
        on_state: Callable[[str], None] | None = None,
        ws_options: dict[str, Any] | None = None,
    ) -> None:
        self.credentials, self.executor = credentials, executor
        self.url = websocket_url(
            credentials.server
        )  # refuses plain ws:// to a non-loopback host
        self.status = status if status is not None else {}
        self._on_state = on_state
        self._ws_options = ws_options or {}
        self._tokens: dict[str, CancelToken] = {}
        self._send_lock: asyncio.Lock | None = None

    def _state(self, value: str) -> None:
        self.status["state"] = value
        if self._on_state:
            self._on_state(value)

    async def _send(self, ws: ClientConnection, frame: Any) -> None:
        assert self._send_lock is not None
        async with self._send_lock:
            await ws.send(proto.dump(frame))

    # ---- lifecycle --------------------------------------------------------------------
    async def run_forever(self, stop: asyncio.Event | None = None) -> None:
        stop = stop or asyncio.Event()
        delay = 1.0
        while not stop.is_set():
            self._state("connecting")
            try:
                if await self.run_once(stop):
                    delay = 1.0
            except Fatal as exc:
                self._state("stopped")
                log.error("bridge stopped: %s", exc)
                raise
            except (OSError, websockets.WebSocketException, TimeoutError) as exc:
                log.warning("bridge disconnected: %s", type(exc).__name__)
            self._state("offline")
            try:
                await asyncio.wait_for(stop.wait(), delay * (0.5 + random.random()))  # noqa: S311 - jitter, not security
            except TimeoutError:
                pass
            delay = min(delay * 2, 60.0)

    async def run_once(self, stop: asyncio.Event | None = None) -> bool:
        """One connection. Returns True when it got as far as ``welcome``."""
        stop = stop or asyncio.Event()
        self._send_lock = asyncio.Lock()
        async with websockets.connect(
            self.url,
            max_size=proto.MAX_FRAME_BYTES,
            open_timeout=15,
            **self._ws_options,
        ) as ws:
            info = await asyncio.to_thread(self.executor.describe)
            await self._send(
                ws,
                proto.Hello(
                    device_secret=self.credentials.device_secret,
                    bridge_version=__version__,
                    protocol_versions=list(proto.SUPPORTED_VERSIONS),
                    adapter_id=info["adapter_id"],
                    cad_version=info.get("cad_version"),
                    operations=info.get("operations", [])[:64],
                ),
            )
            welcome = await self._welcome(ws)
            self.executor.bind(
                welcome.session_id, welcome.grant_key, welcome.max_file_bytes
            )
            self.status.update(
                session_id=welcome.session_id, adapter_id=info["adapter_id"]
            )
            self._state("connected")
            beat = asyncio.create_task(self._heartbeat(ws, welcome.heartbeat_seconds))
            stopper = asyncio.create_task(self._close_on_stop(ws, stop))
            commands: set[asyncio.Task[None]] = set()
            try:
                async for raw in ws:
                    try:
                        frame = proto.parse_server_frame(raw)
                    except proto.FrameError as exc:
                        log.warning("server frame ignored: %s", exc.reason)
                        continue
                    if isinstance(frame, proto.Command):
                        task = asyncio.create_task(self._run_command(ws, frame))
                        commands.add(task)
                        task.add_done_callback(commands.discard)
                    elif isinstance(frame, proto.Cancel):
                        token = self._tokens.get(frame.id)
                        if token is not None:
                            token.cancel()
                    elif isinstance(frame, proto.Revoked):
                        raise Fatal(
                            "This computer was revoked on the server. Pair it again to use it."
                        )
                    elif isinstance(frame, proto.ErrorFrame):
                        log.warning("server error: %s", frame.code)
            finally:
                for token in self._tokens.values():
                    token.cancel()  # the server already failed these commands
                beat.cancel()
                stopper.cancel()
                for task in list(commands):
                    task.cancel()
        return True

    async def _close_on_stop(self, ws: ClientConnection, stop: asyncio.Event) -> None:
        await stop.wait()
        try:
            await self._send(ws, proto.Bye())
        except websockets.WebSocketException:
            pass
        await ws.close()

    async def _welcome(self, ws: ClientConnection) -> proto.Welcome:
        raw = await asyncio.wait_for(ws.recv(), 10)
        try:
            frame = proto.parse_server_frame(raw)
        except proto.FrameError:
            raise Fatal("The server did not answer like a CAD Studio server.") from None
        if isinstance(frame, proto.Welcome):
            return frame
        if isinstance(frame, proto.ErrorFrame):
            raise Fatal(
                f"The server refused this bridge ({frame.code}). If it was revoked or expired, pair it again."
            )
        raise Fatal("Unexpected answer from the server.")

    async def _heartbeat(self, ws: ClientConnection, seconds: float) -> None:
        while True:
            await asyncio.sleep(max(seconds, 0.05))
            await self._send(ws, proto.Heartbeat())

    # ---- commands ---------------------------------------------------------------------
    async def _run_command(self, ws: ClientConnection, frame: proto.Command) -> None:
        token = CancelToken(None)
        self._tokens[frame.id] = token
        try:
            outcome: Outcome = await asyncio.to_thread(
                self.executor.execute, frame, token
            )
            if outcome.file is not None:
                await self._send_file(ws, frame.id, outcome)
            await self._send(ws, proto.Result(id=frame.id, envelope=outcome.envelope))
        except websockets.WebSocketException:
            log.warning("result could not be sent: connection closed")
        finally:
            self._tokens.pop(frame.id, None)

    async def _send_file(
        self, ws: ClientConnection, command_id: str, outcome: Outcome
    ) -> None:
        assert outcome.file is not None
        size = outcome.file.stat().st_size
        await self._send(
            ws,
            proto.FileBegin(
                id=command_id, name=outcome.file_name, size=size, sha256=outcome.sha256
            ),
        )
        seq = 0
        with outcome.file.open("rb") as handle:
            while block := await asyncio.to_thread(handle.read, proto.CHUNK_BYTES):
                await self._send(
                    ws,
                    proto.FileChunk(
                        id=command_id,
                        seq=seq,
                        data=base64.b64encode(block).decode("ascii"),
                    ),
                )
                seq += 1
        await self._send(ws, proto.FileEnd(id=command_id))
