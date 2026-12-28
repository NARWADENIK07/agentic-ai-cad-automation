"""A chain of steps in one process (protocol v2, CONTRACTS C13, D-088).

Every step saves its own document. The document stays open only when the next step reads exactly the file that this
step wrote; at most one is open between two steps. One line per finished step goes to ``results.jsonl``.
"""

import json
import os
import sys
import traceback

from . import documents
from .common import _Failure, _failure
from .documents import _close_document, _wait_for_techdraw, _written_files
from .modeling import _apply_modeling, _check_modeling, _start_modeling
from .registry import _BATCH_OPERATIONS


BATCH_PROTOCOL_VERSION = 2

MAX_BATCH_STEPS = 200

_STEP_FIELDS = (
    "operation_id",
    "operation",
    "params",
    "document_path",
    "source_document_path",
)


def _same_file(first, second):
    return (
        first is not None
        and second is not None
        and os.path.realpath(first) == os.path.realpath(second)
    )


def _batch_steps(request):
    """The steps as single calls. A batch that is not valid is refused as a whole, before anything runs."""
    steps = request.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_BATCH_STEPS:
        raise _Failure("INVALID_OPERATION", "A batch has 1 to 200 steps.")
    for step in steps:
        if not isinstance(step, dict) or set(step) - set(_STEP_FIELDS):
            raise _Failure("INVALID_OPERATION", "A step of the batch is not valid.")
        if step.get("operation") not in _BATCH_OPERATIONS:
            raise _Failure("UNKNOWN_OPERATION", "Operation cannot run in a batch.")
    shared = {k: request[k] for k in ("workspace_root", "tolerances")}
    return [dict(step, **shared) for step in steps]


def _batch_step(App, step, doc, next_source):
    """Run one step. ``doc`` is the open source, or None. Returns the response and the document that stays open."""
    try:
        source, ctx = _check_modeling(step)
        if doc is None:
            doc = _start_modeling(App, source)
        response = _apply_modeling(App, doc, step, ctx)
        _wait_for_techdraw(doc)
    except _Failure as failure:
        response = _failure(failure.code, failure.message[:300], failure.details)
    except Exception as exc:  # reported to the app; traceback stays in stderr
        sys.stderr.write(traceback.format_exc())
        response = _failure("EXECUTION_FAILED", str(exc)[:300])
    keep = response["ok"] and _same_file(step["document_path"], next_source)
    if doc is not None and not keep:
        try:
            _close_document(App, doc.Name)
        except Exception:
            pass
        doc = None
    # A wait that failed, also the one before closing, fails this step.
    waited = documents._techdraw_failure
    if waited is not None:
        response = _failure(waited.code, waited.message, waited.details)
    return response, doc


def _run_batch(App, request, folder):
    """Run the steps in order and stop at the first failure. The last line says that the run came to its end.

    After a failed TechDraw wait there is no such line: ``main`` removes the files of that step (only those are in
    ``_written_files``) and ends the process with the document still open.
    """
    with open(os.path.join(folder, "results.jsonl"), "w", encoding="utf-8") as results:

        def write(item):
            results.write(json.dumps(item) + "\n")
            results.flush()

        try:
            steps = _batch_steps(request)
        except _Failure as failure:
            write({"step": 0, "response": _failure(failure.code, failure.message)})
            write({"end": True})
            return
        doc = None
        for number, step in enumerate(steps):
            del _written_files[:]
            following = steps[number + 1 :]
            next_source = (
                following[0].get("source_document_path") if following else None
            )
            response, doc = _batch_step(App, step, doc, next_source)
            write({"step": number, "response": response})
            if documents._techdraw_failure is not None:
                return
            if not response["ok"]:
                break
        write({"end": True})
