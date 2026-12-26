"""What the execution nodes need from the outside world. All injected."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from agent_core.audit import AuditSink
from agent_core.recovery import RecoveryPolicy
from cad_adapters.base import CADAdapter
from common.config import Tolerances
from engineering.rule_packs import RulePack
from storage.revisions import RevisionStore


@dataclass(frozen=True)
class ExecutionDeps:
    """``adapter`` must already be connected. ``artifacts_dir`` receives exported copies (e.g. STEP).

    ``auto_run_low_risk`` is the user's C12 setting; it is off unless the caller turns it on.
    ``proposed_by`` names the assistant that made the request (F58); then every plan waits for a person.
    """

    adapter: CADAdapter
    store: RevisionStore
    audit: AuditSink
    artifacts_dir: Path
    actor: str = "agent"
    auto_run_low_risk: bool = False
    proposed_by: str | None = None
    recovery: RecoveryPolicy = field(default_factory=RecoveryPolicy)
    tolerances: Tolerances = field(default_factory=Tolerances)
    rules: tuple[
        RulePack, ...
    ] = ()  # F26: active rule packs, evaluated by code in validate_model
