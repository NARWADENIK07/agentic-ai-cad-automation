"""F33-IDEMPOTENCY-SCOPE: a rollback with an ``Idempotency-Key`` on PostgreSQL, by length of the document name.

SQLite ignores the length of ``VARCHAR(32)``, so only PostgreSQL shows it. ``CADSTUDIO_TEST_POSTGRES_URL`` must point
at a throwaway database: the test empties it.
"""

from __future__ import annotations

import os

import api_support
import pytest
from api_support import V1, Api, fcstd_bytes

from backend.app.database import make_engine
from backend.app.database.migrate import downgrade, upgrade
from backend.app.repositories.revision_store import DbRevisionStore

pytestmark = pytest.mark.integration
PASS = {"status": "pass", "checks": []}


@pytest.fixture
def api(tmp_path, monkeypatch):
    url = os.environ.get("CADSTUDIO_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("set CADSTUDIO_TEST_POSTGRES_URL to a throwaway database")
    downgrade(url)
    monkeypatch.setattr(api_support, "upgrade", lambda _: upgrade(url))
    monkeypatch.setattr(api_support, "make_engine", lambda _: make_engine(url))
    made = Api(tmp_path)
    try:
        yield made
    finally:
        made.runtime.close()
        made.runtime.session_factory.kw["bind"].dispose()
        downgrade(url)


def _two_revisions(api: Api, project: str, name: str) -> str:
    url = f"{V1}/projects/{project}/documents/{name}/import"
    first = api.client.post(url, content=fcstd_bytes()).json()["revision"]
    store = DbRevisionStore(api.runtime.session_factory, api.runtime.workspace / "store", "x")  # fmt: skip
    area = store.stage(project, name)
    with open(area.working_path, "ab") as handle:
        handle.write(b"changed")
    store.promote(area, actor="x", validation_report=PASS)
    return first["revision_id"]


@pytest.mark.parametrize(
    "length",
    [
        23,
        pytest.param(24, marks=pytest.mark.xfail(strict=True, reason="chore CH-3")),
        pytest.param(80, marks=pytest.mark.xfail(strict=True, reason="chore CH-3")),
    ],
)
def test_a_rollback_with_a_key_works_for_every_name(api, length) -> None:
    project, name = api.project(), "n" * length
    first = _two_revisions(api, project, name)
    documents = f"{V1}/projects/{project}/documents/{name}"

    def roll_back():
        return api.client.post(
            f"{documents}/revisions/{first}/rollback",
            json={"confirm_name": name},
            headers={"Idempotency-Key": "k-1"},
        )

    out = roll_back()
    count = len(api.client.get(f"{documents}/revisions").json()["items"])
    print(f"\n{length} characters: {out.status_code} {out.text[:300]}; {count} revisions")  # fmt: skip
    assert out.status_code == 201, out.text
    again = roll_back()
    assert again.status_code == 200 and again.headers["idempotent-replay"] == "true"
    assert count == len(api.client.get(f"{documents}/revisions").json()["items"]) == 3
