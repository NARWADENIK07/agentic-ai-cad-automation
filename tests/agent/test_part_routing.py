"""F39 step 3: which request becomes a draft of a whole part. Code decides, and only with the release switch on."""

from __future__ import annotations

import importlib

import pytest
from exec_support import IDS, Env
from part_talk_support import FLANGE, FLANGE_DRAFT, Talk, recorded, said

from agent_core.eval.part_cases import load_parts
from agent_core.eval.suites import SUITE_DIR
from agent_core.graph import AgentDeps, start_request
from agent_core.requirements.part_shapes import NewPart, read_new_part
from agent_core.requirements import INTENTS
from agent_core.requirements.shapes import BUILDABLE

CASES = {p.id: p for p in load_parts(SUITE_DIR / "parts_practice.yaml")}
OTHER_INTENTS = ("create_box", "create_cylinder", "create_mounting_plate", "unsupported")  # fmt: skip


def read(request: str):
    return importlib.import_module("agent_core.requirements.part_shapes").read_new_part(request)  # fmt: skip


# ---- the switch --------------------------------------------------------------------------------
def test_the_switch_is_off_by_default(tmp_path):
    assert AgentDeps(gateway=Env(tmp_path).deps.gateway).whole_parts is False


@pytest.mark.parametrize("intent", OTHER_INTENTS)
@pytest.mark.parametrize("case", CASES)
def test_switched_off_every_answer_is_the_one_of_today(tmp_path, case, intent):
    """The same request and model answer, with the graph as it was: no draft is asked for."""
    script = [said(intent), {"fields": []}]
    off = Talk(tmp_path / "a", script, released=False)
    plain = Env(tmp_path / "b", script=script)
    got = off.start(CASES[case].request)
    want = start_request(plain.graph, user_request=CASES[case].request, **IDS)
    assert (got.status, got.intent, got.error) == (want.status, want.intent, want.error)
    assert got.intent != "create_part"


def test_switched_off_the_refusal_sentence_is_unchanged(tmp_path):
    talk = Talk(tmp_path, [said("create_cylinder")], released=False)
    result = talk.start(FLANGE)
    assert result.error["message"] == (
        'The studio cannot build this shape yet: the request says "bore". '
        "It can build a rectangular plate with holes, a box or a plain cylinder. Nothing was built."
    )
    assert result.error["details"]["reason"] == "unsupported_shape"


# ---- switched on -------------------------------------------------------------------------------
@pytest.mark.parametrize("intent", ("create_cylinder", "create_box", "unsupported"))
@pytest.mark.parametrize("case", [k for k, p in CASES.items() if p.outcome != "refused"])  # fmt: skip
def test_a_shape_that_is_refused_today_becomes_a_draft(tmp_path, case, intent):
    if case == "practice_block_corner_holes" and intent == "unsupported":
        pytest.skip("a block with corner holes is a mounting plate; it keeps its path")
    talk = Talk(tmp_path, [said(intent), *recorded()[case]])
    result = talk.start(CASES[case].request)
    assert result.intent == "create_part", result.error


@pytest.mark.parametrize("intent", OTHER_INTENTS)
@pytest.mark.parametrize("case", [k for k, p in CASES.items() if p.outcome == "refused"])  # fmt: skip
def test_what_cannot_be_built_is_refused_without_asking_for_a_draft(tmp_path, case, intent):  # fmt: skip
    talk = Talk(tmp_path, [said(intent)])
    result = talk.start(CASES[case].request)
    assert result.status == "failed" and len(talk.env.provider.calls) == 1
    assert result.error["code"] == "CAPABILITY_UNSUPPORTED"


@pytest.mark.parametrize(
    ("request_", "words"),
    [
        ("Make a cone 40 mm in diameter and 60 mm high.", None),
        ("Make a sphere 50 mm in diameter.", None),
        ("Make a flange with a knurled edge, 80 mm in diameter.", "knurled"),
        ("Create a tapered shaft 20 mm in diameter and 90 mm long with a keyway.", "tapered"),
        ("Make a sheet metal bracket, L-shaped, 60 mm by 40 mm.", "sheet metal"),
        ("Create a box 80 x 50 x 20 mm with engraved letters.", "engraved"),
        ("A flange 90 mm in diameter with a groove 3 mm deep.", "groove"),
        ("Make a housing for a pump with a gear inside, 90 mm long.", "gear"),
        ("Spur gear with 24 teeth and a 12 mm bore.", "gear"),
    ],
)  # fmt: skip
def test_the_refusal_names_the_words(tmp_path, request_, words):
    result = Talk(tmp_path, [said("create_box")]).start(request_)
    assert result.status == "failed" and result.plan is None
    assert result.error["details"]["reason"] in ("unsupported_shape", "no_shape_named")
    if words:
        assert f'"{words}"' in result.error["message"]
        assert "flange" in result.error["message"]  # says what can be built now
        assert BUILDABLE not in result.error["message"]
    assert "Nothing was built." in result.error["message"]


@pytest.mark.parametrize(
    "request_",
    [
        "Make the flange thicker, 20 mm instead of 15 mm.",
        "Change the flange to 130 mm in diameter.",
        "Add a boss to the flange, 20 mm high and 30 mm in diameter.",
        "Make the bore of this flange 52 mm.",
        "Make a change to the flange: 52 mm bore.",
        "Remove flange 3 from the part.",
        "Make two flanges, 120 mm in diameter and 15 mm thick.",
        "What flange thickness do we use for a 50 mm bore?",
        "How thick is a flange of 120 mm in diameter?",
        "Design a small car body, about 300 mm long.",
        "Box 80 mm long, 50 mm wide and 20 mm high.",
        "Create a cylinder 30 mm in diameter and 60 mm high.",
        "",
    ],
)  # fmt: skip
def test_these_are_no_new_part_of_another_shape(request_):
    assert read(request_) is None


@pytest.mark.parametrize(
    "request_",
    [
        FLANGE,
        "Please make me a flange for a gear pump, 120 mm in diameter.",
        "I need a 60 mm wide L-shaped bracket, 5 mm thick.",
        "I'd like a spacer 20 mm in diameter, 10 mm long, with a 6 mm hole.",
        "Can you make an enclosure 100 x 60 x 40 mm with 2 mm walls?",
        "We need a stepped shaft: 20 mm in diameter and 30 mm long, then 30 mm in diameter and 40 mm long.",
        "Flange without grooves, 120 mm in diameter and 15 mm thick, 50 mm bore.",
    ],
)
def test_these_are_new_parts(request_):
    part = read(request_)
    assert part is not None and part.cannot == ""


def test_a_shaft_with_steps_is_never_built_as_a_plain_cylinder(tmp_path):
    case = "practice_shaft_three_steps"
    talk = Talk(tmp_path, [said("create_cylinder"), *recorded()[case]])
    assert talk.start(CASES[case].request).intent == "create_part"


@pytest.mark.parametrize(
    ("intent", "request_"),
    [
        ("create_box", "Box 80 mm long, 50 mm wide and 20 mm high."),
        ("create_cylinder", "Cylinder 30 mm in diameter and 60 mm high."),
        ("create_mounting_plate", "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes."),
    ],
)  # fmt: skip
def test_the_three_existing_shapes_keep_their_path(tmp_path, intent, request_):
    talk = Talk(tmp_path, [said(intent), {"fields": []}])
    assert talk.start(request_).intent == intent


# ---- the model cannot open the door ------------------------------------------------------------
def test_the_model_is_not_offered_the_new_intent(tmp_path):
    assert "create_part" not in INTENTS
    talk = Talk(tmp_path, [said("create_cylinder"), FLANGE_DRAFT])
    talk.start(FLANGE)
    assert "create_part" not in "".join(m.content for m in talk.sent)


@pytest.mark.parametrize("released", (True, False))
def test_a_model_that_answers_create_part_opens_nothing(tmp_path, released):
    talk = Talk(tmp_path, [said("create_part")], released=released)
    result = talk.start("Design a small car body, about 300 mm long.")
    assert result.status == "failed" and result.intent == "unsupported"


def test_a_shape_that_only_a_file_names_is_not_drafted(tmp_path):
    talk = Talk(tmp_path, [said("create_cylinder")])
    result = talk.start("Build the part in the file.", attachments=[{"name": "a.txt", "text": FLANGE}])  # fmt: skip
    assert result.status == "failed" and len(talk.env.provider.calls) == 1


def test_a_request_with_a_drawing_is_not_drafted(tmp_path):
    talk = Talk(tmp_path, [said("create_cylinder")])
    result = talk.start(FLANGE, drawing={"any": "drawing"})
    assert result.status == "failed" and result.intent == "unsupported"


@pytest.mark.parametrize(
    "words",
    [
        "On the inside floor stand four bosses, 8 mm in diameter and 25 mm high.",
        "Four bosses stand on the inside floor, 8 mm in diameter and 25 mm high.",
        "A boss stands in the center of the inside floor, 8 mm in diameter and 25 mm high.",
    ],
)
def test_the_verb_stand_is_no_thing(words):
    request = f"Enclosure, outside 100 mm long, 70 mm wide and 40 mm high, open at the top. {words}"  # fmt: skip
    assert read_new_part(request) == NewPart()


@pytest.mark.parametrize("words", ["with a stand", "with a stand on top"])
def test_the_noun_stand_is_still_refused(words):
    found = read_new_part(f"Create an enclosure 100 mm long and 70 mm wide {words}.")
    assert found is not None and found.cannot == "stand"
