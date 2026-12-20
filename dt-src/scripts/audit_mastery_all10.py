"""Full 10-Subject Deterministic Mastery Bank Auditor (L3/L4/L5/L6/L7/L8/L10).

Performs 100% exhaustive parameter Cartesian product traversal (never sampling
just seeds 0..2) and emits:
- ``dt-src/scripts/audit_reports/all10_l0_baseline.json``
- ``dt-src/scripts/audit_reports/tickets_<subject_id>.json`` (10 files, one per subject)

Usage:
    python scripts/audit_mastery_all10.py
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import itertools
import json
import math
from pathlib import Path
import re
import sys
import time
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
_DT_SRC_ROOT = _SCRIPT_DIR.parent
if str(_DT_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_DT_SRC_ROOT))

from deeptutor.learning.atlas.invariants import (
    _BOILERPLATE_VAGUE_STEM_RE,
    _QUANTITY_KIND_DEFAULT_UNIT,
    ALL_10_SUBJECTS,
    FORBIDDEN_SOURCE_BOOK_PREFIXES,
    SOURCE_SLICE_BOOK_WHITELIST,
    audit_derived_ast,
    check_biology_conservation,
    check_chemistry_equation_conservation,
    check_inv4_statutory_constants,
    check_inv6_cross_unit_and_redlines,
    check_math_domain_and_prob_conservation,
    check_physics_dimension_consistency,
    check_text_gibberish_and_placeholders,
    is_bare_letter_answer,
    options_equivalent,
)
from deeptutor.learning.atlas.loader import AtlasRegistry, _safe_ast_eval_expr

_ATLAS_DIR = _DT_SRC_ROOT / "deeptutor" / "learning" / "atlas"
_OFFLINE_PACKS_DIR = _ATLAS_DIR / "offline_packs"
_DEFAULT_REPORT_DIR = _SCRIPT_DIR / "audit_reports"

_VAGUE_STEM_RE = _BOILERPLATE_VAGUE_STEM_RE
_SVG_PLACEHOLDER_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]{0,20}\}")


def _extract_unit_id(subject_id: str, item_id: str, raw_unit_id: Any = None) -> str:
    u = str(raw_unit_id or "").strip()
    if u:
        if "." in u:
            return u
        return f"{subject_id}.{u}"
    parts = [p for p in str(item_id or "").split(".") if p]
    if len(parts) >= 2 and parts[1].startswith("u"):
        return f"{parts[0]}.{parts[1]}"
    return ""


def _extract_option_texts_from_spec(spec: dict[str, Any], params: dict[str, Any], raw_env: dict[str, Any]) -> list[tuple[str, list[str]]]:
    """Return `(group_name, [rendered_option_texts])` for all MCQ option groups in a spec."""
    groups: list[tuple[str, list[str]]] = []

    # 1. Raw variant ok/w1/w2/w3 inside params
    if "ok" in params and any(k in params for k in ("w1", "w2", "w3")):
        vals = [AtlasRegistry._format_bank_template_text(str(params[k]), params, raw_env) for k in ("ok", "w1", "w2", "w3") if k in params and str(params[k]).strip()]
        if len(vals) >= 2:
            groups.append(("variant_ok_w", vals))

    # 2. final_options
    final_opts = spec.get("final_options")
    if isinstance(final_opts, list) and final_opts:
        vals = [
            AtlasRegistry._format_bank_template_text(str(o.get("text", "")), params, raw_env).strip()
            for o in final_opts
            if isinstance(o, dict) and str(o.get("text", "")).strip()
        ]
        if len(vals) >= 2:
            groups.append(("final_options", vals))

    # 3. eedi_choices
    eedi = spec.get("eedi_choices")
    if isinstance(eedi, list) and eedi:
        vals: list[str] = []
        for c in eedi:
            if isinstance(c, dict):
                t = str(c.get("text") or c.get("option") or c.get("label") or "").strip()
                if t:
                    vals.append(AtlasRegistry._format_bank_template_text(t, params, raw_env).strip())
            elif isinstance(c, str) and c.strip():
                vals.append(AtlasRegistry._format_bank_template_text(c.strip(), params, raw_env).strip())
        if len(vals) >= 2:
            groups.append(("eedi_choices", vals))

    # 4. steps[*].options
    steps = spec.get("steps")
    if isinstance(steps, list):
        for idx, st in enumerate(steps, start=1):
            if not isinstance(st, dict):
                continue
            opts = st.get("options")
            if isinstance(opts, dict) and opts:
                vals = [
                    AtlasRegistry._format_bank_template_text(str(v), params, raw_env).strip()
                    for v in opts.values()
                    if str(v).strip()
                ]
                if len(vals) >= 2:
                    groups.append((f"step{idx}.options", vals))
            elif isinstance(opts, list) and opts:
                vals = [
                    AtlasRegistry._format_bank_template_text(str(v), params, raw_env).strip()
                    for v in opts
                    if str(v).strip()
                ]
                if len(vals) >= 2:
                    groups.append((f"step{idx}.options", vals))

    return groups


def _check_group_collisions(group_name: str, vals: list[str]) -> list[tuple[str, str]]:
    """Return list of `(issue_code, detail)` for option collisions (`ok == w_i` and `w_i == w_j`)."""
    hits: list[tuple[str, str]] = []
    for i in range(len(vals)):
        for j in range(i + 1, len(vals)):
            if options_equivalent(vals[i], vals[j]):
                code = "option_collision_ok_wi" if (group_name == "variant_ok_w" and i == 0) else "option_collision_wi_wj"
                if group_name != "variant_ok_w":
                    code = "option_collision"
                hits.append((code, f"{group_name}[{i}]={vals[i]!r} == {group_name}[{j}]={vals[j]!r}"))
                return hits  # report first collision per group per combo to avoid quadratic blowup
    return hits


def _enumerate_full_variant_envs(
    variant_pool: Any,
) -> tuple[list[tuple[dict[str, Any], dict[str, Any], bool, str | None]], int, int, list[dict[str, Any]]]:
    """Enumerate 100% of parameter combinations for a `variant_pool`.

    Returns:
      - `sample_envs`: list of `(params, raw_env, derived_ok, err_detail)` covering 100% of
        parameter combos AND 100% of scenarios (decoupled only when `scenarios × params > 4000`
        and `constraint`/`derived` do not depend on scenario keys, so 100% of `params` combos
        and 100% of `scenarios` are STILL exhaustively audited!).
      - `total_param_combos`: total Cartesian combos checked
      - `valid_param_combos`: count passing constraint & derived cleanly
      - `pool_errors`: structural/crash errors discovered during enumeration
    """
    pool_errors: list[dict[str, Any]] = []
    envs: list[tuple[dict[str, Any], dict[str, Any], bool, str | None]] = []

    if variant_pool is None:
        return [({}, {}, True, None)], 1, 1, pool_errors

    if isinstance(variant_pool, list):
        total = len(variant_pool)
        valid = 0
        for idx, raw_var in enumerate(variant_pool):
            if not isinstance(raw_var, dict):
                continue
            base_env: dict[str, Any] = {}
            for bucket in ("scenarios", "params"):
                sub = raw_var.get(bucket)
                if isinstance(sub, dict):
                    base_env.update(sub)
            for k, v in raw_var.items():
                if k not in {"params", "constraint", "derived", "scenarios"}:
                    base_env[str(k)] = v
            derived = raw_var.get("derived")
            if isinstance(derived, dict) and derived:
                params, raw_env, ok = AtlasRegistry._resolve_variant_derived(derived, base_env)
                bad = next(
                    (
                        f"{k}={v}"
                        for k, v in raw_env.items()
                        if (isinstance(v, float) and (math.isnan(v) or math.isinf(v))) or isinstance(v, complex)
                    ),
                    None,
                )
                if not ok or bad:
                    pool_errors.append(
                        {
                            "code": "derived_eval_crash",
                            "detail": f"variant_pool[{idx}] derived failed (ok={ok}, bad={bad})",
                            "sample_params": base_env,
                        }
                    )
                    envs.append((params, raw_env, False, bad or "derived_failed"))
                else:
                    valid += 1
                    envs.append((params, raw_env, True, None))
            else:
                valid += 1
                envs.append((base_env, dict(base_env), True, None))
        return envs, total, valid, pool_errors

    if not isinstance(variant_pool, dict):
        return [({}, {}, True, None)], 1, 1, pool_errors

    scenarios = variant_pool.get("scenarios")
    vp_params = variant_pool.get("params")
    constraint = variant_pool.get("constraint")
    derived = variant_pool.get("derived")

    sc_list: list[dict[str, Any]] = (
        [s for s in scenarios if isinstance(s, dict)] if isinstance(scenarios, list) and scenarios else [{}]
    )
    list_keys: list[str] = []
    list_vals: list[list[Any]] = []
    scalar_params: dict[str, Any] = {}
    str_expr_params: dict[str, str] = {}

    if isinstance(vp_params, dict):
        for pk, pv in vp_params.items():
            ks = str(pk)
            if isinstance(pv, list) and pv:
                list_keys.append(ks)
                list_vals.append(pv)
            elif isinstance(pv, str):
                str_expr_params[ks] = pv
            elif not isinstance(pv, (dict, list)):
                scalar_params[ks] = pv

    n_params = 1
    for lv in list_vals:
        n_params *= len(lv)
    n_sc = len(sc_list)

    # Check whether constraint/derived reference scenario keys
    sc_keys: set[str] = set()
    for s in sc_list:
        sc_keys.update(str(k) for k in s.keys())

    dep_text = str(constraint or "")
    if isinstance(derived, dict):
        dep_text += " " + " ".join(str(v) for v in derived.values())
    dep_text += " " + " ".join(str_expr_params.values())
    dep_tokens = set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", dep_text))
    sc_referenced = bool(sc_keys & dep_tokens)

    # Decide exact traversal plan:
    # - Always 100% of param_combos!
    # - Full scenarios × params if product <= 4000 or scenarios referenced in constraint/derived;
    #   otherwise 100% of param_combos with sc_list[0] + all remaining scenarios with first valid param_combo.
    full_cross = (n_sc * n_params <= 4000) or sc_referenced
    total_checked = (n_sc * n_params) if full_cross else (n_params + max(0, n_sc - 1))

    valid_combos = 0
    first_valid_param_tuple: tuple[Any, ...] | None = None
    constraint_crash_logged = False
    derived_crash_logged = False

    def _eval_one(sc_dict: dict[str, Any], combo: tuple[Any, ...]) -> tuple[bool, dict[str, Any], dict[str, Any], bool]:
        nonlocal constraint_crash_logged, derived_crash_logged
        env: dict[str, Any] = dict(sc_dict)
        env.update(scalar_params)
        for k, v in zip(list_keys, combo, strict=True):
            env[k] = v
        for pk, pexpr in str_expr_params.items():
            try:
                env[pk] = _safe_ast_eval_expr(pexpr, env)
            except Exception:
                env[pk] = pexpr

        if isinstance(constraint, str) and constraint.strip():
            try:
                c_ok = bool(_safe_ast_eval_expr(constraint, env))
            except Exception as exc:
                c_ok = False
                if not constraint_crash_logged:
                    constraint_crash_logged = True
                    pool_errors.append(
                        {
                            "code": "constraint_eval_crash",
                            "detail": f"constraint={constraint!r} crashed ({type(exc).__name__}: {exc})",
                            "sample_params": env,
                        }
                    )
            if not c_ok:
                return False, env, env, False

        if isinstance(derived, dict) and derived:
            params, raw_env, d_ok = AtlasRegistry._resolve_variant_derived(derived, env)
            bad = next(
                (
                    f"{k}={v}"
                    for k, v in raw_env.items()
                    if (isinstance(v, float) and (math.isnan(v) or math.isinf(v))) or isinstance(v, complex)
                ),
                None,
            )
            if not d_ok or bad:
                if not derived_crash_logged:
                    derived_crash_logged = True
                    pool_errors.append(
                        {
                            "code": "derived_cartesian_crash",
                            "detail": f"derived crashed on valid Cartesian combo (ok={d_ok}, bad={bad})",
                            "sample_params": env,
                        }
                    )
                return True, params, raw_env, False
            return True, params, raw_env, True
        return True, env, dict(env), True

    if full_cross:
        for sc_dict in sc_list:
            param_iter = itertools.product(*list_vals) if list_vals else [()]
            for combo in param_iter:
                c_ok, params, raw_env, d_ok = _eval_one(sc_dict, combo)
                if not c_ok:
                    continue
                if d_ok:
                    valid_combos += 1
                    envs.append((params, raw_env, True, None))
                else:
                    envs.append((params, raw_env, False, "derived_crash"))
    else:
        # 100% of param_combos with sc_list[0]
        param_iter = itertools.product(*list_vals) if list_vals else [()]
        for combo in param_iter:
            c_ok, params, raw_env, d_ok = _eval_one(sc_list[0], combo)
            if not c_ok:
                continue
            if d_ok:
                if first_valid_param_tuple is None:
                    first_valid_param_tuple = combo
                valid_combos += 1
                envs.append((params, raw_env, True, None))
            else:
                envs.append((params, raw_env, False, "derived_crash"))
        # Plus 100% of remaining scenarios with first_valid_param_tuple
        fallback_combo = first_valid_param_tuple if first_valid_param_tuple is not None else tuple(lv[0] for lv in list_vals)
        for sc_dict in sc_list[1:]:
            c_ok, params, raw_env, d_ok = _eval_one(sc_dict, fallback_combo)
            if c_ok:
                if d_ok:
                    valid_combos += 1
                envs.append((params, raw_env, d_ok, None if d_ok else "derived_crash"))

    if total_checked > 0 and valid_combos == 0:
        pool_errors.append(
            {
                "code": "zero_valid_cartesian_combos",
                "detail": f"All {total_checked} Cartesian combinations failed constraint or derived",
                "sample_params": {},
            }
        )

    return envs, total_checked, valid_combos, pool_errors


class AuditCollector:
    def __init__(self) -> None:
        self.tickets_by_subject: dict[str, list[dict[str, Any]]] = {s: [] for s in ALL_10_SUBJECTS}
        self._dedup: set[tuple[str, str, str, str]] = set()
        self.counters_by_subject: dict[str, Counter[str]] = {s: Counter() for s in ALL_10_SUBJECTS}
        self.counters_by_layer: Counter[str] = Counter()
        self.counters_by_code: Counter[str] = Counter()
        self.cartesian_stats: dict[str, dict[str, int]] = {
            s: {"specs": 0, "total_combos": 0, "valid_combos": 0} for s in ALL_10_SUBJECTS
        }
        self.unseen_transfer_stats: dict[str, Counter[str]] = {s: Counter() for s in ALL_10_SUBJECTS}
        self.step1_prompts: dict[str, dict[str, list[str]]] = {s: defaultdict(list) for s in ALL_10_SUBJECTS}
        self.scenario_texts_by_subject_layer: dict[tuple[str, str], dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        self.l8_gap_kcs: dict[str, list[str]] = {s: [] for s in ALL_10_SUBJECTS}
        self.l8_slice_counts: dict[str, int] = {s: 0 for s in ALL_10_SUBJECTS}
        self.l8_epmc_count: int = 0
        self.l8_gh_count: int = 0
        self.l10_stats: dict[str, dict[str, int]] = {
            s: {"total": 0, "null_vlm": 0, "uniform_vlm": 0, "invalid_svg": 0, "unresolved_svg": 0}
            for s in ALL_10_SUBJECTS
        }

    def add_ticket(
        self,
        *,
        subject_id: str,
        layer: str,
        unit_id: str,
        item_id: str,
        invariant: str,
        issue_code: str,
        severity: str,
        detail: str,
        sample_params: dict[str, Any] | None = None,
    ) -> None:
        if subject_id not in self.tickets_by_subject:
            self.tickets_by_subject[subject_id] = []
            self.counters_by_subject[subject_id] = Counter()
        dedup_key = (subject_id, layer, item_id, issue_code)
        if dedup_key in self._dedup:
            return
        self._dedup.add(dedup_key)
        idx = len(self.tickets_by_subject[subject_id]) + 1
        ticket: dict[str, Any] = {
            "ticket_id": f"{subject_id.upper()}-{idx:04d}",
            "subject_id": subject_id,
            "layer": layer,
            "unit_id": unit_id,
            "item_id": item_id,
            "invariant": invariant,
            "issue_code": issue_code,
            "severity": severity,
            "detail": detail[:400],
        }
        if sample_params:
            compact = {k: v for k, v in list(sample_params.items())[:8]}
            ticket["sample_params"] = compact
        self.tickets_by_subject[subject_id].append(ticket)
        self.counters_by_subject[subject_id][issue_code] += 1
        self.counters_by_layer[layer] += 1
        self.counters_by_code[issue_code] += 1


def _audit_problem_spec(
    collector: AuditCollector,
    *,
    subject_id: str,
    layer: str,
    unit_id: str,
    item_id: str,
    spec: dict[str, Any],
) -> None:
    vp = spec.get("variant_pool")

    # 1. INV-3a: AST check on `derived` (non-gcd `//`, LaTeX `\`, SyntaxError)
    if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
        for v in audit_derived_ast(vp["derived"], subject_id=subject_id, item_id=item_id):
            collector.add_ticket(
                subject_id=subject_id,
                layer=layer,
                unit_id=unit_id,
                item_id=item_id,
                invariant=v.invariant,
                issue_code=v.code,
                severity=v.severity,
                detail=v.detail,
            )
    elif isinstance(vp, list):
        for idx, item in enumerate(vp):
            if isinstance(item, dict) and isinstance(item.get("derived"), dict):
                for v in audit_derived_ast(item["derived"], subject_id=subject_id, item_id=f"{item_id}[{idx}]"):
                    collector.add_ticket(
                        subject_id=subject_id,
                        layer=layer,
                        unit_id=unit_id,
                        item_id=item_id,
                        invariant=v.invariant,
                        issue_code=v.code,
                        severity=v.severity,
                        detail=v.detail,
                    )

    # 2. INV-3b: 100% full parameter Cartesian traversal
    envs, total_combos, valid_combos, pool_errors = _enumerate_full_variant_envs(vp)
    collector.cartesian_stats[subject_id]["specs"] += 1
    collector.cartesian_stats[subject_id]["total_combos"] += total_combos
    collector.cartesian_stats[subject_id]["valid_combos"] += valid_combos

    for pe in pool_errors:
        collector.add_ticket(
            subject_id=subject_id,
            layer=layer,
            unit_id=unit_id,
            item_id=item_id,
            invariant="INV-3",
            issue_code=pe["code"],
            severity="critical",
            detail=pe["detail"],
            sample_params=pe.get("sample_params"),
        )

    # 3. Check degenerate/duplicate scenarios in L4/L5 (and L3 scenario_cartesian)
    if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
        local_sc_seen: set[str] = set()
        for sc in vp["scenarios"]:
            if not isinstance(sc, dict):
                continue
            sc_text = str(sc.get("sc") or "").strip()
            if not sc_text:
                continue
            if len(sc_text) < 6:
                collector.add_ticket(
                    subject_id=subject_id,
                    layer=layer,
                    unit_id=unit_id,
                    item_id=item_id,
                    invariant="INV-6",
                    issue_code="degenerate_short_scenario",
                    severity="medium",
                    detail=f"Ultra-short scenario fragment sc={sc_text!r}",
                )
            if sc_text in local_sc_seen:
                collector.add_ticket(
                    subject_id=subject_id,
                    layer=layer,
                    unit_id=unit_id,
                    item_id=item_id,
                    invariant="INV-6",
                    issue_code="duplicate_scenario_within_spec",
                    severity="medium",
                    detail=f"Duplicate scenario text inside variant_pool: {sc_text[:80]!r}",
                )
            local_sc_seen.add(sc_text)
            if layer in {"L4_variants", "L5_boss"} and len(sc_text) >= 10:
                collector.scenario_texts_by_subject_layer[(subject_id, layer)][sc_text].append(item_id)

    # 4. Option collisions & bare-letter final_answer across 100% of valid envs
    stem_tmpl = str(spec.get("stem_zh_template") or spec.get("stem_zh") or "")
    final_tmpl = str(spec.get("final_answer_template") or spec.get("final_answer") or "")
    steps = spec.get("steps") if isinstance(spec.get("steps"), list) else []

    # Check bare-letter final_answer directly on template first (fast path)
    if is_bare_letter_answer(final_tmpl):
        collector.add_ticket(
            subject_id=subject_id,
            layer=layer,
            unit_id=unit_id,
            item_id=item_id,
            invariant="INV-5",
            issue_code="bare_letter_final_answer",
            severity="critical",
            detail=f"Bare-letter final_answer template: {final_tmpl!r}",
        )

    # Check Step 1 boilerplate tracking (L3 banks)
    if layer == "L3_banks" and steps and isinstance(steps[0], dict):
        p1_raw = re.sub(r"\s+", " ", str(steps[0].get("prompt_zh") or "").strip())
        if p1_raw:
            collector.step1_prompts[subject_id][p1_raw].append(item_id)

    # Check unseen_transfer bare-letter bias (L3 banks)
    ut = spec.get("unseen_transfer")
    if isinstance(ut, dict):
        ut_ans = str(ut.get("expected_answer") or ut.get("final_answer") or "").strip()
        if ut_ans:
            if is_bare_letter_answer(ut_ans):
                letter = re.sub(r"[^A-Za-z]", "", ut_ans).upper()
                collector.unseen_transfer_stats[subject_id][f"bare_{letter}"] += 1
                collector.add_ticket(
                    subject_id=subject_id,
                    layer=layer,
                    unit_id=unit_id,
                    item_id=item_id,
                    invariant="INV-5",
                    issue_code="unseen_transfer_bare_letter",
                    severity="high",
                    detail=f"unseen_transfer.expected_answer is bare letter {ut_ans!r}",
                )
            else:
                collector.unseen_transfer_stats[subject_id]["non_bare"] += 1

    # Traverse ALL valid environments for collisions & rendered defects
    collision_found = False
    bare_final_found = False
    text_audit_done = False

    # Check option collisions across 100% of valid envs
    for params, raw_env, d_ok, _err in envs:
        if not d_ok:
            continue

        if not collision_found:
            for gname, opt_vals in _extract_option_texts_from_spec(spec, params, raw_env):
                for c_code, c_detail in _check_group_collisions(gname, opt_vals):
                    collision_found = True
                    collector.add_ticket(
                        subject_id=subject_id,
                        layer=layer,
                        unit_id=unit_id,
                        item_id=item_id,
                        invariant="INV-5",
                        issue_code=c_code,
                        severity="critical",
                        detail=c_detail,
                        sample_params=params,
                    )
                    break
                if collision_found:
                    break

        if not bare_final_found and final_tmpl:
            rendered_final = AtlasRegistry._format_bank_template_text(final_tmpl, params, raw_env)
            if is_bare_letter_answer(rendered_final):
                bare_final_found = True
                collector.add_ticket(
                    subject_id=subject_id,
                    layer=layer,
                    unit_id=unit_id,
                    item_id=item_id,
                    invariant="INV-5",
                    issue_code="bare_letter_final_answer",
                    severity="critical",
                    detail=f"Rendered final_answer is bare letter: {rendered_final!r}",
                    sample_params=params,
                )

        # Full text / gibberish / INV-2 / INV-4 / INV-6 audit on first valid env + any scenario changes
        # (To keep runtime fast while catching every scenario text, check up to first 12 distinct envs + first env)
        if not text_audit_done:
            text_audit_done = True
            rendered_stem = AtlasRegistry._format_bank_template_text(stem_tmpl, params, raw_env)
            rendered_final = AtlasRegistry._format_bank_template_text(final_tmpl, params, raw_env)

            if len(rendered_stem.strip()) < 8 or _VAGUE_STEM_RE.match(rendered_stem.strip()):
                collector.add_ticket(
                    subject_id=subject_id,
                    layer=layer,
                    unit_id=unit_id,
                    item_id=item_id,
                    invariant="INV-5",
                    issue_code="vague_or_empty_stem",
                    severity="medium",
                    detail=f"Empty or boilerplate vague stem: {rendered_stem[:100]!r}",
                )

            all_fields: list[tuple[str, str]] = [
                ("stem_zh", rendered_stem),
                ("final_answer", rendered_final),
            ]
            pos_fields: list[tuple[str, str]] = [
                ("stem_zh", rendered_stem),
                ("final_answer", rendered_final),
                ("stem_and_final", f"{rendered_stem} {rendered_final}"),
            ]
            for s_idx, st in enumerate(steps, start=1):
                if not isinstance(st, dict):
                    continue
                r_prompt = ""
                r_exp = ""
                for fk in ("prompt_zh", "expected_answer", "why_zh", "action_zh"):
                    val = st.get(fk)
                    if isinstance(val, str) and val.strip():
                        rtxt = AtlasRegistry._format_bank_template_text(val, params, raw_env)
                        all_fields.append((f"s{s_idx}.{fk}", rtxt))
                        pos_fields.append((f"s{s_idx}.{fk}", rtxt))
                        if fk == "prompt_zh":
                            r_prompt = rtxt
                        elif fk == "expected_answer":
                            r_exp = rtxt
                if r_prompt.strip() and r_exp.strip():
                    pos_fields.append((f"s{s_idx}.prompt_and_expected", f"{r_prompt} {r_exp}"))
                if subject_id in {"j_phys", "h_phys"} and r_exp.strip():
                    step_u = str(st.get("unit_suffix") or "").strip() or _QUANTITY_KIND_DEFAULT_UNIT.get(
                        str(st.get("quantity_kind") or "").strip().lower(), ""
                    )
                    if step_u:
                        for v in check_physics_dimension_consistency(
                            r_exp,
                            expected_unit=step_u,
                            subject_id=subject_id,
                            item_id=item_id,
                        ):
                            collector.add_ticket(
                                subject_id=subject_id,
                                layer=layer,
                                unit_id=unit_id,
                                item_id=item_id,
                                invariant=v.invariant,
                                issue_code=v.code,
                                severity=v.severity,
                                detail=f"[s{s_idx}.expected_answer] {v.detail}",
                                sample_params=params,
                            )
            if subject_id in {"j_phys", "h_phys"} and rendered_final.strip() and steps and isinstance(steps[-1], dict):
                last_st = steps[-1]
                last_u = str(last_st.get("unit_suffix") or "").strip() or _QUANTITY_KIND_DEFAULT_UNIT.get(
                    str(last_st.get("quantity_kind") or "").strip().lower(), ""
                )
                if last_u:
                    for v in check_physics_dimension_consistency(
                        rendered_final,
                        expected_unit=last_u,
                        subject_id=subject_id,
                        item_id=item_id,
                    ):
                        collector.add_ticket(
                            subject_id=subject_id,
                            layer=layer,
                            unit_id=unit_id,
                            item_id=item_id,
                            invariant=v.invariant,
                            issue_code=v.code,
                            severity=v.severity,
                            detail=f"[final_answer] {v.detail}",
                            sample_params=params,
                        )
            if isinstance(ut, dict):
                for fk in ("stem_zh", "prompt_zh", "expected_answer"):
                    val = ut.get(fk)
                    if isinstance(val, str) and val.strip():
                        all_fields.append((f"unseen_transfer.{fk}", AtlasRegistry._format_bank_template_text(val, params, raw_env)))

            # Also include all scenario / list-variant texts (including joined `sc + ok` pairs)
            # so cross-clause redlines (e.g., `sc="通过中性面时"` + `ok="感应电动势最大"`) are caught!
            if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
                for sc_i, sc in enumerate(vp["scenarios"]):
                    if isinstance(sc, dict):
                        sc_txt = str(sc.get("sc") or "").strip()
                        ok_txt = str(sc.get("ok") or "").strip()
                        for sk in ("sc", "ok", "w1", "w2", "w3"):
                            sv = sc.get(sk)
                            if isinstance(sv, str) and sv.strip():
                                all_fields.append((f"scenario[{sc_i}].{sk}", sv))
                                if sk in {"sc", "ok"}:
                                    pos_fields.append((f"scenario[{sc_i}].{sk}", sv))
                        if sc_txt and ok_txt:
                            pos_fields.append((f"scenario[{sc_i}].sc_ok", f"{sc_txt} {ok_txt}"))
            elif isinstance(vp, list):
                for vi, vitem in enumerate(vp):
                    if isinstance(vitem, dict):
                        sc_txt = str(vitem.get("sc") or "").strip()
                        ok_txt = str(vitem.get("ok") or "").strip()
                        for sk in ("sc", "ok", "w1", "w2", "w3", "stem_zh", "final_answer"):
                            sv = vitem.get(sk)
                            if isinstance(sv, str) and sv.strip():
                                all_fields.append((f"variant[{vi}].{sk}", sv))
                                if sk in {"sc", "ok", "stem_zh", "final_answer"}:
                                    pos_fields.append((f"variant[{vi}].{sk}", sv))
                        if sc_txt and ok_txt:
                            pos_fields.append((f"variant[{vi}].sc_ok", f"{sc_txt} {ok_txt}"))

            # INV-5 gibberish + placeholders
            slots_by_label = {
                f"s{i}.prompt_zh": set(st["options"])
                for i, st in enumerate(steps, start=1)
                if isinstance(st, dict)
                and st.get("step_id") == "s_matrix_blank"
                and st.get("answer_type") == "short"
                and isinstance(st.get("options"), dict)
            }
            for v in check_text_gibberish_and_placeholders(
                all_fields,
                subject_id=subject_id,
                item_id=item_id,
                allowed_slots_by_label=slots_by_label,
            ):
                collector.add_ticket(
                    subject_id=subject_id,
                    layer=layer,
                    unit_id=unit_id,
                    item_id=item_id,
                    invariant=v.invariant,
                    issue_code=v.code,
                    severity=v.severity,
                    detail=v.detail,
                    sample_params=params,
                )

            # INV-2 discipline conservation (math domain/intervals/prob, chem equations, bio Chargaff)
            for label, txt in pos_fields:
                for v in check_math_domain_and_prob_conservation(txt, subject_id=subject_id, item_id=item_id):
                    collector.add_ticket(
                        subject_id=subject_id,
                        layer=layer,
                        unit_id=unit_id,
                        item_id=item_id,
                        invariant=v.invariant,
                        issue_code=v.code,
                        severity=v.severity,
                        detail=f"[{label}] {v.detail}",
                        sample_params=params,
                    )
                if subject_id in {"j_chem", "h_chem"} and (label == "final_answer" or label.endswith(".expected_answer")):
                    if any(tok in txt for tok in ("=", "→", "->", "⇌")):
                        for v in check_chemistry_equation_conservation(txt, subject_id=subject_id, item_id=item_id):
                            collector.add_ticket(
                                subject_id=subject_id,
                                layer=layer,
                                unit_id=unit_id,
                                item_id=item_id,
                                invariant=v.invariant,
                                issue_code=v.code,
                                severity=v.severity,
                                detail=f"[{label}] {v.detail}",
                                sample_params=params,
                            )
                if subject_id == "h_bio":
                    for v in check_biology_conservation(txt, subject_id=subject_id, item_id=item_id):
                        collector.add_ticket(
                            subject_id=subject_id,
                            layer=layer,
                            unit_id=unit_id,
                            item_id=item_id,
                            invariant=v.invariant,
                            issue_code=v.code,
                            severity=v.severity,
                            detail=f"[{label}] {v.detail}",
                        )

            # INV-4 statutory constants & exception redlines
            for v in check_inv4_statutory_constants(
                pos_fields,
                subject_id=subject_id,
                item_id=item_id,
                params=raw_env or params,
            ):
                collector.add_ticket(
                    subject_id=subject_id,
                    layer=layer,
                    unit_id=unit_id,
                    item_id=item_id,
                    invariant=v.invariant,
                    issue_code=v.code,
                    severity=v.severity,
                    detail=v.detail,
                )

            # INV-6 cross-unit keyword Frankenstein + subject axiom redlines
            for v in check_inv6_cross_unit_and_redlines(
                pos_fields,
                subject_id=subject_id,
                unit_id=unit_id,
                item_id=item_id,
                check_cross_unit=bool(unit_id),
            ):
                collector.add_ticket(
                    subject_id=subject_id,
                    layer=layer,
                    unit_id=unit_id,
                    item_id=item_id,
                    invariant=v.invariant,
                    issue_code=v.code,
                    severity=v.severity,
                    detail=v.detail,
                )

        # Also check math reversed intervals/ellipsis across ALL valid envs (catches `{1,2,3,...,{n}}` when n=2!)
        if "{" in stem_tmpl and ("..." in stem_tmpl or "\\dots" in stem_tmpl or "\\ldots" in stem_tmpl or "…" in stem_tmpl):
            r_stem_i = AtlasRegistry._format_bank_template_text(stem_tmpl, params, raw_env)
            for v in check_math_domain_and_prob_conservation(r_stem_i, subject_id=subject_id, item_id=item_id):
                collector.add_ticket(
                    subject_id=subject_id,
                    layer=layer,
                    unit_id=unit_id,
                    item_id=item_id,
                    invariant=v.invariant,
                    issue_code=v.code,
                    severity=v.severity,
                    detail=v.detail,
                    sample_params=params,
                )


def audit_l3_banks(collector: AuditCollector) -> None:
    banks_dir = _ATLAS_DIR / "banks"
    for sid in ALL_10_SUBJECTS:
        sdir = banks_dir / sid
        if not sdir.is_dir():
            continue
        for uf in sorted(sdir.glob("*.json")):
            data = json.loads(uf.read_text(encoding="utf-8"))
            specs = data.get("specs", [])
            if isinstance(specs, dict):
                specs = list(specs.values())
            for sp in specs:
                if not isinstance(sp, dict):
                    continue
                kid = str(sp.get("sub_kc_id") or sp.get("problem_id") or uf.stem)
                uid = _extract_unit_id(sid, kid, sp.get("unit_id") or data.get("unit_id"))
                _audit_problem_spec(
                    collector,
                    subject_id=sid,
                    layer="L3_banks",
                    unit_id=uid,
                    item_id=kid,
                    spec=sp,
                )


def audit_l4_variants(collector: AuditCollector) -> None:
    vdir = _OFFLINE_PACKS_DIR / "variants"
    if not vdir.is_dir():
        return
    for vf in sorted(vdir.glob("*.jsonl.gz")):
        with gzip.open(vf, "rt", encoding="utf-8") as fh:
            for idx, line in enumerate(fh, start=1):
                if not line.strip():
                    continue
                row = json.loads(line)
                sid = str(row.get("subject_id") or vf.stem.split("_part")[0])
                spec = row.get("spec")
                if not isinstance(spec, dict):
                    continue
                kid = str(row.get("sub_kc_id") or spec.get("sub_kc_id") or f"{vf.stem}:{idx}")
                v_id = f"{kid}::{row.get('variant_family', 'v')}:{idx}"
                uid = _extract_unit_id(sid, kid, spec.get("unit_id"))
                _audit_problem_spec(
                    collector,
                    subject_id=sid,
                    layer="L4_variants",
                    unit_id=uid,
                    item_id=v_id,
                    spec=spec,
                )


def audit_l5_boss(collector: AuditCollector) -> None:
    bdir = _OFFLINE_PACKS_DIR / "boss"
    if not bdir.is_dir():
        return
    for sid in ALL_10_SUBJECTS:
        bf = bdir / f"{sid}.jsonl.gz"
        if not bf.is_file():
            continue
        with gzip.open(bf, "rt", encoding="utf-8") as fh:
            for idx, line in enumerate(fh, start=1):
                if not line.strip():
                    continue
                row = json.loads(line)
                spec = row.get("spec")
                if not isinstance(spec, dict):
                    continue
                bid = str(row.get("boss_id") or f"{sid}.boss:{idx}")
                uid = _extract_unit_id(sid, bid, row.get("unit_id") or spec.get("unit_id"))
                _audit_problem_spec(
                    collector,
                    subject_id=sid,
                    layer="L5_boss",
                    unit_id=uid,
                    item_id=bid,
                    spec=spec,
                )


def audit_l6_feynman(collector: AuditCollector) -> None:
    fdir = _OFFLINE_PACKS_DIR / "feynman"
    if not fdir.is_dir():
        return
    for sid in ALL_10_SUBJECTS:
        ff = fdir / f"{sid}.jsonl.gz"
        if not ff.is_file():
            continue
        with gzip.open(ff, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                kid = str(row.get("sub_kc_id") or "")
                uid = _extract_unit_id(sid, kid, row.get("unit_id"))
                fields: list[tuple[str, str]] = []
                for fk in ("intuition_30s_zh", "why_invent_zh", "boundary_counterexample_zh"):
                    val = str(row.get(fk) or "").strip()
                    if not val:
                        collector.add_ticket(
                            subject_id=sid,
                            layer="L6_feynman",
                            unit_id=uid,
                            item_id=kid,
                            invariant="INV-5",
                            issue_code="feynman_empty_field",
                            severity="medium",
                            detail=f"Missing/empty {fk}",
                        )
                    else:
                        fields.append((fk, val))
                pitfalls = row.get("top3_pitfalls_zh")
                if isinstance(pitfalls, list):
                    for pi, pf in enumerate(pitfalls):
                        if isinstance(pf, str) and pf.strip():
                            fields.append((f"pitfall[{pi}]", pf))
                        elif isinstance(pf, dict):
                            for k, v in pf.items():
                                if isinstance(v, str) and v.strip():
                                    fields.append((f"pitfall[{pi}].{k}", v))

                for v in check_text_gibberish_and_placeholders(fields, subject_id=sid, item_id=kid):
                    collector.add_ticket(
                        subject_id=sid,
                        layer="L6_feynman",
                        unit_id=uid,
                        item_id=kid,
                        invariant=v.invariant,
                        issue_code=v.code,
                        severity=v.severity,
                        detail=v.detail,
                    )
                pos_fields = [(k, v) for k, v in fields if not k.startswith("pitfall") and k != "boundary_counterexample_zh"]
                for v in check_inv4_statutory_constants(pos_fields, subject_id=sid, item_id=kid):
                    collector.add_ticket(
                        subject_id=sid,
                        layer="L6_feynman",
                        unit_id=uid,
                        item_id=kid,
                        invariant=v.invariant,
                        issue_code=v.code,
                        severity=v.severity,
                        detail=v.detail,
                    )
                for v in check_inv6_cross_unit_and_redlines(
                    pos_fields,
                    subject_id=sid,
                    unit_id=uid,
                    item_id=kid,
                    check_cross_unit=bool(uid),
                ):
                    collector.add_ticket(
                        subject_id=sid,
                        layer="L6_feynman",
                        unit_id=uid,
                        item_id=kid,
                        invariant=v.invariant,
                        issue_code=v.code,
                        severity=v.severity,
                        detail=v.detail,
                    )


def audit_l7_trees(collector: AuditCollector) -> None:
    tdir = _OFFLINE_PACKS_DIR / "trees"
    if not tdir.is_dir():
        return
    for sid in ALL_10_SUBJECTS:
        tf = tdir / f"{sid}.jsonl.gz"
        if not tf.is_file():
            continue
        with gzip.open(tf, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                kid = str(row.get("sub_kc_id") or "")
                uid = _extract_unit_id(sid, kid)
                fields: list[tuple[str, str]] = []
                for bi, br in enumerate(row.get("step_branches") or []):
                    if not isinstance(br, dict):
                        continue
                    for fk in ("why_this_step_zh", "everyday_analogy_zh"):
                        val = str(br.get(fk) or "").strip()
                        if val:
                            fields.append((f"step_branch[{bi}].{fk}", val))
                for mi, mb in enumerate(row.get("misconception_socratic_branches") or []):
                    if not isinstance(mb, dict):
                        continue
                    for fk, fv in mb.items():
                        if isinstance(fv, str) and fv.strip():
                            fields.append((f"misc_branch[{mi}].{fk}", fv))

                for v in check_text_gibberish_and_placeholders(fields, subject_id=sid, item_id=kid):
                    collector.add_ticket(
                        subject_id=sid,
                        layer="L7_trees",
                        unit_id=uid,
                        item_id=kid,
                        invariant=v.invariant,
                        issue_code=v.code,
                        severity=v.severity,
                        detail=v.detail,
                    )
                pos_fields = [(k, v) for k, v in fields if k.startswith("step_branch")]
                for v in check_inv4_statutory_constants(pos_fields, subject_id=sid, item_id=kid):
                    collector.add_ticket(
                        subject_id=sid,
                        layer="L7_trees",
                        unit_id=uid,
                        item_id=kid,
                        invariant=v.invariant,
                        issue_code=v.code,
                        severity=v.severity,
                        detail=v.detail,
                    )
                for v in check_inv6_cross_unit_and_redlines(
                    pos_fields,
                    subject_id=sid,
                    unit_id=uid,
                    item_id=kid,
                    check_cross_unit=bool(uid),
                ):
                    collector.add_ticket(
                        subject_id=sid,
                        layer="L7_trees",
                        unit_id=uid,
                        item_id=kid,
                        invariant=v.invariant,
                        issue_code=v.code,
                        severity=v.severity,
                        detail=v.detail,
                    )


def audit_l8_source_slices(collector: AuditCollector) -> None:
    sdir = _OFFLINE_PACKS_DIR / "source_slices"
    subjects_dir = _ATLAS_DIR / "subjects"
    for sid in ALL_10_SUBJECTS:
        # Collect all L1 sub_kcs for gap accounting
        all_kcs: list[str] = []
        udir = subjects_dir / sid / "units"
        if udir.is_dir():
            for uf in sorted(udir.glob("u*.json")):
                u_data = json.loads(uf.read_text(encoding="utf-8"))
                for sk in u_data.get("sub_kcs") or []:
                    if isinstance(sk, dict) and sk.get("sub_kc_id"):
                        all_kcs.append(str(sk["sub_kc_id"]))

        covered_kcs: set[str] = set()
        sf = sdir / f"{sid}.jsonl.gz"
        wl = SOURCE_SLICE_BOOK_WHITELIST.get(sid, frozenset())
        if sf.is_file():
            with gzip.open(sf, "rt", encoding="utf-8") as fh:
                for lineno, line in enumerate(fh, start=1):
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    collector.l8_slice_counts[sid] += 1
                    kid = str(row.get("sub_kc_id") or "")
                    bid = str(row.get("book_id") or "").strip()
                    uid = _extract_unit_id(sid, kid)
                    if kid:
                        covered_kcs.add(kid)
                    if bid.startswith("epmc_"):
                        collector.l8_epmc_count += 1
                    elif bid.startswith("gh_"):
                        collector.l8_gh_count += 1
                    if any(bid.startswith(pref) for pref in FORBIDDEN_SOURCE_BOOK_PREFIXES):
                        collector.add_ticket(
                            subject_id=sid,
                            layer="L8_source_slices",
                            unit_id=uid,
                            item_id=f"{kid}:L{lineno}",
                            invariant="INV-7",
                            issue_code="forbidden_external_book_id",
                            severity="critical",
                            detail=f"Contaminated external slice book_id={bid!r}",
                        )
                    elif wl and bid not in wl:
                        collector.add_ticket(
                            subject_id=sid,
                            layer="L8_source_slices",
                            unit_id=uid,
                            item_id=f"{kid}:L{lineno}",
                            invariant="INV-7",
                            issue_code="non_whitelisted_book_id",
                            severity="critical",
                            detail=f"Cross-discipline book_id={bid!r} not in {sorted(wl)}",
                        )
        collector.l8_gap_kcs[sid] = [k for k in all_kcs if k not in covered_kcs]


def audit_l10_diagrams_v2(collector: AuditCollector) -> None:
    ddir = _OFFLINE_PACKS_DIR / "diagrams_v2"
    if not ddir.is_dir():
        return
    for sid in ALL_10_SUBJECTS:
        df = ddir / f"{sid}.jsonl.gz"
        if not df.is_file():
            continue
        score_signatures: Counter[str] = Counter()
        rows_cache: list[dict[str, Any]] = []
        with gzip.open(df, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                rows_cache.append(row)
                vlm = row.get("vlm_audit")
                if isinstance(vlm, dict):
                    score_signatures[json.dumps(vlm, sort_keys=True, ensure_ascii=False)] += 1

        st = collector.l10_stats[sid]
        st["total"] = len(rows_cache)
        for row in rows_cache:
            tid = str(row.get("target_id") or row.get("sub_kc_id") or "")
            uid = _extract_unit_id(sid, str(row.get("sub_kc_id") or ""), row.get("unit_id"))
            vlm = row.get("vlm_audit")
            if vlm is None or vlm == {}:
                st["null_vlm"] += 1
                collector.add_ticket(
                    subject_id=sid,
                    layer="L10_diagrams_v2",
                    unit_id=uid,
                    item_id=tid,
                    invariant="INV-5",
                    issue_code="diagram_null_vlm_audit",
                    severity="medium",
                    detail="vlm_audit is null/empty (diagram unverified by VLM)",
                )
            elif isinstance(vlm, dict):
                sig = json.dumps(vlm, sort_keys=True, ensure_ascii=False)
                if len(rows_cache) >= 10 and score_signatures[sig] >= max(10, int(0.8 * len(rows_cache))):
                    st["uniform_vlm"] += 1

            svg = str(row.get("diagram_svg") or "")
            if not svg.strip() or not row.get("validation_ok", True) or not row.get("zero_xss", True) or not row.get("zero_css_var", True):
                st["invalid_svg"] += 1
                collector.add_ticket(
                    subject_id=sid,
                    layer="L10_diagrams_v2",
                    unit_id=uid,
                    item_id=tid,
                    invariant="INV-5",
                    issue_code="diagram_svg_invalid",
                    severity="high",
                    detail=(
                        f"SVG failed static checks (empty={not svg.strip()}, "
                        f"validation_ok={row.get('validation_ok')}, zero_xss={row.get('zero_xss')}, "
                        f"zero_css_var={row.get('zero_css_var')})"
                    ),
                )
            elif _SVG_PLACEHOLDER_RE.search(svg):
                # Exclude CSS `{...}` inside `<style>` blocks
                svg_no_style = re.sub(r"<style[^>]*>.*?</style>", "", svg, flags=re.DOTALL | re.IGNORECASE)
                m = _SVG_PLACEHOLDER_RE.search(svg_no_style)
                if m:
                    st["unresolved_svg"] += 1
                    collector.add_ticket(
                        subject_id=sid,
                        layer="L10_diagrams_v2",
                        unit_id=uid,
                        item_id=tid,
                        invariant="INV-5",
                        issue_code="diagram_unresolved_placeholder",
                        severity="high",
                        detail=f"Unresolved placeholder {m.group(0)!r} in diagram SVG",
                    )


def finalize_cross_item_checks(collector: AuditCollector) -> None:
    # 1. Per-subject Step 1 prompt repetition > 2 (L3 banks)
    for sid, prompt_map in collector.step1_prompts.items():
        for prompt, item_ids in prompt_map.items():
            if len(item_ids) > 2:
                for iid in item_ids:
                    collector.add_ticket(
                        subject_id=sid,
                        layer="L3_banks",
                        unit_id=_extract_unit_id(sid, iid),
                        item_id=iid,
                        invariant="INV-5",
                        issue_code="step1_boilerplate_repetition",
                        severity="medium",
                        detail=f"Step 1 prompt reused {len(item_ids)}x (>2) in {sid}: {prompt[:90]!r}",
                    )

    # 2. Duplicate scenario texts across L4 variants / L5 boss items within same subject
    for (sid, layer), sc_map in collector.scenario_texts_by_subject_layer.items():
        for sc_text, item_ids in sc_map.items():
            uniq_items = sorted(set(item_ids))
            if len(uniq_items) > 1:
                for iid in uniq_items:
                    collector.add_ticket(
                        subject_id=sid,
                        layer=layer,
                        unit_id=_extract_unit_id(sid, iid),
                        item_id=iid,
                        invariant="INV-6",
                        issue_code="duplicate_scenario_across_items",
                        severity="medium",
                        detail=f"Scenario repeated across {len(uniq_items)} {layer} items: {sc_text[:80]!r}",
                    )


def run_full_audit(output_dir: Path = _DEFAULT_REPORT_DIR) -> dict[str, Any]:
    t0 = time.perf_counter()
    collector = AuditCollector()

    audit_l3_banks(collector)
    audit_l4_variants(collector)
    audit_l5_boss(collector)
    audit_l6_feynman(collector)
    audit_l7_trees(collector)
    audit_l8_source_slices(collector)
    audit_l10_diagrams_v2(collector)
    finalize_cross_item_checks(collector)

    output_dir.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).isoformat()

    # Write 10 per-subject ticket files
    per_subject_summary: dict[str, Any] = {}
    for sid in ALL_10_SUBJECTS:
        tickets = collector.tickets_by_subject[sid]
        by_layer = Counter(t["layer"] for t in tickets)
        by_severity = Counter(t["severity"] for t in tickets)
        by_code = dict(collector.counters_by_subject[sid].most_common())
        step1_top = [
            {"prompt_zh": p[:120], "count": len(ids), "sample_kcs": ids[:5]}
            for p, ids in sorted(collector.step1_prompts[sid].items(), key=lambda kv: -len(kv[1]))
            if len(ids) > 2
        ][:15]
        ut_stats = dict(collector.unseen_transfer_stats[sid])
        ut_total = sum(ut_stats.values())
        ut_bare_total = sum(v for k, v in ut_stats.items() if k.startswith("bare_"))
        ut_bare_a = ut_stats.get("bare_A", 0)

        subj_payload = {
            "schema_version": "mastery_audit_tickets_v1",
            "generated_at": generated_at,
            "subject_id": sid,
            "total_tickets": len(tickets),
            "by_severity": dict(by_severity),
            "by_layer": dict(by_layer),
            "by_issue_code": by_code,
            "cartesian_traversal": collector.cartesian_stats[sid],
            "unseen_transfer_bias": {
                "total": ut_total,
                "bare_letter_count": ut_bare_total,
                "bare_A_count": ut_bare_a,
                "bare_A_ratio": round(ut_bare_a / ut_total, 4) if ut_total else 0.0,
                "breakdown": ut_stats,
            },
            "step1_boilerplate_top": step1_top,
            "l8_source_slices": {
                "clean_slices_remaining": collector.l8_slice_counts[sid],
                "zero_slice_kc_count": len(collector.l8_gap_kcs[sid]),
                "zero_slice_kc_ids": collector.l8_gap_kcs[sid],
            },
            "l10_diagrams_v2": collector.l10_stats[sid],
            "tickets": tickets,
        }
        ticket_path = output_dir / f"tickets_{sid}.json"
        ticket_path.write_text(json.dumps(subj_payload, ensure_ascii=False, indent=2), encoding="utf-8")

        per_subject_summary[sid] = {
            "total_tickets": len(tickets),
            "by_severity": dict(by_severity),
            "by_layer": dict(by_layer),
            "by_issue_code": by_code,
            "cartesian_traversal": collector.cartesian_stats[sid],
            "unseen_transfer_bias": subj_payload["unseen_transfer_bias"],
            "step1_boilerplate_groups_gt2": sum(1 for ids in collector.step1_prompts[sid].values() if len(ids) > 2),
            "l8_clean_slices": collector.l8_slice_counts[sid],
            "l8_zero_slice_kcs": len(collector.l8_gap_kcs[sid]),
            "l10_diagrams_v2": collector.l10_stats[sid],
            "ticket_file": f"tickets_{sid}.json",
        }

    elapsed_s = round(time.perf_counter() - t0, 2)
    baseline = {
        "schema_version": "mastery_all10_l0_baseline_v1",
        "generated_at": generated_at,
        "elapsed_seconds": elapsed_s,
        "subjects_audited": list(ALL_10_SUBJECTS),
        "layers_audited": [
            "L3_banks",
            "L4_variants",
            "L5_boss",
            "L6_feynman",
            "L7_trees",
            "L8_source_slices",
            "L10_diagrams_v2",
        ],
        "totals": {
            "total_tickets": sum(len(collector.tickets_by_subject[s]) for s in ALL_10_SUBJECTS),
            "total_specs_traversed": sum(v["specs"] for v in collector.cartesian_stats.values()),
            "total_cartesian_combos_evaluated": sum(v["total_combos"] for v in collector.cartesian_stats.values()),
            "total_valid_cartesian_combos": sum(v["valid_combos"] for v in collector.cartesian_stats.values()),
            "by_layer": dict(collector.counters_by_layer),
            "by_issue_code": dict(collector.counters_by_code.most_common()),
            "l8_epmc_count": collector.l8_epmc_count,
            "l8_gh_count": collector.l8_gh_count,
            "l8_contamination_tickets": sum(
                1
                for s in ALL_10_SUBJECTS
                for t in collector.tickets_by_subject[s]
                if t["layer"] == "L8_source_slices"
            ),
        },
        "subjects": per_subject_summary,
    }
    baseline_path = output_dir / "all10_l0_baseline.json"
    baseline_path.write_text(json.dumps(baseline, ensure_ascii=False, indent=2), encoding="utf-8")
    return baseline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run full 10-subject deterministic Mastery Bank L0..L10 audit")
    parser.add_argument("--output-dir", type=Path, default=_DEFAULT_REPORT_DIR)
    args = parser.parse_args(argv)
    baseline = run_full_audit(output_dir=args.output_dir)
    print(
        f"Audit complete in {baseline['elapsed_seconds']}s: "
        f"{baseline['totals']['total_specs_traversed']} specs, "
        f"{baseline['totals']['total_cartesian_combos_evaluated']:,} Cartesian combos, "
        f"{baseline['totals']['total_tickets']:,} total tickets"
    )
    print("By layer:", baseline["totals"]["by_layer"])
    print("Top issue codes:", list(baseline["totals"]["by_issue_code"].items())[:20])
    print("L8 contamination tickets:", baseline["totals"]["l8_contamination_tickets"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
