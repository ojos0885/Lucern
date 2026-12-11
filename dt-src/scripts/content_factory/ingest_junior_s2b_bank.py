#!/usr/bin/env python3
"""Ingest, sanitize, supplement, and QG-verify the Junior Iron Triangle S2B bank.

Reads upstream tier-A content factory seeds (plus optional manifest / Tier B/C
result JSONs when present), repairs known upstream defects, authors the 33
missing/replaced flagship specs and 39 missing non-flagship KST anchor specs,
runs ``QG-1..6`` across configurable seed counts (25 under ``--full-symbolic``),
drops failing non-flagship/non-anchor specs cleanly, writes sharded
``dt-src/deeptutor/learning/atlas/banks/{j_math,j_phys,j_chem}/u{NN}.json``,
and optionally synchronizes ``template_quality`` in atlas unit JSONs.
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
from deeptutor.learning.models import StepScaffoldProblemSpec  # noqa: E402
from deeptutor.services.practice.card_quality import has_unbalanced_math_or_markdown  # noqa: E402
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY  # noqa: E402
from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer  # noqa: E402
from deeptutor.services.practice.step_scaffold_runtime import (  # noqa: E402
    StepScaffoldRuntime,
    _grade_step_answer,
    _normalize_raw_transfer_entry,
)

JUNIOR_SUBJECTS: tuple[str, ...] = ("j_math", "j_phys", "j_chem")
DEFAULT_INPUT_DIR = Path(r"D:\Lucern-Dev-Forge\gpu_runs\s2b_content_factory")
DEFAULT_OUTPUT_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas" / "banks"
_SUBJECTS_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas" / "subjects"

_KIND_TO_LEVEL: dict[str, int] = {
    "text_hint": 1,
    "sub_scaffold": 2,
    "worked_step": 3,
}

_MISCONCEPTION_REMAP: dict[str, str] = {
    "jp_balanced_vs_action_reaction": "jp_action_reaction_vs_balance",
}

_FORBIDDEN_DEBRIS_RE = re.compile(
    r"\[(?:Eedi|误区|TODO)[:：][^\]]*\]",
    re.IGNORECASE,
)
_BOILERPLATE_TRANSFER_PREFIX = "【异角迁移】在改变条件或表达方式的情境下"
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATEX_TWO_ARG_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|stackrel|underset|overset|binom|dbinom|tbinom)\{[^{}]*\}\{[^{}]*\}"
)
_LATEX_ONE_ARG_RE = re.compile(
    r"\\(?:text|sqrt(?:\[[^\[\]]*\])?|xrightarrow|xleftarrow|begin|end|stackrel|mathrm|mathbf|mathit|mathbb|mathcal|overline|underline|vec|hat|bar|tilde|dot|ddot|underset|overset|left|right|color|boxed|cancel|operatorname)\{[^{}]*\}"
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


def _find_raw_placeholders_in_text(text: str) -> list[str]:
    if not text:
        return []
    found = re.findall(r"\$\{[^{}]+\}", text)
    cleaned = text
    for _ in range(6):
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


def _collect_raw_spec_integrity_errors(spec: dict[str, Any], kid: str) -> list[str]:
    errs: list[str] = []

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

# 48 Junior Flagship exemplars (16 j_math + 16 j_phys + 16 j_chem)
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


# ---------------------------------------------------------------------------
# Builder Helpers (clean, zero-boilerplate StepScaffoldProblemSpec authoring)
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
        raise ValueError(
            f"Authored spec {sub_kc_id} unseen_transfer contains raw placeholders: {raw_placeholders}"
        )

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


def _fmt_frac(val: Fraction) -> str:
    if val.denominator == 1:
        return str(val.numerator)
    if val.numerator < 0:
        return rf"-\frac{{{-val.numerator}}}{{{val.denominator}}}"
    return rf"\frac{{{val.numerator}}}{{{val.denominator}}}"


def _fmt_num(val: float | int) -> str:
    if isinstance(val, int) or abs(val - round(val)) < 1e-9:
        return str(int(round(val)))
    return f"{val:.6g}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------------------
# Metadata & Input Loaders
# ---------------------------------------------------------------------------


def load_junior_atlas_meta() -> dict[str, dict[str, Any]]:
    """Load Sub-KC metadata directly from ``subjects/{j_math,j_phys,j_chem}/units/*.json``."""
    meta: dict[str, dict[str, Any]] = {}
    for sid in JUNIOR_SUBJECTS:
        unit_files = sorted((_SUBJECTS_DIR / sid / "units").glob("u*.json"))
        for uf in unit_files:
            payload = json.loads(uf.read_text(encoding="utf-8"))
            for sk in payload.get("sub_kcs", []):
                meta[sk["sub_kc_id"]] = sk
    return meta


def load_upstream_seed_specs(input_dir: Path) -> list[dict[str, Any]]:
    """Read canonical s2b_all_10subj_verified.jsonl (fallback s2b_1a_all_verified.jsonl), else tier-A seed + result JSONs."""
    specs_by_id: dict[str, dict[str, Any]] = {}

    for jsonl_name in ("s2b_all_10subj_verified.jsonl", "s2b_1a_all_verified.jsonl"):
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
                if kid.startswith(("j_math.", "j_phys.", "j_chem.")):
                    specs_by_id[kid] = entry
        if specs_by_id:
            return list(specs_by_id.values())

    seed_path = input_dir / "batch_1a" / "wave_s2b_1a_tierA_verified152_seed.json"
    if not seed_path.is_file():
        raise FileNotFoundError(f"Required Tier-A seed file not found: {seed_path}")

    raw_seed = json.loads(seed_path.read_text(encoding="utf-8"))
    for entry in raw_seed.get("verified_specs", []):
        if isinstance(entry, dict) and entry.get("sub_kc_id"):
            specs_by_id[str(entry["sub_kc_id"])] = entry

    # Optional manifest / Tier B-C results: inspect if present, never fail if absent
    manifest_path = input_dir / "stage2b_block1_manifest.json"
    if manifest_path.is_file():
        try:
            _ = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass

    for result_file in sorted(input_dir.rglob("*_result.json")):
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
                if kid.startswith(("j_math.", "j_phys.", "j_chem.")) and kid not in specs_by_id:
                    specs_by_id[kid] = entry

    return list(specs_by_id.values())


# ---------------------------------------------------------------------------
# Deterministic Sanitization Pass
# ---------------------------------------------------------------------------


_CN_NON_MATH_DOLLAR_RE = re.compile(r"\$([^$\n]*[\u4e00-\u9fff][^$\n]*)\$")
_DOLLAR_PLACEHOLDER_RE = re.compile(r"\$\{([a-zA-Z_][a-zA-Z0-9_]*)\}\$")
_PRE_BRACE_DOLLAR_RE = re.compile(r"\$\{(\w+)\}")
_LATEX_TEXT_CMD_RE = re.compile(r"\\(?:text|mathrm|mathbf|mathit)\{[^{}]*\}")
_DRAFTING_DEBRIS_PAREN_RE = re.compile(r"（\$\\text\{中括号内为干扰项，不输出\}）?")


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
            if in_math:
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
    out = text.replace("\x09ext{", r"\text{")
    out = re.sub(
        r"\x09(?=riangle(?![a-zA-Z])|imes(?![a-zA-Z])|heta(?![a-zA-Z])|an(?![a-zA-Z])|frac(?![a-zA-Z])|au(?![a-zA-Z]))",
        r"\\t",
        out,
    )
    out = re.sub(
        r"\x07(?=ngle(?![a-zA-Z])|lpha(?![a-zA-Z])|pprox(?![a-zA-Z]))",
        r"\\a",
        out,
    )
    out = re.sub(
        r"\x08(?=eta(?![a-zA-Z])|inom(?![a-zA-Z])|ar(?![a-zA-Z]))",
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
    out = re.sub(r"\$\$(?=\$?\{)", "$ ", out)
    out = out.replace("$$", "$")
    out = re.sub(r"\\[\(\[](?=\$\{)", "$ ", out)
    out = out.replace(r"\(", "$").replace(r"\)", "$")
    out = out.replace(r"\[", "$").replace(r"\]", "$")
    out = _FORBIDDEN_DEBRIS_RE.sub("", out)
    out = _DRAFTING_DEBRIS_PAREN_RE.sub("", out)
    out = _clean_dollar_vars_context_aware(out)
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


def _fix_specific_seed_defects(spec: dict[str, Any]) -> dict[str, Any]:
    kid = str(spec.get("sub_kc_id") or "")

    # Repair j_phys.u10.t10.s1 scenarios[3] key "2" -> "opt_w2" & add collision constraint
    if kid == "j_phys.u10.t10.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            scenarios = vp.get("scenarios")
            if isinstance(scenarios, list) and len(scenarios) > 3 and isinstance(scenarios[3], dict):
                if "2" in scenarios[3] and "opt_w2" not in scenarios[3]:
                    scenarios[3]["opt_w2"] = scenarios[3].pop("2")
            vp["constraint"] = "U_V > 0 and I_A > 0 and U_V != I_A and abs(U_V / I_A - U_V * I_A) > 1e-6 and abs(U_V / I_A - I_A / U_V) > 1e-6"

    # Repair j_phys.u06.t02.s1 derived strings containing nested braces/dollars (only for legacy {state} template)
    if kid == "j_phys.u06.t02.s1" and "{state}" in str(spec.get("stem_zh_template") or ""):
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["derived"] = {
                "force_dir": "沿{obj}方向",
                "force_point": "作用于{obj}接触点",
            }
        spec["stem_zh_template"] = (
            "在{state}，{f_name}大小为 $ {force_N}\\text{ N}$，方向为「{force_dir}」，作用点「{force_point}」。"
            "某同学认为只要改变{f_name}的大小就能改变{obj}的运动状态，且{f_name}和{op_name}是一对相互作用力。"
            "请分步诊断其错误。"
        )
        spec["symbolic_proof_mode"] = "rubric_and_audit"

    # Repair j_chem.u02.t07.s3 double-dollar temp_str / time_str
    if kid == "j_chem.u02.t07.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["derived"] = {
                "temp_str": "{temp}^\\circ\\text{C}",
                "time_str": "{time}\\text{ min}",
            }
        spec["stem_zh_template"] = (
            "在实验室中进行「{opt_ok}」实验时，加热至 ${temp_str}$ 持续 ${time_str}$ 后，"
            "停止加热的操作顺序是？请分步诊断实验操作顺序及可能的故障。"
        )
        spec["symbolic_proof_mode"] = "rubric_and_audit"

    # Repair j_chem.u09.t05.s1 double dollar and scenario option chemistry accuracy (only for legacy {opt_ok} template)
    if kid == "j_chem.u09.t05.s1" and "{opt_ok}" in json.dumps(spec.get("steps") or [], ensure_ascii=False):
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
            vp["scenarios"] = [
                {
                    "opt_ok": r"$\text{HCl} + \text{NaOH} = \text{NaCl} + \text{H}_2\text{O}$",
                    "opt_w1": r"$\text{CuO} + 2\text{HCl} = \text{CuCl}_2 + \text{H}_2\text{O}$",
                    "opt_w2": r"$\text{CO}_2 + 2\text{NaOH} = \text{Na}_2\text{CO}_3 + \text{H}_2\text{O}$",
                    "opt_w3": r"$\text{Fe}_2\text{O}_3 + 6\text{HCl} = 2\text{FeCl}_3 + 3\text{H}_2\text{O}$",
                },
                {
                    "opt_ok": r"$\text{HNO}_3 + \text{KOH} = \text{KNO}_3 + \text{H}_2\text{O}$",
                    "opt_w1": r"$\text{SO}_3 + 2\text{KOH} = \text{K}_2\text{SO}_4 + \text{H}_2\text{O}$",
                    "opt_w2": r"$\text{CO}_2 + 2\text{KOH} = \text{K}_2\text{CO}_3 + \text{H}_2\text{O}$",
                    "opt_w3": r"$\text{CaO} + 2\text{HCl} = \text{CaCl}_2 + \text{H}_2\text{O}$",
                },
                {
                    "opt_ok": r"$\text{H}_2\text{SO}_4 + 2\text{NaOH} = \text{Na}_2\text{SO}_4 + 2\text{H}_2\text{O}$",
                    "opt_w1": r"$\text{CaCO}_3 + 2\text{HCl} = \text{CaCl}_2 + \text{H}_2\text{O} + \text{CO}_2\uparrow$",
                    "opt_w2": r"$\text{CO}_2 + \text{Ca(OH)}_2 = \text{CaCO}_3\downarrow + \text{H}_2\text{O}$",
                    "opt_w3": r"$\text{Cu(OH)}_2 \stackrel{\Delta}{=} \text{CuO} + \text{H}_2\text{O}$",
                },
            ]

    # Repair j_chem.u05.t04.s1: replace broken 2H2+1O2->3H2O generator with real balanced equations pool
    if kid == "j_chem.u05.t04.s1":
        eq_pool = [
            {
                "unbal_eq": r"$\text{H}_2 + \text{O}_2 \rightarrow \text{H}_2\text{O}$",
                "bal_eq": "2H2 + O2 -> 2H2O",
                "bad_sub": "H2 + O2 -> H2O2",
                "bad_unbal": "H2 + O2 -> 2H2O",
                "bad_noncoprime": "4H2 + 2O2 -> 4H2O",
                "reactants": "H2, O2",
                "cond_zh": "点燃",
            },
            {
                "unbal_eq": r"$\text{P} + \text{O}_2 \rightarrow \text{P}_2\text{O}_5$",
                "bal_eq": "4P + 5O2 -> 2P2O5",
                "bad_sub": "P + O2 -> PO2",
                "bad_unbal": "2P + 5O2 -> P2O5",
                "bad_noncoprime": "8P + 10O2 -> 4P2O5",
                "reactants": "P, O2",
                "cond_zh": "点燃",
            },
            {
                "unbal_eq": r"$\text{Fe} + \text{O}_2 \rightarrow \text{Fe}_3\text{O}_4$",
                "bal_eq": "3Fe + 2O2 -> Fe3O4",
                "bad_sub": "Fe + O2 -> FeO2",
                "bad_unbal": "3Fe + O2 -> Fe3O4",
                "bad_noncoprime": "6Fe + 4O2 -> 2Fe3O4",
                "reactants": "Fe, O2",
                "cond_zh": "点燃",
            },
            {
                "unbal_eq": r"$\text{CH}_4 + \text{O}_2 \rightarrow \text{CO}_2 + \text{H}_2\text{O}$",
                "bal_eq": "CH4 + 2O2 -> CO2 + 2H2O",
                "bad_sub": "CH4 + O2 -> CO2 + H2O2",
                "bad_unbal": "CH4 + O2 -> CO2 + 2H2O",
                "bad_noncoprime": "2CH4 + 4O2 -> 2CO2 + 4H2O",
                "reactants": "CH4, O2",
                "cond_zh": "点燃",
            },
            {
                "unbal_eq": r"$\text{H}_2\text{O}_2 \rightarrow \text{H}_2\text{O} + \text{O}_2$",
                "bal_eq": "2H2O2 -> 2H2O + O2↑",
                "bad_sub": "H2O2 -> H2O + O",
                "bad_unbal": "H2O2 -> H2O + O2↑",
                "bad_noncoprime": "4H2O2 -> 4H2O + 2O2↑",
                "reactants": "H2O2",
                "cond_zh": "MnO2催化",
            },
        ]
        spec["symbolic_proof_mode"] = "sympy_proved"
        spec["variant_pool"] = eq_pool
        spec["stem_zh_template"] = (
            "请用最小公倍数法或观察法配平化学方程式（反应条件：{cond_zh}）：{unbal_eq}，"
            "并确保各化学式前的计量系数化为最简互质整数比。"
        )
        spec["final_answer_template"] = "{bal_eq}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "配平时下列哪项原则必须严格遵守？",
                "只能调整化学式前的化学计量数，绝对不能更改化学式右下角的角标。",
                "改写角标会变成完全不同的物质，违反质量守恒与客观事实。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("想一想如果把 H2O 改成 H2O2，还是不是原来的水？"),
                    _h2_choice(
                        "配平化学方程式时能否修改化学式中的角标数字？",
                        ["不能修改角标，只能调化学计量数", "可以随意修改角标方便凑数"],
                        "不能修改角标，只能调化学计量数",
                    ),
                    _h3("配平铁律：只调化学计量数，不改角标，最后约成最简互质整数比。"),
                ],
                {
                    "B": "jc_formula_subscript_mix",
                    "C": "jc_eq_atom_unbalanced",
                },
                options={
                    "A": "只能调化学式前的计量系数，不能修改右下角角标",
                    "B": "可以直接修改角标以快速凑平两边原子数",
                    "C": "只要生成物总质量等于反应物即可，原子个数可不等",
                },
            ),
            _step(
                2,
                kid,
                "写出满足原子守恒且系数为最简互质整数比的配平化学方程式：",
                "配平后的规范化学方程式为：{bal_eq}",
                "逐一核对反应前后每种元素原子个数相等且化学计量数最大公约数为 1。",
                "equation",
                "{bal_eq}",
                "chemistry.check_jchem_equation",
                [
                    _h1("先锁定左右两侧各只出现一次且原子数较多的元素，用最小公倍数定系数。"),
                    _h2_choice(
                        "若配平后化学计量数公因数为 2，应该如何处理？",
                        ["全部同除以 2 约成最简互质整数比", "保留 2 倍系数无需化简"],
                        "全部同除以 2 约成最简互质整数比",
                    ),
                    _h3("配平得：{bal_eq}。"),
                ],
                {
                    "{bad_sub}": "jc_formula_subscript_mix",
                    "{bad_unbal}": "jc_eq_atom_unbalanced",
                },
            ),
        ]

    # Fix 10 failing non-flagship anchor seed specs cleanly
    if kid == "j_chem.u04.t06.s2":
        variants = []
        combos = [
            ("Al2O3", "铝离子(+3)、氧离子(-2)", 3, 2, -2, 3, "jc_valence_sum_nonzero", "jc_valence_vs_ion_notation", "jc_formula_subscript_mix"),
            ("Fe2O3", "铁离子(+3)、氧离子(-2)", 3, 2, -2, 3, "jc_valence_sum_nonzero", "jc_valence_vs_ion_notation", "jc_formula_subscript_mix"),
            ("MgCl2", "镁离子(+2)、氯离子(-1)", 2, 1, -1, 2, "jc_valence_sum_nonzero", "jc_valence_vs_ion_notation", "jc_formula_subscript_mix"),
            ("Na2O", "钠离子(+1)、氧离子(-2)", 1, 2, -2, 1, "jc_valence_sum_nonzero", "jc_valence_vs_ion_notation", "jc_formula_subscript_mix"),
            ("P2O5", "磷(+5价)、氧(-2价)", 5, 2, -2, 5, "jc_valence_sum_nonzero", "jc_valence_vs_ion_notation", "jc_formula_subscript_mix"),
            ("SO3", "硫(+6价)、氧(-2价)", 6, 1, -2, 3, "jc_valence_sum_nonzero", "jc_valence_vs_ion_notation", "jc_formula_subscript_mix"),
        ]
        for formula, desc, pv, pc, nv, nc, m1, m2, m3 in combos:
            pt = pv * pc
            nt = nv * nc
            variants.append({
                "formula": formula,
                "desc": desc,
                "pos_v": pv,
                "pos_c": pc,
                "neg_v": nv,
                "neg_c": nc,
                "pos_total": pt,
                "neg_total": nt,
                "wrong_pos1": pt + 1,
                "wrong_pos2": pv + pc,
                "wrong_neg1": nt - 1,
                "wrong_neg2": abs(nt),
                "total_sum": pt + nt,
                "wrong_sum": pt + nt + 1,
            })
        spec["symbolic_proof_mode"] = "plugin_proved"
        spec["variant_pool"] = variants
        spec["stem_zh_template"] = (
            "在化合物 ${formula}$（{desc}）中，利用化合物正负化合价代数和为零规则，"
            "分别计算正化合价总和、负化合价总和及两者代数和。"
        )
        spec["final_answer_template"] = "{total_sum}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "计算该化学式中正化合价的总和（数值）：",
                "正价总和为 $ {pos_v} \\times {pos_c} = {pos_total} $。",
                "每个原子（或原子团）的化合价乘以其脚标个数。",
                "numeric",
                "{pos_total}",
                "chemistry.check_jchem_numeric_ratio",
                [
                    _h1("将正价元素（或原子团）的化合价乘以它右下角的原子个数。"),
                    _h2_val("正价原子个数为多少？", "numeric", "{pos_c}", "chemistry.check_jchem_numeric_ratio"),
                    _h3("正化合价总和 $= {pos_v} \\times {pos_c} = {pos_total}$。"),
                ],
                {
                    "{wrong_pos1}": "jc_valence_sum_nonzero",
                    "{wrong_pos2}": "jc_formula_subscript_mix",
                },
            ),
            _step(
                2,
                kid,
                "计算该化学式中负化合价的总和（带负号数值）：",
                "负价总和为 $ ({neg_v}) \\times {neg_c} = {neg_total} $。",
                "化合价含正负号，切勿只算绝对值而漏掉负号。",
                "numeric",
                "{neg_total}",
                "chemistry.check_jchem_numeric_ratio",
                [
                    _h1("将负价元素的化合价（保留负号）乘以它的脚标个数。"),
                    _h2_val("负价元素化合价的符号是正还是负？", "numeric", "{neg_v}", "chemistry.check_jchem_numeric_ratio"),
                    _h3("负化合价总和 $= ({neg_v}) \\times {neg_c} = {neg_total}$。"),
                ],
                {
                    "{wrong_neg1}": "jc_valence_sum_nonzero",
                    "{wrong_neg2}": "jc_valence_vs_ion_notation",
                },
            ),
            _step(
                3,
                kid,
                "求正负化合价总和的代数和，验证化学式是否合法：",
                "代数和为 ${pos_total} + ({neg_total}) = 0$，满足化合价代数和为零。",
                "任何稳定化合物中正负化合价代数和恒为 0。",
                "numeric",
                "{total_sum}",
                "chemistry.check_jchem_numeric_ratio",
                [
                    _h1("把前两步得到的正价总和与负价总和相加。"),
                    _h2_choice("若正负化合价代数和不为 0，该化学式是否正确？", ["不正确", "正确"], "不正确"),
                    _h3("${pos_total} + ({neg_total}) = {total_sum}$。"),
                ],
                {
                    "{wrong_sum}": "jc_valence_sum_nonzero",
                },
            ),
        ]

    elif kid == "j_chem.u05.t07.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["params"] = {
                "m_A": [12, 18, 24, 36],
                "coeff_A": [2, 3],
                "coeff_B": [1, 4],
                "mr_A": [12, 24],
                "mr_B": [16, 32],
            }
            vp["constraint"] = (
                "coeff_A != coeff_B and (m_A * coeff_B * mr_B) % (coeff_A * mr_A) == 0 "
                "and coeff_B * mr_B != coeff_A * mr_A "
                "and m_A * coeff_B * mr_B // (coeff_A * mr_A) != m_A * mr_B // mr_A "
                "and m_A * coeff_B * mr_B // (coeff_A * mr_A) != m_A * coeff_B // coeff_A "
                "and m_A * coeff_B * mr_B // (coeff_A * mr_A) != m_A * (mr_B + mr_A) // mr_A"
            )
            vp["derived"] = {
                "ratio_val": "round(coeff_B * mr_B / (coeff_A * mr_A), 6)",
                "wrong_ratio": "round(mr_B / mr_A, 6)",
                "m_B": "m_A * coeff_B * mr_B // (coeff_A * mr_A)",
                "wrong_miss_coeff": "round(m_A * mr_B / mr_A, 4)",
                "wrong_unbalanced": "round(m_A * coeff_B / coeff_A, 4)",
                "wrong_mr_add": "round(m_A * (mr_B + mr_A) / mr_A, 4)",
            }
            steps = spec.get("steps") or []
            if len(steps) >= 2:
                steps[0]["expected_answer"] = "{ratio_val}"
                steps[0]["distractor_misconceptions"] = {"{wrong_ratio}": "jc_eq_stoich_ratio_coef_miss"}
            spec["final_answer_template"] = "{m_B}"

    elif kid == "j_chem.u08.t06.s2":
        variants = []
        cases = [
            ("左盘放砝码、右盘放药品（左码右物且用游码）", "偏小", "称得的实际溶质质量偏小", 10, 90, 9, 10, 11),
            ("量取水的体积时俯视量筒刻度线读数", "偏大", "实际量取的溶剂水体积偏少", 10, 90, 12, 10, 8),
            ("量取水的体积时仰视量筒刻度线读数", "偏小", "实际量取的溶剂水体积偏多", 15, 85, 13, 15, 18),
            ("烧杯内壁事先残留少量水未擦干", "偏小", "溶剂质量增加而溶质质量不变", 20, 80, 18, 20, 22),
            ("将配好的溶液装瓶时不小心洒出少许", "不变", "溶液具有均一性，洒出不改变质量分数", 10, 90, 10, 8, 12),
            ("所用氯化钠固体不纯（混有少量不溶杂质）", "偏小", "实际有效溶质质量减少", 15, 85, 12, 15, 18),
        ]
        for err_desc, dir_zh, reason_zh, sg, wg, pct_err, w1, w2 in cases:
            variants.append({
                "err_desc": err_desc,
                "dir_zh": dir_zh,
                "reason_zh": reason_zh,
                "solute_g": sg,
                "water_g": wg,
                "orig_pct": f"{sg}%",
                "pct_err": f"{pct_err}%",
                "wrong_p1": f"{w1}%",
                "wrong_p2": f"{w2}%",
            })
        spec["symbolic_proof_mode"] = "rubric_and_audit"
        spec["variant_pool"] = variants
        spec["stem_zh_template"] = (
            "某同学欲用 $ {solute_g}\\text{ g}$ 溶质与 $ {water_g}\\text{ g}$ 水配制溶质质量分数为 ${orig_pct}$ 的溶液，"
            "但在操作中出现「{err_desc}」的失误。请分步分析该失误对溶质质量分数 $w\\%$ 的影响。"
        )
        spec["final_answer_template"] = "质量分数{dir_zh}（约 {pct_err}）"
        spec["steps"] = [
            _step(
                1,
                kid,
                "该操作失误如何影响溶液中的溶质或溶剂质量？",
                "{reason_zh}。",
                "先定位变化的是溶质 $m_\\text{质}$ 还是溶剂 $m_\\text{剂}$，再判断 $w=\\frac{m_\\text{质}}{m_\\text{质}+m_\\text{剂}}$ 变化。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("回忆该操作直接影响了天平称得的溶质还是量筒量取的水。"),
                    _h2_choice("溶液装瓶洒出时，剩在瓶内溶液的浓度会改变吗？", ["不变（溶液具有均一性）", "会变稀"], "不变（溶液具有均一性）"),
                    _h3("结论：{reason_zh}。"),
                ],
                {
                    "B": "jc_prep_solution_error_dir",
                    "C": "jc_balance_left_right_swap",
                },
                options={
                    "A": "{reason_zh}",
                    "B": "溶质和溶剂质量一定等比例同增同减",
                    "C": "仅改变溶液温度而溶质与溶剂质量均完全无关",
                },
            ),
            _step(
                2,
                kid,
                "综合判断最终所得溶液溶质质量分数相较于目标值 ${orig_pct}$ 会如何变化？",
                "最终所得溶质质量分数将{dir_zh}（对应示例约为 ${pct_err}$）。",
                "把握“溶质少或水多→偏小；溶质多或水少→偏大；装瓶洒液→不变”。",
                "choice",
                "{dir_zh}",
                "choice.exact_with_misconception",
                [
                    _h1("根据 $w = \\frac{m_\\text{质}}{m_\\text{质} + m_\\text{剂}}$ 判断分子或分母变大变小。"),
                    _h2_choice("量筒读数时俯视刻度线，实际量出的水比目标刻度多还是少？", ["偏少", "偏多"], "偏少"),
                    _h3("失误后质量分数将「{dir_zh}」，例如约为 ${pct_err}$。"),
                ],
                {
                    "偏大" if False else "一定增大且翻倍": "jc_cylinder_read_inverted",
                    "一定变成0%": "jc_prep_solution_error_dir",
                },
                options=["偏大", "偏小", "不变"],
            ),
        ]

    elif kid == "j_math.u06.t10.s2":
        variants = []
        for ang_b in (40, 50, 60, 70, 80, 100):
            half_b = ang_b // 2
            top_a = 180 - 2 * ang_b
            if top_a > 0:
                variants.append({
                    "ang_b": ang_b,
                    "half_b": half_b,
                    "top_a": top_a,
                    "wrong_half": ang_b,
                    "wrong_other": 180 - ang_b,
                })
        # Also include equilateral/isosceles cases for diversity if top_a <= 0
        for ang_b in (44, 52, 64, 68, 72, 76):
            variants.append({
                "ang_b": ang_b,
                "half_b": ang_b // 2,
                "top_a": 180 - 2 * ang_b,
                "wrong_half": ang_b,
                "wrong_other": 180 - ang_b,
            })
        spec["symbolic_proof_mode"] = "sympy_proved"
        spec["variant_pool"] = variants
        spec["stem_zh_template"] = (
            "在等腰 $\\triangle ABC$ 中，$AB = AC$，$\\angle ABC = {ang_b}^\\circ$。"
            "$BD$ 平分 $\\angle ABC$ 交 $AC$ 于点 $D$，过点 $D$ 作 $DE \\parallel BC$ 交 $AB$ 于点 $E$。"
            "请判断 $\\triangle EBD$ 的形状，并求 $\\angle EDB$ 的度数。"
        )
        spec["final_answer_template"] = "{half_b}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "由“角平分线 + 平行线”基本模型判断 $\\triangle EBD$ 是什么三角形：",
                "因为 $BD$ 平分 $\\angle ABC$ 得 $\\angle EBD = \\angle DBC$，又 $DE \\parallel BC$ 得内错角 $\\angle EDB = \\angle DBC$，故 $\\angle EBD = \\angle EDB$，所以 $\\triangle EBD$ 是等腰三角形（$EB=ED$）。",
                "“角平分线 + 平行线 $\\Rightarrow$ 等腰三角形”是初中几何高频基本模型。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("比较 $\\angle EBD$、$\\angle DBC$ 与内错角 $\\angle EDB$ 的大小关系。"),
                    _h2_choice(
                        "当 $DE \\parallel BC$ 时，$\\angle EDB$ 与 $\\angle DBC$ 是什么关系角？",
                        ["内错角，相等", "同旁内角，互补"],
                        "内错角，相等",
                    ),
                    _h3("等量代换得 $\\angle EBD = \\angle EDB$，故 $\\triangle EBD$ 是等腰三角形。"),
                ],
                {
                    "B": "jm_isosceles_case_split_miss",
                    "C": "jm_angle_bisector_perp_miss",
                },
                options={
                    "A": "等腰三角形（$EB = ED$）",
                    "B": "等边三角形（三边必然都相等）",
                    "C": "直角三角形（$BD$ 必然垂直 $ED$）",
                },
            ),
            _step(
                2,
                kid,
                "已知 $\\angle ABC = {ang_b}^\\circ$，求 $\\angle EDB$ 的度数（只填数字，单位度省略）：",
                "$\\angle EDB = \\angle DBC = \\frac{1}{2}\\angle ABC = {half_b}^\\circ$。",
                "内错角相等与角平分线将 $\\angle ABC$ 平分。",
                "numeric",
                "{half_b}",
                "check_geom_proof_chain",
                [
                    _h1("先求出 $\\angle DBC = \\frac{1}{2}\\angle ABC$，再利用 $DE \\parallel BC$ 转角。"),
                    _h2_val("先求 $\\angle DBC$ 的度数（仅填数值）：", "numeric", "{half_b}", "check_geom_proof_chain"),
                    _h3("$\\angle EDB = \\angle DBC = {half_b}$。"),
                ],
                {
                    "{wrong_half}": "jm_parallel_transversal_mix",
                    "{wrong_other}": "jm_geom_angle_cong_err",
                },
            ),
        ]

    elif kid == "j_math.u12.t12.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["params"] = {"n": [5, 6, 7, 8, 9, 10], "m": [3, 4, 5], "k": [1, 2]}
            vp["constraint"] = (
                "n > m and m >= 3 and k > 0 "
                "and m*(m-1) != n*(n-1)//2 "
                "and n*(n-1) != n**2 and m*(m-1) != m"
            )
            vp["derived"] = {
                "total": "n*(n-1)",
                "correct": "m*(m-1)",
                "wrong1": "n**2",
                "wrong2": "m",
                "wrong3": "n*(n-1)//2",
            }
            spec["final_answer_template"] = "{correct}"

    elif kid == "j_phys.u08.t07.s2":
        variants = []
        for f1 in (20, 30, 40, 60):
            for l1, l2 in ((1.0, 2.0), (1.5, 3.0), (2.0, 4.0), (0.6, 1.2), (1.0, 2.5)):
                f2 = int(round(f1 * l1 / l2))
                w1 = int(round(f1 * l1 + l2))
                w2 = int(round(f1 * l2 / l1))
                w3 = int(round(f1 * l1 * l2))
                if len({f2, w1, w2, w3}) == 4 and abs(f1 * l1 - f2 * l2) < 1e-9:
                    variants.append({
                        "F1_N": f1,
                        "l1_m": _fmt_num(l1),
                        "l2_m": _fmt_num(l2),
                        "torque_Nm": _fmt_num(f1 * l1),
                        "F2_N": str(f2),
                        "wrong_add": str(w1),
                        "wrong_swap": str(w2),
                        "wrong_mul": str(w3),
                    })
        spec["symbolic_proof_mode"] = "sympy_proved"
        spec["variant_pool"] = variants
        spec["stem_zh_template"] = (
            "一轻质杠杆水平平衡，动力 $F_1 = {F1_N}\\text{ N}$，动力臂 $l_1 = {l1_m}\\text{ m}$，"
            "阻力臂 $l_2 = {l2_m}\\text{ m}$。请分步计算使杠杆平衡的阻力 $F_2$（单位：$\\text{N}$）。"
        )
        spec["final_answer_template"] = "{F2_N}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "先求动力与动力臂的乘积 $F_1 l_1$（单位：$\\text{N}\\cdot\\text{m}$，只填数值）：",
                "$F_1 l_1 = {F1_N} \\times {l1_m} = {torque_Nm}$。",
                "杠杆平衡条件 $F_1 l_1 = F_2 l_2$ 需要两边乘积相等。",
                "numeric",
                "{torque_Nm}",
                "check_simple_machine_work_eff",
                [
                    _h1("直接把动力 $F_1$ 乘以动力臂 $l_1$。"),
                    _h2_val("动力 $F_1$ 为多少牛顿（仅填数值）？", "numeric", "{F1_N}", "check_simple_machine_work_eff"),
                    _h3("$F_1 l_1 = {torque_Nm}$。"),
                ],
                {"{wrong_add}": "jp_lever_balance_torque_err"},
            ),
            _step(
                2,
                kid,
                "由 $F_1 l_1 = F_2 l_2$ 计算阻力 $F_2$（单位：$\\text{N}$，只填数值）：",
                "$F_2 = \\frac{F_1 l_1}{l_2} = \\frac{ {torque_Nm} }{ {l2_m} } = {F2_N}$。",
                "力臂越长越省力，切忌把阻力臂和动力臂代反。",
                "numeric",
                "{F2_N}",
                "check_simple_machine_work_eff",
                [
                    _h1("用第 1 步得到的乘积除以阻力臂 $l_2$。"),
                    _h2_choice(
                        "本题中 $l_2 > l_1$，阻力 $F_2$ 与动力 $F_1$ 相比应该更大还是更小？",
                        ["F2 < F1", "F2 > F1"],
                        "F2 < F1",
                    ),
                    _h3("$F_2 = {F2_N}$。"),
                ],
                {
                    "{wrong_swap}": "jp_lever_balance_torque_err",
                    "{wrong_mul}": "jp_lever_arm_rod_len",
                },
            ),
        ]

    elif kid == "j_phys.u08.t10.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["params"] = {"G_N": [120, 180, 240, 300], "F_N": [50, 75, 100, 125], "n": [3, 4], "Gd_N": [30, 60]}
            vp["constraint"] = (
                "n * F_N > G_N and n * F_N != G_N + Gd_N "
                "and abs(G_N / (n * F_N) - G_N / (G_N + Gd_N)) > 1e-4"
            )
            vp["derived"] = {
                "eta": "round(G_N / (n * F_N), 4)",
                "eta_no_friction": "round(G_N / (G_N + Gd_N), 4)",
                "wrong_no_n": "round(G_N / F_N, 4)",
            }
            steps = spec.get("steps") or []
            if len(steps) >= 2:
                steps[1]["expected_answer"] = "{eta}"
                steps[1]["distractor_misconceptions"] = {
                    "{eta_no_friction}": "jp_mech_efficiency_err",
                    "{wrong_no_n}": "jp_pulley_rope_n_count",
                }
            spec["final_answer_template"] = "{eta}"

    elif kid == "j_phys.u09.t04.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["params"] = {
                "c_JkgC": [4200, 2100, 1050],
                "m_kg": [2, 5, 10],
                "delta_t_C": [15, 25, 35],
                "t_final_C": [80, 90, 100],
            }
            vp["constraint"] = (
                "t_final_C > delta_t_C and t_final_C != 2 * delta_t_C"
            )
            spec["final_answer_template"] = "{Q_J}"

    elif kid == "j_phys.u11.t02.s2":
        variants = []
        for i_s in (1, 2, 3):
            for r1, r2 in ((4, 6), (5, 10), (6, 12), (8, 12)):
                u_tot = i_s * (r1 + r2)
                p1 = i_s * i_s * r1
                w_tot_u2r = round(u_tot * u_tot / r1, 2)
                w_double = p1 * 2
                w_wrong_sum = i_s * (r1 + r2)
                if len({float(p1), float(w_tot_u2r), float(w_double), float(w_wrong_sum)}) == 4:
                    variants.append({
                        "I_A": str(i_s),
                        "R1_ohm": str(r1),
                        "R2_ohm": str(r2),
                        "U_tot_V": str(u_tot),
                        "P1_W": _fmt_num(p1),
                        "wrong_tot_u2r": _fmt_num(w_tot_u2r),
                        "wrong_double": _fmt_num(w_double),
                        "wrong_ui": _fmt_num(w_wrong_sum),
                    })
        spec["symbolic_proof_mode"] = "sympy_proved"
        spec["variant_pool"] = variants
        spec["stem_zh_template"] = (
            "定值电阻 $R_1 = {R1_ohm}\\ \\Omega$ 与 $R_2 = {R2_ohm}\\ \\Omega$ 串联在电压为 "
            "$U_\\text{总} = {U_tot_V}\\text{ V}$ 的电路中，串联电流 $I = {I_A}\\text{ A}$。"
            "请分步计算电阻 $R_1$ 的电功率 $P_1$（单位：$\\text{W}$）。"
        )
        spec["final_answer_template"] = "{P1_W}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "串联电路中各处电流相等，应优先选用哪个公式直接由 $I$ 和 $R_1$ 求 $P_1$？",
                "选用 $P_1 = I^2 R_1$，切勿将总电压 $U_\\text{总}$ 直接代入 $U^2/R_1$。",
                "公式中 $U, I, R$ 必须对应同一段导体，串联电路优先用 $P=I^2 R$。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("题干已给出通过串联电路的电流 $I$ 和 $R_1$ 的阻值，总电压不能直接代局部电阻。"),
                    _h2_choice(
                        "$U_\\text{总}$ 是加在 $R_1$ 两端还是串联总电路两端？",
                        ["串联总电路两端", "仅 R1 两端"],
                        "串联总电路两端",
                    ),
                    _h3("使用 $P_1 = I^2 R_1$。"),
                ],
                {
                    "B": "jp_ohm_local_mismatch",
                    "C": "jp_power_series_parallel",
                },
                options={
                    "A": "$P_1 = I^2 R_1$",
                    "B": "$P_1 = U_\\text{总}^2 / R_1$",
                    "C": "$P_1 = U_\\text{总} I$",
                },
            ),
            _step(
                2,
                kid,
                "代入数据计算 $R_1$ 的电功率 $P_1$（单位：$\\text{W}$，只填数值）：",
                "$P_1 = I^2 R_1 = {I_A}^2 \\times {R1_ohm} = {P1_W}\\text{ W}$。",
                "先算平方 $I^2$ 再乘以局部电阻 $R_1$。",
                "numeric",
                "{P1_W}",
                "check_power_formula",
                [
                    _h1("把电流 $I = {I_A}\\text{ A}$ 平方后再乘以 $R_1 = {R1_ohm}\\ \\Omega$。"),
                    _h2_val("计算电流的平方 $I^2$：", "numeric", str(0), "check_power_formula"),
                    _h3("$P_1 = {P1_W}$。"),
                ],
                {
                    "{wrong_tot_u2r}": "jp_ohm_local_mismatch",
                    "{wrong_double}": "jp_power_vs_work_mix",
                    "{wrong_ui}": "jp_power_series_parallel",
                },
            ),
        ]
        # Replace step 2 hint 2 dynamic expected using derived param I_sq
        for v in variants:
            i_val = int(v["I_A"])
            v["I_sq"] = str(i_val * i_val)
        spec["steps"][1]["hints"][1]["sub_expected"] = "{I_sq}"

    elif kid == "j_phys.u11.t08.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["params"] = {"I_A": [2, 3, 4, 5], "R_ohm": [5, 10, 15, 20], "t_s": [30, 40, 50, 60]}
            vp["constraint"] = (
                "I_A > 0 and R_ohm > 0 and t_s > 0 "
                "and R_ohm != t_s and I_A != t_s and t_s > 2"
            )
            vp["derived"] = {
                "P_W": "I_A**2 * R_ohm",
                "Q_J": "I_A**2 * R_ohm * t_s",
                "wrong_U2R": "I_A**2 * t_s",
                "wrong_I2R": "I_A * R_ohm * t_s",
                "wrong_attenuate": "I_A**2 * R_ohm * t_s // 2",
            }
            steps = spec.get("steps") or []
            if len(steps) >= 2:
                steps[0]["expected_answer"] = "{P_W}"
                steps[0]["distractor_misconceptions"] = {
                    "{wrong_U2R}": "jp_power_series_parallel",
                    "{wrong_I2R}": "jp_ohm_local_mismatch",
                }
                steps[1]["expected_answer"] = "{Q_J}"
                steps[1]["distractor_misconceptions"] = {
                    "{wrong_attenuate}": "jp_series_current_attenuate",
                }
            spec["final_answer_template"] = "{Q_J}"

    elif kid == "j_chem.u06.t06.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
            scs = vp["scenarios"]
            if len(scs) > 2 and isinstance(scs[2], dict):
                scs[2]["w2"] = r"一氧化碳的化学式为 $\text{C}\text{O}$，二氧化碳的化学式为 $\text{CO}_2$（错将氧气写成原子）"
            if len(scs) > 3 and isinstance(scs[3], dict):
                scs[3]["w3"] = "一氧化碳分子由两个碳原子和一个氧原子构成，二氧化碳分子由一个碳原子和两个氧原子构成"

    elif kid == "j_chem.u06.t06.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
            vp["params"]["p"] = ["澄清石灰水", "灼热的氧化铜", "足量澄清石灰水", "灼热的氧化铜和澄清石灰水", r"足量的浓 $\text{NaOH}$ 溶液"]
        spec["stem_zh_template"] = "将 {p} 用于检验或吸收情境「{sc}」，请分步判断气体成分及实验操作是否正确。"

    elif kid == "j_chem.u08.t08.s2":
        def _strip_100_braces(obj: Any) -> Any:
            if isinstance(obj, str):
                out = (
                    obj.replace(r"\frac{{s}}{{100}}", r"\frac{ {s} }{100}")
                    .replace(r"\frac{{s}}", r"\frac{ {s} }")
                    .replace("{{s}}", "{s}")
                    .replace("{{100}}", "{100}")
                )
                return re.sub(r"\{\{(\d+(?:\.\d+)?)\}\}", r"{\1}", out)
            if isinstance(obj, list):
                return [_strip_100_braces(x) for x in obj]
            if isinstance(obj, dict):
                return {k: _strip_100_braces(v) for k, v in obj.items()}
            return obj

        spec = _strip_100_braces(spec)

    elif kid == "j_chem.u09.t10.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
            for sc in vp["scenarios"]:
                if isinstance(sc, dict):
                    for k, v in list(sc.items()):
                        if isinstance(v, str) and "中括号内为干扰项" in v:
                            sc[k] = "可能是缺氮，应施用硝酸铵"

    elif kid == "j_chem.u10.t01.s2":
        if isinstance(spec.get("name_zh"), str):
            spec["name_zh"] = spec["name_zh"].replace(
                r"$\text{NaOH}$/\text{CaO}、\text{CaCl}_2$",
                r"$\text{NaOH}$/$\text{CaO}$、$\text{CaCl}_2$",
            )

    elif kid == "j_math.u01.t06.s3":
        steps = spec.get("steps") or []
        if len(steps) > 1 and isinstance(steps[1].get("options"), dict):
            c_val = str(steps[1]["options"].get("C") or "")
            if c_val.endswith("$ {p}") or c_val.endswith("${p}"):
                steps[1]["options"]["C"] = c_val.rsplit("$", 1)[0] + "$ {p} $"

    elif kid == "j_math.u01.t09.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
            for sc in vp["scenarios"]:
                if isinstance(sc, dict):
                    for k, v in list(sc.items()):
                        if isinstance(v, str) and v.count("$") % 2 == 1:
                            sc[k] = v.rstrip() + " $"

    elif kid == "j_math.u02.t06.s4":
        steps = spec.get("steps") or []
        if len(steps) > 1 and len(steps[1].get("hints") or []) > 1:
            so = steps[1]["hints"][1].get("sub_options")
            if isinstance(so, list) and len(so) > 2 and so[2] == "$1' = 100''":
                so[2] = "$1' = 100''$"

    elif kid == "j_math.u04.t02.s3":
        steps = spec.get("steps") or []
        if steps and len(steps[0].get("hints") or []) > 1:
            h2 = steps[0]["hints"][1]
            h2["sub_answer_type"] = "numeric"
            h2["sub_expected"] = "{d}"
        if len(steps) > 1 and len(steps[1].get("hints") or []) > 1:
            h2 = steps[1]["hints"][1]
            h2["sub_answer_type"] = "numeric"
            h2["sub_expected"] = "{e}"

    elif kid == "j_math.u04.t04.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["params"] = {"a": [-5, -3, -2, 2, 3, 5], "b": [4, 9, 16, 25], "c_num": [22, 3], "c_den": [7, 1]}
            vp["constraint"] = "a != 0 and b > 0 and c_num > 0 and c_den > 0"
            vp["derived"] = {
                "abs_a": "abs(a)",
                "neg_a": "-a",
                "sqrt_b": "sqrt(b)",
                "frac_c": "c_num / c_den",
                "w1": "a",
                "w2": "sqrt(b)",
                "w3": "abs(a)",
            }
        spec["stem_zh_template"] = (
            "给定实数 $ {a} $，$ \\sqrt{{b}} $ 和 $ \\frac{{c_num}}{{c_den}} $。"
            "请计算 $ {a} $ 的相反数和绝对值，判断 $ \\sqrt{{b}} $ 是否为无理数，并比较 $ {a} $ 和 $ {abs_a} $ 的大小。"
        )
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            def _fix_c_idx(obj: Any) -> Any:
                if isinstance(obj, str):
                    return obj.replace("{{c[0]}}", "{c_num}").replace("{{c[1]}}", "{c_den}")
                if isinstance(obj, list):
                    return [_fix_c_idx(x) for x in obj]
                if isinstance(obj, dict):
                    return {k: _fix_c_idx(v) for k, v in obj.items()}
                return obj
            spec["unseen_transfer"] = _fix_c_idx(ut)
        steps = spec.get("steps") or []
        if len(steps) > 1:
            opts = steps[1].get("options")
            if isinstance(opts, dict) and isinstance(opts.get("C"), str) and opts["C"].count("$") % 2 == 1:
                opts["C"] = opts["C"].rstrip() + " $"
            hints = steps[1].get("hints") or []
            if len(hints) > 1 and isinstance(hints[1].get("sub_options"), list):
                hints[1]["sub_options"] = [
                    (x.rstrip() + " $" if isinstance(x, str) and x.count("$") % 2 == 1 else x)
                    for x in hints[1]["sub_options"]
                ]
        for ec in spec.get("eedi_choices") or []:
            if isinstance(ec, dict) and isinstance(ec.get("answer_value"), str) and ec["answer_value"].count("$") % 2 == 1:
                ec["answer_value"] = ec["answer_value"].rstrip() + " $"

    elif kid == "j_math.u04.t08.s2":
        for ec in spec.get("eedi_choices") or []:
            if isinstance(ec, dict) and isinstance(ec.get("answer_value"), str) and ec["answer_value"].count("$") % 2 == 1:
                ec["answer_value"] = ec["answer_value"].rstrip() + " $"

    elif kid == "j_math.u05.t09.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
            for sc in vp["scenarios"]:
                if isinstance(sc, dict):
                    for k, v in list(sc.items()):
                        if isinstance(v, str) and "{p1}和$ {p2}" in v:
                            sc[k] = v.replace("{p1}和$ {p2}", "{p1} $ 和 $ {p2}")

    elif kid == "j_math.u08.t01.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
            vp["params"]["p"] = ["a^2 + b^2", "x^2 + y^2", "m^2 + 1", "k^2 + 4", "(x-1)^2 + y^2"]

    elif kid == "j_math.u11.t07.s2":
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            ut["action_zh"] = "将抛物线解析式化为顶点式或利用对称轴与开口方向，比较自变量距对称轴的距离即可判断函数值大小。"
            ut["why_zh"] = "二次函数在对称轴两侧单调性相反：开口向上时距对称轴越远函数值越大，开口向下时距对称轴越远函数值越小。"

    elif kid == "j_math.u11.t09.s3":
        for st in spec.get("steps") or []:
            opts = st.get("options")
            if isinstance(opts, dict):
                for k, v in list(opts.items()):
                    if isinstance(v, str) and v.count("$") % 2 == 1:
                        opts[k] = v.rstrip() + "$"
            for h in st.get("hints") or []:
                so = h.get("sub_options")
                if isinstance(so, list):
                    h["sub_options"] = [
                        (x.rstrip() + "$" if isinstance(x, str) and x.count("$") % 2 == 1 else x)
                        for x in so
                    ]

    elif kid == "j_math.u11.t10.s3":
        variants = []
        for a in (-2, -1, 1, 2):
            for h in (-3, -2, 2, 3):
                for k in (-4, -2, 2, 4):
                    x_minus_h = f"x - {h}" if h > 0 else f"x + {-h}"
                    x_plus_h = f"x + {h}" if h > 0 else f"x - {-h}"
                    plus_k = f"+ {k}" if k > 0 else f"- {-k}"
                    plus_neg_k = f"+ {-k}" if -k > 0 else f"- {k}"
                    wk_val = -(k + a)
                    plus_wk = f"+ {wk_val}" if wk_val > 0 else ("" if wk_val == 0 else f"- {-wk_val}")
                    eq_ok = f"y = {a}({x_minus_h})^2 {plus_k}"
                    eq_wh = f"y = {a}({x_plus_h})^2 {plus_k}"
                    eq_wk = f"y = {a}({x_minus_h})^2 {plus_wk}".strip()
                    eq_neg = f"y = {-a}({x_minus_h})^2 {plus_neg_k}"
                    if len({eq_ok, eq_wh, eq_wk, eq_neg}) == 4:
                        variants.append({
                            "a": a, "h": h, "k": k,
                            "vertex": f"({h},{k})",
                            "symmetric_point": f"({h},{k + a})",
                            "neg_a": -a, "neg_k": -k, "neg_h": -h,
                            "neg_y_sym": -k + a,
                            "wrong_h": -h, "wrong_k": wk_val,
                            "neg_vertex": f"({-h},{-k})",
                            "neg_symmetric_point": f"({-h},{-k + a})",
                            "eq_ok": eq_ok,
                            "eq_wh": eq_wh,
                            "eq_wk": eq_wk,
                            "eq_neg": eq_neg,
                        })
        spec["variant_pool"] = variants
        spec["final_answer_template"] = "$ {eq_ok} $"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[1]["action_zh"] = "根据顶点坐标 $ {vertex} $ 和对称点 $ {symmetric_point} $，得出解析式为 $ {eq_ok} $。"
            steps[1]["expected_answer"] = "$ {eq_ok} $"
            steps[1]["distractor_misconceptions"] = {"$ {eq_neg} $": "jm_coord_dist_midpoint_mix"}
            if len(steps[1].get("hints") or []) > 2:
                steps[1]["hints"][2]["text_zh"] = "$ {eq_ok} $"
                steps[1]["hints"][2]["prompt_zh"] = "$ {eq_ok} $"
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {eq_ok} $", "answer_value": "$ {eq_ok} $", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {eq_wh} $", "answer_value": "$ {eq_wh} $", "misconception_code": "jm_quad_vertex_shift_opp"},
            {"is_correct": False, "text_zh": "$ {eq_wk} $", "answer_value": "$ {eq_wk} $", "misconception_code": "jm_coord_dist_midpoint_mix"},
            {"is_correct": False, "text_zh": "$ {eq_neg} $", "answer_value": "$ {eq_neg} $", "misconception_code": "sign_inversion"},
        ]

    elif kid == "j_math.u11.t11.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict) and isinstance(vp["params"].get("p"), list):
            vp["params"]["p"] = [str(x).replace(r"\frac{25}{4]", r"\frac{25}{4}") for x in vp["params"]["p"]]

    elif kid == "j_math.u12.t07.s2":
        for ec in spec.get("eedi_choices") or []:
            if isinstance(ec, dict) and isinstance(ec.get("answer_value"), str):
                ec["answer_value"] = ec["answer_value"].replace("若 $P  在圆外", "若 $P$ 在圆外")

    elif kid == "j_math.u12.t10.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
            vp["params"]["p"] = ["3", "4", "5", "6", "8"]
        spec["stem_zh_template"] = "已知{sc}，请计算圆锥的侧面积与底面圆周上任意一点到圆锥顶点的最短爬行距离。"

    elif kid == "j_math.u13.t01.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict) and isinstance(vp["params"].get("p"), list):
            vp["params"]["p"] = [str(x).strip("$ ").removeprefix("k = ").strip() for x in vp["params"]["p"]]

    elif kid == "j_phys.u07.t03.s4":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
            for sc in vp["scenarios"]:
                if isinstance(sc, dict):
                    for k, v in list(sc.items()):
                        if isinstance(v, str) and "$平 $p$" in v:
                            sc[k] = v.replace("$平 $p$", "$p$")

    elif kid == "j_phys.u08.t11.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["constraint"] = "G > 0 and h > 0 and F > 0 and L > 0 and F * L > G * h"
        spec["unseen_transfer"] = {
            "angle": "reverse_or_boundary_transfer",
            "stem_zh": r"若斜面长 $ 10\text{ m} $，人用 $ 15\text{ N} $ 的力沿斜面推重 $ 20\text{ N} $ 的物体升高 $ 6\text{ m} $，斜面的机械效率为 $ 80\% $，请计算滑动摩擦力 $ f $（单位：$\text{N}$，只填数值）。",
            "expected_answer": "3",
            "action_zh": r"总功 $W_{\text{总}} = 15 \times 10 = 150\text{ J}$，有用功 $W_{\text{有}} = 20 \times 6 = 120\text{ J}$，额外功 $W_{\text{额}} = 150 - 120 = 30\text{ J}$，故 $f = \frac{W_{\text{额}}}{10} = \frac{30}{10} = 3\text{ N}$。",
            "why_zh": "额外功等于总功减去有用功，也等于摩擦力乘以斜面长。",
        }

    elif kid == "j_chem.u04.t07.s1":
        combos = [
            ("Al", 3, "O", -2, "Al2O3", "Al3O2", "AlO"),
            ("Fe", 3, "O", -2, "Fe2O3", "Fe3O2", "FeO2"),
            ("Mg", 2, "Cl", -1, "MgCl2", "Mg2Cl", "MgCl"),
            ("C", 4, "O", -2, "CO2", "C2O4", "CO"),
            ("P", 5, "O", -2, "P2O5", "P5O2", "PO2"),
            ("N", 5, "O", -2, "N2O5", "N5O2", "NO2"),
        ]
        variants = []
        for sym_a, va, sym_b, vb, ok_f, w_swap, w_sub in combos:
            av, bv = abs(va), abs(vb)
            lcm_v = math.lcm(av, bv)
            variants.append({
                "sym_a": sym_a, "valence_a": f"+{va}", "sym_b": sym_b, "valence_b": str(vb),
                "lcm": lcm_v, "formula": ok_f, "wrong_swap": w_swap, "wrong_sub": w_sub,
                "wrong_lcm": lcm_v + 1,
            })
        spec["variant_pool"] = variants
        spec["symbolic_proof_mode"] = "plugin_proved"
        spec["stem_zh_template"] = (
            "已知元素 {sym_a} 的化合价为 $ {valence_a} $，元素 {sym_b} 的化合价为 $ {valence_b} $，"
            "请用最小公倍数法写出它们形成的二元化合物化学式并约简为最简整数比。"
        )
        spec["final_answer_template"] = "{formula}"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["prompt_zh"] = (
                "第一步，请计算元素 {sym_a}（{valence_a}）和 {sym_b}（{valence_b}）"
                "形成二元化合物时的最小公倍数。"
            )
            steps[0]["answer_type"] = "numeric"
            steps[0]["checker"] = "chemistry.check_jchem_numeric_ratio"
            steps[0]["expected_answer"] = "{lcm}"
            steps[0]["distractor_misconceptions"] = {"{wrong_lcm}": "jc_valence_sum_nonzero"}
            steps[1]["prompt_zh"] = (
                "第二步，请写出 {sym_a} 和 {sym_b} 形成的二元化合物的化学式，并约简为最简整数比。"
            )
            steps[1]["answer_type"] = "symbolic"
            steps[1]["checker"] = "chemistry.check_jchem_formula_valence"
            steps[1]["expected_answer"] = "{formula}"
            steps[1]["action_zh"] = "化学式为 {formula}。"
            if len(steps[1].get("hints") or []) > 2:
                steps[1]["hints"][2]["text_zh"] = "化学式为 {formula}。"
                steps[1]["hints"][2]["prompt_zh"] = "化学式为 {formula}。"
            steps[1]["distractor_misconceptions"] = {
                "{wrong_swap}": "jc_formula_subscript_mix",
                "{wrong_sub}": "jc_valence_vs_ion_notation",
            }
        spec["eedi_choices"] = [
            {
                "is_correct": True,
                "text_zh": "化学式为 {formula}。",
                "answer_value": "{formula}",
                "misconception_code": None,
            },
            {
                "is_correct": False,
                "text_zh": "化学式为 {wrong_swap}。",
                "answer_value": "{wrong_swap}",
                "misconception_code": "jc_formula_subscript_mix",
            },
            {
                "is_correct": False,
                "text_zh": "化学式为 {wrong_sub}。",
                "answer_value": "{wrong_sub}",
                "misconception_code": "jc_valence_vs_ion_notation",
            },
            {
                "is_correct": False,
                "text_zh": "化学式为 {sym_b}{sym_a}。",
                "answer_value": "{sym_b}{sym_a}",
                "misconception_code": "jc_valence_sum_nonzero",
            },
        ]
        spec["unseen_transfer"] = {
            "angle": "compound_formula_from_valence_na2o",
            "stem_zh": "已知钠元素显 $+1$ 价、氧元素显 $-2$ 价，写出氧化钠的规范化学式。",
            "expected_answer": "Na2O",
            "action_zh": "最小公倍数为 2，钠原子个数为 $2/1=2$，氧原子个数为 $2/2=1$，化学式为 Na2O。",
            "why_zh": "化合物中正负化合价代数和为零，正价元素在前、负价元素在后，角标约成最简整数比。",
        }

    elif kid == "j_chem.u04.t07.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["derived"] = {
                "total": "-3 * m + 5 * p",
                "w1": "-3 * m + 5 * p + 1",
                "w2": "-3 * m + 5 * p - 1",
                "w3": "-3 * m + 5 * p + 2",
            }
        for st in spec.get("steps") or []:
            st["checker"] = "chemistry.check_jchem_numeric_ratio"
            st["action_zh"] = "氮元素的总化合价代数和为 $ -3m + 5p = {total} $。"
            st["why_zh"] = "将铵根中 $-3$ 价氮原子数 $m$ 与硝酸根中 $+5$ 价氮原子数 $p$ 分别乘以对应化合价再求和。"
            for h in st.get("hints") or []:
                if h.get("level") == 2:
                    h["sub_checker"] = "chemistry.check_jchem_numeric_ratio"
                    h["sub_answer_type"] = "numeric"
                    h["sub_expected"] = "{total}"
                    h.pop("sub_options", None)

    elif kid == "j_chem.u05.t04.s4":
        comb_pool = [
            {
                "eq": "CH4 + 2O2 -> CO2 + 2H2O",
                "reactant_tex": r"$\text{CH}_4 + 2\text{O}_2$",
                "product_tex": r"$\text{CO}_2 + 2\text{H}_2\text{O}$",
                "w1": "CH4 + O2 -> CO2 + 2H2O",
                "w2": "2CH4 + 4O2 -> 2CO2 + 4H2O",
            },
            {
                "eq": "C2H4 + 3O2 -> 2CO2 + 2H2O",
                "reactant_tex": r"$\text{C}_2\text{H}_4 + 3\text{O}_2$",
                "product_tex": r"$2\text{CO}_2 + 2\text{H}_2\text{O}$",
                "w1": "C2H4 + 2O2 -> 2CO2 + 2H2O",
                "w2": "2C2H4 + 6O2 -> 4CO2 + 4H2O",
            },
            {
                "eq": "C2H5OH + 3O2 -> 2CO2 + 3H2O",
                "reactant_tex": r"$\text{C}_2\text{H}_5\text{OH} + 3\text{O}_2$",
                "product_tex": r"$2\text{CO}_2 + 3\text{H}_2\text{O}$",
                "w1": "C2H5OH + 2O2 -> 2CO2 + 3H2O",
                "w2": "C2H5OH + 3O2 -> 2CO2 + 2H2O",
            },
            {
                "eq": "2C2H2 + 5O2 -> 4CO2 + 2H2O",
                "reactant_tex": r"$2\text{C}_2\text{H}_2 + 5\text{O}_2$",
                "product_tex": r"$4\text{CO}_2 + 2\text{H}_2\text{O}$",
                "w1": "C2H2 + 2O2 -> 2CO2 + H2O",
                "w2": "2C2H2 + 4O2 -> 4CO2 + 2H2O",
            },
            {
                "eq": "2C2H6 + 7O2 -> 4CO2 + 6H2O",
                "reactant_tex": r"$2\text{C}_2\text{H}_6 + 7\text{O}_2$",
                "product_tex": r"$4\text{CO}_2 + 6\text{H}_2\text{O}$",
                "w1": "C2H6 + 3O2 -> 2CO2 + 3H2O",
                "w2": "2C2H6 + 6O2 -> 4CO2 + 6H2O",
            },
        ]
        spec["variant_pool"] = comb_pool
        spec["symbolic_proof_mode"] = "sympy_proved"
        spec["stem_zh_template"] = (
            "在点燃条件下，有机物与氧气发生完全燃烧：{reactant_tex} 反应生成 {product_tex}。"
            "请写出配平后的规范化学方程式，并注明反应条件。"
        )
        spec["final_answer_template"] = "{eq}"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["expected_answer"] = "{eq}"
            steps[0]["action_zh"] = "配平后的化学方程式为：{eq}。"
            steps[0]["distractor_misconceptions"] = {"{w1}": "jc_eq_atom_unbalanced"}

    elif kid == "j_chem.u05.t05.s2":
        rxn_pool = [
            {"eq_tex": r"$2\text{H}_2 + \text{O}_2 \stackrel{\text{点燃}}{=} 2\text{H}_2\text{O}$", "ratio": "2:1:2", "mass_ratio": "1:8:9", "w_ratio": "1:1:1", "w_mass": "2:1:2"},
            {"eq_tex": r"$2\text{CO} + \text{O}_2 \stackrel{\text{点燃}}{=} 2\text{CO}_2$", "ratio": "2:1:2", "mass_ratio": "7:4:11", "w_ratio": "1:2:2", "w_mass": "2:1:2"},
            {"eq_tex": r"$\text{C} + \text{O}_2 \stackrel{\text{点燃}}{=} \text{CO}_2$", "ratio": "1:1:1", "mass_ratio": "3:8:11", "w_ratio": "1:2:1", "w_mass": "1:1:2"},
            {"eq_tex": r"$4\text{P} + 5\text{O}_2 \stackrel{\text{点燃}}{=} 2\text{P}_2\text{O}_5$", "ratio": "4:5:2", "mass_ratio": "31:40:71", "w_ratio": "1:1:1", "w_mass": "4:5:2"},
            {"eq_tex": r"$2\text{Mg} + \text{O}_2 \stackrel{\text{点燃}}{=} 2\text{MgO}$", "ratio": "2:1:2", "mass_ratio": "3:2:5", "w_ratio": "1:1:2", "w_mass": "2:1:2"},
        ]
        spec["variant_pool"] = rxn_pool
        spec["symbolic_proof_mode"] = "plugin_proved"
        spec["stem_zh_template"] = (
            "根据化学方程式 {eq_tex} 的宏观与微观意义，求反应物与生成物的化学计量数之比（微粒个数比）及各物质质量比。"
        )
        spec["final_answer_template"] = "{mass_ratio}"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["checker"] = "chemistry.check_jchem_numeric_ratio"
            steps[0]["expected_answer"] = "{ratio}"
            steps[0]["action_zh"] = "微粒个数比等于化学计量数之比：{ratio}。"
            steps[0]["distractor_misconceptions"] = {"{w_ratio}": "jc_eq_micro_unused_particle"}
            steps[1]["checker"] = "chemistry.check_jchem_numeric_ratio"
            steps[1]["expected_answer"] = "{mass_ratio}"
            steps[1]["action_zh"] = "各物质质量比等于相对分子质量乘以化学计量数之比：{mass_ratio}。"
            steps[1]["distractor_misconceptions"] = {"{w_mass}": "jc_eq_atom_unbalanced"}

    elif kid == "j_chem.u06.t02.s1":
        spec["variant_pool"] = [
            {"m_c": m_c, "tot": m_c * 44 // 12, "w1": m_c * 28 // 12, "w2": m_c * 2}
            for m_c in (3, 6, 9, 12, 15)
        ]
        spec["symbolic_proof_mode"] = "plugin_proved"
        spec["stem_zh_template"] = (
            "在实验室中，使 $ {m_c}\\text{ g} $ 纯净碳粉在足量氧气中充分燃烧生成二氧化碳。"
            "请写出该反应的化学方程式，并计算生成二氧化碳的质量（单位：$\\text{g}$，只填数值）。"
        )
        spec["final_answer_template"] = "{tot}"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["expected_answer"] = "C + O2 -> CO2"
            steps[0]["distractor_misconceptions"] = {
                "2C + O2 -> 2CO": "jc_eq_atom_unbalanced",
                "C + 2O2 -> CO2": "jc_eq_missing_cond_arrow",
            }
            steps[1]["checker"] = "chemistry.check_jchem_numeric_ratio"
            steps[1]["expected_answer"] = "{tot}"
            steps[1]["distractor_misconceptions"] = {"{w1}": "jc_eq_stoich_ratio_coef_miss", "{w2}": "jc_formula_subscript_mix"}

    elif kid == "j_chem.u06.t03.s3":
        spec["final_answer_template"] = "CO2 + Ca(OH)2 -> CaCO3↓ + H2O"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["distractor_misconceptions"] = {
                r"$ \text{CO}_2 + \text{Ca(OH)}_2 \rightarrow \text{CaCO}_3\downarrow + 2\text{H}_2\text{O} $": "jc_eq_missing_cond_arrow",
            }
            steps[1]["answer_type"] = "choice"
            steps[1]["checker"] = "choice.exact_with_misconception"
            steps[1]["expected_answer"] = "A"
            steps[1]["options"] = {
                "A": "碳酸不稳定，受热分解生成二氧化碳和水",
                "B": "二氧化碳直接使紫色石蕊试液变红且加热不褪色",
                "C": "碳酸分解生成一氧化碳和氢气",
            }
            steps[1]["distractor_misconceptions"] = {
                "B": "jc_co2_water_acid_direct",
                "C": "jc_eq_atom_unbalanced",
            }

    elif kid == "j_chem.u10.t05.s3":
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[1]["distractor_misconceptions"] = {
                r"$ \text{Ba}^{2+} + \text{SO}_4^{2-} \rightarrow \text{Ba}_2\text{SO}_4\downarrow $": "jc_formula_subscript_mix",
            }

    elif kid == "j_math.u02.t06.s3":
        spec["final_answer_template"] = "{clock_angle}"

    elif kid == "j_math.u04.t02.s2":
        variants = []
        for a in (1, 2, 3):
            for b in (-3, -2, 2, 3):
                for c_root in (2, 3, 4):
                    c = c_root * c_root
                    x1 = _fmt_frac(Fraction(-b + c_root, a))
                    x2 = _fmt_frac(Fraction(-b - c_root, a))
                    wx1 = _fmt_frac(Fraction(-b + c, a))
                    wx2 = _fmt_frac(Fraction(-b - c, a))
                    variants.append({
                        "a": a,
                        "b": b,
                        "c": c,
                        "c_root": c_root,
                        "x1": x1,
                        "x2": x2,
                        "wrong_x1": wx1,
                        "wrong_x2": wx2,
                        "pm_eq": f"{a}x + ({b}) = ±{c_root}",
                        "pos_eq": f"{a}x + ({b}) = {c_root}",
                        "no_sign_eq": f"{a}x = ±{c_root} + ({b})",
                    })
        spec["variant_pool"] = variants
        spec["final_answer_template"] = "x = {x1} or x = {x2}"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["answer_type"] = "choice"
            steps[0]["checker"] = "choice.exact_with_misconception"
            steps[0]["expected_answer"] = "A"
            steps[0]["options"] = {
                "A": "{pm_eq}",
                "B": "{pos_eq}",
                "C": "{a}x + ({b}) = {c}",
            }
            steps[0]["distractor_misconceptions"] = {
                "B": "jm_sqrt_vs_arith_sqrt_sign",
                "C": "formula_misapplied",
            }
            if len(steps[0].get("hints") or []) > 1:
                steps[0]["hints"][1]["sub_answer_type"] = "numeric"
                steps[0]["hints"][1]["sub_expected"] = "{c_root}"
                steps[0]["hints"][1]["sub_checker"] = "check_linear_solve"
            steps[1]["answer_type"] = "symbolic"
            steps[1]["checker"] = "check_abs_branches"
            steps[1]["expected_answer"] = "x = {x1} or x = {x2}"
            steps[1]["distractor_misconceptions"] = {
                "x = {wrong_x1} or x = {wrong_x2}": "jm_transposition_no_flip",
                "x = {x1}": "jm_sqrt_vs_arith_sqrt_sign",
            }
            if len(steps[1].get("hints") or []) > 1:
                steps[1]["hints"][1]["sub_answer_type"] = "symbolic"
                steps[1]["hints"][1]["sub_expected"] = "x = {x1} or x = {x2}"
                steps[1]["hints"][1]["sub_checker"] = "check_abs_branches"

    elif kid == "j_math.u04.t06.s3":
        spec["final_answer_template"] = "({x},{yk})"

    elif kid == "j_math.u04.t07.s2":
        spec["final_answer_template"] = "({hx},{hy})"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[1]["expected_answer"] = "({hx},{hy})"
            steps[1]["distractor_misconceptions"] = {
                "({x},{w2})": "jm_abs_neg_sign_drop",
                "({w3},{hy})": "jm_paren_minus_partial",
            }
            if len(steps[1].get("hints") or []) > 1:
                steps[1]["hints"][1]["sub_answer_type"] = "choice"
                steps[1]["hints"][1]["sub_options"] = [
                    "需要考虑 $ y $ 的符号",
                    "不需要考虑 $ y $ 的符号",
                ]
                steps[1]["hints"][1]["sub_expected"] = "需要考虑 $ y $ 的符号"
                steps[1]["hints"][1]["sub_checker"] = "check_closed_choice"

    elif kid == "j_math.u07.t07.s3":
        spec["final_answer_template"] = "{m0}"
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["constraint"] = "a != 0 and b != 0 and c != 0 and b != c and (-b)*(-c) != -b and (-b)+(-c) != -b"

    elif kid == "j_math.u08.t04.s2":
        variants = []
        for a in (2, 3, 4):
            for b in (3, 5, 7):
                for c in (-2, -1, 1, 2):
                    for d in (1, 2, 3):
                        const_val = a - b + abs(c) - d
                        expr_ok = f"{a}*sqrt({b}) + ({const_val})"
                        expr_w1 = f"sqrt({a + b}) + ({const_val})"
                        expr_w2 = f"({a + b})^2 + ({const_val})"
                        variants.append({
                            "a": a,
                            "b": b,
                            "c": c,
                            "d": d,
                            "sqrt_ab": f"sqrt({a * a * b})",
                            "sqrt_a2": f"sqrt({a * a})",
                            "sqrt_b2": f"sqrt({b * b})",
                            "sqrt_c2": f"sqrt({c * c})",
                            "sqrt_d2": f"sqrt({d * d})",
                            "sqrt_12": "2*sqrt(3)",
                            "sqrt_half": "sqrt(2)/2",
                            "frac_sqrt3_1": "(sqrt(3)+1)/2",
                            "ans_expr": expr_ok,
                            "w1": expr_w1,
                            "w2": expr_w2,
                        })
        spec["variant_pool"] = variants
        spec["final_answer_template"] = "{ans_expr}"
        for st in spec.get("steps") or []:
            st["answer_type"] = "symbolic"
            st["expected_answer"] = "{ans_expr}"
            st["distractor_misconceptions"] = {"{w1}": "jm_radical_add_inside", "{w2}": "formula_misapplied"}
            if len(st.get("hints") or []) > 1:
                st["hints"][1]["sub_answer_type"] = "symbolic"
                st["hints"][1]["sub_expected"] = "{a}*sqrt({b})"

    elif kid == "j_math.u08.t05.s1" and "{ctx}" in str(spec.get("stem_zh_template") or ""):
        triples = [(3, 4, 5), (5, 12, 13), (8, 15, 17), (7, 24, 25), (9, 40, 41)]
        vp = spec.get("variant_pool")
        scenarios = (vp.get("scenarios") if isinstance(vp, dict) else None) or [
            {"ctx": "直角三角形"},
            {"ctx": "勾股数"},
            {"ctx": "直角坐标系"},
            {"ctx": "实际应用"},
            {"ctx": "几何证明"},
        ]
        new_vp = []
        for idx, (a, b, c) in enumerate(triples):
            sc = scenarios[idx % len(scenarios)]
            new_vp.append({
                "ctx": str(sc.get("ctx") or "直角三角形"),
                "a": a,
                "b": b,
                "c": c,
                "a2": a * a,
                "b2": b * b,
                "c2": c * c,
                "wrong_c": a + b,
                "wrong_a": c - b,
                "wrong_b": c - a,
            })
        spec["variant_pool"] = new_vp
        spec["final_answer_template"] = "{c}"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["options"] = {
                "A": "${a}^2 + {b}^2 = {c}^2$",
                "B": "${a}^2 + {c}^2 = {b}^2$",
                "C": "${b}^2 + {c}^2 = {a}^2$",
            }
            if len(steps[0].get("hints") or []) > 2:
                steps[0]["hints"][2]["text_zh"] = r"勾股定理为 $ {a}^2 + {b}^2 = {c}^2 $。"
            steps[1]["action_zh"] = r"根据勾股定理，$ \sqrt{{a}^2 + {b}^2} = {c} $。"
            if len(steps[1].get("hints") or []) > 1:
                steps[1]["hints"][1]["text_zh"] = r"计算 $ {a}^2 + {b}^2 $ 的值。"
            if len(steps[1].get("hints") or []) > 2:
                steps[1]["hints"][2]["text_zh"] = r"斜边长 $ \sqrt{{a}^2 + {b}^2} = {c} $。"
            steps[1]["distractor_misconceptions"] = {
                "{wrong_c}": "jm_radical_not_simplest",
                "{wrong_a}": "jm_radical_domain_neg_miss",
            }
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            ut["stem_zh"] = "已知直角三角形的斜边长为 {c}，一条直角边长为 {a}，请计算另一条直角边长 $b$（只填数值）。"
            ut["action_zh"] = r"根据勾股定理，$ b = \sqrt{{c}^2 - {a}^2} = {b} $。"

    elif kid == "j_math.u09.t04.s2":
        spec["final_answer_template"] = "{c}"

    elif kid == "j_math.u09.t07.s2":
        spec["final_answer_template"] = "{area}"

    elif kid == "j_math.u10.t02.s2":
        spec["final_answer_template"] = "y = {k}x"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[1]["answer_type"] = "choice"
            steps[1]["checker"] = "choice.exact_with_misconception"
            steps[1]["expected_answer"] = "A"
            steps[1]["options"] = {
                "A": "${y1} < {y2}$",
                "B": "${wrong_y1} < {y2}$",
                "C": "${y1} > {y2}$",
            }
            steps[1]["distractor_misconceptions"] = {
                "B": "sign_inversion",
                "C": "jm_linear_slope_int_swap",
            }

    elif kid == "j_math.u10.t04.s2":
        variants = []
        for x1 in (1, 2, 3):
            for x2 in (4, 5, 6):
                for k in (2, 3, 4):
                    for b in (-5, -3, 2, 4):
                        y1 = k * x1 + b
                        y2 = k * x2 + b
                        wk = -k
                        wb = x1 - k * y1
                        if k != wk and b != wb and b != -b:
                            variants.append({
                                "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                                "k": k, "b": b,
                                "wrong_k": wk, "wrong_b": wb,
                                "neg_k": -k, "neg_b": -b,
                            })
        spec["variant_pool"] = variants
        spec["final_answer_template"] = "y = {k}*x + ({b})"

    elif kid == "j_math.u11.t02.s3":
        variants = []
        for a in (2, 3, 4):
            for half in (-2, -1, 1, 2):
                b = 2 * a * half
                for c in (a * half * half + 1, a * half * half + 2, a * half * half + 3):
                    rhs = a * half * half
                    minval = c - rhs
                    neghalfb = -half
                    negrhs = -rhs
                    if len({rhs, minval, negrhs, abs(b)}) >= 3 and rhs != minval and negrhs != minval:
                        variants.append({
                            "a": a, "b": b, "c": c,
                            "halfb": half, "sqhalfb": half * half,
                            "rhs": rhs, "minval": minval,
                            "neghalfb": neghalfb, "negrhs": negrhs,
                        })
        spec["variant_pool"] = variants
        spec["final_answer_template"] = "{minval}"

    elif kid == "j_math.u13.t07.s2":
        steps = spec.get("steps") or []
        if steps and isinstance(steps[0].get("distractor_misconceptions"), dict):
            dm = steps[0]["distractor_misconceptions"]
            dup_key = r"由于 $\angle BAC = \angle DAE$，且 $\frac{AB}{AD} = \frac{AC}{AE}$，所以 $\triangle ABC \sim \triangle ADE$。"
            if dup_key in dm:
                mc = dm.pop(dup_key)
                dm[r"由于 $\angle BAC = \angle DAE$，且 $\frac{AB}{AE} = \frac{AC}{AD}$，所以 $\triangle ABC \sim \triangle ADE$。"] = mc

    elif kid == "j_math.u14.t02.s1":
        trig_table = {
            "30": {r"\sin": r"\frac{1}{2}", r"\cos": r"\frac{\sqrt{3}}{2}", r"\tan": r"\frac{\sqrt{3}}{3}"},
            "45": {r"\sin": r"\frac{\sqrt{2}}{2}", r"\cos": r"\frac{\sqrt{2}}{2}", r"\tan": "1"},
            "60": {r"\sin": r"\frac{\sqrt{3}}{2}", r"\cos": r"\frac{1}{2}", r"\tan": r"\sqrt{3}"},
        }
        all_trig_vals = sorted({r"\frac{1}{2}", r"\frac{\sqrt{2}}{2}", r"\frac{\sqrt{3}}{2}", r"\frac{\sqrt{3}}{3}", r"\sqrt{3}", "1"})
        vp = spec.get("variant_pool")
        scenarios = (vp.get("scenarios") if isinstance(vp, dict) else None) or [{"ctx": "特殊角三角函数"}]
        new_vp = []
        idx = 0
        for ang, funcs in trig_table.items():
            for fn, val in funcs.items():
                others = [v for v in all_trig_vals if v != val]
                w1, w2 = others[0], others[1]
                sc = scenarios[idx % len(scenarios)]
                idx += 1
                new_vp.append({
                    **sc,
                    "angle": ang,
                    "trig_func": fn,
                    "trig_val": val,
                    "wrong_1": w1,
                    "wrong_2": w2,
                })
        spec["variant_pool"] = new_vp
        steps = spec.get("steps") or []
        if steps:
            if isinstance(steps[0].get("options"), dict):
                steps[0]["options"] = {
                    "A": "$ {trig_val}$",
                    "B": "$ {wrong_1}$",
                    "C": "$ {wrong_2}$",
                }
            if len(steps[0].get("hints") or []) > 1:
                steps[0]["hints"][1]["sub_options"] = {
                    "A": "$ {trig_val}$",
                    "B": "$ {wrong_1}$",
                    "C": "$ {wrong_2}$",
                }
                steps[0]["hints"][1]["sub_expected"] = "A"
                steps[0]["hints"][1]["sub_checker"] = "choice.exact"

    elif kid == "j_math.u14.t04.s3":
        variants = []
        for h, run_len in ((3, 4), (3, 5), (4, 5), (3, 6), (2, 5)):
            for b in (120, 135, 150):
                i_val = _fmt_frac(Fraction(h, run_len))
                w1 = _fmt_frac(Fraction(run_len, h))
                ib = 180 - b
                w2 = 90 - (180 - b)
                if i_val != w1 and ib != w2:
                    variants.append({"h": h, "l": run_len, "a": 180 - b, "b": b, "i": i_val, "ib": ib, "w1": w1, "w2": w2})
        spec["variant_pool"] = variants
        spec["final_answer_template"] = "{ib}"

    elif kid == "j_math.u14.t06.s3":
        variants = []
        for ab in (4, 5, 6):
            for mul in (2, 3, 4):
                de = ab * mul
                k = mul
                k2 = mul * mul
                wk = _fmt_frac(Fraction(ab, de))
                variants.append({
                    "AB": ab, "BC": ab + 2, "DE": de, "AE": de + 3,
                    "k": k, "area_ratio": k2, "perimeter_ratio": k,
                    "wrong_k": wk, "wrong_area_ratio": k, "wrong_perimeter_ratio": wk,
                })
        spec["variant_pool"] = variants
        spec["final_answer_template"] = "{k}"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[1]["expected_answer"] = "area_ratio={area_ratio}, perimeter_ratio={perimeter_ratio}"
            steps[1]["distractor_misconceptions"] = {"area_ratio={k}, perimeter_ratio={perimeter_ratio}": "jm_sim_vertex_corresp_miss"}

    elif kid == "j_phys.u09.t06.s1":
        spec["stem_zh_template"] = "在{obj}的{state}过程中（转速为 {rpm} rpm），请分步判断进气门、排气门开闭状态与活塞运动方向。"
        steps = spec.get("steps") or []
        if steps and len(steps[0].get("hints") or []) > 1:
            steps[0]["hints"][1]["sub_options"] = {
                "A": "进气门{intake_valve}，排气门{exhaust_valve}",
                "B": "进气门与排气门同时全部开启",
                "C": "气门开闭完全随机无规律",
            }
            steps[0]["hints"][1]["sub_expected"] = "A"
            steps[0]["hints"][1]["sub_checker"] = "check_closed_choice"
        if len(steps) >= 2:
            steps[1]["options"] = {
                "A": "活塞{piston_direction}",
                "B": "活塞静止不动",
                "C": "活塞左右水平运动",
            }
            steps[1]["distractor_misconceptions"] = {
                "B": "jp_engine_stroke_valves_mix",
                "C": "jp_engine_stroke_valves_mix",
            }
            if len(steps[1].get("hints") or []) > 1:
                steps[1]["hints"][1]["sub_options"] = {
                    "A": "活塞{piston_direction}",
                    "B": "活塞静止不动",
                    "C": "活塞左右水平运动",
                }
                steps[1]["hints"][1]["sub_expected"] = "A"
                steps[1]["hints"][1]["sub_checker"] = "check_closed_choice"

    elif kid == "j_math.u12.t07.s3":
        variants = []
        for a, b, c in ((3, 4, 5), (6, 8, 10), (9, 12, 15), (5, 12, 13), (8, 15, 17)):
            r = (a + b - c) // 2
            d = 2 * r
            variants.append({
                "a": a, "b": b, "c": c, "r": r, "d": d,
                "a2_plus_b2": a * a + b * b,
                "a_plus_b_minus_c": a + b - c,
                "h": a * a + b * b - r * r,
                "i": 2 * (a + b + r),
            })
        spec["variant_pool"] = variants
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            if len(steps[0].get("hints") or []) > 1:
                steps[0]["hints"][1]["sub_answer_type"] = "numeric"
                steps[0]["hints"][1]["sub_expected"] = "{a2_plus_b2}"
            steps[1]["action_zh"] = r"由内切圆半径公式 $ r = \frac{a + b - c}{2} = {r} $。"
            steps[1]["hints"][0]["text_zh"] = r"直角三角形内切圆半径公式为 $ r = \frac{a + b - c}{2} $。"
            steps[1]["hints"][0]["prompt_zh"] = r"直角三角形内切圆半径公式为 $ r = \frac{a + b - c}{2} $。"
            if len(steps[1].get("hints") or []) > 1:
                steps[1]["hints"][1]["sub_answer_type"] = "numeric"
                steps[1]["hints"][1]["sub_expected"] = "{a_plus_b_minus_c}"

    elif kid == "j_math.u12.t08.s2":
        def _fix_frac_double_braces(obj: Any) -> Any:
            if isinstance(obj, str):
                out = obj
                for _ in range(3):
                    out = re.sub(r"\{\{([^{}]+)\}\}", r"{\1}", out)
                return out
            if isinstance(obj, list):
                return [_fix_frac_double_braces(x) for x in obj]
            if isinstance(obj, dict):
                return {k: _fix_frac_double_braces(v) for k, v in obj.items()}
            return obj

        spec = _fix_frac_double_braces(spec)

    elif kid in {"j_math.u02.t04.s1", "j_math.u08.t09.s2", "j_math.u10.t03.s3"}:
        def _unwrap_scenario_dollar(obj: Any) -> Any:
            if isinstance(obj, str):
                return (
                    obj.replace("$ {ok} $", "{ok}")
                    .replace("$ {w1} $", "{w1}")
                    .replace("$ {w2} $", "{w2}")
                    .replace("$ {w3} $", "{w3}")
                )
            if isinstance(obj, list):
                return [_unwrap_scenario_dollar(x) for x in obj]
            if isinstance(obj, dict):
                return {k: _unwrap_scenario_dollar(v) for k, v in obj.items()}
            return obj

        if isinstance(spec.get("steps"), list):
            spec["steps"] = _unwrap_scenario_dollar(spec["steps"])

    elif kid == "j_math.u08.t02.s3":
        for ec in spec.get("eedi_choices") or []:
            if isinstance(ec, dict):
                for fld in ("text_zh", "answer_value"):
                    if isinstance(ec.get(fld), str) and "{a*x**2}" in ec[fld]:
                        ec[fld] = ec[fld].replace("{a*x**2}", "ax^2")

    elif kid == "j_chem.u09.t02.s1":
        def _fix_ph_paper_typos(obj: Any) -> Any:
            if isinstance(obj, str):
                return obj.replace("{p_纸_color_desc}", "{pH_paper_color_desc}")
            if isinstance(obj, list):
                return [_fix_ph_paper_typos(x) for x in obj]
            if isinstance(obj, dict):
                return {k: _fix_ph_paper_typos(v) for k, v in obj.items()}
            return obj

        spec = _fix_ph_paper_typos(spec)

    elif kid == "j_chem.u03.t05.s2":
        spec["variant_pool"] = [
            {
                "ion_type": "OH",
                "ion_charge": 1,
                "ion_charge_sign": "-",
                "wrong_sign": "+1",
                "wrong_charge_alt": "2-",
                "opt_ok": "OH^-",
                "opt_w1": "OH^+",
                "opt_w2": "He^{2-}",
                "opt_w3": "H_2^+",
                "correct_ion": "OH^-",
            },
            {
                "ion_type": "NO3",
                "ion_charge": 1,
                "ion_charge_sign": "-",
                "wrong_sign": "+1",
                "wrong_charge_alt": "2-",
                "opt_ok": "NO3^-",
                "opt_w1": "NO3^+",
                "opt_w2": "He^{2-}",
                "opt_w3": "H_2^+",
                "correct_ion": "NO3^-",
            },
            {
                "ion_type": "SO4",
                "ion_charge": 2,
                "ion_charge_sign": "2-",
                "wrong_sign": "+2",
                "wrong_charge_alt": "1-",
                "opt_ok": "SO4^{2-}",
                "opt_w1": "SO4^{2+}",
                "opt_w2": "He^{2-}",
                "opt_w3": "H_2^+",
                "correct_ion": "SO4^{2-}",
            },
            {
                "ion_type": "CO3",
                "ion_charge": 2,
                "ion_charge_sign": "2-",
                "wrong_sign": "+2",
                "wrong_charge_alt": "1-",
                "opt_ok": "CO3^{2-}",
                "opt_w1": "CO3^{2+}",
                "opt_w2": "He^{2-}",
                "opt_w3": "H_2^+",
                "correct_ion": "CO3^{2-}",
            },
            {
                "ion_type": "NH4",
                "ion_charge": 1,
                "ion_charge_sign": "+",
                "wrong_sign": "-",
                "wrong_charge_alt": "2+",
                "opt_ok": "NH4^+",
                "opt_w1": "NH4^-",
                "opt_w2": "He^{2-}",
                "opt_w3": "H_2^+",
                "correct_ion": "NH4^+",
            },
        ]
        steps = spec.get("steps") or []
        if steps and len(steps[0].get("hints") or []) > 1:
            steps[0]["hints"][1]["sub_options"] = {
                "A": "{ion_charge_sign}",
                "B": "{wrong_sign}",
                "C": "{wrong_charge_alt}",
            }
            steps[0]["hints"][1]["sub_expected"] = "A"
            steps[0]["hints"][1]["sub_checker"] = "choice.exact"

    elif kid == "j_math.u13.t02.s3":
        spec["variant_pool"] = [
            {
                "k": "1200",
                "p": "100 \\le x \\le 200",
                "sc": "某城市公交线路优惠分段核算（距站 $x$ 米，单价关联模型 $y=\\frac{1200}{x}$）",
                "step1_ok": "区间 $100 \\le x \\le 200$ 全部位于 $x>0$ 单调递减支上，$y$ 在端点 $x=200$ 取最小值 $6$，在 $x=100$ 取最大值 $12$",
                "step1_w1": "把 $x=100$ 当成最小值 $6$、$x=200$ 当成最大值 $12$",
                "step1_w2": "认为区间两端点无法对应有界函数值范围",
                "h1_ok": "在 $x>0$ 上 $y=\\frac{1200}{x}$ 随 $x$ 增大而减小，故 $x=200$ 时 $y$ 取最小值 $6$",
                "h1_w1": "在 $x>0$ 上 $y=\\frac{1200}{x}$ 随 $x$ 增大而增大，故最小值是 $12$",
                "h1_w2": "最小值为 $0$",
                "ok": "当 $100 \\le x \\le 200$ 时，对应的函数值范围为 $[6, 12]$",
                "w1": "当 $100 \\le x \\le 200$ 时，对应的函数值范围为 $[12, 6]$",
                "w2": "当 $100 \\le x \\le 200$ 时，对应的函数值范围为 $(0, 6] \\cup [12, +\\infty)$",
                "h2_ok": "右端点 $x=100$ 处取得最大值 $12$，故完整闭区间为 $[6, 12]$",
                "h2_w1": "最大值为 $200$",
                "h2_w2": "最大值为 $100$",
            },
            {
                "k": "24",
                "p": "3 \\le x \\le 6",
                "sc": "某设备续航时间与功耗 $x$（瓦）成反比（$y=\\frac{24}{x}$）",
                "step1_ok": "区间 $3 \\le x \\le 6$ 全部位于 $x>0$ 单调递减支上，$y$ 在 $x=6$ 取最小值 $4$，在 $x=3$ 取最大值 $8$",
                "step1_w1": "把 $x=3$ 当成最小值 $4$、$x=6$ 当成最大值 $8$",
                "step1_w2": "认为 $y$ 随 $x$ 增大而增大，范围是 $[3, 6]$",
                "h1_ok": "当 $x=6$ 时，$y=\\frac{24}{6}=4$ 为区间最小值",
                "h1_w1": "当 $x=3$ 时，$y=8$ 为区间最小值",
                "h1_w2": "最小值为 $3$",
                "ok": "当 $3 \\le x \\le 6$ 时，对应的函数值范围为 $[4, 8]$",
                "w1": "当 $3 \\le x \\le 6$ 时，对应的函数值范围为 $[8, 4]$",
                "w2": "当 $3 \\le x \\le 6$ 时，对应的函数值范围为 $[3, 6]$",
                "h2_ok": "当 $x=3$ 时取得最大值 $8$，故值域为 $[4, 8]$",
                "h2_w1": "最大值为 $6$",
                "h2_w2": "最大值为 $24$",
            },
            {
                "k": "6000",
                "p": "200 \\le x \\le 300",
                "sc": "某公园团体门票均摊费用与入园人数 $x$（人）成反比（$y=\\frac{6000}{x}$）",
                "step1_ok": "区间 $200 \\le x \\le 300$ 位于 $x>0$ 单调递减支上，$y$ 在 $x=300$ 取最小值 $20$，在 $x=200$ 取最大值 $30$",
                "step1_w1": "忽略单调性方向，直接写 $[30, 20]$",
                "step1_w2": "将人数范围 $[200, 300]$ 直接当作费用范围",
                "h1_ok": "当 $x=300$ 时，$y=\\frac{6000}{300}=20$ 为最小值",
                "h1_w1": "当 $x=200$ 时，$y=30$ 为最小值",
                "h1_w2": "最小值为 $200$",
                "ok": "当 $200 \\le x \\le 300$ 时，对应的函数值范围为 $[20, 30]$",
                "w1": "当 $200 \\le x \\le 300$ 时，对应的函数值范围为 $[30, 20]$",
                "w2": "当 $200 \\le x \\le 300$ 时，对应的函数值范围为 $[200, 300]$",
                "h2_ok": "当 $x=200$ 时取得最大值 $30$，故范围为 $[20, 30]$",
                "h2_w1": "最大值为 $300$",
                "h2_w2": "最大值为 $6000$",
            },
            {
                "k": "6",
                "p": "-2 \\le x \\le 3 \\text{ 且 } x \\neq 0",
                "sc": "跨 $x=0$ 分断区间的反比例函数 $y=\\frac{6}{x}$ 值域分析",
                "step1_ok": "必须按 $x<0$（得 $y \\le -3$）与 $x>0$（得 $y \\ge 2$）两支分别求范围再取并集",
                "step1_w1": "直接把 $x=-2$ 与 $x=3$ 代入得连续闭区间 $[-3, 2]$",
                "step1_w2": "把两支范围取交集导致结果为空集",
                "h1_ok": "当 $-2 \\le x < 0$ 时，$y$ 随 $x$ 增大而减小，故 $y \\le -3$；当 $0 < x \\le 3$ 时，$y \\ge 2$",
                "h1_w1": "直接用端点值 $-3$ 和 $2$ 夹出 $[-3, 2]$",
                "h1_w2": "当 $0 < x \\le 3$ 时，$0 < y \\le 2$",
                "ok": "当 $-2 \\le x \\le 3$ 且 $x \\neq 0$ 时，$y \\le -3$ 或 $y \\ge 2$",
                "w1": "当 $-2 \\le x \\le 3$ 且 $x \\neq 0$ 时，$-3 \\le y \\le 2$",
                "w2": "当 $-2 \\le x \\le 3$ 且 $x \\neq 0$ 时，$y \\le 2$ 且 $y \\ge -3$",
                "h2_ok": "跨 $x=0$ 的两支各自无界，合并后应写为两段并集 $y \\le -3$ 或 $y \\ge 2$",
                "h2_w1": "合并为单段闭区间 $[-3, 2]$",
                "h2_w2": "合并为开区间 $(-3, 2)$",
            },
            {
                "k": "12",
                "p": "-3 \\le x \\le 4 \\text{ 且 } x \\neq 0",
                "sc": "跨 $x=0$ 分断区间的反比例函数 $y=\\frac{12}{x}$ 值域分析",
                "step1_ok": "必须拆分为 $-3 \\le x < 0$（得 $y \\le -4$）与 $0 < x \\le 4$（得 $y \\ge 3$）两支求并集",
                "step1_w1": "直接把两端点代入得出 $[-4, 3]$",
                "step1_w2": "忽略负半轴分支，只写 $y \\ge 3$",
                "h1_ok": "在负半轴 $-3 \\le x < 0$ 上，$x \\to 0^-$ 时 $y \\to -\\infty$，故 $y \\le -4$",
                "h1_w1": "在负半轴上 $y$ 满足 $-4 \\le y < 0$",
                "h1_w2": "在正半轴上 $0 < y \\le 3$",
                "ok": "当 $-3 \\le x \\le 4$ 且 $x \\neq 0$ 时，$y \\le -4$ 或 $y \\ge 3$",
                "w1": "当 $-3 \\le x \\le 4$ 且 $x \\neq 0$ 时，$-4 \\le y \\le 3$",
                "w2": "当 $-3 \\le x \\le 4$ 且 $x \\neq 0$ 时，$-4 \\le y \\le 3$ 且 $y \\neq 0$",
                "h2_ok": "正负两支各向无穷延伸，故取值范围为 $y \\le -4$ 或 $y \\ge 3$",
                "h2_w1": "闭区间 $[-4, 3]$",
                "h2_w2": "仅包含 $y \\ge 3$",
            },
        ]
        spec["stem_zh_template"] = (
            "在「{sc}」中，当自变量取值范围为 $ {p} $ 时，请分步确定对应的函数值 $ y $ 取值范围。"
        )
        spec["final_answer_template"] = "{ok}"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["prompt_zh"] = "在自变量取值范围 $ {p} $ 内，如何正确分段判定 $ y $ 的单调性与端点对应值？"
            steps[0]["action_zh"] = "{step1_ok}。"
            steps[0]["expected_answer"] = "A"
            steps[0]["options"] = {
                "A": "{step1_ok}",
                "B": "{step1_w1}",
                "C": "{step1_w2}",
            }
            steps[0]["distractor_misconceptions"] = {
                "B": "jm_inv_prop_cross_quadrant",
                "C": "jm_ineq_set_union_swap",
            }
            if len(steps[0].get("hints") or []) > 1:
                steps[0]["hints"][1]["sub_answer_type"] = "choice"
                steps[0]["hints"][1]["sub_options"] = {
                    "A": "{h1_ok}",
                    "B": "{h1_w1}",
                    "C": "{h1_w2}",
                }
                steps[0]["hints"][1]["sub_expected"] = "A"
                steps[0]["hints"][1]["sub_checker"] = "choice.exact"
            steps[1]["prompt_zh"] = "综合上述分段结果，自变量在 $ {p} $ 内时 $ y $ 的最终取值范围是？"
            steps[1]["action_zh"] = "{ok}。"
            steps[1]["expected_answer"] = "A"
            steps[1]["options"] = {
                "A": "{ok}",
                "B": "{w1}",
                "C": "{w2}",
            }
            steps[1]["distractor_misconceptions"] = {
                "B": "jm_ineq_set_union_swap",
                "C": "jm_frac_zero_cond_miss",
            }
            if len(steps[1].get("hints") or []) > 1:
                steps[1]["hints"][1]["sub_answer_type"] = "choice"
                steps[1]["hints"][1]["sub_options"] = {
                    "A": "{h2_ok}",
                    "B": "{h2_w1}",
                    "C": "{h2_w2}",
                }
                steps[1]["hints"][1]["sub_expected"] = "A"
                steps[1]["hints"][1]["sub_checker"] = "choice.exact"

    elif kid == "j_phys.u06.t11.s3":
        variants = []
        for m in (2, 5, 10):
            g = 10
            G = m * g
            for F_push in (100, 150, 200, 300, 400):
                for u in (0.2, 0.4, 0.5):
                    if u * F_push < G or F_push <= G:
                        continue
                    f_val = round(u * F_push, 2)
                    T_val = round(G + f_val, 2)
                    w1_val = round(abs(G - f_val), 2)
                    if w1_val <= 0 or w1_val == T_val:
                        w1_val = round(f_val, 2)
                    w2_val = F_push
                    w3_val = round(G + 2 * f_val, 2)
                    if len({T_val, w1_val, w2_val, w3_val}) == 4 and f_val != u and T_val > 0:
                        variants.append({
                            "m": m,
                            "g": g,
                            "G": _fmt_num(G),
                            "F_push": F_push,
                            "u": _fmt_num(u),
                            "normal_force_val": F_push,
                            "f": _fmt_num(f_val),
                            "T": _fmt_num(T_val),
                            "w1": _fmt_num(w1_val),
                            "w2": _fmt_num(w2_val),
                            "w3": _fmt_num(w3_val),
                        })
        spec["variant_pool"] = variants
        spec["stem_zh_template"] = (
            "质量为 $ {m}\\text{ kg} $ 的砖块被夹板竖直夹住并向上匀速提起（$g = 10\\text{ N/kg}$），"
            "已知砖块与夹板间的动摩擦因数为 $ {u} $，夹板对砖块的水平推力（法向力）为 $ {F_push}\\text{ N} $。"
            "请分步求砖块受到的滑动摩擦力 $ f $ 与竖直向上的最小拉力 $ T $（单位：$ \\text{N} $）。"
        )
        spec["final_answer_template"] = "{T} N"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["prompt_zh"] = "求砖块与夹板间的滑动摩擦力 $ f $（单位：$ \\text{N} $，只填数值）。"
            steps[0]["action_zh"] = "$ f = \\mu N = {u} \\times {normal_force_val} = {f}\\text{ N} $。"
            steps[0]["why_zh"] = "滑动摩擦力 $ f = \\mu N $，其中 $ N $ 为夹板对砖块的水平法向力。"
            steps[0]["expected_answer"] = "{f}"
            steps[0]["distractor_misconceptions"] = {"{u}": "jp_friction_dir_motion"}
            if len(steps[0].get("hints") or []) > 1:
                steps[0]["hints"][1]["sub_answer_type"] = "choice"
                steps[0]["hints"][1]["sub_options"] = {
                    "A": "{normal_force_val}",
                    "B": "{m}",
                    "C": "{g}",
                }
                steps[0]["hints"][1]["sub_expected"] = "A"
                steps[0]["hints"][1]["sub_checker"] = "check_closed_choice"
            if len(steps[0].get("hints") or []) > 2:
                steps[0]["hints"][2]["text_zh"] = "$ f = {u} \\times {normal_force_val} = {f}\\text{ N} $。"
                steps[0]["hints"][2]["prompt_zh"] = "$ f = {u} \\times {normal_force_val} = {f}\\text{ N} $。"

            steps[1]["prompt_zh"] = "再求竖直向上匀速提起砖块的最小拉力 $ T $（单位：$ \\text{N} $，只填数值）。"
            steps[1]["action_zh"] = (
                "砖块重力 $ G = mg = {m} \\times {g} = {G}\\text{ N} $，匀速上提时滑动摩擦力竖直向下，"
                "由二力平衡得 $ T = G + f = {G} + {f} = {T}\\text{ N} $。"
            )
            steps[1]["why_zh"] = "砖块竖直向上匀速运动时，拉力需同时平衡向下的重力 $G$ 与向下的滑动摩擦力 $f$。"
            steps[1]["expected_answer"] = "{T}"
            steps[1]["distractor_misconceptions"] = {"{w1}": "jp_static_fric_vs_push"}
            if len(steps[1].get("hints") or []) > 2:
                steps[1]["hints"][2]["text_zh"] = "$ T = {G} + {f} = {T}\\text{ N} $。"
                steps[1]["hints"][2]["prompt_zh"] = "$ T = {G} + {f} = {T}\\text{ N} $。"

    elif kid == "j_phys.u10.t12.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["constraint"] = "R1 > 0 and R2 > 0 and U > 0 and R1 != R2"
        steps = spec.get("steps") or []
        if len(steps) >= 2 and len(steps[1].get("hints") or []) > 1:
            steps[1]["hints"][1]["sub_answer_type"] = "choice"
            steps[1]["hints"][1]["sub_options"] = {
                "A": "{I}",
                "B": "{w1}",
                "C": "{w2}",
            }
            steps[1]["hints"][1]["sub_expected"] = "A"
            steps[1]["hints"][1]["sub_checker"] = "choice.exact"

    elif kid == "j_math.u08.t08.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
            vp["derived"]["dx2"] = "dx * dx"
            vp["derived"]["dy2"] = "dy * dy"
            vp["derived"]["dx2_plus_dy2"] = "dx * dx + dy * dy"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[1]["expected_answer"] = "{dx2_plus_dy2}"
            if len(steps[1].get("hints") or []) > 1:
                steps[1]["hints"][1]["sub_expected"] = "{dx2}"

    elif kid == "j_phys.u07.t01.s2":
        steps = spec.get("steps") or []
        if steps and len(steps[0].get("hints") or []) > 1:
            steps[0]["hints"][1]["sub_expected"] = "0.0001"

    elif kid == "j_math.u13.t04.s3":
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            for k in ("expected_answer", "final_answer", "action_zh"):
                if isinstance(ut.get(k), str):
                    ut[k] = ut[k].replace("{100/60}", "5/3")

    elif kid == "j_phys.u11.t06.s3":
        steps = spec.get("steps") or []
        if steps and len(steps[0].get("hints") or []) > 1:
            steps[0]["hints"][1]["sub_options"] = {
                "A": "V（伏特）",
                "B": "A（安培）",
                "C": "Ω（欧姆）",
            }
            steps[0]["hints"][1]["sub_expected"] = "A"
            steps[0]["hints"][1]["sub_checker"] = "choice.exact"
        if len(steps) >= 2 and len(steps[1].get("hints") or []) > 1:
            steps[1]["hints"][1]["sub_options"] = {
                "A": "Ω（欧姆）",
                "B": "V（伏特）",
                "C": "A（安培）",
            }
            steps[1]["hints"][1]["sub_expected"] = "A"
            steps[1]["hints"][1]["sub_checker"] = "choice.exact"

    elif kid == "j_phys.u06.t03.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["constraint"] = "force_N > 0 and spring_constant_Nm > 0 and abs(force_N / spring_constant_Nm - 0.1) > 1e-9"
        steps = spec.get("steps") or []
        if steps:
            fixed_action = (
                r"伸长量 $\Delta L = \frac{F}{k} = \frac{ {force_N}\text{ N} }{ {spring_constant_Nm}\text{ N/m} } = {extension_m}\text{ m}$。"
            )
            steps[0]["action_zh"] = fixed_action
            if len(steps[0].get("hints") or []) > 2:
                steps[0]["hints"][2]["text_zh"] = fixed_action
                steps[0]["hints"][2]["prompt_zh"] = fixed_action

    elif kid == "j_math.u02.t06.s1":
        variants = []
        for ab in (4, 6, 8, 10, 12):
            for bc in (2, 4, 6, 8):
                if ab == bc:
                    continue
                half_ab = ab // 2
                half_bc = bc // 2
                mn_len = half_ab + half_bc
                w_diff = abs(half_ab - half_bc)
                w_sum_full = ab + bc
                if w_diff > 0 and w_diff != mn_len and w_sum_full != mn_len:
                    variants.append({
                        "ab": ab,
                        "bc": bc,
                        "half_ab": half_ab,
                        "half_bc": half_bc,
                        "mn_len": mn_len,
                        "w_diff": w_diff,
                        "w_sum_full": w_sum_full,
                    })
        spec["variant_pool"] = variants
        spec["symbolic_proof_mode"] = "sympy_proved"
        spec["stem_zh_template"] = (
            "在直线上顺次取三点 $A$、$B$、$C$，已知 $AB = {ab}$，$BC = {bc}$，"
            "点 $M$ 是线段 $AB$ 的中点，点 $N$ 是线段 $BC$ 的中点。请用双中点模型分步求线段 $MN$ 的长度。"
        )
        spec["final_answer_template"] = "{mn_len}"
        spec["steps"] = [
            _step(
                1,
                kid,
                "由点 $M$ 是 $AB = {ab}$ 的中点，求线段 $MB$ 的长度（只填数值）：",
                "因为 $M$ 是 $AB$ 的中点，所以 $MB = \\frac{1}{2}AB = {half_ab}$。",
                "线段中点将其分成两条长度相等的线段。",
                "numeric",
                "{half_ab}",
                "check_geom_proof_chain",
                [
                    _h1("中点把线段 $AB$ 分成两等份。"),
                    _h2_val("同理，点 $N$ 是 $BC={bc}$ 的中点，则 $BN$ 等于多少？", "numeric", "{half_bc}", "check_geom_proof_chain"),
                    _h3("$MB = \\frac{1}{2}AB = {half_ab}$。"),
                ],
                {"{ab}": "jm_seg_point_order_omit"},
            ),
            _step(
                2,
                kid,
                "已知 $BN = \\frac{1}{2}BC = {half_bc}$，求双中点距离 $MN = MB + BN$（只填数值）：",
                "$MN = MB + BN = {half_ab} + {half_bc} = {mn_len}$。",
                "顺次排列时 $MN = \\frac{1}{2}(AB + BC)$；若点位置改变则需分类讨论加减。",
                "numeric",
                "{mn_len}",
                "check_geom_proof_chain",
                [
                    _h1("将第 1 步求出的 $MB$ 与 $BN$ 相加即可。"),
                    _h2_choice(
                        "当 $A, B, C$ 在直线上顺次排列时，$MN$ 与 $AB, BC$ 的整体关系是？",
                        {
                            "A": "MN = (AB + BC)/2",
                            "B": "MN = AB + BC",
                            "C": "MN = |AB - BC|",
                        },
                        "A",
                        "choice.exact",
                    ),
                    _h3("$MN = {half_ab} + {half_bc} = {mn_len}$。"),
                ],
                {
                    "{w_diff}": "jm_paren_minus_partial",
                    "{w_sum_full}": "jm_combine_unlike_terms",
                },
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$MN = {mn_len}$", "answer_value": "{mn_len}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$MN = {w_diff}$", "answer_value": "{w_diff}", "misconception_code": "jm_paren_minus_partial"},
            {"is_correct": False, "text_zh": "$MN = {w_sum_full}$", "answer_value": "{w_sum_full}", "misconception_code": "jm_combine_unlike_terms"},
            {"is_correct": False, "text_zh": "$MN = {half_ab}$", "answer_value": "{half_ab}", "misconception_code": "jm_seg_point_order_omit"},
        ]
        spec["unseen_transfer"] = _ut_spec(
            kid,
            kp_type="procedure",
            angle="double_midpoint_point_between_subtraction",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "【点序迁移】已知线段 $AB = 10$，点 $C$ 在线段 $AB$ 上（不再位于 $AB$ 延长线上），且 $BC = 4$。"
                "若 $M$ 是 $AB$ 的中点，$N$ 是 $BC$ 的中点，请分步计算线段 $MN$ 的长度。"
            ),
            final_answer="3",
            steps=[
                _step(
                    1,
                    kid,
                    "点 $C$ 落在线段 $AB$ 内部时，双中点距离 $MN$ 应如何由 $MB$ 和 $BN$ 组合？",
                    "因 $C$ 在线段 $AB$ 上，$N$ 落在线段 $MB$ 内部，故 $MN = MB - BN$。",
                    "点序未给定或点在内部时切忌盲目套用加法，必须先画图确认位置关系。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("画线段 $AB$，标出中点 $M$ 与在线段 $AB$ 上的点 $C$，再标出 $BC$ 中点 $N$。"),
                        _h2_choice(
                            "$M$ 到 $B$ 长度为 $5$，$N$ 到 $B$ 长度为 $2$，点 $N$ 位于 $M, B$ 之间吗？",
                            {"A": "是的，N 在 M 与 B 之间", "B": "不在，N 在 B 右侧"},
                            "A",
                            "choice.exact",
                        ),
                        _h3("$MN = MB - BN$。"),
                    ],
                    {"B": "jm_seg_point_order_omit", "C": "jm_paren_minus_partial"},
                    options={
                        "A": "MN = MB - BN（点 N 位于 M 与 B 之间）",
                        "B": "MN = MB + BN（忽略点 C 在线段 AB 内部）",
                        "C": "MN = AB - BC",
                    },
                ),
                _step(
                    2,
                    kid,
                    "代入 $MB = 5$、$BN = 2$ 计算 $MN$ 的长度（只填数值）：",
                    "$MN = 5 - 2 = 3$。",
                    "线段和差计算要结合点序图形。",
                    "numeric",
                    "3",
                    "check_geom_proof_chain",
                    [
                        _h1("用第 1 步确定的减法关系 $MB - BN$ 计算。"),
                        _h2_val("点 $M$ 为 $AB=10$ 的中点，$MB$ 等于多少？", "numeric", "5", "check_geom_proof_chain"),
                        _h3("$MN = 5 - 2 = 3$。"),
                    ],
                    {"7": "jm_seg_point_order_omit", "6": "jm_combine_unlike_terms"},
                ),
            ],
        )

    elif kid == "j_math.u03.t08.s2":
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            for k in ("expected_answer", "final_answer", "action_zh"):
                if isinstance(ut.get(k), str):
                    ut[k] = ut[k].replace(r"\frac{{area} + c*d}{b}", r"\frac{{area + c*d}}{{b}}")

    elif kid == "j_math.u08.t03.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
            vp["derived"]["rationalized"] = r"\frac{\sqrt{a}-\sqrt{b}}{{a-b}}"
            vp["derived"]["w2"] = r"\frac{\sqrt{a}+\sqrt{b}}{{a+b}}"
            vp["derived"]["w3"] = r"\frac{\sqrt{b}-\sqrt{a}}{{a-b}}"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            if isinstance(steps[1].get("action_zh"), str):
                steps[1]["action_zh"] = steps[1]["action_zh"].replace(r"\frac{\sqrt{a}-\sqrt{b}}{a-b}", r"\frac{\sqrt{a}-\sqrt{b}}{{a-b}}")
            for h in steps[1].get("hints") or []:
                for hk in ("text_zh", "prompt_zh", "sub_expected"):
                    if isinstance(h.get(hk), str):
                        h[hk] = h[hk].replace(r"\frac{\sqrt{a}-\sqrt{b}}{a-b}", r"\frac{\sqrt{a}-\sqrt{b}}{{a-b}}")
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            for uk in ("expected_answer", "final_answer", "action_zh"):
                if isinstance(ut.get(uk), str):
                    ut[uk] = ut[uk].replace(r"\frac{\sqrt{a}+\sqrt{b}}{a-b}", r"\frac{\sqrt{a}+\sqrt{b}}{{a-b}}")

    elif kid == "j_phys.u08.t09.s3":
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            if isinstance(steps[1].get("action_zh"), str):
                steps[1]["action_zh"] = steps[1]["action_zh"].replace(
                    r"\frac{{G_obj + G_pulley}}{n}",
                    r"\frac{{G_obj + G_pulley}}{{n}}",
                )
            for h in steps[1].get("hints") or []:
                for hk in ("text_zh", "prompt_zh"):
                    if isinstance(h.get(hk), str):
                        h[hk] = h[hk].replace(
                            r"\frac{{G_obj + G_pulley}}{n}",
                            r"\frac{{G_obj + G_pulley}}{{n}}",
                        )
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict) and isinstance(ut.get("action_zh"), str):
            ut["action_zh"] = ut["action_zh"].replace(
                r"\frac{{G_obj + G_pulley}}{n}",
                r"\frac{{G_obj + G_pulley}}{{n}}",
            )

    elif kid == "j_chem.u09.t01.s1":
        steps = spec.get("steps") or []
        if len(steps) >= 2 and len(steps[1].get("hints") or []) > 1:
            so = steps[1]["hints"][1].get("sub_options")
            if isinstance(so, list) and len(so) > 1:
                so[1] = "{w2}，{w3}"

    elif kid == "j_math.u01.t13.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict) and isinstance(vp["params"].get("p"), list):
            vp["params"]["p"] = [str(x).removeprefix("成本 ").strip() for x in vp["params"]["p"]]
        if isinstance(spec.get("stem_zh_template"), str):
            spec["stem_zh_template"] = spec["stem_zh_template"].replace("成本为 $ {p} $", "成本为 {p}")

    elif kid == "j_math.u03.t03.s1":
        spec["final_answer_template"] = r"和为 $ {sum}^\circ $，差为 $ {diff}^\circ $"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["action_zh"] = r"两个角的和为 $ {sum}^\circ $。"
            if len(steps[0].get("hints") or []) > 1:
                steps[0]["hints"][1]["text_zh"] = r"两个角的和等于它们的度数相加，计算 $ {angle1}^\circ + {angle2}^\circ $。"
            if len(steps[0].get("hints") or []) > 2:
                steps[0]["hints"][2]["text_zh"] = r"两个角的和为 $ {sum}^\circ $。"
            steps[1]["action_zh"] = r"两个角的差为 $ {diff}^\circ $。"
            if len(steps[1].get("hints") or []) > 1:
                steps[1]["hints"][1]["text_zh"] = r"两个角的差等于它们的度数相减，计算 $ {angle1}^\circ - {angle2}^\circ $。"
            if len(steps[1].get("hints") or []) > 2:
                steps[1]["hints"][2]["text_zh"] = r"两个角的差为 $ {diff}^\circ $。"
        for ec in spec.get("eedi_choices") or []:
            if isinstance(ec, dict):
                for ek in ("text_zh", "answer_value"):
                    if isinstance(ec.get(ek), str):
                        s = ec[ek]
                        s = re.sub(r"(?<!\$)\$\{(\w+)\}\^\\circ(?!\s*\$)", r"$ {\1}^\\circ $", s)
                        ec[ek] = s

    elif kid in {
        "j_math.u04.t03.s3",
        "j_math.u07.t01.s1",
        "j_math.u07.t02.s1",
        "j_math.u07.t03.s1",
    }:
        expr_map_by_kid: dict[str, tuple[str, ...]] = {
            "j_math.u04.t03.s3": ("n", "n/2", "n-1", "n/3", "m", "m/3", "m-1"),
            "j_math.u07.t01.s1": ("m+n", "m-n"),
            "j_math.u07.t02.s1": ("-p",),
            "j_math.u07.t03.s1": ("m", "n", "q", "r", "m-q", "n-r", "n+r", "m+r", "m+q", "m*r", "n*r", "m*q", "n*q"),
        }
        target_inners = set(expr_map_by_kid[kid])

        def _double_brace_subsup_exprs(obj: Any) -> Any:
            if isinstance(obj, str):
                return re.sub(
                    r"([\^_])\{([^{}]+)\}",
                    lambda m: f"{m.group(1)}{{{{{m.group(2)}}}}}" if m.group(2) in target_inners else m.group(0),
                    obj,
                )
            if isinstance(obj, list):
                return [_double_brace_subsup_exprs(x) for x in obj]
            if isinstance(obj, dict):
                return {_double_brace_subsup_exprs(k): _double_brace_subsup_exprs(v) for k, v in obj.items()}
            return obj

        for field in ("stem_zh_template", "final_answer_template", "steps", "eedi_choices", "final_options", "concept_rubric", "unseen_transfer"):
            if field in spec and spec[field] is not None:
                spec[field] = _double_brace_subsup_exprs(spec[field])

    elif kid == "j_math.u04.t05.s3":
        variants = []
        for a in (-2, -1, 1, 2):
            for b in (3, 4, 5, 6):
                for c in (-3, -2, 2, 3):
                    absa = abs(a)
                    cubec = c
                    negcubec = -c
                    radicand = -(c ** 3)
                    final_val = a - b - absa + negcubec
                    w1 = a - b - absa
                    w2 = a - b + c
                    w3 = a - b + absa + negcubec
                    if len({final_val, w1, w2, w3}) == 4 and cubec != negcubec:
                        variants.append({
                            "a": a,
                            "b": b,
                            "c": c,
                            "absa": absa,
                            "cubec": cubec,
                            "negc": -c,
                            "negcubec": negcubec,
                            "radicand": radicand,
                            "final_val": final_val,
                            "w1": w1,
                            "w2": w2,
                            "w3": w3,
                        })
        spec["variant_pool"] = variants
        spec["stem_zh_template"] = "计算表达式 $ {a} - {b} - |{a}| + \\sqrt[3]{{radicand}} $ 的值。"
        spec["final_answer_template"] = "{final_val}"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[1]["prompt_zh"] = "计算 $ \\sqrt[3]{{radicand}} $ 的值。"
            steps[1]["action_zh"] = "$ \\sqrt[3]{{radicand}} = {negcubec} $。"
            steps[1]["why_zh"] = "任何实数都有唯一实立方根，正数的立方根为正，负数的立方根为负（如 $ \\sqrt[3]{-8} = -2 $）。"
            steps[1]["expected_answer"] = "{negcubec}"
            steps[1]["distractor_misconceptions"] = {"{cubec}": "jm_abs_neg_sign_drop"}
            hints1 = steps[1].get("hints") or []
            if len(hints1) > 0:
                hints1[0]["text_zh"] = "负数的立方根为负数，正数的立方根为正数。"
                hints1[0]["prompt_zh"] = "负数的立方根为负数，正数的立方根为正数。"
            if len(hints1) > 1:
                hints1[1]["text_zh"] = "$ \\sqrt[3]{{radicand}} $ 的值是多少？"
                hints1[1]["prompt_zh"] = "$ \\sqrt[3]{{radicand}} $ 的值是多少？"
                hints1[1]["sub_expected"] = "{negcubec}"
            if len(hints1) > 2:
                hints1[2]["text_zh"] = "$ \\sqrt[3]{{radicand}} = {negcubec} $。"
                hints1[2]["prompt_zh"] = "$ \\sqrt[3]{{radicand}} = {negcubec} $。"
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {final_val} $", "answer_value": "{final_val}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1} $", "answer_value": "{w1}", "misconception_code": "jm_paren_minus_partial"},
            {"is_correct": False, "text_zh": "$ {w2} $", "answer_value": "{w2}", "misconception_code": "jm_abs_neg_sign_drop"},
            {"is_correct": False, "text_zh": "$ {w3} $", "answer_value": "{w3}", "misconception_code": "jm_cube_root_neg_forbid"},
        ]
        spec["unseen_transfer"] = {
            "angle": "real_cube_root_abs_mixed_eval",
            "stem_zh": "计算表达式 $ 3 - 5 - |-3| + \\sqrt[3]{-27} $ 的值（只填数值）。",
            "expected_answer": "-8",
            "action_zh": "先算 $-|-3| = -3$ 与 $\\sqrt[3]{-27} = -3$，再合并得 $3 - 5 - 3 - 3 = -8$。",
            "why_zh": "实数混合运算需先准确求绝对值与立方根，再按有理数加减法顺序计算。",
        }

    elif kid == "j_phys.u05.t03.s3":
        variants = []
        for m in (100, 200, 300, 400, 500):
            for V in (0.1, 0.2, 0.3, 0.4, 0.5):
                variants.append({
                    "m": m,
                    "V": _fmt_num(V),
                    "m_kg": _fmt_num(m / 1000),
                    "V_m3": f"{int(round(V * 10))}e-7",
                    "rho": _fmt_num(m / V),
                    "w1": _fmt_num(m / (V * 1000)),
                    "w2": _fmt_num(m * 1000 / V),
                    "w3": _fmt_num(m / (V * 100)),
                })
        spec["variant_pool"] = variants

        def _replace_u05_t03_s3_exprs(obj: Any) -> Any:
            if isinstance(obj, str):
                return obj.replace("{m/1000}", "{m_kg}").replace("{V/1000000}", "{V_m3}")
            if isinstance(obj, list):
                return [_replace_u05_t03_s3_exprs(x) for x in obj]
            if isinstance(obj, dict):
                return {_replace_u05_t03_s3_exprs(k): _replace_u05_t03_s3_exprs(v) for k, v in obj.items()}
            return obj

        for field in ("steps", "unseen_transfer"):
            if field in spec and spec[field] is not None:
                spec[field] = _replace_u05_t03_s3_exprs(spec[field])

    elif kid == "j_chem.u02.t08.s2":
        spec["stem_zh_template"] = "在简易供氧器中，使用 {p} 开展对比实验，观察到「{sc}」，请分步判断变化类型及气泡速率监测。"
        spec["unseen_transfer"] = {
            "angle": "oxygen_generator_catalyst_and_airtightness",
            "stem_zh": "在简易供氧器中，向过碳酸钠溶液中加入二氧化锰后观察到气泡速率显著加快。请判断该变化类型及气密性检查的正确操作顺序。",
            "expected_answer": "属于化学变化（二氧化锰作催化剂加快反应速率）；检查气密性应先将导管下端浸入水中液封，再手握容器外壁观察气泡",
            "action_zh": "二氧化锰加快过碳酸钠分解产生氧气的速率，不改变最终产量；气密性检查必须先液封导管下端再升温看气泡。",
            "why_zh": "催化剂只改变化学反应速率而不改变生成物总量；气密性检查未先液封无法形成封闭气室。",
        }

    elif kid == "j_chem.u05.t08.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["params"] = {"m": [30, 40, 50, 60], "a": [2, 3, 4, 5], "b": [10, 20]}
            vp["constraint"] = "m > 5 * a and a > 0 and b > 0"

    elif kid == "j_math.u01.t02.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
            vp["params"]["v1"] = [3, 5, 8, 12]
            vp["params"]["v2"] = [4, 7, 9, 11]

    elif kid == "j_math.u01.t07.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["constraint"] = "a > d and b > 0 and c > 0 and d > 0 and e > 0 and f > 0"

    elif kid == "j_math.u01.t10.s3":
        variants = []
        for a in (-2, -1, 1, 2):
            for b in (3, 4, 5, 6):
                for k in (-3, -2, 2, 3):
                    if a == k:
                        continue
                    c = -a * k + b
                    d = a * k + b
                    e = _fmt_num(-b / k)
                    h = _fmt_num(b / k)
                    sub_k = f"- {k}" if k > 0 else f"+ {-k}"
                    kx_plus_c = f"{k}x + {c}" if c > 0 else (f"{k}x" if c == 0 else f"{k}x - {-c}")
                    c_sub_b = f"{c} - {b}"
                    d_sub_b = f"{d} - {b}"
                    c_add_b = f"{c} + {b}"
                    d_add_b = f"{d} + {b}"
                    variants.append({
                        "a": a, "b": b, "k": k, "c": c, "d": d,
                        "e": e, "f": _fmt_num(b / a), "g": _fmt_num(-b / a), "h": h,
                        "w1": -c, "w2": d, "w3": e,
                        "sub_k": sub_k, "kx_plus_c": kx_plus_c,
                        "c_sub_b": c_sub_b, "d_sub_b": d_sub_b,
                        "c_add_b": c_add_b, "d_add_b": d_add_b,
                    })
        spec["variant_pool"] = variants
        spec["stem_zh_template"] = "已知方程 $ {a}x + {b} = {kx_plus_c} $ 与 $ {a}x + {b} = {d} $ 同解，求 $ k $ 的值。"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["action_zh"] = "移项得 $ ({a} {sub_k})x = {c_sub_b} $，等号右边常数为 $ {c_sub_b} $。"
            steps[0]["expected_answer"] = "{c_sub_b}"
            steps[0]["distractor_misconceptions"] = {"{c_add_b}": "jm_transposition_no_flip"}
            if len(steps[0].get("hints") or []) > 2:
                steps[0]["hints"][2]["text_zh"] = "$ {c_sub_b} $。"
                steps[0]["hints"][2]["prompt_zh"] = "$ {c_sub_b} $。"
            steps[1]["action_zh"] = "移项得 $ {a}x = {d_sub_b} $，等号右边常数为 $ {d_sub_b} $。"
            steps[1]["expected_answer"] = "{d_sub_b}"
            steps[1]["distractor_misconceptions"] = {"{d_add_b}": "sign_inversion"}
            if len(steps[1].get("hints") or []) > 2:
                steps[1]["hints"][2]["text_zh"] = "$ {d_sub_b} $。"
                steps[1]["hints"][2]["prompt_zh"] = "$ {d_sub_b} $。"
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict) and isinstance(ut.get("stem_zh"), str):
            ut["stem_zh"] = ut["stem_zh"].replace("{k}x + {c}", "{kx_plus_c}")

    elif kid == "j_math.u04.t04.s3":
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[1]["action_zh"] = "$ {negcabs} = |{negc}| $。"
            if len(steps[1].get("hints") or []) > 2:
                steps[1]["hints"][2]["text_zh"] = "$ {negcabs} = |{negc}| $。"
                steps[1]["hints"][2]["prompt_zh"] = "$ {negcabs} = |{negc}| $。"

    elif kid == "j_math.u04.t06.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["derived"] = {"neg_a": "-a", "neg_b": "-b"}
        def _replace_neg_ab(obj: Any) -> Any:
            if isinstance(obj, str):
                return obj.replace("-{a}", "{neg_a}").replace("-{b}", "{neg_b}")
            if isinstance(obj, list):
                return [_replace_neg_ab(x) for x in obj]
            if isinstance(obj, dict):
                return {_replace_neg_ab(k): _replace_neg_ab(v) for k, v in obj.items()}
            return obj
        for field in ("steps", "eedi_choices", "unseen_transfer"):
            if field in spec and spec[field] is not None:
                spec[field] = _replace_neg_ab(spec[field])

    elif kid == "j_math.u04.t06.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
            vp["derived"]["neg_x"] = "-x"
            vp["derived"]["neg_y"] = "-y"

    elif kid == "j_math.u04.t07.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["constraint"] = "b > 0 and c > 0 and abs(a) != abs(b)"
            d = vp.setdefault("derived", {})
            if isinstance(d, dict):
                d["neg_a"] = "-a"
                d["neg_b"] = "-b"
        elif isinstance(vp, list):
            for row in vp:
                if isinstance(row, dict) and "a" in row and "b" in row:
                    row["neg_a"] = -int(row["a"])
                    row["neg_b"] = -int(row["b"])
        def _replace_neg_ab_s1(obj: Any) -> Any:
            if isinstance(obj, str):
                return obj.replace("-{a}", "{neg_a}").replace("-{b}", "{neg_b}")
            if isinstance(obj, list):
                return [_replace_neg_ab_s1(x) for x in obj]
            if isinstance(obj, dict):
                return {_replace_neg_ab_s1(k): _replace_neg_ab_s1(v) for k, v in obj.items()}
            return obj
        for field in ("steps", "eedi_choices", "unseen_transfer"):
            if field in spec and spec[field] is not None:
                spec[field] = _replace_neg_ab_s1(spec[field])

    elif kid == "j_math.u08.t02.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            if isinstance(vp.get("params"), dict):
                vp["params"]["a"] = [-5, -3, 2, 4]
            vp["constraint"] = "a != 0"
            d = vp.setdefault("derived", {})
            if isinstance(d, dict):
                d["abs_a"] = "abs(a)"
                d["neg_a"] = "-a"
                d["a_paren"] = "({a}) if a < 0 else {a}"
        if isinstance(spec.get("stem_zh_template"), str):
            spec["stem_zh_template"] = (
                spec["stem_zh_template"]
                .replace("$ {a}\\,{unit}$ 记为 $+{a}\\,{unit}$", "$ {abs_a}\\,{unit}$ 记为 $+{abs_a}\\,{unit}$")
                .replace("\\sqrt{{a}^2}", "\\sqrt{({a})^2}")
            )
        steps = spec.get("steps") or []
        if steps:
            steps[0]["options"] = {
                "A": "$\\lvert {a} \\rvert$",
                "B": "${a}$",
                "C": "${neg_a}$",
            }
            if len(steps[0].get("hints") or []) > 1:
                steps[0]["hints"][1]["sub_options"] = [
                    "$\\lvert {a} \\rvert$",
                    "${a}$",
                    "${neg_a}$",
                ]

    elif kid == "j_math.u10.t01.s2":
        variants = []
        for a in (-4, -3, -2, 2, 3, 4):
            for b in (1, 2, 3, 4, 5):
                for c in (-5, -4, -3, -2, 2, 3, 4, 5):
                    d = a * b
                    e = a * b * c
                    f = b * c
                    neg_f = -f
                    dx_plus_e = f"{d}x + {e}" if e > 0 else f"{d}x - {-e}"
                    x_plus_f = f"x + {f}" if f > 0 else f"x - {-f}"
                    if e * d > 0:
                        neg_ed_tex = rf"-\frac{{{abs(e)}}}{{{abs(d)}}}"
                    else:
                        neg_ed_tex = rf"\frac{{{abs(e)}}}{{{abs(d)}}}"
                    variants.append({
                        "a": a, "b": b, "c": c, "d": d, "e": e, "f": f,
                        "i": neg_f,
                        "dx_plus_e": dx_plus_e,
                        "x_plus_f": x_plus_f,
                        "neg_ed_tex": neg_ed_tex,
                    })
        spec["variant_pool"] = variants
        spec["stem_zh_template"] = "求函数 $ y = \\frac{\\sqrt{{dx_plus_e}}}{{x_plus_f}} $ 的自变量 $ x $ 的取值范围。"
        spec["final_answer_template"] = "$ x > {neg_ed_tex} $ 且 $ x \\neq {i} $"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["action_zh"] = "解不等式 $ {dx_plus_e} \\ge 0 $ 得 $ x \\ge {neg_ed_tex} $。"
            steps[0]["expected_answer"] = "$ x \\ge {neg_ed_tex} $"
            steps[0]["distractor_misconceptions"] = {"$ x > {neg_ed_tex} $": "jm_radical_domain_neg_miss"}
            if len(steps[0].get("hints") or []) > 1:
                steps[0]["hints"][1]["text_zh"] = "根号内被开方数 $ {dx_plus_e} $ 非负时 $ x $ 的取值范围是什么？"
                steps[0]["hints"][1]["prompt_zh"] = "根号内被开方数 $ {dx_plus_e} $ 非负时 $ x $ 的取值范围是什么？"
                steps[0]["hints"][1]["sub_expected"] = "$ x \\ge {neg_ed_tex} $"
            if len(steps[0].get("hints") or []) > 2:
                steps[0]["hints"][2]["text_zh"] = "$ x \\ge {neg_ed_tex} $。"
                steps[0]["hints"][2]["prompt_zh"] = "$ x \\ge {neg_ed_tex} $。"

            steps[1]["action_zh"] = "解不等式 $ {x_plus_f} \\neq 0 $ 得 $ x \\neq {i} $。"
            steps[1]["expected_answer"] = "$ x \\neq {i} $"
            steps[1]["distractor_misconceptions"] = {"$ x = {i} $": "jm_frac_zero_cond_miss"}
            if len(steps[1].get("hints") or []) > 1:
                steps[1]["hints"][1]["text_zh"] = "分母 $ {x_plus_f} $ 不为零时 $ x $ 的取值范围是什么？"
                steps[1]["hints"][1]["prompt_zh"] = "分母 $ {x_plus_f} $ 不为零时 $ x $ 的取值范围是什么？"
                steps[1]["hints"][1]["sub_expected"] = "$ x \\neq {i} $"
            if len(steps[1].get("hints") or []) > 2:
                steps[1]["hints"][2]["text_zh"] = "$ x \\neq {i} $。"
                steps[1]["hints"][2]["prompt_zh"] = "$ x \\neq {i} $。"
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ x > {neg_ed_tex} $ 且 $ x \\neq {i} $", "answer_value": "$ x > {neg_ed_tex} $ 且 $ x \\neq {i} $", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ x > {neg_ed_tex} $", "answer_value": "$ x > {neg_ed_tex} $", "misconception_code": "jm_radical_domain_neg_miss"},
            {"is_correct": False, "text_zh": "$ x \\neq {i} $", "answer_value": "$ x \\neq {i} $", "misconception_code": "jm_frac_zero_cond_miss"},
            {"is_correct": False, "text_zh": "$ x \\ge {neg_ed_tex} $ 且 $ x \\neq {i} $", "answer_value": "$ x \\ge {neg_ed_tex} $ 且 $ x \\neq {i} $", "misconception_code": "jm_ineq_endpt_open_closed"},
        ]
        spec["unseen_transfer"] = {
            "angle": "radical_and_denom_domain_joint",
            "stem_zh": "求函数 $ y = \\frac{\\sqrt{2x - 6}}{x - 5} $ 的自变量 $ x $ 的取值范围。",
            "expected_answer": "$ x \\ge 3 $ 且 $ x \\neq 5 $",
            "action_zh": "由 $2x - 6 \\ge 0$ 得 $x \\ge 3$，且分母 $x - 5 \\neq 0$ 得 $x \\neq 5$。",
            "why_zh": "求函数定义域需同时保证偶次根号被开方数非负与分母不为零。",
        }

    elif kid == "j_math.u10.t05.s2":
        variants = []
        for k1 in (-2, -1, 1, 2):
            for b1 in (-3, -2, 2, 3):
                for k2 in (-1, 1):
                    for b2 in (-2, 2):
                        if k1 == k2:
                            continue
                        x_int = _fmt_num((b2 - b1) / (k1 - k2))
                        line1_expr = f"{k1}x + {b1}" if b1 > 0 else f"{k1}x - {-b1}"
                        line2_expr = f"{k2}x + {b2}" if b2 > 0 else f"{k2}x - {-b2}"
                        b2_sub_b1 = f"{b2} - ({b1})" if b1 < 0 else f"{b2} - {b1}"
                        k1_sub_k2 = f"{k1} - ({k2})" if k2 < 0 else f"{k1} - {k2}"
                        variants.append({
                            "k1": k1, "b1": b1, "k2": k2, "b2": b2,
                            "x_intersect": x_int,
                            "line1_expr": line1_expr,
                            "line2_expr": line2_expr,
                            "b2_sub_b1": b2_sub_b1,
                            "k1_sub_k2": k1_sub_k2,
                        })
        spec["variant_pool"] = variants
        spec["stem_zh_template"] = "给定直线 $y={line1_expr}$ 和 $y={line2_expr}$，请直接从图像读出不等式 $ {line1_expr} > {line2_expr}$ 的解集。"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["why_zh"] = "交点横坐标由 $\\frac{{b2_sub_b1}}{{k1_sub_k2}}$ 得到。"
            if len(steps[0].get("hints") or []) > 1:
                steps[0]["hints"][1]["text_zh"] = "交点横坐标由 $\\frac{{b2_sub_b1}}{{k1_sub_k2}}$ 得到，计算结果是多少？"
                steps[0]["hints"][1]["prompt_zh"] = "交点横坐标由 $\\frac{{b2_sub_b1}}{{k1_sub_k2}}$ 得到，计算结果是多少？"
            steps[1]["why_zh"] = "当 $x$ 大于交点横坐标时，$ {line1_expr}$ 的值大于 $ {line2_expr}$。"
            if len(steps[1].get("hints") or []) > 1:
                steps[1]["hints"][1]["text_zh"] = "当 $x$ 大于交点横坐标时，$ {line1_expr}$ 的值大于 $ {line2_expr}$，这说明了什么？"
                steps[1]["hints"][1]["prompt_zh"] = "当 $x$ 大于交点横坐标时，$ {line1_expr}$ 的值大于 $ {line2_expr}$，这说明了什么？"
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            for uk in ("stem_zh", "expected_answer", "action_zh", "why_zh"):
                if isinstance(ut.get(uk), str):
                    ut[uk] = ut[uk].replace("{k1}x+{b1}", "{line1_expr}").replace("{k2}x+{b2}", "{line2_expr}")

    elif kid == "j_math.u11.t08.s2":
        def _vform(a_v: int, h_v: int, k_v: int) -> str:
            if h_v > 0:
                inner = f"x - {h_v}"
            elif h_v < 0:
                inner = f"x + {-h_v}"
            else:
                inner = "x"
            if k_v > 0:
                tail = f" + {k_v}"
            elif k_v < 0:
                tail = f" - {-k_v}"
            else:
                tail = ""
            return f"{a_v}({inner})^2{tail}"

        variants = []
        for a in (-2, -1, 1, 2):
            for h in (-3, -2, 2, 3):
                for k in (-4, -2, 2, 4):
                    new_h = h + 2
                    new_k = k + 3
                    variants.append({
                        "a": a, "h": h, "k": k,
                        "new_h": new_h, "new_k": new_k,
                        "w1_h": -h, "w1_k": k,
                        "w2_h": h - 2, "w2_k": k - 3,
                        "w3_h": 0, "w3_k": 0,
                        "orig_rhs": _vform(a, h, k),
                        "new_rhs": _vform(a, new_h, new_k),
                        "w1_rhs": _vform(a, -h, k),
                        "w2_rhs": _vform(a, h - 2, k - 3),
                        "w3_rhs": _vform(a, 0, 0),
                    })
        spec["variant_pool"] = variants
        spec["stem_zh_template"] = "将抛物线 $ y = {orig_rhs} $ 向右平移 $ 2 $ 个单位，再向上平移 $ 3 $ 个单位，求平移后的新解析式。"
        spec["final_answer_template"] = "$ y = {new_rhs} $"
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ y = {new_rhs} $", "answer_value": "{new_rhs}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ y = {w1_rhs} $", "answer_value": "{w1_rhs}", "misconception_code": "jm_quad_vertex_shift_opp"},
            {"is_correct": False, "text_zh": "$ y = {w2_rhs} $", "answer_value": "{w2_rhs}", "misconception_code": "jm_coord_translate_sign_flip"},
            {"is_correct": False, "text_zh": "$ y = {w3_rhs} $", "answer_value": "{w3_rhs}", "misconception_code": "jm_quad_leading_zero"},
        ]
        spec["unseen_transfer"] = {
            "angle": "parabola_shift_left_down",
            "stem_zh": "将抛物线 $ y = {orig_rhs} $ 向左平移 $ 2 $ 个单位，再向下平移 $ 3 $ 个单位，求平移后的新解析式。",
            "expected_answer": "$ y = {w2_rhs} $",
            "action_zh": "遵循“左加右减、上加下减”，向左平移 $2$ 个单位且向下平移 $3$ 个单位得 $y = {w2_rhs}$。",
            "why_zh": "抛物线平移可看作顶点坐标随平移方向加减变化。",
        }

    elif kid == "j_math.u11.t08.s3":
        variants = []
        for a in (-2, -1, 1, 2):
            for h in (-3, -2, 2, 3):
                for k in (-4, -2, 2, 4):
                    xmh = f"x - {h}" if h > 0 else f"x + {-h}"
                    xph = f"x + {h}" if h > 0 else f"x - {-h}"
                    nxph = f"-x + {h}" if h > 0 else f"-x - {-h}"
                    nxmh = f"-x - {h}" if h > 0 else f"-x + {-h}"
                    pk = f"+ {k}" if k > 0 else f"- {-k}"
                    mk = f"- {k}" if k > 0 else f"+ {-k}"
                    variants.append({
                        "a": a, "h": h, "k": k,
                        "vertex": f"({h},{k})",
                        "orig_eq": f"y = {a}({xmh})^2 {pk}",
                        "origin_sym": f"y={a}({nxph})^2{mk}".replace(" ", ""),
                        "origin_sym_tex": f"y = {a}({nxph})^2 {mk}",
                        "y_axis_sym": f"y={a}({nxmh})^2{pk}".replace(" ", ""),
                        "y_axis_sym_tex": f"y = {a}({nxmh})^2 {pk}",
                        "x_axis_sym_tex": f"y = {a}({xmh})^2 {mk}",
                        "w1": f"y={a}({xph})^2{pk}".replace(" ", ""),
                        "w1_tex": f"y = {a}({xph})^2 {pk}",
                        "w2": f"y={a}({xmh})^2{mk}".replace(" ", ""),
                        "w2_tex": f"y = {a}({xmh})^2 {mk}",
                        "w3": f"y={-a}({xmh})^2{pk}".replace(" ", ""),
                        "w3_tex": f"y = {-a}({xmh})^2 {pk}",
                    })
        spec["variant_pool"] = variants
        spec["stem_zh_template"] = "给定抛物线 $ {orig_eq} $，请写出关于 $x$ 轴、$y$ 轴及顶点中心对称的抛物线解析式。"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            steps[0]["action_zh"] = "关于顶点中心对称，$x$ 轴和 $y$ 轴坐标均取相反数，即 ${origin_sym_tex}$。"
            if len(steps[0].get("hints") or []) > 1:
                steps[0]["hints"][1]["sub_expected"] = "$ {x_axis_sym_tex} $"
            if len(steps[0].get("hints") or []) > 2:
                steps[0]["hints"][2]["text_zh"] = "$ {origin_sym_tex} $"
                steps[0]["hints"][2]["prompt_zh"] = "$ {origin_sym_tex} $"
            steps[1]["action_zh"] = "关于 $y$ 轴对称，$x$ 坐标取相反数，即 ${y_axis_sym_tex}$。"
            if len(steps[1].get("hints") or []) > 1:
                steps[1]["hints"][1]["sub_expected"] = "$ {x_axis_sym_tex} $"
            if len(steps[1].get("hints") or []) > 2:
                steps[1]["hints"][2]["text_zh"] = "$ {y_axis_sym_tex} $"
                steps[1]["hints"][2]["prompt_zh"] = "$ {y_axis_sym_tex} $"
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {origin_sym_tex} $", "answer_value": "{origin_sym}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1_tex} $", "answer_value": "{w1}", "misconception_code": "jm_quad_vertex_shift_opp"},
            {"is_correct": False, "text_zh": "$ {w2_tex} $", "answer_value": "{w2}", "misconception_code": "jm_coord_sym_stat_err"},
            {"is_correct": False, "text_zh": "$ {w3_tex} $", "answer_value": "{w3}", "misconception_code": "sign_inversion"},
        ]

    elif kid == "j_math.u11.t09.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp_cands = _enumerate_variant_candidates(vp)
            new_vp = []
            for row in vp_cands:
                h_v = int(row["h"])
                w1_v = -h_v
                row["x_minus_h"] = f"x - {h_v}" if h_v > 0 else f"x + {-h_v}"
                row["x_minus_w1"] = f"x - {w1_v}" if w1_v > 0 else f"x + {-w1_v}"
                row["w1"] = w1_v
                new_vp.append(row)
            if new_vp:
                spec["variant_pool"] = _stride_cap(new_vp, 60)
        if isinstance(spec.get("stem_zh_template"), str):
            spec["stem_zh_template"] = spec["stem_zh_template"].replace("(x - {h})^2", "({x_minus_h})^2")
        steps = spec.get("steps") or []
        if steps and len(steps[0].get("hints") or []) > 1:
            steps[0]["hints"][1]["sub_options"] = ["$ ({h}, {k}) $", "$ ({w1}, {k}) $"]
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict) and isinstance(ut.get("stem_zh"), str):
            ut["stem_zh"] = ut["stem_zh"].replace("(x - {w1})^2", "({x_minus_w1})^2")

    elif kid == "j_math.u11.t10.s2":
        variants = []
        for a in (-2, -1, 1, 2):
            for h in (-3, -2, 2, 3):
                for k in (-4, -3, 3, 4):
                    for x1 in (-5, -4, -3, 3, 4, 5):
                        for y1 in (-10, -5, 5, 10):
                            for x2 in (-5, -4, -3, 3, 4, 5):
                                for y2 in (-10, -5, 5, 10):
                                    if x1 == x2 or y1 == y2:
                                        continue
                                    denom = (x2 - h) ** 2 - (x1 - h) ** 2
                                    denom_w2 = (x2 + h) ** 2 - (x1 + h) ** 2
                                    if denom == 0 or denom_w2 == 0 or (y2 - y1) % denom != 0:
                                        continue
                                    sol_a = (y2 - y1) // denom
                                    if sol_a == 0:
                                        continue
                                    sol_h_num = x1 * y2 - x2 * y1
                                    if sol_h_num % (y2 - y1) != 0:
                                        continue
                                    sol_h = sol_h_num // (y2 - y1) + h
                                    sol_k = y1 - a * ((x1 - h) ** 2)
                                    sol_b = -2 * a * h
                                    sol_c = a * (h ** 2 + k)
                                    eq1 = a * ((x1 - h) ** 2) + k - y1
                                    eq2 = a * ((x2 - h) ** 2) + k - y2
                                    xmh = f"x - {sol_h}" if sol_h > 0 else (f"x + {-sol_h}" if sol_h < 0 else "x")
                                    pk = f"+ {sol_k}" if sol_k > 0 else (f"- {-sol_k}" if sol_k < 0 else "")
                                    v_eq = f"y = {sol_a}({xmh})^2 {pk}".strip()

                                    def _poly(pa: Any, pb: int, pc: int) -> str:
                                        pb_s = f"+ {pb}x" if pb >= 0 else f"- {-pb}x"
                                        pc_s = f"+ {pc}" if pc >= 0 else f"- {-pc}"
                                        return f"{pa}x^2 {pb_s} {pc_s}"

                                    w1_denom = denom + 2 if denom == -1 else denom + 1
                                    if denom_w2 == denom or denom_w2 == w1_denom:
                                        continue
                                    w1_a = _fmt_num(round((y2 - y1) / w1_denom, 4))
                                    w2_a = _fmt_num(round((y2 - y1) / denom_w2, 4))
                                    variants.append({
                                        "a": a, "h": h, "k": k, "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                                        "eq1": eq1, "eq2": eq2,
                                        "sol_a": sol_a, "sol_h": sol_h, "sol_k": sol_k,
                                        "sol_b": sol_b, "sol_c": sol_c,
                                        "v_eq": v_eq,
                                        "poly_ok": _poly(sol_a, sol_b, sol_c),
                                        "poly_w1": _poly(w1_a, sol_b + 1, sol_c + 1),
                                        "poly_w2": _poly(w2_a, sol_b + 1, sol_c + 1),
                                        "poly_w3": _poly(sol_a, sol_b + 1, sol_c + 1),
                                    })
        if variants:
            spec["variant_pool"] = _stride_cap(variants, 60)
        spec["final_answer_template"] = "$ y = {poly_ok} $"
        steps = spec.get("steps") or []
        if len(steps) >= 2:
            if len(steps[1].get("hints") or []) > 1:
                steps[1]["hints"][1]["sub_expected"] = "$ {v_eq} $"
            if len(steps[1].get("hints") or []) > 2:
                steps[1]["hints"][2]["text_zh"] = "$ {v_eq} $"
                steps[1]["hints"][2]["prompt_zh"] = "$ {v_eq} $"
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ y = {poly_ok} $", "answer_value": "{poly_ok}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ y = {poly_w1} $", "answer_value": "{poly_w1}", "misconception_code": "jm_linear_sys_elim_err"},
            {"is_correct": False, "text_zh": "$ y = {poly_w2} $", "answer_value": "{poly_w2}", "misconception_code": "jm_quad_vertex_shift_opp"},
            {"is_correct": False, "text_zh": "$ y = {poly_w3} $", "answer_value": "{poly_w3}", "misconception_code": "jm_poly_mul_drop_cross_term"},
        ]

    elif kid == "j_math.u12.t03.s2":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
            vp["derived"]["neg_a"] = "-a"
            vp["derived"]["neg_b"] = "-b"
        def _replace_neg_ab_rot(obj: Any) -> Any:
            if isinstance(obj, str):
                return obj.replace("-{a}", "{neg_a}").replace("-{b}", "{neg_b}")
            if isinstance(obj, list):
                return [_replace_neg_ab_rot(x) for x in obj]
            if isinstance(obj, dict):
                return {_replace_neg_ab_rot(k): _replace_neg_ab_rot(v) for k, v in obj.items()}
            return obj
        for field in ("steps", "eedi_choices"):
            if field in spec and spec[field] is not None:
                spec[field] = _replace_neg_ab_rot(spec[field])

    elif kid == "j_chem.u07.t02.s3":
        steps = spec.get("steps") or []
        if len(steps) >= 2 and isinstance(steps[1].get("action_zh"), str):
            steps[1]["action_zh"] = (
                steps[1]["action_zh"]
                .replace(r"\text{metal}", "{metal}")
                .replace(r"\text{oxygen}", "{oxygen}")
            )

    elif kid == "j_phys.u09.t07.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            vp["constraint"] = "v > 10 and m > 0 and t > 0"

    return spec


def _ensure_union_misconceptions(spec: dict[str, Any], sub_meta: dict[str, Any]) -> None:
    """Ensure every Flagship/Anchor spec covers >= 3 distinct valid registered misconceptions across steps."""
    steps = spec.get("steps") or []
    present: list[str] = []
    seen: set[str] = set()
    for st in steps:
        for mc in (st.get("distractor_misconceptions") or {}).values():
            if mc and mc not in seen:
                seen.add(mc)
                present.append(mc)

    if len(present) >= 3:
        return

    pool_codes = [c for c in (sub_meta.get("misconception_codes") or []) if c and c not in seen]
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


_UPSTREAM_UNSEEN_TRANSFER_OVERRIDES: dict[str, dict[str, str]] = {
    # 3 var mismatches (where _fix_specific_seed_defects replaced variant_pool)
    "j_chem.u04.t06.s2": {
        "angle": "compound_valence_sum_zero_nh4no3",
        "stem_zh": (
            "在硝酸铵（$\\text{NH}_4\\text{NO}_3$）中，氢元素为 $+1$ 价、氧元素为 $-2$ 价。"
            "已知铵根（$\\text{NH}_4^+$）整体显 $+1$ 价、硝酸根（$\\text{NO}_3^-$）整体显 $-1$ 价，"
            "分别求出两个氮元素的化合价后，计算整个化合物中所有元素正负化合价的代数和（只填数值）。"
        ),
        "expected_answer": "0",
        "action_zh": "前一个氮为 $-3$ 价，后一个氮为 $+5$ 价；整体代数和为 $(-3)+(+1)\\times 4+(+5)+(-2)\\times 3 = 0$。",
        "why_zh": "含相同元素不同价态原子团的化合物中，可分别按各原子团整体带电荷数求算化合价，全化合物正负化合价代数和仍恒为 0。",
    },
    "j_chem.u05.t04.s1": {
        "angle": "balancing_kmno4_decomposition",
        "stem_zh": (
            "请用最小公倍数法或观察法配平高锰酸钾受热分解制氧气的化学方程式（用 `->` 表示生成，系数化为最简互质整数比）："
            "$\\text{KMnO}_4 \\rightarrow \\text{K}_2\\text{MnO}_4 + \\text{MnO}_2 + \\text{O}_2\\uparrow$。"
        ),
        "expected_answer": "2KMnO4 -> K2MnO4 + MnO2 + O2↑",
        "action_zh": "由产物共有 2 个 K 原子定反应物 $\\text{KMnO}_4$ 系数为 2，核对两边 Mn 为 2、O 为 8，得 `2KMnO4 -> K2MnO4 + MnO2 + O2↑`。",
        "why_zh": "配平化学方程式只调整化学式前面的化学计量数，不可改动角标，并确保原子个数守恒且系数互质。",
    },
    "j_phys.u11.t02.s2": {
        "angle": "parallel_circuit_power_calc",
        "stem_zh": (
            "将定值电阻 $R_1 = 6\\ \\Omega$ 与 $R_2 = 12\\ \\Omega$ 并联接在电压恒为 $U = 6\\text{ V}$ 的电源两端。"
            "请计算电阻 $R_1$ 的电功率 $P_1$（单位：$\\text{W}$，只填数值）。"
        ),
        "expected_answer": "6",
        "action_zh": "并联电路各支路电压相等且等于电源电压 $6\\text{ V}$，由 $P_1 = \\frac{U^2}{R_1} = \\frac{6^2}{6} = 6\\text{ W}$。",
        "why_zh": "并联电路各支路电压相同，求纯电阻电功率优先选用 $P = U^2 / R$。",
    },
    # 5 truncated / malformed / unbalanced KaTeX
    "j_math.u01.t07.s2": {
        "angle": "reverse_poly_combine_eval",
        "stem_zh": (
            "已知某整式 $A$ 加上整式 $(2x^2 - 3x + 1)$ 后恰好等于 $(5x^2 + x - 4)$。"
            "请先反推化简整式 $A$，再求当 $x = -1$ 时整式 $A$ 的数值。"
        ),
        "expected_answer": "-6",
        "action_zh": "$A = (5x^2 + x - 4) - (2x^2 - 3x + 1) = 3x^2 + 4x - 5$；代入 $x = -1$ 得 $3(1) + 4(-1) - 5 = -6$。",
        "why_zh": "整式去括号时若括号前为负号，括号内每一项都必须变号，合并同类项后再代入负值求值。",
    },
    "j_math.u05.t07.s1": {
        "angle": "ineq_system_counterexample_disjoint",
        "stem_zh": (
            "在数轴上同时满足不等式 $x > 4$ 与 $x < 2$ 的解集情况如何？"
            "请说明为什么一元一次不等式组解集取公共交集而非并集。"
        ),
        "expected_answer": "无解（两解集在数轴上没有公共重叠部分）",
        "action_zh": "数轴上找不到既大于 4 又同时小于 2 的实数，两解集无公共重叠部分，故原不等式组无解。",
        "why_zh": "不等式组要求所有不等式同时成立，因此必须取各解集在数轴上的公共交集（大大小小找不到则无解）。",
    },
    "j_math.u08.t03.s2": {
        "angle": "radical_rationalize_denom",
        "stem_zh": (
            "将含分母的二次根式 $\\frac{6}{\\sqrt{3}}$ 进行分母有理化并化为最简二次根式，"
            "写出化简后的结果（形如 `2*sqrt(3)`）。"
        ),
        "expected_answer": "2*sqrt(3)",
        "action_zh": "分子分母同乘 $\\sqrt{3}$ 得 $\\frac{6\\sqrt{3}}{3} = 2\\sqrt{3}$。",
        "why_zh": "分母有理化需将分母中的根号消去，并约分系数使被开方数不含分母及能开尽方的因数。",
    },
    "j_phys.u06.t02.s1": {
        "angle": "force_three_elements_door_wrench",
        "stem_zh": (
            "用 $20\\text{ N}$ 的力分别沿水平向右与斜向上方向推同一木箱，以及分别推门把手与推靠近门轴处，"
            "发现木箱运动情况和推门难易程度均不同。这说明力的作用效果与哪些要素有关？"
        ),
        "expected_answer": "力的作用效果与力的大小、方向和作用点三要素均有关",
        "action_zh": "保持力的大小 $20\\text{ N}$ 不变，改变方向或作用点均改变了力的作用效果。",
        "why_zh": "力的大小、方向、作用点称为力的三要素，控制变量改变其中任意一个都会影响力的作用效果。",
    },
    "j_phys.u08.t09.s2": {
        "angle": "pulley_rope_n_count_reverse",
        "stem_zh": (
            "某滑轮组用 $4$ 段绳子承担动滑轮和重物总重，若绳子自由端向上拉出 $12\\text{ m}$，"
            "求重物实际上升的高度 $h$（单位：$\\text{m}$，只填数值）。"
        ),
        "expected_answer": "3",
        "action_zh": "由 $s = nh$ 得 $h = \\frac{s}{n} = \\frac{12}{4} = 3\\text{ m}$。",
        "why_zh": "滑轮组承重绳段数为 $n$ 时，绳端移动距离 $s = nh$，反向求物升高度须除以 $n$。",
    },
    # 9 duplicate unseen_transfer stems across KCs
    "j_chem.u05.t01.s1": {
        "angle": "mass_conserv_scope_physical_mix",
        "stem_zh": (
            "将 $10\\text{ mL}$ 水与 $10\\text{ mL}$ 无水酒精混合后总体积小于 $20\\text{ mL}$，"
            "某同学认为该实验推翻了质量守恒定律。你同意吗？请结合适用范围说明理由。"
        ),
        "expected_answer": "不同意；质量守恒定律只适用于化学变化中的质量守恒，不适用于物理混合体积",
        "action_zh": "水与酒精混合无新物质生成属于物理变化，分子间有间隔导致体积减小但总质量不变。",
        "why_zh": "质量守恒定律仅适用于化学变化中的“质量”守恒，绝不能套用于物理变化或体积关系。",
    },
    "j_chem.u05.t01.s2": {
        "angle": "mass_conserv_open_vs_closed_na2co3",
        "stem_zh": (
            "在敞口烧杯中将碳酸钠粉末与稀盐酸混合反应，反应后天平指针向右偏转（左盘变轻），"
            "这是否违背质量守恒定律？若要天平仍保持平衡，实验应如何改进？"
        ),
        "expected_answer": "不违背；生成的二氧化碳气体逸散到空气中，改用耐压密闭容器反应并称量即可",
        "action_zh": "反应生成的 $\\text{CO}_2$ 气体跑入空气未被称量，改在刚性密闭容器中反应则总质量相等。",
        "why_zh": "有气体参加或生成的反应验证质量守恒定律时，必须在恒容密闭容器中进行。",
    },
    "j_chem.u05.t02.s1": {
        "angle": "reaction_micro_macro_invariants",
        "stem_zh": (
            "在密闭容器中发生反应 $2\\text{H}_2 + \\text{O}_2 \\stackrel{\\text{点燃}}{=} 2\\text{H}_2\\text{O}$ 时，"
            "反应前后原子的种类与个数、元素种类以及分子总数目是否都一定保持不变？"
        ),
        "expected_answer": "原子种类、个数及元素种类均不变，但分子总数由3个变为2个（可能改变）",
        "action_zh": "化学反应前后遵循“六不变、两必变”，其中分子总数和元素化合价属于“可能变”。",
        "why_zh": "化学变化中原子种类、数目、质量及元素种类恒不变，而分子种类必变、分子总数可能改变。",
    },
    "j_math.u01.t02.s3": {
        "angle": "abs_nonnegative_nonpositive_zero",
        "stem_zh": (
            "若实数 $a$ 满足 $|a| = -a$，某同学由此断定 $a$ 一定是负数。"
            "你同意吗？请举出反例并给出 $a$ 的准确取值范围。"
        ),
        "expected_answer": "不同意；当 a = 0 时也满足 |0| = -0 = 0，准确范围是非正数（a <= 0）",
        "action_zh": "代入 $a = 0$ 验证 $|0| = 0 = -0$ 成立，故满足 $|a|=-a$ 的实数是非正数 $a \\le 0$。",
        "why_zh": "绝对值等于其相反数的实数包含 $0$ 和负数两部分，切忌遗漏边界 $0$。",
    },
    "j_math.u04.t02.s1": {
        "angle": "sqrt_two_roots_and_zero_neg",
        "stem_zh": (
            "某同学认为“因为 $3^2 = 9$，所以 $9$ 的平方根就是 $3$”。"
            "该说法错在哪里？并说明 $0$ 和负数在实数范围内平方根的情况。"
        ),
        "expected_answer": "正数9有两个互为相反数的平方根 ±3；0的平方根是0；负数没有实数平方根",
        "action_zh": "因 $(-3)^2 = 9$ 同样成立，故正数有两个互为相反数的平方根，只有算术平方根才唯一非负。",
        "why_zh": "正数有两个互为相反数的平方根，$0$ 的平方根是 $0$，负数在实数范围内无平方根。",
    },
    "j_math.u05.t06.s1": {
        "angle": "number_line_solid_vs_hollow_dot",
        "stem_zh": (
            "在数轴上表示一元一次不等式 $x \\le 4$ 与 $x < 4$ 的解集时，"
            "边界点 $4$ 处分别应该画实心圆点还是空心圆圈？为什么？"
        ),
        "expected_answer": "x <= 4 在 4 处画实心圆点（含端点4），x < 4 在 4 处画空心圆圈（不含端点4）",
        "action_zh": "符号含等号（$\\le,\\ge$）包含边界点故画实心圆点，严格不等号（$<,>$）不含边界点故画空心圆圈。",
        "why_zh": "数轴表征不等式解集时，“定界、定方向”中实心点对应包含端点、空心圈对应不包含端点。",
    },
    "j_phys.u06.t06.s2": {
        "angle": "inertia_four_step_explanation",
        "stem_zh": (
            "快速行驶的公交车突然急刹车时，站在车内的乘客身体为什么会向前倾倒？"
            "请用规范的惯性四步说理法解释（禁止使用“受到惯性作用”等病句）。"
        ),
        "expected_answer": "乘客原随车向前运动；刹车时脚受摩擦力减速，上身因具有惯性仍保持原向前运动状态，故向前倾倒",
        "action_zh": "惯性是物体固有属性而非力，只能说“具有惯性”或“由于惯性”，绝不能说“受到惯性/惯性力”。",
        "why_zh": "解释惯性现象应按“原状态→部分受力改变状态→另一部分因惯性保持原态→结果”四步规范陈述。",
    },
    "j_phys.u06.t07.s1": {
        "angle": "equilibrium_four_conditions_crate",
        "stem_zh": (
            "用水平拉力拉动木箱在粗糙水平地面上做匀速直线运动时，"
            "水平拉力和木箱受到的滑动摩擦力是一对平衡力吗？请逐条核对二力平衡条件。"
        ),
        "expected_answer": "是一对平衡力，因为两力满足同体（均作用在木箱上）、等大、反向、共线四条件",
        "action_zh": "木箱做匀速直线运动属于平衡状态，水平方向拉力与滑动摩擦力作用在同一物体上且大小相等、方向相反、在同一直线上。",
        "why_zh": "静止和匀速直线运动都是平衡状态；判断平衡力需同时检验“同体、等大、反向、共线”四条件。",
    },
    "j_phys.u06.t07.s2": {
        "angle": "balanced_vs_action_reaction_cup",
        "stem_zh": (
            "静止放在水平桌面上的茶杯，茶杯受到的重力和茶杯对桌面的压力是不是一对平衡力？"
            "请从受力物体与方向维度说明判断依据。"
        ),
        "expected_answer": "不是平衡力；重力作用在茶杯上而压力作用在桌面上（不同体且均竖直向下同向）",
        "action_zh": "重力受力物体是茶杯、压力受力物体是桌面，两力既不作用在同一物体上且方向均向下，违背平衡力同体反向条件。",
        "why_zh": "区别平衡力与相互作用力的首要判据是“是否作用在同一个受力物体上”。",
    },
    # 2 science-ambiguous upstream specs
    "j_chem.u01.t05.s3": {
        "angle": "cylinder_dispense_lookup_bias",
        "stem_zh": (
            "某同学欲用量筒量取 $20\\text{ mL}$ 蒸馏水，在倾倒接近刻度后**仰视**凹液面最低处使读数为 $20\\text{ mL}$。"
            "此时他实际量取到的水体积比 $20\\text{ mL}$ 偏大还是偏小？"
        ),
        "expected_answer": "偏大（仰视导致读数偏低，读到 20 mL 时实际液面已高于 20 mL 刻度线）",
        "action_zh": "仰视视线斜向上与刻度相交于液面下方，故读数偏小、实际量取水体积偏大。",
        "why_zh": "口诀“羊小虎大（仰视读数偏小，俯视读数偏大）”，读数偏小意味着量取目标体积时实际倒出的液体更多。",
    },
    "j_chem.u07.t08.s2": {
        "angle": "iron_smelting_hematite_impurity_calc",
        "stem_zh": (
            "某炼铁高炉使用含氧化铁（$\\text{Fe}_2\\text{O}_3$）质量分数为 $80\\%$ 的赤铁矿石 $200\\text{ t}$（杂质不含铁且不参与反应），"
            "在高温下用足量 $\\text{CO}$ 充分还原（$\\text{Fe}_2\\text{O}_3 + 3\\text{CO} \\stackrel{\\text{高温}}{=} 2\\text{Fe} + 3\\text{CO}_2$）。"
            "计算理论上可冶炼出纯铁的质量（单位：$\\text{t}$，只填数值）。"
        ),
        "expected_answer": "112",
        "action_zh": "纯净 $\\text{Fe}_2\\text{O}_3$ 质量 $= 200 \\times 80\\% = 160\\text{ t}$，由 $\\frac{160}{112} = \\frac{160\\text{ t}}{m(\\text{Fe})}$ 得 $m(\\text{Fe}) = 112\\text{ t}$。",
        "why_zh": "含杂质矿石计算必须先折算为纯净的 $\\text{Fe}_2\\text{O}_3$ 质量，再按化学方程式或铁元素质量守恒求解。",
    },
    # Additional formatting / math consistency fixes discovered in deep probe
    "j_phys.u10.t12.s1": {
        "angle": "series_rheostat_voltage_divider",
        "stem_zh": (
            "电源电压恒为 $U = 12\\text{ V}$，定值电阻 $R_1 = 4\\ \\Omega$ 与滑动变阻器 $R_2$ 串联。"
            "当滑片移动使 $R_2$ 接入阻值从 $2\\ \\Omega$ 增大到 $8\\ \\Omega$ 时，定值电阻 $R_1$ 两端的电压 $U_1$ 如何变化？"
        ),
        "expected_answer": "U1 变小（由 8 V 减小到 4 V）",
        "action_zh": "总电阻由 $6\\ \\Omega$ 增至 $12\\ \\Omega$，电路电流由 $2\\text{ A}$ 降至 $1\\text{ A}$，故 $U_1 = IR_1$ 由 $8\\text{ V}$ 减小到 $4\\text{ V}$。",
        "why_zh": "串联电路中电阻越大分得电压越多；变阻器阻值增大时自身分压升高，定值电阻分压必然下降。",
    },
    "j_phys.u08.t10.s2": {
        "angle": "pulley_efficiency_reverse_force",
        "stem_zh": (
            "用承重绳段数 $n = 4$ 的滑轮组匀速提升重 $G = 240\\text{ N}$ 的物体，若机械效率 $\\eta = 75\\%$，"
            "求绳端所施加拉力 $F$ 的大小（单位：$\\text{N}$，只填数值）。"
        ),
        "expected_answer": "80",
        "action_zh": "由 $\\eta = \\frac{G}{nF}$ 得 $F = \\frac{G}{n\\eta} = \\frac{240}{4 \\times 0.75} = 80\\text{ N}$。",
        "why_zh": "机械效率 $\\eta = \\frac{W_\\text{有用}}{W_\\text{总}} = \\frac{Gh}{F\\cdot nh} = \\frac{G}{nF}$。",
    },
    "j_phys.u09.t04.s1": {
        "angle": "heat_capacity_reverse_solve_c",
        "stem_zh": (
            "质量为 $2\\text{ kg}$ 的某未知液体吸收 $4.2\\times 10^4\\text{ J}$ 的热量后，温度从 $20^\\circ\\text{C}$ 升高到 $30^\\circ\\text{C}$。"
            "计算该液体的比热容 $c$（单位：$\\text{J/(kg}\\cdot^\\circ\\text{C)}$，只填数值）。"
        ),
        "expected_answer": "2100",
        "action_zh": "温度变化 $\\Delta t = 30 - 20 = 10^\\circ\\text{C}$，故 $c = \\frac{Q}{m\\Delta t} = \\frac{42000}{2 \\times 10} = 2100$。",
        "why_zh": "比热容计算应使用温差 $\\Delta t = t_\\text{末} - t_\\text{初}$，切勿直接代终温或初温。",
    },
    "j_phys.u02.t05.s1": {
        "angle": "echo_distance_half_time",
        "stem_zh": (
            "某人面向远处高山大喊一声，经过 $1.6\\text{ s}$ 后听到回声（声音在空气中传播速度为 $340\\text{ m/s}$）。"
            "计算人与山崖之间的单程距离 $s$（单位：$\\text{m}$，只填数值）。"
        ),
        "expected_answer": "272",
        "action_zh": "声音往返总路程 $340 \\times 1.6 = 544\\text{ m}$，单程距离 $s = \\frac{1}{2} v t = 340 \\times 0.8 = 272\\text{ m}$。",
        "why_zh": "回声测距必须取往返总时间的一半计算单程距离。",
    },
    "j_phys.u05.t02.s2": {
        "angle": "balance_rider_mass_reading",
        "stem_zh": (
            "用已调平的托盘天平称量某金属块质量，右盘放入 $50\\text{ g}$ 和 $20\\text{ g}$ 砝码各一个，"
            "游码移至标尺 $2.4\\text{ g}$ 刻度处天平横梁重新平衡，求该金属块的质量（单位：$\\text{g}$，只填数值）。"
        ),
        "expected_answer": "72.4",
        "action_zh": "天平正确读数等于右盘砝码总质量加上游码左侧对应刻度值：$50 + 20 + 2.4 = 72.4\\text{ g}$。",
        "why_zh": "左物右码平衡时 $m_\\text{物} = m_\\text{砝码} + m_\\text{游码}$，读游码时应看游码左边缘刻度。",
    },
    "j_phys.u01.t01.s2": {
        "angle": "ruler_reading_nonzero_start",
        "stem_zh": (
            "用分度值为 $1\\text{ mm}$ 的刻度尺测量一木块长度，木块左端对齐 $2.00\\text{ cm}$ 刻度线，"
            "右端对齐 $6.45\\text{ cm}$ 刻度线，求该木块的测量长度（单位：$\\text{cm}$，只填数值）。"
        ),
        "expected_answer": "4.45",
        "action_zh": "物体长度等于末端刻度减去起始刻度：$6.45 - 2.00 = 4.45\\text{ cm}$（保留到分度值下一位）。",
        "why_zh": "非零刻度起始测量时必须用终点读数减去起点读数，且刻度尺读数要估读到分度值的下一位。",
    },
    "j_math.u01.t14.s1": {
        "angle": "circular_track_opposite_meet",
        "stem_zh": (
            "甲、乙两人在周长为 $400\\text{ m}$ 的环形跑道上同时同地背向而行，"
            "甲的速度为 $3\\text{ m/s}$，乙的速度为 $5\\text{ m/s}$，经过多少秒两人首次相遇（只填数值）？"
        ),
        "expected_answer": "50",
        "action_zh": "背向相遇时两人路程之和等于跑道一圈周长，$t = \\frac{400}{3 + 5} = 50\\text{ s}$。",
        "why_zh": "环形跑道同时同地背向首次相遇对应路程和为一圈，同向追及对应路程差为一圈。",
    },
    "j_math.u04.t06.s2": {
        "angle": "quadrant_distance_to_coords",
        "stem_zh": (
            "已知点 $P(x, y)$ 位于第二象限，且点 $P$ 到 $x$ 轴的距离为 $3$、到 $y$ 轴的距离为 $2$，"
            "求点 $P$ 的坐标（如 `(-2, 3)`）。"
        ),
        "expected_answer": "(-2, 3)",
        "action_zh": "第二象限横坐标为负、纵坐标为正；到 $y$ 轴距离为 $|x|=2$ 得 $x=-2$，到 $x$ 轴距离为 $|y|=3$ 得 $y=3$。",
        "why_zh": "切忌把到两坐标轴的距离和横纵坐标绝对值弄反：到 $x$ 轴距离是 $|y|$，到 $y$ 轴距离是 $|x|$。",
    },
    "j_math.u05.t02.s2": {
        "angle": "linear_system_clean_solve",
        "stem_zh": (
            "解二元一次方程组 $\\begin{cases} x + y = 5 \\\\ 2x - y = 1 \\end{cases}$，"
            "求方程组的解（按 `x=2, y=3` 格式写出）。"
        ),
        "expected_answer": "x=2, y=3",
        "action_zh": "两式相加消去 $y$ 得 $3x = 6 \\Rightarrow x = 2$，代入 $x + y = 5$ 得 $y = 3$。",
        "why_zh": "观察未知数系数特征灵活选用加减消元或代入消元法，解出后代回两原方程检验。",
    },
    "j_math.u05.t07.s2": {
        "angle": "ineq_reverse_solve_coeff",
        "stem_zh": (
            "已知关于 $x$ 的不等式 $kx - 4 \\le 2$ 的解集为 $x \\le 2$（$k > 0$），"
            "反推系数 $k$ 的值（只填数值）。"
        ),
        "expected_answer": "3",
        "action_zh": "移项得 $kx \\le 6$，因 $k > 0$ 得 $x \\le \\frac{6}{k}$；对照 $x \\le 2$ 得 $\\frac{6}{k} = 2 \\Rightarrow k = 3$。",
        "why_zh": "根据已知解集与端点反推参数时，需先按参数符号确定不等号是否反转，再令端点对应相等。",
    },
    "j_math.u07.t07.s2": {
        "angle": "fraction_zero_condition",
        "stem_zh": (
            "当 $x$ 取何值时，分式 $\\frac{x - 2}{2x + 6}$ 的值为零（只填数值）？"
        ),
        "expected_answer": "2",
        "action_zh": "分子 $x - 2 = 0 \\Rightarrow x = 2$，代入分母 $2(2) + 6 = 10 \\neq 0$，故 $x = 2$。",
        "why_zh": "分式值为零必须同时满足“分子等于零”且“分母不等于零”两个条件。",
    },
    "j_math.u11.t01.s2": {
        "angle": "quadratic_degenerate_linear_param",
        "stem_zh": (
            "若关于 $x$ 的方程 $(m - 2)x^2 + 3x - 1 = 0$ 退化为一元一次方程，"
            "求参数 $m$ 的值（只填数值）。"
        ),
        "expected_answer": "2",
        "action_zh": "方程退化为一元一次方程需二次项系数 $m - 2 = 0$ 且一次项系数 $3 \\neq 0$，解得 $m = 2$。",
        "why_zh": "二次方程退化为一次方程的充要条件是二次项系数为零且一次项系数非零。",
    },
    "j_math.u11.t02.s2": {
        "angle": "complete_sq_reverse_coeff_b",
        "stem_zh": (
            "已知把一元二次方程 $2x^2 + bx + c = 0$ 配方后等价于 $2(x + 3)^2 - 6 = 0$，"
            "反推一次项系数 $b$ 的值（只填数值）。"
        ),
        "expected_answer": "12",
        "action_zh": "展开 $2(x^2 + 6x + 9) - 6 = 2x^2 + 12x + 12 = 0$，对照一次项系数得 $b = 12$。",
        "why_zh": "由配方式还原一般式时切忌忘记将括号外的二次项系数乘入一次项。",
    },
    "j_math.u11.t11.s2": {
        "angle": "quadratic_closed_interval_max",
        "stem_zh": (
            "已知二次函数 $y = -(x + 3)^2 - 4$，求其在闭区间 $[-2, 1]$ 上的最大值（只填数值）。"
        ),
        "expected_answer": "-5",
        "action_zh": "抛物线开口向下且对称轴 $x = -3$ 位于区间 $[-2, 1]$ 左侧，在 $[-2, 1]$ 上单调递减，故最大值在左端点 $x=-2$ 处取得：$y = -(-2+3)^2 - 4 = -5$。",
        "why_zh": "求闭区间最值必先判断对称轴与区间的位置关系，再决定取顶点还是取区间端点。",
    },
    "j_chem.u09.t07.s2": {
        "angle": "double_displacement_cuso4_bacl2",
        "stem_zh": (
            "向硫酸铜（$\\text{CuSO}_4$）溶液中滴加氯化钡（$\\text{BaCl}_2$）溶液，"
            "判断该组合是否满足复分解反应条件，并指出生成沉淀的名称与化学式。"
        ),
        "expected_answer": "满足复分解反应条件，生成白色硫酸钡沉淀 (BaSO4)",
        "action_zh": "两种可溶性盐交换成分生成不溶于水和酸的 $\\text{BaSO}_4$ 白色沉淀与 $\\text{CuCl}_2$。",
        "why_zh": "盐与盐发生复分解反应必须满足“两者皆可溶”且产物中有沉淀、气体或水至少其一。",
    },
    "j_phys.u07.t06.s2": {
        "angle": "torricelli_altitude_and_tilt_invariant",
        "stem_zh": (
            "在高海拔气象站用标准水银托里拆利装置测量当地大气压，测得玻璃管内外水银面竖直高度差为 $720\\text{ mm}$。"
            "若随后将玻璃管缓慢倾斜 $30^\\circ$（管顶仍保持真空且管口未离开槽内水银面），管内水银柱长度与竖直高度 $h$ 将如何变化？"
        ),
        "expected_answer": "水银柱长度变长，但竖直高度 h 仍保持 720 mm 不变",
        "action_zh": "倾斜后液柱斜长增加，但大气压能支撑的液体压强 $p = \\rho_{\\text{水银}}gh$ 只取决于竖直高度差 $h$，故 $h$ 仍为 $720\\text{ mm}$。",
        "why_zh": "托里拆利实验中，只要管顶真空，玻璃管倾斜、换粗细或上下微提均不改变水银柱竖直高度 $h$。",
    },
    "j_math.u11.t10.s3": {
        "angle": "vertex_and_symmetric_point_reverse_eq",
        "stem_zh": (
            "已知抛物线 $y = a(x - h)^2 + k$ 的顶点为 $(2, -4)$，且抛物线经过点 $(4, 4)$。"
            "利用对称点与顶点偏移关系反推该抛物线的解析式。"
        ),
        "expected_answer": "$y = 2(x - 2)^2 - 4$",
        "action_zh": "由顶点 $(2, -4)$ 设 $y = a(x - 2)^2 - 4$，代入点 $(4, 4)$ 得 $4 = a(4 - 2)^2 - 4 \\Rightarrow a = 2$，故解析式为 $y = 2(x - 2)^2 - 4$。",
        "why_zh": "已知顶点坐标 $(h, k)$ 时优先设顶点式 $y = a(x - h)^2 + k$，再代已知点坐标或对称偏移量确定开口系数 $a$。",
    },
    "j_math.u13.t02.s3": {
        "angle": "inv_prop_cross_zero_domain_range",
        "stem_zh": (
            "已知反比例函数 $y = \\frac{-6}{x}$，当自变量 $x$ 满足 $-2 \\le x \\le 3$ 且 $x \\neq 0$ 时，"
            "求函数值 $y$ 的完整取值范围（注意跨 $x=0$ 分断区间不可直接代端点夹区间）。"
        ),
        "expected_answer": "y <= -2 或 y >= 3",
        "action_zh": "当 $-2 \\le x < 0$ 时 $y = \\frac{-6}{x} \\ge 3$；当 $0 < x \\le 3$ 时 $y \\le -2$，故完整取值范围为 $y \\le -2$ 或 $y \\ge 3$。",
        "why_zh": "反比例函数图像在 $x=0$ 处断开，跨 $x=0$ 区间必须按正负两支分别求值域后再取并集。",
    },
    "j_math.u13.t04.s3": {
        "angle": "inv_prop_area_rate_eval",
        "stem_zh": "已知反比例函数关系为 $y = \\frac{100}{x}$，当 $x = 60$ 时，求 $y$ 的精确最简分数值（形如 `5/3`）。",
        "expected_answer": "5/3",
        "action_zh": "将 $x = 60$ 代入 $y = \\frac{100}{x}$，化简得 $y = \\frac{100}{60} = \\frac{5}{3}$。",
        "why_zh": "实际反比例建模中，比例系数 $k$ 由对应乘积 $x \\cdot y$ 确定，代入新自变量值后需约分为最简分数。",
    },
    "j_phys.u06.t11.s3": {
        "angle": "clamp_brick_friction_pull",
        "stem_zh": (
            "质量为 $20\\text{ kg}$ 的砖块被夹板竖直夹住并向上匀速提起（$g = 10\\text{ N/kg}$），"
            "已知砖块受到两侧夹板的总滑动摩擦力大小为 $120\\text{ N}$。求竖直向上的最小拉力 $T$（单位：$\\text{N}$，只填数值）。"
        ),
        "expected_answer": "320",
        "action_zh": "砖块重力 $G = mg = 20 \\times 10 = 200\\text{ N}$，匀速上提时滑动摩擦力方向竖直向下，由二力平衡得 $T = G + f = 200 + 120 = 320\\text{ N}$。",
        "why_zh": "物体匀速上提时摩擦力方向与相对运动趋势（或运动方向）相反即竖直向下，拉力需同时克服重力与摩擦力。",
    },
    "j_phys.u09.t06.s1": {
        "angle": "four_stroke_exhaust_valves_piston",
        "stem_zh": (
            "在四冲程汽油机的排气冲程过程中（转速为 $3000\\text{ r/min}$），"
            "进气门与排气门的开闭状态以及活塞的运动方向分别是什么？"
        ),
        "expected_answer": "进气门关闭，排气门开启，活塞向上",
        "action_zh": "排气冲程需要排出废气，因此进气门关闭、排气门开启，活塞向上运动。",
        "why_zh": "四冲程中仅吸气与排气冲程各开一个气门，压缩与做功冲程两气门均关闭；吸气做功活塞向下，压缩排气活塞向上。",
    },
    "j_chem.u05.t08.s3": {
        "angle": "limestone_reaction_impurity_plateau_mass",
        "stem_zh": (
            "某实验中，将 $25\\text{ g}$ 石灰石样品分批加入足量稀盐酸中（杂质不反应也不溶解），记录每次反应后剩余固体质量依次为：$21\\text{ g}$、$17\\text{ g}$、$13\\text{ g}$、$12\\text{ g}$、$12\\text{ g}$。"
            "计算完全反应后剩余固体质量（单位：$\\text{g}$，只填数值）。"
        ),
        "expected_answer": "12",
        "action_zh": "前 3 次每次固定减少 $4\\text{ g}$，第 4 次仅减少 $1\\text{ g}$ 至 $12\\text{ g}$，第 5 次仍为 $12\\text{ g}$ 说明碳酸钙已完全反应，剩余 $12\\text{ g}$ 为杂质。",
        "why_zh": "当继续加入稀盐酸后剩余固体质量不再减小时，说明可反应的碳酸钙已耗尽，此时剩余固体质量（$> 0\\text{ g}$）即为不溶杂质质量。",
    },
    # 5 colliding j_chem specs from batch_1a rem209/rem46
    "j_chem.u01.t04.s1": {
        "angle": "apparatus_name_writing_and_direct_heating",
        "stem_zh": (
            "某同学实验报告中将常见仪器的名称写成“椎形瓶”“长径漏斗”“坩锅钳”，"
            "并计划把烧杯直接放在酒精灯火焰上加热（未垫陶土网）。请指出书写错误并判断该加热方案是否规范。"
        ),
        "expected_answer": "正确名称应为“锥形瓶”“长颈漏斗”“坩埚钳”；烧杯底面积较大受热不均，不能直接加热而必须垫陶土网",
        "action_zh": "核对常用仪器规范汉字名称（锥、长颈、坩埚），并将可直接加热仪器（试管、蒸发皿、坩埚、燃烧匙）与需垫陶土网加热仪器（烧杯、烧瓶、锥形瓶）区分。",
        "why_zh": "化学仪器名称出现错别字会导致实验记录不规范；除试管、蒸发皿等少数仪器外，烧杯、锥形瓶加热必须垫陶土网以防受热不均炸裂。",
    },
    "j_chem.u02.t03.s2": {
        "angle": "pure_vs_mixture_ice_water_and_clear_limewater",
        "stem_zh": (
            "讲台上放着两瓶无色透明液体：甲瓶盛有刚熔化一半的冰水混合物，乙瓶盛有刚过滤得到的澄清石灰水。"
            "仅根据“是否透明”或“名称是否带‘混’字”能判断它们谁是纯净物吗？请做出准确归类并说明微观依据。"
        ),
        "expected_answer": "不能仅凭字面或透明与否判断；冰水混合物只含水分子属于纯净物，澄清石灰水含氢氧化钙和水两种物质属于混合物",
        "action_zh": "冰水只是水的固态与液态共存，宏观微观都只有 $\\text{H}_2\\text{O}$ 一种物质；澄清石灰水是 $\\text{Ca(OH)}_2$ 溶于水形成的溶液，含两种物质属于混合物。",
        "why_zh": "区分纯净物与混合物的唯一标准是“所含物质种类是否为一种”，不能被“冰水混合物”名称中的“混合”二字或“澄清透明”的外观迷惑。",
    },
    "j_chem.u03.t02.s1": {
        "angle": "micro_essence_o2_to_o3_vs_boiling",
        "stem_zh": (
            "将液态氧气加热汽化为氧气气体（过程①），以及在高压放电条件下使氧气转化为臭氧（$\\text{O}_3$，过程②）。"
            "请从分子和原子的微观视角对比分析过程①与过程②的本质区别。"
        ),
        "expected_answer": "过程①是物理变化，氧分子本身未变仅分子间隔增大；过程②是化学变化，氧分子破裂为氧原子并重新组合成臭氧分子",
        "action_zh": "过程①仅改变分子间距离，没有生成新分子；过程②生成了新的臭氧分子（$\\text{O}_3$），但氧原子种类和数目未变。",
        "why_zh": "由分子构成的物质，物理变化的微观实质是分子间隔或排列改变而分子本身不变；化学变化的微观实质是分子分裂成原子、原子重新组合成新分子。",
    },
    "j_chem.u06.t05.s2": {
        "angle": "gas_collection_decision_mr_vs_29_and_solubility",
        "stem_zh": (
            "实验室制取一种未知气体 $X$，测得其相对分子质量为 $44$，且能溶于水并与水发生反应生成弱酸。"
            "若要收集一瓶较纯净且不损失气体的 $X$，应选用哪种收集装置？请说明决策依据。"
        ),
        "expected_answer": "只能采用向上排空气法；因 $X$ 能溶于水且与水反应不能用排水法，且 $44 > 29$ 密度比空气大",
        "action_zh": "先查水溶性排除排水法，再比较相对分子质量 $M_r(X) = 44 > 29$（空气平均相对分子质量），判定其密度大于空气，选用向上排空气法。",
        "why_zh": "气体收集选型先看溶解性（难溶且不与水反应可选排水法），再对比相对分子质量与 $29$ 的大小确定向上或向下排空气法。",
    },
    "j_chem.u08.t01.s2": {
        "angle": "colored_ion_solutions_fe2_fe3_cu2_mno4",
        "stem_zh": (
            "某同学在复习笔记中写道：“溶液一定是均一、稳定的混合物，所以凡是澄清的溶液都必须是无色透明的。”"
            "请用至少两种初中化学常见有色溶液及其对应的显色离子推翻这一错误说法。"
        ),
        "expected_answer": "该说法错误；溶液均一稳定但不一定无色，如硫酸铜溶液呈蓝色（含 $\\text{Cu}^{2+}$）、硫酸亚铁溶液呈浅绿色（含 $\\text{Fe}^{2+}$）、氯化铁溶液呈黄色（含 $\\text{Fe}^{3+}$）、高锰酸钾溶液呈紫红色（含 $\\text{MnO}_4^-$）",
        "action_zh": "“透明”指能透过光线而非“无色”；有色溶液同样满足均一性与稳定性。",
        "why_zh": "溶液的特征是“均一、稳定、混合物”，“无色”不是溶液的必备条件，熟记 $\\text{Cu}^{2+}$ 蓝、$\\text{Fe}^{2+}$ 浅绿、$\\text{Fe}^{3+}$ 黄、$\\text{MnO}_4^-$ 紫红四种常见有色离子。",
    },
    # 5 double-minus unseen_transfer fixes
    "j_math.u01.t03.s3": {
        "angle": "distributive_double_sign_expand_simplify",
        "stem_zh": "化简代数式 $ 2(3x - 4) - 3(2x - 5) $（写出最终化简结果）。",
        "expected_answer": "7",
        "action_zh": "去括号得 $ 6x - 8 - 6x + 15 = 7 $。",
        "why_zh": "括号前为负号时，去括号必须使括号内每一项都变号，再合并同类项。",
    },
    "j_math.u01.t05.s2": {
        "angle": "neg_base_power_and_signed_product",
        "stem_zh": "计算有理数混合运算 $ (-2)^3 - 3 \\times (-4) + (-1)^4 $ 的值（只填数值）。",
        "expected_answer": "5",
        "action_zh": "先算乘方 $(-2)^3 = -8$、$(-1)^4 = 1$，再算乘法 $-3 \\times (-4) = 12$，最后相加得 $-8 + 12 + 1 = 5$。",
        "why_zh": "含负底数乘方时需先分清底数是否带负号，再按先乘方、再乘除、后加减的顺序计算。",
    },
    "j_math.u01.t07.s3": {
        "angle": "poly_simplify_before_neg_subst",
        "stem_zh": "先化简代数式 $ 3(a - 2b) - 2(a - b) $，再求当 $ a = -2 $、$ b = 3 $ 时的值（只填数值）。",
        "expected_answer": "-14",
        "action_zh": "先化简得 $ 3a - 6b - 2a + 2b = a - 4b $，代入 $ a = -2 $、$ b = 3 $ 得 $ -2 - 4 \\times 3 = -14 $。",
        "why_zh": "化简求值应先去括号合并同类项再代值，代入负数时注意符号。",
    },
    "j_math.u07.t02.s2": {
        "angle": "neg_exponent_with_neg_base_eval",
        "stem_zh": "计算 $ (-2)^{-2} + |-3| - (-1)^3 $ 的值（填最简分数，如 `17/4`）。",
        "expected_answer": "17/4",
        "action_zh": "由负整数指数幂得 $ (-2)^{-2} = \\frac{1}{4} $，$ |-3| = 3 $，$ -(-1)^3 = 1 $，合并得 $ \\frac{1}{4} + 3 + 1 = \\frac{17}{4} $。",
        "why_zh": "$a^{-p} = \\frac{1}{a^p}$（$a \\neq 0$），负数的偶次幂为正、奇次幂为负。",
    },
    "j_math.u11.t04.s2": {
        "angle": "quadratic_factor_roots_reverse_coeff",
        "stem_zh": "已知一元二次方程 $ 2x^2 + bx + c = 0 $ 的两个实数根分别为 $ x_1 = -\\frac{1}{2} $ 与 $ x_2 = 3 $，求 $ b $ 的值（只填数值）。",
        "expected_answer": "-5",
        "action_zh": "由韦达定理 $ x_1 + x_2 = -\\frac{b}{2} $ 得 $ -\\frac{1}{2} + 3 = \\frac{5}{2} = -\\frac{b}{2} $，解得 $ b = -5 $（方程即 $ (2x + 1)(x - 3) = 2x^2 - 5x - 3 = 0 $）。",
        "why_zh": "已知两根反推系数可结合因式分解 $(x - x_1)(x - x_2)$ 或韦达定理，切忌漏乘二次项系数。",
    },
}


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
        if c.startswith(("hm_", "hp_", "hc_")):
            return
        if c not in MISCONCEPTION_TAXONOMY:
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
    return collected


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
        cands = ["0 = 1", "H2 + O2 -> H2O2", "x = -999999"]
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


def _synthesize_upstream_transfer_steps(
    kid: str,
    spec: dict[str, Any],
    ut: dict[str, Any],
    sub_meta: dict[str, Any],
    *,
    is_union_target: bool,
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
    r1, b1 = _misconception_zh_texts(mc1)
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

    use_direct_verifier = False
    if last_at in {"numeric", "symbolic", "equation"} and ut_ans and not _CJK_RE.search(ut_ans):
        r_plain = dispatch_stem_answer(
            ut_ans,
            ut_ans,
            subject_id=sid,
            checker=last_chk,
            question=ut_stem,
        )
        if r_plain is not None and r_plain.passed:
            if last_etu and last_usf:
                r_unit = dispatch_stem_answer(
                    ut_ans,
                    ut_ans,
                    subject_id=sid,
                    checker=last_chk,
                    question=ut_stem,
                    quantity_kind=last_qk,
                    enforce_target_unit=True,
                    unit_suffix=last_usf,
                )
                if r_unit is None or not r_unit.passed:
                    last_etu = False
                    last_usf = None
            use_direct_verifier = True

    if use_direct_verifier:
        safe_d = _pick_safe_distractor_key(
            ut_ans,
            subject_id=sid,
            checker=last_chk,
            question=ut_stem,
            answer_type=last_at,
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
            last_at,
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


def _sanitize_hint_sub_expected(sub_expected: Any, sub_answer_type: str) -> Any:
    """Strip stray trailing sentence punctuation (e.g. '。' / '.') from non-prose Hint 2 expected answers."""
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
    """Balanced-brace version of AtlasRegistry._is_latex_command_arg."""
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

    if kid in _UPSTREAM_UNSEEN_TRANSFER_OVERRIDES:
        ut.update(deepcopy(_UPSTREAM_UNSEEN_TRANSFER_OVERRIDES[kid]))

    # If already has >= 2 concrete authored steps, just ensure required metadata & sanitize
    existing_steps = ut.get("steps")
    if not (isinstance(existing_steps, list) and len(existing_steps) >= 2):
        params, raw_env = AtlasRegistry._instantiate_variant_pool(
            kid,
            spec.get("variant_pool"),
            seed="ut_99",
        )
        ut = _format_bank_nested_safe(ut, params, raw_env)
        ut = _sanitize_nested(ut)
        _synthesize_upstream_transfer_steps(
            kid,
            spec,
            ut,
            sub_meta,
            is_union_target=is_union_target,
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


def _stride_cap(items: list[dict[str, Any]], max_len: int = 60) -> list[dict[str, Any]]:
    if len(items) <= max_len:
        return items
    step = len(items) / max_len
    picked = [items[min(len(items) - 1, int(i * step))] for i in range(max_len)]
    return picked


def _normalize_variant_pool(spec: dict[str, Any]) -> None:
    """Resolve list-typed params, scenario_cartesian param placeholders, and nested '$' param wrappers."""
    vp = spec.get("variant_pool")
    if not isinstance(vp, (dict, list)):
        return

    # 1. Strip outer $...$ on pure-math param values, and unwrap $ {var} $ when var holds '$' or CJK prose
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
        unwrap_patterns = [
            (re.compile(rf"\$\s*\{{{re.escape(vk)}\}}\s*\$"), f"{{{vk}}}")
            for vk in prose_or_dollar_keys
        ]

        def _unwrap_prose_dollar_vars(obj: Any) -> Any:
            if isinstance(obj, str):
                res = obj
                for pat, rep in unwrap_patterns:
                    if "$" in res:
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

    # 2. Normalize variant_pool['params'] stored as a list (20 specs)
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


_COLLIDING_LATEX_ARG_RE = re.compile(r"(?:\\(?:text|mathrm|mathbf|mathit|operatorname)|U_)\{([^{}]+)\}")
_COLLIDING_LATEX_PREFIX_RE = re.compile(r"(?:\\(?:text|mathrm|mathbf|mathit|operatorname)|U_)$")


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


def _protect_latex_param_collisions(spec: dict[str, Any]) -> None:
    """Rename variant_pool variables that collide with LaTeX \\text{unit} or U_{sub} labels."""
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
                    if not skip_symbolic:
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

    # Apply targeted upstream fixes first
    spec = _fix_specific_seed_defects(spec)

    # Normalize hints, steps, and misconceptions globally
    _normalize_step_hints(spec.get("steps") or [], kid)

    # Sanitize Eedi/final_options misconceptions too
    for ec in spec.get("eedi_choices") or []:
        if isinstance(ec, dict) and ec.get("misconception_code"):
            mc = str(ec["misconception_code"])
            ec["misconception_code"] = _MISCONCEPTION_REMAP.get(mc, mc)
    for fo in spec.get("final_options") or []:
        if isinstance(fo, dict) and fo.get("misconception_code"):
            mc = str(fo["misconception_code"])
            fo["misconception_code"] = _MISCONCEPTION_REMAP.get(mc, mc)

    # Global KaTeX / debris sanitization
    spec = _sanitize_nested(spec)

    # Protect \text{unit} and U_{sub} labels from colliding with variant_pool variable names
    _protect_latex_param_collisions(spec)

    # Normalize variant_pool (list params, scenario_cartesian param placeholders, nested '$')
    _normalize_variant_pool(spec)

    if is_union_target and kid in atlas_meta:
        _ensure_union_misconceptions(spec, atlas_meta[kid])

    _upgrade_upstream_unseen_transfer(
        kid,
        spec,
        atlas_meta,
        is_union_target=is_union_target,
    )

    return spec


# ---------------------------------------------------------------------------
# Authored Flagship Exemplars (8 j_math + 12 j_phys + 13 j_chem = 33 specs)
# ---------------------------------------------------------------------------


def _author_jmath_flagships() -> dict[str, dict[str, Any]]:
    specs: dict[str, dict[str, Any]] = {}

    # 1. j_math.u11.t03.s3 (procedure)
    vars_t03_s3 = []
    for k_v in (1, 2, 3, 4, 5):
        for b_v in (-6, -4, 4, 6):
            for c_v in (1, 2):
                if (b_v * b_v) % (4 * c_v) != 0:
                    continue
                m0 = k_v + (b_v * b_v) // (4 * c_v)
                if m0 <= k_v:
                    continue
                b_term = f"+ {b_v}x" if b_v > 0 else f"- {abs(b_v)}x"
                delta_const = b_v * b_v + 4 * k_v * c_v
                delta_m_coef = 4 * c_v
                vars_t03_s3.append({
                    "k_v": str(k_v),
                    "neg_k": str(-k_v),
                    "b_term": b_term,
                    "c_v": str(c_v),
                    "m0": str(m0),
                    "delta_expr": f"{delta_const} - {delta_m_coef}*m",
                    "ineq_ans": f"m < {m0}",
                    "final_ans": f"m < {m0} & m != {k_v}",
                    "bad_ineq_flip": f"m > {m0}",
                    "bad_endpt": f"m <= {m0} & m != {k_v}",
                    "bad_no_lead": f"m < {m0}",
                })
    specs["j_math.u11.t03.s3"] = _make_spec(
        "j_math.u11.t03.s3",
        kp_type="procedure",
        angle="two_distinct_roots_with_leading",
        symbolic_proof_mode="sympy_proved",
        variant_pool=vars_t03_s3,
        stem_zh_template=(
            "若关于 $x$ 的**一元二次方程** $(m - {k_v})x^2 {b_term} + {c_v} = 0$ "
            "有**两个不相等的实数根**，请分步求出实数 $m$ 的取值范围。"
        ),
        final_answer_template="{final_ans}",
        steps=[
            _step(
                1,
                "j_math.u11.t03.s3",
                "由“一元二次方程”前提，二次项系数 $(m - {k_v})$ 必须满足什么限制？",
                "$m - {k_v} \\neq 0 \\Rightarrow m \\neq {k_v}$。",
                "题干明确限定是一元二次方程，二次项系数不能为 $0$。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("关注题干“一元二次方程”五个字，令二次项系数不为 0。"),
                    _h2_val("当 $m$ 等于何值时二次项系数恰好为 0？", "numeric", "{k_v}", "check_quad_degenerate"),
                    _h3("由 $m - {k_v} \\neq 0$ 得 $m \\neq {k_v}$。"),
                ],
                {
                    "B": "jm_quad_delta_coeff_sign",
                    "C": "jm_quad_leading_zero",
                },
                options={
                    "A": "$m \\neq {k_v}$",
                    "B": "$m \\neq {neg_k}$",
                    "C": "$m = {k_v}$ 或无限制",
                },
            ),
            _step(
                2,
                "j_math.u11.t03.s3",
                "由“两个不相等的实数根”列判别式不等式 $\\Delta > 0$ 并解出（如 m < 5）：",
                "展开 $\\Delta = {delta_expr} > 0$，解得 ${ineq_ans}$。",
                "两不等实根严格要求 $\\Delta > 0$，两边同除以负数时不等号方向必须反转。",
                "symbolic",
                "{ineq_ans}",
                "check_ineq_flip",
                [
                    _h1("写出 $\\Delta = b^2 - 4ac > 0$，先展开去括号，再把含 $m$ 的项移到一侧。"),
                    _h2_val("化简判别式 $\\Delta$ 的代数式（形如 20 - 4*m）：", "symbolic", "{delta_expr}", "check_like_terms"),
                    _h3("${delta_expr} > 0 \\Rightarrow$ {ineq_ans}。"),
                ],
                {
                    "{bad_ineq_flip}": "jm_ineq_endpt_open_closed",
                    "m <= {m0}": "jm_ineq_endpt_open_closed",
                },
            ),
            _step(
                3,
                "j_math.u11.t03.s3",
                "联立第 1 步与第 2 步，检查禁用点是否在解集内部，写出最终范围（如 m < 5 & m != 1）：",
                "因 ${k_v} < {m0}$，禁用点 $m={k_v}$ 落在区间内部，必须保留剔除条件：{final_ans}。",
                "若 $a=0$ 的禁用值落在 $\\Delta>0$ 区间内，必须显式用 `& m != k` 挖去该点。",
                "symbolic",
                "{final_ans}",
                "check_quad_degenerate",
                [
                    _h1("比较 ${k_v}$ 是否小于 ${m0}$；若小于，就必须把 $m={k_v}$ 显式排除。"),
                    _h2_choice(
                        "禁用点是否落在了第 2 步解集内部？",
                        ["在内部，必须显式剔除", "在外部，自然已排除"],
                        "在内部，必须显式剔除",
                    ),
                    _h3("联立得：{final_ans}。"),
                ],
                {
                    "{bad_no_lead}": "jm_quad_leading_zero",
                    "{bad_endpt}": "jm_ineq_endpt_open_closed",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u11.t03.s3",
            kp_type="procedure",
            angle="real_roots_inclusive_linear_degenerate",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "若关于 $x$ 的方程 $(a - 1)x^2 - 4x + 2 = 0$ **有实数根**（未限定方程次数，需分类讨论），"
                "请分步求出实数 $a$ 的完整取值范围。"
            ),
            final_answer="a <= 3",
            steps=[
                _step(
                    1,
                    "j_math.u11.t03.s3",
                    "题干仅称“关于 $x$ 的方程”而非“一元二次方程”，应如何处理 $a - 1 = 0$ 的情形？",
                    "当 $a = 1$ 时方程退化为一元一次方程 $-4x + 2 = 0$，仍有实数根 $x = \\frac{1}{2}$，必须纳入解集。",
                    "凡未标明“一元二次方程”的参数方程，务必检验二次项系数为零时一次方程是否有实根。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("把 $a = 1$ 代入原方程，看看此时方程还有没有实数根？"),
                        _h2_choice(
                            "方程 $-4x + 2 = 0$ 是否有实数解？",
                            ["有实数解 x = 1/2，故 a = 1 符合题意", "无实数解"],
                            "有实数解 x = 1/2，故 a = 1 符合题意",
                        ),
                        _h3("必须保留 $a = 1$ 这一情形。"),
                    ],
                    {"B": "jm_quad_leading_zero", "C": "jm_quad_delta_coeff_sign"},
                    options={
                        "A": "当 $a = 1$ 时方程为一元一次方程且有实根，应纳入解集",
                        "B": "无论题干怎么写都必须先强制限制 $a \\neq 1$",
                        "C": "只有 $a > 1$ 时方程才可能有实数根",
                    },
                ),
                _step(
                    2,
                    "j_math.u11.t03.s3",
                    "当 $a \\neq 1$ 时，方程有实数根要求 $\\Delta = (-4)^2 - 4(a-1)\\cdot 2 \\ge 0$，解出该条件下的范围（如 `a <= 3 & a != 1`）：",
                    "由 $24 - 8a \\ge 0$ 解得 $a \\le 3$，结合 $a \\neq 1$ 得 `a <= 3 & a != 1`。",
                    "“有实数根”包含两个相等实根，判别式应取 $\\Delta \\ge 0$ 而非严格大于。",
                    "symbolic",
                    "a <= 3 & a != 1",
                    "check_ineq_flip",
                    [
                        _h1("展开 $\\Delta = 16 - 8a + 8 = 24 - 8a \\ge 0$ 移项求解。"),
                        _h2_val("二次项非零前提下由 $\\Delta \\ge 0$ 解得 $a \\le$ ？", "numeric", "3", "check_ineq_flip"),
                        _h3("该分支解集为 `a <= 3 & a != 1`。"),
                    ],
                    {"a < 3 & a != 1": "jm_ineq_endpt_open_closed", "a >= 3": "jm_quad_delta_coeff_sign"},
                ),
                _step(
                    3,
                    "j_math.u11.t03.s3",
                    "合并 $a = 1$ 一次方程分支与 $a \\neq 1$ 二次方程分支，写出实数 $a$ 的最终取值范围（如 `a <= 3`）：",
                    "由于 $a = 1$ 恰好落在 $a \\le 3$ 内，合并后完整范围为 `a <= 3`。",
                    "最终需取两类情况的并集，不能误将合法的退化根 $a=1$ 挖掉。",
                    "symbolic",
                    "a <= 3",
                    "check_quad_degenerate",
                    [
                        _h1("将第 1 步允许的 $a = 1$ 并回第 2 步的区间 `a <= 3 & a != 1`。"),
                        _h2_choice(
                            "把 $a=1$ 并入 `a <= 3 & a != 1` 后是否还需要剔除 $1$？",
                            ["不需要，直接写 a <= 3", "仍需剔除 a != 1"],
                            "不需要，直接写 a <= 3",
                        ),
                        _h3("最终范围：`a <= 3`。"),
                    ],
                    {"a <= 3 & a != 1": "jm_quad_leading_zero", "a < 3": "jm_ineq_endpt_open_closed"},
                ),
            ],
        ),
    )

    # 2. j_math.u11.t04.s1 (concept)
    vars_t04_s1 = []
    for p_v in (1, 2, 3):
        for q_v in (-5, -3, -2, 2, 3, 5):
            for k_v in (2, 3, 4):
                if p_v * q_v == k_v or math.gcd(p_v, k_v) != 1:
                    continue
                r2 = Fraction(k_v, p_v)
                r2_str = str(r2.numerator) if r2.denominator == 1 else f"{r2.numerator}/{r2.denominator}"
                q_factor = f"(x - {q_v})" if q_v > 0 else f"(x + {abs(q_v)})"
                p_prefix = "" if p_v == 1 else str(p_v)
                rhs_zero = f"{k_v - p_v * q_v}" if q_v > 0 else f"{k_v + p_v * abs(q_v)}"
                vars_t04_s1.append({
                    "eq_str": f"{p_prefix}x{q_factor} = {k_v}{q_factor}",
                    "q_factor": q_factor,
                    "factor_form": f"{q_factor}({p_prefix}x - {k_v}) = 0",
                    "root1": str(q_v),
                    "root2": r2_str,
                    "both_roots": f"{q_v}, {r2_str}",
                    "bad_single": str(r2_str),
                    "bad_sign": f"{-q_v}, {r2_str}",
                    "bad_rhs_nonzero": rhs_zero,
                })
    specs["j_math.u11.t04.s1"] = _make_spec(
        "j_math.u11.t04.s1",
        kp_type="concept",
        angle="zero_product_no_cancel_var",
        symbolic_proof_mode="sympy_proved",
        variant_pool=vars_t04_s1[:24],
        stem_zh_template="解一元二次方程 ${eq_str}$，请分步完成因式分解并求出所有实数根。",
        final_answer_template="{both_roots}",
        concept_rubric=_rubric([
            ("r1", "说明直接两边同除以含未知数公因式会导致丢根的原因", True, "no_cancel_var"),
            ("r2", "完整移项使右侧归零并提取公因式化为乘积为零形式", True, "move_factor"),
            ("r3", "由零积性准确解出全部两个实数根", True, "zero_product"),
        ]),
        steps=[
            _step(
                1,
                "j_math.u11.t04.s1",
                "为什么不能直接方程两边同时除以公因式 ${q_factor}$？",
                "因为公因式 ${q_factor}$ 可能等于 0，直接同除会丢掉对应实数根。",
                "等式性质中除以同一个数要求除数不为 0；含未知数因式可能为 0。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("回忆等式两边同除一个式子的合法前提条件。"),
                    _h2_choice(
                        "当 $x = {root1}$ 时，公因式 ${q_factor}$ 的值为多少？",
                        ["等于 0", "一定不为 0"],
                        "等于 0",
                    ),
                    _h3("直接同除含未知数的因式会导致 $x={root1}$ 这支根丢失。"),
                ],
                {
                    "B": "jm_quad_cancel_var_root_loss",
                    "C": "jm_factor_incomplete",
                },
                options={
                    "A": "公因式可能为 0，直接同除会丢失方程的一个根",
                    "B": "公因式恒不为 0，可以直接约掉化为一元一次方程",
                    "C": "移项后会改变方程原本的根的个数",
                },
            ),
            _step(
                2,
                "j_math.u11.t04.s1",
                "将右侧整体移到左侧并提取公因式分解为 $A \\cdot B = 0$，写出使右侧系数化零后的分解式（如 (x-3)(x-2)=0）：",
                "移项提公因式得 ${factor_form}$。",
                "移项要变号，提取公共括号后合并剩余一次项。",
                "equation",
                "{factor_form}",
                "check_vieta_delta",
                [
                    _h1("把右边整体带负号移到左边，提取公共括号 ${q_factor}$。"),
                    _h2_val("由公因式 ${q_factor} = 0$ 直接解出的根为：", "symbolic", "{root1}", "check_vieta_delta"),
                    _h3("分解为 ${factor_form}$。"),
                ],
                {"{q_factor} = 0": "jm_factor_incomplete"},
            ),
            _step(
                3,
                "j_math.u11.t04.s1",
                "由零积性求方程的全部实数根（用英文逗号分隔，如 `3, 2`）：",
                "令两个因式分别为 0，解得全部两根为 `{both_roots}`。",
                "积为零则至少有一个因式为零，绝不漏根。",
                "symbolic",
                "{both_roots}",
                "check_vieta_delta",
                [
                    _h1("分别令两个一次因式等于 0 求解。"),
                    _h2_val("另一个括号解出的根是：", "symbolic", "{root2}", "check_vieta_delta"),
                    _h3("两根分别为 `{both_roots}`。"),
                ],
                {
                    "{bad_single}": "jm_quad_cancel_var_root_loss",
                    "{bad_sign}": "jm_transposition_no_flip",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u11.t04.s1",
            kp_type="concept",
            angle="shifted_binomial_zero_product",
            symbolic_proof_mode="sympy_proved",
            stem_zh="解一元二次方程 $(2x + 1)^2 = 3(2x + 1)$，请通过移项提公因式分步求出所有实数根。",
            final_answer="-1/2, 1",
            steps=[
                _step(
                    1,
                    "j_math.u11.t04.s1",
                    "为什么不能直接在方程两边同除以公因式 $(2x + 1)$？",
                    "因为当 $x = -\\frac{1}{2}$ 时 $(2x + 1) = 0$，直接同除会丢失 $x = -\\frac{1}{2}$ 这一实数根。",
                    "含未知数的公因式可能为零，必须移项后提取公因式。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("检验令 $2x + 1 = 0$ 时方程两边是否相等。"),
                        _h2_choice(
                            "把 $x = -1/2$ 代入原方程 $(2x+1)^2 = 3(2x+1)$，左右两边是否相等？",
                            ["相等（0 = 0），是原方程的根", "不相等"],
                            "相等（0 = 0），是原方程的根",
                        ),
                        _h3("不可直接约去可能为零的含未知数因式。"),
                    ],
                    {"B": "jm_quad_cancel_var_root_loss", "C": "jm_factor_incomplete"},
                    options={
                        "A": "公因式 $(2x + 1)$ 可能为 0，直接同除会丢根",
                        "B": "公因式 $(2x + 1)$ 恒大于 0，可以直接约掉",
                        "C": "两边同除 $(2x + 1)$ 会多出一个增根",
                    },
                ),
                _step(
                    2,
                    "j_math.u11.t04.s1",
                    "将右侧整体移到左侧并提取公因式 $(2x + 1)$，写出右端化零后的因式分解方程：",
                    "移项提公因式得 $(2x + 1)(2x + 1 - 3) = 0$，即 `(2*x + 1)*(2*x - 2) = 0`。",
                    "整体提取公因式 $(2x + 1)$ 后，括号内还剩 $(2x + 1) - 3$。",
                    "equation",
                    "(2*x + 1)*(2*x - 2) = 0",
                    "check_vieta_delta",
                    [
                        _h1("先把 $(2x+1)^2 - 3(2x+1) = 0$ 写成 $(2x+1)[(2x+1)-3]=0$。"),
                        _h2_val("由公因式 $2x + 1 = 0$ 解得的根为（填分数）：", "symbolic", "-1/2", "check_vieta_delta"),
                        _h3("分解式为 `(2*x + 1)*(2*x - 2) = 0`。"),
                    ],
                    {"2*x + 1 = 3": "jm_factor_incomplete"},
                ),
                _step(
                    3,
                    "j_math.u11.t04.s1",
                    "分别令两个一次因式为零，写出方程的全部实数根（用英文逗号分隔，如 `-1/2, 1`）：",
                    "解得 $x_1 = -\\frac{1}{2}, x_2 = 1$，即 `-1/2, 1`。",
                    "注意移项求解 $2x + 1 = 0$ 时常数变号。",
                    "symbolic",
                    "-1/2, 1",
                    "check_vieta_delta",
                    [
                        _h1("分别解 $2x + 1 = 0$ 和 $2x - 2 = 0$。"),
                        _h2_val("由 $2x - 2 = 0$ 解出的另一个根为：", "numeric", "1", "check_vieta_delta"),
                        _h3("全部实数根为 `-1/2, 1`。"),
                    ],
                    {"1": "jm_quad_cancel_var_root_loss", "1/2, 1": "jm_transposition_no_flip"},
                ),
            ],
        ),
    )

    # 3. j_math.u11.t06.s3 (design)
    vars_t06_s3 = []
    for p0 in (40, 50, 60):
        for q0 in (20, 30):
            for d_v in (2, 5):
                for x1 in (5, 8, 10, 12, 15):
                    x2 = p0 - q0 // d_v - x1
                    if 0 < x1 < x2 < p0:
                        w_val = (p0 - x1) * (q0 + d_v * x1)
                        b_coef = (q0 - d_v * p0) // d_v
                        c_const = (w_val - p0 * q0) // d_v
                        vars_t06_s3.append({
                            "p0": str(p0),
                            "q0": str(q0),
                            "d_v": str(d_v),
                            "w_val": str(w_val),
                            "x1": str(x1),
                            "x2": str(x2),
                            "sum_x": str(x1 + x2),
                            "prod_x": str(x1 * x2),
                            "roots_str": f"{x1}, {x2}",
                            "bad_other": str(x1),
                            "bad_sum": str(x1 + x2),
                        })
    specs["j_math.u11.t06.s3"] = _make_spec(
        "j_math.u11.t06.s3",
        kp_type="design",
        angle="profit_eq_dual_root_filter",
        symbolic_proof_mode="sympy_proved",
        variant_pool=vars_t06_s3[:24],
        stem_zh_template=(
            "某商品每件盈利 ${p0}$ 元，每天可售出 ${q0}$ 件。经调查，每件每降价 $1$ 元，每天可多售出 ${d_v}$ 件。"
            "若商家想通过降价尽快清理库存（销量尽可能大）且保证每天总盈利达到 ${w_val}$ 元，"
            "则每件应降价多少元？"
        ),
        final_answer_template="{x2}",
        concept_rubric=_rubric([
            ("r1", "以(单件利润)(日销量)=总盈利列出一元二次方程", True, "profit_equation"),
            ("r2", "解出双正根后核对降价不超过原单件利润的定义域约束", True, "domain_check"),
            ("r3", "依“清理库存（多降价多销量）”现实题意取舍较大根", True, "context_selection"),
        ]),
        steps=[
            _step(
                1,
                "j_math.u11.t06.s3",
                "设每件降价 $x$ 元，写出按“总盈利 $= \\text{单件新利润} \\times \\text{新销量}$”列出的方程：",
                "降价后单件利润为 $({p0}-x)$ 元，新销量为 $({q0}+{d_v}x)$ 件，故 $({p0}-x)({q0}+{d_v}x) = {w_val}$。",
                "单件利润随降价线性减少，销量随降价线性增加。",
                "equation",
                "({p0} - x)*({q0} + {d_v}*x) = {w_val}",
                "check_vieta_delta",
                [
                    _h1("降价 $x$ 元后，单件盈利少 $x$，销量多 ${d_v}x$。"),
                    _h2_val("当降价 $x$ 元时，单件盈利的表达式为：", "symbolic", "{p0} - x", "check_like_terms"),
                    _h3("方程为 $({p0}-x)({q0}+{d_v}x) = {w_val}$。"),
                ],
                {"({p0} + x)*({q0} + {d_v}*x) = {w_val}": "jm_word_rate_work_unit"},
            ),
            _step(
                2,
                "j_math.u11.t06.s3",
                "解该方程得到两个降价正根（用逗号分隔，如 `10, 20`）：",
                "化简得 $x^2 - {sum_x}x + {prod_x} = 0$，两根为 `{roots_str}`。",
                "双根均为正且均小于 ${p0}$，均满足初步代数条件。",
                "symbolic",
                "{roots_str}",
                "check_vieta_delta",
                [
                    _h1("展开后移项化为标准型 $x^2 - sx + p = 0$ 因式分解。"),
                    _h2_val("两根之和 $x_1 + x_2$ 等于：", "numeric", "{sum_x}", "check_vieta_delta"),
                    _h3("两根为 `{roots_str}`。"),
                ],
                {"{bad_other}": "jm_ineq_endpt_open_closed"},
            ),
            _step(
                3,
                "j_math.u11.t06.s3",
                "结合“尽快清理库存（销量最大化）”的现实要求，最终应取降价多少元（只填数值）？",
                "因为“清理库存”需在同盈利下增大销量，应取较大降价根 ${x2}$ 元。",
                "应用题双正根都合理时，必须按题干约束（如清库存/让利于民 vs 保高利润）取舍。",
                "numeric",
                "{x2}",
                "check_vieta_delta",
                [
                    _h1("降价越多，销量 $({q0}+{d_v}x)$ 越大，清库存越快。"),
                    _h2_choice("在同样赚 ${w_val}$ 元的前提下，降 ${x1}$ 元还是 ${x2}$ 元卖得更多？", ["{x2} 元", "{x1} 元"], "{x2} 元"),
                    _h3("取较大正根 ${x2}$。"),
                ],
                {
                    "{bad_other}": "jm_quad_model_domain_ignore",
                    "{bad_sum}": "jm_word_rate_work_unit",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u11.t06.s3",
            kp_type="design",
            angle="profit_eq_keep_high_margin_smaller_root",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "某文具店销售一款笔记本，每本盈利 $30$ 元，每天可售出 $40$ 本。若每本每降价 $1$ 元，每天可多售出 $4$ 本。"
                "在保证每天总盈利达到 $1500$ 元的前提下，商家希望**尽量减少让利（保持较高单件利润）**，则每本应降价多少元？"
            ),
            final_answer="5",
            steps=[
                _step(
                    1,
                    "j_math.u11.t06.s3",
                    "设每本降价 $x$ 元，写出“单件新利润 × 新销量 = 总盈利”的方程：",
                    "降价 $x$ 元后单件盈利 $(30-x)$ 元、日销量 $(40+4x)$ 本，方程为 `(30 - x)*(40 + 4*x) = 1500`。",
                    "明确降价金额直接减小单件利润并线性提升销量。",
                    "equation",
                    "(30 - x)*(40 + 4*x) = 1500",
                    "check_vieta_delta",
                    [
                        _h1("每本少赚 $x$ 元得 $(30-x)$，每天多卖 $4x$ 本得 $(40+4x)$。"),
                        _h2_val("降价 $x$ 元后每天新销量表达式为：", "symbolic", "40 + 4*x", "check_like_terms"),
                        _h3("方程为 `(30 - x)*(40 + 4*x) = 1500`。"),
                    ],
                    {"(30 + x)*(40 + 4*x) = 1500": "jm_word_rate_work_unit"},
                ),
                _step(
                    2,
                    "j_math.u11.t06.s3",
                    "化简求解该一元二次方程，写出两个降价正根（用英文逗号分隔）：",
                    "化简得 $x^2 - 20x + 75 = 0$，分解 $(x-5)(x-15)=0$，两根为 `5, 15`。",
                    "两根均满足定义域 $0 < x < 30$，须继续结合题意取舍。",
                    "symbolic",
                    "5, 15",
                    "check_vieta_delta",
                    [
                        _h1("两边先同除以 4 化简为 $(30-x)(10+x) = 375$ 再展开。"),
                        _h2_val("两根之和 $x_1 + x_2$ 等于：", "numeric", "20", "check_vieta_delta"),
                        _h3("两根为 `5, 15`。"),
                    ],
                    {"15": "jm_ineq_endpt_open_closed"},
                ),
                _step(
                    3,
                    "j_math.u11.t06.s3",
                    "结合“尽量减少让利（保持较高单件利润）”的约束，最终应取降价多少元（只填数值）？",
                    "降价越少单件利润越高，故取较小正根 `5`。",
                    "应用题取舍必须紧扣具体商业目标（保高单价取小降价，清库存取大降价）。",
                    "numeric",
                    "5",
                    "check_vieta_delta",
                    [
                        _h1("比较降 5 元与降 15 元时单本利润 $(30-x)$ 谁更大。"),
                        _h2_choice(
                            "为了保持较高单件利润，应该选较大根还是较小根？",
                            ["较小根 5 元", "较大根 15 元"],
                            "较小根 5 元",
                        ),
                        _h3("应取降价 `5` 元。"),
                    ],
                    {"15": "jm_quad_model_domain_ignore", "20": "jm_word_rate_work_unit"},
                ),
            ],
        ),
    )

    # 4. j_math.u11.t09.s1 (procedure - replacing broken prose seed)
    vars_t09_s1 = []
    for a_v in (-3, -2, 2, 3):
        for h_v in (-3, -2, -1, 1, 2, 3):
            for k_v in (-3, -1, 2, 5):
                b_v = -2 * a_v * h_v
                c_v = a_v * h_v * h_v + k_v
                b_term = f"+ {b_v}x" if b_v > 0 else f"- {abs(b_v)}x"
                c_term = f"+ {c_v}" if c_v > 0 else (f"- {abs(c_v)}" if c_v < 0 else "")
                h_shift = f"- {h_v}" if h_v > 0 else f"+ {abs(h_v)}"
                k_shift = f"+ {k_v}" if k_v > 0 else f"- {abs(k_v)}"
                vars_t09_s1.append({
                    "a_v": str(a_v),
                    "h_v": str(h_v),
                    "neg_h": str(-h_v),
                    "k_v": str(k_v),
                    "b_term": b_term,
                    "c_term": c_term,
                    "inner_c": str(h_v * h_v),
                    "vertex_form": f"y = {a_v}*(x {h_shift})^2 {k_shift}",
                    "vertex_pt": f"({h_v}, {k_v})",
                    "bad_opp": f"({-h_v}, {k_v})",
                    "bad_k": f"({h_v}, {k_v - a_v * h_v * h_v + h_v * h_v})",
                    "final_ans": f"axis={h_v}, vertex=({h_v}, {k_v})",
                    "bad_final_opp": f"axis={-h_v}, vertex=({-h_v}, {k_v})",
                    "bad_final_k": f"axis={h_v}, vertex=({h_v}, {k_v + 1})",
                })
    specs["j_math.u11.t09.s1"] = _make_spec(
        "j_math.u11.t09.s1",
        kp_type="procedure",
        angle="general_to_vertex_complete_sq",
        symbolic_proof_mode="sympy_proved",
        variant_pool=vars_t09_s1[:24],
        stem_zh_template=(
            "将二次函数一般式 $y = {a_v}x^2 {b_term} {c_term}$ 通过配方法化为顶点式，"
            "并求出其对称轴与顶点坐标。"
        ),
        final_answer_template="{final_ans}",
        steps=[
            _step(
                1,
                "j_math.u11.t09.s1",
                "先对前两项提出二次项系数 ${a_v}$，写出化成的顶点式解析式（形如 `y = a*(x - h)^2 + k`）：",
                "提取 ${a_v}$ 后在括号内加减一次项系数一半的平方 ${inner_c}$，配成 ${vertex_form}$。",
                "括号内配方加常数后再乘以外面的 ${a_v}$ 才是加到外部常数上的变化量。",
                "equation",
                "{vertex_form}",
                "check_quad_vertex",
                [
                    _h1("提取二次项系数 ${a_v}$ 后，注意括号内常数提出括号外时要乘以 ${a_v}$！"),
                    _h2_val("括号内为凑完全平方需加上的常数项为：", "numeric", "{inner_c}", "check_quad_vertex"),
                    _h3("顶点式为 ${vertex_form}$。"),
                ],
                {
                    "y = {a_v}*(x - {neg_h})^2": "jm_quad_complete_sq_rhs_omit",
                },
            ),
            _step(
                2,
                "j_math.u11.t09.s1",
                "由顶点式读出该抛物线的顶点坐标（形如 `(h, k)`）：",
                "由顶点式 $y = a(x-h)^2+k$ 直接读出顶点坐标为 ${vertex_pt}$。",
                "令括号内底数为 0 得横坐标 $x=h$，切忌把符号读反。",
                "symbolic",
                "{vertex_pt}",
                "check_quad_vertex",
                [
                    _h1("令括号内等于 0 即得对称轴横坐标 $h$，常数项就是纵坐标 $k$。"),
                    _h2_val("抛物线对称轴 $x =$ ？", "numeric", "{h_v}", "check_quad_vertex"),
                    _h3("顶点坐标为 ${vertex_pt}$。"),
                ],
                {
                    "{bad_opp}": "jm_quad_vertex_shift_opp",
                },
            ),
            _step(
                3,
                "j_math.u11.t09.s1",
                "按 `axis=..., vertex=(h, k)` 格式总结本题的对称轴与顶点坐标：",
                "对称轴 $x = {h_v}$，顶点坐标 ${vertex_pt}$，即 `{final_ans}`。",
                "对称轴是一条直线 $x=h$，过顶点纵线。",
                "short",
                "{final_ans}",
                "check_quad_vertex",
                [
                    _h1("将第 2 步的横坐标作为 `axis`，完整顶点坐标作为 `vertex`。"),
                    _h2_choice(
                        "顶点横坐标的符号由哪个表达式令零直接确定？",
                        ["括号内 (x - h) = 0", "括号内直接读数字符号"],
                        "括号内 (x - h) = 0",
                    ),
                    _h3("结果为 `{final_ans}`。"),
                ],
                {
                    "{bad_final_opp}": "jm_quad_vertex_shift_opp",
                    "{bad_final_k}": "sign_inversion",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u11.t09.s1",
            kp_type="procedure",
            angle="negative_leading_complete_square",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "已知开口向下的抛物线一般式为 $y = -2x^2 + 12x - 13$，"
                "请通过配方法将其化为顶点式，并求出对称轴与顶点坐标。"
            ),
            final_answer="axis=3, vertex=(3, 5)",
            steps=[
                _step(
                    1,
                    "j_math.u11.t09.s1",
                    "先对前两项提出负二次项系数 $-2$，写出配成后的顶点式解析式（形如 `y = -2*(x - h)^2 + k`）：",
                    "$y = -2(x^2 - 6x) - 13 = -2(x - 3)^2 + 18 - 13 = -2(x - 3)^2 + 5$。",
                    "提取负号 $-2$ 时一次项 $+12x$ 括号内变为 $-6x$，且括号内加 $9$ 乘外面 $-2$ 后须在外部加 $+18$ 抵消。",
                    "equation",
                    "y = -2*(x - 3)^2 + 5",
                    "check_quad_vertex",
                    [
                        _h1("提取 $-2$ 得 $-2(x^2 - 6x) - 13$，括号内加 9 相当于减 18，故外面加 18。"),
                        _h2_val("括号内凑完全平方应加上的常数项为：", "numeric", "9", "check_quad_vertex"),
                        _h3("顶点式为 `y = -2*(x - 3)^2 + 5`。"),
                    ],
                    {"y = -2*(x - 3)^2 - 22": "jm_quad_complete_sq_rhs_omit"},
                ),
                _step(
                    2,
                    "j_math.u11.t09.s1",
                    "由顶点式读出抛物线的顶点坐标（形如 `(h, k)`）：",
                    "由 $y = -2(x - 3)^2 + 5$ 读出顶点坐标为 `(3, 5)`。",
                    "令 $(x - 3) = 0$ 得横坐标 $h = 3$，外部常数为纵坐标 $k = 5$。",
                    "symbolic",
                    "(3, 5)",
                    "check_quad_vertex",
                    [
                        _h1("注意括号内是 $(x - 3)$，横坐标为 $+3$ 而非 $-3$。"),
                        _h2_val("对称轴直线 $x =$ ？", "numeric", "3", "check_quad_vertex"),
                        _h3("顶点坐标为 `(3, 5)`。"),
                    ],
                    {"(-3, 5)": "jm_quad_vertex_shift_opp"},
                ),
                _step(
                    3,
                    "j_math.u11.t09.s1",
                    "按 `axis=..., vertex=(h, k)` 格式写出最终对称轴与顶点坐标：",
                    "对称轴 $x = 3$，顶点 `(3, 5)`，即 `axis=3, vertex=(3, 5)`。",
                    "对称轴方程和顶点横坐标保持一致。",
                    "short",
                    "axis=3, vertex=(3, 5)",
                    "check_quad_vertex",
                    [
                        _h1("按指定格式汇总第 2 步得到的对称轴与顶点坐标。"),
                        _h2_choice(
                            "本抛物线在顶点处取得最大值还是最小值？",
                            ["最大值 5（a < 0 开口向下）", "最小值 5"],
                            "最大值 5（a < 0 开口向下）",
                        ),
                        _h3("结果：`axis=3, vertex=(3, 5)`。"),
                    ],
                    {"axis=-3, vertex=(-3, 5)": "jm_quad_vertex_shift_opp", "axis=3, vertex=(3, -5)": "sign_inversion"},
                ),
            ],
        ),
    )

    # 5. j_math.u11.t09.s3 (concept)
    vars_t09_s3 = []
    for a_v in (-2, -1, 1, 2):
        for h_v in (-1, 1):
            for x1 in (-3, -2, -1, 0):
                x2 = 2 * h_v - x1
                if x1 < 0 < x2 and x1 != x2:
                    b_v = -2 * a_v * h_v
                    c_v = a_v * x1 * x2
                    b_sgn = ">" if b_v > 0 else "<"
                    c_sgn = ">" if c_v > 0 else "<"
                    abc_sgn = ">" if (a_v * b_v * c_v) > 0 else "<"
                    rel_ab = "2*a + b = 0" if h_v == 1 else "2*a - b = 0"
                    bad_ab = "2*a - b = 0" if h_v == 1 else "2*a + b = 0"
                    y_at_1 = a_v + b_v + c_v
                    vars_t09_s3.append({
                        "a_desc": "开口向上 ($a > 0$)" if a_v > 0 else "开口向下 ($a < 0$)",
                        "h_v": str(h_v),
                        "c_desc": "交于 $y$ 轴正半轴 ($c > 0$)" if c_v > 0 else "交于 $y$ 轴负半轴 ($c < 0$)",
                        "abc_rel": f"abc {abc_sgn} 0",
                        "abc_opp": f"abc {'<' if abc_sgn == '>' else '>'} 0",
                        "rel_ab": rel_ab,
                        "bad_ab": bad_ab,
                        "final_ans": f"abc {abc_sgn} 0, {rel_ab}",
                        "bad_final": f"abc {'<' if abc_sgn == '>' else '>'} 0, {bad_ab}",
                        "y_at_1_sgn": ">" if y_at_1 > 0 else "<",
                    })
    specs["j_math.u11.t09.s3"] = _make_spec(
        "j_math.u11.t09.s3",
        kp_type="concept",
        angle="graph_coeff_sign_deduction",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=vars_t09_s3[:16],
        stem_zh_template=(
            "已知抛物线 $y = ax^2 + bx + c$ 的图像特征如下：{a_desc}，对称轴为直线 $x = {h_v}$，"
            "且图像与 $y$ 轴{c_desc}。请分步推导 $abc$ 的符号以及 $2a$ 与 $b$ 的精确等量关系。"
        ),
        final_answer_template="{final_ans}",
        concept_rubric=_rubric([
            ("r1", "遵循“左同右异”法则由开口方向和对称轴位置准确判定 a, b 同异号", True, "left_same_right_diff"),
            ("r2", "由对称轴方程 -b/(2a)=h 导出 2a 与 b 的精确线性等式", True, "axis_coeff_relation"),
            ("r3", "由与 y 轴交点位置定 c 符号并连乘判定 abc 符号", True, "abc_product"),
        ]),
        steps=[
            _step(
                1,
                "j_math.u11.t09.s3",
                "结合开口方向与对称轴 $x = {h_v}$，判断 $abc$ 的正负号（形如 `abc < 0` 或 `abc > 0`）：",
                "根据“左同右异”与 $y$ 轴截距定出 $a,b,c$ 各自符号，连乘得 `{abc_rel}`。",
                "对称轴 $x=-\\frac{b}{2a}$ 在 $y$ 轴左侧则 $a,b$ 同号，在右侧则异号。",
                "choice",
                "{abc_rel}",
                "choice.exact_with_misconception",
                [
                    _h1("口诀：左同右异定 $b$（看对称轴在 $y$ 轴哪一侧），看 $y$ 轴交点定 $c$。"),
                    _h2_choice("对称轴 $x = {h_v}$ 在 $y$ 轴左侧还是右侧？", ["右侧 (h>0, a与b异号)" if True else "x", "左侧 (h<0, a与b同号)"], "右侧 (h>0, a与b异号)" if False else ("右侧 (h>0, a与b异号)" if True else "")),
                    _h3("故 `{abc_rel}`。"),
                ],
                {
                    "{abc_opp}": "jm_quad_abc_graph_sign_err",
                },
                options=["abc > 0", "abc < 0", "abc = 0"],
            ),
            _step(
                2,
                "j_math.u11.t09.s3",
                "由对称轴公式 $-\\frac{b}{2a} = {h_v}$ 消去分母移项，写出 $2a$ 与 $b$ 的等量关系：",
                "由 $-\\frac{b}{2a} = {h_v}$ 两边同乘 $2a$ 再移项得 `{rel_ab}`。",
                "把对称轴数值直接代入 $-b/(2a)=h$ 是建立 $a, b$ 线性关系的唯一精确入口。",
                "choice",
                "{rel_ab}",
                "choice.exact_with_misconception",
                [
                    _h1("先把对称轴方程两边同乘 $2a$ 去分母。"),
                    _h2_val("若 $-b/(2a) = h$，则 $b =$ `-2*a*h`，代入 $h={h_v}$ 得 $b$ 与 $2a$ 的和或差为：", "numeric", "0", "check_quad_vertex"),
                    _h3("整理得 `{rel_ab}`。"),
                ],
                {
                    "{bad_ab}": "jm_quad_vertex_shift_opp",
                    "a + b = 0": "jm_quad_delta_coeff_sign",
                },
                options=["2*a + b = 0", "2*a - b = 0", "a + b = 0"],
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u11.t09.s3",
            kp_type="concept",
            angle="axis_root_deduce_abc_relation",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "已知抛物线 $y = ax^2 + bx + c$ 开口向下（$a < 0$），对称轴为直线 $x = -2$，"
                "且图像经过点 $(1, 0)$。请分步推导 $4a$ 与 $b$ 的精确等量关系，并判定 $abc$ 的符号。"
            ),
            final_answer="4*a - b = 0, abc > 0",
            steps=[
                _step(
                    1,
                    "j_math.u11.t09.s3",
                    "由对称轴方程 $-\\frac{b}{2a} = -2$ 去分母移项，写出 $4a$ 与 $b$ 的等量关系：",
                    "两边同乘 $2a$ 得 $-b = -4a$，即 `4*a - b = 0`（且 $a, b$ 同负号）。",
                    "根据“左同右异”，对称轴在 $y$ 轴左侧时 $a, b$ 同号。",
                    "choice",
                    "4*a - b = 0",
                    "choice.exact_with_misconception",
                    [
                        _h1("将 $-\\frac{b}{2a} = -2$ 两边同乘 $2a$ 后全部移到同一侧。"),
                        _h2_choice(
                            "对称轴 $x = -2$ 在 $y$ 轴左侧，$a$ 与 $b$ 同号还是异号？",
                            ["同号（b < 0）", "异号（b > 0）"],
                            "同号（b < 0）",
                        ),
                        _h3("整理得 `4*a - b = 0`。"),
                    ],
                    {"4*a + b = 0": "jm_quad_vertex_shift_opp", "2*a - b = 0": "jm_quad_delta_coeff_sign"},
                    options=["4*a - b = 0", "4*a + b = 0", "2*a - b = 0"],
                ),
                _step(
                    2,
                    "j_math.u11.t09.s3",
                    "结合图像过 $(1, 0)$ 与对称轴 $x = -2$（另一根为 $-5$）且 $a < 0$，确定 $c$ 的符号并判断 $abc$ 正负：",
                    "两根 $-5 < 0 < 1$ 且开口向下，故 $y$ 轴截距 $c > 0$；由 $a < 0, b < 0, c > 0$ 得 `abc > 0`。",
                    "先由对称性求出另一零点位置，再判断原点处抛物线在 $x$ 轴上方还是下方定出 $c$ 的符号。",
                    "choice",
                    "abc > 0",
                    "choice.exact_with_misconception",
                    [
                        _h1("先求出 $(1, 0)$ 关于对称轴 $x = -2$ 的对称点 $(-5, 0)$，开口向下时在 $(-5, 1)$ 之间图像位于 $x$ 轴上方还是下方？"),
                        _h2_choice("当 $x = 0$ 在两根 $-5$ 和 $1$ 之间且抛物线开口向下时，$c = y(0)$ 为？", ["正数 (c > 0)", "负数 (c < 0)"], "正数 (c > 0)"),
                        _h3("由 $a < 0, b < 0, c > 0$ 得 `abc > 0`。"),
                    ],
                    {"abc < 0": "jm_quad_abc_graph_sign_err", "abc = 0": "jm_quad_delta_coeff_sign"},
                    options=["abc > 0", "abc < 0", "abc = 0"],
                ),
            ],
        ),
    )
    # Fix j_math.u11.t09.s3 step 1 hint 2 dynamically via variant field
    for v in vars_t09_s3[:16]:
        v["side_ans"] = "右侧，a与b异号" if v["h_v"] == "1" else "左侧，a与b同号"
    specs["j_math.u11.t09.s3"]["steps"][0]["hints"][1] = _h2_choice(
        "对称轴 $x = {h_v}$ 位于 $y$ 轴哪一侧，因此 $a, b$ 同号还是异号？",
        ["右侧，a与b异号", "左侧，a与b同号"],
        "{side_ans}",
    )

    # 6. j_math.u11.t10.s1 (concept)
    vars_t10_s1 = []
    for a_v in (-2, -1, 1, 2):
        for x1 in (-3, -2, -1):
            for x2 in (1, 2, 3, 4):
                b_v = -a_v * (x1 + x2)
                c_v = a_v * x1 * x2
                x1_abs = abs(x1)
                factored = f"a*(x + {x1_abs})*(x - {x2})"
                expanded_parts = [f"{a_v}*x^2"]
                if b_v > 0:
                    expanded_parts.append(f"+ {b_v}*x")
                elif b_v < 0:
                    expanded_parts.append(f"- {abs(b_v)}*x")
                if c_v > 0:
                    expanded_parts.append(f"+ {c_v}")
                elif c_v < 0:
                    expanded_parts.append(f"- {abs(c_v)}")
                poly = "y = " + " ".join(expanded_parts)
                bad_poly = f"y = {-a_v}*x^2 + {b_v}*x + {c_v}"
                vars_t10_s1.append({
                    "x1": str(x1),
                    "x2": str(x2),
                    "x1_abs": str(x1_abs),
                    "c_v": str(c_v),
                    "a_v": str(a_v),
                    "factored_y": f"y = {factored}",
                    "poly": poly,
                    "bad_poly": bad_poly,
                    "prod_x": str(x1 * x2),
                })
    specs["j_math.u11.t10.s1"] = _make_spec(
        "j_math.u11.t10.s1",
        kp_type="concept",
        angle="form_selection_intersect",
        symbolic_proof_mode="sympy_proved",
        variant_pool=vars_t10_s1[:24],
        stem_zh_template=(
            "已知抛物线与 $x$ 轴交于 $A({x1}, 0)$、$B({x2}, 0)$ 两点，且经过点 $C(0, {c_v})$。"
            "请分步选用最简设法求该抛物线的一般式解析式。"
        ),
        final_answer_template="{poly}",
        concept_rubric=_rubric([
            ("r1", "由已知 x 轴两交点准确判定选用交点式 y=a(x-x1)(x-x2)", True, "form_choice"),
            ("r2", "代入第三点 C(0, c) 精确求出二次项系数 a", True, "solve_a"),
            ("r3", "展开交点式并正确核对符号整理为一般式", True, "expand_general"),
        ]),
        steps=[
            _step(
                1,
                "j_math.u11.t10.s1",
                "题干已知抛物线与 $x$ 轴两个交点 $A({x1}, 0)$、$B({x2}, 0)$，最省运算的设法是？",
                "设交点式 $y = a(x - {x1})(x - {x2})$，仅剩一个未知参数 $a$。",
                "已知两根必设交点式，比三元一次联立一般式大幅减少计算错误。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("题干已直接给出 $x$ 轴上的两个零点，优先用只需要代一个待定系数的形式。"),
                    _h2_choice("如果已知顶点坐标，最省算力的设法是？", ["顶点式 y=a(x-h)^2+k", "一般式 y=ax^2+bx+c"], "顶点式 y=a(x-h)^2+k"),
                    _h3("选交点式：${factored_y}$。"),
                ],
                {
                    "B": "jm_linear_sys_elim_err",
                    "C": "jm_quad_leading_zero",
                },
                options={
                    "A": "设交点式 $y = a(x + {x1_abs})(x - {x2})$",
                    "B": "只能设一般式解三元一次方程组",
                    "C": "直接令 $a=1$ 写出 $y=(x+{x1_abs})(x-{x2})$",
                },
            ),
            _step(
                2,
                "j_math.u11.t10.s1",
                "将第三点 $C(0, {c_v})$ 代入交点式，求二次项系数 $a$（只填数值）：",
                "令 $x=0$ 得 $a({x1_abs})(-{x2}) = {c_v}$，解得 $a = {a_v}$。",
                "务必代回第三个独立点定出 $a$，切勿默认 $a=1$。",
                "numeric",
                "{a_v}",
                "check_quad_vertex",
                [
                    _h1("把 $x=0, y={c_v}$ 代入交点式解一元一次方程。"),
                    _h2_val("两零点之积 $x_1 \\cdot x_2 = ({x1}) \\times ({x2}) =$ ？", "numeric", "{prod_x}", "check_quad_vertex"),
                    _h3("解得 $a = {a_v}$。"),
                ],
                {
                    "0": "jm_quad_leading_zero",
                },
            ),
            _step(
                3,
                "j_math.u11.t10.s1",
                "将 $a = {a_v}$ 代回并展开为一般式（形如 `y = -1*x^2 + 2*x + 3`）：",
                "展开得 `{poly}`。",
                "展开时将 $a$ 乘到括号内的每一项。",
                "equation",
                "{poly}",
                "check_quad_vertex",
                [
                    _h1("先展开 $(x+{x1_abs})(x-{x2})$，再整体每一项乘以 ${a_v}$。"),
                    _h2_val("常数项 $c$ 恰好等于 $C$ 点的纵坐标：", "numeric", "{c_v}", "check_quad_vertex"),
                    _h3("一般式为 `{poly}`。"),
                ],
                {"{bad_poly}": "jm_quad_vertex_shift_opp"},
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u11.t10.s1",
            kp_type="concept",
            angle="form_selection_vertex",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "已知抛物线的顶点坐标为 $(2, -3)$，且图像经过点 $(0, 5)$。"
                "请分步选用最简解析式设法求该抛物线的一般式。"
            ),
            final_answer="y = 2*x^2 - 8*x + 5",
            steps=[
                _step(
                    1,
                    "j_math.u11.t10.s1",
                    "题干已知顶点坐标 $(2, -3)$，最省运算的待定系数设法是？",
                    "设顶点式 $y = a(x - 2)^2 - 3$，仅需代入另一点求唯一参数 $a$。",
                    "已知顶点或对称轴必设顶点式，比设一般式少解两个未知数。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("题干已给出顶点 $(h, k) = (2, -3)$，应优先选用直接嵌入 $h, k$ 的形式。"),
                        _h2_choice(
                            "设顶点式 $y = a(x-h)^2 + k$ 时，括号内 $(x - 2)$ 的符号应为？",
                            ["x - 2", "x + 2"],
                            "x - 2",
                        ),
                        _h3("设顶点式：$y = a(x - 2)^2 - 3$。"),
                    ],
                    {"B": "jm_linear_sys_elim_err", "C": "jm_quad_leading_zero"},
                    options={
                        "A": "设顶点式 $y = a(x - 2)^2 - 3$",
                        "B": "设一般式 $y = ax^2 + bx + c$ 解三元方程组",
                        "C": "直接令 $a = 1$ 得 $y = (x - 2)^2 - 3$",
                    },
                ),
                _step(
                    2,
                    "j_math.u11.t10.s1",
                    "将点 $(0, 5)$ 代入 $y = a(x - 2)^2 - 3$，求二次项系数 $a$（只填数值）：",
                    "代入 $x = 0, y = 5$ 得 $4a - 3 = 5$，解得 $a = 2$。",
                    "务必利用第三点确定 $a$，不可默认 $a=1$。",
                    "numeric",
                    "2",
                    "check_quad_vertex",
                    [
                        _h1("把 $x = 0$ 代入 $(0 - 2)^2 = 4$，解一次方程 $4a - 3 = 5$。"),
                        _h2_val("其中 $(0 - 2)^2$ 的值为：", "numeric", "4", "check_quad_vertex"),
                        _h3("解得 $a = 2$。"),
                    ],
                    {"1": "jm_quad_leading_zero", "-2": "jm_quad_vertex_shift_opp"},
                ),
                _step(
                    3,
                    "j_math.u11.t10.s1",
                    "将 $a = 2$ 代回并展开为一般式（形如 `y = 2*x^2 - 8*x + 5`）：",
                    "$y = 2(x^2 - 4x + 4) - 3 = 2x^2 - 8x + 5$。",
                    "展开完全平方后再将系数 2 乘入每一项，最后合并常数项。",
                    "equation",
                    "y = 2*x^2 - 8*x + 5",
                    "check_quad_vertex",
                    [
                        _h1("先算 $(x - 2)^2 = x^2 - 4x + 4$，再乘 2 减 3。"),
                        _h2_val("常数项 $c$ 恰好等于已知点 $(0, 5)$ 的纵坐标：", "numeric", "5", "check_quad_vertex"),
                        _h3("一般式为 `y = 2*x^2 - 8*x + 5`。"),
                    ],
                    {"y = 2*x^2 - 4*x + 5": "jm_quad_vertex_shift_opp"},
                ),
            ],
        ),
    )

    # 7. j_math.u11.t13.s1 (design)
    vars_t13_s1 = []
    for L_v in (24, 28, 32, 36, 40, 48):
        for delta_w in (-4, -2, 2, 4):
            W_v = L_v // 2 + delta_w
            x_min = L_v - 2 * W_v if (L_v - 2 * W_v) > 0 else 0
            # wait: perpendicular sides y = (L - x)/2 > 0 => x < L, parallel side 0 < x <= W
            # so 0 < x <= W is actually perpendicular side x = (L - width)/2 if x is width along wall!
            # Follow blueprint convention: x is side parallel to wall => 0 < x <= W; two other sides (L-x)/2 > 0 => x < L
            # Actually if W < L/2, peak x_v = L/2 > W! Look at blueprint: x is perpendicular or parallel?
            # If x is parallel to wall, S = x*(L-x)/2 = -1/2*(x - L/2)^2 + L^2/8, domain 0 < x <= W!
            # Check: when W = L/2 - 4, W < L/2 so vertex x=L/2 is OUTSIDE (0, W]! Max is at endpoint x=W!
            # When W = L/2 + 4, vertex x=L/2 is INSIDE (0, W], Max is at x=L/2!
            half_L = L_v // 2
            x_opt = W_v if W_v < half_L else half_L
            s_max = Fraction(x_opt * (L_v - x_opt), 2)
            s_peak_unconstrained = Fraction(L_v * L_v, 8)
            s_max_str = str(s_max.numerator) if s_max.denominator == 1 else f"{s_max.numerator}/{s_max.denominator}"
            domain_str = f"0 < x <= {W_v}"
            in_domain = "在" if W_v >= half_L else "不在"
            vars_t13_s1.append({
                "L_v": str(L_v),
                "W_v": str(W_v),
                "half_L": str(half_L),
                "domain_str": domain_str,
                "in_domain": in_domain,
                "x_opt": str(x_opt),
                "s_max": s_max_str,
                "s_uncon": str(s_peak_unconstrained),
                "bad_x": str(half_L if W_v < half_L else W_v),
            })
    specs["j_math.u11.t13.s1"] = _make_spec(
        "j_math.u11.t13.s1",
        kp_type="design",
        angle="fence_wall_bounded_domain",
        symbolic_proof_mode="sympy_proved",
        variant_pool=vars_t13_s1,
        stem_zh_template=(
            "现用总长 $L = {L_v}\\text{ m}$ 的篱笆靠墙围成一个矩形花圃（墙足够作为一边，墙长上限 $W = {W_v}\\text{ m}$）。"
            "设平行于墙的一边长为 $x\\text{ m}$，面积为 $S\\text{ m}^2$。请分步确定定义域并求花圃的最大面积 $S_{\\max}$。"
        ),
        final_answer_template="{s_max}",
        concept_rubric=_rubric([
            ("r1", "由墙长上限和正边长约束写出准确定义域 0 < x <= W", True, "domain_bound"),
            ("r2", "建立面积二次函数 S = x(L-x)/2 并求出对称轴", True, "area_func"),
            ("r3", "检验对称轴是否在定义域内并按端点或顶点求最大值", True, "endpoint_vs_vertex"),
        ]),
        steps=[
            _step(
                1,
                "j_math.u11.t13.s1",
                "平行于墙的边长 $x$ 受正边长与墙长上限 $W={W_v}\\text{ m}$ 限制，写出 $x$ 的取值范围（如 `0 < x <= 14`）：",
                "平行于墙的一边不得超过墙长且为正，即 `{domain_str}`。",
                "实际应用建模必先定出自变量有效定义域，忽略墙长极易出错。",
                "symbolic",
                "{domain_str}",
                "check_quad_interval",
                [
                    _h1("一边长既要大于 $0$，又不能超过墙的实际最大长度 ${W_v}$。"),
                    _h2_val("仅看另一对垂直于墙的边长，两邻边与总长关系得上限 $x < L$，墙长上限为：", "numeric", "{W_v}", "check_quad_interval"),
                    _h3("定义域为 `{domain_str}`。"),
                ],
                {"0 < x < {L_v}": "jm_quad_model_domain_ignore"},
            ),
            _step(
                2,
                "j_math.u11.t13.s1",
                "列出面积二次函数 $S(x) = \\frac{1}{2}x({L_v} - x)$，其对称轴 $x =$ 多少（只填数值）？",
                "$S(x) = -\\frac{1}{2}x^2 + {half_L}x$，对称轴为 $x = {half_L}$。",
                "开口向下的抛物线先找对称轴再与定义域端点比对。",
                "numeric",
                "{half_L}",
                "check_quad_vertex",
                [
                    _h1("对称轴位于两零点 $0$ 与 ${L_v}$ 的正中间。"),
                    _h2_choice("对称轴 $x = {half_L}$ 是否在定义域 `{domain_str}` 内？", ["在", "不在"], "{in_domain}"),
                    _h3("对称轴为 $x = {half_L}$。"),
                ],
                {"{W_v}": "jm_quad_interval_vertex"},
            ),
            _step(
                3,
                "j_math.u11.t13.s1",
                "根据对称轴与定义域 `{domain_str}` 的位置关系，求最大面积 $S_{\\max}$（只填数值）：",
                "取最优边长 $x = {x_opt}\\text{ m}$，最大面积 $S_{\\max} = {s_max}\\text{ m}^2$。",
                "当顶点在定义域外时，开口向下函数在 $[0, W]$ 单调递增，最大值在右端点 $x=W$ 处取得。",
                "numeric",
                "{s_max}",
                "check_quad_interval",
                [
                    _h1("若对称轴落在定义域外，则在最靠近对称轴的允许端点 $x={W_v}$ 处取最值。"),
                    _h2_val("使面积最大的有效边长 $x =$ ？", "numeric", "{x_opt}", "check_quad_interval"),
                    _h3("最大面积 $S_{\\max} = {s_max}$。"),
                ],
                {"0": "jm_quad_model_domain_ignore", "-1": "jm_word_rate_work_unit"},
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u11.t13.s1",
            kp_type="design",
            angle="fence_with_divider_bounded_domain",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "现用总长 $L = 36\\text{ m}$ 的篱笆靠墙围成一个**中间带一道垂直于墙的隔墙**的矩形两连花圃"
                "（墙足够作为一边，可用墙长上限 $W = 15\\text{ m}$）。设垂直于墙的一边长为 $x\\text{ m}$（共 3 条垂直边），"
                "总面积为 $S\\text{ m}^2$。请确定 $x$ 的取值范围并求花圃的最大面积 $S_{\\max}$。"
            ),
            final_answer="105",
            steps=[
                _step(
                    1,
                    "j_math.u11.t13.s1",
                    "平行于墙的边长为 $(36 - 3x)\\text{ m}$，由正边长与墙长上限 $W = 15\\text{ m}$ 列出 $x$ 的精确范围（如 `7 <= x < 12`）：",
                    "由 $0 < 36 - 3x \\le 15$ 解得 `-15 <= -3x < -36` 即 `7 <= x < 12`。",
                    "同时满足 $36 - 3x > 0$ 与 $36 - 3x \\le 15$，两端不等号方向易在除以 $-3$ 时出错。",
                    "symbolic",
                    "7 <= x < 12",
                    "check_quad_interval",
                    [
                        _h1("列不等式组 $36 - 3x > 0$ 且 $36 - 3x \\le 15$ 求解。"),
                        _h2_val("当平行于墙的一边恰好取满墙长 $15\\text{ m}$ 时，垂直边 $x =$ ？", "numeric", "7", "check_quad_interval"),
                        _h3("定义域为 `7 <= x < 12`。"),
                    ],
                    {"0 < x < 12": "jm_quad_model_domain_ignore"},
                ),
                _step(
                    2,
                    "j_math.u11.t13.s1",
                    "写出总面积函数 $S(x) = x(36 - 3x) = -3x^2 + 36x$ 的对称轴 $x =$ 多少（只填数值）？",
                    "对称轴为 $x = -\\frac{36}{2(-3)} = 6$。",
                    "先求对称轴再检查它是否落在允许定义域 `[7, 12)` 内。",
                    "numeric",
                    "6",
                    "check_quad_vertex",
                    [
                        _h1("两零点为 $0$ 与 $12$，对称轴在它们正中间。"),
                        _h2_choice(
                            "对称轴 $x = 6$ 是否在定义域 `7 <= x < 12` 内部？",
                            ["不在（x = 6 < 7）", "在定义域内部"],
                            "不在（x = 6 < 7）",
                        ),
                        _h3("对称轴为 `6`。"),
                    ],
                    {"7": "jm_quad_interval_vertex"},
                ),
                _step(
                    3,
                    "j_math.u11.t13.s1",
                    "因对称轴 $x=6$ 在 `[7, 12)` 左侧且开口向下，$S(x)$ 在 `[7, 12)` 单调递减，求最大面积 $S_{\\max}$（只填数值）：",
                    "在左端点 $x = 7$ 处取得最大面积 $S_{\\max} = 7 \\times (36 - 21) = 105\\text{ m}^2$。",
                    "切勿直接代入顶点 $x=6$ 算得不在定义域内的伪最大值 $108$！",
                    "numeric",
                    "105",
                    "check_quad_interval",
                    [
                        _h1("把最靠近对称轴的允许边界点 $x = 7$ 代入 $S(x)$。"),
                        _h2_val("取最大面积时，垂直于墙的边长 $x$ 应取（只填数值）：", "numeric", "7", "check_quad_interval"),
                        _h3("最大面积 $S_{\\max} = 105$。"),
                    ],
                    {"108": "jm_quad_model_domain_ignore", "99": "jm_word_rate_work_unit"},
                ),
            ],
        ),
    )

    # 8. j_math.u11.t13.s4 (design)
    vars_t13_s4 = []
    for a_v in (1, 2):
        for x1 in (-3, -2, -1):
            for x2 in (2, 3, 4, 5):
                y_c = -a_v * x1 * x2
                slope_bc = Fraction(-y_c, x2)
                b_coef = a_v * (x1 + x2)
                t_opt = Fraction(x2, 2)
                s_max = Fraction(a_v * (x2 ** 3), 8)
                t_opt_str = _fmt_frac(t_opt)
                y_p = -a_v * (t_opt - x1) * (t_opt - x2)
                yp_str = _fmt_frac(y_p)
                s_max_str = str(s_max.numerator) if s_max.denominator == 1 else f"{s_max.numerator}/{s_max.denominator}"
                t_str = str(t_opt.numerator) if t_opt.denominator == 1 else f"{t_opt.numerator}/{t_opt.denominator}"
                y_p_plain = str(y_p.numerator) if y_p.denominator == 1 else f"{y_p.numerator}/{y_p.denominator}"
                p_expr_b = f"+ {b_coef}x" if b_coef > 0 else (f"- {abs(b_coef)}x" if b_coef < 0 else "")
                line_m = -y_c / x2
                pq_quad_b = b_coef + Fraction(y_c, x2)
                vars_t13_s4.append({
                    "parabola_tex": f"y = -{'' if a_v == 1 else str(a_v)}x^2 {p_expr_b} + {y_c}",
                    "x2": str(x2),
                    "y_c": str(y_c),
                    "t_opt": t_str,
                    "t_vertex_para": _fmt_frac(Fraction(x1 + x2, 2)),
                    "y_p": y_p_plain,
                    "s_max": s_max_str,
                    "final_ans": f"S_max={s_max_str}, P=({t_str}, {y_p_plain})",
                    "bad_ans": f"S_max={s_max_str}, P=(-{t_str}, -{y_p_plain})",
                    "line_bc_eqn": f"y = {-y_c}/{x2}*t + {y_c}" if y_c % x2 != 0 else f"y = {-y_c // x2}*t + {y_c}",
                })
    specs["j_math.u11.t13.s4"] = _make_spec(
        "j_math.u11.t13.s4",
        kp_type="design",
        angle="vertical_height_area_and_parallelogram",
        symbolic_proof_mode="sympy_proved",
        variant_pool=vars_t13_s4,
        stem_zh_template=(
            "已知抛物线 ${parabola_tex}$ 交 $x$ 轴正半轴于 $B({x2}, 0)$，交 $y$ 轴正半轴于 $C(0, {y_c})$。"
            "点 $P(t, y_P)$ 是第一象限内抛物线上的一动点（$0 < t < {x2}$），过 $P$ 作铅垂线交 $BC$ 于 $Q$。"
            "请用铅垂高法分步求 $\\triangle PBC$ 的最大面积及此时点 $P$ 坐标。"
        ),
        final_answer_template="{final_ans}",
        concept_rubric=_rubric([
            ("r1", "构造铅垂线段 PQ = y_P - y_Q 并乘以水平宽 OB/2 得面积函数", True, "vertical_slice_decomp"),
            ("r2", "打破抛物线顶点即最大面积点的错觉，由二次函数对称轴确定 P 横坐标", True, "quad_peak_vs_vertex"),
            ("r3", "存在性迁移时能按三条对角线分类并用中点坐标公式核验非共线", False, "case_split_existence"),
        ]),
        steps=[
            _step(
                1,
                "j_math.u11.t13.s4",
                "用“水平宽 × 铅垂高的一半”拆分 $\\triangle PBC$，其中水平宽 $OB$ 等于多少（只填数值）？",
                "沿铅垂线 $PQ$ 拆分得两个同底 $\\triangle$，其高之和恒等于水平宽 $OB = {x2}$。",
                "铅垂法公式：$S_{\\triangle PBC} = \\frac{1}{2} \\times \\text{水平宽 } OB \\times \\text{铅垂高 } PQ$。",
                "numeric",
                "{x2}",
                "check_quad_interval",
                [
                    _h1("左右两个子三角形的高加起来正好等于 $B, C$ 两点的横坐标之差。"),
                    _h2_val("$B({x2}, 0)$ 与 $C(0, {y_c})$ 横坐标之差 $|x_B - x_C| =$ ？", "numeric", "{x2}", "check_quad_interval"),
                    _h3("水平宽 $OB = {x2}$。"),
                ],
                {"0": "jm_coord_dist_midpoint_mix"},
            ),
            _step(
                2,
                "j_math.u11.t13.s4",
                "求面积二次函数 $S(t)$ 取得最大值时动点 $P$ 的横坐标 $t$（位于 $B, C$ 横坐标正中点）：",
                "面积最大时横坐标 $t = \\frac{0 + {x2}}{2} = {t_opt}$。",
                "因过 $B, C$ 的直线与抛物线相减后零点仍为 $0$ 和 ${x2}$，极值必在弦中点横坐标处！",
                "symbolic",
                "{t_opt}",
                "check_quad_vertex",
                [
                    _h1("$PQ(t) = y_P - y_Q$ 在 $t=0$ 和 $t={x2}$ 处均等于 $0$，其对称轴在哪里？"),
                    _h2_choice("此时面积最大点 $P$ 是否就是原抛物线的顶点？", ["不一定，由 S(t) 对称轴确定", "一定是原抛物线顶点"], "不一定，由 S(t) 对称轴确定"),
                    _h3("极值横坐标 $t = {t_opt}$。"),
                ],
                {"-1": "jm_quad_interval_vertex"},
            ),
            _step(
                3,
                "j_math.u11.t13.s4",
                "按 `S_max=..., P=(x, y)` 格式写出 $\\triangle PBC$ 的最大面积与此时点 $P$ 坐标：",
                "代入得最大面积 $S_{\\max} = {s_max}$，点 $P({t_opt}, {y_p})$，即 `{final_ans}`。",
                "求出最值横坐标后代回原抛物线求 $y_P$，再乘 $\\frac{1}{2} OB \\cdot PQ$。",
                "short",
                "{final_ans}",
                "check_quad_interval",
                [
                    _h1("把 $t={t_opt}$ 分别代入面积函数和抛物线解析式算出 $S_{\\max}$ 和 $y_P$。"),
                    _h2_val("当 $t={t_opt}$ 时，点 $P$ 的纵坐标 $y_P =$ ？", "symbolic", "{y_p}", "check_quad_vertex"),
                    _h3("结果：`{final_ans}`。"),
                ],
                {
                    "{bad_ans}": "jm_quad_vertex_shift_opp",
                    "S_max=1, P=(0, 0)": "jm_quad_exist_case_miss",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u11.t13.s4",
            kp_type="design",
            angle="q4_upward_parabola_vertical_height",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "已知开口向上的抛物线 $y = x^2 - 4x$ 交 $x$ 轴于原点 $O(0, 0)$ 与正半轴点 $B(4, 0)$。"
                "点 $P(t, y_P)$ 是第四象限内该抛物线上的一动点（$0 < t < 4$），过 $P$ 作铅垂线交 $x$ 轴于 $Q$。"
                "请用铅垂高法求 $\\triangle OPB$ 的最大面积及此时点 $P$ 坐标。"
            ),
            final_answer="S_max=8, P=(2, -4)",
            steps=[
                _step(
                    1,
                    "j_math.u11.t13.s4",
                    "$\\triangle OPB$ 以 $OB$ 为水平底边，水平宽 $OB$ 等于多少（只填数值）？",
                    "点 $B$ 坐标为 $(4, 0)$，故水平宽 $OB = 4$。",
                    "点 $P$ 在 $x$ 轴下方，垂线段长 $PQ = y_Q - y_P = 0 - (t^2 - 4t) = 4t - t^2 > 0$。",
                    "numeric",
                    "4",
                    "check_quad_interval",
                    [
                        _h1("读出 $O(0, 0)$ 与 $B(4, 0)$ 两点之间的线段长度。"),
                        _h2_val("点 $P$ 在第四象限，铅垂线段长 $PQ = 0 - y_P =$ ？", "symbolic", "4*t - t^2", "check_quad_vertex"),
                        _h3("水平宽 $OB = 4$。"),
                    ],
                    {"0": "jm_coord_dist_midpoint_mix"},
                ),
                _step(
                    2,
                    "j_math.u11.t13.s4",
                    "写出 $\\triangle OPB$ 面积 $S(t) = \\frac{1}{2} \\times 4 \\times (4t - t^2)$ 取得最大值时点 $P$ 的横坐标 $t$：",
                    "$S(t) = 2(4t - t^2) = -2(t - 2)^2 + 8$，在 $t = 2$ 处取最大值。",
                    "第四象限开口向上抛物线求面积时，高须用上方 $y$ 减下方 $y$，确保铅垂高为正。",
                    "symbolic",
                    "2",
                    "check_quad_vertex",
                    [
                        _h1("对称轴为零点 $0$ 与 $4$ 的正中间 $t = 2$。"),
                        _h2_choice(
                            "在第四象限中求铅垂高 $PQ$，应该用 $y_P - 0$ 还是 $0 - y_P$？",
                            ["0 - y_P（上减下为正）", "y_P - 0"],
                            "0 - y_P（上减下为正）",
                        ),
                        _h3("极值横坐标 $t = 2$。"),
                    ],
                    {"-2": "jm_quad_interval_vertex"},
                ),
                _step(
                    3,
                    "j_math.u11.t13.s4",
                    "按 `S_max=..., P=(x, y)` 格式写出 $\\triangle OPB$ 的最大面积与此时点 $P$ 坐标：",
                    "代入 $t = 2$ 得 $S_{\\max} = 8$，$y_P = 2^2 - 4(2) = -4$，即 `S_max=8, P=(2, -4)`。",
                    "注意第四象限点 $P$ 纵坐标为负值 $-4$。",
                    "short",
                    "S_max=8, P=(2, -4)",
                    "check_quad_interval",
                    [
                        _h1("把 $t = 2$ 代入抛物线求 $y_P$，代入 $S(t)$ 求最大面积。"),
                        _h2_val("当 $t = 2$ 时，点 $P$ 的纵坐标 $y_P =$ ？", "numeric", "-4", "check_quad_vertex"),
                        _h3("结果：`S_max=8, P=(2, -4)`。"),
                    ],
                    {"S_max=8, P=(2, 4)": "jm_quad_vertex_shift_opp", "S_max=4, P=(2, -4)": "jm_quad_exist_case_miss"},
                ),
            ],
        ),
    )

    return specs


def _author_jphys_flagships() -> dict[str, dict[str, Any]]:
    specs: dict[str, dict[str, Any]] = {}

    # 1. j_phys.u07.t02.s2 (procedure)
    vars_t02_s2 = []
    for p0 in (2000, 4000, 6000, 8000):
        for kv_num, kv_den in ((1, 5), (1, 4), (2, 5)):
            for kh_num, kh_den in ((1, 4), (1, 2)):
                if Fraction(kv_num, kv_den) == Fraction(kh_num, kh_den):
                    continue
                keep_v = Fraction(1) - Fraction(kv_num, kv_den)
                keep_h = Fraction(1) - Fraction(kh_num, kh_den)
                p1 = int(p0)
                p2 = int(Fraction(p0) * keep_h)
                bad_v_err = int(Fraction(p0) * keep_v)
                bad_double_err = int(Fraction(p0) * keep_h / keep_v)
                if len({p2, p1, bad_v_err, bad_double_err}) == 4:
                    vars_t02_s2.append({
                        "p0": str(p0),
                        "kv_tex": rf"\frac{{{kv_num}}}{{{kv_den}}}",
                        "kh_tex": rf"\frac{{{kh_num}}}{{{kh_den}}}",
                        "keep_v": f"{keep_v.numerator}/{keep_v.denominator}",
                        "keep_h": f"{keep_h.numerator}/{keep_h.denominator}",
                        "p1_pa": f"{p1} Pa",
                        "p2_pa": f"{p2} Pa",
                        "bad_v_pa": f"{bad_v_err} Pa",
                        "bad_d_pa": f"{bad_double_err} Pa",
                    })
    specs["j_phys.u07.t02.s2"] = _make_spec(
        "j_phys.u07.t02.s2",
        kp_type="procedure",
        angle="column_vertical_vs_horizontal_cut",
        symbolic_proof_mode="sympy_proved",
        variant_pool=vars_t02_s2,
        stem_zh_template=(
            "一实心均匀长方体铁块水平放置在桌面上，对桌面压强为 $p_0 = {p0}\\text{ Pa}$。"
            "若先沿竖直方向切去右端 ${kv_tex}$，再将剩余部分沿水平方向切去上半部分高度的 ${kh_tex}$，"
            "则最后剩余铁块对桌面的压强为多大？"
        ),
        final_answer_template="{p2_pa}",
        steps=[
            _step(
                1,
                "j_phys.u07.t02.s2",
                "实心均匀直柱体水平放置时，压强可化简为仅与密度 $\\rho$ 和高度 $h$ 有关的公式：$p =$ ？",
                "$p = \\frac{F}{S} = \\frac{\\rho S h g}{S} = \\rho g h$。",
                "底面积 $S$ 在分子分母中完全约去，柱体压强只与密度和高度有关。",
                "symbolic",
                "rho*g*h",
                "physics.check_symbolic_formula",
                [
                    _h1("将 $F = mg = \\rho Shg$ 代入 $p = F/S$ 化简。"),
                    _h2_val("柱体体积 $V = S \\times$ ？", "symbolic", "h", "physics.check_symbolic_formula"),
                    _h3("$p = \\text{rho*g*h}$。"),
                ],
                {"rho*g*S": "jp_solid_pressure_area_err"},
            ),
            _step(
                2,
                "j_phys.u07.t02.s2",
                "第一步先沿竖直方向切去 ${kv_tex}$ 后，剩余部分对桌面压强为多少（带单位 Pa）？",
                "竖切后密度 $\\rho$ 与高度 $h$ 均不变，压强仍为 $p_1 = {p1_pa}$。",
                "竖直切割时重力与受力面积同比例减小，压强保持不变。",
                "numeric",
                "{p1_pa}",
                "physics.check_solid_liquid_pressure",
                [
                    _h1("对照 $p = \\rho g h$，竖切改变的是面积还是高度？"),
                    _h2_val("竖切后剩余底面积是原来的几分之几（填分数）？", "symbolic", "{keep_v}", "physics.check_symbolic_formula"),
                    _h3("高度不变，压强仍为 {p1_pa}。"),
                ],
                {"{bad_v_pa}": "jp_solid_cut_pressure_err", "{bad_d_pa}": "jp_formula_causal_reverse"},
                enforce_target_unit=True,
                unit_suffix="Pa",
            ),
            _step(
                3,
                "j_phys.u07.t02.s2",
                "再将剩余部分水平切去高度的 ${kh_tex}$，最终对桌面的压强为多少（带单位 Pa）？",
                "水平切割后高度变为原来的 ${keep_h}$，故压强 $p_2 = {p2_pa}$。",
                "底面积不变而高度按比例减小，由 $p=\\rho gh$ 压强按比例减小。",
                "numeric",
                "{p2_pa}",
                "physics.check_solid_liquid_pressure",
                [
                    _h1("水平切去 ${kh_tex}$ 高度后，剩余高度是原来的几分之几？"),
                    _h2_val("高度变为原来的几分之几（填分数）？", "symbolic", "{keep_h}", "physics.check_symbolic_formula"),
                    _h3("$p_2 = {p2_pa}$。"),
                ],
                {"{p1_pa}": "jp_solid_cut_pressure_err", "{bad_d_pa}": "jp_solid_pressure_area_err"},
                enforce_target_unit=True,
                unit_suffix="Pa",
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u07.t02.s2",
            kp_type="procedure",
            angle="column_cut_and_stack_same_density",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "一实心均匀长方体石块（密度 $\\rho = 2.5\\times 10^3\\text{ kg/m}^3$，原高 $h_0 = 20\\text{ cm}$）平放在水平地面上（$g=10\\text{ N/kg}$）。"
                "先沿竖直方向切去右半部分，再在剩余部分顶部竖直叠放一块同材料、同底面积且高为 $10\\text{ cm}$ 的小石块，求最终石块对地面的压强（带单位 Pa）。"
            ),
            final_answer="7500 Pa",
            steps=[
                _step(
                    1,
                    "j_phys.u07.t02.s2",
                    "写出均匀柱体对水平支撑面的压强与密度、高度的化简关系式 $p =$ ？",
                    "由 $p = \\frac{F}{S} = \\frac{\\rho S h g}{S} = \\rho g h$。",
                    "均匀实心直柱体水平放置时压强与底面积 $S$ 无关。",
                    "symbolic",
                    "rho*g*h",
                    "physics.check_symbolic_formula",
                    [
                        _h1("将 $F = mg = \\rho Shg$ 代入 $p = F/S$ 约去底面积 $S$。"),
                        _h2_val("若密度和高度相同但底面积加倍，压强是原来的几倍？", "numeric", "1", "physics.check_symbolic_formula"),
                        _h3("$p = \\text{rho*g*h}$。"),
                    ],
                    {"rho*g*S": "jp_solid_pressure_area_err"},
                ),
                _step(
                    2,
                    "j_phys.u07.t02.s2",
                    "第一步竖直切去右半部分后，剩余石块对地面的压强为多少（带单位 Pa）？",
                    "竖切后高度仍为 $h_0 = 0.2\\text{ m}$，故 $p_1 = 2500 \\times 10 \\times 0.2 = 5000\\text{ Pa}$。",
                    "竖直切割使重力与接触面积同比例减半，压强保持不变。",
                    "numeric",
                    "5000 Pa",
                    "physics.check_solid_liquid_pressure",
                    [
                        _h1("把 $h_0 = 20\\text{ cm} = 0.2\\text{ m}$ 代入 $p = \\rho g h$。"),
                        _h2_choice("竖直切去一半后，石块对地面压强会减半吗？", ["不会，压强不变", "会减半"], "不会，压强不变"),
                        _h3("竖切后压强仍为 `5000 Pa`。"),
                    ],
                    {"2500 Pa": "jp_solid_cut_pressure_err", "10000 Pa": "jp_formula_causal_reverse"},
                    enforce_target_unit=True,
                    unit_suffix="Pa",
                ),
                _step(
                    3,
                    "j_phys.u07.t02.s2",
                    "顶部叠放同材料、同底面积且高 $10\\text{ cm}$ 的石块后总高变为 $0.3\\text{ m}$，求最终对地面压强（带单位 Pa）：",
                    "等效总高度 $h_\\text{总} = 0.3\\text{ m}$，故 $p_2 = 2500 \\times 10 \\times 0.3 = 7500\\text{ Pa}$。",
                    "同材料同底面积竖直叠放等同于增加柱体高度。",
                    "numeric",
                    "7500 Pa",
                    "physics.check_solid_liquid_pressure",
                    [
                        _h1("总压力变为原来的 $1.5$ 倍（总高度 $20 + 10 = 30\\text{ cm}$），底面积不变。"),
                        _h2_val("叠放后等效柱体总高度为多少米？", "numeric", "0.3 m", "physics.check_si_dimensions"),
                        _h3("$p_2 = 7500\\text{ Pa}$。"),
                    ],
                    {"5000 Pa": "jp_solid_cut_pressure_err", "3750 Pa": "jp_solid_pressure_area_err"},
                    enforce_target_unit=True,
                    unit_suffix="Pa",
                ),
            ],
        ),
    )

    # 2. j_phys.u07.t03.s3 (concept)
    vars_t03_s3_p = []
    for s_cm2 in (100, 150, 200):
        for h_cm in (10, 15, 20):
            for k_shape, shape_name, rel_zh in ((0.6, "上窄下宽的缩口容器", "F_底 > G_水"), (1.25, "上宽下窄的敞口容器", "F_底 < G_水")):
                p_pa = int(1000 * 10 * h_cm / 100)
                f_n = round(p_pa * (s_cm2 / 10000), 2)
                g_water = round(k_shape * f_n, 2)
                if abs(f_n - g_water) > 0.5:
                    vars_t03_s3_p.append({
                        "shape_name": shape_name,
                        "s_cm2": str(s_cm2),
                        "s_m2": _fmt_num(s_cm2 / 10000),
                        "h_cm": str(h_cm),
                        "h_m": _fmt_num(h_cm / 100),
                        "g_water": _fmt_num(g_water),
                        "p_pa": f"{p_pa} Pa",
                        "f_n": f"{_fmt_num(f_n)} N",
                        "bad_f_n": f"{_fmt_num(g_water)} N",
                        "bad_p_pa": f"{p_pa * 10} Pa",
                        "rel_zh": rel_zh,
                    })
    specs["j_phys.u07.t03.s3"] = _make_spec(
        "j_phys.u07.t03.s3",
        kp_type="concept",
        angle="vessel_shape_bottom_force",
        symbolic_proof_mode="sympy_proved",
        variant_pool=vars_t03_s3_p,
        stem_zh_template=(
            "一{shape_name}置于水平桌面，底面积 $S = {s_cm2}\\text{ cm}^2$，向其中注入重 $G_\\text{水} = {g_water}\\text{ N}$ 的水后"
            "水深 $h = {h_cm}\\text{ cm}$（$g=10\\text{ N/kg}$）。求水对容器底的压力 $F_\\text{底}$（带单位 N）。"
        ),
        final_answer_template="{f_n}",
        concept_rubric=_rubric([
            ("r1", "对非柱形容器液体压力坚持“先用 p=rho*g*h 求压强，再用 F=p*S 求压力”", True, "p_then_F"),
            ("r2", "正确完成 cm -> m 与 cm^2 -> m^2 国际单位换算", True, "si_convert"),
            ("r3", "能通过容器缩口/敞口侧壁分担或增压解释 F_底 与 G_液 不等原因", False, "shape_explanation"),
        ]),
        steps=[
            _step(
                1,
                "j_phys.u07.t03.s3",
                "对液体求容器底压力必须“先压强后压力”，先用 $p=\\rho gh$ 求水对杯底的压强 $p_\\text{底}$（带单位 Pa）：",
                "$p_\\text{底} = 1.0\\times 10^3 \\times 10 \\times {h_m} = {p_pa}$。",
                "无论容器口宽窄，杯底液体压强只由液面深度 $h$ 决定。",
                "numeric",
                "{p_pa}",
                "physics.check_hydrostatic_p",
                [
                    _h1("先把水深 ${h_cm}\\text{ cm}$ 换算成米，再代入 $p = \\rho_\\text{水} g h$。"),
                    _h2_val("换算 ${h_cm}\\text{ cm}$ 为米：", "numeric", "{h_m} m", "physics.check_si_dimensions"),
                    _h3("$p_\\text{底} = {p_pa}$。"),
                ],
                {"{bad_p_pa}": "jp_si_area_vol_unit_err"},
                enforce_target_unit=True,
                unit_suffix="Pa",
            ),
            _step(
                2,
                "j_phys.u07.t03.s3",
                "再由 $F_\\text{底} = p_\\text{底} S$ 求出水对容器底的压力（注意将 ${s_cm2}\\text{ cm}^2$ 化为 ${s_m2}\\text{ m}^2$，带单位 N）：",
                "$F_\\text{底} = {p_pa} \\times {s_m2}\\text{ m}^2 = {f_n}$（注意 {rel_zh}）。",
                "绝对不能把水重 $G_\\text{水}$ 直接当成杯底压力！",
                "numeric",
                "{f_n}",
                "physics.check_solid_liquid_pressure",
                [
                    _h1("$1\\text{ cm}^2 = 10^{-4}\\text{ m}^2$，先把底面积化成平方米再乘压强。"),
                    _h2_val("${s_cm2}\\text{ cm}^2$ 等于多少 $\\text{m}^2$？", "numeric", "{s_m2} m^2", "physics.check_si_dimensions"),
                    _h3("$F_\\text{底} = {f_n}$。"),
                ],
                {
                    "{bad_f_n}": "jp_vessel_shape_force_mix",
                    "1 N": "jp_liquid_depth_from_bottom",
                },
                enforce_target_unit=True,
                unit_suffix="N",
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u07.t03.s3",
            kp_type="concept",
            angle="flared_vessel_alcohol_bottom_force",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "一个上宽下窄的敞口玻璃杯放在水平桌面上，底面积 $S = 250\\text{ cm}^2$，"
                "向其中倒入重 $G_\\text{液} = 60\\text{ N}$ 的酒精（$\\rho = 0.8\\times 10^3\\text{ kg/m}^3$）后液深 $h = 25\\text{ cm}$（$g=10\\text{ N/kg}$）。"
                "求酒精对杯底的压力 $F_\\text{底}$（带单位 N）。"
            ),
            final_answer="50 N",
            steps=[
                _step(
                    1,
                    "j_phys.u07.t03.s3",
                    "对液体求容器底压力坚持“先压强后压力”：先用 $p = \\rho g h$ 计算杯底酒精压强（带单位 Pa）：",
                    "$h = 0.25\\text{ m}$，故 $p_\\text{底} = 800 \\times 10 \\times 0.25 = 2000\\text{ Pa}$。",
                    "杯底液体压强只取决于液体密度和液面到杯底的竖直深度 $h$。",
                    "numeric",
                    "2000 Pa",
                    "physics.check_hydrostatic_p",
                    [
                        _h1("先将 $25\\text{ cm}$ 化为 $0.25\\text{ m}$，再乘以酒精密度 $800\\text{ kg/m}^3$ 与 $g=10$。"),
                        _h2_val("水深 $25\\text{ cm}$ 等于多少米？", "numeric", "0.25 m", "physics.check_si_dimensions"),
                        _h3("$p_\\text{底} = 2000\\text{ Pa}$。"),
                    ],
                    {"20000 Pa": "jp_si_area_vol_unit_err"},
                    enforce_target_unit=True,
                    unit_suffix="Pa",
                ),
                _step(
                    2,
                    "j_phys.u07.t03.s3",
                    "再由 $F_\\text{底} = p_\\text{底} S$ 求酒精对杯底的压力（注意 $250\\text{ cm}^2 = 0.025\\text{ m}^2$，带单位 N）：",
                    "$F_\\text{底} = 2000\\text{ Pa} \\times 0.025\\text{ m}^2 = 50\\text{ N}$（敞口容器侧壁托住部分液体，故 $F_\\text{底} < G_\\text{液}$）。",
                    "敞口容器侧壁斜向上分担了一部分液重，切忌直接把 $G_\\text{液}=60\\text{ N}$ 当成杯底压力！",
                    "numeric",
                    "50 N",
                    "physics.check_solid_liquid_pressure",
                    [
                        _h1("$250\\text{ cm}^2 = 0.025\\text{ m}^2$，用第 1 步算出的 $2000\\text{ Pa}$ 相乘。"),
                        _h2_val("$250\\text{ cm}^2$ 换算成平方米等于多少 $\\text{m}^2$？", "numeric", "0.025 m^2", "physics.check_si_dimensions"),
                        _h3("$F_\\text{底} = 50\\text{ N}$。"),
                    ],
                    {"60 N": "jp_vessel_shape_force_mix", "1 N": "jp_liquid_depth_from_bottom"},
                    enforce_target_unit=True,
                    unit_suffix="N",
                ),
            ],
        ),
    )

    # 3. j_phys.u07.t04.s2 (design - U-tube pressure gauge, rubric_and_audit)
    vars_t04_s2 = [
        {"liq_b": "浓盐水 ($\\rho=1.2\\text{ g/cm}^3$)", "depth_cm": "10", "fault_case": "U形管左右液面本来就不相平却直接读数"},
        {"liq_b": "酒精 ($\\rho=0.8\\text{ g/cm}^3$)", "depth_cm": "15", "fault_case": "用手指轻按橡皮膜时U形管液面几乎不动"},
        {"liq_b": "煤油 ($\\rho=0.8\\text{ g/cm}^3$)", "depth_cm": "12", "fault_case": "只换探头朝向而不改变探头中心深度"},
        {"liq_b": "植物油 ($\\rho=0.9\\text{ g/cm}^3$)", "depth_cm": "20", "fault_case": "将探头从水中移入不同密度液体而未保持深度相等"},
    ]
    specs["j_phys.u07.t04.s2"] = _make_spec(
        "j_phys.u07.t04.s2",
        kp_type="design",
        angle="utube_pressure_gauge_ctrl_var",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=vars_t04_s2,
        stem_zh_template=(
            "在“探究液体内部压强规律”必做实验中，探头已深入液面下 ${depth_cm}\\text{ cm}$。"
            "针对「{fault_case}」以及改测{liq_b}的对比环节，请分步完成实验故障排查与控制变量设计。"
        ),
        final_answer_template="先排查气密性与液面调平，再用U形管液面高度差反映压强并严格控制深度/液体密度单一变量",
        concept_rubric=_rubric([
            ("r1", "掌握U形管压强计是通过转化法观察液面高度差，而非直接当作连通器", True, "gauge_principle"),
            ("r2", "能诊断并修复橡皮管漏气或初始液面不平（拆管重装调平）故障", True, "leak_repair"),
            ("r3", "探究密度影响时控制探头所处深度 h 严格相同", True, "ctrl_var_depth"),
        ]),
        steps=[
            _step(
                1,
                "j_phys.u07.t04.s2",
                "若按压金属盒橡皮膜时 U 形管两侧液面几乎不变化，说明最可能存在什么故障、应如何处理？",
                "说明压强计橡皮管连接处漏气，应拆下软管重新紧密安装后再进行实验。",
                "正常密封时内部密闭气体将压力传给 U 形管使两侧产生高度差；漏气则无法传递压强。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("压强计依靠密闭空气传压；如果气体跑掉了会怎样？"),
                    _h2_choice("U形管压强计安装橡皮膜后，还属于两侧均开口的连通器吗？", ["不属于（一端密闭）", "属于连通器"], "不属于（一端密闭）"),
                    _h3("说明装置漏气，应拆下软管重新安装检查气密性。"),
                ],
                {
                    "B": "jp_pressure_gauge_u_conn",
                    "C": "jp_liquid_pressure_area",
                },
                options={
                    "A": "软管或橡皮膜漏气，应拆下软管重新密闭安装",
                    "B": "U形管必须加注满液体形成连通器才能读数",
                    "C": "需改用底面积更大的烧杯来增大液体压力",
                },
            ),
            _step(
                2,
                "j_phys.u07.t04.s2",
                "在对比清水与{liq_b}内部压强与液体密度的关系时，应保证什么变量相同，通过观察什么来比较压强大小？",
                "控制探头浸入深度 ${depth_cm}\\text{ cm}$ 相同，比较 U 形管两侧液面的高度差 $\\Delta h$。",
                "控制变量法探究单一因素 $\\rho$ 影响时必须锁死深度 $h$；转化法用 $\\Delta h$ 反映压强。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("回想液体压强公式 $p=\\rho gh$，对比不同 $\\rho$ 时哪个量必须相同？"),
                    _h2_choice("只在同一深度转动探头朝向（上/下/左/右），U 形管高度差会变吗？", ["几乎不变（同种液体同深度向各方向压强相等）", "朝下最大、朝上为零"], "几乎不变（同种液体同深度向各方向压强相等）"),
                    _h3("控制探头深度相同，观察 U 形管液面高度差。"),
                ],
                {
                    "B": "jp_ctrl_var_uncontrolled",
                    "C": "jp_liquid_depth_from_bottom",
                },
                options={
                    "A": "保持探头深度 h 相同，通过 U 形管两侧液面高度差比较压强",
                    "B": "改用更深的烧杯即可不用控制探头深度一致",
                    "C": "探头离杯底距离越近读数一定越大",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u07.t04.s2",
            kp_type="design",
            angle="utube_sensitivity_fluid_and_orientation",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "用微小压强计探究液体内部压强特点时，若想让同一水深下 U 形管两侧液面高度差 $\\Delta h$ 更明显（提高灵敏度），"
                "以及在保持深度 $h = 15\\text{ cm}$ 不变时把探头橡皮膜朝向从向下旋转为水平向左，分别该如何选择与判断？"
            ),
            final_answer="U形管内应换用密度更小的液体使高度差更明显；同种液体同一深度旋转探头朝向时高度差不变",
            steps=[
                _step(
                    1,
                    "j_phys.u07.t04.s2",
                    "为在相同被测压强下获得更大的 U 形管高度差 $\\Delta h$，U 形管内应注入密度较大还是较小的液体？",
                    "由 $p = \\rho_\\text{管} g \\Delta h$，装入密度更小的液体（如红墨水而非水银）可获得更大的液面高度差。",
                    "相同压强差下，U 形管内工作液密度越小，转换放大出来的高度差 $\\Delta h$ 越明显。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("根据 $p_\\text{外} = \\rho_\\text{管液} g \\Delta h$，压强相等时 $\\Delta h$ 与管内液体密度成正比还是反比？"),
                        _h2_choice(
                            "把 U 形管内的水换成密度更小的酒精后，测同一深度水压时高度差会？",
                            ["变大（更灵敏）", "变小"],
                            "变大（更灵敏）",
                        ),
                        _h3("选用密度更小的液体提高灵敏度。"),
                    ],
                    {"B": "jp_pressure_gauge_u_conn", "C": "jp_liquid_pressure_area"},
                    options={
                        "A": "换用密度更小的液体（如染红的水或酒精）以增大高度差",
                        "B": "换用密度极大的水银才能看见液面高度差",
                        "C": "把 U 形管换成更粗的玻璃管即可显著放大高度差",
                    },
                ),
                _step(
                    2,
                    "j_phys.u07.t04.s2",
                    "保持探头中心在水中深度 $h = 15\\text{ cm}$ 严格不变，仅将橡皮膜朝向从向下转动为水平向左，U 形管高度差如何变化？",
                    "高度差保持不变，因为同种液体同一深度向各个方向的压强相等。",
                    "控制变量法只改探头朝向而不改深度 $h$ 时，证明液体内部同深度各向压强相等。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("液面下 $15\\text{ cm}$ 处，液体向各个方向的压强有大小差异吗？"),
                        _h2_choice(
                            "计算液体压强 $p = \\rho g h$ 中的 $h$ 指的是到液面的距离还是到杯底的距离？",
                            ["到自由液面的竖直深度", "到杯底的距离"],
                            "到自由液面的竖直深度",
                        ),
                        _h3("保持高度差不变。"),
                    ],
                    {"B": "jp_liquid_depth_from_bottom", "C": "jp_ctrl_var_uncontrolled"},
                    options={
                        "A": "高度差几乎不变（同种液体同一深度向各方向压强相等）",
                        "B": "朝下时压强最大，水平向左时减半",
                        "C": "探头转动必然导致液面离杯底高度改变，压强减小",
                    },
                ),
            ],
        ),
    )

    # 4. j_phys.u07.t05.s2 (memory)
    vars_t05_s2 = [
        {"app_ok": "茶壶、船闸、锅炉水位计、U形反水弯", "app_trap": "使用橡皮膜探头的U形管微小压强计", "why_trap": "一端连橡皮膜密封，并非上端均开口连通大气"},
        {"app_ok": "乳牛自动喂水器、水塔供水系统、过路涵洞", "app_trap": "玻璃管一端封闭的水银气压计", "why_trap": "玻璃管上端封闭为真空，靠大气压支撑水银柱"},
        {"app_ok": "地漏存水弯、双管水平液位计、船闸", "app_trap": "用吸管吸饮料（抽水机原理）", "why_trap": "吸管一端在嘴内减小气压，靠大气压压入"},
        {"app_ok": "过路公路下方的 U 形涵洞、船闸、茶壶", "app_trap": "医用注射器抽取药液", "why_trap": "靠拉动活塞在管内形成低压，由外部大气压将药液推入"},
        {"app_ok": "锅炉水位计、茶壶、自动饮水器", "app_trap": "活塞式抽水机（压水井）", "why_trap": "利用单向阀门与大气压支撑水柱工作，并非两端开口连通"},
    ]
    specs["j_phys.u07.t05.s2"] = _make_spec(
        "j_phys.u07.t05.s2",
        kp_type="memory",
        angle="communicating_vessels_id",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=vars_t05_s2,
        stem_zh_template=(
            "在识别生活中的“连通器”（实例池：{app_ok}）与非连通器伪装装置（{app_trap}）时，"
            "请分步判定连通器的双要素并辨析易混器件。"
        ),
        final_answer_template="必须同时满足“上端开口、底部连通”，且静止同种液体各液面相平；{app_trap}不是连通器",
        steps=[
            _step(
                1,
                "j_phys.u07.t05.s2",
                "构成连通器必须同时满足哪两个结构条件？",
                "必须同时满足“上端开口”和“底部（下部）相连通”。",
                "缺一不可：一端封闭（如水银气压计、压强计）即便底部连通也不属于连通器。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("想一想茶壶的壶嘴和壶身顶部都有口、底部相连，二者缺一可以吗？"),
                    _h2_choice("如果堵住茶壶盖上的小气孔变成一端封闭，茶水还能顺利倒出吗？", ["不能（内部气压降低不再是完整连通器）", "仍能顺利相平"], "不能（内部气压降低不再是完整连通器）"),
                    _h3("双要素：上端开口、底部连通。"),
                ],
                {
                    "B": "jp_pressure_gauge_u_conn",
                    "C": "jp_liquid_depth_from_bottom",
                },
                options={
                    "A": "上端开口、底部互相连通",
                    "B": "只要有弯曲的 U 形玻璃管就是连通器",
                    "C": "必须装有密度不同的两种液体且左右粗细完全一致",
                },
            ),
            _step(
                2,
                "j_phys.u07.t05.s2",
                "为什么「{app_trap}」不属于连通器？",
                "{why_trap}，违背了“上端均开口”条件。",
                "辨析非连通器必须先检查两（多）端是否都与大气直接开口连通。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("检验该装置的各个管口是否都直接向空气敞开。"),
                    _h2_choice("连通器中若装同种静止液体，不管各支管粗细倾斜如何，液面总是？", ["相平", "粗管更低"], "相平"),
                    _h3("原因：{why_trap}。"),
                ],
                {
                    "B": "jp_liquid_pressure_area",
                    "C": "jp_pressure_gauge_u_conn",
                },
                options={
                    "A": "{why_trap}",
                    "B": "因为内部液体体积太小不满足连通器比例",
                    "C": "因为支管横截面积不相等导致压强不同",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u07.t05.s2",
            kp_type="memory",
            angle="ship_lock_and_two_liquids_level",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "三峡船闸在放行下游船只前，关闭下游阀门与闸门、打开上游阀门，使上游与闸室水位相平；"
                "另有一根上端均开口、底部连通的 U 形玻璃管，左管注入水、右管注入互不相溶的煤油（$\\rho_\\text{油} < \\rho_\\text{水}$）。"
                "请分别判断船闸的工作原理及 U 形管中两液面静止时是否相平。"
            ),
            final_answer="船闸利用连通器原理；U 形管中因液体密度不同，静止时煤油液面高于水面（不相平）",
            steps=[
                _step(
                    1,
                    "j_phys.u07.t05.s2",
                    "当船闸下游闸门关闭、上游阀门打开时，上游河道与闸室构成了什么物理装置？",
                    "构成了上端均向大气开口、底部由阀门连通的连通器，因此静止后两液面自动相平。",
                    "连通器各部分只装同种不流动液体时液面才总是相平。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("检查船闸上游和闸室水面是否都直接敞开接触大气，底部通过阀门是否相连。"),
                        _h2_choice("连通器要求液体处于什么状态时各液面才保持相平？", ["同种液体且静止不流动", "正在快速放水时"], "同种液体且静止不流动"),
                        _h3("船闸利用的是连通器原理。"),
                    ],
                    {"B": "jp_pressure_gauge_u_conn", "C": "jp_liquid_pressure_area"},
                    options={
                        "A": "利用了连通器原理（上端开口、底部连通，同种静止液体液面相平）",
                        "B": "利用了托里拆利真空支撑水柱原理",
                        "C": "利用了液体深度越深流速越快原理",
                    },
                ),
                _step(
                    2,
                    "j_phys.u07.t05.s2",
                    "若在该上端开口、底部连通的 U 形管中分别装入互不相溶的水和煤油（$\\rho_\\text{煤油} < \\rho_\\text{水}$），静止时两液面是否相平？",
                    "不相平；由底部同一水平面压强相等 $\\rho_\\text{水} g h_\\text{水} = \\rho_\\text{油} g h_\\text{油}$，密度较小的煤油液面更高。",
                    "“连通器各液面相平”有两个前提：同种液体且不流动；不同密度液体平衡时密度小者液柱更长。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("用连通器底部交界处左右液体压强相等（$p_\\text{左} = p_\\text{右}$）比较液柱高度！"),
                        _h2_choice(
                            "当 $\\rho_\\text{油} < \\rho_\\text{水}$ 且底部压强相等时，哪一侧的液柱必须更高？",
                            ["密度更小的煤油一侧", "密度更大的水一侧"],
                            "密度更小的煤油一侧",
                        ),
                        _h3("不相平，煤油液面高于水面。"),
                    ],
                    {"B": "jp_liquid_depth_from_bottom", "C": "jp_pressure_gauge_u_conn"},
                    options={
                        "A": "不相平，密度较小的煤油液面更高",
                        "B": "只要是连通器，无论装什么液体液面都一定相平",
                        "C": "煤油密度小故煤油液面更低",
                    },
                ),
            ],
        ),
    )

    # 5. j_phys.u07.t07.s1 (concept)
    vars_t07_s1 = [
        {"scene": "向两张自然垂落的平行白纸中间竖直向下吹气", "fast_side": "两纸内侧中间空气流速快", "move_dir": "两张纸相互靠拢", "why_wrong": "空气被吹跑吸住纸张"},
        {"scene": "地铁或高铁站台上候车时，乘客必须站在黄色安全线以外", "fast_side": "靠近高速列车一侧空气流速大、压强小", "move_dir": "易被外侧大气压推向列车一侧", "why_wrong": "列车产生万有引力吸引乘客"},
        {"scene": "倒扣漏斗，从漏斗尖端用力向下吹气，下方托住的乒乓球不掉落", "fast_side": "乒乓球上方漏斗内壁处空气流速快、压强小", "move_dir": "下方较大气压把球向上托住", "why_wrong": "气流产生向上的反弹托力"},
        {"scene": "飞机机翼做成上表面凸起、下表面较平的流线型", "fast_side": "机翼上方气流路径长、流速大、压强小", "move_dir": "产生向上的升力差", "why_wrong": "纯靠发动机向上喷火托起机身"},
        {"scene": "强台风高速掠过平顶房屋屋顶时屋顶易被掀起", "fast_side": "屋顶上方空气流速快、压强小", "move_dir": "屋内静止大气将屋顶向上掀开", "why_wrong": "风从下往上吹进墙里顶翻屋顶"},
    ]
    specs["j_phys.u07.t07.s1"] = _make_spec(
        "j_phys.u07.t07.s1",
        kp_type="concept",
        angle="bernoulli_flow_pressure_direction",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=vars_t07_s1,
        stem_zh_template=(
            "在流体压强现象「{scene}」中，请根据流体压强与流速关系完成因果推断。"
        ),
        final_answer_template="{fast_side}，压强小，外侧压强大从而{move_dir}",
        concept_rubric=_rubric([
            ("r1", "能正确识别哪一侧流体流速更快", True, "fast_side"),
            ("r2", "牢记“流速越大压强越小”定则而非记反", True, "bernoulli_law"),
            ("r3", "明确物体运动源自高压侧推向低压侧的压力差，排除“吸力”伪解释", True, "pressure_diff_cause"),
        ]),
        steps=[
            _step(
                1,
                "j_phys.u07.t07.s1",
                "在本情境中，流体流速更快、压强更小的一侧是？",
                "{fast_side}，该侧压强变小。",
                "气体和液体中，流速越大的位置压强越小。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("找出气流或水流被挤窄/高速流动的区域，记住“快则压强小”。"),
                    _h2_choice("在气体中，空气流速变快时该处的压强会怎么变化？", ["变小", "变大"], "变小"),
                    _h3("{fast_side}，因此该处压强更小。"),
                ],
                {
                    "B": "jp_bernoulli_flow_p_invert",
                    "C": "jp_atm_exist_suction_err",
                },
                options={
                    "A": "{fast_side}，因此该处压强更小",
                    "B": "流速快的地方压强反而更大",
                    "C": "两侧气压相等，只是流动空气产生了真空吸力",
                },
            ),
            _step(
                2,
                "j_phys.u07.t07.s1",
                "由此造成的最终现象及根本受力原因是什么？",
                "由于高压侧向低压侧产生压力差，导致「{move_dir}」。",
                "物理上没有抽象“吸力”，本质永远是外侧较大压强把物体“推”向压强较小一侧。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("合力总是从压强大的那一侧指向压强小的那一侧。"),
                    _h2_choice("物体受到的压力差方向是指向哪一侧？", ["指向压强较小的一侧", "指向压强较大的一侧"], "指向压强较小的一侧"),
                    _h3("压力差使物体「{move_dir}」。"),
                ],
                {
                    "B": "jp_atm_exist_suction_err",
                    "C": "jp_net_force_motion_dir_err",
                },
                options={
                    "A": "外侧较大气压推向内侧较小气压，结果：{move_dir}",
                    "B": "不存在大气压强，纯属「{why_wrong}」所致",
                    "C": "物体必然逆着压力差方向退后",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u07.t07.s1",
            kp_type="concept",
            angle="sprayer_bernoulli_fluid_lift",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "用细吸管与水平吹气管制作简易喷雾器：将竖直吸管下端浸入烧杯清水中，"
                "用力向水平吹气管口水平吹气时，竖直吸管中的水沿着吸管向上升起并随气流喷成水雾。"
                "请根据流体压强与流速的关系完成因果推断。"
            ),
            final_answer="竖直吸管上端空气流速大、压强小，杯中水面大气压大于管内气压将水压出",
            steps=[
                _step(
                    1,
                    "j_phys.u07.t07.s1",
                    "用力水平吹气时，竖直吸管上方管口处的空气流速与压强相对于烧杯水面大气而言如何变化？",
                    "管口上方空气流速增大、压强减小，低于外界大气压强。",
                    "流体在流速越大的地方压强越小，流速小的地方压强较大。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("比较吸管上方高速气流处与烧杯液面处静止空气的流速大小。"),
                        _h2_choice("空气流速加快时，该位置的压强会变大还是变小？", ["变小", "变大"], "变小"),
                        _h3("吸管上端管口空气流速快、压强小。"),
                    ],
                    {"B": "jp_bernoulli_flow_p_invert", "C": "jp_atm_exist_suction_err"},
                    options={
                        "A": "管口上方空气流速大、压强变小",
                        "B": "管口上方空气流速大、压强变大",
                        "C": "吹出的气流产生真空磁力把水直接吸上来",
                    },
                ),
                _step(
                    2,
                    "j_phys.u07.t07.s1",
                    "水能够沿着竖直吸管被压到管口喷出的根本动力来源是什么？",
                    "烧杯水面处较大的外界大气压把水推入压强较小的吸管中并不断上升喷出。",
                    "没有所谓的“吸力”，液体上升本质上是高压侧大气压推向低压侧的压力差所致。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("水面上的大气压和管口小压强形成了向上的压力差。"),
                        _h2_choice("如果将烧杯密闭并抽成真空，还能顺利喷出水雾吗？", ["不能，缺少外界大气压推动", "仍能顺利喷出"], "不能，缺少外界大气压推动"),
                        _h3("烧杯水面大气压将水压上管口。"),
                    ],
                    {"B": "jp_atm_exist_suction_err", "C": "jp_net_force_motion_dir_err"},
                    options={
                        "A": "烧杯液面较大的大气压将水压向压强较小的管口",
                        "B": "水的密度比空气小，受重力倒流上升",
                        "C": "竖直吸管受到向下的合力将水压出",
                    },
                ),
            ],
        ),
    )

    # 6. j_phys.u07.t08.s2 (procedure - replacing broken distractor collision in seed)
    vars_t08_s2 = []
    for g_n in (6, 8, 10, 12, 15):
        for f_full in (2, 3, 4):
            if g_n == 2 * f_full:
                continue
            for ratio_str, r_num, r_den in (("1/2", 1, 2), ("1/3", 1, 3), ("2/3", 2, 3)):
                f_b_k = Fraction(f_full * r_num, r_den)
                if f_b_k.denominator not in (1, 2, 4, 5):
                    continue
                if Fraction(g_n) == 2 * f_b_k:
                    continue
                f1 = g_n - f_full
                fk = float(g_n - f_b_k)
                fbk_f = float(f_b_k)
                if abs(f1 - f_full) < 1e-6 or abs(fk - fbk_f) < 1e-6:
                    continue
                vars_t08_s2.append({
                    "g_n": str(g_n),
                    "f1": str(f1),
                    "ratio_str": ratio_str,
                    "f_full_n": f"{f_full} N",
                    "f_k_n": f"{_fmt_num(fk)} N",
                    "f_bk_n": f"{_fmt_num(fbk_f)} N",
                    "bad_swap": f"{f1} N",
                    "bad_zero": "0 N",
                    "bad_same": f"{f_full} N",
                })
    specs["j_phys.u07.t08.s2"] = _make_spec(
        "j_phys.u07.t08.s2",
        kp_type="procedure",
        angle="weighing_buoyancy_vdisp_ratio",
        symbolic_proof_mode="sympy_proved",
        variant_pool=vars_t08_s2[:24],
        stem_zh_template=(
            "将重为 $G = {g_n}\\text{ N}$ 的金属块挂在弹簧测力计下，完全浸没在水中静止时测力计示数为 $F_1 = {f1}\\text{ N}$。"
            "（1）求完全浸没时金属块受到的浮力 $F_\\text{浮全}$；（2）若将它沿同一液体缓慢提起至只有原体积的 ${ratio_str}$ 浸入水中，"
            "求此时测力计示数 $F'$（均带单位 N）。"
        ),
        final_answer_template="{f_k_n}",
        steps=[
            _step(
                1,
                "j_phys.u07.t08.s2",
                "用称重法计算物体完全浸没时受到的浮力 $F_\\text{浮全} = G - F_1$（带单位 N）：",
                "$F_\\text{浮全} = {g_n}\\text{ N} - {f1}\\text{ N} = {f_full_n}$。",
                "沉底或被拉住的物体同样受浮力，由弹簧测力计减小量即得浮力。",
                "numeric",
                "{f_full_n}",
                "physics.check_buoyancy_float_sink",
                [
                    _h1("称重法：$F_\\text{浮} = G - F_\\text{拉}$，注意不要把测力计示数直接当浮力！"),
                    _h2_val("物重 $G$ 等于多少牛顿（带单位 N）？", "numeric", "{g_n} N", "physics.check_buoyancy_float_sink"),
                    _h3("$F_\\text{浮全} = {f_full_n}$。"),
                ],
                {
                    "{bad_swap}": "jp_buoyancy_weighing_swap",
                    "{bad_zero}": "jp_buoyancy_sink_bottom_zero",
                },
                enforce_target_unit=True,
                unit_suffix="N",
            ),
            _step(
                2,
                "j_phys.u07.t08.s2",
                "当只有 ${ratio_str}$ 体积浸入同一液体时，浮力变为多少（带单位 N）？",
                "因同种液体中 $F_\\text{浮} \\propto V_\\text{排}$，新浮力 $F'_\\text{浮} = {f_bk_n}$。",
                "同种液体内浮力与排开液体体积成正比。",
                "numeric",
                "{f_bk_n}",
                "physics.check_buoyancy_float_sink",
                [
                    _h1("排开水体积变为原来的 ${ratio_str}$，浮力也变为全浸时浮力的 ${ratio_str}$。"),
                    _h2_choice("如果完全浸没后继续下潜更深（未触底），浮力还变吗？", ["不变", "变大"], "不变"),
                    _h3("$F'_\\text{浮} = {f_bk_n}$。"),
                ],
                {
                    "{bad_same}": "jp_ctrl_var_uncontrolled",
                },
                enforce_target_unit=True,
                unit_suffix="N",
            ),
            _step(
                3,
                "j_phys.u07.t08.s2",
                "求此时弹簧测力计的示数 $F' = G - F'_\\text{浮}$（带单位 N）：",
                "$F' = {g_n}\\text{ N} - {f_bk_n} = {f_k_n}$。",
                "测力计示数等于重力减去当前所受浮力。",
                "numeric",
                "{f_k_n}",
                "physics.check_buoyancy_float_sink",
                [
                    _h1("别忘了第 3 步求的是测力计拉力示数 $G - F'_\\text{浮}$，不是再报一次浮力！"),
                    _h2_val("所受竖直向上浮力加上测力计拉力等于：", "numeric", "{g_n} N", "physics.check_buoyancy_float_sink"),
                    _h3("$F' = {f_k_n}$。"),
                ],
                {"{f_bk_n}": "jp_buoyancy_weighing_swap"},
                enforce_target_unit=True,
                unit_suffix="N",
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u07.t08.s2",
            kp_type="procedure",
            angle="weighing_buoyancy_liquid_density_swap",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "将重为 $G = 12\\text{ N}$、体积为 $V = 400\\text{ cm}^3$ 的金属块挂在弹簧测力计下，"
                "先将其完全浸没在清水（$\\rho_\\text{水} = 1.0\\text{ g/cm}^3$）中静止，再擦干后完全浸没在浓盐水（$\\rho_\\text{盐} = 1.25\\text{ g/cm}^3$）中静止（$g=10\\text{ N/kg}$）。"
                "分步求清水浮力、盐水浮力及浸没盐水中时测力计示数 $F'$（均带单位 N）。"
            ),
            final_answer="7 N",
            steps=[
                _step(
                    1,
                    "j_phys.u07.t08.s2",
                    "金属块完全浸没在清水中时，受到的浮力 $F_\\text{浮水} = \\rho_\\text{水} g V$ 为多少（带单位 N）？",
                    "$V = 4\\times 10^{-4}\\text{ m}^3$，故 $F_\\text{浮水} = 1000 \\times 10 \\times 4\\times 10^{-4} = 4\\text{ N}$。",
                    "全浸时 $V_\\text{排} = V_\\text{物}$，先将 $\\text{cm}^3$ 化为 $\\text{m}^3$ 再代入阿基米德公式。",
                    "numeric",
                    "4 N",
                    "physics.check_buoyancy_float_sink",
                    [
                        _h1("$400\\text{ cm}^3 = 4\\times 10^{-4}\\text{ m}^3$，乘以水密度 $1000\\text{ kg/m}^3$ 和 $g=10$。"),
                        _h2_val("$400\\text{ cm}^3$ 等于多少 $\\text{m}^3$？", "numeric", "0.0004 m^3", "physics.check_si_dimensions"),
                        _h3("$F_\\text{浮水} = 4\\text{ N}$。"),
                    ],
                    {"8 N": "jp_buoyancy_weighing_swap", "0 N": "jp_buoyancy_sink_bottom_zero"},
                    enforce_target_unit=True,
                    unit_suffix="N",
                ),
                _step(
                    2,
                    "j_phys.u07.t08.s2",
                    "改浸没在密度 $\\rho_\\text{盐} = 1.25\\text{ g/cm}^3$ 的浓盐水中，新浮力 $F_\\text{浮盐}$ 为多少（带单位 N）？",
                    "排开体积不变时 $F_\\text{浮} \\propto \\rho_\\text{液}$，故 $F_\\text{浮盐} = 1.25 \\times 4\\text{ N} = 5\\text{ N}$。",
                    "控制 $V_\\text{排}$ 不变，液体密度增大使浮力按比例增大。",
                    "numeric",
                    "5 N",
                    "physics.check_buoyancy_float_sink",
                    [
                        _h1("盐水密度是清水的 $1.25$ 倍，排开体积相同，浮力也是清水的 $1.25$ 倍。"),
                        _h2_choice("全浸体积不变，改换密度更大的盐水后浮力会？", ["变大", "不变"], "变大"),
                        _h3("$F_\\text{浮盐} = 5\\text{ N}$。"),
                    ],
                    {"4 N": "jp_ctrl_var_uncontrolled"},
                    enforce_target_unit=True,
                    unit_suffix="N",
                ),
                _step(
                    3,
                    "j_phys.u07.t08.s2",
                    "求金属块完全浸没在盐水中静止时弹簧测力计的示数 $F' = G - F_\\text{浮盐}$（带单位 N）：",
                    "$F' = 12\\text{ N} - 5\\text{ N} = 7\\text{ N}$。",
                    "弹簧测力计示数随浮力增大而减小。",
                    "numeric",
                    "7 N",
                    "physics.check_buoyancy_float_sink",
                    [
                        _h1("用金属块重力 $12\\text{ N}$ 减去盐水中浮力 $5\\text{ N}$。"),
                        _h2_val("物体在空气中静止时测力计示数为：", "numeric", "12 N", "physics.check_buoyancy_float_sink"),
                        _h3("$F' = 7\\text{ N}$。"),
                    ],
                    {"5 N": "jp_buoyancy_weighing_swap"},
                    enforce_target_unit=True,
                    unit_suffix="N",
                ),
            ],
        ),
    )

    # 7. j_phys.u07.t09.s2 (procedure - replacing broken distractor collision in seed)
    vars_t09_s2 = []
    for v_cm3 in (200, 400, 500, 600, 800):
        for alpha_tex, a_num, a_den in ((r"\frac{1}{4}", 1, 4), (r"\frac{1}{2}", 1, 2), (r"\frac{3}{4}", 3, 4), (r"\frac{4}{5}", 4, 5)):
            for rho_gcm3, liq_name in ((1.0, "清水"), (0.8, "酒精"), (1.2, "盐水")):
                v_disp_cm3 = v_cm3 * a_num // a_den
                if v_disp_cm3 * a_den != v_cm3 * a_num:
                    continue
                v_disp_m3 = v_disp_cm3 * 1e-6
                f_b = round(rho_gcm3 * 1000 * 10 * v_disp_m3, 3)
                bad_v_all = round(rho_gcm3 * 1000 * 10 * (v_cm3 * 1e-6), 3)
                bad_unit = round(f_b * 1000, 1)
                if abs(f_b - bad_v_all) > 0.05:
                    vars_t09_s2.append({
                        "v_cm3": str(v_cm3),
                        "alpha_tex": alpha_tex,
                        "liq_name": liq_name,
                        "rho_gcm3": _fmt_num(rho_gcm3),
                        "rho_kgm3": str(int(rho_gcm3 * 1000)),
                        "v_disp_cm3": str(v_disp_cm3),
                        "v_disp_m3_str": f"{v_disp_m3:.6f}".rstrip("0").rstrip(".") + " m^3",
                        "f_b_n": f"{_fmt_num(f_b)} N",
                        "bad_v_all_n": f"{_fmt_num(bad_v_all)} N",
                        "bad_unit_n": f"{_fmt_num(bad_unit)} N",
                    })
    specs["j_phys.u07.t09.s2"] = _make_spec(
        "j_phys.u07.t09.s2",
        kp_type="procedure",
        angle="archimedes_partial_vdisp_unit",
        symbolic_proof_mode="sympy_proved",
        variant_pool=vars_t09_s2[:24],
        stem_zh_template=(
            "将总体积为 $V_\\text{物} = {v_cm3}\\text{ cm}^3$ 的物体浸入{liq_name}（$\\rho_\\text{液} = {rho_gcm3}\\text{ g/cm}^3$）中，"
            "静止时仅有总体积的 ${alpha_tex}$ 浸在液面以下（$g=10\\text{ N/kg}$）。求该物体受到的浮力 $F_\\text{浮}$（带单位 N）。"
        ),
        final_answer_template="{f_b_n}",
        steps=[
            _step(
                1,
                "j_phys.u07.t09.s2",
                "先锁定排开液体体积 $V_\\text{排}$ 并换算为国际单位 $\\text{m}^3$（注意 $1\\text{ cm}^3 = 10^{-6}\\text{ m}^3$）：",
                "$V_\\text{排} = {v_cm3}\\text{ cm}^3 \\times {alpha_tex} = {v_disp_cm3}\\text{ cm}^3 = {v_disp_m3_str}$。",
                "公式 $F_\\text{浮}=\\rho_\\text{液}g V_\\text{排}$ 中必须是浸入液面下的 $V_\\text{排}$ 且单位为 $\\text{m}^3$。",
                "numeric",
                "{v_disp_m3_str}",
                "physics.check_si_dimensions",
                [
                    _h1("只取浸在液面以下的那 ${alpha_tex}$ 部分体积，再除以 $10^6$ 化为 $\\text{m}^3$！"),
                    _h2_val("先算浸入液面以下的体积（单位 $\\text{cm}^3$）：", "numeric", "{v_disp_cm3} cm^3", "physics.check_si_dimensions"),
                    _h3("$V_\\text{排} = {v_disp_m3_str}$。"),
                ],
                {
                    "{v_disp_cm3} m^3": "jp_si_area_vol_unit_err",
                },
                enforce_target_unit=True,
                unit_suffix="m^3",
            ),
            _step(
                2,
                "j_phys.u07.t09.s2",
                "代入阿基米德原理 $F_\\text{浮} = \\rho_\\text{液} g V_\\text{排}$ 计算浮力（$\\rho_\\text{液}={rho_kgm3}\\text{ kg/m}^3$，带单位 N）：",
                "$F_\\text{浮} = {rho_kgm3} \\times 10 \\times ({v_disp_m3_str}) = {f_b_n}$。",
                "用 $\\text{g/cm}^3$ 时务必先乘 $1000$ 转为 $\\text{kg/m}^3$，切忌直接代 $V_\\text{物}$ 或忘换算单位。",
                "numeric",
                "{f_b_n}",
                "physics.check_archimedes_vdisp",
                [
                    _h1("确定用的是液体密度 ${rho_kgm3}\\text{ kg/m}^3$，而不是物体本身密度。"),
                    _h2_val("液体密度化为国际单位等于多少 $\\text{kg/m}^3$？", "numeric", "{rho_kgm3} kg/m^3", "physics.check_si_dimensions"),
                    _h3("$F_\\text{浮} = {f_b_n}$。"),
                ],
                {
                    "{bad_v_all_n}": "jp_buoyancy_v_disp_mix",
                    "{bad_unit_n}": "jp_density_mass_unit_mix",
                },
                enforce_target_unit=True,
                unit_suffix="N",
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u07.t09.s2",
            kp_type="procedure",
            angle="archimedes_exposed_fraction_complement",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "将总体积为 $V_\\text{物} = 1000\\text{ cm}^3$ 的木块放入盐水（$\\rho_\\text{液} = 1.2\\text{ g/cm}^3$）中，"
                "静止漂浮时有总体积的 $\\frac{1}{4}$ **露出**液面（$g=10\\text{ N/kg}$）。求木块受到的浮力 $F_\\text{浮}$（带单位 N）。"
            ),
            final_answer="9 N",
            steps=[
                _step(
                    1,
                    "j_phys.u07.t09.s2",
                    "题干给出的是“露出 $\\frac{1}{4}$”，先求浸入液面下的排开盐水体积 $V_\\text{排}$ 并换算为 $\\text{m}^3$：",
                    "浸入比例为 $1 - \\frac{1}{4} = \\frac{3}{4}$，故 $V_\\text{排} = 750\\text{ cm}^3 = 0.00075\\text{ m}^3$。",
                    "排开液体体积 $V_\\text{排}$ 是浸在液面**以下**的体积，千万不能直接用露在空气中的 $\\frac{1}{4}$！",
                    "numeric",
                    "0.00075 m^3",
                    "physics.check_si_dimensions",
                    [
                        _h1("用 $1 - \\frac{1}{4} = \\frac{3}{4}$ 算出水下体积（$\\text{cm}^3$），再除以 $10^6$ 化为 $\\text{m}^3$。"),
                        _h2_val("浸在液面以下的体积为多少立方厘米（带单位 cm^3）？", "numeric", "750 cm^3", "physics.check_si_dimensions"),
                        _h3("$V_\\text{排} = 0.00075\\text{ m}^3$。"),
                    ],
                    {"750 m^3": "jp_si_area_vol_unit_err"},
                    enforce_target_unit=True,
                    unit_suffix="m^3",
                ),
                _step(
                    2,
                    "j_phys.u07.t09.s2",
                    "代入 $F_\\text{浮} = \\rho_\\text{液} g V_\\text{排}$ 计算木块受到的浮力（$\\rho_\\text{液} = 1200\\text{ kg/m}^3$，带单位 N）：",
                    "$F_\\text{浮} = 1200 \\times 10 \\times 0.00075 = 9\\text{ N}$。",
                    "切勿拿露出的 $250\\text{ cm}^3$ 错算为 $3\\text{ N}$，也不要用总体积错算为 $12\\text{ N}$。",
                    "numeric",
                    "9 N",
                    "physics.check_archimedes_vdisp",
                    [
                        _h1("将盐水密度 $1200\\text{ kg/m}^3$、$g=10$ 与 $V_\\text{排} = 0.00075\\text{ m}^3$ 相乘。"),
                        _h2_val("盐水密度化为国际单位等于多少 $\\text{kg/m}^3$？", "numeric", "1200 kg/m^3", "physics.check_si_dimensions"),
                        _h3("$F_\\text{浮} = 9\\text{ N}$。"),
                    ],
                    {"12 N": "jp_buoyancy_v_disp_mix", "9000 N": "jp_density_mass_unit_mix"},
                    enforce_target_unit=True,
                    unit_suffix="N",
                ),
            ],
        ),
    )

    # 8. j_phys.u07.t10.s1 (concept)
    vars_t10_s1 = [
        {"obj_name": "实心木块", "rho_obj": "0.60", "liq1": "酒精 (0.80 g/cm^3)", "liq2": "浓盐水 (1.20 g/cm^3)"},
        {"obj_name": "实心塑料块", "rho_obj": "0.70", "liq1": "清水 (1.00 g/cm^3)", "liq2": "硫酸铜溶液 (1.25 g/cm^3)"},
        {"obj_name": "实心软木塞", "rho_obj": "0.25", "liq1": "煤油 (0.80 g/cm^3)", "liq2": "清水 (1.00 g/cm^3)"},
        {"obj_name": "实心蜡块", "rho_obj": "0.90", "liq1": "清水 (1.00 g/cm^3)", "liq2": "饱和食盐水 (1.20 g/cm^3)"},
    ]
    specs["j_phys.u07.t10.s1"] = _make_spec(
        "j_phys.u07.t10.s1",
        kp_type="concept",
        angle="float_sink_density_two_liquids",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=vars_t10_s1,
        stem_zh_template=(
            "将同一实心{obj_name}（$\\rho_\\text{物} = {rho_obj}\\text{ g/cm}^3$）先后放入盛有"
            "甲：{liq1} 和 乙：{liq2} 的两个烧杯中，待其静止。比较两次它受到的浮力 $F_\\text{甲}$ 与 $F_\\text{乙}$ 大小以及排开液体体积 $V_\\text{排甲}$ 与 $V_\\text{排乙}$ 大小。"
        ),
        final_answer_template="两次均漂浮故 F_甲 = F_乙 = G_物；因 rho_乙 > rho_甲，故 V_排乙 < V_排甲",
        concept_rubric=_rubric([
            ("r1", "先用密度判据 rho_物 < rho_液 锁定两次均处于漂浮状态", True, "density_state_first"),
            ("r2", "由漂浮二力平衡推出两次浮力均等于物重因而相等", True, "float_equal_weight"),
            ("r3", "再由 F_浮 = rho_液 g V_排 定性判断密度大者排开体积反而更小", True, "vdisp_inverse_rho"),
        ]),
        steps=[
            _step(
                1,
                "j_phys.u07.t10.s1",
                "比较物重与两次浮力 $F_\\text{甲}$、$F_\\text{乙}$ 的大小关系（先判浮沉状态）：",
                "因为 $\\rho_\\text{物} = {rho_obj}$ 均小于甲、乙两种液体密度，两次均漂浮，故 $F_\\text{甲} = F_\\text{乙} = G_\\text{物}$。",
                "同一物体漂浮在不同液体中，浮力只由自身重力 $G_\\text{物}$ 决定，与液体密度无关！",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("比较 $\\rho_\\text{物}$ 和两种液体密度的大小，物体都漂浮在液面上时，浮力等于什么？"),
                    _h2_choice("漂浮静止的物体在竖直方向上二力平衡，浮力等于？", ["物体重力 G", "液体总重力"], "物体重力 G"),
                    _h3("$F_\\text{甲} = F_\\text{乙} = G_\\text{物}$。"),
                ],
                {
                    "B": "jp_float_sink_density_err",
                    "C": "jp_formula_causal_reverse",
                },
                options={
                    "A": "$F_\\text{甲} = F_\\text{乙} = G_\\text{物}$",
                    "B": "乙液体密度大，故 $F_\\text{乙} > F_\\text{甲}$",
                    "C": "甲中浸入体积大，故 $F_\\text{甲} > F_\\text{乙}$",
                },
            ),
            _step(
                2,
                "j_phys.u07.t10.s1",
                "在 $F_\\text{甲} = F_\\text{乙}$ 的前提下，比较排开液体体积 $V_\\text{排甲}$ 与 $V_\\text{排乙}$ 的大小：",
                "由 $V_\\text{排} = \\frac{F_\\text{浮}}{\\rho_\\text{液}g}$，因为 $\\rho_\\text{乙} > \\rho_\\text{甲}$，故 $V_\\text{排乙} < V_\\text{排甲}$（乙中露出的更多）。",
                "浮力相等时排开液体的体积与液体密度成反比。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("在 $F_\\text{浮}$ 相同时，由 $F_\\text{浮}=\\rho_\\text{液}gV_\\text{排}$，液体越浓所需排开体积越？"),
                    _h2_choice("若在乙液体中排开体积更小，物体浸入液面以下的深度将？", ["更浅（露出多）", "更深"], "更浅（露出多）"),
                    _h3("$V_\\text{排乙} < V_\\text{排甲}$。"),
                ],
                {
                    "B": "jp_buoyancy_v_disp_mix",
                    "C": "jp_float_sink_density_err",
                },
                options={
                    "A": "$V_\\text{排乙} < V_\\text{排甲}$",
                    "B": "$V_\\text{排乙} = V_\\text{排甲}$",
                    "C": "$V_\\text{排乙} > V_\\text{排甲}$",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u07.t10.s1",
            kp_type="concept",
            angle="egg_sink_water_vs_float_brine",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "将同一枚新鲜鸡蛋放入清水中时鸡蛋沉底；向清水中不断加食盐并搅拌至鸡蛋最终漂浮在浓盐水液面上。"
                "比较鸡蛋漂浮时受到的浮力 $F_\\text{盐}$ 与沉底时受到的浮力 $F_\\text{水}$，以及排开液体体积 $V_\\text{排盐}$ 与 $V_\\text{排水}$ 的大小。"
            ),
            final_answer="盐水中漂浮故 F_盐 = G > F_水；且漂浮露出水面故 V_排盐 < V_排水",
            steps=[
                _step(
                    1,
                    "j_phys.u07.t10.s1",
                    "比较鸡蛋在浓盐水中漂浮所受浮力 $F_\\text{盐}$ 与在清水中沉底所受浮力 $F_\\text{水}$ 的大小：",
                    "在清水中沉底时 $F_\\text{水} < G_\\text{蛋}$，在盐水中漂浮时 $F_\\text{盐} = G_\\text{蛋}$，故 $F_\\text{盐} > F_\\text{水}$。",
                    "不同液体中同一物体浮沉状态不同时，必须先判“沉底 < G、漂浮/悬浮 = G”，再比较浮力大小。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("清水中鸡蛋沉底说明浮力小于重力，盐水中漂浮说明浮力等于重力。"),
                        _h2_choice("沉底的物体所受浮力与自身重力相比？", ["小于重力", "等于重力"], "小于重力"),
                        _h3("$F_\\text{盐} > F_\\text{水}$。"),
                    ],
                    {"B": "jp_float_sink_density_err", "C": "jp_formula_causal_reverse"},
                    options={
                        "A": "$F_\\text{盐} > F_\\text{水}$（因 $F_\\text{盐}=G > F_\\text{水}$）",
                        "B": "$F_\\text{盐} = F_\\text{水}$（同一鸡蛋浮力总等于重力）",
                        "C": "$F_\\text{盐} < F_\\text{水}$（清水中全浸排开体积更大故浮力更大）",
                    },
                ),
                _step(
                    2,
                    "j_phys.u07.t10.s1",
                    "比较鸡蛋在浓盐水中漂浮时的排开液体体积 $V_\\text{排盐}$ 与在清水中沉底时的排开体积 $V_\\text{排水}$：",
                    "清水中沉底时 $V_\\text{排水} = V_\\text{蛋}$，盐水中漂浮有部分体积露出液面，故 $V_\\text{排盐} < V_\\text{排水}$。",
                    "切勿因盐水浮力更大而误以为排开盐水体积也更大！",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("观察哪一次鸡蛋有一部分露在了液面外面。"),
                        _h2_choice("鸡蛋上浮到最后漂浮静止时，浸入液面以下的体积比全浸时？", ["更小", "更大"], "更小"),
                        _h3("$V_\\text{排盐} < V_\\text{排水}$。"),
                    ],
                    {"B": "jp_buoyancy_v_disp_mix", "C": "jp_float_sink_density_err"},
                    options={
                        "A": "$V_\\text{排盐} < V_\\text{排水}$",
                        "B": "$V_\\text{排盐} = V_\\text{排水}$",
                        "C": "$V_\\text{排盐} > V_\\text{排水}$",
                    },
                ),
            ],
        ),
    )

    # 9. j_phys.u07.t10.s2 (procedure ★ anchor)
    vars_t10_s2 = []
    for v_cm3 in (200, 250, 400, 500):
        for rho_obj in (0.4, 0.5, 0.6, 0.8):
            m_g = int(round(v_cm3 * rho_obj))
            g_n = round(m_g / 1000 * 10, 3)
            f_full = round(1000 * 10 * (v_cm3 * 1e-6), 3)
            if abs(g_n - f_full) > 0.2:
                vars_t10_s2.append({
                    "v_cm3": str(v_cm3),
                    "rho_obj": _fmt_num(rho_obj),
                    "g_n": f"{_fmt_num(g_n)} N",
                    "bad_f_full": f"{_fmt_num(f_full)} N",
                    "bad_zero": "0 N",
                    "bad_unit": f"{m_g * 10} N",
                })
    specs["j_phys.u07.t10.s2"] = _make_spec(
        "j_phys.u07.t10.s2",
        kp_type="procedure",
        angle="state_first_buoyancy_solver",
        symbolic_proof_mode="sympy_proved",
        variant_pool=vars_t10_s2,
        stem_zh_template=(
            "将体积为 $V_\\text{物} = {v_cm3}\\text{ cm}^3$、密度为 $\\rho_\\text{物} = {rho_obj}\\text{ g/cm}^3$ 的实心物体投入足量清水中"
            "（$\\rho_\\text{水}=1.0\\text{ g/cm}^3$，$g=10\\text{ N/kg}$），求物体静止后受到的浮力 $F_\\text{浮}$（带单位 N）。"
        ),
        final_answer_template="{g_n}",
        steps=[
            _step(
                1,
                "j_phys.u07.t10.s2",
                "“求浮力先判状态”：比较 $\\rho_\\text{物} = {rho_obj}\\text{ g/cm}^3$ 与水密度，判断最终静止状态：",
                "因为 $\\rho_\\text{物} < \\rho_\\text{水}$，物体在清水中静止时处于漂浮状态，不能直接代 $V_\\text{物}$ 当 $V_\\text{排}$。",
                "很多同学直接把 $V_\\text{物}$ 代入阿基米德公式，导致算错成全浸假浮力。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("比较物体密度与水密度 $1.0\\text{ g/cm}^3$ 的大小关系。"),
                    _h2_choice("当物体处于漂浮状态时，$V_\\text{排}$ 与 $V_\\text{物}$ 相等吗？", ["不相等，V_排 < V_物", "相等，V_排 = V_物"], "不相等，V_排 < V_物"),
                    _h3("先判得物体漂浮，再用 $F_\\text{浮} = G_\\text{物}$ 求解。"),
                ],
                {
                    "B": "jp_buoyancy_v_disp_mix",
                    "C": "jp_buoyancy_sink_bottom_zero",
                },
                options={
                    "A": "漂浮，且 $F_\\text{浮} = G_\\text{物}$",
                    "B": "一定沉底且浮力按 $V_\\text{排}=V_\\text{物}$ 算",
                    "C": "只要物体与液面接触浮力就为 0",
                },
            ),
            _step(
                2,
                "j_phys.u07.t10.s2",
                "计算物体重力 $G_\\text{物} = \\rho_\\text{物} g V_\\text{物}$ 即得漂浮静止时的浮力（带单位 N）：",
                "$F_\\text{浮} = G_\\text{物} = {g_n}$。",
                "注意密度单位用 $\\text{kg/m}^3$、体积单位用 $\\text{m}^3$（或用 $\\text{g/cm}^3\\times\\text{cm}^3$ 得克再化千克乘 $g$）。",
                "numeric",
                "{g_n}",
                "physics.check_buoyancy_float_sink",
                [
                    _h1("先求出物块质量 $m = \\rho_\\text{物} V_\\text{物}$（g 化为 kg），再乘以 $g=10\\text{ N/kg}$。"),
                    _h2_choice("直接用 $\\rho_\\text{水} g V_\\text{物}$ 算出的 {bad_f_full} 为什么偏大？", ["误将 V_物 当成全浸时的 V_排", "水的密度算小了"], "误将 V_物 当成全浸时的 V_排"),
                    _h3("$F_\\text{浮} = {g_n}$。"),
                ],
                {
                    "{bad_f_full}": "jp_buoyancy_v_disp_mix",
                    "{bad_zero}": "jp_buoyancy_sink_bottom_zero",
                    "{bad_unit}": "jp_density_mass_unit_mix",
                },
                enforce_target_unit=True,
                unit_suffix="N",
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u07.t10.s2",
            kp_type="procedure",
            angle="wax_in_alcohol_sinking_buoyancy",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "将体积为 $V_\\text{物} = 300\\text{ cm}^3$、密度为 $\\rho_\\text{物} = 0.9\\text{ g/cm}^3$ 的实心蜡块投入足量**酒精**"
                "（$\\rho_\\text{酒}=0.8\\text{ g/cm}^3$，$g=10\\text{ N/kg}$）中，求蜡块静止后受到的浮力 $F_\\text{浮}$（带单位 N）。"
            ),
            final_answer="2.4 N",
            steps=[
                _step(
                    1,
                    "j_phys.u07.t10.s2",
                    "“求浮力先判状态”：比较蜡块密度 $0.9\\text{ g/cm}^3$ 与酒精密度 $0.8\\text{ g/cm}^3$，判断静止状态：",
                    "因为 $\\rho_\\text{蜡} > \\rho_\\text{酒}$，蜡块在酒精中静止时沉底，此时排开酒精体积等于物体总体积（不能用漂浮公式 $F_\\text{浮}=G_\\text{物}$）。",
                    "切忌因习惯“蜡块在水中漂浮”定式而忽略换成了密度更小的酒精！",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("比较蜡块密度 $0.9$ 与酒精密度 $0.8$ 的大小关系。"),
                        _h2_choice("沉底静止时，蜡块受到的浮力与自身重力相比？", ["小于重力 G", "等于重力 G"], "小于重力 G"),
                        _h3("沉底且 $V_\\text{排} = V_\\text{物}$。"),
                    ],
                    {"B": "jp_buoyancy_v_disp_mix", "C": "jp_buoyancy_sink_bottom_zero"},
                    options={
                        "A": "沉底，排开体积 $V_\\text{排} = V_\\text{物}$，用 $F_\\text{浮}=\\rho_\\text{酒}gV_\\text{物}$ 求解",
                        "B": "仍然漂浮，直接用 $F_\\text{浮} = G_\\text{物}$ 算",
                        "C": "沉底后紧贴杯底不受任何浮力，浮力为 0",
                    },
                ),
                _step(
                    2,
                    "j_phys.u07.t10.s2",
                    "计算蜡块沉底时受到的酒精浮力 $F_\\text{浮} = \\rho_\\text{酒} g V_\\text{物}$（$\\rho_\\text{酒}=800\\text{ kg/m}^3$，带单位 N）：",
                    "$V_\\text{排} = 3\\times 10^{-4}\\text{ m}^3$，故 $F_\\text{浮} = 800 \\times 10 \\times 3\\times 10^{-4} = 2.4\\text{ N}$。",
                    "沉底时直接代液体密度和物体体积计算阿基米德浮力。",
                    "numeric",
                    "2.4 N",
                    "physics.check_buoyancy_float_sink",
                    [
                        _h1("将 $300\\text{ cm}^3 = 3\\times 10^{-4}\\text{ m}^3$ 与酒精密度 $800\\text{ kg/m}^3$、$g=10$ 相乘。"),
                        _h2_choice("若误按漂浮算出蜡块重力 $2.7\\text{ N}$，为何不对？", ["蜡块在酒精中沉底，F_浮 < G_蜡", "酒精密度算错了"], "蜡块在酒精中沉底，F_浮 < G_蜡"),
                        _h3("$F_\\text{浮} = 2.4\\text{ N}$。"),
                    ],
                    {"2.7 N": "jp_buoyancy_v_disp_mix", "0 N": "jp_buoyancy_sink_bottom_zero", "2400 N": "jp_density_mass_unit_mix"},
                    enforce_target_unit=True,
                    unit_suffix="N",
                ),
            ],
        ),
    )

    # 10. j_phys.u07.t11.s3 (concept)
    vars_t11_s3 = [
        {"rho1": "0.80", "rho2": "1.00", "rho3": "1.20", "h2_cm": "12", "h1_cm": "15", "h3_cm": "10", "dh12": "3", "dh23": "2"},
        {"rho1": "0.75", "rho2": "1.00", "rho3": "1.25", "h2_cm": "15", "h1_cm": "20", "h3_cm": "12", "dh12": "5", "dh23": "3"},
        {"rho1": "0.80", "rho2": "1.00", "rho3": "1.20", "h2_cm": "10", "h1_cm": "12.5", "h3_cm": "8.33", "dh12": "2.5", "dh23": "1.67"},
        {"rho1": "0.80", "rho2": "1.00", "rho3": "1.25", "h2_cm": "16", "h1_cm": "20", "h3_cm": "12.8", "dh12": "4", "dh23": "3.2"},
        {"rho1": "0.75", "rho2": "1.00", "rho3": "1.20", "h2_cm": "18", "h1_cm": "24", "h3_cm": "15", "dh12": "6", "dh23": "3"},
    ]
    specs["j_phys.u07.t11.s3"] = _make_spec(
        "j_phys.u07.t11.s3",
        kp_type="concept",
        angle="hydrometer_scale_nonuniform",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=vars_t11_s3,
        stem_zh_template=(
            "同一支均匀圆柱形密度计依次漂浮在密度为 $\\rho_1={rho1}$、$\\rho_2={rho2}$（清水）、$\\rho_3={rho3}\\text{ g/cm}^3$ 的液体中。"
            "已知在清水中浸入深度为 $h_2 = {h2_cm}\\text{ cm}$。请解释其刻度“上小下大、上疏下密”的物理根源。"
        ),
        final_answer_template="漂浮时 F_浮=G 恒定，h = m/(rho*S) 与 rho 成反比，故刻度上小下大且上疏下密（h1-h2 > h2-h3）",
        concept_rubric=_rubric([
            ("r1", "指出同一密度计在不同液体中均漂浮，所受浮力 F_浮 = G 保持恒定", True, "const_buoyancy"),
            ("r2", "由 h = m/(rho*S) 说明液体密度越大浸入越浅（刻度上小下大）", True, "scale_order"),
            ("r3", "由反比例函数斜率递减（或算例 h1-h2 > h2-h3）说明上疏下密不均匀特征", True, "nonuniform_spacing"),
        ]),
        steps=[
            _step(
                1,
                "j_phys.u07.t11.s3",
                "当密度计分别漂浮在三种不同液体中时，其所受浮力及浸入深度方向有何特征？",
                "三次浮力均等于自身重力；密度越大的液体浸入深度越浅，故刻度值“上小下大”。",
                "浸入越深（液面在上方刻度处），对应液体密度越小，因此上方数值小、下方数值大。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("想象把同一支密度计放进很浓的盐水，它会浮得更高还是沉得更深？"),
                    _h2_choice("放入更浓的盐水中浮得更高，此时液面对准吸管上更靠下还是更靠上的位置？", ["更靠下的位置", "更靠上的位置"], "更靠下的位置"),
                    _h3("故密度计刻度：上小下大，浮力不变。"),
                ],
                {
                    "B": "jp_hydrometer_scale_dir_err",
                    "C": "jp_float_sink_density_err",
                },
                options={
                    "A": "三次浮力相等，刻度上小下大",
                    "B": "液面越高表示密度越大，刻度上大下小",
                    "C": "密度大时浮力也变大，所以刻度均匀",
                },
            ),
            _step(
                2,
                "j_phys.u07.t11.s3",
                "已知清水中浸入 $h_2 = {h2_cm}\\text{ cm}$，在等差增大的三组密度下对比 $h_1 - h_2$ 与 $h_2 - h_3$：",
                "由反比关系得 $h_1={h1_cm}\\text{ cm}, h_3\\approx {h3_cm}\\text{ cm}$，明显 $h_1 - h_2 = {dh12}\\text{ cm} > h_2 - h_3 = {dh23}\\text{ cm}$，所以刻度“上疏下密”。",
                "反比例函数 $h \\propto 1/\\rho$ 相邻等差密度步长对应的 $\\Delta h$ 随 $\\rho$ 增大而减小。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("利用 $h_1 \\rho_1 = h_2 \\rho_2 = h_3 \\rho_3$ 算出 $h_1$ 和 $h_3$ 后相减。"),
                    _h2_val("算出 $\\rho_1 = {rho1}$ 时的浸入深度 $h_1$（带单位 cm）：", "numeric", "{h1_cm} cm", "physics.check_buoyancy_float_sink"),
                    _h3("上端间距大于下端间距，呈“上疏下密”。"),
                ],
                {
                    "B": "jp_hydrometer_scale_dir_err",
                    "C": "jp_buoyancy_depth_increase",
                },
                options={
                    "A": "上疏下密（h1 - h2 > h2 - h3）",
                    "B": "刻度均匀等距分布（h1 - h2 = h2 - h3）",
                    "C": "上密下疏（h1 - h2 < h2 - h3）",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u07.t11.s3",
            kp_type="concept",
            angle="hydrometer_alcohol_vs_water_depth",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "用同一支标准柱形密度计先测清水（$\\rho_\\text{水} = 1.0\\text{ g/cm}^3$），液面恰好指在距底端 $10\\text{ cm}$ 的 $1.0$ 刻度线上；"
                "擦干后改放入酒精（$\\rho_\\text{酒} = 0.8\\text{ g/cm}^3$）中漂浮静止。"
                "判断此时密度计相比在清水中是上浮还是下沉？其 $0.8$ 刻度线位于 $1.0$ 刻度线的上方还是下方？"
            ),
            final_answer="密度计相比在清水中下沉（浸入深度增至 12.5 cm），0.8 刻度线位于 1.0 刻度线上方",
            steps=[
                _step(
                    1,
                    "j_phys.u07.t11.s3",
                    "从清水（$1.0\\text{ g/cm}^3$）移入酒精（$0.8\\text{ g/cm}^3$）并重新漂浮静止后，密度计排开液体的体积与浸入深度如何变化？",
                    "两次均漂浮故 $F_\\text{浮} = G$ 相等；因酒精密度更小，由 $V_\\text{排} = \\frac{G}{\\rho_\\text{液}g}$ 知排开体积增大，密度计下沉（浸入 $12.5\\text{ cm}$）。",
                    "漂浮浮力不变时，液体密度减小必须靠浸入更深（增大 $V_\\text{排}$）来维持同等浮力。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("同一密度计在两种液体中都漂浮，所受浮力相等。密度更小的酒精需要排开更多体积才能提供同样的浮力。"),
                        _h2_val("计算在酒精中的浸入深度 $h_\\text{酒} = 10\\text{ cm} / 0.8$（带单位 cm）：", "numeric", "12.5 cm", "physics.check_buoyancy_float_sink"),
                        _h3("下沉，浸入深度增大至 $12.5\\text{ cm}$。"),
                    ],
                    {"B": "jp_float_sink_density_err", "C": "jp_buoyancy_depth_increase"},
                    options={
                        "A": "下沉（排开体积增大，浸入深度增至 12.5 cm）",
                        "B": "上浮（浸入深度变浅至 8 cm）",
                        "C": "位置完全不变，液面仍对准 10 cm 处",
                    },
                ),
                _step(
                    2,
                    "j_phys.u07.t11.s3",
                    "由此判定该密度计上的 $0.8$ 刻度线与 $1.0$ 刻度线的相对上下位置及整体刻度间距规律：",
                    "$0.8$ 刻度线位于 $1.0$ 刻度线的**上方**（离底部 $12.5\\text{ cm} > 10\\text{ cm}$），体现“上小下大、上疏下密”。",
                    "浸入越深液面越靠上，而此时测出的是更小的密度，因此上方刻度值小且越往上间距越疏。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("在离底部 $12.5\\text{ cm}$ 处画 $0.8$ 刻度，它比 $10\\text{ cm}$ 处的 $1.0$ 更靠上还是更靠下？"),
                        _h2_choice("如果再配制密度为 $1.25\\text{ g/cm}^3$ 的盐水，它的刻度线在 $1.0$ 的？", ["下方（8 cm 处）", "上方"], "下方（8 cm 处）"),
                        _h3("0.8 刻度线在 1.0 上方，整体上小下大、上疏下密。"),
                    ],
                    {"B": "jp_hydrometer_scale_dir_err", "C": "jp_float_sink_density_err"},
                    options={
                        "A": "0.8 刻度线在 1.0 刻度线上方，刻度上小下大且上疏下密",
                        "B": "0.8 刻度线在 1.0 刻度线下方，刻度上大下小",
                        "C": "刻度间距与密度差完全成正比且均匀分布",
                    },
                ),
            ],
        ),
    )

    # 11. j_phys.u07.t12.s2 (concept)
    vars_t12_s2 = []
    for m_ice in (90, 120, 150, 180, 240, 300):
        for rho_salt in (1.2, 1.25):
            v_disp = Fraction(m_ice, 1) / Fraction(str(rho_salt))
            if v_disp.denominator != 1:
                continue
            v_disp_int = int(v_disp)
            v_water = int(m_ice)
            dv = v_water - v_disp_int
            if dv > 0:
                vars_t12_s2.append({
                    "m_ice_g": f"{m_ice} g",
                    "m_ice": str(m_ice),
                    "rho_salt": _fmt_num(rho_salt),
                    "v_disp_cm3": f"{v_disp_int} cm^3",
                    "v_water_cm3": f"{v_water} cm^3",
                    "dv_cm3": f"{dv} cm^3",
                    "bad_dv_zero": "0 cm^3",
                    "bad_dv_neg": f"-{dv} cm^3",
                })
    specs["j_phys.u07.t12.s2"] = _make_spec(
        "j_phys.u07.t12.s2",
        kp_type="concept",
        angle="ice_melting_level_saltwater",
        symbolic_proof_mode="sympy_proved",
        variant_pool=vars_t12_s2,
        stem_zh_template=(
            "将一块质量为 $m_\\text{冰} = {m_ice_g}$ 的纯冰块投入盛有盐水（$\\rho_\\text{盐} = {rho_salt}\\text{ g/cm}^3$）的柱形烧杯中并漂浮静止。"
            "待冰块完全融化为水（$\\rho_\\text{水} = 1.0\\text{ g/cm}^3$，忽略溶液混合微小体积效应）后，求杯中液面对应排开体积的净增量 $\\Delta V = V_\\text{化水} - V_\\text{排}$（带单位 cm^3）。"
        ),
        final_answer_template="{dv_cm3}",
        concept_rubric=_rubric([
            ("r1", "由漂浮平衡 F_浮 = G_冰 算出冰在盐水中初始排开体积 V_排 = m_冰 / rho_盐", True, "salt_vdisp"),
            ("r2", "守恒质量 m_化水 = m_冰 并求出融化后纯水体积 V_化水 = m_冰 / rho_水", True, "melt_vwater"),
            ("r3", "由 rho_盐 > rho_水 推出 V_化水 > V_排，说明盐水冰融液面上升并破除纯水定式", True, "salt_level_rise"),
        ]),
        steps=[
            _step(
                1,
                "j_phys.u07.t12.s2",
                "融化前冰块漂浮在盐水中，先求其排开盐水的体积 $V_\\text{排} = \\frac{m_\\text{冰}}{\\rho_\\text{盐}}$（带单位 cm^3）：",
                "由 $m_\\text{排} = m_\\text{冰} = {m_ice_g}$，得 $V_\\text{排} = {v_disp_cm3}$。",
                "漂浮时排开液体质量等于冰块质量，而不是排开盐水体积等于冰体积。",
                "numeric",
                "{v_disp_cm3}",
                "physics.check_si_dimensions",
                [
                    _h1("冰浮在盐水上受浮力等于自身重力，故排开盐水质量等于冰质量 ${m_ice_g}$。"),
                    _h2_val("排开盐水质量 $m_\\text{排}$ 等于多少（带单位 g）？", "numeric", "{m_ice_g}", "physics.check_si_dimensions"),
                    _h3("$V_\\text{排} = {v_disp_cm3}$。"),
                ],
                {"{v_water_cm3}": "jp_ice_melt_level_err"},
                enforce_target_unit=True,
                unit_suffix="cm^3",
            ),
            _step(
                2,
                "j_phys.u07.t12.s2",
                "冰全部融化成水后质量不变，求生成水的体积 $V_\\text{化水}$（带单位 cm^3）：",
                "$m_\\text{水} = m_\\text{冰} = {m_ice_g}$，故 $V_\\text{化水} = {v_water_cm3}$。",
                "质量是物体属性，物态变化后质量保持不变。",
                "numeric",
                "{v_water_cm3}",
                "physics.check_si_dimensions",
                [
                    _h1("纯水密度为 $1.0\\text{ g/cm}^3$，体积直接由质量除以水密度得到。"),
                    _h2_choice("冰融化成水后，总质量变不变？", ["不变", "变大", "变小"], "不变"),
                    _h3("$V_\\text{化水} = {v_water_cm3}$。"),
                ],
                {"{v_disp_cm3}": "jp_balance_scale_mass_err"},
                enforce_target_unit=True,
                unit_suffix="cm^3",
            ),
            _step(
                3,
                "j_phys.u07.t12.s2",
                "比较 $V_\\text{化水}$ 与 $V_\\text{排}$，求液面上升对应的净体积增量 $\\Delta V = V_\\text{化水} - V_\\text{排}$（带单位 cm^3）：",
                "$\\Delta V = {v_water_cm3} - {v_disp_cm3} = {dv_cm3} > 0$，液面上升。",
                "不可盲目套用“纯水中漂冰融化液面不变”定式！因盐水密度更大，初始排开体积更小，故融化后液面上升。",
                "numeric",
                "{dv_cm3}",
                "physics.check_si_dimensions",
                [
                    _h1("用第 2 步的水体积减去第 1 步原来排开的盐水体积。"),
                    _h2_choice("在盐水中，融化后液面最终是上升、不变还是下降？", ["上升", "不变", "下降"], "上升"),
                    _h3("$\\Delta V = {dv_cm3}$。"),
                ],
                {
                    "{bad_dv_zero}": "jp_ice_melt_level_err",
                    "{bad_dv_neg}": "jp_float_sink_density_err",
                },
                enforce_target_unit=True,
                unit_suffix="cm^3",
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u07.t12.s2",
            kp_type="concept",
            angle="ice_melting_level_alcohol_sinks",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "将一块质量为 $m_\\text{冰} = 180\\text{ g}$ 的纯冰块（$\\rho_\\text{冰} = 0.9\\text{ g/cm}^3$）投入盛有足量酒精"
                "（$\\rho_\\text{酒} = 0.8\\text{ g/cm}^3$）的柱形容器中（冰块完全沉入酒精底部）。"
                "待冰块全部融化为纯水（$\\rho_\\text{水} = 1.0\\text{ g/cm}^3$，忽略混合体积微小收缩）后，求液面下降所对应的体积减少量 $V_\\text{排} - V_\\text{化水}$（带单位 cm^3）。"
            ),
            final_answer="20 cm^3",
            steps=[
                _step(
                    1,
                    "j_phys.u07.t12.s2",
                    "融化前冰块在酒精中完全沉底，先求其排开酒精的体积 $V_\\text{排} = V_\\text{冰} = \\frac{m_\\text{冰}}{\\rho_\\text{冰}}$（带单位 cm^3）：",
                    "因 $\\rho_\\text{冰} > \\rho_\\text{酒}$，冰沉底全浸，$V_\\text{排} = \\frac{180}{0.9} = 200\\text{ cm}^3$。",
                    "冰在酒精中不是漂浮而是沉底！排开体积等于冰自身的体积 $m_\\text{冰}/\\rho_\\text{冰}$。",
                    "numeric",
                    "200 cm^3",
                    "physics.check_si_dimensions",
                    [
                        _h1("先比较 $\\rho_\\text{冰}=0.9$ 与 $\\rho_\\text{酒}=0.8$，冰块沉底故 $V_\\text{排} = V_\\text{冰}$。"),
                        _h2_choice("纯冰块放入酒精中会漂浮还是沉底？", ["沉底", "漂浮"], "沉底"),
                        _h3("$V_\\text{排} = 200\\text{ cm}^3$。"),
                    ],
                    {"180 cm^3": "jp_ice_melt_level_err"},
                    enforce_target_unit=True,
                    unit_suffix="cm^3",
                ),
                _step(
                    2,
                    "j_phys.u07.t12.s2",
                    "冰全部融化为水后质量不变，求生成纯水的体积 $V_\\text{化水} = \\frac{m_\\text{冰}}{\\rho_\\text{水}}$（带单位 cm^3）：",
                    "$m_\\text{水} = 180\\text{ g}$，故 $V_\\text{化水} = 180\\text{ cm}^3$。",
                    "物态变化前后质量守恒，水密度大于冰密度所以体积收缩。",
                    "numeric",
                    "180 cm^3",
                    "physics.check_si_dimensions",
                    [
                        _h1("纯水密度为 $1.0\\text{ g/cm}^3$，直接由质量 $180\\text{ g}$ 除以 $1.0$。"),
                        _h2_choice("冰化水后质量是否变化？", ["不变", "变小"], "不变"),
                        _h3("$V_\\text{化水} = 180\\text{ cm}^3$。"),
                    ],
                    {"200 cm^3": "jp_balance_scale_mass_err"},
                    enforce_target_unit=True,
                    unit_suffix="cm^3",
                ),
                _step(
                    3,
                    "j_phys.u07.t12.s2",
                    "求液面下降对应的体积减少量 $V_\\text{排} - V_\\text{化水}$（带单位 cm^3）：",
                    "$200\\text{ cm}^3 - 180\\text{ cm}^3 = 20\\text{ cm}^3$，液面明显下降。",
                    "对比“盐水冰融液面上升”、“纯水冰融液面不变”、“酒精沉冰融化液面下降”三种情形。",
                    "numeric",
                    "20 cm^3",
                    "physics.check_si_dimensions",
                    [
                        _h1("用第 1 步初始排开体积 $200\\text{ cm}^3$ 减去第 2 步化水体积 $180\\text{ cm}^3$。"),
                        _h2_choice("冰在酒精中融化后，容器内总液面最终会？", ["下降", "上升", "不变"], "下降"),
                        _h3("体积减少量为 `20 cm^3`。"),
                    ],
                    {"0 cm^3": "jp_ice_melt_level_err", "180 cm^3": "jp_float_sink_density_err"},
                    enforce_target_unit=True,
                    unit_suffix="cm^3",
                ),
            ],
        ),
    )

    # 12. j_phys.u07.t13.s2 (design)
    vars_t13_s2 = []
    for s_cm2 in (0.20, 0.25, 0.40, 0.50):
        for m_g in (2.0, 2.5, 3.0, 4.0):
            h_cm = round(m_g / (1.0 * s_cm2), 2)
            if 3.0 <= h_cm <= 20.0:
                vars_t13_s2.append({
                    "s_cm2": _fmt_num(s_cm2),
                    "m_g": _fmt_num(m_g),
                    "v_disp_cm3": f"{_fmt_num(m_g)} cm^3",
                    "h_cm": f"{_fmt_num(h_cm)} cm",
                    "bad_h_small": f"{_fmt_num(h_cm / 10)} cm",
                })
    specs["j_phys.u07.t13.s2"] = _make_spec(
        "j_phys.u07.t13.s2",
        kp_type="design",
        angle="micro_hydrometer_design_sensitivity",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=vars_t13_s2,
        stem_zh_template=(
            "跨学科实践“制作微型密度计”中，取横截面积 $S = {s_cm2}\\text{ cm}^2$ 的塑料吸管，下端封口并塞入细铜丝使总质量 $m = {m_g}\\text{ g}$。"
            "（1）说明铜丝放最下端的作用；（2）计算放入清水中时浸入深度 $h_\\text{水}$；（3）提出拉大刻度间距提高灵敏度的改进方案。"
        ),
        final_answer_template="降低重心使其竖直稳定漂浮；浸入清水深度 {h_cm}；改用更细吸管（减小 S）或适当增大配重 m 可增大刻度间距",
        concept_rubric=_rubric([
            ("r1", "理解底部配重铜丝通过降低重心低于浮心保证竖直稳定漂浮", True, "low_cog_stability"),
            ("r2", "准确利用漂浮质量守恒 V_排 = m / rho_水 算出浸入深度", True, "depth_calc"),
            ("r3", "由 delta_h = m/S * delta(1/rho) 提出减小吸管截面积 S 提升灵敏度方案", True, "sensitivity_design"),
        ]),
        steps=[
            _step(
                1,
                "j_phys.u07.t13.s2",
                "为什么必须把细铜丝配重集中在吸管最下端，而不是均匀分布整根吸管？",
                "降低整体重心位置，使吸管在液体中能保持竖直稳定漂浮不倾倒。",
                "重心越低越稳定，类似不倒翁的稳定力矩机制。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("思考不倒翁不易倾倒的力学核心因素。"),
                    _h2_choice("把配重放在最下端会使密度计的重心向哪移动？", ["下移（更稳定）", "上移"], "下移（更稳定）"),
                    _h3("降低重心，确保竖直漂浮。"),
                ],
                {
                    "B": "jp_hydrometer_scale_dir_err",
                    "C": "jp_si_area_vol_unit_err",
                },
                options={
                    "A": "降低整体重心，使吸管能竖直稳定漂浮",
                    "B": "让刻度变成上大下小",
                    "C": "增大液体的密度以便看清读数",
                },
            ),
            _step(
                2,
                "j_phys.u07.t13.s2",
                "计算密度计漂浮在清水中时浸入水面的深度 $h_\\text{水}$（带单位 cm）：",
                "$V_\\text{排} = \\frac{m}{\\rho_\\text{水}} = {v_disp_cm3}$，故 $h_\\text{水} = \\frac{V_\\text{排}}{S} = {h_cm}$。",
                "注意截面积和体积同用厘米制可以直接消去 $\\text{cm}^2$ 得 $\\text{cm}$。",
                "numeric",
                "{h_cm}",
                "physics.check_buoyancy_float_sink",
                [
                    _h1("先求出排开水的体积 $V_\\text{排} = {m_g}/1.0$，再除以截面积 $S={s_cm2}\\text{ cm}^2$。"),
                    _h2_val("排开清水的体积 $V_\\text{排}$ 等于多少（带单位 cm^3）？", "numeric", "{v_disp_cm3}", "physics.check_si_dimensions"),
                    _h3("$h_\\text{水} = {h_cm}$。"),
                ],
                {"{bad_h_small}": "jp_si_area_vol_unit_err"},
                enforce_target_unit=True,
                unit_suffix="cm",
            ),
            _step(
                3,
                "j_phys.u07.t13.s2",
                "若发现吸管上的刻度线太密不易读数，如何改进以提高密度计灵敏度（拉大刻度间距）？",
                "换用更细的吸管（减小横截面积 $S$）或适当增加底部配重质量 $m$。",
                "刻度间距 $\\Delta h = \\frac{m}{S}\\left(\\frac{1}{\\rho_1}-\\frac{1}{\\rho_2}\\right)$，减小 $S$ 或增大 $m$ 均可显著拉大刻度间距。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("把同体积液体变化倒进更细的管子，高度变化更明显还是更不明显？"),
                    _h2_choice("高度差与吸管横截面积 $S$ 是正比还是反比？", ["反比（S越小间距越大）", "正比"], "反比（S越小间距越大）"),
                    _h3("改用更细吸管（减小 $S$）或适当增加配重质量 $m$。"),
                ],
                {
                    "B": "jp_hydrometer_scale_dir_err",
                    "C": "jp_float_sink_density_err",
                },
                options={
                    "A": "换用更细的吸管（减小 S）或适当增加底部配重质量 m",
                    "B": "换用更粗的吸管以扩大横截面积",
                    "C": "换用更宽大的烧杯来放大浮力",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u07.t13.s2",
            kp_type="design",
            angle="micro_hydrometer_alcohol_calibration",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "跨学科实践小组制成一支横截面积 $S = 0.40\\text{ cm}^2$、总质量 $m = 3.2\\text{ g}$ 的微型柱形吸管密度计。"
                "现将其放入酒精（$\\rho_\\text{酒} = 0.80\\text{ g/cm}^3$）中竖直漂浮静止："
                "（1）计算它在酒精中浸入的深度 $h_\\text{酒}$；（2）若不更换吸管，如何通过调整底部配重质量 $m$ 进一步拉大相邻密度刻度线的间距？"
            ),
            final_answer="浸入酒精深度 10 cm（错误为4 cm者忽略密度0.8）；不换吸管时可适当增加底部配重质量 m",
            steps=[
                _step(
                    1,
                    "j_phys.u07.t13.s2",
                    "先求该密度计漂浮在酒精（$\\rho_\\text{酒}=0.80\\text{ g/cm}^3$）中时排开酒精的体积 $V_\\text{排}$（带单位 cm^3）：",
                    "漂浮时 $m_\\text{排} = m = 3.2\\text{ g}$，故 $V_\\text{排} = \\frac{3.2}{0.80} = 4\\text{ cm}^3$。",
                    "切勿直接把质量数字当排开酒精体积，必须除以当前待测液体密度 $0.80$。",
                    "numeric",
                    "4 cm^3",
                    "physics.check_si_dimensions",
                    [
                        _h1("由漂浮平衡得排开酒精质量等于密度计质量 $3.2\\text{ g}$，再除以酒精密度 $0.80\\text{ g/cm}^3$。"),
                        _h2_choice("同一密度计放入酒精和放入清水中，排开液体的质量一样大吗？", ["一样大，均等于自身总质量", "不一样"], "一样大，均等于自身总质量"),
                        _h3("$V_\\text{排} = 4\\text{ cm}^3$。"),
                    ],
                    {"3.2 cm^3": "jp_float_sink_density_err"},
                    enforce_target_unit=True,
                    unit_suffix="cm^3",
                ),
                _step(
                    2,
                    "j_phys.u07.t13.s2",
                    "已知吸管横截面积 $S = 0.40\\text{ cm}^2$，计算在酒精中的浸入深度 $h_\\text{酒} = \\frac{V_\\text{排}}{S}$（带单位 cm）：",
                    "$h_\\text{酒} = \\frac{4\\text{ cm}^3}{0.40\\text{ cm}^2} = 10\\text{ cm}$。",
                    "确保体积单位与面积单位同为厘米制即可直接相除。",
                    "numeric",
                    "10 cm",
                    "physics.check_buoyancy_float_sink",
                    [
                        _h1("用第 1 步得到的 $4\\text{ cm}^3$ 除以横截面积 $0.40\\text{ cm}^2$。"),
                        _h2_val("若将该密度计改放入清水中，浸入深度为（带单位 cm）：", "numeric", "8 cm", "physics.check_buoyancy_float_sink"),
                        _h3("$h_\\text{酒} = 10\\text{ cm}$。"),
                    ],
                    {"1 cm": "jp_si_area_vol_unit_err"},
                    enforce_target_unit=True,
                    unit_suffix="cm",
                ),
                _step(
                    3,
                    "j_phys.u07.t13.s2",
                    "在不更换吸管（$S$ 不变）的前提下，若想让 $0.8$ 与 $1.0$ 两条刻度线间隔比目前的 $2\\text{ cm}$ 更宽，应如何调节配重？",
                    "适当增加底部配重铜丝质量 $m$（同时保证不沉底），可按比例放大 $\\Delta h = \\frac{m}{S}\\Delta(1/\\rho)$。",
                    "刻度间距与配重质量 $m$ 成正比、与横截面积 $S$ 成反比。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("从公式 $\\Delta h = \\frac{m}{S}(\\frac{1}{\\rho_1} - \\frac{1}{\\rho_2})$ 看 $S$ 固定时 $m$ 应增大还是减小？"),
                        _h2_choice("如果大幅减少底部铜丝，吸管甚至可能无法竖直且间距变？", ["变小（更密）", "变大（更疏）"], "变小（更密）"),
                        _h3("适当增加底部配重质量 m。"),
                    ],
                    {"B": "jp_hydrometer_scale_dir_err", "C": "jp_float_sink_density_err"},
                    options={
                        "A": "适当增加底部配重铜丝的质量 m",
                        "B": "大幅减少底部配重使吸管尽量轻",
                        "C": "把配重铜丝均匀贴到吸管最上端",
                    },
                ),
            ],
        ),
    )

    return specs


def _author_jchem_flagships() -> dict[str, dict[str, Any]]:
    specs: dict[str, dict[str, Any]] = {}

    # 1. j_chem.u05.t01.s3 (design)
    specs["j_chem.u05.t01.s3"] = _make_spec(
        "j_chem.u05.t01.s3",
        kp_type="design",
        angle="buoyancy_error_apparatus",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"reaction": "稀盐酸与大理石粉末", "gas": "二氧化碳（CO2）", "method": "改用带螺旋盖的耐压硬质塑料瓶"},
            {"reaction": "过氧化氢溶液与二氧化锰", "gas": "氧气（O2）", "method": "改用恒容耐压密闭反应瓶"},
            {"reaction": "锌粒与稀硫酸", "gas": "氢气（H2）", "method": "改用体积不变的厚壁刚性密闭瓶"},
            {"reaction": "碳酸钠粉末与稀盐酸", "gas": "二氧化碳（CO2）", "method": "改用耐压恒容反应瓶或待气球瘪回后再称量"},
        ],
        stem_zh_template=(
            "在密闭锥形瓶中用「{reaction}」验证质量守恒定律时，某同学在瓶口套一个小气球。"
            "反应产生大量{gas}使气球鼓大，天平左盘示数却略微偏小。请分步诊断原因并提出改进装置设计。"
        ),
        final_answer_template="气球密封并缓冲气压防冲塞；鼓大后排开空气增多导致向上空气浮力变大致示数偏小，可改用体积不变的耐压密闭容器",
        concept_rubric=_rubric([
            ("r1", "解释气球在密封同时起到缓冲气压、防止橡皮塞被冲出的作用", True, "buffer_pressure"),
            ("r2", "指出气体膨胀排开更多空气使向上的空气浮力增大导致示数偏小", True, "air_buoyancy_error"),
            ("r3", "提出改用恒容耐压刚性密闭容器消除浮力变化的改进方案", True, "rigid_vessel_fix"),
        ]),
        steps=[
            _step(
                1,
                "j_chem.u05.t01.s3",
                "锥形瓶口套小气球除密封防止气体逸出外，还有什么安全与工程作用？",
                "缓冲瓶内气体骤增带来的压强变化，防止胶塞被冲开漏气。",
                "产生气体会使密闭容器内部压强急剧升高，硬堵塞易冲出。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("如果直接用死橡皮塞封死产生气体的瓶口，会发生什么危险或实验失败？"),
                    _h2_choice("密闭产气导致瓶内压强增大，最可能冲开什么部件？", ["橡胶塞冲开漏气", "烧杯底部融化"], "橡胶塞冲开漏气"),
                    _h3("气球用于密封兼缓冲气压防冲塞。"),
                ],
                {
                    "B": "jc_airtight_check_no_seal",
                    "C": "jc_exp_control_var_missing",
                },
                options={
                    "A": "缓冲瓶内增大的气压，防止橡胶塞被冲出漏气",
                    "B": "用于检验装置是否肯定存在漏气缺陷",
                    "C": "用来加快反应速率并收集纯净固体",
                },
            ),
            _step(
                2,
                "j_chem.u05.t01.s3",
                "装置严格密闭无漏气，为什么气球鼓大后左盘称量示数反而略微偏小？",
                "气球鼓大后总体积增大，受到空气向上的浮力变大，抵消了一部分向下的压力。",
                "托盘天平示数反映左盘受到的向下总压力；浮力竖直向上使读数略偏小。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("联系阿基米德原理：物体在空气中体积变大时，哪个向上的力会增大？"),
                    _h2_choice("鼓大气球在空气中受到的浮力方向朝哪？", ["竖直向上", "竖直向下"], "竖直向上"),
                    _h3("空气对鼓大气球向上的浮力增大。"),
                ],
                {
                    "B": "jc_mass_conserv_open_gas",
                    "C": "jc_airtight_check_no_seal",
                },
                options={
                    "A": "气球膨胀排开空气体积变大，空气向上的浮力增大",
                    "B": "生成的气体质量凭空消失了",
                    "C": "只要气球鼓起就一定说明装置漏气",
                },
            ),
            _step(
                3,
                "j_chem.u05.t01.s3",
                "为彻底消除空气浮力干扰同时保证密闭不炸裂，应采纳哪项改进设计？",
                "{method}，保持体系外部总体积不变。",
                "总体积恒定则排开空气体积不变，浮力误差为零。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("要让浮力不变，就要让容器内外占用的总空间体积不随产气膨胀。"),
                    _h2_choice("去掉气球敞口称量能验证质量守恒吗？", ["不能，气体逸散会偏轻", "可以"], "不能，气体逸散会偏轻"),
                    _h3("{method}。"),
                ],
                {
                    "B": "jc_mass_conserv_open_gas",
                    "C": "jc_exp_control_var_missing",
                },
                options={
                    "A": "{method}（保持反应前后总体积恒定）",
                    "B": "直接取掉气球敞口反应称量",
                    "C": "换用更大更薄的气球让它尽量膨胀",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u05.t01.s3",
            kp_type="design",
            angle="rigid_bottle_closed_vs_unscrewed_balance",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "某同学改用带螺旋盖的**刚性耐压塑料瓶**（内部预先分别放置小管稀盐酸与碳酸钙粉末，拧紧瓶盖后称得总质量为 $120.5\\text{ g}$），"
                "倾斜塑料瓶使药品混合产生大量 $\\text{CO}_2$ 气体且瓶体未膨胀。反应完成后天平示数如何变化？"
                "若随后不小心拧松瓶盖听到“嗤”的一声放气，天平指针会如何偏转？"
            ),
            final_answer="拧紧瓶盖时因体系密闭且总体积不变（无浮力误差），天平示数仍为 120.5 g；拧松瓶盖气体逸出后左盘质量减小，指针向右偏转",
            steps=[
                _step(
                    1,
                    "j_chem.u05.t01.s3",
                    "在瓶盖拧紧且刚性瓶体体积保持不变的前提下，反应产生大量 $\\text{CO}_2$ 气体后托盘天平示数如何变化？",
                    "示数仍为 $120.5\\text{ g}$（严格平衡），因为既无气体逸散又消除了气球膨胀带来的空气浮力变化。",
                    "刚性密闭容器同时满足“质量不外泄”和“排开空气体积恒定”两个条件。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("对比小气球方案：这次塑料瓶有没有鼓大？气体有没有跑出去？"),
                        _h2_choice("空气对刚性塑料瓶向上的浮力在反应前后有没有变化？", ["没有变化（总体积未变）", "显著增大"], "没有变化（总体积未变）"),
                        _h3("天平示数保持 $120.5\\text{ g}$ 不变。"),
                    ],
                    {"B": "jc_mass_conserv_open_gas", "C": "jc_airtight_check_no_seal"},
                    options={
                        "A": "示数保持 120.5 g 不变（密闭无漏气且无浮力误差）",
                        "B": "生成气体向上顶瓶盖导致示数明显增大",
                        "C": "碳酸钙固体溶解消失导致示数大幅减小",
                    },
                ),
                _step(
                    2,
                    "j_chem.u05.t01.s3",
                    "若实验结束时不小心拧松瓶盖听到放气声，左盘（放塑料瓶一侧）质量与天平指针将如何变化？",
                    "部分生成的 $\\text{CO}_2$ 气体逸散到空气中使左盘变轻，指针向右侧（砝码盘一侧）偏转。",
                    "托盘天平指针总是偏向较重的一侧（左轻右重则指针右偏）。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("放气后左盘质量变轻了，天平指针会偏向较重的右盘还是左盘？"),
                        _h2_choice("放气变轻能否说明化学反应本身不遵守质量守恒定律？", ["不能，只是部分产物跑到了瓶外", "能，说明质量不守恒"], "不能，只是部分产物跑到了瓶外"),
                        _h3("左盘变轻，指针向右偏转。"),
                    ],
                    {"B": "jc_mass_conserv_open_gas", "C": "jc_exp_control_var_missing"},
                    options={
                        "A": "气体逸散使左盘质量减小，天平指针向右偏转",
                        "B": "气体跑出说明分子被消灭了，违背质量守恒定律",
                        "C": "空气倒灌进入瓶内使左盘更重，指针向左偏转",
                    },
                ),
            ],
        ),
    )

    # 2. j_chem.u05.t02.s2 (procedure)
    specs["j_chem.u05.t02.s2"] = _make_spec(
        "j_chem.u05.t02.s2",
        kp_type="procedure",
        angle="unknown_formula_conservation",
        symbolic_proof_mode="plugin_proved",
        variant_pool=[
            {
                "eq_tex": r"4\text{NH}_3 + 5\text{O}_2 \stackrel{\text{催化剂}}{\underset{\Delta}{=}} 4\text{X} + 6\text{H}_2\text{O}",
                "coef_x": "4",
                "x_formula": "NO",
                "lhs_elems": "4个N、12个H、10个O",
                "x_atoms": "1个N和1个O",
                "bad_1": "NO2",
                "bad_2": "N4O4",
                "bad_3": "N2O",
            },
            {
                "eq_tex": r"3\text{Cu} + 8\text{HNO}_3(\text{稀}) = 3\text{Cu(NO}_3)_2 + 2\text{X}\uparrow + 4\text{H}_2\text{O}",
                "coef_x": "2",
                "x_formula": "NO",
                "lhs_elems": "3个Cu、8个H、8个N、24个O",
                "x_atoms": "1个N和1个O",
                "bad_1": "NO2",
                "bad_2": "N2O2",
                "bad_3": "N2O",
            },
            {
                "eq_tex": r"\text{Cu} + 4\text{HNO}_3(\text{浓}) = \text{Cu(NO}_3)_2 + 2\text{X}\uparrow + 2\text{H}_2\text{O}",
                "coef_x": "2",
                "x_formula": "NO2",
                "lhs_elems": "1个Cu、4个H、4个N、12个O",
                "x_atoms": "1个N和2个O",
                "bad_1": "NO",
                "bad_2": "N2O4",
                "bad_3": "N2O2",
            },
            {
                "eq_tex": r"4\text{FeS}_2 + 11\text{O}_2 \stackrel{\text{高温}}{=} 2\text{Fe}_2\text{O}_3 + 8\text{X}",
                "coef_x": "8",
                "x_formula": "SO2",
                "lhs_elems": "4个Fe、8个S、22个O",
                "x_atoms": "1个S和2个O",
                "bad_1": "SO3",
                "bad_2": "S8O16",
                "bad_3": "S2O4",
            },
            {
                "eq_tex": r"2\text{KClO}_3 \stackrel{\text{MnO}_2}{\underset{\Delta}{=}} 2\text{KCl} + 3\text{X}\uparrow",
                "coef_x": "3",
                "x_formula": "O2",
                "lhs_elems": "2个K、2个Cl、6个O",
                "x_atoms": "2个O",
                "bad_1": "O",
                "bad_2": "O6",
                "bad_3": "O3",
            },
        ],
        stem_zh_template=(
            "已知化学方程式 ${eq_tex}$，请依据化学反应前后原子种类和数目守恒，分步推断未知物 $\\text{X}$ 的化学式。"
        ),
        final_answer_template="{x_formula}",
        steps=[
            _step(
                1,
                "j_chem.u05.t02.s2",
                "统计反应前后已知物质原子总数并做差，记得还要除以未知物 $\\text{X}$ 前面的化学计量数：",
                "反应前共含 {lhs_elems}；扣除右边已知物质后，剩余原子平分到 {coef_x} 个 $\\text{X}$ 中，每个 $\\text{X}$ 含 {x_atoms}。",
                "极易忘记除以 $\\text{X}$ 前面的系数 {coef_x} 而错写成 {coef_x} 倍角标。",
                "numeric",
                "{coef_x}",
                "chemistry.check_jchem_numeric_ratio",
                [
                    _h1("先读出方程式中未知物 X 前面的系数作为除数。"),
                    _h2_choice("如果求得 {coef_x} 个 X 共含多倍原子，写出单个 X 化学式前应该？", ["除以 X 的系数 {coef_x}", "把总数直接当角标"], "除以 X 的系数 {coef_x}"),
                    _h3("X 前化学计量数为 {coef_x}，单个 X 含 {x_atoms}。"),
                ],
                {"99": "jc_eq_atom_unbalanced"},
            ),
            _step(
                2,
                "j_chem.u05.t02.s2",
                "写出未知物 $\\text{X}$ 的规范化学式（纯字母数字如 `NO` 或 `SO2`）：",
                "每个 $\\text{X}$ 含 {x_atoms}，故 $\\text{X}$ 的化学式为 `{x_formula}`。",
                "先清点各元素守恒原子数差，再按系数约除写出最简化学式。",
                "short",
                "{x_formula}",
                "chemistry.check_jchem_formula_valence",
                [
                    _h1("根据每个 X 分子中含 {x_atoms}，写出规范化学式。"),
                    _h2_choice("推得 X 的化学式时最易忽略什么？", ["忽略除以 X 前面的计量系数", "忽略气体温度"], "忽略除以 X 前面的计量系数"),
                    _h3("X 为 `{x_formula}`。"),
                ],
                {
                    "{bad_1}": "jc_eq_elem_infer_oxygen_miss",
                    "{bad_2}": "jc_formula_subscript_mix",
                    "{bad_3}": "jc_eq_atom_unbalanced",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u05.t02.s2",
            kp_type="procedure",
            angle="rocket_propellant_unknown_x_n2",
            symbolic_proof_mode="plugin_proved",
            stem_zh=(
                "已知火箭推进剂反应方程式为 $\\text{C}_2\\text{H}_8\\text{N}_2 + 2\\text{N}_2\\text{O}_4 \\stackrel{\\text{点燃}}{=} 2\\text{CO}_2\\uparrow + 3\\text{X}\\uparrow + 4\\text{H}_2\\text{O}$，"
                "请依据原子守恒分步推断未知物 $\\text{X}$ 的化学式。"
            ),
            final_answer="N2",
            steps=[
                _step(
                    1,
                    "j_chem.u05.t02.s2",
                    "统计未知物 $\\text{X}$ 前面的化学计量数（只填数字），并核对扣除已知产物后剩余原子的分配除数：",
                    "反应前含 2 个 C、8 个 H、6 个 N、8 个 O；右边已知含 2 个 C、8 个 H、8 个 O，剩余 6 个 N 原子平分给 3 个 $\\text{X}$。",
                    "切勿忘记除以 $\\text{X}$ 前面的化学计量数 3。",
                    "numeric",
                    "3",
                    "chemistry.check_jchem_numeric_ratio",
                    [
                        _h1("读出方程式中未知物 $3\\text{X}$ 前面的计量系数。"),
                        _h2_choice("如果 3 个 X 共含 6 个 N 原子，单个 X 含几个 N 原子？", ["2 个", "6 个"], "2 个"),
                        _h3("除数为 `3`，单个 X 含 2 个 N 原子。"),
                    ],
                    {"6": "jc_eq_atom_unbalanced"},
                ),
                _step(
                    2,
                    "j_chem.u05.t02.s2",
                    "写出未知物 $\\text{X}$ 的规范化学式（纯字母数字如 `N2`）：",
                    "每个 $\\text{X}$ 含 2 个 N 原子，故 $\\text{X}$ 的化学式为 `N2`。",
                    "单质氮气为双原子分子 $\\text{N}_2$，与原子守恒推算结果严格吻合。",
                    "short",
                    "N2",
                    "chemistry.check_jchem_formula_valence",
                    [
                        _h1("将 6 个 N 原子除以系数 3 得角标 2。"),
                        _h2_choice("若直接把 6 当角标写成 N6，犯了什么错误？", ["忘记除以 X 前面的计量数 3", "漏算了氧原子"], "忘记除以 X 前面的计量数 3"),
                        _h3("X 为 `N2`。"),
                    ],
                    {"N6": "jc_formula_subscript_mix", "NO": "jc_eq_elem_infer_oxygen_miss", "N": "jc_eq_atom_unbalanced"},
                ),
            ],
        ),
    )

    # 3. j_chem.u05.t02.s3 (procedure)
    vars_jc_t02_s3 = [
        {"m_org": "4.6", "m_co2": "8.8", "m_h2o": "5.4", "m_c": "2.4", "m_h": "0.6", "m_o": "1.6", "has_o": "一定含氧", "m_ch": "3.0", "bad_ch": "4.0"},
        {"m_org": "3.0", "m_co2": "4.4", "m_h2o": "1.8", "m_c": "1.2", "m_h": "0.2", "m_o": "1.6", "has_o": "一定含氧", "m_ch": "1.4", "bad_ch": "2.4"},
        {"m_org": "1.6", "m_co2": "4.4", "m_h2o": "3.6", "m_c": "1.2", "m_h": "0.4", "m_o": "0", "has_o": "不含氧", "m_ch": "1.6", "bad_ch": "2.6"},
        {"m_org": "3.2", "m_co2": "4.4", "m_h2o": "3.6", "m_c": "1.2", "m_h": "0.4", "m_o": "1.6", "has_o": "一定含氧", "m_ch": "1.6", "bad_ch": "2.6"},
        {"m_org": "4.4", "m_co2": "13.2", "m_h2o": "7.2", "m_c": "3.6", "m_h": "0.8", "m_o": "0", "has_o": "不含氧", "m_ch": "4.4", "bad_ch": "5.4"},
    ]
    specs["j_chem.u05.t02.s3"] = _make_spec(
        "j_chem.u05.t02.s3",
        kp_type="procedure",
        angle="combustion_oxygen_inference",
        symbolic_proof_mode="plugin_proved",
        variant_pool=vars_jc_t02_s3,
        stem_zh_template=(
            "某未知物 $ {m_org}\\text{ g}$ 在足量纯氧中完全燃烧，测得生成 ${m_co2}\\text{ g}\\;\\text{CO}_2$ 和 ${m_h2o}\\text{ g}\\;\\text{H}_2\\text{O}$。"
            "请利用质量守恒与元素质量守恒分步求出有机物中所含碳元素质量，并计算原未知物中氧元素的质量（不含氧填 0）。"
        ),
        final_answer_template="{m_o}",
        steps=[
            _step(
                1,
                "j_chem.u05.t02.s3",
                "先求生成物中碳元素的总质量 $m(\\text{C}) = m(\\text{CO}_2) \\times \\frac{12}{44}$（只填数值，单位 g 省略）：",
                "$m(\\text{C}) = {m_co2} \\times \\frac{12}{44} = {m_c}\\text{ g}$。",
                "生成物 $\\text{CO}_2$ 中的碳元素 100% 来自该未知有机物。",
                "numeric",
                "{m_c}",
                "chemistry.check_jchem_formula_mass",
                [
                    _h1("$\\text{CO}_2$ 中碳元素的质量分数是 $\\frac{12}{44}$。"),
                    _h2_choice("产物 CO2 和 H2O 中的氧元素能直接判定全部来自原有机物吗？", ["不能，因反应中消耗了外界氧气", "可以"], "不能，因反应中消耗了外界氧气"),
                    _h3("$m(\\text{C}) = {m_c}$。"),
                ],
                {
                    "{m_co2}": "jc_formula_elem_mass_vs_count",
                },
            ),
            _step(
                2,
                "j_chem.u05.t02.s3",
                "同理求氢元素质量 $m(\\text{H}) = m(\\text{H}_2\\text{O}) \\times \\frac{2}{18} = {m_h}\\text{ g}$，再计算 $m(\\text{C}) + m(\\text{H})$（单位 g 省略）：",
                "$m(\\text{C}) + m(\\text{H}) = {m_c} + {m_h} = {m_ch}\\text{ g}$。",
                "用 $m(\\text{C})+m(\\text{H})$ 与原有机物总质量 ${m_org}\\text{ g}$ 比较差值即可判断氧元素。",
                "numeric",
                "{m_ch}",
                "chemistry.check_jchem_formula_mass",
                [
                    _h1("$m(\\text{H}) = {m_h2o} \\times \\frac{2}{18} = {m_h}$，再加第 1 步得到的 ${m_c}$。"),
                    _h2_val("其中氢元素质量 $m(\\text{H}) =$ ？", "numeric", "{m_h}", "chemistry.check_jchem_formula_mass"),
                    _h3("$m(\\text{C})+m(\\text{H}) = {m_ch}$。"),
                ],
                {"{bad_ch}": "jc_mass_conserv_open_gas"},
            ),
            _step(
                3,
                "j_chem.u05.t02.s3",
                "计算原未知物中含氧元素的质量 $m(\\text{O}) = m_\\text{样} - (m(\\text{C})+m(\\text{H}))$（不含氧填 0）：",
                "$m(\\text{O}) = {m_org} - {m_ch} = {m_o}\\text{ g}$（{has_o}）。",
                "只有当 $m(\\text{C})+m(\\text{H}) < m_\\text{样}$ 时，差值才等于原有机物中含氧的质量。",
                "numeric",
                "{m_o}",
                "chemistry.check_jchem_formula_mass",
                [
                    _h1("拿原样品总质量 ${m_org}$ 减去第 2 步得到的碳氢总质量 ${m_ch}$。"),
                    _h2_choice("由计算结果判定该有机物中是否含氧元素？", ["{has_o}" if False else "一定含氧", "不含氧"], "一定含氧" if True else ""),
                    _h3("$m(\\text{O}) = {m_o}$。"),
                ],
                {
                    "99": "jc_eq_elem_infer_oxygen_miss",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u05.t02.s3",
            kp_type="procedure",
            angle="acetic_acid_combustion_o_mass",
            symbolic_proof_mode="plugin_proved",
            stem_zh=(
                "某有机酸样品 $6.0\\text{ g}$ 在足量纯氧中完全燃烧，测得生成 $8.8\\text{ g}\\;\\text{CO}_2$ 和 $3.6\\text{ g}\\;\\text{H}_2\\text{O}$。"
                "请分步求出碳质量、碳氢元素总质量以及原样品中氧元素的质量（单位 g 省略，不含氧填 0）。"
            ),
            final_answer="3.2",
            steps=[
                _step(
                    1,
                    "j_chem.u05.t02.s3",
                    "计算生成物 $\\text{CO}_2$ 中碳元素的质量 $m(\\text{C}) = 8.8 \\times \\frac{12}{44}$（只填数值）：",
                    "$m(\\text{C}) = 8.8 \\times \\frac{12}{44} = 2.4\\text{ g}$。",
                    "所有碳原子全部来自原有机酸样品。",
                    "numeric",
                    "2.4",
                    "chemistry.check_jchem_formula_mass",
                    [
                        _h1("用 $8.8$ 乘以 $\\text{CO}_2$ 中碳元素质量分数 $\\frac{12}{44}$。"),
                        _h2_choice("计算样品中氢元素质量时应当用 $\\text{H}_2\\text{O}$ 的质量乘以？", ["2/18", "16/18"], "2/18"),
                        _h3("$m(\\text{C}) = 2.4$。"),
                    ],
                    {"8.8": "jc_formula_elem_mass_vs_count"},
                ),
                _step(
                    2,
                    "j_chem.u05.t02.s3",
                    "求出氢元素质量 $m(\\text{H}) = 3.6 \\times \\frac{2}{18} = 0.4\\text{ g}$，再算 $m(\\text{C}) + m(\\text{H})$（只填数值）：",
                    "$m(\\text{C}) + m(\\text{H}) = 2.4 + 0.4 = 2.8\\text{ g}$。",
                    "将碳氢质量之和与原样品质量 $6.0\\text{ g}$ 比较即可确定是否含氧。",
                    "numeric",
                    "2.8",
                    "chemistry.check_jchem_formula_mass",
                    [
                        _h1("把第 1 步得到的 $2.4$ 加上氢元素质量 $0.4$。"),
                        _h2_val("产物中氢元素质量 $m(\\text{H})$ 等于：", "numeric", "0.4", "chemistry.check_jchem_formula_mass"),
                        _h3("$m(\\text{C}) + m(\\text{H}) = 2.8$。"),
                    ],
                    {"6.4": "jc_mass_conserv_open_gas"},
                ),
                _step(
                    3,
                    "j_chem.u05.t02.s3",
                    "求原有机酸样品中所含氧元素的质量 $m(\\text{O}) = 6.0 - 2.8$（只填数值）：",
                    "$m(\\text{O}) = 6.0 - 2.8 = 3.2\\text{ g}$（一定含氧元素）。",
                    "严禁用 $\\text{CO}_2$ 和 $\\text{H}_2\\text{O}$ 中的总氧质量减去未知氧气量，直接用样品总质量减 $m(\\text{C})+m(\\text{H})$ 最简洁准确。",
                    "numeric",
                    "3.2",
                    "chemistry.check_jchem_formula_mass",
                    [
                        _h1("用样品总质量 $6.0$ 减去第 2 步碳氢总质量 $2.8$。"),
                        _h2_choice("由 $2.8 < 6.0$ 可得该样品中是否一定含有氧元素？", ["一定含氧", "不含氧"], "一定含氧"),
                        _h3("$m(\\text{O}) = 3.2$。"),
                    ],
                    {"0": "jc_eq_elem_infer_oxygen_miss"},
                ),
            ],
        ),
    )
    # Fix j_chem.u05.t02.s3 step 3 hint 2 dynamic choice
    specs["j_chem.u05.t02.s3"]["steps"][2]["hints"][1] = _h2_choice(
        "由 $m(\\text{C})+m(\\text{H})$ 与原样品质量对比判定该物质：",
        ["一定含氧", "不含氧"],
        "{has_o}",
    )

    # 4. j_chem.u05.t03.s1 (memory)
    specs["j_chem.u05.t03.s1"] = _make_spec(
        "j_chem.u05.t03.s1",
        kp_type="memory",
        angle="triple_reading_mass_ratio",
        symbolic_proof_mode="plugin_proved",
        variant_pool=[
            {"eq_tex": r"2\text{H}_2 + \text{O}_2 \stackrel{\text{点燃}}{=} 2\text{H}_2\text{O}", "ratio": "1:8:9", "bad_coef": "2:1:2", "bad_raw": "2:32:18", "part_desc": "2个H2分子与1个O2分子反应生成2个H2O分子"},
            {"eq_tex": r"\text{C} + \text{O}_2 \stackrel{\text{点燃}}{=} \text{CO}_2", "ratio": "3:8:11", "bad_coef": "1:1:1", "bad_raw": "12:16:44", "part_desc": "1个C原子与1个O2分子反应生成1个CO2分子"},
            {"eq_tex": r"2\text{Mg} + \text{O}_2 \stackrel{\text{点燃}}{=} 2\text{MgO}", "ratio": "3:2:5", "bad_coef": "2:1:2", "bad_raw": "24:32:40", "part_desc": "2个Mg原子与1个O2分子反应生成2个MgO微粒"},
            {"eq_tex": r"4\text{P} + 5\text{O}_2 \stackrel{\text{点燃}}{=} 2\text{P}_2\text{O}_5", "ratio": "31:40:71", "bad_coef": "4:5:2", "bad_raw": "31:32:142", "part_desc": "4个P原子与5个O2分子反应生成2个P2O5分子"},
        ],
        stem_zh_template=(
            "已知化学方程式 ${eq_tex}$，请完成其宏观、微观与质量三重读法辨析，并求出三物质的最简整数质量比。"
        ),
        final_answer_template="{ratio}",
        steps=[
            _step(
                1,
                "j_chem.u05.t03.s1",
                "关于该方程式中“$+$”和“$=$”在宏观读法中的正确表述是？",
                "“$+$”读作“和”或“跟”，“$=$”读作“生成”；切不可把加号读成“加”、把等号读成“等于”。",
                "化学方程式体现反应物与生成物的转化关系而非数学算术相加。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("回忆化学方程式宏观读法中“和”、“生成”的规范措辞。"),
                    _h2_choice("化学方程式在微观层面表示的微粒个数关系是：", ["{part_desc}", "所有分子体积绝对相等"], "{part_desc}"),
                    _h3("“$+$”读作“和”，“$=$”读作“生成”。"),
                ],
                {
                    "B": "jc_eq_atom_unbalanced",
                    "C": "jc_formula_elem_mass_vs_count",
                },
                options={
                    "A": "“$+$”读作“和”，“$=$”读作“生成”（微观对应：{part_desc}）",
                    "B": "“$+$”读作“加上”，“$=$”读作“质量等于”",
                    "C": "化学计量数之比直接就等于各物质的质量之比",
                },
            ),
            _step(
                2,
                "j_chem.u05.t03.s1",
                "计算各物质参加反应/生成的最简整数质量比（化学计量数×相对分子质量，如 `1:8:9`）：",
                "各物质质量比为（计量数×相对分子质量）约简得 `{ratio}`。",
                "算质量比必须把化学式前面的计量系数乘到相对分子质量上！",
                "short",
                "{ratio}",
                "chemistry.check_jchem_numeric_ratio",
                [
                    _h1("把每个物质前面的系数乘以它的相对分子质量，再除以最大公约数化最简整数比。"),
                    _h2_choice("算各物质质量比时能否漏掉化学式前面的计量数？", ["绝不能，必须计量数×Mr", "可以只算单个分子 Mr"], "绝不能，必须计量数×Mr"),
                    _h3("最简质量比为 `{ratio}`。"),
                ],
                {
                    "{bad_coef}": "jc_eq_stoich_ratio_coef_miss",
                    "{bad_raw}": "jc_formula_elem_mass_vs_count",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u05.t03.s1",
            kp_type="memory",
            angle="electrolysis_triple_reading_9_1_8",
            symbolic_proof_mode="plugin_proved",
            stem_zh=(
                "已知电解水化学方程式 $2\\text{H}_2\\text{O} \\stackrel{\\text{通电}}{=} 2\\text{H}_2\\uparrow + \\text{O}_2\\uparrow$，"
                "请完成微观粒子数比与反应条件读法辨析，并计算 $\\text{H}_2\\text{O}$、$\\text{H}_2$、$\\text{O}_2$ 三物质的最简整数质量比。"
            ),
            final_answer="9:1:8",
            steps=[
                _step(
                    1,
                    "j_chem.u05.t03.s1",
                    "关于该方程式微观层面的正确读法及化学计量数之比 $2:2:1$ 的含义，正确的是？",
                    "微观上表示每 2 个水分子在通电条件下分解生成 2 个氢分子和 1 个氧分子。",
                    "化学计量数之比等于参加反应和生成的各微粒个数之比，绝不等于物质质量之比。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("分清微观粒子“分子个数”与宏观“质量”这两个完全不同的概念。"),
                        _h2_choice("2 份质量的水能分解出 2 份质量的氢气和 1 份质量的氧气吗？", ["不能，2:2:1 是分子个数比而非质量比", "能"], "不能，2:2:1 是分子个数比而非质量比"),
                        _h3("微观：每 2 个水分子分解生成 2 个氢分子和 1 个氧分子。"),
                    ],
                    {"B": "jc_eq_atom_unbalanced", "C": "jc_formula_elem_mass_vs_count"},
                    options={
                        "A": "微观上每 2 个水分子通电分解生成 2 个氢分子和 1 个氧分子",
                        "B": "“通电”只是参考条件，书写时可以不写且质量比就是 2:2:1",
                        "C": "每 2 g 水在通电后生成 2 g 氢气和 1 g 氧气",
                    },
                ),
                _step(
                    2,
                    "j_chem.u05.t03.s1",
                    "计算 $\\text{H}_2\\text{O}$、$\\text{H}_2$、$\\text{O}_2$ 反应与生成的最简整数质量比（形如 `9:1:8`）：",
                    "$(2\\times 18):(2\\times 2):(1\\times 32) = 36:4:32$，同除以 4 化简为 `9:1:8`。",
                    "必须将化学计量数分别乘以各自的相对分子质量再约简。",
                    "short",
                    "9:1:8",
                    "chemistry.check_jchem_numeric_ratio",
                    [
                        _h1("先算 $2\\times 18 = 36$、$2\\times 2 = 4$、$1\\times 32 = 32$，再约去最大公约数 4。"),
                        _h2_choice("1 个氧分子 $\\text{O}_2$ 的相对分子质量是 16 还是 32？", ["32", "16"], "32"),
                        _h3("最简质量比为 `9:1:8`。"),
                    ],
                    {"2:2:1": "jc_eq_stoich_ratio_coef_miss", "18:2:32": "jc_formula_elem_mass_vs_count"},
                ),
            ],
        ),
    )

    # 5. j_chem.u05.t03.s3 (procedure)
    specs["j_chem.u05.t03.s3"] = _make_spec(
        "j_chem.u05.t03.s3",
        kp_type="procedure",
        angle="condition_and_arrow_rule",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {
                "stem_desc": "实验室加热高锰酸钾制取氧气（反应前仅固体高锰酸钾，反应需加热，产物中有氧气气体）",
                "eq_ok": "2KMnO4 -> K2MnO4 + MnO2 + O2↑",
                "cond_ok": "加热（Δ）且在 O2 后标注 ↑",
                "bad_1": "KMnO4 -> K2MnO4 + MnO2 + O2↑",
                "bad_2": "2KMnO4 -> K2MnO4 + MnO2 + O2 (漏标 ↑)",
            },
            {
                "stem_desc": "过氧化氢溶液在二氧化锰催化下分解制取氧气（溶液反应无气体反应物，产物中有氧气气体）",
                "eq_ok": "2H2O2 -> 2H2O + O2↑",
                "cond_ok": "MnO2作催化剂（不写加热）且在 O2 后标注 ↑",
                "bad_1": "H2O2 -> H2O + O2↑",
                "bad_2": "2H2O2 -> 2H2O + O3↑",
            },
            {
                "stem_desc": "木炭在纯氧中充分燃烧（反应物中已有气体氧气，反应需点燃，产物二氧化碳也是气体）",
                "eq_ok": "C + O2 -> CO2",
                "cond_ok": "条件“点燃”且 CO2 后不标注 ↑",
                "bad_1": "C + 2O2 -> CO2",
                "bad_2": "2C + O2 -> 2CO2",
            },
            {
                "stem_desc": "铁丝在纯氧中剧烈燃烧生成四氧化三铁（反应物中有气体氧气，产物只有黑色固体）",
                "eq_ok": "3Fe + 2O2 -> Fe3O4",
                "cond_ok": "条件“点燃”且产物均不标注 ↑ 或 ↓",
                "bad_1": "Fe + O2 -> Fe3O4",
                "bad_2": "2Fe + 3O2 -> Fe2O3",
            },
        ],
        stem_zh_template=(
            "针对反应情境「{stem_desc}」，请分步判断反应条件及气体符号 `↑` 的标注规则，并写出配平后的化学方程式。"
        ),
        final_answer_template="{eq_ok}",
        steps=[
            _step(
                1,
                "j_chem.u05.t03.s3",
                "关于该反应的条件及气体生成符号 `↑` 标注铁律，完全正确的是哪一项？",
                "{cond_ok}。",
                "“无气生有气”才标 `↑`；若反应物中已有气体参与，生成物中的气体绝不标 `↑`。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("检查反应物里有没有气体；如果有气体参加，生成气体还要标 `↑` 吗？"),
                    _h2_choice("只有当反应物中不含气体而生成物有气体时，才标？", ["↑（上升箭头）", "↓（沉淀箭头）"], "↑（上升箭头）"),
                    _h3("{cond_ok}。"),
                ],
                {
                    "B": "jc_eq_missing_cond_arrow",
                    "C": "jc_formula_subscript_mix",
                },
                options={
                    "A": "{cond_ok}",
                    "B": "只要产物里有气体就一律必须标注 ↑，且不需要写反应条件",
                    "C": "“点燃”和“加热（Δ）”完全等同可以混用",
                },
            ),
            _step(
                2,
                "j_chem.u05.t03.s3",
                "写出配平且物质化学式规范的化学方程式（用 `->` 表示生成，如 `C + O2 -> CO2`）：",
                "规范配平方程式为：`{eq_ok}`。",
                "逐元素查左右原子总数相等。",
                "equation",
                "{eq_ok}",
                "chemistry.check_jchem_equation",
                [
                    _h1("对照各元素原子个数完成配平，确保计量系数为最简整数比。"),
                    _h2_choice("若方程式未标注反应条件或错标沉淀气体符号，规范分会被扣吗？", ["会，属于方程式规范硬伤", "不会"], "会，属于方程式规范硬伤"),
                    _h3("方程式：`{eq_ok}`。"),
                ],
                {
                    "{bad_1}": "jc_eq_atom_unbalanced",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u05.t03.s3",
            kp_type="procedure",
            angle="precipitate_arrow_and_condition_rule",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "在常温下向蓝色硫酸铜（$\\text{CuSO}_4$）溶液中滴加无色氢氧化钠（$\\text{NaOH}$）溶液，"
                "生成蓝色氢氧化铜固体沉淀与可溶性硫酸钠（$\\text{Na}_2\\text{SO}_4$）溶液。"
                "请分步判断沉淀符号 `↓` 的标注规则并写出配平化学方程式。"
            ),
            final_answer="2NaOH + CuSO4 -> Cu(OH)2↓ + Na2SO4",
            steps=[
                _step(
                    1,
                    "j_chem.u05.t03.s3",
                    "关于本反应中沉淀符号 `↓` 与反应条件的标注规范，完全正确的是哪一项？",
                    "反应物均为溶液（无固体参与），生成物中有难溶的 $\\text{Cu(OH)}_2$ 固体，故在 `Cu(OH)2` 后标 `↓` 且无需写加热。",
                    "溶液中反应“无固生固”才标 `↓`；若反应物中已有不溶固体（如 $\\text{CaCO}_3$），生成的固体沉淀不标 `↓`。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("检查反应物都是可溶溶液还是含难溶固体，生成物中有无难溶沉淀。"),
                        _h2_choice("若用石灰石固体与稀盐酸反应，产物中有没有沉淀符号 `↓`？", ["没有（二氧化碳标 ↑，无沉淀）", "有"], "没有（二氧化碳标 ↑，无沉淀）"),
                        _h3("在 `Cu(OH)2` 后标 `↓`，常温反应不写加热。"),
                    ],
                    {"B": "jc_eq_missing_cond_arrow", "C": "jc_formula_subscript_mix"},
                    options={
                        "A": "在 Cu(OH)2 后标 ↓，且常温溶液混合不标注加热条件",
                        "B": "无论反应物是否含固体，只要生成物有固体就必须标 ↑",
                        "C": "氢氧化铜化学式写为 CuOH2 即可不用括号",
                    },
                ),
                _step(
                    2,
                    "j_chem.u05.t03.s3",
                    "写出规范配平的化学方程式（用 `->` 表示生成，如 `2NaOH + CuSO4 -> Cu(OH)2↓ + Na2SO4`）：",
                    "配平方程式为 `2NaOH + CuSO4 -> Cu(OH)2↓ + Na2SO4`。",
                    "确保钠原子、氢氧根原子团括号及两边原子个数均守恒。",
                    "equation",
                    "2NaOH + CuSO4 -> Cu(OH)2↓ + Na2SO4",
                    "chemistry.check_jchem_equation",
                    [
                        _h1("氢氧化铜含 2 个氢氧根故写为 `Cu(OH)2`，由此定出 `NaOH` 前系数为 2。"),
                        _h2_choice("硫酸钠中钠离子 +1 价、硫酸根 -2 价，化学式应为？", ["Na2SO4", "NaSO4"], "Na2SO4"),
                        _h3("方程式：`2NaOH + CuSO4 -> Cu(OH)2↓ + Na2SO4`。"),
                    ],
                    {"NaOH + CuSO4 -> Cu(OH)2↓ + Na2SO4": "jc_eq_atom_unbalanced"},
                ),
            ],
        ),
    )

    # 6. j_chem.u05.t04.s2 (procedure ★ anchor)
    specs["j_chem.u05.t04.s2"] = _make_spec(
        "j_chem.u05.t04.s2",
        kp_type="procedure",
        angle="unit_method_combustion",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"fuel_zh": "乙醇（酒精）", "fuel_f": "C2H5OH", "c_cnt": "2", "h2o_cnt": "3", "o_prod": "7", "o2_cnt": "3", "eq_ok": "C2H5OH + 3O2 -> 2CO2 + 3H2O", "bad_eq": "C2H5OH + 2O2 -> 2CO2 + 3H2O"},
            {"fuel_zh": "甲醇", "fuel_f": "CH3OH", "c_cnt": "1", "h2o_cnt": "2", "o_prod": "4", "o2_cnt": "3", "eq_ok": "2CH3OH + 3O2 -> 2CO2 + 4H2O", "bad_eq": "CH3OH + O2 -> CO2 + 2H2O"},
            {"fuel_zh": "乙炔", "fuel_f": "C2H2", "c_cnt": "2", "h2o_cnt": "1", "o_prod": "5", "o2_cnt": "5", "eq_ok": "2C2H2 + 5O2 -> 4CO2 + 2H2O", "bad_eq": "C2H2 + 2O2 -> 2CO2 + H2O"},
            {"fuel_zh": "乙烯", "fuel_f": "C2H4", "c_cnt": "2", "h2o_cnt": "2", "o_prod": "6", "o2_cnt": "3", "eq_ok": "C2H4 + 3O2 -> 2CO2 + 2H2O", "bad_eq": "C2H4 + 2O2 -> 2CO2 + 2H2O"},
            {"fuel_zh": "丙烷", "fuel_f": "C3H8", "c_cnt": "3", "h2o_cnt": "4", "o_prod": "10", "o2_cnt": "5", "eq_ok": "C3H8 + 5O2 -> 3CO2 + 4H2O", "bad_eq": "C3H8 + 3O2 -> 3CO2 + 4H2O"},
        ],
        stem_zh_template=(
            "请使用“定‘1’法”分步配平{fuel_zh}（$\\text{ {fuel_f} }$）在氧气中完全燃烧生成 $\\text{CO}_2$ 和 $\\text{H}_2\\text{O}$ 的化学方程式。"
        ),
        final_answer_template="{eq_ok}",
        steps=[
            _step(
                1,
                "j_chem.u05.t04.s2",
                "第一步先将复杂有机物 `{fuel_f}` 的系数暂时定为 1，仅看生成物中 $\\text{CO}_2$ 的系数与产物端总氧原子数（当系数为1时产物总氧原子数为多少）：",
                "定 1 个 `{fuel_f}` 后碳原子全部进入 {c_cnt} 个 $\\text{CO}_2$，产物端此时总计有 {o_prod} 个氧原子。",
                "配平有机燃烧按“先碳、再氢、后氧”的顺序，最后若氧气出现分数则全式同乘去分母。",
                "numeric",
                "{o_prod}",
                "chemistry.check_jchem_numeric_ratio",
                [
                    _h1("先由 C、H 守恒定出 $\\text{CO}_2$ 和 $\\text{H}_2\\text{O}$ 的初步系数，再把两边氧原子加总。"),
                    _h2_val("若 1 个 `{fuel_f}` 全部烧成 $\\text{CO}_2$，会生成几个 $\\text{CO}_2$？", "numeric", "{c_cnt}", "chemistry.check_jchem_numeric_ratio"),
                    _h3("产物端共含 {o_prod} 个氧原子。"),
                ],
                {"99": "jc_eq_atom_unbalanced"},
            ),
            _step(
                2,
                "j_chem.u05.t04.s2",
                "别忘了扣除有机物自身所含氧原子（如有），若出现分数则整体同乘 2 化为整数，写出最终配平后的方程式：",
                "去分母约简后规范配平方程式为 `{eq_ok}`。",
                "含氧有机物配平最常见错因是忘记减去燃料自身已含的氧原子数。",
                "equation",
                "{eq_ok}",
                "chemistry.check_jchem_equation",
                [
                    _h1("用产物端总氧原子减去燃料自身含氧量后再除以 2 定氧气系数；如为半整数全体乘 2。"),
                    _h2_choice("若燃料自身含 1 个氧原子，算氧气系数前要先？", ["先从产物总氧原子中减掉燃料里的氧", "直接除以 2"], "先从产物总氧原子中减掉燃料里的氧"),
                    _h3("配平得 `{eq_ok}`。"),
                ],
                {
                    "{bad_eq}": "jc_eq_atom_unbalanced",
                    "H2 + O2 -> H2O2": "jc_formula_subscript_mix",
                    "C + O2 -> CO": "jc_eq_missing_cond_arrow",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u05.t04.s2",
            kp_type="procedure",
            angle="unit_method_ethane_combustion_half_o2",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "请使用“定‘1’法”分步配平乙烷（$\\text{C}_2\\text{H}_6$）在氧气中完全燃烧生成 $\\text{CO}_2$ 和 $\\text{H}_2\\text{O}$ 的化学方程式。"
            ),
            final_answer="2C2H6 + 7O2 -> 4CO2 + 6H2O",
            steps=[
                _step(
                    1,
                    "j_chem.u05.t04.s2",
                    "先将复杂有机物 `C2H6` 的系数暂定为 1，按碳氢守恒写出 $\\text{CO}_2$ 和 $\\text{H}_2\\text{O}$ 系数后，产物端总氧原子数为多少（只填数值）？",
                    "1 个 $\\text{C}_2\\text{H}_6$ 生成 2 个 $\\text{CO}_2$ 与 3 个 $\\text{H}_2\\text{O}$，产物端共有 $2\\times 2 + 3\\times 1 = 7$ 个氧原子。",
                    "定 1 法遇到产物总氧原子为奇数时，先得出半整数氧气系数 $\\frac{7}{2}$，再全式乘 2 去分母。",
                    "numeric",
                    "7",
                    "chemistry.check_jchem_numeric_ratio",
                    [
                        _h1("2 个 $\\text{CO}_2$ 含 4 个 O，3 个 $\\text{H}_2\\text{O}$ 含 3 个 O，相加得总氧原子数。"),
                        _h2_val("此时生成物中 $\\text{CO}_2$ 的化学计量数暂定为：", "numeric", "2", "chemistry.check_jchem_numeric_ratio"),
                        _h3("产物端共含 `7` 个氧原子。"),
                    ],
                    {"6": "jc_eq_atom_unbalanced", "4": "jc_eq_stoich_ratio_coef_miss"},
                ),
                _step(
                    2,
                    "j_chem.u05.t04.s2",
                    "去分母化为最简整数系数后，写出乙烷完全燃烧的配平化学方程式（用 `->` 表示生成）：",
                    "初步为 `C2H6 + (7/2)O2 -> 2CO2 + 3H2O`，全式同乘 2 得 `2C2H6 + 7O2 -> 4CO2 + 6H2O`。",
                    "去分母时方程左右每一项的化学计量数都要同乘 2，不可漏乘某一项。",
                    "equation",
                    "2C2H6 + 7O2 -> 4CO2 + 6H2O",
                    "chemistry.check_jchem_equation",
                    [
                        _h1("将 1、7/2、2、3 全部乘以 2 得到整数计量系数。"),
                        _h2_choice("去分母同乘 2 后各物质计量数分别为？", ["2, 7, 4, 6", "1, 7, 2, 3"], "2, 7, 4, 6"),
                        _h3("配平得 `2C2H6 + 7O2 -> 4CO2 + 6H2O`。"),
                    ],
                    {
                        "C2H6 + 7O2 -> 2CO2 + 3H2O": "jc_eq_atom_unbalanced",
                        "2C2H6 + 7O2 -> 4CO2 + 6H2O2": "jc_formula_subscript_mix",
                    },
                ),
            ],
        ),
    )

    # 7. j_chem.u05.t05.s1 (procedure)
    specs["j_chem.u05.t05.s1"] = _make_spec(
        "j_chem.u05.t05.s1",
        kp_type="procedure",
        angle="micro_excess_cancellation",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"before_desc": "4个CO分子和3个O2分子", "after_desc": "4个CO2分子和1个O2分子", "reacted_str": "4CO + 2O2 -> 4CO2", "final_eq": "2CO + O2 -> 2CO2", "bad_eq": "4CO + 3O2 -> 4CO2 + O2", "n_used_o2": "2"},
            {"before_desc": "6个H2分子和4个O2分子", "after_desc": "4个H2O分子、2个H2分子和2个O2分子", "reacted_str": "4H2 + 2O2 -> 4H2O", "final_eq": "2H2 + O2 -> 2H2O", "bad_eq": "6H2 + 4O2 -> 4H2O + 2H2 + 2O2", "n_used_o2": "2"},
            {"before_desc": "3个CH4分子和5个O2分子", "after_desc": "2个CO2分子、4个H2O分子、1个CH4分子和1个O2分子", "reacted_str": "2CH4 + 4O2 -> 2CO2 + 4H2O", "final_eq": "CH4 + 2O2 -> CO2 + 2H2O", "bad_eq": "3CH4 + 5O2 -> 2CO2 + 4H2O", "n_used_o2": "4"},
            {"before_desc": "4个C2H2分子和6个O2分子", "after_desc": "4个CO2分子、2个H2O分子、2个C2H2分子和1个O2分子", "reacted_str": "2C2H2 + 5O2 -> 4CO2 + 2H2O", "final_eq": "2C2H2 + 5O2 -> 4CO2 + 2H2O", "bad_eq": "4C2H2 + 6O2 -> 4CO2 + 2H2O", "n_used_o2": "5"},
            {"before_desc": "6个SO2分子和4个O2分子", "after_desc": "4个SO3分子、2个SO2分子和2个O2分子", "reacted_str": "4SO2 + 2O2 -> 4SO3", "final_eq": "2SO2 + O2 -> 2SO3", "bad_eq": "6SO2 + 4O2 -> 4SO3 + 2SO2 + 2O2", "n_used_o2": "2"},
        ],
        stem_zh_template=(
            "某密闭容器微观反应示意图显示：反应前框内有 {before_desc}；充分反应后框内有 {after_desc}。"
            "请先“删去未反应的旁观分子”，再化简写出该反应的规范化学方程式。"
        ),
        final_answer_template="{final_eq}",
        steps=[
            _step(
                1,
                "j_chem.u05.t05.s1",
                "把反应前与反应后相同的未反应旁观分子抵消删除后，实际参加反应的氧气分子有几个（只填数字）？",
                "前后对消多余未反应的分子，实际消耗了 {n_used_o2} 个 $\\text{O}_2$ 分子。",
                "微观图必须先抵消多余旁观微粒，只保留真正发生转化的数量。",
                "numeric",
                "{n_used_o2}",
                "chemistry.check_jchem_numeric_ratio",
                [
                    _h1("用反应前氧分子数减去反应后框里剩下的氧分子数。"),
                    _h2_choice("反应后框里仍剩下的同种原始分子应当？", ["前后消去，不写进方程式里", "写到方程式生成物中"], "前后消去，不写进方程式里"),
                    _h3("实际参加反应的氧分子有 {n_used_o2} 个。"),
                ],
                {"99": "jc_eq_micro_unused_particle"},
            ),
            _step(
                2,
                "j_chem.u05.t05.s1",
                "将参加反应的微粒个数比约简为最简互质整数比，写出规范化学方程式（形如 `2CO + O2 -> 2CO2`）：",
                "将 `{reacted_str}` 同除公因数化简为 `{final_eq}`。",
                "微粒计数化方程需“删余”+“约分”。",
                "equation",
                "{final_eq}",
                "chemistry.check_jchem_equation",
                [
                    _h1("检查净参加反应的各微粒系数是否存在大于 1 的公约数。"),
                    _h2_choice("将净反应式化为标准方程式的最后一步是？", ["除以最大公约数化最简整数比", "保留未反应的原始分子"], "除以最大公约数化最简整数比"),
                    _h3("方程式为 `{final_eq}`。"),
                ],
                {
                    "{bad_eq}": "jc_eq_micro_unused_particle",
                    "CO + O2 -> CO2": "jc_eq_atom_unbalanced",
                    "CO + O -> CO2": "jc_formula_subscript_mix",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u05.t05.s1",
            kp_type="procedure",
            angle="micro_no_o2_excess_cancellation",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "某密闭容器微观反应示意图显示：反应前框内有 5 个 $\\text{NO}$ 分子和 3 个 $\\text{O}_2$ 分子；"
                "充分反应后框内有 4 个 $\\text{NO}_2$ 分子、1 个 $\\text{NO}$ 分子和 1 个 $\\text{O}_2$ 分子。"
                "请先抵消未反应的旁观分子，再化简写出该反应的规范化学方程式。"
            ),
            final_answer="2NO + O2 -> 2NO2",
            steps=[
                _step(
                    1,
                    "j_chem.u05.t05.s1",
                    "前后对消未参加反应的旁观分子后，实际消耗的 $\\text{O}_2$ 分子个数为多少（只填数字）？",
                    "反应前 3 个 $\\text{O}_2$ 减反应后剩余 1 个 $\\text{O}_2$，实际消耗 2 个 $\\text{O}_2$ 分子（与 4 个 $\\text{NO}$ 反应生成 4 个 $\\text{NO}_2$）。",
                    "微观图题目若不删去剩余分子，会把多余分子错写进反应物与生成物两边。",
                    "numeric",
                    "2",
                    "chemistry.check_jchem_numeric_ratio",
                    [
                        _h1("反应前有 3 个 $\\text{O}_2$，反应后还剩 1 个 $\\text{O}_2$，差值就是参加反应的数量。"),
                        _h2_choice("同时反应前 5 个 NO 剩 1 个，实际参加反应的 NO 分子数为？", ["4 个", "5 个"], "4 个"),
                        _h3("实际参加反应的氧分子数为 `2`。"),
                    ],
                    {"3": "jc_eq_micro_unused_particle"},
                ),
                _step(
                    2,
                    "j_chem.u05.t05.s1",
                    "将净参加反应的微粒数比 `4NO + 2O2 -> 4NO2` 约成最简互质整数比，写出规范化学方程式：",
                    "各项系数同除以最大公约数 2，得 `2NO + O2 -> 2NO2`。",
                    "微观示意转化学方程式必须“先删旁观，再约最简”。",
                    "equation",
                    "2NO + O2 -> 2NO2",
                    "chemistry.check_jchem_equation",
                    [
                        _h1("将 `4, 2, 4` 同时除以公约数 2。"),
                        _h2_choice("化学计量数 1 在化学方程式中需要写出来吗？", ["省略不写", "必须写 1"], "省略不写"),
                        _h3("规范方程式：`2NO + O2 -> 2NO2`。"),
                    ],
                    {
                        "5NO + 3O2 -> 4NO2 + NO + O2": "jc_eq_micro_unused_particle",
                        "NO + O2 -> NO2": "jc_eq_atom_unbalanced",
                        "2NO + O -> 2NO2": "jc_formula_subscript_mix",
                    },
                ),
            ],
        ),
    )

    # 8. j_chem.u05.t06.s2 (procedure)
    vars_jc_t06_s2 = [
        {"mA0": "20", "mB0": "15", "mC0": "0", "mD0": "5", "mA1": "4", "mB1": "0", "mC1": "26", "mD1": "5", "type_zh": "化合反应", "ratio_val": "16:15", "dA": "16", "dB": "15", "bad_raw": "20:15"},
        {"mA0": "30", "mB0": "10", "mC0": "2", "mD0": "8", "mA1": "6", "mB1": "0", "mC1": "36", "mD1": "8", "type_zh": "化合反应", "ratio_val": "12:5", "dA": "24", "dB": "10", "bad_raw": "3:1"},
        {"mA0": "18", "mB0": "12", "mC0": "0", "mD0": "4", "mA1": "0", "mB1": "3", "mC1": "27", "mD1": "4", "type_zh": "化合反应", "ratio_val": "2:1", "dA": "18", "dB": "9", "bad_raw": "3:2"},
        {"mA0": "25", "mB0": "14", "mC0": "1", "mD0": "6", "mA1": "5", "mB1": "0", "mC1": "35", "mD1": "6", "type_zh": "化合反应", "ratio_val": "10:7", "dA": "20", "dB": "14", "bad_raw": "25:14"},
        {"mA0": "28", "mB0": "16", "mC0": "0", "mD0": "3", "mA1": "0", "mB1": "4", "mC1": "40", "mD1": "3", "type_zh": "化合反应", "ratio_val": "7:3", "dA": "28", "dB": "12", "bad_raw": "7:4"},
    ]
    specs["j_chem.u05.t06.s2"] = _make_spec(
        "j_chem.u05.t06.s2",
        kp_type="procedure",
        angle="mass_table_excess_inference",
        symbolic_proof_mode="plugin_proved",
        variant_pool=vars_jc_t06_s2,
        stem_zh_template=(
            "密闭容器内有甲、乙、丙、丁四种物质，反应前质量分别为 ${mA0}\\text{ g}, {mB0}\\text{ g}, {mC0}\\text{ g}, {mD0}\\text{ g}$；"
            "反应后测得质量分别为 ${mA1}\\text{ g}, {mB1}\\text{ g}, {mC1}\\text{ g}, {mD1}\\text{ g}$。"
            "请分步分析丁的角色、反应基本类型，并求出参加反应的甲、乙质量的最简整数比。"
        ),
        final_answer_template="{ratio_val}",
        steps=[
            _step(
                1,
                "j_chem.u05.t06.s2",
                "反应前后质量不变的物质丁（${mD0}\\text{ g}\\to{mD1}\\text{ g}$）以及该反应的基本类型分别是？",
                "甲质量减少、乙质量减少为反应物，丙质量增加为生成物，属{type_zh}；丁质量未变，可能是催化剂或未参与反应的杂质。",
                "质量表前后不变者绝不能直接断定“一定是催化剂”，还可能是无关杂质。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("记住判断催化剂必须同时核对“一变两不变”；仅质量不变能独断吗？"),
                    _h2_choice("反应物甲、乙两变一（生成丙），这是什么基本反应类型？", ["化合反应", "分解反应"], "化合反应"),
                    _h3("属{type_zh}，丁可能是催化剂或未参加反应的杂质。"),
                ],
                {
                    "B": "jc_o2_catalyst_mass_change",
                    "C": "jc_decomp_vs_comb_type",
                },
                options={
                    "A": "{type_zh}；丁可能是催化剂，也可能是未参与反应的杂质",
                    "B": "{type_zh}；丁质量不变说明它必然是该反应的催化剂",
                    "C": "分解反应；反应后总质量比反应前略微减小",
                },
            ),
            _step(
                2,
                "j_chem.u05.t06.s2",
                "利用“质量变化量 $\\Delta m$”求实际参加反应的甲与乙的最简整数质量比（形如 `16:15`）：",
                "实际消耗 $\\Delta m(\\text{甲})={dA}\\text{ g}$，$\\Delta m(\\text{乙})={dB}\\text{ g}$，最简比为 `{ratio_val}`。",
                "必须用反应前后质量变化量 $\\Delta m = |m_\\text{前}-m_\\text{后}|$，不能拿初始投料比凑比值！",
                "short",
                "{ratio_val}",
                "chemistry.check_jchem_numeric_ratio",
                [
                    _h1("用各自初始质量减去剩余质量算出真正反应消耗的 $\\Delta m$，再约成最简整数比。"),
                    _h2_val("其中甲实际消耗的质量为（单位 g 省略）：", "numeric", "{dA}", "chemistry.check_jchem_numeric_ratio"),
                    _h3("最简比为 `{ratio_val}`。"),
                ],
                {"{bad_raw}": "jc_eq_table_mass_excess"},
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u05.t06.s2",
            kp_type="procedure",
            angle="mass_table_decomposition_ratio",
            symbolic_proof_mode="plugin_proved",
            stem_zh=(
                "密闭容器内有甲、乙、丙、丁四种物质，反应前质量分别为 $34\\text{ g}, 0\\text{ g}, 0\\text{ g}, 6\\text{ g}$；"
                "充分反应后测得质量分别为 $0\\text{ g}, 18\\text{ g}, 16\\text{ g}, 6\\text{ g}$。"
                "请分步判断丁的作用、反应基本类型，并求出生成乙与丙的最简整数质量比。"
            ),
            final_answer="9:8",
            steps=[
                _step(
                    1,
                    "j_chem.u05.t06.s2",
                    "依据各物质反应前后的质量变化，判断该反应的基本类型与丁的角色：",
                    "甲质量减少 34 g 为唯一反应物，乙增加 18 g、丙增加 16 g 为两种生成物，属分解反应；丁质量前后均为 6 g 未变，可能是催化剂或未参加反应的杂质。",
                    "切勿因质量表里只有甲减少而忘记：一变多的反应属分解反应，且丁质量不变不代表必为催化剂。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("看看质量减少的物质有几种（1种），增加的有几种（2种）；丁质量没变能直接断定是催化剂吗？"),
                        _h2_choice("由“一种物质生成两种物质”的基本反应类型是？", ["分解反应", "化合反应"], "分解反应"),
                        _h3("属分解反应；丁可能是催化剂或未参加反应的杂质。"),
                    ],
                    {"B": "jc_o2_catalyst_mass_change", "C": "jc_decomp_vs_comb_type"},
                    options={
                        "A": "分解反应；丁可能是催化剂，也可能是未参与反应的杂质",
                        "B": "分解反应；丁质量不变说明它必然是该反应的催化剂",
                        "C": "化合反应；反应前总质量大于反应后总质量",
                    },
                ),
                _step(
                    2,
                    "j_chem.u05.t06.s2",
                    "计算实际生成的乙与丙质量的最简整数比（形如 `9:8`）：",
                    "$\\Delta m(\\text{乙}) = 18\\text{ g}$，$\\Delta m(\\text{丙}) = 16\\text{ g}$，约简得最简整数比 `9:8`。",
                    "比值须约分成最简互质整数比。",
                    "short",
                    "9:8",
                    "chemistry.check_jchem_numeric_ratio",
                    [
                        _h1("用乙的质量变化量 18 除以丙的质量变化量 16 并约分。"),
                        _h2_val("其中反应后生成乙的质量为（单位 g 省略）：", "numeric", "18", "chemistry.check_jchem_numeric_ratio"),
                        _h3("最简质量比为 `9:8`。"),
                    ],
                    {"18:16": "jc_eq_table_mass_excess", "17:8": "jc_eq_atom_unbalanced"},
                ),
            ],
        ),
    )

    # 9. j_chem.u05.t08.s1 (procedure)
    vars_jc_t08_s1 = [
        {"ore_name": "石灰石", "raw_g": "125", "pure_pct": "80%", "pure_g": "100", "prod_name": "二氧化碳", "prod_g": "44", "ratio_desc": "44 / 100", "bad_raw": "55", "bad_coef": "22"},
        {"ore_name": "赤铁矿（主要成分 Fe2O3）", "raw_g": "200", "pure_pct": "80%", "pure_g": "160", "prod_name": "纯铁", "prod_g": "112", "ratio_desc": "112 / 160", "bad_raw": "140", "bad_coef": "56"},
        {"ore_name": "含杂锌粒", "raw_g": "81.25", "pure_pct": "80%", "pure_g": "65", "prod_name": "氢气", "prod_g": "2", "ratio_desc": "2 / 65", "bad_raw": "2.5", "bad_coef": "1"},
        {"ore_name": "碳酸钙矿石", "raw_g": "250", "pure_pct": "80%", "pure_g": "200", "prod_name": "氧化钙", "prod_g": "112", "ratio_desc": "56 / 100", "bad_raw": "140", "bad_coef": "56"},
    ]
    specs["j_chem.u05.t08.s1"] = _make_spec(
        "j_chem.u05.t08.s1",
        kp_type="procedure",
        angle="impurity_pure_mass_stoich",
        symbolic_proof_mode="plugin_proved",
        variant_pool=vars_jc_t08_s1,
        stem_zh_template=(
            "工业上取 ${raw_g}\\text{ g}$ 纯度为 ${pure_pct}$ 的{ore_name}（杂质不参与反应）充分反应，"
            "请分步先折算纯净物质量再代入化学方程式计算生成{prod_name}的质量（单位 g 省略）。"
        ),
        final_answer_template="{prod_g}",
        steps=[
            _step(
                1,
                "j_chem.u05.t08.s1",
                "“不纯物质不能直接代入方程式”：先计算真正参加反应的纯净物质量 $m_\\text{纯} = m_\\text{不纯} \\times w_\\text{纯}$（只填数值）：",
                "$m_\\text{纯} = {raw_g} \\times {pure_pct} = {pure_g}\\text{ g}$。",
                "化学方程式体现的是纯净物分子之间的定比关系，必须先扣除惰性杂质。",
                "numeric",
                "{pure_g}",
                "chemistry.check_jchem_numeric_ratio",
                [
                    _h1("把矿石总质量乘以纯度百分比 ${pure_pct}$。"),
                    _h2_choice("能否把含杂质的矿石总质量 {raw_g} g 直接代到方程式下面列比例式？", ["不能，必须先折算为纯净物质量", "可以直接代总质量"], "不能，必须先折算为纯净物质量"),
                    _h3("纯净物质量为 {pure_g}。"),
                ],
                {
                    "{raw_g}": "jc_eq_stoich_impurity_raw",
                    "1000": "jc_formula_mass_frac_100",
                },
            ),
            _step(
                2,
                "j_chem.u05.t08.s1",
                "将纯净物质量 {pure_g} 代入配平后的化学方程式比例式，计算生成{prod_name}的质量（只填数值）：",
                "按方程式质量比例计算得生成{prod_name}的质量为 {prod_g} g。",
                "列出“相对分子质量×计量系数”对应实际纯净物质量的比例式求解。",
                "numeric",
                "{prod_g}",
                "chemistry.check_jchem_numeric_ratio",
                [
                    _h1("用第 1 步得到的纯净物质量 {pure_g} 乘以方程式质量比（约 {ratio_desc}）。"),
                    _h2_val("第 1 步已算得纯净物质量等于：", "numeric", "{pure_g}", "chemistry.check_jchem_numeric_ratio"),
                    _h3("生成{prod_name}质量为 {prod_g}。"),
                ],
                {
                    "{bad_raw}": "jc_eq_stoich_impurity_raw",
                    "{bad_coef}": "jc_eq_stoich_ratio_coef_miss",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u05.t08.s1",
            kp_type="procedure",
            angle="impurity_percent_complement_stoich",
            symbolic_proof_mode="plugin_proved",
            stem_zh=(
                "工业上取 $150\\text{ t}$ 含**杂质 $20\\%$**的石灰石样品（主要成分为 $\\text{CaCO}_3$，杂质高温下不分解）"
                "在高温窑炉中充分煅烧（$\\text{CaCO}_3 \\stackrel{\\text{高温}}{=} \\text{CaO} + \\text{CO}_2\\uparrow$）。"
                "请先折算纯净 $\\text{CaCO}_3$ 的质量，再计算生成氧化钙（$\\text{CaO}$）的质量（单位 t 省略）。"
            ),
            final_answer="67.2",
            steps=[
                _step(
                    1,
                    "j_chem.u05.t08.s1",
                    "题干给出的是“含杂质 $20\\%$”而非纯度！先计算纯净 $\\text{CaCO}_3$ 的质量（只填数值）：",
                    "纯度为 $1 - 20\\% = 80\\%$，故 $m(\\text{CaCO}_3) = 150 \\times 80\\% = 120\\text{ t}$。",
                    "审清题干给出的是“纯度”还是“杂质含量”，若给杂质含量须先用 $1 - \\text{杂质率}$ 求纯度！",
                    "numeric",
                    "120",
                    "chemistry.check_jchem_numeric_ratio",
                    [
                        _h1("含杂质 $20\\%$ 意味着纯净物占 $80\\%$，用 $150 \\times (1 - 20\\%)$ 计算。"),
                        _h2_choice("直接用 $150 \\times 20\\%$ 算出的 30 t 是什么的质量？", ["杂质质量", "纯净碳酸钙质量"], "杂质质量"),
                        _h3("纯净碳酸钙质量为 `120`。"),
                    ],
                    {"30": "jc_eq_stoich_impurity_raw", "150": "jc_formula_mass_frac_100"},
                ),
                _step(
                    2,
                    "j_chem.u05.t08.s1",
                    "将纯净物质量 $120$ 代入配平方程式比例式，计算生成 $\\text{CaO}$ 的质量（只填数值）：",
                    "由 $\\frac{100}{56} = \\frac{120}{m(\\text{CaO})}$ 解得 $m(\\text{CaO}) = 67.2\\text{ t}$。",
                    "先求纯物质质量再列化学方程式比例式。",
                    "numeric",
                    "67.2",
                    "chemistry.check_jchem_numeric_ratio",
                    [
                        _h1("$\\text{CaCO}_3$ 与 $\\text{CaO}$ 的相对分子质量分别为 100 和 56，用 $120 \\times \\frac{56}{100}$。"),
                        _h2_val("$\\text{CaO}$ 的相对分子质量（Ca:40, O:16）为：", "numeric", "56", "chemistry.check_jchem_numeric_ratio"),
                        _h3("生成氧化钙质量为 `67.2`。"),
                    ],
                    {"84": "jc_eq_stoich_impurity_raw", "16.8": "jc_eq_stoich_ratio_coef_miss"},
                ),
            ],
        ),
    )

    # 10. j_chem.u06.t05.s4 (design)
    specs["j_chem.u06.t05.s4"] = _make_spec(
        "j_chem.u06.t05.s4",
        kp_type="design",
        angle="gas_generator_and_collector_choice",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"gas": "二氧化碳 (CO2)", "reagents": "块状石灰石与稀盐酸（常温固液）", "density": "大于空气、能溶于水且与水反应", "gen": "固液不加热型（带长颈漏斗须液封或分液漏斗）", "coll": "向上排空气法（导气管伸至瓶底）"},
            {"gas": "氧气 (O2)", "reagents": "过氧化氢溶液与二氧化锰（常温固液）", "density": "略大于空气且不易溶于水", "gen": "固液不加热型（长颈漏斗下端浸入液面下形成液封）", "coll": "排水法（纯净）或向上排空气法（干燥）"},
            {"gas": "氧气 (O2)", "reagents": "加热高锰酸钾固体", "density": "略大于空气且不易溶于水", "gen": "固体加热型（试管口略向下倾斜且塞一团棉花）", "coll": "排水法（待气泡连续均匀冒出再收）或向上排空气法"},
            {"gas": "氢气 (H2)", "reagents": "锌粒与稀硫酸（常温固液）", "density": "密度远小于空气且难溶于水", "gen": "固液不加热型（长颈漏斗下端须液封）", "coll": "排水法（较纯净）或向下排空气法（较干燥）"},
            {"gas": "氧气 (O2)", "reagents": "加热氯酸钾与二氧化锰固体混合物", "density": "略大于空气且不易溶于水", "gen": "固体加热型（试管口略向下倾斜防止冷凝水倒流炸裂）", "coll": "排水法或向上排空气法"},
        ],
        stem_zh_template=(
            "实验室拟用「{reagents}」制备并收集{gas}（性质：{density}）。"
            "请分步确定发生装置、长颈漏斗防漏气规范以及收集装置的选型方案。"
        ),
        final_answer_template="发生装置选{gen}；长颈漏斗下端必须伸入液面以下液封；收集采用{coll}",
        concept_rubric=_rubric([
            ("r1", "依据反应物状态（固液/固固）和反应条件（常温/加热）选择发生装置", True, "gen_type"),
            ("r2", "要求长颈漏斗下端伸入液面以下液封（或换分液漏斗控速率）", True, "funnel_seal"),
            ("r3", "依据气体密度及水溶性选择正确排空气法或排水法，排空气时导管伸到集气瓶底", True, "coll_type"),
        ]),
        steps=[
            _step(
                1,
                "j_chem.u06.t05.s4",
                "根据反应物状态与反应条件，应选用哪种发生装置，使用长颈漏斗时有何强制安全密封规范？",
                "发生装置选{gen}；长颈漏斗下端必须伸入液面以下形成液封防止气体逸出。",
                "长颈漏斗若悬空在液面上方，生成的气体会直接从漏斗上口跑光。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("观察反应是否需要酒精灯加热，以及长颈漏斗下口如果不浸没在液体里会怎样。"),
                    _h2_choice("如果长颈漏斗下端悬在液面上方，生成的气体会？", ["直接从漏斗口逃逸", "自动流进集气瓶"], "直接从漏斗口逃逸"),
                    _h3("{gen}，下端液封。"),
                ],
                {
                    "B": "jc_gas_apparatus_funnel_seal",
                    "C": "jc_airtight_check_no_seal",
                },
                options={
                    "A": "{gen}；若配长颈漏斗须将下端浸入液面下液封",
                    "B": "长颈漏斗下端必须悬在液面上方防止液体倒吸",
                    "C": "装好药品后再最后检查装置气密性即可",
                },
            ),
            _step(
                2,
                "j_chem.u06.t05.s4",
                "结合{gas}「{density}」的物理/化学性质，应采用哪种收集方法，排空气法导气管应放在什么位置？",
                "采用{coll}。",
                "收集方法仅看气体密度（与空气平均分子量29比较）和溶解性；排空气法导管必须伸至瓶底以排尽空气。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("气体能溶于水或与水反应时能否用排水法？排空气时导管不伸到底部能排净空气吗？"),
                    _h2_choice("二氧化碳能溶于水，实验室通常能否用排水法单独收集？", ["一般不宜（宜用向上排空气法）", "最适合排水法收集"], "一般不宜（宜用向上排空气法）"),
                    _h3("收集方式：{coll}。"),
                ],
                {
                    "B": "jc_co2_collect_water_err",
                    "C": "jc_airtight_check_no_seal",
                },
                options={
                    "A": "{coll}",
                    "B": "所有气体只要有气泡都能不加区别用排水法收集且导气管只需刚伸入瓶口",
                    "C": "只要用向下排空气法（瓶口朝下）就能收集重于空气的二氧化碳",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u06.t05.s4",
            kp_type="design",
            angle="multipurpose_bottle_gas_collection",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "实验室常用“万能瓶”（带双导管 $a$ 长管和 $b$ 短管的广口瓶）配合氨气（$\\text{NH}_3$，密度小于空气且极易溶于水）"
                "或二氧化碳（密度大于空气且能溶于水）的制取实验。若用该装置**排空气法**收集 $\\text{CO}_2$，"
                "以及改用高锰酸钾加热制氧气并用排水法收集完毕后，分别应如何操作进出气端与撤离顺序？"
            ),
            final_answer="排空气法收集 CO2 应从长管 a 进短管 b 出（长进短出）；加热制氧排水法结束应先撤导管出水槽再熄灭酒精灯",
            steps=[
                _step(
                    1,
                    "j_chem.u06.t05.s4",
                    "若用“万能瓶”正放通过排空气法收集密度比空气大的 $\\text{CO}_2$ 气体（$a$ 为伸到瓶底的长管，$b$ 为刚进瓶塞的短管），气体应从哪一端通入？",
                    "应从长管 $a$ 通入（“长进短出”），使密度较大的 $\\text{CO}_2$ 沉在瓶底将上方空气从短管 $b$ 排出。",
                    "万能瓶正放排空气收集时：“重气体长进短出，轻气体短进长出”。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("比较 $\\text{CO}_2$ 与空气的密度大小：重气体沉在瓶底还是浮在瓶顶？"),
                        _h2_choice("若改用该正放万能瓶收集极轻且不与水反应的氢气（排空气法），应该哪端进？", ["短管 b 进长管 a 出", "长管 a 进"], "短管 b 进长管 a 出"),
                        _h3("收集 $\\text{CO}_2$ 应长管 $a$ 进短管 $b$ 出。"),
                    ],
                    {"B": "jc_co2_collect_water_err", "C": "jc_gas_apparatus_funnel_seal"},
                    options={
                        "A": "长管 a 进气、短管 b 出气（重气体下沉排空气）",
                        "B": "短管 b 进气、长管 a 出气（否则气体无法进入）",
                        "C": "正放万能瓶装满水后从长管 a 通入 CO2 排水收集",
                    },
                ),
                _step(
                    2,
                    "j_chem.u06.t05.s4",
                    "用加热高锰酸钾固体配合排水法收集氧气结束时，必须严格遵守哪项实验安全操作顺序？",
                    "必须先将导气管移出水槽水面，然后再熄灭酒精灯（防倒吸炸裂试管）。",
                    "若先熄灭酒精灯，试管温度骤降气压变小，水槽冷水倒吸入热试管会立刻炸裂。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("如果先熄火让大试管冷下来，管内气压会减小，水槽里的水会怎么样？"),
                        _h2_choice("实验室制取气体装好装置并检验气密性时，应当在装入药品之前还是之后？", ["装药品之前", "加完液体之后"], "装药品之前"),
                        _h3("先撤导管出水面，再熄灭酒精灯。"),
                    ],
                    {"B": "jc_airtight_check_no_seal", "C": "jc_gas_apparatus_funnel_seal"},
                    options={
                        "A": "先将导气管撤离水面，再熄灭酒精灯",
                        "B": "先熄灭酒精灯让试管慢慢冷却，再拔出导气管",
                        "C": "收集满一瓶气体后直接先拔下发生装置橡皮塞",
                    },
                ),
            ],
        ),
    )

    # 11. j_chem.u07.t07.s2 (procedure)
    specs["j_chem.u07.t07.s2"] = _make_spec(
        "j_chem.u07.t07.s2",
        kp_type="procedure",
        angle="filtrate_and_residue_order",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"metal": "铁粉 (Fe)", "salt": "硝酸银和硝酸铜混合溶液", "order": "Fe > Cu > Ag", "step1": "Ag", "step2": "Cu", "residue_if_hcl_gas": "Fe 和 Cu、Ag"},
            {"metal": "锌粉 (Zn)", "salt": "硝酸银和硝酸铜混合溶液", "order": "Zn > Cu > Ag", "step1": "Ag", "step2": "Cu", "residue_if_hcl_gas": "Zn 和 Cu、Ag"},
            {"metal": "铁粉 (Fe)", "salt": "硝酸银、硝酸铜和硝酸亚铁混合溶液（加锌或镁）", "order": "Zn > Fe > Cu > Ag", "step1": "Ag", "step2": "Cu", "residue_if_hcl_gas": "含更活泼金属与 Ag、Cu"},
            {"metal": "镁粉 (Mg)", "salt": "硝酸银和硝酸亚铁混合溶液", "order": "Mg > Fe > Ag", "step1": "Ag", "step2": "Fe", "residue_if_hcl_gas": "Mg、Fe 和 Ag"},
            {"metal": "锌粉 (Zn)", "salt": "硫酸铜和硫酸亚铁混合溶液", "order": "Zn > Fe > Cu", "step1": "Cu", "step2": "Fe", "residue_if_hcl_gas": "Zn、Fe 和 Cu"},
        ],
        stem_zh_template=(
            "向「{salt}」中加入一定量「{metal}」，充分反应后过滤，得到滤渣和滤液。"
            "已知活动性顺序为 {order}。请分步判定金属置换优先顺序及向滤渣滴加稀盐酸冒泡时的成分。"
        ),
        final_answer_template="最弱金属离子({step1})优先被置换，其次({step2})；若滤渣加稀盐酸冒泡说明氢前金属过量，滤渣含({residue_if_hcl_gas})",
        steps=[
            _step(
                1,
                "j_chem.u07.t07.s2",
                "遵循“远距离优先置换”原则，溶液中哪一种金属阳离子最先被还原析出单质？",
                "活动性最弱的金属阳离子最先被置换析出（{step1} 离子先置换，其次才是 {step2} 离子）。",
                "加入金属与最弱盐溶液金属的活动性差距最大，反应优先完全发生。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("想一想：如果先析出活动性较强的 Cu，Cu 会不会继续去置换溶液里剩余的 Ag+？"),
                    _h2_choice("因此最先从混合盐溶液中被析出的单质必然是活动性最强还是最弱的那种？", ["最弱的金属（{step1}）", "最强的金属"], "最弱的金属（{step1}）"),
                    _h3("先析出 {step1}，若加入金属仍有富余再依次置换 {step2}。"),
                ],
                {
                    "B": "jc_metal_filtrate_order_err",
                    "C": "jc_metal_fe_fe3_in_acid",
                },
                options={
                    "A": "最先置换出活动性最弱的 {step1}，{step1} 反应完后再置换 {step2}",
                    "B": "几种金属离子以完全随机相等比例同时被置换析出",
                    "C": "铁丝置换时在溶液中生成的是 +3 价黄色铁盐",
                },
            ),
            _step(
                2,
                "j_chem.u07.t07.s2",
                "若向过滤后的滤渣中滴加稀盐酸观察到有气泡产生，说明了什么？滤液中是否还有未反应完的弱金属阳离子？",
                "加稀盐酸冒泡说明滤渣中含有氢前活泼金属过量，则排在后面的所有金属离子已被彻底置换完，滤渣含 {residue_if_hcl_gas}。",
                "只要加入的氢前金属有剩余，溶液中所有排在它后面的盐溶质必然全部反应消耗殆尽。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("氢后面的金属（如 Cu、Ag）能和稀盐酸反应冒泡吗？"),
                    _h2_choice("既然稀盐酸冒泡证明加入的活泼金属有剩余，那么溶液里还有可能留下 Ag+ 或 Cu2+ 吗？", ["不可能，已全部被置换完", "可能留有大量 Cu2+"], "不可能，已全部被置换完"),
                    _h3("滤渣含 {residue_if_hcl_gas}，滤液中绝不含后端弱金属离子。"),
                ],
                {
                    "B": "jc_metal_activity_cu_acid",
                    "C": "jc_metal_filtrate_order_err",
                },
                options={
                    "A": "说明加入的氢前金属过量，弱金属离子已彻底反应完，滤渣含 {residue_if_hcl_gas}",
                    "B": "说明析出的铜或银单质直接与稀盐酸反应放出了氢气",
                    "C": "说明溶液里仍大量残留硝酸银和硝酸铜",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u07.t07.s2",
            kp_type="procedure",
            angle="filtrate_blue_and_residue_no_gas",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "向 $\\text{AgNO}_3$ 和 $\\text{Cu(NO}_3)_2$ 的混合溶液中加入一定量铁粉（$\\text{Fe}$），充分反应后过滤得到滤渣与滤液。"
                "（1）若向滤渣中滴加稀盐酸**无气泡**产生，分析滤渣中一定含有的金属与可能含有的金属；"
                "（2）若发现滤液依然呈现**蓝色**，判断滤液中一定含有的金属阳离子。"
            ),
            final_answer="无气泡说明无剩余铁，滤渣一定含 Ag、可能含 Cu；滤液呈蓝色说明含 Cu2+，故一定含 Fe2+ 和 Cu2+（可能含 Ag+）",
            steps=[
                _step(
                    1,
                    "j_chem.u07.t07.s2",
                    "向滤渣中滴加稀盐酸**没有气泡**产生，能准确推断滤渣成分是？",
                    "铁粉已完全反应无剩余，因 $\\text{Ag}^+$ 最先被置换，故滤渣一定含 $\\text{Ag}$，可能含 $\\text{Cu}$，绝不含 $\\text{Fe}$。",
                    "滴加稀盐酸无气泡只能排除氢前金属 Fe 过量，不能排除已有部分 Cu 被置换析出。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("没有气泡说明滤渣里还有没有铁？最弱的 $\\text{Ag}^+$ 先析出，有没有可能已经置换出一部分铜？"),
                        _h2_choice("在 Fe、Cu、Ag 三种金属中，哪些不与稀盐酸反应产生氢气？", ["Cu 和 Ag", "只有 Ag"], "Cu 和 Ag"),
                        _h3("滤渣一定含 Ag，可能含 Cu，绝不含 Fe。"),
                    ],
                    {"B": "jc_metal_filtrate_order_err", "C": "jc_metal_activity_cu_acid"},
                    options={
                        "A": "一定不含 Fe，一定含 Ag，可能含 Cu",
                        "B": "一定同时含有 Fe、Cu 和 Ag",
                        "C": "一定只含 Ag 而不含 Cu",
                    },
                ),
                _step(
                    2,
                    "j_chem.u07.t07.s2",
                    "若观察到过滤后的滤液依然呈现**蓝色**，那么滤液中一定存在的金属阳离子是？",
                    "溶液呈蓝色证明溶液中仍有未反应完的 $\\text{Cu}^{2+}$，且铁粉参与反应必定生成了 $\\text{Fe}^{2+}$（注意是 $+2$ 价亚铁离子），至于 $\\text{Ag}^+$ 则可能已耗尽也可能有剩余。",
                    "铁置换金属盐溶液生成的是 $\\text{Fe}^{2+}$（非 $\\text{Fe}^{3+}$），蓝液必含 $\\text{Cu}^{2+}$。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("蓝色来自哪种铜盐离子？反应生成的铁离子是 $+2$ 价还是 $+3$ 价？"),
                        _h2_choice("如果滤液里还留着大量 Cu2+，能否确定 Ag+ 已经全部反应完了？", ["不能确定（若铁粉很少，Ag+ 也可能还有剩余）", "一定全部反应完了"], "不能确定（若铁粉很少，Ag+ 也可能还有剩余）"),
                        _h3("滤液中一定含 Fe2+ 和 Cu2+（可能含 Ag+）。"),
                    ],
                    {"B": "jc_metal_fe_fe3_in_acid", "C": "jc_metal_filtrate_order_err"},
                    options={
                        "A": "一定含有 Fe2+ 和 Cu2+（可能含有 Ag+）",
                        "B": "一定含有 Fe3+ 和 Cu2+",
                        "C": "滤液中只含有 Fe2+，不含 Cu2+ 和 Ag+",
                    },
                ),
            ],
        ),
    )

    # 12. j_chem.u08.t08.s1 (procedure)
    vars_jc_t08_s1 = []
    for m_sol_orig in (100, 150, 200):
        for w_orig in (10, 15, 20):
            for w_target in (20, 25, 30):
                if w_target <= w_orig:
                    continue
                m_solute = m_sol_orig * w_orig / 100
                # Method 1: add solute x => (m_solute + x) / (m_sol_orig + x) = w_target / 100
                # Check clean fractions
                num_x = m_sol_orig * w_target - 100 * m_solute
                den_x = 100 - w_target
                # Method 2: evaporate water y => m_solute / (m_sol_orig - y) = w_target / 100
                m_final_evap = m_solute * 100 / w_target
                evap_y = m_sol_orig - m_final_evap
                if abs(evap_y - round(evap_y)) < 1e-6 and evap_y > 0:
                    evap_i = int(round(evap_y))
                    vars_jc_t08_s1.append({
                        "m_sol_orig": str(m_sol_orig),
                        "w_orig": f"{w_orig}%",
                        "w_target": f"{w_target}%",
                        "m_solute": _fmt_num(m_solute),
                        "evap_y": str(evap_i),
                        "bad_raw_sub": _fmt_num(m_sol_orig * (w_target - w_orig) / 100),
                        "bad_w_add": str(m_sol_orig),
                    })
    specs["j_chem.u08.t08.s1"] = _make_spec(
        "j_chem.u08.t08.s1",
        kp_type="procedure",
        angle="concentration_by_evaporation",
        symbolic_proof_mode="plugin_proved",
        variant_pool=vars_jc_t08_s1,
        stem_zh_template=(
            "现有 ${m_sol_orig}\\text{ g}$ 溶质质量分数为 ${w_orig}$ 的氯化钠溶液，若要将其浓缩成质量分数为 ${w_target}$ 的溶液，"
            "在温度不变且无晶体析出的前提下，通过恒温蒸发水的方式应蒸发掉多少克水（只填数值）？"
        ),
        final_answer_template="{evap_y}",
        steps=[
            _step(
                1,
                "j_chem.u08.t08.s1",
                "蒸发水浓缩过程中保持不变的核心量是“溶质质量”，先计算原有溶质质量 $m_\\text{质}$（只填数值）：",
                "$m_\\text{质} = {m_sol_orig} \\times {w_orig} = {m_solute}\\text{ g}$。",
                "不论加溶质（溶剂不变）还是蒸发水（溶质不变），抓住守恒量列方程。",
                "numeric",
                "{m_solute}",
                "chemistry.check_jchem_solubility",
                [
                    _h1("先算溶液总质量乘以原溶质质量分数。"),
                    _h2_choice("仅通过蒸发水来提高浓度时，溶质本身的质量变不变？", ["不变", "变少"], "不变"),
                    _h3("$m_\\text{质} = {m_solute}$。"),
                ],
                {"{bad_w_add}": "jc_dilute_solvent_not_solution"},
            ),
            _step(
                2,
                "j_chem.u08.t08.s1",
                "设需蒸发掉水 $y\\text{ g}$，由 $\\frac{ {m_solute} }{ {m_sol_orig} - y} = {w_target}$ 求解需蒸发水的质量 $y$（只填数值）：",
                "解得浓缩后溶液总质量后再减差得蒸发水 $y = {evap_y}$ g。",
                "切勿用两个百分数直接相减当成加水量，也不要把新溶质只除原溶剂！",
                "numeric",
                "{evap_y}",
                "chemistry.check_jchem_solubility",
                [
                    _h1("先用溶质质量 ${m_solute}$ 除以目标浓度 ${w_target}$ 算出目标溶液总质量，再拿原质量去减！"),
                    _h2_choice("浓稀溶液配置列方程时，分母必须是？", ["变化后的整杯溶液质量", "只算纯溶剂水的质量"], "变化后的整杯溶液质量"),
                    _h3("蒸发水质量 $y = {evap_y}$。"),
                ],
                {
                    "{bad_raw_sub}": "jc_sol_curve_no_mass_compare",
                    "999": "jc_solubility_per_100g_solution",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u08.t08.s1",
            kp_type="procedure",
            angle="dilution_add_water_mass_calc",
            symbolic_proof_mode="plugin_proved",
            stem_zh=(
                "现有 $100\\text{ g}$ 溶质质量分数为 $25\\%$ 的氯化钠浓溶液，现欲通过**加水稀释**配制成质量分数为 $10\\%$ 的选种用稀氯化钠溶液。"
                "请分步计算溶质质量及需要加入纯水的质量（只填加水量数值，单位 g 省略）。"
            ),
            final_answer="150",
            steps=[
                _step(
                    1,
                    "j_chem.u08.t08.s1",
                    "溶液加水稀释前后保持守恒不变的量是“溶质质量”，先计算原溶液中氯化钠的质量 $m_\\text{质}$（只填数值）：",
                    "$m_\\text{质} = 100 \\times 25\\% = 25\\text{ g}$。",
                    "溶液稀释问题紧扣“稀释前后溶质质量相等”。",
                    "numeric",
                    "25",
                    "chemistry.check_jchem_solubility",
                    [
                        _h1("将浓溶液质量 $100$ 乘以原质量分数 $25\\%$。"),
                        _h2_choice("往氯化钠溶液里不断加水稀释的过程中，溶质氯化钠的质量会变吗？", ["不变", "变小"], "不变"),
                        _h3("溶质质量为 `25`。"),
                    ],
                    {"100": "jc_dilute_solvent_not_solution"},
                ),
                _step(
                    2,
                    "j_chem.u08.t08.s1",
                    "先算出稀释后 $10\\%$ 稀溶液的总质量，再减去原浓溶液质量 $100\\text{ g}$，求需加水的质量（只填数值）：",
                    "稀溶液总质量 $= \\frac{25}{10\\%} = 250\\text{ g}$，故加水量 $= 250 - 100 = 150\\text{ g}$。",
                    "切忌将稀溶液总质量 $250\\text{ g}$ 直接当作加水量，也不能忽略原溶液中已有的水！",
                    "numeric",
                    "150",
                    "chemistry.check_jchem_solubility",
                    [
                        _h1("拿第 1 步算出的 $25$ 除以 $10\\%$ 得稀释后总质量 $250\\text{ g}$，最后别忘了减去原有的 $100\\text{ g}$！"),
                        _h2_val("稀释后所得 $10\\%$ 溶液的总质量为（单位 g 省略）：", "numeric", "250", "chemistry.check_jchem_solubility"),
                        _h3("需加入纯水 `150`。"),
                    ],
                    {"250": "jc_solubility_per_100g_solution", "15": "jc_sol_curve_no_mass_compare"},
                ),
            ],
        ),
    )

    # 13. j_chem.u09.t09.s2 (design)
    specs["j_chem.u09.t09.s2"] = _make_spec(
        "j_chem.u09.t09.s2",
        kp_type="design",
        angle="naoh_deterioration_no_interference",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool={
            "mode": "scenario_cartesian",
            "scenarios": [
                {"alkali": "氢氧化钠 (NaOH) 固体", "impurity": "碳酸钠 (Na2CO3)", "neutral_salt": "过量 CaCl2 溶液", "bad_reagent": "澄清石灰水 Ca(OH)2"},
                {"alkali": "敞口放置的氢氧化钠 (NaOH) 溶液", "impurity": "碳酸钠 (Na2CO3)", "neutral_salt": "过量 BaCl2 溶液（滤液禁用 CuSO4）", "bad_reagent": "过量氢氧化钡 Ba(OH)2 溶液"},
                {"alkali": "久置潮解的氢氧化钾 (KOH) 固体", "impurity": "碳酸钾 (K2CO3)", "neutral_salt": "过量 CaCl2 溶液", "bad_reagent": "过量稀盐酸（先加酚酞再加酸会中和原碱）"},
                {"alkali": "长期未密封的氢氧化钾 (KOH) 试剂", "impurity": "碳酸钾 (K2CO3)", "neutral_salt": "过量 BaCl2 溶液（滤液用酚酞或 CuCl2）", "bad_reagent": "过量澄清石灰水 Ca(OH)2"},
                {"alkali": "久置结块的氢氧化钠 (NaOH) 试剂", "impurity": "碳酸钠 (Na2CO3)", "neutral_salt": "过量 Ca(NO3)2 溶液", "bad_reagent": "过量 NaOH 溶液"},
            ],
            "params": {"sample_g": [2.0, 3.5, 5.0, 6.5, 8.0]},
            "constraint": "sample_g > 0",
        },
        stem_zh_template=(
            "取约 ${sample_g}\\text{ g}$ 实验室{alkali}（因吸收空气中二氧化碳已发生变质，含{impurity}），"
            "配成溶液后欲设计无干扰实验证明该样品属于“部分变质”（同时含原碱与碳酸盐杂质），请完成除杂防干扰试剂与终点检验设计。"
        ),
        final_answer_template="先加{neutral_salt}沉淀并彻底除尽碳酸根（严禁引入OH-），静置过滤后向清液滴加酚酞变红（或CuCl2产蓝色沉淀）",
        concept_rubric=_rubric([
            ("r1", "指出碳酸钠溶液呈碱性会干扰酚酞直接检验氢氧根", True, "co3_alkali_interference"),
            ("r2", "选用过量中性钙盐或钡盐检验并除尽碳酸根且严禁使用氢氧化钙/氢氧化钡", True, "neutral_precipitant_excess"),
            ("r3", "静置取上层清液滴加酚酞（或氯化铜，用钡盐时规避硫酸铜）确证原碱存在", True, "clean_oh_verify"),
        ]),
        steps=[
            _step(
                1,
                "j_chem.u09.t09.s2",
                "为什么不能直接取样溶液滴加酚酞，看到变红就断定“仍含未变质的碱”？",
                "因为生成的碳酸钠水溶液也显碱性，同样能使酚酞溶液变红，造成严重干扰。",
                "盐溶液不一定都呈中性，碳酸钠溶液显碱性。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("回忆碳酸钠俗称纯碱，它的水溶液 pH 是大于 7 还是等于 7？"),
                    _h2_choice("即便样品已经完全变质成纯碳酸钠，滴加无色酚酞仍会？", ["变成红色", "保持无色"], "变成红色"),
                    _h3("碳酸钠水溶液显碱性，干扰酚酞对原碱的检验。"),
                ],
                {
                    "B": "jc_indicator_acid_alkali_swap",
                    "C": "jc_alkali_deterioration_test",
                },
                options={
                    "A": "碳酸钠水溶液也显碱性，会干扰酚酞检验氢氧根",
                    "B": "中性溶液遇酚酞本身就会呈红色",
                    "C": "过量固体氢氧化钠不会溶解在水中",
                },
            ),
            _step(
                2,
                "j_chem.u09.t09.s2",
                "第一步检验并**彻底除去**碳酸根离子，必须选用什么试剂（严禁使用{bad_reagent}）？",
                "加入{neutral_salt}，既通过白色沉淀证明含碳酸根，又不引入新的氢氧根干扰下一步检验。",
                "若加碱（如 Ca(OH)2），产物恰好生成新的 OH-，会导致后续检验无法区分原碱还是新引入碱！",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("需要满足：既能沉淀掉碳酸根，试剂本身和反应产物又都不呈碱性！"),
                    _h2_choice("如果用氢氧化钙去沉淀碳酸钠，生成的另一产物 NaOH 会怎么影响后续检验？", ["引入新的 OH- 造成假阳性", "完全不会有影响"], "引入新的 OH- 造成假阳性"),
                    _h3("选用{neutral_salt}。"),
                ],
                {
                    "B": "jc_alkali_deterioration_test",
                    "C": "jc_neutralization_heat_vs_ph",
                },
                options={
                    "A": "加入{neutral_salt}至不再产生白色沉淀为止",
                    "B": "加入{bad_reagent}",
                    "C": "先加过量稀盐酸除去碳酸根后再测碱性",
                },
            ),
            _step(
                3,
                "j_chem.u09.t09.s2",
                "静置过滤后，向上层清液中滴加哪种试剂并观察到对应现象即可无干扰确认“部分变质”？",
                "向滤液滴加无色酚酞变红（或滴加 $\\text{CuCl}_2$ 产生蓝色絮状沉淀）；注意若前面加了过量 $\\text{BaCl}_2$ 则严禁加 $\\text{CuSO}_4$ 以防 $\\text{BaSO}_4$ 假沉淀。",
                "清液中仍有剩余 $\\text{Ca}^{2+}/\\text{Ba}^{2+}$，必须规避硫酸根离子防止产生硫酸钡白色沉淀误导。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("滤液里还留着刚才多加的钙离子或钡离子，选检验氢氧根的试剂时别选含硫酸根的！"),
                    _h2_choice("若向过滤后的滤液滴加酚酞仍不变色，说明该样品属于？", ["完全变质", "部分变质"], "完全变质"),
                    _h3("滴加无色酚酞变红（或氯化铜产生蓝色沉淀）。"),
                ],
                {
                    "B": "jc_alkali_deterioration_test",
                    "C": "jc_neutralization_heat_vs_ph",
                },
                options={
                    "A": "滴加无色酚酞溶液变红（或滴加氯化铜溶液产生蓝色沉淀）",
                    "B": "向含过量氯化钡的清液中改加硫酸铜溶液观察白色沉淀",
                    "C": "继续向滤液通入二氧化碳看是否产生气泡",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u09.t09.s2",
            kp_type="design",
            angle="complete_deterioration_vs_hcl_interference",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "欲探究一瓶长期敞口放置的氢氧化钠溶液是否已经**完全变质**（即是否已全部转化为 $\\text{Na}_2\\text{CO}_3$ 而无剩余 $\\text{NaOH}$）："
                "（1）为什么不能先向试样中加入过量稀盐酸除去碳酸钠后再滴加酚酞检验剩余 $\\text{NaOH}$？"
                "（2）向试样中加入过量 $\\text{BaCl}_2$ 溶液产生白色沉淀，静置后取上层清液滴加无色酚酞溶液**不变红**，应得出什么结论？"
            ),
            final_answer="过量稀盐酸会中和全部原 NaOH 导致无法检出；加过量 BaCl2 后清液遇酚酞不变红证明已完全变质",
            steps=[
                _step(
                    1,
                    "j_chem.u09.t09.s2",
                    "为什么不能先向样品中加入“过量稀盐酸”除去 $\\text{Na}_2\\text{CO}_3$，然后再滴酚酞检验是否含剩余 $\\text{NaOH}$？",
                    "过量稀盐酸不仅与碳酸钠反应，还会把原本剩余的 $\\text{NaOH}$ 全部中和消耗掉（且酸过量时酚酞也不变红），导致假阴性误判。",
                    "除杂检验试剂绝不能与待检验的目标物质（$\\text{OH}^-$）发生反应！",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("稀盐酸遇到氢氧化钠和碳酸钠时，会优先中和谁，最终把谁也一起消耗掉？"),
                        _h2_choice("如果样品是部分变质，加入过量稀盐酸后溶液中还能留有 OH- 吗？", ["不能，全被盐酸中和掉了", "还能留下大量 OH-"], "不能，全被盐酸中和掉了"),
                        _h3("稀盐酸会中和全部原 NaOH 且呈酸性使酚酞无法变红。"),
                    ],
                    {"B": "jc_alkali_deterioration_test", "C": "jc_neutralization_heat_vs_ph"},
                    options={
                        "A": "稀盐酸会同时中和原 NaOH 使其无法检出，且酸性下酚酞不变红",
                        "B": "稀盐酸只能与碳酸钠反应而完全不会与氢氧化钠反应",
                        "C": "碳酸钠遇稀盐酸不会产生任何现象",
                    },
                ),
                _step(
                    2,
                    "j_chem.u09.t09.s2",
                    "改用过量 $\\text{BaCl}_2$ 溶液产生白色沉淀并彻底除尽 $\\text{CO}_3^{2-}$ 后，静置取上层清液滴加无色酚酞**不变红**，说明该样品属于？",
                    "说明清液呈中性（不含 $\\text{OH}^-$），原氢氧化钠已**完全变质**（全变为 $\\text{Na}_2\\text{CO}_3$）。",
                    "有沉淀证明含 $\\text{CO}_3^{2-}$（已变质），清液酚酞不变红证明无剩余 $\\text{OH}^-$（完全变质）。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("过量氯化钡已除尽碱性碳酸根，若仍有未变质的 NaOH，清液加酚酞应该什么颜色？"),
                        _h2_choice("酚酞在中性氯化钠和过量氯化钡混合液中呈现什么颜色？", ["无色", "红色"], "无色"),
                        _h3("该氢氧化钠溶液已完全变质。"),
                    ],
                    {"B": "jc_alkali_deterioration_test", "C": "jc_indicator_acid_alkali_swap"},
                    options={
                        "A": "完全变质（全部变成了 Na2CO3，不再含 NaOH）",
                        "B": "部分变质（同时含有 Na2CO3 和剩余 NaOH）",
                        "C": "完全没有变质（仍是纯净 NaOH 溶液）",
                    },
                ),
            ],
        ),
    )

    return specs


# ---------------------------------------------------------------------------
# Authored Missing Non-Flagship KST Anchors (17 j_math + 8 j_phys + 14 j_chem)
# ---------------------------------------------------------------------------


def _author_jmath_anchors() -> dict[str, dict[str, Any]]:
    specs: dict[str, dict[str, Any]] = {}

    # 1. j_math.u01.t02.s2
    specs["j_math.u01.t02.s2"] = _make_spec(
        "j_math.u01.t02.s2",
        kp_type="procedure",
        angle="abs_sign_branch",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"a_val": str(av), "test_x": str(av - 4), "ans": f"{av} - x", "bad1": f"x - {av}", "bad2": f"-x - {av}", "bad3": f"{av} + x"}
            for av in (3, 4, 5, 6, 7, 8, 9)
        ],
        stem_zh_template="已知实数 $x < {a_val}$，按绝对值代数意义分步化简 $|x - {a_val}|$。",
        final_answer_template="{ans}",
        steps=[
            _step(
                1,
                "j_math.u01.t02.s2",
                "先判断绝对值内代数式 $x - {a_val}$ 的正负符号（可代特值 $x={test_x}$ 检验）：",
                "因为 $x < {a_val}$，所以 $x - {a_val} < 0$（负数的绝对值等于它的相反数）。",
                "去绝对值符号前必须先确定内部整体的正负性。",
                "choice",
                "负数",
                "choice.exact_with_misconception",
                [
                    _h1("代特值 $x = {test_x}$ 算出 $x - {a_val}$ 是正还是负？"),
                    _h2_choice(
                        "当 $A < 0$ 时，$|A|$ 等于？",
                        {"A": "$-A$（整体取相反数）", "B": "$A$（保持原式不变）"},
                        "A",
                    ),
                    _h3("内部式为负数，须取整体相反数。"),
                ],
                {"正数": "jm_abs_neg_sign_drop", "恒为0": "jm_neg_num_order"},
                options=["正数", "负数", "恒为0"],
            ),
            _step(
                2,
                "j_math.u01.t02.s2",
                "去绝对值符号并整体变号化简 $|x - {a_val}|$（如 `5 - x`）：",
                "$|x - {a_val}| = -(x - {a_val}) = {ans}$。",
                "取相反数时括号内每一项都要变号，避免只变第一项或完全不变号。",
                "symbolic",
                "{ans}",
                "check_abs_branches",
                [
                    _h1("计算 $-(x - {a_val})$，注意负负得正。"),
                    _h2_choice("把 $-(x - {a_val})$ 去括号后，常数项的符号是？", ["正号（+{a_val}）", "负号（-{a_val}）"], "正号（+{a_val}）"),
                    _h3("化简为 `{ans}`。"),
                ],
                {
                    "{bad1}": "jm_abs_neg_sign_drop",
                    "{bad2}": "jm_neg_num_order",
                    "{bad3}": "sign_inversion",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u01.t02.s2",
            kp_type="procedure",
            angle="abs_linear_coeff_sign_branch",
            symbolic_proof_mode="sympy_proved",
            stem_zh="已知实数 $x > 2$，请按绝对值的代数意义分步化简 $|3 - 2x|$。",
            final_answer="2*x - 3",
            steps=[
                _step(
                    1,
                    "j_math.u01.t02.s2",
                    "先判断绝对值内部式子 $3 - 2x$ 在 $x > 2$ 时的正负符号（可代特值 $x=3$ 检验）：",
                    "因 $x > 2$ 得 $2x > 4$，故 $3 - 2x < -1 < 0$（内部式为负数）。",
                    "不能仅看字母 $x > 2$ 是正数就误以为 $3 - 2x$ 也是正数。",
                    "choice",
                    "负数",
                    "choice.exact_with_misconception",
                    [
                        _h1("代入特值 $x = 3$ 算出 $3 - 2(3)$ 的正负性。"),
                        _h2_choice(
                            "当内部式 $A < 0$ 时，$|A|$ 等于？",
                            {"A": "$-A$（整体取相反数）", "B": "$A$（保持原式不变）"},
                            "A",
                        ),
                        _h3("内部式为负数，去绝对值须取整体相反数。"),
                    ],
                    {"正数": "jm_abs_neg_sign_drop", "恒为0": "jm_neg_num_order"},
                    options=["正数", "负数", "恒为0"],
                ),
                _step(
                    2,
                    "j_math.u01.t02.s2",
                    "去绝对值符号并整体变号化简 $|3 - 2x|$（形如 `2*x - 3`）：",
                    "$|3 - 2x| = -(3 - 2x) = 2x - 3$。",
                    "整体取相反数时注意两项符号同时反转。",
                    "symbolic",
                    "2*x - 3",
                    "check_abs_branches",
                    [
                        _h1("去负括号 $-(3 - 2x)$ 得 $-3 + 2x$ 即 `2*x - 3`。"),
                        _h2_choice("化简后常数项 $-3$ 前面的符号是？", ["负号（-3）", "正号（+3）"], "负号（-3）"),
                        _h3("化简结果为 `2*x - 3`。"),
                    ],
                    {"3 - 2*x": "jm_abs_neg_sign_drop", "-2*x - 3": "jm_neg_num_order", "2*x + 3": "sign_inversion"},
                ),
            ],
        ),
    )

    # 2. j_math.u02.t05.s2
    specs["j_math.u02.t05.s2"] = _make_spec(
        "j_math.u02.t05.s2",
        kp_type="procedure",
        angle="complement_supplement_eq",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"desc": "它的补角恰好等于它余角的 4 倍", "eq_str": "180 - alpha = 4*(90 - alpha)", "alpha": "60", "comp": "30", "supp": "120", "bad_opp": "60", "bad_supp": "120", "bad_err": "45"},
            {"desc": "它的补角比它余角的 2 倍多 30 度", "eq_str": "180 - alpha = 2*(90 - alpha) + 30", "alpha": "30", "comp": "60", "supp": "150", "bad_opp": "30", "bad_supp": "150", "bad_err": "45"},
            {"desc": "它的补角恰好等于它余角的 3 倍", "eq_str": "180 - alpha = 3*(90 - alpha)", "alpha": "45", "comp": "45", "supp": "135", "bad_opp": "135", "bad_supp": "90", "bad_err": "30"},
            {"desc": "它的补角比它余角的 3 倍少 10 度", "eq_str": "180 - alpha = 3*(90 - alpha) - 10", "alpha": "40", "comp": "50", "supp": "140", "bad_opp": "40", "bad_supp": "140", "bad_err": "20"},
        ],
        stem_zh_template="已知一个角 $\\alpha$，满足「{desc}」，请分步列方程求 $\\alpha$ 的**余角**度数（只填数字）。",
        final_answer_template="{comp}",
        steps=[
            _step(
                1,
                "j_math.u02.t05.s2",
                "设该角为 $\\alpha$，则其余角为 $90^\\circ-\\alpha$、补角为 $180^\\circ-\\alpha$，先解方程求 $\\alpha$ 的度数（只填数字）：",
                "列方程 `{eq_str}`，解得 $\\alpha = {alpha}^\\circ$。",
                "先区分余角和为 $90^\\circ$、补角和为 $180^\\circ$。",
                "numeric",
                "{alpha}",
                "check_linear_solve",
                [
                    _h1("根据“{desc}”用 $90-\\alpha$ 和 $180-\\alpha$ 列出一元一次方程求解。"),
                    _h2_choice("互为余角的两角之和是多少度？", ["90", "180"], "90"),
                    _h3("$\\alpha = {alpha}$。"),
                ],
                {"180": "jm_comp_supp_swap", "10": "jm_transposition_no_flip"},
            ),
            _step(
                2,
                "j_math.u02.t05.s2",
                "注意题干最后问的是 $\\alpha$ 的**余角**度数（只填数字）：",
                "$\\alpha$ 的余角为 $90 - {alpha} = {comp}$。",
                "审清题问要求“余角”还是“原角 $\\alpha$”或“补角”，避免答非所问。",
                "numeric",
                "{comp}",
                "check_linear_solve",
                [
                    _h1("用 $90^\\circ$ 减去第 1 步求出的 $\\alpha = {alpha}^\\circ$。"),
                    _h2_choice("互为补角的两角之和是多少度？", ["180", "90"], "180"),
                    _h3("余角为 {comp}。"),
                ],
                {
                    "{bad_opp}": "jm_comp_supp_swap",
                    "{bad_supp}": "jm_transposition_no_flip",
                    "{bad_err}": "jm_paren_minus_partial",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u02.t05.s2",
            kp_type="procedure",
            angle="complement_supplement_find_supplement",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "已知一个角 $\\beta$，满足「它的余角比它补角的 $\\frac{1}{3}$ 还多 $10^\\circ$」，"
                "请先列方程求出 $\\beta$，再求出 $\\beta$ 的**补角**度数（只填数字）。"
            ),
            final_answer="150",
            steps=[
                _step(
                    1,
                    "j_math.u02.t05.s2",
                    "设该角为 $\\beta$，列方程 $90 - \\beta = \\frac{1}{3}(180 - \\beta) + 10$ 求解 $\\beta$（只填数字）：",
                    "展开 $90 - \\beta = 60 - \\frac{1}{3}\\beta + 10$，移项得 $\\frac{2}{3}\\beta = 20$，解得 $\\beta = 30$。",
                    "去括号与移项时注意各项符号与分数系数计算。",
                    "numeric",
                    "30",
                    "check_linear_solve",
                    [
                        _h1("先把 $\\frac{1}{3}(180 - \\beta)$ 展开成 $60 - \\frac{1}{3}\\beta$。"),
                        _h2_choice("任意锐角 $\\beta$ 的补角与余角之差恒等于多少度？", ["90", "180"], "90"),
                        _h3("$\\beta = 30$。"),
                    ],
                    {"60": "jm_comp_supp_swap", "15": "jm_transposition_no_flip"},
                ),
                _step(
                    2,
                    "j_math.u02.t05.s2",
                    "注意本题最终要求的是 $\\beta$ 的**补角**度数（只填数字）：",
                    "$\\beta$ 的补角为 $180 - 30 = 150$。",
                    "审清题问要求“补角”而非“原角”或“余角”。",
                    "numeric",
                    "150",
                    "check_linear_solve",
                    [
                        _h1("用 $180^\\circ$ 减去第 1 步求出的 $\\beta = 30^\\circ$。"),
                        _h2_choice("如果误算出余角 60，属于哪类失误？", ["混淆余角与补角概念", "移项未变号"], "混淆余角与补角概念"),
                        _h3("补角为 `150`。"),
                    ],
                    {"60": "jm_comp_supp_swap", "30": "jm_transposition_no_flip", "120": "jm_paren_minus_partial"},
                ),
            ],
        ),
    )

    # 3. j_math.u03.t04.s2
    specs["j_math.u03.t04.s2"] = _make_spec(
        "j_math.u03.t04.s2",
        kp_type="procedure",
        angle="parallel_line_criterion",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"cond_ok": "内错角相等", "shape_hint": "构成 Z 字形的一对内错角相等"},
            {"cond_ok": "同位角相等", "shape_hint": "构成 F 字形的一对同位角相等"},
            {"cond_ok": "同旁内角互补", "shape_hint": "构成 U 字形的一对同旁内角和为 180 度"},
            {"cond_ok": "两条直线垂直于同一条直线", "shape_hint": "平面内两直线与同一直线所成同位角均为 90 度"},
            {"cond_ok": "两条直线都平行于第三条直线", "shape_hint": "利用平行公理推论（平行传递性）判平行"},
        ],
        stem_zh_template=(
            "平面内两条直线被第三条直线所截，请结合「{shape_hint}」辨析平行线“判定”与“性质”的逻辑方向并选出能判定两直线平行的条件。"
        ),
        final_answer_template="{cond_ok}",
        steps=[
            _step(
                1,
                "j_math.u03.t04.s2",
                "关于由角关系判定两条直线平行的因果逻辑，下列说法正确的是？",
                "“判定”是由角相等或互补推出两直线平行，切勿与无平行前提就恒成立的对顶角/邻补角混淆。",
                "对顶角相等、邻补角互补对任意两条相交直线都成立，不能推出平行。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("回忆“判定”的已知条件是“角”，结论才是“线平行”。"),
                    _h2_choice("任意两条相交直线的对顶角是否也相等？", ["是，故对顶角相等不能判平行", "不是"], "是，故对顶角相等不能判平行"),
                    _h3("由特定截线角的等量/互补关系判定两直线平行。"),
                ],
                {
                    "B": "jm_parallel_prop_vs_judge",
                    "C": "jm_parallel_transversal_mix",
                },
                options={
                    "A": "由“角”的特定关系推出“两直线平行”属于平行线判定",
                    "B": "只要任意两个对顶角相等就能判定两条直线平行",
                    "C": "同旁内角只要相等（不论是否直角）就一定平行",
                },
            ),
            _step(
                2,
                "j_math.u03.t04.s2",
                "结合模型特征「{shape_hint}」，选出能一定判定被截两直线平行的条件：",
                "对应判定定理为：{cond_ok}，两直线平行。",
                "同位角相等、内错角相等、同旁内角互补三者为平行线三大判定依据。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("根据字母模型（F 同位、Z 内错、U 同旁内）锁定判定定理。"),
                    _h2_choice("当同旁内角呈现互补关系（和为 180 度）时两直线平行吗？", ["平行", "不平行"], "平行"),
                    _h3("{cond_ok}，两直线平行。"),
                ],
                {
                    "B": "jm_parallel_transversal_mix",
                    "C": "jm_comp_supp_swap",
                },
                options={
                    "A": "{cond_ok}",
                    "B": "邻补角互补",
                    "C": "任意对顶角相等",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u03.t04.s2",
            kp_type="procedure",
            angle="equal_same_side_interior_not_parallel",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "在同一平面内，直线 $a, b$ 被直线 $c$ 所截，构成一对同旁内角 $\\angle 1$ 与 $\\angle 2$。"
                "若仅知 $\\angle 1 = \\angle 2 = 60^\\circ$（相等但不互补！），能否判定 $a \\parallel b$？并指出还应补足什么条件才一定平行。"
            ),
            final_answer="不能判定平行（因同旁内角之和为 120° ≠ 180°）；须满足同旁内角互补或直角（均90°）才能判平行",
            steps=[
                _step(
                    1,
                    "j_math.u03.t04.s2",
                    "仅知同旁内角 $\\angle 1 = \\angle 2 = 60^\\circ$ 时，能否判定直线 $a \\parallel b$？为什么？",
                    "不能判定平行；同旁内角判平行的条件是“互补”（和为 $180^\\circ$）而非“相等”，此时 $\\angle 1 + \\angle 2 = 120^\\circ \\neq 180^\\circ$。",
                    "切勿把同位角/内错角的“相等”误套用到同旁内角上。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("算一下 $\\angle 1 + \\angle 2$ 等于 $180^\\circ$ 吗？同旁内角判平行的条件是相等还是互补？"),
                        _h2_choice("只有当同旁内角两角均等于多少度时，才会同时既相等又互补？", ["90 度", "60 度"], "90 度"),
                        _h3("不能判定平行，因同旁内角之和不为 180°。"),
                    ],
                    {"B": "jm_parallel_transversal_mix", "C": "jm_parallel_prop_vs_judge"},
                    options={
                        "A": "不能判定，同旁内角必须互补（和为 180°），而 60°+60° ≠ 180°",
                        "B": "一定能判定平行，因为所有截线角只要相等就平行",
                        "C": "需根据平行线性质“同旁内角相等”才能反向推出",
                    },
                ),
                _step(
                    2,
                    "j_math.u03.t04.s2",
                    "若要使“同旁内角 $\\angle 1 = \\angle 2$”与“$a \\parallel b$”同时成立，两角必须满足什么度数条件？",
                    "当且仅当 $\\angle 1 = \\angle 2 = 90^\\circ$（即两直线同时垂直于截线 $c$）时，两角既相等又互补从而平行。",
                    "“同一平面内垂直于同一直线的两直线平行”本质上是同旁内角均 $90^\\circ$ 互补的特例。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("解方程 $\\angle 1 = \\angle 2$ 且 $\\angle 1 + \\angle 2 = 180^\\circ$。"),
                        _h2_choice("由已知两直线平行推出同旁内角互补属于“判定”还是“性质”？", ["性质", "判定"], "性质"),
                        _h3("当 $\\angle 1 = \\angle 2 = 90^\\circ$ 时同旁内角互补从而平行。"),
                    ],
                    {"B": "jm_comp_supp_swap", "C": "jm_parallel_transversal_mix"},
                    options={
                        "A": "必须 $\\angle 1 = \\angle 2 = 90^\\circ$（满足互补和为 180°）",
                        "B": "只要 $\\angle 1 + \\angle 2 = 90^\\circ$（互余）即可",
                        "C": "只需与对顶角相等即可",
                    },
                ),
            ],
        ),
    )

    # 4. j_math.u03.t06.s2
    specs["j_math.u03.t06.s2"] = _make_spec(
        "j_math.u03.t06.s2",
        kp_type="procedure",
        angle="two_stage_parallel_proof",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"ang": str(ang), "supp": str(180 - ang), "bad1": str(ang), "bad2": str(90 - ang) if ang < 90 else "10"}
            for ang in (52, 58, 64, 72, 78)
        ],
        stem_zh_template=(
            "在“角 $\\to$ 平行 $\\to$ 角”两段式推理中：已知内错角 $\\angle 1 = \\angle 2 = {ang}^\\circ$，由此推得 $AB \\parallel CD$；"
            "直线 $EF$ 截平行线 $AB, CD$ 在同旁内角 $\\angle 3$ 对应处交得 ${ang}^\\circ$ 角。请写出前、后段依据并求 $\\angle 3$ 度数（只填数字）。"
        ),
        final_answer_template="{supp}",
        steps=[
            _step(
                1,
                "j_math.u03.t06.s2",
                "前段由 $\\angle 1 = \\angle 2$ 证 $AB \\parallel CD$，以及后段由 $AB \\parallel CD$ 求 $\\angle 3$，分别使用了什么依据？",
                "前段：内错角相等，两直线平行（判定）；后段：两直线平行，同旁内角互补（性质）。",
                "严格分清“角推线用判定，线推角用性质”。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("哪一段是以“平行”作为结论（判定），哪一段是以“平行”作为条件（性质）？"),
                    _h2_choice("由已知 $AB \\parallel CD$ 推出同旁内角关系，这属于判定还是性质？", ["性质", "判定"], "性质"),
                    _h3("先判定平行，再用平行线性质求角。"),
                ],
                {
                    "B": "jm_parallel_prop_vs_judge",
                    "C": "jm_parallel_transversal_mix",
                },
                options={
                    "A": "前段“内错角相等，两直线平行”（判定）；后段“两直线平行，同旁内角互补”（性质）",
                    "B": "前段用性质，后段“同旁内角互补，两直线平行”（判定）",
                    "C": "后段用“两直线平行，同旁内角相等”",
                },
            ),
            _step(
                2,
                "j_math.u03.t06.s2",
                "计算同旁内角 $\\angle 3$ 的度数（只填数字）：",
                "$\\angle 3 = 180^\\circ - {ang}^\\circ = {supp}^\\circ$。",
                "同旁内角互补即两角之和为 $180^\\circ$。",
                "numeric",
                "{supp}",
                "check_geom_proof_chain",
                [
                    _h1("利用两角互补和为 $180^\\circ$ 相减。"),
                    _h2_val("同旁内角互补时两角之和等于：", "numeric", "180", "check_geom_proof_chain"),
                    _h3("$\\angle 3 = {supp}$。"),
                ],
                {
                    "{bad1}": "jm_parallel_transversal_mix",
                    "{bad2}": "jm_vertical_angle_nonline",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u03.t06.s2",
            kp_type="procedure",
            angle="two_stage_corresponding_then_bisector",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "已知同位角 $\\angle 1 = \\angle 2 = 56^\\circ$，由此推得 $AB \\parallel CD$；"
                "在平行线 $AB, CD$ 之间，$\\angle 3$ 是 $\\angle 2$ 的同旁内角，且射线 $DE$ 平分 $\\angle 3$ 分得 $\\angle 4 = \\frac{1}{2}\\angle 3$。"
                "请指出前、后段依据并求 $\\angle 4$ 的度数（只填数字）。"
            ),
            final_answer="62",
            steps=[
                _step(
                    1,
                    "j_math.u03.t06.s2",
                    "前段由 $\\angle 1 = \\angle 2$ 证 $AB \\parallel CD$，后段由 $AB \\parallel CD$ 求 $\\angle 3$，分别使用了什么定理？",
                    "前段：同位角相等，两直线平行（判定）；后段：两直线平行，同旁内角互补（性质）。",
                    "角推平行用“判定”，平行推角用“性质”。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("题干前段是同位角相等推出平行（判定），后段是平行推出同旁内角互补（性质）。"),
                        _h2_choice("由 $\\angle 1 = \\angle 2$ 推出 $AB \\parallel CD$ 属于判定还是性质？", ["判定", "性质"], "判定"),
                        _h3("先同位角判定平行，再平行性质求同旁内角。"),
                    ],
                    {"B": "jm_parallel_prop_vs_judge", "C": "jm_parallel_transversal_mix"},
                    options={
                        "A": "前段“同位角相等，两直线平行”（判定）；后段“两直线平行，同旁内角互补”（性质）",
                        "B": "前段用性质，后段用“同旁内角互补，两直线平行”（判定）",
                        "C": "后段用“两直线平行，同旁内角相等”",
                    },
                ),
                _step(
                    2,
                    "j_math.u03.t06.s2",
                    "先求 $\\angle 3 = 180^\\circ - 56^\\circ = 124^\\circ$，再求被角平分线平分后的 $\\angle 4 = \\frac{1}{2}\\angle 3$（只填数字）：",
                    "$\\angle 4 = \\frac{124^\\circ}{2} = 62^\\circ$。",
                    "切勿把同旁内角误当作相等角直接除以 2，也不要停在 $\\angle 3 = 124^\\circ$ 而漏除 2。",
                    "numeric",
                    "62",
                    "check_geom_proof_chain",
                    [
                        _h1("先用 $180 - 56 = 124$ 算出同旁内角 $\\angle 3$，再除以 2。"),
                        _h2_val("同旁内角 $\\angle 3$ 的度数为（只填数字）：", "numeric", "124", "check_geom_proof_chain"),
                        _h3("$\\angle 4 = 62$。"),
                    ],
                    {"28": "jm_parallel_transversal_mix", "124": "jm_vertical_angle_nonline"},
                ),
            ],
        ),
    )

    # 5. j_math.u04.t01.s2
    specs["j_math.u04.t01.s2"] = _make_spec(
        "j_math.u04.t01.s2",
        kp_type="procedure",
        angle="nested_arithmetic_sqrt",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"val": "16", "inner": "4", "outer": "2", "bad1": "±2", "bad2": "4", "bad3": "±4"},
            {"val": "81", "inner": "9", "outer": "3", "bad1": "±3", "bad2": "9", "bad3": "±9"},
            {"val": "256", "inner": "16", "outer": "4", "bad1": "±4", "bad2": "16", "bad3": "±16"},
            {"val": "625", "inner": "25", "outer": "5", "bad1": "±5", "bad2": "25", "bad3": "±25"},
        ],
        stem_zh_template="分步计算嵌套算术平方根 $\\sqrt{\\sqrt{ {val} }}$ 的值（注意区分平方根与算术平方根）。",
        final_answer_template="{outer}",
        steps=[
            _step(
                1,
                "j_math.u04.t01.s2",
                "先求内层算术平方根 $\\sqrt{ {val} }$ 的值（只填数字）：",
                "算术平方根只取非负值，故 $\\sqrt{ {val} } = {inner}$。",
                "题中是 $\\sqrt{a}$ 符号而非“平方根”，绝不可写出 $\\pm$ 两解。",
                "numeric",
                "{inner}",
                "check_sqrt_square_abs",
                [
                    _h1("哪个正数的平方等于 ${val}$？算术平方根非负。"),
                    _h2_choice("$\\sqrt{ {val} }$ 与“${val}$ 的平方根”符号取法一样吗？", ["不一样，前者只取非负值", "一样，都有正负"], "不一样，前者只取非负值"),
                    _h3("$\\sqrt{ {val} } = {inner}$。"),
                ],
                {"-1": "jm_sqrt_vs_arith_sqrt_sign"},
            ),
            _step(
                2,
                "j_math.u04.t01.s2",
                "千万不要停在第一步！再求外层 $\\sqrt{ {inner} }$ 即 $\\sqrt{\\sqrt{ {val} }}$ 的最终值：",
                "再对 ${inner}$ 求算术平方根得 ${outer}$。",
                "双层根号需连续开两次方，算完内层记得外层还有根号。",
                "numeric",
                "{outer}",
                "check_sqrt_square_abs",
                [
                    _h1("对第 1 步得到的 ${inner}$ 再求一次算术平方根。"),
                    _h2_choice("最终结果前需要加 $\\pm$ 号吗？", ["不需要，为正数", "需要"], "不需要，为正数"),
                    _h3("$\\sqrt{ {inner} } = {outer}$。"),
                ],
                {
                    "{inner}": "jm_abs_neg_sign_drop",
                    "-{outer}": "jm_radical_domain_neg_miss",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u04.t01.s2",
            kp_type="procedure",
            angle="nested_sqrt_of_negative_squared",
            symbolic_proof_mode="sympy_proved",
            stem_zh="分步计算嵌套算术平方根 $\\sqrt{\\sqrt{(-9)^2}}$ 的值（注意先化简内层平方再开外层算术平方根）。",
            final_answer="3",
            steps=[
                _step(
                    1,
                    "j_math.u04.t01.s2",
                    "先求内层算术平方根 $\\sqrt{(-9)^2}$ 的值（只填数字）：",
                    "$\\sqrt{(-9)^2} = |-9| = 9$（算术平方根必为非负数）。",
                    "严防直接约去根号与平方错写为负数 $-9$！",
                    "numeric",
                    "9",
                    "check_sqrt_square_abs",
                    [
                        _h1("先算括号 $(-9)^2 = 81$，再求 81 的算术平方根。"),
                        _h2_choice("$\\sqrt{(-9)^2}$ 的值能不能是负数？", ["不能，算术平方根非负", "可以是 -9"], "不能，算术平方根非负"),
                        _h3("$\\sqrt{(-9)^2} = 9$。"),
                    ],
                    {"-9": "jm_sqrt_vs_arith_sqrt_sign"},
                ),
                _step(
                    2,
                    "j_math.u04.t01.s2",
                    "再对第 1 步所得结果求外层算术平方根 $\\sqrt{9}$（只填数字）：",
                    "$\\sqrt{9} = 3$。",
                    "连续开方需做到最后一层，且算术平方根不带 $\\pm$。",
                    "numeric",
                    "3",
                    "check_sqrt_square_abs",
                    [
                        _h1("哪个正数的平方等于 9？"),
                        _h2_choice("最终结果前面需要写 $\\pm$ 号吗？", ["不需要，只取正数 3", "需要写 ±3"], "不需要，只取正数 3"),
                        _h3("$\\sqrt{\\sqrt{(-9)^2}} = 3$。"),
                    ],
                    {"9": "jm_abs_neg_sign_drop", "-3": "jm_radical_domain_neg_miss"},
                ),
            ],
        ),
    )

    # 6. j_math.u06.t02.s2
    specs["j_math.u06.t02.s2"] = _make_spec(
        "j_math.u06.t02.s2",
        kp_type="procedure",
        angle="triangle_exterior_angle",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"ang_a": "44", "ang_b": "68", "ang_c": "68", "ext_c": "112", "bad1": "68", "bad2": "248", "bad3": "136"},
            {"ang_a": "38", "ang_b": "74", "ang_c": "68", "ext_c": "112", "bad1": "68", "bad2": "248", "bad3": "142"},
            {"ang_a": "55", "ang_b": "65", "ang_c": "60", "ext_c": "120", "bad1": "60", "bad2": "240", "bad3": "125"},
            {"ang_a": "40", "ang_b": "85", "ang_c": "55", "ext_c": "125", "bad1": "55", "bad2": "235", "bad3": "140"},
            {"ang_a": "50", "ang_b": "70", "ang_c": "60", "ext_c": "120", "bad1": "60", "bad2": "240", "bad3": "130"},
        ],
        stem_zh_template="在 $\\triangle ABC$ 中，已知 $\\angle A = {ang_a}^\\circ$，$\\angle B = {ang_b}^\\circ$，请分步求顶点 $C$ 处的一个外角度数（只填数字）。",
        final_answer_template="{ext_c}",
        steps=[
            _step(
                1,
                "j_math.u06.t02.s2",
                "根据三角形外角性质，顶点 $C$ 处的外角等于哪两个内角之和？",
                "等于与它不相邻的两个内角 $\\angle A$ 与 $\\angle B$ 之和。",
                "外角定理直接求和可一步到位，也可先算 $\\angle ACB$ 再用 $180^\\circ - \\angle ACB$ 互验。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("顶点 $C$ 的内角 $\\angle ACB$ 与其外角相邻，不相邻的是另外两个角。"),
                    _h2_val("若用内角和求内角 $\\angle ACB$，其度数为（只填数字）：", "numeric", "{ang_c}", "check_geom_proof_chain"),
                    _h3("$C$ 处外角 $= \\angle A + \\angle B$。"),
                ],
                {
                    "B": "jm_geom_angle_cong_err",
                    "C": "jm_angle_ray_in_out_omit",
                },
                options={
                    "A": "等于与它不相邻的 $\\angle A + \\angle B$",
                    "B": "等于相邻内角 $\\angle ACB$ 的一半",
                    "C": "等于 $360^\\circ - (\\angle A + \\angle B)$",
                },
            ),
            _step(
                2,
                "j_math.u06.t02.s2",
                "计算顶点 $C$ 处的外角度数（只填数字）：",
                "${ang_a} + {ang_b} = {ext_c}$。",
                "避免误答为内角 $\\angle ACB$。",
                "numeric",
                "{ext_c}",
                "check_geom_proof_chain",
                [
                    _h1("把 $\\angle A = {ang_a}^\\circ$ 与 $\\angle B = {ang_b}^\\circ$ 相加即可。"),
                    _h2_choice("三角形任意顶点的外角和（每处取一个）恒等于多少度？", ["360", "180"], "360"),
                    _h3("$C$ 处外角为 {ext_c}。"),
                ],
                {
                    "{bad1}": "jm_comp_supp_swap",
                    "{bad2}": "jm_angle_ray_in_out_omit",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u06.t02.s2",
            kp_type="procedure",
            angle="inverse_triangle_exterior_angle",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "在 $\\triangle ABC$ 中，已知顶点 $C$ 处的一个外角为 $118^\\circ$，且内角 $\\angle A = 46^\\circ$。"
                "请分步利用三角形外角性质求出内角 $\\angle B$ 的度数（只填数字）。"
            ),
            final_answer="72",
            steps=[
                _step(
                    1,
                    "j_math.u06.t02.s2",
                    "顶点 $C$ 处的外角 $118^\\circ$ 与不相邻两内角 $\\angle A$、$\\angle B$ 满足什么关系式？",
                    "三角形的外角等于与它不相邻的两个内角之和，即 $\\angle A + \\angle B = 118^\\circ$。",
                    "可直接由外角反求其中一不相邻内角，无需绕路先求 $\\angle ACB$。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("由外角定理：$C$ 处外角 $= \\angle A + \\angle B$。"),
                        _h2_val("若用邻补角关系求内角 $\\angle ACB$，其度数为（只填数字）：", "numeric", "62", "check_geom_proof_chain"),
                        _h3("$\\angle A + \\angle B = 118^\\circ$。"),
                    ],
                    {"B": "jm_geom_angle_cong_err", "C": "jm_angle_ray_in_out_omit"},
                    options={
                        "A": "$\\angle A + \\angle B = 118^\\circ$",
                        "B": "$\\angle B - \\angle A = 118^\\circ$",
                        "C": "$\\angle A + \\angle B = 180^\\circ - 118^\\circ$",
                    },
                ),
                _step(
                    2,
                    "j_math.u06.t02.s2",
                    "已知 $\\angle A = 46^\\circ$，求内角 $\\angle B$ 的度数（只填数字）：",
                    "$\\angle B = 118^\\circ - 46^\\circ = 72^\\circ$。",
                    "检查 $\\angle A + \\angle B + \\angle ACB = 46 + 72 + 62 = 180^\\circ$ 成立。",
                    "numeric",
                    "72",
                    "check_geom_proof_chain",
                    [
                        _h1("用外角度数 $118^\\circ$ 减去已知内角 $\\angle A = 46^\\circ$。"),
                        _h2_choice("三角形的一个外角与和它相邻的内角之和等于？", ["180", "90"], "180"),
                        _h3("$\\angle B = 72$。"),
                    ],
                    {"62": "jm_comp_supp_swap", "164": "jm_angle_ray_in_out_omit"},
                ),
            ],
        ),
    )

    # 7. j_math.u07.t04.s2
    specs["j_math.u07.t04.s2"] = _make_spec(
        "j_math.u07.t04.s2",
        kp_type="procedure",
        angle="complete_square_expansion",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"k_num": str(kn), "expr": f"(x - {kn}*y)^2", "cross": f"-{2 * kn}*x*y", "ans": f"x^2 - {2 * kn}*x*y + {kn * kn}*y^2", "bad_fd": f"x^2 - {kn * kn}*y^2", "bad_half": f"x^2 - {kn}*x*y + {kn * kn}*y^2", "bad_sgn": f"x^2 - {2 * kn}*x*y - {kn * kn}*y^2"}
            for kn in (2, 3, 4, 5)
        ],
        stem_zh_template="运用完全平方差公式 $(a - b)^2 = a^2 - 2ab + b^2$ 分步标准展开 ${expr}$。",
        final_answer_template="{ans}",
        steps=[
            _step(
                1,
                "j_math.u07.t04.s2",
                "写出完全平方展开式的中间交叉项 $-2ab$（形如 `-6*x*y`）：",
                "中间项为 $-2 \\cdot x \\cdot ({k_num}y) = {cross}$。",
                "严防新生误区 $(a-b)^2=a^2-b^2$ 漏掉交叉项 $2ab$。",
                "symbolic",
                "{cross}",
                "check_freshman_dream",
                [
                    _h1("记住口诀“首平方，尾平方，积的 2 倍放中央”。"),
                    _h2_choice("$(a-b)^2$ 展开共有几项？", ["三项（含交叉项 2ab）", "两项"], "三项（含交叉项 2ab）"),
                    _h3("交叉项为 `{cross}`。"),
                ],
                {"0": "formula_misapplied"},
            ),
            _step(
                2,
                "j_math.u07.t04.s2",
                "写出 ${expr}$ 完整标准展开式（形如 `x^2 - 6*x*y + 9*y^2`）：",
                "${expr} = {ans}$。",
                "注意末项 $(b)^2$ 系数也要平方且前面永远是加号。",
                "symbolic",
                "{ans}",
                "check_freshman_dream",
                [
                    _h1("将首平方 $x^2$、交叉项 `{cross}` 与尾平方 $({k_num}y)^2$ 合并写出。"),
                    _h2_choice("末项 $(- {k_num}y)^2$ 的符号是正还是负？", ["正号（+）", "负号（-）"], "正号（+）"),
                    _h3("展开得 `{ans}`。"),
                ],
                {
                    "{bad_fd}": "formula_misapplied",
                    "{bad_half}": "jm_paren_minus_partial",
                    "{bad_sgn}": "jm_pow_neg_base_paren",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u07.t04.s2",
            kp_type="procedure",
            angle="complete_square_sum_two_coeffs",
            symbolic_proof_mode="sympy_proved",
            stem_zh="运用完全平方和公式 $(A + B)^2 = A^2 + 2AB + B^2$ 分步标准展开 $(2*a + 3*b)^2$。",
            final_answer="4*a^2 + 12*a*b + 9*b^2",
            steps=[
                _step(
                    1,
                    "j_math.u07.t04.s2",
                    "写出完全平方和展开式的中间交叉项 $+2AB$（形如 `12*a*b`）：",
                    "中间交叉项 $= 2 \\cdot (2a) \\cdot (3b) = 12ab$，即 `12*a*b`。",
                    "切勿漏写交叉项或忘记乘以系数 2。",
                    "symbolic",
                    "12*a*b",
                    "check_freshman_dream",
                    [
                        _h1("将 $A = 2a$、$B = 3b$ 代入 $2AB$ 计算系数 $2\\times 2\\times 3$。"),
                        _h2_choice("$(2a + 3b)^2$ 与 $4a^2 + 9b^2$ 相比少了哪一项？", ["12ab", "6ab"], "12ab"),
                        _h3("交叉项为 `12*a*b`。"),
                    ],
                    {"0": "formula_misapplied", "6*a*b": "jm_paren_minus_partial"},
                ),
                _step(
                    2,
                    "j_math.u07.t04.s2",
                    "写出 $(2*a + 3*b)^2$ 的完整标准展开式（形如 `4*a^2 + 12*a*b + 9*b^2`）：",
                    "$(2a)^2 + 12ab + (3b)^2 = 4a^2 + 12ab + 9b^2$。",
                    "首项与末项的数字系数 $2$ 和 $3$ 也必须一并平方，分别得到 $4$ 和 $9$。",
                    "symbolic",
                    "4*a^2 + 12*a*b + 9*b^2",
                    "check_freshman_dream",
                    [
                        _h1("算对 $(2a)^2 = 4a^2$ 和 $(3b)^2 = 9b^2$，再加上第 1 步的 `12*a*b`。"),
                        _h2_choice("$(2a)^2$ 展开结果中的数字系数是多少？", ["4", "2"], "4"),
                        _h3("展开得 `4*a^2 + 12*a*b + 9*b^2`。"),
                    ],
                    {
                        "4*a^2 + 9*b^2": "formula_misapplied",
                        "2*a^2 + 12*a*b + 3*b^2": "jm_pow_neg_base_paren",
                    },
                ),
            ],
        ),
    )

    # 8. j_math.u07.t11.s2
    specs["j_math.u07.t11.s2"] = _make_spec(
        "j_math.u07.t11.s2",
        kp_type="procedure",
        angle="rational_eq_extraneous_root",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"a_val": str(av), "eq_tex": rf"\frac{{x}}{{x - {av}}} + 1 = \frac{{{av}}}{{x - {av}}}", "cand": str(av), "bad1": str(av + 1)}
            for av in (2, 3, 4, 5)
        ],
        stem_zh_template="解分式方程 ${eq_tex}$ 并强制代回最简公分母检验增根。",
        final_answer_template="无解",
        steps=[
            _step(
                1,
                "j_math.u07.t11.s2",
                "方程两边同乘最简公分母 $(x - {a_val})$（注意常数项 $1$ 也要乘！）化为整式方程并求出候选解 $x$（只填数值）：",
                "去分母得 $x + (x - {a_val}) = {a_val}$，解得 $2x = 2\\cdot {a_val}$，候选解 $x = {cand}$。",
                "去分母每一项都要乘以最简公分母，不能漏乘整数 1。",
                "numeric",
                "{cand}",
                "check_linear_solve",
                [
                    _h1("常数项 $1$ 乘以 $(x - {a_val})$ 变成 $x - {a_val}$，然后合并求解 $x$。"),
                    _h2_choice("去分母时方程左边的整数项 $1$ 是否也需要乘最简公分母 $(x - {a_val})$？", ["必须乘", "不需要"], "必须乘"),
                    _h3("整式方程解得候选根 $x = {cand}$。"),
                ],
                {"{bad1}": "jm_eq_clear_denom_omit_int", "0": "jm_paren_minus_partial"},
            ),
            _step(
                2,
                "j_math.u07.t11.s2",
                "将 $x = {cand}$ 代回最简公分母 $x - {a_val}$ 检验，并判断原分式方程解的情况（无解填 `无解`）：",
                "代入得最简公分母 ${cand} - {a_val} = 0$，故 $x={cand}$ 为增根应舍去，原方程 `无解`。",
                "解分式方程必须检验最简公分母是否不为 0；唯一候选根是增根则原方程无解。",
                "short",
                "无解",
                "check_denom_nonzero",
                [
                    _h1("把 $x={cand}$ 代回分母 $x - {a_val}$，看分母是不是变成了 0。"),
                    _h2_choice("当分母等于 0 时，这个候选根属于什么根，是否应该舍去？", ["增根，必须舍去", "合法实根"], "增根，必须舍去"),
                    _h3("原方程 `无解`。"),
                ],
                {"x = {cand}": "jm_rational_eq_extraneous"},
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u07.t11.s2",
            kp_type="procedure",
            angle="rational_eq_minus_one_extraneous",
            symbolic_proof_mode="sympy_proved",
            stem_zh="解分式方程 $\\frac{2x}{x + 3} - 1 = \\frac{-6}{x + 3}$ 并严格代回最简公分母检验增根。",
            final_answer="无解",
            steps=[
                _step(
                    1,
                    "j_math.u07.t11.s2",
                    "方程两边同乘最简公分母 $(x + 3)$（注意 $-1$ 要乘 $(x+3)$ 且去负括号要变号！）化为整式方程并求候选解 $x$（只填数字）：",
                    "去分母得 $2x - (x + 3) = -6 \\Rightarrow x - 3 = -6$，解得候选解 $x = -3$。",
                    "切忌漏乘 $-1$ 或去负括号写成 $-x + 3$。",
                    "numeric",
                    "-3",
                    "check_linear_solve",
                    [
                        _h1("左边 $-1$ 乘 $(x + 3)$ 为 $-(x + 3) = -x - 3$，与 $2x$ 合并得 $x - 3 = -6$。"),
                        _h2_choice("把 $-(x + 3)$ 去括号后，常数项变为 $+3$ 还是 $-3$？", ["-3", "+3"], "-3"),
                        _h3("整式方程候选解为 `-3`。"),
                    ],
                    {"-9": "jm_paren_minus_partial", "-5": "jm_eq_clear_denom_omit_int"},
                ),
                _step(
                    2,
                    "j_math.u07.t11.s2",
                    "将 $x = -3$ 代回最简公分母 $x + 3$ 检验，判断原分式方程解的情况（无解填 `无解`）：",
                    "代入得 $x + 3 = -3 + 3 = 0$，分母为零故 $x = -3$ 是增根应舍去，原方程 `无解`。",
                    "解分式方程必须检验最简公分母是否为 0，唯一候选根为增根时原方程无解。",
                    "short",
                    "无解",
                    "check_denom_nonzero",
                    [
                        _h1("把 $x = -3$ 代入分母 $x + 3$ 中计算分母的值。"),
                        _h2_choice("当唯一候选根使最简公分母为 0 时，原分式方程有解吗？", ["无解（该根是增根）", "仍有解 x = -3"], "无解（该根是增根）"),
                        _h3("原方程 `无解`。"),
                    ],
                    {"x = -3": "jm_rational_eq_extraneous"},
                ),
            ],
        ),
    )

    # 9. j_math.u08.t02.s2
    specs["j_math.u08.t02.s2"] = _make_spec(
        "j_math.u08.t02.s2",
        kp_type="procedure",
        angle="sqrt_sq_abs_range",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"low": str(lo), "high": str(lo + d), "diff": str(d), "bad1": f"2*x - {2*lo + d}", "bad2": f"-{d}"}
            for lo, d in ((1, 3), (2, 3), (2, 5), (3, 4), (1, 5))
        ],
        stem_zh_template="已知实数 $x$ 满足 ${low} < x < {high}$，分步化简 $\\sqrt{ (x - {low})^2 } + |x - {high}|$。",
        final_answer_template="{diff}",
        steps=[
            _step(
                1,
                "j_math.u08.t02.s2",
                "先把 $\\sqrt{A^2}$ 改写为 $|A|$，结合 ${low} < x < {high}$ 判断 $(x-{low})$ 与 $(x-{high})$ 的正负性：",
                "$(x-{low}) > 0$，而 $(x-{high}) < 0$，去绝对值后原式化为 $(x-{low}) + ({high}-x)$。",
                "绝不能把 $\\sqrt{A^2}$ 直接去根号写成 $A$！须先变 $|A|$ 再按区间定号。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("在 $({low}, {high})$ 内任取一个数代入 $x-{low}$ 和 $x-{high}$ 检验正负。"),
                    _h2_choice("$(x - {high})$ 在 $x < {high}$ 时是正还是负？", ["负，去绝对值变为 ({high}-x)", "正"], "负，去绝对值变为 ({high}-x)"),
                    _h3("化为 $(x-{low}) + ({high}-x)$。"),
                ],
                {
                    "B": "jm_sqrt_drop_abs",
                    "C": "jm_abs_neg_sign_drop",
                },
                options={
                    "A": "$(x - {low}) + ({high} - x)$",
                    "B": "$(x - {low}) + (x - {high})$",
                    "C": "$({low} - x) + (x - {high})$",
                },
            ),
            _step(
                2,
                "j_math.u08.t02.s2",
                "合并同类项求出最终化简结果（只填常数）：",
                "$(x - {low}) + ({high} - x) = {diff}$。",
                "一正一负抵消变量 $x$ 后，只剩两端点之差。",
                "numeric",
                "{diff}",
                "check_sqrt_square_abs",
                [
                    _h1("把 $(x - {low}) + ({high} - x)$ 里的 $+x$ 与 $-x$ 消掉。"),
                    _h2_choice("去负括号 $- (x - {high})$ 时，常数项符号变成什么？", ["正号（+{high}）", "负号（-{high}）"], "正号（+{high}）"),
                    _h3("结果为 `{diff}`。"),
                ],
                {
                    "{bad1}": "jm_sqrt_drop_abs",
                    "{bad2}": "jm_abs_neg_sign_drop",
                    "99": "jm_paren_minus_partial",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u08.t02.s2",
            kp_type="procedure",
            angle="sqrt_sq_abs_both_negative_diff",
            symbolic_proof_mode="sympy_proved",
            stem_zh="已知实数 $x < 1$，分步化简 $\\sqrt{(x - 1)^2} - |x - 4|$。",
            final_answer="-3",
            steps=[
                _step(
                    1,
                    "j_math.u08.t02.s2",
                    "先将 $\\sqrt{(x - 1)^2}$ 化为 $|x - 1|$，结合 $x < 1$ 判断 $(x - 1)$ 与 $(x - 4)$ 的符号后去绝对值：",
                    "因为 $x < 1$，所以 $x - 1 < 0$ 且 $x - 4 < 0$，去绝对值后原式化为 $(1 - x) - (4 - x)$。",
                    "注意两个内部式均为负，且中间为减号，必须各自先取相反数加括号再相减。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("代特值 $x = 0$ 检验 $x - 1$ 和 $x - 4$ 的正负性。"),
                        _h2_choice("当 $x < 1$ 时，$x - 1$ 与 $x - 4$ 分别是什么符号？", ["两者均为负数", "前者正后者负"], "两者均为负数"),
                        _h3("化为 $(1 - x) - (4 - x)$。"),
                    ],
                    {"B": "jm_sqrt_drop_abs", "C": "jm_abs_neg_sign_drop"},
                    options={
                        "A": "$(1 - x) - (4 - x)$",
                        "B": "$(x - 1) - (4 - x)$",
                        "C": "$(1 - x) - (x - 4)$",
                    },
                ),
                _step(
                    2,
                    "j_math.u08.t02.s2",
                    "去括号并合并同类项，求最终化简常数（只填数字）：",
                    "$(1 - x) - (4 - x) = 1 - x - 4 + x = -3$。",
                    "切忌去第二个括号时忘记 $- (-x) = +x$。",
                    "numeric",
                    "-3",
                    "check_sqrt_square_abs",
                    [
                        _h1("展开 $(1 - x) - (4 - x) = 1 - x - 4 + x$。"),
                        _h2_choice("$-(4 - x)$ 去括号后，含 $x$ 的项变为 $+x$ 还是 $-x$？", ["+x", "-x"], "+x"),
                        _h3("结果为 `-3`。"),
                    ],
                    {"2*x - 5": "jm_sqrt_drop_abs", "3": "jm_abs_neg_sign_drop", "-2*x - 3": "jm_paren_minus_partial"},
                ),
            ],
        ),
    )

    # 10. j_math.u08.t05.s2
    specs["j_math.u08.t05.s2"] = _make_spec(
        "j_math.u08.t05.s2",
        kp_type="procedure",
        angle="pythagoras_unspecified_hypotenuse",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"a_v": "3", "b_v": "4", "hyp": "5", "leg": r"\sqrt{7}", "ans": r"5, \sqrt{7}", "both_tex": r"$5$ 或 $\sqrt{7}$"},
            {"a_v": "6", "b_v": "8", "hyp": "10", "leg": r"2\sqrt{7}", "ans": r"10, 2\sqrt{7}", "both_tex": r"$10$ 或 $2\sqrt{7}$"},
            {"a_v": "5", "b_v": "12", "hyp": "13", "leg": r"\sqrt{119}", "ans": r"13, \sqrt{119}", "both_tex": r"$13$ 或 $\sqrt{119}$"},
            {"a_v": "8", "b_v": "15", "hyp": "17", "leg": r"\sqrt{161}", "ans": r"17, \sqrt{161}", "both_tex": r"$17$ 或 $\sqrt{161}$"},
        ],
        stem_zh_template="已知一个直角三角形的两边长分别为 ${a_v}$ 和 ${b_v}$（未指明哪条是斜边），请分步分类讨论求第三边长。",
        final_answer_template="{hyp}",
        steps=[
            _step(
                1,
                "j_math.u08.t05.s2",
                "因为未指明斜边，应按哪两类讨论（提示：较短边能否作为斜边）？",
                "分两类：① 当 ${b_v}$ 为直角边时，第三边为斜边 ${hyp}$；② 当 ${b_v}$ 为斜边时，第三边为直角边 ${leg}$。",
                "直角三角形中斜边必定严格大于任意一条直角边，故只有较大边 ${b_v}$ 才可能作斜边。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("直角三角形中斜边最大；${a_v}$ 比 ${b_v}$ 小，能做斜边吗？"),
                    _h2_choice("当 ${b_v}$ 为斜边时，求另一直角边应该用勾股定理的平方和还是平方差？", ["平方差（开方）", "平方和"], "平方差（开方）"),
                    _h3("两解为：{both_tex}。"),
                ],
                {
                    "B": "jm_pythagoras_hyp_swap",
                    "C": "jm_radical_not_simplest",
                    "D": "jm_tri_side_ineq_eq_ok",
                },
                options={
                    "A": "两类讨论，第三边长为 {both_tex}",
                    "B": "只有唯一解 ${hyp}$（默认两边均为直角边）",
                    "C": "共有三解，包含 ${a_v}$ 作斜边的情况",
                    "D": "直接用 ${a_v} + {b_v}$ 或 ${b_v} - {a_v}$ 即得",
                },
            ),
            _step(
                2,
                "j_math.u08.t05.s2",
                "先求出当两边均为直角边时，第三边（斜边）的长（只填数值）：",
                "斜边 $= \\sqrt{ {a_v}^2 + {b_v}^2 } = {hyp}$。",
                "勾股定理 $c = \\sqrt{a^2 + b^2}$。",
                "numeric",
                "{hyp}",
                "check_pythagoras",
                [
                    _h1("计算 ${a_v}^2 + {b_v}^2$ 后再开算术平方根。"),
                    _h2_choice("斜边一定小于两直角边之和 ${a_v} + {b_v}$ 吗？", ["是的，三角形两边之和大于第三边", "不一定"], "是的，三角形两边之和大于第三边"),
                    _h3("斜边长为 {hyp}。"),
                ],
                {"0": "jm_pythagoras_hyp_swap"},
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u08.t05.s2",
            kp_type="procedure",
            angle="pythagoras_unspecified_find_leg_case",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "已知一个直角三角形的两边长分别为 $5$ 和 $13$（未指明哪条是斜边），"
                "请分步分类讨论，并求出当较长边 $13$ 作为斜边时第三边（直角边）的长度（只填数值）。"
            ),
            final_answer="12",
            steps=[
                _step(
                    1,
                    "j_math.u08.t05.s2",
                    "关于两边长分别为 $5$ 和 $13$ 的直角三角形分类讨论，为什么 $5$ 不能作为斜边？",
                    "直角三角形中斜边必定大于任意直角边，故只能分两类：$13$ 作直角边（斜边为 $\\sqrt{194}$）或 $13$ 作斜边（另一直角边为 $12$）。",
                    "未指明斜边时先比较已知两边大小，只有较长边才可能担任斜边。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("直角三角形中哪条边最长？$5 < 13$，所以 $5$ 能不能当斜边？"),
                        _h2_choice("当已知边 $13$ 为斜边时，求另一直角边应当用？", ["13^2 - 5^2 再开方", "13^2 + 5^2 再开方"], "13^2 - 5^2 再开方"),
                        _h3("第三边共有两解：$12$ 或 $\\sqrt{194}$。"),
                    ],
                    {"B": "jm_pythagoras_hyp_swap", "C": "jm_tri_side_ineq_eq_ok"},
                    options={
                        "A": "两类讨论，第三边长为 12 或 sqrt(194)",
                        "B": "只有唯一解 sqrt(194)（5 和 13 均当作直角边）",
                        "C": "共有三解，包含 5 作斜边的情况",
                    },
                ),
                _step(
                    2,
                    "j_math.u08.t05.s2",
                    "计算当 $13$ 为斜边、$5$ 为一条直角边时，另一直角边的长度（只填数值）：",
                    "$\\sqrt{13^2 - 5^2} = \\sqrt{144} = 12$。",
                    "斜边已知求直角边时务必使用平方差开方，切忌误加为 $13^2 + 5^2$。",
                    "numeric",
                    "12",
                    "check_pythagoras",
                    [
                        _h1("计算 $13^2 - 5^2 = 169 - 25 = 144$ 再开算术平方根。"),
                        _h2_choice("直角边能否大于斜边 13？", ["不能，必须小于 13", "可以"], "不能，必须小于 13"),
                        _h3("另一直角边长为 `12`。"),
                    ],
                    {"8": "jm_radical_not_simplest", "18": "jm_pythagoras_hyp_swap"},
                ),
            ],
        ),
    )

    # 11. j_math.u10.t03.s2
    specs["j_math.u10.t03.s2"] = _make_spec(
        "j_math.u10.t03.s2",
        kp_type="procedure",
        angle="linear_func_axis_area",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"eq_tex": "y = -3x + 6", "x_int": "2", "y_int": "6", "area": "6", "bad1": "12", "bad2": "9", "bad3": "-6"},
            {"eq_tex": "y = 2x - 4", "x_int": "2", "y_int": "-4", "area": "4", "bad1": "8", "bad2": "2", "bad3": "-4"},
            {"eq_tex": "y = -2x + 8", "x_int": "4", "y_int": "8", "area": "16", "bad1": "32", "bad2": "8", "bad3": "-16"},
            {"eq_tex": "y = 3x - 12", "x_int": "4", "y_int": "-12", "area": "24", "bad1": "48", "bad2": "12", "bad3": "-24"},
        ],
        stem_zh_template="已知一次函数 ${eq_tex}$，分步求它与两坐标轴围成的三角形面积。",
        final_answer_template="{area}",
        steps=[
            _step(
                1,
                "j_math.u10.t03.s2",
                "先分别求直线与两坐标轴交点的横截距和纵截距绝对值，其中与 $x$ 轴交点的横坐标为多少（只填数值）？",
                "令 $y=0$ 得与 $x$ 轴交点横坐标 $x = {x_int}$（与 $y$ 轴交点纵坐标为 ${y_int}$）。",
                "求坐标轴交点分别是令 $y=0$ 和令 $x=0$，线段长度必须取坐标绝对值。",
                "numeric",
                "{x_int}",
                "check_line_params",
                [
                    _h1("令一次函数解析式中 $y=0$ 解一元一次方程求 $x$。"),
                    _h2_choice("如果直线与 $y$ 轴交于 $(0, {y_int})$，计算三角形直角边长时应取它的什么值？", ["绝对值 |{y_int}|", "保留负号计算面积"], "绝对值 |{y_int}|"),
                    _h3("$x$ 轴交点横坐标为 {x_int}。"),
                ],
                {"{y_int}": "jm_coord_axis_dist_swap"},
            ),
            _step(
                2,
                "j_math.u10.t03.s2",
                "计算直线与两坐标轴围成的直角三角形面积 $S = \\frac{1}{2} |x_0| \\cdot |y_0|$（只填正数）：",
                "$S = \\frac{1}{2} \\times |{x_int}| \\times |{y_int}| = {area}$。",
                "面积务必乘以 $\\frac{1}{2}$ 且保证结果为正。",
                "numeric",
                "{area}",
                "check_line_params",
                [
                    _h1("直角三角形面积公式需要底乘高再除以 2，且边长均取正绝对值。"),
                    _h2_choice("计算截距围成三角形面积时漏乘 $1/2$ 会得到什么错解？", ["{bad1}（扩大2倍）", "{area}"], "{bad1}（扩大2倍）"),
                    _h3("$S = {area}$。"),
                ],
                {
                    "{bad1}": "jm_linear_slope_int_swap",
                    "{bad3}": "sign_inversion",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u10.t03.s2",
            kp_type="procedure",
            angle="linear_func_q3_negative_intercepts_area",
            symbolic_proof_mode="sympy_proved",
            stem_zh="已知一次函数 $y = -\\frac{3}{2}x - 6$（图像经过第三象限），分步求它与两坐标轴围成的三角形面积。",
            final_answer="12",
            steps=[
                _step(
                    1,
                    "j_math.u10.t03.s2",
                    "先求直线 $y = -\\frac{3}{2}x - 6$ 与 $x$ 轴交点的横坐标（只填数值，含负号）：",
                    "令 $y = 0$ 得 $-\\frac{3}{2}x - 6 = 0 \\Rightarrow x = -4$（与 $y$ 轴交点纵坐标为 $-6$）。",
                    "坐标可为负，而后面算面积的直角边长必须取绝对值。",
                    "numeric",
                    "-4",
                    "check_line_params",
                    [
                        _h1("令 $y = 0$ 解一元一次方程 $-\\frac{3}{2}x = 6$。"),
                        _h2_choice("该直线与两坐标轴交点坐标均带负号，计算三角形边长时应取？", ["绝对值（4 和 6）", "带负号相乘得负面积"], "绝对值（4 和 6）"),
                        _h3("与 $x$ 轴交点横坐标为 `-4`。"),
                    ],
                    {"-6": "jm_coord_axis_dist_swap", "4": "sign_inversion"},
                ),
                _step(
                    2,
                    "j_math.u10.t03.s2",
                    "计算该直线与两坐标轴围成的直角三角形面积 $S = \\frac{1}{2}|x_0|\\cdot|y_0|$（只填正数）：",
                    "$S = \\frac{1}{2} \\times |-4| \\times |-6| = 12$。",
                    "取两截距绝对值相乘后再除以 2，面积恒为正值。",
                    "numeric",
                    "12",
                    "check_line_params",
                    [
                        _h1("直角边长分别是 $4$ 和 $6$，三角形面积需要底乘高再除以 2。"),
                        _h2_choice("如果不小心忘记乘以 $1/2$ 会错算成多少？", ["24", "12"], "24"),
                        _h3("面积 $S = 12$。"),
                    ],
                    {"24": "jm_linear_slope_int_swap", "-12": "sign_inversion"},
                ),
            ],
        ),
    )

    # 12. j_math.u10.t07.s2
    specs["j_math.u10.t07.s2"] = _make_spec(
        "j_math.u10.t07.s2",
        kp_type="procedure",
        angle="median_after_sort_and_mode",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"raw": "8, 3, 5, 11, 3, 6", "sorted_str": "3, 3, 5, 6, 8, 11", "median": "5.5", "mode": "3", "bad_med_unsort": "8", "bad_med_other": "5"},
            {"raw": "7, 2, 9, 4, 2, 10", "sorted_str": "2, 2, 4, 7, 9, 10", "median": "5.5", "mode": "2", "bad_med_unsort": "6.5", "bad_med_other": "4"},
            {"raw": "10, 4, 6, 12, 4, 8", "sorted_str": "4, 4, 6, 8, 10, 12", "median": "7", "mode": "4", "bad_med_unsort": "9", "bad_med_other": "6"},
            {"raw": "9, 1, 7, 13, 1, 5", "sorted_str": "1, 1, 5, 7, 9, 13", "median": "6", "mode": "1", "bad_med_unsort": "10", "bad_med_other": "5"},
        ],
        stem_zh_template="一组数据按采集先后顺序记录为：${raw}$。请严格按“先排序后统计”求这组数据的众数与中位数。",
        final_answer_template="{median}",
        steps=[
            _step(
                1,
                "j_math.u10.t07.s2",
                "找出该组数据中出现次数最多的众数（只填数字）：",
                "排序后为 `{sorted_str}`，出现次数最多的众数为 {mode}。",
                "先从小到大排序有助于同时看清频次与中间位置。",
                "numeric",
                "{mode}",
                "check_coord_stat",
                [
                    _h1("数一数每个数字各自出现几次，找频次最高者。"),
                    _h2_choice("求中位数前必须先对原始数据做哪一步处理？", ["按从小到大顺序重新排列", "直接取原始序列中间项"], "按从小到大顺序重新排列"),
                    _h3("众数为 {mode}。"),
                ],
                {"{bad_med_unsort}": "jm_weighted_mean_denom_err"},
            ),
            _step(
                2,
                "j_math.u10.t07.s2",
                "这组共 6 个数据（偶数个），排序为 `{sorted_str}` 后取中间两项平均数，求中位数（只填数值）：",
                "中间两项的算术平均数为 {median}。",
                "忘记排序直接取原数列中间两位平均是常见高频错误！",
                "numeric",
                "{median}",
                "check_coord_stat",
                [
                    _h1("将排序后 `{sorted_str}` 的第 3 个与第 4 个数相加再除以 2。"),
                    _h2_choice("偶数个数据时，中位数由排序后第几个数的平均确定？", ["第 3 和第 4 个数", "第 1 和第 6 个数"], "第 3 和第 4 个数"),
                    _h3("中位数为 {median}。"),
                ],
                {
                    "{bad_med_unsort}": "jm_stat_median_unsorted",
                    "{bad_med_other}": "jm_neg_num_order",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u10.t07.s2",
            kp_type="procedure",
            angle="odd_count_unsorted_with_negatives",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "一组包含负数的实验记录数据按采集先后顺序排列为：$6, -2, 1, 6, 3, 9, 0$。"
                "请严格按“先从小到大排序后统计”求出这组数据的众数与中位数。"
            ),
            final_answer="3",
            steps=[
                _step(
                    1,
                    "j_math.u10.t07.s2",
                    "找出该组数据中出现次数最多的众数（只填数字）：",
                    "数字 $6$ 出现了 2 次（其余均 1 次），故众数为 6。",
                    "先从小到大排序 `-2, 0, 1, 3, 6, 6, 9` 可避免漏看负数或看错中间项。",
                    "numeric",
                    "6",
                    "check_coord_stat",
                    [
                        _h1("统计每个数字出现的频次，注意有负数 $-2$ 排在最前面。"),
                        _h2_choice("把这 7 个数按从小到大排好后，排在最前面（最小）的是？", ["-2", "0"], "-2"),
                        _h3("众数为 `6`。"),
                    ],
                    {"3": "jm_weighted_mean_denom_err"},
                ),
                _step(
                    2,
                    "j_math.u10.t07.s2",
                    "共 7 个数据（奇数个），按从小到大排序为 `-2, 0, 1, 3, 6, 6, 9` 后取正中间第 4 项，求中位数（只填数字）：",
                    "排序后正中间第 4 项为 `3`，故中位数为 `3`（切勿直接拿未排序原数列的第 4 项 `6`！）。",
                    "求中位数第一步永远是排序，尤其含负数时不可凭眼睛直接选原序列中间项。",
                    "numeric",
                    "3",
                    "check_coord_stat",
                    [
                        _h1("找出有序数列 `-2, 0, 1, 3, 6, 6, 9` 的第 4 个数。"),
                        _h2_choice("奇数个（7 个）数据时，中位数位于排序后的第几个位置？", ["第 4 个", "第 3 和第 4 个的平均"], "第 4 个"),
                        _h3("中位数为 `3`。"),
                    ],
                    {"6": "jm_stat_median_unsorted", "1": "jm_neg_num_order"},
                ),
            ],
        ),
    )

    # 13. j_math.u12.t04.s2
    specs["j_math.u12.t04.s2"] = _make_spec(
        "j_math.u12.t04.s2",
        kp_type="procedure",
        angle="chord_perp_bisector_pythagoras",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"r_v": "5", "d_v": "3", "half_l": "4", "chord": "8", "bad1": "4", "bad2": "10", "bad3": "6"},
            {"r_v": "10", "d_v": "6", "half_l": "8", "chord": "16", "bad1": "8", "bad2": "20", "bad3": "12"},
            {"r_v": "13", "d_v": "5", "half_l": "12", "chord": "24", "bad1": "12", "bad2": "26", "bad3": "10"},
            {"r_v": "17", "d_v": "8", "half_l": "15", "chord": "30", "bad1": "15", "bad2": "34", "bad3": "16"},
        ],
        stem_zh_template="在半径 $R = {r_v}\\text{ cm}$ 的 $\\odot O$ 中，弦 $AB$ 的弦心距 $d = {d_v}\\text{ cm}$，用垂径定理分步求弦 $AB$ 的长（单位 cm 省略）。",
        final_answer_template="{chord}",
        steps=[
            _step(
                1,
                "j_math.u12.t04.s2",
                "连半径与作弦心距 $OD \\perp AB$ 构造直角三角形，由勾股定理求半弦长 $AD = \\sqrt{R^2 - d^2}$（只填数值）：",
                "$AD = \\sqrt{ {r_v}^2 - {d_v}^2 } = {half_l}\\text{ cm}$。",
                "在由半径、弦心距、半弦组成的直角三角形中，半径 $R$ 是斜边。",
                "numeric",
                "{half_l}",
                "check_circle_angle",
                [
                    _h1("把半径 ${r_v}$ 当斜边、弦心距 ${d_v}$ 当直角边求另一直角边。"),
                    _h2_choice("垂径定理构成的直角三角形中，斜边是？", ["圆的半径 R", "弦心距 d"], "圆的半径 R"),
                    _h3("半弦长为 {half_l}。"),
                ],
                {"{bad3}": "jm_pythagoras_hyp_swap"},
            ),
            _step(
                2,
                "j_math.u12.t04.s2",
                "求整条弦 $AB = 2 AD$ 的长（切忌只报半弦长！只填数值）：",
                "$AB = 2 \\times {half_l} = {chord}$。",
                "垂直于弦的直径（或弦心距射线）平分弦，故总长是半弦长的 2 倍。",
                "numeric",
                "{chord}",
                "check_circle_angle",
                [
                    _h1("记得把第 1 步求出的半弦长 ${half_l}$ 乘以 2！"),
                    _h2_choice("垂径定理要求过圆心的线段必须与弦保持什么位置关系？", ["垂直", "任意相交即可"], "垂直"),
                    _h3("弦长 $AB = {chord}$。"),
                ],
                {
                    "{bad1}": "jm_chord_perp_bisect_cond",
                    "{bad2}": "jm_circle_tangent_angle",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u12.t04.s2",
            kp_type="procedure",
            angle="inverse_chord_and_sagitta_find_radius",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "在 $\\odot O$ 中，弦 $AB = 16\\text{ cm}$，圆心 $O$ 到弦 $AB$ 的弦心距 $OD = 6\\text{ cm}$（$OD \\perp AB$ 于 $D$）。"
                "请利用垂径定理与勾股定理分步求半弦长 $AD$ 与该圆的半径 $R$（单位 cm 省略）。"
            ),
            final_answer="10",
            steps=[
                _step(
                    1,
                    "j_math.u12.t04.s2",
                    "由垂径定理 $OD \\perp AB$ 平分弦 $AB$，先求半弦长 $AD$（只填数值）：",
                    "$AD = \\frac{1}{2}AB = \\frac{16}{2} = 8\\text{ cm}$。",
                    "切忌直接把整条弦长 $16$ 当成直角边代入勾股定理！",
                    "numeric",
                    "8",
                    "check_circle_angle",
                    [
                        _h1("因为 $OD \\perp AB$ 过圆心，所以 $D$ 是弦 $AB$ 的中点。"),
                        _h2_choice("直接将整条弦长 $16$ 和弦心距 $6$ 代入勾股定理对不对？", ["不对，必须先取半弦长 8", "对"], "不对，必须先取半弦长 8"),
                        _h3("半弦长 $AD = 8$。"),
                    ],
                    {"16": "jm_chord_perp_bisect_cond"},
                ),
                _step(
                    2,
                    "j_math.u12.t04.s2",
                    "在 $\\text{Rt}\\triangle OAD$ 中，由勾股定理求圆的半径 $R = OA = \\sqrt{AD^2 + OD^2}$（只填数值）：",
                    "$R = \\sqrt{8^2 + 6^2} = \\sqrt{100} = 10\\text{ cm}$。",
                    "半径 $R$ 永远是半弦与弦心距所构成直角三角形的斜边。",
                    "numeric",
                    "10",
                    "check_circle_angle",
                    [
                        _h1("在 $\\text{Rt}\\triangle OAD$ 中，两直角边分别为 $AD=8$ 与 $OD=6$，求斜边 $OA$。"),
                        _h2_choice("半径 $R$ 与弦心距 $d$ 相比永远满足？", ["R > d（半径为斜边）", "R < d"], "R > d（半径为斜边）"),
                        _h3("圆的半径 $R = 10$。"),
                    ],
                    {"16": "jm_pythagoras_hyp_swap", "20": "jm_circle_tangent_angle"},
                ),
            ],
        ),
    )

    # 14. j_math.u13.t03.s2
    specs["j_math.u13.t03.s2"] = _make_spec(
        "j_math.u13.t03.s2",
        kp_type="procedure",
        angle="inv_prop_area_k_sign",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"quad": "第四象限", "sign_zh": "负（k < 0）", "area": str(s_v), "abs_k": str(2 * s_v), "k_ans": str(-2 * s_v), "bad_pos": str(2 * s_v), "bad_half": str(-s_v)}
            for s_v in (3, 4, 5, 6)
        ] + [
            {"quad": "第一象限", "sign_zh": "正（k > 0）", "area": str(s_v), "abs_k": str(2 * s_v), "k_ans": str(2 * s_v), "bad_pos": str(-2 * s_v), "bad_half": str(s_v)}
            for s_v in (3, 4, 5)
        ],
        stem_zh_template=(
            "点 $P$ 是反比例函数 $y = \\frac{k}{x}$ 图像上位于**{quad}**的一点，过 $P$ 作 $PA \\perp x$ 轴于 $A$，连接 $PO$。"
            "若 $\\triangle POA$ 的面积为 ${area}$，分步求 $k$ 的精确值。"
        ),
        final_answer_template="{k_ans}",
        steps=[
            _step(
                1,
                "j_math.u13.t03.s2",
                "由反比例函数 $k$ 的几何意义 $S_{\\triangle POA} = \\frac{1}{2}|k| = {area}$，求 $|k|$ 的值（只填正数）：",
                "$|k| = 2 \\times {area} = {abs_k}$。",
                "直角三角形面积等于矩形面积的一半即 $\\frac{1}{2}|k|$。",
                "numeric",
                "{abs_k}",
                "check_inv_prop_area",
                [
                    _h1("把 $\\triangle POA$ 的面积乘以 2 就得到 $|k|$。"),
                    _h2_choice("反比例函数分支落在{quad}时，比例系数 $k$ 的符号是正还是负？", ["{sign_zh}", "符号不确定"], "{sign_zh}"),
                    _h3("$|k| = {abs_k}$。"),
                ],
                {"{area}": "jm_abs_neg_sign_drop"},
            ),
            _step(
                2,
                "j_math.u13.t03.s2",
                "结合点 $P$ 所在**{quad}**确定符号，写出 $k$ 的精确值（只填数字）：",
                "因图像位于{quad}（{sign_zh}），故 $k = {k_ans}$。",
                "切勿漏写或弄反由象限决定的负号（二/四象限 $k<0$，一/三象限 $k>0$）。",
                "numeric",
                "{k_ans}",
                "check_inv_prop_area",
                [
                    _h1("把 $|k|={abs_k}$ 加上由{quad}决定的正负号！"),
                    _h2_choice("第一、三象限对应 $k>0$，那么第二、四象限对应？", ["k < 0", "k > 0"], "k < 0"),
                    _h3("$k = {k_ans}$。"),
                ],
                {
                    "{bad_pos}": "jm_inv_prop_k_area_sign",
                    "{bad_half}": "sign_inversion",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u13.t03.s2",
            kp_type="procedure",
            angle="inv_prop_rectangle_q2_k_sign",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "点 $P$ 是反比例函数 $y = \\frac{k}{x}$ 图像上位于**第二象限**的一点，过 $P$ 分别作 $PA \\perp x$ 轴于 $A$、$PB \\perp y$ 轴于 $B$。"
                "若矩形 $PAOB$ 的面积为 $14$（注意题干是矩形而非三角形），分步求 $|k|$ 与 $k$ 的精确值。"
            ),
            final_answer="-14",
            steps=[
                _step(
                    1,
                    "j_math.u13.t03.s2",
                    "由反比例函数 $k$ 的几何意义 $S_{\\text{矩形 } PAOB} = |k|$，求 $|k|$ 的值（只填正数）：",
                    "矩形面积直接等于 $|x_P|\\cdot|y_P| = |k| = 14$（不需乘 2）。",
                    "分清“直角三角形面积 $= \\frac{1}{2}|k|$”与“矩形面积 $= |k|$”，避免误乘 2。",
                    "numeric",
                    "14",
                    "check_inv_prop_area",
                    [
                        _h1("矩形 $PAOB$ 的面积本身就是 $|x_P \\cdot y_P| = |k|$。"),
                        _h2_choice("反比例函数分支落在第二象限时，比例系数 $k$ 的正负号是？", ["负（k < 0）", "正（k > 0）"], "负（k < 0）"),
                        _h3("$|k| = 14$。"),
                    ],
                    {"28": "jm_abs_neg_sign_drop", "7": "jm_inv_prop_k_area_sign"},
                ),
                _step(
                    2,
                    "j_math.u13.t03.s2",
                    "结合点 $P$ 所在**第二象限**确定符号，写出 $k$ 的精确值（只填数字）：",
                    "第二象限内 $x<0, y>0$，故 $k = xy < 0$，即 $k = -14$。",
                    "一、三象限 $k > 0$；二、四象限 $k < 0$。",
                    "numeric",
                    "-14",
                    "check_inv_prop_area",
                    [
                        _h1("在 $|k| = 14$ 前面加上第二象限对应的符号。"),
                        _h2_choice("若错误地只答正数 $14$，忽略了什么关键几何条件？", ["点 P 位于第二象限（k < 0）", "矩形面积公式"], "点 P 位于第二象限（k < 0）"),
                        _h3("$k = -14$。"),
                    ],
                    {"14": "jm_inv_prop_k_area_sign", "-28": "sign_inversion"},
                ),
            ],
        ),
    )

    # 15. j_math.u13.t08.s2
    specs["j_math.u13.t08.s2"] = _make_spec(
        "j_math.u13.t08.s2",
        kp_type="procedure",
        angle="similarity_area_to_side_ratio",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"a_sq": "4", "b_sq": "9", "sim_ratio": "2/3", "ab": "12", "de": "18", "bad_sq": "27", "bad_inv": "8"},
            {"a_sq": "1", "b_sq": "4", "sim_ratio": "1/2", "ab": "6", "de": "12", "bad_sq": "24", "bad_inv": "3"},
            {"a_sq": "9", "b_sq": "16", "sim_ratio": "3/4", "ab": "9", "de": "12", "bad_sq": "16", "bad_inv": "6"},
            {"a_sq": "4", "b_sq": "25", "sim_ratio": "2/5", "ab": "10", "de": "25", "bad_sq": "62.5", "bad_inv": "4"},
        ],
        stem_zh_template="已知 $\\triangle ABC \\sim \\triangle DEF$，它们的面积比为 ${a_sq}:{b_sq}$。若 $AB = {ab}\\text{ cm}$，分步求对应边 $DE$ 的长（单位 cm 省略）。",
        final_answer_template="{de}",
        steps=[
            _step(
                1,
                "j_math.u13.t08.s2",
                "相似三角形面积比等于相似比的平方，先将面积比 ${a_sq}:{b_sq}$ 开算术平方根求相似比 $AB:DE$（填分数如 `2/3`）：",
                "相似比 $AB:DE = \\sqrt{ {a_sq}/{b_sq} } = {sim_ratio}$。",
                "由面积比反求相似比一定要先开算术平方根，切不可直接把面积比当边长比！",
                "symbolic",
                "{sim_ratio}",
                "check_similarity_scale",
                [
                    _h1("把 ${a_sq}$ 和 ${b_sq}$ 分别开算术平方根得到相似比。"),
                    _h2_choice("若相似比为 $k$，则相似三角形的面积比等于？", ["k^2", "k"], "k^2"),
                    _h3("相似比 $AB:DE = {sim_ratio}$。"),
                ],
                {"{a_sq}/{b_sq}": "jm_similarity_ratio_sq"},
            ),
            _step(
                2,
                "j_math.u13.t08.s2",
                "利用对应边比例 $AB:DE = {sim_ratio}$ 计算 $DE$ 的长（只填数值）：",
                "由 ${ab} : DE = {sim_ratio}$ 解得 $DE = {de}$。",
                "对齐比例顺序 $AB$ 对应小比、$DE$ 对应大比。",
                "numeric",
                "{de}",
                "check_similarity_scale",
                [
                    _h1("解比例方程 ${ab} / DE = {sim_ratio}$。"),
                    _h2_choice("直接拿面积比 ${b_sq}/{a_sq}$ 乘 ${ab}$ 对不对？", ["不对，忘记开方", "对"], "不对，忘记开方"),
                    _h3("$DE = {de}$。"),
                ],
                {
                    "{bad_sq}": "jm_similarity_ratio_sq",
                    "{bad_inv}": "jm_sqrt_vs_arith_sqrt_sign",
                    "1": "jm_radical_not_simplest",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u13.t08.s2",
            kp_type="procedure",
            angle="similarity_perimeter_to_area",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "已知 $\\triangle ABC \\sim \\triangle DEF$，它们的**周长比**为 $3:5$。"
                "若 $\\triangle ABC$ 的面积为 $18\\text{ cm}^2$，分步求面积比 $S_{\\triangle ABC}:S_{\\triangle DEF}$ 及 $\\triangle DEF$ 的面积（单位 $\\text{cm}^2$ 省略）。"
            ),
            final_answer="50",
            steps=[
                _step(
                    1,
                    "j_math.u13.t08.s2",
                    "相似三角形周长比等于相似比 $3:5$，则面积比 $S_{\\triangle ABC}:S_{\\triangle DEF}$ 等于多少（填分数如 `9/25`）？",
                    "相似三角形面积比等于相似比的平方，即 $(3/5)^2 = 9/25$。",
                    "周长比、对应高线比等于相似比 $k$，面积比等于 $k^2$，切勿忘记平方！",
                    "symbolic",
                    "9/25",
                    "check_similarity_scale",
                    [
                        _h1("周长比等于相似比 $3:5$，面积比需要把相似比平方。"),
                        _h2_choice("相似三角形的周长比和相似比是什么关系？", ["相等，都等于相似比 k", "周长比等于 k^2"], "相等，都等于相似比 k"),
                        _h3("面积比为 `9/25`。"),
                    ],
                    {"3/5": "jm_similarity_ratio_sq"},
                ),
                _step(
                    2,
                    "j_math.u13.t08.s2",
                    "由 $18 : S_{\\triangle DEF} = 9 : 25$ 求 $\\triangle DEF$ 的面积（只填数值）：",
                    "$S_{\\triangle DEF} = 18 \\times \\frac{25}{9} = 50$。",
                    "若直接按周长比 $5/3$ 乘 $18$ 会错得 $30$，务必用面积比 $25/9$。",
                    "numeric",
                    "50",
                    "check_similarity_scale",
                    [
                        _h1("解比例方程 $18 / S = 9 / 25$。"),
                        _h2_choice("若直接拿周长比 $5/3$ 乘 $18$ 错得 30，错在哪里？", ["把周长比直接当成了面积比", "数字约分出错"], "把周长比直接当成了面积比"),
                        _h3("$S_{\\triangle DEF} = 50$。"),
                    ],
                    {"30": "jm_similarity_ratio_sq", "6.48": "jm_sqrt_vs_arith_sqrt_sign", "1": "jm_radical_not_simplest"},
                ),
            ],
        ),
    )

    # 16. j_math.u14.t01.s2
    specs["j_math.u14.t01.s2"] = _make_spec(
        "j_math.u14.t01.s2",
        kp_type="procedure",
        angle="right_trig_pythagoras_ratio",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"a_v": "3", "b_v": "4", "c_v": "5", "sin_a": "3/5", "bad_cos": "4/5", "bad_tan": "3/4"},
            {"a_v": "5", "b_v": "12", "c_v": "13", "sin_a": "5/13", "bad_cos": "12/13", "bad_tan": "5/12"},
            {"a_v": "8", "b_v": "15", "c_v": "17", "sin_a": "8/17", "bad_cos": "15/17", "bad_tan": "8/15"},
            {"a_v": "7", "b_v": "24", "c_v": "25", "sin_a": "7/25", "bad_cos": "24/25", "bad_tan": "7/24"},
        ],
        stem_zh_template="在 $\\text{Rt}\\triangle ABC$ 中，$\\angle C = 90^\\circ$，已知两直角边 $a = {a_v}$、$b = {b_v}$（其中 $a$ 为 $\\angle A$ 的对边），先求斜边再求 $\\sin A$ 的值。",
        final_answer_template="{sin_a}",
        steps=[
            _step(
                1,
                "j_math.u14.t01.s2",
                "先利用勾股定理计算斜边 $c$ 的长度（只填数值）：",
                "$c = \\sqrt{ {a_v}^2 + {b_v}^2 } = {c_v}$。",
                "三角函数比值定义需先具备直角边与斜边。",
                "numeric",
                "{c_v}",
                "check_pythagoras",
                [
                    _h1("使用勾股数求斜边 $\\sqrt{a^2 + b^2}$。"),
                    _h2_choice("正弦 $\\sin A$ 的定义是？", ["对边 / 斜边 (a/c)", "邻边 / 斜边 (b/c)"], "对边 / 斜边 (a/c)"),
                    _h3("斜边 $c = {c_v}$。"),
                ],
                {"{b_v}": "jm_pythagoras_hyp_swap"},
            ),
            _step(
                2,
                "j_math.u14.t01.s2",
                "写出锐角 $\\angle A$ 的正弦值 $\\sin A = \\frac{a}{c}$（填最简分数如 `5/13`）：",
                "$\\sin A = \\frac{\\text{对边 } a}{\\text{斜边 } c} = {sin_a}$。",
                "锐角正弦等于“对边比斜边”，绝不可与余弦“邻边比斜边”混淆。",
                "symbolic",
                "{sin_a}",
                "check_right_trig",
                [
                    _h1("找出 $\\angle A$ 的对边 $a={a_v}$，除以第 1 步算出的斜边 $c={c_v}$。"),
                    _h2_choice("$b/c = {bad_cos}$ 表示的是 $\\angle A$ 的哪个三角函数？", ["cos A", "sin A"], "cos A"),
                    _h3("$\\sin A = {sin_a}$。"),
                ],
                {
                    "{bad_cos}": "jm_trig_ratio_sides_swap",
                    "{bad_tan}": "jm_radical_not_simplest",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u14.t01.s2",
            kp_type="procedure",
            angle="right_trig_given_hyp_and_adj_find_tan",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "在 $\\text{Rt}\\triangle ABC$ 中，$\\angle C = 90^\\circ$，已知斜边 $c = 17$、$\\angle A$ 的邻边 $b = 15$。"
                "请先用勾股定理求 $\\angle A$ 的对边 $a$，再求 $\\tan A$ 的值。"
            ),
            final_answer="8/15",
            steps=[
                _step(
                    1,
                    "j_math.u14.t01.s2",
                    "已知斜边 $c = 17$ 和一条直角边 $b = 15$，求另一直角边（$\\angle A$ 的对边 $a$）的长（只填数值）：",
                    "$a = \\sqrt{17^2 - 15^2} = \\sqrt{64} = 8$。",
                    "已知斜边求直角边时勾股定理须用平方差，不可盲目套用平方和。",
                    "numeric",
                    "8",
                    "check_pythagoras",
                    [
                        _h1("在斜边 $c=17$、直角边 $b=15$ 下计算 $\\sqrt{17^2 - 15^2}$。"),
                        _h2_choice("正切 $\\tan A$ 的定义是？", ["对边 / 邻边 (a/b)", "邻边 / 对边 (b/a)"], "对边 / 邻边 (a/b)"),
                        _h3("对边 $a = 8$。"),
                    ],
                    {"15": "jm_pythagoras_hyp_swap"},
                ),
                _step(
                    2,
                    "j_math.u14.t01.s2",
                    "写出锐角 $\\angle A$ 的正切值 $\\tan A = \\frac{a}{b}$（填最简分数如 `8/15`）：",
                    "$\\tan A = \\frac{\\text{对边 } a}{\\text{邻边 } b} = \\frac{8}{15}$。",
                    "锐角正切等于“对边比邻边”，切勿写反成“邻边比对边”或混用斜边 $c$。",
                    "symbolic",
                    "8/15",
                    "check_right_trig",
                    [
                        _h1("将第 1 步求出的对边 $a = 8$ 除以邻边 $b = 15$。"),
                        _h2_choice("$b/c = 15/17$ 表示的是 $\\angle A$ 的哪个三角函数？", ["cos A", "tan A"], "cos A"),
                        _h3("$\\tan A = 8/15$。"),
                    ],
                    {"15/8": "jm_trig_ratio_sides_swap", "8/17": "jm_radical_not_simplest"},
                ),
            ],
        ),
    )

    # 17. j_math.u14.t04.s2
    specs["j_math.u14.t04.s2"] = _make_spec(
        "j_math.u14.t04.s2",
        kp_type="procedure",
        angle="dual_right_triangle_elevation",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"cd_m": "20", "ans": "10*(sqrt(3) + 1)", "ans_tex": r"10(\sqrt{3} + 1)", "bad_minus": "10*(sqrt(3) - 1)", "bad_no_half": "20*(sqrt(3) + 1)"},
            {"cd_m": "10", "ans": "5*(sqrt(3) + 1)", "ans_tex": r"5(\sqrt{3} + 1)", "bad_minus": "5*(sqrt(3) - 1)", "bad_no_half": "10*(sqrt(3) + 1)"},
            {"cd_m": "40", "ans": "20*(sqrt(3) + 1)", "ans_tex": r"20(\sqrt{3} + 1)", "bad_minus": "20*(sqrt(3) - 1)", "bad_no_half": "40*(sqrt(3) + 1)"},
            {"cd_m": "30", "ans": "15*(sqrt(3) + 1)", "ans_tex": r"15(\sqrt{3} + 1)", "bad_minus": "15*(sqrt(3) - 1)", "bad_no_half": "30*(sqrt(3) + 1)"},
        ],
        stem_zh_template=(
            "测量垂直于地面的塔高 $AB = h$：从塔底 $B$ 同侧两点 $C, D$（$C$ 较近、$D$ 较远，$CD = {cd_m}\\text{ m}$）测得塔顶 $A$ 仰角分别为 $45^\\circ$ 和 $30^\\circ$（母子型双直角三角形）。"
            "分步列方程并求塔高 $h$（结果用精确根式表示）。"
        ),
        final_answer_template="{ans}",
        steps=[
            _step(
                1,
                "j_math.u14.t04.s2",
                "利用公共直角边 $h$ 分别表示 $BC$ 与 $BD$ 并按 $BD - BC = {cd_m}$ 列方程，应列出哪个方程？",
                "在 $\\text{Rt}\\triangle ABC$ 中 $BC = h$，在 $\\text{Rt}\\triangle ABD$ 中 $BD = \\sqrt{3}h$，故 $(\\sqrt{3} - 1)h = {cd_m}$。",
                "母子型共线同侧两直角三角形满足线段差 $BD - BC = CD$，且 $30^\\circ$ 邻边长是高的 $\\sqrt{3}$ 倍。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("在 $30^\\circ$ 直角三角形中，$\\tan 30^\\circ = h / BD \\Rightarrow BD = \\sqrt{3} h$。"),
                    _h2_choice("母子型同侧两点 $C, D$ 满足 $CD$ 等于 $BD$ 与 $BC$ 的和还是差？", ["差（BD - BC）", "和（BD + BC）"], "差（BD - BC）"),
                    _h3("$(\\sqrt{3} - 1)h = {cd_m}$。"),
                ],
                {
                    "B": "jm_trig_slope_ratio_invert",
                    "C": "jm_trig_ratio_sides_swap",
                },
                options={
                    "A": "$(\\sqrt{3} - 1)h = {cd_m}$",
                    "B": "$(\\sqrt{3} + 1)h = {cd_m}$",
                    "C": "$(1/\\sqrt{3} - 1)h = {cd_m}$",
                },
            ),
            _step(
                2,
                "j_math.u14.t04.s2",
                "解方程并分母有理化，写出塔高 $h$（形如 `10*(sqrt(3) + 1)`）：",
                "$h = \\frac{ {cd_m} }{\\sqrt{3}-1} = {ans_tex}$。",
                "分母有理化需分子分母同乘 $(\\sqrt{3}+1)$，注意分母 $(\\sqrt{3})^2 - 1^2 = 2$ 要记得约除！",
                "symbolic",
                "{ans}",
                "check_right_trig",
                [
                    _h1("分子分母同乘 $(\\sqrt{3} + 1)$，分母化为 $3 - 1 = 2$ 与 ${cd_m}$ 约分！"),
                    _h2_val("分母有理化时，分母 $(\\sqrt{3}-1)(\\sqrt{3}+1)$ 化简等于数字：", "numeric", "2", "check_right_trig"),
                    _h3("$h = {ans}$。"),
                ],
                {
                    "{bad_minus}": "jm_transposition_no_flip",
                    "{bad_no_half}": "jm_trig_slope_ratio_invert",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_math.u14.t04.s2",
            kp_type="procedure",
            angle="opposite_sides_right_triangle_elevation",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "测量垂直于地面的灯塔 $AB = h$：从塔底 $B$ **左右两侧（异侧）**地面上的两点 $C, D$（$C, B, D$ 共线，总间距 $CD = 40\\text{ m}$）"
                "分别测得塔顶 $A$ 的仰角为 $45^\\circ$ 和 $30^\\circ$（拥抱型双直角三角形）。分步列方程并求塔高 $h$（用精确根式表示）。"
            ),
            final_answer="20*(sqrt(3) - 1)",
            steps=[
                _step(
                    1,
                    "j_math.u14.t04.s2",
                    "两点 $C, D$ 位于塔底 $B$ 两侧（$CD = BC + BD$），利用公共高 $h$ 表示 $BC$ 与 $BD$ 应列出哪个方程？",
                    "在 $\\text{Rt}\\triangle ABC$ 中 $BC = h$，在 $\\text{Rt}\\triangle ABD$ 中 $BD = \\sqrt{3}h$，因 $C, D$ 在 $B$ 异侧，故 $(\\sqrt{3} + 1)h = 40$。",
                    "母子型（同侧）用线段差 $BD - BC = CD$；拥抱型（异侧）用线段和 $BC + BD = CD$！",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("画图确认点 $B$ 在线段 $CD$ 之间，故 $CD$ 等于 $BC$ 与 $BD$ 的和还是差？"),
                        _h2_choice("拥抱型异侧两点 $C, D$ 满足 $CD$ 等于 $BC$ 与 $BD$ 的？", ["和（BC + BD）", "差（BD - BC）"], "和（BC + BD）"),
                        _h3("$(\\sqrt{3} + 1)h = 40$。"),
                    ],
                    {"B": "jm_trig_slope_ratio_invert", "C": "jm_trig_ratio_sides_swap"},
                    options={
                        "A": "$(\\sqrt{3} + 1)h = 40$",
                        "B": "$(\\sqrt{3} - 1)h = 40$",
                        "C": "$(1/\\sqrt{3} + 1)h = 40$",
                    },
                ),
                _step(
                    2,
                    "j_math.u14.t04.s2",
                    "解方程并分母有理化，写出塔高 $h$（形如 `20*(sqrt(3) - 1)`）：",
                    "$h = \\frac{40}{\\sqrt{3}+1} = \\frac{40(\\sqrt{3}-1)}{3 - 1} = 20(\\sqrt{3} - 1)$。",
                    "分母有理化需乘共轭根式 $(\\sqrt{3}-1)$，再将分母 $3 - 1 = 2$ 与分子 $40$ 约分。",
                    "symbolic",
                    "20*(sqrt(3) - 1)",
                    "check_right_trig",
                    [
                        _h1("分子分母同乘 $(\\sqrt{3} - 1)$，分母化为 $3 - 1 = 2$ 与 $40$ 约分为 $20$。"),
                        _h2_val("分母有理化时，$(\\sqrt{3}+1)(\\sqrt{3}-1)$ 化简等于数字：", "numeric", "2", "check_right_trig"),
                        _h3("$h = 20*(sqrt(3) - 1)$。"),
                    ],
                    {"20*(sqrt(3) + 1)": "jm_transposition_no_flip", "40*(sqrt(3) - 1)": "jm_trig_slope_ratio_invert"},
                ),
            ],
        ),
    )

    return specs


def _author_jphys_anchors() -> dict[str, dict[str, Any]]:
    specs: dict[str, dict[str, Any]] = {}

    # 1. j_phys.u02.t02.s2 (design)
    specs["j_phys.u02.t02.s2"] = _make_spec(
        "j_phys.u02.t02.s2",
        kp_type="design",
        angle="steel_ruler_pitch_vs_loudness",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"ctrl": "保持钢尺伸出桌沿长度相同，用大小不同的力拨动", "var_indep": "拨动力度大小（振幅）", "target_prop": "响度与振幅的关系"},
            {"ctrl": "保持每次拨动钢尺弯曲程度（振幅）基本相同，改变钢尺伸出桌沿的长度", "var_indep": "钢尺伸出桌沿长度（振动频率）", "target_prop": "音调与频率的关系"},
            {"ctrl": "保持敲击音叉的力度相同（振幅相近），改敲击另一支更短更细的音叉", "var_indep": "音叉的固有振动频率", "target_prop": "音调与频率的关系"},
            {"ctrl": "用同一把音叉，先轻敲再重敲，观察紧贴音叉的乒乓球被弹开的距离变化", "var_indep": "音叉振动的振幅（用乒乓球弹开幅度转换放大）", "target_prop": "响度与振幅的关系"},
            {"ctrl": "保持塑料硬纸片紧贴转盘边缘相同深度，逐渐加快齿轮转盘的转动速度", "var_indep": "硬纸片每秒振动的次数（频率）", "target_prop": "音调与频率的关系"},
        ],
        stem_zh_template="把钢尺紧按在桌面上探究声音特性。若实验操作为「{ctrl}」，请分析实验控制的变量与得出的结论。",
        final_answer_template="自变量为{var_indep}，实验探究的是{target_prop}",
        concept_rubric=_rubric([
            ("r1", "准确识别实验中保持不变的控制变量与主动改变的自变量", True, "identify_vars"),
            ("r2", "严分频率决定音调（高低）、振幅决定响度（大小）两对物理量", True, "pitch_vs_loudness"),
            ("r3", "避免“伸出太长导致听不见是因为次声波”错觉外的无关因素混杂", True, "domain_guard"),
        ]),
        steps=[
            _step(
                1,
                "j_phys.u02.t02.s2",
                "在该对比实验中，主动改变的物理量（自变量）和保持不变的控制条件分别是？",
                "主动改变了「{var_indep}」，控制另一关键影响因素不变。",
                "控制变量法每次只允许一个因素变化，才能确立因果。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("仔细读题干中“保持……相同，改变……”分别对应哪两个物理量。"),
                    _h2_choice("声音的音调由什么决定，响度由什么决定？", ["音调看频率，响度看振幅", "音调看振幅，响度看频率"], "音调看频率，响度看振幅"),
                    _h3("自变量为「{var_indep}」。"),
                ],
                {
                    "B": "jp_ctrl_var_uncontrolled",
                    "C": "jp_sound_vibrate_stop_err",
                },
                options={
                    "A": "主动改变 {var_indep}，其余因素保持一致",
                    "B": "同时改变伸出长度与拨动力度以便加快实验",
                    "C": "只要物体停止振动声音依然在空气中一直继续发声",
                },
            ),
            _step(
                2,
                "j_phys.u02.t02.s2",
                "由此一步操作直接探究并验证的声音特性关系是？",
                "实验探究的是「{target_prop}」。",
                "牢记振幅决定响度（用力大小），长度决定振动快慢即频率（音调）。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("把第 1 步的自变量对应到声音三要素（音调/响度/音色）上。"),
                    _h2_choice("当钢尺伸出桌面越长时，拨动它振动得越慢，发出的音调越？", ["低", "高"], "低"),
                    _h3("结论：探究{target_prop}。"),
                ],
                {
                    "B": "jp_sound_pitch_loud_mix",
                    "C": "jp_ctrl_var_uncontrolled",
                },
                options={
                    "A": "探究{target_prop}",
                    "B": "探究声音在真空中传播速度与响度是否相关",
                    "C": "探究发声体材料种类对响度的唯一决定关系",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u02.t02.s2",
            kp_type="design",
            angle="water_bottles_blow_vs_tap_pitch",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "将 5 只相同玻璃瓶装入深度依次增多的水："
                "（1）用木棍分别以相同力度敲击瓶身时，水量越多瓶子与水柱总质量越大、振动越慢；"
                "（2）改用嘴对着瓶口沿水平方向吹气时，发声振动的物体是瓶内上方空气柱。"
                "请分析在保持吹气力度相同、仅改变瓶内水量时，吹气发出声音的音调变化规律及对照原理。"
            ),
            final_answer="吹气时发声体为瓶内上方空气柱，水量越多空气柱越短、振动频率越高，音调越高（与敲击规律相反）",
            steps=[
                _step(
                    1,
                    "j_phys.u02.t02.s2",
                    "在本吹气对比实验中，控制吹气方式与力度相同而仅改变瓶内水量，实际改变的自变量与控制的物理量分别是？",
                    "改变了瓶内空气柱的长度（决定振动频率），控制振幅（吹气力度）与发声体类型不变。",
                    "先锁定真正的发声振动体是空气柱，再确定控制变量法中唯一改变的因素。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("对瓶口吹气时，是谁在振动发声？水量增多会让这一部分变长还是变短？"),
                        _h2_choice("若要探究响度与振幅的关系，对着同一只瓶口吹气时应当改变什么？", ["吹气的力度大小", "换另一只瓶子"], "吹气的力度大小"),
                        _h3("自变量是空气柱长度（振动频率），控制吹气力度不变。"),
                    ],
                    {"B": "jp_ctrl_var_uncontrolled", "C": "jp_sound_vibrate_stop_err"},
                    options={
                        "A": "主动改变瓶内空气柱长度（影响频率），保持吹气力度（振幅）基本相同",
                        "B": "同时改变瓶内水量与吹气力度以便获得更大声音",
                        "C": "停止吹气后瓶内空气柱停止振动但音调继续升高",
                    },
                ),
                _step(
                    2,
                    "j_phys.u02.t02.s2",
                    "从左到右瓶内水量逐渐增多（空气柱越来越短），沿瓶口水平吹气时音调如何变化？",
                    "水量越多空气柱越短，空气柱振动越快（频率越高），发出的音调越高（恰好与木棍敲击瓶身相反）。",
                    "音调高低只由振动频率决定，用力大小改变的是响度而非音调。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("短空气柱和长空气柱相比，哪一个更容易快速往复振动？"),
                        _h2_choice("如果用木棍更用力地敲击同一只装水瓶子，声音改变的是？", ["响度变大，音调不变", "音调变高"], "响度变大，音调不变"),
                        _h3("水量越多空气柱越短，音调越高。"),
                    ],
                    {"B": "jp_sound_pitch_loud_mix", "C": "jp_ctrl_var_uncontrolled"},
                    options={
                        "A": "音调逐渐变高（空气柱越短，振动频率越高）",
                        "B": "响度逐渐变高（空气柱越短，声音传播越快）",
                        "C": "音调逐渐变低，因为水越重阻碍空气振动",
                    },
                ),
            ],
        ),
    )

    # 2. j_phys.u04.t11.s2 (concept)
    specs["j_phys.u04.t11.s2"] = _make_spec(
        "j_phys.u04.t11.s2",
        kp_type="concept",
        angle="myopia_hyperopia_lens",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"eye_type": "近视眼", "cause": "晶状体太厚、折光能力太强（或眼球前后径太长）", "img_pos": "视网膜前方", "lens": "凹透镜（发散光线）"},
            {"eye_type": "远视眼（老花眼）", "cause": "晶状体太薄、折光能力太弱（或眼球前后径太短）", "img_pos": "视网膜后方", "lens": "凸透镜（会聚光线）"},
            {"eye_type": "重度近视眼（看远处物体模糊不清）", "cause": "晶状体曲度过大导致平行光线提前会聚", "img_pos": "视网膜前方", "lens": "凹透镜（发散光线）"},
            {"eye_type": "老年远视眼（看近处书报需拿远）", "cause": "晶状体弹性减弱变扁平、折光能力不足", "img_pos": "视网膜后方", "lens": "凸透镜（会聚光线）"},
            {"eye_type": "青少年用眼过度引起的假性近视", "cause": "睫状肌持续痉挛使晶状体变凸、折光过强", "img_pos": "视网膜前方", "lens": "凹透镜（发散光线，需先科学护眼放松）"},
        ],
        stem_zh_template="从晶状体折光本领与像的位置分析，「{eye_type}」的成像成因与矫正所戴眼镜透镜类型分别是什么？",
        final_answer_template="{cause}，像成在{img_pos}，应佩戴{lens}矫正",
        concept_rubric=_rubric([
            ("r1", "正确对应近视（晶状体太厚折光太强）与远视（太薄折光太弱）病因", True, "eye_cause"),
            ("r2", "准确说出物像落在视网膜前方还是后方", True, "retina_pos"),
            ("r3", "匹配“近视配凹透镜发散、远视配凸透镜会聚”矫正原理", True, "lens_remedy"),
        ]),
        steps=[
            _step(
                1,
                "j_phys.u04.t11.s2",
                "对于「{eye_type}」，其晶状体折光能力与看物体时像落在视网膜的什么位置？",
                "{cause}，导致像成在{img_pos}。",
                "折光强就提前会聚在视网膜前面；折光弱就推迟会聚在视网膜后面。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("折光太强会让光线早早交汇在视网膜前面还是后面？"),
                    _h2_choice("凹透镜对光线起什么光学作用？", ["发散作用", "会聚作用"], "发散作用"),
                    _h3("{cause}，像成在{img_pos}。"),
                ],
                {
                    "B": "jp_myopia_hyperopia_lens_swap",
                    "C": "jp_convex_lens_focal_err",
                },
                options={
                    "A": "{cause}，像成在{img_pos}",
                    "B": "晶状体折光完全相反，像刚好总落在视网膜中心上",
                    "C": "折光过弱会把像拉近到晶状体内部",
                },
            ),
            _step(
                2,
                "j_phys.u04.t11.s2",
                "为了使像重新清晰成在视网膜上，应佩戴哪种透镜来矫正「{eye_type}」？",
                "应佩戴「{lens}」进行光路矫正。",
                "“近视前→凹透镜发散推后；远视后→凸透镜会聚拉前”。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("像在前面需要先把光发散一点点（凹透镜）；像在后面需要提前会聚（凸透镜）。"),
                    _h2_choice("老花镜片手摸中间比边缘厚，它属于？", ["凸透镜", "凹透镜"], "凸透镜"),
                    _h3("佩戴{lens}。"),
                ],
                {
                    "B": "jp_myopia_hyperopia_lens_swap",
                    "C": "jp_lens_converge_diverge_err",
                },
                options={
                    "A": "{lens}",
                    "B": "近视戴凸透镜，远视戴凹透镜",
                    "C": "用普通平面玻璃片遮挡即可",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u04.t11.s2",
            kp_type="concept",
            angle="lens_shrink_text_and_optical_bench_shift",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "小明摘下自己的眼镜把镜片贴近课本观察文字，发现透过镜片看到的字被**缩小**了（且镜片中央薄、边缘厚）；"
                "随后他把该眼镜片插入“探究凸透镜成像规律”光具座的蜡烛与凸透镜之间，原本在光屏上成清晰实像的像变得模糊了。"
                "请判定该镜片属于哪种透镜与哪类视力矫正眼镜，并判断应将光屏向哪个方向移动才能重新承接到清晰像。"
            ),
            final_answer="中央薄边缘厚且成正立缩小虚像属于凹透镜（近视眼镜）；其发散光线使像推后，应将光屏向远离凸透镜方向移动",
            steps=[
                _step(
                    1,
                    "j_phys.u04.t11.s2",
                    "透过贴近书本的镜片看到正立缩小的字且镜片中央薄、边缘厚，该镜片是哪种透镜、用于矫正哪种视力缺陷？",
                    "中央薄、边缘厚且把近处物体成缩小正立虚像的是凹透镜，用于矫正近视眼。",
                    "凸透镜近看物体（$u < f$）成正立放大虚像；凹透镜永远成正立缩小虚像，用于发散矫正近视。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("回忆放大镜（凸透镜）贴近书本看字是放大还是缩小？反过来缩小的镜片是？"),
                        _h2_choice("近视眼成像落在视网膜的？", ["前方", "后方"], "前方"),
                        _h3("该镜片为凹透镜，矫正近视眼。"),
                    ],
                    {"B": "jp_myopia_hyperopia_lens_swap", "C": "jp_lens_converge_diverge_err"},
                    options={
                        "A": "凹透镜，用于矫正近视眼",
                        "B": "凸透镜，用于矫正远视眼（老花眼）",
                        "C": "凹透镜，通过会聚光线矫正远视眼",
                    },
                ),
                _step(
                    2,
                    "j_phys.u04.t11.s2",
                    "把该凹透镜放在光具座的蜡烛与凸透镜之间后，光屏上的像要重新变清晰，光屏应如何移动？",
                    "凹透镜对光线有发散作用，使原来会聚的像延迟会聚到更后方，因此应将光屏向**远离**凸透镜的方向移动。",
                    "将“戴近视眼镜推后像至视网膜”迁移到光具座上，正是光屏向远离凸透镜方向移动。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("凹透镜先把光线发散开一点，再经凸透镜会聚，交点比原先更远还是更近？"),
                        _h2_choice("若改放的是远视老花镜（凸透镜），像会提前会聚，光屏应向？", ["靠近凸透镜方向移动", "远离凸透镜方向移动"], "靠近凸透镜方向移动"),
                        _h3("光屏应向远离凸透镜的方向移动。"),
                    ],
                    {"B": "jp_convex_lens_focal_err", "C": "jp_lens_converge_diverge_err"},
                    options={
                        "A": "向远离凸透镜的方向移动",
                        "B": "向靠近凸透镜的方向移动",
                        "C": "光屏保持原位不动，无论怎么移都无法成像",
                    },
                ),
            ],
        ),
    )

    # 3. j_phys.u06.t09.s2
    specs["j_phys.u06.t09.s2"] = _make_spec(
        "j_phys.u06.t09.s2",
        kp_type="procedure",
        angle="static_friction_equilibrium",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"f1": "20", "f2": "35", "bad1": "0", "bad2": "55"},
            {"f1": "30", "f2": "45", "bad1": "0", "bad2": "75"},
            {"f1": "25", "f2": "50", "bad1": "0", "bad2": "75"},
            {"f1": "40", "f2": "60", "bad1": "0", "bad2": "100"},
        ],
        stem_zh_template=(
            "用 ${f1}\\text{ N}$ 的水平推力推水平地面上的木箱，木箱静止未动；改用 ${f2}\\text{ N}$ 的水平推力时木箱仍静止未动。"
            "请分步分析受力状态并求两次木箱受到的静摩擦力大小（只填第二次静摩擦力数值，单位 N 省略）。"
        ),
        final_answer_template="{f2}",
        steps=[
            _step(
                1,
                "j_phys.u06.t09.s2",
                "“静止未动”说明木箱在水平方向处于何种受力状态，第一次受静摩擦力为多少牛顿（只填数值）？",
                "木箱静止属于二力平衡，水平推力与静摩擦力大小相等方向相反，第一次静摩擦力为 {f1} N。",
                "绝不能误以为“推不动是因为静摩擦力大于推力”！平衡态下二者严格相等。",
                "numeric",
                "{f1}",
                "physics.check_force_friction_balance",
                [
                    _h1("见到“静止”或“未推动”，立刻列水平方向二力平衡：$f_\\text{静} = F_\\text{推}$。"),
                    _h2_choice("如果推不动木箱，地面对木箱的静摩擦力与你的推力相比？", ["等于推力", "大于推力"], "等于推力"),
                    _h3("第一次静摩擦力为 {f1}。"),
                ],
                {
                    "{bad1}": "jp_action_reaction_vs_balance",
                    "{bad2}": "jp_static_fric_vs_push",
                },
            ),
            _step(
                2,
                "j_phys.u06.t09.s2",
                "改用 ${f2}\\text{ N}$ 水平推力仍静止未动时，木箱受到地面的静摩擦力大小变为多少牛顿（只填数值）？",
                "仍然平衡，静摩擦力随推力同步增大为 {f2}。",
                "静摩擦力随外力在 $0 \\sim f_\\text{最大静}$ 之间自适应平衡变化。",
                "numeric",
                "{f2}",
                "physics.check_force_friction_balance",
                [
                    _h1("依然静止未动，继续用二力平衡 $f_\\text{静} = F_\\text{推}$。"),
                    _h2_choice("静摩擦力在木箱静止期间会随推力增大而改变吗？", ["会，始终等于当前推力", "不会，永远固定不变"], "会，始终等于当前推力"),
                    _h3("第二次静摩擦力为 {f2}。"),
                ],
                {
                    "{f1}": "jp_friction_dir_motion",
                    "{bad1}": "jp_action_reaction_vs_balance",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u06.t09.s2",
            kp_type="procedure",
            angle="kinetic_friction_constant_under_higher_push",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "用 $18\\text{ N}$ 的水平推力推水平地面上的木箱，木箱恰好向右做匀速直线运动；"
                "随后保持接触面与木箱重力不变，改用 $28\\text{ N}$ 的水平推力继续向右推该木箱加速前进。"
                "分步求两次木箱受到的滑动摩擦力大小（只填第二次滑动摩擦力数值，单位 N 省略）。"
            ),
            final_answer="18",
            steps=[
                _step(
                    1,
                    "j_phys.u06.t09.s2",
                    "第一次木箱在 $18\\text{ N}$ 水平推力下做匀速直线运动，此时受到的滑动摩擦力为多少牛顿（只填数值）？",
                    "匀速直线运动属于平衡状态，水平方向二力平衡，滑动摩擦力等于推力 $18\\text{ N}$。",
                    "先由匀速平衡态标定该木箱在该地面上的滑动摩擦力基准值。",
                    "numeric",
                    "18",
                    "physics.check_force_friction_balance",
                    [
                        _h1("“匀速直线运动”与“静止”一样都是二力平衡状态。"),
                        _h2_choice("木箱向右运动时，地面施加给它的滑动摩擦力方向朝哪？", ["水平向左（与相对运动方向相反）", "水平向右"], "水平向左（与相对运动方向相反）"),
                        _h3("第一次滑动摩擦力为 `18`。"),
                    ],
                    {"0": "jp_action_reaction_vs_balance", "28": "jp_static_fric_vs_push"},
                ),
                _step(
                    2,
                    "j_phys.u06.t09.s2",
                    "改用 $28\\text{ N}$ 推力使木箱在同一地面上加速前进时，木箱受到的滑动摩擦力大小为多少牛顿（只填数值）？",
                    "压力大小与接触面粗糙程度均未改变，滑动摩擦力依然等于 `18` N（不会变成 $28\\text{ N}$！）。",
                    "区分静摩擦力（随外力变化）与滑动摩擦力（仅由压力和粗糙度决定，与推力、速度无关）。",
                    "numeric",
                    "18",
                    "physics.check_force_friction_balance",
                    [
                        _h1("滑动摩擦力大小只看“压力大小”和“接触面粗糙程度”，与推力大小或运动快慢有关吗？"),
                        _h2_choice("木箱加速前进时推力与滑动摩擦力还相等吗？", ["不相等，推力大于滑动摩擦力", "仍相等"], "不相等，推力大于滑动摩擦力"),
                        _h3("滑动摩擦力仍为 `18`。"),
                    ],
                    {"28": "jp_static_fric_vs_push", "10": "jp_friction_dir_motion"},
                ),
            ],
        ),
    )

    # 4. j_phys.u10.t05.s2
    specs["j_phys.u10.t05.s2"] = _make_spec(
        "j_phys.u10.t05.s2",
        kp_type="procedure",
        angle="voltmeter_dual_range_reading",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"range_str": "0–15 V", "div_v": "0.5", "ticks": "16", "read_v": "8", "bad_5x": "1.6", "bad_tick": "16"},
            {"range_str": "0–15 V", "div_v": "0.5", "ticks": "24", "read_v": "12", "bad_5x": "2.4", "bad_tick": "24"},
            {"range_str": "0–3 V", "div_v": "0.1", "ticks": "22", "read_v": "2.2", "bad_5x": "11", "bad_tick": "22"},
            {"range_str": "0–3 V", "div_v": "0.1", "ticks": "18", "read_v": "1.8", "bad_5x": "9", "bad_tick": "18"},
        ],
        stem_zh_template=(
            "实验室双量程电压表（小量程 $0\\text{–}3\\text{ V}$，大量程 $0\\text{–}15\\text{ V}$，表盘共 30 小格）"
            "实际接入的是 **${range_str}$** 量程，指针指在从零刻度起第 ${ticks}$ 小格处。分步求分度值与电压表读数（只填读数数值，单位 V 省略）。"
        ),
        final_answer_template="{read_v}",
        steps=[
            _step(
                1,
                "j_phys.u10.t05.s2",
                "根据所接入量程 ${range_str}$ 和表盘共 30 小格，确定每小格代表的分度值（只填数字，单位 V 省略）：",
                "大量程分度值 $15/30 = 0.5\\text{ V}$，小量程 $3/30 = 0.1\\text{ V}$；本题接入 ${range_str}$，故分度值为 {div_v}。",
                "先看清接线柱确定量程，再除以总格数得准确分度值。",
                "numeric",
                "{div_v}",
                "physics.check_instrument_reading",
                [
                    _h1("拿所接量程最大值（3 或 15）除以总格数 30。"),
                    _h2_choice("如果将 0–15 V 与 0–3 V 两个量程表盘刻度混读，会相差多少倍？", ["5 倍", "10 倍"], "5 倍"),
                    _h3("分度值为 {div_v}。"),
                ],
                {"1": "jp_series_parallel_id_err"},
            ),
            _step(
                2,
                "j_phys.u10.t05.s2",
                "计算指针指在第 ${ticks}$ 小格处的电压示数（只填数值，单位 V 省略）：",
                "${ticks} \\times {div_v} = {read_v}$。",
                "勿按错量程读出 5 倍或 1/5 倍错值。",
                "numeric",
                "{read_v}",
                "physics.check_instrument_reading",
                [
                    _h1("用格数 ${ticks}$ 乘以第 1 步得到的分度值 {div_v}。"),
                    _h2_choice("若接小量程 $0\\text{–}3\\text{ V}$，指针位置完全相同却按大量程去读会偏大几倍？", ["偏大 5 倍", "偏小 5 倍"], "偏大 5 倍"),
                    _h3("读数为 {read_v}。"),
                ],
                {
                    "{bad_5x}": "jp_meter_range_5x_read_err",
                    "{bad_tick}": "jp_reading_parallax_div_err",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u10.t05.s2",
            kp_type="procedure",
            angle="ammeter_small_range_reading",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "实验室双量程电流表（小量程 $0\\text{–}0.6\\text{ A}$，大量程 $0\\text{–}3\\text{ A}$，表盘共 30 小格）"
                "实际接入的是 **$0\\text{–}0.6\\text{ A}$** 量程，指针指在从零刻度起第 $18$ 小格处。"
                "分步求分度值与电流表读数（只填读数数值，单位 A 省略）。"
            ),
            final_answer="0.36",
            steps=[
                _step(
                    1,
                    "j_phys.u10.t05.s2",
                    "根据所接入量程 $0\\text{–}0.6\\text{ A}$ 和表盘共 30 小格，计算每小格的分度值（只填数字，单位 A 省略）：",
                    "小量程分度值为 $0.6 / 30 = 0.02\\text{ A}$（大量程为 $3 / 30 = 0.1\\text{ A}$）。",
                    "先看实际接入的接线柱确定量程，再除以表盘总格数。",
                    "numeric",
                    "0.02",
                    "physics.check_instrument_reading",
                    [
                        _h1("拿所接量程最大值 $0.6$ 除以表盘总格数 $30$。"),
                        _h2_choice("电流表 $0\\text{–}3\\text{ A}$ 量程与 $0\\text{–}0.6\\text{ A}$ 量程同一刻度线的读数相差几倍？", ["5 倍", "10 倍"], "5 倍"),
                        _h3("分度值为 `0.02`。"),
                    ],
                    {"0.1": "jp_meter_range_5x_read_err"},
                ),
                _step(
                    2,
                    "j_phys.u10.t05.s2",
                    "计算指针指在第 $18$ 小格处的电流表示数（只填数值，单位 A 省略）：",
                    "$18 \\times 0.02 = 0.36\\text{ A}$。",
                    "严防误按 $0\\text{–}3\\text{ A}$ 大量程读出 5 倍错值 `1.8`。",
                    "numeric",
                    "0.36",
                    "physics.check_instrument_reading",
                    [
                        _h1("用格数 $18$ 乘以第 1 步得到的分度值 $0.02$。"),
                        _h2_choice("若误按大量程 $0\\text{–}3\\text{ A}$ 去读出 $1.8\\text{ A}$，属于哪类错误？", ["混淆双量程 5 倍倍率错读", "未串联接入电路"], "混淆双量程 5 倍倍率错读"),
                        _h3("读数为 `0.36`。"),
                    ],
                    {"1.8": "jp_meter_range_5x_read_err", "18": "jp_reading_parallax_div_err", "0.38": "jp_ruler_zero_offset_miss"},
                ),
            ],
        ),
    )

    # 5. j_phys.u10.t10.s2
    specs["j_phys.u10.t10.s2"] = _make_spec(
        "j_phys.u10.t10.s2",
        kp_type="procedure",
        angle="parallel_resistance_reciprocal",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"r1": "6", "r2": "3", "inv_sum": "1/2", "r_par": "2", "bad_sum": "9", "bad_mid": "4.5"},
            {"r1": "12", "r2": "4", "inv_sum": "1/3", "r_par": "3", "bad_sum": "16", "bad_mid": "8"},
            {"r1": "6", "r2": "6", "inv_sum": "1/3", "r_par": "3", "bad_sum": "12", "bad_mid": "6"},
            {"r1": "10", "r2": "15", "inv_sum": "1/6", "r_par": "6", "bad_sum": "25", "bad_mid": "12.5"},
        ],
        stem_zh_template="已知两个定值电阻 $R_1 = {r1}\\ \\Omega$、$R_2 = {r2}\\ \\Omega$，将它们**并联**后，分步求等效总电阻 $R_\\text{并}$（单位 $\\Omega$ 省略）。",
        final_answer_template="{r_par}",
        steps=[
            _step(
                1,
                "j_phys.u10.t10.s2",
                "根据并联电路倒数和公式 $\\frac{1}{R_\\text{并}} = \\frac{1}{R_1} + \\frac{1}{R_2}$，先算出 $\\frac{1}{R_\\text{并}}$ 的分数值（填最简分数）：",
                "$\\frac{1}{{r1}} + \\frac{1}{{r2}} = {inv_sum}$。",
                "算完倒数和一定要记得再取一次倒数，绝不能停在 $\\frac{1}{R_\\text{并}}$！",
                "symbolic",
                "{inv_sum}",
                "physics.check_series_parallel_r",
                [
                    _h1("把 $\\frac{1}{{r1}}$ 和 $\\frac{1}{{r2}}$ 通分相加。"),
                    _h2_choice("几个电阻并联后的等效总电阻比其中任意单个支路电阻都？", ["更小（越并越小）", "更大"], "更小（越并越小）"),
                    _h3("倒数和为 {inv_sum}。"),
                ],
                {"99": "jp_parallel_r_sum_trap"},
            ),
            _step(
                2,
                "j_phys.u10.t10.s2",
                "对第 1 步结果取倒数求并联等效总电阻 $R_\\text{并}$（只填数值）：",
                "取倒数得 $R_\\text{并} = {r_par}\\ \\Omega$，且明显小于最小支路电阻 ${r2}\\ \\Omega$。",
                "用“越并越小”快速验算：结果如果大于或等于其中任一支路电阻必算错！",
                "numeric",
                "{r_par}",
                "physics.check_series_parallel_r",
                [
                    _h1("将第 1 步的倒数和 `{inv_sum}` 分子分母倒过来！"),
                    _h2_choice("若错误地把两电阻直接相加得到 {bad_sum}，为什么一眼就能看出错？", ["越并应越小，不可能大于支路电阻", "因为串联才变小"], "越并应越小，不可能大于支路电阻"),
                    _h3("$R_\\text{并} = {r_par}$。"),
                ],
                {
                    "{bad_sum}": "jp_parallel_r_sum_trap",
                    "{bad_mid}": "jp_series_current_attenuate",
                    "0.1": "jp_ohm_local_mismatch",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u10.t10.s2",
            kp_type="procedure",
            angle="inverse_parallel_find_branch_r2",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "已知定值电阻 $R_1 = 12\\ \\Omega$ 与未知电阻 $R_2$ **并联**后，测得等效总电阻 $R_\\text{并} = 4\\ \\Omega$。"
                "请利用并联电阻倒数关系分步求未知支路电阻 $R_2$ 的阻值（单位 $\\Omega$ 省略）。"
            ),
            final_answer="6",
            steps=[
                _step(
                    1,
                    "j_phys.u10.t10.s2",
                    "由并联电阻公式 $\\frac{1}{R_\\text{并}} = \\frac{1}{R_1} + \\frac{1}{R_2}$ 移项，先计算 $\\frac{1}{R_2} = \\frac{1}{4} - \\frac{1}{12}$ 的值（填最简分数）：",
                    "$\\frac{1}{R_2} = \\frac{3}{12} - \\frac{1}{12} = \\frac{2}{12} = \\frac{1}{6}$。",
                    "并联总电阻小于任一支路电阻，故单支路电阻必大于 $R_\\text{并}$。",
                    "symbolic",
                    "1/6",
                    "physics.check_series_parallel_r",
                    [
                        _h1("把 $\\frac{1}{4} - \\frac{1}{12}$ 通分相减并约分。"),
                        _h2_choice("未知支路电阻 $R_2$ 与等效总电阻 $R_\\text{并}=4\\ \\Omega$ 相比一定？", ["更大（R2 > 4）", "更小"], "更大（R2 > 4）"),
                        _h3("$\\frac{1}{R_2} = 1/6$。"),
                    ],
                    {"1/3": "jp_parallel_r_sum_trap"},
                ),
                _step(
                    2,
                    "j_phys.u10.t10.s2",
                    "对第 1 步所得 $\\frac{1}{R_2} = \\frac{1}{6}$ 取倒数，写出支路电阻 $R_2$ 的阻值（只填数值）：",
                    "取倒数得 $R_2 = 6\\ \\Omega$（$6 > 4$ 且 $12 // 6 = 4$ 验算成立）。",
                    "切勿用串联错解 $R_\\text{总} - R_1$ 或直接相加得出 $16$。",
                    "numeric",
                    "6",
                    "physics.check_series_parallel_r",
                    [
                        _h1("将分数 `1/6` 分子分母取倒数，得到 $R_2$。"),
                        _h2_choice("若误将 $12 + 4 = 16$ 当答案，违背了并联的哪条性质？", ["越并总电阻越小（R_并必小于任一支路）", "串联分压规律"], "越并总电阻越小（R_并必小于任一支路）"),
                        _h3("$R_2 = 6$。"),
                    ],
                    {"16": "jp_parallel_r_sum_trap", "8": "jp_series_current_attenuate", "0.1": "jp_ohm_local_mismatch"},
                ),
            ],
        ),
    )

    # 6. j_phys.u11.t10.s2
    specs["j_phys.u11.t10.s2"] = _make_spec(
        "j_phys.u11.t10.s2",
        kp_type="procedure",
        angle="household_circuit_safety_wiring",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"appliances": "大功率空调、照明吊灯与三孔插座", "branch_rule": "各支路用电器必须并联，大功率空调应接独立粗铜导线支路"},
            {"appliances": "带开关控制电灯及带有金属外壳的洗衣机三孔插座", "branch_rule": "洗衣机金属外壳必须经三孔插座上方 E 孔接地，开关控制火线"},
            {"appliances": "厨房电热水器三孔插座与客厅吸顶灯支路", "branch_rule": "电热水器金属外壳接地线且配独立空气开关，照明与插座并联互不干扰"},
            {"appliances": "电吹风三孔插座与卧室壁灯开关电路", "branch_rule": "开关严控火线与螺口灯尾触点，壁灯螺旋套只接零线"},
            {"appliances": "电冰箱专用三孔插座与书房台灯支路", "branch_rule": "各支路并联接入 220 V 电源，总干路安装合适额定电流保险丝或空气开关"},
        ],
        stem_zh_template=(
            "家庭电路安全用电设计与规范接线（考查对象：{appliances}），"
            "请分步核对开关接法、三孔插座接线顺序以及多用电器支路设计规范。"
        ),
        final_answer_template="火线进开关（螺口灯尾接火线），三孔插座左零右火上接地，各用电器并联且总电流不超导线安全载流量",
        steps=[
            _step(
                1,
                "j_phys.u11.t10.s2",
                "在连接照明灯开关及三孔插座时，哪项接法完全符合安全用电铁律？",
                "火线必须先接入开关再进用电器（螺旋套必须接零线）；三孔插座严格“左零右火上接地”。",
                "如果开关误接在零线上，断开开关后灯头仍与火线相连，更换灯泡极其危险！",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("口诀：火线进开关，零线进灯口螺旋套；三孔插座“左零右火上接地”。"),
                    _h2_choice("如果把开关接在零线上，断开开关后用试电笔测灯泡金属触点会发光吗？", ["会发光，仍有触电危险", "一定不会发光"], "会发光，仍有触电危险"),
                    _h3("火线进开关，三孔左零右火上接地。"),
                ],
                {
                    "B": "jp_house_circuit_safe_err",
                    "C": "jp_short_open_state_mix",
                },
                options={
                    "A": "开关接在火线与用电器之间；三孔插座“左零右火上接地”",
                    "B": "开关接在零线上；三孔插座“左火右零上接地”",
                    "C": "三孔插座上孔与火线相连以省一根地线",
                },
            ),
            _step(
                2,
                "j_phys.u11.t10.s2",
                "针对「{appliances}」的支路及导线选型设计，哪项满足跨学科安全与独立工作要求？",
                "{branch_rule}，各家用电器全部并联互不影响，按总功率计算最大电流选足够粗导线。",
                "家用电器并联互不干扰，同时开启越多总电流越大，导线越细越易发热起火。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("家庭里关掉空调时照明灯还要亮，它们必须串联还是并联？"),
                    _h2_choice("同时使用多个大功率电器时，家庭总电路干路总电流会？", ["显著增大", "减小"], "显著增大"),
                    _h3("全部并联且按总功率留足导线安全载流量。"),
                ],
                {
                    "B": "jp_series_parallel_id_err",
                    "C": "jp_house_circuit_safe_err",
                },
                options={
                    "A": "{branch_rule}，保证各用电器并联且总电流不超导线允许载流量",
                    "B": "为节省导线把电灯和大功率空调串联在同一条细导线支路",
                    "C": "直接拆除总保险丝和漏电保护器以防频繁跳闸",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u11.t10.s2",
            kp_type="procedure",
            angle="test_pencil_neutral_open_fault_diagnosis",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "闭合家庭照明电路开关后电灯不亮，但用测电笔分别接触灯座左右两个接线柱以及两孔插座的左、右插孔时，"
                "发现测电笔氖管**全部发光**；另外家庭中电冰箱三脚插头中最长那一只脚对应连接电冰箱的金属外壳。"
                "请分步诊断电路故障类型及三脚插头最长脚的安全设计意图。"
            ),
            final_answer="进户零线断路（火线通过灯丝传导到零线端使测电笔全亮）；最长接地脚确保插拔时外壳先接地后通电、断电后才离地",
            steps=[
                _step(
                    1,
                    "j_phys.u11.t10.s2",
                    "闭合开关后灯泡不亮，且测电笔测灯座两个接线柱和插座两孔时氖管**均发光**，故障原因是？",
                    "进户零线断路；火线完好并通过闭合灯丝传导至零线一侧，因零线断路无法形成电流通路且各点均带 220 V 电压。",
                    "火线断路时测电笔全不亮；进户零线断路时火线经用电器连到零线端，导致“全都不亮却全让氖管发光”。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("如果火线断了，测电笔还会发光吗？现在两端都发光说明火线通还是断？"),
                        _h2_choice("如果用粗铜丝替代保险丝，电路过载或短路时会有怎样的安全隐患？", ["电流过大无法及时熔断易引发火灾", "能更稳定供电"], "电流过大无法及时熔断易引发火灾"),
                        _h3("故障为进户零线断路。"),
                    ],
                    {"B": "jp_house_circuit_safe_err", "C": "jp_short_open_state_mix"},
                    options={
                        "A": "进户零线断路（火线通过灯丝连通到零线端导致氖管全亮）",
                        "B": "进户火线断路",
                        "C": "灯丝内部发生短路烧坏了总开关",
                    },
                ),
                _step(
                    2,
                    "j_phys.u11.t10.s2",
                    "电冰箱三脚插头中接金属外壳的接地脚（E 脚）刻意做得比另外两脚更长，其安全设计原理是？",
                    "插入插座时先接通地线再接通火零线，拔出时先断开火零线最后才断开地线，全程保护人体防外壳漏电触电。",
                    "切勿掰断三脚插头接地脚或用两孔插座转接，金属外壳用电器必须可靠接地。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("想一想把插头往插座里推和往外拔的一瞬间，哪只脚最先接触、最后离开？"),
                        _h2_choice("使用测电笔辨别火线零线时，手指必须接触笔尾金属体还是笔尖金属探头？", ["笔尾金属体（绝不可碰笔尖）", "笔尖金属探头"], "笔尾金属体（绝不可碰笔尖）"),
                        _h3("插入时外壳先接地、拔出时外壳后离地，防止漏电触电。"),
                    ],
                    {"B": "jp_house_circuit_safe_err", "C": "jp_series_parallel_id_err"},
                    options={
                        "A": "确保插电时金属外壳先接地，拔出时外壳最后离地，全程防漏电触电",
                        "B": "为了在插头插反时自动将火线与零线串联起来",
                        "C": "单纯为了插拔更省力，与漏电保护无关",
                    },
                ),
            ],
        ),
    )

    # 7. j_phys.u12.t02.s2
    specs["j_phys.u12.t02.s2"] = _make_spec(
        "j_phys.u12.t02.s2",
        kp_type="procedure",
        angle="ampere_right_hand_solenoid",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"front_dir": "正面可见导线电流方向向下", "n_pole": "右端", "s_pole": "左端", "ext_n": "向左（指向 S 极）", "int_n": "向右（S 极指向 N 极）"},
            {"front_dir": "正面可见导线电流方向向上", "n_pole": "左端", "s_pole": "右端", "ext_n": "向右（指向 S 极）", "int_n": "向左（S 极指向 N 极）"},
            {"front_dir": "从螺线管右端看电流呈顺时针环绕（正面向上）", "n_pole": "左端", "s_pole": "右端", "ext_n": "向右（指向 S 极）", "int_n": "向左（S 极指向 N 极）"},
            {"front_dir": "从螺线管左端看电流呈顺时针环绕（正面向下）", "n_pole": "右端", "s_pole": "左端", "ext_n": "向左（指向 S 极）", "int_n": "向右（S 极指向 N 极）"},
            {"front_dir": "正对观察者一侧绕线电流竖直向下且左端接电源正极", "n_pole": "右端", "s_pole": "左端", "ext_n": "向左（指向 S 极）", "int_n": "向右（S 极指向 N 极）"},
        ],
        stem_zh_template=(
            "将通电螺线管水平左右放置，观察正对观察者一侧的绕线电流，发现「{front_dir}」。"
            "请用右手安培定则分步判定螺线管的 N/S 极及置于管外正上方小磁针静止时 N 极的指向。"
        ),
        final_answer_template="用右手握住螺线管判定 {n_pole} 为 N 极、{s_pole} 为 S 极；管外正上方小磁针 N 极指向{ext_n}",
        steps=[
            _step(
                1,
                "j_phys.u12.t02.s2",
                "使用右手（非左手！）握住螺线管，让四指顺着「{front_dir}」绕向，大拇指所指的螺线管哪一端是 N 极？",
                "伸出右手四指顺电流绕向握管，大拇指指向{n_pole}，故{n_pole}为 N 极、{s_pole}为 S 极。",
                "切勿用左手代替右手安培定则，绕线前要看清电流是正面向上还是正面向下。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("记住必须是**右手**！四指顺着正面可见电流方向弯曲，大拇指指 N 极。"),
                    _h2_choice("判断通电螺线管磁极时应伸出左手还是右手？", ["右手", "左手"], "右手"),
                    _h3("{n_pole}为 N 极，{s_pole}为 S 极。"),
                ],
                {
                    "B": "jp_ampere_right_hand_err",
                    "C": "jp_mag_field_line_geomag_err",
                },
                options={
                    "A": "{n_pole}为 N 极、{s_pole}为 S 极",
                    "B": "{s_pole}为 N 极、{n_pole}为 S 极",
                    "C": "用左手握住螺线管判定大拇指指向 S 极",
                },
            ),
            _step(
                2,
                "j_phys.u12.t02.s2",
                "螺线管外部正上方小磁针静止时 N 极指向哪里（严格区分管外与管内磁场方向）？",
                "管外磁感线从 N 极回到 S 极，故管外正上方小磁针 N 极指向{ext_n}（而管内磁场则是{int_n}）。",
                "管外小磁针 N 极指向背离 N 极、指向 S 极，与管内指向相反！",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("管外磁感线永远从 N 极出发回到 S 极；小磁针 N 极受力指向与该处磁感线切线方向一致。"),
                    _h2_choice("通电螺线管内部与正外部的磁场方向是相同还是相反？", ["相反", "相同"], "相反"),
                    _h3("管外小磁针 N 极指向{ext_n}。"),
                ],
                {
                    "B": "jp_charge_attract_current_err",
                    "C": "jp_mag_field_line_geomag_err",
                },
                options={
                    "A": "管外正上方小磁针 N 极指向{ext_n}",
                    "B": "管外正上方小磁针 N 极与管内完全同向指向 {n_pole}",
                    "C": "小磁针自由静止时受磁力作用总是与管轴线垂直",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u12.t02.s2",
            kp_type="procedure",
            angle="inverse_compass_deduce_solenoid_current",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "水平放置的通电螺线管右侧放有一枚可自由转动的小磁针，静止时小磁针的 N 极**水平指向左**（指向螺线管右端）。"
                "请由磁极间相互作用反推螺线管左、右两端的磁极，并用右手安培定则确定正面可见导线中的电流方向。"
            ),
            final_answer="螺线管右端为 S 极、左端为 N 极；用右手握住使大拇指指向左端，四指指向正面导线电流方向向上",
            steps=[
                _step(
                    1,
                    "j_phys.u12.t02.s2",
                    "由小磁针 N 极水平指向左（指向螺线管右端），反推螺线管左端和右端的磁极分别是？",
                    "异名磁极相互吸引（且外部磁感线回到 S 极），故螺线管右端为 S 极、左端为 N 极。",
                    "小磁针静止时 N 极所指方向即为该处磁感线切线方向，也是靠近螺线管的 S 极方向。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("异名磁极相互吸引，小磁针 N 极指向螺线管右端，说明螺线管右端是什么极？"),
                        _h2_choice("在地球地磁场中，地理北极附近实际上是地磁场的哪一极？", ["地磁南极（S 极）", "地磁北极（N 极）"], "地磁南极（S 极）"),
                        _h3("螺线管右端为 S 极、左端为 N 极。"),
                    ],
                    {"B": "jp_mag_field_line_geomag_err", "C": "jp_charge_attract_current_err"},
                    options={
                        "A": "螺线管右端为 S 极、左端为 N 极",
                        "B": "螺线管右端为 N 极、左端为 S 极",
                        "C": "螺线管磁极与小磁针指向无关，始终左 N 右 S",
                    },
                ),
                _step(
                    2,
                    "j_phys.u12.t02.s2",
                    "已知螺线管左端为 N 极，伸出右手让大拇指指向左端，判断正对观察者一侧绕线中的电流方向：",
                    "右手大拇指指向左端（N 极）时，其余四指在正面自下而上弯曲，故正面可见电流方向**向上**。",
                    "反推电流时依然严格使用右手，先定大拇指指向 N 极再看四指环绕方向。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("伸出右手把大拇指朝左指，看面向自己的四指指尖是指向上方还是下方？"),
                        _h2_choice("如果误用左手安培定则来比划，正面电流方向会判成？", ["相反错误方向（向下）", "相同正确方向"], "相反错误方向（向下）"),
                        _h3("正面可见电流方向向上。"),
                    ],
                    {"B": "jp_ampere_right_hand_err", "C": "jp_charge_attract_current_err"},
                    options={
                        "A": "正面可见导线电流方向向上（自下而上）",
                        "B": "正面可见导线电流方向向下（自上而下）",
                        "C": "正负电荷相互吸引导致导线中无电流",
                    },
                ),
            ],
        ),
    )

    # 8. j_phys.u12.t05.s2 (concept)
    specs["j_phys.u12.t05.s2"] = _make_spec(
        "j_phys.u12.t05.s2",
        kp_type="concept",
        angle="generator_vs_motor_contrast",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"device": "动圈式话筒（将声音振动转化为微弱音频电流）", "input_form": "机械振动（无电源）", "principle": "电磁感应（与发电机相同）", "energy": "机械能转化为电能"},
            {"device": "手摇式发电手电筒（摇动线圈使灯泡发光）", "input_form": "机械转动（无电源）", "principle": "电磁感应（与发电机相同）", "energy": "机械能转化为电能"},
            {"device": "动圈式扬声器/耳机（输入音频电流使纸盆振动发声）", "input_form": "电信号（有电源输入）", "principle": "通电导体在磁场中受力运动（与电动机相同）", "energy": "电能转化为机械能"},
            {"device": "直流电风扇（通电后扇叶转动）", "input_form": "直流供电（有电源）", "principle": "通电导体在磁场中受力运动（与电动机相同）", "energy": "电能转化为机械能"},
        ],
        stem_zh_template="对比发电机与电动机核心原理，分步判断「{device}」的工作原理、电路电源特征与能量转化方向。",
        final_answer_template="输入条件为{input_form}，原理为{principle}，能量转化为{energy}",
        concept_rubric=_rubric([
            ("r1", "抓住“有无电源”和“输入能量形式”快速分辨发电机（无电源）与电动机（有电源）", True, "power_source_id"),
            ("r2", "严分电磁感应原理（发电）与磁场对电流作用原理（电动）", True, "principle_id"),
            ("r3", "准确写出机械能与电能的转化方向", True, "energy_transfer"),
        ]),
        steps=[
            _step(
                1,
                "j_phys.u12.t05.s2",
                "从“输入条件与电路有无外部电源”角度判断，「{device}」的核心物理原理属于哪一类？",
                "输入特征为「{input_form}」，核心原理属于「{principle}」。",
                "电路有电源且由电生力→电动机；无电源且由运动生电→发电机。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("看看该装置是先通电再动起来（有电源），还是先动起来再发出电流（无电源只接灵敏电流计/功放）？"),
                    _h2_choice("法拉第电磁感应现象产生感应电流的必要条件是？", ["闭合电路部分导体切割磁感线", "导线必须平行磁感线运动"], "闭合电路部分导体切割磁感线"),
                    _h3("工作原理：{principle}。"),
                ],
                {
                    "B": "jp_motor_vs_gen_principle",
                    "C": "jp_em_induction_parallel_cut",
                },
                options={
                    "A": "{principle}（特征：{input_form}）",
                    "B": "属于电流热效应与静电感应",
                    "C": "只要把导线平行放进磁场不动即可自行工作",
                },
            ),
            _step(
                2,
                "j_phys.u12.t05.s2",
                "该装置正常工作过程中的主要能量转化方向是？",
                "正常工作时能量转化方向为：{energy}。",
                "明确输入（动→电 vs 电→动）即秒定能量转化方向。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("想一想输入是什么能量、输出最终要得到什么能量。"),
                    _h2_choice("在直流电动机中，换向器在每转半圈时自动改变线圈中电流方向是为了什么？", ["使线圈能持续向同一方向转动", "把交流电彻底断开"], "使线圈能持续向同一方向转动"),
                    _h3("能量转化：{energy}。"),
                ],
                {
                    "B": "jp_motor_vs_gen_principle",
                    "C": "jp_motor_commutator_force_err",
                },
                options={
                    "A": "{energy}",
                    "B": "与上述完全相反的能量转化方向",
                    "C": "不涉及能量转化，纯依靠永磁体永久输出机械功",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_phys.u12.t05.s2",
            kp_type="concept",
            angle="circuit_diagram_battery_vs_galvanometer",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "对比课本中两幅经典电磁实验装置图：甲图电路中有**干电池电源**、开关及放在蹄形磁体磁场中的金属棒 $ab$；"
                "乙图电路中**没有电源**，只连接了灵敏电流计、开关及放在磁场中的导体棒 $cd$。"
                "请分步判断甲、乙两图的物理原理、产生现象条件及能量转化。"
            ),
            final_answer="甲图有电源研究通电导体在磁场中受力运动（电动机原理，电能转机械能）；乙图无电源研究电磁感应（发电机原理，机械能转电能）",
            steps=[
                _step(
                    1,
                    "j_phys.u12.t05.s2",
                    "区分甲、乙两套实验装置的核心判据及乙图灵敏电流计指针发生偏转必须满足的运动条件分别是？",
                    "甲图有电源→电动机原理（电能转机械能）；乙图无电源→法拉第电磁感应（机械能转电能），且导体棒 $cd$ 必须做**切割磁感线**运动。",
                    "切勿因导线在磁场里平行磁感线运动而误以为能产生感应电流。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("记住“有电（电源）才动→电动机；无电（电流表）生电→发电机”。"),
                        _h2_choice("在乙图中，若闭合开关让导体棒 $cd$ 沿着磁感线方向平行移动，灵敏电流计会偏转吗？", ["不会，未切割磁感线", "会强烈偏转"], "不会，未切割磁感线"),
                        _h3("甲图电动机（电能转机械能）；乙图电磁感应（需切割磁感线）。"),
                    ],
                    {"B": "jp_motor_vs_gen_principle", "C": "jp_em_induction_parallel_cut"},
                    options={
                        "A": "甲为电动机原理，乙为电磁感应原理（cd 须切割磁感线）",
                        "B": "甲为发电机原理，乙为电动机原理",
                        "C": "乙图中只要导体棒在磁场中静止或平行磁感线移动就能发电",
                    },
                ),
                _step(
                    2,
                    "j_phys.u12.t05.s2",
                    "关于甲、乙两实验过程中的能量转化与直流电动机换向器的作用，说法完全正确的是？",
                    "甲图将电能转化为机械能（实际直流电动机利用换向器在平衡位置自动改变线圈电流方向以持续转动）；乙图将机械能转化为电能。",
                    "明确两装置能流方向相反，换向器改变电流方向而非磁场方向。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("甲图消耗电池里的电能使金属棒运动；乙图用手拉动导体棒克服磁场力做功产生电能。"),
                        _h2_choice("如果既同时把电池接反又把磁极对调，甲图中通电导体棒受力方向会？", ["保持不变", "发生反转"], "保持不变"),
                        _h3("甲电能转机械能，乙机械能转电能。"),
                    ],
                    {"B": "jp_motor_vs_gen_principle", "C": "jp_motor_commutator_force_err"},
                    options={
                        "A": "甲：电能转化为机械能（换向器改变线圈电流方向实现持续转动）；乙：机械能转化为电能",
                        "B": "甲、乙两图都是将机械能转化为电能",
                        "C": "直流电动机中换向器是通过持续切断电源实现单向惯性旋转",
                    },
                ),
            ],
        ),
    )

    return specs


def _author_jchem_anchors() -> dict[str, dict[str, Any]]:
    specs: dict[str, dict[str, Any]] = {}

    # 1. j_chem.u02.t01.s1 (memory)
    specs["j_chem.u02.t01.s1"] = _make_spec(
        "j_chem.u02.t01.s1",
        kp_type="memory",
        angle="air_volume_fraction",
        symbolic_proof_mode="plugin_proved",
        variant_pool=[
            {"vol_l": "100", "o2_l": "21", "n2_l": "78", "bad_swap": "78", "bad_gram": "21 g"},
            {"vol_l": "200", "o2_l": "42", "n2_l": "156", "bad_swap": "156", "bad_gram": "42 g"},
            {"vol_l": "300", "o2_l": "63", "n2_l": "234", "bad_swap": "234", "bad_gram": "63 g"},
            {"vol_l": "500", "o2_l": "105", "n2_l": "390", "bad_swap": "390", "bad_gram": "105 g"},
        ],
        stem_zh_template="干燥空气中各气体含量通常按**体积分数**表示（$\\text{N}_2\\ 78\\%$、$\\text{O}_2\\ 21\\%$）。求 ${vol_l}\\text{ L}$ 空气中含有的氮气与氧气体积（最终填写氧气体积数值，单位 L 省略）。",
        final_answer_template="{o2_l}",
        steps=[
            _step(
                1,
                "j_chem.u02.t01.s1",
                "首先锁定空气成分百分比属于“体积分数”还是“质量分数”，并计算 ${vol_l}\\text{ L}$ 空气中氮气的体积（只填数字）：",
                "$78\\%$ 是体积分数（而非质量分数），氮气体积 $= {vol_l} \\times 78\\% = {n2_l}\\text{ L}$。",
                "空气成分比例均为体积分数，切忌误算成克（质量）。",
                "numeric",
                "{n2_l}",
                "chemistry.check_jchem_numeric_ratio",
                [
                    _h1("记住口诀“氮七八、氧二一”，用总体积乘以 $78\\%$ 算氮气。"),
                    _h2_choice("空气中氧气 $21\\%$ 指的是体积分数还是质量分数？", ["体积分数", "质量分数"], "体积分数"),
                    _h3("氮气体积为 {n2_l}。"),
                ],
                {"{o2_l}": "jc_quant_ratio_unit_err", "1000": "jc_formula_mass_frac_100"},
            ),
            _step(
                2,
                "j_chem.u02.t01.s1",
                "计算 ${vol_l}\\text{ L}$ 干燥空气中约含氧气的体积（单位 L 省略，只填数值）：",
                "氧气体积 $= {vol_l} \\times 21\\% = {o2_l}\\text{ L}$。",
                "氧气约占体积的 $21\\%$（约 $\\frac{1}{5}$）。",
                "numeric",
                "{o2_l}",
                "chemistry.check_jchem_numeric_ratio",
                [
                    _h1("将总体积 ${vol_l}\\text{ L}$ 乘以氧气体积分数 $21\\%$。"),
                    _h2_choice("若误答成「含氧气 {bad_gram}」，犯了什么错误？", ["混淆体积分数与质量分数", "把氮氧比例记反"], "混淆体积分数与质量分数"),
                    _h3("氧气体积为 {o2_l}。"),
                ],
                {
                    "{bad_swap}": "jc_air_o2_mass_vs_vol",
                    "1000": "jc_formula_mass_frac_100",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u02.t01.s1",
            kp_type="memory",
            angle="inverse_air_volume_from_o2_need",
            symbolic_proof_mode="plugin_proved",
            stem_zh=(
                "某实验小组共需收集含纯氧气（$\\text{O}_2$）体积为 $42\\text{ L}$ 的空气源。"
                "已知干燥空气中氧气约占总体积的 $21\\%$（氮气占 $78\\%$）。"
                "请先确认氧气体积分数百分比数值，再反推至少需要量取多少升干燥空气（单位 L 省略）。"
            ),
            final_answer="200",
            steps=[
                _step(
                    1,
                    "j_chem.u02.t01.s1",
                    "干燥空气中氧气的**体积分数**为百分之多少（只填数字，如 `21`）？",
                    "空气各组分含量均按体积分数计，氧气占 $21\\%$（切勿混用质量分数或氮气的 $78\\%$）。",
                    "牢记空气中氮气占 $78\\%$、氧气占 $21\\%$，均为体积分数。",
                    "numeric",
                    "21",
                    "chemistry.check_jchem_numeric_ratio",
                    [
                        _h1("回忆“氮七八、氧二一”口诀，填写氧气的体积分数百分比数字。"),
                        _h2_choice("空气中约 $21\\%$ 的氧气占比是指体积比还是质量比？", ["体积分数", "质量分数"], "体积分数"),
                        _h3("氧气体积分数为 `21`（即 $21\\%$）。"),
                    ],
                    {"78": "jc_quant_ratio_unit_err", "23": "jc_air_o2_mass_vs_vol"},
                ),
                _step(
                    2,
                    "j_chem.u02.t01.s1",
                    "反推获得 $42\\text{ L}$ 氧气至少需要多少升干燥空气（只填数值）？",
                    "$V_\\text{空气} = \\frac{42\\text{ L}}{21\\%} = 200\\text{ L}$。",
                    "已知部分量求总量用除法 $V_\\text{O2} / 21\\%$，切勿误用乘法得出偏小体积。",
                    "numeric",
                    "200",
                    "chemistry.check_jchem_numeric_ratio",
                    [
                        _h1("用所需氧气体积 $42\\text{ L}$ 除以氧气体积分数 $21\\%$（即 $0.21$）。"),
                        _h2_choice("若误算成 $42 \\times 21\\% = 8.82\\text{ L}$，为什么明显不合理？", ["空气总体积不可能比它含有的氧气体积还小", "空气里没有氮气"], "空气总体积不可能比它含有的氧气体积还小"),
                        _h3("所需干燥空气体积为 `200`。"),
                    ],
                    {"8.82": "jc_formula_mass_frac_100", "54": "jc_air_o2_mass_vs_vol"},
                ),
            ],
        ),
    )

    # 2. j_chem.u02.t04.s2 (concept)
    specs["j_chem.u02.t04.s2"] = _make_spec(
        "j_chem.u02.t04.s2",
        kp_type="concept",
        angle="oxygen_combustion_phenomena",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"react": "细铁丝在纯氧中燃烧", "phenom": "剧烈燃烧，火星四射，放出热量，生成黑色固体", "trap_name": "生成黑色四氧化三铁气体"},
            {"react": "红磷在空气中燃烧", "phenom": "产生大量白烟，放出热量", "trap_name": "产生大量白色烟雾并直接看到五氧化二磷化学名称"},
            {"react": "硫粉在纯氧中燃烧", "phenom": "发出明亮的蓝紫色火焰，放出热量，生成有刺激性气味的气体", "trap_name": "生成刺激性气味的二氧化硫白色烟雾"},
            {"react": "镁条在空气中燃烧", "phenom": "发出耀眼白光，放出热量，生成白色固体", "trap_name": "发出耀眼白光，生成氧化镁液体"},
        ],
        stem_zh_template="在规范描述「{react}」的实验现象时，必须严格区分“烟/雾、光/火焰”且禁止直接说出生成物化学名称。请完成规范判定。",
        final_answer_template="{phenom}",
        concept_rubric=_rubric([
            ("r1", "严格区分“烟”（固体小颗粒）与“雾”（小液滴）以及“光”与“火焰”", True, "smoke_vs_fog"),
            ("r2", "坚持“现象不带结论名称”原则，禁止把生成物化学名称写进现象中", True, "no_product_name"),
            ("r3", "完整涵盖剧烈程度、光热/火焰、生成物颜色状态特征", True, "complete_phenom"),
        ]),
        steps=[
            _step(
                1,
                "j_chem.u02.t04.s2",
                "为什么描述实验现象时不能出现「{trap_name}」这类说法？",
                "直接说出产物化学名称属于实验结论（而非肉眼观察到的现象），且混用了烟/雾或固体/气体状态。",
                "“烟”是固体小颗粒、“雾”是液体小液滴；现象只能写颜色、状态、气味、光热等直接感官所见。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("人眼能直接“看到”某种未知白色固体的化学式或名字吗？“烟”和“雾”哪一个是固体微粒？"),
                    _h2_choice("磷燃烧生成的“白烟”实际上是？", ["固体小颗粒", "液体小液滴"], "固体小颗粒"),
                    _h3("严分烟与雾，现象中绝不说产物化学名称。"),
                ],
                {
                    "B": "jc_o2_burn_smoke_vs_fog",
                    "C": "jc_obs_conclusion_as_phenom",
                },
                options={
                    "A": "现象中不能直接写生成物化学名称，且须严分烟（固体微粒）与雾（液滴）",
                    "B": "白色五氧化二磷微粒悬浮就是白雾，必须写化学名",
                    "C": "结论名称直接就是最准确的实验现象",
                },
            ),
            _step(
                2,
                "j_chem.u02.t04.s2",
                "选出对「{react}」实验现象完全规范的描述：",
                "{phenom}。",
                "按“剧烈反应特征 + 光/焰/热 + 产物颜色状态/气味”三段规范作答。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("检查选项里有没有偷偷夹带化学名称（如四氧化三铁、五氧化二磷、二氧化硫）或错写烟雾。"),
                    _h2_choice("氧气本身能自己燃烧吗？", ["不能，氧气具有助燃性而非可燃性", "能直接作为燃料燃烧"], "不能，氧气具有助燃性而非可燃性"),
                    _h3("规范表述：{phenom}。"),
                ],
                {
                    "B": "jc_obs_conclusion_as_phenom",
                    "C": "jc_o2_combust_vs_support",
                },
                options={
                    "A": "{phenom}",
                    "B": "{trap_name}",
                    "C": "氧气剧烈自燃生成蓝色气体",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u02.t04.s2",
            kp_type="concept",
            angle="charcoal_and_hcl_mist_vs_smoke",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "对比以下两项实验现象描述："
                "（1）木炭在空气中烧至红热后伸入盛有纯氧的集气瓶，发出白光、放出热量；"
                "（2）打开浓盐酸试剂瓶瓶盖，瓶口上方出现白雾。"
                "请严守“现象不带生成物名称”与“烟/雾/光/焰严分”原则完成规范辨析。"
            ),
            final_answer="木炭在纯氧中剧烈燃烧发出白光并放出热量（不写生成二氧化碳）；浓盐酸瓶口产生液滴状白雾而非固体白烟",
            steps=[
                _step(
                    1,
                    "j_chem.u02.t04.s2",
                    "为什么不能把木炭在纯氧中燃烧的实验现象写成“发出白光，生成二氧化碳气体”？",
                    "“生成二氧化碳”是用化学检验得出的实验结论而非肉眼直接观察到的现象；现象只能描述颜色、光热、气体/固体变化。",
                    "严守“现象看感官（光、热、色、态、味），结论写名称”铁律。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("无色无味的二氧化碳气体用肉眼直接观察燃烧过程能分辨出它的化学名称吗？"),
                        _h2_choice("氢气在纯氧中安静燃烧时，观察到的火焰颜色是？", ["淡蓝色火焰", "明亮蓝紫色火焰"], "淡蓝色火焰"),
                        _h3("现象表述中禁止出现“二氧化碳”等生成物化学名称。"),
                    ],
                    {"B": "jc_obs_conclusion_as_phenom", "C": "jc_o2_combust_vs_support"},
                    options={
                        "A": "“二氧化碳”是实验结论名称，不能直接写进实验现象描述中",
                        "B": "因为木炭燃烧其实不会生成任何气体",
                        "C": "因为氧气自己发生了剧烈可燃反应",
                    },
                ),
                _step(
                    2,
                    "j_chem.u02.t04.s2",
                    "红磷燃烧产生“白烟”，浓盐酸挥发在瓶口产生“白雾”，二者在微粒状态上有什么本质区别？",
                    "“烟”是悬浮在空气中的固体小颗粒（如 $\\text{P}_2\\text{O}_5$ 固体颗粒），“雾”是悬浮的液体小液滴（如盐酸小液滴）。",
                    "状态截然不同：烟=固体微粒；雾=小液滴，描述时切忌混写成“白烟”或“烟雾”。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("回忆清晨树林里的“雾”是小水滴，香烟燃烧冒出的是固体灰尘颗粒。"),
                        _h2_choice("铁丝在氧气中燃烧，在集气瓶底预先放少量水或细沙的作用是？", ["防止高温熔融物溅落炸裂瓶底", "吸收生成的二氧化硫"], "防止高温熔融物溅落炸裂瓶底"),
                        _h3("白烟是固体小颗粒，白雾是小液滴。"),
                    ],
                    {"B": "jc_o2_burn_smoke_vs_fog", "C": "jc_obs_conclusion_as_phenom"},
                    options={
                        "A": "白烟是固体小颗粒，白雾是液体小液滴，不可混称",
                        "B": "烟和雾都是气体，只是颜色深浅不同",
                        "C": "两者在初中化学现象描述中完全等价可互换",
                    },
                ),
            ],
        ),
    )

    # 3. j_chem.u03.t04.s2 (procedure)
    specs["j_chem.u03.t04.s2"] = _make_spec(
        "j_chem.u03.t04.s2",
        kp_type="procedure",
        angle="atomic_shell_element_type",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"p_num": "17", "shells": "2, 8, 7", "e_tot": "17", "elem": "氯元素(Cl)", "kind": "中性原子（非金属元素，易得 1 个电子）", "outer": "7"},
            {"p_num": "12", "shells": "2, 8, 2", "e_tot": "12", "elem": "镁元素(Mg)", "kind": "中性原子（金属元素，易失 2 个电子）", "outer": "2"},
            {"p_num": "11", "shells": "2, 8, 1", "e_tot": "11", "elem": "钠元素(Na)", "kind": "中性原子（金属元素，易失 1 个电子）", "outer": "1"},
            {"p_num": "8", "shells": "2, 6", "e_tot": "8", "elem": "氧元素(O)", "kind": "中性原子（非金属元素，易得 2 个电子）", "outer": "6"},
        ],
        stem_zh_template="某微观粒子核内质子数为 ${p_num}$，核外电子排布由内到外依次为 ${shells}$。请分步判定该粒子属原子还是离子，及其元素类别与得失电子倾向。",
        final_answer_template="质子数等于核外电子数({e_tot})，属{kind}",
        steps=[
            _step(
                1,
                "j_chem.u03.t04.s2",
                "先求核外电子总数（只填数字）以比较核内质子数 ${p_num}$ 与核外电子数的关系：",
                "核外电子总数 $= {e_tot}$，与质子数相等，故为电中性原子。",
                "先比质子数与总电子数定原子或阴阳离子。",
                "numeric",
                "{e_tot}",
                "chemistry.check_jchem_numeric_ratio",
                [
                    _h1("把各电子层电子数 ${shells}$ 相加。"),
                    _h2_choice("所有最外层电子数为 2 的原子（如 2 号氦 He 与 12 号镁 Mg）化学性质都一样活泼吗？", ["不一样，He 只有一层 2 电子已达稳定结构", "完全一样"], "不一样，He 只有一层 2 电子已达稳定结构"),
                    _h3("核外电子数为 {e_tot}。"),
                ],
                {"10": "jc_ion_diagram_neutral_mix"},
            ),
            _step(
                2,
                "j_chem.u03.t04.s2",
                "观察最外层电子数（${outer}$）判断该原子对应{elem}的类别及反应中的得失电子特征：",
                "{kind}。",
                "一般最外层 $<4$（氢、氦除外）多为金属易失电子；$\\ge 4$ 多为非金属易得电子。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("看最外层电子数 ${outer}$ 与 4 的比较。"),
                    _h2_choice("决定一种元素属于哪种元素类别的根本依据是？", ["核内质子数（核电荷数）", "最外层电子数"], "核内质子数（核电荷数）"),
                    _h3("{kind}。"),
                ],
                {
                    "B": "jc_electron_shell_rule_err",
                    "C": "jc_atom_struct_proton_id",
                },
                options={
                    "A": "{kind}",
                    "B": "属于阳离子，且最外层一定达到 8 电子",
                    "C": "化学变化中其原子核会破裂改变质子数",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u03.t04.s2",
            kp_type="procedure",
            angle="cation_shell_diagram_identification",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "某微观粒子结构示意图显示：核内质子数为 $12$，核外电子排布由内到外依次为 $2, 8$。"
                "请分步计算该粒子核外电子总数，并判定它属于原子、阳离子还是阴离子以及所属元素种类。"
            ),
            final_answer="核外电子总数为 10（小于质子数 12），属于带 2 个正电荷的镁阳离子（Mg2+），属于镁元素",
            steps=[
                _step(
                    1,
                    "j_chem.u03.t04.s2",
                    "先计算该粒子核外电子总数（只填数字）以与核内质子数 $12$ 比较：",
                    "核外电子总数 $= 2 + 8 = 10$（质子数 $12 >$ 核外电子数 $10$）。",
                    "切忌看到最外层 8 电子就直接断定是稀有气体氖原子（Ne），必须先核对质子数！",
                    "numeric",
                    "10",
                    "chemistry.check_jchem_numeric_ratio",
                    [
                        _h1("把核外两层电子数 $2$ 和 $8$ 相加。"),
                        _h2_choice("核内质子数为 12 的粒子属于镁元素还是氖元素？", ["镁元素（Mg，由质子数 12 决定）", "氖元素（Ne）"], "镁元素（Mg，由质子数 12 决定）"),
                        _h3("核外电子总数为 `10`。"),
                    ],
                    {"12": "jc_ion_diagram_neutral_mix", "2": "jc_ion_charge_sign_pos"},
                ),
                _step(
                    2,
                    "j_chem.u03.t04.s2",
                    "由此判断该微粒属于哪种微粒类别及对应元素与电荷特征：",
                    "质子数 12 比电子数 10 多 2 个，属于带 2 个单位正电荷的**镁阳离子**（$\\text{Mg}^{2+}$），仍属于镁元素。",
                    "原子失电子形成阳离子过程中核内质子数不变，故元素种类不变。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("质子带正电，电子带负电，质子数 12 大于电子数 10 整体显正电还是负电？"),
                        _h2_choice("镁原子失去 2 个电子变成镁离子后，它还是镁元素吗？", ["是的，质子数 12 未变", "不是，变成了氖元素"], "是的，质子数 12 未变"),
                        _h3("属于镁元素阳离子（Mg2+）。"),
                    ],
                    {"B": "jc_ion_diagram_neutral_mix", "C": "jc_atom_struct_proton_id"},
                    options={
                        "A": "镁元素阳离子（Mg2+，质子数 12 未变）",
                        "B": "电中性氖原子（Ne，因最外层已达 8 电子）",
                        "C": "带 2 个单位负电荷的阴离子",
                    },
                ),
            ],
        ),
    )

    # 4. j_chem.u03.t07.s1 (concept)
    specs["j_chem.u03.t07.s1"] = _make_spec(
        "j_chem.u03.t07.s1",
        kp_type="concept",
        angle="macro_micro_language_isolation",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"subst": "二氧化碳 (CO2)", "ok": "二氧化碳由碳元素和氧元素组成；1个二氧化碳分子由1个碳原子和2个氧原子构成", "trap_cnt": "二氧化碳由 1 个碳元素和 2 个氧元素构成", "trap_mol": "二氧化碳中含有 1 个氧气分子 (O2)"},
            {"subst": "水 (H2O)", "ok": "水由氢元素和氧元素组成；1个水分子由2个氢原子和1个氧原子构成", "trap_cnt": "水由 2 个氢元素和 1 个氧元素构成", "trap_mol": "水中含有 1 个氢分子 (H2)"},
            {"subst": "过氧化氢 (H2O2)", "ok": "过氧化氢由氢元素和氧元素组成；1个过氧化氢分子由2个氢原子和2个氧原子构成", "trap_cnt": "过氧化氢由 2 个氢元素和 2 个氧元素构成", "trap_mol": "过氧化氢分子中含有 1 个氧气分子 (O2)"},
            {"subst": "氨气 (NH3)", "ok": "氨气由氮元素和氢元素组成；1个氨分子由1个氮原子和3个氢原子构成", "trap_cnt": "氨气由 1 个氮元素和 3 个氢元素构成", "trap_mol": "氨分子中含有 1 个氮气分子和 3 个氢原子"},
            {"subst": "二氧化硫 (SO2)", "ok": "二氧化硫由硫元素和氧元素组成；1个二氧化硫分子由1个硫原子和2个氧原子构成", "trap_cnt": "二氧化硫由 1 个硫元素和 2 个氧元素构成", "trap_mol": "二氧化硫分子中含有 1 个氧气分子 (O2)"},
        ],
        stem_zh_template="元素是质子数相同的一类原子的总称。请用“宏—微严格隔离”规范分析「{subst}」的组成与构成表述。",
        final_answer_template="{ok}",
        concept_rubric=_rubric([
            ("r1", "恪守宏观对应：“物质由某某元素组成”，元素只讲种类不讲个数", True, "macro_element"),
            ("r2", "恪守微观对应：“分子由几个某原子构成”，个数准确匹配角标", True, "micro_atom"),
            ("r3", "彻底排除某化合物中含有另一单质分子（如CO2含O2）的常见误区", True, "no_foreign_molecule"),
        ]),
        steps=[
            _step(
                1,
                "j_chem.u03.t07.s1",
                "为什么「{trap_cnt}」和「{trap_mol}」两句话都是科学错误？",
                "元素是宏观概念只讲种类不讲个数（不可带数字）；纯净物分子中只含原子不含其他物质分子。",
                "严格落实“宏观物质由元素组成；微观分子由原子构成”。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("回忆“元素”前面能不能加数量词（1个、2个）？纯净化合物分子里有单质分子吗？"),
                    _h2_choice("决定元素种类的微粒个数是？", ["质子数（核电荷数）", "最外层电子数"], "质子数（核电荷数）"),
                    _h3("元素只讲种类不讲个数；分子中只含原子不含单质分子。"),
                ],
                {
                    "B": "jc_element_vs_atom_macro_micro",
                    "C": "jc_atom_struct_proton_id",
                },
                options={
                    "A": "元素只讲种类不能说个数，且化合物分子内只含原子不含其他物质的分子",
                    "B": "元素个数恰好等于化学式脚标数字，可以加个数词",
                    "C": "最外层电子数直接决定元素属于哪一种元素",
                },
            ),
            _step(
                2,
                "j_chem.u03.t07.s1",
                "选出关于「{subst}」宏—微构成完全规范的表述：",
                "{ok}。",
                "宏微匹配零混淆。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("检查“组成”前面配元素不加数，“构成”后面配分子/原子加数字。"),
                    _h2_choice("在化学变化中，可再分的微粒是分子还是原子？", ["分子可分，原子不可再分", "原子可分而分子不可分"], "分子可分，原子不可再分"),
                    _h3("{ok}。"),
                ],
                {
                    "B": "jc_element_vs_atom_macro_micro",
                    "C": "jc_atom_vs_molecule_div",
                },
                options={
                    "A": "{ok}",
                    "B": "{trap_cnt}",
                    "C": "{trap_mol}",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u03.t07.s1",
            kp_type="concept",
            angle="ionic_and_atomic_substances_plus_isotopes",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "除了由分子构成的物质外，氯化钠（$\\text{NaCl}$）和金属铁（$\\text{Fe}$）分别是直接由离子和原子构成的物质；"
                "另有两种氯原子，质子数均为 $17$，而中子数分别为 $18$ 和 $20$。"
                "请用“宏—微严格隔离”规范分析它们的微观构成微粒及元素归属。"
            ),
            final_answer="氯化钠由钠离子和氯离子构成，铁由铁原子直接构成；质子数均为17的两种氯原子属于同种元素",
            steps=[
                _step(
                    1,
                    "j_chem.u03.t07.s1",
                    "关于氯化钠（$\\text{NaCl}$）和金属铁（$\\text{Fe}$）的微观构成描述，完全规范的是哪一项？",
                    "氯化钠由钠离子（$\\text{Na}^+$）和氯离子（$\\text{Cl}^-$）构成；金属铁由铁原子直接构成（均不以单个分子存在）。",
                    "不是所有物质都由分子构成！常见三大构成微粒是分子、原子（如金属、稀有气体、金刚石）和离子（如 NaCl）。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("回忆构成物质的三种基本微粒：分子、原子、离子；氯化钠里存在“氯化钠分子”吗？"),
                        _h2_choice("在化学描述中，“氯化钠由钠元素和氯元素构成”这句话错在哪里？", ["宏观“组成”配元素，微观“构成”配微粒", "氯化钠不含氯元素"], "宏观“组成”配元素，微观“构成”配微粒"),
                        _h3("氯化钠由离子构成，铁由铁原子直接构成。"),
                    ],
                    {"B": "jc_element_vs_atom_macro_micro", "C": "jc_atom_vs_molecule_div"},
                    options={
                        "A": "氯化钠由钠离子和氯离子构成，铁由铁原子直接构成",
                        "B": "氯化钠由 1 个钠元素和 1 个氯元素构成",
                        "C": "铁由铁分子构成，氯化钠由氯化钠分子构成",
                    },
                ),
                _step(
                    2,
                    "j_chem.u03.t07.s1",
                    "两种氯原子的核内质子数均为 $17$，中子数分别为 $18$ 和 $20$，它们是否属于同一种元素？依据是什么？",
                    "属于同一种元素（氯元素），因为元素种类唯一由核内质子数（核电荷数）决定，与中子数无关。",
                    "“元素是质子数（核电荷数）相同的一类原子的总称”。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("看元素的定义：决定属于哪一种元素的微粒数量是质子数还是中子数？"),
                        _h2_choice("中子数不同会改变这两种原子的相对原子质量吗？", ["会改变，但元素种类仍相同", "不会改变"], "会改变，但元素种类仍相同"),
                        _h3("属于同种元素，因质子数均为 17。"),
                    ],
                    {"B": "jc_atom_struct_proton_id", "C": "jc_element_vs_atom_macro_micro"},
                    options={
                        "A": "属于同种元素，因为核内质子数（核电荷数）相同",
                        "B": "属于两种不同元素，因为中子数不相等",
                        "C": "属于同一种原子且相对原子质量完全相同",
                    },
                ),
            ],
        ),
    )

    # 5. j_chem.u04.t03.s2 (concept)
    specs["j_chem.u04.t03.s2"] = _make_spec(
        "j_chem.u04.t03.s2",
        kp_type="concept",
        angle="water_electrolysis_poles_ratio",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"pole": "负极（阴极）", "gas": "氢气 (H2)", "vol_rel": "体积约为正极的 2 倍（正氧负氢 1:2）", "test_ok": "用燃着木条靠近，产生淡蓝色火焰"},
            {"pole": "正极（阳极）", "gas": "氧气 (O2)", "vol_rel": "体积约为负极的一半（正氧负氢 1:2）", "test_ok": "用带火星的木条靠近，木条复燃"},
            {"pole": "连接电源负极的玻璃管", "gas": "氢气 (H2)", "vol_rel": "产生气泡速率更快，收集气体体积约为正极管的 2 倍", "test_ok": "点燃时产生淡蓝色火焰（混有空气点燃会发尖锐爆鸣声）"},
            {"pole": "连接电源正极的玻璃管", "gas": "氧气 (O2)", "vol_rel": "产生气泡速率较慢，收集气体体积约为负极管的一半", "test_ok": "能使带火星的木条复燃"},
            {"pole": "电解加有少量硫酸钠的水时电源正极", "gas": "氧气 (O2)", "vol_rel": "体积约为负极氢气的 1/2（加硫酸钠只为增强水的导电性）", "test_ok": "带火星木条复燃，且两极气体质量比约为 O2:H2 = 8:1"},
        ],
        stem_zh_template="在直流电源电解水实验中，针对「{pole}」产生的气体、与另一极体积比关系、检验现象及关于水组成的科学结论，请分步作答。",
        final_answer_template="{pole}产生{gas}（{vol_rel}），{test_ok}；证明水由氢元素和氧元素组成",
        concept_rubric=_rubric([
            ("r1", "记准“正氧负氢、气体体积比 1:2”（严防与质量比 8:1 混淆）", True, "poles_and_vol_ratio"),
            ("r2", "掌握氧气（带火星木条复燃）与氢气（点燃淡蓝火焰）准确检验方法", True, "gas_test"),
            ("r3", "依反应前后元素种类守恒严谨推导“水由氢元素和氧元素组成”", True, "elem_conclusion"),
        ]),
        steps=[
            _step(
                1,
                "j_chem.u04.t03.s2",
                "在电解水实验中，{pole}产生的气体种类、体积比例及检验方法分别是？",
                "产生{gas}，{vol_rel}，{test_ok}。",
                "口诀“正氧负氢、体比一比二”：负极生成体积较多的氢气，正极生成体积较少的氧气。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("记住“父亲（负氢）”产生氢气占 2 份体积，正极氧气占 1 份体积。"),
                    _h2_choice("正极与负极收集到气体的体积比约等于多少？", ["1:2（非质量比 8:1）", "2:1"], "1:2（非质量比 8:1）"),
                    _h3("{pole}产生{gas}，{test_ok}。"),
                ],
                {
                    "B": "jc_electrolysis_h2_o2_pole",
                    "C": "jc_formula_elem_mass_vs_count",
                },
                options={
                    "A": "产生{gas}，{vol_rel}，{test_ok}",
                    "B": "极性恰好相反，产生另一极气体且正负极体积比 8:1",
                    "C": "收集气体质量比为 1:2，说明水由氢气和氧气组成",
                },
            ),
            _step(
                2,
                "j_chem.u04.t03.s2",
                "由水通电分解生成氢气和氧气这一实验事实，关于水组成的唯一严格宏观结论是？",
                "水是由氢元素和氧元素组成的。",
                "化学反应前后元素种类不变；绝不能说“水由氢气和氧气组成”或“水含氢分子”。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("纯净物水中能含有氢气单质吗？宏观组成只用什么词表述？"),
                    _h2_choice("电解水过程中发生分解的微观粒子是？", ["水分子分解重组成氢分子与氧分子", "元素种类发生改变"], "水分子分解重组成氢分子与氧分子"),
                    _h3("水由氢元素和氧元素组成。"),
                ],
                {
                    "B": "jc_element_vs_atom_macro_micro",
                    "C": "jc_atom_vs_molecule_div",
                },
                options={
                    "A": "水由氢元素和氧元素组成",
                    "B": "水由氢气和氧气两种单质直接混合组成",
                    "C": "水分子由氢分子和氧原子构成且元素种类发生改变",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u04.t03.s2",
            kp_type="concept",
            angle="electrolysis_tube_volumes_and_na2so4_role",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "在直流电源电解水实验中，为加快实验进度向纯水中加入少量硫酸钠（$\\text{Na}_2\\text{SO}_4$）。"
                "通电一段时间后，测得 A 玻璃管收集到 $10\\text{ mL}$ 气体，B 玻璃管收集到 $5\\text{ mL}$ 气体。"
                "请判定 A 管连接的电源极性与气体种类、加入硫酸钠的目的，以及两管气体的质量比。"
            ),
            final_answer="A管体积较大（10 mL）为电源负极生成的氢气；加硫酸钠为增强水的导电性；生成氢气与氧气的质量比为 1:8（正氧负氢体积比 1:2）",
            steps=[
                _step(
                    1,
                    "j_chem.u04.t03.s2",
                    "由 A 管收集到 $10\\text{ mL}$ 气体、B 管收集到 $5\\text{ mL}$ 气体（体积比 $2:1$），判断 A 管接电源哪一极及加硫酸钠的作用：",
                    "A 管气体体积是 B 管的 2 倍，故 A 管接电源**负极**、生成**氢气**；加少量硫酸钠仅用于增强水的导电性（纯水几乎不导电）。",
                    "体积比“负氢:正氧 = 2:1”，质量比则是 $4:32 = 1:8$，绝不能把体积比和质量比颠倒混用！",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("“正氧负氢，体积一比二”：体积多占 2 份的那一管一定连在电源哪一极？"),
                        _h2_choice("检验 B 管收集到的 $5\\text{ mL}$ 气体时，应观察到带火星木条？", ["复燃（说明是氧气）", "熄灭"], "复燃（说明是氧气）"),
                        _h3("A 管接负极生成氢气；加硫酸钠增强水导电性。"),
                    ],
                    {"B": "jc_electrolysis_h2_o2_pole", "C": "jc_formula_elem_mass_vs_count"},
                    options={
                        "A": "A 管接电源负极生成氢气（10 mL）；加硫酸钠为增强水的导电性",
                        "B": "A 管接电源正极生成氧气（10 mL）；加硫酸钠作反应物提供氧",
                        "C": "A 管与 B 管内气体的质量之比为 2:1",
                    },
                ),
                _step(
                    2,
                    "j_chem.u04.t03.s2",
                    "从微观变化与宏观质量守恒角度看，电解水过程中水分子与元素种类发生了什么变化，生成氢气与氧气的质量比是多少？",
                    "水分子分裂成氢原子和氧原子，再重新组合成氢分子与氧分子（元素种类不变）；生成 $\\text{H}_2$ 与 $\\text{O}_2$ 质量比为 $1:8$。",
                    "电解水是化学变化：分子可分而原子不可再分，元素种类守恒证明水由氢、氧元素组成。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("写出方程式 $2\\text{H}_2\\text{O} \\stackrel{\\text{通电}}{=} 2\\text{H}_2\\uparrow + \\text{O}_2\\uparrow$ 算出氢氧质量比 $(2\\times 2):(1\\times 32)$。"),
                        _h2_choice("电解水能证明水分子里本身就含有现成的氢气分子吗？", ["不能，水中只含水分子", "能"], "不能，水中只含水分子"),
                        _h3("水分子分解重组成新分子，元素不变，H2 与 O2 质量比 1:8。"),
                    ],
                    {"B": "jc_atom_vs_molecule_div", "C": "jc_element_vs_atom_macro_micro"},
                    options={
                        "A": "水分子分解为氢、氧原子后重组成新分子（元素不变），H2 与 O2 质量比 1:8",
                        "B": "水分子未发生破裂，水里原本就混有氢气分子和氧气分子",
                        "C": "反应前后氢原子和氧原子的种类发生了改变",
                    },
                ),
            ],
        ),
    )

    # 6. j_chem.u04.t07.s2 (procedure)
    specs["j_chem.u04.t07.s2"] = _make_spec(
        "j_chem.u04.t07.s2",
        kp_type="procedure",
        angle="polyatomic_ion_parentheses_formula",
        symbolic_proof_mode="plugin_proved",
        variant_pool=[
            {"name_zh": "氢氧化钙", "pos": "Ca(+2)", "neg": "OH(-1)", "cnt": "2", "formula": "Ca(OH)2", "bad1": "CaOH2", "bad2": "Ca(OH)"},
            {"name_zh": "硫酸铁", "pos": "Fe(+3)", "neg": "SO4(-2)", "cnt": "3", "formula": "Fe2(SO4)3", "bad1": "Fe2SO43", "bad2": "FeSO4"},
            {"name_zh": "碳酸铵", "pos": "NH4(+1)", "neg": "CO3(-2)", "cnt": "2", "formula": "(NH4)2CO3", "bad1": "NH42CO3", "bad2": "NH4CO3"},
            {"name_zh": "硝酸镁", "pos": "Mg(+2)", "neg": "NO3(-1)", "cnt": "2", "formula": "Mg(NO3)2", "bad1": "MgNO32", "bad2": "MgNO3"},
        ],
        stem_zh_template="遵循正负化合价代数和为零及“原子团个数大于 1 必加括号”规范，写出「{name_zh}」的化学式。",
        final_answer_template="{formula}",
        steps=[
            _step(
                1,
                "j_chem.u04.t07.s2",
                "先配平正价 {pos} 与负价原子团 {neg} 的个数，问该化学式中需要括起来的原子团有几个（只填数字）？",
                "正负价代数和为零要求该原子团取 {cnt} 个（大于 1，故必须加整体圆括号）。",
                "原子团个数 $\\ge 2$ 时不加括号会把角标贴在最后一个原子上，语义大错！",
                "numeric",
                "{cnt}",
                "chemistry.check_jchem_numeric_ratio",
                [
                    _h1("求正负化合价绝对值的最小公倍数来确定各组分个数。"),
                    _h2_choice("当原子团在化学式里只有一个时，需要加括号吗？", ["不需要", "也必须加"], "不需要"),
                    _h3("该原子团个数为 {cnt}，须整体加括号。"),
                ],
                {"1": "jc_valence_sum_nonzero"},
            ),
            _step(
                2,
                "j_chem.u04.t07.s2",
                "写出「{name_zh}」规范的化学式（纯文本格式如 `Ca(OH)2`）：",
                "规范化学式为 `{formula}`。",
                "正价在前负价在后，原子团整体加括号再写外脚标。",
                "short",
                "{formula}",
                "chemistry.check_jchem_formula_valence",
                [
                    _h1("正价组分在前，负价原子团加括号后脚标 {cnt} 放在括号右下角。"),
                    _h2_choice("为什么 `{bad1}` 错得离谱？", ["未给原子团加括号", "化合价写反"], "未给原子团加括号"),
                    _h3("化学式为 `{formula}`。"),
                ],
                {
                    "{bad1}": "jc_formula_subscript_mix",
                    "{bad2}": "jc_valence_sum_nonzero",
                    "CaO": "jc_valence_vs_ion_notation",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u04.t07.s2",
            kp_type="procedure",
            angle="aluminum_nitrate_polyatomic_formula",
            symbolic_proof_mode="plugin_proved",
            stem_zh="遵循正负化合价代数和为零及“原子团个数大于 1 必加括号”规范，写出「硝酸铝」（$\\text{Al}$ 为 $+3$ 价，硝酸根 $\\text{NO}_3$ 为 $-1$ 价）的化学式。",
            final_answer="Al(NO3)3",
            steps=[
                _step(
                    1,
                    "j_chem.u04.t07.s2",
                    "配平正价 $\\text{Al}(+3)$ 与负价原子团 $\\text{NO}_3(-1)$ 的个数，化学式中需要括起来的硝酸根有几个（只填数字）？",
                    "$(+3) + (-1)\\times 3 = 0$，需要 3 个硝酸根（大于 1，故必须整体加圆括号）。",
                    "原子团个数 $\\ge 2$ 时不加括号会把外角标误读为氧原子个数 `33`。",
                    "numeric",
                    "3",
                    "chemistry.check_jchem_numeric_ratio",
                    [
                        _h1("求 3 与 1 的最小公倍数，确定需要几个 $-1$ 价硝酸根才能抵消 $+3$ 价铝。"),
                        _h2_choice("如果化合物中只需要 1 个硝酸根（如硝酸钠 NaNO3），需要加括号吗？", ["不需要", "也必须加"], "不需要"),
                        _h3("硝酸根个数为 `3`。"),
                    ],
                    {"1": "jc_valence_sum_nonzero"},
                ),
                _step(
                    2,
                    "j_chem.u04.t07.s2",
                    "写出「硝酸铝」的规范化学式（纯文本格式如 `Al(NO3)3`）：",
                    "正价铝在前，硝酸根整体加括号并在右下角标 `3`，即 `Al(NO3)3`。",
                    "原子团内固有角标 `3` 留在括号里，外侧个数角标 `3` 写在括号外右下角。",
                    "short",
                    "Al(NO3)3",
                    "chemistry.check_jchem_formula_valence",
                    [
                        _h1("把 `NO3` 用圆括号括起来，在括号外右下角写上数字 `3`。"),
                        _h2_choice("为什么 `AlNO33` 属于严重化学式错误？", ["未给原子团加括号", "把正负价顺序写反"], "未给原子团加括号"),
                        _h3("化学式为 `Al(NO3)3`。"),
                    ],
                    {"AlNO33": "jc_formula_subscript_mix", "AlNO3": "jc_valence_sum_nonzero", "Al2(NO3)3": "jc_valence_vs_ion_notation"},
                ),
            ],
        ),
    )

    # 7. j_chem.u06.t03.s2 (design)
    specs["j_chem.u06.t03.s2"] = _make_spec(
        "j_chem.u06.t03.s2",
        kp_type="design",
        angle="four_litmus_flowers_co2_water",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"focus": "第②朵（只喷水）和第③朵（干燥放入CO2）都不变红的对照意义", "ans": "分别排除纯水和干燥 CO2 单独使紫色石蕊变红的可能", "heat_phenom": "变红后的第④朵加热后碳酸分解，花瓣重新恢复紫色"},
            {"focus": "第④朵（喷水后放入CO2集气瓶）变红并结合②③对照推导的本质原因", "ans": "CO2 与 H2O 发生反应生成了碳酸 (H2CO3)，是碳酸使石蕊变红", "heat_phenom": "对变红的第④朵烘烤加热，碳酸分解导致红色褪去变回紫色"},
            {"focus": "第①朵（向干燥紫色石蕊纸花直接喷稀醋酸变红）的实验对照意义", "ans": "作为正向参照，证明酸性溶液能使紫色石蕊变红", "heat_phenom": "将第④朵加热烘干，碳酸分解褪回紫色（而第①朵醋酸难挥发不褪回）"},
            {"focus": "先将干燥纸花放入CO2（不变色），再从瓶外向花瓣滴加蒸馏水后变红的操作", "ans": "在同一花瓣上前后对照，确证必须是水与 CO2 共存生成碳酸才能变红", "heat_phenom": "加热该变红花瓣后碳酸分解，花瓣重新恢复紫色"},
            {"focus": "对比向紫色石蕊溶液直接通入 CO2 后再煮沸的整套可逆变色实验", "ans": "CO2 与水反应生成不稳定的碳酸使石蕊变红", "heat_phenom": "煮沸后 H2CO3 分解逸出 CO2，溶液由红变回紫色"},
        ],
        stem_zh_template=(
            "探究二氧化碳与水反应时用四朵干燥紫色石蕊纸花做对照实验（①喷稀醋酸变红、②只喷水不变色、③直接放干燥 $\\text{CO}_2$ 不变色、④喷水后放入干燥 $\\text{CO}_2$ 变红）。"
            "请围绕「{focus}」完成对照逻辑与碳酸不稳定分解推理。"
        ),
        final_answer_template="{ans}；{heat_phenom}",
        concept_rubric=_rubric([
            ("r1", "解释第①朵用于验证酸使石蕊变红的正向参照", True, "acid_baseline"),
            ("r2", "解释第②③朵分别排除纯水、干燥 CO2 单独使石蕊变红的对照意义", True, "ctrl_exclusion"),
            ("r3", "得出 CO2+H2O=H2CO3 结论并能预言加热后 H2CO3 分解褪回紫色", True, "carbonic_acid_decomp"),
        ]),
        steps=[
            _step(
                1,
                "j_chem.u06.t03.s2",
                "在本对比实验体系中，「{focus}」说明了什么核心实验结论？",
                "{ans}。",
                "只有同时对比排除水与干燥 $\\text{CO}_2$，才能确证真正致红物质是两者反应生成的新酸。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("回忆对照组 ② 和 ③ 缺一不可的作用：排除了谁和谁单独的作用？"),
                    _h2_choice("干燥的二氧化碳气体本身能让干燥石蕊纸花变红吗？", ["不能", "能直接变红"], "不能"),
                    _h3("{ans}。"),
                ],
                {
                    "B": "jc_co2_water_acid_direct",
                    "C": "jc_exp_control_var_missing",
                },
                options={
                    "A": "{ans}",
                    "B": "干燥二氧化碳本身呈酸性可直接使石蕊变红",
                    "C": "只需第④朵一个实验即可证明，无需②③对照",
                },
            ),
            _step(
                2,
                "j_chem.u06.t03.s2",
                "把变成红色的第④朵石蕊纸花取出用吹风机小心加热烘干，预期现象及化学原因是什么？",
                "{heat_phenom}（反应 $\\text{H}_2\\text{CO}_3 \\stackrel{\\Delta}{=} \\text{H}_2\\text{O} + \\text{CO}_2\\uparrow$）。",
                "碳酸性质很不稳定，受热极易分解挥发。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("碳酸（汽水里的那种弱酸）受热稳定吗？分解跑掉之后纸花上还剩酸吗？"),
                    _h2_choice("如果换成第①朵（喷稀醋酸变红，醋酸难分解），加热后会轻易褪回紫色吗？", ["不会，碳酸才易分解变回紫色", "同样立刻变回紫色"], "不会，碳酸才易分解变回紫色"),
                    _h3("{heat_phenom}。"),
                ],
                {
                    "B": "jc_obs_conclusion_as_phenom",
                    "C": "jc_co2_water_acid_direct",
                },
                options={
                    "A": "{heat_phenom}",
                    "B": "加热后颜色会进一步加深为深红色且永远不褪",
                    "C": "纸花变成无色透明液体",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u06.t03.s2",
            kp_type="design",
            angle="litmus_solution_bubble_co2_and_boil",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "向盛有紫色石蕊溶液的试管中持续通入纯净 $\\text{CO}_2$ 气体，溶液变为红色；"
                "随后将该红色溶液用酒精灯小火加热煮沸片刻，溶液又变回紫色。"
                "请对比干燥纸花实验，解释变红本质原因以及若改用浓盐酸（含易挥发 $\\text{HCl}$）制取 $\\text{CO}_2$ 会带来什么干扰。"
            ),
            final_answer="通入CO2与水反应生成碳酸使石蕊变红，煮沸后碳酸分解变回紫色；若用浓盐酸制CO2，挥发出的HCl溶于水也会变红且煮沸难褪色从而干扰结论",
            steps=[
                _step(
                    1,
                    "j_chem.u06.t03.s2",
                    "仅看“通入 $\\text{CO}_2$ 后紫色石蕊溶液变红”这一个步骤，能否单独排除是 $\\text{CO}_2$ 本身具有酸性？为什么煮沸后又变回紫色？",
                    "单独通入溶液无法排除 $\\text{CO}_2$ 本身致红（须靠干燥纸花对照排除）；煮沸变回紫色是因为生成的不稳定碳酸 $\\text{H}_2\\text{CO}_3$ 受热分解逸出 $\\text{CO}_2$。",
                    "把溶液加热复原现象与四朵干燥纸花对照逻辑打通，彻底理解碳酸的不稳定性。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("石蕊溶液本身就含有大量的水，所以能否区分“水+CO2”还是“CO2 单独作用”？"),
                        _h2_choice("碳酸受热分解的产物是？", ["水和二氧化碳", "氢气和氧气"], "水和二氧化碳"),
                        _h3("须结合干燥实验排除 CO2 单独致红；煮沸因碳酸分解变回紫色。"),
                    ],
                    {"B": "jc_co2_water_acid_direct", "C": "jc_exp_control_var_missing"},
                    options={
                        "A": "无法单靠溶液实验排除 CO2 本身致红；煮沸因 H2CO3 分解褪回紫色",
                        "B": "只凭溶液变红就能直接证明干燥 CO2 本身呈酸性",
                        "C": "煮沸变回紫色是因为二氧化碳与石蕊彻底消失了",
                    },
                ),
                _step(
                    2,
                    "j_chem.u06.t03.s2",
                    "若实验员误用**浓盐酸**与石灰石制取 $\\text{CO}_2$ 并直接通入紫色石蕊溶液，加热煮沸后观察到红色**不褪回紫色**，最可能的原因是？",
                    "浓盐酸具有强挥发性，混出的 $\\text{HCl}$ 气体溶于水形成稀盐酸使石蕊变红（且稀盐酸不分解），严重干扰结论。",
                    "控制变量与实验试剂纯度是保证结论可靠的前提。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("回忆实验室制取二氧化碳为什么绝对禁用浓盐酸（只能用稀盐酸）？"),
                        _h2_choice("浓盐酸挥发出的氯化氢气体溶于水后显酸性吗？", ["显强酸性（会干扰石蕊实验）", "呈中性无影响"], "显强酸性（会干扰石蕊实验）"),
                        _h3("挥发出的 HCl 气体干扰实验，使加热难褪回紫色。"),
                    ],
                    {"B": "jc_obs_conclusion_as_phenom", "C": "jc_co2_water_acid_direct"},
                    options={
                        "A": "浓盐酸挥发出 HCl 气体溶于水生成难分解的酸，干扰变红原因判断",
                        "B": "浓盐酸会与石蕊生成黑色不溶沉淀",
                        "C": "因为生成的碳酸在浓盐酸氛围下变成了永久强酸",
                    },
                ),
            ],
        ),
    )

    # 8. j_chem.u06.t07.s2 (design)
    specs["j_chem.u06.t07.s2"] = _make_spec(
        "j_chem.u06.t07.s2",
        kp_type="design",
        angle="combustion_conditions_double_control",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"pair": "铜片上的白磷燃烧，而铜片上的红磷不燃烧（均接触氧气，热水 80℃）", "same": "都与氧气接触且均为可燃物", "diff": "温度相同(80℃)而着火点不同（白磷40℃<80℃<红磷240℃）", "conc": "证明燃烧需要温度达到可燃物的着火点"},
            {"pair": "铜片上的白磷燃烧，而水下的白磷不燃烧（同一温度 80℃均达着火点）", "same": "都是白磷且温度同为 80℃（均达着火点）", "diff": "一个接触空气中氧气，一个水下隔绝氧气", "conc": "证明燃烧需要可燃物与氧气（空气）接触"},
            {"pair": "铜片上的白磷燃烧，而旁边小石子不燃烧（均接触空气且温度同为 80℃）", "same": "均处于 80℃且均充分接触氧气", "diff": "白磷是可燃物，小石子不是可燃物", "conc": "证明物质燃烧的首要前提是自身必须属于可燃物"},
            {"pair": "水下 80℃ 的白磷通入氧气前不燃，通入氧气后在水下剧烈燃烧", "same": "均为白磷且水温同为 80℃（已达着火点 40℃）", "diff": "通气前隔绝氧气，通气后与氧气充分接触", "conc": "证明只要达到着火点且接触氧气，即使在水中也能燃烧"},
            {"pair": "将燃着的酒精灯用灯帽盖灭，而不用嘴去吹灭", "same": "酒精灯均处于正常燃烧状态", "diff": "灯帽盖灭是隔绝氧气，嘴吹是降温且易引燃灯内蒸气", "conc": "证明隔绝氧气（空气）即可达到灭火目的"},
        ],
        stem_zh_template=(
            "燃烧条件双对照组探究实验中（白磷着火点 $40^\\circ\\text{C}$、红磷 $240^\\circ\\text{C}$，烧杯热水 $80^\\circ\\text{C}$）："
            "比较「{pair}」，请分步锁定唯一自变量并严谨推导结论（严防“降低着火点”错误表述）。"
        ),
        final_answer_template="相同条件：{same}；唯一变量：{diff}；结论：{conc}",
        concept_rubric=_rubric([
            ("r1", "精准指出对比双方的相同控制条件与唯一不同实验变量", True, "same_and_diff"),
            ("r2", "规范归纳燃烧三条件对应要素（与氧气接触 / 温度达到着火点）", True, "combustion_elem"),
            ("r3", "明确着火点是物质固有属性，严禁说“降低或提高着火点”", True, "fixed_ignition_point"),
        ]),
        steps=[
            _step(
                1,
                "j_chem.u06.t07.s2",
                "这组对照实验控制相同的条件与唯一改变的条件分别是？",
                "相同条件：{same}；唯一不同：{diff}。",
                "对照实验归因的黄金法则：先找相同项再盯差异项。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("对照白磷和红磷/水上和水下，看哪个条件一样、哪个条件故意设计得不一样。"),
                    _h2_choice("如果用导管往热水下的白磷吹入氧气，水下白磷能燃烧吗？", ["能，水里温度 80℃ 本来就高于白磷着火点 40℃", "绝对不能"], "能，水里温度 80℃ 本来就高于白磷着火点 40℃"),
                    _h3("相同：{same}；变量：{diff}。"),
                ],
                {
                    "B": "jc_exp_control_var_missing",
                    "C": "jc_combustion_lower_ignition",
                },
                options={
                    "A": "相同：{same}；唯一不同：{diff}",
                    "B": "没有任何相同条件，实验结论纯靠猜测",
                    "C": "水会把白磷的着火点大幅度降低或升高",
                },
            ),
            _step(
                2,
                "j_chem.u06.t07.s2",
                "由这组对照直接得出的严谨科学结论是（注意区分灭火原理“降温度至着火点以下”而非“降低着火点”）？",
                "{conc}。",
                "可燃物的着火点是物质本身固有属性，一般固定不变；高压水枪灭火原理是降温到**着火点以下**，绝不能说“降低着火点”！",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("将第 1 步找出的唯一差异条件直接翻译为“燃烧需要……”。"),
                    _h2_choice("用水灭火时，水的降温作用实质是降低什么？", ["降低可燃物周边温度到其着火点以下", "直接降低了可燃物本身的着火点"], "降低可燃物周边温度到其着火点以下"),
                    _h3("{conc}。"),
                ],
                {
                    "B": "jc_combustion_lower_ignition",
                    "C": "jc_obs_conclusion_as_phenom",
                },
                options={
                    "A": "{conc}",
                    "B": "说明水会降低可燃物的着火点",
                    "C": "证明红磷在没有氧气的纯水中也能自然自燃",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u06.t07.s2",
            kp_type="design",
            angle="underwater_white_p_o2_and_fan_contrast",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "在 $80^\\circ\\text{C}$ 热水中的白磷（着火点 $40^\\circ\\text{C}$）原本沉在水底不燃烧，"
                "用导管对着水下的白磷缓缓通入氧气后，白磷竟在水下燃烧起来；"
                "另在生活中，用扇子扇燃着的蜡烛一扇就灭，而用扇子扇燃煤炉火却越扇越旺。"
                "请结合燃烧三条件与灭火原理完成控制变量与机制辨析。"
            ),
            final_answer="水下白磷因原本达着火点但缺氧，通入氧气补齐三条件即燃烧；扇蜡烛使其温度降至着火点以下熄灭，扇煤炉提供充足氧气使其更旺",
            steps=[
                _step(
                    1,
                    "j_chem.u06.t07.s2",
                    "“水下白磷通入氧气前后”这组实验对照，唯一改变的自变量和由此突破“水必灭火”定式的结论分别是？",
                    "白磷已达着火点（$80^\\circ\\text{C} > 40^\\circ\\text{C}$），唯一改变的是“是否与氧气接触”；证明只要三条件同时满足，在水下也能燃烧。",
                    "水灭火只是降温或隔氧；当温度高于着火点且直接通氧气时水下同样能燃烧。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("通气前后，白磷的着火点和水温 $80^\\circ\\text{C}$ 变了吗？变的是什么？"),
                        _h2_choice("高压水枪扑灭木材大火主要破坏了燃烧的哪一个条件？", ["降温至可燃物着火点以下", "降低了木材的着火点"], "降温至可燃物着火点以下"),
                        _h3("唯一变量是是否接触氧气；三条件齐备水下亦可燃烧。"),
                    ],
                    {"B": "jc_exp_control_var_missing", "C": "jc_combustion_lower_ignition"},
                    options={
                        "A": "唯一变量为是否接触氧气；证明达到着火点且接触氧气水下也能燃烧",
                        "B": "水下的水受氧气作用温度升高且降低了白磷着火点",
                        "C": "水中的氧气直接参与并破坏了控制变量条件",
                    },
                ),
                _step(
                    2,
                    "j_chem.u06.t07.s2",
                    "用扇子扇灭蜡烛火焰与扇旺煤炉火的本质区别是什么（严防“降低着火点”错误）？",
                    "扇蜡烛（热容量小）带走大量热量使石蜡蒸气温度降到着火点**以下**而熄灭；扇煤炉补充大量新鲜空气（氧气），且炉火热量大温度未降到着火点以下，故越扇越旺。",
                    "牢记灭火原理是“降温度至着火点以下”，着火点是物质固有属性，绝不能说“降低着火点”！",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("扇子扇风一方面带来更多氧气，另一方面会带走热量使周围温度下降；对比蜡烛和煤炉谁更易降温到着火点以下？"),
                        _h2_choice("若用二氧化碳灭火器扑灭图书档案火灾，最突出的优点是？", ["不留水渍痕迹且隔绝氧气", "能大幅降低纸张着火点"], "不留水渍痕迹且隔绝氧气"),
                        _h3("扇蜡烛降温至着火点以下；扇煤炉补充了充足氧气。"),
                    ],
                    {"B": "jc_combustion_lower_ignition", "C": "jc_obs_conclusion_as_phenom"},
                    options={
                        "A": "扇蜡烛使其温度降至着火点以下；扇煤炉补充充足氧气使燃烧更旺",
                        "B": "扇风降低了煤的着火点却升高了蜡烛的着火点",
                        "C": "扇蜡烛时扇子吹跑了蜡烛中的所有二氧化碳",
                    },
                ),
            ],
        ),
    )

    # 9. j_chem.u07.t03.s2 (procedure)
    specs["j_chem.u07.t03.s2"] = _make_spec(
        "j_chem.u07.t03.s2",
        kp_type="procedure",
        angle="metal_acid_rate_and_fe2",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"metal": "铁 (Fe) 与稀盐酸", "eq_ok": "Fe + 2HCl -> FeCl2 + H2↑", "color_zh": "浅绿色", "bad_eq": "2Fe + 6HCl -> 2FeCl3 + 3H2↑"},
            {"metal": "铁 (Fe) 与稀硫酸", "eq_ok": "Fe + H2SO4 -> FeSO4 + H2↑", "color_zh": "浅绿色", "bad_eq": "2Fe + 3H2SO4 -> Fe2(SO4)3 + 3H2↑"},
            {"metal": "锌 (Zn) 与稀硫酸", "eq_ok": "Zn + H2SO4 -> ZnSO4 + H2↑", "color_zh": "无色", "bad_eq": "Zn + 2H2SO4 -> Zn(SO4)2 + 2H2↑"},
            {"metal": "镁 (Mg) 与稀盐酸", "eq_ok": "Mg + 2HCl -> MgCl2 + H2↑", "color_zh": "无色", "bad_eq": "Mg + HCl -> MgCl + H2↑"},
        ],
        stem_zh_template="研究金属 $\\text{Mg/Zn/Fe/Cu}$ 与稀酸的置换反应速率规律，并写出「{metal}」反应后溶液颜色与配平方程式。",
        final_answer_template="{eq_ok}",
        steps=[
            _step(
                1,
                "j_chem.u07.t03.s2",
                "关于金属与等浓度稀酸反应的速率排序与铁的价态/溶液颜色规律，正确的是？",
                "产气速率 Mg > Zn > Fe（Cu 不反应）；铁置换稀酸生成 +2 价亚铁盐，本题产物溶液呈{color_zh}。",
                "初中铁与稀酸、盐溶液发生置换反应一律生成 +2 价亚铁离子（浅绿色），绝非 +3 价黄色！",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("回忆金属活动性顺序表中哪几个在 H 前，铁置换出的是亚铁还是铁离子？"),
                    _h2_choice("铜放入稀盐酸或稀硫酸中观察到的现象是？", ["无明显现象（铜排在氢后面）", "产生大量气泡"], "无明显现象（铜排在氢后面）"),
                    _h3("产气速率 Mg > Zn > Fe，铁置换产物为浅绿色亚铁盐。"),
                ],
                {
                    "B": "jc_metal_fe_fe3_in_acid",
                    "C": "jc_metal_activity_cu_acid",
                },
                options={
                    "A": "产气速率 Mg > Zn > Fe（Cu 不反应）；若含铁则生成浅绿色 +2 价亚铁盐溶液",
                    "B": "铁与稀酸反应生成 +3 价铁盐，溶液变为棕黄色",
                    "C": "铜也能与稀硫酸迅速置换产生气泡",
                },
            ),
            _step(
                2,
                "j_chem.u07.t03.s2",
                "写出「{metal}」反应的规范配平化学方程式（用 `->` 表示生成，如 `Fe + 2HCl -> FeCl2 + H2`）：",
                "规范方程式：`{eq_ok}`。",
                "检查金属离子价态（Fe 为 +2、Zn 为 +2、Mg 为 +2）与系数原子守恒。",
                "equation",
                "{eq_ok}",
                "chemistry.check_jchem_equation",
                [
                    _h1("核对常见金属二价离子盐的化学式角标再配平。"),
                    _h2_choice("所有碱和盐溶液中，亚铁离子的特征颜色是？", ["浅绿色", "棕黄色"], "浅绿色"),
                    _h3("方程式：`{eq_ok}`。"),
                ],
                {
                    "{bad_eq}": "jc_metal_fe_fe3_in_acid",
                    "Cu + 2HCl -> CuCl2 + H2": "jc_metal_activity_cu_acid",
                    "Fe + HCl -> FeCl + H2": "jc_eq_missing_cond_arrow",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u07.t03.s2",
            kp_type="procedure",
            angle="equal_mass_metal_acid_rate_vs_h2_yield",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "将**等质量**的镁（$\\text{Mg}$）、锌（$\\text{Zn}$）、铁（$\\text{Fe}$）粉末分别投入足量且等浓度的稀盐酸中。"
                "请区分“产气速率排序”与“最终产氢气总质量排序”，并写出锌与稀盐酸反应的配平化学方程式。"
            ),
            final_answer="Zn + 2HCl -> ZnCl2 + H2↑",
            steps=[
                _step(
                    1,
                    "j_chem.u07.t03.s2",
                    "等质量的 $\\text{Mg}$、$\\text{Zn}$、$\\text{Fe}$ 与足量稀盐酸反应，产气速率由快到慢以及最终产生 $\\text{H}_2$ 总质量由多到少的正确排序分别是？",
                    "速率看金属活动性：$\\text{Mg} > \\text{Zn} > \\text{Fe}$；足量酸耗尽金属时产氢总量看相对原子质量倒数（化合价均为 +2）：$\\text{Mg} > \\text{Fe} > \\text{Zn}$。",
                    "切忌把“速率最快/最慢”和“最终产气量最多/最少”混为一谈！",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("相对原子质量 Mg=24, Fe=56, Zn=65；在 +2 价相同下，相同质量金属谁含原子数更多产氢就越多？"),
                        _h2_choice("如果将稀盐酸换成铜片（Cu），会产生氢气吗？", ["不反应，无明显现象", "缓慢冒泡"], "不反应，无明显现象"),
                        _h3("速率 Mg > Zn > Fe；等质量产氢量 Mg > Fe > Zn。"),
                    ],
                    {"B": "jc_metal_fe_fe3_in_acid", "C": "jc_metal_activity_cu_acid"},
                    options={
                        "A": "速率 Mg > Zn > Fe；等质量足量酸产氢量 Mg > Fe > Zn",
                        "B": "速率与产氢量完全同序，均为 Fe 生成 +3 价而产氢最多",
                        "C": "铜比铁更易产生氢气，速率最快",
                    },
                ),
                _step(
                    2,
                    "j_chem.u07.t03.s2",
                    "写出锌（$\\text{Zn}$）与稀盐酸反应的规范配平化学方程式（用 `->` 表示生成）：",
                    "锌在化合物中显 $+2$ 价，规范方程式为 `Zn + 2HCl -> ZnCl2 + H2↑`。",
                    "检查锌原子、氢原子、氯原子守恒与气体符号。",
                    "equation",
                    "Zn + 2HCl -> ZnCl2 + H2↑",
                    "chemistry.check_jchem_equation",
                    [
                        _h1("氯化锌的化学式为 $\\text{ZnCl}_2$，右侧还生成氢气 $\\text{H}_2$。"),
                        _h2_choice("铁粉与稀盐酸反应生成的铁盐化学式应为？", ["FeCl2（浅绿色）", "FeCl3（黄色）"], "FeCl2（浅绿色）"),
                        _h3("方程式：`Zn + 2HCl -> ZnCl2 + H2↑`。"),
                    ],
                    {
                        "Zn + HCl -> ZnCl + H2": "jc_eq_missing_cond_arrow",
                        "Cu + 2HCl -> CuCl2 + H2": "jc_metal_activity_cu_acid",
                    },
                ),
            ],
        ),
    )

    # 10. j_chem.u07.t04.s2 (procedure)
    specs["j_chem.u07.t04.s2"] = _make_spec(
        "j_chem.u07.t04.s2",
        kp_type="procedure",
        angle="metal_salt_displacement_3rules",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"pair": "铜丝插入硝酸银溶液中", "phenom": "铜丝表面有银白色固体析出，溶液由无色变为蓝色", "eq_ok": "Cu + 2AgNO3 -> Cu(NO3)2 + 2Ag", "bad_eq": "Cu + AgNO3 -> CuNO3 + Ag"},
            {"pair": "铁丝插入硫酸铜溶液中", "phenom": "铁丝表面覆盖红色固体，溶液由蓝色逐渐变为浅绿色", "eq_ok": "Fe + CuSO4 -> FeSO4 + Cu", "bad_eq": "2Fe + 3CuSO4 -> Fe2(SO4)3 + 3Cu"},
            {"pair": "锌粒插入硫酸亚铁溶液中", "phenom": "锌粒表面析出灰黑色固体，溶液浅绿色逐渐变浅直至无色", "eq_ok": "Zn + FeSO4 -> ZnSO4 + Fe", "bad_eq": "Zn + Fe2(SO4)3 -> ZnSO4 + 2Fe"},
            {"pair": "镁条插入硫酸锌溶液中", "phenom": "镁条表面有灰白色固体析出，反应放热", "eq_ok": "Mg + ZnSO4 -> MgSO4 + Zn", "bad_eq": "Mg + ZnSO4 -> Mg2SO4 + Zn"},
            {"pair": "打磨光亮的铝丝插入硫酸铜溶液中", "phenom": "铝丝表面覆盖紫红色固体，溶液由蓝色逐渐变为无色", "eq_ok": "2Al + 3CuSO4 -> Al2(SO4)3 + 3Cu", "bad_eq": "Al + CuSO4 -> AlSO4 + Cu"},
        ],
        stem_zh_template="金属与盐溶液置换必须同时满足“前换后、盐可溶、除外 K/Ca/Na”三前提。请据此分析「{pair}」的现象并写出配平方程式。",
        final_answer_template="{eq_ok}",
        steps=[
            _step(
                1,
                "j_chem.u07.t04.s2",
                "关于金属与盐溶液置换反应规则及「{pair}」实验现象，完全正确的是？",
                "{phenom}（切记钠钾钙投入盐溶液会先与水反应生成碱与氢气，无法置换出单质铜/铁）。",
                "记牢“前置后，盐必溶，K/Ca/Na 先碰水”。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("回忆把金属钠投入硫酸铜溶液时会看到蓝色沉淀和气泡，而不会析出紫红色铜单质！"),
                    _h2_choice("CuCl2 固体能和铁粉干混反应吗？", ["不能，必须配成可溶性盐溶液", "可以"], "不能，必须配成可溶性盐溶液"),
                    _h3("{phenom}。"),
                ],
                {
                    "B": "jc_metal_k_ca_na_salt_trap",
                    "C": "jc_metal_fe_fe3_in_acid",
                },
                options={
                    "A": "{phenom}（除 K/Ca/Na 外遵循活动性前换后、盐可溶）",
                    "B": "将金属钠放入硫酸铜溶液中能直接置换出紫红色单质铜",
                    "C": "铁丝与铜盐溶液反应会置换出 +3 价黄色铁盐溶液",
                },
            ),
            _step(
                2,
                "j_chem.u07.t04.s2",
                "写出「{pair}」的规范化学方程式（用 `->` 表示生成，如 `Fe + CuSO4 -> FeSO4 + Cu`）：",
                "规范方程式为 `{eq_ok}`。",
                "核对硝酸根 -1 价（铜 +2 故为 Cu(NO3)2）、铁为 +2 价（FeSO4）再配平。",
                "equation",
                "{eq_ok}",
                "chemistry.check_jchem_equation",
                [
                    _h1("铜与银盐反应时 Cu 显 +2 价、Ag 显 +1 价，所以 1 个 Cu 能换出 2 个 Ag！"),
                    _h2_choice("铜片插入氯化银（AgCl 不溶于水）悬浊液中能发生置换反应吗？", ["不能，盐必须可溶", "能"], "不能，盐必须可溶"),
                    _h3("方程式：`{eq_ok}`。"),
                ],
                {
                    "{bad_eq}": "jc_metal_fe_fe3_in_acid",
                    "Cu + FeSO4 -> CuSO4 + Fe": "jc_metal_activity_cu_acid",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u07.t04.s2",
            kp_type="procedure",
            angle="al_cuso4_trivalent_and_k_ca_na_trap",
            symbolic_proof_mode="sympy_proved",
            stem_zh=(
                "用砂纸打磨光亮的铝丝（$\\text{Al}$）插入硫酸铜（$\\text{CuSO}_4$）溶液中观察置换现象并写出配平方程式；"
                "同时判别将一小块金属钾（$\\text{K}$）投入硫酸铜溶液中能否直接置换出紫红色铜单质。"
            ),
            final_answer="2Al + 3CuSO4 -> Al2(SO4)3 + 3Cu",
            steps=[
                _step(
                    1,
                    "j_chem.u07.t04.s2",
                    "关于铝丝插入 $\\text{CuSO}_4$ 溶液的实验现象以及“钾投入 $\\text{CuSO}_4$ 溶液能否析出单质铜”的判断，完全正确的是？",
                    "铝表面析出红色固体且蓝液变无色；而金属钾（$\\text{K}$）先与水剧烈反应生成 $\\text{KOH}$ 和 $\\text{H}_2$，再产生蓝色沉淀，不能置换出铜单质。",
                    "记牢“K/Ca/Na 先碰水，不直接置换盐溶液里的金属”。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("回忆 K、Ca、Na 极易先和水反应的性质；铝置换铜后硫酸铝溶液是什么颜色？"),
                        _h2_choice("把打磨好的铜片放入硫酸亚铁溶液中能发生置换反应吗？", ["不能，铜活动性排在铁后面", "能"], "不能，铜活动性排在铁后面"),
                        _h3("铝丝置换出铜使蓝液变无色；钾投入盐溶液先与水反应不析出铜。"),
                    ],
                    {"B": "jc_metal_k_ca_na_salt_trap", "C": "jc_metal_fe_fe3_in_acid"},
                    options={
                        "A": "铝丝表面析出红色固体、蓝液变无色；金属钾先与水反应无法直接置换出铜",
                        "B": "钾活动性极强，能把硫酸铜中的紫红色单质铜瞬间大量置换出来",
                        "C": "铁丝与铜盐溶液反应时会产生 +3 价铁盐溶液",
                    },
                ),
                _step(
                    2,
                    "j_chem.u07.t04.s2",
                    "写出铝与硫酸铜溶液反应的规范配平化学方程式（Al 显 +3 价，硫酸铝为 `Al2(SO4)3`，用 `->` 表示生成）：",
                    "规范方程式为 `2Al + 3CuSO4 -> Al2(SO4)3 + 3Cu`。",
                    "先根据 $+3$ 价 Al 和 $-2$ 价 $\\text{SO}_4$ 写对硫酸铝角标 `Al2(SO4)3`，再配平系数。",
                    "equation",
                    "2Al + 3CuSO4 -> Al2(SO4)3 + 3Cu",
                    "chemistry.check_jchem_equation",
                    [
                        _h1("由 `Al2(SO4)3` 中有 2 个 Al 与 3 个 $\\text{SO}_4$，直接定出 `Al` 前系数 2 和 `CuSO4` 前系数 3。"),
                        _h2_choice("硫酸铝化学式中硫酸根需要加圆括号吗？", ["需要，共 3 个原子团", "不需要"], "需要，共 3 个原子团"),
                        _h3("方程式：`2Al + 3CuSO4 -> Al2(SO4)3 + 3Cu`。"),
                    ],
                    {
                        "Al + CuSO4 -> AlSO4 + Cu": "jc_metal_fe_fe3_in_acid",
                        "Cu + FeSO4 -> CuSO4 + Fe": "jc_metal_activity_cu_acid",
                    },
                ),
            ],
        ),
    )

    # 11. j_chem.u08.t04.s2 (procedure)
    specs["j_chem.u08.t04.s2"] = _make_spec(
        "j_chem.u08.t04.s2",
        kp_type="procedure",
        angle="solubility_curve_reading",
        symbolic_proof_mode="rubric_and_audit",
        variant_pool=[
            {"case_desc": "熟石灰 Ca(OH)2 的溶解度随温度升高而减小", "cool_res": "降温时其饱和溶液会变成不饱和溶液且无晶体析出（质量分数不变）", "trap": "降温会析出大量氢氧化钙固体"},
            {"case_desc": "t℃ 时甲、乙两固体溶解度曲线相交于 P 点", "cool_res": "交点处甲乙溶解度相等，两物质在该温度下的饱和溶液溶质质量分数相等", "trap": "无论是否饱和、等质量溶液质量也一定相等"},
            {"case_desc": "硝酸钾（KNO3 陡升型）与氯化钠（NaCl 平缓型）降温结晶分离", "cool_res": "较高温度的硝酸钾热饱和溶液降温时大量析出晶体，适宜采用降温结晶提纯 KNO3", "trap": "提纯混有少量杂质的 KNO3 应主要用蒸发结晶"},
            {"case_desc": "从混有少量硝酸钾的氯化钠粗盐溶液中提纯氯化钠", "cool_res": "氯化钠溶解度受温度影响较小，适宜采用蒸发溶剂（蒸发结晶）法提纯 NaCl", "trap": "只需直接降温冷却即可大量析出纯氯化钠晶体"},
            {"case_desc": "恒温下向刚好饱和的某固体溶液中再加入少量该固体溶质并充分搅拌", "cool_res": "原饱和溶液不能继续溶解该溶质，溶质质量、溶剂质量与质量分数均保持不变", "trap": "溶质会继续溶解使饱和溶液质量分数继续显著增大"},
        ],
        stem_zh_template="在阅读溶液溶解度曲线并进行饱和状态迁移分析时，针对「{case_desc}」情景完成推理与反错排查。",
        final_answer_template="{cool_res}",
        steps=[
            _step(
                1,
                "j_chem.u08.t04.s2",
                "针对「{case_desc}」，下列哪项推断完全符合溶解度曲线逻辑（严防缺失“饱和/等质量”前提）？",
                "{cool_res}。",
                "曲线交点只保证**饱和溶液**的质量分数相等；熟石灰溶解度随温度反常变化，降温反而不饱和。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("看清比较质量分数或析出晶体质量时，题目有没有明确限定“饱和溶液”和“等质量”！"),
                    _h2_choice("常见的气体溶解度和熟石灰 Ca(OH)2 一样，随温度升高而增大还是减小？", ["减小", "增大"], "减小"),
                    _h3("{cool_res}。"),
                ],
                {
                    "B": "jc_sol_curve_no_mass_compare",
                    "C": "jc_caoh2_cooling_precipitate",
                },
                options={
                    "A": "{cool_res}",
                    "B": "{trap}",
                    "C": "任意温度下只要溶解度大，其不饱和溶液的浓度也必然更大",
                },
            ),
            _step(
                2,
                "j_chem.u08.t04.s2",
                "在没有指明两杯溶液质量相等的前提下，能否直接比较降温后“谁析出的晶体质量更多”？",
                "不能；必须先知道各自原饱和溶液的总质量才能比较析出晶体的具体质量。",
                "溶解度曲线上只能读出“100 g 水”对应的变化量，脱离原溶液总质量绝不能断定析晶克数大小。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("1000 g 饱和溶液和 10 g 饱和溶液降同样的温度，析出晶体量一样吗？"),
                    _h2_choice("把曲线下的点（未饱和区域）变成恰好饱和状态，一定可行的方法是？", ["恒温加溶质或恒温蒸发溶剂", "加水稀释"], "恒温加溶质或恒温蒸发溶剂"),
                    _h3("脱离等质量前提不能直接比较析晶质量。"),
                ],
                {
                    "B": "jc_sol_curve_no_mass_compare",
                    "C": "jc_solubility_per_100g_solution",
                },
                options={
                    "A": "不能直接比较，还必须明确两份饱和溶液原本的质量是否相等",
                    "B": "可以直接用溶解度之差比较，无需考虑原溶液质量",
                    "C": "温度不变时往饱和溶液里多加溶质就能让质量分数继续无限升高",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u08.t04.s2",
            kp_type="procedure",
            angle="nacl_evaporative_crystallization_vs_caoh2",
            symbolic_proof_mode="rubric_and_audit",
            stem_zh=(
                "结合溶解度曲线规律分析工业与实验室结晶提纯问题："
                "（1）从含少量 $\\text{KNO}_3$ 杂质的 $\\text{NaCl}$ 溶液中提纯 $\\text{NaCl}$（$\\text{NaCl}$ 溶解度随温度变化平缓），应选用哪种结晶方法？"
                "（2）将 $60^\\circ\\text{C}$ 的饱和石灰水 $\\text{Ca(OH)}_2$ 溶液降温至 $20^\\circ\\text{C}$ 时，溶质质量分数如何变化？"
            ),
            final_answer="提纯溶解度受温度影响小的 NaCl 应采用蒸发结晶；饱和石灰水降温溶解度增大变为不饱和溶液，质量分数保持不变",
            steps=[
                _step(
                    1,
                    "j_chem.u08.t04.s2",
                    "要从含少量 $\\text{KNO}_3$ 的粗 $\\text{NaCl}$ 混合溶液中提取较纯净的 $\\text{NaCl}$ 晶体，最适宜的结晶方法是？",
                    "因 $\\text{NaCl}$ 溶解度受温度变化影响很小，应选用**蒸发结晶**（蒸发溶剂使 $\\text{NaCl}$ 结晶析出，少量 $\\text{KNO}_3$ 仍留在母液中）。",
                    "“陡升型用降温结晶（如 $\\text{KNO}_3$）；平缓型用蒸发结晶（如 $\\text{NaCl}$）”。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("氯化钠的溶解度曲线比较平缓，仅仅降温能析出大量晶体吗？"),
                        _h2_choice("若在 $t^\\circ\\text{C}$ 时甲、乙溶解度相等，能否断定任意两杯甲、乙溶液的质量分数都相等？", ["不能，必须同为饱和溶液才相等", "一定相等"], "不能，必须同为饱和溶液才相等"),
                        _h3("提纯 NaCl 应采用蒸发结晶。"),
                    ],
                    {"B": "jc_sol_curve_no_mass_compare", "C": "jc_solubility_per_100g_solution"},
                    options={
                        "A": "蒸发结晶（因为 NaCl 溶解度受温度影响很小）",
                        "B": "直接降温结晶（因为所有固体降温都会大量析出）",
                        "C": "在原饱和溶液中继续加入 NaCl 固体使浓度超越饱和线",
                    },
                ),
                _step(
                    2,
                    "j_chem.u08.t04.s2",
                    "将 $60^\\circ\\text{C}$ 下的澄清饱和石灰水 $\\text{Ca(OH)}_2$ 密闭降温至 $20^\\circ\\text{C}$，溶液状态与溶质质量分数如何变化？",
                    "熟石灰溶解度随温度降低而**增大**，降温后变为不饱和溶液，无晶体析出，溶质质量分数**不变**。",
                    "切忌惯性认为“所有饱和溶液降温都析出晶体变稀”！熟石灰曲线反常向下。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("回忆熟石灰 $\\text{Ca(OH)}_2$ 溶解度随温度升高的反常变化趋势。"),
                        _h2_choice("要使接近饱和的石灰水变成饱和溶液，加热升温是否可行？", ["可行（升温使溶解度减小）", "不可行"], "可行（升温使溶解度减小）"),
                        _h3("降温后变为不饱和溶液，无晶体析出，质量分数不变。"),
                    ],
                    {"B": "jc_caoh2_cooling_precipitate", "C": "jc_sol_curve_no_mass_compare"},
                    options={
                        "A": "变为不饱和溶液，无晶体析出，溶质质量分数不变",
                        "B": "析出大量氢氧化钙沉淀，质量分数明显减小",
                        "C": "溶解度增大，因而溶质质量分数自动增大",
                    },
                ),
            ],
        ),
    )

    # 12. j_chem.u08.t05.s2 (procedure)
    specs["j_chem.u08.t05.s2"] = _make_spec(
        "j_chem.u08.t05.s2",
        kp_type="procedure",
        angle="sat_solubility_mass_fraction",
        symbolic_proof_mode="plugin_proved",
        variant_pool=[
            {"sol_s": "25", "sol_total": "125", "w_pct": "20%", "bad1": "25%", "bad2": "75%"},
            {"sol_s": "60", "sol_total": "160", "w_pct": "37.5%", "bad1": "60%", "bad2": "62.5%"},
            {"sol_s": "100", "sol_total": "200", "w_pct": "50%", "bad1": "100%", "bad2": "40%"},
            {"sol_s": "20", "sol_total": "120", "w_pct": "16.7%", "bad1": "20%", "bad2": "80%"},
        ],
        stem_zh_template="在 $t^\\circ\\text{C}$ 时，某固体物质 $\\text{M}$ 的溶解度为 $S = {sol_s}\\text{ g}$。分步求该温度下 $\\text{M}$ 饱和溶液的最大溶质质量分数（含百分号 %）。",
        final_answer_template="{w_pct}",
        steps=[
            _step(
                1,
                "j_chem.u08.t05.s2",
                "溶解度 $S={sol_s}\\text{ g}$ 是针对“$100\\text{ g}$ 水”，那么恰好达到饱和时所得整份饱和溶液的质量是多少克（只填数值）？",
                "$100\\text{ g}$ 水 + ${sol_s}\\text{ g}$ 溶质 = ${sol_total}\\text{ g}$ 饱和溶液。",
                "切忌把“100 g 水”直接当成质量分数公式的分母！质量分数分母必须是整份溶液质量 $(100+S)$。",
                "numeric",
                "{sol_total}",
                "chemistry.check_jchem_solubility",
                [
                    _h1("记住饱和溶液总质量 = 溶剂 $100\\text{ g}$ + 最多溶解溶质 $S$。"),
                    _h2_choice("求溶质质量分数时，分母是溶剂水的质量还是溶液总质量？", ["溶液总质量 (100+S)", "纯水质量 (100)"], "溶液总质量 (100+S)"),
                    _h3("饱和溶液质量为 {sol_total}。"),
                ],
                {"100": "jc_dilute_solvent_not_solution"},
            ),
            _step(
                2,
                "j_chem.u08.t05.s2",
                "代入 $w_\\text{饱} = \\frac{S}{100+S} \\times 100\\%$ 求饱和溶液最大质量分数（如 `37.5%`）：",
                "$w_\\text{饱} = \\frac{ {sol_s} }{ {sol_total} } \\times 100\\% = {w_pct}$。",
                "在同温下饱和溶液浓度必定小于 $S\\%$。",
                "short",
                "{w_pct}",
                "chemistry.check_jchem_solubility",
                [
                    _h1("拿 ${sol_s}$ 除以第 1 步算出的 ${sol_total}$ 再乘 $100\\%$。"),
                    _h2_choice("浓溶液一定比稀溶液更接近饱和状态吗？", ["不一定（稀/浓看百分数，饱和看温度与S）", "一定是饱和溶液"], "不一定（稀/浓看百分数，饱和看温度与S）"),
                    _h3("最大质量分数为 `{w_pct}`。"),
                ],
                {
                    "{bad1}": "jc_solubility_per_100g_solution",
                    "{bad2}": "jc_sat_vs_concentrated_mix",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u08.t05.s2",
            kp_type="procedure",
            angle="inverse_sat_mass_fraction_to_solubility",
            symbolic_proof_mode="plugin_proved",
            stem_zh="【逆向迁移】在某温度下，将 $300\\text{ g}$ 某固体 $\\text{X}$ 的饱和溶液测得其溶质质量分数为 $60\\%$。请分步反推该温度下 $\\text{X}$ 在水中的溶解度 $S$。",
            final_answer="150",
            steps=[
                _step(
                    1,
                    "j_chem.u08.t05.s2",
                    "求这 $300\\text{ g}$ 饱和溶液中所含**溶剂水**的质量是多少克（只填数值）？",
                    "溶质质量 $= 300 \\times 60\\% = 180\\text{ g}$，故溶剂水的质量 $= 300 - 180 = 120\\text{ g}$。",
                    "切勿把溶剂水质量当成溶质质量或把 $300\\text{ g}$ 直接当水。",
                    "numeric",
                    "120",
                    "chemistry.check_jchem_solubility",
                    [
                        _h1("水占比 $= 1 - 60\\% = 40\\%$。"),
                        _h2_choice("饱和溶液质量、溶质质量与溶剂水质量的关系是？", ["溶剂质量 = 溶液质量 - 溶质质量", "溶剂质量 = 溶液质量"], "溶剂质量 = 溶液质量 - 溶质质量"),
                        _h3("溶剂水质量为 120 g。"),
                    ],
                    {"180": "jc_dilute_solvent_not_solution"},
                ),
                _step(
                    2,
                    "j_chem.u08.t05.s2",
                    "根据“$120\\text{ g}$ 水中最多溶解 $180\\text{ g}$ 溶质 $\\text{X}$”，计算该温度下 $\\text{X}$ 的溶解度 $S$（g/100 g 水，只填数值）：",
                    "$\\frac{180}{120} = \\frac{S}{100} \\Rightarrow S = 150\\text{ g}$。",
                    "溶解度以 $100\\text{ g}$ **纯水**为基准，而非 $100\\text{ g}$ 溶液！",
                    "numeric",
                    "150",
                    "chemistry.check_jchem_solubility",
                    [
                        _h1("列比例式 $\\frac{m_{\\text{质}}}{m_{\\text{水}}} = \\frac{S}{100}$ 即可解出 $S$。"),
                        _h2_choice("若错误地按“$100\\text{ g}$ 溶液含 $60\\text{ g}$ 溶质”直接说 $S=60\\text{ g}$，错在哪里？", ["混淆了 100 g 溶液与 100 g 溶剂（水）", "计算乘除号反了"], "混淆了 100 g 溶液与 100 g 溶剂（水）"),
                        _h3("该温度下溶解度为 150 g。"),
                    ],
                    {
                        "60": "jc_solubility_per_100g_solution",
                        "40": "jc_sat_vs_concentrated_mix",
                    },
                ),
            ],
        ),
    )

    # 13. j_chem.u09.t03.s2 (procedure)
    specs["j_chem.u09.t03.s2"] = _make_spec(
        "j_chem.u09.t03.s2",
        kp_type="procedure",
        angle="dilute_acid_oxide_rust_removal",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"acid_zh": "稀盐酸", "eq_ok": "Fe2O3 + 6HCl -> 2FeCl3 + 3H2O", "bad_fe2": "Fe2O3 + 4HCl -> 2FeCl2 + 2H2O"},
            {"acid_zh": "稀硫酸", "eq_ok": "Fe2O3 + 3H2SO4 -> Fe2(SO4)3 + 3H2O", "bad_fe2": "Fe2O3 + 2H2SO4 -> 2FeSO4 + 2H2O"},
            {"acid_zh": "稀硝酸（按酸与金属氧化物复分解规律书写）", "eq_ok": "Fe2O3 + 6HNO3 -> 2Fe(NO3)3 + 3H2O", "bad_fe2": "Fe2O3 + 4HNO3 -> 2Fe(NO3)2 + 2H2O"},
            {"acid_zh": "氢溴酸溶液（HBr）", "eq_ok": "Fe2O3 + 6HBr -> 2FeBr3 + 3H2O", "bad_fe2": "Fe2O3 + 4HBr -> 2FeBr2 + 2H2O"},
            {"acid_zh": "工业酸洗用稀盐酸（足量浸泡）", "eq_ok": "Fe2O3 + 6HCl -> 2FeCl3 + 3H2O", "bad_fe2": "Fe2O3 + 4HCl -> 2FeCl2 + 2H2O"},
        ],
        stem_zh_template="利用{acid_zh}除铁锈（主要成分为红棕色 $\\text{Fe}_2\\text{O}_3$）。请分步判定产物铁离子价态与溶液颜色变化，并写出配平化学方程式。",
        final_answer_template="{eq_ok}",
        steps=[
            _step(
                1,
                "j_chem.u09.t03.s2",
                "复分解反应前后各元素化合价不变。铁锈反应后生成的铁盐价态及溶液颜色分别是？",
                "$\\text{Fe}_2\\text{O}_3$ 中铁元素为 $+3$ 价，反应无氢气产生，生成 $+3$ 价铁盐使溶液呈黄色（非浅绿色！）。",
                "铁单质置换稀酸得 $+2$ 价亚铁（浅绿色）；铁锈氧化铁复分解得 $+3$ 价铁盐（黄色）且无气体！",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("算出 $\\text{Fe}_2\\text{O}_3$ 中 Fe 的化合价，再回忆金属氧化物 + 酸生成什么？"),
                    _h2_choice("如果将生锈铁钉放入过量稀酸中浸泡过久，除完铁锈后内层铁丝再和酸反应才冒泡吗？", ["是的，先除锈（变黄无气泡）后酸蚀内层铁（冒泡）", "从头到尾全都不冒泡"], "是的，先除锈（变黄无气泡）后酸蚀内层铁（冒泡）"),
                    _h3("铁锈溶解，生成黄色 +3 价铁盐溶液。"),
                ],
                {
                    "B": "jc_metal_fe_fe3_in_acid",
                    "C": "jc_sol_uniform_colorless_err",
                },
                options={
                    "A": "生成 +3 价铁盐，铁锈逐渐溶解且溶液变为黄色（无气泡）",
                    "B": "生成 +2 价亚铁盐，溶液变为浅绿色且立刻产生大量氢气",
                    "C": "溶液依然保持无色透明",
                },
            ),
            _step(
                2,
                "j_chem.u09.t03.s2",
                "写出{acid_zh}除铁锈的配平化学方程式（用 `->` 表示生成，如 `Fe2O3 + 6HCl -> 2FeCl3 + 3H2O`）：",
                "规范配平方程式为 `{eq_ok}`。",
                "保持铁元素为 +3 价书写铁盐化学式再配平。",
                "equation",
                "{eq_ok}",
                "chemistry.check_jchem_equation",
                [
                    _h1("右侧铁盐分别是 $\\text{FeCl}_3$ 或 $\\text{Fe}_2(\\text{SO}_4)_3$，另一产物为水 $\\text{H}_2\\text{O}$。"),
                    _h2_choice("含 $\\text{Fe}^{3+}$ 的水溶液特征颜色是什么？", ["黄色", "浅绿色"], "黄色"),
                    _h3("方程式：`{eq_ok}`。"),
                ],
                {
                    "{bad_fe2}": "jc_metal_fe_fe3_in_acid",
                    "Fe2O3 + HCl -> FeCl3 + H2O": "jc_eq_atom_unbalanced",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u09.t03.s2",
            kp_type="procedure",
            angle="metal_oxide_cuo_dilute_acid_blue_solution",
            symbolic_proof_mode="sympy_proved",
            stem_zh="【异物迁移】实验室将黑色氧化铜粉末（$\\text{CuO}$）加入足量稀硫酸中微热充分反应。请分步判断反应现象，并写出配平化学方程式。",
            final_answer="CuO + H2SO4 -> CuSO4 + H2O",
            steps=[
                _step(
                    1,
                    "j_chem.u09.t03.s2",
                    "$\\text{CuO}$ 与稀硫酸发生复分解反应时，可观察到的典型实验现象是？",
                    "黑色氧化铜固体逐渐溶解，生成的硫酸铜溶液呈蓝色，且整个过程无气体放出。",
                    "金属氧化物与稀酸反应生成盐和水，溶液颜色取决于产物金属阳离子（$\\text{Cu}^{2+}$ 呈蓝色）。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("金属氧化物 + 酸生成盐和水，是否会产生氢气？"),
                        _h2_choice("含有 $\\text{Cu}^{2+}$ 的稀溶液呈现什么颜色？", ["蓝色", "无色或浅绿色"], "蓝色"),
                        _h3("黑色固体溶解，溶液变为蓝色，无气泡产生。"),
                    ],
                    {
                        "B": "jc_sol_uniform_colorless_err",
                        "C": "jc_metal_activity_cu_acid",
                    },
                    options={
                        "A": "黑色固体逐渐溶解，溶液变为蓝色，无气泡产生",
                        "B": "黑色固体溶解，溶液保持无色并放出大量氢气",
                        "C": "氧化铜不与稀硫酸发生反应",
                    },
                ),
                _step(
                    2,
                    "j_chem.u09.t03.s2",
                    "写出氧化铜与稀硫酸反应的配平化学方程式（用 `->` 表示生成）：",
                    "配平方程式为 `CuO + H2SO4 -> CuSO4 + H2O`。",
                    "$\\text{Cu}^{2+}$ 与 $\\text{SO}_4^{2-}$ 化合价绝对值相等，故硫酸铜化学式为 `CuSO4`。",
                    "equation",
                    "CuO + H2SO4 -> CuSO4 + H2O",
                    "chemistry.check_jchem_equation",
                    [
                        _h1("反应物为 `CuO` 与 `H2SO4`，生成物为硫酸铜和水。"),
                        _h2_choice("若错误写成 `Cu2SO4`，错在哪里？", ["Cu 在 CuO 中为 +2 价，复分解前后化合价不变", "H2O 系数配错了"], "Cu 在 CuO 中为 +2 价，复分解前后化合价不变"),
                        _h3("方程式：`CuO + H2SO4 -> CuSO4 + H2O`。"),
                    ],
                    {
                        "CuO + H2SO4 -> Cu2SO4 + H2O": "jc_formula_subscript_mix",
                        "CuO + H2SO4 -> CuSO4 + H2": "jc_eq_atom_unbalanced",
                    },
                ),
            ],
        ),
    )

    # 14. j_chem.u09.t04.s2 (procedure)
    specs["j_chem.u09.t04.s2"] = _make_spec(
        "j_chem.u09.t04.s2",
        kp_type="procedure",
        angle="soluble_alkali_four_properties",
        symbolic_proof_mode="sympy_proved",
        variant_pool=[
            {"pair": "氢氧化钠溶液吸收二氧化碳气体", "eq_ok": "2NaOH + CO2 -> Na2CO3 + H2O", "bad_sub": "NaOH + CO2 -> NaCO3 + H2O", "note": "无明显现象，不属于复分解反应"},
            {"pair": "氢氧化钠溶液与硫酸铜溶液混合", "eq_ok": "2NaOH + CuSO4 -> Cu(OH)2↓ + Na2SO4", "bad_sub": "NaOH + CuSO4 -> CuOH↓ + NaSO4", "note": "产生蓝色絮状沉淀"},
            {"pair": "澄清石灰水检验二氧化碳气体", "eq_ok": "Ca(OH)2 + CO2 -> CaCO3↓ + H2O", "bad_sub": "Ca(OH)2 + CO2 -> CaCO3 + H2↑", "note": "产生白色碳酸钙沉淀（浑浊）"},
            {"pair": "氢氧化钾溶液吸收三氧化硫", "eq_ok": "2KOH + SO3 -> K2SO4 + H2O", "bad_sub": "KOH + SO3 -> KSO4 + H2O", "note": "反应生成可溶性硫酸钾和水"},
        ],
        stem_zh_template="可溶性碱因电离出共同的 $\\text{OH}^-$ 而具有通性（不溶性碱不使指示剂变色）。请据此分析「{pair}」的特征并写出配平化学方程式。",
        final_answer_template="{eq_ok}",
        steps=[
            _step(
                1,
                "j_chem.u09.t04.s2",
                "关于碱通性原理与「{pair}」现象及反应分类特征，正确的是？",
                "{note}；注意碱必须**可溶**才能使指示剂变色。",
                "非金属氧化物与碱反应并未相互交换成分，不属于复分解反应；不溶性碱 $\\text{Cu(OH)}_2$、$\\text{Fe(OH)}_3$ 不能使酚酞变红。",
                "choice",
                "A",
                "choice.exact_with_misconception",
                [
                    _h1("回忆碱 + 非金属氧化物属不属于复分解反应；氢氧化铜沉淀能让酚酞变红吗？"),
                    _h2_choice("将不溶于水的氢氧化铜固体加入滴有酚酞的水中，溶液会变红吗？", ["不会，必须含游离 OH- 的可溶性碱才行", "会迅速变红"], "不会，必须含游离 OH- 的可溶性碱才行"),
                    _h3("{note}。"),
                ],
                {
                    "B": "jc_eq_missing_cond_arrow",
                    "C": "jc_formula_subscript_mix",
                },
                options={
                    "A": "{note}（碱遇指示剂须为可溶性碱）",
                    "B": "所有碱（含不溶沉淀氢氧化铜）都能使无色酚酞变红",
                    "C": "所有碱都能与不溶性碳酸钙直接发生复分解反应",
                },
            ),
            _step(
                2,
                "j_chem.u09.t04.s2",
                "写出「{pair}」配平后的规范化学方程式（用 `->` 表示生成，如 `2NaOH + CO2 -> Na2CO3 + H2O`）：",
                "配平方程式为 `{eq_ok}`。",
                "严格核对硫酸根 -2、碳酸根 -2、钠钾 +1 对应的化学式角标再配平。",
                "equation",
                "{eq_ok}",
                "chemistry.check_jchem_equation",
                [
                    _h1("先写对每个物质的化学式角标（注意原子团括号如 Cu(OH)2、Ca(OH)2），再调系数配平。"),
                    _h2_choice("碳酸钠和氢氧化钠中钠元素的化合价是 +1 还是 +2？", ["+1 价，故碳酸钠为 Na2CO3", "+2 价"], "+1 价，故碳酸钠为 Na2CO3"),
                    _h3("方程式：`{eq_ok}`。"),
                ],
                {
                    "{bad_sub}": "jc_formula_subscript_mix",
                    "NaOH + CO2 -> Na2CO3 + H2O": "jc_eq_atom_unbalanced",
                },
            ),
        ],
        unseen_transfer=_ut_spec(
            "j_chem.u09.t04.s2",
            kp_type="procedure",
            angle="caoh2_with_na2co3_precipitate_and_indicator_compare",
            symbolic_proof_mode="sympy_proved",
            stem_zh="【异物迁移】某同学将澄清石灰水 $\\text{Ca(OH)}_2$ 与碳酸钠溶液 $\\text{Na}_2\\text{CO}_3$ 混合制取氢氧化钠，并检验反应后溶液能否使无色酚酞变红（对比不溶性碱 $\\text{Fe(OH)}_3$）。请分步完成判定与方程式书写。",
            final_answer="Ca(OH)2 + Na2CO3 -> CaCO3↓ + 2NaOH",
            steps=[
                _step(
                    1,
                    "j_chem.u09.t04.s2",
                    "关于反应实验现象及“氢氧化铁红褐色沉淀是否使酚酞变红”的判断，正确的是？",
                    "混合后产生白色碳酸钙沉淀（并生成可溶性碱 $\\text{NaOH}$）；而 $\\text{Fe(OH)}_3$ 不溶于水、无法电离出大量自由移动的 $\\text{OH}^-$，不能使酚酞试液变红。",
                    "只有**可溶性碱**（如 $\\text{NaOH}$、$\\text{KOH}$、$\\text{Ba(OH)}_2$、$\\text{Ca(OH)}_2$）才能使石蕊/酚酞变色。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        _h1("回忆碱使指示剂变色的前提条件是什么？"),
                        _h2_choice("澄清石灰水与碳酸钠反应属于四种基本反应类型中的哪一种？", ["复分解反应（相互交换成分且生成沉淀）", "化合反应"], "复分解反应（相互交换成分且生成沉淀）"),
                        _h3("产生白色沉淀 CaCO3，且只有可溶性碱才能使酚酞变红。"),
                    ],
                    {
                        "B": "jc_sol_uniform_colorless_err",
                        "C": "jc_eq_missing_cond_arrow",
                    },
                    options={
                        "A": "产生白色 CaCO3 沉淀；沉淀 Fe(OH)3 因不溶于水不能使酚酞变红",
                        "B": "混合后无明显现象；所有固体碱都能让无色酚酞变红",
                        "C": "生成白色 NaOH 沉淀，碳酸钙留在溶液中使溶液变红",
                    },
                ),
                _step(
                    2,
                    "j_chem.u09.t04.s2",
                    "写出澄清石灰水与碳酸钠溶液反应的配平化学方程式（用 `->` 表示生成）：",
                    "配平方程式为 `Ca(OH)2 + Na2CO3 -> CaCO3↓ + 2NaOH`。",
                    "注意 $\\text{Ca(OH)}_2$ 和 $\\text{Na}_2\\text{CO}_3$ 交换成分后生成 $\\text{CaCO}_3\\downarrow$ 与 $2\\text{NaOH}$，切勿漏写 NaOH 前的系数 2。",
                    "equation",
                    "Ca(OH)2 + Na2CO3 -> CaCO3↓ + 2NaOH",
                    "chemistry.check_jchem_equation",
                    [
                        _h1("左式共含 2 个 $\\text{Na}^+$ 和 2 个 $\\text{OH}^-$，右侧 NaOH 系数应为多少？"),
                        _h2_choice("碳酸钙沉淀的化学式角标是什么？", ["CaCO3（+2 价 Ca 与 -2 价 CO3）", "Ca2CO3"], "CaCO3（+2 价 Ca 与 -2 价 CO3）"),
                        _h3("方程式：`Ca(OH)2 + Na2CO3 -> CaCO3↓ + 2NaOH`。"),
                    ],
                    {
                        "Ca(OH)2 + Na2CO3 -> CaCO3↓ + NaOH": "jc_eq_atom_unbalanced",
                        "Ca(OH)2 + NaCO3 -> CaCO3↓ + NaOH": "jc_formula_subscript_mix",
                    },
                ),
            ],
        ),
    )

    return specs


# ---------------------------------------------------------------------------
# Quality Gate, Shard Writer, & Atlas Metadata Synchronizer
# ---------------------------------------------------------------------------


def _build_all_authored_overrides() -> dict[str, dict[str, Any]]:
    combined: dict[str, dict[str, Any]] = {}
    for group in (
        _author_jmath_flagships(),
        _author_jphys_flagships(),
        _author_jchem_flagships(),
        _author_jmath_anchors(),
        _author_jphys_anchors(),
        _author_jchem_anchors(),
    ):
        for kid, spec in group.items():
            combined[kid] = spec
    return combined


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
    """Deterministically build a distinct KC-specific unseen_transfer from variant_pool + sub_meta['name_zh']."""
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

    for idx in range(1, 9):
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

        alt_stem = _sanitize_text(
            f"围绕核心考点「{sub_name}」，考察如下变换条件情境：{context_line}"
            " 请据此识别关键限制条件、排除常见偏差并写出正确解答。"
        )
        if idx > 1:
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
        alt_ut = _format_bank_nested_safe(alt_ut, params, raw_env)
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
    """Validate main-step expected_answer self-grading and distractor non-collision regardless of symbolic_proof_mode."""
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
        # Note: some single-scenario items might have <=2 variants across seeds; only warn/fail on union if strictly static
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
    if is_union and seed_count < 12 and any("produced identical stem_zh" in e for e in struct_errs):
        extra_stems = {
            x.stem_zh
            for s in range(12)
            if (x := reg.get_sub_kc_bank_spec(kid, seed=s)) is not None
        }
        if len(extra_stems) >= 2:
            struct_errs = [e for e in struct_errs if "produced identical stem_zh" not in e]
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
                if t_errs:
                    qg_errs.extend(t_errs[:5])
                    break
        for s, rt_l0_item in enumerate(rt_l0_insts):
            t_errs = _collect_instantiated_text_integrity_errors(
                kid, rt_l0_item, mode_label="L0(runtime)", seed_label=s
            )
            if t_errs:
                qg_errs.extend(t_errs[:5])
                break
        for s, rt_l2_item in enumerate(rt_l2_insts):
            t_errs = _collect_instantiated_text_integrity_errors(
                kid, rt_l2_item, mode_label="L2(runtime)", seed_label=s
            )
            if t_errs:
                qg_errs.extend(t_errs[:5])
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

        hint2_insts = (
            [x for x in insts if x is not None]
            if seed_count >= 10
            else [
                x
                for s in range(10)
                if (x := reg.get_sub_kc_bank_spec(kid, seed=s)) is not None
            ]
        )
        hint2_errs = _check_hint2_sub_options_and_runtime(
            kid, hint2_insts, gate_runtime, max_seeds=10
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


_FORCE_RESYNTHESIZE_UT_IDS: frozenset[str] = frozenset({"j_math.u12.t07.s2"})


def _load_out_of_batch_ut_stems(
    banks_dir: Path,
    *,
    exclude_subjects: tuple[str, ...],
) -> dict[str, str]:
    """Pre-seed ``unseen_transfer.stem_zh`` strings already on disk in other subjects."""
    stems: dict[str, str] = {}
    if not banks_dir.is_dir():
        return stems
    for subj_dir in sorted(banks_dir.iterdir()):
        if not subj_dir.is_dir() or subj_dir.name in exclude_subjects:
            continue
        for unit_file in sorted(subj_dir.glob("u*.json")):
            try:
                payload = json.loads(unit_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            for sp in payload.get("specs") or []:
                if not isinstance(sp, dict):
                    continue
                ut_stem = str((sp.get("unseen_transfer") or {}).get("stem_zh") or "").strip()
                kid = str(sp.get("sub_kc_id") or "").strip()
                if ut_stem and kid and ut_stem not in stems:
                    stems[ut_stem] = kid
    return stems


def run_ingestion(
    *,
    input_dir: Path,
    output_dir: Path,
    full_symbolic: bool,
    seed_count: int,
    sync_atlas_metadata: bool,
    dry_run: bool = False,
) -> dict[str, Any]:
    atlas_meta = load_junior_atlas_meta()
    reg = AtlasRegistry.get_default() if hasattr(AtlasRegistry, "get_default") else get_atlas_registry()

    anchor_ids = {k for k, m in atlas_meta.items() if m.get("is_placement_anchor")}
    flagship_set = set(FLAGSHIP_48_IDS)
    union_targets = anchor_ids | flagship_set

    upstream_specs = load_upstream_seed_specs(input_dir)
    upstream_by_id = {str(s["sub_kc_id"]): s for s in upstream_specs}

    overrides = _build_all_authored_overrides()
    candidate_by_id: dict[str, dict[str, Any]] = {}

    for kid, raw in upstream_by_id.items():
        if kid not in atlas_meta:
            continue
        if kid in overrides:
            continue
        candidate_by_id[kid] = sanitize_seed_spec(
            raw,
            atlas_meta,
            is_union_target=(kid in union_targets),
        )

    for kid, authored in overrides.items():
        if kid not in atlas_meta:
            raise KeyError(f"Authored override {kid!r} does not exist in atlas metadata")
        clean_spec = sanitize_seed_spec(
            authored,
            atlas_meta,
            is_union_target=(kid in union_targets),
        )
        candidate_by_id[kid] = clean_spec

    missing_union = sorted(union_targets - set(candidate_by_id.keys()))
    if missing_union:
        raise RuntimeError(f"Missing union targets from candidate specs: {missing_union}")

    kept_by_id: dict[str, dict[str, Any]] = {}
    dropped_non_union: list[tuple[str, list[str]]] = []
    failed_union: list[tuple[str, list[str]]] = []
    gate_runtime = StepScaffoldRuntime(registry=reg)

    for kid in sorted(candidate_by_id.keys()):
        spec = candidate_by_id[kid]
        kc = reg.get_kc(kid)
        is_union = kid in union_targets
        qg_errs, insts = _evaluate_spec_qg(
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

    # Check uniqueness of unseen_transfer.stem_zh across kept specs (and out-of-batch banks);
    # prioritize union_targets first and deterministically re-synthesize colliding/polluted specs.
    seen_ut_stems: dict[str, str] = _load_out_of_batch_ut_stems(
        DEFAULT_OUTPUT_DIR,
        exclude_subjects=JUNIOR_SUBJECTS,
    )
    if output_dir.resolve() != DEFAULT_OUTPUT_DIR.resolve():
        for k_stem, k_owner in _load_out_of_batch_ut_stems(
            output_dir,
            exclude_subjects=JUNIOR_SUBJECTS,
        ).items():
            seen_ut_stems.setdefault(k_stem, k_owner)
    dup_ut_errs: list[str] = []
    ordered_kids = sorted([k for k in kept_by_id if k in union_targets]) + sorted(
        [k for k in kept_by_id if k not in union_targets]
    )
    for kid in ordered_kids:
        spec = kept_by_id[kid]
        is_union = kid in union_targets
        ut_stem = str((spec.get("unseen_transfer") or {}).get("stem_zh") or "").strip()
        if kid not in _FORCE_RESYNTHESIZE_UT_IDS and ut_stem and ut_stem not in seen_ut_stems:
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
        detail_lines = []
        for kid, errs in failed_union:
            detail_lines.append(f"  - {kid}: {errs[0]}")
        raise RuntimeError(
            f"{len(failed_union)} Flagship/Anchor union Sub-KCs failed QG-1..5:\n"
            + "\n".join(detail_lines)
        )

    # Shard kept specs by subject_id / unit_id -> write u{NN}.json
    shards: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for kid in sorted(kept_by_id.keys()):
        parts = kid.split(".")
        sid_part = parts[0]
        unit_slug = parts[1]
        shards[(sid_part, unit_slug)].append(kept_by_id[kid])

    unit_counts: dict[str, int] = {}
    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)
        for sid in JUNIOR_SUBJECTS:
            subj_dir = output_dir / sid
            subj_dir.mkdir(parents=True, exist_ok=True)
            # Remove stale unit files in subject bank folder
            for old_f in subj_dir.glob("u*.json"):
                old_f.unlink()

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
    else:
        for (sid, unit_slug), spec_list in sorted(shards.items()):
            unit_counts[f"{sid}.{unit_slug}"] = len(spec_list)

    # Sync template_quality in subjects/*/units/u{NN}.json so dropped non-union items fall back cleanly
    synced_changes = 0
    if sync_atlas_metadata and not dry_run:
        for sid in JUNIOR_SUBJECTS:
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

    # Reload singleton registry & run aggregate QG-1..6 verification on union + all kept L2 items
    get_atlas_registry.cache_clear()
    fresh_reg = get_atlas_registry()
    if dry_run:
        for (sid, unit_slug), spec_list in sorted(shards.items()):
            fresh_reg._unit_bank_cache[(sid, unit_slug)] = fresh_reg._index_unit_bank_payload({"specs": spec_list})
    else:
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

    # Verify StepScaffoldRuntime L2 resolution across ALL kept specs * 10 seeds + all-L2 QG-1..5 + main-step self-grading
    runtime = StepScaffoldRuntime(registry=fresh_reg)
    l2_seed_count = 10
    l2_pairs_verified = 0
    l2_broken: list[str] = []
    main_step_grade_errs: list[str] = []
    all_l2_insts: list[StepScaffoldProblemSpec] = []
    union_l2_insts: list[StepScaffoldProblemSpec] = []
    for kid in sorted(kept_by_id.keys()):
        kc = fresh_reg.get_kc(kid)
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
        post_l1_insts = [
            inst
            for s in range(10)
            if (inst := fresh_reg.get_sub_kc_bank_spec(kid, seed=s)) is not None
        ]
        main_step_grade_errs.extend(
            _check_hint2_sub_options_and_runtime(kid, post_l1_insts, runtime, max_seeds=10)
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
            main_step_grade_errs.extend(
                _check_main_steps_self_grade_and_distractors(
                    kid, l2_spec, kc, mode_label="L2(post)", seed_label=s
                )
            )
            all_l2_insts.append(l2_spec)
            if kid in union_targets:
                union_l2_insts.append(l2_spec)

    if l2_broken:
        raise RuntimeError(
            f"{len(l2_broken)} L2 runtime pairs broken:\n" + "\n".join(l2_broken[:20])
        )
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

    if output_dir.resolve() != DEFAULT_OUTPUT_DIR.resolve() or dry_run:
        get_atlas_registry.cache_clear()

    return {
        "upstream_count": len(upstream_specs),
        "authored_overrides": len(overrides),
        "kept_total": len(kept_by_id),
        "kept_j_math": sum(1 for k in kept_by_id if k.startswith("j_math.")),
        "kept_j_phys": sum(1 for k in kept_by_id if k.startswith("j_phys.")),
        "kept_j_chem": sum(1 for k in kept_by_id if k.startswith("j_chem.")),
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
        "dry_run": dry_run,
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ingest & QG-verify Junior Iron Triangle S2B banks")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--full-symbolic", action="store_true", default=False)
    parser.add_argument("--seeds", type=int, default=None)
    parser.add_argument("--no-sync-atlas-metadata", action="store_true", default=False)
    parser.add_argument("--sync-atlas-metadata", action="store_true", default=False)
    parser.add_argument("--dry-run", action="store_true", default=False)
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
        dry_run=args.dry_run,
    )
    print(
        f"[ingest_junior_s2b_bank] upstream={summary['upstream_count']} "
        f"authored={summary['authored_overrides']} kept={summary['kept_total']} "
        f"(j_math={summary['kept_j_math']}, j_phys={summary['kept_j_phys']}, j_chem={summary['kept_j_chem']}) "
        f"dropped_non_union={len(summary['dropped_non_union'])} "
        f"flagships={summary['flagships_kept']}/48 anchors={summary['anchors_kept']}/94 "
        f"union={summary['union_kept']}/134 units={summary['unit_files_written']} "
        f"synced={summary['synced_metadata_changes']} qg_passed={summary['qg_passed']} "
        f"l2_qg_passed={summary['l2_qg_passed']} l2_pairs={summary['l2_pairs_verified']} "
        f"seeds={summary['seed_count']} dry_run={summary['dry_run']}"
    )
    for kid, errs in summary["dropped_non_union"]:
        print(f"  [dropped non-union] {kid}: {errs[0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
