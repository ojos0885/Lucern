"""Structural quality scanner for all 121 unit bank files (3,991 specs).

CLI:
  python scripts/content_factory/audit_bank_structural_quality.py --summary
  python scripts/content_factory/audit_bank_structural_quality.py --summary --json-out report.json --seeds 50
"""

from __future__ import annotations

import argparse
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
)
from deeptutor.services.practice.step_scaffold_runtime import (
    _normalize_raw_transfer_entry,
    _prepare_problem_spec,
)

_BANKS_ROOT = _REPO_DT_SRC / "deeptutor" / "learning" / "atlas" / "banks"
_CHEM_LEAK_SUBSTR = "混淆反应条件或忽略粒子守恒约束"
_DOUBLE_SUB_SUPER_RE = re.compile(r"(?:__|\^\^)")
_STRICT_FIG_REF_RE = re.compile(
    r"(?:如图|下图|如图所示|如下图|图中的|图\s*\d|图\s*[（(][A-Za-z0-9甲乙丙丁][）)]|如右图|如左图)"
)

_LATEX_CMD_BRACE_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|stackrel|underset|overset|binom|dbinom|tbinom)\{[^{}]*\}\{[^{}]*\}"
    r"|\\begin\{(?:array|tabular)\}\{[^{}]*\}"
    r"|\\(?:text|textsf|textbf|textit|sqrt(?:\[[^\[\]]*\])?|xrightarrow|xleftarrow|overrightarrow|overleftarrow|overbrace|underbrace|widehat|widetilde|boldsymbol|begin|end|mathrm|mathbf|mathit|mathbb|mathcal|overline|underline|vec|hat|bar|tilde|dot|ddot|left|right|color|boxed|cancel|operatorname|limits|pmod|bmod)\{[^{}]*\}"
    r"|[_^]\{[^{}]*\}"
    r"|\\\{[^{}]*\\\}"
    r"|\{\}(?=[_^])"
)
_RAW_PH_RE = re.compile(r"(?:\$\{[^{}]+\}|\{\{[^{}]*\}\}|\{[A-Za-z_][^{}]*\})")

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


_INDEP_CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _is_independent_currency_span(inner: str) -> bool:
    s = inner.strip()
    if not s or not s[0].isdigit():
        return False
    # Math expressions/ratios/ranges/commands are never currency
    if re.search(r"[\\^_{}=<>:|()\[\]±×÷·+\-*/]", s):
        return False
    if re.fullmatch(r"-?\d+(?:\.\d+)?(?:\s*,\s*-?\d+(?:\.\d+)?)+", s):
        return False
    return bool(re.search(r"[\u4e00-\u9fff]", s))


def _has_independent_spaced_math_or_ctrl(text: str) -> bool:
    if not text:
        return False
    if _INDEP_CTRL_RE.search(text):
        return True
    if "$" not in text:
        return False
    i = 0
    n = len(text)
    while i < n:
        if text.startswith("```", i):
            end = text.find("```", i + 3)
            i = (end + 3) if end != -1 else (i + 3)
            continue
        if text[i] == "`":
            k = 1
            while i + k < n and text[i + k] == "`":
                k += 1
            end = text.find("`" * k, i + k)
            if end != -1 and "\n" not in text[i + k : end]:
                # Flag math wrapped inside backticks like `$ x \leq -1.5 $` or `$a=1$, $b=2$`
                code_inner = text[i + k : end]
                if code_inner.count("$") >= 2:
                    return True
                i = end + k
                continue
            i += k
            continue
        if text[i] == "\\" and i + 1 < n:
            i += 2
            continue
        if text.startswith("$$", i):
            end = text.find("$$", i + 2)
            i = (end + 2) if end != -1 else (i + 2)
            continue
        if text[i] == "$":
            j = i + 1
            closed = -1
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == "\n":
                    # Literal newline inside single-$ inline math span
                    break
                if text[j] == "$":
                    if j + 1 < n and text[j + 1] == "$":
                        break
                    closed = j
                    break
                j += 1
            if closed == -1:
                i += 1
                continue
            inner = text[i + 1 : closed]
            if "`" in inner:
                return True
            trimmed = inner.strip()
            nxt = text[closed + 1] if closed + 1 < n else ""
            if (
                not trimmed
                or (bool(nxt.isdigit()) and not re.search(r"\\[A-Za-z]+|[\^_]", trimmed))
                or _is_independent_currency_span(inner)
            ):
                i += 1
                continue
            if inner != trimmed:
                return True
            i = closed + 1
            continue
        i += 1
    return False


def _find_raw_spaced_math(obj: Any, *, key_name: str = "") -> bool:
    if isinstance(obj, str):
        if key_name in _NON_DISPLAY_KEYS:
            return False
        return _has_independent_spaced_math_or_ctrl(obj)
    if isinstance(obj, list):
        return any(_find_raw_spaced_math(x, key_name=key_name) for x in obj)
    if isinstance(obj, dict):
        if any(
            isinstance(k, str) and "$" in k and _has_independent_spaced_math_or_ctrl(k)
            for k in obj
        ):
            return True
        return any(
            _find_raw_spaced_math(v, key_name=str(k)) for k, v in obj.items()
        )
    return False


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


def _iter_spec_display_texts(sp_obj: Any) -> list[str]:
    texts = [
        str(sp_obj.stem_zh or ""),
        str(sp_obj.stem_en or ""),
        str(sp_obj.final_answer or ""),
    ]
    for fo in sp_obj.final_options or []:
        if isinstance(fo, dict) and fo.get("text"):
            texts.append(str(fo["text"]))
    for st in sp_obj.steps:
        texts.extend(
            [
                str(st.prompt_zh or ""),
                str(st.prompt_en or ""),
                str(st.action_zh or ""),
                str(st.why_zh or ""),
                str(st.expected_answer or ""),
            ]
        )
        if isinstance(st.options, dict):
            texts.extend(str(v) for v in st.options.values())
        elif isinstance(st.options, list):
            texts.extend(str(v) for v in st.options)
        for h in st.hints:
            texts.extend([str(h.prompt_zh or ""), str(h.prompt_en or ""), str(h.sub_expected or "")])
            if isinstance(h.sub_options, dict):
                texts.extend(str(v) for v in h.sub_options.values())
            elif isinstance(h.sub_options, list):
                texts.extend(str(v) for v in h.sub_options)
    return texts


def _count_unused_params(raw_spec: dict[str, Any]) -> int:
    vp = raw_spec.get("variant_pool")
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
    if not keys:
        return 0
    txt = json.dumps(
        [
            raw_spec.get("stem_zh_template") or raw_spec.get("stem_zh") or "",
            raw_spec.get("final_answer_template") or raw_spec.get("final_answer") or "",
            raw_spec.get("steps") or [],
            raw_spec.get("eedi_choices") or [],
        ],
        ensure_ascii=False,
    )
    return sum(1 for k in keys if f"{{{k}}}" not in txt)


def _is_meta_step1(raw_spec: dict[str, Any]) -> bool:
    steps = raw_spec.get("steps") or []
    if not steps:
        return False
    opts = steps[0].get("options")
    vals = " ".join(
        str(v) for v in (opts.values() if isinstance(opts, dict) else (opts or []))
    )
    return "核查" in vals and ("忽略" in vals or "仅凭" in vals)


def _has_geom_letter_drift(raw_spec: dict[str, Any]) -> bool:
    stem = str(raw_spec.get("stem_zh_template") or raw_spec.get("stem_zh") or "")
    vp = raw_spec.get("variant_pool")
    if "{p}" in stem and isinstance(vp, dict) and isinstance(vp.get("params"), dict):
        p_vals = vp["params"].get("p") or []
        if isinstance(p_vals, list) and any(
            isinstance(x, str) and re.fullmatch(r"[A-Z]{2}", x) for x in p_vals
        ):
            for st in raw_spec.get("steps") or []:
                act = str(st.get("action_zh") or "")
                opts = json.dumps(st.get("options") or {}, ensure_ascii=False)
                if "{p}" not in act and re.search(r"\b(?:AB|CD|PQ|EF|MN|WX)\b", act):
                    return True
                if "{p}" not in opts and re.search(r"\b(?:AB|CD|PQ|EF|MN|WX)\b", opts):
                    return True
    return False


def _has_impossible_geometry(kid: str, sp_obj: Any) -> bool:
    stem = str(sp_obj.stem_zh or "")
    if sp_obj.subject_id not in ("j_math", "h_math"):
        return False
    # Check explicit triangle side lengths like AB = 3, BC = 4, CA = 8
    sides = re.findall(r"(?:AB|BC|CA|AC)\s*=\s*(\d+(?:\.\d+)?)", stem)
    if len(sides) == 3 and "三角形" in stem:
        a, b, c = sorted(float(x) for x in sides)
        if a <= 0 or a + b <= c:
            return True
    # Check negative side/length parameters in geometry
    if ("三角形" in stem or "直角" in stem) and re.search(r"[A-Z]{2}\s*=\s*-\d+", stem):
        return True
    # Check triangle angle sum > 180 or <= 0 when 2+ angles given
    if "三角形" in stem and "外角" not in stem:
        angles = re.findall(r"\\angle\s*[A-Z]{1,3}\s*=\s*(\d+(?:\.\d+)?)\s*\^?\\circ", stem)
        if len(angles) >= 2:
            vals = [float(x) for x in angles]
            if any(v <= 0 or v >= 180 for v in vals) or sum(vals) >= 180:
                if len(angles) == 2 or sum(vals[:3]) != 180:
                    return True
    return False


def run_audit(seeds: int = 50) -> dict[str, Any]:
    reg = get_atlas_registry()
    unit_files = sorted(_BANKS_ROOT.rglob("u*.json"))

    spaced_inline_math_items: list[str] = []
    double_sub_super_items: list[str] = []
    unreplaced_placeholder_items: list[str] = []
    option_duplicate_or_empty_items: list[str] = []
    option_spoiler_leak_items: list[str] = []
    cross_subject_chem_leak_items: list[str] = []
    dangling_figure_ref_items: list[str] = []

    unused_params_ge3_items: list[str] = []
    meta_check_vs_ignore_step1_items: list[str] = []
    geom_letter_drift_items: list[str] = []
    impossible_geometry_items: list[str] = []
    title_formula_leak_items: list[str] = []

    total_specs = 0

    for uf in unit_files:
        payload = json.loads(uf.read_text(encoding="utf-8"))
        for raw in payload.get("specs") or []:
            total_specs += 1
            kid = str(raw["sub_kc_id"])
            sid = str(raw["subject_id"])

            if _find_raw_spaced_math(raw):
                spaced_inline_math_items.append(kid)

            if sid not in ("j_chem", "h_chem") and _CHEM_LEAK_SUBSTR in json.dumps(
                raw, ensure_ascii=False
            ):
                cross_subject_chem_leak_items.append(kid)

            # Strict figure-ref check (without diagram_svg)
            stem_raw = str(raw.get("stem_zh_template") or raw.get("stem_zh") or "")
            vp = raw.get("variant_pool")
            sc_txt = ""
            if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
                sc_txt = " ".join(
                    str(s.get("sc") or "") for s in vp["scenarios"] if isinstance(s, dict)
                )
            has_svg = bool(str(raw.get("diagram_svg") or "").strip())
            if (_STRICT_FIG_REF_RE.search(stem_raw) or _STRICT_FIG_REF_RE.search(sc_txt)) and not has_svg:
                dangling_figure_ref_items.append(kid)

            if _count_unused_params(raw) >= 3:
                unused_params_ge3_items.append(kid)
            if _is_meta_step1(raw):
                meta_check_vs_ignore_step1_items.append(kid)
            if _has_geom_letter_drift(raw):
                geom_letter_drift_items.append(kid)

            kc = reg.get_kc_or_none(kid)
            kc_title = kc.name_zh if kc else str(raw.get("name_zh") or "")
            if "$" in kc_title and "=" in kc_title:
                title_formula_leak_items.append(kid)

            # Check rendered specs across seeds + unseen_transfer
            ut_raw = raw.get("unseen_transfer")
            candidates: list[tuple[str, Any]] = []
            if isinstance(ut_raw, dict):
                ut_sp = _normalize_raw_transfer_entry(ut_raw, atlas_kc_id=kid, subject_id=sid)
                if ut_sp is not None:
                    candidates.append(("ut", ut_sp))
            for s in range(seeds):
                sp_inst = reg.get_sub_kc_bank_spec(kid, seed=s)
                if sp_inst is None:
                    unreplaced_placeholder_items.append(f"{kid}:seed={s}:none")
                    break
                candidates.append((f"s{s}", sp_inst))

            found_spaced = kid in spaced_inline_math_items
            found_dbl = False
            found_ph = False
            found_dup = False
            found_spoiler = False
            found_imposs_geom = False

            for lbl, sp_obj in candidates:
                if not found_imposs_geom and lbl != "ut" and _has_impossible_geometry(kid, sp_obj):
                    impossible_geometry_items.append(kid)
                    found_imposs_geom = True

                for txt in _iter_spec_display_texts(sp_obj):
                    if not found_spaced and _has_independent_spaced_math_or_ctrl(txt):
                        spaced_inline_math_items.append(kid)
                        found_spaced = True
                    if not found_dbl and _DOUBLE_SUB_SUPER_RE.search(txt):
                        double_sub_super_items.append(f"{kid}({lbl})")
                        found_dbl = True
                    if not found_ph:
                        if "{{" in txt or _find_unreplaced_phs(txt):
                            unreplaced_placeholder_items.append(f"{kid}({lbl})")
                            found_ph = True

                prep, _ = _prepare_problem_spec(sp_obj, seed=lbl)
                for st in prep.steps:
                    if st.options:
                        if isinstance(st.options, dict):
                            keys = list(st.options.keys())
                            vals = [str(st.options[k]).strip() for k in keys]
                            c_idx = (
                                keys.index(st.expected_answer)
                                if st.expected_answer in keys
                                else -1
                            )
                        else:
                            vals = [str(v).strip() for v in st.options]
                            c_idx = (
                                vals.index(st.expected_answer)
                                if st.expected_answer in vals
                                else -1
                            )
                        if not found_dup and (
                            any(not v for v in vals)
                            or len(set(v.casefold() for v in vals)) != len(vals)
                        ):
                            option_duplicate_or_empty_items.append(f"{kid}({lbl}).{st.step_id}")
                            found_dup = True
                        if not found_spoiler:
                            leaks = detect_option_spoiler_leak(vals, c_idx, lang="zh")
                            if leaks:
                                option_spoiler_leak_items.append(
                                    f"{kid}({lbl}).{st.step_id}: {leaks[0]}"
                                )
                                found_spoiler = True

    summary = {
        "total_bank_files": len(unit_files),
        "total_bank_specs": total_specs,
        "seeds_checked": seeds,
        "spaced_inline_math_count": len(spaced_inline_math_items),
        "double_sub_super_count": len(double_sub_super_items),
        "unreplaced_placeholder_count": len(unreplaced_placeholder_items),
        "option_duplicate_or_empty_count": len(option_duplicate_or_empty_items),
        "option_spoiler_leak_count": len(option_spoiler_leak_items),
        "cross_subject_chem_leak_count": len(cross_subject_chem_leak_items),
        "dangling_figure_ref_count": len(dangling_figure_ref_items),
        "dangling_figure_ref_items": dangling_figure_ref_items,
        "unused_params_ge3_count": len(unused_params_ge3_items),
        "meta_check_vs_ignore_step1_count": len(meta_check_vs_ignore_step1_items),
        "geom_letter_drift_count": len(geom_letter_drift_items),
        "impossible_geometry_count": len(impossible_geometry_items),
        "title_formula_leak_count": len(title_formula_leak_items),
    }

    return {
        "summary": summary,
        "items": {
            "spaced_inline_math_items": spaced_inline_math_items,
            "double_sub_super_items": double_sub_super_items,
            "unreplaced_placeholder_items": unreplaced_placeholder_items,
            "option_duplicate_or_empty_items": option_duplicate_or_empty_items,
            "option_spoiler_leak_items": option_spoiler_leak_items,
            "cross_subject_chem_leak_items": cross_subject_chem_leak_items,
            "dangling_figure_ref_items": dangling_figure_ref_items,
            "unused_params_ge3_items": unused_params_ge3_items,
            "meta_check_vs_ignore_step1_items": meta_check_vs_ignore_step1_items,
            "geom_letter_drift_items": geom_letter_drift_items,
            "impossible_geometry_items": impossible_geometry_items,
            "title_formula_leak_items": title_formula_leak_items,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit structural quality across all bank files.")
    parser.add_argument("--summary", action="store_true", help="Print JSON summary to stdout.")
    parser.add_argument("--json-out", type=Path, default=None, help="Write full JSON report to path.")
    parser.add_argument("--seeds", type=int, default=50, help="Number of seeds to check (default: 50).")
    args = parser.parse_args(argv)

    report = run_audit(seeds=max(1, int(args.seeds)))
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    if args.summary or args.json_out is None:
        print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
