"""Container entry point (F31): migrate the database, then run the API.

Python instead of a shell line (project rule). Replaces this process with uvicorn so signals reach it.
``--ws-max-size 1048576`` is required by the bridge (F19): uvicorn would otherwise buffer 16 MiB per frame.
Environment: ``CADSTUDIO_HOST`` (default 0.0.0.0 inside the container), ``CADSTUDIO_PORT`` (default 8000).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    from backend.app.database.migrate import upgrade
    from backend.app.database.session import default_database_url

    upgrade(default_database_url())
    print("database migrated", flush=True)
    host = os.environ.get("CADSTUDIO_HOST", "0.0.0.0")  # noqa: S104 - inside the container; Compose publishes on loopback
    port = os.environ.get("CADSTUDIO_PORT", "8000")
    os.execvp(
        sys.executable,
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.app.api:app",
            "--host",
            host,
            "--port",
            port,
            "--ws-max-size",
            "1048576",
        ],
    )
    return 0  # unreachable


if __name__ == "__main__":
    raise SystemExit(main())
