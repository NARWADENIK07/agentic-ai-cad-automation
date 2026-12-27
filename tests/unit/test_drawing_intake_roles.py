"""F25 roles, confirmation and requirements: nothing from a drawing is used until a person confirms it."""

from __future__ import annotations

import pytest

from common.errors import CADError
from engineering.drawing_intake import (
    Confirmation,
    RoleProposal,
    TextBox,
    apply_confirmations,
    assign_roles,
    interpret_boxes,
    pending_confirmations,
    to_requirements,
)


def boxes(
    *texts: str, source: str = "pdf_text", confidence: float = 1.0
) -> list[TextBox]:
    return [
        TextBox(
            text=t,
            page=1,
            x=0.1,
            y=0.1 + i * 0.03,
            w=0.05,
            h=0.02,
            confidence=confidence,
            source=source,
        )  # type: ignore[arg-type]
        for i, t in enumerate(texts)
    ]


def read(*texts: str, **kw):
    return interpret_boxes(
        boxes(*texts, **kw), source_name="plate.pdf", source_sha256="0" * 64
    )


def by_text(interp, text):
    return next(i for i in interp.items if i.raw_text == text)


def test_a_clean_hole_diameter_is_critical_and_pending_until_confirmed():
    """The review point: a diameter that reads perfectly must still be confirmed by a person."""
    interp = assign_roles(read("units mm", "120", "4x Ø8"))
    dia = by_text(interp, "4x Ø8")
    assert (
        dia.status == "ok"
        and dia.reasons == ["role_guess"]
        and dia.field == "hole_diameter"
    )
    assert dia.critical is True
    assert dia.id in interp.pending_ids and interp.ready is False
    assert "hole_diameter" not in to_requirements(interp)  # unconfirmed: not usable


def test_a_bare_number_proposed_as_the_hole_diameter_is_just_as_critical():
    """A lost Ø that OCR returns as a clean '8.00' cannot be detected from text; the role makes it critical."""
    interp = interpret_boxes(
        boxes("units mm", "8.00", "120.00", source="ocr", confidence=0.99),
        source_name="p.png",
        source_sha256="0" * 64,
    )
    bare = by_text(interp, "8.00")
    assert (
        bare.status == "ok" and bare.reasons == []
    )  # nothing in the text gives it away
    interp = assign_roles(
        interp, [RoleProposal(item_id=bare.id, field="hole_diameter")]
    )
    bare = by_text(interp, "8.00")
    assert bare.critical and bare.id in interp.pending_ids
    assert "hole_diameter" not in to_requirements(interp)
    done = apply_confirmations(interp, [Confirmation(item_id=bare.id, action="accept")])
    assert bare.id not in done.pending_ids
    assert to_requirements(done)["hole_diameter"].value == 8.0


@pytest.mark.parametrize(
    "field", ["plate_length", "plate_width", "plate_thickness", "hole_diameter"]
)
def test_every_field_a_drawing_can_feed_is_critical(field):
    interp = read("units mm", "50")
    item = interp.items[-1]
    kind_ok = assign_roles(interp, [RoleProposal(item_id=item.id, field=field)])
    assert by_text(kind_ok, "50").critical is True


def test_proposals_for_unknown_items_unknown_fields_and_wrong_kinds_are_dropped_and_noted():
    interp = assign_roles(
        read("units mm", "120", "Ø8"),
        [
            RoleProposal(item_id="it_99", field="plate_length"),
            RoleProposal(item_id="it_2", field="hole_count"),
            RoleProposal(
                item_id="it_3", field="plate_width"
            ),  # a diameter is not a plate width
        ],
    )
    assert (
        len([n for n in interp.notes if n.startswith("Dropped a role proposal")]) == 3
    )


def test_two_different_values_for_one_role_are_a_conflict_that_cannot_be_accepted():
    interp = read("units mm", "120", "110")
    ids = [i.id for i in interp.items if i.kind == "length"]
    interp = assign_roles(
        interp, [RoleProposal(item_id=i, field="plate_length") for i in ids]
    )
    assert all(
        i.status == "conflict" and "duplicate_role" in i.reasons
        for i in interp.items
        if i.kind == "length"
    )
    with pytest.raises(CADError):
        apply_confirmations(interp, [Confirmation(item_id=ids[0], action="accept")])


def test_the_guess_is_conservative_and_never_invents_the_other_fields():
    interp = assign_roles(read("units mm", "120", "80", "10", "Ø6", "Ø6"))
    assigned = {i.field: i.raw_text for i in interp.items if i.field}
    assert assigned == {"plate_length": "120", "hole_diameter": "Ø6"}
    different = assign_roles(read("units mm", "Ø6", "Ø8"))
    assert not any(i.field for i in different.items) and any(
        "different hole diameters" in n for n in different.notes
    )


def test_accept_correct_reject_and_the_requirements_that_follow():
    interp = assign_roles(read("units mm", "120", "4x Ø8"))
    length, dia = by_text(interp, "120"), by_text(interp, "4x Ø8")
    done = apply_confirmations(
        interp,
        [
            Confirmation(item_id=length.id, action="correct", value_mm=125.0),
            Confirmation(item_id=dia.id, action="accept"),
        ],
    )
    assert done.ready
    reqs = to_requirements(done)
    assert (
        reqs["plate_length"].value == 125.0 and reqs["plate_length"].confirmed is True
    )
    assert (
        reqs["plate_length"].provenance == "extracted"
        and reqs["plate_length"].source == "attachment:plate.pdf"
    )
    assert reqs["hole_diameter"].value == 8.0 and reqs["hole_diameter"].span == "4x Ø8"
    assert reqs["hole_count"].value == 4 and reqs["hole_count"].kind == "count"
    rejected = apply_confirmations(
        interp,
        [
            Confirmation(item_id=length.id, action="reject"),
            Confirmation(item_id=dia.id, action="accept"),
        ],
    )
    assert "plate_length" not in to_requirements(rejected) and rejected.ready


def test_an_uncertain_item_blocks_until_corrected_or_accepted_and_unit_unknown_cannot_be_accepted():
    interp = read("120", "Ø8")  # no unit anywhere
    assert all(i.value_mm is None and i.status == "uncertain" for i in interp.items)
    item = interp.items[0]
    with pytest.raises(CADError):
        apply_confirmations(interp, [Confirmation(item_id=item.id, action="accept")])
    fixed = apply_confirmations(
        interp,
        [
            Confirmation(
                item_id=item.id, action="correct", value_mm=120.0, field="plate_length"
            )
        ],
    )
    assert (
        by_text(fixed, "120").value_mm == 120.0
        and "user_corrected" in by_text(fixed, "120").reasons
    )
    assert to_requirements(fixed)["plate_length"].value == 120.0
    assert fixed.ready is False  # the diameter is still pending


def test_a_lost_diameter_candidate_needs_an_explicit_decision():
    interp = interpret_boxes(
        boxes("units mm", "06.00", source="ocr", confidence=0.99),
        source_name="p.png",
        source_sha256="0" * 64,
    )
    item = by_text(interp, "06.00")
    assert item.status == "uncertain" and item.id in interp.pending_ids
    chosen = apply_confirmations(
        interp, [Confirmation(item_id=item.id, action="accept", field="hole_diameter")]
    )
    assert to_requirements(chosen)["hole_diameter"].value == 6.0
    as_length = apply_confirmations(
        interp,
        [
            Confirmation(
                item_id=item.id, action="accept", kind="length", field="plate_thickness"
            )
        ],
    )
    assert to_requirements(as_length)["plate_thickness"].value == 6.0


def test_confirmations_are_validated_and_do_not_mutate_the_input():
    interp = assign_roles(read("units mm", "120"))
    before = interp.model_dump()
    with pytest.raises(CADError):
        apply_confirmations(interp, [Confirmation(item_id="nope", action="accept")])
    with pytest.raises(CADError):
        apply_confirmations(
            interp, [Confirmation(item_id="it_2", action="accept", field="hole_count")]
        )
    with pytest.raises(CADError):
        apply_confirmations(interp, [Confirmation(item_id="it_2", action="correct")])
    apply_confirmations(interp, [Confirmation(item_id="it_2", action="accept")])
    assert interp.model_dump() == before


def test_pending_confirmations_lists_what_a_person_must_look_at():
    interp = assign_roles(read("units mm", "120", "Ø8"))
    rows = pending_confirmations(interp)
    assert {r["raw_text"] for r in rows} == {"120", "Ø8"} and all(
        r["critical"] for r in rows
    )
    assert {r["field"] for r in rows} == {"plate_length", "hole_diameter"}


# --- the sheet unit, stated once by a person --------------------------------------------------------
def test_stating_the_sheet_unit_gives_every_waiting_item_a_value_and_confirms_nothing():
    from engineering.drawing_intake import set_sheet_unit

    interp = read("120", "Ø8", "06.00")  # no unit note anywhere
    assert all(i.value_mm is None for i in interp.items) and interp.unit is None
    stated = set_sheet_unit(interp, "mm")
    assert stated.unit == "mm" and {i.raw_text: i.value_mm for i in stated.items} == {
        "120": 120.0,
        "Ø8": 8.0,
        "06.00": 6.0,
    }
    assert not any(i.confirmed for i in stated.items) and stated.ready is False
    assert {i.field for i in stated.items if i.field} == {
        "plate_length",
        "hole_diameter",
    }
    assert all(i.critical for i in stated.items if i.field)
    assert to_requirements(stated) == {}  # a unit is not a confirmation
    inches = set_sheet_unit(interp, "in")
    assert by_text(inches, "120").value_mm == pytest.approx(3048.0)


def test_the_sheet_unit_cannot_override_the_one_the_drawing_states_and_must_be_mm_or_in():
    from engineering.drawing_intake import set_sheet_unit

    with pytest.raises(CADError):
        set_sheet_unit(read("units mm", "120"), "in")
    with pytest.raises(CADError):
        set_sheet_unit(read("120"), "cm")
    assert (
        set_sheet_unit(read("units mm", "120"), "mm").unit == "mm"
    )  # same unit: harmless


def test_stating_the_unit_on_a_misread_diameter_opens_both_readings():
    from engineering.drawing_intake import set_sheet_unit

    stated = set_sheet_unit(
        interpret_boxes(
            boxes("06.00", source="ocr", confidence=0.99),
            source_name="p",
            source_sha256="0" * 64,
        ),
        "mm",
    )
    item = by_text(stated, "06.00")
    assert item.status == "uncertain" and item.candidates == [
        {"kind": "diameter", "value_mm": 6.0},
        {"kind": "length", "value_mm": 6.0},
    ]


# --- one role has one value (F34 step 1) --------------------------------------------------------------


def _ids(interp, *texts):
    return [by_text(interp, t).id for t in texts]


def test_two_confirmed_values_for_one_role_are_refused_and_name_both_items():
    interp = assign_roles(read("units mm", "120", "80"))
    length, other = _ids(interp, "120", "80")
    with pytest.raises(CADError) as exc:
        apply_confirmations(
            interp,
            [
                Confirmation(item_id=length, action="accept"),
                Confirmation(item_id=other, action="accept", field="plate_length"),
            ],
        )
    assert exc.value.code.value == "INVALID_PARAMETERS"
    assert exc.value.details["reason"] == "duplicate_role"
    assert exc.value.details["item_ids"] == [length, other]
    assert "120" in exc.value.message and "80" in exc.value.message


def test_a_second_value_in_a_later_round_is_refused_and_can_then_be_settled():
    interp = assign_roles(read("units mm", "120", "80"))
    length, other = _ids(interp, "120", "80")
    first = apply_confirmations(interp, [Confirmation(item_id=length, action="accept")])
    second = Confirmation(item_id=other, action="accept", field="plate_length")
    with pytest.raises(CADError):
        apply_confirmations(first, [second])
    settled = apply_confirmations(
        first, [Confirmation(item_id=length, action="reject"), second]
    )
    assert to_requirements(settled)["plate_length"].value == 80.0


def test_the_same_value_twice_for_one_role_is_allowed():
    interp = assign_roles(read("units mm", "Ø6", "Ø6.00"))
    done = apply_confirmations(
        interp,
        [
            Confirmation(item_id=i, action="accept", field="hole_diameter")
            for i in _ids(interp, "Ø6", "Ø6.00")
        ],
    )
    assert done.ready and to_requirements(done)["hole_diameter"].value == 6.0


def test_two_different_hole_counts_for_the_hole_diameter_are_refused():
    interp = assign_roles(read("units mm", "4x Ø6", "2x Ø6"))
    with pytest.raises(CADError) as exc:
        apply_confirmations(
            interp,
            [
                Confirmation(item_id=i, action="accept", field="hole_diameter")
                for i in _ids(interp, "4x Ø6", "2x Ø6")
            ],
        )
    assert exc.value.details["reason"] == "duplicate_role"
