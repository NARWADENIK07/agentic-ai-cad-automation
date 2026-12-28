"""Live bridge connections (F19, ADR D-030): the server side of the outbound WebSocket.

``serve()`` runs on the event loop, one coroutine per connection. ``call()`` is synchronous: job workers run
in threads and talk to a bridge through it (``RemoteBridgeAdapter``).

Rules enforced here, each with a test in ``tests/bridge``:

* an unauthenticated socket must send a valid ``hello`` within ``hello_timeout`` seconds, at most
  ``MAX_HELLO_BYTES`` long, and only ``max_unauthenticated`` (``..._per_client`` per address) may wait at once
* frames are parsed against an allowlist; a rejected frame is audited (type and reason only) and three close the session
* the device secret is reusable for reconnects; a revoked or expired device is disconnected within one heartbeat interval
* a result can never name a file on this server: ``file`` is removed from every remote result and set only after
  the hub received, size-checked and hash-checked the bytes itself
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import concurrent.futures
import hashlib
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import WebSocket
from starlette.concurrency import run_in_threadpool

from backend.app.bridge.service import BridgeService
from common import bridge_protocol as proto
from common.cancellation import CancelToken, current_token
from common.errors import CADError, ErrorCode
from common.logging import get_logger
from common.results import ResultEnvelope

log = get_logger(__name__)
MAX_REJECTIONS = 3
CACHE_MAX_AGE_SECONDS = 24 * 3600
CANCEL_GRACE_SECONDS = 5.0


@dataclass
class _Incoming:
    """A file being received for one command."""

    name: str
    size: int
    sha256: str
    path: Path
    handle: Any
    next_seq: int = 0
    received: int = 0
    digest: Any = field(default_factory=hashlib.sha256)
    complete: bool = False

    def abort(self) -> None:
        try:
            self.handle.close()
        finally:
            self.path.unlink(missing_ok=True)


@dataclass
class _Pending:
    command: str
    future: concurrent.futures.Future[dict[str, Any]] = field(
        default_factory=concurrent.futures.Future
    )
    file: _Incoming | None = None


class _Connection:
    def __init__(
        self,
        websocket: WebSocket,
        loop: asyncio.AbstractEventLoop,
        device: dict[str, Any],
        session_id: str,
        key: str,
        client: str | None,
    ) -> None:
        (
            self.websocket,
            self.loop,
            self.device,
            self.session_id,
            self.key,
            self.client,
        ) = websocket, loop, device, session_id, key, client
        self.pending: dict[str, _Pending] = {}
        self.lock = threading.Lock()
        self.closing = False
        self.end_reason: str | None = None
        self.send_lock = asyncio.Lock()

    @property
    def user_id(self) -> str:
        return self.device["user_id"]

    async def send(self, frame: Any) -> None:
        async with self.send_lock:
            await self.websocket.send_text(proto.dump(frame))


def _failure(code: ErrorCode, message: str, **details: Any) -> dict[str, Any]:
    return (
        ResultEnvelope[dict[str, Any]]
        .fail(code, message, details=details)
        .model_dump(mode="json")
    )


def _note_process_left(answer: dict[str, Any], token: CancelToken | None) -> None:
    """D-088, 9a: a bridge that says that FreeCAD is still running there. Only the fact and a number are taken."""
    details = (answer.get("error") or {}).get("details") or {}
    number = details.get("process_id")
    if token is None or details.get("process_left") is not True:
        return
    if type(number) is int and 0 < number < 2**32:
        token.process_left = number


class BridgeHub:
    def __init__(
        self,
        service: BridgeService,
        workspace: Path,
        *,
        hello_timeout: float = 5.0,
        heartbeat_seconds: float = proto.HEARTBEAT_SECONDS,
        max_unauthenticated: int = 20,
        max_unauthenticated_per_client: int = 3,
        max_pending: int = 4,
        max_file_bytes: int = proto.MAX_FILE_BYTES,
    ) -> None:
        self.service = service
        self.cache = workspace / "bridge_cache"
        self.hello_timeout, self.heartbeat_seconds = hello_timeout, heartbeat_seconds
        self.max_unauthenticated, self.max_per_client = (
            max_unauthenticated,
            max_unauthenticated_per_client,
        )
        self.max_pending, self.max_file_bytes = max_pending, max_file_bytes
        self._connections: dict[str, _Connection] = {}
        self._lock = threading.Lock()
        self._waiting = 0
        self._waiting_by_client: dict[str, int] = {}
        self._clean_cache()

    # ---- cache ------------------------------------------------------------------------
    def _clean_cache(self) -> None:
        """Drop received files older than a day (they are copied into revisions or artifacts at once)."""
        if not self.cache.is_dir():
            return
        cutoff = time.time() - CACHE_MAX_AGE_SECONDS
        for path in self.cache.rglob("*"):
            try:
                if path.is_file() and path.stat().st_mtime < cutoff:
                    path.unlink()
            except OSError:
                continue

    # ---- queries (thread-safe) --------------------------------------------------------
    def online_devices(self, user_id: str | None = None) -> set[str]:
        with self._lock:
            return {
                d
                for d, c in self._connections.items()
                if user_id is None or c.user_id == user_id
            }

    def is_online(self, device_id: str) -> bool:
        with self._lock:
            return device_id in self._connections

    # ---- server side of the socket ----------------------------------------------------
    async def _reject_unauthenticated(
        self,
        websocket: WebSocket,
        client: str | None,
        reason: str,
        type_name: str = "",
        code: ErrorCode = ErrorCode.AUTHENTICATION_REQUIRED,
    ) -> None:
        await run_in_threadpool(
            self.service.reject, "", None, client, reason, type_name
        )
        try:
            await websocket.send_text(
                proto.dump(
                    proto.ErrorFrame(
                        code=code.value,
                        message="The bridge could not be authenticated.",
                    )
                )
            )
            await websocket.close(code=1008)
        except Exception:  # noqa: BLE001 - the peer may already be gone
            pass

    async def serve(self, websocket: WebSocket) -> None:
        await websocket.accept()
        client = websocket.client.host if websocket.client else None
        slot = client or "?"
        with self._lock:
            refuse = (
                self._waiting >= self.max_unauthenticated
                or self._waiting_by_client.get(slot, 0) >= self.max_per_client
            )
            if not refuse:
                self._waiting += 1
                self._waiting_by_client[slot] = self._waiting_by_client.get(slot, 0) + 1
        if refuse:
            await self._reject_unauthenticated(
                websocket,
                client,
                "too_many_unauthenticated",
                code=ErrorCode.RATE_LIMITED,
            )
            return
        released = False

        def release() -> None:
            nonlocal released
            if released:
                return
            released = True
            with self._lock:
                self._waiting -= 1
                self._waiting_by_client[slot] = self._waiting_by_client.get(slot, 1) - 1
                if self._waiting_by_client[slot] <= 0:
                    self._waiting_by_client.pop(slot, None)

        conn: _Connection | None = None
        reason = "closed"
        try:
            conn = await self._handshake(websocket, client)
            release()
            if conn is None:
                return
            reason = await self._session(conn)
        except Exception:  # noqa: BLE001 - never let a socket error escape; the cause goes to the protected log
            log.exception("bridge socket failed")
            reason = "error"
        finally:
            release()
            if conn is not None:
                await self._finish(conn, reason)

    async def _handshake(
        self, websocket: WebSocket, client: str | None
    ) -> _Connection | None:
        try:
            message = await asyncio.wait_for(websocket.receive(), self.hello_timeout)
        except TimeoutError:
            await self._reject_unauthenticated(websocket, client, "hello_timeout")
            return None
        if message.get("type") != "websocket.receive":
            return None
        raw = message.get("text")
        if raw is None:
            await self._reject_unauthenticated(websocket, client, "binary_frame")
            return None
        try:
            frame = proto.parse_bridge_frame(raw, proto.MAX_HELLO_BYTES)
            if not isinstance(frame, proto.Hello):
                raise proto.FrameError("hello_required", frame.type)
        except proto.FrameError as exc:
            await self._reject_unauthenticated(
                websocket, client, exc.reason, exc.type_name
            )
            return None
        if not set(frame.protocol_versions) & set(proto.SUPPORTED_VERSIONS):
            await self._reject_unauthenticated(
                websocket,
                client,
                "version_unsupported",
                "hello",
                ErrorCode.CAD_VERSION_UNSUPPORTED,
            )
            return None
        try:
            device = await run_in_threadpool(
                self.service.authenticate_device, frame.device_secret, client
            )
        except CADError as exc:
            await websocket.send_text(
                proto.dump(proto.ErrorFrame(code=exc.code.value, message=exc.message))
            )
            await websocket.close(code=1008)
            return None
        key = proto.new_grant_key()
        info = {
            "bridge_version": frame.bridge_version,
            "adapter_id": frame.adapter_id,
            "cad_version": frame.cad_version,
            "operations": frame.operations,
        }
        session_id = await run_in_threadpool(
            self.service.start_session, device, client, info
        )
        conn = _Connection(
            websocket, asyncio.get_running_loop(), device, session_id, key, client
        )
        with self._lock:
            previous = self._connections.get(device["id"])
            self._connections[device["id"]] = conn
        if (
            previous is not None
        ):  # one live session per device: the newer connection wins
            await self._close(previous, "replaced", 1000)
        await conn.send(
            proto.Welcome(
                session_id=session_id,
                grant_key=key,
                heartbeat_seconds=self.heartbeat_seconds,
                max_frame_bytes=proto.MAX_FRAME_BYTES,
                max_file_bytes=self.max_file_bytes,
                server_time=int(time.time()),
            )
        )
        return conn

    async def _close(self, conn: _Connection, reason: str, code: int) -> None:
        conn.closing = True
        conn.end_reason = reason
        try:
            if code == 4401:
                await conn.send(proto.Revoked(reason=reason))
            await conn.websocket.close(code=code)
        except Exception:  # noqa: BLE001 - already closed
            pass

    async def _session(self, conn: _Connection) -> str:
        interval = self.heartbeat_seconds
        loop = asyncio.get_running_loop()
        last_rx = last_check = loop.time()
        rejections = 0
        receiver: asyncio.Task[Any] | None = None
        try:
            while not conn.closing:
                if receiver is None:
                    receiver = asyncio.ensure_future(conn.websocket.receive())
                done, _ = await asyncio.wait({receiver}, timeout=interval)
                now = loop.time()
                if done:
                    message, receiver = receiver.result(), None
                    if message.get("type") != "websocket.receive":
                        return "disconnected"
                    last_rx = now
                    raw = message.get("text")
                    try:
                        if raw is None:
                            raise proto.FrameError("binary_frame")
                        await self._handle(conn, proto.parse_bridge_frame(raw))
                    except proto.FrameError as exc:
                        rejections += 1
                        await run_in_threadpool(
                            self.service.reject,
                            conn.user_id,
                            conn.device["id"],
                            conn.client,
                            exc.reason,
                            exc.type_name,
                        )
                        await conn.send(
                            proto.ErrorFrame(
                                code=ErrorCode.INVALID_PARAMETERS.value,
                                message="That message was not accepted.",
                            )
                        )
                        if rejections >= MAX_REJECTIONS:
                            await conn.websocket.close(code=1008)
                            return "too_many_rejections"
                elif now - last_rx > 3 * interval:
                    await conn.websocket.close(code=1001)
                    return "heartbeat_timeout"
                if now - last_check >= interval:
                    last_check = now
                    if not await run_in_threadpool(
                        self.service.is_active, conn.device["id"]
                    ):
                        await self._close(conn, "revoked", 4401)
                        return "revoked"
        finally:
            if receiver is not None:
                receiver.cancel()
        return "closed"

    async def _handle(self, conn: _Connection, frame: Any) -> None:
        if isinstance(frame, proto.Heartbeat):
            await run_in_threadpool(self.service.touch, conn.device["id"])
        elif isinstance(frame, proto.Bye):
            conn.closing = True
            await conn.websocket.close(code=1000)
        elif isinstance(frame, proto.Hello):
            raise proto.FrameError("already_authenticated", "hello")
        elif isinstance(frame, proto.Result):
            self._on_result(conn, frame)
        elif isinstance(frame, proto.FileBegin):
            self._on_file_begin(conn, frame)
        elif isinstance(frame, proto.FileChunk):
            self._on_file_chunk(conn, frame)
        elif isinstance(frame, proto.FileEnd):
            self._on_file_end(conn, frame)

    # ---- results and files ------------------------------------------------------------
    def _pending(self, conn: _Connection, command_id: str, type_name: str) -> _Pending:
        with conn.lock:
            pending = conn.pending.get(command_id)
        if pending is None:
            raise proto.FrameError("unknown_command_id", type_name)
        return pending

    def _fail_pending(
        self,
        conn: _Connection,
        command_id: str,
        pending: _Pending,
        envelope: dict[str, Any],
    ) -> None:
        if pending.file is not None:
            pending.file.abort()
            pending.file = None
        with conn.lock:
            conn.pending.pop(command_id, None)
        if not pending.future.done():
            pending.future.set_result(envelope)

    def _on_file_begin(self, conn: _Connection, frame: proto.FileBegin) -> None:
        pending = self._pending(conn, frame.id, "file_begin")
        if pending.command != "export_document" or pending.file is not None:
            raise proto.FrameError("file_not_expected", "file_begin")
        if not proto.FILE_NAME_RE.match(frame.name) or frame.size > self.max_file_bytes:
            self._fail_pending(
                conn,
                frame.id,
                pending,
                _failure(
                    ErrorCode.EXPORT_FAILED,
                    "The bridge file was refused.",
                    reason="file_refused",
                ),
            )
            raise proto.FrameError("file_refused", "file_begin")
        folder = self.cache / conn.session_id
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{uuid.uuid4().hex[:12]}_{frame.name}"
        pending.file = _Incoming(
            frame.name, frame.size, frame.sha256, path, path.open("wb")
        )

    def _on_file_chunk(self, conn: _Connection, frame: proto.FileChunk) -> None:
        pending = self._pending(conn, frame.id, "file_chunk")
        incoming = pending.file
        if incoming is None or frame.seq != incoming.next_seq:
            raise proto.FrameError("file_out_of_order", "file_chunk")
        try:
            data = base64.b64decode(frame.data, validate=True)
        except (binascii.Error, ValueError):
            data = None
        if (
            data is None
            or len(data) > proto.CHUNK_BYTES
            or incoming.received + len(data) > incoming.size
        ):
            self._fail_pending(
                conn,
                frame.id,
                pending,
                _failure(
                    ErrorCode.EXPORT_FAILED,
                    "The bridge file was invalid.",
                    reason="file_invalid",
                ),
            )
            raise proto.FrameError("file_invalid", "file_chunk")
        incoming.handle.write(data)
        incoming.digest.update(data)
        incoming.received += len(data)
        incoming.next_seq += 1

    def _on_file_end(self, conn: _Connection, frame: proto.FileEnd) -> None:
        pending = self._pending(conn, frame.id, "file_end")
        incoming = pending.file
        if incoming is None:
            raise proto.FrameError("file_not_expected", "file_end")
        incoming.handle.close()
        if (
            incoming.received != incoming.size
            or incoming.digest.hexdigest() != incoming.sha256
        ):
            self._fail_pending(
                conn,
                frame.id,
                pending,
                _failure(
                    ErrorCode.EXPORT_FAILED,
                    "The file from the bridge did not match its size or hash.",
                    reason="file_mismatch",
                ),
            )
            return
        incoming.complete = True

    def _on_result(self, conn: _Connection, frame: proto.Result) -> None:
        pending = self._pending(conn, frame.id, "result")
        with conn.lock:
            conn.pending.pop(frame.id, None)
        try:
            envelope = ResultEnvelope[dict[str, Any]].model_validate(frame.envelope)
        except ValueError:
            if pending.file is not None:
                pending.file.abort()
            pending.future.set_result(
                _failure(
                    ErrorCode.CAD_PROCESS_FAILED, "The bridge sent an invalid result."
                )
            )
            return
        data = dict(envelope.data) if envelope.data is not None else None
        incoming, pending.file = pending.file, None
        if data is not None:
            data.pop(
                "file", None
            )  # a remote result may never name a path on this server
            transferred = data.pop("file_transferred", False)
            if (
                incoming is not None
                and envelope.ok
                and transferred
                and incoming.complete
            ):
                claimed = data.get("sha256")
                if claimed is not None and claimed != incoming.sha256:
                    incoming.path.unlink(missing_ok=True)
                    pending.future.set_result(
                        _failure(
                            ErrorCode.EXPORT_FAILED,
                            "The bridge file hash did not match its result.",
                            reason="file_mismatch",
                        )
                    )
                    return
                data["file"] = incoming.path.as_posix()
                data["size_bytes"], data["sha256"] = incoming.size, incoming.sha256
            elif transferred:
                if incoming is not None:
                    incoming.abort()
                pending.future.set_result(
                    _failure(
                        ErrorCode.EXPORT_FAILED,
                        "The bridge did not deliver the exported file.",
                        reason="file_missing",
                    )
                )
                return
        if (
            incoming is not None
            and incoming.path.exists()
            and "file" not in (data or {})
        ):
            incoming.abort()
        pending.future.set_result(
            envelope.model_copy(update={"data": data}).model_dump(mode="json")
        )

    # ---- teardown ---------------------------------------------------------------------
    async def _finish(self, conn: _Connection, reason: str) -> None:
        with self._lock:
            if self._connections.get(conn.device["id"]) is conn:
                del self._connections[conn.device["id"]]
        with conn.lock:
            items = list(conn.pending.items())
            conn.pending.clear()
        for _, pending in items:
            if pending.file is not None:
                pending.file.abort()
            if not pending.future.done():
                pending.future.set_result(
                    _failure(
                        ErrorCode.SESSION_UNAVAILABLE,
                        "The CAD bridge disconnected.",
                        reason=reason,
                    )
                )
        await run_in_threadpool(
            self.service.end_session,
            conn.session_id,
            conn.user_id,
            conn.device["id"],
            conn.end_reason or reason,
        )

    async def revoke(self, device_id: str) -> None:
        """Close a live connection of a device that was just revoked (code 4401)."""
        with self._lock:
            conn = self._connections.get(device_id)
        if conn is not None:  # the socket belongs to the loop it was accepted on
            await asyncio.wrap_future(
                asyncio.run_coroutine_threadsafe(
                    self._close(conn, "revoked", 4401), conn.loop
                )
            )

    def close_all(self) -> None:
        with self._lock:
            conns = list(self._connections.values())
        for conn in conns:
            try:
                asyncio.run_coroutine_threadsafe(
                    self._close(conn, "server_stopping", 1001), conn.loop
                ).result(timeout=2)
            except Exception:  # noqa: BLE001 - shutting down
                continue

    # ---- calls from job workers (synchronous) -----------------------------------------
    def call(
        self,
        device_id: str,
        user_id: str,
        project_id: str,
        command: str,
        body: dict[str, Any],
        timeout: float,
    ) -> dict[str, Any]:
        """Run one command on the device and return the bridge's C1 envelope as a dict (file transferred and verified).

        Never raises for a bridge-side failure: that is a failed envelope. Raises ``CADError`` only when the
        device is not this user's or not connected.
        """
        with self._lock:
            conn = self._connections.get(device_id)
        if conn is None:
            raise CADError(
                ErrorCode.SESSION_UNAVAILABLE,
                "Your CAD bridge is offline. Start it on your computer and try again.",
                retryable=True,
                details={"reason": "bridge_offline"},
            )
        if conn.user_id != user_id:
            self.service.denied(user_id, device_id, "not_owner")
            raise CADError(
                ErrorCode.PERMISSION_DENIED,
                "That bridge belongs to another user.",
                details={"reason": "bridge_owner"},
            )
        command_id = "cmd_" + uuid.uuid4().hex[:24]
        try:
            grant = proto.sign_grant(
                conn.key,
                session_id=conn.session_id,
                user_id=user_id,
                project_id=project_id,
                command=command,
                body=body,
            )
        except ValueError:
            return _failure(
                ErrorCode.INVALID_PARAMETERS, "A document name is not valid."
            )
        pending = _Pending(command)
        with conn.lock:
            if len(conn.pending) >= self.max_pending:
                return _failure(
                    ErrorCode.RATE_LIMITED,
                    "The bridge is busy.",
                    reason="too_many_pending",
                )
            conn.pending[command_id] = pending
        frame = proto.Command(id=command_id, grant=grant, command=command, body=body)
        try:
            asyncio.run_coroutine_threadsafe(conn.send(frame), conn.loop).result(
                timeout=10
            )
        except Exception:  # noqa: BLE001 - the socket died while sending
            with conn.lock:
                conn.pending.pop(command_id, None)
            raise CADError(
                ErrorCode.SESSION_UNAVAILABLE,
                "Your CAD bridge disconnected.",
                retryable=True,
                details={"reason": "bridge_offline"},
            ) from None
        return self._wait(conn, command_id, pending, timeout)

    def _wait(
        self, conn: _Connection, command_id: str, pending: _Pending, timeout: float
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        token = current_token()
        stop: str | None = None
        while True:
            try:
                answer = pending.future.result(timeout=0.1)
                _note_process_left(answer, token)
                return answer
            except concurrent.futures.TimeoutError:
                pass
            if stop is None:
                reason = token.stop_reason() if token is not None else None
                if reason is None and time.monotonic() >= deadline:
                    reason = "timeout"
                if reason is None:
                    continue
                stop = reason  # ask the bridge to stop, then give it a moment to answer
                deadline = time.monotonic() + CANCEL_GRACE_SECONDS
                try:
                    asyncio.run_coroutine_threadsafe(
                        conn.send(proto.Cancel(id=command_id)), conn.loop
                    ).result(timeout=5)
                except Exception:  # noqa: BLE001
                    pass
                continue
            if time.monotonic() < deadline:
                continue
            with conn.lock:
                conn.pending.pop(command_id, None)
            if pending.file is not None:
                pending.file.abort()
            if stop == "cancelled":
                return _failure(
                    ErrorCode.EXECUTION_FAILED,
                    "The run was cancelled.",
                    reason="cancelled",
                )
            return (
                ResultEnvelope[dict[str, Any]]
                .fail(
                    ErrorCode.EXECUTION_TIMEOUT,
                    "The CAD bridge did not answer in time.",
                    details={"reason": "bridge_timeout"},
                )
                .model_dump(mode="json")
            )
