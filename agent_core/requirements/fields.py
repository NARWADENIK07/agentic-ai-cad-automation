"""Which requirement fields exist and which intent needs which (F09).

Lengths are stated by the user with a unit and stored in mm (C3). Nothing here
has a default value: a missing field stays missing and becomes a question.

To add an intent: add an ``IntentSpec`` to ``INTENTS`` (and any new field to
``FIELDS``), then add golden cases. To add a field: add a ``FieldSpec``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Kind(StrEnum):
    LENGTH = "length"  # stored in mm
    COUNT = "count"  # positive integer
    ENUM = "enum"  # one of ``choices``
    TEXT = "text"  # short label, e.g. a document name
    POSITIONS = "positions"  # list of [x, y] pairs, stored in mm


@dataclass(frozen=True)
class FieldSpec:
    name: str
    kind: Kind
    label: str
    question: str
    choices: tuple[str, ...] = ()


@dataclass(frozen=True)
class GroupSpec:
    """At least one alternative (a tuple of fields that are all present) must hold."""

    name: str
    alternatives: tuple[tuple[str, ...], ...]
    ask_field: str  # field named in the question when nothing is present yet
    question: str


@dataclass(frozen=True)
class IntentSpec:
    name: str
    description: str
    required: tuple[str, ...] = ()
    groups: tuple[GroupSpec, ...] = ()
    optional: tuple[
        str, ...
    ] = ()  # can be answered, never asked when absent, not listed to the model
    executable: bool = True
    question: bool = (
        False  # F35: answered from the project's documents; nothing is planned or run
    )

    @property
    def field_names(self) -> tuple[str, ...]:
        names = list(self.required)
        for group in self.groups:
            for alt in group.alternatives:
                names.extend(n for n in alt if n not in names)
        return tuple(dict.fromkeys(names))


def _f(
    name: str, kind: Kind, label: str, question: str, choices: tuple[str, ...] = ()
) -> tuple[str, FieldSpec]:
    return name, FieldSpec(name, kind, label, question, choices)


FIELDS: dict[str, FieldSpec] = dict(
    [
        _f(
            "plate_length",
            Kind.LENGTH,
            "plate length",
            "What is the plate length (with a unit, e.g. 120 mm)?",
        ),
        _f(
            "plate_width",
            Kind.LENGTH,
            "plate width",
            "What is the plate width (with a unit)?",
        ),
        _f(
            "plate_thickness",
            Kind.LENGTH,
            "plate thickness",
            "What is the plate thickness (with a unit)?",
        ),
        _f(
            "hole_diameter",
            Kind.LENGTH,
            "hole diameter",
            "What is the hole diameter (with a unit)?",
        ),
        _f(
            "hole_count",
            Kind.COUNT,
            "number of holes",
            "How many holes should the plate have?",
        ),
        _f(
            "hole_reference",
            Kind.ENUM,
            "hole position reference",
            "Hole positions are measured from what: the plate edges, the plate center or a plate corner?",
            ("plate_edges", "plate_center", "plate_corner"),
        ),
        _f(
            "hole_edge_offset",
            Kind.LENGTH,
            "hole offset from the edges",
            "How far from the plate edges should the hole centers be (a distance with a unit, e.g. 10 mm)?",
        ),
        _f(
            "hole_offset_x",
            Kind.LENGTH,
            "hole offset in X",
            "What is the hole offset in X (with a unit)?",
        ),
        _f(
            "hole_offset_y",
            Kind.LENGTH,
            "hole offset in Y",
            "What is the hole offset in Y (with a unit)?",
        ),
        _f(
            "hole_positions",
            Kind.POSITIONS,
            "hole positions",
            "What are the hole center positions, as (x, y) pairs with a unit?",
        ),
        _f("length", Kind.LENGTH, "length", "What is the length (with a unit)?"),
        _f("width", Kind.LENGTH, "width", "What is the width (with a unit)?"),
        _f("height", Kind.LENGTH, "height", "What is the height (with a unit)?"),
        _f("diameter", Kind.LENGTH, "diameter", "What is the diameter (with a unit)?"),
        _f(
            "document_name",
            Kind.TEXT,
            "document name",
            "Which document do you mean (its name)?",
        ),
        _f(
            "parameter_name",
            Kind.TEXT,
            "parameter name",
            "Which parameter should change (its name)?",
        ),
        _f(
            "new_value",
            Kind.LENGTH,
            "new value",
            "What should the new value be (a length with a unit)?",
        ),
    ]
)

_HOLE_LAYOUT = GroupSpec(
    name="hole_layout",
    alternatives=(
        ("hole_positions",),
        ("hole_offset_x", "hole_offset_y"),
        ("hole_edge_offset",),
    ),
    ask_field="hole_edge_offset",
    question=FIELDS["hole_edge_offset"].question,
)

INTENTS: dict[str, IntentSpec] = {
    spec.name: spec
    for spec in (
        IntentSpec(
            "create_mounting_plate",
            "Create a rectangular plate with mounting holes.",
            required=(
                "plate_length",
                "plate_width",
                "plate_thickness",
                "hole_diameter",
                "hole_count",
                "hole_reference",
            ),
            groups=(_HOLE_LAYOUT,),
            optional=("document_name",),
        ),
        IntentSpec(
            "create_box",
            "Create a rectangular block (box).",
            required=("length", "width", "height"),
            optional=("document_name",),
        ),
        IntentSpec(
            "create_cylinder",
            "Create a plain cylinder.",
            required=("diameter", "height"),
            optional=("document_name",),
        ),
        IntentSpec(
            "modify_parameter",
            "Change one named dimension of an existing document.",
            required=("document_name", "parameter_name", "new_value"),
        ),
        IntentSpec(
            "inspect_document",
            "Describe an existing document (features, size).",
            required=("document_name",),
        ),
        IntentSpec(
            "knowledge_question",
            "Answer a question about the workshop's own materials, parts, processes or rules from the project's "
            "documents; nothing is created or changed.",
            executable=False,
            question=True,
        ),
        IntentSpec(
            "unsupported",
            "Anything else: not something the studio can build or do yet.",
            executable=False,
        ),
    )
}
