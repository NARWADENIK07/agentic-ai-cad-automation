"""Fail a commit when a tracked, non-generated file grows too much in one commit (F28 chore).

    python scripts/check_growth.py            # checks the staged changes
    python scripts/check_growth.py --install  # makes git run it before every commit (core.hooksPath=.githooks)

Limits: a file may grow by at most 5,000 lines or 1 MiB per commit. Generated and binary files are exempt (patterns
below). Why: commit d735b92 inflated docs/plan/CONTRACTS.md from 56 KB to 43 MB and nobody noticed for a feature.
A real need for a big file: split it, add it to ``EXEMPT``, or commit with ``CADSTUDIO_ALLOW_GROWTH=<path>`` set.
"""

from __future__ import annotations

import fnmatch
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

MAX_LINES = 5_000
MAX_BYTES = 1024 * 1024
EXEMPT = (
    "*.png",
    "*.jpg",
    "*.pdf",
    "*.gif",
    "*.ico",
    "*.woff2",
    "*.glb",
    "*.step",
    "*.FCStd",
    "package-lock.json",
    "*/package-lock.json",
    "docs/openapi.json",
    "apps/web/src/services/api-schema.ts",
)


@dataclass(frozen=True)
class Change:
    path: str
    added: int
    deleted: int
    old_bytes: int
    new_bytes: int


def violations(changes: list[Change], allowed: set[str] | None = None) -> list[str]:
    allowed = allowed or set()
    out: list[str] = []
    for c in changes:
        if c.path in allowed or any(
            fnmatch.fnmatch(c.path, pattern) for pattern in EXEMPT
        ):
            continue
        if c.added - c.deleted > MAX_LINES:
            out.append(
                f"{c.path}: grows by {c.added - c.deleted} lines (limit {MAX_LINES})"
            )
        elif c.new_bytes - c.old_bytes > MAX_BYTES:
            out.append(
                f"{c.path}: grows by {c.new_bytes - c.old_bytes} bytes (limit {MAX_BYTES})"
            )
    return out


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=True
    ).stdout


def _size(spec: str) -> int:
    try:
        return int(_git("cat-file", "-s", spec).strip())
    except subprocess.CalledProcessError:
        return 0  # the file is new (or deleted)


def staged_changes() -> list[Change]:
    changes = []
    for row in _git("diff", "--cached", "--numstat", "--no-renames").splitlines():
        added, deleted, path = row.split("\t", 2)
        if added == "-":  # binary: only the byte limit applies
            added = deleted = "0"
        changes.append(
            Change(
                path, int(added), int(deleted), _size(f"HEAD:{path}"), _size(f":{path}")
            )
        )
    return changes


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if "--install" in args:
        hook = Path(".githooks/pre-commit")
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(
            "#!/bin/sh\nexec python3 scripts/check_growth.py\n",
            encoding="utf-8",
            newline="\n",
        )
        hook.chmod(0o755)
        subprocess.run(["git", "config", "core.hooksPath", ".githooks"], check=True)
        print("installed: git now runs scripts/check_growth.py before each commit")
        return 0
    allowed = {p for p in os.environ.get("CADSTUDIO_ALLOW_GROWTH", "").split(",") if p}
    bad = violations(staged_changes(), allowed)
    for line in bad:
        print(f"commit refused, {line}", file=sys.stderr)
    if bad:
        print(
            "If this is intended: set CADSTUDIO_ALLOW_GROWTH=<path> for one commit, and say why in the message.",
            file=sys.stderr,
        )
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
