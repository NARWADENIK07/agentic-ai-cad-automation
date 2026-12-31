"""F59, D-102: a cloud model gets the text of the request from the server, and nothing else of the project.

Every message that reaches the cloud model is compared, so anything that is added to a prompt fails here. The consent text
of the web app (``ProjectModel.tsx``) rests on these tests. The command-line agent is not covered (``KNOWN_LIMITATIONS.md``).
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from api_support import V1, fcstd_bytes, flagship_script
from changes_support import ChangeMock
from test_changes import REQUEST, modify_script
from test_drawings_api import PDF, REST, start, upload
from test_knowledge_question_api import ASK, BURRS
from test_knowledge_question_api import upload as add_document
from test_model_policy import KEY, World

from agent_core.prompts import wrap_request
from cad_adapters.base import AdapterRegistry
from common.errors import CADError, ErrorCode
from knowledge_engine.embeddings import HashingEmbedder, OllamaEmbedder
from knowledge_engine.vector_store import InMemoryVectorStore
from llm_gateway.providers.ollama import is_loopback_url

NEXT = "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes."
QUESTION = "what about burrs after drilling"


@pytest.fixture
def world(tmp_path: Path, monkeypatch):  # noqa: ANN001, ANN201
    """A project that has agreed to a cloud model. The cloud model is a fake that records what it is sent."""
    monkeypatch.setenv("TEST_CLOUD_KEY", KEY)
    w = World(tmp_path)
    assert w.put().status_code == 200
    yield w
    w.api.runtime.close()


def only_these_were_sent(world: World, *texts: str, private: tuple[str, ...]) -> None:
    """The person's part of every call is exactly a request text; the app's own part holds nothing private."""
    messages = [m for call in world.cloud.calls for m in call.messages]
    assert [m.content for m in messages if m.role == "user"] == [
        wrap_request(t) for t in texts
    ]
    own = "\n".join(m.content for m in messages if m.role != "user")
    for text in (*texts, *private, world.project):
        assert text not in own
    assert all(not m.images for m in messages)
    assert world.api.provider.calls == []  # the local model was not asked instead


def test_drawing_values_answers_and_earlier_messages_stay_here(world: World) -> None:
    api, project = world.api, world.project
    drawing = upload(api, project, PDF, name="secret-customer.pdf").json()
    world.cloud.queue(flagship_script()[0], {"fields": []})
    view = start(api, project, drawing["id"])
    first, *others = view["drawing_confirmation"]["pending"]
    corrected = {"item_id": first["item_id"], "action": "correct", "value_mm": 137.25}
    accepted = [{"item_id": p["item_id"], "action": "accept"} for p in others]
    view = api.post_settled(
        project,
        view["id"],
        "drawing-confirmations",
        {"confirmations": [corrected, *accepted]},
    )
    assert view["awaiting"] == "clarification", view
    answers = {**REST, "hole_count": "4", "plate_thickness": "11.75 mm"}
    view = api.post_settled(project, view["id"], "clarifications", {"answers": answers})
    assert view["awaiting"] == "approval", view
    done = api.post_settled(
        project, view["id"], "approve", {"plan_hash": view["approval"]["plan_hash"]}
    )
    assert done["status"] == "completed", done

    world.cloud.queue(*flagship_script())
    second = api.client.post(
        f"{V1}/projects/{project}/requests",
        json={"text": NEXT, "conversation_id": view["conversation_id"]},
    )
    assert second.status_code == 202, second.text
    assert api.settle(project, second.json()["id"])["awaiting"] == "clarification"

    only_these_were_sent(
        world,
        *[view["text"]] * 2,
        *[NEXT] * 2,
        private=("secret-customer", "137.25", "11.75"),
    )


def test_a_change_sends_nothing_of_the_cad_file(world: World, tmp_path: Path) -> None:
    api, project = world.api, world.project
    registry = AdapterRegistry()
    registry.register_instance(ChangeMock(tmp_path / "exports"))
    api.runtime.adapters = registry
    imported = api.client.post(
        f"{V1}/projects/{project}/documents/plate/import",
        content=fcstd_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert imported.status_code == 201, imported.text
    world.cloud.queue(*modify_script())
    sent = api.client.post(f"{V1}/projects/{project}/requests", json={"text": REQUEST})
    view = api.settle(project, sent.json()["id"])
    assert view["awaiting"] == "approval" and view["intent"] == "modify_parameter", view
    done = api.post_settled(project, view["id"], "approve")
    assert done["job_status"] == "completed", done
    # names and results of the CAD system: read by the server, not by the model
    only_these_were_sent(
        world, *[REQUEST] * 2, private=("base_sketch", "holes_sketch", "volume")
    )


def test_an_assistant_request_sends_its_text_and_not_its_answers(world: World) -> None:
    api, project = world.api, world.project
    made = api.client.post(f"{V1}/assistant-tokens", json={"name": "Secret Helper"})
    assert made.status_code == 201, made.text
    helper = {"Authorization": f"Bearer {made.json()['token']}"}
    url = f"{V1}/projects/{project}/requests"
    world.cloud.queue(*flagship_script())
    sent = api.client.post(url, json={"text": NEXT}, headers=helper)
    assert sent.status_code == 202, sent.text
    view = api.settle(project, sent.json()["id"])
    assert view["awaiting"] == "clarification", view
    answers = {"hole_edge_offset": "13.75 mm", "hole_reference": "corner"}
    answered = api.client.post(
        f"{url}/{view['id']}/clarifications", json={"answers": answers}, headers=helper
    )
    assert answered.status_code == 202, answered.text
    assert api.settle(project, view["id"])["awaiting"] == "approval"
    only_these_were_sent(world, *[NEXT] * 2, private=("Secret Helper", "13.75"))


def test_reference_documents_are_searched_here_and_no_passage_is_sent(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(500)

    with pytest.raises(CADError) as refused:  # an address on another computer
        OllamaEmbedder(
            base_url="http://embed.example.com:11434",
            transport=httpx.MockTransport(answer),
        ).embed_queries([QUESTION])
    assert refused.value.code == ErrorCode.PERMISSION_DENIED and asked == []

    api, project = world.api, world.project
    monkeypatch.delenv("CADSTUDIO_KNOWLEDGE_EMBEDDER", raising=False)
    api.runtime.knowledge_store = InMemoryVectorStore()
    own, _ = api.runtime.knowledge_backend()
    assert isinstance(own, OllamaEmbedder) and is_loopback_url(own._url)

    api.runtime.knowledge_embedder = HashingEmbedder()
    add_document(api, project)
    world.cloud.queue(ASK)
    sent = api.client.post(f"{V1}/projects/{project}/requests", json={"text": QUESTION})
    view = api.settle(project, sent.json()["id"])
    only_these_were_sent(world, QUESTION, private=(BURRS, "deburring", "shop_rules"))
    assert view["answer"]["outcome"] == "cloud_model", view
    assert any("deburring" in p["text"] for p in view["answer"]["passages"])
