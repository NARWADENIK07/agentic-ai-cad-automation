"""CAD bridge protocol C16 (F19): frames, allowlists and command grants.

Pure Python plus Pydantic: no web framework, no CAD library, no database. Shared by the backend
(``backend/app/bridge``) and the bridge process (``cad_bridge``), which must not import each other.

Every frame is one JSON text message ``{"v": 1, "type": <name>, ...}`` of at most ``MAX_FRAME_BYTES``.
A frame whose ``type`` is not in the allowlist of its direction is rejected, never interpreted.
Lengths in command bodies follow C3 (mm); results are C1 envelopes.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

PROTOCOL_VERSION: Final = 1
SUPPORTED_VERSIONS: Final = (1,)
MAX_FRAME_BYTES: Final = 1024 * 1024  # authenticated sockets
MAX_HELLO_BYTES: Final = 4 * 1024  # a socket that has not authenticated yet
CHUNK_BYTES: Final = 256 * 1024  # raw bytes per file chunk (base64 grows it by a third)
MAX_FILE_BYTES: Final = 50 * 1024 * 1024
GRANT_TTL_SECONDS: Final = 120
GRANT_SKEW_SECONDS: Final = 30
HEARTBEAT_SECONDS: Final = 10.0

# The only commands a server may send; each maps to one typed adapter method on the bridge (C7).
COMMANDS: Final = (
    "connect",
    "health_check",
    "get_capabilities",
    "inspect_document",
    "execute_operation",
    "validate_document",
    "export_document",
)
NAME_RE: Final = re.compile(
    r"^[A-Za-z0-9_-]{1,80}$"
)  # a bare document name, as ``DocumentRef``
SCOPE_ID_RE: Final = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # project and user ids
FILE_NAME_RE: Final = re.compile(r"^[A-Za-z0-9_-]{1,80}\.[A-Za-z0-9]{1,8}$")


class _Frame(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    v: Literal[1] = 1


# ---- bridge -> server --------------------------------------------------------------------
class Hello(_Frame):
    """First frame of a connection. The device secret travels here, never in the URL."""

    type: Literal["hello"] = "hello"
    device_secret: str = Field(min_length=16, max_length=200)
    bridge_version: str = Field(max_length=40)
    protocol_versions: list[int] = Field(min_length=1, max_length=8)
    adapter_id: str = Field(max_length=40)
    cad_version: str | None = Field(default=None, max_length=80)
    operations: list[str] = Field(default_factory=list, max_length=64)


class Result(_Frame):
    type: Literal["result"] = "result"
    id: str = Field(max_length=64)
    envelope: dict[str, Any]  # C1


class FileBegin(_Frame):
    type: Literal["file_begin"] = "file_begin"
    id: str = Field(max_length=64)
    name: str = Field(max_length=100)
    size: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class FileChunk(_Frame):
    type: Literal["file_chunk"] = "file_chunk"
    id: str = Field(max_length=64)
    seq: int = Field(ge=0)
    data: str  # base64


class FileEnd(_Frame):
    type: Literal["file_end"] = "file_end"
    id: str = Field(max_length=64)


class Heartbeat(_Frame):
    type: Literal["heartbeat"] = "heartbeat"


class Bye(_Frame):
    type: Literal["bye"] = "bye"


# ---- server -> bridge --------------------------------------------------------------------
class Welcome(_Frame):
    type: Literal["welcome"] = "welcome"
    session_id: str
    grant_key: str  # base64url, 32 random bytes, valid for this session only
    heartbeat_seconds: float
    max_frame_bytes: int
    max_file_bytes: int
    server_time: int


class Grant(BaseModel):
    """What the server allows for one command. ``mac`` covers every other field."""

    model_config = ConfigDict(extra="forbid", strict=True)
    session_id: str = Field(max_length=64)
    user_id: str = Field(max_length=64)
    project_id: str = Field(max_length=64)
    command: str = Field(max_length=40)
    documents: list[str] = Field(default_factory=list, max_length=8)
    nonce: str = Field(min_length=16, max_length=64)
    exp: int
    mac: str = Field(max_length=64)


class Command(_Frame):
    type: Literal["command"] = "command"
    id: str = Field(max_length=64)
    grant: Grant
    command: str = Field(max_length=40)
    body: dict[str, Any] = Field(default_factory=dict)


class Cancel(_Frame):
    type: Literal["cancel"] = "cancel"
    id: str = Field(max_length=64)


class Revoked(_Frame):
    type: Literal["revoked"] = "revoked"
    reason: str = Field(max_length=80)


class ErrorFrame(_Frame):
    type: Literal["error"] = "error"
    code: str
    message: str = Field(max_length=300)


BridgeFrame = Annotated[
    Hello | Result | FileBegin | FileChunk | FileEnd | Heartbeat | Bye,
    Field(discriminator="type"),
]
ServerFrame = Annotated[
    Welcome | Command | Cancel | Revoked | ErrorFrame, Field(discriminator="type")
]
BRIDGE_TYPES: Final = frozenset(
    {"hello", "result", "file_begin", "file_chunk", "file_end", "heartbeat", "bye"}
)
SERVER_TYPES: Final = frozenset({"welcome", "command", "cancel", "revoked", "error"})
_BRIDGE = TypeAdapter(BridgeFrame)
_SERVER = TypeAdapter(ServerFrame)


class FrameError(ValueError):
    """A frame that must be rejected. ``reason`` is short and safe to log; it never holds frame content."""

    def __init__(self, reason: str, type_name: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.type_name = type_name[:40]


def _parse(
    adapter: TypeAdapter[Any], allowed: frozenset[str], raw: str | bytes, limit: int
) -> Any:
    size = len(raw)
    if size > limit:
        raise FrameError("frame_too_large")
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise FrameError("bad_json") from None
    if not isinstance(data, dict):
        raise FrameError("not_an_object")
    type_name = data.get("type")
    if not isinstance(type_name, str):
        raise FrameError("missing_type")
    if type_name not in allowed:
        raise FrameError("type_not_allowed", type_name)
    try:
        return adapter.validate_python(data)
    except ValidationError:
        raise FrameError("schema_invalid", type_name) from None


def parse_bridge_frame(raw: str | bytes, limit: int = MAX_FRAME_BYTES) -> Any:
    """Frame sent by the bridge. Raises ``FrameError`` for anything outside the allowlist or schema."""
    return _parse(_BRIDGE, BRIDGE_TYPES, raw, limit)


def parse_server_frame(raw: str | bytes, limit: int = MAX_FRAME_BYTES) -> Any:
    """Frame sent by the server (parsed on the bridge)."""
    return _parse(_SERVER, SERVER_TYPES, raw, limit)


def dump(frame: BaseModel) -> str:
    return frame.model_dump_json(exclude_none=False)


# ---- grants ------------------------------------------------------------------------------
def new_grant_key() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()


def _mac(key: str, grant: dict[str, Any]) -> str:
    payload = json.dumps(
        {k: grant[k] for k in sorted(grant) if k != "mac"},
        separators=(",", ":"),
        sort_keys=True,
    )
    return hmac.new(
        base64.urlsafe_b64decode(key.encode()), payload.encode(), hashlib.sha256
    ).hexdigest()


def documents_in(command: str, body: dict[str, Any]) -> list[str]:
    """Every document name a command body refers to (sorted, unique). Raises ``ValueError`` on a bad shape."""
    names: set[str] = set()

    def take(value: Any) -> None:
        if value is None:
            return
        if not isinstance(value, str) or not NAME_RE.match(value):
            raise ValueError("bad_document_name")
        names.add(value)

    if command == "execute_operation":
        source = body.get("source")
        if source is not None:
            if not isinstance(source, dict):
                raise ValueError("bad_document_name")
            take(source.get("name"))
        take(body.get("target_name"))
    elif command in ("inspect_document", "validate_document"):
        take(body.get("name"))
    elif command == "export_document":
        document = body.get("document")
        if not isinstance(document, dict):
            raise ValueError("bad_document_name")
        take(document.get("name"))
    return sorted(names)


def sign_grant(
    key: str,
    *,
    session_id: str,
    user_id: str,
    project_id: str,
    command: str,
    body: dict[str, Any],
    now: float | None = None,
    ttl_seconds: int = GRANT_TTL_SECONDS,
) -> Grant:
    """Grant for exactly this command and the documents its body names. Raises ``ValueError`` for a bad body."""
    fields: dict[str, Any] = {
        "session_id": session_id,
        "user_id": user_id,
        "project_id": project_id,
        "command": command,
        "documents": documents_in(command, body),
        "nonce": secrets.token_hex(16),
        "exp": int((now if now is not None else time.time()) + ttl_seconds),
    }
    return Grant(**fields, mac=_mac(key, fields))


class GrantError(ValueError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def verify_grant(
    key: str,
    grant: Grant,
    *,
    session_id: str,
    command: str,
    body: dict[str, Any],
    seen_nonces: dict[str, int],
    now: float | None = None,
) -> None:
    """Raise ``GrantError`` unless the grant is genuine, fresh, unused, for this session, command and documents.

    ``seen_nonces`` maps nonce -> expiry and is updated here (and pruned) so a replayed grant fails.
    """
    moment = now if now is not None else time.time()
    data = grant.model_dump()
    if not hmac.compare_digest(_mac(key, data), grant.mac):
        raise GrantError("bad_mac")
    if grant.session_id != session_id:
        raise GrantError("wrong_session")
    if (
        grant.exp + GRANT_SKEW_SECONDS < moment
        or grant.exp - GRANT_TTL_SECONDS - GRANT_SKEW_SECONDS > moment
    ):
        raise GrantError("expired")
    if grant.command != command or command not in COMMANDS:
        raise GrantError("wrong_command")
    if not SCOPE_ID_RE.match(grant.project_id) or not SCOPE_ID_RE.match(grant.user_id):
        raise GrantError("bad_scope")
    try:
        names = documents_in(command, body)
    except ValueError:
        raise GrantError("bad_document") from None
    if names != sorted(grant.documents):
        raise GrantError("document_out_of_scope")
    for nonce, expires in list(seen_nonces.items()):
        if expires + GRANT_SKEW_SECONDS < moment:
            del seen_nonces[nonce]
    if grant.nonce in seen_nonces:
        raise GrantError("replayed")
    seen_nonces[grant.nonce] = grant.exp
