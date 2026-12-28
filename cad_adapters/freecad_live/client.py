"""The app's side of the live view socket (F57, CONTRACTS C23).

The live view is off until ``CADSTUDIO_LIVE_HOME`` names the folder shared with the add-on (owner's condition, D-070).
``LiveWindow`` then finds the FreeCAD window through ``session.json`` in it (port and token, written by the add-on at
every start) and exchanges one JSON line per message over 127.0.0.1. Answers are untrusted until they pass
the models below. Neither the token nor a path is ever logged or put in a message for the user.
"""

from __future__ import annotations

import json
import os
import socket
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from cad_engine.executor.runtime_files import runtime_digest
from common.cancellation import current_token
from common.errors import CADError, ErrorCode
from common.results import Warning

PROTOCOL_VERSION = 1
MAX_LINE_BYTES = 1024 * 1024
HOME_ENV = "CADSTUDIO_LIVE_HOME"
HELLO_SECONDS = 5.0
BUSY_WAIT_SECONDS = 30.0  # how long a run waits for FreeCAD to finish another one
_POLL_SECONDS = 0.1
START_TEXT = "Start FreeCAD with the CAD Studio Live add-on."
OFF_TEXT = (
    f"The live view is not switched on for this server. Set {HOME_ENV} to switch it on."
)
REINSTALL_TEXT = (
    "The CAD Studio Live add-on in FreeCAD is from another version of this app and must be reinstalled. "
    "Close FreeCAD. Run the install script again: python scripts/install_freecad_addon.py. Then start FreeCAD."
)
PATH_TEXT = f"{HOME_ENV} must be a full path, such as /home/you/CADStudioLive."


class _Session(BaseModel):
    """The session file."""

    model_config = ConfigDict(extra="forbid")

    v: int
    port: int = Field(ge=1, le=65535)
    token: str = Field(min_length=16, max_length=200)


class LiveError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str = Field(max_length=300)
    details: dict[str, Any] = Field(default_factory=dict)


class LiveAnswer(BaseModel):
    """One answer of the add-on (C23)."""

    model_config = ConfigDict(extra="forbid")

    v: int
    ok: bool
    data: dict[str, Any] | None
    error: LiveError | None
    warnings: list[Warning] = Field(default_factory=list)


class LiveFile(BaseModel):
    """The copy the add-on saved: a bare name, never a path."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")
    size_bytes: int = Field(ge=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class StepData(BaseModel):
    """``data`` of a drawn step. ``result`` is what the registered handler returned (C13)."""

    model_config = ConfigDict(extra="forbid")

    result: dict[str, Any]
    object_count: int = Field(ge=0)
    file: LiveFile


class ShownData(BaseModel):
    """``data`` of ``show_revision``: where the person sees the revision, and why not in the old tab (D-077)."""

    model_config = ConfigDict(extra="forbid")

    shown: Literal["same_tab", "new_tab", "already_open"]
    reason: (
        Literal[
            "not_open",
            "being_edited",
            "changed_by_hand",
            "change_failed",
            "result_differs",
        ]
        | None
    )


def live_enabled() -> bool:
    """Did the person who runs this server switch the live view on? There is no default folder on purpose."""
    return bool(os.environ.get(HOME_ENV, "").strip())


def live_home() -> Path:
    """The folder shared with the add-on. ``SESSION_UNAVAILABLE`` while the setting is missing or not a full path."""
    if not live_enabled():
        raise _unavailable(OFF_TEXT, reason="live_view_off")
    home = Path(os.environ[HOME_ENV].strip()).expanduser()
    if not home.is_absolute():
        raise _unavailable(PATH_TEXT, reason="live_home_invalid")
    return home


def runtime_sha256() -> str:
    """Digest of the app's own handler files; the add-on must have the same ones."""
    return runtime_digest()


def _unavailable(message: str = START_TEXT, **details: Any) -> CADError:
    return CADError(ErrorCode.SESSION_UNAVAILABLE, message, details=details)


def _cancelled() -> CADError:
    return CADError(
        ErrorCode.EXECUTION_FAILED,
        "The operation was cancelled.",
        details={"reason": "cancelled"},
    )


def check_stop() -> None:
    """Raise when the job was cancelled or ran out of time."""
    token = current_token()
    reason = token.stop_reason() if token is not None else None
    if reason == "cancelled":
        raise _cancelled()
    if reason == "timeout":
        raise CADError(
            ErrorCode.EXECUTION_TIMEOUT, "The job ran out of time and was stopped."
        )


class _Link:
    """One authenticated connection."""

    def __init__(self, sock: socket.socket) -> None:
        self._sock = sock
        self._sock.settimeout(_POLL_SECONDS)
        self._buffer = b""
        self.hello: LiveAnswer | None = None  # what the window said about itself

    def _send(self, message: dict[str, Any]) -> None:
        line = json.dumps({"v": PROTOCOL_VERSION, **message}).encode("utf-8") + b"\n"
        if len(line) > MAX_LINE_BYTES:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS, "The step is too large to send."
            )
        try:
            self._sock.sendall(line)
        except OSError as exc:
            raise _unavailable("The connection to FreeCAD was lost.") from exc

    def _line(self, deadline: float, timeout: float, stoppable: bool) -> bytes:
        while b"\n" not in self._buffer:
            if stoppable:
                check_stop()
            if time.monotonic() >= deadline:
                raise CADError(
                    ErrorCode.EXECUTION_TIMEOUT,
                    f"FreeCAD did not answer within {timeout:g} s.",
                )
            if len(self._buffer) > MAX_LINE_BYTES:
                raise CADError(
                    ErrorCode.CAD_PROCESS_FAILED,
                    "FreeCAD sent an answer that is too large.",
                )
            try:
                chunk = self._sock.recv(65536)
            except TimeoutError:
                continue
            except OSError as exc:
                raise _unavailable("The connection to FreeCAD was lost.") from exc
            if not chunk:
                raise _unavailable("The connection to FreeCAD was lost.")
            self._buffer += chunk
        line, _, self._buffer = self._buffer.partition(b"\n")
        return line

    def call(
        self, message: dict[str, Any], timeout: float, *, stoppable: bool = True
    ) -> LiveAnswer:
        """Send one message and return the answer; a refusal is raised as ``CADError`` with its C2 code."""
        deadline = time.monotonic() + timeout
        self._send(message)
        line = self._line(deadline, timeout, stoppable)
        try:
            answer = LiveAnswer.model_validate_json(line)
        except ValidationError as exc:
            raise CADError(
                ErrorCode.CAD_PROCESS_FAILED, "FreeCAD did not return a valid answer."
            ) from exc
        if answer.v != PROTOCOL_VERSION or answer.ok != (answer.error is None):
            raise CADError(
                ErrorCode.CAD_PROCESS_FAILED, "FreeCAD did not return a valid answer."
            )
        if answer.error is not None:
            known = answer.error.code in {c.value for c in ErrorCode}
            raise CADError(
                ErrorCode(answer.error.code) if known else ErrorCode.EXECUTION_FAILED,
                answer.error.message,
                details=answer.error.details,
            )
        return answer


class LiveWindow:
    """The FreeCAD window of this user on this computer, if one is running with the add-on."""

    def __init__(self, home: Path | None = None) -> None:
        self._home = home

    @property
    def home(self) -> Path:
        return self._home or live_home()

    @property
    def documents(self) -> Path:
        return self.home / "documents"

    def _session(self) -> _Session:
        home = self.home
        try:
            with (home / "session.json").open("rb") as handle:
                return _Session.model_validate_json(handle.read(4096))
        except (OSError, ValidationError) as exc:
            raise _unavailable() from exc

    @contextmanager
    def _open(self, timeout: float) -> Iterator[_Link]:
        session = self._session()
        try:
            sock = socket.create_connection(("127.0.0.1", session.port), timeout)
        except OSError as exc:
            raise _unavailable() from exc
        with sock:
            link = _Link(sock)
            try:
                link.hello = link.call(
                    {
                        "type": "hello",
                        "token": session.token,
                        "runtime_sha256": runtime_sha256(),
                    },
                    timeout,
                )
            except CADError as exc:
                if exc.code == ErrorCode.EXECUTION_TIMEOUT:
                    raise _unavailable(
                        "FreeCAD is open but does not answer. It may be busy or show a dialog."
                    ) from exc
                if exc.code == ErrorCode.CAD_VERSION_UNSUPPORTED:
                    # The app says it itself: an old add-on can only send the text it was installed with (D-087).
                    raise CADError(exc.code, REINSTALL_TEXT) from exc
                raise
            yield link

    @contextmanager
    def link(self) -> Iterator[_Link]:
        """An authenticated connection. Waits while FreeCAD serves another client."""
        deadline = time.monotonic() + BUSY_WAIT_SECONDS
        while True:
            check_stop()
            manager = self._open(HELLO_SECONDS)
            try:
                link = manager.__enter__()
            except CADError as exc:
                if exc.code != ErrorCode.RATE_LIMITED or time.monotonic() >= deadline:
                    raise
                time.sleep(_POLL_SECONDS)
                continue
            break
        try:
            yield link
        finally:
            manager.__exit__(None, None, None)

    def hello(self) -> dict[str, Any]:
        """Ask the window for its versions. ``CADError`` says why it cannot be used."""
        with self.link() as link:
            return (link.hello.data if link.hello else None) or {}

    def status(self, timeout: float = 1.0) -> tuple[bool, str | None]:
        """``(available, reason)`` for ``GET /adapters``. Quick; never raises."""
        try:
            with self._open(timeout):
                return True, None
        except CADError as exc:
            # Busy means that it is there: a run waits for its turn.
            return (
                (True, None)
                if exc.code == ErrorCode.RATE_LIMITED
                else (False, exc.message)
            )

    def begin(self, link: _Link, run_id: str) -> None:
        """Open a new document for ``run_id``; waits while another plan is being drawn."""
        self.when_free(link, {"type": "begin_run", "run_id": run_id}, HELLO_SECONDS * 2)

    def when_free(
        self, link: _Link, message: dict[str, Any], timeout: float
    ) -> LiveAnswer:
        """Send ``message``; while the window is busy with something else, wait and send it again."""
        deadline = time.monotonic() + BUSY_WAIT_SECONDS
        while True:
            try:
                return link.call(message, timeout)
            except CADError as exc:
                if exc.code != ErrorCode.RATE_LIMITED or time.monotonic() >= deadline:
                    raise
            time.sleep(_POLL_SECONDS)

    def cancel(self, link: _Link, run_id: str) -> None:
        """Tell the window to stop the run. The window answers when it can; nobody waits for it."""
        try:
            link._send({"type": "cancel", "run_id": run_id})
        except CADError:
            pass
