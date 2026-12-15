"""Versioned prompt files (F09).

Files are named ``<name>.v<N>.md`` in this folder. ``load_prompt(name)`` returns
the highest version unless one is requested. The version travels in the agent
state (``audit_context``) so a result can be tied to the prompt that produced it.
Placeholders are ``{{name}}`` and are replaced literally (JSON braces are safe).
To change a prompt, add a new ``.v<N+1>.md``; never edit a released version.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from common.errors import CADError, ErrorCode

PROMPT_DIR = Path(__file__).parent
_NAME = re.compile(r"^(?P<name>[a-z_]+)\.v(?P<version>\d+)\.md$")
_UNTRUSTED_TAG = re.compile(r"<\s*/?\s*(untrusted_data|user_request)", re.IGNORECASE)
_SAFE_LABEL = re.compile(r"[^A-Za-z0-9._ -]")


@dataclass(frozen=True)
class Prompt:
    name: str
    version: int
    text: str

    @property
    def ref(self) -> str:
        return f"{self.name}.v{self.version}"

    def render(self, **values: str) -> str:
        """Fill ``{{key}}`` placeholders; a missing value is an error, not an empty string."""
        out = self.text
        for key, value in values.items():
            out = out.replace("{{" + key + "}}", value)
        left = re.findall(r"\{\{(\w+)\}\}", out)
        if left:
            raise CADError(
                ErrorCode.INTERNAL_ERROR,
                f"Prompt {self.ref} has unfilled placeholders: {left}",
            )
        return out


def load_prompt(name: str, version: int | None = None) -> Prompt:
    """Load a prompt file. Raises ``INTERNAL_ERROR`` when it does not exist."""
    found: dict[int, Path] = {}
    for path in PROMPT_DIR.glob(f"{name}.v*.md"):
        match = _NAME.match(path.name)
        if match and match["name"] == name:
            found[int(match["version"])] = path
    chosen = version if version is not None else max(found, default=None)
    if chosen is None or chosen not in found:
        raise CADError(
            ErrorCode.INTERNAL_ERROR, f"Prompt {name!r} version {version} not found."
        )
    return Prompt(name, chosen, found[chosen].read_text(encoding="utf-8"))


def wrap_untrusted(kind: str, label: str, text: str) -> str:
    """Wrap uploaded text so the model sees it as labelled data.

    Any tag in the text that looks like our delimiter is neutralised, so the
    content cannot close the block and pose as instructions.
    """
    safe_text = _UNTRUSTED_TAG.sub("[tag removed]", text)
    safe_label = _SAFE_LABEL.sub("", label)[:60]
    return f'<untrusted_data kind="{kind}" name="{safe_label}">\n{safe_text}\n</untrusted_data>'


def wrap_request(text: str) -> str:
    """Wrap the user's request in its own delimiter."""
    return (
        f"<user_request>\n{_UNTRUSTED_TAG.sub('[tag removed]', text)}\n</user_request>"
    )
