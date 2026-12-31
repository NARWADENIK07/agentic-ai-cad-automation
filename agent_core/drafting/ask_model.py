"""One call to a model: from the words of the person to a ``PartDraft`` (F39 step 2, D-103).

The fixed instructions are the system message and hold nothing of a project. The request is a message of its own, the
last one, and is data. The answer is data too: ``check_draft`` decides what of it counts.
"""

from __future__ import annotations

from agent_core.drafting.check import Problem
from agent_core.drafting.format import PartDraft
from agent_core.drafting.vocabulary import CHOICES, VALUES
from agent_core.prompts import Prompt, load_prompt, wrap_request
from common.results import ResultEnvelope
from llm_gateway import LLMGateway, Message, StructuredResult

PROMPT = "draft_part"


def _features() -> str:
    """Every feature type with its keys and choices, from the tables that the checks use."""
    lines = []
    for type_, values in VALUES.items():
        found = [
            f"{key} ({' | '.join(allowed)})" if allowed else f"{key} (such as M6)"
            for key, allowed in CHOICES.get(type_, {}).items()
        ]
        choices = f" Choices: {', '.join(found)}." if found else ""
        lines.append(f"- {type_}. Values: {', '.join(values)}.{choices}")
    return "\n".join(lines)


def instructions(version: int | None = None) -> tuple[Prompt, str]:
    """The prompt file and its finished text. ``version`` None: the newest."""
    prompt = load_prompt(PROMPT, version)
    return prompt, prompt.render(features=_features())


def messages(request: str, version: int | None = None) -> list[Message]:
    return [
        Message(role="system", content=instructions(version)[1]),
        Message(role="user", content=wrap_request(request)),
    ]


def ask_for_draft(
    gateway: LLMGateway, request: str, *, version: int | None = None
) -> ResultEnvelope[StructuredResult]:
    """The draft of the model. The gateway repairs a broken answer once; nothing is checked against the request here."""
    return gateway.structured(messages(request, version), PartDraft)


def ask_again(
    gateway: LLMGateway,
    request: str,
    answer: str,
    problems: list[Problem],
    *,
    version: int | None = None,
) -> ResultEnvelope[StructuredResult]:
    """A second draft after our checks. ``problems`` hold fixed words and names of the model's own ``answer`` only."""
    words = " ".join(dict.fromkeys(p.message for p in problems))
    again = f"Your draft has a fault. {words} Reply again with the whole corrected JSON object."  # fmt: skip
    return gateway.structured(
        [
            *messages(request, version),
            Message(role="assistant", content=answer),
            Message(role="user", content=again),
        ],
        PartDraft,
    )
