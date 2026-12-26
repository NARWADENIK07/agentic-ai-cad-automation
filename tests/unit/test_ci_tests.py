"""CH-9: the CI jobs together run every test file, each file once."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import yaml

from scripts.ci_tests import GROUPS, ROOT, SECONDS, groups, main

WORKFLOW = ROOT / ".github" / "workflows" / "security.yml"


def test_every_test_file_is_in_exactly_one_group():
    on_disk = [
        p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").rglob("test_*.py")
    ]
    placed = Counter(f for members in groups().values() for f in members)
    assert placed == Counter(on_disk)
    assert all(groups().values())


def test_a_new_file_gets_a_place_by_itself(tmp_path: Path):
    for name in ("unit/test_new.py", "security/test_new.py", "new/folder/test_new.py"):
        file = tmp_path / "tests" / name
        file.parent.mkdir(parents=True)
        file.touch()
    made = groups(tmp_path)
    assert made["security"] == ["tests/security/test_new.py"]
    assert sum(len(m) for m in made.values()) == 3


def test_the_measured_files_still_exist():
    assert [f for f in SECONDS if not (ROOT / f).is_file()] == []


def test_an_unknown_group_is_an_error_and_not_an_empty_list(capsys):
    assert main(["5"]) == 2
    assert capsys.readouterr().out == ""


def test_the_job_python_is_green_only_with_lint_and_every_group():
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    assert set(jobs) == {"tests", "lint", "python", "dependency-audit", "clean-install"}
    assert jobs["python"]["needs"] == ["lint", "tests"]
    assert jobs["python"]["if"] == "always()"
    check = jobs["python"]["steps"][0]["run"]
    assert "needs.lint.result" in check and "needs.tests.result" in check
    assert '"success success"' in check
    assert jobs["tests"]["strategy"]["matrix"]["group"] == list(GROUPS)
    run = jobs["tests"]["steps"][-1]["run"]
    assert '-m "not freecad and not integration and not ollama and not onshape"' in run
