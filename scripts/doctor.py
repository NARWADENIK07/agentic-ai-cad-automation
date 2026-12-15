"""Project health check (F00).

Usage:
    python scripts/doctor.py          # readable report
    python scripts/doctor.py --json   # machine-readable report

Exit code 0 when every required check passes, 1 otherwise. Optional items
(PostgreSQL, Redis, Ollama, packages needed only by later features) are
reported as WARN and never change the exit code.

The report contains no secrets. Paths are printed only for executables and
the output directory this project itself uses.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys

from importlib import metadata
from pathlib import Path
from typing import Any, Callable


PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Allow `python scripts/doctor.py` to import the backend package.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.core.environment_check import (  # noqa: E402
    check_git,
    check_output_directory,
    check_python,
    find_freecad_cmd,
)


PROJECT_NAME = "Agentic AI CAD Automation"

# name -> minimum major version (None means any version).
REQUIRED_PACKAGES: dict[str, int | None] = {
    "fastapi": None,
    "pydantic": 2,
    "pydantic-settings": None,
    "uvicorn": None,
    "httpx": None,
    "pytest": None,
}

# Needed by later features; absence is reported but is not a failure yet.
OPTIONAL_PACKAGES: tuple[str, ...] = (
    "ruff",
    "SQLAlchemy",
    "alembic",
    "langgraph",
    "PySide6",
)

OPTIONAL_SERVICES: dict[str, int] = {
    "PostgreSQL": 5432,
    "Redis": 6379,
    "Ollama": 11434,
}

SERVICE_PROBE_TIMEOUT_SECONDS = 0.5
FREECAD_PROBE_TIMEOUT_SECONDS = 120
FREECAD_PROBE_MARKER = "DOCTOR_FREECAD:"
FREECAD_PROBE_CODE = (
    "import sys, FreeCAD; "
    "v = '.'.join(str(p) for p in FreeCAD.Version()[:3]); "
    f"print('{FREECAD_PROBE_MARKER}' + v + '|' + sys.version.split()[0])"
)


def _package_version(name: str) -> str | None:
    """Return the installed version of a distribution, or None."""
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _probe_freecad(executable: Path) -> tuple[str, str]:
    """
    Ask a FreeCAD command-line executable for its version and bundled Python.

    Returns (freecad_version, bundled_python_version). Raises RuntimeError
    when FreeCAD does not report the probe marker.
    """
    result = subprocess.run(
        [str(executable), "-c", FREECAD_PROBE_CODE],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=FREECAD_PROBE_TIMEOUT_SECONDS,
        check=False,
        shell=False,
    )

    for line in result.stdout.splitlines():
        if FREECAD_PROBE_MARKER in line:
            payload = line.split(FREECAD_PROBE_MARKER, 1)[1]
            version, _, python_version = payload.partition("|")
            return version.strip(), python_version.strip()

    raise RuntimeError(
        "FreeCAD started but did not report its version "
        f"(exit code {result.returncode})."
    )


def _probe_port(port: int) -> bool:
    """Return True when something accepts TCP connections on localhost."""
    try:
        with socket.create_connection(
            ("127.0.0.1", port),
            timeout=SERVICE_PROBE_TIMEOUT_SECONDS,
        ):
            return True
    except OSError:
        return False


def check_required_packages() -> list[dict[str, Any]]:
    """One check per required package; a missing package is a failure."""
    checks: list[dict[str, Any]] = []

    for name, minimum_major in REQUIRED_PACKAGES.items():
        version = _package_version(name)

        if version is None:
            checks.append(
                {
                    "id": f"package:{name}",
                    "name": f"Package {name}",
                    "required": True,
                    "status": "FAIL",
                    "message": "Not installed. Run: pip install -r requirements.txt",
                }
            )
            continue

        major = _major_version(version)

        if minimum_major is not None and (major is None or major < minimum_major):
            checks.append(
                {
                    "id": f"package:{name}",
                    "name": f"Package {name}",
                    "required": True,
                    "status": "FAIL",
                    "version": version,
                    "message": f"Version {minimum_major}.x or newer is required.",
                }
            )
            continue

        checks.append(
            {
                "id": f"package:{name}",
                "name": f"Package {name}",
                "required": True,
                "status": "PASS",
                "version": version,
                "message": "Installed.",
            }
        )

    return checks


def check_optional_packages() -> list[dict[str, Any]]:
    """Optional packages: reported as WARN when missing, never failing."""
    checks: list[dict[str, Any]] = []

    for name in OPTIONAL_PACKAGES:
        version = _package_version(name)

        checks.append(
            {
                "id": f"optional-package:{name}",
                "name": f"Optional package {name}",
                "required": False,
                "status": "PASS" if version else "WARN",
                **({"version": version} if version else {}),
                "message": (
                    "Installed."
                    if version
                    else "Not installed. Needed by a later feature."
                ),
            }
        )

    return checks


def check_freecad() -> dict[str, Any]:
    """FreeCAD executable and version. Required."""
    name = "FreeCAD"
    configured = os.getenv("FREECAD_CMD")

    # An explicitly configured path must exist. Do not silently fall back.
    if configured and not Path(configured).expanduser().is_file():
        return {
            "id": "freecad",
            "name": name,
            "required": True,
            "status": "FAIL",
            "message": (
                "FREECAD_CMD is set but does not point to a file. "
                "Correct it or unset it."
            ),
        }

    executable = find_freecad_cmd()

    if executable is None:
        return {
            "id": "freecad",
            "name": name,
            "required": True,
            "status": "FAIL",
            "message": (
                "FreeCAD command-line executable not found. "
                "Set FREECAD_CMD to its full path."
            ),
        }

    try:
        version, bundled_python = _probe_freecad(Path(executable))
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        return {
            "id": "freecad",
            "name": name,
            "required": True,
            "status": "FAIL",
            "executable": str(executable),
            "message": str(exc),
        }

    return {
        "id": "freecad",
        "name": name,
        "required": True,
        "status": "PASS",
        "version": version,
        "executable": str(executable),
        "bundled_python_version": bundled_python,
        "message": "FreeCAD runs and reports its version.",
    }


def check_optional_services() -> list[dict[str, Any]]:
    """Local services the project may use later. Never failing."""
    checks: list[dict[str, Any]] = []

    for name, port in OPTIONAL_SERVICES.items():
        reachable = _probe_port(port)

        checks.append(
            {
                "id": f"service:{name.lower()}",
                "name": f"Optional service {name}",
                "required": False,
                "status": "PASS" if reachable else "WARN",
                "message": (
                    f"Reachable on 127.0.0.1:{port}."
                    if reachable
                    else f"Not running on 127.0.0.1:{port}. Optional."
                ),
            }
        )

    return checks


def _major_version(version: str) -> int | None:
    head = version.split(".", 1)[0]
    return int(head) if head.isdigit() else None


def _run_safely(
    check_id: str,
    name: str,
    runner: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    """Run one check; an unexpected error becomes a FAIL, never a traceback."""
    try:
        result = runner()
    except Exception as exc:  # noqa: BLE001 - doctor must always report.
        return {
            "id": check_id,
            "name": name,
            "required": True,
            "status": "FAIL",
            "message": f"Check could not run ({type(exc).__name__}).",
        }

    result.setdefault("id", check_id)
    result.setdefault("required", True)
    return result


def build_report() -> dict[str, Any]:
    """Run every check and assemble the report."""
    checks: list[dict[str, Any]] = [
        _run_safely("python", "Application Python", check_python),
        _run_safely("git", "Git", check_git),
        _run_safely("freecad", "FreeCAD", check_freecad),
        _run_safely(
            "output-directory",
            "Output directory",
            check_output_directory,
        ),
    ]

    checks.extend(check_required_packages())
    checks.extend(check_optional_packages())
    checks.extend(check_optional_services())

    for check in checks:
        check.setdefault("required", True)

    failed = [
        check for check in checks if check["required"] and check["status"] == "FAIL"
    ]
    warnings = [check for check in checks if check["status"] == "WARN"]

    return {
        "project": PROJECT_NAME,
        "status": "READY" if not failed else "NOT READY",
        "total_checks": len(checks),
        "failed_checks": len(failed),
        "warning_checks": len(warnings),
        "checks": checks,
    }


def _print_readable(report: dict[str, Any]) -> None:
    print()
    print("=" * 60)
    print(f"  {PROJECT_NAME} - DOCTOR")
    print("=" * 60)

    for check in report["checks"]:
        print(f"\n[{check['status']}] {check['name']}")

        for key in ("version", "bundled_python_version", "executable", "path"):
            if key in check:
                print(f"    {key.replace('_', ' ').capitalize()}: {check[key]}")

        print(f"    {check['message']}")

    print("\n" + "=" * 60)
    print(f"Final status: {report['status']}")
    print(
        f"Required failures: {report['failed_checks']} "
        f"of {report['total_checks']} checks; "
        f"warnings: {report['warning_checks']}"
    )
    print("=" * 60)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the development environment.")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the report as JSON.",
    )
    args = parser.parse_args(argv)

    report = build_report()

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        _print_readable(report)

    return 0 if report["status"] == "READY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
