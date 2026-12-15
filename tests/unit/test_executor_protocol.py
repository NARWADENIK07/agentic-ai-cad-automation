"""Unit tests for the C13 protocol executor. No FreeCAD: a fake launcher stands in."""

import json
import os
from pathlib import Path

import pytest

from cad_engine.executor.primitives import PrimitiveExecutor
from cad_engine.executor.process import LaunchResult, sanitize_output
from common.errors import ErrorCode

GOOD_CHECKS = [{"id": "volume", "status": "pass"}]


class FakeLauncher:
    """Records launches; optionally writes a response file like the runtime would."""

    def __init__(
        self, response=None, returncode=0, timed_out=False, create_doc=True, raw=None
    ):
        self.calls = 0
        self.response, self.returncode, self.timed_out = response, returncode, timed_out
        self.create_doc, self.raw = create_doc, raw

    def launch(self, command, *, env, cwd, timeout_seconds):
        self.calls += 1
        request_file = Path(env["CADSTUDIO_REQUEST_FILE"])
        request = json.loads(request_file.read_text())
        out = request_file.parent / "response.json"
        if self.raw is not None:
            out.write_text(self.raw)
        elif self.response is not None:
            out.write_text(json.dumps(self.response))
        if self.create_doc and not self.timed_out:
            doc = Path(request["document_path"])
            doc.parent.mkdir(parents=True, exist_ok=True)
            import zipfile

            with zipfile.ZipFile(doc, "w") as z:
                z.writestr("Document.xml", "<x/>")
        return LaunchResult(
            None if self.timed_out else self.returncode, "", "boom", self.timed_out, 0.1
        )


def ok_response(status="pass", checks=None):
    return {
        "protocol_version": 1,
        "ok": True,
        "error": None,
        "warnings": [],
        "diagnostics": {},
        "data": {
            "validation": {
                "status": status,
                "checks": GOOD_CHECKS if checks is None else checks,
            }
        },
    }


@pytest.fixture
def fake_cmd(tmp_path):
    cmd = tmp_path / "freecadcmd"
    cmd.write_text("")
    return cmd


def make(tmp_path, fake_cmd, launcher):
    return PrimitiveExecutor(tmp_path / "ws", freecad_cmd=fake_cmd, launcher=launcher)


def mm(v):
    return {"value": v, "unit": "mm"}


@pytest.mark.parametrize(
    "params,code",
    [
        (
            {"length": mm(-1), "width": mm(2), "height": mm(3)},
            ErrorCode.INVALID_PARAMETERS,
        ),
        (
            {"length": mm(0), "width": mm(2), "height": mm(3)},
            ErrorCode.INVALID_PARAMETERS,
        ),
        (
            {"length": mm(float("nan")), "width": mm(2), "height": mm(3)},
            ErrorCode.INVALID_PARAMETERS,
        ),
        (
            {"length": mm(float("inf")), "width": mm(2), "height": mm(3)},
            ErrorCode.INVALID_PARAMETERS,
        ),
        (
            {"length": 10, "width": mm(2), "height": mm(3)},
            ErrorCode.MISSING_REQUIRED_PARAMETER,
        ),
        (
            {"length": {"value": 10}, "width": mm(2), "height": mm(3)},
            ErrorCode.MISSING_REQUIRED_PARAMETER,
        ),
        (
            {
                "length": {"value": 10, "unit": "furlong"},
                "width": mm(2),
                "height": mm(3),
            },
            ErrorCode.INVALID_PARAMETERS,
        ),
        ({"length": mm(1), "width": mm(2)}, ErrorCode.MISSING_REQUIRED_PARAMETER),
        (
            {"length": mm(1), "width": mm(2), "height": mm(3), "depth": mm(1)},
            ErrorCode.INVALID_PARAMETERS,
        ),
        (
            {"length": mm(1e9), "width": mm(2), "height": mm(3)},
            ErrorCode.INVALID_PARAMETERS,
        ),
    ],
)
def test_bad_parameters_rejected_before_any_process(tmp_path, fake_cmd, params, code):
    launcher = FakeLauncher(ok_response())
    result = make(tmp_path, fake_cmd, launcher).execute("create_box", params)
    assert not result.ok and result.error.code == code
    assert launcher.calls == 0


def test_unknown_operation_rejected(tmp_path, fake_cmd):
    launcher = FakeLauncher()
    result = make(tmp_path, fake_cmd, launcher).execute("delete_everything", {})
    assert result.error.code == ErrorCode.UNKNOWN_OPERATION and launcher.calls == 0


@pytest.mark.parametrize("name", ["../evil", "a/b", "..", "a\\b", "x.FCStd/..", ""])
def test_path_traversal_rejected(tmp_path, fake_cmd, name):
    launcher = FakeLauncher(ok_response())
    result = make(tmp_path, fake_cmd, launcher).execute(
        "create_sphere", {"radius": mm(5)}, document_name=name
    )
    assert result.error.code == ErrorCode.INVALID_PARAMETERS and launcher.calls == 0


def test_units_are_converted_to_mm(tmp_path, fake_cmd):
    seen = {}

    class Spy(FakeLauncher):
        def launch(self, command, *, env, cwd, timeout_seconds):
            seen.update(json.loads(Path(env["CADSTUDIO_REQUEST_FILE"]).read_text()))
            return super().launch(
                command, env=env, cwd=cwd, timeout_seconds=timeout_seconds
            )

    make(tmp_path, fake_cmd, Spy(ok_response())).execute(
        "create_sphere", {"radius": {"value": 2, "unit": "cm"}}
    )
    assert seen["params"] == {"radius": 20.0}


def test_missing_response_file_is_process_failed_even_with_exit_zero(
    tmp_path, fake_cmd
):
    result = make(tmp_path, fake_cmd, FakeLauncher(None, returncode=0)).execute(
        "create_sphere", {"radius": mm(5)}
    )
    assert result.error.code == ErrorCode.CAD_PROCESS_FAILED


@pytest.mark.parametrize(
    "raw",
    [
        "not json at all",
        "{}",
        json.dumps({"protocol_version": 1, "ok": True, "bogus": 1}),
        json.dumps({**ok_response(), "protocol_version": 99}),
    ],
)
def test_garbage_response_is_process_failed(tmp_path, fake_cmd, raw):
    result = make(tmp_path, fake_cmd, FakeLauncher(raw=raw, returncode=0)).execute(
        "create_sphere", {"radius": mm(5)}
    )
    assert result.error.code == ErrorCode.CAD_PROCESS_FAILED


def test_failure_payload_with_exit_zero_is_not_success(tmp_path, fake_cmd):
    response = {
        "protocol_version": 1,
        "ok": False,
        "data": None,
        "warnings": [],
        "diagnostics": {},
        "error": {
            "code": "GEOMETRY_VALIDATION_FAILED",
            "message": "bad",
            "details": {},
        },
    }
    result = make(tmp_path, fake_cmd, FakeLauncher(response, returncode=0)).execute(
        "create_sphere", {"radius": mm(5)}
    )
    assert not result.ok and result.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED


def test_unknown_runtime_error_code_becomes_execution_failed(tmp_path, fake_cmd):
    response = {
        "protocol_version": 1,
        "ok": False,
        "data": None,
        "warnings": [],
        "diagnostics": {},
        "error": {"code": "SOMETHING_ODD", "message": "x", "details": {}},
    }
    result = make(tmp_path, fake_cmd, FakeLauncher(response)).execute(
        "create_sphere", {"radius": mm(5)}
    )
    assert result.error.code == ErrorCode.EXECUTION_FAILED


def test_success_flag_with_nonzero_exit_is_not_success(tmp_path, fake_cmd):
    result = make(
        tmp_path, fake_cmd, FakeLauncher(ok_response(), returncode=3)
    ).execute("create_sphere", {"radius": mm(5)})
    assert result.error.code == ErrorCode.CAD_PROCESS_FAILED


@pytest.mark.parametrize(
    "status,checks",
    [("fail", None), ("pass", []), ("pass", [{"id": "v", "status": "fail"}])],
)
def test_failing_or_empty_validation_report_is_not_success(
    tmp_path, fake_cmd, status, checks
):
    result = make(
        tmp_path, fake_cmd, FakeLauncher(ok_response(status, checks))
    ).execute("create_sphere", {"radius": mm(5)})
    assert result.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED


def test_success_requires_document_on_disk(tmp_path, fake_cmd):
    result = make(
        tmp_path, fake_cmd, FakeLauncher(ok_response(), create_doc=False)
    ).execute("create_sphere", {"radius": mm(5)})
    assert result.error.code == ErrorCode.VALIDATION_FAILED


def test_timeout_maps_to_execution_timeout_and_is_retryable(tmp_path, fake_cmd):
    result = make(tmp_path, fake_cmd, FakeLauncher(timed_out=True)).execute(
        "create_sphere", {"radius": mm(5)}
    )
    assert result.error.code == ErrorCode.EXECUTION_TIMEOUT and result.error.retryable


def test_missing_executable_is_cad_not_installed(tmp_path):
    launcher = FakeLauncher(ok_response())
    ex = PrimitiveExecutor(
        tmp_path / "ws", freecad_cmd=tmp_path / "nope", launcher=launcher
    )
    result = ex.execute("create_sphere", {"radius": mm(5)})
    assert result.error.code == ErrorCode.CAD_NOT_INSTALLED and launcher.calls == 0


def test_start_failure_is_cad_not_installed(tmp_path, fake_cmd):
    class Broken:
        def launch(self, *a, **k):
            raise PermissionError("denied")

    result = make(tmp_path, fake_cmd, Broken()).execute(
        "create_sphere", {"radius": mm(5)}
    )
    assert result.error.code == ErrorCode.CAD_NOT_INSTALLED


def test_success_envelope_and_idempotent_replay(tmp_path, fake_cmd):
    launcher = FakeLauncher(ok_response())
    ex = make(tmp_path, fake_cmd, launcher)
    op_id = "op_" + "a" * 32
    first = ex.execute("create_sphere", {"radius": mm(5)}, operation_id=op_id)
    second = ex.execute("create_sphere", {"radius": mm(5)}, operation_id=op_id)
    assert first.ok and second.ok and launcher.calls == 1
    assert second.warnings[0].code == "IDEMPOTENT_REPLAY"
    assert second.data == first.data
    assert (
        first.diagnostics.operation_id == op_id
        and first.diagnostics.adapter_id == "freecad"
    )


def test_same_operation_id_with_different_input_conflicts(tmp_path, fake_cmd):
    launcher = FakeLauncher(ok_response())
    ex = make(tmp_path, fake_cmd, launcher)
    op_id = "op_" + "b" * 32
    ex.execute("create_sphere", {"radius": mm(5)}, operation_id=op_id)
    result = ex.execute("create_sphere", {"radius": mm(6)}, operation_id=op_id)
    assert result.error.code == ErrorCode.CONFLICT and launcher.calls == 1


def test_bad_operation_id_rejected(tmp_path, fake_cmd):
    result = make(tmp_path, fake_cmd, FakeLauncher(ok_response())).execute(
        "create_sphere", {"radius": mm(5)}, operation_id="../x"
    )
    assert result.error.code == ErrorCode.INVALID_PARAMETERS


def test_run_directory_is_cleaned_up(tmp_path, fake_cmd):
    make(tmp_path, fake_cmd, FakeLauncher(ok_response())).execute(
        "create_sphere", {"radius": mm(5)}
    )
    assert list((tmp_path / "ws" / "runs").iterdir()) == []


def test_sanitize_output_truncates_and_masks():
    text = sanitize_output("x" * 10_000 + " api_key=SECRET123 token: abc")
    assert len(text) < 4100 and "SECRET123" not in text and "abc" not in text
    assert sanitize_output(None) == "" and sanitize_output(b"hi") == "hi"


def test_executor_module_does_not_import_freecad():
    import sys

    assert "FreeCAD" not in sys.modules
    assert os.path.isfile(
        Path(__file__).parents[2] / "cad_engine" / "runtime" / "freecad_runtime.py"
    )


def test_runtime_validator_flags_mismatch_without_freecad():
    """The runtime's C14 validator is plain Python over duck-typed objects."""
    import importlib.util
    from types import SimpleNamespace as NS

    spec = importlib.util.spec_from_file_location(
        "freecad_runtime",
        Path(__file__).parents[2] / "cad_engine" / "runtime" / "freecad_runtime.py",
    )
    runtime = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runtime)  # imports nothing from FreeCAD at load time

    shape = NS(
        isNull=lambda: False,
        isValid=lambda: True,
        Solids=[1],
        Volume=1000.0,
        BoundBox=NS(XLength=10.0, YLength=10.0, ZLength=10.5),
    )
    obj = NS(Name="Box", State=[], Shape=shape)
    doc = NS(getObject=lambda name: obj)
    report = runtime.validate_object(
        doc, obj, {"bbox": (10, 10, 10), "volume": 1000.0}, 0.01, 1e-4
    )
    by_id = {c["id"]: c for c in report["checks"]}
    assert report["status"] == "fail"
    assert by_id["bbox_z"]["status"] == "fail" and by_id["bbox_x"]["status"] == "pass"
    assert by_id["volume"]["status"] == "pass"


def test_call_timeout_cap_lowers_the_launch_limit_but_never_raises_it(
    tmp_path, fake_cmd
):
    from common.cancellation import call_timeout_cap, use_call_timeout

    seen = []

    class Spy(FakeLauncher):
        def launch(self, command, *, env, cwd, timeout_seconds):
            seen.append(timeout_seconds)
            return super().launch(
                command, env=env, cwd=cwd, timeout_seconds=timeout_seconds
            )

    ex = PrimitiveExecutor(
        tmp_path / "ws",
        freecad_cmd=fake_cmd,
        timeout_seconds=60,
        launcher=Spy(ok_response()),
    )
    ex.execute("create_sphere", {"radius": mm(5)}, document_name="a")
    with use_call_timeout(30):
        ex.execute("create_sphere", {"radius": mm(5)}, document_name="b")
        with use_call_timeout(500):  # an inner block cannot loosen the outer cap
            ex.execute("create_sphere", {"radius": mm(5)}, document_name="c")
    with use_call_timeout(
        90
    ):  # above the executor's own limit: the executor's limit stays
        ex.execute("create_sphere", {"radius": mm(5)}, document_name="d")
    assert seen == [60, 30, 30, 60] and call_timeout_cap() is None


def test_a_capped_call_that_expires_reports_the_capped_limit(tmp_path, fake_cmd):
    from common.cancellation import use_call_timeout

    ex = PrimitiveExecutor(
        tmp_path / "ws",
        freecad_cmd=fake_cmd,
        timeout_seconds=60,
        launcher=FakeLauncher(timed_out=True),
    )
    with use_call_timeout(30):
        result = ex.execute("create_sphere", {"radius": mm(5)})
    assert (
        result.error.code == ErrorCode.EXECUTION_TIMEOUT
        and result.error.retryable
        and "30 s" in result.error.message
    )
