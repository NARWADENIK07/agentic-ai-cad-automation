"""Safe upload handling (F12): size limit while streaming, content check, generated names.

The client never chooses a path. The upload is written to ``<workspace>/uploads/upl_<uuid>.FCStd``
(name generated here), checked, and then handed to the revision store, which generates the
final storage key. Uploaded files are untrusted data (CLAUDE.md rule 9): they are checked,
never executed.
"""

from __future__ import annotations

import uuid
import zipfile
from collections.abc import AsyncIterator
from pathlib import Path

from backend.app.core.runtime import ApiRuntime
from common.errors import CADError, ErrorCode

MAX_ZIP_ENTRIES = 5000


def too_large(limit: int) -> CADError:
    return CADError(
        ErrorCode.INVALID_PARAMETERS,
        f"The upload is larger than the limit of {limit} bytes.",
        details={"reason": "upload_too_large", "limit_bytes": limit},
    )


async def save_stream(
    runtime: ApiRuntime, chunks: AsyncIterator[bytes], declared_length: int | None
) -> Path:
    """Write the body to a generated temp file; abort as soon as the limit is passed."""
    limit = runtime.max_upload_bytes
    if declared_length is not None and declared_length > limit:
        raise too_large(limit)
    target = runtime.workspace / "uploads" / f"upl_{uuid.uuid4().hex}.FCStd"
    written = 0
    try:
        with target.open("wb") as out:
            async for chunk in chunks:
                written += len(chunk)
                if written > limit:
                    raise too_large(limit)
                out.write(chunk)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    if written == 0:
        target.unlink(missing_ok=True)
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The upload is empty.",
            details={"reason": "empty_upload"},
        )
    return target


def check_fcstd(path: Path, max_unpacked: int) -> None:
    """An ``.FCStd`` is a zip with ``Document.xml``. Reject anything else and zip bombs."""
    bad = CADError(
        ErrorCode.IMPORT_FAILED,
        "The file is not a valid FreeCAD document (.FCStd).",
        details={"reason": "not_fcstd"},
    )
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if (
                len(infos) > MAX_ZIP_ENTRIES
                or sum(i.file_size for i in infos) > max_unpacked
            ):
                raise CADError(
                    ErrorCode.IMPORT_FAILED,
                    "The document is too large when unpacked.",
                    details={"reason": "unpacked_too_large"},
                )
            names = {i.filename for i in infos}
            if "Document.xml" not in names or any(
                n.startswith(("/", "..")) or ".." in Path(n).parts for n in names
            ):
                raise bad
    except zipfile.BadZipFile as exc:
        raise bad from exc
