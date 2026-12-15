"""F01: settings loading, precedence and validation (configs/settings.yaml)."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from common.config import (
    CONFIG_FILE_ENV_VAR,
    DEFAULT_CONFIG_FILE,
    AppSettings,
    config_file_path,
    load_settings,
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatchFixture) -> None:
    for name in (
        "CADSTUDIO_LOG_LEVEL",
        "CADSTUDIO_ENVIRONMENT",
        "CADSTUDIO_TOLERANCES__LINEAR_MM",
    ):
        monkeypatch.delenv(name, raising=False)


def _write_yaml(
    tmp_path: Path, text: str, monkeypatch: pytest.MonkeyPatchFixture
) -> None:
    path = tmp_path / "settings.yaml"
    path.write_text(text, encoding="utf-8")
    monkeypatch.setenv(CONFIG_FILE_ENV_VAR, str(path))


def test_default_yaml_file_is_in_configs_directory() -> None:
    assert DEFAULT_CONFIG_FILE.parts[-2:] == ("configs", "settings.yaml")
    assert DEFAULT_CONFIG_FILE.is_file()


def test_shipped_yaml_loads_with_contract_tolerances(
    monkeypatch: pytest.MonkeyPatchFixture,
) -> None:
    monkeypatch.delenv(CONFIG_FILE_ENV_VAR, raising=False)
    settings = load_settings()
    assert settings.tolerances.linear_mm == pytest.approx(0.01)
    assert settings.tolerances.angular_deg == pytest.approx(0.01)
    assert settings.tolerances.volume_relative == pytest.approx(1e-4)
    assert settings.log_level == "INFO"


def test_missing_yaml_file_falls_back_to_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatchFixture
) -> None:
    monkeypatch.setenv(CONFIG_FILE_ENV_VAR, str(tmp_path / "absent.yaml"))
    settings = load_settings()
    assert settings.environment == "development"
    assert settings.tolerances.linear_mm == pytest.approx(0.01)


def test_environment_overrides_yaml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatchFixture
) -> None:
    _write_yaml(tmp_path, "log_level: WARNING\n", monkeypatch)
    monkeypatch.setenv("CADSTUDIO_LOG_LEVEL", "DEBUG")
    assert load_settings().log_level == "DEBUG"


def test_yaml_overrides_default_and_nested_env_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatchFixture
) -> None:
    _write_yaml(tmp_path, "tolerances:\n  linear_mm: 0.05\n", monkeypatch)
    assert load_settings().tolerances.linear_mm == pytest.approx(0.05)
    monkeypatch.setenv("CADSTUDIO_TOLERANCES__LINEAR_MM", "0.2")
    assert load_settings().tolerances.linear_mm == pytest.approx(0.2)


def test_unknown_yaml_key_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatchFixture
) -> None:
    _write_yaml(tmp_path, "log_levl: INFO\n", monkeypatch)
    with pytest.raises(ValidationError):
        load_settings()


@pytest.mark.parametrize(
    "text", ["tolerances:\n  linear_mm: 0\n", "tolerances:\n  volume_relative: -1\n"]
)
def test_non_positive_tolerance_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatchFixture, text: str
) -> None:
    _write_yaml(tmp_path, text, monkeypatch)
    with pytest.raises(ValidationError):
        load_settings()


def test_invalid_log_level_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatchFixture
) -> None:
    _write_yaml(tmp_path, "log_level: LOUD\n", monkeypatch)
    with pytest.raises(ValidationError):
        load_settings()


def test_init_arguments_win_over_everything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatchFixture
) -> None:
    _write_yaml(tmp_path, "log_level: WARNING\n", monkeypatch)
    monkeypatch.setenv("CADSTUDIO_LOG_LEVEL", "DEBUG")
    assert AppSettings(log_level="ERROR").log_level == "ERROR"


def test_config_file_path_honours_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatchFixture
) -> None:
    monkeypatch.setenv(CONFIG_FILE_ENV_VAR, str(tmp_path / "x.yaml"))
    assert config_file_path() == tmp_path / "x.yaml"
