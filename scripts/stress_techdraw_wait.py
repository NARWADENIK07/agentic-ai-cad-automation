"""Stress test of the TechDraw wait on real FreeCAD (F33-DETAIL-CRASH). Not part of the test set.

    python scripts/stress_techdraw_wait.py              # 30 runs on each sheet, about one minute
    python scripts/stress_techdraw_wait.py --runs 100

Repeats one step on the sheets of ``tests/adapters/test_techdraw_wait_freecad.py`` that crash without the wait.
Exit code 1 when any run fails.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cad_engine.executor.primitives import PrimitiveExecutor  # noqa: E402
from tests.adapters.test_techdraw_wait_freecad import (  # noqa: E402
    build_sheets,
    dimension,
)

SHEETS = (("first", 13), ("first", 28), ("last", 13))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=30, help="runs on each sheet")
    parser.add_argument("--jobs", type=int, default=2, help="FreeCAD at the same time")
    args = parser.parse_args()
    base = ROOT / "output" / "test_workspaces"  # the Snap FreeCAD cannot read /tmp
    base.mkdir(parents=True, exist_ok=True)
    failed = 0
    with tempfile.TemporaryDirectory(dir=base, prefix="stress_") as folder:
        ex = PrimitiveExecutor(folder, timeout_seconds=60)
        sheets = build_sheets(ex)

        def step(key: tuple[str, int]) -> str | None:
            out = ex.execute(
                "add_dimension",
                dimension("new"),
                source_document=sheets[key],
                document_name=f"s_{uuid.uuid4().hex}",
            )
            return None if out.ok else str(out.error)

        for key in SHEETS:
            with ThreadPoolExecutor(args.jobs) as pool:
                errors = [e for e in pool.map(step, [key] * args.runs) if e]
            failed += len(errors)
            print(f"detail {key[0]}, {key[1]} objects: {len(errors)} of {args.runs} failed")  # fmt: skip
            if errors:
                print("  first error:", errors[0][:300])
    print("PASS" if not failed else "FAIL")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
