"""Plain text and Markdown. Markdown is read as text with headings; nothing is rendered or fetched."""

from __future__ import annotations

import re

from knowledge_engine.models import LoadedBlock, LoadedDocument

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


def _paragraphs(text: str) -> list[str]:
    return [
        p.strip()
        for p in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n"))
        if p.strip()
    ]


def load_text(text: str) -> LoadedDocument:
    return LoadedDocument(blocks=[LoadedBlock(text=p) for p in _paragraphs(text)])


def load_markdown(text: str) -> LoadedDocument:
    """Heading lines build ``heading_path``; fenced code is kept as ordinary text and never interpreted."""
    stack: list[tuple[int, str]] = []
    blocks: list[LoadedBlock] = []
    buffer: list[str] = []
    fenced = False

    def flush() -> None:
        body = "\n".join(buffer).strip()
        buffer.clear()
        for para in _paragraphs(body):
            blocks.append(LoadedBlock(text=para, heading_path=[t for _, t in stack]))

    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            buffer.append(line)
            continue
        m = None if fenced else _HEADING.match(line)
        if m:
            flush()
            level = len(m.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, m.group(2)))
        else:
            buffer.append(line)
    flush()
    return LoadedDocument(blocks=blocks)
