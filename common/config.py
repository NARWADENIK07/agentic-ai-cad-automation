"""Application settings (F01).

Precedence, highest first: init arguments, environment variables prefixed
``CADSTUDIO_`` (nested keys use ``__``, e.g. ``CADSTUDIO_TOLERANCES__LINEAR_MM``),
``configs/settings.yaml``, then the defaults below.

The YAML file holds non-secret values only. Unknown keys are rejected, so a
misspelt setting fails at startup instead of being ignored.

The YAML path defaults to ``configs/settings.yaml`` under the project root and
can be overridden with the ``CADSTUDIO_CONFIG_FILE`` environment variable.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_FILE: Path = PROJECT_ROOT / "configs" / "settings.yaml"
CONFIG_FILE_ENV_VAR: str = "CADSTUDIO_CONFIG_FILE"


def config_file_path() -> Path:
    """Return the YAML settings path, honouring ``CADSTUDIO_CONFIG_FILE``."""
    override = os.environ.get(CONFIG_FILE_ENV_VAR)
    return Path(override) if override else DEFAULT_CONFIG_FILE


class Tolerances(BaseModel):
    """Default comparison tolerances (CONTRACTS C3). Never compare floats exactly."""

    model_config = ConfigDict(extra="forbid")

    linear_mm: float = Field(default=0.01, gt=0, description="Linear tolerance, mm.")
    angular_deg: float = Field(
        default=0.01, gt=0, description="Angular tolerance, degrees."
    )
    volume_relative: float = Field(
        default=1e-4, gt=0, description="Relative volume tolerance, dimensionless."
    )


class AppSettings(BaseSettings):
    """Typed, validated application settings."""

    model_config = SettingsConfigDict(
        env_prefix="CADSTUDIO_",
        env_nested_delimiter="__",
        extra="forbid",
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    output_dir: Path = Path("output")
    tolerances: Tolerances = Field(default_factory=Tolerances)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Init > environment > YAML file. Missing YAML file means no file values."""
        yaml_source = YamlConfigSettingsSource(
            settings_cls,
            yaml_file=config_file_path(),
        )
        return (init_settings, env_settings, yaml_source)


def load_settings() -> AppSettings:
    """Load settings from the environment and the YAML file."""
    return AppSettings()
