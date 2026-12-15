"""Bounded recovery (F10). Code decides; no model is asked.

* Only classified transient failures are retried (timeout, session unavailable,
  rate limit, or an error the adapter itself marked ``retryable``).
* A failure caused by the request's own values (invalid or missing parameters,
  a rejected operation) is never retried: it needs user input.
* Everything else (geometry validation, missing CAD, unsupported capability, ...)
  is permanent. The run stops and says why.
* Retries are bounded per step and in total. Every decision is audited by the caller.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from common.errors import ErrorCode

FailureClass = Literal["transient", "needs_user_input", "permanent"]

TRANSIENT = frozenset(
    {
        ErrorCode.EXECUTION_TIMEOUT.value,
        ErrorCode.SESSION_UNAVAILABLE.value,
        ErrorCode.RATE_LIMITED.value,
    }
)
NEEDS_USER_INPUT = frozenset(
    {
        ErrorCode.INVALID_PARAMETERS.value,
        ErrorCode.MISSING_REQUIRED_PARAMETER.value,
        ErrorCode.INVALID_OPERATION.value,
        ErrorCode.CLARIFICATION_REQUIRED.value,
        ErrorCode.CAD_IR_INVALID.value,
    }
)


@dataclass(frozen=True)
class RecoveryPolicy:
    max_retries_per_step: int = 2
    max_total_retries: int = 3


@dataclass(frozen=True)
class RecoveryDecision:
    retry: bool
    failure_class: FailureClass
    reason: str


def classify_failure(error: dict[str, Any] | None) -> FailureClass:
    code = (error or {}).get("code", "")
    if code in NEEDS_USER_INPUT:
        return "needs_user_input"  # checked first: a mislabeled retryable flag must not retry bad values
    if code in TRANSIENT or (error or {}).get("retryable") is True:
        return "transient"
    return "permanent"


def decide_recovery(
    error: dict[str, Any] | None,
    *,
    step_attempts: int,
    total_retries: int,
    policy: RecoveryPolicy | None = None,
) -> RecoveryDecision:
    """``step_attempts`` counts attempts already made on the failed step (the first run is 1)."""
    policy = policy or RecoveryPolicy()
    kind = classify_failure(error)
    if kind == "needs_user_input":
        return RecoveryDecision(
            False,
            kind,
            "The values need to be corrected by the user; nothing is retried.",
        )
    if kind == "permanent":
        return RecoveryDecision(
            False, kind, "The failure is not transient; nothing is retried."
        )
    if step_attempts > policy.max_retries_per_step:
        return RecoveryDecision(
            False,
            kind,
            f"The step failed {step_attempts} times; the retry limit is reached.",
        )
    if total_retries >= policy.max_total_retries:
        return RecoveryDecision(
            False, kind, "The total retry limit for this run is reached."
        )
    return RecoveryDecision(
        True, kind, "Transient failure; retrying the same step on the same input."
    )
