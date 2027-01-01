"""The one spending record of all cloud runs of F39 (D-103: 15 US dollars together).

Before a call is sent, its highest possible cost is written to disk. After the answer the real cost replaces it. A call
without an answer keeps the full amount. So a timeout or a power cut can make the record too high, never too low.
Amounts are millionths of a US dollar.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent_core.eval.part_runner import RECORD, Refused, outside, write_whole
from common.errors import CADError, ErrorCode
from llm_gateway import ChatResult, LLMProvider, Message, ModelInfo, Price, Usage

__all__ = ["CADError", "ErrorCode", "LimitReached", "Metered", "Spending", "alone"]

LIMIT_MICROUSD = 15_000_000
SPENDING_FILE = "spending.jsonl"
LOCK_FILE = "spending.lock"
ROOM_TOKENS = 2_000  # for what the provider adds to a prompt by itself


class LimitReached(Exception):  # noqa: N818 - ends the run, not a fault
    """The next call could pass the limit. It was not sent."""


class _Line(BaseModel):
    """ "reserved": before the call, the highest cost. "settled": after the answer, the real cost."""

    model_config = ConfigDict(extra="forbid")

    id: str
    state: Literal["reserved", "settled"]
    microusd: int = Field(ge=0)
    at: str = ""
    model: str = ""
    folder: str = ""
    run: int = 0


class Entry(BaseModel):
    """One call. ``served``: the model that answered, as the provider names it."""

    model: str
    folder: str
    run: int
    microusd: int
    settled: bool = False
    served: str = ""


class Spending:
    """Reads and writes the record. A record that is lost or damaged stops everything."""

    def __init__(self, root: Path, limit_microusd: int = LIMIT_MICROUSD) -> None:
        self._path = outside(root) / SPENDING_FILE
        self.limit = limit_microusd
        if not self._path.exists():
            if any(root.glob(f"*/{RECORD}")):
                raise Refused("The spending record is missing, but there are cloud runs.")  # fmt: skip
            root.mkdir(parents=True, exist_ok=True)
            write_whole(self._path, "")

    def _lines(self) -> list[_Line]:
        """A last line that a power cut left unfinished does not count: either nothing was sent, or the full amount stays."""
        try:
            rows = self._path.read_text(encoding="utf-8").split("\n")[:-1]
            return [_Line.model_validate_json(r) for r in rows]
        except (OSError, UnicodeError, ValidationError):
            raise Refused("The spending record is damaged. Nothing is sent.") from None

    def _calls(self) -> dict[str, Entry]:
        out: dict[str, Entry] = {}
        for x in self._lines():
            if x.state == "reserved" and x.id not in out:
                out[x.id] = Entry(model=x.model, folder=x.folder, run=x.run, microusd=x.microusd)  # fmt: skip
            elif x.state == "settled" and x.id in out and not out[x.id].settled:
                out[x.id] = out[x.id].model_copy(update={"microusd": x.microusd, "settled": True, "served": x.model})  # fmt: skip
            else:
                raise Refused("The spending record is damaged. Nothing is sent.")
        return out

    def entries(self) -> list[Entry]:
        return list(self._calls().values())

    def total(self) -> int:
        """Real costs, and the full amounts of calls without an answer."""
        return sum(e.microusd for e in self.entries())

    def _append(self, line: _Line) -> None:
        data = self._path.read_bytes()
        if data and not data.endswith(b"\n"):
            write_whole(self._path, data[: data.rfind(b"\n") + 1].decode("utf-8"))
        with self._path.open("a", encoding="utf-8") as file:
            file.write(line.model_dump_json() + "\n")
            file.flush()
            os.fsync(file.fileno())

    def reserve(self, highest: int, model: str, folder: str, run: int) -> str:
        """Write the highest cost down, or raise ``LimitReached``. Only after this may the call be sent."""
        if self.total() + highest > self.limit:
            raise LimitReached
        line = _Line(id=uuid.uuid4().hex, state="reserved", microusd=highest, at=datetime.now().astimezone().isoformat(timespec="seconds"), model=model, folder=folder, run=run)  # fmt: skip
        self._append(line)
        return line.id

    def settle(self, id_: str, real: int, served: str) -> None:
        self._append(_Line(id=id_, state="settled", microusd=real, model=served))


class Metered:
    """Passes calls to ``inner`` only when their highest possible cost still fits under the limit."""

    def __init__(self, inner: LLMProvider, price: Price, max_output_tokens: int, spending: Spending, folder: str) -> None:  # fmt: skip
        self._inner, self._price, self._output = inner, price, max_output_tokens
        self._spending, self._folder = spending, folder
        self.run = 0

    @property
    def info(self) -> ModelInfo:
        return self._inner.info

    def _highest(self, messages: list[Message], schema: dict[str, Any] | None) -> Usage:
        """A token is at least one byte. The output limit holds the thinking too."""
        sent = [m.content for m in messages] + ([json.dumps(schema)] if schema else [])
        tokens = sum(len(text.encode()) for text in sent) + ROOM_TOKENS
        if tokens > self.info.context_size or any(m.images for m in messages):
            raise Refused("The prompt is too long for the price that is recorded, or holds a picture.")  # fmt: skip
        return Usage(prompt_tokens=tokens, completion_tokens=self._output)

    def chat(self, messages: list[Message], *, json_schema: dict[str, Any] | None = None, temperature: float = 0.0,
             timeout_seconds: float = 60.0) -> ChatResult:  # fmt: skip
        highest = self._price.cost_microusd(self._highest(messages, json_schema))
        id_ = self._spending.reserve(highest, self.info.model_id, self._folder, self.run)  # fmt: skip
        result = self._inner.chat(
            messages, json_schema=json_schema, temperature=temperature, timeout_seconds=timeout_seconds
        )  # fmt: skip
        if result.usage.prompt_tokens and result.usage.completion_tokens:
            self._spending.settle(id_, self._price.cost_microusd(result.usage), result.model_id)  # fmt: skip
        return result


@contextmanager
def alone(root: Path) -> Iterator[None]:
    """One cloud run at a time. The system frees the lock when the program ends, also after a crash."""
    outside(root).mkdir(parents=True, exist_ok=True)
    with (root / LOCK_FILE).open("a+") as file:
        try:
            if os.name == "nt":
                import msvcrt

                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]
            else:
                import fcntl

                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Refused("Another cloud run is going on.") from None
        yield
