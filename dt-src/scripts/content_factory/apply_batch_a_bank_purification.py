"""Batch A Bank Purification & Safe 91 Editorial-v2 Merge Script.

Applies deterministic 0-CCU purification across all 121 unit bank files under
``dt-src/deeptutor/learning/atlas/banks/**/*.json``:
1. Safe merge of strictly verified, net-improved ``editorial_polished_v2.jsonl`` entries
   (read-only source), preserving ``unseen_transfer``, step counts, and flagship invariants.
2. Local 1-line fix on ``h_bio.u05.t07.s3`` (and any residual cross-subject chem leak)
   -> 19/19 cross-subject chemistry leaks eliminated.
3. Targeted repair of 4 corrupted specs (``u_prob.u10.t06.s1``, ``j_chem.u09.t06.s1``,
   ``h_math.u02.t05.s2``, ``u_prob.u06.t07.s1``), LLM apology (``h_phys.u07.t04.s3``),
   and all LaTeX double subscripts/superscripts (``__`` / ``^^``).
4. Targeted repair + clean inline ``diagram_svg`` on the 4 screenshot items
   (``j_math.u06.t04.s2``, ``j_math.u06.t07.s1``, ``h_math.u07.t02.s2``, ``h_math.u07.t05.s2``),
   ``j_math.u06.t01.{s1,s2}``, and all 6 strict figure-reference items
   (``j_chem.u09.t05.s3``, ``j_math.u03.t01.s2``, ``j_math.u03.t05.s2``,
   ``j_math.u10.t01.s1``, ``j_phys.u10.t12.s1``, ``h_phys.u09.t05.s1``).
5. Bank-wide option spoiler sanitization (parentheticals, asymmetric parens, plaintext
   misconception leaks, and option collisions) with synchronized re-keying of
   ``expected_answer`` and ``distractor_misconceptions``.
6. Bank-wide ``normalize_spaced_inline_math()`` across all display text fields.
7. Full 50-seed validation of targeted and merged items via ``StepScaffoldProblemSpec``
   and ``_grade_step_answer``.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import sys
from typing import Any

_REPO_DT_SRC = Path(__file__).resolve().parents[2]
if str(_REPO_DT_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_DT_SRC))

from deeptutor.learning.atlas import get_atlas_registry
from deeptutor.learning.atlas.choice_sanitizer import (
    detect_option_spoiler_leak,
    normalize_spaced_inline_math,
    sanitize_student_choice_text,
)
from deeptutor.learning.atlas.loader import AtlasRegistry
from deeptutor.learning.atlas.quality_gate import run_quality_gate
from deeptutor.learning.models import StepScaffoldProblemSpec
from deeptutor.services.practice.card_quality import has_unbalanced_math_or_markdown
from deeptutor.services.practice.step_scaffold_runtime import (
    _grade_step_answer,
    _normalize_raw_transfer_entry,
    _prepare_problem_spec,
)

_BANKS_ROOT = _REPO_DT_SRC / "deeptutor" / "learning" / "atlas" / "banks"
_DEFAULT_EDITORIAL_PATH = Path(
    r"D:\Lucern-Dev-Forge\gpu_runs\s2c_content_v2\editorial_polished_v2.jsonl"
)

_CHEM_LEAK_SUBSTR = "混淆反应条件或忽略粒子守恒约束"

# Explicit blocklist: 66 50-seed hard failures + j_math.u08.t06.s1 + screenshot 4 +
# j_math.u06.t01.{s1,s2} + 6 figure-ref + 4 corrupted specs + 9 step-downgrade items
_EDITORIAL_BLOCKLIST: frozenset[str] = frozenset(
    {
        # Step-downgrade items (3-step -> 2-step)
        "j_math.u11.t03.s3",
        "j_math.u11.t04.s1",
        "j_math.u11.t06.s3",
        "j_math.u11.t09.s1",
        "j_math.u11.t10.s1",
        "j_math.u11.t13.s1",
        "j_math.u11.t13.s4",
        "j_phys.u07.t02.s2",
        "j_phys.u07.t08.s2",
        "j_phys.u07.t12.s2",
        "j_phys.u07.t13.s2",
        "j_chem.u04.t06.s2",
        "j_chem.u05.t01.s3",
        "j_chem.u05.t02.s3",
        "j_chem.u09.t09.s2",
        # 20 50-seed deep failures (7 placeholders + 9 grading + 4 duplicates)
        "h_bio.u05.t07.s3",
        "h_chem.u10.t07.s3",
        "j_chem.u05.t08.s3",
        "u_calc.u02.t01.s4",
        "u_calc.u04.t10.s3",
        "u_calc.u06.t01.s3",
        "u_linalg.u08.t09.s2",
        "h_chem.u06.t07.s4",
        "h_phys.u07.t10.s3",
        "j_math.u05.t03.s2",
        "j_phys.u11.t02.s2",
        "u_calc.u02.t02.s3",
        "u_linalg.u04.t02.s2",
        "u_linalg.u07.t12.s2",
        "u_prob.u03.t01.s2",
        "j_chem.u08.t06.s1",
        "j_math.u01.t09.s1",
        "j_math.u03.t03.s1",
        "j_math.u14.t02.s1",
        # Geometry paradox & targeted local fixes
        "j_math.u08.t06.s1",
        "j_math.u06.t04.s2",
        "j_math.u06.t07.s1",
        "h_math.u07.t02.s2",
        "h_math.u07.t05.s2",
        "j_math.u06.t01.s1",
        "j_math.u06.t01.s2",
        "j_chem.u09.t05.s3",
        "j_math.u03.t01.s2",
        "j_math.u03.t05.s2",
        "j_math.u10.t01.s1",
        "j_phys.u10.t12.s1",
        "h_phys.u09.t05.s1",
        "u_prob.u10.t06.s1",
        "j_chem.u09.t06.s1",
        "h_math.u02.t05.s2",
        "u_prob.u06.t07.s1",
        "h_phys.u07.t04.s3",
        # Editorial regressions caught by strict audit
        "h_phys.u10.t08.s1",
        "j_math.u06.t10.s2",
        "j_math.u12.t04.s2",
        "j_math.u13.t08.s2",
        "j_math.u14.t04.s2",
        "j_chem.u02.t01.s1",
        "j_chem.u05.t05.s2",
        "j_chem.u05.t06.s2",
        "h_phys.u04.t01.s3",
        "h_phys.u07.t08.s2",
        "h_phys.u11.t06.s2",
        "j_math.u11.t02.s3",
        "j_math.u14.t06.s3",
    }
)

_LATEX_CMD_BRACE_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|stackrel|underset|overset|binom|dbinom|tbinom)\{[^{}]*\}\{[^{}]*\}"
    r"|\\begin\{(?:array|tabular)\}\{[^{}]*\}"
    r"|\\(?:text|textsf|textbf|textit|sqrt(?:\[[^\[\]]*\])?|xrightarrow|xleftarrow|overrightarrow|overleftarrow|overbrace|underbrace|widehat|widetilde|boldsymbol|begin|end|mathrm|mathbf|mathit|mathbb|mathcal|overline|underline|vec|hat|bar|tilde|dot|ddot|left|right|color|boxed|cancel|operatorname|limits|pmod|bmod)\{[^{}]*\}"
    r"|[_^]\{[^{}]*\}"
    r"|\\\{[^{}]*\\\}"
    r"|\{\}(?=[_^])"
)
_RAW_PH_RE = re.compile(r"(?:\$\{[^{}]+\}|\{\{[^{}]*\}\}|\{[^{}]+\})")
_JS_TEMPLATE_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_PH_MATH_BOTH_RX = re.compile(
    r"(?<!\$)\$(?!\$)\s+([^\n$]*?\{[A-Za-z_][^{}$\n]*\}[^\n$]*?)\s+(?<!\$)\$(?!\$)"
)
_PH_MATH_LEFT_RX = re.compile(
    r"(?<!\$)\$(?!\$)\s+(\{[A-Za-z_][^{}$\n]*\}[^\n$]*?)(?<!\$)\$(?!\$)"
)
_PH_MATH_RIGHT_RX = re.compile(
    r"(?<!\$)\$(?!\$)([^\n$]*?\{[A-Za-z_][^{}$\n]*\})\s+(?<!\$)\$(?!\$)"
)
_SET_SC_MATH_RX = re.compile(
    r"\$\s*[WS]\s*=\s*\\\{\s*\([^\n$]*\\mid\s*\{sc\}\s*\\\}\s*\$"
)
_SC_IN_MATH_RX = re.compile(
    r"(?<!\$)\$(?!\$)([^\n$]*?)\{sc\}([^\n$]*?)(?<!\$)\$(?!\$)"
)


def _escape_js_template_var_math(text: str) -> str:
    if not text or "${" not in text:
        return text
    return _JS_TEMPLATE_VAR_RE.sub(r"$\\,{\1}", text)


def _repair_sc_split_math(text: str) -> str:
    if not text or "$" not in text or "{sc}" not in text:
        return text
    out = _SET_SC_MATH_RX.sub("「{sc}」", text)

    def _split_sc(m: re.Match[str]) -> str:
        before = m.group(1).strip()
        after = m.group(2).strip()
        parts: list[str] = []
        if before:
            parts.append(f"${before}$")
        parts.append("「{sc}」")
        if after:
            parts.append(f"${after}$")
        return "".join(parts)

    # Walk `$ ... $` spans respecting `$$...$$`, `\$`, and backticks so valid paired `$` spans aren't crossed
    res: list[str] = []
    i = 0
    n = len(out)
    while i < n:
        if out[i] == "\\" and i + 1 < n:
            res.append(out[i : i + 2])
            i += 2
            continue
        if out.startswith("$$", i):
            end = out.find("$$", i + 2)
            if end != -1:
                res.append(out[i : end + 2])
                i = end + 2
                continue
        if out[i] == "$":
            j = i + 1
            closed = -1
            while j < n and out[j] != "\n":
                if out[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if out[j] == "$":
                    closed = j
                    break
                j += 1
            if closed != -1:
                span = out[i : closed + 1]
                if "{sc}" in span:
                    res.append(_SC_IN_MATH_RX.sub(_split_sc, span))
                else:
                    res.append(span)
                i = closed + 1
                continue
        res.append(out[i])
        i += 1
    return "".join(res)


_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_PLACEHOLDER_ONLY_RX = re.compile(r"^\{[A-Za-z_][A-Za-z0-9_]*\}$")


def _repair_ctrl_and_backticks(text: str) -> str:
    if not text:
        return text
    s = text
    # Restore control-escaped LaTeX commands from unescaped JSON backslashes
    s = re.sub(r"\n(?=eq\b|u(?:\b|\$))", r"\\n", s)
    s = re.sub(r"\x07(?=ngle\b)", r"\\a", s)
    s = re.sub(r"\x08(?=ar\b|eta\b|inom\b|ig\b)", r"\\b", s)
    s = re.sub(r"\x0c(?=rac\b|orall\b)", r"\\f", s)
    s = re.sub(r"\t(?=ext\b|heta\b|imes\b|an\b|au\b|ilde\b|o(?:\b|\$))", r"\\t", s)
    s = _CTRL_CHARS_RE.sub("", s)
    # Remove literal newlines inside non-table inline strings or inside $...$ spans
    if "\n" in s and "$" in s:
        s = re.sub(
            r"(?<!\$)\$(?!\$)([^\n$]*\n[^$]*?)(?<!\$)\$(?!\$)",
            lambda m: "$" + re.sub(r"\s*\n\s*", " ", m.group(1)).strip() + "$",
            s,
        )
    # Left-to-right tokenizer: unwrap backtick-wrapped inline math / {placeholder} spans
    # without ever crossing code-span boundaries, and strip stray backticks inside `$...$`.
    if "`" in s:
        res: list[str] = []
        i = 0
        n = len(s)
        while i < n:
            if s.startswith("```", i):
                end = s.find("```", i + 3)
                if end != -1:
                    res.append(s[i : end + 3])
                    i = end + 3
                    continue
                res.append("```")
                i += 3
                continue
            if s[i] == "\\":
                res.append(s[i : i + 2])
                i += 2
                continue
            if s.startswith("$$", i):
                end = s.find("$$", i + 2)
                if end != -1:
                    res.append(s[i : end + 2])
                    i = end + 2
                    continue
                res.append("$$")
                i += 2
                continue
            if s[i] == "$":
                j = i + 1
                closed = -1
                while j < n and s[j] != "\n":
                    if s[j] == "\\" and j + 1 < n:
                        j += 2
                        continue
                    if s[j] == "$":
                        if j + 1 < n and s[j + 1] == "$":
                            break
                        closed = j
                        break
                    j += 1
                if closed != -1:
                    span = s[i : closed + 1]
                    if "`" in span:
                        res.append("$" + span[1:-1].replace("`", "") + "$")
                    else:
                        res.append(span)
                    i = closed + 1
                    continue
            if s[i] == "`":
                k = 1
                while i + k < n and s[i + k] == "`":
                    k += 1
                fence = "`" * k
                end = s.find(fence, i + k)
                if end != -1 and "\n" not in s[i + k : end]:
                    inner_code = s[i + k : end]
                    if inner_code.count("$") >= 2 or _PLACEHOLDER_ONLY_RX.fullmatch(inner_code.strip()):
                        res.append(inner_code)
                    else:
                        res.append(s[i : end + k])
                    i = end + k
                    continue
                res.append(fence)
                i += k
                continue
            res.append(s[i])
            i += 1
        s = "".join(res)
    return s


def _pre_tighten_placeholder_math(text: str) -> str:
    if not text:
        return text
    t = _repair_ctrl_and_backticks(text)
    if "$" not in t:
        return t
    t = _repair_sc_split_math(t)

    def _tight(m: re.Match[str]) -> str:
        inner = m.group(1).strip()
        if re.search(r"[。！？；]", inner):
            return m.group(0)
        return f"${inner}$"

    t = _PH_MATH_BOTH_RX.sub(_tight, t)
    t = _PH_MATH_LEFT_RX.sub(_tight, t)
    t = _PH_MATH_RIGHT_RX.sub(_tight, t)
    return t

_NON_DISPLAY_KEYS: frozenset[str] = frozenset(
    {
        "sub_kc_id",
        "subject_id",
        "unit_id",
        "topic_id",
        "problem_id",
        "atlas_kc_id",
        "step_id",
        "kc_id",
        "checker",
        "sub_checker",
        "verifier_checker",
        "answer_type",
        "sub_answer_type",
        "diagram_svg",
        "constraint",
        "angle",
        "tier",
        "kp_type",
        "symbolic_proof_mode",
        "template_quality",
        "variant_family",
        "unit_suffix",
        "quantity_kind",
        "kind",
        "key",
        "is_correct",
        "misconception_code",
        "mode",
        "recommended_variant_mode",
        "proof_mode",
        "course_phase",
        "semester_hint",
        "kaoyan_tracks",
        "id",
    }
)


def _find_unreplaced_phs(text: str) -> list[str]:
    if not text or "{" not in text:
        return []
    cur = text
    for _ in range(6):
        nxt = _LATEX_CMD_BRACE_RE.sub("", cur)
        if nxt == cur:
            break
        cur = nxt
    return _RAW_PH_RE.findall(cur)


def _is_chem_leak(sp: dict[str, Any]) -> bool:
    return sp.get("subject_id") not in ("j_chem", "h_chem") and _CHEM_LEAK_SUBSTR in json.dumps(
        sp, ensure_ascii=False
    )


def _all_vp_keys(sp: dict[str, Any]) -> set[str]:
    vp = sp.get("variant_pool")
    keys: set[str] = set()
    if isinstance(vp, dict):
        if isinstance(vp.get("params"), dict):
            keys.update(str(k) for k in vp["params"])
        if isinstance(vp.get("derived"), dict):
            keys.update(str(k) for k in vp["derived"])
    elif isinstance(vp, list) and vp and isinstance(vp[0], dict):
        for k in vp[0]:
            if k not in (
                "derived",
                "constraint",
                "scenarios",
                "params",
                "sc",
                "ok",
                "w1",
                "w2",
                "w3",
                "opt_ok",
                "opt_w1",
                "opt_w2",
                "opt_w3",
            ):
                keys.add(str(k))
        if isinstance(vp[0].get("derived"), dict):
            keys.update(str(k) for k in vp[0]["derived"])
    return keys


def _unused_stem_cnt(sp: dict[str, Any]) -> int:
    vp = sp.get("variant_pool")
    keys: set[str] = set()
    if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
        keys.update(str(k) for k in vp["params"])
    elif isinstance(vp, list) and vp and isinstance(vp[0], dict):
        keys.update(
            str(k)
            for k in vp[0]
            if k
            not in (
                "derived",
                "constraint",
                "scenarios",
                "params",
                "sc",
                "ok",
                "w1",
                "w2",
                "w3",
                "opt_ok",
                "opt_w1",
                "opt_w2",
                "opt_w3",
            )
        )
    stem = str(sp.get("stem_zh_template") or sp.get("stem_zh") or "")
    return sum(1 for k in keys if f"{{{k}}}" not in stem)


def _unused_all_txt(sp: dict[str, Any]) -> int:
    keys = _all_vp_keys(sp)
    if not keys:
        return 0
    txt = json.dumps(
        [
            sp.get("stem_zh_template") or sp.get("stem_zh") or "",
            sp.get("final_answer_template") or sp.get("final_answer") or "",
            sp.get("steps") or [],
            sp.get("eedi_choices") or [],
        ],
        ensure_ascii=False,
    )
    return sum(1 for k in keys if f"{{{k}}}" not in txt)


def _is_meta1(sp: dict[str, Any]) -> bool:
    steps = sp.get("steps") or []
    if not steps:
        return False
    opts = steps[0].get("options")
    vals = " ".join(
        str(v) for v in (opts.values() if isinstance(opts, dict) else (opts or []))
    )
    return "核查" in vals and ("忽略" in vals or "仅凭" in vals)


def _is_bp(sp: dict[str, Any]) -> bool:
    stem = str(sp.get("stem_zh_template") or sp.get("stem_zh") or "")
    return "「{sc}」" in stem or "「{ctx}」" in stem


def _normalize_ed_spec_to_bank_schema(
    e_raw: dict[str, Any], b_raw: dict[str, Any]
) -> dict[str, Any]:
    payload = copy.deepcopy(e_raw)
    kid = str(b_raw["sub_kc_id"])
    sid = str(b_raw["subject_id"])
    payload["sub_kc_id"] = kid
    payload["subject_id"] = sid
    payload["atlas_kc_id"] = str(b_raw.get("atlas_kc_id") or kid)
    payload["problem_id"] = str(b_raw.get("problem_id") or f"bank_{kid.replace('.', '_')}")
    payload["difficulty_b"] = float(b_raw.get("difficulty_b", 0.0))
    payload["supports_unseen_transfer"] = bool(b_raw.get("supports_unseen_transfer", True))
    payload["variant_family"] = str(b_raw.get("variant_family") or "pre")
    payload["template_quality"] = "dedicated_verified"
    for meta_k in (
        "name_zh",
        "kaoyan_tracks",
        "semester_hint",
        "global_semester_order",
        "course_phase",
    ):
        if meta_k in b_raw and not payload.get(meta_k):
            payload[meta_k] = copy.deepcopy(b_raw[meta_k])

    for idx, st in enumerate(payload.get("steps") or [], start=1):
        st.setdefault("step_index", idx)
        st.setdefault("kc_id", kid)
        st.setdefault("quantity_kind", "default")
        st.setdefault("enforce_target_unit", False)
        st.setdefault("unit_suffix", None)
        for h in st.get("hints") or []:
            if "prompt_zh" not in h and "text_zh" in h:
                h["prompt_zh"] = h["text_zh"]
            h.setdefault("quantity_kind", "default")
            h.setdefault("enforce_target_unit", False)
            h.setdefault("unit_suffix", None)

    if b_raw.get("unseen_transfer"):
        payload["unseen_transfer"] = copy.deepcopy(b_raw["unseen_transfer"])
    return payload


def _instantiate_from_raw(raw_spec: dict[str, Any], seed: int) -> StepScaffoldProblemSpec | None:
    kid = raw_spec["sub_kc_id"]
    payload = copy.deepcopy(raw_spec)
    params: dict[str, Any] = {}
    raw_env: dict[str, Any] = {}
    vp = payload.get("variant_pool")
    if vp is not None:
        params, raw_env = AtlasRegistry._instantiate_variant_pool(kid, vp, seed=seed)
    if "stem_zh" not in payload and ("stem_zh_template" in payload or "stem_zh_template" in params):
        stem_tmpl = str(params.get("stem_zh_template") or payload.get("stem_zh_template") or "")
        payload["stem_zh"] = AtlasRegistry._format_bank_template_text(stem_tmpl, params, raw_env)
    elif params and isinstance(payload.get("stem_zh"), str):
        payload["stem_zh"] = AtlasRegistry._format_bank_template_text(
            payload["stem_zh"], params, raw_env
        )
    if params and isinstance(payload.get("stem_en"), str):
        payload["stem_en"] = AtlasRegistry._format_bank_template_text(
            payload["stem_en"], params, raw_env
        )
    if "final_answer" not in payload and (
        "final_answer_template" in payload or "final_answer_template" in params
    ):
        ft = str(params.get("final_answer_template") or payload.get("final_answer_template") or "")
        payload["final_answer"] = AtlasRegistry._format_bank_template_text(ft, params, raw_env)
    elif params and isinstance(payload.get("final_answer"), str):
        payload["final_answer"] = AtlasRegistry._format_bank_template_text(
            payload["final_answer"], params, raw_env
        )
    if params:
        for lf in ("final_options", "concept_rubric"):
            if isinstance(payload.get(lf), list):
                payload[lf] = AtlasRegistry._format_bank_nested(payload[lf], params, raw_env)
    raw_steps = payload.get("steps")
    if isinstance(raw_steps, list):
        norm_steps = []
        for s_idx, rs in enumerate(raw_steps, start=1):
            sc = dict(rs)
            sc.setdefault("step_index", s_idx)
            if isinstance(sc.get("hints"), list):
                nh = []
                for h in sc["hints"]:
                    hc = dict(h)
                    if "prompt_zh" not in hc and "text_zh" in hc:
                        hc["prompt_zh"] = hc["text_zh"]
                    nh.append(hc)
                sc["hints"] = nh
            if params:
                sc = AtlasRegistry._format_bank_nested(sc, params, raw_env)
            norm_steps.append(sc)
        payload["steps"] = norm_steps
    try:
        return StepScaffoldProblemSpec.model_validate(payload)
    except Exception:
        return None


def _validate_raw_spec_50seeds(
    raw_spec: dict[str, Any],
    reg: AtlasRegistry,
    *,
    seeds: int = 50,
    check_spoilers: bool = False,
) -> tuple[bool, str]:
    kid = str(raw_spec["sub_kc_id"])
    kc = reg.get_kc_or_none(kid)
    kc_checker = str((kc.verifier_binding or {}).get("checker") or "") if kc else ""
    kc_plugin = str((kc.verifier_binding or {}).get("plugin") or "") if kc else ""

    ut_raw = raw_spec.get("unseen_transfer")
    if not isinstance(ut_raw, dict):
        return False, "missing_unseen_transfer"
    ut_spec = _normalize_raw_transfer_entry(
        ut_raw, atlas_kc_id=kid, subject_id=raw_spec["subject_id"]
    )
    if ut_spec is None or len(ut_spec.steps) < 2:
        return False, "invalid_unseen_transfer"

    specs_to_check: list[tuple[str, StepScaffoldProblemSpec]] = [("ut", ut_spec)]
    for s in range(seeds):
        sp = _instantiate_from_raw(raw_spec, s)
        if sp is None:
            return False, f"model_validate_failed_seed_{s}"
        specs_to_check.append((f"s{s}", sp))

    for lbl, sp in specs_to_check:
        if has_unbalanced_math_or_markdown(sp.stem_zh):
            return False, f"unbalanced_math_{lbl}"
        prep, _ = _prepare_problem_spec(sp, seed=lbl)
        if has_unbalanced_math_or_markdown(prep.stem_zh):
            return False, f"unbalanced_math_prep_{lbl}"
        for st in prep.steps:
            texts = [
                prep.stem_zh,
                prep.final_answer,
                st.prompt_zh,
                st.action_zh,
                st.why_zh,
                st.expected_answer,
            ]
            for h in st.hints:
                texts.extend([h.prompt_zh, h.sub_expected])
            if isinstance(st.options, dict):
                texts.extend(st.options.values())
            elif isinstance(st.options, list):
                texts.extend(st.options)
            for t in texts:
                ts = str(t or "")
                if "{{" in ts:
                    return False, f"double_brace_{lbl}_{st.step_id}"
                if "$" in ts and has_unbalanced_math_or_markdown(ts):
                    return False, f"unbalanced_math_{lbl}_{st.step_id}"
                phs = _find_unreplaced_phs(ts)
                if phs:
                    return False, f"unreplaced_ph_{lbl}_{st.step_id}:{phs[0]}"

            if isinstance(st.options, dict) and st.options:
                keys = list(st.options.keys())
                vals = [str(st.options[k]).strip() for k in keys]
                if any(not v for v in vals) or len(set(v.casefold() for v in vals)) != len(vals):
                    return False, f"dup_or_empty_opts_{lbl}_{st.step_id}"
                if check_spoilers:
                    c_idx = keys.index(st.expected_answer) if st.expected_answer in keys else -1
                    leaks = detect_option_spoiler_leak(vals, c_idx, lang="zh")
                    if leaks:
                        return False, f"spoiler_{lbl}_{st.step_id}:{leaks[0]}"
            elif isinstance(st.options, list) and st.options:
                vals = [str(v).strip() for v in st.options]
                if any(not v for v in vals) or len(set(v.casefold() for v in vals)) != len(vals):
                    return False, f"dup_or_empty_opts_{lbl}_{st.step_id}"
                if check_spoilers:
                    c_idx = vals.index(st.expected_answer) if st.expected_answer in vals else -1
                    leaks = detect_option_spoiler_leak(vals, c_idx, lang="zh")
                    if leaks:
                        return False, f"spoiler_{lbl}_{st.step_id}:{leaks[0]}"

            g_ok = _grade_step_answer(
                expected_answer=st.expected_answer,
                user_answer=st.expected_answer,
                answer_type=st.answer_type,
                options=st.options,
                distractor_misconceptions=st.distractor_misconceptions,
                step_checker=st.checker,
                kc_default_checker=kc_checker,
                kc_default_plugin=kc_plugin,
                subject_id=prep.subject_id,
                prompt_zh=st.prompt_zh,
                language="zh",
                quantity_kind=st.quantity_kind,
                enforce_target_unit=st.enforce_target_unit,
                unit_suffix=st.unit_suffix,
            )
            if not g_ok.is_correct:
                return False, f"pos_grade_fail_{lbl}_{st.step_id}:{st.expected_answer!r}"

            for dk in st.distractor_misconceptions or {}:
                g_bad = _grade_step_answer(
                    expected_answer=st.expected_answer,
                    user_answer=dk,
                    answer_type=st.answer_type,
                    options=st.options,
                    distractor_misconceptions=st.distractor_misconceptions,
                    step_checker=st.checker,
                    kc_default_checker=kc_checker,
                    kc_default_plugin=kc_plugin,
                    subject_id=prep.subject_id,
                    prompt_zh=st.prompt_zh,
                    language="zh",
                    quantity_kind=st.quantity_kind,
                    enforce_target_unit=st.enforce_target_unit,
                    unit_suffix=st.unit_suffix,
                )
                if g_bad.is_correct:
                    return False, f"neg_grade_fail_{lbl}_{st.step_id}:dk={dk!r}"

            for h in st.hints:
                if isinstance(h.sub_options, dict) and h.sub_options:
                    skeys = list(h.sub_options.keys())
                    svals = [str(h.sub_options[k]).strip() for k in skeys]
                    if any(not v for v in svals) or len(set(v.casefold() for v in svals)) != len(svals):
                        return False, f"dup_or_empty_sub_opts_{lbl}_{st.step_id}_h{h.level}"
                    if check_spoilers:
                        sc_idx = skeys.index(h.sub_expected) if h.sub_expected in skeys else -1
                        sleaks = detect_option_spoiler_leak(svals, sc_idx, lang="zh")
                        if sleaks:
                            return False, f"sub_spoiler_{lbl}_{st.step_id}_h{h.level}:{sleaks[0]}"
                elif isinstance(h.sub_options, list) and h.sub_options:
                    svals = [str(v).strip() for v in h.sub_options]
                    if any(not v for v in svals) or len(set(v.casefold() for v in svals)) != len(svals):
                        return False, f"dup_or_empty_sub_opts_{lbl}_{st.step_id}_h{h.level}"
                    if check_spoilers:
                        sc_idx = svals.index(h.sub_expected) if h.sub_expected in svals else -1
                        sleaks = detect_option_spoiler_leak(svals, sc_idx, lang="zh")
                        if sleaks:
                            return False, f"sub_spoiler_{lbl}_{st.step_id}_h{h.level}:{sleaks[0]}"
                if h.level == 2 and h.sub_expected:
                    gh = _grade_step_answer(
                        expected_answer=h.sub_expected,
                        user_answer=h.sub_expected,
                        answer_type=h.sub_answer_type or "short",
                        options=h.sub_options,
                        distractor_misconceptions={},
                        step_checker=h.sub_checker,
                        kc_default_checker=kc_checker,
                        kc_default_plugin=kc_plugin,
                        subject_id=prep.subject_id,
                        prompt_zh=h.prompt_zh,
                        language="zh",
                        quantity_kind=h.quantity_kind,
                        enforce_target_unit=h.enforce_target_unit,
                        unit_suffix=h.unit_suffix,
                    )
                    if not gh.is_correct:
                        return False, f"hint2_fail_{lbl}_{st.step_id}:{h.sub_expected!r}"
    return True, "ok"


_DIGIT_PARAM_CONCAT_RE = re.compile(r"(\d)\{([A-Za-z_][A-Za-z0-9_]*)\}")
_ADJ_PARAM_CONCAT_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}\{([A-Za-z_][A-Za-z0-9_]*)\}")
_TWO_ARG_LATEX_PREFIX_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|binom|dbinom|tbinom|stackrel|underset|overset|xleftarrow|xrightarrow)$"
)
_HYG_UNIT_TEX_RE = re.compile(r"\\(?:text|mathrm|mathbf|operatorname)\{[^{}]*\}")
_HYG_NUM_CMD_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|sqrt(?:\[[^\[\]]*\])?|times|cdot|div|pi|left|right|pm|mp|approx|infty)(?![A-Za-z])"
)
_HYG_REL_OP_RE = re.compile(r"(?:<=|>=|!=|==|[=<>]|\\(?:le|ge|leq|geq|neq|approx|sim)(?![A-Za-z]))")
_HYG_MULTI_SEP_RE = re.compile(r"[，,;]|和")
_HYG_GREEK_RE = re.compile(
    r"\\(?:alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|lambda|mu|nu|xi|"
    r"rho|sigma|tau|upsilon|phi|varphi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Phi|Psi|Omega)(?![A-Za-z])"
)
_HYG_TRAIL_UNIT_RE = re.compile(
    r"(?:\s+(?:mol/L|kJ/mol|g/mol|个/mL|m/s\^?2?|km/s|km/h|cm/s|rad/s|kg\\cdot m/s|kg|mg|ug|g|mL|L|kPa|MPa|Pa|pm|nm|mm|cm|km|m|s|h|min|N|kJ|J|W|mV|V|A|Hz|K|mol|eV|MeV|C|T|Wb|H|F|deg|rad|\\Omega))\s*$",
    re.IGNORECASE,
)


_VEC_PARAM_RE = re.compile(r"\\vec\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _extract_all_and_numeric_vp_keys(raw_spec: dict[str, Any]) -> tuple[set[str], set[str]]:
    vp = raw_spec.get("variant_pool")
    all_keys: set[str] = set()
    num_keys: set[str] = set()

    def _is_num(val: Any) -> bool:
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return True
        if isinstance(val, str):
            sv = val.strip()
            return bool(
                sv
                and "$" not in sv
                and not re.search(r"[\u4e00-\u9fff]", sv)
                and (re.fullmatch(r"[-+]?\d+(?:\.\d+)?", sv) or re.fullmatch(r"[A-Za-z0-9_+\-*/().\s]+", sv))
            )
        return False

    if isinstance(vp, dict):
        for sec in ("params", "derived"):
            sec_d = vp.get(sec)
            if isinstance(sec_d, dict):
                for k, v in sec_d.items():
                    sk = str(k)
                    all_keys.add(sk)
                    sample = v[0] if isinstance(v, list) and v else v
                    if sk not in {"sc", "ok"} and _is_num(sample):
                        num_keys.add(sk)
        for sc in vp.get("scenarios") or []:
            if isinstance(sc, dict):
                for k, v in sc.items():
                    sk = str(k)
                    all_keys.add(sk)
                    if sk not in {"sc", "ok"} and _is_num(v):
                        num_keys.add(sk)
    elif isinstance(vp, list):
        for row in vp:
            if isinstance(row, dict):
                for k, v in row.items():
                    if k == "derived" and isinstance(v, dict):
                        for dk, dv in v.items():
                            all_keys.add(str(dk))
                            if _is_num(dv):
                                num_keys.add(str(dk))
                    else:
                        sk = str(k)
                        all_keys.add(sk)
                        if sk not in {"sc", "ok"} and _is_num(v):
                            num_keys.add(sk)
    return all_keys, num_keys


def _has_raw_param_concat(raw_spec: dict[str, Any]) -> bool:
    all_keys, num_keys = _extract_all_and_numeric_vp_keys(raw_spec)
    if not all_keys and not num_keys:
        return False

    def _walk(obj: Any) -> bool:
        if isinstance(obj, str):
            for m in _DIGIT_PARAM_CONCAT_RE.finditer(obj):
                if m.group(2) in num_keys:
                    return True
            for m in _ADJ_PARAM_CONCAT_RE.finditer(obj):
                if (m.group(1) in num_keys or m.group(2) in num_keys) and not _TWO_ARG_LATEX_PREFIX_RE.search(
                    obj[: m.start()]
                ):
                    return True
            for m in _VEC_PARAM_RE.finditer(obj):
                if m.group(1) in all_keys:
                    return True
            return False
        if isinstance(obj, list):
            return any(_walk(x) for x in obj)
        if isinstance(obj, dict):
            return any((isinstance(k, str) and _walk(k)) or _walk(v) for k, v in obj.items())
        return False

    return any(
        _walk(raw_spec[fld])
        for fld in ("stem_zh_template", "final_answer_template", "steps", "eedi_choices", "final_options")
        if raw_spec.get(fld) is not None
    )


_SINGLE_ALPHA_RE = re.compile(r"(?<![A-Za-z_])[A-Za-z](?![A-Za-z0-9_])")
_TPL_BRACED_VAR_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")
_FRAC_SQRT_CMD_RE = re.compile(r"\\(?:frac|dfrac|tfrac|sqrt(?:\[[^\[\]]*\])?)(?![a-zA-Z])")


def _extract_param_letters(raw_spec: dict[str, Any]) -> set[str]:
    vp = raw_spec.get("variant_pool")
    letters: set[str] = set()
    if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
        letters.update(str(k) for k in vp["params"] if len(str(k)) == 1 and str(k).isalpha())
    elif isinstance(vp, list):
        for row in vp:
            if isinstance(row, dict):
                letters.update(str(k) for k in row if len(str(k)) == 1 and str(k).isalpha())
    return letters


def _strip_latex_units_for_hygiene(txt: str) -> str:
    s = _HYG_UNIT_TEX_RE.sub(" ", str(txt or ""))
    s = _HYG_TRAIL_UNIT_RE.sub(" ", s)
    s = re.sub(
        r"(?<=\d)\s*(?:mol/L|kJ/mol|g/mol|个/mL|m/s\^?2?|km/s|km/h|cm/s|rad/s|kg\\cdot m/s|kg|mg|ug|g|mL|L|kPa|MPa|Pa|pm|nm|mm|cm|km|m|s|h|min|N|kJ|J|W|mV|V|A|Hz|K|mol|eV|MeV|C|T|Wb|H|F|deg|rad)\b",
        " ",
        s,
    )
    return re.sub(r"\\[A-Za-z]+", " ", s)


def _passes_numeric_hygiene(raw_spec: dict[str, Any], specs: list[StepScaffoldProblemSpec]) -> bool:
    param_letters = _extract_param_letters(raw_spec)
    vp = raw_spec.get("variant_pool")
    derived_dict = vp.get("derived") if isinstance(vp, dict) and isinstance(vp.get("derived"), dict) else None
    if derived_dict and param_letters:
        for dv in derived_dict.values():
            if isinstance(dv, str) and _FRAC_SQRT_CMD_RE.search(dv):
                no_braces = _TPL_BRACED_VAR_RE.sub(" ", dv)
                toks = set(_SINGLE_ALPHA_RE.findall(_strip_latex_units_for_hygiene(no_braces)))
                if toks & param_letters:
                    return False

    for sp_obj in specs:
        last_at = str(sp_obj.steps[-1].answer_type or "") if sp_obj.steps else ""
        ans_check_fields: list[tuple[str, Any]] = []
        if not sp_obj.final_options and last_at in {"symbolic", "numeric", "equation"}:
            ans_check_fields.append((str(sp_obj.final_answer or ""), None))
        for st in sp_obj.steps:
            if st.answer_type in {"symbolic", "numeric", "equation"}:
                ans_check_fields.append((str(st.expected_answer or ""), st))
            if st.answer_type != "numeric":
                continue
            s_val = str(st.expected_answer or "").strip().strip("$").strip()
            s_val = _HYG_UNIT_TEX_RE.sub(" ", s_val)
            s_val = _HYG_TRAIL_UNIT_RE.sub(" ", s_val)
            s_val = re.sub(r"(?<=\d)[eE][+-]?\d+", "", s_val)
            s_val = _HYG_NUM_CMD_RE.sub(" ", s_val)
            s_val = re.sub(
                r"(?<=\d)\s+[A-Za-z]{1,4}(?:\^[0-9]+)?(?:\s*/\s*[A-Za-z]{1,4}(?:\^[0-9]+)?)?\s*$",
                "",
                s_val,
            )
            if (
                _HYG_REL_OP_RE.search(s_val)
                or _HYG_MULTI_SEP_RE.search(s_val)
                or _HYG_GREEK_RE.search(s_val)
                or "*" in s_val
                or re.search(r"[A-Za-z]", s_val)
            ):
                return False
        if param_letters:
            stem_txt = str(sp_obj.stem_zh or "")
            stem_syms = set(_SINGLE_ALPHA_RE.findall(re.sub(r"\\[A-Za-z]+", " ", stem_txt)))
            for val, st_obj in ans_check_fields:
                toks = set(_SINGLE_ALPHA_RE.findall(_strip_latex_units_for_hygiene(val)))
                leaked = toks & param_letters
                if not leaked:
                    continue
                if not leaked.issubset(stem_syms):
                    return False
                if not (
                    st_obj is not None
                    and st_obj.step_index < len(sp_obj.steps)
                    and st_obj.answer_type == "symbolic"
                ):
                    return False
    return True


def _merge_editorial_v2(
    banks_by_id: dict[str, dict[str, Any]],
    editorial_path: Path,
    reg: AtlasRegistry,
) -> list[str]:
    if not editorial_path.is_file():
        return []
    ed_by_id: dict[str, dict[str, Any]] = {}
    for line in editorial_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            ed_by_id[str(row["sub_kc_id"])] = row["spec"]

    merged_ids: list[str] = []
    for kid in sorted(banks_by_id):
        if kid in _EDITORIAL_BLOCKLIST:
            continue
        e_raw = ed_by_id.get(kid)
        if not e_raw:
            continue
        b_raw = banks_by_id[kid]

        # Step count preservation gate
        if len(e_raw.get("steps") or []) < len(b_raw.get("steps") or []):
            continue

        b_bp, e_bp = _is_bp(b_raw), _is_bp(e_raw)
        if not b_bp and e_bp:
            continue

        b_cl, e_cl = _is_chem_leak(b_raw), _is_chem_leak(e_raw)
        b_up, e_up = _unused_stem_cnt(b_raw), _unused_stem_cnt(e_raw)
        b_ua, e_ua = _unused_all_txt(b_raw), _unused_all_txt(e_raw)
        b_m, e_m = _is_meta1(b_raw), _is_meta1(e_raw)

        # Must fix a concrete structural defect without introducing unused params
        fixes_chem = b_cl and not e_cl
        fixes_up = (b_up >= 3 and e_up < b_up and e_ua <= b_ua) or (
            b_ua >= 3 and e_ua < b_ua
        )
        fixes_meta = b_m and not e_m
        fixes_bp = b_bp and not e_bp

        if not (fixes_chem or fixes_up or fixes_meta or fixes_bp):
            continue
        if e_ua > b_ua and e_ua >= 3:
            continue

        # Preserve misconception code diversity (never drop below 3 distinct misconceptions if baseline has >= 3)
        b_misc = {
            str(mv).strip()
            for st in (b_raw.get("steps") or [])
            for mv in (st.get("distractor_misconceptions") or {}).values()
            if str(mv).strip()
        }
        e_misc = {
            str(mv).strip()
            for st in (e_raw.get("steps") or [])
            for mv in (st.get("distractor_misconceptions") or {}).values()
            if str(mv).strip()
        }
        if len(b_misc) >= 3 and len(e_misc) < 3:
            continue

        norm_e = _normalize_ed_spec_to_bank_schema(e_raw, b_raw)
        # Preserve clean stem_zh_template on h_bio.u12.t01.s2 (avoid `$ N = $ 37 C $ $`)
        if kid == "h_bio.u12.t01.s2":
            norm_e["stem_zh_template"] = b_raw.get("stem_zh_template", norm_e.get("stem_zh_template"))
        # Clean u_calc.u12.t06.s3 scenario 2 parenthetical so choice sanitization stays unique
        if kid == "u_calc.u12.t06.s3":
            _fix_u_calc_u12_t06_s3(norm_e)

        cand = copy.deepcopy(norm_e)
        if cand.get("subject_id") not in ("j_chem", "h_chem") and _CHEM_LEAK_SUBSTR in json.dumps(
            cand, ensure_ascii=False
        ):
            _replace_str_recursive(
                cand,
                _CHEM_LEAK_SUBSTR,
                "未先核对核心概念前提与边界条件即直接套用结论",
            )
        _sanitize_spec_options_and_rekey(cand)
        cand = _normalize_display_fields_recursive(cand)

        if _has_raw_param_concat(cand) and not _has_raw_param_concat(b_raw):
            continue

        ok, _ = _validate_raw_spec_50seeds(cand, reg, seeds=50, check_spoilers=True)
        if not ok:
            continue

        sp_e_list = [sp for s in range(5) if (sp := _instantiate_from_raw(cand, s)) is not None]
        sp_b0 = _instantiate_from_raw(b_raw, 0)
        if len(sp_e_list) < 5:
            continue
        if not _passes_numeric_hygiene(cand, sp_e_list):
            continue
        rep_e = run_quality_gate(
            items=sp_e_list,
            registry=reg,
            html_templates=(),
            full_symbolic=True,
            seed_count=1,
            stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
        )
        if not rep_e.passed:
            if sp_b0 is None:
                continue
            rep_b = run_quality_gate(
                items=[sp_b0],
                registry=reg,
                html_templates=(),
                full_symbolic=True,
                seed_count=1,
                stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5"),
            )
            if rep_b.passed:
                continue

        banks_by_id[kid] = norm_e
        merged_ids.append(kid)

    return merged_ids


def _fix_u_calc_u12_t06_s3(sp: dict[str, Any]) -> None:
    vp = sp.get("variant_pool")
    if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
        for sc in vp["scenarios"]:
            if not isinstance(sc, dict):
                continue
            if sc.get("ok") == "通项趋零 $ \\lim u_n = 0 $ 是级数收敛的必要条件，但非充分条件（如调和级数 $ \\sum \\frac{1}{n} $ 发散）":
                sc["ok"] = "通项趋零 $\\lim u_n = 0$ 是级数收敛的必要条件，但非充分条件，例如调和级数 $\\sum \\frac{1}{n}$ 发散"
            if sc.get("w2") == "通项趋零 $ \\lim u_n = 0 $ 是级数收敛的必要条件，但非充分条件（如调和级数 $ \\sum \\frac{1}{n} $ 收敛）":
                sc["w2"] = "通项趋零 $\\lim u_n = 0$ 是级数收敛的必要条件，但非充分条件，例如调和级数 $\\sum \\frac{1}{n}$ 收敛"


def _fix_chem_leaks_locally(banks_by_id: dict[str, dict[str, Any]]) -> list[str]:
    fixed: list[str] = []
    # Local 1-line fix for h_bio.u05.t07.s3 (and fallback for any remaining non-chem spec)
    bio_sp = banks_by_id.get("h_bio.u05.t07.s3")
    if bio_sp is not None:
        vp = bio_sp.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
            for sc in vp["scenarios"]:
                if isinstance(sc, dict) and sc.get("w3") == _CHEM_LEAK_SUBSTR:
                    sc["w3"] = "未发生交叉互换，配子中带标的基因位点数固定为 2 个"
                    fixed.append("h_bio.u05.t07.s3")

    for kid, sp in banks_by_id.items():
        if sp.get("subject_id") in ("j_chem", "h_chem"):
            continue
        if _CHEM_LEAK_SUBSTR in json.dumps(sp, ensure_ascii=False):
            # Replace recursively with subject-appropriate misconception
            _replace_str_recursive(
                sp,
                _CHEM_LEAK_SUBSTR,
                "未先核对核心概念前提与边界条件即直接套用结论",
            )
            if kid not in fixed:
                fixed.append(kid)
    return fixed


def _replace_str_recursive(obj: Any, old: str, new: str) -> None:
    if isinstance(obj, list):
        for i, item in enumerate(obj):
            if isinstance(item, str) and old in item:
                obj[i] = item.replace(old, new)
            else:
                _replace_str_recursive(item, old, new)
    elif isinstance(obj, dict):
        for k, v in list(obj.items()):
            if isinstance(v, str) and old in v:
                obj[k] = v.replace(old, new)
            else:
                _replace_str_recursive(v, old, new)


# ---------------------------------------------------------------------------
# Targeted Fixes: 4 Corrupted Specs + LLM Apology + 4 Screenshot Items +
#                 j_math.u06.t01.{s1,s2} + 6 Strict Figure-Ref Items
# ---------------------------------------------------------------------------


def _svg_wrap(aria_label: str, body: str) -> str:
    return (
        f'<svg viewBox="0 0 360 220" '
        f'role="img" aria-label="{aria_label}" '
        f'style="width:100%;max-width:360px;height:auto;display:block;margin:0 auto;">'
        f"{body}</svg>"
    )


def _apply_targeted_fixes(banks_by_id: dict[str, dict[str, Any]]) -> None:
    # 1. h_phys.u07.t04.s3 LLM apology fragment
    hp_u07 = banks_by_id["h_phys.u07.t04.s3"]
    _replace_str_recursive(
        hp_u07,
        "分压接法适用于待测电阻远小于滑（此处为保持语句完整，但不影响整体意义）",
        "分压接法适用于待测电阻远大于滑动变阻器总阻值或要求电压从零起调的情况",
    )

    # 2. h_math.u02.t05.s2 (\frac{停顿}{a} -> \frac{b}{a})
    hm_u02 = banks_by_id["h_math.u02.t05.s2"]
    _replace_str_recursive(hm_u02, r"\frac{停顿}{a}", r"\frac{b}{a}")

    # 3. u_prob.u06.t07.s1 (z_{\alpha/2}\sigma/改\varepsilon -> z_{\alpha/2}\sigma/\varepsilon)
    up_u06 = banks_by_id["u_prob.u06.t07.s1"]
    _replace_str_recursive(up_u06, r"z_{\alpha/2}\sigma/改\varepsilon", r"z_{\alpha/2}\sigma/\varepsilon")

    # 4. j_chem.u09.t06.s1 ($\text{-NaOH}$ + corrupted stem)
    jc_u09 = banks_by_id["j_chem.u09.t06.s1"]
    jc_u09["stem_zh_template"] = (
        "实验室整理纯碱（$\\text{Na}_2\\text{CO}_3$）、小苏打（$\\text{NaHCO}_3$）与烧碱（$\\text{NaOH}$）试剂，"
        "共取用两份样品质量分别为 ${m1}\\text{ g}$ 和 ${m2}\\text{ g}$（总质量 ${m_sum}\\text{ g}$）。"
        "请分步辨析常见盐的俗名类别以及酸碱指示剂的变色规律。"
    )
    for st in jc_u09.get("steps") or []:
        if st.get("step_id") == "s1":
            st["prompt_zh"] = (
                "关于纯碱（$\\text{Na}_2\\text{CO}_3$）、小苏打（$\\text{NaHCO}_3$）与烧碱（$\\text{NaOH}$）的类别和用途，下列说法正确的是？"
            )
            if isinstance(st.get("options"), dict):
                for ok_k, ok_v in list(st["options"].items()):
                    if r"\text{-NaOH}" in str(ok_v):
                        st["options"][ok_k] = str(ok_v).replace(r"\text{-NaOH}", r"\text{NaOH}")
        elif st.get("step_id") == "s2":
            st["prompt_zh"] = "关于紫色石蕊试液和无色酚酞试液遇酸碱的变色情况，下列说法正确的是？"

    # 5. j_math.u06.t04.s2 (Congruence correspondence ∠C <-> ∠F, valid triangle angles + diagram_svg)
    jm_u06_t04 = banks_by_id["j_math.u06.t04.s2"]
    jm_u06_t04["stem_zh_template"] = (
        "在 $\\triangle ABC$ 和 $\\triangle DEF$ 中，已知 $\\triangle ABC \\cong \\triangle DEF$，"
        "且 $AB = {a}$，$\\angle A = {angle_a}^\\circ$，$\\angle B = {angle_b}^\\circ$。请分步求出 $\\angle F$ 的度数。"
    )
    jm_u06_t04["final_answer_template"] = "{angle_c}^\\circ"
    vp_t04 = jm_u06_t04.get("variant_pool")
    if isinstance(vp_t04, list):
        for row in vp_t04:
            if isinstance(row, dict) and isinstance(row.get("derived"), dict):
                row["derived"]["angle_f"] = "180 - angle_a - angle_b"
                row["derived"]["wrong_angle_f"] = "angle_a + angle_b"
                row["derived"].pop("angle_d", None)
                row["derived"].pop("wrong_angle_d", None)
    for st in jm_u06_t04.get("steps") or []:
        if st.get("step_id") == "s1":
            st["prompt_zh"] = "首先利用三角形内角和定理，计算 $\\triangle ABC$ 中 $\\angle C$ 的度数（只填数值）。"
            st["action_zh"] = "由三角形内角和为 $180^\\circ$，得 $\\angle C = 180^\\circ - {angle_a}^\\circ - {angle_b}^\\circ = {angle_c}^\\circ$。"
            st["why_zh"] = "任意三角形内角和恒为 $180^\\circ$。"
            for h in st.get("hints") or []:
                if h.get("level") == 1:
                    h["text_zh"] = h["prompt_zh"] = "先在 $\\triangle ABC$ 中用 $180^\\circ$ 减去已知两角求 $\\angle C$。"
                elif h.get("level") == 2:
                    h["text_zh"] = h["prompt_zh"] = "计算 $\\angle C = 180 - {angle_a} - {angle_b}$。"
                elif h.get("level") == 3:
                    h["text_zh"] = h["prompt_zh"] = "$\\angle C = 180^\\circ - {angle_a}^\\circ - {angle_b}^\\circ = {angle_c}^\\circ$。"
        elif st.get("step_id") == "s2":
            st["prompt_zh"] = "根据全等三角形对应角相等（$\\triangle ABC \\cong \\triangle DEF$ 中 $\\angle C$ 对应 $\\angle F$），求 $\\angle F$ 的度数（只填数值）。"
            st["action_zh"] = "因为 $\\triangle ABC \\cong \\triangle DEF$，顶点一一对应，$\\angle F = \\angle C = {angle_c}^\\circ$。"
            st["why_zh"] = "全等三角形记号中字母按对应顺序排列，故 $\\angle C$ 对应 $\\angle F$（而非 $\\angle D$）。"
            for h in st.get("hints") or []:
                if h.get("level") == 1:
                    h["text_zh"] = h["prompt_zh"] = "核对全等符号 $\\triangle ABC \\cong \\triangle DEF$ 中第 3 个顶点字母 $C$ 对应 $F$。"
                elif h.get("level") == 2:
                    h["text_zh"] = h["prompt_zh"] = "由 $\\angle F = \\angle C$，填出 $\\angle F$ 的度数。"
                elif h.get("level") == 3:
                    h["text_zh"] = h["prompt_zh"] = "$\\angle F = \\angle C = {angle_c}^\\circ$。"
    ut_t04 = jm_u06_t04.get("unseen_transfer")
    if isinstance(ut_t04, dict):
        ut_t04["stem_zh"] = "已知 $\\triangle ABC \\cong \\triangle DEF$，且 $\\angle A = 45^\\circ$，$\\angle B = 60^\\circ$。请反推出 $\\angle F$ 的度数。"
        ut_t04["action_zh"] = "因为 $\\triangle ABC \\cong \\triangle DEF$，所以 $\\angle F = \\angle C = 180^\\circ - 45^\\circ - 60^\\circ = 75^\\circ$。"
        for st in ut_t04.get("steps") or []:
            if st.get("step_id") == "s2":
                st["action_zh"] = "因为 $\\triangle ABC \\cong \\triangle DEF$，所以 $\\angle F = \\angle C = 75^\\circ$。"
                for h in st.get("hints") or []:
                    if h.get("level") == 3:
                        h["prompt_zh"] = "最终答案：75（$\angle F = \angle C = 75^\\circ$）"
    jm_u06_t04["diagram_svg"] = _svg_wrap(
        "全等三角形 ABC 与 DEF 对应顶点示意图",
        '<polygon points="35,175 145,175 95,55" fill="none" stroke="currentColor" stroke-width="2"/>'
        '<polygon points="205,175 315,175 265,55" fill="none" stroke="currentColor" stroke-width="2"/>'
        '<text x="22" y="192" fill="currentColor" font-size="14">A</text>'
        '<text x="148" y="192" fill="currentColor" font-size="14">B</text>'
        '<text x="92" y="45" fill="#c2410c" font-size="14" font-weight="bold">C</text>'
        '<text x="192" y="192" fill="currentColor" font-size="14">D</text>'
        '<text x="318" y="192" fill="currentColor" font-size="14">E</text>'
        '<text x="262" y="45" fill="#c2410c" font-size="14" font-weight="bold">F</text>'
        '<path d="M 83,76 A 20,20 0 0,0 107,76" fill="none" stroke="#c2410c" stroke-width="2"/>'
        '<path d="M 253,76 A 20,20 0 0,0 277,76" fill="none" stroke="#c2410c" stroke-width="2"/>'
        '<text x="165" y="118" fill="currentColor" font-size="16" text-anchor="middle">≅</text>',
    )

    # 6. j_math.u06.t07.s1 (Remove boilerplate + AE/AF/AG/AH + fix inverted equal-distance distractor + SVG)
    jm_u06_t07 = banks_by_id["j_math.u06.t07.s1"]
    jm_u06_t07["variant_pool"] = {
        "mode": "cartesian",
        "params": {"d": [3, 4, 5, 6, 8]},
        "derived": {"w_twice": "2 * d", "w_half": "d / 2"},
        "constraint": "d > 0",
    }
    jm_u06_t07["stem_zh_template"] = (
        "如图，射线 $OC$ 是 $\\angle AOB$ 的角平分线，点 $P$ 在 $OC$ 上，过点 $P$ 作 $PD \\perp OA$ 于点 $D$、"
        "$PE \\perp OB$ 于点 $E$。已知 $PD = {d}\\text{ cm}$，请分步判定角平分线的性质并求 $PE$ 的长度。"
    )
    jm_u06_t07["final_answer_template"] = "{d}"
    jm_u06_t07["steps"] = [
        {
            "step_id": "s1",
            "step_index": 1,
            "kc_id": "j_math.u06.t07.s1",
            "answer_type": "choice",
            "prompt_zh": "关于角平分线上点 $P$ 到 $\\angle AOB$ 两边 $OA$、$OB$ 的线段性质，下列说法正确的是哪一项？",
            "action_zh": "角平分线上的点到角两边的垂线段相等，即 $PD = PE$。",
            "why_zh": "点到直线的距离指垂线段的长度，而非任意斜线段长度。",
            "checker": "check_geom_proof_chain",
            "expected_answer": "A",
            "options": {
                "A": "点 $P$ 到两边 $OA$、$OB$ 的垂线段相等，即 $PD = PE$",
                "B": "点 $P$ 到两边 $OA$、$OB$ 的任意连线都相等",
                "C": "点 $P$ 到两边 $OA$、$OB$ 的斜线段与垂线段长度相等",
                "D": "仅当 $\\angle AOB = 90^\\circ$ 时，点 $P$ 到两边的垂线段才相等",
            },
            "distractor_misconceptions": {
                "B": "jm_angle_bisector_perp_miss",
                "C": "jm_perp_dist_seg_vs_len",
                "D": "jm_prop_converse_false_assump",
            },
            "hints": [
                {
                    "level": 1,
                    "kind": "text_hint",
                    "text_zh": "回忆角平分线性质定理中“点到两边的距离”指哪种线段。",
                    "prompt_zh": "回忆角平分线性质定理中“点到两边的距离”指哪种线段。",
                },
                {
                    "level": 2,
                    "kind": "sub_scaffold",
                    "text_zh": "点到直线的距离指的是什么线段的长度？",
                    "prompt_zh": "点到直线的距离指的是什么线段的长度？",
                    "sub_answer_type": "choice",
                    "sub_options": ["垂线段的长度", "任意斜线段的长度"],
                    "sub_expected": "垂线段的长度",
                    "sub_checker": "check_geom_proof_chain",
                },
                {
                    "level": 3,
                    "kind": "worked_step",
                    "text_zh": "点 $P$ 到两边 $OA$、$OB$ 的垂线段相等，即 $PD = PE$。",
                    "prompt_zh": "点 $P$ 到两边 $OA$、$OB$ 的垂线段相等，即 $PD = PE$。",
                },
            ],
        },
        {
            "step_id": "s2",
            "step_index": 2,
            "kc_id": "j_math.u06.t07.s1",
            "answer_type": "numeric",
            "prompt_zh": "已知 $PD \\perp OA$、$PE \\perp OB$ 且 $PD = {d}\\text{ cm}$，求垂线段 $PE$ 的长度（单位：$\\text{cm}$，只填数值）。",
            "action_zh": "由角平分线性质得 $PE = PD = {d}\\text{ cm}$。",
            "why_zh": "角平分线上的点到角两边的距离（垂线段长度）相等。",
            "checker": "check_geom_proof_chain",
            "expected_answer": "{d}",
            "distractor_misconceptions": {
                "{w_twice}": "jm_angle_bisector_perp_miss",
                "{w_half}": "jm_perp_dist_seg_vs_len",
            },
            "hints": [
                {
                    "level": 1,
                    "kind": "text_hint",
                    "text_zh": "直接利用上一步得到的 $PE = PD$ 关系代值。",
                    "prompt_zh": "直接利用上一步得到的 $PE = PD$ 关系代值。",
                },
                {
                    "level": 2,
                    "kind": "sub_scaffold",
                    "text_zh": "若 $PD = {d}\\text{ cm}$，则 $PE$ 等于多少？",
                    "prompt_zh": "若 $PD = {d}\\text{ cm}$，则 $PE$ 等于多少？",
                    "sub_answer_type": "numeric",
                    "sub_expected": "{d}",
                    "sub_checker": "check_geom_proof_chain",
                },
                {
                    "level": 3,
                    "kind": "worked_step",
                    "text_zh": "$PE = PD = {d}\\text{ cm}$。",
                    "prompt_zh": "$PE = PD = {d}\\text{ cm}$。",
                },
            ],
        },
    ]
    jm_u06_t07["eedi_choices"] = [
        {"is_correct": True, "text_zh": "$PE = {d}\\text{ cm}$", "answer_value": "{d}", "misconception_code": None},
        {"is_correct": False, "text_zh": "$PE = {w_twice}\\text{ cm}$", "answer_value": "{w_twice}", "misconception_code": "jm_angle_bisector_perp_miss"},
        {"is_correct": False, "text_zh": "$PE = {w_half}\\text{ cm}$", "answer_value": "{w_half}", "misconception_code": "jm_perp_dist_seg_vs_len"},
        {"is_correct": False, "text_zh": "无法确定", "answer_value": "无法确定", "misconception_code": "jm_prop_converse_false_assump"},
    ]
    jm_u06_t07["diagram_svg"] = _svg_wrap(
        "角平分线性质示意图：点 P 到 OA 与 OB 的垂线段 PD 等于 PE",
        '<line x1="50" y1="180" x2="320" y2="180" stroke="currentColor" stroke-width="2"/>'
        '<line x1="50" y1="180" x2="275" y2="35" stroke="currentColor" stroke-width="2"/>'
        '<line x1="50" y1="180" x2="310" y2="95" stroke="#c2410c" stroke-width="2" stroke-dasharray="6,4"/>'
        '<circle cx="215" cy="126" r="3.5" fill="#c2410c"/>'
        '<line x1="215" y1="126" x2="215" y2="180" stroke="#0284c7" stroke-width="2"/>'
        '<line x1="215" y1="126" x2="186" y2="92" stroke="#0284c7" stroke-width="2"/>'
        '<rect x="207" y="172" width="8" height="8" fill="none" stroke="#0284c7" stroke-width="1.5"/>'
        '<text x="36" y="185" fill="currentColor" font-size="14">O</text>'
        '<text x="324" y="185" fill="currentColor" font-size="14">A</text>'
        '<text x="278" y="34" fill="currentColor" font-size="14">B</text>'
        '<text x="314" y="98" fill="#c2410c" font-size="14">C</text>'
        '<text x="220" y="122" fill="#c2410c" font-size="14">P</text>'
        '<text x="211" y="198" fill="#0284c7" font-size="14">D</text>'
        '<text x="172" y="88" fill="#0284c7" font-size="14">E</text>',
    )

    # 7. h_math.u07.t02.s2 (Frustum volume: remove stray cone r, h, l; clean 2-step numeric + SVG)
    hm_u07_t02 = banks_by_id["h_math.u07.t02.s2"]
    hm_u07_t02["variant_pool"] = {
        "mode": "cartesian",
        "params": {"S1": [16, 25, 36], "S2": [4, 9, 16], "h": [3, 6, 9]},
        "derived": {
            "g_mean": "int(sqrt(S1 * S2))",
            "sum_terms": "S1 + S2 + int(sqrt(S1 * S2))",
            "V": "int((h // 3) * (S1 + S2 + sqrt(S1 * S2)))",
            "w1": "int((h // 3) * (S1 + S2))",
            "w2": "round(h * (S1 + S2) / 2, 1)",
            "w_gm": "round((S1 + S2) / 2, 1)",
        },
        "constraint": "S1 > S2 and S2 > 0 and h > 0",
    }
    hm_u07_t02["stem_zh_template"] = (
        "已知某棱台的上底面积为 $S_2 = {S2}$，下底面积为 $S_1 = {S1}$，高为 $h = {h}$，请分步求该棱台的体积 $V$。"
    )
    hm_u07_t02["final_answer_template"] = "{V}"
    hm_u07_t02["steps"] = [
        {
            "step_id": "s1",
            "step_index": 1,
            "kc_id": "h_math.u07.t02.s2",
            "answer_type": "numeric",
            "prompt_zh": "先计算上下底面积的几何平均项 $\\sqrt{S_1 S_2}$ 的数值（只填数值）。",
            "action_zh": "计算得 $\\sqrt{S_1 S_2} = \\sqrt{{S1} \\times {S2}} = {g_mean}$。",
            "why_zh": "棱台体积公式包含上底面积 $S_2$、下底面积 $S_1$ 与几何平均项 $\\sqrt{S_1 S_2}$ 三项之和。",
            "checker": "check_domain_guard",
            "expected_answer": "{g_mean}",
            "distractor_misconceptions": {
                "{w_gm}": "hm_solid_cone_frustum_slant",
            },
            "hints": [
                {
                    "level": 1,
                    "kind": "text_hint",
                    "text_zh": "先求 $S_1 \\times S_2$ 的算术平方根，切勿误用算术平均 $(S_1+S_2)/2$。",
                    "prompt_zh": "先求 $S_1 \\times S_2$ 的算术平方根，切勿误用算术平均 $(S_1+S_2)/2$。",
                },
                {
                    "level": 2,
                    "kind": "sub_scaffold",
                    "text_zh": "计算 $\\sqrt{{S1} \\times {S2}}$ 的结果：",
                    "prompt_zh": "计算 $\\sqrt{{S1} \\times {S2}}$ 的结果：",
                    "sub_answer_type": "numeric",
                    "sub_expected": "{g_mean}",
                    "sub_checker": "check_domain_guard",
                },
                {
                    "level": 3,
                    "kind": "worked_step",
                    "text_zh": "$\\sqrt{{S1} \\times {S2}} = {g_mean}$。",
                    "prompt_zh": "$\\sqrt{{S1} \\times {S2}} = {g_mean}$。",
                },
            ],
        },
        {
            "step_id": "s2",
            "step_index": 2,
            "kc_id": "h_math.u07.t02.s2",
            "answer_type": "numeric",
            "prompt_zh": "代入棱台体积公式 $V = \\frac{1}{3}h(S_1 + S_2 + \\sqrt{S_1 S_2})$，求棱台体积 $V$（只填数值）。",
            "action_zh": "代入 $h = {h}$，$S_1 = {S1}$，$S_2 = {S2}$，$\\sqrt{S_1 S_2} = {g_mean}$，得 $V = {V}$。",
            "why_zh": "棱台体积为 $\\frac{1}{3}h(S_1 + S_2 + \\sqrt{S_1 S_2})$，不可漏掉 $\\sqrt{S_1 S_2}$。",
            "checker": "check_domain_guard",
            "expected_answer": "{V}",
            "distractor_misconceptions": {
                "{w1}": "hm_radian_deg_mix_formula",
                "{w2}": "hm_oblique_draw_area_ratio",
            },
            "hints": [
                {
                    "level": 1,
                    "kind": "text_hint",
                    "text_zh": "把 $S_1={S1}$、$S_2={S2}$ 与上一步的 $\\sqrt{S_1 S_2}={g_mean}$ 相加后再乘 $\\frac{{h}}{3}$。",
                    "prompt_zh": "把 $S_1={S1}$、$S_2={S2}$ 与上一步的 $\\sqrt{S_1 S_2}={g_mean}$ 相加后再乘 $\\frac{{h}}{3}$。",
                },
                {
                    "level": 2,
                    "kind": "sub_scaffold",
                    "text_zh": "括号内 $S_1 + S_2 + \\sqrt{S_1 S_2}$ 等于多少？",
                    "prompt_zh": "括号内 $S_1 + S_2 + \\sqrt{S_1 S_2}$ 等于多少？",
                    "sub_answer_type": "numeric",
                    "sub_expected": "{sum_terms}",
                    "sub_checker": "check_domain_guard",
                },
                {
                    "level": 3,
                    "kind": "worked_step",
                    "text_zh": "$V = \\frac{1}{3} \\times {h} \\times ({S1} + {S2} + {g_mean}) = {V}$。",
                    "prompt_zh": "$V = \\frac{1}{3} \\times {h} \\times ({S1} + {S2} + {g_mean}) = {V}$。",
                },
            ],
        },
    ]
    hm_u07_t02["eedi_choices"] = [
        {"is_correct": True, "text_zh": "$V = {V}$", "answer_value": "{V}", "misconception_code": None},
        {"is_correct": False, "text_zh": "$V = {w1}$", "answer_value": "{w1}", "misconception_code": "hm_solid_cone_frustum_slant"},
        {"is_correct": False, "text_zh": "$V = {w2}$", "answer_value": "{w2}", "misconception_code": "hm_oblique_draw_area_ratio"},
        {"is_correct": False, "text_zh": "$V = {g_mean}$", "answer_value": "{g_mean}", "misconception_code": "hm_radian_deg_mix_formula"},
    ]
    hm_u07_t02["diagram_svg"] = _svg_wrap(
        "棱台上下底面积 S2、S1 与高 h 示意图",
        '<polygon points="130,50 230,50 210,76 110,76" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="2"/>'
        '<polygon points="80,155 280,155 245,190 55,190" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="2"/>'
        '<line x1="130" y1="50" x2="80" y2="155" stroke="currentColor" stroke-width="1.5" stroke-dasharray="5,4"/>'
        '<line x1="230" y1="50" x2="280" y2="155" stroke="currentColor" stroke-width="2"/>'
        '<line x1="210" y1="76" x2="245" y2="190" stroke="currentColor" stroke-width="2"/>'
        '<line x1="110" y1="76" x2="55" y2="190" stroke="currentColor" stroke-width="2"/>'
        '<line x1="170" y1="63" x2="170" y2="172" stroke="#c2410c" stroke-width="2" stroke-dasharray="4,3"/>'
        '<text x="176" y="124" fill="#c2410c" font-size="14" font-weight="bold">h</text>'
        '<text x="165" y="42" fill="currentColor" font-size="14">S₂</text>'
        '<text x="165" y="208" fill="currentColor" font-size="14">S₁</text>',
    )

    # 8. h_math.u07.t05.s2 (Remove tautology & unify geometric letters + SVG)
    hm_u07_t05 = banks_by_id["h_math.u07.t05.s2"]
    hm_u07_t05["variant_pool"] = {
        "mode": "cartesian",
        "params": {"p": ["AB", "PQ", "EF", "MN", "WX"]},
    }
    hm_u07_t05["stem_zh_template"] = (
        "在立体几何中，已知直线 ${p}$ 在平面 $\\alpha$ 外，要证明直线 ${p} \\parallel \\alpha$，请按线面平行判定定理完成标准推理步骤。"
    )
    hm_u07_t05["final_answer_template"] = "过 ${p}$ 作平面 $\\beta$ 交 $\\alpha$ 于交线 $l$，由 ${p} \\not\\subset \\alpha$、$l \\subset \\alpha$ 且 ${p} \\parallel l$ 得 ${p} \\parallel \\alpha$"
    hm_u07_t05["steps"] = [
        {
            "step_id": "s1",
            "step_index": 1,
            "kc_id": "h_math.u07.t05.s2",
            "answer_type": "choice",
            "prompt_zh": "证明直线 ${p} \\parallel \\alpha$ 的第一步应构造什么辅助元素？",
            "action_zh": "过直线 ${p}$ 作辅助平面 $\\beta$ 与平面 $\\alpha$ 相交于直线 $l$。",
            "why_zh": "需先在平面 $\\alpha$ 内找到一条与 ${p}$ 共面的交线 $l$，才能在平面 $\\beta$ 内论证 ${p} \\parallel l$。",
            "checker": "check_domain_guard",
            "expected_answer": "A",
            "options": {
                "A": "过直线 ${p}$ 作辅助平面 $\\beta$ 与平面 $\\alpha$ 相交于直线 $l$",
                "B": "直接假定直线 ${p}$ 与平面 $\\alpha$ 内任意直线都平行",
                "C": "不作辅助平面，直接断言 ${p}$ 与 $\\alpha$ 平行",
            },
            "distractor_misconceptions": {
                "B": "hm_solid_geom_perp_miss",
                "C": "converse_confusion",
            },
            "hints": [
                {
                    "level": 1,
                    "kind": "text_hint",
                    "text_zh": "线面平行判定定理需要把空间平行转化为平面内两直线平行，因此要先构造辅助平面。",
                    "prompt_zh": "线面平行判定定理需要把空间平行转化为平面内两直线平行，因此要先构造辅助平面。",
                },
                {
                    "level": 2,
                    "kind": "sub_scaffold",
                    "text_zh": "构造辅助平面 $\\beta$ 的核心目的是什么？",
                    "prompt_zh": "构造辅助平面 $\\beta$ 的核心目的是什么？",
                    "sub_answer_type": "choice",
                    "sub_options": [
                        "得到平面 $\\alpha$ 与 $\\beta$ 的交线 $l$",
                        "说明 ${p}$ 垂直于 $\\alpha$",
                    ],
                    "sub_expected": "得到平面 $\\alpha$ 与 $\\beta$ 的交线 $l$",
                    "sub_checker": "check_domain_guard",
                },
                {
                    "level": 3,
                    "kind": "worked_step",
                    "text_zh": "过直线 ${p}$ 作辅助平面 $\\beta$ 与平面 $\\alpha$ 相交于直线 $l$。",
                    "prompt_zh": "过直线 ${p}$ 作辅助平面 $\\beta$ 与平面 $\\alpha$ 相交于直线 $l$。",
                },
            ],
        },
        {
            "step_id": "s2",
            "step_index": 2,
            "kc_id": "h_math.u07.t05.s2",
            "answer_type": "choice",
            "prompt_zh": "确定交线 $l = \\alpha \\cap \\beta$ 后，线面平行判定定理必须同时写全哪组条件？",
            "action_zh": "写全 ${p} \\not\\subset \\alpha$、$l \\subset \\alpha$ 且 ${p} \\parallel l$，从而得出 ${p} \\parallel \\alpha$。",
            "why_zh": "缺一不可，尤其不可遗漏“直线在平面外”这一前提。",
            "checker": "check_domain_guard",
            "expected_answer": "A",
            "options": {
                "A": "${p} \\not\\subset \\alpha$、$l \\subset \\alpha$ 且 ${p} \\parallel l$",
                "B": "只需满足 ${p} \\parallel l$，无需注明 ${p} \\not\\subset \\alpha$",
                "C": "只要证明 ${p}$ 与平面 $\\alpha$ 内某两条直线不相交即可",
            },
            "distractor_misconceptions": {
                "B": "converse_confusion",
                "C": "domain_boundary_omitted",
            },
            "hints": [
                {
                    "level": 1,
                    "kind": "text_hint",
                    "text_zh": "核对线面平行判定定理的三大要件：面外、面内、线线平行。",
                    "prompt_zh": "核对线面平行判定定理的三大要件：面外、面内、线线平行。",
                },
                {
                    "level": 2,
                    "kind": "sub_scaffold",
                    "text_zh": "若遗漏 ${p} \\not\\subset \\alpha$，直线 ${p}$ 有可能出现什么情况？",
                    "prompt_zh": "若遗漏 ${p} \\not\\subset \\alpha$，直线 ${p}$ 有可能出现什么情况？",
                    "sub_answer_type": "choice",
                    "sub_options": [
                        "${p}$ 可能落在平面 $\\alpha$ 内部",
                        "${p}$ 一定与 $\\alpha$ 相交",
                    ],
                    "sub_expected": "${p}$ 可能落在平面 $\\alpha$ 内部",
                    "sub_checker": "check_domain_guard",
                },
                {
                    "level": 3,
                    "kind": "worked_step",
                    "text_zh": "写全 ${p} \\not\\subset \\alpha$、$l \\subset \\alpha$ 且 ${p} \\parallel l$。",
                    "prompt_zh": "写全 ${p} \\not\\subset \\alpha$、$l \\subset \\alpha$ 且 ${p} \\parallel l$。",
                },
            ],
        },
    ]
    hm_u07_t05["eedi_choices"] = [
        {"is_correct": True, "text_zh": "${p} \\not\\subset \\alpha$、$l \\subset \\alpha$ 且 ${p} \\parallel l$", "answer_value": "A", "misconception_code": None},
        {"is_correct": False, "text_zh": "只需满足 ${p} \\parallel l$ 即可", "answer_value": "B", "misconception_code": "converse_confusion"},
        {"is_correct": False, "text_zh": "只需 ${p}$ 与 $\\alpha$ 内某一直线垂直", "answer_value": "C", "misconception_code": "hm_solid_geom_perp_miss"},
        {"is_correct": False, "text_zh": "无需说明 ${p} \\not\\subset \\alpha$", "answer_value": "D", "misconception_code": "domain_boundary_omitted"},
    ]
    hm_u07_t05["diagram_svg"] = _svg_wrap(
        "线面平行判定定理示意图：平面 α、平面 β、面外直线与交线 l",
        '<polygon points="40,180 280,180 330,125 90,125" fill="currentColor" fill-opacity="0.06" stroke="currentColor" stroke-width="2"/>'
        '<polygon points="90,152 270,152 270,48 90,48" fill="#0284c7" fill-opacity="0.08" stroke="#0284c7" stroke-width="1.5" stroke-dasharray="5,4"/>'
        '<line x1="100" y1="75" x2="260" y2="75" stroke="#c2410c" stroke-width="2.5"/>'
        '<line x1="100" y1="152" x2="260" y2="152" stroke="currentColor" stroke-width="2"/>'
        '<text x="305" y="142" fill="currentColor" font-size="14">α</text>'
        '<text x="274" y="60" fill="#0284c7" font-size="14">β</text>'
        '<text x="264" y="79" fill="#c2410c" font-size="14">a ⊄ α</text>'
        '<text x="264" y="156" fill="currentColor" font-size="14">l ⊂ α</text>',
    )

    # 9. j_math.u06.t01.s1 (Fix s2 illegal (3,4,7) constraint)
    jm_u06_t01_s1 = banks_by_id["j_math.u06.t01.s1"]
    vp_t01 = jm_u06_t01_s1.get("variant_pool")
    if isinstance(vp_t01, dict):
        vp_t01["params"] = {"a": [5, 6, 7], "b": [6, 7, 8], "c": [8, 9, 10]}
        vp_t01["constraint"] = "a < b and b < c and (a - 1) + (b - 1) > (c - 1)"

    # 10. j_math.u06.t01.s2 (Remove {opt_ok} leak from stem & step prompts)
    jm_u06_t01_s2 = banks_by_id["j_math.u06.t01.s2"]
    jm_u06_t01_s2["stem_zh_template"] = (
        "在三角形 $ABC$ 中，$AB = {a}$，$BC = {b}$，$CA = {c}$。请分步判断关于「{ctx}」的正确说法。"
    )
    for st in jm_u06_t01_s2.get("steps") or []:
        if st.get("step_id") == "s1":
            st["prompt_zh"] = "在三角形 $ABC$ 中，关于「{ctx}」的画法或概念，以下哪一项是正确的？"
        elif st.get("step_id") == "s2":
            st["prompt_zh"] = "进一步辨析「{ctx}」与其他三条主要线段的本质区别，选出完全正确的一项："

    # 11. All 6 strict figure-ref items (parameter-consistent diagram_svg + self-contained text)
    # 11a. j_chem.u09.t05.s3
    jc_u09_t05 = banks_by_id["j_chem.u09.t05.s3"]
    jc_u09_t05["stem_zh_template"] = (
        "参考图示的酸碱中和 pH 变化趋势，某实验记录滴定开始时 $\\text{pH} = {start_pH}$，"
        "等当点 $\\text{pH} = {neutral_pH}$，滴定结束时 $\\text{pH} = {end_pH}$，加入溶液总体积为 ${V_sum}\\text{ mL}$。"
        "请分步判断滴定方向及各点溶质成分。"
    )
    jc_u09_t05["diagram_svg"] = _svg_wrap(
        "酸碱中和滴定 pH 变化参考曲线（酸入碱 vs 碱入酸）",
        '<line x1="48" y1="185" x2="330" y2="185" stroke="currentColor" stroke-width="1.8"/>'
        '<line x1="48" y1="25" x2="48" y2="185" stroke="currentColor" stroke-width="1.8"/>'
        '<line x1="48" y1="105" x2="325" y2="105" stroke="currentColor" stroke-width="1" stroke-dasharray="4,4" stroke-opacity="0.6"/>'
        '<path d="M 55,45 Q 155,48 185,105 T 315,168" fill="none" stroke="#c2410c" stroke-width="2.5"/>'
        '<path d="M 55,168 Q 155,164 185,105 T 315,45" fill="none" stroke="#0284c7" stroke-width="2" stroke-dasharray="6,3"/>'
        '<circle cx="185" cy="105" r="4" fill="currentColor"/>'
        '<text x="16" y="109" fill="currentColor" font-size="12">pH=7</text>'
        '<text x="12" y="34" fill="currentColor" font-size="12">pH</text>'
        '<text x="315" y="203" fill="currentColor" font-size="12">V</text>'
        '<text x="200" y="38" fill="#c2410c" font-size="11">实线：酸入碱</text>'
        '<text x="200" y="54" fill="#0284c7" font-size="11">虚线：碱入酸</text>',
    )

    # 11b. j_math.u03.t01.s2
    jm_u03_t01 = banks_by_id["j_math.u03.t01.s2"]
    jm_u03_t01["diagram_svg"] = _svg_wrap(
        "相交直线与邻补角示意图",
        '<line x1="30" y1="155" x2="330" y2="155" stroke="currentColor" stroke-width="2"/>'
        '<line x1="180" y1="155" x2="100" y2="45" stroke="#c2410c" stroke-width="2"/>'
        '<line x1="180" y1="155" x2="265" y2="55" stroke="#0284c7" stroke-width="2"/>'
        '<circle cx="180" cy="155" r="3.5" fill="currentColor"/>'
        '<text x="175" y="175" fill="currentColor" font-size="14">O</text>'
        '<text x="90" y="38" fill="#c2410c" font-size="14">A</text>'
        '<text x="268" y="50" fill="#0284c7" font-size="14">B</text>'
        '<text x="322" y="148" fill="currentColor" font-size="14">C</text>'
        '<text x="188" y="112" fill="currentColor" font-size="12">邻补角与对顶角关系</text>',
    )

    # 11c. j_math.u03.t05.s2
    jm_u03_t05 = banks_by_id["j_math.u03.t05.s2"]
    jm_u03_t05["diagram_svg"] = _svg_wrap(
        "平行线 l1 与 l2 被截线所截角关系示意图",
        '<line x1="35" y1="60" x2="325" y2="60" stroke="currentColor" stroke-width="2"/>'
        '<line x1="35" y1="165" x2="325" y2="165" stroke="currentColor" stroke-width="2"/>'
        '<line x1="110" y1="30" x2="250" y2="195" stroke="#c2410c" stroke-width="2"/>'
        '<text x="40" y="52" fill="currentColor" font-size="13">l₁</text>'
        '<text x="40" y="157" fill="currentColor" font-size="13">l₂</text>'
        '<text x="150" y="54" fill="#c2410c" font-size="13">∠A</text>'
        '<text x="200" y="158" fill="#c2410c" font-size="13">∠B</text>'
        '<text x="285" y="115" fill="currentColor" font-size="12">l₁ ∥ l₂</text>',
    )

    # 11d. j_math.u10.t01.s1
    jm_u10_t01 = banks_by_id["j_math.u10.t01.s1"]
    jm_u10_t01["diagram_svg"] = _svg_wrap(
        "函数图像竖线检验示意图（一个 t 唯一对应一个 y）",
        '<line x1="40" y1="180" x2="325" y2="180" stroke="currentColor" stroke-width="1.8"/>'
        '<line x1="40" y1="25" x2="40" y2="180" stroke="currentColor" stroke-width="1.8"/>'
        '<path d="M 55,145 C 110,60 210,165 300,55" fill="none" stroke="#0284c7" stroke-width="2.5"/>'
        '<line x1="165" y1="35" x2="165" y2="180" stroke="#c2410c" stroke-width="1.8" stroke-dasharray="5,4"/>'
        '<circle cx="165" cy="112" r="4" fill="#c2410c"/>'
        '<text x="328" y="185" fill="currentColor" font-size="13">t</text>'
        '<text x="26" y="34" fill="currentColor" font-size="13">y</text>'
        '<text x="172" y="108" fill="#c2410c" font-size="12">唯一交点 (t₀, y₀)</text>',
    )

    # 11e. j_phys.u10.t12.s1
    jp_u10_t12 = banks_by_id["j_phys.u10.t12.s1"]
    jp_u10_t12["diagram_svg"] = _svg_wrap(
        "串联动态电路示意图：电源 V 与 R1、R2、滑动变阻器 Rr 串联",
        '<rect x="55" y="45" width="250" height="130" fill="none" stroke="currentColor" stroke-width="2"/>'
        '<rect x="95" y="33" width="52" height="24" fill="var(--card, #fff)" stroke="currentColor" stroke-width="2"/>'
        '<text x="121" y="50" fill="currentColor" font-size="12" text-anchor="middle">R₁</text>'
        '<rect x="195" y="33" width="52" height="24" fill="var(--card, #fff)" stroke="currentColor" stroke-width="2"/>'
        '<text x="221" y="50" fill="currentColor" font-size="12" text-anchor="middle">R₂</text>'
        '<rect x="145" y="163" width="76" height="24" fill="var(--card, #fff)" stroke="#c2410c" stroke-width="2"/>'
        '<text x="183" y="180" fill="#c2410c" font-size="12" text-anchor="middle">Rr（滑变）</text>'
        '<line x1="183" y1="145" x2="183" y2="163" stroke="#c2410c" stroke-width="2"/>'
        '<polygon points="178,157 188,157 183,163" fill="#c2410c"/>'
        '<text x="25" y="114" fill="currentColor" font-size="13">V</text>',
    )

    # 11f. h_phys.u09.t05.s1
    hp_u09_t05 = banks_by_id["h_phys.u09.t05.s1"]
    hp_u09_t05["diagram_svg"] = _svg_wrap(
        "波动图 y-x（某时刻全质点分布）参考示意图",
        '<line x1="40" y1="110" x2="330" y2="110" stroke="currentColor" stroke-width="1.6"/>'
        '<line x1="40" y1="30" x2="40" y2="190" stroke="currentColor" stroke-width="1.6"/>'
        '<path d="M 40,110 Q 75,40 110,110 T 180,110 T 250,110 T 320,110" fill="none" stroke="#0284c7" stroke-width="2.5"/>'
        '<text x="24" y="38" fill="currentColor" font-size="13">y</text>'
        '<text x="328" y="126" fill="currentColor" font-size="13">x</text>'
        '<text x="185" y="36" fill="currentColor" font-size="12">固定时刻 t 的全质点波形 y-x</text>',
    )

    # 12. Deduplicate unseen_transfer.stem_zh (exposed after spaced-inline-math normalization)
    hc_u01_t08 = banks_by_id["h_chem.u01.t08.s2"]
    hc_ut = hc_u01_t08.get("unseen_transfer")
    if isinstance(hc_ut, dict):
        hc_ut["stem_zh"] = (
            "在反应 $\\text{Cl}_2 + 2\\text{NaOH} = \\text{NaCl} + \\text{NaClO} + \\text{H}_2\\text{O}$ 中，"
            "如何准确判定氧化剂、还原剂与氧化产物、还原产物？"
        )
        hc_ut["action_zh"] = (
            "口诀“升失氧、降得还”：化合价升高的氯原子作还原剂，生成氧化产物 $\\text{NaClO}$；"
            "化合价降低的氯原子作氧化剂，生成还原产物 $\\text{NaCl}$。"
        )
        hc_ut["why_zh"] = (
            "氧化剂与还原剂可源自同一物质的同种元素，氧化产物与还原产物按化合价升降严格对应。"
        )
        for fo in hc_ut.get("final_options") or []:
            if fo.get("key") == "A":
                fo["text"] = "$\\text{Cl}_2$ 既是氧化剂又是还原剂，$\\text{NaClO}$ 为氧化产物，$\\text{NaCl}$ 为还原产物"
        for st in hc_ut.get("steps") or []:
            if st.get("step_id") == "s1":
                st["action_zh"] = hc_ut["action_zh"]
                st["why_zh"] = hc_ut["why_zh"]
                st["options"]["A"] = "化合价升高失电子作还原剂，生成氧化产物；化合价降低得电子作氧化剂，生成还原产物。"
                for h in st.get("hints") or []:
                    if h.get("level") == 3:
                        h["prompt_zh"] = f"核心原理：{hc_ut['why_zh']}"
            elif st.get("step_id") == "s2":
                st["action_zh"] = hc_ut["action_zh"]
                st["why_zh"] = hc_ut["why_zh"]
                st["options"]["A"] = "$\\text{Cl}_2$ 既是氧化剂又是还原剂，$\\text{NaClO}$ 为氧化产物，$\\text{NaCl}$ 为还原产物"
                for h in st.get("hints") or []:
                    if h.get("level") == 3:
                        h["prompt_zh"] = f"正确结论：{st['options']['A']}"

    uc_u01_t04 = banks_by_id["u_calc.u01.t04.s2"]
    uc_ut = uc_u01_t04.get("unseen_transfer")
    if isinstance(uc_ut, dict):
        uc_ut["stem_zh"] = (
            "已知在 $x=0$ 的某去心邻域内恒有 $f(x) > 0$ 且 $\\lim_{x\\to 0} f(x)$ 存在，"
            "能否推出 $\\lim_{x\\to 0} f(x) > 0$？请给出反例。"
        )
        uc_ut["action_zh"] = (
            "由极限局部保号性仅能推出 $\\lim_{x\\to 0} f(x) \\ge 0$，取极限会退化严格不等号，反例为 $f(x) = x^2$。"
        )
        uc_ut["why_zh"] = (
            "局部严格正性取极限后仅保证非负性 $\\ge 0$，只有极限严格大于 $0$ 才能反推去心邻域内函数值大于 $0$。"
        )
        for fo in uc_ut.get("final_options") or []:
            if fo.get("key") == "A":
                fo["text"] = "不能；仅能推出 $\\lim_{x\\to 0} f(x) \\ge 0$，反例：$f(x) = x^2 > 0\\ (x\\ne 0)$ 但 $\\lim_{x\\to 0} x^2 = 0$"
        for st in uc_ut.get("steps") or []:
            if st.get("step_id") == "s1":
                st["action_zh"] = uc_ut["action_zh"]
                st["why_zh"] = uc_ut["why_zh"]
                st["options"]["A"] = "在去心邻域内 $f(x) > 0$ 取极限只能推出 $\\lim f(x) \\ge 0$，不能维持严格大于号。"
                for h in st.get("hints") or []:
                    if h.get("level") == 3:
                        h["prompt_zh"] = f"核心原理：{uc_ut['why_zh']}"
            elif st.get("step_id") == "s2":
                st["action_zh"] = uc_ut["action_zh"]
                st["why_zh"] = uc_ut["why_zh"]
                st["options"]["A"] = "不能；仅能推出 $\\lim_{x\\to 0} f(x) \\ge 0$，反例：$f(x) = x^2 > 0\\ (x\\ne 0)$ 但 $\\lim_{x\\to 0} x^2 = 0$"
                for h in st.get("hints") or []:
                    if h.get("level") == 3:
                        h["prompt_zh"] = f"正确结论：{st['options']['A']}"

    def _rewrite_ut(kid: str, *, stem: str, action: str, why: str, final_a: str, s1_a: str, s2_a: str) -> None:
        ut = banks_by_id[kid].get("unseen_transfer")
        if not isinstance(ut, dict):
            return
        ut["stem_zh"] = stem
        ut["action_zh"] = action
        ut["why_zh"] = why
        for fo in ut.get("final_options") or []:
            if fo.get("key") == "A":
                fo["text"] = final_a
        for st in ut.get("steps") or []:
            if st.get("step_id") == "s1":
                st["action_zh"] = action
                st["why_zh"] = why
                st["options"]["A"] = s1_a
                for h in st.get("hints") or []:
                    if h.get("level") == 3:
                        h["prompt_zh"] = f"核心原理：{why}"
            elif st.get("step_id") == "s2":
                st["action_zh"] = action
                st["why_zh"] = why
                st["options"]["A"] = s2_a
                for h in st.get("hints") or []:
                    if h.get("level") == 3:
                        h["prompt_zh"] = f"正确结论：{s2_a}"

    _rewrite_ut(
        "h_math.u14.t02.s1",
        stem="从 $6$ 名男生和 $4$ 名女生中选出 $3$ 人参加竞赛，若采用 $C_4^1 \\cdot C_9^2$ 计算“至少含 $1$ 名女生”的方案数，为何会出错？",
        action="先钦定 $1$ 名女生再从剩余 $9$ 人中任选 $2$ 人，会把含 $2$ 名女生的方案重复计数 $2$ 次，含 $3$ 名女生重复计数 $3$ 次。",
        why="组合计数与元素顺序无关，“先定 1 个再任选”会引入伪顺序导致重复计数，应采用正难则反 $C_{10}^3 - C_6^3$。",
        final_a="会产生重复计数，正确做法应按“至少 $1$ 女”正难则反计算 $C_{10}^3 - C_6^3 = 100$",
        s1_a="先钦定 $1$ 名女生再任选 $2$ 人会引入伪顺序，导致多女生方案被重复计数。",
        s2_a="会产生重复计数，正确做法应按“至少 $1$ 女”正难则反计算 $C_{10}^3 - C_6^3 = 100$",
    )
    _rewrite_ut(
        "u_linalg.u07.t01.s1",
        stem="对于方阵 $A$ 的特征值 $\\lambda$，为何零向量 $0$ 永远不能作为特征向量，即便它恒满足 $A\\cdot 0 = \\lambda\\cdot 0$？",
        action="特征向量定义要求非零向量 $v \\neq 0$，它刻画线性变换的不变方向；若允许零向量，任意标量都满足 $A0 = \\lambda 0$。",
        why="特征向量必须是非零向量 $v \\neq 0$，只有存在非零解时 $(A - \\lambda E)x = 0$ 才对应 $\\lvert A - \\lambda E\\rvert = 0$。",
        final_a="因为零向量没有确定方向，若允许 $v = 0$ 则任意 $\\lambda$ 皆满足 $A0=\\lambda 0$，使特征值失去意义",
        s1_a="特征向量必须满足 $v \\neq 0$，对应 $(A - \\lambda E)x = 0$ 存在非零解的条件 $\\lvert A - \\lambda E\\rvert = 0$。",
        s2_a="因为零向量没有确定方向，若允许 $v = 0$ 则任意 $\\lambda$ 皆满足 $A0=\\lambda 0$，使特征值失去意义",
    )
    _rewrite_ut(
        "u_linalg.u04.t12.s3",
        stem="已知抽象向量组 $\\alpha_1, \\alpha_2, \\alpha_3$ 线性无关，令 $\\beta_1 = \\alpha_1 + \\alpha_2$，$\\beta_2 = \\alpha_2 + \\alpha_3$，$\\beta_3 = \\alpha_3 + \\alpha_1$，如何构造矩阵证明 $\\beta_1, \\beta_2, \\beta_3$ 线性无关？",
        action="写出 $(\\beta_1, \\beta_2, \\beta_3) = (\\alpha_1, \\alpha_2, \\alpha_3)K$，计算过渡矩阵行列式 $\\lvert K\\rvert = 2 \\neq 0$，$K$ 可逆从而保持线性无关性。",
        why="线性无关向量组右乘可逆过渡矩阵后仍线性无关，等价于齐次方程 $Kx = 0$ 仅有零解。",
        final_a="构造过渡矩阵 $K$ 并验证 $\\lvert K\\rvert = 2 \\neq 0$（$K$ 可逆），即可推出 $\\beta_1, \\beta_2, \\beta_3$ 线性无关",
        s1_a="验证过渡矩阵 $K$ 可逆（$\\lvert K\\rvert \\neq 0$）或证 $Kx = 0$ 只有零解，即可保秩推出线性无关。",
        s2_a="构造过渡矩阵 $K$ 并验证 $\\lvert K\\rvert = 2 \\neq 0$（$K$ 可逆），即可推出 $\\beta_1, \\beta_2, \\beta_3$ 线性无关",
    )

    # 13. Expected_answer math cleanup & sub_options leak/duplicate fixes
    hm_u13_t06 = banks_by_id["h_math.u13.t06.s3"]
    hm_u13_t06["stem_zh_template"] = str(hm_u13_t06.get("stem_zh_template") or "").replace(
        "极值 $ {y0} $", "极值 {y0}"
    ).replace("极值 $\\,{y0}$", "极值 {y0}").replace("极值 ${y0}$", "极值 {y0}")

    hm_u10_t06 = banks_by_id["h_math.u10.t06.s2"]
    for st in hm_u10_t06.get("steps") or []:
        if st.get("step_id") == "s2":
            st["expected_answer"] = "{k}x + {y0} = {x0}"

    # Clean 5 broken LLM JSON-splice newline fragments in distractor options
    _replace_str_recursive(
        banks_by_id["h_phys.u02.t07.s1"],
        "两根橡皮\n皮筋的拉力之和等于零，但方向相同",
        "两根橡皮筋的拉力之和等于零，但方向相同",
    )
    _replace_str_recursive(
        banks_by_id["h_phys.u05.t04.s1"],
        "直接算 $W=Fs$ 忽略力与位移夹角，或阻力做功丢负\n负号",
        "直接算 $W=Fs$ 忽略力与位移夹角，或阻力做功漏写负号",
    )
    _replace_str_recursive(
        banks_by_id["h_phys.u06.t09.s1"],
        "对单物体列动能定理时，漏算重力或摩擦力功，导致计算结果错误」,\n 「w3」:「认为负电荷沿电场线移动时，其电势能降低，忽略 $q<0$ 的影响」",
        "对单物体列动能定理时，漏算重力或摩擦力功，导致计算结果错误",
    )
    _replace_str_recursive(
        banks_by_id["h_phys.u07.t07.s2"],
        '混淆 $\\text{N, J, W, T}$ 等导出单位的拆解与幂次合并错误",\n 的拆解与幂次合并错误',
        "混淆 $\\text{N, J, W, T}$ 等导出单位的拆解与幂次合并",
    )
    _replace_str_recursive(
        banks_by_id["u_calc.u03.t06.s1"],
        '直接对 $0\\cdot\\infty$ 或 $\\infty-\\infty$ 形式使用洛必达法则",\n 加减法相消中滥用低阶等价无穷小，导致主项抵消变成伪零',
        "直接对 $0\\cdot\\infty$ 或 $\\infty-\\infty$ 形式使用洛必达法则",
    )

    # Clean j_math.u08.t04.s2 UT KaTeX + u_linalg.u08.t08.s2 / u_linalg.u10.t06.s3 prose-in-math stems
    jm08_ut = banks_by_id["j_math.u08.t04.s2"].get("unseen_transfer")
    if isinstance(jm08_ut, dict):
        jm08_ut["stem_zh"] = "计算 $2\\sqrt{3} + \\frac{\\sqrt{2}}{2} - \\frac{\\sqrt{3}+1}{2}$ 的值。"

    banks_by_id["u_linalg.u08.t08.s2"]["stem_zh_template"] = (
        "在 $n$ 阶实对称矩阵 $A$（「{sc}」，{p}）的背景下，请分步判定矩阵 $A$ 正定的充要条件。"
    )
    banks_by_id["u_linalg.u10.t06.s3"]["stem_zh_template"] = (
        "在「{sc}」的情境中（{p}），考虑线性空间 $V$ 上线性变换 $T$ 的核 $\\ker(T)$ 与像 $\\mathrm{Im}(T)$ 的维数之和与交集的结论。"
    )
    banks_by_id["u_calc.u12.t07.s3"]["stem_zh_template"] = (
        "在求幂级数 {p} 的收敛半径 $R$ 与收敛域时，请根据「{sc}」情境判定正确的求解步骤。"
    )
    hc_u05_t07 = banks_by_id["h_chem.u05.t07.s3"]
    hc_u05_t07["stem_zh_template"] = (
        "围绕核心物质「{p}」，在高中化学必修必做实验 #9「{sc}」的情境中，请分步判断反应机理及实验操作注意事项。"
    )
    _replace_str_recursive(hc_u05_t07, r"$\cO_3$", r"$\text{Na}_2\text{CO}_3$")

    jm_u07_t11 = banks_by_id["j_math.u07.t11.s3"]
    for st in jm_u07_t11.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{k}x^2 + {d}x - {m} = 0"

    hb_u12_t03 = banks_by_id["h_bio.u12.t03.s4"]
    for st in hb_u12_t03.get("steps") or []:
        if st.get("step_id") == "s2":
            for h in st.get("hints") or []:
                so = h.get("sub_options")
                if (
                    isinstance(so, list)
                    and len(so) >= 3
                    and "抗 A 敏 B" in str(so[0])
                    and "抗 A 敏 B" in str(so[2])
                ):
                    so[2] = "敏 A 敏 B"

    jm_u13_t03 = banks_by_id["j_math.u13.t03.s2"]
    for row in jm_u13_t03.get("variant_pool") or []:
        if isinstance(row, dict) and isinstance(row.get("sign_zh"), str):
            row["sign_zh"] = _clean_option_text(row["sign_zh"])

    # 14. Sync j_math.u06.t04.s2 unseen_transfer fixes, h_math.u07.t02.s2 frustum UT,
    #     u_prob.u02.t11.s2 stem cleanup & attach diagram_svg to L2 unseen_transfer
    up_u02_t11 = banks_by_id["u_prob.u02.t11.s2"]
    up_u02_t11["stem_zh_template"] = (
        "在随机变量密度变换（{sc}）中，已知 {p}，请用密度公式法 "
        "$f_Y(y) = f_X(h(y))\\lvert h'(y)\\rvert$ 求随机变量 $Y$ 的密度函数并更新其支集。"
    )

    hm07_ut = banks_by_id["h_math.u07.t02.s2"].get("unseen_transfer")
    if isinstance(hm07_ut, dict):
        hm07_ut["stem_zh"] = (
            "计算棱台体积时，若把台体公式错写成梯形均值 $V = \\frac{1}{2}h(S_1 + S_2)$ "
            "而漏掉几何平均项 $\\sqrt{S_1 S_2}$，应如何根据棱台上下底面积 $S_1, S_2$ 与高 $h$ 纠正？"
        )
        hm07_ut["action_zh"] = (
            "棱台体积必须保留上下底面积的几何平均项 $\\sqrt{S_1 S_2}$，正确公式为 "
            "$V = \\frac{1}{3}h(S_1 + S_2 + \\sqrt{S_1 S_2})$。"
        )
        hm07_ut["why_zh"] = (
            "当 $S_1 \\ne S_2$ 时，$\\frac{1}{2}(S_1+S_2) > \\frac{1}{3}(S_1+S_2+\\sqrt{S_1 S_2})$，"
            "漏掉几何平均项直接取算术均值会高估棱台体积。"
        )
        for fo in hm07_ut.get("final_options") or []:
            if fo.get("key") == "A":
                fo["text"] = "改用标准棱台体积公式 $V = \\frac{1}{3}h(S_1 + S_2 + \\sqrt{S_1 S_2})$，补全几何平均项 $\\sqrt{S_1 S_2}$。"
        for st in hm07_ut.get("steps") or []:
            if st.get("step_id") == "s1":
                st["action_zh"] = hm07_ut["action_zh"]
                st["why_zh"] = hm07_ut["why_zh"]
                st["options"]["A"] = "棱台体积公式须为 $V = \\frac{1}{3}h(S_1 + S_2 + \\sqrt{S_1 S_2})$，包含几何平均项 $\\sqrt{S_1 S_2}$。"
                st["options"]["B"] = "把棱台体积错成算术梯形均值 $\\frac{1}{2}h(S_1+S_2)$，或直接按直柱体 $S_1 h$ 计算"
                for h in st.get("hints") or []:
                    if h.get("level") == 1:
                        h["prompt_zh"] = "算台体体积必用直高 $h$，且不可遗漏上下底面积几何平均项 $\\sqrt{S_1 S_2}$。"
                    elif h.get("level") == 3:
                        h["prompt_zh"] = f"核心原理：{hm07_ut['why_zh']}"
            elif st.get("step_id") == "s2":
                st["action_zh"] = hm07_ut["action_zh"]
                st["why_zh"] = hm07_ut["why_zh"]
                st["options"]["A"] = "改用标准棱台体积公式 $V = \\frac{1}{3}h(S_1 + S_2 + \\sqrt{S_1 S_2})$，补全几何平均项 $\\sqrt{S_1 S_2}$。"
                for h in st.get("hints") or []:
                    if h.get("level") == 3:
                        h["prompt_zh"] = f"正确结论：{st['options']['A']}"

    jm04_ut = banks_by_id["j_math.u06.t04.s2"].get("unseen_transfer")
    if isinstance(jm04_ut, dict):
        _replace_str_recursive(jm04_ut, r"\angle D = \angle C", r"\angle F = \angle C")
        _replace_str_recursive(jm04_ut, "\x07ngle", r"\angle")

    for svg_kid in (
        "j_math.u06.t04.s2",
        "j_math.u06.t07.s1",
        "h_math.u07.t02.s2",
        "h_math.u07.t05.s2",
        "j_chem.u09.t05.s3",
        "j_math.u03.t01.s2",
        "j_math.u03.t05.s2",
        "j_math.u10.t01.s1",
        "j_phys.u10.t12.s1",
        "h_phys.u09.t05.s1",
    ):
        sp_svg = banks_by_id[svg_kid]
        if isinstance(sp_svg.get("unseen_transfer"), dict) and sp_svg.get("diagram_svg"):
            sp_svg["unseen_transfer"]["diagram_svg"] = sp_svg["diagram_svg"]


# ---------------------------------------------------------------------------
# Option Spoiler, Plaintext Misconception, Collision & Double-Subscript Cleanup
# ---------------------------------------------------------------------------

_DBL_SUB_RE = re.compile(r"([A-Za-z0-9}])__([A-Za-z0-9\\{])")
_DBL_SUP_RE = re.compile(r"([A-Za-z0-9}])\^\^([A-Za-z0-9\\{])")

_PLAINTEXT_SPOILER_REWRITES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"忘定"), "未先确定"),
    (re.compile(r"误得"), "错算为"),
    (re.compile(r"错取"), "直接取"),
    (re.compile(r"漏除空气"), "未先除去空气"),
    (re.compile(r"漏除"), "未除以"),
    (re.compile(r"漏乘"), "未乘以"),
    (re.compile(r"忘乘"), "未乘以"),
    (re.compile(r"忘除"), "未除以"),
    (re.compile(r"漏加"), "未加上"),
    (re.compile(r"忘加"), "未加上"),
    (re.compile(r"误按"), "直接按"),
    (re.compile(r"误把"), "直接将"),
    (re.compile(r"错把"), "直接将"),
    (re.compile(r"误将"), "直接将"),
    (re.compile(r"错将"), "直接将"),
    (re.compile(r"忽略了([^。；，,]*?)定义域"), r"未考虑\1定义域"),
    (re.compile(r"混淆了([^。；，,]*?)与"), r"等同处理\1与"),
    (re.compile(r"颠倒了([^。；，,]*?)顺序"), r"互换了\1先后次序"),
)


def _fix_double_sub_super_text(text: str) -> str:
    if "__" not in text and "^^" not in text:
        return text
    out = text
    for _ in range(3):
        out = _DBL_SUB_RE.sub(r"\1_\2", out)
        out = _DBL_SUP_RE.sub(r"\1^\2", out)
    return out


def _clean_option_text(text: str) -> str:
    s = _repair_ctrl_and_backticks(_fix_double_sub_super_text(str(text or "")))
    s = sanitize_student_choice_text(s, lang="zh")
    for pat, rep in _PLAINTEXT_SPOILER_REWRITES:
        s = pat.sub(rep, s)
    return _escape_js_template_var_math(normalize_spaced_inline_math(_pre_tighten_placeholder_math(s)).strip())


def _fix_known_option_collisions(banks_by_id: dict[str, dict[str, Any]]) -> None:
    # 1. h_chem.u03.t02.s3 scenario 2
    hc = banks_by_id["h_chem.u03.t02.s3"]
    for sc in (hc.get("variant_pool") or {}).get("scenarios") or []:
        if isinstance(sc, dict) and "计量数未约简" in str(sc.get("w1") or ""):
            sc["w1"] = (
                "$10\\text{Fe}^{2+} + 2\\text{MnO}_4^- + 16\\text{H}^+ = "
                "10\\text{Fe}^{3+} + 2\\text{Mn}^{2+} + 8\\text{H}_2\\text{O}$"
            )
            if "原子数目不守恒" in str(sc.get("w3") or ""):
                sc["w3"] = (
                    "$5\\text{Fe}^{2+} + \\text{MnO}_4^- + 4\\text{H}^+ = "
                    "5\\text{Fe}^{3+} + \\text{Mn}^{2+} + 4\\text{H}_2\\text{O}$"
                )

    # 2. h_math.u04.t06.s1 scenario 4 (wrap formulas in $...$ so (1 + cos2\alpha) is never stripped)
    hm_u04 = banks_by_id["h_math.u04.t06.s1"]
    for sc in (hm_u04.get("variant_pool") or {}).get("scenarios") or []:
        if isinstance(sc, dict) and "降幂公式" in str(sc.get("sc") or ""):
            sc["ok"] = "$\\cos^2\\alpha = \\frac{1 + \\cos 2\\alpha}{2}$"
            sc["w1"] = "$\\cos^2\\alpha = \\frac{1 - \\cos 2\\alpha}{2}$"
            sc["w2"] = "$\\cos^2\\alpha = \\frac{1 + \\sin 2\\alpha}{2}$"
            sc["w3"] = "$\\cos^2\\alpha = \\frac{1 - \\sin 2\\alpha}{2}$"

    # 3. h_phys.u13.t07.s4 scenarios (remove invalid (强子)/(轻子)/(光子) & keep distinct)
    hp_u13 = banks_by_id["h_phys.u13.t07.s4"]
    hp_u13["variant_pool"]["scenarios"] = [
        {
            "sc": "α粒子散射实验",
            "ok": "α粒子散射实验中，α粒子被金箔中的原子核大角度散射，揭示了原子的核式结构。",
            "w1": "α粒子散射实验中，α粒子与核外电子碰撞发生大角度偏转，说明正电荷均匀分布。",
            "w2": "α粒子散射实验中，反应方程里必须写出中子 ${}_0^1\\text{n}$ 才能守恒。",
            "w3": "α粒子散射实验中，原子核的质量数无需守恒。",
        },
        {
            "sc": "光电效应实验",
            "ok": "光电效应实验中，只有入射光频率大于极限频率时，金属表面才能逸出光电子。",
            "w1": "光电效应实验中，任意频率的弱光只要照射时间足够长就能打出光电子。",
            "w2": "光电效应实验中，增大入射光强度会直接提高光电子的最大初动能。",
            "w3": "光电效应实验中，遏止电压与入射光频率无关。",
        },
        {
            "sc": "β衰变实验",
            "ok": "β衰变实验中，原子核内的中子转化为质子并释放出电子 ${}_{-1}^0\\text{e}$。",
            "w1": "β衰变实验中，释放出的电子来自原子核外层电子轨道。",
            "w2": "β衰变实验中，原子核的质量数会减少 4、电荷数减少 2。",
            "w3": "β衰变实验中，增大光强能够加快放射性元素的衰变半衰期。",
        },
        {
            "sc": "γ射线探测实验",
            "ok": "γ射线是高能电磁波（光子），不带电且具有很强的穿透能力。",
            "w1": "γ射线是带正电的氦核流，电离能力最强而穿透力最弱。",
            "w2": "γ射线在磁场中会发生明显偏转，且方程中需补入中子 ${}_0^1\\text{n}$。",
            "w3": "γ衰变发生后，原子核的电荷数必然加 1。",
        },
        {
            "sc": "核反应方程配平",
            "ok": "核反应方程中，反应前后的电荷数之和与质量数之和均保持守恒。",
            "w1": "核反应方程中，只有质量数守恒，电荷数可以不守恒。",
            "w2": "核反应方程中，正电子 ${}_{+1}^0\\text{e}$ 与负电子 ${}_{-1}^0\\text{e}$ 可互换。",
            "w3": "核反应释放核能时质量数不再守恒。",
        },
    ]

    # 4. j_math.u01.t06.s3 scenarios
    jm_u01 = banks_by_id["j_math.u01.t06.s3"]
    for sc in (jm_u01.get("variant_pool") or {}).get("scenarios") or []:
        if not isinstance(sc, dict):
            continue
        sc_t = str(sc.get("sc") or "")
        if "a x^2" in sc_t:
            sc["w2"] = "次数为 1"
        elif "x^3" in sc_t and "2x^2" not in sc_t:
            sc["w2"] = "次数为 2"
        elif "2x^2" in sc_t:
            sc["w2"] = "最高次项次数为 5"
        elif "x^4" in sc_t and "3x^2" not in sc_t:
            sc["w2"] = "次数为 2"
        elif "3x^2" in sc_t:
            sc["w2"] = "最高次项次数为 7"

    # 5. j_math.u03.t06.s1 (distinct opt_ok/opt_w1/opt_w2/opt_w3 without parens)
    jm_u03 = banks_by_id["j_math.u03.t06.s1"]
    vp_03 = jm_u03.get("variant_pool")
    if isinstance(vp_03, list):
        for row in vp_03:
            if not isinstance(row, dict):
                continue
            ctx = str(row.get("ctx") or "")
            if "判定" in ctx:
                row["opt_ok"] = "由同位角相等判定两直线平行"
                row["opt_w1"] = "由内错角相等直接判定两直线垂直"
                row["opt_w2"] = "由同旁内角相等判定两直线平行"
                row["opt_w3"] = "由两直线平行推出同位角相等"
            elif "性质" in ctx:
                row["opt_ok"] = "由两直线平行推出内错角相等"
                row["opt_w1"] = "由两直线平行推出同旁内角相等"
                row["opt_w2"] = "由内错角相等直接得出两直线垂直"
                row["opt_w3"] = "由两直线相交推出同位角相等"
            else:
                row["opt_ok"] = "由两直线相交得出对顶角相等"
                row["opt_w1"] = "由两直线相交得出邻补角相等"
                row["opt_w2"] = "由顶点重合即判定两角为对顶角"
                row["opt_w3"] = "由两直线平行得出对顶角互补"

    # 6. u_calc.u10.t06.s3 (s2 options & scenarios)
    uc_u10 = banks_by_id["u_calc.u10.t06.s3"]
    for sc in (uc_u10.get("variant_pool") or {}).get("scenarios") or []:
        if isinstance(sc, dict):
            sc["w2"] = "无穷限 $\\int_1^\\infty x^{-p}dx$ 在 $p<1$ 时收敛，瑕积分 $\\int_0^1 x^{-p}dx$ 在 $p>1$ 时收敛"
    for st in uc_u10.get("steps") or []:
        if st.get("step_id") == "s2":
            st["action_zh"] = "无穷限 $\\int_1^\\infty x^{-p}dx$ 当 $p>1$ 时收敛，瑕积分 $\\int_0^1 x^{-p}dx$ 当 $p<1$ 时收敛。"
            st["options"] = {
                "A": "无穷限 $\\int_1^\\infty x^{-p}dx$ 当 $p>1$ 时收敛，瑕积分 $\\int_0^1 x^{-p}dx$ 当 $p<1$ 时收敛",
                "B": "无穷限 $\\int_1^\\infty x^{-p}dx$ 当 $p<1$ 时收敛，瑕积分 $\\int_0^1 x^{-p}dx$ 当 $p>1$ 时收敛",
                "C": "无穷限 $\\int_1^\\infty x^{-p}dx$ 与瑕积分 $\\int_0^1 x^{-p}dx$ 均在 $p<1$ 时收敛",
            }

    # 7. u_calc.u12.t06.s3 (if not already merged)
    _fix_u_calc_u12_t06_s3(banks_by_id["u_calc.u12.t06.s3"])

    # 8. h_bio.u12.t01.s3 scenario 2 (ok="抗 A 敏 B（插入失活）" collides with w2="抗 A 敏 B（未插入失活）" after sanitization)
    hb_u12 = banks_by_id["h_bio.u12.t01.s3"]
    for sc in (hb_u12.get("variant_pool") or {}).get("scenarios") or []:
        if (
            isinstance(sc, dict)
            and "抗 A 敏 B" in str(sc.get("ok") or "")
            and "抗 A 敏 B" in str(sc.get("w2") or "")
        ):
            sc["w2"] = "敏 A 敏 B"


def _sanitize_spec_options_and_rekey(sp: dict[str, Any]) -> None:
    # 1. Clean variant_pool scenario option slots (including any param referenced ONLY in options/sub_options)
    stem_text = f"{sp.get('stem_zh_template') or ''} {sp.get('stem_zh') or ''}"
    stem_phs = set(re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", stem_text))
    opt_phs: set[str] = {"ok", "w1", "w2", "w3", "opt_ok", "opt_w1", "opt_w2", "opt_w3"}
    for st in sp.get("steps") or []:
        if not isinstance(st, dict):
            continue
        for ov in (st.get("options") or {}).values() if isinstance(st.get("options"), dict) else (st.get("options") or []):
            opt_phs.update(re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", str(ov or "")))
        for h in st.get("hints") or []:
            if isinstance(h, dict):
                so = h.get("sub_options")
                for sv in so.values() if isinstance(so, dict) else (so or []):
                    opt_phs.update(re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", str(sv or "")))
    opt_phs -= stem_phs

    vp = sp.get("variant_pool")
    if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
        for sc in vp["scenarios"]:
            if isinstance(sc, dict):
                for key in opt_phs:
                    if key in sc and isinstance(sc[key], str):
                        sc[key] = _clean_option_text(sc[key])
    elif isinstance(vp, list):
        for row in vp:
            if isinstance(row, dict):
                for key in opt_phs:
                    if key in row and isinstance(row[key], str):
                        row[key] = _clean_option_text(row[key])

    # 2. Clean eedi_choices & final_options
    if isinstance(sp.get("eedi_choices"), list):
        for ch in sp["eedi_choices"]:
            if isinstance(ch, dict) and isinstance(ch.get("text_zh"), str):
                ch["text_zh"] = _clean_option_text(ch["text_zh"])
    if isinstance(sp.get("final_options"), list):
        for fo in sp["final_options"]:
            if isinstance(fo, dict) and isinstance(fo.get("text"), str):
                fo["text"] = _clean_option_text(fo["text"])

    # 3. Clean steps (and re-key expected_answer & distractor_misconceptions if body-keyed)
    for st in sp.get("steps") or []:
        if not isinstance(st, dict):
            continue
        is_choice = st.get("answer_type") == "choice" or bool(st.get("options"))
        body_map: dict[str, str] = {}
        opts = st.get("options")
        if isinstance(opts, dict):
            new_opts: dict[str, str] = {}
            for ok, ov in opts.items():
                raw_v = str(ov)
                cleaned_v = _clean_option_text(raw_v) if is_choice else _fix_double_sub_super_text(raw_v)
                new_opts[ok] = cleaned_v
                if raw_v.strip():
                    body_map[raw_v.strip()] = cleaned_v
            st["options"] = new_opts
        elif isinstance(opts, list):
            new_list: list[str] = []
            for ov in opts:
                raw_v = str(ov)
                cleaned_v = _clean_option_text(raw_v) if is_choice else _fix_double_sub_super_text(raw_v)
                new_list.append(cleaned_v)
                if raw_v.strip():
                    body_map[raw_v.strip()] = cleaned_v
            st["options"] = new_list

        if is_choice:
            exp_raw = str(st.get("expected_answer") or "").strip()
            if exp_raw in body_map:
                st["expected_answer"] = body_map[exp_raw]
            elif exp_raw and not (isinstance(opts, dict) and exp_raw in opts):
                st["expected_answer"] = _clean_option_text(exp_raw)

            dm = st.get("distractor_misconceptions")
            if isinstance(dm, dict):
                new_dm: dict[str, str] = {}
                for dk, dv in dm.items():
                    dk_s = str(dk).strip()
                    if isinstance(opts, dict) and dk_s in opts:
                        new_dm[dk_s] = str(dv).strip()
                    elif dk_s in body_map:
                        new_dm[body_map[dk_s]] = str(dv).strip()
                    else:
                        new_dm[_clean_option_text(dk_s)] = str(dv).strip()
                st["distractor_misconceptions"] = new_dm

        for h in st.get("hints") or []:
            if not isinstance(h, dict):
                continue
            so = h.get("sub_options")
            sub_map: dict[str, str] = {}
            if isinstance(so, dict):
                new_so: dict[str, str] = {}
                for sok, sov in so.items():
                    raw_sv = str(sov)
                    cl_sv = _clean_option_text(raw_sv)
                    new_so[sok] = cl_sv
                    if raw_sv.strip():
                        sub_map[raw_sv.strip()] = cl_sv
                h["sub_options"] = new_so
            elif isinstance(so, list):
                new_sl: list[str] = []
                for sov in so:
                    raw_sv = str(sov)
                    cl_sv = _clean_option_text(raw_sv)
                    new_sl.append(cl_sv)
                    if raw_sv.strip():
                        sub_map[raw_sv.strip()] = cl_sv
                h["sub_options"] = new_sl
            if h.get("sub_answer_type") == "choice":
                se_raw = str(h.get("sub_expected") or "").strip()
                if se_raw in sub_map:
                    h["sub_expected"] = sub_map[se_raw]
                elif se_raw and not (isinstance(so, dict) and se_raw in so):
                    h["sub_expected"] = _clean_option_text(se_raw)

    # 4. Recursively clean unseen_transfer options too
    ut = sp.get("unseen_transfer")
    if isinstance(ut, dict):
        _sanitize_spec_options_and_rekey(ut)


def _normalize_display_fields_recursive(obj: Any, *, key_name: str = "") -> Any:
    if isinstance(obj, str):
        if key_name in _NON_DISPLAY_KEYS:
            return _escape_js_template_var_math(_repair_ctrl_and_backticks(obj))
        fixed = _pre_tighten_placeholder_math(_fix_double_sub_super_text(obj))
        return _escape_js_template_var_math(normalize_spaced_inline_math(fixed))
    if isinstance(obj, list):
        return [_normalize_display_fields_recursive(item, key_name=key_name) for item in obj]
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            ks = str(k)
            new_k = (
                _escape_js_template_var_math(
                    normalize_spaced_inline_math(
                        _pre_tighten_placeholder_math(_fix_double_sub_super_text(ks))
                    )
                )
                if isinstance(k, str) and ("$" in ks or "__" in ks or "^^" in ks)
                else k
            )
            out[new_k] = _normalize_display_fields_recursive(v, key_name=ks)
        return out
    return obj


def main() -> int:
    reg = get_atlas_registry()
    unit_files = sorted(_BANKS_ROOT.rglob("u*.json"))
    assert len(unit_files) == 121, f"Expected 121 unit bank files, got {len(unit_files)}"

    file_payloads: list[tuple[Path, dict[str, Any]]] = []
    banks_by_id: dict[str, dict[str, Any]] = {}
    id_to_file_idx: dict[str, tuple[int, int]] = {}

    for f_idx, uf in enumerate(unit_files):
        payload = json.loads(uf.read_text(encoding="utf-8"))
        file_payloads.append((uf, payload))
        for s_idx, sp in enumerate(payload.get("specs") or []):
            kid = str(sp["sub_kc_id"])
            banks_by_id[kid] = sp
            id_to_file_idx[kid] = (f_idx, s_idx)

    # 1. Safe merge editorial_v2
    merged_ids = _merge_editorial_v2(banks_by_id, _DEFAULT_EDITORIAL_PATH, reg)

    # 2. Local chem leak fix (h_bio.u05.t07.s3 -> 19/19 eliminated)
    chem_fixed = _fix_chem_leaks_locally(banks_by_id)

    # 3. Targeted fixes (4 corrupted + apology + 4 screenshot + j_math.u06.t01 + 6 figure-ref)
    _apply_targeted_fixes(banks_by_id)

    # 4. Known option collisions after sanitization
    _fix_known_option_collisions(banks_by_id)

    # 5. Bank-wide option sanitization + double sub/super + spaced inline math
    for kid in sorted(banks_by_id):
        sp = banks_by_id[kid]
        _sanitize_spec_options_and_rekey(sp)
        banks_by_id[kid] = _normalize_display_fields_recursive(sp)

    # 6. Validate targeted & merged items across 50 seeds before writing
    targeted_validate_ids = sorted(
        set(merged_ids)
        | {
            "h_bio.u05.t07.s3",
            "h_bio.u12.t01.s2",
            "u_prob.u10.t06.s1",
            "j_chem.u09.t06.s1",
            "h_math.u02.t05.s2",
            "u_prob.u06.t07.s1",
            "h_phys.u07.t04.s3",
            "j_math.u06.t04.s2",
            "j_math.u06.t07.s1",
            "h_math.u07.t02.s2",
            "h_math.u07.t05.s2",
            "j_math.u06.t01.s1",
            "j_math.u06.t01.s2",
            "j_chem.u09.t05.s3",
            "j_math.u03.t01.s2",
            "j_math.u03.t05.s2",
            "j_math.u10.t01.s1",
            "j_phys.u10.t12.s1",
            "h_phys.u09.t05.s1",
            "h_chem.u03.t02.s3",
            "h_math.u04.t06.s1",
            "h_phys.u13.t07.s4",
            "j_math.u01.t06.s3",
            "j_math.u03.t06.s1",
            "u_calc.u10.t06.s3",
            "u_calc.u12.t06.s3",
            "h_bio.u12.t01.s3",
            "h_chem.u01.t08.s2",
            "u_calc.u01.t04.s2",
            "h_math.u10.t06.s2",
            "j_math.u07.t11.s3",
            "h_bio.u12.t03.s4",
            "j_math.u13.t03.s2",
            "j_chem.u04.t03.s2",
            "j_chem.u06.t05.s4",
            "j_chem.u06.t07.s2",
            "j_chem.u09.t09.s2",
            "j_phys.u02.t02.s2",
            "j_phys.u12.t02.s2",
            "j_phys.u12.t05.s2",
            "u_prob.u02.t11.s2",
            "h_math.u13.t06.s3",
            "h_chem.u05.t07.s3",
            "h_math.u14.t02.s1",
            "u_linalg.u07.t01.s1",
            "u_linalg.u04.t12.s3",
        }
    )

    ut_stems: dict[str, list[str]] = {}
    for kid in sorted(banks_by_id):
        ut = banks_by_id[kid].get("unseen_transfer")
        if isinstance(ut, dict) and ut.get("stem_zh"):
            ut_stems.setdefault(str(ut["stem_zh"]).strip(), []).append(kid)
    dup_uts = {s: ks for s, ks in ut_stems.items() if len(ks) > 1}
    if dup_uts:
        raise AssertionError(f"Duplicate unseen_transfer.stem_zh across banks: {dup_uts}")
    failures: list[tuple[str, str]] = []
    for kid in targeted_validate_ids:
        ok, reason = _validate_raw_spec_50seeds(
            banks_by_id[kid], reg, seeds=50, check_spoilers=True
        )
        if not ok:
            failures.append((kid, reason))
    if failures:
        raise AssertionError(f"50-seed validation failures on targeted/merged items: {failures[:10]}")

    # 7. Write updated bank files back cleanly
    for kid, (f_idx, s_idx) in id_to_file_idx.items():
        file_payloads[f_idx][1]["specs"][s_idx] = banks_by_id[kid]

    for uf, payload in file_payloads:
        uf.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    print(
        json.dumps(
            {
                "bank_files_updated": len(file_payloads),
                "total_specs": len(banks_by_id),
                "editorial_v2_merged_count": len(merged_ids),
                "chem_leaks_fixed_locally": chem_fixed,
                "targeted_50seed_verified": len(targeted_validate_ids),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
