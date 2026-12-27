"""F35 over HTTP: a question through a real job, its answer in the request view and as one message."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from api_support import V1, Api

from backend.app.database.models import AuditLog, JobEvent, Message
from knowledge_engine.embeddings import HashingEmbedder
from knowledge_engine.vector_store import InMemoryVectorStore

FOLDER = Path(__file__).resolve().parents[1] / "fixtures" / "knowledge"
GOLD = json.loads((FOLDER / "gold.json").read_text(encoding="utf-8"))["queries"]
ASK = {"intent": "knowledge_question", "confidence": 0.9, "reason": "test"}
LOOKED = {"asked_for": "a method", "answers": True}  # the second look (D-085)
BURRS = "Remove burrs from every drilled hole with a deburring tool."


@pytest.fixture
def kapi(api: Api) -> Api:
    api.runtime.knowledge_store = InMemoryVectorStore()
    api.runtime.knowledge_embedder = HashingEmbedder()
    return api


def upload(api: Api, project: str, name: str = "shop_rules.md") -> str:
    r = api.client.post(
        f"{V1}/projects/{project}/knowledge",
        params={"filename": name},
        content=(FOLDER / name).read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def quoting(phrase: str) -> Any:
    """A model that answers with the sentence around ``phrase`` when a passage has it, else says "not found"."""

    def answer(messages: list[Any]) -> dict[str, Any]:
        for block in messages[-1].content.split("<untrusted_data ")[1:]:
            text = " ".join(
                block.split("\n", 1)[1].split("</untrusted_data>")[0].split()
            )
            if phrase.lower() in text.lower():
                name = block.split('name="')[1].split('"')[0]
                return {
                    "found": True,
                    "sentences": [{"text": phrase, "passages": [name]}],
                }
        return {"found": False, "sentences": []}

    return answer


def ask(api: Api, project: str, text: str, *script: Any) -> dict[str, Any]:
    api.provider.queue(ASK, *script)
    return api.submit_settled(project, text=text, script=False)


def rows(api: Api, model: Any) -> list[Any]:
    with api.runtime.session_factory() as session:
        return list(session.query(model))


def test_the_answer_is_in_the_view_and_stored_once_as_a_message(kapi: Api) -> None:
    project = kapi.project()
    document = upload(kapi, project)
    view = ask(
        kapi, project, "what about burrs after drilling", quoting(BURRS[:-1]), LOOKED
    )
    assert view["status"] == "completed" and view["job_status"] == "completed"
    assert view["awaiting"] is None and view["plan"] is None and view["report"] is None
    answer = view["answer"]
    assert answer["outcome"] == "answered" and answer["note"] is None
    (passage,) = answer["passages"]
    assert answer["sentences"][0]["citations"] == [passage["id"]]
    assert passage["document_id"] == document and not passage["deleted"]
    assert "deburring tool" in passage["text"]
    assert passage["heading_path"][-1] == "Burrs"

    (message,) = [m for m in rows(kapi, Message) if m.role == "assistant"]
    assert message.content == BURRS[:-1]
    assert message.data["request_id"] == view["id"]
    assert "text" not in message.data["passages"][0]
    from backend.app.repositories.base import Scope
    from backend.app.repositories.runs import MessageRepository

    with kapi.runtime.session_factory.begin() as session:  # the run is repeated
        MessageRepository(session, Scope(kapi.user_id, project)).add_answer(
            view["id"], "again", {}
        )
    assert len([m for m in rows(kapi, Message) if m.role == "assistant"]) == 1

    # neither the events nor the audit log hold text of the document
    logged = json.dumps(
        [e.payload for e in rows(kapi, JobEvent)]
        + [e.data for e in rows(kapi, AuditLog)]
    )
    assert "deburring" not in logged and "burrs" not in logged


@pytest.mark.parametrize("question", GOLD, ids=lambda q: q["id"])
def test_no_gold_question_shows_an_uncited_sentence(kapi: Api, question: Any) -> None:
    project = kapi.project()
    for name in ("shop_rules.md", "material_notes.md", "finishing_guide.txt"):
        upload(kapi, project, name)
    phrase = question["expected_phrase"] or "a phrase that no document has"
    answer = ask(kapi, project, question["query"], quoting(phrase), LOOKED)["answer"]
    ids = {p["id"]: p["text"] for p in answer["passages"]}
    assert answer["outcome"] == (
        "not_found" if question["kind"] == "negative" else "answered"
    )
    for sentence in answer["sentences"]:
        assert sentence["citations"]
        source = " ".join(" ".join(ids[c] for c in sentence["citations"]).split())
        assert sentence["text"].lower() in source.lower()


def test_an_answer_that_fails_the_check_shows_only_labelled_passages(kapi: Api) -> None:
    project = kapi.project()
    upload(kapi, project)
    invented = {
        "found": True,
        "sentences": [{"text": "Keep 15 mm from the edge.", "passages": ["P1"]}],
    }
    view = ask(kapi, project, "how far from the edge", invented)
    assert view["answer"]["outcome"] == "passages_only"
    assert view["answer"]["note"] == "Closest passages, may not be relevant."
    assert view["answer"]["passages"] and "15 mm" not in json.dumps(view)


def test_a_project_without_documents_and_other_projects(kapi: Api) -> None:
    upload(kapi, kapi.project("Other"))
    view = ask(kapi, kapi.project(), "what about burrs")
    assert view["answer"]["outcome"] == "no_documents"
    assert view["answer"]["passages"] == [] and view["answer"]["note"] is None


def test_after_the_document_is_deleted_the_sentence_stays_without_its_passage(
    kapi: Api,
) -> None:
    project = kapi.project()
    document = upload(kapi, project)
    view = ask(
        kapi, project, "what about burrs after drilling", quoting(BURRS[:-1]), LOOKED
    )
    base = f"{V1}/projects/{project}"
    assert kapi.client.delete(f"{base}/knowledge/{document}").status_code == 200
    again = kapi.client.get(f"{base}/requests/{view['id']}").json()["answer"]
    assert again["sentences"] == view["answer"]["sentences"]
    assert again["passages"][0]["deleted"] and again["passages"][0]["text"] is None


def test_a_viewer_reads_the_answer_and_a_part_request_has_none(kapi: Api) -> None:
    project = kapi.project()
    upload(kapi, project)
    view = ask(
        kapi, project, "what about burrs after drilling", quoting(BURRS[:-1]), LOOKED
    )
    viewer = kapi.add_member(project, "v@example.test", "viewer")
    url = f"{V1}/projects/{project}/requests"
    assert viewer.get(f"{url}/{view['id']}").json()["answer"]["outcome"] == "answered"
    assert viewer.post(url, json={"text": "what about burrs"}).status_code == 403
    assert kapi.submit_settled(project)["answer"] is None


def test_an_assistant_gets_no_text_of_a_document(kapi: Api) -> None:
    """D-e: its own question is refused; in a person's request the answer is hidden."""
    project = kapi.project()
    upload(kapi, project)
    view = ask(
        kapi, project, "what about burrs after drilling", quoting(BURRS[:-1]), LOOKED
    )
    made = kapi.client.post(f"{V1}/assistant-tokens", json={"name": "Helper"})
    assert made.status_code == 201, made.text
    helper = kapi.anonymous()
    helper.headers["Authorization"] = f"Bearer {made.json()['token']}"
    url = f"{V1}/projects/{project}/requests"
    seen = helper.get(f"{url}/{view['id']}")
    assert seen.status_code == 200 and seen.json()["answer"] is None
    assert "deburring" not in seen.text

    calls = len(kapi.provider.calls)
    kapi.provider.queue(ASK)
    own = helper.post(url, json={"text": "what about burrs after drilling"})
    assert own.status_code == 202, own.text
    settled = kapi.settle(project, own.json()["id"])
    assert settled["error"]["code"] == "PERMISSION_DENIED"
    assert settled["answer"] is None and len(kapi.provider.calls) == calls + 1


@pytest.mark.parametrize(
    "intent",
    [
        "unsupported",
        "knowledge_question",
        "create_box",
        "modify_parameter",
        "inspect_document",
    ],
)
def test_the_bracket_keeps_its_refusal_in_a_project_with_documents(
    kapi: Api, intent: str
) -> None:
    """D-085, the owner's condition for 2B; D-086, also a sure change or inspection."""
    project = kapi.project()
    upload(kapi, project)
    kapi.provider.queue({"intent": intent, "confidence": 1.0, "reason": "test"})
    text = "Design an L-shaped bracket 100 mm long."
    view = kapi.submit_settled(project, text=text, script=False)
    assert view["status"] == "failed" and view["answer"] is None
    assert view["error"]["code"] == "CAPABILITY_UNSUPPORTED"
    assert view["error"]["reason"] == "unsupported_shape"


def test_a_refused_question_is_looked_up_only_where_documents_are(kapi: Api) -> None:
    refused = {"intent": "unsupported", "confidence": 0.9, "reason": "test"}
    text = "What is the weather in Pune tomorrow?"
    kapi.provider.queue(refused)
    empty = kapi.submit_settled(kapi.project("Empty"), text=text, script=False)
    assert empty["error"]["code"] == "CAPABILITY_UNSUPPORTED"
    project = kapi.project()
    upload(kapi, project)
    kapi.provider.queue(refused, {"found": False, "sentences": []})
    view = kapi.submit_settled(project, text=text, script=False)
    assert view["error"] is None and view["answer"]["outcome"] == "not_found"
