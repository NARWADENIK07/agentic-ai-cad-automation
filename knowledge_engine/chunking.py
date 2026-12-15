"""Chunking: sections are windows of about 800 characters, cut at paragraph or word boundaries, with a 100 character overlap.

Deterministic: the same document gives the same chunks and ids. ``chunk_id = sha256(document_sha256 + ordinal)[:16]``.
"""

from __future__ import annotations

import hashlib

from common.errors import CADError, ErrorCode
from knowledge_engine.models import KnowledgeChunk, LoadedBlock, LoadedDocument

TARGET = 800
MAXIMUM = 1200
OVERLAP = 100
MAX_CHUNKS = 500
_SEP = "\n\n"


def _merge_sections(
    blocks: list[LoadedBlock],
) -> list[tuple[int | None, list[str], str]]:
    """Join consecutive blocks that share a page and heading path."""
    out: list[tuple[int | None, list[str], list[str]]] = []
    for b in blocks:
        if out and out[-1][0] == b.page and out[-1][1] == b.heading_path:
            out[-1][2].append(b.text)
        else:
            out.append((b.page, list(b.heading_path), [b.text]))
    return [(p, h, _SEP.join(texts)) for p, h, texts in out]


def _cut(text: str, start: int) -> int:
    """End index of the window starting at ``start``: a paragraph break, else a space, else a hard cut at MAXIMUM."""
    limit = min(start + TARGET, len(text))
    if limit >= len(text):
        return len(text)
    floor = start + TARGET // 2
    para = text.rfind(_SEP, floor, limit)
    if para != -1:
        return para
    space = text.rfind(" ", floor, limit)
    if space == -1:
        space = max(text.rfind("\n", floor, limit), text.rfind("\t", floor, limit))
    if space != -1:
        return space
    forward = min(
        len(text), start + MAXIMUM
    )  # a very long word: look a little further, then cut
    for i in range(limit, forward):
        if text[i].isspace():
            return i
    return forward


def _next_start(text: str, end: int, start: int) -> int:
    """Start of the next window: back up by OVERLAP, then forward to a word boundary; always makes progress."""
    if end >= len(text):
        return len(text)
    nxt = max(end - OVERLAP, start + 1)
    while nxt < end and not text[nxt - 1].isspace():
        nxt += 1
    return end if nxt >= end else nxt


def chunk_document(
    document_id: str, document_sha256: str, loaded: LoadedDocument
) -> list[KnowledgeChunk]:
    """Cut a loaded document into chunks. More than ``MAX_CHUNKS`` is ``INVALID_PARAMETERS`` (``too_large``)."""
    chunks: list[KnowledgeChunk] = []
    offset = 0
    for page, heading, text in _merge_sections(loaded.blocks):
        start = 0
        while start < len(text):
            end = _cut(text, start)
            piece = text[start:end].strip()
            if piece:
                if len(chunks) >= MAX_CHUNKS:
                    raise CADError(
                        ErrorCode.INVALID_PARAMETERS,
                        f"The document has more than {MAX_CHUNKS} passages.",
                        details={"reason": "too_large", "max_chunks": MAX_CHUNKS},
                    )
                ordinal = len(chunks)
                lead = len(text[start:end]) - len(text[start:end].lstrip())
                chunks.append(
                    KnowledgeChunk(
                        chunk_id=hashlib.sha256(
                            f"{document_sha256}{ordinal}".encode()
                        ).hexdigest()[:16],
                        document_id=document_id,
                        ordinal=ordinal,
                        text=piece,
                        page=page,
                        heading_path=heading,
                        char_start=offset + start + lead,
                        char_end=offset + start + lead + len(piece),
                    )
                )
            start = _next_start(text, end, start) if end < len(text) else len(text)
        offset += len(text) + len(_SEP)
    return chunks
