"""Full symbolic quality-gate verification of University Flagship-48 + Anchor-95 union (129 Sub-KCs)."""

from __future__ import annotations

import ast
import json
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
from deeptutor.learning.atlas.kc_templates.u_calc import TEMPLATES as U_CALC_TEMPLATES
from deeptutor.learning.atlas.kc_templates.u_linalg import TEMPLATES as U_LINALG_TEMPLATES
from deeptutor.learning.atlas.kc_templates.u_prob import TEMPLATES as U_PROB_TEMPLATES
from deeptutor.learning.atlas.quality_gate import run_quality_gate
from deeptutor.services.practice.card_quality import has_unbalanced_math_or_markdown
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.stem_checkpoint_bank import (
    _MODULE_BANK,
    generate_module_stem_items,
)
from deeptutor.services.practice.step_scaffold_runtime import (
    StepScaffoldRuntime,
    _grade_step_answer,
    _normalize_raw_transfer_entry,
)

# 48 University §6 Flagship exemplars (16 u_calc.u01 + 16 u_linalg.u07 + 16 u_prob.u08-u10)
FLAGSHIP_48_IDS: tuple[str, ...] = (
    # u_calc.u01 (16)
    "u_calc.u01.t02.s1",
    "u_calc.u01.t03.s1",
    "u_calc.u01.t03.s3",
    "u_calc.u01.t04.s2",
    "u_calc.u01.t05.s2",
    "u_calc.u01.t05.s3",
    "u_calc.u01.t06.s2",
    "u_calc.u01.t06.s4",
    "u_calc.u01.t07.s2",
    "u_calc.u01.t08.s1",
    "u_calc.u01.t08.s3",
    "u_calc.u01.t09.s3",
    "u_calc.u01.t11.s2",
    "u_calc.u01.t12.s2",
    "u_calc.u01.t14.s1",
    "u_calc.u01.t14.s4",
    # u_linalg.u07 (16)
    "u_linalg.u07.t01.s1",
    "u_linalg.u07.t02.s1",
    "u_linalg.u07.t02.s2",
    "u_linalg.u07.t03.s1",
    "u_linalg.u07.t04.s2",
    "u_linalg.u07.t05.s2",
    "u_linalg.u07.t06.s2",
    "u_linalg.u07.t07.s2",
    "u_linalg.u07.t08.s1",
    "u_linalg.u07.t08.s3",
    "u_linalg.u07.t09.s1",
    "u_linalg.u07.t09.s3",
    "u_linalg.u07.t10.s2",
    "u_linalg.u07.t11.s1",
    "u_linalg.u07.t12.s1",
    "u_linalg.u07.t13.s1",
    # u_prob.u08-u10 (16)
    "u_prob.u08.t02.s2",
    "u_prob.u08.t04.s2",
    "u_prob.u08.t06.s1",
    "u_prob.u08.t06.s2",
    "u_prob.u08.t08.s1",
    "u_prob.u08.t10.s2",
    "u_prob.u09.t01.s1",
    "u_prob.u09.t03.s2",
    "u_prob.u09.t04.s2",
    "u_prob.u09.t06.s2",
    "u_prob.u09.t09.s3",
    "u_prob.u10.t01.s3",
    "u_prob.u10.t02.s2",
    "u_prob.u10.t03.s2",
    "u_prob.u10.t04.s1",
    "u_prob.u10.t10.s2",
)

_UNIV_SUBJECTS: tuple[str, ...] = ("u_calc", "u_linalg", "u_prob")
_RAW_PLACEHOLDER_RE = re.compile(r"(?:\$\{[^{}]+\}|\{\{[^{}]*\}\}|\{[^{}]+\})")
_JS_TEMPLATE_VAR_RE = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}")
_LATEX_CMD_BRACE_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|stackrel|underset|overset|binom|dbinom|tbinom)\{[^{}]*\}\{[^{}]*\}"
    r"|\\begin\{(?:array|tabular)\}\{[^{}]*\}"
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


def _univ_union_ids() -> list[str]:
    reg = get_atlas_registry()
    anchors = {
        kc.atlas_kc_id
        for sid in _UNIV_SUBJECTS
        for kc in reg.iter_subject_kcs(sid)
        if kc.is_placement_anchor
    }
    return sorted(set(FLAGSHIP_48_IDS) | anchors)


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


def test_univ_flagship_48_and_anchor_95_union_atlas_and_banks() -> None:
    """All 48 University flagships + 95 anchors (=129 Sub-KCs) are dedicated_verified and present in s2b_unit_bank_v1 banks."""
    reg = get_atlas_registry()
    assert len(FLAGSHIP_48_IDS) == 48
    anchors = [
        kc.atlas_kc_id
        for sid in _UNIV_SUBJECTS
        for kc in reg.iter_subject_kcs(sid)
        if kc.is_placement_anchor
    ]
    assert len(anchors) == 95
    assert sum(1 for k in anchors if k.startswith("u_calc.")) == 34
    assert sum(1 for k in anchors if k.startswith("u_linalg.")) == 29
    assert sum(1 for k in anchors if k.startswith("u_prob.")) == 32

    union_ids = _univ_union_ids()
    assert len(union_ids) == 129
    assert sum(1 for k in union_ids if k.startswith("u_calc.")) == 47
    assert sum(1 for k in union_ids if k.startswith("u_linalg.")) == 42
    assert sum(1 for k in union_ids if k.startswith("u_prob.")) == 40

    bank_root = Path(_atlas_pkg.__file__).resolve().parent / "banks"
    seen_bank_ids: dict[str, Path] = {}
    raw_specs_by_id: dict[str, dict[str, Any]] = {}
    subj_counts: dict[str, int] = {"u_calc": 0, "u_linalg": 0, "u_prob": 0}
    js_leaks: list[tuple[str, str]] = []
    for sid, expected_units, expected_specs in (("u_calc", 12, 469), ("u_linalg", 10, 356), ("u_prob", 11, 375)):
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
        assert subj_counts[sid] == expected_specs, f"Expected {expected_specs} specs in {sid}, got {subj_counts[sid]}"

    assert not js_leaks, f"JS template ${{var}} leaks found in University banks: {js_leaks[:5]}"
    assert len(seen_bank_ids) == 1200, f"Expected 1200 University bank specs, got {len(seen_bank_ids)}"

    all_ut_stems: dict[str, list[str]] = {}
    for uf in sorted(bank_root.rglob("u*.json")):
        payload = json.loads(uf.read_text(encoding="utf-8"))
        for raw in payload.get("specs") or []:
            ut_stem = str((raw.get("unseen_transfer") or {}).get("stem_zh") or "").strip()
            if ut_stem:
                all_ut_stems.setdefault(ut_stem, []).append(str(raw.get("sub_kc_id") or ""))
    dup_ut_stems = {k: v for k, v in all_ut_stems.items() if len(v) > 1}
    assert not dup_ut_stems, f"Duplicate unseen_transfer.stem_zh across banks: {dup_ut_stems}"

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
            assert sum(1 for r in inst.concept_rubric if (r.get("required") if isinstance(r, dict) else r.required)) >= 2, (
                kid,
                inst.concept_rubric,
            )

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


def test_univ_union_129_banks_pass_qg1_to_6_and_l2_10_seeds_full_symbolic() -> None:
    """All 129 University union targets pass QG-1..6 across 25 L0 seeds under --full-symbolic plus 10 L2 seeds QG-1..5."""
    reg = get_atlas_registry()
    union_ids = _univ_union_ids()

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
    assert rep_l0.passed, f"Univ Union 129 L0 QG-1..6 failed: {[(k, st.errors[:3]) for k, st in rep_l0.stages.items() if not st.passed]}"

    rep_l2 = run_quality_gate(
        items=l2_items,
        registry=reg,
        html_templates=KIT_V2_TEMPLATE_IDS,
        full_symbolic=True,
        seed_count=10,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
    )
    assert rep_l2.passed, f"Univ Union 129 L2 QG-1..5 failed: {[(k, st.errors[:3]) for k, st in rep_l2.stages.items() if not st.passed]}"


def test_univ_union_129_step_scaffold_runtime_l0_l2_hint2_and_unseen_transfer() -> None:
    """StepScaffoldRuntime works end-to-end (L1, L2, Hint 2 sub_scaffold, self-grade, unseen_transfer, 0 option collisions) across seeds."""
    reg = get_atlas_registry()
    rt = StepScaffoldRuntime(registry=reg)
    union_ids = _univ_union_ids()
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


def test_univ_union_129_kc_templates_distinct_unseen_qg_and_diagnostics() -> None:
    """All 129 University v2 templates register distinct functions, >=3 variants, unseen branching, balanced KaTeX, CJK alignment, and dedicated diagnostics."""
    reg = get_atlas_registry()
    union_ids = _univ_union_ids()
    uc_v2 = {k for k in U_CALC_TEMPLATES if ".u" in k}
    ul_v2 = {k for k in U_LINALG_TEMPLATES if ".u" in k}
    up_v2 = {k for k in U_PROB_TEMPLATES if ".u" in k}
    assert len(uc_v2) == 47
    assert len(ul_v2) == 42
    assert len(up_v2) == 40
    assert uc_v2 | ul_v2 | up_v2 == set(union_ids)

    # All 129 must be distinct Python generator functions
    univ_fns = [KC_TEMPLATE_REGISTRY[kid] for kid in union_ids]
    assert len(set(univ_fns)) == 129, "Shared generator function across University v2 KCs!"

    prefix_by_subj = {"u_calc": "uc_", "u_linalg": "ul_", "u_prob": "up_"}
    other_prefixes = ("jm_", "jp_", "jc_", "hm_", "hp_", "hc_", "hb_", "uc_", "ul_", "up_")

    seen_diag_stems: dict[str, str] = {}
    diag_items = []
    for kid in union_ids:
        kc = reg.get_kc(kid)
        assert get_template_quality(kid) == "dedicated", kid
        fn = KC_TEMPLATE_REGISTRY[kid]
        allowed_prefix = prefix_by_subj[kc.subject_id]

        # Ensure >= 3 stem variants across 25 seeds for both seen and unseen
        assert len({fn(random.Random(s), unseen=False).stem_zh for s in range(25)}) >= 3, (kid, "low seen variation")
        assert len({fn(random.Random(s), unseen=True).stem_zh for s in range(25)}) >= 3, (kid, "low unseen variation")

        seen_stems: set[str] = set()
        unseen_stems: set[str] = set()
        for seed in range(25):
            sp_seen = fn(random.Random(seed), unseen=False)
            sp_unseen = fn(random.Random(seed), unseen=True)
            seen_stems.add(sp_seen.stem_zh)
            unseen_stems.add(sp_unseen.stem_zh)
            for unseen, sp in ((False, sp_seen), (True, sp_unseen)):
                opts_zh = [sp.correct_zh] + [d[0] for d in sp.distractors]
                opts_en = [sp.correct_en] + [d[1] for d in sp.distractors]
                assert len(set(opts_zh)) == 4, (kid, unseen, seed, opts_zh)
                assert len(set(opts_en)) == 4, (kid, unseen, seed, opts_en)
                assert len(sp.steps_zh) == 3, (kid, unseen, seed, sp.steps_zh)
                mcs = {d[2] for d in sp.distractors if len(d) > 2 and d[2]}
                assert len(mcs) >= 3, (kid, mcs)
                for mc in mcs:
                    assert MISCONCEPTION_TAXONOMY.get(mc, {}).get("track") == "stem", (kid, mc)
                    assert not any(
                        mc.startswith(p) for p in other_prefixes if p != allowed_prefix
                    ), (kid, mc)
                for txt in (sp.stem_zh, sp.stem_en, sp.explanation_zh, sp.explanation_en, *opts_zh, *opts_en, *sp.steps_zh):
                    assert "**" not in txt, (kid, txt)
                    assert "{{" not in txt, f"Double open brace '{{{{' in {kid} (unseen={unseen}, seed={seed}): {txt!r}"
                    leaked_phs = _RAW_PLACEHOLDER_RE.findall(_strip_valid_latex_braces(txt))
                    assert not leaked_phs, (
                        f"Raw placeholder {leaked_phs} in {kid} (unseen={unseen}, seed={seed}): {txt!r}"
                    )
                    assert "不对" not in txt and "等等" not in txt, (kid, txt)
                    _assert_balanced_katex(txt, context=f"{kid}.tpl")
                for oe in opts_en:
                    assert "always" not in oe.lower(), (kid, oe)
                assert _cjk_bigrams(kc.name_zh) & _cjk_bigrams(sp.stem_zh + " " + sp.explanation_zh), (
                    f"CJK bigram alignment failed on {kid} ({kc.name_zh}, unseen={unseen})"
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
    assert rep_diag.passed, f"Univ Union 129 diagnostic QG-1..6 failed: {[(k, st.errors[:3]) for k, st in rep_diag.stages.items() if not st.passed]}"


def test_univ_all_1200_kcs_diagnostic_qg1_to_5_and_zero_cross_subject_leaks() -> None:
    """All 1,200 University KCs pass QG-1..5 across 25 seeds with 0 '*' collisions, 0 '**', 0 '{{', and 0 cross-subject leaks."""
    reg = get_atlas_registry()
    all_univ_kcs = [
        kc
        for sid in _UNIV_SUBJECTS
        for kc in reg.iter_subject_kcs(sid)
    ]
    assert len(all_univ_kcs) == 1200

    rep_all = run_quality_gate(
        items=all_univ_kcs,
        registry=reg,
        html_templates=KIT_V2_TEMPLATE_IDS,
        full_symbolic=True,
        seed_count=25,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
    )
    assert rep_all.passed, (
        "Univ 1200 KC diagnostic QG-1..5 failed: "
        f"{[(k, st.errors[:5]) for k, st in rep_all.stages.items() if not st.passed]}"
    )
    qg2_errs = rep_all.stages["QG-2"].errors
    assert not any("'*'" in err or err.endswith("*") for err in qg2_errs), qg2_errs

    prefix_by_subj = {"u_calc": "uc_", "u_linalg": "ul_", "u_prob": "up_"}
    all_prefixes = ("jm_", "jp_", "jc_", "hm_", "hp_", "hc_", "hb_", "uc_", "ul_", "up_")

    for kc in all_univ_kcs:
        allowed_prefix = prefix_by_subj[kc.subject_id]
        for s in range(25):
            diag = render_diagnostic_item(kc.diagnostic_template_id, seed=s)
            opts = list(diag.options.values())
            assert len({o.strip().casefold() for o in opts}) == 4, (kc.atlas_kc_id, s, opts)
            assert all(not o.endswith(" *") and o != "*" for o in opts), (kc.atlas_kc_id, s, opts)
            codes = list((diag.distractor_misconceptions or {}).values())
            assert len(codes) == 3 and len(set(codes)) == 3, (kc.atlas_kc_id, s, codes)
            for opt, code in (diag.distractor_misconceptions or {}).items():
                assert code in MISCONCEPTION_TAXONOMY, (kc.atlas_kc_id, s, opt, code)
                assert not any(code.startswith(p) for p in all_prefixes if p != allowed_prefix), (
                    kc.atlas_kc_id,
                    s,
                    opt,
                    code,
                )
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


def test_univ_all_33_units_generate_module_stem_items() -> None:
    """generate_module_stem_items works across all 33 University v2 units (zh=True/False) and _MODULE_BANK stays at 391."""
    assert len({fn for lst in _MODULE_BANK.values() for fn in lst}) == 391

    reg = get_atlas_registry()
    total_units = 0
    for sid, expected_units in (("u_calc", 12), ("u_linalg", 10), ("u_prob", 11)):
        subj = reg.get_subject(sid)
        unit_ids = sorted({kc.unit_id for kc in reg.iter_subject_kcs(sid) if kc.unit_id})
        assert len(unit_ids) == expected_units, (sid, len(unit_ids))
        total_units += len(unit_ids)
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
    assert total_units == 33


def test_u_calc_templates_no_sign_inversion_and_no_plain_double_braces() -> None:
    """AST & taxonomy guard: zero 'sign_inversion' in u_calc.py and zero plain string literals with '{{' across u_calc/u_linalg/u_prob."""
    tpl_dir = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "kc_templates"
    uc_src = (tpl_dir / "u_calc.py").read_text(encoding="utf-8")
    assert "sign_inversion" not in uc_src, "sign_inversion must not appear in u_calc.py"

    for fname in ("u_calc.py", "u_linalg.py", "u_prob.py"):
        fpath = tpl_dir / fname
        tree = ast.parse(fpath.read_text(encoding="utf-8"))
        parents = {id(c): par for par in ast.walk(tree) for c in ast.iter_child_nodes(par)}

        def _in_fstr(node: ast.AST) -> bool:
            cur = node
            while id(cur) in parents:
                cur = parents[id(cur)]
                if isinstance(cur, ast.JoinedStr):
                    return True
            return False

        bad_lines = [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and not _in_fstr(node)
            and "{{" in node.value
        ]
        assert not bad_lines, f"Plain string literals with '{{{{' in {fname}: lines {bad_lines}"
