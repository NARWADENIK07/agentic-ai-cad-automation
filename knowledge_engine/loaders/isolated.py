"""Run the PDF and DOCX parsers in a child process with a timeout (F26 "isolated processing").

The child is ``worker.py`` started as a script with ``python -I``: no user site, no environment variables other than a
minimal set, no repo imports, bytes on stdin, JSON on stdout. A crash, a timeout, an oversized answer or a bad exit
code becomes ``INVALID_PARAMETERS`` with a ``details.reason``; the parent never sees a parser exception.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from common.errors import CADError, ErrorCode
from knowledge_engine.models import LoadedDocument

WORKER = Path(__file__).with_name("worker.py")
TIMEOUT_SECONDS = 30.0
MAX_OUTPUT_CHARS = 2_000_000
_EXIT_REASONS = {3: "too_large", 4: "no_text", 5: "packages_missing"}


def _env() -> dict[str, str]:
    keep = ("SYSTEMROOT", "LANG", "LC_ALL")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.setdefault("LANG", "C.UTF-8")
    return env


def run_worker(
    kind: str, data: bytes, *, timeout: float = TIMEOUT_SECONDS, worker: Path = WORKER
) -> LoadedDocument:
    """Parse ``data`` as ``pdf`` or ``docx`` in a child process."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv, our own script, untrusted bytes only on stdin
            [sys.executable, "-I", str(worker), kind],
            input=data,
            capture_output=True,
            timeout=timeout,
            env=_env(),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "Reading the file took too long.",
            details={"reason": "timeout"},
        ) from exc
    if done.returncode == 5:
        raise CADError(
            ErrorCode.CAPABILITY_UNSUPPORTED,
            "Reading this file type needs an optional package.",
            details={"reason": "knowledge_packages_missing", "kind": kind},
        )
    if done.returncode != 0:
        reason = _EXIT_REASONS.get(done.returncode, "parse_failed")
        text = {
            "too_large": "The file holds too much text.",
            "no_text": "The file has no readable text.",
        }.get(reason, "The file could not be read.")
        raise CADError(ErrorCode.INVALID_PARAMETERS, text, details={"reason": reason})
    if len(done.stdout) > 4 * MAX_OUTPUT_CHARS:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The file holds too much text.",
            details={"reason": "too_large"},
        )
    try:
        return LoadedDocument.model_validate(json.loads(done.stdout.decode("utf-8")))
    except (ValueError, UnicodeDecodeError) as exc:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The file could not be read.",
            details={"reason": "parse_failed"},
        ) from exc
