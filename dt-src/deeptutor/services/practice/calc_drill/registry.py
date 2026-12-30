"""Curriculum registry, problem generation, grading pipeline, and KC dispatch resolution."""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from deeptutor.services.practice.math_verifier import check_symbolic_equivalence
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.stem_verifiers.univ_stem import (
    verify_linalg_answer,
    verify_prob_answer,
    verify_univ_calc_answer,
)

from .base import DOMAIN_SPECS, CalcLevelSpec, CalcProblem, TrackId
from .generators import GENERATOR_BY_ID
from .store import CalcDrillStore
from .ugly_filter import UglyNumberFilter

_CURRICULUM_PATH = Path(__file__).with_name("calc_300_curriculum.json")


def normalize_track(track: str | None) -> TrackId:
    raw = str(track or "M1").strip().upper()
    mapping: dict[str, TrackId] = {
        "M1": "M1",
        "MATH1": "M1",
        "M2": "M2",
        "MATH2": "M2",
        "M3": "M3",
        "MATH3": "M3",
    }
    if raw not in mapping:
        raise ValueError(f"Invalid kaoyan track: {track!r}")
    return mapping[raw]


@lru_cache(maxsize=1)
def load_curriculum() -> tuple[CalcLevelSpec, ...]:
    raw = json.loads(_CURRICULUM_PATH.read_text(encoding="utf-8"))
    levels: list[CalcLevelSpec] = []
    for row in raw["levels"]:
        levels.append(
            CalcLevelSpec(
                level_no=int(row["level_no"]),
                code=str(row["code"]),
                domain_id=row["domain_id"],
                title_zh=str(row["title_zh"]),
                title_en=str(row["title_en"]),
                generator_id=str(row["generator_id"]),
                atlas_kc_id=str(row["atlas_kc_id"]),
                difficulty=int(row["difficulty"]),
                kaoyan_tracks=tuple(row["kaoyan_tracks"]),
                canonical_seed=int(row.get("canonical_seed", int(row["level_no"]) * 17 + 1)),
            )
        )
    return tuple(levels)


@lru_cache(maxsize=1)
def _levels_by_no() -> dict[int, CalcLevelSpec]:
    return {lv.level_no: lv for lv in load_curriculum()}


@lru_cache(maxsize=1)
def _levels_by_code() -> dict[str, CalcLevelSpec]:
    return {lv.code.upper(): lv for lv in load_curriculum()}


def get_level_spec(level_no: int) -> CalcLevelSpec:
    spec = _levels_by_no().get(int(level_no))
    if spec is None:
        raise KeyError(f"Unknown calc_drill level_no: {level_no}")
    return spec


def list_levels_for_track(track: str = "M1") -> list[CalcLevelSpec]:
    norm = normalize_track(track)
    return [lv for lv in load_curriculum() if norm in lv.kaoyan_tracks]


def generate_problem(
    level_no: int,
    seed: int | None = None,
    *,
    ugly_filter: UglyNumberFilter | None = None,
) -> CalcProblem:
    spec = get_level_spec(level_no)
    gen = GENERATOR_BY_ID.get(spec.generator_id)
    if gen is None:
        raise KeyError(f"Unknown generator_id: {spec.generator_id}")
    eff_seed = spec.canonical_seed if seed is None else int(seed)
    return gen.generate(spec, eff_seed, ugly_filter=ugly_filter)


def get_curriculum_payload(
    *,
    track: str = "M1",
    store: CalcDrillStore | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    norm_track = normalize_track(track)
    st = store or CalcDrillStore()
    progress_map = st.get_all_level_progress(user_id=user_id)
    track_levels = list_levels_for_track(norm_track)

    by_domain: dict[str, list[CalcLevelSpec]] = {d.domain_id: [] for d in DOMAIN_SPECS}
    for lv in track_levels:
        by_domain[lv.domain_id].append(lv)

    domains_out: list[dict[str, Any]] = []
    completed_levels = 0
    mastered_levels = 0

    for d in DOMAIN_SPECS:
        dom_levels = by_domain[d.domain_id]
        dom_completed = 0
        lv_items: list[dict[str, Any]] = []
        for lv in dom_levels:
            prog = progress_map.get(lv.level_no)
            status = str(prog["status"]) if prog else "available"
            if status not in ("available", "completed", "mastered"):
                status = "available"
            if status in ("completed", "mastered"):
                dom_completed += 1
                completed_levels += 1
            if status == "mastered":
                mastered_levels += 1
            lv_items.append(
                {
                    "level_no": lv.level_no,
                    "code": lv.code,
                    "title_zh": lv.title_zh,
                    "title_en": lv.title_en,
                    "generator_id": lv.generator_id,
                    "atlas_kc_id": lv.atlas_kc_id,
                    "difficulty": lv.difficulty,
                    "kaoyan_tracks": list(lv.kaoyan_tracks),
                    "status": status,
                    "best_accuracy_pct": prog["best_accuracy_pct"] if prog else None,
                    "attempts_count": int(prog["attempts_count"]) if prog else 0,
                    "streak": int(prog["streak"]) if prog else 0,
                }
            )
        domains_out.append(
            {
                "domain_id": d.domain_id,
                "title_zh": d.title_zh,
                "title_en": d.title_en,
                "total_count": len(lv_items),
                "completed_count": dom_completed,
                "levels": lv_items,
            }
        )

    return {
        "track": norm_track,
        "total_levels": len(track_levels),
        "completed_levels": completed_levels,
        "mastered_levels": mastered_levels,
        "domains": domains_out,
    }


def create_session_payload(
    *,
    level_no: int,
    track: str | None = None,
    seed: int | None = None,
    count: int = 1,
) -> dict[str, Any]:
    spec = get_level_spec(level_no)
    norm_track: TrackId = normalize_track(track) if track is not None else spec.kaoyan_tracks[0]
    base_seed = spec.canonical_seed if seed is None else int(seed)
    n_items = max(1, min(5, int(count)))

    items: list[dict[str, Any]] = []
    for idx in range(n_items):
        item_seed = (base_seed + idx * 7919) % 2_147_483_647
        prob = generate_problem(level_no, item_seed)
        items.append(
            {
                "item_index": idx,
                "seed": item_seed,
                "prompt_latex": prob.prompt_latex,
                "prompt_zh": prob.prompt_zh,
                "prompt_en": prob.prompt_en,
                "hint_zh": prob.hint_zh,
                "hint_en": prob.hint_en,
                "input_kind": prob.input_kind,
                "expected_format_hint_zh": prob.expected_format_hint_zh,
                "expected_format_hint_en": prob.expected_format_hint_en,
            }
        )

    token_src = f"{level_no}:{norm_track}:{base_seed}:{n_items}".encode("utf-8")
    session_token = f"cds_{hashlib.sha256(token_src).hexdigest()[:16]}"
    return {
        "session_token": session_token,
        "level_no": spec.level_no,
        "track": norm_track,
        "domain_id": spec.domain_id,
        "generator_id": spec.generator_id,
        "atlas_kc_id": spec.atlas_kc_id,
        "items": items,
    }


def _strip_ode_lhs(raw: str) -> str:
    s = str(raw or "").strip().strip("$").strip()
    if s.count("=") == 1:
        lhs, rhs = s.split("=", 1)
        if re.fullmatch(r"y(?:\(x\))?", re.sub(r"\s+", "", lhs)):
            return rhs.strip()
    return s


def _verify_ode_general_solution(
    problem: CalcProblem,
    answer: str,
) -> tuple[bool, str | None]:
    """Deterministic SymPy ODE verifier for general solutions (checks +C and differential equation residual)."""
    import sympy as sp

    from deeptutor.services.practice.stem_verifiers.univ_stem import _parse_calc_sympy

    ctx = problem.problem_context or {}
    ode_kind = str(ctx.get("ode_kind") or "")
    ans_rhs = _strip_ode_lhs(answer)
    exp_rhs = _strip_ode_lhs(problem.expected_answer)
    sa = _parse_calc_sympy(ans_rhs)
    se = _parse_calc_sympy(exp_rhs)
    if sa is None or se is None:
        return False, problem.primary_misconception_code

    x = sp.Symbol("x", real=True)
    if ode_kind in ("first_linear", "bernoulli"):
        c_syms = [s for s in sa.free_symbols if s.name in ("C", "C_1", "c")]
        if not c_syms:
            return False, "uc_indef_const_c_missing"
        c_sym = c_syms[0]
        if sp.simplify(sp.diff(sa, c_sym)) == 0:
            return False, "uc_indef_const_c_missing"

        P_expr = _parse_calc_sympy(str(ctx.get("P", "0")))
        Q_expr = _parse_calc_sympy(str(ctx.get("Q", "0")))
        if P_expr is not None and Q_expr is not None:
            if ode_kind == "first_linear":
                resid = sp.diff(sa, x) + P_expr * sa - Q_expr
            else:
                n_pow = int(ctx.get("n", 2))
                resid = sp.diff(sa, x) + P_expr * sa - Q_expr * (sa**n_pow)
            try:
                if sp.simplify(resid) == 0:
                    return True, None
            except Exception:
                pass
            # Multi-point numeric residual check (for fractional powers in Bernoulli)
            try:
                hits = 0
                for c_val in (1.5, 2.3):
                    r_c = resid.subs(c_sym, c_val)
                    for x_val in (0.3, 0.7, 1.1):
                        val = complex(r_c.subs(x, x_val).evalf(15))
                        if val.real == val.real and abs(val.imag) < 1e-6 and abs(val.real) < 1e-5:
                            hits += 1
                if hits >= 4:
                    return True, None
            except Exception:
                pass
        return False, "uc_ode_homog_only"

    if ode_kind == "second_const":
        c_syms_a = sorted(
            [s for s in sa.free_symbols if re.fullmatch(r"C_?\d+", s.name)], key=lambda s: s.name
        )
        if len(c_syms_a) < 2:
            return False, "uc_indef_const_c_missing"
        basis_a = [sp.simplify(sp.diff(sa, cs)) for cs in c_syms_a]
        n_b = len(basis_a)
        W = sp.Matrix([[sp.diff(basis_a[j], x, i) for j in range(n_b)] for i in range(n_b)])
        try:
            if sp.simplify(W.det()) == 0:
                return False, "uc_ode_char_root_mult"
        except Exception:
            pass
        p_val = int(ctx.get("p", 0))
        q_val = int(ctx.get("q", 0))
        rhs_expr = _parse_calc_sympy(str(ctx.get("rhs", "0")))
        if rhs_expr is not None:
            resid = sp.diff(sa, x, 2) + p_val * sp.diff(sa, x) + q_val * sa - rhs_expr
            try:
                if sp.simplify(resid) == 0 or sp.trigsimp(resid) == 0:
                    return True, None
            except Exception:
                pass
        return False, "uc_ode_char_root_mult"

    return False, problem.primary_misconception_code


def _verify_problem_answer(problem: CalcProblem, answer: str) -> tuple[bool, str | None]:
    ans_clean = str(answer or "").strip()
    if not ans_clean:
        return False, problem.primary_misconception_code

    if problem.subject_id == "u_linalg":
        res = verify_linalg_answer(
            problem.expected_answer,
            ans_clean,
            question=problem.prompt_latex,
            checker=problem.checker,
            subject_id="u_linalg",
            language="zh",
            problem_context=problem.problem_context,
        )
        if res.passed:
            return True, None
        code = str(
            (res.details or {}).get("misconception_code") or problem.primary_misconception_code
        )
        return False, code

    if problem.subject_id == "u_prob":
        res = verify_prob_answer(
            problem.expected_answer,
            ans_clean,
            question=problem.prompt_latex,
            checker=problem.checker,
            subject_id="u_prob",
            language="zh",
            problem_context=problem.problem_context,
        )
        if res.passed:
            return True, None
        code = str(
            (res.details or {}).get("misconception_code") or problem.primary_misconception_code
        )
        return False, code

    # u_calc
    if problem.problem_context.get("ode_kind"):
        return _verify_ode_general_solution(problem, ans_clean)

    res = verify_univ_calc_answer(
        problem.expected_answer,
        ans_clean,
        question=problem.prompt_latex,
        checker=problem.checker,
        subject_id="u_calc",
        language="zh",
        distractor_misconceptions=problem.distractor_misconceptions,
        problem_context=problem.problem_context,
    )
    if res is not None:
        if res.passed:
            return True, None
        from ..stem_verifiers.univ_stem import _CALC_ALIASES, _CHECKER_TO_PRIMARY_CODE

        bare_checker = _CALC_ALIASES.get(problem.checker, problem.checker)
        checker_default = _CHECKER_TO_PRIMARY_CODE.get(bare_checker)
        raw_code = str((res.details or {}).get("misconception_code") or "")
        # When the verifier fell back to its generic checker default (e.g.
        # check_limit_exact -> uc_one_sided_lim_sign), prefer the generator's
        # specific primary_misconception_code so rationalize/squeeze/1^inf
        # limits are never misdiagnosed as one-sided e^{1/x} limits.
        if not raw_code or (raw_code == checker_default and problem.primary_misconception_code):
            return False, problem.primary_misconception_code
        return False, raw_code

    # Guard: never bypass +C or ln|...| checks via raw symbolic equivalence
    if problem.domain_id != "D3":
        ok, reason = check_symbolic_equivalence(ans_clean, problem.expected_answer)
        if ok is True:
            return True, None
        if reason == "constant_offset":
            return False, "uc_indef_const_c_missing"

    return False, problem.primary_misconception_code


def grade_attempt(
    *,
    level_no: int,
    seed: int,
    answer: str,
    elapsed_sec: float | None = None,
    track: str | None = None,
    workspace_id: str | None = None,
    first_input_ms: int | None = None,
    step0_passed: bool | None = None,
    store: CalcDrillStore | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    spec = get_level_spec(level_no)
    norm_track = normalize_track(track) if track is not None else spec.kaoyan_tracks[0]
    prob = generate_problem(level_no, seed)

    passed, raw_code = _verify_problem_answer(prob, answer)
    if passed:
        m_code: str | None = None
        hint_zh = hint_en = ""
        feedback_zh = "结果与参考值一致。"
        feedback_en = "Your result agrees with the reference."
    else:
        from ..step_verifier import _scrub_spoiler

        cand_code = str(raw_code or prob.primary_misconception_code)
        m_code = (
            cand_code if cand_code in MISCONCEPTION_TAXONOMY else prob.primary_misconception_code
        )
        # The taxonomy is also used to group practice topics. A numeric
        # mismatch alone cannot establish which step the learner took.
        hint_zh, hint_en = prob.hint_zh, prob.hint_en
        feedback_zh = "这次的结果还没对上。可以先检查下面这一步。"
        feedback_en = "The result doesn’t match. Start with this check."
        if prob.domain_id == "D3" and not re.search(r"(?<![A-Za-z])[Cc](?![a-zA-Z])", answer or ""):
            feedback_zh = "式子里还没看到任意常数。把它补上后，再求导检查其余部分。"
            feedback_en = "The arbitrary constant is missing. Include it, then differentiate to check the other terms."
        elif m_code == "uc_antideriv_abs_ln_miss" and re.search(r"\b(?:ln|log)\b", answer or ""):
            feedback_zh = "比较一下对数项和原被积函数的定义域，尤其是真数可能变号的地方。"
            feedback_en = "Compare the domain of the logarithm with that of the integrand, especially across sign changes."
        for target in (prob.expected_latex, prob.expected_answer):
            hint_zh = _scrub_spoiler(hint_zh, target, zh=True)
            feedback_zh = _scrub_spoiler(feedback_zh, target, zh=True)
            hint_en = _scrub_spoiler(hint_en, target, zh=False)
            feedback_en = _scrub_spoiler(feedback_en, target, zh=False)

    st = store or CalcDrillStore()
    progress = st.record_attempt(
        level_no=spec.level_no,
        domain_id=spec.domain_id,
        generator_id=spec.generator_id,
        track=norm_track,
        seed=int(seed),
        passed=passed,
        misconception_code=m_code,
        elapsed_sec=elapsed_sec,
        first_input_ms=first_input_ms,
        step0_passed=step0_passed,
        user_id=user_id,
        workspace_id=workspace_id,
    )

    return {
        "passed": passed,
        "level_no": spec.level_no,
        "seed": int(seed),
        "misconception_code": m_code,
        "zero_spoiler_hint_zh": hint_zh,
        "expected_latex": prob.expected_latex if passed else "",
        "feedback_zh": feedback_zh,
        "feedback_en": feedback_en,
        "zero_spoiler_hint_en": hint_en,
        "level_progress": progress,
        "mutates_learner_kc_state": False,
    }


def resolve_dispatch_kc_ids(levels: Sequence[str]) -> list[str]:
    """Resolve level tokens ('27', 'L027', 'D1-027', or direct atlas_kc_id) to deduplicated KC IDs."""
    by_no = _levels_by_no()
    by_code = _levels_by_code()
    known_kcs = {lv.atlas_kc_id for lv in load_curriculum()}
    resolved: list[str] = []
    seen: set[str] = set()

    for raw in levels or ():
        tok = str(raw or "").strip()
        if not tok:
            continue
        kc_id: str | None = None
        up = tok.upper()
        if up in by_code:
            kc_id = by_code[up].atlas_kc_id
        elif re.fullmatch(r"L?\d{1,3}", up):
            num = int(up.lstrip("L"))
            if num in by_no:
                kc_id = by_no[num].atlas_kc_id
        elif re.fullmatch(r"D[1-7]-\d{1,3}", up):
            num = int(up.split("-", 1)[1])
            if num in by_no:
                kc_id = by_no[num].atlas_kc_id
        elif tok in known_kcs:
            kc_id = tok
        else:
            try:
                from deeptutor.learning.atlas.loader import get_atlas_registry

                if get_atlas_registry().get_kc_or_none(tok) is not None:
                    kc_id = tok
            except Exception:
                kc_id = None

        if kc_id and kc_id not in seen:
            seen.add(kc_id)
            resolved.append(kc_id)

    return resolved
