"""CONTRACTS C5 name mapping (F00, ADR D-010).

These tests lock the mapping between contract operation names and the names
already registered in the repository. When a feature adds or removes an
operation, update the mapping in CONTRACTS.md, here, and the change log.
"""

from cad_engine.registry import (
    document_action_registry,
    operation_registry,
)


EXISTING_CREATION_OPERATIONS = {
    "create_box",
    "create_cylinder",
    "create_sphere",
    "create_cone",
    "create_sketch",
    "create_pad",
    "create_pocket",
}

EXISTING_DOCUMENT_ACTIONS = {
    "inspect_document",
    "append_pad",
    "append_pocket",
}

# C5 contract names that have an implementation under a different or same name.
C5_MAPPED_TO_EXISTING = {
    "create_box": {"create_box"},
    "create_cylinder": {"create_cylinder"},
    "create_sphere": {"create_sphere"},
    "create_cone": {"create_cone"},
    "create_sketch": {"create_sketch"},
    "add_pad": {"create_pad", "append_pad"},
    "add_pocket": {"create_pocket", "append_pocket"},
    "inspect_document": {"inspect_document"},
}

# C5 contract names with no implementation yet.
C5_NOT_IMPLEMENTED = {
    "add_hole",
    "create_fillet",
    "create_chamfer",
    "modify_parameter",
    "validate_document",
    "save_document",
    "export_document",
}


def test_creation_registry_matches_recorded_names():
    assert set(operation_registry.list_operations()) == (EXISTING_CREATION_OPERATIONS)


def test_document_action_registry_matches_recorded_names():
    assert set(document_action_registry.list_actions()) == (EXISTING_DOCUMENT_ACTIONS)


def test_every_mapped_contract_name_resolves_to_registered_names():
    registered = EXISTING_CREATION_OPERATIONS | EXISTING_DOCUMENT_ACTIONS

    for contract_name, existing in C5_MAPPED_TO_EXISTING.items():
        assert existing <= registered, contract_name


def test_unimplemented_contract_names_are_not_registered():
    registered = EXISTING_CREATION_OPERATIONS | EXISTING_DOCUMENT_ACTIONS

    assert not (C5_NOT_IMPLEMENTED & registered)


def test_mapping_covers_every_initial_c5_name():
    initial_c5_names = {
        "create_box",
        "create_cylinder",
        "create_sphere",
        "create_cone",
        "create_sketch",
        "add_pad",
        "add_pocket",
        "add_hole",
        "create_fillet",
        "create_chamfer",
        "modify_parameter",
        "inspect_document",
        "validate_document",
        "save_document",
        "export_document",
    }

    assert set(C5_MAPPED_TO_EXISTING) | C5_NOT_IMPLEMENTED == initial_c5_names
