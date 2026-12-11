#!/usr/bin/env python3
"""Ingest, sanitize, repair, prune, and QG-verify the University S2B bank (u_calc, u_linalg, u_prob).

Reads upstream verified specs from ``s2b_all_10subj_verified.jsonl``, normalizes
proof modes, CSS/MathJax leaks, triple-brace exponents, ``{{...}}`` inside scenarios
and derived templates, ``{p[idx]}`` vector params, Python ``**`` powers, mismatched
``answer_type="numeric"`` steps, ``digit-param``/``adjacent-param`` concatenations,
double-minus ``--k`` signs, unbraced declared params, cartesian pools with colliding
distractors or complex roots, ensures union misconceptions (``>= 3``) and multi-step
``unseen_transfer`` specs, runs ``QG-1..6`` across configurable seed counts (25 under
``--full-symbolic``), atomically writes sharded
``dt-src/deeptutor/learning/atlas/banks/{u_calc,u_linalg,u_prob}/u{NN}.json``, and
keeps ``subjects/{u_calc,u_linalg,u_prob}/`` untouched unless ``--sync-atlas-metadata``
is passed.
"""

from __future__ import annotations

import argparse
import ast
from collections import defaultdict
from copy import deepcopy
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DT_SRC = _REPO_ROOT / "dt-src"
_CONTENT_FACTORY_DIR = Path(__file__).resolve().parent
for _p in (str(_DT_SRC), str(_CONTENT_FACTORY_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ingest_hs_chem_bio_s2b_bank as cb  # noqa: E402
import ingest_hs_math_phys_s2b_bank as mp  # noqa: E402

from deeptutor.learning.atlas.html_templates import KIT_V2_TEMPLATE_IDS  # noqa: E402
from deeptutor.learning.atlas.loader import (  # noqa: E402
    AtlasRegistry,
    _find_matching_brace,
    _safe_ast_eval_expr,
    get_atlas_registry,
)
from deeptutor.learning.atlas.quality_gate import run_quality_gate  # noqa: E402
from deeptutor.learning.models import StepScaffoldProblemSpec  # noqa: E402
from deeptutor.services.practice.card_quality import has_unbalanced_math_or_markdown  # noqa: E402
from deeptutor.services.practice.step_scaffold_runtime import (  # noqa: E402
    StepScaffoldRuntime,
    _grade_step_answer,
    _normalize_raw_transfer_entry,
)

UNIV_SUBJECTS: tuple[str, ...] = ("u_calc", "u_linalg", "u_prob")
DEFAULT_INPUT_DIR = Path(r"D:\Lucern-Dev-Forge\gpu_runs\s2b_content_factory")
DEFAULT_OUTPUT_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas" / "banks"
_SUBJECTS_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas" / "subjects"

# 48 University Flagship exemplars (16 u_calc.u01 + 16 u_linalg.u07 + 16 u_prob.u08-u10)
FLAGSHIP_48_UNIV_IDS: tuple[str, ...] = (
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
    # u_prob.u08..u10 (16)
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

_PROOF_MODE_MAP: dict[str, str] = dict(cb._PROOF_MODE_MAP)
# In university math, \mathbf{0} (zero vector) and \mathbf{1} (indicator function) are standard LaTeX.
_UNIV_CORRUPT_TEXT_UNIT_RE = re.compile(
    r"\\(?:text|mathrm|mathit|operatorname)\{\s*-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\s*\}"
    r"|\\mathbf\{\s*(?:-[1-9]\d*|(?![01]\s*\})\d+(?:\.\d+)?)\s*\}"
    r"|\\text\{normal_force\}"
)
_P_INDEX_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\[(\d+)\]\}")
_P_INDEX_DOUBLE_RE = re.compile(r"\{\{([A-Za-z_][A-Za-z0-9_]*)\[(\d+)\]\}\}")
_BRACED_EXPR_RE = re.compile(r"\{[^{}]+\}")


def load_univ_atlas_meta() -> dict[str, dict[str, Any]]:
    """Load Sub-KC metadata directly from ``subjects/{u_calc,u_linalg,u_prob}/units/*.json``."""
    meta: dict[str, dict[str, Any]] = {}
    for sid in UNIV_SUBJECTS:
        unit_files = sorted((_SUBJECTS_DIR / sid / "units").glob("u*.json"))
        for uf in unit_files:
            payload = json.loads(uf.read_text(encoding="utf-8"))
            for sk in payload.get("sub_kcs", []):
                meta[sk["sub_kc_id"]] = sk
    return meta


def load_univ_upstream_seed_specs(input_dir: Path) -> list[dict[str, Any]]:
    """Read canonical ``s2b_all_10subj_verified.jsonl`` for ``u_calc``, ``u_linalg``, and ``u_prob``."""
    specs_by_id: dict[str, dict[str, Any]] = {}
    jsonl_path = input_dir / "s2b_all_10subj_verified.jsonl"
    if not jsonl_path.is_file():
        raise FileNotFoundError(f"Required S2B dataset not found: {jsonl_path}")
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
            if kid.startswith(("u_calc.", "u_linalg.", "u_prob.")):
                specs_by_id[kid] = entry
    return list(specs_by_id.values())


# ---------------------------------------------------------------------------
# University Pre-QG Normalization & Quirk Repairs
# ---------------------------------------------------------------------------


def _extract_vp_keys(spec: dict[str, Any]) -> set[str]:
    vp = spec.get("variant_pool")
    keys: set[str] = set()
    if isinstance(vp, dict):
        for sec in ("params", "derived"):
            if isinstance(vp.get(sec), dict):
                keys.update(str(k) for k in vp[sec].keys())
        if isinstance(vp.get("scenarios"), list):
            for sc in vp["scenarios"]:
                if isinstance(sc, dict):
                    keys.update(str(k) for k in sc.keys())
    elif isinstance(vp, list):
        for row in vp:
            if isinstance(row, dict):
                keys.update(str(k) for k in row.keys())
                if isinstance(row.get("derived"), dict):
                    keys.update(str(k) for k in row["derived"].keys())
    return keys


def _is_vp_placeholder(inner: str, vp_keys: set[str]) -> bool:
    s = inner.strip()
    if not s:
        return False
    if s in vp_keys or s.replace("__", "_") in vp_keys:
        return True
    if "\\" in s or any(ch in s for ch in ("$", "\n", "{", "}", "^")):
        return False
    try:
        tree = ast.parse(s, mode="eval")
        names = [node.id for node in ast.walk(tree) if isinstance(node, ast.Name)]
        safe_funcs = {"Fraction", "abs", "ceil", "float", "floor", "gcd", "int", "lcm", "len", "max", "min", "round", "sqrt", "str", "sum"}
        return bool(names) and any(n in vp_keys for n in names) and all(n in vp_keys or n in safe_funcs for n in names)
    except Exception:
        return False


def _unescape_double_braces_in_str(text: str, vp_keys: set[str]) -> str:
    """Convert non-placeholder ``{{...}}`` LaTeX braces inside strings into single ``{...}``."""
    if not isinstance(text, str) or "{{" not in text:
        return text
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i : i + 2] == "{{":
            end_inner = _find_matching_brace(text, i + 1)
            if end_inner != -1 and end_inner + 1 < n and text[end_inner + 1] == "}":
                inner = text[i + 2 : end_inner]
                if not _is_vp_placeholder(inner, vp_keys):
                    cleaned_inner = _unescape_double_braces_in_str(inner, vp_keys)
                    out.append("{" + cleaned_inner + "}")
                    i = end_inner + 2
                    continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _unescape_double_braces_nested(obj: Any, vp_keys: set[str]) -> Any:
    if isinstance(obj, str):
        return _unescape_double_braces_in_str(obj, vp_keys)
    if isinstance(obj, list):
        return [_unescape_double_braces_nested(x, vp_keys) for x in obj]
    if isinstance(obj, tuple):
        return tuple(_unescape_double_braces_nested(x, vp_keys) for x in obj)
    if isinstance(obj, dict):
        return {
            (_unescape_double_braces_in_str(k, vp_keys) if isinstance(k, str) else k): _unescape_double_braces_nested(v, vp_keys)
            for k, v in obj.items()
        }
    return obj


def _fix_raw_univ_seed_glitches(spec: dict[str, Any]) -> None:
    """Repair verified raw S2B LLM debris, broken \\frac, and static stems before generic passes."""
    kid = str(spec.get("sub_kc_id") or "")

    # 1. Strip stray LLM prompt-leak fragments & broken \frac in known raw entries
    if kid == "u_calc.u03.t05.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
            for sc in vp["scenarios"]:
                if isinstance(sc, dict):
                    for k, v in list(sc.items()):
                        if isinstance(v, str) and "本题极限已给出" in v:
                            sc[k] = v.replace("本题极限已给出，故不需继续拆分或求导。", "")

    if kid == "u_prob.u08.t09.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
            for sc in vp["scenarios"]:
                if isinstance(sc, dict):
                    for k, v in list(sc.items()):
                        if isinstance(v, str) and "用同样的方式写完剩余的选项" in v:
                            sc[k] = re.sub(
                                r"\\frac\{n\+用同样的方式写完剩余的选项[^}]*\}",
                                r"\\frac{n+1}{n}X_{(n)}",
                                v,
                            )

    if kid == "u_calc.u03.t10.s1":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
            w3 = vp["derived"].get("w3")
            if isinstance(w3, str) and w3.strip() == r"\frac{c}{a":
                vp["derived"]["w3"] = r"\frac{c}{a}"

    if kid == "u_prob.u05.t05.s2":
        # Static stem \frac{a}{n} missing braces on declared params a, n
        stem = str(spec.get("stem_zh_template") or "")
        if r"\frac{a}{n}" in stem:
            spec["stem_zh_template"] = stem.replace(r"\frac{a}{n}", r"\frac{{a}}{{n}}")
        for st in spec.get("steps") or []:
            for fld in ("action_zh", "why_zh", "prompt_zh"):
                if isinstance(st.get(fld), str) and r"\frac{a}{n}" in st[fld]:
                    st[fld] = st[fld].replace(r"\frac{a}{n}", r"\frac{{a}}{{n}}")

    if kid == "u_calc.u04.t09.s2":
        # Raw derived has broken '{{x+}}' leftover -> clean into '{x + 1}'
        def _clean_broken_x_plus(obj: Any) -> Any:
            if isinstance(obj, str):
                return obj.replace("{{x+}}", "{x+1}").replace("{x+}", "{x+1}")
            if isinstance(obj, list):
                return [_clean_broken_x_plus(x) for x in obj]
            if isinstance(obj, dict):
                return {k: _clean_broken_x_plus(v) for k, v in obj.items()}
            return obj

        for fld in ("stem_zh_template", "final_answer_template", "steps", "variant_pool"):
            if fld in spec and spec[fld] is not None:
                spec[fld] = _clean_broken_x_plus(spec[fld])

    if kid == "u_prob.u09.t03.s4":
        for st in spec.get("steps") or []:
            for fld in ("action_zh", "why_zh"):
                txt = st.get(fld)
                if isinstance(txt, str):
                    st[fld] = txt.replace(
                        r"\frac{\sum x_i^2 - \frac{(\sum x_i)^2}{n}}{n-1}",
                        r"\frac{\sum x_i^2 - \frac{(\sum x_i)^2}{n}}{n-1\,}",
                    )

    if kid == "u_prob.u07.t09.s2":
        def _fix_one_over_dy(obj: Any) -> Any:
            if isinstance(obj, str):
                return obj.replace("{1/dy}", "{ey}")
            if isinstance(obj, list):
                return [_fix_one_over_dy(x) for x in obj]
            if isinstance(obj, dict):
                return {(_fix_one_over_dy(k) if isinstance(k, str) else k): _fix_one_over_dy(v) for k, v in obj.items()}
            return obj

        for fld in ("stem_zh_template", "final_answer_template", "steps", "unseen_transfer"):
            if fld in spec and spec[fld] is not None:
                spec[fld] = _fix_one_over_dy(spec[fld])

    if kid == "u_prob.u03.t01.s2":
        ut = spec.get("unseen_transfer")
        if isinstance(ut, dict):
            def _fix_ut_kn(obj: Any) -> Any:
                if isinstance(obj, str) and r"\frac{k}{n}" in obj:
                    return obj.replace(r"\frac{k}{n}", r"\frac{4}{50}")
                if isinstance(obj, list):
                    return [_fix_ut_kn(x) for x in obj]
                if isinstance(obj, dict):
                    return {k: _fix_ut_kn(v) for k, v in obj.items()}
                return obj
            spec["unseen_transfer"] = _fix_ut_kn(ut)

    if kid == "u_prob.u11.t07.s4":
        def _fix_sse_denom(obj: Any) -> Any:
            if isinstance(obj, str):
                return obj.replace(r"\frac{\mathrm{SSE}}{n-2}", r"\frac{\mathrm{SSE}}{n-2\,}")
            if isinstance(obj, list):
                return [_fix_sse_denom(x) for x in obj]
            if isinstance(obj, dict):
                return {k: _fix_sse_denom(v) for k, v in obj.items()}
            return obj

        for fld in ("stem_zh_template", "final_answer_template", "steps", "unseen_transfer"):
            if fld in spec and spec[fld] is not None:
                spec[fld] = _fix_sse_denom(spec[fld])

    if kid == "u_prob.u03.t07.s3":
        for st in spec.get("steps") or []:
            act = st.get("action_zh")
            if isinstance(act, str):
                st["action_zh"] = act.replace(r"}{b-a}", r"}{b-a\,}").replace(r"}{b - a}", r"}{b - a\,}")

    if kid == "u_prob.u08.t01.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            c_str = str(vp.get("constraint") or "").strip()
            vp["constraint"] = f"({c_str}) and (n != k + 1)" if c_str else "n != k + 1"
        def _fix_u08_fracs(obj: Any) -> Any:
            if isinstance(obj, str):
                s = obj.replace(r"\frac{{n}^{k+1}}{k+1}", r"\frac{{n}^{{k+1}}}{{k+1}}")
                s = s.replace(r"\frac{n^{k+1}}{k+1}", r"\frac{n^{k+1\,}}{k+1\,}")
                s = s.replace(r"\frac{n^{k}}{k+1}", r"\frac{n^{k\,}}{k+1\,}")
                return s
            if isinstance(obj, list):
                return [_fix_u08_fracs(x) for x in obj]
            if isinstance(obj, dict):
                return {k: _fix_u08_fracs(v) for k, v in obj.items()}
            return obj

        for fld in ("steps", "stem_zh_template", "final_answer_template"):
            if fld in spec and spec[fld] is not None:
                spec[fld] = _fix_u08_fracs(spec[fld])

    if kid == "u_calc.u03.t07.s2":
        def _fix_taylor_fracs(obj: Any) -> Any:
            if isinstance(obj, str):
                s = obj.replace(r"\frac{f^{(n+1)}(\xi)}{(n)}", r"\frac{f^{{n+1}}(\xi)}{{n}}")
                s = s.replace(r"\frac{f^{(n+1)}(\xi)}{(n+1)}", r"\frac{f^{{n+1}}(\xi)}{{n+1}}")
                return s
            if isinstance(obj, list):
                return [_fix_taylor_fracs(x) for x in obj]
            if isinstance(obj, dict):
                return {(_fix_taylor_fracs(k) if isinstance(k, str) else k): _fix_taylor_fracs(v) for k, v in obj.items()}
            return obj

        for fld in ("steps", "variant_pool", "stem_zh_template", "final_answer_template"):
            if fld in spec and spec[fld] is not None:
                spec[fld] = _fix_taylor_fracs(spec[fld])

    if kid == "u_calc.u04.t09.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
            vp["derived"] = {
                "k": "round((4*q - p**2)**(-0.5), 4)",
                "ak": "round(a * (4*q - p**2)**(-0.5), 4)",
                "d_half": "round((4*q - p**2)**0.5 / 2, 4)",
                "val": r"{ak} \arctan\left(\frac{x+({p})/2}{{d_half}}\right) + C",
                "w1": r"{ak} \arctan\left(\frac{x+({p})/2}{{d_half}}\right)",
                "w2": r"{ak} \cdot \frac{1}{2}\ln\left|\frac{x+({p})/2-{d_half}}{x+({p})/2+{d_half}}\right| + C",
                "w3": r"{ak} \arctan\left(\frac{x+({p})/2}{{d_half}}\right) + 1",
            }
        for st in spec.get("steps") or []:
            act = st.get("action_zh")
            if isinstance(act, str) and "({p}^2-4{q})^{0.5}" in act:
                st["action_zh"] = act.replace("({p}^2-4{q})^{0.5}", "(4{q}-{p}^2)^{0.5}").replace(r"\frac{x+{p}/2}", r"\frac{x+({p})/2}")
            why = st.get("why_zh")
            if isinstance(why, str) and "p^2-4q" in why:
                st["why_zh"] = why.replace("p^2-4q", "4q-p^2")

    if kid == "u_calc.u03.t04.s2":
        # Rename coeff params a,b,c -> p_a,p_b,p_c so [a,b] & f(b)-f(a) do not collide with declared params
        vp = spec.get("variant_pool")
        cmap = {"a": "p_a", "b": "p_b", "c": "p_c"}
        if isinstance(vp, dict):
            if isinstance(vp.get("params"), dict):
                vp["params"] = {cmap.get(k, k): v for k, v in vp["params"].items()}
            c_str = mp._rename_expr_tokens(str(vp.get("constraint") or ""), cmap)
            vp["constraint"] = f"({c_str}) and (p_a != p_b)" if c_str else "p_a != p_b"
            if isinstance(vp.get("derived"), dict):
                vp["derived"] = {
                    k: (mp._rename_expr_tokens(v, cmap) if isinstance(v, str) and "\\" not in v else v)
                    for k, v in vp["derived"].items()
                }
        def _rename_cauchy_ph(obj: Any) -> Any:
            if isinstance(obj, str):
                return re.sub(r"\{([abc])\}", lambda m: "{" + cmap[m.group(1)] + "}", obj)
            if isinstance(obj, list):
                return [_rename_cauchy_ph(x) for x in obj]
            if isinstance(obj, dict):
                return {(_rename_cauchy_ph(k) if isinstance(k, str) else k): _rename_cauchy_ph(v) for k, v in obj.items()}
            return obj

        for fld in ("stem_zh_template", "final_answer_template", "steps", "unseen_transfer"):
            if fld in spec and spec[fld] is not None:
                spec[fld] = _rename_cauchy_ph(spec[fld])

    if kid == "u_calc.u04.t10.s2":
        # Rename param 'c' -> 'c_coef' and brace {a},{b},{c_coef},{d},{n} cleanly so speed-of-light 'c' heuristic skips it
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            if isinstance(vp.get("params"), dict) and "c" in vp["params"]:
                vp["params"] = {("c_coef" if k == "c" else k): v for k, v in vp["params"].items()}
            if isinstance(vp.get("constraint"), str):
                vp["constraint"] = mp._rename_expr_tokens(vp["constraint"], {"c": "c_coef"})
            if isinstance(vp.get("derived"), dict):
                vp["derived"] = {
                    dk: (
                        dv.replace("cx", "{c_coef}x")
                        .replace("ax", "{a}x")
                        .replace("+{b}", "+{b}")
                        .replace("+b", "+{b}")
                        .replace("+d", "+{d}")
                        .replace("{n}", "{n}")
                        .replace(r"\frac{1}{n}", r"\frac{1}{{n}}")
                        if isinstance(dv, str)
                        else dv
                    )
                    for dk, dv in vp["derived"].items()
                }
        def _fix_t10_c(obj: Any) -> Any:
            if isinstance(obj, str):
                s = obj.replace(r"\frac{a}{c}", r"\frac{{a}}{{c_coef}}")
                s = re.sub(r"\}\{c\}", r"}{{c_coef}}", s)
                s = s.replace("{c}", "{c_coef}")
                s = s.replace("t{d}", r"t \cdot {d}")
                s = s.replace("cx+d", "{c_coef}x+{d}")
                return s
            if isinstance(obj, list):
                return [_fix_t10_c(x) for x in obj]
            if isinstance(obj, dict):
                return {(_fix_t10_c(k) if isinstance(k, str) else k): _fix_t10_c(v) for k, v in obj.items()}
            return obj

        for fld in ("stem_zh_template", "final_answer_template", "steps", "unseen_transfer"):
            if fld in spec and spec[fld] is not None:
                spec[fld] = _fix_t10_c(spec[fld])

    if kid == "u_calc.u08.t05.s3":
        vp = spec.get("variant_pool")
        if isinstance(vp, dict):
            c_str = str(vp.get("constraint") or "").strip()
            extra = "a != b and a != c and b != c"
            vp["constraint"] = f"({c_str}) and ({extra})" if c_str else extra
        steps = spec.get("steps") or []
        if steps and steps[0].get("step_id") == "s1" and steps[0].get("answer_type") == "symbolic":
            st0 = steps[0]
            exp_t = str(st0.get("expected_answer") or "").strip()
            dm0 = st0.get("distractor_misconceptions") or {}
            distr_t = next(iter(dm0.keys()), r"$ \vec{n}_1 = ({b}, {c}, {d}) $ 和 $ \vec{n}_2 = ({d}, {a}, {b}) $")
            distr_mc = next(iter(dm0.values()), "uc_plane_line_normal_dir")
            st0["answer_type"] = "choice"
            st0["checker"] = "choice.exact_with_misconception"
            st0["options"] = {
                "A": exp_t,
                "B": distr_t,
                "C": r"$ \vec{n}_1 = ({a}, {c}, {d}) $ 和 $ \vec{n}_2 = ({d}, {b}, {a}) $",
            }
            st0["expected_answer"] = "A"
            st0["distractor_misconceptions"] = {
                "B": distr_mc,
                "C": "uc_cross_prod_sign_err",
            }

    if kid == "u_prob.u02.t10.s1":
        # Pre-evaluate normcdf/normpdf derived expressions into concrete variant rows
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict) and isinstance(vp.get("derived"), dict):
            vp_params = vp["params"]
            derived = vp["derived"]
            list_keys = [k for k, v in vp_params.items() if isinstance(v, list) and v]
            import itertools
            rows: list[dict[str, Any]] = []
            def _normcdf(x: float) -> float:
                return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))
            def _normpdf(x: float) -> float:
                return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)
            for combo in itertools.product(*(vp_params[k] for k in list_keys)):
                env = dict(zip(list_keys, combo))
                if vp.get("constraint"):
                    try:
                        if not bool(_safe_ast_eval_expr(str(vp["constraint"]), env)):
                            continue
                    except Exception:
                        continue
                eval_ns = {**env, "normcdf": _normcdf, "normpdf": _normpdf}
                row = dict(env)
                for dk, dv in derived.items():
                    expr = re.sub(r"\{([^{}]+)\}", r"(\1)", str(dv))
                    val = eval(expr, {"__builtins__": {}}, eval_ns)  # noqa: S307
                    row[dk] = round(float(val), 6)
                rows.append(row)
            if rows:
                spec["variant_pool"] = mp._stride_cap(rows, 60)

    # 2. Strip accidental {var} braces inside pure Python arithmetic derived strings (e.g. '1/{a}', '1-(1-1/{n})**{m}')
    vp = spec.get("variant_pool")
    vp_keys = _extract_vp_keys(spec)
    if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
        for dk, dv in list(vp["derived"].items()):
            if isinstance(dv, str) and "\\" not in dv and "$" not in dv and "{" in dv:
                stripped = re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", r"\1", dv)
                if _is_vp_placeholder(stripped, vp_keys):
                    vp["derived"][dk] = stripped

    # 3. Repair shorthand \frac{num}d -> \frac{num}{d} and unescaped set braces {1, x, ...} / {0} inside math
    def _fix_frac_denom_and_sets(obj: Any) -> Any:
        if isinstance(obj, str):
            res = obj
            if "frac" in res:
                out_parts: list[str] = []
                i = 0
                n = len(res)
                while i < n:
                    m = re.match(r"\\(?:d|t)?frac\s*\{", res[i:])
                    if m:
                        b1_start = i + m.end() - 1
                        b1_end = _find_matching_brace(res, b1_start)
                        if b1_end != -1:
                            j = b1_end + 1
                            while j < n and res[j] == " ":
                                j += 1
                            if j < n and res[j] != "{":
                                # Single digit or single identifier token before space/$
                                m_tok = re.match(r"([0-9]+|[A-Za-z])(?![A-Za-z0-9_])", res[j:])
                                if m_tok:
                                    out_parts.append(res[i : b1_end + 1] + "{" + m_tok.group(1) + "}")
                                    i = j + m_tok.end()
                                    continue
                    out_parts.append(res[i])
                    i += 1
                res = "".join(out_parts)
            # Escape bare set literals like '{1, x, ..., x^n}' or '{0}' (both inside and outside math spans)
            if "{" in res:
                def _esc_sets_in_seg(seg: str) -> str:
                    out_seg = seg
                    for _ in range(2):
                        def _esc_set(m: re.Match[str]) -> str:
                            prefix_s = out_seg[: m.start()]
                            inner = m.group(1)
                            if prefix_s.endswith(("\\", "_", "^", "}")) or re.search(r"\\[A-Za-z]+\s*$", prefix_s):
                                return m.group(0)
                            if inner in vp_keys or _is_vp_placeholder(inner, vp_keys):
                                return m.group(0)
                            if any(ch in inner for ch in ('"', "'", ":")):
                                return m.group(0)
                            if "," in inner or inner.strip() == "0":
                                return r"\{" + inner + r"\}"
                            return m.group(0)
                        new_seg = re.sub(r"\{([^{}]+)\}", _esc_set, out_seg)
                        if new_seg == out_seg:
                            break
                        out_seg = new_seg
                    return out_seg
                if "$" in res:
                    parts = res.split("$")
                    for idx in range(len(parts)):
                        if "{" in parts[idx]:
                            parts[idx] = _esc_sets_in_seg(parts[idx])
                    res = "$".join(parts)
                else:
                    res = _esc_sets_in_seg(res)
            return res
        if isinstance(obj, list):
            return [_fix_frac_denom_and_sets(x) for x in obj]
        if isinstance(obj, dict):
            return {k: _fix_frac_denom_and_sets(v) for k, v in obj.items()}
        return obj

    for fld in ("stem_zh_template", "final_answer_template", "steps", "variant_pool", "unseen_transfer"):
        if fld in spec and spec[fld] is not None:
            spec[fld] = _fix_frac_denom_and_sets(spec[fld])


def _normalize_indexed_vector_params(spec: dict[str, Any]) -> None:
    """Flatten ``{p[0]}..{p[k]}`` scalar-list indexing into concrete ``p_0..p_k`` rotated variants."""
    blob = json.dumps(
        [
            spec.get("stem_zh_template") or "",
            spec.get("final_answer_template") or "",
            spec.get("steps") or [],
            (spec.get("variant_pool") or {}).get("scenarios") if isinstance(spec.get("variant_pool"), dict) else [],
            (spec.get("variant_pool") or {}).get("derived") if isinstance(spec.get("variant_pool"), dict) else {},
        ],
        ensure_ascii=False,
    )
    matches = _P_INDEX_DOUBLE_RE.findall(blob) + _P_INDEX_RE.findall(blob)
    if not matches:
        return
    vp = spec.get("variant_pool")
    if not isinstance(vp, dict) or not isinstance(vp.get("params"), dict):
        return
    vp_params = vp["params"]
    indexed_keys: dict[str, int] = {}
    for k, idx_s in matches:
        if k in vp_params and isinstance(vp_params[k], list) and vp_params[k]:
            indexed_keys[k] = max(indexed_keys.get(k, -1), int(idx_s))
    if not indexed_keys:
        return

    def _rewrite_idx(obj: Any) -> Any:
        if isinstance(obj, str):
            res = _P_INDEX_DOUBLE_RE.sub(
                lambda m: f"{{{{{m.group(1)}_{m.group(2)}}}}}" if m.group(1) in indexed_keys else m.group(0),
                obj,
            )
            res = _P_INDEX_RE.sub(
                lambda m: f"{{{m.group(1)}_{m.group(2)}}}" if m.group(1) in indexed_keys else m.group(0),
                res,
            )
            return res
        if isinstance(obj, list):
            return [_rewrite_idx(x) for x in obj]
        if isinstance(obj, tuple):
            return tuple(_rewrite_idx(x) for x in obj)
        if isinstance(obj, dict):
            return {(_rewrite_idx(k) if isinstance(k, str) else k): _rewrite_idx(v) for k, v in obj.items()}
        return obj

    for fld in ("stem_zh_template", "final_answer_template", "steps", "eedi_choices", "final_options", "concept_rubric", "unseen_transfer"):
        if fld in spec and spec[fld] is not None:
            spec[fld] = _rewrite_idx(spec[fld])
    if isinstance(vp.get("scenarios"), list):
        vp["scenarios"] = _rewrite_idx(vp["scenarios"])
    if isinstance(vp.get("derived"), dict):
        vp["derived"] = _rewrite_idx(vp["derived"])

    # If params only contains the indexed key(s) (or small list), build rotated concrete dicts
    # so {p_0}..{p_k} are distinct per variant instead of Cartesian self-identical copies.
    scenarios = vp.get("scenarios")
    derived = vp.get("derived")
    constraint = vp.get("constraint")
    other_keys = [k for k in vp_params if k not in indexed_keys]
    if not other_keys and len(indexed_keys) == 1:
        key, max_idx = next(iter(indexed_keys.items()))
        raw_vals = list(vp_params[key])
        # Strip outer $...$ if stem wraps {p[i]} inside math mode
        stem_blob = str(spec.get("stem_zh_template") or "")
        if f"{{{key}_0}}" in stem_blob and "$" in stem_blob:
            stripped_vals = [
                v.strip()[1:-1].strip() if isinstance(v, str) and v.strip().startswith("$") and v.strip().endswith("$") and v.count("$") == 2 else v
                for v in raw_vals
            ]
        else:
            stripped_vals = raw_vals
        n_vals = len(stripped_vals)
        rotated_envs: list[dict[str, Any]] = []
        for shift in range(n_vals):
            env: dict[str, Any] = {key: stripped_vals[shift]}
            for i in range(max_idx + 1):
                env[f"{key}_{i}"] = stripped_vals[(shift + i) % n_vals]
            rotated_envs.append(env)
        sc_list = [dict(s) for s in scenarios if isinstance(s, dict)] if isinstance(scenarios, list) and scenarios else [{}]
        expanded: list[dict[str, Any]] = []
        for sc in sc_list:
            for env in rotated_envs:
                formatted_sc = mp._format_bank_nested_safe(sc, env, env)
                merged = dict(env)
                if isinstance(formatted_sc, dict):
                    merged.update(formatted_sc)
                if isinstance(derived, dict) and derived:
                    merged["derived"] = deepcopy(derived)
                expanded.append(merged)
        spec["variant_pool"] = expanded
    else:
        for key, max_idx in indexed_keys.items():
            vals = list(vp_params[key])
            for i in range(max_idx + 1):
                vp_params[f"{key}_{i}"] = [vals[(j + i) % len(vals)] for j in range(len(vals))]
        if isinstance(constraint, str):
            vp["constraint"] = constraint


def _protect_scenario_and_derived_latex_collisions(spec: dict[str, Any]) -> None:
    """Rename vp keys colliding with LaTeX commands (e.g. ``\\vec{p}_1``) in scenarios or derived."""
    vp = spec.get("variant_pool")
    if not isinstance(vp, dict):
        return
    vp_keys = _extract_vp_keys(spec)
    if not vp_keys:
        return

    colliding: set[str] = set()

    def _scan(obj: Any) -> None:
        if isinstance(obj, str):
            for m in mp._COLLIDING_LATEX_ARG_RE.finditer(obj):
                inner = m.group(1).strip()
                if inner in vp_keys and inner.isidentifier():
                    colliding.add(inner)
            colliding.update(mp._find_frac_denom_collisions(obj, vp_keys))
        elif isinstance(obj, list):
            for x in obj:
                _scan(x)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                _scan(k)
                _scan(v)

    if isinstance(vp.get("scenarios"), list):
        _scan(vp["scenarios"])
    if isinstance(vp.get("derived"), dict):
        _scan(vp["derived"])
    for fld in ("stem_zh_template", "final_answer_template", "steps", "unseen_transfer"):
        if fld in spec and spec[fld] is not None:
            _scan(spec[fld])

    if not colliding:
        return

    rename_map: dict[str, str] = {}
    for var in sorted(colliding):
        cand = f"{var}_val"
        while cand in vp_keys or cand in rename_map.values():
            cand = f"{cand}_v"
        rename_map[var] = cand

    def _rename_str(text: str) -> str:
        if not text or "{" not in text:
            return text
        out: list[str] = []
        i = 0
        n = len(text)
        while i < n:
            if text[i] == "{":
                before = text[:i]
                if mp._COLLIDING_LATEX_PREFIX_RE.search(before):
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
                end_b = _find_matching_brace(text, i)
                if end_b != -1:
                    inner = text[i + 1 : end_b]
                    _, skip_sym = mp._is_latex_command_arg_safe(text, i, inner)
                    if not skip_sym and not (
                        mp._has_preceding_latex_frac_first_arg(text, i) and inner.strip() in colliding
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
                                    out.append("{" + mp._rename_expr_tokens(inner, rename_map) + "}")
                                    i = end_b + 1
                                    continue
                            except Exception:
                                pass
                    if "{" in inner:
                        out.append("{" + _rename_str(inner) + "}")
                        i = end_b + 1
                        continue
            out.append(text[i])
            i += 1
        return "".join(out)

    def _rename_nested(obj: Any) -> Any:
        if isinstance(obj, str):
            return _rename_str(obj)
        if isinstance(obj, list):
            return [_rename_nested(x) for x in obj]
        if isinstance(obj, dict):
            return {(_rename_str(k) if isinstance(k, str) else k): _rename_nested(v) for k, v in obj.items()}
        return obj

    if isinstance(vp.get("params"), dict):
        vp["params"] = {rename_map.get(k, k): v for k, v in vp["params"].items()}
    if isinstance(vp.get("derived"), dict):
        vp["derived"] = {
            rename_map.get(k, k): (
                mp._rename_expr_tokens(v, rename_map)
                if isinstance(v, str) and "\\" not in v and "{" not in v
                else (_rename_str(v) if isinstance(v, str) else v)
            )
            for k, v in vp["derived"].items()
        }
    if isinstance(vp.get("constraint"), str):
        vp["constraint"] = mp._rename_expr_tokens(vp["constraint"], rename_map)
    if isinstance(vp.get("scenarios"), list):
        vp["scenarios"] = [
            {rename_map.get(k, k): _rename_nested(v) for k, v in sc.items()} if isinstance(sc, dict) else sc
            for sc in vp["scenarios"]
        ]
    for fld in ("stem_zh_template", "final_answer_template", "steps", "eedi_choices", "final_options", "concept_rubric", "unseen_transfer"):
        if fld in spec and spec[fld] is not None:
            spec[fld] = _rename_nested(spec[fld])


def _normalize_python_power_syntax(spec: dict[str, Any]) -> None:
    """Convert raw Python ``**`` in step/hint expected answers & distractors into ``{expr}`` eval or ``^`` math."""
    vp_keys = _extract_vp_keys(spec)

    def _is_pure_vp_expr(expr: str) -> bool:
        try:
            tree = ast.parse(expr, mode="eval")
        except Exception:
            return False
        names = {nd.id for nd in ast.walk(tree) if isinstance(nd, ast.Name)}
        allowed_funcs = {"sqrt", "abs", "min", "max", "round", "pow"}
        return bool(names) and (names - allowed_funcs).issubset(vp_keys)

    def _pow_to_caret_outside_vp_braces(s: str) -> str:
        if "**" not in s:
            return s
        out: list[str] = []
        i = 0
        n = len(s)
        while i < n:
            if s[i] == "{":
                eb = _find_matching_brace(s, i)
                if eb != -1:
                    inner = s[i + 1 : eb]
                    if _is_vp_placeholder(inner, vp_keys):
                        out.append(s[i : eb + 1])
                        i = eb + 1
                        continue
            if s[i : i + 2] == "**":
                out.append("^")
                i += 2
                continue
            out.append(s[i])
            i += 1
        return re.sub(r"\s*\^\s*", "^", "".join(out))

    def _normalize_pow_expr_str(raw_s: str, *, is_step_expected: bool = False, st_dict: dict[str, Any] | None = None) -> str:
        s_exp = raw_s.strip()
        if s_exp.startswith("{") and s_exp.endswith("}") and _find_matching_brace(s_exp, 0) == len(s_exp) - 1:
            inner = s_exp[1:-1].strip()
            if _is_pure_vp_expr(inner):
                return s_exp
        # Only collapse into a single {expr} if there are unbraced vp identifiers (e.g. '{n} ** (k+1)')
        no_braces_s = re.sub(r"\{[^{}]*\}", "", s_exp)
        has_unbraced_vp = any(
            m.group(0) in vp_keys
            for m in re.finditer(r"\b[A-Za-z_][A-Za-z0-9_]*\b", no_braces_s)
        )
        unbraced = re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", r"\1", s_exp)
        if has_unbraced_vp and "$" not in unbraced and "\\" not in unbraced and _is_pure_vp_expr(unbraced):
            return "{" + unbraced + "}"
        converted = _pow_to_caret_outside_vp_braces(s_exp)
        if is_step_expected and st_dict is not None and "**" in s_exp and converted != s_exp:
            if st_dict.get("answer_type") == "numeric" and "^" in converted:
                st_dict["answer_type"] = "symbolic"
        return converted

    for st in spec.get("steps") or []:
        exp = st.get("expected_answer")
        if isinstance(exp, str) and "**" in exp:
            st["expected_answer"] = _normalize_pow_expr_str(exp, is_step_expected=True, st_dict=st)
        for fld in ("prompt_zh", "action_zh", "why_zh"):
            if isinstance(st.get(fld), str) and "**" in st[fld]:
                st[fld] = _pow_to_caret_outside_vp_braces(st[fld])
        dm = st.get("distractor_misconceptions")
        if isinstance(dm, dict):
            new_dm: dict[str, Any] = {}
            for dk, dv in dm.items():
                if isinstance(dk, str) and "**" in dk:
                    new_dm[_normalize_pow_expr_str(dk)] = dv
                else:
                    new_dm[dk] = dv
            st["distractor_misconceptions"] = new_dm
        for h in st.get("hints") or []:
            for fld in ("prompt_zh", "text_zh"):
                if isinstance(h.get(fld), str) and "**" in h[fld]:
                    h[fld] = _pow_to_caret_outside_vp_braces(h[fld])
            if h.get("level") != 2:
                continue
            se = h.get("sub_expected")
            if isinstance(se, str) and "**" in se:
                h["sub_expected"] = _pow_to_caret_outside_vp_braces(se)
            so = h.get("sub_options")
            if isinstance(so, list):
                h["sub_options"] = [_pow_to_caret_outside_vp_braces(x) if isinstance(x, str) and "**" in x else x for x in so]
            elif isinstance(so, dict):
                h["sub_options"] = {
                    k: (_pow_to_caret_outside_vp_braces(v) if isinstance(v, str) and "**" in v else v)
                    for k, v in so.items()
                }
    ut = spec.get("unseen_transfer")
    if isinstance(ut, dict):
        for fld in ("expected_answer", "final_answer", "stem_zh", "action_zh", "why_zh"):
            if isinstance(ut.get(fld), str) and "**" in ut[fld]:
                ut[fld] = _normalize_pow_expr_str(ut[fld])


def _brace_unbraced_params_in_univ_spec(spec: dict[str, Any]) -> None:
    """Brace declared single-letter params where used as concrete substituted params in derived/answers."""
    vp = spec.get("variant_pool")
    if not isinstance(vp, dict) or not isinstance(vp.get("params"), dict):
        return
    vp_params = vp["params"]
    param_letters = {str(k) for k in vp_params if len(str(k)) == 1 and str(k).isalpha()}
    if not param_letters:
        return

    stem = str(spec.get("stem_zh_template") or "")
    # Params explicitly substituted via {k} or {{k}} in stem_zh_template
    subst_letters = {k for k in param_letters if f"{{{k}}}" in stem or f"{{{{{k}}}}}" in stem}
    # Check if stem literally defines symbolic vector/func like "b = \begin{pmatrix}" or "f(x)"
    vec_defined_in_stem = {
        k
        for k in param_letters
        if re.search(rf"(?<![A-Za-z_]){re.escape(k)}\s*=\s*\\begin\{{", stem)
    }
    func_calls_in_blob = {
        m.group(1)
        for m in re.finditer(r"(?<![A-Za-z_\\])([A-Za-z])\s*\(", stem + " " + str(spec.get("final_answer_template") or ""))
        if m.group(1) in param_letters
    }
    # Free-symbol usage in stem (e.g. \sum_{i=1}^n, \int_a^b, [a, b]) where param letter also appears unbraced in stem math
    stem_no_braced = _BRACED_EXPR_RE.sub(" ", re.sub(r"\\[A-Za-z]+", " ", stem))
    stem_free_letters = {
        m.group(0)
        for m in re.finditer(r"(?<![A-Za-z_])[A-Za-z](?![A-Za-z0-9_])", stem_no_braced)
        if m.group(0) in param_letters and not re.search(rf"(?<![A-Za-z_]){re.escape(m.group(0))}\s*=", stem_no_braced)
    }
    # Special case: u_calc.u05.t05.s3 / u_calc.u05.t09.s2 where stem itself forgot braces on c or a,b
    kid = str(spec.get("sub_kc_id") or "")
    if kid == "u_calc.u05.t05.s3":
        spec["stem_zh_template"] = stem.replace("x^3 + c $", "x^3 + {c} $")
        subst_letters.add("c")
        stem_free_letters.discard("c")
    elif kid == "u_calc.u05.t09.s2":
        spec["stem_zh_template"] = stem.replace(r"\int_{a\pi}^{b\pi}", r"\int_{{a}\pi}^{{b}\pi}")
        subst_letters.update({"a", "b"})
        stem_free_letters -= {"a", "b"}
    elif kid == "u_calc.u07.t03.s2":
        # Stem: y' = \frac{ay+bx}{cy+dx}, where a={a}, b={b}, c={c}, d={a}
        subst_letters.update({"a", "b", "c"})
        stem_free_letters -= {"a", "b", "c"}
    elif kid == "u_calc.u04.t09.s4":
        # derived['val'] uses \frac{1}{a}\ln|ax+b|+... with substituted a..f
        subst_letters.update({"a", "b", "c", "d", "e", "f"})
        stem_free_letters -= {"a", "b", "c", "d", "e", "f"}
    elif kid == "u_calc.u04.t10.s2":
        subst_letters.update({"a", "b", "c", "d", "n"})
        stem_free_letters -= {"a", "b", "c", "d", "n"}

    target_letters = (subst_letters - vec_defined_in_stem - stem_free_letters)
    # Exclude 'f'/'g' if used as function call f(...) unless exclusively coefficient in stem
    for fc in func_calls_in_blob:
        if fc not in subst_letters or fc in {"f", "g"} and re.search(rf"\b{fc}\s*\(", str(spec.get("final_answer_template") or "")):
            target_letters.discard(fc)

    if not target_letters:
        return

    def _brace_math_tokens(s: str, *, allow_eval_wrapped: bool = False) -> str:
        if not s:
            return s
        # Skip strings that are pure Python AST expressions evaluable directly (not LaTeX)
        if allow_eval_wrapped and "\\" not in s and "$" not in s and "{" not in s:
            try:
                ast.parse(s, mode="eval")
                return s
            except Exception:
                pass

        # Brace unbraced target letters outside existing {...}, \cmd, and function calls f(
        out: list[str] = []
        i = 0
        n = len(s)
        while i < n:
            ch = s[i]
            if ch == "\\":
                # Copy LaTeX command name verbatim
                j = i + 1
                while j < n and s[j].isalpha():
                    j += 1
                cmd = s[i:j]
                out.append(cmd)
                i = j
                # For \text{...}, \mathrm{...}, \mathbf{...}, copy arg verbatim
                if cmd in {r"\text", r"\mathrm", r"\mathbf", r"\mathit", r"\operatorname", r"\begin", r"\end"}:
                    while i < n and s[i] == " ":
                        out.append(s[i])
                        i += 1
                    if i < n and s[i] == "{":
                        eb = _find_matching_brace(s, i)
                        if eb != -1:
                            out.append(s[i : eb + 1])
                            i = eb + 1
                continue
            if ch == "{":
                eb = _find_matching_brace(s, i)
                if eb != -1:
                    inner = s[i + 1 : eb]
                    # Check if preceded by \frac/\dfrac/\tfrac/\sqrt or ^/_ -> if single target letter, double-brace or keep braced
                    prev_text = "".join(out)
                    is_frac_first = bool(re.search(r"\\(?:d|t)?frac\s*$", prev_text))
                    is_frac_second = mp._has_preceding_latex_frac_first_arg(prev_text + "{", len(prev_text))
                    if inner in target_letters and (is_frac_first or is_frac_second or prev_text.endswith(("^", "_"))):
                        out.append("{{" + inner + "}}")
                    elif inner == "" or (inner in vp_params) or (inner.startswith("{") and inner.endswith("}")) or _is_vp_placeholder(inner, set(vp_params.keys())):
                        out.append(s[i : eb + 1])
                    else:
                        out.append("{" + _brace_math_tokens(inner, allow_eval_wrapped=False) + "}")
                    i = eb + 1
                    continue
            if ch.isalpha() and ch in target_letters:
                prev_ch = s[i - 1] if i > 0 else ""
                next_ch = s[i + 1] if i + 1 < n else ""
                # Handle ax, bx, cx, dx, ex (coefficient before x/y/z/t, except differential dx/dy/dz/dt)
                if not prev_ch.isalnum() and prev_ch != "_":
                    if not next_ch.isalnum() and next_ch != "_" and next_ch != "(":
                        # Exclude CJK or English prose words and constants like C, e, i when not in target_letters
                        prev_ctx = "".join(out[-6:])
                        if not prev_ctx.endswith(("^", "_")):
                            out.append("{" + ch + "}")
                        else:
                            out.append("{" + ch + "}")
                        i += 1
                        continue
                    if next_ch in {"x", "y", "z", "t"} and (i + 2 >= n or not s[i + 2].isalpha()):
                        # Distinguish differential dx/dy/dz/dt (preceded by \,/space/=/start, not +/-/*/{)
                        prev_ctx = "".join(out[-8:])
                        is_diff = ch == "d" and "d" in target_letters and (
                            (prev_ctx.endswith((r"\,", " ", ")", "}")) and r"\int" in s)
                            or ((i == 0 or prev_ch in (" ", "=")) and (i + 2 >= n or s[i + 2] in (" ", "=", "$", ")", "}")))
                        )
                        if not is_diff:
                            out.append("{" + ch + "}")
                            i += 1
                            continue
            out.append(ch)
            i += 1
        return "".join(out)

    # 1. Brace in variant_pool['derived']
    if isinstance(vp.get("derived"), dict):
        for dk, dv in list(vp["derived"].items()):
            if isinstance(dv, str) and ("\\" in dv or "{" in dv):
                vp["derived"][dk] = _brace_math_tokens(dv, allow_eval_wrapped=True)

    # 2. Brace in final_answer_template and steps[*].expected_answer (when symbolic/numeric expressions)
    fat = spec.get("final_answer_template")
    if isinstance(fat, str) and not (fat.strip().startswith("{") and fat.strip().endswith("}") and _find_matching_brace(fat.strip(), 0) == len(fat.strip()) - 1) and any(re.search(rf"(?<![A-Za-z_]){re.escape(k)}(?![A-Za-z0-9_(])", fat) for k in target_letters):
        spec["final_answer_template"] = _brace_math_tokens(fat, allow_eval_wrapped=False)
    for st in spec.get("steps") or []:
        exp = st.get("expected_answer")
        if not isinstance(exp, str) or not exp.strip():
            continue
        if st.get("answer_type") in {"numeric", "symbolic", "equation"}:
            # Skip single-letter choice leaks like "D"
            if exp.strip() in {"A", "B", "C", "D"} and not st.get("options"):
                continue
            # If pure AST expr over vp_params (like 'a-b'), wrap in '{a-b}'
            if "\\" not in exp and "$" not in exp and "{" not in exp:
                try:
                    tree = ast.parse(exp.strip(), mode="eval")
                    names = {nd.id for nd in ast.walk(tree) if isinstance(nd, ast.Name)}
                    if names and names.issubset(set(vp_params.keys())):
                        st["expected_answer"] = "{" + exp.strip() + "}"
                        continue
                except Exception:
                    pass
            if any(re.search(rf"(?<![A-Za-z_]){re.escape(k)}(?![A-Za-z0-9_(])", exp) for k in target_letters):
                st["expected_answer"] = _brace_math_tokens(exp, allow_eval_wrapped=False)
            # Also repair 'n * ... {n-1}' where leading n is unbraced
            if re.search(r"\{[A-Za-z_]\w*\s*[-+*/]\s*\d+\}", st["expected_answer"]):
                st["expected_answer"] = _brace_math_tokens(st["expected_answer"], allow_eval_wrapped=False)


def _normalize_mismatched_numeric_answer_types(
    kid: str,
    spec: dict[str, Any],
    reg: AtlasRegistry,
) -> None:
    """Fix steps whose ``answer_type == 'numeric'`` holds LaTeX/symbolic/interval/multi-part answers."""
    steps = spec.get("steps") or []
    if not any(st.get("answer_type") == "numeric" for st in steps):
        return
    kc = reg.get_kc(kid)
    slug = reg._normalize_unit_slug(kc.unit_id)
    reg._unit_bank_cache[(kc.subject_id, slug)] = reg._index_unit_bank_payload({"specs": [spec]})
    inst = reg.get_sub_kc_bank_spec(kid, seed=0)
    if inst is None:
        return
    for raw_st, inst_st in zip(steps, inst.steps):
        if raw_st.get("answer_type") != "numeric":
            continue
        ans = str(inst_st.expected_answer or "").strip()
        if not mp._check_strict_numeric_answer(ans):
            continue
        # If raw expected_answer is an unbraced arithmetic expression of vp_params (no CJK/LaTeX), wrap in {}
        raw_exp = str(raw_st.get("expected_answer") or "").strip()
        vp = spec.get("variant_pool")
        vp_keys = set(vp["params"].keys()) if isinstance(vp, dict) and isinstance(vp.get("params"), dict) else set()
        if raw_exp and "\\" not in raw_exp and "$" not in raw_exp and "{" not in raw_exp and vp_keys:
            try:
                tree = ast.parse(raw_exp, mode="eval")
                names = {nd.id for nd in ast.walk(tree) if isinstance(nd, ast.Name)}
                if names and names.issubset(vp_keys):
                    raw_st["expected_answer"] = "{" + raw_exp + "}"
                    continue
            except Exception:
                pass
        if raw_st.get("options") and raw_exp in (raw_st.get("options") or {}):
            raw_st["answer_type"] = "choice"
        elif mp._CJK_RE.search(ans) or "至" in ans or "和" in ans:
            raw_st["answer_type"] = "short"
        else:
            raw_st["answer_type"] = "symbolic"

    ut = spec.get("unseen_transfer")
    if isinstance(ut, dict) and isinstance(ut.get("steps"), list):
        for ut_st in ut["steps"]:
            if not isinstance(ut_st, dict) or ut_st.get("answer_type") != "numeric":
                continue
            ut_ans = str(ut_st.get("expected_answer") or "").strip()
            if mp._check_strict_numeric_answer(ut_ans):
                if ut_st.get("options") and ut_ans in (ut_st.get("options") or {}):
                    ut_st["answer_type"] = "choice"
                elif mp._CJK_RE.search(ut_ans) or "至" in ut_ans or "和" in ut_ans:
                    ut_st["answer_type"] = "short"
                else:
                    ut_st["answer_type"] = "symbolic"


def _separate_concat_and_double_minus(spec: dict[str, Any]) -> None:
    """Separate ``4{a}{c}``/``{a12}{a21}`` concatenations and guard negative ``-{var}`` signs."""
    all_vp_keys, numeric_vp_keys = mp._extract_vp_all_and_numeric_keys(spec)
    vp = spec.get("variant_pool")
    neg_keys: set[str] = set()
    if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
        for k, v in vp["params"].items():
            if isinstance(v, list) and any(isinstance(x, (int, float)) and not isinstance(x, bool) and x < 0 for x in v):
                neg_keys.add(str(k))
            elif isinstance(v, list) and any(isinstance(x, str) and x.strip().startswith("-") for x in v):
                neg_keys.add(str(k))
    # Derived expressions can also produce negative values
    if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
        for dk in vp["derived"]:
            neg_keys.add(str(dk))

    def _fix_text(s: str) -> str:
        if not isinstance(s, str) or not s:
            return s
        res = s
        if numeric_vp_keys and "{" in res:
            # Separate digit{param} -> digit \cdot {param} (repeat in case of chained hits)
            for _ in range(3):
                new_res = mp._DIGIT_PARAM_CONCAT_RE.sub(
                    lambda m: f"{m.group(1)} \\cdot {{{m.group(2)}}}" if m.group(2) in numeric_vp_keys else m.group(0),
                    res,
                )
                # Separate {p1}{p2} unless preceded by two-arg LaTeX command
                out_parts: list[str] = []
                last = 0
                for m in mp._ADJ_PARAM_CONCAT_RE.finditer(new_res):
                    if (m.group(1) in numeric_vp_keys or m.group(2) in numeric_vp_keys) and not mp._TWO_ARG_LATEX_CMD_PREFIX_RE.search(new_res[: m.start()]):
                        out_parts.append(new_res[last : m.start()])
                        out_parts.append(f"{{{m.group(1)}}} \\cdot {{{m.group(2)}}}")
                        last = m.end()
                out_parts.append(new_res[last:])
                new_res = "".join(out_parts)
                if new_res == res:
                    break
                res = new_res

        # Guard -{var} where var can be negative to prevent '--k' inside math spans
        if neg_keys and "-" in res and "{" in res:
            # 1) ({var})^ -> (({var}))^ or {var}^2 preceded by - -> ({var})^2
            # 2) Leading unary -{var} after (, =, $, ,, whitespace -> {-var}
            def _repl_neg(m: re.Match[str]) -> str:
                prefix_ch, var = m.group(1), m.group(2)
                if var not in neg_keys:
                    return m.group(0)
                if prefix_ch in {"(", "=", "$", ",", " ", "\t"} or prefix_ch == "":
                    # If preceded by space after binary operand like "3 -{a}", use "- ({a})"
                    if prefix_ch == " " and m.start() > 0 and res[m.start() - 1] in "0123456789)}a-zA-Z":
                        return f"{prefix_ch}- ({var})" if False else f" - ({{{var}}})"
                    return f"{prefix_ch}{{(-({var}))}}" if False else f"{prefix_ch}{{-{var}}}"
                return f"{prefix_ch} - ({{{var}}})"

            # First handle binary subtraction like `3-{a}`, `f(3)-{a}`, `{b}-{a}` -> `{b} - ({a})`
            res = re.sub(
                r"([0-9A-Za-z\)\}])-\{([A-Za-z_][A-Za-z0-9_]*)\}",
                lambda m: f"{m.group(1)} - ({{{m.group(2)}}})" if m.group(2) in neg_keys else m.group(0),
                res,
            )
            # Handle unary -{var} after (, =, ,, $, whitespace (not preceded by digit/var/)/})
            res = re.sub(
                r"(^|[(=$,\s])-\{([A-Za-z_][A-Za-z0-9_]*)\}",
                lambda m: f"{m.group(1)}{{-{m.group(2)}}}" if m.group(2) in neg_keys and not (m.group(1) == " " and m.start() > 0 and res[m.start() - 1] in "0123456789)}a-zA-Z") else (f"{m.group(1)}- ({{{m.group(2)}}})" if m.group(2) in neg_keys else m.group(0)),
                res,
            )
        return res

    def _walk(obj: Any) -> Any:
        if isinstance(obj, str):
            return _fix_text(obj)
        if isinstance(obj, list):
            return [_walk(x) for x in obj]
        if isinstance(obj, tuple):
            return tuple(_walk(x) for x in obj)
        if isinstance(obj, dict):
            return {(_fix_text(k) if isinstance(k, str) else k): _walk(v) for k, v in obj.items()}
        return obj

    for fld in ("stem_zh_template", "final_answer_template", "steps", "eedi_choices", "final_options", "concept_rubric", "unseen_transfer"):
        if fld in spec and spec[fld] is not None:
            spec[fld] = _walk(spec[fld])
    if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
        for dk, dv in list(vp["derived"].items()):
            if isinstance(dv, str) and ("\\" in dv or "{" in dv or "$" in dv):
                vp["derived"][dk] = _fix_text(dv)


def _collapse_triple_brace_vp_placeholders(obj: Any, vp_keys: set[str]) -> Any:
    """Convert ``{{{p}}}`` (e.g. ``\\frac{...}{{{p}}}``) to ``{{p}}`` so loader substitutes ``{val}``."""
    if isinstance(obj, str):
        if "{{{" not in obj:
            return obj
        return re.sub(
            r"\{\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}\}",
            lambda m: f"{{{{{m.group(1)}}}}}" if m.group(1) in vp_keys else m.group(0),
            obj,
        )
    if isinstance(obj, list):
        return [_collapse_triple_brace_vp_placeholders(x, vp_keys) for x in obj]
    if isinstance(obj, tuple):
        return tuple(_collapse_triple_brace_vp_placeholders(x, vp_keys) for x in obj)
    if isinstance(obj, dict):
        return {k: _collapse_triple_brace_vp_placeholders(v, vp_keys) for k, v in obj.items()}
    return obj


def sanitize_univ_seed_spec(
    raw_spec: dict[str, Any],
    atlas_meta: dict[str, dict[str, Any]],
    reg: AtlasRegistry,
    *,
    is_union_target: bool = False,
) -> dict[str, Any]:
    """Deterministically clean & normalize a raw University S2B seed spec before QG."""
    spec = deepcopy(raw_spec)
    kid = str(spec.get("sub_kc_id") or "").strip()

    pm = str(spec.get("symbolic_proof_mode") or spec.get("proof_mode") or "sympy_proved")
    spec["symbolic_proof_mode"] = _PROOF_MODE_MAP.get(pm, pm)

    spec = cb._strip_mathjax_css_nested(spec)
    spec = cb._unescape_triple_brace_subsup_nested(spec)
    _fix_raw_univ_seed_glitches(spec)
    _normalize_indexed_vector_params(spec)

    # Collapse {{{p}}} -> {p} and unescape {{...}} non-placeholder braces across params, scenarios, derived, and template fields
    vp = spec.get("variant_pool")
    vp_keys = _extract_vp_keys(spec)
    if isinstance(vp, dict):
        for sec in ("params", "scenarios", "derived"):
            if sec in vp and vp[sec] is not None:
                vp[sec] = _collapse_triple_brace_vp_placeholders(vp[sec], vp_keys)
                vp[sec] = _unescape_double_braces_nested(vp[sec], vp_keys)
    for fld in ("stem_zh_template", "final_answer_template", "steps", "eedi_choices", "final_options", "concept_rubric", "unseen_transfer"):
        if fld in spec and spec[fld] is not None:
            spec[fld] = _collapse_triple_brace_vp_placeholders(spec[fld], vp_keys)
            spec[fld] = _unescape_double_braces_nested(spec[fld], vp_keys)

    _protect_scenario_and_derived_latex_collisions(spec)
    _normalize_python_power_syntax(spec)
    _brace_unbraced_params_in_univ_spec(spec)
    _protect_scenario_and_derived_latex_collisions(spec)
    _separate_concat_and_double_minus(spec)
    if isinstance(spec.get("unseen_transfer"), dict):
        # Clean concat inside unseen_transfer before mp._upgrade_upstream_unseen_transfer checks it
        ut_wrap = {"stem_zh_template": spec["unseen_transfer"], "variant_pool": spec.get("variant_pool")}
        _separate_concat_and_double_minus(ut_wrap)
        spec["unseen_transfer"] = ut_wrap["stem_zh_template"]

    # Run shared HS math/phys + chem/bio normalizers
    spec = mp.sanitize_seed_spec(spec, atlas_meta, is_union_target=is_union_target)
    cb._cleanup_format_specs_and_floats(spec)
    cb._dedup_hint2_and_step_options(spec)

    # Post-sanitize university passes: normalize numeric->symbolic, concat separation, double-minus, unseen_transfer ** cleanup
    _normalize_mismatched_numeric_answer_types(kid, spec, reg)
    _separate_concat_and_double_minus(spec)
    _normalize_python_power_syntax(spec)
    mp._brace_protect_subsup_params(spec)

    # Re-run union misconception guarantee & unseen_transfer upgrade if any steps changed answer_type
    if is_union_target and kid in atlas_meta:
        mp._ensure_union_misconceptions(spec, atlas_meta[kid])
    if isinstance(spec.get("steps"), list):
        mp._normalize_step_hints(spec["steps"], kid)
    if isinstance(spec.get("unseen_transfer"), dict):
        ut_keys = _extract_vp_keys(spec)
        def _esc_ut_sets(obj: Any) -> Any:
            if isinstance(obj, str) and "{" in obj:
                out_seg = obj
                for _ in range(2):
                    def _esc_m(m: re.Match[str]) -> str:
                        pref = out_seg[: m.start()]
                        inn = m.group(1)
                        if pref.endswith(("\\", "_", "^", "}")) or re.search(r"\\[A-Za-z]+\s*$", pref):
                            return m.group(0)
                        if inn in ut_keys or _is_vp_placeholder(inn, ut_keys) or any(ch in inn for ch in ('"', "'", ":")):
                            return m.group(0)
                        if "," in inn or inn.strip() == "0":
                            return r"\{" + inn + r"\}"
                        return m.group(0)
                    nxt = re.sub(r"\{([^{}]+)\}", _esc_m, out_seg)
                    if nxt == out_seg:
                        break
                    out_seg = nxt
                return out_seg
            if isinstance(obj, list):
                return [_esc_ut_sets(x) for x in obj]
            if isinstance(obj, dict):
                return {k: _esc_ut_sets(v) for k, v in obj.items()}
            return obj
        spec["unseen_transfer"] = _esc_ut_sets(spec["unseen_transfer"])
    return spec


# ---------------------------------------------------------------------------
# University Integrity & Cartesian Variant Pruning
# ---------------------------------------------------------------------------


def _check_univ_text_integrity(text: str, context: str) -> list[str]:
    """Same strict checks as mp._check_text_integrity, permitting \\mathbf{0} and \\mathbf{1}."""
    if not text:
        return []
    errs: list[str] = []
    ctrl_chars = [repr(ch) for ch in text if ord(ch) < 32 and ch != "\n"]
    if ctrl_chars:
        errs.append(f"control characters {sorted(set(ctrl_chars))} in {context}: {text!r}")
    phs = mp._find_raw_placeholders_in_text(text)
    if phs:
        errs.append(f"raw placeholders {sorted(set(phs))} in {context}: {text!r}")
    if mp._has_python_power_syntax(text):
        errs.append(f"raw Python '**' power syntax in {context}: {text!r}")
    if has_unbalanced_math_or_markdown(text):
        errs.append(f"has_unbalanced_math_or_markdown=True in {context}: {text!r}")
    if r"\(" in text or r"\)" in text or r"\[" in text or r"\]" in text:
        errs.append(f"raw TeX delimiters '\\('/'\\)'/'\\['/'\\]' in {context}: {text!r}")
    bad_fracs = mp._find_broken_latex_fracs(text)
    if bad_fracs:
        errs.append(f"broken \\frac {bad_fracs[:3]} in {context}: {text!r}")
    if m_unit := _UNIV_CORRUPT_TEXT_UNIT_RE.search(text):
        errs.append(f"corrupted LaTeX unit {m_unit.group(0)!r} in {context}: {text!r}")
    if m_usub := mp._CORRUPT_U_SUB_RE.search(text):
        errs.append(f"corrupted U_subscript {m_usub.group(0)!r} in {context}: {text!r}")
    if m_vec := mp._CORRUPT_VEC_VALUE_RE.search(text):
        errs.append(f"corrupted \\vec value {m_vec.group(0)!r} in {context}: {text!r}")
    if m_cplx := mp._COMPLEX_FLOAT_RE.search(text):
        errs.append(f"Python complex float {m_cplx.group(0)!r} in {context}: {text!r}")
    if m_flt := mp._FLOAT_NOISE_RE.search(text):
        errs.append(f"float precision noise {m_flt.group(0)!r} in {context}: {text!r}")
    if context.endswith((".expected_answer", ".final_answer", ".sub_expected")):
        if m_dm := mp._DOUBLE_MINUS_NUM_RE.search(text):
            errs.append(f"double-minus {m_dm.group(0)!r} in {context}: {text!r}")
    parts = text.replace(r"\$", "").split("$")
    if len(parts) % 2 == 0:
        errs.append(f"odd '$' count in {context}: {text!r}")
    else:
        for idx in range(1, len(parts), 2):
            if not parts[idx].strip():
                errs.append(f"empty '$ $' math span in {context}: {text!r}")
                break
            if m_dm := mp._DOUBLE_MINUS_NUM_RE.search(parts[idx]):
                errs.append(f"double-minus {m_dm.group(0)!r} inside math span in {context}: {text!r}")
                break
    return errs


def _collect_univ_instantiated_text_integrity_errors(
    kid: str,
    inst: StepScaffoldProblemSpec,
    *,
    mode_label: str,
    seed_label: int | str,
) -> list[str]:
    errs: list[str] = []
    prefix = f"{mode_label} seed={seed_label} {kid}"
    errs.extend(_check_univ_text_integrity(inst.stem_zh, f"{prefix}.stem_zh"))
    errs.extend(_check_univ_text_integrity(inst.stem_en, f"{prefix}.stem_en"))
    errs.extend(_check_univ_text_integrity(inst.final_answer, f"{prefix}.final_answer"))
    for idx, fo in enumerate(inst.final_options or []):
        for fk, fv in fo.items():
            errs.extend(_check_univ_text_integrity(str(fv), f"{prefix}.final_options[{idx}].{fk}"))
    for idx, cr in enumerate(inst.concept_rubric or []):
        for ck in ("point_zh", "text"):
            if cr.get(ck):
                errs.extend(_check_univ_text_integrity(str(cr[ck]), f"{prefix}.concept_rubric[{idx}].{ck}"))
    for st in inst.steps:
        sp = f"{prefix}.{st.step_id}"
        errs.extend(_check_univ_text_integrity(st.prompt_zh, f"{sp}.prompt_zh"))
        errs.extend(_check_univ_text_integrity(st.prompt_en, f"{sp}.prompt_en"))
        errs.extend(_check_univ_text_integrity(st.expected_answer, f"{sp}.expected_answer"))
        errs.extend(_check_univ_text_integrity(st.action_zh, f"{sp}.action_zh"))
        errs.extend(_check_univ_text_integrity(st.why_zh, f"{sp}.why_zh"))
        if isinstance(st.options, dict):
            for ok, ov in st.options.items():
                errs.extend(_check_univ_text_integrity(str(ov), f"{sp}.options[{ok}]"))
        elif isinstance(st.options, list):
            for oi, ov in enumerate(st.options):
                errs.extend(_check_univ_text_integrity(str(ov), f"{sp}.options[{oi}]"))
        for dk, dv in (st.distractor_misconceptions or {}).items():
            errs.extend(_check_univ_text_integrity(str(dk), f"{sp}.distractor_key[{dk}]"))
            errs.extend(_check_univ_text_integrity(str(dv), f"{sp}.distractor_val[{dk}]"))
        for h in st.hints:
            hp = f"{sp}.h{h.level}"
            errs.extend(_check_univ_text_integrity(h.prompt_zh, f"{hp}.prompt_zh"))
            errs.extend(_check_univ_text_integrity(h.prompt_en, f"{hp}.prompt_en"))
            if h.sub_expected:
                errs.extend(_check_univ_text_integrity(h.sub_expected, f"{hp}.sub_expected"))
            if isinstance(h.sub_options, dict):
                for ok, ov in h.sub_options.items():
                    errs.extend(_check_univ_text_integrity(str(ov), f"{hp}.sub_options[{ok}]"))
            elif isinstance(h.sub_options, list):
                for oi, ov in enumerate(h.sub_options):
                    errs.extend(_check_univ_text_integrity(str(ov), f"{hp}.sub_options[{oi}]"))
    return errs


def _is_univ_intentional_symbolic_field(
    fname: str,
    inst: StepScaffoldProblemSpec,
    leaked: set[str],
    val: str,
    *,
    mode_label: str,
) -> bool:
    if not leaked:
        return True
    stem_text = str(inst.stem_zh or "")
    # Exclude function call letters like f(y) or f(y_1, y_2, y_3)
    non_func_leaked = {
        ch
        for ch in leaked
        if re.search(rf"(?<![A-Za-z_\\]){re.escape(ch)}(?![A-Za-z0-9_(\[])", mp._strip_latex_and_units_for_param_scan(val))
    }
    # Exclude vector/matrix symbols explicitly defined as \begin{pmatrix} in stem (e.g. b = \begin{pmatrix}...)
    non_vec_leaked = {
        ch
        for ch in non_func_leaked
        if not re.search(rf"(?<![A-Za-z_]){re.escape(ch)}\s*=\s*\\begin\{{", stem_text)
    }
    if not non_vec_leaked:
        return True
    stem_cleaned = re.sub(r"\\[A-Za-z]+", " ", stem_text)
    stem_symbols = set(re.findall(r"[A-Za-z]", stem_cleaned))
    step_obj = None
    if fname != "final_answer":
        step_id = fname.split(".", 1)[0]
        step_obj = next((st for st in inst.steps if st.step_id == step_id), None)
    if mode_label.startswith(("L2", "unseen_transfer", "UT")):
        if non_vec_leaked.issubset(stem_symbols) and not any(
            re.search(rf"(?<![A-Za-z_]){re.escape(ch)}\s*=\s*[-+]?\d", stem_text)
            for ch in non_vec_leaked
        ):
            return True
    if fname == "final_answer":
        last_at = str(inst.steps[-1].answer_type or "") if inst.steps else ""
        if last_at == "symbolic" and non_vec_leaked.issubset(stem_symbols) and not any(
            re.search(rf"(?<![A-Za-z_]){re.escape(ch)}\s*=\s*[-+]?\d", stem_text)
            for ch in non_vec_leaked
        ):
            return True
    if step_obj is not None and step_obj.step_index < len(inst.steps) and step_obj.answer_type == "symbolic":
        ctx_all = f"{stem_text}\n{step_obj.prompt_zh or ''}\n{step_obj.action_zh or ''}"
        ctx_syms = set(re.findall(r"[A-Za-z]", re.sub(r"\\[A-Za-z]+", " ", ctx_all)))
        if non_vec_leaked.issubset(ctx_syms):
            return True
    return mp._is_intentional_symbolic_formula_field(fname, inst, non_vec_leaked, mode_label=mode_label)


def _find_univ_raw_derived_latex_leaks(spec: dict[str, Any], param_letters: set[str]) -> list[str]:
    if not param_letters:
        return []
    vp = spec.get("variant_pool")
    derived_entries: list[tuple[dict[str, Any], dict[str, Any]]] = []
    if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
        p_map = vp.get("params") if isinstance(vp.get("params"), dict) else {}
        sample_env = {str(k): (v[0] if isinstance(v, list) and v else v) for k, v in p_map.items()}
        derived_entries.append((sample_env, vp["derived"]))
    elif isinstance(vp, list):
        for row in vp[:3]:
            if isinstance(row, dict) and isinstance(row.get("derived"), dict):
                sample_env = {k: v for k, v in row.items() if k != "derived"}
                derived_entries.append((sample_env, row["derived"]))

    hits: list[str] = []
    stem_text = str(spec.get("stem_zh_template") or "")
    for sample_env, ddict in derived_entries:
        for dk, dv in ddict.items():
            if not isinstance(dv, str):
                continue
            if not (mp._SQRT_CMD_RE.search(dv) or mp._FRAC_CMD_RE.search(dv)):
                continue
            try:
                _safe_ast_eval_expr(dv, sample_env)
                continue
            except Exception:
                pass
            # Strip both {{...}} and {...} template placeholders before checking for unexpanded params
            no_braces = re.sub(r"\{\{[^{}]+\}\}|\{[^{}]+\}", " ", dv)
            cleaned = mp._strip_latex_and_units_for_param_scan(no_braces)
            toks = set(mp._SINGLE_ALPHA_TOKEN_RE.findall(cleaned))
            leaked = {
                ch
                for ch in (toks & param_letters)
                if not re.search(rf"(?<![A-Za-z_\\]){re.escape(ch)}\s*\(", cleaned)
                and not re.search(rf"(?<![A-Za-z_]){re.escape(ch)}\s*=\s*\\begin\{{", stem_text)
            }
            # Allow genuine symbolic formulas whose symbols appear unbraced in stem (e.g. Cauchy MVT f(b)-f(a))
            stem_no_braced = _BRACED_EXPR_RE.sub(" ", re.sub(r"\\[A-Za-z]+", " ", stem_text))
            stem_free = set(mp._SINGLE_ALPHA_TOKEN_RE.findall(stem_no_braced))
            leaked -= stem_free
            if leaked:
                hits.append(
                    f"raw LaTeX formula in variant_pool.derived[{dk!r}] with unexpanded param(s) {sorted(leaked)}: {dv!r}"
                )
    return hits


def _collect_univ_param_and_domain_errors(
    kid: str,
    spec: dict[str, Any],
    inst: StepScaffoldProblemSpec,
    *,
    mode_label: str,
    seed_label: int | str,
) -> list[str]:
    errs: list[str] = []
    param_letters = mp._extract_vp_param_letters(spec)
    prefix = f"{mode_label} seed={seed_label} {kid}"

    answer_fields: list[tuple[str, str, str]] = []
    last_at = str(inst.steps[-1].answer_type or "") if inst.steps else ""
    if not inst.final_options and last_at in {"symbolic", "numeric", "equation"}:
        answer_fields.append(("final_answer", last_at, str(inst.final_answer or "")))
    for st in inst.steps:
        if st.answer_type in {"symbolic", "numeric", "equation"}:
            answer_fields.append((f"{st.step_id}.expected_answer", str(st.answer_type), str(st.expected_answer or "")))

    for st in inst.steps:
        if st.answer_type == "numeric":
            num_reasons = mp._check_strict_numeric_answer(str(st.expected_answer or ""))
            if num_reasons:
                errs.append(
                    f"{prefix}.{st.step_id}: invalid numeric expected_answer "
                    f"{st.expected_answer!r} ({'; '.join(num_reasons)})"
                )

    if param_letters:
        for d_err in _find_univ_raw_derived_latex_leaks(spec, param_letters):
            errs.append(f"{prefix}: {d_err}")

        for fname, atype, val in answer_fields:
            for cmd_name, span_fn in (("\\frac", mp._find_frac_spans), ("\\sqrt", mp._find_sqrt_spans)):
                for span in span_fn(val):
                    cleaned = mp._strip_latex_and_units_for_param_scan(span)
                    toks = set(mp._SINGLE_ALPHA_TOKEN_RE.findall(cleaned))
                    leaked = toks & param_letters
                    if leaked and not _is_univ_intentional_symbolic_field(
                        fname, inst, leaked, val, mode_label=mode_label
                    ):
                        errs.append(
                            f"unexpanded single-letter param(s) {sorted(leaked)} in {cmd_name} of {prefix}.{fname} ({atype}): {val!r}"
                        )
                        break

            cleaned_full = mp._strip_latex_and_units_for_param_scan(val)
            full_toks = set(mp._SINGLE_ALPHA_TOKEN_RE.findall(cleaned_full))
            full_leaked = full_toks & param_letters
            if full_leaked and not _is_univ_intentional_symbolic_field(
                fname, inst, full_leaked, val, mode_label=mode_label
            ):
                errs.append(
                    f"unexpanded single-letter param(s) {sorted(full_leaked)} in {prefix}.{fname} ({atype}): {val!r}"
                )

    for fname, val in [("stem_zh", str(inst.stem_zh or ""))] + [(f, v) for f, _, v in answer_fields]:
        for m in mp._LOG_ARG_CALL_RE.finditer(val):
            arg = m.group(1).strip()
            if re.fullmatch(r"0|-\d+(?:\.\d+)?", arg):
                errs.append(f"non-positive log argument {arg!r} in {prefix}.{fname}: {val!r}")
                break
    return errs


def _enumerate_univ_variant_candidates(vp: Any) -> list[dict[str, Any]]:
    """Strided cartesian/scenario candidate generator that never materializes >250 combos."""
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
        list_lens = [len(vp_params[k]) for k in list_keys]
        total_prod = math.prod(list_lens) if list_lens else 1

        def _nth_combo(idx: int) -> tuple[Any, ...]:
            vals: list[Any] = [None] * len(list_keys)
            rem = idx
            for pos in range(len(list_keys) - 1, -1, -1):
                base = list_lens[pos]
                vals[pos] = vp_params[list_keys[pos]][rem % base]
                rem //= base
            return tuple(vals)

        sample_cap = 400
        if total_prod <= sample_cap:
            combos = [_nth_combo(i) for i in range(total_prod)]
        else:
            step = total_prod / sample_cap
            combos = [_nth_combo(min(total_prod - 1, int(i * step))) for i in range(sample_cap)]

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
                # Reject combinations whose derived expressions produce complex numbers or NaN
                if isinstance(derived, dict) and derived:
                    _, resolved_raw, _ = AtlasRegistry._resolve_variant_derived(derived, env)
                    if any(
                        isinstance(rv, complex)
                        or (isinstance(rv, float) and not math.isfinite(rv))
                        for rv in resolved_raw.values()
                    ):
                        continue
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
    return mp._stride_cap(env_list, 150)


def _evaluate_univ_spec_qg(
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

    struct_errs = mp._collect_raw_spec_integrity_errors(spec, kid) + mp._check_spec_structural_requirements(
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
            + [f"{st.stage}: {err}" for st in rep.stages.values() for err in st.errors]
            + [f"L2(bank) {st.stage}: {err}" for st in l2_bank_rep.stages.values() for err in st.errors]
            + [f"L2(runtime) {st.stage}: {err}" for st in l2_rt_rep.stages.values() for err in st.errors]
        )
        for s in range(min(10, len(rt_l0_insts), len(rt_l2_insts))):
            if rt_l2_insts[s].stem_zh.strip() == rt_l0_insts[s].stem_zh.strip():
                qg_errs.append(f"L2 runtime stem_zh matches L0 stem_zh on {kid} seed={s}")
                break

        raw_inst_phs: set[str] = set()
        for inst_item in (*insts, *l2_insts, *rt_l0_insts, *rt_l2_insts):
            if inst_item is not None:
                raw_inst_phs.update(mp._collect_instantiated_raw_placeholders(inst_item))
        if raw_inst_phs:
            qg_errs.append(f"Instantiated spec on {kid} contains raw placeholders: {sorted(raw_inst_phs)}")

        for label, group in (("L1(bank)", insts), ("L0(runtime)", rt_l0_insts), ("L2(runtime)", rt_l2_insts), ("L2(bank)", l2_insts)):
            for s, item in enumerate(group):
                if item is None:
                    continue
                t_errs = _collect_univ_instantiated_text_integrity_errors(kid, item, mode_label=label, seed_label=s)
                p_errs = _collect_univ_param_and_domain_errors(kid, spec, item, mode_label=label, seed_label=s)
                if t_errs or p_errs:
                    qg_errs.extend((t_errs + p_errs)[:5])
                    break
        if getattr(kc, "name_zh", None):
            qg_errs.extend(_check_univ_text_integrity(str(kc.name_zh), f"{kid}.kc.name_zh"))

        for label, group in (("L0(runtime)", rt_l0_insts), ("L2(runtime)", rt_l2_insts), ("L2(bank)", l2_insts)):
            for s, item in enumerate(group):
                if item is None:
                    continue
                step_errs = mp._check_main_steps_self_grade_and_distractors(kid, item, kc, mode_label=label, seed_label=s)
                if step_errs:
                    qg_errs.extend(step_errs)
                    break

        hint2_insts = (
            [x for x in insts if x is not None]
            if seed_count >= 10
            else [x for s in range(10) if (x := reg.get_sub_kc_bank_spec(kid, seed=s)) is not None]
        )
        hint2_errs = mp._check_hint2_sub_options_and_runtime(kid, hint2_insts, gate_runtime, max_seeds=10)
        if hint2_errs:
            qg_errs.extend(hint2_errs)

    raw_ut = spec.get("unseen_transfer")
    if not isinstance(raw_ut, dict):
        qg_errs.append(f"Missing unseen_transfer dict on {kid}")
    else:
        ut_raw_phs = mp._find_raw_placeholders_nested(raw_ut)
        if ut_raw_phs:
            qg_errs.append(f"unseen_transfer on {kid} contains raw placeholders: {ut_raw_phs}")
        if mp._BOILERPLATE_TRANSFER_PREFIX in json.dumps(raw_ut, ensure_ascii=False):
            qg_errs.append(f"unseen_transfer on {kid} contains boilerplate prefix")
        ut_inst = _normalize_raw_transfer_entry(raw_ut, atlas_kc_id=kid, subject_id=kc.subject_id)
        if ut_inst is None:
            qg_errs.append(f"unseen_transfer on {kid} failed _normalize_raw_transfer_entry")
        else:
            l0_stems = {x.stem_zh.strip() for x in insts if x is not None and x.stem_zh}
            if not ut_inst.stem_zh.strip() or ut_inst.stem_zh.strip() in l0_stems:
                qg_errs.append(f"unseen_transfer on {kid} stem_zh collides with L0 stem or is empty")
            ut_struct_errs = mp._check_spec_structural_requirements(kid, [ut_inst], atlas_meta, require_rich_union=is_union)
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
            qg_errs.extend(_collect_univ_instantiated_text_integrity_errors(kid, ut_inst, mode_label="unseen_transfer", seed_label="static")[:5])
            qg_errs.extend(_collect_univ_param_and_domain_errors(kid, spec, ut_inst, mode_label="unseen_transfer", seed_label="static")[:5])
            qg_errs.extend(mp._check_main_steps_self_grade_and_distractors(kid, ut_inst, kc, mode_label="unseen_transfer", seed_label="static"))
    return qg_errs, insts


def _prune_univ_variant_pool(
    kid: str,
    spec: dict[str, Any],
    reg: AtlasRegistry,
    kc: Any,
    gate_runtime: StepScaffoldRuntime,
    *,
    full_symbolic: bool,
    is_union: bool,
) -> dict[str, Any] | None:
    """Filter cartesian / scenario_cartesian / list variant pools down to collision-free valid rows."""
    candidates = _enumerate_univ_variant_candidates(spec.get("variant_pool"))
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
        if mp._collect_instantiated_raw_placeholders(inst):
            continue
        if _collect_univ_instantiated_text_integrity_errors(kid, inst, mode_label="prune", seed_label=0):
            continue
        if _collect_univ_param_and_domain_errors(kid, probe, inst, mode_label="prune", seed_label=0):
            continue
        if mp._check_hint2_sub_options_and_runtime(kid, [inst], gate_runtime, max_seeds=1):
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
        if mp._check_main_steps_self_grade_and_distractors(kid, inst, kc, mode_label="prune", seed_label=0):
            continue
        try:
            l0_rt, _ = gate_runtime._resolve_problem_spec(kid, mode="L0", seed=0)
            l2_rt, _ = gate_runtime._resolve_problem_spec(kid, mode="L2", seed=0)
        except Exception:
            continue
        if l2_rt.stem_zh.strip() == l0_rt.stem_zh.strip():
            continue
        if mp._check_main_steps_self_grade_and_distractors(kid, l0_rt, kc, mode_label="prune_l0", seed_label=0):
            continue
        if mp._check_main_steps_self_grade_and_distractors(kid, l2_rt, kc, mode_label="prune_l2", seed_label=0):
            continue
        valid.append(cand)
        distinct_stems.add(inst.stem_zh.strip())
        if len(valid) >= 60 and len(distinct_stems) >= 3:
            break

    min_stems = 2 if is_union else 1
    if len(distinct_stems) < min_stems or not valid:
        return None
    pruned = deepcopy(spec)
    pruned["variant_pool"] = mp._stride_cap(valid, 60)
    return pruned


def _dedup_colliding_step_distractors(spec: dict[str, Any], reg: AtlasRegistry, kc: Any) -> dict[str, Any] | None:
    """Prune distractor entries that collide (exact or verifier-equivalent) with expected_answer on any seed."""
    kid = str(spec.get("sub_kc_id") or "")
    slug = reg._normalize_unit_slug(kc.unit_id)
    fixed = deepcopy(spec)
    reg._unit_bank_cache[(kc.subject_id, slug)] = reg._index_unit_bank_payload({"specs": [fixed]})
    kc_checker = str((kc.verifier_binding or {}).get("checker") or "")
    kc_plugin = str((kc.verifier_binding or {}).get("plugin") or "")

    changed = False
    probe_seeds: list[int | str] = [*range(10), *(f"{s}:l2" for s in range(10))]
    for s in probe_seeds:
        inst = reg.get_sub_kc_bank_spec(kid, seed=s)
        if inst is None:
            continue
        for raw_st, inst_st in zip(fixed.get("steps") or [], inst.steps):
            dm = raw_st.get("distractor_misconceptions")
            if not isinstance(dm, dict) or not dm:
                continue
            exp_raw = str(inst_st.expected_answer or "").strip()
            exp_no_dollar = exp_raw.strip("$ ")
            to_remove: list[str] = []
            for raw_k, inst_k in zip(list(dm.keys()), list((inst_st.distractor_misconceptions or {}).keys())):
                ik = str(inst_k).strip()
                if ik == exp_raw or (exp_no_dollar and ik.strip("$ ") == exp_no_dollar):
                    to_remove.append(raw_k)
                    continue
                # Check if grading expected_answer triggers this distractor misconception
                g = _grade_step_answer(
                    expected_answer=inst_st.expected_answer,
                    user_answer=inst_st.expected_answer,
                    answer_type=inst_st.answer_type or "short",
                    options=inst_st.options,
                    distractor_misconceptions={inst_k: dm[raw_k]},
                    step_checker=inst_st.checker,
                    kc_default_checker=kc_checker,
                    kc_default_plugin=kc_plugin,
                    subject_id=inst.subject_id,
                    prompt_zh=inst_st.prompt_zh,
                    language="zh",
                    quantity_kind=inst_st.quantity_kind,
                    enforce_target_unit=inst_st.enforce_target_unit,
                    unit_suffix=inst_st.unit_suffix,
                )
                if not g.is_correct or g.misconception_code == dm[raw_k]:
                    to_remove.append(raw_k)
            for rk in to_remove:
                dm.pop(rk, None)
                changed = True
    return fixed if changed else None


# ---------------------------------------------------------------------------
# Main Ingestion Orchestration
# ---------------------------------------------------------------------------


_FORCE_RESYNTHESIZE_UT_IDS: frozenset[str] = frozenset({"u_calc.u04.t05.s1"})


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


def run_univ_ingestion(
    *,
    input_dir: Path,
    output_dir: Path,
    full_symbolic: bool,
    seed_count: int,
    sync_atlas_metadata: bool,
    dry_run: bool = False,
) -> dict[str, Any]:
    atlas_meta = load_univ_atlas_meta()
    reg = get_atlas_registry()

    anchor_ids = {k for k, m in atlas_meta.items() if m.get("is_placement_anchor")}
    flagship_set = set(FLAGSHIP_48_UNIV_IDS)
    union_targets = anchor_ids | flagship_set

    upstream_specs = load_univ_upstream_seed_specs(input_dir)
    upstream_by_id = {str(s["sub_kc_id"]): s for s in upstream_specs}

    candidate_by_id: dict[str, dict[str, Any]] = {}
    for kid, raw in upstream_by_id.items():
        if kid not in atlas_meta:
            continue
        candidate_by_id[kid] = sanitize_univ_seed_spec(
            raw,
            atlas_meta,
            reg,
            is_union_target=(kid in union_targets),
        )

    missing_union = sorted(union_targets - set(candidate_by_id.keys()))
    if missing_union:
        raise RuntimeError(f"Missing University union targets from candidate specs: {missing_union}")

    kept_by_id: dict[str, dict[str, Any]] = {}
    dropped_non_union: list[tuple[str, list[str]]] = []
    failed_union: list[tuple[str, list[str]]] = []
    gate_runtime = StepScaffoldRuntime(registry=reg)

    for kid in sorted(candidate_by_id.keys()):
        spec = candidate_by_id[kid]
        kc = reg.get_kc(kid)
        is_union = kid in union_targets
        qg_errs, _ = _evaluate_univ_spec_qg(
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
        if qg_errs and all("unseen_transfer" in err for err in qg_errs):
            repaired_ut = mp._resynthesize_distinct_unseen_transfer(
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
                qg_errs_ut, _ = _evaluate_univ_spec_qg(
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
            pruned_spec = _prune_univ_variant_pool(
                kid,
                spec,
                reg,
                kc,
                gate_runtime,
                full_symbolic=full_symbolic,
                is_union=is_union,
            )
            if pruned_spec is not None:
                qg_errs_pruned, _ = _evaluate_univ_spec_qg(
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
                elif all("unseen_transfer" in err for err in qg_errs_pruned):
                    repaired_ut = mp._resynthesize_distinct_unseen_transfer(
                        kid,
                        pruned_spec,
                        reg,
                        atlas_meta,
                        {},
                        full_symbolic=full_symbolic,
                        seed_count=seed_count,
                        is_union_target=is_union,
                    )
                    if repaired_ut is not None:
                        spec_ut2 = deepcopy(pruned_spec)
                        spec_ut2["unseen_transfer"] = repaired_ut
                        qg_errs_ut2, _ = _evaluate_univ_spec_qg(
                            kid,
                            spec_ut2,
                            reg,
                            kc,
                            gate_runtime,
                            atlas_meta,
                            full_symbolic=full_symbolic,
                            seed_count=seed_count,
                            is_union=is_union,
                        )
                        if not qg_errs_ut2:
                            spec = spec_ut2
                            qg_errs = []

        if qg_errs:
            deduped_spec = _dedup_colliding_step_distractors(spec, reg, kc)
            if deduped_spec is not None:
                if is_union and kid in atlas_meta:
                    mp._ensure_union_misconceptions(deduped_spec, atlas_meta[kid])
                pruned_after = _prune_univ_variant_pool(
                    kid,
                    deduped_spec,
                    reg,
                    kc,
                    gate_runtime,
                    full_symbolic=full_symbolic,
                    is_union=is_union,
                )
                cand_spec = pruned_after if pruned_after is not None else deduped_spec
                qg_errs_dedup, _ = _evaluate_univ_spec_qg(
                    kid,
                    cand_spec,
                    reg,
                    kc,
                    gate_runtime,
                    atlas_meta,
                    full_symbolic=full_symbolic,
                    seed_count=seed_count,
                    is_union=is_union,
                )
                if not qg_errs_dedup:
                    spec = cand_spec
                    qg_errs = []

        # Non-union composite Chinese/multi-part final/step answers that pass QG-1/2/4/5 and self-grading
        # (with zero distractor collisions) use rubric_and_audit instead of single-expression SymPy proof.
        if (
            not is_union
            and qg_errs
            and spec.get("symbolic_proof_mode") == "sympy_proved"
            and all("self-proof failed" in err and "命中干扰项误区" not in err for err in qg_errs)
        ):
            rubric_spec = deepcopy(spec)
            rubric_spec["symbolic_proof_mode"] = "rubric_and_audit"
            if isinstance(rubric_spec.get("unseen_transfer"), dict):
                rubric_spec["unseen_transfer"]["symbolic_proof_mode"] = "rubric_and_audit"
            qg_errs_rubric, _ = _evaluate_univ_spec_qg(
                kid,
                rubric_spec,
                reg,
                kc,
                gate_runtime,
                atlas_meta,
                full_symbolic=full_symbolic,
                seed_count=seed_count,
                is_union=False,
            )
            if not qg_errs_rubric:
                spec = rubric_spec
                qg_errs = []

        if qg_errs:
            if is_union:
                failed_union.append((kid, qg_errs))
            else:
                dropped_non_union.append((kid, qg_errs))
        else:
            kept_by_id[kid] = spec

    # Deduplicate unseen_transfer.stem_zh (including out-of-batch banks; prioritize union targets first)
    seen_ut_stems: dict[str, str] = _load_out_of_batch_ut_stems(
        DEFAULT_OUTPUT_DIR,
        exclude_subjects=UNIV_SUBJECTS,
    )
    if output_dir.resolve() != DEFAULT_OUTPUT_DIR.resolve():
        for k_stem, k_owner in _load_out_of_batch_ut_stems(
            output_dir,
            exclude_subjects=UNIV_SUBJECTS,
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
        repaired_ut = mp._resynthesize_distinct_unseen_transfer(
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
        raise RuntimeError("Duplicate unseen_transfer stems across University union specs:\n" + "\n".join(dup_ut_errs[:20]))

    if failed_union:
        detail_lines = [f"  - {kid}: {errs[0]}" for kid, errs in failed_union]
        raise RuntimeError(
            f"{len(failed_union)} Flagship/Anchor University union Sub-KCs failed QG-1..5:\n"
            + "\n".join(detail_lines)
        )

    dollar_var_leaks = cb._scan_raw_dollar_var_leaks(kept_by_id)
    if dollar_var_leaks:
        raise RuntimeError(f"Detected JS template ${{var}} leaks in kept university specs: {dollar_var_leaks[:10]}")

    shards: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for kid in sorted(kept_by_id.keys()):
        parts = kid.split(".")
        shards[(parts[0], parts[1])].append(kept_by_id[kid])

    unit_counts: dict[str, int] = {}
    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)
        for sid in UNIV_SUBJECTS:
            subj_dir = output_dir / sid
            subj_dir.mkdir(parents=True, exist_ok=True)
            expected_files = {f"{unit_slug}.json" for (s, unit_slug) in shards if s == sid}
            for old_f in subj_dir.glob("u*.json"):
                if old_f.name not in expected_files:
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
            cb._atomic_write_json(bank_path, payload)
            unit_counts[uid] = len(spec_list)
    else:
        for (sid, unit_slug), spec_list in sorted(shards.items()):
            unit_counts[f"{sid}.{unit_slug}"] = len(spec_list)

    synced_changes = 0
    if sync_atlas_metadata and not dry_run:
        for sid in UNIV_SUBJECTS:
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
                    if len(text.encode("utf-8")) >= 60 * 1024:
                        raise RuntimeError(f"Atlas shard {uf} exceeds 60 KB ({len(text.encode('utf-8'))} B)")
                    uf.write_text(text, encoding="utf-8")

    # Reload registry & verify aggregate QG-1..6 on union + ALL-L2 QG-1..5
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
                mp._check_main_steps_self_grade_and_distractors(kid, l0_full, kc, mode_label="L0(post)", seed_label=s)
            )
            if s < 10:
                l2_broken.extend(_collect_univ_instantiated_text_integrity_errors(kid, l0_full, mode_label="L0(post)", seed_label=s))
                l2_broken.extend(_collect_univ_param_and_domain_errors(kid, raw_kept_spec, l0_full, mode_label="L0(post)", seed_label=s))
        post_l1_insts = [
            inst
            for s in range(10)
            if (inst := fresh_reg.get_sub_kc_bank_spec(kid, seed=s)) is not None
        ]
        for s, l1_item in enumerate(post_l1_insts):
            l2_broken.extend(_collect_univ_param_and_domain_errors(kid, raw_kept_spec, l1_item, mode_label="L1(post)", seed_label=s))
        main_step_grade_errs.extend(mp._check_hint2_sub_options_and_runtime(kid, post_l1_insts, runtime, max_seeds=10))
        raw_ut = raw_kept_spec.get("unseen_transfer")
        if isinstance(raw_ut, dict):
            ut_post = _normalize_raw_transfer_entry(raw_ut, atlas_kc_id=kid, subject_id=kc.subject_id)
            if ut_post is not None:
                l2_broken.extend(_collect_univ_param_and_domain_errors(kid, raw_kept_spec, ut_post, mode_label="unseen_transfer(post)", seed_label="static"))
        for s in range(l2_seed_count):
            l0_spec, _ = runtime._resolve_problem_spec(kid, mode="L0", seed=s)
            l2_spec, _ = runtime._resolve_problem_spec(kid, mode="L2", seed=s)
            l2_pairs_verified += 1
            if len(l2_spec.steps) < 2:
                l2_broken.append(f"{kid} seed={s}: len(steps)={len(l2_spec.steps)} < 2")
            if l2_spec.stem_zh.strip() == l0_spec.stem_zh.strip():
                l2_broken.append(f"{kid} seed={s}: L2 stem_zh equals L0 stem_zh")
            if mp._BOILERPLATE_TRANSFER_PREFIX in l2_spec.stem_zh:
                l2_broken.append(f"{kid} seed={s}: L2 stem_zh contains boilerplate prefix")
            raw_phs = mp._collect_instantiated_raw_placeholders(l2_spec)
            if raw_phs:
                l2_broken.append(f"{kid} seed={s}: raw placeholders {raw_phs}")
            l2_broken.extend(_collect_univ_instantiated_text_integrity_errors(kid, l2_spec, mode_label="L2(post)", seed_label=s))
            l2_broken.extend(_collect_univ_param_and_domain_errors(kid, raw_kept_spec, l2_spec, mode_label="L2(post)", seed_label=s))
            main_step_grade_errs.extend(mp._check_main_steps_self_grade_and_distractors(kid, l2_spec, kc, mode_label="L2(post)", seed_label=s))
            all_l2_insts.append(l2_spec)
            if kid in union_targets:
                union_l2_insts.append(l2_spec)

    if l2_broken:
        raise RuntimeError(f"{len(l2_broken)} L2 runtime pairs broken:\n" + "\n".join(l2_broken[:20]))
    if main_step_grade_errs:
        raise RuntimeError(f"{len(main_step_grade_errs)} main-step self-grade/distractor failures:\n" + "\n".join(main_step_grade_errs[:20]))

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
        "kept_total": len(kept_by_id),
        "kept_u_calc": sum(1 for k in kept_by_id if k.startswith("u_calc.")),
        "kept_u_linalg": sum(1 for k in kept_by_id if k.startswith("u_linalg.")),
        "kept_u_prob": sum(1 for k in kept_by_id if k.startswith("u_prob.")),
        "dropped_non_union": dropped_non_union,
        "flagships_kept": len(flagship_set & set(kept_by_id)),
        "anchors_kept": len(anchor_ids & set(kept_by_id)),
        "union_kept": len(union_targets & set(kept_by_id)),
        "unit_counts": unit_counts,
        "unit_files_written": len(shards),
        "synced_metadata_changes": synced_changes,
        "qg_passed": agg_report.passed,
        "l2_qg_passed": l2_agg_report.passed and all_l2_agg_report.passed,
        "l2_pairs_verified": l2_pairs_verified,
        "seed_count": seed_count,
        "dry_run": dry_run,
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ingest & QG-verify University S2B banks (u_calc, u_linalg, u_prob)")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--full-symbolic", action="store_true", default=False)
    parser.add_argument("--seeds", "--seed-count", dest="seeds", type=int, default=None)
    parser.add_argument("--no-sync-atlas-metadata", action="store_true", default=False)
    parser.add_argument("--sync-atlas-metadata", action="store_true", default=False)
    parser.add_argument("--dry-run", action="store_true", default=False)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    seed_count = args.seeds if args.seeds is not None else (25 if args.full_symbolic else 3)
    sync_meta = bool(args.sync_atlas_metadata and not args.no_sync_atlas_metadata)
    summary = run_univ_ingestion(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        full_symbolic=args.full_symbolic,
        seed_count=seed_count,
        sync_atlas_metadata=sync_meta,
        dry_run=args.dry_run,
    )
    print(
        f"[ingest_univ_s2b_bank] upstream={summary['upstream_count']} "
        f"kept={summary['kept_total']} "
        f"(u_calc={summary['kept_u_calc']}, u_linalg={summary['kept_u_linalg']}, u_prob={summary['kept_u_prob']}) "
        f"dropped_non_union={len(summary['dropped_non_union'])} "
        f"flagships={summary['flagships_kept']}/48 anchors={summary['anchors_kept']}/95 "
        f"union={summary['union_kept']}/129 units={summary['unit_files_written']} "
        f"synced={summary['synced_metadata_changes']} qg_passed={summary['qg_passed']} "
        f"l2_qg_passed={summary['l2_qg_passed']} l2_pairs={summary['l2_pairs_verified']} "
        f"seeds={summary['seed_count']} dry_run={summary['dry_run']}"
    )
    for uid, cnt in sorted(summary["unit_counts"].items()):
        print(f"  [unit] {uid}: {cnt}")
    for kid, errs in summary["dropped_non_union"]:
        print(f"  [dropped non-union] {kid}: {errs[0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
