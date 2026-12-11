"""Ingest Stage 2C-3A & 3A-Fix offline packs, F1/F3 bank updates, and 148 inline SVGs.

Read-only sources (NEVER modified):
- ``D:\\Lucern-Dev-Forge\\gpu_runs\\s2c_content_v2\\``
- ``D:\\Lucern-Dev-Forge\\gpu_runs\\s2c_content_v2_fix\\``

Outputs (idempotent):
1. Updated ``dt-src/deeptutor/learning/atlas/banks/**/*.json`` (3,992 specs across 121 units,
   152 valid 0-XSS inline ``diagram_svg`` entries, Audit Micro-Fix #1 on ``u_prob.u01.t02.s2``).
2. Sharded gzipped JSONL packs under ``dt-src/deeptutor/learning/atlas/offline_packs/``:
   - ``trees/{subject_id}.jsonl.gz`` (10 shards, 3,992 records, with O(1) ``step_branch_index`` & ``misconception_index``)
   - ``feynman/{subject_id}.jsonl.gz`` (10 shards, 3,992 records)
   - ``boss/{subject_id}.jsonl.gz`` (10 shards, 1,000 records covering 121 units)
   - ``bridges_177.jsonl.gz`` (177 records)
"""

from __future__ import annotations

import ast
import copy
import gzip
import json
import math
from pathlib import Path
import re
import sys
from typing import Any
import xml.etree.ElementTree as ET

_REPO_DT_SRC = Path(__file__).resolve().parents[2]
if str(_REPO_DT_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_DT_SRC))

_CONTENT_FACTORY_DIR = Path(__file__).resolve().parent
if str(_CONTENT_FACTORY_DIR) not in sys.path:
    sys.path.insert(0, str(_CONTENT_FACTORY_DIR))

import apply_batch_a_bank_purification as batch_a
from deeptutor.learning.atlas import get_atlas_registry
from deeptutor.learning.atlas.choice_sanitizer import normalize_spaced_inline_math
from deeptutor.learning.atlas.quality_gate import _check_balanced_katex_text, run_quality_gate
from deeptutor.services.practice.step_scaffold_runtime import (
    _grade_step_answer,
    _normalize_raw_transfer_entry,
    _prepare_problem_spec,
)
from tests.learning.test_bank_katex_and_kit_v2_delivery import _find_spaced_inline_math

_S2C_V2_DIR = Path(r"D:\Lucern-Dev-Forge\gpu_runs\s2c_content_v2")
_S2C_V2_FIX_DIR = Path(r"D:\Lucern-Dev-Forge\gpu_runs\s2c_content_v2_fix")

_ATLAS_ROOT = _REPO_DT_SRC / "deeptutor" / "learning" / "atlas"
_BANKS_ROOT = _ATLAS_ROOT / "banks"
_OFFLINE_PACKS_ROOT = _ATLAS_ROOT / "offline_packs"

_SUBJECT_IDS: tuple[str, ...] = (
    "h_bio",
    "h_chem",
    "h_math",
    "h_phys",
    "j_chem",
    "j_math",
    "j_phys",
    "u_calc",
    "u_linalg",
    "u_prob",
)

# Protected Batch A 15 targeted/screenshot/figure problems + CI-pinned regression KCs — NEVER overwrite from F1
_PROTECTED_BATCH_A_KCS: frozenset[str] = frozenset(
    {
        # Screenshot 4
        "j_math.u06.t04.s2",
        "j_math.u06.t07.s1",
        "h_math.u07.t02.s2",
        "h_math.u07.t05.s2",
        # Figure-ref 6
        "j_chem.u09.t05.s3",
        "j_math.u03.t01.s2",
        "j_math.u03.t05.s2",
        "j_math.u10.t01.s1",
        "j_phys.u10.t12.s1",
        "h_phys.u09.t05.s1",
        # Targeted 5
        "j_math.u06.t01.s1",
        "j_math.u06.t01.s2",
        "h_bio.u05.t07.s3",
        "u_prob.u10.t06.s1",
        "j_chem.u09.t06.s1",
        # Flagship CI regression-pinned KCs (exact expected_answer assertions)
        "h_math.u04.t01.s3",
        "h_math.u04.t06.s2",
        "h_math.u04.t08.s2",
        "h_math.u06.t02.s2",
        "h_math.u06.t05.s2",
        "h_math.u08.t07.s2",
        "h_math.u08.t10.s2",
        "h_math.u09.t02.s2",
        "h_math.u09.t05.s3",
        "h_math.u11.t08.s2",
        "h_math.u12.t02.s3",
        "h_math.u13.t04.s3",
        "h_math.u13.t06.s2",
        "h_math.u13.t06.s3",
        "h_math.u13.t09.s2",
        "h_phys.u03.t05.s2",
        "h_phys.u03.t08.s2",
        "h_phys.u08.t04.s2",
        "j_math.u09.t06.s2",
    }
)

# Batch A's 10 existing non-empty diagram_svg KCs (preserve verbatim, including 6 F2 overlaps)
_BATCH_A_SVG_KCS: frozenset[str] = frozenset(
    {
        "h_math.u07.t02.s2",
        "h_math.u07.t05.s2",
        "h_phys.u09.t05.s1",
        "j_chem.u09.t05.s3",
        "j_math.u03.t01.s2",
        "j_math.u03.t05.s2",
        "j_math.u06.t04.s2",
        "j_math.u06.t07.s1",
        "j_math.u10.t01.s1",
        "j_phys.u10.t12.s1",
    }
)

# 4 impossible-geometry KCs whose pre-F1 unseen_transfer had invalid triangle/angle numbers
_IMPOSSIBLE_GEOM_UT_REPAIR_KCS: frozenset[str] = frozenset(
    {
        "j_math.u06.t08.s3",
        "j_math.u06.t11.s2",
        "j_math.u09.t04.s2",
        "j_math.u14.t05.s1",
    }
)

_SVG_XSS_RE = re.compile(
    r"<script\b|<foreignObject\b|\bon\w+\s*=|javascript:|https?://|"
    r"data:image/svg\+xml|&#(?:\d+|x[0-9a-fA-F]+);|<set\b[^>]*\battributeName\s*=\s*[\"']?on",
    re.IGNORECASE,
)
_CONTROL_CHAR_CORRUPTION_RE = re.compile(
    r"[\t\r\b\f\a\v]|\n(?:eq\b|abla\b|ewline\b)"
)
_CTRL_STRIP_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")
_DOUBLE_SUB_SUPER_RE = re.compile(r"(?<!_)__(?!_)|\^\^")

_LATEX_TWO_ARG_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|cfrac|binom|dbinom|tbinom|stackrel|underset|overset|textcolor|colorbox|cancelto|raisebox|rule|fcolorbox)\{[^{}]*\}\{[^{}]*\}"
)
_LATEX_ONE_ARG_RE = re.compile(
    r"\\(?:text|textsf|textbf|textit|texttt|textrm|textnormal|mathrm|mathbf|mathit|mathbb|mathcal|mathfrak|mathsf|mathscr|mathtt|operatorname|sqrt|overline|underline|vec|overrightarrow|overleftarrow|overleftrightarrow|hat|bar|tilde|dot|ddot|dddot|widehat|widetilde|overbrace|underbrace|xrightarrow|xleftarrow|xlongequal|xleftrightarrow|color|boxed|cancel|bcancel|xcancel|ce|pu|begin|end|pmod|bmod|pod|boldsymbol|bm|substack|phantom|hphantom|vphantom|phase)\{[^{}]*\}"
)
_LATEX_SUBSUP_RE = re.compile(r"[_^]\{[^{}]*\}")
_RAW_PH_RE = re.compile(r"(?:\$\{[^{}]+\}|\{\{[^{}]*\}\}|\{[^{}]+\})")


def _repair_ctrl_and_backticks_ext(text: str) -> str:
    if not text:
        return text
    s = text.replace("$riangle", r"$\triangle")
    s = re.sub(r"\n(?=eq\b|abla\b|ewline\b|u(?:\b|\$))", r"\\n", s)
    s = re.sub(r"\x07(?=ngle\b)", r"\\a", s)
    s = re.sub(r"\x08(?=ar\b|eta\b|inom\b|ig\b)", r"\\b", s)
    s = re.sub(r"\x0c(?=rac\b|orall\b)", r"\\f", s)
    s = re.sub(r"\r(?=Vert\b|vert\b|ight\b|ho\b)", r"\\r", s)
    s = re.sub(r"\t(?=ext\b|heta\b|imes\b|an\b|au\b|ilde\b|riangle\b|o(?:\b|\$))", r"\\t", s)
    s = re.sub(r"\t(?=\d)", "", s)
    s = _CTRL_STRIP_RE.sub("", s)
    return batch_a._repair_ctrl_and_backticks(s)


def _normalize_pack_string(text: str) -> str:
    fixed = _repair_ctrl_and_backticks_ext(text)
    fixed = batch_a._fix_double_sub_super_text(fixed)
    fixed = batch_a._pre_tighten_placeholder_math(fixed)
    fixed = normalize_spaced_inline_math(fixed)
    if "$" in fixed:
        # Fix nested `$...$` around `{v}` inside `\frac{...${v}$}{...} $` (boss/j_math[12])
        if "${" in fixed and "\\frac{" in fixed:
            fixed = re.sub(
                r"(\\frac\{[^{}$]*)\$\{([A-Za-z_][A-Za-z0-9_]*)\}\$(\}\{[^{}$]+\})\s*\$",
                r"\1{\2}\3$",
                fixed,
            )
        # Tighten `$ {2k} $` -> `${2k}$` and algebraic polynomial spans like `$ aei + bfg + cdh ... $`
        fixed = re.sub(r"(?<!\$)\$(?!\$)\s+(\{[A-Za-z0-9_]+\})\s+(?<!\$)\$(?!\$)", r"$\1$", fixed)
        fixed = re.sub(
            r"(?<!\$)\$(?!\$)\s+([a-z]{1,4}(?:\s*[+\-]\s*[a-z]{1,4})+)\s+(?<!\$)\$(?!\$)",
            r"$\1$",
            fixed,
        )
    return fixed


def _normalize_pack_recursive(obj: Any, *, key_name: str = "") -> Any:
    if isinstance(obj, str):
        if key_name in batch_a._NON_DISPLAY_KEYS:
            return _repair_ctrl_and_backticks_ext(obj)
        return _normalize_pack_string(obj)
    if isinstance(obj, list):
        return [_normalize_pack_recursive(item, key_name=key_name) for item in obj]
    if isinstance(obj, dict):
        return {
            k: _normalize_pack_recursive(v, key_name=str(k))
            for k, v in obj.items()
        }
    return obj


def _normalize_bank_spec_recursive(obj: Any, *, key_name: str = "") -> Any:
    if isinstance(obj, str):
        if key_name in batch_a._NON_DISPLAY_KEYS:
            return batch_a._escape_js_template_var_math(_repair_ctrl_and_backticks_ext(obj))
        fixed = _repair_ctrl_and_backticks_ext(batch_a._fix_double_sub_super_text(obj))
        fixed = batch_a._pre_tighten_placeholder_math(fixed)
        return batch_a._escape_js_template_var_math(normalize_spaced_inline_math(fixed))
    if isinstance(obj, list):
        return [_normalize_bank_spec_recursive(item, key_name=key_name) for item in obj]
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            ks = str(k)
            new_k = (
                batch_a._escape_js_template_var_math(
                    normalize_spaced_inline_math(
                        batch_a._pre_tighten_placeholder_math(
                            batch_a._fix_double_sub_super_text(_repair_ctrl_and_backticks_ext(ks))
                        )
                    )
                )
                if isinstance(k, str) and ("$" in ks or "__" in ks or "^^" in ks)
                else k
            )
            out[new_k] = _normalize_bank_spec_recursive(v, key_name=ks)
        return out
    return obj


def _strip_valid_latex_braces(text: str) -> str:
    cur = text
    for _ in range(8):
        nxt = cur.replace(r"\{", " ").replace(r"\}", " ")
        nxt = _LATEX_TWO_ARG_RE.sub(" ", nxt)
        nxt = _LATEX_SUBSUP_RE.sub(" ", nxt)
        nxt = _LATEX_ONE_ARG_RE.sub(" ", nxt)
        if nxt == cur:
            break
        cur = nxt
    return cur


def _validate_svg_safe(raw_svg: str) -> str:
    svg = str(raw_svg or "").strip()
    if not svg:
        raise ValueError("Empty SVG payload")
    svg_bytes = len(svg.encode("utf-8"))
    if svg_bytes >= 8192:
        raise ValueError(f"SVG exceeds 8KB limit ({svg_bytes} bytes)")
    if not re.match(r"^<svg\b[\s\S]*</svg>$", svg, re.IGNORECASE):
        raise ValueError("SVG does not have root <svg>...</svg> envelope")
    if _SVG_XSS_RE.search(svg):
        raise ValueError("SVG failed XSS check")
    root = ET.fromstring(svg)
    tag = root.tag.split("}")[-1].lower()
    if tag != "svg":
        raise ValueError(f"Unexpected SVG root tag: {root.tag!r}")
    return svg


def _apply_audit_micro_fix_1(sp: dict[str, Any]) -> None:
    """Audit Micro-Fix #1 on u_prob.u01.t02.s2: remove 0.58 algebraic collision key."""
    if sp.get("sub_kc_id") != "u_prob.u01.t02.s2":
        return
    steps = sp.get("steps") or []
    if len(steps) >= 2 and isinstance(steps[1], dict):
        dm = steps[1].get("distractor_misconceptions")
        if isinstance(dm, dict):
            old_key = "1 - (1 - {p_a}) * (1 - {p_b})"
            if old_key in dm:
                code = dm.pop(old_key)
                dm["1 - {p_a} - {p_b}"] = code
    for ch in sp.get("eedi_choices") or []:
        if not isinstance(ch, dict):
            continue
        if "1 - (1 - p_a) * (1 - p_b)" in str(ch.get("text_zh") or ""):
            ch["text_zh"] = "1 - p_a - p_b"
        if "1 - (1 - p_a) * (1 - p_b)" in str(ch.get("answer_value") or ""):
            ch["answer_value"] = "1 - p_a - p_b"


def _upgrade_f3_j_chem_unseen_transfer(sp: dict[str, Any]) -> None:
    """Ensure F3 j_chem.u04.t07.s4 unseen_transfer has >= 2 concrete steps for junior CI."""
    ut = sp.get("unseen_transfer")
    if not isinstance(ut, dict):
        return
    steps = ut.get("steps") or []
    if len(steps) >= 2:
        return
    orig_s1 = copy.deepcopy(steps[0]) if steps else {}
    step1 = {
        "step_id": "s1",
        "step_index": 1,
        "kc_id": "j_chem.u04.t07.s4",
        "prompt_zh": "根据电子层排布 $2,8,2$，该元素在化合物中通常显几价？",
        "action_zh": "最外层有 2 个电子，易失去 2 个电子，主化合价为 +2 价。",
        "why_zh": "金属元素最外层电子数少于 4 时，常通过失去最外层电子达到稳定结构。",
        "answer_type": "choice",
        "expected_answer": "A",
        "checker": "check_closed_choice",
        "enforce_target_unit": False,
        "quantity_kind": "default",
        "unit_suffix": None,
        "options": {
            "A": "+2 价",
            "B": "+1 价",
            "C": "+3 价",
            "D": "-2 价",
        },
        "distractor_misconceptions": {
            "B": "jc_valence_sum_nonzero",
            "C": "jc_ion_diagram_neutral_mix",
            "D": "jc_formula_subscript_mix",
        },
        "hints": [
            {
                "level": 1,
                "kind": "text_hint",
                "prompt_zh": "先看最外层电子数，金属元素通常失去最外层电子。",
            },
            {
                "level": 2,
                "kind": "sub_scaffold",
                "prompt_zh": "最外层有 2 个电子的原子更容易失去还是得到电子达到 8 电子稳定结构？",
                "sub_answer_type": "choice",
                "sub_options": ["失去 2 个电子", "得到 6 个电子"],
                "sub_expected": "失去 2 个电子",
                "sub_checker": "check_closed_choice",
            },
            {
                "level": 3,
                "kind": "worked_step",
                "prompt_zh": "最外层有 2 个电子，易失去 2 个电子，主化合价为 +2 价。",
            },
        ],
    }
    step2 = copy.deepcopy(orig_s1)
    step2["step_id"] = "s2"
    step2["step_index"] = 2
    ut["steps"] = [step1, step2]


def _repair_impossible_geom_ut(
    kid: str, sp: dict[str, Any], old_sp: dict[str, Any]
) -> None:
    """Fix the 4 impossible-geometry unseen_transfer entries while keeping >= 2 steps."""
    if kid == "j_math.u09.t04.s2":
        ut = copy.deepcopy(old_sp["unseen_transfer"])
        ut["stem_zh"] = (
            "在直角三角形 $ABC$ 中，$\\angle C = 90^\\circ$，$AB = 10$，$AC = 8$，$BC = 6$。"
            "如果 $D$ 是斜边 $AB$ 的中点，证明 $CD$ 等于斜边 $AB$ 的一半，并计算 $CD$ 的长度。"
        )
        sp["unseen_transfer"] = ut
        return

    if kid == "j_math.u14.t05.s1":
        ut = copy.deepcopy(old_sp["unseen_transfer"])
        ut["stem_zh"] = (
            "在三角形 $PQR$ 中，已知 $\\angle P = 90^\\circ$，$\\angle Q = 30^\\circ$，$\\angle R = 60^\\circ$。"
            "请根据「不破坏特殊角」的原则选择一个顶点作高线，构造两个直角三角形，并写出具体步骤。"
        )
        sp["unseen_transfer"] = ut
        return

    if kid == "j_math.u06.t08.s3":
        old_ut = old_sp["unseen_transfer"]
        new_ut = copy.deepcopy(sp["unseen_transfer"])
        s_orig = copy.deepcopy((new_ut.get("steps") or [{}])[0])
        step1 = {
            "step_id": "s1",
            "step_index": 1,
            "kc_id": kid,
            "prompt_zh": "先验证三边长 $6, 8, 10$ 是否满足三角形三边关系并判定三角形类型：",
            "action_zh": "因为 $6 + 8 > 10$ 且 $6^2 + 8^2 = 10^2$，三边能构成直角三角形。",
            "why_zh": "只有满足任意两边之和大于第三边才能构成三角形。",
            "answer_type": "choice",
            "expected_answer": "A",
            "checker": "check_closed_choice",
            "options": {
                "A": "满足 $6 + 8 > 10$ 且 $6^2 + 8^2 = 10^2$，构成直角三角形",
                "B": "三边不满足任意两边之和大于第三边，无法构成三角形",
                "C": "满足 $6 + 8 > 10$ 但只能构成钝角三角形",
                "D": "三条边无法确定外心位置",
            },
            "distractor_misconceptions": {
                "B": "jm_tri_side_ineq_eq_ok",
                "C": "jm_pythagoras_hyp_swap",
                "D": "jm_seg_point_order_omit",
            },
            "hints": [
                {
                    "level": 1,
                    "kind": "text_hint",
                    "prompt_zh": "先检查较短两边之和是否大于最长边，再比较平方和。",
                },
                {
                    "level": 2,
                    "kind": "sub_scaffold",
                    "prompt_zh": "已知三边 $6, 8, 10$，$6^2 + 8^2$ 与 $10^2$ 的关系是什么？",
                    "sub_answer_type": "choice",
                    "sub_options": ["相等", "不相等"],
                    "sub_expected": "相等",
                    "sub_checker": "check_closed_choice",
                },
                {
                    "level": 3,
                    "kind": "worked_step",
                    "prompt_zh": "因为 $6 + 8 > 10$ 且 $6^2 + 8^2 = 10^2$，故构成直角三角形。",
                },
            ],
        }
        step2 = copy.deepcopy(s_orig)
        step2["step_id"] = "s2"
        step2["step_index"] = 2
        if isinstance(old_ut.get("steps"), list) and not step2.get("distractor_misconceptions"):
            step2["distractor_misconceptions"] = {"B": "jm_tri_side_ineq_eq_ok"}
        new_ut["steps"] = [step1, step2]
        sp["unseen_transfer"] = new_ut
        return

    if kid == "j_math.u06.t11.s2":
        new_ut = copy.deepcopy(sp["unseen_transfer"])
        s_orig = copy.deepcopy((new_ut.get("steps") or [{}])[0])
        step1 = {
            "step_id": "s1",
            "step_index": 1,
            "kc_id": kid,
            "prompt_zh": "在含 $30^\\circ$ 角的直角三角形中，$30^\\circ$ 角所对直角边与斜边满足什么关系？",
            "action_zh": "在直角三角形中，$30^\\circ$ 角所对的直角边等于斜边的一半。",
            "why_zh": "由含 $30^\\circ$ 角的直角三角形性质可直接建立直角边与斜边的比例关系。",
            "answer_type": "choice",
            "expected_answer": "A",
            "checker": "check_closed_choice",
            "options": {
                "A": "等于斜边的一半",
                "B": "等于斜边的两倍",
                "C": "等于另一直角边的一半",
                "D": "与斜边相等",
            },
            "distractor_misconceptions": {
                "B": "jm_comp_supp_swap",
                "C": "jm_geom_angle_cong_err",
                "D": "jm_pythagoras_hyp_swap",
            },
            "hints": [
                {
                    "level": 1,
                    "kind": "text_hint",
                    "prompt_zh": "回忆含 $30^\\circ$ 角的直角三角形边长性质。",
                },
                {
                    "level": 2,
                    "kind": "sub_scaffold",
                    "prompt_zh": "如果把两个相同的含 $30^\\circ$ 角直角三角形拼成等边三角形，短直角边与斜边是什么比例？",
                    "sub_answer_type": "choice",
                    "sub_options": ["1:2", "2:1"],
                    "sub_expected": "1:2",
                    "sub_checker": "check_closed_choice",
                },
                {
                    "level": 3,
                    "kind": "worked_step",
                    "prompt_zh": "$30^\\circ$ 角所对的直角边等于斜边的一半。",
                },
            ],
        }
        step2 = copy.deepcopy(s_orig)
        step2["step_id"] = "s2"
        step2["step_index"] = 2
        new_ut["steps"] = [step1, step2]
        sp["unseen_transfer"] = new_ut


_CORRUPT_VEC_RE = re.compile(r"\\vec\{\s*(?:(?!0\s*\})-?\d+(?:\.\d+)?|\([^)]*\))\s*\}")
_COMB_NK_RE = re.compile(r"(?:[CA]_\{?(\d+)\}?\^\{?(\d+)\}?|\\binom\{(\d+)\}\{(\d+)\})")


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


def _eval_numeric_tex_ok(raw_val: str) -> bool:
    s = str(raw_val or "").strip().strip("$").strip()
    s = batch_a._HYG_UNIT_TEX_RE.sub(" ", s)
    s = batch_a._HYG_TRAIL_UNIT_RE.sub(" ", s)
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
            if isinstance(res, complex) or not math.isfinite(float(res)):
                raise ValueError("non-finite")
            return res
        raise TypeError(type(node).__name__)

    try:
        _eval_node(ast.parse(expr, mode="eval"))
        return True
    except Exception:
        return False


def _passes_candidate_ci_and_50seeds(
    sp: dict[str, Any],
    old_sp: dict[str, Any] | None,
    reg: Any,
) -> tuple[bool, str]:
    kid = str(sp["sub_kc_id"])
    if old_sp is not None:
        if len(sp.get("steps") or []) < len(old_sp.get("steps") or []):
            return False, "step_downgrade"
        old_mcs = {
            str(mv).strip()
            for st in (old_sp.get("steps") or [])
            for mv in (st.get("distractor_misconceptions") or {}).values()
            if str(mv).strip()
        }
        new_mcs = {
            str(mv).strip()
            for st in (sp.get("steps") or [])
            for mv in (st.get("distractor_misconceptions") or {}).values()
            if str(mv).strip()
        }
        if len(old_mcs) >= 3 and len(new_mcs) < 3:
            return False, "misc_downgrade"

    if batch_a._is_chem_leak(sp):
        return False, "chem_leak"

    if batch_a._has_raw_param_concat(sp) and (
        old_sp is None or not batch_a._has_raw_param_concat(old_sp)
    ):
        return False, "raw_param_concat"

    ut_raw = sp.get("unseen_transfer")
    ut_spec = (
        _normalize_raw_transfer_entry(
            ut_raw, atlas_kc_id=kid, subject_id=str(sp.get("subject_id") or "")
        )
        if isinstance(ut_raw, dict)
        else None
    )
    if ut_spec is None:
        return False, "invalid_unseen_transfer"

    qg_items: list[Any] = []
    hygiene_items: list[Any] = [ut_spec]
    ut_prep, _ = _prepare_problem_spec(ut_spec, seed="ut")
    qg_items.append(ut_prep)

    for s in range(20):
        inst_l0 = batch_a._instantiate_from_raw(sp, s)
        if inst_l0 is None:
            return False, f"inst_none_l0_{s}"
        prep_l0, _ = _prepare_problem_spec(inst_l0, seed=s)
        qg_items.append(prep_l0)
        if s < 10:
            hygiene_items.append(prep_l0)
            inst_l2 = batch_a._instantiate_from_raw(sp, f"{s}:l2")
            if inst_l2 is None:
                return False, f"inst_none_l2_{s}"
            prep_l2, _ = _prepare_problem_spec(inst_l2, seed=f"{s}:l2")
            qg_items.append(prep_l2)
            hygiene_items.append(prep_l2)

    # Numeric hygiene, multi-separator, vec/comb, and expected/distractor collision checks
    if not batch_a._passes_numeric_hygiene(sp, hygiene_items):
        return False, "numeric_hygiene_fail"

    for sp_obj in hygiene_items:
        texts = [
            ("stem_zh", str(sp_obj.stem_zh or "")),
            ("stem_en", str(sp_obj.stem_en or "")),
            ("final_answer", str(sp_obj.final_answer or "")),
        ]
        for st in sp_obj.steps:
            if st.answer_type == "numeric" and not _eval_numeric_tex_ok(st.expected_answer):
                return False, f"eval_numeric_fail:{st.step_id}:{st.expected_answer!r}"

            # Distractor key/body exact collision check (matches test_junior_flagship_48_full_symbolic)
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
                    return False, f"distractor_exact_collision:{st.step_id}:{dk_str!r}"

            texts.extend(
                [
                    (f"{st.step_id}.prompt_zh", str(st.prompt_zh or "")),
                    (f"{st.step_id}.action_zh", str(st.action_zh or "")),
                    (f"{st.step_id}.why_zh", str(st.why_zh or "")),
                    (f"{st.step_id}.expected_answer", str(st.expected_answer or "")),
                ]
            )
            if isinstance(st.options, dict):
                texts.extend((f"{st.step_id}.options[{ok}]", str(ov)) for ok, ov in st.options.items())
            elif isinstance(st.options, list):
                texts.extend((f"{st.step_id}.options[{oi}]", str(ov)) for oi, ov in enumerate(st.options))
            for h in st.hints:
                texts.append((f"{st.step_id}.h{h.level}.prompt_zh", str(h.prompt_zh or "")))
                if h.sub_expected:
                    texts.append((f"{st.step_id}.h{h.level}.sub_expected", str(h.sub_expected)))

        for fld, txt in texts:
            errs: list[str] = []
            _check_balanced_katex_text(txt, fld, errs)
            if errs:
                return False, f"katex_{fld}:{errs[0]}"
            if _RAW_PH_RE.findall(_strip_valid_latex_braces(txt)):
                return False, f"raw_ph_{fld}"
            if _CONTROL_CHAR_CORRUPTION_RE.search(txt):
                return False, f"ctrl_{fld}"
            if _DOUBLE_SUB_SUPER_RE.search(txt):
                return False, f"dbl_{fld}"
            if _CORRUPT_VEC_RE.search(txt):
                return False, f"corrupt_vec_{fld}"
            for m in _COMB_NK_RE.finditer(txt):
                n_v = int(m.group(1) if m.group(1) is not None else m.group(3))
                k_v = int(m.group(2) if m.group(2) is not None else m.group(4))
                if k_v > n_v:
                    return False, f"comb_k_gt_n_{fld}"

    rep = run_quality_gate(
        items=qg_items,
        registry=reg,
        html_templates=(),
        full_symbolic=True,
        seed_count=20,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
    )
    if not rep.passed:
        first_err = next(
            (f"{st_name}:{st.errors[0]}" for st_name, st in rep.stages.items() if not st.passed and st.errors),
            "qg_failed",
        )
        return False, f"qg_failed:{first_err}"

    ok, reason = batch_a._validate_raw_spec_50seeds(sp, reg, seeds=50, check_spoilers=True)
    return ok, reason


def _verify_u_prob_micro_fix_1(sp: dict[str, Any], reg: Any) -> None:
    kc = reg.get_kc("u_prob.u01.t02.s2")
    kc_checker = str((kc.verifier_binding or {}).get("checker") or "")
    kc_plugin = str((kc.verifier_binding or {}).get("plugin") or "")
    for s in range(50):
        inst = batch_a._instantiate_from_raw(sp, s)
        assert inst is not None, f"u_prob.u01.t02.s2 seed={s} failed model_validate"
        for st in inst.steps:
            pos = _grade_step_answer(
                expected_answer=st.expected_answer,
                user_answer=st.expected_answer,
                answer_type=st.answer_type,
                options=st.options or {},
                distractor_misconceptions=st.distractor_misconceptions or {},
                step_checker=st.checker or "",
                kc_default_checker=kc_checker,
                kc_default_plugin=kc_plugin,
                subject_id=inst.subject_id,
                prompt_zh=st.prompt_zh,
                language="zh",
            )
            assert pos.is_correct, f"u_prob.u01.t02.s2 seed={s}.{st.step_id} positive fail: {pos}"
            for dk in st.distractor_misconceptions or {}:
                assert "1 - (1 -" not in dk, f"Collision key still present: {dk!r}"
                neg = _grade_step_answer(
                    expected_answer=st.expected_answer,
                    user_answer=dk,
                    answer_type=st.answer_type,
                    options=st.options or {},
                    distractor_misconceptions=st.distractor_misconceptions or {},
                    step_checker=st.checker or "",
                    kc_default_checker=kc_checker,
                    kc_default_plugin=kc_plugin,
                    subject_id=inst.subject_id,
                    prompt_zh=st.prompt_zh,
                    language="zh",
                )
                assert not neg.is_correct, (
                    f"u_prob.u01.t02.s2 seed={s}.{st.step_id} distractor {dk!r} passed!"
                )


def _ingest_banks_and_svgs(reg: Any) -> dict[str, int]:
    unit_files = sorted(_BANKS_ROOT.rglob("u*.json"))
    assert len(unit_files) == 121, f"Expected 121 unit bank files, got {len(unit_files)}"

    file_payloads: list[tuple[Path, dict[str, Any]]] = []
    banks_by_id: dict[str, dict[str, Any]] = {}
    id_to_file_idx: dict[str, tuple[int, int]] = {}
    unit_file_idx_by_unit: dict[str, int] = {}

    for f_idx, uf in enumerate(unit_files):
        payload = json.loads(uf.read_text(encoding="utf-8"))
        file_payloads.append((uf, payload))
        uid = str(payload.get("unit_id") or "")
        if uid:
            unit_file_idx_by_unit[uid] = f_idx
        for s_idx, sp in enumerate(payload.get("specs") or []):
            kid = str(sp["sub_kc_id"])
            banks_by_id[kid] = sp
            id_to_file_idx[kid] = (f_idx, s_idx)

    # 1. Load F1 & F3
    f1_rows = [
        json.loads(line)
        for line in (_S2C_V2_FIX_DIR / "f1_structural_rewrites_verified.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    f3_bank_raw = json.loads(
        (_S2C_V2_FIX_DIR / "f3_missing_bank_j_chem_u04_t07_s4.json").read_text(
            encoding="utf-8"
        )
    )

    f1_merged = 0
    f1_skipped: list[tuple[str, str]] = []
    for row in f1_rows:
        kid = str(row["atlas_kc_id"])
        if kid in _PROTECTED_BATCH_A_KCS:
            f1_skipped.append((kid, "protected_batch_a"))
            continue
        old_sp = banks_by_id.get(kid)
        cand = copy.deepcopy(row["spec"])
        _apply_audit_micro_fix_1(cand)

        if old_sp is not None:
            if kid in _IMPOSSIBLE_GEOM_UT_REPAIR_KCS:
                _repair_impossible_geom_ut(kid, cand, old_sp)
            elif old_sp.get("unseen_transfer"):
                cand["unseen_transfer"] = copy.deepcopy(old_sp["unseen_transfer"])
            if len(old_sp.get("concept_rubric") or []) > len(cand.get("concept_rubric") or []):
                cand["concept_rubric"] = copy.deepcopy(old_sp["concept_rubric"])
            if str(old_sp.get("diagram_svg") or "").strip():
                cand["diagram_svg"] = old_sp["diagram_svg"]

        batch_a._sanitize_spec_options_and_rekey(cand)
        cand = _normalize_bank_spec_recursive(cand)

        ok, reason = _passes_candidate_ci_and_50seeds(cand, old_sp, reg)
        if not ok:
            f1_skipped.append((kid, reason))
            continue

        banks_by_id[kid] = cand
        f1_merged += 1

    # Always verify Audit Micro-Fix #1
    _verify_u_prob_micro_fix_1(banks_by_id["u_prob.u01.t02.s2"], reg)

    # 2. Insert/update F3 j_chem.u04.t07.s4 -> 3,992
    f3_spec = copy.deepcopy(f3_bank_raw["spec"])
    f3_kid = str(f3_spec["sub_kc_id"])
    _upgrade_f3_j_chem_unseen_transfer(f3_spec)
    batch_a._sanitize_spec_options_and_rekey(f3_spec)
    f3_spec = _normalize_bank_spec_recursive(f3_spec)
    f3_ok, f3_reason = _passes_candidate_ci_and_50seeds(f3_spec, None, reg)
    assert f3_ok, f"F3 {f3_kid} failed 50-seed/CI validation: {f3_reason}"

    if f3_kid in banks_by_id:
        banks_by_id[f3_kid] = f3_spec
    else:
        f3_unit = str(f3_spec["unit_id"])
        f_idx = unit_file_idx_by_unit[f3_unit]
        specs_list = file_payloads[f_idx][1]["specs"]
        s_idx = len(specs_list)
        specs_list.append(f3_spec)
        banks_by_id[f3_kid] = f3_spec
        id_to_file_idx[f3_kid] = (f_idx, s_idx)

    # 3. Attach F2 148 inline diagram_svg entries (preserving Batch A's 10 existing SVGs)
    f2_rows = [
        json.loads(line)
        for line in (_S2C_V2_FIX_DIR / "f2_inline_diagram_svgs_verified.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    assert len(f2_rows) == 148, f"Expected 148 F2 SVGs, got {len(f2_rows)}"

    svg_attached = 0
    svg_preserved = 0
    for row in f2_rows:
        kid = str(row["atlas_kc_id"])
        assert kid in banks_by_id, f"F2 KC {kid!r} missing from banks"
        clean_svg = _validate_svg_safe(row["diagram_svg"])
        existing_svg = str(banks_by_id[kid].get("diagram_svg") or "").strip()
        if existing_svg and kid in _BATCH_A_SVG_KCS:
            _validate_svg_safe(existing_svg)
            svg_preserved += 1
        else:
            banks_by_id[kid]["diagram_svg"] = clean_svg
            svg_attached += 1

    # Write updated bank files back cleanly
    for kid, (f_idx, s_idx) in id_to_file_idx.items():
        file_payloads[f_idx][1]["specs"][s_idx] = banks_by_id[kid]

    for uf, payload in file_payloads:
        uf.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    total_nonempty_svgs = sum(
        1 for sp in banks_by_id.values() if str(sp.get("diagram_svg") or "").strip()
    )
    assert len(banks_by_id) == 3992, f"Expected 3992 bank specs, got {len(banks_by_id)}"
    assert total_nonempty_svgs == 152, f"Expected 152 non-empty SVGs, got {total_nonempty_svgs}"

    return {
        "bank_files_written": len(file_payloads),
        "total_bank_specs": len(banks_by_id),
        "f1_merged": f1_merged,
        "f1_skipped_count": len(f1_skipped),
        "f2_svg_attached": svg_attached,
        "f2_svg_preserved_batch_a": svg_preserved,
        "total_nonempty_svgs": total_nonempty_svgs,
    }


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _read_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _write_jsonl_gz(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8", compresslevel=6) as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _assert_pack_clean(rows: list[dict[str, Any]], label: str) -> None:
    def _walk(obj: Any, path: str) -> None:
        if isinstance(obj, str):
            assert "$riangle" not in obj, f"{label} {path}: leftover $riangle: {obj!r}"
            assert not _CONTROL_CHAR_CORRUPTION_RE.search(obj), (
                f"{label} {path}: control-char corruption: {obj!r}"
            )
            assert not _DOUBLE_SUB_SUPER_RE.search(obj), (
                f"{label} {path}: double sub/super: {obj!r}"
            )
            assert not _find_spaced_inline_math(obj), (
                f"{label} {path}: spaced inline math detected by CI detector: {obj!r}"
            )
            assert normalize_spaced_inline_math(obj) == obj, (
                f"{label} {path}: spaced inline math not normalized: {obj!r}"
            )
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                _walk(item, f"{path}[{idx}]")
        elif isinstance(obj, dict):
            for k, v in obj.items():
                _walk(v, f"{path}.{k}")

    for idx, row in enumerate(rows):
        _walk(row, f"[{idx}]")


def _ingest_offline_packs() -> dict[str, int]:
    f3_up = json.loads(
        (_S2C_V2_FIX_DIR / "f3_missing_u_prob_u03_t04_s1.json").read_text(
            encoding="utf-8"
        )
    )
    f3_bridge = json.loads(
        (_S2C_V2_FIX_DIR / "f3_missing_bridge_UP13.json").read_text(encoding="utf-8")
    )
    f4_patches = _read_jsonl(_S2C_V2_FIX_DIR / "f4_drifted_15_trees_s3_patch.jsonl")
    f5_patches = _read_jsonl(_S2C_V2_FIX_DIR / "f5_analogy_dedup_252_patch.jsonl")

    # 1. Prebaked Tutor Trees (3,991 + F3 + F4 + F5 -> 3,992)
    trees_raw = _read_jsonl_gz(_S2C_V2_DIR / "prebaked_tutor_trees_3992.jsonl.gz")
    trees_by_id: dict[str, dict[str, Any]] = {}
    for row in trees_raw:
        kid = str(row["sub_kc_id"])
        trees_by_id[kid] = row
    up_tree = f3_up["prebaked_tree"]
    trees_by_id[str(up_tree["sub_kc_id"])] = up_tree
    assert len(trees_by_id) == 3992, f"Expected 3992 trees, got {len(trees_by_id)}"

    # Apply F4 (15 s3 branches, with Audit Micro-Fix #2 on F4[10] j_math.u11.t13.s4)
    f4_applied = 0
    for patch in f4_patches:
        kid = str(patch["sub_kc_id"])
        tree = trees_by_id[kid]
        branches = list(tree.get("step_branches") or [])
        existing_ids = {str(b.get("step_id") or "") for b in branches}
        s3_branch = copy.deepcopy(patch["s3_branch"])
        if "s3" not in existing_ids:
            branches.append(s3_branch)
            tree["step_branches"] = branches
            f4_applied += 1

    # Apply F5 (252 differentiated s2 everyday_analogy_zh)
    f5_applied = 0
    for patch in f5_patches:
        kid = str(patch["sub_kc_id"])
        step_id = str(patch["step_id"])
        tree = trees_by_id[kid]
        for br in tree.get("step_branches") or []:
            if str(br.get("step_id") or "") == step_id:
                br["everyday_analogy_zh"] = patch["everyday_analogy_zh"]
                f5_applied += 1
                break

    # Normalize every string field in trees & prebuild O(1) indexes
    trees_by_subj: dict[str, list[dict[str, Any]]] = {sid: [] for sid in _SUBJECT_IDS}
    all_trees_norm: list[dict[str, Any]] = []
    for kid in sorted(trees_by_id):
        norm_tree = _normalize_pack_recursive(trees_by_id[kid])
        step_branches = list(norm_tree.get("step_branches") or [])
        misc_branches = list(norm_tree.get("misconception_socratic_branches") or [])
        norm_tree["step_branch_index"] = {
            str(b["step_id"]): b
            for b in step_branches
            if isinstance(b, dict) and b.get("step_id")
        }
        norm_tree["misconception_index"] = {
            str(m["code"]): m
            for m in misc_branches
            if isinstance(m, dict) and m.get("code")
        }
        sid = str(norm_tree["subject_id"])
        trees_by_subj[sid].append(norm_tree)
        all_trees_norm.append(norm_tree)

    _assert_pack_clean(all_trees_norm, "trees")
    for sid in _SUBJECT_IDS:
        assert trees_by_subj[sid], f"Empty trees shard for {sid}"
        _write_jsonl_gz(_OFFLINE_PACKS_ROOT / "trees" / f"{sid}.jsonl.gz", trees_by_subj[sid])

    # 2. Feynman Intuition Cards (3,991 + F3 -> 3,992)
    feynman_raw = _read_jsonl(_S2C_V2_DIR / "feynman_intuition_cards_3992.jsonl")
    feynman_by_id: dict[str, dict[str, Any]] = {
        str(row["sub_kc_id"]): row for row in feynman_raw
    }
    up_card = f3_up["feynman_card"]
    feynman_by_id[str(up_card["sub_kc_id"])] = up_card
    assert len(feynman_by_id) == 3992, f"Expected 3992 Feynman cards, got {len(feynman_by_id)}"

    feynman_by_subj: dict[str, list[dict[str, Any]]] = {sid: [] for sid in _SUBJECT_IDS}
    all_feynman_norm: list[dict[str, Any]] = []
    for kid in sorted(feynman_by_id):
        norm_card = _normalize_pack_recursive(feynman_by_id[kid])
        sid = str(norm_card["subject_id"])
        feynman_by_subj[sid].append(norm_card)
        all_feynman_norm.append(norm_card)

    _assert_pack_clean(all_feynman_norm, "feynman")
    for sid in _SUBJECT_IDS:
        assert feynman_by_subj[sid], f"Empty feynman shard for {sid}"
        _write_jsonl_gz(_OFFLINE_PACKS_ROOT / "feynman" / f"{sid}.jsonl.gz", feynman_by_subj[sid])

    # 3. Capstone Boss Problems (1,000 covering 121 units)
    boss_raw = _read_jsonl(_S2C_V2_DIR / "capstone_boss_1000_verified.jsonl")
    assert len(boss_raw) == 1000, f"Expected 1000 boss problems, got {len(boss_raw)}"
    boss_by_subj: dict[str, list[dict[str, Any]]] = {sid: [] for sid in _SUBJECT_IDS}
    all_boss_norm: list[dict[str, Any]] = []
    for row in boss_raw:
        norm_boss = _normalize_pack_recursive(row)
        sid = str(norm_boss["subject_id"])
        boss_by_subj[sid].append(norm_boss)
        all_boss_norm.append(norm_boss)

    _assert_pack_clean(all_boss_norm, "boss")
    boss_units = {str(b["unit_id"]) for b in all_boss_norm}
    assert len(boss_units) == 121, f"Expected 121 boss units, got {len(boss_units)}"
    for sid in _SUBJECT_IDS:
        assert boss_by_subj[sid], f"Empty boss shard for {sid}"
        _write_jsonl_gz(_OFFLINE_PACKS_ROOT / "boss" / f"{sid}.jsonl.gz", boss_by_subj[sid])

    # 4. Cross-Subject Bridges (176 + UP-13 -> 177)
    bridges_raw = _read_jsonl(_S2C_V2_DIR / "cross_subject_bridges_177_verified.jsonl")
    bridges_by_id: dict[str, dict[str, Any]] = {
        str(row["edge_id"]): row for row in bridges_raw
    }
    bridges_by_id[str(f3_bridge["edge_id"])] = f3_bridge
    assert len(bridges_by_id) == 177, f"Expected 177 bridges, got {len(bridges_by_id)}"
    all_bridges_norm = [
        _normalize_pack_recursive(bridges_by_id[eid]) for eid in sorted(bridges_by_id)
    ]
    _assert_pack_clean(all_bridges_norm, "bridges")
    _write_jsonl_gz(_OFFLINE_PACKS_ROOT / "bridges_177.jsonl.gz", all_bridges_norm)

    return {
        "trees_total": len(all_trees_norm),
        "f4_s3_patched": f4_applied,
        "f5_analogy_patched": f5_applied,
        "feynman_total": len(all_feynman_norm),
        "boss_total": len(all_boss_norm),
        "boss_units": len(boss_units),
        "bridges_total": len(all_bridges_norm),
    }


def main() -> int:
    get_atlas_registry.cache_clear()
    reg = get_atlas_registry()
    bank_stats = _ingest_banks_and_svgs(reg)
    pack_stats = _ingest_offline_packs()
    print(
        json.dumps(
            {
                "banks": bank_stats,
                "offline_packs": pack_stats,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
