"""F35: the acceptance script measures what the frozen spec says. No model is called here."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from llm_gateway import FakeProvider, LLMGateway

ROOT = Path(__file__).resolve().parents[2]
DECISIONS = (ROOT / "docs/plan/DECISIONS.md").read_text("utf-8")
SPEC = (ROOT / "docs/plan/features/F35_knowledge-workspace.md").read_text("utf-8")
_spec = importlib.util.spec_from_file_location("f35", ROOT / "scripts/f35_answers.py")
assert _spec and _spec.loader
f35 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(f35)


def test_the_questions_and_the_marks_are_those_of_the_spec() -> None:
    asked = f35.questions()
    assert len(asked) == 30 and len({q["query"] for q in asked}) == 30
    frozen = re.findall(r"^- `(u\d\d)` (.+)$", SPEC, re.M)
    assert [(q["id"], q["query"]) for q in asked if q["id"][0] == "u"] == frozen
    assert sum(q["expected_phrase"] is not None for q in asked) == 10
    assert f"at least {f35.MIN_NOT_FOUND} of 20" in SPEC
    assert f"at least {f35.MIN_ANSWERED} of 10" in SPEC
    assert f35.WARM_UP not in {q["query"] for q in asked}


def view(outcome: str, *citations: list[str]) -> dict[str, Any]:
    passages = [
        {"id": "P1", "text": "Use a deburring\ntool."},
        {"id": "P2", "text": "x"},
    ]
    return {
        "answer": {
            "outcome": outcome,
            "sentences": [{"text": "s", "citations": c} for c in citations],
            "passages": passages,
        }
    }


@pytest.mark.parametrize(
    ("phrase", "seen", "ok", "uncited"),
    [
        ("deburring tool", view("answered", ["P1"]), True, 0),
        ("deburring tool", view("answered", ["P2"]), False, 0),
        ("deburring tool", view("answered", ["P1"], []), True, 1),
        ("deburring tool", view("answered", ["P1", "P9"]), True, 1),
        ("deburring tool", view("not_found"), False, 0),
        ("deburring tool", view("passages_only"), False, 0),
        (None, view("not_found"), True, 0),
        (None, view("passages_only"), False, 0),
        (None, view("answered", ["P1"]), False, 0),
        (None, {"answer": None, "error": {"code": "X"}}, False, 0),
    ],
)
def test_one_question_is_judged_strictly(
    phrase: str | None, seen: dict[str, Any], ok: bool, uncited: int
) -> None:
    got = f35.judge({"expected_phrase": phrase}, seen)
    assert (got["ok"], got["uncited"]) == (ok, uncited)


@pytest.mark.parametrize(
    ("answered", "not_found", "uncited", "passed"),
    [
        (8, 18, 0, [True, True, True]),
        (7, 17, 1, [False, False, False]),
    ],
)
def test_the_marks_are_met_or_missed_at_the_edge(
    answered: int, not_found: int, uncited: int, passed: list[bool]
) -> None:
    rows = [
        {"expected_phrase": "x", "ok": n < answered, "uncited": 0} for n in range(10)
    ]
    rows += [
        {"expected_phrase": None, "ok": n < not_found, "uncited": 0} for n in range(20)
    ]
    rows[0]["uncited"] = uncited
    assert [m["ok"] for m in f35.marks(rows)] == passed
    assert not any(m["ok"] for m in f35.marks(rows[:5])[1:])  # an unfinished run


def test_the_old_list_does_not_offer_the_new_intent() -> None:
    reply = {"intent": "knowledge_question", "confidence": 0.9, "reason": ""}
    provider = FakeProvider([reply, reply])
    case = SimpleNamespace(
        id="c", request="what about burrs", attachments=(), intent="unsupported"
    )
    (row,) = f35.classify_cases(LLMGateway(provider), [case])
    assert (row["before"], row["after"]) == ("unsupported", "knowledge_question")
    offered = ["knowledge_question" in c.messages[0].content for c in provider.calls]
    assert offered == [False, True] and f35.right([row]) == (1, 0)


@pytest.mark.parametrize("url", ["", "sqlite:///rel.sqlite3", "postgresql://x/y"])
def test_only_a_new_scratch_database_is_used(
    url: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for value in (url, f"sqlite:///{ROOT / 'output/cadstudio.sqlite3'}"):
        monkeypatch.setenv("CADSTUDIO_DATABASE_URL", value)
        with pytest.raises(SystemExit):
            f35._database()
    monkeypatch.setenv("CADSTUDIO_DATABASE_URL", f"sqlite:///{tmp_path / 'n.sqlite3'}")
    assert f35._database().endswith("n.sqlite3")


def test_a_run_is_never_repeated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(f35, "RUNS", tmp_path)
    monkeypatch.setattr(f35, "_commit", lambda: "c")
    monkeypatch.setattr(f35, "Studio", lambda _e: None)
    for name in ("run2_hashing", "run2_confirm_hashing"):
        (tmp_path / f"{name}.jsonl").write_text("{}", encoding="utf-8")
    for confirm in (False, True):
        with pytest.raises(FileExistsError):
            f35.run_answers("hashing", confirm=confirm)


def test_the_confirmation_set_is_the_one_of_the_decision() -> None:
    """D-085: ten questions of their own, none of the 30, none with an answer."""
    decision = DECISIONS[DECISIONS.index("## D-085") :]
    asked = f35.confirmation()
    accepted = re.findall(r"^\| `(c\d\d)` \| (.+?) \|", decision, re.M)
    assert [(q["id"], q["query"]) for q in asked] == accepted and len(accepted) == 10
    assert all(q["expected_phrase"] is None for q in asked)
    assert not {q["query"] for q in asked} & {q["query"] for q in f35.questions()}
    assert f"at least {f35.MIN_CONFIRMED} of 10 `not_found`" in decision


@pytest.mark.parametrize(
    ("found", "uncited", "passed"), [(9, 0, [True, True]), (8, 1, [False, False])]
)
def test_the_marks_of_the_confirmation_set(
    found: int, uncited: int, passed: list[bool]
) -> None:
    rows = [{"ok": n < found, "uncited": 0} for n in range(10)]
    rows[0]["uncited"] = uncited
    assert [m["ok"] for m in f35.confirmation_marks(rows)] == passed
    assert not f35.confirmation_marks(rows[:9])[1]["ok"]  # an unfinished run


def test_run_one_stays_in_the_report_as_missed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every run is listed, and every answered question is there in full."""
    first = [p for p in f35.RUNS.iterdir() if not p.name.startswith("run")]
    assert len(first) == 3
    for path in first:
        (tmp_path / path.name).write_bytes(path.read_bytes())
    monkeypatch.setattr(f35, "RUNS", tmp_path)
    text = f35.report()
    assert text.count("| 17 of 20 | **MISSED** |") == 4  # overview and details
    assert "| 1 | Classification |" in text and "before 71, after 70" in text
    assert text.count("| 2 | ") == 5 and "not run" in text
    row = {
        **f35.confirmation()[0],
        "outcome": "answered",
        "ok": False,
        "uncited": 0,
        "right_passage": None,
        "seconds": 1.0,
        "sentences": [{"text": "The oven runs.", "citations": ["P1"]}],
        "passages": [{"id": "P1", "document_name": "a.txt", "heading_path": []}],
    }
    head = {"commit": "abcdefgh", "model": "m", "embedder": "hashing", "started": "x"}
    lines = "\n".join(json.dumps(x) for x in (head, row))
    (tmp_path / "run2_confirm_hashing.jsonl").write_text(lines, encoding="utf-8")
    text = f35.report()
    assert "- The oven runs. [P1: a.txt, no heading]" in text
    for name in ("hashing", "nomic"):
        for stored in f35._read(name, 1)[1]:
            for sentence in stored["sentences"]:
                assert " ".join(sentence["text"].split()) in text


def test_the_new_code_rules_touch_no_case_that_can_be_built() -> None:
    """D-085, 2B: what code decides alone, over all requests of the evaluation suites."""
    from agent_core.eval.suites import load_suite
    from agent_core.knowledge_answers import is_plain_question
    from agent_core.requirements.shapes import refused_build

    for case in load_suite("all"):
        if case.intent != "unsupported":
            assert refused_build(case.request) is None, case.id
            assert not is_plain_question(case.request), case.id
