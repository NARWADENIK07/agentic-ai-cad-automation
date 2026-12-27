"""Which test files a CI job runs: the groups of the ``tests`` job in ``.github/workflows/security.yml`` (CH-9).

    python scripts/ci_tests.py 1          # the files of group 1, on one line
    python scripts/ci_tests.py security   # tests/security

Every ``test_*.py`` under ``tests`` is in exactly one group. A new file needs no change here: it gets a place by itself.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECURITY = "security"
NUMBERED = ("1", "2", "3", "4")
GROUPS = (*NUMBERED, SECURITY)

# Seconds per file, measured on 2026-12-26, only to make the groups about equally long. A wrong or missing number
# makes a group slower, it never leaves a file out.
SECONDS = {
    "tests/api/test_drawing_export_api.py": 46,
    "tests/api/test_drawing_layout_api.py": 35,
    "tests/api/test_drawing_sheets_api.py": 20,
    "tests/api/test_multi_parameter_changes.py": 20,
    "tests/bridge/test_connection.py": 16,
    "tests/api/test_drawing_jobs.py": 13,
    "tests/api/test_changes.py": 11,
    "tests/api/test_jobs.py": 8,
    "tests/bridge/test_hostile_bridge.py": 7,
    "tests/unit/test_drawing_dxf_text.py": 7,
    "tests/bridge/test_bridge_flow.py": 7,
    "tests/api/test_change_without_effect.py": 7,
    "tests/api/test_workflow_runs.py": 6,
    "tests/api/test_auth.py": 6,
    "tests/desktop/test_parity.py": 5,
    "tests/adapters/test_live_adapter.py": 5,
    "tests/api/test_project_screens_api.py": 5,
    "tests/api/test_batches_api.py": 4,
}
OTHER_SECONDS = 0.4


def groups(root: Path = ROOT) -> dict[str, list[str]]:
    """Every test file by group: the longest first, each to the group that has the least to do."""
    files = sorted(
        p.relative_to(root).as_posix() for p in root.glob("tests/**/test_*.py")
    )
    out: dict[str, list[str]] = {name: [] for name in GROUPS}
    load = dict.fromkeys(NUMBERED, 0.0)
    for file in sorted(files, key=lambda f: (-SECONDS.get(f, OTHER_SECONDS), f)):
        if file.startswith("tests/security/"):
            out[SECURITY].append(file)
            continue
        name = min(NUMBERED, key=lambda n: (load[n], n))
        out[name].append(file)
        load[name] += SECONDS.get(file, OTHER_SECONDS)
    return {name: sorted(members) for name, members in out.items()}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or args[0] not in GROUPS:
        print(
            f"usage: python scripts/ci_tests.py {{{'|'.join(GROUPS)}}}", file=sys.stderr
        )
        return 2
    print(" ".join(groups()[args[0]]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
