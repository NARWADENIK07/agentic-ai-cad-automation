"""Runs a chain of operations in one FreeCAD process (protocol v2, CONTRACTS C13, ADR D-088).

``run_batch`` gives the same envelopes as ``PrimitiveExecutor.execute`` step by step. It checks every call as a single
one is checked, groups neighbours that can share a process, reads ``results.jsonl`` while the process runs, and accepts
a result only after the v1 checks. The files of steps that were not accepted are removed.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cad_engine.executor.process import LaunchResult, StopLaunch
from cad_engine.executor.protocol import (
    BATCH_OPERATIONS,
    MAX_BATCH_STEPS,
    REQUEST_FILE_NAME,
    RESULTS_FILE_NAME,
    BatchRequest,
    BatchStep,
    BatchTolerances,
    ResultLines,
    RuntimeResponse,
)
from cad_engine.executor.runtime_files import RUNTIME_SCRIPT
from common.cancellation import current_token
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id, parse_id
from common.logging import log_context
from common.results import Diagnostics, ResultEnvelope

if TYPE_CHECKING:
    from cad_engine.executor.primitives import PrimitiveExecutor

Envelope = ResultEnvelope[dict[str, Any]]
OnResult = Callable[[int, Envelope], None]

_READ_SECONDS = 0.005
_PIECES = re.compile(
    rb"[^\n]*\n|[^\n]+"
)  # whole lines, and the beginning of the next one
# The launcher looks at the clock every 0.02 s, so a single call may end that much after its limit. No more than that here.
_LIMIT_SLACK_SECONDS = 0.02


@dataclass(frozen=True)
class BatchCall:
    """One operation, with the arguments of ``PrimitiveExecutor.execute``."""

    operation: str
    params: dict[str, Any]
    operation_id: str | None = None
    document_name: str | None = None
    source_document: str | None = None


@dataclass
class _Ready:
    """A call that passed every check that needs no CAD process."""

    index: int
    op_id: str
    call: BatchCall
    params: dict[str, Any]
    target: Path
    source: Path | None
    fingerprint: str
    before: frozenset[Path] = field(default_factory=frozenset)


class _Stop(StopLaunch):
    """Ends the process early: the caller raised, a result was refused or a line was not valid."""


class _TokenStop(StopLaunch):
    """The work was cancelled or its time is over: no result is accepted any more, whether the kill worked or not."""


class _Overdue(StopLaunch):
    """A step ended after its time limit; the launcher was not looking at that moment."""


class _Results(threading.Thread):
    """Reads ``results.jsonl`` while it grows and notes when each part arrived.

    A thread of its own, so the time of a step is right even while the caller still handles the step before it.
    """

    def __init__(self, path: Path) -> None:
        super().__init__(daemon=True)
        self.path, self.position = path, 0
        self.chunks: list[tuple[float, bytes]] = []
        self.done = threading.Event()

    def _read(self) -> None:
        try:
            with self.path.open("rb") as handle:
                handle.seek(self.position)
                chunk = handle.read()
        except FileNotFoundError:
            return
        if chunk:
            self.position += len(chunk)
            self.chunks.append((time.perf_counter(), chunk))

    def run(self) -> None:
        while not self.done.wait(_READ_SECONDS):
            self._read()

    def finish(self) -> None:
        """Stop the thread and read what is left. Call it when the process has ended."""
        self.done.set()
        self.join()
        self._read()


def _siblings(target: Path) -> frozenset[Path]:
    """The document and what FreeCAD leaves beside it while it saves (``name.FCStd.<random>``)."""
    return frozenset(target.parent.glob(f"{target.name}*"))


def _token_result(process_left: int | None) -> LaunchResult:
    """What the launcher reports for a process that the token stopped."""
    token = current_token()
    cancelled = token is not None and token.stop_reason() == "cancelled"
    return LaunchResult(
        None,
        "",
        "",
        not cancelled,
        0.0,
        cancelled=cancelled,
        process_left=process_left,
    )


class _Group:
    """Calls that run in one process."""

    def __init__(
        self,
        executor: PrimitiveExecutor,
        steps: list[_Ready],
        emit: Callable[[int, Envelope], None],
    ) -> None:
        self.executor, self.steps, self.emit = executor, steps, emit
        self.lines = ResultLines(len(steps))
        self.accepted = 0
        self.failed: Envelope | None = None
        self.held: RuntimeResponse | None = None  # of the last step, until exit code 0
        self.broken = False  # a line that is not valid
        self.raised: BaseException | None = None
        self.limit = executor._effective_timeout()
        self.last = time.perf_counter()  # when the step before the running one ended

    def _diagnostics(self, now: float | None = None) -> Diagnostics:
        step = self.steps[self.accepted]
        spent = (time.perf_counter() if now is None else now) - self.last
        return Diagnostics(
            operation_id=step.op_id,
            adapter_id="freecad",
            duration_ms=max(0, int(spent * 1000)),
        )

    def _accept(self, envelope: Envelope) -> None:
        token = current_token()
        if token is not None and token.stop_reason() is not None:
            raise _TokenStop
        step = self.steps[self.accepted]
        assert envelope.data is not None
        self.executor._store(
            self.executor._record(step.op_id), step.fingerprint, envelope.data
        )
        self.accepted += 1
        try:
            self.emit(step.index, envelope)
        except BaseException as exc:
            self.raised = exc
            raise _Stop from exc

    def take(self, results: _Results, until: float | None = None) -> float | None:
        """Handle what has arrived. Returns when the last accepted step ended, for the time limit of the next.

        ``until``: when the process was to be stopped; what arrived later does not count.
        """
        while results.chunks:
            arrived, chunk = results.chunks.pop(0)
            if until is not None and arrived > until:
                return self.last
            # Line by line: a bad line never takes back the good ones that arrived together with it.
            for piece in _PIECES.findall(chunk):
                try:
                    responses = self.lines.feed(piece)
                except ValueError as exc:
                    self.broken = True
                    raise _Stop from exc
                for response in responses:
                    self._one(response, arrived)
        return self.last if self.accepted else None

    def _one(self, response: RuntimeResponse, arrived: float) -> None:
        if self.failed is not None:  # nothing may follow a failure
            self.broken, self.failed = True, None
            raise _Stop
        if arrived - self.last > self.limit + _LIMIT_SLACK_SECONDS:
            raise _Overdue
        if self.accepted == len(self.steps) - 1:
            self.held = response
            return
        step = self.steps[self.accepted]
        running = LaunchResult(0, "", "", False, 0.0)
        envelope = self.executor._check_response(
            response, running, step.target, self._diagnostics(arrived)
        )
        if envelope.ok:
            self._accept(envelope)
            self.last = arrived
            return
        self.failed = envelope
        if response.ok:  # refused here, not by the runtime, which would go on
            raise _Stop

    def _request(self) -> BatchRequest:
        tolerances = self.executor.tolerances
        return BatchRequest(
            workspace_root=self.executor.workspace_root.as_posix(),
            tolerances=BatchTolerances(
                linear_mm=tolerances.linear_mm,
                volume_relative=tolerances.volume_relative,
            ),
            steps=[
                BatchStep(
                    operation_id=s.op_id,
                    operation=s.call.operation,
                    params=json.loads(json.dumps(s.params)),
                    document_path=s.target.as_posix(),
                    source_document_path=s.source.as_posix() if s.source else None,
                )
                for s in self.steps
            ],
        )

    def run(self) -> None:
        """Run the group and emit every envelope. Raises only what the caller's ``on_result`` raised."""
        executor = self.executor
        request = self._request().model_dump_json()
        run_dir = (
            executor.workspace_root
            / "runs"
            / f"{self.steps[0].op_id}_{os.urandom(4).hex()}"
        )
        run_dir.mkdir(parents=True, exist_ok=True)
        for step in self.steps:
            step.before = _siblings(step.target)
        results = _Results(run_dir / RESULTS_FILE_NAME)
        result: LaunchResult | None = None
        try:
            request_file = run_dir / REQUEST_FILE_NAME
            request_file.write_text(request, encoding="utf-8")
            self.last = time.perf_counter()
            results.start()
            try:
                result = executor.launcher.launch(
                    [str(executor.freecad_cmd), str(RUNTIME_SCRIPT)],
                    env=executor._environment(request_file),
                    cwd=run_dir,
                    timeout_seconds=self.limit,
                    watch=lambda: self.take(results),
                )
                results.finish()
                self.take(results, result.stopped_at)
            except _Overdue as stop:
                left = result.process_left if result else stop.process_left
                result = LaunchResult(None, "", "", True, 0.0, process_left=left)
            except _TokenStop as stop:
                left = result.process_left if result else stop.process_left
                result = _token_result(left)
            except _Stop:
                pass
            except OSError:
                self.failed = ResultEnvelope.fail(
                    ErrorCode.CAD_NOT_INSTALLED,
                    "FreeCAD could not be started.",
                    diagnostics=self._diagnostics(),
                )
            if self.raised is None:
                self._end(result)
        finally:
            if results.is_alive():
                results.finish()
            for step in self.steps[self.accepted :]:
                for path in _siblings(step.target) - step.before:
                    path.unlink(missing_ok=True)
            shutil.rmtree(run_dir, ignore_errors=True)
        if self.raised is not None:
            raise self.raised
        if self.failed is not None:  # its files are gone when the caller hears of it
            self.emit(self.steps[self.accepted].index, self.failed)

    def _end(self, result: LaunchResult | None) -> None:
        """Decide on the step without an accepted result, if there is one, once the process has ended."""
        if self.failed is not None or self.accepted == len(self.steps):
            return
        result = result or LaunchResult(None, "", "", False, 0.0)
        step, diagnostics = self.steps[self.accepted], self._diagnostics()
        envelope = self.executor._stopped(result, diagnostics)
        if envelope is None:
            held = self.held
            if self.broken or held is None or (held.ok and not self.lines.ended):
                envelope = self.executor._no_response(result, diagnostics)
            else:
                envelope = self.executor._check_response(
                    held, result, step.target, diagnostics
                )
        if envelope.ok:
            try:
                self._accept(envelope)
                return
            except _Stop:
                return
            except _TokenStop:
                stopped = self.executor._stopped(
                    _token_result(result.process_left), diagnostics
                )
                assert stopped is not None
                envelope = stopped
        assert envelope.error is not None
        if envelope.error.code == ErrorCode.CAD_PROCESS_FAILED:
            envelope.error.details["step"] = step.index
        self.failed = envelope


def _ready(
    executor: PrimitiveExecutor, index: int, call: BatchCall, written: set[Path]
) -> _Ready:
    """The checks of ``execute`` before it starts a process. ``written`` are documents of steps before this one.

    Raises:
        CADError: as ``execute`` would report it.
    """
    from cad_engine.executor.primitives import _fingerprint

    op_id = call.operation_id or new_id(IdPrefix.OPERATION)
    parse_id(op_id, IdPrefix.OPERATION)
    params = executor._validate(call.operation, call.params)
    name = call.source_document
    if name is not None and (path := executor._document_path(name)) in written:
        source: Path | None = path
    else:
        source = executor._source_path(call.operation, name)
    target = executor._document_path(
        op_id if call.document_name is None else call.document_name
    )
    return _Ready(
        index,
        op_id,
        call,
        params,
        target,
        source,
        _fingerprint(call.operation, params, target, source),
    )


def _group(
    executor: PrimitiveExecutor, calls: Sequence[BatchCall], first: int
) -> list[_Ready]:
    """The calls from ``first`` on that can share a process. Fewer than two: the call runs as a single one.

    A call that cannot join (another kind, not valid, already recorded) ends the group and gets its own turn, so the
    steps before it run first, as they do step by step.
    """
    steps: list[_Ready] = []
    written: set[Path] = set()
    ids: set[str] = set()
    for index in range(first, min(len(calls), first + MAX_BATCH_STEPS)):
        if calls[index].operation not in BATCH_OPERATIONS:
            break
        try:
            step = _ready(executor, index, calls[index], written)
        except CADError:
            break
        taken = step.op_id in ids or step.target in written
        if taken or executor._record(step.op_id).is_file():
            break
        steps.append(step)
        written.add(step.target)
        ids.add(step.op_id)
    return steps


def run_batch(
    executor: PrimitiveExecutor,
    calls: Sequence[BatchCall],
    on_result: OnResult | None = None,
) -> list[Envelope]:
    """See ``PrimitiveExecutor.execute_batch``."""
    out: list[Envelope] = []

    def emit(index: int, envelope: Envelope) -> None:
        out.append(envelope)
        if on_result is not None:
            on_result(index, envelope)

    while len(out) < len(calls) and (not out or out[-1].ok):
        first = len(out)
        ready = executor.freecad_cmd is not None and executor.freecad_cmd.is_file()
        steps = _group(executor, calls, first) if ready else []
        if len(steps) > 1:
            with log_context(operation_id=steps[0].op_id):
                _Group(executor, steps, emit).run()
            continue
        call = calls[first]
        emit(
            first,
            executor.execute(
                call.operation,
                call.params,
                operation_id=call.operation_id,
                document_name=call.document_name,
                source_document=call.source_document,
            ),
        )
    return out
