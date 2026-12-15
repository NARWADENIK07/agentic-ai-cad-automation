"""Entry point of the desktop shell (F20).

    python -m apps.desktop.main [--server URL] [--dist DIR] [--devtools]

Needs ``apps/web`` built (``cd apps/web && npm ci && npm run build``). The shell starts only its own loopback
gateway; the API server and the local CAD bridge are started separately.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from apps.desktop import settings as store
from apps.desktop.gateway import GatewayServer
from apps.desktop.settings import DesktopSettings


def _default_dist() -> Path:
    """The built web app: next to the code in a checkout, inside the bundle folder in a PyInstaller build (F31)."""
    bundle = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and bundle:
        return Path(bundle) / "apps" / "web" / "dist"
    return Path(__file__).resolve().parents[1] / "web" / "dist"


DEFAULT_DIST = _default_dist()


class Shell:
    """Owns the gateway; lets the window swap the server without a restart."""

    def __init__(self, settings: DesktopSettings, dist: Path, home: Path) -> None:
        self.settings, self.dist, self.home = settings, dist, home
        self.gateway = GatewayServer(dist, settings.server_url, settings.gateway_port)
        self.info = self.gateway.start()

    def _restart(self, url: str) -> bool:
        """Stop the gateway and start it again for ``url``; True when the origin is unchanged."""
        self.gateway.stop()
        self.gateway = GatewayServer(self.dist, url, self.settings.gateway_port)
        previous = self.info.origin
        self.info = self.gateway.start()
        return self.info.origin == previous

    def change_server(self, url: str) -> str | None:
        """Returns a problem text, or ``None`` when the shell now talks to ``url``."""
        if not url.startswith(("http://", "https://")):
            return "The address must start with http:// or https://."
        try:
            same_origin = self._restart(url)
        except (RuntimeError, ValueError, OSError):
            self._restart(self.settings.server_url)
            return "The new server address could not be used."
        self.settings = self.settings.model_copy(update={"server_url": url})
        store.save(self.settings, self.home)
        return (
            None
            if same_origin
            else "The local port changed, so you will need to sign in again."
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cadstudio-desktop")
    parser.add_argument(
        "--server", default=None, help="API server address (saved to the settings)"
    )
    parser.add_argument(
        "--dist", type=Path, default=DEFAULT_DIST, help="the built web app"
    )
    parser.add_argument("--devtools", action="store_true")
    args = parser.parse_args(argv)
    home = store.home_dir()
    settings = store.load(home)
    if args.server:
        settings = settings.model_copy(update={"server_url": args.server})
    if not (args.dist / "index.html").is_file():
        print(
            f"The web app is not built: {args.dist}/index.html is missing. Run: cd apps/web && npm ci && npm run build",
            file=sys.stderr,
        )
        return 2

    from PySide6.QtWidgets import QApplication

    from apps.desktop.window import APP_NAME, MainWindow

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    shell = Shell(settings, args.dist, home)
    window = MainWindow(
        shell.settings,
        shell.info.origin,
        home,
        notice=shell.info.notice,
        on_server_change=shell.change_server,
        devtools=args.devtools,
    )
    window.show()
    code = app.exec()
    shell.gateway.stop()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
