"""F36: the JSON schema sent to cloud models. Pydantic keeps checking the answer with the original model."""

from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import BaseModel, Field, ValidationError

from agent_core.drawing_vision import _Proposals
from agent_core.graph.nodes.classify import IntentClassification
from agent_core.requirements import ExtractionResult
from common.errors import CADError
from llm_gateway.schema import strict_schema

REFUSED = {
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minLength", "maxLength",
    "minItems", "maxItems", "default", "title",
}  # fmt: skip


def _nodes(schema: Any):
    """Every schema object; the names under ``properties`` and ``$defs`` are not keywords."""
    if isinstance(schema, list):
        for item in schema:
            yield from _nodes(item)
    elif isinstance(schema, dict):
        yield schema
        for key, value in schema.items():
            if key in ("properties", "$defs"):
                for child in value.values():
                    yield from _nodes(child)
            else:
                yield from _nodes(value)


@pytest.mark.parametrize("model", [IntentClassification, ExtractionResult, _Proposals])
def test_every_schema_of_the_agent_has_a_strict_form(model):
    original = model.model_json_schema()
    before = json.dumps(original)
    strict = strict_schema(original)
    assert json.dumps(original) == before  # the input is not changed
    objects = 0
    for node in _nodes(strict):
        assert not REFUSED & set(node), node
        if node.get("type") == "object":
            objects += 1
            assert node["additionalProperties"] is False
            assert node["required"] == list(node["properties"])
    assert objects


def test_limits_are_told_in_words_and_still_checked_by_pydantic():
    strict = strict_schema(IntentClassification.model_json_schema())
    text = strict["properties"]["confidence"]["description"]
    assert "minimum 0" in text and "maximum 1" in text
    with pytest.raises(ValidationError):
        IntentClassification.model_validate({"intent": "x", "confidence": 1.5})


def test_values_that_may_be_absent_stay_nullable():
    strict = strict_schema(ExtractionResult.model_json_schema())
    unit = strict["$defs"]["ExtractedField"]["properties"]["unit"]
    assert {"type": "null"} in unit["anyOf"]


def test_a_field_named_like_a_keyword_is_kept():
    class Odd(BaseModel):
        title: str
        default: str

    assert set(strict_schema(Odd.model_json_schema())["properties"]) == {
        "title",
        "default",
    }


def test_an_optional_number_without_null_is_refused():
    """Listing it as required would make the model invent a number."""

    class Bad(BaseModel):
        size_mm: float = Field(default=10.0)

    with pytest.raises(CADError):
        strict_schema(Bad.model_json_schema())
