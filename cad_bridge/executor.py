"""Runs granted commands on the local adapter (F19). No network code here.

A command is accepted only when its grant is genuine (HMAC with this session's key), fresh, unused, for this
session and command, and names exactly the documents the body names. Documents live in one folder per project, so a
grant for project A can never touch project B's files. The adapter is called through its typed C7 methods only.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from cad_adapters.base import (
    AdapterConfig,
    CADAdapter,
    DocumentRef,
    ExportRequest,
    OperationRequest,
)
from common import bridge_protocol as proto
from common.cancellation import CancelToken, use_token
from common.errors import CADError, ErrorCode
from common.logging import get_logger
from common.names import RESERVED_NAMES
from common.results import ResultEnvelope

log = get_logger(__name__)
# The folder the bridge works in is named after the project id of a signed grant: the C4 prefix is required (or the internal
# "probe"), and Windows device names are refused (F30-05).
PROJECT_FOLDER_RE = re.compile(r"^(proj_[A-Za-z0-9_-]{1,59}|probe)$")
OPERATION_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
PRIVATE_KEYS = frozenset(
    {
        "path",
        "file",
        "storage_key",
        "directory",
        "working_path",
        "document_path",
        "log_file",
    }
)
AdapterFactory = Callable[[str], CADAdapter]  # project id -> a new, unconnected adapter


def _scrub(value: Any) -> Any:
    """Paths on this computer never leave it (except the exported file, which is streamed)."""
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items() if k not in PRIVATE_KEYS}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


@dataclass
class Outcome:
    envelope: dict[str, Any]
    file: Path | None = None
    file_name: str = ""
    sha256: str = ""


def _fail(code: ErrorCode, message: str, **details: Any) -> Outcome:
    return Outcome(
        ResultEnvelope[dict[str, Any]]
        .fail(code, message, details=details)
        .model_dump(mode="json")
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class BridgeExecutor:
    def __init__(
        self,
        workspace: Path,
        adapter_factory: AdapterFactory,
        *,
        timeout_seconds: float = 120.0,
        max_file_bytes: int = proto.MAX_FILE_BYTES,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.workspace = workspace.resolve()
        self.factory, self.timeout_seconds, self.max_file_bytes, self.clock = (
            adapter_factory,
            timeout_seconds,
            max_file_bytes,
            clock,
        )
        self._adapters: dict[str, CADAdapter] = {}
        self._run_lock = threading.Lock()  # one command at a time on the CAD
        self._state_lock = threading.Lock()
        self._session_id: str | None = None
        self._key: str | None = None
        self._nonces: dict[str, int] = {}

    # ---- session ----------------------------------------------------------------------
    def bind(
        self, session_id: str, grant_key: str, max_file_bytes: int | None = None
    ) -> None:
        """New connection: new key, no nonces carried over."""
        with self._state_lock:
            self._session_id, self._key, self._nonces = session_id, grant_key, {}
            if max_file_bytes:
                self.max_file_bytes = min(self.max_file_bytes, max_file_bytes)

    def describe(self) -> dict[str, Any]:
        """CAD version and operations for ``hello``. Never raises: a missing CAD is reported as ``None``."""
        try:
            adapter = self._adapter("probe")
            report = adapter.get_capabilities()
            if report.ok and report.data is not None:
                return {
                    "adapter_id": adapter.adapter_id,
                    "cad_version": report.data.cad_version,
                    "operations": sorted(
                        o
                        for o, level in report.data.operations.items()
                        if level != "unsupported"
                    ),
                }
        except Exception:  # noqa: BLE001 - hello must still go out
            log.warning("capability probe failed", exc_info=True)
        return {
            "adapter_id": getattr(self.factory("probe"), "adapter_id", "unknown"),
            "cad_version": None,
            "operations": [],
        }

    # ---- adapters ---------------------------------------------------------------------
    def _adapter(self, project_id: str) -> CADAdapter:
        with self._state_lock:
            adapter = self._adapters.get(project_id)
            if adapter is not None:
                return adapter
            adapter = self.factory(project_id)
            folder = self.workspace / project_id
            folder.mkdir(parents=True, exist_ok=True)
            opened = adapter.connect(
                AdapterConfig(
                    workspace_root=str(folder), timeout_seconds=self.timeout_seconds
                )
            )
            if not opened.ok:
                code = (
                    opened.error.code if opened.error else ErrorCode.SESSION_UNAVAILABLE
                )
                raise CADError(
                    code,
                    opened.error.message
                    if opened.error
                    else "The CAD could not start.",
                    retryable=opened.error.retryable if opened.error else None,
                )
            self._adapters[project_id] = adapter
            return adapter

    def close(self) -> None:
        with self._state_lock:
            adapters, self._adapters = list(self._adapters.values()), {}
        for adapter in adapters:
            try:
                adapter.disconnect()
            except Exception:  # noqa: BLE001
                log.warning("adapter disconnect failed", exc_info=True)

    # ---- one command ------------------------------------------------------------------
    def execute(self, frame: proto.Command, token: CancelToken) -> Outcome:
        """Verify the grant, then call the adapter. Never raises."""
        try:
            with self._state_lock:
                key, session_id = self._key, self._session_id
                if key is None or session_id is None:
                    return _fail(
                        ErrorCode.PERMISSION_DENIED, "No session.", reason="no_session"
                    )
                try:
                    proto.verify_grant(
                        key,
                        frame.grant,
                        session_id=session_id,
                        command=frame.command,
                        body=frame.body,
                        seen_nonces=self._nonces,
                        now=self.clock(),
                    )
                except proto.GrantError as exc:
                    log.warning("bridge command refused", extra={"reason": exc.reason})
                    return _fail(
                        ErrorCode.PERMISSION_DENIED,
                        "The command was not permitted.",
                        reason=exc.reason,
                    )
            with self._run_lock, use_token(token):
                if token.stop_reason():
                    return _fail(
                        ErrorCode.EXECUTION_FAILED,
                        "The run was cancelled.",
                        reason="cancelled",
                    )
                return self._dispatch(frame.grant.project_id, frame.command, frame.body)
        except CADError as exc:
            return Outcome(
                ResultEnvelope[dict[str, Any]].from_error(exc).model_dump(mode="json")
            )
        except Exception:  # noqa: BLE001 - one bad command must not stop the bridge; the cause stays in this log
            log.exception("bridge command failed")
            return _fail(
                ErrorCode.INTERNAL_ERROR, "The bridge could not run the command."
            )

    def _dispatch(self, project_id: str, command: str, body: dict[str, Any]) -> Outcome:
        if (
            not PROJECT_FOLDER_RE.match(project_id)
            or project_id.lower() in RESERVED_NAMES
        ):  # F30-05
            return _fail(
                ErrorCode.INVALID_PARAMETERS,
                "The project id is not valid.",
                reason="project_id",
            )
        adapter = self._adapter(project_id)
        try:
            if command == "connect":
                return Outcome(
                    ResultEnvelope[dict[str, Any]]
                    .ok_result({"connected": True, "adapter_id": adapter.adapter_id})
                    .model_dump(mode="json")
                )
            if command == "health_check":
                result = adapter.health_check()
            elif command == "get_capabilities":
                result = adapter.get_capabilities()
            elif command == "inspect_document":
                result = adapter.inspect_document(DocumentRef.model_validate(body))
            elif command == "validate_document":
                result = adapter.validate_document(DocumentRef.model_validate(body))
            elif command == "execute_operation":
                request = OperationRequest.model_validate(body)
                if not OPERATION_RE.match(request.operation):
                    return _fail(
                        ErrorCode.UNKNOWN_OPERATION, "That operation name is not valid."
                    )
                result = adapter.execute_operation(request)
            elif command == "export_document":
                return self._export(adapter, ExportRequest.model_validate(body))
            else:
                return _fail(
                    ErrorCode.UNKNOWN_OPERATION, "That command is not supported."
                )
        except ValidationError:
            return _fail(ErrorCode.INVALID_PARAMETERS, "The command body is not valid.")
        return Outcome(_scrub(result.model_dump(mode="json")))

    def _export(self, adapter: CADAdapter, request: ExportRequest) -> Outcome:
        result = adapter.export_document(request)
        envelope = (
            _scrub(result.model_dump(mode="json"))
            if not result.ok
            else result.model_dump(mode="json")
        )
        if not result.ok or result.data is None:
            return Outcome(envelope)
        raw = result.data.get("file")
        path = Path(raw) if isinstance(raw, str) and "://" not in raw else None
        if path is None or not path.is_file():
            data = _scrub(result.data)
            return Outcome(
                {**envelope, "data": data}
            )  # nothing to send (simulated adapter): the server decides
        size = path.stat().st_size
        if size > self.max_file_bytes:
            return _fail(
                ErrorCode.EXPORT_FAILED,
                "The exported file is too large to send.",
                reason="file_too_large",
            )
        name = f"{request.document.name}{path.suffix}"
        if not proto.FILE_NAME_RE.match(name):
            return _fail(
                ErrorCode.EXPORT_FAILED, "The exported file name is not valid."
            )
        digest = sha256_file(path)
        data = {
            **_scrub(result.data),
            "file_transferred": True,
            "sha256": digest,
            "size_bytes": size,
        }
        return Outcome(
            {**envelope, "data": data}, file=path, file_name=name, sha256=digest
        )
