"""Install or update the CAD Studio Live add-on in FreeCAD's ``Mod`` folder (F57).

    python scripts/install_freecad_addon.py                    # asks FreeCAD where its folder is
    python scripts/install_freecad_addon.py --mod-dir <folder> # for another FreeCAD, such as an AppImage

Copies ``freecad_addon/CADStudioLive`` and the app's handler files: ``freecad_runtime.py`` and ``cad_runtime/``. Only a
folder of this add-on is ever replaced. Run it again after every update of the app, then restart FreeCAD.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.core.environment_check import find_freecad_cmd  # noqa: E402
from cad_engine.executor.process import (  # noqa: E402
    SubprocessLauncher,
    cad_process_environment,
)
from cad_engine.executor.runtime_files import (  # noqa: E402
    RUNTIME_SCRIPT,
    runtime_files,
)

ADDON = ROOT / "freecad_addon" / "CADStudioLive"
MARKER = "CADSTUDIO_USER_DIR="


def find_mod_dir() -> Path:
    """The ``Mod`` folder of the FreeCAD that the app uses."""
    command = find_freecad_cmd()
    if command is None:
        raise SystemExit("FreeCAD was not found. Set FREECAD_CMD or pass --mod-dir.")
    result = SubprocessLauncher().launch(
        [str(command), str(ROOT / "freecad_addon" / "print_user_dir.py")],
        env=cad_process_environment(),
        cwd=ROOT,
        timeout_seconds=60,
    )
    for line in result.stdout.splitlines():
        if line.startswith(MARKER):
            return Path(line.removeprefix(MARKER).strip()) / "Mod"
    raise SystemExit("FreeCAD did not say where its folder is. Pass --mod-dir.")


def install(mod_dir: Path) -> Path:
    """Copy the add-on and the handler file into ``mod_dir``; returns the add-on's folder."""
    target = mod_dir / ADDON.name
    if target.is_symlink() or (
        target.exists() and not (target / "cadstudio_live" / "session.py").is_file()
    ):
        raise SystemExit(f"{target} is not this add-on. Nothing was changed.")
    mod_dir.mkdir(parents=True, exist_ok=True)
    new = mod_dir / f".{ADDON.name}.{os.getpid()}.new"
    shutil.copytree(ADDON, new, ignore=shutil.ignore_patterns("__pycache__"))
    try:
        for file in runtime_files():
            copy = new / "cadstudio_live" / file.relative_to(RUNTIME_SCRIPT.parent)
            copy.parent.mkdir(exist_ok=True)
            shutil.copyfile(file, copy)
        if target.exists():
            shutil.rmtree(target)
        new.replace(target)
    finally:
        shutil.rmtree(new, ignore_errors=True)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mod-dir", type=Path, help="FreeCAD's Mod folder")
    args = parser.parse_args(argv)
    target = install(args.mod_dir or find_mod_dir())
    print(f"Installed in {target}")
    print("Restart FreeCAD. The panel 'CAD Studio Live' then says 'Ready'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
