"""Full-symbolic (QG-1..6, 25-seed) certification for the 48 Junior Flagships + 94 KST Anchors (134 unique)."""

from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path
import random
import re
import textwrap
from types import SimpleNamespace
from typing import Any

from deeptutor.learning.atlas import KIT_V2_TEMPLATE_IDS, get_atlas_registry
from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY
from deeptutor.learning.atlas.quality_gate import run_quality_gate
from deeptutor.learning.models import LearningProgress
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.stem_checkpoint_bank import generate_module_stem_items
from deeptutor.services.practice.step_scaffold_runtime import (
    StepScaffoldRuntime,
    _grade_step_answer,
    _normalize_raw_transfer_entry,
)
from tests.learning.matrix_steps import check_matrix

_ATLAS_DIR = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas"
_BANKS_DIR = _ATLAS_DIR / "banks"

FLAGSHIP_48_IDS: tuple[str, ...] = (
    # j_math.u11 (16)
    "j_math.u11.t02.s2",
    "j_math.u11.t03.s1",
    "j_math.u11.t03.s3",
    "j_math.u11.t03.s4",
    "j_math.u11.t04.s1",
    "j_math.u11.t05.s2",
    "j_math.u11.t06.s3",
    "j_math.u11.t08.s1",
    "j_math.u11.t09.s1",
    "j_math.u11.t09.s3",
    "j_math.u11.t10.s1",
    "j_math.u11.t11.s1",
    "j_math.u11.t11.s2",
    "j_math.u11.t12.s2",
    "j_math.u11.t13.s1",
    "j_math.u11.t13.s4",
    # j_phys.u07 (16)
    "j_phys.u07.t01.s2",
    "j_phys.u07.t02.s2",
    "j_phys.u07.t03.s2",
    "j_phys.u07.t03.s3",
    "j_phys.u07.t04.s2",
    "j_phys.u07.t05.s2",
    "j_phys.u07.t06.s1",
    "j_phys.u07.t06.s2",
    "j_phys.u07.t07.s1",
    "j_phys.u07.t08.s2",
    "j_phys.u07.t09.s2",
    "j_phys.u07.t10.s1",
    "j_phys.u07.t10.s2",
    "j_phys.u07.t11.s3",
    "j_phys.u07.t12.s2",
    "j_phys.u07.t13.s2",
    # j_chem (16 = 12 u05 + u06/u07/u08/u09)
    "j_chem.u05.t01.s1",
    "j_chem.u05.t01.s2",
    "j_chem.u05.t01.s3",
    "j_chem.u05.t02.s1",
    "j_chem.u05.t02.s2",
    "j_chem.u05.t02.s3",
    "j_chem.u05.t03.s1",
    "j_chem.u05.t03.s3",
    "j_chem.u05.t04.s2",
    "j_chem.u05.t05.s1",
    "j_chem.u05.t06.s2",
    "j_chem.u05.t08.s1",
    "j_chem.u06.t05.s4",
    "j_chem.u07.t07.s2",
    "j_chem.u08.t08.s1",
    "j_chem.u09.t09.s2",
)


def _load_bank_index() -> dict[str, dict]:
    index: dict[str, dict] = {}
    for sid in ("j_math", "j_phys", "j_chem"):
        unit_files = sorted((_BANKS_DIR / sid).glob("u*.json"))
        assert unit_files, f"No sharded bank files found under {_BANKS_DIR / sid}"
        for bf in unit_files:
            payload = json.loads(bf.read_text(encoding="utf-8"))
            assert payload.get("schema_version") == "s2b_unit_bank_v1"
            assert payload.get("subject_id") == sid
            assert payload.get("unit_id") == f"{sid}.{bf.stem}"
            for entry in payload.get("specs", []):
                kid = str(entry.get("sub_kc_id") or "")
                assert kid
                index[kid] = entry
    return index


def test_junior_flagship_48_and_anchors_94_bank_presence_and_structure() -> None:
    reg = get_atlas_registry()
    bank_index = _load_bank_index()

    anchors_by_subj: dict[str, list[str]] = {"j_math": [], "j_phys": [], "j_chem": []}
    for sid in ("j_math", "j_phys", "j_chem"):
        for kc in reg.iter_subject_kcs(sid):
            if kc.is_placement_anchor:
                anchors_by_subj[sid].append(kc.atlas_kc_id)

    assert len(anchors_by_subj["j_math"]) == 34
    assert len(anchors_by_subj["j_phys"]) == 32
    assert len(anchors_by_subj["j_chem"]) == 28
    all_anchors = [kid for kids in anchors_by_subj.values() for kid in kids]
    assert len(all_anchors) == 94

    flagships = set(FLAGSHIP_48_IDS)
    assert len(flagships) == 48
    union_134 = sorted(flagships | set(all_anchors))
    assert len(union_134) == 134

    for kid in union_134:
        kc = reg.get_kc(kid)
        assert kc.template_quality == "dedicated_verified", (
            f"Expected dedicated_verified on {kid}, got {kc.template_quality!r}"
        )
        assert kid in bank_index, f"Missing {kid} from sharded banks/"
        raw_bank = bank_index[kid]
        assert raw_bank.get("supports_unseen_transfer") is True
        assert raw_bank.get("unseen_transfer"), f"Missing unseen_transfer block on {kid}"

        insts = [reg.get_sub_kc_bank_spec(kid, seed=s) for s in range(5)]
        assert all(x is not None for x in insts), f"Failed bank instantiation on {kid}"
        assert len({x.stem_zh for x in insts if x is not None}) >= 2, f"No seed variation on {kid}"

        sample = insts[0]
        assert sample is not None
        assert sample.supports_unseen_transfer is True
        assert 2 <= len(sample.steps) <= 4, f"Expected 2..4 steps on {kid}, got {len(sample.steps)}"

        step_misconceptions: set[str] = set()
        for step in sample.steps:
            assert len(step.hints) == 3, f"Expected 3-level hints on {kid}.{step.step_id}"
            assert [h.level for h in step.hints] == [1, 2, 3], (
                f"Expected hint levels [1, 2, 3] on {kid}.{step.step_id}"
            )
            hint2 = step.hints[1]
            assert hint2.kind == "sub_scaffold"
            assert hint2.sub_answer_type in {"numeric", "symbolic", "equation", "choice", "short"}
            assert hint2.sub_expected.strip() != ""
            assert hint2.sub_checker.strip() != ""

            for mc in step.distractor_misconceptions.values():
                assert mc in MISCONCEPTION_TAXONOMY, f"Unregistered misconception {mc!r} on {kid}"
                step_misconceptions.add(mc)

        assert len(step_misconceptions) >= 3, (
            f"Expected >= 3 distinct misconceptions across steps on {kid}, got {step_misconceptions}"
        )
        if kc.kp_type in {"concept", "design"}:
            assert len(sample.concept_rubric) >= 3, (
                f"Expected >= 3 concept_rubric items on {kc.kp_type} {kid}, got {len(sample.concept_rubric)}"
            )


def test_junior_flagship_48_and_anchors_94_pass_qg1_to_6_full_symbolic() -> None:
    reg = get_atlas_registry()
    anchors = [
        kc.atlas_kc_id
        for sid in ("j_math", "j_phys", "j_chem")
        for kc in reg.iter_subject_kcs(sid)
        if kc.is_placement_anchor
    ]
    union_134 = sorted(set(FLAGSHIP_48_IDS) | set(anchors))
    assert len(union_134) == 134

    materialized_specs = []
    for kid in union_134:
        for seed in range(25):
            spec = reg.get_sub_kc_bank_spec(kid, seed=seed)
            assert spec is not None, f"Failed to instantiate {kid} at seed={seed}"
            materialized_specs.append(spec)

    report = run_quality_gate(
        items=materialized_specs,
        registry=reg,
        html_templates=KIT_V2_TEMPLATE_IDS,
        full_symbolic=True,
        seed_count=25,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5", "QG-6"),
    )
    all_errors = [
        f"{stage.stage}: {err}"
        for stage in report.stages.values()
        for err in stage.errors
    ]
    assert report.passed, "QG-1..6 full-symbolic failures:\n" + "\n".join(all_errors[:20])
    assert report.seed_count == 25


def test_stem_checkpoint_bank_generates_items_for_all_36_junior_v2_units() -> None:
    reg = get_atlas_registry()
    unit_ids_checked: list[str] = []

    for sid in ("j_math", "j_phys", "j_chem"):
        plan = reg.get_v2_plan(sid)
        assert plan is not None
        subj = reg.get_subject(sid)
        mod_by_id = {m.module_id: m for m in subj.modules}
        for unit in plan.units:
            unit_ids_checked.append(unit.unit_id)
            mod = mod_by_id[unit.unit_id]
            kps = [
                SimpleNamespace(
                    id=kid,
                    atlas_kc_id=kid,
                    name=reg.get_kc(kid).name_zh,
                )
                for kid in mod.kc_ids
            ]
            items = generate_module_stem_items(
                target_mod=SimpleNamespace(id=unit.unit_id, name=unit.name_zh),
                kps=kps,
                count=3,
                zh=True,
                seed_base=42,
                subject_id=sid,
            )
            assert len(items) == 3, f"Expected 3 checkpoint items for {unit.unit_id}, got {len(items)}"
            assert any(bool(it.get("is_unseen_transfer")) for it in items), (
                f"Expected unseen_transfer item for {unit.unit_id}"
            )
            for it in items:
                assert it.get("question")
                assert len(it.get("options") or {}) == 4
                assert it.get("expected_answer") in (it.get("options") or {})

    assert len(unit_ids_checked) == 36


_BOILERPLATE_TRANSFER_PREFIX = "【异角迁移】在改变条件或表达方式的情境下"
_LATEX_TWO_ARG_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|stackrel|underset|overset)\{[^{}]*\}\{[^{}]*\}"
)
_LATEX_ONE_ARG_RE = re.compile(
    r"\\(?:text|sqrt|begin|end|stackrel|mathrm|mathbf|mathit|overline|underline|vec|hat|bar|underset|overset)\{[^{}]*\}"
)
_LATEX_SUBSUP_RE = re.compile(r"[_^]\{[^{}]*\}")
_RAW_PLACEHOLDER_RE = re.compile(
    r"(?:\$\{[a-zA-Z_][a-zA-Z0-9_]*\}|\{\{[^{}]*\}\}|\{[a-zA-Z_][a-zA-Z0-9_]*(?:\s*[+\-*/][^}]*)?\})"
)


def _find_raw_placeholders(text: str) -> list[str]:
    if not text:
        return []
    cleaned = text
    for _ in range(4):
        prev = cleaned
        cleaned = _LATEX_TWO_ARG_RE.sub("", cleaned)
        cleaned = _LATEX_SUBSUP_RE.sub("", cleaned)
        cleaned = _LATEX_ONE_ARG_RE.sub("", cleaned)
        if cleaned == prev:
            break
    return _RAW_PLACEHOLDER_RE.findall(cleaned)


def _find_raw_placeholders_nested(obj: Any) -> list[str]:
    found: list[str] = []
    if isinstance(obj, str):
        found.extend(_find_raw_placeholders(obj))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_find_raw_placeholders_nested(item))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str):
                found.extend(_find_raw_placeholders(k))
            found.extend(_find_raw_placeholders_nested(v))
    return found


def test_all_305_bank_specs_l2_runtime_and_raw_unseen_transfer() -> None:
    get_atlas_registry.cache_clear()
    reg = get_atlas_registry()
    reg._unit_bank_cache.clear()
    raw_specs_by_id = _load_bank_index()
    unit_files = sum(len(list((_BANKS_DIR / sid).glob("u*.json"))) for sid in ("j_math", "j_phys", "j_chem"))
    assert unit_files == 36
    assert len(raw_specs_by_id) >= 305

    anchor_ids = {
        kc.atlas_kc_id
        for sid in ("j_math", "j_phys", "j_chem")
        for kc in reg.iter_subject_kcs(sid)
        if kc.is_placement_anchor
    }
    union_targets = anchor_ids | set(FLAGSHIP_48_IDS)
    assert len(union_targets) == 134

    seen_ut_stems: dict[str, str] = {}
    for kid, spec in sorted(raw_specs_by_id.items()):
        kc = reg.get_kc(kid)
        raw_ut = spec.get("unseen_transfer")
        assert isinstance(raw_ut, dict), f"{kid}: missing unseen_transfer dict"
        assert _BOILERPLATE_TRANSFER_PREFIX not in json.dumps(raw_ut, ensure_ascii=False), (
            f"{kid}: boilerplate prefix in unseen_transfer"
        )
        raw_phs = _find_raw_placeholders_nested(raw_ut)
        assert not raw_phs, f"{kid}: raw placeholders in unseen_transfer: {raw_phs}"

        ut_spec = _normalize_raw_transfer_entry(raw_ut, atlas_kc_id=kid, subject_id=kc.subject_id)
        assert ut_spec is not None, f"{kid}: _normalize_raw_transfer_entry returned None"
        assert len(ut_spec.steps) >= 2, f"{kid}: expected >= 2 steps in unseen_transfer"
        for st in ut_spec.steps:
            assert len(st.hints) == 3, f"{kid} {st.step_id}: expected 3 hints"
            assert any(h.level == 2 and h.kind == "sub_scaffold" for h in st.hints), (
                f"{kid} {st.step_id}: missing level=2 sub_scaffold hint"
            )

        ut_stem = ut_spec.stem_zh.strip()
        assert ut_stem, f"{kid}: empty unseen_transfer stem_zh"
        assert ut_stem not in seen_ut_stems, (
            f"{kid}: duplicate unseen_transfer stem_zh with {seen_ut_stems[ut_stem]}"
        )
        seen_ut_stems[ut_stem] = kid

        l0_stems = {
            inst.stem_zh.strip()
            for s in range(10)
            if (inst := reg.get_sub_kc_bank_spec(kid, seed=s)) is not None
        }
        assert ut_stem not in l0_stems, f"{kid}: unseen_transfer stem collides with L0"

        if kid in union_targets:
            mcs = {
                mc
                for st in ut_spec.steps
                for mc in st.distractor_misconceptions.values()
                if mc
            }
            assert len(mcs) >= 3, f"{kid}: unseen_transfer has only {len(mcs)} misconceptions"
            assert all(mc in MISCONCEPTION_TAXONOMY for mc in mcs), (
                f"{kid}: unregistered misconception in unseen_transfer: {mcs - set(MISCONCEPTION_TAXONOMY)}"
            )
            if kc.kp_type in {"concept", "design"}:
                assert len(ut_spec.concept_rubric) >= 3, (
                    f"{kid}: concept/design unseen_transfer needs >= 3 concept_rubric items"
                )

        ut_rep = run_quality_gate(
            items=[ut_spec],
            registry=reg,
            html_templates=(),
            full_symbolic=True,
            seed_count=1,
            stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
        )
        assert ut_rep.passed, f"{kid}: unseen_transfer QG failed: {ut_rep.stages}"

    runtime = StepScaffoldRuntime(registry=reg)
    all_l2_specs = []
    union_l2_specs = []
    pairs_checked = 0
    for kid in sorted(raw_specs_by_id):
        for s in range(10):
            l0_spec, _ = runtime._resolve_problem_spec(kid, mode="L0", seed=s)
            l2_spec, _ = runtime._resolve_problem_spec(kid, mode="L2", seed=s)
            pairs_checked += 1
            assert len(l2_spec.steps) >= 2, f"{kid} seed={s}: L2 len(steps) < 2"
            assert l2_spec.stem_zh.strip() != l0_spec.stem_zh.strip(), (
                f"{kid} seed={s}: L2 stem matches L0 stem"
            )
            assert _BOILERPLATE_TRANSFER_PREFIX not in l2_spec.stem_zh, (
                f"{kid} seed={s}: L2 stem contains boilerplate"
            )
            phs: list[str] = []
            phs.extend(_find_raw_placeholders(l2_spec.stem_zh))
            phs.extend(_find_raw_placeholders(l2_spec.final_answer))
            for st in l2_spec.steps:
                prompt = st.prompt_zh
                if st.step_id == "s_matrix_blank":
                    check_matrix(st)
                    for slot in st.options:
                        prompt = prompt.replace("{{" + slot + "}}", "")
                phs.extend(_find_raw_placeholders(prompt))
                phs.extend(_find_raw_placeholders(st.expected_answer))
                phs.extend(_find_raw_placeholders(st.action_zh))
                phs.extend(_find_raw_placeholders(st.why_zh))
                if st.options:
                    phs.extend(_find_raw_placeholders_nested(st.options))
                for h in st.hints:
                    phs.extend(_find_raw_placeholders(h.prompt_zh))
                    if h.sub_expected:
                        phs.extend(_find_raw_placeholders(h.sub_expected))
                    if h.sub_options:
                        phs.extend(_find_raw_placeholders_nested(h.sub_options))
            assert not phs, f"{kid} seed={s}: L2 raw placeholders: {phs}"
            all_l2_specs.append(l2_spec)
            if kid in union_targets:
                union_l2_specs.append(l2_spec)

    assert pairs_checked == len(raw_specs_by_id) * 10

    all_l2_qg_report = run_quality_gate(
        items=all_l2_specs,
        registry=reg,
        html_templates=(),
        full_symbolic=True,
        seed_count=10,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
    )
    all_l2_errs = [
        f"{st.stage}: {err}"
        for st in all_l2_qg_report.stages.values()
        for err in st.errors
    ]
    assert all_l2_qg_report.passed, "All kept bank L2 QG-1..5 failures:\n" + "\n".join(all_l2_errs[:20])

    # Verify main-step expected_answer self-grading & distractor non-collision across
    # ALL kept bank specs (L0 seed=0..9 & L2 seed=0..9), regardless of symbolic_proof_mode == "rubric_and_audit"
    main_step_failures: list[str] = []
    for kid in sorted(raw_specs_by_id):
        kc = reg.get_kc(kid)
        kc_checker = str((kc.verifier_binding or {}).get("checker") or "")
        kc_plugin = str((kc.verifier_binding or {}).get("plugin") or "")
        for mode in ("L0", "L2"):
            for s in range(10):
                sp, _ = runtime._resolve_problem_spec(kid, mode=mode, seed=s)
                for st in sp.steps:
                    exp_raw = str(st.expected_answer or "").strip()
                    exp_no_dollar = exp_raw.strip("$ ")
                    exp_resolved = (
                        str(st.options.get(exp_raw, exp_raw)).strip()
                        if isinstance(st.options, dict)
                        else exp_raw
                    )
                    for dk, dv in (st.distractor_misconceptions or {}).items():
                        dk_str = str(dk).strip()
                        dv_str = str(dv).strip()
                        d_resolved = (
                            str(st.options.get(dk, dk)).strip()
                            if isinstance(st.options, dict)
                            else dk_str
                        )
                        if (
                            (exp_raw and dk_str == exp_raw)
                            or (exp_no_dollar and dk_str.strip("$ ") == exp_no_dollar)
                            or (exp_resolved and d_resolved == exp_resolved)
                            or (exp_raw and dv_str == exp_raw)
                        ):
                            main_step_failures.append(
                                f"{kid} {mode} seed={s} {st.step_id}: expected={exp_raw!r} collides with distractor {dk_str!r}->{dv_str!r}"
                            )
                    g = _grade_step_answer(
                        expected_answer=st.expected_answer,
                        user_answer=st.expected_answer,
                        answer_type=st.answer_type or "short",
                        options=st.options,
                        distractor_misconceptions=st.distractor_misconceptions,
                        step_checker=st.checker,
                        kc_default_checker=kc_checker,
                        kc_default_plugin=kc_plugin,
                        subject_id=sp.subject_id,
                        prompt_zh=st.prompt_zh,
                        language="zh",
                        quantity_kind=st.quantity_kind,
                        enforce_target_unit=st.enforce_target_unit,
                        unit_suffix=st.unit_suffix,
                    )
                    if not g.is_correct:
                        main_step_failures.append(
                            f"{kid} {mode} seed={s} {st.step_id}: expected={st.expected_answer!r} "
                            f"failed (tier={g.grading_tier}, mc={g.misconception_code!r})"
                        )
    assert not main_step_failures, "Main-step self-grading failures:\n" + "\n".join(main_step_failures[:20])

    # End-to-end StepScaffoldRuntime.start_session + submit_step check (seed=0, L0 & L2) for all kept specs
    submit_failures: list[str] = []
    submit_progress = LearningProgress(book_id="test_main_submit", path_id="test_main_submit")
    for kid in sorted(raw_specs_by_id):
        for mode in ("L0", "L2"):
            sp, _ = runtime._resolve_problem_spec(kid, mode=mode, seed=0)
            started = runtime.start_session(
                atlas_kc_id=kid,
                mode=mode,
                seed=0,
                path_id="test_main_submit",
                progress=submit_progress,
            )
            sess_id = started["session_id"]
            for st in sp.steps:
                res = runtime.submit_step(
                    session_id=sess_id,
                    step_id=st.step_id,
                    answer=st.expected_answer,
                    confidence="certain" if mode == "L2" else None,
                    path_id="test_main_submit",
                    progress=submit_progress,
                )
                if not res.get("is_correct"):
                    submit_failures.append(
                        f"{kid} {mode} seed=0 {st.step_id}: submit_step failed for {st.expected_answer!r} (mc={res.get('misconception_code')!r})"
                    )
    assert not submit_failures, "submit_step self-grading failures:\n" + "\n".join(submit_failures[:20])

    # Verify Hint 2 sub_expected self-grading across all kept bank specs (seed=0..2, L0/L1)
    # and explicitly exercise StepScaffoldRuntime.request_hint on j_math.u09.t06.s2
    hint2_failures: list[str] = []
    for kid in sorted(raw_specs_by_id):
        kc = reg.get_kc(kid)
        kc_checker = str((kc.verifier_binding or {}).get("checker") or "")
        kc_plugin = str((kc.verifier_binding or {}).get("plugin") or "")
        for s in range(3):
            l0_spec, _ = runtime._resolve_problem_spec(kid, mode="L0", seed=s)
            for st in l0_spec.steps:
                for h in st.hints:
                    if h.level == 2 and h.sub_expected:
                        g = _grade_step_answer(
                            expected_answer=h.sub_expected,
                            user_answer=h.sub_expected,
                            answer_type=h.sub_answer_type or "short",
                            options=h.sub_options,
                            distractor_misconceptions={},
                            step_checker=h.sub_checker,
                            kc_default_checker=kc_checker,
                            kc_default_plugin=kc_plugin,
                            subject_id=l0_spec.subject_id,
                            prompt_zh=h.prompt_zh,
                            language="zh",
                            quantity_kind=h.quantity_kind,
                            enforce_target_unit=h.enforce_target_unit,
                            unit_suffix=h.unit_suffix,
                        )
                        if not g.is_correct:
                            hint2_failures.append(
                                f"{kid} seed={s} {st.step_id}: sub_expected={h.sub_expected!r}"
                            )
    assert not hint2_failures, f"Hint 2 self-grading failed: {hint2_failures[:10]}"

    if "j_math.u09.t06.s2" in raw_specs_by_id:
        in_mem_progress = LearningProgress(
            book_id="test_hint2_u09_t06_s2",
            path_id="test_hint2_u09_t06_s2",
        )
        started = runtime.start_session(
            atlas_kc_id="j_math.u09.t06.s2",
            mode="L1",
            seed=0,
            path_id="test_hint2_u09_t06_s2",
            progress=in_mem_progress,
        )
        sid = started["session_id"]
        l1_spec, _ = runtime._resolve_problem_spec("j_math.u09.t06.s2", mode="L1", seed=0)
        for st in l1_spec.steps:
            h2 = next((h for h in st.hints if h.level == 2), None)
            if h2 and h2.sub_expected:
                resp = runtime.request_hint(
                    session_id=sid,
                    step_id=st.step_id,
                    level=2,
                    sub_answer=h2.sub_expected,
                    path_id="test_hint2_u09_t06_s2",
                    progress=in_mem_progress,
                )
                assert resp["sub_answer_checked"] is True
                assert resp["sub_answer_correct"] is True, (
                    f"j_math.u09.t06.s2 {st.step_id} Hint 2 failed: {h2.sub_expected!r}"
                )

    l2_agg_report = run_quality_gate(
        items=union_l2_specs,
        registry=reg,
        html_templates=KIT_V2_TEMPLATE_IDS,
        full_symbolic=True,
        seed_count=10,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5", "QG-6"),
    )
    assert l2_agg_report.passed, f"Union L2 QG-1..6 failed: {l2_agg_report.stages}"


def test_all_228_junior_kc_templates_honor_unseen_transfer() -> None:
    junior_keys = [
        k for k in sorted(KC_TEMPLATE_REGISTRY) if k.startswith(("j_math.", "j_phys.", "j_chem."))
    ]
    assert len(junior_keys) == 228

    missing_ast: list[str] = []
    same_stem: list[str] = []
    for kid in junior_keys:
        fn = KC_TEMPLATE_REGISTRY[kid]
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
        uses_unseen = any(
            isinstance(node, ast.Name) and node.id == "unseen" and isinstance(node.ctx, ast.Load)
            for node in ast.walk(tree)
        )
        if not uses_unseen:
            missing_ast.append(kid)
        for s in range(5):
            t0 = fn(random.Random(s), unseen=False)
            t1 = fn(random.Random(s), unseen=True)
            if t0.stem_zh.strip() == t1.stem_zh.strip():
                same_stem.append(f"{kid}:seed={s}")
                break

    assert not missing_ast, f"{len(missing_ast)} templates ignore `unseen`: {missing_ast[:10]}"
    assert not same_stem, f"{len(same_stem)} templates produce identical stem on unseen=True: {same_stem[:10]}"
