"""Tests for v1/v2 dual split-atlas loading, bidirectional aliases & 177-edge bridge resolver."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

import pytest

from deeptutor.learning.atlas.bridge_resolver import (
    CANONICAL_TEN_SUBJECTS,
    CROSS_SUBJECT_BRIDGE_SPECS,
    check_bridge_topology,
    resolve_all_bridges,
    resolve_bridge_edge,
)
from deeptutor.learning.atlas.loader import AtlasRegistry, get_atlas_registry
from deeptutor.learning.models import CrossSubjectBridgeRef


def _write_v2_subject(
    v2_root: Path,
    *,
    subject_id: str,
    discipline_family: str,
    grade_band: str,
    units: list[dict],
    sub_kcs: list[dict],
) -> None:
    sdir = v2_root / subject_id
    sdir.mkdir(parents=True, exist_ok=True)
    plan_payload = {
        "schema_version": "curriculum_plan_v1",
        "subject_id": subject_id,
        "discipline_family": discipline_family,
        "grade_band": grade_band,
        "units": units,
    }
    (sdir / "curriculum_plan.json").write_text(
        json.dumps(plan_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (sdir / "sub_kcs.json").write_text(
        json.dumps(sub_kcs, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def test_canonical_177_bridges_count_and_kahn_dag() -> None:
    assert len(CROSS_SUBJECT_BRIDGE_SPECS) == 177
    assert len({s.bridge_id for s in CROSS_SUBJECT_BRIDGE_SPECS}) == 177

    by_src = Counter(s.source_subject for s in CROSS_SUBJECT_BRIDGE_SPECS)
    assert dict(by_src) == {
        "u_prob": 15,
        "h_bio": 24,
        "h_phys": 33,
        "j_phys": 19,
        "u_calc": 16,
        "j_chem": 14,
        "u_linalg": 9,
        "h_chem": 21,
        "h_math": 26,
    }
    assert by_src.get("j_math", 0) == 0

    topo_hard = check_bridge_topology(include_soft=False)
    assert topo_hard["ok"] is True
    assert topo_hard["total_edges"] == 177
    assert topo_hard["subject_cycles_hard"] == []
    assert topo_hard["sub_kc_cycles"] == []
    assert set(topo_hard["subject_order_hard"]) == set(CANONICAL_TEN_SUBJECTS)

    topo_all = check_bridge_topology(include_soft=True)
    assert topo_all["ok"] is True
    assert topo_all["subject_cycles_all"] == []
    assert topo_all["sub_kc_cycles"] == []
    assert set(topo_all["subject_order_all"]) == set(CANONICAL_TEN_SUBJECTS)

    # Synthetic cycle injection (j_math depends on u_prob) must be rejected by Kahn
    cyclic_edges = list(CROSS_SUBJECT_BRIDGE_SPECS) + [
        CrossSubjectBridgeRef(
            source_kc_id="j_math.u01.t01.s1",
            target_subject="u_prob",
            target_kc_id="u_prob.u01.t02.s1",
            relation="hard_prereq",
        )
    ]
    bad_topo = check_bridge_topology(cyclic_edges, include_soft=False)
    assert bad_topo["ok"] is False
    assert "j_math" in bad_topo["subject_cycles_hard"]
    assert "u_prob" in bad_topo["subject_cycles_hard"]


def test_split_v2_loader_bidirectional_aliases_and_v1_coexistence(tmp_path: Path) -> None:
    v2_dir = tmp_path / "atlas_v2"
    _write_v2_subject(
        v2_dir,
        subject_id="j_math",
        discipline_family="math",
        grade_band="junior_high",
        units=[
            {
                "unit_id": "j_math.u01",
                "module_id": "j_math.m1",
                "order": 1,
                "name_zh": "有理数基础",
                "topics": [
                    {
                        "topic_id": "j_math.u01.t11",
                        "unit_id": "j_math.u01",
                        "title_zh": "一元一次方程",
                        "sub_kc_ids": ["j_math.u01.t11.s2"],
                    }
                ],
            }
        ],
        sub_kcs=[
            {
                "sub_kc_id": "j_math.u01.t11.s2",
                "subject_id": "j_math",
                "unit_id": "j_math.u01",
                "topic_id": "j_math.u01.t11",
                "name_zh": "一元一次方程标准求解",
                "kp_type": "procedure",
                "tier": "A",
                "est_minutes": 6,
                "difficulty_tier": 2,
                "is_placement_anchor": True,
                "semester_order": 1,
                "legacy_v1_kc_ids": ["j_math.m3.k2"],
                "misconception_codes": ["jm_fraction_add_denom", "sign_inversion"],
                "verifier_binding": {"plugin": "math_school", "checker": "check_linear_eq"},
                "template_quality": "dedicated_verified",
            }
        ],
    )
    _write_v2_subject(
        v2_dir,
        subject_id="j_chem",
        discipline_family="chemistry",
        grade_band="junior_high",
        units=[
            {
                "unit_id": "j_chem.u05",
                "module_id": "j_chem.m5",
                "order": 5,
                "name_zh": "化学方程式",
                "topics": [
                    {
                        "topic_id": "j_chem.u05.t07",
                        "unit_id": "j_chem.u05",
                        "title_zh": "根据化学方程式计算",
                        "sub_kc_ids": ["j_chem.u05.t07.s2"],
                    }
                ],
            }
        ],
        sub_kcs=[
            {
                "sub_kc_id": "j_chem.u05.t07.s2",
                "subject_id": "j_chem",
                "unit_id": "j_chem.u05",
                "topic_id": "j_chem.u05.t07",
                "name_zh": "化学方程式计量比例计算",
                "kp_type": "procedure",
                "tier": "A",
                "est_minutes": 8,
                "difficulty_tier": 3,
                "semester_order": 5,
                "prerequisite_ids": ["j_math.u01.t11.s2"],
                "cross_subject_bridges": [
                    {
                        "source_kc_id": "j_chem.u05.t07.s2",
                        "target_subject": "j_math",
                        "target_kc_id": "j_math.u01.t11.s2",
                        "legacy_v1_hint": "j_math.m3.k2",
                        "relation": "hard_prereq",
                        "status": "resolved_v2",
                        "concept_zh": "一元一次方程求解",
                    }
                ],
                "misconception_codes": ["hc_atom_not_balanced", "hc_molar_mass_or_ratio_error"],
                "verifier_binding": {"plugin": "chemistry", "checker": "chemistry.check_jchem_equation"},
                "template_quality": "dedicated",
            }
        ],
    )

    # Default pure v2 singleton uses lazy subject loading & resolves legacy v1 aliases
    fresh_reg = AtlasRegistry()
    assert fresh_reg.schema_version == "stem_atlas_v2"
    assert fresh_reg.is_v2() is True
    assert fresh_reg._loaded_subjects == set()
    assert fresh_reg.get_subject("j_math").name_zh == "初中数学"
    assert fresh_reg._loaded_subjects == {"j_math"}
    assert fresh_reg.get_subject("j_chem").name_zh == "初中化学"
    assert fresh_reg._loaded_subjects == {"j_math", "j_chem"}
    assert fresh_reg.resolve_kc_id("j_math.m3.k2") in fresh_reg.resolve_v2_kc_ids("j_math.m3.k2")

    # Pure v2 split-directory loading
    v2_reg = AtlasRegistry(v2_root=v2_dir)
    assert v2_reg.is_v2() is True
    assert v2_reg.schema_version == "stem_atlas_v2"
    assert v2_reg.get_subject("j_chem").name_zh == "初中化学"
    assert v2_reg.get_subject_or_none("h_bio") is None

    # Cognition schema attribute compatibility
    kc_jc = v2_reg.get_kc("j_chem.u05.t07.s2")
    assert kc_jc.atlas_kc_id == "j_chem.u05.t07.s2"
    assert kc_jc.subject_id == "j_chem"
    assert kc_jc.kp_type == "procedure"
    assert kc_jc.prerequisite_ids == ["j_math.u01.t11.s2"]
    assert kc_jc.template_quality == "dedicated_verified"
    assert len(v2_reg.iter_kcs()) == 2

    # Bidirectional legacy_v1_kc_ids lookup
    assert v2_reg.resolve_v2_kc_ids("j_math.m3.k2") == ["j_math.u01.t11.s2"]
    assert v2_reg.resolve_v1_kc_ids("j_math.u01.t11.s2") == ["j_math.m3.k2"]
    assert v2_reg.get_kc_or_alias("j_math.m3.k2").atlas_kc_id == "j_math.u01.t11.s2"

    # Explicit single-file base fixture + v2 overlay keeps non-overlaid subjects + overlays v2 subjects
    base_v1_path = tmp_path / "mini_v1_base.json"
    base_v1_path.write_text(
        json.dumps(
            {
                "schema_version": "stem_atlas_v1",
                "default_symbol_bridges": {},
                "subjects": [
                    {
                        "subject_id": "u_prob",
                        "grade_band": "university",
                        "name_zh": "大学概率论与数理统计",
                        "name_en": "University Probability & Statistics",
                        "symbol_preset": "univ_prob",
                        "default_verifier_plugin": "u_prob",
                        "modules": [
                            {
                                "module_id": "u_prob.m1",
                                "order": 1,
                                "name_zh": "随机事件与概率",
                                "objective_zh": "理解概率公理",
                                "kc_ids": ["u_prob.m1.k1"],
                            }
                        ],
                    }
                ],
                "kcs": [
                    {
                        "atlas_kc_id": "u_prob.m1.k1",
                        "subject_id": "u_prob",
                        "module_id": "u_prob.m1",
                        "grade_band": "university",
                        "name_zh": "样本空间与随机事件",
                        "kp_type": "concept",
                        "est_minutes": 5,
                        "difficulty_tier": 2,
                        "prerequisite_ids": [],
                        "misconception_codes": ["sign_inversion", "formula_misapplied"],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    hybrid_reg = AtlasRegistry(atlas_path=base_v1_path, v2_root=v2_dir, hybrid=True)
    assert hybrid_reg.schema_version == "stem_atlas_v1+v2"
    assert hybrid_reg.get_subject_or_none("j_chem") is not None
    assert hybrid_reg.get_subject_or_none("u_prob") is not None
    assert hybrid_reg.get_kc_or_alias("j_math.m3.k2").atlas_kc_id == "j_math.u01.t11.s2"


def test_bridge_three_state_resolution_across_all_177_edges(tmp_path: Path) -> None:
    # Build synthetic legacy v1 fixture from legacy_v1_alias_map.json for fallback state verification
    alias_path = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "legacy_v1_alias_map.json"
    alias_data = json.loads(alias_path.read_text(encoding="utf-8"))
    v1_ids = sorted(alias_data["v1_to_v2"].keys())
    assert len(v1_ids) == 513

    by_subj: dict[str, list[str]] = {}
    for vid in v1_ids:
        by_subj.setdefault(vid.split(".", 1)[0], []).append(vid)

    synth_v1_path = tmp_path / "synth_v1.json"
    synth_v1_path.write_text(
        json.dumps(
            {
                "schema_version": "stem_atlas_v1",
                "default_symbol_bridges": {},
                "subjects": [
                    {
                        "subject_id": sid,
                        "grade_band": "high_school",
                        "name_zh": sid,
                        "name_en": sid,
                        "symbol_preset": "math_basic",
                        "default_verifier_plugin": "math_school",
                        "modules": [
                            {
                                "module_id": f"{sid}.m1",
                                "order": 1,
                                "name_zh": sid,
                                "objective_zh": sid,
                                "kc_ids": kids,
                            }
                        ],
                    }
                    for sid, kids in by_subj.items()
                ],
                "kcs": [
                    {
                        "atlas_kc_id": vid,
                        "subject_id": vid.split(".", 1)[0],
                        "module_id": f"{vid.split('.', 1)[0]}.m1",
                        "grade_band": "high_school",
                        "name_zh": vid,
                        "kp_type": "concept",
                        "est_minutes": 5,
                        "difficulty_tier": 2,
                        "prerequisite_ids": [],
                        "misconception_codes": ["sign_inversion", "formula_misapplied"],
                    }
                    for vid in v1_ids
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    v1_reg = AtlasRegistry(atlas_path=synth_v1_path)

    # Partial v2 registry containing only h_math.u08.t07.s2
    v2_dir = tmp_path / "partial_v2"
    _write_v2_subject(
        v2_dir,
        subject_id="h_math",
        discipline_family="math",
        grade_band="high_school",
        units=[
            {
                "unit_id": "h_math.u08",
                "module_id": "h_math.m10",
                "order": 8,
                "hs_term": 2,
                "name_zh": "概率",
                "topics": [],
            }
        ],
        sub_kcs=[
            {
                "sub_kc_id": "h_math.u08.t07.s2",
                "subject_id": "h_math",
                "unit_id": "h_math.u08",
                "topic_id": "h_math.u08.t07",
                "name_zh": "古典概型",
                "kp_type": "procedure",
                "tier": "A",
                "hs_term": 2,
                "legacy_v1_kc_ids": ["h_math.m10.k4"],
                "misconception_codes": ["hm_prob_overlap_double_count", "sign_inversion"],
            }
        ],
    )
    partial_v2 = AtlasRegistry(v2_root=v2_dir)

    report = resolve_all_bridges(v2_registry=partial_v2, v1_registry=v1_reg)
    assert report.total == 177
    assert report.resolved_v2_count >= 2  # UP-01 & HB-11 resolve to h_math.u08.t07.s2
    assert report.legacy_v1_fallback_count > 100  # existing v1 hints resolve via legacy v1 fixture
    assert report.pending_bridge_count >= 14  # j_chem + v2-only targets remain pending_bridge

    # Verify individual 3 states explicitly
    up01 = resolve_bridge_edge(CROSS_SUBJECT_BRIDGE_SPECS[0], v2_registry=partial_v2, v1_registry=v1_reg)
    assert up01.status == "resolved_v2"
    assert up01.target_kc_id == "h_math.u08.t07.s2"

    uc01_spec = next(s for s in CROSS_SUBJECT_BRIDGE_SPECS if s.bridge_id == "UC-01")
    uc01 = resolve_bridge_edge(uc01_spec, v2_registry=partial_v2, v1_registry=v1_reg)
    assert uc01.status == "legacy_v1_fallback"
    assert uc01.target_kc_id == "h_math.m2.k1"

    hb01_spec = next(s for s in CROSS_SUBJECT_BRIDGE_SPECS if s.bridge_id == "HB-01")
    hb01 = resolve_bridge_edge(hb01_spec, v2_registry=partial_v2, v1_registry=v1_reg)
    assert hb01.status == "pending_bridge"
    assert hb01.target_subject == "j_chem"

    # Production pure v2 registry resolves all 177/177 edges natively
    full_report = resolve_all_bridges(v2_registry=get_atlas_registry())
    assert full_report.total == 177
    assert full_report.resolved_v2_count == 177
    assert full_report.legacy_v1_fallback_count == 0
    assert full_report.pending_bridge_count == 0


def test_check_bridge_topology_rejects_tier_c_and_term_inversion(tmp_path: Path) -> None:
    v2_dir = tmp_path / "bad_v2"
    _write_v2_subject(
        v2_dir,
        subject_id="h_math",
        discipline_family="math",
        grade_band="high_school",
        units=[{"unit_id": "h_math.u14", "order": 14, "hs_term": 5, "name_zh": "计数"}],
        sub_kcs=[
            {
                "sub_kc_id": "h_math.u14.t01.s1",
                "subject_id": "h_math",
                "unit_id": "h_math.u14",
                "topic_id": "h_math.u14.t01",
                "name_zh": "计数原理",
                "kp_type": "concept",
                "tier": "C",  # Illegal Tier C target for hard_prereq!
                "hs_term": 5,
                "misconception_codes": ["sign_inversion", "formula_misapplied"],
            }
        ],
    )
    _write_v2_subject(
        v2_dir,
        subject_id="h_phys",
        discipline_family="physics",
        grade_band="high_school",
        units=[{"unit_id": "h_phys.u01", "order": 1, "hs_term": 1, "name_zh": "运动学"}],
        sub_kcs=[
            {
                "sub_kc_id": "h_phys.u01.t01.s1",
                "subject_id": "h_phys",
                "unit_id": "h_phys.u01",
                "topic_id": "h_phys.u01.t01",
                "name_zh": "运动学",
                "kp_type": "concept",
                "tier": "A",
                "hs_term": 1,
                "misconception_codes": ["sign_inversion", "formula_misapplied"],
            }
        ],
    )
    reg = AtlasRegistry(v2_root=v2_dir)
    bad_bridge = CrossSubjectBridgeRef(
        source_kc_id="h_phys.u01.t01.s1",
        target_subject="h_math",
        target_kc_id="h_math.u14.t01.s1",
        relation="hard_prereq",
    )
    res = check_bridge_topology([bad_bridge], registry=reg)
    assert res["ok"] is False
    assert res["tier_c_violations"]
    assert res["hs_term_violations"]
