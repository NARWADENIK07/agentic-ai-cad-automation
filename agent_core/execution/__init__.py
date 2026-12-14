"""Execution side of the agent (F10): run a plan on an adapter, check results, keep artifacts."""

from agent_core.execution.deps import ExecutionDeps
from agent_core.execution.measure import check_expectations, measurements_from
from agent_core.execution.runner import PlanRunner

__all__ = ["ExecutionDeps", "PlanRunner", "check_expectations", "measurements_from"]
