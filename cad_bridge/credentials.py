"""Where the bridge keeps its device secret: one owner-only JSON file (F19).

POSIX: mode 0600 and the file is refused when group or others can read it. Windows: the file lives in the
user's own profile folder (ACLs of the profile apply; modes are not meaningful there).
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

HOME_ENV = "CADBRIDGE_HOME"
FILE_NAME = "bridge.json"


class CredentialsError(Exception):
    """Credentials are missing or unsafe. The message is safe to print (it never holds the secret)."""


@dataclass(frozen=True)
class Credentials:
    server: str  # base URL, e.g. https://cad.example.com
    device_id: str
    device_secret: str
    expires_at: str

    def __repr__(self) -> str:  # never print the secret by accident
        return f"Credentials(server={self.server!r}, device_id={self.device_id!r}, device_secret='***', expires_at={self.expires_at!r})"


def default_home() -> Path:
    return Path(os.environ.get(HOME_ENV) or Path.home() / ".cadstudio-bridge")


def credentials_path(home: Path | None = None) -> Path:
    return (home or default_home()) / FILE_NAME


def save(credentials: Credentials, home: Path | None = None) -> Path:
    path = credentials_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(asdict(credentials), handle)
    if sys.platform != "win32":
        path.chmod(0o600)
    return path


def load(home: Path | None = None) -> Credentials:
    path = credentials_path(home)
    if not path.is_file():
        raise CredentialsError(
            "This computer is not paired. Run: python -m cad_bridge pair --server URL --code CODE"
        )
    if sys.platform != "win32" and path.stat().st_mode & 0o077:
        raise CredentialsError(
            f"{path.name} can be read by other users. Run: chmod 600 on it, or pair again."
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Credentials(
            data["server"], data["device_id"], data["device_secret"], data["expires_at"]
        )
    except (ValueError, KeyError, TypeError):
        raise CredentialsError(f"{path.name} is damaged. Pair again.") from None


def delete(home: Path | None = None) -> bool:
    path = credentials_path(home)
    if path.is_file():
        path.unlink()
        return True
    return False
