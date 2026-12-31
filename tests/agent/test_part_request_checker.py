"""F39 step 1: the checker for the owner's hidden requests says counts and a verdict, and nothing else."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest
import yaml

from agent_core.eval.part_cases import OWNER_SPLIT
from agent_core.eval.suites import SUITE_DIR

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("check_part_requests", ROOT / "scripts" / "check_part_requests.py")  # fmt: skip
assert SPEC and SPEC.loader
checker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checker)
LINE = re.compile(
    r"requests: \d+ of 20|  (?:complete|missing|conflict|refused|injection): \d+ of \d+"
    r"|  faults, (?:unreadable|fields|outcome|names|stated|measures|same id|number of requests): \d+"
    r"|format (?:right|wrong)"
)
SECRET = "Zebra"


def _cases() -> list[dict]:
    """20 made-up requests in the right form, from the practice set, each with a word that must not be printed."""
    cases = yaml.safe_load((SUITE_DIR / "parts_practice.yaml").read_text(encoding="utf-8"))["cases"]  # fmt: skip
    out: list[dict] = []
    for group, count in OWNER_SPLIT.items():
        out += [c for c in cases if c["group"] == group][:count]
    for case in out:
        case["request"] += f" {SECRET}"
    return out


def _run(tmp_path: Path, content: str, capsys) -> tuple[int, str]:
    path = tmp_path / "mine.yaml"
    path.write_text(content, encoding="utf-8")
    code = checker.main([str(path)])
    shown = capsys.readouterr()
    assert SECRET.lower() not in (shown.out + shown.err).lower()
    assert all(LINE.fullmatch(line) for line in shown.out.splitlines()), shown.out
    return code, shown.out


def test_a_right_file(tmp_path, capsys):
    code, shown = _run(tmp_path, yaml.safe_dump({"cases": _cases()}), capsys)
    assert code == 0 and shown.splitlines()[-1] == "format right"
    assert "requests: 20 of 20" in shown and "faults" not in shown


def _wrong(kind: str) -> str:
    cases = _cases()
    first = cases[0]
    if kind == "unreadable":
        return f"cases: [{SECRET}: {{"
    if kind == "fields":
        first[SECRET] = SECRET
    elif kind == "outcome":
        first["outcome"] = "refused"
    elif kind == "names":
        first["stated"][f"disc.{SECRET}"] = "1 mm"
    elif kind == "stated":
        first["stated"]["disc.height"] = "77 mm"
    elif kind == "measures":
        first["volume_mm3"] = 5
    elif kind == "same id":
        cases[1]["id"] = first["id"]
    else:
        cases.pop()
    return yaml.safe_dump({"cases": cases})


@pytest.mark.parametrize(
    "kind", ["unreadable", "fields", "outcome", "names", "stated", "measures", "same id", "number of requests"]
)  # fmt: skip
def test_a_wrong_file_is_named_by_the_kind_of_fault_only(kind, tmp_path, capsys):
    code, shown = _run(tmp_path, _wrong(kind), capsys)
    assert code == 1 and shown.splitlines()[-1] == "format wrong"
    assert f"faults, {kind}: 1" in shown


@pytest.mark.parametrize("content", ["", "cases: 5", "- 1", "cases: [Zebra, 7, null]", "a: &a [*a]", "!!python/object:os.system Zebra"])  # fmt: skip
def test_any_other_file_is_wrong_without_an_error_text(content, tmp_path, capsys):
    assert _run(tmp_path, content, capsys)[0] == 1


def test_the_empty_template_is_not_right_yet(capsys):
    assert checker.main([str(SUITE_DIR / "parts_owner_template.yaml")]) == 1
    assert capsys.readouterr().out.splitlines()[-1] == "format wrong"


def test_the_examples_of_the_template_are_right():
    text = (SUITE_DIR / "parts_owner_template.yaml").read_text(encoding="utf-8")
    start, end = text.index("# - id: owner_example_plan"), text.index("\ncases:")
    from agent_core.eval.part_cases import PartCase

    examples = [PartCase.model_validate(c) for c in yaml.safe_load(text[start:end].replace("# ", "  ", 1).replace("\n# ", "\n  "))]  # fmt: skip
    assert len(examples) == 3 and not any(c.faults() for c in examples)
    slots = yaml.safe_load(text)["cases"]
    assert {g: sum(c["group"] == g for c in slots) for g in OWNER_SPLIT} == OWNER_SPLIT


def test_only_the_named_file_is_opened(tmp_path, monkeypatch, capsys):
    opened: list[Path] = []
    real = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: opened.append(self) or real(self, *a, **k))  # fmt: skip
    (tmp_path / "other.yaml").write_text(SECRET)
    path = tmp_path / "mine.yaml"
    path.write_text("cases: []")
    checker.main([str(path)])
    assert opened == [path]


@pytest.mark.parametrize("args", [[], ["a", "b"], ["--help"]])
def test_without_one_file_nothing_is_opened(args, monkeypatch, capsys):
    monkeypatch.setattr(Path, "read_text", lambda *a, **k: pytest.fail("opened a file"))
    assert checker.main(args) == 2
    assert "PATH_OF_YOUR_FILE" in capsys.readouterr().err


def test_a_file_that_is_not_there(tmp_path, capsys):
    assert checker.main([str(tmp_path / SECRET)]) == 1
    assert SECRET not in "".join(capsys.readouterr())
