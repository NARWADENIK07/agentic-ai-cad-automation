"""The rules of the live view, without FreeCAD and without Qt (F57, CONTRACTS C23).

``LiveSession`` reads one message at a time, decides whether it may run, and keeps the state of the runs. What it
needs from outside is given to it: a ``drawer`` (the only part that touches FreeCAD), ``schedule`` (a timer) and
``notify`` (the panel). Everything runs on one thread.

Rules: a message has exactly the fields of its type; only the operations in ``LIVE_OPERATIONS`` run; a message never
carries a path; only a document that was created for the current run is touched; a finished step that is sent again
returns its stored answer and draws nothing.
"""

import hashlib
import hmac
import json
import os
import re
import time

from . import ADDON_VERSION, PROTOCOL_VERSION

MAX_LINE_BYTES = 1024 * 1024
RUN_IDLE_SECONDS = (
    120.0  # a run that nobody continued for this long no longer blocks a new one
)
MAX_RUNS_KEPT = 20
SHOW_FACTOR = 3  # a sketch with its dimensions stays on the screen for this many pauses
LIVE_OPERATIONS = (
    "create_sketch",
    "add_pad",
    "add_pocket",
    "add_hole",
    "create_fillet",
    "create_chamfer",
)
_FIELDS = {
    "hello": {"token", "runtime_sha256"},
    "begin_run": {"run_id"},
    "step": {
        "run_id",
        "operation_id",
        "operation",
        "params",
        "source",
        "target",
        "tolerances",
    },
    "end_run": {"run_id"},
    "cancel": {"run_id"},
}
_NAME = re.compile(r"[A-Za-z0-9_-]{1,80}")


class Refusal(Exception):
    """A message or step that is not carried out, with a C2 code and a text that is safe to show."""

    def __init__(self, code, message, details=None, close=False):
        Exception.__init__(self, message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.close = close  # the connection ends after this answer


def failure(code, message, details=None):
    return {
        "v": PROTOCOL_VERSION,
        "ok": False,
        "data": None,
        "error": {"code": code, "message": message[:300], "details": details or {}},
        "warnings": [],
    }


def success(data, warnings=()):
    return {
        "v": PROTOCOL_VERSION,
        "ok": True,
        "data": data,
        "error": None,
        "warnings": list(warnings),
    }


def encode(answer):
    """One line of JSON. An answer over the limit becomes a failure instead of a cut line."""
    line = json.dumps(answer).encode("utf-8")
    if len(line) >= MAX_LINE_BYTES:
        line = json.dumps(
            failure("EXECUTION_FAILED", "The answer is too large to send.")
        ).encode("utf-8")
    return line + b"\n"


def parse(line):
    """The message in ``line``, or ``Refusal``. Extra, missing or unknown parts are refused, never ignored."""
    if len(line) > MAX_LINE_BYTES:
        raise Refusal("INVALID_PARAMETERS", "The message is too large.", close=True)
    try:
        message = json.loads(line.decode("utf-8"))
    except (ValueError, RecursionError):
        raise Refusal("INVALID_PARAMETERS", "The message is not JSON.", close=True)
    if not isinstance(message, dict):
        raise Refusal("INVALID_PARAMETERS", "The message is not an object.", close=True)
    kind = message.get("type")
    fields = _FIELDS.get(kind) if isinstance(kind, str) else None
    if fields is None:
        raise Refusal("UNKNOWN_OPERATION", "Unknown message type.", close=True)
    if message.get("v") != PROTOCOL_VERSION:
        raise Refusal(
            "CAD_VERSION_UNSUPPORTED",
            "The add-on and the app speak different versions. Run the install script again and restart FreeCAD.",
            close=True,
        )
    if set(message) != fields | {"v", "type"}:
        raise Refusal(
            "INVALID_PARAMETERS", "The message has wrong or missing fields.", close=True
        )
    return message


def _name(value, what):
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise Refusal("INVALID_PARAMETERS", "%s is not allowed." % what)
    return value


def _tolerance(tolerances, key):
    value = tolerances.get(key)
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not 0 < value <= 1
    ):
        raise Refusal("INVALID_PARAMETERS", "A tolerance is not allowed.")
    return float(value)


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class Run:
    def __init__(self, run_id, handle, snapshot):
        self.run_id = run_id
        self.handle = handle  # the open document, as the drawer knows it
        self.snapshot = snapshot  # what the last step left
        self.last_target = None
        self.steps = {}  # operation id -> (fingerprint, answer)
        self.files = []  # copies saved for this run, oldest first
        self.current = None  # the step being drawn
        self.stopped = None  # the failure that ended the run
        self.cancelled = False
        self.ended = False
        self.touched = time.monotonic()


class Connection:
    def __init__(self):
        self.authenticated = False


class LiveSession:
    def __init__(
        self,
        drawer,
        documents_dir,
        runtime_sha256,
        token,
        schedule,
        pause_ms,
        notify=lambda kind, text: None,
    ):
        self.drawer = drawer
        self.documents_dir = documents_dir
        self.runtime_sha256 = runtime_sha256
        self.token = token
        self.schedule = schedule  # schedule(milliseconds, function)
        self.pause_ms = pause_ms  # function -> milliseconds between two steps
        self.notify = notify
        self.runs = {}

    # ------------------------------------------------------------ messages
    def handle(self, connection, line, reply):
        """Read one line. ``reply(answer, close)`` is called once, now or when the step is drawn."""
        try:
            message = parse(line)
            kind = message["type"]
            if kind == "hello":
                answer = self._hello(connection, message)
            elif not connection.authenticated:
                raise Refusal(
                    "AUTHENTICATION_REQUIRED",
                    "Say hello with the token first.",
                    close=True,
                )
            elif kind == "begin_run":
                answer = self._begin_run(_name(message["run_id"], "The run id"))
            elif kind == "end_run":
                answer = self._end_run(self._run(message))
            elif kind == "cancel":
                answer = self._cancel(self._run(message))
            else:
                self._step(self._run(message), message, reply)
                return
        except Refusal as refusal:
            self.notify("refused", refusal.code)
            reply(
                failure(refusal.code, refusal.message, refusal.details), refusal.close
            )
            return
        reply(answer, False)

    def _hello(self, connection, message):
        token = message["token"]
        if not isinstance(token, str) or not hmac.compare_digest(
            token.encode("utf-8", "replace"), self.token.encode("utf-8")
        ):
            raise Refusal(
                "AUTHENTICATION_REQUIRED", "The token is not valid.", close=True
            )
        if message["runtime_sha256"] != self.runtime_sha256:
            raise Refusal(
                "CAD_VERSION_UNSUPPORTED",
                "The FreeCAD add-on does not match this app. Run the install script again and restart FreeCAD.",
                close=True,
            )
        connection.authenticated = True
        return success(
            {"addon_version": ADDON_VERSION, "cad_version": self.drawer.version()}
        )

    def _run(self, message):
        run = self.runs.get(_name(message["run_id"], "The run id"))
        if run is None:
            raise Refusal(
                "SESSION_UNAVAILABLE",
                "This FreeCAD window does not know the run. FreeCAD may have been restarted.",
            )
        return run

    def _begin_run(self, run_id):
        known = self.runs.get(run_id)
        if known is not None:
            return success({"run_id": run_id})
        now = time.monotonic()
        for run in self.runs.values():
            open_run = not run.ended and run.stopped is None
            if run.current is not None or (
                open_run and now - run.touched < RUN_IDLE_SECONDS
            ):
                raise Refusal("RATE_LIMITED", "FreeCAD is drawing another plan.")
        try:
            handle = self.drawer.new_document()
        except Exception as exc:
            raise self._unexpected(exc)
        self.runs[run_id] = Run(run_id, handle, self.drawer.snapshot(handle))
        while len(self.runs) > MAX_RUNS_KEPT:
            del self.runs[next(iter(self.runs))]
        self.notify("begin", "")
        return success({"run_id": run_id})

    def _end_run(self, run):
        if run.current is not None:
            raise Refusal("RATE_LIMITED", "A step is still being drawn.")
        if not run.ended:
            run.ended = True
            for path in run.files[:-1]:  # the last copy stays; the app has its own
                try:
                    os.remove(path)
                except OSError:
                    pass
            if run.stopped is None:
                self.notify("end", "")
        return success({"run_id": run.run_id})

    def _cancel(self, run):
        if not run.ended:
            run.cancelled = True
            if run.current is None:
                self._stop(run, self._cancelled())
        return success({"run_id": run.run_id})

    # --------------------------------------------------------------- steps
    @staticmethod
    def _cancelled():
        return failure(
            "EXECUTION_FAILED", "The run was cancelled.", {"reason": "cancelled"}
        )

    def _unexpected(self, exc):
        self.notify("error", type(exc).__name__)
        return Refusal("EXECUTION_FAILED", "FreeCAD could not carry out this step.")

    def _stop(self, run, answer):
        if run.stopped is None:
            run.stopped = answer
            self.notify("stopped", answer["error"]["message"])
        return answer

    def _step(self, run, message, reply):
        operation_id = _name(message["operation_id"], "The operation id")
        operation = message["operation"]
        target = _name(message["target"], "The document name")
        source, params = message["source"], message["params"]
        if operation not in LIVE_OPERATIONS:
            raise Refusal("UNKNOWN_OPERATION", "The operation is not registered.")
        if not isinstance(params, dict) or not isinstance(message["tolerances"], dict):
            raise Refusal("INVALID_PARAMETERS", "Parameters must be an object.")
        tolerances = (
            _tolerance(message["tolerances"], "linear_mm"),
            _tolerance(message["tolerances"], "volume_relative"),
        )
        fingerprint = hashlib.sha256(
            json.dumps([operation, params, source, target], sort_keys=True).encode()
        ).hexdigest()
        known = run.steps.get(operation_id)
        current = run.current
        if known is None and current is not None and current["id"] == operation_id:
            known = (current["fingerprint"], None)
        if known is not None:
            if known[0] != fingerprint:
                raise Refusal(
                    "CONFLICT", "This operation id was already used with other input."
                )
            if known[1] is None:  # still being drawn: answer this sender too
                current["replies"].append(reply)
            else:
                reply(known[1], False)
            return
        if run.stopped is not None:
            reply(run.stopped, False)
            return
        if current is not None:
            raise Refusal("RATE_LIMITED", "Another step is still being drawn.")
        if run.ended:
            raise Refusal("INVALID_OPERATION", "The run has ended.")
        if source != run.last_target:
            raise Refusal(
                "INVALID_OPERATION", "A step must continue from the step before it."
            )
        path = os.path.join(self.documents_dir, target + ".FCStd")
        if os.path.exists(path):
            raise Refusal(
                "CONFLICT", "The document already exists; it is never overwritten."
            )
        run.touched = time.monotonic()
        run.current = {
            "id": operation_id,
            "fingerprint": fingerprint,
            "operation": operation,
            "params": params,
            "tolerances": tolerances,
            "target": target,
            "path": path,
            "replies": [reply],
        }
        self.notify("drawing", operation)
        self.schedule(self.pause_ms() if run.steps else 0, lambda: self._draw(run))

    def _check_document(self, run):
        """Refuse when the person closed or changed the document since the last step."""
        if not self.drawer.is_open(run.handle):
            raise Refusal(
                "SESSION_UNAVAILABLE", "The document was closed during the run."
            )
        if self.drawer.snapshot(run.handle) != run.snapshot:
            raise Refusal("CONFLICT", "The document was changed during the run.")

    def _draw(self, run):
        step = run.current
        try:
            if run.cancelled:
                self._answer(run, self._cancelled())
                return
            self._check_document(run)
            step["drawn"] = self.drawer.draw(
                run.handle,
                step["operation"],
                step["params"],
                step["tolerances"],
                step["path"],
            )
            run.files.append(step["path"])
            run.snapshot = self.drawer.snapshot(run.handle)
            shown = self.drawer.show(run.handle, step["drawn"][0])
        except Refusal as refusal:
            self._answer(run, failure(refusal.code, refusal.message, refusal.details))
            return
        except Exception as exc:
            refusal = self._unexpected(exc)
            self._answer(run, failure(refusal.code, refusal.message))
            return
        wait = SHOW_FACTOR * self.pause_ms() if shown else 0
        self.schedule(wait, lambda: self._finish(run))

    def _finish(self, run):
        step = run.current
        try:
            if self.drawer.is_open(run.handle):
                self.drawer.finish(run.handle)
            self._check_document(run)
            data, warnings, object_count = step["drawn"]
            answer = success(
                {
                    "result": data,
                    "object_count": object_count,
                    "file": {
                        "name": step["target"],
                        "size_bytes": os.path.getsize(step["path"]),
                        "sha256": _sha256(step["path"]),
                    },
                },
                warnings,
            )
        except Refusal as refusal:
            answer = failure(refusal.code, refusal.message, refusal.details)
        except Exception as exc:
            refusal = self._unexpected(exc)
            answer = failure(refusal.code, refusal.message)
        if answer["ok"] and run.cancelled:
            answer = self._cancelled()
        self._answer(run, answer)

    def _answer(self, run, answer):
        step, run.current = run.current, None
        run.touched = time.monotonic()
        if answer["ok"]:
            run.steps[step["id"]] = (step["fingerprint"], answer)
            run.last_target = step["target"]
            checks = (answer["data"]["result"].get("validation") or {}).get(
                "checks"
            ) or []
            passed = sum(1 for c in checks if c.get("status") == "pass")
            self.notify(
                "done",
                "%s: %d of %d checks passed" % (step["operation"], passed, len(checks)),
            )
        else:
            self._stop(run, answer)
        for reply in step["replies"]:
            reply(answer, False)
