"""Child process: parse one PDF or DOCX from stdin, print ``{"blocks": [...], "notes": [...]}`` as JSON.

Run only as ``python -I worker.py pdf|docx``. Self-contained on purpose (stdlib plus the optional parser package), so it
needs nothing from the repo. Exit codes: 0 ok, 3 too much text, 4 no text, 5 package missing, 1 any parser failure.
"""

from __future__ import annotations

import io
import json
import re
import sys

MAX_CHARS = 2_000_000
MAX_PAGES = 500


def _limits() -> None:
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (2 << 30, 2 << 30))
        resource.setrlimit(resource.RLIMIT_CPU, (25, 25))
    except Exception:  # noqa: BLE001 - not available on Windows; the parent timeout still applies
        pass


def _paras(text: str) -> list[str]:
    return [
        p.strip() for p in re.split(r"\n\s*\n", text.replace("\r\n", "\n")) if p.strip()
    ]


def _pdf(data: bytes) -> list[dict]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        raise ValueError("encrypted")
    if len(reader.pages) > MAX_PAGES:
        sys.exit(3)
    blocks = []
    for number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        # extract_text separates lines with single newlines; treat a run of lines as one paragraph per blank gap
        for para in _paras(text) or ([text.strip()] if text.strip() else []):
            blocks.append({"text": para, "page": number, "heading_path": []})
    return blocks


def _docx(data: bytes) -> list[dict]:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = docx.Document(io.BytesIO(data))
    stack: list[tuple[int, str]] = []
    blocks: list[dict] = []

    def add(text: str) -> None:
        if text.strip():
            blocks.append(
                {
                    "text": text.strip(),
                    "page": None,
                    "heading_path": [t for _, t in stack],
                }
            )

    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, document)
            style = (para.style.name if para.style is not None else "") or ""
            match = re.match(r"Heading\s*(\d)", style)
            if match and para.text.strip():
                level = int(match.group(1))
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, para.text.strip()))
            else:
                add(para.text)
        elif tag == "tbl":
            table = Table(child, document)
            rows = [" | ".join(c.text.strip() for c in row.cells) for row in table.rows]
            add("\n".join(rows))
    return blocks


def main() -> int:
    _limits()
    kind = sys.argv[1] if len(sys.argv) > 1 else ""
    data = sys.stdin.buffer.read()
    try:
        blocks = (
            _pdf(data)
            if kind == "pdf"
            else _docx(data)
            if kind == "docx"
            else sys.exit(1)
        )
    except ImportError:
        return 5
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001 - every parser failure is the same answer for the parent
        return 1
    if sum(len(b["text"]) for b in blocks) > MAX_CHARS:
        return 3
    if not blocks:
        return 4
    sys.stdout.write(json.dumps({"blocks": blocks, "notes": []}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
