import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from api_support import Api  # noqa: E402


@pytest.fixture
def api(tmp_path: Path):  # noqa: ANN201
    instance = Api(tmp_path)
    yield instance
    instance.runtime.close()  # stop the job workers before the temp folder goes away
