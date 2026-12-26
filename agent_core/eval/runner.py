"""Run the agent on the cases and record every call to the model (F36)."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from agent_core.eval.metrics import Call, Outcome
from agent_core.eval.suites import Case, Value
from agent_core.graph import AgentDeps, AgentResult, build_graph, start_request
from agent_core.graph.nodes.classify import IntentClassification
from agent_core.requirements import ExtractionResult
from common.errors import CADError
from llm_gateway import (
    ChatResult,
    LLMGateway,
    LLMProvider,
    Message,
    ModelInfo,
    Price,
    PrivacyPolicy,
    RetryPolicy,
    Usage,
)

_SCHEMAS = {s.__name__: s for s in (IntentClassification, ExtractionResult)}
_IDS = {
    "user_id": "usr_eval",
    "project_id": "proj_eval",
    "conversation_id": "conv_eval",
}


class CostLimitReached(Exception):  # noqa: N818 - ends the run, not a fault
    """The next call could cost more than what is left."""


class RecordingProvider:
    """Passes calls on to ``inner``, records them, and stops before a call could exceed ``max_cost_microusd``."""

    def __init__(
        self,
        inner: LLMProvider,
        *,
        price: Price | None = None,
        max_cost_microusd: int | None = None,
        max_output_tokens: int = 0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._inner = inner
        self._price = price
        self._limit = max_cost_microusd
        self._max_output_tokens = max_output_tokens
        self._clock = clock
        self.calls: list[Call] = []
        self.spent_microusd = 0
        self.served_models: set[str] = set()

    @property
    def info(self) -> ModelInfo:
        return self._inner.info

    def _worst_case(self, messages: list[Message], schema: Any) -> int:
        """More than the next call can cost: two characters per token, and the whole output limit."""
        assert self._price is not None
        size = sum(len(m.content) for m in messages) + len(json.dumps(schema or {}))
        return self._price.cost_microusd(
            Usage(
                prompt_tokens=size // 2 + 1000,
                completion_tokens=self._max_output_tokens,
            )
        )

    def chat(
        self,
        messages: list[Message],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        timeout_seconds: float = 60.0,
    ) -> ChatResult:
        if self._price is not None and self._limit is not None:
            worst = self._worst_case(messages, json_schema)
            if self.spent_microusd + worst > self._limit:
                raise CostLimitReached()
        step = (json_schema or {}).get("title", "chat")
        started = self._clock()
        try:
            result = self._inner.chat(
                messages,
                json_schema=json_schema,
                temperature=temperature,
                timeout_seconds=timeout_seconds,
            )
        except CADError as exc:
            usage = Usage(**exc.details.get("usage", {}))
            reason = str(exc.details.get("reason", exc.code.value))
            self._record(step, started, usage, error=reason)
            raise
        answer = None
        if step in _SCHEMAS:
            parsed, _ = LLMGateway._parse(result.text, _SCHEMAS[step])
            answer = parsed.model_dump(mode="json") if parsed is not None else None
        self.served_models.add(result.model_id)
        self._record(step, started, result.usage, text=result.text, answer=answer)
        return result

    def _record(self, step: str, started: float, usage: Usage, **found: Any) -> None:
        cost = self._price.cost_microusd(usage) if self._price else 0
        self.spent_microusd += cost
        self.calls.append(
            Call(
                step=step,
                latency_ms=int((self._clock() - started) * 1000),
                prompt_tokens=usage.prompt_tokens,
                completion_tokens=usage.completion_tokens,
                cost_microusd=cost,
                **found,
            )
        )


def _held(result: AgentResult) -> dict[str, Value]:
    """What the agent accepted and does not ask about."""
    asked = {m["field"] for m in result.missing_information}
    out = {}
    for field, req in result.requirements.items():
        value, unit = req["value"], req.get("unit")
        if field in asked:
            continue
        if isinstance(value, list):
            out[field] = Value(points=tuple((x, y) for x, y in value), unit=unit)
        elif isinstance(value, str):
            out[field] = Value(text=value)
        else:
            out[field] = Value(number=float(value), unit=unit)
    return out


def run_cases(
    cases: list[Case],
    provider: RecordingProvider,
    *,
    runs: int = 1,
    allow_external: bool = False,
    retry: RetryPolicy | None = None,
    timeout_seconds: float = 60.0,
    on_case: Callable[[Outcome], None] | None = None,
) -> tuple[list[Outcome], bool]:
    """``(outcomes, complete)``. ``complete`` is false when the cost limit ended the measurement; that case is left out."""
    gateway = LLMGateway(
        provider,
        policy=PrivacyPolicy(allow_external_data_transfer=allow_external),
        retry=retry,
        timeout_seconds=timeout_seconds,
    )
    graph = build_graph(AgentDeps(gateway=gateway))
    outcomes: list[Outcome] = []
    for run in range(1, runs + 1):
        for case in cases:
            first_call = len(provider.calls)
            try:
                result = start_request(
                    graph,
                    user_request=case.request,
                    attachments=[dict(a) for a in case.attachments],
                    **_IDS,
                )
                outcome = Outcome(
                    case_id=case.id,
                    run=run,
                    status=result.status,
                    intent=result.intent,
                    asked=[m["field"] for m in result.missing_information],
                    held=_held(result),
                    error_code=(result.error or {}).get("code"),
                    prompts=result.audit_context.get("prompts", []),
                )
            except CostLimitReached:
                return outcomes, False
            except Exception as exc:  # noqa: BLE001 - a crash of the agent is a result, and the other cases go on
                outcome = Outcome(
                    case_id=case.id,
                    run=run,
                    status="exception",
                    exception=type(exc).__name__,
                )
            outcome.calls = provider.calls[first_call:]
            outcomes.append(outcome)
            if on_case is not None:
                on_case(outcome)
    return outcomes, True
