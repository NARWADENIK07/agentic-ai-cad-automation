"""Role proposals from a vision model (F25). The proposals are advice; ``assign_roles`` verifies them.

The model sees the image and the text boxes found by software, wrapped as untrusted data. It can only point at
existing item ids with a field of the mounting-plate intent; anything else is dropped by code.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from agent_core.prompts import load_prompt, wrap_untrusted
from engineering.drawing_intake import DrawingInterpretation, RoleProposal
from engineering.drawing_intake.preprocess import image_kind
from llm_gateway import ImagePart, LLMGateway, Message


class _Proposals(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposals: list[RoleProposal] = Field(default_factory=list)


def make_vision_proposer(gateway: LLMGateway):
    """A ``Proposer`` for ``read_drawing``. A failed model call yields no proposals, never an error."""

    def propose(image: bytes, interp: DrawingInterpretation) -> list[RoleProposal]:
        kind = image_kind(image)
        if kind is None:
            return []
        listing = "\n".join(
            f"{i.id}: {i.raw_text}"
            for i in interp.items
            if i.kind in ("length", "diameter") and i.value_mm is not None
        )
        if not listing:
            return []
        prompt = load_prompt("drawing_roles")
        media = "image/png" if kind == "png" else "image/jpeg"
        messages = [
            Message(role="system", content=prompt.render()),
            Message(
                role="user",
                content=wrap_untrusted("drawing_text", interp.source_name, listing),
                images=(ImagePart(media_type=media, data=image),),
            ),  # type: ignore[arg-type]
        ]
        res = gateway.structured(messages, _Proposals)
        if not res.ok or res.data is None:
            interp.notes.append("The vision model gave no role proposals.")
            return []
        return list(res.data.value.proposals)

    return propose
