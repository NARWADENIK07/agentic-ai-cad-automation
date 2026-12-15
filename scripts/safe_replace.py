"""Replace text in a file exactly once, refusing the edits that corrupted CONTRACTS.md (F28 chore).

    python scripts/safe_replace.py FILE --old-file OLD.txt --new-file NEW.txt

``replace_once`` refuses an empty ``old`` (``str.replace("", x)`` inserts ``x`` between every character: that
is how a 56 KB file became 43 MB in commit d735b92), refuses ``old`` that does not occur exactly once, and
refuses a result that grew by more than ``max_growth`` characters. Use it, or the Edit tool, for scripted edits.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

MAX_GROWTH = 200_000


class EditRefused(ValueError):
    """The edit would not do what the caller meant."""


def replace_once(text: str, old: str, new: str, *, max_growth: int = MAX_GROWTH) -> str:
    if old == "":
        raise EditRefused(
            "old text is empty; an empty pattern matches between every character"
        )
    count = text.count(old)
    if count != 1:
        raise EditRefused(f"old text occurs {count} times; it must occur exactly once")
    result = text.replace(old, new, 1)
    if len(result) - len(text) > max_growth:
        raise EditRefused(
            f"the edit grows the file by {len(result) - len(text)} characters (limit {max_growth})"
        )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    parser.add_argument("--old-file", required=True)
    parser.add_argument("--new-file", required=True)
    args = parser.parse_args(argv)
    path = Path(args.file)
    try:
        updated = replace_once(
            path.read_text(encoding="utf-8"),
            Path(args.old_file).read_text(encoding="utf-8").rstrip("\n"),
            Path(args.new_file).read_text(encoding="utf-8").rstrip("\n"),
        )
    except EditRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    path.write_text(updated, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
