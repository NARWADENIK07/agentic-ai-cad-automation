"""Import paths for the live view tests: the agent test helpers and the install script (F57)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests" / "agent"), str(ROOT / "scripts")]
