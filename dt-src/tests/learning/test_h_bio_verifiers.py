"""Comprehensive standalone tests for h_bio v2 split-atlas, 25 biology verifiers, HB-B1..B9 edge cases, and 46+40 KC templates."""

from __future__ import annotations

import ast
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import random
import re

from deeptutor.learning.atlas.bridge_resolver import (
    CROSS_SUBJECT_BRIDGE_SPECS,
    check_bridge_topology,
    resolve_all_bridges,
)
from deeptutor.learning.atlas.diagnostic_templates import render_diagnostic_item
from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY
from deeptutor.learning.atlas.loader import get_atlas_registry
from deeptutor.learning.models import AtlasSubKcV2, CurriculumPlanV2
from deeptutor.services.practice.stem_verifiers import CHECKER_TO_PLUGIN
from deeptutor.services.practice.stem_verifiers.biology import (
    _CHECKER_ALIASES,
    _CHECKER_TO_CODE,
    BIOLOGY_CHECKER_NAMES,
    CANONICAL_25_BIO_CHECKERS,
    CODON_TABLE,
    count_multi_allele_genotypes,
    simulate_galvanometer,
    solve_allele_freq_from_counts,
    solve_division_counts,
    solve_epistasis_testcross,
    solve_hardy_weinberg_carrier,
    solve_mark_recapture,
    solve_microbe_count,
    solve_pcr_and_primer,
    solve_pedigree_cond_prob,
    solve_peptide_stoich,
    solve_plasmid_digest_and_gel,
    solve_punnett_fractions,
    solve_replication_and_isotope,
    solve_resp_liquid_drop,
    solve_selfing_vs_random,
    solve_trophic_energy,
    transcribe_dna_to_mrna,
    translate_mrna,
    verify_biology_answer,
    verify_biology_steps,
    verify_calvin_and_light_shift,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
ATLAS_HBIO_DIR = REPO_ROOT / "deeptutor" / "learning" / "atlas" / "subjects" / "h_bio"
BIOLOGY_PY = REPO_ROOT / "deeptutor" / "services" / "practice" / "stem_verifiers" / "biology.py"
HBIO_TEMPLATES_PY = REPO_ROOT / "deeptutor" / "learning" / "atlas" / "kc_templates" / "h_bio.py"
S2B_DIR = Path(r"D:\Lucern-Dev-Forge\gpu_runs\s2b_content_factory")

EXPECTED_KIT_V2_IDS = {
    "bio_photo_resp_v1",
    "bio_punnett_pedigree_v1",
    "bio_action_potential_v1",
    "bio_cell_division_sync_v1",
    "bio_dna_pcr_sim_v1",
    "bio_homeostasis_loop_v1",
    "bio_plasmid_digest_gel_v1",
    "bio_membrane_transport_enzyme_v1",
    "bio_population_ecosystem_flow_v1",
}

EXPECTED_REANCHORS_TO_C = {
    "h_bio.u02.t04.s3",
    "h_bio.u10.t02.s4",
    "h_bio.u11.t03.s3",
    "h_bio.u12.t01.s3",
}


def _load_hbio_split_atlas() -> tuple[CurriculumPlanV2, dict[str, dict], list[AtlasSubKcV2]]:
    plan_raw = json.loads((ATLAS_HBIO_DIR / "curriculum_plan.json").read_text(encoding="utf-8"))
    plan = CurriculumPlanV2.model_validate(plan_raw)
    unit_payloads: dict[str, dict] = {}
    sub_kcs: list[AtlasSubKcV2] = []
    for unit_idx in range(1, 13):
        rel = f"units/u{unit_idx:02d}.json"
        unit_path = ATLAS_HBIO_DIR / rel
        assert unit_path.exists(), f"Missing unit file {unit_path}"
        assert unit_path.stat().st_size < 61440, (
            f"{unit_path.name} exceeds 60 KB cap: {unit_path.stat().st_size} bytes"
        )
        u_raw = json.loads(unit_path.read_text(encoding="utf-8"))
        unit_payloads[rel] = u_raw
        for kc_raw in u_raw.get("sub_kcs", []):
            sub_kcs.append(AtlasSubKcV2.model_validate(kc_raw))
    return plan, unit_payloads, sub_kcs


# ---------------------------------------------------------------------------
# 1. Split-Atlas Structural, Schema, Registry & Cross-Subject Bridge Tests
# ---------------------------------------------------------------------------


def test_hbio_split_atlas_schema_counts_and_sizes() -> None:
    plan, _, sub_kcs = _load_hbio_split_atlas()
    assert plan.subject_id == "h_bio"
    assert len(plan.units) == 12
    assert sum(len(u.topics) for u in plan.units) == 115
    assert len(sub_kcs) == 379

    total_minutes = sum(kc.est_minutes for kc in sub_kcs)
    assert total_minutes == 2814
    assert round(total_minutes / 60.0, 2) == 46.90

    tier_counts = Counter(kc.tier for kc in sub_kcs)
    assert tier_counts == {"A": 164, "B": 147, "C": 68}

    anchors = [kc for kc in sub_kcs if kc.is_placement_anchor]
    assert len(anchors) == 32
    assert all(kc.tier == "A" for kc in anchors)
    anchor_units = {kc.sub_kc_id.split(".")[1] for kc in anchors}
    assert anchor_units == {f"u{i:02d}" for i in range(1, 13)}

    # Elective 3 (u11 + u12) complete
    u11_kcs = [kc for kc in sub_kcs if kc.sub_kc_id.startswith("h_bio.u11.")]
    u12_kcs = [kc for kc in sub_kcs if kc.sub_kc_id.startswith("h_bio.u12.")]
    assert len(u11_kcs) >= 25 and len(u12_kcs) >= 25

    # 53/53 legacy v1 aliases preserved across v2 Sub-KCs
    v1_aliases: list[str] = []
    for kc in sub_kcs:
        v1_aliases.extend(kc.legacy_v1_kc_ids)
    assert len(set(v1_aliases)) == 53
    assert all(alias.startswith("h_bio.m") for alias in v1_aliases)

    # 32/32 core experiments declared across units & 4 non-C -> C re-anchors enforced
    core_exps: list[str] = []
    for u in plan.units:
        core_exps.extend(u.mandatory_experiments)
    assert len(core_exps) == 32
    assert len(set(core_exps)) == 32

    kc_by_id = {kc.sub_kc_id: kc for kc in sub_kcs}
    for reanchor_id in EXPECTED_REANCHORS_TO_C:
        assert kc_by_id[reanchor_id].tier != "C"
        assert all(
            kc_by_id[p].tier != "C"
            for p in kc_by_id[reanchor_id].prerequisite_ids
            if p in kc_by_id
        )

    # template_quality split: 376 dedicated_verified + 3 generic
    tq_counts = Counter(kc.template_quality for kc in sub_kcs)
    assert tq_counts["dedicated_verified"] == 376
    assert tq_counts["generic"] == 3


def test_hbio_split_atlas_dag_misconceptions_checkers_and_visualizers() -> None:
    _, _, sub_kcs = _load_hbio_split_atlas()
    kc_by_id = {kc.sub_kc_id: kc for kc in sub_kcs}

    # Intra-subject prereqs: zero cycles, zero non-C -> C, zero hs_term inversion, zero physics/univ prereqs
    indeg: dict[str, int] = {kc.sub_kc_id: 0 for kc in sub_kcs}
    adj: dict[str, list[str]] = {kc.sub_kc_id: [] for kc in sub_kcs}
    for kc in sub_kcs:
        bridge_targets = {b.target_kc_id for b in kc.cross_subject_bridges}
        for pre in kc.prerequisite_ids:
            assert "_phys" not in pre and not pre.startswith("u_"), pre
            if not pre.startswith("h_bio."):
                assert pre in bridge_targets, f"Unexpected non-bridge external prereq: {kc.sub_kc_id} -> {pre}"
                continue
            assert pre in kc_by_id, f"Missing prereq {pre} for {kc.sub_kc_id}"
            assert not (kc.tier != "C" and kc_by_id[pre].tier == "C"), (
                f"non-C -> C violation: {kc.sub_kc_id} ({kc.tier}) depends on {pre} (C)"
            )
            if kc.hs_term is not None and kc_by_id[pre].hs_term is not None:
                assert kc_by_id[pre].hs_term <= kc.hs_term, (
                    f"hs_term inversion: {pre} ({kc_by_id[pre].hs_term}) > {kc.sub_kc_id} ({kc.hs_term})"
                )
            adj[pre].append(kc.sub_kc_id)
            indeg[kc.sub_kc_id] += 1

    queue = [k for k, d in indeg.items() if d == 0]
    visited = 0
    while queue:
        cur = queue.pop()
        visited += 1
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    assert visited == len(sub_kcs), "Cycle detected in h_bio intra-subject prereq DAG"

    # Misconceptions: only hb_*, zero up_*, all 110 used, non-universal reuse <= 19
    universal_5 = {
        "hb_concept_wording_causal_gap",
        "hb_exp_conclusion_overreach",
        "hb_graph_axis_unit_misread",
        "hb_control_var_multi_change",
        "hb_blank_vs_mutual_control_err",
    }
    hb_counts: Counter[str] = Counter()
    checkers_used: set[str] = set()
    viz_ids: set[str] = set()

    for kc in sub_kcs:
        assert 2 <= len(kc.misconception_codes) <= 4
        for mc in kc.misconception_codes:
            assert mc.startswith("hb_"), f"Non-hb code in h_bio: {mc}"
            assert not mc.startswith("up_"), f"up_* leaked into h_bio: {mc}"
            hb_counts[mc] += 1

        vb = kc.verifier_binding or {}
        checker = vb.get("checker")
        assert checker in CANONICAL_25_BIO_CHECKERS, f"Non-canonical checker on {kc.sub_kc_id}: {checker}"
        assert checker in BIOLOGY_CHECKER_NAMES
        checkers_used.add(checker)

        if kc.visualizer_binding:
            tid = kc.visualizer_binding.get("template_id")
            if tid:
                viz_ids.add(tid)

    assert len(hb_counts) == 110
    non_univ_max = max(cnt for code, cnt in hb_counts.items() if code not in universal_5)
    assert non_univ_max <= 19
    assert len(checkers_used) == 25
    assert viz_ids == EXPECTED_KIT_V2_IDS

    if S2B_DIR.exists():
        misc_v2 = json.loads((S2B_DIR / "ten_subject_misconceptions_v2.json").read_text(encoding="utf-8"))
        raw_rows = misc_v2.get("misconceptions", []) if isinstance(misc_v2, dict) else misc_v2
        s2b_hb = {
            row["code"]
            for row in raw_rows
            if isinstance(row, dict) and str(row.get("code", "")).startswith("hb_")
        }
        if not s2b_hb and isinstance(misc_v2, dict):
            s2b_hb = {k for k in misc_v2 if str(k).startswith("hb_")}
        assert set(hb_counts.keys()) == s2b_hb


def test_hbio_registry_and_24_cross_subject_bridges() -> None:
    registry = get_atlas_registry()
    hbio_kcs = registry.iter_subject_kcs("h_bio")
    assert len(hbio_kcs) == 379

    topo = check_bridge_topology(registry=registry)
    assert topo["ok"] is True, topo
    assert topo["tier_c_violations"] == []
    assert topo["hs_term_violations"] == []

    hb_specs = [sp for sp in CROSS_SUBJECT_BRIDGE_SPECS if sp.bridge_id.startswith("HB-")]
    assert len(hb_specs) == 24
    bridge_report = resolve_all_bridges(v2_registry=registry)
    assert bridge_report.pending_bridge_count == 0
    hb_refs = [ref for ref in bridge_report.refs if ref.source_kc_id.startswith("h_bio.")]
    assert len(hb_refs) == 24
    for rep in hb_refs:
        assert rep.status in {"resolved_v2", "legacy_v1_fallback"}, rep
        assert "_phys" not in rep.target_kc_id and not rep.target_kc_id.startswith("u_")


# ---------------------------------------------------------------------------
# 2. biology.py Boundary A AST Isolation & Auto-Registration Tests
# ---------------------------------------------------------------------------


def test_biology_boundary_a_ast_and_registration() -> None:
    src = BIOLOGY_PY.read_text(encoding="utf-8")
    tree = ast.parse(src)

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                assert alias.name != "latex_to_python_expr", "Boundary A violated: imported latex_to_python_expr"
        elif isinstance(node, ast.Name):
            assert node.id != "latex_to_python_expr", "Boundary A violated: referenced latex_to_python_expr"
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                assert node.func.id not in {"eval", "exec"}, f"Unsafe call {node.func.id}() forbidden"
            if (
                (isinstance(node.func, ast.Name) and node.func.id == "normalize_colloquial_math")
                or (isinstance(node.func, ast.Attribute) and node.func.attr == "normalize_colloquial_math")
            ):
                kw_map = {kw.arg: kw.value for kw in node.keywords}
                assert "math_scripts" in kw_map, "normalize_colloquial_math must explicitly set math_scripts=False"
                assert isinstance(kw_map["math_scripts"], ast.Constant) and kw_map["math_scripts"].value is False

    assert len(CANONICAL_25_BIO_CHECKERS) == 25
    assert len(_CHECKER_ALIASES) == 22
    assert len(BIOLOGY_CHECKER_NAMES) == 47
    assert set(CANONICAL_25_BIO_CHECKERS) | set(_CHECKER_ALIASES) == set(BIOLOGY_CHECKER_NAMES)
    assert set(_CHECKER_TO_CODE) == set(BIOLOGY_CHECKER_NAMES)
    for name in BIOLOGY_CHECKER_NAMES:
        assert CHECKER_TO_PLUGIN.get(name) == "biology", f"{name} not auto-registered in CHECKER_TO_PLUGIN"


# ---------------------------------------------------------------------------
# 3. HB-B1..B9 Adversarial Bugfix Regressions
# ---------------------------------------------------------------------------


def test_hb_b1_strand_katex_antiparallel_polarity_and_t_u_gate() -> None:
    # KaTeX-wrapped antiparallel equivalence: 5'-AUGCCU-3' == 3'-UCCGUA-5'
    r_ok = verify_biology_answer(
        r"$5'-\text{AUGCCU}-3'$",
        "3'-UCCGUA-5'",
        checker="check_base_pairing",
    )
    assert r_ok is not None and r_ok.passed

    # Wrong polarity (reversed string without reversing direction markers) -> hb_strand_dir_unreversed
    r_rev = verify_biology_answer(
        "5'-AUGCCU-3'",
        "5'-UCCGUA-3'",
        checker="check_base_pairing",
    )
    assert r_rev is not None and not r_rev.passed
    assert r_rev.details.get("misconception_code") == "hb_strand_dir_unreversed"

    # Thymine T written in RNA strand -> hb_dna_base_pair_swap
    r_tu = verify_biology_answer(
        "5'-AUGCCU-3'",
        "5'-AUGCCT-3'",
        checker="check_base_pairing",
    )
    assert r_tu is not None and not r_tu.passed
    assert r_tu.details.get("misconception_code") == "hb_dna_base_pair_swap"

    # Uracil U written in DNA strand -> hb_dna_base_pair_swap
    r_ut = verify_biology_answer(
        "5'-ATGCCT-3'",
        "5'-AUGCCT-3'",
        checker="check_base_pairing",
    )
    assert r_ut is not None and not r_ut.passed
    assert r_ut.details.get("misconception_code") == "hb_dna_base_pair_swap"


def test_hb_b2_lethal_locus_safe_and_asymmetric_gamete_viability() -> None:
    # Single-locus AA lethality must kill AA** (4/16) without touching Aabb (2/16)
    surv_aa = solve_punnett_fractions("AaBb", "AaBb", lethal_genotypes={"AA"})
    assert sum(surv_aa.values()) == Fraction(1)
    assert surv_aa["AaBB"] == Fraction(2, 12)
    assert surv_aa["AaBb"] == Fraction(4, 12)
    assert surv_aa["Aabb"] == Fraction(2, 12)
    assert surv_aa["aaBb"] == Fraction(2, 12)
    assert "AABB" not in surv_aa and "AAbb" not in surv_aa

    # Asymmetric pollen viability: 50% lethality of A male gametes in Aa x Aa
    asym = solve_punnett_fractions("Aa", "Aa", gamete_viability_male={"A": Fraction(1, 2), "a": Fraction(1)})
    assert asym["AA"] == Fraction(1, 6)
    assert asym["Aa"] == Fraction(1, 2)
    assert asym["aa"] == Fraction(1, 3)


def test_hb_b3_wildcard_sets_unordered_crosses_and_epistasis() -> None:
    r_set = verify_biology_answer("aaB_, A_bb", "A_bb 和 aaB_", checker="check_epistasis_and_linkage")
    assert r_set is not None and r_set.passed

    r_cross = verify_biology_answer("Aabb × AaBb", "AaBb × Aabb", checker="check_epistasis_and_linkage")
    assert r_cross is not None and r_cross.passed

    r_epi = verify_biology_answer("9:7", "9/16", checker="check_epistasis_and_linkage")
    assert r_epi is not None and not r_epi.passed
    assert r_epi.details.get("misconception_code") == "hb_epistasis_9331_testcross_err"

    epi_info = solve_epistasis_testcross((9, 6, 1))
    assert epi_info["testcross_ratio"] == "1:2:1"


def test_hb_b4_zw_and_xy_homolog_sex_linked_genotypes() -> None:
    r_zw = verify_biology_answer("WZ^B", "Z^BW", checker="check_pedigree_mode")
    assert r_zw is not None and r_zw.passed

    r_xy = verify_biology_answer("Y^BX^b", "X^bY^B", checker="check_pedigree_mode")
    assert r_xy is not None and r_xy.passed

    r_flip = verify_biology_answer("Z^BW", "Z^bZ^B", checker="check_pedigree_mode")
    assert r_flip is not None and not r_flip.passed
    assert r_flip.details.get("misconception_code") == "hb_sex_linked_pedigree"


def test_hb_b5_translate_mrna_stops_at_stop_codon() -> None:
    assert CODON_TABLE["AUG"] == "Met"
    assert CODON_TABLE["UAA"] == "STOP"
    peptide = translate_mrna("5'-AUGUUUUGGUAAGGC-3'")
    assert peptide == ["Met", "Phe", "Trp"]

    r_ok = verify_biology_answer("Met-Phe-Trp", "Met-Phe-Trp", checker="check_translation")
    assert r_ok is not None and r_ok.passed

    r_readthrough = verify_biology_answer("Met-Phe-Trp", "Met-Phe-Trp-Gly", checker="check_translation")
    assert r_readthrough is not None and not r_readthrough.passed
    assert r_readthrough.details.get("misconception_code") == "hb_transcription_codon_mix"


def test_hb_b6_pedigree_mode_action_potential_and_rubric_negation() -> None:
    r_ar = verify_biology_answer("常染色体隐性", "AR", checker="check_pedigree_mode")
    assert r_ar is not None and r_ar.passed

    r_multi = verify_biology_answer("常染色体隐性, 伴X隐性", "伴X隐性或常染色体隐性", checker="check_pedigree_mode")
    assert r_multi is not None and r_multi.passed

    r_sex_err = verify_biology_answer("常染色体隐性", "伴Y遗传", checker="check_pedigree_mode")
    assert r_sex_err is not None and not r_sex_err.passed
    assert r_sex_err.details.get("misconception_code") == "hb_sex_linked_pedigree"

    r_pol = verify_biology_answer("内正外负", "膜内正电位膜外负电位", checker="check_action_potential")
    assert r_pol is not None and r_pol.passed

    r_galv = verify_biology_answer("两次相反", "发生两次方向相反的偏转", checker="check_galvanometer_deflection")
    assert r_galv is not None and r_galv.passed

    r_ap_bad = verify_biology_answer("Na+内流", "Na+外流", checker="check_action_potential")
    assert r_ap_bad is not None and not r_ap_bad.passed
    assert r_ap_bad.details.get("misconception_code") == "hb_action_potential_ion"

    # Negation guard on check_concept_rubric ("不消耗ATP" vs "消耗ATP")
    r_neg = verify_biology_answer(
        "顺浓度梯度协助扩散，不消耗ATP",
        "消耗ATP的主动运输",
        checker="check_concept_rubric",
    )
    assert r_neg is not None and not r_neg.passed


def test_hb_b7_ratios_scientific_notation_and_intervals() -> None:
    r_ratio = verify_biology_answer("2Aa:1aa", "2/3 Aa : 1/3 aa", checker="check_lethal_renorm")
    assert r_ratio is not None and r_ratio.passed

    r_sci = verify_biology_answer("1.5e7", r"$1.5\times 10^7$", checker="check_microbe_dilution_count")
    assert r_sci is not None and r_sci.passed

    r_int = verify_biology_answer("10%~20%", "[10%, 20%]", checker="check_trophic_energy_bounds")
    assert r_int is not None and r_int.passed


def test_hb_b8_step_level_grading_without_chansheng_gate() -> None:
    # Step answers without keyword "产生" and with LaTeX power 2^{3} must NOT false-trigger
    res_ok = verify_biology_steps(
        steps=["DNA半保留复制3代后共2^{3}=8个DNA分子", "含15N的DNA占2/8=1/4"],
        question="DNA 半保留复制 3 轮计算",
        checker="check_semiconserv_rep",
    )
    assert res_ok is None

    # Action potential step with "Na+外流" without the old "产生" gate MUST catch error
    res_ap = verify_biology_steps(
        steps=["动作电位时Na+外流导致去极化"],
        question="神经冲动膜电位变化",
        checker="check_action_potential",
    )
    assert res_ap is not None and res_ap["all_valid"] is False
    assert res_ap["misconception_code"] == "hb_action_potential_ion"

    # Replication confusion 2*3 without 2^{3} catches error
    res_rep = verify_biology_steps(
        steps=["半保留复制3代共有2*3=6个DNA分子"],
        question="DNA 半保留复制 3 代",
        checker="check_semiconserv_rep",
    )
    assert res_rep is not None and res_rep["all_valid"] is False
    assert res_rep["misconception_code"] == "hb_semiconserv_ratio"


def test_hb_b9_m8_k1_zero_floor_truncation_over_50_seeds() -> None:
    fn = KC_TEMPLATE_REGISTRY["h_bio.m8.k1"]
    seen_stems: set[str] = set()
    unseen_stems: set[str] = set()
    for seed in range(50):
        spec_s = fn(random.Random(seed), unseen=False)
        spec_u = fn(random.Random(seed), unseen=True)
        seen_stems.add(spec_s.stem_zh)
        unseen_stems.add(spec_u.stem_zh)
        nums_s = [int(x) for x in re.findall(r"\$(\d+)\$", spec_s.stem_zh)]
        assert len(nums_s) == 3
        m_cap, n_recap, m_marked = nums_s
        assert (m_cap * n_recap) % m_marked == 0
        exact_n = (m_cap * n_recap) // m_marked
        assert f"${exact_n}$" in spec_s.correct_zh
        assert len({spec_s.correct_zh, *(d[0] for d in spec_s.distractors)}) == 4
        assert len({spec_u.correct_zh, *(d[0] for d in spec_u.distractors)}) == 4
    assert seen_stems.isdisjoint(unseen_stems)


# ---------------------------------------------------------------------------
# 4. All 25 Canonical Checkers & Public Solvers Coverage
# ---------------------------------------------------------------------------


def test_all_25_canonical_checkers_positive_and_negative() -> None:
    cases = [
        ("check_action_potential", "Na+内流", "Na+协助扩散内流", "Na+外流"),
        ("check_base_pairing", "5'-AUGCCU-3'", "3'-UCCGUA-5'", "5'-UCCGUA-3'"),
        ("check_calvin_and_light_shift", "上升, 下降", "升高，降低", "下降, 上升"),
        ("check_concept_rubric", "酶能降低化学反应活化能", "酶能降低化学反应活化能", "酶不能降低活化能"),
        ("check_division_counts", "92", "92", "46"),
        ("check_double_digest_electrophoresis", "4000, 1500", "4000 bp、1500 bp", "5500, 1500"),
        ("check_epistasis_and_linkage", "9:7", "9:7", "9:3:3:1"),
        ("check_free_dntp_and_isotope", "700", "700", "1400"),
        ("check_galvanometer_deflection", "两次相反", "发生两次方向相反的偏转", "1次"),
        ("check_hardy_weinberg", "2/11", "2/11", "1/10"),
        ("check_lethal_renorm", "2Aa:1aa", "2/3 Aa : 1/3 aa", "1AA:2Aa:1aa"),
        ("check_logistic_k_half", "400", "400", "800"),
        ("check_mark_recapture", "200", "200", "150"),
        ("check_microbe_dilution_count", "1.5e7", r"$1.5\times 10^7$", "1.5e6"),
        ("check_net_gross_photo", "12", "12 mg/h", "6"),
        ("check_pcr_cycles_and_primer", "5'-GAATTC-3'", "5'-GAATTC-3'", "3'-GAATTC-5'"),
        ("check_pedigree_cond_prob", "1/3", "1/3", "1/4"),
        ("check_pedigree_mode", "常染色体显性", "AD", "伴X隐性"),
        ("check_peptide_stoich", "198", "198", "199"),
        ("check_resp_liquid_drop", "3:1", "6:2", "1:1"),
        ("check_respiration_ratio", "4:3", "8:6", "1:1"),
        ("check_selfing_vs_random", "1AA:2Aa:1aa", "1/4 AA : 1/2 Aa : 1/4 aa", "1AA:1Aa"),
        ("check_semiconserv_rep", "1/4", "25%", "50%"),
        ("check_trophic_energy_bounds", "10%~20%", "[10%, 20%]", "[5%, 10%]"),
        ("check_two_trait_prob", "5/12", "5/12", "7/12"),
    ]
    checked = {c[0] for c in cases}
    assert checked == set(CANONICAL_25_BIO_CHECKERS)

    for checker, expected, good, bad in cases:
        r_good = verify_biology_answer(expected, good, checker=checker)
        r_bad = verify_biology_answer(expected, bad, checker=checker)
        assert r_good is not None and r_good.passed, (checker, good, r_good)
        assert r_bad is not None and not r_bad.passed, (checker, bad, r_bad)


def test_public_solvers_adversarial_edge_cases() -> None:
    pep = solve_peptide_stoich(100, 2, cyclic=False, disulfide=3, r_n=4, r_o=5, r_h=6, include_stop_codon=True)
    assert pep["bonds"] == 98 and pep["mrna_min"] == 303

    # Resp drop O2==0 pure anaerobic & RQ<1 lipid
    anaer = solve_resp_liquid_drop(Fraction(0), Fraction(4), Fraction(0))
    assert anaer["co2"] == Fraction(4) and anaer["o2"] == Fraction(0) and anaer["pure_anaerobic"] is True
    lipid = solve_resp_liquid_drop(Fraction(10), Fraction(-3), Fraction(0), substrate="lipid")
    assert lipid["rq"] == Fraction(7, 10) < 1 and lipid["lipid_dominant"] is True

    # Calvin light_off shift & light curve shift
    assert verify_calvin_and_light_shift("light_off", {"C3": "up", "C5": "down", "ATP": "down"}).passed
    assert verify_calvin_and_light_shift("mg_def", {"comp_shift": "right", "sat_shift": "down_left"}).passed

    # Selfing vs random mating
    s_gen, r_gen = solve_selfing_vs_random({"AA": Fraction(1, 4), "Aa": Fraction(1, 2), "aa": Fraction(1, 4)})
    assert s_gen["Aa"] == Fraction(1, 4) and r_gen["Aa"] == Fraction(1, 2)

    assert count_multi_allele_genotypes(4, self_incompat=True) == 6
    assert solve_hardy_weinberg_carrier(Fraction(1, 9)) == Fraction(1, 5)
    af = solve_allele_freq_from_counts(49, 42, 9)
    assert af["p"] == Fraction(7, 10) and af["q"] == Fraction(3, 10)

    div = solve_division_counts(46, "mitosis", "anaphase")
    assert div["chromosomes"] == 92 and div["nuclear_dna"] == 92 and div["chromatids"] == 0

    rep_sc = solve_replication_and_isotope(2, 200, bp_len=1000, gc_pct=Fraction(40, 100), meiosis_after=True, count_scope="single_cell_4")
    rep_all = solve_replication_and_isotope(2, 200, bp_len=1000, gc_pct=Fraction(40, 100), meiosis_after=True, count_scope="all_8")
    assert rep_sc["h_bonds"] == 2400 and rep_sc["dntp_total"] == 600
    assert rep_sc["labeled_cell_range"] == [2, 4] and rep_all["labeled_cell_range"] == [4, 8]

    galv = simulate_galvanometer((10, 40), stim_pos=5, synapses=[(25, "R")], electrode_mode="both_outer")
    assert galv["deflections"] == 2 and galv["directions"] == ["左", "右"]
    galv_blk = simulate_galvanometer((10, 40), stim_pos=50, synapses=[(25, "R")], electrode_mode="both_outer")
    assert galv_blk["deflections"] == 1

    eff = solve_trophic_energy(Fraction(200), Fraction(50), Fraction(90), chain_links=2, direction="up", mode="max")
    assert eff == Fraction(150) * Fraction(1, 25)

    pcr_long = solve_pcr_and_primer(4, n0=1, template_mode="long_genomic")
    pcr_exact = solve_pcr_and_primer(4, n0=1, template_mode="exact_target")
    assert pcr_long["target_len"] == 8 and pcr_exact["target_len"] == 16
    pcr_bad_site = solve_pcr_and_primer(3, enzyme_site_5="3'-GAATTC")
    assert pcr_bad_site["site_placement_valid"] is False

    gel = solve_plasmid_digest_and_gel(
        4000, {"HindIII": [1500], "BamHI": [1800]}, 900, ["HindIII", "BamHI"],
        {"AmpR": (1000, 1450), "TetR": (1650, 2200)},
        enzyme_overhangs={"HindIII": "AGCT", "BamHI": "GATC"}, ori_range=(0, 600),
    )
    assert gel["valid_double_digest"] and gel["surviving_markers"]["AmpR"] is True and gel["recomb_bands_desc"] == [4600]

    assert solve_pedigree_cond_prob({"Aa": Fraction(1)}, {"Aa": Fraction(1)}, "autosomal_rec", "affected_boy") == Fraction(1, 8)
    assert solve_pedigree_cond_prob({"Aa": Fraction(1)}, {"Aa": Fraction(1)}, "autosomal_rec", "boy_affected") == Fraction(1, 4)
    assert solve_pedigree_cond_prob({"X^AX^a": Fraction(1)}, {"X^AY": Fraction(1)}, "x_rec", "boy_affected") == Fraction(1, 2)
    assert solve_pedigree_cond_prob({"X^AX^a": Fraction(1)}, {"X^AY": Fraction(1)}, "x_rec", "affected_boy") == Fraction(1, 4)

    mr = solve_mark_recapture(40, 30, 10, bias_event="tag_loss")
    assert mr["estimate"] == Fraction(120) and mr["is_exact_int"] and mr["bias"] == "overestimate"
    assert transcribe_dna_to_mrna("3'-TACCGT-5'") == "AUGGCA"


# ---------------------------------------------------------------------------
# 5. All 46 h_bio.u* + 40 h_bio.m* KC Templates Hygiene & Rendering
# ---------------------------------------------------------------------------


def _cjk_bigrams(text: str) -> set[str]:
    chars = [ch for ch in text if "\u4e00" <= ch <= "\u9fff"]
    return {chars[i] + chars[i + 1] for i in range(len(chars) - 1)}


def test_hbio_templates_40m_plus_46u_hygiene_and_alignment() -> None:
    _, _, sub_kcs = _load_hbio_split_atlas()
    kc_by_id = {kc.sub_kc_id: kc for kc in sub_kcs}

    m_keys = [k for k in KC_TEMPLATE_REGISTRY if k.startswith("h_bio.m")]
    u_keys = [k for k in KC_TEMPLATE_REGISTRY if k.startswith("h_bio.u")]
    assert len(m_keys) == 40
    assert len(u_keys) == 46

    valid_hb_codes = {mc for kc in sub_kcs for mc in kc.misconception_codes}
    assert len(valid_hb_codes) == 110

    # All 46 h_bio.u* keys use 46 distinct callables and match real v2 Sub-KCs
    fns = {KC_TEMPLATE_REGISTRY[k] for k in u_keys}
    assert len(fns) == 46
    for k in u_keys:
        assert k in kc_by_id, f"Template key {k} missing from v2 split-atlas"

    # AST scan: zero literal "{{" in non-f-strings inside kc_templates/h_bio.py
    src = HBIO_TEMPLATES_PY.read_text(encoding="utf-8")
    tree = ast.parse(src)
    parent_map = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if not isinstance(parent_map.get(node), ast.JoinedStr):
                assert "{{" not in node.value and "}}" not in node.value, f"Literal brace in non-f-string: {node.value}"

    # Render all 46 h_bio.u* across seeds 0..14
    for kid in u_keys:
        fn = KC_TEMPLATE_REGISTRY[kid]
        seen_stems_zh: set[str] = set()
        unseen_stems_zh: set[str] = set()
        seen_stems_en: set[str] = set()
        unseen_stems_en: set[str] = set()

        for seed in range(15):
            for is_unseen in (False, True):
                spec = fn(random.Random(seed), unseen=is_unseen)
                if is_unseen:
                    unseen_stems_zh.add(spec.stem_zh)
                    unseen_stems_en.add(spec.stem_en)
                else:
                    seen_stems_zh.add(spec.stem_zh)
                    seen_stems_en.add(spec.stem_en)

                opts_zh = [spec.correct_zh, *(d[0] for d in spec.distractors)]
                opts_en = [spec.correct_en, *(d[1] for d in spec.distractors)]
                misc_codes = tuple(d[2] for d in spec.distractors)
                assert len(set(opts_zh)) == 4, (kid, seed, is_unseen, opts_zh)
                assert len(set(opts_en)) == 4, (kid, seed, is_unseen, opts_en)
                assert len(misc_codes) == 3 and len(set(misc_codes)) == 3
                assert all(c in valid_hb_codes for c in misc_codes), (kid, misc_codes)
                assert len(spec.steps_zh) == 3 and all(bool(s.strip()) for s in spec.steps_zh)

                for txt in (spec.stem_zh, spec.stem_en, *opts_zh, *opts_en, spec.explanation_zh, spec.explanation_en, *spec.steps_zh):
                    assert txt.count("$") % 2 == 0, (kid, txt)
                    assert "**" not in txt, (kid, txt)
                    assert "不对" not in txt and "等等" not in txt, (kid, txt)
                    assert "always" not in txt.lower(), (kid, txt)

                kc_bg = _cjk_bigrams(kc_by_id[kid].name_zh)
                spec_bg = _cjk_bigrams(spec.stem_zh + spec.correct_zh + spec.explanation_zh)
                assert kc_bg & spec_bg, f"Zero CJK bigram overlap on {kid}"

        assert seen_stems_zh.isdisjoint(unseen_stems_zh), f"ZH stem collision unseen/seen on {kid}"
        assert seen_stems_en.isdisjoint(unseen_stems_en), f"EN stem collision unseen/seen on {kid}"

        item = render_diagnostic_item(kid, seed=7)
        assert item.template_quality == "dedicated"


# ---------------------------------------------------------------------------
# 6. Iteration 2 Adversarial Regressions (Action Potential, Steps, Units, Ratios, Collisions)
# ---------------------------------------------------------------------------


def test_iter2_action_potential_katex_partial_compound_and_template_distractors() -> None:
    # 1. KaTeX ion notation must not be bypassed
    r_na_k = verify_biology_answer(r"$\text{Na}^+$内流", "K+内流", checker="check_action_potential")
    assert r_na_k is not None and not r_na_k.passed

    r_k_na = verify_biology_answer(r"$\text{K}^+$外流", "Na+外流", checker="check_action_potential")
    assert r_k_na is not None and not r_k_na.passed

    # 2. Partial answer omitting required ion must fail
    r_partial = verify_biology_answer("Na+内流", "内流", checker="check_action_potential")
    assert r_partial is not None and not r_partial.passed

    # 3. Compound resting/action swap must fail, while reordered equivalent passes
    r_swap = verify_biology_answer(
        "静息电位由K+外流维持，动作电位由Na+内流引起",
        "静息电位由Na+内流维持，动作电位由K+外流引起",
        checker="check_action_potential",
    )
    assert r_swap is not None and not r_swap.passed

    r_reord = verify_biology_answer(
        "静息电位由K+外流维持，动作电位由Na+内流引起",
        "动作电位由Na+内流引起，静息电位由K+外流维持",
        checker="check_action_potential",
    )
    assert r_reord is not None and r_reord.passed

    # 4. Concentration-vs-peak contradiction must fail
    r_peak = verify_biology_answer(
        "动作电位峰值升高",
        "Na+浓度升高导致峰值降低",
        checker="check_action_potential",
    )
    assert r_peak is not None and not r_peak.passed

    # 5. Production template h_bio.u08.t04.s1 & h_bio.m7.k2 distractors must all fail vs correct option
    for kid in ("h_bio.u08.t04.s1", "h_bio.m7.k2"):
        fn = KC_TEMPLATE_REGISTRY[kid]
        for seed in range(10):
            for is_unseen in (False, True):
                spec = fn(random.Random(seed), unseen=is_unseen)
                for dist_zh, _, _ in spec.distractors:
                    res = verify_biology_answer(
                        spec.correct_zh,
                        dist_zh,
                        checker="check_action_potential",
                        answer_type="choice",
                    )
                    assert res is not None and not res.passed, (kid, seed, is_unseen, dist_zh)


def test_iter2_verify_biology_steps_unicode_katex_photo_and_mark_recapture() -> None:
    for st, q, exp_code in [
        (["动作电位时Na⁺外流"], "神经调节", "hb_action_potential_ion"),
        ([r"动作电位时 $\text{Na}^+$ 外流"], "动作电位", "hb_action_potential_ion"),
        (["静息电位时Na⁺内流"], "神经调节", "hb_action_potential_ion"),
        (["总光合速率 = 净光合速率 - 呼吸速率"], "光合作用", "hb_net_vs_gross_photo"),
        (["总光合量 = 净光合量 - 呼吸量"], "光合作用", "hb_net_vs_gross_photo"),
        ([r"$m$ 偏小导致 $N$ 偏小"], "标记重捕", "hb_mark_recapture_bias"),
        ([r"$m$ 偏小导致 $N$ 偏小"], "", "hb_mark_recapture_bias"),
    ]:
        res = verify_biology_steps(st, question=q)
        assert res is not None and res["all_valid"] is False
        assert res["misconception_code"] == exp_code, (st, q, res)

    assert verify_biology_steps(["动作电位由Na⁺内流引起"], question="神经调节") is None
    assert verify_biology_steps(["总光合速率 = 净光合速率 + 呼吸速率"], question="光合作用") is None
    assert verify_biology_steps(["some unparseable gibberish ???"], question="h_bio") is None


def test_iter2_frac_labeled_ratios_units_calvin_pcr_and_plasmid_promoter() -> None:
    # \frac / \text inside labeled ratios
    r_frac1 = verify_biology_answer(r"$\frac{2}{3} Aa : \frac{1}{3} aa$", "2Aa:1aa", checker="check_lethal_renorm")
    assert r_frac1 is not None and r_frac1.passed
    r_frac2 = verify_biology_answer(
        "2/3 Aa : 1/3 aa",
        r"$\frac{2}{3}\text{ Aa} : \frac{1}{3}\text{ aa}$",
        checker="check_lethal_renorm",
    )
    assert r_frac2 is not None and r_frac2.passed

    # Biology unit suffixes before scientific notation & integer counts
    for exp, ans, chk in [
        ("1.5e7", r"$1.5\times 10^7\text{ 个/mL}$", "check_microbe_dilution_count"),
        ("15000000", "15000000 个/mL", "check_microbe_dilution_count"),
        ("1.5e7", "1.5e7 CFU/mL", "check_microbe_dilution_count"),
        ("200", "200 只", "check_mark_recapture"),
    ]:
        r_u = verify_biology_answer(exp, ans, checker=chk)
        assert r_u is not None and r_u.passed, (exp, ans, chk, r_u)

    # Calvin species-prefixed multi-clause shifts
    r_cal_ok = verify_biology_answer("C3上升，C5下降", "C3升高，C5降低", checker="check_calvin_and_light_shift")
    assert r_cal_ok is not None and r_cal_ok.passed
    r_cal_swap = verify_biology_answer("C3上升，C5下降", "C5上升，C3下降", checker="check_calvin_and_light_shift")
    assert r_cal_swap is not None and not r_cal_swap.passed
    # Numbered multi-subquestion compound choices must not falsely pass on a single shared shift word
    r_cal_compound_bad = verify_biology_answer(
        "①负值　②较低　③右移", "①正值　②较高　③右移", checker="check_calvin_and_light_shift"
    )
    assert r_cal_compound_bad is not None and not r_cal_compound_bad.passed
    r_cal_compound_ok = verify_biology_answer(
        "①负值　②较低　③右移", "①负值　②较低　③右移", checker="check_calvin_and_light_shift"
    )
    assert r_cal_compound_ok is not None and r_cal_compound_ok.passed

    # solve_pcr_and_primer trailing 3' placement
    assert solve_pcr_and_primer(3, enzyme_site_5="GAATTC-3'")["site_placement_valid"] is False
    assert solve_pcr_and_primer(3, enzyme_site_5="5'-GAATTC")["site_placement_valid"] is True

    # solve_plasmid_digest_and_gel promoter_pos inside excised fragment vs backbone vs cut site
    gel_excised = solve_plasmid_digest_and_gel(
        4000,
        {"HindIII": [1500], "BamHI": [1800]},
        900,
        ["HindIII", "BamHI"],
        {"AmpR": (1000, 1450)},
        ori_range=(0, 600),
        promoter_pos=1650,
    )
    assert gel_excised["forward_orientation_ok"] is False

    gel_cut = solve_plasmid_digest_and_gel(
        4000,
        {"HindIII": [1500], "BamHI": [1800]},
        900,
        ["HindIII", "BamHI"],
        {"AmpR": (1000, 1450)},
        ori_range=(0, 600),
        promoter_pos=1500,
    )
    assert gel_cut["forward_orientation_ok"] is False

    gel_backbone = solve_plasmid_digest_and_gel(
        4000,
        {"HindIII": [1500], "BamHI": [1800]},
        900,
        ["HindIII", "BamHI"],
        {"AmpR": (1000, 1450)},
        ori_range=(0, 600),
        promoter_pos=1400,
    )
    assert gel_backbone["forward_orientation_ok"] is True


def test_iter2_all_86_templates_25_seeds_no_bold_and_zero_option_collisions() -> None:
    _, _, sub_kcs = _load_hbio_split_atlas()
    chk_by_id = {
        kc.sub_kc_id: (kc.verifier_binding or {}).get("checker", "")
        for kc in sub_kcs
    }
    all_keys = sorted(k for k in KC_TEMPLATE_REGISTRY if k.startswith("h_bio."))
    assert len(all_keys) == 86

    for kid in all_keys:
        fn = KC_TEMPLATE_REGISTRY[kid]
        chk = chk_by_id.get(kid, "")
        if kid == "h_bio.m6.k2":
            chk = "check_base_pairing"
        elif kid == "h_bio.m7.k2":
            chk = "check_action_potential"
        for seed in range(25):
            for is_unseen in (False, True):
                spec = fn(random.Random(seed), unseen=is_unseen)
                for txt in (
                    spec.stem_zh,
                    spec.stem_en,
                    spec.correct_zh,
                    spec.correct_en,
                    *(d[0] for d in spec.distractors),
                    *(d[1] for d in spec.distractors),
                    spec.explanation_zh,
                    spec.explanation_en,
                    *spec.steps_zh,
                ):
                    assert "**" not in txt, (kid, seed, is_unseen, txt)

                if chk:
                    for opts in (
                        [spec.correct_zh, *(d[0] for d in spec.distractors)],
                        [spec.correct_en, *(d[1] for d in spec.distractors)],
                    ):
                        for i in range(len(opts)):
                            for j in range(i + 1, len(opts)):
                                r = verify_biology_answer(
                                    opts[i],
                                    opts[j],
                                    checker=chk,
                                    answer_type="choice",
                                )
                                assert not (r is not None and r.passed), (
                                    kid,
                                    seed,
                                    is_unseen,
                                    chk,
                                    i,
                                    j,
                                    opts[i],
                                    opts[j],
                                )


# ---------------------------------------------------------------------------
# 7. Iteration 3 Adversarial Regressions (Ion-Dir Pairing, ATP Polarity, Wrap-Around Plasmid, Ratio Units, Step Negations)
# ---------------------------------------------------------------------------


def test_iter3_action_potential_ion_dir_pairing_and_atp_polarity() -> None:
    # 1. Paired (ion, dir) swap must fail even when same ions and directions appear
    for exp, bad in [
        ("动作电位时Na+内流、K+外流", "动作电位时K+内流、Na+外流"),
        ("Na+内流和K+外流", "K+内流和Na+外流"),
    ]:
        res = verify_biology_answer(exp, bad, checker="check_action_potential")
        assert res is not None and not res.passed, (exp, bad, res)
        assert res.details.get("misconception_code") == "hb_action_potential_ion"

    # Order-invariant when ion-direction pairs match
    for exp, good in [
        ("Na+内流和K+外流", "K+外流和Na+内流"),
        ("动作电位时Na+内流、K+外流", "动作电位时K+外流、Na+内流"),
    ]:
        res = verify_biology_answer(exp, good, checker="check_action_potential")
        assert res is not None and res.passed, (exp, good, res)

    # 2. ATP / energy consumption polarity flips must fail with hb_transport_energy_carrier
    for exp, bad in [
        ("Na+内流不消耗ATP", "Na+内流消耗ATP"),
        ("K+外流不直接消耗 ATP", "K+外流直接消耗 ATP"),
        ("静息电位时K+外流（不耗能）", "静息电位时K+外流（耗能）"),
        ("动作电位时Na+内流不需要消耗ATP", "动作电位时Na+内流需要消耗ATP"),
        ("K+外流（被动运输，不消耗ATP）", "K+外流（协助扩散，消耗ATP）"),
        ("Na+内流", "Na+内流消耗ATP"),
    ]:
        res = verify_biology_answer(exp, bad, checker="check_action_potential")
        assert res is not None and not res.passed, (exp, bad, res)
        assert res.details.get("misconception_code") == "hb_transport_energy_carrier", (exp, bad, res)

    # 3. Passive mode omitted in expected: allow 协助扩散, reject explicit 主动运输
    r_passive = verify_biology_answer("Na+内流", "Na+协助扩散内流", checker="check_action_potential")
    assert r_passive is not None and r_passive.passed

    r_active = verify_biology_answer("Na+内流", "Na+主动运输内流", checker="check_action_potential")
    assert r_active is not None and not r_active.passed
    assert r_active.details.get("misconception_code") == "hb_transport_energy_carrier"


def test_iter3_plasmid_wrap_around_ori_and_small_backbone_recomb_bands() -> None:
    # Wrap-around ori_range=(4700, 300) on 5000bp plasmid, intact arc (4500, 1000)
    gel_wrap_ok = solve_plasmid_digest_and_gel(
        5000,
        {"EcoRI": [1000], "BamHI": [4500]},
        800,
        ["EcoRI", "BamHI"],
        {"amp": (4600, 4900)},
        ori_range=(4700, 300),
        promoter_pos=4900,
    )
    assert gel_wrap_ok["destroys_ori"] is False
    assert gel_wrap_ok["forward_orientation_ok"] is True
    assert gel_wrap_ok["recomb_bands_desc"] == [2300]

    # Cut inside wrapping ori_range=(4700, 300) at 4800 must set destroys_ori=True
    gel_wrap_cut = solve_plasmid_digest_and_gel(
        5000,
        {"EcoRI": [1000], "BamHI": [4800]},
        800,
        ["EcoRI", "BamHI"],
        {"amp": (4600, 4900)},
        ori_range=(4700, 300),
        promoter_pos=4900,
    )
    assert gel_wrap_cut["destroys_ori"] is True
    assert gel_wrap_cut["forward_orientation_ok"] is False

    # Non-wrapping ori_range=(4550, 4950) on smaller 1500 bp arc (4500, 1000)
    gel_small_bb = solve_plasmid_digest_and_gel(
        5000,
        {"EcoRI": [1000], "BamHI": [4500]},
        800,
        ["EcoRI", "BamHI"],
        {"amp": (4550, 4950)},
        ori_range=(4550, 4950),
        promoter_pos=4960,
    )
    assert gel_small_bb["gel_bands_desc"] == [3500, 1500]
    assert gel_small_bb["recomb_bands_desc"] == [2300]
    assert gel_small_bb["forward_orientation_ok"] is True


def test_iter3_heterogeneous_ratio_unit_traps_and_preserved_ratios() -> None:
    for exp, bad in [
        ("2mmol : 1mol", "2:1"),
        ("2bp : 1kb", "2:1"),
        ("2min : 1h", "2:1"),
        ("2mg/L : 1g/L", "2:1"),
        ("2000bp : 1kb", "2000:1"),
        ("2mmol : 1kb", "2:1"),
    ]:
        res = verify_biology_answer(exp, bad, checker="check_concept_rubric")
        assert res is not None and not res.passed, (exp, bad, res)

    # Scale-normalized compatible units match true dimensionless ratio
    for exp, good in [
        ("2mmol : 1mol", "1:500"),
        ("2bp : 1kb", "1:500"),
        ("2min : 1h", "1:30"),
        ("2mg/L : 1g/L", "1:500"),
        ("2000bp : 1kb", "2:1"),
    ]:
        res = verify_biology_answer(exp, good, checker="check_concept_rubric")
        assert res is not None and res.passed, (exp, good, res)

    # Preserve labeled genotype ratios & standalone unit-suffixed values
    assert verify_biology_answer("2/3 Aa : 1/3 aa", "2Aa:1aa", checker="check_lethal_renorm").passed
    assert verify_biology_answer(r"$\frac{2}{3} Aa : \frac{1}{3} aa$", "2Aa:1aa", checker="check_lethal_renorm").passed
    assert verify_biology_answer("1.5e7", r"$1.5\times 10^7\text{ 个/mL}$", checker="check_microbe_dilution_count").passed
    assert verify_biology_answer("200", "200 只", checker="check_mark_recapture").passed


def test_iter3_verify_biology_steps_unicode_minus_and_contrastive_negation() -> None:
    # Unicode minus U+2212 and fullwidth minus U+FF0D in gross photosynthesis check
    for minus_ch in ("\u2212", "\uff0d"):
        res_photo = verify_biology_steps(
            [f"总光合速率 = 净光合速率 {minus_ch} 呼吸速率"],
            question="光合作用",
        )
        assert res_photo is not None and res_photo["all_valid"] is False
        assert res_photo["misconception_code"] == "hb_net_vs_gross_photo"

    # Valid contrastive negation must NOT false-trigger
    assert verify_biology_steps(["动作电位时是Na+内流而不是Na+外流"], question="神经调节") is None
    assert verify_biology_steps(["动作电位时Na+协助扩散内流，而非主动运输"], question="神经调节") is None

    # Actual wrong claim before or after contrast must still be caught
    res_bad1 = verify_biology_steps(["动作电位时Na+外流"], question="神经调节")
    assert res_bad1 is not None and res_bad1["misconception_code"] == "hb_action_potential_ion"

    res_bad2 = verify_biology_steps(["动作电位时不是Na+内流，而是Na+外流"], question="神经调节")
    assert res_bad2 is not None and res_bad2["misconception_code"] == "hb_action_potential_ion"


# ---------------------------------------------------------------------------
# 8. Iteration 4 Adversarial Regressions (Standalone Units, Steps Regex, English AP, Multi-Cut Plasmid)
# ---------------------------------------------------------------------------


def test_iter4_standalone_unit_comparisons_and_micro_sign() -> None:
    # 1. Scale-mismatch & incompatible standalone units must FAIL across specific & generic checkers
    for exp, bad, chk in [
        ("2mmol", "2mol", "check_peptide_stoich"),
        ("2bp", "2kb", "check_free_dntp_and_isotope"),
        ("2min", "2h", "check_concept_rubric"),
        ("2mg/L", "2g/L", "check_net_gross_photo"),
        ("2mmol", "2kb", "check_concept_rubric"),
        ("2只", "2条", "check_mark_recapture"),
        ("2mmol", "2mol", ""),
        ("2只", "2条", ""),
    ]:
        res = verify_biology_answer(exp, bad, checker=chk)
        assert res is not None and not res.passed, (exp, bad, chk, res)

    # 2. Scale-converted equivalents, micro sign U+00B5, & unitless-vs-unitless/suffixed must PASS
    for exp, good, chk in [
        ("2000bp", "2kb", "check_concept_rubric"),
        ("2000bp", "2kb", "check_free_dntp_and_isotope"),
        ("30min", "0.5h", "check_concept_rubric"),
        ("2\u00b5mol", "0.002mmol", "check_concept_rubric"),
        ("2\u00b5mol : 1mmol", "1:500", "check_concept_rubric"),
        ("12", "12 mg/h", "check_net_gross_photo"),
        ("1.5e7", r"$1.5\times 10^7\text{ 个/mL}$", "check_microbe_dilution_count"),
        ("200", "200 只", "check_mark_recapture"),
        ("30min", "0.5h", ""),
    ]:
        res = verify_biology_answer(exp, good, checker=chk)
        assert res is not None and res.passed, (exp, good, chk, res)


def test_iter4_verify_biology_steps_contrastive_active_transport_and_resting_k() -> None:
    # 1. Negation without comma before "而是" and with ASCII comma must still catch wrong tail
    for bad_step in [
        "动作电位时不是Na+内流而是Na+外流",
        "动作电位时Na+不是内流而是外流",
        "动作电位时不是Na+内流, 而是Na+外流",
    ]:
        res = verify_biology_steps([bad_step], question="神经调节")
        assert res is not None and res["all_valid"] is False, (bad_step, res)
        assert res["misconception_code"] == "hb_action_potential_ion", (bad_step, res)

    # Valid contrast must still return None
    assert verify_biology_steps(["动作电位时是Na+内流而不是Na+外流"], question="神经调节") is None

    # 2. Negated active transport phrasing must return None
    for ok_step in [
        "动作电位时Na+不通过主动运输内流",
        "动作电位时Na+不需要主动运输内流",
        "动作电位时Na+无需主动运输内流",
        "动作电位时Na+内流（不是主动运输）",
        "动作电位时Na+内流（非主动运输）",
    ]:
        res = verify_biology_steps([ok_step], question="神经调节")
        assert res is None, (ok_step, res)

    # 3. Gross photosynthesis inversion with "细胞呼吸"
    res_resp = verify_biology_steps(["总光合速率 = 净光合速率 - 细胞呼吸速率"], question="光合作用")
    assert res_resp is not None and res_resp["misconception_code"] == "hb_net_vs_gross_photo"

    # 4. Resting potential K+ influx
    res_rk = verify_biology_steps(["静息电位时K+内流"], question="神经调节")
    assert res_rk is not None and res_rk["misconception_code"] == "hb_action_potential_ion"


def test_iter4_action_potential_english_direction_first_and_contrastive() -> None:
    # 1. English influx / efflux / facilitated diffusion / ATP
    r_en_reord = verify_biology_answer(
        "Na+ influx and K+ efflux",
        "K+ efflux and Na+ influx",
        checker="check_action_potential",
    )
    assert r_en_reord is not None and r_en_reord.passed

    r_en_mode = verify_biology_answer(
        "Na+ influx",
        "Na+ influx via facilitated diffusion",
        checker="check_action_potential",
    )
    assert r_en_mode is not None and r_en_mode.passed

    r_en_swap = verify_biology_answer(
        "Na+ influx and K+ efflux",
        "K+ influx and Na+ efflux",
        checker="check_action_potential",
    )
    assert r_en_swap is not None and not r_en_swap.passed
    assert r_en_swap.details.get("misconception_code") == "hb_action_potential_ion"

    r_en_atp = verify_biology_answer(
        "Na+ influx without ATP",
        "Na+ influx consumes ATP",
        checker="check_action_potential",
    )
    assert r_en_atp is not None and not r_en_atp.passed
    assert r_en_atp.details.get("misconception_code") == "hb_transport_energy_carrier"

    r_en_active = verify_biology_answer(
        "Na+ influx",
        "Na+ influx via active transport",
        checker="check_action_potential",
    )
    assert r_en_active is not None and not r_en_active.passed
    assert r_en_active.details.get("misconception_code") == "hb_transport_energy_carrier"

    # 2. Direction-first phrasing
    r_dir_first = verify_biology_answer(
        "内流的是Na+、外流的是K+",
        "Na+内流、K+外流",
        checker="check_action_potential",
    )
    assert r_dir_first is not None and r_dir_first.passed

    # 3. Contrastive negation tails inside _check_action_potential_answer
    r_con1 = verify_biology_answer(
        "动作电位时是Na+内流而不是Na+外流",
        "动作电位时Na+内流",
        checker="check_action_potential",
    )
    assert r_con1 is not None and r_con1.passed

    r_con2 = verify_biology_answer(
        "Na+协助扩散内流（不消耗ATP）",
        "Na+协助扩散内流，而非主动运输",
        checker="check_action_potential",
    )
    assert r_con2 is not None and r_con2.passed


def test_iter4_plasmid_multi_cut_recomb_and_coincident_cut() -> None:
    # 1. Multi-cut double digest must include insert_len in recomb_bands_desc
    gel_multi = solve_plasmid_digest_and_gel(
        5000,
        {"EcoRI": [1000, 1500], "BamHI": [2000]},
        800,
        ["EcoRI", "BamHI"],
        {"amp": (2500, 3200)},
        ori_range=(3300, 3900),
    )
    assert gel_multi["valid_double_digest"] is True
    assert gel_multi["gel_bands_desc"] == [4000, 500, 500]
    assert gel_multi["recomb_bands_desc"] == [4800]

    # 2. Coincident cut sites across two enzymes -> len(uniq_cuts) < 2 -> valid_double_digest=False
    gel_coinc = solve_plasmid_digest_and_gel(
        5000,
        {"EcoRI": [1000], "BamHI": [1000]},
        800,
        ["EcoRI", "BamHI"],
        {"amp": (2500, 3200)},
        ori_range=(3300, 3900),
    )
    assert gel_coinc["valid_double_digest"] is False
    assert gel_coinc["gel_bands_desc"] == [5000]


# ---------------------------------------------------------------------------
# 9. Iteration 5 Adversarial Regressions (AP Role Binding, Negated Active Transport, Step Contrast Ion, Lowercase /l Units)
# ---------------------------------------------------------------------------


def test_iter5_action_potential_role_binding_prefix_and_negated_active_transport() -> None:
    # 1. Swapped-role 3-clause rejections must fail with hb_action_potential_ion
    for exp, bad in [
        ("静息电位时K+外流，动作电位时Na+内流", "静息电位时Na+内流，动作电位时K+外流，不消耗ATP"),
        ("静息电位时K+外流，动作电位时Na+内流", "静息电位时Na+内流，动作电位时K+外流，属于协助扩散"),
        ("静息电位时K+外流，动作电位时Na+内流（协助扩散）", "静息电位时Na+内流，动作电位时K+外流，均通过协助扩散"),
    ]:
        res = verify_biology_answer(exp, bad, checker="check_action_potential")
        assert res is not None and not res.passed, (exp, bad, res)
        assert res.details.get("misconception_code") == "hb_action_potential_ion", (exp, bad, res)

    # 2. Unrequested ATP consumption or active transport in 3-clause answers must fail with hb_transport_energy_carrier
    for exp, bad in [
        ("静息电位时K+外流，动作电位时Na+内流", "静息电位时K+外流，动作电位时Na+内流，消耗ATP"),
        ("静息电位时K+外流，动作电位时Na+内流", "静息电位时K+外流，动作电位时Na+内流，属于主动运输"),
    ]:
        res = verify_biology_answer(exp, bad, checker="check_action_potential")
        assert res is not None and not res.passed, (exp, bad, res)
        assert res.details.get("misconception_code") == "hb_transport_energy_carrier", (exp, bad, res)

    # 3. Valid reordered 3-clause equivalents must pass
    for exp, good in [
        ("静息电位时K+外流，动作电位时Na+内流（协助扩散）", "动作电位时Na+内流，静息电位时K+外流，均通过协助扩散"),
        ("静息电位时K+外流，动作电位时Na+内流", "动作电位时Na+内流，静息电位时K+外流，不消耗ATP"),
    ]:
        res = verify_biology_answer(exp, good, checker="check_action_potential")
        assert res is not None and res.passed, (exp, good, res)

    # 4. Role-only prefix propagation & phase guard
    r_prefix_ok = verify_biology_answer(
        "动作电位时，内流的是Na+，外流的是K+",
        "动作电位时Na+内流、K+外流",
        checker="check_action_potential",
    )
    assert r_prefix_ok is not None and r_prefix_ok.passed

    r_prefix_bad = verify_biology_answer(
        "动作电位时，内流的是Na+，外流的是K+",
        "静息电位时Na+内流、K+外流",
        checker="check_action_potential",
    )
    assert r_prefix_bad is not None and not r_prefix_bad.passed
    assert r_prefix_bad.details.get("misconception_code") == "hb_action_potential_ion"

    r_comma_split_ok = verify_biology_answer(
        "动作电位时Na+内流，K+外流",
        "动作电位时Na+内流、K+外流",
        checker="check_action_potential",
    )
    assert r_comma_split_ok is not None and r_comma_split_ok.passed

    # 5. Negated active transport (ZH/EN) & contrastive multi-clause role retention
    for exp, good in [
        ("Na+内流", "Na+内流（非主动运输）"),
        ("Na+ influx", "Na+ influx (not active transport)"),
        ("Na+ influx via facilitated diffusion", "Na+ influx via facilitated diffusion, not active transport"),
        ("静息电位时K+外流，动作电位时Na+内流", "静息电位时K+外流，动作电位时不是Na+外流，而是Na+内流"),
    ]:
        res = verify_biology_answer(exp, good, checker="check_action_potential")
        assert res is not None and res.passed, (exp, good, res)

    r_contrast_bad = verify_biology_answer(
        "静息电位时K+外流，动作电位时Na+内流",
        "静息电位时K+外流，动作电位时不是Na+内流，而是Na+外流",
        checker="check_action_potential",
    )
    assert r_contrast_bad is not None and not r_contrast_bad.passed
    assert r_contrast_bad.details.get("misconception_code") == "hb_action_potential_ion"

    # 6. Stray unpaired ion rejection & non-ion-clause reordering
    r_stray_ion = verify_biology_answer(
        "静息电位时K+外流，动作电位时Na+内流",
        "静息电位时K+外流，动作电位时Na+内流，Cl-",
        checker="check_action_potential",
    )
    assert r_stray_ion is not None and not r_stray_ion.passed
    assert r_stray_ion.details.get("misconception_code") == "hb_action_potential_ion"

    r_conc_reord = verify_biology_answer(
        "高外K+使静息电位绝对值变小；高外Na+使峰值升高",
        "高外Na+使峰值升高；高外K+使静息电位绝对值变小",
        checker="check_action_potential",
    )
    assert r_conc_reord is not None and r_conc_reord.passed


def test_iter5_verify_biology_steps_contrast_ion_and_lowercase_units() -> None:
    # 1. Contrastive negation preserving single ion when "而是" tail omits ion
    for bad_step in [
        "动作电位时不是Na+内流而是外流",
        "动作电位时不是Na+内流，而是外流",
        "动作电位时，不是Na+内流，而是外流",
        "静息电位时不是K+外流而是内流",
    ]:
        res = verify_biology_steps([bad_step], question="神经调节")
        assert res is not None and res["all_valid"] is False, (bad_step, res)
        assert res["misconception_code"] == "hb_action_potential_ion", (bad_step, res)

    for ok_step in [
        "动作电位时是Na+内流而不是Na+外流",
        "动作电位时不是Na+外流而是内流",
        "动作电位时不是Na+内流而是K+外流",
        "静息电位时不会发生Na+内流，动作电位时才内流",
    ]:
        res = verify_biology_steps([ok_step], question="神经调节")
        assert res is None, (ok_step, res)

    # 2. h_bio.u08.t04.s1 (unseen=True) steps_zh must not false-trigger verify_biology_steps
    for seed in range(25):
        spec = KC_TEMPLATE_REGISTRY["h_bio.u08.t04.s1"](random.Random(seed), unseen=True)
        assert verify_biology_steps(spec.steps_zh, question=spec.stem_zh) is None, (seed, spec.steps_zh)

    # 3. Lowercase concentration /l units & genotype ratio preservation
    for exp, good, chk in [
        ("2mg/L", "2mg/l", ""),
        ("2mg/L", "2mg/l", "check_concept_rubric"),
        ("2000mg/l", "2g/L", "check_concept_rubric"),
        ("2mmol/l", "0.002mol/L", "check_concept_rubric"),
        ("2mg/l : 1g/L", "1:500", "check_concept_rubric"),
        ("2ll:1Ll", "1Ll:2ll", "check_lethal_renorm"),
    ]:
        res = verify_biology_answer(exp, good, checker=chk)
        assert res is not None and res.passed, (exp, good, chk, res)

    r_unit_diff = verify_biology_answer("2mg/l", "2g/l", checker="check_concept_rubric")
    assert r_unit_diff is not None and not r_unit_diff.passed

