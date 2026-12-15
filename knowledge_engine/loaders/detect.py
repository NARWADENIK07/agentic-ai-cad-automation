"""Type detection, size and archive checks, and routing to the in-process or isolated loaders."""

from __future__ import annotations

import io
import zipfile

from common.errors import CADError, ErrorCode
from knowledge_engine.loaders.isolated import run_worker
from knowledge_engine.loaders.text import load_markdown, load_text
from knowledge_engine.models import LoadedDocument

MAX_BYTES = 20 * 1024 * 1024
ALLOWED_EXTENSIONS = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".md": "markdown",
    ".markdown": "markdown",
    ".txt": "text",
}
MAX_ZIP_MEMBERS = 2000
MAX_ZIP_UNCOMPRESSED = 50 * 1024 * 1024
MAX_ZIP_RATIO = 100


def _bad(reason: str, message: str) -> CADError:
    return CADError(ErrorCode.INVALID_PARAMETERS, message, details={"reason": reason})


def _check_zip(data: bytes) -> None:
    """Refuse a DOCX that is not a Word package or that unpacks to something unreasonable (central directory only)."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
            names = {i.filename for i in infos}
    except zipfile.BadZipFile as exc:
        raise _bad("parse_failed", "The file is not a readable Word document.") from exc
    if len(infos) > MAX_ZIP_MEMBERS:
        raise _bad("archive_unsafe", "The Word document holds too many parts.")
    total = sum(i.file_size for i in infos)
    if total > MAX_ZIP_UNCOMPRESSED or total > MAX_ZIP_RATIO * max(len(data), 1):
        raise _bad("archive_unsafe", "The Word document unpacks to an unsafe size.")
    if "word/document.xml" not in names:
        raise _bad("type_mismatch", "The file is not a Word document.")


def detect_kind(data: bytes, name: str) -> str:
    """``pdf | docx | markdown | text`` from magic bytes; the extension may only pick between the two text kinds.

    Raises ``INVALID_PARAMETERS`` with ``details.reason`` in ``empty``, ``too_large``, ``unsupported_type``,
    ``type_mismatch``, ``parse_failed`` or ``archive_unsafe``.
    """
    if not data:
        raise _bad("empty", "The file is empty.")
    if len(data) > MAX_BYTES:
        raise _bad("too_large", f"The file is larger than {MAX_BYTES} bytes.")
    lowered = name.lower()
    ext = next((e for e in ALLOWED_EXTENSIONS if lowered.endswith(e)), None)
    if ext is None:
        raise _bad(
            "unsupported_type",
            "Only PDF, DOCX, Markdown and plain text files are accepted.",
        )
    declared = ALLOWED_EXTENSIONS[ext]
    if data.startswith(b"%PDF-"):
        found = "pdf"
    elif data.startswith(b"PK\x03\x04"):
        found = "docx"
    else:
        found = declared if declared in ("markdown", "text") else "text"
    if found in ("pdf", "docx") or declared in ("pdf", "docx"):
        if found != declared:
            raise _bad(
                "type_mismatch", "The file content does not match its extension."
            )
    return found


def load_document(data: bytes, name: str) -> tuple[str, LoadedDocument]:
    """Detect the kind and load the document. PDF and DOCX are parsed in an isolated child process."""
    kind = detect_kind(data, name)
    if kind in ("markdown", "text"):
        if b"\x00" in data:
            raise _bad("parse_failed", "The text file contains binary data.")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise _bad("parse_failed", "The text file is not valid UTF-8.") from exc
        return kind, (load_markdown(text) if kind == "markdown" else load_text(text))
    if kind == "docx":
        _check_zip(data)
    return kind, run_worker(kind, data)
