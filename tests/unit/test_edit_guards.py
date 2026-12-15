"""F28 chore: the edit helper and the commit growth guard (the CONTRACTS.md 43 MB incident, commit d735b92)."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from check_growth import Change, violations  # noqa: E402
from safe_replace import EditRefused, replace_once  # noqa: E402


def test_empty_old_text_is_refused_and_would_have_exploded_the_file():
    text = "abc\ndef\n"
    assert len(text.replace("", "X" * 765)) > 5000  # what the unguarded call does
    with pytest.raises(EditRefused, match="empty"):
        replace_once(text, "", "X" * 765)


def test_old_text_must_occur_exactly_once():
    with pytest.raises(EditRefused, match="0 times"):
        replace_once("abc", "zzz", "y")
    with pytest.raises(EditRefused, match="2 times"):
        replace_once("aa", "a", "b")
    assert replace_once("one two", "two", "2") == "one 2"


def test_a_huge_growth_is_refused():
    with pytest.raises(EditRefused, match="grows"):
        replace_once("a", "a", "b" * 300_000)


def test_growth_guard_flags_lines_and_bytes_but_not_shrinking_or_generated_files():
    big = Change("docs/plan/CONTRACTS.md", 56_717, 307, 56_056, 43_095_044)
    assert violations([big])
    assert violations([Change("a.md", 6_000, 0, 0, 100)])  # lines
    assert violations([Change("a.bin", 0, 0, 0, 2_000_000)])  # bytes
    assert not violations([Change("a.md", 4_999, 0, 0, 100)])
    assert not violations(
        [Change("docs/plan/CONTRACTS.md", 306, 56_716, 43_095_044, 56_422)]
    )  # the repair shrinks
    assert not violations(
        [
            Change("docs/openapi.json", 9_000, 0, 0, 3_000_000),
            Change("x/y.png", 0, 0, 0, 5_000_000),
        ]
    )
    assert not violations([big], allowed={"docs/plan/CONTRACTS.md"})


def test_the_hook_refuses_a_real_commit_in_a_scratch_repository(tmp_path):
    def git(*a: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *a], capture_output=True, text=True
        )

    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    (tmp_path / "ok.md").write_text("fine\n")
    git("add", ".")
    git("commit", "-qm", "base")
    (tmp_path / "ok.md").write_text("line\n" * 6_000)
    git("add", ".")
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_growth.py")],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1 and "ok.md" in result.stderr
