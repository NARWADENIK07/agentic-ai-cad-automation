"""Desktop shell settings (F20): a small JSON file in the user's config folder.

Folder: env ``CADSTUDIO_DESKTOP_HOME`` or ``~/.config/cadstudio-desktop``. The bridge status token is a secret:
the file is written owner-only (0600) and the token is never logged or sent to the page.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, SecretStr

DEFAULT_GATEWAY_PORT = 47800
DEFAULT_SERVER_URL = "http://127.0.0.1:8000"


def home_dir() -> Path:
    env = os.environ.get("CADSTUDIO_DESKTOP_HOME")
    return Path(env) if env else Path.home() / ".config" / "cadstudio-desktop"


class DesktopSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    server_url: str = DEFAULT_SERVER_URL
    gateway_port: int = Field(DEFAULT_GATEWAY_PORT, ge=1024, le=65535)
    bridge_status_url: str | None = (
        None  # e.g. http://127.0.0.1:47900/status (loopback only)
    )
    bridge_status_token: SecretStr | None = None
    downloads_dir: Path | None = None  # `revealInFolder` roots
    workspace_dir: Path | None = None

    def reveal_roots(self) -> list[Path]:
        roots = [self.downloads_dir or Path.home() / "Downloads"]
        if self.workspace_dir:
            roots.append(self.workspace_dir)
        return roots


def load(home: Path | None = None) -> DesktopSettings:
    path = (home or home_dir()) / "settings.json"
    if not path.exists():
        return DesktopSettings()
    return DesktopSettings.model_validate_json(path.read_text(encoding="utf-8"))


def save(settings: DesktopSettings, home: Path | None = None) -> Path:
    folder = home or home_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "settings.json"
    data = settings.model_dump(mode="json")
    if settings.bridge_status_token is not None:
        data["bridge_status_token"] = settings.bridge_status_token.get_secret_value()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(data, indent=2))
    try:
        path.chmod(0o600)
    except OSError:  # Windows: profile ACLs apply
        pass
    return path
