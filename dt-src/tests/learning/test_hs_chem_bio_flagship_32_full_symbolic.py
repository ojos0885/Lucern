"""Full symbolic quality-gate verification of High-School Chem & Bio Flagship-32 + Anchor-67 union (91 Sub-KCs)."""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import random
import re
from types import SimpleNamespace
from typing import Any

import deeptutor.learning.atlas as _atlas_pkg
from deeptutor.learning.atlas import (
    get_atlas_registry,
    render_diagnostic_item,
)
from deeptutor.learning.atlas.diagnostic_templates import get_template_quality
from deeptutor.learning.atlas.html_templates import KIT_V2_TEMPLATE_IDS
from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY
from deeptutor.learning.atlas.kc_templates.h_bio import TEMPLATES as H_BIO_TEMPLATES
from deeptutor.learning.atlas.kc_templates.h_chem import TEMPLATES as H_CHEM_TEMPLATES
from deeptutor.learning.atlas.quality_gate import run_quality_gate
from deeptutor.services.practice.card_quality import has_unbalanced_math_or_markdown
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.stem_checkpoint_bank import (
    generate_module_stem_items,
    resolve_stem_subject_and_module,
)
from deeptutor.services.practice.step_scaffold_runtime import (
    StepScaffoldRuntime,
    _grade_step_answer,
    _normalize_raw_transfer_entry,
)

# 32 High-School Chem/Bio Flagship exemplars (16 h_chem.u07-u08 + 16 h_bio.u06)
FLAGSHIP_32_IDS: tuple[str, ...] = (
    # h_chem.u07-u08 (16)
    "h_chem.u07.t01.s2",
    "h_chem.u07.t02.s2",
    "h_chem.u07.t03.s2",
    "h_chem.u07.t04.s1",
    "h_chem.u07.t05.s2",
    "h_chem.u07.t06.s2",
    "h_chem.u07.t07.s2",
    "h_chem.u07.t08.s2",
    "h_chem.u07.t09.s3",
    "h_chem.u07.t10.s2",
    "h_chem.u08.t01.s1",
    "h_chem.u08.t01.s2",
    "h_chem.u08.t03.s2",
    "h_chem.u08.t04.s2",
    "h_chem.u08.t07.s3",
    "h_chem.u08.t08.s1",
    # h_bio.u06 (16)
    "h_bio.u06.t01.s1",
    "h_bio.u06.t01.s2",
    "h_bio.u06.t02.s1",
    "h_bio.u06.t02.s3",
    "h_bio.u06.t03.s1",
    "h_bio.u06.t03.s3",
    "h_bio.u06.t05.s2",
    "h_bio.u06.t06.s2",
    "h_bio.u06.t06.s4",
    "h_bio.u06.t07.s2",
    "h_bio.u06.t08.s1",
    "h_bio.u06.t08.s3",
    "h_bio.u06.t09.s1",
    "h_bio.u06.t10.s3",
    "h_bio.u06.t11.s2",
    "h_bio.u06.t12.s2",
)

_HS_CB_SUBJECTS: tuple[str, ...] = ("h_chem", "h_bio")
_RAW_PLACEHOLDER_RE = re.compile(r"(?:\$\{[^{}]+\}|\{\{[^{}]*\}\}|\{[^{}]+\})")
_JS_TEMPLATE_VAR_RE = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}")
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


def _hs_cb_union_ids() -> list[str]:
    reg = get_atlas_registry()
    anchors = {
        kc.atlas_kc_id
        for sid in _HS_CB_SUBJECTS
        for kc in reg.iter_subject_kcs(sid)
        if kc.is_placement_anchor
    }
    return sorted(set(FLAGSHIP_32_IDS) | anchors)


def _scan_js_template_leaks(obj: Any, path: str, out: list[tuple[str, str]]) -> None:
    if isinstance(obj, str):
        if _JS_TEMPLATE_VAR_RE.search(obj):
            out.append((path, obj))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _scan_js_template_leaks(item, f"{path}[{idx}]", out)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and _JS_TEMPLATE_VAR_RE.search(k):
                out.append((f"{path}.key({k!r})", k))
            _scan_js_template_leaks(v, f"{path}.{k}", out)


def test_hs_cb_flagship_32_and_anchor_67_union_atlas_and_banks() -> None:
    """All 32 HS Chem/Bio flagships + 67 anchors (=91 Sub-KCs) are dedicated_verified and present in s2b_unit_bank_v1 banks."""
    reg = get_atlas_registry()
    assert len(FLAGSHIP_32_IDS) == 32
    anchors = [
        kc.atlas_kc_id
        for sid in _HS_CB_SUBJECTS
        for kc in reg.iter_subject_kcs(sid)
        if kc.is_placement_anchor
    ]
    assert len(anchors) == 67
    union_ids = _hs_cb_union_ids()
    assert len(union_ids) == 91
    assert sum(1 for k in union_ids if k.startswith("h_chem.")) == 45
    assert sum(1 for k in union_ids if k.startswith("h_bio.")) == 46

    bank_root = Path(_atlas_pkg.__file__).resolve().parent / "banks"
    seen_bank_ids: dict[str, Path] = {}
    raw_specs_by_id: dict[str, dict[str, Any]] = {}
    subj_counts: dict[str, int] = {"h_chem": 0, "h_bio": 0}
    js_leaks: list[tuple[str, str]] = []
    for sid, expected_units, min_specs in (("h_chem", 13, 414), ("h_bio", 12, 376)):
        subj_dir = bank_root / sid
        unit_files = sorted(subj_dir.glob("u*.json"))
        assert len(unit_files) == expected_units, f"Expected {expected_units} files in {subj_dir}, got {len(unit_files)}"
        for uf in unit_files:
            payload = json.loads(uf.read_text(encoding="utf-8"))
            _scan_js_template_leaks(payload, f"{sid}/{uf.name}", js_leaks)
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
                subj_counts[sid] += 1
        assert subj_counts[sid] >= min_specs, f"Expected >= {min_specs} specs in {sid}, got {subj_counts[sid]}"

    assert not js_leaks, f"JS template ${{var}} leaks found in Chem/Bio banks: {js_leaks[:5]}"
    assert len(seen_bank_ids) >= 790, f"Expected >= 790 HS Chem/Bio bank specs, got {len(seen_bank_ids)}"

    for kid in union_ids:
        kc = reg.get_kc(kid)
        assert kc.template_quality == "dedicated_verified", (kid, kc.template_quality)
        assert len(kc.misconception_codes) >= 2, (kid, kc.misconception_codes)
        assert kid in seen_bank_ids, f"Missing union bank spec for {kid}"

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


def test_hs_cb_union_91_banks_pass_qg1_to_6_and_l2_10_seeds_full_symbolic() -> None:
    """All 91 HS Chem/Bio union targets pass QG-1..6 across 25 L0 seeds under --full-symbolic plus 10 L2 seeds QG-1..5."""
    reg = get_atlas_registry()
    union_ids = _hs_cb_union_ids()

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
    assert rep_l0.passed, f"HS CB Union 91 L0 QG-1..6 failed: {[(k, st.errors[:3]) for k, st in rep_l0.stages.items() if not st.passed]}"

    rep_l2 = run_quality_gate(
        items=l2_items,
        registry=reg,
        html_templates=KIT_V2_TEMPLATE_IDS,
        full_symbolic=True,
        seed_count=10,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
    )
    assert rep_l2.passed, f"HS CB Union 91 L2 QG-1..5 failed: {[(k, st.errors[:3]) for k, st in rep_l2.stages.items() if not st.passed]}"


def test_hs_cb_union_91_step_scaffold_runtime_l0_l2_hint2_and_unseen_transfer() -> None:
    """StepScaffoldRuntime works end-to-end (L1, L2, Hint 2 sub_scaffold, self-grade, unseen_transfer, 0 option collisions) across seeds."""
    reg = get_atlas_registry()
    rt = StepScaffoldRuntime(registry=reg)
    union_ids = _hs_cb_union_ids()
    bank_root = Path(_atlas_pkg.__file__).resolve().parent / "banks"

    for kid in union_ids:
        kc = reg.get_kc(kid)
        for seed in range(3):
            l0_spec, _ = rt._resolve_problem_spec(kid, mode="L0", seed=seed)
            l2_spec, _ = rt._resolve_problem_spec(kid, mode="L2", seed=seed)
            assert len(l0_spec.steps) >= 2 and len(l2_spec.steps) >= 2

            for mode_lbl, spec_obj in (("L0", l0_spec), ("L2", l2_spec)):
                for st in spec_obj.steps:
                    if isinstance(st.options, dict) and st.options:
                        opt_vals = [str(v).strip().casefold() for v in st.options.values()]
                        assert len(set(opt_vals)) == len(opt_vals), (kid, mode_lbl, seed, st.step_id, st.options)
                    ok_res = _grade_step_answer(
                        expected_answer=st.expected_answer,
                        user_answer=st.expected_answer,
                        answer_type=st.answer_type,
                        options=st.options or {},
                        distractor_misconceptions=st.distractor_misconceptions or {},
                        step_checker=st.checker or "",
                        kc_default_checker=str((kc.verifier_binding or {}).get("checker") or ""),
                        kc_default_plugin=str((kc.verifier_binding or {}).get("plugin") or ""),
                        subject_id=spec_obj.subject_id,
                        prompt_zh=st.prompt_zh,
                        language="zh",
                        quantity_kind=st.quantity_kind,
                        enforce_target_unit=st.enforce_target_unit,
                        unit_suffix=st.unit_suffix,
                    )
                    assert ok_res.is_correct, (
                        f"Expected answer failed on {kid}.{st.step_id} ({mode_lbl} seed={seed}): "
                        f"{st.expected_answer!r} -> {ok_res}"
                    )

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

        bank_file = bank_root / kc.subject_id / f"{reg._normalize_unit_slug(kc.unit_id)}.json"
        raw_payload = json.loads(bank_file.read_text(encoding="utf-8"))
        raw_entry = next(sp for sp in raw_payload["specs"] if sp["sub_kc_id"] == kid)
        ut_norm = _normalize_raw_transfer_entry(
            raw_entry["unseen_transfer"],
            atlas_kc_id=kid,
            subject_id=kc.subject_id,
        )
        assert ut_norm is not None, (kid, "Failed to normalize unseen_transfer")
        l0_seed0, _ = rt._resolve_problem_spec(kid, mode="L0", seed=0)
        ut_spec, _ = rt._resolve_problem_spec(kid, mode="L0", seed=0, explicit_spec=ut_norm)
        assert ut_spec.stem_zh.strip() != l0_seed0.stem_zh.strip(), (kid, "Runtime unseen stem matched seen stem")


def test_hs_cb_union_91_kc_templates_distinct_unseen_qg_and_diagnostics() -> None:
    """All 91 HS Chem/Bio v2 templates register distinct functions, unseen branching, balanced KaTeX, CJK alignment, and dedicated diagnostics."""
    reg = get_atlas_registry()
    union_ids = _hs_cb_union_ids()
    hc_v2 = {k for k in H_CHEM_TEMPLATES if ".u" in k}
    hb_v2 = {k for k in H_BIO_TEMPLATES if ".u" in k}
    assert len(hc_v2) == 45
    assert len(hb_v2) == 46
    assert hc_v2 | hb_v2 == set(union_ids)

    # All 91 must be distinct Python generator functions
    cb_fns = [KC_TEMPLATE_REGISTRY[kid] for kid in union_ids]
    assert len(set(cb_fns)) == 91, "Shared generator function across HS Chem/Bio v2 KCs!"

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
    assert rep_diag.passed, f"HS CB Union 91 diagnostic QG-1..6 failed: {[(k, st.errors[:3]) for k, st in rep_diag.stages.items() if not st.passed]}"


def test_hs_cb_all_803_kcs_diagnostic_qg1_to_5_and_render_hygiene() -> None:
    """All 803 HS Chem/Bio KCs pass QG-1..5 (0 QG-2 '*' option collisions) and render with 0 '**', 0 '{{', and balanced KaTeX."""
    reg = get_atlas_registry()
    all_cb_kcs = [
        kc
        for sid in _HS_CB_SUBJECTS
        for kc in reg.iter_subject_kcs(sid)
    ]
    assert len(all_cb_kcs) == 803

    rep_all = run_quality_gate(
        items=all_cb_kcs,
        registry=reg,
        html_templates=KIT_V2_TEMPLATE_IDS,
        full_symbolic=True,
        seed_count=25,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
    )
    assert rep_all.passed, (
        "HS CB 803 KC diagnostic QG-1..5 failed: "
        f"{[(k, st.errors[:5]) for k, st in rep_all.stages.items() if not st.passed]}"
    )
    qg2_errs = rep_all.stages["QG-2"].errors
    assert not any("'*'" in err or err.endswith("*") for err in qg2_errs), qg2_errs

    # Spot-check the 4 fixed QG-2 diagnostic generators across 25 seeds
    for chk_kid in (
        "h_chem.u01.t08.s2",  # check_limiting_reagent
        "h_chem.u06.t02.s2",  # check_thermochem_hess
        "h_chem.u06.t06.s2",  # check_reaction_rate
        "h_bio.u07.t02.s2",   # check_free_dntp_and_isotope
    ):
        for seed in range(25):
            diag_chk = render_diagnostic_item(chk_kid, seed=seed)
            opts = list(diag_chk.options.values())
            assert len({o.strip().casefold() for o in opts}) == 4, (chk_kid, seed, opts)
            assert all(not o.endswith(" *") for o in opts), (chk_kid, seed, opts)

    # Verify all 803 HS Chem/Bio KCs x 25 seeds DiagnosticItems have 0 '**', 0 '{{', and balanced KaTeX
    for kc in all_cb_kcs:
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
                assert "**" not in txt, f"Markdown '**' in {kc.atlas_kc_id}.{fld} (seed={s}): {txt!r}"
                assert "{{" not in txt, f"Double open brace in {kc.atlas_kc_id}.{fld} (seed={s}): {txt!r}"
                _assert_balanced_katex(txt, context=f"{kc.atlas_kc_id}.{fld}")


def test_hs_cb_all_177_kc_templates_and_all_kept_banks_hygiene_and_numeric_domain() -> None:
    """Guard 177 HS Chem/Bio KC templates, all kept Chem/Bio bank specs (L0/L2/UT), and strict numeric grading."""
    reg = get_atlas_registry()
    rt = StepScaffoldRuntime(registry=reg)

    # 1. All 177 HS Chem/Bio KC_TEMPLATE_REGISTRY entries x unseen in (False, True) x 15 seeds
    cb_tpl_ids = sorted(k for k in KC_TEMPLATE_REGISTRY if k.startswith(("h_chem.", "h_bio.")))
    assert len(cb_tpl_ids) == 177, len(cb_tpl_ids)
    for kid in cb_tpl_ids:
        fn = KC_TEMPLATE_REGISTRY[kid]
        for unseen in (False, True):
            for seed in range(15):
                sp = fn(random.Random(seed), unseen=unseen)
                opts_zh = [sp.correct_zh] + [d[0] for d in sp.distractors]
                opts_en = [sp.correct_en] + [d[1] for d in sp.distractors]
                assert len(set(opts_zh)) == 4, (kid, unseen, seed, opts_zh)
                assert len(set(opts_en)) == 4, (kid, unseen, seed, opts_en)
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
                    assert "**" not in txt, f"Markdown '**' in {kid} (unseen={unseen}, seed={seed}): {txt!r}"
                    assert "{{" not in txt, f"Double open brace in {kid} (unseen={unseen}, seed={seed}): {txt!r}"
                    assert "不对" not in txt and "等等" not in txt, (kid, unseen, seed, txt)
                    _assert_balanced_katex(txt, context=f"{kid}.tpl")
                for oe in opts_en:
                    assert "always" not in oe.lower(), (kid, unseen, seed, oe)

    # 2. All kept banks/{h_chem,h_bio} KCs (L0, L2, unseen_transfer): 0 '{{', 0 non-numeric numeric, 0 param leaks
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
        r"(?:\s+(?:mol/L|kJ/mol|g/mol|个/mL|m/s\^?2?|km/s|km/h|cm/s|rad/s|kg\\cdot m/s|kg|mg|ug|g|mL|L|kPa|MPa|Pa|pm|nm|mm|cm|km|m|s|h|min|N|kJ|J|W|mV|V|A|Hz|K|mol|eV|MeV|C|T|Wb|H|F|deg|rad|\\Omega))\s*$",
        re.IGNORECASE,
    )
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
            r"(?<=\d)\s*(?:mol/L|kJ/mol|g/mol|个/mL|m/s\^?2?|km/s|km/h|cm/s|rad/s|kg\\cdot m/s|kg|mg|ug|g|mL|L|kPa|MPa|Pa|pm|nm|mm|cm|km|m|s|h|min|N|kJ|J|W|mV|V|A|Hz|K|mol|eV|MeV|C|T|Wb|H|F|deg|rad)\b",
            " ",
            s,
        )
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
    for sid in _HS_CB_SUBJECTS:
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
                        assert "{{" not in txt, f"Double open brace in {kid} ({lbl}).{fld}: {txt!r}"
                        _assert_balanced_katex(txt, context=f"{kid}({lbl}).{fld}")
                        assert not corrupt_vec_re.search(txt), f"Corrupted \\vec value in {kid} ({lbl}).{fld}: {txt!r}"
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
    assert kept_total >= 790, kept_total
    assert len(_hs_cb_union_ids()) == 91


def test_hs_cb_all_25_units_generate_module_stem_items_and_hb_b4_resolution() -> None:
    """generate_module_stem_items works cleanly across all 25 HS Chem/Bio units (zh=True/False) and HB-B4 resolution holds."""
    reg = get_atlas_registry()
    for sid, expected_units in (("h_chem", 13), ("h_bio", 12)):
        subj = reg.get_subject(sid)
        unit_ids = sorted({kc.unit_id for kc in reg.iter_subject_kcs(sid) if kc.unit_id})
        assert len(unit_ids) == expected_units
        for uid in unit_ids:
            kps = [kc for kc in reg.iter_subject_kcs(sid) if kc.unit_id == uid]
            mod = next((m for m in subj.modules if m.module_id == uid), None)
            for zh in (True, False):
                items = generate_module_stem_items(
                    target_mod=mod,
                    kps=kps,
                    count=5,
                    zh=zh,
                    seed_base=42,
                    subject_id=sid,
                )
                assert len(items) == 5, (uid, zh, len(items))
                assert any(it.get("is_unseen_transfer") for it in items), (uid, zh, "missing unseen_transfer")
                for it in items:
                    opts = it.get("options") or {}
                    assert len(set(opts.values())) == 4, (uid, zh, it)
                    assert it.get("expected_answer") in opts, (uid, zh, it)
                    q_txt = str(it.get("question") or "").strip()
                    assert q_txt, (uid, zh, it)
                    _assert_balanced_katex(q_txt, context=f"{uid}.zh={zh}")

    # HB-B4 resolution check: HS Bio immunology/antibiotic module resolves to h_bio.u09,
    # while clinical medicine / pathology prescription module is excluded as (None, None).
    bio_imm_mod = SimpleNamespace(
        id="custom_hs_bio_imm",
        name="人体的免疫调节与疫苗免疫",
        objective="掌握体液免疫、细胞免疫与抗原抗体特异性结合",
    )
    bio_imm_kps = [
        SimpleNamespace(id="kb1", name="体液免疫与抗体产生机制", atlas_kc_id="", subject_id=""),
    ]
    assert resolve_stem_subject_and_module(None, bio_imm_mod, bio_imm_kps) == ("h_bio", "h_bio.u09")

    clinical_mod = SimpleNamespace(
        id="custom_clinical_med",
        name="内科学：临床病理与抗生素规范化治疗",
        objective="掌握住院患者临床诊断与抗菌药物处方方案",
    )
    clinical_kps = [
        SimpleNamespace(id="km1", name="细菌感染抗生素临床选药与不良反应", atlas_kc_id="", subject_id=""),
    ]
    assert resolve_stem_subject_and_module(None, clinical_mod, clinical_kps) == (None, None)


def test_k12_all_2792_kcs_diagnostic_zero_cross_subject_misconception_leaks() -> None:
    """All 2,792 K-12 Sub-KCs across 7 subjects emit 0 cross-subject leaks, 0 duplicate distractor codes, and 100% valid taxonomy keys."""
    reg = get_atlas_registry()
    all_cb_kcs = [
        kc
        for sid in _HS_CB_SUBJECTS
        for kc in reg.iter_subject_kcs(sid)
    ]
    assert len(all_cb_kcs) == 803

    prefix_by_subj = {
        "h_chem": "hc_",
        "h_bio": "hb_",
        "h_math": "hm_",
        "h_phys": "hp_",
        "j_math": "jm_",
        "j_phys": "jp_",
        "j_chem": "jc_",
    }
    all_prefixes = tuple(prefix_by_subj.values())
    all_k12_kcs = [
        kc
        for sid in ("h_chem", "h_bio", "h_math", "h_phys", "j_math", "j_phys", "j_chem")
        for kc in reg.iter_subject_kcs(sid)
    ]
    assert len(all_k12_kcs) == 2792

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
                    code.startswith(p) for p in all_prefixes if p != allowed_prefix
                ), (kc.atlas_kc_id, seed, opt, code)

    # Also verify StepScaffoldRuntime L1/L2 on any non-bank Chem/Bio Sub-KCs
    rt = StepScaffoldRuntime(registry=reg)
    non_bank_cb = [
        kc
        for kc in all_cb_kcs
        if reg.get_sub_kc_bank_spec(kc.atlas_kc_id, seed=0) is None
    ]
    for kc in non_bank_cb:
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
                                code.startswith(p) for p in all_prefixes if p != allowed_prefix
                            ), (kc.atlas_kc_id, mode, code)
            finally:
                rt._sessions.pop(sess_id, None)
