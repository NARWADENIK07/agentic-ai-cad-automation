"""Write the API's OpenAPI schema to ``docs/openapi.json`` (consumed by F15).

python scripts/export_openapi.py            # write
python scripts/export_openapi.py --check    # exit 1 if the committed file is stale
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "docs" / "openapi.json"


def render() -> str:
    sys.path.insert(0, str(ROOT))
    from backend.app.api import create_app

    return (
        json.dumps(create_app().openapi(), indent=2, sort_keys=True, ensure_ascii=False)
        + "\n"
    )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    text = render()
    if "--check" in args:
        if not TARGET.is_file() or TARGET.read_text(encoding="utf-8") != text:
            print("docs/openapi.json is stale: run python scripts/export_openapi.py")
            return 1
        return 0
    TARGET.write_text(text, encoding="utf-8")
    print(f"wrote {TARGET.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
