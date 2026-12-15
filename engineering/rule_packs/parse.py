"""Read a rule pack from YAML text. Safe loader only; anchors, aliases, tags and duplicate keys are refused."""

from __future__ import annotations

import yaml
from pydantic import ValidationError

from common.errors import CADError, ErrorCode
from engineering.rule_packs.models import RulePack

MAX_PACK_BYTES = 64 * 1024
MAX_RULES = 100


class _StrictLoader(yaml.SafeLoader):
    """``SafeLoader`` without aliases (no expansion bombs) and without duplicate mapping keys."""

    def compose_node(self, parent, index):  # type: ignore[no-untyped-def]
        if self.check_event(yaml.events.AliasEvent):
            raise yaml.YAMLError("aliases are not allowed in a rule pack")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):  # type: ignore[no-untyped-def]
        seen: set[object] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=True)
            if key in seen:
                raise yaml.YAMLError(f"duplicate key {key!r}")
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def _refuse(why: str, message: str, **extra: object) -> CADError:
    return CADError(
        ErrorCode.INVALID_PARAMETERS, message, details={"reason": why, **extra}
    )


def parse_pack(source: str | bytes) -> RulePack:
    """The validated pack, or ``INVALID_PARAMETERS`` (``details.reason``: ``too_large``, ``not_text``, ``bad_yaml``,
    ``bad_pack`` with ``problems``). Nothing is evaluated or imported from the text."""
    raw = source.encode("utf-8") if isinstance(source, str) else source
    if len(raw) > MAX_PACK_BYTES:
        raise _refuse(
            "too_large", f"A rule pack may be at most {MAX_PACK_BYTES} bytes."
        )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _refuse("not_text", "The rule pack is not valid UTF-8 text.") from exc
    try:
        data = yaml.load(text, Loader=_StrictLoader)  # noqa: S506 - SafeLoader subclass
    except yaml.YAMLError as exc:
        raise _refuse(
            "bad_yaml", "The rule pack is not valid YAML for this format."
        ) from exc
    if not isinstance(data, dict):
        raise _refuse(
            "bad_pack", "A rule pack is a mapping with `pack` and `rules`.", problems=[]
        )
    try:
        return RulePack.model_validate(data)
    except ValidationError as exc:
        problems = [
            {"where": ".".join(str(p) for p in e["loc"]), "problem": e["msg"]}
            for e in exc.errors()[:20]
        ]
        raise _refuse(
            "bad_pack", "The rule pack does not follow the format.", problems=problems
        ) from exc
