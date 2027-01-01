"""Which model may answer for a project, what it may cost, and what it did cost (F36, D-079).

``gateway_for`` is the only way the server gets a gateway for project work:

* two gates: ``allow_external_data_transfer`` of the server file and ``allow_external`` of the project, which must also
  name the model. Without a name only local models answer, also when the default of the server is a cloud model;
* every call is written to ``llm_calls``. For a cloud model the most that the call can cost is reserved before it
  is sent, so jobs that run at the same time cannot spend the same money. The day is the UTC day.
"""

from __future__ import annotations

import os
import time
from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Integer, case, func, select, update
from sqlalchemy.orm import Session

from backend.app.auth.permissions import Action
from backend.app.core.runtime import ApiRuntime
from backend.app.database.base import utc_now
from backend.app.database.models import LLMCall, ProjectSettings
from backend.app.repositories.audit_sink import DbAuditSink
from backend.app.repositories.base import Scope
from backend.app.services.projects import ProjectService
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id
from llm_gateway import (
    ChatResult,
    LLMGateway,
    LLMProvider,
    Message,
    ModelInfo,
    Price,
    PrivacyPolicy,
    Usage,
    worst_case_usage,
)
from llm_gateway.config import ProviderEntry, ProvidersConfig

MICRO = 1_000_000
MAX_PERIOD_DAYS = 366
_NOT_SENT = frozenset({"ConnectError", "ConnectTimeout"})


class ModelPolicy(BaseModel):
    """The choice of a project. ``provider`` is an entry of the server file; ``None`` is the server's default."""

    model_config = ConfigDict(extra="forbid")

    allow_external: bool = False
    provider: str | None = Field(default=None, max_length=64)
    max_output_tokens: int | None = Field(default=None, ge=1, le=1_000_000)
    daily_budget_usd: float | None = Field(
        default=None, gt=0, le=100_000, allow_inf_nan=False
    )


def _row(session: Session, project_id: str) -> ProjectSettings | None:
    return session.get(ProjectSettings, project_id)


def load_policy(session: Session, project_id: str) -> ModelPolicy:
    row = _row(session, project_id)
    return ModelPolicy.model_validate(row.llm_policy) if row else ModelPolicy()


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


def _spent_today(session: Session, project_id: str) -> int:
    """Millionths of a dollar since 00:00 UTC, running calls with their reserved amount."""
    total = session.scalar(
        select(func.sum(LLMCall.cost_microusd)).where(
            LLMCall.project_id == project_id, LLMCall.created_at >= _today()
        )
    )
    return int(total or 0)


class MeteredProvider:
    """Writes each call of ``inner`` to the ledger and refuses one that the budget does not cover."""

    def __init__(
        self,
        inner: LLMProvider,
        runtime: ApiRuntime,
        scope: Scope,
        *,
        request_id: str | None,
        entry: ProviderEntry | None,
        budget_usd: float | None,
    ) -> None:
        self._inner, self._runtime, self._scope = inner, runtime, scope
        self._request_id = request_id
        self._price: Price | None = entry.price if entry else None
        self._output_limit = (entry.max_output_tokens if entry else None) or 0
        self._budget = None if budget_usd is None else int(budget_usd * MICRO)

    @property
    def info(self) -> ModelInfo:
        return self._inner.info

    def _reserve(self, messages: list[Message], schema: dict[str, Any] | None) -> str:
        info, most = self.info, 0
        if not info.is_local:
            if self._price is None or self._budget is None or not self._output_limit:
                raise CADError(
                    ErrorCode.INVALID_PARAMETERS,
                    "A cloud model needs a price, an output limit and a daily budget.",
                )
            most = self._price.cost_microusd(
                worst_case_usage(messages, schema, self._output_limit)
            )
        call_id = new_id(IdPrefix.LLM_CALL)
        with self._runtime.session_factory.begin() as session:
            if not info.is_local:
                # A write first: it locks the row (PostgreSQL) or the file (SQLite) until this transaction ends, so
                # the sum below includes every reservation made before.
                session.execute(
                    update(ProjectSettings)
                    .where(ProjectSettings.project_id == self._scope.project_id)
                    .values(updated_at=ProjectSettings.updated_at)
                )
                if _spent_today(session, self._scope.project_id) + most > self._budget:  # type: ignore[operator]
                    raise CADError(
                        ErrorCode.RATE_LIMITED,
                        "The daily model budget of this project does not cover another call. It starts again at "
                        "00:00 UTC. An admin can raise it or choose a local model under Settings, Model.",
                        retryable=False,
                        details={"reason": "budget_exceeded"},
                    )
            session.add(
                LLMCall(
                    id=call_id,
                    project_id=self._scope.project_id,
                    request_id=self._request_id,
                    provider=info.provider_id,
                    model=info.model_id,
                    is_local=info.is_local,
                    step=str((schema or {}).get("title", "chat"))[:64],
                    cost_microusd=most,
                    outcome="reserved",
                )
            )
        return call_id

    def _close(
        self,
        call_id: str,
        started: float,
        outcome: str,
        usage: Usage | None,
        **more: Any,
    ) -> None:
        """Replace the reservation. ``usage=None``: nobody knows what was billed, so the reserved amount stays."""
        values: dict[str, Any] = {
            "outcome": outcome[:32],
            "latency_ms": int((time.monotonic() - started) * 1000),
            **more,
        }
        if usage is not None:
            values |= {
                "input_tokens": usage.prompt_tokens,
                "output_tokens": usage.completion_tokens,
                "cost_microusd": self._price.cost_microusd(usage)
                if self._price and not self.info.is_local
                else 0,
            }
        with self._runtime.session_factory.begin() as session:
            session.execute(
                update(LLMCall).where(LLMCall.id == call_id).values(**values)
            )

    def chat(
        self,
        messages: list[Message],
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        timeout_seconds: float = 60.0,
    ) -> ChatResult:
        call_id = self._reserve(messages, json_schema)
        started = time.monotonic()
        try:
            result = self._inner.chat(
                messages,
                json_schema=json_schema,
                temperature=temperature,
                timeout_seconds=timeout_seconds,
            )
        except CADError as exc:
            reason = str(exc.details.get("reason", exc.code.value))
            usage: Usage | None = Usage(**exc.details.get("usage", {}))
            transport = (
                exc.retryable and "status" not in exc.details and reason[:1].isupper()
            )
            if (transport or reason == "ReadTimeout") and reason not in _NOT_SENT:
                usage = None
            self._close(call_id, started, reason, usage)
            raise
        except BaseException:
            self._close(call_id, started, "crashed", None)
            raise
        self._close(call_id, started, "ok", result.usage, model=result.model_id[:128])
        return result


def _provider_and_entry(
    runtime: ApiRuntime, policy: ModelPolicy, config: ProvidersConfig, name: str
) -> tuple[LLMProvider, ProviderEntry]:
    entry = config.providers.get(name)
    if entry is None:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The model chosen for this project is no longer offered by the server. An admin can choose another one "
            "under Settings, Model.",
            details={"provider": name},
        )
    limits = [v for v in (entry.max_output_tokens, policy.max_output_tokens) if v]
    if entry.kind != "ollama" and limits:
        entry = entry.model_copy(update={"max_output_tokens": min(limits)})
        config = config.model_copy(
            update={"providers": {**config.providers, name: entry}}
        )
    return runtime.provider_factory(name, config), entry


def gateway_for(
    runtime: ApiRuntime, scope: Scope, *, request_id: str | None = None
) -> LLMGateway:
    """The gateway for work in ``scope``: the project's model, both gates, the budget and the ledger."""
    base = runtime.gateway_factory()
    with runtime.session_factory() as session:
        policy = load_policy(session, scope.project_id)
    provider, entry = base.provider, None
    if policy.provider is not None:
        provider, entry = _provider_and_entry(
            runtime, policy, runtime.providers_config(), policy.provider
        )
    server = base.policy
    return base.rebind(
        MeteredProvider(
            provider,
            runtime,
            scope,
            request_id=request_id,
            entry=entry,
            budget_usd=policy.daily_budget_usd,
        ),
        PrivacyPolicy(
            # A cloud model is chosen by name: the default of the server can change later without anyone here knowing.
            allow_external_data_transfer=server.allow_external_data_transfer
            and policy.allow_external
            and policy.provider is not None,
            log_content=server.log_content,
        ),
    )


def whole_parts_released(runtime: ApiRuntime, scope: Scope) -> bool:
    """May the chat of this project build new shapes? Only with a released model that the project chose by name (F39, D-103).

    The server's default does not count: it can change later without anyone here knowing.
    """
    with runtime.session_factory() as session:
        name = load_policy(session, scope.project_id).provider
    if name is None:
        return False
    entry = runtime.providers_config().providers.get(name)
    return entry is not None and entry.whole_parts


def request_model(session: Session, scope: Scope, request_id: str) -> dict[str, Any] | None:  # fmt: skip
    """The model that answered for a request, with calls and cost; ``None`` when none was called."""
    rows = session.scalars(
        select(LLMCall)
        .where(LLMCall.project_id == scope.project_id, LLMCall.request_id == request_id)
        .order_by(LLMCall.created_at, LLMCall.id)
    ).all()
    if not rows:
        return None
    return {
        "id": rows[-1].model,
        "provider": rows[-1].provider,
        "is_local": rows[-1].is_local,
        "calls": len(rows),
        "cost_usd": sum(r.cost_microusd for r in rows) / MICRO,
    }


def _described(info: ModelInfo) -> dict[str, Any]:
    return {
        "provider": info.provider_id,
        "model": info.model_id,
        "is_local": info.is_local,
    }


def effective_model(runtime: ApiRuntime, policy: ModelPolicy) -> dict[str, Any] | None:
    """The model that ``policy`` leads to; ``None`` when the server no longer offers it."""
    if policy.provider is None:
        return _described(runtime.gateway_factory().provider.info)
    config = runtime.providers_config()
    if policy.provider not in config.providers:
        return None
    return _described(runtime.provider_factory(policy.provider, config).info)


def project_model(runtime: ApiRuntime, project_id: str) -> dict[str, Any] | None:
    """Model id and local or cloud, for every member: the chat has to say where the text goes. ``None`` if unknown."""
    with runtime.session_factory() as session:
        policy = load_policy(session, project_id)
    try:
        found = effective_model(runtime, policy)
    except CADError:  # the server file is broken: that must not hide the project
        return None
    return found and {"id": found["model"], "is_local": found["is_local"]}


def _invalid(message: str, **details: Any) -> CADError:
    return CADError(ErrorCode.INVALID_PARAMETERS, message, details=details)


class ModelSettingsService:
    """Read and change the policy; read the usage."""

    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor)

    # ---- the policy --------------------------------------------------------------------
    def _choices(self, config: ProvidersConfig) -> list[dict[str, Any]]:
        out = []
        for name, entry in config.providers.items():
            local = self.runtime.provider_factory(name, config).info.is_local
            key = entry.api_key_env
            priced = entry.price is not None and entry.max_output_tokens is not None
            out.append(
                {
                    "name": name,
                    "model": entry.model,
                    "is_local": local,
                    "configured": local or bool(key and os.environ.get(key)),
                    "selectable": local or priced,
                    "max_output_tokens": entry.max_output_tokens,
                    "price": entry.price.model_dump(mode="json")
                    if entry.price
                    else None,
                }
            )
        return out

    def get(self, project_id: str) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.SETTINGS_READ)
        return self._view(scope)

    def _view(self, scope: Scope) -> dict[str, Any]:
        with self.runtime.session_factory() as session:
            row = _row(session, scope.project_id)
            policy = load_policy(session, scope.project_id)
            spent = _spent_today(session, scope.project_id)
        config, base = self.runtime.providers_config(), self.runtime.gateway_factory()
        choices = self._choices(config)
        return {
            "policy": policy.model_dump(),
            "effective": effective_model(self.runtime, policy),
            "server_default": _described(base.provider.info),
            "external_allowed_by_server": base.policy.allow_external_data_transfer,
            "choices": choices,
            "spent_today_usd": spent / MICRO,
            "updated_by": row.updated_by if row else None,
            "updated_at": row.updated_at if row else None,
        }

    def _check(self, policy: ModelPolicy) -> None:
        config, base = self.runtime.providers_config(), self.runtime.gateway_factory()
        choice = None
        if policy.provider is not None:
            choice = next(
                (c for c in self._choices(config) if c["name"] == policy.provider), None
            )
            if choice is None:
                raise _invalid(
                    f"'{policy.provider}' is not a model that this server offers.",
                    field="provider",
                )
        if policy.allow_external and not base.policy.allow_external_data_transfer:
            raise _invalid(
                "This server does not allow cloud models. The person who runs the server can change that in "
                "configs/model_providers.yaml.",
                field="allow_external",
            )
        if policy.allow_external and policy.provider is None:
            raise _invalid(
                "A cloud model must be chosen by name. The server's default can change later.",
                field="provider",
            )
        if policy.allow_external and policy.daily_budget_usd is None:
            raise _invalid(
                "A cloud model needs a daily budget.", field="daily_budget_usd"
            )
        if choice is None or choice["is_local"]:
            return
        if not policy.allow_external:
            raise _invalid(
                "A cloud model needs your permission to send the request text to the provider.",
                field="allow_external",
            )
        if not choice["selectable"]:
            raise _invalid(
                "This model has no price or no output limit in the server file, so its cost cannot be limited.",
                field="provider",
            )

    def update(self, project_id: str, policy: ModelPolicy) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.SETTINGS_WRITE)
        self._check(policy)
        with self.runtime.session_factory.begin() as session:
            before = load_policy(session, project_id)
            session.merge(
                ProjectSettings(
                    project_id=project_id,
                    llm_policy=policy.model_dump(),
                    updated_by=self.actor,
                    updated_at=utc_now(),
                )
            )
        if before != policy:
            DbAuditSink(self.runtime.session_factory, scope).record(
                "",
                "model_policy_changed",
                self.actor,
                {"before": _audited(before), "after": _audited(policy)},
            )
        return self._view(scope)

    # ---- usage -------------------------------------------------------------------------
    def usage(self, project_id: str, since: str | None, until: str | None) -> dict[str, Any]:  # fmt: skip
        """Calls per UTC day and model. Without dates: the last 30 days."""
        scope = self.projects.scope(project_id, Action.USAGE_READ)
        last = _day(until, "to") or date.fromisoformat(_today())
        first = _day(since, "from") or last - timedelta(days=29)
        if first > last or (last - first).days >= MAX_PERIOD_DAYS:
            raise _invalid(
                f"The period must run forward and hold at most {MAX_PERIOD_DAYS} days.",
                field="from",
            )
        day = func.substr(LLMCall.created_at, 1, 10)
        with self.runtime.session_factory() as session:
            rows = session.execute(
                select(
                    day,
                    LLMCall.provider,
                    LLMCall.model,
                    func.min(LLMCall.is_local.cast(Integer)),
                    func.count(),
                    func.sum(case((LLMCall.outcome.in_(("ok", "reserved")), 0), else_=1)),
                    func.sum(LLMCall.input_tokens),
                    func.sum(LLMCall.output_tokens),
                    func.sum(LLMCall.cost_microusd),
                )
                .where(
                    LLMCall.project_id == scope.project_id,
                    LLMCall.created_at >= first.isoformat(),
                    LLMCall.created_at < (last + timedelta(days=1)).isoformat(),
                )
                .group_by(day, LLMCall.provider, LLMCall.model)
                .order_by(day.desc(), LLMCall.provider, LLMCall.model)
            ).all()  # fmt: skip
        counts = ("calls", "failed_calls", "input_tokens", "output_tokens")
        items = [
            {
                "day": r[0],
                "provider": r[1],
                "model": r[2],
                "is_local": bool(r[3]),
                **{name: int(v) for name, v in zip(counts, r[4:8], strict=True)},
                "cost_usd": int(r[8]) / MICRO,
            }
            for r in rows
        ]
        total = {n: sum(i[n] for i in items) for n in counts}
        total["cost_usd"] = sum(int(r[8]) for r in rows) / MICRO
        return {
            "from": first.isoformat(),
            "to": last.isoformat(),
            "items": items,
            "total": total,
        }


def _audited(policy: ModelPolicy) -> dict[str, Any]:
    """For the audit log, which hides every key with "token" in its name."""
    data = policy.model_dump()
    data["output_limit"] = data.pop("max_output_tokens")
    return data


def _day(raw: str | None, field: str) -> date | None:
    if raw is None:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise _invalid(
            f"'{field}' must be a day like 2026-12-26.", field=field
        ) from None
