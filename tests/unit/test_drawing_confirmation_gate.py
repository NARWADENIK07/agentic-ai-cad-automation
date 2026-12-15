"""F25 safety gate: a value read from a drawing or attachment never reaches a plan unconfirmed."""

from __future__ import annotations

import pytest

from agent_core.planning import build_cad_ir
from agent_core.planning.ir_builder import needs_confirmation
from agent_core.requirements import Requirement
from common.errors import CADError, ErrorCode


def R(field, value, kind="length", *, provenance="user", confirmed=False):
    return Requirement(
        field=field,
        kind=kind,
        value=value,
        unit="mm" if kind == "length" else None,
        provenance=provenance,
        source="request" if provenance == "user" else "attachment:p.pdf",
        span="x",
        confirmed=confirmed,
    )


def plate(**kw):
    reqs = {
        "plate_length": R("plate_length", 120),
        "plate_width": R("plate_width", 80),
        "plate_thickness": R("plate_thickness", 10),
        "hole_diameter": R("hole_diameter", 8),
        "hole_count": R("hole_count", 4, "count"),
        "hole_reference": R("hole_reference", "plate_edges", "enum"),
        "hole_edge_offset": R("hole_edge_offset", 10),
    }
    reqs.update(kw)
    return reqs


def test_user_text_counts_as_confirmed_extracted_text_does_not_until_confirmed():
    assert needs_confirmation(R("a", 1)) is False
    assert needs_confirmation(R("a", 1, provenance="extracted")) is True
    assert (
        needs_confirmation(R("a", 1, provenance="extracted", confirmed=True)) is False
    )
    assert needs_confirmation(None) is False


@pytest.mark.parametrize("field", ["plate_length", "hole_diameter", "hole_count"])
def test_an_unconfirmed_extracted_requirement_stops_the_plan_and_names_the_field(field):
    kind = "count" if field == "hole_count" else "length"
    value = 4 if field == "hole_count" else 8
    reqs = plate(**{field: R(field, value, kind, provenance="extracted")})
    with pytest.raises(CADError) as exc:
        build_cad_ir("create_mounting_plate", reqs)
    assert exc.value.code is ErrorCode.CLARIFICATION_REQUIRED and exc.value.details[
        "unconfirmed"
    ] == [field]


def test_confirmed_extracted_requirements_build_and_every_parameter_is_confirmed():
    reqs = plate(
        **{
            f: R(f, v, provenance="extracted", confirmed=True)
            for f, v in (("plate_length", 120), ("hole_diameter", 8))
        }
    )
    ir = build_cad_ir("create_mounting_plate", reqs)
    params = {p.id: p for p in ir.parameters}
    assert (
        params["plate_length"].source == "extracted"
        and params["plate_length"].confirmed is True
    )
    assert ir.approval_blockers() == []


def test_the_derived_cylinder_radius_follows_its_diameter_confirmation():
    reqs = {
        "diameter": R("diameter", 20, provenance="extracted", confirmed=True),
        "height": R("height", 5),
    }
    ir = build_cad_ir("create_cylinder", reqs)
    assert all(p.confirmed for p in ir.parameters)
