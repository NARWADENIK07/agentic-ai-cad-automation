"""C8 drawing rows: CONTRACTS.md against what the adapters report.

Stage a3 documented ``formats.drawing_export`` as implemented while no adapter returned it. This test
reads the status table in the contract, so such a claim fails.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.unit.test_adapters import connected_freecad, mock
from tests.unit.test_drawing_adapters import MODULES

CONTRACTS = Path(__file__).resolve().parents[2] / "docs" / "plan" / "CONTRACTS.md"
_ROW = re.compile(
    r"^\| `(features|formats|operations)\.(\w+)`(?: = ([^|]+?))? \| (\w+) \| \w+ \|$",
    re.MULTILINE,
)


def _rows() -> dict[tuple[str, str], tuple[list[str], str]]:
    text = CONTRACTS.read_text(encoding="utf-8")
    section = text[text.index("## C8 ") : text.index("## C9 ")]
    return {
        (kind, name): (re.findall(r"`(\w+)`", values), status)
        for kind, name, values, status in _ROW.findall(section)
    }


def _reports():
    return {
        "mock": mock(simulated=True).get_capabilities().data,
        "freecad": connected_freecad(MODULES).get_capabilities().data,
    }


def test_the_table_is_read_and_covers_every_d048_item() -> None:
    rows = _rows()
    assert len(rows) == 10
    assert {status for _, status in rows.values()} <= {"implemented", "planned"}


@pytest.mark.parametrize("adapter", ["mock", "freecad"])
def test_each_adapter_reports_what_the_contract_says(adapter: str) -> None:
    report = _reports()[adapter]
    wrong = {}
    for (kind, name), (values, status) in _rows().items():
        done = status == "implemented"
        if kind == "features":
            got, want = report.features.get(name), done
        elif kind == "formats":
            got, want = report.formats.get(name, []), values if done else []
        else:
            level = report.operations.get(name, "unsupported")
            got, want = level != "unsupported", done
        if got != want:
            wrong[f"{kind}.{name}"] = {"contract": want, "adapter": got}
    assert not wrong


def test_no_drawing_feature_is_reported_without_a_contract_row() -> None:
    rows = _rows()
    for report in _reports().values():
        extra = {
            f
            for f in report.features
            if f.startswith("drawing_") and ("features", f) not in rows
        }
        assert not extra
