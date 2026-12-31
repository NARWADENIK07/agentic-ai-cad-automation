"""F39 step 1: the answer format of the model, in the strict form that cloud models get (section B3)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from drafting_support import GOOD, PLAIN_FLANGE, drafting, swap
from pydantic import ValidationError

from llm_gateway.schema import strict_schema

FEATURE_TYPES = {
    "block", "disc", "section", "angle", "boss", "hole", "hole_circle", "corner_holes", "keyway", "shell", "fillet",
    "chamfer",
}  # fmt: skip
REFUSED = {
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minLength", "maxLength", "minItems",
    "maxItems", "uniqueItems", "default", "title", "oneOf", "not", "nullable",
}  # fmt: skip
MAX_NULLABLE = 16  # Anthropic, models up to 5.5, read on 2026-12-31


def _nodes(schema: Any):
    if isinstance(schema, list):
        for item in schema:
            yield from _nodes(item)
    elif isinstance(schema, dict):
        yield schema
        for key, value in schema.items():
            children = value.values() if key in ("properties", "$defs") else [value]
            for child in children:
                yield from _nodes(child)


def _strict() -> dict[str, Any]:
    return strict_schema(drafting().PartDraft.model_json_schema())


def _refs(schema: Any) -> set[str]:
    return {n["$ref"].rsplit("/", 1)[1] for n in _nodes(schema) if "$ref" in n}


def test_the_strict_form_has_only_what_cloud_models_accept():
    objects = 0
    for node in _nodes(_strict()):
        assert not REFUSED & set(node), node
        if node.get("type") == "object":
            objects += 1
            assert node["properties"], "an open map comes back empty"
            assert node["additionalProperties"] is False
            assert node["required"] == list(node["properties"])
        if "anyOf" in node:
            assert not {"type", "properties"} & set(node)
        assert all(isinstance(x, str) for x in node.get("enum", []))
    assert objects == 4  # the draft, a feature, a value, a choice


def test_only_four_fields_may_be_null():
    nullable = [
        n
        for n in _nodes(_strict())
        if {"type": "null"} in n.get("anyOf", [])
        or (isinstance(n.get("type"), list) and "null" in n["type"])
    ]
    assert len(nullable) == 4 <= MAX_NULLABLE


def test_the_format_does_not_contain_itself():
    defs = _strict()["$defs"]

    def reached(name: str, path: tuple[str, ...]) -> None:
        assert name not in path, f"{name} contains itself"
        for other in _refs(defs[name]):
            reached(other, (*path, name))

    for name in defs:
        reached(name, ())


def test_the_feature_types_are_the_accepted_ones():
    enums = [set(n["enum"]) for n in _nodes(_strict()) if "enum" in n]
    assert FEATURE_TYPES in enums


def test_the_model_has_no_field_for_what_only_code_may_say():
    names = {name for n in _nodes(_strict()) for name in n.get("properties", {})}
    assert names == {
        "features", "values", "choices", "not_expressible", "id", "type", "feature", "key", "number", "unit", "quote",
        "choice",
    }  # fmt: skip


@pytest.mark.parametrize("extra", ["source", "confirmed", "operation", "file"])
def test_an_extra_field_is_refused(extra):
    answer = json.loads(json.dumps(PLAIN_FLANGE.draft))
    answer["values"][0][extra] = "user"
    d = drafting()
    with pytest.raises(ValidationError):
        d.PartDraft.model_validate(answer)


@pytest.mark.parametrize("name", GOOD)
def test_a_good_draft_is_read_and_written_unchanged(name):
    read = drafting().PartDraft.model_validate(GOOD[name].draft)
    assert read.model_dump(mode="json") == GOOD[name].draft


def test_capital_letters_of_a_listed_word_do_not_matter():
    text = swap(json.dumps(PLAIN_FLANGE.draft), '"type": "disc"', '"type": "Disc"')
    read = drafting().PartDraft.model_validate(json.loads(text))
    assert read.features[0].type == "disc"


def test_an_unknown_feature_type_is_refused():
    text = swap(json.dumps(PLAIN_FLANGE.draft), '"type": "disc"', '"type": "gear"')
    d = drafting()
    with pytest.raises(ValidationError):
        d.PartDraft.model_validate(json.loads(text))


def test_more_than_200_features_are_refused():
    answer = json.loads(json.dumps(PLAIN_FLANGE.draft))
    answer["features"] = [{"id": f"h{i}", "type": "hole"} for i in range(201)]
    d = drafting()
    with pytest.raises(ValidationError):
        d.PartDraft.model_validate(answer)
