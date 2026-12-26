"""Change and impact analysis (F21). Pure: reads C15 inspections, never touches a CAD library."""

from engineering.change_intelligence.analyzers import (
    REQUIRED_KINDS,
    AnalysisContext,
    register,
    run_all,
)
from engineering.change_intelligence.compare import (
    build_report,
    feature_impacts,
    reports_agree,
    geometry_delta,
    hole_deltas,
)
from engineering.change_intelligence.dry_run import DryRun, run_dry_run
from engineering.change_intelligence.graph import (
    addressable_parameters,
    affected_by,
    affected_by_all,
    dependency_map,
    find_dimension,
    find_parameter,
    owner_of,
    studio_part,
    parameter_names,
)
from engineering.change_intelligence.requested import (
    already_there,
    nothing_to_change,
)
from engineering.change_intelligence.states import (
    TERMINAL,
    TRANSITIONS,
    check_transition,
)
from engineering.change_intelligence.models import (
    ChangeRecord,
    ChangeSpec,
    DownstreamItem,
    FeatureImpact,
    ImpactReport,
    compute_hash,
)

__all__ = [
    "addressable_parameters",
    "already_there",
    "nothing_to_change",
    "find_dimension",
    "find_parameter",
    "studio_part",
    "DryRun",
    "run_dry_run",
    "TERMINAL",
    "TRANSITIONS",
    "check_transition",
    "REQUIRED_KINDS",
    "AnalysisContext",
    "ChangeRecord",
    "ChangeSpec",
    "DownstreamItem",
    "FeatureImpact",
    "ImpactReport",
    "affected_by",
    "affected_by_all",
    "build_report",
    "compute_hash",
    "dependency_map",
    "feature_impacts",
    "geometry_delta",
    "hole_deltas",
    "owner_of",
    "parameter_names",
    "register",
    "reports_agree",
    "run_all",
]
