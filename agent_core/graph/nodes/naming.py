"""The name of a new part: use what the request says, or ask (D-081). Deterministic; the store says what is taken."""

from __future__ import annotations

from agent_core.graph.deps import AgentDeps
from agent_core.requirements import MissingItem, Requirement
from agent_core.requirements.part_name import (
    SaidName,
    name_problem,
    read_part_name,
    shown,
)
from common.errors import CADError, ErrorCode

NAME_FIELD = "document_name"
BASE_NAME = {
    "create_mounting_plate": "mounting_plate",
    "create_box": "box",
    "create_cylinder": "cylinder",
    "create_part": "part",
}
_ASK = "What should the new part be called?"


def is_taken(deps: AgentDeps, project: str, name: str) -> bool:
    if deps.execution is None:
        return False
    try:
        deps.execution.store.get_manifest(project, name)
    except CADError as exc:
        if exc.code is ErrorCode.DOCUMENT_NOT_FOUND:
            return False
        raise
    return True


def unique_name(deps: AgentDeps, project: str, base: str) -> str:
    """``base``, or ``base_2``, ``base_3`` ... so an existing document is never touched."""
    for n in range(1, 1000):
        name = base if n == 1 else f"{base}_{n}"
        if not is_taken(deps, project, name):
            return name
    raise CADError(ErrorCode.CONFLICT, "Too many documents share this name.")


def _unclear(said: SaidName) -> str | None:
    if said.trouble is None:
        return None
    if said.trouble == "several":
        return f"The request says more than one name for the part: {said.words}."
    if said.trouble == "not_read":
        return f"The request speaks of a name, but it could not be read: {shown(said.words)}."
    return f"It is not clear which name {shown(said.words)} gives to the part."


def _taken(name: str) -> str:
    return f"A part named {shown(name)} already exists in this project."


def settle_name(
    deps: AgentDeps,
    project: str,
    intent: str,
    request: str,
    requirements: dict[str, Requirement],
) -> tuple[dict[str, Requirement], MissingItem | None]:
    """The requirements with the name of the new part, or without it and with the question to ask.

    An answer of the person counts more than the request. No name anywhere: no question, the part is numbered.
    """
    given = requirements.get(NAME_FIELD)
    said = SaidName() if given else read_part_name(request)
    others = {k: v for k, v in requirements.items() if k != NAME_FIELD}
    name = str(given.value) if given else next(iter(said.names), None)
    free = [
        n for n in said.names if not name_problem(n) and not is_taken(deps, project, n)
    ]
    why = _unclear(said)
    if why is None:
        if name is None:
            return others, None
        why = name_problem(name)
        if why is None and is_taken(deps, project, name):
            why = _taken(name)
            numbered = unique_name(deps, project, name)
            free = [] if name_problem(numbered) else [numbered]
        if why is None:
            return {
                **others,
                NAME_FIELD: given
                or Requirement(
                    field=NAME_FIELD,
                    kind="text",
                    value=name,
                    provenance="user",
                    source="request",
                    span=name,
                ),
            }, None
    if said.trouble != "several" or len(free) < 2:
        automatic = unique_name(deps, project, BASE_NAME[intent])
        free = list(dict.fromkeys([*free, automatic]))
    return others, MissingItem(
        field=NAME_FIELD,
        reason="conflict" if given is None else "invalid_answer",
        question=f"{why} {_ASK}",
        choices=free,
    )


def name_notes(deps: AgentDeps, project: str, request: str, used: str) -> list[str]:
    """The line of the plan when the part is not called what the request said."""
    said = read_part_name(request)
    tail = f"This part is called '{used}'."
    if said.trouble is not None:
        return [f"{_unclear(said)} {tail}"]
    if not said.names or said.names[0] == used:
        return []
    name = said.names[0]
    why = name_problem(name) or (
        _taken(name) if is_taken(deps, project, name) else "Another name was chosen."
    )
    return [f"The name {shown(name)} was not used. {why} {tail}"]
