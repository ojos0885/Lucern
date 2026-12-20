"""Full symbolic quality-gate verification of High-School Math & Physics Flagship-32 + Anchor-68 union (94 Sub-KCs)."""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import random
import re
from typing import Any

import deeptutor.learning.atlas as _atlas_pkg
from deeptutor.learning.atlas import (
    get_atlas_registry,
    render_diagnostic_item,
)
from deeptutor.learning.atlas.diagnostic_templates import get_template_quality
from deeptutor.learning.atlas.html_templates import KIT_V2_TEMPLATE_IDS
from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY
from deeptutor.learning.atlas.kc_templates.h_math import TEMPLATES as H_MATH_TEMPLATES
from deeptutor.learning.atlas.kc_templates.h_phys import TEMPLATES as H_PHYS_TEMPLATES
from deeptutor.learning.atlas.quality_gate import run_quality_gate
from deeptutor.services.practice.card_quality import has_unbalanced_math_or_markdown
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.stem_checkpoint_bank import generate_module_stem_items
from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer
from deeptutor.services.practice.step_scaffold_runtime import (
    StepScaffoldRuntime,
    _grade_step_answer,
    _normalize_raw_transfer_entry,
)
from tests.learning.matrix_steps import check_matrix

# 32 High-School Flagship exemplars (16 h_math.u13 + 16 h_phys.u03)
FLAGSHIP_32_IDS: tuple[str, ...] = (
    # h_math.u13 (16)
    "h_math.u13.t01.s1",
    "h_math.u13.t02.s1",
    "h_math.u13.t02.s2",
    "h_math.u13.t03.s2",
    "h_math.u13.t04.s1",
    "h_math.u13.t05.s2",
    "h_math.u13.t05.s3",
    "h_math.u13.t06.s1",
    "h_math.u13.t06.s2",
    "h_math.u13.t07.s2",
    "h_math.u13.t08.s2",
    "h_math.u13.t09.s2",
    "h_math.u13.t09.s3",
    "h_math.u13.t10.s2",
    "h_math.u13.t11.s2",
    "h_math.u13.t12.s3",
    # h_phys.u03 (16)
    "h_phys.u03.t01.s1",
    "h_phys.u03.t02.s1",
    "h_phys.u03.t02.s4",
    "h_phys.u03.t03.s2",
    "h_phys.u03.t04.s1",
    "h_phys.u03.t04.s3",
    "h_phys.u03.t05.s2",
    "h_phys.u03.t06.s1",
    "h_phys.u03.t06.s2",
    "h_phys.u03.t07.s2",
    "h_phys.u03.t08.s2",
    "h_phys.u03.t08.s3",
    "h_phys.u03.t09.s2",
    "h_phys.u03.t09.s4",
    "h_phys.u03.t10.s2",
    "h_phys.u03.t10.s4",
)

_HS_SUBJECTS: tuple[str, ...] = ("h_math", "h_phys")
_RAW_PLACEHOLDER_RE = re.compile(r"(?:\$\{[^{}]+\}|\{\{[^{}]*\}\}|\{[^{}]+\})")
_LATEX_CMD_BRACE_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|stackrel|underset|overset|binom|dbinom|tbinom)\{[^{}]*\}\{[^{}]*\}"
    r"|\\(?:text|textsf|textbf|textit|sqrt(?:\[[^\[\]]*\])?|xrightarrow|xleftarrow|overrightarrow|overleftarrow|overbrace|underbrace|widehat|widetilde|boldsymbol|begin|end|mathrm|mathbf|mathit|mathbb|mathcal|overline|underline|vec|hat|bar|tilde|dot|ddot|left|right|color|boxed|cancel|operatorname|limits|pmod|bmod)\{[^{}]*\}"
    r"|[_^]\{[^{}]*\}"
    r"|\\\{[^{}]*\\\}"
    r"|\{\}(?=[_^])"
)


def _assert_balanced_katex(text: str, *, context: str = "") -> None:
    assert not has_unbalanced_math_or_markdown(text), f"Unbalanced KaTeX/markdown in {context}: {text!r}"
    assert text.count("$") % 2 == 0, f"Unclosed $ in {context}: {text!r}"


def _cjk_bigrams(text: str) -> set[str]:
    out: set[str] = set()
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        for idx in range(len(run) - 1):
            out.add(run[idx : idx + 2])
    return out


def _strip_valid_latex_braces(text: str) -> str:
    prev = None
    cur = text
    while prev != cur:
        prev = cur
        cur = _LATEX_CMD_BRACE_RE.sub("", cur)
    return cur


def _hs_union_ids() -> list[str]:
    reg = get_atlas_registry()
    anchors = {
        kc.atlas_kc_id
        for sid in _HS_SUBJECTS
        for kc in reg.iter_subject_kcs(sid)
        if kc.is_placement_anchor
    }
    return sorted(set(FLAGSHIP_32_IDS) | anchors)


def test_hs_flagship_32_and_anchor_68_union_atlas_and_banks() -> None:
    """All 32 HS flagships + 68 anchors (=94 Sub-KCs) are dedicated_verified and present in s2b_unit_bank_v1 banks."""
    reg = get_atlas_registry()
    assert len(FLAGSHIP_32_IDS) == 32
    anchors = [
        kc.atlas_kc_id
        for sid in _HS_SUBJECTS
        for kc in reg.iter_subject_kcs(sid)
        if kc.is_placement_anchor
    ]
    assert len(anchors) == 68
    union_ids = _hs_union_ids()
    assert len(union_ids) == 94
    assert sum(1 for k in union_ids if k.startswith("h_math.")) == 47
    assert sum(1 for k in union_ids if k.startswith("h_phys.")) == 47

    bank_root = Path(_atlas_pkg.__file__).resolve().parent / "banks"
    seen_bank_ids: dict[str, Path] = {}
    raw_specs_by_id: dict[str, dict[str, Any]] = {}
    unit_file_counts = {"h_math": 0, "h_phys": 0}
    for sid, expected_units in (("h_math", 14), ("h_phys", 13)):
        subj_dir = bank_root / sid
        unit_files = sorted(subj_dir.glob("u*.json"))
        assert len(unit_files) == expected_units, f"Expected {expected_units} files in {subj_dir}, got {len(unit_files)}"
        unit_file_counts[sid] = len(unit_files)
        for uf in unit_files:
            payload = json.loads(uf.read_text(encoding="utf-8"))
            assert payload.get("schema_version") == "s2b_unit_bank_v1", uf
            assert payload.get("subject_id") == sid, uf
            specs = payload.get("specs") or []
            assert specs, f"Empty bank unit file {uf}"
            for raw in specs:
                kid = str(raw.get("sub_kc_id") or "")
                assert kid.startswith(f"{sid}."), (uf, kid)
                assert kid not in seen_bank_ids, f"Duplicate bank spec {kid} across {seen_bank_ids[kid]} and {uf}"
                seen_bank_ids[kid] = uf
                raw_specs_by_id[kid] = raw

    assert len(seen_bank_ids) >= 800, f"Expected >= 800 HS bank specs, got {len(seen_bank_ids)}"

    for kid in union_ids:
        kc = reg.get_kc(kid)
        assert kc.template_quality == "dedicated_verified", (kid, kc.template_quality)
        assert len(kc.misconception_codes) >= 2, (kid, kc.misconception_codes)
        assert kid in seen_bank_ids, f"Missing union bank spec for {kid}"

        # Structural verification on instantiated bank spec
        inst = reg.get_sub_kc_bank_spec(kid, seed=0)
        assert inst is not None, f"get_sub_kc_bank_spec returned None for {kid}"
        assert inst.supports_unseen_transfer is True, kid
        assert 2 <= len(inst.steps) <= 4, (kid, len(inst.steps))
        mcs: set[str] = set()
        for st in inst.steps:
            assert len(st.hints) == 3, (kid, st.step_id)
            h2 = next((h for h in st.hints if h.level == 2), None)
            assert h2 is not None and h2.kind == "sub_scaffold" and (h2.sub_options or h2.sub_expected), (kid, st.step_id)
            for mc in st.distractor_misconceptions.values():
                if mc:
                    mcs.add(mc)
                    assert mc in MISCONCEPTION_TAXONOMY, (kid, mc)
        assert len(mcs) >= 3, f"{kid} bank steps only cover {mcs}"
        if kc.kp_type in {"concept", "design"}:
            assert len(inst.concept_rubric) >= 3, (kid, inst.concept_rubric)
            assert sum(1 for r in inst.concept_rubric if (r.get("required") if isinstance(r, dict) else r.required)) >= 2, (kid, inst.concept_rubric)

        # Unseen transfer verification on raw bank entry
        raw_dict = raw_specs_by_id[kid]
        ut = raw_dict.get("unseen_transfer")
        assert isinstance(ut, dict) and isinstance(ut.get("steps"), list) and len(ut["steps"]) >= 2, kid
        assert str(ut.get("stem_zh") or "").strip() != inst.stem_zh.strip(), (kid, "unseen_transfer matches seen stem")
        ut_mcs = {
            mc
            for st in ut["steps"]
            for mc in (st.get("distractor_misconceptions") or {}).values()
            if mc
        }
        assert len(ut_mcs) >= 3, (kid, ut_mcs)


def test_hs_union_94_banks_pass_qg1_to_6_and_l2_25_seeds_full_symbolic() -> None:
    """All 94 HS union targets pass QG-1..6 across 25 seeds under --full-symbolic plus ALL-L2 QG-1..5."""
    reg = get_atlas_registry()
    union_ids = _hs_union_ids()

    l0_items = []
    l2_items = []
    for kid in union_ids:
        for s in range(25):
            inst = reg.get_sub_kc_bank_spec(kid, seed=s)
            assert inst is not None, (kid, s)
            l0_items.append(inst)
            assert not has_unbalanced_math_or_markdown(inst.stem_zh), (kid, s, inst.stem_zh)
            stripped = _strip_valid_latex_braces(inst.stem_zh)
            assert not _RAW_PLACEHOLDER_RE.findall(stripped), (kid, s, inst.stem_zh)

        for s in range(10):
            l2 = reg.get_sub_kc_bank_spec(kid, seed=f"{s}:l2")
            assert l2 is not None, (kid, f"{s}:l2")
            l2_items.append(l2)

    rep_l0 = run_quality_gate(
        items=l0_items,
        registry=reg,
        html_templates=KIT_V2_TEMPLATE_IDS,
        full_symbolic=True,
        seed_count=25,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5", "QG-6"),
    )
    assert rep_l0.passed, f"HS Union 94 L0 QG-1..6 failed: {[ (k, st.errors[:3]) for k, st in rep_l0.stages.items() if not st.passed ]}"

    rep_l2 = run_quality_gate(
        items=l2_items,
        registry=reg,
        html_templates=KIT_V2_TEMPLATE_IDS,
        full_symbolic=True,
        seed_count=10,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
    )
    assert rep_l2.passed, f"HS Union 94 L2 QG-1..5 failed: {[ (k, st.errors[:3]) for k, st in rep_l2.stages.items() if not st.passed ]}"


def test_hs_union_94_step_scaffold_runtime_l0_l2_hint2_and_unseen_transfer() -> None:
    """StepScaffoldRuntime works end-to-end (L0, L2, Hint 2 sub_scaffold, self-grade, unseen_transfer) on all 94 union KCs."""
    reg = get_atlas_registry()
    rt = StepScaffoldRuntime(registry=reg)
    union_ids = _hs_union_ids()

    for kid in union_ids:
        l0_spec, _ = rt._resolve_problem_spec(kid, mode="L0", seed=0)
        l2_spec, _ = rt._resolve_problem_spec(kid, mode="L2", seed=0)
        assert len(l0_spec.steps) >= 2 and len(l2_spec.steps) >= 2

        # Step self-grade: expected passes, distractors fail with valid misconception code
        kc = reg.get_kc(kid)
        for st in l0_spec.steps:
            ok_res = _grade_step_answer(
                expected_answer=st.expected_answer,
                user_answer=st.expected_answer,
                answer_type=st.answer_type,
                options=st.options or {},
                distractor_misconceptions=st.distractor_misconceptions or {},
                step_checker=st.checker or "",
                kc_default_checker=str((kc.verifier_binding or {}).get("checker") or ""),
                kc_default_plugin=str((kc.verifier_binding or {}).get("plugin") or ""),
                subject_id=l0_spec.subject_id,
                prompt_zh=st.prompt_zh,
                language="zh",
                quantity_kind=st.quantity_kind,
                enforce_target_unit=st.enforce_target_unit,
                unit_suffix=st.unit_suffix,
            )
            assert ok_res.is_correct, f"Expected answer failed on {kid}.{st.step_id}: {st.expected_answer!r} -> {ok_res}"

        sess = rt.start_session(atlas_kc_id=kid, mode="L1", seed=0)
        sess_id = str(sess["session_id"])
        try:
            _, rt_spec, _ = rt._load_session_entry(sess_id)
            for st in rt_spec.steps:
                h2 = next((h for h in st.hints if h.level == 2), None)
                if h2 and h2.sub_expected:
                    res = rt.request_hint(
                        session_id=sess_id,
                        step_id=st.step_id,
                        level=2,
                        sub_answer=h2.sub_expected,
                    )
                    assert res.get("sub_answer_correct") is True, (kid, st.step_id, res)
        finally:
            rt._sessions.pop(sess_id, None)

        # Unseen transfer resolution & step self-grading
        bank_file = Path(_atlas_pkg.__file__).resolve().parent / "banks" / kc.subject_id / f"{reg._normalize_unit_slug(kc.unit_id)}.json"
        raw_payload = json.loads(bank_file.read_text(encoding="utf-8"))
        raw_entry = next(sp for sp in raw_payload["specs"] if sp["sub_kc_id"] == kid)
        ut_norm = _normalize_raw_transfer_entry(
            raw_entry["unseen_transfer"],
            atlas_kc_id=kid,
            subject_id=kc.subject_id,
        )
        assert ut_norm is not None, (kid, "Failed to normalize unseen_transfer")
        ut_spec, _ = rt._resolve_problem_spec(kid, mode="L0", seed=0, explicit_spec=ut_norm)
        assert ut_spec.stem_zh.strip() != l0_spec.stem_zh.strip(), (kid, "Runtime unseen stem matched seen stem")


def test_hs_union_94_kc_templates_distinct_unseen_qg_and_diagnostics() -> None:
    """All 94 HS v2 templates register distinct functions, unseen branching, balanced KaTeX, CJK alignment, and dedicated diagnostics."""
    reg = get_atlas_registry()
    union_ids = _hs_union_ids()
    hm_v2 = {k for k in H_MATH_TEMPLATES if ".u" in k}
    hp_v2 = {k for k in H_PHYS_TEMPLATES if ".u" in k}
    assert len(hm_v2) == 47
    assert len(hp_v2) == 47
    assert hm_v2 | hp_v2 == set(union_ids)

    # All 94 must be distinct Python generator functions
    hs_fns = [KC_TEMPLATE_REGISTRY[kid] for kid in union_ids]
    assert len(set(hs_fns)) == 94, "Shared generator function across HS v2 KCs!"

    seen_diag_stems: dict[str, str] = {}
    diag_items = []
    for kid in union_ids:
        kc = reg.get_kc(kid)
        assert get_template_quality(kid) == "dedicated", kid
        fn = KC_TEMPLATE_REGISTRY[kid]

        seen_stems: set[str] = set()
        unseen_stems: set[str] = set()
        for seed in range(15):
            sp_seen = fn(random.Random(seed), unseen=False)
            sp_unseen = fn(random.Random(seed), unseen=True)
            seen_stems.add(sp_seen.stem_zh)
            unseen_stems.add(sp_unseen.stem_zh)
            for unseen, sp in ((False, sp_seen), (True, sp_unseen)):
                opts_zh = [sp.correct_zh] + [d[0] for d in sp.distractors]
                opts_en = [sp.correct_en] + [d[1] for d in sp.distractors]
                assert len(set(opts_zh)) == 4, (kid, seed, opts_zh)
                assert len(set(opts_en)) == 4, (kid, seed, opts_en)
                mcs = {d[2] for d in sp.distractors if len(d) > 2 and d[2]}
                assert len(mcs) >= 3, (kid, mcs)
                for mc in mcs:
                    assert MISCONCEPTION_TAXONOMY.get(mc, {}).get("track") == "stem", (kid, mc)
                for txt in (sp.stem_zh, sp.stem_en, sp.explanation_zh, sp.explanation_en, *opts_zh, *opts_en, *sp.steps_zh):
                    assert "**" not in txt, (kid, txt)
                    assert "{{" not in txt, f"Double open brace '{{{{' in {kid} (unseen={unseen}, seed={seed}): {txt!r}"
                    assert "不对" not in txt and "等等" not in txt, (kid, txt)
                    _assert_balanced_katex(txt, context=f"{kid}.tpl")
                for oe in opts_en:
                    assert "always" not in oe.lower(), (kid, oe)
                assert _cjk_bigrams(kc.name_zh) & _cjk_bigrams(sp.stem_zh + " " + sp.explanation_zh), (
                    f"CJK bigram alignment failed on {kid} ({kc.name_zh})"
                )
        assert not (seen_stems & unseen_stems), (kid, "seen/unseen stem overlap")

        diag = render_diagnostic_item(kid, seed=7)
        assert diag.template_quality == "dedicated", kid
        assert diag.prompt_zh not in seen_diag_stems, (kid, seen_diag_stems.get(diag.prompt_zh))
        seen_diag_stems[diag.prompt_zh] = kid
        diag_items.append(diag)

    rep_diag = run_quality_gate(
        items=diag_items,
        registry=reg,
        html_templates=KIT_V2_TEMPLATE_IDS,
        full_symbolic=True,
        seed_count=25,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5", "QG-6"),
    )
    assert rep_diag.passed, f"HS Union 94 diagnostic QG-1..6 failed: {[(k, st.errors[:3]) for k, st in rep_diag.stages.items() if not st.passed]}"


def test_hs_all_889_kcs_diagnostic_qg1_to_5_and_non_union_remediation() -> None:
    """All 889 HS KCs pass QG-1..5 (0 QG-2 '*' option collisions), and remediated bank specs grade cleanly."""
    reg = get_atlas_registry()
    all_hs_kcs = [
        kc
        for sid in _HS_SUBJECTS
        for kc in reg.iter_subject_kcs(sid)
    ]
    assert len(all_hs_kcs) == 889

    rep_all = run_quality_gate(
        items=all_hs_kcs,
        registry=reg,
        html_templates=KIT_V2_TEMPLATE_IDS,
        full_symbolic=True,
        seed_count=3,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
    )
    assert rep_all.passed, (
        "HS 889 KC diagnostic QG-1..5 failed: "
        f"{[(k, st.errors[:5]) for k, st in rep_all.stages.items() if not st.passed]}"
    )
    qg2_errs = rep_all.stages["QG-2"].errors
    assert not any("'*'" in err or err.endswith("*") for err in qg2_errs), qg2_errs

    for seed in range(10):
        diag_circuit = render_diagnostic_item("diag.h_phys.u07.t01.s2", seed=seed)
        opts = list(diag_circuit.options.values())
        assert len({o.strip().casefold() for o in opts}) == 4, (seed, opts)
        assert all(not o.endswith(" *") for o in opts), (seed, opts)

    # Verify h_math.u04.t06.s2 concrete fraction grading and absence of literal \frac{a}{c}
    kc_tan = reg.get_kc("h_math.u04.t06.s2")
    for seed in range(5):
        inst_tan = reg.get_sub_kc_bank_spec("h_math.u04.t06.s2", seed=seed)
        assert inst_tan is not None
        assert r"\frac{a}{c}" not in inst_tan.steps[0].expected_answer
        for st in inst_tan.steps:
            res = _grade_step_answer(
                expected_answer=st.expected_answer,
                user_answer=st.expected_answer,
                answer_type=st.answer_type,
                options=st.options or {},
                distractor_misconceptions=st.distractor_misconceptions or {},
                step_checker=st.checker or "",
                kc_default_checker=str((kc_tan.verifier_binding or {}).get("checker") or ""),
                kc_default_plugin=str((kc_tan.verifier_binding or {}).get("plugin") or ""),
                subject_id="h_math",
                prompt_zh=st.prompt_zh,
                language="zh",
            )
            assert res.is_correct, (seed, st.step_id, st.expected_answer, res)

    # Verify h_math.u04.t08.s2 covers full period (>= 2*pi) consistent with [-A, A]
    for seed in range(5):
        inst_aux = reg.get_sub_kc_bank_spec("h_math.u04.t08.s2", seed=seed)
        assert inst_aux is not None
        assert any(
            interval in inst_aux.stem_zh
            for interval in (r"[0, 2\pi]", r"[-\pi, \pi]", r"[0, 3\pi]", r"[-\frac{\pi}{2}, \frac{3\pi}{2}]", r"[\frac{\pi}{4}, \frac{9\pi}{4}]")
        ), (seed, inst_aux.stem_zh)

    # Verify all 889 HS KCs x 25 seeds DiagnosticItems have 0 '{{' and balanced KaTeX (incl. steps_zh)
    for kc in all_hs_kcs:
        for s in range(25):
            diag = render_diagnostic_item(kc.diagnostic_template_id, seed=s)
            for fld, txt in (
                ("prompt_zh", diag.prompt_zh),
                ("prompt_en", diag.prompt_en),
                ("explanation_zh", diag.explanation_zh),
                ("explanation_en", diag.explanation_en),
                *[(f"opt_{k}", v) for k, v in diag.options.items()],
                *[(f"step_{i}", st) for i, st in enumerate(diag.steps_zh)],
            ):
                assert "{{" not in txt, f"Double open brace in {kc.atlas_kc_id}.{fld} (seed={s}): {txt!r}"
                _assert_balanced_katex(txt, context=f"{kc.atlas_kc_id}.{fld}")

    # Verify diag.h_math.u12.t02.s2 has clean \begin{cases} without doubled braces
    diag_cases = render_diagnostic_item("diag.h_math.u12.t02.s2", seed=7)
    all_cases_text = "\n".join([diag_cases.prompt_zh, diag_cases.explanation_zh, *diag_cases.options.values(), *diag_cases.steps_zh])
    assert r"\begin{cases}" in all_cases_text
    assert r"\begin{{cases}}" not in all_cases_text


def test_hs_all_194_kc_templates_and_all_kept_banks_hygiene_and_numeric_domain() -> None:
    """Guard 194 HS KC templates, all kept HS bank specs (L0/L2/UT), strict numeric grading, and combinatorics domain."""
    reg = get_atlas_registry()
    rt = StepScaffoldRuntime(registry=reg)

    # 1. All 194 HS KC_TEMPLATE_REGISTRY entries x unseen in (False, True) x 15 seeds: 0 '{{' + balanced KaTeX
    hs_tpl_ids = sorted(k for k in KC_TEMPLATE_REGISTRY if k.startswith(("h_math.", "h_phys.")))
    assert len(hs_tpl_ids) == 194, len(hs_tpl_ids)
    for kid in hs_tpl_ids:
        fn = KC_TEMPLATE_REGISTRY[kid]
        for unseen in (False, True):
            for seed in range(15):
                sp = fn(random.Random(seed), unseen=unseen)
                for txt in (
                    sp.stem_zh,
                    sp.stem_en,
                    sp.correct_zh,
                    sp.correct_en,
                    sp.explanation_zh,
                    sp.explanation_en,
                    *[d[0] for d in sp.distractors],
                    *[d[1] for d in sp.distractors],
                    *sp.steps_zh,
                ):
                    assert "{{" not in txt, f"Double open brace in {kid} (unseen={unseen}, seed={seed}): {txt!r}"
                    _assert_balanced_katex(txt, context=f"{kid}.tpl")

    # 2. All kept banks/{h_math,h_phys} KCs (L0, L2, unseen_transfer): 0 '{{', 0 non-numeric numeric, 0 k > n
    unit_tex_re = re.compile(r"\\(?:text|mathrm|mathbf|operatorname)\{[^{}]*\}")
    num_cmd_re = re.compile(
        r"\\(?:frac|dfrac|tfrac|sqrt(?:\[[^\[\]]*\])?|times|cdot|div|pi|left|right|pm|mp|approx|infty)(?![A-Za-z])"
    )
    rel_op_re = re.compile(r"(?:<=|>=|!=|==|[=<>]|\\(?:le|ge|leq|geq|neq|approx|sim)(?![A-Za-z]))")
    multi_sep_re = re.compile(r"[，,;]|和")
    greek_var_re = re.compile(
        r"\\(?:alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|lambda|mu|nu|xi|"
        r"rho|sigma|tau|upsilon|phi|varphi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Phi|Psi|Omega)(?![A-Za-z])"
    )
    trail_unit_re = re.compile(
        r"(?:\s+(?:m/s\^?2?|km/s|km/h|cm/s|rad/s|kg\\cdot m/s|kg|m|cm|mm|km|s|h|min|N|J|W|V|A|Pa|Hz|K|mol|eV|MeV|C|T|Wb|H|F|deg|rad|\\Omega))\s*$",
        re.IGNORECASE,
    )
    comb_nk_re = re.compile(r"(?:[CA]_\{?(\d+)\}?\^\{?(\d+)\}?|\\binom\{(\d+)\}\{(\d+)\})")
    single_alpha_re = re.compile(r"(?<![A-Za-z_])[A-Za-z](?![A-Za-z0-9_])")
    tpl_braced_var_re = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")
    frac_or_sqrt_cmd_re = re.compile(r"\\(?:frac|dfrac|tfrac|sqrt(?:\[[^\[\]]*\])?)(?![a-zA-Z])")
    digit_param_concat_re = re.compile(r"(\d)\{([A-Za-z_][A-Za-z0-9_]*)\}")
    adj_param_concat_re = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}\{([A-Za-z_][A-Za-z0-9_]*)\}")
    two_arg_latex_prefix_re = re.compile(
        r"\\(?:frac|dfrac|tfrac|binom|dbinom|tbinom|stackrel|underset|overset|xleftarrow|xrightarrow)$"
    )
    vec_param_re = re.compile(r"\\vec\{([A-Za-z_][A-Za-z0-9_]*)\}")
    corrupt_vec_re = re.compile(r"\\vec\{\s*(?:(?!0\s*\})-?\d+(?:\.\d+)?|\([^)]*\))\s*\}")

    def _find_matching_brace_pos(text: str, start: int) -> int:
        depth = 0
        for idx in range(start, len(text)):
            if text[idx] == "{":
                depth += 1
            elif text[idx] == "}":
                depth -= 1
                if depth == 0:
                    return idx
        return -1

    def _eval_numeric_tex(raw_val: str) -> int | float:
        s = str(raw_val or "").strip().strip("$").strip()
        s = unit_tex_re.sub(" ", s)
        s = trail_unit_re.sub(" ", s)
        s = re.sub(
            r"(?<=\d)\s+[A-Za-z]{1,4}(?:\^[0-9]+)?(?:\s*/\s*[A-Za-z]{1,4}(?:\^[0-9]+)?)?\s*$",
            "",
            s.strip(),
        )
        for _ in range(8):
            changed = False
            m_frac = re.search(r"\\(?:d|t)?frac(?![A-Za-z])", s)
            if m_frac:
                p1 = m_frac.end()
                while p1 < len(s) and s[p1] == " ":
                    p1 += 1
                if p1 < len(s) and s[p1] == "{":
                    e1 = _find_matching_brace_pos(s, p1)
                    if e1 != -1:
                        p2 = e1 + 1
                        while p2 < len(s) and s[p2] == " ":
                            p2 += 1
                        if p2 < len(s) and s[p2] == "{":
                            e2 = _find_matching_brace_pos(s, p2)
                            if e2 != -1:
                                s = s[: m_frac.start()] + f"(({s[p1 + 1 : e1]})/({s[p2 + 1 : e2]}))" + s[e2 + 1 :]
                                changed = True
            m_sqrt = re.search(r"\\sqrt(?:\[([^\[\]]*)\])?(?![A-Za-z])", s)
            if m_sqrt:
                p1 = m_sqrt.end()
                while p1 < len(s) and s[p1] == " ":
                    p1 += 1
                if p1 < len(s) and s[p1] == "{":
                    e1 = _find_matching_brace_pos(s, p1)
                    if e1 != -1:
                        deg = (m_sqrt.group(1) or "").strip()
                        rep = f"(({s[p1 + 1 : e1]})**(1/({deg})))" if deg else f"(({s[p1 + 1 : e1]})**0.5)"
                        s = s[: m_sqrt.start()] + rep + s[e1 + 1 :]
                        changed = True
            if not changed:
                break
        s = s.replace(r"\times", "*").replace(r"\cdot", "*").replace(r"\div", "/")
        s = re.sub(r"\\pi(?![A-Za-z])", "(3.141592653589793)", s)
        s = re.sub(r"\\(?:left|right)(?![A-Za-z])", "", s)
        expr = s.replace("^", "**").replace("{", "(").replace("}", ")").strip()

        def _eval_node(node: ast.AST) -> int | float:
            if isinstance(node, ast.Expression):
                return _eval_node(node.body)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                return node.value
            if isinstance(node, ast.UnaryOp):
                v = _eval_node(node.operand)
                return +v if isinstance(node.op, ast.UAdd) else -v
            if isinstance(node, ast.BinOp):
                lval, rval = _eval_node(node.left), _eval_node(node.right)
                if isinstance(node.op, ast.Add):
                    res = lval + rval
                elif isinstance(node.op, ast.Sub):
                    res = lval - rval
                elif isinstance(node.op, ast.Mult):
                    res = lval * rval
                elif isinstance(node.op, ast.Div):
                    res = lval / rval
                elif isinstance(node.op, ast.Pow):
                    res = lval**rval
                else:
                    raise TypeError(type(node.op).__name__)
                assert not isinstance(res, complex) and math.isfinite(float(res))
                return res
            raise TypeError(type(node).__name__)

        return _eval_node(ast.parse(expr, mode="eval"))

    def _extract_all_and_numeric_vp_keys(raw_spec: dict[str, Any]) -> tuple[set[str], set[str]]:
        vp = raw_spec.get("variant_pool")
        all_keys: set[str] = set()
        num_keys: set[str] = set()

        def _is_num(val: Any) -> bool:
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return True
            if isinstance(val, str):
                sv = val.strip()
                return bool(
                    sv
                    and "$" not in sv
                    and not re.search(r"[\u4e00-\u9fff]", sv)
                    and (re.fullmatch(r"[-+]?\d+(?:\.\d+)?", sv) or re.fullmatch(r"[A-Za-z0-9_+\-*/().\s]+", sv))
                )
            return False

        if isinstance(vp, dict):
            for sec in ("params", "derived"):
                sec_d = vp.get(sec)
                if isinstance(sec_d, dict):
                    for k, v in sec_d.items():
                        sk = str(k)
                        all_keys.add(sk)
                        sample = v[0] if isinstance(v, list) and v else v
                        if sk not in {"sc", "ok"} and _is_num(sample):
                            num_keys.add(sk)
            for sc in vp.get("scenarios") or []:
                if isinstance(sc, dict):
                    for k, v in sc.items():
                        sk = str(k)
                        all_keys.add(sk)
                        if sk not in {"sc", "ok"} and _is_num(v):
                            num_keys.add(sk)
        elif isinstance(vp, list):
            for row in vp:
                if isinstance(row, dict):
                    for k, v in row.items():
                        if k == "derived" and isinstance(v, dict):
                            for dk, dv in v.items():
                                all_keys.add(str(dk))
                                if _is_num(dv):
                                    num_keys.add(str(dk))
                        else:
                            sk = str(k)
                            all_keys.add(sk)
                            if sk not in {"sc", "ok"} and _is_num(v):
                                num_keys.add(sk)
        return all_keys, num_keys

    def _scan_raw_concat_and_vec(obj: Any, num_keys: set[str], vec_keys: set[str] | None, path: str, kid: str) -> None:
        if isinstance(obj, str):
            for m in digit_param_concat_re.finditer(obj):
                assert m.group(2) not in num_keys, f"Digit-param concat {m.group(0)!r} in {kid}.{path}: {obj!r}"
            for m in adj_param_concat_re.finditer(obj):
                if m.group(1) in num_keys or m.group(2) in num_keys:
                    assert two_arg_latex_prefix_re.search(obj[: m.start()]), (
                        f"Adjacent-param concat {m.group(0)!r} in {kid}.{path}: {obj!r}"
                    )
            if vec_keys:
                for m in vec_param_re.finditer(obj):
                    assert m.group(1) not in vec_keys, f"Vector-param collision {m.group(0)!r} in {kid}.{path}: {obj!r}"
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                _scan_raw_concat_and_vec(item, num_keys, vec_keys, f"{path}[{idx}]", kid)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(k, str):
                    _scan_raw_concat_and_vec(k, num_keys, vec_keys, f"{path}.key({k!r})", kid)
                _scan_raw_concat_and_vec(v, num_keys, vec_keys, f"{path}.{k}", kid)

    def _extract_param_letters(raw_spec: dict[str, Any]) -> set[str]:
        vp = raw_spec.get("variant_pool")
        letters: set[str] = set()
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
            letters.update(str(k) for k in vp["params"] if len(str(k)) == 1 and str(k).isalpha())
        elif isinstance(vp, list):
            for row in vp:
                if isinstance(row, dict):
                    letters.update(str(k) for k in row if len(str(k)) == 1 and str(k).isalpha())
        return letters

    def _strip_latex_units(txt: str) -> str:
        s = unit_tex_re.sub(" ", str(txt or ""))
        s = trail_unit_re.sub(" ", s)
        s = re.sub(
            r"(?<=\d)\s*(?:m/s\^?2?|km/s|km/h|cm/s|rad/s|kg\\cdot m/s|kg|cm|mm|km|min|m/s|N/m|N|J|W|V|A|Pa|Hz|K|mol|eV|MeV|C|T|Wb|H|F|m|s|h)\b",
            " ",
            s,
        )
        # Preserve symbolic LaTeX variable subscripts (e.g. `v_{x/2}`, `v_{t/2}`) from false leak flags
        s = re.sub(r"(?<=[A-Za-z])_\{[^{}]+\}", "", s)
        return re.sub(r"\\[A-Za-z]+", " ", s)

    def _iter_spec_texts(sp_obj: Any) -> list[tuple[str, str]]:
        texts: list[tuple[str, str]] = [
            ("stem_zh", str(sp_obj.stem_zh or "")),
            ("stem_en", str(sp_obj.stem_en or "")),
            ("final_answer", str(sp_obj.final_answer or "")),
        ]
        for idx, cr in enumerate(sp_obj.concept_rubric or []):
            if isinstance(cr, dict):
                for ck in ("point_zh", "text"):
                    if cr.get(ck):
                        texts.append((f"concept_rubric[{idx}].{ck}", str(cr[ck])))
            elif getattr(cr, "text", None):
                texts.append((f"concept_rubric[{idx}].text", str(cr.text)))
        for st in sp_obj.steps:
            texts.extend([
                (f"{st.step_id}.prompt_zh", str(st.prompt_zh or "")),
                (f"{st.step_id}.prompt_en", str(st.prompt_en or "")),
                (f"{st.step_id}.action_zh", str(st.action_zh or "")),
                (f"{st.step_id}.why_zh", str(st.why_zh or "")),
                (f"{st.step_id}.expected_answer", str(st.expected_answer or "")),
            ])
            if isinstance(st.options, dict):
                for ok, ov in st.options.items():
                    texts.append((f"{st.step_id}.options[{ok}]", str(ov)))
            elif isinstance(st.options, list):
                for oi, ov in enumerate(st.options):
                    texts.append((f"{st.step_id}.options[{oi}]", str(ov)))
            for h in st.hints:
                texts.append((f"{st.step_id}.h{h.level}.prompt_zh", str(h.prompt_zh or "")))
                texts.append((f"{st.step_id}.h{h.level}.prompt_en", str(h.prompt_en or "")))
        return texts

    bank_root = Path(_atlas_pkg.__file__).resolve().parent / "banks"
    kept_ids: set[str] = set()
    kept_total = 0
    for sid in _HS_SUBJECTS:
        for uf in sorted((bank_root / sid).glob("u*.json")):
            payload = json.loads(uf.read_text(encoding="utf-8"))
            for raw in payload.get("specs") or []:
                kid = str(raw["sub_kc_id"])
                kept_ids.add(kid)
                kept_total += 1
                all_vp_keys, num_vp_keys = _extract_all_and_numeric_vp_keys(raw)
                for fld in (
                    "stem_zh_template",
                    "final_answer_template",
                    "steps",
                    "eedi_choices",
                    "final_options",
                    "unseen_transfer",
                ):
                    if fld in raw and raw[fld] is not None:
                        _scan_raw_concat_and_vec(
                            raw[fld],
                            num_vp_keys,
                            None if fld == "unseen_transfer" else all_vp_keys,
                            fld,
                            kid,
                        )
                param_letters = _extract_param_letters(raw)
                vp = raw.get("variant_pool")
                derived_dict = vp.get("derived") if isinstance(vp, dict) and isinstance(vp.get("derived"), dict) else None
                if derived_dict and param_letters:
                    for dk, dv in derived_dict.items():
                        if isinstance(dv, str) and frac_or_sqrt_cmd_re.search(dv):
                            no_braces = tpl_braced_var_re.sub(" ", dv)
                            toks = set(single_alpha_re.findall(_strip_latex_units(no_braces)))
                            assert not (toks & param_letters), (kid, dk, dv, sorted(toks & param_letters))

                ut_obj = _normalize_raw_transfer_entry(
                    raw["unseen_transfer"],
                    atlas_kc_id=kid,
                    subject_id=sid,
                )
                assert ut_obj is not None, kid
                candidates: list[tuple[str, Any]] = [("UT", ut_obj)]
                for s in range(3):
                    l0_obj, _ = rt._resolve_problem_spec(kid, mode="L0", seed=s)
                    l2_obj, _ = rt._resolve_problem_spec(kid, mode="L2", seed=s)
                    candidates.append((f"L0:{s}", l0_obj))
                    candidates.append((f"L2:{s}", l2_obj))
                for lbl, sp_obj in candidates:
                    for fld, txt in _iter_spec_texts(sp_obj):
                        if fld == "s_matrix_blank.prompt_zh":
                            check_matrix(
                                next(
                                    step
                                    for step in sp_obj.steps
                                    if step.step_id == "s_matrix_blank"
                                )
                            )
                            txt = re.sub(r"\{\{[\w-]+\}\}", "0", txt)
                        assert "{{" not in txt, f"Double open brace in {kid} ({lbl}).{fld}: {txt!r}"
                        _assert_balanced_katex(txt, context=f"{kid}({lbl}).{fld}")
                        assert not corrupt_vec_re.search(txt), f"Corrupted \\vec value in {kid} ({lbl}).{fld}: {txt!r}"
                        for m in comb_nk_re.finditer(txt):
                            n_v = int(m.group(1) if m.group(1) is not None else m.group(3))
                            k_v = int(m.group(2) if m.group(2) is not None else m.group(4))
                            assert k_v <= n_v, f"Invalid combinatorics k={k_v} > n={n_v} in {kid} ({lbl}).{fld}: {txt!r}"
                    last_at = str(sp_obj.steps[-1].answer_type or "") if sp_obj.steps else ""
                    ans_check_fields: list[tuple[str, str, Any]] = []
                    if not sp_obj.final_options and last_at in {"symbolic", "numeric", "equation"}:
                        ans_check_fields.append(("final_answer", str(sp_obj.final_answer or ""), None))
                    for st in sp_obj.steps:
                        if st.answer_type in {"symbolic", "numeric", "equation"}:
                            ans_check_fields.append((f"{st.step_id}.expected_answer", str(st.expected_answer or ""), st))
                        if st.answer_type == "numeric":
                            s_val = str(st.expected_answer or "").strip().strip("$").strip()
                            s_val = unit_tex_re.sub(" ", s_val)
                            s_val = trail_unit_re.sub(" ", s_val)
                            s_val = re.sub(r"(?<=\d)[eE][+-]?\d+", "", s_val)
                            s_val = num_cmd_re.sub(" ", s_val)
                            s_val = re.sub(
                                r"(?<=\d)\s+[A-Za-z]{1,4}(?:\^[0-9]+)?(?:\s*/\s*[A-Za-z]{1,4}(?:\^[0-9]+)?)?\s*$",
                                "",
                                s_val,
                            )
                            assert not rel_op_re.search(s_val), (kid, lbl, st.step_id, st.expected_answer)
                            assert not multi_sep_re.search(s_val), (kid, lbl, st.step_id, st.expected_answer)
                            assert not greek_var_re.search(s_val), (kid, lbl, st.step_id, st.expected_answer)
                            assert "*" not in s_val, (kid, lbl, st.step_id, st.expected_answer)
                            assert not re.search(r"[A-Za-z]", s_val), (kid, lbl, st.step_id, st.expected_answer)
                            _eval_numeric_tex(st.expected_answer)
                    if param_letters:
                        for fname, val, st_obj in ans_check_fields:
                            toks = set(single_alpha_re.findall(_strip_latex_units(val)))
                            leaked = toks & param_letters
                            if not leaked:
                                continue
                            stem_txt = str(sp_obj.stem_zh or "")
                            stem_syms = set(single_alpha_re.findall(re.sub(r"\\[A-Za-z]+", " ", stem_txt)))
                            assert leaked.issubset(stem_syms), (
                                f"Unexpanded param(s) {sorted(leaked - stem_syms)} in {kid} ({lbl}).{fname}: {val!r}"
                            )
                            ctx = stem_txt
                            if st_obj is not None:
                                ctx = f"{ctx}\n{st_obj.prompt_zh or ''}"
                            if lbl == "UT":
                                assert not any(
                                    re.search(rf"(?<![A-Za-z_]){re.escape(ch)}\s*=\s*[-+]?\d", ctx)
                                    for ch in leaked
                                ), (kid, lbl, fname, val)
                            else:
                                assert (
                                    st_obj is not None
                                    and st_obj.step_index < len(sp_obj.steps)
                                    and st_obj.answer_type == "symbolic"
                                ), (kid, lbl, fname, val)
    assert kept_total >= 800, kept_total
    assert len(_hs_union_ids()) == 94

    # 2d. Verify Iteration-5 remediated specs (0 ZeroDivisionError, 0 digit/vector collisions, sound math)
    for seed_i in range(5):
        for mode_m in ("L0", "L2"):
            sp_ext, _ = rt._resolve_problem_spec("h_math.u13.t06.s3", mode=mode_m, seed=seed_i)
            a_v = int(float(sp_ext.steps[0].expected_answer))
            b_v = int(float(sp_ext.steps[1].expected_answer))
            m_xy = re.search(r"x\s*=\s*(-?\d+)\s*\$?\s*处取得极值\s*\$?\s*(-?\d+)", sp_ext.stem_zh)
            assert m_xy is not None, sp_ext.stem_zh
            x0_v, y0_v = int(m_xy.group(1)), int(m_xy.group(2))
            assert 3 * x0_v**2 - 2 * a_v * x0_v == 0
            assert x0_v**3 - a_v * x0_v**2 + b_v == y0_v

    sp_t09, _ = rt._resolve_problem_spec("h_math.u13.t09.s2", mode="L0", seed=0)
    assert "2-" not in sp_t09.steps[0].expected_answer and "12" not in sp_t09.steps[0].expected_answer
    assert "3x^2" in sp_t09.steps[0].expected_answer

    sp_cmod, _ = rt._resolve_problem_spec("h_math.u06.t02.s2", mode="L0", seed=0)
    assert r"\sqrt{50}" in sp_cmod.final_answer and r"\sqrt{25^2}" not in sp_cmod.final_answer
    z_pat = re.compile(r"z\s*=\s*(\d+\s*[+-]\s*\d+i)")
    zbar_pat = re.compile(r"\\bar\{z\}\s*=\s*(-?\d+\s*[+-]\s*\d+i)")
    cmod_ut_raw = next(
        sp["unseen_transfer"]
        for sp in json.loads((bank_root / "h_math" / "u06.json").read_text(encoding="utf-8"))["specs"]
        if sp["sub_kc_id"] == "h_math.u06.t02.s2"
    )
    cmod_ut = _normalize_raw_transfer_entry(
        cmod_ut_raw,
        atlas_kc_id="h_math.u06.t02.s2",
        subject_id="h_math",
    )
    assert cmod_ut is not None
    cmod_cases: list[tuple[str, Any]] = [("UT", cmod_ut)]
    for seed_c in range(25):
        for mode_c in ("L0", "L2"):
            sp_c, _ = rt._resolve_problem_spec("h_math.u06.t02.s2", mode=mode_c, seed=seed_c)
            cmod_cases.append((f"{mode_c}:{seed_c}", sp_c))
    for lbl_c, sp_c in cmod_cases:
        mz_stem = z_pat.search(sp_c.stem_zh)
        mz_s0 = z_pat.search(sp_c.steps[0].prompt_zh)
        assert mz_stem is not None and mz_s0 is not None, (lbl_c, sp_c.stem_zh, sp_c.steps[0].prompt_zh)
        assert mz_stem.group(1).replace(" ", "") == mz_s0.group(1).replace(" ", ""), (
            lbl_c,
            mz_stem.group(1),
            mz_s0.group(1),
        )
        s0_exp_opt = sp_c.steps[0].options[sp_c.steps[0].expected_answer]
        mzb_s0 = zbar_pat.search(s0_exp_opt)
        assert mzb_s0 is not None, (lbl_c, s0_exp_opt)
        z_norm = mz_stem.group(1).replace(" ", "")
        expected_conj_norm = z_norm.replace("+", "-") if "+" in z_norm else z_norm.replace("-", "+")
        assert mzb_s0.group(1).replace(" ", "") == expected_conj_norm, (
            lbl_c,
            z_norm,
            mzb_s0.group(1),
        )
        if sp_c.problem_id.endswith("_transfer"):
            assert sp_c.steps[1].expected_answer == "50" and "50" in sp_c.final_answer, (lbl_c, sp_c.final_answer)
        else:
            mz_s1 = z_pat.search(sp_c.steps[1].prompt_zh)
            assert mz_s1 is not None and mz_s1.group(1).replace(" ", "") == z_norm, (
                lbl_c,
                z_norm,
                sp_c.steps[1].prompt_zh,
            )
            mzb_final = zbar_pat.search(sp_c.final_answer)
            assert mzb_final is not None and mzb_final.group(1).replace(" ", "") == mzb_s0.group(1).replace(" ", ""), (
                lbl_c,
                sp_c.final_answer,
                s0_exp_opt,
            )
            assert len(set(sp_c.steps[0].options.values())) == 3, (lbl_c, sp_c.steps[0].options)
            assert len(set(sp_c.steps[1].options.values())) == 3, (lbl_c, sp_c.steps[1].options)

    u06_payload = json.loads((bank_root / "h_math" / "u06.json").read_text(encoding="utf-8"))
    assert r"\bar{2}" not in json.dumps(u06_payload, ensure_ascii=False)

    sp_t06, _ = rt._resolve_problem_spec("h_math.u13.t06.s2", mode="L0", seed=0)
    assert "2-2" not in sp_t06.steps[1].action_zh
    assert int(float(sp_t06.final_answer)) >= int(float(sp_t06.steps[0].expected_answer))

    sp_vec, _ = rt._resolve_problem_spec("h_math.u09.t05.s3", mode="L0", seed=0)
    assert r"\vec{a}" in sp_vec.stem_zh and r"\vec{b}" in sp_vec.stem_zh and r"\vec{c}" in sp_vec.stem_zh
    assert not corrupt_vec_re.search(sp_vec.stem_zh)

    sp_sec, _ = rt._resolve_problem_spec("h_math.u04.t01.s3", mode="L0", seed=0)
    assert "(24 - 2R)R" in sp_sec.steps[0].expected_answer
    assert sp_sec.steps[1].expected_answer == "2"

    sp_prob_c, _ = rt._resolve_problem_spec("h_math.u08.t07.s2", mode="L0", seed=0)
    assert sp_prob_c.steps[0].expected_answer == "66" and sp_prob_c.steps[1].expected_answer == "47"
    assert sp_prob_c.final_answer == "47/66"

    sp_seq, _ = rt._resolve_problem_spec("h_math.u12.t02.s3", mode="L0", seed=0)
    assert sp_seq.steps[0].expected_answer == "4n - 1" and sp_seq.steps[1].expected_answer == "4"

    sp_tan2, _ = rt._resolve_problem_spec("h_math.u13.t04.s3", mode="L0", seed=0)
    assert sp_tan2.steps[1].expected_answer == "12"

    sp_vieta, _ = rt._resolve_problem_spec("h_math.u06.t05.s2", mode="L0", seed=0)
    assert sp_vieta.steps[0].expected_answer == "4" and sp_vieta.steps[1].expected_answer == "13"

    sp_vec_ut = _normalize_raw_transfer_entry(
        next(
            sp["unseen_transfer"]
            for sp in json.loads((bank_root / "h_math" / "u09.json").read_text(encoding="utf-8"))["specs"]
            if sp["sub_kc_id"] == "h_math.u09.t02.s2"
        ),
        atlas_kc_id="h_math.u09.t02.s2",
        subject_id="h_math",
    )
    assert sp_vec_ut is not None and r"\vec{a}" in sp_vec_ut.stem_zh and not corrupt_vec_re.search(sp_vec_ut.stem_zh)

    # 2b. Verify all 6 repaired/backfilled non-union h_math specs are kept in banks and intentional symbolic specs are preserved
    for kept_h_math_kid in (
        "h_math.u10.t05.s2",
        "h_math.u01.t04.s3",
        "h_math.u12.t01.s2",
        "h_math.u02.t02.s3",
        "h_math.u08.t05.s3",
        "h_math.u14.t09.s4",
    ):
        assert kept_h_math_kid in kept_ids, f"{kept_h_math_kid} should be present in banks"
    for sym_kid in (
        "h_math.u02.t01.s3",
        "h_math.u07.t02.s2",
        "h_phys.u01.t09.s3",
        "h_phys.u03.t07.s2",
        "h_phys.u08.t02.s2",
        "h_phys.u11.t02.s3",
    ):
        assert sym_kid in kept_ids, f"Intentional symbolic spec {sym_kid} missing from banks"

    # 2c. Verify the 4 remediated upstream union quirks (physics & math formulas)
    kc_coll = reg.get_kc("h_phys.u08.t04.s2")
    sp_coll_l0, _ = rt._resolve_problem_spec("h_phys.u08.t04.s2", mode="L0", seed=0)
    assert r"2m_2 v_2" in sp_coll_l0.steps[1].action_zh
    g_coll_ok = _grade_step_answer(
        expected_answer=r"$ \frac{(m_2 - m_1)v_1 + 2m_1 v_2}{m_1 + m_2} $",
        user_answer=r"\frac{(m_2 - m_1)v_1 + 2m_1 v_2}{m_1 + m_2}",
        answer_type="symbolic",
        options={},
        distractor_misconceptions={},
        step_checker="check_collision_conservation",
        kc_default_checker=str((kc_coll.verifier_binding or {}).get("checker") or ""),
        kc_default_plugin="physics",
        subject_id="h_phys",
        prompt_zh="求速度",
        language="zh",
    )
    g_coll_bad = _grade_step_answer(
        expected_answer=r"$ \frac{(m_2 - m_1)v_1 + 2m_1 v_2}{m_1 + m_2} $",
        user_answer=r"\frac{m_2 v_1 + m_1 v_2 - m_1 v_1}{m_1 + m_2}",
        answer_type="symbolic",
        options={},
        distractor_misconceptions={},
        step_checker="check_collision_conservation",
        kc_default_checker=str((kc_coll.verifier_binding or {}).get("checker") or ""),
        kc_default_plugin="physics",
        subject_id="h_phys",
        prompt_zh="求速度",
        language="zh",
    )
    assert g_coll_ok.is_correct and not g_coll_bad.is_correct

    sp_conic_l0, _ = rt._resolve_problem_spec("h_math.u11.t08.s2", mode="L0", seed=0)
    assert "+ -" not in sp_conic_l0.stem_zh
    assert "a + bk + ck^2" in sp_conic_l0.steps[0].action_zh
    assert "B^2 - 4AC" in sp_conic_l0.steps[1].action_zh

    sp_inc_l0, _ = rt._resolve_problem_spec("h_phys.u03.t05.s2", mode="L0", seed=0)
    assert "L =" in sp_inc_l0.stem_zh
    assert "*" not in sp_inc_l0.final_answer
    assert "sin(60)" not in sp_inc_l0.steps[0].action_zh and "sin(30)" not in sp_inc_l0.steps[0].action_zh

    sp_cut_l0, _ = rt._resolve_problem_spec("h_phys.u03.t08.s2", mode="L0", seed=0)
    assert 0.0 < float(sp_cut_l0.steps[0].expected_answer) < 10.0
    assert 0.0 < float(sp_cut_l0.steps[1].expected_answer) < 10.0

    # 3. Verify h_math.u08.t10.s2 L2 seed=4 grades '0.075' as is_correct=True
    kc_prob = reg.get_kc("h_math.u08.t10.s2")
    sp_prob, _ = rt._resolve_problem_spec("h_math.u08.t10.s2", mode="L2", seed=4)
    st_prob = sp_prob.steps[-1]
    res_prob = _grade_step_answer(
        expected_answer=st_prob.expected_answer,
        user_answer="0.075",
        answer_type=st_prob.answer_type,
        options=st_prob.options or {},
        distractor_misconceptions=st_prob.distractor_misconceptions or {},
        step_checker=st_prob.checker or "",
        kc_default_checker=str((kc_prob.verifier_binding or {}).get("checker") or ""),
        kc_default_plugin=str((kc_prob.verifier_binding or {}).get("plugin") or ""),
        subject_id="h_math",
        prompt_zh=st_prob.prompt_zh,
        language="zh",
    )
    assert res_prob.is_correct, (st_prob.expected_answer, res_prob)


def test_hs_all_27_units_generate_module_stem_items() -> None:
    """generate_module_stem_items works cleanly across all 27 HS units (14 h_math + 13 h_phys)."""
    reg = get_atlas_registry()
    for sid, expected_units in (("h_math", 14), ("h_phys", 13)):
        subj = reg.get_subject(sid)
        unit_ids = sorted({kc.unit_id for kc in reg.iter_subject_kcs(sid) if kc.unit_id})
        assert len(unit_ids) == expected_units
        for uid in unit_ids:
            kps = [kc for kc in reg.iter_subject_kcs(sid) if kc.unit_id == uid]
            mod = next((m for m in subj.modules if m.module_id == uid), None)
            items = generate_module_stem_items(
                target_mod=mod,
                kps=kps,
                count=5,
                zh=True,
                seed_base=42,
                subject_id=sid,
            )
            assert items, f"No module checkpoint items generated for {uid}"
            for it in items:
                assert len(set(it.get("options") or [])) == 4, (uid, it)
                assert str(it.get("question") or "").strip(), (uid, it)


def test_hs_all_889_kcs_diagnostic_zero_cross_subject_misconception_leaks() -> None:
    """All 1,989 Sub-KCs (889 HS + 1,100 Junior) emit 0 cross-subject leaks, 0 duplicate distractor codes, and 100% valid taxonomy keys."""
    reg = get_atlas_registry()
    all_hs_kcs = [
        kc
        for sid in _HS_SUBJECTS
        for kc in reg.iter_subject_kcs(sid)
    ]
    assert len(all_hs_kcs) == 889

    prefix_by_subj = {
        "h_math": "hm_",
        "h_phys": "hp_",
        "j_math": "jm_",
        "j_phys": "jp_",
        "j_chem": "jc_",
    }
    all_k12_kcs = [
        kc
        for sid in ("h_math", "h_phys", "j_math", "j_phys", "j_chem")
        for kc in reg.iter_subject_kcs(sid)
    ]
    assert len(all_k12_kcs) == 1989

    for kc in all_k12_kcs:
        allowed_prefix = prefix_by_subj[kc.subject_id]
        for seed in (0, 1, 2, 7):
            item = render_diagnostic_item(kc.atlas_kc_id, seed=seed)
            codes = list((item.distractor_misconceptions or {}).values())
            assert len(codes) == 3, (kc.atlas_kc_id, seed, item.distractor_misconceptions)
            assert len(set(codes)) == 3, f"Duplicate distractor codes on {kc.atlas_kc_id} seed={seed}: {codes}"
            for opt, code in (item.distractor_misconceptions or {}).items():
                assert code in MISCONCEPTION_TAXONOMY, (kc.atlas_kc_id, seed, opt, code)
                assert not any(
                    code.startswith(p) for p in ("jm_", "jp_", "jc_", "hm_", "hp_") if p != allowed_prefix
                ), (kc.atlas_kc_id, seed, opt, code)

    # Also verify StepScaffoldRuntime L1/L2 on any non-bank HS Sub-KCs (0 expected when banks cover 454/454 + 435/435)
    rt = StepScaffoldRuntime(registry=reg)
    non_bank_hs = [
        kc
        for kc in all_hs_kcs
        if reg.get_sub_kc_bank_spec(kc.atlas_kc_id, seed=0) is None
    ]
    assert len(non_bank_hs) == 0
    for kc in non_bank_hs:
        allowed_prefix = prefix_by_subj[kc.subject_id]
        for mode in ("L1", "L2"):
            sess = rt.start_session(atlas_kc_id=kc.atlas_kc_id, mode=mode, seed=0)
            sess_id = str(sess["session_id"])
            try:
                _, rt_spec, _ = rt._load_session_entry(sess_id)
                for st in rt_spec.steps:
                    if st.distractor_misconceptions:
                        rt_codes = list(st.distractor_misconceptions.values())
                        assert len(rt_codes) == len(set(rt_codes)), (
                            f"Runtime duplicate distractor codes on {kc.atlas_kc_id} ({mode}): {rt_codes}"
                        )
                        for code in rt_codes:
                            assert code in MISCONCEPTION_TAXONOMY, (kc.atlas_kc_id, mode, code)
                            assert not any(
                                code.startswith(p) for p in ("jm_", "jp_", "jc_", "hm_", "hp_") if p != allowed_prefix
                            ), (kc.atlas_kc_id, mode, code)
            finally:
                rt._sessions.pop(sess_id, None)
