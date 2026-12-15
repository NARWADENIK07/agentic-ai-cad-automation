import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from api_support import Api  # noqa: E402


@pytest.fixture
def api(tmp_path: Path) -> Api:
    return Api(tmp_path)
