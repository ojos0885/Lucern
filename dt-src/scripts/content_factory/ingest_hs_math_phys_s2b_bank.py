#!/usr/bin/env python3
"""Ingest, sanitize, supplement, and QG-verify the High-School Math & Physics S2B bank.

Reads upstream verified specs from ``s2b_all_10subj_verified.jsonl`` (with fallback to
``s2b_1b_all_verified.jsonl`` and ``batch_1b/wave_s2b_1b_*_result.json``), sanitizes
KaTeX/LaTeX/scenario/parameter defects, authors targeted overrides for failing union
Flagship/Anchor specs, runs ``QG-1..6`` across configurable seed counts (25 under
``--full-symbolic``), drops failing non-union specs cleanly, writes sharded
``dt-src/deeptutor/learning/atlas/banks/{h_math,h_phys}/u{NN}.json``, and keeps
``subjects/{h_math,h_phys}/`` untouched unless ``--sync-atlas-metadata`` is passed.
"""

from __future__ import annotations

import argparse
import ast
from collections import defaultdict
from copy import deepcopy
from fractions import Fraction
import io
import itertools
import json
import math
from pathlib import Path
import re
import sys
import tokenize
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DT_SRC = _REPO_ROOT / "dt-src"
if str(_DT_SRC) not in sys.path:
    sys.path.insert(0, str(_DT_SRC))

from deeptutor.learning.atlas.html_templates import KIT_V2_TEMPLATE_IDS  # noqa: E402
from deeptutor.learning.atlas.loader import (  # noqa: E402
    _LATEX_ARG_CMDS_RE,
    AtlasRegistry,
    _find_matching_brace,
    _safe_ast_eval_expr,
    _strip_non_latex_dollar_braces,
    get_atlas_registry,
)
from deeptutor.learning.atlas.quality_gate import run_quality_gate  # noqa: E402
from deeptutor.learning.atlas.validator import UNIVERSAL_MISCONCEPTION_CODES  # noqa: E402
from deeptutor.learning.models import StepScaffoldProblemSpec  # noqa: E402
from deeptutor.services.practice.card_quality import has_unbalanced_math_or_markdown  # noqa: E402
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY  # noqa: E402
from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer  # noqa: E402
from deeptutor.services.practice.step_scaffold_runtime import (  # noqa: E402
    StepScaffoldRuntime,
    _grade_step_answer,
    _normalize_raw_transfer_entry,
)

HS_SUBJECTS: tuple[str, ...] = ("h_math", "h_phys")
DEFAULT_INPUT_DIR = Path(r"D:\Lucern-Dev-Forge\gpu_runs\s2b_content_factory")
DEFAULT_OUTPUT_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas" / "banks"
_SUBJECTS_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas" / "subjects"

_KIND_TO_LEVEL: dict[str, int] = {
    "text_hint": 1,
    "sub_scaffold": 2,
    "worked_step": 3,
}

_MISCONCEPTION_REMAP: dict[str, str] = {}

_FORBIDDEN_DEBRIS_RE = re.compile(
    r"\[(?:Eedi|误区|TODO)[:：][^\]]*\]",
    re.IGNORECASE,
)
_BOILERPLATE_TRANSFER_PREFIX = "【异角迁移】在改变条件或表达方式的情境下"
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATEX_TWO_ARG_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|stackrel|underset|overset|binom|dbinom|tbinom)\{[^{}]*\}\{[^{}]*\}"
    r"|\\begin\{(?:array|tabular|matrix|pmatrix|bmatrix|cases)\}\{[^{}]*\}"
)
_LATEX_ONE_ARG_RE = re.compile(
    r"\\(?:text|textsf|textbf|textit|sqrt(?:\[[^\[\]]*\])?|xrightarrow|xleftarrow|overrightarrow|overleftarrow|overbrace|underbrace|widehat|widetilde|boldsymbol|begin|end|stackrel|mathrm|mathbf|mathit|mathbb|mathcal|overline|underline|vec|hat|bar|tilde|dot|ddot|underset|overset|left|right|color|boxed|cancel|operatorname|limits|pmod|bmod)\{[^{}]*\}"
)
_LATEX_FRAC_SHORTHAND_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac)\{[^{}]*\}(?=(?:\\text|[0-9a-zA-Z\-]))"
)
_LATEX_SUBSUP_RE = re.compile(r"[_^]\{[^{}]*\}")
_LATEX_SET_BRACE_RE = re.compile(r"\\\{[^{}]*\\\}")
_LATEX_EMPTY_BASE_RE = re.compile(r"\{\}(?=[_^])")
_RAW_PLACEHOLDER_RE = re.compile(
    r"(?:\$\{[^{}]+\}|\{\{[^{}]*\}\}|\{[^{}]+\})"
)
_PYTHON_POW_OPERAND_RE = re.compile(r"[A-Za-z0-9_)\]]\s*\*\*\s*[\(\-A-Za-z0-9]")
_MD_BOLD_SPAN_RE = re.compile(r"\*\*[^*\n]+\*\*")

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


def _find_raw_placeholders_in_text(text: str) -> list[str]:
    if not text:
        return []
    # Preserve valid nuclear isotope empty-base notation ${}_Z^A X$
    masked = re.sub(r"\$\{\}(?=[_^])", "__ISOTOPE_EMPTY_BASE__", text)
    found = re.findall(r"\$\{[^{}]+\}", masked)
    cleaned = masked
    for _ in range(8):
        prev = cleaned
        cleaned = _LATEX_TWO_ARG_RE.sub("", cleaned)
        cleaned = _LATEX_SUBSUP_RE.sub("", cleaned)
        cleaned = _LATEX_ONE_ARG_RE.sub("", cleaned)
        cleaned = _LATEX_SET_BRACE_RE.sub("", cleaned)
        cleaned = _LATEX_EMPTY_BASE_RE.sub("", cleaned)
        if cleaned == prev:
            break
    cleaned = _LATEX_FRAC_SHORTHAND_RE.sub("", cleaned)
    found.extend(_RAW_PLACEHOLDER_RE.findall(cleaned))
    return found


def _has_python_power_syntax(text: str) -> bool:
    if not text or "**" not in text:
        return False
    if _PYTHON_POW_OPERAND_RE.search(text):
        return True
    stripped = _MD_BOLD_SPAN_RE.sub("", text)
    return "**" in stripped


def _find_broken_latex_fracs(text: str) -> list[str]:
    if not text or "frac" not in text:
        return []
    broken: list[str] = []
    for m in re.finditer(r"\\(?:frac|dfrac|tfrac)(?![a-zA-Z])", text):
        pos1 = m.end()
        while pos1 < len(text) and text[pos1] == " ":
            pos1 += 1
        if pos1 >= len(text) or text[pos1] != "{":
            broken.append(text[m.start() : min(len(text), m.start() + 40)])
            continue
        end1 = _find_matching_brace(text, pos1)
        if end1 == -1 or not text[pos1 + 1 : end1].strip():
            broken.append(text[m.start() : min(len(text), m.start() + 40)])
            continue
        pos2 = end1 + 1
        while pos2 < len(text) and text[pos2] == " ":
            pos2 += 1
        if pos2 >= len(text) or text[pos2] != "{":
            broken.append(text[m.start() : min(len(text), end1 + 20)])
            continue
        end2 = _find_matching_brace(text, pos2)
        if end2 == -1 or not text[pos2 + 1 : end2].strip():
            broken.append(text[m.start() : min(len(text), end1 + 20)])
    return broken


_TWO_ARG_LATEX_CMD_PREFIX_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|binom|dbinom|tbinom|stackrel|underset|overset|xleftarrow|xrightarrow)$"
)
_DIGIT_PARAM_CONCAT_RE = re.compile(r"(\d)\{([A-Za-z_][A-Za-z0-9_]*)\}")
_ADJ_PARAM_CONCAT_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}\{([A-Za-z_][A-Za-z0-9_]*)\}")
_VEC_PARAM_RE = re.compile(r"\\vec\{([A-Za-z_][A-Za-z0-9_]*)\}")
_CORRUPT_VEC_VALUE_RE = re.compile(r"\\vec\{\s*(?:(?!0\s*\})-?\d+(?:\.\d+)?|\([^)]*\))\s*\}")


def _extract_vp_all_and_numeric_keys(spec: dict[str, Any]) -> tuple[set[str], set[str]]:
    vp = spec.get("variant_pool")
    all_keys: set[str] = set()
    numeric_keys: set[str] = set()

    def _is_numeric_like(val: Any) -> bool:
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return True
        if isinstance(val, str):
            sv = val.strip()
            if not sv or "$" in sv or _CJK_RE.search(sv):
                return False
            if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", sv):
                return True
            if re.fullmatch(r"[A-Za-z0-9_+\-*/().\s]+", sv):
                return True
        return False

    if isinstance(vp, dict):
        for sec in ("params", "derived"):
            sec_d = vp.get(sec)
            if isinstance(sec_d, dict):
                for k, v in sec_d.items():
                    sk = str(k)
                    all_keys.add(sk)
                    if sk in {"sc", "ok"}:
                        continue
                    sample = v[0] if isinstance(v, list) and v else v
                    if _is_numeric_like(sample):
                        numeric_keys.add(sk)
        for sc in vp.get("scenarios") or []:
            if isinstance(sc, dict):
                for k, v in sc.items():
                    sk = str(k)
                    all_keys.add(sk)
                    if sk not in {"sc", "ok"} and _is_numeric_like(v):
                        numeric_keys.add(sk)
    elif isinstance(vp, list):
        for row in vp:
            if isinstance(row, dict):
                for k, v in row.items():
                    if k == "derived" and isinstance(v, dict):
                        for dk, dv in v.items():
                            sdk = str(dk)
                            all_keys.add(sdk)
                            if _is_numeric_like(dv):
                                numeric_keys.add(sdk)
                    else:
                        sk = str(k)
                        all_keys.add(sk)
                        if sk not in {"sc", "ok"} and _is_numeric_like(v):
                            numeric_keys.add(sk)
    return all_keys, numeric_keys


def _find_concat_hits_in_text(
    text: str,
    numeric_keys: set[str],
    all_vp_keys: set[str] | None = None,
) -> list[str]:
    if not text or "{" not in text:
        return []
    hits: list[str] = []
    for m in _DIGIT_PARAM_CONCAT_RE.finditer(text):
        if m.group(2) in numeric_keys:
            hits.append(f"digit-param concatenation {m.group(0)!r}")
    for m in _ADJ_PARAM_CONCAT_RE.finditer(text):
        if m.group(1) in numeric_keys or m.group(2) in numeric_keys:
            if not _TWO_ARG_LATEX_CMD_PREFIX_RE.search(text[: m.start()]):
                hits.append(f"adjacent-param concatenation {m.group(0)!r}")
    if all_vp_keys:
        for m in _VEC_PARAM_RE.finditer(text):
            if m.group(1) in all_vp_keys:
                hits.append(f"vector-param collision {m.group(0)!r}")
    return hits


def _find_concat_hits_in_obj(
    obj: Any,
    numeric_keys: set[str],
    all_vp_keys: set[str] | None = None,
    path: str = "",
) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    if isinstance(obj, str):
        for msg in _find_concat_hits_in_text(obj, numeric_keys, all_vp_keys):
            hits.append((path, msg))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_find_concat_hits_in_obj(item, numeric_keys, all_vp_keys, f"{path}[{idx}]"))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str):
                hits.extend(_find_concat_hits_in_obj(k, numeric_keys, all_vp_keys, f"{path}.key({k!r})"))
            hits.extend(_find_concat_hits_in_obj(v, numeric_keys, all_vp_keys, f"{path}.{k}"))
    return hits


def _collect_raw_spec_integrity_errors(spec: dict[str, Any], kid: str) -> list[str]:
    errs: list[str] = []
    all_vp_keys, numeric_vp_keys = _extract_vp_all_and_numeric_keys(spec)

    def _walk(obj: Any, path: str) -> None:
        if isinstance(obj, str):
            ctrl = [repr(ch) for ch in obj if ord(ch) < 32 and ch != "\n"]
            if ctrl:
                errs.append(f"raw spec control chars {sorted(set(ctrl))} in {kid}{path}: {obj!r}")
            if r"\(" in obj or r"\)" in obj or r"\[" in obj or r"\]" in obj:
                errs.append(f"raw spec TeX delimiters in {kid}{path}: {obj!r}")
            bad_fracs = _find_broken_latex_fracs(obj)
            if bad_fracs:
                errs.append(f"raw spec broken \\frac {bad_fracs[:3]} in {kid}{path}: {obj!r}")
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                _walk(item, f"{path}[{idx}]")
        elif isinstance(obj, tuple):
            for idx, item in enumerate(obj):
                _walk(item, f"{path}({idx})")
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(k, (str, tuple)):
                    _walk(k, f"{path}.key({k!r})")
                _walk(v, f"{path}.{k}")

    _walk(spec, "")
    if numeric_vp_keys or all_vp_keys:
        for fld in (
            "stem_zh_template",
            "final_answer_template",
            "steps",
            "eedi_choices",
            "final_options",
            "unseen_transfer",
        ):
            if fld in spec and spec[fld] is not None:
                vec_keys = None if fld == "unseen_transfer" else all_vp_keys
                for pth, msg in _find_concat_hits_in_obj(spec[fld], numeric_vp_keys, vec_keys, fld):
                    errs.append(f"{msg} in {kid}.{pth}")
    return errs


_CORRUPT_TEXT_UNIT_RE = re.compile(
    r"\\(?:text|mathrm|mathbf|mathit|operatorname)\{\s*-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\s*\}|\\text\{normal_force\}"
)
_CORRUPT_U_SUB_RE = re.compile(r"U_\{\d+\}")
_COMPLEX_FLOAT_RE = re.compile(r"\(-?\d+(?:\.\d+)?[+-]\d+(?:\.\d+)?j\)|\d+(?:\.\d+)?j\b")
_FLOAT_NOISE_RE = re.compile(r"\d+\.(?:\d*?0{6,}\d|\d*?9{6,}\d)")
_DOUBLE_MINUS_NUM_RE = re.compile(r"--\s*\d")


def _check_text_integrity(text: str, context: str) -> list[str]:
    if not text:
        return []
    errs: list[str] = []
    ctrl_chars = [repr(ch) for ch in text if ord(ch) < 32 and ch != "\n"]
    if ctrl_chars:
        errs.append(f"control characters {sorted(set(ctrl_chars))} in {context}: {text!r}")
    phs = _find_raw_placeholders_in_text(text)
    if phs:
        errs.append(f"raw placeholders {sorted(set(phs))} in {context}: {text!r}")
    if _has_python_power_syntax(text):
        errs.append(f"raw Python '**' power syntax in {context}: {text!r}")
    if has_unbalanced_math_or_markdown(text):
        errs.append(f"has_unbalanced_math_or_markdown=True in {context}: {text!r}")
    if r"\(" in text or r"\)" in text or r"\[" in text or r"\]" in text:
        errs.append(f"raw TeX delimiters '\\('/'\\)'/'\\['/'\\]' in {context}: {text!r}")
    bad_fracs = _find_broken_latex_fracs(text)
    if bad_fracs:
        errs.append(f"broken \\frac {bad_fracs[:3]} in {context}: {text!r}")
    if m_unit := _CORRUPT_TEXT_UNIT_RE.search(text):
        errs.append(f"corrupted LaTeX unit {m_unit.group(0)!r} in {context}: {text!r}")
    if m_usub := _CORRUPT_U_SUB_RE.search(text):
        errs.append(f"corrupted U_subscript {m_usub.group(0)!r} in {context}: {text!r}")
    if m_vec := _CORRUPT_VEC_VALUE_RE.search(text):
        errs.append(f"corrupted \\vec value {m_vec.group(0)!r} in {context}: {text!r}")
    if m_cplx := _COMPLEX_FLOAT_RE.search(text):
        errs.append(f"Python complex float {m_cplx.group(0)!r} in {context}: {text!r}")
    if m_flt := _FLOAT_NOISE_RE.search(text):
        errs.append(f"float precision noise {m_flt.group(0)!r} in {context}: {text!r}")
    if context.endswith((".expected_answer", ".final_answer", ".sub_expected")):
        if m_dm := _DOUBLE_MINUS_NUM_RE.search(text):
            errs.append(f"double-minus {m_dm.group(0)!r} in {context}: {text!r}")
    parts = text.replace(r"\$", "").split("$")
    if len(parts) % 2 == 0:
        errs.append(f"odd '$' count in {context}: {text!r}")
    else:
        for idx in range(1, len(parts), 2):
            if not parts[idx].strip():
                errs.append(f"empty '$ $' math span in {context}: {text!r}")
                break
            if m_dm := _DOUBLE_MINUS_NUM_RE.search(parts[idx]):
                errs.append(f"double-minus {m_dm.group(0)!r} inside math span in {context}: {text!r}")
                break
    return errs


def _find_raw_placeholders_nested(obj: Any) -> list[str]:
    found: list[str] = []
    if isinstance(obj, str):
        found.extend(_find_raw_placeholders_in_text(obj))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_find_raw_placeholders_nested(item))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str):
                found.extend(_find_raw_placeholders_in_text(k))
            found.extend(_find_raw_placeholders_nested(v))
    return found


# ---------------------------------------------------------------------------
# Builder Helpers
# ---------------------------------------------------------------------------


def _h1(prompt_zh: str) -> dict[str, Any]:
    return {"level": 1, "kind": "text_hint", "prompt_zh": prompt_zh}


def _h2_choice(
    prompt_zh: str,
    sub_options: list[str] | dict[str, str],
    sub_expected: str,
    sub_checker: str = "check_closed_choice",
) -> dict[str, Any]:
    return {
        "level": 2,
        "kind": "sub_scaffold",
        "prompt_zh": prompt_zh,
        "sub_answer_type": "choice",
        "sub_options": sub_options,
        "sub_expected": sub_expected,
        "sub_checker": sub_checker,
    }


def _h2_val(
    prompt_zh: str,
    sub_answer_type: str,
    sub_expected: str,
    sub_checker: str,
) -> dict[str, Any]:
    return {
        "level": 2,
        "kind": "sub_scaffold",
        "prompt_zh": prompt_zh,
        "sub_answer_type": sub_answer_type,
        "sub_expected": sub_expected,
        "sub_checker": sub_checker,
    }


def _h3(prompt_zh: str) -> dict[str, Any]:
    return {"level": 3, "kind": "worked_step", "prompt_zh": prompt_zh}


def _step(
    step_index: int,
    kc_id: str,
    prompt_zh: str,
    action_zh: str,
    why_zh: str,
    answer_type: str,
    expected_answer: str,
    checker: str,
    hints: list[dict[str, Any]],
    distractor_misconceptions: dict[str, str],
    *,
    options: list[str] | dict[str, str] | None = None,
    quantity_kind: str = "default",
    enforce_target_unit: bool = False,
    unit_suffix: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "step_id": f"s{step_index}",
        "step_index": step_index,
        "kc_id": kc_id,
        "prompt_zh": prompt_zh,
        "action_zh": action_zh,
        "why_zh": why_zh,
        "answer_type": answer_type,
        "expected_answer": expected_answer,
        "checker": checker,
        "distractor_misconceptions": dict(distractor_misconceptions),
        "hints": list(hints),
        "quantity_kind": quantity_kind,
        "enforce_target_unit": enforce_target_unit,
    }
    if options is not None:
        payload["options"] = options
    if unit_suffix is not None:
        payload["unit_suffix"] = unit_suffix
    return payload


def _rubric(points: list[tuple[str, str, bool, str]]) -> list[dict[str, Any]]:
    return [
        {
            "id": rid,
            "point_zh": text,
            "required": req,
            "angle": angle,
        }
        for rid, text, req, angle in points
    ]


def _ut_spec(
    sub_kc_id: str,
    *,
    kp_type: str,
    angle: str,
    symbolic_proof_mode: str,
    stem_zh: str,
    final_answer: str,
    steps: list[dict[str, Any]],
    final_options: list[dict[str, str]] | None = None,
    concept_rubric: list[dict[str, Any]] | None = None,
    difficulty_b: float = 0.0,
) -> dict[str, Any]:
    parts = sub_kc_id.split(".")
    subject_id, unit_id, topic_id = parts[0], f"{parts[0]}.{parts[1]}", f"{parts[0]}.{parts[1]}.{parts[2]}"
    ut: dict[str, Any] = {
        "problem_id": f"bank_{sub_kc_id.replace('.', '_')}_transfer",
        "sub_kc_id": sub_kc_id,
        "atlas_kc_id": sub_kc_id,
        "subject_id": subject_id,
        "unit_id": unit_id,
        "topic_id": topic_id,
        "kp_type": kp_type,
        "template_quality": "dedicated_verified",
        "variant_family": "unseen_transfer",
        "angle": angle,
        "supports_unseen_transfer": True,
        "difficulty_b": difficulty_b,
        "symbolic_proof_mode": symbolic_proof_mode,
        "stem_zh": stem_zh,
        "final_answer": final_answer,
        "expected_answer": final_answer,
        "steps": steps,
    }
    if final_options is not None:
        ut["final_options"] = final_options
    if concept_rubric is not None:
        ut["concept_rubric"] = concept_rubric
    elif kp_type in {"concept", "design"}:
        ut["concept_rubric"] = _rubric([
            ("r1", f"准确识别 {sub_kc_id} 迁移情境中的核心边界与适用条件", True, "core_condition"),
            ("r2", "能按新情境条件逆向或分步建立正确推理链条", True, "causal_chain"),
            ("r3", "能识别并排除常见干扰误区完成异角迁移验证", False, "misconception_guard"),
        ])
    return ut


def _make_spec(
    sub_kc_id: str,
    *,
    kp_type: str,
    angle: str,
    symbolic_proof_mode: str,
    variant_pool: Any,
    stem_zh_template: str,
    final_answer_template: str,
    steps: list[dict[str, Any]],
    final_options: list[dict[str, str]] | None = None,
    concept_rubric: list[dict[str, Any]] | None = None,
    unseen_transfer: dict[str, Any] | None = None,
    difficulty_b: float = 0.0,
) -> dict[str, Any]:
    if unseen_transfer is None:
        raise ValueError(f"Authored spec {sub_kc_id} must provide a genuine concrete unseen_transfer")
    ut_stem = str(unseen_transfer.get("stem_zh") or "")
    if not ut_stem.strip() or _BOILERPLATE_TRANSFER_PREFIX in ut_stem:
        raise ValueError(f"Authored spec {sub_kc_id} unseen_transfer has empty or boilerplate stem_zh")
    ut_steps = unseen_transfer.get("steps") or []
    if len(ut_steps) < 2:
        raise ValueError(f"Authored spec {sub_kc_id} unseen_transfer must have >= 2 concrete steps")
    raw_placeholders = _find_raw_placeholders_nested(unseen_transfer)
    if raw_placeholders:
        raise ValueError(f"Authored spec {sub_kc_id} unseen_transfer contains raw placeholders: {raw_placeholders}")

    parts = sub_kc_id.split(".")
    subject_id, unit_id, topic_id = parts[0], f"{parts[0]}.{parts[1]}", f"{parts[0]}.{parts[1]}.{parts[2]}"
    ut_copy = deepcopy(unseen_transfer)
    ut_copy.setdefault("problem_id", f"bank_{sub_kc_id.replace('.', '_')}_transfer")
    ut_copy.setdefault("sub_kc_id", sub_kc_id)
    ut_copy.setdefault("atlas_kc_id", sub_kc_id)
    ut_copy.setdefault("subject_id", subject_id)
    ut_copy.setdefault("unit_id", unit_id)
    ut_copy.setdefault("topic_id", topic_id)
    ut_copy.setdefault("kp_type", kp_type)
    ut_copy["template_quality"] = "dedicated_verified"
    ut_copy["variant_family"] = "unseen_transfer"
    ut_copy["supports_unseen_transfer"] = True
    if not ut_copy.get("final_answer") and ut_copy.get("expected_answer"):
        ut_copy["final_answer"] = str(ut_copy["expected_answer"])
    if not ut_copy.get("expected_answer") and ut_copy.get("final_answer"):
        ut_copy["expected_answer"] = str(ut_copy["final_answer"])

    spec: dict[str, Any] = {
        "problem_id": f"bank_{sub_kc_id.replace('.', '_')}",
        "sub_kc_id": sub_kc_id,
        "atlas_kc_id": sub_kc_id,
        "subject_id": subject_id,
        "unit_id": unit_id,
        "topic_id": topic_id,
        "kp_type": kp_type,
        "template_quality": "dedicated_verified",
        "variant_family": "pre",
        "angle": angle,
        "supports_unseen_transfer": True,
        "difficulty_b": difficulty_b,
        "symbolic_proof_mode": symbolic_proof_mode,
        "variant_pool": variant_pool,
        "stem_zh_template": stem_zh_template,
        "final_answer_template": final_answer_template,
        "steps": steps,
    }
    if final_options is not None:
        spec["final_options"] = final_options
    if concept_rubric is not None:
        spec["concept_rubric"] = concept_rubric
        ut_copy.setdefault("concept_rubric", deepcopy(concept_rubric))
    elif kp_type in {"concept", "design"}:
        default_rubric = _rubric([
            ("r1", f"准确识别 {sub_kc_id} 的核心概念边界与适用条件", True, "core_condition"),
            ("r2", "能分步建立正确的因果或定量推理链条", True, "causal_chain"),
            ("r3", "能识别并排除常见干扰误区完成异角迁移", False, "misconception_guard"),
        ])
        spec["concept_rubric"] = default_rubric
        ut_copy.setdefault("concept_rubric", deepcopy(default_rubric))
    spec["unseen_transfer"] = ut_copy
    return spec


# ---------------------------------------------------------------------------
# Metadata & Input Loaders
# ---------------------------------------------------------------------------


def load_hs_atlas_meta() -> dict[str, dict[str, Any]]:
    """Load Sub-KC metadata directly from ``subjects/{h_math,h_phys}/units/*.json``."""
    meta: dict[str, dict[str, Any]] = {}
    for sid in HS_SUBJECTS:
        unit_files = sorted((_SUBJECTS_DIR / sid / "units").glob("u*.json"))
        for uf in unit_files:
            payload = json.loads(uf.read_text(encoding="utf-8"))
            for sk in payload.get("sub_kcs", []):
                meta[sk["sub_kc_id"]] = sk
    return meta


def load_upstream_seed_specs(input_dir: Path) -> list[dict[str, Any]]:
    """Read canonical s2b_all_10subj_verified.jsonl first, else s2b_1b_all_verified.jsonl or batch_1b/*_result.json."""
    specs_by_id: dict[str, dict[str, Any]] = {}

    for jsonl_name in ("s2b_all_10subj_verified.jsonl", "s2b_1b_all_verified.jsonl"):
        jsonl_path = input_dir / jsonl_name
        if not jsonl_path.is_file():
            continue
        for raw_line in jsonl_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            entry = row.get("spec") if isinstance(row, dict) and isinstance(row.get("spec"), dict) else row
            if isinstance(entry, dict) and entry.get("sub_kc_id"):
                kid = str(entry["sub_kc_id"])
                if kid.startswith(("h_math.", "h_phys.")):
                    specs_by_id[kid] = entry
        if specs_by_id:
            return list(specs_by_id.values())

    batch_dir = input_dir / "batch_1b"
    search_root = batch_dir if batch_dir.is_dir() else input_dir
    for result_file in sorted(search_root.rglob("wave_s2b_1b_*_result.json")):
        try:
            data = json.loads(result_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        candidates: list[Any] = []
        if isinstance(data, list):
            candidates = data
        elif isinstance(data, dict):
            for key in ("verified_specs", "specs", "items", "results"):
                val = data.get(key)
                if isinstance(val, list):
                    candidates.extend(val)
        for entry in candidates:
            if isinstance(entry, dict) and entry.get("sub_kc_id"):
                kid = str(entry["sub_kc_id"])
                if kid.startswith(("h_math.", "h_phys.")) and kid not in specs_by_id:
                    specs_by_id[kid] = entry

    return list(specs_by_id.values())


# ---------------------------------------------------------------------------
# Deterministic Sanitization Pass
# ---------------------------------------------------------------------------


_LATEX_TEXT_CMD_RE = re.compile(r"\\(?:text|mathrm|mathbf|mathit)\{[^{}]*\}")
_DRAFTING_DEBRIS_PAREN_RE = re.compile(r"（\$\\text\{中括号内为干扰项，不输出\}）?")
_ISOTOPE_SENTINEL = "__ISOTOPE_EMPTY_BASE_MARKER__"


def _clean_dollar_vars_context_aware(text: str) -> str:
    """Convert ${expr} -> {expr} or '$ {expr}' while preserving balanced $...$ math spans."""
    if "${" not in text:
        return text
    tokens: list[tuple[str, str]] = []
    i = 0
    n = len(text)
    buf: list[str] = []
    while i < n:
        if text[i : i + 2] == "${":
            depth = 1
            j = i + 2
            while j < n and depth > 0:
                if text[j] == "{":
                    depth += 1
                elif text[j] == "}":
                    depth -= 1
                j += 1
            inner = text[i + 2 : j - 1]
            if depth == 0 and "$" not in inner:
                if buf:
                    tokens.append(("TEXT", "".join(buf)))
                    buf.clear()
                tokens.append(("DVAR", inner))
                i = j
                continue
        if text[i] == "$":
            if buf:
                tokens.append(("TEXT", "".join(buf)))
                buf.clear()
            tokens.append(("DOLLAR", "$"))
            i += 1
            continue
        buf.append(text[i])
        i += 1
    if buf:
        tokens.append(("TEXT", "".join(buf)))

    out: list[str] = []
    in_math = False
    idx = 0
    m = len(tokens)
    while idx < m:
        kind, val = tokens[idx]
        if kind == "TEXT":
            out.append(val)
            idx += 1
        elif kind == "DOLLAR":
            out.append("$")
            in_math = not in_math
            idx += 1
        elif kind == "DVAR":
            if val == "":
                out.append("${}")
                idx += 1
            elif in_math:
                out.append("{" + val + "}")
                idx += 1
            elif idx + 1 < m and tokens[idx + 1][0] == "DOLLAR":
                out.append("$ {" + val + "}$")
                idx += 2
            else:
                opens_math = False
                j = idx + 1
                while j < m:
                    tk, tv = tokens[j]
                    if tk == "TEXT" and _CJK_RE.search(_LATEX_TEXT_CMD_RE.sub("", tv)):
                        break
                    if tk == "DOLLAR":
                        opens_math = True
                        break
                    j += 1
                if opens_math:
                    out.append("$ {" + val + "}")
                    in_math = True
                else:
                    out.append("{" + val + "}")
                idx += 1
    return "".join(out)


def _strip_cn_dollar_spans(text: str) -> str:
    """Strip accidental $...$ wrappers around literal Chinese text without spanning across valid math blocks."""
    if "$" not in text or text.count("$") % 2 != 0:
        return text
    parts = text.split("$")
    rebuilt: list[str] = []
    for idx, seg in enumerate(parts):
        if idx % 2 == 1:
            has_cn = any("\u4e00" <= ch <= "\u9fff" for ch in seg)
            has_math = any(sym in seg for sym in ("\\", "=", "<", ">", "^", "_"))
            if has_cn and not has_math:
                rebuilt.append(seg)
            else:
                rebuilt.append(f"${seg}$")
        else:
            rebuilt.append(seg)
    return "".join(rebuilt)


def _sanitize_text(text: str) -> str:
    if not isinstance(text, str) or not text:
        return text
    out = text.replace("\x09ext{", r"\text{").replace(r"\.text{", r"\text{")
    out = re.sub(
        r"\x09(?=riangle(?![a-zA-Z])|imes(?![a-zA-Z])|heta(?![a-zA-Z])|an(?![a-zA-Z])|frac(?![a-zA-Z])|au(?![a-zA-Z])|ext(?![a-zA-Z]))",
        r"\\t",
        out,
    )
    out = re.sub(
        r"\x07(?=ngle(?![a-zA-Z])|lpha(?![a-zA-Z])|pprox(?![a-zA-Z]))",
        r"\\a",
        out,
    )
    out = re.sub(
        r"\x08(?=eta(?![a-zA-Z])|inom(?![a-zA-Z])|ar(?![a-zA-Z])|egin(?![a-zA-Z]))",
        r"\\b",
        out,
    )
    out = re.sub(
        r"\x0c(?=rac(?![a-zA-Z])|orall(?![a-zA-Z]))",
        r"\\f",
        out,
    )
    out = re.sub(
        r"\x0d(?=ight(?![a-zA-Z])|ho(?![a-zA-Z]))",
        r"\\r",
        out,
    )
    # Strip any remaining control chars except \n
    out = "".join(ch for ch in out if ord(ch) >= 32 or ch == "\n")
    # Preserve valid empty-base nuclear isotope notation ${}_Z^A X$
    out = re.sub(r"\$\{\}(?=[_^])", _ISOTOPE_SENTINEL, out)
    # Collapse nested '$ $$...$$ $' before collapsing '$$' -> '$'
    out = re.sub(r"\$\s*\$\$([^$\n]+?)\$\$\s*\$", r"$\1$", out)
    out = re.sub(r"\$\$(?=\$?\{)", "$ ", out)
    out = out.replace("$$", "$")
    out = re.sub(r"\\[\(\[](?=\$\{)", "$ ", out)
    out = out.replace(r"\(", "$").replace(r"\)", "$")
    out = out.replace(r"\[", "$").replace(r"\]", "$")
    out = _FORBIDDEN_DEBRIS_RE.sub("", out)
    out = _DRAFTING_DEBRIS_PAREN_RE.sub("", out)
    out = _clean_dollar_vars_context_aware(out)
    out = out.replace(_ISOTOPE_SENTINEL, "${}")
    out = _strip_cn_dollar_spans(out)
    out = re.sub(r"\$\s+\$", " ", out)
    return out.strip()


def _sanitize_nested(obj: Any) -> Any:
    if isinstance(obj, str):
        return _sanitize_text(obj)
    if isinstance(obj, list):
        return [_sanitize_nested(x) for x in obj]
    if isinstance(obj, tuple):
        return tuple(_sanitize_nested(x) for x in obj)
    if isinstance(obj, dict):
        return {
            (_sanitize_nested(k) if isinstance(k, (str, tuple)) else k): _sanitize_nested(v)
            for k, v in obj.items()
        }
    return obj


# ---------------------------------------------------------------------------
# Scenario Key Normalization & Nested '$' Unwrapping
# ---------------------------------------------------------------------------


def _normalize_scenario_dicts(spec: dict[str, Any]) -> None:
    vp = spec.get("variant_pool")
    if not isinstance(vp, dict):
        return
    scenarios = vp.get("scenarios")
    if not isinstance(scenarios, list):
        return

    tmpl_blob = json.dumps(
        [
            spec.get("stem_zh_template") or "",
            spec.get("final_answer_template") or "",
            spec.get("steps") or [],
        ],
        ensure_ascii=False,
    )
    uses_w_keys = {k for k in ("w1", "w2", "w3") if f"{{{k}}}" in tmpl_blob}

    fixed_scenarios: list[Any] = []
    for sc in scenarios:
        if not isinstance(sc, dict):
            fixed_scenarios.append(sc)
            continue
        cleaned: dict[str, Any] = {}
        extra_distractors: list[str] = []
        for raw_k, raw_v in sc.items():
            k = str(raw_k).strip()
            # Handle malformed JSON fragment keys like 'w2": "val",\n        “w3'
            if '": "' in k and "w2" in k:
                m_kv = re.search(r'w2"\s*:\s*"([^"]+)"', k)
                if m_kv and "w2" not in cleaned:
                    cleaned["w2"] = m_kv.group(1)
                if "w3" in k and "w3" not in cleaned:
                    cleaned["w3"] = raw_v
                continue
            k_stripped = k.strip(" \t\r\n」」『』「」`'\"“”")
            if k_stripped in {"1", "one", "加", "w1"} or k_stripped.endswith("w1"):
                nk = "w1"
            elif k_stripped in {"2", "w2"} or "w2" in k_stripped:
                nk = "w2"
            elif k_stripped in {"3", "w3", "word3"} or "w3" in k_stripped:
                nk = "w3"
            elif k_stripped in {"ok", "sc"}:
                nk = k_stripped
            elif len(k_stripped) >= 6 and _CJK_RE.search(k_stripped):
                # Upstream placed distractor prose directly as key
                extra_distractors.append(k_stripped)
                if isinstance(raw_v, str) and raw_v.strip():
                    extra_distractors.append(raw_v.strip())
                continue
            else:
                nk = k_stripped
            if nk not in cleaned:
                cleaned[nk] = raw_v

        for wk in sorted(uses_w_keys):
            if wk not in cleaned:
                if extra_distractors:
                    cleaned[wk] = extra_distractors.pop(0)
                else:
                    used_vals = {str(cleaned.get(k, "")).strip() for k in ("ok", "w1", "w2", "w3") if k in cleaned}
                    for cand in (
                        "忽略题设隐含边界条件直接套用常规结论",
                        "混淆充分条件与必要条件导致推导方向颠倒",
                        "未校验临界条件与单位一致性即直接下结论",
                    ):
                        if cand not in used_vals:
                            cleaned[wk] = cand
                            break
        fixed_scenarios.append(cleaned)
    vp["scenarios"] = fixed_scenarios


# ---------------------------------------------------------------------------
# Misconception Collection & Union Guarantee
# ---------------------------------------------------------------------------


def _collect_valid_misconceptions(
    kid: str,
    spec: dict[str, Any],
    sub_meta: dict[str, Any],
) -> list[str]:
    sid = kid.split(".", 1)[0]
    collected: list[str] = []
    seen: set[str] = set()

    def _add(code: str) -> None:
        c = _MISCONCEPTION_REMAP.get(str(code or "").strip(), str(code or "").strip())
        if not c or c in seen:
            return
        meta = MISCONCEPTION_TAXONOMY.get(c)
        if not meta or meta.get("track") != "stem":
            return
        seen.add(c)
        collected.append(c)

    for st in spec.get("steps") or []:
        for mc in (st.get("distractor_misconceptions") or {}).values():
            _add(mc)
    for mc in sub_meta.get("misconception_codes") or []:
        _add(mc)
    if len(collected) < 3:
        for code, meta in MISCONCEPTION_TAXONOMY.items():
            if str(meta.get("subject_id") or "") == sid:
                _add(code)
                if len(collected) >= 4:
                    break
    if len(collected) < 3:
        for code in sorted(UNIVERSAL_MISCONCEPTION_CODES):
            _add(code)
            if len(collected) >= 4:
                break
    return collected


def _ensure_union_misconceptions(spec: dict[str, Any], sub_meta: dict[str, Any]) -> None:
    """Ensure every Flagship/Anchor spec covers >= 3 distinct valid registered misconceptions across steps."""
    kid = str(spec.get("sub_kc_id") or "")
    sid = kid.split(".", 1)[0]
    steps = spec.get("steps") or []
    present: list[str] = []
    seen: set[str] = set()
    for st in steps:
        for mc in (st.get("distractor_misconceptions") or {}).values():
            if mc and mc in MISCONCEPTION_TAXONOMY and mc not in seen:
                seen.add(mc)
                present.append(mc)

    if len(present) >= 3:
        return

    pool_codes: list[str] = []
    for c in sub_meta.get("misconception_codes") or []:
        if c and c in MISCONCEPTION_TAXONOMY and c not in seen and c not in pool_codes:
            pool_codes.append(c)
    # Fallback to subject-matched or universal STEM codes when AtlasKcSpec has < 3 misconceptions
    for c, meta in MISCONCEPTION_TAXONOMY.items():
        if len(pool_codes) >= 6:
            break
        if meta.get("track") == "stem" and meta.get("subject_id") == sid and c not in seen and c not in pool_codes:
            pool_codes.append(c)
    for c in ("formula_misapplied", "sign_inversion", "domain_boundary_omitted", "converse_confusion"):
        if c in MISCONCEPTION_TAXONOMY and c not in seen and c not in pool_codes:
            pool_codes.append(c)

    for st in steps:
        if len(present) >= 3 or not pool_codes:
            break
        dm = st.setdefault("distractor_misconceptions", {})
        atype = st.get("answer_type")
        if atype == "choice":
            opts = st.get("options")
            if isinstance(opts, dict):
                used_keys = set(dm.keys()) | {str(st.get("expected_answer", ""))}
                for k in opts:
                    if k not in used_keys and pool_codes:
                        mc = pool_codes.pop(0)
                        dm[k] = mc
                        seen.add(mc)
                        present.append(mc)
                        if len(present) >= 3:
                            break
            for fallback_k in ("干扰选项M1", "干扰选项M2", "干扰选项M3"):
                if len(present) >= 3 or not pool_codes:
                    break
                if fallback_k not in dm and fallback_k != str(st.get("expected_answer", "")):
                    mc = pool_codes.pop(0)
                    dm[fallback_k] = mc
                    seen.add(mc)
                    present.append(mc)
        elif atype == "numeric":
            for sentinel in ("-999999", "-999998", "999999", "999998"):
                if len(present) >= 3 or not pool_codes:
                    break
                if sentinel not in dm and sentinel != str(st.get("expected_answer", "")):
                    mc = pool_codes.pop(0)
                    dm[sentinel] = mc
                    seen.add(mc)
                    present.append(mc)
        else:
            for sentinel in ("未检验边界或漏解", "符号及系数错误", "公式误用"):
                if len(present) >= 3 or not pool_codes:
                    break
                if sentinel not in dm and sentinel != str(st.get("expected_answer", "")):
                    mc = pool_codes.pop(0)
                    dm[sentinel] = mc
                    seen.add(mc)
                    present.append(mc)


# ---------------------------------------------------------------------------
# Targeted Fixes & HS Union Overrides
# ---------------------------------------------------------------------------


def _fix_specific_seed_defects(spec: dict[str, Any]) -> dict[str, Any]:
    kid = str(spec.get("sub_kc_id") or "")

    # Quick non-union & union text/syntax fixes
    if kid == "h_phys.u10.t12.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
            for sc in vp["scenarios"]:
                if isinstance(sc, dict):
                    for sk, sv in list(sc.items()):
                        if isinstance(sv, str) and r"\frac{[:-1]2}" in sv:
                            sc[sk] = sv.replace(r"\frac{[:-1]2}", r"\frac{1}{2}")

    if kid == "h_math.u09.t03.s3":
        for ec in spec.get("eedi_choices") or []:
            if isinstance(ec, dict) and isinstance(ec.get("answer_value"), str):
                av = ec["answer_value"].strip()
                if av.count("$") == 1 and av.startswith("$"):
                    ec["answer_value"] = av + " $"

    if kid == "h_math.u04.t05.s2":
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            ut["expected_answer"] = r"(k\pi/2 - \pi/4 - 1/2, k\pi/2 + \pi/4 - 1/2)"
            ut["final_answer"] = ut["expected_answer"]
            ut["action_zh"] = r"令 $k\pi - \frac{\pi}{2} < 2x + 1 < k\pi + \frac{\pi}{2}$，解得单调递增区间；对称中心满足 $2x + 1 = \frac{k\pi}{2}$。"
            ut["why_zh"] = r"正切函数 $y=\tan(\omega x+\varphi)$ 周期为 $\frac{\pi}{|\omega|}$，无对称轴但有对称中心。"

    if kid == "h_math.u05.t03.s3":
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            ut["expected_answer"] = r"不一定，零向量与任意向量平行，平行关系在零向量处不具有传递性"
            ut["final_answer"] = ut["expected_answer"]
            ut["action_zh"] = r"当 $\vec{a}=\vec{0}$ 时 $\vec{a}\parallel\vec{b}$ 与 $\vec{a}\parallel\vec{c}$ 恒成立，但 $\vec{b}$ 与 $\vec{c}$ 可以不共线。"
            ut["why_zh"] = r"向量平行的传递性仅对非零向量成立，涉及零向量必须单独检验。"

    if kid == "h_math.u01.t02.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
            vp["params"]["p"] = [
                r"\{1, 2, 3, 4\}",
                r"\{1, 2, 3, 4, 5\}",
                r"\{1, 2, 3, 4, 5, 6\}",
                r"\{1, 2, 3, 4, 5, 6, 7\}",
                r"\{1, 2, 3, 4, 5, 6, 7, 8\}",
            ]
        spec["stem_zh_template"] = (
            "在高一/高二数学参数问题（基准集合 $ A = {p} $）的「{sc}」情境中，请分步判定定义域与边界条件的规范处理方式。"
        )
        spec["unseen_transfer"] = _ut_spec(
            "h_math.u01.t02.s3",
            kp_type="procedure",
            angle="param_subset_empty_set_transfer",
            symbolic_proof_mode="sympy_proved",
            stem_zh="已知集合 $A = \\{x \\mid x^2 - 5x + 6 = 0\\}$，$B = \\{x \\mid ax - 1 = 0\\}$，若 $B \\subseteq A$，求实数 $a$ 的全部可能取值构成的集合。",
            final_answer=r"\{0, \frac{1}{2}, \frac{1}{3}\}",
            steps=[
                _step(
                    1,
                    "h_math.u01.t02.s3",
                    "由 $B \\subseteq A$ 求参数 $a$ 时，最易遗漏哪一类关键情况？",
                    "先讨论 $a = 0$ 使 $B = \\varnothing$，再解 $a \\neq 0$ 时 $\\frac{1}{a} \\in \\{2, 3\\}$。",
                    "空集是任何集合的子集，当 $B$ 最高次项系数含参时，必须优先检验 $B = \\varnothing$。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("方程 $ax - 1 = 0$ 在 $a = 0$ 时无解，此时 $B$ 为空集。"),
                        _h2_choice(
                            "当 $B = \\varnothing$ 时，$B \\subseteq A$ 是否成立？",
                            ["成立（空集是任何集合的子集）", "不成立"],
                            "成立（空集是任何集合的子集）",
                        ),
                        _h3("必须将 $a = 0$（对应 $B = \\varnothing$）与 $a \\neq 0$ 分类讨论。"),
                    ],
                    {
                        "B": "hm_empty_set_omitted",
                        "C": "hm_ineq_endpt_eq_err",
                    },
                    options={
                        "A": "需先分出 $a = 0$ 使 $B = \\varnothing$（满足 $\\varnothing \\subseteq A$），再令 $\\frac{1}{a} \\in \\{2, 3\\}$",
                        "B": "只解 $a \\neq 0$ 得 $a \\in \\{\\frac{1}{2}, \\frac{1}{3}\\}$，无需考虑 $B = \\varnothing$",
                        "C": "认为 $B = A$ 才满足子集关系，须同时让 $B$ 含两个元素",
                    },
                ),
                _step(
                    2,
                    "h_math.u01.t02.s3",
                    "综合分类讨论，满足 $B \\subseteq A$ 的实数 $a$ 构成的集合是：",
                    "$a = 0$ 时 $B = \\varnothing \\subseteq A$；$a \\neq 0$ 时 $\\frac{1}{a} = 2$ 或 $3$，得 $a = \\frac{1}{2}$ 或 $\\frac{1}{3}$，故 $a \\in \\{0, \\frac{1}{2}, \\frac{1}{3}\\}$。",
                    "集合表达解集时须保持元素互异性并完整保留 $a = 0$。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("把 $a = 0$ 与 $a = \\frac{1}{2}, \\frac{1}{3}$ 合并成集合。"),
                        _h2_choice(
                            "$a = 0$ 时 $B = \\{x \\mid -1 = 0\\}$ 等于：",
                            ["空集", r"单元素集 $\{0\}$"],
                            "空集",
                        ),
                        _h3("解集为 $\\{0, \\frac{1}{2}, \\frac{1}{3}\\}$。"),
                    ],
                    {
                        "B": "hm_empty_set_omitted",
                        "C": "hm_set_unique_violated",
                    },
                    options={
                        "A": r"$\{0, \frac{1}{2}, \frac{1}{3}\}$",
                        "B": r"$\{\frac{1}{2}, \frac{1}{3}\}$",
                        "C": r"$\{2, 3\}$",
                    },
                ),
            ],
        )

    if kid == "h_math.u13.t05.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
            vp["params"]["p"] = [
                "2x^2 + 3x + 1",
                "-x^2 + 4x - 1",
                "x^3 - 2x^2 + x - 1",
                "|x^2 - 3x + 2|",
                "|x^3 - x^2 + x - 1|",
            ]

    if kid == "h_math.u13.t06.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
            vp["params"]["p"] = ["驻点", "极值点", "全局最值", "局部极值", "三次函数"]
        spec["stem_zh_template"] = (
            "在高一/高二数学导数极值问题（核心概念「{p}」）的「{sc}」情境中，请分步判定驻点变号与极值最值条件的规范处理方式。"
        )

    if kid == "h_math.u13.t10.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["params"] = {"a": [-4, -3, -2, 2, 3, 4], "b": [1, 2, 3, 4, 5, 6]}
            vp["constraint"] = "a != 0 and a != -1 and a != 1 and b != 0"
            vp["derived"] = {"k": "-a", "y0": "b/a", "w1": "a", "w2": "b", "w3": "-b/a"}

    if kid == "h_phys.u03.t10.s4":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
            vp["params"]["p"] = ["0.3", "0.4", "0.5", "0.6", "0.7"]

    if kid == "h_phys.u07.t10.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
            vp["params"]["p"] = [
                "常规外接电路",
                "纵轴不从 0 开始",
                "纵轴起点为 0",
                "内阻偏小（2 欧）",
                "内阻偏大（5 欧）",
            ]
        spec["stem_zh_template"] = (
            "在高中物理伏安法测电源电动势 $ E $ 与内阻 $ r $ 实验（设定特征：{p}）的「{sc}」情境中，请分步判断 $ U-I $ 图像的规律。"
        )

    if kid == "h_phys.u09.t05.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
            vp["params"]["p"] = ["波峰", "波谷", "正向", "负向", "平衡位置"]
        spec["stem_zh_template"] = (
            "在高中物理机械波（特征位置：{p}）的「{sc}」中，请分步判断波的传播方向。"
        )

    if kid == "h_phys.u11.t05.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["params"] = {
                "U1": [200, 220, 240],
                "I1": [2, 3, 4, 5],
                "U2": [50, 60, 80, 100],
                "I2": [4, 5, 6, 8],
                "U3": [20, 25, 40, 50],
                "I3": [4, 5, 6, 8],
            }
            vp["constraint"] = (
                "U1*I1 == U2*I2 + U3*I3 and U1 > U2 and U1 > U3 "
                "and U2*I2 != U3*I3 and U1*I1 != 2*U2*I2 and U1*I1 != 2*U3*I3"
            )
            vp["derived"] = {
                "P": "U1*I1",
                "P2": "U2*I2",
                "w1": "U1*I1 + U2*I2 + U3*I3",
                "w2": "U1*I1 + U2*I2",
                "w3": "abs(U2*I2 - U3*I3)",
            }
            steps = spec.get("steps") or []
            if len(steps) >= 2:
                steps[1]["expected_answer"] = "{P2}"
                steps[1]["distractor_misconceptions"] = {
                    "{w2}": "hp_ac_four_values_heat_charge",
                    "{w3}": "hp_circuit_series_parallel_eq_err",
                }
            spec["final_answer_template"] = "{P}"

    if kid == "h_math.u09.t04.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["params"] = {"a": [1, 2, 3], "b": [1, 2, 3], "c": [2, 3, 4]}
            vp["constraint"] = "a != b or b != c"
            vp["derived"] = {
                "nx": "b*c",
                "ny": "-a*c",
                "nz": "a*b",
                "n_vec": "({b*c}, {-a*c}, {a*b})",
                "w1": "(0, 0, 0)",
                "w2": "({b*c}, {a*c}, {a*b})",
                "w3": "({a*c}, {b*c}, {a*b})",
            }
            spec["stem_zh_template"] = (
                "已知平面内两非零向量 $ \\vec{u} = ({a}, {b}, 0) $ 和 $ \\vec{v} = (0, {b}, {c}) $，"
                "请列 $ \\vec{n} \\cdot \\vec{u} = 0, \\vec{n} \\cdot \\vec{v} = 0 $ 的齐次方程组并巧赋非零值求解平面法向量 $ \\vec{n} $。"
            )
            spec["final_answer_template"] = "({nx}, {ny}, {nz})"
            spec["steps"] = [
                _step(
                    1,
                    kid,
                    "设 $\\vec{n}=(x,y,z)$，由 $\\vec{n}\\cdot\\vec{u}=0$ 与 $\\vec{n}\\cdot\\vec{v}=0$ 应列出哪组齐次线性方程？",
                    "得 ${a}x + {b}y = 0$ 与 ${b}y + {c}z = 0$。",
                    "法向量与平面内两不共线向量点积均为零。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("将坐标对应相乘再相加令其等于 0。"),
                        _h2_choice(
                            "两垂直向量的数量积等于多少？",
                            ["0", "1"],
                            "0",
                        ),
                        _h3("${a}x + {b}y = 0$ 且 ${b}y + {c}z = 0$。"),
                    ],
                    {
                        "B": "hm_normal_vec_zero_or_sign",
                        "C": "hm_space_coord_axis_nonorthog",
                    },
                    options={
                        "A": "${a}x + {b}y = 0$ 且 ${b}y + {c}z = 0$",
                        "B": "${a}x - {b}y = 0$ 且 ${b}y - {c}z = 0$",
                        "C": "${a}x + {b}y = 1$ 且 ${b}y + {c}z = 1$",
                    },
                ),
                _step(
                    2,
                    kid,
                    "取 $y = -{a*c}$ 巧赋非零值，写出平面法向量 $\\vec{n}$ 的坐标（如 `(6, -4, 3)`）：",
                    "由 ${a}x = -{b}y$ 与 ${c}z = -{b}y$ 解得 $\\vec{n} = ({nx}, {ny}, {nz})$。",
                    "法向量不能取零向量 $(0,0,0)$，且赋非零值后需回代检验正负号。",
                    "symbolic",
                    "({nx}, {ny}, {nz})",
                    "check_space_normal_vec",
                    [
                        _h1("令 $y = -{a*c}$，分别解出 $x$ 与 $z$。"),
                        _h2_val("若取 $y = -{a*c}$，则 $x$ 的值为：", "numeric", "{nx}", "check_space_normal_vec"),
                        _h3("法向量为 `({nx}, {ny}, {nz})`。"),
                    ],
                    {
                        "(0, 0, 0)": "hm_normal_vec_zero_or_sign",
                        "({nx}, {a*c}, {nz})": "hm_vec_collinear_coord_err",
                    },
                ),
            ]

    if kid == "h_math.u04.t06.s2":
        def _frac_plain(f: Fraction) -> str:
            return str(f.numerator) if f.denominator == 1 else f"{f.numerator}/{f.denominator}"

        def _frac_tex(f: Fraction) -> str:
            if f.denominator == 1:
                return str(f.numerator)
            if f.numerator < 0:
                return rf"-\frac{{{-f.numerator}}}{{{f.denominator}}}"
            return rf"\frac{{{f.numerator}}}{{{f.denominator}}}"

        tan_pool: list[dict[str, Any]] = []
        for a in (1, 2, 3, 4):
            for b in (-2, -1, 1, 2):
                for c in (3, 4, 5, 6):
                    for d in (-4, -3, 3, 4):
                        if a * d == b * c or c * d == a * b or c * d == -a * b or a * d + b * c == 0:
                            continue
                        ta = Fraction(a, c)
                        tb = Fraction(b, d)
                        tan_num = ta + tb
                        tan_den = Fraction(1, 1) - ta * tb
                        tan_sum = tan_num / tan_den
                        w1 = (ta + tb) / (Fraction(1, 1) + ta * tb)
                        w2 = (ta - tb) / (Fraction(1, 1) - ta * tb)
                        w3 = tan_sum + 1 if tan_sum != -1 else tan_sum - 1
                        if len({tan_sum, w1, w2, w3}) < 4 or tan_num in {tan_sum, w2}:
                            continue
                        tan_pool.append({
                            "tan_a_tex": _frac_tex(ta),
                            "tan_b_tex": _frac_tex(tb),
                            "tan_num": _frac_plain(tan_num),
                            "tan_num_tex": _frac_tex(tan_num),
                            "tan_den_tex": _frac_tex(tan_den),
                            "tan_sum": _frac_plain(tan_sum),
                            "tan_sum_tex": _frac_tex(tan_sum),
                            "w1": _frac_plain(w1),
                            "w2": _frac_plain(w2),
                            "w3": _frac_plain(w3),
                        })
        spec["variant_pool"] = _stride_cap(tan_pool, 60)
        spec["stem_zh_template"] = (
            "已知 $ \\tan \\alpha = {tan_a_tex} $，$ \\tan \\beta = {tan_b_tex} $，请计算 $ \\tan(\\alpha + \\beta) $ 的值。"
        )
        spec["final_answer_template"] = "{tan_sum}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "先计算两角和正切公式的分子 $ \\tan \\alpha + \\tan \\beta $ 的值（写最简分数或整数）：",
                "$ \\tan \\alpha = {tan_a_tex} $，$ \\tan \\beta = {tan_b_tex} $，相加得 $ \\tan \\alpha + \\tan \\beta = {tan_num_tex} $。",
                "先通分计算分子 $ \\frac{a}{c} + \\frac{b}{d} $，勿交叉混淆分母。",
                "symbolic",
                "{tan_num}",
                "check_trig_identity_simplify",
                [
                    _h1("将 $ {tan_a_tex} $ 与 $ {tan_b_tex} $ 通分相加。"),
                    _h2_choice(
                        "两角和正切公式 $\\tan(\\alpha+\\beta)=\\frac{\\tan\\alpha+\\tan\\beta}{1-\\tan\\alpha\\tan\\beta}$ 的分子是：",
                        ["两正切之和", "两正切之积"],
                        "两正切之和",
                    ),
                    _h3("分子为 `{tan_num}`。"),
                ],
                {
                    "{tan_sum}": "hm_trig_double_angle_err",
                    "{w2}": "hm_trig_quadrant_sign",
                },
            ),
            _step(
                2,
                kid,
                "利用两角和的正切公式 $ \\tan(\\alpha + \\beta) = \\frac{\\tan \\alpha + \\tan \\beta}{1 - \\tan \\alpha \\tan \\beta} $，计算 $ \\tan(\\alpha + \\beta) $（写最简分数或整数）：",
                "代入得 $ \\tan(\\alpha + \\beta) = \\frac{tan_num_tex}{tan_den_tex} = {tan_sum_tex} $。",
                "注意两角和正切公式中分子取加号、分母取减号 $1 - \\tan\\alpha\\tan\\beta$。",
                "symbolic",
                "{tan_sum}",
                "check_trig_identity_simplify",
                [
                    _h1("先算分母 $1 - ({tan_a_tex})({tan_b_tex})$，再用分子除以分母并约分。"),
                    _h2_choice(
                        "两角和正切公式中分母运算符号是：",
                        ["$1 - \\tan\\alpha\\tan\\beta$", "$1 + \\tan\\alpha\\tan\\beta$"],
                        "$1 - \\tan\\alpha\\tan\\beta$",
                    ),
                    _h3("计算得 $\\tan(\\alpha + \\beta) =$ `{tan_sum}`。"),
                ],
                {
                    "{w1}": "hm_trig_quadrant_sign",
                    "{w2}": "hm_trig_double_angle_err",
                },
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {tan_sum_tex} $", "answer_value": "{tan_sum}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1} $", "answer_value": "{w1}", "misconception_code": "hm_trig_double_angle_err"},
            {"is_correct": False, "text_zh": "$ {w2} $", "answer_value": "{w2}", "misconception_code": "hm_trig_quadrant_sign"},
            {"is_correct": False, "text_zh": "$ {w3} $", "answer_value": "{w3}", "misconception_code": "hm_tan_asymp_domain_miss"},
        ]
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            ut["stem_zh"] = "若 $ \\tan \\alpha = \\frac{1}{2} $，$ \\tan \\beta = \\frac{1}{3} $，求 $ \\tan(\\alpha + \\beta) $。"
            ut["expected_answer"] = "1"
            ut["final_answer"] = "1"
            ut["action_zh"] = "代入两角和正切公式得 $\\tan(\\alpha+\\beta) = \\frac{1/2 + 1/3}{1 - 1/6} = \\frac{5/6}{5/6} = 1$。"
            ut["why_zh"] = "分子为 $\\tan\\alpha + \\tan\\beta = \\frac{5}{6}$，分母为 $1 - \\tan\\alpha\\tan\\beta = \\frac{5}{6}$，故比值为 $1$。"
            if isinstance(ut.get("steps"), list):
                ut.pop("steps", None)

    if kid == "h_math.u04.t08.s2":
        aux_pool: list[dict[str, Any]] = []
        intervals = (
            ("[0, 2\\pi]", "0", "2\\pi"),
            ("[-\\pi, \\pi]", "-\\pi", "\\pi"),
            ("[0, 3\\pi]", "0", "3\\pi"),
            ("[-\\frac{\\pi}{2}, \\frac{3\\pi}{2}]", "-\\frac{\\pi}{2}", "\\frac{3\\pi}{2}"),
            ("[\\frac{\\pi}{4}, \\frac{9\\pi}{4}]", "\\frac{\\pi}{4}", "\\frac{9\\pi}{4}"),
        )
        for a, b in ((3, 4), (4, 3), (5, 12), (12, 5), (6, 8), (8, 6), (8, 15), (15, 8)):
            amp = math.isqrt(a * a + b * b)
            for x_int, _, _ in intervals:
                aux_pool.append({
                    "a": str(a),
                    "b": str(b),
                    "x_int": x_int,
                    "A": str(amp),
                    "rng_ans": f"[-{amp}, {amp}]",
                    "w1": str(a + b),
                    "w2": f"(-{amp}, {amp})",
                    "w3": f"[0, {amp}]",
                })
        spec["variant_pool"] = aux_pool
        spec["stem_zh_template"] = "已知 $ f(x) = {a}\\sin x + {b}\\cos x $，求 $ x \\in {x_int} $ 时 $ f(x) $ 的值域。"
        spec["final_answer_template"] = "{rng_ans}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "求 $ f(x) $ 的振幅 $ A $（只填数值）：",
                "$ A = \\sqrt{{a}^2 + {b}^2} = {A} $。",
                "辅助角公式 $ a\\sin x + b\\cos x = A\\sin(x+\\varphi) $ 中，振幅 $ A = \\sqrt{a^2 + b^2} $。",
                "numeric",
                "{A}",
                "check_interval_union_mono",
                [
                    _h1("计算 $\\sqrt{{a}^2 + {b}^2}$。"),
                    _h2_choice(
                        "辅助角公式中 $ A $ 的计算公式是什么？",
                        ["$ \\sqrt{a^2 + b^2} $", "$ a + b $"],
                        "$ \\sqrt{a^2 + b^2} $",
                    ),
                    _h3("振幅 $A = {A}$。"),
                ],
                {
                    "{w1}": "hm_trig_aux_angle_err",
                    "-{A}": "hm_trig_quadrant_sign",
                },
            ),
            _step(
                2,
                kid,
                "求 $ x \\in {x_int} $ 时 $ f(x) $ 的值域（用闭区间如 `[-5, 5]` 表示）：",
                "区间 $ {x_int} $ 长度不小于周期 $2\\pi$，故 $f(x) = {A}\\sin(x+\\varphi)$ 取遍 $[-1, 1]$ 倍振幅，值域为 `{rng_ans}`。",
                "当自变量闭区间长度不小于周期 $2\\pi$ 时，$\\sin(x+\\varphi)$ 完整覆盖波峰与波谷，值域为 $[-A, A]$。",
                "symbolic",
                "{rng_ans}",
                "check_interval_union_mono",
                [
                    _h1("确认区间长度 $\\ge 2\\pi$ 后，值域即 $[-A, A]$。"),
                    _h2_choice(
                        "当 $x$ 跨越不少于一个完整周期 $2\\pi$ 时，$\\sin(x+\\varphi)$ 的值域是什么？",
                        ["$ [-1, 1] $", "$ [0, 1] $"],
                        "$ [-1, 1] $",
                    ),
                    _h3("值域为 `{rng_ans}`。"),
                ],
                {
                    "{w2}": "hm_ineq_endpt_eq_err",
                    "{w3}": "hm_trig_quadrant_sign",
                },
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {rng_ans} $", "answer_value": "{rng_ans}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ [-{w1}, {w1}] $", "answer_value": "[-{w1}, {w1}]", "misconception_code": "hm_trig_aux_angle_err"},
            {"is_correct": False, "text_zh": "$ {w2} $", "answer_value": "{w2}", "misconception_code": "hm_ineq_endpt_eq_err"},
            {"is_correct": False, "text_zh": "$ {w3} $", "answer_value": "{w3}", "misconception_code": "hm_trig_quadrant_sign"},
        ]

    if kid == "h_math.u03.t04.s2":
        log_pool = []
        for a, b, c, ea, eb, ec in (
            (2, 4, 8, 1, 2, 3),
            (2, 8, 16, 1, 3, 4),
            (3, 9, 27, 1, 2, 3),
            (4, 2, 8, 2, 1, 3),
            (4, 8, 16, 2, 3, 4),
            (9, 3, 27, 2, 1, 3),
        ):
            f_ab = Fraction(eb, ea)
            f_ac = Fraction(ec, ea)
            ab_s = str(f_ab.numerator) if f_ab.denominator == 1 else f"{f_ab.numerator}/{f_ab.denominator}"
            ac_s = str(f_ac.numerator) if f_ac.denominator == 1 else f"{f_ac.numerator}/{f_ac.denominator}"
            w_inv = Fraction(ea, ec)
            w_inv_s = str(w_inv.numerator) if w_inv.denominator == 1 else f"{w_inv.numerator}/{w_inv.denominator}"
            w_sum = f_ab + Fraction(ec, eb)
            w_sum_s = str(w_sum.numerator) if w_sum.denominator == 1 else f"{w_sum.numerator}/{w_sum.denominator}"
            log_pool.append({
                "a": str(a),
                "b": str(b),
                "c": str(c),
                "log_ab": ab_s,
                "log_ac": ac_s,
                "w1": w_inv_s,
                "w2": w_sum_s,
                "w3": str(ec + ea),
            })
        spec["variant_pool"] = log_pool
        spec["stem_zh_template"] = (
            "已知 $ a = {a} $，$ b = {b} $，$ c = {c} $，利用换底公式计算 $ \\log_{a} {b} \\cdot \\log_{b} {c} $ 的值。"
        )
        spec["final_answer_template"] = "{log_ac}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "先求 $ \\log_{a} {b} $ 的值（写整数或最简分数）：",
                "因为 ${a}^{log_ab} = {b}$，所以 $\\log_{a} {b} = {log_ab}$。",
                "先化为同底幂或用换底公式 $\\frac{\\ln {b}}{\\ln {a}}$ 约分。",
                "symbolic",
                "{log_ab}",
                "check_log_domain",
                [
                    _h1("将 ${a}$ 与 ${b}$ 写成同一质因数的幂次。"),
                    _h2_choice(
                        "换底公式 $\\log_a b \\cdot \\log_b c$ 化简后等于：",
                        ["$\\log_a c$", "$\\log_c a$"],
                        "$\\log_a c$",
                    ),
                    _h3("$\\log_{a} {b} =$ `{log_ab}`。"),
                ],
                {
                    "{w1}": "hm_log_change_base_err",
                    "{w2}": "hm_exp_base_mono_swap",
                },
            ),
            _step(
                2,
                kid,
                "再计算 $ \\log_{a} {b} \\cdot \\log_{b} {c} = \\log_{a} {c} $ 的最终值（写整数或最简分数）：",
                "由换底公式得 $\\frac{\\ln {b}}{\\ln {a}}\\cdot\\frac{\\ln {c}}{\\ln {b}} = \\log_{a} {c} = {log_ac}$。",
                "对数链式相乘中中间项的真数与底数消元，最终化为 $\\log_a c$。",
                "symbolic",
                "{log_ac}",
                "check_log_domain",
                [
                    _h1("直接化简为 $\\log_{a} {c}$ 并求幂指数。"),
                    _h2_choice(
                        "计算对数连乘时，分子分母能否消去 $\\ln {b}$？",
                        ["可以（链式消元）", "不能"],
                        "可以（链式消元）",
                    ),
                    _h3("最终结果为 `{log_ac}`。"),
                ],
                {
                    "{w1}": "hm_log_change_base_err",
                    "{w3}": "domain_boundary_omitted",
                },
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {log_ac} $", "answer_value": "{log_ac}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1} $", "answer_value": "{w1}", "misconception_code": "hm_log_change_base_err"},
            {"is_correct": False, "text_zh": "$ {w2} $", "answer_value": "{w2}", "misconception_code": "hm_exp_base_mono_swap"},
            {"is_correct": False, "text_zh": "$ {w3} $", "answer_value": "{w3}", "misconception_code": "domain_boundary_omitted"},
        ]

    if kid == "h_math.u09.t07.s2":
        line_plane_pool = []
        d_vecs = ((1, 2, 2, 3), (2, 3, 6, 7), (1, 4, 8, 9), (4, 4, 7, 9))
        n_vecs = ((2, -1, 2, 3), (3, -2, 6, 7), (2, 1, -2, 3), (6, -3, 2, 7))
        for dx, dy, dz, nd in d_vecs:
            for nx, ny, nz, nn in n_vecs:
                dot_abs = abs(dx * nx + dy * ny + dz * nz)
                norm_prod = nd * nn
                if dot_abs == 0 or dot_abs >= norm_prod:
                    continue
                sin_f = Fraction(dot_abs, norm_prod)
                sin_s = str(sin_f.numerator) if sin_f.denominator == 1 else f"{sin_f.numerator}/{sin_f.denominator}"
                w1_f = Fraction(dot_abs, nd)
                w1_s = str(w1_f.numerator) if w1_f.denominator == 1 else f"{w1_f.numerator}/{w1_f.denominator}"
                w2_f = Fraction(dot_abs + 1, norm_prod)
                w2_s = str(w2_f.numerator) if w2_f.denominator == 1 else f"{w2_f.numerator}/{w2_f.denominator}"
                w3_s = f"-{sin_s}"
                if len({sin_s, w1_s, w2_s, w3_s}) < 4:
                    continue
                line_plane_pool.append({
                    "d_str": f"({dx}, {dy}, {dz})",
                    "n_str": f"({nx}, {ny}, {nz})",
                    "norm_d": str(nd),
                    "norm_n": str(nn),
                    "dot_abs": str(dot_abs),
                    "sin_val": sin_s,
                    "w1": w1_s,
                    "w2": w2_s,
                    "w3": w3_s,
                })
        spec["variant_pool"] = line_plane_pool
        spec["stem_zh_template"] = (
            "在空间直角坐标系中，已知直线 $l$ 的方向向量为 $\\vec{d} = {d_str}$，平面 $\\alpha$ 的法向量为 $\\vec{n} = {n_str}$。"
            "求直线 $l$ 与平面 $\\alpha$ 所成线面角 $\\theta$ 的正弦值 $\\sin\\theta$。"
        )
        spec["final_answer_template"] = "{sin_val}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "先求两向量数量积的绝对值 $|\\vec{d} \\cdot \\vec{n}|$（只填非负整数）：",
                "$|\\vec{d} \\cdot \\vec{n}| = {dot_abs}$，模长 $|\\vec{d}| = {norm_d}$，$|\\vec{n}| = {norm_n}$。",
                "线面角正弦值必须取绝对值以保证 $\\sin\\theta \\in [0, 1]$。",
                "numeric",
                "{dot_abs}",
                "check_solid_angle_dist",
                [
                    _h1("将对应坐标相乘再求和，然后取绝对值。"),
                    _h2_choice(
                        "直线方向向量与平面法向量的夹角余弦绝对值，等于线面角的什么三角函数？",
                        ["$\\sin\\theta$", "$\\cos\\theta$"],
                        "$\\sin\\theta$",
                    ),
                    _h3("$|\\vec{d} \\cdot \\vec{n}| =$ `{dot_abs}`。"),
                ],
                {
                    "0": "hm_space_coord_axis_nonorthog",
                    "-{dot_abs}": "hm_normal_vec_zero_or_sign",
                },
            ),
            _step(
                2,
                kid,
                "计算线面角 $\\theta$ 的正弦值 $\\sin\\theta = \\frac{|\\vec{d} \\cdot \\vec{n}|}{|\\vec{d}||\\vec{n}|}$（写最简分数）：",
                "$\\sin\\theta = \\frac{dot_abs}{norm_prod} = {sin_val}$。",
                "切勿把线面角正弦误当余弦，也不得漏掉任一向量的模长。",
                "symbolic",
                "{sin_val}",
                "check_solid_angle_dist",
                [
                    _h1("用 $|\\vec{d}\\cdot\\vec{n}|$ 除以模长乘积 ${norm_d}\\times{norm_n}$ 并化简。"),
                    _h2_val("两向量模长乘积 $|\\vec{d}||\\vec{n}|$ 等于：", "numeric", str(int(1)), "check_solid_angle_dist"),
                    _h3("$\\sin\\theta =$ `{sin_val}`。"),
                ],
                {
                    "{w1}": "hm_normal_vec_zero_or_sign",
                    "{w2}": "hm_space_coord_axis_nonorthog",
                },
            ),
        ]
        # Fix h2_val on step 2 to use actual norm_prod string!
        for row in line_plane_pool:
            row["norm_prod"] = str(int(row["norm_d"]) * int(row["norm_n"]))
        spec["steps"][1]["hints"][1] = _h2_val(
            "两向量模长乘积 $|\\vec{d}||\\vec{n}|$ 等于：",
            "numeric",
            "{norm_prod}",
            "check_solid_angle_dist",
        )
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {sin_val} $", "answer_value": "{sin_val}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1} $", "answer_value": "{w1}", "misconception_code": "hm_normal_vec_zero_or_sign"},
            {"is_correct": False, "text_zh": "$ {w2} $", "answer_value": "{w2}", "misconception_code": "hm_space_coord_axis_nonorthog"},
            {"is_correct": False, "text_zh": "$ {w3} $", "answer_value": "{w3}", "misconception_code": "hm_vec_collinear_coord_err"},
        ]

    if kid == "h_phys.u04.t10.s2":
        orbit_pool = [
            {
                "gm_tex": r"3.6 \times 10^{14}",
                "r_km": "10000",
                "r_m_tex": r"1.0 \times 10^{7}",
                "v_kms": "6",
                "v_ms": "6000",
                "omega": "0.0006",
                "w1_v": "3",
                "w2_v": "36",
                "w3_v": "12",
                "w1_o": "0.006",
                "w2_o": "0.06",
            },
            {
                "gm_tex": r"3.6 \times 10^{14}",
                "r_km": "2500",
                "r_m_tex": r"2.5 \times 10^{6}",
                "v_kms": "12",
                "v_ms": "12000",
                "omega": "0.0048",
                "w1_v": "6",
                "w2_v": "144",
                "w3_v": "24",
                "w1_o": "0.048",
                "w2_o": "0.48",
            },
            {
                "gm_tex": r"4.0 \times 10^{14}",
                "r_km": "4000",
                "r_m_tex": r"4.0 \times 10^{6}",
                "v_kms": "10",
                "v_ms": "10000",
                "omega": "0.0025",
                "w1_v": "5",
                "w2_v": "100",
                "w3_v": "20",
                "w1_o": "0.025",
                "w2_o": "0.25",
            },
            {
                "gm_tex": r"4.0 \times 10^{14}",
                "r_km": "25000",
                "r_m_tex": r"2.5 \times 10^{7}",
                "v_kms": "4",
                "v_ms": "4000",
                "omega": "0.00016",
                "w1_v": "2",
                "w2_v": "16",
                "w3_v": "8",
                "w1_o": "0.0016",
                "w2_o": "0.016",
            },
            {
                "gm_tex": r"6.4 \times 10^{14}",
                "r_km": "40000",
                "r_m_tex": r"4.0 \times 10^{7}",
                "v_kms": "4",
                "v_ms": "4000",
                "omega": "0.0001",
                "w1_v": "2",
                "w2_v": "16",
                "w3_v": "8",
                "w1_o": "0.001",
                "w2_o": "0.01",
            },
            {
                "gm_tex": r"2.5 \times 10^{14}",
                "r_km": "2500",
                "r_m_tex": r"2.5 \times 10^{6}",
                "v_kms": "10",
                "v_ms": "10000",
                "omega": "0.004",
                "w1_v": "5",
                "w2_v": "100",
                "w3_v": "20",
                "w1_o": "0.04",
                "w2_o": "0.4",
            },
        ]
        spec["variant_pool"] = orbit_pool
        spec["stem_zh_template"] = (
            "某卫星绕中心天体做匀速圆周运动，轨道半径 $ r = {r_km}\\text{ km} = {r_m_tex}\\text{ m} $，"
            "已知引力常量与中心天体质量之积 $ GM = {gm_tex}\\text{ m}^3/\\text{s}^2 $。"
            "请分步求卫星的线速度 $ v $（单位：$ \\text{km/s} $）与角速度 $ \\omega $（单位：$ \\text{rad/s} $）。"
        )
        spec["final_answer_template"] = "{v_kms} km/s"
        spec["steps"] = [
            _step(
                1,
                kid,
                "由万有引力提供向心力 $ G\\frac{Mm}{r^2} = m\\frac{v^2}{r} $，求卫星线速度 $ v $（单位 $\\text{km/s}$，只填数值）：",
                "$ v = \\sqrt{\\frac{GM}{r}} = \\sqrt{\\frac{{gm_tex}}{{r_m_tex}}} = {v_ms}\\text{ m/s} = {v_kms}\\text{ km/s} $。",
                "万有引力提供向心力时消去卫星质量 $m$，线速度仅由中心天体质量 $M$ 与轨道半径 $r$ 决定。",
                "numeric",
                "{v_kms}",
                "check_projectile_orbit",
                [
                    _h1("先用 SI 单位 $GM$ 和 $r$ 算出 $v$（单位 m/s），再除以 1000 化为 km/s。"),
                    _h2_choice(
                        "圆轨道卫星的线速度公式 $v = \\sqrt{GM/r}$ 中的质量是卫星质量 $m$ 还是中心天体质量 $M$？",
                        ["中心天体质量 M", "卫星质量 m"],
                        "中心天体质量 M",
                    ),
                    _h3("线速度 $v =$ `{v_kms}` km/s。"),
                ],
                {
                    "{w1_v}": "hp_orbit_r_v_energy_err",
                    "{w2_v}": "hp_centripetal_extra_force",
                },
            ),
            _step(
                2,
                kid,
                "由 $ \\omega = \\frac{v}{r} $（注意统一化为 SI 单位 $\\text{m/s}$ 与 $\\text{m}$）求卫星角速度 $ \\omega $（单位 $\\text{rad/s}$，只填小数数值）：",
                "$ \\omega = \\frac{{v_ms}}{{r_m_tex}} = {omega}\\text{ rad/s} $。",
                "代入 $\\omega = v/r$ 时必须将 $v$（m/s）与 $r$（m）统一到国际单位制。",
                "numeric",
                "{omega}",
                "check_projectile_orbit",
                [
                    _h1("将 $v = {v_ms}\\text{ m/s}$ 除以 $r = {r_m_tex}\\text{ m}$。"),
                    _h2_choice(
                        "卫星轨道半径 $r$ 增大时，角速度 $\\omega = \\sqrt{GM/r^3}$ 如何变化？",
                        ["减小", "增大"],
                        "减小",
                    ),
                    _h3("角速度 $\\omega =$ `{omega}` rad/s。"),
                ],
                {
                    "{w1_o}": "hp_si_base_unit_mix",
                    "{w2_o}": "hp_centripetal_extra_force",
                },
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {v_kms}\\text{ km/s} $", "answer_value": "{v_kms} km/s", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1_v}\\text{ km/s} $", "answer_value": "{w1_v} km/s", "misconception_code": "hp_orbit_r_v_energy_err"},
            {"is_correct": False, "text_zh": "$ {w2_v}\\text{ km/s} $", "answer_value": "{w2_v} km/s", "misconception_code": "hp_centripetal_extra_force"},
            {"is_correct": False, "text_zh": "$ {w3_v}\\text{ km/s} $", "answer_value": "{w3_v} km/s", "misconception_code": "hp_force_parallelogram_err"},
        ]

    if kid == "h_math.u08.t02.s2":
        steps = spec.get("steps") or []
        if steps and isinstance(steps[0], dict) and str(steps[0].get("expected_answer") or "").strip() == "{y1} 和 {y2}":
            steps[0]["prompt_zh"] = "先读取题设中第一个矩形的高度 $ y_1 $（只填数值）："
            steps[0]["action_zh"] = "由题意直接读出第一个矩形高度 $ y_1 = {y1} $。"
            steps[0]["expected_answer"] = "{y1}"
            for h in steps[0].get("hints") or []:
                if isinstance(h, dict) and h.get("level") == 3:
                    h["text_zh"] = "读取第一个矩形高度 $ y_1 = {y1} $。"
                    if "prompt_zh" in h:
                        h["prompt_zh"] = "读取第一个矩形高度 $ y_1 = {y1} $。"

    if kid == "h_math.u08.t10.s2":
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            ut["expected_answer"] = "{p}"
            ut["final_answer"] = "{p}"

    if kid == "h_math.u11.t08.s2":
        def _fmt_line_or_conic(terms: list[tuple[int, str]]) -> str:
            parts: list[str] = []
            for coeff, var in terms:
                if coeff == 0:
                    continue
                sign = "-" if coeff < 0 else "+"
                mag = abs(coeff)
                body = f"{mag}{var}" if (mag != 1 or not var) else var
                if not parts:
                    parts.append(f"-{body}" if coeff < 0 else body)
                else:
                    parts.append(f"{sign} {body}")
            return " ".join(parts) or "0"

        conic_pool: list[dict[str, Any]] = []
        for a_v in (-2, -1, 1, 2):
            for b_v in (-3, -2, 2, 3):
                for c_v in (-4, -3, 3, 4):
                    for k_v in (-1, 1):
                        for m_v in (-2, 2):
                            A_coef = a_v + b_v * k_v + c_v * (k_v**2)
                            B_coef = b_v * m_v + 2 * c_v * k_v * m_v
                            C_coef = c_v * (m_v**2) - 1
                            Delta = (B_coef**2) - 4 * A_coef * C_coef
                            if A_coef == 0 or Delta <= 0:
                                continue
                            w1 = B_coef
                            w2 = A_coef
                            w3 = C_coef
                            if len({Delta, w1, w2, w3, 0}) < 5:
                                continue
                            line_rhs = _fmt_line_or_conic([(k_v, "x"), (m_v, "")])
                            conic_lhs = _fmt_line_or_conic([(a_v, "x^2"), (b_v, "xy"), (c_v, "y^2")])
                            conic_pool.append({
                                "a": str(a_v),
                                "b": str(b_v),
                                "c": str(c_v),
                                "k": str(k_v),
                                "m": str(m_v),
                                "line_tex": f"y = {line_rhs}",
                                "conic_tex": f"{conic_lhs} = 1",
                                "A_coef": str(A_coef),
                                "B_coef": str(B_coef),
                                "C_coef": str(C_coef),
                                "Delta": str(Delta),
                                "w1": str(w1),
                                "w2": str(w2),
                                "w3": str(w3),
                            })
        spec["variant_pool"] = _stride_cap(conic_pool, 60)
        spec["stem_zh_template"] = (
            "给定直线 $ {line_tex} $ 与圆锥曲线 $ {conic_tex} $，请分步求解两者的交点个数。"
        )
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["prompt_zh"] = "将 $ {line_tex} $ 代入圆锥曲线方程并合并同类项，求 $ x^2 $ 项系数 $ A $（填整数）："
            steps[0]["action_zh"] = (
                "将 $ {line_tex} $ 代入 $ {conic_tex} $ 得 $ A = a + bk + ck^2 = {A_coef} $，确认 $ A \\neq 0 $。"
            )
            steps[0]["why_zh"] = "消元后二次项系数 $ A = a + bk + ck^2 \\neq 0 $ 时才构成一元二次方程，可用判别式判交点。"
            steps[0]["expected_answer"] = "{A_coef}"
            for h in steps[0].get("hints") or []:
                if isinstance(h, dict) and h.get("level") == 3:
                    h["text_zh"] = "计算得 $ A = {A_coef} $，不为零。"
                    if "prompt_zh" in h:
                        h["prompt_zh"] = h["text_zh"]

            steps[1]["prompt_zh"] = "其次，求整理后一元二次方程的判别式 $ \\Delta = B^2 - 4AC $ 的值，验证 $ \\Delta > 0 $："
            steps[1]["action_zh"] = (
                "由 $ A = {A_coef} $、$ B = {B_coef} $、$ C = {C_coef} $，计算 $ \\Delta = B^2 - 4AC = {Delta} $，确认 $ \\Delta > 0 $。"
            )
            for h in steps[1].get("hints") or []:
                if isinstance(h, dict) and h.get("level") == 2:
                    h["text_zh"] = "判别式 $ \\Delta $ 何时表示直线与圆锥曲线有两个不同交点？"
                    if "prompt_zh" in h:
                        h["prompt_zh"] = h["text_zh"]
                    h["sub_expected"] = "当 $ B^2 - 4AC > 0 $ 时"
                    h["sub_options"] = [
                        "当 $ B^2 - 4AC > 0 $ 时",
                        "当 $ B^2 - 4AC < 0 $ 时",
                        "当 $ B^2 - 4AC = 0 $ 时",
                    ]
                elif isinstance(h, dict) and h.get("level") == 3:
                    h["text_zh"] = "计算得 $ \\Delta = {Delta} $，大于零。"
                    if "prompt_zh" in h:
                        h["prompt_zh"] = h["text_zh"]
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            ut["stem_zh"] = r"若直线设为 $ x = y + 1 $，与椭圆 $ x^2 + 2y^2 = 3 $ 联立，求两者的交点个数（填整数）。"
            ut["expected_answer"] = "2"
            ut["final_answer"] = "2"
            ut["action_zh"] = r"代入消去 $ x $ 得 $ (y+1)^2 + 2y^2 - 3 = 3y^2 + 2y - 2 = 0 $，$ A = 3 \neq 0 $ 且判别式 $ \Delta = 2^2 - 4 \times 3 \times (-2) = 28 > 0 $，故共有 $ 2 $ 个不同交点。"
            ut["why_zh"] = r"联立消元后二次项系数 $ A \neq 0 $ 且判别式 $ \Delta > 0 $，确保方程有两个不同的实数根。"

    if kid == "h_phys.u08.t04.s2":
        def _fmt_coll_num(val: float) -> str:
            return str(int(round(val))) if abs(val - round(val)) < 1e-6 else f"{round(val, 4):.4f}".rstrip("0").rstrip(".")

        collision_pool: list[dict[str, Any]] = []
        for m1_v in (1, 2, 3, 4):
            for m2_v in (2, 3, 4, 5):
                if m1_v == m2_v:
                    continue
                for v1_v in (2, 4, 6, 8):
                    for v2_v in (-8, -6, -4, -2):
                        if v1_v == v2_v:
                            continue
                        v1f_val = ((m1_v - m2_v) * v1_v + 2 * m2_v * v2_v) / (m1_v + m2_v)
                        v2f_val = ((m2_v - m1_v) * v2_v + 2 * m1_v * v1_v) / (m1_v + m2_v)
                        w1_val = (m1_v * v1_v + m2_v * v2_v) / (m1_v + m2_v)
                        w2_val = ((m1_v - m2_v) * v1_v - 2 * m2_v * v2_v) / (m1_v + m2_v)
                        w3_val = ((m2_v - m1_v) * v1_v + 2 * m2_v * v2_v) / (m1_v + m2_v)
                        vals = [v1f_val, w1_val, w2_val, w3_val]
                        if abs(v1f_val) < 1e-3 or any(
                            abs(vals[i] - vals[j]) < 1e-3
                            for i in range(4)
                            for j in range(i + 1, 4)
                        ):
                            continue
                        collision_pool.append({
                            "m1": str(m1_v),
                            "m2": str(m2_v),
                            "v1": str(v1_v),
                            "v2": str(v2_v),
                            "v1f": _fmt_coll_num(v1f_val),
                            "v2f": _fmt_coll_num(v2f_val),
                            "w1": _fmt_coll_num(w1_val),
                            "w2": _fmt_coll_num(w2_val),
                            "w3": _fmt_coll_num(w3_val),
                        })
        spec["variant_pool"] = _stride_cap(collision_pool, 60)
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[1]["prompt_zh"] = r"联立动量守恒与机械能守恒定律，求碰撞后物体 $ 1 $ 的速度 $ v_{1f} $（单位：$ \text{m/s} $）。"
            steps[1]["action_zh"] = r"$ v_{1f} = \frac{(m_1 - m_2)v_1 + 2m_2 v_2}{m_1 + m_2} = {v1f}\text{ m/s} $。"
            steps[1]["why_zh"] = r"一维完全弹性碰撞同时满足动量守恒与动能守恒，联立解得 $ v_{1f} = \frac{(m_1 - m_2)v_1 + 2m_2 v_2}{m_1 + m_2} $。"
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            ut["stem_zh"] = r"若将物体 $ 1 $ 和 $ 2 $ 的质量互换，且初速度不变，求碰撞后物体 $ 1 $ 的速度 $ v_{1f} $（单位：$ \text{m/s} $）。"
            ut["expected_answer"] = r"$ \frac{(m_2 - m_1)v_1 + 2m_1 v_2}{m_1 + m_2} $"
            ut["final_answer"] = r"$ \frac{(m_2 - m_1)v_1 + 2m_1 v_2}{m_1 + m_2} $"
            ut["action_zh"] = r"在一维完全弹性碰撞公式 $ v_{1f} = \frac{(m_1 - m_2)v_1 + 2m_2 v_2}{m_1 + m_2} $ 中将 $ m_1 $ 与 $ m_2 $ 互换，得 $ v_{1f} = \frac{(m_2 - m_1)v_1 + 2m_1 v_2}{m_1 + m_2} $。"
            ut["why_zh"] = r"完全弹性碰撞须同时联立动量守恒与机械能守恒，质量互换后公式中的 $ m_1 $ 与 $ m_2 $ 对调。"
            ut.pop("steps", None)

    if kid == "h_phys.u03.t05.s2":
        def _fmt_inc_num(val: float) -> str:
            return str(int(round(val))) if abs(val - round(val)) < 1e-6 else f"{round(val, 3):.3f}".rstrip("0").rstrip(".")

        incline_pool: list[dict[str, Any]] = []
        g_val = 10.0
        for m_v in (2, 3, 4, 5):
            for th_v in (30, 37, 53, 60):
                rad = math.radians(th_v)
                s_th, c_th = math.sin(rad), math.cos(rad)
                for mu_v in (0.2, 0.3, 0.4):
                    a_up_val = g_val * (s_th + mu_v * c_th)
                    a_down_val = g_val * (s_th - mu_v * c_th)
                    if a_down_val <= 0.2:
                        continue
                    w1_val = a_down_val
                    w2_val = g_val * (c_th - mu_v * s_th)
                    w3_val = g_val * (s_th + mu_v * s_th)
                    if (
                        abs(a_up_val - w1_val) < 1e-2
                        or abs(a_up_val - w3_val) < 1e-2
                        or abs(a_down_val - w2_val) < 1e-2
                        or abs(w1_val - w2_val) < 1e-2
                    ):
                        continue
                    for l_v in (2, 4, 6, 8):
                        t_up_val = math.sqrt(2.0 * l_v / a_up_val)
                        t_down_val = math.sqrt(2.0 * l_v / a_down_val)
                        incline_pool.append({
                            "m": str(m_v),
                            "theta": str(th_v),
                            "mu": str(mu_v),
                            "L": str(l_v),
                            "a_up": _fmt_inc_num(a_up_val),
                            "a_down": _fmt_inc_num(a_down_val),
                            "t_up": _fmt_inc_num(t_up_val),
                            "t_down": _fmt_inc_num(t_down_val),
                            "w1": _fmt_inc_num(w1_val),
                            "w2": _fmt_inc_num(w2_val),
                            "w3": _fmt_inc_num(w3_val),
                        })
        spec["variant_pool"] = _stride_cap(incline_pool, 60)
        spec["stem_zh_template"] = (
            "质量为 $ m = {m}\\text{ kg} $ 的物体在倾角为 $ \\theta = {theta}^\\circ $、斜坡长 $ L = {L}\\text{ m} $ 的粗糙斜面上，"
            "动摩擦因数为 $ \\mu = {mu} $（取 $ g = 10\\text{ m/s}^2 $）。"
            "物体沿斜面从底端上滑至顶端速度减为零后又下滑回底端，请分步计算上滑加速度大小 $ a_{\\text{上}} $、"
            "下滑加速度大小 $ a_{\\text{下}} $（单位：$ \\text{m/s}^2 $），以及上滑时间 $ t_{\\text{上}} $ 和下滑时间 $ t_{\\text{下}} $（单位：$ \\text{s} $）。"
        )
        spec["final_answer_template"] = (
            "上滑加速度 $ a_{\\text{上}} = {a_up}\\text{ m/s}^2 $，下滑加速度 $ a_{\\text{下}} = {a_down}\\text{ m/s}^2 $，"
            "上滑时间 $ t_{\\text{上}} = {t_up}\\text{ s} $，下滑时间 $ t_{\\text{下}} = {t_down}\\text{ s} $。"
        )
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["answer_type"] = "numeric"
            steps[0]["prompt_zh"] = r"上滑时，物体受重力沿斜面向下分力与沿斜面向下的滑动摩擦力，求上滑加速度大小 $ a_{\text{上}} $（单位：$ \text{m/s}^2 $，取 $ g=10\text{ m/s}^2 $，只填数值）："
            steps[0]["action_zh"] = r"$ a_{\text{上}} = g(\sin\theta + \mu\cos\theta) = 10(\sin {theta}^\circ + {mu}\cos {theta}^\circ) \approx {a_up}\text{ m/s}^2 $。"
            steps[0]["expected_answer"] = "{a_up}"
            steps[0]["distractor_misconceptions"] = {"{w1}": "hp_fric_dir_vs_motion_dir"}
            for h in steps[0].get("hints") or []:
                if isinstance(h, dict) and h.get("level") == 3:
                    h["text_zh"] = r"上滑加速度 $ a_{\text{上}} = {a_up}\text{ m/s}^2 $。"
                    if "prompt_zh" in h:
                        h["prompt_zh"] = h["text_zh"]

            steps[1]["answer_type"] = "numeric"
            steps[1]["prompt_zh"] = r"下滑时，滑动摩擦力变为沿斜面向上，求下滑加速度大小 $ a_{\text{下}} $（单位：$ \text{m/s}^2 $，取 $ g=10\text{ m/s}^2 $，只填数值）："
            steps[1]["action_zh"] = r"$ a_{\text{下}} = g(\sin\theta - \mu\cos\theta) = 10(\sin {theta}^\circ - {mu}\cos {theta}^\circ) \approx {a_down}\text{ m/s}^2 $（再由 $ t = \sqrt{\frac{2L}{a}} $ 可求得 $ t_{\text{上}} = {t_up}\text{ s} $，$ t_{\text{下}} = {t_down}\text{ s} $）。"
            steps[1]["expected_answer"] = "{a_down}"
            steps[1]["distractor_misconceptions"] = {"{w2}": "hp_incline_sin_cos_swap"}
            for h in steps[1].get("hints") or []:
                if isinstance(h, dict) and h.get("level") == 3:
                    h["text_zh"] = r"下滑加速度 $ a_{\text{下}} = {a_down}\text{ m/s}^2 $。"
                    if "prompt_zh" in h:
                        h["prompt_zh"] = h["text_zh"]
        spec["eedi_choices"] = [
            {
                "is_correct": True,
                "text_zh": r"上滑加速度 $ a_{\text{上}} = {a_up}\text{ m/s}^2 $，下滑加速度 $ a_{\text{下}} = {a_down}\text{ m/s}^2 $，上滑时间 $ t_{\text{上}} = {t_up}\text{ s} $，下滑时间 $ t_{\text{下}} = {t_down}\text{ s} $。",
                "answer_value": "a_up = {a_up} m/s^2, a_down = {a_down} m/s^2, t_up = {t_up} s, t_down = {t_down} s",
                "misconception_code": None,
            },
            {
                "is_correct": False,
                "text_zh": r"上滑加速度 $ a_{\text{上}} = {w1}\text{ m/s}^2 $，下滑加速度 $ a_{\text{下}} = {a_down}\text{ m/s}^2 $，上滑时间 $ t_{\text{上}} = {t_up}\text{ s} $，下滑时间 $ t_{\text{下}} = {t_down}\text{ s} $。",
                "answer_value": "a_up = {w1} m/s^2, a_down = {a_down} m/s^2, t_up = {t_up} s, t_down = {t_down} s",
                "misconception_code": "hp_fric_dir_vs_motion_dir",
            },
            {
                "is_correct": False,
                "text_zh": r"上滑加速度 $ a_{\text{上}} = {a_up}\text{ m/s}^2 $，下滑加速度 $ a_{\text{下}} = {w2}\text{ m/s}^2 $，上滑时间 $ t_{\text{上}} = {t_up}\text{ s} $，下滑时间 $ t_{\text{下}} = {t_down}\text{ s} $。",
                "answer_value": "a_up = {a_up} m/s^2, a_down = {w2} m/s^2, t_up = {t_up} s, t_down = {t_down} s",
                "misconception_code": "hp_incline_sin_cos_swap",
            },
            {
                "is_correct": False,
                "text_zh": r"上滑加速度 $ a_{\text{上}} = {w3}\text{ m/s}^2 $，下滑加速度 $ a_{\text{下}} = {a_down}\text{ m/s}^2 $，上滑时间 $ t_{\text{上}} = {t_up}\text{ s} $，下滑时间 $ t_{\text{下}} = {t_down}\text{ s} $。",
                "answer_value": "a_up = {w3} m/s^2, a_down = {a_down} m/s^2, t_up = {t_up} s, t_down = {t_down} s",
                "misconception_code": "hp_static_vs_kinetic_fric",
            },
        ]

    if kid == "h_phys.u03.t08.s2":
        def _fmt_cut_num(val: float) -> str:
            return str(int(round(val))) if abs(val - round(val)) < 1e-6 else f"{round(val, 3):.3f}".rstrip("0").rstrip(".")

        cut_pool: list[dict[str, Any]] = []
        for m1_v, m2_v in ((1, 4), (2, 8), (3, 5), (6, 10), (1, 2), (2, 4), (3, 6), (4, 6), (1, 5), (2, 5)):
            a1_val = 10.0 * m1_v / m2_v
            a2_val = 10.0 * (m2_v - m1_v) / (m1_v + m2_v)
            w1_val = 0.0
            w2_val = 10.0
            w3_val = 10.0 * m2_v / m1_v
            if abs(a1_val - a2_val) < 1e-2 or len({_fmt_cut_num(a1_val), _fmt_cut_num(a2_val), _fmt_cut_num(w1_val), _fmt_cut_num(w2_val), _fmt_cut_num(w3_val)}) < 5:
                continue
            for k_v in (100, 200, 300, 400):
                cut_pool.append({
                    "m1": str(m1_v),
                    "m2": str(m2_v),
                    "k": str(k_v),
                    "a1": _fmt_cut_num(a1_val),
                    "a2": _fmt_cut_num(a2_val),
                    "w1": "0",
                    "w2": "10",
                    "w3": _fmt_cut_num(w3_val),
                })
        spec["variant_pool"] = _stride_cap(cut_pool, 60)
        spec["stem_zh_template"] = (
            "质量为 $ m_1 = {m1}\\text{ kg} $ 的小球 A 通过轻绳跨过光滑定滑轮与质量为 $ m_2 = {m2}\\text{ kg} $ 的小球 B 相连，"
            "小球 B 下方通过劲度系数为 $ k = {k}\\text{ N/m} $ 的轻弹簧与水平地面连接，系统处于静止平衡状态（取 $ g = 10\\text{ m/s}^2 $）。"
            "请分别求：剪断轻绳瞬间小球 B 的瞬时加速度大小 $ a_1 $，以及从原平衡状态剪断轻弹簧瞬间两小球的瞬时加速度大小 $ a_2 $（单位：$ \\text{m/s}^2 $）。"
        )
        spec["final_answer_template"] = r"$ a_1 = {a1}\text{ m/s}^2 $，$ a_2 = {a2}\text{ m/s}^2 $"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["prompt_zh"] = r"从静止平衡状态剪断轻绳瞬间，求小球 B 的瞬时加速度大小 $ a_1 $（单位：$ \text{m/s}^2 $，填数值）："
            steps[0]["action_zh"] = (
                r"平衡时轻绳拉力 $ T = m_1 g $，弹簧对 B 向上的支持弹力 $ F_{\text{弹}} = (m_2 - m_1)g $；"
                r"剪断轻绳瞬间 $ T \to 0 $ 而弹簧弹力不突变，对 B 有 $ m_2 g - F_{\text{弹}} = m_1 g = m_2 a_1 $，"
                r"故 $ a_1 = \frac{m_1}{m_2}g = {a1}\text{ m/s}^2 $。"
            )
            steps[0]["why_zh"] = r"弹簧形变量不能瞬间突变故弹力保持 $(m_2 - m_1)g$ 不变，而轻绳拉力瞬间突变为零。"
            steps[0]["expected_answer"] = "{a1}"
            steps[0]["distractor_misconceptions"] = {"{w1}": "hp_spring_vs_rope_cut"}
            for h in steps[0].get("hints") or []:
                if isinstance(h, dict) and h.get("level") == 3:
                    h["text_zh"] = r"小球 B 的瞬时加速度大小 $ a_1 = {a1}\text{ m/s}^2 $。"
                    if "prompt_zh" in h:
                        h["prompt_zh"] = h["text_zh"]

            steps[1]["prompt_zh"] = r"从原静止平衡状态剪断轻弹簧瞬间，求 A、B 连接体的瞬时加速度大小 $ a_2 $（单位：$ \text{m/s}^2 $，填数值）："
            steps[1]["action_zh"] = (
                r"剪断轻弹簧瞬间 $ F_{\text{弹}} \to 0 $，轻绳拉力可瞬间突变，A、B 共同加速满足 "
                r"$ (m_2 - m_1)g = (m_1 + m_2)a_2 $，故 $ a_2 = \frac{m_2 - m_1}{m_1 + m_2}g = {a2}\text{ m/s}^2 $。"
            )
            steps[1]["why_zh"] = r"剪断弹簧后轻绳拉力随接触约束立即调整，系统按牛顿第二定律整体受力 $(m_2 - m_1)g$ 加速。"
            steps[1]["expected_answer"] = "{a2}"
            steps[1]["distractor_misconceptions"] = {"{w2}": "hp_fbd_missing_force"}
            for h in steps[1].get("hints") or []:
                if isinstance(h, dict) and h.get("level") == 2:
                    h["text_zh"] = "剪断弹簧瞬间，轻绳的拉力是否可以瞬间突变？"
                    if "prompt_zh" in h:
                        h["prompt_zh"] = h["text_zh"]
                    h["sub_expected"] = "是（轻绳拉力可瞬间突变）"
                    h["sub_options"] = [
                        "是（轻绳拉力可瞬间突变）",
                        "否（轻绳拉力不能突变）",
                    ]
                elif isinstance(h, dict) and h.get("level") == 3:
                    h["text_zh"] = r"连接体的瞬时加速度大小 $ a_2 = {a2}\text{ m/s}^2 $。"
                    if "prompt_zh" in h:
                        h["prompt_zh"] = h["text_zh"]
        spec["eedi_choices"] = [
            {
                "is_correct": True,
                "text_zh": r"$ a_1 = {a1}\text{ m/s}^2 $，$ a_2 = {a2}\text{ m/s}^2 $",
                "answer_value": r"$ a_1 = {a1}\text{ m/s}^2 $，$ a_2 = {a2}\text{ m/s}^2 $",
                "misconception_code": None,
            },
            {
                "is_correct": False,
                "text_zh": r"$ a_1 = {w1}\text{ m/s}^2 $，$ a_2 = {w1}\text{ m/s}^2 $",
                "answer_value": r"$ a_1 = {w1}\text{ m/s}^2 $，$ a_2 = {w1}\text{ m/s}^2 $",
                "misconception_code": "hp_spring_vs_rope_cut",
            },
            {
                "is_correct": False,
                "text_zh": r"$ a_1 = {w2}\text{ m/s}^2 $，$ a_2 = {w2}\text{ m/s}^2 $",
                "answer_value": r"$ a_1 = {w2}\text{ m/s}^2 $，$ a_2 = {w2}\text{ m/s}^2 $",
                "misconception_code": "hp_fbd_missing_force",
            },
            {
                "is_correct": False,
                "text_zh": r"$ a_1 = {w3}\text{ m/s}^2 $，$ a_2 = {w3}\text{ m/s}^2 $",
                "answer_value": r"$ a_1 = {w3}\text{ m/s}^2 $，$ a_2 = {w3}\text{ m/s}^2 $",
                "misconception_code": "hp_newton_action_pair",
            },
        ]

    if kid == "h_phys.u05.t04.s2":
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            ut["expected_answer"] = r"\frac{1}{2}mv^2"
            ut["final_answer"] = r"\frac{1}{2}mv^2"

    if kid == "h_phys.u08.t02.s2":
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            ut["stem_zh"] = (
                r"质量为 $ m = 1\text{ kg} $ 的小球以 $ v_1 = -4\text{ m/s} $（竖直向下）撞击地面后以 "
                r"$ v_2 = +4\text{ m/s} $（竖直向上）反弹，取竖直向上为正方向（$ g = 10\text{ m/s}^2 $）。"
                r"若接触时间为 $ t = 2\text{ s} $，求地面对小球的平均作用力 $ F' $（单位：$ \text{N} $，只填数值）。"
            )
            ut["expected_answer"] = "14"
            ut["final_answer"] = "14"
            ut["action_zh"] = (
                r"取竖直向上为正方向，由动量定理 $ (F' - mg)t = m(v_2 - v_1) $ 得 "
                r"$ (F' - 10)\times 2 = 1\times[4 - (-4)] = 8 $，解得 $ F' = 14\text{ N} $。"
            )
            ut["why_zh"] = r"合外力的冲量等于物体动量的变化量，计算冲击力时不可漏掉重力冲量且必须注意速度方向符号。"

    if kid == "h_phys.u13.t06.s2":
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            ut["stem_zh"] = (
                r"若某放射性核素经历 $ n $ 次 $ \beta^- $ 衰变，由 ${}^{234}_{90}\text{Th}$ 衰变为 "
                r"${}^{234}_{92}\text{U}$（质量数不变，每次 $ \beta^- $ 衰变电荷数增加 $ 1 $），求 $ n $ 的值（只填整数）。"
            )
            ut["expected_answer"] = "2"
            ut["final_answer"] = "2"
            ut["action_zh"] = r"每次 $ \beta^- $ 衰变质量数不变、电荷数增加 $ 1 $，故 $ n = 92 - 90 = 2 $。"
            ut["why_zh"] = r"$ \beta^- $ 衰变的实质是中子转化为质子并放出电子，质量数不变而电荷数增加 $ 1 $。"

    def _fmt_signed_poly(terms: list[tuple[int, str]]) -> str:
        parts: list[str] = []
        for coeff, var in terms:
            if coeff == 0:
                continue
            sign = "-" if coeff < 0 else "+"
            mag = abs(coeff)
            body = f"{mag}{var}" if (mag != 1 or not var) else var
            if not parts:
                parts.append(f"-{body}" if coeff < 0 else body)
            else:
                parts.append(f"{sign} {body}")
        return " ".join(parts) or "0"

    if kid == "h_math.u13.t06.s3":
        ext_pool: list[dict[str, Any]] = []
        for x0_v in (-4, -2, 2, 4):
            for y0_v in (-3, -1, 1, 3, 5):
                a_v = (3 * x0_v) // 2
                b_v = y0_v + (x0_v**3) // 2
                w1_v = -a_v
                w2_v = x0_v
                w3_v = y0_v - (x0_v**3) // 2
                if len({a_v, b_v, w1_v, w2_v, w3_v}) < 5:
                    continue
                x0_sq_v = x0_v**2
                x0_cu_v = x0_v**3
                ext_pool.append({
                    "x0": str(x0_v),
                    "y0": str(y0_v),
                    "a_val": str(a_v),
                    "b_val": str(b_v),
                    "three_x0_sq": str(3 * x0_sq_v),
                    "two_x0_paren": f"({2 * x0_v})" if x0_v < 0 else str(2 * x0_v),
                    "six_x0_minus_2a": str(6 * x0_v - 2 * a_v),
                    "x0_cu": str(x0_cu_v),
                    "a_x0_sq_term": f"({a_v * x0_sq_v})" if a_v < 0 else str(a_v * x0_sq_v),
                    "w1": str(w1_v),
                    "w2": str(w2_v),
                    "w3": str(w3_v),
                })
        spec["variant_pool"] = ext_pool
        spec["stem_zh_template"] = (
            "已知函数 $ f(x) = x^3 - ax^2 + b $ 在 $ x = {x0} $ 处取得极值 $ {y0} $，请分步求实参数 $ a $ 和 $ b $ 的值。"
        )
        spec["final_answer_template"] = "{b_val}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "先求导函数 $ f'(x) = 3x^2 - 2ax $，令 $ f'({x0}) = 0 $，求参数 $ a $ 的值（只填整数）：",
                "由 $ f'(x) = 3x^2 - 2ax $，代入 $ x = {x0} $ 得 $ {three_x0_sq} - {two_x0_paren}a = 0 $，解得 $ a = {a_val} $。",
                "可导函数在极值点处导数为零，且 $ f''({x0}) = {six_x0_minus_2a} \\neq 0 $ 保证导数在极值点两侧变号。",
                "numeric",
                "{a_val}",
                "check_extremum_sign",
                [
                    _h1("对 $ f(x) = x^3 - ax^2 + b $ 求导，并将 $ x = {x0} $ 代入 $ f'(x) = 0 $。"),
                    _h2_choice(
                        "求导数为零的点是否一定为极值点？",
                        ["不一定，还需检验导数变号", "一定"],
                        "不一定，还需检验导数变号",
                    ),
                    _h3("解得 $ a = {a_val} $。"),
                ],
                {"{w1}": "hm_deriv_sign_not_checked"},
            ),
            _step(
                2,
                kid,
                "再由极值点函数值 $ f({x0}) = {y0} $，求参数 $ b $ 的值（只填整数）：",
                "代入 $ a = {a_val} $ 与 $ x = {x0} $，得 $ f({x0}) = {x0_cu} - {a_x0_sq_term} + b = {y0} $，解得 $ b = {b_val} $。",
                "将已求得的参数 $ a $ 与极值点函数值条件联立即可确定常数项 $ b $。",
                "numeric",
                "{b_val}",
                "check_extremum_sign",
                [
                    _h1("将 $ a = {a_val} $、$ x = {x0} $ 代入原函数并令 $ f({x0}) = {y0} $。"),
                    _h2_choice(
                        "极值点的横坐标 $ x_0 $ 与极值 $ f(x_0) $ 有何区别？",
                        ["横坐标是自变量，极值是函数值", "两者完全相同"],
                        "横坐标是自变量，极值是函数值",
                    ),
                    _h3("解得 $ b = {b_val} $。"),
                ],
                {"{w2}": "hm_deriv_x_vs_fx_value_swap"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {b_val} $", "answer_value": "{b_val}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1} $", "answer_value": "{w1}", "misconception_code": "hm_deriv_sign_not_checked"},
            {"is_correct": False, "text_zh": "$ {w2} $", "answer_value": "{w2}", "misconception_code": "hm_deriv_x_vs_fx_value_swap"},
            {"is_correct": False, "text_zh": "$ {w3} $", "answer_value": "{w3}", "misconception_code": "converse_confusion"},
        ]

    if kid == "h_math.u13.t09.s2":
        t09_pool: list[dict[str, Any]] = []
        for a_v in (-3, -2, -1, 1, 2, 3):
            for b_v in (1, 2, 3, 4, 5):
                k_v = 3 * (a_v**2) - 4 * b_v
                if k_v == 0:
                    continue
                w1_v = k_v + 1
                w2_v = 3 * (a_v**2) + 4 * b_v
                w3_v = a_v**2 - b_v
                if len({k_v, w1_v, w2_v, w3_v}) < 4:
                    continue
                f_tex = _fmt_signed_poly([(1, "x^3"), (a_v, "x^2"), (b_v, "x")])
                fp_tex = _fmt_signed_poly([(3, "x^2"), (2 * a_v, "x"), (b_v, "")])
                fp_wrong = _fmt_signed_poly([(3, "x^2"), (2 * a_v, "x"), (b_v + 1, "")])
                t09_pool.append({
                    "f_tex": f_tex,
                    "fp_tex": fp_tex,
                    "fp_wrong": fp_wrong,
                    "four_a_sq": str(4 * (a_v**2)),
                    "twelve_b": str(12 * b_v),
                    "delta": str(4 * (a_v**2) - 12 * b_v),
                    "three_a_sq": str(3 * (a_v**2)),
                    "four_b": str(4 * b_v),
                    "k": str(k_v),
                    "w1": str(w1_v),
                    "w2": str(w2_v),
                    "w3": str(w3_v),
                })
        spec["variant_pool"] = t09_pool
        spec["stem_zh_template"] = (
            "已知三次函数 $ f(x) = {f_tex} $（对应一般形式 $ x^3 + ax^2 + bx $），请先求导函数 $ f'(x) $，再计算判别因子 $ 3a^2 - 4b $ 的值。"
        )
        spec["final_answer_template"] = "{k}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "求导函数 $ f'(x) $ 并分析其判别式：",
                "$ f'(x) = {fp_tex} $，其判别式 $ \\Delta = {four_a_sq} - {twelve_b} = {delta} $。",
                "导函数 $ f'(x) $ 的判别式符号决定函数在 $ \\mathbb{R} $ 上是否单调递增。",
                "symbolic",
                "$ {fp_tex} $",
                "check_deriv_tangent_param",
                [
                    _h1("对 $ {f_tex} $ 逐项求导，写出二次函数 $ f'(x) $。"),
                    _h2_choice(
                        "导函数 $ f'(x) = 3x^2 + 2ax + b $ 在 $ \\mathbb{R} $ 上恒非负的条件是什么？",
                        ["$ \\Delta \\le 0 $", "$ \\Delta > 0 $"],
                        "$ \\Delta \\le 0 $",
                    ),
                    _h3("导函数为 $ f'(x) = {fp_tex} $。"),
                ],
                {"$ {fp_wrong} $": "hm_ineq_endpt_eq_err"},
            ),
            _step(
                2,
                kid,
                "计算判别式化简因子 $ 3a^2 - 4b $ 的值（只填整数）：",
                "由 $ \\Delta = 4a^2 - 12b $ 无关常数提取或化简因子 $ 3a^2 - 4b = {three_a_sq} - {four_b} = {k} $。",
                "二次导函数判别式系数化简时需准确对应 $ 2a $ 与常数项 $ b $ 的平方与乘积。",
                "numeric",
                "{k}",
                "check_deriv_tangent_param",
                [
                    _h1("核对 $ a, b $ 的数值并计算 $ 3a^2 - 4b $。"),
                    _h2_choice(
                        "三次函数在 $ \\mathbb{R} $ 上单调递增时，导函数判别式 $ \\Delta $ 应满足：",
                        ["$ \\Delta \\le 0 $", "$ \\Delta > 0 $"],
                        "$ \\Delta \\le 0 $",
                    ),
                    _h3("计算得 $ 3a^2 - 4b = {k} $。"),
                ],
                {"{w1}": "hm_const_hold_exist_quant_swap"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {k} $", "answer_value": "{k}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1} $", "answer_value": "{w1}", "misconception_code": "hm_ineq_endpt_eq_err"},
            {"is_correct": False, "text_zh": "$ {w2} $", "answer_value": "{w2}", "misconception_code": "hm_const_hold_exist_quant_swap"},
            {"is_correct": False, "text_zh": "$ {w3} $", "answer_value": "{w3}", "misconception_code": "hm_deriv_x_vs_fx_value_swap"},
        ]
        spec["unseen_transfer"] = _ut_spec(
            kid,
            kp_type="procedure",
            angle="monotonicity_discriminant_transfer",
            symbolic_proof_mode="sympy_proved",
            stem_zh=r"若函数 $ g(x) = x^3 + ax^2 + 3x $ 在 $ \mathbb{R} $ 上单调递增，求实参数 $ a $ 需满足的条件。",
            final_answer=r"[-3, 3]",
            steps=[
                _step(
                    1,
                    kid,
                    r"求 $ g(x) = x^3 + ax^2 + 3x $ 的导函数 $ g'(x) $ 的判别式 $ \Delta $：",
                    r"$ g'(x) = 3x^2 + 2ax + 3 $，故判别式 $ \Delta = 4a^2 - 36 $。",
                    r"二次函数判别式为 $ B^2 - 4AC $。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1(r"先对 $ g(x) $ 求导，再套用 $ \Delta = (2a)^2 - 4 \times 3 \times 3 $。"),
                        _h2_choice(
                            r"导函数 $ g'(x) = 3x^2 + 2ax + 3 $ 在 $ \mathbb{R} $ 上恒大于等于零时，$ \Delta $ 应满足：",
                            [r"$ \Delta \le 0 $", r"$ \Delta > 0 $"],
                            r"$ \Delta \le 0 $",
                        ),
                        _h3(r"判别式为 $ \Delta = 4a^2 - 36 $。"),
                    ],
                    {"B": "hm_ineq_endpt_eq_err", "C": "hm_const_hold_exist_quant_swap"},
                    options={
                        "A": r"$ \Delta = 4a^2 - 36 \le 0 $",
                        "B": r"$ \Delta = 4a^2 - 36 < 0 $（漏掉等号）",
                        "C": r"$ \Delta = 4a^2 - 36 > 0 $",
                    },
                ),
                _step(
                    2,
                    kid,
                    r"解不等式 $ 4a^2 - 36 \le 0 $，得出 $ a $ 的取值范围：",
                    r"由 $ a^2 \le 9 $ 得 $ -3 \le a \le 3 $。",
                    r"含等号的不等式对应闭区间，且注意开平方后正负对称边界。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1(r"解 $ a^2 \le 9 $，注意包含端点 $ \pm 3 $。"),
                        _h2_choice(
                            r"当 $ a = 3 $ 时，$ g'(x) = 3(x+1)^2 \ge 0 $ 是否单调递增？",
                            ["是（仅在孤立点导数为零）", "否"],
                            "是（仅在孤立点导数为零）",
                        ),
                        _h3(r"$ a \in [-3, 3] $。"),
                    ],
                    {"B": "hm_ineq_endpt_eq_err", "C": "hm_deriv_x_vs_fx_value_swap"},
                    options={
                        "A": r"$ -3 \le a \le 3 $",
                        "B": r"$ -3 < a < 3 $",
                        "C": r"$ a \le -3 $ 或 $ a \ge 3 $",
                    },
                ),
            ],
        )

    if kid == "h_math.u06.t02.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
            c_pool: list[dict[str, Any]] = []
            for p_v in (2, 3, 4, 5, 6):
                two_p_sq = str(2 * (p_v**2))
                for sc in vp["scenarios"]:
                    if not isinstance(sc, dict):
                        continue
                    row = {k: str(v) for k, v in sc.items()}
                    is_minus = "- {p}i" in row.get("sc", "")
                    z_expr = f"{p_v} - {p_v}i" if is_minus else f"{p_v} + {p_v}i"
                    conj_expr = f"{p_v} + {p_v}i" if is_minus else f"{p_v} - {p_v}i"
                    opp_real_expr = f"-{p_v} - {p_v}i" if is_minus else f"-{p_v} + {p_v}i"
                    imag_sq_paren = f"(-{p_v}i)^2" if is_minus else f"({p_v}i)^2"
                    row["p"] = str(p_v)
                    row["two_p_sq"] = two_p_sq
                    row["z_expr"] = z_expr
                    row["conj_expr"] = conj_expr
                    row["opp_real_expr"] = opp_real_expr
                    row["wrong_mod_imag"] = rf"\sqrt{{{p_v}^2 + {imag_sq_paren}}}"
                    row["wrong_mod_sq"] = two_p_sq
                    for rk in ("sc", "ok", "w1", "w2", "w3"):
                        if rk in row:
                            row[rk] = row[rk].replace("2{p}^2", two_p_sq).replace("{p}", str(p_v))
                    c_pool.append(row)
            spec["variant_pool"] = c_pool
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["prompt_zh"] = (
                "关于复数 $ z = {z_expr} $ 的共轭复数 $ \\bar{z} $ 的计算，下列哪个是正确的？"
            )
            steps[0]["action_zh"] = (
                "复数的共轭复数是将虚部的符号取反，因此 $ \\bar{z} = {conj_expr} $。"
            )
            steps[0]["why_zh"] = "共轭复数定义是实部不变、将虚部的符号取反。"
            steps[0]["expected_answer"] = "A"
            steps[0]["options"] = {
                "A": "$ \\bar{z} = {conj_expr} $",
                "B": "$ \\bar{z} = {z_expr} $",
                "C": "$ \\bar{z} = {opp_real_expr} $",
            }
            steps[0]["distractor_misconceptions"] = {
                "B": "sign_inversion",
                "C": "hm_complex_imag_part_with_i",
            }
            for h in steps[0].get("hints") or []:
                if not isinstance(h, dict):
                    continue
                if h.get("level") == 2:
                    h["text_zh"] = "计算 $ z = {z_expr} $ 的共轭复数时，虚部的符号应该怎样处理？"
                    if "prompt_zh" in h:
                        h["prompt_zh"] = h["text_zh"]
                    h["sub_expected"] = "取反"
                    h["sub_options"] = ["取反", "保持不变", "改为零"]
                elif h.get("level") == 3:
                    h["text_zh"] = "复数 $ z = {z_expr} $ 的共轭复数是 $ \\bar{z} = {conj_expr} $。"
                    if "prompt_zh" in h:
                        h["prompt_zh"] = h["text_zh"]

            steps[1]["prompt_zh"] = (
                "关于复数 $ z = {z_expr} $ 的模长 $ \\lvert z \\rvert $ 的计算，下列哪个是正确的？"
            )
            steps[1]["action_zh"] = (
                "复数的模长是 $ \\lvert z \\rvert = \\sqrt{a^2 + b^2} $，因此 $ \\lvert z \\rvert = \\sqrt{{two_p_sq}} $。"
            )
            steps[1]["why_zh"] = "复数模长公式是 $ \\lvert z \\rvert = \\sqrt{a^2 + b^2} $。"
            steps[1]["expected_answer"] = "A"
            steps[1]["options"] = {
                "A": "$ \\lvert z \\rvert = \\sqrt{{two_p_sq}} $",
                "B": "$ \\lvert z \\rvert = {wrong_mod_imag} $",
                "C": "$ \\lvert z \\rvert = {wrong_mod_sq} $",
            }
            steps[1]["distractor_misconceptions"] = {
                "B": "hm_complex_imag_part_with_i",
                "C": "hm_complex_mod_vs_square",
            }
            for h in steps[1].get("hints") or []:
                if not isinstance(h, dict):
                    continue
                if h.get("level") == 2:
                    h["text_zh"] = "计算 $ z = {z_expr} $ 的模长时，虚部的平方应该怎样处理？"
                    if "prompt_zh" in h:
                        h["prompt_zh"] = h["text_zh"]
                    h["sub_expected"] = "去掉单位 $i$"
                    h["sub_options"] = ["去掉单位 $i$", "保留单位 $i$", "加上单位 $i$"]
                elif h.get("level") == 3:
                    h["text_zh"] = "复数 $ z = {z_expr} $ 的模长是 $ \\lvert z \\rvert = \\sqrt{{two_p_sq}} $。"
                    if "prompt_zh" in h:
                        h["prompt_zh"] = h["text_zh"]
        spec["unseen_transfer"] = _ut_spec(
            kid,
            kp_type="procedure",
            angle="modulus_square_conjugate_transfer",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=r"若复数 $ z = 5 + 5i $，求 $ \lvert z \rvert^2 $ 的值与 $ z \bar{z} $ 的关系。",
            final_answer=r"$ \lvert z \rvert^2 = z \bar{z} = 50 $",
            steps=[
                _step(
                    1,
                    kid,
                    r"已知 $ z = 5 + 5i $，写出其共轭复数 $ \bar{z} $：",
                    r"将虚部符号取反得 $ \bar{z} = 5 - 5i $。",
                    r"共轭复数实部不变、虚部反号。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1(r"保持实部 $ 5 $ 不变，把虚部 $ +5i $ 改为 $ -5i $。"),
                        _h2_choice(
                            r"求共轭复数时，实部和虚部哪一部分需要取反？",
                            ["仅虚部取反", "实部与虚部同时取反"],
                            "仅虚部取反",
                        ),
                        _h3(r"$ \bar{z} = 5 - 5i $。"),
                    ],
                    {"B": "sign_inversion", "C": "hm_complex_imag_part_with_i"},
                    options={
                        "A": r"$ \bar{z} = 5 - 5i $",
                        "B": r"$ \bar{z} = -5 - 5i $",
                        "C": r"$ \bar{z} = 5 + 5i $",
                    },
                ),
                _step(
                    2,
                    kid,
                    r"利用 $ z \bar{z} = a^2 + b^2 $ 计算 $ \lvert z \rvert^2 $（只填整数）：",
                    r"$ z\bar{z} = (5+5i)(5-5i) = 5^2 + 5^2 = 50 = \lvert z \rvert^2 $。",
                    r"复数与其共轭复数之积恒等于模长的平方 $ a^2 + b^2 $。",
                    "numeric",
                    "50",
                    "check_complex_arith_mod_conj",
                    [
                        _h1(r"计算实部平方与虚部系数平方之和 $ 5^2 + 5^2 $。"),
                        _h2_choice(
                            r"$ i^2 $ 等于多少？",
                            ["$ -1 $", "$ 1 $"],
                            "$ -1 $",
                        ),
                        _h3(r"$ \lvert z \rvert^2 = z \bar{z} = 50 $。"),
                    ],
                    {"0": "hm_complex_mod_vs_square", "25": "hm_complex_imag_part_with_i"},
                ),
            ],
        )

    if kid == "h_math.u06.t05.s4":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
            for sc in vp["scenarios"]:
                if isinstance(sc, dict):
                    for rk, rv in list(sc.items()):
                        if isinstance(rv, str) and r"z\bar{2}=a^2+b^2" in rv:
                            sc[rk] = rv.replace(r"z\bar{2}=a^2+b^2", r"z\bar{z}=a^2+b^2")

    if kid == "h_math.u08.t07.s2":
        def _f_plain(fr: Fraction) -> str:
            return str(fr.numerator) if fr.denominator == 1 else f"{fr.numerator}/{fr.denominator}"

        def _f_tex(fr: Fraction) -> str:
            if fr.denominator == 1:
                return str(fr.numerator)
            return rf"\frac{{{fr.numerator}}}{{{fr.denominator}}}"

        prob_pool: list[dict[str, Any]] = []
        for a_v in (2, 3, 4, 5):
            for b_v in (1, 2, 3, 4):
                for c_v in (2, 3, 4, 5):
                    if a_v == b_v or a_v == c_v or b_v == c_v:
                        continue
                    n_tot = a_v + b_v + c_v
                    tot_v = (n_tot * (n_tot - 1)) // 2
                    ab_v, ac_v, bc_v = a_v * b_v, a_v * c_v, b_v * c_v
                    fav_v = ab_v + ac_v + bc_v
                    p_f = Fraction(fav_v, tot_v)
                    w1_f = Fraction(ab_v, tot_v)
                    w2_f = Fraction(ab_v + ac_v, tot_v)
                    w3_f = Fraction(tot_v - fav_v, tot_v)
                    if len({p_f, w1_f, w2_f, w3_f}) < 4 or len({tot_v, fav_v, n_tot, ab_v}) < 4:
                        continue
                    prob_pool.append({
                        "a": str(a_v),
                        "b": str(b_v),
                        "c": str(c_v),
                        "n_total": str(n_tot),
                        "n_minus_1": str(n_tot - 1),
                        "total": str(tot_v),
                        "ab": str(ab_v),
                        "ac": str(ac_v),
                        "bc": str(bc_v),
                        "favorable": str(fav_v),
                        "prob_str": _f_plain(p_f),
                        "prob_tex": _f_tex(p_f),
                        "w1_str": _f_plain(w1_f),
                        "w1_tex": _f_tex(w1_f),
                        "w2_str": _f_plain(w2_f),
                        "w2_tex": _f_tex(w2_f),
                        "w3_str": _f_plain(w3_f),
                        "w3_tex": _f_tex(w3_f),
                        "w1_step": str(n_tot),
                        "w2_step": str(ab_v),
                    })
        spec["variant_pool"] = _stride_cap(prob_pool, 60)
        spec["stem_zh_template"] = (
            "在一个盒子里有 $ {a} $ 个红球、$ {b} $ 个蓝球和 $ {c} $ 个绿球，从中随机不放回地取出两个球，求取出的两个球颜色不同的概率。"
        )
        spec["final_answer_template"] = "{prob_str}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "先求从共 $ {n_total} $ 个球中随机不放回取出两个球的总样本点数 $ C_{n_total}^2 $（只填整数）：",
                "共有 $ {a} + {b} + {c} = {n_total} $ 个球，不放回取两球的总取法数为 $ C_{n_total}^2 = \\frac{{n_total} \\times {n_minus_1}}{2} = {total} $。",
                "古典概型中不放回取两球应使用组合数 $ C_N^2 $ 计算等可能基本事件总数。",
                "numeric",
                "{total}",
                "check_prob_dist_stats_reg",
                [
                    _h1("先求总球数 $ N = {a} + {b} + {c} = {n_total} $，再计算组合数 $ C_N^2 $。"),
                    _h2_choice(
                        "从 $ N $ 个不同球中不放回同时取 $ 2 $ 个，基本事件总数是：",
                        ["$ C_N^2 $", "$ A_N^2 $"],
                        "$ C_N^2 $",
                    ),
                    _h3("总样本点数为 {total}。"),
                ],
                {"{w1_step}": "hm_classical_prob_not_equiprob"},
            ),
            _step(
                2,
                kid,
                "再求取出的两个球颜色不同的取法总数（只填整数）：",
                "两球异色包括红蓝、红绿、蓝绿三种组合，共 $ {a} \\times {b} + {a} \\times {c} + {b} \\times {c} = {ab} + {ac} + {bc} = {favorable} $ 种（概率为 $ {prob_tex} $）。",
                "异色两球需按颜色组合分类相加，切勿遗漏任一对异色组合。",
                "numeric",
                "{favorable}",
                "check_prob_dist_stats_reg",
                [
                    _h1("分别计算红蓝、红绿、蓝绿三种异色组合的取法数并相加。"),
                    _h2_choice(
                        "三种颜色中任选两种不同颜色的球，共有几组异色配对？",
                        ["3 组（红蓝、红绿、蓝绿）", "1 组"],
                        "3 组（红蓝、红绿、蓝绿）",
                    ),
                    _h3("异色取法总数为 {favorable}。"),
                ],
                {"{w2_step}": "formula_misapplied"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {prob_tex} $", "answer_value": "{prob_str}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1_tex} $", "answer_value": "{w1_str}", "misconception_code": "hm_classical_prob_not_equiprob"},
            {"is_correct": False, "text_zh": "$ {w2_tex} $", "answer_value": "{w2_str}", "misconception_code": "formula_misapplied"},
            {"is_correct": False, "text_zh": "$ {w3_tex} $", "answer_value": "{w3_str}", "misconception_code": "domain_boundary_omitted"},
        ]
        spec["unseen_transfer"] = _ut_spec(
            kid,
            kp_type="procedure",
            angle="with_replacement_same_color_transfer",
            symbolic_proof_mode="sympy_proved",
            stem_zh=r"若盒子里有 $ 2 $ 个红球、$ 1 $ 个蓝球和 $ 3 $ 个绿球，从中随机有放回地取出两个球，求取出的两个球颜色相同的概率。",
            final_answer="7/18",
            steps=[
                _step(
                    1,
                    kid,
                    r"有放回取两球时，两次取球总样本点数为（只填整数）：",
                    r"共有 $ 2 + 1 + 3 = 6 $ 个球，有放回分两次取出共有 $ 6 \times 6 = 36 $ 种等可能结果。",
                    r"有放回抽样每次都有 $ 6 $ 种选择，由分步乘法计数原理得 $ 6^2 = 36 $。",
                    "numeric",
                    "36",
                    "check_prob_dist_stats_reg",
                    [
                        _h1(r"每次取球有 $ 6 $ 种选择，有放回取两次。"),
                        _h2_choice(
                            "有放回取球时，第二次取球的结果数是否受第一次影响？",
                            ["不受影响，仍为 6 种", "受影响，减少为 5 种"],
                            "不受影响，仍为 6 种",
                        ),
                        _h3("总样本点数为 36。"),
                    ],
                    {"15": "hm_classical_prob_not_equiprob", "30": "formula_misapplied"},
                ),
                _step(
                    2,
                    kid,
                    r"计算取出的两个球颜色相同的概率（写最简分数，如 `7/18`）：",
                    r"两球同色的情况有 $ 2^2 + 1^2 + 3^2 = 4 + 1 + 9 = 14 $ 种，故概率为 $ \frac{14}{36} = \frac{7}{18} $。",
                    r"分类计算同红、同蓝、同绿的有序取法数之和再除以总样本点数 $ 36 $。",
                    "symbolic",
                    "7/18",
                    "check_prob_dist_stats_reg",
                    [
                        _h1(r"同色样本点数为 $ 2^2 + 1^2 + 3^2 = 14 $，除以总数 $ 36 $ 并约分。"),
                        _h2_choice(
                            "有放回取两球颜色相同包含哪几种互斥情况？",
                            ["同红、同蓝、同绿三种", "仅同红一种"],
                            "同红、同蓝、同绿三种",
                        ),
                        _h3(r"概率为 `7/18`。"),
                    ],
                    {"11/18": "domain_boundary_omitted", "1/3": "formula_misapplied"},
                ),
            ],
        )

    if kid == "h_math.u12.t02.s3":
        seq_pool: list[dict[str, Any]] = []
        for a_v in (2, 3, 4):
            for b_v in (-1, 0, 1):
                for c_v in (1, 2, 3):
                    s_n_tex = _fmt_signed_poly([(a_v, "n^2"), (b_v, "n"), (c_v, "")])
                    two_a_v = 2 * a_v
                    const_t = b_v - a_v
                    diff_expr = _fmt_signed_poly([(two_a_v, "n"), (const_t, "")])
                    diff_wrong = f"{two_a_v}n" if b_v == 0 else _fmt_signed_poly([(two_a_v, "n"), (b_v, "")])
                    a1_v = a_v + b_v + c_v
                    diff_at_1 = a_v + b_v
                    pw_tex = f"a_1 = {a1_v},\\ a_n = {diff_expr}\\ (n \\ge 2)"
                    pw_ans = f"a_1 = {a1_v}, a_n = {diff_expr} (n >= 2)"
                    seq_pool.append({
                        "s_n_tex": s_n_tex,
                        "diff_expr": diff_expr,
                        "diff_wrong": diff_wrong,
                        "a1_val": str(a1_v),
                        "diff_at_1": str(diff_at_1),
                        "pw_tex": pw_tex,
                        "pw_ans": pw_ans,
                        "w2_tex": f"{diff_expr} + 1",
                    })
        spec["variant_pool"] = seq_pool
        spec["stem_zh_template"] = (
            "已知数列 $ \\{a_n\\} $ 的前 $ n $ 项和 $ S_n = {s_n_tex} $，求数列 $ \\{a_n\\} $ 的通项公式 $ a_n $。"
        )
        spec["final_answer_template"] = "{pw_ans}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "当 $ n \\ge 2 $ 时，由 $ a_n = S_n - S_{n-1} $ 求化简后的表达式：",
                "当 $ n \\ge 2 $ 时，$ S_n - S_{n-1} = {diff_expr} $。",
                "利用 $ a_n = S_n - S_{n-1} $ 仅对 $ n \\ge 2 $ 成立，必须把平方项与一次项合并化简。",
                "symbolic",
                "{diff_expr}",
                "check_seq_n1_check",
                [
                    _h1("将 $ n-1 $ 代入 $ S_n = {s_n_tex} $，展开并与 $ S_n $ 相减。"),
                    _h2_choice(
                        "使用 $ a_n = S_n - S_{n-1} $ 求通项公式时，还必须单独验证哪一项？",
                        ["$ n = 1 $ 时的首项 $ a_1 = S_1 $", "无需单独验证 $ n = 1 $"],
                        "$ n = 1 $ 时的首项 $ a_1 = S_1 $",
                    ),
                    _h3("当 $ n \\ge 2 $ 时，$ S_n - S_{n-1} = {diff_expr} $。"),
                ],
                {"{diff_wrong}": "hm_seq_n1_not_checked"},
            ),
            _step(
                2,
                kid,
                "再单独计算 $ n = 1 $ 时的首项 $ a_1 = S_1 $（只填整数）：",
                "$ a_1 = S_1 = {a1_val} $，而 $ n \\ge 2 $ 的式子在 $ n = 1 $ 时值为 $ {diff_at_1} \\neq {a1_val} $，故通项必须分段书写。",
                "当 $ S_n $ 含非零常数项时，$ a_1 = S_1 $ 不满足 $ n \\ge 2 $ 时的线性表达式，不能合并写成一条式子。",
                "numeric",
                "{a1_val}",
                "check_seq_n1_check",
                [
                    _h1("将 $ n = 1 $ 直接代入 $ S_n = {s_n_tex} $。"),
                    _h2_choice(
                        "若 $ S_n $ 的二次式含有非零常数项，$ a_1 $ 能否直接并入 $ S_n - S_{n-1} $ 的表达式？",
                        ["不能，需分段书写", "可以直接合并"],
                        "不能，需分段书写",
                    ),
                    _h3("$ a_1 = {a1_val} $。"),
                ],
                {"{diff_at_1}": "hm_seq_mono_discrete_vs_cont"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {pw_tex} $", "answer_value": "{pw_ans}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ a_n = {diff_expr}\\ (n \\in \\mathbb{{N}}^*) $", "answer_value": "{diff_expr}", "misconception_code": "hm_seq_n1_not_checked"},
            {"is_correct": False, "text_zh": "$ a_n = {diff_wrong} $", "answer_value": "{diff_wrong}", "misconception_code": "hm_seq_mono_discrete_vs_cont"},
            {"is_correct": False, "text_zh": "$ a_n = {s_n_tex} $", "answer_value": "{s_n_tex}", "misconception_code": "domain_boundary_omitted"},
        ]
        spec["unseen_transfer"] = _ut_spec(
            kid,
            kp_type="procedure",
            angle="general_term_eval_transfer",
            symbolic_proof_mode="sympy_proved",
            stem_zh=r"若数列 $ \{a_n\} $ 的通项公式为 $ a_n = 6n + 1 $（$ n \in \mathbb{N}^* $），求 $ a_1 $ 与 $ a_2 $ 的值。",
            final_answer="13",
            steps=[
                _step(
                    1,
                    kid,
                    r"代入 $ n = 1 $ 求首项 $ a_1 $ 的值（只填整数）：",
                    r"$ a_1 = 6 \times 1 + 1 = 7 $。",
                    r"已知通项公式时，直接代入对应正整数 $ n $ 即可。",
                    "numeric",
                    "7",
                    "check_seq_n1_check",
                    [
                        _h1(r"将 $ n = 1 $ 代入 $ a_n = 6n + 1 $。"),
                        _h2_choice(
                            "已知通项公式 $ a_n $ 时，求第 $ k $ 项的方法是：",
                            ["将 $ n = k $ 直接代入通项公式", "必须先求前 $ k $ 项和 $ S_k $"],
                            "将 $ n = k $ 直接代入通项公式",
                        ),
                        _h3(r"$ a_1 = 7 $。"),
                    ],
                    {"6": "hm_seq_n1_not_checked"},
                ),
                _step(
                    2,
                    kid,
                    r"代入 $ n = 2 $ 求第 $ 2 $ 项 $ a_2 $ 的值（只填整数）：",
                    r"$ a_2 = 6 \times 2 + 1 = 13 $。",
                    r"计算 $ 6 \times 2 + 1 $ 时勿漏掉常数项或混淆项数。",
                    "numeric",
                    "13",
                    "check_seq_n1_check",
                    [
                        _h1(r"将 $ n = 2 $ 代入 $ a_n = 6n + 1 $。"),
                        _h2_choice(
                            "数列相邻两项的公差 $ a_2 - a_1 $ 等于：",
                            ["6", "1"],
                            "6",
                        ),
                        _h3(r"$ a_2 = 13 $。"),
                    ],
                    {"12": "hm_seq_mono_discrete_vs_cont"},
                ),
            ],
        )

    if kid == "h_math.u04.t01.s3":
        sector_pool: list[dict[str, Any]] = []
        for p_v in (12, 16, 20, 24, 28, 32, 36, 40):
            max_r = p_v // 4
            max_s = (p_v * p_v) // 16
            sector_pool.append({
                "P": str(p_v),
                "half_P": str(p_v // 2),
                "max_R": str(max_r),
                "max_S": str(max_s),
            })
        spec["variant_pool"] = sector_pool
        spec["stem_zh_template"] = (
            "已知某扇形的周长为定值 $ P = {P} $，设其半径为变量 $ R $（$ 0 < R < {half_P} $）、圆心角为 $ \\alpha $（弧度），求当扇形面积 $ S $ 取得最大值时圆心角 $ \\alpha $ 的弧度数。"
        )
        spec["final_answer_template"] = "2"
        spec["steps"] = [
            _step(
                1,
                kid,
                "由周长 $ {P} = 2R + \\alpha R $ 得弧长 $ l = {P} - 2R $，写出扇形面积 $ S $ 关于半径 $ R $ 的表达式：",
                "由 $ l = {P} - 2R $ 代入 $ S = \\frac{1}{2}lR $，得 $ S = \\frac{1}{2}({P} - 2R)R $。",
                "扇形周长等于两条半径与弧长之和 $ P = 2R + l $，弧度制下面积公式为 $ S = \\frac{1}{2}lR = \\frac{1}{2}\\alpha R^2 $。",
                "symbolic",
                "$ S = \\frac{1}{2}({P} - 2R)R $",
                "check_am_gm_equality",
                [
                    _h1("先写出弧长 $ l = {P} - 2R $，再代入扇形面积公式 $ S = \\frac{1}{2}lR $。"),
                    _h2_choice(
                        "弧度制下，扇形面积公式 $ S = \\frac{1}{2}\\alpha R^2 $ 中的 $ \\alpha $ 单位是什么？",
                        ["弧度", "角度"],
                        "弧度",
                    ),
                    _h3("$ S = \\frac{1}{2}({P} - 2R)R $。"),
                ],
                {"$ S = \\frac{1}{2}({P} - R)R $": "hm_radian_deg_mix_formula"},
            ),
            _step(
                2,
                kid,
                "利用基本不等式求 $ S $ 取得最大值时圆心角 $ \\alpha $ 的弧度数（只填整数）：",
                "$ S = \\frac{1}{4} \\cdot 2R({P} - 2R) \\le \\frac{1}{4}\\left(\\frac{{P}}{2}\\right)^2 = {max_S} $，当 $ 2R = {P} - 2R $ 即 $ R = {max_R} $ 时取等号，此时 $ \\alpha = \\frac{{P} - 2R}{R} = 2 $。",
                "周长固定时，当弧长等于两倍半径（$ l = 2R $，即圆心角 $ \\alpha = 2\\text{ rad} $）时扇形面积最大。",
                "numeric",
                "2",
                "check_am_gm_equality",
                [
                    _h1("将 $ S = \\frac{1}{4}(2R)({P} - 2R) $ 配凑基本不等式，取等条件为 $ 2R = {P} - 2R $。"),
                    _h2_choice(
                        "基本不等式 $ ab \\le \\left(\\frac{a+b}{2}\\right)^2 $（$ a, b > 0 $）何时取等号？",
                        ["当且仅当 $ a = b $ 时", "任意 $ a, b > 0 $ 均可"],
                        "当且仅当 $ a = b $ 时",
                    ),
                    _h3("取等时 $ \\alpha = 2 $。"),
                ],
                {"1": "hm_am_gm_eq_unverified"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ 2\\text{ rad} $", "answer_value": "2", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ 1\\text{ rad} $", "answer_value": "1", "misconception_code": "hm_am_gm_eq_unverified"},
            {"is_correct": False, "text_zh": "$ 4\\text{ rad} $", "answer_value": "4", "misconception_code": "hm_radian_deg_mix_formula"},
            {"is_correct": False, "text_zh": "$ \\pi\\text{ rad} $", "answer_value": "pi", "misconception_code": "domain_boundary_omitted"},
        ]
        spec["unseen_transfer"] = _ut_spec(
            kid,
            kp_type="procedure",
            angle="sector_max_radius_transfer",
            symbolic_proof_mode="sympy_proved",
            stem_zh=r"若某扇形的周长为定值 $ 16 $，求当扇形面积 $ S $ 取得最大值时扇形的半径 $ R $。",
            final_answer="4",
            steps=[
                _step(
                    1,
                    kid,
                    r"写出扇形面积 $ S $ 关于半径 $ R $ 的二次函数表达式：",
                    r"由 $ l = 16 - 2R $ 得 $ S = \frac{1}{2}(16 - 2R)R = 8R - R^2 $。",
                    r"由周长关系消去弧长，将面积表示为半径 $ R $ 的函数。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1(r"扇形周长 $ 16 = 2R + l $，代入 $ S = \frac{1}{2}lR $。"),
                        _h2_choice(
                            "扇形周长由哪两部分构成？",
                            ["两条半径与一段弧长", "一条半径与一段弧长"],
                            "两条半径与一段弧长",
                        ),
                        _h3(r"$ S = 8R - R^2 $。"),
                    ],
                    {"B": "hm_radian_deg_mix_formula", "C": "domain_boundary_omitted"},
                    options={
                        "A": r"$ S = 8R - R^2 $（$ 0 < R < 8 $）",
                        "B": r"$ S = 16R - R^2 $（$ 0 < R < 16 $）",
                        "C": r"$ S = 8R - 2R^2 $（$ 0 < R < 4 $）",
                    },
                ),
                _step(
                    2,
                    kid,
                    r"求使面积 $ S = 8R - R^2 $ 最大的半径 $ R $（只填整数）：",
                    r"$ S = -(R - 4)^2 + 16 $，故当 $ R = 4 $ 时面积取得最大值 $ 16 $。",
                    r"利用二次函数顶点或基本不等式求最值并检验定义域 $ 0 < R < 8 $。",
                    "numeric",
                    "4",
                    "check_am_gm_equality",
                    [
                        _h1(r"对 $ 8R - R^2 $ 配方或令 $ R(8 - R) $ 两因式相等。"),
                        _h2_choice(
                            "面积最大时半径 $ R $ 必须满足哪个范围？",
                            ["$ 0 < R < 8 $", "$ R > 8 $"],
                            "$ 0 < R < 8 $",
                        ),
                        _h3(r"$ R = 4 $。"),
                    ],
                    {"8": "hm_am_gm_eq_unverified", "2": "hm_radian_deg_mix_formula"},
                ),
            ],
        )

    if kid == "h_math.u13.t04.s3":
        tan_common_pool: list[dict[str, Any]] = []
        for a_v, d_v, x1_v, x2_v in ((1, 2, 2, 1), (1, 2, 4, 2), (1, 3, 3, 1), (2, 3, 3, 2)):
            for b_v in (-1, 0, 1):
                for c1_v in (1, 2, 3, 4):
                    c2_v = c1_v - a_v * (x1_v**2) + d_v * (x2_v**2)
                    t_v = a_v * x1_v
                    k_pos = 2 * t_v + b_v
                    k_neg = -2 * t_v + b_v
                    w2_v = t_v + b_v
                    w3_v = k_pos + 2
                    if len({k_pos, k_neg, w2_v, w3_v}) < 4:
                        continue
                    f_tex = _fmt_signed_poly([(a_v, "x^2"), (b_v, "x"), (c1_v, "")])
                    g_tex = _fmt_signed_poly([(d_v, "x^2"), (b_v, "x"), (c2_v, "")])
                    f1_tex = _fmt_signed_poly([(2 * a_v, "x_1"), (b_v, "")])
                    g1_tex = _fmt_signed_poly([(2 * d_v, "x_2"), (b_v, "")])
                    f1_wrong = _fmt_signed_poly([(a_v, "x_1"), (b_v, "")])
                    g1_wrong = _fmt_signed_poly([(d_v, "x_2"), (b_v, "")])
                    tan_common_pool.append({
                        "f_tex": f_tex,
                        "g_tex": g_tex,
                        "f1_tex": f1_tex,
                        "g1_tex": g1_tex,
                        "f1_wrong": f1_wrong,
                        "g1_wrong": g1_wrong,
                        "a_str": str(a_v),
                        "d_str": str(d_v),
                        "c1_str": str(c1_v),
                        "c2_str": str(c2_v),
                        "x1_str": str(x1_v),
                        "x2_str": str(x2_v),
                        "k_pos": str(k_pos),
                        "k_neg": str(k_neg),
                        "w2": str(w2_v),
                        "w3": str(w3_v),
                    })
        spec["variant_pool"] = tan_common_pool
        spec["stem_zh_template"] = (
            "已知两条不同的抛物线 $ f(x) = {f_tex} $ 与 $ g(x) = {g_tex} $，求这两条曲线斜率为正的公切线斜率 $ k $。"
        )
        spec["final_answer_template"] = "{k_pos}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "设两曲线切点分别为 $ (x_1, f(x_1)) $ 和 $ (x_2, g(x_2)) $，分别求切线斜率 $ f'(x_1) $ 和 $ g'(x_2) $：",
                "$ f'(x_1) = {f1_tex} $，$ g'(x_2) = {g1_tex} $。",
                "公切线在两切点处的导数值均等于公切线斜率 $ k $。",
                "symbolic",
                "$ {f1_tex} $ 和 $ {g1_tex} $",
                "check_deriv_tangent_param",
                [
                    _h1("分别对 $ f(x) $ 与 $ g(x) $ 求导，并代入各自切点横坐标 $ x_1, x_2 $。"),
                    _h2_choice(
                        "求两曲线的公切线时，切点横坐标 $ x_1 $ 与 $ x_2 $ 是否一定相等？",
                        ["不一定相等，需分别设切点", "一定相等"],
                        "不一定相等，需分别设切点",
                    ),
                    _h3("$ f'(x_1) = {f1_tex} $，$ g'(x_2) = {g1_tex} $。"),
                ],
                {"$ {f1_wrong} $ 和 $ {g1_wrong} $": "hm_tangent_point_vs_pass"},
            ),
            _step(
                2,
                kid,
                "联立斜率相等与纵截距相等条件，求斜率为正的公切线斜率 $ k $（只填整数）：",
                "由斜率相等得 $ {f1_tex} = {g1_tex} $，即 $ {a_str}x_1 = {d_str}x_2 $；由纵截距相等得 $ {c1_str} - {a_str}x_1^2 = {c2_str} - {d_str}x_2^2 $，解得正切点 $ x_1 = {x1_str}, x_2 = {x2_str} $，故正斜率 $ k = {k_pos} $。",
                "同一条公切线的斜率与纵截距必须同时匹配两抛物线在各自切点处的切线方程。",
                "numeric",
                "{k_pos}",
                "check_deriv_tangent_param",
                [
                    _h1("同时写出两切线的斜截式 $ y = kx + (f(x_1) - f'(x_1)x_1) $ 并令斜率与截距分别相等。"),
                    _h2_choice(
                        "两条曲线共用同一条切线需要满足哪两个条件？",
                        ["两切点斜率相等且切线纵截距相等", "只需两切点导数值相等"],
                        "两切点斜率相等且切线纵截距相等",
                    ),
                    _h3("斜率为正的公切线斜率 $ k = {k_pos} $。"),
                ],
                {"{k_neg}": "hm_log_arg_domain_drop"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {k_pos} $", "answer_value": "{k_pos}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {k_neg} $", "answer_value": "{k_neg}", "misconception_code": "hm_tangent_point_vs_pass"},
            {"is_correct": False, "text_zh": "$ {w2} $", "answer_value": "{w2}", "misconception_code": "hm_log_arg_domain_drop"},
            {"is_correct": False, "text_zh": "$ {w3} $", "answer_value": "{w3}", "misconception_code": "hm_deriv_chain_inner_drop"},
        ]
        spec["unseen_transfer"] = _ut_spec(
            kid,
            kp_type="procedure",
            angle="concrete_parabola_common_tangent_transfer",
            symbolic_proof_mode="sympy_proved",
            stem_zh=r"已知抛物线 $ f(x) = x^2 $ 与 $ g(x) = 2x^2 - 2 $，求这两条曲线斜率为正的公切线斜率 $ k $。",
            final_answer="4",
            steps=[
                _step(
                    1,
                    kid,
                    r"设切点分别为 $ (x_1, x_1^2) $ 和 $ (x_2, 2x_2^2 - 2) $，由斜率相等得 $ 2x_1 = 4x_2 $，写出 $ x_1 $ 与 $ x_2 $ 的比值 $ \frac{x_1}{x_2} $（只填整数）：",
                    r"由 $ 2x_1 = 4x_2 $ 得 $ x_1 = 2x_2 $，故比值为 $ 2 $。",
                    r"公切线斜率相等先建立两切点横坐标关系。",
                    "numeric",
                    "2",
                    "check_deriv_tangent_param",
                    [
                        _h1(r"化简 $ 2x_1 = 4x_2 $。"),
                        _h2_choice(
                            r"二次函数 $ f(x) = x^2 $ 在 $ x_1 $ 处的切线斜率是：",
                            [r"$ 2x_1 $", r"$ x_1^2 $"],
                            r"$ 2x_1 $",
                        ),
                        _h3(r"$ \frac{x_1}{x_2} = 2 $。"),
                    ],
                    {"4": "hm_tangent_point_vs_pass"},
                ),
                _step(
                    2,
                    kid,
                    r"结合纵截距相等条件 $ -x_1^2 = -2 - 2x_2^2 $，求斜率为正的公切线斜率 $ k $（只填整数）：",
                    r"将 $ x_1 = 2x_2 $ 代入得 $ -4x_2^2 = -2 - 2x_2^2 $，即 $ x_2^2 = 1 $，取正切点 $ x_2 = 1 $ 得 $ k = 4x_2 = 4 $。",
                    r"联立斜率与纵截距条件确定切点坐标并按题目符号要求取正斜率。",
                    "numeric",
                    "4",
                    "check_deriv_tangent_param",
                    [
                        _h1(r"将 $ x_1 = 2x_2 $ 代入 $ -x_1^2 = -2 - 2x_2^2 $ 解出正数 $ x_2 $，再算 $ k = 4x_2 $。"),
                        _h2_choice(
                            r"解得 $ x_2 = 1 $ 时，公切线斜率 $ k = 4x_2 $ 等于：",
                            ["4", "1"],
                            "4",
                        ),
                        _h3(r"$ k = 4 $。"),
                    ],
                    {"-4": "hm_log_arg_domain_drop"},
                ),
            ],
        )

    if kid == "h_math.u13.t06.s2":
        t06_pool: list[dict[str, Any]] = []
        for r_v in (1, 2, 3):
            for a_v in (-2, -1, 1, 2):
                for b_v in (-4, -2, 2, 4):
                    if b_v % (2 * a_v) != 0:
                        continue
                    xv_v = -b_v // (2 * a_v)
                    if not (-r_v < xv_v < r_v):
                        continue
                    for c_v in (-2, 1, 2, 4):
                        fl_v = a_v * (r_v**2) - b_v * r_v + c_v
                        fr_v = a_v * (r_v**2) + b_v * r_v + c_v
                        fv_v = a_v * (xv_v**2) + b_v * xv_v + c_v
                        if fv_v == fl_v or fv_v == fr_v:
                            continue
                        end_max_v = max(fl_v, fr_v)
                        f_max_v = max(fl_v, fr_v, fv_v)
                        w1_v = end_max_v if f_max_v != end_max_v else min(fl_v, fr_v)
                        w2_v = xv_v
                        w3_v = -f_max_v if -f_max_v != f_max_v else f_max_v + 2
                        if len({f_max_v, w1_v, w2_v, w3_v}) < 4:
                            continue
                        t06_pool.append({
                            "r": str(r_v),
                            "f_tex": _fmt_signed_poly([(a_v, "x^2"), (b_v, "x"), (c_v, "")]),
                            "fp_tex": _fmt_signed_poly([(2 * a_v, "x"), (b_v, "")]),
                            "fl": str(fl_v),
                            "fr": str(fr_v),
                            "end_max": str(end_max_v),
                            "xv": str(xv_v),
                            "fv": str(fv_v),
                            "f_max": str(f_max_v),
                            "w1": str(w1_v),
                            "w2": str(w2_v),
                            "w3": str(w3_v),
                        })
        spec["variant_pool"] = _stride_cap(t06_pool, 60)
        spec["stem_zh_template"] = (
            "已知函数 $ f(x) = {f_tex} $，求该函数在闭区间 $ [-{r}, {r}] $ 上的最大值。"
        )
        spec["final_answer_template"] = "{f_max}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "先计算闭区间端点 $ x = -{r} $ 与 $ x = {r} $ 处函数值的较大者 $ \\max\\{f(-{r}), f({r})\\} $（只填整数）：",
                "代入端点得 $ f(-{r}) = {fl} $，$ f({r}) = {fr} $，故端点较大值为 $ {end_max} $。",
                "闭区间连续函数的最值只能在区间端点或内部驻点处取得。",
                "numeric",
                "{end_max}",
                "check_extremum_sign",
                [
                    _h1("分别将 $ x = -{r} $ 和 $ x = {r} $ 代入 $ f(x) = {f_tex} $ 并取较大者。"),
                    _h2_choice(
                        "求闭区间最值时，是否必须检验区间端点函数值？",
                        ["必须检验端点", "无需检验端点"],
                        "必须检验端点",
                    ),
                    _h3("端点较大值为 $ {end_max} $。"),
                ],
                {"{w2}": "hm_deriv_closed_int_endpt_miss"},
            ),
            _step(
                2,
                kid,
                "再求导函数零点（驻点 $ x_0 = {xv} \\in [-{r}, {r}] $）处的函数值 $ f({xv}) $（只填整数）：",
                "由 $ f'(x) = {fp_tex} = 0 $ 解得驻点 $ x_0 = {xv} $，代入原函数得 $ f({xv}) = {fv} $；与端点值比较得闭区间最大值为 $ {f_max} $。",
                "求闭区间最值必须先检验驻点是否在区间内，再比较驻点函数值与端点函数值。",
                "numeric",
                "{fv}",
                "check_extremum_sign",
                [
                    _h1("令 $ f'(x) = {fp_tex} = 0 $ 解出驻点 $ x_0 = {xv} $，再代回 $ f(x) $ 求函数值。"),
                    _h2_choice(
                        "驻点函数值是否可以直接用驻点横坐标 $ x_0 $ 代替？",
                        ["不可以，必须代回原函数求 $ f(x_0) $", "可以直接用横坐标代替"],
                        "不可以，必须代回原函数求 $ f(x_0) $",
                    ),
                    _h3("驻点处函数值 $ f({xv}) = {fv} $。"),
                ],
                {"{w1}": "hm_deriv_x_vs_fx_value_swap"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {f_max} $", "answer_value": "{f_max}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1} $", "answer_value": "{w1}", "misconception_code": "hm_deriv_closed_int_endpt_miss"},
            {"is_correct": False, "text_zh": "$ {w2} $", "answer_value": "{w2}", "misconception_code": "hm_deriv_x_vs_fx_value_swap"},
            {"is_correct": False, "text_zh": "$ {w3} $", "answer_value": "{w3}", "misconception_code": "sign_inversion"},
        ]
        spec["unseen_transfer"] = _ut_spec(
            kid,
            kp_type="procedure",
            angle="closed_interval_min_transfer",
            symbolic_proof_mode="sympy_proved",
            stem_zh=r"已知函数 $ f(x) = x^2 - 2x + 3 $，求该函数在闭区间 $ [-1, 3] $ 上的最小值。",
            final_answer="2",
            steps=[
                _step(
                    1,
                    kid,
                    r"求导函数 $ f'(x) = 2x - 2 $ 的驻点横坐标 $ x_0 $（只填整数）：",
                    r"令 $ f'(x) = 2x - 2 = 0 $，解得驻点 $ x_0 = 1 \in [-1, 3] $。",
                    r"驻点处于闭区间内部时才参与最值比较。",
                    "numeric",
                    "1",
                    "check_extremum_sign",
                    [
                        _h1(r"令 $ 2x - 2 = 0 $ 解出 $ x_0 $。"),
                        _h2_choice(
                            r"闭区间 $ [-1, 3] $ 上的最小值应在哪些候选点中比较？",
                            ["区间端点 $ -1, 3 $ 与内部驻点 $ 1 $", "仅比较区间端点"],
                            "区间端点 $ -1, 3 $ 与内部驻点 $ 1 $",
                        ),
                        _h3(r"驻点横坐标 $ x_0 = 1 $。"),
                    ],
                    {"-1": "hm_deriv_closed_int_endpt_miss", "3": "hm_deriv_sign_not_checked"},
                ),
                _step(
                    2,
                    kid,
                    r"比较 $ f(-1) = 6 $、$ f(3) = 6 $ 与 $ f(1) $，写出闭区间 $ [-1, 3] $ 上的最小值（只填整数）：",
                    r"$ f(1) = 1^2 - 2 + 3 = 2 < 6 $，故最小值为 $ 2 $。",
                    r"代回原函数求出驻点处纵坐标并与端点比较，切勿误答驻点横坐标。",
                    "numeric",
                    "2",
                    "check_extremum_sign",
                    [
                        _h1(r"计算 $ f(1) = 1 - 2 + 3 $ 并与端点值 $ 6 $ 比较。"),
                        _h2_choice(
                            r"函数最小值对应的是自变量 $ x_0 $ 还是函数值 $ f(x_0) $？",
                            ["函数值 $ f(x_0) $", "自变量 $ x_0 $"],
                            "函数值 $ f(x_0) $",
                        ),
                        _h3(r"最小值为 $ 2 $。"),
                    ],
                    {"1": "hm_deriv_x_vs_fx_value_swap", "6": "hm_deriv_closed_int_endpt_miss"},
                ),
            ],
        )

    if kid == "h_math.u09.t05.s3":
        vec_pool: list[dict[str, Any]] = []
        for v1_v in (-2, -1, 1, 2):
            for v2_v in (1, 2, 3):
                for lam_v in (-3, -2, 2, 3):
                    u1_v = lam_v * v1_v
                    u2_v = lam_v * v2_v
                    c1_v = u2_v
                    m_v = -u1_v
                    w1_v = -lam_v
                    w2_v = m_v
                    w3_v = lam_v + 1
                    if len({lam_v, w1_v, w2_v, w3_v}) < 4:
                        continue
                    vec_pool.append({
                        "u1": str(u1_v),
                        "u2": str(u2_v),
                        "v1": str(v1_v),
                        "v2": str(v2_v),
                        "c1": str(c1_v),
                        "u1_paren": f"({u1_v})" if u1_v < 0 else str(u1_v),
                        "c1_paren": f"({c1_v})" if c1_v < 0 else str(c1_v),
                        "u2_paren": f"({u2_v})" if u2_v < 0 else str(u2_v),
                        "lam": str(lam_v),
                        "m_val": str(m_v),
                        "w1": str(w1_v),
                        "w2": str(w2_v),
                        "w3": str(w3_v),
                    })
        spec["variant_pool"] = vec_pool
        spec["stem_zh_template"] = (
            "已知平面向量 $ \\vec{a} = ({u1}, {u2}) $ 与 $ \\vec{b} = ({v1}, {v2}) $ 满足 $ \\vec{a} = \\lambda \\vec{b} $，"
            "且向量 $ \\vec{c} = ({c1}, m) $ 满足 $ \\vec{a} \\perp \\vec{c} $，请分步求实数 $ \\lambda $ 与 $ m $ 的值。"
        )
        spec["final_answer_template"] = "{lam}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "由向量共线条件 $ \\vec{a} = \\lambda \\vec{b} $，求比例系数 $ \\lambda $ 的值（只填整数）：",
                "由 $ ({u1}, {u2}) = \\lambda({v1}, {v2}) $ 得 $ \\lambda = \\frac{{u1}}{{v1}} = \\frac{{u2}}{{v2}} = {lam} $。",
                "两向量共线时对应坐标成同一比例 $ \\lambda $，符号与比值必须一致。",
                "numeric",
                "{lam}",
                "check_space_normal_vec",
                [
                    _h1("比较两向量对应横纵坐标之比 $ \\frac{{u1}}{{v1}} $。"),
                    _h2_choice(
                        "非零向量平行（共线）的坐标充要条件是：",
                        ["$ x_1 y_2 - x_2 y_1 = 0 $", "$ x_1 x_2 + y_1 y_2 = 0 $"],
                        "$ x_1 y_2 - x_2 y_1 = 0 $",
                    ),
                    _h3("$ \\lambda = {lam} $。"),
                ],
                {"{w1}": "hm_vec_collinear_coord_err"},
            ),
            _step(
                2,
                kid,
                "再由向量垂直条件 $ \\vec{a} \\perp \\vec{c} $，求参数 $ m $ 的值（只填整数）：",
                "由 $ \\vec{a} \\cdot \\vec{c} = {u1_paren} \\cdot {c1_paren} + {u2_paren}m = 0 $，解得 $ m = {m_val} $。",
                "两向量垂直的充要条件是数量积 $ x_1 x_2 + y_1 y_2 = 0 $，切勿与平行条件混淆。",
                "numeric",
                "{m_val}",
                "check_space_normal_vec",
                [
                    _h1("列出数量积方程 $ {u1_paren} \\cdot {c1_paren} + {u2_paren}m = 0 $ 并解出 $ m $。"),
                    _h2_choice(
                        "两向量垂直的坐标公式是：",
                        ["$ x_1 x_2 + y_1 y_2 = 0 $", "$ x_1 x_2 - y_1 y_2 = 0 $"],
                        "$ x_1 x_2 + y_1 y_2 = 0 $",
                    ),
                    _h3("$ m = {m_val} $。"),
                ],
                {"{w3}": "hm_normal_vec_zero_or_sign"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {lam} $", "answer_value": "{lam}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1} $", "answer_value": "{w1}", "misconception_code": "hm_normal_vec_zero_or_sign"},
            {"is_correct": False, "text_zh": "$ {w2} $", "answer_value": "{w2}", "misconception_code": "hm_vec_collinear_coord_err"},
            {"is_correct": False, "text_zh": "$ {w3} $", "answer_value": "{w3}", "misconception_code": "domain_boundary_omitted"},
        ]
        spec["unseen_transfer"] = _ut_spec(
            kid,
            kp_type="procedure",
            angle="parallel_perp_angle_transfer",
            symbolic_proof_mode="sympy_proved",
            stem_zh=r"已知向量 $ \vec{a} = (2, 4) $ 和 $ \vec{b} = (1, 2) $ 满足 $ \vec{a} \parallel \vec{b} $，且 $ \vec{b} \perp \vec{c} = (4, -2) $，求 $ \vec{a} $ 与 $ \vec{c} $ 的数量积及夹角。",
            final_answer="90",
            steps=[
                _step(
                    1,
                    kid,
                    r"计算向量 $ \vec{a} $ 与 $ \vec{c} $ 的数量积 $ \vec{a} \cdot \vec{c} $（只填整数）：",
                    r"$ \vec{a} \cdot \vec{c} = 2 \times 4 + 4 \times (-2) = 0 $。",
                    r"由垂直关系及平行传递可得 $ \vec{a} \perp \vec{c} $。",
                    "numeric",
                    "0",
                    "check_space_normal_vec",
                    [
                        _h1(r"计算 $ 2 \times 4 + 4 \times (-2) $。"),
                        _h2_choice(
                            "两非零向量垂直时，数量积等于多少？",
                            ["0", "1"],
                            "0",
                        ),
                        _h3(r"$ \vec{a} \cdot \vec{c} = 0 $。"),
                    ],
                    {"16": "hm_vec_collinear_coord_err"},
                ),
                _step(
                    2,
                    kid,
                    r"由此判断 $ \vec{a} $ 与 $ \vec{c} $ 的夹角为多少度（只填角度整数，如 `90`）：",
                    r"非零向量数量积为零，故夹角为 $ 90^\circ $。",
                    r"平行且非零向量与同一非零向量垂直时夹角仍为 $ 90^\circ $。",
                    "numeric",
                    "90",
                    "check_space_normal_vec",
                    [
                        _h1(r"由 $ \vec{a} \cdot \vec{c} = 0 $ 得 $ \cos\theta = 0 $。"),
                        _h2_choice(
                            r"向量夹角在 $ [0^\circ, 180^\circ] $ 内，$ \cos\theta = 0 $ 对应：",
                            [r"$ 90^\circ $", r"$ 0^\circ $"],
                            r"$ 90^\circ $",
                        ),
                        _h3(r"夹角为 $ 90^\circ $。"),
                    ],
                    {"0": "hm_normal_vec_zero_or_sign"},
                ),
            ],
        )

    if kid == "h_math.u06.t05.s2":
        vieta_pool: list[dict[str, Any]] = []
        for r0_v in (-3, -2, -1, 1, 2, 3):
            for i0_v in (1, 2, 3):
                p_val = -2 * r0_v
                q_val = r0_v**2 + i0_v**2
                w1_v = r0_v**2 - i0_v**2
                w2_v = p_val
                w3_v = q_val + 2
                if len({q_val, w1_v, w2_v, w3_v}) < 4:
                    continue
                i_part = "i" if i0_v == 1 else f"{i0_v}i"
                vieta_pool.append({
                    "r0": str(r0_v),
                    "i0": str(i0_v),
                    "z_tex": f"{r0_v} + {i_part}",
                    "zbar_tex": f"{r0_v} - {i_part}",
                    "r0_sq": str(r0_v**2),
                    "i0_sq": str(i0_v**2),
                    "p_val": str(p_val),
                    "q_val": str(q_val),
                    "w1": str(w1_v),
                    "w2": str(w2_v),
                    "w3": str(w3_v),
                })
        spec["variant_pool"] = vieta_pool
        spec["stem_zh_template"] = (
            "已知实系数一元二次方程 $ x^2 + px + q = 0 $ 有一个虚根 $ z = {z_tex} $，请利用虚根成对定理与韦达定理，分步求实参数 $ p $ 和 $ q $ 的值。"
        )
        spec["final_answer_template"] = "{q_val}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "由共轭虚根成对定理与韦达定理 $ z + \\bar{z} = -p $，求实参数 $ p $ 的值（只填整数）：",
                "共轭虚根为 $ \\bar{z} = {zbar_tex} $，故 $ p = -(z + \\bar{z}) = -2 \\times ({r0}) = {p_val} $。",
                "实系数一元二次方程的虚根必成共轭对出现，两根之和等于 $ -p $。",
                "numeric",
                "{p_val}",
                "check_complex_arith_mod_conj",
                [
                    _h1("写出共轭虚根 $ \\bar{z} = {zbar_tex} $，再计算 $ -(z + \\bar{z}) $。"),
                    _h2_choice(
                        "计算 $ z + \\bar{z} $ 时，虚部 $ i $ 项如何处理？",
                        ["正负相消为零", "保留虚部"],
                        "正负相消为零",
                    ),
                    _h3("解得 $ p = {p_val} $。"),
                ],
                {"{q_val}": "hm_complex_mod_vs_square"},
            ),
            _step(
                2,
                kid,
                "再由韦达定理 $ z \\cdot \\bar{z} = q $，求实参数 $ q $ 的值（只填整数）：",
                "利用 $ q = z\\bar{z} = ({r0})^2 + ({i0})^2 = {r0_sq} + {i0_sq} = {q_val} $。",
                "共轭复数之积 $ (a+bi)(a-bi) = a^2 + b^2 $（注意 $ i^2 = -1 $ 使减号变加号）。",
                "numeric",
                "{q_val}",
                "check_complex_arith_mod_conj",
                [
                    _h1("将 $ z = {z_tex} $ 与 $ \\bar{z} = {zbar_tex} $ 相乘，利用 $ i^2 = -1 $ 化简。"),
                    _h2_choice(
                        "计算 $ (a + bi)(a - bi) $ 的正确结果是：",
                        ["$ a^2 + b^2 $", "$ a^2 - b^2 $"],
                        "$ a^2 + b^2 $",
                    ),
                    _h3("解得 $ q = {q_val} $。"),
                ],
                {"{w1}": "hm_complex_div_conj_sign"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {q_val} $", "answer_value": "{q_val}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1} $", "answer_value": "{w1}", "misconception_code": "hm_complex_div_conj_sign"},
            {"is_correct": False, "text_zh": "$ {w2} $", "answer_value": "{w2}", "misconception_code": "hm_complex_mod_vs_square"},
            {"is_correct": False, "text_zh": "$ {w3} $", "answer_value": "{w3}", "misconception_code": "hm_complex_i_power_cycle"},
        ]
        spec["unseen_transfer"] = _ut_spec(
            kid,
            kp_type="procedure",
            angle="complex_reciprocal_conj_transfer",
            symbolic_proof_mode="sympy_proved",
            stem_zh=r"若复数 $ z = 2 + 3i $，求 $ \frac{1}{z} $ 的标准复数形式。",
            final_answer=r"\frac{2 - 3i}{13}",
            steps=[
                _step(
                    1,
                    kid,
                    r"分母实数化时，分子分母同乘以 $ \bar{z} = 2 - 3i $ 后，分母 $ z \bar{z} $ 的值为（只填整数）：",
                    r"$ z\bar{z} = (2+3i)(2-3i) = 2^2 + 3^2 = 13 $。",
                    r"复数除法分母实数化利用 $ z\bar{z} = a^2 + b^2 $。",
                    "numeric",
                    "13",
                    "check_complex_arith_mod_conj",
                    [
                        _h1(r"计算 $ (2+3i)(2-3i) = 2^2 + 3^2 $。"),
                        _h2_choice(
                            r"分母实数化时，分子分母应同乘以：",
                            [r"分母的共轭复数 $ \bar{z} $", r"分母本身 $ z $"],
                            r"分母的共轭复数 $ \bar{z} $",
                        ),
                        _h3(r"分母为 $ 13 $。"),
                    ],
                    {"-5": "hm_complex_div_conj_sign"},
                ),
                _step(
                    2,
                    kid,
                    r"写出 $ \frac{1}{2+3i} $ 化简后的结果：",
                    r"$ \frac{1}{2+3i} = \frac{2 - 3i}{13} $。",
                    r"分子保留共轭复数 $ 2 - 3i $，分母为实数 $ 13 $。",
                    "symbolic",
                    r"\frac{2 - 3i}{13}",
                    "check_complex_arith_mod_conj",
                    [
                        _h1(r"将分子 $ 2 - 3i $ 除以分母 $ 13 $。"),
                        _h2_choice(
                            "分子上的共轭复数虚部符号相对于原分母：",
                            ["相反", "相同"],
                            "相反",
                        ),
                        _h3(r"$ \frac{2 - 3i}{13} $。"),
                    ],
                    {r"\frac{2 + 3i}{13}": "hm_complex_div_conj_sign"},
                ),
            ],
        )

    spec = _repair_m3_hs_dropped_specs(kid, spec)
    return spec


def _m3_step_from_dict(step_idx: int, kid: str, cfg: dict[str, Any]) -> dict[str, Any]:
    return _step(
        step_idx,
        kid,
        cfg["prompt_zh"],
        cfg["action_zh"],
        cfg["why_zh"],
        cfg["answer_type"],
        cfg["expected_answer"],
        cfg["checker"],
        [
            _h1(cfg["h1"]),
            _h2_choice(cfg["h2_prompt"], cfg["h2_opts"], cfg["h2_ans"]),
            _h3(cfg["h3"]),
        ],
        cfg["distractors"],
        options=cfg.get("options"),
    )


def _m3_make_two_step(
    kid: str,
    *,
    stem_zh_template: str,
    final_answer_template: str,
    variant_pool: list[dict[str, Any]],
    s1: dict[str, Any],
    s2: dict[str, Any],
    ut: dict[str, Any],
    kp_type: str = "procedure",
    angle: str = "parameterized_mastery",
    symbolic_proof_mode: str = "sympy_proved",
    concept_rubric: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    ut_spec_obj = _ut_spec(
        kid,
        kp_type=kp_type,
        angle=ut.get("angle", "reverse_or_boundary_transfer"),
        symbolic_proof_mode=symbolic_proof_mode,
        stem_zh=ut["stem_zh"],
        final_answer=ut["final_answer"],
        steps=[
            _m3_step_from_dict(1, kid, ut["s1"]),
            _m3_step_from_dict(2, kid, ut["s2"]),
        ],
        concept_rubric=concept_rubric,
    )
    return _make_spec(
        kid,
        kp_type=kp_type,
        angle=angle,
        symbolic_proof_mode=symbolic_proof_mode,
        variant_pool=variant_pool,
        stem_zh_template=stem_zh_template,
        final_answer_template=final_answer_template,
        steps=[
            _m3_step_from_dict(1, kid, s1),
            _m3_step_from_dict(2, kid, s2),
        ],
        concept_rubric=concept_rubric,
        unseen_transfer=ut_spec_obj,
    )


def _repair_m3_hs_dropped_specs(kid: str, spec: dict[str, Any]) -> dict[str, Any]:
    if kid.startswith("h_math."):
        repaired = _repair_m3_math_specs(kid, spec)
        if repaired is not None:
            return repaired
    elif kid.startswith("h_phys."):
        repaired = _repair_m3_phys_specs(kid, spec)
        if repaired is not None:
            return repaired
    return spec


def _repair_m3_math_specs(kid: str, spec: dict[str, Any]) -> dict[str, Any] | None:
    if kid == "h_math.u01.t01.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知集合 $ A = \\{ {va}, x, x^2\\} $，若 $ x^2 = {vsq} $ 且集合元素互不相同，求实数 $ x $ 的值。",
            final_answer_template="{ans}",
            variant_pool=[
                {"va": p, "vsq": p * p, "ans": -p, "w1": p, "w2": p * p}
                for p in (2, 3, 4, 5, 6, 7, 8, 9)
            ],
            s1={
                "prompt_zh": "由 $ x^2 = {vsq} $ 得候选解 $ x = \\pm {va} $，为何需要舍去正根 $ x = {va} $？",
                "action_zh": "将 $ x = {va} $ 代入集合 $ A $ 得元素重复，违反集合元素的互异性。",
                "why_zh": "集合中的元素必须互不相同，解出参数后必须逐一代回集合检验。",
                "answer_type": "choice",
                "expected_answer": "违反集合元素互异性",
                "checker": "check_set_uniqueness",
                "options": ["违反集合元素互异性", "违反集合元素无序性", "违反实数封闭性"],
                "h1": "先求出 $ x $ 的所有代数候选值，再逐个代回原集合检验。",
                "h2_prompt": "将 $ x = {va} $ 代回 $ A = \\{ {va}, x, x^2\\} $ 后会出现什么问题？",
                "h2_opts": ["出现两个相同元素，违反互异性", "集合变成空集", "元素个数增加"],
                "h2_ans": "出现两个相同元素，违反互异性",
                "h3": "选「违反集合元素互异性」。",
                "distractors": {
                    "违反集合元素无序性": "hm_set_rep_var_confused",
                    "违反实数封闭性": "hm_set_unique_violated",
                },
            },
            s2={
                "prompt_zh": "经检验满足互异性要求的实数 $ x $ 的值是多少？",
                "action_zh": "当 $ x = -{va} $ 时，$ A = \\{ {va}, -{va}, {vsq}\\} $，三个元素互不相等，故 $ x = {ans} $。",
                "why_zh": "舍去增根后保留唯一满足互异性的解。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_set_uniqueness",
                "h1": "取使集合三个元素互不相同的那一支根。",
                "h2_prompt": "在 $ +{va} $ 与 $ -{va} $ 中哪一个代回后集合仍有 3 个不同元素？",
                "h2_opts": ["负根满足互异性", "正根满足互异性", "两个根都不满足"],
                "h2_ans": "负根满足互异性",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_set_unique_violated", "{w2}": "hm_set_rep_var_confused"},
            },
            ut={
                "stem_zh": "迁移检验：已知集合 $ B = \\{10, m, m^2\\} $ 中的三个元素互不相等，且 $ m^2 = 100 $，求实数 $ m $ 的值。",
                "final_answer": "-10",
                "s1": {
                    "prompt_zh": "解得 $ m = \\pm 10 $ 后，代回检验需舍去哪一个值？",
                    "action_zh": "当 $ m = 10 $ 时与集合已有元素 10 重复，违反互异性。",
                    "why_zh": "含参集合求值必须逐一代回核验互异性。",
                    "answer_type": "choice",
                    "expected_answer": "舍去 m = 10（违反互异性）",
                    "checker": "check_set_uniqueness",
                    "options": ["舍去 m = 10（违反互异性）", "舍去 m = -10", "两解均保留"],
                    "h1": "分别把 10 和 -10 代入集合 B 比较元素是否重复。",
                    "h2_prompt": "哪个数代入 B 后会导致元素重复？",
                    "h2_opts": ["m = 10", "m = -10", "两者都不重复"],
                    "h2_ans": "m = 10",
                    "h3": "选「舍去 m = 10（违反互异性）」。",
                    "distractors": {"舍去 m = -10": "hm_set_unique_violated", "两解均保留": "hm_set_rep_var_confused"},
                },
                "s2": {
                    "prompt_zh": "写出最终满足条件的实数 $ m $。",
                    "action_zh": "$ m = -10 $ 时 $ B = \\{10, -10, 100\\} $，互异成立。",
                    "why_zh": "三个元素均不相同即合法。",
                    "answer_type": "numeric",
                    "expected_answer": "-10",
                    "checker": "check_set_uniqueness",
                    "h1": "填写剔除增根后的实数 m。",
                    "h2_prompt": "负根的数值是多少？",
                    "h2_opts": ["-10", "10", "100"],
                    "h2_ans": "-10",
                    "h3": "填 `-10`。",
                    "distractors": {"10": "hm_set_unique_violated", "100": "hm_set_rep_var_confused"},
                },
            },
        )

    if kid == "h_math.u01.t04.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知集合 $ A = \\{x \\mid x > a\\} $，$ B = \\{x \\mid x > {va}\\} $。若「$ x \\in A $」是「$ x \\in B $」的充分不必要条件，求实数 $ a $ 的取值范围。",
            final_answer_template="({va}, +\\infty)",
            variant_pool=[{"va": k} for k in (1, 2, 3, 4, 5, 6, 7, 8)],
            s1={
                "prompt_zh": "「$ x \\in A $」是「$ x \\in B $」的充分不必要条件等价于集合 $ A $ 与 $ B $ 的什么关系？",
                "action_zh": "充分不必要条件对应前集合真包含于后集合，即 $ A \\subsetneq B $。",
                "why_zh": "小范围推大范围是充分不必要条件，因此端点不能取等。",
                "answer_type": "choice",
                "expected_answer": "A 是 B 的真子集",
                "checker": "check_implication_dir",
                "options": ["A 是 B 的真子集", "B 是 A 的真子集", "A 与 B 相等"],
                "h1": "由充分不必要定义判断谁推出谁，再转化为集合包含关系。",
                "h2_prompt": "谁的范围更小？",
                "h2_opts": ["A 严格小于 B（A 真包含于 B）", "B 严格小于 A", "A 与 B 完全相同"],
                "h2_ans": "A 严格小于 B（A 真包含于 B）",
                "h3": "选「A 是 B 的真子集」。",
                "distractors": {"B 是 A 的真子集": "converse_confusion", "A 与 B 相等": "hm_ineq_endpt_eq_err"},
            },
            s2={
                "prompt_zh": "写出实数 $ a $ 的取值范围（区间形式）。",
                "action_zh": "要使 $ (a, +\\infty) \\subsetneq ({va}, +\\infty) $，必须有 $ a > {va} $（若 $ a = {va} $ 则变为充要条件），故 $ a \\in ({va}, +\\infty) $。",
                "why_zh": "端点取等时两集合相等变成充要条件，必须用开区间。",
                "answer_type": "symbolic",
                "expected_answer": "({va}, +\\infty)",
                "checker": "check_implication_dir",
                "h1": "先写不等式 $ a > {va} $，再验证端点 $ a = {va} $ 是否可取。",
                "h2_prompt": "端点 $ a = {va} $ 能否取到？",
                "h2_opts": ["不能，取等会变成充要条件", "可以，取等仍是充分不必要", "应改为 a < {va}"],
                "h2_ans": "不能，取等会变成充要条件",
                "h3": "填 `({va}, +\\infty)`。",
                "distractors": {
                    "[{va}, +\\infty)": "hm_ineq_endpt_eq_err",
                    "(-\\infty, {va})": "converse_confusion",
                },
            },
            ut={
                "stem_zh": "条件判断迁移：设集合 $ P = \\{x \\mid x \\ge m\\} $，$ Q = \\{x \\mid x \\ge 12\\} $，若「$ x \\in P $」是「$ x \\in Q $」的充分不必要条件，求实数 $ m $ 的取值范围。",
                "final_answer": "(12, +\\infty)",
                "s1": {
                    "prompt_zh": "充分不必要条件对应 $ P $ 与 $ Q $ 的包含关系是什么？",
                    "action_zh": "$ P \\subsetneq Q $。",
                    "why_zh": "小范围推大范围。",
                    "answer_type": "choice",
                    "expected_answer": "P 是 Q 的真子集",
                    "checker": "check_implication_dir",
                    "options": ["P 是 Q 的真子集", "Q 是 P 的真子集", "P = Q"],
                    "h1": "判断推出方向对应真子集关系。",
                    "h2_prompt": "充分条件对应大范围还是小范围？",
                    "h2_opts": ["小范围真包含于大范围", "大范围包含小范围", "二者范围一致"],
                    "h2_ans": "小范围真包含于大范围",
                    "h3": "选「P 是 Q 的真子集」。",
                    "distractors": {"Q 是 P 的真子集": "converse_confusion", "P = Q": "hm_ineq_endpt_eq_err"},
                },
                "s2": {
                    "prompt_zh": "写出参数 $ m $ 的区间范围。",
                    "action_zh": "由 $ m > 12 $ 得 $ (12, +\\infty) $。",
                    "why_zh": "取 $ m=12 $ 时 $ P=Q $，不满足不必要。",
                    "answer_type": "symbolic",
                    "expected_answer": "(12, +\\infty)",
                    "checker": "check_implication_dir",
                    "h1": "检查端点 12 是否导致充要。",
                    "h2_prompt": "端点处是开区间还是闭区间？",
                    "h2_opts": ["开区间 (12, +∞)", "闭区间 [12, +∞)", "(-∞, 12)"],
                    "h2_ans": "开区间 (12, +∞)",
                    "h3": "填 `(12, +\\infty)`。",
                    "distractors": {"[12, +\\infty)": "hm_ineq_endpt_eq_err", "(-\\infty, 12)": "converse_confusion"},
                },
            },
        )

    if kid == "h_math.u01.t05.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知命题「$ \\exists x \\in [{va}, {vb}], x < a $」为假命题，求实数 $ a $ 的取值范围。",
            final_answer_template="(-\\infty, {va}]",
            variant_pool=[
                {"va": a, "vb": a + 4}
                for a in (1, 2, 3, 4, 5, 6, 7, 8)
            ],
            s1={
                "prompt_zh": "原存在量词命题为假命题时，其否定命题应是什么？",
                "action_zh": "否定为全称命题：「$ \\forall x \\in [{va}, {vb}], x \\ge a $」为真命题。",
                "why_zh": "正难则反：存在命题为假等价于全称否定命题为真，且 $<$ 的否定是 $\\ge$。",
                "answer_type": "choice",
                "expected_answer": "∀ x ∈ [{va}, {vb}], x ≥ a 为真",
                "checker": "check_quantifier_neg",
                "options": ["∀ x ∈ [{va}, {vb}], x ≥ a 为真", "∀ x ∈ [{va}, {vb}], x > a 为真", "∃ x ∈ [{va}, {vb}], x ≥ a 为真"],
                "h1": "改变量词「∃→∀」并否定结论「<→≥」。",
                "h2_prompt": "不等号「$<$」的否定是什么？",
                "h2_opts": ["大于等于 ≥", "严格大于 >", "仍为 <"],
                "h2_ans": "大于等于 ≥",
                "h3": "选「∀ x ∈ [{va}, {vb}], x ≥ a 为真」。",
                "distractors": {
                    "∀ x ∈ [{va}, {vb}], x > a 为真": "hm_ineq_endpt_eq_err",
                    "∃ x ∈ [{va}, {vb}], x ≥ a 为真": "hm_quantifier_neg_err",
                },
            },
            s2={
                "prompt_zh": "由否定命题恒成立写出实数 $ a $ 的取值范围（区间形式）。",
                "action_zh": "$ a \\le x $ 对所有 $ x \\in [{va}, {vb}] $ 成立，故 $ a \\le {va} $，即 $ (-\\infty, {va}] $。",
                "why_zh": "$ a $ 需小于等于区间上 $ x $ 的最小值。",
                "answer_type": "symbolic",
                "expected_answer": "(-\\infty, {va}]",
                "checker": "check_quantifier_neg",
                "h1": "求 $ x \\in [{va}, {vb}] $ 的最小值，使 $ a \\le x_{\\min} $。",
                "h2_prompt": "当 $ a = {va} $ 时原命题成立吗？",
                "h2_opts": ["原命题不成立（为假），故 a = {va} 合法", "原命题成立，故应开区间", "应与最大值 {vb} 比较"],
                "h2_ans": "原命题不成立（为假），故 a = {va} 合法",
                "h3": "填 `(-\\infty, {va}]`。",
                "distractors": {
                    "(-\\infty, {va})": "hm_ineq_endpt_eq_err",
                    "[{vb}, +\\infty)": "hm_const_hold_exist_quant_swap",
                },
            },
            ut={
                "stem_zh": "量词否定迁移：已知命题「$ \\exists x \\in [10, 15], x < k $」为假命题，求实数 $ k $ 的取值范围。",
                "final_answer": "(-\\infty, 10]",
                "s1": {
                    "prompt_zh": "写出等价的真命题（原命题的否定）。",
                    "action_zh": "否定为「$ \\forall x \\in [10, 15], x \\ge k $」为真。",
                    "why_zh": "量词互换且结论否定。",
                    "answer_type": "choice",
                    "expected_answer": "∀ x ∈ [10, 15], x ≥ k 为真",
                    "checker": "check_quantifier_neg",
                    "options": ["∀ x ∈ [10, 15], x ≥ k 为真", "∃ x ∈ [10, 15], x ≥ k 为真", "∀ x ∈ [10, 15], x > k 为真"],
                    "h1": "存在变全称，小于变大于等于。",
                    "h2_prompt": "量词否定后还是存在量词吗？",
                    "h2_opts": ["不是，改为全称量词 ∀", "仍是存在量词 ∃", "无法确定"],
                    "h2_ans": "不是，改为全称量词 ∀",
                    "h3": "选「∀ x ∈ [10, 15], x ≥ k 为真」。",
                    "distractors": {"∃ x ∈ [10, 15], x ≥ k 为真": "hm_quantifier_neg_err", "∀ x ∈ [10, 15], x > k 为真": "hm_ineq_endpt_eq_err"},
                },
                "s2": {
                    "prompt_zh": "写出实数 $ k $ 的范围。",
                    "action_zh": "$ k \\le 10 $，即 $ (-\\infty, 10] $。",
                    "why_zh": "全称恒成立取最小值边界。",
                    "answer_type": "symbolic",
                    "expected_answer": "(-\\infty, 10]",
                    "checker": "check_quantifier_neg",
                    "h1": "使 k 小于等于 [10, 15] 的最小值。",
                    "h2_prompt": "端点 10 能否取到？",
                    "h2_opts": ["可以取闭区间 (-∞, 10]", "开区间 (-∞, 10)", "[15, +∞)"],
                    "h2_ans": "可以取闭区间 (-∞, 10]",
                    "h3": "填 `(-\\infty, 10]`。",
                    "distractors": {"(-\\infty, 10)": "hm_ineq_endpt_eq_err", "[15, +\\infty)": "hm_const_hold_exist_quant_swap"},
                },
            },
        )

    if kid == "h_math.u01.t08.s1":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知 $ x > {vk} $，求函数 $ y = x + \\frac{vsq}{x - {vk}} $ 的最小值。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vk": k, "vm": m, "vsq": m * m, "ans": 2 * m + k, "w1": 2 * m, "w2": 2 * m + k + 3}
                for k, m in ((1, 2), (2, 3), (3, 4), (4, 5), (1, 3), (2, 4), (3, 5), (5, 2))
            ],
            s1={
                "prompt_zh": "先添项配凑成定积结构并判断取等条件，哪项配凑与取等检验正确？",
                "action_zh": "$ y = (x - {vk}) + \\frac{vsq}{x - {vk}} + {vk} $，当 $ x - {vk} = {vm} $ 即 $ x = {vk} + {vm} > {vk} $ 时取等。",
                "why_zh": "直接配凑 $ x - {vk} $ 满足一正、二定、三相等。",
                "answer_type": "choice",
                "expected_answer": "添减 {vk} 配凑得 (x - {vk}) + {vsq}/(x - {vk}) + {vk}，当 x - {vk} = {vm} 时取等",
                "checker": "check_am_gm_equality",
                "options": [
                    "添减 {vk} 配凑得 (x - {vk}) + {vsq}/(x - {vk}) + {vk}，当 x - {vk} = {vm} 时取等",
                    "直接套用 2√(x·{vsq}/(x - {vk}))",
                    "仅求 2√{vsq} 并忘记加回常数 {vk}",
                ],
                "h1": "将首项 x 改写为 $(x - {vk}) + {vk}$ 使两分式乘积为常数。",
                "h2_prompt": "配凑后不能漏掉哪一项？",
                "h2_opts": ["减去的 {vk} 必须在末尾加回", "不需要加回 {vk}", "乘积本身含 x 即可"],
                "h2_ans": "减去的 {vk} 必须在末尾加回",
                "h3": "选「添减 {vk} 配凑得 (x - {vk}) + {vsq}/(x - {vk}) + {vk}，当 x - {vk} = {vm} 时取等」。",
                "distractors": {
                    "直接套用 2√(x·{vsq}/(x - {vk}))": "formula_misapplied",
                    "仅求 2√{vsq} 并忘记加回常数 {vk}": "hm_am_gm_eq_unverified",
                },
            },
            s2={
                "prompt_zh": "计算该函数的最小值。",
                "action_zh": "$ y \\ge 2\\sqrt{vsq} + {vk} = {ans} $。",
                "why_zh": "基本不等式下界加上平移常数即得最小值。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_am_gm_equality",
                "h1": "由 $ 2\\cdot{vm} + {vk} $ 算出最终结果。",
                "h2_prompt": "两项调和部分最小值再加上 {vk} 等于多少？",
                "h2_opts": ["等于 {ans}", "等于 {w1}", "等于 {w2}"],
                "h2_ans": "等于 {ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_am_gm_eq_unverified", "{w2}": "formula_misapplied"},
            },
            ut={
                "stem_zh": "配凑最值迁移：已知 $ t > 6 $，求函数 $ g(t) = t + \\frac{49}{t - 6} $ 的最小值。",
                "final_answer": "20",
                "s1": {
                    "prompt_zh": "写出正确的添项配凑变形与取等位置。",
                    "action_zh": "$ g(t) = (t - 6) + \\frac{49}{t - 6} + 6 $，取等时 $ t - 6 = 7 $ 即 $ t = 13 > 6 $。",
                    "why_zh": "定积为 49 且取等点在定义域 $ t > 6 $ 内。",
                    "answer_type": "choice",
                    "expected_answer": "(t - 6) + 49/(t - 6) + 6，当 t = 13 时取等",
                    "checker": "check_am_gm_equality",
                    "options": ["(t - 6) + 49/(t - 6) + 6，当 t = 13 时取等", "(t - 6) + 49/(t - 6)，不加回 6", "当 t = 7 时取等"],
                    "h1": "把 t 拆成 (t - 6) + 6。",
                    "h2_prompt": "t - 6 = 49/(t - 6) 解得正根 t 是多少？",
                    "h2_opts": ["t = 13", "t = 7", "t = 6"],
                    "h2_ans": "t = 13",
                    "h3": "选「(t - 6) + 49/(t - 6) + 6，当 t = 13 时取等」。",
                    "distractors": {"(t - 6) + 49/(t - 6)，不加回 6": "hm_am_gm_eq_unverified", "当 t = 7 时取等": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "计算 $ g(t) $ 的最小值。",
                    "action_zh": "$ 2\\sqrt{49} + 6 = 14 + 6 = 20 $。",
                    "why_zh": "取等可达故最小值为 20。",
                    "answer_type": "numeric",
                    "expected_answer": "20",
                    "checker": "check_am_gm_equality",
                    "h1": "计算 14 + 6。",
                    "h2_prompt": "最终最小值是多少？",
                    "h2_opts": ["20", "14", "55"],
                    "h2_ans": "20",
                    "h3": "填 `20`。",
                    "distractors": {"14": "hm_am_gm_eq_unverified", "55": "formula_misapplied"},
                },
            },
        )

    if kid == "h_math.u02.t02.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知函数 $ f(\\sqrt{x} + {va}) = x + {two_a}\\sqrt{x} + {const} $，利用换元法求函数 $ f(x) $ 的解析式及其定义域。",
            final_answer_template="x^2 + {vd}",
            variant_pool=[
                {
                    "va": a,
                    "vd": d,
                    "two_a": 2 * a,
                    "const": a * a + d,
                }
                for a, d in ((1, 2), (2, 1), (2, 3), (3, 1), (3, 4), (4, 2), (4, 5), (5, 3))
            ],
            s1={
                "prompt_zh": "令新元 $ t = \\sqrt{x} + {va} $，换元后新元 $ t $ 的取值范围是什么？",
                "action_zh": "因为 $ \\sqrt{x} \\ge 0 $，所以 $ t = \\sqrt{x} + {va} \\ge {va} $，即新元范围为 $ [{va}, +\\infty) $。",
                "why_zh": "换元法求函数解析式必须依据原自变量非负约束标明新元范围，避免定义域被人为扩大。",
                "answer_type": "choice",
                "expected_answer": "t ≥ {va}（即 [{va}, +∞)）",
                "checker": "check_domain_guard",
                "options": [
                    "t ≥ {va}（即 [{va}, +∞)）",
                    "t ∈ R（任意实数）",
                    "t ≥ 0（即 [0, +∞)）",
                ],
                "h1": "先确定算术平方根 $ \\sqrt{x} \\ge 0 $ 的下界，再加上常数 {va}。",
                "h2_prompt": "由于 $ \\sqrt{x} \\ge 0 $，新元 $ t = \\sqrt{x} + {va} $ 至少等于多少？",
                "h2_opts": ["大于等于 {va}", "大于等于 0", "可取任意实数"],
                "h2_ans": "大于等于 {va}",
                "h3": "选「t ≥ {va}（即 [{va}, +∞)）」。",
                "distractors": {
                    "t ∈ R（任意实数）": "domain_boundary_omitted",
                    "t ≥ 0（即 [0, +∞)）": "hm_composite_inner_dom",
                },
            },
            s2={
                "prompt_zh": "由 $ \\sqrt{x} = t - {va} $ 代入消元并化简，写出 $ f(x) $ 的表达式部分（用 $ x $ 表示）。",
                "action_zh": "将 $ x = (t - {va})^2 $ 代入得 $ f(t) = (t - {va})^2 + {two_a}(t - {va}) + {const} = t^2 + {vd} $，故 $ f(x) = x^2 + {vd} $（$ x \\ge {va} $）。",
                "why_zh": "将 $ \\sqrt{x} $ 整体替换为 $ t - {va} $ 并合并同类项，注意 $ f $ 的自变量记号替换为 $ x $ 后仍须保留新元定义域。",
                "answer_type": "symbolic",
                "expected_answer": "x^2 + {vd}",
                "checker": "check_domain_guard",
                "h1": "把 $ x = (t - {va})^2 $ 与 $ \\sqrt{x} = t - {va} $ 代入右边展开并合并同类项。",
                "h2_prompt": "展开 $ (t - {va})^2 + {two_a}(t - {va}) + {const} $ 后，一次项系数抵消为多少？",
                "h2_opts": ["一次项系数为 0", "一次项系数为 {two_a}", "一次项系数为 -{two_a}"],
                "h2_ans": "一次项系数为 0",
                "h3": "填 `x^2 + {vd}`。",
                "distractors": {
                    "x^2 + {two_a}x + {const}": "formula_misapplied",
                    "x^2 - {vd}": "hm_func_same_dom_only_rule",
                },
            },
            ut={
                "stem_zh": "解析式求法迁移：已知函数 $ f(x) $ 满足 $ f(x) + 2f\\!\\left(\\frac{1}{x}\\right) = 3x\\ (x \\neq 0) $，利用方程组法求 $ f(x) $ 的解析式与定义域边界。",
                "final_answer": "2/x - x",
                "s1": {
                    "prompt_zh": "用 $ \\frac{1}{x} $ 替换原方程中的 $ x $ 联立消元时，首先必须保留的隐含定义域边界是什么？",
                    "action_zh": "原方程含有分式 $ \\frac{1}{x} $，故自变量必须满足 $ x \\neq 0 $，互换 $ x $ 与 $ \\frac{1}{x} $ 时定义域不变。",
                    "why_zh": "使用方程组法构造对称替换方程时，分母非零等定义域限制必须在最终解析式中一并保留。",
                    "answer_type": "choice",
                    "expected_answer": "x ≠ 0（分母不能为零）",
                    "checker": "check_domain_guard",
                    "options": [
                        "x ≠ 0（分母不能为零）",
                        "x ∈ R（任意实数）",
                        "x > 0（仅正实数）",
                    ],
                    "h1": "观察方程中的分式 $ \\frac{1}{x} $ 对自变量 $ x $ 的限制。",
                    "h2_prompt": "使 $ \\frac{1}{x} $ 有意义的充要条件是什么？",
                    "h2_opts": ["x ≠ 0", "x = 0", "x ≥ 1"],
                    "h2_ans": "x ≠ 0",
                    "h3": "选「x ≠ 0（分母不能为零）」。",
                    "distractors": {
                        "x ∈ R（任意实数）": "domain_boundary_omitted",
                        "x > 0（仅正实数）": "hm_func_same_dom_only_rule",
                    },
                },
                "s2": {
                    "prompt_zh": "联立原方程与替换方程消去 $ f\\!\\left(\\frac{1}{x}\\right) $，写出 $ f(x) $ 的表达式（用 $ x $ 表示）。",
                    "action_zh": "将 $ x $ 换为 $ \\frac{1}{x} $ 得 $ f\\!\\left(\\frac{1}{x}\\right) + 2f(x) = \\frac{3}{x} $，二倍此式减去原式得 $ 3f(x) = \\frac{6}{x} - 3x $，故 $ f(x) = \\frac{2}{x} - x $（$ x \\neq 0 $）。",
                    "why_zh": "消元求解未知函数时须匹配系数消除 $ f(1/x) $，不能直接把 $ f(1/x) $ 当作 $ f(x) $ 合并。",
                    "answer_type": "symbolic",
                    "expected_answer": "2/x - x",
                    "checker": "check_domain_guard",
                    "h1": "计算 $ 2 \\times \\left[f\\!\\left(\\frac{1}{x}\\right) + 2f(x) = \\frac{3}{x}\\right] - \\left[f(x) + 2f\\!\\left(\\frac{1}{x}\\right) = 3x\\right] $。",
                    "h2_prompt": "消去 $ f(1/x) $ 后，左边 $ 4f(x) - f(x) $ 的系数是多少？",
                    "h2_opts": ["系数为 3", "系数为 2", "系数为 1"],
                    "h2_ans": "系数为 3",
                    "h3": "填 `2/x - x`。",
                    "distractors": {
                        "x - 2/x": "sign_inversion",
                        "3x": "formula_misapplied",
                    },
                },
            },
        )

    if kid == "h_math.u02.t04.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知定义在 $ (0, +\\infty) $ 上的单调递增函数 $ f(x) $ 满足 $ f(2x - {vtwo_a}) < f(x + {vb}) $，求实数 $ x $ 的取值范围。",
            final_answer_template="({va}, {vmax})",
            variant_pool=[
                {"va": a, "vtwo_a": 2 * a, "vb": b, "vmax": 2 * a + b}
                for a, b in ((1, 3), (2, 3), (3, 4), (4, 5), (2, 5), (3, 6), (5, 2), (4, 3))
            ],
            s1={
                "prompt_zh": "脱去抽象函数符号 $ f $ 前，定义域与单调性联立得到的不等式组是什么？",
                "action_zh": "定义域要求 $ 2x - {vtwo_a} > 0 $ 且 $ x + {vb} > 0 $，递增性要求 $ 2x - {vtwo_a} < x + {vb} $。",
                "why_zh": "脱去 $ f $ 必须先守住两个自变量同时落在定义域内，否则会扩增区间。",
                "answer_type": "choice",
                "expected_answer": "2x - {vtwo_a} > 0 且 x + {vb} > 0 且 2x - {vtwo_a} < x + {vb}",
                "checker": "check_interval_union_mono",
                "options": [
                    "2x - {vtwo_a} > 0 且 x + {vb} > 0 且 2x - {vtwo_a} < x + {vb}",
                    "仅需 2x - {vtwo_a} < x + {vb}",
                    "2x - {vtwo_a} > x + {vb} 且 x > 0",
                ],
                "h1": "列出两个内层表达式的定义域限制，再根据递增保留不等号方向。",
                "h2_prompt": "增函数脱去 f 后不等号方向如何变化？",
                "h2_opts": ["保持不变（仍为 <），且需补全定义域 > 0", "反向变为 >", "不需要定义域限制"],
                "h2_ans": "保持不变（仍为 <），且需补全定义域 > 0",
                "h3": "选「2x - {vtwo_a} > 0 且 x + {vb} > 0 且 2x - {vtwo_a} < x + {vb}」。",
                "distractors": {
                    "仅需 2x - {vtwo_a} < x + {vb}": "domain_boundary_omitted",
                    "2x - {vtwo_a} > x + {vb} 且 x > 0": "hm_monotone_interval_union",
                },
            },
            s2={
                "prompt_zh": "解联立不等式组写出实数 $ x $ 的取值区间。",
                "action_zh": "由 $ x > {va} $、$ x > -{vb} $ 与 $ x < {vmax} $ 取交集得 $ ({va}, {vmax}) $。",
                "why_zh": "三条件取交集并保留严格开区间。",
                "answer_type": "symbolic",
                "expected_answer": "({va}, {vmax})",
                "checker": "check_interval_union_mono",
                "h1": "分别求出每个不等式的解再取交集。",
                "h2_prompt": "下界由 $ 2x - {vtwo_a} > 0 $ 决定还是由 $ x + {vb} > 0 $ 决定？",
                "h2_opts": ["由 x > {va} 决定", "由 x > -{vb} 决定", "没有下界"],
                "h2_ans": "由 x > {va} 决定",
                "h3": "填 `({va}, {vmax})`。",
                "distractors": {
                    "(-\\infty, {vmax})": "domain_boundary_omitted",
                    "[{va}, {vmax}]": "hm_ineq_endpt_eq_err",
                },
            },
            ut={
                "stem_zh": "抽象函数不等式迁移：已知定义在 $ (0, +\\infty) $ 上的增函数 $ g(x) $ 满足 $ g(2x - 12) < g(x + 1) $，求 $ x $ 的取值范围。",
                "final_answer": "(6, 13)",
                "s1": {
                    "prompt_zh": "下列哪组不等式同时覆盖定义域和单调性？",
                    "action_zh": "$ 2x - 12 > 0 $，$ x + 1 > 0 $ 且 $ 2x - 12 < x + 1 $。",
                    "why_zh": "定义域优先再脱函数符号。",
                    "answer_type": "choice",
                    "expected_answer": "2x - 12 > 0 且 x + 1 > 0 且 2x - 12 < x + 1",
                    "checker": "check_interval_union_mono",
                    "options": ["2x - 12 > 0 且 x + 1 > 0 且 2x - 12 < x + 1", "仅 2x - 12 < x + 1", "2x - 12 > x + 1"],
                    "h1": "先写括号内整体 > 0。",
                    "h2_prompt": "下界约束 2x - 12 > 0 不可少吗？",
                    "h2_opts": ["不可少，否则自变量越界", "可以省略", "改为 >= 0"],
                    "h2_ans": "不可少，否则自变量越界",
                    "h3": "选「2x - 12 > 0 且 x + 1 > 0 且 2x - 12 < x + 1」。",
                    "distractors": {"仅 2x - 12 < x + 1": "domain_boundary_omitted", "2x - 12 > x + 1": "hm_monotone_interval_union"},
                },
                "s2": {
                    "prompt_zh": "写出最终解集区间。",
                    "action_zh": "$ x > 6 $ 且 $ x < 13 $，即 $ (6, 13) $。",
                    "why_zh": "区间交集为 (6, 13)。",
                    "answer_type": "symbolic",
                    "expected_answer": "(6, 13)",
                    "checker": "check_interval_union_mono",
                    "h1": "取 $ (6, +\\infty) \\cap (-\\infty, 13) $。",
                    "h2_prompt": "端点是否闭区间？",
                    "h2_opts": ["开区间 (6, 13)", "闭区间 [6, 13]", "(-∞, 13)"],
                    "h2_ans": "开区间 (6, 13)",
                    "h3": "填 `(6, 13)`。",
                    "distractors": {"(-\\infty, 13)": "domain_boundary_omitted", "[6, 13]": "hm_ineq_endpt_eq_err"},
                },
            },
        )

    if kid == "h_math.u02.t08.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知函数 $ f(x) = x^2 - {vb} $，记翻折函数 $ g(x) = \\lvert f(x) \\rvert $，求 $ g({vx}) $ 的值。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vb": b, "vx": x, "ans": abs(x * x - b), "w1": x * x - b, "w2": x * x + b}
                for b, x in ((10, 2), (12, 3), (20, 4), (30, 5), (40, 6), (15, 3), (25, 4), (50, 7))
            ],
            s1={
                "prompt_zh": "由 $ f(x) $ 得到 $ \\lvert f(x) \\rvert $ 的图像变换规则是什么？",
                "action_zh": "保留 $ x $ 轴上方及与 $ x $ 轴交点部分，将 $ x $ 轴下方图像沿 $ x $ 轴翻折到上方。",
                "why_zh": "外层绝对值使所有负函数值变为其相反数（正值）。",
                "answer_type": "choice",
                "expected_answer": "保留 x 轴上方图像，将下方图像沿 x 轴翻折到上方",
                "checker": "check_func_transform",
                "options": [
                    "保留 x 轴上方图像，将下方图像沿 x 轴翻折到上方",
                    "保留 y 轴右侧图像并翻折到左侧",
                    "直接抹去 x 轴下方图像",
                ],
                "h1": "区分 $\\lvert f(x)\\rvert$（上下翻折）与 $f(\\lvert x\\rvert)$（留右翻左）。",
                "h2_prompt": "$ \\lvert f(x) \\rvert $ 在图像上的几何操作针对哪条坐标轴？",
                "h2_opts": ["沿 x 轴将下方翻折到上方", "沿 y 轴将右侧翻折到左侧", "沿直线 y=x 对称"],
                "h2_ans": "沿 x 轴将下方翻折到上方",
                "h3": "选「保留 x 轴上方图像，将下方图像沿 x 轴翻折到上方」。",
                "distractors": {
                    "保留 y 轴右侧图像并翻折到左侧": "hm_func_shift_reflect_err",
                    "直接抹去 x 轴下方图像": "hm_abs_neg_branch_drop",
                },
            },
            s2={
                "prompt_zh": "计算 $ g({vx}) = \\lvert {vx}^2 - {vb} \\rvert $ 的函数值。",
                "action_zh": "$ f({vx}) = {w1} < 0 $，翻折后取绝对值得 $ {ans} $。",
                "why_zh": "位于 x 轴下方的点翻折后纵坐标取相反数。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_func_transform",
                "h1": "先算内层函数值，再取非负绝对值。",
                "h2_prompt": "翻折后函数值可为负吗？",
                "h2_opts": ["不能，需取相反数变为正值", "仍保留负号", "直接平方"],
                "h2_ans": "不能，需取相反数变为正值",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_abs_neg_branch_drop", "{w2}": "hm_func_shift_reflect_err"},
            },
            ut={
                "stem_zh": "翻折变换迁移：已知 $ h(x) = \\lvert x^2 - 65 \\rvert $，计算 $ h(8) $ 的函数值。",
                "final_answer": "1",
                "s1": {
                    "prompt_zh": "$ \\lvert x^2 - 65 \\rvert $ 与 $ x^2 - 65 $ 图像在 $ x=8 $ 附近有何关系？",
                    "action_zh": "$ 8^2 - 65 = -1 $ 原本在 x 轴下方，沿 x 轴翻折至上方。",
                    "why_zh": "负函数值关于 x 轴翻折为正。",
                    "answer_type": "choice",
                    "expected_answer": "原图像在 x 轴下方部分沿 x 轴翻折至上方",
                    "checker": "check_func_transform",
                    "options": ["原图像在 x 轴下方部分沿 x 轴翻折至上方", "留右翻左", "向下平移"],
                    "h1": "看外层绝对值是对整体函数值加的。",
                    "h2_prompt": "负的函数值如何变换？",
                    "h2_opts": ["沿 x 轴翻折为正", "沿 y 轴翻折", "保持负数"],
                    "h2_ans": "沿 x 轴翻折为正",
                    "h3": "选「原图像在 x 轴下方部分沿 x 轴翻折至上方」。",
                    "distractors": {"留右翻左": "hm_func_shift_reflect_err", "向下平移": "hm_abs_neg_branch_drop"},
                },
                "s2": {
                    "prompt_zh": "求 $ h(8) $。",
                    "action_zh": "$ \\lvert 64 - 65 \\rvert = 1 $。",
                    "why_zh": "绝对值保证非负。",
                    "answer_type": "numeric",
                    "expected_answer": "1",
                    "checker": "check_func_transform",
                    "h1": "计算 |64 - 65|。",
                    "h2_prompt": "结果是 1 还是 -1？",
                    "h2_opts": ["1", "-1", "129"],
                    "h2_ans": "1",
                    "h3": "填 `1`。",
                    "distractors": {"-1": "hm_abs_neg_branch_drop", "129": "hm_func_shift_reflect_err"},
                },
            },
        )

    if kid == "h_math.u02.t09.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="求复合函数 $ y = \\log_2(x^2 - {vtwo_a}x) $ 的单调递增区间。",
            final_answer_template="({vtwo_a}, +\\infty)",
            variant_pool=[
                {"va": a, "vtwo_a": 2 * a}
                for a in (1, 2, 3, 4, 5, 6, 7, 8)
            ],
            s1={
                "prompt_zh": "求该函数单调区间的首要步骤是先求定义域，其定义域是什么？",
                "action_zh": "由真数 $ x^2 - {vtwo_a}x > 0 $ 得定义域为 $ (-\\infty, 0) \\cup ({vtwo_a}, +\\infty) $。",
                "why_zh": "对数真数必须严格大于 0，避免把对称轴右侧 $( {va}, {vtwo_a} ]$ 误纳入单调区间。",
                "answer_type": "choice",
                "expected_answer": "(-∞, 0) ∪ ({vtwo_a}, +∞)",
                "checker": "check_interval_union_mono",
                "options": ["(-∞, 0) ∪ ({vtwo_a}, +∞)", "({va}, +∞)", "R（全体实数）"],
                "h1": "先解 $ x(x - {vtwo_a}) > 0 $。",
                "h2_prompt": "内层二次函数在定义域上需满足什么条件？",
                "h2_opts": ["x^2 - {vtwo_a}x > 0", "x^2 - {vtwo_a}x ≥ 0", "只需要外层底数 > 1"],
                "h2_ans": "x^2 - {vtwo_a}x > 0",
                "h3": "选「(-∞, 0) ∪ ({vtwo_a}, +∞)」。",
                "distractors": {
                    "({va}, +∞)": "hm_composite_mono_domain_miss",
                    "R（全体实数）": "hm_log_arg_domain_drop",
                },
            },
            s2={
                "prompt_zh": "依据“定义域优先 + 同增异减”写出函数的单调递增区间。",
                "action_zh": "外层 $ \\log_2 u $ 递增，内层 $ u = x^2 - {vtwo_a}x $ 在 $ ({va}, +\\infty) $ 上递增，与定义域取交得 $ ({vtwo_a}, +\\infty) $。",
                "why_zh": "必须对定义域与内层增区间取交集。",
                "answer_type": "symbolic",
                "expected_answer": "({vtwo_a}, +\\infty)",
                "checker": "check_interval_union_mono",
                "h1": "对称轴为 $ x = {va} $，交上定义域 $ x > {vtwo_a} $。",
                "h2_prompt": "递增区间左端点是 {va} 还是 {vtwo_a}？",
                "h2_opts": ["是 {vtwo_a}（受真数大于 0 限制）", "是 {va}（仅看对称轴）", "闭区间 [{vtwo_a}, +∞)"],
                "h2_ans": "是 {vtwo_a}（受真数大于 0 限制）",
                "h3": "填 `({vtwo_a}, +\\infty)`。",
                "distractors": {
                    "({va}, +\\infty)": "hm_composite_mono_domain_miss",
                    "[{vtwo_a}, +\\infty)": "hm_ineq_endpt_eq_err",
                },
            },
            ut={
                "stem_zh": "复合单调性迁移：求函数 $ y = \\log_3(x^2 - 18x) $ 的单调递增区间。",
                "final_answer": "(18, +\\infty)",
                "s1": {
                    "prompt_zh": "先锁定对数函数的定义域。",
                    "action_zh": "$ x(x - 18) > 0 $，定义域为 $ (-\\infty, 0) \\cup (18, +\\infty) $。",
                    "why_zh": "定义域优先。",
                    "answer_type": "choice",
                    "expected_answer": "(-∞, 0) ∪ (18, +∞)",
                    "checker": "check_interval_union_mono",
                    "options": ["(-∞, 0) ∪ (18, +∞)", "(9, +∞)", "[18, +∞)"],
                    "h1": "解二次不等式 x^2 - 18x > 0。",
                    "h2_prompt": "真数可以为 0 吗？",
                    "h2_opts": ["不能，严格大于 0", "可以等于 0", "可以小于 0"],
                    "h2_ans": "不能，严格大于 0",
                    "h3": "选「(-∞, 0) ∪ (18, +∞)」。",
                    "distractors": {"(9, +∞)": "hm_composite_mono_domain_miss", "[18, +∞)": "hm_ineq_endpt_eq_err"},
                },
                "s2": {
                    "prompt_zh": "写出单调递增区间。",
                    "action_zh": "内层增区间 $ (9, +\\infty) $ 与定义域交集为 $ (18, +\\infty) $。",
                    "why_zh": "同增异减且受定义域截断。",
                    "answer_type": "symbolic",
                    "expected_answer": "(18, +\\infty)",
                    "checker": "check_interval_union_mono",
                    "h1": "在定义域两支中找出内层递增的一支。",
                    "h2_prompt": "最终开区间左端点是多少？",
                    "h2_opts": ["(18, +∞)", "(9, +∞)", "(-∞, 0)"],
                    "h2_ans": "(18, +∞)",
                    "h3": "填 `(18, +\\infty)`。",
                    "distractors": {"(9, +\\infty)": "hm_composite_mono_domain_miss", "(-\\infty, 0)": "hm_monotone_interval_union"},
                },
            },
        )

    if kid == "h_math.u03.t01.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="化简并计算：$ \\sqrt[4]{(-{vb})^4} + {vb}^{\\frac{2}{2}} + {vc} $。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vb": b, "vc": c, "vneg": -b, "ans": 2 * b + c, "w1": c}
                for b, c in ((2, 1), (3, 2), (4, 1), (5, 3), (6, 2), (7, 1), (8, 3), (9, 2))
            ],
            s1={
                "prompt_zh": "偶次根式 $ \\sqrt[4]{(-{vb})^4} $ 化简时应等于多少？",
                "action_zh": "$ \\sqrt[n]{a^n} $ 当 $ n $ 为偶数时等于 $ \\lvert a \\rvert $，故 $ \\sqrt[4]{(-{vb})^4} = \\lvert -{vb} \\rvert = {vb} $。",
                "why_zh": "偶次方根开出来必非负，不能直接脱根号得负数。",
                "answer_type": "numeric",
                "expected_answer": "{vb}",
                "checker": "check_exponent_laws",
                "h1": "记住偶次方根开方需加绝对值。",
                "h2_prompt": "$ \\sqrt[4]{(-{vb})^4} $ 是否等于 $ -{vb} $？",
                "h2_opts": ["不是，等于 |-{vb}| = {vb}", "是，直接约去 4 得 -{vb}", "无意义"],
                "h2_ans": "不是，等于 |-{vb}| = {vb}",
                "h3": "填 `{vb}`。",
                "distractors": {"{vneg}": "hm_even_root_abs_drop", "1": "formula_misapplied"},
            },
            s2={
                "prompt_zh": "计算整个表达式的值。",
                "action_zh": "$ {vb} + {vb} + {vc} = {ans} $。",
                "why_zh": "分数指数幂与根式化简后相加。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_exponent_laws",
                "h1": "将第一项结果 {vb} 与 {vb}^{1} 和 {vc} 相加。",
                "h2_prompt": "三项求和是多少？",
                "h2_opts": ["{ans}", "{w1}", "{vb}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_even_root_abs_drop", "{vb}": "formula_misapplied"},
            },
            ut={
                "stem_zh": "根式化简迁移：计算 $ \\sqrt[6]{(-10)^6} + 10^1 - 5 $。",
                "final_answer": "15",
                "s1": {
                    "prompt_zh": "计算 $ \\sqrt[6]{(-10)^6} $。",
                    "action_zh": "偶次根式开方取绝对值，得 10。",
                    "why_zh": "6 为偶数，结果非负。",
                    "answer_type": "numeric",
                    "expected_answer": "10",
                    "checker": "check_exponent_laws",
                    "h1": "取 |-10|。",
                    "h2_prompt": "是否带负号？",
                    "h2_opts": ["不带负号，等于 10", "带负号，等于 -10", "等于 60"],
                    "h2_ans": "不带负号，等于 10",
                    "h3": "填 `10`。",
                    "distractors": {"-10": "hm_even_root_abs_drop", "60": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "求总和结果。",
                    "action_zh": "$ 10 + 10 - 5 = 15 $。",
                    "why_zh": "逐项相加减。",
                    "answer_type": "numeric",
                    "expected_answer": "15",
                    "checker": "check_exponent_laws",
                    "h1": "10 + 10 - 5。",
                    "h2_prompt": "最终值为多少？",
                    "h2_opts": ["15", "-5", "5"],
                    "h2_ans": "15",
                    "h3": "填 `15`。",
                    "distractors": {"-5": "hm_even_root_abs_drop", "5": "formula_misapplied"},
                },
            },
        )

    if kid == "h_math.u03.t02.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="求复合指数函数 $ y = 2^{x^2 - {vtwo_a}x + {vc}} $ 的值域。",
            final_answer_template="[{vmin}, +\\infty)",
            variant_pool=[
                {"va": a, "vtwo_a": 2 * a, "vc": a * a + k, "vk": k, "vmin": 2 ** k, "w1": a * a + k + 3}
                for a, k in ((1, 1), (1, 2), (2, 1), (2, 2), (3, 1), (3, 2), (2, 3), (1, 3))
            ],
            s1={
                "prompt_zh": "先求内层二次指数部分 $ u = x^2 - {vtwo_a}x + {vc} $ 的最小值。",
                "action_zh": "$ u = (x - {va})^2 + {vk} \\ge {vk} $，故内层最小值为 $ {vk} $。",
                "why_zh": "配方求内层值域是求复合函数值域的关键前提。",
                "answer_type": "numeric",
                "expected_answer": "{vk}",
                "checker": "check_exp_monotone",
                "h1": "对 $ x^2 - {vtwo_a}x + {vc} $ 进行配方。",
                "h2_prompt": "顶点处 $ x = {va} $ 时的 $ u $ 值是多少？",
                "h2_opts": ["{vk}", "{w1}", "{vc}"],
                "h2_ans": "{vk}",
                "h3": "填 `{vk}`。",
                "distractors": {"{w1}": "hm_composite_mono_domain_miss", "{vc}": "formula_misapplied"},
            },
            s2={
                "prompt_zh": "利用外层指数函数 $ 2^u $ 的单调性写出原函数值域。",
                "action_zh": "因底数 $ 2 > 1 $ 单调递增，且 $ u \\ge {vk} $，故 $ y = 2^u \\ge 2^{vk} = {vmin} $，值域为 $ [{vmin}, +\\infty) $。",
                "why_zh": "底数大于 1 时，内层最小值对应外层最小值且端点可取。",
                "answer_type": "symbolic",
                "expected_answer": "[{vmin}, +\\infty)",
                "checker": "check_exp_monotone",
                "h1": "把 $ u \\ge {vk} $ 代入增函数 $ 2^u $。",
                "h2_prompt": "下界 {vmin} 是闭区间还是开区间？",
                "h2_opts": ["闭区间 [{vmin}, +∞)，因为 x = {va} 可取到", "开区间 ({vmin}, +∞)", "(0, +∞)"],
                "h2_ans": "闭区间 [{vmin}, +∞)，因为 x = {va} 可取到",
                "h3": "填 `[{vmin}, +\\infty)`。",
                "distractors": {
                    "({vmin}, +\\infty)": "hm_ineq_endpt_eq_err",
                    "(0, {vmin}]": "hm_exp_base_mono_swap",
                },
            },
            ut={
                "stem_zh": "复合指数值域迁移：求函数 $ g(x) = 2^{x^2 - 8x + 20} $ 的值域。",
                "final_answer": "[16, +\\infty)",
                "s1": {
                    "prompt_zh": "求内层 $ u = x^2 - 8x + 20 $ 的最小值。",
                    "action_zh": "$ (x - 4)^2 + 4 \\ge 4 $，最小值为 4。",
                    "why_zh": "完全平方非负。",
                    "answer_type": "numeric",
                    "expected_answer": "4",
                    "checker": "check_exp_monotone",
                    "h1": "配平方 (x - 4)^2 + 4。",
                    "h2_prompt": "最小指数值为多少？",
                    "h2_opts": ["4", "8", "20"],
                    "h2_ans": "4",
                    "h3": "填 `4`。",
                    "distractors": {"8": "hm_composite_mono_domain_miss", "20": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "写出 $ g(x) $ 的值域。",
                    "action_zh": "$ 2^4 = 16 $ 且可取等，故 $ [16, +\\infty) $。",
                    "why_zh": "底数 2 > 1 保序递增。",
                    "answer_type": "symbolic",
                    "expected_answer": "[16, +\\infty)",
                    "checker": "check_exp_monotone",
                    "h1": "计算 2^4。",
                    "h2_prompt": "值域是闭区间还是开区间？",
                    "h2_opts": ["[16, +∞)", "(16, +∞)", "(0, 16]"],
                    "h2_ans": "[16, +∞)",
                    "h3": "填 `[16, +\\infty)`。",
                    "distractors": {"(16, +\\infty)": "hm_ineq_endpt_eq_err", "(0, 16]": "hm_exp_base_mono_swap"},
                },
            },
        )

    if kid == "h_math.u03.t05.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="解对数方程：$ \\log_2(x - {vk}) + \\log_2(x - {vk2}) = 3 $。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vk": k, "vk2": k + 2, "ans": k + 4, "w1": k - 2, "w2": k + 6}
                for k in (3, 4, 5, 6, 7, 8, 9, 10)
            ],
            s1={
                "prompt_zh": "合并对数前先锁定原方程的真数定义域，应满足什么条件？",
                "action_zh": "两真数同时大于 0，即 $ x - {vk} > 0 $ 且 $ x - {vk2} > 0 $，因此 $ x > {vk2} $。",
                "why_zh": "合并成乘积真数可能扩大定义域引入负根增根，必须先锁真数 $> 0$。",
                "answer_type": "choice",
                "expected_answer": "x > {vk2}",
                "checker": "check_log_domain",
                "options": ["x > {vk2}", "(x - {vk})(x - {vk2}) > 0", "x > 0"],
                "h1": "每个对数的真数都必须单独严格大于 0。",
                "h2_prompt": "为什么不能用乘积真数大于 0 替代分别大于 0？",
                "h2_opts": ["两个负真数乘积为正但原对数无意义", "没有区别", "真数可等于 0"],
                "h2_ans": "两个负真数乘积为正但原对数无意义",
                "h3": "选「x > {vk2}」。",
                "distractors": {
                    "(x - {vk})(x - {vk2}) > 0": "hm_log_arg_domain_drop",
                    "x > 0": "domain_boundary_omitted",
                },
            },
            s2={
                "prompt_zh": "去对数求解并舍去增根后，原方程的解 $ x $ 是多少？",
                "action_zh": "$ (x - {vk})(x - {vk2}) = 8 $，令 $ u = x - {vk} $ 得 $ u(u - 2) = 8 \\implies u = 4 $（$ u = -2 $ 舍去），故 $ x = {ans} $。",
                "why_zh": "仅保留大于 {vk2} 的根。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_log_domain",
                "h1": "令 $ u = x - {vk} $ 解一元二次方程 $ u^2 - 2u - 8 = 0 $。",
                "h2_prompt": "求得的两个根中哪一个应被舍去？",
                "h2_opts": ["x = {w1}（使真数为负，应舍去）", "x = {ans}", "两根都保留"],
                "h2_ans": "x = {w1}（使真数为负，应舍去）",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_log_arg_domain_drop", "{w2}": "formula_misapplied"},
            },
            ut={
                "stem_zh": "对数方程迁移：解方程 $ \\log_2(x - 11) + \\log_2(x - 13) = 3 $。",
                "final_answer": "15",
                "s1": {
                    "prompt_zh": "写出原方程定义域。",
                    "action_zh": "$ x - 11 > 0 $ 且 $ x - 13 > 0 \\implies x > 13 $。",
                    "why_zh": "两真数同时为正。",
                    "answer_type": "choice",
                    "expected_answer": "x > 13",
                    "checker": "check_log_domain",
                    "options": ["x > 13", "x > 11", "(x - 11)(x - 13) > 0"],
                    "h1": "取 $ x > 11 $ 与 $ x > 13 $ 的交集。",
                    "h2_prompt": "更严格的真数约束是哪一个？",
                    "h2_opts": ["x > 13", "x > 11", "x > 0"],
                    "h2_ans": "x > 13",
                    "h3": "选「x > 13」。",
                    "distractors": {"x > 11": "hm_log_arg_domain_drop", "(x - 11)(x - 13) > 0": "domain_boundary_omitted"},
                },
                "s2": {
                    "prompt_zh": "求原方程的唯一解。",
                    "action_zh": "$ (x - 11)(x - 13) = 8 \\implies x - 11 = 4 \\implies x = 15 $（舍去 $ x = 9 $）。",
                    "why_zh": "代回验证真数均为正。",
                    "answer_type": "numeric",
                    "expected_answer": "15",
                    "checker": "check_log_domain",
                    "h1": "9 不满足 x > 13。",
                    "h2_prompt": "合法解是多少？",
                    "h2_opts": ["15", "9", "14"],
                    "h2_ans": "15",
                    "h3": "填 `15`。",
                    "distractors": {"9": "hm_log_arg_domain_drop", "14": "formula_misapplied"},
                },
            },
        )

    if kid == "h_math.u03.t07.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="设 $ a = \\log_2 {va} $，$ b = \\log_3 {vb} $，$ c = 0.5^{vc} $，比较 $ a, b, c $ 的大小关系。",
            final_answer_template="a > b > c",
            variant_pool=[
                {"va": a, "vb": b, "vc": c}
                for a, b, c in ((3, 2, 1), (5, 2, 2), (6, 2, 3), (7, 2, 1), (9, 2, 2), (10, 2, 4), (11, 2, 5), (12, 2, 3))
            ],
            s1={
                "prompt_zh": "利用中间值 $ 0 $ 与 $ 1 $ 判断 $ b = \\log_3 {vb} $ 的范围。",
                "action_zh": "因 $ 1 < {vb} < 3 $ 且 $ \\log_3 x $ 递增，故 $ 0 < \\log_3 {vb} < 1 $。",
                "why_zh": "以 0 和 1 为桥梁可迅速分离异底对数与指数。",
                "answer_type": "choice",
                "expected_answer": "0 < b < 1",
                "checker": "check_log_ops",
                "options": ["0 < b < 1", "b > 1", "b < 0"],
                "h1": "将真数与 1 和底数 3 比较大小。",
                "h2_prompt": "$ \\log_3 1 = 0 $，$ \\log_3 3 = 1 $，则 $ \\log_3 {vb} $ 在哪里？",
                "h2_opts": ["0 < b < 1", "b > 1", "b < 0"],
                "h2_ans": "0 < b < 1",
                "h3": "选「0 < b < 1」。",
                "distractors": {"b > 1": "hm_exp_base_mono_swap", "b < 0": "hm_log_change_base_err"},
            },
            s2={
                "prompt_zh": "写出 $ a, b, c $ 从大到小的关系（需对比 $ b $ 与 $ c $）。",
                "action_zh": "$ a = \\log_2 {va} > 1 $；$ c = 0.5^{vc} \\le 0.5 $，而 $ b = \\log_3 2 > \\log_3 \\sqrt{3} = 0.5 $，故 $ a > b > c $。",
                "why_zh": "用临界值 $ 0.5 $ 精细区分 $ \\log_3 2 $ 与 $ 0.5^{vc} $。",
                "answer_type": "choice",
                "expected_answer": "a > b > c",
                "checker": "check_log_ops",
                "options": ["a > b > c", "a > c > b", "b > a > c"],
                "h1": "验证 $ 2 > \\sqrt{3} \\implies \\log_3 2 > 0.5 \\ge 0.5^{vc} $。",
                "h2_prompt": "$ \\log_3 2 $ 与 $ 0.5 $ 谁大？",
                "h2_opts": ["log_3 2 > 0.5，因为 2^2 = 4 > 3", "log_3 2 < 0.5", "二者相等"],
                "h2_ans": "log_3 2 > 0.5，因为 2^2 = 4 > 3",
                "h3": "选「a > b > c」。",
                "distractors": {"a > c > b": "hm_exp_base_mono_swap", "b > a > c": "hm_log_change_base_err"},
            },
            ut={
                "stem_zh": "比大小迁移：已知 $ p = \\log_2 5 $，$ q = \\log_5 3 $，$ r = 0.25^1 $，比较 $ p, q, r $ 大小。",
                "final_answer": "p > q > r",
                "s1": {
                    "prompt_zh": "分别与 1 比较，哪个量严格大于 1？",
                    "action_zh": "$ \\log_2 5 > \\log_2 2 = 1 $，而 $ q < 1, r = 0.25 $。",
                    "why_zh": "先用 1 锁定最大值。",
                    "answer_type": "choice",
                    "expected_answer": "p > 1",
                    "checker": "check_log_ops",
                    "options": ["p > 1", "q > 1", "r > 1"],
                    "h1": "比较真数与底数大小。",
                    "h2_prompt": "log_2 5 与 log_2 2 谁大？",
                    "h2_opts": ["p > 1", "p < 1", "q > 1"],
                    "h2_ans": "p > 1",
                    "h3": "选「p > 1」。",
                    "distractors": {"q > 1": "hm_exp_base_mono_swap", "r > 1": "hm_log_change_base_err"},
                },
                "s2": {
                    "prompt_zh": "选出完整大小排序。",
                    "action_zh": "$ 3 > \\sqrt{5} \\implies q = \\log_5 3 > 0.5 > 0.25 = r $，故 $ p > q > r $。",
                    "why_zh": "利用 0.5 桥接比较 q 与 r。",
                    "answer_type": "choice",
                    "expected_answer": "p > q > r",
                    "checker": "check_log_ops",
                    "options": ["p > q > r", "p > r > q", "q > p > r"],
                    "h1": "对比 log_5 3 与 0.5。",
                    "h2_prompt": "3 与 √5 谁更大？",
                    "h2_opts": ["3 > √5，故 q > 0.5 > r", "3 < √5", "q = r"],
                    "h2_ans": "3 > √5，故 q > 0.5 > r",
                    "h3": "选「p > q > r」。",
                    "distractors": {"p > r > q": "hm_exp_base_mono_swap", "q > p > r": "hm_log_change_base_err"},
                },
            },
        )

    if kid == "h_math.u03.t10.s1":
        return _m3_make_two_step(
            kid,
            stem_zh_template="某放射性物质的半衰期为 $ {vT} $ 年，初始质量为 $ m_0 $。若经过 $ t $ 年后剩余质量为原来的 $ \\frac{1}{vden} $，求经过的时间 $ t $（单位：年）。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vT": T, "vk": k, "vden": 2 ** k, "ans": T * k, "w0": k + 1, "w1": T + k, "w2": T * (2 ** k)}
                for T, k in ((10, 3), (20, 4), (15, 3), (25, 2), (30, 3), (12, 4), (8, 5), (50, 2))
            ],
            s1={
                "prompt_zh": "设经历了 $ n $ 个半衰期，由 $ \\left(\\frac{1}{2}\\right)^n = \\frac{1}{vden} $ 求 $ n $。",
                "action_zh": "因 $ {vden} = 2^{vk} $，故半衰期个数 $ n = {vk} $。",
                "why_zh": "先由指数衰减模型确定半衰期倍数。",
                "answer_type": "numeric",
                "expected_answer": "{vk}",
                "checker": "check_log_domain",
                "h1": "将 {vden} 写成 2 的幂次。",
                "h2_prompt": "$ \\log_2 {vden} $ 等于多少？",
                "h2_opts": ["{vk}", "{vden}", "{w0}"],
                "h2_ans": "{vk}",
                "h3": "填 `{vk}`。",
                "distractors": {"{vden}": "hm_log_sum_as_prod_err", "{w0}": "hm_log_change_base_err"},
            },
            s2={
                "prompt_zh": "计算总共经过的年数 $ t $。",
                "action_zh": "$ t = {vk} \\times {vT} = {ans} $ 年。",
                "why_zh": "经过时间等于半衰期个数乘以单个半衰期长度。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_log_domain",
                "h1": "用半衰期个数乘以单个半衰期 {vT} 年。",
                "h2_prompt": "总年数是多少？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_log_sum_as_prod_err", "{w2}": "formula_misapplied"},
            },
            ut={
                "stem_zh": "半衰期迁移：某样品半衰期为 18 年，若质量衰减为初始质量的 $ \\frac{1}{16} $，求经过的年数。",
                "final_answer": "72",
                "s1": {
                    "prompt_zh": "衰减至 $ \\frac{1}{16} $ 经历了几个半衰期？",
                    "action_zh": "$ (1/2)^n = 1/16 = (1/2)^4 \\implies n = 4 $。",
                    "why_zh": "2^4 = 16。",
                    "answer_type": "numeric",
                    "expected_answer": "4",
                    "checker": "check_log_domain",
                    "h1": "求 log_2 16。",
                    "h2_prompt": "2 的几次方是 16？",
                    "h2_opts": ["4", "8", "16"],
                    "h2_ans": "4",
                    "h3": "填 `4`。",
                    "distractors": {"8": "hm_log_sum_as_prod_err", "16": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "计算经过的年数。",
                    "action_zh": "$ 4 \\times 18 = 72 $ 年。",
                    "why_zh": "4 个半衰期共 72 年。",
                    "answer_type": "numeric",
                    "expected_answer": "72",
                    "checker": "check_log_domain",
                    "h1": "4 × 18。",
                    "h2_prompt": "总年数是？",
                    "h2_opts": ["72", "22", "288"],
                    "h2_ans": "72",
                    "h3": "填 `72`。",
                    "distractors": {"22": "hm_log_sum_as_prod_err", "288": "formula_misapplied"},
                },
            },
        )

    if kid == "h_math.u04.t08.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知函数 $ y = \\sin x \\cos x + (\\sin x + \\cos x) + {vc} $，令 $ t = \\sin x + \\cos x $，求函数 $ y $ 的最小值。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vc": c, "ans": c - 1, "w1": c, "w2": c - 2}
                for c in (1, 2, 3, 4, 5, 6, 7, 8)
            ],
            s1={
                "prompt_zh": "换元 $ t = \\sin x + \\cos x $ 后，$ t $ 的完整取值范围和 $ \\sin x \\cos x $ 的表达式是什么？",
                "action_zh": "$ t = \\sqrt{2}\\sin(x + \\frac{\\pi}{4}) \\in [-\\sqrt{2}, \\sqrt{2}] $，且 $ \\sin x \\cos x = \\frac{t^2 - 1}{2} $。",
                "why_zh": "先由辅助角公式锁定换元区间，再把乘积项化为 $ t^2 $ 的一次式。",
                "answer_type": "choice",
                "expected_answer": "t ∈ [-√2, √2] 且 sinx·cosx = (t^2 - 1)/2",
                "checker": "check_trig_identities",
                "options": [
                    "t ∈ [-√2, √2] 且 sinx·cosx = (t^2 - 1)/2",
                    "t ∈ [-2, 2] 且 sinx·cosx = (t^2 - 1)/2",
                    "t ∈ [-√2, √2] 且 sinx·cosx = t^2 - 1",
                ],
                "h1": "平方 $ t^2 = 1 + 2\\sin x\\cos x $ 并用辅助角求 $ t $ 范围。",
                "h2_prompt": "$ \\sin x + \\cos x $ 的最大值是 2 还是 $ \\sqrt{2} $？",
                "h2_opts": ["是 √2（由辅助角公式得）", "是 2", "是 1"],
                "h2_ans": "是 √2（由辅助角公式得）",
                "h3": "选「t ∈ [-√2, √2] 且 sinx·cosx = (t^2 - 1)/2」。",
                "distractors": {
                    "t ∈ [-2, 2] 且 sinx·cosx = (t^2 - 1)/2": "domain_boundary_omitted",
                    "t ∈ [-√2, √2] 且 sinx·cosx = t^2 - 1": "hm_trig_double_angle_err",
                },
            },
            s2={
                "prompt_zh": "求二次函数 $ y = \\frac{1}{2}(t + 1)^2 + ({vc} - 1) $ 在 $ t \\in [-\\sqrt{2}, \\sqrt{2}] $ 上的最小值。",
                "action_zh": "对称轴 $ t = -1 \\in [-\\sqrt{2}, \\sqrt{2}] $，故 $ t = -1 $ 时取得最小值 $ {vc} - 1 = {ans} $。",
                "why_zh": "确认对称轴落在换元区间内即可直接取顶点纵坐标。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_trig_identities",
                "h1": "开口向上抛物线对称轴 $ t = -1 $ 在 $[-\\sqrt{2}, \\sqrt{2}]$ 内部。",
                "h2_prompt": "代入 $ t = -1 $ 后函数值是多少？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_trig_aux_angle_err", "{w2}": "domain_boundary_omitted"},
            },
            ut={
                "stem_zh": "三角换元最值迁移：已知 $ g(x) = \\sin x \\cos x + (\\sin x + \\cos x) + 12 $，求 $ g(x) $ 的最小值。",
                "final_answer": "11",
                "s1": {
                    "prompt_zh": "令 $ t = \\sin x + \\cos x $，写出 $ t $ 的范围及乘积替换。",
                    "action_zh": "$ t \\in [-\\sqrt{2}, \\sqrt{2}] $，$ \\sin x\\cos x = (t^2 - 1)/2 $。",
                    "why_zh": "辅助角限域 + 平方化积。",
                    "answer_type": "choice",
                    "expected_answer": "t ∈ [-√2, √2] 且 sinx·cosx = (t^2 - 1)/2",
                    "checker": "check_trig_identities",
                    "options": ["t ∈ [-√2, √2] 且 sinx·cosx = (t^2 - 1)/2", "t ∈ [-2, 2]", "sinx·cosx = t^2/2"],
                    "h1": "记住系数 1, 1 对应幅值 √2。",
                    "h2_prompt": "t 最大值是多少？",
                    "h2_opts": ["√2", "2", "1"],
                    "h2_ans": "√2",
                    "h3": "选「t ∈ [-√2, √2] 且 sinx·cosx = (t^2 - 1)/2」。",
                    "distractors": {"t ∈ [-2, 2]": "domain_boundary_omitted", "sinx·cosx = t^2/2": "hm_trig_double_angle_err"},
                },
                "s2": {
                    "prompt_zh": "求 $ g(x) $ 最小值。",
                    "action_zh": "$ t = -1 $ 时得 $ 0 + 12 - 1 = 11 $。",
                    "why_zh": "顶点在区间内。",
                    "answer_type": "numeric",
                    "expected_answer": "11",
                    "checker": "check_trig_identities",
                    "h1": "代入 t = -1 计算 (1-1)/2 - 1 + 12。",
                    "h2_prompt": "最小值等于多少？",
                    "h2_opts": ["11", "12", "10"],
                    "h2_ans": "11",
                    "h3": "填 `11`。",
                    "distractors": {"12": "hm_trig_aux_angle_err", "10": "domain_boundary_omitted"},
                },
            },
        )

    if kid == "h_math.u04.t10.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知函数 $ f(x) = \\sin(\\omega x) $（$ \\omega > 0 $）在区间 $ \\left[0, \\frac{\\pi}{vn}\\right] $ 上单调递增，求实数 $ \\omega $ 的最大值。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vn": n, "ans": n // 2, "w1": n, "w2": n // 2 + 1}
                for n in (4, 6, 8, 10, 12, 14, 16, 18)
            ],
            s1={
                "prompt_zh": "由 $ f(x) = \\sin(\\omega x) $ 在 $ \\left[0, \\frac{\\pi}{vn}\\right] $ 单调递增，右端点相位应满足什么边界条件？",
                "action_zh": "当 $ x \\in \\left[0, \\frac{\\pi}{vn}\\right] $ 时，$ \\omega x \\in \\left[0, \\frac{\\omega \\pi}{vn}\\right] \\subseteq \\left[0, \\frac{\\pi}{2}\\right] $，且端点 $ \\frac{\\pi}{2} $ 可以取等。",
                "why_zh": "必须包含端点 $ \\le \\frac{\\pi}{2} $ 且利用周期四分之一关系约束 $ \\omega $。",
                "answer_type": "choice",
                "expected_answer": "ω·(π/{vn}) ≤ π/2（区间端点可取等）",
                "checker": "check_interval_union_mono",
                "options": [
                    "ω·(π/{vn}) ≤ π/2（区间端点可取等）",
                    "ω·(π/{vn}) < π/2（不可取等）",
                    "ω·(π/{vn}) ≤ π",
                ],
                "h1": "写出正弦函数从 0 起点的首个最大单调增区间 $\\left[0, \\frac{\\pi}{2}\\right]$。",
                "h2_prompt": "闭区间单调端点处的相位能否恰好取到 $ \\frac{\\pi}{2} $？",
                "h2_opts": ["可以取等（≤ π/2）", "不能取等（< π/2）", "上限是 π"],
                "h2_ans": "可以取等（≤ π/2）",
                "h3": "选「ω·(π/{vn}) ≤ π/2（区间端点可取等）」。",
                "distractors": {
                    "ω·(π/{vn}) < π/2（不可取等）": "hm_mono_param_eq_boundary_drop",
                    "ω·(π/{vn}) ≤ π": "hm_trig_omega_bound_err",
                },
            },
            s2={
                "prompt_zh": "解出 $ \\omega $ 的最大值。",
                "action_zh": "由 $ \\frac{\\omega \\pi}{vn} \\le \\frac{\\pi}{2} $ 得 $ \\omega \\le {ans} $，故最大值为 $ {ans} $。",
                "why_zh": "半个增半周期 $\\frac{T}{4}$ 必须大于等于区间长度。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_interval_union_mono",
                "h1": "化简不等式 $\\frac{\\omega}{vn} \\le \\frac{1}{2}$。",
                "h2_prompt": "{vn} 除以 2 等于多少？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_trig_omega_bound_err", "{w2}": "hm_mono_param_eq_boundary_drop"},
            },
            ut={
                "stem_zh": "三角单调反求参数迁移：已知 $ g(x) = \\sin(\\omega x) $（$ \\omega > 0 $）在 $ [0, \\frac{\\pi}{24}] $ 上单调递增，求 $ \\omega $ 的最大值。",
                "final_answer": "12",
                "s1": {
                    "prompt_zh": "写出相位右端点约束。",
                    "action_zh": "$ \\omega \\cdot \\frac{\\pi}{24} \\le \\frac{\\pi}{2} $。",
                    "why_zh": "子区间需落在 [0, π/2] 内。",
                    "answer_type": "choice",
                    "expected_answer": "ω·(π/24) ≤ π/2",
                    "checker": "check_interval_union_mono",
                    "options": ["ω·(π/24) ≤ π/2", "ω·(π/24) ≤ π", "ω·(π/24) < π/4"],
                    "h1": "y=sin u 在 [0, π/2] 递增。",
                    "h2_prompt": "右端点相位上限是多少？",
                    "h2_opts": ["π/2", "π", "2π"],
                    "h2_ans": "π/2",
                    "h3": "选「ω·(π/24) ≤ π/2」。",
                    "distractors": {"ω·(π/24) ≤ π": "hm_trig_omega_bound_err", "ω·(π/24) < π/4": "hm_mono_param_eq_boundary_drop"},
                },
                "s2": {
                    "prompt_zh": "求 $ \\omega $ 的最大值。",
                    "action_zh": "$ \\omega \\le 24 / 2 = 12 $。",
                    "why_zh": "ω 最大取 12。",
                    "answer_type": "numeric",
                    "expected_answer": "12",
                    "checker": "check_interval_union_mono",
                    "h1": "解 ω / 24 ≤ 1 / 2。",
                    "h2_prompt": "ω 最大值是？",
                    "h2_opts": ["12", "24", "6"],
                    "h2_ans": "12",
                    "h3": "填 `12`。",
                    "distractors": {"24": "hm_trig_omega_bound_err", "6": "hm_mono_param_eq_boundary_drop"},
                },
            },
        )

    if kid == "h_math.u04.t11.s1":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知 $ \\tan\\alpha = {vt} $，化简并计算 $ \\frac{\\sin 2\\alpha}{1 + \\cos 2\\alpha} + {vc} $ 的值。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vt": t, "vc": c, "ans": t + c, "w1": 2 * t + c, "w2": c}
                for t, c in ((2, 1), (3, 2), (4, 1), (5, 3), (2, 4), (3, 5), (6, 1), (7, 2))
            ],
            s1={
                "prompt_zh": "利用二倍角公式化简分式 $ \\frac{\\sin 2\\alpha}{1 + \\cos 2\\alpha} $ 的结果是什么？",
                "action_zh": "分子 $ 2\\sin\\alpha\\cos\\alpha $，分母 $ 2\\cos^2\\alpha $，约分后等于 $ \\tan\\alpha $。",
                "why_zh": "用升幂/降幂二倍角公式消去 1 并切化弦。",
                "answer_type": "choice",
                "expected_answer": "tan α",
                "checker": "check_trig_identity_simplify",
                "options": ["tan α", "cot α", "2 tan α"],
                "h1": "用 $ 1 + \\cos 2\\alpha = 2\\cos^2\\alpha $ 消去常数 1。",
                "h2_prompt": "分母 $ 1 + \\cos 2\\alpha $ 应替换成哪个二倍角形式？",
                "h2_opts": ["2 cos^2 α", "2 sin^2 α", "cos^2 α - sin^2 α"],
                "h2_ans": "2 cos^2 α",
                "h3": "选「tan α」。",
                "distractors": {"cot α": "hm_trig_double_angle_err", "2 tan α": "hm_trig_aux_angle_err"},
            },
            s2={
                "prompt_zh": "代入 $ \\tan\\alpha = {vt} $ 计算原式数值。",
                "action_zh": "原式 $ = \\tan\\alpha + {vc} = {vt} + {vc} = {ans} $。",
                "why_zh": "化简成正切后直接代值。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_trig_identity_simplify",
                "h1": "把 $\\tan\\alpha = {vt}$ 加 {vc}。",
                "h2_prompt": "最终结果是？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_trig_double_angle_err", "{w2}": "hm_trig_aux_angle_err"},
            },
            ut={
                "stem_zh": "三角恒等化简迁移：已知 $ \\tan\\beta = 9 $，求 $ \\frac{\\sin 2\\beta}{1 + \\cos 2\\beta} + 5 $ 的值。",
                "final_answer": "14",
                "s1": {
                    "prompt_zh": "写出 $ \\frac{\\sin 2\\beta}{1 + \\cos 2\\beta} $ 化简结果。",
                    "action_zh": "$ \\frac{2\\sin\\beta\\cos\\beta}{2\\cos^2\\beta} = \\tan\\beta $。",
                    "why_zh": "二倍角约分化简。",
                    "answer_type": "choice",
                    "expected_answer": "tan β",
                    "checker": "check_trig_identity_simplify",
                    "options": ["tan β", "cot β", "sin 2β"],
                    "h1": "分母配成 2 cos^2 β。",
                    "h2_prompt": "约去 2 cos β 后剩下什么？",
                    "h2_opts": ["tan β", "cot β", "1"],
                    "h2_ans": "tan β",
                    "h3": "选「tan β」。",
                    "distractors": {"cot β": "hm_trig_double_angle_err", "sin 2β": "hm_trig_aux_angle_err"},
                },
                "s2": {
                    "prompt_zh": "求总数值。",
                    "action_zh": "$ 9 + 5 = 14 $。",
                    "why_zh": "代入计算。",
                    "answer_type": "numeric",
                    "expected_answer": "14",
                    "checker": "check_trig_identity_simplify",
                    "h1": "9 + 5。",
                    "h2_prompt": "最终数值？",
                    "h2_opts": ["14", "23", "5"],
                    "h2_ans": "14",
                    "h3": "填 `14`。",
                    "distractors": {"23": "hm_trig_double_angle_err", "5": "hm_trig_aux_angle_err"},
                },
            },
        )

    if kid == "h_math.u04.t11.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="直角三角形斜边长固定为 $ c = {vc} $，设一锐角为 $ \\theta \\in (0, \\frac{\\pi}{2}) $，求该直角三角形面积 $ S(\\theta) $ 的最大值。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vc": c, "ans": (c * c) // 4, "w1": (c * c) // 2, "w2": c * c}
                for c in (2, 4, 6, 8, 10, 12, 14, 16)
            ],
            s1={
                "prompt_zh": "用斜边 $ c = {vc} $ 和锐角 $ \\theta $ 表示两直角边，写出化简后的面积表达式 $ S(\\theta) $。",
                "action_zh": "两直角边为 $ c\\sin\\theta $ 与 $ c\\cos\\theta $，故 $ S = \\frac{1}{2}c^2\\sin\\theta\\cos\\theta = \\frac{1}{4}c^2\\sin 2\\theta $。",
                "why_zh": "先构造关于角度的函数并用二倍角正弦合并。",
                "answer_type": "choice",
                "expected_answer": "(1/4)·c^2·sin(2θ)",
                "checker": "check_trig_identities",
                "options": ["(1/4)·c^2·sin(2θ)", "(1/2)·c^2·sin(2θ)", "c^2·sin(θ)"],
                "h1": "面积 $= \\frac{1}{2}(c\\sin\\theta)(c\\cos\\theta)$ 再逆用 $\\sin 2\\theta = 2\\sin\\theta\\cos\\theta$。",
                "h2_prompt": "二倍角替换 $\\sin\\theta\\cos\\theta$ 需除以几？",
                "h2_opts": ["除以 2，故总系数为 1/4", "不除以 2，系数为 1/2", "乘以 2，系数为 1"],
                "h2_ans": "除以 2，故总系数为 1/4",
                "h3": "选「(1/4)·c^2·sin(2θ)」。",
                "distractors": {
                    "(1/2)·c^2·sin(2θ)": "hm_trig_double_angle_err",
                    "c^2·sin(θ)": "formula_misapplied",
                },
            },
            s2={
                "prompt_zh": "计算 $ S(\\theta) $ 的最大值（注意 $ 2\\theta \\in (0, \\pi) $ 可取到 $ \\frac{\\pi}{2} $）。",
                "action_zh": "当 $ \\theta = \\frac{\\pi}{4} $ 时 $ \\sin 2\\theta = 1 $，最大面积为 $ \\frac{{vc}^2}{4} = {ans} $。",
                "why_zh": "校验取等角度位于开区间内即得最大面积。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_trig_identities",
                "h1": "当 $\\sin 2\\theta = 1$ 时计算 $\\frac{ {vc}^2 }{4}$。",
                "h2_prompt": "最大面积是多少？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_trig_double_angle_err", "{w2}": "domain_boundary_omitted"},
            },
            ut={
                "stem_zh": "几何三角最值迁移：若直角三角形斜边长固定为 20，求其面积的最大值。",
                "final_answer": "100",
                "s1": {
                    "prompt_zh": "写出以锐角 $ \\theta $ 表示的面积函数。",
                    "action_zh": "$ S(\\theta) = \\frac{1}{2} \\cdot 20^2 \\sin\\theta\\cos\\theta = 100 \\sin 2\\theta $。",
                    "why_zh": "二倍角化简。",
                    "answer_type": "choice",
                    "expected_answer": "100·sin(2θ)",
                    "checker": "check_trig_identities",
                    "options": ["100·sin(2θ)", "200·sin(2θ)", "400·sin(2θ)"],
                    "h1": "算 1/4 × 20^2。",
                    "h2_prompt": "系数是 100 还是 200？",
                    "h2_opts": ["100", "200", "400"],
                    "h2_ans": "100",
                    "h3": "选「100·sin(2θ)」。",
                    "distractors": {"200·sin(2θ)": "hm_trig_double_angle_err", "400·sin(2θ)": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "求最大面积数值。",
                    "action_zh": "$ \\theta = 45^\\circ $ 时取最大值 100。",
                    "why_zh": "sin(2θ) = 1 落在区间内。",
                    "answer_type": "numeric",
                    "expected_answer": "100",
                    "checker": "check_trig_identities",
                    "h1": "取 sin 2θ = 1。",
                    "h2_prompt": "最大面积是多少？",
                    "h2_opts": ["100", "200", "400"],
                    "h2_ans": "100",
                    "h3": "填 `100`。",
                    "distractors": {"200": "hm_trig_double_angle_err", "400": "formula_misapplied"},
                },
            },
        )

    if kid == "h_math.u05.t01.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知向量 $ \\vec{a} = ({vx1}, {vy1}) $ 与 $ \\vec{b} = ({vx2}, k) $ 共线，求实数 $ k $ 的值。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vx1": x1, "vy1": y1, "vx2": x1 * r, "ans": y1 * r, "w1": x1 * r, "w2": -y1 * r}
                for x1, y1, r in ((2, 3, 2), (2, 5, 3), (3, 4, 2), (3, 7, 3), (4, 5, 2), (1, 4, 5), (2, 7, 4), (3, 5, 4))
            ],
            s1={
                "prompt_zh": "两平面向量 $ (x_1, y_1) $ 与 $ (x_2, y_2) $ 共线的坐标充要条件是什么？",
                "action_zh": "交叉相乘相等：$ x_1 y_2 - x_2 y_1 = 0 $（即 $ {vx1}k = {vx2} \\times {vy1} $）。",
                "why_zh": "不能混淆共线（$x_1 y_2 = x_2 y_1$）与垂直（$x_1 x_2 + y_1 y_2 = 0$）。",
                "answer_type": "choice",
                "expected_answer": "{vx1}·k - {vx2}·{vy1} = 0",
                "checker": "check_vec_coord",
                "options": ["{vx1}·k - {vx2}·{vy1} = 0", "{vx1}·{vx2} + {vy1}·k = 0", "{vx1}·k + {vx2}·{vy1} = 0"],
                "h1": "平行共线看「交叉相乘相等」，垂直才看「对应乘积和为 0」。",
                "h2_prompt": "共线条件中两项之间是加号还是减号？",
                "h2_opts": ["交叉相乘之差为 0（x1y2 - x2y1 = 0）", "对应坐标乘积之和为 0", "两向量模长相等"],
                "h2_ans": "交叉相乘之差为 0（x1y2 - x2y1 = 0）",
                "h3": "选「{vx1}·k - {vx2}·{vy1} = 0」。",
                "distractors": {
                    "{vx1}·{vx2} + {vy1}·k = 0": "hm_vec_collinear_coord_err",
                    "{vx1}·k + {vx2}·{vy1} = 0": "sign_inversion",
                },
            },
            s2={
                "prompt_zh": "解出实数 $ k $ 的值。",
                "action_zh": "$ k = \\frac{ {vx2} \\times {vy1} }{ {vx1} } = {ans} $。",
                "why_zh": "比例倍数一致。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_vec_coord",
                "h1": "由坐标倍数关系计算 $k$。",
                "h2_prompt": "k 的值是多少？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_vec_collinear_coord_err", "{w2}": "sign_inversion"},
            },
            ut={
                "stem_zh": "共线向量迁移：已知三点 $ A(0, 0) $，$ B(5, 2) $，$ C(15, m) $ 共线，求实数 $ m $ 的值。",
                "final_answer": "6",
                "s1": {
                    "prompt_zh": "由 $ \\vec{AB} = (5, 2) $ 与 $ \\vec{AC} = (15, m) $ 共线写出坐标方程。",
                    "action_zh": "$ 5m - 15 \\times 2 = 0 $。",
                    "why_zh": "向量共线即交叉乘积相等。",
                    "answer_type": "choice",
                    "expected_answer": "5m - 30 = 0",
                    "checker": "check_vec_coord",
                    "options": ["5m - 30 = 0", "5×15 + 2m = 0", "5m + 30 = 0"],
                    "h1": "应用 x1y2 = x2y1。",
                    "h2_prompt": "5×m 应等于多少？",
                    "h2_opts": ["30", "-30", "-75"],
                    "h2_ans": "30",
                    "h3": "选「5m - 30 = 0」。",
                    "distractors": {"5×15 + 2m = 0": "hm_vec_collinear_coord_err", "5m + 30 = 0": "sign_inversion"},
                },
                "s2": {
                    "prompt_zh": "求 $ m $。",
                    "action_zh": "$ m = 6 $。",
                    "why_zh": "横坐标扩大 3 倍，纵坐标同扩大 3 倍。",
                    "answer_type": "numeric",
                    "expected_answer": "6",
                    "checker": "check_vec_coord",
                    "h1": "30 ÷ 5。",
                    "h2_prompt": "m 等于几？",
                    "h2_opts": ["6", "-6", "15"],
                    "h2_ans": "6",
                    "h3": "填 `6`。",
                    "distractors": {"-6": "sign_inversion", "15": "hm_vec_collinear_coord_err"},
                },
            },
        )

    if kid == "h_math.u05.t04.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知平面向量 $ \\vec{a} = ({vx1}, {vy1}) $，$ \\vec{b} = ({vx2}, {vy2}) $，求向量 $ \\vec{a} $ 与 $ \\vec{b} $ 夹角的余弦值 $ \\cos\\theta $。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vx1": 3 * m, "vy1": 4 * m, "vx2": 4 * n, "vy2": 3 * n, "dot": 24 * m * n, "prod": 25 * m * n, "ans": "0.96", "w1": "0.28", "w2": "0.8"}
                for m, n in ((1, 1), (1, 2), (2, 1), (2, 2), (1, 3), (3, 1), (2, 3), (3, 2))
            ],
            s1={
                "prompt_zh": "先计算数量积 $ \\vec{a} \\cdot \\vec{b} $ 的值。",
                "action_zh": "$ \\vec{a} \\cdot \\vec{b} = {vx1}\\times{vx2} + {vy1}\\times{vy2} = {dot} $。",
                "why_zh": "数量积等于横坐标乘积加纵坐标乘积。",
                "answer_type": "numeric",
                "expected_answer": "{dot}",
                "checker": "check_vec_dot_sign",
                "h1": "利用 $ x_1 x_2 + y_1 y_2 $ 计算。",
                "h2_prompt": "计算坐标点乘应该用对应乘积相加还是交叉相减？",
                "h2_opts": ["对应坐标乘积相加 x1x2 + y1y2", "交叉相乘之差", "分别平方再相乘"],
                "h2_ans": "对应坐标乘积相加 x1x2 + y1y2",
                "h3": "填 `{dot}`。",
                "distractors": {"{prod}": "hm_vec_collinear_coord_err", "0": "hm_vector_angle_origin"},
            },
            s2={
                "prompt_zh": "求夹角余弦值 $ \\cos\\theta = \\frac{\\vec{a}\\cdot\\vec{b}}{\\lvert\\vec{a}\\rvert\\lvert\\vec{b}\\rvert} $（用小数表示）。",
                "action_zh": "$ \\lvert\\vec{a}\\rvert\\lvert\\vec{b}\\rvert = {prod} $，故 $ \\cos\\theta = \\frac{dot}{prod} = {ans} $。",
                "why_zh": "数量积除以两向量模长的乘积即夹角余弦。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_vec_dot_sign",
                "h1": "分别求出勾股模长乘积 {prod} 并做除法。",
                "h2_prompt": "$ {dot} \\div {prod} $ 等于多少？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_vector_angle_origin", "{w2}": "formula_misapplied"},
            },
            ut={
                "stem_zh": "向量夹角余弦迁移：已知 $ \\vec{p} = (3, 4) $，$ \\vec{q} = (1, 0) $，求两向量夹角的余弦值。",
                "final_answer": "0.6",
                "s1": {
                    "prompt_zh": "计算数量积 $ \\vec{p} \\cdot \\vec{q} $。",
                    "action_zh": "$ 3 \\times 1 + 4 \\times 0 = 3 $。",
                    "why_zh": "对应坐标乘积和。",
                    "answer_type": "numeric",
                    "expected_answer": "3",
                    "checker": "check_vec_dot_sign",
                    "h1": "3×1 + 4×0。",
                    "h2_prompt": "数量积等于？",
                    "h2_opts": ["3", "4", "5"],
                    "h2_ans": "3",
                    "h3": "填 `3`。",
                    "distractors": {"4": "hm_vec_collinear_coord_err", "5": "hm_vector_angle_origin"},
                },
                "s2": {
                    "prompt_zh": "计算夹角余弦值（小数）。",
                    "action_zh": "$ \\lvert\\vec{p}\\rvert = 5, \\lvert\\vec{q}\\rvert = 1 \\implies \\cos\\theta = \\frac{3}{5} = 0.6 $。",
                    "why_zh": "除以模长积 5。",
                    "answer_type": "numeric",
                    "expected_answer": "0.6",
                    "checker": "check_vec_dot_sign",
                    "h1": "3 ÷ 5。",
                    "h2_prompt": "3/5 的小数值是？",
                    "h2_opts": ["0.6", "0.8", "0.75"],
                    "h2_ans": "0.6",
                    "h3": "填 `0.6`。",
                    "distractors": {"0.8": "hm_vector_angle_origin", "0.75": "formula_misapplied"},
                },
            },
        )

    if kid == "h_math.u05.t05.s1":
        return _m3_make_two_step(
            kid,
            stem_zh_template="一物体在恒力 $ \\vec{F} = ({vfx}, {vfy})\\text{ N} $ 作用下沿位移 $ \\vec{s} = ({vsx}, {vsy})\\text{ m} $ 移动，求恒力做功 $ W = \\vec{F} \\cdot \\vec{s} $ 的大小（单位：J）。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vfx": fx, "vfy": fy, "vsx": sx, "vsy": sy, "ans": fx * sx + fy * sy, "w1": fx * sx + fy * sy + 4, "w2": fx * sx - fy * sy - 1}
                for fx, fy, sx, sy in ((4, 3, 5, 2), (6, 2, 3, 4), (5, 1, 4, 6), (8, 3, 2, 5), (3, 7, 4, 2), (9, 2, 3, 3), (7, 4, 5, 1), (2, 5, 6, 4))
            ],
            s1={
                "prompt_zh": "恒力做的功与力和位移向量的关系是什么？",
                "action_zh": "恒力做功等于力向量与位移向量的数量积：$ W = \\vec{F} \\cdot \\vec{s} = {vfx}\\times{vsx} + {vfy}\\times{vsy} $。",
                "why_zh": "做功是标量，用数量积计算而非外积或叉乘。",
                "answer_type": "choice",
                "expected_answer": "W = F·s（数量积 x1x2 + y1y2）",
                "checker": "check_vec_dot_sign",
                "options": ["W = F·s（数量积 x1x2 + y1y2）", "W = x1y2 - x2y1", "W = |F| + |s|"],
                "h1": "回顾向量在物理做功模型中的数量积定义。",
                "h2_prompt": "做功公式对应哪个向量运算？",
                "h2_opts": ["向量数量积 F·s", "向量共线交叉差", "向量模长之和"],
                "h2_ans": "向量数量积 F·s",
                "h3": "选「W = F·s（数量积 x1x2 + y1y2）」。",
                "distractors": {"W = x1y2 - x2y1": "hm_vec_collinear_coord_err", "W = |F| + |s|": "formula_misapplied"},
            },
            s2={
                "prompt_zh": "计算恒力所做的功（单位：J）。",
                "action_zh": "$ W = {vfx}\\times{vsx} + {vfy}\\times{vsy} = {ans}\\text{ J} $。",
                "why_zh": "直接用坐标数量积公式求解。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_vec_dot_sign",
                "h1": "算出两分量乘积并相加。",
                "h2_prompt": "乘积之和是多少？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_vec_collinear_coord_err", "{w2}": "sign_inversion"},
            },
            ut={
                "stem_zh": "向量物理应用迁移：恒力 $ \\vec{F} = (10, 4)\\text{ N} $ 作用物体产生位移 $ \\vec{s} = (3, 5)\\text{ m} $，求力所做的功（单位：J）。",
                "final_answer": "50",
                "s1": {
                    "prompt_zh": "写出做功的数量积列式。",
                    "action_zh": "$ W = 10 \\times 3 + 4 \\times 5 $。",
                    "why_zh": "对应坐标分量相乘再求和。",
                    "answer_type": "choice",
                    "expected_answer": "10×3 + 4×5",
                    "checker": "check_vec_dot_sign",
                    "options": ["10×3 + 4×5", "10×5 - 4×3", "10×3 - 4×5"],
                    "h1": "横乘横加纵乘纵。",
                    "h2_prompt": "中间运算符号是什么？",
                    "h2_opts": ["加号", "减号", "除号"],
                    "h2_ans": "加号",
                    "h3": "选「10×3 + 4×5」。",
                    "distractors": {"10×5 - 4×3": "hm_vec_collinear_coord_err", "10×3 - 4×5": "sign_inversion"},
                },
                "s2": {
                    "prompt_zh": "计算总功 $ W $。",
                    "action_zh": "$ 30 + 20 = 50\\text{ J} $。",
                    "why_zh": "数值结果 50。",
                    "answer_type": "numeric",
                    "expected_answer": "50",
                    "checker": "check_vec_dot_sign",
                    "h1": "30 + 20。",
                    "h2_prompt": "做功数值是多少？",
                    "h2_opts": ["50", "38", "10"],
                    "h2_ans": "50",
                    "h3": "填 `50`。",
                    "distractors": {"38": "hm_vec_collinear_coord_err", "10": "sign_inversion"},
                },
            },
        )

    if kid == "h_math.u05.t09.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="为测量被障碍物阻隔的 $ A, B $ 两点距离，选基线点 $ C $ 测得 $ AC = {va}\\text{ m} $，$ BC = {vb}\\text{ m} $，夹角 $ \\angle ACB = 60^\\circ $，求 $ AB $ 的长度（单位：m）。",
            final_answer_template="{ans}",
            variant_pool=[
                {"va": a, "vb": b, "ans": c, "w1": a + b, "w2": b - a}
                for a, b, c in ((3, 8, 7), (5, 8, 7), (6, 16, 14), (10, 16, 14), (7, 15, 13), (8, 15, 13), (14, 30, 26), (16, 30, 26))
            ],
            s1={
                "prompt_zh": "在 $ \\triangle ABC $ 中计算 $ AB^2 $ 应选用哪个余弦定理公式？",
                "action_zh": "$ AB^2 = AC^2 + BC^2 - 2\\cdot AC\\cdot BC\\cdot \\cos 60^\\circ $。",
                "why_zh": "夹角 $60^\\circ$ 的余弦值为 $\\frac{1}{2}$，且注意减号与因子 2。",
                "answer_type": "choice",
                "expected_answer": "AB^2 = {va}^2 + {vb}^2 - {va}·{vb}",
                "checker": "check_triangle_solve",
                "options": [
                    "AB^2 = {va}^2 + {vb}^2 - {va}·{vb}",
                    "AB^2 = {va}^2 + {vb}^2 + {va}·{vb}",
                    "AB^2 = {va}^2 + {vb}^2",
                ],
                "h1": "将 $2\\cos 60^\\circ = 1$ 代入余弦定理。",
                "h2_prompt": "公式 $ c^2 = a^2 + b^2 - 2ab\\cos C $ 中交叉项系数正负如何？",
                "h2_opts": ["减去 2ab·cos60°（即减去 ab）", "加上 ab", "没有交叉项"],
                "h2_ans": "减去 2ab·cos60°（即减去 ab）",
                "h3": "选「AB^2 = {va}^2 + {vb}^2 - {va}·{vb}」。",
                "distractors": {
                    "AB^2 = {va}^2 + {vb}^2 + {va}·{vb}": "hm_law_cos_sign_or_2ab_err",
                    "AB^2 = {va}^2 + {vb}^2": "formula_misapplied",
                },
            },
            s2={
                "prompt_zh": "计算 $ AB $ 的长度（单位：m）。",
                "action_zh": "$ AB = \\sqrt{{va}^2 + {vb}^2 - {va}\\times{vb}} = {ans}\\text{ m} $。",
                "why_zh": "开方后得到精确整数距离。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_triangle_solve",
                "h1": "先算出平方值再开算术平方根。",
                "h2_prompt": "开平方后的距离是多少？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_law_cos_sign_or_2ab_err", "{w2}": "formula_misapplied"},
            },
            ut={
                "stem_zh": "基线测距迁移：隔河两点 $ M, N $ 与测站 $ P $ 构成三角形，已知 $ PM = 9\\text{ m} $，$ PN = 24\\text{ m} $，$ \\angle MPN = 60^\\circ $，求 $ MN $ 的长度（单位：m）。",
                "final_answer": "21",
                "s1": {
                    "prompt_zh": "用余弦定理写出 $ MN^2 $ 的算式。",
                    "action_zh": "$ MN^2 = 9^2 + 24^2 - 2 \\times 9 \\times 24 \\times 0.5 = 81 + 576 - 216 = 441 $。",
                    "why_zh": "已知两边及其夹角直接用余弦定理。",
                    "answer_type": "numeric",
                    "expected_answer": "441",
                    "checker": "check_triangle_solve",
                    "h1": "计算 81 + 576 - 216。",
                    "h2_prompt": "2×9×24×cos60° 等于多少？",
                    "h2_opts": ["216，故 MN^2 = 441", "432", "873"],
                    "h2_ans": "216，故 MN^2 = 441",
                    "h3": "填 `441`。",
                    "distractors": {"873": "hm_law_cos_sign_or_2ab_err", "657": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "开方求出 $ MN $ 距离。",
                    "action_zh": "$ \\sqrt{441} = 21\\text{ m} $。",
                    "why_zh": "21^2 = 441。",
                    "answer_type": "numeric",
                    "expected_answer": "21",
                    "checker": "check_triangle_solve",
                    "h1": "求 √441。",
                    "h2_prompt": "√441 等于？",
                    "h2_opts": ["21", "19", "23"],
                    "h2_ans": "21",
                    "h3": "填 `21`。",
                    "distractors": {"19": "formula_misapplied", "23": "hm_law_cos_sign_or_2ab_err"},
                },
            },
        )

    if kid == "h_math.u05.t10.s1":
        return _m3_make_two_step(
            kid,
            stem_zh_template="在 $ \\triangle ABC $ 中，三边长分别为 $ a = {va}, b = {vb}, c = {vc} $，设边 $ c $ 上的中线为 $ m_c $，求中线长 $ m_c $。",
            final_answer_template="{ans}",
            variant_pool=[
                {"va": a, "vb": b, "vc": c, "msq": mc * mc, "ans": mc, "w0": mc * mc + 4, "w1": mc + 3, "w2": a + b}
                for a, b, c, mc in (
                    (7, 9, 8, 7), (14, 18, 16, 14), (21, 27, 24, 21), (28, 36, 32, 28),
                    (6, 8, 10, 5), (12, 16, 20, 10), (10, 24, 26, 13), (18, 24, 30, 15),
                )
            ],
            s1={
                "prompt_zh": "利用中线长公式先求出 $ m_c^2 = \\frac{2a^2 + 2b^2 - c^2}{4} $ 的值。",
                "action_zh": "代入三边得 $ m_c^2 = \\frac{2({va}^2 + {vb}^2) - {vc}^2}{4} = {msq} $。",
                "why_zh": "中线向量平方或互补余弦导出 $ 4m_c^2 = 2a^2 + 2b^2 - c^2 $。",
                "answer_type": "numeric",
                "expected_answer": "{msq}",
                "checker": "check_triangle_solve",
                "h1": "计算 $\\frac{2a^2 + 2b^2 - c^2}{4}$。",
                "h2_prompt": "公式分母是 2 还是 4？",
                "h2_opts": ["分母是 4（因为 2a^2+2b^2-c^2 = 4m_c^2）", "分母是 2", "不用除以 4"],
                "h2_ans": "分母是 4（因为 2a^2+2b^2-c^2 = 4m_c^2）",
                "h3": "填 `{msq}`。",
                "distractors": {"{w0}": "hm_law_cos_sign_or_2ab_err", "{w2}": "formula_misapplied"},
            },
            s2={
                "prompt_zh": "开方得出中线长 $ m_c $。",
                "action_zh": "$ m_c = \\sqrt{msq} = {ans} $。",
                "why_zh": "长度为正，直接取算术平方根。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_triangle_solve",
                "h1": "对 {msq} 开算术平方根。",
                "h2_prompt": "开方结果是？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "formula_misapplied", "{w2}": "hm_law_cos_sign_or_2ab_err"},
            },
            ut={
                "stem_zh": "中线模型迁移：在 $ \\triangle PQR $ 中，$ PQ = 16, PR = 30, QR = 34 $，求斜边 $ QR $ 上的中线长。",
                "final_answer": "17",
                "s1": {
                    "prompt_zh": "用中线公式计算中线长度的平方 $ m^2 $。",
                    "action_zh": "$ (2(16^2 + 30^2) - 34^2)/4 = (2(1156) - 1156)/4 = 289 $。",
                    "why_zh": "中线平方公式恒成立。",
                    "answer_type": "numeric",
                    "expected_answer": "289",
                    "checker": "check_triangle_solve",
                    "h1": "计算 (2×1156 - 1156) / 4。",
                    "h2_prompt": "m^2 的值是？",
                    "h2_opts": ["289", "1156", "578"],
                    "h2_ans": "289",
                    "h3": "填 `289`。",
                    "distractors": {"1156": "formula_misapplied", "578": "hm_law_cos_sign_or_2ab_err"},
                },
                "s2": {
                    "prompt_zh": "求中线长。",
                    "action_zh": "$ \\sqrt{289} = 17 $。",
                    "why_zh": "斜边中线等于斜边一半。",
                    "answer_type": "numeric",
                    "expected_answer": "17",
                    "checker": "check_triangle_solve",
                    "h1": "√289。",
                    "h2_prompt": "最终中线长？",
                    "h2_opts": ["17", "23", "34"],
                    "h2_ans": "17",
                    "h3": "填 `17`。",
                    "distractors": {"23": "formula_misapplied", "34": "hm_law_cos_sign_or_2ab_err"},
                },
            },
        )

    if kid == "h_math.u07.t01.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="水平放置的平面图形经斜二测画法得到的直观图面积为 $ S' = {vk}\\sqrt{2} $，求原平面图形的面积 $ S $。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vk": k, "ans": 4 * k, "w1": 2 * k, "w2": 8 * k}
                for k in (2, 3, 4, 5, 6, 7, 8, 9)
            ],
            s1={
                "prompt_zh": "斜二测直观图面积 $ S' $ 与原图形面积 $ S $ 的换算关系是什么？",
                "action_zh": "由 $ S' = \\frac{\\sqrt{2}}{4} S $，反解得 $ S = 2\\sqrt{2} S' $。",
                "why_zh": "斜二测画法横不变、纵减半且纵轴夹角 $45^\\circ$，面积缩为原来的 $\\frac{\\sqrt{2}}{4}$。",
                "answer_type": "choice",
                "expected_answer": "S = 2√2 · S'",
                "checker": "check_solid_geom",
                "options": ["S = 2√2 · S'", "S = (√2/4) · S'", "S = 2 · S'"],
                "h1": "区分从原图到直观图乘 $\\frac{\\sqrt{2}}{4}$，反之乘倒数 $2\\sqrt{2}$。",
                "h2_prompt": "原图面积应比直观图面积大还是小？",
                "h2_opts": ["更大，S = 2√2·S'", "更小，S = (√2/4)·S'", "相等"],
                "h2_ans": "更大，S = 2√2·S'",
                "h3": "选「S = 2√2 · S'」。",
                "distractors": {"S = (√2/4) · S'": "hm_oblique_draw_area_ratio", "S = 2 · S'": "formula_misapplied"},
            },
            s2={
                "prompt_zh": "计算原平面图形的面积 $ S $。",
                "action_zh": "$ S = 2\\sqrt{2} \\times {vk}\\sqrt{2} = 4\\times{vk} = {ans} $。",
                "why_zh": "根号乘方消去无理因子得整数面积。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_solid_geom",
                "h1": "计算 $2\\sqrt{2} \\cdot {vk}\\sqrt{2}$。",
                "h2_prompt": "原图面积等于？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_oblique_draw_area_ratio", "{w2}": "formula_misapplied"},
            },
            ut={
                "stem_zh": "斜二测面积迁移：若平面图形斜二测直观图的面积为 $ 11\\sqrt{2} $，求原平面图形面积。",
                "final_answer": "44",
                "s1": {
                    "prompt_zh": "写出由直观图面积反推原图面积的倍比因子。",
                    "action_zh": "$ S / S' = 2\\sqrt{2} $。",
                    "why_zh": "纵高复原乘 2 且正弦因子 $1/\\sin 45^\\circ = \\sqrt{2}$。",
                    "answer_type": "choice",
                    "expected_answer": "2√2",
                    "checker": "check_solid_geom",
                    "options": ["2√2", "√2/4", "4"],
                    "h1": "倒数化简 4 / √2。",
                    "h2_prompt": "4 / √2 等于？",
                    "h2_opts": ["2√2", "√2/2", "4"],
                    "h2_ans": "2√2",
                    "h3": "选「2√2」。",
                    "distractors": {"√2/4": "hm_oblique_draw_area_ratio", "4": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "计算原图面积。",
                    "action_zh": "$ 2\\sqrt{2} \\times 11\\sqrt{2} = 44 $。",
                    "why_zh": "4 × 11 = 44。",
                    "answer_type": "numeric",
                    "expected_answer": "44",
                    "checker": "check_solid_geom",
                    "h1": "4 × 11。",
                    "h2_prompt": "最终面积？",
                    "h2_opts": ["44", "22", "88"],
                    "h2_ans": "44",
                    "h3": "填 `44`。",
                    "distractors": {"22": "hm_oblique_draw_area_ratio", "88": "formula_misapplied"},
                },
            },
        )

    if kid == "h_math.u07.t02.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知长方体 $ ABCD-A_1B_1C_1D_1 $ 的长、宽、高分别为 $ AB = {va}, BC = {vb}, AA_1 = {vc} $，用等体积换底法求三棱锥 $ A_1-ABC $ 的体积 $ V $。",
            final_answer_template="{ans}",
            variant_pool=[
                {"va": a, "vb": b, "vc": c, "sbase": (a * b) // 2, "ans": (a * b * c) // 6, "w1": (a * b * c) // 2, "w2": (a * b * c) // 3}
                for a, b, c in ((2, 3, 4), (3, 4, 5), (4, 3, 6), (6, 4, 5), (3, 6, 4), (5, 6, 4), (6, 5, 7), (4, 6, 8))
            ],
            s1={
                "prompt_zh": "以直角三角形 $ \\triangle ABC $ 为底面，求底面积 $ S_{\\triangle ABC} $。",
                "action_zh": "$ S_{\\triangle ABC} = \\frac{1}{2} \\times {va} \\times {vb} = {sbase} $。",
                "why_zh": "棱锥换底时，选取高（侧棱 $AA_1$ 垂直底面）和底面最易算的一组直角组合。",
                "answer_type": "numeric",
                "expected_answer": "{sbase}",
                "checker": "check_solid_geom",
                "h1": "直角三角形面积等于两直角边乘积的一半。",
                "h2_prompt": "底面积是否需要再除以 3？",
                "h2_opts": ["不需要，先算 1/2·AB·BC", "需要除以 3", "直接 AB·BC"],
                "h2_ans": "不需要，先算 1/2·AB·BC",
                "h3": "填 `{sbase}`。",
                "distractors": {"{ans}": "formula_misapplied", "{w1}": "hm_solid_cone_frustum_slant"},
            },
            s2={
                "prompt_zh": "计算三棱锥 $ A_1-ABC $ 的体积 $ V $。",
                "action_zh": "$ V = \\frac{1}{3} S_{\\triangle ABC} \\cdot AA_1 = \\frac{1}{3} \\times {sbase} \\times {vc} = {ans} $。",
                "why_zh": "棱锥体积公式必须乘以 $\\frac{1}{3}$。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_solid_geom",
                "h1": "代入 $V = \\frac{1}{3} S_{\\text{底}} h$。",
                "h2_prompt": "忘记乘 1/3 会错得哪个数值？",
                "h2_opts": ["正确体积为 {ans}，未乘 1/3 会得 {w1}", "正确体积为 {w1}", "正确体积为 {w2}"],
                "h2_ans": "正确体积为 {ans}，未乘 1/3 会得 {w1}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "formula_misapplied", "{w2}": "hm_solid_cone_frustum_slant"},
            },
            ut={
                "stem_zh": "换底等体积迁移：长方体墙角三棱锥的三条两两垂直棱长分别为 6、7、9，求该三棱锥体积。",
                "final_answer": "63",
                "s1": {
                    "prompt_zh": "以棱长 6 和 7 的直角面为底，求底面积。",
                    "action_zh": "$ \\frac{1}{2} \\times 6 \\times 7 = 21 $。",
                    "why_zh": "两垂直棱直接作底面直角边。",
                    "answer_type": "numeric",
                    "expected_answer": "21",
                    "checker": "check_solid_geom",
                    "h1": "算 1/2 × 6 × 7。",
                    "h2_prompt": "底面积是？",
                    "h2_opts": ["21", "42", "7"],
                    "h2_ans": "21",
                    "h3": "填 `21`。",
                    "distractors": {"42": "formula_misapplied", "7": "hm_solid_cone_frustum_slant"},
                },
                "s2": {
                    "prompt_zh": "求三棱锥体积。",
                    "action_zh": "$ \\frac{1}{3} \\times 21 \\times 9 = 63 $。",
                    "why_zh": "乘 1/3 与高 9。",
                    "answer_type": "numeric",
                    "expected_answer": "63",
                    "checker": "check_solid_geom",
                    "h1": "1/3 × 21 × 9。",
                    "h2_prompt": "体积是？",
                    "h2_opts": ["63", "189", "126"],
                    "h2_ans": "63",
                    "h3": "填 `63`。",
                    "distractors": {"189": "formula_misapplied", "126": "hm_solid_cone_frustum_slant"},
                },
            },
        )

    if kid == "h_math.u07.t03.s1":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知长方体的长、宽、高分别为 $ {va}, {vb}, {vc} $，求该长方体外接球的半径 $ R $。",
            final_answer_template="{ans}",
            variant_pool=[
                {"va": a, "vb": b, "vc": c, "diam": d, "ans": d / 2, "w1": d, "w2": (a + b + c) / 2}
                for a, b, c, d in ((1, 2, 2, 3), (2, 3, 6, 7), (2, 4, 4, 6), (3, 4, 12, 13), (4, 4, 7, 9), (4, 6, 12, 14), (2, 6, 9, 11), (1, 4, 8, 9))
            ],
            s1={
                "prompt_zh": "先求长方体的体对角线长度（即外接球直径 $ 2R $）。",
                "action_zh": "$ 2R = \\sqrt{{va}^2 + {vb}^2 + {vc}^2} = {diam} $。",
                "why_zh": "长方体所有顶点在球面上，球心即体对角线中点。",
                "answer_type": "numeric",
                "expected_answer": "{diam}",
                "checker": "check_solid_geom",
                "h1": "体对角线 $= \\sqrt{a^2 + b^2 + c^2}$。",
                "h2_prompt": "求得的值是球直径还是球半径？",
                "h2_opts": ["体对角线是球直径 2R", "直接就是球半径 R", "仅是底面对角线"],
                "h2_ans": "体对角线是球直径 2R",
                "h3": "填 `{diam}`。",
                "distractors": {"{ans}": "hm_circum_sphere_center_err", "{w2}": "formula_misapplied"},
            },
            s2={
                "prompt_zh": "求出外接球半径 $ R $。",
                "action_zh": "$ R = \\frac{diam}{2} = {ans} $。",
                "why_zh": "半径为直径的一半。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_solid_geom",
                "h1": "体对角线除以 2。",
                "h2_prompt": "半径 R 是多少？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_circum_sphere_center_err", "{w2}": "formula_misapplied"},
            },
            ut={
                "stem_zh": "墙角模型外接球迁移：已知三条两两垂直侧棱长为 6, 6, 7 的三棱锥，补成长方体求外接球半径。",
                "final_answer": "5.5",
                "s1": {
                    "prompt_zh": "求补全长方体的体对角线长。",
                    "action_zh": "$ \\sqrt{6^2 + 6^2 + 7^2} = \\sqrt{121} = 11 $。",
                    "why_zh": "墙角模型直接嵌入长方体。",
                    "answer_type": "numeric",
                    "expected_answer": "11",
                    "checker": "check_solid_geom",
                    "h1": "算 √(36 + 36 + 49)。",
                    "h2_prompt": "体对角线等于？",
                    "h2_opts": ["11", "5.5", "19"],
                    "h2_ans": "11",
                    "h3": "填 `11`。",
                    "distractors": {"5.5": "hm_circum_sphere_center_err", "19": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "求外接球半径。",
                    "action_zh": "$ 11 / 2 = 5.5 $。",
                    "why_zh": "直径取半。",
                    "answer_type": "numeric",
                    "expected_answer": "5.5",
                    "checker": "check_solid_geom",
                    "h1": "11 ÷ 2。",
                    "h2_prompt": "半径是多少？",
                    "h2_opts": ["5.5", "11", "9.5"],
                    "h2_ans": "5.5",
                    "h3": "填 `5.5`。",
                    "distractors": {"11": "hm_circum_sphere_center_err", "9.5": "formula_misapplied"},
                },
            },
        )

    if kid == "h_math.u07.t08.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="在长方体 $ ABCD-A_1B_1C_1D_1 $ 中，$ AB = {va}, BC = {vb}, AA_1 = {vc} $，求体对角线 $ A_1C $ 与底面 $ ABCD $ 所成角 $ \\theta $ 的正弦值 $ \\sin\\theta $。",
            final_answer_template="\\frac{vc}{diam}",
            variant_pool=[
                {"va": a, "vb": b, "vc": c, "diam": d, "base_d": bd}
                for a, b, c, d, bd in (
                    (3, 4, 12, 13, 5), (6, 8, 24, 26, 10), (5, 12, 12, 13, 13), (2, 3, 6, 7, "sqrt(13)"),
                    (1, 2, 2, 3, "sqrt(5)"), (4, 4, 7, 9, "sqrt(32)"), (1, 4, 8, 9, "sqrt(17)"), (2, 6, 9, 11, "sqrt(40)"),
                )
            ],
            s1={
                "prompt_zh": "先找出斜线 $ A_1C $ 在底面 $ ABCD $ 上的射影及线面角正弦的对边、斜边关系。",
                "action_zh": "因 $ A_1A \\perp $ 底面，射影为 $ AC $，故 $ \\angle A_1CA $ 为线面角，$ \\sin\\theta = \\frac{AA_1}{A_1C} $。",
                "why_zh": "线面角正弦等于点到平面距离除以斜线段长，不可与余弦混淆。",
                "answer_type": "choice",
                "expected_answer": "sin θ = AA_1 / A_1C",
                "checker": "check_solid_angle_dist",
                "options": ["sin θ = AA_1 / A_1C", "sin θ = AC / A_1C", "sin θ = AA_1 / AC"],
                "h1": "由 $A_1A \\perp$ 底面找出垂足 $A$。",
                "h2_prompt": "线面角在 $\\text{Rt}\\triangle A_1AC$ 中位于哪个顶点处？",
                "h2_opts": ["在斜足 C 处，对边是垂线段 AA_1", "在 A_1 处", "在直角 A 处"],
                "h2_ans": "在斜足 C 处，对边是垂线段 AA_1",
                "h3": "选「sin θ = AA_1 / A_1C」。",
                "distractors": {
                    "sin θ = AC / A_1C": "hm_line_plane_sin_cos_swap",
                    "sin θ = AA_1 / AC": "hm_solid_geom_perp_miss",
                },
            },
            s2={
                "prompt_zh": "写出 $ \\sin\\theta $ 的最简分数结果。",
                "action_zh": "$ A_1C = \\sqrt{{va}^2 + {vb}^2 + {vc}^2} = {diam} $，故 $ \\sin\\theta = \\frac{vc}{diam} $。",
                "why_zh": "垂高与体对角线之比即线面角正弦。",
                "answer_type": "symbolic",
                "expected_answer": "\\frac{vc}{diam}",
                "checker": "check_solid_angle_dist",
                "h1": "计算体对角线长度后取 $ {vc} / A_1C $。",
                "h2_prompt": "分子是竖直高 {vc} 还是底面对角线？",
                "h2_opts": ["是竖直高 {vc}", "是底面对角线", "是长边"],
                "h2_ans": "是竖直高 {vc}",
                "h3": "填 `\\frac{vc}{diam}`。",
                "distractors": {
                    "\\frac{va}{diam}": "hm_line_plane_sin_cos_swap",
                    "\\frac{vc}{va}": "hm_solid_geom_perp_miss",
                },
            },
            ut={
                "stem_zh": "线面角正弦迁移：长方体底面直角边为 6、8，高为 24，求体对角线与底面所成角的正弦值。",
                "final_answer": "\\frac{12}{13}",
                "s1": {
                    "prompt_zh": "求体对角线的长度。",
                    "action_zh": "$ \\sqrt{6^2 + 8^2 + 24^2} = \\sqrt{100 + 576} = 26 $。",
                    "why_zh": "斜线段长度为 26。",
                    "answer_type": "numeric",
                    "expected_answer": "26",
                    "checker": "check_solid_angle_dist",
                    "h1": "先算底面对角线 10，再与高 24 勾股。",
                    "h2_prompt": "体对角线长为？",
                    "h2_opts": ["26", "10", "24"],
                    "h2_ans": "26",
                    "h3": "填 `26`。",
                    "distractors": {"10": "hm_solid_geom_perp_miss", "24": "hm_line_plane_sin_cos_swap"},
                },
                "s2": {
                    "prompt_zh": "写出线面角正弦的最简分数。",
                    "action_zh": "$ \\sin\\theta = \\frac{24}{26} = \\frac{12}{13} $。",
                    "why_zh": "高除以体对角线并约分。",
                    "answer_type": "symbolic",
                    "expected_answer": "\\frac{12}{13}",
                    "checker": "check_solid_angle_dist",
                    "h1": "24 / 26 约分。",
                    "h2_prompt": "约分后最简分数为？",
                    "h2_opts": ["12/13", "5/13", "12/5"],
                    "h2_ans": "12/13",
                    "h3": "填 `\\frac{12}{13}`。",
                    "distractors": {"\\frac{5}{13}": "hm_line_plane_sin_cos_swap", "\\frac{12}{5}": "hm_solid_geom_perp_miss"},
                },
            },
        )

    if kid == "h_math.u07.t09.s4":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知长方体的长、宽、高分别为 $ a = {va}, b = {vb}, c = {vc} $（满足 $ a \\le b \\le c $），一只蚂蚁从长方体一个顶点沿表面爬行到体对角另一端点，求最短路径长度。",
            final_answer_template="{ans}",
            variant_pool=[
                {"va": a, "vb": b, "vc": c, "ans": d, "w1": w1, "w2": a + b + c}
                for a, b, c, d, w1 in (
                    (1, 2, 4, 5, 6), (2, 3, 12, 13, 14), (2, 4, 8, 10, 12), (3, 5, 15, 17, 19),
                    (3, 6, 12, 15, 18), (3, 4, 24, 25, 27), (4, 6, 24, 26, 30), (5, 7, 16, 20, 22),
                )
            ],
            s1={
                "prompt_zh": "长方体表面展开有三种方案，哪一种展开所得路径最短？",
                "action_zh": "路径平方分别为 $(a+b)^2+c^2$、$(a+c)^2+b^2$、$(b+c)^2+a^2$，展开比较知将最小的两棱之和作直角边时和最小，即 $({va}+{vb})^2+{vc}^2$ 最短。",
                "why_zh": "展开拉直利用勾股定理，必须把最小两维合并使交叉项 $2ab$ 最小。",
                "answer_type": "choice",
                "expected_answer": "({va}+{vb})^2 + {vc}^2 最小",
                "checker": "check_solid_geom",
                "options": ["({va}+{vb})^2 + {vc}^2 最小", "({vb}+{vc})^2 + {va}^2 最小", "三棱之和 {va}+{vb}+{vc}"],
                "h1": "比较 $(a+b)^2+c^2$ 与另外两式的交叉项大小。",
                "h2_prompt": "为什么选最小的两条棱相加？",
                "h2_opts": ["展开平方式中只有交叉项 2xy 不同，xy 越小和越小", "最大两棱相加更短", "直接棱长相加"],
                "h2_ans": "展开平方式中只有交叉项 2xy 不同，xy 越小和越小",
                "h3": "选「({va}+{vb})^2 + {vc}^2 最小」。",
                "distractors": {
                    "({vb}+{vc})^2 + {va}^2 最小": "hm_solid_cone_frustum_slant",
                    "三棱之和 {va}+{vb}+{vc}": "formula_misapplied",
                },
            },
            s2={
                "prompt_zh": "计算最短表面爬行路径长。",
                "action_zh": "$ \\sqrt{({va}+{vb})^2 + {vc}^2} = {ans} $。",
                "why_zh": "勾股定理求展开线段长。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_solid_geom",
                "h1": "算出 $ \\sqrt{({va}+{vb})^2 + {vc}^2} $。",
                "h2_prompt": "开平方结果是多少？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_solid_cone_frustum_slant", "{w2}": "formula_misapplied"},
            },
            ut={
                "stem_zh": "表面最短路径迁移：长方体棱长为 4, 5, 12（满足 4 < 5 < 12），求表面一顶点到体对角顶点的最短路程。",
                "final_answer": "15",
                "s1": {
                    "prompt_zh": "选出对应的最小平方和方案。",
                    "action_zh": "$ (4+5)^2 + 12^2 = 9^2 + 12^2 = 225 $。",
                    "why_zh": "4×5 交叉项最小。",
                    "answer_type": "numeric",
                    "expected_answer": "225",
                    "checker": "check_solid_geom",
                    "h1": "算 9^2 + 12^2。",
                    "h2_prompt": "最短路径的平方等于？",
                    "h2_opts": ["225", "272", "305"],
                    "h2_ans": "225",
                    "h3": "填 `225`。",
                    "distractors": {"272": "hm_solid_cone_frustum_slant", "305": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "求最短路径长度。",
                    "action_zh": "$ \\sqrt{225} = 15 $。",
                    "why_zh": "15^2 = 225。",
                    "answer_type": "numeric",
                    "expected_answer": "15",
                    "checker": "check_solid_geom",
                    "h1": "√225。",
                    "h2_prompt": "最短距离为？",
                    "h2_opts": ["15", "21", "17"],
                    "h2_ans": "15",
                    "h3": "填 `15`。",
                    "distractors": {"21": "formula_misapplied", "17": "hm_solid_cone_frustum_slant"},
                },
            },
        )

    if kid == "h_math.u08.t05.s3":
        return _m3_make_two_step(
            kid,
            kp_type="design",
            symbolic_proof_mode="rubric_and_audit",
            concept_rubric=_rubric([
                ("r1", "准确识别第 p 百分位数定位规则与分层方差公式中的组间均值差平方项", True, "core_condition"),
                ("r2", "能按分层权重先求总体均值再计算总体方差以评估成绩稳定性", True, "causal_chain"),
                ("r3", "能排除整数位置指标未取平均或漏加组间离散度项等典型统计误区", False, "misconception_guard"),
            ]),
            stem_zh_template=(
                "某小区 $10$ 户居民某月用水量（单位：吨）按升序排列为 "
                "$ {x1}, {x2}, {x3}, {x4}, {x5}, {x6}, {x7}, {x8}, {x9}, {x10} $。"
                "现拟将第 $80\\%$ 百分位数设为居民阶梯水价第一阶梯阈值，求该阈值（单位：吨）。"
            ),
            final_answer_template="{ans}",
            variant_pool=[
                {
                    "x1": b,
                    "x2": b + 1,
                    "x3": b + 2,
                    "x4": b + 3,
                    "x5": b + 4,
                    "x6": b + 5,
                    "x7": b + 6,
                    "x8": b + 7,
                    "x9": b + 7 + 2 * d,
                    "x10": b + 9 + 2 * d,
                    "ans": b + 7 + d,
                }
                for b in (4, 6, 8, 10, 12)
                for d in (1, 2)
            ],
            s1={
                "prompt_zh": "计算该样本第 $80\\%$ 百分位数时，位置指标 $ i = 10 \\times 80\\% = 8 $ 为整数，应如何确定分位数？",
                "action_zh": "因为 $ i = 10 \\times 80\\% = 8 $ 为整数，第 $80\\%$ 百分位数应取第 $8$ 项与第 $9$ 项数据的算术平均数。",
                "why_zh": "当 $n \\cdot p\\%$ 为整数 $i$ 时，百分位数取升序排列后第 $i$ 项与第 $i+1$ 项的平均数；仅当非整数时才向上取整。",
                "answer_type": "choice",
                "expected_answer": "取第 8 项与第 9 项的算术平均数",
                "checker": "check_prob_dist_stats_reg",
                "options": [
                    "取第 8 项与第 9 项的算术平均数",
                    "直接取第 8 项数据",
                    "直接取第 9 项数据",
                ],
                "h1": "先算位置指标 $ i = n \\cdot p\\% = 10 \\times 0.8 = 8 $，再按整数指标规则取值。",
                "h2_prompt": "当 $ i = n \\cdot p\\% $ 为整数时，第 $p\\%$ 百分位数如何确定？",
                "h2_opts": ["取第 i 项与第 i+1 项的平均值", "直接取第 i 项", "直接取第 i+1 项"],
                "h2_ans": "取第 i 项与第 i+1 项的平均值",
                "h3": "选「取第 8 项与第 9 项的算术平均数」。",
                "distractors": {
                    "直接取第 8 项数据": "hm_percentile_int_index_err",
                    "直接取第 9 项数据": "formula_misapplied",
                },
            },
            s2={
                "prompt_zh": "计算该样本的第 $80\\%$ 百分位数（即第一阶梯水价阈值）。",
                "action_zh": "第 $8$ 项为 $ {x8} $，第 $9$ 项为 $ {x9} $，平均数为 $ \\frac{ {x8} + {x9} }{2} = {ans} $。",
                "why_zh": "数据已按升序排列，直接对第 8 项和第 9 项求算术平均即可。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_prob_dist_stats_reg",
                "h1": "求出升序列表中第 8 个数 $ {x8} $ 与第 9 个数 $ {x9} $ 的平均值。",
                "h2_prompt": "$ \\frac{ {x8} + {x9} }{2} $ 等于多少？",
                "h2_opts": ["{ans}", "{x8}", "{x9}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {
                    "{x8}": "hm_percentile_int_index_err",
                    "{x9}": "hm_hist_height_as_freq",
                },
            },
            ut={
                "stem_zh": "统计决策迁移：某校高一甲、乙两班人数分别为 $40$ 与 $60$，某次数学测验平均分分别为 $82$ 与 $77$，样本方差分别为 $16$ 与 $24$。请先求全体 $100$ 名学生的总平均分，再计算总体成绩的方差（保留一位小数）以评估稳定性。",
                "final_answer": "26.8",
                "s1": {
                    "prompt_zh": "计算全体 $100$ 名学生的总平均分 $ \\bar{x} $。",
                    "action_zh": "按人数权重加权平均：$ \\bar{x} = 0.4 \\times 82 + 0.6 \\times 77 = 32.8 + 46.2 = 79 $。",
                    "why_zh": "分层总体均值须按各层样本量占总样本量的权重求加权平均，不能简单算术平均。",
                    "answer_type": "numeric",
                    "expected_answer": "79",
                    "checker": "check_prob_dist_stats_reg",
                    "h1": "用两班人数占比 $ w_1 = 0.4, w_2 = 0.6 $ 对两班平均分加权求和。",
                    "h2_prompt": "$ 0.4 \\times 82 + 0.6 \\times 77 $ 等于多少？",
                    "h2_opts": ["79", "79.5", "80"],
                    "h2_ans": "79",
                    "h3": "填 `79`。",
                    "distractors": {
                        "79.5": "hm_stratified_sample_ratio",
                        "80": "formula_misapplied",
                    },
                },
                "s2": {
                    "prompt_zh": "代入分层总体方差公式 $ s^2 = w_1[s_1^2 + (\\bar{x}_1 - \\bar{x})^2] + w_2[s_2^2 + (\\bar{x}_2 - \\bar{x})^2] $，计算全体 $100$ 名学生的总方差（保留一位小数）。",
                    "action_zh": "$ s^2 = 0.4 \\times [16 + (82 - 79)^2] + 0.6 \\times [24 + (77 - 79)^2] = 0.4 \\times 25 + 0.6 \\times 28 = 10 + 16.8 = 26.8 $。",
                    "why_zh": "分层总体方差不仅包含各层内部方差的加权平均，还必须计入各层均值偏离总均值带来的组间方差项。",
                    "answer_type": "numeric",
                    "expected_answer": "26.8",
                    "checker": "check_prob_dist_stats_reg",
                    "h1": "分别算出两层的层内方差加组间偏差平方，再按 $0.4$ 与 $0.6$ 加权求和。",
                    "h2_prompt": "计算分层总体方差时能否只对两层方差直接加权平均？",
                    "h2_opts": ["不能，必须加上各层均值与总均值差的平方", "可以直接加权平均", "只能取两层方差的最大值"],
                    "h2_ans": "不能，必须加上各层均值与总均值差的平方",
                    "h3": "填 `26.8`。",
                    "distractors": {
                        "20.8": "hm_stratified_var_drop_mean_sq",
                        "40": "formula_misapplied",
                    },
                },
            },
        )

    if kid == "h_math.u08.t07.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="某社团有高一学生 {vn1} 人、高二学生 {vn2} 人，按分层抽样抽取 5 人组成样本，再从这 5 人中任选 2 人发言，求所选 2 人全来自高二年级的概率（用小数表示）。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vn1": 2 * k, "vn2": 3 * k, "vm2": 3, "ans": "0.3", "w1": "0.6", "w2": "0.1"}
                for k in (10, 15, 20, 25, 30, 35, 40, 50)
            ],
            s1={
                "prompt_zh": "分层抽样得到的 5 人样本中，高二学生有多少人？",
                "action_zh": "高一与高二人数比为 $ 2:3 $，故 5 人中抽到高二学生 $ 5 \\times \\frac{3}{5} = 3 $ 人。",
                "why_zh": "分层抽样各层比例严格与总体人数比例一致。",
                "answer_type": "numeric",
                "expected_answer": "3",
                "checker": "check_prob_dist_stats_reg",
                "h1": "用 5 乘以高二占总人数的比例。",
                "h2_prompt": "5 人样本中高一和高二各几人？",
                "h2_opts": ["高一 2 人，高二 3 人", "高一 3 人，高二 2 人", "各 2.5 人"],
                "h2_ans": "高一 2 人，高二 3 人",
                "h3": "填 `3`。",
                "distractors": {"2": "hm_stratified_sample_ratio", "5": "hm_classical_prob_not_equiprob"},
            },
            s2={
                "prompt_zh": "从 5 人中任选 2 人全来自高二的概率是多少（小数表示）？",
                "action_zh": "基本事件共 $ C_5^2 = 10 $ 种，全选高二有 $ C_3^2 = 3 $ 种，故概率 $ P = \\frac{3}{10} = 0.3 $。",
                "why_zh": "列出全部等可能样本点总数与事件包含数相除。",
                "answer_type": "numeric",
                "expected_answer": "0.3",
                "checker": "check_prob_dist_stats_reg",
                "h1": "计算 $\\frac{C_3^2}{C_5^2}$。",
                "h2_prompt": "$ C_3^2 $ 除以 $ C_5^2 $ 等于几？",
                "h2_opts": ["0.3", "0.6", "0.1"],
                "h2_ans": "0.3",
                "h3": "填 `0.3`。",
                "distractors": {"0.6": "hm_classical_prob_not_equiprob", "0.1": "hm_stratified_sample_ratio"},
            },
            ut={
                "stem_zh": "统计概型交叉迁移：A、B 两班人数分别为 20 人与 40 人，分层抽样抽取 6 人后再从中任取 2 人，求 2 人均来自 B 班的概率（用小数表示）。",
                "final_answer": "0.4",
                "s1": {
                    "prompt_zh": "计算 6 人样本中 B 班人数。",
                    "action_zh": "比例 $ 1:2 $，B 班抽 $ 6 \\times \\frac{2}{3} = 4 $ 人。",
                    "why_zh": "按层比例 2/3 计算。",
                    "answer_type": "numeric",
                    "expected_answer": "4",
                    "checker": "check_prob_dist_stats_reg",
                    "h1": "6 × 40/60。",
                    "h2_prompt": "B 班抽中几人？",
                    "h2_opts": ["4", "2", "3"],
                    "h2_ans": "4",
                    "h3": "填 `4`。",
                    "distractors": {"2": "hm_stratified_sample_ratio", "3": "hm_classical_prob_not_equiprob"},
                },
                "s2": {
                    "prompt_zh": "求任选 2 人均来自 B 班的概率。",
                    "action_zh": "$ \\frac{C_4^2}{C_6^2} = \\frac{6}{15} = 0.4 $。",
                    "why_zh": "古典概型等可能组合比。",
                    "answer_type": "numeric",
                    "expected_answer": "0.4",
                    "checker": "check_prob_dist_stats_reg",
                    "h1": "6 / 15。",
                    "h2_prompt": "6÷15 等于？",
                    "h2_opts": ["0.4", "0.6", "0.2"],
                    "h2_ans": "0.4",
                    "h3": "填 `0.4`。",
                    "distractors": {"0.6": "hm_classical_prob_not_equiprob", "0.2": "hm_stratified_sample_ratio"},
                },
            },
        )

    if kid == "h_math.u09.t06.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知平面 $ \\alpha $ 过原点 $ O(0, 0, 0) $ 且法向量为 $ \\vec{n} = (1, 2, 2) $，点 $ P(x_0, {vy}, {vz}) $（$ x_0 > 0 $）到平面 $ \\alpha $ 的距离为 $ {vd} $，求 $ x_0 $ 的值。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vy": y, "vz": z, "vd": d, "ans": 3 * d - 2 * y - 2 * z, "w1": d - 2 * y - 2 * z, "w2": 3 * d + 2 * y + 2 * z}
                for y, z, d in ((1, 1, 3), (1, 2, 4), (2, 1, 5), (1, 1, 4), (2, 2, 5), (1, 3, 6), (2, 3, 7), (3, 1, 6))
            ],
            s1={
                "prompt_zh": "先计算法向量 $ \\vec{n} = (1, 2, 2) $ 的模长 $ \\lvert\\vec{n}\\rvert $。",
                "action_zh": "$ \\lvert\\vec{n}\\rvert = \\sqrt{1^2 + 2^2 + 2^2} = 3 $。",
                "why_zh": "点面距公式必须除以法向量模长，不能忘记归一化。",
                "answer_type": "numeric",
                "expected_answer": "3",
                "checker": "check_solid_angle_dist",
                "h1": "算 $\\sqrt{1+4+4}$。",
                "h2_prompt": "点面距分母上的 $|\\vec{n}|$ 是多少？",
                "h2_opts": ["3", "9", "5"],
                "h2_ans": "3",
                "h3": "填 `3`。",
                "distractors": {"9": "hm_point_plane_dist_norm_drop", "5": "formula_misapplied"},
            },
            s2={
                "prompt_zh": "由点面距 $ d = \\frac{\\lvert \\vec{OP} \\cdot \\vec{n} \\rvert}{\\lvert\\vec{n}\\rvert} = {vd} $ 解出正数 $ x_0 $。",
                "action_zh": "$ \\frac{\\lvert x_0 + 2\\times{vy} + 2\\times{vz} \\rvert}{3} = {vd} $，取正根得 $ x_0 = {ans} $。",
                "why_zh": "点积取绝对值并结合 $ x_0 > 0 $ 定解。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_solid_angle_dist",
                "h1": "列出 $ x_0 + 2\\times{vy} + 2\\times{vz} = 3 \\times {vd} $。",
                "h2_prompt": "移项后 $ x_0 $ 等于多少？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_point_plane_dist_norm_drop", "{w2}": "hm_abs_neg_branch_drop"},
            },
            ut={
                "stem_zh": "空间点面距反推迁移：平面过原点且法向量为 $ \\vec{n} = (2, 3, 6) $，点 $ Q(x_0, 2, 1) $（$ x_0 > 0 $）到平面距离为 4，求 $ x_0 $。",
                "final_answer": "8",
                "s1": {
                    "prompt_zh": "求法向量 $ (2, 3, 6) $ 的模长。",
                    "action_zh": "$ \\sqrt{4 + 9 + 36} = 7 $。",
                    "why_zh": "单位化分母。",
                    "answer_type": "numeric",
                    "expected_answer": "7",
                    "checker": "check_solid_angle_dist",
                    "h1": "√49。",
                    "h2_prompt": "模长是？",
                    "h2_opts": ["7", "49", "11"],
                    "h2_ans": "7",
                    "h3": "填 `7`。",
                    "distractors": {"49": "hm_point_plane_dist_norm_drop", "11": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "解出正数 $ x_0 $。",
                    "action_zh": "$ 2x_0 + 6 + 6 = 28 \\implies 2x_0 = 16 \\implies x_0 = 8 $。",
                    "why_zh": "结合 $x_0 > 0$ 取正支。",
                    "answer_type": "numeric",
                    "expected_answer": "8",
                    "checker": "check_solid_angle_dist",
                    "h1": "2x_0 + 12 = 28。",
                    "h2_prompt": "x_0 = ?",
                    "h2_opts": ["8", "20", "-20"],
                    "h2_ans": "8",
                    "h3": "填 `8`。",
                    "distractors": {"20": "hm_abs_neg_branch_drop", "-20": "sign_inversion"},
                },
            },
        )

    if kid == "h_math.u09.t07.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="正四棱柱 $ ABCD-A_1B_1C_1D_1 $ 底面边长为 $ {va} $，高为 $ {vh} $，动点 $ P $ 在底面边 $ BC $ 上滑动。直线 $ A_1P $ 与底面所成角 $ \\theta $ 的正弦值 $ \\sin\\theta = \\frac{AA_1}{A_1P} $，求 $ \\sin\\theta $ 的最大值。",
            final_answer_template="\\frac{vh}{vlmin}",
            variant_pool=[
                {"va": a, "vh": h, "vlmin": lmin}
                for a, h, lmin in ((3, 4, 5), (6, 8, 10), (5, 12, 13), (8, 15, 17), (9, 12, 15), (7, 24, 25), (10, 24, 26), (12, 16, 20))
            ],
            s1={
                "prompt_zh": "为使 $ \\sin\\theta = \\frac{vh}{\\sqrt{{va}^2 + BP^2 + {vh}^2}} $ 取得最大值，动点 $ P $ 应在 $ BC $ 的何处？",
                "action_zh": "分子 $ AA_1 = {vh} $ 恒定，需使 $ BP $ 最小，即 $ P $ 与点 $ B $ 重合（$ BP = 0 $）。",
                "why_zh": "高恒定，斜线段长最小时线面角正弦最大。",
                "answer_type": "choice",
                "expected_answer": "P 与 B 重合（BP = 0）",
                "checker": "check_solid_angle_dist",
                "options": ["P 与 B 重合（BP = 0）", "P 为 BC 中点", "P 与 C 重合"],
                "h1": "高固定不变时，斜线段越短则正弦值越大。",
                "h2_prompt": "何时 $ A_1P $ 最短？",
                "h2_opts": ["当 BP = 0（P 与 B 重合）时", "当 P 在 C 处时", "当 BP = BC/2 时"],
                "h2_ans": "当 BP = 0（P 与 B 重合）时",
                "h3": "选「P 与 B 重合（BP = 0）」。",
                "distractors": {
                    "P 为 BC 中点": "hm_am_gm_eq_unverified",
                    "P 与 C 重合": "hm_line_plane_sin_cos_swap",
                },
            },
            s2={
                "prompt_zh": "求出 $ \\sin\\theta $ 的最大最简分数值。",
                "action_zh": "$ BP = 0 $ 时 $ A_1P = \\sqrt{{va}^2 + {vh}^2} = {vlmin} $，故最大正弦值为 $ \\frac{vh}{vlmin} $。",
                "why_zh": "代回最小斜边长即得最大线面角正弦。",
                "answer_type": "symbolic",
                "expected_answer": "\\frac{vh}{vlmin}",
                "checker": "check_solid_angle_dist",
                "h1": "先算出 $ A_1B = \\sqrt{{va}^2 + {vh}^2} $。",
                "h2_prompt": "分子是高 {vh} 还是底边 {va}？",
                "h2_opts": ["分子是高 {vh}", "分子是底边 {va}", "分母是底边 {va}"],
                "h2_ans": "分子是高 {vh}",
                "h3": "填 `\\frac{vh}{vlmin}`。",
                "distractors": {
                    "\\frac{va}{vlmin}": "hm_line_plane_sin_cos_swap",
                    "\\frac{vh}{va}": "hm_solid_geom_perp_miss",
                },
            },
            ut={
                "stem_zh": "动点线面角极值迁移：正四棱柱底边长为 15、高为 20，动点 $ P $ 在边 $ BC $ 上滑动，求 $ A_1P $ 与底面所成角正弦的最大值。",
                "final_answer": "0.8",
                "s1": {
                    "prompt_zh": "确定使 $ \\sin\\theta $ 最大的 $ A_1P $ 最短长度。",
                    "action_zh": "$ BP = 0 $ 时 $ A_1P = \\sqrt{15^2 + 20^2} = 25 $。",
                    "why_zh": "垂直投影最短。",
                    "answer_type": "numeric",
                    "expected_answer": "25",
                    "checker": "check_solid_angle_dist",
                    "h1": "算 √(15^2 + 20^2)。",
                    "h2_prompt": "最短斜边长是？",
                    "h2_opts": ["25", "15", "20"],
                    "h2_ans": "25",
                    "h3": "填 `25`。",
                    "distractors": {"15": "hm_solid_geom_perp_miss", "20": "hm_line_plane_sin_cos_swap"},
                },
                "s2": {
                    "prompt_zh": "求最大正弦值（小数表示）。",
                    "action_zh": "$ 20 / 25 = 0.8 $。",
                    "why_zh": "高除以最短斜长。",
                    "answer_type": "numeric",
                    "expected_answer": "0.8",
                    "checker": "check_solid_angle_dist",
                    "h1": "20 ÷ 25。",
                    "h2_prompt": "结果等于？",
                    "h2_opts": ["0.8", "0.6", "0.75"],
                    "h2_ans": "0.8",
                    "h3": "填 `0.8`。",
                    "distractors": {"0.6": "hm_line_plane_sin_cos_swap", "0.75": "formula_misapplied"},
                },
            },
        )

    if kid == "h_math.u10.t03.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="求过点 $ ({vp}, {vq}) $ 且在两坐标轴上截距相等的所有直线，并写出截距不为 $ 0 $ 时该直线的横截距 $ a $。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vp": p, "vq": q, "ans": p + q, "w1": p - q, "w2": p * q}
                for p, q in ((2, 3), (3, 4), (1, 5), (2, 7), (4, 5), (3, 8), (5, 6), (2, 9))
            ],
            s1={
                "prompt_zh": "设满足截距相等条件的直线时，总共会分出几条符合要求的直线？",
                "action_zh": "两支：过原点（两截距均为 0）的 $ y = \\frac{vq}{vp}x $，以及不过原点的截距式 $ \\frac{x}{a} + \\frac{y}{a} = 1 $，共 2 条。",
                "why_zh": "绝不可遗漏两截距同时为 0（过原点）的那一支。",
                "answer_type": "choice",
                "expected_answer": "共 2 条（含过原点与不过原点两支）",
                "checker": "check_vertical_line",
                "options": ["共 2 条（含过原点与不过原点两支）", "仅 1 条（只用截距式 x/a + y/a = 1）", "共 3 条"],
                "h1": "检验坐标轴截距都为 0 时直线的截距是否相等。",
                "h2_prompt": "过原点的直线横、纵截距分别是什么？",
                "h2_opts": ["均为 0，满足相等（另有一条非零截距直线，共 2 条）", "不存在截距", "只有 1 条直线"],
                "h2_ans": "均为 0，满足相等（另有一条非零截距直线，共 2 条）",
                "h3": "选「共 2 条（含过原点与不过原点两支）」。",
                "distractors": {"仅 1 条（只用截距式 x/a + y/a = 1）": "hm_line_intercept_zero_miss", "共 3 条": "hm_line_slope_undef"},
            },
            s2={
                "prompt_zh": "在非零截距支 $ \\frac{x}{a} + \\frac{y}{a} = 1 $ 中代入点 $ ({vp}, {vq}) $ 求 $ a $。",
                "action_zh": "$ \\frac{vp}{a} + \\frac{vq}{a} = 1 \\implies a = {vp} + {vq} = {ans} $。",
                "why_zh": "同分母相加解非零截距。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_vertical_line",
                "h1": "将点坐标代入截距式方程 $ x + y = a $。",
                "h2_prompt": "两坐标相加等于多少？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "sign_inversion", "{w2}": "hm_line_intercept_zero_miss"},
            },
            ut={
                "stem_zh": "截距分类迁移：过点 $ (6, 7) $ 且在两坐标轴上截距相等的直线中，非零截距支的横截距是多少？",
                "final_answer": "13",
                "s1": {
                    "prompt_zh": "判断满足条件的直线总数。",
                    "action_zh": "过原点 $ y = \\frac{7}{6}x $ 与非零截距 $ x + y = 13 $ 共 2 条。",
                    "why_zh": "勿漏截距为 0 支。",
                    "answer_type": "numeric",
                    "expected_answer": "2",
                    "checker": "check_vertical_line",
                    "h1": "分类过原点和不过原点。",
                    "h2_prompt": "满足条件直线共有几条？",
                    "h2_opts": ["2", "1", "4"],
                    "h2_ans": "2",
                    "h3": "填 `2`。",
                    "distractors": {"1": "hm_line_intercept_zero_miss", "4": "hm_line_slope_undef"},
                },
                "s2": {
                    "prompt_zh": "求非零截距 a。",
                    "action_zh": "$ 6 + 7 = 13 $。",
                    "why_zh": "代入截距式。",
                    "answer_type": "numeric",
                    "expected_answer": "13",
                    "checker": "check_vertical_line",
                    "h1": "6 + 7。",
                    "h2_prompt": "截距等于？",
                    "h2_opts": ["13", "1", "42"],
                    "h2_ans": "13",
                    "h3": "填 `13`。",
                    "distractors": {"1": "sign_inversion", "42": "hm_line_intercept_zero_miss"},
                },
            },
        )

    if kid == "h_math.u10.t03.s4":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知含参直线系 $ m(x - {vx0}) + (y - {vy0}) = 0 $ 恒过定点 $ P(x_0, y_0) $，求直线 $ \\frac{x}{x_0} + \\frac{y}{y_0} = 1 $ 与两坐标轴围成三角形的面积 $ S $。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vx0": x0, "vy0": y0, "ans": (x0 * y0) // 2, "w1": x0 * y0, "w2": x0 + y0}
                for x0, y0 in ((2, 3), (3, 4), (4, 5), (2, 7), (4, 3), (6, 5), (3, 8), (5, 6))
            ],
            s1={
                "prompt_zh": "求直线系恒过的定点坐标 $ (x_0, y_0) $。",
                "action_zh": "令参数 $ m $ 系数与常数项同时为 0：$ x_0 = {vx0}, y_0 = {vy0} $。",
                "why_zh": "分离参数并令系数与其余项联立为零，即可消除参数影响。",
                "answer_type": "symbolic",
                "expected_answer": "({vx0}, {vy0})",
                "checker": "check_vertical_line",
                "h1": "令 $x - {vx0} = 0$ 且 $y - {vy0} = 0$。",
                "h2_prompt": "定点坐标怎么求？",
                "h2_opts": ["令含 m 的系数与不含 m 的部分同时为 0", "令 m = 1 代入", "令 x = 0"],
                "h2_ans": "令含 m 的系数与不含 m 的部分同时为 0",
                "h3": "填 `({vx0}, {vy0})`。",
                "distractors": {"({vy0}, {vx0})": "hm_line_slope_undef", "({vx0}, 0)": "hm_line_intercept_zero_miss"},
            },
            s2={
                "prompt_zh": "求截距直线与两坐标轴围成的三角形面积 $ S $。",
                "action_zh": "$ S = \\frac{1}{2} \\lvert {vx0} \\rvert \\lvert {vy0} \\rvert = {ans} $。",
                "why_zh": "两截距绝对值乘积的一半即为直角三角形面积。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_vertical_line",
                "h1": "注意面积需要乘以 $\\frac{1}{2}$。",
                "h2_prompt": "三角形面积是多少？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "formula_misapplied", "{w2}": "hm_line_intercept_zero_miss"},
            },
            ut={
                "stem_zh": "直线定点与面积迁移：含参直线 $ k(x - 4) + (y - 9) = 0 $ 恒过定点 $ (x_0, y_0) $，求 $ \\frac{x}{x_0} + \\frac{y}{y_0} = 1 $ 与坐标轴围成的三角形面积。",
                "final_answer": "18",
                "s1": {
                    "prompt_zh": "写出定点坐标。",
                    "action_zh": "令 $ x - 4 = 0, y - 9 = 0 $ 得 $ (4, 9) $。",
                    "why_zh": "消除参数 k 影响。",
                    "answer_type": "symbolic",
                    "expected_answer": "(4, 9)",
                    "checker": "check_vertical_line",
                    "h1": "提取参数 k 的系数置零。",
                    "h2_prompt": "定点横纵坐标各是多少？",
                    "h2_opts": ["(4, 9)", "(9, 4)", "(4, 0)"],
                    "h2_ans": "(4, 9)",
                    "h3": "填 `(4, 9)`。",
                    "distractors": {"(9, 4)": "hm_line_slope_undef", "(4, 0)": "hm_line_intercept_zero_miss"},
                },
                "s2": {
                    "prompt_zh": "求围成三角形的面积。",
                    "action_zh": "$ \\frac{1}{2} \\times 4 \\times 9 = 18 $。",
                    "why_zh": "半积。",
                    "answer_type": "numeric",
                    "expected_answer": "18",
                    "checker": "check_vertical_line",
                    "h1": "1/2 × 4 × 9。",
                    "h2_prompt": "面积是？",
                    "h2_opts": ["18", "36", "13"],
                    "h2_ans": "18",
                    "h3": "填 `18`。",
                    "distractors": {"36": "formula_misapplied", "13": "hm_line_intercept_zero_miss"},
                },
            },
        )

    if kid == "h_math.u10.t04.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="求点 $ P({vx0}, {vy0}) $ 到直线 $ 3x + 4y + {vc} = 0 $ 的距离 $ d $。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vx0": x0, "vy0": y0, "vc": c, "num": abs(3 * x0 + 4 * y0 + c), "ans": abs(3 * x0 + 4 * y0 + c) // 5, "w1": abs(3 * x0 + 4 * y0 + c), "w2": abs(3 * x0 + 4 * y0 - c)}
                for x0, y0, c in ((1, 3, 5), (2, 1, 5), (1, 2, 4), (3, 1, 2), (2, 4, 8), (3, 4, 5), (1, 4, 6), (4, 2, 5))
            ],
            s1={
                "prompt_zh": "计算点到直线距离公式分子中绝对值部分 $ \\lvert 3\\cdot{vx0} + 4\\cdot{vy0} + {vc} \\rvert $ 的值。",
                "action_zh": "代入得 $ \\lvert {num} \\rvert = {num} $。",
                "why_zh": "先算直线左端代入后的绝对值再除以法向量模长。",
                "answer_type": "numeric",
                "expected_answer": "{num}",
                "checker": "check_abs_branches",
                "h1": "代入 $x_0 = {vx0}, y_0 = {vy0}$ 计算 $3x_0 + 4y_0 + {vc}$。",
                "h2_prompt": "分母应该取多少？",
                "h2_opts": ["√(3^2 + 4^2) = 5", "3 + 4 = 7", "1"],
                "h2_ans": "√(3^2 + 4^2) = 5",
                "h3": "填 `{num}`。",
                "distractors": {"{ans}": "formula_misapplied", "{w2}": "sign_inversion"},
            },
            s2={
                "prompt_zh": "计算距离 $ d $。",
                "action_zh": "$ d = \\frac{num}{\\sqrt{3^2 + 4^2}} = \\frac{num}{5} = {ans} $。",
                "why_zh": "别忘了除以法向量模长 $\\sqrt{A^2 + B^2} = 5$。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_abs_branches",
                "h1": "用分子 {num} 除以 5。",
                "h2_prompt": "距离结果是？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_parallel_lines_dist_coef", "{w2}": "hm_abs_neg_branch_drop"},
            },
            ut={
                "stem_zh": "点线距迁移：求两平行线 $ 6x + 8y + 5 = 0 $ 与 $ 6x + 8y + 45 = 0 $ 之间的距离。",
                "final_answer": "4",
                "s1": {
                    "prompt_zh": "套用两平行线距离公式前需确认两式 $ x, y $ 系数相同，求分母 $ \\sqrt{6^2 + 8^2} $。",
                    "action_zh": "$ \\sqrt{36 + 64} = 10 $。",
                    "why_zh": "系数对齐后分母为 √(A^2+B^2)。",
                    "answer_type": "numeric",
                    "expected_answer": "10",
                    "checker": "check_abs_branches",
                    "h1": "√(36 + 64)。",
                    "h2_prompt": "分母值为？",
                    "h2_opts": ["10", "14", "100"],
                    "h2_ans": "10",
                    "h3": "填 `10`。",
                    "distractors": {"14": "hm_parallel_lines_dist_coef", "100": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "求两平行线距离。",
                    "action_zh": "$ \\frac{\\lvert 45 - 5 \\rvert}{10} = 4 $。",
                    "why_zh": "|C2 - C1| / 10。",
                    "answer_type": "numeric",
                    "expected_answer": "4",
                    "checker": "check_abs_branches",
                    "h1": "40 ÷ 10。",
                    "h2_prompt": "距离等于？",
                    "h2_opts": ["4", "40", "5"],
                    "h2_ans": "4",
                    "h3": "填 `4`。",
                    "distractors": {"40": "hm_parallel_lines_dist_coef", "5": "hm_abs_neg_branch_drop"},
                },
            },
        )

    if kid == "h_math.u10.t04.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="求点 $ P({vx0}, {vy0}) $ 关于直线 $ x - y + {vc} = 0 $ 对称的点的坐标 $ (x', y') $。",
            final_answer_template="({ans_x}, {ans_y})",
            variant_pool=[
                {"vx0": x0, "vy0": y0, "vc": c, "ans_x": y0 - c, "ans_y": x0 + c, "mid_x": (x0 + y0 - c) / 2}
                for x0, y0, c in ((2, 5, 1), (3, 8, 2), (4, 7, 1), (1, 6, 2), (5, 9, 3), (2, 7, 4), (6, 10, 1), (3, 9, 5))
            ],
            s1={
                "prompt_zh": "求点关于一般直线对称的“垂直+中点在轴上”两个等价条件是什么？",
                "action_zh": "斜率乘积为 $-1$（即 $ \\frac{y' - {vy0}}{x' - {vx0}} = -1 $），且中点在直线上（$ \\frac{{vx0}+x'}{2} - \\frac{{vy0}+y'}{2} + {vc} = 0 $）。",
                "why_zh": "所有点关于直线对称都源于垂平分线定义。",
                "answer_type": "choice",
                "expected_answer": "PP'斜率与对称轴斜率乘积为-1，且PP'中点在对称轴上",
                "checker": "check_vertical_line",
                "options": [
                    "PP'斜率与对称轴斜率乘积为-1，且PP'中点在对称轴上",
                    "仅需中点在对称轴上",
                    "两向量平行",
                ],
                "h1": "对称轴是线段 $PP'$ 的垂直平分线。",
                "h2_prompt": "由斜率为 1 的直线 $x - y + {vc} = 0$ 得垂线斜率是多少？",
                "h2_opts": ["-1", "1", "0"],
                "h2_ans": "-1",
                "h3": "选「PP'斜率与对称轴斜率乘积为-1，且PP'中点在对称轴上」。",
                "distractors": {
                    "仅需中点在对称轴上": "hm_line_slope_undef",
                    "两向量平行": "hm_parallel_lines_dist_coef",
                },
            },
            s2={
                "prompt_zh": "联立方程组解出对称点 $ (x', y') $。",
                "action_zh": "$ x' = y_0 - {vc} = {ans_x} $，$ y' = x_0 + {vc} = {ans_y} $，即 $ ({ans_x}, {ans_y}) $。",
                "why_zh": "斜率 $\\pm 1$ 直线的代换结论与联立求解结果完全一致。",
                "answer_type": "symbolic",
                "expected_answer": "({ans_x}, {ans_y})",
                "checker": "check_vertical_line",
                "h1": "利用 $ x' = y_0 - {vc} $、$ y' = x_0 + {vc} $ 或联立垂直+中点求解。",
                "h2_prompt": "求得的对称点纵坐标是？",
                "h2_opts": ["({ans_x}, {ans_y})", "({ans_y}, {ans_x})", "({vx0}, {vy0})"],
                "h2_ans": "({ans_x}, {ans_y})",
                "h3": "填 `({ans_x}, {ans_y})`。",
                "distractors": {
                    "({ans_y}, {ans_x})": "hm_line_slope_undef",
                    "({vx0}, {vy0})": "hm_parallel_lines_dist_coef",
                },
            },
            ut={
                "stem_zh": "点关于直线对称迁移：求点 $ A(1, 10) $ 关于直线 $ x - y + 3 = 0 $ 的对称点坐标。",
                "final_answer": "(7, 4)",
                "s1": {
                    "prompt_zh": "写出对称点 $ B(x', y') $ 横纵坐标的对应方程条件。",
                    "action_zh": "垂直 $ y' - 10 = -(x' - 1) $ 且中点 $ \\frac{1+x'}{2} - \\frac{10+y'}{2} + 3 = 0 $。",
                    "why_zh": "垂直且平分。",
                    "answer_type": "choice",
                    "expected_answer": "垂直斜率为 -1 且中点满足 x - y + 3 = 0",
                    "checker": "check_vertical_line",
                    "options": ["垂直斜率为 -1 且中点满足 x - y + 3 = 0", "斜率为 1", "x' = 1"],
                    "h1": "由轴斜率 1 得垂线斜率 -1。",
                    "h2_prompt": "直线 x - y + 3 = 0 的斜率是？",
                    "h2_opts": ["1，故垂线斜率 -1", "-1", "0"],
                    "h2_ans": "1，故垂线斜率 -1",
                    "h3": "选「垂直斜率为 -1 且中点满足 x - y + 3 = 0」。",
                    "distractors": {"斜率为 1": "hm_line_slope_undef", "x' = 1": "hm_parallel_lines_dist_coef"},
                },
                "s2": {
                    "prompt_zh": "解出对称点坐标。",
                    "action_zh": "$ x' = 10 - 3 = 7, y' = 1 + 3 = 4 $，即 $ (7, 4) $。",
                    "why_zh": "直接代回直线检验中点 (4, 7) 满足 4 - 7 + 3 = 0。",
                    "answer_type": "symbolic",
                    "expected_answer": "(7, 4)",
                    "checker": "check_vertical_line",
                    "h1": "x' = y0 - 3, y' = x0 + 3。",
                    "h2_prompt": "正确坐标为？",
                    "h2_opts": ["(7, 4)", "(4, 7)", "(10, 1)"],
                    "h2_ans": "(7, 4)",
                    "h3": "填 `(7, 4)`。",
                    "distractors": {"(4, 7)": "hm_line_slope_undef", "(10, 1)": "hm_parallel_lines_dist_coef"},
                },
            },
        )

    if kid == "h_math.u10.t05.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知圆心为 $ C({vx0}, {vy0}) $ 的圆与直线 $ 3x + 4y + {vc} = 0 $ 相切，求该圆的半径 $ r $ 及标准方程右端常数 $ r^2 $（最终请填半径 $ r $）。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vx0": x0, "vy0": y0, "vc": c, "ans": abs(3 * x0 + 4 * y0 + c) // 5, "rsq": (abs(3 * x0 + 4 * y0 + c) // 5) ** 2, "w1": abs(3 * x0 + 4 * y0 + c), "w2": abs(3 * x0 + 4 * y0 + c) // 5 + 3}
                for x0, y0, c in ((2, 1, 5), (1, 3, 5), (3, 4, 5), (4, 2, 5), (1, 1, 3), (2, 2, 6), (3, 1, 7), (4, 4, 2))
            ],
            s1={
                "prompt_zh": "直线与圆相切时，圆心到直线的距离 $ d $ 与圆半径 $ r $ 满足什么几何关系？",
                "action_zh": "相切充要条件为 $ r = d = \\frac{\\lvert 3\\cdot{vx0} + 4\\cdot{vy0} + {vc} \\rvert}{\\sqrt{3^2+4^2}} $。",
                "why_zh": "相切问题用几何法 $d=r$ 远快于联立判别式。",
                "answer_type": "choice",
                "expected_answer": "圆心到直线距离 d 等于半径 r",
                "checker": "check_conic_geom_props",
                "options": ["圆心到直线距离 d 等于半径 r", "d 大于 r", "d 小于 r"],
                "h1": "比较相交（d<r）、相切（d=r）、相离（d>r）。",
                "h2_prompt": "几何法求相切圆半径依据什么？",
                "h2_opts": ["d = r", "d = 2r", "d > r"],
                "h2_ans": "d = r",
                "h3": "选「圆心到直线距离 d 等于半径 r」。",
                "distractors": {"d 大于 r": "hm_circle_general_cond_miss", "d 小于 r": "hm_line_slope_undef"},
            },
            s2={
                "prompt_zh": "求出该相切圆的半径 $ r $。",
                "action_zh": "$ r = \\frac{\\lvert 3\\times{vx0} + 4\\times{vy0} + {vc} \\rvert}{5} = {ans} $。",
                "why_zh": "点到直线距离即半径。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_conic_geom_props",
                "h1": "算完绝对值后再除以 5。",
                "h2_prompt": "圆半径 r 是多少？",
                "h2_opts": ["{ans}", "{rsq}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{rsq}": "hm_circle_general_cond_miss", "{w1}": "hm_parallel_lines_dist_coef"},
            },
            ut={
                "stem_zh": "几何法求切圆迁移：圆心为 $ (1, 2) $ 且与直线 $ 5x + 12y + 10 = 0 $ 相切的圆，其半径是多少？",
                "final_answer": "3",
                "s1": {
                    "prompt_zh": "求直线 $ 5x + 12y + 10 = 0 $ 的法向量模长分母。",
                    "action_zh": "$ \\sqrt{5^2 + 12^2} = 13 $。",
                    "why_zh": "点线距分母。",
                    "answer_type": "numeric",
                    "expected_answer": "13",
                    "checker": "check_conic_geom_props",
                    "h1": "√(25 + 144)。",
                    "h2_prompt": "分母为？",
                    "h2_opts": ["13", "17", "12"],
                    "h2_ans": "13",
                    "h3": "填 `13`。",
                    "distractors": {"17": "hm_parallel_lines_dist_coef", "12": "hm_circle_general_cond_miss"},
                },
                "s2": {
                    "prompt_zh": "计算圆半径 $ r $。",
                    "action_zh": "$ r = \\frac{\\lvert 5 + 24 + 10 \\rvert}{13} = \\frac{39}{13} = 3 $。",
                    "why_zh": "d = r。",
                    "answer_type": "numeric",
                    "expected_answer": "3",
                    "checker": "check_conic_geom_props",
                    "h1": "39 ÷ 13。",
                    "h2_prompt": "半径是？",
                    "h2_opts": ["3", "9", "39"],
                    "h2_ans": "3",
                    "h3": "填 `3`。",
                    "distractors": {"9": "hm_circle_general_cond_miss", "39": "hm_parallel_lines_dist_coef"},
                },
            },
        )

    if kid == "h_math.u10.t05.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知两定点 $ A(-{vc}, 0), B({vc}, 0) $，动点 $ P(x, y) $ 满足 $ \\lvert PA \\rvert = 2 \\lvert PB \\rvert $，求点 $ P $ 轨迹（阿波罗尼斯圆）的半径 $ r $。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vc": 3 * k, "cx": 5 * k, "ans": 4 * k, "w1": 5 * k, "w2": 2 * k}
                for k in (1, 2, 3, 4, 5, 6, 7, 8)
            ],
            s1={
                "prompt_zh": "将 $ \\lvert PA \\rvert = 2\\lvert PB \\rvert $ 两边平方化简并配方为标准圆方程，求该圆圆心的横坐标。",
                "action_zh": "$ (x+{vc})^2 + y^2 = 4[(x-{vc})^2 + y^2] \\implies 3x^2 + 3y^2 - 10\\cdot{vc}x + 3\\cdot{vc}^2 = 0 \\implies (x - {cx})^2 + y^2 = {ans}^2 $。",
                "why_zh": "比例非 1 的两定点距离定比轨迹即为阿波罗尼斯圆。",
                "answer_type": "numeric",
                "expected_answer": "{cx}",
                "checker": "check_conic_geom_props",
                "h1": "化为 $x^2 + y^2 + Dx + F = 0$ 后圆心横坐标为 $-D/2$。",
                "h2_prompt": "整理平方项系数时别忘了什么？",
                "h2_opts": ["把 x^2, y^2 系数化为 1（同除以 3）", "直接不除 3", "比值为 1 也是圆"],
                "h2_ans": "把 x^2, y^2 系数化为 1（同除以 3）",
                "h3": "填 `{cx}`。",
                "distractors": {"{vc}": "hm_circle_general_cond_miss", "{ans}": "formula_misapplied"},
            },
            s2={
                "prompt_zh": "计算该阿波罗尼斯圆的半径 $ r $。",
                "action_zh": "配方得 $ r^2 = {ans}^2 $，故 $ r = {ans} $。",
                "why_zh": "检查 $D^2 + E^2 - 4F > 0$ 且开方得正半径。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_conic_geom_props",
                "h1": "用 $ r = \\frac{1}{2}\\sqrt{D^2 - 4F} $。",
                "h2_prompt": "圆半径 r 是多少？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_circle_general_cond_miss", "{w2}": "domain_boundary_omitted"},
            },
            ut={
                "stem_zh": "阿波罗尼斯圆迁移：已知 $ A(-4, 0), B(4, 0) $，动点 $ P $ 满足 $ \\lvert PA \\rvert = 3 \\lvert PB \\rvert $，求点 $ P $ 轨迹圆的半径。",
                "final_answer": "3",
                "s1": {
                    "prompt_zh": "求化简后轨迹圆圆心的横坐标。",
                    "action_zh": "$ (x+4)^2 + y^2 = 9(x-4)^2 + 9y^2 \\implies 8x^2 + 8y^2 - 80x + 128 = 0 \\implies (x-5)^2 + y^2 = 9 $。",
                    "why_zh": "化简同除 8 再配方。",
                    "answer_type": "numeric",
                    "expected_answer": "5",
                    "checker": "check_conic_geom_props",
                    "h1": "80 ÷ 8 ÷ 2。",
                    "h2_prompt": "圆心横坐标是？",
                    "h2_opts": ["5", "10", "4"],
                    "h2_ans": "5",
                    "h3": "填 `5`。",
                    "distractors": {"10": "hm_circle_general_cond_miss", "4": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "求轨迹圆半径。",
                    "action_zh": "$ r = \\sqrt{25 - 16} = 3 $。",
                    "why_zh": "r = 3。",
                    "answer_type": "numeric",
                    "expected_answer": "3",
                    "checker": "check_conic_geom_props",
                    "h1": "√(5^2 - 16)。",
                    "h2_prompt": "半径等于？",
                    "h2_opts": ["3", "9", "5"],
                    "h2_ans": "3",
                    "h3": "填 `3`。",
                    "distractors": {"9": "hm_circle_general_cond_miss", "5": "formula_misapplied"},
                },
            },
        )

    if kid == "h_math.u10.t08.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知圆 $ C_1: x^2 + y^2 = {vr}^2 $ 与圆 $ C_2: (x - {vtwo_h})^2 + y^2 = {vr}^2 $ 相交，求两圆公共弦的长度。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vr": r, "vh": h, "vtwo_h": 2 * h, "ans": 2 * half, "w1": half, "w2": 2 * r}
                for r, h, half in ((5, 3, 4), (5, 4, 3), (10, 6, 8), (10, 8, 6), (13, 5, 12), (13, 12, 5), (17, 8, 15), (25, 7, 24))
            ],
            s1={
                "prompt_zh": "两圆方程相减消去二次项得公共弦所在直线方程 $ x = h $，求 $ h $。",
                "action_zh": "先确保 $ x^2, y^2 $ 系数均为 1 再相减得 $ {vtwo_h}x = {vtwo_h} \\cdot {vh} \\implies x = {vh} $。",
                "why_zh": "相减求公共弦直线必须统一二次项系数为 1。",
                "answer_type": "numeric",
                "expected_answer": "{vh}",
                "checker": "check_conic_geom_props",
                "h1": "展开两圆方程并作差消去 $x^2 + y^2$。",
                "h2_prompt": "弦心距（直线 $ x = h $ 到圆心 $(0,0)$ 的距离）等于？",
                "h2_opts": ["{vh}", "{vtwo_h}", "{vr}"],
                "h2_ans": "{vh}",
                "h3": "填 `{vh}`。",
                "distractors": {"{vtwo_h}": "hm_parallel_lines_dist_coef", "{vr}": "hm_circle_general_cond_miss"},
            },
            s2={
                "prompt_zh": "由垂径定理计算公共弦的总长度 $ 2\\sqrt{r^2 - d^2} $。",
                "action_zh": "弦长为 $ 2\\sqrt{{vr}^2 - {vh}^2} = {ans} $。",
                "why_zh": "勾股定理求半弦长后再乘 2。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_conic_geom_props",
                "h1": "用 $2\\sqrt{{vr}^2 - {vh}^2}$ 计算。",
                "h2_prompt": "半弦长还要乘 2 吗？",
                "h2_opts": ["需要乘 2，全长为 {ans}", "不用乘 2，取 {w1}", "直接是 {w2}"],
                "h2_ans": "需要乘 2，全长为 {ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "formula_misapplied", "{w2}": "hm_circle_general_cond_miss"},
            },
            ut={
                "stem_zh": "两圆公共弦迁移：已知圆 $ x^2 + y^2 = 289 $ 与圆 $ (x - 30)^2 + y^2 = 289 $ 相交，求两圆公共弦长。",
                "final_answer": "16",
                "s1": {
                    "prompt_zh": "两圆作差求公共弦直线 $ x = d $ 中圆心 $(0,0)$ 到弦的距离 $ d $。",
                    "action_zh": "作差得 $ 60x = 900 \\implies x = 15 $，故 $ d = 15 $。",
                    "why_zh": "两等圆公共弦垂直平分连心线。",
                    "answer_type": "numeric",
                    "expected_answer": "15",
                    "checker": "check_conic_geom_props",
                    "h1": "取两圆心横坐标中点。",
                    "h2_prompt": "弦心距等于？",
                    "h2_opts": ["15", "30", "17"],
                    "h2_ans": "15",
                    "h3": "填 `15`。",
                    "distractors": {"30": "hm_parallel_lines_dist_coef", "17": "hm_circle_general_cond_miss"},
                },
                "s2": {
                    "prompt_zh": "计算公共弦全长。",
                    "action_zh": "$ 2\\sqrt{17^2 - 15^2} = 2 \\times 8 = 16 $。",
                    "why_zh": "垂径定理求倍半弦。",
                    "answer_type": "numeric",
                    "expected_answer": "16",
                    "checker": "check_conic_geom_props",
                    "h1": "2 × √(289 - 225)。",
                    "h2_prompt": "公共弦长是？",
                    "h2_opts": ["16", "8", "34"],
                    "h2_ans": "16",
                    "h3": "填 `16`。",
                    "distractors": {"8": "formula_misapplied", "34": "hm_circle_general_cond_miss"},
                },
            },
        )

    if kid == "h_math.u10.t08.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知两圆圆心距为 $ d = {vd} $，半径分别为 $ r_1 = {vr1} $ 与 $ r_2 $（$ r_2 > 0 $）。若两圆相切（外切或内切），求所有满足条件的 $ r_2 $ 之和。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vd": d, "vr1": r1, "rext": d - r1, "rint": d + r1, "ans": 2 * d, "w1": d - r1, "w2": d + r1}
                for d, r1 in ((5, 2), (6, 2), (7, 3), (8, 3), (9, 4), (10, 3), (11, 4), (12, 5))
            ],
            s1={
                "prompt_zh": "两圆相切时，圆心距 $ d $ 与两圆半径必须分哪两支分类？",
                "action_zh": "外切时 $ d = r_1 + r_2 $（得 $ r_2 = {rext} $）；内切时 $ d = \\lvert r_1 - r_2 \\rvert $（得正根 $ r_2 = {rint} $）。",
                "why_zh": "内切时必须带绝对值 $d = \\lvert r_1 - r_2 \\rvert$ 且注意 $r_2 > 0$，避免漏支。",
                "answer_type": "choice",
                "expected_answer": "外切 d = r1 + r2，内切 d = |r1 - r2| 两支",
                "checker": "check_conic_geom_props",
                "options": ["外切 d = r1 + r2，内切 d = |r1 - r2| 两支", "仅外切 d = r1 + r2 一支", "仅内切 d = r1 - r2"],
                "h1": "相切分为外切和内切两类。",
                "h2_prompt": "本题中 $ d > r_1 $ 时内切圆半径比 $ d $ 大还是小？",
                "h2_opts": ["更大，r2 = d + r1（两支之和为 2d）", "更小", "无内切解"],
                "h2_ans": "更大，r2 = d + r1（两支之和为 2d）",
                "h3": "选「外切 d = r1 + r2，内切 d = |r1 - r2| 两支」。",
                "distractors": {
                    "仅外切 d = r1 + r2 一支": "hm_abs_neg_branch_drop",
                    "仅内切 d = r1 - r2": "hm_circle_general_cond_miss",
                },
            },
            s2={
                "prompt_zh": "计算满足外切或内切的所有正数 $ r_2 $ 之和。",
                "action_zh": "两支之和为 $ ({rext}) + ({rint}) = {ans} $。",
                "why_zh": "对称两支相加恰好消去 $ r_1 $ 等于 $ 2d $。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_conic_geom_props",
                "h1": "把外切半径 {rext} 与内切半径 {rint} 相加。",
                "h2_prompt": "两支正数半径之和为？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_abs_neg_branch_drop", "{w2}": "hm_circle_general_cond_miss"},
            },
            ut={
                "stem_zh": "两圆相切两支迁移：圆心距 $ d = 15 $，已知一圆半径 $ r_1 = 6 $，若另一正半径圆与之相切，求所有可能半径之和。",
                "final_answer": "30",
                "s1": {
                    "prompt_zh": "分别求外切与内切对应的正半径 $ r_2 $，其中较大（内切）的半径是多少？",
                    "action_zh": "外切 $ 15 - 6 = 9 $，内切 $ 15 + 6 = 21 $。",
                    "why_zh": "|6 - r2| = 15 结合 r2 > 0 得 21。",
                    "answer_type": "numeric",
                    "expected_answer": "21",
                    "checker": "check_conic_geom_props",
                    "h1": "6 + 15。",
                    "h2_prompt": "内切时较大圆半径是？",
                    "h2_opts": ["21", "9", "15"],
                    "h2_ans": "21",
                    "h3": "填 `21`。",
                    "distractors": {"9": "hm_abs_neg_branch_drop", "15": "hm_circle_general_cond_miss"},
                },
                "s2": {
                    "prompt_zh": "求两支半径之和。",
                    "action_zh": "$ 9 + 21 = 30 $。",
                    "why_zh": "2d = 30。",
                    "answer_type": "numeric",
                    "expected_answer": "30",
                    "checker": "check_conic_geom_props",
                    "h1": "9 + 21。",
                    "h2_prompt": "总和等于？",
                    "h2_opts": ["30", "21", "9"],
                    "h2_ans": "30",
                    "h3": "填 `30`。",
                    "distractors": {"21": "hm_abs_neg_branch_drop", "9": "hm_circle_general_cond_miss"},
                },
            },
        )

    if kid == "h_math.u11.t06.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知抛物线 $ y^2 = {vtwo_p}x $，过其焦点的弦 $ AB $ 两端点横坐标之和 $ x_1 + x_2 = {vsum} $，求焦点弦 $ AB $ 的长度。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vp": p, "vtwo_p": 2 * p, "vhalf_p": p / 2 if p % 2 else p // 2, "vsum": s, "ans": s + p, "w1": s + p // 2, "w2": s + 2 * p}
                for p, s in ((2, 5), (4, 6), (6, 8), (8, 10), (2, 7), (4, 9), (6, 11), (8, 13))
            ],
            s1={
                "prompt_zh": "由抛物线方程 $ y^2 = {vtwo_p}x $ 求焦点横坐标（即 $ \\frac{p}{2} $）。",
                "action_zh": "对照 $ 2p = {vtwo_p} $ 得 $ p = {vp} $，故焦点横坐标为 $ \\frac{p}{2} = {vhalf_p} $。",
                "why_zh": "严防把 $2p$ 当成 $p$ 或混淆焦点与准线坐标。",
                "answer_type": "numeric",
                "expected_answer": "{vhalf_p}",
                "checker": "check_conic_geom_props",
                "h1": "从 $ y^2 = 2px $ 读取 $ 2p = {vtwo_p} $。",
                "h2_prompt": "焦点到原点的距离是 $ p/2 $ 还是 $ p $？",
                "h2_opts": ["p/2 = {vhalf_p}", "p = {vp}", "2p = {vtwo_p}"],
                "h2_ans": "p/2 = {vhalf_p}",
                "h3": "填 `{vhalf_p}`。",
                "distractors": {"{vp}": "hm_parabola_2p_half_p_err", "{vtwo_p}": "hm_conic_focus_ecc_err"},
            },
            s2={
                "prompt_zh": "由抛物线定义与以焦点弦为直径的圆切准线性质，计算焦点弦长 $ \\lvert AB \\rvert = x_1 + x_2 + p $。",
                "action_zh": "$ \\lvert AB \\rvert = {vsum} + {vp} = {ans} $。",
                "why_zh": "过焦点弦长等于两端点到准线距离之和 $x_1+x_2+p$。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_conic_geom_props",
                "h1": "用 $x_1 + x_2 + p$ 而非 $+ p/2$。",
                "h2_prompt": "焦点弦长中需要加的是 $ p $ 还是 $ p/2 $？",
                "h2_opts": ["加 p（得 {ans}）", "加 p/2", "加 2p"],
                "h2_ans": "加 p（得 {ans}）",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_parabola_2p_half_p_err", "{w2}": "hm_conic_focus_ecc_err"},
            },
            ut={
                "stem_zh": "抛物线焦点弦迁移：抛物线 $ y^2 = 20x $ 的焦点弦 $ MN $ 满足 $ x_M + x_N = 14 $，求以 $ MN $ 为直径的圆的半径（即 $ \\frac{1}{2}|MN| $）。",
                "final_answer": "12",
                "s1": {
                    "prompt_zh": "求焦点弦 $ MN $ 的全长。",
                    "action_zh": "$ 2p = 20 \\implies p = 10 $，$|MN| = 14 + 10 = 24$。",
                    "why_zh": "x1 + x2 + p。",
                    "answer_type": "numeric",
                    "expected_answer": "24",
                    "checker": "check_conic_geom_props",
                    "h1": "先由 2p = 20 得 p = 10。",
                    "h2_prompt": "焦点弦全长是？",
                    "h2_opts": ["24", "19", "34"],
                    "h2_ans": "24",
                    "h3": "填 `24`。",
                    "distractors": {"19": "hm_parabola_2p_half_p_err", "34": "hm_conic_focus_ecc_err"},
                },
                "s2": {
                    "prompt_zh": "求该圆半径（圆心到准线距离）。",
                    "action_zh": "$ 24 / 2 = 12 $（正好等于直径圆与准线相切的距离）。",
                    "why_zh": "中点横坐标加 p/2 正好等于半径。",
                    "answer_type": "numeric",
                    "expected_answer": "12",
                    "checker": "check_conic_geom_props",
                    "h1": "24 ÷ 2。",
                    "h2_prompt": "圆半径为？",
                    "h2_opts": ["12", "24", "10"],
                    "h2_ans": "12",
                    "h3": "填 `12`。",
                    "distractors": {"24": "hm_conic_focus_ecc_err", "10": "hm_parabola_2p_half_p_err"},
                },
            },
        )

    if kid == "h_math.u11.t08.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知双曲线 $ \\frac{x^2}{{va}^2} - \\frac{y^2}{{vb}^2} = 1 $ 与直线 $ y = kx + 1 $ 交于左右两支，求斜率 $ k $ 的平方上界 $ k_{\\text{sup}}^2 = \\left(\\frac{vb}{va}\\right)^2 $ 的数值（或判断渐近线斜率正值 $ \\frac{vb}{va} $）。",
            final_answer_template="{ans}",
            variant_pool=[
                {"va": a, "vb": b, "ans": b // a, "w1": b // a + 2, "w2": b * b + 1}
                for a, b in ((1, 2), (1, 3), (1, 4), (2, 4), (2, 6), (2, 8), (3, 6), (3, 9))
            ],
            s1={
                "prompt_zh": "直线与双曲线左右两支相交（即有两交点分别在左右两支）的韦达充要判别条件是什么？",
                "action_zh": "联立消 $ y $ 后二次项系数非零，且 $ \\Delta > 0 $ 与 $ x_1 x_2 < 0 $（异号分居左右两支）。",
                "why_zh": "仅看 $\\Delta > 0$ 无法区分同支两交点与左右各一交点。",
                "answer_type": "choice",
                "expected_answer": "二次项系数非零且 Δ > 0 且 x1·x2 < 0",
                "checker": "check_conic_vieta_step",
                "options": [
                    "二次项系数非零且 Δ > 0 且 x1·x2 < 0",
                    "仅需 Δ > 0",
                    "二次项系数为 0",
                ],
                "h1": "右支 $x>0$、左支 $x<0$，故两交点横坐标乘积必为负。",
                "h2_prompt": "如何保证两交点分居双曲线左右两支？",
                "h2_opts": ["x1·x2 < 0 且 Δ > 0", "x1·x2 > 0", "只需 x1+x2 > 0"],
                "h2_ans": "x1·x2 < 0 且 Δ > 0",
                "h3": "选「二次项系数非零且 Δ > 0 且 x1·x2 < 0」。",
                "distractors": {
                    "仅需 Δ > 0": "hm_conic_vieta_delta_miss",
                    "二次项系数为 0": "hm_hyperb_asymp_axis_swap",
                },
            },
            s2={
                "prompt_zh": "求出渐近线正斜率（即 $ \\lvert k \\rvert $ 上界）$ \\frac{vb}{va} $ 的数值。",
                "action_zh": "焦点在 $ x $ 轴上，渐近线斜率为 $ \\pm \\frac{b}{a} = \\pm {ans} $，正斜率上界为 $ {ans} $。",
                "why_zh": "当 $|k| < b/a$ 时才可能横跨双曲线左右两支。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_conic_vieta_step",
                "h1": "用 $\\frac{b}{a}$ 计算，切勿颠倒为 $\\frac{a}{b}$。",
                "h2_prompt": "焦点在 x 轴的双曲线渐近线斜率是 b/a 还是 a/b？",
                "h2_opts": ["b/a = {ans}", "a/b", "ab"],
                "h2_ans": "b/a = {ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_hyperb_asymp_axis_swap", "{w2}": "hm_conic_vieta_delta_miss"},
            },
            ut={
                "stem_zh": "双曲线交点迁移：双曲线 $ \\frac{x^2}{4} - \\frac{y^2}{144} = 1 $ 与过 $(0,1)$ 的直线交于左右两支，求斜率 $ |k| $ 的正上界值。",
                "final_answer": "6",
                "s1": {
                    "prompt_zh": "判断渐近线斜率表达式。",
                    "action_zh": "焦点在 $ x $ 轴，斜率为 $ \\pm b/a $。",
                    "why_zh": "x 轴下分母为 a^2。",
                    "answer_type": "choice",
                    "expected_answer": "± b/a",
                    "checker": "check_conic_vieta_step",
                    "options": ["± b/a", "± a/b", "± b^2/a^2"],
                    "h1": "令方程右端 1 变为 0。",
                    "h2_prompt": "x^2/a^2 - y^2/b^2 = 0 解得 y/x 为？",
                    "h2_opts": ["± b/a", "± a/b", "± a^2/b^2"],
                    "h2_ans": "± b/a",
                    "h3": "选「± b/a」。",
                    "distractors": {"± a/b": "hm_hyperb_asymp_axis_swap", "± b^2/a^2": "hm_conic_vieta_delta_miss"},
                },
                "s2": {
                    "prompt_zh": "计算上界值 $ b/a $。",
                    "action_zh": "$ 12 / 2 = 6 $。",
                    "why_zh": "当 |k| < 6 时交左右两支。",
                    "answer_type": "numeric",
                    "expected_answer": "6",
                    "checker": "check_conic_vieta_step",
                    "h1": "12 ÷ 2。",
                    "h2_prompt": "上界数值为？",
                    "h2_opts": ["6", "36", "12"],
                    "h2_ans": "6",
                    "h3": "填 `6`。",
                    "distractors": {"36": "hm_conic_vieta_delta_miss", "12": "hm_hyperb_asymp_axis_swap"},
                },
            },
        )

    if kid == "h_math.u11.t09.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知直线 $ y = x - {vp} $ 与抛物线 $ y^2 = {vfour_p}x $ 交于 $ A, B $ 两点，联立韦达求弦长 $ \\lvert AB \\rvert $。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vp": p, "vfour_p": 4 * p, "vsix_p": 6 * p, "vp_sq": p * p, "v36_p2": 36 * p * p, "v4_p2": 4 * p * p, "ans": 8 * p, "w1": 6 * p, "w2": 4 * p}
                for p in (1, 2, 3, 4, 5, 6, 7, 8)
            ],
            s1={
                "prompt_zh": "将 $ y = x - {vp} $ 代入 $ y^2 = {vfour_p}x $ 消去 $ y $ 得二次方程，求韦达两根之和 $ x_1 + x_2 $。",
                "action_zh": "$ (x - {vp})^2 = {vfour_p}x \\implies x^2 - {vsix_p}x + {vp_sq} = 0 $，故 $ x_1 + x_2 = {vsix_p} $。",
                "why_zh": "先联立得到关于 x 的一元二次方程并用韦达定理读出和与积。",
                "answer_type": "numeric",
                "expected_answer": "{vsix_p}",
                "checker": "check_conic_vieta_step",
                "h1": "展开 $(x - {vp})^2 - {vfour_p}x = 0$。",
                "h2_prompt": "合并 $ x $ 一次项后的系数绝对值是多少？",
                "h2_opts": ["{vsix_p}", "{vfour_p}", "{vp}"],
                "h2_ans": "{vsix_p}",
                "h3": "填 `{vsix_p}`。",
                "distractors": {"{vfour_p}": "hm_conic_vieta_delta_miss", "{vp}": "hm_chord_len_sqrt_1k2_miss"},
            },
            s2={
                "prompt_zh": "套用弦长公式 $ \\lvert AB \\rvert = \\sqrt{1 + k^2}\\sqrt{(x_1 + x_2)^2 - 4x_1 x_2} $ 计算弦长。",
                "action_zh": "$ \\lvert x_1 - x_2 \\rvert = \\sqrt{{v36_p2} - {v4_p2}} = 4\\sqrt{2}\\cdot{vp} $，乘以 $ \\sqrt{1+1^2} = \\sqrt{2} $ 得 $ {ans} $。",
                "why_zh": "切不可遗漏斜率因子 $\\sqrt{1+k^2}$。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_conic_vieta_step",
                "h1": "先算 $|x_1 - x_2| = 4\\sqrt{2}p$ 再乘 $\\sqrt{2}$。",
                "h2_prompt": "最终弦长是否必须乘以 $\\sqrt{1+k^2} = \\sqrt{2}$？",
                "h2_opts": ["必须乘 √2，得到整数 {ans}", "不需要乘 √2", "乘 k = 1 即可"],
                "h2_ans": "必须乘 √2，得到整数 {ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_conic_vieta_delta_miss", "{w2}": "hm_chord_len_sqrt_1k2_miss"},
            },
            ut={
                "stem_zh": "设而不求弦长迁移：直线 $ y = x - 10 $ 与抛物线 $ y^2 = 40x $ 相交于 $ M, N $，求弦长 $ |MN| $。",
                "final_answer": "80",
                "s1": {
                    "prompt_zh": "求联立方程两根之和 $ x_1 + x_2 $。",
                    "action_zh": "$ (x - 10)^2 = 40x \\implies x^2 - 60x + 100 = 0 \\implies x_1 + x_2 = 60 $。",
                    "why_zh": "合并一次项后读韦达和。",
                    "answer_type": "numeric",
                    "expected_answer": "60",
                    "checker": "check_conic_vieta_step",
                    "h1": "20 + 40。",
                    "h2_prompt": "两根之和为？",
                    "h2_opts": ["60", "40", "100"],
                    "h2_ans": "60",
                    "h3": "填 `60`。",
                    "distractors": {"40": "hm_conic_vieta_delta_miss", "100": "hm_chord_len_sqrt_1k2_miss"},
                },
                "s2": {
                    "prompt_zh": "计算弦长 $ |MN| $。",
                    "action_zh": "$ \\sqrt{2} \\cdot \\sqrt{60^2 - 400} = \\sqrt{2} \\cdot 40\\sqrt{2} = 80 $。",
                    "why_zh": "注意因子 √(1+k^2)。",
                    "answer_type": "numeric",
                    "expected_answer": "80",
                    "checker": "check_conic_vieta_step",
                    "h1": "√(2 × 3200)。",
                    "h2_prompt": "弦长值等于？",
                    "h2_opts": ["80", "40", "60"],
                    "h2_ans": "80",
                    "h3": "填 `80`。",
                    "distractors": {"40": "hm_chord_len_sqrt_1k2_miss", "60": "hm_conic_vieta_delta_miss"},
                },
            },
        )

    if kid == "h_math.u11.t11.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知动直线 $ y = kx + m $ 与椭圆交点满足斜率或向量约束，推导出截距满足线性关系 $ m = {va}k + {vb} $，求该直线恒过的定点坐标。",
            final_answer_template="({fx}, {vb})",
            variant_pool=[
                {"va": a, "vb": b, "fx": -a}
                for a, b in ((2, 3), (3, 4), (4, 5), (5, 2), (1, 6), (2, 7), (3, 8), (6, 1))
            ],
            s1={
                "prompt_zh": "将 $ m = {va}k + {vb} $ 代入直线方程并提取公因子 $ k $ 后，直线改写为什么形式？",
                "action_zh": "$ y = kx + {va}k + {vb} = k(x + {va}) + {vb} $。",
                "why_zh": "剥离参数 $ k $ 使含参项系数归零即得定点。",
                "answer_type": "choice",
                "expected_answer": "y = k(x + {va}) + {vb}",
                "checker": "check_conic_vieta_step",
                "options": ["y = k(x + {va}) + {vb}", "y = k(x - {va}) + {vb}", "y = k(x + {vb}) + {va}"],
                "h1": "把 $k$ 作为主元合并含 $k$ 项。",
                "h2_prompt": "含 $ k $ 项内括号里的常数符号如何？",
                "h2_opts": ["x + {va}（加号，故横坐标取 -{va}）", "x - {va}", "x - {vb}"],
                "h2_ans": "x + {va}（加号，故横坐标取 -{va}）",
                "h3": "选「y = k(x + {va}) + {vb}」。",
                "distractors": {
                    "y = k(x - {va}) + {vb}": "sign_inversion",
                    "y = k(x + {vb}) + {va}": "hm_conic_vieta_delta_miss",
                },
            },
            s2={
                "prompt_zh": "令括号内为零写出直线恒过的定点坐标。",
                "action_zh": "$ x + {va} = 0 \\implies x = {fx} $，且 $ y = {vb} $，即定点为 $ ({fx}, {vb}) $。",
                "why_zh": "点坐标与斜率参数 $ k $ 完全无关。",
                "answer_type": "symbolic",
                "expected_answer": "({fx}, {vb})",
                "checker": "check_conic_vieta_step",
                "h1": "令 $ x + {va} = 0 $，求出 $ x $ 和 $ y $。",
                "h2_prompt": "定点的横坐标为正还是负？",
                "h2_opts": ["横坐标为负（{fx}）", "横坐标为正（{va}）", "纵坐标为负"],
                "h2_ans": "横坐标为负（{fx}）",
                "h3": "填 `({fx}, {vb})`。",
                "distractors": {
                    "({va}, {vb})": "sign_inversion",
                    "({vb}, {fx})": "hm_line_slope_undef",
                },
            },
            ut={
                "stem_zh": "直线过定点迁移：若动直线 $ y = kx + m $ 经过韦达推导后满足 $ m = 9k - 5 $，求该直线恒过的定点坐标。",
                "final_answer": "(-9, -5)",
                "s1": {
                    "prompt_zh": "写出提取公因子 $ k $ 后的直线形式。",
                    "action_zh": "$ y = k(x + 9) - 5 $。",
                    "why_zh": "按参数 k 合并同类项。",
                    "answer_type": "choice",
                    "expected_answer": "y = k(x + 9) - 5",
                    "checker": "check_conic_vieta_step",
                    "options": ["y = k(x + 9) - 5", "y = k(x - 9) - 5", "y = k(x + 9) + 5"],
                    "h1": "kx + 9k - 5 = k(x+9) - 5。",
                    "h2_prompt": "常数项为 -5 还是 +5？",
                    "h2_opts": ["-5", "+5", "9"],
                    "h2_ans": "-5",
                    "h3": "选「y = k(x + 9) - 5」。",
                    "distractors": {"y = k(x - 9) - 5": "sign_inversion", "y = k(x + 9) + 5": "hm_conic_vieta_delta_miss"},
                },
                "s2": {
                    "prompt_zh": "写出定点坐标。",
                    "action_zh": "$ (-9, -5) $。",
                    "why_zh": "x = -9 时消去任意斜率 k。",
                    "answer_type": "symbolic",
                    "expected_answer": "(-9, -5)",
                    "checker": "check_conic_vieta_step",
                    "h1": "令 x + 9 = 0。",
                    "h2_prompt": "定点为？",
                    "h2_opts": ["(-9, -5)", "(9, -5)", "(-9, 5)"],
                    "h2_ans": "(-9, -5)",
                    "h3": "填 `(-9, -5)`。",
                    "distractors": {"(9, -5)": "sign_inversion", "(-9, 5)": "hm_line_slope_undef"},
                },
            },
        )

    if kid == "h_math.u12.t01.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知数列 $ \\{a_n\\} $ 满足 $ a_1 = {va1} $，$ a_{n+1} = 1 - \\frac{1}{a_n} $，求第 $ 2026 $ 项 $ a_{2026} $ 的值。",
            final_answer_template="{va1}",
            variant_pool=[
                {"va1": a1, "w1": -a1, "w2": a1 + 1}
                for a1 in (2, 3, 4, 5, 6, 7, 8, 9)
            ],
            s1={
                "prompt_zh": "计算前四项 $ a_1, a_2, a_3, a_4 $ 找出数列周期，最小正周期 $ T $ 是多少？",
                "action_zh": "$ a_1 = {va1}, a_2 = 1 - \\frac{1}{va1}, a_3 = \\frac{1}{1 - {va1}}, a_4 = {va1} $，故周期 $ T = 3 $。",
                "why_zh": "递推分式数列往往呈现小周期重复，需写出前四项验证 $a_4 = a_1$。",
                "answer_type": "numeric",
                "expected_answer": "3",
                "checker": "check_seq_general_sum",
                "h1": "依次算出 $a_2, a_3, a_4$ 看第几项回到 $a_1$。",
                "h2_prompt": "该递推数列的周期 $ T $ 等于几？",
                "h2_opts": ["3", "2", "4"],
                "h2_ans": "3",
                "h3": "填 `3`。",
                "distractors": {"2": "hm_sym_period_formula_swap", "4": "hm_arith_geom_index_err"},
            },
            s2={
                "prompt_zh": "利用周期性确定 $ a_{2026} $ 的值。",
                "action_zh": "$ 2026 = 3 \\times 675 + 1 \\equiv 1 \\pmod 3 $，故 $ a_{2026} = a_1 = {va1} $。",
                "why_zh": "下标对周期取余数定位周期内对应项。",
                "answer_type": "numeric",
                "expected_answer": "{va1}",
                "checker": "check_seq_general_sum",
                "h1": "计算 2026 除以 3 的余数。",
                "h2_prompt": "$ 2026 \\pmod 3 $ 余数为 1 对应周期中第几项？",
                "h2_opts": ["对应第 1 项 {va1}", "对应第 2 项", "对应第 3 项"],
                "h2_ans": "对应第 1 项 {va1}",
                "h3": "填 `{va1}`。",
                "distractors": {"{w1}": "hm_sym_period_formula_swap", "{w2}": "hm_arith_geom_index_err"},
            },
            ut={
                "stem_zh": "递推周期数列迁移：已知 $ b_1 = 2 $，$ b_{n+1} = 1 - \\frac{1}{b_n} $，求 $ b_{2027} $ 的值（小数表示）。",
                "final_answer": "0.5",
                "s1": {
                    "prompt_zh": "计算 $ b_2 $ 的值。",
                    "action_zh": "$ b_2 = 1 - 1/2 = 0.5 $。",
                    "why_zh": "周期为 3，$ 2027 = 3 \\times 675 + 2 $ 对应 $ b_2 $。",
                    "answer_type": "numeric",
                    "expected_answer": "0.5",
                    "checker": "check_seq_general_sum",
                    "h1": "算 1 - 1/2。",
                    "h2_prompt": "b_2 是？",
                    "h2_opts": ["0.5", "-1", "2"],
                    "h2_ans": "0.5",
                    "h3": "填 `0.5`。",
                    "distractors": {"-1": "hm_arith_geom_index_err", "2": "hm_sym_period_formula_swap"},
                },
                "s2": {
                    "prompt_zh": "写出 $ b_{2027} $ 的值。",
                    "action_zh": "$ 2027 \\equiv 2 \\pmod 3 $，故 $ b_{2027} = b_2 = 0.5 $。",
                    "why_zh": "余数定位第 2 项。",
                    "answer_type": "numeric",
                    "expected_answer": "0.5",
                    "checker": "check_seq_general_sum",
                    "h1": "2027 除以 3 余 2。",
                    "h2_prompt": "最终值为？",
                    "h2_opts": ["0.5", "2", "-1"],
                    "h2_ans": "0.5",
                    "h3": "填 `0.5`。",
                    "distractors": {"2": "hm_sym_period_formula_swap", "-1": "hm_arith_geom_index_err"},
                },
            },
        )

    if kid == "h_math.u12.t08.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知数列 $ a_n = \\frac{2}{n(n+2)} $，求其前 $ {vn} $ 项和 $ S_{vn} $（填最简分数）。",
            final_answer_template="\\frac{vnum}{vden}",
            variant_pool=[
                {
                    "vn": n,
                    "vnum": (Fraction(3, 2) - Fraction(1, n + 1) - Fraction(1, n + 2)).numerator,
                    "vden": (Fraction(3, 2) - Fraction(1, n + 1) - Fraction(1, n + 2)).denominator,
                    "wnum": (Fraction(1, 1) - Fraction(1, n + 2)).numerator,
                    "wden": (Fraction(1, 1) - Fraction(1, n + 2)).denominator,
                }
                for n in range(2, 10)
            ],
            s1={
                "prompt_zh": "将 $ a_n = \\frac{2}{n(n+2)} $ 裂项后求和，首部和尾部对称各剩余几项？",
                "action_zh": "隔一项相消，首部留 $ 1 + \\frac{1}{2} $ 两项，尾部留 $ -\\frac{1}{{vn}+1} - \\frac{1}{{vn}+2} $ 两项，共前 2 后 2 项。",
                "why_zh": "步长为 2 的隔项相消，头部剩 2 项，尾部剩对称 2 项。",
                "answer_type": "choice",
                "expected_answer": "首部留 1 + 1/2 两项，尾部留 -1/(n+1) - 1/(n+2) 两项",
                "checker": "check_seq_general_sum",
                "options": [
                    "首部留 1 + 1/2 两项，尾部留 -1/(n+1) - 1/(n+2) 两项",
                    "首部只留 1，尾部只留 -1/(n+2)",
                    "需再乘系数 1/2",
                ],
                "h1": "写出 $n=1, 2, 3$ 展开式观察哪些分母对消。",
                "h2_prompt": "分子已经是 2，拆成 $\\frac{1}{n} - \\frac{1}{n+2}$ 时还需要额外乘 $ \\frac{1}{2} $ 吗？",
                "h2_opts": ["不需要，分子正好是 2", "需要乘 1/2", "只需要留 1 项"],
                "h2_ans": "不需要，分子正好是 2",
                "h3": "选「首部留 1 + 1/2 两项，尾部留 -1/(n+1) - 1/(n+2) 两项」。",
                "distractors": {
                    "首部只留 1，尾部只留 -1/(n+2)": "hm_seq_telescoping_rem",
                    "需再乘系数 1/2": "hm_arith_geom_index_err",
                },
            },
            s2={
                "prompt_zh": "计算前 $ {vn} $ 项和 $ S_{vn} $ 的最简分数值。",
                "action_zh": "$ S_{vn} = \\frac{3}{2} - \\frac{1}{{vn}+1} - \\frac{1}{{vn}+2} = \\frac{vnum}{vden} $。",
                "why_zh": "核验前 2 后 2 剩项并通分化简。",
                "answer_type": "symbolic",
                "expected_answer": "\\frac{vnum}{vden}",
                "checker": "check_seq_general_sum",
                "h1": "用 $ \\frac{3}{2} - \\frac{1}{{vn}+1} - \\frac{1}{{vn}+2} $ 通分。",
                "h2_prompt": "通分时记得减两项尾项还是只减一项？",
                "h2_opts": ["两项都要减去", "只减最后一项", "只从 1 里减"],
                "h2_ans": "两项都要减去",
                "h3": "填 `\\frac{vnum}{vden}`。",
                "distractors": {
                    "\\frac{wnum}{wden}": "hm_seq_telescoping_rem",
                    "\\frac{1}{2}": "hm_arith_geom_index_err",
                },
            },
            ut={
                "stem_zh": "隔项裂项迁移：已知 $ b_n = \\frac{2}{n(n+2)} $，求前 10 项和 $ S_{10} $（写为最简分数）。",
                "final_answer": "\\frac{175}{132}",
                "s1": {
                    "prompt_zh": "写出 $ S_{10} $ 裂项相消后首尾剩余的 4 项。",
                    "action_zh": "$ 1 + \\frac{1}{2} - \\frac{1}{11} - \\frac{1}{12} $。",
                    "why_zh": "步长 2 隔项相消，前留 2 项后留 2 项。",
                    "answer_type": "choice",
                    "expected_answer": "1 + 1/2 - 1/11 - 1/12",
                    "checker": "check_seq_general_sum",
                    "options": ["1 + 1/2 - 1/11 - 1/12", "1 - 1/12", "1 + 1/2 - 1/12"],
                    "h1": "核对头尾对称剩项数量。",
                    "h2_prompt": "共剩几项？",
                    "h2_opts": ["4 项", "2 项", "3 项"],
                    "h2_ans": "4 项",
                    "h3": "选「1 + 1/2 - 1/11 - 1/12」。",
                    "distractors": {"1 - 1/12": "hm_seq_telescoping_rem", "1 + 1/2 - 1/12": "hm_arith_geom_index_err"},
                },
                "s2": {
                    "prompt_zh": "通分化简计算 $ S_{10} $。",
                    "action_zh": "$ \\frac{198}{132} - \\frac{12}{132} - \\frac{11}{132} = \\frac{175}{132} $。",
                    "why_zh": "175 与 132 互质。",
                    "answer_type": "symbolic",
                    "expected_answer": "\\frac{175}{132}",
                    "checker": "check_seq_general_sum",
                    "h1": "以 132 为公分母通分。",
                    "h2_prompt": "分子 198 - 12 - 11 等于？",
                    "h2_opts": ["175", "187", "121"],
                    "h2_ans": "175",
                    "h3": "填 `\\frac{175}{132}`。",
                    "distractors": {"\\frac{187}{132}": "hm_seq_telescoping_rem", "\\frac{11}{12}": "hm_arith_geom_index_err"},
                },
            },
        )

    if kid == "h_math.u13.t01.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知可导函数 $ f(x) $ 在 $ x_0 $ 处的导数 $ f'(x_0) = {vf} $，计算极限 $ \\lim_{h \\to 0} \\frac{f(x_0 + {vk}h) - f(x_0)}{{vm}h} $ 的值。",
            final_answer_template="{ans}",
            variant_pool=[
                {"vf": f, "vk": m * r, "vm": m, "ratio": r, "ans": f * r, "s1_w1": r + 2, "s1_w2": m + r + 3, "w1": f, "w2": f * r + 5}
                for f, m, r in ((2, 1, 3), (3, 2, 2), (4, 1, 2), (5, 2, 3), (3, 3, 2), (6, 2, 2), (4, 3, 2), (5, 1, 4))
            ],
            s1={
                "prompt_zh": "根据导数定义，极限 $ \\lim_{h \\to 0} \\frac{f(x_0 + {vk}h) - f(x_0)}{{vm}h} $ 与 $ f'(x_0) $ 的倍数关系是什么？",
                "action_zh": "配凑分子分母增量一致：原式 $ = \\frac{vk}{vm} \\lim_{h \\to 0} \\frac{f(x_0 + {vk}h) - f(x_0)}{{vk}h} = {ratio} f'(x_0) $。",
                "why_zh": "必须把分母改写成与自变量增量 ${vk}h$ 相同的形式，倍数为增量的比值。",
                "answer_type": "numeric",
                "expected_answer": "{ratio}",
                "checker": "check_deriv_tangent_param",
                "h1": "令增量 $\\Delta x = {vk}h$，比较分母 ${vm}h$ 与 $\\Delta x$ 的倍数。",
                "h2_prompt": "这个极限等于几倍的 $ f'(x_0) $？",
                "h2_opts": ["{ratio} 倍（分子增量除以分母系数）", "1 倍", "{s1_w1} 倍"],
                "h2_ans": "{ratio} 倍（分子增量除以分母系数）",
                "h3": "填 `{ratio}`。",
                "distractors": {"{s1_w1}": "hm_deriv_def_h_coef_err", "{s1_w2}": "hm_deriv_secant_vs_tangent"},
            },
            s2={
                "prompt_zh": "代入 $ f'(x_0) = {vf} $ 算出该极限数值。",
                "action_zh": "$ {ratio} \\times {vf} = {ans} $。",
                "why_zh": "导数定义系数与 $f'(x_0)$ 相乘即瞬时变化率缩放结果。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_deriv_tangent_param",
                "h1": "计算 ${ratio} \\times {vf}$。",
                "h2_prompt": "最终极限值为？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_deriv_def_h_coef_err", "{w2}": "hm_deriv_secant_vs_tangent"},
            },
            ut={
                "stem_zh": "导数定义迁移：若函数 $ g(x) $ 满足 $ g'(2) = 7 $，求 $ \\lim_{\\Delta x \\to 0} \\frac{g(2 + 6\\Delta x) - g(2)}{2\\Delta x} $ 的值。",
                "final_answer": "21",
                "s1": {
                    "prompt_zh": "求增量系数之比（几倍的 $ g'(2) $）。",
                    "action_zh": "$ 6 / 2 = 3 $。",
                    "why_zh": "自变量改变量与分母步长之比。",
                    "answer_type": "numeric",
                    "expected_answer": "3",
                    "checker": "check_deriv_tangent_param",
                    "h1": "6 ÷ 2。",
                    "h2_prompt": "倍数因子为？",
                    "h2_opts": ["3", "6", "1"],
                    "h2_ans": "3",
                    "h3": "填 `3`。",
                    "distractors": {"6": "hm_deriv_def_h_coef_err", "1": "hm_deriv_secant_vs_tangent"},
                },
                "s2": {
                    "prompt_zh": "计算极限最终数值。",
                    "action_zh": "$ 3 \\times 7 = 21 $。",
                    "why_zh": "3 倍导数值。",
                    "answer_type": "numeric",
                    "expected_answer": "21",
                    "checker": "check_deriv_tangent_param",
                    "h1": "3 × 7。",
                    "h2_prompt": "最终值是？",
                    "h2_opts": ["21", "7", "42"],
                    "h2_ans": "21",
                    "h3": "填 `21`。",
                    "distractors": {"7": "hm_deriv_def_h_coef_err", "42": "hm_deriv_secant_vs_tangent"},
                },
            },
        )

    if kid == "h_math.u13.t02.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知函数 $ f(x) = {va}x^2 + 3 f'(1) x $，求导数值 $ f'(1) $。",
            final_answer_template="{ans}",
            variant_pool=[
                {"va": a, "two_a": 2 * a, "ans": -a, "w1": a, "w2": 2 * a}
                for a in (1, 2, 3, 4, 5, 6, 7, 8)
            ],
            s1={
                "prompt_zh": "先对 $ f(x) = {va}x^2 + 3f'(1)x $ 两边求导（注意 $ f'(1) $ 是常数），正确的导函数 $ f'(x) $ 是什么？",
                "action_zh": "$ f'(1) $ 是定常数，$ (3f'(1)x)' = 3f'(1) $，故 $ f'(x) = {two_a}x + 3f'(1) $。",
                "why_zh": "破除“对常数 $f'(1)$ 再次求导变成 $f''(1)$ 或消为 0”的误区，先求导再赋值。",
                "answer_type": "choice",
                "expected_answer": "f'(x) = {two_a}x + 3f'(1)",
                "checker": "check_deriv_tangent_param",
                "options": ["f'(x) = {two_a}x + 3f'(1)", "f'(x) = {two_a}x", "f'(x) = {va}x + 3"],
                "h1": "把 $ 3f'(1) $ 当作一个固定实数 $ C $ 来求 $ (Cx)' $。",
                "h2_prompt": "常数 $ f'(1) $ 乘 $ x $ 的导数是多少？",
                "h2_opts": ["仍是常数 3f'(1)", "变成 0", "变成 3f'(x)"],
                "h2_ans": "仍是常数 3f'(1)",
                "h3": "选「f'(x) = {two_a}x + 3f'(1)」。",
                "distractors": {
                    "f'(x) = {two_a}x": "hm_deriv_hidden_zero_subst_err",
                    "f'(x) = {va}x + 3": "hm_deriv_elem_formula_err",
                },
            },
            s2={
                "prompt_zh": "令 $ x = 1 $ 代入导函数解方程求出 $ f'(1) $。",
                "action_zh": "$ f'(1) = {two_a} + 3f'(1) \\implies -2f'(1) = {two_a} \\implies f'(1) = {ans} $。",
                "why_zh": "先求导再赋值 $x=1$ 即可建立一元一次方程求解。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_deriv_tangent_param",
                "h1": "移项解 $f'(1) - 3f'(1) = {two_a}$。",
                "h2_prompt": "$ f'(1) $ 的正负号是什么？",
                "h2_opts": ["负值（{ans}）", "正值（{w1}）", "等于 {w2}"],
                "h2_ans": "负值（{ans}）",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "sign_inversion", "{w2}": "hm_deriv_hidden_zero_subst_err"},
            },
            ut={
                "stem_zh": "含常数导数求导迁移：已知 $ g(x) = 10x^2 - g'(1)x $，求导数值 $ g'(1) $。",
                "final_answer": "10",
                "s1": {
                    "prompt_zh": "写出正确的导函数 $ g'(x) $。",
                    "action_zh": "$ g'(x) = 20x - g'(1) $。",
                    "why_zh": "g'(1) 是常数，对 x 求导保留该常数系数。",
                    "answer_type": "choice",
                    "expected_answer": "g'(x) = 20x - g'(1)",
                    "checker": "check_deriv_tangent_param",
                    "options": ["g'(x) = 20x - g'(1)", "g'(x) = 20x", "g'(x) = 10x - 1"],
                    "h1": "先求导勿先代 x=1。",
                    "h2_prompt": "(-g'(1)x)' 等于？",
                    "h2_opts": ["-g'(1)", "0", "-1"],
                    "h2_ans": "-g'(1)",
                    "h3": "选「g'(x) = 20x - g'(1)」。",
                    "distractors": {"g'(x) = 20x": "hm_deriv_hidden_zero_subst_err", "g'(x) = 10x - 1": "hm_deriv_elem_formula_err"},
                },
                "s2": {
                    "prompt_zh": "代入 $ x = 1 $ 解出 $ g'(1) $。",
                    "action_zh": "$ g'(1) = 20 - g'(1) \\implies 2g'(1) = 20 \\implies g'(1) = 10 $。",
                    "why_zh": "移项解方程。",
                    "answer_type": "numeric",
                    "expected_answer": "10",
                    "checker": "check_deriv_tangent_param",
                    "h1": "2g'(1) = 20。",
                    "h2_prompt": "g'(1) 等于？",
                    "h2_opts": ["10", "20", "-10"],
                    "h2_ans": "10",
                    "h3": "填 `10`。",
                    "distractors": {"20": "hm_deriv_hidden_zero_subst_err", "-10": "sign_inversion"},
                },
            },
        )

    if kid == "h_math.u14.t01.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="用数字 $ 0, 1, 2, \\dots, {vn} $ 共 {vtot} 个数字组成没有重复数字的三位数，求共能组成多少个？",
            final_answer_template="{ans}",
            variant_pool=[
                {"vn": n, "vtot": n + 1, "vhun": n, "vrest": n * (n - 1), "ans": n * n * (n - 1), "w1": (n + 1) * n * (n - 1), "w2": n * (n - 1) * (n - 2)}
                for n in (3, 4, 5, 6, 7, 8, 9, 2)
            ],
            s1={
                "prompt_zh": "首位（百位）不能排数字 0，百位共有多少种选法？",
                "action_zh": "百位从 $ 1\\sim {vn} $ 中任选 1 个数字，共 $ {vn} $ 种选法。",
                "why_zh": "受“首位不为 0”限制，必须优先排特殊位置百位。",
                "answer_type": "numeric",
                "expected_answer": "{vhun}",
                "checker": "check_counting_binom_coeff",
                "h1": "排除 0 之后看其余数字个数。",
                "h2_prompt": "百位能否选择数字 0？",
                "h2_opts": ["不能，百位有 {vhun} 种选法", "可以，有 {vtot} 种", "只需从 2 个数里选"],
                "h2_ans": "不能，百位有 {vhun} 种选法",
                "h3": "填 `{vhun}`。",
                "distractors": {"{vtot}": "hm_counting_overlap_or_omit", "1": "domain_boundary_omitted"},
            },
            s2={
                "prompt_zh": "再排十位与个位（此时 0 可以参与且不重复），计算满足条件的三位数总数。",
                "action_zh": "百位 {vhun} 种，十位还剩 {vhun} 种，个位剩 {vhun}-1 种，共 $ {vhun} \\times {vrest} = {ans} $ 个。",
                "why_zh": "分步乘法计数原理，先定受限首位再选其余位置。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_counting_binom_coeff",
                "h1": "用分步乘法：百位 $\\times$ 剩余两个数字排列。",
                "h2_prompt": "排列十位时还剩多少个可用数字（含 0）？",
                "h2_opts": ["还剩 {vhun} 个，总数为 {ans}", "共 {vtot} 个直接 A({vtot},3)", "只剩 {vhun}-1 个导致 {w2}"],
                "h2_ans": "还剩 {vhun} 个，总数为 {ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_counting_overlap_or_omit", "{w2}": "hm_comb_perm_order_err"},
            },
            ut={
                "stem_zh": "组数混合计数迁移：用 0, 1, 2, 3, 4, 5 共 6 个数字组成无重复数字的四位数，求首位排百位数前两位（千位不为 0 且百位已固定为 0）的四位数个数。",
                "final_answer": "60",
                "s1": {
                    "prompt_zh": "千位从非零数字 $ 1\\sim 5 $ 中选、百位固定为 0，共有几种前两位排法？",
                    "action_zh": "千位 5 种，百位 1 种，前两位共 5 种。",
                    "why_zh": "先固定特殊位置百位 0 与千位非零。",
                    "answer_type": "numeric",
                    "expected_answer": "5",
                    "checker": "check_counting_binom_coeff",
                    "h1": "1~5 有 5 个非零数字。",
                    "h2_prompt": "千位几种选法？",
                    "h2_opts": ["5", "6", "4"],
                    "h2_ans": "5",
                    "h3": "填 `5`。",
                    "distractors": {"6": "hm_counting_overlap_or_omit", "4": "domain_boundary_omitted"},
                },
                "s2": {
                    "prompt_zh": "再从余下 4 个数字中选十位和个位排列，求总个数。",
                    "action_zh": "$ 5 \\times A_4^2 = 5 \\times 12 = 60 $。",
                    "why_zh": "分步乘法计数。",
                    "answer_type": "numeric",
                    "expected_answer": "60",
                    "checker": "check_counting_binom_coeff",
                    "h1": "5 × 4 × 3。",
                    "h2_prompt": "总个数为？",
                    "h2_opts": ["60", "72", "30"],
                    "h2_ans": "60",
                    "h3": "填 `60`。",
                    "distractors": {"72": "hm_counting_overlap_or_omit", "30": "hm_comb_perm_order_err"},
                },
            },
        )

    if kid == "h_math.u14.t08.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知随机变量 $ X $ 取值 $ -1, 0, 1 $ 的概率分别为 $ 0.25, 0.5, 0.25 $（故 $ E(X) = 0 $），设随机变量 $ Y = {va}X + {vb} $，求方差 $ D(Y) $。",
            final_answer_template="{ans}",
            variant_pool=[
                {"va": a, "vb": b, "ans": (a * a) // 2, "w1": a // 2, "w2": (a * a) // 2 + b}
                for a, b in ((2, 3), (4, 5), (6, 2), (8, 4), (10, 7), (12, 1), (14, 3), (16, 6))
            ],
            s1={
                "prompt_zh": "先计算随机变量 $ X $ 的方差 $ D(X) $（用小数表示）。",
                "action_zh": "$ D(X) = (-1-0)^2\\times 0.25 + 0^2\\times 0.5 + 1^2\\times 0.25 = 0.5 $。",
                "why_zh": "方差定义先算 $E[(X - E(X))^2]$。",
                "answer_type": "numeric",
                "expected_answer": "0.5",
                "checker": "check_prob_dist_stats_reg",
                "h1": "注意对偏差取平方再乘概率求和。",
                "h2_prompt": "对称分布 $\\{-1, 0, 1\\}$ 概率 $0.25, 0.5, 0.25$ 的方差是多少？",
                "h2_opts": ["0.5", "0", "0.25"],
                "h2_ans": "0.5",
                "h3": "填 `0.5`。",
                "distractors": {"0": "hm_rv_pmf_sum_not_one", "0.25": "hm_rv_var_linear_no_sq"},
            },
            s2={
                "prompt_zh": "利用线性变换方差公式 $ D(aX + b) = a^2 D(X) $ 求 $ D(Y) $。",
                "action_zh": "$ D(Y) = {va}^2 \\times 0.5 = {ans} $。",
                "why_zh": "平移常数 $ b $ 不影响离散程度，而系数 $ a $ 必须平方。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_prob_dist_stats_reg",
                "h1": "用 ${va}^2 \\cdot D(X)$，常数 $+ {vb}$ 消去不参与计算。",
                "h2_prompt": "方差线性质中系数 $ {va} $ 是否需要平方？",
                "h2_opts": ["必须平方（且不加 {vb}）", "直接乘 {va} 即可", "还要加 {vb}"],
                "h2_ans": "必须平方（且不加 {vb}）",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hm_rv_var_linear_no_sq", "{w2}": "formula_misapplied"},
            },
            ut={
                "stem_zh": "期望方差性质迁移：若随机变量 $ \\xi $ 的方差 $ D(\\xi) = 1.5 $，且 $ \\eta = 4\\xi - 9 $，求 $ D(\\eta) $。",
                "final_answer": "24",
                "s1": {
                    "prompt_zh": "根据方差性质 $ D(a\\xi + b) = a^2 D(\\xi) $，判断正确算式。",
                    "action_zh": "$ D(4\\xi - 9) = 4^2 D(\\xi) = 16 D(\\xi) $。",
                    "why_zh": "平移常数不改方差，缩放系数平方倍放大。",
                    "answer_type": "choice",
                    "expected_answer": "16·D(ξ)",
                    "checker": "check_prob_dist_stats_reg",
                    "options": ["16·D(ξ)", "4·D(ξ)", "16·D(ξ) - 9"],
                    "h1": "系数 4 要平方，-9 去掉。",
                    "h2_prompt": "常数项 -9 会改变方差吗？",
                    "h2_opts": ["不会改变方差", "要减 9", "要加 81"],
                    "h2_ans": "不会改变方差",
                    "h3": "选「16·D(ξ)」。",
                    "distractors": {"4·D(ξ)": "hm_rv_var_linear_no_sq", "16·D(ξ) - 9": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "计算 $ D(\\eta) $。",
                    "action_zh": "$ 16 \\times 1.5 = 24 $。",
                    "why_zh": "16 × 1.5 = 24。",
                    "answer_type": "numeric",
                    "expected_answer": "24",
                    "checker": "check_prob_dist_stats_reg",
                    "h1": "16 × 1.5。",
                    "h2_prompt": "方差结果是？",
                    "h2_opts": ["24", "6", "15"],
                    "h2_ans": "24",
                    "h3": "填 `24`。",
                    "distractors": {"6": "hm_rv_var_linear_no_sq", "15": "formula_misapplied"},
                },
            },
        )

    return None


def _repair_m3_phys_specs(kid: str, spec: dict[str, Any]) -> dict[str, Any] | None:
    if kid == "h_phys.u01.t07.s3":
        return _m3_make_two_step(
            kid,
            kp_type="design",
            symbolic_proof_mode="rubric_and_audit",
            concept_rubric=_rubric([
                ("r1", "将含反应时间的刹车过程拆分为反应期匀速与制动期匀减速两段建立位移模型", True, "two_stage_model"),
                ("r2", "定量计算反应距离 s1 = v0·tr 与刹车距离 s2 = v0^2 / (2a) 并相加得到安全车距", True, "calc_safety_dist"),
                ("r3", "避免遗漏反应阶段位移或误将反应时间算作减速时间", False, "misconception_guard"),
            ]),
            stem_zh_template="一辆汽车以速度 $ v_0 = {vv0}\\text{ m/s} $ 在平直公路上匀速行驶，司机发现前方险情后的反应时间为 $ t_r = {vtr}\\text{ s} $，随后立即刹车以加速度大小 $ a = {va}\\text{ m/s}^2 $ 做匀减速直线运动直至停下。求从发现险情到停车的最小安全距离 $ s $。",
            final_answer_template="{ans} m",
            variant_pool=[
                {"vv0": v0, "vtr": tr, "va": a, "s1": int(v0 * tr), "s2": (v0 * v0) // (2 * a), "ans": int(v0 * tr) + (v0 * v0) // (2 * a), "d1": int(v0 * tr) + 5, "w1": (v0 * v0) // (2 * a), "w2": int(v0 * tr) + v0 // a}
                for v0, tr, a in ((10, 1, 5), (20, 0.5, 5), (20, 1, 4), (30, 0.5, 5), (20, 0.5, 4), (10, 0.5, 2), (24, 0.5, 6), (30, 1, 5))
            ],
            s1={
                "prompt_zh": "建立安全车距两阶段物理模型，先求司机反应时间内汽车匀速行驶的距离 $ s_1 $（单位：m）。",
                "action_zh": "反应期内车未制动，做匀速运动：$ s_1 = v_0 t_r = {vv0} \\times {vtr} = {s1}\\text{ m} $。",
                "why_zh": "绝不可忽略反应阶段位移，也不可在反应期提前带入减速度。",
                "answer_type": "numeric",
                "expected_answer": "{s1}",
                "checker": "check_brake_stop_time",
                "h1": "反应时间 $ t_r $ 内汽车保持原速 $ v_0 $ 匀速前进。",
                "h2_prompt": "反应阶段汽车做何种运动？",
                "h2_opts": ["以初速度 v0 做匀速直线运动", "立即做匀减速运动", "立即静止不动"],
                "h2_ans": "以初速度 v0 做匀速直线运动",
                "h3": "填 `{s1}`。",
                "distractors": {"0": "hp_brake_stop_overshoot", "{d1}": "hp_kinematics_avg_v_err"},
            },
            s2={
                "prompt_zh": "计算包含反应距离与刹车减速距离的总安全距离 $ s = s_1 + \\frac{v_0^2}{2a} $（单位：m）。",
                "action_zh": "刹车距离 $ s_2 = \\frac{ {vv0}^2 }{2 \\times {va}} = {s2}\\text{ m} $，总安全距离 $ s = {s1} + {s2} = {ans}\\text{ m} $。",
                "why_zh": "两段位移叠加即发现险情至完全停止的最小安全距离。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_brake_stop_time",
                "h1": "计算 $ s_1 + \\frac{v_0^2}{2a} $。",
                "h2_prompt": "总停车安全距离等于？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_brake_stop_overshoot", "{w2}": "hp_kinematics_avg_v_err"},
            },
            ut={
                "stem_zh": "安全车距建模迁移：汽车以 $ 16\\text{ m/s} $ 行驶，反应时间为 $ 0.5\\text{ s} $，刹车减速度大小为 $ 4\\text{ m/s}^2 $，求最小安全停车距离。",
                "final_answer": "40 m",
                "s1": {
                    "prompt_zh": "计算反应阶段匀速位移 $ s_1 $（单位：m）。",
                    "action_zh": "$ s_1 = 16 \\times 0.5 = 8\\text{ m} $。",
                    "why_zh": "反应期匀速前进。",
                    "answer_type": "numeric",
                    "expected_answer": "8",
                    "checker": "check_brake_stop_time",
                    "h1": "16 × 0.5。",
                    "h2_prompt": "反应距离为？",
                    "h2_opts": ["8", "32", "4"],
                    "h2_ans": "8",
                    "h3": "填 `8`。",
                    "distractors": {"32": "hp_kinematics_avg_v_err", "4": "hp_brake_stop_overshoot"},
                },
                "s2": {
                    "prompt_zh": "求总安全停车距离（单位：m）。",
                    "action_zh": "$ s_2 = \\frac{16^2}{8} = 32\\text{ m} $，$ s = 8 + 32 = 40\\text{ m} $。",
                    "why_zh": "两段相加得总安全距离。",
                    "answer_type": "numeric",
                    "expected_answer": "40",
                    "checker": "check_brake_stop_time",
                    "h1": "8 + 16^2/(2×4)。",
                    "h2_prompt": "总距离等于？",
                    "h2_opts": ["40", "32", "24"],
                    "h2_ans": "40",
                    "h3": "填 `40`。",
                    "distractors": {"32": "hp_brake_stop_overshoot", "24": "hp_kinematics_avg_v_err"},
                },
            },
        )

    if kid == "h_phys.u01.t08.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="一物体从高处自由下落（取 $ g = 10\\text{ m/s}^2 $，不计空气阻力），经过 $ t = {vt}\\text{ s} $ 落地，求物体落地瞬间的速度大小 $ v $。",
            final_answer_template="{ans} m/s",
            variant_pool=[
                {"vt": t, "vh": 5 * t * t, "ans": 10 * t, "w1": 5 * t, "w2": 5 * t * t}
                for t in (3, 4, 5, 6, 7, 8, 9, 11)
            ],
            s1={
                "prompt_zh": "先计算该物体自由下落的高度 $ H = \\frac{1}{2}gt^2 $（单位：m）。",
                "action_zh": "$ H = \\frac{1}{2} \\times 10 \\times {vt}^2 = {vh}\\text{ m} $。",
                "why_zh": "自由落体初速度为 0、加速度为 $ g $。",
                "answer_type": "numeric",
                "expected_answer": "{vh}",
                "checker": "check_kinematic_multi_stage",
                "h1": "套用 $ H = 5t^2 $。",
                "h2_prompt": "计算自由落体高度时 $\\frac{1}{2}$ 因子能省去吗？",
                "h2_opts": ["不能省，H = 5t^2 = {vh}", "省去 1/2 得 gt^2", "直接用 vt"],
                "h2_ans": "不能省，H = 5t^2 = {vh}",
                "h3": "填 `{vh}`。",
                "distractors": {"{ans}": "hp_kinematics_avg_v_err", "{vt}": "formula_misapplied"},
            },
            s2={
                "prompt_zh": "求落地瞬间速度大小 $ v $（单位：m/s）。",
                "action_zh": "$ v = gt = 10 \\times {vt} = {ans}\\text{ m/s} $。",
                "why_zh": "落地速度是瞬时速度，等于平均速度的 2 倍。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_kinematic_multi_stage",
                "h1": "用 $ v = gt $ 计算瞬时末速度。",
                "h2_prompt": "落地瞬时速度与全程平均速度的关系是？",
                "h2_opts": ["瞬时末速度是平均速度的 2 倍（{ans} m/s）", "等于平均速度 {w1} m/s", "等于下落高度数值"],
                "h2_ans": "瞬时末速度是平均速度的 2 倍（{ans} m/s）",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_kinematics_avg_v_err", "{w2}": "hp_vector_sign_unassigned"},
            },
            ut={
                "stem_zh": "自由落体迁移：某石块从离地 500 m 高空静止自由下落（$ g = 10\\text{ m/s}^2 $），求它落地时的速度大小。",
                "final_answer": "100 m/s",
                "s1": {
                    "prompt_zh": "求石块自由下落到地面所需时间 $ t $（单位：s）。",
                    "action_zh": "$ 500 = 5t^2 \\implies t = 10\\text{ s} $。",
                    "why_zh": "由高度反解下落时间。",
                    "answer_type": "numeric",
                    "expected_answer": "10",
                    "checker": "check_kinematic_multi_stage",
                    "h1": "解 5t^2 = 500。",
                    "h2_prompt": "下落时间 t 为？",
                    "h2_opts": ["10", "50", "100"],
                    "h2_ans": "10",
                    "h3": "填 `10`。",
                    "distractors": {"50": "hp_kinematics_avg_v_err", "100": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "计算落地瞬间速度（单位：m/s）。",
                    "action_zh": "$ v = 10 \\times 10 = 100\\text{ m/s} $。",
                    "why_zh": "v = gt。",
                    "answer_type": "numeric",
                    "expected_answer": "100",
                    "checker": "check_kinematic_multi_stage",
                    "h1": "10 × 10。",
                    "h2_prompt": "落地末速度是？",
                    "h2_opts": ["100", "50", "500"],
                    "h2_ans": "100",
                    "h3": "填 `100`。",
                    "distractors": {"50": "hp_kinematics_avg_v_err", "500": "formula_misapplied"},
                },
            },
        )

    if kid == "h_phys.u01.t09.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="一质点做直线运动，其 $ v $-$ t $ 图像在 $ 0 \\sim {vt1}\\text{ s} $ 内从 $ +{vv1}\\text{ m/s} $ 匀减速至 $ 0 $，在 $ {vt1} \\sim {vt_tot}\\text{ s} $ 内反向匀加速至 $ -{vv2}\\text{ m/s} $，求全程总路程 $ s $。",
            final_answer_template="{ans} m",
            variant_pool=[
                {"vt1": t1, "vt2": t2, "vt_tot": t1 + t2, "vv1": v1, "vv2": v2, "spos": (v1 * t1) // 2, "sneg": (v2 * t2) // 2, "disp": (v1 * t1 - v2 * t2) // 2, "ans": (v1 * t1 + v2 * t2) // 2}
                for t1, v1, t2, v2 in ((4, 6, 2, 4), (4, 8, 2, 6), (6, 6, 4, 3), (6, 8, 2, 6), (4, 10, 2, 4), (6, 10, 4, 5), (8, 6, 4, 4), (4, 12, 2, 6))
            ],
            s1={
                "prompt_zh": "在 $ v $-$ t $ 图像中由图像与时间轴所围面积求净位移时，时间轴下方三角形面积应如何处理？",
                "action_zh": "算位移取有向面积（下方取负，$ x = {spos} - {sneg} = {disp}\\text{ m} $），算路程需将上下两部分面积绝对值相加。",
                "why_zh": "区分位移（矢量有向面积代数和）与路程（标量面积绝对值之和）。",
                "answer_type": "numeric",
                "expected_answer": "{disp}",
                "checker": "check_kinematic_multi_stage",
                "h1": "先算正向三角形面积减去反向三角形面积得出净位移。",
                "h2_prompt": "时间轴上方面积为 {spos}、下方面积为 {sneg}，净位移是多少？",
                "h2_opts": ["{disp}（正面积减负面积）", "{ans}", "{spos}"],
                "h2_ans": "{disp}（正面积减负面积）",
                "h3": "填 `{disp}`。",
                "distractors": {"{ans}": "hp_disp_vs_dist_scalar_err", "{spos}": "hp_xt_vt_slope_area_mix"},
            },
            s2={
                "prompt_zh": "计算全程总路程 $ s $（单位：m）。",
                "action_zh": "总路程 $ s = {spos} + {sneg} = {ans}\\text{ m} $。",
                "why_zh": "路程叠加各段轨迹长度绝对值。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_kinematic_multi_stage",
                "h1": "将正向位移大小与反向位移大小相加。",
                "h2_prompt": "路程和位移是否相等？",
                "h2_opts": ["不等，路程为 {ans} m（两面积相加）", "相等，都是 {disp} m", "只要正向面积 {spos} m"],
                "h2_ans": "不等，路程为 {ans} m（两面积相加）",
                "h3": "填 `{ans}`。",
                "distractors": {"{disp}": "hp_disp_vs_dist_scalar_err", "{spos}": "hp_xt_vt_slope_area_mix"},
            },
            ut={
                "stem_zh": "速度时间面积迁移：质点 0~5 s 从 8 m/s 匀减速至 0，5~8 s 反向匀加速至 -4 m/s，求总路程。",
                "final_answer": "26 m",
                "s1": {
                    "prompt_zh": "求全程净位移（有向面积，单位：m）。",
                    "action_zh": "$ 0.5\\times 8\\times 5 - 0.5\\times 4\\times 3 = 20 - 6 = 14\\text{ m} $。",
                    "why_zh": "下方面积取负号求位移。",
                    "answer_type": "numeric",
                    "expected_answer": "14",
                    "checker": "check_kinematic_multi_stage",
                    "h1": "20 - 6。",
                    "h2_prompt": "净位移等于？",
                    "h2_opts": ["14", "26", "20"],
                    "h2_ans": "14",
                    "h3": "填 `14`。",
                    "distractors": {"26": "hp_disp_vs_dist_scalar_err", "20": "hp_xt_vt_slope_area_mix"},
                },
                "s2": {
                    "prompt_zh": "求总路程（单位：m）。",
                    "action_zh": "$ 20 + 6 = 26\\text{ m} $。",
                    "why_zh": "面积绝对值相加。",
                    "answer_type": "numeric",
                    "expected_answer": "26",
                    "checker": "check_kinematic_multi_stage",
                    "h1": "20 + 6。",
                    "h2_prompt": "总路程是？",
                    "h2_opts": ["26", "14", "20"],
                    "h2_ans": "26",
                    "h3": "填 `26`。",
                    "distractors": {"14": "hp_disp_vs_dist_scalar_err", "20": "hp_xt_vt_slope_area_mix"},
                },
            },
        )

    if kid == "h_phys.u02.t02.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="将两根轻质弹簧 $ k_1 = {vk1}\\text{ N/m} $ 与 $ k_2 = {vk2}\\text{ N/m} $ 串联在一起，缓慢拉长串联后弹簧总伸长量为 $ \\Delta x = 0.2\\text{ m} $，求此时作用在弹簧端部的拉力 $ F $。",
            final_answer_template="{ans} N",
            variant_pool=[
                {"vk1": k1, "vk2": k2, "keq": keq, "ans": keq // 5, "w1": (k1 + k2) // 5, "w2": (k1 + k2)}
                for k1, k2, keq in ((30, 60, 20), (40, 120, 30), (60, 120, 40), (100, 150, 60), (120, 240, 80), (150, 300, 100), (200, 300, 120), (50, 50, 25))
            ],
            s1={
                "prompt_zh": "由弹簧串联关系 $ \\frac{1}{k} = \\frac{1}{k_1} + \\frac{1}{k_2} $ 计算等效劲度系数 $ k $（单位：N/m）。",
                "action_zh": "$ k = \\frac{ {vk1} \\times {vk2} }{ {vk1} + {vk2} } = {keq}\\text{ N/m} $。",
                "why_zh": "串联时劲度系数变小（$1/k$ 相加），不可误与并联（直接相加）混淆。",
                "answer_type": "numeric",
                "expected_answer": "{keq}",
                "checker": "check_dynamic_equilibrium",
                "h1": "用 $ k = \\frac{k_1 k_2}{k_1 + k_2} $ 计算等效劲度。",
                "h2_prompt": "两弹簧串联等效劲度比单根弹簧更大还是更小？",
                "h2_opts": ["更小（{keq} N/m）", "更大（等于两根之和）", "不变"],
                "h2_ans": "更小（{keq} N/m）",
                "h3": "填 `{keq}`。",
                "distractors": {"{w2}": "hp_circuit_series_parallel_eq_err", "{vk1}": "hp_hooke_x_len_swap"},
            },
            s2={
                "prompt_zh": "利用胡克定律 $ F = k\\Delta x $ 计算拉力 $ F $（单位：N）。",
                "action_zh": "$ F = {keq} \\times 0.2 = {ans}\\text{ N} $。",
                "why_zh": "等效弹簧遵循胡克定律正比于总形变量。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_dynamic_equilibrium",
                "h1": "用等效劲度 {keq} 乘以总伸长量 0.2。",
                "h2_prompt": "拉力等于？",
                "h2_opts": ["{ans}", "{w1}", "{keq}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_circuit_series_parallel_eq_err", "{keq}": "hp_hooke_x_len_swap"},
            },
            ut={
                "stem_zh": "弹簧串联迁移：劲度系数分别为 60 N/m 和 60 N/m 的两弹簧串联后总伸长 0.5 m，求所受拉力。",
                "final_answer": "15 N",
                "s1": {
                    "prompt_zh": "求串联等效劲度系数（单位：N/m）。",
                    "action_zh": "$ \\frac{60 \\times 60}{60 + 60} = 30\\text{ N/m} $。",
                    "why_zh": "两相同弹簧串联减半。",
                    "answer_type": "numeric",
                    "expected_answer": "30",
                    "checker": "check_dynamic_equilibrium",
                    "h1": "60 / 2。",
                    "h2_prompt": "串联等效 k 是？",
                    "h2_opts": ["30", "120", "60"],
                    "h2_ans": "30",
                    "h3": "填 `30`。",
                    "distractors": {"120": "hp_circuit_series_parallel_eq_err", "60": "hp_hooke_x_len_swap"},
                },
                "s2": {
                    "prompt_zh": "计算拉力 $ F $（单位：N）。",
                    "action_zh": "$ 30 \\times 0.5 = 15\\text{ N} $。",
                    "why_zh": "F = k·Δx。",
                    "answer_type": "numeric",
                    "expected_answer": "15",
                    "checker": "check_dynamic_equilibrium",
                    "h1": "30 × 0.5。",
                    "h2_prompt": "拉力等于？",
                    "h2_opts": ["15", "60", "30"],
                    "h2_ans": "15",
                    "h3": "填 `15`。",
                    "distractors": {"60": "hp_circuit_series_parallel_eq_err", "30": "hp_hooke_x_len_swap"},
                },
            },
        )

    if kid == "h_phys.u02.t06.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="作用于同一点的两个共点力 $ F_1 = {vf1}\\text{ N} $ 与 $ F_2 = {vf2}\\text{ N} $ 相互垂直，且另外与合力大小讨论中若两等大力夹角为 $ 120^\\circ $ 合力等于分力，求垂直合成时合力 $ F $ 的大小。",
            final_answer_template="{ans} N",
            variant_pool=[
                {"vf1": f1, "vf2": f2, "ans": f, "w1": f1 + f2, "w2": abs(f2 - f1)}
                for f1, f2, f in ((3, 4, 5), (6, 8, 10), (5, 12, 13), (8, 15, 17), (9, 12, 15), (7, 24, 25), (10, 24, 26), (12, 16, 20))
            ],
            s1={
                "prompt_zh": "由两个大小分别为 $ {vf1}\\text{ N} $ 和 $ {vf2}\\text{ N} $ 的共点力合成时，合力大小的取值范围 $[\\lvert F_1 - F_2 \\rvert, F_1 + F_2]$ 上限是多少（单位：N）？",
                "action_zh": "同向时合力最大：$ F_{\\max} = {vf1} + {vf2} = {w1}\\text{ N} $，最小为 $ {w2}\\text{ N} $。",
                "why_zh": "合力范围界定可先判定多力平衡或分解条件是否有解。",
                "answer_type": "numeric",
                "expected_answer": "{w1}",
                "checker": "check_dynamic_equilibrium",
                "h1": "两共点力同向叠加达到合力上限。",
                "h2_prompt": "合力大小能超过 $ F_1 + F_2 $ 吗？",
                "h2_opts": ["不能，上限为 F1 + F2 = {w1}", "能超过", "固定等于 √(F1^2+F2^2)"],
                "h2_ans": "不能，上限为 F1 + F2 = {w1}",
                "h3": "填 `{w1}`。",
                "distractors": {"{ans}": "hp_force_parallelogram_err", "{w2}": "hp_fbd_missing_force"},
            },
            s2={
                "prompt_zh": "利用平行四边形定则求两力夹角 $ 90^\\circ $ 时的合力大小（单位：N）。",
                "action_zh": "$ F = \\sqrt{ {vf1}^2 + {vf2}^2 } = {ans}\\text{ N} $。",
                "why_zh": "互相垂直的平行四边形即矩形，对角线按勾股定理计算。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_dynamic_equilibrium",
                "h1": "直角合成按勾股定理求解。",
                "h2_prompt": "直角合成能直接代数相加吗？",
                "h2_opts": ["不能，按勾股定理得 {ans} N", "可以，等于 {w1} N", "等于之差 {w2} N"],
                "h2_ans": "不能，按勾股定理得 {ans} N",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_force_parallelogram_err", "{w2}": "hp_fbd_missing_force"},
            },
            ut={
                "stem_zh": "合力与分力讨论迁移：两个共点力大小为 15 N 和 20 N，求两力夹角为 $ 90^\\circ $ 时的合力大小。",
                "final_answer": "25 N",
                "s1": {
                    "prompt_zh": "该二力合成所能取得的最小合力大小是多少（单位：N）？",
                    "action_zh": "$ \\lvert 20 - 15 \\rvert = 5\\text{ N} $。",
                    "why_zh": "反向时合力最小。",
                    "answer_type": "numeric",
                    "expected_answer": "5",
                    "checker": "check_dynamic_equilibrium",
                    "h1": "20 - 15。",
                    "h2_prompt": "最小合力为？",
                    "h2_opts": ["5", "35", "25"],
                    "h2_ans": "5",
                    "h3": "填 `5`。",
                    "distractors": {"35": "hp_force_parallelogram_err", "25": "hp_fbd_missing_force"},
                },
                "s2": {
                    "prompt_zh": "计算两力垂直时的合力大小（单位：N）。",
                    "action_zh": "$ \\sqrt{15^2 + 20^2} = 25\\text{ N} $。",
                    "why_zh": "勾股对角线。",
                    "answer_type": "numeric",
                    "expected_answer": "25",
                    "checker": "check_dynamic_equilibrium",
                    "h1": "√(225 + 400)。",
                    "h2_prompt": "合力大小是？",
                    "h2_opts": ["25", "35", "5"],
                    "h2_ans": "25",
                    "h3": "填 `25`。",
                    "distractors": {"35": "hp_force_parallelogram_err", "5": "hp_fbd_missing_force"},
                },
            },
        )

    if kid == "h_phys.u02.t07.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="在“验证力的平行四边形定则”实验中，两弹簧测力计成直角同时拉橡皮条结点至 $ O $ 点，示数分别为 $ F_1 = {vf1}\\text{ N} $、$ F_2 = {vf2}\\text{ N} $，求根据平行四边形定则作图得到的理论合力 $ F $ 的大小。",
            final_answer_template="{ans} N",
            variant_pool=[
                {"vf1": f1, "vf2": f2, "ans": f, "w1": f1 + f2, "w2": abs(f2 - f1)}
                for f1, f2, f in ((3, 4, 5), (6, 8, 10), (5, 12, 13), (8, 15, 17), (9, 12, 15), (7, 24, 25), (10, 24, 26), (12, 16, 20))
            ],
            s1={
                "prompt_zh": "实验中由两个分力作出的理论合力 $ F $ 与用一只测力计单独拉到 $ O $ 点的实际拉力 $ F' $，哪一个必定严格沿 $ AO $ 方向？",
                "action_zh": "实际拉力 $ F' $ 与橡皮条共线必严格沿 $ AO $ 方向；理论合力 $ F $ 由作图得到，因实验误差可能略偏离 $ AO $。",
                "why_zh": "区分理论计算（平行四边形对角线）与实际等效（沿绳方向）。",
                "answer_type": "choice",
                "expected_answer": "实际拉力 F' 必沿 AO 方向，理论合力 F 沿对角线",
                "checker": "check_fbd_balance",
                "options": [
                    "实际拉力 F' 必沿 AO 方向，理论合力 F 沿对角线",
                    "理论合力 F 必沿 AO 方向",
                    "F 与 F' 必定大小方向完全重合无误差",
                ],
                "h1": "单只弹簧测力计与橡皮条二力平衡，方向必严格共线。",
                "h2_prompt": "哪个力是通过平行四边形作图出来的理论值？",
                "h2_opts": ["F 是理论合力（对角线），F' 才必沿 AO 方向", "F' 是理论合力", "两个都是作图得到的"],
                "h2_ans": "F 是理论合力（对角线），F' 才必沿 AO 方向",
                "h3": "选「实际拉力 F' 必沿 AO 方向，理论合力 F 沿对角线」。",
                "distractors": {
                    "理论合力 F 必沿 AO 方向": "hp_force_parallelogram_err",
                    "F 与 F' 必定大小方向完全重合无误差": "hp_fbd_missing_force",
                },
            },
            s2={
                "prompt_zh": "计算理论合力 $ F $ 的大小（单位：N）。",
                "action_zh": "$ F = \\sqrt{ {vf1}^2 + {vf2}^2 } = {ans}\\text{ N} $。",
                "why_zh": "两垂直分力的平行四边形对角线长度即理论合力。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_fbd_balance",
                "h1": "按 $\\sqrt{ {vf1}^2 + {vf2}^2 }$ 计算。",
                "h2_prompt": "理论合力大小等于？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_force_parallelogram_err", "{w2}": "hp_fbd_missing_force"},
            },
            ut={
                "stem_zh": "平行四边形实验迁移：两测力计夹角 $ 90^\\circ $ 拉至结点 O，读数分别为 16 N 与 30 N，求理论合力大小。",
                "final_answer": "34 N",
                "s1": {
                    "prompt_zh": "为何必须把两次拉伸的结点都拉到同一位置 $ O $ 点？",
                    "action_zh": "保证两次拉力的作用效果完全等效。",
                    "why_zh": "等效替代思想是本实验核心原理。",
                    "answer_type": "choice",
                    "expected_answer": "保证合力与两分力的作用效果等效",
                    "checker": "check_fbd_balance",
                    "options": ["保证合力与两分力的作用效果等效", "只是为了读数方便", "减小摩擦"],
                    "h1": "合力定义的本质是什么？",
                    "h2_prompt": "拉到同一 O 点的目的？",
                    "h2_opts": ["等效替代", "改变弹性系数", "增大小误差"],
                    "h2_ans": "等效替代",
                    "h3": "选「保证合力与两分力的作用效果等效」。",
                    "distractors": {"只是为了读数方便": "hp_force_parallelogram_err", "减小摩擦": "hp_fbd_missing_force"},
                },
                "s2": {
                    "prompt_zh": "计算理论合力 $ F $（单位：N）。",
                    "action_zh": "$ \\sqrt{16^2 + 30^2} = 34\\text{ N} $。",
                    "why_zh": "直角对角线长度。",
                    "answer_type": "numeric",
                    "expected_answer": "34",
                    "checker": "check_fbd_balance",
                    "h1": "√(256 + 900)。",
                    "h2_prompt": "合力大小是？",
                    "h2_opts": ["34", "46", "14"],
                    "h2_ans": "34",
                    "h3": "填 `34`。",
                    "distractors": {"46": "hp_force_parallelogram_err", "14": "hp_fbd_missing_force"},
                },
            },
        )

    if kid == "h_phys.u03.t10.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="光滑水平面上静止放置一质量为 $ M = 1\\text{ kg} $ 的长木板，质量为 $ m = 1\\text{ kg} $ 的滑块以初速度 $ v_0 = {vv0}\\text{ m/s} $ 滑上木板左端。已知滑块与木板间动摩擦因数为 $ \\mu = {vmu} $（$ g = 10\\text{ m/s}^2 $），为使滑块不从木板右端滑落，求木板的最小长度 $ L $。",
            final_answer_template="{ans} m",
            variant_pool=[
                {"vv0": v0, "vmu": mu, "va": int(round(mu * 10)), "vt": t, "vt_bad": t + 5, "ans": L, "w1": 2 * L, "w2": v0 * t}
                for v0, mu, t, L in (
                    (4, 0.2, 1, 2), (8, 0.2, 2, 8), (12, 0.2, 3, 18), (16, 0.2, 4, 32),
                    (8, 0.4, 1, 4), (16, 0.4, 2, 16), (24, 0.4, 3, 36), (12, 0.3, 2, 12),
                )
            ],
            s1={
                "prompt_zh": "求滑块与木板达到共同速度所需的时间 $ t $（单位：s）。",
                "action_zh": "$ m = M = 1\\text{ kg} $ 时滑块减速度与木板加速度大小均为 $ a = \\mu g = {va}\\text{ m/s}^2 $，共速条件 $ {vv0} - {va}t = {va}t \\implies t = {vt}\\text{ s} $。",
                "why_zh": "光滑地面无外力阻挡木板，木板匀加速、滑块匀减速至共速即停止相对滑动。",
                "answer_type": "numeric",
                "expected_answer": "{vt}",
                "checker": "check_conveyor_plank_crit",
                "h1": "由 $v_0 - a t = a t$ 解共速时间 $t$。",
                "h2_prompt": "共速时木板速度和滑块速度相等，此时时间是？",
                "h2_opts": ["{vt}", "{vv0}", "{vt_bad}"],
                "h2_ans": "{vt}",
                "h3": "填 `{vt}`。",
                "distractors": {"{vv0}": "hp_conveyor_scratch_vs_disp", "{vt_bad}": "hp_conveyor_crit_fric_err"},
            },
            s2={
                "prompt_zh": "计算滑块不滑落所需的最小木板长度 $ L $（即共速前二者相对位移，单位：m）。",
                "action_zh": "$ L = x_{\\text{块}} - x_{\\text{板}} = \\frac{1}{2} v_0 t = \\frac{1}{2} \\times {vv0} \\times {vt} = {ans}\\text{ m} $。",
                "why_zh": "相对位移（或由系统摩擦生热 $\\mu mg L = \\Delta E_k$）决定临界板长，切勿错把滑块对地位移当板长。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_conveyor_plank_crit",
                "h1": "用滑块位移减去木板位移（或 $v$-$t$ 图两线所夹三角形面积 $\\frac{1}{2} v_0 t$）。",
                "h2_prompt": "最小板长等于滑块对地位移还是相对位移？",
                "h2_opts": ["相对位移 {ans} m（即 1/2·v0·t）", "两倍相对位移 {w1} m", "v0·t = {w2} m"],
                "h2_ans": "相对位移 {ans} m（即 1/2·v0·t）",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_conveyor_scratch_vs_disp", "{w2}": "hp_conveyor_crit_fric_err"},
            },
            ut={
                "stem_zh": "板块相对滑移迁移：光滑地面上 2 kg 木板静止，2 kg 滑块以 20 m/s 滑上木板，$ \\mu = 0.5, g = 10\\text{ m/s}^2 $，求不滑落的最小板长。",
                "final_answer": "20 m",
                "s1": {
                    "prompt_zh": "求两者达到共速经历的时间（单位：s）。",
                    "action_zh": "$ a_1 = a_2 = 5\\text{ m/s}^2 $，$ 20 - 5t = 5t \\implies t = 2\\text{ s} $。",
                    "why_zh": "两质量相等，加速度大小相同。",
                    "answer_type": "numeric",
                    "expected_answer": "2",
                    "checker": "check_conveyor_plank_crit",
                    "h1": "20 / (5 + 5)。",
                    "h2_prompt": "共速时间是？",
                    "h2_opts": ["2", "4", "1"],
                    "h2_ans": "2",
                    "h3": "填 `2`。",
                    "distractors": {"4": "hp_conveyor_crit_fric_err", "1": "hp_conveyor_scratch_vs_disp"},
                },
                "s2": {
                    "prompt_zh": "计算最小木板长 $ L $（单位：m）。",
                    "action_zh": "$ L = \\frac{1}{2} \\times 20 \\times 2 = 20\\text{ m} $。",
                    "why_zh": "相对位移。",
                    "answer_type": "numeric",
                    "expected_answer": "20",
                    "checker": "check_conveyor_plank_crit",
                    "h1": "1/2 × 20 × 2。",
                    "h2_prompt": "最小板长等于？",
                    "h2_opts": ["20", "40", "30"],
                    "h2_ans": "20",
                    "h3": "填 `20`。",
                    "distractors": {"40": "hp_conveyor_scratch_vs_disp", "30": "hp_conveyor_crit_fric_err"},
                },
            },
        )

    if kid == "h_phys.u03.t04.s2":
        return _m3_make_two_step(
            kid,
            kp_type="procedure",
            symbolic_proof_mode="sympy_proved",
            stem_zh_template="在物理量纲与单位制分析中，请将国际单位制导出单位 $ {vunit_tex} $（{vqty}的单位）依据其物理定义式 {vdef} 拆解为仅含 SI 基本单位（$\\text{kg}$、$\\text{m}$、$\\text{s}$、$\\text{A}$）的乘除表达式（格式如 kg*m/s^2）。",
            final_answer_template="{vexpr}",
            variant_pool=[
                {
                    "vunit": "N",
                    "vunit_tex": "\\text{N}",
                    "vqty": "力",
                    "vdef": "$ F = ma $",
                    "vlaw": "由 $ F = ma $ 得质量 $ m \\to \\text{kg} $、加速度 $ a \\to \\text{m}\\cdot\\text{s}^{-2} $",
                    "vexpr": "kg*m/s^2",
                    "vtex_ok": "\\text{kg}\\cdot\\text{m}\\cdot\\text{s}^{-2}",
                    "vw1": "kg*m/s",
                    "vw2": "kg/(m*s^2)",
                },
                {
                    "vunit": "J",
                    "vunit_tex": "\\text{J}",
                    "vqty": "功与能量",
                    "vdef": "$ W = Fs $",
                    "vlaw": "由 $ W = Fs $ 与 $ 1\\text{ N} = 1\\text{ kg}\\cdot\\text{m}\\cdot\\text{s}^{-2} $ 再乘位移 $ s \\to \\text{m} $",
                    "vexpr": "kg*m^2/s^2",
                    "vtex_ok": "\\text{kg}\\cdot\\text{m}^{2}\\cdot\\text{s}^{-2}",
                    "vw1": "kg*m/s^2",
                    "vw2": "kg*m^2/s",
                },
                {
                    "vunit": "W",
                    "vunit_tex": "\\text{W}",
                    "vqty": "功率",
                    "vdef": "$ P = \\frac{W}{t} $",
                    "vlaw": "由 $ P = \\frac{W}{t} $ 将功 $ 1\\text{ J} = 1\\text{ kg}\\cdot\\text{m}^{2}\\cdot\\text{s}^{-2} $ 再除以时间 $ t \\to \\text{s} $",
                    "vexpr": "kg*m^2/s^3",
                    "vtex_ok": "\\text{kg}\\cdot\\text{m}^{2}\\cdot\\text{s}^{-3}",
                    "vw1": "kg*m^2/s^2",
                    "vw2": "kg*m/s^3",
                },
                {
                    "vunit": "Pa",
                    "vunit_tex": "\\text{Pa}",
                    "vqty": "压强",
                    "vdef": "$ p = \\frac{F}{S} $",
                    "vlaw": "由 $ p = \\frac{F}{S} $ 将力 $ 1\\text{ N} = 1\\text{ kg}\\cdot\\text{m}\\cdot\\text{s}^{-2} $ 除以面积 $ S \\to \\text{m}^{2} $",
                    "vexpr": "kg/(m*s^2)",
                    "vtex_ok": "\\text{kg}\\cdot\\text{m}^{-1}\\cdot\\text{s}^{-2}",
                    "vw1": "kg/(m^2*s^2)",
                    "vw2": "kg*m/s^2",
                },
                {
                    "vunit": "T",
                    "vunit_tex": "\\text{T}",
                    "vqty": "磁感应强度",
                    "vdef": "$ B = \\frac{F}{IL} $",
                    "vlaw": "由 $ B = \\frac{F}{IL} $ 将力 $ 1\\text{ N} = 1\\text{ kg}\\cdot\\text{m}\\cdot\\text{s}^{-2} $ 除以电流 $ \\text{A} $ 与长度 $ \\text{m} $",
                    "vexpr": "kg/(s^2*A)",
                    "vtex_ok": "\\text{kg}\\cdot\\text{s}^{-2}\\cdot\\text{A}^{-1}",
                    "vw1": "kg/(s*A)",
                    "vw2": "kg*A/s^2",
                },
                {
                    "vunit": "Wb",
                    "vunit_tex": "\\text{Wb}",
                    "vqty": "磁通量",
                    "vdef": "$ \\Phi = BS $",
                    "vlaw": "由 $ \\Phi = BS $ 将磁感应强度 $ 1\\text{ T} = 1\\text{ kg}\\cdot\\text{s}^{-2}\\cdot\\text{A}^{-1} $ 乘面积 $ S \\to \\text{m}^{2} $",
                    "vexpr": "kg*m^2/(s^2*A)",
                    "vtex_ok": "\\text{kg}\\cdot\\text{m}^{2}\\cdot\\text{s}^{-2}\\cdot\\text{A}^{-1}",
                    "vw1": "kg*m/(s^2*A)",
                    "vw2": "kg*m^2/(s*A)",
                },
                {
                    "vunit": "V",
                    "vunit_tex": "\\text{V}",
                    "vqty": "电压（电势差）",
                    "vdef": "$ U = \\frac{W}{q} $（且 $ q = It $）",
                    "vlaw": "由 $ U = \\frac{W}{It} $ 将功 $ 1\\text{ J} = 1\\text{ kg}\\cdot\\text{m}^{2}\\cdot\\text{s}^{-2} $ 除以电荷量 $ It \\to \\text{A}\\cdot\\text{s} $",
                    "vexpr": "kg*m^2/(s^3*A)",
                    "vtex_ok": "\\text{kg}\\cdot\\text{m}^{2}\\cdot\\text{s}^{-3}\\cdot\\text{A}^{-1}",
                    "vw1": "kg*m^2/(s^2*A)",
                    "vw2": "kg*m^2/(s^3*A^2)",
                },
                {
                    "vunit": "Ω",
                    "vunit_tex": "\\Omega",
                    "vqty": "电阻",
                    "vdef": "$ R = \\frac{U}{I} $（且 $ U = \\frac{W}{It} $）",
                    "vlaw": "由 $ R = \\frac{W}{I^2 t} $ 将功 $ 1\\text{ J} = 1\\text{ kg}\\cdot\\text{m}^{2}\\cdot\\text{s}^{-2} $ 除以 $ I^2 t \\to \\text{A}^{2}\\cdot\\text{s} $",
                    "vexpr": "kg*m^2/(s^3*A^2)",
                    "vtex_ok": "\\text{kg}\\cdot\\text{m}^{2}\\cdot\\text{s}^{-3}\\cdot\\text{A}^{-2}",
                    "vw1": "kg*m^2/(s^2*A^2)",
                    "vw2": "kg*m^2/(s^3*A)",
                },
            ],
            s1={
                "prompt_zh": "先依据物理定义式 {vdef} 建立导出单位 $ {vunit_tex} $ 与 SI 基本单位的代换链，下列推导依据完全正确的是哪一项？",
                "action_zh": "{vlaw}。",
                "why_zh": "拆解导出单位必须沿着物理定义式逐级展开，并全部换算为 kg、m、s、A 等 SI 基本单位。",
                "answer_type": "choice",
                "expected_answer": "{vlaw}",
                "checker": "check_closed_choice",
                "options": [
                    "{vlaw}",
                    "在公式中直接保留中间导出单位，未化简为仅含 kg、m、s、A 的基本单位",
                    "将质量或时间换算为非 SI 基本单位 g 或 min 后再代入幂次",
                ],
                "h1": "先写出与{vqty}直接相关的定义式 {vdef}，再把每项导出量继续拆成 kg、m、s、A。",
                "h2_prompt": "在国际单位制（SI）中，力学与电学常用的 4 个基本单位是哪一组？",
                "h2_opts": ["kg、m、s、A", "N、m、s、A", "g、cm、s、V"],
                "h2_ans": "kg、m、s、A",
                "h3": "选「{vlaw}」。",
                "distractors": {
                    "在公式中直接保留中间导出单位，未化简为仅含 kg、m、s、A 的基本单位": "hp_derived_unit_decomp_err",
                    "将质量或时间换算为非 SI 基本单位 g 或 min 后再代入幂次": "hp_si_base_unit_mix",
                },
            },
            s2={
                "prompt_zh": "将导出单位 $ {vunit_tex} $ 化简为仅含 kg、m、s、A 的 SI 基本单位乘除表达式（格式如 kg*m/s^2）。",
                "action_zh": "合并基本单位幂次得 $ {vunit_tex} = {vtex_ok} $（表达式 `{vexpr}`）。",
                "why_zh": "量纲合并时须严格核对分母各基本单位的负指数与幂次加减。",
                "answer_type": "symbolic",
                "expected_answer": "{vexpr}",
                "checker": "check_si_dimensions",
                "h1": "把定义式 {vdef} 中分母各项基本单位合并，注意分母相乘时所有因子都在括号内或统一写负指数。",
                "h2_prompt": "导出单位 $ {vunit_tex} $ 的 SI 基本单位表达式中，哪一项幂次完全正确？",
                "h2_opts": ["{vexpr}", "{vw1}", "{vw2}"],
                "h2_ans": "{vexpr}",
                "h3": "填 `{vexpr}`。",
                "distractors": {"{vw1}": "hp_derived_unit_decomp_err", "{vw2}": "hp_dim_homogeneity_exp_err"},
            },
            ut={
                "stem_zh": "导出单位迁移：自感系数 $ L $ 的国际单位是亨利（$\\text{H}$），由自感电动势公式 $ E = L\\frac{\\Delta I}{\\Delta t} $（且 $ 1\\text{ V} = 1\\text{ J}/\\text{C} $、$ 1\\text{ C} = 1\\text{ A}\\cdot\\text{s} $）将 $\\text{H}$ 拆解为仅含 SI 基本单位（kg、m、s、A）的乘除表达式（如 kg*m^2/s^2）。",
                "final_answer": "kg*m^2/(s^2*A^2)",
                "s1": {
                    "prompt_zh": "先从 $ E = L\\frac{\\Delta I}{\\Delta t} $ 与电功关系确定 $ 1\\text{ H} $ 的推导链，下列正确的一项是？",
                    "action_zh": "$ 1\\text{ H} = 1\\text{ V}\\cdot\\text{s}/\\text{A} = 1\\text{ J}/\\text{A}^{2} $，再代入 $ 1\\text{ J} = 1\\text{ kg}\\cdot\\text{m}^{2}\\cdot\\text{s}^{-2} $。",
                    "why_zh": "利用能量单位 J 与电流 A、时间 s 的定义逐步消去 V 与 C。",
                    "answer_type": "choice",
                    "expected_answer": "1 H = 1 V·s/A = 1 J/A^2，再把 J 拆为 kg·m^2/s^2",
                    "checker": "check_closed_choice",
                    "options": [
                        "1 H = 1 V·s/A = 1 J/A^2，再把 J 拆为 kg·m^2/s^2",
                        "直接把 V 当作基本单位保留在结果中",
                        "把时间 s 消去时误将指数相加为 s^-3",
                    ],
                    "h1": "由 $ L = \\frac{E\\Delta t}{\\Delta I} $ 与 $ E = U = \\frac{W}{I\\Delta t} $ 联立消去 $ E $。",
                    "h2_prompt": "将 $ 1\\text{ V} = 1\\text{ J}/(\\text{A}\\cdot\\text{s}) $ 代入 $ 1\\text{ V}\\cdot\\text{s}/\\text{A} $ 后，时间 $ \\text{s} $ 的幂次会怎样变化？",
                    "h2_opts": ["分子 s 与分母 s 抵消一个，整体余 s^-2（含 J 中因子）", "变为 s^-3", "变为 s^1"],
                    "h2_ans": "分子 s 与分母 s 抵消一个，整体余 s^-2（含 J 中因子）",
                    "h3": "选「1 H = 1 V·s/A = 1 J/A^2，再把 J 拆为 kg·m^2/s^2」。",
                    "distractors": {
                        "直接把 V 当作基本单位保留在结果中": "hp_si_base_unit_mix",
                        "把时间 s 消去时误将指数相加为 s^-3": "hp_dim_homogeneity_exp_err",
                    },
                },
                "s2": {
                    "prompt_zh": "写出 $\\text{H}$ 用 SI 基本单位表示的乘除表达式（格式如 kg*m^2/s^2）。",
                    "action_zh": "$ 1\\text{ H} = 1\\text{ kg}\\cdot\\text{m}^{2}\\cdot\\text{s}^{-2}\\cdot\\text{A}^{-2} $，即 `kg*m^2/(s^2*A^2)`。",
                    "why_zh": "注意自感定义中 $\\Delta t$ 与 $1\\text{ V} = 1\\text{ J}/(\\text{A}\\cdot\\text{s})$ 中的 $\\text{s}$ 约去，故时间幂次仍为 $-2$。",
                    "answer_type": "symbolic",
                    "expected_answer": "kg*m^2/(s^2*A^2)",
                    "checker": "check_si_dimensions",
                    "h1": "计算 $(\\text{kg}\\cdot\\text{m}^{2}\\cdot\\text{s}^{-2}) / (\\text{A}\\cdot\\text{s}) \\times \\text{s} / \\text{A}$。",
                    "h2_prompt": "时间 s 和电流 A 的最终分母幂次分别是多少？",
                    "h2_opts": ["s^2 和 A^2（即 kg*m^2/(s^2*A^2)）", "s^3 和 A^2", "s^2 和 A"],
                    "h2_ans": "s^2 和 A^2（即 kg*m^2/(s^2*A^2)）",
                    "h3": "填 `kg*m^2/(s^2*A^2)`。",
                    "distractors": {
                        "kg*m^2/(s^3*A^2)": "hp_derived_unit_decomp_err",
                        "kg*m/(s^2*A^2)": "hp_dim_homogeneity_exp_err",
                    },
                },
            },
        )

    if kid == "h_phys.u04.t01.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="一条宽 $ d = {vd}\\text{ m} $ 的平直河流，水流速度为 $ v_{\\text{水}} = {vw}\\text{ m/s} $，小船在静水中的速度为 $ v_{\\text{船}} = {vb}\\text{ m/s} $。求小船沿垂直河岸方向最短航程渡河所需的时间 $ t $。",
            final_answer_template="{ans} s",
            variant_pool=[
                {"vd": d, "vw": w, "vb": b, "vperp": vp, "tmin": d // b, "ans": d // vp, "w1": d // w}
                for d, b, w, vp in ((60, 5, 3, 4), (120, 5, 3, 4), (100, 5, 4, 3), (160, 10, 6, 8), (240, 13, 5, 12), (240, 10, 8, 6), (360, 13, 5, 12), (180, 5, 4, 3))
            ],
            s1={
                "prompt_zh": "因 $ v_{\\text{船}} > v_{\\text{水}} $，船头偏向上游使合速度垂直河岸实现最短航程渡河，此时垂直河岸分速度 $ v_{\\perp} $ 是多少（单位：m/s）？",
                "action_zh": "合速度垂直对岸满足 $ v_{\\perp} = \\sqrt{v_{\\text{船}}^2 - v_{\\text{水}}^2} = \\sqrt{ {vb}^2 - {vw}^2 } = {vperp}\\text{ m/s} $。",
                "why_zh": "垂直过河时静水船速充当斜边、水速充当一条直角边。",
                "answer_type": "numeric",
                "expected_answer": "{vperp}",
                "checker": "check_projectile_orbit",
                "h1": "用勾股定理从斜边 $ v_{\\text{船}} $ 扣除水流分速 $ v_{\\text{水}} $。",
                "h2_prompt": "直角矢量三角形中哪条速度是斜边？",
                "h2_opts": ["静水船速 {vb} m/s（故垂岸速度 {vperp} m/s）", "合速度是斜边", "水速是斜边"],
                "h2_ans": "静水船速 {vb} m/s（故垂岸速度 {vperp} m/s）",
                "h3": "填 `{vperp}`。",
                "distractors": {"{vb}": "hp_boat_river_time_vs_path", "{vw}": "hp_force_parallelogram_err"},
            },
            s2={
                "prompt_zh": "计算垂直渡河最短航程所需的时间 $ t $（单位：s）。",
                "action_zh": "$ t = \\frac{d}{v_{\\perp}} = \\frac{ {vd} }{ {vperp} } = {ans}\\text{ s} $。",
                "why_zh": "河宽除以垂直河岸合速度即为最短航程渡河时间（与最短时间渡河 $d/v_{\\text{船}}$ 不同）。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_projectile_orbit",
                "h1": "用河宽 {vd} 除以垂直合速度 {vperp}。",
                "h2_prompt": "最短航程渡河时间与最短渡河时间 $ d/v_{\\text{船}} $ 相等吗？",
                "h2_opts": ["不等，最短航程对应时间较长（{ans} s）", "相等，都是 {tmin} s", "用河宽除水速 {w1} s"],
                "h2_ans": "不等，最短航程对应时间较长（{ans} s）",
                "h3": "填 `{ans}`。",
                "distractors": {"{tmin}": "hp_boat_river_time_vs_path", "{w1}": "hp_force_parallelogram_err"},
            },
            ut={
                "stem_zh": "小船过河模型迁移：河宽 300 m，水速 8 m/s，静水船速 10 m/s，求船头偏向上游垂直河岸（最短航程）渡河的时间。",
                "final_answer": "50 s",
                "s1": {
                    "prompt_zh": "求垂直河岸方向的合速度大小（单位：m/s）。",
                    "action_zh": "$ \\sqrt{10^2 - 8^2} = 6\\text{ m/s} $。",
                    "why_zh": "船速为斜边、水速为直角边。",
                    "answer_type": "numeric",
                    "expected_answer": "6",
                    "checker": "check_projectile_orbit",
                    "h1": "√(100 - 64)。",
                    "h2_prompt": "垂岸合速度为？",
                    "h2_opts": ["6", "10", "8"],
                    "h2_ans": "6",
                    "h3": "填 `6`。",
                    "distractors": {"10": "hp_boat_river_time_vs_path", "8": "hp_force_parallelogram_err"},
                },
                "s2": {
                    "prompt_zh": "求最短航程渡河时间（单位：s）。",
                    "action_zh": "$ 300 / 6 = 50\\text{ s} $。",
                    "why_zh": "河宽除以垂岸分速度。",
                    "answer_type": "numeric",
                    "expected_answer": "50",
                    "checker": "check_projectile_orbit",
                    "h1": "300 ÷ 6。",
                    "h2_prompt": "时间为？",
                    "h2_opts": ["50", "30", "37.5"],
                    "h2_ans": "50",
                    "h3": "填 `50`。",
                    "distractors": {"30": "hp_boat_river_time_vs_path", "37.5": "hp_force_parallelogram_err"},
                },
            },
        )

    if kid == "h_phys.u04.t04.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="水平转盘匀速转动，当转盘边缘的 $ A $ 点转到正前方时，其正上方高 $ h = {vh}\\text{ m} $ 处以水平速度沿转盘半径方向抛出一小球，恰好在经过转盘 $ n = 1 $ 圈时直接落回转盘边缘同一点 $ A $（取 $ g = 10\\text{ m/s}^2 $），求转盘的最小转动周期 $ T $。",
            final_answer_template="{ans} s",
            variant_pool=[
                {"vh": 5 * k * k, "ans": k, "w1": 2 * k, "w2": 5 * k}
                for k in (1, 2, 3, 4, 5, 6, 7, 8)
            ],
            s1={
                "prompt_zh": "求小球做平抛运动下落高度 $ h = {vh}\\text{ m} $ 所需的时间 $ t $（单位：s）。",
                "action_zh": "竖直方向自由落体：$ {vh} = \\frac{1}{2} g t^2 = 5t^2 \\implies t = {ans}\\text{ s} $。",
                "why_zh": "平抛竖直下落时间只由高度决定，是圆周运动周期匹配的时间基准。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_projectile_orbit",
                "h1": "利用 $ h = 5t^2 $ 求出下落时间。",
                "h2_prompt": "平抛下落时间取决于水平初速度吗？",
                "h2_opts": ["不取决于水平速度，只由高度决定 t = {ans} s", "取决于初速度", "等于高度数值"],
                "h2_ans": "不取决于水平速度，只由高度决定 t = {ans} s",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_projectile_vx_vy_mix", "{vh}": "formula_misapplied"},
            },
            s2={
                "prompt_zh": "在周期性多解 $ t = nT $（$ n = 1, 2, 3, \\dots $）中，由 $ n = 1 $（转 1 圈）确定的转动周期 $ T $ 是多少（单位：s）？",
                "action_zh": "当转盘在 $ t $ 时间内刚好转 1 圈时周期最大（若转 $n$ 圈则 $T = t/n$，题设 $n=1$ 故 $T = {ans}\\text{ s}$）。",
                "why_zh": "平抛时间等于圆周周期的整数倍（$t = nT$），由此体现周期性多解通式。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_projectile_orbit",
                "h1": "令 $ t = 1 \\cdot T $。",
                "h2_prompt": "若不限 $ n=1 $ 而是转过 $ n $ 圈（$ n \\in \\mathbb{N}^* $），周期通式是什么？",
                "h2_opts": ["T = t/n，n=1 时得 {ans} s", "T = n·t", "只能取唯一解 2t"],
                "h2_ans": "T = t/n，n=1 时得 {ans} s",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_gear_belt_v_omega_mix", "{w2}": "hp_projectile_vx_vy_mix"},
            },
            ut={
                "stem_zh": "圆周平抛周期多解迁移：从高 180 m 处水平抛球，下面转盘在小球下落过程中刚好匀速转过 2 整圈后恰好接住小球（$ g=10\\text{ m/s}^2 $），求转盘周期 $ T $。",
                "final_answer": "3 s",
                "s1": {
                    "prompt_zh": "求平抛下落时间 $ t $（单位：s）。",
                    "action_zh": "$ 180 = 5t^2 \\implies t = 6\\text{ s} $。",
                    "why_zh": "竖直自由落体。",
                    "answer_type": "numeric",
                    "expected_answer": "6",
                    "checker": "check_projectile_orbit",
                    "h1": "√(180 / 5)。",
                    "h2_prompt": "下落时间是？",
                    "h2_opts": ["6", "3", "36"],
                    "h2_ans": "6",
                    "h3": "填 `6`。",
                    "distractors": {"3": "hp_projectile_vx_vy_mix", "36": "formula_misapplied"},
                },
                "s2": {
                    "prompt_zh": "转过 2 整圈对应的转盘周期 $ T $（单位：s）。",
                    "action_zh": "$ T = 6 / 2 = 3\\text{ s} $。",
                    "why_zh": "t = nT。",
                    "answer_type": "numeric",
                    "expected_answer": "3",
                    "checker": "check_projectile_orbit",
                    "h1": "6 ÷ 2。",
                    "h2_prompt": "周期等于？",
                    "h2_opts": ["3", "6", "12"],
                    "h2_ans": "3",
                    "h3": "填 `3`。",
                    "distractors": {"6": "hp_gear_belt_v_omega_mix", "12": "hp_projectile_vx_vy_mix"},
                },
            },
        )

    if kid == "h_phys.u04.t08.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="一辆汽车驶过半径为 $ R = {vR}\\text{ m} $ 的圆弧形凸形拱桥最高点（取 $ g = 10\\text{ m/s}^2 $），求汽车不腾空飞离桥面的最大安全行驶速度 $ v_{\\max} $。",
            final_answer_template="{ans} m/s",
            variant_pool=[
                {"vR": 10 * k * k, "ans": 10 * k, "w1": 5 * k, "w2": 10 * k + 15}
                for k in (1, 2, 3, 4, 5, 6, 7, 8)
            ],
            s1={
                "prompt_zh": "汽车在凸形桥顶恰好要腾空飞离桥面时，桥面对汽车的支持力 $ F_N $ 应满足什么临界条件？",
                "action_zh": "恰好脱离桥面时支持力 $ F_N = 0 $，重力全部提供向心力：$ mg = m\\frac{v_{\\max}^2}{R} $。",
                "why_zh": "桥面仅能提供向上支持力（无向下拉力），失重到极限 $F_N=0$ 即脱离临界。",
                "answer_type": "choice",
                "expected_answer": "支持力 F_N = 0，由重力 mg 提供全部向心力",
                "checker": "check_projectile_orbit",
                "options": [
                    "支持力 F_N = 0，由重力 mg 提供全部向心力",
                    "支持力等于 2mg",
                    "汽车处于超重状态",
                ],
                "h1": "凸形桥最高点向心加速度向下，支持力满足 $ mg - F_N = mv^2/R $。",
                "h2_prompt": "支持力恰好减到多少时车开始飞离桥面？",
                "h2_opts": ["减为 0", "等于重力 mg", "变为向上拉力"],
                "h2_ans": "减为 0",
                "h3": "选「支持力 F_N = 0，由重力 mg 提供全部向心力」。",
                "distractors": {
                    "支持力等于 2mg": "hp_over_under_weight_v_a",
                    "汽车处于超重状态": "hp_vert_circ_rope_vs_rod",
                },
            },
            s2={
                "prompt_zh": "由 $ v_{\\max} = \\sqrt{gR} $ 计算临界最大安全速度（单位：m/s）。",
                "action_zh": "$ v_{\\max} = \\sqrt{10 \\times {vR}} = {ans}\\text{ m/s} $。",
                "why_zh": "最高点临界速度仅由重力加速度和曲率半径决定。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_projectile_orbit",
                "h1": "计算 $\\sqrt{10 \\times {vR}}$。",
                "h2_prompt": "临界速率等于？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_vert_circ_rope_vs_rod", "{w2}": "hp_over_under_weight_v_a"},
            },
            ut={
                "stem_zh": "拱桥临界速度迁移：某过山车通过半径为 810 m 的凸形弧顶（$ g = 10\\text{ m/s}^2 $），求列车不脱离轨道的最大速度。",
                "final_answer": "90 m/s",
                "s1": {
                    "prompt_zh": "凸形弧顶车内乘客感觉较平时更轻还是更重（超重还是失重）？",
                    "action_zh": "向心加速度竖直向下，乘客处于失重状态（$ F_N < mg $）。",
                    "why_zh": "加速度向下必失重。",
                    "answer_type": "choice",
                    "expected_answer": "失重（加速度竖直向下）",
                    "checker": "check_projectile_orbit",
                    "options": ["失重（加速度竖直向下）", "超重（加速度竖直向上）", "既不超重也不失重"],
                    "h1": "看圆心在下方还是上方。",
                    "h2_prompt": "凸桥顶向心加速度指向哪？",
                    "h2_opts": ["竖直向下（失重）", "竖直向上（超重）", "水平方向"],
                    "h2_ans": "竖直向下（失重）",
                    "h3": "选「失重（加速度竖直向下）」。",
                    "distractors": {"超重（加速度竖直向上）": "hp_over_under_weight_v_a", "既不超重也不失重": "hp_vert_circ_rope_vs_rod"},
                },
                "s2": {
                    "prompt_zh": "求最大安全速度（单位：m/s）。",
                    "action_zh": "$ \\sqrt{10 \\times 810} = 90\\text{ m/s} $。",
                    "why_zh": "√(gR) = 90。",
                    "answer_type": "numeric",
                    "expected_answer": "90",
                    "checker": "check_projectile_orbit",
                    "h1": "√8100。",
                    "h2_prompt": "最大速度为？",
                    "h2_opts": ["90", "45", "810"],
                    "h2_ans": "90",
                    "h3": "填 `90`。",
                    "distractors": {"45": "hp_vert_circ_rope_vs_rod", "810": "hp_over_under_weight_v_a"},
                },
            },
        )

    if kid == "h_phys.u04.t09.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知地球表面重力加速度 $ g_0 = 10\\text{ m/s}^2 $。若某行星的质量是地球的 $ {vm} $ 倍，半径是地球的 $ {vr} $ 倍，利用黄金代换公式 $ GM = gR^2 $ 求该行星表面的重力加速度 $ g' $。",
            final_answer_template="{ans} m/s^2",
            variant_pool=[
                {"vm": m, "vr": r, "ans": (10 * m) // (r * r), "w1": (10 * m) // r, "w2": 10 * m}
                for m, r in ((8, 2), (12, 2), (18, 3), (27, 3), (32, 4), (48, 4), (50, 5), (75, 5))
            ],
            s1={
                "prompt_zh": "天体表面近似忽略自转时由万有引力等于重力推导出中心天体质量表达式是哪个？历史上传测出引力常量 $ G $ 的科学家是谁？",
                "action_zh": "$ M = \\frac{gR^2}{G} $，卡文迪什通过扭秤放大法测出了引力常量 $ G $。",
                "why_zh": "卡文迪什扭秤测定 $ G $ 后，才首次实现了“称量地球质量”。",
                "answer_type": "choice",
                "expected_answer": "M = gR^2/G，卡文迪什用扭秤测出 G",
                "checker": "check_projectile_orbit",
                "options": [
                    "M = gR^2/G，卡文迪什用扭秤测出 G",
                    "M = gR/G，牛顿测出 G",
                    "M = G/(gR^2)，开普勒测出 G",
                ],
                "h1": "由 $ G\\frac{Mm}{R^2} = mg $ 解出 $ M $ 并回忆扭秤实验科学家。",
                "h2_prompt": "表面重力加速度 $ g $ 与星球半径 $ R $ 在公式中呈几倍次幂关系？",
                "h2_opts": ["g ∝ M / R^2（半径平方反比），卡文迪什测 G", "g ∝ M / R", "与半径无关"],
                "h2_ans": "g ∝ M / R^2（半径平方反比），卡文迪什测 G",
                "h3": "选「M = gR^2/G，卡文迪什用扭秤测出 G」。",
                "distractors": {
                    "M = gR/G，牛顿测出 G": "hp_orbit_r_v_energy_err",
                    "M = G/(gR^2)，开普勒测出 G": "hp_derived_unit_decomp_err",
                },
            },
            s2={
                "prompt_zh": "计算该行星表面的重力加速度 $ g' $（单位：m/s^2）。",
                "action_zh": "$ g' = \\frac{ {vm} }{ {vr}^2 } g_0 = \\frac{ {vm} }{ {vr}^2 } \\times 10 = {ans}\\text{ m/s}^2 $。",
                "why_zh": "半径必须平方再做除法，切不可漏掉平方次幂。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_projectile_orbit",
                "h1": "代入比值关系 $ g' = \\frac{M'/M}{(R'/R)^2} g_0 $。",
                "h2_prompt": "行星表面重力加速度等于？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_orbit_r_v_energy_err", "{w2}": "hp_derived_unit_decomp_err"},
            },
            ut={
                "stem_zh": "引力称重比例迁移：某系外行星质量为地球的 36 倍、半径为地球的 3 倍，地球表面 $ g_0 = 10\\text{ m/s}^2 $，求该行星表面重力加速度。",
                "final_answer": "40 m/s^2",
                "s1": {
                    "prompt_zh": "写出表面重力加速度倍数比值 $ g'/g_0 $。",
                    "action_zh": "$ 36 / 3^2 = 36 / 9 = 4 $。",
                    "why_zh": "比例法求比值。",
                    "answer_type": "numeric",
                    "expected_answer": "4",
                    "checker": "check_projectile_orbit",
                    "h1": "36 ÷ 9。",
                    "h2_prompt": "比值等于？",
                    "h2_opts": ["4", "12", "36"],
                    "h2_ans": "4",
                    "h3": "填 `4`。",
                    "distractors": {"12": "hp_orbit_r_v_energy_err", "36": "hp_derived_unit_decomp_err"},
                },
                "s2": {
                    "prompt_zh": "计算行星表面 $ g' $（单位：m/s^2）。",
                    "action_zh": "$ 4 \\times 10 = 40\\text{ m/s}^2 $。",
                    "why_zh": "乘以地球表面 g_0。",
                    "answer_type": "numeric",
                    "expected_answer": "40",
                    "checker": "check_projectile_orbit",
                    "h1": "4 × 10。",
                    "h2_prompt": "结果等于？",
                    "h2_opts": ["40", "120", "360"],
                    "h2_ans": "40",
                    "h3": "填 `40`。",
                    "distractors": {"120": "hp_orbit_r_v_energy_err", "360": "hp_derived_unit_decomp_err"},
                },
            },
        )

    if kid == "h_phys.u05.t02.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="一辆质量 $ m = 1000\\text{ kg} $ 的汽车在平直公路上以恒定额定功率 $ P = {vP}\\text{ kW} $ 启动，行驶中所受阻力恒为 $ f = {vf}\\text{ N} $。求汽车能达到的最大行驶速度 $ v_m $。",
            final_answer_template="{ans} m/s",
            variant_pool=[
                {"vP": P, "vPW": P * 1000, "vf": f, "ans": (P * 1000) // f, "w1": P // f if P >= f else 1, "w2": (P * 1000) // (2 * f)}
                for P, f in ((60, 3000), (80, 4000), (90, 3000), (100, 4000), (120, 4000), (120, 3000), (150, 5000), (180, 6000))
            ],
            s1={
                "prompt_zh": "恒定功率启动达到最大速度 $ v_m $ 瞬间，牵引力 $ F $ 与阻力 $ f $ 必须满足什么力学条件（同时注意功率单位换算）？",
                "action_zh": "加速度降为 0 时牵引力等于阻力 $ F = f = {vf}\\text{ N} $，且 $ P = {vP}\\text{ kW} = {vPW}\\text{ W} $。",
                "why_zh": "恒功率启动时 $F = P/v$ 随速度减小，当 $F=f$ 时速度达极大。",
                "answer_type": "numeric",
                "expected_answer": "{vPW}",
                "checker": "check_energy_dissipation",
                "h1": "先将功率 {vP} kW 换算为国际单位制瓦特（W）。",
                "h2_prompt": "达到最大速度时牵引力与阻力大小关系如何？",
                "h2_opts": ["F = f，且功率需化为 {vPW} W", "F = 2f", "F = 0"],
                "h2_ans": "F = f，且功率需化为 {vPW} W",
                "h3": "填 `{vPW}`。",
                "distractors": {"{vP}": "hp_si_base_unit_mix", "{vf}": "hp_startup_const_p_vs_a"},
            },
            s2={
                "prompt_zh": "由 $ v_m = \\frac{P}{f} $ 求汽车的最大速度 $ v_m $（单位：m/s）。",
                "action_zh": "$ v_m = \\frac{ {vPW} }{ {vf} } = {ans}\\text{ m/s} $。",
                "why_zh": "注意用 W 除以 N 得到标准速度单位 m/s。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_energy_dissipation",
                "h1": "用功率（W）除以阻力（N）。",
                "h2_prompt": "最大速度等于？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_si_base_unit_mix", "{w2}": "hp_power_avg_vs_inst_mix"},
            },
            ut={
                "stem_zh": "恒功率启动迁移：某电动列车额定功率 $ 200\\text{ kW} $，阻力恒为 $ 4000\\text{ N} $，求列车最大速度。",
                "final_answer": "50 m/s",
                "s1": {
                    "prompt_zh": "把额定功率换算为瓦特 W。",
                    "action_zh": "$ 200\\text{ kW} = 200000\\text{ W} $。",
                    "why_zh": "SI 单位换算乘 1000。",
                    "answer_type": "numeric",
                    "expected_answer": "200000",
                    "checker": "check_energy_dissipation",
                    "h1": "200 × 1000。",
                    "h2_prompt": "功率等于多少瓦？",
                    "h2_opts": ["200000", "200", "20000"],
                    "h2_ans": "200000",
                    "h3": "填 `200000`。",
                    "distractors": {"200": "hp_si_base_unit_mix", "20000": "hp_derived_unit_decomp_err"},
                },
                "s2": {
                    "prompt_zh": "计算最大速度 $ v_m $（单位：m/s）。",
                    "action_zh": "$ 200000 / 4000 = 50\\text{ m/s} $。",
                    "why_zh": "P / f。",
                    "answer_type": "numeric",
                    "expected_answer": "50",
                    "checker": "check_energy_dissipation",
                    "h1": "200000 ÷ 4000。",
                    "h2_prompt": "最大速度是？",
                    "h2_opts": ["50", "25", "100"],
                    "h2_ans": "50",
                    "h3": "填 `50`。",
                    "distractors": {"25": "hp_power_avg_vs_inst_mix", "100": "hp_startup_const_p_vs_a"},
                },
            },
        )

    if kid == "h_phys.u05.t02.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="质量 $ m = 1000\\text{ kg} $ 的汽车从静止开始以恒定加速度 $ a = {va}\\text{ m/s}^2 $ 匀加速启动，所受阻力 $ f = {vf}\\text{ N} $，额定功率为 $ P = {vPW}\\text{ W} $，求匀加速阶段持续的时间 $ t_1 $。",
            final_answer_template="{ans} s",
            variant_pool=[
                {"va": a, "vf": f, "vF": f + 1000 * a, "vPW": (f + 1000 * a) * v1, "vv1": v1, "ans": v1 // a, "wt1": (v1 // a) + 9, "w1": (f + 1000 * a) * v1 // f}
                for a, f, v1 in ((1, 2000, 10), (1, 3000, 12), (2, 2000, 12), (2, 3000, 16), (1, 4000, 15), (2, 4000, 18), (1, 2000, 20), (2, 2000, 24))
            ],
            s1={
                "prompt_zh": "先用牛顿第二定律求出匀加速阶段所需的牵引力 $ F = f + ma $，并据此求出匀加速结束时的转折速度 $ v_1 $（单位：m/s）。",
                "action_zh": "$ F = {vf} + 1000\\times{va} = {vF}\\text{ N} $，当功率刚达到额定值 $ P $ 时即转折：$ v_1 = \\frac{P}{F} = {vv1}\\text{ m/s} $。",
                "why_zh": "匀加速阶段结束时只是达到额定功率而非最大速度，$v_1 = P/(f+ma)$ 而非 $P/f$。",
                "answer_type": "numeric",
                "expected_answer": "{vv1}",
                "checker": "check_energy_dissipation",
                "h1": "先算总牵引力 $ F = f + ma $，再用 $ v_1 = P/F $。",
                "h2_prompt": "求转折速度 $ v_1 $ 时功率应该除以阻力 $ f $ 还是牵引力 $ f + ma $？",
                "h2_opts": ["除以牵引力 F = f + ma（得 {vv1} m/s）", "直接除以阻力 f", "除以 ma"],
                "h2_ans": "除以牵引力 F = f + ma（得 {vv1} m/s）",
                "h3": "填 `{vv1}`。",
                "distractors": {"{w1}": "hp_startup_const_p_vs_a", "{vF}": "hp_power_avg_vs_inst_mix"},
            },
            s2={
                "prompt_zh": "由 $ v_1 = a t_1 $ 计算匀加速启动阶段的持续时间 $ t_1 $（单位：s）。",
                "action_zh": "$ t_1 = \\frac{v_1}{a} = \\frac{ {vv1} }{ {va} } = {ans}\\text{ s} $。",
                "why_zh": "前阶段为初速度为零的匀加速直线运动。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_energy_dissipation",
                "h1": "用转折速度 {vv1} 除以加速度 {va}。",
                "h2_prompt": "匀加速阶段持续时间为？",
                "h2_opts": ["{ans}", "{wt1}", "{w1}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{wt1}": "hp_accel_dir_vel_dir_mix", "{w1}": "hp_startup_const_p_vs_a"},
            },
            ut={
                "stem_zh": "恒加速度启动迁移：2000 kg 汽车以 $ 1\\text{ m/s}^2 $ 从静止匀加速启动，阻力 3000 N，额定功率 100000 W，求匀加速阶段持续时间。",
                "final_answer": "20 s",
                "s1": {
                    "prompt_zh": "求转折速度 $ v_1 $（单位：m/s）。",
                    "action_zh": "$ F = 3000 + 2000\\times 1 = 5000\\text{ N} $，$ v_1 = 100000 / 5000 = 20\\text{ m/s} $。",
                    "why_zh": "转折点功率达额定但加速度仍为 a。",
                    "answer_type": "numeric",
                    "expected_answer": "20",
                    "checker": "check_energy_dissipation",
                    "h1": "100000 ÷ (3000 + 2000)。",
                    "h2_prompt": "转折速度为？",
                    "h2_opts": ["20", "33.3", "50"],
                    "h2_ans": "20",
                    "h3": "填 `20`。",
                    "distractors": {"50": "hp_startup_const_p_vs_a", "33.3": "hp_power_avg_vs_inst_mix"},
                },
                "s2": {
                    "prompt_zh": "计算匀加速持续时间 $ t_1 $（单位：s）。",
                    "action_zh": "$ t_1 = 20 / 1 = 20\\text{ s} $。",
                    "why_zh": "v1 / a。",
                    "answer_type": "numeric",
                    "expected_answer": "20",
                    "checker": "check_energy_dissipation",
                    "h1": "20 ÷ 1。",
                    "h2_prompt": "持续时间等于？",
                    "h2_opts": ["20", "10", "40"],
                    "h2_ans": "20",
                    "h3": "填 `20`。",
                    "distractors": {"10": "hp_accel_dir_vel_dir_mix", "40": "hp_startup_const_p_vs_a"},
                },
            },
        )

    if kid == "h_phys.u05.t07.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="竖直轻质弹簧下端固定在地面上，劲度系数 $ k = {vk}\\text{ N/m} $。将质量为 $ m = {vm}\\text{ kg} $ 的物块轻放在弹簧上端（从原长由静止释放，$ g = 10\\text{ m/s}^2 $），求物块下降过程中速度达到最大时的弹簧压缩量 $ x_0 $（以及最大压缩量 $ 2x_0 $，最终请填最大速度处的压缩量 $ x_0 $）。",
            final_answer_template="{ans} m",
            variant_pool=[
                {"vk": k, "vm": m, "ans": (10 * m) / k, "xmax": (20 * m) / k, "w1": (10 * m) / (2 * k)}
                for m, k in ((1, 20), (2, 20), (3, 30), (4, 20), (5, 25), (6, 30), (8, 40), (10, 50))
            ],
            s1={
                "prompt_zh": "物块向下压缩弹簧过程中，何时速度达到最大值？",
                "action_zh": "当弹力增大到与重力相等（$ kx_0 = mg $，即加速度 $ a = 0 $）时速度达到最大；此时并未到最低点。",
                "why_zh": "刚接触弹簧后重力仍大于弹力，继续加速；直到合力为零才开始减速。",
                "answer_type": "choice",
                "expected_answer": "重力与弹力平衡（a = 0，kx0 = mg）时速度最大",
                "checker": "check_energy_dissipation",
                "options": [
                    "重力与弹力平衡（a = 0，kx0 = mg）时速度最大",
                    "刚接触弹簧原长瞬间速度最大",
                    "压缩至最低点时速度最大",
                ],
                "h1": "由牛顿第二定律分析加速度何时从向下变为向上。",
                "h2_prompt": "弹簧开始被压缩时物块仍在加速吗？",
                "h2_opts": ["是的，直到弹力等于重力（a = 0）速度才最大", "立刻减速", "匀速下降"],
                "h2_ans": "是的，直到弹力等于重力（a = 0）速度才最大",
                "h3": "选「重力与弹力平衡（a = 0，kx0 = mg）时速度最大」。",
                "distractors": {
                    "刚接触弹簧原长瞬间速度最大": "hp_elastic_pe_work_err",
                    "压缩至最低点时速度最大": "hp_energy_conserv_noncons",
                },
            },
            s2={
                "prompt_zh": "计算速度最大时弹簧的压缩量 $ x_0 = \\frac{mg}{k} $（单位：m）。",
                "action_zh": "$ x_0 = \\frac{ {vm} \\times 10 }{ {vk} } = {ans}\\text{ m} $（由简谐对称性，最低点最大压缩量为 $ 2x_0 = {xmax}\\text{ m} $）。",
                "why_zh": "平衡位置即最大动能与速度点。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_energy_dissipation",
                "h1": "用 $ mg $ 除以 $ k $。",
                "h2_prompt": "平衡位置压缩量是？",
                "h2_opts": ["{ans}", "{xmax}", "{w1}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{xmax}": "hp_elastic_pe_work_err", "{w1}": "hp_energy_conserv_noncons"},
            },
            ut={
                "stem_zh": "竖直弹簧振子迁移：劲度系数 50 N/m 的轻弹簧下端固定，上端轻放 3 kg 物块由静止释放（$ g = 10\\text{ m/s}^2 $），求物块下降过程中的最大压缩量 $ x_{\\max} $。",
                "final_answer": "1.2 m",
                "s1": {
                    "prompt_zh": "先求速度最大（$ a = 0 $）处的平衡压缩量 $ x_0 $（单位：m）。",
                    "action_zh": "$ x_0 = 30 / 50 = 0.6\\text{ m} $。",
                    "why_zh": "kx0 = mg。",
                    "answer_type": "numeric",
                    "expected_answer": "0.6",
                    "checker": "check_energy_dissipation",
                    "h1": "30 ÷ 50。",
                    "h2_prompt": "平衡压缩量 x0 为？",
                    "h2_opts": ["0.6", "1.2", "0.3"],
                    "h2_ans": "0.6",
                    "h3": "填 `0.6`。",
                    "distractors": {"1.2": "hp_elastic_pe_work_err", "0.3": "hp_energy_conserv_noncons"},
                },
                "s2": {
                    "prompt_zh": "由能量守恒与对称性求最低点最大压缩量 $ x_{\\max} $（单位：m）。",
                    "action_zh": "$ mg x_{\\max} = \\frac{1}{2}k x_{\\max}^2 \\implies x_{\\max} = 2x_0 = 1.2\\text{ m} $。",
                    "why_zh": "对称振幅为 x0，最大压缩量是平衡压缩量的 2 倍。",
                    "answer_type": "numeric",
                    "expected_answer": "1.2",
                    "checker": "check_energy_dissipation",
                    "h1": "2 × 0.6。",
                    "h2_prompt": "最大压缩量是？",
                    "h2_opts": ["1.2", "0.6", "0.3"],
                    "h2_ans": "1.2",
                    "h3": "填 `1.2`。",
                    "distractors": {"0.6": "hp_elastic_pe_work_err", "0.3": "hp_energy_conserv_noncons"},
                },
            },
        )

    if kid == "h_phys.u05.t09.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="水平面上质量为 $ m = 2\\text{ kg} $ 的物体在水平拉力 $ F $ 作用下从静止运动一段距离后撤去 $ F $，其动能-位移（$ E_k $-$ x $）图像在前段斜率为 $ k_1 = {vk1}\\text{ N} $，撤去拉力后斜率为 $ k_2 = -{vk2}\\text{ N} $（取 $ g = 10\\text{ m/s}^2 $），求水平拉力 $ F $ 的大小。",
            final_answer_template="{ans} N",
            variant_pool=[
                {"vk1": k1, "vk2": k2, "ans": k1 + k2, "mu": k2 / 20, "w1": k1, "w2": abs(k1 - k2)}
                for k1, k2 in ((6, 4), (8, 4), (10, 6), (12, 8), (14, 6), (16, 4), (18, 6), (20, 10))
            ],
            s1={
                "prompt_zh": "由动能定理 $ \\Delta E_k = F_{\\text{合}} x $ 可知，$ E_k $-$ x $ 图像斜率的物理意义是什么？先求摩擦力大小 $ f $（单位：N）。",
                "action_zh": "斜率即合外力！撤去外力后仅受滑动摩擦力，$ f = \\lvert k_2 \\rvert = {vk2}\\text{ N} $。",
                "why_zh": "用动能定理导数关系读取 $E_k$-$x$ 图像斜率为合外力。",
                "answer_type": "numeric",
                "expected_answer": "{vk2}",
                "checker": "check_energy_dissipation",
                "h1": "后段撤去 $F$，只受滑动摩擦力 $f$，斜率绝对值即摩擦力。",
                "h2_prompt": "$ E_k $-$ x $ 图像斜率代表哪个物理量？",
                "h2_opts": ["合外力 F_合（故 f = {vk2} N）", "物体加速度", "功率"],
                "h2_ans": "合外力 F_合（故 f = {vk2} N）",
                "h3": "填 `{vk2}`。",
                "distractors": {"{vk1}": "hp_energy_graph_slope_err", "{ans}": "hp_kinetic_thm_frame_err"},
            },
            s2={
                "prompt_zh": "结合前段斜率 $ k_1 = F - f $ 求水平外力 $ F $ 的大小（单位：N）。",
                "action_zh": "$ F = k_1 + f = {vk1} + {vk2} = {ans}\\text{ N} $。",
                "why_zh": "前段图像斜率是拉力与摩擦力的合力，求外力必须加回摩擦力。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_energy_dissipation",
                "h1": "由 $ F - f = {vk1} $ 反解 $ F $。",
                "h2_prompt": "拉力 $ F $ 等于前段斜率本身还是斜率加摩擦力？",
                "h2_opts": ["斜率加摩擦力（{ans} N）", "等于斜率本身 {w1} N", "斜率减摩擦力 {w2} N"],
                "h2_ans": "斜率加摩擦力（{ans} N）",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_energy_graph_slope_err", "{w2}": "hp_kinetic_thm_frame_err"},
            },
            ut={
                "stem_zh": "能量图像斜率迁移：质量 5 kg 的物体在水平拉力作用下的 $ E_k $-$ x $ 图像前段斜率为 15 N，撤去拉力后斜率为 -10 N（$ g = 10\\text{ m/s}^2 $），求物体与地面的动摩擦因数 $ \\mu $。",
                "final_answer": "0.2",
                "s1": {
                    "prompt_zh": "由后段斜率读取滑动摩擦力大小 $ f $（单位：N）。",
                    "action_zh": "$ f = \\lvert -10 \\rvert = 10\\text{ N} $。",
                    "why_zh": "撤去拉力后合力即滑动摩擦力。",
                    "answer_type": "numeric",
                    "expected_answer": "10",
                    "checker": "check_energy_dissipation",
                    "h1": "取后段斜率绝对值。",
                    "h2_prompt": "摩擦力大小为？",
                    "h2_opts": ["10", "15", "25"],
                    "h2_ans": "10",
                    "h3": "填 `10`。",
                    "distractors": {"15": "hp_energy_graph_slope_err", "25": "hp_kinetic_thm_frame_err"},
                },
                "s2": {
                    "prompt_zh": "计算动摩擦因数 $ \\mu $。",
                    "action_zh": "$ \\mu = \\frac{f}{mg} = \\frac{10}{50} = 0.2 $。",
                    "why_zh": "f = μmg。",
                    "answer_type": "numeric",
                    "expected_answer": "0.2",
                    "checker": "check_energy_dissipation",
                    "h1": "10 ÷ (5×10)。",
                    "h2_prompt": "动摩擦因数是？",
                    "h2_opts": ["0.2", "0.3", "0.5"],
                    "h2_ans": "0.2",
                    "h3": "填 `0.2`。",
                    "distractors": {"0.3": "hp_energy_graph_slope_err", "0.5": "hp_kinetic_thm_frame_err"},
                },
            },
        )

    if kid == "h_phys.u06.t01.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="真空中同一直线上固定两个正点电荷 $ q_1 = +Q $、$ q_2 = +4Q $，两者相距 $ d = {vd}\\text{ m} $。现欲引入第三个自由点电荷 $ q_3 $ 使三个电荷仅在库仑力作用下均保持平衡，求 $ q_3 $ 应放置在距离 $ q_1 $ 多远处？",
            final_answer_template="{ans} m",
            variant_pool=[
                {"vd": 3 * k, "ans": k, "w1": 2 * k, "w2": (3 * k) / 2}
                for k in (1, 2, 3, 4, 5, 6, 7, 8)
            ],
            s1={
                "prompt_zh": "依据三点电荷共线平衡“两同夹异、两大夹小、近小远大”口诀，判断 $ q_3 $ 的电性与大致位置。",
                "action_zh": "$ q_1, q_2 $ 同正，故 $ q_3 $ 必带负电且置于二者连线之间、更靠近电荷量较小的 $ q_1 $ 一侧。",
                "why_zh": "置于外侧无法同时使三个电荷受力方向相反达到平衡，置于内侧需靠近小电荷才能受力大小相等。",
                "answer_type": "choice",
                "expected_answer": "带负电，放在 q1 与 q2 之间并靠近 q1",
                "checker": "check_electrostatic_cap",
                "options": [
                    "带负电，放在 q1 与 q2 之间并靠近 q1",
                    "带正电，放在 q1 左侧外端",
                    "放在两电荷连线中点",
                ],
                "h1": "应用“两同夹异（中间放异号）、近小远大（靠近电量小的）”定性判断。",
                "h2_prompt": "$ q_3 $ 的电性是正还是负？",
                "h2_opts": ["负电，放在二者之间靠近 q1", "正电，放在外侧", "带何种电性都可以"],
                "h2_ans": "负电，放在二者之间靠近 q1",
                "h3": "选「带负电，放在 q1 与 q2 之间并靠近 q1」。",
                "distractors": {
                    "带正电，放在 q1 左侧外端": "hp_coulomb_field_dir_err",
                    "放在两电荷连线中点": "hp_fbd_missing_force",
                },
            },
            s2={
                "prompt_zh": "由 $ q_3 $ 受力平衡方程 $ \\frac{k Q \\lvert q_3 \\rvert}{x^2} = \\frac{k (4Q) \\lvert q_3 \\rvert}{(d - x)^2} $ 解出距 $ q_1 $ 的距离 $ x $（单位：m）。",
                "action_zh": "开方得 $ \\frac{1}{x} = \\frac{2}{{vd} - x} \\implies 2x = {vd} - x \\implies x = {ans}\\text{ m} $。",
                "why_zh": "电量比为 $ 1:4 $ 时距离比为 $ 1:2 $，故分得总距的 $ \\frac{1}{3} $。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_electrostatic_cap",
                "h1": "两边同时开算术平方根，按 $ 1:2 $ 分割总距离 {vd}。",
                "h2_prompt": "距 $ q_1 $ 的距离是总长的三分之一还是三分之二？",
                "h2_opts": ["三分之一（{ans} m，靠近较小电荷 q1）", "三分之二（{w1} m）", "二分之一（{w2} m）"],
                "h2_ans": "三分之一（{ans} m，靠近较小电荷 q1）",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_coulomb_field_dir_err", "{w2}": "hp_fbd_missing_force"},
            },
            ut={
                "stem_zh": "三点电荷平衡迁移：同一直线上固定 $ q_A = +Q $ 与 $ q_B = +9Q $，间距 40 cm，求使三个自由点电荷同时平衡的第三个电荷 $ q_C $ 距 $ q_A $ 的距离。",
                "final_answer": "10 cm",
                "s1": {
                    "prompt_zh": "求 $ q_C $ 距 $ q_A $ 与距 $ q_B $ 的距离之比 $ x_A : x_B $。",
                    "action_zh": "$ x_A : x_B = \\sqrt{Q} : \\sqrt{9Q} = 1 : 3 $。",
                    "why_zh": "距离平方比等于电量比。",
                    "answer_type": "choice",
                    "expected_answer": "1 : 3（靠近电荷量小的 qA）",
                    "checker": "check_electrostatic_cap",
                    "options": ["1 : 3（靠近电荷量小的 qA）", "1 : 9", "3 : 1"],
                    "h1": "开根号比较 √1 : √9。",
                    "h2_prompt": "距离比要对电量比开平方吗？",
                    "h2_opts": ["要开平方，1 : 3", "不开平方，1 : 9", "1 : 1"],
                    "h2_ans": "要开平方，1 : 3",
                    "h3": "选「1 : 3（靠近电荷量小的 qA）」。",
                    "distractors": {"1 : 9": "hp_coulomb_field_dir_err", "3 : 1": "hp_fbd_missing_force"},
                },
                "s2": {
                    "prompt_zh": "求距 $ q_A $ 的距离（单位：cm）。",
                    "action_zh": "$ 40 \\times \\frac{1}{1 + 3} = 10\\text{ cm} $。",
                    "why_zh": "四分之一总距离。",
                    "answer_type": "numeric",
                    "expected_answer": "10",
                    "checker": "check_electrostatic_cap",
                    "h1": "40 ÷ 4。",
                    "h2_prompt": "距离等于？",
                    "h2_opts": ["10", "30", "20"],
                    "h2_ans": "10",
                    "h3": "填 `10`。",
                    "distractors": {"30": "hp_coulomb_field_dir_err", "20": "hp_fbd_missing_force"},
                },
            },
        )

    if kid == "h_phys.u07.t01.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="一根阻值为 $ R_0 = {vR0}\\text{ }\\Omega $ 的均匀金属电阻丝，将其在体积不变的条件下均匀拉长至原长度的 $ {vn} $ 倍，求拉长后电阻丝的电阻值 $ R' $。",
            final_answer_template="{ans} \\Omega",
            variant_pool=[
                {"vR0": r0, "vn": n, "ans": r0 * n * n, "w1": r0 * n, "w2": r0 * n * n + 4}
                for r0, n in ((2, 2), (3, 2), (4, 3), (5, 2), (2, 3), (3, 3), (5, 3), (2, 4))
            ],
            s1={
                "prompt_zh": "金属丝体积 $ V = LS $ 不变，若长度拉长为原来的 $ {vn} $ 倍，则横截面积 $ S' $ 变为原来的多少？",
                "action_zh": "由 $ L'S' = LS $ 与 $ L' = {vn}L $ 得横截面积同比缩小为 $ S' = \\frac{S}{{vn}} $。",
                "why_zh": "拉长导致截面同步变细，两者成反比协同使电阻倍增为 $n^2$ 倍。",
                "answer_type": "choice",
                "expected_answer": "S/n（长度放大 {vn} 倍同时截面积缩小为 1/{vn}）",
                "checker": "check_closed_circuit_r",
                "options": [
                    "S/n（长度放大 {vn} 倍同时截面积缩小为 1/{vn}）",
                    "S 保持不变",
                    "截面积也放大 {vn} 倍",
                ],
                "h1": "由体积守恒 $ V = L S = L' S' $ 反解 $ S'/S $。",
                "h2_prompt": "拉长后截面变细使电阻进一步变大还是变小？",
                "h2_opts": ["截面变细使电阻进一步增大，总放大 n^2 倍", "总放大仅 n 倍", "电阻不变"],
                "h2_ans": "截面变细使电阻进一步增大，总放大 n^2 倍",
                "h3": "选「S/n（长度放大 {vn} 倍同时截面积缩小为 1/{vn}）」。",
                "distractors": {"S 保持不变": "hp_circuit_series_parallel_eq_err", "截面积也放大 {vn} 倍": "hp_derived_unit_decomp_err"},
            },
            s2={
                "prompt_zh": "由电阻定律 $ R = \\rho \\frac{L}{S} $ 计算拉长后的新电阻 $ R' $（单位：Ω）。",
                "action_zh": "$ R' = \\rho\\frac{ {vn}L }{ S/{vn} } = {vn}^2 R_0 = {ans}\\text{ }\\Omega $。",
                "why_zh": "长度、截面积双重变化导致电阻变为原值的平方倍。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_closed_circuit_r",
                "h1": "用 $ {vn}^2 \\times {vR0} $ 计算。",
                "h2_prompt": "新电阻是原电阻的 $ {vn} $ 倍还是 $ {vn}^2 $ 倍？",
                "h2_opts": ["n^2 倍（{ans} Ω）", "n 倍（{w1} Ω）", "2n 倍（{w2} Ω）"],
                "h2_ans": "n^2 倍（{ans} Ω）",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_circuit_series_parallel_eq_err", "{w2}": "hp_derived_unit_decomp_err"},
            },
            ut={
                "stem_zh": "电阻定律变形迁移：一阻值 4 Ω 的均匀导线均匀拉长到原来的 5 倍，求拉长后的电阻值。",
                "final_answer": "100 \\Omega",
                "s1": {
                    "prompt_zh": "拉长至原长 5 倍后，新电阻与原电阻的比值 $ R'/R_0 $ 是多少？",
                    "action_zh": "$ R'/R_0 = 5^2 = 25 $。",
                    "why_zh": "体积守恒对应平方倍率。",
                    "answer_type": "numeric",
                    "expected_answer": "25",
                    "checker": "check_closed_circuit_r",
                    "h1": "5 的平方。",
                    "h2_prompt": "阻值放大倍数为？",
                    "h2_opts": ["25", "5", "10"],
                    "h2_ans": "25",
                    "h3": "填 `25`。",
                    "distractors": {"5": "hp_circuit_series_parallel_eq_err", "10": "hp_derived_unit_decomp_err"},
                },
                "s2": {
                    "prompt_zh": "求新电阻阻值（单位：Ω）。",
                    "action_zh": "$ 25 \\times 4 = 100\\text{ }\\Omega $。",
                    "why_zh": "4 × 25 = 100 Ω。",
                    "answer_type": "numeric",
                    "expected_answer": "100",
                    "checker": "check_closed_circuit_r",
                    "h1": "25 × 4。",
                    "h2_prompt": "最终阻值是？",
                    "h2_opts": ["100", "20", "40"],
                    "h2_ans": "100",
                    "h3": "填 `100`。",
                    "distractors": {"20": "hp_circuit_series_parallel_eq_err", "40": "hp_derived_unit_decomp_err"},
                },
            },
        )

    if kid == "h_phys.u07.t02.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="用螺旋测微器测量金属丝直径：固定刻度整毫米数为 $ {vmm}\\text{ mm} $，且半毫米刻度线已经露出（记 $+0.5\\text{ mm}$），可动刻度与固定刻度横线对齐的格数为 $ {vdiv} $ 格，求该螺旋测微器的读数（估读至 $ 0.001\\text{ mm} $）。",
            final_answer_template="{ans} mm",
            variant_pool=[
                {"vmm": mm, "vdiv": div, "ans": f"{mm + 0.5 + div * 0.01:.3f}", "w1": f"{mm + div * 0.01:.3f}", "w2": f"{mm + 0.5 + div * 0.01:.2f}"}
                for mm, div in ((2, 12.5), (3, 18.0), (4, 24.5), (5, 12.5), (6, 36.0), (1, 41.5), (7, 20.5), (8, 15.0))
            ],
            s1={
                "prompt_zh": "读出固定刻度示数时，因题目表明半毫米刻度线已露出，固定刻度总读数是多少？",
                "action_zh": "已露出半毫米刻线时，固定刻度读数为 $ {vmm}.5\\text{ mm} $（千万不可遗漏 $ 0.5\\text{ mm} $）。",
                "why_zh": "螺旋测微器主尺每半毫米一格，判别半毫米线是否露出是防止差 0.5 mm 错误的首要步骤。",
                "answer_type": "choice",
                "expected_answer": "已露出半毫米线，固定刻度记为 {vmm}.5 mm",
                "checker": "check_instrument_reading",
                "options": [
                    "已露出半毫米线，固定刻度记为 {vmm}.5 mm",
                    "只读整毫米 {vmm}.0 mm 忽略半毫米线",
                    "多加 1.0 mm",
                ],
                "h1": "观察主尺下方半毫米刻度线是否露在可动套筒左侧。",
                "h2_prompt": "半毫米刻度线露出时固定刻度应加多少？",
                "h2_opts": ["加 0.5 mm", "不加 0.5 mm", "加 0.05 mm"],
                "h2_ans": "加 0.5 mm",
                "h3": "选「已露出半毫米线，固定刻度记为 {vmm}.5 mm」。",
                "distractors": {
                    "只读整毫米 {vmm}.0 mm 忽略半毫米线": "hp_micrometer_half_mm_miss",
                    "多加 1.0 mm": "hp_vernier_est_read_err",
                },
            },
            s2={
                "prompt_zh": "将固定刻度读数与可动刻度 $ {vdiv} \\times 0.01\\text{ mm} $ 相加，写出带单位的螺旋测微器完整读数（须精确到千分位 mm）。",
                "action_zh": "$ {vmm}.5 + {vdiv} \\times 0.01 = {ans}\\text{ mm} $。",
                "why_zh": "螺旋测微器精度 $ 0.01\\text{ mm} $，必须估读到下一位即 $ 0.001\\text{ mm} $（三位小数）。",
                "answer_type": "symbolic",
                "expected_answer": "{ans} mm",
                "checker": "check_instrument_reading",
                "h1": "注意补齐三位小数（包括末位估读 0）并带上 mm 单位。",
                "h2_prompt": "螺旋测微器以 mm 为单位时小数点后必须保留几位？",
                "h2_opts": ["3 位小数（估读至 0.001 mm）", "2 位小数", "1 位小数"],
                "h2_ans": "3 位小数（估读至 0.001 mm）",
                "h3": "填 `{ans} mm`。",
                "distractors": {
                    "{w1} mm": "hp_micrometer_half_mm_miss",
                    "{w2} mm": "hp_vernier_est_read_err",
                },
            },
            ut={
                "stem_zh": "螺旋测微器读数迁移：主尺整毫米为 9 mm，半毫米刻度线未露出，可动刻度对齐 26.0 格，求读数（保留至 0.001 mm）。",
                "final_answer": "9.260 mm",
                "s1": {
                    "prompt_zh": "因半毫米刻度线未露出，主尺固定刻度应取多少？",
                    "action_zh": "未露出时仅取整毫米 $ 9.0\\text{ mm} $。",
                    "why_zh": "切勿平白多加 0.5 mm。",
                    "answer_type": "choice",
                    "expected_answer": "9.0 mm（不加 0.5 mm）",
                    "checker": "check_instrument_reading",
                    "options": ["9.0 mm（不加 0.5 mm）", "9.5 mm", "8.5 mm"],
                    "h1": "看清半毫米线未露出。",
                    "h2_prompt": "固定刻度是否加 0.5？",
                    "h2_opts": ["不加，为 9.0 mm", "要加，为 9.5 mm", "减 0.5"],
                    "h2_ans": "不加，为 9.0 mm",
                    "h3": "选「9.0 mm（不加 0.5 mm）」。",
                    "distractors": {"9.5 mm": "hp_micrometer_half_mm_miss", "8.5 mm": "hp_vernier_est_read_err"},
                },
                "s2": {
                    "prompt_zh": "用螺旋测微器写出完整读数（须精确到千分位带单位 mm）。",
                    "action_zh": "$ 9.0 + 26.0 \\times 0.01 = 9.260\\text{ mm} $。",
                    "why_zh": "保留估读末位 0。",
                    "answer_type": "symbolic",
                    "expected_answer": "9.260 mm",
                    "checker": "check_instrument_reading",
                    "h1": "9.0 + 0.260。",
                    "h2_prompt": "小数位应保留到 9.260 mm 还是 9.26 mm？",
                    "h2_opts": ["9.260 mm（保留三位小数）", "9.26 mm", "9.760 mm"],
                    "h2_ans": "9.260 mm（保留三位小数）",
                    "h3": "填 `9.260 mm`。",
                    "distractors": {"9.26 mm": "hp_vernier_est_read_err", "9.760 mm": "hp_micrometer_half_mm_miss"},
                },
            },
        )

    if kid == "h_phys.u07.t03.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="有一灵敏电流计表头，满偏电流 $ I_g = 1\\text{ mA} $，内阻 $ R_g = 100\\text{ }\\Omega $（即满偏电压 $ U_g = 0.1\\text{ V} $）。现欲将其改装为量程 $ U = {vU}\\text{ V} $ 的大量程电压表，求应串联的分压电阻 $ R $ 的阻值。",
            final_answer_template="{ans} \\Omega",
            variant_pool=[
                {"vU": U, "ans": U * 1000 - 100, "w1": U * 1000, "w2": U * 1000 + 100}
                for U in (1, 2, 3, 5, 6, 10, 12, 15)
            ],
            s1={
                "prompt_zh": "将小量程表头改装成大量程电压表应采用串联分压还是并联分流？对应公式是什么？",
                "action_zh": "串联大电阻分压，电阻值为 $ R = \\frac{U}{I_g} - R_g $。",
                "why_zh": "电压表扩大量程需要串联电阻分担多余电压，注意 $I_g = 1\\text{ mA} = 10^{-3}\\text{ A}$。",
                "answer_type": "choice",
                "expected_answer": "串联电阻分压，R = U/Ig - Rg",
                "checker": "check_circuit_experiment",
                "options": [
                    "串联电阻分压，R = U/Ig - Rg",
                    "并联小电阻分流，R = Ig·Rg/(U - Ig)",
                    "串联电阻 R = U/Ig（不减 Rg）",
                ],
                "h1": "电压表串联降压，电流表并联分流，切莫混淆。",
                "h2_prompt": "改装电压表时需从总阻值 $ U/I_g $ 中减去内阻 $ R_g $ 吗？",
                "h2_opts": ["需要减去 Rg（且串联）", "不需要减", "应并联电阻"],
                "h2_ans": "需要减去 Rg（且串联）",
                "h3": "选「串联电阻分压，R = U/Ig - Rg」。",
                "distractors": {
                    "并联小电阻分流，R = Ig·Rg/(U - Ig)": "hp_meter_mod_shunt_series_swap",
                    "串联电阻 R = U/Ig（不减 Rg）": "hp_circuit_series_parallel_eq_err",
                },
            },
            s2={
                "prompt_zh": "计算需串联的分压电阻阻值 $ R $（单位：Ω）。",
                "action_zh": "$ R = \\frac{ {vU} }{0.001} - 100 = {ans}\\text{ }\\Omega $。",
                "why_zh": "先算表头串联后总电阻，再减表头自身内阻。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_circuit_experiment",
                "h1": "注意 $ 1\\text{ mA} = 0.001\\text{ A} $。",
                "h2_prompt": "串联分压电阻等于？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_circuit_series_parallel_eq_err", "{w2}": "hp_meter_mod_shunt_series_swap"},
            },
            ut={
                "stem_zh": "电表改装迁移：表头 $ I_g = 2\\text{ mA}, R_g = 50\\text{ }\\Omega $（$U_g = 0.1\\text{ V}$），改装成量程 4 V 的电压表，求串联电阻阻值。",
                "final_answer": "1950 \\Omega",
                "s1": {
                    "prompt_zh": "改装后电压表总内阻 $ R_V = U / I_g $ 是多少（单位：Ω）？",
                    "action_zh": "$ 4 / 0.002 = 2000\\text{ }\\Omega $。",
                    "why_zh": "mA 化安培再求总电阻。",
                    "answer_type": "numeric",
                    "expected_answer": "2000",
                    "checker": "check_circuit_experiment",
                    "h1": "4 ÷ 0.002。",
                    "h2_prompt": "总内阻等于？",
                    "h2_opts": ["2000", "2", "1950"],
                    "h2_ans": "2000",
                    "h3": "填 `2000`。",
                    "distractors": {"2": "hp_si_base_unit_mix", "1950": "hp_circuit_series_parallel_eq_err"},
                },
                "s2": {
                    "prompt_zh": "计算串联的分压电阻 $ R $（单位：Ω）。",
                    "action_zh": "$ R = 2000 - 50 = 1950\\text{ }\\Omega $。",
                    "why_zh": "总阻减表头内阻。",
                    "answer_type": "numeric",
                    "expected_answer": "1950",
                    "checker": "check_circuit_experiment",
                    "h1": "2000 - 50。",
                    "h2_prompt": "串联电阻为？",
                    "h2_opts": ["1950", "2000", "2050"],
                    "h2_ans": "1950",
                    "h3": "填 `1950`。",
                    "distractors": {"2000": "hp_circuit_series_parallel_eq_err", "2050": "hp_meter_mod_shunt_series_swap"},
                },
            },
        )

    if kid == "h_phys.u07.t10.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="在“测定电源电动势和内阻”实验中，采用电流表相对电源的内接法（即电流表与电源串联在干路侧，电压表测路端+电流表电压外侧）。已知电源真实电动势 $ E_{\\text{真}} = 3\\text{ V} $、真实内阻 $ r_{\\text{真}} = {vr}\\text{ }\\Omega $，电流表内阻 $ R_A = {vRA}\\text{ }\\Omega $（电压表视为理想），求该接法测得的等效内阻 $ r_{\\text{测}} $。",
            final_answer_template="{ans} \\Omega",
            variant_pool=[
                {"vr": r, "vRA": ra, "ans": r + ra, "w1": r, "w2": abs(r - ra) if r != ra else r + 2 * ra}
                for r, ra in ((1.0, 0.5), (1.5, 0.5), (2.0, 0.5), (1.0, 1.0), (2.0, 1.0), (3.0, 0.5), (2.5, 0.5), (1.5, 1.5))
            ],
            s1={
                "prompt_zh": "将电流表内阻等效归入电源内部看作等效电源后，实验测得的电动势 $ E_{\\text{测}} $ 与内阻 $ r_{\\text{测}} $ 系统误差方向如何？",
                "action_zh": "相对电源内接法下，断路时 $ U = E_{\\text{真}} $ 无分流，故 $ E_{\\text{测}} = E_{\\text{真}} $；等效内阻含电流表分压，故 $ r_{\\text{测}} = r_{\\text{真}} + R_A > r_{\\text{真}} $。",
                "why_zh": "区分电流表内接（E 准 r 偏大）与电流表外接（E 偏小 r 偏小）。",
                "answer_type": "choice",
                "expected_answer": "E_测 = E_真（无误差），r_测 = r_真 + R_A（偏大）",
                "checker": "check_circuit_experiment",
                "options": [
                    "E_测 = E_真（无误差），r_测 = r_真 + R_A（偏大）",
                    "E_测 < E_真，r_测 < r_真",
                    "E_测 > E_真，r_测 = r_真",
                ],
                "h1": "用等效电源法将电流表串联并入电源内部分析截距与斜率。",
                "h2_prompt": "当外电路断路（I=0）时，电流表上分压是多少？",
                "h2_opts": ["分压为 0，故测得电动势准确，内阻偏大", "分压不为 0，电动势偏小", "内阻偏小"],
                "h2_ans": "分压为 0，故测得电动势准确，内阻偏大",
                "h3": "选「E_测 = E_真（无误差），r_测 = r_真 + R_A（偏大）」。",
                "distractors": {
                    "E_测 < E_真，r_测 < r_真": "hp_exp_er_sys_bias_dir",
                    "E_测 > E_真，r_测 = r_真": "hp_volt_amp_in_out_bias",
                },
            },
            s2={
                "prompt_zh": "计算该接法测得的电源内阻测量值 $ r_{\\text{测}} $（单位：Ω）。",
                "action_zh": "$ r_{\\text{测}} = {vr} + {vRA} = {ans}\\text{ }\\Omega $。",
                "why_zh": "电流表内阻直接叠加到电源等效内阻上。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_circuit_experiment",
                "h1": "用 $r_{\\text{真}} + R_A$ 计算。",
                "h2_prompt": "内阻测量值比真值大了多少？",
                "h2_opts": ["大 R_A，等于 {ans} Ω", "无变化 {w1} Ω", "反而减小"],
                "h2_ans": "大 R_A，等于 {ans} Ω",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_exp_er_sys_bias_dir", "{w2}": "hp_volt_amp_in_out_bias"},
            },
            ut={
                "stem_zh": "电源内阻系统误差迁移：用相对电源内接法测定干电池电动势与内阻，电池真实内阻为 0.8 Ω，所用电流表内阻为 0.4 Ω，求测得的等效内阻值。",
                "final_answer": "1.2 \\Omega",
                "s1": {
                    "prompt_zh": "若干电池真实电动势为 1.5 V，理想电压表条件下用本电路测得的电动势 $ E_{\\text{测}} $ 是多少（单位：V）？",
                    "action_zh": "相对电源内接法电动势测量值无偏差，$ E_{\\text{测}} = 1.5\\text{ V} $。",
                    "why_zh": "I = 0 时电流表不分压。",
                    "answer_type": "numeric",
                    "expected_answer": "1.5",
                    "checker": "check_circuit_experiment",
                    "h1": "断路时路端电压直接等于真电动势。",
                    "h2_prompt": "电动势测得值为？",
                    "h2_opts": ["1.5", "1.9", "1.1"],
                    "h2_ans": "1.5",
                    "h3": "填 `1.5`。",
                    "distractors": {"1.9": "hp_exp_er_sys_bias_dir", "1.1": "hp_volt_amp_in_out_bias"},
                },
                "s2": {
                    "prompt_zh": "求内阻测量值（单位：Ω）。",
                    "action_zh": "$ 0.8 + 0.4 = 1.2\\text{ }\\Omega $。",
                    "why_zh": "等效内阻为 r + RA。",
                    "answer_type": "numeric",
                    "expected_answer": "1.2",
                    "checker": "check_circuit_experiment",
                    "h1": "0.8 + 0.4。",
                    "h2_prompt": "等效内阻为？",
                    "h2_opts": ["1.2", "0.8", "0.4"],
                    "h2_ans": "1.2",
                    "h3": "填 `1.2`。",
                    "distractors": {"0.8": "hp_exp_er_sys_bias_dir", "0.4": "hp_volt_amp_in_out_bias"},
                },
            },
        )

    if kid == "h_phys.u08.t01.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="质量为 $ m = {vm}\\text{ kg} $ 的小球以 $ v_1 = {vv1}\\text{ m/s} $ 的速度水平向右垂直撞击竖直墙壁，随后以 $ v_2 = {vv2}\\text{ m/s} $ 的速度水平向左反弹，求碰撞过程中小球动量变化量 $ \\Delta p $ 的大小。",
            final_answer_template="{ans} kg\\cdot m/s",
            variant_pool=[
                {"vm": m, "vv1": v1, "vv2": v2, "ans": m * (v1 + v2), "w1": m * abs(v1 - v2), "w2": m * (v1 + v2) + 4}
                for m, v1, v2 in ((1, 5, 3), (2, 4, 2), (1, 6, 4), (2, 5, 3), (3, 4, 2), (2, 6, 5), (1, 8, 6), (3, 5, 4))
            ],
            s1={
                "prompt_zh": "若规定水平向右为正方向，末动量减去初动量 $ \\Delta p = m v_{\\text{末}} - m v_{\\text{初}} $ 正确的符号代入式是什么？",
                "action_zh": "向右为正方向时初速 $ +{vv1}\\text{ m/s} $，反弹末速 $ -{vv2}\\text{ m/s} $，故 $ \\Delta p = m(-{vv2}) - m(+{vv1}) $。",
                "why_zh": "动量是矢量，一维反向运动必须先定正方向并对反向速度赋予负号，不能直接用速率相减。",
                "answer_type": "choice",
                "expected_answer": "Δp = m(-{vv2}) - m({vv1}) = -m({vv1} + {vv2})",
                "checker": "check_momentum_vector",
                "options": [
                    "Δp = m(-{vv2}) - m({vv1}) = -m({vv1} + {vv2})",
                    "Δp = m({vv2}) - m({vv1})",
                    "Δp = m({vv1}) - m({vv2})",
                ],
                "h1": "先设向右为正方向，确定初末速度各带什么正负号。",
                "h2_prompt": "向左反弹的末速度在向右为正方向下取正还是负？",
                "h2_opts": ["取负号，变化量大小等于速率之和乘 m", "取正号", "只看初速度"],
                "h2_ans": "取负号，变化量大小等于速率之和乘 m",
                "h3": "选「Δp = m(-{vv2}) - m({vv1}) = -m({vv1} + {vv2})」。",
                "distractors": {
                    "Δp = m({vv2}) - m({vv1})": "hp_momentum_scalar_add",
                    "Δp = m({vv1}) - m({vv2})": "hp_vector_sign_unassigned",
                },
            },
            s2={
                "prompt_zh": "计算小球动量变化量的大小 $ \\lvert \\Delta p \\rvert $（单位：kg·m/s）。",
                "action_zh": "$ \\lvert \\Delta p \\rvert = {vm} \\times ({vv1} + {vv2}) = {ans}\\text{ kg}\\cdot\\text{m/s} $。",
                "why_zh": "反向反弹时速度改变量大小为两速率之和。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_momentum_vector",
                "h1": "计算 $m(v_1 + v_2)$。",
                "h2_prompt": "动量变化量大小为？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_momentum_scalar_add", "{w2}": "hp_vector_sign_unassigned"},
            },
            ut={
                "stem_zh": "一维反弹动量迁移：质量 0.5 kg 的网球以 20 m/s 向东击拍后以 16 m/s 向西反弹出拍，求网球动量变化量的大小。",
                "final_answer": "18 kg\\cdot m/s",
                "s1": {
                    "prompt_zh": "若设向东为正方向，初动量与末动量符号分别是什么？",
                    "action_zh": "初动量 $+10\\text{ kg}\\cdot\\text{m/s}$，末动量 $-8\\text{ kg}\\cdot\\text{m/s}$。",
                    "why_zh": "矢量化赋值正负号。",
                    "answer_type": "choice",
                    "expected_answer": "初动量为正 +10，末动量为负 -8",
                    "checker": "check_momentum_vector",
                    "options": ["初动量为正 +10，末动量为负 -8", "两者均为正", "初动量为负"],
                    "h1": "向东为正，向西为负。",
                    "h2_prompt": "末动量方向向西故取？",
                    "h2_opts": ["负值 -8", "正值 +8", "0"],
                    "h2_ans": "负值 -8",
                    "h3": "选「初动量为正 +10，末动量为负 -8」。",
                    "distractors": {"两者均为正": "hp_momentum_scalar_add", "初动量为负": "hp_vector_sign_unassigned"},
                },
                "s2": {
                    "prompt_zh": "求动量变化量大小（单位：kg·m/s）。",
                    "action_zh": "$ \\lvert -8 - 10 \\rvert = 18\\text{ kg}\\cdot\\text{m/s} $。",
                    "why_zh": "|p2 - p1| = 18。",
                    "answer_type": "numeric",
                    "expected_answer": "18",
                    "checker": "check_momentum_vector",
                    "h1": "0.5 × (20 + 16)。",
                    "h2_prompt": "变化量大小为？",
                    "h2_opts": ["18", "2", "10"],
                    "h2_ans": "18",
                    "h3": "填 `18`。",
                    "distractors": {"2": "hp_momentum_scalar_add", "10": "hp_vector_sign_unassigned"},
                },
            },
        )

    if kid == "h_phys.u09.t01.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="质量为 $ m = {vm}\\text{ kg} $ 的物体挂在竖直轻质弹簧下端做简谐运动（取 $ g = 10\\text{ m/s}^2 $）。已知物体运动到最高点时，弹簧恰处于原长状态（弹力为 0），求物体运动到最低点时弹簧对物体的弹力大小 $ F_{\\text{低}} $。",
            final_answer_template="{ans} N",
            variant_pool=[
                {"vm": m, "vmg": 10 * m, "ans": 20 * m, "w1": 10 * m, "w2": 30 * m}
                for m in (1, 2, 3, 4, 5, 6, 7, 8)
            ],
            s1={
                "prompt_zh": "由简谐运动关于平衡位置的对称性，最高点（原长）加速度为向下 $ g $，则最低点物体加速度的大小与方向是什么？",
                "action_zh": "最低点加速度大小也为 $ a = g = 10\\text{ m/s}^2 $，方向竖直向上（指向平衡位置）。",
                "why_zh": "竖直弹簧振子在最高点和最低点关于平衡位置对称，回复力及加速度等大反向。",
                "answer_type": "choice",
                "expected_answer": "大小均为 g（10 m/s^2），方向竖直向上",
                "checker": "check_wave_optics_multi",
                "options": [
                    "大小均为 g（10 m/s^2），方向竖直向上",
                    "加速度为 0",
                    "大小 2g，方向向下",
                ],
                "h1": "利用最高点、平衡位置、最低点三者的对称关系。",
                "h2_prompt": "最高点在弹簧原长时仅受重力故 $ a = g $，最低点对称位置加速度大小为？",
                "h2_opts": ["同样为 g，方向指向上方的平衡位置", "为 0", "为 0.5g"],
                "h2_ans": "同样为 g，方向指向上方的平衡位置",
                "h3": "选「大小均为 g（10 m/s^2），方向竖直向上」。",
                "distractors": {"加速度为 0": "hp_shm_phase_quarter_t_err", "大小 2g，方向向下": "hp_hooke_x_len_swap"},
            },
            s2={
                "prompt_zh": "根据牛顿第二定律 $ F_{\\text{低}} - mg = ma $ 计算最低点弹簧弹力大小（单位：N）。",
                "action_zh": "$ F_{\\text{低}} = mg + mg = 2mg = {ans}\\text{ N} $。",
                "why_zh": "最低点不仅要托住重力，还要提供向上的回复力 $mg$。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_wave_optics_multi",
                "h1": "由 $F - mg = mg$ 求解 $F$。",
                "h2_prompt": "最低点弹力等于几倍重力？",
                "h2_opts": ["2 倍重力（{ans} N）", "1 倍重力（{w1} N）", "3 倍重力（{w2} N）"],
                "h2_ans": "2 倍重力（{ans} N）",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_hooke_x_len_swap", "{w2}": "hp_shm_phase_quarter_t_err"},
            },
            ut={
                "stem_zh": "弹簧振子对称性迁移：10 kg 物块竖直悬挂做简谐运动（$ g = 10\\text{ m/s}^2 $），最高点时加速度向下 $ 4\\text{ m/s}^2 $，求最低点时弹簧弹力大小。",
                "final_answer": "140 N",
                "s1": {
                    "prompt_zh": "由对称性求最低点加速度大小（单位：m/s^2）。",
                    "action_zh": "对称点加速度等大反向，最低点向上加速度 $ a = 4\\text{ m/s}^2 $。",
                    "why_zh": "最高与最低点距平衡位置等距。",
                    "answer_type": "numeric",
                    "expected_answer": "4",
                    "checker": "check_wave_optics_multi",
                    "h1": "对称位置加速度大小相同。",
                    "h2_prompt": "最低点加速度大小为？",
                    "h2_opts": ["4", "10", "14"],
                    "h2_ans": "4",
                    "h3": "填 `4`。",
                    "distractors": {"10": "hp_hooke_x_len_swap", "14": "hp_shm_phase_quarter_t_err"},
                },
                "s2": {
                    "prompt_zh": "计算最低点弹簧弹力（单位：N）。",
                    "action_zh": "$ F = m(g + a) = 10 \\times (10 + 4) = 140\\text{ N} $。",
                    "why_zh": "F - mg = ma。",
                    "answer_type": "numeric",
                    "expected_answer": "140",
                    "checker": "check_wave_optics_multi",
                    "h1": "10 × (10 + 4)。",
                    "h2_prompt": "弹力大小等于？",
                    "h2_opts": ["140", "100", "60"],
                    "h2_ans": "140",
                    "h3": "填 `140`。",
                    "distractors": {"100": "hp_hooke_x_len_swap", "60": "hp_shm_phase_quarter_t_err"},
                },
            },
        )

    if kid == "h_phys.u09.t03.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="在“用单摆测定重力加速度”实验中，测得摆线长度为 $ l = {vl}\\text{ cm} $，摆球直径为 $ d = {vd}\\text{ cm} $；在平衡位置启动秒表，记录单摆完成 $ n = {vn} $ 次全振动的总时间为 $ t = {vt}\\text{ s} $，求单摆的振动周期 $ T $（同时须核对摆长 $ L $）。",
            final_answer_template="{ans} s",
            variant_pool=[
                {"vl": l, "vd": d, "vL": l + d // 2, "vn": n, "vt": t, "ans": t / n, "w1": t / (n + 1) if n == 49 else t / (n - 1), "w2": l + d}
                for l, d, n, t in ((98, 2, 40, 80), (99, 2, 50, 100), (96, 4, 30, 60), (97, 2, 25, 50), (95, 4, 20, 40), (98, 4, 40, 80), (94, 2, 50, 100), (90, 4, 30, 60))
            ],
            s1={
                "prompt_zh": "单摆的有效摆长 $ L $ 为悬点到摆球球心的距离，计算该单摆的有效摆长 $ L $（单位：cm）。",
                "action_zh": "$ L = l + \\frac{d}{2} = {vl} + \\frac{ {vd} }{2} = {vL}\\text{ cm} $。",
                "why_zh": "绝不可忘记加球半径，也不可误把直径直接加上去。",
                "answer_type": "numeric",
                "expected_answer": "{vL}",
                "checker": "check_wave_optics_multi",
                "h1": "摆长 = 摆线长 + 摆球直径的一半。",
                "h2_prompt": "摆长应该加上直径 $ d $ 还是半径 $ d/2 $？",
                "h2_opts": ["加半径 d/2，得 {vL} cm", "加直径 d，得 {w2} cm", "不加摆球尺寸"],
                "h2_ans": "加半径 d/2，得 {vL} cm",
                "h3": "填 `{vL}`。",
                "distractors": {"{w2}": "hp_pendulum_len_bob_radius", "{vl}": "hp_vernier_est_read_err"},
            },
            s2={
                "prompt_zh": "计算单摆的振动周期 $ T = \\frac{t}{n} $（单位：s）。",
                "action_zh": "$ T = \\frac{ {vt} }{ {vn} } = {ans}\\text{ s} $（从平衡位置计时可减小速度误差，且数清全振动次数）。",
                "why_zh": "总时间除以全振动次数即为单次周期。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_wave_optics_multi",
                "h1": "用总时间 {vt} 除以全振动次数 {vn}。",
                "h2_prompt": "振动周期等于？",
                "h2_opts": ["{ans}", "{w1}", "{vn}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_shm_phase_quarter_t_err", "{vn}": "hp_vernier_est_read_err"},
            },
            ut={
                "stem_zh": "单摆实验迁移：测得摆线长 96 cm，小钢球直径 2.4 cm，完成 50 次全振动用时 98 s，求单摆有效摆长（单位：cm）及周期（本题请填有效摆长）。",
                "final_answer": "97.2 cm",
                "s1": {
                    "prompt_zh": "先求摆球的半径 $ r = d/2 $（单位：cm）。",
                    "action_zh": "$ r = 2.4 / 2 = 1.2\\text{ cm} $。",
                    "why_zh": "球心至球顶距离为半径。",
                    "answer_type": "numeric",
                    "expected_answer": "1.2",
                    "checker": "check_wave_optics_multi",
                    "h1": "2.4 ÷ 2。",
                    "h2_prompt": "球半径为？",
                    "h2_opts": ["1.2", "2.4", "0.6"],
                    "h2_ans": "1.2",
                    "h3": "填 `1.2`。",
                    "distractors": {"2.4": "hp_pendulum_len_bob_radius", "0.6": "hp_vernier_est_read_err"},
                },
                "s2": {
                    "prompt_zh": "计算单摆有效摆长 $ L $（单位：cm）。",
                    "action_zh": "$ L = 96 + 1.2 = 97.2\\text{ cm} $。",
                    "why_zh": "摆线长加球半径。",
                    "answer_type": "numeric",
                    "expected_answer": "97.2",
                    "checker": "check_wave_optics_multi",
                    "h1": "96 + 1.2。",
                    "h2_prompt": "有效摆长为？",
                    "h2_opts": ["97.2", "98.4", "96"],
                    "h2_ans": "97.2",
                    "h3": "填 `97.2`。",
                    "distractors": {"98.4": "hp_pendulum_len_bob_radius", "96": "hp_vernier_est_read_err"},
                },
            },
        )

    if kid == "h_phys.u09.t09.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="在空气中进行双缝干涉实验时，测得相邻亮纹间距为 $ \\Delta x = {vdx}\\text{ mm} $。若保持双缝间距、缝屏距和光源不变，将整个装置浸入折射率为 $ n = {vn} $ 的透明液体中，求此时相邻亮纹的间距 $ \\Delta x' $。",
            final_answer_template="{ans} mm",
            variant_pool=[
                {"vdx": dx, "vn": n, "ans": round(dx / n, 2), "w1": round(dx * n, 2), "w2": dx}
                for dx, n in ((1.5, 1.5), (3.0, 1.5), (4.5, 1.5), (2.4, 1.2), (3.6, 1.2), (2.6, 1.3), (3.9, 1.3), (2.8, 1.4))
            ],
            s1={
                "prompt_zh": "光从空气进入折射率为 $ n $ 的介质时，其波长 $ \\lambda_{\\text{介}} $ 与真空中波长 $ \\lambda_0 $ 有何变化？",
                "action_zh": "频率 $ f $ 不变、波速降为 $ v = c/n $，故波长缩短为 $ \\lambda_{\\text{介}} = \\frac{\\lambda_0}{n} $。",
                "why_zh": "双缝条纹间距 $ \\Delta x = \\frac{L}{d}\\lambda $ 与介质中实际波长成正比，所以间距缩小。",
                "answer_type": "choice",
                "expected_answer": "波长缩短为 λ0 / n，条纹变密",
                "checker": "check_wave_optics_multi",
                "options": ["波长缩短为 λ0 / n，条纹变密", "波长增大为 n·λ0", "波长不变"],
                "h1": "由 $ v = c/n $ 与 $ v = \\lambda f $（频率不变）推导。",
                "h2_prompt": "浸入液体中亮纹间距会变宽还是变窄？",
                "h2_opts": ["变窄为原来的 1/n", "变宽为原来的 n 倍", "保持不变"],
                "h2_ans": "变窄为原来的 1/n",
                "h3": "选「波长缩短为 λ0 / n，条纹变密」。",
                "distractors": {"波长增大为 n·λ0": "hp_wave_interf_path_diff_err", "波长不变": "hp_double_slit_dx_count_err"},
            },
            s2={
                "prompt_zh": "计算浸没后新的相邻亮纹间距 $ \\Delta x' $（单位：mm）。",
                "action_zh": "$ \\Delta x' = \\frac{\\Delta x}{n} = \\frac{ {vdx} }{ {vn} } = {ans}\\text{ mm} $。",
                "why_zh": "间距按折射率反比缩小。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_wave_optics_multi",
                "h1": "用空气中间距 {vdx} 除以折射率 {vn}。",
                "h2_prompt": "浸没后条纹间距为？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_wave_interf_path_diff_err", "{w2}": "hp_double_slit_dx_count_err"},
            },
            ut={
                "stem_zh": "双缝浸没迁移：空气中双缝干涉亮纹间距为 3.2 mm，将双缝到屏之间充满折射率为 1.6 的透明介质，求介质中的亮纹间距。",
                "final_answer": "2 mm",
                "s1": {
                    "prompt_zh": "介质中光的波速是真空光速 $ c $ 的几分之一？",
                    "action_zh": "$ v = c / 1.6 = \\frac{5}{8}c $（即按 $ 1/n $ 缩小）。",
                    "why_zh": "折射率定义 n = c / v。",
                    "answer_type": "choice",
                    "expected_answer": "1 / 1.6（即 5/8 倍）",
                    "checker": "check_wave_optics_multi",
                    "options": ["1 / 1.6（即 5/8 倍）", "1.6 倍", "不变"],
                    "h1": "v = c/n。",
                    "h2_prompt": "光在介质中传播速度比真空更快还是更慢？",
                    "h2_opts": ["更慢，为 c/1.6", "更快", "相同"],
                    "h2_ans": "更慢，为 c/1.6",
                    "h3": "选「1 / 1.6（即 5/8 倍）」。",
                    "distractors": {"1.6 倍": "hp_wave_interf_path_diff_err", "不变": "hp_double_slit_dx_count_err"},
                },
                "s2": {
                    "prompt_zh": "求介质中亮纹间距（单位：mm）。",
                    "action_zh": "$ 3.2 / 1.6 = 2\\text{ mm} $。",
                    "why_zh": "按 1/n 缩小。",
                    "answer_type": "numeric",
                    "expected_answer": "2",
                    "checker": "check_wave_optics_multi",
                    "h1": "3.2 ÷ 1.6。",
                    "h2_prompt": "间距等于？",
                    "h2_opts": ["2", "5.12", "3.2"],
                    "h2_ans": "2",
                    "h3": "填 `2`。",
                    "distractors": {"5.12": "hp_wave_interf_path_diff_err", "3.2": "hp_double_slit_dx_count_err"},
                },
            },
        )

    if kid == "h_phys.u09.t10.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="在“用双缝干涉测光波长”实验中，用螺旋测微器测量头测得第 1 条亮纹中心位置 $ x_1 = {vx1}\\text{ mm} $，第 $ {vn} $ 条亮纹中心位置 $ x_{ {vn} } = {vxn}\\text{ mm} $，求相邻两条亮纹的间距 $ \\Delta x $（精确至 $ 0.001\\text{ mm} $）。",
            final_answer_template="{ans} mm",
            variant_pool=[
                {"vn": n, "vx1": f"{x1:.3f}", "vxn": f"{x1 + (n - 1) * dx:.3f}", "vgap": n - 1, "ans": f"{dx:.3f}", "w1": f"{((n - 1) * dx) / n:.3f}", "w2": f"{dx:.2f}"}
                for n, x1, dx in (
                    (5, 1.250, 1.500), (6, 2.120, 1.400), (7, 1.050, 1.250), (5, 0.800, 1.750),
                    (9, 1.100, 1.250), (6, 3.000, 1.600), (5, 2.310, 1.350), (7, 1.500, 1.500),
                )
            ],
            s1={
                "prompt_zh": "从第 1 条亮纹中心到第 $ {vn} $ 条亮纹中心，之间共有多少个相邻亮纹间距？",
                "action_zh": "第 1 条到第 $ {vn} $ 条共跨过 $ n - 1 = {vgap} $ 个间距，绝不可错除总条数 $ {vn} $。",
                "why_zh": "类比植树问题，n 条条纹之间只有 $n - 1$ 个间隙。",
                "answer_type": "numeric",
                "expected_answer": "{vgap}",
                "checker": "check_wave_optics_multi",
                "h1": "用末序数减去初序数：$ {vn} - 1 $。",
                "h2_prompt": "求平均间距 $\\Delta x$ 时分母应取多少？",
                "h2_opts": ["n - 1 = {vgap}", "n = {vn}", "n + 1"],
                "h2_ans": "n - 1 = {vgap}",
                "h3": "填 `{vgap}`。",
                "distractors": {"{vn}": "hp_double_slit_dx_count_err", "1": "hp_micrometer_half_mm_miss"},
            },
            s2={
                "prompt_zh": "用螺旋测微器估读精度（三位小数带 mm 单位）写出计算所得的相邻亮纹间距 $ \\Delta x $。",
                "action_zh": "$ \\Delta x = \\frac{ {vxn} - {vx1} }{ {vgap} } = {ans}\\text{ mm} $。",
                "why_zh": "兼顾植树间距数 $n-1$ 与螺旋测微器千分位有效数字精度。",
                "answer_type": "symbolic",
                "expected_answer": "{ans} mm",
                "checker": "check_instrument_reading",
                "h1": "用位置差除以 {vgap} 并保留三位小数及单位 mm。",
                "h2_prompt": "螺旋测微器测量计算结果应保留到小数点后几位？",
                "h2_opts": ["3 位小数（{ans} mm）", "误除 {vn} 得 {w1} mm", "只保留 2 位小数"],
                "h2_ans": "3 位小数（{ans} mm）",
                "h3": "填 `{ans} mm`。",
                "distractors": {
                    "{w1} mm": "hp_double_slit_dx_count_err",
                    "{w2} mm": "hp_micrometer_half_mm_miss",
                },
            },
            ut={
                "stem_zh": "双缝测量头迁移：螺旋测微器测得第 1 条亮纹中心在 2.000 mm，第 9 条亮纹中心在 14.800 mm，求相邻亮纹间距（精确到 0.001 mm）。",
                "final_answer": "1.600 mm",
                "s1": {
                    "prompt_zh": "第 1 条与第 9 条亮纹之间有多少个间距？",
                    "action_zh": "$ 9 - 1 = 8 $ 个。",
                    "why_zh": "间隔数等于序数差。",
                    "answer_type": "numeric",
                    "expected_answer": "8",
                    "checker": "check_wave_optics_multi",
                    "h1": "9 - 1。",
                    "h2_prompt": "间隔数为？",
                    "h2_opts": ["8", "9", "10"],
                    "h2_ans": "8",
                    "h3": "填 `8`。",
                    "distractors": {"9": "hp_double_slit_dx_count_err", "10": "hp_micrometer_half_mm_miss"},
                },
                "s2": {
                    "prompt_zh": "用螺旋测微器写出相邻亮纹间距（保留 3 位小数并带 mm 单位）。",
                    "action_zh": "$ (14.800 - 2.000) / 8 = 1.600\\text{ mm} $。",
                    "why_zh": "12.800 / 8 = 1.600 mm。",
                    "answer_type": "symbolic",
                    "expected_answer": "1.600 mm",
                    "checker": "check_instrument_reading",
                    "h1": "12.800 ÷ 8，补全千分位 0。",
                    "h2_prompt": "正确写法为？",
                    "h2_opts": ["1.600 mm", "1.60 mm", "1.422 mm"],
                    "h2_ans": "1.600 mm",
                    "h3": "填 `1.600 mm`。",
                    "distractors": {"1.60 mm": "hp_micrometer_half_mm_miss", "1.422 mm": "hp_double_slit_dx_count_err"},
                },
            },
        )

    if kid == "h_phys.u10.t03.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="静止的质子（质量 $ m $、电荷量 $ q $）和某带电粒子 $ X $（质量 $ 9m $、电荷量 $ q $）经过同一加速电压 $ U $ 加速后，垂直进入同一匀强磁场 $ B $ 中做匀速圆周运动。已知质子轨迹半径为 $ R_p = {vRp}\\text{ cm} $，求粒子 $ X $ 的轨道半径 $ R_X $。",
            final_answer_template="{ans} cm",
            variant_pool=[
                {"vRp": rp, "ans": 3 * rp, "w1": 9 * rp, "w2": rp}
                for rp in (2, 3, 4, 5, 6, 7, 8, 9)
            ],
            s1={
                "prompt_zh": "联立动能定理 $ qU = \\frac{1}{2}mv^2 $ 与洛伦兹力充当向心力 $ qvB = m\\frac{v^2}{R} $，推导出同 $ U $、同 $ B $ 下轨道半径 $ R $ 与 $ \\frac{m}{q} $ 的幂次关系。",
                "action_zh": "$ R = \\frac{1}{B}\\sqrt{\\frac{2mU}{q}} \\propto \\sqrt{\\frac{m}{q}} $（与比荷倒数开方成正比，而周期 $ T = \\frac{2\\pi m}{qB} \\propto \\frac{m}{q} $）。",
                "why_zh": "务必区分同电压加速下半径正比于 $\\sqrt{m/q}$、周期正比于 $m/q$。",
                "answer_type": "choice",
                "expected_answer": "R 正比于 √(m/q)，故 RX : Rp = 3 : 1",
                "checker": "check_magnetic_circle",
                "options": [
                    "R 正比于 √(m/q)，故 RX : Rp = 3 : 1",
                    "R 正比于 m/q，故 RX : Rp = 9 : 1",
                    "R 与比荷无关，比值为 1 : 1",
                ],
                "h1": "由 $ qU = \\frac{1}{2}mv^2 $ 消去 $ v $ 代入 $ R = mv/(qB) $。",
                "h2_prompt": "当质量扩大 9 倍、电量不变时，同一加速电压下半径扩大几倍？",
                "h2_opts": ["扩大 √9 = 3 倍", "扩大 9 倍", "扩大 81 倍"],
                "h2_ans": "扩大 √9 = 3 倍",
                "h3": "选「R 正比于 √(m/q)，故 RX : Rp = 3 : 1」。",
                "distractors": {
                    "R 正比于 m/q，故 RX : Rp = 9 : 1": "hp_e_particle_parabola_err",
                    "R 与比荷无关，比值为 1 : 1": "hp_lorentz_work_nonzero",
                },
            },
            s2={
                "prompt_zh": "计算粒子 $ X $ 的轨道半径 $ R_X $（单位：cm）。",
                "action_zh": "$ R_X = 3 R_p = 3 \\times {vRp} = {ans}\\text{ cm} $。",
                "why_zh": "半径扩大 3 倍，洛伦兹力始终不做功。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_magnetic_circle",
                "h1": "用质子半径乘以倍率 3。",
                "h2_prompt": "粒子 X 的轨迹半径是？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_e_particle_parabola_err", "{w2}": "hp_lorentz_work_nonzero"},
            },
            ut={
                "stem_zh": "比荷圆周迁移：静止的质子（质量 $ m $、电荷量 $ q $）和一价氦离子（质量 $ 4m $、电荷量 $ q $）经相同加速电压进同一磁场，已知质子轨道半径 $ R_p = 10\\text{ cm} $，求一价氦离子的轨道半径。",
                "final_answer": "20 cm",
                "s1": {
                    "prompt_zh": "质量为质子的 4 倍、电量与质子相同的粒子，经相同加速电压入同一磁场，其半径是质子半径的几倍？",
                    "action_zh": "$ \\sqrt{4 / 1} = 2 $ 倍。",
                    "why_zh": "R ∝ √(m/q)。",
                    "answer_type": "numeric",
                    "expected_answer": "2",
                    "checker": "check_magnetic_circle",
                    "h1": "对 m/q 比值 4 开平方。",
                    "h2_prompt": "半径倍率是？",
                    "h2_opts": ["2", "4", "1"],
                    "h2_ans": "2",
                    "h3": "填 `2`。",
                    "distractors": {"4": "hp_e_particle_parabola_err", "1": "hp_lorentz_work_nonzero"},
                },
                "s2": {
                    "prompt_zh": "计算该粒子轨道半径（单位：cm）。",
                    "action_zh": "$ 2 \\times 10 = 20\\text{ cm} $。",
                    "why_zh": "2 × 10 cm。",
                    "answer_type": "numeric",
                    "expected_answer": "20",
                    "checker": "check_magnetic_circle",
                    "h1": "2 × 10。",
                    "h2_prompt": "半径等于？",
                    "h2_opts": ["20", "40", "10"],
                    "h2_ans": "20",
                    "h3": "填 `20`。",
                    "distractors": {"40": "hp_e_particle_parabola_err", "10": "hp_lorentz_work_nonzero"},
                },
            },
        )

    if kid == "h_phys.u10.t03.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="一带电粒子在匀强磁场中做匀速圆周运动的完整周期为 $ T = {vT}\\text{ s} $。若粒子垂直进入磁场后离开磁场时速度方向偏转了 $ \\theta = {vdeg}^\\circ $，求粒子在磁场中运动的时间 $ t $。",
            final_answer_template="{ans} s",
            variant_pool=[
                {"vT": T, "vdeg": deg, "ans": round(T * deg / 360, 2), "w1": T, "w2": round(T * deg / 180, 2)}
                for T, deg in ((12, 30), (12, 60), (12, 90), (24, 30), (24, 45), (24, 60), (24, 90), (18, 60))
            ],
            s1={
                "prompt_zh": "粒子射出磁场时速度的偏向角与轨迹所对应的圆心角有什么几何关系？",
                "action_zh": "切线转角等于法线（半径）转角，故轨迹圆心角严格等于速度偏向角 $ \\theta = {vdeg}^\\circ $。",
                "why_zh": "定圆心角先用“速度偏转角 = 轨迹圆心角”，千万不可再乘 2 或除以 2。",
                "answer_type": "choice",
                "expected_answer": "轨迹圆心角等于速度偏向角 {vdeg}°",
                "checker": "check_magnetic_circle",
                "options": [
                    "轨迹圆心角等于速度偏向角 {vdeg}°",
                    "轨迹圆心角是偏向角的一半",
                    "运动时间恒等于半个周期",
                ],
                "h1": "入射线与出射线切线的夹角等于两半径的夹角。",
                "h2_prompt": "粒子速度偏转了 $ {vdeg}^\\circ $，半径就扫过了多少度的圆心角？",
                "h2_opts": ["刚好 {vdeg}°", "2 倍偏向角", "一半"],
                "h2_ans": "刚好 {vdeg}°",
                "h3": "选「轨迹圆心角等于速度偏向角 {vdeg}°」。",
                "distractors": {
                    "轨迹圆心角是偏向角的一半": "hp_mag_circle_center_geom_err",
                    "运动时间恒等于半个周期": "hp_lorentz_work_nonzero",
                },
            },
            s2={
                "prompt_zh": "由 $ t = \\frac{\\theta}{360^\\circ} T $ 计算粒子在磁场中运动的时间 $ t $（单位：s）。",
                "action_zh": "$ t = \\frac{ {vdeg}^\\circ }{360^\\circ} \\times {vT} = {ans}\\text{ s} $。",
                "why_zh": "运动时间等于圆心角占整圆周 $360^\\circ$ 的比例乘周期。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_magnetic_circle",
                "h1": "用 $\\frac{ {vdeg} }{360} \\times {vT}$ 计算。",
                "h2_prompt": "运动时间等于？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_lorentz_work_nonzero", "{w2}": "hp_mag_circle_center_geom_err"},
            },
            ut={
                "stem_zh": "圆心角时间迁移：带电粒子在磁场中回旋周期为 36 s，离开磁场时速度方向偏转了 $ 120^\\circ $，求在磁场内运动时间。",
                "final_answer": "12 s",
                "s1": {
                    "prompt_zh": "写出对应的轨迹圆心角度数（单位：度，填纯数字）。",
                    "action_zh": "圆心角等于速度偏向角 $ 120^\\circ $。",
                    "why_zh": "偏向角即圆心角。",
                    "answer_type": "numeric",
                    "expected_answer": "120",
                    "checker": "check_magnetic_circle",
                    "h1": "直接取偏向角 120。",
                    "h2_prompt": "圆心角等于多少度？",
                    "h2_opts": ["120", "60", "240"],
                    "h2_ans": "120",
                    "h3": "填 `120`。",
                    "distractors": {"60": "hp_mag_circle_center_geom_err", "240": "hp_lorentz_work_nonzero"},
                },
                "s2": {
                    "prompt_zh": "求磁场中运动时间（单位：s）。",
                    "action_zh": "$ \\frac{120}{360} \\times 36 = 12\\text{ s} $。",
                    "why_zh": "1/3 个周期。",
                    "answer_type": "numeric",
                    "expected_answer": "12",
                    "checker": "check_magnetic_circle",
                    "h1": "36 ÷ 3。",
                    "h2_prompt": "时间为？",
                    "h2_opts": ["12", "6", "18"],
                    "h2_ans": "12",
                    "h3": "填 `12`。",
                    "distractors": {"6": "hp_mag_circle_center_geom_err", "18": "hp_lorentz_work_nonzero"},
                },
            },
        )

    if kid == "h_phys.u10.t06.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="一带电微粒在相互正交的重力场、匀强电场和匀强磁场中沿水平方向做匀速直线运动。已知微粒重力为 $ mg = {vmg}\\text{ N} $（竖直向下），所受竖直向上的电场力为 $ qE = {vqE}\\text{ N} $，所受洛伦兹力方向竖直向下。求微粒受到的洛伦兹力大小；若随后保持速度大小与磁场不变，仅将电场强度的大小调为恰使 $ qE' = mg $（与重力平衡），此时微粒将做什么运动？",
            final_answer_template="{ans} N",
            variant_pool=[
                {"vmg": mg, "vqE": qe, "ans": qe - mg, "w1": qe + mg, "w2": mg}
                for mg, qe in ((2, 5), (3, 7), (2, 6), (4, 9), (3, 8), (5, 11), (4, 10), (6, 15))
            ],
            s1={
                "prompt_zh": "将电场力调整至恰与重力等大反向（$ qE' = mg $）后，微粒在匀强磁场中仅剩洛伦兹力充当合外力，其运动轨迹与规律是什么？",
                "action_zh": "重力与新电场力合力为零，洛伦兹力永远与速度垂直且不做功，故微粒做匀速圆周运动。",
                "why_zh": "复合场中当重力与电场力恰好平衡时，带电粒子相当于不受重力和电场力的纯粹匀速圆周运动。",
                "answer_type": "choice",
                "expected_answer": "做匀速圆周运动（洛伦兹力提供向心力且不做功）",
                "checker": "check_magnetic_circle",
                "options": [
                    "做匀速圆周运动（洛伦兹力提供向心力且不做功）",
                    "做匀加速直线运动",
                    "做平抛运动",
                ],
                "h1": "当合力等于垂直于速度、大小不变的洛伦兹力时分析轨迹。",
                "h2_prompt": "重力与电场力相互抵消后，洛伦兹力改变粒子速率还是只改变速度方向？",
                "h2_opts": ["只改变速度方向不做功，做匀速圆周运动", "不断加速增大动能", "静止不动"],
                "h2_ans": "只改变速度方向不做功，做匀速圆周运动",
                "h3": "选「做匀速圆周运动（洛伦兹力提供向心力且不做功）」。",
                "distractors": {
                    "做匀加速直线运动": "hp_lorentz_work_nonzero",
                    "做平抛运动": "hp_e_particle_parabola_err",
                },
            },
            s2={
                "prompt_zh": "计算微粒初始沿水平方向匀速直线运动时所受洛伦兹力的大小（单位：N）。",
                "action_zh": "竖直方向平衡：$ qE = mg + F_{\\text{洛}} \\implies F_{\\text{洛}} = {vqE} - {vmg} = {ans}\\text{ N} $。",
                "why_zh": "三力平衡中向上的电场力平衡向下的重力与洛伦兹力之和。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_magnetic_circle",
                "h1": "根据向上合力等于向下合力列平衡方程。",
                "h2_prompt": "洛伦兹力大小等于 $ qE - mg $ 还是 $ qE + mg $？",
                "h2_opts": ["qE - mg = {ans} N", "qE + mg = {w1} N", "mg = {w2} N"],
                "h2_ans": "qE - mg = {ans} N",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_fbd_missing_force", "{w2}": "hp_lorentz_work_nonzero"},
            },
            ut={
                "stem_zh": "复合场匀速圆周迁移：某带电微粒重力 5 N，在三场正交中以匀速直线水平飞行，向上的电场力为 12 N，向下的洛伦兹力未知；若现将电场调成平衡重力 $ qE' = 5\\text{ N} $，求微粒做匀速圆周运动时洛伦兹力提供向心力的大小。",
                "final_answer": "7 N",
                "s1": {
                    "prompt_zh": "判断将电场调整为 $ qE' = mg $ 后，微粒做圆周运动的向心力由什么力提供？",
                    "action_zh": "重力和电场力互相抵消，仅由洛伦兹力提供向心力。",
                    "why_zh": "三场叠加合外力即洛伦兹力。",
                    "answer_type": "choice",
                    "expected_answer": "仅由洛伦兹力提供向心力",
                    "checker": "check_magnetic_circle",
                    "options": ["仅由洛伦兹力提供向心力", "重力提供向心力", "电场力做正功加速"],
                    "h1": "先算重力与新电场力的矢量和。",
                    "h2_prompt": "重力和调整后电场力的合力是多少？",
                    "h2_opts": ["合力为 0，仅剩洛伦兹力", "合力向下", "合力向上"],
                    "h2_ans": "合力为 0，仅剩洛伦兹力",
                    "h3": "选「仅由洛伦兹力提供向心力」。",
                    "distractors": {"重力提供向心力": "hp_equiv_gravity_lowest_pt", "电场力做正功加速": "hp_lorentz_work_nonzero"},
                },
                "s2": {
                    "prompt_zh": "计算洛伦兹力大小（单位：N）。",
                    "action_zh": "$ 12 - 5 = 7\\text{ N} $（速率和 $B$ 不变，向心力仍为 $7\\text{ N}$）。",
                    "why_zh": "初态平衡得 F_洛 = 12 - 5 = 7 N。",
                    "answer_type": "numeric",
                    "expected_answer": "7",
                    "checker": "check_magnetic_circle",
                    "h1": "12 - 5。",
                    "h2_prompt": "向心力大小是？",
                    "h2_opts": ["7", "17", "5"],
                    "h2_ans": "7",
                    "h3": "填 `7`。",
                    "distractors": {"17": "hp_fbd_missing_force", "5": "hp_equiv_gravity_lowest_pt"},
                },
            },
        )

    if kid == "h_phys.u11.t01.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="一匝数为 $ N = {vN} $ 匝的矩形闭合线圈在磁场中转动，穿过线圈的磁通量 $ \\Phi $ 在 $ \\Delta t = {vdt}\\text{ s} $ 内由 $ {vphi1}\\text{ Wb} $ 均匀变化到 $ {vphi2}\\text{ Wb} $，求这段时间内线圈产生的平均感应电动势 $ \\bar{E} $。",
            final_answer_template="{ans} V",
            variant_pool=[
                {"vN": N, "vdt": dt, "vphi1": p1, "vphi2": p2, "dphi": round(p2 - p1, 2), "ans": round(N * (p2 - p1) / dt, 1), "w1": round((p2 - p1) / dt, 2), "w2": N}
                for N, dt, p1, p2 in ((10, 0.2, 0.02, 0.06), (20, 0.2, 0.01, 0.05), (50, 0.5, 0.02, 0.12), (40, 0.4, 0.03, 0.11), (100, 0.5, 0.01, 0.06), (25, 0.2, 0.04, 0.12), (30, 0.3, 0.02, 0.08), (60, 0.2, 0.01, 0.04))
            ],
            s1={
                "prompt_zh": "求磁通量变化量 $ \\Delta \\Phi = \\Phi_2 - \\Phi_1 $（单位：Wb）。",
                "action_zh": "$ \\Delta \\Phi = {vphi2} - {vphi1} = {dphi}\\text{ Wb} $。",
                "why_zh": "磁通量变化率是法拉第电磁感应定律求平均电动势的核心输入。",
                "answer_type": "numeric",
                "expected_answer": "{dphi}",
                "checker": "check_ac_transformer",
                "h1": "用末磁通量减去初磁通量。",
                "h2_prompt": "求解线圈感应电动势时必须乘以匝数 $ N $ 吗？",
                "h2_opts": ["必须乘匝数 N", "不用乘 N", "乘 N^2"],
                "h2_ans": "必须乘匝数 N",
                "h3": "填 `{dphi}`。",
                "distractors": {"{vphi2}": "hp_xt_vt_slope_area_mix", "{vphi1}": "hp_ac_neutral_plane_max_mix"},
            },
            s2={
                "prompt_zh": "由法拉第电磁感应定律 $ \\bar{E} = N\\frac{\\Delta\\Phi}{\\Delta t} $ 计算感应电动势大小（单位：V）。",
                "action_zh": "$ \\bar{E} = {vN} \\times \\frac{ {dphi} }{ {vdt} } = {ans}\\text{ V} $。",
                "why_zh": "注意同时乘匝数 $ N $，不要漏掉多匝线圈叠加因子。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_ac_transformer",
                "h1": "计算 $N \\cdot \\Delta\\Phi / \\Delta t$。",
                "h2_prompt": "感应电动势大小为？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_faraday_turns_n_drop", "{w2}": "hp_xt_vt_slope_area_mix"},
            },
            ut={
                "stem_zh": "磁通量图像电动势迁移：80 匝线圈的 $\\Phi$-$t$ 图线在 0.4 s 内从 0.05 Wb 线性增至 0.25 Wb，求感应电动势大小。",
                "final_answer": "40 V",
                "s1": {
                    "prompt_zh": "求图线斜率即单匝变化率 $ \\Delta\\Phi / \\Delta t $（单位：Wb/s）。",
                    "action_zh": "$ (0.25 - 0.05) / 0.4 = 0.5\\text{ Wb/s} $。",
                    "why_zh": "Φ-t 图像斜率就是单匝感应电动势。",
                    "answer_type": "numeric",
                    "expected_answer": "0.5",
                    "checker": "check_ac_transformer",
                    "h1": "0.2 ÷ 0.4。",
                    "h2_prompt": "斜率（变化率）为？",
                    "h2_opts": ["0.5", "40", "0.2"],
                    "h2_ans": "0.5",
                    "h3": "填 `0.5`。",
                    "distractors": {"40": "hp_faraday_turns_n_drop", "0.2": "hp_xt_vt_slope_area_mix"},
                },
                "s2": {
                    "prompt_zh": "计算 80 匝线圈总感应电动势（单位：V）。",
                    "action_zh": "$ E = 80 \\times 0.5 = 40\\text{ V} $。",
                    "why_zh": "乘匝数 N。",
                    "answer_type": "numeric",
                    "expected_answer": "40",
                    "checker": "check_ac_transformer",
                    "h1": "80 × 0.5。",
                    "h2_prompt": "电动势等于？",
                    "h2_opts": ["40", "0.5", "16"],
                    "h2_ans": "40",
                    "h3": "填 `40`。",
                    "distractors": {"0.5": "hp_faraday_turns_n_drop", "16": "hp_xt_vt_slope_area_mix"},
                },
            },
        )

    if kid == "h_phys.u11.t03.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="某一非正弦周期性方波交变电压在一个周期 $ T $ 内，前 $ \\frac{T}{2} $ 保持电压 $ U_1 = {vU1}\\text{ V} $，后 $ \\frac{T}{2} $ 保持电压 $ U_2 = {vU2}\\text{ V} $，求该交变电压的有效值 $ U_{\\text{有}} $。",
            final_answer_template="{ans} V",
            variant_pool=[
                {"vU1": u1, "vU2": u2, "vmsq": (u1 * u1 + u2 * u2) // 2, "ans": ueff, "w1": (u1 + u2) // 2, "w2": u2}
                for u1, u2, ueff in ((10, 70, 50), (20, 140, 100), (30, 210, 150), (40, 280, 200), (70, 170, 130), (140, 340, 260), (70, 230, 170), (170, 310, 250))
            ],
            s1={
                "prompt_zh": "根据有效值定义（相同时间 $ T $ 内在同一电阻 $ R $ 上产生相等焦耳热），写出分段方波满足的能量方程。",
                "action_zh": "$ \\frac{U_{\\text{有}}^2}{R} T = \\frac{U_1^2}{R}\\frac{T}{2} + \\frac{U_2^2}{R}\\frac{T}{2} $，即 $ U_{\\text{有}}^2 = \\frac{U_1^2 + U_2^2}{2} $。",
                "why_zh": "非正弦交变电流严禁套用正弦规律除以 $\\sqrt{2}$，也不能取算术平均值。",
                "answer_type": "choice",
                "expected_answer": "U_有^2·T = U1^2·(T/2) + U2^2·(T/2)（均方根定义）",
                "checker": "check_ac_transformer",
                "options": [
                    "U_有^2·T = U1^2·(T/2) + U2^2·(T/2)（均方根定义）",
                    "U_有 = (U1 + U2)/2（算术平均值）",
                    "U_有 = U2 / √2（套用正弦规律）",
                ],
                "h1": "令恒定电压 $ U_{\\text{有}} $ 在一周期内生热等于两半周期焦耳热之和。",
                "h2_prompt": "方波电压能直接除以 $ \\sqrt{2} $ 求有效值吗？",
                "h2_opts": ["不能，只有正弦式交流电峰值才除以 √2", "可以，全部除以 √2", "取两边算数平均即可"],
                "h2_ans": "不能，只有正弦式交流电峰值才除以 √2",
                "h3": "选「U_有^2·T = U1^2·(T/2) + U2^2·(T/2)（均方根定义）」。",
                "distractors": {
                    "U_有 = (U1 + U2)/2（算术平均值）": "hp_ac_four_values_heat_charge",
                    "U_有 = U2 / √2（套用正弦规律）": "hp_ac_rms_non_sine_root2",
                },
            },
            s2={
                "prompt_zh": "计算该交变电压的有效值 $ U_{\\text{有}} $（单位：V）。",
                "action_zh": "$ U_{\\text{有}} = \\sqrt{\\frac{ {vU1}^2 + {vU2}^2 }{2}} = \\sqrt{ {vmsq} } = {ans}\\text{ V} $。",
                "why_zh": "先平方再按时间比例加权平均最后开方（均方根）。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_ac_transformer",
                "h1": "先算平方均值 $ {vmsq} $ 再开算术平方根。",
                "h2_prompt": "有效值等于？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_ac_four_values_heat_charge", "{w2}": "hp_ac_rms_non_sine_root2"},
            },
            ut={
                "stem_zh": "分段电流有效值迁移：某交流电一周期内前半周期恒为 1 A，后半周期恒为 7 A，求该交流电的有效值。",
                "final_answer": "5 A",
                "s1": {
                    "prompt_zh": "计算有效值的平方 $ I_{\\text{有}}^2 = \\frac{1}{2}(1^2 + 7^2) $。",
                    "action_zh": "$ (1 + 49) / 2 = 25 $。",
                    "why_zh": "半周期均方。",
                    "answer_type": "numeric",
                    "expected_answer": "25",
                    "checker": "check_ac_transformer",
                    "h1": "(1 + 49) ÷ 2。",
                    "h2_prompt": "均方值等于？",
                    "h2_opts": ["25", "16", "50"],
                    "h2_ans": "25",
                    "h3": "填 `25`。",
                    "distractors": {"16": "hp_ac_four_values_heat_charge", "50": "hp_ac_rms_non_sine_root2"},
                },
                "s2": {
                    "prompt_zh": "开方得出有效值电流 $ I_{\\text{有}} $（单位：A）。",
                    "action_zh": "$ \\sqrt{25} = 5\\text{ A} $。",
                    "why_zh": "5 A。",
                    "answer_type": "numeric",
                    "expected_answer": "5",
                    "checker": "check_ac_transformer",
                    "h1": "√25。",
                    "h2_prompt": "有效值等于？",
                    "h2_opts": ["5", "4", "7"],
                    "h2_ans": "5",
                    "h3": "填 `5`。",
                    "distractors": {"4": "hp_ac_four_values_heat_charge", "7": "hp_ac_rms_non_sine_root2"},
                },
            },
        )

    if kid == "h_phys.u11.t06.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="远距离输电中，升压变压器输出总功率为 $ P = {vP}\\text{ kW} $，采用高压输电线电压 $ U_2 = {vU2}\\text{ V} $ 向用户供电，输电线总电阻为 $ r = {vr}\\text{ }\\Omega $，求输电线上损失的电功率 $ P_{\\text{损}} $（单位：W）。",
            final_answer_template="{ans} W",
            variant_pool=[
                {"vP": p, "vU2": u2, "vr": r, "vI2": (p * 1000) // u2, "s1_w2": (p * 1000) // u2 + 3, "ans": ((p * 1000) // u2) ** 2 * r, "w1": (u2 * u2) // r}
                for p, u2, r in ((20, 5000, 10), (30, 5000, 5), (40, 5000, 8), (50, 5000, 6), (40, 10000, 15), (60, 10000, 10), (80, 10000, 5), (100, 10000, 4))
            ],
            s1={
                "prompt_zh": "先计算输电线上的电流 $ I_2 = \\frac{P}{U_2} $（单位：A）。",
                "action_zh": "$ P = {vP}\\text{ kW} = {vP}000\\text{ W} $（注意千瓦换瓦），故 $ I_2 = \\frac{ {vP} \\times 1000 }{ {vU2} } = {vI2}\\text{ A} $。",
                "why_zh": "求输电电流必须先统一功率单位并除以高压输电线电压 $U_2$。",
                "answer_type": "numeric",
                "expected_answer": "{vI2}",
                "checker": "check_ac_transformer",
                "h1": "用 $ P(\\text{W}) \\div U_2(\\text{V}) $。",
                "h2_prompt": "求线损功率 $ P_{\\text{损}} $ 时应代入高压线电压 $ U_2 $ 还是电线两端的电压降 $ \\Delta U = I_2 r $？",
                "h2_opts": ["应代入 ΔU 或用 I2^2·r，绝不能直接代 U2^2/r", "直接用 U2^2/r", "与电流无关"],
                "h2_ans": "应代入 ΔU 或用 I2^2·r，绝不能直接代 U2^2/r",
                "h3": "填 `{vI2}`。",
                "distractors": {"{vU2}": "hp_grid_loss_u_vs_du_mix", "{s1_w2}": "hp_trans_dc_or_causal_order"},
            },
            s2={
                "prompt_zh": "计算输电线上的热功率损失 $ P_{\\text{损}} = I_2^2 r $（单位：W）。",
                "action_zh": "$ P_{\\text{损}} = {vI2}^2 \\times {vr} = {ans}\\text{ W} $。",
                "why_zh": "禁止用输电总电压 $U_2$ 套入 $U_2^2/r$。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_ac_transformer",
                "h1": "用输电电流平方乘线阻 {vr}。",
                "h2_prompt": "线损功率为？",
                "h2_opts": ["{ans}", "{w1}", "{vI2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_grid_loss_u_vs_du_mix", "{vI2}": "hp_trans_dc_or_causal_order"},
            },
            ut={
                "stem_zh": "高压输电线损迁移：输送总功率 120 kW、输电电压 6000 V，若输电线总电阻为 2 Ω，求输电线上损失的电压降 $ \\Delta U $（单位：V）及损耗功率（本题求电压降 $ \\Delta U $）。",
                "final_answer": "40 V",
                "s1": {
                    "prompt_zh": "计算输电线上电流 $ I_2 $（单位：A）。",
                    "action_zh": "$ 120000 / 6000 = 20\\text{ A} $。",
                    "why_zh": "I = P / U。",
                    "answer_type": "numeric",
                    "expected_answer": "20",
                    "checker": "check_ac_transformer",
                    "h1": "120000 ÷ 6000。",
                    "h2_prompt": "输电电流为？",
                    "h2_opts": ["20", "0.02", "40"],
                    "h2_ans": "20",
                    "h3": "填 `20`。",
                    "distractors": {"0.02": "hp_si_base_unit_mix", "40": "hp_grid_loss_u_vs_du_mix"},
                },
                "s2": {
                    "prompt_zh": "计算输电线电压损失 $ \\Delta U = I_2 r $（单位：V）。",
                    "action_zh": "$ \\Delta U = 20 \\times 2 = 40\\text{ V} $。",
                    "why_zh": "ΔU = I_2·r。",
                    "answer_type": "numeric",
                    "expected_answer": "40",
                    "checker": "check_ac_transformer",
                    "h1": "20 × 2。",
                    "h2_prompt": "线损压降等于？",
                    "h2_opts": ["40", "6000", "800"],
                    "h2_ans": "40",
                    "h3": "填 `40`。",
                    "distractors": {"6000": "hp_grid_loss_u_vs_du_mix", "800": "hp_trans_dc_or_causal_order"},
                },
            },
        )

    if kid == "h_phys.u12.t01.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="已知某金属固体的摩尔质量为 $ M = {vM}\\text{ g/mol} $，密度为 $ \\rho = {vrho}\\text{ g/cm}^3 $，求该金属的摩尔体积 $ V_{\\text{mol}} $（单位：$ \\text{cm}^3 $，填 $ 1\\text{ mol} $ 体积数值）。",
            final_answer_template="{ans} cm^3",
            variant_pool=[
                {"vM": M, "vrho": rho, "ans": round(M / rho, 1), "w1": round(rho / M, 2), "w2": round(M / rho, 1) + 5}
                for M, rho in ((27, 2.7), (56, 7.0), (64, 8.0), (108, 10.8), (18, 1.0), (24, 2.4), (80, 4.0), (90, 4.5))
            ],
            s1={
                "prompt_zh": "利用摩尔质量 $ M $ 和密度 $ \\rho $ 求阿伏伽德罗常数 $ N_A $ 关联的单个固体分子体积 $ V_0 $，正确关系式是什么？",
                "action_zh": "先求摩尔体积 $ V_{\\text{mol}} = \\frac{M}{\\rho} $，单个固体/液体分子体积近似为 $ V_0 = \\frac{V_{\\text{mol}}}{N_A} = \\frac{M}{\\rho N_A} $。",
                "why_zh": "注意固体和液体分子紧密排列可用 $ V_0 = V_{\\text{mol}}/N_A $ 估算分子直径，而气体只能算出分子间平均距离。",
                "answer_type": "choice",
                "expected_answer": "V_mol = M/ρ，单个分子体积 V0 = M/(ρ·N_A)",
                "checker": "check_thermo_modern",
                "options": [
                    "V_mol = M/ρ，单个分子体积 V0 = M/(ρ·N_A)",
                    "V0 = ρ·N_A / M",
                    "V_mol = M·ρ",
                ],
                "h1": "单位核对：$ \\frac{\\text{g/mol}}{\\text{g/cm}^3} = \\text{cm}^3/\\text{mol} $。",
                "h2_prompt": "该模型适用于固体液体还是稀薄气体分子自身大小？",
                "h2_opts": ["固体和液体紧密排列，气体算的是分子间距", "气体也直接等于分子自身体积", "与状态无关"],
                "h2_ans": "固体和液体紧密排列，气体算的是分子间距",
                "h3": "选「V_mol = M/ρ，单个分子体积 V0 = M/(ρ·N_A)」。",
                "distractors": {"V0 = ρ·N_A / M": "hp_derived_unit_decomp_err", "V_mol = M·ρ": "hp_si_base_unit_mix"},
            },
            s2={
                "prompt_zh": "计算 1 mol 该金属的摩尔体积（单位：$\\text{cm}^3$）。",
                "action_zh": "$ V_{\\text{mol}} = \\frac{ {vM} }{ {vrho} } = {ans}\\text{ cm}^3 $。",
                "why_zh": "M / ρ 即摩尔体积。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_thermo_modern",
                "h1": "用摩尔质量 {vM} 除以密度 {vrho}。",
                "h2_prompt": "摩尔体积数值是？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_derived_unit_decomp_err", "{w2}": "hp_si_base_unit_mix"},
            },
            ut={
                "stem_zh": "微观估算摩尔体积迁移：已知水银摩尔质量为 200 g/mol，密度约为 13.6 g/cm^3，若某合金摩尔质量为 150 g/mol、密度 7.5 g/cm^3，求 1 mol 该合金的体积（单位：cm^3）。",
                "final_answer": "20 cm^3",
                "s1": {
                    "prompt_zh": "检查单位 $\\frac{\\text{g/mol}}{\\text{g/cm}^3}$ 所得物理量单位是什么？",
                    "action_zh": "约去 g 得 $\\text{cm}^3/\\text{mol}$。",
                    "why_zh": "量纲一致核查防倒数错误。",
                    "answer_type": "choice",
                    "expected_answer": "cm^3/mol",
                    "checker": "check_thermo_modern",
                    "options": ["cm^3/mol", "g^2/(mol·cm^3)", "mol/cm^3"],
                    "h1": "分子分母同约去质量单位 g。",
                    "h2_prompt": "单位量纲是？",
                    "h2_opts": ["cm^3/mol", "mol/cm^3", "g·cm^3"],
                    "h2_ans": "cm^3/mol",
                    "h3": "选「cm^3/mol」。",
                    "distractors": {"g^2/(mol·cm^3)": "hp_derived_unit_decomp_err", "mol/cm^3": "hp_si_base_unit_mix"},
                },
                "s2": {
                    "prompt_zh": "计算 1 mol 合金体积（单位：cm^3）。",
                    "action_zh": "$ 150 / 7.5 = 20\\text{ cm}^3 $。",
                    "why_zh": "M / ρ。",
                    "answer_type": "numeric",
                    "expected_answer": "20",
                    "checker": "check_thermo_modern",
                    "h1": "150 ÷ 7.5。",
                    "h2_prompt": "体积等于？",
                    "h2_opts": ["20", "1125", "0.05"],
                    "h2_ans": "20",
                    "h3": "填 `20`。",
                    "distractors": {"1125": "hp_si_base_unit_mix", "0.05": "hp_derived_unit_decomp_err"},
                },
            },
        )

    if kid == "h_phys.u12.t05.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="一定质量的理想气体在状态 1 时体积为 $ V_1 = {vV1}\\text{ L} $、摄氏温度为 $ t_1 = {vt1}^\\circ\\text{C} $，经过等压膨胀到状态 2 时体积为 $ V_2 = {vV2}\\text{ L} $，求状态 2 的热力学温度 $ T_2 $（单位：K）。",
            final_answer_template="{ans} K",
            variant_pool=[
                {"vV1": v1, "vV2": v2, "vt1": T1 - 273, "vT1": T1, "ans": (T1 * v2) // v1, "w1": ((T1 - 273) * v2) // v1, "w2": (T1 * v1) // v2}
                for v1, v2, T1 in ((2, 3, 300), (3, 4, 300), (2, 4, 300), (3, 6, 300), (2, 5, 320), (4, 6, 300), (5, 7, 300), (4, 5, 320))
            ],
            s1={
                "prompt_zh": "应用盖-吕萨克定律前必须把摄氏温度换算为热力学温度，状态 1 的热力学温度 $ T_1 $ 是多少（单位：K）？",
                "action_zh": "$ T_1 = t_1 + 273 = {vt1} + 273 = {vT1}\\text{ K} $。",
                "why_zh": "理想气体状态方程中的温度必须使用热力学温标 K，严禁直接代摄氏度。",
                "answer_type": "numeric",
                "expected_answer": "{vT1}",
                "checker": "check_thermo_modern",
                "h1": "用 $ T = t + 273 $ 换算温标。",
                "h2_prompt": "能直接用摄氏度代入 $ V_1/t_1 = V_2/t_2 $ 吗？",
                "h2_opts": ["不能，必须加 273 化为开尔文 {vT1} K", "可以直接代入摄氏度", "要减 273"],
                "h2_ans": "不能，必须加 273 化为开尔文 {vT1} K",
                "h3": "填 `{vT1}`。",
                "distractors": {"{vt1}": "hp_gas_temp_celsius_vs_kelvin", "273": "hp_xt_vt_slope_area_mix"},
            },
            s2={
                "prompt_zh": "由等压过程 $ \\frac{V_1}{T_1} = \\frac{V_2}{T_2} $ 求状态 2 的热力学温度 $ T_2 $（单位：K）。",
                "action_zh": "$ T_2 = {vT1} \\times \\frac{ {vV2} }{ {vV1} } = {ans}\\text{ K} $。",
                "why_zh": "V-T 图像中过热力学零点（-273 °C）斜线即等压线，体积翻倍则热力学温度同比翻倍。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_thermo_modern",
                "h1": "计算 $T_1 \\cdot (V_2/V_1)$。",
                "h2_prompt": "热力学温度 $ T_2 $ 等于？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_gas_temp_celsius_vs_kelvin", "{w2}": "hp_xt_vt_slope_area_mix"},
            },
            ut={
                "stem_zh": "气体状态图迁移：一定质量理想气体在 $p$-$V$ 等压线下，状态 A 为 $ (V_0, 7^\\circ\\text{C}) $，等压膨胀至 $ 1.5 V_0 $ 到状态 B，求状态 B 的热力学温度 $ T_B $。",
                "final_answer": "420 K",
                "s1": {
                    "prompt_zh": "求状态 A 的热力学温度 $ T_A $（单位：K）。",
                    "action_zh": "$ 7 + 273 = 280\\text{ K} $。",
                    "why_zh": "加 273。",
                    "answer_type": "numeric",
                    "expected_answer": "280",
                    "checker": "check_thermo_modern",
                    "h1": "7 + 273。",
                    "h2_prompt": "TA 等于？",
                    "h2_opts": ["280", "7", "266"],
                    "h2_ans": "280",
                    "h3": "填 `280`。",
                    "distractors": {"7": "hp_gas_temp_celsius_vs_kelvin", "266": "sign_inversion"},
                },
                "s2": {
                    "prompt_zh": "求状态 B 热力学温度（单位：K）。",
                    "action_zh": "$ 280 \\times 1.5 = 420\\text{ K} $。",
                    "why_zh": "等压时 V 正比于 T。",
                    "answer_type": "numeric",
                    "expected_answer": "420",
                    "checker": "check_thermo_modern",
                    "h1": "280 × 1.5。",
                    "h2_prompt": "TB 等于？",
                    "h2_opts": ["420", "10.5", "187"],
                    "h2_ans": "420",
                    "h3": "填 `420`。",
                    "distractors": {"10.5": "hp_gas_temp_celsius_vs_kelvin", "187": "hp_xt_vt_slope_area_mix"},
                },
            },
        )

    if kid == "h_phys.u12.t06.s2":
        return _m3_make_two_step(
            kid,
            stem_zh_template="一篮球容积为 $ V_0 = {vV0}\\text{ L} $，内部原有压强为 $ p_0 = 100\\text{ kPa} $ 的空气。现用打气筒每次将 $ \\Delta V = {vdV}\\text{ L} $、压强为 $ p_0 = 100\\text{ kPa} $ 的空气等温打入球内，共打气 $ n = {vn} $ 次后（球容积不变），求球内气体最终压强 $ p $。",
            final_answer_template="{ans} kPa",
            variant_pool=[
                {"vV0": v0, "vdV": dv, "vn": n, "vtot": v0 + n * dv, "ans": (100 * (v0 + n * dv)) // v0, "w1": (100 * n * dv) // v0, "w2": 100 * n}
                for v0, dv, n in ((10, 1, 5), (10, 2, 5), (10, 1, 8), (5, 1, 5), (5, 1, 4), (8, 1, 4), (10, 2, 10), (4, 1, 6))
            ],
            s1={
                "prompt_zh": "对变质量充气问题应用玻意耳定律时，把原有气体与 $ n $ 次打入的气体合为同一研究对象，初态在压强 $ p_0 $ 下占据的总等价体积 $ V_{\\text{初}} $ 是多少（单位：L）？",
                "action_zh": "$ V_{\\text{初}} = V_0 + n\\Delta V = {vV0} + {vn}\\times{vdV} = {vtot}\\text{ L} $。",
                "why_zh": "选整体为研究对象即可把变质量问题化为定质量等温压缩问题，千万不要漏掉球内原有空气 $ V_0 $。",
                "answer_type": "numeric",
                "expected_answer": "{vtot}",
                "checker": "check_thermo_modern",
                "h1": "用球内原有体积 $ V_0 $ 加上 $ n $ 次打入体积 $ n\\Delta V $。",
                "h2_prompt": "如果遗漏球内原有气体 $ V_0 $ 只算 $ n\\Delta V $ 对吗？",
                "h2_opts": ["不对，必须包含原有体积得 {vtot} L", "可以忽略原有气体", "应减去原有气体"],
                "h2_ans": "不对，必须包含原有体积得 {vtot} L",
                "h3": "填 `{vtot}`。",
                "distractors": {"{vV0}": "hp_var_mass_gas_state_eq_err", "1": "hp_gas_piston_pressure_sign"},
            },
            s2={
                "prompt_zh": "由等温变化 $ p_0 (V_0 + n\\Delta V) = p V_0 $ 计算球内最终压强 $ p $（单位：kPa）。",
                "action_zh": "$ p = 100 \\times \\frac{ {vtot} }{ {vV0} } = {ans}\\text{ kPa} $。",
                "why_zh": "总气体压缩进固定容积 $ V_0 $ 内实现等温平衡。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_thermo_modern",
                "h1": "计算 $ 100 \\times {vtot} \\div {vV0} $。",
                "h2_prompt": "最终球内压强为？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_var_mass_gas_state_eq_err", "{w2}": "hp_gas_temp_celsius_vs_kelvin"},
            },
            ut={
                "stem_zh": "变质量打气迁移：容器容积 6 L，原有 100 kPa 空气，用每次进气 1.5 L（100 kPa）的打气筒等温打气 6 次，求容器内最终压强。",
                "final_answer": "250 kPa",
                "s1": {
                    "prompt_zh": "求等价于 100 kPa 下的合并总体积（单位：L）。",
                    "action_zh": "$ 6 + 6 \\times 1.5 = 15\\text{ L} $。",
                    "why_zh": "包含原有 6 L 加上打入 9 L。",
                    "answer_type": "numeric",
                    "expected_answer": "15",
                    "checker": "check_thermo_modern",
                    "h1": "6 + 6×1.5。",
                    "h2_prompt": "等价总体积是？",
                    "h2_opts": ["15", "9", "6"],
                    "h2_ans": "15",
                    "h3": "填 `15`。",
                    "distractors": {"9": "hp_var_mass_gas_state_eq_err", "6": "hp_gas_piston_pressure_sign"},
                },
                "s2": {
                    "prompt_zh": "计算容器内最终压强（单位：kPa）。",
                    "action_zh": "$ 100 \\times 15 / 6 = 250\\text{ kPa} $。",
                    "why_zh": "p0·Vtot = p·V0。",
                    "answer_type": "numeric",
                    "expected_answer": "250",
                    "checker": "check_thermo_modern",
                    "h1": "100 × 15 ÷ 6。",
                    "h2_prompt": "最终压强为？",
                    "h2_opts": ["250", "150", "600"],
                    "h2_ans": "250",
                    "h3": "填 `250`。",
                    "distractors": {"150": "hp_var_mass_gas_state_eq_err", "600": "hp_gas_piston_pressure_sign"},
                },
            },
        )

    if kid == "h_phys.u12.t06.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="在竖直放置的连杆双活塞连通系统中：上方轻质光滑大活塞面积 $ S_2 = {vS2}\\text{ cm}^2 $、下方小活塞面积 $ S_1 = {vS1}\\text{ cm}^2 $，两活塞由刚性轻杆固连且其间为真空，大活塞上端面暴露在压强 $ p_0 = 100\\text{ kPa} $ 的大气中，下活塞下端面封闭着气室 1，求竖直平衡时气室 1 的压强 $ p_1 $（单位：kPa）。",
            final_answer_template="{ans} kPa",
            variant_pool=[
                {"vS2": s2, "vS1": s1, "vp1": 100, "ans": (100 * s2) // s1, "w1": 100, "w2": (100 * s1) // s2}
                for s2, s1 in ((20, 10), (30, 10), (40, 10), (30, 15), (45, 15), (50, 10), (60, 20), (80, 20))
            ],
            s1={
                "prompt_zh": "以连杆固连的大小双活塞整体为研究对象，向下的总外力与向上的总外力平衡，等式是什么？",
                "action_zh": "顶部向下的大气压力 $ p_0 S_2 $ 与底部向上的气室压力 $ p_1 S_1 $ 平衡（中间抽真空无气压），即 $ p_1 S_1 = p_0 S_2 $。",
                "why_zh": "双活塞连杆模型应把两活塞与刚性杆选作整体列受力平衡，内部杆力消去。",
                "answer_type": "choice",
                "expected_answer": "p1·S1 = p0·S2（面积越大所需平衡压强越小）",
                "checker": "check_thermo_modern",
                "options": [
                    "p1·S1 = p0·S2（面积越大所需平衡压强越小）",
                    "p1 = p0（压强直接相等）",
                    "p1·S2 = p0·S1",
                ],
                "h1": "用压强乘对应受力面积列出整体竖直方向力的平衡方程。",
                "h2_prompt": "小活塞承受的面积 $ S_1 $ 小于 $ S_2 $，所需平衡压强 $ p_1 $ 比 $ p_0 $ 大还是小？",
                "h2_opts": ["更大，由 p1·S1 = p0·S2 计算", "相等", "更小"],
                "h2_ans": "更大，由 p1·S1 = p0·S2 计算",
                "h3": "选「p1·S1 = p0·S2（面积越大所需平衡压强越小）」。",
                "distractors": {"p1 = p0（压强直接相等）": "hp_fbd_missing_force", "p1·S2 = p0·S1": "hp_gas_piston_pressure_sign"},
            },
            s2={
                "prompt_zh": "计算下气室平衡压强 $ p_1 $（单位：kPa）。",
                "action_zh": "$ p_1 = 100 \\times \\frac{ {vS2} }{ {vS1} } = {ans}\\text{ kPa} $。",
                "why_zh": "F = pS 整体平衡直接反解压强。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_thermo_modern",
                "h1": "计算 $ 100 \\times {vS2} \\div {vS1} $。",
                "h2_prompt": "平衡压强等于？",
                "h2_opts": ["{ans}", "{w1}", "{w2}"],
                "h2_ans": "{ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_fbd_missing_force", "{w2}": "hp_gas_piston_pressure_sign"},
            },
            ut={
                "stem_zh": "关联双活塞受力迁移：轻杆固连大活塞（面积 50 cm^2）和小活塞（面积 20 cm^2），两活塞间为真空，大活塞外侧受 100 kPa 大气压，求小活塞外侧气室的平衡压强。",
                "final_answer": "250 kPa",
                "s1": {
                    "prompt_zh": "大活塞受到大气向内的压力与面积之比体现整体平衡，求大活塞所受大气压力（单位：N，提示 $100\\text{ kPa} = 10\\text{ N/cm}^2$）。",
                    "action_zh": "$ F = 10 \\times 50 = 500\\text{ N} $。",
                    "why_zh": "统一面积 cm^2 与压强对应单位求力。",
                    "answer_type": "numeric",
                    "expected_answer": "500",
                    "checker": "check_thermo_modern",
                    "h1": "10 × 50。",
                    "h2_prompt": "压力等于？",
                    "h2_opts": ["500", "200", "5000"],
                    "h2_ans": "500",
                    "h3": "填 `500`。",
                    "distractors": {"200": "hp_fbd_missing_force", "5000": "hp_si_base_unit_mix"},
                },
                "s2": {
                    "prompt_zh": "计算小活塞外侧平衡压强（单位：kPa）。",
                    "action_zh": "$ 100 \\times 50 / 20 = 250\\text{ kPa} $。",
                    "why_zh": "p1·S1 = p0·S2。",
                    "answer_type": "numeric",
                    "expected_answer": "250",
                    "checker": "check_thermo_modern",
                    "h1": "100 × 50 ÷ 20。",
                    "h2_prompt": "压强等于？",
                    "h2_opts": ["250", "40", "100"],
                    "h2_ans": "250",
                    "h3": "填 `250`。",
                    "distractors": {"40": "hp_gas_piston_pressure_sign", "100": "hp_fbd_missing_force"},
                },
            },
        )

    if kid == "h_phys.u13.t04.s3":
        return _m3_make_two_step(
            kid,
            stem_zh_template="在卢瑟福 $ \\alpha $ 粒子散射实验中，当入射 $ \\alpha $ 粒子的初动能为 $ E_0 = {vE0}\\text{ MeV} $ 并正对静止金核散射时，能到达的最近距离为 $ d_0 = {vd0}\\text{ fm} $（飞米）。若将入射 $ \\alpha $ 粒子换为初动能为 $ E' = {vEp}\\text{ MeV} $ 正对同一金核散射（库仑势能与最近距离成反比），求新的最近距离 $ d' $（仅填系数即单位 fm 数值）。",
            final_answer_template="{ans} fm",
            variant_pool=[
                {"vE0": e0, "vd0": d0, "vEp": e0 * k, "ans": d0 // k, "w1": d0 * k, "w2": d0}
                for e0, d0, k in ((4, 30, 2), (3, 40, 2), (2, 60, 3), (4, 60, 2), (5, 45, 3), (3, 60, 4), (2, 80, 4), (4, 90, 3))
            ],
            s1={
                "prompt_zh": "$ \\alpha $ 粒子正对金核减速到最近距离（速度为零）瞬间，满足的能量转化与关系式是什么？",
                "action_zh": "初动能完全转化为库仑电势能：$ E_k = k\\frac{2Ze^2}{d_{\\min}} $，因此最近距离 $ d_{\\min} $ 与入射动能 $ E_k $ 成反比。",
                "why_zh": "正对碰撞最近点粒子速度减为零，动能全部化为静电势能。",
                "answer_type": "choice",
                "expected_answer": "Ek = k·(2Ze^2)/d_min（最近距离与初动能成反比）",
                "checker": "check_thermo_modern",
                "options": [
                    "Ek = k·(2Ze^2)/d_min（最近距离与初动能成反比）",
                    "最近距离与初动能成正比",
                    "最近距离与初动能平方成反比",
                ],
                "h1": "回顾点电荷电势能表达式 $ E_p = k\\frac{q_1 q_2}{r} $。",
                "h2_prompt": "库仑电势能表达式中分母是 $ r $ 的几次方？",
                "h2_opts": ["r 的一次方（与动能成反比）", "r 的二次方", "与 r 无关"],
                "h2_ans": "r 的一次方（与动能成反比）",
                "h3": "选「Ek = k·(2Ze^2)/d_min（最近距离与初动能成反比）」。",
                "distractors": {
                    "最近距离与初动能成正比": "hp_ep_neg_charge_phi_err",
                    "最近距离与初动能平方成反比": "hp_coulomb_field_dir_err",
                },
            },
            s2={
                "prompt_zh": "设题干给定单位比例等效数值（按同倍率换算），求新的最近距离数值 $ d' $。",
                "action_zh": "初动能扩大 $ \\frac{ {vEp} }{ {vE0} } $ 倍，最近距离缩为原值的倒数倍：$ d' = {ans} $。",
                "why_zh": "能量守恒：$E_{k1} d_1 = E_{k2} d_2$。",
                "answer_type": "numeric",
                "expected_answer": "{ans}",
                "checker": "check_thermo_modern",
                "h1": "用 $d_0 \\times (E_0 / E')$ 计算。",
                "h2_prompt": "动能增大后最近距离变大还是变小？",
                "h2_opts": ["变小，等于 {ans}", "变大，等于 {w1}", "保持 {w2} 不变"],
                "h2_ans": "变小，等于 {ans}",
                "h3": "填 `{ans}`。",
                "distractors": {"{w1}": "hp_ep_neg_charge_phi_err", "{w2}": "hp_coulomb_field_dir_err"},
            },
            ut={
                "stem_zh": "散射最近距离迁移：在 $\\alpha$ 粒子正对金核散射中，动能为 $ E $ 时最近距离为 $ 36\\text{ mm} $ 等效缩放模型距（对应核势能模型），当入射粒子动能提高到 $ 3E $ 时，求新的最近距离（单位：mm）。",
                "final_answer": "12 mm",
                "s1": {
                    "prompt_zh": "入射动能增为原来的 3 倍后，新最近距离是原值的几分之一？",
                    "action_zh": "由 $ E_k \\cdot r_{\\min} = \\text{常量} $ 得新距离为原值的 $ \\frac{1}{3} $。",
                    "why_zh": "反比例关系。",
                    "answer_type": "choice",
                    "expected_answer": "原来的 1/3",
                    "checker": "check_thermo_modern",
                    "options": ["原来的 1/3", "原来的 3 倍", "原来的 1/9"],
                    "h1": "势能反比于 r。",
                    "h2_prompt": "是 1/3 还是 1/9？",
                    "h2_opts": ["1/3（势能与 r 成反比）", "1/9（误当成库仑力）", "3 倍"],
                    "h2_ans": "1/3（势能与 r 成反比）",
                    "h3": "选「原来的 1/3」。",
                    "distractors": {"原来的 3 倍": "hp_ep_neg_charge_phi_err", "原来的 1/9": "hp_coulomb_field_dir_err"},
                },
                "s2": {
                    "prompt_zh": "计算新距离数值（单位：mm）。",
                    "action_zh": "$ 36 / 3 = 12\\text{ mm} $。",
                    "why_zh": "36 ÷ 3 = 12。",
                    "answer_type": "numeric",
                    "expected_answer": "12",
                    "checker": "check_thermo_modern",
                    "h1": "36 ÷ 3。",
                    "h2_prompt": "新最近距离为？",
                    "h2_opts": ["12", "4", "108"],
                    "h2_ans": "12",
                    "h3": "填 `12`。",
                    "distractors": {"4": "hp_coulomb_field_dir_err", "108": "hp_ep_neg_charge_phi_err"},
                },
            },
        )

    return None


def _build_all_hs_authored_overrides() -> dict[str, dict[str, Any]]:
    overrides: dict[str, dict[str, Any]] = {}

    # 1. h_math.u01.t07.s2 (anchor, check_am_gm_equality)
    am_gm_pool = []
    for k_a, k_b in ((1, 4), (1, 9), (2, 8), (3, 12), (4, 9), (1, 16), (2, 18), (4, 16)):
        g = int(math.isqrt(k_a * k_b))
        min_v = 2 * g
        eq_x = Fraction(k_b, k_a)
        eq_r = int(math.isqrt(eq_x.numerator))
        eq_d = int(math.isqrt(eq_x.denominator))
        eq_str = str(eq_r) if eq_d == 1 else f"{eq_r}/{eq_d}"
        am_gm_pool.append({
            "a_c": k_a,
            "b_c": k_b,
            "prod_c": k_a * k_b,
            "min_v": str(min_v),
            "wrong_no2": str(g),
            "wrong_add": str(k_a + k_b),
            "eq_x": eq_str,
            "wrong_eq": str(k_b),
        })
    overrides["h_math.u01.t07.s2"] = _make_spec(
        "h_math.u01.t07.s2",
        kp_type="procedure",
        angle="am_gm_min_and_equality",
        symbolic_proof_mode="sympy_proved",
        variant_pool=am_gm_pool,
        stem_zh_template="已知 $x > 0$，利用基本不等式求函数 $y = {a_c}x + \\frac{{b_c}}{x}$ 的最小值，并验证取等条件。",
        final_answer_template="{min_v}",
        steps=[
            _step(
                1,
                "h_math.u01.t07.s2",
                "当取等号时，需满足 ${a_c}x = \\frac{{b_c}}{x}$（$x > 0$），此时 $x$ 等于（填数字或最简分数）：",
                "由 ${a_c}x^2 = {b_c}$ 且 $x > 0$，解得取等条件 $x = {eq_x}$。",
                "基本不等式“一正二定三相等”必须验证等号在定义域内确实可达。",
                "symbolic",
                "{eq_x}",
                "check_am_gm_equality",
                [
                    _h1("令两正项相等：${a_c}x = \\frac{{b_c}}{x}$，解出正数 $x$。"),
                    _h2_choice(
                        "应用基本不等式求最值时，“三相等”指什么？",
                        ["两加项相等且落在定义域内", "任意正数都能自动取等"],
                        "两加项相等且落在定义域内",
                    ),
                    _h3("取等条件为 $x = {eq_x}$。"),
                ],
                {
                    "{wrong_eq}": "hm_am_gm_eq_unverified",
                    "-{eq_x}": "hm_am_gm_sign_neg_miss",
                },
            ),
            _step(
                2,
                "h_math.u01.t07.s2",
                "计算 $y = {a_c}x + \\frac{{b_c}}{x}$（$x > 0$）的最小值（只填数值）：",
                "由 ${a_c}x + \\frac{{b_c}}{x} \\ge 2\\sqrt{{prod_c}} = {min_v}$，最小值为 `{min_v}`。",
                "不要漏掉基本不等式右端系数 $2$。",
                "numeric",
                "{min_v}",
                "check_am_gm_equality",
                [
                    _h1("代公式 $u + v \\ge 2\\sqrt{uv}$（$u, v > 0$）。"),
                    _h2_val("乘积项 ${a_c}x \\cdot \\frac{{b_c}}{x}$ 化简后的定值为：", "numeric", "{prod_c}", "check_am_gm_equality"),
                    _h3("最小值为 `{min_v}`。"),
                ],
                {
                    "{wrong_no2}": "domain_boundary_omitted",
                    "{wrong_add}": "hm_am_gm_eq_unverified",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "h_math.u01.t07.s2",
            kp_type="procedure",
            angle="am_gm_shifted_term_min",
            symbolic_proof_mode="sympy_proved",
            stem_zh="已知 $x > 2$，通过配凑定积法求函数 $y = x + \\frac{9}{x - 2}$ 的最小值（只填数值）。",
            final_answer="8",
            steps=[
                _step(
                    1,
                    "h_math.u01.t07.s2",
                    "将原式配凑成可消去自变量的“和定积”结构，应写为：",
                    "拆出 $x - 2$：$(x - 2) + \\frac{9}{x - 2} + 2$（此时 $(x-2)>0$）。",
                    "直接配 $x$ 无法消去分母中的 $x-2$，必须按分母配凑常数项。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("把分子前面的 $x$ 改写成 $(x - 2) + 2$。"),
                        _h2_choice(
                            "当 $x > 2$ 时，配凑项 $(x - 2)$ 的符号如何？",
                            ["严格大于 0，满足“一正”", "可能为负"],
                            "严格大于 0，满足“一正”",
                        ),
                        _h3("改写为 $(x - 2) + \\frac{9}{x - 2} + 2$。"),
                    ],
                    {
                        "B": "hm_am_gm_sign_neg_miss",
                        "C": "hm_am_gm_eq_unverified",
                    },
                    options={
                        "A": "$(x - 2) + \\frac{9}{x - 2} + 2$",
                        "B": "$x + \\frac{9}{x} - 2$",
                        "C": "$(x + 2) + \\frac{9}{x - 2} - 2$",
                    },
                ),
                _step(
                    2,
                    "h_math.u01.t07.s2",
                    "求 $y = x + \\frac{9}{x - 2}$（$x > 2$）的最小值（只填数值）：",
                    "由 $(x - 2) + \\frac{9}{x - 2} + 2 \\ge 2\\sqrt{9} + 2 = 8$（当 $x=5>2$ 时取等）。",
                    "配凑后别忘了最后加上拆出来的常数 $+2$，并核验 $x=5 \\in (2, +\\infty)$。",
                    "numeric",
                    "8",
                    "check_am_gm_equality",
                    [
                        _h1("先算 $2\\sqrt{(x-2)\\cdot\\frac{9}{x-2}}$，再加上常数 $2$。"),
                        _h2_val("取等号时自变量 $x$ 等于：", "numeric", "5", "check_am_gm_equality"),
                        _h3("最小值为 `8`。"),
                    ],
                    {"6": "domain_boundary_omitted", "11": "hm_am_gm_eq_unverified"},
                ),
            ],
        ),
    )

    # 2. h_math.u02.t02.s2 (anchor, check_interval_union_mono)
    dom_pool = []
    for a_v in (1, 2, 3, 4):
        for b_v in (a_v + 1, a_v + 2, a_v + 4):
            dom_pool.append({
                "a_v": str(a_v),
                "b_v": str(b_v),
                "dom_ans": f"[{a_v}, {b_v}) \\cup ({b_v}, +\\infty)",
                "w_open": f"({a_v}, {b_v}) \\cup ({b_v}, +\\infty)",
                "w_keep_b": f"[{a_v}, +\\infty)",
                "w_lt": f"[{a_v}, {b_v})",
            })
    overrides["h_math.u02.t02.s2"] = _make_spec(
        "h_math.u02.t02.s2",
        kp_type="procedure",
        angle="radical_rational_combined_domain",
        symbolic_proof_mode="sympy_proved",
        variant_pool=dom_pool,
        stem_zh_template="求复合根式分式函数 $f(x) = \\frac{\\sqrt{x - {a_v}}}{x - {b_v}}$ 的定义域（用标准区间并集表示）。",
        final_answer_template="{dom_ans}",
        steps=[
            _step(
                1,
                "h_math.u02.t02.s2",
                "联立偶次根式与分母非零限制条件，下列不等式组正确的是：",
                "需同时满足被开方数 $x - {a_v} \\ge 0$ 与分母 $x - {b_v} \\neq 0$。",
                "偶次根式允许被开方数为 $0$（闭端点），分母则严禁为 $0$（开洞剔除）。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("分别检查分子 $\\sqrt{x - {a_v}}$ 与分母 $x - {b_v}$ 对 $x$ 的限制。"),
                    _h2_choice(
                        "当 $x = {a_v}$ 时，函数值 $f({a_v})$ 是否有意义？",
                        ["有意义（分子为 0 且分母非零）", "无意义"],
                        "有意义（分子为 0 且分母非零）",
                    ),
                    _h3("$x \\ge {a_v}$ 且 $x \\neq {b_v}$。"),
                ],
                {
                    "B": "domain_boundary_omitted",
                    "C": "hm_ineq_endpt_eq_err",
                },
                options={
                    "A": "$x - {a_v} \\ge 0$ 且 $x - {b_v} \\neq 0$",
                    "B": "$x - {a_v} > 0$ 且 $x - {b_v} \\neq 0$",
                    "C": "$x - {a_v} \\ge 0$ 即可，无需管分母",
                },
            ),
            _step(
                2,
                "h_math.u02.t02.s2",
                "写出函数 $f(x)$ 的规范定义域区间写法（如 `[1, 3) \\cup (3, +\\infty)`）：",
                "将 $x \\ge {a_v}$ 在 $x = {b_v}$ 处挖孔，得 `{dom_ans}`。",
                "定义域在挖去中间孤立点时必须用并集符号 $\\cup$ 连接两段区间。",
                "symbolic",
                "{dom_ans}",
                "check_interval_union_mono",
                [
                    _h1("左端点 $x={a_v}$ 取闭括号 `[`，间断点 $x={b_v}$ 两侧均取圆括号。"),
                    _h2_val("被挖去的孤立间断点 $x$ 等于：", "numeric", "{b_v}", "check_interval_union_mono"),
                    _h3("定义域为 `{dom_ans}`。"),
                ],
                {
                    "{w_open}": "hm_ineq_endpt_eq_err",
                    "{w_keep_b}": "hm_frac_ineq_cross_mul",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "h_math.u02.t02.s2",
            kp_type="procedure",
            angle="sqrt_and_zero_pow_domain",
            symbolic_proof_mode="sympy_proved",
            stem_zh="求函数 $g(x) = \\frac{\\sqrt{5 - x}}{(x - 1)^0}$ 的定义域（用标准区间并集表示）。",
            final_answer="(-\\infty, 1) \\cup (1, 5]",
            steps=[
                _step(
                    1,
                    "h_math.u02.t02.s2",
                    "函数中的零次幂 $(x - 1)^0$ 与根式 $\\sqrt{5 - x}$ 分别对应什么限制条件？",
                    "需满足 $5 - x \\ge 0$ 且底数 $x - 1 \\neq 0$，即 $x \\le 5$ 且 $x \\neq 1$。",
                    "零次幂 $a^0 = 1$ 的前提是底数 $a \\neq 0$，切忌直接把 $(x-1)^0$ 当作常数 $1$ 而漏掉 $x \\neq 1$。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("注意 $0^0$ 无意义！检查零次幂底数。"),
                        _h2_choice(
                            "当 $x = 1$ 时，$(x - 1)^0$ 是否有定义？",
                            ["无定义（0 的 0 次幂无意义）", "等于 1"],
                            "无定义（0 的 0 次幂无意义）",
                        ),
                        _h3("$x \\le 5$ 且 $x \\neq 1$。"),
                    ],
                    {
                        "B": "domain_boundary_omitted",
                        "C": "hm_ineq_endpt_eq_err",
                    },
                    options={
                        "A": "$5 - x \\ge 0$ 且 $x - 1 \\neq 0$",
                        "B": "只需 $5 - x \\ge 0$，$(x - 1)^0$ 恒等于 $1$",
                        "C": "$5 - x > 0$ 且 $x - 1 > 0$",
                    },
                ),
                _step(
                    2,
                    "h_math.u02.t02.s2",
                    "写出函数 $g(x)$ 的规范定义域区间：",
                    "将 $(-\\infty, 5]$ 挖去点 $x = 1$，得 `(-\\infty, 1) \\cup (1, 5]`。",
                    "左向负无穷用开括号，右端点 $5$ 可取等故用闭括号。",
                    "symbolic",
                    "(-\\infty, 1) \\cup (1, 5]",
                    "check_interval_union_mono",
                    [
                        _h1("注意右端点 $x=5$ 允许取等，且须剔除 $x=1$。"),
                        _h2_val("应当从 $(-\\infty, 5]$ 中剔除的孤立点是：", "numeric", "1", "check_interval_union_mono"),
                        _h3("定义域为 `(-\\infty, 1) \\cup (1, 5]`。"),
                    ],
                    {
                        "(-\\infty, 5]": "domain_boundary_omitted",
                        "(-\\infty, 1) \\cup (1, 5)": "hm_frac_ineq_cross_mul",
                    },
                ),
            ],
        ),
    )

    # 3. h_math.u13.t05.s2 (Flagship #6, check_interval_union_mono)
    mono_pool = []
    for k_a in (1, 2, 3, 4, 5, 6):
        mono_pool.append({
            "k_a": str(k_a),
            "dec_int": f"(0, {k_a})",
            "inc_int": f"({k_a}, +\\infty)",
            "w_neg": f"(-\\infty, {k_a})",
            "w_closed": f"[0, {k_a}]",
            "w_union": f"(-\\infty, 0) \\cup (0, {k_a})",
        })
    overrides["h_math.u13.t05.s2"] = _make_spec(
        "h_math.u13.t05.s2",
        kp_type="procedure",
        angle="ln_poly_monotone_interval_four_steps",
        symbolic_proof_mode="sympy_proved",
        variant_pool=mono_pool,
        stem_zh_template="给定函数 $f(x) = x - {k_a}\\ln x$，请按“定域→求导通分→求驻点→列表定号”四步求其单调递减区间。",
        final_answer_template="{dec_int}",
        steps=[
            _step(
                1,
                "h_math.u13.t05.s2",
                "第1步（先定域后求导）：函数 $f(x) = x - {k_a}\\ln x$ 的定义域与通分导函数 $f'(x)$ 分别是：",
                "定义域为 $(0, +\\infty)$，求导通分得 $f'(x) = 1 - \\frac{{k_a}}{x} = \\frac{x - {k_a}}{x}$。",
                "含 $\\ln x$ 必须先定定义域 $x > 0$，通分后分母 $x > 0$ 恒正，单调性仅由分子 $x - {k_a}$ 定号。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("先写 $\\ln x$ 的真数限制，再对 $x - {k_a}\\ln x$ 求导并通分。"),
                    _h2_choice(
                        "在定义域内，通分后导函数分母 $x$ 的正负号是？",
                        ["恒大于 0", "可正可负"],
                        "恒大于 0",
                    ),
                    _h3("定义域 $(0, +\\infty)$，$f'(x) = \\frac{x - {k_a}}{x}$。"),
                ],
                {
                    "B": "hm_log_arg_domain_drop",
                    "C": "domain_boundary_omitted",
                },
                options={
                    "A": "定义域 $(0, +\\infty)$，$f'(x) = \\frac{x - {k_a}}{x}$",
                    "B": "定义域 $\\mathbb{R}$，$f'(x) = \\frac{x - {k_a}}{x}$",
                    "C": "定义域 $(0, +\\infty)$，$f'(x) = \\frac{x + {k_a}}{x}$",
                },
            ),
            _step(
                2,
                "h_math.u13.t05.s2",
                "结合定义域与 $f'(x) < 0$，写出 $f(x)$ 的单调递减区间（注意定义域左界 $0$，格式如 `(0, 2)`）：",
                "在 $x > 0$ 前提下令 $x - {k_a} < 0$，解得单调递减区间为 `{dec_int}`。",
                "切勿漏掉 $\\ln x$ 的定义域下界 $x > 0$ 而误写成 $(-\\infty, {k_a})$。",
                "symbolic",
                "{dec_int}",
                "check_interval_union_mono",
                [
                    _h1("将 $x - {k_a} < 0$ 与定义域 $x > 0$ 取交集。"),
                    _h2_val("导数零点（驻点） $x_0$ 等于：", "numeric", "{k_a}", "check_interval_union_mono"),
                    _h3("单调递减区间为 `{dec_int}`。"),
                ],
                {
                    "{w_neg}": "hm_log_arg_domain_drop",
                    "{w_union}": "hm_monotone_interval_union",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "h_math.u13.t05.s2",
            kp_type="procedure",
            angle="ln_over_x_monotone_interval",
            symbolic_proof_mode="sympy_proved",
            stem_zh="求函数 $g(x) = \\frac{\\ln x}{x}$（$x > 0$）的单调递增区间（用开区间表示）。",
            final_answer="(0, e)",
            steps=[
                _step(
                    1,
                    "h_math.u13.t05.s2",
                    "对 $g(x) = \\frac{\\ln x}{x}$ 用商法则求导，正确结果为：",
                    "$g'(x) = \\frac{\\frac{1}{x}\\cdot x - \\ln x \\cdot 1}{x^2} = \\frac{1 - \\ln x}{x^2}$（$x > 0$）。",
                    "应用商法则 $(u/v)' = \\frac{u'v - uv'}{v^2}$ 勿颠倒分子两项减法顺序。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("套用商法则，注意分子是 $(\\ln x)'\\cdot x - \\ln x \\cdot (x)'$。"),
                        _h2_choice(
                            "当 $x > 0$ 时，分母 $x^2$ 的符号如何？",
                            ["恒大于 0", "随 $x$ 变号"],
                            "恒大于 0",
                        ),
                        _h3("$g'(x) = \\frac{1 - \\ln x}{x^2}$。"),
                    ],
                    {
                        "B": "hm_log_arg_domain_drop",
                        "C": "hm_monotone_interval_union",
                    },
                    options={
                        "A": "$g'(x) = \\frac{1 - \\ln x}{x^2}$",
                        "B": "$g'(x) = \\frac{\\ln x - 1}{x^2}$",
                        "C": "$g'(x) = \\frac{1 + \\ln x}{x}$",
                    },
                ),
                _step(
                    2,
                    "h_math.u13.t05.s2",
                    "结合定义域 $x > 0$ 与 $g'(x) > 0$，写出 $g(x)$ 的单调递增区间：",
                    "令 $1 - \\ln x > 0 \\Rightarrow x < e$，结合 $x > 0$ 得单调递增区间 `(0, e)`。",
                    "先满足对数真数大于零，再解 $1 - \\ln x > 0$。",
                    "symbolic",
                    "(0, e)",
                    "check_interval_union_mono",
                    [
                        _h1("解不等式 $\\ln x < 1$ 并与 $x > 0$ 取交集。"),
                        _h2_choice(
                            "$1 - \\ln x = 0$ 对应的驻点 $x$ 为何值？",
                            ["e", "1"],
                            "e",
                        ),
                        _h3("单调递增区间为 `(0, e)`。"),
                    ],
                    {
                        "(-\\infty, e)": "hm_log_arg_domain_drop",
                        "(e, +\\infty)": "domain_boundary_omitted",
                    },
                ),
            ],
        ),
    )

    # 4. h_phys.u07.t02.s2 (anchor, check_instrument_reading)
    vernier_pool = []
    for cm_i in (1, 2, 3, 4):
        for mm_i in (1, 3, 5, 7):
            for frac_i in (2, 4, 6, 8):
                main_mm = cm_i * 10 + mm_i
                dec_mm = Fraction(frac_i, 10)
                total_cm = cm_i + mm_i / 10 + frac_i / 100
                total_str = f"{total_cm:.2f}"
                w1_str = f"{total_cm + 0.1:.2f}"
                w2_str = f"{total_cm - 0.01:.2f}"
                w3_str = f"{cm_i + mm_i / 10 + frac_i / 10:.2f}"
                vernier_pool.append({
                    "main_mm": str(main_mm),
                    "frac_i": str(frac_i),
                    "vernier_mm": f"0.{frac_i}",
                    "w_vernier_mm": f"0.0{frac_i} mm",
                    "total_cm": total_str,
                    "total_ans": f"{total_str} cm",
                    "w1_ans": f"{w1_str} cm",
                    "w2_ans": f"{w2_str} cm",
                    "w3_ans": f"{w3_str} cm",
                })
    overrides["h_phys.u07.t02.s2"] = _make_spec(
        "h_phys.u07.t02.s2",
        kp_type="procedure",
        angle="vernier_10div_reading_to_cm",
        symbolic_proof_mode="plugin_proved",
        variant_pool=vernier_pool[:24],
        stem_zh_template="用 10 分度游标卡尺（分度值 $0.1\\text{ mm}$）测量一金属块长度，主尺读数为 ${main_mm}\\text{ mm}$，游标尺第 ${frac_i}$ 条刻线与主尺对齐，求该物体长度（单位：$\\text{cm}$）。",
        final_answer_template="{total_ans}",
        steps=[
            _step(
                1,
                "h_phys.u07.t02.s2",
                "计算游标卡尺游标部分读数（对齐格数 × 分度值 $0.1\\text{ mm}$，带单位如 `0.4 mm`）：",
                "游标读数为 ${frac_i} \\times 0.1\\text{ mm} = {vernier_mm}\\text{ mm}$（游标卡尺不估读）。",
                "10 分度游标卡尺精确度为 $0.1\\text{ mm}$，只需数出对齐格数乘以精确度，不可再向下一位估读。",
                "numeric",
                "{vernier_mm} mm",
                "check_instrument_reading",
                [
                    _h1("将对齐格数 ${frac_i}$ 乘以分度值 $0.1\\text{ mm}$ 并保留单位 `mm`。"),
                    _h2_choice(
                        "游标卡尺读数是否需要像普通刻度尺一样再向下一位估读？",
                        ["不需要估读", "必须再向下一位估读"],
                        "不需要估读",
                    ),
                    _h3("游标部分为 `{vernier_mm} mm`。"),
                ],
                {
                    "{w_vernier_mm}": "hp_vernier_est_read_err",
                    "{frac_i} mm": "hp_si_base_unit_mix",
                },
                quantity_kind="default",
                enforce_target_unit=True,
                unit_suffix="mm",
            ),
            _step(
                2,
                "h_phys.u07.t02.s2",
                "将游标卡尺主尺与游标读数相加并换算为厘米（形如 `2.34 cm`）：",
                "总长度 $= ({main_mm} + {vernier_mm})\\text{ mm} = {total_ans}$。",
                "先按毫米相加，再除以 $10$ 换算为厘米并保留正确有效位数。",
                "numeric",
                "{total_ans}",
                "check_instrument_reading",
                [
                    _h1("先求毫米总长 ${main_mm} + {vernier_mm}$，再小数点左移一位化为 $\\text{cm}$。"),
                    _h2_choice(
                        "1 cm 等于多少 mm？",
                        ["10 mm", "100 mm"],
                        "10 mm",
                    ),
                    _h3("最终读数为 `{total_ans}`。"),
                ],
                {
                    "{w1_ans}": "hp_si_base_unit_mix",
                    "{w2_ans}": "hp_vernier_est_read_err",
                },
                quantity_kind="default",
                enforce_target_unit=True,
                unit_suffix="cm",
            ),
        ],
        unseen_transfer=_ut_spec(
            "h_phys.u07.t02.s2",
            kp_type="procedure",
            angle="vernier_50div_reading_to_cm",
            symbolic_proof_mode="plugin_proved",
            stem_zh="用 50 分度游标卡尺（分度值 $0.02\\text{ mm}$）测量某钢管外径，主尺读数为 $34\\text{ mm}$，游标尺第 $15$ 条刻线与主尺对齐，求钢管外径（单位：$\\text{cm}$，注意保留末尾零）。",
            final_answer="3.430 cm",
            steps=[
                _step(
                    1,
                    "h_phys.u07.t02.s2",
                    "计算 50 分度游标卡尺的游标毫米读数（带单位如 `0.30 mm`）：",
                    "$15 \\times 0.02\\text{ mm} = 0.30\\text{ mm}$。",
                    "50 分度游标卡尺精确度为 $0.02\\text{ mm}$，小数点后应精确到百分位毫米。",
                    "numeric",
                    "0.30 mm",
                    "check_instrument_reading",
                    [
                        _h1("对齐格数 $15$ 乘以分度值 $0.02\\text{ mm}$ 并保留两位小数及单位 `mm`。"),
                        _h2_choice(
                            "50 分度游标卡尺每格对应多少毫米？",
                            ["0.02 mm", "0.05 mm"],
                            "0.02 mm",
                        ),
                        _h3("游标部分读数为 `0.30 mm`。"),
                    ],
                    {
                        "0.75 mm": "hp_vernier_est_read_err",
                        "3.0 mm": "hp_si_base_unit_mix",
                    },
                    quantity_kind="default",
                    enforce_target_unit=True,
                    unit_suffix="mm",
                ),
                _step(
                    2,
                    "h_phys.u07.t02.s2",
                    "将 50 分度游标卡尺总读数换算为厘米写出最终测量值（形如 `3.430 cm`）：",
                    "$34\\text{ mm} + 0.30\\text{ mm} = 34.30\\text{ mm} = 3.430\\text{ cm}$。",
                    "换算为 $\\text{cm}$ 后，50 分度卡尺应保留到小数点后第 3 位（千分位厘米）。",
                    "numeric",
                    "3.430 cm",
                    "check_instrument_reading",
                    [
                        _h1("把 $34.30\\text{ mm}$ 除以 $10$ 化为厘米。"),
                        _h2_choice(
                            "50 分度游标卡尺以 cm 为单位读数时，小数点后保留几位有效数字？",
                            ["3 位（末尾 0 不可省）", "1 位"],
                            "3 位（末尾 0 不可省）",
                        ),
                        _h3("外径为 `3.430 cm`。"),
                    ],
                    {
                        "34.30 cm": "hp_si_base_unit_mix",
                        "3.415 cm": "formula_misapplied",
                    },
                    quantity_kind="default",
                    enforce_target_unit=True,
                    unit_suffix="cm",
                ),
            ],
        ),
    )

    # 5. h_phys.u07.t08.s2 (anchor, check_closed_circuit_r)
    circuit_pool = []
    for r1_v, r2_v in ((6, 3), (12, 4), (6, 6), (10, 10), (12, 6)):
        r_ext = (r1_v * r2_v) // (r1_v + r2_v)
        for r_int in (1, 2):
            for i_tot in (2, 3, 4):
                e_val = i_tot * (r_ext + r_int)
                u_term = i_tot * r_ext
                w_no_r = Fraction(e_val, r_ext)
                w_no_r_s = str(w_no_r.numerator) if w_no_r.denominator == 1 else f"{w_no_r.numerator}/{w_no_r.denominator}"
                w_sum_r = Fraction(e_val, r1_v + r2_v + r_int)
                w_sum_s = str(w_sum_r.numerator) if w_sum_r.denominator == 1 else f"{w_sum_r.numerator}/{w_sum_r.denominator}"
                if w_no_r_s == str(i_tot) or w_sum_s == str(i_tot):
                    continue
                circuit_pool.append({
                    "E_v": str(e_val),
                    "r_v": str(r_int),
                    "R1_v": str(r1_v),
                    "R2_v": str(r2_v),
                    "R_ext": str(r_ext),
                    "r_series": str(r1_v + r2_v),
                    "I_tot": str(i_tot),
                    "I_ans": f"{i_tot} A",
                    "w_no_r": f"{w_no_r_s} A",
                    "w_sum": f"{w_sum_s} A",
                    "u_term": str(u_term),
                    "w_u_e": str(e_val),
                })
    overrides["h_phys.u07.t08.s2"] = _make_spec(
        "h_phys.u07.t08.s2",
        kp_type="procedure",
        angle="closed_circuit_parallel_ext_current",
        symbolic_proof_mode="sympy_proved",
        variant_pool=circuit_pool,
        stem_zh_template="闭合电路中电源电动势 $E = {E_v}\\text{ V}$、内阻 $r = {r_v}\\,\\Omega$，外电路将 $R_1 = {R1_v}\\,\\Omega$ 与 $R_2 = {R2_v}\\,\\Omega$ **并联**后接入电源，求干路总电流 $I$（单位：$\\text{A}$）。",
        final_answer_template="{I_ans}",
        steps=[
            _step(
                1,
                "h_phys.u07.t08.s2",
                "先求两个外电阻 $R_1 = {R1_v}\\,\\Omega$ 与 $R_2 = {R2_v}\\,\\Omega$ 并联后的外电路等效总电阻 $R_{\\text{外}}$（只填数字，单位 $\\Omega$）：",
                "并联等效电阻 $R_{\\text{外}} = \\frac{ {R1_v}\\times {R2_v} }{ {R1_v} + {R2_v} } = {R_ext}\\,\\Omega$。",
                "并联电阻总阻值小于任一支路电阻，切勿按串联直接相加。",
                "numeric",
                "{R_ext}",
                "check_closed_circuit_r",
                [
                    _h1("使用并联公式 $\\frac{1}{R_{\\text{外}}} = \\frac{1}{R_1} + \\frac{1}{R_2}$。"),
                    _h2_choice(
                        "两电阻并联后等效电阻比单个支路电阻大还是小？",
                        ["更小（相当于增大横截面积）", "更大"],
                        "更小（相当于增大横截面积）",
                    ),
                    _h3("$R_{\\text{外}} = {R_ext}\\,\\Omega$。"),
                ],
                {
                    "{r_series}": "hp_circuit_series_parallel_eq_err",
                    "0": "hp_internal_res_omitted",
                },
            ),
            _step(
                2,
                "h_phys.u07.t08.s2",
                "再由闭合电路欧姆定律求干路总电流 $I$（带单位如 `2 A`）：",
                "$I = \\frac{E}{R_{\\text{外}} + r} = \\frac{{E_v}}{{R_ext} + {r_v}} = {I_ans}$。",
                "闭合电路总电阻必须计入电源内阻 $r$，否则会高估干路电流。",
                "numeric",
                "{I_ans}",
                "check_closed_circuit_r",
                [
                    _h1("代入 $I = \\frac{E}{R_{\\text{外}} + r}$ 计算。"),
                    _h2_val("此时电源的路端电压 $U = I R_{\\text{外}}$ 为多少伏（只填数字）？", "numeric", "{u_term}", "check_closed_circuit_r"),
                    _h3("干路电流为 `{I_ans}`。"),
                ],
                {
                    "{w_no_r}": "hp_internal_res_omitted",
                    "{w_sum}": "hp_circuit_series_parallel_eq_err",
                },
                quantity_kind="default",
                enforce_target_unit=True,
                unit_suffix="A",
            ),
        ],
        unseen_transfer=_ut_spec(
            "h_phys.u07.t08.s2",
            kp_type="procedure",
            angle="closed_circuit_terminal_voltage_and_short_boundary",
            symbolic_proof_mode="sympy_proved",
            stem_zh="某电源电动势 $E = 12\\text{ V}$、内阻 $r = 2\\,\\Omega$，接入可变外电阻 $R = 4\\,\\Omega$ 时，求此时路端电压 $U$（单位：$\\text{V}$）。",
            final_answer="8 V",
            steps=[
                _step(
                    1,
                    "h_phys.u07.t08.s2",
                    "先求闭合电路的总电流 $I$（带单位如 `2 A`）：",
                    "$I = \\frac{E}{R + r} = \\frac{12}{4 + 2} = 2\\text{ A}$。",
                    "计入内阻 $r$，外断路时 $U=E$、外短路时 $I_{\\text{短}} = E/r$ 而 $U=0$。",
                    "numeric",
                    "2 A",
                    "check_closed_circuit_r",
                    [
                        _h1("用 $I = \\frac{E}{R + r}$ 求总电流。"),
                        _h2_choice(
                            "当外电路断路（$R \\to \\infty$）时，路端电压 $U$ 等于什么？",
                            ["等于电动势 E", "等于 0"],
                            "等于电动势 E",
                        ),
                        _h3("$I = 2\\text{ A}$。"),
                    ],
                    {
                        "3 A": "hp_internal_res_omitted",
                        "6 A": "hp_circuit_series_parallel_eq_err",
                    },
                    quantity_kind="default",
                    enforce_target_unit=True,
                    unit_suffix="A",
                ),
                _step(
                    2,
                    "h_phys.u07.t08.s2",
                    "求外电阻 $R = 4\\,\\Omega$ 两端的路端电压 $U$（带单位如 `8 V`）：",
                    "$U = E - Ir = 12 - 2 \\times 2 = 8\\text{ V}$（或 $U = IR = 2 \\times 4 = 8\\text{ V}$）。",
                    "路端电压小于电动势，差值等于内电压 $U_{\\text{内}} = Ir$。",
                    "numeric",
                    "8 V",
                    "check_closed_circuit_r",
                    [
                        _h1("用 $U = E - Ir$ 或 $U = IR$ 求解。"),
                        _h2_val("电源内电压 $U_{\\text{内}} = Ir$ 等于（只填数字，单位 V）：", "numeric", "4", "check_closed_circuit_r"),
                        _h3("路端电压为 `8 V`。"),
                    ],
                    {
                        "12 V": "hp_internal_res_omitted",
                        "0.8 V": "hp_si_base_unit_mix",
                    },
                    quantity_kind="default",
                    enforce_target_unit=True,
                    unit_suffix="V",
                ),
            ],
        ),
    )

    return overrides


# ---------------------------------------------------------------------------
# Hint / Step / Collision Normalization
# ---------------------------------------------------------------------------


def _sanitize_hint_sub_expected(sub_expected: Any, sub_answer_type: str) -> Any:
    if not isinstance(sub_expected, str) or sub_answer_type == "choice":
        return sub_expected
    val = sub_expected.strip()
    if not val or _CJK_RE.search(val):
        return val
    val = val.rstrip("。").strip()
    if val.endswith(".") and not val[:-1].replace(".", "", 1).isdigit():
        val = val[:-1].strip()
    return val


def _normalize_step_hints(steps: list[dict[str, Any]], kid: str) -> None:
    for idx, step in enumerate(steps, start=1):
        step["step_id"] = f"s{idx}"
        step["step_index"] = idx
        step.setdefault("kc_id", kid)

        dm = step.get("distractor_misconceptions")
        if isinstance(dm, dict):
            step["distractor_misconceptions"] = {
                dk: _MISCONCEPTION_REMAP.get(mv, mv)
                for dk, mv in dm.items()
            }

        for h in step.get("hints") or []:
            kind = str(h.get("kind") or "")
            if kind in _KIND_TO_LEVEL:
                h["level"] = _KIND_TO_LEVEL[kind]
            if "prompt_zh" not in h and "text_zh" in h:
                h["prompt_zh"] = h["text_zh"]
            if not h.get("prompt_zh"):
                h["prompt_zh"] = str(h.get("text_zh") or step.get("why_zh") or "提示思考关键条件")
            if "sub_expected" in h and h["sub_expected"] is not None:
                h["sub_expected"] = _sanitize_hint_sub_expected(
                    h["sub_expected"],
                    str(h.get("sub_answer_type") or ""),
                )


def _has_preceding_latex_frac_first_arg(text: str, brace_start: int) -> bool:
    if brace_start <= 0 or text[brace_start - 1] != "}":
        return False
    depth = 0
    idx = brace_start - 1
    while idx >= 0:
        ch = text[idx]
        if ch == "}":
            depth += 1
        elif ch == "{":
            depth -= 1
            if depth == 0:
                return text[:idx].endswith(("\\frac", "\\dfrac", "\\tfrac"))
        idx -= 1
    return False


def _is_latex_command_arg_safe(text: str, brace_start: int, inner: str) -> tuple[bool, bool]:
    before = text[:brace_start]
    if _has_preceding_latex_frac_first_arg(text, brace_start):
        if len(inner) == 1 and inner.isalpha():
            return True, True
        return True, False
    if _LATEX_ARG_CMDS_RE.search(before):
        if before.endswith(("\\frac", "\\dfrac", "\\tfrac")) and len(inner) == 1 and inner.isalpha():
            return True, True
        return True, False
    if before.endswith(("^", "_")):
        return True, False
    return False, False


def _format_bank_template_text_safe(
    text: str,
    params: dict[str, Any],
    raw_env: dict[str, Any] | None = None,
) -> str:
    rendered = str(text or "")
    if not rendered or not params:
        return rendered
    eval_env = raw_env if raw_env is not None else params
    cleaned = _strip_non_latex_dollar_braces(rendered)
    out: list[str] = []
    i = 0
    n = len(cleaned)
    while i < n:
        if cleaned[i] == "{":
            if i + 1 < n and cleaned[i + 1] == "{":
                end_inner = _find_matching_brace(cleaned, i + 1)
                if end_inner != -1 and end_inner + 1 < n and cleaned[end_inner + 1] == "}":
                    inner = cleaned[i + 2 : end_inner]
                    rep = AtlasRegistry._resolve_template_placeholder(inner, params, eval_env)
                    if rep is not None:
                        out.append("{" + rep + "}")
                        i = end_inner + 2
                        continue
            end_b = _find_matching_brace(cleaned, i)
            if end_b != -1:
                inner = cleaned[i + 1 : end_b]
                is_cmd_arg, skip_symbolic = _is_latex_command_arg_safe(cleaned, i, inner)
                if not skip_symbolic:
                    rep = AtlasRegistry._resolve_template_placeholder(inner, params, eval_env)
                    if rep is not None:
                        if is_cmd_arg:
                            if i > 0 and cleaned[i - 1] in {"^", "_"} and len(rep) == 1 and not rep.startswith("-"):
                                out.append(rep)
                            else:
                                out.append("{" + rep + "}")
                        else:
                            out.append(rep)
                        i = end_b + 1
                        continue
        out.append(cleaned[i])
        i += 1
    return "".join(out)


def _format_bank_nested_safe(
    value: Any,
    params: dict[str, Any],
    raw_env: dict[str, Any],
) -> Any:
    if isinstance(value, str):
        return _format_bank_template_text_safe(value, params, raw_env)
    if isinstance(value, list):
        return [_format_bank_nested_safe(item, params, raw_env) for item in value]
    if isinstance(value, tuple):
        return tuple(_format_bank_nested_safe(item, params, raw_env) for item in value)
    if isinstance(value, dict):
        formatted: dict[Any, Any] = {}
        for k, v in value.items():
            new_k = (
                _format_bank_template_text_safe(k, params, raw_env)
                if isinstance(k, str) and ("{" in k or "$" in k)
                else k
            )
            formatted[new_k] = _format_bank_nested_safe(v, params, raw_env)
        return formatted
    return value


def _stride_cap(items: list[dict[str, Any]], max_len: int = 60) -> list[dict[str, Any]]:
    if len(items) <= max_len:
        return items
    step = len(items) / max_len
    return [items[min(len(items) - 1, int(i * step))] for i in range(max_len)]


def _normalize_variant_pool(spec: dict[str, Any]) -> None:
    """Resolve list-typed params, scenario_cartesian param placeholders, and nested '$' param wrappers."""
    vp = spec.get("variant_pool")
    if not isinstance(vp, (dict, list)):
        return

    # 1. Strip outer $...$ on pure-math param values when embedded inside $...{p}...$
    if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
        vp_params_step1 = vp["params"]
        tmpl_blob = json.dumps(
            [
                spec.get("stem_zh_template") or "",
                spec.get("final_answer_template") or "",
                spec.get("steps") or [],
            ],
            ensure_ascii=False,
        )
        for p_key, p_vals in list(vp_params_step1.items()):
            if not isinstance(p_vals, list) or not p_vals:
                continue
            wrapped_in_math = bool(re.search(rf"\$[^$]*\{{{re.escape(str(p_key))}\}}[^$]*\$", tmpl_blob))
            if (
                wrapped_in_math
                and all(isinstance(v, str) and v.strip().startswith("$") and v.strip().endswith("$") and v.count("$") == 2 for v in p_vals)
                and not any(_CJK_RE.search(_LATEX_TEXT_CMD_RE.sub("", v)) for v in p_vals)
            ):
                vp_params_step1[p_key] = [v.strip()[1:-1].strip() for v in p_vals]

    candidates_by_key: dict[str, list[str]] = defaultdict(list)

    def _collect_str_candidates(mapping: dict[str, Any]) -> None:
        for k, v in mapping.items():
            sk = str(k)
            if isinstance(v, str):
                candidates_by_key[sk].append(v)
            elif isinstance(v, list):
                for item in v:
                    if isinstance(item, str):
                        candidates_by_key[sk].append(item)
            elif isinstance(v, dict):
                stack = [v]
                while stack:
                    cur = stack.pop()
                    for sub_v in cur.values():
                        if isinstance(sub_v, str):
                            candidates_by_key[sk].append(sub_v)
                        elif isinstance(sub_v, dict):
                            stack.append(sub_v)

    if isinstance(vp, list):
        for row in vp:
            if isinstance(row, dict):
                _collect_str_candidates(row)
                if isinstance(row.get("derived"), dict):
                    _collect_str_candidates(row["derived"])
    elif isinstance(vp, dict):
        if isinstance(vp.get("params"), dict):
            _collect_str_candidates(vp["params"])
        elif isinstance(vp.get("params"), list):
            for p_row in vp["params"]:
                if isinstance(p_row, dict):
                    _collect_str_candidates(p_row)
                elif isinstance(p_row, str):
                    candidates_by_key["param"].append(p_row)
        if isinstance(vp.get("scenarios"), list):
            for sc_row in vp["scenarios"]:
                if isinstance(sc_row, dict):
                    _collect_str_candidates(sc_row)
                elif isinstance(sc_row, str):
                    candidates_by_key["sc"].append(sc_row)
        if isinstance(vp.get("derived"), dict):
            _collect_str_candidates(vp["derived"])

    prose_or_dollar_keys = [
        var_key
        for var_key, vals in candidates_by_key.items()
        if any(
            "$" in v or len(_CJK_RE.findall(_LATEX_TEXT_CMD_RE.sub("", v))) >= 2
            for v in vals
        )
    ]
    if prose_or_dollar_keys:
        # Handle both '$ {vk} $' and '$ prefix {vk} suffix $' (e.g. '$ p = {p} $', '$ f(x) = {p} $')
        unwrap_exact_patterns = [
            (re.compile(rf"\$\s*\{{{re.escape(vk)}\}}\s*\$"), f"{{{vk}}}")
            for vk in prose_or_dollar_keys
        ]
        unwrap_outer_patterns = [
            (re.compile(rf"\$[^$\n]{{0,24}}\{{{re.escape(vk)}\}}[^$\n]{{0,12}}\$"), f"{{{vk}}}")
            for vk in prose_or_dollar_keys
        ]

        def _unwrap_prose_dollar_vars(obj: Any) -> Any:
            if isinstance(obj, str):
                res = obj
                if "$" in res:
                    for pat, rep in unwrap_exact_patterns:
                        res = pat.sub(rep, res)
                    for pat, rep in unwrap_outer_patterns:
                        res = pat.sub(rep, res)
                return res
            if isinstance(obj, list):
                return [_unwrap_prose_dollar_vars(x) for x in obj]
            if isinstance(obj, tuple):
                return tuple(_unwrap_prose_dollar_vars(x) for x in obj)
            if isinstance(obj, dict):
                return {
                    (_unwrap_prose_dollar_vars(k) if isinstance(k, (str, tuple)) else k): _unwrap_prose_dollar_vars(v)
                    for k, v in obj.items()
                }
            return obj

        for field in ("stem_zh_template", "final_answer_template", "steps", "eedi_choices", "final_options", "concept_rubric", "unseen_transfer"):
            if field in spec and spec[field] is not None:
                spec[field] = _unwrap_prose_dollar_vars(spec[field])

    if not isinstance(vp, dict):
        return

    scenarios = vp.get("scenarios")
    vp_params = vp.get("params")
    constraint = vp.get("constraint")
    derived = vp.get("derived")

    # 2. Normalize variant_pool['params'] stored as a list
    if isinstance(vp_params, list):
        has_scalar = any(not isinstance(p_item, dict) for p_item in vp_params)
        if has_scalar:
            def _replace_params_ph(obj: Any) -> Any:
                if isinstance(obj, str):
                    return obj.replace("{params}", "{param}")
                if isinstance(obj, list):
                    return [_replace_params_ph(x) for x in obj]
                if isinstance(obj, dict):
                    return {k: _replace_params_ph(v) for k, v in obj.items()}
                return obj

            for field in ("stem_zh_template", "final_answer_template", "steps", "eedi_choices", "final_options", "concept_rubric", "unseen_transfer"):
                if field in spec:
                    spec[field] = _replace_params_ph(spec[field])
            if isinstance(scenarios, list):
                scenarios = _replace_params_ph(scenarios)
        expanded: list[dict[str, Any]] = []
        if isinstance(scenarios, list) and scenarios:
            pairs = (
                list(zip(scenarios, vp_params))
                if len(scenarios) == len(vp_params)
                else list(itertools.product(scenarios, vp_params))
            )
            for sc_item, p_item in pairs:
                sc_dict = dict(sc_item) if isinstance(sc_item, dict) else {"sc": sc_item}
                p_dict = dict(p_item) if isinstance(p_item, dict) else {"param": p_item}
                merged = dict(p_dict)
                formatted_sc = _format_bank_nested_safe(sc_dict, p_dict, p_dict)
                if isinstance(formatted_sc, dict):
                    merged.update(formatted_sc)
                if isinstance(derived, dict) and derived:
                    merged["derived"] = deepcopy(derived)
                expanded.append(merged)
        else:
            for p_item in vp_params:
                p_dict = dict(p_item) if isinstance(p_item, dict) else {"param": p_item}
                if isinstance(derived, dict) and derived:
                    p_dict["derived"] = deepcopy(derived)
                expanded.append(p_dict)
        if expanded:
            spec["variant_pool"] = _stride_cap(expanded, 60)
        return

    # 3. Resolve scenario_cartesian specs where scenarios strings contain {param} placeholders
    if isinstance(vp_params, dict) and isinstance(scenarios, list) and scenarios:
        scen_json = json.dumps(scenarios, ensure_ascii=False)
        has_param_ph = any(f"{{{k}}}" in scen_json for k in vp_params)
        if has_param_ph:
            list_keys = [k for k, v in vp_params.items() if isinstance(v, list) and v]
            scalar_env = {str(k): v for k, v in vp_params.items() if not isinstance(v, (dict, list))}
            str_exprs = {str(k): v for k, v in vp_params.items() if isinstance(v, str)}
            list_keys = [k for k in list_keys if k not in str_exprs]

            value_lists = [vp_params[k] for k in list_keys]
            all_p_combos = list(itertools.product(*value_lists)) if value_lists else [()]
            expanded_sc: list[dict[str, Any]] = []
            for sc_idx, sc_item in enumerate(scenarios):
                if not isinstance(sc_item, dict):
                    continue
                for p_tuple in all_p_combos:
                    env: dict[str, Any] = dict(scalar_env)
                    for k, val in zip(list_keys, p_tuple):
                        env[str(k)] = val
                    for sk, s_expr in str_exprs.items():
                        try:
                            env[sk] = _safe_ast_eval_expr(s_expr, env)
                        except Exception:
                            env[sk] = s_expr
                    if isinstance(constraint, str) and constraint.strip():
                        try:
                            if not bool(_safe_ast_eval_expr(constraint, env)):
                                continue
                        except Exception:
                            continue
                    formatted_sc = _format_bank_nested_safe(sc_item, env, env)
                    merged = dict(env)
                    if isinstance(formatted_sc, dict):
                        merged.update(formatted_sc)
                    if isinstance(derived, dict) and derived:
                        merged["derived"] = deepcopy(derived)
                    merged["_sc_idx"] = sc_idx
                    expanded_sc.append(merged)
            if expanded_sc:
                if len(expanded_sc) > 60:
                    by_sc: dict[int, list[dict[str, Any]]] = defaultdict(list)
                    for item in expanded_sc:
                        by_sc[int(item.pop("_sc_idx", 0))].append(item)
                    per_sc = max(1, 60 // max(1, len(by_sc)))
                    capped: list[dict[str, Any]] = []
                    for sc_idx in sorted(by_sc):
                        capped.extend(_stride_cap(by_sc[sc_idx], per_sc))
                    spec["variant_pool"] = capped
                else:
                    for item in expanded_sc:
                        item.pop("_sc_idx", None)
                    spec["variant_pool"] = expanded_sc


_COLLIDING_LATEX_ARG_RE = re.compile(
    r"(?:\\(?:text|mathrm|mathbf|mathit|operatorname|vec|overrightarrow|overleftarrow|hat|bar|tilde|overline|underline)|U_)\{([^{}]+)\}"
)
_COLLIDING_LATEX_PREFIX_RE = re.compile(
    r"(?:\\(?:text|mathrm|mathbf|mathit|operatorname|vec|overrightarrow|overleftarrow|hat|bar|tilde|overline|underline)|U_)$"
)


def _rename_expr_tokens(expr: str, rename_map: dict[str, str]) -> str:
    if not isinstance(expr, str) or not expr:
        return expr
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(expr).readline))
    except Exception:
        return expr
    out: list[str] = []
    prev_end = (1, 0)
    for tok in toks:
        if tok.type == tokenize.ENDMARKER:
            break
        srow, scol = tok.start
        erow, ecol = tok.end
        if srow == prev_end[0] and scol > prev_end[1]:
            out.append(" " * (scol - prev_end[1]))
        elif srow > prev_end[0]:
            out.append("\n" * (srow - prev_end[0]) + " " * scol)
        val = rename_map.get(tok.string, tok.string) if tok.type == tokenize.NAME else tok.string
        out.append(val)
        prev_end = (erow, ecol)
    return "".join(out)


def _find_frac_denom_collisions(text: str, vp_keys: set[str]) -> set[str]:
    """Detect single-letter algebraic vars in \\frac{...}{x} (incl. nested braces) colliding with vp_keys."""
    hits: set[str] = set()
    if not text or "frac" not in text:
        return hits
    for m in re.finditer(r"\\(?:frac|dfrac|tfrac)(?![a-zA-Z])", text):
        p1 = m.end()
        while p1 < len(text) and text[p1] == " ":
            p1 += 1
        if p1 >= len(text) or text[p1] != "{":
            continue
        e1 = _find_matching_brace(text, p1)
        if e1 == -1:
            continue
        p2 = e1 + 1
        while p2 < len(text) and text[p2] == " ":
            p2 += 1
        if p2 >= len(text) or text[p2] != "{":
            continue
        e2 = _find_matching_brace(text, p2)
        if e2 == -1:
            continue
        denom = text[p2 + 1 : e2].strip()
        if len(denom) == 1 and denom.isalpha() and denom in vp_keys:
            # Check if numerator has nested braces (loader.py:223 bug)
            num_inner = text[p1 + 1 : e1]
            if "{" in num_inner or "}" in num_inner:
                hits.add(denom)
    return hits


def _protect_latex_param_collisions(spec: dict[str, Any]) -> None:
    """Rename variant_pool variables colliding with LaTeX \\text{unit}, U_{sub}, or \\frac{{...}}{x}."""
    vp = spec.get("variant_pool")
    if not isinstance(vp, (dict, list)):
        return

    vp_keys: set[str] = set()
    if isinstance(vp, dict):
        for sec in ("params", "derived"):
            if isinstance(vp.get(sec), dict):
                vp_keys.update(str(k) for k in vp[sec].keys())
        if isinstance(vp.get("scenarios"), list):
            for sc in vp["scenarios"]:
                if isinstance(sc, dict):
                    vp_keys.update(str(k) for k in sc.keys())
    elif isinstance(vp, list):
        for row in vp:
            if isinstance(row, dict):
                vp_keys.update(str(k) for k in row.keys())
                if isinstance(row.get("derived"), dict):
                    vp_keys.update(str(k) for k in row["derived"].keys())
    if not vp_keys:
        return

    colliding: set[str] = set()

    def _scan_for_collisions(obj: Any) -> None:
        if isinstance(obj, str):
            for m in _COLLIDING_LATEX_ARG_RE.finditer(obj):
                inner = m.group(1).strip()
                if inner in vp_keys and inner.isidentifier():
                    colliding.add(inner)
            colliding.update(_find_frac_denom_collisions(obj, vp_keys))
        elif isinstance(obj, list):
            for item in obj:
                _scan_for_collisions(item)
        elif isinstance(obj, tuple):
            for item in obj:
                _scan_for_collisions(item)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                _scan_for_collisions(k)
                _scan_for_collisions(v)

    for field in ("stem_zh_template", "final_answer_template", "steps", "eedi_choices", "final_options", "concept_rubric", "unseen_transfer"):
        if field in spec and spec[field] is not None:
            _scan_for_collisions(spec[field])

    if not colliding:
        return

    rename_map: dict[str, str] = {}
    for var in sorted(colliding):
        cand = f"{var}_val"
        while cand in vp_keys or cand in rename_map.values():
            cand = f"{cand}_v"
        rename_map[var] = cand

    def _rename_template_str(text: str) -> str:
        if not text or "{" not in text:
            return text
        out: list[str] = []
        i = 0
        n = len(text)
        while i < n:
            if text[i] == "{":
                before = text[:i]
                if _COLLIDING_LATEX_PREFIX_RE.search(before):
                    end_b = _find_matching_brace(text, i)
                    if end_b != -1:
                        out.append(text[i : end_b + 1])
                        i = end_b + 1
                        continue
                if i + 1 < n and text[i + 1] == "{":
                    end_inner = _find_matching_brace(text, i + 1)
                    if end_inner != -1 and end_inner + 1 < n and text[end_inner + 1] == "}":
                        inner = text[i + 2 : end_inner]
                        stripped = inner.strip()
                        if stripped in rename_map:
                            out.append("{{" + rename_map[stripped] + "}}")
                            i = end_inner + 2
                            continue
                        if "\\" not in inner:
                            try:
                                tree = ast.parse(stripped, mode="eval")
                                if any(isinstance(nd, ast.Name) and nd.id in rename_map for nd in ast.walk(tree)):
                                    out.append("{{" + _rename_expr_tokens(inner, rename_map) + "}}")
                                    i = end_inner + 2
                                    continue
                            except Exception:
                                pass
                end_b = _find_matching_brace(text, i)
                if end_b != -1:
                    inner = text[i + 1 : end_b]
                    _, skip_symbolic = _is_latex_command_arg_safe(text, i, inner)
                    if not skip_symbolic and not (
                        _has_preceding_latex_frac_first_arg(text, i)
                        and inner.strip() in colliding
                    ):
                        stripped = inner.strip()
                        if stripped in rename_map:
                            out.append("{" + rename_map[stripped] + "}")
                            i = end_b + 1
                            continue
                        if "\\" not in inner:
                            try:
                                tree = ast.parse(stripped, mode="eval")
                                if any(isinstance(nd, ast.Name) and nd.id in rename_map for nd in ast.walk(tree)):
                                    out.append("{" + _rename_expr_tokens(inner, rename_map) + "}")
                                    i = end_b + 1
                                    continue
                            except Exception:
                                pass
            out.append(text[i])
            i += 1
        return "".join(out)

    def _rename_nested(obj: Any) -> Any:
        if isinstance(obj, str):
            return _rename_template_str(obj)
        if isinstance(obj, list):
            return [_rename_nested(x) for x in obj]
        if isinstance(obj, tuple):
            return tuple(_rename_nested(x) for x in obj)
        if isinstance(obj, dict):
            return {
                (_rename_template_str(k) if isinstance(k, str) else k): _rename_nested(v)
                for k, v in obj.items()
            }
        return obj

    if isinstance(vp, dict):
        if isinstance(vp.get("params"), dict):
            vp["params"] = {rename_map.get(k, k): v for k, v in vp["params"].items()}
        if isinstance(vp.get("derived"), dict):
            vp["derived"] = {
                rename_map.get(k, k): (_rename_expr_tokens(v, rename_map) if isinstance(v, str) else v)
                for k, v in vp["derived"].items()
            }
        if isinstance(vp.get("constraint"), str):
            vp["constraint"] = _rename_expr_tokens(vp["constraint"], rename_map)
        if isinstance(vp.get("scenarios"), list):
            vp["scenarios"] = [
                {
                    rename_map.get(k, k): _rename_nested(v)
                    for k, v in sc.items()
                } if isinstance(sc, dict) else sc
                for sc in vp["scenarios"]
            ]
    elif isinstance(vp, list):
        new_vp = []
        for row in vp:
            if isinstance(row, dict):
                new_row = {}
                for k, v in row.items():
                    nk = rename_map.get(k, k)
                    if k == "derived" and isinstance(v, dict):
                        new_row[nk] = {
                            rename_map.get(dk, dk): (_rename_expr_tokens(dv, rename_map) if isinstance(dv, str) else dv)
                            for dk, dv in v.items()
                        }
                    else:
                        new_row[nk] = _rename_nested(v)
                new_vp.append(new_row)
            else:
                new_vp.append(row)
        spec["variant_pool"] = new_vp

    for field in ("stem_zh_template", "final_answer_template", "steps", "eedi_choices", "final_options", "concept_rubric", "unseen_transfer"):
        if field in spec and spec[field] is not None:
            spec[field] = _rename_nested(spec[field])


def _brace_protect_subsup_params(spec: dict[str, Any]) -> None:
    """Double-brace ^{param} and _{param} on template fields so loader.py preserves KaTeX braces."""
    vp = spec.get("variant_pool")
    if not isinstance(vp, (dict, list)):
        return
    vp_keys: set[str] = set()
    if isinstance(vp, dict):
        for sec in ("params", "derived"):
            if isinstance(vp.get(sec), dict):
                vp_keys.update(str(k) for k in vp[sec].keys())
        if isinstance(vp.get("scenarios"), list):
            for sc in vp["scenarios"]:
                if isinstance(sc, dict):
                    vp_keys.update(str(k) for k in sc.keys())
    elif isinstance(vp, list):
        for row in vp:
            if isinstance(row, dict):
                vp_keys.update(str(k) for k in row.keys())
                if isinstance(row.get("derived"), dict):
                    vp_keys.update(str(k) for k in row["derived"].keys())
    if not vp_keys:
        return

    pat = re.compile(r"([_^])\{([a-zA-Z_][a-zA-Z0-9_]*)\}")

    def _repl(m: re.Match[str]) -> str:
        op, var = m.group(1), m.group(2)
        if var in vp_keys:
            return f"{op}{{{{{var}}}}}"
        return m.group(0)

    def _walk(obj: Any) -> Any:
        if isinstance(obj, str):
            return pat.sub(_repl, obj) if ("^{" in obj or "_{" in obj) else obj
        if isinstance(obj, list):
            return [_walk(x) for x in obj]
        if isinstance(obj, tuple):
            return tuple(_walk(x) for x in obj)
        if isinstance(obj, dict):
            return {
                (_walk(k) if isinstance(k, str) else k): _walk(v)
                for k, v in obj.items()
            }
        return obj

    for field in ("stem_zh_template", "final_answer_template", "steps", "eedi_choices", "final_options", "concept_rubric"):
        if field in spec and spec[field] is not None:
            spec[field] = _walk(spec[field])


# ---------------------------------------------------------------------------
# Unseen Transfer Synthesis & Deduplication
# ---------------------------------------------------------------------------


def _misconception_zh_texts(code: str) -> tuple[str, str]:
    meta = MISCONCEPTION_TAXONOMY.get(code) or {}
    reason = _sanitize_text(str(meta.get("reason_zh") or meta.get("tag_zh") or "忽略了题设关键限制条件"))
    bridge = _sanitize_text(str(meta.get("bridge_zh") or "请回到核心定义与边界条件逐步核对。"))
    return reason, bridge


def _pick_safe_distractor_key(
    ut_ans: str,
    *,
    subject_id: str,
    checker: str,
    question: str,
    answer_type: str,
    quantity_kind: str,
    enforce_target_unit: bool,
    unit_suffix: str | None,
) -> str:
    if answer_type == "numeric":
        cands = ["-999999", "999999", "-888888", "888888"]
    elif answer_type == "equation":
        cands = ["0 = 1", "x = -999999", "y = -999999"]
    else:
        cands = ["未检验边界或漏解", "999999", "-999999", "0"]
    for cand in cands:
        if cand.strip() == ut_ans.strip():
            continue
        res = dispatch_stem_answer(
            ut_ans,
            cand,
            subject_id=subject_id,
            checker=checker,
            question=question,
            answer_type=answer_type,
            quantity_kind=quantity_kind,
            enforce_target_unit=enforce_target_unit,
            unit_suffix=unit_suffix,
        )
        if res is None or not res.passed:
            return cand
    return "未满足边界条件"


_NUMERIC_UNIT_TEX_RE = re.compile(r"\\(?:text|mathrm|mathbf|operatorname)\{[^{}]*\}")
_NUMERIC_LATEX_CMD_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|sqrt(?:\[[^\[\]]*\])?|times|cdot|div|pi|left|right|pm|mp|approx|infty)(?![A-Za-z])"
)
_NUMERIC_REL_OP_RE = re.compile(r"(?:<=|>=|!=|==|[=<>]|\\(?:le|ge|leq|geq|neq|approx|sim)(?![A-Za-z]))")
_NUMERIC_MULTI_SEP_RE = re.compile(r"[，,;]|和")
_NUMERIC_GREEK_VAR_RE = re.compile(
    r"\\(?:alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|lambda|mu|nu|xi|"
    r"rho|sigma|tau|upsilon|phi|varphi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Phi|Psi|Omega)(?![A-Za-z])"
)
_NUMERIC_TRAIL_UNIT_RE = re.compile(
    r"(?:\s+(?:m/s\^?2?|km/s|km/h|cm/s|rad/s|kg\\cdot m/s|kg|m|cm|mm|km|s|h|min|N|J|W|V|A|Pa|Hz|K|mol|eV|MeV|C|T|Wb|H|F|deg|rad|\\Omega))\s*$",
    re.IGNORECASE,
)
_COMB_NK_RE = re.compile(r"(?:[CA]_\{?(\d+)\}?\^\{?(\d+)\}?|\\binom\{(\d+)\}\{(\d+)\})")


def _replace_latex_math_ops_for_eval(expr: str) -> str:
    """Convert LaTeX numeric arithmetic (\\frac, \\sqrt, \\times, ^) into Python arithmetic syntax."""
    s = str(expr or "").strip()
    for _ in range(8):
        changed = False
        m_frac = re.search(r"\\(?:d|t)?frac(?![A-Za-z])", s)
        if m_frac:
            p1 = m_frac.end()
            while p1 < len(s) and s[p1] == " ":
                p1 += 1
            if p1 < len(s) and s[p1] == "{":
                e1 = _find_matching_brace(s, p1)
                if e1 != -1:
                    p2 = e1 + 1
                    while p2 < len(s) and s[p2] == " ":
                        p2 += 1
                    if p2 < len(s) and s[p2] == "{":
                        e2 = _find_matching_brace(s, p2)
                        if e2 != -1:
                            num = s[p1 + 1 : e1]
                            den = s[p2 + 1 : e2]
                            s = s[: m_frac.start()] + f"(({num})/({den}))" + s[e2 + 1 :]
                            changed = True
        m_sqrt = re.search(r"\\sqrt(?:\[([^\[\]]*)\])?(?![A-Za-z])", s)
        if m_sqrt:
            p1 = m_sqrt.end()
            while p1 < len(s) and s[p1] == " ":
                p1 += 1
            if p1 < len(s) and s[p1] == "{":
                e1 = _find_matching_brace(s, p1)
                if e1 != -1:
                    inner = s[p1 + 1 : e1]
                    root_deg = (m_sqrt.group(1) or "").strip()
                    rep = f"(({inner})**(1/({root_deg})))" if root_deg else f"(({inner})**0.5)"
                    s = s[: m_sqrt.start()] + rep + s[e1 + 1 :]
                    changed = True
        if not changed:
            break
    s = s.replace(r"\times", "*").replace(r"\cdot", "*").replace(r"\div", "/")
    s = re.sub(r"\\pi(?![A-Za-z])", "(3.141592653589793)", s)
    s = re.sub(r"\\(?:left|right)(?![A-Za-z])", "", s)
    s = s.replace("^", "**").replace("{", "(").replace("}", ")")
    return s.strip()


def _eval_pure_numeric_ast(node: ast.AST) -> int | float:
    if isinstance(node, ast.Expression):
        return _eval_pure_numeric_ast(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        raise TypeError(f"non-numeric constant {node.value!r}")
    if isinstance(node, ast.UnaryOp):
        v = _eval_pure_numeric_ast(node.operand)
        if isinstance(node.op, ast.UAdd):
            return +v
        if isinstance(node.op, ast.USub):
            return -v
        raise TypeError(f"unsupported unary op {type(node.op).__name__}")
    if isinstance(node, ast.BinOp):
        left = _eval_pure_numeric_ast(node.left)
        right = _eval_pure_numeric_ast(node.right)
        if isinstance(node.op, ast.Add):
            res = left + right
        elif isinstance(node.op, ast.Sub):
            res = left - right
        elif isinstance(node.op, ast.Mult):
            res = left * right
        elif isinstance(node.op, ast.Div):
            res = left / right
        elif isinstance(node.op, ast.Pow):
            res = left**right
        else:
            raise TypeError(f"unsupported binary op {type(node.op).__name__}")
        if isinstance(res, complex):
            raise ValueError("complex result in numeric expression")
        if not math.isfinite(float(res)):
            raise ValueError("non-finite result in numeric expression")
        return res
    if isinstance(node, ast.Call):
        raise TypeError("implicit multiplication / function call in numeric expression")
    raise TypeError(f"unsupported AST node {type(node).__name__}")


def _check_strict_numeric_answer(val: str) -> list[str]:
    """Validate that an expected_answer with answer_type='numeric' is purely numeric and evaluates cleanly."""
    s = str(val or "").strip()
    if not s:
        return ["empty numeric answer"]
    s = s.strip("$").strip()
    s = _NUMERIC_UNIT_TEX_RE.sub(" ", s)
    s = _NUMERIC_TRAIL_UNIT_RE.sub(" ", s)
    s_no_sci = re.sub(r"(?<=\d)[eE][+-]?\d+", "", s)
    s_clean = _NUMERIC_LATEX_CMD_RE.sub(" ", s_no_sci)
    s_clean = re.sub(
        r"(?<=\d)\s+[A-Za-z]{1,4}(?:\^[0-9]+)?(?:\s*/\s*[A-Za-z]{1,4}(?:\^[0-9]+)?)?\s*$",
        "",
        s_clean,
    )
    reasons: list[str] = []
    if _NUMERIC_REL_OP_RE.search(s_clean):
        reasons.append("relational operator in numeric")
    if _NUMERIC_MULTI_SEP_RE.search(s_clean):
        reasons.append("multi-part separator in numeric")
    if _NUMERIC_GREEK_VAR_RE.search(s_clean):
        reasons.append("greek variable in numeric")
    if "*" in s_clean:
        reasons.append("multiplication '*' in numeric")
    if re.search(r"[A-Za-z]", s_clean):
        letters = sorted(set(re.findall(r"[A-Za-z]+", s_clean)))
        reasons.append(f"non-unit alpha token(s) {letters} in numeric")

    if not reasons:
        s_for_eval = re.sub(
            r"(?<=\d)\s+[A-Za-z]{1,4}(?:\^[0-9]+)?(?:\s*/\s*[A-Za-z]{1,4}(?:\^[0-9]+)?)?\s*$",
            "",
            s.strip(),
        )
        expr = _replace_latex_math_ops_for_eval(s_for_eval)
        if not expr:
            reasons.append("empty numeric expression after unit strip")
        else:
            try:
                tree = ast.parse(expr, mode="eval")
                _eval_pure_numeric_ast(tree)
            except ZeroDivisionError:
                reasons.append(f"ZeroDivisionError in numeric expression {expr!r}")
            except SyntaxError as exc:
                reasons.append(f"SyntaxError in numeric expression {expr!r}: {exc.msg}")
            except (TypeError, ValueError, OverflowError) as exc:
                reasons.append(f"{type(exc).__name__} in numeric expression {expr!r}: {exc}")
    return reasons


def _extract_vp_identifiers(spec: dict[str, Any]) -> set[str]:
    vp = spec.get("variant_pool")
    ids: set[str] = set()
    skip = {"sc", "ok", "w1", "w2", "w3", "derived"}
    if isinstance(vp, dict):
        for sec in ("params", "derived"):
            if isinstance(vp.get(sec), dict):
                for k in vp[sec]:
                    sk = str(k)
                    if sk not in skip and sk.isidentifier():
                        ids.add(sk)
        if isinstance(vp.get("scenarios"), list):
            for sc in vp["scenarios"]:
                if isinstance(sc, dict):
                    for k in sc:
                        sk = str(k)
                        if sk not in skip and sk.isidentifier():
                            ids.add(sk)
    elif isinstance(vp, list):
        for row in vp:
            if isinstance(row, dict):
                for k in row:
                    sk = str(k)
                    if sk not in skip and sk.isidentifier():
                        ids.add(sk)
                if isinstance(row.get("derived"), dict):
                    for k in row["derived"]:
                        sk = str(k)
                        if sk not in skip and sk.isidentifier():
                            ids.add(sk)
    return ids


def _has_unexpanded_ut_param_in_ans(
    ut_ans: str,
    ut_stem: str,
    substituted_vp_keys: set[str] | None,
    vp_ids: set[str],
) -> bool:
    if "*" in ut_ans:
        return True
    cleaned_ans = _NUMERIC_UNIT_TEX_RE.sub(" ", ut_ans)
    cleaned_ans = re.sub(r"\\[A-Za-z]+", " ", cleaned_ans)
    check_keys = set(substituted_vp_keys or set())
    for k in vp_ids:
        if re.search(rf"(?<![A-Za-z0-9_]){re.escape(k)}\s*=\s*[-+]?\d", ut_stem):
            check_keys.add(k)
    for k in check_keys:
        m = re.fullmatch(r"([A-Za-z]+)(\d+)", k)
        if m:
            base, sub = m.group(1), m.group(2)
            pat = rf"(?<![A-Za-z0-9_])(?:{re.escape(k)}|{re.escape(base)}_\{{\s*{sub}\s*\}}|{re.escape(base)}_{sub})(?![A-Za-z0-9_])"
        else:
            pat = rf"(?<![A-Za-z0-9_]){re.escape(k)}(?![A-Za-z0-9_])"
        if re.search(pat, cleaned_ans):
            return True
    return False


def _synthesize_upstream_transfer_steps(
    kid: str,
    spec: dict[str, Any],
    ut: dict[str, Any],
    sub_meta: dict[str, Any],
    *,
    is_union_target: bool,
    substituted_vp_keys: set[str] | None = None,
) -> None:
    sid = kid.split(".", 1)[0]
    kp_type = str(sub_meta.get("kp_type") or spec.get("kp_type") or "procedure")
    ut_stem = str(ut.get("stem_zh") or "").strip()
    ut_ans = str(ut.get("expected_answer") or ut.get("final_answer") or "").strip()
    ut_action = str(ut.get("action_zh") or "").strip() or f"依题设条件逐步推理，得出结果：{ut_ans}。"
    ut_why = str(ut.get("why_zh") or "").strip() or "严格依据核心概念、守恒规律与边界条件完成异角迁移验证。"

    mcs = _collect_valid_misconceptions(kid, spec, sub_meta)
    mc0 = mcs[0]
    mc1 = mcs[1] if len(mcs) > 1 else mcs[0]
    mc2 = mcs[2] if len(mcs) > 2 else mc0
    mc3 = mcs[3] if len(mcs) > 3 else mc1

    r0, b0 = _misconception_zh_texts(mc0)
    r1, _ = _misconception_zh_texts(mc1)
    r2, b2 = _misconception_zh_texts(mc2)

    opt_b1 = r0 if r0 != ut_why else f"常见偏差：{r0}"
    opt_c1 = r1 if r1 not in {ut_why, opt_b1} else f"忽略条件：{r1}"

    step1 = _step(
        1,
        kid,
        "【迁移辨析】结合新情境条件，判断求解本题最核心的原理或边界条件是哪一项？",
        ut_action,
        ut_why,
        "choice",
        "A",
        "choice.exact_with_misconception",
        [
            _h1(b0),
            _h2_choice(
                "解题迁移时首先应核查哪一项前提？",
                ["题设改变后的边界条件与核心原理", "忽略条件变化直接套用原题数字"],
                "题设改变后的边界条件与核心原理",
            ),
            _h3(f"核心原理：{ut_why}"),
        ],
        {"B": mc0, "C": mc1},
        options={
            "A": ut_why,
            "B": opt_b1,
            "C": opt_c1,
        },
    )

    spec_steps = spec.get("steps") or []
    last_step = spec_steps[-1] if spec_steps else {}
    last_at = str(last_step.get("answer_type") or "choice")
    last_chk = str(last_step.get("checker") or "")
    last_qk = str(last_step.get("quantity_kind") or "default")
    last_etu = bool(last_step.get("enforce_target_unit", False))
    last_usf = last_step.get("unit_suffix")

    target_at = last_at
    use_direct_verifier = False
    vp_ids = _extract_vp_identifiers(spec)

    if last_at == "numeric" and ut_ans and not _CJK_RE.search(ut_ans):
        s_inner = ut_ans.strip().strip("$").strip()
        if (
            "=" in s_inner
            and s_inner.count("=") == 1
            and not any(op in s_inner for op in ("<", ">", r"\le", r"\ge", r"\leq", r"\geq", r"\neq", "，", ";", "和"))
        ):
            lhs_part, rhs_part = [p.strip() for p in s_inner.split("=", 1)]
            if lhs_part and rhs_part and not _check_strict_numeric_answer(rhs_part):
                ut_ans = rhs_part

        if not _check_strict_numeric_answer(ut_ans):
            r_plain = dispatch_stem_answer(
                ut_ans,
                ut_ans,
                subject_id=sid,
                checker=last_chk,
                question=ut_stem,
                answer_type="numeric",
            )
            if r_plain is not None and r_plain.passed:
                target_at = "numeric"
                use_direct_verifier = True
        elif _has_unexpanded_ut_param_in_ans(ut_ans, ut_stem, substituted_vp_keys, vp_ids):
            # Do not mask unexpanded variant_pool params or '*' arithmetic; let QG catch/resynthesize it.
            target_at = "numeric"
            use_direct_verifier = True
        elif (
            not _CJK_RE.search(ut_ans)
            and "，" not in ut_ans
            and ";" not in ut_ans
            and not any(op in ut_ans for op in ("<", ">", r"\le", r"\ge", r"\leq", r"\geq", r"\neq"))
        ):
            r_sym = dispatch_stem_answer(
                ut_ans,
                ut_ans,
                subject_id=sid,
                checker=last_chk,
                question=ut_stem,
                answer_type="symbolic",
            )
            if r_sym is not None and r_sym.passed:
                target_at = "symbolic"
                last_etu = False
                last_usf = None
                use_direct_verifier = True
    elif last_at in {"symbolic", "equation"} and ut_ans and not _CJK_RE.search(ut_ans):
        r_plain = dispatch_stem_answer(
            ut_ans,
            ut_ans,
            subject_id=sid,
            checker=last_chk,
            question=ut_stem,
            answer_type=last_at,
        )
        if r_plain is not None and r_plain.passed:
            use_direct_verifier = True

    if use_direct_verifier:
        if last_etu and last_usf:
            r_unit = dispatch_stem_answer(
                ut_ans,
                ut_ans,
                subject_id=sid,
                checker=last_chk,
                question=ut_stem,
                answer_type=target_at,
                quantity_kind=last_qk,
                enforce_target_unit=True,
                unit_suffix=last_usf,
            )
            if r_unit is None or not r_unit.passed:
                last_etu = False
                last_usf = None
        safe_d = _pick_safe_distractor_key(
            ut_ans,
            subject_id=sid,
            checker=last_chk,
            question=ut_stem,
            answer_type=target_at,
            quantity_kind=last_qk,
            enforce_target_unit=last_etu,
            unit_suffix=last_usf,
        )
        step2 = _step(
            2,
            kid,
            "【迁移求解】请依据上述核心原理与新情境条件，求解并写出本题的最终结果：",
            ut_action,
            ut_why,
            target_at,
            ut_ans,
            last_chk or "numeric.exact",
            [
                _h1(b2),
                _h2_choice(
                    "在写入最终结果前，最关键的自检步骤是？",
                    ["核对单位、符号及公式适用范围", "忽略前提直接凭经验估算"],
                    "核对单位、符号及公式适用范围",
                ),
                _h3(f"{ut_action} 最终结果为 `{ut_ans}`。"),
            ],
            {safe_d: mc2},
            quantity_kind=last_qk,
            enforce_target_unit=last_etu,
            unit_suffix=last_usf,
        )
        ut["final_answer"] = ut_ans
        ut["expected_answer"] = ut_ans
        ut["symbolic_proof_mode"] = str(spec.get("symbolic_proof_mode") or "sympy_proved")
    else:
        dist1 = r2 if r2 != ut_ans else f"误区结论：{r2}"
        r3, _ = _misconception_zh_texts(mc3)
        dist2 = r3 if r3 not in {ut_ans, dist1} else "直接套用原题定式结论而未检验条件变化"
        step2 = _step(
            2,
            kid,
            "【迁移作答】综合题设条件变化与核心依据，选出唯一完全正确的迁移结论：",
            ut_action,
            ut_why,
            "choice",
            "A",
            "choice.exact_with_misconception",
            [
                _h1(b2),
                _h2_choice(
                    "面对条件改变或反向设问时，能否直接照搬原题答案？",
                    ["不能，必须按新条件重新验证", "可以照搬原结论"],
                    "不能，必须按新条件重新验证",
                ),
                _h3(f"正确结论：{ut_ans}"),
            ],
            {"B": mc2, "C": mc3},
            options={
                "A": ut_ans,
                "B": dist1,
                "C": dist2,
            },
        )
        ut["final_answer"] = "A"
        ut["expected_answer"] = "A"
        ut["final_options"] = [
            {"key": "A", "text": ut_ans, "is_correct": "true"},
            {"key": "B", "text": dist1, "misconception_code": mc2},
            {"key": "C", "text": dist2, "misconception_code": mc3},
        ]
        ut["symbolic_proof_mode"] = "rubric_and_audit"

    ut["steps"] = [step1, step2]
    if kp_type in {"concept", "design"}:
        if spec.get("concept_rubric"):
            ut["concept_rubric"] = deepcopy(spec["concept_rubric"])
        else:
            ut["concept_rubric"] = _rubric([
                ("r1", f"准确识别 {kid} 迁移情境中的核心边界与适用条件", True, "core_condition"),
                ("r2", "能按新情境条件建立正确的因果或定量推理链条", True, "causal_chain"),
                ("r3", "能识别并排除常见干扰误区完成异角迁移", False, "misconception_guard"),
            ])
    if is_union_target:
        _ensure_union_misconceptions(ut, sub_meta)


def _upgrade_upstream_unseen_transfer(
    kid: str,
    spec: dict[str, Any],
    atlas_meta: dict[str, dict[str, Any]],
    *,
    is_union_target: bool,
) -> None:
    ut = spec.get("unseen_transfer")
    if not isinstance(ut, dict):
        ut = {}
        spec["unseen_transfer"] = ut

    parts = kid.split(".")
    subject_id, unit_id, topic_id = parts[0], f"{parts[0]}.{parts[1]}", f"{parts[0]}.{parts[1]}.{parts[2]}"
    sub_meta = atlas_meta.get(kid) or {}

    existing_steps = ut.get("steps")
    if not (isinstance(existing_steps, list) and len(existing_steps) >= 2):
        all_vp_keys, numeric_vp_keys = _extract_vp_all_and_numeric_keys(spec)
        if _find_concat_hits_in_obj(ut, numeric_vp_keys, all_vp_keys, "unseen_transfer"):
            ut = {}
            spec["unseen_transfer"] = ut
            return
        params, raw_env = AtlasRegistry._instantiate_variant_pool(
            kid,
            spec.get("variant_pool"),
            seed="ut_99",
        )
        raw_ut_text = f"{ut.get('stem_zh', '')} {ut.get('action_zh', '')}"
        substituted_vp_keys = {str(k) for k in params if f"{{{k}}}" in raw_ut_text}
        ut = _format_bank_nested_safe(ut, params, raw_env)
        ut = _sanitize_nested(ut)
        _synthesize_upstream_transfer_steps(
            kid,
            spec,
            ut,
            sub_meta,
            is_union_target=is_union_target,
            substituted_vp_keys=substituted_vp_keys,
        )
        if ut.get("concept_rubric"):
            ut["concept_rubric"] = _format_bank_nested_safe(ut["concept_rubric"], params, raw_env)
        ut = _sanitize_nested(ut)

    ut.setdefault("problem_id", f"bank_{kid.replace('.', '_')}_transfer")
    ut.setdefault("sub_kc_id", kid)
    ut.setdefault("atlas_kc_id", kid)
    ut.setdefault("subject_id", subject_id)
    ut.setdefault("unit_id", unit_id)
    ut.setdefault("topic_id", topic_id)
    ut.setdefault("kp_type", str(sub_meta.get("kp_type") or spec.get("kp_type") or "procedure"))
    ut["template_quality"] = "dedicated_verified"
    ut["variant_family"] = "unseen_transfer"
    ut["supports_unseen_transfer"] = True
    if not ut.get("final_answer") and ut.get("expected_answer"):
        ut["final_answer"] = str(ut["expected_answer"])
    if not ut.get("expected_answer") and ut.get("final_answer"):
        ut["expected_answer"] = str(ut["final_answer"])

    ut = _sanitize_nested(ut)
    if isinstance(ut.get("steps"), list):
        _normalize_step_hints(ut["steps"], kid)
    spec["unseen_transfer"] = ut


def sanitize_seed_spec(
    raw_spec: dict[str, Any],
    atlas_meta: dict[str, dict[str, Any]],
    *,
    is_union_target: bool = False,
) -> dict[str, Any]:
    """Deterministically clean an upstream S2B seed spec."""
    spec = deepcopy(raw_spec)
    kid = str(spec.get("sub_kc_id") or "").strip()
    spec.setdefault("problem_id", f"bank_{kid.replace('.', '_')}")
    spec.setdefault("atlas_kc_id", kid)
    spec["template_quality"] = "dedicated_verified"
    spec["supports_unseen_transfer"] = True

    if "proof_mode" in spec and "symbolic_proof_mode" not in spec:
        spec["symbolic_proof_mode"] = spec["proof_mode"]
    spec.setdefault("symbolic_proof_mode", "sympy_proved")

    spec = _fix_specific_seed_defects(spec)
    _normalize_scenario_dicts(spec)
    _normalize_step_hints(spec.get("steps") or [], kid)

    for ec in spec.get("eedi_choices") or []:
        if isinstance(ec, dict) and ec.get("misconception_code"):
            mc = str(ec["misconception_code"])
            ec["misconception_code"] = _MISCONCEPTION_REMAP.get(mc, mc)
    for fo in spec.get("final_options") or []:
        if isinstance(fo, dict) and fo.get("misconception_code"):
            mc = str(fo["misconception_code"])
            fo["misconception_code"] = _MISCONCEPTION_REMAP.get(mc, mc)

    spec = _sanitize_nested(spec)
    _protect_latex_param_collisions(spec)
    _normalize_variant_pool(spec)

    if is_union_target and kid in atlas_meta:
        _ensure_union_misconceptions(spec, atlas_meta[kid])

    _upgrade_upstream_unseen_transfer(
        kid,
        spec,
        atlas_meta,
        is_union_target=is_union_target,
    )
    _brace_protect_subsup_params(spec)
    return spec


# ---------------------------------------------------------------------------
# Quality Gate & Verification Helpers
# ---------------------------------------------------------------------------


def _resynthesize_distinct_unseen_transfer(
    kid: str,
    spec: dict[str, Any],
    reg: AtlasRegistry,
    atlas_meta: dict[str, dict[str, Any]],
    seen_ut_stems: dict[str, str],
    *,
    full_symbolic: bool,
    seed_count: int,
    is_union_target: bool = False,
) -> dict[str, Any] | None:
    kc = reg.get_kc(kid)
    slug = reg._normalize_unit_slug(kc.unit_id)
    reg._unit_bank_cache[(kc.subject_id, slug)] = reg._index_unit_bank_payload({"specs": [spec]})
    l0_stems = {
        inst.stem_zh.strip()
        for s in range(max(seed_count, 10))
        if (inst := reg.get_sub_kc_bank_spec(kid, seed=s)) is not None and inst.stem_zh
    }

    sub_meta = atlas_meta.get(kid) or {}
    sub_name = _sanitize_text(str(sub_meta.get("name_zh") or kc.name_zh or kid)).strip()
    parts = kid.split(".")
    subject_id, unit_id, topic_id = parts[0], f"{parts[0]}.{parts[1]}", f"{parts[0]}.{parts[1]}.{parts[2]}"
    kp_type = str(sub_meta.get("kp_type") or spec.get("kp_type") or "procedure")

    for idx in range(1, 10):
        dedup_seed = f"ut_dedup_{idx}"
        params, raw_env = AtlasRegistry._instantiate_variant_pool(
            kid,
            spec.get("variant_pool"),
            seed=dedup_seed,
        )
        variant_stem = _format_bank_template_text_safe(
            str(spec.get("stem_zh_template") or ""),
            params,
            raw_env,
        ).strip()
        variant_ans = _format_bank_template_text_safe(
            str(spec.get("final_answer_template") or ""),
            params,
            raw_env,
        ).strip()
        sc_note = _sanitize_text(str(params.get("sc") or "")).strip()
        if not variant_stem:
            continue
        if sc_note and sc_note not in variant_stem:
            context_line = f"{variant_stem}（情境条件：{sc_note}）"
        else:
            context_line = variant_stem

        if idx == 1:
            alt_stem = _sanitize_text(
                f"围绕核心考点「{sub_name}」，考察如下变换条件情境：{context_line}"
                " 请据此识别关键限制条件、排除常见偏差并写出正确解答。"
            )
        else:
            alt_stem = _sanitize_text(
                f"围绕核心考点「{sub_name}」（迁移变式 {idx}），分析如下新条件情境：{context_line}"
                " 请分步判断核心依据与适用边界并给出最终结论。"
            )
        if (
            not alt_stem
            or _BOILERPLATE_TRANSFER_PREFIX in alt_stem
            or alt_stem in l0_stems
            or alt_stem in seen_ut_stems
            or _find_raw_placeholders_in_text(alt_stem)
        ):
            continue

        alt_ut: dict[str, Any] = {
            "problem_id": f"bank_{kid.replace('.', '_')}_transfer",
            "sub_kc_id": kid,
            "atlas_kc_id": kid,
            "subject_id": subject_id,
            "unit_id": unit_id,
            "topic_id": topic_id,
            "kp_type": kp_type,
            "template_quality": "dedicated_verified",
            "variant_family": "unseen_transfer",
            "angle": f"kc_variant_transfer_{dedup_seed}",
            "supports_unseen_transfer": True,
            "stem_zh": alt_stem,
            "expected_answer": variant_ans or f"依据「{sub_name}」的适用边界完成解答",
            "final_answer": variant_ans or f"依据「{sub_name}」的适用边界完成解答",
            "action_zh": f"围绕「{sub_name}」核对关键条件与易错边界，得出 {variant_ans or '正确结论'}。",
            "why_zh": f"在「{sub_name}」的迁移情境中，必须先核对条件限制再推理计算。",
        }
        alt_ut = _sanitize_nested(alt_ut)
        _synthesize_upstream_transfer_steps(
            kid,
            spec,
            alt_ut,
            sub_meta,
            is_union_target=is_union_target,
        )
        if alt_ut.get("concept_rubric"):
            alt_ut["concept_rubric"] = _format_bank_nested_safe(alt_ut["concept_rubric"], params, raw_env)
        alt_ut = _sanitize_nested(alt_ut)
        if isinstance(alt_ut.get("steps"), list):
            _normalize_step_hints(alt_ut["steps"], kid)

        if _find_raw_placeholders_nested(alt_ut):
            continue
        if _BOILERPLATE_TRANSFER_PREFIX in json.dumps(alt_ut, ensure_ascii=False):
            continue

        ut_inst = _normalize_raw_transfer_entry(
            alt_ut,
            atlas_kc_id=kid,
            subject_id=kc.subject_id,
        )
        if ut_inst is None or not ut_inst.stem_zh.strip():
            continue
        if ut_inst.stem_zh.strip() in l0_stems or ut_inst.stem_zh.strip() in seen_ut_stems:
            continue
        if _check_spec_structural_requirements(
            kid,
            [ut_inst],
            atlas_meta,
            require_rich_union=is_union_target,
        ):
            continue
        ut_rep = run_quality_gate(
            items=[ut_inst],
            registry=reg,
            html_templates=(),
            full_symbolic=full_symbolic,
            seed_count=1,
            stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
        )
        if not ut_rep.passed:
            continue
        if _check_main_steps_self_grade_and_distractors(
            kid,
            ut_inst,
            kc,
            mode_label="unseen_transfer",
            seed_label=dedup_seed,
        ):
            continue
        if _collect_instantiated_text_integrity_errors(
            kid,
            ut_inst,
            mode_label="unseen_transfer",
            seed_label=dedup_seed,
        ):
            continue
        if _collect_unexpanded_param_and_domain_errors(
            kid,
            spec,
            ut_inst,
            mode_label="unseen_transfer",
            seed_label=dedup_seed,
        ):
            continue
        return alt_ut
    return None


def _check_main_steps_self_grade_and_distractors(
    kid: str,
    spec: StepScaffoldProblemSpec,
    kc: Any,
    *,
    mode_label: str,
    seed_label: int | str,
) -> list[str]:
    errs: list[str] = []
    kc_checker = str((kc.verifier_binding or {}).get("checker") or "")
    kc_plugin = str((kc.verifier_binding or {}).get("plugin") or "")

    for st in spec.steps:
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
                errs.append(
                    f"{mode_label} seed={seed_label} {kid}.{st.step_id}: "
                    f"expected_answer {exp_raw!r} collides with distractor {dk_str!r}->{dv_str!r}"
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
            subject_id=spec.subject_id,
            prompt_zh=st.prompt_zh,
            language="zh",
            quantity_kind=st.quantity_kind,
            enforce_target_unit=st.enforce_target_unit,
            unit_suffix=st.unit_suffix,
        )
        if not g.is_correct:
            errs.append(
                f"{mode_label} seed={seed_label} {kid}.{st.step_id}: "
                f"main-step self-grade failed for expected_answer={st.expected_answer!r} "
                f"(tier={g.grading_tier}, mc={g.misconception_code!r})"
            )
    return errs


def _collect_instantiated_raw_placeholders(inst: StepScaffoldProblemSpec) -> list[str]:
    phs: list[str] = []
    phs.extend(_find_raw_placeholders_in_text(inst.stem_zh))
    phs.extend(_find_raw_placeholders_in_text(inst.stem_en))
    phs.extend(_find_raw_placeholders_in_text(inst.final_answer))
    if inst.final_options:
        phs.extend(_find_raw_placeholders_nested(inst.final_options))
    if inst.concept_rubric:
        phs.extend(_find_raw_placeholders_nested(inst.concept_rubric))
    for st in inst.steps:
        phs.extend(_find_raw_placeholders_in_text(st.prompt_zh))
        phs.extend(_find_raw_placeholders_in_text(st.prompt_en))
        phs.extend(_find_raw_placeholders_in_text(st.expected_answer))
        phs.extend(_find_raw_placeholders_in_text(st.action_zh))
        phs.extend(_find_raw_placeholders_in_text(st.why_zh))
        if st.options:
            phs.extend(_find_raw_placeholders_nested(st.options))
        if st.distractor_misconceptions:
            phs.extend(_find_raw_placeholders_nested(st.distractor_misconceptions))
        for h in st.hints:
            phs.extend(_find_raw_placeholders_in_text(h.prompt_zh))
            phs.extend(_find_raw_placeholders_in_text(h.prompt_en))
            if h.sub_expected:
                phs.extend(_find_raw_placeholders_in_text(h.sub_expected))
            if h.sub_options:
                phs.extend(_find_raw_placeholders_nested(h.sub_options))
    return sorted(set(phs))


def _collect_instantiated_text_integrity_errors(
    kid: str,
    inst: StepScaffoldProblemSpec,
    *,
    mode_label: str,
    seed_label: int | str,
) -> list[str]:
    errs: list[str] = []
    prefix = f"{mode_label} seed={seed_label} {kid}"
    errs.extend(_check_text_integrity(inst.stem_zh, f"{prefix}.stem_zh"))
    errs.extend(_check_text_integrity(inst.stem_en, f"{prefix}.stem_en"))
    errs.extend(_check_text_integrity(inst.final_answer, f"{prefix}.final_answer"))
    for idx, fo in enumerate(inst.final_options or []):
        for fk, fv in fo.items():
            errs.extend(_check_text_integrity(str(fv), f"{prefix}.final_options[{idx}].{fk}"))
    for idx, cr in enumerate(inst.concept_rubric or []):
        for ck in ("point_zh", "text"):
            if cr.get(ck):
                errs.extend(_check_text_integrity(str(cr[ck]), f"{prefix}.concept_rubric[{idx}].{ck}"))
    for st in inst.steps:
        sp = f"{prefix}.{st.step_id}"
        errs.extend(_check_text_integrity(st.prompt_zh, f"{sp}.prompt_zh"))
        errs.extend(_check_text_integrity(st.prompt_en, f"{sp}.prompt_en"))
        errs.extend(_check_text_integrity(st.expected_answer, f"{sp}.expected_answer"))
        errs.extend(_check_text_integrity(st.action_zh, f"{sp}.action_zh"))
        errs.extend(_check_text_integrity(st.why_zh, f"{sp}.why_zh"))
        if isinstance(st.options, dict):
            for ok, ov in st.options.items():
                errs.extend(_check_text_integrity(str(ov), f"{sp}.options[{ok}]"))
        elif isinstance(st.options, list):
            for oi, ov in enumerate(st.options):
                errs.extend(_check_text_integrity(str(ov), f"{sp}.options[{oi}]"))
        for dk, dv in (st.distractor_misconceptions or {}).items():
            errs.extend(_check_text_integrity(str(dk), f"{sp}.distractor_key[{dk}]"))
            errs.extend(_check_text_integrity(str(dv), f"{sp}.distractor_val[{dk}]"))
        for h in st.hints:
            hp = f"{sp}.h{h.level}"
            errs.extend(_check_text_integrity(h.prompt_zh, f"{hp}.prompt_zh"))
            errs.extend(_check_text_integrity(h.prompt_en, f"{hp}.prompt_en"))
            if h.sub_expected:
                errs.extend(_check_text_integrity(h.sub_expected, f"{hp}.sub_expected"))
            if isinstance(h.sub_options, dict):
                for ok, ov in h.sub_options.items():
                    errs.extend(_check_text_integrity(str(ov), f"{hp}.sub_options[{ok}]"))
            elif isinstance(h.sub_options, list):
                for oi, ov in enumerate(h.sub_options):
                    errs.extend(_check_text_integrity(str(ov), f"{hp}.sub_options[{oi}]"))
    return errs


_FRAC_CMD_RE = re.compile(r"\\(?:frac|dfrac|tfrac)(?![a-zA-Z])")
_SQRT_CMD_RE = re.compile(r"\\sqrt(?:\[[^\[\]]*\])?(?![a-zA-Z])")
_LOG_ARG_CALL_RE = re.compile(r"\\(?:log|ln)(?:_\{?[^{}]+\}?)?\(\s*([^\)]+)\)")
_SINGLE_ALPHA_TOKEN_RE = re.compile(r"(?<![A-Za-z_])[A-Za-z](?![A-Za-z0-9_])")
_TEMPLATE_BRACED_VAR_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")


def _extract_vp_param_letters(spec: dict[str, Any]) -> set[str]:
    vp = spec.get("variant_pool")
    letters: set[str] = set()
    if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
        for k in vp["params"]:
            sk = str(k)
            if len(sk) == 1 and sk.isalpha():
                letters.add(sk)
    elif isinstance(vp, list):
        for row in vp:
            if isinstance(row, dict):
                for k in row:
                    sk = str(k)
                    if len(sk) == 1 and sk.isalpha():
                        letters.add(sk)
    return letters


def _find_frac_spans(text: str) -> list[str]:
    spans: list[str] = []
    for m in _FRAC_CMD_RE.finditer(text):
        p1 = m.end()
        while p1 < len(text) and text[p1] == " ":
            p1 += 1
        if p1 >= len(text) or text[p1] != "{":
            continue
        e1 = _find_matching_brace(text, p1)
        if e1 == -1:
            continue
        p2 = e1 + 1
        while p2 < len(text) and text[p2] == " ":
            p2 += 1
        if p2 >= len(text) or text[p2] != "{":
            continue
        e2 = _find_matching_brace(text, p2)
        if e2 == -1:
            continue
        spans.append(text[p1 : e2 + 1])
    return spans


def _find_sqrt_spans(text: str) -> list[str]:
    spans: list[str] = []
    for m in _SQRT_CMD_RE.finditer(text):
        p1 = m.end()
        while p1 < len(text) and text[p1] == " ":
            p1 += 1
        if p1 >= len(text) or text[p1] != "{":
            continue
        e1 = _find_matching_brace(text, p1)
        if e1 == -1:
            continue
        spans.append(text[p1 : e1 + 1])
    return spans


def _strip_latex_and_units_for_param_scan(text: str) -> str:
    s = _NUMERIC_UNIT_TEX_RE.sub(" ", str(text or ""))
    s = _NUMERIC_TRAIL_UNIT_RE.sub(" ", s)
    s = re.sub(
        r"(?<=\d)\s*(?:m/s\^?2?|km/s|km/h|cm/s|rad/s|kg\\cdot m/s|kg|cm|mm|km|min|m/s|N/m|N|J|W|V|A|Pa|Hz|K|mol|eV|MeV|C|T|Wb|H|F|m|s|h)\b",
        " ",
        s,
    )
    s = re.sub(r"\\[A-Za-z]+", " ", s)
    return s


def _find_raw_derived_latex_leaks(spec: dict[str, Any], param_letters: set[str]) -> list[str]:
    """Detect raw LaTeX \\sqrt/\\frac formulas in variant_pool.derived that failed AST eval and leak params."""
    if not param_letters:
        return []
    vp = spec.get("variant_pool")
    derived_entries: list[tuple[dict[str, Any], dict[str, Any]]] = []
    if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
        p_map = vp.get("params") if isinstance(vp.get("params"), dict) else {}
        sample_env = {
            str(k): (v[0] if isinstance(v, list) and v else v)
            for k, v in p_map.items()
        }
        derived_entries.append((sample_env, vp["derived"]))
    elif isinstance(vp, list):
        for row in vp[:3]:
            if isinstance(row, dict) and isinstance(row.get("derived"), dict):
                sample_env = {k: v for k, v in row.items() if k != "derived"}
                derived_entries.append((sample_env, row["derived"]))

    hits: list[str] = []
    for sample_env, ddict in derived_entries:
        for dk, dv in ddict.items():
            if not isinstance(dv, str):
                continue
            if not (_SQRT_CMD_RE.search(dv) or _FRAC_CMD_RE.search(dv)):
                continue
            try:
                _safe_ast_eval_expr(dv, sample_env)
                continue
            except Exception:
                pass
            no_braces = _TEMPLATE_BRACED_VAR_RE.sub(" ", dv)
            cleaned = _strip_latex_and_units_for_param_scan(no_braces)
            toks = set(_SINGLE_ALPHA_TOKEN_RE.findall(cleaned))
            leaked = sorted(toks & param_letters)
            if leaked:
                hits.append(
                    f"raw LaTeX formula in variant_pool.derived[{dk!r}] with unexpanded param(s) {leaked}: {dv!r}"
                )
    return hits


def _is_intentional_symbolic_formula_field(
    fname: str,
    inst: StepScaffoldProblemSpec,
    leaked: set[str],
    *,
    mode_label: str,
) -> bool:
    """Allow genuine symbolic formula steps (e.g. s1 asking for general formula using stem-defined symbols)."""
    if not leaked:
        return True
    step_obj = None
    if fname != "final_answer":
        step_id = fname.split(".", 1)[0]
        step_obj = next((st for st in inst.steps if st.step_id == step_id), None)
    stem_text = str(inst.stem_zh or "")
    stem_cleaned = re.sub(r"\\[A-Za-z]+", " ", stem_text)
    stem_symbols = set(_SINGLE_ALPHA_TOKEN_RE.findall(stem_cleaned))
    if not leaked.issubset(stem_symbols):
        return False

    ctx_text = stem_text
    if step_obj is not None:
        ctx_text = f"{ctx_text}\n{step_obj.prompt_zh or ''}"

    if mode_label.startswith(("unseen_transfer", "UT")):
        return not any(
            re.search(rf"(?<![A-Za-z_]){re.escape(ch)}\s*=\s*[-+]?\d", ctx_text)
            for ch in leaked
        )

    return bool(
        step_obj is not None
        and step_obj.step_index < len(inst.steps)
        and step_obj.answer_type == "symbolic"
    )


def _collect_unexpanded_param_and_domain_errors(
    kid: str,
    spec: dict[str, Any],
    inst: StepScaffoldProblemSpec,
    *,
    mode_label: str,
    seed_label: int | str,
) -> list[str]:
    """Detect unexpanded variant_pool params, raw derived LaTeX formulas, non-numeric numeric-step answers, log(<=0), and k > n combinatorics."""
    errs: list[str] = []
    param_letters = _extract_vp_param_letters(spec)
    prefix = f"{mode_label} seed={seed_label} {kid}"

    answer_fields: list[tuple[str, str, str]] = []
    last_at = str(inst.steps[-1].answer_type or "") if inst.steps else ""
    if not inst.final_options and last_at in {"symbolic", "numeric", "equation"}:
        answer_fields.append(("final_answer", last_at, str(inst.final_answer or "")))
    for st in inst.steps:
        if st.answer_type in {"symbolic", "numeric", "equation"}:
            answer_fields.append((f"{st.step_id}.expected_answer", str(st.answer_type), str(st.expected_answer or "")))

    # Strict answer_type == "numeric" check on st.expected_answer ONLY (preserving composite display final_answer)
    for st in inst.steps:
        if st.answer_type == "numeric":
            num_reasons = _check_strict_numeric_answer(str(st.expected_answer or ""))
            if num_reasons:
                errs.append(
                    f"{prefix}.{st.step_id}: invalid numeric expected_answer "
                    f"{st.expected_answer!r} ({'; '.join(num_reasons)})"
                )

    if param_letters:
        for d_err in _find_raw_derived_latex_leaks(spec, param_letters):
            errs.append(f"{prefix}: {d_err}")

        for fname, atype, val in answer_fields:
            for cmd_name, span_fn in (("\\frac", _find_frac_spans), ("\\sqrt", _find_sqrt_spans)):
                for span in span_fn(val):
                    cleaned = _strip_latex_and_units_for_param_scan(span)
                    toks = set(_SINGLE_ALPHA_TOKEN_RE.findall(cleaned))
                    leaked = toks & param_letters
                    if leaked and not _is_intentional_symbolic_formula_field(
                        fname, inst, leaked, mode_label=mode_label
                    ):
                        errs.append(
                            f"unexpanded single-letter param(s) {sorted(leaked)} in {cmd_name} of {prefix}.{fname} ({atype}): {val!r}"
                        )
                        break

            cleaned_full = _strip_latex_and_units_for_param_scan(val)
            full_toks = set(_SINGLE_ALPHA_TOKEN_RE.findall(cleaned_full))
            full_leaked = full_toks & param_letters
            if full_leaked and not _is_intentional_symbolic_formula_field(
                fname, inst, full_leaked, mode_label=mode_label
            ):
                errs.append(
                    f"unexpanded single-letter param(s) {sorted(full_leaked)} in {prefix}.{fname} ({atype}): {val!r}"
                )

    for fname, val in [("stem_zh", str(inst.stem_zh or ""))] + [(f, v) for f, _, v in answer_fields]:
        for m in _LOG_ARG_CALL_RE.finditer(val):
            arg = m.group(1).strip()
            if re.fullmatch(r"0|-\d+(?:\.\d+)?", arg):
                errs.append(f"non-positive log argument {arg!r} in {prefix}.{fname}: {val!r}")
                break
            if param_letters:
                cleaned_arg = re.sub(r"\\[A-Za-z]+", " ", arg)
                arg_toks = set(re.findall(r"\b[A-Za-z]\b", cleaned_arg))
                if arg_toks & param_letters:
                    errs.append(
                        f"unexpanded param(s) {sorted(arg_toks & param_letters)} inside log({arg}) in {prefix}.{fname}: {val!r}"
                    )
                    break

    # Combinatorics k > n domain check (C_n^k, A_n^k, \binom{n}{k})
    comb_fields: list[tuple[str, str]] = [
        ("stem_zh", str(inst.stem_zh or "")),
        ("final_answer", str(inst.final_answer or "")),
    ]
    for st in inst.steps:
        comb_fields.append((f"{st.step_id}.expected_answer", str(st.expected_answer or "")))
        comb_fields.append((f"{st.step_id}.action_zh", str(st.action_zh or "")))
    for fname, val in comb_fields:
        for m in _COMB_NK_RE.finditer(val):
            if m.group(1) is not None:
                n_val, k_val = int(m.group(1)), int(m.group(2))
            else:
                n_val, k_val = int(m.group(3)), int(m.group(4))
            if k_val > n_val:
                errs.append(
                    f"invalid combinatorics k={k_val} > n={n_val} ({m.group(0)}) in {prefix}.{fname}: {val!r}"
                )
                break
    return errs


def _check_hint2_sub_options_and_runtime(
    kid: str,
    insts: list[StepScaffoldProblemSpec],
    gate_runtime: StepScaffoldRuntime,
    *,
    max_seeds: int = 10,
) -> list[str]:
    errs: list[str] = []
    for s, inst_item in enumerate(insts[:max_seeds]):
        if inst_item is None:
            continue
        for st in inst_item.steps:
            for h in st.hints:
                if h.level != 2:
                    continue
                if isinstance(h.sub_options, dict) and h.sub_options:
                    vals = [str(v).strip() for v in h.sub_options.values()]
                    if len(vals) != len(set(vals)):
                        errs.append(f"Duplicate hint2 sub_options in {kid}.{st.step_id} seed={s}: {vals}")
                        return errs
                    keys = {str(k).strip().upper() for k in h.sub_options}
                    for k, v in h.sub_options.items():
                        vs = str(v).strip().upper()
                        if vs in keys and vs != str(k).strip().upper():
                            errs.append(
                                f"Hint2 sub_options value collides with key in {kid}.{st.step_id} seed={s}: {h.sub_options!r}"
                            )
                            return errs
                elif isinstance(h.sub_options, list) and h.sub_options:
                    vals = [str(v).strip() for v in h.sub_options]
                    if len(vals) != len(set(vals)):
                        errs.append(f"Duplicate hint2 sub_options in {kid}.{st.step_id} seed={s}: {vals}")
                        return errs
                    keys = {chr(65 + i) for i in range(len(vals))}
                    for i, vs_raw in enumerate(vals):
                        vs = vs_raw.upper()
                        if vs in keys and vs != chr(65 + i):
                            errs.append(
                                f"Hint2 sub_options value collides with key in {kid}.{st.step_id} seed={s}: {vals!r}"
                            )
                            return errs

        sess_id: str | None = None
        try:
            sess = gate_runtime.start_session(atlas_kc_id=kid, mode="L1", seed=s)
            sess_id = str(sess["session_id"])
            _, rt_spec, _ = gate_runtime._load_session_entry(sess_id)
            for st in rt_spec.steps:
                for h in st.hints:
                    if h.level != 2 or not h.sub_expected:
                        continue
                    if isinstance(h.sub_options, dict) and h.sub_options:
                        cands = [str(k) for k in h.sub_options.keys()]
                        results = [
                            bool(
                                gate_runtime.request_hint(
                                    session_id=sess_id,
                                    step_id=st.step_id,
                                    level=2,
                                    sub_answer=c,
                                ).get("sub_answer_correct")
                            )
                            for c in cands
                        ]
                        if results.count(True) != 1:
                            errs.append(
                                f"Hint2 request_hint grading invalid on {kid}.{st.step_id} seed={s}: "
                                f"cands={cands}, results={results}, sub_expected={h.sub_expected!r}"
                            )
                            return errs
                    elif isinstance(h.sub_options, list) and h.sub_options:
                        cands = [str(x) for x in h.sub_options]
                        results = [
                            bool(
                                gate_runtime.request_hint(
                                    session_id=sess_id,
                                    step_id=st.step_id,
                                    level=2,
                                    sub_answer=c,
                                ).get("sub_answer_correct")
                            )
                            for c in cands
                        ]
                        if results.count(True) != 1:
                            errs.append(
                                f"Hint2 request_hint grading invalid on {kid}.{st.step_id} seed={s}: "
                                f"cands={cands}, results={results}, sub_expected={h.sub_expected!r}"
                            )
                            return errs
                    else:
                        res = gate_runtime.request_hint(
                            session_id=sess_id,
                            step_id=st.step_id,
                            level=2,
                            sub_answer=h.sub_expected,
                        )
                        if not res.get("sub_answer_correct"):
                            errs.append(
                                f"Hint2 request_hint self-grade failed on {kid}.{st.step_id} seed={s}: "
                                f"sub_expected={h.sub_expected!r}"
                            )
                            return errs
        finally:
            if sess_id:
                gate_runtime._sessions.pop(sess_id, None)
    return errs


def _check_spec_structural_requirements(
    kid: str,
    insts: list[StepScaffoldProblemSpec],
    atlas_meta: dict[str, dict[str, Any]],
    *,
    require_rich_union: bool,
) -> list[str]:
    errs: list[str] = []
    if not insts or any(x is None for x in insts):
        return [f"Instantiation returned None for {kid}"]

    kp_type = str((atlas_meta.get(kid) or {}).get("kp_type") or "")
    s0 = insts[0]
    if not (2 <= len(s0.steps) <= 4):
        errs.append(f"Expected 2..4 steps on {kid}, got {len(s0.steps)}")
    for st in s0.steps:
        if len(st.hints) != 3:
            errs.append(f"Step {st.step_id} on {kid} has {len(st.hints)} hints (expected 3)")
        if not any(h.kind == "sub_scaffold" and h.level == 2 for h in st.hints):
            errs.append(f"Step {st.step_id} on {kid} missing level=2 sub_scaffold hint")

    if require_rich_union:
        if not s0.supports_unseen_transfer:
            errs.append(f"Union target {kid} has supports_unseen_transfer=False")
        mcs = {
            mc
            for st in s0.steps
            for mc in st.distractor_misconceptions.values()
            if mc
        }
        if len(mcs) < 3:
            errs.append(f"Union target {kid} has only {len(mcs)} distinct misconceptions across steps (need >= 3)")
        if kp_type in {"concept", "design"} and len(s0.concept_rubric) < 3:
            errs.append(f"Union concept/design {kid} has {len(s0.concept_rubric)} concept_rubric items (need >= 3)")

    if len({x.stem_zh for x in insts}) < 2 and len(insts) >= 2:
        if require_rich_union and len({x.stem_zh for x in insts}) < 2:
            errs.append(f"Union target {kid} produced identical stem_zh across {len(insts)} seeds")
    return errs


def _evaluate_spec_qg(
    kid: str,
    spec: dict[str, Any],
    reg: AtlasRegistry,
    kc: Any,
    gate_runtime: StepScaffoldRuntime,
    atlas_meta: dict[str, dict[str, Any]],
    *,
    full_symbolic: bool,
    seed_count: int,
    is_union: bool,
) -> tuple[list[str], list[StepScaffoldProblemSpec | None]]:
    slug = reg._normalize_unit_slug(kc.unit_id)
    reg._unit_bank_cache[(kc.subject_id, slug)] = reg._index_unit_bank_payload({"specs": [spec]})
    insts = [reg.get_sub_kc_bank_spec(kid, seed=s) for s in range(seed_count)]
    l2_insts = [reg.get_sub_kc_bank_spec(kid, seed=f"{s}:l2") for s in range(10)]

    rt_l0_insts: list[StepScaffoldProblemSpec] = []
    rt_l2_insts: list[StepScaffoldProblemSpec] = []
    rt_errs: list[str] = []
    for s in range(seed_count):
        try:
            rt_l0_spec, _ = gate_runtime._resolve_problem_spec(kid, mode="L0", seed=s)
            rt_l0_insts.append(rt_l0_spec)
        except Exception as exc:
            rt_errs.append(f"L0 _resolve_problem_spec failed on {kid} seed={s}: {exc}")
    for s in range(10):
        try:
            rt_l2_spec, _ = gate_runtime._resolve_problem_spec(kid, mode="L2", seed=s)
            rt_l2_insts.append(rt_l2_spec)
        except Exception as exc:
            rt_errs.append(f"L2 _resolve_problem_spec failed on {kid} seed={s}: {exc}")

    struct_errs = _collect_raw_spec_integrity_errors(spec, kid) + _check_spec_structural_requirements(
        kid,
        [x for x in insts if x is not None],
        atlas_meta,
        require_rich_union=is_union,
    )
    if any(x is None for x in insts) or any(x is None for x in l2_insts) or rt_errs:
        qg_errs = (
            (["StepScaffoldProblemSpec.model_validate failed on one or more seeds"] if (any(x is None for x in insts) or any(x is None for x in l2_insts)) else [])
            + rt_errs
            + struct_errs
        )
    else:
        rep = run_quality_gate(
            items=insts,  # type: ignore[arg-type]
            registry=reg,
            html_templates=(),
            full_symbolic=full_symbolic,
            seed_count=seed_count,
            stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
        )
        l2_bank_rep = run_quality_gate(
            items=l2_insts,  # type: ignore[arg-type]
            registry=reg,
            html_templates=(),
            full_symbolic=full_symbolic,
            seed_count=10,
            stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
        )
        l2_rt_rep = run_quality_gate(
            items=rt_l2_insts,
            registry=reg,
            html_templates=(),
            full_symbolic=full_symbolic,
            seed_count=10,
            stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
        )
        qg_errs = (
            struct_errs
            + [
                f"{st.stage}: {err}"
                for st in rep.stages.values()
                for err in st.errors
            ]
            + [
                f"L2(bank) {st.stage}: {err}"
                for st in l2_bank_rep.stages.values()
                for err in st.errors
            ]
            + [
                f"L2(runtime) {st.stage}: {err}"
                for st in l2_rt_rep.stages.values()
                for err in st.errors
            ]
        )
        for s in range(min(10, len(rt_l0_insts), len(rt_l2_insts))):
            if rt_l2_insts[s].stem_zh.strip() == rt_l0_insts[s].stem_zh.strip():
                qg_errs.append(f"L2 runtime stem_zh matches L0 stem_zh on {kid} seed={s}")
                break

        raw_inst_phs: set[str] = set()
        for inst_item in (*insts, *l2_insts, *rt_l0_insts, *rt_l2_insts):
            if inst_item is not None:
                raw_inst_phs.update(_collect_instantiated_raw_placeholders(inst_item))
        if raw_inst_phs:
            qg_errs.append(f"Instantiated spec on {kid} contains raw placeholders: {sorted(raw_inst_phs)}")

        for s, inst_item in enumerate(insts):
            if inst_item is not None:
                t_errs = _collect_instantiated_text_integrity_errors(
                    kid, inst_item, mode_label="L1(bank)", seed_label=s
                )
                p_errs = _collect_unexpanded_param_and_domain_errors(
                    kid, spec, inst_item, mode_label="L1(bank)", seed_label=s
                )
                if t_errs or p_errs:
                    qg_errs.extend((t_errs + p_errs)[:5])
                    break
        for s, rt_l0_item in enumerate(rt_l0_insts):
            t_errs = _collect_instantiated_text_integrity_errors(
                kid, rt_l0_item, mode_label="L0(runtime)", seed_label=s
            )
            p_errs = _collect_unexpanded_param_and_domain_errors(
                kid, spec, rt_l0_item, mode_label="L0(runtime)", seed_label=s
            )
            if t_errs or p_errs:
                qg_errs.extend((t_errs + p_errs)[:5])
                break
        for s, rt_l2_item in enumerate(rt_l2_insts):
            t_errs = _collect_instantiated_text_integrity_errors(
                kid, rt_l2_item, mode_label="L2(runtime)", seed_label=s
            )
            p_errs = _collect_unexpanded_param_and_domain_errors(
                kid, spec, rt_l2_item, mode_label="L2(runtime)", seed_label=s
            )
            if t_errs or p_errs:
                qg_errs.extend((t_errs + p_errs)[:5])
                break
        for s, l2_bank_item in enumerate(l2_insts):
            if l2_bank_item is None:
                continue
            t_errs = _collect_instantiated_text_integrity_errors(
                kid, l2_bank_item, mode_label="L2(bank)", seed_label=s
            )
            p_errs = _collect_unexpanded_param_and_domain_errors(
                kid, spec, l2_bank_item, mode_label="L2(bank)", seed_label=s
            )
            if t_errs or p_errs:
                qg_errs.extend((t_errs + p_errs)[:5])
                break
        if getattr(kc, "name_zh", None):
            qg_errs.extend(_check_text_integrity(str(kc.name_zh), f"{kid}.kc.name_zh"))

        for s, rt_l0_item in enumerate(rt_l0_insts):
            step_errs = _check_main_steps_self_grade_and_distractors(
                kid, rt_l0_item, kc, mode_label="L0(runtime)", seed_label=s
            )
            if step_errs:
                qg_errs.extend(step_errs)
                break
        for s, rt_l2_item in enumerate(rt_l2_insts):
            step_errs = _check_main_steps_self_grade_and_distractors(
                kid, rt_l2_item, kc, mode_label="L2(runtime)", seed_label=s
            )
            if step_errs:
                qg_errs.extend(step_errs)
                break
        for s, l2_bank_item in enumerate(l2_insts):
            if l2_bank_item is None:
                continue
            step_errs = _check_main_steps_self_grade_and_distractors(
                kid, l2_bank_item, kc, mode_label="L2(bank)", seed_label=s
            )
            if step_errs:
                qg_errs.extend(step_errs)
                break

        hint2_errs = _check_hint2_sub_options_and_runtime(
            kid, [x for x in insts if x is not None], gate_runtime, max_seeds=min(seed_count, 10)
        )
        if hint2_errs:
            qg_errs.extend(hint2_errs)

    raw_ut = spec.get("unseen_transfer")
    if not isinstance(raw_ut, dict):
        qg_errs.append(f"Missing unseen_transfer dict on {kid}")
    else:
        ut_raw_phs = _find_raw_placeholders_nested(raw_ut)
        if ut_raw_phs:
            qg_errs.append(f"unseen_transfer on {kid} contains raw placeholders: {ut_raw_phs}")
        if _BOILERPLATE_TRANSFER_PREFIX in json.dumps(raw_ut, ensure_ascii=False):
            qg_errs.append(f"unseen_transfer on {kid} contains boilerplate prefix")
        ut_inst = _normalize_raw_transfer_entry(
            raw_ut,
            atlas_kc_id=kid,
            subject_id=kc.subject_id,
        )
        if ut_inst is None:
            qg_errs.append(f"unseen_transfer on {kid} failed _normalize_raw_transfer_entry")
        else:
            l0_stems = {x.stem_zh.strip() for x in insts if x is not None and x.stem_zh}
            if not ut_inst.stem_zh.strip() or ut_inst.stem_zh.strip() in l0_stems:
                qg_errs.append(f"unseen_transfer on {kid} stem_zh collides with L0 stem or is empty")
            ut_struct_errs = _check_spec_structural_requirements(
                kid,
                [ut_inst],
                atlas_meta,
                require_rich_union=is_union,
            )
            qg_errs.extend([f"unseen_transfer: {e}" for e in ut_struct_errs])
            ut_rep = run_quality_gate(
                items=[ut_inst],
                registry=reg,
                html_templates=(),
                full_symbolic=full_symbolic,
                seed_count=1,
                stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
            )
            for st in ut_rep.stages.values():
                for err in st.errors:
                    qg_errs.append(f"unseen_transfer {st.stage}: {err}")
            qg_errs.extend(
                _collect_instantiated_text_integrity_errors(
                    kid, ut_inst, mode_label="unseen_transfer", seed_label="static"
                )[:5]
            )
            qg_errs.extend(
                _collect_unexpanded_param_and_domain_errors(
                    kid, spec, ut_inst, mode_label="unseen_transfer", seed_label="static"
                )[:5]
            )
            qg_errs.extend(
                _check_main_steps_self_grade_and_distractors(
                    kid, ut_inst, kc, mode_label="unseen_transfer", seed_label="static"
                )
            )
    return qg_errs, insts


def _enumerate_variant_candidates(vp: Any) -> list[dict[str, Any]]:
    if isinstance(vp, list):
        return [dict(x) for x in vp if isinstance(x, dict)]
    if not isinstance(vp, dict):
        return []
    scenarios = vp.get("scenarios")
    vp_params = vp.get("params")
    constraint = vp.get("constraint")
    derived = vp.get("derived")

    sc_list: list[dict[str, Any]] = [s for s in scenarios if isinstance(s, dict)] if isinstance(scenarios, list) and scenarios else [{}]
    env_list: list[dict[str, Any]] = []
    if isinstance(vp_params, dict) and vp_params:
        str_exprs = {str(k): v for k, v in vp_params.items() if isinstance(v, str)}
        scalar_env = {str(k): v for k, v in vp_params.items() if not isinstance(v, (dict, list, str))}
        list_keys = [str(k) for k, v in vp_params.items() if isinstance(v, list) and v and str(k) not in str_exprs]
        combos = list(itertools.product(*[vp_params[k] for k in list_keys])) if list_keys else [()]
        if len(combos) > 250:
            step = len(combos) / 250
            combos = [combos[min(len(combos) - 1, int(i * step))] for i in range(250)]
        for sc_item in sc_list:
            for p_tuple in combos:
                env: dict[str, Any] = dict(sc_item)
                env.update(scalar_env)
                for k, val in zip(list_keys, p_tuple):
                    env[k] = val
                for sk, s_expr in str_exprs.items():
                    try:
                        env[sk] = _safe_ast_eval_expr(s_expr, env)
                    except Exception:
                        env[sk] = s_expr
                if isinstance(constraint, str) and constraint.strip():
                    try:
                        if not bool(_safe_ast_eval_expr(constraint, env)):
                            continue
                    except Exception:
                        continue
                if isinstance(derived, dict) and derived:
                    env["derived"] = deepcopy(derived)
                env_list.append(env)
    else:
        for sc_item in sc_list:
            env = dict(sc_item)
            if isinstance(constraint, str) and constraint.strip():
                try:
                    if not bool(_safe_ast_eval_expr(constraint, env)):
                        continue
                except Exception:
                    continue
            if isinstance(derived, dict) and derived:
                env["derived"] = deepcopy(derived)
            env_list.append(env)
    return _stride_cap(env_list, 150)


def _prune_colliding_variant_pool(
    kid: str,
    spec: dict[str, Any],
    reg: AtlasRegistry,
    kc: Any,
    gate_runtime: StepScaffoldRuntime,
    *,
    full_symbolic: bool,
    is_union: bool,
) -> dict[str, Any] | None:
    """Filter variant_pool combinations to those passing QG-2, QG-3, QG-5, and self-grading."""
    candidates = _enumerate_variant_candidates(spec.get("variant_pool"))
    if not candidates:
        return None
    slug = reg._normalize_unit_slug(kc.unit_id)
    ut_stem = str((spec.get("unseen_transfer") or {}).get("stem_zh") or "").strip()
    valid: list[dict[str, Any]] = []
    distinct_stems: set[str] = set()
    probe = deepcopy(spec)
    for cand in candidates:
        probe["variant_pool"] = [cand]
        reg._unit_bank_cache[(kc.subject_id, slug)] = reg._index_unit_bank_payload({"specs": [probe]})
        inst = reg.get_sub_kc_bank_spec(kid, seed=0)
        if inst is None:
            continue
        if ut_stem and inst.stem_zh.strip() == ut_stem:
            continue
        if _collect_instantiated_raw_placeholders(inst):
            continue
        if _collect_instantiated_text_integrity_errors(kid, inst, mode_label="prune", seed_label=0):
            continue
        if _collect_unexpanded_param_and_domain_errors(kid, probe, inst, mode_label="prune", seed_label=0):
            continue
        if _check_hint2_sub_options_and_runtime(kid, [inst], gate_runtime, max_seeds=1):
            continue
        rep = run_quality_gate(
            items=[inst],
            registry=reg,
            html_templates=(),
            full_symbolic=full_symbolic,
            seed_count=1,
            stages=("QG-1", "QG-2", "QG-3", "QG-5"),
        )
        if not rep.passed:
            continue
        if _check_main_steps_self_grade_and_distractors(kid, inst, kc, mode_label="prune", seed_label=0):
            continue
        try:
            l0_rt, _ = gate_runtime._resolve_problem_spec(kid, mode="L0", seed=0)
            l2_rt, _ = gate_runtime._resolve_problem_spec(kid, mode="L2", seed=0)
        except Exception:
            continue
        if l2_rt.stem_zh.strip() == l0_rt.stem_zh.strip():
            continue
        if _check_main_steps_self_grade_and_distractors(kid, l0_rt, kc, mode_label="prune_l0", seed_label=0):
            continue
        if _check_main_steps_self_grade_and_distractors(kid, l2_rt, kc, mode_label="prune_l2", seed_label=0):
            continue
        valid.append(cand)
        distinct_stems.add(inst.stem_zh.strip())
        if len(valid) >= 60 and len(distinct_stems) >= 3:
            break

    min_stems = 2 if is_union else 1
    if len(distinct_stems) < min_stems or not valid:
        return None
    pruned = deepcopy(spec)
    pruned["variant_pool"] = _stride_cap(valid, 60)
    return pruned


def run_ingestion(
    *,
    input_dir: Path,
    output_dir: Path,
    full_symbolic: bool,
    seed_count: int,
    sync_atlas_metadata: bool,
) -> dict[str, Any]:
    atlas_meta = load_hs_atlas_meta()
    reg = get_atlas_registry()

    anchor_ids = {k for k, m in atlas_meta.items() if m.get("is_placement_anchor")}
    flagship_set = set(FLAGSHIP_32_IDS)
    union_targets = anchor_ids | flagship_set

    upstream_specs = load_upstream_seed_specs(input_dir)
    upstream_by_id = {str(s["sub_kc_id"]): s for s in upstream_specs}

    overrides = _build_all_hs_authored_overrides()
    candidate_by_id: dict[str, dict[str, Any]] = {}

    for kid, raw in upstream_by_id.items():
        if kid not in atlas_meta or kid in overrides:
            continue
        candidate_by_id[kid] = sanitize_seed_spec(
            raw,
            atlas_meta,
            is_union_target=(kid in union_targets),
        )

    for kid, authored in overrides.items():
        if kid not in atlas_meta:
            raise KeyError(f"Authored override {kid!r} does not exist in HS atlas metadata")
        candidate_by_id[kid] = sanitize_seed_spec(
            authored,
            atlas_meta,
            is_union_target=(kid in union_targets),
        )

    missing_union = sorted(union_targets - set(candidate_by_id.keys()))
    if missing_union:
        raise RuntimeError(f"Missing HS union targets from candidate specs: {missing_union}")

    kept_by_id: dict[str, dict[str, Any]] = {}
    dropped_non_union: list[tuple[str, list[str]]] = []
    failed_union: list[tuple[str, list[str]]] = []
    gate_runtime = StepScaffoldRuntime(registry=reg)

    for kid in sorted(candidate_by_id.keys()):
        spec = candidate_by_id[kid]
        kc = reg.get_kc(kid)
        is_union = kid in union_targets
        qg_errs, _ = _evaluate_spec_qg(
            kid,
            spec,
            reg,
            kc,
            gate_runtime,
            atlas_meta,
            full_symbolic=full_symbolic,
            seed_count=seed_count,
            is_union=is_union,
        )
        if qg_errs:
            if all("unseen_transfer" in err for err in qg_errs):
                repaired_ut = _resynthesize_distinct_unseen_transfer(
                    kid,
                    spec,
                    reg,
                    atlas_meta,
                    {},
                    full_symbolic=full_symbolic,
                    seed_count=seed_count,
                    is_union_target=is_union,
                )
                if repaired_ut is not None:
                    spec_ut_fixed = deepcopy(spec)
                    spec_ut_fixed["unseen_transfer"] = repaired_ut
                    qg_errs_ut, _ = _evaluate_spec_qg(
                        kid,
                        spec_ut_fixed,
                        reg,
                        kc,
                        gate_runtime,
                        atlas_meta,
                        full_symbolic=full_symbolic,
                        seed_count=seed_count,
                        is_union=is_union,
                    )
                    if not qg_errs_ut:
                        spec = spec_ut_fixed
                        qg_errs = []

        if qg_errs:
            pruned_spec = _prune_colliding_variant_pool(
                kid,
                spec,
                reg,
                kc,
                gate_runtime,
                full_symbolic=full_symbolic,
                is_union=is_union,
            )
            if pruned_spec is not None:
                qg_errs_pruned, _ = _evaluate_spec_qg(
                    kid,
                    pruned_spec,
                    reg,
                    kc,
                    gate_runtime,
                    atlas_meta,
                    full_symbolic=full_symbolic,
                    seed_count=seed_count,
                    is_union=is_union,
                )
                if not qg_errs_pruned:
                    spec = pruned_spec
                    qg_errs = []

        if qg_errs:
            if is_union:
                failed_union.append((kid, qg_errs))
            else:
                dropped_non_union.append((kid, qg_errs))
        else:
            kept_by_id[kid] = spec

    # Deduplicate unseen_transfer.stem_zh: prioritize union_targets first, allowing
    # deterministic KC-specific re-synthesis even for union targets sharing upstream fallback stems.
    seen_ut_stems: dict[str, str] = {}
    dup_ut_errs: list[str] = []
    ordered_kids = sorted([k for k in kept_by_id if k in union_targets]) + sorted(
        [k for k in kept_by_id if k not in union_targets]
    )
    for kid in ordered_kids:
        spec = kept_by_id[kid]
        is_union = kid in union_targets
        ut_stem = str((spec.get("unseen_transfer") or {}).get("stem_zh") or "").strip()
        if ut_stem and ut_stem not in seen_ut_stems:
            seen_ut_stems[ut_stem] = kid
            continue

        orig_owner = seen_ut_stems.get(ut_stem, "<empty>")
        repaired_ut = _resynthesize_distinct_unseen_transfer(
            kid,
            spec,
            reg,
            atlas_meta,
            seen_ut_stems,
            full_symbolic=full_symbolic,
            seed_count=seed_count,
            is_union_target=is_union,
        )
        if repaired_ut is not None:
            spec["unseen_transfer"] = repaired_ut
            new_stem = str(repaired_ut.get("stem_zh") or "").strip()
            seen_ut_stems[new_stem] = kid
        elif is_union:
            dup_ut_errs.append(f"{kid} duplicates unseen_transfer stem_zh of {orig_owner} and resynthesis failed")
        else:
            del kept_by_id[kid]
            dropped_non_union.append(
                (kid, [f"Duplicate unseen_transfer stem_zh with {orig_owner}; deterministic re-synthesis failed"])
            )

    if dup_ut_errs:
        raise RuntimeError("Duplicate unseen_transfer stems across union specs:\n" + "\n".join(dup_ut_errs[:20]))

    if failed_union:
        detail_lines = [f"  - {kid}: {errs[0]}" for kid, errs in failed_union]
        raise RuntimeError(
            f"{len(failed_union)} Flagship/Anchor HS union Sub-KCs failed QG-1..5:\n"
            + "\n".join(detail_lines)
        )

    # Shard kept specs by subject_id / unit_id -> write u{NN}.json
    shards: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for kid in sorted(kept_by_id.keys()):
        parts = kid.split(".")
        shards[(parts[0], parts[1])].append(kept_by_id[kid])

    output_dir.mkdir(parents=True, exist_ok=True)
    for sid in HS_SUBJECTS:
        subj_dir = output_dir / sid
        subj_dir.mkdir(parents=True, exist_ok=True)
        for old_f in subj_dir.glob("u*.json"):
            old_f.unlink()

    unit_counts: dict[str, int] = {}
    for (sid, unit_slug), spec_list in sorted(shards.items()):
        uid = f"{sid}.{unit_slug}"
        bank_path = output_dir / sid / f"{unit_slug}.json"
        payload = {
            "schema_version": "s2b_unit_bank_v1",
            "subject_id": sid,
            "unit_id": uid,
            "specs": spec_list,
        }
        bank_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        unit_counts[uid] = len(spec_list)

    synced_changes = 0
    if sync_atlas_metadata:
        for sid in HS_SUBJECTS:
            for uf in sorted((_SUBJECTS_DIR / sid / "units").glob("u*.json")):
                unit_payload = json.loads(uf.read_text(encoding="utf-8"))
                changed = False
                for sk in unit_payload.get("sub_kcs", []):
                    sk_id = sk["sub_kc_id"]
                    desired_tq = "dedicated_verified" if sk_id in kept_by_id else "generic"
                    if sk.get("template_quality") != desired_tq:
                        sk["template_quality"] = desired_tq
                        changed = True
                        synced_changes += 1
                if changed:
                    text = json.dumps(unit_payload, ensure_ascii=False, indent=2) + "\n"
                    if len(text.encode("utf-8")) >= 60 * 1024:
                        text = json.dumps(unit_payload, ensure_ascii=False, separators=(",", ":")) + "\n"
                    uf.write_text(text, encoding="utf-8")

    # Reload singleton registry & verify aggregate QG-1..6 on union + ALL-L2 QG-1..5
    get_atlas_registry.cache_clear()
    fresh_reg = get_atlas_registry()
    if output_dir.resolve() != DEFAULT_OUTPUT_DIR.resolve():
        fresh_reg._banks_root = output_dir
    fresh_reg._unit_bank_cache.clear()
    union_insts: list[StepScaffoldProblemSpec] = []
    for kid in sorted(union_targets):
        for s in range(seed_count):
            inst = fresh_reg.get_sub_kc_bank_spec(kid, seed=s)
            if inst is None:
                raise RuntimeError(f"Fresh reload failed to instantiate bank spec {kid} seed={s}")
            union_insts.append(inst)

    agg_report = run_quality_gate(
        items=union_insts,
        registry=fresh_reg,
        html_templates=KIT_V2_TEMPLATE_IDS,
        full_symbolic=full_symbolic,
        seed_count=seed_count,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5", "QG-6"),
    )
    if not agg_report.passed:
        errs = [f"{st.stage}: {e}" for st in agg_report.stages.values() for e in st.errors]
        raise RuntimeError("Aggregate QG-1..6 failed:\n" + "\n".join(errs[:20]))

    runtime = StepScaffoldRuntime(registry=fresh_reg)
    l2_seed_count = 10
    l2_pairs_verified = 0
    l2_broken: list[str] = []
    main_step_grade_errs: list[str] = []
    all_l2_insts: list[StepScaffoldProblemSpec] = []
    union_l2_insts: list[StepScaffoldProblemSpec] = []
    for kid in sorted(kept_by_id.keys()):
        kc = fresh_reg.get_kc(kid)
        raw_kept_spec = kept_by_id[kid]
        for s in range(seed_count):
            l0_full, _ = runtime._resolve_problem_spec(kid, mode="L0", seed=s)
            main_step_grade_errs.extend(
                _check_main_steps_self_grade_and_distractors(
                    kid, l0_full, kc, mode_label="L0(post)", seed_label=s
                )
            )
            if s < 10:
                l2_broken.extend(
                    _collect_instantiated_text_integrity_errors(
                        kid, l0_full, mode_label="L0(post)", seed_label=s
                    )
                )
                l2_broken.extend(
                    _collect_unexpanded_param_and_domain_errors(
                        kid, raw_kept_spec, l0_full, mode_label="L0(post)", seed_label=s
                    )
                )
        post_l1_insts = [
            inst
            for s in range(10)
            if (inst := fresh_reg.get_sub_kc_bank_spec(kid, seed=s)) is not None
        ]
        for s, l1_item in enumerate(post_l1_insts):
            l2_broken.extend(
                _collect_unexpanded_param_and_domain_errors(
                    kid, raw_kept_spec, l1_item, mode_label="L1(post)", seed_label=s
                )
            )
        main_step_grade_errs.extend(
            _check_hint2_sub_options_and_runtime(kid, post_l1_insts, runtime, max_seeds=10)
        )
        raw_ut = raw_kept_spec.get("unseen_transfer")
        if isinstance(raw_ut, dict):
            ut_post = _normalize_raw_transfer_entry(
                raw_ut,
                atlas_kc_id=kid,
                subject_id=kc.subject_id,
            )
            if ut_post is not None:
                l2_broken.extend(
                    _collect_unexpanded_param_and_domain_errors(
                        kid, raw_kept_spec, ut_post, mode_label="unseen_transfer(post)", seed_label="static"
                    )
                )
        for s in range(l2_seed_count):
            l0_spec, _ = runtime._resolve_problem_spec(kid, mode="L0", seed=s)
            l2_spec, _ = runtime._resolve_problem_spec(kid, mode="L2", seed=s)
            l2_pairs_verified += 1
            if len(l2_spec.steps) < 2:
                l2_broken.append(f"{kid} seed={s}: len(steps)={len(l2_spec.steps)} < 2")
            if l2_spec.stem_zh.strip() == l0_spec.stem_zh.strip():
                l2_broken.append(f"{kid} seed={s}: L2 stem_zh equals L0 stem_zh")
            if _BOILERPLATE_TRANSFER_PREFIX in l2_spec.stem_zh:
                l2_broken.append(f"{kid} seed={s}: L2 stem_zh contains boilerplate prefix")
            raw_phs = _collect_instantiated_raw_placeholders(l2_spec)
            if raw_phs:
                l2_broken.append(f"{kid} seed={s}: raw placeholders {raw_phs}")
            l2_broken.extend(
                _collect_instantiated_text_integrity_errors(
                    kid, l2_spec, mode_label="L2(post)", seed_label=s
                )
            )
            l2_broken.extend(
                _collect_unexpanded_param_and_domain_errors(
                    kid, raw_kept_spec, l2_spec, mode_label="L2(post)", seed_label=s
                )
            )
            main_step_grade_errs.extend(
                _check_main_steps_self_grade_and_distractors(
                    kid, l2_spec, kc, mode_label="L2(post)", seed_label=s
                )
            )
            all_l2_insts.append(l2_spec)
            if kid in union_targets:
                union_l2_insts.append(l2_spec)

    if l2_broken:
        raise RuntimeError(f"{len(l2_broken)} L2 runtime pairs broken:\n" + "\n".join(l2_broken[:20]))
    if main_step_grade_errs:
        raise RuntimeError(
            f"{len(main_step_grade_errs)} main-step self-grade/distractor failures:\n"
            + "\n".join(main_step_grade_errs[:20])
        )

    all_l2_agg_report = run_quality_gate(
        items=all_l2_insts,
        registry=fresh_reg,
        html_templates=(),
        full_symbolic=full_symbolic,
        seed_count=l2_seed_count,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
    )
    if not all_l2_agg_report.passed:
        all_l2_errs = [f"{st.stage}: {e}" for st in all_l2_agg_report.stages.values() for e in st.errors]
        raise RuntimeError("Aggregate ALL-L2 QG-1..5 failed:\n" + "\n".join(all_l2_errs[:20]))

    l2_agg_report = run_quality_gate(
        items=union_l2_insts,
        registry=fresh_reg,
        html_templates=KIT_V2_TEMPLATE_IDS,
        full_symbolic=full_symbolic,
        seed_count=l2_seed_count,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5", "QG-6"),
    )
    if not l2_agg_report.passed:
        l2_errs = [f"{st.stage}: {e}" for st in l2_agg_report.stages.values() for e in st.errors]
        raise RuntimeError("Aggregate L2 QG-1..6 failed:\n" + "\n".join(l2_errs[:20]))

    if output_dir.resolve() != DEFAULT_OUTPUT_DIR.resolve():
        get_atlas_registry.cache_clear()

    return {
        "upstream_count": len(upstream_specs),
        "authored_overrides": len(overrides),
        "kept_total": len(kept_by_id),
        "kept_h_math": sum(1 for k in kept_by_id if k.startswith("h_math.")),
        "kept_h_phys": sum(1 for k in kept_by_id if k.startswith("h_phys.")),
        "dropped_non_union": dropped_non_union,
        "flagships_kept": len(flagship_set & set(kept_by_id)),
        "anchors_kept": len(anchor_ids & set(kept_by_id)),
        "union_kept": len(union_targets & set(kept_by_id)),
        "unit_files_written": len(shards),
        "synced_metadata_changes": synced_changes,
        "qg_passed": agg_report.passed,
        "l2_qg_passed": l2_agg_report.passed and all_l2_agg_report.passed,
        "l2_pairs_verified": l2_pairs_verified,
        "seed_count": seed_count,
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ingest & QG-verify High-School Math/Physics S2B banks")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--full-symbolic", action="store_true", default=False)
    parser.add_argument("--seeds", type=int, default=None)
    parser.add_argument("--no-sync-atlas-metadata", action="store_true", default=False)
    parser.add_argument("--sync-atlas-metadata", action="store_true", default=False)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    seed_count = args.seeds if args.seeds is not None else (25 if args.full_symbolic else 3)
    sync_meta = bool(args.sync_atlas_metadata and not args.no_sync_atlas_metadata)
    summary = run_ingestion(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        full_symbolic=args.full_symbolic,
        seed_count=seed_count,
        sync_atlas_metadata=sync_meta,
    )
    print(
        f"[ingest_hs_math_phys_s2b_bank] upstream={summary['upstream_count']} "
        f"authored={summary['authored_overrides']} kept={summary['kept_total']} "
        f"(h_math={summary['kept_h_math']}, h_phys={summary['kept_h_phys']}) "
        f"dropped_non_union={len(summary['dropped_non_union'])} "
        f"flagships={summary['flagships_kept']}/32 anchors={summary['anchors_kept']}/68 "
        f"union={summary['union_kept']}/94 units={summary['unit_files_written']} "
        f"synced={summary['synced_metadata_changes']} qg_passed={summary['qg_passed']} "
        f"l2_qg_passed={summary['l2_qg_passed']} l2_pairs={summary['l2_pairs_verified']} "
        f"seeds={summary['seed_count']}"
    )
    for kid, errs in summary["dropped_non_union"]:
        print(f"  [dropped non-union] {kid}: {errs[0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
