
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[3]
OUTPUT_DIR = PROJECT_ROOT / "output"



def find_freecad_cmd() -> Path | None:
    """Find the FreeCAD command-line executable without resolving Snap symlinks."""

    candidates: list[Path] = []

    # Explicit user configuration takes priority.
    configured = os.getenv("FREECAD_CMD")
    if configured:
        candidates.append(Path(configured).expanduser())

    # Search PATH.
    for executable in ("freecadcmd", "freecad.cmd", "freecadcmd.exe"):
        path_executable = shutil.which(executable)
        if path_executable:
            candidates.append(Path(path_executable))

    # Search common Windows installation locations.
    program_files = Path(os.getenv("ProgramFiles", r"C:\Program Files"))

    if program_files.exists():
        candidates.extend(
            program_files.glob("FreeCAD*/bin/freecadcmd.exe")
        )

    checked: set[str] = set()

    for candidate in candidates:
        # IMPORTANT: abspath preserves the Snap launcher path.
        normalized = os.path.abspath(str(candidate))

        if normalized in checked:
            continue

        checked.add(normalized)

        if candidate.is_file():
            return Path(normalized)

    return None



def check_python() -> dict[str, Any]:
    """Check the application's Python interpreter."""

    version = sys.version_info

    return {
        "name": "Application Python",
        "status": "PASS" if version >= (3, 11) else "FAIL",
        "version": sys.version.split()[0],
        "executable": sys.executable,
        "message": (
            "Python version is supported."
            if version >= (3, 11)
            else "Python 3.11 or newer is required."
        ),
    }


def check_git() -> dict[str, Any]:
    """Check Git installation."""

    git_path = shutil.which("git")

    if not git_path:
        return {
            "name": "Git",
            "status": "FAIL",
            "message": "Git was not found in PATH.",
        }

    try:
        result = subprocess.run(
            [git_path, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )

        return {
            "name": "Git",
            "status": "PASS",
            "version": result.stdout.strip(),
            "executable": git_path,
            "message": "Git is available.",
        }

    except (subprocess.SubprocessError, OSError) as exc:
        return {
            "name": "Git",
            "status": "FAIL",
            "message": str(exc),
        }


def check_freecad() -> dict[str, Any]:
    """Check whether FreeCAD command-line executable exists."""

    executable = find_freecad_cmd()

    if executable is None:
        return {
            "name": "FreeCAD",
            "status": "FAIL",
            "message": (
                "FreeCAD command-line executable not found. "
                "Set FREECAD_CMD to its full path."
            ),
        }

    return {
        "name": "FreeCAD",
        "status": "PASS",
        "executable": str(executable),
        "message": "FreeCAD command-line executable found.",
    }


def check_output_directory() -> dict[str, Any]:
    """Check whether the project output directory is writable."""

    try:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

        with tempfile.NamedTemporaryFile(
            dir=OUTPUT_DIR,
            prefix=".doctor_",
            delete=True,
        ):
            pass

        return {
            "name": "Output directory",
            "status": "PASS",
            "path": str(OUTPUT_DIR),
            "message": "Output directory is writable.",
        }

    except OSError as exc:
        return {
            "name": "Output directory",
            "status": "FAIL",
            "path": str(OUTPUT_DIR),
            "message": str(exc),
        }


def run_environment_check() -> dict[str, Any]:
    """Run all environment checks."""

    checks = [
        check_python(),
        check_git(),
        check_freecad(),
        check_output_directory(),
    ]

    failed = sum(
        check["status"] == "FAIL"
        for check in checks
    )

    return {
        "project": "Agentic AI CAD Automation",
        "checks": checks,
        "total_checks": len(checks),
        "failed_checks": failed,
        "status": "READY" if failed == 0 else "NOT READY",
    }
