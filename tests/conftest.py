"""Shared pytest configuration (F00).

- Tests marked ``freecad`` are skipped when no FreeCAD command-line
  executable can be found (see ``find_freecad_cmd``).
- Tests marked ``freecad_gui`` or ``cloudllm`` run only when ``-m`` names them.
- Every test without an external-service marker is tagged ``unit``, so
  ``python -m pytest -m unit`` selects the dependency-free suite.
"""

import pytest

from backend.app.core.environment_check import find_freecad_cmd

EXTERNAL_MARKERS = ("integration", "ollama")


def pytest_addoption(parser):
    parser.addoption(
        "--runtime-protocol",
        choices=("1", "2"),
        help="F37: 1 = no batching, 2 = every call that can be a batch is one (see tests/runtime_protocol.py)",
    )


def pytest_configure(config):
    if config.getoption("--runtime-protocol"):
        from tests import runtime_protocol

        runtime_protocol.use(config.getoption("--runtime-protocol"))


def pytest_terminal_summary(terminalreporter, config):
    if config.getoption("--runtime-protocol"):
        from tests.runtime_protocol import counted

        terminalreporter.write_line(f"runtime protocol: {counted}")


def pytest_collection_modifyitems(config, items):
    freecad_missing = find_freecad_cmd() is None
    gui_wanted = "freecad_gui" in (config.option.markexpr or "")

    cloud_wanted = "cloudllm" in (config.option.markexpr or "")

    for item in items:
        not_v2 = item.get_closest_marker("needs_v1_single_calls")
        if not_v2 and config.getoption("--runtime-protocol") == "2":
            reason = (
                f"not applicable with --runtime-protocol 2: {not_v2.kwargs['reason']}"
            )
            item.add_marker(pytest.mark.skip(reason=reason))

        if item.get_closest_marker("cloudllm"):
            # They cost money and send text to a cloud model, so only an explicit "-m cloudllm" runs them (F36).
            if not cloud_wanted:
                reason = "uses a paid cloud model; run with -m cloudllm"
                item.add_marker(pytest.mark.skip(reason=reason))
            continue

        if item.get_closest_marker("freecad_gui"):
            # They open a FreeCAD window, so only an explicit "-m freecad_gui" runs them (F57).
            if not gui_wanted or freecad_missing:
                reason = "opens a FreeCAD window; run with -m freecad_gui"
                item.add_marker(pytest.mark.skip(reason=reason))
            continue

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
