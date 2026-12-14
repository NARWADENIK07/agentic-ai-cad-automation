"""Shared pytest configuration (F00).

- Tests marked ``freecad`` are skipped when no FreeCAD command-line
  executable can be found (see ``find_freecad_cmd``).
- Every test without an external-service marker is tagged ``unit``, so
  ``python -m pytest -m unit`` selects the dependency-free suite.
"""

import pytest

from backend.app.core.environment_check import find_freecad_cmd

EXTERNAL_MARKERS = ("integration", "ollama")


def pytest_collection_modifyitems(config, items):
    freecad_missing = find_freecad_cmd() is None

    for item in items:
        if item.get_closest_marker("freecad"):
            if freecad_missing:
                item.add_marker(
                    pytest.mark.skip(
                        reason=(
                            "FreeCAD executable not found. "
                            "Set FREECAD_CMD to its full path."
                        )
                    )
                )
            continue

        if not any(item.get_closest_marker(m) for m in EXTERNAL_MARKERS):
            item.add_marker(pytest.mark.unit)
