"""Release version file (F31)."""

from __future__ import annotations

from pathlib import Path

import pytest

from common import version

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _fresh_cache():
    version.app_version.cache_clear()
    yield
    version.app_version.cache_clear()


def test_version_file_is_semver_and_matches_the_helper() -> None:
    text = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert version.SEMVER_RE.match(text), text
    assert version.app_version() == text


@pytest.mark.parametrize("content", ["", "banana", "1.2", "v1.2.3", "1.2.3 beta"])
def test_an_invalid_version_file_gives_unknown_not_a_guess(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: str
) -> None:
    f = tmp_path / "VERSION"
    f.write_text(content, encoding="utf-8")
    monkeypatch.setenv("CADSTUDIO_VERSION_FILE", str(f))
    assert version.app_version() == "unknown"


def test_a_missing_version_file_gives_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CADSTUDIO_VERSION_FILE", str(tmp_path / "nope"))
    assert version.app_version() == "unknown"


def test_the_changelog_names_the_current_version() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"[{version.app_version()}]" in changelog
