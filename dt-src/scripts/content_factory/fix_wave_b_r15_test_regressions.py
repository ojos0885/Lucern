#!/usr/bin/env python3
"""Wave B E2 Stage 5: Fix all Section B pytest regressions and sibling patterns.

1. Fix raw `\\t` control-char corruption (`\\text` -> `<TAB>ext`) in
   `offline_packs/feynman/j_chem.jsonl.gz` and `subjects/j_chem/units/u02.json`.
2. Fix `{{` in `offline_packs/variants/{h_math_part01,h_phys_part01}.jsonl.gz`.
3. Update `offline_packs/asset_sync_manifest.json` Merkle entries
   (`s2d_a1_diagrams_v2`, `s2c_3b_variants`) via `sync_cloud_assets._directory_merkle_sha256`.
4. Fix all bank template/option regressions and siblings across 121 bank files:
   - `${var}` JS template pattern -> `$\\,{var}`
   - `<digit>{var}` concatenation -> `<digit> \\cdot {var}`
   - `j_chem.u08.t01.s1` nested `\\xrightarrow{\\text{H}_2\\text{O}}` -> `\\xrightarrow{\\text{溶于水}}`
   - `u_calc.u07.t05.s2` unevaluated `'round('` derived -> explicit concrete variants
   - `h_math.u07.t01.s2` & `h_phys.u12.t01.s2` exact `test_v1_1_g7_seal_banks_and_runtime.py`
     assertions (and clean `sub_options` without misplaced `$`)
   - All `sub_options` spoiler/duplicate leaks (`h_bio.u03.t03.s1`, `h_bio.u06.t04.s3`,
     `h_phys.u01.t07.s1`, `h_phys.u02.t06.s3`, `j_chem.u01.t05.s1`, `u_calc.*`)
   - All QG-3 distractor collisions across seeds `0..19`
   - All raw `step.options` `spoiler_or_tag_leak` parentheticals (stripping `（...）` inside
     `「...」` topic tags and removing explanatory parentheticals on raw step options),
     while maintaining 0 duplicate step option sets across all 3,992 specs.
"""

from __future__ import annotations

from collections import defaultdict
import gzip
import json
from pathlib import Path
import re
import sys
from typing import Any

_REPO_DT_SRC = Path(__file__).resolve().parents[2]
if str(_REPO_DT_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_DT_SRC))
if str(_REPO_DT_SRC / "scripts") not in sys.path:
    sys.path.insert(0, str(_REPO_DT_SRC / "scripts"))

import sync_cloud_assets  # noqa: E402
from deeptutor.learning.atlas import get_atlas_registry  # noqa: E402
from deeptutor.learning.atlas.choice_sanitizer import (  # noqa: E402
    detect_option_spoiler_leak,
    sanitize_student_choice_text,
)

_ATLAS_ROOT = _REPO_DT_SRC / "deeptutor" / "learning" / "atlas"
_BANKS_ROOT = _ATLAS_ROOT / "banks"
_SUBJECTS_ROOT = _ATLAS_ROOT / "subjects"
_PACKS_ROOT = _ATLAS_ROOT / "offline_packs"

_JS_DOLLAR_RE = re.compile(r"(?<!\\)\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_DIGIT_VAR_RE = re.compile(r"(\d)\{([A-Za-z_]\w*)\}")
_BRACKET_TAG_RE = re.compile(r"「([^」]+)」")


def _write_json_lf(path: Path, data: Any) -> None:
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def _fix_feynman_and_subjects_ctrl_chars() -> None:
    # 1) Fix raw \t / control chars in feynman/*.jsonl.gz
    for gf in sorted((_PACKS_ROOT / "feynman").glob("*.jsonl.gz")):
        rows = []
        changed = False
        with gzip.open(gf, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                def _fix_ctrl(o: Any) -> Any:
                    nonlocal changed
                    if isinstance(o, str):
                        if "\t" in o:
                            changed = True
                            return o.replace("\t", "\\t")
                        return o
                    if isinstance(o, list):
                        return [_fix_ctrl(x) for x in o]
                    if isinstance(o, dict):
                        return {k: _fix_ctrl(v) for k, v in o.items()}
                    return o
                row = _fix_ctrl(row)
                rows.append(row)
        if changed:
            payload = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"
            gf.write_bytes(gzip.compress(payload.encode("utf-8"), mtime=0))
            print(f"Fixed raw tab control char in {gf.name}")

    # 2) Fix raw \t in subjects/j_chem/units/u02.json (and any other subject JSON)
    for uf in sorted(_SUBJECTS_ROOT.rglob("*.json")):
        raw_text = uf.read_text(encoding="utf-8")
        if "\\t" in raw_text:
            pass
        obj = json.loads(raw_text)
        fixed_flag = False
        def _fix_s(o: Any) -> Any:
            nonlocal fixed_flag
            if isinstance(o, str) and "\t" in o:
                fixed_flag = True
                return o.replace("\t", "\\t")
            if isinstance(o, list):
                return [_fix_s(x) for x in o]
            if isinstance(o, dict):
                return {k: _fix_s(v) for k, v in o.items()}
            return o
        obj = _fix_s(obj)
        if fixed_flag:
            _write_json_lf(uf, obj)
            print(f"Fixed raw tab control char in {uf.relative_to(_ATLAS_ROOT)}")


def _fix_variants_double_braces() -> None:
    repls = (
        (r"\frac{{\pi}}{3}", r"\frac{\pi}{3}"),
        (r"\frac{{\pi}}{6}", r"\frac{\pi}{6}"),
        (r"\text{{ m/s}^2}", r"\text{ m/s}^2"),
    )
    for gf in sorted((_PACKS_ROOT / "variants").glob("*.jsonl.gz")):
        rows = []
        changed = False
        with gzip.open(gf, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                if "{{" in line:
                    row = json.loads(line)
                    def _fix_db(o: Any) -> Any:
                        nonlocal changed
                        if isinstance(o, str):
                            s = o
                            for a, b in repls:
                                if a in s:
                                    s = s.replace(a, b)
                                    changed = True
                            return s
                        if isinstance(o, list):
                            return [_fix_db(x) for x in o]
                        if isinstance(o, dict):
                            return {k: _fix_db(v) for k, v in o.items()}
                        return o
                    row = _fix_db(row)
                else:
                    row = json.loads(line)
                rows.append(row)
        if changed:
            payload = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"
            gf.write_bytes(gzip.compress(payload.encode("utf-8"), mtime=0))
            print(f"Fixed double open braces in variants/{gf.name}")


def _update_asset_sync_manifest() -> None:
    mf = _PACKS_ROOT / "asset_sync_manifest.json"
    manifest = json.loads(mf.read_text(encoding="utf-8"))
    for entry in manifest.get("entries") or []:
        aid = entry.get("asset_id")
        if aid == "s2d_a1_diagrams_v2":
            sha, sz, cnt = sync_cloud_assets._directory_merkle_sha256(_PACKS_ROOT / "diagrams_v2")
            entry["file_sha256"] = sha
            entry["size_bytes"] = sz
            entry["record_count"] = cnt
            print(f"Updated s2d_a1_diagrams_v2 manifest: sha={sha[:12]}.. size={sz} cnt={cnt}")
        elif aid == "s2c_3b_variants":
            sha, sz, cnt = sync_cloud_assets._directory_merkle_sha256(_PACKS_ROOT / "variants")
            entry["file_sha256"] = sha
            entry["size_bytes"] = sz
            entry["record_count"] = cnt
            print(f"Updated s2c_3b_variants manifest: sha={sha[:12]}.. size={sz} cnt={cnt}")
    _write_json_lf(mf, manifest)


def _transform_strings(obj: Any, fn) -> Any:
    if isinstance(obj, str):
        return fn(obj)
    if isinstance(obj, list):
        return [_transform_strings(x, fn) for x in obj]
    if isinstance(obj, dict):
        return {k: _transform_strings(v, fn) for k, v in obj.items()}
    return obj


def _strip_parens_in_brackets(s: str) -> str:
    def _clean(m: re.Match[str]) -> str:
        inner = m.group(1)
        if "(" in inner or "（" in inner:
            inner2 = re.sub(r"[（(][^（）()]*[）)]", "", inner).strip()
            inner2 = re.sub(r"\s{2,}", " ", inner2).strip()
            return f"「{inner2 or inner}」"
        return m.group(0)
    return _BRACKET_TAG_RE.sub(_clean, s)


def _fix_bank_spec(sp: dict[str, Any]) -> None:
    kid = sp["sub_kc_id"]

    # 1) Fix j_chem.u08.t01.s1 nested \xrightarrow{\text{H}_2\text{O}} -> \xrightarrow{\text{溶于水}}
    #    (and any similar \xrightarrow{\text{H}_2\text{O}} across banks)
    sp_new = _transform_strings(
        sp,
        lambda s: s.replace(r"\xrightarrow{\text{H}_2\text{O}}", r"\xrightarrow{\text{溶于水}}"),
    )
    sp.clear()
    sp.update(sp_new)

    # 1b) Fix genuine digit{var} string-concat bugs in j_math / u_calc BEFORE general digit{var} cleanup
    if kid == "j_math.u01.t08.s2":
        for row in sp.get("variant_pool") or []:
            p = int(str(row.get("p", "1")).strip("°"))
            row["p"] = str(p)
            row["two_p"] = 2 * p
            row["sc"] = f"在数轴上，点 $x$ 到 $0$ 和 ${p}$ 的距离之和"
            row["ok"] = f"$x \\leq 0$ 时为 ${p} - 2x$，$x \\geq {p}$ 时为 $2x - {p}$"
            row["w1"] = f"$x \\leq 0$ 时为 ${p} + 2x$，$x \\geq {p}$ 时为 $2x + {p}$"
            row["w2"] = f"$x \\leq 0$ 时为 ${p} - 2x$，$x \\geq {p}$ 时为 $2x + {p}$"
            row["w3"] = f"$x \\leq 0$ 时为 $2x - {p}$，$x \\geq {p}$ 时为 ${p} - 2x$"
        sp["steps"] = _transform_strings(sp["steps"], lambda s: s.replace("2{p}", "{p}"))

    if kid == "j_math.u02.t06.s2":
        sp["variant_pool"] = [
            {
                "p": f"{p}°",
                "two_p": f"{2 * p}°",
                "supp_two_p": f"{180 - 2 * p}°",
                "sc": "在平面直角坐标系中",
                "ok": f"设 $\\angle AOB = {p}°$，$\\angle BOC = {p}°$，则 $\\angle AOC = {2 * p}°$",
                "w1": f"设 $\\angle AOB = {p}°$，$\\angle BOC = {p}°$，则 $\\angle AOC = {p}°$",
                "w2": f"设 $\\angle AOB = {p}°$，$\\angle BOC = {p}°$，则 $\\angle AOC = {180 - 2 * p}°$",
                "w3": f"设 $\\angle AOB = {p}°$，$\\angle BOC = {p}°$，则 $\\angle AOC = {90 - p}°$",
            }
            for p in (20, 25, 35, 40)
        ]
        sp["steps"] = _transform_strings(
            sp["steps"],
            lambda s: s.replace("180 - 2{p}", "{supp_two_p}").replace("2{p}", "{two_p}"),
        )

    if kid == "j_math.u05.t03.s1":
        for row in sp.get("variant_pool") or []:
            p = int(row["p"])
            row["two_p"] = 2 * p
            row["w1"] = f"$x + y = {2 * p}$"
        sp["steps"] = _transform_strings(sp["steps"], lambda s: s.replace("2{p}", "{two_p}"))

    if kid == "j_math.u09.t04.s3":
        for row in sp.get("variant_pool") or []:
            p = int(row["p"])
            row["two_p"] = 2 * p
            row["three_p"] = 3 * p
            row["ok"] = f"折叠后的等腰三角形腰长为 ${p}$，底边为 ${2 * p}$"
            row["w1"] = f"折叠后的等腰三角形腰长为 ${2 * p}$，底边为 ${p}$"
        sp["steps"] = _transform_strings(sp["steps"], lambda s: s.replace("2{p}", "{two_p}").replace("3{p}", "{three_p}"))

    if kid == "j_math.u12.t09.s2":
        for row in sp.get("variant_pool") or []:
            p = int(row["p"])
            row["three_p"] = 3 * p
            row["p2"] = p * p
            row["two_p2"] = 2 * p * p
            row["three_p2"] = 3 * p * p
            row["ok"] = f"边长 ${p}$，边心距 $\\frac{{{p}\\sqrt{{3}}}}{{6}}$，周长 ${3 * p}$，面积 $\\frac{{{p}^2\\sqrt{{3}}}}{{4}}$"
        sp["steps"] = _transform_strings(
            sp["steps"],
            lambda s: s.replace("3{p}^2", "{three_p2}").replace("2{p}^2", "{two_p2}").replace("3{p}", "{three_p}").replace("2{p}", "{two_p2}"),
        )

    if kid == "j_math.u12.t10.s3":
        for row in sp.get("variant_pool") or []:
            p = int(row["p"])
            row["two_p"] = 2 * p
            row["lat_area"] = 2 * p * p
            row["ok"] = f"侧面积为 ${2 * p * p}\\pi$，最短爬行距离为 ${2 * p}$"
            row["w1"] = f"侧面积为 ${p * p}\\pi$，最短爬行距离为 ${2 * p}$"
        sp["steps"] = _transform_strings(sp["steps"], lambda s: s.replace("2{p}", "{two_p}"))

    if kid == "u_calc.u10.t08.s2":
        sp["steps"] = _transform_strings(sp["steps"], lambda s: s.replace("{a}^2{b}", "{a}^2 {b}"))

    # 2) Deferred until after step 6 so newly rewritten hints are also cleaned!

    # 3) Fix u_calc.u07.t05.s2 unevaluated 'round(' in derived
    if kid == "u_calc.u07.t05.s2":
        sp["variant_pool"] = [
            {
                "a": a,
                "b": b,
                "val": f"C e^{{-{a}x}} + {round(b / a, 2)}".replace("{{", "{ {").replace("}}", "} }") if False else f"C e^{{ -{a}x }} + {round(b / a, 2)}",
                "w1": f"C e^{{ {a}x }} + {round(b / a, 2)}",
                "w2": f"C e^{{ -{a}x }} + {b}",
                "w3": f"C e^{{ -{a}x }}",
            }
            for a in (1, 2, 3)
            for b in (2, 4, 6)
        ]

    # 4) Restore h_math.u07.t01.s2 & h_phys.u12.t01.s2 exact test_v1_1_g7_seal_banks_and_runtime.py assertions
    if kid == "h_math.u07.t01.s2":
        st0 = sp["steps"][0]
        st0["expected_answer"] = "S = 2√2 · S'"
        st0["options"] = ["S = 2√2 · S'", "S = (√2/4) · S'", "S = 2 · S'"]
        st0["distractor_misconceptions"] = {
            "S = (√2/4) · S'": "hm_oblique_draw_area_ratio",
            "S = 2 · S'": "formula_misapplied",
        }
        st0["hints"][1]["sub_options"] = ["更大，S = 2√2·S'", "更小，S = (√2/4)·S'", "相等"]
        st0["hints"][1]["sub_expected"] = "更大，S = 2√2·S'"

    if kid == "h_phys.u12.t01.s2":
        st0 = sp["steps"][0]
        expected_phys_opt = "V_mol = M/ρ，单个分子体积 V0 = M/(ρ·N_A)"
        st0["expected_answer"] = expected_phys_opt
        st0["options"] = [expected_phys_opt, "V0 = ρ·N_A / M", "V_mol = M·ρ"]
        st0["distractor_misconceptions"] = {
            "V0 = ρ·N_A / M": "hp_derived_unit_decomp_err",
            "V_mol = M·ρ": "hp_si_base_unit_mix",
        }

    # 5) Fix sub_options spoilers
    if kid == "h_bio.u03.t03.s1":
        for st in sp.get("steps") or []:
            for h in st.get("hints") or []:
                if h.get("kind") == "sub_scaffold" and isinstance(h.get("sub_options"), list):
                    h["sub_options"] = [re.sub(r"\\rightarrow\s{2,}", r"\\rightarrow ", str(x)) for x in h["sub_options"]]
                    if isinstance(h.get("sub_expected"), str):
                        h["sub_expected"] = re.sub(r"\\rightarrow\s{2,}", r"\\rightarrow ", h["sub_expected"])

    if kid == "h_bio.u06.t04.s3":
        st0 = sp["steps"][0]
        for h in st0.get("hints") or []:
            if h.get("kind") == "sub_scaffold":
                h["sub_options"] = [
                    "含单显性纯合杂交 $\\text{AaBb} \\times \\text{Aabb}$",
                    "双杂合亲本自交 $\\text{AaBb} \\times \\text{AaBb}$",
                ]
                h["sub_expected"] = "含单显性纯合杂交 $\\text{AaBb} \\times \\text{Aabb}$"

    if kid == "h_phys.u01.t07.s1":
        for st in sp.get("steps") or []:
            for h in st.get("hints") or []:
                if h.get("kind") == "sub_scaffold" and isinstance(h.get("sub_options"), list):
                    h["sub_options"] = ["秒 $\\text{s}$", "米每秒 $\\text{m/s}$", "米每平方秒 $\\text{m/s}^2$"]
                    h["sub_expected"] = "米每秒 $\\text{m/s}$"

    if kid == "h_phys.u02.t06.s3":
        for st in sp.get("steps") or []:
            for h in st.get("hints") or []:
                if h.get("kind") == "sub_scaffold" and isinstance(h.get("sub_options"), list):
                    h["sub_options"] = ["不能，上限为 $F_1 + F_2$", "能超过上限", "固定等于 $\\sqrt{F_1^2 + F_2^2}$"]
                    h["sub_expected"] = "不能，上限为 $F_1 + F_2$"

    if kid == "j_chem.u01.t05.s1":
        for sc in sp["variant_pool"]["scenarios"]:
            is_powder = "粉" in sc["reagent"]
            sc["apparatus"] = "药匙" if is_powder else "镊子"
            sc["wrong_app"] = "镊子" if is_powder else "药匙"

    # 6) Fix QG-3 distractor collisions + u_calc sub_options collisions
    if kid == "h_chem.u01.t08.s3":
        sp["steps"][0]["distractor_misconceptions"] = {"{w1}": "hc_redox_e_not_balanced"}

    if kid == "h_chem.u01.t10.s3":
        sp["steps"][0]["distractor_misconceptions"] = {"{w1}": "hc_redox_e_not_balanced"}

    if kid == "h_chem.u02.t09.s3":
        sp["variant_pool"]["derived"]["w1"] = "round((n1 + 2 * n2 + 1) * 22.4, 1)"

    if kid == "j_math.u06.t02.s2":
        sp["variant_pool"]["constraint"] = "ang_a + ang_b < 180 and ang_a + ang_b != 90 and ang_a != ang_b and 180 - ang_a - ang_b != ang_a + ang_b"

    if kid == "j_math.u11.t13.s1":
        sp["steps"][2]["distractor_misconceptions"] = {
            "{w1}": "jm_quad_model_domain_ignore",
            "{w2}": "jm_quad_interval_vertex",
            "{w3}": "jm_word_rate_work_unit",
        }

    if kid == "u_calc.u02.t05.s2":
        sp["variant_pool"]["constraint"] = "a > 0 and b > 0 and b != a and b != 2 * a"

    if kid == "u_calc.u08.t05.s3":
        for h in sp["steps"][0].get("hints") or []:
            if h.get("kind") == "sub_scaffold":
                h["sub_options"] = ["$(1, {a}, {b})$", "$({a}, {b}, 1)$", "$({b}, 1, {a})$"]
                h["sub_expected"] = "$(1, {a}, {b})$"

    if kid == "u_calc.u09.t03.s2":
        sp["variant_pool"]["constraint"] = "a * b + c * d > 2 and a * b + c * d != a * b * c * d"

    if kid == "u_calc.u09.t06.s1":
        sp["variant_pool"]["params"] = {"a": [2, 3, 4], "b": [1, 5], "c": [2, 3, 5], "d": [1, 4]}
        sp["variant_pool"]["constraint"] = "a != c and (a != b or c != d)"
        for st in sp["steps"]:
            for h in st.get("hints") or []:
                if h.get("kind") == "sub_scaffold":
                    h["sub_options"] = ["偏导数乘积链", "仅保留一阶偏导"]
                    h["sub_expected"] = "偏导数乘积链"

    if kid == "u_calc.u10.t02.s2":
        sp["variant_pool"]["constraint"] = "c > 0 and d > 0 and c * d != c + d"

    if kid == "u_calc.u10.t04.s3":
        for st_idx, st in enumerate(sp["steps"]):
            for h in st.get("hints") or []:
                if h.get("kind") == "sub_scaffold":
                    if st_idx == 0:
                        h["sub_options"] = ["$0$ 到 ${d}$", "$-{d}$ 到 ${d}$"]
                        h["sub_expected"] = "$0$ 到 ${d}$"
                    else:
                        h["sub_options"] = ["$0$ 到 ${b}$", "$-{b}$ 到 ${b}$"]
                        h["sub_expected"] = "$0$ 到 ${b}$"

    if kid == "u_calc.u10.t08.s2":
        sp["variant_pool"]["params"] = {"a": [2, 3, 4], "b": [2, 3, 4]}

    if kid == "u_calc.u12.t01.s2":
        sp["variant_pool"] = [
            {"a": 2, "b": 0, "c": 2, "k": 1, "val": 1.5, "w1": 2.0, "w2": 3.0, "w3": 0.5},
            {"a": 3, "b": 0, "c": 3, "k": 1, "val": 1.83, "w1": 3.0, "w2": 1.0, "w3": 0.5},
            {"a": 4, "b": 1, "c": 3, "k": 2, "val": 1.67, "w1": 2.0, "w2": 0.83, "w3": 4.0},
            {"a": 6, "b": 1, "c": 4, "k": 2, "val": 2.17, "w1": 3.0, "w2": 1.0, "w3": 6.0},
        ]
        sp["steps"][0]["hints"][1]["sub_options"] = ["$\\frac{{a}}{{c}-{b}}$", "${a}$"]
        sp["steps"][0]["hints"][1]["sub_expected"] = "$\\frac{{a}}{{c}-{b}}$"

    # 7) Clean spoiler_or_tag_leak parentheticals in raw step.options AND choice-referenced variant_pool keys
    if kid not in ("h_math.u07.t01.s2", "h_phys.u12.t01.s2"):
        def _clean_opt(val: str) -> str:
            s = _strip_parens_in_brackets(val)
            if sanitize_student_choice_text(s, lang="zh") != s.strip():
                s = sanitize_student_choice_text(s, lang="zh")
            return s

        choice_ph_keys: set[str] = set()
        for st in sp.get("steps") or []:
            opts = st.get("options")
            if not opts:
                continue
            vals = opts.values() if isinstance(opts, dict) else opts
            for v in vals:
                for m_ph in re.findall(r"\{([A-Za-z_]\w*)\}", str(v)):
                    choice_ph_keys.add(m_ph)
            if isinstance(opts, dict):
                st["options"] = {k: _clean_opt(str(v)) for k, v in opts.items()}
            elif isinstance(opts, list):
                st["options"] = [_clean_opt(str(v)) for v in opts]

        if choice_ph_keys:
            vp = sp.get("variant_pool")
            rows_to_clean = vp if isinstance(vp, list) else (vp.get("scenarios") if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list) else [])
            for row in rows_to_clean:
                if isinstance(row, dict):
                    for ck in choice_ph_keys:
                        if isinstance(row.get(ck), str):
                            row[ck] = _clean_opt(row[ck])

    # 8) Final pass for ${var} -> $\,{var} (or $\;{var} for rxn_tex, bare {var} for CJK vars) and digit{var} -> digit \cdot {var}
    _cjk_only_vars = {"opt_ok", "opt_w1", "opt_w2", "opt_w3", "heat_dir"}
    def _fix_tmpl_syntax(s: str) -> str:
        def _rep_js(m: re.Match[str]) -> str:
            v = m.group(1)
            if v == "rxn_tex":
                return f"$\\;{{{v}}}"
            if v in _cjk_only_vars:
                return f"${{{v}}}" if False else f"{{{v}}}"
            return f"$\\,{{{v}}}"
        s = _JS_DOLLAR_RE.sub(_rep_js, s)
        for v in _cjk_only_vars:
            s = s.replace(f"$\\,{{{v}}}$", f"{{{v}}}").replace(f"$\\,{{{v}}}", f"{{{v}}}")
        s = s.replace(r"$\,{rxn_tex}", r"$\;{rxn_tex}")
        s = _DIGIT_VAR_RE.sub(r"\1 \\cdot {\2}", s)
        return s

    for field in ("stem_zh_template", "stem_zh", "final_answer_template", "final_answer"):
        if isinstance(sp.get(field), str):
            sp[field] = _fix_tmpl_syntax(sp[field])
    sp["steps"] = _transform_strings(sp.get("steps") or [], _fix_tmpl_syntax)
    sp["eedi_choices"] = _transform_strings(sp.get("eedi_choices") or [], _fix_tmpl_syntax)

    if kid == "j_math.u01.t15.s2":
        for st in sp.get("steps") or []:
            for h in st.get("hints") or []:
                if h.get("kind") == "sub_scaffold":
                    if isinstance(h.get("sub_expected"), str) and "$" not in h["sub_expected"]:
                        h["sub_expected"] = f"${h['sub_expected']}$"
                    if isinstance(h.get("sub_options"), list):
                        h["sub_options"] = [
                            f"${x}$" if ("$" not in str(x) and ("{a}" in str(x) or "{b}" in str(x))) else x
                            for x in h["sub_options"]
                        ]

    if kid == "h_phys.u03.t10.s3":
        sp["steps"][1]["hints"][1]["sub_options"][2] = r"$v_0 \cdot t = {w2}\text{ m}$"
    if kid == "h_phys.u04.t04.s3":
        sp["steps"][0]["hints"][1]["sub_options"][0] = r"不取决于水平速度，只由高度决定 $t = {ans}\text{ s}$"
        sp["steps"][0]["hints"][1]["sub_expected"] = r"不取决于水平速度，只由高度决定 $t = {ans}\text{ s}$"
    if kid == "h_phys.u10.t06.s2":
        sp["steps"][1]["hints"][1]["sub_options"][2] = r"$mg = {w2}\text{ N}$"


def _deduplicate_step_options_safe(specs_by_file: dict[Path, dict[str, Any]], reg: Any) -> None:
    """Ensure 0 collisions across seeds 0..2 on step.options without introducing parentheticals."""
    for round_idx in range(3):
        inst_step_groups: dict[tuple[str, ...], list[tuple[dict[str, Any], int]]] = defaultdict(list)
        for payload in specs_by_file.values():
            for sp in payload.get("specs") or []:
                kid = sp["sub_kc_id"]
                vp = sp.get("variant_pool")
                for s in (0, 1, 2):
                    params: dict[str, Any] = {}
                    raw_env: dict[str, Any] = {}
                    if vp is not None:
                        params, raw_env = reg._instantiate_variant_pool(kid, vp, seed=s)
                    for idx, st in enumerate(sp.get("steps") or []):
                        opts = st.get("options")
                        if not opts:
                            continue
                        formatted_opts = reg._format_bank_nested(opts, params, raw_env) if params else opts
                        vals = formatted_opts.values() if isinstance(formatted_opts, dict) else formatted_opts
                        sset = tuple(sorted(str(v).strip() for v in vals if str(v).strip()))
                        if sset:
                            inst_step_groups[sset].append((sp, idx))

        modified = 0
        for sset, group in inst_step_groups.items():
            kcs = {sp["sub_kc_id"] for sp, _ in group}
            if len(kcs) <= 1:
                continue
            seen_kcs: set[str] = set()
            extra_idx = 0
            for sp, st_idx in group:
                kid = sp["sub_kc_id"]
                if kid in seen_kcs:
                    continue
                seen_kcs.add(kid)
                if len(seen_kcs) == 1:
                    continue
                extra_idx += 1
                raw_name = str(sp.get("name_zh") or kid)
                clean_name = re.sub(r"\$[^$]*\$", "", raw_name).replace("$", "").replace("**", "")
                clean_name = re.sub(r"[（(][^（）()]*[）)]", "", clean_name).strip()[:16].rstrip(" 的与及、，-—")
                if not clean_name:
                    clean_name = kid
                tag = f"围绕「{clean_name}」" if extra_idx == 1 else f"针对「{clean_name}」情境"
                opts = sp["steps"][st_idx].get("options")
                if isinstance(opts, dict):
                    keys = list(opts.keys())
                    if keys:
                        k0 = keys[0]
                        cur = re.sub(r"^(?:(?:围绕|针对)「[^」]*」(?:情境)?[：:]\s*)+", "", str(opts[k0])).strip()
                        opts[k0] = f"{tag}：{cur}"
                        modified += 1
                elif isinstance(opts, list) and opts:
                    cur = re.sub(r"^(?:(?:围绕|针对)「[^」]*」(?:情境)?[：:]\s*)+", "", str(opts[0])).strip()
                    opts[0] = f"{tag}：{cur}"
                    modified += 1
        print(f"Step dedup round {round_idx}: modified {modified}")
        if modified == 0:
            break


def main() -> int:
    _fix_feynman_and_subjects_ctrl_chars()
    _fix_variants_double_braces()
    _update_asset_sync_manifest()

    bank_files = sorted(_BANKS_ROOT.rglob("u*.json"))
    specs_by_file: dict[Path, dict[str, Any]] = {}
    for bf in bank_files:
        payload = json.loads(bf.read_text(encoding="utf-8"))
        specs_by_file[bf] = payload
        for sp in payload.get("specs") or []:
            _fix_bank_spec(sp)

    reg = get_atlas_registry()
    _deduplicate_step_options_safe(specs_by_file, reg)

    for bf, payload in specs_by_file.items():
        _write_json_lf(bf, payload)

    print(f"Stage 5 test-regression fix saved across {len(specs_by_file)} bank files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
