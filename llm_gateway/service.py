"""The LLM gateway service (F08).

``LLMGateway`` wraps one provider and adds, in this order:

1. privacy gate: a non-local provider is refused (``PERMISSION_DENIED``) unless
   the project policy allows external data transfer; the provider is not called;
2. bounded retries with exponential backoff, for transient errors only
   (``CADError.retryable``);
3. structured output: JSON schema in the request, Pydantic validation, exactly
   one repair attempt, then ``LLM_OUTPUT_INVALID``;
4. optional logging of redacted prompts and responses (off by default).

Both entry points return a C1 ``ResultEnvelope``; they do not raise.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from common.errors import CADError, ErrorCode
from common.logging import get_logger, redact
from common.results import Diagnostics, ResultEnvelope
from llm_gateway.models import (
    ChatResult,
    Message,
    PrivacyPolicy,
    RetryPolicy,
    StructuredResult,
    Usage,
)
from llm_gateway.providers.base import LLMProvider

M = TypeVar("M", bound=BaseModel)

_log = get_logger("llm_gateway")
_SECRET_TEXT_RE = re.compile(r"(sk-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9._\-]+)")
_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)
_MAX_ERRORS_IN_REPAIR = 5


def scrub_text(text: str) -> str:
    """Mask key-looking tokens in free text before it is logged."""
    return _SECRET_TEXT_RE.sub("[REDACTED]", text)


class LLMGateway:
    """Single entry point for model calls."""

    def __init__(
        self,
        provider: LLMProvider,
        *,
        policy: PrivacyPolicy | None = None,
        retry: RetryPolicy | None = None,
        sleep: Callable[[float], None] = time.sleep,
        timeout_seconds: float = 60.0,
    ) -> None:
        self._provider = provider
        self._policy = policy or PrivacyPolicy()
        self._retry = retry or RetryPolicy()
        self._sleep = sleep
        self._timeout = timeout_seconds

    @property
    def provider(self) -> LLMProvider:
        return self._provider

    @property
    def policy(self) -> PrivacyPolicy:
        return self._policy

    def rebind(self, provider: LLMProvider, policy: PrivacyPolicy) -> LLMGateway:
        """A gateway with the same retries and time limit for another provider and policy (F36: one per project)."""
        return LLMGateway(
            provider,
            policy=policy,
            retry=self._retry,
            sleep=self._sleep,
            timeout_seconds=self._timeout,
        )

    # ------------------------------------------------------------------ public
    def chat(
        self, messages: list[Message], *, temperature: float = 0.0
    ) -> ResultEnvelope[ChatResult]:
        """Free-text call."""
        started = time.monotonic()
        try:
            self._check_privacy()
            result = self._call(messages, None, temperature)
        except CADError as exc:
            return ResultEnvelope.from_error(exc, diagnostics=self._diag(started))
        return ResultEnvelope.ok_result(result, diagnostics=self._diag(started))

    def structured(
        self, messages: list[Message], schema: type[M], *, temperature: float = 0.0
    ) -> ResultEnvelope[StructuredResult]:
        """Call and validate the answer against ``schema``.

        ``data.value`` is an instance of ``schema``. One repair attempt is made
        when the first answer is not valid JSON or fails validation.
        """
        started = time.monotonic()
        try:
            self._check_privacy()
            json_schema = schema.model_json_schema()
            usage = Usage()
            try:
                first = self._call(messages, json_schema, temperature)
            except CADError as exc:
                if exc.details.get("reason") != "schema_not_met":
                    raise
                # F36: the provider threw the answer away, so there is no text to repair. The same question once more.
                usage = Usage(**exc.details["usage"], calls=1)
                again = self._call(messages, json_schema, temperature)
                value, problems = self._parse(again.text, schema)
                if value is None:
                    raise self._invalid(schema, problems) from exc
                return ResultEnvelope.ok_result(
                    StructuredResult(
                        value=value, usage=usage.add(again.usage), repaired=True
                    ),
                    diagnostics=self._diag(started),
                )
            usage = usage.add(first.usage)
            value, problems = self._parse(first.text, schema)
            if value is not None:
                return ResultEnvelope.ok_result(
                    StructuredResult(value=value, usage=usage),
                    diagnostics=self._diag(started),
                )
            repair = [
                *messages,
                Message(role="assistant", content=first.text),
                Message(
                    role="user",
                    content=(
                        "Your reply did not match the required JSON schema. Problems: "
                        + "; ".join(problems)
                        + ". Reply again with only the corrected JSON object."
                    ),
                ),
            ]
            second = self._call(repair, json_schema, temperature)
            usage = usage.add(second.usage)
            value, problems = self._parse(second.text, schema)
            if value is not None:
                return ResultEnvelope.ok_result(
                    StructuredResult(value=value, usage=usage, repaired=True),
                    diagnostics=self._diag(started),
                )
            raise self._invalid(schema, problems)
        except CADError as exc:
            return ResultEnvelope.from_error(exc, diagnostics=self._diag(started))

    # ----------------------------------------------------------------- helpers
    @staticmethod
    def _invalid(schema: type[BaseModel], problems: list[str]) -> CADError:
        return CADError(
            ErrorCode.LLM_OUTPUT_INVALID,
            "The model did not return a valid structured answer.",
            retryable=False,
            details={
                "schema": schema.__name__,
                "attempts": 2,
                "problems": problems,
            },
        )

    def _diag(self, started: float) -> Diagnostics:
        return Diagnostics(
            adapter_id=self._provider.info.provider_id,
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    def _check_privacy(self) -> None:
        info = self._provider.info
        if not info.is_local and not self._policy.allow_external_data_transfer:
            raise CADError(
                ErrorCode.PERMISSION_DENIED,
                "This project does not allow sending data to an external model provider.",
                retryable=False,
                details={
                    "provider": info.provider_id,
                    "reason": "external_transfer_not_allowed",
                },
            )

    def _call(
        self,
        messages: list[Message],
        json_schema: dict[str, Any] | None,
        temperature: float,
    ) -> ChatResult:
        """One logical call with bounded retries on transient errors only."""
        delay = self._retry.backoff_seconds
        for attempt in range(1, self._retry.max_attempts + 1):
            try:
                result = self._provider.chat(
                    messages,
                    json_schema=json_schema,
                    temperature=temperature,
                    timeout_seconds=self._timeout,
                )
            except CADError as exc:
                if not exc.retryable or attempt == self._retry.max_attempts:
                    _log.warning(
                        "llm call failed",
                        extra={
                            "fields": {
                                "provider": self._provider.info.provider_id,
                                "attempt": attempt,
                                "code": exc.code.value,
                            }
                        },
                    )
                    raise
                wait = max(delay, exc.details.get("retry_after_seconds", 0.0))
                self._sleep(min(wait, self._retry.max_backoff_seconds))
                delay *= 2
                continue
            self._log_exchange(messages, result, attempt)
            return result
        raise AssertionError("unreachable")  # pragma: no cover

    def _log_exchange(
        self, messages: list[Message], result: ChatResult, attempt: int
    ) -> None:
        info = self._provider.info
        extra: dict[str, Any] = {
            "provider": info.provider_id,
            "model": info.model_id,
            "attempt": attempt,
            "prompt_tokens": result.usage.prompt_tokens,
            "completion_tokens": result.usage.completion_tokens,
        }
        if self._policy.log_content:
            extra["prompt"] = redact(
                [
                    {
                        "role": m.role,
                        "content": scrub_text(m.content),
                        "images": len(m.images),
                    }
                    for m in messages
                ]
            )
            extra["response"] = scrub_text(result.text)
        _log.info("llm call", extra={"fields": extra})

    @staticmethod
    def _parse(text: str, schema: type[M]) -> tuple[M | None, list[str]]:
        """Return (instance, []) or (None, problems). Problems never echo input values."""
        body = text.strip()
        fenced = _FENCE_RE.match(body)
        if fenced:
            body = fenced.group(1)
        try:
            raw = json.loads(body)
        except ValueError:
            return None, ["the reply is not valid JSON"]
        try:
            return schema.model_validate(raw), []
        except ValidationError as exc:
            problems = [
                f"{'.'.join(str(p) for p in err['loc']) or '(root)'}: {err['msg']}"
                for err in exc.errors()[:_MAX_ERRORS_IN_REPAIR]
            ]
            return None, problems
