"""The draft of a model with one correction in all (F39, B8): the repair of the gateway or a second draft, never both."""

from __future__ import annotations

from typing import Any

from agent_core.drafting.ask_model import ask_again, ask_for_draft
from agent_core.drafting.check import check_draft
from agent_core.drafting.format import PartDraft
from common.errors import CADError, ErrorCode
from common.results import ResultEnvelope
from llm_gateway import ChatResult, LLMGateway, LLMProvider, Message, ModelInfo
from llm_gateway.models import Usage


class _OneAnswer:
    """Lets one answer through. A try that got no answer may be repeated by the gateway as usual."""

    def __init__(self, inner: LLMProvider) -> None:
        self._inner, self._done = inner, False
        self.usage = Usage()

    @property
    def info(self) -> ModelInfo:
        return self._inner.info

    def chat(self, messages: list[Message], **kwargs: Any) -> ChatResult:
        if self._done:
            raise CADError(ErrorCode.LLM_OUTPUT_INVALID, "The model did not return a valid draft.", retryable=False)  # fmt: skip
        result = self._inner.chat(messages, **kwargs)
        self._done = True
        self.usage = result.usage.model_copy(update={"calls": 1})
        return result


def draft_part(
    gateway: LLMGateway, request: str
) -> tuple[ResultEnvelope[PartDraft], Usage]:
    """The draft for ``request``. Only the request text is sent. The draft can still have problems: see ``check_draft``."""
    first = ask_for_draft(gateway, request)
    if not first.ok or first.data is None:
        assert first.error is not None
        return ResultEnvelope(ok=False, error=first.error), Usage()
    draft: PartDraft = first.data.value
    usage = first.data.usage
    problems = check_draft(draft, request).problems
    if not problems or first.data.repaired:
        return ResultEnvelope.ok_result(draft), usage
    once = _OneAnswer(gateway.provider)
    second = ask_again(
        gateway.rebind(once, gateway.policy), request, draft.model_dump_json(), problems
    )
    if not second.ok or second.data is None:
        assert second.error is not None
        return ResultEnvelope(ok=False, error=second.error), usage.add(once.usage)
    return ResultEnvelope.ok_result(second.data.value), usage.add(second.data.usage)
