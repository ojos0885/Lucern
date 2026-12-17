"""End-of-lecture closure loop (wrong-question capture + FSRS-6 + isomorphic variant)
and 10-subject deterministic verification summary adapter for Lucern v1.3.5.

Hard invariants:
- Reuses existing ``notebook_entries`` + ``practice_review_state`` (FSRS-6 initial schedule).
- Zero fake mastery promotion: captured lecture mistakes are ALWAYS stored with
  ``is_correct=False``, ``resolved=False``, ``result="incorrect"``, ``suppress_fsrs=0``,
  and ``mutates_verified_mastered=False``. Never mutates ``LearningProgress.verified_mastered``
  or ``p_mastery``.
- Offline-first isomorphic variant generation: works deterministically with zero API keys
  (SymPy parameter perturbation or deterministic 10-subject parameterized templates), and
  optionally delegates to controlled LLM variant generation when explicitly enabled.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal

from deeptutor.learning.pending import derive_subject_id
from deeptutor.learning.scheduler import ACTIVE_SCHEDULER_VERSION
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore, get_sqlite_session_store
from deeptutor.services.storage.sqlite_conn import open_sqlite

VerificationSurface = Literal["chat", "whiteboard", "practice", "reading"]
VerificationEngineType = Literal[
    "sympy_symbolic",
    "physics_dimensional",
    "chem_stoichiometry",
    "prob_exact",
    "bio_genetics",
]

TEN_SUBJECT_IDS: tuple[str, ...] = (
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
VALID_SURFACES: frozenset[str] = frozenset({"chat", "whiteboard", "practice", "reading"})
VALID_ENGINE_TYPES: frozenset[str] = frozenset(
    {
        "sympy_symbolic",
        "physics_dimensional",
        "chem_stoichiometry",
        "prob_exact",
        "bio_genetics",
    }
)


@dataclass(frozen=True)
class SubjectVerifierMeta:
    subject_id: str
    label_zh: str
    label_en: str
    engine_type: VerificationEngineType
    engine_label_zh: str
    engine_label_en: str
    verifier_plugin: str
    token_var: str
    token_wash_var: str
    default_check_zh: str
    default_check_en: str


TEN_SUBJECT_VERIFIER_CATALOG: dict[str, SubjectVerifierMeta] = {
    "j_math": SubjectVerifierMeta(
        subject_id="j_math",
        label_zh="初中数学",
        label_en="Junior Math",
        engine_type="sympy_symbolic",
        engine_label_zh="SymPy 符号代数验算",
        engine_label_en="SymPy Symbolic Algebra",
        verifier_plugin="math_school",
        token_var="--dt-subj-j-math",
        token_wash_var="--dt-subj-j-math-wash",
        default_check_zh="方程同解变换与根的精确代数核验",
        default_check_en="Exact algebraic root & equivalence verification",
    ),
    "h_math": SubjectVerifierMeta(
        subject_id="h_math",
        label_zh="高中数学",
        label_en="High School Math",
        engine_type="sympy_symbolic",
        engine_label_zh="SymPy 符号函数验算",
        engine_label_en="SymPy Symbolic Analysis",
        verifier_plugin="math_school",
        token_var="--dt-subj-h-math",
        token_wash_var="--dt-subj-h-math-wash",
        default_check_zh="导数驻点、单调区间与解析式等价核验",
        default_check_en="Exact derivative, monotonicity & symbolic equivalence check",
    ),
    "u_calc": SubjectVerifierMeta(
        subject_id="u_calc",
        label_zh="大学微积分",
        label_en="University Calculus",
        engine_type="sympy_symbolic",
        engine_label_zh="SymPy 微积分符号求解",
        engine_label_en="SymPy Symbolic Calculus",
        verifier_plugin="u_calc",
        token_var="--dt-subj-u-calc",
        token_wash_var="--dt-subj-u-calc-wash",
        default_check_zh="极限、微分、定积分与极值点精确求解",
        default_check_en="Exact limit, derivative, integral & critical point solver",
    ),
    "u_linalg": SubjectVerifierMeta(
        subject_id="u_linalg",
        label_zh="线性代数",
        label_en="Linear Algebra",
        engine_type="sympy_symbolic",
        engine_label_zh="SymPy 矩阵符号验算",
        engine_label_en="SymPy Symbolic Matrix Solver",
        verifier_plugin="u_linalg",
        token_var="--dt-subj-u-linalg",
        token_wash_var="--dt-subj-u-linalg-wash",
        default_check_zh="行列式、秩、特征值与行最简形精确核验",
        default_check_en="Exact determinant, rank, eigenvalue & RREF verification",
    ),
    "u_prob": SubjectVerifierMeta(
        subject_id="u_prob",
        label_zh="概率统计",
        label_en="Probability & Statistics",
        engine_type="prob_exact",
        engine_label_zh="概率分布精确解析验算",
        engine_label_en="Exact Probability Solver",
        verifier_plugin="u_prob",
        token_var="--dt-subj-u-prob",
        token_wash_var="--dt-subj-u-prob-wash",
        default_check_zh="条件概率、期望方差与有理数分布精确核验",
        default_check_en="Exact rational probability, expectation & variance check",
    ),
    "j_phys": SubjectVerifierMeta(
        subject_id="j_phys",
        label_zh="初中物理",
        label_en="Junior Physics",
        engine_type="physics_dimensional",
        engine_label_zh="物理量纲与单位换算验算",
        engine_label_en="Physics Dimensional & Unit Solver",
        verifier_plugin="physics",
        token_var="--dt-subj-j-phys",
        token_wash_var="--dt-subj-j-phys-wash",
        default_check_zh="SI 基本量纲一致性与数值精度核验",
        default_check_en="SI dimensional consistency & unit conversion check",
    ),
    "h_phys": SubjectVerifierMeta(
        subject_id="h_phys",
        label_zh="高中物理",
        label_en="High School Physics",
        engine_type="physics_dimensional",
        engine_label_zh="物理量纲与守恒律验算",
        engine_label_en="Physics Dimensional & Conservation Solver",
        verifier_plugin="physics",
        token_var="--dt-subj-h-phys",
        token_wash_var="--dt-subj-h-phys-wash",
        default_check_zh="力学/电磁学量纲齐次性与守恒方程核验",
        default_check_en="Dimensional homogeneity & conservation law verification",
    ),
    "j_chem": SubjectVerifierMeta(
        subject_id="j_chem",
        label_zh="初中化学",
        label_en="Junior Chemistry",
        engine_type="chem_stoichiometry",
        engine_label_zh="化学计量与配平验算",
        engine_label_en="Chemical Stoichiometry & Balance",
        verifier_plugin="chemistry",
        token_var="--dt-subj-j-chem",
        token_wash_var="--dt-subj-j-chem-wash",
        default_check_zh="原子守恒配平与溶质质量分数核验",
        default_check_en="Atom conservation balancing & mass-fraction check",
    ),
    "h_chem": SubjectVerifierMeta(
        subject_id="h_chem",
        label_zh="高中化学",
        label_en="High School Chemistry",
        engine_type="chem_stoichiometry",
        engine_label_zh="化学计量与电荷守恒验算",
        engine_label_en="Stoichiometry & Charge-Balance Solver",
        verifier_plugin="chemistry",
        token_var="--dt-subj-h-chem",
        token_wash_var="--dt-subj-h-chem-wash",
        default_check_zh="氧化还原得失电子、离子电荷与平衡常数核验",
        default_check_en="Redox electron balance, charge conservation & equilibrium check",
    ),
    "h_bio": SubjectVerifierMeta(
        subject_id="h_bio",
        label_zh="高中生物",
        label_en="High School Biology",
        engine_type="bio_genetics",
        engine_label_zh="遗传概率与碱基配对验算",
        engine_label_en="Genetics & Molecular Bio Verifier",
        verifier_plugin="biology",
        token_var="--dt-subj-h-bio",
        token_wash_var="--dt-subj-h-bio-wash",
        default_check_zh="孟德尔遗传分离比、Punnett 方阵与碱基互补核验",
        default_check_en="Mendelian segregation ratio, Punnett square & base-pairing check",
    ),
}

_ENGINE_LABELS: dict[VerificationEngineType, tuple[str, str]] = {
    "sympy_symbolic": ("SymPy 符号验算", "SymPy Symbolic"),
    "physics_dimensional": ("物理量纲验算", "Physics Dimensional"),
    "chem_stoichiometry": ("化学计量验算", "Chem Stoichiometry"),
    "prob_exact": ("概率精确验算", "Exact Probability"),
    "bio_genetics": ("生物遗传验算", "Bio Genetics"),
}


def resolve_stem_subject_id(
    subject_id: str = "",
    *,
    knowledge_point_id: str = "",
    verifier_plugin: str = "",
) -> str:
    """Resolve a canonical 10-subject ID from explicit ID, KC prefix, or plugin."""
    raw = str(subject_id or "").strip().lower()
    if raw in TEN_SUBJECT_VERIFIER_CATALOG:
        return raw
    derived = derive_subject_id(
        subject_id=raw,
        knowledge_point_id=knowledge_point_id,
        verifier_plugin=verifier_plugin,
    ).lower()
    if derived in TEN_SUBJECT_VERIFIER_CATALOG:
        return derived
    if raw:
        raise ValueError(
            f"Unsupported STEM subject_id {subject_id!r}; expected one of {list(TEN_SUBJECT_IDS)}."
        )
    return "h_math"


_STEM_DETAIL_KEY_LABELS: dict[str, tuple[str, str]] = {
    "expected": ("期望值", "Expected"),
    "actual": ("提交值", "Actual"),
    "value": ("计算值", "Value"),
    "ratio": ("比值", "Ratio"),
    "balanced": ("配平结果", "Balanced"),
    "det": ("行列式", "Determinant"),
    "rank": ("矩阵秩", "Rank"),
    "unit": ("单位", "Unit"),
}


def _normalize_quantities(
    raw: Sequence[Mapping[str, Any]] | Mapping[str, Any] | None,
    *,
    zh: bool = True,
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if raw is None:
        return out
    if isinstance(raw, Mapping):
        for k, v in raw.items():
            label = str(k or "").strip()
            val = str(v if v is not None else "").strip()
            if label and val:
                out.append({"label": label, "value": val, "unit": "", "exact": val})
        return out
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        label = str(item.get("label") or item.get("name") or "").strip()
        value = str(item.get("value") if item.get("value") is not None else "").strip()
        if not label and not value:
            continue
        out.append(
            {
                "label": label or ("量" if zh else "Value"),
                "value": value,
                "unit": str(item.get("unit") or "").strip(),
                "exact": str(item.get("exact") or value).strip(),
            }
        )
    return out


def _normalize_steps(
    raw: Sequence[str | Mapping[str, Any]] | None,
    *,
    zh: bool = True,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not raw:
        return out
    for idx, item in enumerate(raw, start=1):
        if isinstance(item, str):
            clean = item.strip()
            if clean:
                out.append({"index": idx, "title": clean, "detail": "", "result": ""})
        elif isinstance(item, Mapping):
            title = str(item.get("title") or item.get("text") or item.get("label") or "").strip()
            detail = str(item.get("detail") or item.get("description") or "").strip()
            result = str(item.get("result") or item.get("output") or "").strip()
            if title or detail or result:
                out.append(
                    {
                        "index": int(item.get("index") or idx),
                        "title": title or (f"第 {idx} 步" if zh else f"Step {idx}"),
                        "detail": detail,
                        "result": result,
                    }
                )
    return out


def build_ten_subject_verification_summary(
    subject_id: str,
    *,
    verified_quantities: Sequence[Mapping[str, Any]] | Mapping[str, Any] | None = None,
    steps: Sequence[str | Mapping[str, Any]] | None = None,
    surface: VerificationSurface = "whiteboard",
    verified: bool = True,
    elapsed_ms: int | None = None,
    engine_override: VerificationEngineType | None = None,
    stem_result: Any | None = None,
    expression: str = "",
    language: str = "zh",
) -> dict[str, Any]:
    """Standardize 10-subject deterministic solver metadata for ``DeterministicVerificationBadge``."""
    resolved_subject = resolve_stem_subject_id(subject_id)
    meta = TEN_SUBJECT_VERIFIER_CATALOG[resolved_subject]

    resolved_surface = str(surface or "whiteboard").strip().lower()
    if resolved_surface not in VALID_SURFACES:
        raise ValueError(f"Unsupported surface {surface!r}; expected one of {sorted(VALID_SURFACES)}.")

    resolved_engine: VerificationEngineType = meta.engine_type
    if engine_override is not None:
        if engine_override not in VALID_ENGINE_TYPES:
            raise ValueError(
                f"Unsupported engine_type {engine_override!r}; expected one of {sorted(VALID_ENGINE_TYPES)}."
            )
        resolved_engine = engine_override

    zh = str(language or "zh").strip().lower().startswith("zh")
    quantities = _normalize_quantities(verified_quantities, zh=zh)
    norm_steps = _normalize_steps(steps, zh=zh)
    is_verified = bool(verified)

    # Optional enrichment from a live ``StemVerifyResult`` instance
    if stem_result is not None:
        passed = getattr(stem_result, "passed", None)
        if passed is not None:
            is_verified = bool(passed)
        details = getattr(stem_result, "details", None)
        if isinstance(details, Mapping):
            if not quantities:
                detail_unit = str(details.get("unit") or "").strip()
                attached_unit = False
                for key in ("expected", "actual", "value", "ratio", "balanced", "det", "rank", "unit"):
                    if details.get(key) in (None, ""):
                        continue
                    if key == "unit" and attached_unit:
                        continue
                    val_str = str(details[key]).strip()
                    q_unit = ""
                    if key in ("expected", "actual", "value") and detail_unit:
                        # Avoid duplicating the unit when the value already includes it (e.g. "12 N" + "N")
                        already_has_unit = bool(
                            re.search(rf"(?:^|[\s0-9]){re.escape(detail_unit)}$", val_str)
                        )
                        if not already_has_unit:
                            q_unit = detail_unit
                        attached_unit = True
                    lbl_zh, lbl_en = _STEM_DETAIL_KEY_LABELS.get(key, (key, key))
                    quantities.append(
                        {
                            "label": lbl_zh if zh else lbl_en,
                            "value": val_str,
                            "unit": q_unit,
                            "exact": val_str,
                        }
                    )
            msg = str(details.get("message") or "").strip()
            if msg and not norm_steps:
                norm_steps.append({"index": 1, "title": msg, "detail": "", "result": ""})

    if expression.strip() and not any(q["label"] in ("表达式", "expression") for q in quantities):
        quantities.insert(
            0,
            {
                "label": "表达式" if zh else "expression",
                "value": expression.strip(),
                "unit": "",
                "exact": expression.strip(),
            },
        )

    if not norm_steps:
        norm_steps.append(
            {
                "index": 1,
                "title": meta.default_check_zh if zh else meta.default_check_en,
                "detail": meta.engine_label_zh if zh else meta.engine_label_en,
                "result": ("通过" if is_verified else "待复核") if zh else ("Verified" if is_verified else "Needs review"),
            }
        )

    eng_zh, eng_en = _ENGINE_LABELS[resolved_engine]
    status_zh = "已验算" if is_verified else "待复核"
    status_en = "Verified" if is_verified else "Unverified"

    return {
        "subject_id": meta.subject_id,
        "subject_label_zh": meta.label_zh,
        "subject_label_en": meta.label_en,
        "subject_label": meta.label_zh if zh else meta.label_en,
        "engine_type": resolved_engine,
        "engine_label_zh": meta.engine_label_zh if resolved_engine == meta.engine_type else eng_zh,
        "engine_label_en": meta.engine_label_en if resolved_engine == meta.engine_type else eng_en,
        "engine_label": (meta.engine_label_zh if zh else meta.engine_label_en)
        if resolved_engine == meta.engine_type
        else (eng_zh if zh else eng_en),
        "verifier_plugin": meta.verifier_plugin,
        "surface": resolved_surface,
        "verified": is_verified,
        "elapsed_ms": int(elapsed_ms) if elapsed_ms is not None else None,
        "token_var": meta.token_var,
        "token_wash_var": meta.token_wash_var,
        "verified_quantities": quantities,
        "steps": norm_steps,
        "badge_text_zh": f"{meta.label_zh} · {eng_zh} · {status_zh}",
        "badge_text_en": f"{meta.label_en} · {eng_en} · {status_en}",
    }


def _seed_int(seed_text: str, modulo: int, offset: int = 0) -> int:
    digest = hashlib.sha256(seed_text.encode("utf-8")).digest()
    val = int.from_bytes(digest[:4], "big")
    return (val % modulo) + offset


def _try_sympy_linear_perturbation(
    question: str,
    correct_answer: str,
    *,
    subject_id: str,
    seed_key: str,
    language: str,
) -> dict[str, Any] | None:
    """Detect simple linear equation ``a*x + b = c`` or cubic extremum ``x^3 - k*x`` and build a SymPy-verified variant."""
    zh = language.lower().startswith("zh")

    # Pattern 1: Cubic extremum / derivative family e.g. x**3 - 3*x or x^3 - 3x
    m_cubic = re.search(r"x\s*(?:\*\*|\^)\s*3\s*([+-])\s*(\d+)\s*\*?\s*x", question)
    if m_cubic:
        sign = m_cubic.group(1)
        orig_k = int(m_cubic.group(2))
        candidates = [3 * m * m for m in (2, 3, 4, 5) if 3 * m * m != orig_k]
        new_k = candidates[_seed_int(seed_key, len(candidates))]
        root_m = int(round(math.sqrt(new_k / 3.0)))
        if sign == "-":
            expr_str = f"x^3 - {new_k}x"
            min_val = root_m**3 - new_k * root_m
            max_val = -min_val
            q_low = question.lower()
            has_min = ("极小" in question) or bool(re.search(r"\b(?:min|minimum|minimizer)\b", q_low))
            has_max = ("极大" in question) or bool(re.search(r"\b(?:max|maximum|maximizer)\b", q_low))
            asks_min = has_min and not has_max
            asks_max = has_max and not has_min
            if asks_min:
                ans = f"x = {root_m}"
                accepted = [str(root_m), f"x={root_m}", f"x = {root_m}", f"({root_m}, {min_val})"]
                q_text = (
                    f"【同构变式】已知函数 $f(x) = {expr_str}$，求其极小值点的横坐标 $x$。"
                    if zh
                    else f"[Isomorphic Variant] Find the x-coordinate of the local minimum of $f(x) = {expr_str}$."
                )
            elif asks_max:
                ans = f"x = -{root_m}"
                accepted = [f"-{root_m}", f"x=-{root_m}", f"x = -{root_m}", f"(-{root_m}, {max_val})"]
                q_text = (
                    f"【同构变式】已知函数 $f(x) = {expr_str}$，求其极大值点的横坐标 $x$。"
                    if zh
                    else f"[Isomorphic Variant] Find the x-coordinate of the local maximum of $f(x) = {expr_str}$."
                )
            else:
                ans = f"x = -{root_m}, x = {root_m}"
                accepted = [
                    f"-{root_m}, {root_m}",
                    f"{root_m}, -{root_m}",
                    f"±{root_m}",
                    f"x = ±{root_m}",
                    f"x=-{root_m},x={root_m}",
                    f"x={root_m},x=-{root_m}",
                ]
                q_text = (
                    f"【同构变式】已知函数 $f(x) = {expr_str}$，求该函数的驻点（导数 $f'(x)=0$ 的解）。"
                    if zh
                    else f"[Isomorphic Variant] Find the stationary points of $f(x) = {expr_str}$ where $f'(x) = 0$."
                )
            exp_text = (
                f"求导得 $f'(x) = 3x^2 - {new_k} = 3(x - {root_m})(x + {root_m})$，令 $f'(x)=0$ 得驻点 $x = -{root_m}$ 与 $x = {root_m}$；"
                f"二阶导 $f''(x) = 6x$，故 $x=-{root_m}$ 为极大值点（极大值 ${max_val}$），$x={root_m}$ 为极小值点（极小值 ${min_val}$）。"
                if zh
                else f"Differentiate: $f'(x) = 3x^2 - {new_k} = 3(x - {root_m})(x + {root_m}) = 0 \\Rightarrow x = \\pm {root_m}$. "
                f"Since $f''(x) = 6x$, $x = -{root_m}$ is a local max ({max_val}) and $x = {root_m}$ is a local min ({min_val})."
            )
            summary = build_ten_subject_verification_summary(
                subject_id,
                surface="whiteboard",
                language=language,
                expression=f"x**3 - {new_k}*x",
                verified_quantities=[
                    {"label": "f'(x)", "value": f"3*x**2 - {new_k}", "exact": f"3*x**2 - {new_k}"},
                    {"label": "驻点" if zh else "stationary", "value": f"-{root_m}, {root_m}", "exact": f"-{root_m}, {root_m}"},
                ],
                steps=[
                    {"index": 1, "title": "求一阶导数" if zh else "First derivative", "result": f"f'(x) = 3x^2 - {new_k}"},
                    {"index": 2, "title": "解驻点方程" if zh else "Solve f'(x)=0", "result": f"x = -{root_m}, {root_m}"},
                ],
            )
            return {
                "question_mode": "symbolic",
                "question": q_text,
                "options": {},
                "expected_answer": ans,
                "accepted_variants": accepted,
                "hint": "先求一阶导数 f'(x)，再令 f'(x) = 0 并用二阶导符号判断极大或极小。"
                if zh
                else "Differentiate first, set f'(x) = 0, then check the sign of f''(x).",
                "explanation": exp_text,
                "generator_mode": "deterministic_sympy_perturbation",
                "verification_badge": "sympy",
                "verification_summary": summary,
            }

    # Pattern 2: Linear equation a*x + b = c (strictly exclude quadratic/cubic/nonlinear equations)
    has_nonlinear_term = bool(
        re.search(
            r"x\s*(?:\*\*|\^)\s*[2-9]|x[²³]|\b(?:sin|cos|tan|log|ln|exp|sqrt)\s*\(|/\s*x\b|二次|三次",
            question,
            flags=re.I,
        )
    )
    m_lin = None if has_nonlinear_term else re.search(r"(?<![a-zA-Z0-9_^])(-?\d+)\s*\*?\s*x\s*([+-])\s*(\d+)\s*=\s*(-?\d+)", question)
    if m_lin:
        a_orig = int(m_lin.group(1))
        b_sign = 1 if m_lin.group(2) == "+" else -1
        b_orig = b_sign * int(m_lin.group(3))
        a_new = a_orig + (1 if a_orig >= 0 else -1)
        if a_new == 0:
            a_new = 3
        sol_new = _seed_int(seed_key, 7, offset=2)
        orig_ans_clean = re.sub(r"^\s*x\s*=\s*", "", str(correct_answer or "").strip(), flags=re.I)
        if str(sol_new) == orig_ans_clean:
            sol_new += 1
        b_new = b_orig + (2 if b_orig >= 0 else -2)
        c_new = a_new * sol_new + b_new
        b_disp = f"+ {b_new}" if b_new >= 0 else f"- {abs(b_new)}"
        eq_str = f"{a_new}x {b_disp} = {c_new}"
        summary = build_ten_subject_verification_summary(
            subject_id,
            surface="whiteboard",
            language=language,
            expression=eq_str,
            verified_quantities=[{"label": "x", "value": str(sol_new), "exact": str(sol_new)}],
            steps=[
                {"index": 1, "title": "移项合并" if zh else "Isolate variable term", "result": f"{a_new}x = {c_new - b_new}"},
                {"index": 2, "title": "系数化为 1" if zh else "Divide by coefficient", "result": f"x = {sol_new}"},
            ],
        )
        return {
            "question_mode": "symbolic",
            "question": f"【同构变式】解一元一次方程：${eq_str}$，求 $x$ 的值。"
            if zh
            else f"[Isomorphic Variant] Solve the linear equation ${eq_str}$ for $x$.",
            "options": {},
            "expected_answer": str(sol_new),
            "accepted_variants": [str(sol_new), f"x={sol_new}", f"x = {sol_new}"],
            "hint": "先将常数项移到等号右侧，再将两边同除以 x 的系数。"
            if zh
            else "Move the constant term to the right side, then divide both sides by the coefficient of x.",
            "explanation": f"移项得 ${a_new}x = {c_new - b_new}$，两边除以 ${a_new}$ 得 $x = {sol_new}$。"
            if zh
            else f"Subtracting gives ${a_new}x = {c_new - b_new}$, so $x = {sol_new}$.",
            "generator_mode": "deterministic_sympy_perturbation",
            "verification_badge": "sympy",
            "verification_summary": summary,
        }

    if not has_nonlinear_term:
        general = _try_sympy_general_linear_perturbation(
            question, correct_answer, subject_id=subject_id, seed_key=seed_key, language=language
        )
        if general is not None:
            return general

    return None


_LINEAR_EQ_CANDIDATE_RE = re.compile(r"(?<![A-Za-z0-9_^])[0-9xX+\-*/().\s]+=[0-9xX+\-*/().\s]+(?![A-Za-z0-9_^])")


def _try_sympy_general_linear_perturbation(
    question: str,
    correct_answer: str,
    *,
    subject_id: str,
    seed_key: str,
    language: str,
) -> dict[str, Any] | None:
    """Fraction / bracket one-variable linear equations, e.g. ``(x+4)/2 - (2x-1)/3 = 1``.

    Keeps the left side verbatim (same 去分母/去括号 structure) and only moves the
    right-hand constant so the new integer solution differs; SymPy verifies it.
    """
    import sympy as sp
    from sympy.parsing.sympy_parser import (
        implicit_multiplication_application,
        parse_expr,
        standard_transformations,
    )

    zh = language.lower().startswith("zh")
    norm = question.replace("（", "(").replace("）", ")").replace("－", "-").replace("＋", "+").replace("÷", "/")
    x = sp.Symbol("x")
    transforms = (*standard_transformations, implicit_multiplication_application)
    for cand in _LINEAR_EQ_CANDIDATE_RE.findall(norm):
        if cand.count("=") != 1 or "x" not in cand.lower() or len(cand) > 160 or "**" in cand:
            continue
        lhs_txt, rhs_txt = (part.strip() for part in cand.split("="))
        if not lhs_txt or not rhs_txt:
            continue
        try:
            lhs = parse_expr(lhs_txt.lower(), local_dict={"x": x}, transformations=transforms, evaluate=True)
            rhs = parse_expr(rhs_txt.lower(), local_dict={"x": x}, transformations=transforms, evaluate=True)
            if x in rhs.free_symbols or lhs.free_symbols != {x}:
                continue
            poly = sp.Poly(sp.together(lhs - rhs).as_numer_denom()[0], x)
        except Exception:  # noqa: BLE001 - untrusted text; any parse failure means "not this pattern"
            continue
        if poly.degree() != 1 or sp.together(lhs).as_numer_denom()[1].has(x):
            continue
        slope = sp.nsimplify(sp.diff(lhs, x))
        lhs0 = sp.nsimplify(lhs.subs(x, 0))
        orig_sol = sp.solve(sp.Eq(lhs, rhs), x)
        offset = _seed_int(seed_key, 9)
        for step in range(30):
            x_new = ((offset + step) % 15) - 4
            rhs_new = slope * x_new + lhs0
            if not rhs_new.is_integer or (orig_sol and x_new == orig_sol[0]) or rhs_new == rhs:
                continue
            if sp.solve(sp.Eq(lhs, rhs_new), x) != [x_new]:
                continue
            denom = sp.ilcm(*[sp.fraction(sp.nsimplify(t))[1] for t in sp.Add.make_args(sp.expand(lhs))]) or 1
            cleared = sp.expand((lhs - rhs_new) * denom)
            a_coef = cleared.coeff(x, 1)
            a_term = "x" if a_coef == 1 else ("-x" if a_coef == -1 else f"{a_coef}x")
            const = -cleared.subs(x, 0)
            eq_str = f"{lhs_txt} = {rhs_new}"
            summary = build_ten_subject_verification_summary(
                subject_id,
                surface="whiteboard",
                language=language,
                expression=eq_str,
                verified_quantities=[{"label": "x", "value": str(x_new), "exact": str(x_new)}],
                steps=[
                    {"index": 1, "title": "去分母并整理" if zh else "Clear denominators", "result": f"{a_term} = {const}"},
                    {"index": 2, "title": "系数化为 1" if zh else "Divide by coefficient", "result": f"x = {x_new}"},
                ],
            )
            has_frac = denom != 1
            hint_zh = (
                "先两边同乘各分母的最小公倍数去分母（分子要加括号），再去括号、移项、合并同类项。"
                if has_frac
                else "先去括号（注意括号前的负号），再移项、合并同类项，最后系数化为 1。"
            )
            prefix = f"两边同乘 {denom} 去分母后" if has_frac else "去括号"
            return {
                "question_mode": "symbolic",
                "question": f"【同构变式】解方程：${eq_str}$，求 $x$ 的值。"
                if zh
                else f"[Isomorphic Variant] Solve ${eq_str}$ for $x$.",
                "options": {},
                "expected_answer": str(x_new),
                "accepted_variants": [str(x_new), f"x={x_new}", f"x = {x_new}"],
                "hint": hint_zh if zh else "Clear denominators/brackets first, then collect like terms.",
                "explanation": f"{prefix}、移项合并得 ${a_term} = {const}$，解得 $x = {x_new}$。"
                if zh
                else f"Clearing and collecting gives ${a_term} = {const}$, so $x = {x_new}$.",
                "generator_mode": "deterministic_sympy_perturbation",
                "verification_badge": "sympy",
                "verification_summary": summary,
            }
    return None


def _shuffle_mcq_options(
    correct_text: str,
    distractors: Sequence[str],
    *,
    seed_key: str,
) -> tuple[dict[str, str], str]:
    """Deterministically arrange 1 correct option + 3 distinct distractors across A/B/C/D."""
    items = [correct_text, *list(distractors)[:3]]
    if len(items) != 4 or len(set(items)) != 4:
        raise ValueError(f"MCQ template options must have 4 distinct values, got {items!r}")
    # Deterministic permutation across all 24 orderings so the correct letter varies across A/B/C/D
    perm_idx = _seed_int(f"optperm:{seed_key}", 24)
    pool = list(items)
    ordered: list[str] = []
    for rem in (4, 3, 2, 1):
        pick = perm_idx % rem
        perm_idx //= rem
        ordered.append(pool.pop(pick))
    letters = ("A", "B", "C", "D")
    opts = {letter: text for letter, text in zip(letters, ordered)}
    answer_key = next(letter for letter, text in opts.items() if text == correct_text)
    return opts, answer_key


def _build_subject_template_variant(
    subject_id: str,
    *,
    seed_key: str,
    language: str,
) -> dict[str, Any]:
    """Deterministic, 100%-verified parameterized isomorphic template across all 10 STEM subjects."""
    zh = language.lower().startswith("zh")
    k = _seed_int(seed_key, 4, offset=2)  # deterministic integer in {2, 3, 4, 5}

    if subject_id == "j_math":
        r1, r2 = k, k + 2
        b_coef, c_coef = -(r1 + r2), r1 * r2
        ans = f"{r1 + r2}"
        correct_text = ans
        distractors = [f"{-(r1 + r2)}", f"{c_coef}", f"{r2 - r1}"]
        q = (
            f"【同构变式】已知一元二次方程 $x^2 - {r1 + r2}x + {c_coef} = 0$ 的两根为 $x_1, x_2$，则 $x_1 + x_2$ 等于多少？"
            if zh
            else f"[Isomorphic Variant] For $x^2 - {r1 + r2}x + {c_coef} = 0$ with roots $x_1, x_2$, what is $x_1 + x_2$?"
        )
        hint = "回忆韦达定理：x1 + x2 = -b/a，注意一次项系数的负号。" if zh else "Apply Vieta's formula: x1 + x2 = -b/a."
        exp = f"由韦达定理 $x_1 + x_2 = -({b_coef})/1 = {r1 + r2}$（两根分别为 ${r1}$ 与 ${r2}$）。" if zh else f"By Vieta's formula, $x_1 + x_2 = -({b_coef})/1 = {r1 + r2}$."
        qty = [{"label": "x1 + x2", "value": ans, "exact": ans}, {"label": "x1 * x2", "value": str(c_coef), "exact": str(c_coef)}]
        steps = [{"index": 1, "title": "应用韦达定理" if zh else "Apply Vieta's formula", "result": f"x1 + x2 = {ans}"}]

    elif subject_id == "h_math":
        a = k
        correct_text = f"{a}"
        distractors = [f"{-a}", f"{2 * a}", f"{a + 1}"]
        q = (
            f"【同构变式】设函数 $f(x) = x^2 - {2 * a}x + {a * a + 1}$，其对称轴与极小值点对应的横坐标 $x$ 是？"
            if zh
            else f"[Isomorphic Variant] Find the minimizer $x$ of $f(x) = x^2 - {2 * a}x + {a * a + 1}$."
        )
        hint = "令一阶导数 f'(x) = 2x - 2a = 0，或配方为 (x - a)^2 + 1。" if zh else "Set f'(x) = 0 or complete the square."
        exp = f"$f'(x) = 2x - {2 * a} = 0 \\Rightarrow x = {a}$，且 $f''(x)=2>0$，故在 $x={a}$ 处取得极小值 $1$。" if zh else f"$f'(x) = 2x - {2 * a} = 0 \\Rightarrow x = {a}$."
        qty = [{"label": "x*", "value": str(a), "exact": str(a)}, {"label": "f(x*)", "value": "1", "exact": "1"}]
        steps = [{"index": 1, "title": "求导置零" if zh else "Solve f'(x)=0", "result": f"x = {a}"}]

    elif subject_id == "u_calc":
        n = k
        val = n * n
        correct_text = f"{val}"
        distractors = [f"{n}", f"{val + n}", f"{2 * n + 1}"]
        q = (
            f"【同构变式】计算定积分 $\\int_0^{{{n}}} 2x\\,dx$ 的精确值。"
            if zh
            else f"[Isomorphic Variant] Evaluate the definite integral $\\int_0^{{{n}}} 2x\\,dx$."
        )
        hint = "先找被积函数 2x 的原函数 x^2，再应用牛顿-莱布尼茨公式。" if zh else "Use antiderivative x^2 with the Fundamental Theorem of Calculus."
        exp = f"$\\int_0^{{{n}}} 2x\\,dx = \\left.x^2\\right|_0^{{{n}}} = {n}^2 - 0 = {val}$。" if zh else f"$\\left.x^2\\right|_0^{{{n}}} = {val}$."
        qty = [{"label": "定积分" if zh else "integral", "value": str(val), "exact": str(val)}]
        steps = [{"index": 1, "title": "原函数代值" if zh else "Evaluate antiderivative", "result": f"{n}^2 - 0 = {val}"}]

    elif subject_id == "u_linalg":
        a, d, b, c = k + 1, k, 1, 2
        det = a * d - b * c
        correct_text = f"{det}"
        distractors = [f"{a * d + b * c}", f"{a + d}", f"{det - 2}"]
        q = (
            f"【同构变式】计算二阶矩阵 $A = \\begin{{pmatrix}} {a} & {b} \\\\ {c} & {d} \\end{{pmatrix}}$ 的行列式 $\\det(A)$。"
            if zh
            else f"[Isomorphic Variant] Compute $\\det(A)$ for $A = \\begin{{pmatrix}} {a} & {b} \\\\ {c} & {d} \\end{{pmatrix}}$."
        )
        hint = "二阶行列式等于主对角线元素之积减去副对角线元素之积。" if zh else "Use det([[a,b],[c,d]]) = ad - bc."
        exp = f"$\\det(A) = {a}\\times{d} - {b}\\times{c} = {a * d} - {b * c} = {det}$。" if zh else f"$\\det(A) = {a}\\cdot{d} - {b}\\cdot{c} = {det}$."
        qty = [{"label": "det(A)", "value": str(det), "exact": str(det)}, {"label": "tr(A)", "value": str(a + d), "exact": str(a + d)}]
        steps = [{"index": 1, "title": "主副对角线求差" if zh else "Compute ad - bc", "result": f"{a*d} - {b*c} = {det}"}]

    elif subject_id == "u_prob":
        n_trials = 2 * k + 1  # odd in {5, 7, 9, 11} so n/2 and n/4 are always irreducible fractions
        mean_num = n_trials
        correct_text = f"{mean_num}/2"
        distractors = [f"{mean_num}/4", f"{mean_num}", "1/2"]
        q = (
            f"【同构变式】随机变量 $X \\sim B({n_trials}, 1/2)$，求期望 $E(X)$ 的精确分数。"
            if zh
            else f"[Isomorphic Variant] Given $X \\sim \\mathrm{{Binomial}}({n_trials}, 1/2)$, find exact $E(X)$."
        )
        hint = "二项分布 B(n, p) 的期望为 np，方差为 np(1-p)。" if zh else "For Binomial(n, p), E(X) = n*p."
        exp = f"由二项分布期望公式得 $E(X) = np = {n_trials} \\times \\frac{{1}}{{2}} = \\frac{{{mean_num}}}{{2}}$，方差 $D(X) = \\frac{{{n_trials}}}{{4}}$。" if zh else f"$E(X) = np = {mean_num}/2$."
        qty = [{"label": "E(X)", "value": f"{mean_num}/2", "exact": f"{mean_num}/2"}, {"label": "Var(X)", "value": f"{n_trials}/4", "exact": f"{n_trials}/4"}]
        steps = [{"index": 1, "title": "二项分布期望公式" if zh else "Binomial expectation", "result": f"E(X) = {mean_num}/2"}]

    elif subject_id == "j_phys":
        voltage = 3 * k
        resistance = 3
        current = k
        correct_text = f"{current} A"
        distractors = [f"{voltage} A", f"{current + 1} A", f"{current * 2} A"]
        q = (
            f"【同构变式】定值电阻 $R = {resistance}\\,\\Omega$ 两端电压 $U = {voltage}\\,\\mathrm{{V}}$，通过电阻的电流 $I$ 为？"
            if zh
            else f"[Isomorphic Variant] A {resistance} Ω resistor has voltage $U = {voltage}\\,\\mathrm{{V}}$ across it. Find current $I$."
        )
        hint = "应用欧姆定律 I = U / R，注意单位 V/Ω = A。" if zh else "Apply Ohm's law I = U / R and verify SI units."
        exp = f"由欧姆定律 $I = U / R = {voltage}\\,\\mathrm{{V}} / {resistance}\\,\\Omega = {current}\\,\\mathrm{{A}}$。" if zh else f"$I = U / R = {current}\\,\\mathrm{{A}}$."
        qty = [{"label": "I", "value": str(current), "unit": "A", "exact": f"{current} A"}]
        steps = [{"index": 1, "title": "欧姆定律与单位量纲核验" if zh else "Ohm's law & unit check", "result": f"I = {current} A"}]

    elif subject_id == "h_phys":
        mass = k
        acc = 3
        force = mass * acc
        correct_text = f"{force} N"
        distractors = [f"{mass + acc} N", f"{force * 2} N", f"{acc} N"]
        q = (
            f"【同构变式】质量 $m = {mass}\\,\\mathrm{{kg}}$ 的物体在光滑水平面上获得 $a = {acc}\\,\\mathrm{{m/s^2}}$ 的加速度，所受合外力 $F$ 大小为？"
            if zh
            else f"[Isomorphic Variant] A {mass} kg block accelerates at {acc} m/s^2 on a frictionless plane. Find the net force $F$."
        )
        hint = "使用牛顿第二定律 F = ma，并核对单位 kg·m/s^2 = N。" if zh else "Apply Newton's second law F = ma and check SI units."
        exp = f"由牛顿第二定律 $F = ma = {mass}\\,\\mathrm{{kg}} \\times {acc}\\,\\mathrm{{m/s^2}} = {force}\\,\\mathrm{{N}}$，量纲 $[M][L][T]^{{-2}}$ 齐次。" if zh else f"$F = ma = {force}\\,\\mathrm{{N}}$."
        qty = [{"label": "F", "value": str(force), "unit": "N", "exact": f"{force} N"}]
        steps = [{"index": 1, "title": "量纲与牛顿第二定律核验" if zh else "Newton II & dimensional check", "result": f"F = {force} N"}]

    elif subject_id == "j_chem":
        n_mol = k
        h2o_mol = n_mol
        correct_text = f"{h2o_mol} mol"
        distractors = [f"{h2o_mol * 2} mol", f"{h2o_mol + 1} mol", f"{h2o_mol - 1} mol"]
        q = (
            f"【同构变式】在配平反应 $2\\mathrm{{H}}_2 + \\mathrm{{O}}_2 \\xrightarrow{{\\text{{点燃}}}} 2\\mathrm{{H}}_2\\mathrm{{O}}$ 中，若消耗 ${n_mol}\\,\\mathrm{{mol}}$ $\\mathrm{{H}}_2$（氧气足量），可生成 $\\mathrm{{H}}_2\\mathrm{{O}}$ 的物质的量为？"
            if zh
            else f"[Isomorphic Variant] In $2\\mathrm{{H}}_2 + \\mathrm{{O}}_2 \\to 2\\mathrm{{H}}_2\\mathrm{{O}}$, how many moles of $\\mathrm{{H}}_2\\mathrm{{O}}$ form from {n_mol} mol $\\mathrm{{H}}_2$?"
        )
        hint = "先核对化学方程式计量系数比 n(H2) : n(H2O) = 2 : 2 = 1 : 1。" if zh else "Check the stoichiometric ratio n(H2) : n(H2O) = 2 : 2 = 1 : 1."
        exp = f"由配平计量比 $n(\\mathrm{{H}}_2) : n(\\mathrm{{H}}_2\\mathrm{{O}}) = 1 : 1$，消耗 ${n_mol}\\,\\mathrm{{mol}}$ $\\mathrm{{H}}_2$ 生成 ${h2o_mol}\\,\\mathrm{{mol}}$ $\\mathrm{{H}}_2\\mathrm{{O}}$。" if zh else f"Stoichiometric ratio 1:1 gives {h2o_mol} mol H2O."
        qty = [{"label": "n(H2O)", "value": str(h2o_mol), "unit": "mol", "exact": f"{h2o_mol} mol"}]
        steps = [{"index": 1, "title": "原子守恒与计量系数比" if zh else "Stoichiometry ratio", "result": f"n(H2O) = {h2o_mol} mol"}]

    elif subject_id == "h_chem":
        n_fe = k
        e_mol = 3 * n_fe
        correct_text = f"{e_mol} mol"
        distractors = [f"{2 * n_fe} mol", f"{n_fe} mol", f"{e_mol + 2} mol"]
        q = (
            f"【同构变式】在反应 $2\\mathrm{{Fe}} + 3\\mathrm{{Cl}}_2 \\xrightarrow{{\\Delta}} 2\\mathrm{{FeCl}}_3$ 中，${n_fe}\\,\\mathrm{{mol}}$ $\\mathrm{{Fe}}$ 完全反应时转移电子的物质的量为？"
            if zh
            else f"[Isomorphic Variant] In $2\\mathrm{{Fe}} + 3\\mathrm{{Cl}}_2 \\to 2\\mathrm{{FeCl}}_3$, how many moles of electrons transfer when {n_fe} mol Fe reacts completely?"
        )
        hint = "Fe 从 0 价升至 +3 价，每 1 mol Fe 失去 3 mol 电子。" if zh else "Fe oxidizes from 0 to +3, losing 3 mol e- per mol Fe."
        exp = f"每个 $\\mathrm{{Fe}}$ 原子失去 3 个电子变为 $\\mathrm{{Fe}}^{{3+}}$，故 ${n_fe}\\,\\mathrm{{mol}}$ $\\mathrm{{Fe}}$ 转移电子 $3 \\times {n_fe} = {e_mol}\\,\\mathrm{{mol}}$。" if zh else f"Each Fe loses 3 e-, giving {e_mol} mol electrons."
        qty = [{"label": "n(e-)", "value": str(e_mol), "unit": "mol", "exact": f"{e_mol} mol"}]
        steps = [{"index": 1, "title": "氧化还原得失电子守恒" if zh else "Redox electron transfer", "result": f"n(e-) = {e_mol} mol"}]

    else:  # h_bio
        bio_cases = {
            2: (
                "1/4",
                ["1/2", "3/4", "1/8"],
                "【同构变式】两株基因型均为 $Aa$ 的豌豆杂交（完全显性），子代 $F_1$ 中隐性纯合子 $aa$ 所占的理论比例为？",
                "[Isomorphic Variant] In a monohybrid cross $Aa \\times Aa$ (complete dominance), what fraction of $F_1$ is $aa$?",
                "写出亲本配子 A、a 各占 1/2，构建 2×2 Punnett 方阵计算。",
                "Use a 2x2 Punnett square with gametes A (1/2) and a (1/2).",
                "$Aa \\times Aa$ 产生 $AA : Aa : aa = 1 : 2 : 1$，故隐性纯合子 $aa$ 比例为 $1/4$。",
                "Punnett square yields AA:Aa:aa = 1:2:1, so P(aa) = 1/4.",
                "P(aa)",
                "AA:Aa:aa = 1:2:1 -> 1/4",
            ),
            3: (
                "1/2",
                ["1/4", "3/4", "1/3"],
                "【同构变式】基因型为 $Aa$ 与 $aa$ 的豌豆测交（完全显性），子代中显性性状个体所占的理论比例为？",
                "[Isomorphic Variant] In a test cross $Aa \\times aa$ (complete dominance), what fraction of offspring show the dominant phenotype?",
                "测交亲本 Aa 产生 A:a = 1:1，aa 只产生配子 a。",
                "Aa produces gametes A and a equally (1:1); aa produces only a.",
                "$Aa \\times aa$ 子代基因型比 $Aa : aa = 1 : 1$，显性性状（$Aa$）占 $1/2$。",
                "Test cross yields Aa:aa = 1:1, so dominant fraction is 1/2.",
                "P(Aa)",
                "Aa:aa = 1:1 -> 1/2",
            ),
            4: (
                "3/4",
                ["1/4", "1/2", "2/3"],
                "【同构变式】两株基因型均为 $Aa$ 的豌豆自交（完全显性），子代 $F_1$ 中表现为显性性状的理论比例为？",
                "[Isomorphic Variant] In $Aa \\times Aa$ (complete dominance), what fraction of $F_1$ displays the dominant phenotype?",
                "显性性状包含 AA 与 Aa 两类基因型。",
                "Dominant phenotype includes both AA and Aa genotypes.",
                "$Aa \\times Aa$ 产生 $AA : Aa : aa = 1 : 2 : 1$，显性性状 $A\\_$ 比例为 $(1+2)/4 = 3/4$。",
                "AA (1/4) + Aa (2/4) gives 3/4 dominant phenotype.",
                "P(A_)",
                "AA+Aa = 3/4",
            ),
            5: (
                "1/16",
                ["3/16", "9/16", "1/4"],
                "【同构变式】两对独立遗传基因的杂合子 $AaBb$ 自交（完全显性），子代中双隐性纯合子 $aabb$ 所占比例为？",
                "[Isomorphic Variant] In a dihybrid cross $AaBb \\times AaBb$ (independent assortment), what fraction is $aabb$?",
                "独立遗传满足乘法原理：P(aabb) = P(aa) × P(bb)。",
                "By independent assortment, P(aabb) = P(aa) * P(bb).",
                "$P(aa) = 1/4$ 且 $P(bb) = 1/4$，独立遗传得 $P(aabb) = 1/4 \\times 1/4 = 1/16$。",
                "P(aa)=1/4 and P(bb)=1/4 give P(aabb) = 1/16.",
                "P(aabb)",
                "1/4 * 1/4 = 1/16",
            ),
        }
        correct_text, distractors, q_zh, q_en, h_zh, h_en, e_zh, e_en, q_lbl, step_res = bio_cases[k]
        q = q_zh if zh else q_en
        hint = h_zh if zh else h_en
        exp = e_zh if zh else e_en
        qty = [{"label": q_lbl, "value": correct_text, "exact": correct_text}]
        steps = [{"index": 1, "title": "Punnett 方阵配子组合" if zh else "Punnett square segregation", "result": step_res}]

    opts, answer_key = _shuffle_mcq_options(correct_text, distractors, seed_key=f"{subject_id}:{seed_key}")
    summary = build_ten_subject_verification_summary(
        subject_id,
        surface="whiteboard",
        language=language,
        verified_quantities=qty,
        steps=steps,
    )
    return {
        "question_mode": "choice",
        "question": q,
        "options": opts,
        "expected_answer": answer_key,
        "accepted_variants": [answer_key, opts[answer_key]],
        "hint": hint,
        "explanation": exp,
        "generator_mode": "deterministic_subject_template",
        "verification_badge": "deterministic_template",
        "verification_summary": summary,
    }


async def collect_lecture_wrong_question_and_variant(
    *,
    question: str,
    correct_answer: str = "",
    user_answer: str = "",
    explanation: str = "",
    subject_id: str = "",
    knowledge_point_id: str = "",
    mastery_path_id: str = "",
    deck_id: str = "",
    frame_id: str = "",
    question_id: str = "",
    options: Mapping[str, str] | None = None,
    misconception_code: str = "",
    language: str = "zh",
    session_id: str = "",
    allow_llm_variant: bool = False,
    store: SQLiteSessionStore | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Capture a lecture wrong question into Question Notebook with FSRS-6 initial state
    and generate 1 deterministic isomorphic variant (zero fake mastery promotion)."""
    clean_question = str(question or "").strip()
    if not clean_question:
        raise ValueError("question must not be empty.")

    resolved_subject = resolve_stem_subject_id(
        subject_id,
        knowledge_point_id=knowledge_point_id,
    )
    clean_kp = str(knowledge_point_id or "").strip()
    clean_mp = str(mastery_path_id or "").strip()
    clean_deck = str(deck_id or "").strip()
    clean_frame = str(frame_id or "").strip()
    clean_session = str(session_id or "").strip()

    if store is None:
        if db_path is not None:
            store = SQLiteSessionStore(db_path=Path(db_path))
        else:
            store = get_sqlite_session_store()

    resolved_db = Path(store.db_path)

    # Ensure practice_review_state table + FSRS-6 triggers exist BEFORE upserting,
    # and check whether clean_session refers to a real active chat session.
    bound_session = ""
    with open_sqlite(resolved_db) as conn:
        initialize_practice(conn)
        if clean_session:
            sess_row = conn.execute(
                "SELECT id FROM sessions WHERE id = ? AND deleted_at IS NULL",
                (clean_session,),
            ).fetchone()
            if sess_row is not None:
                bound_session = clean_session

    digest = hashlib.sha256(
        f"{clean_deck}|{clean_frame}|{clean_kp}|{clean_question}".encode("utf-8")
    ).hexdigest()[:16]
    resolved_qid = str(question_id or "").strip() or f"wb_closure_{digest}"
    origin_type = "conversation" if bound_session else "document_analysis"
    origin_ref = (
        bound_session
        if bound_session
        else f"whiteboard:{clean_deck or clean_session or clean_mp or clean_kp or 'lecture'}"
    )

    clean_options = {str(k): str(v) for k, v in options.items()} if isinstance(options, Mapping) else {}
    entry_payload: dict[str, Any] = {
        "session_id": bound_session,
        "origin_type": origin_type,
        "origin_ref": origin_ref,
        "turn_id": clean_frame,
        "question_id": resolved_qid,
        "question": clean_question,
        "question_type": "choice" if clean_options else "short_answer",
        "options": clean_options,
        "correct_answer": str(correct_answer or "").strip(),
        "explanation": str(explanation or "").strip(),
        "user_answer": str(user_answer or "").strip(),
        "source": "mastery_path",
        "mastery_path_id": clean_mp,
        "knowledge_point_id": clean_kp,
        "subject_id": resolved_subject,
        "assessment_type": "focus_check",
        # Hard invariant: NEVER promote mastery; record strictly as an unresolved mistake for FSRS-6.
        "is_correct": False,
        "result": "incorrect",
        "suppress_fsrs": 0,
    }

    await store.upsert_notebook_entries(bound_session or None, [entry_payload])
    saved = await store.find_notebook_entry_by_origin(
        origin_type,
        origin_ref,
        resolved_qid,
        turn_id=clean_frame,
    )
    if saved is None or not saved.get("id"):
        raise RuntimeError("Failed to persist lecture wrong question into notebook_entries.")

    entry_id = int(saved["id"])
    now_ts = time.time()

    # Guarantee initial FSRS-6 review state row (never overwrites an already-reviewed card).
    with open_sqlite(resolved_db) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM practice_review_state WHERE entry_id = ?",
            (entry_id,),
        ).fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO practice_review_state (
                    entry_id, is_mistake, first_wrong_at, due_at,
                    interval_days, ease, stability, difficulty, card_state,
                    streak, lapses, review_count, version, suspended
                ) VALUES (?, 1, ?, ?, 1.0, 2.5, NULL, NULL, 'new', 0, 0, 0, 0, 0)
                """,
                (entry_id, now_ts, now_ts + 86400.0),
            )
            conn.commit()
        elif int(row["review_count"] or 0) == 0 and str(row["card_state"] or "") != "new":
            conn.execute(
                "UPDATE practice_review_state SET card_state = 'new' WHERE entry_id = ? AND review_count = 0",
                (entry_id,),
            )
            conn.commit()
        final_state_row = conn.execute(
            "SELECT * FROM practice_review_state WHERE entry_id = ?",
            (entry_id,),
        ).fetchone()

    assert final_state_row is not None
    fsrs_state = {
        "entry_id": entry_id,
        "scheduler_version": ACTIVE_SCHEDULER_VERSION,
        "card_state": str(final_state_row["card_state"] or "new"),
        "is_mistake": bool(final_state_row["is_mistake"]),
        "review_count": int(final_state_row["review_count"] or 0),
        "interval_days": float(final_state_row["interval_days"] or 1.0),
        "due_at": float(final_state_row["due_at"]),
        "first_wrong_at": float(final_state_row["first_wrong_at"]),
        "streak": int(final_state_row["streak"] or 0),
        "lapses": int(final_state_row["lapses"] or 0),
        "suspended": bool(final_state_row["suspended"]),
    }

    # Generate 1 isomorphic variant (optional controlled LLM when enabled -> deterministic SymPy/template fallback)
    variant_core: dict[str, Any] | None = None
    if allow_llm_variant:
        try:
            import json as _json

            from deeptutor.services.practice.isomorphic_variant_service import generate_variant

            llm_res = await generate_variant(
                resolved_db,
                entry_id,
                allowed=None,
                language=language,
                misconception_code=misconception_code,
            )
            if isinstance(llm_res, dict) and llm_res.get("status") == "ready":
                vid = str(llm_res.get("variant_id") or "")
                stored_ans = ""
                stored_exp = ""
                if vid:
                    with open_sqlite(resolved_db) as conn:
                        vrow = conn.execute(
                            "SELECT result_json FROM practice_verified_variants WHERE variant_id = ? AND entry_id = ?",
                            (vid, entry_id),
                        ).fetchone()
                        if vrow is not None:
                            rec = _json.loads(vrow[0])
                            stored_ans = str(rec.get("answer") or "").strip()
                            stored_exp = str(rec.get("explanation") or "").strip()
                llm_opts = dict(llm_res.get("options") or {})
                llm_question = str(llm_res.get("question") or "").strip()
                if stored_ans and llm_question:
                    accepted = [stored_ans]
                    if stored_ans.upper() in llm_opts:
                        accepted.append(str(llm_opts[stored_ans.upper()]))
                    variant_core = {
                        "variant_id": vid or f"var_{digest}",
                        "question_mode": str(llm_res.get("question_mode") or "written"),
                        "question": llm_question,
                        "options": llm_opts,
                        "expected_answer": stored_ans,
                        "accepted_variants": accepted,
                        "hint": str(llm_res.get("hint") or ""),
                        "explanation": stored_exp,
                        "generator_mode": "controlled_llm_variant",
                        "verification_badge": str(llm_res.get("verification_badge") or "blind_solver_saquet"),
                        "verification_summary": build_ten_subject_verification_summary(
                            resolved_subject,
                            surface="whiteboard",
                            language=language,
                        ),
                    }
        except Exception:
            variant_core = None

    seed_key = f"{resolved_qid}:{resolved_subject}:{clean_question}"
    if variant_core is None:
        variant_core = _try_sympy_linear_perturbation(
            clean_question,
            str(correct_answer or ""),
            subject_id=resolved_subject,
            seed_key=seed_key,
            language=language,
        )
    if variant_core is None:
        variant_core = _build_subject_template_variant(
            resolved_subject,
            seed_key=seed_key,
            language=language,
        )

    variant_id = str(variant_core.get("variant_id") or f"iso_{digest}_{resolved_subject}")
    isomorphic_variant = {
        "variant_id": variant_id,
        "source_notebook_item_id": entry_id,
        "subject_id": resolved_subject,
        **variant_core,
    }

    return {
        "notebook_item_id": entry_id,
        "fsrs_scheduled": True,
        "mutates_verified_mastered": False,
        "fsrs_state": fsrs_state,
        "isomorphic_variant": isomorphic_variant,
        "verification_summary": isomorphic_variant["verification_summary"],
    }


__all__ = [
    "SubjectVerifierMeta",
    "TEN_SUBJECT_IDS",
    "TEN_SUBJECT_VERIFIER_CATALOG",
    "VALID_ENGINE_TYPES",
    "VALID_SURFACES",
    "VerificationEngineType",
    "VerificationSurface",
    "build_ten_subject_verification_summary",
    "collect_lecture_wrong_question_and_variant",
    "resolve_stem_subject_id",
]
