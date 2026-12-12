"""Staged Content & Topology Quality Gate QG-1..7 (incl. QG-3b) for STEM Atlas & Problems.

Supports fast CI mode (3 seeds, < 25s) and full symbolic verification mode
(20..50 seeds, default 25) activated via ``--full-symbolic`` or
``LUCERN_QG_FULL_SYMBOLIC=1``.
"""

from __future__ import annotations

import argparse
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
import inspect
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Literal

from deeptutor.learning.models import StepScaffoldProblemSpec
from deeptutor.services.practice.card_quality import has_unbalanced_math_or_markdown
from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer

from ._svg_sanitize import audit_html_or_svg_fallback
from .bridge_resolver import check_bridge_topology
from .diagnostic_templates import DiagnosticItem
from .html_templates import KIT_V2_TEMPLATE_IDS, render_visualizer_template
from .invariants import (
    ALL_10_SUBJECTS,
    INVARIANT_BASELINE_EXEMPTIONS,
    SOURCE_SLICE_BOOK_WHITELIST,
    InvariantViolation,
    audit_derived_ast,
    audit_variant_pool_cartesian,
    check_inv1_independent_solver,
    check_inv1_raw_bank_spec_cartesian,
    check_inv2_conservation,
    check_inv4_statutory_constants,
    check_inv5_spec,
    check_inv5_step1_repetition,
    check_inv6_cross_unit_and_redlines,
    check_inv7_source_slices,
    is_invariant_exempt,
    options_equivalent,
)
from .loader import AtlasKcSpec, AtlasRegistry, get_atlas_registry
from .validator import (
    get_universal_misconception_codes,
    validate_atlas,
    validate_misconception_metadata,
    validate_v2_atlas,
)

ALL_QG_STAGES: tuple[str, ...] = ("QG-1", "QG-2", "QG-3", "QG-3b", "QG-4", "QG-5", "QG-6", "QG-7")
FAST_MODE_TIME_BUDGET_S = 25.0

_FORBIDDEN_LEAK_RE = re.compile(
    r"(?:\buniv_stem\b|\bmath_school\b|\bsympy_equiv\b|\bcheck_[a-z0-9_]+\b|"
    r"\bKST\b|\bBKT\b|\bFSRS\b|L0/L1/L2|此处改为|\bTODO\b|\bFIXME\b|"
    r"\[(?:Eedi|误区|TODO)[:：])",
    re.IGNORECASE,
)

_DISPATCH_SUPPORTS_EXTRA_KWARGS: frozenset[str] = frozenset(
    inspect.signature(dispatch_stem_answer).parameters.keys()
)


@dataclass(frozen=True, slots=True)
class StageResult:
    stage: str
    passed: bool
    checked: int
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    elapsed_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "passed": self.passed,
            "checked": self.checked,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "elapsed_ms": round(self.elapsed_ms, 2),
        }


@dataclass(frozen=True, slots=True)
class QualityGateReport:
    passed: bool
    mode: Literal["fast", "full_symbolic"]
    seed_count: int
    stages: dict[str, StageResult] = field(default_factory=dict)
    elapsed_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "mode": self.mode,
            "seed_count": self.seed_count,
            "elapsed_ms": round(self.elapsed_ms, 2),
            "stages": {k: v.to_dict() for k, v in self.stages.items()},
        }


def is_full_symbolic_env() -> bool:
    return os.getenv("LUCERN_QG_FULL_SYMBOLIC", "").strip().lower() in {"1", "true", "yes", "on"}


def resolve_qg_mode(
    *,
    full_symbolic: bool | None = None,
    seed_count: int | None = None,
) -> tuple[Literal["fast", "full_symbolic"], tuple[int, ...]]:
    """Resolve QG execution mode & seed tuple (3 in fast mode, 20..50 in full symbolic)."""
    use_full = is_full_symbolic_env() if full_symbolic is None else bool(full_symbolic)
    if use_full:
        n = 25 if seed_count is None else max(20, min(50, int(seed_count)))
        return "full_symbolic", tuple(range(n))
    n = 3 if seed_count is None else max(1, int(seed_count))
    return "fast", tuple(range(n))


def _call_dispatch_stem_answer(
    expected: str,
    answer: str,
    *,
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
    question: str = "",
    distractor_misconceptions: dict[str, str] | None = None,
    answer_type: str = "",
    quantity_kind: str = "default",
    enforce_target_unit: bool = False,
    unit_suffix: str | None = None,
) -> Any:
    kwargs: dict[str, Any] = {
        "question": question,
        "subject_id": subject_id,
        "checker": checker,
    }
    if "verifier_plugin" in _DISPATCH_SUPPORTS_EXTRA_KWARGS:
        kwargs["verifier_plugin"] = verifier_plugin
    if "distractor_misconceptions" in _DISPATCH_SUPPORTS_EXTRA_KWARGS:
        kwargs["distractor_misconceptions"] = distractor_misconceptions
    if "answer_type" in _DISPATCH_SUPPORTS_EXTRA_KWARGS:
        kwargs["answer_type"] = answer_type
    if "quantity_kind" in _DISPATCH_SUPPORTS_EXTRA_KWARGS:
        kwargs["quantity_kind"] = quantity_kind
    if "enforce_target_unit" in _DISPATCH_SUPPORTS_EXTRA_KWARGS:
        kwargs["enforce_target_unit"] = enforce_target_unit
    if "unit_suffix" in _DISPATCH_SUPPORTS_EXTRA_KWARGS:
        kwargs["unit_suffix"] = unit_suffix
    return dispatch_stem_answer(expected, answer, **kwargs)


def _allowed_ancestor_kc_ids(registry: AtlasRegistry | None, atlas_kc_id: str) -> set[str]:
    allowed = {atlas_kc_id}
    if registry is None:
        return allowed
    kc = registry.get_kc_or_none(atlas_kc_id)
    if kc is None:
        try:
            kc = registry.get_kc_or_alias(atlas_kc_id)
        except KeyError:
            kc = None
    seed_ids: list[str] = list(registry.resolve_v2_kc_ids(atlas_kc_id))
    if kc is not None:
        allowed.add(kc.atlas_kc_id)
        allowed.update(kc.legacy_v1_kc_ids)
        seed_ids.extend(kc.prerequisite_ids)
    queue: deque[str] = deque(seed_ids)
    visited: set[str] = {atlas_kc_id}
    while queue:
        pid = queue.popleft()
        if pid in visited:
            continue
        visited.add(pid)
        allowed.add(pid)
        for v1_id in registry.resolve_v1_kc_ids(pid):
            allowed.add(v1_id)
        for v2_id in registry.resolve_v2_kc_ids(pid):
            allowed.add(v2_id)
        pkc = registry.get_kc_or_none(pid)
        if pkc is not None:
            allowed.update(pkc.legacy_v1_kc_ids)
            for gp in pkc.prerequisite_ids:
                if gp not in visited:
                    queue.append(gp)
    return allowed


def _check_balanced_katex_text(text: str, context: str, errors: list[str]) -> None:
    if has_unbalanced_math_or_markdown(text):
        errors.append(f"Unbalanced KaTeX/Markdown delimiters in {context}: {text!r}")
        return
    parts = text.split("$")
    if len(parts) % 2 == 0:
        errors.append(f"Odd '$' count in {context}: {text!r}")
        return
    for idx in range(1, len(parts), 2):
        seg = parts[idx].strip()
        if not seg:
            errors.append(f"Empty KaTeX span in {context}: {text!r}")
            return
        depth = 0
        pos = 0
        while pos < len(seg):
            if seg[pos] == "\\" and pos + 1 < len(seg):
                pos += 2
                continue
            if seg[pos] == "{":
                depth += 1
            elif seg[pos] == "}":
                depth -= 1
                if depth < 0:
                    errors.append(f"Unmatched '}}' in {context} span {seg!r}")
                    return
            pos += 1
        if depth != 0:
            errors.append(f"Unclosed '{{' in {context} span {seg!r}")
            return


def _materialize_items(
    items: Sequence[StepScaffoldProblemSpec | DiagnosticItem | AtlasKcSpec | dict[str, Any] | Callable[[int], Any]],
    seeds: tuple[int, ...],
    registry: AtlasRegistry | None,
) -> tuple[list[tuple[int | None, StepScaffoldProblemSpec | DiagnosticItem]], list[str]]:
    materialized: list[tuple[int | None, StepScaffoldProblemSpec | DiagnosticItem]] = []
    det_errors: list[str] = []

    for idx, item in enumerate(items):
        if callable(item):
            first = item(seeds[0])
            second = item(seeds[0])
            if first != second:
                det_errors.append(f"Factory item[{idx}] non-deterministic for seed={seeds[0]}")
            for s in seeds:
                obj = item(s)
                if isinstance(obj, dict):
                    obj = StepScaffoldProblemSpec.model_validate(obj)
                materialized.append((s, obj))
        elif isinstance(item, AtlasKcSpec):
            for s in seeds:
                d1 = (
                    registry.render_diagnostic_item(item.diagnostic_template_id, seed=s)
                    if registry is not None
                    else DiagnosticItem(
                        template_id=item.diagnostic_template_id,
                        atlas_kc_id=item.atlas_kc_id,
                        question_type="choice",
                        prompt_zh=item.name_zh,
                        prompt_en=item.name_zh,
                    )
                )
                if s == seeds[0] and registry is not None:
                    d2 = registry.render_diagnostic_item(item.diagnostic_template_id, seed=s)
                    if d1 != d2:
                        det_errors.append(f"DiagnosticItem non-deterministic for {item.atlas_kc_id} seed={s}")
                materialized.append((s, d1))
        elif isinstance(item, dict):
            materialized.append((None, StepScaffoldProblemSpec.model_validate(item)))
        else:
            materialized.append((None, item))
    return materialized, det_errors


def _run_qg1(
    materialized: list[tuple[int | None, StepScaffoldProblemSpec | DiagnosticItem]],
    registry: AtlasRegistry | None,
) -> StageResult:
    t0 = time.perf_counter()
    errors: list[str] = []
    seen_ids: set[str] = set()

    for _, obj in materialized:
        if isinstance(obj, StepScaffoldProblemSpec):
            validated = StepScaffoldProblemSpec.model_validate(obj.model_dump())
            if not validated.problem_id.strip() or not validated.stem_zh.strip() or not validated.final_answer.strip():
                errors.append(f"QG-1 empty required field on problem {validated.problem_id!r}")
            allowed_kcs = _allowed_ancestor_kc_ids(registry, validated.atlas_kc_id)
            has_kc = registry is not None and (
                registry.get_kc_or_none(validated.atlas_kc_id) is not None
                or bool(registry.resolve_v2_kc_ids(validated.atlas_kc_id))
            )
            for step in validated.steps:
                if has_kc:
                    if step.kc_id not in allowed_kcs:
                        errors.append(
                            f"QG-1 future/unrelated step.kc_id={step.kc_id!r} on problem {validated.problem_id!r} "
                            f"(target={validated.atlas_kc_id!r})"
                        )
                if step.answer_type == "choice" and not step.options:
                    errors.append(
                        f"QG-1 choice step {step.step_id!r} on {validated.problem_id!r} has empty options"
                    )
            seen_ids.add(validated.problem_id)
        elif isinstance(obj, DiagnosticItem):
            if not obj.atlas_kc_id.strip() or not obj.prompt_zh.strip():
                errors.append(f"QG-1 empty atlas_kc_id/prompt_zh on {obj.template_id!r}")
            if obj.question_type == "choice":
                if len(obj.options) != 4 or obj.correct_answer not in obj.options:
                    errors.append(f"QG-1 invalid MCQ options on {obj.template_id!r}")
                expected_d_keys = set(obj.options.keys()) - {obj.correct_answer}
                if set(obj.distractor_misconceptions.keys()) != expected_d_keys:
                    errors.append(f"QG-1 distractor keys mismatch on {obj.template_id!r}")
            seen_ids.add(obj.template_id)

    return StageResult(
        stage="QG-1",
        passed=not errors,
        checked=len(materialized),
        errors=tuple(errors),
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
    )


def _run_qg2(
    materialized: list[tuple[int | None, StepScaffoldProblemSpec | DiagnosticItem]],
    det_errors: list[str],
    mode: Literal["fast", "full_symbolic"],
    gate_t0: float,
) -> StageResult:
    t0 = time.perf_counter()
    errors = list(det_errors)
    for seed, obj in materialized:
        if isinstance(obj, DiagnosticItem) and obj.question_type == "choice":
            vals = [v.strip() for v in obj.options.values()]
            if len({v.casefold() for v in vals}) != 4:
                errors.append(f"QG-2 duplicate MCQ option texts on {obj.template_id} seed={seed}: {vals}")
            if any(v.endswith(" *") for v in vals):
                errors.append(f"QG-2 option collision fallback '*' on {obj.template_id} seed={seed}")
        elif isinstance(obj, StepScaffoldProblemSpec):
            for step in obj.steps:
                if step.answer_type == "choice":
                    opt_vals = (
                        list(step.options.values())
                        if isinstance(step.options, dict)
                        else [str(x) for x in step.options]
                    )
                    if len(opt_vals) != len({v.strip() for v in opt_vals}):
                        errors.append(f"QG-2 duplicate step options in {obj.problem_id}.{step.step_id}")
            if obj.final_options:
                texts = [str(o.get("text", "")).strip() for o in obj.final_options]
                if len(texts) != len(set(texts)):
                    errors.append(f"QG-2 duplicate final_options in {obj.problem_id} seed={seed}")

    total_elapsed_s = time.perf_counter() - gate_t0
    if mode == "fast" and total_elapsed_s > FAST_MODE_TIME_BUDGET_S:
        errors.append(f"QG-2 fast-mode budget exceeded: {total_elapsed_s:.2f}s > {FAST_MODE_TIME_BUDGET_S:.1f}s")

    return StageResult(
        stage="QG-2",
        passed=not errors,
        checked=len(materialized),
        errors=tuple(errors),
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
    )


def _resolve_distractor_text(raw_key: str, options: list[str] | dict[str, str]) -> str:
    if isinstance(options, dict) and raw_key in options:
        return str(options[raw_key])
    return str(raw_key)


def _run_qg3(
    materialized: list[tuple[int | None, StepScaffoldProblemSpec | DiagnosticItem]],
    registry: AtlasRegistry | None = None,
    *,
    reference_solvers: dict[str, str | Callable[[dict[str, Any]], Any]] | None = None,
    require_independent_solver: bool = False,
) -> StageResult:
    t0 = time.perf_counter()
    errors: list[str] = []
    checked = 0

    for seed, obj in materialized:
        if isinstance(obj, StepScaffoldProblemSpec):
            ext_solver = None
            if reference_solvers:
                ext_solver = reference_solvers.get(obj.problem_id) or reference_solvers.get(obj.atlas_kc_id)
            has_declared_solver = bool(ext_solver or obj.reference_solver.strip())

            if obj.symbolic_proof_mode == "rubric_and_audit" and not has_declared_solver:
                checked += 1
                continue

            # Pick primary checker from last step or first non-empty checker
            primary_checker = ""
            for step in obj.steps:
                if step.checker:
                    primary_checker = step.checker

            checked += 1
            must_independent = (
                has_declared_solver or require_independent_solver or obj.audit_status == "verified"
            )

            if must_independent:
                # Explicitly forbid reflexive dispatch(ans, ans): cross-check via independent solver!
                inv1_violations = check_inv1_independent_solver(
                    obj,
                    params=obj.instantiated_params or None,
                    reference_solver=ext_solver,
                    require_independent_solver=True,
                )
                for v in inv1_violations:
                    errors.append(f"QG-3 {v.format_error()} (seed={seed})")
            else:
                # Legacy pending_review specs without reference_solver: retain self-proof + negative checks
                res_final = _call_dispatch_stem_answer(
                    obj.final_answer,
                    obj.final_answer,
                    subject_id=obj.subject_id,
                    checker=primary_checker,
                    question=obj.stem_zh,
                )
                if res_final is None or not res_final.passed:
                    errors.append(
                        f"QG-3 final_answer self-proof failed on {obj.problem_id} (seed={seed}): "
                        f"answer={obj.final_answer!r}, res={res_final}"
                    )

            # Negative distractor rejection + pairwise distractor collision on final_options
            distractor_texts: list[str] = []
            skipped_correct = False
            final_clean = obj.final_answer.strip()
            for opt in obj.final_options:
                opt_text = str(opt.get("text", "")).strip()
                is_corr = str(opt.get("is_correct", "")).strip().lower() == "true"
                has_misc = bool(str(opt.get("misconception_code", "")).strip())
                if not skipped_correct and (is_corr or (not has_misc and opt_text == final_clean)):
                    skipped_correct = True
                    continue
                if opt_text:
                    distractor_texts.append(opt_text)
                if opt_text == obj.final_answer.strip() or options_equivalent(opt_text, obj.final_answer):
                    errors.append(
                        f"QG-3 distractor exact collision with final_answer on {obj.problem_id}: {opt_text!r}"
                    )
                    continue
                if not must_independent:
                    neg_res = _call_dispatch_stem_answer(
                        obj.final_answer,
                        opt_text,
                        subject_id=obj.subject_id,
                        checker=primary_checker,
                        question=obj.stem_zh,
                    )
                    if neg_res is not None and neg_res.passed:
                        errors.append(
                            f"QG-3 negative distractor collision on {obj.problem_id} (seed={seed}): "
                            f"distractor {opt_text!r} falsely passed against {obj.final_answer!r}"
                        )
            for i in range(len(distractor_texts)):
                for j in range(i + 1, len(distractor_texts)):
                    if options_equivalent(distractor_texts[i], distractor_texts[j]):
                        errors.append(
                            f"QG-3 pairwise distractor collision on {obj.problem_id} (seed={seed}): "
                            f"{distractor_texts[i]!r} == {distractor_texts[j]!r}"
                        )

            # Per-step positive self-proof + negative distractor rejection
            for step in obj.steps:
                checked += 1
                if step.answer_type in {"numeric", "symbolic", "equation"}:
                    pos_step = _call_dispatch_stem_answer(
                        step.expected_answer,
                        step.expected_answer,
                        subject_id=obj.subject_id,
                        checker=step.checker,
                        question=step.prompt_zh,
                        distractor_misconceptions=step.distractor_misconceptions or None,
                        quantity_kind=step.quantity_kind,
                        enforce_target_unit=step.enforce_target_unit,
                        unit_suffix=step.unit_suffix,
                    )
                    if pos_step is None or not pos_step.passed:
                        errors.append(
                            f"QG-3 step self-proof failed on {obj.problem_id}.{step.step_id} (seed={seed}): "
                            f"expected={step.expected_answer!r}, res={pos_step}"
                        )

                for d_key in step.distractor_misconceptions:
                    d_text = _resolve_distractor_text(d_key, step.options)
                    if d_text.strip() == step.expected_answer.strip():
                        errors.append(
                            f"QG-3 step distractor exact match with expected on "
                            f"{obj.problem_id}.{step.step_id}: {d_text!r}"
                        )
                        continue
                    if step.answer_type in {"numeric", "symbolic", "equation"}:
                        neg_step = _call_dispatch_stem_answer(
                            step.expected_answer,
                            d_text,
                            subject_id=obj.subject_id,
                            checker=step.checker,
                            question=step.prompt_zh,
                            distractor_misconceptions=step.distractor_misconceptions or None,
                            quantity_kind=step.quantity_kind,
                            enforce_target_unit=step.enforce_target_unit,
                            unit_suffix=step.unit_suffix,
                        )
                        if neg_step is not None and neg_step.passed:
                            errors.append(
                                f"QG-3 step negative distractor collision on {obj.problem_id}.{step.step_id} "
                                f"(seed={seed}): distractor {d_text!r} passed against {step.expected_answer!r}"
                            )
        elif isinstance(obj, DiagnosticItem):
            checked += 1
            if obj.question_type == "choice":
                corr_text = obj.options.get(obj.correct_answer, "").strip()
                kc = registry.get_kc_or_none(obj.atlas_kc_id) if registry is not None else None
                diag_subject_id = str(
                    getattr(obj, "subject_id", "")
                    or (kc.subject_id if kc is not None else "")
                    or (obj.atlas_kc_id.split(".", 1)[0] if "." in obj.atlas_kc_id else "")
                ).strip()
                seen_d_keys: set[str] = set()
                distractor_keys = [
                    k for k in obj.options.keys() if k != obj.correct_answer
                ] + [
                    k for k in obj.distractor_misconceptions if k != obj.correct_answer and k not in obj.options
                ]
                for opt_k in distractor_keys:
                    if opt_k in seen_d_keys:
                        continue
                    seen_d_keys.add(opt_k)
                    d_text = obj.options.get(opt_k, "").strip()
                    if d_text == corr_text:
                        errors.append(
                            f"QG-3 diagnostic distractor exact collision on {obj.template_id} "
                            f"(seed={seed}): {d_text!r}"
                        )
                        continue
                    if not corr_text or not d_text:
                        continue
                    neg_diag = _call_dispatch_stem_answer(
                        corr_text,
                        d_text,
                        subject_id=diag_subject_id,
                        verifier_plugin=obj.verifier_plugin,
                        checker=obj.checker,
                        question=obj.prompt_zh or obj.prompt_en,
                        answer_type=obj.question_type,
                    )
                    if neg_diag is not None and neg_diag.passed:
                        errors.append(
                            f"QG-3 diagnostic negative distractor collision on {obj.template_id} "
                            f"(seed={seed}): distractor {d_text!r} falsely passed against {corr_text!r}"
                        )
                # Pairwise distractor distinctness check (`w_i == w_j`)
                d_vals = [obj.options.get(k, "").strip() for k in seen_d_keys if obj.options.get(k, "").strip()]
                for i in range(len(d_vals)):
                    for j in range(i + 1, len(d_vals)):
                        if options_equivalent(d_vals[i], d_vals[j]):
                            errors.append(
                                f"QG-3 diagnostic pairwise distractor collision on {obj.template_id} "
                                f"(seed={seed}): {d_vals[i]!r} == {d_vals[j]!r}"
                            )

    return StageResult(
        stage="QG-3",
        passed=not errors,
        checked=checked,
        errors=tuple(errors),
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
    )


def _record_invariant_violations(
    violations: Sequence[InvariantViolation],
    *,
    errors: list[str],
    warnings: list[str],
    respect_baseline_exemptions: bool,
) -> None:
    for v in violations:
        if respect_baseline_exemptions and is_invariant_exempt(v.invariant, v.subject_id):
            warnings.append(f"[EXEMPT-BASELINE] {v.format_error()}")
        else:
            errors.append(v.format_error())


def _run_qg3b(
    materialized: list[tuple[int | None, StepScaffoldProblemSpec | DiagnosticItem]],
    *,
    raw_bank_specs: Sequence[dict[str, Any]] | None = None,
    reference_solvers: dict[str, str | Callable[[dict[str, Any]], Any]] | None = None,
    require_independent_solver: bool = False,
    respect_baseline_exemptions: bool = False,
) -> StageResult:
    """QG-3b: Independent solver (INV-1), discipline conservation (INV-2), and derived/Cartesian safety (INV-3)."""
    t0 = time.perf_counter()
    errors: list[str] = []
    warnings: list[str] = []
    checked = 0

    for seed, obj in materialized:
        if isinstance(obj, StepScaffoldProblemSpec):
            checked += 1
            ext_solver = None
            if reference_solvers:
                ext_solver = reference_solvers.get(obj.problem_id) or reference_solvers.get(obj.atlas_kc_id)
            inv1_v = check_inv1_independent_solver(
                obj,
                params=obj.instantiated_params or None,
                reference_solver=ext_solver,
                require_independent_solver=require_independent_solver,
            )
            _record_invariant_violations(
                inv1_v,
                errors=errors,
                warnings=warnings,
                respect_baseline_exemptions=respect_baseline_exemptions,
            )
            inv2_v = check_inv2_conservation(obj)
            _record_invariant_violations(
                inv2_v,
                errors=errors,
                warnings=warnings,
                respect_baseline_exemptions=respect_baseline_exemptions,
            )

    if raw_bank_specs:
        for raw_spec in raw_bank_specs:
            if not isinstance(raw_spec, dict):
                continue
            checked += 1
            sid = str(raw_spec.get("subject_id") or "").strip()
            item_id = str(raw_spec.get("sub_kc_id") or raw_spec.get("problem_id") or "raw_spec").strip()
            inv3_v, _total, _valid = audit_variant_pool_cartesian(
                raw_spec.get("variant_pool"),
                subject_id=sid,
                item_id=item_id,
            )
            _record_invariant_violations(
                inv3_v,
                errors=errors,
                warnings=warnings,
                respect_baseline_exemptions=respect_baseline_exemptions,
            )
            raw_ext_solver = (
                (reference_solvers.get(item_id) or reference_solvers.get(str(raw_spec.get("problem_id") or "")))
                if reference_solvers
                else None
            )
            inv1_raw_v = check_inv1_raw_bank_spec_cartesian(
                raw_spec,
                reference_solver=raw_ext_solver,
                max_samples=50,
            )
            _record_invariant_violations(
                inv1_raw_v,
                errors=errors,
                warnings=warnings,
                respect_baseline_exemptions=respect_baseline_exemptions,
            )

    return StageResult(
        stage="QG-3b",
        passed=not errors,
        checked=checked,
        errors=tuple(errors),
        warnings=tuple(warnings),
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
    )


def _run_qg7(
    materialized: list[tuple[int | None, StepScaffoldProblemSpec | DiagnosticItem]],
    *,
    registry: AtlasRegistry | None = None,
    check_source_slices: bool = True,
    source_slices_dir: Path | None = None,
    respect_baseline_exemptions: bool = False,
) -> StageResult:
    """QG-7: Permanent INV-4 (constants), INV-5 (format/collisions/step1), INV-6 (cross-unit/redlines), INV-7 (source_slices)."""
    t0 = time.perf_counter()
    errors: list[str] = []
    warnings: list[str] = []
    checked = 0

    specs: list[StepScaffoldProblemSpec] = []
    for _seed, obj in materialized:
        if isinstance(obj, StepScaffoldProblemSpec):
            checked += 1
            specs.append(obj)
            sid = obj.subject_id
            pid = obj.problem_id
            # Derive unit_id from atlas_kc_id (e.g. `h_phys.u01.t01.s1` -> `h_phys.u01`)
            parts = [p for p in obj.atlas_kc_id.split(".") if p]
            unit_id = f"{parts[0]}.{parts[1]}" if len(parts) >= 2 and parts[1].startswith("u") else ""

            # Positive-assertion texts (exclude distractors so misconception distractors don't trigger redlines)
            pos_texts: list[tuple[str, str]] = [
                ("stem_zh", obj.stem_zh),
                ("final_answer", obj.final_answer),
                ("stem_and_final", f"{obj.stem_zh} {obj.final_answer}"),
            ]
            for s in obj.steps:
                pos_texts.append((f"{s.step_id}.prompt_zh", s.prompt_zh))
                pos_texts.append((f"{s.step_id}.expected_answer", s.expected_answer))
                if s.prompt_zh.strip() and s.expected_answer.strip():
                    pos_texts.append((f"{s.step_id}.prompt_and_expected", f"{s.prompt_zh} {s.expected_answer}"))
                pos_texts.append((f"{s.step_id}.why_zh", s.why_zh))

            inv4_v = check_inv4_statutory_constants(
                pos_texts,
                subject_id=sid,
                item_id=pid,
                params=obj.instantiated_params or None,
            )
            _record_invariant_violations(
                inv4_v,
                errors=errors,
                warnings=warnings,
                respect_baseline_exemptions=respect_baseline_exemptions,
            )

            inv5_v = check_inv5_spec(obj)
            _record_invariant_violations(
                inv5_v,
                errors=errors,
                warnings=warnings,
                respect_baseline_exemptions=respect_baseline_exemptions,
            )

            inv6_v = check_inv6_cross_unit_and_redlines(
                pos_texts,
                subject_id=sid,
                unit_id=unit_id,
                item_id=pid,
                check_cross_unit=bool(unit_id),
            )
            _record_invariant_violations(
                inv6_v,
                errors=errors,
                warnings=warnings,
                respect_baseline_exemptions=respect_baseline_exemptions,
            )

    if specs:
        inv5_step1_v = check_inv5_step1_repetition(specs, max_repeats=2)
        _record_invariant_violations(
            inv5_step1_v,
            errors=errors,
            warnings=warnings,
            respect_baseline_exemptions=respect_baseline_exemptions,
        )

    if check_source_slices:
        checked += 1
        # INV-7 has ZERO exemptions — always hard-blocking!
        inv7_v = check_inv7_source_slices(source_slices_dir=source_slices_dir)
        for v in inv7_v:
            errors.append(v.format_error())

    return StageResult(
        stage="QG-7",
        passed=not errors,
        checked=checked,
        errors=tuple(errors),
        warnings=tuple(warnings),
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
    )


def _run_qg4(
    materialized: list[tuple[int | None, StepScaffoldProblemSpec | DiagnosticItem]],
) -> StageResult:
    t0 = time.perf_counter()
    errors: list[str] = []
    universal_codes = get_universal_misconception_codes()
    checked = 0

    for seed, obj in materialized:
        checked += 1
        codes_to_check: list[str] = []
        texts_to_check: list[tuple[str, str]] = []

        if isinstance(obj, StepScaffoldProblemSpec):
            texts_to_check.extend([
                ("stem_zh", obj.stem_zh),
                ("stem_en", obj.stem_en),
                ("final_answer", obj.final_answer),
            ])
            for opt in obj.final_options:
                mc = str(opt.get("misconception_code", "")).strip()
                if mc:
                    codes_to_check.append(mc)
                texts_to_check.append(("final_option", str(opt.get("text", ""))))
            for step in obj.steps:
                texts_to_check.extend([
                    (f"{step.step_id}.prompt_zh", step.prompt_zh),
                    (f"{step.step_id}.prompt_en", step.prompt_en),
                    (f"{step.step_id}.action_zh", step.action_zh),
                    (f"{step.step_id}.why_zh", step.why_zh),
                ])
                for h in step.hints:
                    texts_to_check.append((f"{step.step_id}.h{h.level}.zh", h.prompt_zh))
                    texts_to_check.append((f"{step.step_id}.h{h.level}.en", h.prompt_en))
                codes_to_check.extend(step.distractor_misconceptions.values())
        elif isinstance(obj, DiagnosticItem):
            codes_to_check.extend(obj.distractor_misconceptions.values())
            texts_to_check.extend([
                ("prompt_zh", obj.prompt_zh),
                ("prompt_en", obj.prompt_en),
                ("explanation_zh", obj.explanation_zh),
                ("explanation_en", obj.explanation_en),
                *[(f"opt_{k}", v) for k, v in obj.options.items()],
                *[(f"step_{i}", s) for i, s in enumerate(obj.steps_zh)],
            ])

        obj_id = obj.problem_id if isinstance(obj, StepScaffoldProblemSpec) else obj.template_id
        for mc in codes_to_check:
            try:
                validate_misconception_metadata(mc, context_id=obj_id, universal_codes=universal_codes)
            except ValueError as exc:
                errors.append(f"QG-4 {exc}")

        for label, txt in texts_to_check:
            if not txt:
                continue
            m = _FORBIDDEN_LEAK_RE.search(txt)
            if m:
                errors.append(
                    f"QG-4 internal/debris leak {m.group(0)!r} in {obj_id}.{label} (seed={seed}): {txt!r}"
                )

    return StageResult(
        stage="QG-4",
        passed=not errors,
        checked=checked,
        errors=tuple(errors),
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
    )


def _run_qg5(
    materialized: list[tuple[int | None, StepScaffoldProblemSpec | DiagnosticItem]],
    html_templates: Sequence[str],
    *,
    audit_fn: Callable[..., Any] | None = None,
) -> StageResult:
    t0 = time.perf_counter()
    errors: list[str] = []
    checked = 0

    active_audit_fn = audit_fn if callable(audit_fn) else audit_html_or_svg_fallback

    for tid in html_templates:
        checked += 1
        html = render_visualizer_template(tid)
        if "$" in html:
            errors.append(f"QG-5 raw '$' found in HTML template {tid!r}")
        if "\\text{" in html:
            errors.append(f"QG-5 raw '\\text{{' found in HTML template {tid!r}")
        if "\\frac" in html or "\\sin" in html:
            errors.append(f"QG-5 raw LaTeX command found in HTML template {tid!r}")
        if callable(active_audit_fn):
            res = active_audit_fn("html", html, attempt=1)
            if hasattr(res, "ok") and (not res.ok or getattr(res, "soft_warnings", [])):
                errors.append(
                    f"QG-5 HTML audit failed on {tid!r}: hard={getattr(res, 'hard_errors', [])}, "
                    f"soft={getattr(res, 'soft_warnings', [])}"
                )

    for _, obj in materialized:
        checked += 1
        if isinstance(obj, StepScaffoldProblemSpec):
            obj_id = obj.problem_id
            fields = [("stem_zh", obj.stem_zh), ("stem_en", obj.stem_en)]
            for s in obj.steps:
                fields.append((f"{s.step_id}.prompt_zh", s.prompt_zh))
                fields.append((f"{s.step_id}.why_zh", s.why_zh))
        elif isinstance(obj, DiagnosticItem):
            obj_id = obj.template_id
            fields = [
                ("prompt_zh", obj.prompt_zh),
                ("prompt_en", obj.prompt_en),
                ("explanation_zh", obj.explanation_zh),
                *[(f"opt_{k}", v) for k, v in obj.options.items()],
            ]
        else:
            continue
        for label, txt in fields:
            if txt:
                _check_balanced_katex_text(txt, f"{obj_id}.{label}", errors)

    return StageResult(
        stage="QG-5",
        passed=not errors,
        checked=checked,
        errors=tuple(errors),
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
    )


def _run_qg6(registry: AtlasRegistry | None) -> StageResult:
    t0 = time.perf_counter()
    errors: list[str] = []
    checked = 0

    if registry is not None:
        checked += 1
        try:
            if registry.is_v2():
                validate_v2_atlas(registry=registry)
            elif registry.atlas_path.is_file():
                validate_atlas(atlas_path=registry.atlas_path)
            else:
                topo = check_bridge_topology(registry=registry)
                if not topo["ok"]:
                    errors.append(f"QG-6 bridge topology check failed: {topo}")
        except ValueError as exc:
            errors.append(f"QG-6 atlas topology/invariant failure: {exc}")
    else:
        checked += 1
        topo = check_bridge_topology()
        if not topo["ok"]:
            errors.append(f"QG-6 canonical 177-edge bridge topology failed: {topo}")

    return StageResult(
        stage="QG-6",
        passed=not errors,
        checked=checked,
        errors=tuple(errors),
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
    )


def _select_default_sample_kcs(active_reg: AtlasRegistry | None) -> list[AtlasKcSpec]:
    if active_reg is None:
        return []
    # Default representative sample across v1 subjects (fast <25s even at 25+ seeds)
    sample_ids = (
        "j_math.m1.k3",
        "j_phys.m6.k1",
        "h_math.m2.k2",
        "h_phys.m7.k2",
        "h_chem.m3.k3",
        "h_bio.m5.k4",
        "u_calc.m3.k2",
        "u_linalg.m1.k4",
        "u_prob.m2.k6",
    )
    selected: list[AtlasKcSpec] = []
    seen_ids: set[str] = set()
    covered_subjects: set[str] = set()

    if not active_reg.is_v2():
        for kid in sample_ids:
            kc = active_reg.get_kc_or_none(kid)
            if kc is not None and kc.atlas_kc_id not in seen_ids:
                selected.append(kc)
                seen_ids.add(kc.atlas_kc_id)
                covered_subjects.add(kc.subject_id)

    # Dynamically sample representative KCs on pure v2 registries or missing subjects (e.g. j_chem)
    for subj in active_reg.iter_subjects():
        if subj.subject_id in covered_subjects:
            continue
        subj_kcs = active_reg.iter_subject_kcs(subj.subject_id)
        if not subj_kcs:
            continue
        preferred = next(
            (
                kc
                for kc in subj_kcs
                if kc.is_placement_anchor or kc.template_quality in {"dedicated", "dedicated_verified"}
            ),
            subj_kcs[0],
        )
        if preferred.atlas_kc_id not in seen_ids:
            selected.append(preferred)
            seen_ids.add(preferred.atlas_kc_id)
            covered_subjects.add(subj.subject_id)

    if not selected:
        for kc in active_reg.iter_kcs():
            if kc.subject_id not in covered_subjects and kc.atlas_kc_id not in seen_ids:
                selected.append(kc)
                seen_ids.add(kc.atlas_kc_id)
                covered_subjects.add(kc.subject_id)

    return selected


def run_quality_gate(
    items: Sequence[StepScaffoldProblemSpec | DiagnosticItem | AtlasKcSpec | dict[str, Any] | Callable[[int], Any]] | None = None,
    *,
    registry: AtlasRegistry | None = None,
    html_templates: Sequence[str] | None = None,
    full_symbolic: bool | None = None,
    seed_count: int | None = None,
    stages: tuple[str, ...] = ALL_QG_STAGES,
    audit_fn: Callable[..., Any] | None = None,
    raw_bank_specs: Sequence[dict[str, Any]] | None = None,
    reference_solvers: dict[str, str | Callable[[dict[str, Any]], Any]] | None = None,
    require_independent_solver: bool = False,
    check_source_slices: bool = True,
    source_slices_dir: Path | None = None,
    respect_baseline_exemptions: bool = False,
) -> QualityGateReport:
    """Run staged ``QG-1..7`` (incl. ``QG-3b``) quality gate in fast (3-seed) or full-symbolic (20..50-seed) mode."""
    gate_t0 = time.perf_counter()
    mode, seeds = resolve_qg_mode(full_symbolic=full_symbolic, seed_count=seed_count)

    active_reg = registry if registry is not None else get_atlas_registry()

    if items is None:
        source_items: Sequence[Any] = _select_default_sample_kcs(active_reg)
    else:
        source_items = items

    tpl_ids = tuple(html_templates) if html_templates is not None else KIT_V2_TEMPLATE_IDS
    materialized, det_errors = _materialize_items(source_items, seeds, active_reg)

    stage_results: dict[str, StageResult] = {}
    stage_set = set(stages)
    if "QG-1" in stage_set:
        stage_results["QG-1"] = _run_qg1(materialized, active_reg)
    if "QG-2" in stage_set:
        stage_results["QG-2"] = _run_qg2(materialized, det_errors, mode, gate_t0)
    if "QG-3" in stage_set:
        stage_results["QG-3"] = _run_qg3(
            materialized,
            registry=active_reg,
            reference_solvers=reference_solvers,
            require_independent_solver=require_independent_solver,
        )
    if "QG-3b" in stage_set:
        stage_results["QG-3b"] = _run_qg3b(
            materialized,
            raw_bank_specs=raw_bank_specs,
            reference_solvers=reference_solvers,
            require_independent_solver=require_independent_solver,
            respect_baseline_exemptions=respect_baseline_exemptions,
        )
    if "QG-4" in stage_set:
        stage_results["QG-4"] = _run_qg4(materialized)
    if "QG-5" in stage_set:
        stage_results["QG-5"] = _run_qg5(materialized, tpl_ids, audit_fn=audit_fn)
    if "QG-6" in stage_set:
        stage_results["QG-6"] = _run_qg6(active_reg)
    if "QG-7" in stage_set:
        stage_results["QG-7"] = _run_qg7(
            materialized,
            registry=active_reg,
            check_source_slices=check_source_slices,
            source_slices_dir=source_slices_dir,
            respect_baseline_exemptions=respect_baseline_exemptions,
        )

    overall_passed = all(res.passed for res in stage_results.values())
    return QualityGateReport(
        passed=overall_passed,
        mode=mode,
        seed_count=len(seeds),
        stages=stage_results,
        elapsed_ms=(time.perf_counter() - gate_t0) * 1000.0,
    )


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run staged STEM Quality Gate QG-1..7 (incl. QG-3b)")
    parser.add_argument(
        "--full-symbolic",
        action="store_true",
        default=False,
        help="Run full 20..50 seed symbolic verification mode (default: 3 seeds)",
    )
    parser.add_argument(
        "--seeds",
        type=int,
        default=None,
        help="Override seed count (3 default fast, 20..50 in --full-symbolic)",
    )
    parser.add_argument(
        "--v2-root",
        type=Path,
        default=None,
        help="Optional split v2 Atlas directory to validate",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Print JSON report",
    )
    args = parser.parse_args(argv)

    reg = AtlasRegistry(v2_root=args.v2_root) if args.v2_root is not None else get_atlas_registry()
    report = run_quality_gate(
        registry=reg,
        full_symbolic=True if args.full_symbolic else None,
        seed_count=args.seeds,
    )
    if args.json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report.passed else "FAIL"
        stage_bits = " | ".join(
            f"{k}:{'OK' if v.passed else 'ERR'}({v.checked})"
            for k, v in report.stages.items()
        )
        print(f"QG-1..7 {status} [{report.mode}, seeds={report.seed_count}, {report.elapsed_ms:.1f}ms] -> {stage_bits}")
        for res in report.stages.values():
            for err in res.errors:
                print(f"  ERROR: {err}", file=sys.stderr)
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(_main())


__all__ = [
    "ALL_10_SUBJECTS",
    "ALL_QG_STAGES",
    "FAST_MODE_TIME_BUDGET_S",
    "INVARIANT_BASELINE_EXEMPTIONS",
    "SOURCE_SLICE_BOOK_WHITELIST",
    "InvariantViolation",
    "QualityGateReport",
    "StageResult",
    "audit_derived_ast",
    "audit_variant_pool_cartesian",
    "check_inv1_independent_solver",
    "check_inv1_raw_bank_spec_cartesian",
    "check_inv2_conservation",
    "check_inv4_statutory_constants",
    "check_inv5_spec",
    "check_inv5_step1_repetition",
    "check_inv6_cross_unit_and_redlines",
    "check_inv7_source_slices",
    "is_full_symbolic_env",
    "is_invariant_exempt",
    "resolve_qg_mode",
    "run_quality_gate",
]
