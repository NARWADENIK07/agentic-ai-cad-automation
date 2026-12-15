"""The desktop channel (C17): the only door from the page to native code (F20). Pure: no Qt.

Three calls and nothing else. ``ChannelPolicy.call`` checks the origin, the name and the arguments, then runs
the provider and returns a C1 envelope as a dict. The Qt object ``DesktopChannel`` (window module) is a thin
wrapper that forwards its slots here.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from common.errors import CADError, ErrorCode
from common.results import ResultEnvelope

ALLOWED_CALLS = ("openFileDialog", "revealInFolder", "bridgeStatus")
MAX_FILE_BYTES = (
    50 * 1024 * 1024
)  # the API upload limit (backend/app/core/runtime.py MAX_UPLOAD_BYTES)
BRIDGE_STATES = ("offline", "connecting", "online", "unknown")


class OpenFileArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["fcstd", "step", "any"] = "any"


class RevealArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    artifact_path: str = Field(min_length=1, max_length=1024)


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class BridgeStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["offline", "connecting", "online", "unknown"] = "unknown"
    adapter_id: str | None = None
    cad_version: str | None = None
    device: str | None = None
    checked_at: str | None = None


_ARGS = {
    "openFileDialog": OpenFileArgs,
    "revealInFolder": RevealArgs,
    "bridgeStatus": NoArgs,
}


def _denied(message: str, **details: Any) -> dict[str, Any]:
    return (
        ResultEnvelope[Any]
        .fail(ErrorCode.PERMISSION_DENIED, message, details=details)
        .model_dump(mode="json")
    )


class ChannelPolicy:
    def __init__(
        self,
        allowed_origin: str,
        *,
        reveal_roots: list[Path],
        pick_file: Callable[[str], Path | None],
        reveal: Callable[[Path], bool],
        bridge_status: Callable[[], BridgeStatus],
        max_file_bytes: int = MAX_FILE_BYTES,
    ) -> None:
        self.origin = allowed_origin.rstrip("/").lower()
        self.reveal_roots = reveal_roots
        self._pick, self._reveal, self._bridge = pick_file, reveal, bridge_status
        self.max_file_bytes = max_file_bytes

    def call(
        self, origin: str, name: str, args: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if origin.rstrip("/").lower() != self.origin:
            return _denied(
                "This page may not use the desktop channel.",
                reason="origin_not_allowed",
            )
        if name not in ALLOWED_CALLS:
            return _denied(
                "That desktop call does not exist.", reason="call_not_allowed"
            )
        try:
            parsed = _ARGS[name].model_validate(args or {})
            data = getattr(self, f"_{name}")(parsed)
        except ValidationError:
            return (
                ResultEnvelope[Any]
                .fail(
                    ErrorCode.INVALID_PARAMETERS,
                    "The arguments are not valid.",
                    details={"reason": "bad_arguments"},
                )
                .model_dump(mode="json")
            )
        except CADError as exc:
            return ResultEnvelope[Any].from_error(exc).model_dump(mode="json")
        return ResultEnvelope[Any].ok_result(data).model_dump(mode="json")

    def _openFileDialog(self, args: OpenFileArgs) -> dict[str, Any] | None:  # noqa: N802 - names are the channel's
        chosen = self._pick(args.kind)
        if chosen is None:
            return None
        size = chosen.stat().st_size
        if size > self.max_file_bytes:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "The file is larger than the upload limit.",
                details={
                    "reason": "file_too_large",
                    "limit_bytes": self.max_file_bytes,
                },
            )
        return {
            "name": chosen.name,
            "size": size,
            "data_base64": base64.b64encode(chosen.read_bytes()).decode("ascii"),
        }

    def _revealInFolder(self, args: RevealArgs) -> dict[str, bool]:  # noqa: N802
        candidate = Path(args.artifact_path)
        if not candidate.is_absolute():
            raise CADError(
                ErrorCode.PERMISSION_DENIED,
                "That folder may not be opened.",
                details={"reason": "path_not_allowed"},
            )
        resolved = candidate.resolve()
        for root in self.reveal_roots:
            root = root.resolve()
            if resolved == root or root in resolved.parents:
                return {"revealed": bool(resolved.exists() and self._reveal(resolved))}
        raise CADError(
            ErrorCode.PERMISSION_DENIED,
            "That folder may not be opened.",
            details={"reason": "path_not_allowed"},
        )

    def _bridgeStatus(self, _args: NoArgs) -> dict[str, Any]:  # noqa: N802
        return self._bridge().model_dump(mode="json")
