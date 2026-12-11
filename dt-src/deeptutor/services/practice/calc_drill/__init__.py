"""Pure SymPy Kaoyan Calculation 300-Level Engine (`calc_drill`, Headless Core)."""

from __future__ import annotations

from .base import DOMAIN_BY_ID, DOMAIN_SPECS, CalcDomainSpec, CalcLevelSpec, CalcProblem
from .radar import get_weakness_radar_payload
from .registry import (
    create_session_payload,
    generate_problem,
    get_curriculum_payload,
    get_level_spec,
    grade_attempt,
    list_levels_for_track,
    load_curriculum,
    normalize_track,
    resolve_dispatch_kc_ids,
)
from .store import (
    CALC_DRILL_SCHEMA_SQL,
    CALC_DRILL_SCHEMA_VERSION,
    CalcDrillStore,
    default_calc_drill_db_path,
    ensure_calc_drill_schema,
)
from .ugly_filter import DEFAULT_UGLY_FILTER, UglyNumberFilter, generate_with_filter

__all__ = [
    "CALC_DRILL_SCHEMA_SQL",
    "CALC_DRILL_SCHEMA_VERSION",
    "DEFAULT_UGLY_FILTER",
    "DOMAIN_BY_ID",
    "DOMAIN_SPECS",
    "CalcDomainSpec",
    "CalcDrillStore",
    "CalcLevelSpec",
    "CalcProblem",
    "UglyNumberFilter",
    "create_session_payload",
    "default_calc_drill_db_path",
    "ensure_calc_drill_schema",
    "generate_problem",
    "generate_with_filter",
    "get_curriculum_payload",
    "get_level_spec",
    "get_weakness_radar_payload",
    "grade_attempt",
    "list_levels_for_track",
    "load_curriculum",
    "normalize_track",
    "resolve_dispatch_kc_ids",
]
