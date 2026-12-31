"""Check the form of the owner's hidden requests for F39 (D-103, addition B).

    python scripts/check_part_requests.py PATH_OF_YOUR_FILE

It opens the one file that is named and no other. It prints counts and "format right" or "format wrong", never a text of
the file. How to write the file: ``agent_core/eval/suites/parts_owner_template.yaml``.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_core.eval.part_cases import GROUPS, OWNER_SPLIT, count_faults  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or args[0].startswith("-"):
        print("usage: python scripts/check_part_requests.py PATH_OF_YOUR_FILE", file=sys.stderr)  # fmt: skip
        return 2
    try:
        groups, faults = count_faults(Path(args[0]), OWNER_SPLIT)
    except Exception:  # noqa: BLE001 - the text of an error could quote the file
        groups, faults = {}, {"unreadable": 1}  # type: ignore[assignment]
    print(f"requests: {sum(groups.values())} of {sum(OWNER_SPLIT.values())}")
    for name in GROUPS:
        print(f"  {name}: {groups.get(name, 0)} of {OWNER_SPLIT[name]}")
    for name, count in sorted(faults.items()):
        print(f"  faults, {name}: {count}")
    print("format wrong" if faults else "format right")
    return 1 if faults else 0


if __name__ == "__main__":
    raise SystemExit(main())
