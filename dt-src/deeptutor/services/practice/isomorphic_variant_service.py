"""Generate and independently verify an exercise before presenting it to the learner."""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from typing import Any
from uuid import uuid4

from deeptutor.learning.pending import (
    _STEM_SUBJECT_IDS,
    call_with_supported_kwargs,
    derive_subject_id,
    is_chem_subject,
)
from deeptutor.multi_user.learning_access import notebook_entry_material_sql
from deeptutor.services.storage.sqlite_conn import open_sqlite

from .card_quality import audit_card_candidate
from .closed_loop_engine.llm_helpers import PracticeModelError, _call_llm_json
from .math_verifier import _ast_to_sympy, check_symbolic_equivalence, latex_to_python_expr
from .misconceptions import _STEM_ONLY_MISCONCEPTION_CODES, humanize_misconception_tag
from .modality import (
    AssessmentModality,
    VariantQuestionMode,
    classify_entry_modality,
    extract_option_rationale_from_explanation,
    split_inline_choice_options,
)


def _default_modality_hint(
    modality: AssessmentModality,
    *,
    domain: str = "",
    language: str = "zh",
) -> str:
    zh = (language or "zh").lower().startswith("zh")
    if domain == "verbal_analogy":
        return (
            "先提炼题干词项的核心逻辑关系（如因果、种属、功能、对应）与前后顺序，再代入各选项逐一核对。"
            if zh
            else "Identify the exact semantic relation and term order in the stem, then verify each option against both."
        )
    if domain == "verbal_logic":
        return (
            "先拆分题干的“论据 → 结论”推理链条，再判断每个选项究竟是在加强、削弱还是偏离该推理链。"
            if zh
            else "Map the stem's premise -> conclusion chain first, then check whether each option strengthens, weakens, or misses it."
        )
    if domain == "verbal_comprehension" or modality == "verbal_reasoning":
        return (
            "先定位文段或定义的核心主语、转折重点与限定条件，再逐项排除范围偏移或偷换概念的干扰项。"
            if zh
            else "Anchor on the passage's main subject, pivots, and qualifiers, then eliminate distractors that shift scope."
        )
    if domain == "exam_quantitative":
        return (
            "先列出已知量、变化率基数与约束条件，建立等量关系后再逐项核验数值边界。"
            if zh
            else "Write down the known quantities, ratio base, and constraints first, then verify the numerical result against the choices."
        )
    if modality == "exam_mcq":
        return (
            "先锁定题干中的关键主体与限定条件，再对照四个选项逐项排除不符合必要条件的干扰项。"
            if zh
            else "Pinpoint the stem's key subject and qualifying conditions, then eliminate options that violate them."
        )
    if modality == "concept_written":
        return (
            "先回顾该概念的定义前提与关键结论，再按“条件 → 结论”的结构简明作答。"
            if zh
            else "Recall the defining premise and key conclusion first, then answer concisely in condition -> result order."
        )
    return (
        "按定义逐步展开表达式，重点核对系数、正负号与变量代换边界。"
        if zh
        else "Expand step by step from the definition, double-checking signs, scale factors, and substitutions."
    )


def _extract_choice_letter(
    answer: str,
    options: dict[str, str],
    *,
    subject_id: str = "",
) -> str:
    clean = str(answer or "").strip()
    if not clean:
        return ""
    m = re.match(r"^(?:选项|option)?\s*([A-E])(?:\s*[.．、:：)）]|\s*$)", clean, re.I)
    if m:
        return m.group(1).upper()
    for key, val in options.items():
        if val.strip() == clean:
            return key.upper()
    if not is_chem_subject(subject_id):
        norm = clean.casefold()
        for key, val in options.items():
            if val.strip().casefold() == norm:
                return key.upper()
    return clean.upper()[:1] if len(clean) == 1 and clean.upper() in {"A", "B", "C", "D", "E"} else ""


def _build_wrong_option_reason(
    *,
    selected_option: str,
    options: dict[str, str],
    option_rationales: dict[str, str],
    explanation: str,
    modality: AssessmentModality,
    domain: str = "",
    language: str = "zh",
) -> str:
    zh = (language or "zh").lower().startswith("zh")
    sel = selected_option.upper()
    if sel and isinstance(option_rationales, dict):
        direct = str(option_rationales.get(sel) or "").strip()
        if direct:
            return direct
    if sel and explanation:
        extracted = extract_option_rationale_from_explanation(explanation, sel)
        if extracted:
            return extracted
    opt_text = str(options.get(sel) or "").strip()
    if sel and opt_text:
        if domain == "verbal_analogy":
            return (
                f"选项 {sel}（{opt_text}）的逻辑关系类型或前后顺序与题干并不一致，请重新比对题干两组词项的对应关系。"
                if zh
                else f"Option {sel} ({opt_text}) does not match the stem's logical relation or term direction. Re-check how both pairs align."
            )
        if domain == "verbal_logic":
            return (
                f"选项 {sel}（{opt_text}）未能有效衔接题干的论据与结论，或推理方向与题目要求相反，请重新核对论证链条。"
                if zh
                else f"Option {sel} ({opt_text}) fails to bridge the stem's premise and conclusion or reverses the required direction."
            )
        if domain == "verbal_comprehension":
            return (
                f"选项 {sel}（{opt_text}）与题干核心主语、范围限定或文意重点存在偏差，请回看原文限定词后排除干扰项。"
                if zh
                else f"Option {sel} ({opt_text}) shifts the stem's core subject, scope, or qualifying details. Re-check the stem carefully."
            )
        if domain == "exam_quantitative":
            return (
                f"选项 {sel}（{opt_text}）与题干约束条件列出的等量关系不符，请复核基数设定与关键换算步骤。"
                if zh
                else f"Option {sel} ({opt_text}) does not satisfy the equation and constraints in the stem. Re-check your setup and base values."
            )
        if modality == "stem_symbolic":
            return (
                f"选项 {sel}（{opt_text}）在公式前提、正负号或关键系数上与正确推导不符，请逐步复核变换过程。"
                if zh
                else f"Option {sel} ({opt_text}) disagrees with the correct derivation in sign, coefficient, or theorem premise."
            )
        return (
            f"选项 {sel}（{opt_text}）与题干的关键限定条件不完全吻合，请结合提示逐项排除干扰项。"
            if zh
            else f"Option {sel} ({opt_text}) does not satisfy all key constraints in the stem. Compare the remaining choices carefully."
        )
    return _default_modality_hint(modality, domain=domain, language=language)


def _entry_subject_id(original: dict[str, Any]) -> str:
    return derive_subject_id(
        subject_id=str(original.get("subject_id") or ""),
        knowledge_point_id=str(original.get("knowledge_point_id") or ""),
        atlas_kc_id=str(original.get("atlas_kc_id") or ""),
        kc_id=str(original.get("kc_label") or original.get("kc_id") or ""),
        verifier_plugin=str(original.get("verifier_plugin") or ""),
    )


def _entry_profile(original: dict[str, Any]):
    subject_id = _entry_subject_id(original)
    return call_with_supported_kwargs(classify_entry_modality, original, subject_id=subject_id)


def source_entry(conn: sqlite3.Connection, entry_id: int, allowed: set[str] | None) -> dict:
    conn.row_factory = sqlite3.Row
    material_sql = notebook_entry_material_sql("n")
    row = conn.execute(
        f"SELECT n.*, ({material_sql}) AS effective_material FROM notebook_entries n WHERE n.id=?",  # nosec B608
        (entry_id,),
    ).fetchone()
    if not row:
        raise LookupError("Question not found")
    item = dict(row)
    item["material_id"] = item.pop("effective_material")
    if item.get("material_id") and allowed is not None and item["material_id"] not in allowed:
        raise PermissionError("Material access denied")
    if not str(item.get("subject_id") or "").strip() and not str(item.get("kc_label") or "").strip():
        kid = str(item.get("knowledge_point_id") or "").strip()
        if kid:
            try:
                has_ckc = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cognitive_kcs'"
                ).fetchone()
                if has_ckc:
                    krow = conn.execute(
                        "SELECT label FROM cognitive_kcs WHERE kc_id = ? LIMIT 1",
                        (kid,),
                    ).fetchone()
                    if krow and str(krow[0] or "").strip():
                        item["kc_label"] = str(krow[0]).strip()
            except Exception:  # noqa: BLE001
                pass
    return item


def source_version(entry: dict) -> str:
    return hashlib.sha256(
        json.dumps(
            [
                entry.get(k)
                for k in (
                    "id",
                    "material_id",
                    "question",
                    "options",
                    "options_json",
                    "correct_answer",
                    "explanation",
                )
            ],
            ensure_ascii=False,
        ).encode()
    ).hexdigest()


def _printed_math(text: str) -> str:
    """Equate ordinary typesetting variants while retaining all mathematical operators."""
    text = text.replace(r"\cdot", "*").replace(r"\times", "*")
    text = text.translate(str.maketrans({"−": "-", "×": "*", "·": "*", "÷": "/", "$": ""}))
    text = re.sub(r"\s+", "", text)
    return re.sub(r"(?<=[0-9])\*(?=[a-zA-Z])", "", text)


def contains_printed_expression(question: str, expression: str) -> bool:
    needle = _printed_math(expression)
    return bool(
        needle
        and re.search(r"(?<![0-9.])" + re.escape(needle) + r"(?!\d|\.\d)", _printed_math(question))
    )


def solve_expression(expression: str, operation: str, variable: str = "x") -> str:
    """Only the bounded arithmetic syntax accepted by the native math verifier is permitted."""
    import sympy as sp

    if len(expression) > 320 or not re.fullmatch(r"[a-zA-Z]", variable):
        raise ValueError("Unverifiable expression")
    parts = expression.split("=")
    if operation == "solve" and len(parts) != 2:
        raise ValueError("A linear equation needs both sides of one equality")
    if operation != "solve" and len(parts) != 1:
        raise ValueError("Use solve for an equation or give the standalone arithmetic expression")
    try:
        trees = [ast.parse(latex_to_python_expr(part), mode="eval") for part in parts]
    except (SyntaxError, RecursionError) as exc:
        raise ValueError("Use ordinary arithmetic notation for each side") from exc
    if sum(1 for tree in trees for _ in ast.walk(tree)) > 70:
        raise ValueError("Expression exceeds verification limit")
    cache = {}
    if operation == "solve":
        # Keep the supported equation domain affine, including its original denominators.
        for tree in trees:
            for node in ast.walk(tree):
                if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.Pow)):
                    operand = node.right if isinstance(node.op, ast.Div) else node
                    if any(
                        isinstance(item, ast.Name) and item.id == variable
                        for item in ast.walk(operand)
                    ):
                        raise ValueError("Use a linear equation with constant denominators")
        left, right = [_ast_to_sympy(tree.body, sp, cache) for tree in trees]
        symbol = cache.get(variable)
        difference = left - right
        if (
            symbol is None
            or difference.free_symbols != {symbol}
            or not difference.is_polynomial(symbol)
        ):
            raise ValueError("Use a linear equation with exactly one unknown")
        polynomial = sp.Poly(difference, symbol)
        if polynomial.degree() != 1:
            raise ValueError("The equation must have a unique linear solution")
        answer = -polynomial.nth(0) / polynomial.nth(1)
        if answer.is_finite is not True or answer.is_real is not True:
            raise ValueError("The linear solution must be finite and real")
        return str(answer)
    value = _ast_to_sympy(trees[0].body, sp, cache)
    symbol = cache.get(variable, sp.Symbol(variable, real=True))
    if operation == "derivative":
        return str(sp.diff(value, symbol))
    if operation == "expand":
        if any(p.exp.is_Integer and abs(p.exp) > 8 for p in value.atoms(sp.Pow)):
            raise ValueError("Expansion exceeds verification limit")
        return str(sp.expand(value))
    if operation == "evaluate":
        return str(value)
    raise ValueError("Unsupported verification operation")


async def verify_candidate(candidate: dict, original: dict, language: str) -> tuple[str, str]:
    raw_question = str(candidate.get("question") or "").strip()
    raw_options = candidate.get("options")
    question, parsed_options = split_inline_choice_options(
        raw_question, raw_options if isinstance(raw_options, dict) else None
    )
    options = parsed_options if parsed_options else raw_options
    answer = str(candidate.get("answer") or "").strip()
    if (
        not question
        or not answer
        or question.casefold() == str(original["question"]).strip().casefold()
    ):
        raise ValueError("New question and answer required")
    subject_id = _entry_subject_id(original)
    profile = _entry_profile(original)
    is_chem = is_chem_subject(subject_id) or profile.domain == "chemistry"
    audit = call_with_supported_kwargs(
        audit_card_candidate,
        question=question,
        correct_answer=answer,
        options=options,
        unseen_transfer=True,
        subject_id=subject_id,
    )
    if not audit["passed"]:
        raise ValueError(", ".join(audit["issues"]))
    if options or not profile.allow_sympy or is_chem:
        if not isinstance(options, dict) or set(options) != set("ABCD"):
            raise ValueError("Supply four labeled options keyed A through D")
        answer_key = _extract_choice_letter(answer, options, subject_id=subject_id) or answer.upper()
        if answer_key not in options:
            raise ValueError("Supply four labeled options and one correct key")
        result = await _call_llm_json(
            "Independently solve this question. Return JSON with answer A, B, C or D.",
            json.dumps({"question": question, "options": options}, ensure_ascii=False),
            temperature=0.0,
            language=language,
            timeout_sec=30,
            report_failures=True,
        )
        if not result or str(result.get("answer", "")).strip().upper() != answer_key:
            raise ValueError("The independent solver did not agree with the proposed key")
        return answer_key, "blind_solver_saquet"
    expression = str(candidate.get("expression") or "").strip()
    operation = str(candidate.get("operation") or "")
    if not contains_printed_expression(question, expression):
        raise ValueError("The printed question must contain the exact expression being checked")
    if operation == "derivative" and not re.search(
        r"derivative|differentiat|求导|导数|微分|d/d", question, re.I
    ):
        raise ValueError("Derivative verification requires a derivative question")
    if operation == "expand" and not re.search(r"expand|simplif|展开|化简", question, re.I):
        raise ValueError("Expansion verification requires an expansion question")
    if operation == "solve" and not re.search(
        r"\bsolve\b|\bfind\b|\bwhat\b|解|求|的值|等于多少", question, re.I
    ):
        raise ValueError("The printed question must ask for the unknown in its equation")
    if operation == "evaluate" and not re.search(
        r"evaluat|comput|simplif|value|计算|化简|求值", question, re.I
    ):
        raise ValueError("The printed task must ask for the value of its expression")
    if is_chem:
        raise ValueError("Chemistry variants must use 4-option choice verification")
    expected = solve_expression(expression, operation, str(candidate.get("variable") or "x"))
    if check_symbolic_equivalence(answer, expected)[0] is not True:
        raise ValueError(f"The independent SymPy result is {expected}")
    if check_symbolic_equivalence(expected, str(original["correct_answer"]))[0] is not False:
        raise ValueError("The new answer must be demonstrably different from the original")
    return expected, "sympy"


async def generate_variant(
    db: Path,
    entry_id: int,
    *,
    allowed: set[str] | None,
    language: str,
    misconception_code: str = "",
) -> dict[str, Any]:
    with open_sqlite(f"{db.resolve().as_uri()}?mode=ro", uri=True) as conn:
        original = source_entry(conn, entry_id, allowed)
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name='practice_distractor_misconceptions'"
        ).fetchone():
            candidates = conn.execute(
                """SELECT * FROM practice_distractor_misconceptions
                    WHERE owner_kind IN ('entry','step_check') AND owner_id=? AND code NOT IN ('','tagged_distractor')
                    ORDER BY updated_at DESC""",
                (str(entry_id),),
            )
            # Older records predate the clearance column and remain active until graded.
            codes = [
                row["code"]
                for row in candidates
                if "cleared_at" not in row.keys() or not row["cleared_at"]
            ]
            misconception_code = (
                misconception_code if misconception_code in codes else next(iter(codes), "")
            )

    subject_id = _entry_subject_id(original)
    profile = _entry_profile(original)
    is_chem = (
        is_chem_subject(subject_id)
        or profile.domain == "chemistry"
        or misconception_code.startswith(("jc_", "hc_"))
    )
    is_stem_context = (
        profile.modality == "stem_symbolic"
        or subject_id in _STEM_SUBJECT_IDS
        or is_chem
    )
    if not is_stem_context and misconception_code in _STEM_ONLY_MISCONCEPTION_CODES:
        misconception_code = ""

    orig_stem, orig_opts = split_inline_choice_options(
        str(original.get("question") or ""),
        json.loads(original["options_json"])
        if isinstance(original.get("options_json"), str) and original["options_json"].strip().startswith("{")
        else (original.get("options") if isinstance(original.get("options"), dict) else None),
    )
    source: dict[str, Any] = {
        "question": orig_stem or original["question"],
        "answer": original["correct_answer"],
        "misconception": misconception_code,
        "assessment_modality": profile.modality,
        "language": language,
    }
    if orig_opts:
        source["options"] = orig_opts

    if profile.allow_sympy and not is_chem:
        system = (
            "Solve the supplied original exercise first. Then create one new exercise testing the same skill. "
            "For mathematics use different parameters and a different final answer. Return JSON containing "
            "original_solution, question, answer, hint (concise non-spoiler step cue), explanation, "
            "operation (solve/evaluate/expand/derivative), expression (exact arithmetic input also printed in question), "
            "and variable. For a linear equation use solve, include both sides of the equality in expression, "
            "and give the unknown's value as answer. For evaluate use a standalone arithmetic expression. "
            "Use plain text math. Write in the requested language."
        )
    elif profile.modality == "stem_symbolic" and profile.is_choice:
        system = (
            "Solve the supplied original STEM multiple-choice exercise first. Then create ONE fresh "
            "isomorphic multiple-choice exercise testing the exact same theorem, formula, or method with "
            "different numerical parameters or expressions and a genuinely different solution. "
            "CRITICAL FORMAT RULES: "
            "1. Put ONLY the clean question stem in `question` (DO NOT include 'A. ... B. ... C. ... D. ...' inside `question`). "
            "2. Put the 4 distinct choices in `options` as an object strictly keyed 'A', 'B', 'C', 'D'. "
            "3. Set `answer` to the single uppercase correct key ('A', 'B', 'C', or 'D'). "
            "4. Set `hint` to a concise non-spoiler mathematical step cue (1 sentence) without revealing the letter. "
            "5. Set `option_rationales` to an object keyed 'A'..'D', each explaining in 1 concise sentence why that option is correct or what mistake leads to it. "
            "6. Set `explanation` to a clear summary derivation. "
            "Return JSON containing original_solution, question, options, answer, hint, option_rationales, and explanation. "
            "Write strictly in the requested language."
        )
    else:
        system = (
            "Solve the supplied original multiple-choice or conceptual exercise first. Then create ONE fresh "
            "isomorphic multiple-choice exercise testing the exact same reasoning structure or concept, with "
            "completely different surface wording/examples. "
            "CRITICAL FORMAT RULES: "
            "1. Put ONLY the clean question stem in `question` (DO NOT include 'A. ... B. ... C. ... D. ...' inside `question`). "
            "2. Put the 4 distinct choices in `options` as an object strictly keyed 'A', 'B', 'C', 'D'. "
            "3. Set `answer` to the single uppercase correct key ('A', 'B', 'C', or 'D'). "
            "4. Set `hint` to a concise non-spoiler reasoning direction (1 sentence) without revealing the letter. "
            "5. Set `option_rationales` to an object keyed 'A'..'D', each explaining in 1 concise sentence why that option is correct or wrong. "
            "6. Set `explanation` to a clear summary solution. "
            "Return JSON containing original_solution, question, options, answer, hint, option_rationales, and explanation. "
            "Write strictly in the requested language."
        )

    for attempt in range(2):
        try:
            candidate = await _call_llm_json(
                system,
                json.dumps(source, ensure_ascii=False),
                language=language,
                timeout_sec=45,
                max_output_tokens=1500,
                report_failures=True,
            )
            if not candidate:
                return {"entry_id": entry_id, "status": "model_required"}
            if not str(candidate.get("original_solution") or "").strip():
                raise ValueError("Solve the original exercise first")
            answer, badge = await verify_candidate(candidate, original, language)
        except PracticeModelError as exc:
            if exc.status != "invalid_model_output" or attempt == 1:
                return {"entry_id": entry_id, "status": exc.status}
            source["verification_feedback"] = (
                "Return a complete JSON object matching the requested fields."
            )
            continue
        except (ValueError, TypeError, SyntaxError, ArithmeticError) as exc:
            source["verification_feedback"] = str(exc)
            if attempt == 1:
                return {"entry_id": entry_id, "status": "verification_failed", "reason": str(exc)}
            continue
        variant_id = uuid4().hex
        raw_opts = candidate.get("options") if isinstance(candidate.get("options"), dict) else None
        clean_stem, structured_options = split_inline_choice_options(
            str(candidate["question"]).strip(), raw_opts
        )
        question_mode: VariantQuestionMode = (
            "choice"
            if len(structured_options) >= 2
            else ("symbolic" if badge == "sympy" and profile.allow_sympy and not is_chem else "written")
        )
        option_rationales: dict[str, str] = {}
        raw_rats = candidate.get("option_rationales")
        if isinstance(raw_rats, dict):
            for rk, rv in raw_rats.items():
                rks = str(rk or "").strip().upper()
                rvs = str(rv or "").strip()
                if rks in {"A", "B", "C", "D", "E"} and rvs:
                    option_rationales[rks] = rvs[:280]
        hint_text = str(candidate.get("hint") or "").strip() or _default_modality_hint(
            profile.modality, domain=profile.domain, language=language
        )
        result = {
            "entry_id": entry_id,
            "variant_id": variant_id,
            "status": "ready",
            "isomorphic_variant": True,
            "verification_badge": badge,
            "verified_by": badge,
            "assessment_modality": profile.modality,
            "question_mode": question_mode,
            "question": clean_stem,
            "options": structured_options,
            "misconception_code": misconception_code,
            "misconception_tag": humanize_misconception_tag(misconception_code, language=language),
            "hint": hint_text,
            "bridge": "",
        }
        record = {
            "public": result,
            "answer": answer,
            "explanation": str(candidate.get("explanation") or ""),
            "option_rationales": option_rationales,
            "language": language,
        }
        with open_sqlite(db) as conn:
            conn.execute("BEGIN IMMEDIATE")
            live = source_entry(conn, entry_id, allowed)
            if source_version(live) != source_version(original):
                raise ValueError("Source changed during verification")
            conn.execute("""CREATE TABLE IF NOT EXISTS practice_verified_variants (
                variant_id TEXT PRIMARY KEY, entry_id INTEGER NOT NULL, source_version TEXT NOT NULL, result_json TEXT NOT NULL)""")
            conn.execute(
                "INSERT INTO practice_verified_variants VALUES (?, ?, ?, ?)",
                (
                    variant_id,
                    entry_id,
                    source_version(live),
                    json.dumps(record, ensure_ascii=False),
                ),
            )
        return result
    raise RuntimeError("Verification attempts exhausted")


def grade_variant(
    db: Path,
    entry_id: int,
    variant_id: str,
    answer: str,
    allowed: set[str] | None,
    *,
    language: str | None = None,
) -> dict:
    with open_sqlite(f"{db.resolve().as_uri()}?mode=ro", uri=True) as conn:
        original = source_entry(conn, entry_id, allowed)
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name='practice_verified_variants'"
        ).fetchone():
            raise LookupError("Variant not found")
        row = conn.execute(
            "SELECT result_json FROM practice_verified_variants WHERE variant_id=? AND entry_id=? AND source_version=?",
            (variant_id, entry_id, source_version(original)),
        ).fetchone()
        if not row:
            raise LookupError("Variant no longer matches this question")
    data = json.loads(row[0])
    subject_id = _entry_subject_id(original)
    profile = _entry_profile(original)
    stored_pub = dict(data["public"])
    is_chem = (
        is_chem_subject(subject_id)
        or profile.domain == "chemistry"
        or str(stored_pub.get("misconception_code") or "").startswith(("jc_", "hc_"))
    )
    resolved_lang = str(language or data.get("language") or "zh").strip() or "zh"
    if not language and resolved_lang == "zh" and not re.search(r"[\u4e00-\u9fff]", str(stored_pub.get("question") or "")):
        resolved_lang = "en"
    language = resolved_lang

    # Self-heal legacy cached variants whose options were glued onto `question` or lacked modality/hint
    clean_stem, structured_options = split_inline_choice_options(
        str(stored_pub.get("question") or ""),
        stored_pub.get("options") if isinstance(stored_pub.get("options"), dict) else None,
    )
    modality: AssessmentModality = (
        stored_pub.get("assessment_modality")
        if stored_pub.get("assessment_modality")
        in {"stem_symbolic", "verbal_reasoning", "exam_mcq", "concept_written"}
        else profile.modality
    )
    badge = str(stored_pub.get("verification_badge") or "")
    question_mode: VariantQuestionMode = (
        "choice"
        if len(structured_options) >= 2
        else (
            "symbolic"
            if badge == "sympy" and modality == "stem_symbolic" and not is_chem
            else "written"
        )
    )
    is_stem_context = (
        modality == "stem_symbolic"
        or profile.modality == "stem_symbolic"
        or subject_id in _STEM_SUBJECT_IDS
        or is_chem
    )
    misc_code = str(stored_pub.get("misconception_code") or "")
    if not is_stem_context and misc_code in _STEM_ONLY_MISCONCEPTION_CODES:
        misc_code = ""
    hint_text = str(stored_pub.get("hint") or "").strip() or _default_modality_hint(
        modality, domain=profile.domain, language=language
    )
    result = {
        **stored_pub,
        "assessment_modality": modality,
        "question_mode": question_mode,
        "question": clean_stem,
        "options": structured_options,
        "misconception_code": misc_code,
        "misconception_tag": humanize_misconception_tag(
            misc_code or str(stored_pub.get("misconception_tag") or ""),
            language=language,
        )
        if (misc_code or (is_stem_context and stored_pub.get("misconception_tag")))
        else "",
        "hint": hint_text,
        "bridge": str(stored_pub.get("bridge") or ""),
    }

    selected_option = ""
    wrong_option_reason = ""
    option_rationales = (
        data.get("option_rationales") if isinstance(data.get("option_rationales"), dict) else {}
    )
    explanation_text = str(data.get("explanation") or "")

    # Route SymPy STRICTLY to non-chemistry stem_symbolic non-choice variants
    if (
        badge == "sympy"
        and modality == "stem_symbolic"
        and question_mode != "choice"
        and not is_chem
    ):
        raw_correct, raw_reason = check_symbolic_equivalence(answer, data["answer"])
        correct = bool(raw_correct)
        if raw_correct is None:
            reason = raw_reason or "unparseable_expression"
            zh_lang = (language or "zh").lower().startswith("zh")
            parse_note = (
                "输入表达式暂无法解析，请检查括号、运算符或函数写法。"
                if zh_lang
                else "Could not parse that math expression. Check parentheses, operators, or function syntax."
            )
            wrong_option_reason = f"{parse_note} {hint_text}".strip()
        else:
            reason = raw_reason or ("symbolic_equivalent" if correct else "symbolic_mismatch")
    elif question_mode == "choice" or structured_options:
        expected_key = (
            _extract_choice_letter(str(data["answer"]), structured_options, subject_id=subject_id)
            or str(data["answer"]).strip().upper()
        )
        selected_option = (
            _extract_choice_letter(answer, structured_options, subject_id=subject_id)
            or answer.strip().upper()
        )
        correct = bool(selected_option and selected_option == expected_key)
        reason = "choice_exact"
        if not correct:
            wrong_option_reason = _build_wrong_option_reason(
                selected_option=selected_option,
                options=structured_options,
                option_rationales=option_rationales,
                explanation=explanation_text,
                modality=modality,
                domain=profile.domain,
                language=language,
            )
    else:
        from .grading import GradeResult, grade_deterministic

        expected_ans = str(data["answer"]).strip()
        ans_clean = answer.strip()
        v_plugin = "chemistry" if is_chem else str(original.get("verifier_plugin") or "")
        det = grade_deterministic(
            expected_ans,
            ans_clean,
            question=clean_stem,
            language=language,
            allow_sympy=(False if is_chem else profile.allow_sympy),
            subject_id=subject_id,
            verifier_plugin=v_plugin,
        )
        if is_chem and det.tier == "exact" and det.correct is True and expected_ans != ans_clean:
            det = GradeResult(False, "exact", "chem_case_mismatch")
        if is_chem and det.correct is None:
            from .stem_verifiers import dispatch_stem_answer

            stem_res = dispatch_stem_answer(
                expected_ans,
                ans_clean,
                question=clean_stem,
                subject_id=subject_id,
                verifier_plugin="chemistry",
                language=language,
            )
            if stem_res is not None and stem_res.passed is not None:
                det = GradeResult(
                    stem_res.passed,
                    "sympy",
                    stem_res.misconception_code or stem_res.tier,
                    details={
                        **stem_res.details,
                        "stem_tier": stem_res.tier,
                        "misconception_code": stem_res.misconception_code,
                        "zero_spoiler_hint": stem_res.zero_spoiler_hint,
                        "bridge_zh": stem_res.bridge_zh,
                    },
                )
        if det.correct is not None:
            correct = bool(det.correct)
            reason = det.feedback or ("chem_deterministic" if is_chem else "written_deterministic")
            if not correct:
                det_details = det.details if isinstance(det.details, dict) else {}
                wrong_option_reason = str(
                    det_details.get("zero_spoiler_hint")
                    or det_details.get("bridge_zh")
                    or hint_text
                )
        else:
            correct = (ans_clean == expected_ans) if is_chem else (ans_clean.casefold() == expected_ans.casefold())
            reason = "written_exact"
            if not correct:
                wrong_option_reason = hint_text

    cleared = 0
    if correct and result["misconception_code"]:
        from .misconceptions import clear_entry_misconception

        cleared = clear_entry_misconception(db, entry_id, result["misconception_code"])
    return {
        **result,
        "explanation": explanation_text if correct else "",
        "selected_option": selected_option,
        "wrong_option_reason": wrong_option_reason,
        "graded": {
            "correct": correct,
            "reason": reason,
            "matched_trap": False,
            "clears_misconception_alert": bool(correct),
            "persisted": bool(cleared),
            "cleared_rows": cleared,
        },
    }
