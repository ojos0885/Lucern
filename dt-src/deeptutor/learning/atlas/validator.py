"""Offline structural & semantic integrity validator for the split v2 STEM Atlas (and explicit JSON fixtures)."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping
import math
from pathlib import Path
from typing import Any

from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY

from .bridge_resolver import (
    HIGH_SCHOOL_SUBJECTS,
    UNIVERSITY_SUBJECTS,
    check_bridge_topology,
    load_pack_bridges,
)
from .html_templates import TEMPLATE_BUILDERS, render_visualizer_template
from .kit_v2.param_schemas import DECORATIVE_KEYS, validate_params_strict
from .loader import AtlasKcSpec, AtlasRegistry

MAX_ATLAS_BYTES = 500 * 1024  # 512,000 bytes ceiling for v1 JSON
ALLOWED_KNOWLEDGE_TYPES = frozenset({"memory", "concept", "procedure", "design"})
ALLOWED_KAOYAN_TRACKS: frozenset[str] = frozenset({"M1", "M2", "M3", "UG", "ENG"})
MATH_SUBJECTS = frozenset({"j_math", "h_math", "u_calc", "u_linalg", "u_prob", "u_discrete"})
GRADE_BAND_ORDER: dict[str, int] = {"junior_high": 1, "high_school": 2, "university": 3}
MAX_MISCONCEPTION_REUSE = 9  # v1 backward-compatible fixed ceiling

_CORE_UNIVERSAL_CODES: frozenset[str] = frozenset({
    "sign_inversion",
    "domain_boundary_omitted",
    "converse_confusion",
    "formula_misapplied",
})

_H_PHYS_BOOK_TO_HS_TERM: dict[int, int] = {
    1: 1,
    2: 2,
    3: 3,
    4: 4,
    5: 4,
    6: 5,
}


def get_universal_misconception_codes() -> frozenset[str]:
    """Dynamically hydrate universal misconception codes from ``MISCONCEPTION_TAXONOMY``."""
    return frozenset(
        code
        for code, meta in MISCONCEPTION_TAXONOMY.items()
        if meta.get("universal") is True or code in _CORE_UNIVERSAL_CODES
    )


UNIVERSAL_MISCONCEPTION_CODES: frozenset[str] = get_universal_misconception_codes()


def misconception_reuse_ceiling(subject_kc_count: int, *, is_v2: bool = False) -> int:
    """Return max non-universal misconception reuse count (`9` in v1, `ceil(0.05 * N)` in v2)."""
    if not is_v2:
        return MAX_MISCONCEPTION_REUSE
    return math.ceil(0.05 * max(1, int(subject_kc_count)))


def normalize_hs_term(
    subject_id: str,
    *,
    semester_order: int | None = None,
    hs_term: int | None = None,
) -> int | None:
    """Normalize high-school calendar term ``1..5`` (mapping ``h_phys`` 6 books -> 5 terms)."""
    if subject_id not in HIGH_SCHOOL_SUBJECTS:
        return hs_term
    if hs_term is not None:
        return int(hs_term)
    if semester_order is None:
        return None
    sem = int(semester_order)
    if subject_id == "h_phys":
        return _H_PHYS_BOOK_TO_HS_TERM.get(sem, sem)
    return sem


def validate_misconception_metadata(
    mc_code: str,
    *,
    context_id: str = "",
    universal_codes: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Validate STEM misconception existence, 6 bilingual fields, and universal-only null prereq."""
    meta = MISCONCEPTION_TAXONOMY.get(mc_code)
    if meta is None or meta.get("track") != "stem":
        raise ValueError(f"Invalid or non-STEM misconception code {mc_code!r} on {context_id or 'atlas'}")

    required_fields = ("tag_zh", "tag_en", "reason_zh", "reason_en", "bridge_zh", "bridge_en")
    missing = [f for f in required_fields if not str(meta.get(f) or "").strip()]
    if missing:
        raise ValueError(
            f"Misconception code {mc_code!r} missing required fields {missing} (on {context_id or 'atlas'})"
        )

    u_codes = universal_codes if universal_codes is not None else get_universal_misconception_codes()
    prereq_id = meta.get("prerequisite_atlas_id")
    if not str(prereq_id or "").strip() and mc_code not in u_codes:
        raise ValueError(
            f"Non-universal misconception code {mc_code!r} must declare prerequisite_atlas_id "
            f"(only universal codes may omit it)"
        )
    return meta


def _check_term_and_tier_invariants(kc: AtlasKcSpec, prereq: AtlasKcSpec) -> None:
    """Validate 0 non-C -> C folding deadlock and hs_term / global_semester_order monotonicity."""
    if kc.tier in {"A", "B"} and prereq.tier == "C":
        raise ValueError(
            f"Tier-folding deadlock: non-C KC {kc.atlas_kc_id} (tier={kc.tier}) "
            f"hard-depends on Tier-C KC {prereq.atlas_kc_id}"
        )

    kc_hs = normalize_hs_term(kc.subject_id, semester_order=kc.semester_order if kc.unit_id else None, hs_term=kc.hs_term)
    pr_hs = normalize_hs_term(
        prereq.subject_id,
        semester_order=prereq.semester_order if prereq.unit_id else None,
        hs_term=prereq.hs_term,
    )
    if kc.subject_id in HIGH_SCHOOL_SUBJECTS and prereq.subject_id in HIGH_SCHOOL_SUBJECTS:
        if kc_hs is not None and not (1 <= kc_hs <= 5):
            raise ValueError(f"Invalid hs_term={kc_hs} on {kc.atlas_kc_id} (expected 1..5)")
        if pr_hs is not None and not (1 <= pr_hs <= 5):
            raise ValueError(f"Invalid hs_term={pr_hs} on {prereq.atlas_kc_id} (expected 1..5)")
        if kc_hs is not None and pr_hs is not None and pr_hs > kc_hs:
            raise ValueError(
                f"hs_term inversion: {prereq.atlas_kc_id} (hs_term={pr_hs}) -> "
                f"{kc.atlas_kc_id} (hs_term={kc_hs})"
            )

    if kc.subject_id in UNIVERSITY_SUBJECTS and prereq.subject_id in UNIVERSITY_SUBJECTS:
        if kc.global_semester_order is not None and prereq.global_semester_order is not None:
            if prereq.global_semester_order > kc.global_semester_order:
                raise ValueError(
                    f"global_semester_order inversion: {prereq.atlas_kc_id} "
                    f"(sem={prereq.global_semester_order}) -> {kc.atlas_kc_id} "
                    f"(sem={kc.global_semester_order})"
                )


def _check_university_semester_contract(kc: AtlasKcSpec) -> None:
    if kc.subject_id == "u_prob" and kc.course_phase is not None and kc.course_phase not in {1, 2}:
        raise ValueError(
            f"u_prob KC {kc.atlas_kc_id} has invalid course_phase={kc.course_phase} (expected 1 or 2)"
        )
    if kc.global_semester_order is None:
        return
    if kc.subject_id == "u_calc" and kc.global_semester_order not in {1, 2}:
        raise ValueError(
            f"u_calc KC {kc.atlas_kc_id} has invalid global_semester_order={kc.global_semester_order} (expected 1 or 2)"
        )
    if kc.subject_id == "u_linalg" and kc.global_semester_order != 1:
        raise ValueError(
            f"u_linalg KC {kc.atlas_kc_id} has invalid global_semester_order={kc.global_semester_order} (expected 1)"
        )
    if kc.subject_id == "u_prob" and kc.global_semester_order != 3:
        raise ValueError(
            f"u_prob KC {kc.atlas_kc_id} has invalid global_semester_order={kc.global_semester_order} (expected 3)"
        )


EXPECTED_SUBJECT_KC_COUNTS: dict[str, int] = {
    "j_math": 52,
    "j_phys": 52,
    "h_math": 64,
    "h_phys": 60,
    "h_chem": 58,
    "h_bio": 53,
    "u_calc": 61,
    "u_linalg": 57,
    "u_prob": 56,
}


def _validate_lucern_geom_binding(kc: AtlasKcSpec, binding: Mapping[str, Any]) -> None:
    """Validate a ``lucern_geom_v1`` primary or upgrade binding lazily."""
    scene_id = str(binding.get("scene_id") or "").strip()
    if not scene_id:
        raise ValueError(
            f"KC {kc.atlas_kc_id} binds lucern_geom_v1 without a non-empty scene_id"
        )
    from .html_templates import has_geom_scene
    from .kit_v2.geom_schema import validate_geom_scene
    from .kit_v2.geom_solver import verify_scene_invariants
    from .kit_v2.scene_store import get_geom_scene

    if not has_geom_scene(scene_id):
        raise ValueError(
            f"KC {kc.atlas_kc_id} references unknown lucern_geom_v1 scene_id {scene_id!r}"
        )
    scene = get_geom_scene(scene_id)
    if scene is None:
        raise ValueError(
            f"KC {kc.atlas_kc_id} references missing lucern_geom_v1 scene_id {scene_id!r}"
        )
    schema_res = validate_geom_scene(scene)
    if isinstance(schema_res, tuple) and len(schema_res) == 2 and isinstance(schema_res[0], bool):
        schema_ok, schema_errs = schema_res
        if not schema_ok or schema_errs:
            raise ValueError(
                f"KC {kc.atlas_kc_id} scene {scene_id!r} failed schema validation: "
                + "; ".join(map(str, schema_errs))
            )
    elif schema_res:
        raise ValueError(
            f"KC {kc.atlas_kc_id} scene {scene_id!r} failed schema validation: "
            + "; ".join(map(str, schema_res))
        )
    inv_res = verify_scene_invariants(scene)
    if hasattr(inv_res, "ok"):
        inv_ok = bool(getattr(inv_res, "ok"))
        inv_errs = getattr(inv_res, "errors", ()) or ()
        if not inv_ok or inv_errs:
            raise ValueError(
                f"KC {kc.atlas_kc_id} scene {scene_id!r} failed invariant checks: {inv_errs or [inv_res]}"
            )
    elif isinstance(inv_res, Mapping):
        if inv_res.get("ok") is False or inv_res.get("errors"):
            errs = inv_res.get("errors") or [inv_res]
            raise ValueError(
                f"KC {kc.atlas_kc_id} scene {scene_id!r} failed invariant checks: {errs}"
            )
    elif isinstance(inv_res, tuple) and len(inv_res) == 2 and isinstance(inv_res[0], bool):
        inv_ok, inv_errs = inv_res
        if not inv_ok or inv_errs:
            raise ValueError(
                f"KC {kc.atlas_kc_id} scene {scene_id!r} failed invariant checks: {inv_errs}"
            )
    elif inv_res:
        raise ValueError(
            f"KC {kc.atlas_kc_id} scene {scene_id!r} failed invariant checks: {inv_res}"
        )


def _validate_kc_visualizer_binding(
    kc: AtlasKcSpec,
    *,
    require_nonempty_default_params: bool,
) -> bool:
    """Validate a KC's visualizer_binding and return True if exempted via ``default_intentional``."""
    binding = kc.visualizer_binding if isinstance(kc.visualizer_binding, Mapping) else {}
    engine = str(binding.get("engine") or "").strip()
    optional_engine = str(binding.get("optional_upgrade_engine") or "").strip()
    if engine == "geogebra":
        raise ValueError(f"KC {kc.atlas_kc_id} illegally binds primary engine 'geogebra'")
    if engine == "lucern_geom_v1" or optional_engine == "lucern_geom_v1":
        _validate_lucern_geom_binding(kc, binding)
    if engine != "html_kit_v2":
        return False

    tid = str(binding.get("template_id") or "")
    if tid not in TEMPLATE_BUILDERS:
        raise ValueError(f"KC {kc.atlas_kc_id} references unknown Kit v2 template {tid!r}")

    raw_dp = binding.get("default_params")
    param_errors = validate_params_strict(tid, raw_dp)
    if param_errors:
        raise ValueError(
            f"KC {kc.atlas_kc_id} has invalid default_params for {tid!r}: " + "; ".join(param_errors)
        )

    param_profile = str(binding.get("param_profile") or "").strip()
    is_default_intentional = param_profile == "default_intentional"

    if require_nonempty_default_params:
        dp_dict = dict(raw_dp) if isinstance(raw_dp, Mapping) else {}
        if not dp_dict and not is_default_intentional:
            raise ValueError(
                f"KC {kc.atlas_kc_id} binds Kit v2 template {tid!r} with empty default_params "
                "and without param_profile='default_intentional'"
            )
        if dp_dict and not is_default_intentional:
            dec_keys = DECORATIVE_KEYS.get(tid, frozenset())
            if not any(k not in dec_keys for k in dp_dict):
                raise ValueError(
                    f"KC {kc.atlas_kc_id} default_params for {tid!r} contains only decorative keys "
                    f"{sorted(dp_dict)!r}"
                )

    render_params = dict(raw_dp) if isinstance(raw_dp, Mapping) else None
    rendered = render_visualizer_template(tid, render_params, kc_id=kc.atlas_kc_id)
    if "$" in rendered or "\\text{" in rendered:
        raise ValueError(f"Kit v2 template {tid!r} contains forbidden raw '$' or '\\text{{'")
    return is_default_intentional


def validate_v2_atlas(
    v2_root: Path | None = None,
    *,
    registry: AtlasRegistry | None = None,
    check_bridges: bool = True,
    require_nonempty_default_params: bool = True,
) -> dict[str, Any]:
    """Validate a split v2 Atlas directory or registry against all v2 invariants."""
    reg = registry if registry is not None else AtlasRegistry(v2_root=v2_root)
    subjects = reg.iter_subjects()
    if not subjects:
        raise ValueError("v2 Atlas contains 0 subjects")

    all_kcs = reg.iter_all_kcs()
    if not all_kcs:
        raise ValueError("v2 Atlas contains 0 Sub-KCs")

    kc_map: dict[str, AtlasKcSpec] = {}
    for kc in all_kcs:
        if kc.atlas_kc_id in kc_map:
            raise ValueError(f"Duplicate sub_kc_id detected: {kc.atlas_kc_id!r}")
        kc_map[kc.atlas_kc_id] = kc

    universal_codes = get_universal_misconception_codes()
    total_modules = sum(len(s.modules) for s in subjects)

    # Validate v2 CurriculumPlanV2 unit/topic consistency when plans exist
    for plan in reg.iter_v2_plans():
        unit_ids = {u.unit_id for u in plan.units}
        topic_ids_by_unit = {u.unit_id: {t.topic_id for t in u.topics} for u in plan.units}
        for kc in reg.iter_subject_kcs(plan.subject_id):
            if kc.unit_id and kc.unit_id not in unit_ids:
                raise ValueError(f"Sub-KC {kc.atlas_kc_id} references unknown unit_id {kc.unit_id!r}")
            if kc.unit_id and kc.topic_id and topic_ids_by_unit.get(kc.unit_id):
                if kc.topic_id not in topic_ids_by_unit[kc.unit_id]:
                    raise ValueError(
                        f"Sub-KC {kc.atlas_kc_id} references unknown topic_id {kc.topic_id!r} in {kc.unit_id!r}"
                    )

    per_subject_mc: dict[str, Counter[str]] = defaultdict(Counter)
    global_mc_distinct: set[str] = set()
    bridge_edges = []
    kit_v2_kc_count = 0
    default_intentional_count = 0

    for kc in all_kcs:
        if kc.kp_type not in ALLOWED_KNOWLEDGE_TYPES:
            raise ValueError(f"Invalid KnowledgeType {kc.kp_type!r} on {kc.atlas_kc_id}")
        if kc.grade_band not in GRADE_BAND_ORDER:
            raise ValueError(f"Unknown grade_band {kc.grade_band!r} on {kc.atlas_kc_id}")
        if not (1 <= kc.difficulty_tier <= 5):
            raise ValueError(f"Invalid difficulty_tier {kc.difficulty_tier!r} on {kc.atlas_kc_id}")
        if kc.est_minutes <= 0:
            raise ValueError(f"Invalid est_minutes {kc.est_minutes!r} on {kc.atlas_kc_id}")
        if kc.tier not in {"A", "B", "C"}:
            raise ValueError(f"Invalid tier {kc.tier!r} on {kc.atlas_kc_id}")
        if not set(kc.kaoyan_tracks).issubset(ALLOWED_KAOYAN_TRACKS):
            bad_tracks = sorted(set(kc.kaoyan_tracks) - ALLOWED_KAOYAN_TRACKS)
            raise ValueError(f"Invalid kaoyan_tracks {bad_tracks} on {kc.atlas_kc_id}")

        if kc.subject_id in HIGH_SCHOOL_SUBJECTS and kc.hs_term is not None:
            if not (1 <= kc.hs_term <= 5):
                raise ValueError(f"Invalid hs_term={kc.hs_term} on {kc.atlas_kc_id} (expected 1..5)")
        _check_university_semester_contract(kc)

        if len(kc.prerequisite_ids) != len(set(kc.prerequisite_ids)):
            raise ValueError(f"Duplicate prerequisite_ids on {kc.atlas_kc_id}")

        for prereq_id in kc.prerequisite_ids:
            if prereq_id == kc.atlas_kc_id:
                raise ValueError(f"Self-loop on {kc.atlas_kc_id}")
            prereq = kc_map.get(prereq_id)
            if prereq is not None:
                resolved_prereqs = [prereq]
                is_alias_prereq = False
            else:
                resolved_prereqs = [p for p in reg._resolve_prereq_kcs(prereq_id) if p.atlas_kc_id != kc.atlas_kc_id]
                is_alias_prereq = bool(resolved_prereqs)
                if not resolved_prereqs:
                    # Allow cross-subject prereqs not yet loaded only if declared in cross_subject_bridges
                    declared_targets = {b.target_kc_id for b in kc.cross_subject_bridges}
                    if prereq_id in declared_targets:
                        continue
                    raise ValueError(f"Unknown prerequisite {prereq_id!r} on {kc.atlas_kc_id}")
            for rp in resolved_prereqs:
                if GRADE_BAND_ORDER[kc.grade_band] < GRADE_BAND_ORDER[rp.grade_band]:
                    raise ValueError(
                        f"Grade-band inversion: {kc.atlas_kc_id} ({kc.grade_band}) depends on "
                        f"{rp.atlas_kc_id} ({rp.grade_band})"
                    )
                if kc.subject_id in MATH_SUBJECTS and rp.subject_id not in MATH_SUBJECTS:
                    raise ValueError(
                        f"Math KC {kc.atlas_kc_id} ({kc.subject_id}) illegally depends on non-math KC "
                        f"{rp.atlas_kc_id} ({rp.subject_id})"
                    )
                if kc.subject_id in UNIVERSITY_SUBJECTS and rp.subject_id == kc.subject_id:
                    active_kaoyan = set(kc.kaoyan_tracks) & {"M1", "M2", "M3"}
                    if active_kaoyan and not active_kaoyan.issubset(set(rp.kaoyan_tracks)):
                        missing = sorted(active_kaoyan - set(rp.kaoyan_tracks))
                        raise ValueError(
                            f"Kaoyan track closure violation: {kc.atlas_kc_id} (tracks={kc.kaoyan_tracks}) "
                            f"hard-depends on {rp.atlas_kc_id} (tracks={rp.kaoyan_tracks}), missing {missing}"
                        )
            if is_alias_prereq:
                non_c = [rp for rp in resolved_prereqs if rp.tier != "C"]
                if kc.tier in {"A", "B"} and not non_c:
                    raise ValueError(
                        f"Tier-folding deadlock: non-C KC {kc.atlas_kc_id} (tier={kc.tier}) "
                        f"alias-depends only on Tier-C KCs ({prereq_id!r})"
                    )
                for rp in non_c or resolved_prereqs:
                    _check_term_and_tier_invariants(kc, rp)
            else:
                _check_term_and_tier_invariants(kc, resolved_prereqs[0])

        # Cross-subject bridge refs (0 non-C -> C deadlock & monotonicity)
        for bref in kc.cross_subject_bridges:
            bridge_edges.append(bref)
            if bref.relation == "hard_prereq" and bref.target_kc_id:
                tgt = kc_map.get(bref.target_kc_id)
                if tgt is not None:
                    _check_term_and_tier_invariants(kc, tgt)

        if len(kc.misconception_codes) != len(set(kc.misconception_codes)):
            raise ValueError(f"Duplicate misconception_codes on {kc.atlas_kc_id}")
        for mc_code in kc.misconception_codes:
            validate_misconception_metadata(mc_code, context_id=kc.atlas_kc_id, universal_codes=universal_codes)
            per_subject_mc[kc.subject_id][mc_code] += 1
            global_mc_distinct.add(mc_code)

        engine = str(kc.visualizer_binding.get("engine") or "")
        is_intentional = _validate_kc_visualizer_binding(
            kc,
            require_nonempty_default_params=require_nonempty_default_params,
        )
        if engine == "html_kit_v2":
            kit_v2_kc_count += 1
            if is_intentional:
                default_intentional_count += 1

    if require_nonempty_default_params and kit_v2_kc_count > 0:
        intentional_ratio = default_intentional_count / kit_v2_kc_count
        if intentional_ratio >= 0.05:
            raise ValueError(
                f"Kit v2 default_intentional fraction {default_intentional_count}/{kit_v2_kc_count} "
                f"({intentional_ratio * 100:.2f}%) must be < 5.0%"
            )

    # Dynamic 5% proportional misconception reuse ceiling per overlaid v2 subject; fixed v1 ceiling otherwise
    per_subject_ceilings: dict[str, int] = {}
    for subj in subjects:
        subj_kcs = reg.iter_subject_kcs(subj.subject_id)
        is_v2_subj = reg.get_v2_plan(subj.subject_id) is not None
        ceiling = misconception_reuse_ceiling(len(subj_kcs), is_v2=is_v2_subj)
        per_subject_ceilings[subj.subject_id] = ceiling
        for mc_code, count in per_subject_mc[subj.subject_id].items():
            if mc_code not in universal_codes and count > ceiling:
                limit_label = "5% ceiling" if is_v2_subj else "v1 ceiling"
                raise ValueError(
                    f"Subject {subj.subject_id}: misconception {mc_code!r} reused by {count} sub-KCs "
                    f"({limit_label} = {ceiling} for {len(subj_kcs)} sub-KCs)"
                )

    # Global DAG cycle detection (DFS 3-color on intra + loaded cross edges)
    state: dict[str, int] = {}

    def dfs(node_id: str) -> None:
        st = state.get(node_id, 0)
        if st == 2:
            return
        if st == 1:
            raise ValueError(f"Cycle detected in v2 Atlas DAG involving {node_id}")
        state[node_id] = 1
        kc_node = kc_map.get(node_id)
        if kc_node is not None:
            for prereq_id in kc_node.prerequisite_ids:
                if prereq_id in kc_map:
                    dfs(prereq_id)
                else:
                    for rp in reg._resolve_prereq_kcs(prereq_id):
                        if rp.atlas_kc_id in kc_map:
                            dfs(rp.atlas_kc_id)
            for bref in kc_node.cross_subject_bridges:
                if bref.relation == "hard_prereq" and bref.target_kc_id in kc_map:
                    dfs(bref.target_kc_id)
        state[node_id] = 2

    for kid in kc_map:
        dfs(kid)

    topo_info: dict[str, Any] = {}
    if check_bridges:
        topo_info = check_bridge_topology(bridge_edges if bridge_edges else None, registry=reg, include_soft=False)
        if not topo_info["ok"]:
            raise ValueError(f"Cross-subject bridge topology check (hard) failed: {topo_info}")
        topo_soft_info = check_bridge_topology(bridge_edges if bridge_edges else None, registry=reg, include_soft=True)
        if not topo_soft_info["ok"]:
            raise ValueError(f"Cross-subject bridge topology check (hard+soft) failed: {topo_soft_info}")

    edges = reg.iter_edges()
    cross_edges = sum(
        1
        for src, dst in edges
        if src in kc_map and dst in kc_map and kc_map[src].subject_id != kc_map[dst].subject_id
    )
    return {
        "schema_version": reg.schema_version,
        "subjects": len(subjects),
        "modules": total_modules,
        "kcs": len(all_kcs),
        "edges": len(edges),
        "cross_subject_edges": cross_edges,
        "distinct_misconceptions": len(global_mc_distinct),
        "per_subject_ceilings": per_subject_ceilings,
        "topology": topo_info,
    }


def validate_atlas(
    atlas_path: Path | None = None,
    *,
    v2_root: Path | None = None,
) -> dict[str, Any]:
    """Validate the split v2 STEM Atlas (or an explicit atlas file/directory fixture) and return summary statistics."""
    if v2_root is not None or (atlas_path is not None and Path(atlas_path).is_dir()):
        target_dir = v2_root if v2_root is not None else Path(atlas_path)  # type: ignore[arg-type]
        return validate_v2_atlas(target_dir)

    if atlas_path is None:
        return validate_v2_atlas()

    reg = AtlasRegistry(atlas_path=atlas_path)
    if reg.is_v2():
        return validate_v2_atlas(registry=reg)

    size_bytes = reg.atlas_path.stat().st_size
    if size_bytes >= MAX_ATLAS_BYTES:
        raise ValueError(f"Atlas JSON exceeds {MAX_ATLAS_BYTES // 1024} KB ceiling: {size_bytes} bytes")

    subjects = reg.iter_subjects()
    if len(subjects) != 9:
        raise ValueError(f"Expected 9 subjects, found {len(subjects)}")

    total_modules = sum(len(s.modules) for s in subjects)
    if total_modules != 80:
        raise ValueError(f"Expected 80 modules, found {total_modules}")

    all_kcs = reg.iter_all_kcs()
    if len(all_kcs) != 513:
        raise ValueError(f"Expected 513 KCs, found {len(all_kcs)}")

    for subj_id, expected_cnt in EXPECTED_SUBJECT_KC_COUNTS.items():
        actual_cnt = len(reg.iter_subject_kcs(subj_id))
        if actual_cnt != expected_cnt:
            raise ValueError(f"Subject {subj_id}: expected {expected_cnt} KCs, got {actual_cnt}")

    kc_map = {kc.atlas_kc_id: kc for kc in all_kcs}
    if len(kc_map) != 513:
        raise ValueError("Duplicate atlas_kc_id entries detected")

    # Module-to-KC consistency
    seen_in_modules: set[str] = set()
    for subj in subjects:
        for mod in subj.modules:
            if not (1 <= len(mod.kc_ids) <= 7):
                raise ValueError(f"Module {mod.module_id} has {len(mod.kc_ids)} KCs (expected 1..7)")
            for kid in mod.kc_ids:
                if kid not in kc_map:
                    raise ValueError(f"Module {mod.module_id} lists unknown KC {kid!r}")
                if kc_map[kid].module_id != mod.module_id:
                    raise ValueError(f"KC {kid} module_id mismatch")
                seen_in_modules.add(kid)
    if len(seen_in_modules) != 513:
        raise ValueError("Not all KCs are assigned to modules")

    universal_codes = get_universal_misconception_codes()

    # Per-KC field validation & P0-2 / P0-6 guards
    mc_counter: Counter[str] = Counter()
    tier_minutes: dict[int, list[int]] = defaultdict(list)
    band_tiers: dict[str, list[int]] = defaultdict(list)

    for kc in all_kcs:
        if kc.kp_type not in ALLOWED_KNOWLEDGE_TYPES:
            raise ValueError(f"Invalid KnowledgeType {kc.kp_type!r} on {kc.atlas_kc_id}")
        if kc.grade_band not in GRADE_BAND_ORDER:
            raise ValueError(f"Unknown grade_band {kc.grade_band!r} on {kc.atlas_kc_id}")
        if not (1 <= kc.difficulty_tier <= 5):
            raise ValueError(f"Invalid difficulty_tier {kc.difficulty_tier!r} on {kc.atlas_kc_id}")
        if kc.est_minutes <= 0:
            raise ValueError(f"Invalid est_minutes {kc.est_minutes!r} on {kc.atlas_kc_id}")
        if kc.difficulty_tier == 5 and kc.est_minutes < 10:
            raise ValueError(
                f"Tier-5 KC {kc.atlas_kc_id} has wrap-around est_minutes={kc.est_minutes} (expected >= 10)"
            )
        tier_minutes[kc.difficulty_tier].append(kc.est_minutes)
        band_tiers[kc.grade_band].append(kc.difficulty_tier)

        if len(kc.prerequisite_ids) != len(set(kc.prerequisite_ids)):
            raise ValueError(f"Duplicate prerequisite_ids on {kc.atlas_kc_id}")
        for prereq_id in kc.prerequisite_ids:
            if prereq_id == kc.atlas_kc_id:
                raise ValueError(f"Self-loop on {kc.atlas_kc_id}")
            if prereq_id not in kc_map:
                raise ValueError(f"Unknown prerequisite {prereq_id!r} on {kc.atlas_kc_id}")
            prereq = kc_map[prereq_id]
            if GRADE_BAND_ORDER[kc.grade_band] < GRADE_BAND_ORDER[prereq.grade_band]:
                raise ValueError(
                    f"Grade-band inversion: {kc.atlas_kc_id} ({kc.grade_band}) depends on "
                    f"{prereq.atlas_kc_id} ({prereq.grade_band})"
                )
            if kc.subject_id in MATH_SUBJECTS and prereq.subject_id not in MATH_SUBJECTS:
                raise ValueError(
                    f"Math KC {kc.atlas_kc_id} ({kc.subject_id}) illegally depends on non-math KC "
                    f"{prereq.atlas_kc_id} ({prereq.subject_id})"
                )
            if prereq.subject_id == kc.subject_id and kc.difficulty_tier < prereq.difficulty_tier:
                raise ValueError(
                    f"Intra-subject difficulty_tier inversion: {prereq.atlas_kc_id} (T{prereq.difficulty_tier}) -> "
                    f"{kc.atlas_kc_id} (T{kc.difficulty_tier})"
                )
            _check_term_and_tier_invariants(kc, prereq)

        if not (2 <= len(kc.misconception_codes) <= 4):
            raise ValueError(
                f"KC {kc.atlas_kc_id} has {len(kc.misconception_codes)} misconception_codes (expected 2..4)"
            )
        if len(kc.misconception_codes) != len(set(kc.misconception_codes)):
            raise ValueError(f"Duplicate misconception_codes on {kc.atlas_kc_id}")
        for mc_code in kc.misconception_codes:
            validate_misconception_metadata(mc_code, context_id=kc.atlas_kc_id, universal_codes=universal_codes)
            mc_counter[mc_code] += 1

        _validate_kc_visualizer_binding(kc, require_nonempty_default_params=False)
        if not kc.diagnostic_template_id.startswith("diag."):
            raise ValueError(f"Invalid diagnostic_template_id on {kc.atlas_kc_id}")
        if not kc.ladder_template_id.startswith("ldr."):
            raise ValueError(f"Invalid ladder_template_id on {kc.atlas_kc_id}")

    # P0-2: Misconception reuse ceiling (<= 9 across all 513 v1 KCs for non-universal codes)
    v1_ceiling = misconception_reuse_ceiling(len(all_kcs), is_v2=False)
    for mc_code, count in mc_counter.items():
        if mc_code not in universal_codes and count > v1_ceiling:
            raise ValueError(
                f"Misconception code {mc_code!r} reused by {count} KCs (max allowed {v1_ceiling})"
            )

    # P0-6: est_minutes monotonicity across difficulty_tier 1..5
    present_tiers = sorted(tier_minutes)
    for idx in range(len(present_tiers) - 1):
        t_lo, t_hi = present_tiers[idx], present_tiers[idx + 1]
        lo_vals, hi_vals = tier_minutes[t_lo], tier_minutes[t_hi]
        if min(hi_vals) < max(lo_vals):
            raise ValueError(
                f"est_minutes non-monotonicity between tier {t_lo} (max={max(lo_vals)}) "
                f"and tier {t_hi} (min={min(hi_vals)})"
            )
        lo_mean = sum(lo_vals) / len(lo_vals)
        hi_mean = sum(hi_vals) / len(hi_vals)
        if hi_mean <= lo_mean:
            raise ValueError(
                f"Mean est_minutes must strictly increase from tier {t_lo} ({lo_mean:.2f}) "
                f"to tier {t_hi} ({hi_mean:.2f})"
            )

    # P0-6: difficulty_tier vs grade_band sanity check
    mean_band_tier = {
        band: sum(band_tiers[band]) / len(band_tiers[band])
        for band in ("junior_high", "high_school", "university")
        if band_tiers.get(band)
    }
    if not (
        mean_band_tier.get("junior_high", 0.0)
        <= mean_band_tier.get("high_school", 0.0)
        <= mean_band_tier.get("university", 0.0)
    ):
        raise ValueError(f"Mean difficulty_tier must be non-decreasing across grade bands: {mean_band_tier}")

    # Global DAG cycle detection (DFS 3-color)
    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=visited

    def dfs(node_id: str) -> None:
        st = state.get(node_id, 0)
        if st == 2:
            return
        if st == 1:
            raise ValueError(f"Cycle detected in Atlas DAG involving {node_id}")
        state[node_id] = 1
        for prereq_id in kc_map[node_id].prerequisite_ids:
            dfs(prereq_id)
        state[node_id] = 2

    for kid in kc_map:
        dfs(kid)

    edges = reg.iter_edges()
    cross_edges = sum(1 for src, dst in edges if kc_map[src].subject_id != kc_map[dst].subject_id)
    max_mc_reuse = max(mc_counter.values()) if mc_counter else 0
    return {
        "schema_version": reg.schema_version,
        "size_bytes": size_bytes,
        "subjects": len(subjects),
        "modules": total_modules,
        "kcs": len(all_kcs),
        "edges": len(edges),
        "cross_subject_edges": cross_edges,
        "distinct_misconceptions": len(mc_counter),
        "max_misconception_reuse": max_mc_reuse,
    }


def validate_pack(
    pack_dir: Path | str,
    *,
    fast: bool = False,
    seeds: int | None = None,
    verify_checksums: bool = True,
) -> dict[str, Any]:
    """Manifest-driven validator for ``lucern.curriculum_pack.v1`` packs."""
    from .pack_manifest import (
        load_pack_manifest,
        validate_manifest_license_consistency,
        validate_pack_xss_and_sanitization,
        verify_pack_sha256sums,
    )
    from .quality_gate import run_quality_gate

    pdir = Path(pack_dir)
    manifest = load_pack_manifest(pdir)

    checksum_res = (
        verify_pack_sha256sums(pdir, manifest)
        if verify_checksums
        else {"ok": True, "checked": 0, "errors": [], "skipped": True}
    )
    if not checksum_res["ok"]:
        raise ValueError("SHA-256 verification failed: " + "; ".join(checksum_res["errors"]))

    lic_errors = validate_manifest_license_consistency(pdir, manifest)
    if lic_errors:
        raise ValueError("License/provenance validation failed: " + "; ".join(lic_errors))

    xss_errors = validate_pack_xss_and_sanitization(pdir, manifest)
    if xss_errors:
        raise ValueError("XSS/sanitization validation failed: " + "; ".join(xss_errors))

    reg = AtlasRegistry.from_pack(pdir, eager=True, allow_default_cn_pack=False)
    bridge_refs = load_pack_bridges(pdir)
    subject_universe = [s.subject_id for s in manifest.subjects]
    topo_info = check_bridge_topology(
        list(bridge_refs),
        registry=reg if reg.iter_all_kcs() else None,
        include_soft=True,
        subject_universe=subject_universe,
    )
    if not topo_info["ok"]:
        raise ValueError(f"Pack bridge topology check failed: {topo_info}")

    seed_count = 3 if (fast and seeds is None) else (seeds if seeds is not None else 3)
    qg_report = None
    if manifest.distribution_tier != "open_core" or reg.iter_all_kcs():
        if manifest.pack_id == "cn-stem-10-v2":
            summary = validate_v2_atlas(registry=reg)
        else:
            summary = {
                "schema_version": reg.schema_version,
                "subjects": len(reg.iter_subjects()),
                "modules": sum(len(s.modules) for s in reg.iter_subjects()),
                "kcs": len(reg.iter_all_kcs()),
            }
        qg_report = run_quality_gate(
            registry=reg,
            seed_count=seed_count,
            stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5")
            if manifest.distribution_tier == "open_core"
            else ("QG-1", "QG-2", "QG-3", "QG-4", "QG-5", "QG-6"),
        )
        if not qg_report.passed:
            errs = [e for st in qg_report.stages.values() for e in st.errors]
            raise ValueError("Quality gate failed: " + "; ".join(errs[:5]))
    else:
        summary = {"schema_version": "lucern.curriculum_pack.v1", "subjects": len(manifest.subjects)}

    return {
        "pack_id": manifest.pack_id,
        "pack_version": manifest.pack_version,
        "distribution_tier": manifest.distribution_tier,
        "license_spdx": manifest.license_spdx,
        "checksums": checksum_res,
        "topology": topo_info,
        "summary": summary,
        "quality_gate": qg_report.to_dict() if qg_report is not None else None,
    }


__all__ = [
    "ALLOWED_KAOYAN_TRACKS",
    "ALLOWED_KNOWLEDGE_TYPES",
    "EXPECTED_SUBJECT_KC_COUNTS",
    "GRADE_BAND_ORDER",
    "MATH_SUBJECTS",
    "MAX_ATLAS_BYTES",
    "MAX_MISCONCEPTION_REUSE",
    "UNIVERSAL_MISCONCEPTION_CODES",
    "get_universal_misconception_codes",
    "misconception_reuse_ceiling",
    "normalize_hs_term",
    "validate_atlas",
    "validate_misconception_metadata",
    "validate_pack",
    "validate_v2_atlas",
]
