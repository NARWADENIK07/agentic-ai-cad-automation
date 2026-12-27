"""Impact report models (C18). Lengths are mm, volumes mm^3, as in C15."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

REPORT_VERSION = 2  # 2: ``changes`` lists every change of the request (CH-8, D-072)
Triple = tuple[float, float, float]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChangeSpec(_Model):
    """One parameter change: ``feature_id`` + ``parameter`` address as in ``modify_parameter``."""

    document: str
    feature_id: str
    parameter: str
    new_value_mm: float


class ChangeRecord(_Model):
    feature_id: str
    parameter: str
    old_mm: float | None = None
    new_mm: float


class FeatureImpact(_Model):
    id: str
    type: str
    relation: Literal["edited", "downstream"]
    state_before: str | None = None
    state_after: str | None = None
    changed: bool = False
    flags: list[str] = Field(default_factory=list)


class Delta(_Model):
    before: float | None
    after: float | None
    delta: float | None


class BoxDelta(_Model):
    before: list[float] | None
    after: list[float] | None
    changed: bool = False


class HoleSide(_Model):
    diameter_mm: float
    center_mm: Triple


class HoleDelta(_Model):
    before: HoleSide | None
    after: HoleSide | None
    flags: list[str] = Field(default_factory=list)


class GeometryDelta(_Model):
    bounding_box_mm: BoxDelta
    volume_mm3: Delta
    holes: list[HoleDelta] = Field(default_factory=list)


class DownstreamItem(_Model):
    """``not_analyzed`` is never the same as "nothing affected"."""

    kind: str
    status: Literal["analyzed", "not_analyzed"]
    reason: str = ""
    items: list[str] = Field(default_factory=list)


class ImpactReport(_Model):
    report_version: int = REPORT_VERSION
    change_request_id: str | None = None
    document: str
    base_revision_id: str | None = None
    change: ChangeRecord  # the first of ``changes``
    changes: list[ChangeRecord] = Field(default_factory=list)
    outcome: Literal["ok", "failed", "unchanged"] = "ok"
    error: dict[str, Any] | None = None
    affected_features: list[FeatureImpact] = Field(default_factory=list)
    geometry: GeometryDelta | None = None
    validation: dict[str, Any] | None = None
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    downstream: list[DownstreamItem] = Field(default_factory=list)
    report_hash: str = ""

    @property
    def all_changes(self) -> list[ChangeRecord]:
        """Every change; a report of version 1 holds only ``change``."""
        return self.changes or [self.change]

    @property
    def approvable(self) -> bool:
        """A failed dry run, or one whose geometry check failed, can never be approved."""
        return self.outcome == "ok" and (self.validation or {}).get("status") != "fail"

    def with_hash(self) -> ImpactReport:
        return self.model_copy(update={"report_hash": compute_hash(self)})


def compute_hash(report: ImpactReport) -> str:
    """SHA-256 over the canonical JSON of the report without ``report_hash`` and request id."""
    data = report.model_dump(mode="json", exclude={"report_hash", "change_request_id"})
    blob = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return "sha256:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()
