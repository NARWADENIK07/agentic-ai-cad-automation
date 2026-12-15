"""Build the desktop shell as a PyInstaller one-folder app (F31 evaluation; see ADR D-043).

    python scripts/build_desktop.py [--out build/desktop] [--skip-web]

Run it in an environment that has the project requirements and ``pyinstaller`` (a build tool: it is deliberately not in
``requirements.txt``). Steps: build the web app if ``apps/web/dist`` is missing, then run PyInstaller on
``apps/desktop/main.py`` with the web build and ``VERSION`` as data files. The result is ``<out>/dist/cadstudio-desktop/``.
Linux is what was run; the Windows invocation is the same but is untested. No signing, no installer, no auto-update.
The packaged shell is only the window: it needs a running CAD Studio server (``--server``), see ``apps/desktop/README.md``.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "cadstudio-desktop"


def pyinstaller_command(out: Path) -> list[str]:
    sep = (
        os.pathsep
    )  # PyInstaller's --add-data separator is ':' on Linux and ';' on Windows
    return [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--name",
        NAME,
        "--distpath",
        str(out / "dist"),
        "--workpath",
        str(out / "work"),
        "--specpath",
        str(out),
        "--paths",
        str(ROOT),
        "--add-data",
        f"{ROOT / 'apps' / 'web' / 'dist'}{sep}apps/web/dist",
        "--add-data",
        f"{ROOT / 'VERSION'}{sep}.",
        str(ROOT / "apps" / "desktop" / "main.py"),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", type=Path, default=ROOT / "build" / "desktop")
    parser.add_argument(
        "--skip-web",
        action="store_true",
        help="do not build apps/web (it must already be built)",
    )
    args = parser.parse_args(argv)
    web = ROOT / "apps" / "web"
    if not (web / "dist" / "index.html").is_file():
        if args.skip_web:
            print("apps/web/dist is missing", file=sys.stderr)
            return 1
        subprocess.run(["npm", "ci"], cwd=web, check=True)
        subprocess.run(["npm", "run", "build"], cwd=web, check=True)
    args.out.mkdir(parents=True, exist_ok=True)
    return subprocess.run(pyinstaller_command(args.out.resolve()), cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
