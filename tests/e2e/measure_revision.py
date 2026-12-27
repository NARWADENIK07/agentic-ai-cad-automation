"""Measure a saved FCStd in a FreeCAD process of its own and print the facts as JSON (F34 acceptance).

Run: ``python tests/e2e/measure_revision.py <file.FCStd> <new folder>``. The file is copied, never opened in place.
Lengths are in mm, volumes in mm³.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cad_engine.executor.primitives import PrimitiveExecutor  # noqa: E402


def main() -> None:
    source, folder = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
    (folder / "documents").mkdir(parents=True)
    shutil.copy(source, folder / "documents" / "saved.FCStd")
    result = PrimitiveExecutor(folder, timeout_seconds=120).execute(
        "inspect_document", {}, source_document="saved"
    )
    print(json.dumps(result.data["body"]))


if __name__ == "__main__":
    main()
