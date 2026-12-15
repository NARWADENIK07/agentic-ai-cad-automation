"""Clean-machine install (F31): build the image, start the Compose stack, run the flagship and the examples.

Needs Docker and about five minutes; marker ``integration`` (never in the default run). Also writes
``docs/release/CLEAN_INSTALL_REPORT.md`` only when ``scripts/clean_install_test.py`` is run directly, not from here.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

pytestmark = pytest.mark.integration


@pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")
def test_a_clean_container_runs_the_flagship_plate_and_the_examples() -> None:
    import clean_install_test

    outcome = clean_install_test.run()
    failed = [f"{c.name}: {c.detail[:200]}" for c in outcome.checks if not c.ok]
    assert outcome.checks and failed == []
