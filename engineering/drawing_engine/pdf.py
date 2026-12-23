"""Minimal vector PDF writer and reader for a ``DrawingModel`` (F24, ADR D-035).

One page, lines and text only, the standard Helvetica font (no embedding, no compression), so the
file is small, deterministic and its text can be searched. The reader is only strong enough to
re-check what this writer made: header, ``%%EOF``, the ``startxref`` offset, the page count and the
dimension texts. It is not a general PDF parser.
"""

from __future__ import annotations

import re
from typing import Any

from engineering.drawing_engine.models import DrawingModel
from engineering.drawing_engine.primitives import Primitives, build_primitives

PT_PER_MM = 72.0 / 25.4
_AVG_CHAR_EM = 0.52  # Helvetica average advance, for anchoring only


def _f(v: float) -> str:
    return f"{v:.3f}".rstrip("0").rstrip(".") or "0"


def pdf_text(text: str) -> str:
    """Escape ``text`` for a PDF literal string in WinAnsi (``Ø`` is byte 0xD8, written as ``\\330``)."""
    out: list[str] = []
    for ch in text:
        if ch in "()\\":
            out.append("\\" + ch)
        elif 32 <= ord(ch) < 127:
            out.append(ch)
        else:
            try:
                out.append(f"\\{ch.encode('cp1252')[0]:03o}")
            except UnicodeEncodeError:
                out.append("?")
    return "".join(out)


def _content(prim: Primitives) -> bytes:
    ops: list[str] = ["0 G", "0 g", "1 J", "1 j"]
    for ln in prim.lines:
        pts = ln.points
        if len(pts) < 2:
            continue
        ops.append(f"{_f(ln.width_mm * PT_PER_MM)} w")
        if ln.dash:
            ops.append("[" + " ".join(_f(d * PT_PER_MM) for d in ln.dash) + "] 0 d")
        ops.append(f"{_f(pts[0][0] * PT_PER_MM)} {_f(pts[0][1] * PT_PER_MM)} m")
        ops.extend(f"{_f(x * PT_PER_MM)} {_f(y * PT_PER_MM)} l" for x, y in pts[1:])
        ops.append("S")
        if ln.dash:
            ops.append("[] 0 d")
    for t in prim.texts:
        size = t.size_mm * PT_PER_MM
        width = len(t.text) * size * _AVG_CHAR_EM
        shift = {"start": 0.0, "middle": width / 2, "end": width}[t.anchor]
        ops.append(
            f"BT /F1 {_f(size)} Tf {_f(t.x * PT_PER_MM - shift)} {_f(t.y * PT_PER_MM)} Td ({pdf_text(t.text)}) Tj ET"
        )
    return ("\n".join(ops) + "\n").encode("ascii")


def render_pdf(model: DrawingModel) -> bytes:
    """The sheet as a one-page PDF (page size equals the sheet size)."""
    prim = build_primitives(model)
    content = _content(prim)
    w, h = prim.width_mm * PT_PER_MM, prim.height_mm * PT_PER_MM
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_f(w)} {_f(h)}] /Contents 5 0 R "
        "/Resources << /Font << /F1 4 0 R >> >> >>".encode("ascii"),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length "
        + str(len(content)).encode()
        + b" >>\nstream\n"
        + content
        + b"endstream",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode() + b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    title = pdf_text(model.title).encode("ascii")
    out += (
        b"trailer\n<< /Size "
        + str(len(objects) + 1).encode()
        + b" /Root 1 0 R /Info << /Title ("
        + title
        + b") >> >>\n"
    )
    out += f"startxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def read_pdf(data: bytes) -> dict[str, Any]:
    """Re-read a PDF written by ``render_pdf``: facts only, no trust in the writer.

    Returns ``size_bytes``, ``header_ok``, ``eof_ok``, ``xref_ok`` (``startxref`` points at ``xref``),
    ``pages`` (count of ``/Type /Page`` objects) and ``text`` (the literal strings of the content
    stream, escapes kept as written).
    """
    tail = data[-64:]
    m = re.search(rb"startxref\s+(\d+)\s+%%EOF\s*$", tail)
    xref_ok = bool(m) and data[int(m.group(1)) : int(m.group(1)) + 4] == b"xref"
    pages = len(re.findall(rb"/Type\s*/Page(?![A-Za-z])", data))
    strings = [
        s.decode("latin-1") for s in re.findall(rb"\(((?:[^()\\]|\\.)*)\)\s*Tj", data)
    ]
    return {
        "size_bytes": len(data),
        "header_ok": data.startswith(b"%PDF-"),
        "eof_ok": data.rstrip().endswith(b"%%EOF"),
        "xref_ok": xref_ok,
        "pages": pages,
        "text": strings,
    }
