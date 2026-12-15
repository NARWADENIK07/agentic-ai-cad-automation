"""Shared fixtures for the security suite (F30). Reuses the API test harness (``tests/api/api_support.py``)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "api"))

from api_support import Api  # noqa: E402


@pytest.fixture
def api(tmp_path: Path):  # noqa: ANN201
    instance = Api(tmp_path)
    yield instance
    instance.runtime.close()
