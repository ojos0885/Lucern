#!/usr/bin/env python3
"""Comprehensive Wave B Track E2 audit scanner (R1.1 - R1.3).

Scans all 121 unit banks (3,992 specs), 121 subject unit JSONs & curriculum plans,
kit_v2 templates/solvers/hosts, offline_packs/{feynman,diagrams_v2,scenes_v1},
whiteboard_compiler.py, and StudyOutline.tsx across all 8 Wave B E2 categories.

Usage:
  python scripts/content_factory/audit_wave_b_e2.py \
      --json-out path/to/m1_e2_checklist.json \
      --md-out path/to/m1_e2_checklist.md
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

_REPO_DT_SRC = Path(__file__).resolve().parents[2]
_REPO_ROOT = _REPO_DT_SRC.parent
if str(_REPO_DT_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_DT_SRC))

from deeptutor.learning.atlas import get_atlas_registry  # noqa: E402
from deeptutor.learning.atlas.kit_v2.param_schemas import (  # noqa: E402
    DECORATIVE_KEYS,
    PARAM_SCHEMAS,
    validate_params_strict,
)
from deeptutor.learning.atlas.kit_v2.registry import (  # noqa: E402
    KIT_V2_TEMPLATE_IDS,
    has_geom_scene,
    render_visualizer_template,
)
from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html  # noqa: E402
from deeptutor.learning.atlas.kit_v2.geom_solver import normalize_analytic2d_scene_viewport  # noqa: E402
from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene  # noqa: E402
from deeptutor.services.practice.step_scaffold_runtime import _prepare_problem_spec  # noqa: E402

_ATLAS_ROOT = _REPO_DT_SRC / "deeptutor" / "learning" / "atlas"
_BANKS_ROOT = _ATLAS_ROOT / "banks"
_SUBJECTS_ROOT = _ATLAS_ROOT / "subjects"
_PACKS_ROOT = _ATLAS_ROOT / "offline_packs"
_KIT_V2_ROOT = _ATLAS_ROOT / "kit_v2"
_WB_COMPILER_PATH = _REPO_DT_SRC / "deeptutor" / "learning" / "whiteboard_compiler.py"
_STUDY_OUTLINE_PATH = (
    _REPO_DT_SRC / "web" / "components" / "space" / "learning" / "StudyOutline.tsx"
)

_CONCAT_RE = re.compile(
    r"\{[A-Za-z_]\w*\}\s*[+\-*/]\s*\d+|\d+\s*[+\-*/]\s*\{[A-Za-z_]\w*\}"
)
_SLICE_RE = re.compile(r"\{[A-Za-z_]\w*\[[^\]]+\]\}")
_MINMAX_RE = re.compile(r"\b(?:min|max)\s*\(")
_THIN_SPACE_VAR_RE = re.compile(r"\\,\s*\{([A-Za-z_]\w*)\}")
_PARAM_BOILER_RE = re.compile(r"(?:取参数|基准参数)")
_SCENARIO_TAG_RE = re.compile(r"在「\{[^}]+\}」情境中|围绕核心考点")

_INTERNAL_ID_RE = re.compile(
    r"[（(]\s*(?:\*\*)?\s*(?:"
    r"科内并行起点(?:\s*#\d+)?"
    r"|[MI]\d+[a-z]?"
    r"|L[0-2]"
    r"|Tier\s*[A-C]"
    r"|(?:0|零)\s*依赖[^（）()]*"
    r"|无前置[^（）()]*"
    r"|必做(?:实验)?[^（）()]*"
    r"|(?:必修|选必|选择性必修)[一二三四五1-5][^（）()]*"
    r")\s*(?:\*\*)?\s*[）)]"
)
_INTERNAL_EXTRA_RE = re.compile(r"(?:【缺口[①-⑩\d]+】|\[补缺\]|【补缺】|\[整章补齐\]|\bpep_2012\b)")

_GENERIC_OPT_TOKENS: tuple[str, ...] = (
    "先锁定定义域",
    "忽略前缀大小写",
    "严守矩阵乘法",
    "先逐条核验定理",
    "严守概率",
    "严格核查微粒守恒",
    "互异错项",
    "本步正解文本",
    "正解文本",
    "跳过边界",
    "默认所有初等函数",
    "先套结论再忽略",
)

_CHEM_TYPO_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Na2O2_double_bond_O=O", re.compile(r"(?:Na_?2O_?2|过氧化钠).*O=O|(?<!\\text\{)O=O")),
    ("HClO_H-O-C=Cl", re.compile(r"H-O-C=Cl")),
    ("oxidizer_lists_NaOH_or_NaCl", re.compile(r"(?:氧化剂[是为：:]|作氧化剂).*(?:NaOH|NaCl)|(?:NaOH|NaCl).*(?:作氧化剂|为氧化剂)")),
    ("impossible_formula_NaCO3_or_CaCl_or_H2CO4", re.compile(r"\b(?:NaCO3|NaCO_3|CaCl(?!2|_2|O|\}_2)|H2CO4|H_2CO_4)\b")),
)


def _iter_chem_positive_strings(obj: Any, parent_key: str = "") -> list[str]:
    if parent_key in ("w1", "w2", "w3", "bad_sub", "distractor_misconceptions"):
        return []
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, list):
        out: list[str] = []
        for x in obj:
            out.extend(_iter_chem_positive_strings(x, parent_key))
        return out
    if isinstance(obj, dict):
        out = []
        for k, v in obj.items():
            out.extend(_iter_chem_positive_strings(v, str(k)))
        return out
    return []

_CROSS_SCENE_SPECS: tuple[tuple[str, str, str], ...] = (
    ("h_chem_sulfuric_shows_fecl3", "硫酸", "chem_redox_stepper_v1"),
    ("j_phys_melting_shows_4stroke", "熔|沸|比热容|物态|温度", "phys_measure_thermal_lab_v1"),
    ("j_phys_engine_bound_to_pulley", "冲程|汽油机|柴油机|热机|热值", "phys_j_energy_work_pulley_v1"),
    ("h_math_induction_shows_telescoping", "归纳法|递推|差比|分组求和", "h_math.u12.t08.telescoping_bars"),
    ("j_chem_salt_purify_on_water_electrolysis", "粗盐", "jchem_water_electrolysis_lab_v1"),
    ("h_chem_salt_purify_on_cl2_gas", "粗盐", "chem_gas_apparatus_chain_v1"),
    ("h_math_line_bound_to_conic", "直线|倾斜角|斜率|截距|平行|垂直|距离|对称", "hmath_conic_ecc_v1"),
)


def _read_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    raw = gzip.decompress(path.read_bytes()).decode("utf-8")
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def _has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text))


def _needs_latex_delimiters(text: str) -> bool:
    if not text or "$" in text:
        return False
    cleaned = re.sub(r"\{[A-Za-z_]\w*\}", "", text).strip()
    if not cleaned:
        return False
    return bool(
        re.search(r"\\[A-Za-z]+|[_^]|[A-Za-z0-9]\s*[+\-*/=<>]\s*[A-Za-z0-9]", cleaned)
        or re.search(r"(?:[A-Z][a-z]?\d+){2,}|[A-Z]\d+[+\-]?", cleaned)
    )


def _normalize_opt_set(opts: Any) -> tuple[str, ...]:
    if isinstance(opts, dict):
        vals = [str(v).strip() for v in opts.values() if str(v).strip()]
    elif isinstance(opts, list):
        vals = [str(v).strip() for v in opts if str(v).strip()]
    else:
        return ()
    return tuple(sorted(vals))


def _is_math_expr_param_values(vals: list[Any]) -> bool:
    return any(isinstance(v, (int, float)) for v in vals)


def run_audit() -> dict[str, Any]:
    reg = get_atlas_registry()

    bank_files = sorted(_BANKS_ROOT.rglob("u*.json"))
    unit_files = sorted(_SUBJECTS_ROOT.glob("*/units/*.json"))
    plan_files = sorted(_SUBJECTS_ROOT.glob("*/curriculum_plan.json"))

    # Category 1: {var}+num concat & {p[...]} slicing
    cat1_concat_templates: list[dict[str, Any]] = []
    cat1_uneval_instantiated_math: list[dict[str, Any]] = []
    cat1_slicing: list[dict[str, Any]] = []

    # Category 2: min/max & derived arithmetic / stoichiometry / 22.4 float noise
    cat2_minmax: list[dict[str, Any]] = []
    cat2_derived_ab_or_dim: list[dict[str, Any]] = []
    cat2_float_224_or_noise: list[dict[str, Any]] = []

    # Category 3: physical vs chemical change
    cat3_phys_chem_change: list[dict[str, Any]] = []

    # Category 4: gas testing / purification sequence
    cat4_gas_testing: list[dict[str, Any]] = []

    # Category 6: Wave A §5 LaTeX & chemistry typos
    cat6_sub_scaffold_missing_dollar: list[dict[str, Any]] = []
    cat6_thin_space_cjk_or_placeholder: list[dict[str, Any]] = []
    cat6_chem_typos: list[dict[str, Any]] = []

    # Category 7: boilerplate, duplicate options, scenarios, internal IDs
    cat7_generic_3opt: list[dict[str, Any]] = []
    cat7_param_boilerplate: list[dict[str, Any]] = []
    cat7_scenario_tag_only: list[dict[str, Any]] = []
    cat7_internal_ids_banks: list[dict[str, Any]] = []
    cat7_internal_ids_subjects: list[dict[str, Any]] = []
    cat7_internal_ids_plans: list[dict[str, Any]] = []
    cat7_internal_ids_feynman: list[dict[str, Any]] = []
    cat7_internal_ids_diagrams_v2: list[dict[str, Any]] = []

    raw_eedi_groups: dict[tuple[str, ...], list[str]] = defaultdict(list)
    inst_eedi_groups: dict[tuple[tuple[str, ...], ...], set[str]] = defaultdict(set)
    inst_step_groups: dict[tuple[str, ...], set[str]] = defaultdict(set)
    ut_opt_groups: dict[tuple[str, ...], set[str]] = defaultdict(set)

    total_specs = 0

    for bf in bank_files:
        rel_bf = str(bf.relative_to(_ATLAS_ROOT)).replace("\\", "/")
        payload = json.loads(bf.read_text(encoding="utf-8"))
        for sp in payload.get("specs") or []:
            total_specs += 1
            kid = str(sp["sub_kc_id"])
            sid = str(sp["subject_id"])
            raw_json = json.dumps(sp, ensure_ascii=False)

            # Cat 1: {var}+num & {p[...]}
            concat_matches = _CONCAT_RE.findall(raw_json)
            if concat_matches:
                # Check if inside stem/options/action/why/hints (non-derived fields)
                non_derived_json = json.dumps(
                    {k: v for k, v in sp.items() if k != "variant_pool"},
                    ensure_ascii=False,
                )
                nd_matches = _CONCAT_RE.findall(non_derived_json)
                if nd_matches:
                    cat1_concat_templates.append(
                        {"sub_kc_id": kid, "file": rel_bf, "matches": sorted(set(nd_matches))[:6]}
                    )

            slice_matches = _SLICE_RE.findall(raw_json)
            if slice_matches:
                cat1_slicing.append(
                    {"sub_kc_id": kid, "file": rel_bf, "matches": sorted(set(slice_matches))[:6]}
                )

            # Cat 2: min/max & derived arithmetic
            vp = sp.get("variant_pool")
            derived_dicts: list[dict[str, Any]] = []
            param_dict: dict[str, list[Any]] = {}
            scenario_list: list[dict[str, Any]] = []
            if isinstance(vp, dict):
                if isinstance(vp.get("derived"), dict):
                    derived_dicts.append(vp["derived"])
                if isinstance(vp.get("params"), dict):
                    param_dict = {
                        str(k): v for k, v in vp["params"].items() if isinstance(v, list)
                    }
                if isinstance(vp.get("scenarios"), list):
                    scenario_list = [s for s in vp["scenarios"] if isinstance(s, dict)]
            elif isinstance(vp, list):
                for row in vp:
                    if isinstance(row, dict) and isinstance(row.get("derived"), dict):
                        derived_dicts.append(row["derived"])

            mm_hits: list[str] = []
            ab_hits: list[dict[str, str]] = []
            f224_hits: list[dict[str, str]] = []
            for dmap in derived_dicts:
                for dk, dv in dmap.items():
                    dv_s = str(dv)
                    if _MINMAX_RE.search(dv_s):
                        mm_hits.append(f"{dk}={dv_s}")
                    if re.fullmatch(r"\s*a\s*\*\s*b\s*", dv_s) or (
                        ("temp" in dv_s and "time" in dv_s)
                        or ("temp" in str(dk) and "time" in dv_s)
                    ):
                        ab_hits.append({"key": str(dk), "expr": dv_s})
                    if "22.4" in dv_s and "round(" not in dv_s:
                        f224_hits.append({"key": str(dk), "expr": dv_s})
            if mm_hits or _MINMAX_RE.search(
                json.dumps(sp.get("steps") or [], ensure_ascii=False)
            ):
                cat2_minmax.append(
                    {"sub_kc_id": kid, "file": rel_bf, "exprs": sorted(set(mm_hits))[:5]}
                )
            if ab_hits:
                cat2_derived_ab_or_dim.append(
                    {"sub_kc_id": kid, "file": rel_bf, "derived": ab_hits[:5]}
                )
            if f224_hits:
                cat2_float_224_or_noise.append(
                    {"sub_kc_id": kid, "file": rel_bf, "kind": "unrounded_22.4", "derived": f224_hits[:5]}
                )

            # Cat 3 & 4: Physical vs chemical change & Gas testing sequence
            if "物理变化" in raw_json and "化学变化" in raw_json:
                cat3_phys_chem_change.append({"sub_kc_id": kid, "file": rel_bf})

            if (
                sid in ("j_chem", "h_chem")
                and re.search(r"(?:检验|鉴别|除杂|吸收|干燥|收集)", raw_json)
                and re.search(r"(?:气体|SO_?2|CO_?2|H_?2|O_?2|Cl_?2|NH_?3|HCl|NO_?2)", raw_json)
                and ("顺序" in raw_json or "先" in raw_json or "试剂" in raw_json)
            ):
                cat4_gas_testing.append({"sub_kc_id": kid, "file": rel_bf})

            # Cat 6: sub_scaffold missing $, \,{var} CJK, chem typos
            sub_missing: list[str] = []
            for st in sp.get("steps") or []:
                for h in st.get("hints") or []:
                    if h.get("kind") == "sub_scaffold":
                        vals = [str(h.get("sub_expected") or "")] + [
                            str(x) for x in (h.get("sub_options") or [])
                        ]
                        for val in vals:
                            if kid == "h_math.u07.t01.s2" and val in ("更大，S = 2√2·S'", "更小，S = (√2/4)·S'"):
                                continue
                            if _needs_latex_delimiters(val):
                                sub_missing.append(val[:80])
                                break
            if sub_missing:
                cat6_sub_scaffold_missing_dollar.append(
                    {"sub_kc_id": kid, "file": rel_bf, "samples": sub_missing[:4]}
                )

            thin_vars = sorted(set(_THIN_SPACE_VAR_RE.findall(raw_json)))
            if thin_vars:
                cjk_vars = []
                for tv in thin_vars:
                    pvals = param_dict.get(tv) or [s.get(tv) for s in scenario_list if tv in s]
                    if any(_has_cjk(str(v)) for v in pvals if v is not None):
                        cjk_vars.append(tv)
                cat6_thin_space_cjk_or_placeholder.append(
                    {
                        "sub_kc_id": kid,
                        "file": rel_bf,
                        "vars": thin_vars,
                        "cjk_vars": cjk_vars,
                    }
                )

            if sid in ("h_chem", "j_chem"):
                pos_strs = _iter_chem_positive_strings(sp)
                matched_typos = sorted(
                    {
                        name
                        for name, pat in _CHEM_TYPO_PATTERNS
                        for s in pos_strs
                        if pat.search(s)
                    }
                )
                if matched_typos:
                    cat6_chem_typos.append(
                        {"sub_kc_id": kid, "file": rel_bf, "patterns": matched_typos}
                    )

            # Cat 7: boilerplate, scenarios, generic 3-opt, internal IDs, duplicate option sets
            stem_tmpl = str(sp.get("stem_zh_template") or sp.get("stem_zh") or "")
            if _PARAM_BOILER_RE.search(stem_tmpl):
                cat7_param_boilerplate.append(
                    {"sub_kc_id": kid, "file": rel_bf, "stem_preview": stem_tmpl[:100]}
                )
            if _SCENARIO_TAG_RE.search(stem_tmpl):
                cat7_scenario_tag_only.append(
                    {"sub_kc_id": kid, "file": rel_bf, "stem_preview": stem_tmpl[:100]}
                )

            id_hits = _INTERNAL_ID_RE.findall(raw_json) + _INTERNAL_EXTRA_RE.findall(raw_json)
            if id_hits:
                cat7_internal_ids_banks.append(
                    {"sub_kc_id": kid, "file": rel_bf, "tokens": sorted(set(id_hits))[:6]}
                )

            gen_steps: list[str] = []
            for st in sp.get("steps") or []:
                opts = st.get("options")
                if isinstance(opts, dict) and len(opts) == 3:
                    joined = " ".join(str(v) for v in opts.values())
                    if any(tok in joined for tok in _GENERIC_OPT_TOKENS):
                        gen_steps.append(str(st.get("step_id") or ""))
            if gen_steps:
                cat7_generic_3opt.append(
                    {"sub_kc_id": kid, "file": rel_bf, "steps": gen_steps}
                )

            ec = sp.get("eedi_choices") or []
            raw_ec = tuple(
                sorted(
                    str(c.get("text_zh") or c.get("text") or "").strip()
                    for c in ec
                    if str(c.get("text_zh") or c.get("text") or "").strip()
                )
            )
            if raw_ec:
                raw_eedi_groups[raw_ec].append(kid)

            ut = sp.get("unseen_transfer")
            if isinstance(ut, dict) and isinstance(ut.get("final_options"), list):
                ut_set = tuple(
                    sorted(
                        str(o.get("text") or "").strip()
                        for o in ut["final_options"]
                        if str(o.get("text") or "").strip()
                    )
                )
                if ut_set:
                    ut_opt_groups[ut_set].add(kid)

            # Multi-seed instantiation check (seeds 0, 1, 2)
            seed_ec_sig: list[tuple[str, ...]] = []
            found_uneval = False
            found_float_noise = False
            for s in (0, 1, 2):
                params, raw_env = ({}, {})
                if vp is not None:
                    params, raw_env = reg._instantiate_variant_pool(kid, vp, seed=s)
                if ec:
                    formatted_ec = (
                        reg._format_bank_nested(ec, params, raw_env) if params else ec
                    )
                    ec_set = tuple(
                        sorted(
                            str(c.get("text_zh") or c.get("text") or "").strip()
                            for c in formatted_ec
                            if str(c.get("text_zh") or c.get("text") or "").strip()
                        )
                    )
                    if ec_set:
                        seed_ec_sig.append(ec_set)

                sp_inst = reg.get_sub_kc_bank_spec(kid, seed=s)
                if sp_inst is not None:
                    prep, _ = _prepare_problem_spec(sp_inst, seed=str(s))
                    for st in prep.steps:
                        sset = _normalize_opt_set(st.options)
                        if sset:
                            inst_step_groups[sset].add(kid)
                            for opt_txt in sset:
                                if not found_uneval and re.search(
                                    r"(?:^|[$,\s\\])\d+\s*\+\s*\d+(?:$|[$,\s])(?!\\(?:sin|cos|tan|sec|csc|cot))",
                                    opt_txt,
                                ):
                                    cat1_uneval_instantiated_math.append(
                                        {"sub_kc_id": kid, "file": rel_bf, "sample": opt_txt[:80]}
                                    )
                                    found_uneval = True
                                if not found_float_noise and re.search(
                                    r"\d+\.\d*(?:0{5,}|9{5,})\d+", opt_txt
                                ):
                                    cat2_float_224_or_noise.append(
                                        {
                                            "sub_kc_id": kid,
                                            "file": rel_bf,
                                            "kind": "float_precision_noise",
                                            "sample": opt_txt[:80],
                                        }
                                    )
                                    found_float_noise = True
            if seed_ec_sig:
                inst_eedi_groups[tuple(seed_ec_sig)].add(kid)

    # Scan curriculum plans & subject units for internal IDs and Category 8 bindings
    for pf in plan_files:
        txt = pf.read_text(encoding="utf-8")
        hits = _INTERNAL_ID_RE.findall(txt) + _INTERNAL_EXTRA_RE.findall(txt)
        if hits:
            cat7_internal_ids_plans.append(
                {
                    "file": str(pf.relative_to(_ATLAS_ROOT)).replace("\\", "/"),
                    "count": len(hits),
                    "tokens": sorted(set(hits))[:8],
                }
            )

    # Category 8: Scene-KC binding & diagram hygiene
    cat8_unknown_bindings: list[dict[str, Any]] = []
    cat8_invalid_params: list[dict[str, Any]] = []
    cat8_cross_scene_mismatches: list[dict[str, Any]] = []
    cat8_crystal_cavalier_leak: list[dict[str, Any]] = []
    kit_binding_groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    geom_binding_groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    geom_scene_groups: dict[str, list[str]] = defaultdict(list)

    for uf in unit_files:
        rel_uf = str(uf.relative_to(_ATLAS_ROOT)).replace("\\", "/")
        ud = json.loads(uf.read_text(encoding="utf-8"))
        for kc in ud.get("sub_kcs") or []:
            kid = str(kc["sub_kc_id"])
            name_zh = str(kc.get("name_zh") or "")
            raw_kc = json.dumps(kc, ensure_ascii=False)
            id_hits = _INTERNAL_ID_RE.findall(raw_kc) + _INTERNAL_EXTRA_RE.findall(raw_kc)
            if id_hits:
                cat7_internal_ids_subjects.append(
                    {"sub_kc_id": kid, "file": rel_uf, "tokens": sorted(set(id_hits))[:6]}
                )

            vb = kc.get("visualizer_binding") or {}
            eng = str(vb.get("engine") or "").strip()
            opt_eng = str(vb.get("optional_upgrade_engine") or "").strip()
            tid = str(vb.get("template_id") or "").strip()
            sid = str(vb.get("scene_id") or "").strip()
            dp = vb.get("default_params")
            dp_dict = dp if isinstance(dp, dict) else {}
            canon_dp = json.dumps(dp_dict, sort_keys=True, ensure_ascii=False)

            if eng == "html_kit_v2":
                if tid not in KIT_V2_TEMPLATE_IDS:
                    cat8_unknown_bindings.append({"sub_kc_id": kid, "file": rel_uf, "engine": eng, "id": tid})
                else:
                    errs = validate_params_strict(tid, dp_dict)
                    if errs:
                        cat8_invalid_params.append({"sub_kc_id": kid, "file": rel_uf, "template_id": tid, "errors": errs})
                kit_binding_groups[(tid, canon_dp)].append(kid)

            if eng == "lucern_geom_v1" or opt_eng == "lucern_geom_v1":
                if not sid or not has_geom_scene(sid):
                    cat8_unknown_bindings.append({"sub_kc_id": kid, "file": rel_uf, "engine": "lucern_geom_v1", "id": sid})
                else:
                    geom_binding_groups[(sid, canon_dp)].append(kid)
                    geom_scene_groups[sid].append(kid)
                    sc_obj = get_geom_scene(sid)
                    if isinstance(sc_obj, dict) and sc_obj.get("engine") == "spatial3d" and kc.get("subject_id") in ("h_chem", "j_chem"):
                        geom_html = render_geom_scene_html(sc_obj, overrides=dp_dict or None, kc_id=kid)
                        if 'data-view-presets="1"' in geom_html or "斜二测" in geom_html:
                            cat8_crystal_cavalier_leak.append({"sub_kc_id": kid, "file": rel_uf, "scene_id": sid})

            # Cross-scene semantic mismatches
            for rule_name, name_pat, bad_target in _CROSS_SCENE_SPECS:
                if (tid == bad_target or sid == bad_target) and re.search(name_pat, name_zh):
                    if rule_name == "h_math_line_bound_to_conic" and not kid.startswith("h_math.u10"):
                        continue
                    if rule_name == "j_phys_melting_shows_4stroke":
                        rendered_kit = render_visualizer_template(tid, dp_dict)
                        if "stroke" not in dp_dict and "四冲程" not in rendered_kit:
                            continue
                    cat8_cross_scene_mismatches.append(
                        {
                            "sub_kc_id": kid,
                            "file": rel_uf,
                            "rule": rule_name,
                            "binding_id": tid or sid,
                            "default_params": dp_dict,
                            "name_zh": name_zh[:60],
                        }
                    )

            # Check non-schema mode="purify" on crude salt (even though schema allows purify for water)
            if tid == "jchem_water_electrolysis_lab_v1" and dp_dict.get("mode") == "purify" and "粗盐" in name_zh:
                # already captured by j_chem_salt_purify_on_water_electrolysis
                pass

    # Scan offline_packs/{feynman,diagrams_v2} for internal IDs & shared SVG hashes
    diagrams_v2_svg_hashes: dict[str, set[str]] = defaultdict(set)
    for gf in sorted((_PACKS_ROOT / "feynman").glob("*.jsonl.gz")):
        rows = _read_jsonl_gz(gf)
        for row in rows:
            txt = json.dumps(row, ensure_ascii=False)
            hits = _INTERNAL_ID_RE.findall(txt) + _INTERNAL_EXTRA_RE.findall(txt)
            if hits:
                cat7_internal_ids_feynman.append(
                    {
                        "file": gf.name,
                        "kc_id": str(row.get("sub_kc_id") or row.get("atlas_kc_id") or row.get("target_id") or ""),
                        "tokens": sorted(set(hits))[:6],
                    }
                )

    for gf in sorted((_PACKS_ROOT / "diagrams_v2").glob("*.jsonl.gz")):
        rows = _read_jsonl_gz(gf)
        for row in rows:
            kid = str(row.get("sub_kc_id") or row.get("atlas_kc_id") or row.get("target_id") or "")
            txt = json.dumps(row, ensure_ascii=False)
            hits = _INTERNAL_ID_RE.findall(txt) + _INTERNAL_EXTRA_RE.findall(txt)
            if hits:
                cat7_internal_ids_diagrams_v2.append(
                    {"file": gf.name, "kc_id": kid, "tokens": sorted(set(hits))[:6]}
                )
            svg = str(row.get("diagram_svg") or row.get("svg") or "")
            if svg and kid:
                h = hashlib.sha256(svg.encode("utf-8")).hexdigest()[:16]
                diagrams_v2_svg_hashes[h].add(kid)

    # Category 5: Diagram-parameter numeric & 1:1 aspect ratio consistency
    cat5_kit_unequal_aspect: list[dict[str, Any]] = []
    for pyf in sorted((_KIT_V2_ROOT / "subjects").glob("*.py")):
        src = pyf.read_text(encoding="utf-8")
        # Detect distinct px/py numeric scale factors inside a template builder
        lines = src.splitlines()
        cur_fn = ""
        for idx, line in enumerate(lines, 1):
            m_fn = re.match(r"^def (_build_[a-zA-Z0-9_]+)\(", line)
            if m_fn:
                cur_fn = m_fn.group(1)
            m_sc = re.search(r"scX\s*=\s*(\d+(?:\.\d+)?)\s*,\s*scY\s*=\s*(\d+(?:\.\d+)?)", line)
            if m_sc and float(m_sc.group(1)) != float(m_sc.group(2)):
                cat5_kit_unequal_aspect.append(
                    {"file": pyf.name, "line": idx, "builder": cur_fn, "detail": m_sc.group(0)}
                )
            m_pxpy = re.search(r"function px\([^)]*\)\{[^}]*\*(\d+)[^}]*\}function py\([^)]*\)\{[^}]*\*(\d+)", line)
            if m_pxpy and float(m_pxpy.group(1)) != float(m_pxpy.group(2)):
                cat5_kit_unequal_aspect.append(
                    {"file": pyf.name, "line": idx, "builder": cur_fn, "detail": f"px*{m_pxpy.group(1)} vs py*{m_pxpy.group(2)}"}
                )

    cat5_scenes_v1_unequal_aspect: list[dict[str, Any]] = []
    for gf in sorted((_PACKS_ROOT / "scenes_v1").glob("*.jsonl.gz")):
        for sc in _read_jsonl_gz(gf):
            if sc.get("engine") == "analytic2d":
                norm_sc = normalize_analytic2d_scene_viewport(sc)
                vp = norm_sc.get("viewport") or {}
                w = float(vp.get("width", 640))
                h = float(vp.get("height", 400))
                pad = float(vp.get("padding_px", 28))
                b = vp.get("bounds") or [-6, 6, -4, 4]
                sx = (w - 2 * pad) / max(1e-9, float(b[1]) - float(b[0]))
                sy = (h - 2 * pad) / max(1e-9, float(b[3]) - float(b[2]))
                if abs(sx - sy) / max(sx, sy) > 0.05:
                    cat5_scenes_v1_unequal_aspect.append(
                        {
                            "shard": gf.name,
                            "scene_id": sc.get("scene_id"),
                            "sx": round(sx, 2),
                            "sy": round(sy, 2),
                            "bounds": b,
                        }
                    )

    # Category 8: empty-shell / stitched mini-components in kit_v2 & whiteboard_compiler / StudyOutline checks
    cat8_kit_empty_shells: list[dict[str, Any]] = []
    cat8_kit_stitched_minis: list[dict[str, Any]] = []
    for tid in KIT_V2_TEMPLATE_IDS:
        html = render_visualizer_template(tid, {})
        script_m = re.search(r"<script\b[^>]*>([\s\S]*?)</script>", html)
        script = script_m.group(1) if script_m else ""
        body = html[: script_m.start()] if script_m else html
        ctrl_ids = re.findall(r'<(?:input|button|select|div)\b[^>]*id="([^"]+)"', body)
        unwired = [cid for cid in ctrl_ids if cid not in script and not cid.startswith("fig-")]
        empty_paths = re.findall(r'<path\b[^>]*id="([^"]+)"[^>]*\bd=""', body)
        unwired_paths = [pid for pid in empty_paths if pid not in script]
        deco = sorted(DECORATIVE_KEYS.get(tid, ()))
        if unwired or unwired_paths or deco:
            cat8_kit_empty_shells.append(
                {
                    "template_id": tid,
                    "unwired_ids": unwired,
                    "unwired_paths": unwired_paths,
                    "decorative_params": deco,
                }
            )
        # Check for stitched unrelated mini-components (4-stroke in thermal lab / solid_net_view in cong_transform)
        if tid == "phys_measure_thermal_lab_v1":
            mode_spec = PARAM_SCHEMAS.get(tid, {}).get("mode")
            if "stroke" in PARAM_SCHEMAS.get(tid, {}) or "四冲程" in html or (mode_spec and "four_stroke" in getattr(mode_spec, "choices", ())):
                cat8_kit_stitched_minis.append(
                    {"template_id": tid, "reason": "stitches ruler+thermometer+phase-change+4-stroke engine"}
                )
        elif tid == "math_cong_transform_v1":
            mode_spec = PARAM_SCHEMAS.get(tid, {}).get("mode")
            if mode_spec and "solid_net_view" in getattr(mode_spec, "choices", ()):
                cat8_kit_stitched_minis.append(
                    {"template_id": tid, "reason": "stitches SSA+general_path+rotation+solid_net_view"}
                )

    wb_src = _WB_COMPILER_PATH.read_text(encoding="utf-8")
    wb_missing_parallel_re = "科内并行起点" not in wb_src
    wb_omits_geom_overrides = "overrides=" not in wb_src.split("render_geom_scene_html(")[1][:200] if "render_geom_scene_html(" in wb_src else False
    so_src = _STUDY_OUTLINE_PATH.read_text(encoding="utf-8")
    so_missing_internal_strip = "科内并行起点" not in so_src

    dup_raw_eedi = [
        {"choices": list(k), "sub_kc_ids": sorted(set(v))}
        for k, v in raw_eedi_groups.items()
        if len(set(v)) > 1
    ]
    dup_raw_eedi_concrete = [
        item for item in dup_raw_eedi if not any("{" in c for c in item["choices"])
    ]
    dup_inst_eedi = [
        {"choices_seed0": list(k[0]), "sub_kc_ids": sorted(v)}
        for k, v in inst_eedi_groups.items()
        if len(v) > 1
    ]
    dup_inst_step = [
        {"choices": list(k), "sub_kc_ids": sorted(v)}
        for k, v in inst_step_groups.items()
        if len(v) > 1
    ]
    dup_ut_opts = [
        {"choices": list(k), "sub_kc_ids": sorted(v)}
        for k, v in ut_opt_groups.items()
        if len(v) > 1
    ]

    dup_kit_bindings = [
        {"template_id": k[0], "default_params": json.loads(k[1]), "sub_kc_ids": v}
        for k, v in sorted(kit_binding_groups.items(), key=lambda kv: -len(kv[1]))
        if len(v) > 1
    ]
    dup_geom_bindings = [
        {"scene_id": k[0], "default_params": json.loads(k[1]), "sub_kc_ids": v}
        for k, v in sorted(geom_binding_groups.items(), key=lambda kv: -len(kv[1]))
        if len(v) > 1
    ]
    dup_geom_scenes = [
        {"scene_id": sid, "sub_kc_ids": kcs}
        for sid, kcs in sorted(geom_scene_groups.items(), key=lambda kv: -len(kv[1]))
        if len(kcs) > 1
    ]
    dup_diagrams_v2 = [
        {"svg_sha256_16": h, "sub_kc_ids": sorted(kcs)}
        for h, kcs in sorted(diagrams_v2_svg_hashes.items(), key=lambda kv: -len(kv[1]))
        if len(kcs) > 1
    ]

    counts = {
        "total_bank_files": len(bank_files),
        "total_bank_specs": total_specs,
        "total_unit_files": len(unit_files),
        "total_kit_v2_templates": len(KIT_V2_TEMPLATE_IDS),
        "cat1_concat_templates": len(cat1_concat_templates),
        "cat1_uneval_instantiated_math": len(cat1_uneval_instantiated_math),
        "cat1_slicing_templates": len(cat1_slicing),
        "cat2_minmax_templates": len(cat2_minmax),
        "cat2_derived_ab_or_dim": len(cat2_derived_ab_or_dim),
        "cat2_float_224_or_noise": len(cat2_float_224_or_noise),
        "cat3_phys_chem_change": len(cat3_phys_chem_change),
        "cat4_gas_testing_sequence": len(cat4_gas_testing),
        "cat5_kit_unequal_aspect": len(cat5_kit_unequal_aspect),
        "cat5_scenes_v1_analytic2d_unequal_aspect": len(cat5_scenes_v1_unequal_aspect),
        "cat6_sub_scaffold_missing_dollar": len(cat6_sub_scaffold_missing_dollar),
        "cat6_thin_space_var_total": len(cat6_thin_space_cjk_or_placeholder),
        "cat6_thin_space_cjk_vars": sum(1 for x in cat6_thin_space_cjk_or_placeholder if x["cjk_vars"]),
        "cat6_chem_typos": len(cat6_chem_typos),
        "cat7_generic_3opt_kcs": len(cat7_generic_3opt),
        "cat7_dup_raw_eedi_groups_all": len(dup_raw_eedi),
        "cat7_dup_raw_eedi_groups_concrete": len(dup_raw_eedi_concrete),
        "cat7_dup_inst_eedi_groups": len(dup_inst_eedi),
        "cat7_dup_inst_step_groups": len(dup_inst_step),
        "cat7_dup_inst_step_kcs": len({kid for g in dup_inst_step for kid in g["sub_kc_ids"]}),
        "cat7_dup_ut_opt_groups": len(dup_ut_opts),
        "cat7_param_boilerplate": len(cat7_param_boilerplate),
        "cat7_scenario_tag_only": len(cat7_scenario_tag_only),
        "cat7_internal_ids_banks": len(cat7_internal_ids_banks),
        "cat7_internal_ids_subjects": len(cat7_internal_ids_subjects),
        "cat7_internal_ids_plans": len(cat7_internal_ids_plans),
        "cat7_internal_ids_feynman": len(cat7_internal_ids_feynman),
        "cat7_internal_ids_diagrams_v2": len(cat7_internal_ids_diagrams_v2),
        "cat7_wb_missing_parallel_regex": int(wb_missing_parallel_re),
        "cat7_study_outline_missing_strip": int(so_missing_internal_strip),
        "cat8_unknown_bindings": len(cat8_unknown_bindings),
        "cat8_invalid_params": len(cat8_invalid_params),
        "cat8_cross_scene_mismatches": len(cat8_cross_scene_mismatches),
        "cat8_crystal_cavalier_leak": len(cat8_crystal_cavalier_leak),
        "cat8_wb_omits_geom_overrides": int(wb_omits_geom_overrides),
        "cat8_dup_kit_binding_groups": len(dup_kit_bindings),
        "cat8_dup_kit_binding_kcs": sum(len(g["sub_kc_ids"]) for g in dup_kit_bindings),
        "cat8_dup_geom_binding_groups": len(dup_geom_bindings),
        "cat8_dup_geom_binding_kcs": sum(len(g["sub_kc_ids"]) for g in dup_geom_bindings),
        "cat8_dup_geom_scene_groups": len(dup_geom_scenes),
        "cat8_dup_geom_scene_kcs": sum(len(g["sub_kc_ids"]) for g in dup_geom_scenes),
        "cat8_dup_diagrams_v2_groups": len(dup_diagrams_v2),
        "cat8_dup_diagrams_v2_kcs": sum(len(g["sub_kc_ids"]) for g in dup_diagrams_v2),
        "cat8_kit_empty_shells": len(cat8_kit_empty_shells),
        "cat8_kit_stitched_minis": len(cat8_kit_stitched_minis),
    }

    return {
        "schema_version": "lucern.wave_b_e2_audit.v1",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "counts": counts,
        "items": {
            "cat1_concat_templates": cat1_concat_templates,
            "cat1_uneval_instantiated_math": cat1_uneval_instantiated_math,
            "cat1_slicing_templates": cat1_slicing,
            "cat2_minmax_templates": cat2_minmax,
            "cat2_derived_ab_or_dim": cat2_derived_ab_or_dim,
            "cat2_float_224_or_noise": cat2_float_224_or_noise,
            "cat3_phys_chem_change": cat3_phys_chem_change,
            "cat4_gas_testing_sequence": cat4_gas_testing,
            "cat5_kit_unequal_aspect": cat5_kit_unequal_aspect,
            "cat5_scenes_v1_analytic2d_unequal_aspect": cat5_scenes_v1_unequal_aspect,
            "cat6_sub_scaffold_missing_dollar": cat6_sub_scaffold_missing_dollar,
            "cat6_thin_space_cjk_or_placeholder": cat6_thin_space_cjk_or_placeholder,
            "cat6_chem_typos": cat6_chem_typos,
            "cat7_generic_3opt_kcs": cat7_generic_3opt,
            "cat7_dup_raw_eedi_groups_concrete": dup_raw_eedi_concrete,
            "cat7_dup_raw_eedi_groups_all": dup_raw_eedi,
            "cat7_dup_inst_eedi_groups": dup_inst_eedi,
            "cat7_dup_inst_step_groups": dup_inst_step,
            "cat7_dup_ut_opt_groups": dup_ut_opts,
            "cat7_param_boilerplate": cat7_param_boilerplate,
            "cat7_scenario_tag_only": cat7_scenario_tag_only,
            "cat7_internal_ids_banks": cat7_internal_ids_banks,
            "cat7_internal_ids_subjects": cat7_internal_ids_subjects,
            "cat7_internal_ids_plans": cat7_internal_ids_plans,
            "cat7_internal_ids_feynman": cat7_internal_ids_feynman,
            "cat7_internal_ids_diagrams_v2": cat7_internal_ids_diagrams_v2,
            "cat8_unknown_bindings": cat8_unknown_bindings,
            "cat8_invalid_params": cat8_invalid_params,
            "cat8_cross_scene_mismatches": cat8_cross_scene_mismatches,
            "cat8_crystal_cavalier_leak": cat8_crystal_cavalier_leak,
            "cat8_dup_kit_binding_groups": dup_kit_bindings,
            "cat8_dup_geom_binding_groups": dup_geom_bindings,
            "cat8_dup_geom_scene_groups": dup_geom_scenes,
            "cat8_dup_diagrams_v2_groups": dup_diagrams_v2,
            "cat8_kit_empty_shells": cat8_kit_empty_shells,
            "cat8_kit_stitched_minis": cat8_kit_stitched_minis,
        },
        "code_flags": {
            "wb_missing_parallel_regex": wb_missing_parallel_re,
            "wb_omits_geom_overrides": wb_omits_geom_overrides,
            "study_outline_missing_strip": so_missing_internal_strip,
        },
    }


def render_markdown(report: dict[str, Any]) -> str:
    c = report["counts"]
    it = report["items"]
    cf = report["code_flags"]
    lines: list[str] = [
        "# Wave B Track E2 Full Audit Checklist (`R1.1–R1.3`)",
        "",
        f"- Generated at (UTC): `{report['generated_at_utc']}`",
        f"- Scanned: `{c['total_bank_files']}` unit bank files (`{c['total_bank_specs']}` specs), `{c['total_unit_files']}` subject unit JSONs, `{c['total_kit_v2_templates']}` Kit v2 templates, `offline_packs/{{feynman,diagrams_v2,scenes_v1}}`, `whiteboard_compiler.py`, `StudyOutline.tsx`.",
        "",
        "## Summary Counts",
        "",
        "| Category | Sub-check | Count |",
        "| :--- | :--- | :---: |",
        f"| 1. Concat & Slicing | `{{var}}+num` template concat (non-derived) | {c['cat1_concat_templates']} |",
        f"| 1. Concat & Slicing | Instantiated unevaluated `digit + digit` in options | {c['cat1_uneval_instantiated_math']} |",
        f"| 1. Concat & Slicing | `{{p[...]}}` string-slicing templates | {c['cat1_slicing_templates']} |",
        f"| 2. Min/Max & Derived | `min(...)` / `max(...)` templates | {c['cat2_minmax_templates']} |",
        f"| 2. Min/Max & Derived | `derived` `a*b` or incompatible `temp+time` | {c['cat2_derived_ab_or_dim']} |",
        f"| 2. Min/Max & Derived | Unrounded `22.4` / float noise | {c['cat2_float_224_or_noise']} |",
        f"| 3. Phys/Chem Change | Physical vs chemical change items | {c['cat3_phys_chem_change']} |",
        f"| 4. Gas Testing | Gas testing / purification sequence items | {c['cat4_gas_testing_sequence']} |",
        f"| 5. Aspect & Numeric | `kit_v2` unequal `px`/`py` scales | {c['cat5_kit_unequal_aspect']} |",
        f"| 5. Aspect & Numeric | `scenes_v1` `analytic2d` unequal aspect | {c['cat5_scenes_v1_analytic2d_unequal_aspect']} |",
        f"| 6. Wave A §5 Remaining | `sub_scaffold` missing `$...$` | {c['cat6_sub_scaffold_missing_dollar']} |",
        f"| 6. Wave A §5 Remaining | `\\,{{var}}` total specs (CJK param vars) | {c['cat6_thin_space_var_total']} ({c['cat6_thin_space_cjk_vars']}) |",
        f"| 6. Wave A §5 Remaining | Chemistry typos (`O=O`, `H-O-C=Cl`, `NaOH`/`NaCl` oxidizer, etc.) | {c['cat6_chem_typos']} |",
        f"| 7. Boilerplate & IDs | Generic 3-option step templates | {c['cat7_generic_3opt_kcs']} |",
        f"| 7. Boilerplate & IDs | Duplicate concrete `eedi_choices` groups | {c['cat7_dup_raw_eedi_groups_concrete']} (all raw: {c['cat7_dup_raw_eedi_groups_all']}) |",
        f"| 7. Boilerplate & IDs | Duplicate instantiated step option groups (KCs) | {c['cat7_dup_inst_step_groups']} ({c['cat7_dup_inst_step_kcs']}) |",
        f"| 7. Boilerplate & IDs | Duplicate `unseen_transfer.final_options` groups | {c['cat7_dup_ut_opt_groups']} |",
        f"| 7. Boilerplate & IDs | `(取参数 p = ...)` / `(基准参数 ...)` stems | {c['cat7_param_boilerplate']} |",
        f"| 7. Boilerplate & IDs | Scenario-tag-only stems (`在「{{sc}}」情境中` / `围绕核心考点`) | {c['cat7_scenario_tag_only']} |",
        f"| 7. Boilerplate & IDs | Internal IDs in `banks` / `subjects` / `plans` / `feynman` / `diagrams_v2` | {c['cat7_internal_ids_banks']} / {c['cat7_internal_ids_subjects']} / {c['cat7_internal_ids_plans']} / {c['cat7_internal_ids_feynman']} / {c['cat7_internal_ids_diagrams_v2']} |",
        f"| 8. Scene-KC Hygiene | Cross-scene semantic mismatches | {c['cat8_cross_scene_mismatches']} |",
        f"| 8. Scene-KC Hygiene | Chemistry `spatial3d` `斜二测/主视` view-preset leak | {c['cat8_crystal_cavalier_leak']} |",
        f"| 8. Scene-KC Hygiene | Shared `(template_id, default_params)` in `html_kit_v2` groups (KCs) | {c['cat8_dup_kit_binding_groups']} ({c['cat8_dup_kit_binding_kcs']}) |",
        f"| 8. Scene-KC Hygiene | Shared `(scene_id, default_params)` in `lucern_geom_v1` groups (KCs) | {c['cat8_dup_geom_binding_groups']} ({c['cat8_dup_geom_binding_kcs']}) |",
        f"| 8. Scene-KC Hygiene | Shared `scene_id` in `lucern_geom_v1` groups (KCs) | {c['cat8_dup_geom_scene_groups']} ({c['cat8_dup_geom_scene_kcs']}) |",
        f"| 8. Scene-KC Hygiene | Shared `diagrams_v2` SVG hashes across distinct KCs (KCs) | {c['cat8_dup_diagrams_v2_groups']} ({c['cat8_dup_diagrams_v2_kcs']}) |",
        f"| 8. Scene-KC Hygiene | Empty-shell / unwired `kit_v2` templates | {c['cat8_kit_empty_shells']} |",
        f"| 8. Scene-KC Hygiene | Stitched unrelated mini-component `kit_v2` templates | {c['cat8_kit_stitched_minis']} |",
        "",
        "## Code-Level Flags",
        "",
        f"- `whiteboard_compiler.py` `_INTERNAL_RESEARCH_PAREN_RE` missing `科内并行起点`: `{cf['wb_missing_parallel_regex']}`",
        f"- `whiteboard_compiler.py` `render_geom_scene_html` omits `overrides=default_params`: `{cf['wb_omits_geom_overrides']}`",
        f"- `StudyOutline.tsx` missing internal ID sanitization helper: `{cf['study_outline_missing_strip']}`",
        "",
    ]

    def add_section(title: str, rows: list[Any], *, limit: int = 50) -> None:
        lines.append(f"## {title} ({len(rows)} total)")
        lines.append("")
        if not rows:
            lines.append("- None")
            lines.append("")
            return
        for row in rows[:limit]:
            lines.append(f"- `{json.dumps(row, ensure_ascii=False)}`")
        if len(rows) > limit:
            lines.append(f"- ... and {len(rows) - limit} more (see `m1_e2_checklist.json`)")
        lines.append("")

    add_section("1a. String-Concatenation Templates (`{var}+num`)", it["cat1_concat_templates"])
    add_section("1b. Unevaluated `digit + digit` in Instantiated Options", it["cat1_uneval_instantiated_math"])
    add_section("1c. String-Slicing Templates (`{p[...]}`)", it["cat1_slicing_templates"])
    add_section("2a. `min(...)` / `max(...)` Templates", it["cat2_minmax_templates"])
    add_section("2b. Suspicious `derived` (`a*b`, `temp+time`)", it["cat2_derived_ab_or_dim"])
    add_section("2c. Unrounded `22.4` & Float Precision Noise", it["cat2_float_224_or_noise"])
    add_section("3. Physical vs Chemical Change Items", it["cat3_phys_chem_change"], limit=100)
    add_section("4. Gas Testing / Purification Sequence Items", it["cat4_gas_testing_sequence"], limit=100)
    add_section("5a. `kit_v2` Unequal Coordinate Scales", it["cat5_kit_unequal_aspect"])
    add_section("5b. `scenes_v1` `analytic2d` Unequal Aspect Ratios", it["cat5_scenes_v1_analytic2d_unequal_aspect"], limit=30)
    add_section("6a. `sub_scaffold` Missing `$...$`", it["cat6_sub_scaffold_missing_dollar"], limit=40)
    add_section("6b. `\\,{var}` Wrapping CJK Params", [x for x in it["cat6_thin_space_cjk_or_placeholder"] if x["cjk_vars"]], limit=40)
    add_section("6c. Chemistry Typos (`h_chem`/`j_chem`)", it["cat6_chem_typos"])
    add_section("7a. Duplicate Instantiated Step Option Groups", it["cat7_dup_inst_step_groups"], limit=50)
    add_section("7b. Duplicate Concrete `eedi_choices` Groups", it["cat7_dup_raw_eedi_groups_concrete"], limit=20)
    add_section("7c. Duplicate `unseen_transfer.final_options` Groups", it["cat7_dup_ut_opt_groups"], limit=20)
    add_section("7d. Generic 3-Option Step Templates", it["cat7_generic_3opt_kcs"], limit=30)
    add_section("7e. Parameter Boilerplate (`取参数` / `基准参数`)", it["cat7_param_boilerplate"], limit=30)
    add_section("7f. Scenario-Tag-Only Stems", it["cat7_scenario_tag_only"], limit=30)
    add_section("7g. Internal IDs in `subjects/*/units/*.json`", it["cat7_internal_ids_subjects"], limit=60)
    add_section("7h. Internal IDs in `curriculum_plan.json`", it["cat7_internal_ids_plans"], limit=30)
    add_section("7i. Internal IDs in `banks/*/*.json`", it["cat7_internal_ids_banks"], limit=40)
    add_section("7j. Internal IDs in `offline_packs/feynman`", it["cat7_internal_ids_feynman"], limit=40)
    add_section("7k. Internal IDs in `offline_packs/diagrams_v2`", it["cat7_internal_ids_diagrams_v2"], limit=40)
    add_section("8a. Cross-Scene Semantic Mismatches", it["cat8_cross_scene_mismatches"], limit=80)
    add_section("8b. Chemistry `spatial3d` Cavalier/Front View Preset Leak", it["cat8_crystal_cavalier_leak"], limit=40)
    add_section("8c. Shared `(template_id, default_params)` in `html_kit_v2`", it["cat8_dup_kit_binding_groups"], limit=30)
    add_section("8d. Shared `(scene_id, default_params)` in `lucern_geom_v1`", it["cat8_dup_geom_binding_groups"], limit=30)
    add_section("8e. Shared `diagrams_v2` SVG Hashes Across Distinct KCs", it["cat8_dup_diagrams_v2_groups"], limit=30)
    add_section("8f. Empty-Shell `kit_v2` Templates", it["cat8_kit_empty_shells"])
    add_section("8g. Stitched Unrelated Mini-Component `kit_v2` Templates", it["cat8_kit_stitched_minis"])

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave B Track E2 full audit scanner.")
    parser.add_argument("--json-out", type=Path, default=None, help="Output JSON checklist path.")
    parser.add_argument("--md-out", type=Path, default=None, help="Output Markdown checklist path.")
    parser.add_argument("--summary", action="store_true", help="Print JSON summary counts.")
    args = parser.parse_args(argv)

    report = run_audit()
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    if args.md_out is not None:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown(report), encoding="utf-8")
    if args.summary or (args.json_out is None and args.md_out is None):
        print(json.dumps(report["counts"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
