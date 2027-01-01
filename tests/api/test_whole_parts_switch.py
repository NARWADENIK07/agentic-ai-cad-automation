"""F39 step 3: the release switch ``whole_parts`` on the server, and what a model is sent for a whole part (D-103, D-102).

The switch belongs to one model of ``configs/model_providers.yaml``. It is off for every model, and it counts only in a
project that chose that model by name. Every model here is a fake that records what it is sent.
"""

# ruff: noqa: F811  (the fixture ``world`` comes from ``test_cloud_text``)
from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
import yaml
from api_support import V1
from test_cloud_text import only_these_were_sent, world  # noqa: F401
from test_drawings_api import PDF, upload
from test_model_policy import World, config

from agent_core.prompts import wrap_request
from backend.app.services import agent_graph
from common.config import PROJECT_ROOT
from llm_gateway import config as gateway_config
from llm_gateway.config import DEFAULT_PROVIDERS_FILE, ProviderEntry, ProvidersConfig

REQUEST = (
    "Flange 120 mm in diameter with a 50 mm bore in the center that goes right through."
)
SAID = {"intent": "create_cylinder", "confidence": 0.9, "reason": "test"}


def item(feature: str, key: str, quote: str, **value: Any) -> dict[str, Any]:
    return {"feature": feature, "key": key, "quote": quote, **value}


DRAFT = {
    "features": [{"id": "base", "type": "disc"}, {"id": "bore", "type": "hole"}],
    "values": [
        item("base", "diameter", "120 mm in diameter", number=120, unit="mm"),
        item("bore", "diameter", "50 mm bore", number=50, unit="mm"),
    ],
    "choices": [
        item("bore", "position", "in the center", choice="center"),
        item("bore", "extent", "goes right through", choice="through"),
    ],
    "not_expressible": [],
}
BROKEN = {**DRAFT, "values": [*DRAFT["values"], item("ghost", "depth", "50 mm bore", number=50, unit="mm")]}  # fmt: skip


def released(*names: str) -> ProvidersConfig:
    """The server file with the switch on for these models. Only a test writes this."""
    base = config()
    entries = {
        name: entry.model_copy(update={"whole_parts": name in names})
        for name, entry in base.providers.items()
    }
    return base.model_copy(update={"providers": entries})


def switch_on(world: World, *names: str) -> None:
    world.api.runtime.providers_config = lambda: released(*names)


def ask(world: World, **more: Any) -> dict[str, Any]:
    sent = world.api.client.post(f"{V1}/projects/{world.project}/requests", json={"text": REQUEST, **more})  # fmt: skip
    assert sent.status_code == 202, sent.text
    return world.api.settle(world.project, sent.json()["id"])


# ---- off ---------------------------------------------------------------------------------------------------
def test_the_switch_is_off_by_default_for_every_kind_of_model():
    assert ProviderEntry.model_fields["whole_parts"].default is False
    for kind, extra in (("ollama", {}), ("anthropic", {}), ("openai", {}), ("openai_compatible", {"base_url": "http://x"})):  # fmt: skip
        assert ProviderEntry(kind=kind, model="m", **extra).whole_parts is False
        assert ProviderEntry(kind=kind, model="m", whole_parts=True, **extra).whole_parts  # fmt: skip


def test_the_file_of_the_server_sets_it_on_for_no_model():
    assert DEFAULT_PROVIDERS_FILE == PROJECT_ROOT / "configs" / "model_providers.yaml"
    for entry in gateway_config.load_providers_config().providers.values():
        assert entry.whole_parts is False
    for file in sorted((PROJECT_ROOT / "configs").rglob("*.yaml")):
        assert "whole_parts" not in str(yaml.safe_load(file.read_text("utf-8"))), file


FOLDERS = ("agent_core", "automation_engine", "backend", "cad_bridge", "common", "llm_gateway", "mcp_server", "scripts")  # fmt: skip


def uses(file: Path) -> list[tuple[str, ast.expr | None]]:
    """Each place that gives ``whole_parts`` a value."""
    found: list[tuple[str, ast.expr | None]] = []
    for node in ast.walk(ast.parse(file.read_text("utf-8"))):
        if isinstance(node, ast.keyword) and node.arg == "whole_parts":
            found.append((file.as_posix(), node.value))
        elif isinstance(node, ast.Assign | ast.AnnAssign):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = [getattr(t, "attr", getattr(t, "id", "")) for t in targets]
            if "whole_parts" in names:
                found.append((file.as_posix(), node.value))
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if isinstance(key, ast.Constant) and key.value == "whole_parts":
                    found.append((file.as_posix(), value))
    return found


def test_nothing_in_the_server_sets_it_on():
    places = [u for f in FOLDERS for p in sorted((PROJECT_ROOT / f).rglob("*.py")) for u in uses(p)]  # fmt: skip
    where = sorted(Path(p).relative_to(PROJECT_ROOT).as_posix() for p, _ in places)
    assert where == [
        "agent_core/graph/deps.py",  # the default, off
        "backend/app/services/agent_graph.py",  # the one place that passes it on
        "llm_gateway/config.py",  # the default, off
    ]
    for path, value in places:
        if path.endswith("agent_graph.py"):
            assert not isinstance(value, ast.Constant)  # read from the chosen model
        else:
            assert "False" in ast.unparse(value)


def test_with_the_switch_off_a_new_shape_is_refused_as_today(world: World):
    world.cloud.queue(SAID)
    view = ask(world)
    assert view["status"] == "failed" and view["error"]["reason"] == "unsupported_shape"
    assert "a rectangular plate with holes, a box or a plain cylinder" in view["error"]["message"]  # fmt: skip
    only_these_were_sent(world, REQUEST, private=())


def test_another_model_that_is_released_does_not_count(world: World):
    switch_on(world, "ollama", "unpriced")  # the project chose "cloud"
    world.cloud.queue(SAID)
    assert ask(world)["status"] == "failed"
    assert len(world.cloud.calls) == 1


def test_a_project_that_chose_no_model_stays_off(tmp_path):
    """The default of the server can change without anyone in the project knowing (D-103, answer 6)."""
    own = World(tmp_path)
    switch_on(own, "ollama", "cloud")
    own.api.provider.queue(SAID)
    try:
        assert ask(own)["status"] == "failed"
        assert len(own.api.provider.calls) == 1 and own.cloud.calls == []
    finally:
        own.api.runtime.close()


def test_a_local_model_that_was_chosen_and_released_counts(tmp_path):
    own = World(tmp_path)
    switch_on(own, "ollama")
    assert own.put(provider="ollama", allow_external=False, daily_budget_usd=None).status_code == 200  # fmt: skip
    own.api.provider.queue(SAID, DRAFT)
    try:
        view = ask(own)
        assert (view["intent"], view["awaiting"]) == ("create_part", "clarification")
    finally:
        own.api.runtime.close()


def test_reading_a_request_never_asks_whether_the_model_is_released(
    world: World, monkeypatch
):
    """A view of a stored request works also when the server no longer offers the model."""
    switch_on(world, "cloud")
    world.cloud.queue(SAID, DRAFT)
    view = ask(world)
    asked: list[Any] = []
    monkeypatch.setattr(agent_graph, "whole_parts_released", lambda *a: asked.append(a))  # fmt: skip
    url = f"{V1}/projects/{world.project}/requests/{view['id']}"
    assert world.api.client.get(url).status_code == 200 and asked == []


# ---- on, in a test only: the consent text stays true ------------------------------------------------------------
def test_a_whole_part_sends_the_request_and_no_answer_or_edit(world: World):
    switch_on(world, "cloud")
    world.cloud.queue(SAID, DRAFT)
    view = ask(world)
    assert (view["intent"], view["awaiting"]) == ("create_part", "clarification")
    questions = [q["field"] for q in view["questions"]]
    assert questions == ["base.height"], view
    view = world.api.post_settled(world.project, view["id"], "clarifications", {"answers": {"base.height": "13.75 mm"}})  # fmt: skip
    assert view["awaiting"] == "approval", view
    edit = {"answers": {"base.height": "14.625 mm"}}
    view = world.api.post_settled(world.project, view["id"], "edit", edit)
    assert view["awaiting"] == "approval", view
    done = world.api.post_settled(world.project, view["id"], "approve", {"plan_hash": view["approval"]["plan_hash"]})  # fmt: skip
    assert done["status"] == "completed", done
    only_these_were_sent(world, REQUEST, REQUEST, private=("13.75", "14.625"))


def test_the_second_try_sends_the_same_request_and_the_models_own_answer(world: World):
    switch_on(world, "cloud")
    world.cloud.queue(SAID, BROKEN, DRAFT)
    view = ask(world)
    assert view["awaiting"] == "clarification", view
    first, second = (call.messages for call in world.cloud.calls[1:])
    assert second[: len(first)] == first
    more = second[len(first) :]
    assert [m.role for m in more] == ["assistant", "user"]
    assert (
        '"ghost"' in more[0].content
    )  # its own answer, which holds words of the request only
    assert world.project not in more[1].content and REQUEST not in more[1].content
    sent = [m for call in world.cloud.calls for m in call.messages]
    assert [m.content for m in sent if m.role == "user" and "request" in m.content[:20]] == [wrap_request(REQUEST)] * 3  # fmt: skip
    assert world.api.provider.calls == []


def test_an_attached_drawing_and_its_name_stay_here(world: World):
    switch_on(world, "cloud")
    drawing = upload(world.api, world.project, PDF, name="secret-customer.pdf").json()
    world.cloud.queue(SAID, DRAFT)
    ask(world, drawing_id=drawing["id"])
    texts = [REQUEST] * len(world.cloud.calls)
    only_these_were_sent(world, *texts, private=("secret-customer",))


def test_the_request_of_an_assistant_waits_for_a_person_and_its_answer_stays(
    world: World,
):
    switch_on(world, "cloud")
    api, project = world.api, world.project
    made = api.client.post(f"{V1}/assistant-tokens", json={"name": "Secret Helper"})
    helper = {"Authorization": f"Bearer {made.json()['token']}"}
    url = f"{V1}/projects/{project}/requests"
    world.cloud.queue(SAID, DRAFT)
    sent = api.client.post(url, json={"text": REQUEST}, headers=helper)
    view = api.settle(project, sent.json()["id"])
    assert view["awaiting"] == "clarification", view
    answered = api.client.post(f"{url}/{view['id']}/clarifications", json={"answers": {"base.height": "13.75 mm"}}, headers=helper)  # fmt: skip
    assert answered.status_code == 202, answered.text
    view = api.settle(project, view["id"])
    assert view["awaiting"] == "approval" and view["approval"]["policy"]["approval_required"]  # fmt: skip
    only_these_were_sent(world, REQUEST, REQUEST, private=("Secret Helper", "13.75"))


@pytest.mark.parametrize("name", ["cloud", "ollama"])
def test_the_switch_changes_nothing_of_the_settings_page(world: World, name):
    before = world.get()
    switch_on(world, name)
    assert world.get() == before
