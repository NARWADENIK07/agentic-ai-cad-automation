"""Tests for scripts/doctor.py (F00)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys

from pathlib import Path

import pytest


DOCTOR_PATH = Path(__file__).resolve().parents[2] / "scripts" / "doctor.py"

FAKE_FREECAD = Path("/fake/freecadcmd")
REQUIRED_STATUS_VALUES = {"PASS", "WARN", "FAIL"}


@pytest.fixture(scope="module")
def doctor():
    spec = importlib.util.spec_from_file_location("doctor_script", DOCTOR_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def freecad_found(doctor, monkeypatch):
    """Pretend FreeCAD is installed and answers its version probe."""
    monkeypatch.delenv("FREECAD_CMD", raising=False)
    monkeypatch.setattr(doctor, "find_freecad_cmd", lambda: FAKE_FREECAD)
    monkeypatch.setattr(
        doctor,
        "_probe_freecad",
        lambda executable: ("1.1.4", "3.12.3"),
    )


def _check(report: dict, check_id: str) -> dict:
    matches = [c for c in report["checks"] if c["id"] == check_id]
    assert len(matches) == 1, check_id
    return matches[0]


def test_json_report_has_stable_shape(doctor, freecad_found, capsys):
    exit_code = doctor.main(["--json"])

    report = json.loads(capsys.readouterr().out)

    assert report["status"] in {"READY", "NOT READY"}
    assert exit_code == (0 if report["status"] == "READY" else 1)
    assert report["total_checks"] == len(report["checks"])
    assert {"python", "git", "freecad", "output-directory"} <= {
        c["id"] for c in report["checks"]
    }

    for check in report["checks"]:
        assert set(check) >= {"id", "name", "required", "status", "message"}
        assert check["status"] in REQUIRED_STATUS_VALUES


def test_freecad_version_and_bundled_python_are_reported(
    doctor, freecad_found
):
    check = _check(doctor.build_report(), "freecad")

    assert check["status"] == "PASS"
    assert check["version"] == "1.1.4"
    assert check["bundled_python_version"] == "3.12.3"
    assert check["executable"] == str(FAKE_FREECAD)


def test_wrong_configured_freecad_path_is_a_required_failure(
    doctor, monkeypatch, tmp_path, capsys
):
    missing = tmp_path / "does_not_exist" / "freecadcmd"
    monkeypatch.setenv("FREECAD_CMD", str(missing))

    exit_code = doctor.main(["--json"])

    report = json.loads(capsys.readouterr().out)
    check = _check(report, "freecad")

    assert exit_code == 1
    assert report["status"] == "NOT READY"
    assert check["status"] == "FAIL"
    assert check["required"] is True
    assert "does not point to a file" in check["message"]


def test_missing_freecad_is_a_required_failure(doctor, monkeypatch):
    monkeypatch.delenv("FREECAD_CMD", raising=False)
    monkeypatch.setattr(doctor, "find_freecad_cmd", lambda: None)

    report = doctor.build_report()
    check = _check(report, "freecad")

    assert check["status"] == "FAIL"
    assert report["status"] == "NOT READY"


def test_freecad_probe_failure_is_reported_not_raised(
    doctor, monkeypatch, capsys
):
    monkeypatch.delenv("FREECAD_CMD", raising=False)
    monkeypatch.setattr(doctor, "find_freecad_cmd", lambda: FAKE_FREECAD)

    def broken_probe(executable):
        raise RuntimeError("FreeCAD started but did not report its version.")

    monkeypatch.setattr(doctor, "_probe_freecad", broken_probe)

    exit_code = doctor.main(["--json"])

    report = json.loads(capsys.readouterr().out)

    assert exit_code == 1
    assert _check(report, "freecad")["status"] == "FAIL"


def test_missing_required_package_fails(doctor, freecad_found, monkeypatch):
    def fake_version(name):
        return None if name == "fastapi" else "1.0.0"

    monkeypatch.setattr(doctor, "_package_version", fake_version)

    check = _check(doctor.build_report(), "package:fastapi")

    assert check["status"] == "FAIL"
    assert check["required"] is True


def test_pydantic_below_version_two_fails(doctor, freecad_found, monkeypatch):
    def fake_version(name):
        return "1.10.13" if name == "pydantic" else "9.9.9"

    monkeypatch.setattr(doctor, "_package_version", fake_version)

    check = _check(doctor.build_report(), "package:pydantic")

    assert check["status"] == "FAIL"
    assert "2.x or newer" in check["message"]


def test_optional_items_never_change_the_exit_code(
    doctor, freecad_found, monkeypatch
):
    required_names = set(doctor.REQUIRED_PACKAGES)

    def fake_version(name):
        if name in required_names:
            return "2.0.0"
        return None  # every optional package is missing

    monkeypatch.setattr(doctor, "_package_version", fake_version)
    monkeypatch.setattr(doctor, "_probe_port", lambda port: False)

    report = doctor.build_report()

    assert report["failed_checks"] == 0
    assert report["status"] == "READY"
    assert report["warning_checks"] > 0
    assert _check(report, "service:postgresql")["status"] == "WARN"
    assert _check(report, "optional-package:PySide6")["status"] == "WARN"
    assert doctor.main([]) == 0


def test_unexpected_check_error_becomes_a_failure(doctor, freecad_found, monkeypatch):
    def explode():
        raise ValueError("secret detail that must not leak")

    monkeypatch.setattr(doctor, "check_git", explode)

    check = _check(doctor.build_report(), "git")

    assert check["status"] == "FAIL"
    assert "secret detail" not in check["message"]
    assert "ValueError" in check["message"]


def test_cli_json_output_is_parseable_in_a_subprocess():
    completed = subprocess.run(
        [sys.executable, str(DOCTOR_PATH), "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
        check=False,
    )

    report = json.loads(completed.stdout)

    assert completed.returncode == (0 if report["status"] == "READY" else 1)
    assert report["project"] == "Agentic AI CAD Automation"


@pytest.mark.freecad
def test_real_freecad_probe_reports_a_version(doctor, monkeypatch):
    monkeypatch.delenv("FREECAD_CMD", raising=False)

    check = doctor.check_freecad()

    assert check["status"] == "PASS"
    assert check["version"].startswith("1.")
    assert check["bundled_python_version"]
