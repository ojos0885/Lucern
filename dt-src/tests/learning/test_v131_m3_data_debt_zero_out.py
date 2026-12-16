"""v1.3.1 M3 hard gates: L2 zero-generic & cross-chapter guard, L6 Feynman cliché &
factual-bug zero-out, L9 whiteboard multi-branch causal trees (0/592 linear),
10-subject EmbeddedMathBlankScaffold matrix multi-blank specs, and KC-specific p1_hook.
"""

from __future__ import annotations

from collections import Counter
import gzip
import json
from pathlib import Path
import re
import sys

import pytest

from deeptutor.learning.atlas import get_atlas_registry
from deeptutor.learning.atlas.invariants import check_inv5_spec
from deeptutor.learning.atlas.offline_tutor_store import get_feynman_card
from deeptutor.learning.lesson_phase import (
    discipline_from_subject,
    get_p1_hook_anchor,
    get_phase_micro_instruction,
)
from deeptutor.learning.stem_placement import _render_item_for_kc
from deeptutor.learning.whiteboard_compiler import MicroChartDataNormalizer
from deeptutor.services.practice.step_scaffold_runtime import _grade_step_answer

REPO_ROOT = Path(__file__).resolve().parents[3]
DT_SRC = Path(__file__).resolve().parents[2]
ATLAS = DT_SRC / "deeptutor" / "learning" / "atlas"
TEN_SUBJECTS = (
    "j_math",
    "h_math",
    "u_calc",
    "u_linalg",
    "u_prob",
    "j_phys",
    "h_phys",
    "j_chem",
    "h_chem",
    "h_bio",
)


def test_l2_placement_zero_generic_and_cross_chapter_guard() -> None:
    reg = get_atlas_registry()
    generic_kcs: list[str] = []
    missing_bank_kcs: list[str] = []
    for sid in TEN_SUBJECTS:
        spec = reg.get_subject(sid)
        for mod in spec.modules:
            for kid in mod.kc_ids:
                kc = reg.get_kc(kid)
                ub = reg.load_unit_bank(kc.subject_id, kc.unit_id or kc.module_id)
                if kc.atlas_kc_id not in ub:
                    missing_bank_kcs.append(kc.atlas_kc_id)
                item = reg.render_diagnostic_item(kc.diagnostic_template_id, seed=0)
                if item.template_quality == "generic":
                    generic_kcs.append(kc.atlas_kc_id)
    assert missing_bank_kcs == [], f"KCs missing unit bank: {missing_bank_kcs[:10]}"
    assert generic_kcs == [], f"Generic diagnostic templates remain: {generic_kcs}"

    # Hard cross-chapter fallback guard on real-atlas registry shape
    class _CrossChapterFakeReg:
        atlas_path = ATLAS

        def render_diagnostic_item(self, template_id: str, seed: int = 0) -> dict:
            return {
                "template_id": template_id,
                "atlas_kc_id": "h_math.u09.t01.s1",  # Different unit than requested u02!
                "template_quality": "dedicated",
                "question_type": "choice",
                "prompt_zh": "Wrong chapter fallback",
                "options": {"A": "1", "B": "2"},
                "correct_answer": "A",
            }

    with pytest.raises(ValueError, match="Cross-chapter placement fallback forbidden"):
        _render_item_for_kc(
            _CrossChapterFakeReg(),
            "h_math.u02.t02.s3",
            {"diagnostic_template_id": "diag.h_math.u02.t02.s3", "subject_id": "h_math"},
            seed=0,
        )


def test_l6_feynman_offline_packs_zero_cliches_and_scientific_fixes() -> None:
    # Specific factual & pseudo-counterexample fixes
    hp = get_feynman_card("h_phys.u01.t01.s1")
    assert hp is not None
    assert "火车" in hp["boundary_counterexample_zh"] or "自转" in hp["boundary_counterexample_zh"]
    assert "这说明参考系的选择会影响" not in hp["boundary_counterexample_zh"]
    assert "就像看星星" not in hp["intuition_30s_zh"]

    hc_elec = get_feynman_card("h_chem.u01.t03.s1")
    assert hc_elec is not None
    assert "导电的糖水" not in hc_elec["intuition_30s_zh"]
    assert "非电解质" in hc_elec["intuition_30s_zh"]

    hc_no2 = get_feynman_card("h_chem.u04.t03.s2")
    assert hc_no2 is not None
    assert "4:1" in hc_no2["intuition_30s_zh"]
    assert "NO2与O2的混合比不是4:3" not in hc_no2["boundary_counterexample_zh"]

    hc_poly = get_feynman_card("h_chem.u12.t10.s2")
    assert hc_poly is not None
    assert "水或氢气" not in hc_poly["intuition_30s_zh"]

    # Global zero-cliché & zero-prompt-tag scan across all 3,992 cards
    banned_re = re.compile(
        r"(魔法|魔术师|小精灵|接力赛选手|鸡尾酒|魔法水|神奇的|学科定义锚定[:：]|非常重要|不可或缺|至关重要)"
    )
    feyn_dir = ATLAS / "offline_packs" / "feynman"
    total = 0
    offenders: list[tuple[str, str]] = []
    for gz in sorted(feyn_dir.glob("*.jsonl.gz")):
        with gzip.open(gz, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                r = json.loads(line)
                total += 1
                blob = " ".join(
                    str(r.get(k) or "")
                    for k in ("intuition_30s_zh", "why_invent_zh", "boundary_counterexample_zh")
                )
                m = banned_re.search(blob)
                if m:
                    offenders.append((r["sub_kc_id"], m.group(0)))
    assert total >= 3992
    assert offenders == [], f"Cliché/tag offenders remain in Feynman packs: {offenders[:10]}"


def test_l9_whiteboard_causal_trees_zero_linear_chains() -> None:
    wb_dir = ATLAS / "offline_packs" / "whiteboard_frames"
    causal_total = 0
    non_branching: list[str] = []
    for gz in sorted(wb_dir.glob("*.jsonl.gz")):
        with gzip.open(gz, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                r = json.loads(line)
                dmc = r.get("declarative_micro_chart") or {}
                if dmc.get("chart_type") != "causal_dependency_tree":
                    continue
                causal_total += 1
                spec = MicroChartDataNormalizer._normalize_causal_tree(
                    dmc.get("data") or {},
                    str(dmc.get("title_zh") or r.get("topic_name_zh") or ""),
                    dmc,
                )
                edges = [e.model_dump(by_alias=True) for e in spec.edges]
                out_d = Counter((e.get("from") or e.get("from_id")) for e in edges)
                if max(out_d.values(), default=0) < 2 or len(spec.nodes) < 4:
                    non_branching.append(str(r.get("topic_id")))
    assert causal_total == 592
    assert non_branching == [], f"Non-branching causal trees remain: {non_branching[:10]}"

    # Asset sync manifest stays 100% verified
    scripts_dir = str(DT_SRC / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import sync_cloud_assets  # noqa: E402

    assert sync_cloud_assets.main(["--repo-root", str(REPO_ROOT), "--tier", "1,2", "--check"]) == 0


def test_ten_subject_matrix_multi_blank_scaffold_specs_and_sympy_grading() -> None:
    seeded_kcs = (
        "u_linalg.u02.t01.s1",
        "u_linalg.u01.t01.s1",
        "u_linalg.u01.t04.s1",
        "u_calc.u08.t03.s1",
        "u_prob.u02.t01.s1",
        "h_math.u02.t08.s1",
        "j_math.u04.t06.s1",
        "h_phys.u01.t02.s2",
        "j_phys.u05.t03.s2",
        "h_chem.u01.t10.s1",
        "j_chem.u05.t04.s1",
        "h_bio.u06.t01.s1",
    )
    reg = get_atlas_registry()
    covered_subjects: set[str] = set()
    matrix_env_re = re.compile(r"\\begin\{(bmatrix|pmatrix|vmatrix)\}[\s\S]+\\end\{\1\}")
    slot_re = re.compile(r"\{\{\s*([\w-]+)\s*\}\}")

    for kid in seeded_kcs:
        spec = reg.get_sub_kc_bank_spec(kid, seed=0)
        assert spec is not None
        assert check_inv5_spec(spec) == []
        m_step = next((s for s in spec.steps if s.step_id == "s_matrix_blank"), None)
        assert m_step is not None
        assert m_step.answer_type != "choice"
        assert matrix_env_re.search(m_step.prompt_zh)
        slots = slot_re.findall(m_step.prompt_zh)
        assert len(slots) >= 2
        assert isinstance(m_step.options, dict)
        for sl in slots:
            assert sl in m_step.options and "|" in m_step.options[sl]

        res = _grade_step_answer(
            expected_answer=m_step.expected_answer,
            user_answer=m_step.expected_answer,
            answer_type=m_step.answer_type,
            options=m_step.options,
            distractor_misconceptions={},
            step_checker=m_step.checker,
            kc_default_checker="",
            kc_default_plugin="",
            subject_id=spec.subject_id,
            prompt_zh=m_step.prompt_zh,
            language="zh",
        )
        assert res.is_correct is True and res.grading_tier == "sympy_matrix"
        covered_subjects.add(spec.subject_id)

    assert covered_subjects == set(TEN_SUBJECTS)


def test_p1_hook_kc_specific_expansion_across_all_ten_subjects() -> None:
    sample_kcs = (
        "j_math.u01.t01.s1",
        "h_math.u01.t01.s1",
        "u_calc.u01.t01.s1",
        "u_linalg.u01.t01.s1",
        "u_prob.u01.t01.s1",
        "j_phys.u01.t01.s1",
        "h_phys.u01.t01.s1",
        "j_chem.u01.t01.s1",
        "h_chem.u01.t01.s1",
        "h_bio.u01.t01.s1",
    )
    rendered_hooks: set[str] = set()
    for kid in sample_kcs:
        subj = kid.split(".", 1)[0]
        disc = discipline_from_subject(subj)
        hook_zh = get_phase_micro_instruction(disc, "p1_hook", language="zh", kc_id=kid, subject_id=subj)
        assert 70 <= len(hook_zh) <= 150
        assert re.search(r"\b[a-z]{2,}_[a-z0-9_]+\b", hook_zh) is None
        for forbidden in ("L0", "L1", "L2", "BKT", "FSRS", "KST", "OATutor", "SymPy"):
            assert forbidden not in hook_zh
        rendered_hooks.add(hook_zh)

    # All 10 distinct KCs produce 10 distinct KC-specific hooks (no longer collapsed to 4 generic strings!)
    assert len(rendered_hooks) == 10

    # Custom/non-atlas KC gracefully uses subject + kc_name hook
    custom = get_p1_hook_anchor("", kc_name="拉格朗日乘数法", subject_id="u_calc", language="zh")
    assert "拉格朗日乘数法" in custom
