"""Opening and closing documents, and waiting for TechDraw before that (D-048 addendum 7)."""

import os
import sys

from .common import _Failure, _failure, _write_response


# ------------------------------------------- waiting for TechDraw (F33-DETAIL-CRASH)
# TechDraw cuts a detail view on a Qt worker thread. Closing the document while that worker runs crashes
# FreeCAD (D-048 addendum 6), so a document with a detail view is waited for after it is opened, before it is
# saved and before it is closed. The wait ends when Qt's thread pool has no running worker; it is not a sleep.

TECHDRAW_WAIT_MS = 10000

_techdraw_failure = (
    None  # set once the wait has failed; nothing may be closed after that
)

_written_files = []  # files this process wrote; removed if the wait fails


def _wait_for_techdraw(doc):
    """Return when TechDraw has no running worker, or raise ``_Failure``. Does nothing without a detail view."""
    global _techdraw_failure
    if _techdraw_failure is not None:
        raise _techdraw_failure
    if not any(o.TypeId == "TechDraw::DrawViewDetail" for o in doc.Objects):
        return
    try:
        from PySide6.QtCore import QThreadPool

        wait = QThreadPool.globalInstance().waitForDone
    except (ImportError, AttributeError) as exc:
        _techdraw_failure = _Failure(
            "CAPABILITY_UNSUPPORTED",
            "This FreeCAD cannot tell when TechDraw has finished a detail view, "
            "so a drawing with a detail view is refused.",
            {"reason": "techdraw_wait_unavailable", "missing": str(exc)[:200]},
        )
        raise _techdraw_failure
    if not wait(TECHDRAW_WAIT_MS):
        _techdraw_failure = _Failure(
            "EXECUTION_TIMEOUT",
            "TechDraw did not finish a detail view within the time limit of %g s."
            % (TECHDRAW_WAIT_MS / 1000.0),
            {"reason": "techdraw_wait_timeout", "timeout_ms": TECHDRAW_WAIT_MS},
        )
        raise _techdraw_failure


def _open_document(App, path):
    """Open a document. Opening one with a detail view starts a TechDraw worker, which is waited for."""
    doc = App.openDocument(path)
    _wait_for_techdraw(doc)
    return doc


def _close_document(App, name):
    """Close a document once TechDraw is done with it. After a failed wait it stays open on purpose."""
    if _techdraw_failure is None:
        _wait_for_techdraw(App.getDocument(name))
        App.closeDocument(name)


def _end_after_failed_wait(response_path):
    """Refuse, remove what this process wrote, and end the process with the document still open."""
    for path in _written_files:
        if os.path.exists(path):
            os.remove(path)
    failure = _techdraw_failure
    _write_response(
        response_path, _failure(failure.code, failure.message, failure.details)
    )
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(1)  # a normal exit would destroy the document under the running worker
