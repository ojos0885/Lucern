#!/usr/bin/env python3
"""Ingest, sanitize, repair, and QG-verify the High-School Chemistry & Biology S2B bank.

Reads upstream verified specs from ``s2b_all_10subj_verified.jsonl`` (with fallback to
``s2b_1b_all_verified.jsonl``), normalizes proof modes, CSS/MathJax leaks, triple-brace
exponents, float formatting, and duplicate options; applies targeted per-KC repairs
including chemical-equation balance fixes and semantic biology formula fixes; runs
``QG-1..6`` (and an explicit ingestion-time ``h_chem`` equation balance gate) across
configurable seed counts (25 under ``--full-symbolic``); atomically writes sharded
``dt-src/deeptutor/learning/atlas/banks/{h_chem,h_bio}/u{NN}.json``; and keeps
``subjects/{h_chem,h_bio}/`` untouched unless ``--sync-atlas-metadata`` is passed.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from copy import deepcopy
import itertools
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DT_SRC = _REPO_ROOT / "dt-src"
_CONTENT_FACTORY_DIR = Path(__file__).resolve().parent
for _p in (str(_DT_SRC), str(_CONTENT_FACTORY_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ingest_hs_math_phys_s2b_bank as mp  # noqa: E402

from deeptutor.learning.atlas.html_templates import KIT_V2_TEMPLATE_IDS  # noqa: E402
from deeptutor.learning.atlas.loader import (  # noqa: E402
    AtlasRegistry,
    _safe_ast_eval_expr,
    get_atlas_registry,
)
from deeptutor.learning.atlas.quality_gate import run_quality_gate  # noqa: E402
from deeptutor.learning.models import StepScaffoldProblemSpec  # noqa: E402
from deeptutor.services.practice.stem_verifiers.chemistry import (  # noqa: E402
    _is_unlabeled_chem_equation,
    check_thermochem_hess,
    verify_chemical_equation,
)
from deeptutor.services.practice.step_scaffold_runtime import (  # noqa: E402
    StepScaffoldRuntime,
    _grade_step_answer,
    _normalize_raw_transfer_entry,
)

HS_CB_SUBJECTS: tuple[str, ...] = ("h_chem", "h_bio")
DEFAULT_INPUT_DIR = Path(r"D:\Lucern-Dev-Forge\gpu_runs\s2b_content_factory")
DEFAULT_OUTPUT_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas" / "banks"
_SUBJECTS_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas" / "subjects"

# 32 High-School Chem/Bio Flagship exemplars (16 h_chem.u07-u08 + 16 h_bio.u06)
FLAGSHIP_32_CB_IDS: tuple[str, ...] = (
    # h_chem.u07..u08 (16)
    "h_chem.u07.t01.s2",
    "h_chem.u07.t02.s2",
    "h_chem.u07.t03.s2",
    "h_chem.u07.t04.s1",
    "h_chem.u07.t05.s2",
    "h_chem.u07.t06.s2",
    "h_chem.u07.t07.s2",
    "h_chem.u07.t08.s2",
    "h_chem.u07.t09.s3",
    "h_chem.u07.t10.s2",
    "h_chem.u08.t01.s1",
    "h_chem.u08.t01.s2",
    "h_chem.u08.t03.s2",
    "h_chem.u08.t04.s2",
    "h_chem.u08.t07.s3",
    "h_chem.u08.t08.s1",
    # h_bio.u06 (16)
    "h_bio.u06.t01.s1",
    "h_bio.u06.t01.s2",
    "h_bio.u06.t02.s1",
    "h_bio.u06.t02.s3",
    "h_bio.u06.t03.s1",
    "h_bio.u06.t03.s3",
    "h_bio.u06.t05.s2",
    "h_bio.u06.t06.s2",
    "h_bio.u06.t06.s4",
    "h_bio.u06.t07.s2",
    "h_bio.u06.t08.s1",
    "h_bio.u06.t08.s3",
    "h_bio.u06.t09.s1",
    "h_bio.u06.t10.s3",
    "h_bio.u06.t11.s2",
    "h_bio.u06.t12.s2",
)

_PROOF_MODE_MAP: dict[str, str] = {
    "plugin": "plugin_proved",
    "rubric": "rubric_and_audit",
    "sympy": "sympy_proved",
}

_MATHJAX_CSS_RE = re.compile(r"\.widgets\.widgets-mathjax\.MathJax_SVG_LineBox\s*\{[^}]*\}")
_TRIPLE_BRACE_SUBSUP_RE = re.compile(r"(\^|_)\{\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}\}")
_FORMAT_SPEC_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*):\.(\d+)f\}")
_HCHEM_EQ_CHECKERS: frozenset[str] = frozenset({
    "check_atom_balance",
    "check_charge_balance",
    "check_redox_electrons",
    "check_thermochem_hess",
})
_CHEM_ARROW_OP_RE = re.compile(r"(?:\\rightarrow|\\longrightarrow|\\xrightarrow|\\rightleftharpoons|→|⇌)")
_THERMO_FORMULA_RE = re.compile(r"\\Delta\s*H|E_\{|Z_\{|\\Pi_|K_[acp]?\b")
_POLYMER_EQ_RE = re.compile(r"\]_n|\)_n")


def load_cb_atlas_meta() -> dict[str, dict[str, Any]]:
    """Load Sub-KC metadata directly from ``subjects/{h_chem,h_bio}/units/*.json``."""
    meta: dict[str, dict[str, Any]] = {}
    for sid in HS_CB_SUBJECTS:
        unit_files = sorted((_SUBJECTS_DIR / sid / "units").glob("u*.json"))
        for uf in unit_files:
            payload = json.loads(uf.read_text(encoding="utf-8"))
            for sk in payload.get("sub_kcs", []):
                meta[sk["sub_kc_id"]] = sk
    return meta


def load_cb_upstream_seed_specs(input_dir: Path) -> list[dict[str, Any]]:
    """Read canonical s2b_all_10subj_verified.jsonl (fallback s2b_1b_all_verified.jsonl) for h_chem & h_bio."""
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
                if kid.startswith(("h_chem.", "h_bio.")):
                    specs_by_id[kid] = entry
        if specs_by_id:
            return list(specs_by_id.values())
    return list(specs_by_id.values())


# ---------------------------------------------------------------------------
# Generic Normalizers (Before _brace_protect_subsup_params)
# ---------------------------------------------------------------------------


def _strip_mathjax_css_nested(obj: Any) -> Any:
    if isinstance(obj, str):
        if "MathJax_SVG_LineBox" not in obj:
            return obj
        return _MATHJAX_CSS_RE.sub("", obj).strip()
    if isinstance(obj, list):
        return [_strip_mathjax_css_nested(x) for x in obj]
    if isinstance(obj, tuple):
        return tuple(_strip_mathjax_css_nested(x) for x in obj)
    if isinstance(obj, dict):
        return {
            (_strip_mathjax_css_nested(k) if isinstance(k, str) else k): _strip_mathjax_css_nested(v)
            for k, v in obj.items()
        }
    return obj


def _unescape_triple_brace_subsup_nested(obj: Any) -> Any:
    if isinstance(obj, str):
        if "{{{" not in obj:
            return obj
        return _TRIPLE_BRACE_SUBSUP_RE.sub(r"\1{\2}", obj)
    if isinstance(obj, list):
        return [_unescape_triple_brace_subsup_nested(x) for x in obj]
    if isinstance(obj, tuple):
        return tuple(_unescape_triple_brace_subsup_nested(x) for x in obj)
    if isinstance(obj, dict):
        return {
            (_unescape_triple_brace_subsup_nested(k) if isinstance(k, str) else k): _unescape_triple_brace_subsup_nested(v)
            for k, v in obj.items()
        }
    return obj


def _cleanup_format_specs_and_floats(spec: dict[str, Any]) -> None:
    """Convert `{var:.Nf}` placeholders to `{var}` and round corresponding derived expressions."""
    precision_vars: dict[str, int] = {}

    def _scan_and_clean(obj: Any) -> Any:
        if isinstance(obj, str):
            def _repl(m: re.Match[str]) -> str:
                var, prec = m.group(1), int(m.group(2))
                precision_vars[var] = max(precision_vars.get(var, 0), prec)
                return f"{{{var}}}"

            return _FORMAT_SPEC_PLACEHOLDER_RE.sub(_repl, obj) if ":. " in obj or ":" in obj else obj
        if isinstance(obj, list):
            return [_scan_and_clean(x) for x in obj]
        if isinstance(obj, tuple):
            return tuple(_scan_and_clean(x) for x in obj)
        if isinstance(obj, dict):
            return {
                (_scan_and_clean(k) if isinstance(k, str) else k): _scan_and_clean(v)
                for k, v in obj.items()
            }
        return obj

    for fld in ("stem_zh_template", "final_answer_template", "steps", "eedi_choices", "final_options", "unseen_transfer"):
        if fld in spec and spec[fld] is not None:
            spec[fld] = _scan_and_clean(spec[fld])

    if precision_vars:
        vp = spec.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
            for var, prec in precision_vars.items():
                if var in vp["derived"] and isinstance(vp["derived"][var], str):
                    expr = vp["derived"][var].strip()
                    if not expr.startswith("round("):
                        vp["derived"][var] = f"round({expr}, {prec})"


def _dedup_hint2_and_step_options(spec: dict[str, Any]) -> None:
    """Deduplicate hint2 sub_options (keeping sub_expected) and ensure step choice options are distinct."""
    for st in spec.get("steps") or []:
        for h in st.get("hints") or []:
            if h.get("level") != 2:
                continue
            sub_opts = h.get("sub_options")
            sub_exp = str(h.get("sub_expected") or "").strip()
            if isinstance(sub_opts, list) and sub_opts:
                deduped: list[str] = []
                seen: set[str] = set()
                if sub_exp:
                    deduped.append(sub_exp)
                    seen.add(sub_exp)
                for item in sub_opts:
                    s_item = str(item).strip()
                    if s_item and s_item not in seen:
                        deduped.append(s_item)
                        seen.add(s_item)
                if len(deduped) == 1:
                    deduped.append("上述说法均不准确")
                h["sub_options"] = deduped
            elif isinstance(sub_opts, dict) and sub_opts:
                seen_v: set[str] = set()
                for ok, ov in list(sub_opts.items()):
                    sv = str(ov).strip()
                    if sv in seen_v:
                        sub_opts[ok] = f"{sv}（干扰项 {ok}）"
                    seen_v.add(str(sub_opts[ok]).strip())

    # Deduplicate scenario w1/w2/w3 collisions that cause duplicate step options
    vp = spec.get("variant_pool")
    if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
        for sc in vp["scenarios"]:
            if not isinstance(sc, dict):
                continue
            ok_val = str(sc.get("ok") or "").strip()
            used = {ok_val} if ok_val else set()
            fallback_pool = [
                "混淆反应条件或忽略粒子守恒约束",
                "违背单一变量控制或方向性判定原则",
                "未检验边界条件与化学计量比直接外推",
            ]
            for wk in ("w1", "w2", "w3"):
                if wk not in sc:
                    continue
                wv = str(sc[wk] or "").strip()
                if not wv or wv in used:
                    replacement = next((fb for fb in fallback_pool if fb not in used), f"{wv}（错误判据 {wk}）")
                    sc[wk] = replacement
                used.add(str(sc[wk]).strip())


# ---------------------------------------------------------------------------
# Concrete Per-KC Repairs (Explorer 1 §4.3 + Audit Discoveries)
# ---------------------------------------------------------------------------


def _fix_specific_cb_seed_defects(spec: dict[str, Any]) -> dict[str, Any]:
    kid = str(spec.get("sub_kc_id") or "")

    # ---------------- h_chem repairs ----------------
    if kid == "h_chem.u01.t03.s2":
        # Replace impossible Na_a Cl_b with real strong-acid/strong-base salts
        scenarios = [
            {
                "sc": "硫酸钠 $\\text{Na}_2\\text{SO}_4$",
                "eq": "$ \\text{Na}_2\\text{SO}_4 \\rightarrow 2\\text{Na}^+ + \\text{SO}_4^{2-} $",
                "rhs": "$ 2\\text{Na}^+ + \\text{SO}_4^{2-} $",
                "w1": "$ \\text{Na}_2\\text{SO}_4 \\rightarrow \\text{Na}^+ + \\text{SO}_4^{2-} $",
                "w2": "$ \\text{Na}_2\\text{SO}_4 \\rightarrow \\text{Na}_2^+ + \\text{SO}_4^{2-} $",
                "w3": "$ \\text{Na}_2\\text{SO}_4 \\rightarrow 2\\text{Na}^+ + 2\\text{SO}_4^{2-} $",
            },
            {
                "sc": "氯化钡 $\\text{BaCl}_2$",
                "eq": "$ \\text{BaCl}_2 \\rightarrow \\text{Ba}^{2+} + 2\\text{Cl}^- $",
                "rhs": "$ \\text{Ba}^{2+} + 2\\text{Cl}^- $",
                "w1": "$ \\text{BaCl}_2 \\rightarrow \\text{Ba}^{2+} + \\text{Cl}^- $",
                "w2": "$ \\text{BaCl}_2 \\rightarrow \\text{Ba}^{2+} + \\text{Cl}_2^- $",
                "w3": "$ \\text{BaCl}_2 \\rightarrow 2\\text{Ba}^{2+} + 2\\text{Cl}^- $",
            },
            {
                "sc": "硫酸钾 $\\text{K}_2\\text{SO}_4$",
                "eq": "$ \\text{K}_2\\text{SO}_4 \\rightarrow 2\\text{K}^+ + \\text{SO}_4^{2-} $",
                "rhs": "$ 2\\text{K}^+ + \\text{SO}_4^{2-} $",
                "w1": "$ \\text{K}_2\\text{SO}_4 \\rightarrow \\text{K}^+ + \\text{SO}_4^{2-} $",
                "w2": "$ \\text{K}_2\\text{SO}_4 \\rightarrow \\text{K}_2^+ + \\text{SO}_4^{2-} $",
                "w3": "$ \\text{K}_2\\text{SO}_4 \\rightarrow 2\\text{K}^+ + 2\\text{SO}_4^{2-} $",
            },
            {
                "sc": "氯化镁 $\\text{MgCl}_2$",
                "eq": "$ \\text{MgCl}_2 \\rightarrow \\text{Mg}^{2+} + 2\\text{Cl}^- $",
                "rhs": "$ \\text{Mg}^{2+} + 2\\text{Cl}^- $",
                "w1": "$ \\text{MgCl}_2 \\rightarrow \\text{Mg}^{2+} + \\text{Cl}^- $",
                "w2": "$ \\text{MgCl}_2 \\rightarrow \\text{Mg}^{2+} + \\text{Cl}_2^- $",
                "w3": "$ \\text{MgCl}_2 \\rightarrow 2\\text{Mg}^{2+} + 2\\text{Cl}^- $",
            },
            {
                "sc": "氯化钙 $\\text{CaCl}_2$",
                "eq": "$ \\text{CaCl}_2 \\rightarrow \\text{Ca}^{2+} + 2\\text{Cl}^- $",
                "rhs": "$ \\text{Ca}^{2+} + 2\\text{Cl}^- $",
                "w1": "$ \\text{CaCl}_2 \\rightarrow \\text{Ca}^{2+} + \\text{Cl}^- $",
                "w2": "$ \\text{CaCl}_2 \\rightarrow \\text{Ca}^{2+} + \\text{Cl}_2^- $",
                "w3": "$ \\text{CaCl}_2 \\rightarrow 2\\text{Ca}^{2+} + 2\\text{Cl}^- $",
            },
        ]
        spec["variant_pool"] = {"mode": "scenario_cartesian", "scenarios": scenarios}
        spec["stem_zh_template"] = "请写出强酸强碱盐 {sc} 在水溶液中完全电离的电离方程式。"
        spec["final_answer_template"] = "{eq}"
        spec["steps"] = [
            mp._step(
                1,
                kid,
                "写出 {sc} 在水溶液中完全电离的电离方程式，注意原子守恒与电荷守恒。",
                "完整电离方程式为：{eq}。",
                "强电解质在水中完全电离为自由移动的阴、阳离子，且左右原子与电荷均守恒。",
                "symbolic",
                "{eq}",
                "check_charge_balance",
                [
                    mp._h1("电离方程式需同时符合原子守恒与电荷守恒，多原子离子团不可拆散。"),
                    mp._h2_choice("强酸强碱盐在水溶液中电离时，原子个数和电荷代数和是否守恒？", ["均守恒", "只守恒原子"], "均守恒", "check_charge_balance"),
                    mp._h3("完整电离方程式为：{eq}。"),
                ],
                {"{w1}": "hc_electrolyte_self_ion", "{w2}": "hc_charge_not_balanced"},
            ),
            mp._step(
                2,
                kid,
                "写出 {sc} 在熔融态完全电离的电离方程式。",
                "熔融态完全电离方程式为：{eq}。",
                "强酸强碱盐在熔融状态下同样完全电离为阴、阳离子。",
                "symbolic",
                "{eq}",
                "check_charge_balance",
                [
                    mp._h1("正盐（如硫酸盐、氯化物）在熔融态与水溶液中电离出的离子种类一致。"),
                    mp._h2_choice("强酸强碱正盐在熔融态下是否发生完全电离？", ["完全电离", "不电离"], "完全电离", "check_charge_balance"),
                    mp._h3("熔融态电离方程式为：{eq}。"),
                ],
                {"{w3}": "hc_charge_not_balanced"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "{eq}", "answer_value": "{eq}", "misconception_code": None},
            {"is_correct": False, "text_zh": "{w1}", "answer_value": "{w1}", "misconception_code": "hc_electrolyte_self_ion"},
            {"is_correct": False, "text_zh": "{w2}", "answer_value": "{w2}", "misconception_code": "hc_charge_not_balanced"},
            {"is_correct": False, "text_zh": "{w3}", "answer_value": "{w3}", "misconception_code": "hc_atom_not_balanced"},
        ]
        spec["unseen_transfer"] = mp._ut_spec(
            kid,
            kp_type="procedure",
            angle="molten_vs_aqueous_bisulfate",
            symbolic_proof_mode="plugin_proved",
            stem_zh="请写出强酸强碱正盐 $\\text{Al}_2(\\text{SO}_4)_3$ 在水溶液中完全电离的电离方程式。",
            final_answer="$ \\text{Al}_2(\\text{SO}_4)_3 \\rightarrow 2\\text{Al}^{3+} + 3\\text{SO}_4^{2-} $",
            steps=[
                mp._step(
                    1,
                    kid,
                    "判断 $\\text{Al}_2(\\text{SO}_4)_3$ 电离出的阳离子和阴离子种类。",
                    "电离生成 $\\text{Al}^{3+}$ 与 $\\text{SO}_4^{2-}$。",
                    "硫酸根作为整体原子团不能拆写。",
                    "choice",
                    "A",
                    "choice.exact_with_misconception",
                    [
                        mp._h1("硫酸根是完整的多原子阴离子。"),
                        mp._h2_choice("$\\text{SO}_4^{2-}$ 在水中是否拆成硫离子和氧离子？", ["不能拆散", "可以拆散"], "不能拆散"),
                        mp._h3("电离出 $2\\text{Al}^{3+}$ 和 $3\\text{SO}_4^{2-}$。"),
                    ],
                    {"B": "hc_electrolyte_self_ion", "C": "hc_charge_not_balanced"},
                    options={"A": "$\\text{Al}^{3+}$ 和 $\\text{SO}_4^{2-}$", "B": "$\\text{Al}_2^{3+}$ 和 $\\text{SO}_4^{2-}$", "C": "$\\text{Al}^{3+}$、$\\text{S}^{6+}$ 和 $\\text{O}^{2-}$"},
                ),
                mp._step(
                    2,
                    kid,
                    "写出配平后的电离方程式：",
                    "$ \\text{Al}_2(\\text{SO}_4)_3 \\rightarrow 2\\text{Al}^{3+} + 3\\text{SO}_4^{2-} $",
                    "电荷守恒：$2\\times(+3) + 3\\times(-2) = 0$。",
                    "symbolic",
                    "$ \\text{Al}_2(\\text{SO}_4)_3 \\rightarrow 2\\text{Al}^{3+} + 3\\text{SO}_4^{2-} $",
                    "check_charge_balance",
                    [
                        mp._h1("系数应满足铝原子数为 2、硫酸根数为 3。"),
                        mp._h2_choice("左右两边电荷代数和是否为 0？", ["是", "否"], "是"),
                        mp._h3("$ \\text{Al}_2(\\text{SO}_4)_3 \\rightarrow 2\\text{Al}^{3+} + 3\\text{SO}_4^{2-} $。"),
                    ],
                    {"$ \\text{Al}_2(\\text{SO}_4)_3 \\rightarrow \\text{Al}^{3+} + \\text{SO}_4^{2-} $": "hc_charge_not_balanced"},
                ),
            ],
        )
        return spec

    if kid == "h_chem.u01.t06.s3":
        scenarios = spec["variant_pool"]["scenarios"]
        # scenarios[1]: Ba(OH)2 + KAl(SO4)2 呈中性 -> Al3+ + 3OH- = Al(OH)3↓, so 2 Al3+ : 6 OH- : 3 Ba2+ : 3 SO4^2-
        scenarios[1]["ok"] = "$2\\text{Al}^{3+} + 3\\text{SO}_4^{2-} + 3\\text{Ba}^{2+} + 6\\text{OH}^- = 3\\text{BaSO}_4\\downarrow + 2\\text{Al(OH)}_3\\downarrow$"
        scenarios[1]["w1"] = "$\\text{Ba}^{2+} + 2\\text{OH}^- + \\text{SO}_4^{2-} + \\text{Al}^{3+} = \\text{BaSO}_4\\downarrow + \\text{Al(OH)}_3\\downarrow$"
        scenarios[1]["w2"] = "$\\text{Al}^{3+} + 2\\text{SO}_4^{2-} + 2\\text{Ba}^{2+} + 4\\text{OH}^- = 2\\text{BaSO}_4\\downarrow + \\text{AlO}_2^- + 2\\text{H}_2\\text{O}$"
        scenarios[1]["w3"] = "$2\\text{Al}^{3+} + 3\\text{SO}_4^{2-} + 3\\text{Ba}^{2+} + 4\\text{OH}^- = 3\\text{BaSO}_4\\downarrow + 2\\text{Al(OH)}_3\\downarrow$"
        # scenarios[2]: Ba(OH)2 + NaHSO4 最大沉淀 -> 1:1 (SO4^2- + Ba2+ + H+ + OH- = BaSO4↓ + H2O)
        scenarios[2]["ok"] = "$\\text{Ba}^{2+} + \\text{OH}^- + \\text{H}^+ + \\text{SO}_4^{2-} = \\text{BaSO}_4\\downarrow + \\text{H}_2\\text{O}$"
        # scenarios[3]: Ba(OH)2 + KAl(SO4)2 最大沉淀 -> SO4^2- 全部沉淀 (1 KAl(SO4)2 : 2 Ba(OH)2)
        scenarios[3]["ok"] = "$\\text{Al}^{3+} + 2\\text{SO}_4^{2-} + 2\\text{Ba}^{2+} + 4\\text{OH}^- = 2\\text{BaSO}_4\\downarrow + \\text{AlO}_2^- + 2\\text{H}_2\\text{O}$"
        scenarios[3]["w1"] = "$2\\text{Al}^{3+} + 3\\text{SO}_4^{2-} + 3\\text{Ba}^{2+} + 6\\text{OH}^- = 3\\text{BaSO}_4\\downarrow + 2\\text{Al(OH)}_3\\downarrow$"
        scenarios[3]["w2"] = "$\\text{Al}^{3+} + 2\\text{SO}_4^{2-} + 2\\text{Ba}^{2+} + 3\\text{OH}^- = 2\\text{BaSO}_4\\downarrow + \\text{Al(OH)}_3\\downarrow$"
        scenarios[3]["w3"] = "$\\text{Al}^{3+} + \\text{SO}_4^{2-} + \\text{Ba}^{2+} + 4\\text{OH}^- = \\text{BaSO}_4\\downarrow + \\text{AlO}_2^- + 2\\text{H}_2\\text{O}$"
        return spec

    if kid == "h_chem.u01.t10.s1":
        scenarios = [
            {
                "sc": "酸性高锰酸钾氧化亚铁离子",
                "skeleton": "$ \\text{Fe}^{2+} + \\text{MnO}_4^- + \\text{H}^+ \\rightarrow \\text{Fe}^{3+} + \\text{Mn}^{2+} + \\text{H}_2\\text{O} $",
                "e_lcm": "5",
                "w_e": "10",
                "ok": "$ 5\\text{Fe}^{2+} + \\text{MnO}_4^- + 8\\text{H}^+ \\rightarrow 5\\text{Fe}^{3+} + \\text{Mn}^{2+} + 4\\text{H}_2\\text{O} $",
                "w1": "$ 4\\text{Fe}^{2+} + \\text{MnO}_4^- + 8\\text{H}^+ \\rightarrow 4\\text{Fe}^{3+} + \\text{Mn}^{2+} + 4\\text{H}_2\\text{O} $",
                "w2": "$ 5\\text{Fe}^{2+} + \\text{MnO}_4^- + 4\\text{H}^+ \\rightarrow 5\\text{Fe}^{3+} + \\text{Mn}^{2+} + 2\\text{H}_2\\text{O} $",
                "w3": "$ 5\\text{Fe}^{2+} + 2\\text{MnO}_4^- + 8\\text{H}^+ \\rightarrow 5\\text{Fe}^{3+} + 2\\text{Mn}^{2+} + 4\\text{H}_2\\text{O} $",
            },
            {
                "sc": "铜与稀硝酸反应",
                "skeleton": "$ \\text{Cu} + \\text{H}^+ + \\text{NO}_3^- \\rightarrow \\text{Cu}^{2+} + \\text{NO}\\uparrow + \\text{H}_2\\text{O} $",
                "e_lcm": "6",
                "w_e": "3",
                "ok": "$ 3\\text{Cu} + 8\\text{H}^+ + 2\\text{NO}_3^- \\rightarrow 3\\text{Cu}^{2+} + 2\\text{NO}\\uparrow + 4\\text{H}_2\\text{O} $",
                "w1": "$ 2\\text{Cu} + 8\\text{H}^+ + 2\\text{NO}_3^- \\rightarrow 2\\text{Cu}^{2+} + 2\\text{NO}\\uparrow + 4\\text{H}_2\\text{O} $",
                "w2": "$ 3\\text{Cu} + 4\\text{H}^+ + 2\\text{NO}_3^- \\rightarrow 3\\text{Cu}^{2+} + 2\\text{NO}\\uparrow + 2\\text{H}_2\\text{O} $",
                "w3": "$ 3\\text{Cu} + 8\\text{H}^+ + \\text{NO}_3^- \\rightarrow 3\\text{Cu}^{2+} + \\text{NO}\\uparrow + 4\\text{H}_2\\text{O} $",
            },
            {
                "sc": "酸性条件下碘离子与碘酸根离子的归中反应",
                "skeleton": "$ \\text{I}^- + \\text{IO}_3^- + \\text{H}^+ \\rightarrow \\text{I}_2 + \\text{H}_2\\text{O} $",
                "e_lcm": "5",
                "w_e": "6",
                "ok": "$ 5\\text{I}^- + \\text{IO}_3^- + 6\\text{H}^+ \\rightarrow 3\\text{I}_2 + 3\\text{H}_2\\text{O} $",
                "w1": "$ 4\\text{I}^- + \\text{IO}_3^- + 6\\text{H}^+ \\rightarrow 3\\text{I}_2 + 3\\text{H}_2\\text{O} $",
                "w2": "$ 5\\text{I}^- + \\text{IO}_3^- + 3\\text{H}^+ \\rightarrow 3\\text{I}_2 + 2\\text{H}_2\\text{O} $",
                "w3": "$ 5\\text{I}^- + 2\\text{IO}_3^- + 6\\text{H}^+ \\rightarrow 3\\text{I}_2 + 3\\text{H}_2\\text{O} $",
            },
            {
                "sc": "二氧化锰与浓盐酸共热反应",
                "skeleton": "$ \\text{MnO}_2 + \\text{H}^+ + \\text{Cl}^- \\rightarrow \\text{Mn}^{2+} + \\text{Cl}_2\\uparrow + \\text{H}_2\\text{O} $",
                "e_lcm": "2",
                "w_e": "4",
                "ok": "$ \\text{MnO}_2 + 4\\text{H}^+ + 2\\text{Cl}^- \\rightarrow \\text{Mn}^{2+} + \\text{Cl}_2\\uparrow + 2\\text{H}_2\\text{O} $",
                "w1": "$ \\text{MnO}_2 + 4\\text{H}^+ + \\text{Cl}^- \\rightarrow \\text{Mn}^{2+} + \\text{Cl}_2\\uparrow + 2\\text{H}_2\\text{O} $",
                "w2": "$ \\text{MnO}_2 + 2\\text{H}^+ + 2\\text{Cl}^- \\rightarrow \\text{Mn}^{2+} + \\text{Cl}_2\\uparrow + \\text{H}_2\\text{O} $",
                "w3": "$ 2\\text{MnO}_2 + 4\\text{H}^+ + 2\\text{Cl}^- \\rightarrow 2\\text{Mn}^{2+} + \\text{Cl}_2\\uparrow + 2\\text{H}_2\\text{O} $",
            },
            {
                "sc": "酸性重铬酸钾氧化亚铁离子",
                "skeleton": "$ \\text{Fe}^{2+} + \\text{Cr}_2\\text{O}_7^{2-} + \\text{H}^+ \\rightarrow \\text{Fe}^{3+} + \\text{Cr}^{3+} + \\text{H}_2\\text{O} $",
                "e_lcm": "6",
                "w_e": "3",
                "ok": "$ 6\\text{Fe}^{2+} + \\text{Cr}_2\\text{O}_7^{2-} + 14\\text{H}^+ \\rightarrow 6\\text{Fe}^{3+} + 2\\text{Cr}^{3+} + 7\\text{H}_2\\text{O} $",
                "w1": "$ 3\\text{Fe}^{2+} + \\text{Cr}_2\\text{O}_7^{2-} + 14\\text{H}^+ \\rightarrow 3\\text{Fe}^{3+} + 2\\text{Cr}^{3+} + 7\\text{H}_2\\text{O} $",
                "w2": "$ 6\\text{Fe}^{2+} + \\text{Cr}_2\\text{O}_7^{2-} + 7\\text{H}^+ \\rightarrow 6\\text{Fe}^{3+} + 2\\text{Cr}^{3+} + 4\\text{H}_2\\text{O} $",
                "w3": "$ 6\\text{Fe}^{2+} + 2\\text{Cr}_2\\text{O}_7^{2-} + 14\\text{H}^+ \\rightarrow 6\\text{Fe}^{3+} + 4\\text{Cr}^{3+} + 7\\text{H}_2\\text{O} $",
            },
        ]
        spec["variant_pool"] = {"mode": "scenario_cartesian", "scenarios": scenarios}
        spec["stem_zh_template"] = (
            "针对「{sc}」，请使用化合价升降法（最小公倍数）配平如下氧化还原离子方程式：{skeleton}。"
        )
        spec["final_answer_template"] = "{ok}"
        spec["steps"] = [
            mp._step(
                1,
                kid,
                "先分析反应 {skeleton} 中变价元素的化合价变化，求氧化剂与还原剂得失电子的最小公倍数（填整数）。",
                "由化合价升降分析得，得失电子最小公倍数为 $ {e_lcm} $。",
                "化合价升降法配平需使氧化剂得电子总数等于还原剂失电子总数，故先取升降价最小公倍数。",
                "numeric",
                "{e_lcm}",
                "check_redox_electrons",
                [
                    mp._h1("先确定变价元素各自的化合价升高值与降低值，再取最小公倍数。"),
                    mp._h2_choice(
                        "化合价升降法配平的核心守恒条件是什么？",
                        ["氧化剂得电子总数等于还原剂失电子总数", "氧化剂失电子总数等于还原剂得电子总数"],
                        "氧化剂得电子总数等于还原剂失电子总数",
                        "check_redox_electrons",
                    ),
                    mp._h3("得失电子最小公倍数为 $ {e_lcm} $。"),
                ],
                {"{w_e}": "hc_redox_e_not_balanced"},
            ),
            mp._step(
                2,
                kid,
                "依据得失电子最小公倍数 $ {e_lcm} $ 定变价微粒系数，再用电荷守恒与原子守恒写出配平后的总离子方程式。",
                "配平后的完整离子方程式为：{ok}。",
                "变价微粒系数确定后，在酸性介质中用 $\\text{H}^+$ 配平电荷，再用 $\\text{H}_2\\text{O}$ 配平氧和氢原子。",
                "symbolic",
                "{ok}",
                "check_redox_electrons",
                [
                    mp._h1("先定变价微粒化学计量数，再检验左右电荷代数和与 $\\text{H}$、$\\text{O}$ 原子数。"),
                    mp._h2_choice(
                        "定出变价微粒系数后，还必须核验哪两项守恒？",
                        ["电荷守恒与原子守恒", "只核验氧原子即可"],
                        "电荷守恒与原子守恒",
                        "check_redox_electrons",
                    ),
                    mp._h3("配平后的方程式为：{ok}。"),
                ],
                {"{w1}": "hc_redox_e_not_balanced", "{w2}": "hc_atom_not_balanced"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "{ok}", "answer_value": "{ok}", "misconception_code": None},
            {"is_correct": False, "text_zh": "{w1}", "answer_value": "{w1}", "misconception_code": "hc_redox_e_not_balanced"},
            {"is_correct": False, "text_zh": "{w2}", "answer_value": "{w2}", "misconception_code": "hc_atom_not_balanced"},
            {"is_correct": False, "text_zh": "{w3}", "answer_value": "{w3}", "misconception_code": "hc_charge_not_balanced"},
        ]
        spec["unseen_transfer"] = mp._ut_spec(
            kid,
            kp_type="procedure",
            angle="sulfite_permanganate_acid_redox",
            symbolic_proof_mode="sympy_proved",
            stem_zh="请使用化合价升降法配平酸性高锰酸钾氧化亚硫酸根离子的离子方程式：$ \\text{MnO}_4^- + \\text{SO}_3^{2-} + \\text{H}^+ \\rightarrow \\text{Mn}^{2+} + \\text{SO}_4^{2-} + \\text{H}_2\\text{O} $。",
            final_answer="$ 2\\text{MnO}_4^- + 5\\text{SO}_3^{2-} + 6\\text{H}^+ \\rightarrow 2\\text{Mn}^{2+} + 5\\text{SO}_4^{2-} + 3\\text{H}_2\\text{O} $",
            steps=[
                mp._step(
                    1,
                    kid,
                    "求 $\\text{MnO}_4^- \\rightarrow \\text{Mn}^{2+}$ 降价数与 $\\text{SO}_3^{2-} \\rightarrow \\text{SO}_4^{2-}$ 升价数的最小公倍数（填整数）。",
                    "$\\text{Mn}$ 从 $+7$ 降到 $+2$（降 $5$），$\\text{S}$ 从 $+4$ 升到 $+6$（升 $2$），最小公倍数为 $10$。",
                    "先求升价数与降价数的最小公倍数以确定得失电子总数。",
                    "numeric",
                    "10",
                    "check_redox_electrons",
                    [
                        mp._h1("$\\text{Mn}: +7 \\rightarrow +2$，变化 $5$；$\\text{S}: +4 \\rightarrow +6$，变化 $2$。"),
                        mp._h2_choice("5 和 2 的最小公倍数是多少？", ["10", "7", "5"], "10", "check_redox_electrons"),
                        mp._h3("得失电子最小公倍数为 10。"),
                    ],
                    {"5": "hc_redox_e_not_balanced"},
                ),
                mp._step(
                    2,
                    kid,
                    "写出配平后的完整离子方程式。",
                    "配平得：$ 2\\text{MnO}_4^- + 5\\text{SO}_3^{2-} + 6\\text{H}^+ \\rightarrow 2\\text{Mn}^{2+} + 5\\text{SO}_4^{2-} + 3\\text{H}_2\\text{O} $。",
                    "电荷守恒：$2(-1) + 5(-2) + 6(+1) = -6 = 2(+2) + 5(-2)$；氧原子：$8 + 15 = 20 + 3$。",
                    "symbolic",
                    "$ 2\\text{MnO}_4^- + 5\\text{SO}_3^{2-} + 6\\text{H}^+ \\rightarrow 2\\text{Mn}^{2+} + 5\\text{SO}_4^{2-} + 3\\text{H}_2\\text{O} $",
                    "check_redox_electrons",
                    [
                        mp._h1("变价系数为 $2\\text{MnO}_4^-$、$5\\text{SO}_3^{2-}$，再用 $\\text{H}^+$ 和 $\\text{H}_2\\text{O}$ 配平电荷与原子。"),
                        mp._h2_choice("配平后反应物一侧 $\\text{H}^+$ 的化学计量数是多少？", ["6", "3", "12"], "6", "check_redox_electrons"),
                        mp._h3("$ 2\\text{MnO}_4^- + 5\\text{SO}_3^{2-} + 6\\text{H}^+ \\rightarrow 2\\text{Mn}^{2+} + 5\\text{SO}_4^{2-} + 3\\text{H}_2\\text{O} $。"),
                    ],
                    {
                        "$ 2\\text{MnO}_4^- + 5\\text{SO}_3^{2-} + 3\\text{H}^+ \\rightarrow 2\\text{Mn}^{2+} + 5\\text{SO}_4^{2-} + 2\\text{H}_2\\text{O} $": "hc_atom_not_balanced",
                        "$ 2\\text{MnO}_4^- + 5\\text{SO}_3^{2-} + 4\\text{H}^+ \\rightarrow 2\\text{Mn}^{2+} + 5\\text{SO}_4^{2-} + 3\\text{H}_2\\text{O} $": "hc_charge_not_balanced",
                    },
                ),
            ],
        )
        return spec

    if kid == "h_chem.u01.t11.s2":
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "v": [1, 2, 3, 4, 5],
            },
            "constraint": "v > 0",
            "derived": {
                "c": "6 * v",
                "h_coeff": "6 * v",
                "w_coeff": "3 * v",
                "w_c": "6 * v + 1",
                "w_h": "6 * v + 2",
            },
        }
        spec["stem_zh_template"] = (
            "在强酸性介质中，$ {c}\\text{ mol} $ 的 $ \\text{Fe}^{2+} $ 与 $ {v}\\text{ mol} $ 的 $ \\text{ClO}_3^- $ 恰好完全反应生成 $ \\text{Fe}^{3+} $ 和 $ \\text{Cl}^- $，请写出该反应按给定物质的量比例对应的配平总离子方程式。"
        )
        spec["final_answer_template"] = "$ {c}\\text{Fe}^{2+} + {v}\\text{ClO}_3^- + {h_coeff}\\text{H}^+ \\rightarrow {c}\\text{Fe}^{3+} + {v}\\text{Cl}^- + {w_coeff}\\text{H}_2\\text{O} $"
        spec["eedi_choices"] = [
            {
                "is_correct": True,
                "text_zh": "$ {c}\\text{Fe}^{2+} + {v}\\text{ClO}_3^- + {h_coeff}\\text{H}^+ \\rightarrow {c}\\text{Fe}^{3+} + {v}\\text{Cl}^- + {w_coeff}\\text{H}_2\\text{O} $",
                "answer_value": "$ {c}\\text{Fe}^{2+} + {v}\\text{ClO}_3^- + {h_coeff}\\text{H}^+ \\rightarrow {c}\\text{Fe}^{3+} + {v}\\text{Cl}^- + {w_coeff}\\text{H}_2\\text{O} $",
                "misconception_code": None,
            },
            {
                "is_correct": False,
                "text_zh": "$ {c}\\text{Fe}^{2+} + {v}\\text{ClO}_3^- + {h_coeff}\\text{H}^+ \\rightarrow {c}\\text{Fe}^{2+} + {v}\\text{Cl}^- + {w_coeff}\\text{H}_2\\text{O} $",
                "answer_value": "$ {c}\\text{Fe}^{2+} + {v}\\text{ClO}_3^- + {h_coeff}\\text{H}^+ \\rightarrow {c}\\text{Fe}^{2+} + {v}\\text{Cl}^- + {w_coeff}\\text{H}_2\\text{O} $",
                "misconception_code": "hc_oxidant_reductant_swap",
            },
            {
                "is_correct": False,
                "text_zh": "$ {c}\\text{Fe}^{2+} + {v}\\text{ClO}_3^- + {h_coeff}\\text{OH}^- \\rightarrow {c}\\text{Fe}^{3+} + {v}\\text{Cl}^- + {w_coeff}\\text{H}_2\\text{O} $",
                "answer_value": "$ {c}\\text{Fe}^{2+} + {v}\\text{ClO}_3^- + {h_coeff}\\text{OH}^- \\rightarrow {c}\\text{Fe}^{3+} + {v}\\text{Cl}^- + {w_coeff}\\text{H}_2\\text{O} $",
                "misconception_code": "hc_redox_medium_pad_err",
            },
            {
                "is_correct": False,
                "text_zh": "$ {w_c}\\text{Fe}^{2+} + {v}\\text{ClO}_3^- + {w_h}\\text{H}^+ \\rightarrow {w_c}\\text{Fe}^{3+} + {v}\\text{Cl}^- + {w_coeff}\\text{H}_2\\text{O} $",
                "answer_value": "$ {w_c}\\text{Fe}^{2+} + {v}\\text{ClO}_3^- + {w_h}\\text{H}^+ \\rightarrow {w_c}\\text{Fe}^{3+} + {v}\\text{Cl}^- + {w_coeff}\\text{H}_2\\text{O} $",
                "misconception_code": "hc_redox_e_not_balanced",
            },
        ]
        spec["unseen_transfer"] = {
            "angle": "alkaline_medium_transfer",
            "stem_zh": "在强碱性介质中，$ \\text{MnO}_4^- $ 与 $ \\text{SO}_3^{2-} $ 反应生成 $ \\text{MnO}_2\\downarrow $ 和 $ \\text{SO}_4^{2-} $，请写出配平后的总离子方程式。",
            "expected_answer": "$ 2\\text{MnO}_4^- + 3\\text{SO}_3^{2-} + \\text{H}_2\\text{O} \\rightarrow 2\\text{MnO}_2\\downarrow + 3\\text{SO}_4^{2-} + 2\\text{OH}^- $",
            "action_zh": "Mn 从 +7 降为 +4 得 $3e^-$，S 从 +4 升为 +6 失 $2e^-$，电子守恒定 2:3，再用 $\\text{OH}^-$ 与 $\\text{H}_2\\text{O}$ 配平电荷与原子。",
            "why_zh": "碱性介质配平电荷时应补入 $\\text{OH}^-$ 并用 $\\text{H}_2\\text{O}$ 补齐氢氧原子。",
        }
        return spec

    if kid == "h_chem.u02.t04.s1":
        sc4 = spec["variant_pool"]["scenarios"][4]
        sc4["ok"] = "$ 2\\text{Ca(OH)}_2 + 2\\text{Cl}_2 = \\text{Ca(ClO)}_2 + \\text{CaCl}_2 + 2\\text{H}_2\\text{O} $"
        return spec

    if kid == "h_chem.u02.t09.s2":
        vp = spec["variant_pool"]
        vp["constraint"] = "n1 > 0 and n2 > 0 and nu1 > 0 and nu2 > 0 and n1/nu1 != n2/nu2 and nu1 != nu2"
        return spec

    if kid == "h_chem.u03.t02.s2":
        scenarios = spec["variant_pool"]["scenarios"]
        scenarios[3]["ok"] = "$ 5\\text{Fe}^{2+} + \\text{MnO}_4^- + 8\\text{H}^+ = 5\\text{Fe}^{3+} + \\text{Mn}^{2+} + 4\\text{H}_2\\text{O} $"
        scenarios[4] = {
            "sc": "利用铁粉将 $ \\text{FeCl}_3 $ 溶液还原为 $ \\text{FeCl}_2 $ 溶液",
            "ok": "$ 2\\text{Fe}^{3+} + \\text{Fe} = 3\\text{Fe}^{2+} $",
            "w1": "$ \\text{Fe}^{3+} + \\text{Fe} = 2\\text{Fe}^{2+} $",
            "w2": "$ 2\\text{Fe}^{3+} + 2\\text{Fe} = 3\\text{Fe}^{2+} $",
            "w3": "$ \\text{Fe}^{3+} + \\text{Fe}^{2+} = 2\\text{Fe}^{2+} $",
        }
        s1 = spec["steps"][0]
        s1["prompt_zh"] = "在实验操作「{sc}」中，对应 {p} 的正确反应方程式或检验结论是哪一项？"
        s1["action_zh"] = "依据实验现象与守恒规律判得：{ok}。"
        s1["why_zh"] = "铁三角转化与检验需同时满足现象专属性、原子守恒与电荷守恒。"
        return spec

    if kid == "h_chem.u03.t03.s1":
        scenarios = spec["variant_pool"]["scenarios"]
        scenarios[0]["ok"] = "反应离子方程式为 $ 2\\text{Al} + 2\\text{OH}^- + 2\\text{H}_2\\text{O} = 2\\text{AlO}_2^- + 3\\text{H}_2\\uparrow $"
        scenarios[4] = {
            "sc": "向氯化铝溶液中滴加过量氨水制备氢氧化铝沉淀",
            "ok": "反应离子方程式为 $ \\text{Al}^{3+} + 3\\text{NH}_3\\cdot\\text{H}_2\\text{O} = \\text{Al(OH)}_3\\downarrow + 3\\text{NH}_4^+ $",
            "w1": "反应离子方程式为 $ \\text{Al(OH)}_3 + \\text{NH}_3\\cdot\\text{H}_2\\text{O} = \\text{AlO}_2^- + \\text{NH}_4^+ + 2\\text{H}_2\\text{O} $",
            "w2": "反应离子方程式为 $ \\text{Al}^{3+} + 3\\text{OH}^- = \\text{Al(OH)}_3\\downarrow $",
            "w3": "反应离子方程式为 $ \\text{Al}^{3+} + 4\\text{NH}_3\\cdot\\text{H}_2\\text{O} = \\text{AlO}_2^- + 4\\text{NH}_4^+ + 2\\text{H}_2\\text{O} $",
        }
        spec["variant_pool"]["params"]["p"][4] = "氯化铝与氨水反应"
        return spec

    if kid == "h_chem.u03.t04.s2":
        spec["final_answer_template"] = "$ 2\\text{Al} + \\text{Fe}_2\\text{O}_3 \\rightarrow 2\\text{Fe} + \\text{Al}_2\\text{O}_3 $"
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["answer_type"] = "choice"
        s1["prompt_zh"] = "选出铝热反应正确的反应物与生成物骨架（未配平）。"
        s1["action_zh"] = "铝与氧化铁在高温下发生置换反应生成铁与氧化铝：$ \\text{Al} + \\text{Fe}_2\\text{O}_3 \\rightarrow \\text{Fe} + \\text{Al}_2\\text{O}_3 $。"
        s1["expected_answer"] = "A"
        s1["options"] = {
            "A": "$ \\text{Al} + \\text{Fe}_2\\text{O}_3 \\rightarrow \\text{Fe} + \\text{Al}_2\\text{O}_3 $",
            "B": "$ \\text{Al} + \\text{Fe}_2\\text{O}_3 \\rightarrow \\text{FeO} + \\text{Al}_2\\text{O}_3 $",
            "C": "$ \\text{Al} + \\text{Fe}_2\\text{O}_3 \\rightarrow \\text{Fe}_3\\text{O}_4 + \\text{Al}_2\\text{O}_3 $",
        }
        s1["distractor_misconceptions"] = {
            "B": "hc_oxide_class_cross_err",
            "C": "hc_atom_not_balanced",
        }
        s1["hints"][1]["text_zh"] = "配平铝热反应方程式后，氧化铁 $\\text{Fe}_2\\text{O}_3$ 的最简整数化学计量数是多少？"
        s1["hints"][1]["sub_expected"] = "1"
        s1["hints"][1]["sub_options"] = ["1", "2", "3"]
        s2["action_zh"] = "$ 2\\text{Al} + \\text{Fe}_2\\text{O}_3 \\rightarrow 2\\text{Fe} + \\text{Al}_2\\text{O}_3 $"
        s2["expected_answer"] = "$ 2\\text{Al} + \\text{Fe}_2\\text{O}_3 \\rightarrow 2\\text{Fe} + \\text{Al}_2\\text{O}_3 $"
        s2["distractor_misconceptions"] = {
            "$ 2\\text{Al} + 3\\text{Fe}_2\\text{O}_3 \\rightarrow 4\\text{Fe} + \\text{Al}_2\\text{O}_3 $": "hc_redox_e_not_balanced"
        }
        s2["hints"][2]["text_zh"] = "配平后的方程式为 $ 2\\text{Al} + \\text{Fe}_2\\text{O}_3 \\rightarrow 2\\text{Fe} + \\text{Al}_2\\text{O}_3 $。"
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ 2\\text{Al} + \\text{Fe}_2\\text{O}_3 \\rightarrow 2\\text{Fe} + \\text{Al}_2\\text{O}_3 $", "answer_value": "A", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ 2\\text{Al} + 3\\text{Fe}_2\\text{O}_3 \\rightarrow 4\\text{Fe} + \\text{Al}_2\\text{O}_3 $", "answer_value": "B", "misconception_code": "hc_atom_not_balanced"},
            {"is_correct": False, "text_zh": "$ \\text{Al} + \\text{Fe}_2\\text{O}_3 \\rightarrow 2\\text{Fe} + \\text{Al}_2\\text{O}_3 $", "answer_value": "C", "misconception_code": "hc_redox_e_not_balanced"},
            {"is_correct": False, "text_zh": "$ 2\\text{Al} + \\text{Fe}_2\\text{O}_3 \\rightarrow \\text{Fe} + \\text{Al}_2\\text{O}_3 $", "answer_value": "D", "misconception_code": "hc_oxide_class_cross_err"},
        ]
        spec["unseen_transfer"]["stem_zh"] = "在铝热反应配平最简方程式中，若 $ \\text{Fe}_2\\text{O}_3 $ 的系数为 $ 1 $，则 $ \\text{Al} $ 的系数是多少？"
        return spec

    if kid == "h_chem.u03.t04.s3":
        spec["variant_pool"]["derived"] = {
            "cu_mol": "min(a, b)",
            "w1": "max(a, b)",
            "w2": "a + b",
            "w3": "min(a, b) + 1",
        }
        spec["final_answer_template"] = "{cu_mol} mol"
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["answer_type"] = "choice"
        s1["prompt_zh"] = "写出反应方程式并判断 $ \\text{CuO} $ 与 $ \\text{H}_2 $ 的化学计量数比。"
        s1["expected_answer"] = "A"
        s1["options"] = {"A": "1:1", "B": "2:1", "C": "1:2"}
        s1["distractor_misconceptions"] = {"B": "hc_atom_not_balanced", "C": "hc_oxide_class_cross_err"}
        s2["action_zh"] = "化学计量数比为 $1:1$，限量反应物物质的量为 $\\min({a}, {b}) = {cu_mol}\\text{ mol}$，故生成 $ \\text{Cu} $ 为 $ {cu_mol}\\text{ mol} $。"
        s2["why_zh"] = "反应后生成 $ \\text{Cu} $ 的物质的量由限量反应物决定。"
        s2["expected_answer"] = "{cu_mol}"
        s2["distractor_misconceptions"] = {"{w1}": "hc_limiting_reagent_miss"}
        s2["hints"][1]["sub_expected"] = "$ {cu_mol}\\text{ mol} $"
        s2["hints"][1]["sub_options"] = ["$ {cu_mol}\\text{ mol} $", "$ {w1}\\text{ mol} $"]
        s2["hints"][2]["text_zh"] = "反应后生成的 $ \\text{Cu} $ 的物质的量为 $ {cu_mol}\\text{ mol} $。"
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {cu_mol}\\text{ mol} $", "answer_value": "{cu_mol} mol", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1}\\text{ mol} $", "answer_value": "{w1} mol", "misconception_code": "hc_atom_not_balanced"},
            {"is_correct": False, "text_zh": "$ {w2}\\text{ mol} $", "answer_value": "{w2} mol", "misconception_code": "hc_oxide_class_cross_err"},
            {"is_correct": False, "text_zh": "$ {w3}\\text{ mol} $", "answer_value": "{w3} mol", "misconception_code": "hc_feoh2_prep_ox_err"},
        ]
        return spec

    if kid == "h_chem.u04.t07.s3":
        sc3 = spec["variant_pool"]["scenarios"][3]
        sc3["ok"] = "阳极 $2\\text{Cl}^- - 2e^- = \\text{Cl}_2\\uparrow$，阴极 $2\\text{H}_2\\text{O} + 2e^- = \\text{H}_2\\uparrow + 2\\text{OH}^-$"
        return spec

    if kid == "h_chem.u05.t10.s2":
        spec["variant_pool"]["derived"] = {
            "n": "2 * min(a, b)",
            "w1": "2 * max(a, b)",
            "w2": "min(a, b)",
            "w3": "a + b",
        }
        spec["variant_pool"]["constraint"] = "a > 0 and b > 0 and a != b"
        spec["stem_zh_template"] = (
            "海水提溴过程涉及氧化还原反应 $ \\text{Br}_2 + \\text{SO}_2 + 2\\text{H}_2\\text{O} \\rightarrow 2\\text{HBr} + \\text{H}_2\\text{SO}_4 $，"
            "请分步计算 $ {a}\\text{ mol} $ $ \\text{Br}_2 $ 与 $ {b}\\text{ mol} $ $ \\text{SO}_2 $ 充分反应生成 $ \\text{HBr} $ 的物质的量（单位：$ \\text{mol} $）。"
        )
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["answer_type"] = "choice"
        s1["action_zh"] = "根据配平方程式，$ \\text{Br}_2 $ 与 $ \\text{SO}_2 $ 的化学计量数比为 $1:1$。"
        s1["expected_answer"] = "A"
        s1["options"] = {"A": "1:1", "B": "1:2", "C": "2:1"}
        s1["distractor_misconceptions"] = {"B": "hc_redox_e_not_balanced", "C": "hc_so2_bleach_vs_redox"}
        s1["hints"][0]["text_zh"] = "根据配平方程式 $ \\text{Br}_2 + \\text{SO}_2 + 2\\text{H}_2\\text{O} \\rightarrow 2\\text{HBr} + \\text{H}_2\\text{SO}_4 $ 确定化学计量数比。"
        s1["hints"][1]["sub_expected"] = "1:1"
        s1["hints"][1]["sub_options"] = ["1:1", "1:2", "2:1"]
        s1["hints"][2]["text_zh"] = "化学计量数比为 1:1。"
        s2["action_zh"] = "由限量反应物 $\\min({a}, {b})$ 乘以 2，得生成 $ \\text{HBr} $ 物质的量为 $ {n}\\text{ mol} $。"
        s2["why_zh"] = "1 mol 限量反应物（$\\text{Br}_2$ 或 $\\text{SO}_2$）生成 2 mol $\\text{HBr}$。"
        s2["hints"][0]["text_zh"] = "先确定限量反应物，再按 1:2 比例计算 $\\text{HBr}$ 的物质的量。"
        s2["hints"][1]["text_zh"] = "1 mol 限量反应物生成多少 mol $ \\text{HBr} $？"
        s2["hints"][1]["sub_expected"] = "2"
        s2["hints"][1]["sub_options"] = ["2", "1", "4"]
        return spec

    if kid == "h_chem.u05.t12.s3":
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "m": [2, 3, 4, 5, 6],
                "n": [3, 4, 5, 6, 7],
            },
            "constraint": "n > m",
            "derived": {
                "c2h4_mass": "28 * m",
                "h2_mass": "2 * m",
                "m_prod": "30 * m",
                "w_excess": "28 * m + 2 * n",
                "w_half": "15 * m",
                "w_ratio": "round(30 * m / (28 * m + 2 * n) * 100, 1)",
            },
        }
        spec["stem_zh_template"] = (
            "在绿色化学中，将 $ {m}\\text{ mol} $ 的 $ \\text{C}_2\\text{H}_4 $ 与 $ {n}\\text{ mol} $（过量）的 $ \\text{H}_2 $ 在催化剂作用下加成生成 $ \\text{C}_2\\text{H}_6 $（$ M(\\text{C}_2\\text{H}_4)=28\\text{ g/mol} $，$ M(\\text{H}_2)=2\\text{ g/mol} $，$ M(\\text{C}_2\\text{H}_6)=30\\text{ g/mol} $），"
            "请分步计算生成 $ \\text{C}_2\\text{H}_6 $ 的理论质量及该加成反应的原子利用率（$ \\% $）。"
        )
        spec["final_answer_template"] = "100 %"
        spec["steps"] = [
            mp._step(
                1,
                kid,
                "计算反应生成的 $ \\text{C}_2\\text{H}_6 $ 的理论质量（单位：$ \\text{g} $，填数值）。",
                "按限量反应物 $ {m}\\text{ mol} $ $ \\text{C}_2\\text{H}_4 $ 计算，$ m(\\text{C}_2\\text{H}_6) = {m} \\times 30 = {m_prod}\\text{ g} $（消耗氢气 $ {h2_mass}\\text{ g} $）。",
                "乙烯限量，生成乙烷物质的量等于乙烯物质的量。",
                "numeric",
                "{m_prod}",
                "check_limiting_reagent",
                [
                    mp._h1("反应按 1:1 进行，应先判定限量反应物。"),
                    mp._h2_choice("$ \\text{C}_2\\text{H}_4 $ 的摩尔质量是多少？", ["28 g/mol", "30 g/mol", "26 g/mol"], "28 g/mol", "check_limiting_reagent"),
                    mp._h3("生成 $ \\text{C}_2\\text{H}_6 $ 的理论质量为 $ {m_prod}\\text{ g} $。"),
                ],
                {"{w_excess}": "hc_limiting_reagent_miss", "{w_half}": "hc_molar_mass_na_unit"},
            ),
            mp._step(
                2,
                kid,
                "计算该加成反应 $ \\text{C}_2\\text{H}_4 + \\text{H}_2 \\rightarrow \\text{C}_2\\text{H}_6 $ 的原子利用率（单位：$ \\% $，填数值）。",
                "化合/加成反应只有目标产物 $ \\text{C}_2\\text{H}_6 $，无副产物，原子利用率为 $ \\frac{30}{28+2}\\times 100\\% = 100\\% $。",
                "原子利用率取决于化学方程式中目标产物质量与全部反应物化学计量总质量之比，与过量投料无关。",
                "numeric",
                "100",
                "check_limiting_reagent",
                [
                    mp._h1("原子利用率按反应方程式计量计算，不是实际产率，也不因某一反应物过量而下降。"),
                    mp._h2_choice("加成反应无其他副产物生成时，原子利用率是多少？", ["100%", "50%", "80%"], "100%", "check_limiting_reagent"),
                    mp._h3("原子利用率为 100 %。"),
                ],
                {"{w_ratio}": "hc_atom_economy_yield_mix"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "100 %", "answer_value": "100 %", "misconception_code": None},
            {"is_correct": False, "text_zh": "{w_ratio} %", "answer_value": "{w_ratio} %", "misconception_code": "hc_atom_economy_yield_mix"},
            {"is_correct": False, "text_zh": "80 %", "answer_value": "80 %", "misconception_code": "hc_molar_mass_na_unit"},
            {"is_correct": False, "text_zh": "50 %", "answer_value": "50 %", "misconception_code": "hc_limiting_reagent_miss"},
        ]
        spec["unseen_transfer"] = {
            "angle": "yield_vs_atom_economy",
            "stem_zh": "若 $ \\text{C}_2\\text{H}_4 $ 与 $ \\text{H}_2 $ 加成反应生成 $ \\text{C}_2\\text{H}_6 $ 的产率为 $ 80\\% $，则该反应的原子利用率是多少（填百分数）？",
            "expected_answer": "100 %",
            "action_zh": "原子利用率是绿色化学的理想转化指标，加成反应原子利用率恒为 100 %，不受 80 % 实际产率影响。",
            "why_zh": "产率反映反应转化程度，原子利用率反映原料原子进入目标产物的比例。",
        }
        return spec

    if kid == "h_chem.u06.t01.s2":
        # Use authentic thermochemical equations with real species and matching dH in kJ/mol
        scenarios = [
            {
                "sc": "碳完全燃烧",
                "eq1": "$ \\text{C}(s) + \\text{O}_2(g) \\rightarrow \\text{CO}_2(g) $",
                "base_dh": -393.5,
                "k": 2,
                "dh": -787.0,
                "w1": -393.5,
                "w2": 787.0,
                "no_state": "$ 2\\text{C} + 2\\text{O}_2 \\rightarrow 2\\text{CO}_2 $",
                "full_eq": "$ 2\\text{C}(s) + 2\\text{O}_2(g) \\rightarrow 2\\text{CO}_2(g) $",
            },
            {
                "sc": "一氧化碳燃烧",
                "eq1": "$ 2\\text{CO}(g) + \\text{O}_2(g) \\rightarrow 2\\text{CO}_2(g) $",
                "base_dh": -566.0,
                "k": 2,
                "dh": -1132.0,
                "w1": -566.0,
                "w2": 1132.0,
                "no_state": "$ 4\\text{CO} + 2\\text{O}_2 \\rightarrow 4\\text{CO}_2 $",
                "full_eq": "$ 4\\text{CO}(g) + 2\\text{O}_2(g) \\rightarrow 4\\text{CO}_2(g) $",
            },
            {
                "sc": "氢气燃烧生成液态水",
                "eq1": "$ 2\\text{H}_2(g) + \\text{O}_2(g) \\rightarrow 2\\text{H}_2\\text{O}(l) $",
                "base_dh": -571.6,
                "k": 2,
                "dh": -1143.2,
                "w1": -571.6,
                "w2": 1143.2,
                "no_state": "$ 4\\text{H}_2 + 2\\text{O}_2 \\rightarrow 4\\text{H}_2\\text{O} $",
                "full_eq": "$ 4\\text{H}_2(g) + 2\\text{O}_2(g) \\rightarrow 4\\text{H}_2\\text{O}(l) $",
            },
            {
                "sc": "碳完全燃烧（计量数扩大 3 倍）",
                "eq1": "$ \\text{C}(s) + \\text{O}_2(g) \\rightarrow \\text{CO}_2(g) $",
                "base_dh": -393.5,
                "k": 3,
                "dh": -1180.5,
                "w1": -393.5,
                "w2": 1180.5,
                "no_state": "$ 3\\text{C} + 3\\text{O}_2 \\rightarrow 3\\text{CO}_2 $",
                "full_eq": "$ 3\\text{C}(s) + 3\\text{O}_2(g) \\rightarrow 3\\text{CO}_2(g) $",
            },
        ]
        spec["variant_pool"] = {
            "mode": "scenario_cartesian",
            "scenarios": scenarios,
        }
        spec["stem_zh_template"] = (
            "在 $25^\\circ\\text{C}$、$101\\text{ kPa}$ 下，已知基准反应（{sc}）：{eq1}，$ \\Delta H = {w1}\\text{ kJ/mol} $。"
            "若将反应计量数扩大为原来的 $ {k} $ 倍，请规范书写对应的热化学方程式（含聚集状态、$\\Delta H$ 符号及 $\\text{kJ/mol}$ 单位）。"
        )
        spec["final_answer_template"] = "{full_eq}，$ \\Delta H = {dh}\\text{ kJ/mol} $"
        spec["steps"] = [
            mp._step(
                1,
                kid,
                "写出扩大 $ {k} $ 倍且标明所有物质聚集状态的反应方程式。",
                "化学计量数扩大 $ {k} $ 倍并标注聚集状态：{full_eq}。",
                "热化学方程式必须逐一标明各物质的聚集状态 $(s)/(l)/(g)/(aq)$。",
                "symbolic",
                "{full_eq}",
                "check_thermochem_hess",
                [
                    mp._h1("聚集状态符号 $(s)/(l)/(g)/(aq)$ 不可遗漏。"),
                    mp._h2_choice("热化学方程式是否必须标明物质的聚集状态？", ["必须标明", "可省略"], "必须标明", "check_thermochem_hess"),
                    mp._h3("标明聚集状态的方程式为：{full_eq}。"),
                ],
                {"{no_state}": "hc_thermochem_state_coef"},
            ),
            mp._step(
                2,
                kid,
                "计算计量数扩大 $ {k} $ 倍后 $ \\Delta H $ 的数值（单位：$ \\text{kJ/mol} $，保留符号，填数值）。",
                "$ \\Delta H = {k} \\times ({w1}) = {dh}\\text{ kJ/mol} $。",
                "$\\Delta H$ 数值与化学计量数严格成正比，放热反应带“$-$”号。",
                "numeric",
                "{dh}",
                "check_thermochem_hess",
                [
                    mp._h1("计量数扩大 $k$ 倍，$\\Delta H$ 同步扩大 $k$ 倍，单位为 $\\text{kJ/mol}$。"),
                    mp._h2_choice("当化学计量数扩大为原来的 $k$ 倍时，$\\Delta H$ 应如何变化？", ["扩大为原来的 k 倍", "保持不变"], "扩大为原来的 k 倍", "check_thermochem_hess"),
                    mp._h3("$ \\Delta H = {dh}\\text{ kJ/mol} $。"),
                ],
                {"{w1}": "hc_thermochem_state_coef", "{w2}": "hc_hess_law_rev_sign"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "{full_eq}，$ \\Delta H = {dh}\\text{ kJ/mol} $", "answer_value": "{full_eq}，$ \\Delta H = {dh}\\text{ kJ/mol} $", "misconception_code": None},
            {"is_correct": False, "text_zh": "{no_state}，$ \\Delta H = {dh}\\text{ kJ/mol} $", "answer_value": "{no_state}，$ \\Delta H = {dh}\\text{ kJ/mol} $", "misconception_code": "hc_thermochem_state_coef"},
            {"is_correct": False, "text_zh": "{full_eq}，$ \\Delta H = {w1}\\text{ kJ/mol} $", "answer_value": "{full_eq}，$ \\Delta H = {w1}\\text{ kJ/mol} $", "misconception_code": "hc_atom_not_balanced"},
            {"is_correct": False, "text_zh": "{full_eq}，$ \\Delta H = {w2}\\text{ kJ/mol} $", "answer_value": "{full_eq}，$ \\Delta H = {w2}\\text{ kJ/mol} $", "misconception_code": "hc_hess_law_rev_sign"},
        ]
        spec["unseen_transfer"] = {
            "angle": "reverse_thermochem_transfer",
            "stem_zh": "已知 $ \\text{CH}_4(g) + 2\\text{O}_2(g) \\rightarrow \\text{CO}_2(g) + 2\\text{H}_2\\text{O}(l) $ 的 $ \\Delta H = -890\\text{ kJ/mol} $，写出 $ 2\\text{ mol} $ 甲烷完全燃烧生成液态水的热化学方程式。",
            "expected_answer": "$ 2\\text{CH}_4(g) + 4\\text{O}_2(g) \\rightarrow 2\\text{CO}_2(g) + 4\\text{H}_2\\text{O}(l) $，$ \\Delta H = -1780\\text{ kJ/mol} $",
            "action_zh": "计量数扩大为 2 倍，$\\Delta H$ 同步变为 $-1780\\text{ kJ/mol}$，保留各物质聚集状态。",
            "why_zh": "热化学方程式需同时满足聚集状态标注、$\\Delta H$ 符号与计量数比例一致。",
        }
        return spec

    if kid == "h_chem.u06.t02.s2":
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "a": [-100, -150, 120, 180],
                "b": [80, -80, 160, -160],
                "c": [-50, 50, -90, 90],
            },
            "constraint": "(2*a + c) != 0 and (2*a + c) != (a + c) and (2*a + c) != (2*a - c) and (2*a + c) != (-2*a - c)",
            "derived": {
                "dh": "2*a + c",
                "neg_a": "-a",
                "w1": "a + c",
                "w2": "2*a - c",
                "w3": "-2*a - c",
                "neg_2c": "-2*c",
            },
        }
        spec["stem_zh_template"] = (
            "已知反应 ① $ A(g) + B(g) \\rightarrow C(g) $，$ \\Delta H_1 = {a}\\text{ kJ/mol} $；"
            "反应 ② $ C(g) \\rightarrow D(g) $，$ \\Delta H_2 = {b}\\text{ kJ/mol} $；"
            "反应 ③ $ 2C(g) \\rightarrow E(g) $，$ \\Delta H_3 = {c}\\text{ kJ/mol} $。"
            "请利用盖斯定律，求目标反应 $ 2A(g) + 2B(g) \\rightarrow E(g) $ 的 $ \\Delta H $（单位：$ \\text{kJ/mol} $）。"
        )
        spec["final_answer_template"] = "{dh} kJ/mol"
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["answer_type"] = "choice"
        s1["prompt_zh"] = "目标反应 $ 2A(g) + 2B(g) \\rightarrow E(g) $ 可由已知反应如何线性组合得到？"
        s1["action_zh"] = "将反应 ① 乘以 2 再与反应 ③ 相加，即 $ \\Delta H = 2\\Delta H_1 + \\Delta H_3 $。"
        s1["why_zh"] = "消去中间产物 $ C(g) $ 即可得到目标反应。"
        s1["expected_answer"] = "A"
        s1["options"] = {
            "A": "$ 2\\Delta H_1 + \\Delta H_3 $",
            "B": "$ \\Delta H_1 + \\Delta H_3 $",
            "C": "$ 2\\Delta H_1 - \\Delta H_3 $",
        }
        s1["distractor_misconceptions"] = {
            "B": "hc_thermochem_state_coef",
            "C": "hc_hess_law_rev_sign",
        }
        s1["hints"][2]["text_zh"] = "将反应 $ A(g)+B(g) \\rightarrow C(g) $ 反写时，$ \\Delta H $ 变号为 $ {neg_a}\\text{ kJ/mol} $。"
        s2["action_zh"] = "$ \\Delta H = 2\\times({a}) + ({c}) = {dh}\\text{ kJ/mol} $。"
        s2["why_zh"] = "将 $ \\Delta H_1 $ 乘 2 再加上 $ \\Delta H_3 $。"
        s2["expected_answer"] = "{dh}"
        s2["distractor_misconceptions"] = {"{w1}": "hc_thermochem_state_coef", "{w2}": "hc_hess_law_rev_sign"}
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {dh}\\text{ kJ/mol} $", "answer_value": "{dh} kJ/mol", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1}\\text{ kJ/mol} $", "answer_value": "{w1} kJ/mol", "misconception_code": "hc_thermochem_state_coef"},
            {"is_correct": False, "text_zh": "$ {w2}\\text{ kJ/mol} $", "answer_value": "{w2} kJ/mol", "misconception_code": "hc_hess_law_rev_sign"},
            {"is_correct": False, "text_zh": "$ {w3}\\text{ kJ/mol} $", "answer_value": "{w3} kJ/mol", "misconception_code": "hc_bond_energy_sign_swap"},
        ]
        spec["unseen_transfer"] = {
            "angle": "reverse_or_boundary_transfer",
            "stem_zh": "若反应 $ A(g) + B(g) \\rightarrow 2C(g) $ 的 $ \\Delta H = {c}\\text{ kJ/mol} $，则反应 $ 4C(g) \\rightarrow 2A(g) + 2B(g) $ 的 $ \\Delta H $ 为多少？",
            "expected_answer": "{neg_2c} kJ/mol",
            "action_zh": "反应反写且系数翻倍，$ \\Delta H = -2\\times({c}) = {neg_2c}\\text{ kJ/mol} $。",
            "why_zh": "反应反写时 $\\Delta H$ 变号，系数乘 2 时 $\\Delta H$ 也乘 2。",
        }
        return spec

    if kid == "h_chem.u06.t03.s2":
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "a": [1, 2, 3],
                "b": [2, 3, 4],
                "c": [2, 3, 5],
                "d": [1, 4, 5],
            },
            "constraint": "a != b and c != d and a != c",
            "derived": {
                "w1_a": "a + 1",
                "w2_c": "c + 1",
            },
        }
        spec["stem_zh_template"] = (
            "对于可逆反应 $ x\\text{A}(g) + y\\text{B}(g) \\rightleftharpoons z\\text{C}(g) + w\\text{D}(g) $，"
            "同一时间段内测得各物质的平均反应速率分别为 $ v(\\text{A}) = {a}\\text{ mol/(L}\\cdot\\text{s)} $、"
            "$ v(\\text{B}) = {b}\\text{ mol/(L}\\cdot\\text{s)} $、"
            "$ v(\\text{C}) = {c}\\text{ mol/(L}\\cdot\\text{s)} $、"
            "$ v(\\text{D}) = {d}\\text{ mol/(L}\\cdot\\text{s)} $。"
            "请分步求出化学计量数之比 $ x:y:z:w $。"
        )
        spec["final_answer_template"] = "{a}:{b}:{c}:{d}"
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["answer_type"] = "choice"
        s1["action_zh"] = "$ x:y = v(\\text{A}):v(\\text{B}) = {a}:{b} $。"
        s1["expected_answer"] = "A"
        s1["options"] = {"A": "{a}:{b}", "B": "{b}:{a}", "C": "{w1_a}:{b}"}
        s1["distractor_misconceptions"] = {"B": "hc_rate_stoich_var_err", "C": "hc_atom_not_balanced"}
        s1["hints"][1]["text_zh"] = "同一化学反应中 $ v(\\text{A}):v(\\text{B}) $ 等于 $ x:y $ 还是 $ y:x $？"
        s1["hints"][1]["sub_expected"] = "x:y"
        s1["hints"][1]["sub_options"] = ["x:y", "y:x"]
        s1["hints"][2]["text_zh"] = "计算得 $ x:y = {a}:{b} $。"

        s2["answer_type"] = "choice"
        s2["action_zh"] = "$ z:w = v(\\text{C}):v(\\text{D}) = {c}:{d} $。"
        s2["expected_answer"] = "A"
        s2["options"] = {"A": "{c}:{d}", "B": "{d}:{c}", "C": "{w2_c}:{d}"}
        s2["distractor_misconceptions"] = {"B": "hc_rate_stoich_var_err", "C": "hc_thermochem_state_coef"}
        s2["hints"][1]["text_zh"] = "同一化学反应中 $ v(\\text{C}):v(\\text{D}) $ 等于 $ z:w $ 还是 $ w:z $？"
        s2["hints"][1]["sub_expected"] = "z:w"
        s2["hints"][1]["sub_options"] = ["z:w", "w:z"]
        s2["hints"][2]["text_zh"] = "计算得 $ z:w = {c}:{d} $。"

        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {a}:{b}:{c}:{d} $", "answer_value": "{a}:{b}:{c}:{d}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {b}:{a}:{c}:{d} $", "answer_value": "{b}:{a}:{c}:{d}", "misconception_code": "hc_rate_stoich_var_err"},
            {"is_correct": False, "text_zh": "$ {w1_a}:{b}:{c}:{d} $", "answer_value": "{w1_a}:{b}:{c}:{d}", "misconception_code": "hc_atom_not_balanced"},
            {"is_correct": False, "text_zh": "$ {a}:{b}:{w2_c}:{d} $", "answer_value": "{a}:{b}:{w2_c}:{d}", "misconception_code": "hc_thermochem_state_coef"},
        ]
        return spec

    if kid == "h_chem.u06.t10.s1":
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "n0": [4, 5, 6],
                "n_delta": [1, 2, 3],
                "p0": [100, 200, 300, 400],
            },
            "constraint": "n0 > n_delta",
            "derived": {
                "n": "n0 + n_delta",
                "p": "round(p0 * (n0 + n_delta) / n0, 2)",
                "w1": "round(p0 * (n0 + n_delta + 1) / n0, 2)",
                "w2": "round(p0 * n_delta / n0, 2)",
                "w3": "round(p0 * (n0 + n_delta) / (n0 + 1), 2)",
            },
        }
        spec["stem_zh_template"] = (
            "在恒温恒容密闭容器中，初始充入总物质的量为 $ {n0}\\text{ mol} $ 的气体（含反应物及惰性气体），初始总压为 $ {p0}\\text{ kPa} $。"
            "发生气相反应后，气体总物质的量增加了 $ {n_delta}\\text{ mol} $。请计算平衡时的总物质的量 $ n_\\text{平} $ 与平衡总压 $ p_\\text{平} $（单位：$ \\text{kPa} $）。"
        )
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["action_zh"] = "$ n_\\text{平} = {n0} + {n_delta} = {n}\\text{ mol} $。"
        s1["distractor_misconceptions"] = {"{w2}": "hc_rate_inert_gas_err"}
        s1["hints"][1]["text_zh"] = "平衡总物质的量 $ n_\\text{平} $ 等于初始总物质的量加上物质的量变化量吗？"
        s1["hints"][1]["sub_expected"] = "是"
        s1["hints"][1]["sub_options"] = ["是", "否"]
        s2["action_zh"] = "$ p_\\text{平} = {p0} \\times \\frac{{n}}{{n0}} = {p}\\text{ kPa} $。"
        return spec

    if kid == "h_chem.u07.t01.s3":
        # Rename c -> c0, derived c -> ch; clean exact decimals via chosen Ka & c0
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "c0": [0.1, 0.4, 0.9],
                "v": [2, 5, 10],
                "k_base": [1, 4, 9],
            },
            "constraint": "c0 > 0 and v > 0 and k_base > 0",
            "derived": {
                "ch_str": "round(sqrt((k_base * 1e-5) * (c0 / v)), 6)",
                "nh_str": "round(sqrt((k_base * 1e-5) * (c0 / v)) * v, 6)",
                "alpha": "round(sqrt((k_base * 1e-5) / (c0 / v)) * 100, 3)",
                "ratio": "round(sqrt((k_base * 1e-5) / (c0 / v)), 5)",
                "w1": "round(sqrt((k_base * 1e-5) / (c0 / v)) * 10, 3)",
                "w2": "round(sqrt((k_base * 1e-5) / (c0 / v)) * 1000, 3)",
                "w_nh1": "round(sqrt((k_base * 1e-5) * (c0 / v)) * v * 10, 5)",
                "w_nh2": "round(sqrt((k_base * 1e-5) * (c0 / v)), 6)",
                "w3": "round(sqrt((k_base * 1e-5) * (c0 / v)) * 10, 5)",
            },
        }
        spec["stem_zh_template"] = (
            "取 $ 1\\text{ L} $ 浓度为 $ {c0}\\text{ mol/L} $ 的弱酸 $ \\text{HA} $ 溶液（$ K_a = {k_base} \\times 10^{-5} $），"
            "加水稀释至 $ {v}\\text{ L} $（忽略电离对平衡浓度 $ c(\\text{HA}) $ 的微小影响），"
            "请分步计算稀释后的电离度 $ \\alpha $（$ \\% $）及氢离子物质的量 $ n(\\text{H}^+) $（单位：$ \\text{mol} $）。"
        )
        spec["final_answer_template"] = "$ \\alpha = {alpha}\\%, n(\\text{H}^+) = {nh_str}\\text{ mol}, c(\\text{H}^+) = {ch_str}\\text{ mol/L} $"
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["action_zh"] = "稀释后浓度 $ c = {c0}/{v} $，由 $ \\alpha \\approx \\sqrt{K_a / c} $ 得 $ \\alpha = {alpha}\\% $。"
        s1["why_zh"] = "弱酸稀释后电离度近似公式为 $\\alpha = \\sqrt{K_a / c}$。"
        s1["hints"][1]["text_zh"] = "一元弱酸在 $c \\gg c(\\text{H}^+)$ 时，电离度 $\\alpha$ 与 $K_a$、$c$ 的近似关系是什么？"
        s1["hints"][1]["sub_expected"] = "$ \\alpha \\approx \\sqrt{K_a / c} $"
        s1["hints"][1]["sub_options"] = [
            "$ \\alpha \\approx \\sqrt{K_a / c} $",
            "$ \\alpha \\approx K_a \\cdot c $",
            "$ \\alpha \\approx K_a / c $",
        ]
        s2["action_zh"] = "$ c(\\text{H}^+) = \\sqrt{K_a \\cdot c} = {ch_str}\\text{ mol/L} $，故 $ n(\\text{H}^+) = c(\\text{H}^+) \\cdot {v} = {nh_str}\\text{ mol} $。"
        s2["expected_answer"] = "{nh_str}"
        s2["distractor_misconceptions"] = {
            "{w_nh1}": "hc_lechatelier_temp_dir",
            "{w_nh2}": "hc_weak_electrolyte_split",
        }
        s2["hints"][1]["text_zh"] = "由 $c(\\text{H}^+)$ 计算 $n(\\text{H}^+)$ 需再乘以什么？"
        s2["hints"][1]["sub_expected"] = "稀释后溶液总体积 V"
        s2["hints"][1]["sub_options"] = ["稀释后溶液总体积 V", "初始浓度 c0", "电离常数 Ka"]
        s2["hints"][2]["text_zh"] = "计算得 $ n(\\text{H}^+) = {nh_str}\\text{ mol} $。"
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ \\alpha = {alpha}\\%, n(\\text{H}^+) = {nh_str}\\text{ mol}, c(\\text{H}^+) = {ch_str}\\text{ mol/L} $", "answer_value": "{alpha}% {nh_str}mol {ch_str}mol/L", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ \\alpha = {w1}\\%, n(\\text{H}^+) = {w_nh1}\\text{ mol}, c(\\text{H}^+) = {w3}\\text{ mol/L} $", "answer_value": "{w1}% {w_nh1}mol {w3}mol/L", "misconception_code": "hc_weak_elec_dilute_ka"},
            {"is_correct": False, "text_zh": "$ \\alpha = {w2}\\%, n(\\text{H}^+) = {w_nh2}\\text{ mol}, c(\\text{H}^+) = {w3}\\text{ mol/L} $", "answer_value": "{w2}% {w_nh2}mol {w3}mol/L", "misconception_code": "hc_lechatelier_temp_dir"},
            {"is_correct": False, "text_zh": "$ \\alpha = {alpha}\\%, n(\\text{H}^+) = {w_nh2}\\text{ mol}, c(\\text{H}^+) = {w_nh1}\\text{ mol/L} $", "answer_value": "{alpha}% {w_nh2}mol {w_nh1}mol/L", "misconception_code": "hc_weak_electrolyte_split"},
        ]
        return spec

    if kid == "h_chem.u07.t03.s3":
        # Exact neutralization yielding exact integer pH (no log10 needed in loader AST)
        scenarios = [
            {"V": 100, "pH1": 2, "pH2": 11, "n_h": "0.001", "n_oh": "0.0001", "n_excess": "0.0009", "c_excess": "0.0045", "ph_str": "2.35", "w_ph1": "6.5", "w_ph2": "2.0", "w_ph3": "11.0"},
            {"V": 100, "pH1": 1, "pH2": 12, "n_h": "0.01", "n_oh": "0.001", "n_excess": "0.009", "c_excess": "0.045", "ph_str": "1.35", "w_ph1": "6.5", "w_ph2": "1.0", "w_ph3": "12.0"},
            {"V": 500, "pH1": 3, "pH2": 12, "n_h": "0.0005", "n_oh": "0.005", "n_excess": "0.0045", "c_excess": "0.0045", "ph_str": "11.65", "w_ph1": "7.5", "w_ph2": "12.0", "w_ph3": "3.0"},
            {"V": 500, "pH1": 2, "pH2": 12, "n_h": "0.005", "n_oh": "0.005", "n_excess": "0", "c_excess": "0", "ph_str": "7", "w_ph1": "6.0", "w_ph2": "8.0", "w_ph3": "5.0"},
            {"V": 200, "pH1": 3, "pH2": 13, "n_h": "0.0002", "n_oh": "0.02", "n_excess": "0.0198", "c_excess": "0.0495", "ph_str": "12.69", "w_ph1": "8.0", "w_ph2": "13.0", "w_ph3": "3.0"},
        ]
        spec["variant_pool"] = {"mode": "scenario_cartesian", "scenarios": scenarios}
        spec["stem_zh_template"] = (
            "在 $25^\\circ\\text{C}$ 时，将 $ {V}\\text{ mL} $ $\\text{pH} = {pH1}$ 的强酸溶液与 $ {V}\\text{ mL} $ $\\text{pH} = {pH2}$ 的强碱溶液等体积混合（忽略体积变化），求混合后溶液的 $\\text{pH}$ 值。"
        )
        spec["final_answer_template"] = "{ph_str}"
        spec["steps"] = [
            mp._step(
                1,
                kid,
                "计算混合前强酸中的 $n(\\text{H}^+)$ 与强碱中的 $n(\\text{OH}^-)$（注意 $V$ 需换算为 $\\text{L}$）。",
                "混合前 $n(\\text{H}^+) = {n_h}\\text{ mol}$，$n(\\text{OH}^-) = {n_oh}\\text{ mol}$，中和后过量微粒物质的量为 ${n_excess}\\text{ mol}$。",
                "计算物质的量时体积必须由 $\\text{mL}$ 换算为 $\\text{L}$。",
                "choice",
                "A",
                "check_ph_mixing",
                [
                    mp._h1("先由 $c(\\text{H}^+)=10^{-\\text{pH}}$、$c(\\text{OH}^-)=10^{\\text{pH}-14}$ 再乘以体积（$\\text{L}$）。"),
                    mp._h2_choice("等体积混合时总体积应取 $V$ 还是 $2V$？", ["2V", "V"], "2V", "check_ph_mixing"),
                    mp._h3("混合前 $n(\\text{H}^+) = {n_h}\\text{ mol}$，$n(\\text{OH}^-) = {n_oh}\\text{ mol}$。"),
                ],
                {"B": "hc_weak_elec_dilute_ka", "C": "hc_ph_mix_no_neutralize"},
                options={
                    "A": "$n(\\text{H}^+) = {n_h}\\text{ mol}$，$n(\\text{OH}^-) = {n_oh}\\text{ mol}$",
                    "B": "$n(\\text{H}^+) = {n_oh}\\text{ mol}$，$n(\\text{OH}^-) = {n_h}\\text{ mol}$",
                    "C": "忽略中和直接取 $\\text{pH}$ 平均值",
                },
            ),
            mp._step(
                2,
                kid,
                "求混合后溶液的 $\\text{pH}$ 值（填数值）。",
                "混合后总体积为 $2V$，按过量 $c(\\text{H}^+)$ 或 $c(\\text{OH}^-)$ 算得 $\\text{pH} = {ph_str}$。",
                "酸碱中和后应按剩余离子除以总体积求 $\\text{pH}$。",
                "numeric",
                "{ph_str}",
                "check_ph_mixing",
                [
                    mp._h1("若碱过量，需先求 $c(\\text{OH}^-)$ 再用 $K_w = 10^{-14}$ 换算 $\\text{pH}$。"),
                    mp._h2_choice("强酸与强碱混合后能否直接将两溶液 $\\text{pH}$ 求平均？", ["不能，必须先中和算剩余离子浓度", "可以直接平均"], "不能，必须先中和算剩余离子浓度", "check_ph_mixing"),
                    mp._h3("混合后溶液 $\\text{pH} = {ph_str}$。"),
                ],
                {"{w_ph1}": "hc_ph_mix_no_neutralize", "{w_ph2}": "hc_weak_electrolyte_split"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "{ph_str}", "answer_value": "{ph_str}", "misconception_code": None},
            {"is_correct": False, "text_zh": "{w_ph1}", "answer_value": "{w_ph1}", "misconception_code": "hc_ph_mix_no_neutralize"},
            {"is_correct": False, "text_zh": "{w_ph2}", "answer_value": "{w_ph2}", "misconception_code": "hc_weak_elec_dilute_ka"},
            {"is_correct": False, "text_zh": "{w_ph3}", "answer_value": "{w_ph3}", "misconception_code": "hc_weak_electrolyte_split"},
        ]
        spec["unseen_transfer"] = {
            "angle": "neutral_mixing_transfer",
            "stem_zh": "在 $25^\\circ\\text{C}$ 时，将 $100\\text{ mL}$ $\\text{pH} = 2$ 的盐酸与 $100\\text{ mL}$ $\\text{pH} = 12$ 的 $\\text{NaOH}$ 溶液混合，求混合后溶液的 $\\text{pH}$。",
            "expected_answer": "7",
            "action_zh": "$n(\\text{H}^+) = 0.001\\text{ mol} = n(\\text{OH}^-)$，恰好完全中和呈中性，$\\text{pH} = 7$。",
            "why_zh": "25°C 时强酸强碱恰好完全中和溶液呈中性，$\\text{pH} = 7$。",
        }
        return spec

    if kid == "h_chem.u07.t03.s4":
        # 100°C Kw = 10^-12: exact integer pH values via precomputed scenarios
        scenarios = [
            {"v1": 1, "v2": 9, "pH1": 2, "pH2": 10, "n_rem": "0", "ph_ans": "6", "w1": "7", "w2": "5", "w3": "8"},
            {"v1": 1, "v2": 9, "pH1": 1, "pH2": 11, "n_rem": "0", "ph_ans": "6", "w1": "7", "w2": "5", "w3": "9"},
            {"v1": 1, "v2": 1, "pH1": 1, "pH2": 10, "n_rem": "0.09", "ph_ans": "1.35", "w1": "7", "w2": "5.5", "w3": "1.0"},
            {"v1": 9, "v2": 1, "pH1": 3, "pH2": 10, "n_rem": "0.001", "ph_ans": "8", "w1": "7", "w2": "6", "w3": "6.5"},
            {"v1": 2, "v2": 8, "pH1": 2, "pH2": 10, "n_rem": "0.01", "ph_ans": "3", "w1": "7", "w2": "6", "w3": "4"},
        ]
        # Verify scenario 3 (v1=9, v2=1, pH1=3 -> nH=9e-3; pH2=10 -> cOH=1e-2 -> nOH=1e-2 -> rem OH-=1e-3 in 10L -> cOH=1e-4 -> pOH=4 -> pH=12-4=8!)
        # Verify scenario 4 (v1=2, v2=8, pH1=2 -> nH=0.02; pH2=10 -> cOH=1e-2? No! 8*1e-2=0.08 -> rem OH-! Let's make v1=2,v2=8,pH1=1,pH2=10 -> nH=0.2, nOH=0.08 -> rem=0.12. Better: v1=3, v2=7, pH1=1, pH2=11 -> nH=0.3, nOH=0.7. Or v1=2, v2=8, pH1=2 -> nH=0.02, pH2=9 -> cOH=10^(9-12)=1e-3 -> nOH=0.008 -> rem H+=0.012. Or v1=2, v2=8, pH1=2 (0.02), pH2=9? Wait: v1=2,v2=8, pH1=2 (nH=0.02), pH2=9 (cOH=1e-3, nOH=0.008) -> rem=0.012. Even cleaner: v1=1, v2=9, pH1=2 (0.01), pH2=9 (cOH=1e-3 -> nOH=0.009) -> rem H+=0.001 in 10L -> cH=1e-4 -> pH=4 exact!)
        scenarios[4] = {"v1": 1, "v2": 9, "pH1": 2, "pH2": 9, "n_rem": "0.001", "ph_ans": "4", "w1": "7", "w2": "6", "w3": "5.5"}
        scenarios[2] = {"v1": 4, "v2": 6, "pH1": 1, "pH2": 10, "n_rem": "0.34", "ph_ans": "1.47", "w1": "7", "w2": "5.5", "w3": "1.0"}
        spec["variant_pool"] = {"mode": "scenario_cartesian", "scenarios": scenarios}
        spec["stem_zh_template"] = (
            "在 $100^\\circ\\text{C}$ 时，$ K_w = 10^{-12} $，将 $ {v1}\\text{ L} $ $\\text{pH} = {pH1}$ 的强酸与 $ {v2}\\text{ L} $ $\\text{pH} = {pH2}$ 的强碱混合，求混合后溶液的 $ \\text{pH} $ 值。"
        )
        spec["final_answer_template"] = "{ph_ans}"
        spec["steps"] = [
            mp._step(
                1,
                kid,
                "求中和后过量 $ \\text{H}^+ $ 或 $ \\text{OH}^- $ 的物质的量 $ n_\\text{余} $（单位：$ \\text{mol} $，填数值；恰好中和填 0）。",
                "由 $c(\\text{H}^+) = 10^{-\\text{pH}_1}$、$c(\\text{OH}^-) = 10^{\\text{pH}_2 - 12}$，相减得剩余离子物质的量 $n_\\text{余} = {n_rem}\\text{ mol}$。",
                "100°C 时 $K_w = 10^{-12}$，需先算 $n(\\text{H}^+)$ 与 $n(\\text{OH}^-)$ 再中和求差。",
                "numeric",
                "{n_rem}",
                "check_ph_mixing",
                [
                    mp._h1("在 $100^\\circ\\text{C}$ 下，$c(\\text{OH}^-) = K_w / c(\\text{H}^+) = 10^{\\text{pH}-12}$。"),
                    mp._h2_choice("100°C 时 $K_w = 10^{-12}$，中性溶液的 $\\text{pH}$ 等于多少？", ["6", "7", "12"], "6", "check_ph_mixing"),
                    mp._h3("剩余离子物质的量为 $ {n_rem}\\text{ mol} $。"),
                ],
                {"{w1}": "hc_kw_temp_neutral_ph7"},
            ),
            mp._step(
                2,
                kid,
                "求混合后溶液的 $ \\text{pH} $ 值（填数值）。",
                "混合后总体积 $V_\\text{总} = {v1} + {v2}\\text{ L}$，算得混合溶液 $ \\text{pH} = {ph_ans} $。",
                "若恰好完全中和（$n_\\text{余} = 0$），100°C 中性溶液 $\\text{pH} = 6$（非 7）；若碱过量，由 $c(\\text{H}^+) = 10^{-12}/c(\\text{OH}^-)$ 求 $\\text{pH}$。",
                "numeric",
                "{ph_ans}",
                "check_ph_mixing",
                [
                    mp._h1("注意非 25°C 下中性溶液 $\\text{pH} = -\\lg\\sqrt{K_w} = 6$。"),
                    mp._h2_choice("若该温度下酸碱恰好完全中和，溶液 $\\text{pH}$ 应为 6 还是 7？", ["6", "7"], "6", "check_ph_mixing"),
                    mp._h3("混合后溶液 $\\text{pH} = {ph_ans}$。"),
                ],
                {"{w2}": "hc_ph_mix_no_neutralize"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "{ph_ans}", "answer_value": "{ph_ans}", "misconception_code": None},
            {"is_correct": False, "text_zh": "{w1}", "answer_value": "{w1}", "misconception_code": "hc_kw_temp_neutral_ph7"},
            {"is_correct": False, "text_zh": "{w2}", "answer_value": "{w2}", "misconception_code": "hc_ph_mix_no_neutralize"},
            {"is_correct": False, "text_zh": "{w3}", "answer_value": "{w3}", "misconception_code": "hc_weak_elec_dilute_ka"},
        ]
        spec["unseen_transfer"] = {
            "angle": "reverse_temp_neutral_transfer",
            "stem_zh": "在 $100^\\circ\\text{C}$（$ K_w = 10^{-12} $）时，将 $2\\text{ L}$ $\\text{pH} = 2$ 的强酸与 $2\\text{ L}$ $\\text{pH} = 10$ 的强碱混合，求混合后溶液的 $\\text{pH}$。",
            "expected_answer": "6",
            "action_zh": "$n(\\text{H}^+) = 0.02\\text{ mol}$，$n(\\text{OH}^-) = 2 \\times 10^{10-12} = 0.02\\text{ mol}$，恰好中和呈中性，$\\text{pH} = 6$。",
            "why_zh": "100°C 时 $K_w = 10^{-12}$，中性点 $\\text{pH} = 6$。",
        }
        return spec

    if kid == "h_chem.u07.t06.s3":
        scenarios = spec["variant_pool"]["scenarios"]
        scenarios[0]["ok"] = "$2\\text{Al}^{3+} + 3\\text{CO}_3^{2-} + 3\\text{H}_2\\text{O} = 2\\text{Al(OH)}_3\\downarrow + 3\\text{CO}_2\\uparrow$"
        scenarios[2]["ok"] = "$\\text{Al}^{3+} + 3\\text{HCO}_3^- = \\text{Al(OH)}_3\\downarrow + 3\\text{CO}_2\\uparrow$"
        return spec

    if kid == "h_chem.u07.t09.s2":
        vp = spec["variant_pool"]
        vp["constraint"] = (
            "pH > 0 and pK_a1 > 0 and pK_a2 > 0 and pK_a1 < pK_a2 "
            "and pH != (pK_a1 + pK_a2 - 14) "
            "and pH != (pK_a1 + 1) "
            "and (pK_a1 + 1) != (pK_a1 + pK_a2 - 14)"
        )
        for ec in spec.get("eedi_choices") or []:
            if isinstance(ec, dict):
                for fld in ("text_zh", "answer_value"):
                    if isinstance(ec.get(fld), str):
                        ec[fld] = ec[fld].replace(r"\text{pK_{a2}", r"\text{p}K_{a2}")
        return spec

    if kid == "h_chem.u08.t01.s2":
        scenarios = [
            {
                "sc": "铜锌原电池反应 $ \\text{Zn} + \\text{Cu}^{2+} = \\text{Zn}^{2+} + \\text{Cu} $",
                "medium": "中性/弱酸性溶液",
                "ok": "负极：$ \\text{Zn} - 2e^- = \\text{Zn}^{2+} $；正极：$ \\text{Cu}^{2+} + 2e^- = \\text{Cu} $",
                "w1": "负极：$ \\text{Cu}^{2+} + 2e^- = \\text{Cu} $；正极：$ \\text{Zn} - 2e^- = \\text{Zn}^{2+} $",
                "w2": "负极：$ \\text{Zn} - e^- = \\text{Zn}^{2+} $；正极：$ \\text{Cu}^{2+} + 2e^- = \\text{Cu} $",
                "w3": "负极：$ \\text{Zn} - 2e^- + 2\\text{OH}^- = \\text{Zn}^{2+} $；正极：$ \\text{Cu}^{2+} + 2e^- = \\text{Cu} $",
            },
            {
                "sc": "铁盐与铁反应 $ 2\\text{Fe}^{3+} + \\text{Fe} = 3\\text{Fe}^{2+} $",
                "medium": "酸性溶液",
                "ok": "负极：$ \\text{Fe} - 2e^- = \\text{Fe}^{2+} $；正极：$ 2\\text{Fe}^{3+} + 2e^- = 2\\text{Fe}^{2+} $",
                "w1": "负极：$ 2\\text{Fe}^{3+} + 2e^- = 2\\text{Fe}^{2+} $；正极：$ \\text{Fe} - 2e^- = \\text{Fe}^{2+} $",
                "w2": "负极：$ \\text{Fe} - 3e^- = \\text{Fe}^{3+} $；正极：$ \\text{Fe}^{3+} + e^- = \\text{Fe}^{2+} $",
                "w3": "负极：$ \\text{Fe} - 2e^- + 2\\text{OH}^- = \\text{Fe}^{2+} $；正极：$ 2\\text{Fe}^{3+} + 2e^- = 2\\text{Fe}^{2+} $",
            },
            {
                "sc": "酸性高锰酸钾氧化亚铁离子 $ \\text{MnO}_4^- + 5\\text{Fe}^{2+} + 8\\text{H}^+ = \\text{Mn}^{2+} + 5\\text{Fe}^{3+} + 4\\text{H}_2\\text{O} $",
                "medium": "强酸性溶液",
                "ok": "负极：$ \\text{Fe}^{2+} - e^- = \\text{Fe}^{3+} $；正极：$ \\text{MnO}_4^- + 5e^- + 8\\text{H}^+ = \\text{Mn}^{2+} + 4\\text{H}_2\\text{O} $",
                "w1": "负极：$ \\text{MnO}_4^- + 5e^- + 8\\text{H}^+ = \\text{Mn}^{2+} + 4\\text{H}_2\\text{O} $；正极：$ \\text{Fe}^{2+} - e^- = \\text{Fe}^{3+} $",
                "w2": "负极：$ \\text{Fe}^{2+} - e^- = \\text{Fe}^{3+} $；正极：$ \\text{MnO}_4^- + 5e^- + 8\\text{OH}^- = \\text{Mn}^{2+} + 4\\text{H}_2\\text{O} $",
                "w3": "负极：$ \\text{Fe}^{2+} - e^- = \\text{Fe}^{3+} $；正极：$ \\text{MnO}_4^- + 5e^- + 4\\text{H}^+ = \\text{Mn}^{2+} + 4\\text{H}_2\\text{O} $",
            },
            {
                "sc": "铜银原电池反应 $ \\text{Cu} + 2\\text{Ag}^+ = \\text{Cu}^{2+} + 2\\text{Ag} $",
                "medium": "硝酸盐溶液",
                "ok": "负极：$ \\text{Cu} - 2e^- = \\text{Cu}^{2+} $；正极：$ 2\\text{Ag}^+ + 2e^- = 2\\text{Ag} $",
                "w1": "负极：$ 2\\text{Ag}^+ + 2e^- = 2\\text{Ag} $；正极：$ \\text{Cu} - 2e^- = \\text{Cu}^{2+} $",
                "w2": "负极：$ \\text{Cu} - e^- = \\text{Cu}^{2+} $；正极：$ \\text{Ag}^+ + e^- = \\text{Ag} $",
                "w3": "负极：$ \\text{Cu} - 2e^- + 2\\text{OH}^- = \\text{Cu}^{2+} $；正极：$ 2\\text{Ag}^+ + 2e^- = 2\\text{Ag} $",
            },
        ]
        spec["variant_pool"] = {"mode": "scenario_cartesian", "scenarios": scenarios}
        spec["stem_zh_template"] = (
            "将氧化还原反应「{sc}」（介质：{medium}）拆写为双液原电池的正负极半反应（含介质补项）。请分步判断电极反应规则并写出正、负极半反应方程式。"
        )
        spec["final_answer_template"] = "{ok}"
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["prompt_zh"] = "在 {medium} 中拆写双液原电池正负极半反应时，应遵循什么核心规则？"
        s1["action_zh"] = "原电池负极失电子发生氧化反应，正极得电子发生还原反应，酸性介质用 $\\text{H}^+$ 和 $\\text{H}_2\\text{O}$ 配平电荷与原子。"
        s1["options"] = {
            "A": "负极失电子发生氧化反应，正极得电子发生还原反应，按溶液酸碱性补 $\\text{H}^+$ 或 $\\text{OH}^-$。",
            "B": "正极失电子发生氧化反应，负极得电子发生还原反应。",
            "C": "强酸性介质中补入 $\\text{OH}^-$ 配平电极半反应电荷。",
        }
        s2["prompt_zh"] = "针对反应「{sc}」，下列正、负极半反应拆写完全正确的是哪一项？"
        s2["action_zh"] = "拆写并配平原子与电荷后得：{ok}。"
        s2["options"] = {"A": "{ok}", "B": "{w1}", "C": "{w2}"}
        s2["distractor_misconceptions"] = {"B": "hc_electrochem_pole_swap", "C": "hc_charge_not_balanced"}
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "{ok}", "answer_value": "A", "misconception_code": None},
            {"is_correct": False, "text_zh": "{w1}", "answer_value": "B", "misconception_code": "hc_electrochem_pole_swap"},
            {"is_correct": False, "text_zh": "{w2}", "answer_value": "C", "misconception_code": "hc_charge_not_balanced"},
            {"is_correct": False, "text_zh": "{w3}", "answer_value": "D", "misconception_code": "hc_redox_medium_pad_err"},
        ]
        return spec

    if kid == "h_chem.u08.t03.s2":
        scenarios = spec["variant_pool"]["scenarios"]
        scenarios[1]["ok"] = "负极：$ 2\\text{H}_2 - 4e^- + 4\\text{OH}^- = 4\\text{H}_2\\text{O} $；正极：$ \\text{O}_2 + 4e^- + 2\\text{H}_2\\text{O} = 4\\text{OH}^- $"
        scenarios[1]["w1"] = "负极：$ 2\\text{H}_2 - 4e^- = 4\\text{H}^+ $；正极：$ \\text{O}_2 + 4e^- + 4\\text{OH}^- = 2\\text{H}_2\\text{O} + 4\\text{OH}^- $"
        scenarios[1]["w2"] = "负极：$ 2\\text{H}_2 - 4e^- + 2\\text{OH}^- = 2\\text{H}_2\\text{O} $；正极：$ \\text{O}_2 + 2e^- + 2\\text{H}_2\\text{O} = 4\\text{OH}^- $"
        scenarios[1]["w3"] = "负极：$ 2\\text{H}_2 - 4e^- + 4\\text{OH}^- = 4\\text{H}_2\\text{O} $；正极：$ \\text{O}_2 + 4e^- + 2\\text{H}_2\\text{O} = 4\\text{OH}^- $，盐桥中 $ \\text{K}^+ $ 移向负极"
        scenarios[3]["ok"] = "$ \\text{O}_2 + 4e^- + 2\\text{H}_2\\text{O} = 4\\text{OH}^- $"
        scenarios[3]["w1"] = "$ \\text{O}_2 + 4e^- + 4\\text{H}^+ = 2\\text{H}_2\\text{O} $"
        scenarios[3]["w2"] = "$ \\text{O}_2 + 2e^- + 2\\text{H}_2\\text{O} = 4\\text{OH}^- $"
        scenarios[3]["w3"] = "$ \\text{O}_2 + 4e^- + 2\\text{H}_2\\text{O} = 4\\text{OH}^- $，盐桥中阳离子移向负极"
        return spec

    if kid == "h_chem.u08.t04.s3":
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "n": [1, 2, 3, 4, 5],
                "v": [2, 4, 6, 8],
            },
            "constraint": "n > 0 and v > 0 and n != v",
            "derived": {
                "cl2_mol": "n",
                "h2_mol": "v",
                "o2_mol": "v // 2",
                "tot_gas": "n + v + (v // 2)",
                "w1": "n + v",
                "w2": "2 * n + v",
                "w3": "n + (v // 2)",
            },
        }
        spec["stem_zh_template"] = (
            "用惰性电极电解含 $ {n}\\text{ mol} $ $ \\text{CuCl}_2 $ 的水溶液，当 $ \\text{CuCl}_2 $ 完全电解后，"
            "继续通电电解水直至有 $ {v}\\text{ mol} $ $ \\text{H}_2\\text{O} $ 发生电解。请分步计算两个阶段分别生成的氯气与氢气的物质的量（单位：$ \\text{mol} $）。"
        )
        spec["final_answer_template"] = "第一阶段生成 $ \\text{Cl}_2 $ {cl2_mol} mol，第二阶段生成 $ \\text{H}_2 $ {h2_mol} mol"
        spec["steps"] = [
            mp._step(
                1,
                kid,
                "第一阶段完全电解 $ {n}\\text{ mol} $ $ \\text{CuCl}_2 $ 时，阳极生成 $ \\text{Cl}_2 $ 的物质的量是多少（单位：$ \\text{mol} $，填数值）？",
                "电解方程式为 $ \\text{CuCl}_2 \\xrightarrow{\\text{通电}} \\text{Cu} + \\text{Cl}_2\\uparrow $，故阳极生成 $ {cl2_mol}\\text{ mol} $ $ \\text{Cl}_2 $（阴极析出 $\\text{Cu}$）。",
                "第一阶段阳极 $\\text{Cl}^-$ 优先放电生成 $\\text{Cl}_2$，阴极 $\\text{Cu}^{2+}$ 优先放电析出 $\\text{Cu}$。",
                "numeric",
                "{cl2_mol}",
                "check_electrochem_poles",
                [
                    mp._h1("氯离子未耗尽前，电解质相当于电解 $\\text{CuCl}_2$ 本身。"),
                    mp._h2_choice("第一阶段电解 $\\text{CuCl}_2$ 时，阴极析出什么物质？", ["Cu", "H2", "Cl2"], "Cu", "check_electrochem_poles"),
                    mp._h3("第一阶段阳极生成 $ {cl2_mol}\\text{ mol} $ $ \\text{Cl}_2 $。"),
                ],
                {"{w2}": "hc_active_anode_discharge_err"},
            ),
            mp._step(
                2,
                kid,
                "第二阶段继续电解 $ {v}\\text{ mol} $ $ \\text{H}_2\\text{O} $ 时，阴极生成 $ \\text{H}_2 $ 的物质的量是多少（单位：$ \\text{mol} $，填数值）？",
                "$ 2\\text{H}_2\\text{O} \\xrightarrow{\\text{通电}} 2\\text{H}_2\\uparrow + \\text{O}_2\\uparrow $，故电解 $ {v}\\text{ mol} $ 水在阴极生成 $ {h2_mol}\\text{ mol} $ $ \\text{H}_2 $。",
                "$\\text{Cu}^{2+}$ 与 $\\text{Cl}^-$ 消耗完后转为电解水，阴极产生 $\\text{H}_2$，阳极产生 $\\text{O}_2$。",
                "numeric",
                "{h2_mol}",
                "check_electrochem_poles",
                [
                    mp._h1("1 mol 水完全电解生成 1 mol $ \\text{H}_2 $ 和 0.5 mol $ \\text{O}_2 $。"),
                    mp._h2_choice("第二阶段转为电解水后，阳极产物是什么？", ["O2", "Cl2", "H2"], "O2", "check_electrochem_poles"),
                    mp._h3("第二阶段阴极生成 $ {h2_mol}\\text{ mol} $ $ \\text{H}_2 $。"),
                ],
                {"{o2_mol}": "hc_limiting_reagent_miss"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "第一阶段生成 $ \\text{Cl}_2 $ {cl2_mol} mol，第二阶段生成 $ \\text{H}_2 $ {h2_mol} mol", "answer_value": "{cl2_mol} mol Cl2, {h2_mol} mol H2", "misconception_code": None},
            {"is_correct": False, "text_zh": "第一阶段生成 $ \\text{Cl}_2 $ {w2} mol，第二阶段生成 $ \\text{H}_2 $ {h2_mol} mol", "answer_value": "{w2} mol Cl2, {h2_mol} mol H2", "misconception_code": "hc_active_anode_discharge_err"},
            {"is_correct": False, "text_zh": "第一阶段生成 $ \\text{Cl}_2 $ {cl2_mol} mol，第二阶段生成 $ \\text{H}_2 $ {o2_mol} mol", "answer_value": "{cl2_mol} mol Cl2, {o2_mol} mol H2", "misconception_code": "hc_limiting_reagent_miss"},
            {"is_correct": False, "text_zh": "第一阶段生成 $ \\text{Cl}_2 $ {w1} mol，第二阶段生成 $ \\text{H}_2 $ {w3} mol", "answer_value": "{w1} mol Cl2, {w3} mol H2", "misconception_code": "hc_salt_bridge_dir_err"},
        ]
        spec["unseen_transfer"] = {
            "angle": "active_anode_transfer",
            "stem_zh": "若将电解 $ \\text{CuCl}_2 $ 溶液的阳极换为金属 $ \\text{Cu} $（活性阳极），则通电初期阳极发生什么反应？",
            "expected_answer": "$ \\text{Cu} - 2e^- = \\text{Cu}^{2+} $",
            "action_zh": "活性金属电极作阳极时，电极本身优先失电子氧化溶解。",
            "why_zh": "阳极金属活性大于溶液中阴离子还原性时优先放电。",
        }
        return spec

    if kid == "h_chem.u08.t06.s1":
        for st in spec.get("steps") or []:
            for h in st.get("hints") or []:
                if isinstance(h.get("sub_expected"), str):
                    h["sub_expected"] = h["sub_expected"].replace("\\ `text{Cl}_2", r"\text{Cl}_2")
                if isinstance(h.get("sub_options"), list):
                    h["sub_options"] = [
                        str(x).replace("\\ `text{Cl}_2", r"\text{Cl}_2")
                        for x in h["sub_options"]
                    ]
        return spec

    if kid == "h_chem.u09.t06.s2":
        # Rename param n -> e_lig and m -> e_cen so \Pi_m^n never triggers single-letter n/m leak
        vp = spec["variant_pool"]
        vp["params"] = {
            "e_cen": [3, 4, 5],
            "e_lig": [2, 3, 4, 5, 6],
            "lig_cnt": [1, 2, 3, 4, 5],
        }
        vp["constraint"] = "e_cen > 0 and e_lig > 0 and lig_cnt > 0 and e_cen * e_lig != lig_cnt"
        vp["derived"] = {
            "k": "e_cen * e_lig",
            "w1": "e_cen * e_lig - 1",
            "w2": "e_cen * e_lig + 1",
            "w3": "lig_cnt",
        }
        spec["stem_zh_template"] = (
            "在某共价分子中，中心原子贡献 $ {e_cen} $ 个电子，每个配体贡献 $ {e_lig} $ 个电子，共 $ {lig_cnt} $ 个配体（按题设乘积模型）。请计算总贡献电子数。"
        )
        spec["final_answer_template"] = "{k}"
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["action_zh"] = "$ k = {e_cen} \\times {e_lig} = {k} $。"
        s2["prompt_zh"] = "确认该模型中的电子总数结果（填数值）。"
        s2["action_zh"] = "总电子数为 $ {k} $。"
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "{k}", "answer_value": "{k}", "misconception_code": None},
            {"is_correct": False, "text_zh": "{w1}", "answer_value": "{w1}", "misconception_code": "hc_sigma_pi_count_err"},
            {"is_correct": False, "text_zh": "{w2}", "answer_value": "{w2}", "misconception_code": "hc_electroneg_polarity_err"},
            {"is_correct": False, "text_zh": "{w3}", "answer_value": "{w3}", "misconception_code": "hc_unpaired_e_count_err"},
        ]
        spec["unseen_transfer"]["expected_answer"] = "12"
        return spec

    if kid == "h_chem.u10.t02.s2":
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "a": [4, 8],
                "b": [2, 4, 6],
                "c": [4, 8, 12],
            },
            "constraint": "a > 0 and b > 0 and c > 0",
            "derived": {
                "z": "round(a / 8 + b / 2 + c / 4, 2)",
                "w1": "a + b + c",
                "w2": "round(a / 4 + b / 2 + c / 8, 2)",
                "w3": "2 * a + 2 * b + 2 * c",
            },
        }
        s1 = spec["steps"][0]
        s1["answer_type"] = "choice"
        s1["expected_answer"] = "A"
        s1["options"] = {
            "A": "$ Z_{\\text{顶点}} = {a} \\times \\frac{1}{8} $，$ Z_{\\text{面心}} = {b} \\times \\frac{1}{2} $，$ Z_{\\text{棱心}} = {c} \\times \\frac{1}{4} $",
            "B": "$ Z_{\\text{顶点}} = {a} $，$ Z_{\\text{面心}} = {b} $，$ Z_{\\text{棱心}} = {c} $",
            "C": "$ Z_{\\text{顶点}} = {a} \\times \\frac{1}{4} $，$ Z_{\\text{面心}} = {b} \\times \\frac{1}{2} $，$ Z_{\\text{棱心}} = {c} \\times \\frac{1}{8} $",
        }
        s1["distractor_misconceptions"] = {
            "B": "hc_unit_cell_share_err",
            "C": "hc_crystal_type_mp_err",
        }
        return spec

    if kid == "h_chem.u10.t06.s3":
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "a": [200, 250, 300, 350, 400],
                "Z": [4],
            },
            "constraint": "a > 0 and Z == 4",
            "derived": {
                "r": "round(a * sqrt(2) / 4, 2)",
                "d": "round(a * sqrt(2) / 2, 2)",
                "u": "74.05",
                "w1": "round(a * sqrt(2) / 4 * 10, 2)",
                "w2": "round(a * sqrt(2), 2)",
                "w3": "52.36",
            },
        }
        s2 = spec["steps"][1]
        s2["hints"][1]["sub_expected"] = "$ d = \\frac{a\\sqrt{2}}{2} $"
        s2["hints"][1]["sub_options"] = [
            "$ d = \\frac{a\\sqrt{2}}{2} $",
            "$ d = \\frac{a\\sqrt{2}}{4} $",
        ]
        return spec

    if kid == "h_chem.u10.t07.s3":
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "x1": [0, 0.5, 1],
                "y1": [0, 0.5, 1],
                "z1": [0, 0.5, 1],
                "x2": [0.5, 1, 1.5],
                "y2": [0.5, 1, 1.5],
                "z2": [0.5, 1, 1.5],
            },
            "constraint": (
                "(x1 != x2 or y1 != y2 or z1 != z2) "
                "and ((x2 - x1) != (x2 + x1) or (y2 - y1) != (y2 + y1) or (z2 - z1) != (z2 + z1)) "
                "and ((x2 - x1) != x1 or (y2 - y1) != y1 or (z2 - z1) != z1) "
                "and ((x2 + x1) != x1 or (y2 + y1) != y1 or (z2 + z1) != z1)"
            ),
            "derived": {
                "dx": "x2 - x1",
                "dy": "y2 - y1",
                "dz": "z2 - z1",
                "sx": "x2 + x1",
                "sy": "y2 + y1",
                "sz": "z2 + z1",
                "d": "round(sqrt((x2 - x1)**2 + (y2 - y1)**2 + (z2 - z1)**2), 4)",
                "w1": "round(sqrt((x2 - x1)**2 + (y2 - y1)**2 + (z2 - z1)**2 + 1), 4)",
                "w2": "round(sqrt((x2 - x1)**2 + (y2 - y1)**2 + (z2 - z1)**2) * 0.5, 4)",
                "w3": "round(sqrt((x2 - x1)**2 + (y2 - y1)**2 + (z2 - z1)**2) * 1.1, 4)",
            },
        }
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["answer_type"] = "choice"
        s1["action_zh"] = "$ \\Delta x = {dx} $，$ \\Delta y = {dy} $，$ \\Delta z = {dz} $。"
        s1["expected_answer"] = "A"
        s1["options"] = {
            "A": "$ \\Delta x = {dx} $，$ \\Delta y = {dy} $，$ \\Delta z = {dz} $",
            "B": "$ \\Delta x = {sx} $，$ \\Delta y = {sy} $，$ \\Delta z = {sz} $",
            "C": "$ \\Delta x = {x1} $，$ \\Delta y = {y1} $，$ \\Delta z = {z1} $",
        }
        s1["distractor_misconceptions"] = {
            "B": "hc_frac_coord_proj_err",
            "C": "hc_unit_cell_share_err",
        }
        s1["hints"][2]["text_zh"] = "坐标差值 $ \\Delta x = {dx} $，$ \\Delta y = {dy} $，$ \\Delta z = {dz} $。"
        s2["action_zh"] = "$ d = \\sqrt{({dx})^2 + ({dy})^2 + ({dz})^2} = {d} \\text{ Å} $。"
        spec["unseen_transfer"] = {
            "angle": "reverse_or_boundary_transfer",
            "stem_zh": "在正交晶胞中，若两原子的分数坐标分别为 $ (0.25, 0.25, 0.25) $ 和 $ (0.75, 0.75, 0.75) $，请计算两原子间的距离（单位：$ \\text{Å} $）。",
            "expected_answer": "0.866",
            "action_zh": "$ \\Delta x = \\Delta y = \\Delta z = 0.5 $，$ d = \\sqrt{0.5^2 + 0.5^2 + 0.5^2} = \\frac{\\sqrt{3}}{2} \\approx 0.866\\text{ Å} $。",
            "why_zh": "计算坐标差值后代入三维空间两点间距公式。",
        }
        return spec

    if kid == "h_chem.u11.t01.s2":
        vp = spec["variant_pool"]
        vp["constraint"] = (
            "C > 0 and H > 0 and X >= 0 and N >= 0 "
            "and C * 2 + 2 != H + X - N "
            "and (H + X - N) >= 0 and (H + X - N) % 2 == 0 "
            "and (C + 1 - (H + X - N) / 2) >= 0 "
            "and (H + X - N) != (C + 1 - (H + X - N) / 2)"
        )
        return spec

    if kid == "h_chem.u11.t04.s2":
        sc2 = spec["variant_pool"]["scenarios"][2]
        sc2["ok"] = "$n \\text{CH}_2=\\text{CH}-\\text{CH}=\\text{CH}_2 \\rightarrow -[\\text{CH}_2-\\text{CH}=\\text{CH}-\\text{CH}_2]_n-$"
        return spec

    if kid == "h_chem.u11.t07.s3":
        scenarios = spec["variant_pool"]["scenarios"]
        scenarios[1]["ok"] = "$2\\text{CH}_3\\text{CH}_2\\text{OH} \\xrightarrow[140^\\circ\\text{C}]{\\text{浓硫酸}} \\text{CH}_3\\text{CH}_2\\text{OCH}_2\\text{CH}_3 + \\text{H}_2\\text{O}$，洗气用 $\\text{NaOH}$"
        scenarios[1]["w2"] = "$2\\text{CH}_3\\text{CH}_2\\text{OH} \\xrightarrow[140^\\circ\\text{C}]{\\text{浓硫酸}} \\text{CH}_3\\text{CH}_2\\text{OCH}_2\\text{CH}_3 + \\text{H}_2\\text{O}$，先浓硫酸干燥再通过饱和食盐水洗气"
        scenarios[1]["w3"] = "$2\\text{CH}_3\\text{CH}_2\\text{OH} \\xrightarrow[140^\\circ\\text{C}]{\\text{浓硫酸}} \\text{CH}_3\\text{CH}_2\\text{OCH}_2\\text{CH}_3 + \\text{H}_2\\text{O}$，洗气用 $\\text{NaOH}$，但碳成键数写成 3 键或 5 键"
        scenarios[3]["ok"] = "$2\\text{CH}_3\\text{OH} + \\text{O}_2 \\xrightarrow{\\text{催化剂}} 2\\text{HCHO} + 2\\text{H}_2\\text{O}$"
        scenarios[3]["w3"] = "$2\\text{CH}_3\\text{OH} + \\text{O}_2 \\xrightarrow{\\text{催化剂}} 2\\text{HCHO} + 2\\text{H}_2\\text{O}$，但碳成键数写成 3 键或 5 键"
        spec["steps"][0]["action_zh"] = "$\\text{CH}_3\\text{CH}_2\\text{OH} \\xrightarrow[170^\\circ\\text{C}]{\\text{浓硫酸}} \\text{CH}_2=\\text{CH}_2 + \\text{H}_2\\text{O}$ 或 $2\\text{CH}_3\\text{CH}_2\\text{OH} \\xrightarrow[140^\\circ\\text{C}]{\\text{浓硫酸}} \\text{CH}_3\\text{CH}_2\\text{OCH}_2\\text{CH}_3 + \\text{H}_2\\text{O}$"
        spec["unseen_transfer"] = {
            "angle": "alcohol_beta_h_elimination",
            "stem_zh": "判断叔丁醇 $(\\text{CH}_3)_3\\text{COH}$ 在浓硫酸加热条件下能否发生消去反应生成烯烃，并说明原因。",
            "expected_answer": "能发生消去反应生成异丁烯（因有 $\\beta$-H），但不能发生催化氧化（无 $\\alpha$-H）",
            "action_zh": "醇催化氧化需 $\\alpha$-H，消去反应需 $\\beta$-H；叔丁醇无 $\\alpha$-H 但有 $\\beta$-H。",
            "why_zh": "严格区分催化氧化对 $\\alpha$-H 的要求与消去反应对 $\\beta$-H 的要求。",
        }
        return spec

    if kid == "h_chem.u12.t01.s2":
        scenarios = spec["variant_pool"]["scenarios"]
        scenarios[0]["ok"] = "$\\text{HCHO} + 4\\text{Ag(NH}_3\\text{)}_2^+ + 6\\text{OH}^- \\rightarrow \\text{CO}_3^{2-} + 4\\text{Ag}\\downarrow + 8\\text{NH}_3\\uparrow + 4\\text{H}_2\\text{O}$"
        scenarios[1]["ok"] = "$\\text{HCHO} + 4\\text{Cu(OH)}_2 + 2\\text{NaOH} \\rightarrow \\text{Na}_2\\text{CO}_3 + 2\\text{Cu}_2\\text{O}\\downarrow + 6\\text{H}_2\\text{O}$"
        scenarios[2]["ok"] = (
            "银镜反应为 $\\text{HCHO} + 4\\text{Ag(NH}_3\\text{)}_2^+ + 6\\text{OH}^- \\rightarrow \\text{CO}_3^{2-} + 4\\text{Ag}\\downarrow + 8\\text{NH}_3\\uparrow + 4\\text{H}_2\\text{O}$，"
            "新制 $\\text{Cu(OH)}_2$ 氧化甲醛为 $\\text{HCHO} + 4\\text{Cu(OH)}_2 + 2\\text{NaOH} \\rightarrow \\text{Na}_2\\text{CO}_3 + 2\\text{Cu}_2\\text{O}\\downarrow + 6\\text{H}_2\\text{O}$"
        )
        scenarios[3]["ok"] = (
            "反应方程式 $\\text{HCHO} + 4\\text{Ag(NH}_3\\text{)}_2^+ + 6\\text{OH}^- \\rightarrow \\text{CO}_3^{2-} + 4\\text{Ag}\\downarrow + 8\\text{NH}_3\\uparrow + 4\\text{H}_2\\text{O}$，甲醛结构简式 $\\text{HCHO}$"
        )
        spec["steps"][0]["action_zh"] = "遵循原子守恒与电荷守恒判得正确结论：{ok}。"
        spec["steps"][1]["action_zh"] = "依据甲醛银镜与氧化计量特征判得：{ok}。"
        return spec

    if kid == "h_chem.u12.t02.s2":
        sc4 = spec["variant_pool"]["scenarios"][4]
        sc4["ok"] = "$\\text{CH}_3\\text{COOH} + \\text{C}_2\\text{H}_5\\text{OH} \\rightleftharpoons \\text{CH}_3\\text{COOC}_2\\text{H}_5 + \\text{H}_2\\text{O}$"
        sc4["w1"] = "$2\\text{CH}_3\\text{COOH} + \\text{C}_2\\text{H}_5\\text{OH} \\rightleftharpoons \\text{CH}_3\\text{COOC}_2\\text{H}_5 + 2\\text{H}_2\\text{O}$"
        return spec

    if kid == "h_chem.u12.t02.s3":
        sc4 = spec["variant_pool"]["scenarios"][4]
        sc4["ok"] = "$ \\text{HCHO} + 4\\text{Ag(NH}_3\\text{)}_2\\text{OH} \\rightarrow (\\text{NH}_4)_2\\text{CO}_3 + 4\\text{Ag}\\downarrow + 6\\text{NH}_3\\uparrow + 2\\text{H}_2\\text{O} $"
        return spec

    if kid == "h_chem.u12.t03.s2":
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "m_mol": [1, 2, 3],
                "e": [1, 2, 3],
                "h": [1, 2, 3],
                "f": [1, 2, 3],
            },
            "constraint": "m_mol > 0 and e > 0 and h > 0 and f > 0",
            "derived": {
                "e2": "2 * e",
                "n": "m_mol * (2 * e + h + f)",
                "m": "m_mol * (2 * e + h + f) * 40",
                "w1": "m_mol * (e + h + f) * 40",
                "w2": "m_mol * (2 * e + 2 * h + f) * 40",
                "w3": "(m_mol + e + h + f) * 40",
            },
        }
        spec["stem_zh_template"] = (
            "取 $ {m_mol}\\text{ mol} $ 某多官能团药物分子，每个分子含 $ {e} $ 个酚酯基、$ {h} $ 个链烃基卤原子及 $ {f} $ 个羧基。"
            "在足量 $ \\text{NaOH} $ 溶液中加热使其完全水解与中和（$ M(\\text{NaOH}) = 40\\text{ g/mol} $），请计算消耗 $ \\text{NaOH} $ 的固体质量（单位：$ \\text{g} $）。"
        )
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["action_zh"] = "$ n(\\text{NaOH}) = {m_mol} \\times ({e2} + {h} + {f}) = {n}\\text{ mol} $。"
        s1["why_zh"] = "1 个酚酯基水解生成羧酸与酚均耗碱，共消耗 2 个 $\\text{NaOH}$；链卤原子水解消耗 1 个；羧基中和消耗 1 个。"
        s1["hints"][1]["text_zh"] = "1 mol 酚酯基、链烃基卤原子、羧基分别消耗多少 mol $\\text{NaOH}$？"
        s1["hints"][1]["sub_expected"] = "酚酯基：2，卤原子：1，羧基：1"
        s1["hints"][1]["sub_options"] = [
            "酚酯基：2，卤原子：1，羧基：1",
            "酚酯基：1，卤原子：1，羧基：1",
        ]
        return spec

    if kid == "h_chem.u12.t09.s1":
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "n": [4, 5, 6, 7, 8],
                "m": [2, 3, 4, 5],
            },
            "constraint": "n >= 4 and m >= 2",
            "derived": {
                "h_total": "2 * n - 2",
                "o_total": "2 * m - 1",
                "w_h1": "2 * n",
                "w_o1": "2 * m",
                "w_h2": "2 * n - 1",
                "w_o2": "2 * m - 2",
            },
        }
        spec["final_answer_template"] = "$ {h_total} $ 个 $ \\text{H} $ 原子和 $ {o_total} $ 个 $ \\text{O} $ 原子"
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["action_zh"] = "两分子氨基酸脱水缩合生成 1 分子二肽并脱去 1 分子 $\\text{H}_2\\text{O}$，故 $\\text{H}$ 原子总数为 $ 2\\times{n} - 2 = {h_total} $。"
        s1["why_zh"] = "每形成 1 个肽键脱去 1 分子 $\\text{H}_2\\text{O}$（含 2 个 H 原子）。"
        s1["expected_answer"] = "{h_total}"
        s1["distractor_misconceptions"] = {"{w_h1}": "hc_amide_hydrolysis_medium"}
        s1["hints"][0]["text_zh"] = "两分子氨基酸缩合为链状二肽时脱去 1 分子 $\\text{H}_2\\text{O}$。"
        s1["hints"][1]["sub_expected"] = "2n - 2"
        s1["hints"][1]["sub_options"] = ["2n - 2", "2n"]
        s1["hints"][2]["text_zh"] = "二肽中 $\\text{H}$ 原子总数为 $ {h_total} $。"

        s2["action_zh"] = "脱去 1 分子 $\\text{H}_2\\text{O}$ 减少 1 个 $\\text{O}$ 原子，故 $\\text{O}$ 原子总数为 $ 2\\times{m} - 1 = {o_total} $。"
        s2["why_zh"] = "每脱去 1 分子 $\\text{H}_2\\text{O}$ 减少 1 个 $\\text{O}$ 原子。"
        s2["expected_answer"] = "{o_total}"
        s2["distractor_misconceptions"] = {"{w_o1}": "hc_sugar_polymer_isomer_err"}
        s2["hints"][0]["text_zh"] = "1 分子水含 1 个氧原子，需从 $2m$ 中扣除。"
        s2["hints"][1]["sub_expected"] = "2m - 1"
        s2["hints"][1]["sub_options"] = ["2m - 1", "2m"]
        s2["hints"][2]["text_zh"] = "二肽中 $\\text{O}$ 原子总数为 $ {o_total} $。"

        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {h_total} $ 个 $ \\text{H} $ 原子和 $ {o_total} $ 个 $ \\text{O} $ 原子", "answer_value": "{h_total} H, {o_total} O", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w_h1} $ 个 $ \\text{H} $ 原子和 $ {w_o1} $ 个 $ \\text{O} $ 原子", "answer_value": "{w_h1} H, {w_o1} O", "misconception_code": "hc_amide_hydrolysis_medium"},
            {"is_correct": False, "text_zh": "$ {w_h2} $ 个 $ \\text{H} $ 原子和 $ {o_total} $ 个 $ \\text{O} $ 原子", "answer_value": "{w_h2} H, {o_total} O", "misconception_code": "hc_sugar_polymer_isomer_err"},
            {"is_correct": False, "text_zh": "$ {h_total} $ 个 $ \\text{H} $ 原子和 $ {w_o2} $ 个 $ \\text{O} $ 原子", "answer_value": "{h_total} H, {w_o2} O", "misconception_code": "hc_hcho_silver_ratio_err"},
        ]
        spec["unseen_transfer"] = {
            "angle": "cyclic_dipeptide_transfer",
            "stem_zh": "若两分子甘氨酸（$\\text{C}_2\\text{H}_5\\text{NO}_2$）脱水缩合形成环状二肽，则脱去水分子数与环二肽中氧原子数分别为多少？",
            "expected_answer": "脱去 2 分子水，环二肽含 2 个氧原子",
            "action_zh": "形成环二肽共生成 2 个肽键并脱去 2 分子 $\\text{H}_2\\text{O}$，故氧原子数为 $2 \\times 2 - 2 = 2$。",
            "why_zh": "环二肽比链状二肽多形成 1 个肽键，多脱去 1 分子水。",
        }
        return spec

    if kid == "h_chem.u13.t05.s2":
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "m": [10, 20, 30, 40],
                "c": [0.1, 0.2, 0.3],
                "v": [20, 30, 40, 50],
            },
            "constraint": "m > 0 and c > 0 and v > 0",
            "derived": {
                "n": "round(c * v / 1000, 6)",
                "m_cl2": "round(0.5 * c * v / 1000 * 71, 4)",
                "pct": "round((0.5 * c * v / 1000 * 71) / m * 100, 2)",
                "w1": "round((c * v / 1000 * 71) / m * 100, 2)",
                "w2": "round((0.5 * c * v / 1000 * 35.5) / m * 100, 2)",
                "w3": "round((0.5 * c * v / 1000 * 71) / (m * 10) * 100, 2)",
            },
        }
        spec["stem_zh_template"] = (
            "某含有效氯样品 $ {m}\\text{ g} $ 溶于水并加入过量 $ \\text{KI} $ 酸化，用 $ {c}\\text{ mol/L} $ 的 $ \\text{Na}_2\\text{S}_2\\text{O}_3 $ 标准液滴定析出的 $ \\text{I}_2 $，"
            "消耗标准液体积为 $ {v}\\text{ mL} $（关系式：$\\text{Cl}_2 \\sim \\text{I}_2 \\sim 2\\text{Na}_2\\text{S}_2\\text{O}_3$，$M(\\text{Cl}_2) = 71\\text{ g/mol}$）。请计算样品中有效氯的质量分数（$ \\% $，保留两位小数）。"
        )
        spec["final_answer_template"] = "{pct} %"
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["action_zh"] = "$ n(\\text{Na}_2\\text{S}_2\\text{O}_3) = {c} \\times {v} / 1000 = {n}\\text{ mol} $。"
        s1["distractor_misconceptions"] = {"{pct}": "hc_titration_vol_dir_err"}
        s2["action_zh"] = "$ \\text{Cl}_2 \\sim 2\\text{Na}_2\\text{S}_2\\text{O}_3 $，有效氯质量 $m(\\text{Cl}_2)={m_cl2}\\text{ g}$，百分含量 $ w = \\frac{{m_cl2}}{{m}} \\times 100\\% = {pct}\\% $。"
        s2["why_zh"] = "由电子守恒关系式算得有效氯物质的量，乘以 $M(\\text{Cl}_2)=71\\text{ g/mol}$ 后除以样品质量。"
        s2["expected_answer"] = "{pct}"
        s2["distractor_misconceptions"] = {"{w1}": "hc_limiting_reagent_miss"}
        s2["hints"][0]["text_zh"] = "利用关系式 $\\text{Cl}_2 \\sim 2\\text{Na}_2\\text{S}_2\\text{O}_3$ 换算 $\\text{Cl}_2$ 的物质的量。"
        s2["hints"][1]["text_zh"] = "滴定消耗 2 mol $\\text{Na}_2\\text{S}_2\\text{O}_3$ 对应多少 mol 有效氯（$\\text{Cl}_2$）？"
        s2["hints"][1]["sub_expected"] = "1 mol"
        s2["hints"][1]["sub_options"] = ["1 mol", "2 mol", "0.5 mol"]
        s2["hints"][2]["text_zh"] = "有效氯质量分数为 $ {pct}\\% $。"
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {pct}\\% $", "answer_value": "{pct} %", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1}\\% $", "answer_value": "{w1} %", "misconception_code": "hc_titration_vol_dir_err"},
            {"is_correct": False, "text_zh": "$ {w2}\\% $", "answer_value": "{w2} %", "misconception_code": "hc_limiting_reagent_miss"},
            {"is_correct": False, "text_zh": "$ {w3}\\% $", "answer_value": "{w3} %", "misconception_code": "hc_airtight_check_err"},
        ]
        return spec

    # ---------------- h_bio repairs ----------------
    if kid == "h_bio.u01.t06.s2":
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "n": [5, 6, 7, 8, 9],
                "m": [1, 2, 3],
                "r": [1, 2, 3],
            },
            "constraint": "n >= 5 and m >= 1 and r >= 1 and n > m",
            "derived": {
                "peptide_bonds": "n - m",
                "water_removed": "n - m",
                "free_aminos": "m",
                "free_carboxyls": "m",
                "molecular_weight": "128 * n - 18 * (n - m) - 2 * r",
                "w_no_r": "128 * n - 18 * (n - m)",
                "w_wrong_bond": "128 * n - 18 * n - 2 * r",
                "w_wrong_h": "128 * n - 18 * (n - m) - r",
            },
        }
        spec["stem_zh_template"] = (
            "已知一条直链多肽由 $ {n} $ 个氨基酸（平均相对分子质量为 $ 128 $）组成，含有 $ {m} $ 条肽链和 $ {r} $ 个二硫键（$-\\text{S}-\\text{S}-$），"
            "请分步计算该多肽的肽键数（等于脱去水分子数）及该多肽的相对分子质量。"
        )
        spec["final_answer_template"] = "{molecular_weight}"
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["action_zh"] = "肽键数和脱去水分子数均为 $ n - m = {peptide_bonds} $。"
        s1["expected_answer"] = "{peptide_bonds}"
        s1["distractor_misconceptions"] = {"{n}": "hb_peptide_bond_water_err"}
        s1["hints"][2]["text_zh"] = "肽键数和脱去水分子数均为 $ {peptide_bonds} $。"

        s2["prompt_zh"] = "计算该多肽的相对分子质量（填数值）。"
        s2["action_zh"] = "相对分子质量为 $ 128 \\times {n} - 18 \\times ({n} - {m}) - 2 \\times {r} = {molecular_weight} $。"
        s2["why_zh"] = "总分子量等于氨基酸总质量减去脱去水的质量及形成二硫键脱去的氢质量（每个二硫键脱 2 个 H）。"
        s2["expected_answer"] = "{molecular_weight}"
        s2["distractor_misconceptions"] = {"{w_no_r}": "hb_amino_r_group_atom_omit"}
        s2["hints"][0]["text_zh"] = "计算相对分子质量需扣除脱去水分子质量与二硫键脱氢质量。"
        s2["hints"][2]["text_zh"] = "该多肽的相对分子质量为 $ {molecular_weight} $。"

        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "{molecular_weight}", "answer_value": "{molecular_weight}", "misconception_code": None},
            {"is_correct": False, "text_zh": "{w_no_r}", "answer_value": "{w_no_r}", "misconception_code": "hb_amino_r_group_atom_omit"},
            {"is_correct": False, "text_zh": "{w_wrong_bond}", "answer_value": "{w_wrong_bond}", "misconception_code": "hb_peptide_bond_water_err"},
            {"is_correct": False, "text_zh": "{w_wrong_h}", "answer_value": "{w_wrong_h}", "misconception_code": "hb_prokaryote_virus_mix"},
        ]
        spec["unseen_transfer"] = {
            "angle": "cyclic_peptide_transfer",
            "stem_zh": "若由 $ {n} $ 个氨基酸（平均相对分子质量为 128）脱水缩合形成 1 条环肽，含 $ {r} $ 个二硫键，则形成过程中脱去水分子数是多少？",
            "expected_answer": "{n}",
            "action_zh": "环肽的肽键数和脱去水分子数均等于氨基酸数 $ {n} $。",
            "why_zh": "环肽首尾相连成闭环，比链状单肽多脱 1 分子水。",
        }
        return spec

    if kid == "h_bio.u01.t06.s3":
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "n": [4, 5, 6, 7, 8],
                "k": [1, 2, 3, 4],
            },
            "constraint": "n >= 4 and k >= 1",
            "derived": {
                "h2o_mass": "18 * n",
                "h_loss": "2 * k",
                "mw": "128 * n - 18 * n - 2 * k",
                "w1": "128 * n - 18 * (n - 1) - 2 * k",
                "w2": "128 * n - 18 * n",
                "w3": "128 * n - 18 * n - k",
            },
        }
        spec["stem_zh_template"] = (
            "已知一个环状多肽含有 $ {n} $ 个氨基酸残基（氨基酸平均相对分子质量为 $ 128 $），且形成了 $ {k} $ 个二硫键（$-\\text{S}-\\text{S}-$），"
            "请分步计算该环状多肽的相对分子质量。"
        )
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["action_zh"] = "环状多肽肽键数等于氨基酸数 $ {n} $，故脱去水的总分子量为 $ 18 \\times {n} = {h2o_mass} $。"
        s1["expected_answer"] = "{h2o_mass}"
        s1["distractor_misconceptions"] = {"{18 * (n - 1)}": "hb_peptide_bond_water_err"}
        s1["hints"][2]["text_zh"] = "环状多肽脱水量为 $ {h2o_mass} $。"

        s2["prompt_zh"] = "计算该环状多肽形成 $ {k} $ 个二硫键脱去的氢原子总分子量（填数值）。"
        s2["action_zh"] = "每形成 1 个二硫键脱去 2 个 H 原子，共减少分子量 $ 2 \\times {k} = {h_loss} $。"
        s2["why_zh"] = "形成 1 个二硫键需从 2 个 $-\\text{SH}$ 中脱去 2 个氢原子。"
        s2["expected_answer"] = "{h_loss}"
        s2["distractor_misconceptions"] = {"{k}": "hb_amino_r_group_atom_omit"}
        s2["hints"][2]["text_zh"] = "二硫键脱氢减少分子量为 $ {h_loss} $。"

        spec["unseen_transfer"] = {
            "angle": "reverse_or_boundary_transfer",
            "stem_zh": "由 $ {n} $ 个氨基酸（平均分子量 128）形成含 $ {k} $ 个二硫键的环状多肽，其相对分子质量是多少？",
            "expected_answer": "{mw}",
            "action_zh": "相对分子质量 $= 128 \\times {n} - 18 \\times {n} - 2 \\times {k} = {mw}$。",
            "why_zh": "环肽脱去 $n$ 分子水，每个二硫键脱去 2 个 H。",
        }
        return spec

    if kid == "h_bio.u02.t03.s2":
        vp = spec["variant_pool"]
        vp["constraint"] = "t >= 5 and r >= 2 and r * t < 100"
        vp["derived"]["r2"] = "2 * r"
        vp["derived"]["rt"] = "r * t"
        vp["derived"]["rt2"] = "2 * r * t"
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["action_zh"] = "内质网膜面积减少 $ {r} \\times {t} = {rt} $ 单位。"
        s1["expected_answer"] = "{rt}"
        s1["distractor_misconceptions"] = {"{rt2}": "hb_secretory_membrane_area_err"}
        s1["hints"][1]["sub_options"] = ["$ {r} $ 单位/分钟", "$ {r2} $ 单位/分钟"]
        s1["hints"][2]["text_zh"] = "内质网膜面积减少 $ {rt} $ 单位。"
        s2["action_zh"] = "细胞膜面积增加 $ {r} \\times {t} = {rt} $ 单位。"
        s2["expected_answer"] = "{rt}"
        s2["distractor_misconceptions"] = {"0": "hb_graph_axis_unit_misread"}
        s2["hints"][2]["text_zh"] = "细胞膜面积增加 $ {rt} $ 单位。"
        spec["unseen_transfer"]["action_zh"] = "细胞膜面积增加 $ {r} \\times {t} = {rt} $ 单位，最终面积为 $ 100 + {rt} = {cell} $ 单位。"
        return spec

    if kid == "h_bio.u03.t07.s2":
        sc4 = spec["variant_pool"]["scenarios"][4]
        sc4["ok"] = "卡尔文 $^{14}\\text{C}$ 实验和鲁宾-卡门 $^{18}\\text{O}$ 实验的结合分别揭示了光合作用的碳转移路径与 $\\text{O}_2$ 来自水"
        sc4["w1"] = "卡尔文 $^{14}\\text{C}$ 实验和鲁宾-卡门 $^{18}\\text{O}$ 实验均证明释放的 $\\text{O}_2$ 来自 $\\text{CO}_2$"
        sc4["w2"] = "卡尔文 $^{14}\\text{C}$ 实验和鲁宾-卡门 $^{18}\\text{O}$ 实验证明暗反应可独立于光反应长期进行"
        return spec

    if kid == "h_bio.u03.t08.s3":
        vp = spec["variant_pool"]
        vp["constraint"] = (
            "light_bottle_oxygen > initial_oxygen and initial_oxygen > dark_bottle_oxygen "
            "and light_half_weight > initial_weight and initial_weight > dark_half_weight "
            "and (light_bottle_oxygen - initial_oxygen) != (initial_oxygen - dark_bottle_oxygen) "
            "and (light_half_weight - initial_weight) != (initial_weight - dark_half_weight)"
        )
        vp["derived"] = {
            "total_photosynthesis_bottle": "light_bottle_oxygen - dark_bottle_oxygen",
            "total_photosynthesis_half": "light_half_weight - dark_half_weight",
            "w1": "light_bottle_oxygen - initial_oxygen",
            "w2": "light_half_weight - initial_weight - (initial_weight - dark_half_weight)",
            "w3": "initial_oxygen - dark_bottle_oxygen",
            "net_half": "light_half_weight - initial_weight",
            "resp_half": "initial_weight - dark_half_weight",
            "bottle_wrong": "light_bottle_oxygen - initial_oxygen - (initial_oxygen - dark_bottle_oxygen)",
        }
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["action_zh"] = "总光合作用速率 = 净光合速率 + 呼吸速率 = (光照瓶溶氧量 - 初始瓶溶氧量) + (初始瓶溶氧量 - 暗瓶溶氧量) = 光照瓶溶氧量 - 暗瓶溶氧量 = {total_photosynthesis_bottle} mg/L。"
        s1["why_zh"] = "光照瓶测定净光合速率（光合作氧 - 呼吸耗氧），暗瓶测定呼吸速率（初始溶氧 - 暗瓶溶氧），两者相加即为总光合作用速率。"
        s2["action_zh"] = "总光合作用速率 = (光照半叶干重 - 初始叶片干重) + (初始叶片干重 - 暗遮光半叶干重) = 光照半叶干重 - 暗遮光半叶干重 = {total_photosynthesis_half} g。"
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ {total_photosynthesis_bottle} $ mg/L (黑白瓶法), $ {total_photosynthesis_half} $ g (半叶法)", "answer_value": "{total_photosynthesis_bottle},{total_photosynthesis_half}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ {w1} $ mg/L (黑白瓶法), $ {net_half} $ g (半叶法)", "answer_value": "{w1},{net_half}", "misconception_code": "hb_half_leaf_dark_light_calc"},
            {"is_correct": False, "text_zh": "$ {bottle_wrong} $ mg/L (黑白瓶法), $ {w2} $ g (半叶法)", "answer_value": "{bottle_wrong},{w2}", "misconception_code": "hb_net_vs_gross_photo"},
            {"is_correct": False, "text_zh": "$ {w3} $ mg/L (黑白瓶法), $ {resp_half} $ g (半叶法)", "answer_value": "{w3},{resp_half}", "misconception_code": "hb_yeast_exp_naoh_co2_trap"},
        ]
        spec["unseen_transfer"] = {
            "angle": "net_vs_gross_transfer",
            "stem_zh": "使用黑白瓶法测定水生藻类光合作用速率时，若光照瓶溶氧量为 $ {light_bottle_oxygen} $ mg/L，初始瓶溶氧量为 $ {initial_oxygen} $ mg/L，暗瓶溶氧量为 $ {dark_bottle_oxygen} $ mg/L，仅计算光照瓶溶氧量与初始瓶溶氧量的差值，得到的是净光合还是总光合？数值为多少？",
            "expected_answer": "{w1}",
            "action_zh": "光照瓶溶氧量减去初始瓶溶氧量等于 $ {w1} $ mg/L，代表净光合作用速率。",
            "why_zh": "总光合需加上暗瓶呼吸消耗量（初始 - 暗瓶），只减初始得到净光合。",
        }
        return spec

    if kid == "h_bio.u05.t07.s2":
        vp = spec["variant_pool"]
        vp["params"] = {"n": [1], "m": [1, 2, 3, 4, 5]}
        vp["constraint"] = "n == 1 and m >= 1"
        vp["derived"] = {
            "min_single": "2 * m",
            "max_single": "4 * m",
            "min_marked": "4 * m",
            "max_marked": "8 * m",
            "w1": "m",
            "w2": "6 * m",
            "w3": "16 * m",
        }
        spec["stem_zh_template"] = (
            "一个精原细胞先进行 $ {n} $ 次有丝分裂，再进行 1 次减数分裂产生 8 个精细胞。假设该精原细胞中有 $ {m} $ 对同源染色体的 DNA 双链被 $^{15}\\text{N}$ 标记并在 $^{14}\\text{N}$ 培养基中完成上述分裂（不考虑交叉互换），请推导出最终带标记精细胞数的区间。"
        )
        s1, s2 = spec["steps"][0], spec["steps"][1]
        s1["action_zh"] = "单个次级/初级精母细胞分支所产 4 个精细胞中，带标记的精细胞数区间为 $ [{min_single}, {max_single}] $。"
        s1["expected_answer"] = "[{min_single}, {max_single}]"
        s1["distractor_misconceptions"] = {"[{w1}, {w1}]": "hb_division_isotope_track_err"}
        s1["hints"][2]["text_zh"] = "单个分支所产 4 个精细胞中，带标记的精细胞数区间为 $ [{min_single}, {max_single}] $。"

        s2["action_zh"] = "追踪全部 8 个精细胞时，带标记的精细胞数区间为 $ [{min_marked}, {max_marked}] $。"
        s2["expected_answer"] = "[{min_marked}, {max_marked}]"
        s2["distractor_misconceptions"] = {"[{w2}, {w2}]": "hb_mitosis_meiosis_count"}
        s2["hints"][2]["text_zh"] = "追踪全部 8 个精细胞时，带标记的精细胞数区间为 $ [{min_marked}, {max_marked}] $。"

        spec["unseen_transfer"]["action_zh"] = "追踪全部 8 个精细胞时，带标记的精细胞数区间为 $ [{min_marked}, {max_marked}] $。"
        return spec

    if kid == "h_bio.u06.t06.s2":
        # Random mating in Aa:aa = k:m with AA lethal:
        # p(A) = k / (2*(k+m)), p(a) = (k+2m) / (2*(k+m))
        # Before lethality (common denominator 4*(k+m)^2):
        #   AA = k^2, Aa = 2*k*(k+2m), aa = (k+2m)^2
        # Survivors F1: den_f1 = (k+2m)*(3k+2m); Aa_F1 = 2k/(3k+2m), aa_F1 = (k+2m)/(3k+2m)
        # Random mating of F1 survivors again (F2 after AA lethality):
        #   p'(A) = k/(3k+2m), p'(a) = (2k+2m)/(3k+2m)
        #   AA_F2 = k^2, Aa_F2 = 2*k*(2k+2m), aa_F2 = (2k+2m)^2
        #   Renormalized F2: Aa_F2 = k/(2k+m), aa_F2 = (k+m)/(2k+m)
        spec["variant_pool"] = {
            "mode": "cartesian",
            "params": {
                "k": [1, 2, 3, 4],
                "m": [1, 2, 3, 4],
            },
            "constraint": "k >= 1 and m >= 1",
            "derived": {
                "f1_den": "3*k + 2*m",
                "f1_aa_num": "k + 2*m",
                "f1_p_a_num": "2*k + 2*m",
                "f1_Aa_num": "2*k",
                "g1": "gcd(2*k, 3*k + 2*m)",
                "f1_Aa_s": "(2*k) // gcd(2*k, 3*k + 2*m)",
                "f1_den_s": "(3*k + 2*m) // gcd(2*k, 3*k + 2*m)",
                "f2_den": "2*k + m",
                "f2_Aa_num": "k",
                "f2_aa_num": "k + m",
                "g2": "gcd(k, 2*k + m)",
                "f2_Aa_s": "k // gcd(k, 2*k + m)",
                "f2_aa_s": "(k + m) // gcd(k, 2*k + m)",
                "f2_den_s": "(2*k + m) // gcd(k, 2*k + m)",
                "w_no_renorm_den": "4*(k+m)**2",
                "w_self_num": "k",
                "w_self_den": "2*(k+m)",
                "k_plus_m": "k + m",
            },
        }
        spec["stem_zh_template"] = (
            "假设在某植物群体中，$ \\text{AA} $ 为显性纯合致死基因型，亲本群体内 $ \\text{Aa} $ 与 $ \\text{aa} $ 的比例为 $ {k}:{m} $。"
            "亲本自由交配产生 F1 代（剔除致死 $ \\text{AA} $），F1 存活个体再次自由交配产生 F2 代（同样剔除 $ \\text{AA} $）。"
            "请分步计算 F1 存活子代中 $ \\text{Aa} $ 的比例，以及 F2 存活子代中 $ \\text{Aa} $ 与 $ \\text{aa} $ 的基因型频率。"
        )
        spec["final_answer_template"] = "$ \\text{Aa} $ 为 $ \\frac{{f2_Aa_s}}{{f2_den_s}} $，$ \\text{aa} $ 为 $ \\frac{{f2_aa_s}}{{f2_den_s}} $"
        spec["steps"] = [
            mp._step(
                1,
                kid,
                "计算亲本自由交配并剔除致死 $ \\text{AA} $ 后，F1 存活子代中 $ \\text{Aa} $ 所占的精确分数。",
                "亲本配子频率 $p(\\text{A}) = \\frac{{k}}{{w_self_den}}$，$p(\\text{a}) = \\frac{{f1_aa_num}}{{w_self_den}}$，剔除 $\\text{AA}$ 后存活 $\\text{Aa}:\\text{aa} = 2k:(k+2m)$，故 F1 存活中 $\\text{Aa} = \\frac{{f1_Aa_s}}{{f1_den_s}}$。",
                "先求配子频率展开自由交配，再将 $\\text{AA}$ 剔除后把分母重归一化。",
                "symbolic",
                "\\frac{{f1_Aa_s}}{{f1_den_s}}",
                "check_lethal_renorm",
                [
                    mp._h1("自由交配必须先算配子频率，致死个体在存活分布分母中必须剔除。"),
                    mp._h2_choice("显性纯合 $\\text{AA}$ 致死时，计算存活 $\\text{Aa}$ 频率的分母应包含 $\\text{AA}$ 吗？", ["不包含，需重归一化", "包含 AA"], "不包含，需重归一化", "check_lethal_renorm"),
                    mp._h3("F1 存活子代中 $\\text{Aa}$ 频率为 $ \\frac{{f1_Aa_s}}{{f1_den_s}} $。"),
                ],
                {"\\frac{{w_self_num}}{{w_self_den}}": "hb_lethal_not_renorm"},
            ),
            mp._step(
                2,
                kid,
                "计算 F1 存活个体再次自由交配后，F2 存活子代中 $ \\text{Aa} $ 的精确分数。",
                "F1 存活配子频率 $p'(\\text{A}) = \\frac{{k}}{{f1_den}}$，$p'(\\text{a}) = \\frac{{f1_p_a_num}}{{f1_den}}$，自由交配并剔除 $\\text{AA}$ 后，F2 存活中 $\\text{Aa} = \\frac{{f2_Aa_s}}{{f2_den_s}}$。",
                "再次自由交配需以 F1 存活子代重新计算配子频率，再次剔除 $\\text{AA}$。",
                "symbolic",
                "\\frac{{f2_Aa_s}}{{f2_den_s}}",
                "check_lethal_renorm",
                [
                    mp._h1("自由交配≠自交，需按存活 F1 的新配子比例展开棋盘格。"),
                    mp._h2_choice("再次自由交配时，应该沿用亲本配子频率还是重算 F1 存活配子频率？", ["重算 F1 存活配子频率", "直接沿用亲本配子频率"], "重算 F1 存活配子频率", "check_lethal_renorm"),
                    mp._h3("F2 存活子代中 $\\text{Aa}$ 频率为 $ \\frac{{f2_Aa_s}}{{f2_den_s}} $。"),
                ],
                {"\\frac{{f1_Aa_s}}{{f1_den_s}}": "hb_selfing_vs_random"},
            ),
        ]
        spec["eedi_choices"] = [
            {"is_correct": True, "text_zh": "$ \\text{Aa} $ 为 $ \\frac{{f2_Aa_s}}{{f2_den_s}} $，$ \\text{aa} $ 为 $ \\frac{{f2_aa_s}}{{f2_den_s}} $", "answer_value": "{f2_Aa_s}/{f2_den_s}, {f2_aa_s}/{f2_den_s}", "misconception_code": None},
            {"is_correct": False, "text_zh": "$ \\text{Aa} $ 为 $ \\frac{{f1_Aa_s}}{{f1_den_s}} $，$ \\text{aa} $ 为 $ \\frac{{f1_aa_num}}{{f1_den}} $", "answer_value": "{f1_Aa_s}/{f1_den_s}, {f1_aa_num}/{f1_den}", "misconception_code": "hb_selfing_vs_random"},
            {"is_correct": False, "text_zh": "$ \\text{Aa} $ 为 $ \\frac{{w_self_num}}{{w_self_den}} $，$ \\text{aa} $ 为 $ \\frac{{m}}{{k_plus_m}} $", "answer_value": "{w_self_num}/{w_self_den}, {m}/{k_plus_m}", "misconception_code": "hb_lethal_not_renorm"},
            {"is_correct": False, "text_zh": "$ \\text{Aa} $ 为 $ \\frac{{f2_Aa_s}}{{w_no_renorm_den}} $，$ \\text{aa} $ 为 $ \\frac{{f2_aa_s}}{{w_no_renorm_den}} $", "answer_value": "{f2_Aa_s}/{w_no_renorm_den}, {f2_aa_s}/{w_no_renorm_den}", "misconception_code": "hb_mendel_hypo_deduct_step_err"},
        ]
        spec["unseen_transfer"] = {
            "angle": "selfing_vs_random_lethal_transfer",
            "stem_zh": "在 $ \\text{AA} $ 显性纯合致死群体中，若 F1 存活个体 $ \\text{Aa}:\\text{aa} = 2:1 $ 改为自交（而非自由交配），求 F2 存活个体中 $ \\text{Aa} $ 的比例。",
            "expected_answer": "1/2",
            "action_zh": "$\\frac{2}{3}\\text{Aa}$ 自交得 $\\frac{2}{3}(\\frac{1}{4}\\text{AA致死} + \\frac{1}{2}\\text{Aa} + \\frac{1}{4}\\text{aa})$，加上 $\\frac{1}{3}\\text{aa}$ 自交，存活总量为 $\\frac{5}{6}$，其中 $\\text{Aa} = \\frac{1}{3}$，比例为 $\\frac{1/3}{5/6} = \\frac{2}{5}$。",
            "why_zh": "自交与自由交配不同，且需剔除 $\\text{AA}$ 后重归一化。",
        }
        # Re-verify unseen_transfer exact value: 2/3 * 1/2 = 1/3 Aa; 2/3 * 1/4 + 1/3 = 1/6 + 1/3 = 1/2 aa; total = 5/6; Aa = (1/3)/(5/6) = 2/5!
        spec["unseen_transfer"]["expected_answer"] = "2/5"
        return spec

    if kid == "h_bio.u06.t11.s3":
        vp = spec["variant_pool"]
        vp["derived"] = {
            "s1_ans": "round(a * (1 - b) + (1 - a) * b, 6)",
            "tot": "round(p * (a * (1 - b) + (1 - a) * b), 4)",
            "w1": "round(p * (a + b), 4)",
            "w2": "round(p * a * (1 - b), 4)",
            "w3": "round(p * (a * (1 - b) + (1 - a) * b) / 2, 4)",
            "w_s1": "round(a + b, 6)",
        }
        s1 = spec["steps"][0]
        s1["expected_answer"] = "{s1_ans}"
        s1["action_zh"] = "只患一种病的概率为 $ {a}(1-{b}) + (1-{a}){b} = {s1_ans} $。"
        s1["distractor_misconceptions"] = {"{w_s1}": "hb_two_trait_cond_prob"}
        s1["hints"][1]["sub_expected"] = "$ a(1-b) + (1-a)b $"
        return spec

    if kid == "h_bio.u06.t12.s3":
        vp = spec["variant_pool"]
        vp["derived"] = {
            "s1_ans": "round(a * (1 - b) + (1 - a) * b, 6)",
            "tot": "round(a * (1 - b) + (1 - a) * b, 6)",
            "w1": "round(2 * a * b, 6)",
            "w2": "round(a + b, 6)",
            "w3": "round(a * b, 6)",
            "w_s1": "round(a + b, 6)",
        }
        s1 = spec["steps"][0]
        s1["expected_answer"] = "{s1_ans}"
        s1["action_zh"] = "分别计算患甲病不患乙病与患乙病不患甲病的概率并相加，得 $ {s1_ans} $。"
        s1["distractor_misconceptions"] = {"{w_s1}": "hb_hw_carrier_denom"}
        spec["unseen_transfer"]["expected_answer"] = "{w3}"
        spec["unseen_transfer"]["action_zh"] = "同时患两种病的概率为 $ {a} \\times {b} = {w3} $。"
        return spec

    if kid == "h_bio.u07.t02.s4":
        vp = spec["variant_pool"]
        vp["params"]["gc_percent"] = [40, 45, 55, 60]
        vp["constraint"] = "gc_percent != 50 and total_bases >= 300 and at_ratio > 0"
        vp["derived"]["gc_count"] = "round(total_bases * gc_percent / 100)"
        vp["derived"]["at_count"] = "total_bases - round(total_bases * gc_percent / 100)"
        vp["derived"]["w1"] = "round(total_bases * (100 - gc_percent) / 100)"
        vp["derived"]["w2"] = "round(total_bases * at_ratio)"
        vp["derived"]["w3"] = "round(total_bases * (1 - at_ratio))"
        s2 = spec["steps"][1]
        s2["hints"][1]["sub_options"] = [
            "$ {total_bases} \\times {gc_percent} / 100 $",
            "$ {total_bases} \\times {at_ratio} $",
        ]
        return spec

    if kid == "h_bio.u07.t12.s2":
        vp = spec["variant_pool"]
        vp["constraint"] = "N >= 100 and AA + Aa <= N and (2 * AA + Aa) != N"
        return spec

    if kid == "h_bio.u08.t09.s2":
        vp = spec["variant_pool"]
        vp["derived"]["n_p1"] = "n + 1"
        vp["derived"]["n_p2"] = "n + 2"
        s2 = spec["steps"][1]
        s2["prompt_zh"] = "初始 TRH 浓度为 $ {k} $ 个单位，经 $ {n} $ 轮分级放大效应后，求最终 TH 浓度（填数值）。"
        s2["action_zh"] = "TSH 浓度为 $ {k} \\times 2^{n_p1} = {tsh} $ 个单位，TH 浓度为 $ {k} \\times 2^{n_p2} = {th} $ 个单位。"
        s2["expected_answer"] = "{th}"
        s2["distractor_misconceptions"] = {"{w3}": "hb_hormone_feedback_err"}
        spec["unseen_transfer"] = {
            "angle": "reverse_feedback_transfer",
            "stem_zh": "给正常实验动物外源注射过量甲状腺激素（TH）后，其体内下丘脑分泌的 TRH 与垂体分泌的 TSH 含量会如何变化？",
            "expected_answer": "TRH 和 TSH 分泌均减少",
            "action_zh": "血中 TH 浓度升高通过负反馈抑制下丘脑和垂体的分泌活动，使 TRH 与 TSH 均减少。",
            "why_zh": "甲状腺激素对下丘脑与垂体存在负反馈调节。",
        }
        return spec

    if kid == "h_bio.u08.t09.s3":
        sc3 = spec["variant_pool"]["scenarios"][3]
        sc3["w1"] = "认为甲状腺本身病变，TH 分泌过多，TSH 反馈性升高"
        sc4 = spec["variant_pool"]["scenarios"][4]
        sc4["w1"] = "认为下丘脑或垂体分泌完全不受甲状腺激素负反馈调节"
        sc4["w2"] = "认为单一化验结果即可排除一切内分泌节律波动影响"
        return spec

    if kid == "h_bio.u08.t11.s2":
        sc3 = spec["variant_pool"]["scenarios"][3]
        sc3["w1"] = "内环境成分包括血浆、组织液和细胞内液，但不包括淋巴液"
        return spec

    if kid == "h_bio.u09.t06.s2":
        # Handled by _dedup_hint2_and_step_options as well, explicitly set clean distinct options
        spec["steps"][0]["hints"][1]["sub_options"] = [
            "低浓度促进，高浓度抑制",
            "低浓度抑制，高浓度促进",
            "各浓度均促进",
        ]
        return spec

    if kid == "h_bio.u10.t07.s2":
        vp = spec["variant_pool"]
        vp["constraint"] = "A >= 100 and R >= 20 and G >= 10 and G != R and (A - R - G) > 0"
        return spec

    return spec


def sanitize_cb_seed_spec(
    raw_spec: dict[str, Any],
    atlas_meta: dict[str, dict[str, Any]],
    *,
    is_union_target: bool = False,
) -> dict[str, Any]:
    """Deterministically clean and repair an upstream h_chem / h_bio S2B seed spec."""
    spec = deepcopy(raw_spec)
    kid = str(spec.get("sub_kc_id") or "").strip()
    spec.setdefault("problem_id", f"bank_{kid.replace('.', '_')}")
    spec.setdefault("atlas_kc_id", kid)
    spec["template_quality"] = "dedicated_verified"
    spec["supports_unseen_transfer"] = True

    if "proof_mode" in spec and "symbolic_proof_mode" not in spec:
        spec["symbolic_proof_mode"] = spec["proof_mode"]
    raw_pm = str(spec.get("symbolic_proof_mode") or "sympy_proved").strip()
    spec["symbolic_proof_mode"] = _PROOF_MODE_MAP.get(raw_pm, raw_pm)

    spec = _strip_mathjax_css_nested(spec)
    spec = _unescape_triple_brace_subsup_nested(spec)
    _cleanup_format_specs_and_floats(spec)

    spec = _fix_specific_cb_seed_defects(spec)
    mp._normalize_scenario_dicts(spec)
    _dedup_hint2_and_step_options(spec)
    mp._normalize_step_hints(spec.get("steps") or [], kid)

    spec = mp._sanitize_nested(spec)
    mp._protect_latex_param_collisions(spec)
    mp._normalize_variant_pool(spec)

    if is_union_target and kid in atlas_meta:
        mp._ensure_union_misconceptions(spec, atlas_meta[kid])

    mp._upgrade_upstream_unseen_transfer(
        kid,
        spec,
        atlas_meta,
        is_union_target=is_union_target,
    )
    mp._brace_protect_subsup_params(spec)
    return spec


# ---------------------------------------------------------------------------
# Extra Ingestion Gate: h_chem Equation Balance Self-Check
# ---------------------------------------------------------------------------


def _extract_chem_eq_candidates(text: str) -> list[str]:
    """Extract genuine chemical equation spans from a string, skipping algebraic/organic C=C/polymer formulas."""
    s = str(text or "").strip()
    if not s or _POLYMER_EQ_RE.search(s):
        return []
    candidates: list[str] = []
    if "$" in s:
        parts = s.split("$")
        for idx in range(1, len(parts), 2):
            seg = parts[idx].strip()
            if not seg or _THERMO_FORMULA_RE.search(seg) or _POLYMER_EQ_RE.search(seg):
                continue
            if _CHEM_ARROW_OP_RE.search(seg) or (
                "=" in seg and "+" in seg and _is_unlabeled_chem_equation(seg)
            ):
                candidates.append(seg)
    elif _CHEM_ARROW_OP_RE.search(s) and not _THERMO_FORMULA_RE.search(s):
        candidates.append(s)
    return candidates


def _check_hchem_equations_integrity(
    kid: str,
    spec: dict[str, Any],
    insts: list[StepScaffoldProblemSpec | None],
) -> list[str]:
    """Verify chemical equations in scenarios / final_answer / steps even for rubric_and_audit / choice specs."""
    if not kid.startswith("h_chem."):
        return []
    errs: list[str] = []
    steps = spec.get("steps") or []
    checkers = {str(st.get("checker") or "").split(".")[-1] for st in steps}
    is_eq_checker = bool(checkers & _HCHEM_EQ_CHECKERS)

    # Check raw scenario['ok'] (even if choice/rubric)
    vp = spec.get("variant_pool")
    if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
        for idx, sc in enumerate(vp["scenarios"]):
            if not isinstance(sc, dict):
                continue
            ok_str = str(sc.get("ok") or "")
            for eq in _extract_chem_eq_candidates(ok_str):
                if "{" in eq and "{" in re.sub(
                    r"\\(?:text|mathrm|mathbf|xrightarrow|xleftarrow|frac|dfrac)\{[^{}]*\}|[_^]\{[^{}]*\}",
                    "",
                    eq,
                ):
                    continue
                res = verify_chemical_equation(eq, "", subject_id="h_chem")
                if not res.passed:
                    errs.append(
                        f"h_chem equation gate failed on {kid} scenarios[{idx}].ok ({res.misconception_code}): {eq!r}"
                    )
                    return errs

    # Check instantiated final_answer and steps for equation checkers (or any explicit arrow equation)
    for seed_idx, inst in enumerate(insts[:10]):
        if inst is None:
            continue
        texts_to_check: list[tuple[str, str]] = [("final_answer", inst.final_answer)]
        for st in inst.steps:
            if is_eq_checker or st.answer_type in {"symbolic", "equation"}:
                texts_to_check.append((f"{st.step_id}.expected_answer", st.expected_answer))
        for fld, val in texts_to_check:
            for eq in _extract_chem_eq_candidates(val):
                # Skip combined thermochem text with \Delta H handled by check_thermochem_hess
                if any(tag in eq for tag in ("(s)", "(l)", "(g)", "(aq)")) and "kJ" in val:
                    res = check_thermochem_hess(val, val, subject_id="h_chem")
                else:
                    res = verify_chemical_equation(eq, "", subject_id="h_chem")
                if not res.passed:
                    errs.append(
                        f"h_chem equation gate failed on {kid} seed={seed_idx} {fld} ({res.misconception_code}): {eq!r}"
                    )
                    return errs
    return errs


def _cached_grade_step(
    *,
    expected_answer: str,
    user_answer: str,
    answer_type: str,
    options: list[str] | dict[str, str],
    distractor_misconceptions: dict[str, str],
    step_checker: str,
    kc_default_checker: str,
    kc_default_plugin: str,
    subject_id: str,
    prompt_zh: str,
    quantity_kind: str = "default",
    enforce_target_unit: bool = False,
    unit_suffix: str | None = None,
    grade_cache: dict[tuple[Any, ...], Any] | None = None,
) -> Any:
    if grade_cache is None:
        return _grade_step_answer(
            expected_answer=expected_answer,
            user_answer=user_answer,
            answer_type=answer_type,
            options=options,
            distractor_misconceptions=distractor_misconceptions,
            step_checker=step_checker,
            kc_default_checker=kc_default_checker,
            kc_default_plugin=kc_default_plugin,
            subject_id=subject_id,
            prompt_zh=prompt_zh,
            language="zh",
            quantity_kind=quantity_kind,
            enforce_target_unit=enforce_target_unit,
            unit_suffix=unit_suffix,
        )
    opts_key = (
        tuple(sorted((str(k), str(v)) for k, v in options.items()))
        if isinstance(options, dict)
        else tuple(str(x) for x in (options or []))
    )
    dm_key = tuple(sorted((str(k), str(v)) for k, v in (distractor_misconceptions or {}).items()))
    key = (
        expected_answer,
        user_answer,
        answer_type,
        opts_key,
        dm_key,
        step_checker,
        kc_default_checker,
        kc_default_plugin,
        subject_id,
        prompt_zh,
        quantity_kind,
        enforce_target_unit,
        unit_suffix,
    )
    if key not in grade_cache:
        grade_cache[key] = _grade_step_answer(
            expected_answer=expected_answer,
            user_answer=user_answer,
            answer_type=answer_type,
            options=options,
            distractor_misconceptions=distractor_misconceptions,
            step_checker=step_checker,
            kc_default_checker=kc_default_checker,
            kc_default_plugin=kc_default_plugin,
            subject_id=subject_id,
            prompt_zh=prompt_zh,
            language="zh",
            quantity_kind=quantity_kind,
            enforce_target_unit=enforce_target_unit,
            unit_suffix=unit_suffix,
        )
    return grade_cache[key]


def _check_cb_inst_runtime_integrity(
    kid: str,
    inst: StepScaffoldProblemSpec,
    kc: Any,
    *,
    mode_label: str,
    seed_label: int | str,
    grade_cache: dict[tuple[Any, ...], Any] | None = None,
) -> list[str]:
    """Verify no option collisions, hint2 collisions, POS_GRADE_FAIL, or DISTRACTOR_FP on an instantiated spec."""
    errs: list[str] = []
    kc_checker = str((kc.verifier_binding or {}).get("checker") or "")
    kc_plugin = str((kc.verifier_binding or {}).get("plugin") or "")

    for st in inst.steps:
        if isinstance(st.options, dict) and st.options:
            vals = [str(v).strip() for v in st.options.values()]
            if any(not v for v in vals) or len(vals) != len(set(vals)):
                errs.append(
                    f"{mode_label} seed={seed_label} {kid}.{st.step_id}: duplicate/empty step options {vals}"
                )
                return errs
        elif isinstance(st.options, list) and st.options:
            vals = [str(v).strip() for v in st.options]
            if any(not v for v in vals) or len(vals) != len(set(vals)):
                errs.append(
                    f"{mode_label} seed={seed_label} {kid}.{st.step_id}: duplicate/empty step options {vals}"
                )
                return errs

        for h in st.hints:
            if h.level != 2:
                continue
            if isinstance(h.sub_options, dict) and h.sub_options:
                hvals = [str(v).strip() for v in h.sub_options.values()]
                if any(not v for v in hvals) or len(hvals) != len(set(hvals)):
                    errs.append(
                        f"{mode_label} seed={seed_label} {kid}.{st.step_id}: duplicate hint2 sub_options {hvals}"
                    )
                    return errs
                keys = {str(k).strip().upper() for k in h.sub_options}
                for k, v in h.sub_options.items():
                    vs = str(v).strip().upper()
                    if vs in keys and vs != str(k).strip().upper():
                        errs.append(
                            f"{mode_label} seed={seed_label} {kid}.{st.step_id}: hint2 sub_options value collides with key"
                        )
                        return errs
            elif isinstance(h.sub_options, list) and h.sub_options:
                hvals = [str(v).strip() for v in h.sub_options]
                if any(not v for v in hvals) or len(hvals) != len(set(hvals)):
                    errs.append(
                        f"{mode_label} seed={seed_label} {kid}.{st.step_id}: duplicate hint2 sub_options {hvals}"
                    )
                    return errs
                keys = {chr(65 + i) for i in range(len(hvals))}
                for i, vs_raw in enumerate(hvals):
                    vs = vs_raw.upper()
                    if vs in keys and vs != chr(65 + i):
                        errs.append(
                            f"{mode_label} seed={seed_label} {kid}.{st.step_id}: hint2 sub_options value collides with key"
                        )
                        return errs
            if h.sub_expected:
                h_at = str(h.sub_answer_type or ("choice" if h.sub_options else "short"))
                hg = _cached_grade_step(
                    expected_answer=h.sub_expected,
                    user_answer=h.sub_expected,
                    answer_type=h_at,
                    options=h.sub_options or {},
                    distractor_misconceptions={},
                    step_checker=h.sub_checker or "",
                    kc_default_checker=kc_checker,
                    kc_default_plugin=kc_plugin,
                    subject_id=inst.subject_id,
                    prompt_zh=h.prompt_zh,
                    grade_cache=grade_cache,
                )
                if not hg.is_correct:
                    errs.append(
                        f"{mode_label} seed={seed_label} {kid}.{st.step_id}: hint2 self-grade failed for {h.sub_expected!r}"
                    )
                    return errs
                if isinstance(h.sub_options, (dict, list)) and h.sub_options:
                    cands = (
                        [str(k) for k in h.sub_options]
                        if isinstance(h.sub_options, dict)
                        else [str(x) for x in h.sub_options]
                    )
                    pass_cnt = sum(
                        1
                        for c in cands
                        if _cached_grade_step(
                            expected_answer=h.sub_expected,
                            user_answer=c,
                            answer_type=h_at,
                            options=h.sub_options,
                            distractor_misconceptions={},
                            step_checker=h.sub_checker or "",
                            kc_default_checker=kc_checker,
                            kc_default_plugin=kc_plugin,
                            subject_id=inst.subject_id,
                            prompt_zh=h.prompt_zh,
                            grade_cache=grade_cache,
                        ).is_correct
                    )
                    if pass_cnt != 1:
                        errs.append(
                            f"{mode_label} seed={seed_label} {kid}.{st.step_id}: hint2 grading pass_cnt={pass_cnt} != 1"
                        )
                        return errs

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
                return errs

        g = _cached_grade_step(
            expected_answer=st.expected_answer,
            user_answer=st.expected_answer,
            answer_type=st.answer_type or "short",
            options=st.options,
            distractor_misconceptions=st.distractor_misconceptions,
            step_checker=st.checker,
            kc_default_checker=kc_checker,
            kc_default_plugin=kc_plugin,
            subject_id=inst.subject_id,
            prompt_zh=st.prompt_zh,
            quantity_kind=st.quantity_kind,
            enforce_target_unit=st.enforce_target_unit,
            unit_suffix=st.unit_suffix,
            grade_cache=grade_cache,
        )
        if not g.is_correct:
            errs.append(
                f"{mode_label} seed={seed_label} {kid}.{st.step_id}: "
                f"POS_GRADE_FAIL expected={st.expected_answer!r} (tier={g.grading_tier}, mc={g.misconception_code!r})"
            )
            return errs

        if isinstance(st.options, dict) and st.options:
            for ok, ov in st.options.items():
                ok_s = str(ok).strip()
                if ok_s.upper() == exp_raw.upper() or str(ov).strip() == exp_raw:
                    continue
                for probe_ans in (ok_s, str(ov).strip()):
                    gd = _cached_grade_step(
                        expected_answer=st.expected_answer,
                        user_answer=probe_ans,
                        answer_type=st.answer_type or "short",
                        options=st.options,
                        distractor_misconceptions=st.distractor_misconceptions,
                        step_checker=st.checker,
                        kc_default_checker=kc_checker,
                        kc_default_plugin=kc_plugin,
                        subject_id=inst.subject_id,
                        prompt_zh=st.prompt_zh,
                        quantity_kind=st.quantity_kind,
                        enforce_target_unit=st.enforce_target_unit,
                        unit_suffix=st.unit_suffix,
                        grade_cache=grade_cache,
                    )
                    if gd.is_correct:
                        errs.append(
                            f"{mode_label} seed={seed_label} {kid}.{st.step_id}: "
                            f"DISTRACTOR_FP option {ok_s!r} ({probe_ans!r}) accepted as correct"
                        )
                        return errs
        elif st.answer_type in {"numeric", "symbolic", "equation"} and st.distractor_misconceptions:
            for dk in st.distractor_misconceptions:
                d_txt = str(dk).strip()
                if not d_txt:
                    continue
                gd = _cached_grade_step(
                    expected_answer=st.expected_answer,
                    user_answer=d_txt,
                    answer_type=st.answer_type or "short",
                    options=st.options,
                    distractor_misconceptions=st.distractor_misconceptions,
                    step_checker=st.checker,
                    kc_default_checker=kc_checker,
                    kc_default_plugin=kc_plugin,
                    subject_id=inst.subject_id,
                    prompt_zh=st.prompt_zh,
                    quantity_kind=st.quantity_kind,
                    enforce_target_unit=st.enforce_target_unit,
                    unit_suffix=st.unit_suffix,
                    grade_cache=grade_cache,
                )
                if gd.is_correct:
                    errs.append(
                        f"{mode_label} seed={seed_label} {kid}.{st.step_id}: "
                        f"DISTRACTOR_FP distractor {d_txt!r} accepted as correct against {st.expected_answer!r}"
                    )
                    return errs

    if inst.final_options:
        ftexts = [str(o.get("text", "")).strip() for o in inst.final_options]
        if len(ftexts) != len(set(ftexts)):
            errs.append(f"{mode_label} seed={seed_label} {kid}: duplicate final_options {ftexts}")
            return errs
    return errs


def _enumerate_cb_variant_candidates(vp: Any) -> list[dict[str, Any]]:
    if isinstance(vp, list):
        return [dict(x) for x in vp if isinstance(x, dict)]
    if not isinstance(vp, dict):
        return []
    scenarios = vp.get("scenarios")
    vp_params = vp.get("params")
    constraint = vp.get("constraint")
    derived = vp.get("derived")

    sc_list: list[dict[str, Any]] = (
        [s for s in scenarios if isinstance(s, dict)]
        if isinstance(scenarios, list) and scenarios
        else [{}]
    )
    env_list: list[dict[str, Any]] = []
    if isinstance(vp_params, dict) and vp_params:
        str_exprs = {str(k): v for k, v in vp_params.items() if isinstance(v, str)}
        scalar_env = {str(k): v for k, v in vp_params.items() if not isinstance(v, (dict, list, str))}
        list_keys = [
            str(k) for k, v in vp_params.items() if isinstance(v, list) and v and str(k) not in str_exprs
        ]
        combo_iter = itertools.product(*[vp_params[k] for k in list_keys]) if list_keys else iter([()])
        raw_checked = 0
        for sc_item in sc_list:
            for p_tuple in combo_iter:
                raw_checked += 1
                if raw_checked > 5000 and len(env_list) >= 300:
                    break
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
                if len(env_list) >= 300:
                    break
            if list_keys:
                combo_iter = itertools.product(*[vp_params[k] for k in list_keys])
            if len(env_list) >= 300:
                break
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
    return env_list


def _evaluate_cb_full_pool_and_150_seeds(
    kid: str,
    spec: dict[str, Any],
    reg: AtlasRegistry,
    kc: Any,
    gate_runtime: StepScaffoldRuntime,
    *,
    check_seeds: int = 150,
    check_vp_dict: bool = True,
    grade_cache: dict[tuple[Any, ...], Any] | None = None,
) -> list[str]:
    """Check every variant_pool row (if list), valid cartesian combinations, and 0..149 runtime seeds (L1 & L2)."""
    errs: list[str] = []
    slug = reg._normalize_unit_slug(kc.unit_id)
    cache_key = (kc.subject_id, slug)
    had_prev_cache = cache_key in reg._unit_bank_cache
    prev_cache_val = reg._unit_bank_cache.get(cache_key)
    vp = spec.get("variant_pool")
    seen_l1: dict[str, str] = {}
    seen_l2: set[tuple[str, bool]] = set()

    try:
        # 1. If variant_pool is a list (up to 60 rows), check EVERY single row directly
        if isinstance(vp, list) and vp:
            probe = dict(spec)
            for r_idx, row in enumerate(vp):
                probe["variant_pool"] = [row]
                reg._unit_bank_cache[cache_key] = {kid: probe}
                p_row, _ = AtlasRegistry._instantiate_variant_pool(kid, [row], seed=0)
                k_row = json.dumps(p_row, sort_keys=True, ensure_ascii=False, default=str)
                inst = reg.get_sub_kc_bank_spec(kid, seed=0)
                if inst is None:
                    return [f"variant_pool[{r_idx}] on {kid} failed model_validate"]
                seen_l1[k_row] = inst.stem_zh.strip()
                if mp._collect_instantiated_raw_placeholders(inst):
                    return [f"variant_pool[{r_idx}] on {kid} has raw placeholders"]
                t_errs = mp._collect_instantiated_text_integrity_errors(
                    kid, inst, mode_label="vp_row", seed_label=r_idx
                )
                if t_errs:
                    return t_errs[:3]
                p_errs = mp._collect_unexpanded_param_and_domain_errors(
                    kid, probe, inst, mode_label="vp_row", seed_label=r_idx
                )
                if p_errs:
                    return p_errs[:3]
                rt_errs = _check_cb_inst_runtime_integrity(
                    kid, inst, kc, mode_label="vp_row", seed_label=r_idx, grade_cache=grade_cache
                )
                if rt_errs:
                    return rt_errs[:3]
        elif isinstance(vp, dict) and check_vp_dict:
            # Fast collision pre-check across up to 300 valid cartesian candidates without Pydantic overhead
            cands = _enumerate_cb_variant_candidates(vp)
            if cands:
                steps_tmpl = spec.get("steps") or []
                for c_idx, cand in enumerate(cands):
                    derived_map = cand.get("derived") if isinstance(cand.get("derived"), dict) else {}
                    if derived_map:
                        params_c, raw_env_c, ok_d = AtlasRegistry._resolve_variant_derived(derived_map, cand)
                        if not ok_d:
                            return [f"vp_dict_cand[{c_idx}] on {kid} failed derived resolution"]
                    else:
                        params_c, raw_env_c = cand, cand
                    for st_t in steps_tmpl:
                        sid_t = str(st_t.get("step_id") or "")
                        opts_t = st_t.get("options")
                        if isinstance(opts_t, dict) and opts_t:
                            ovals = [
                                AtlasRegistry._format_bank_template_text(str(v), params_c, raw_env_c).strip()
                                for v in opts_t.values()
                            ]
                            if any(not x for x in ovals) or len(ovals) != len(set(ovals)):
                                return [f"vp_dict_cand[{c_idx}] on {kid}.{sid_t}: duplicate step options {ovals}"]
                        for ht in st_t.get("hints") or []:
                            if ht.get("level") == 2 and ht.get("sub_options"):
                                sopts = ht["sub_options"]
                                svals = (
                                    [AtlasRegistry._format_bank_template_text(str(v), params_c, raw_env_c).strip() for v in sopts.values()]
                                    if isinstance(sopts, dict)
                                    else [AtlasRegistry._format_bank_template_text(str(v), params_c, raw_env_c).strip() for v in sopts]
                                )
                                if any(not x for x in svals) or len(svals) != len(set(svals)):
                                    return [f"vp_dict_cand[{c_idx}] on {kid}.{sid_t}: duplicate hint2 sub_options {svals}"]
                        exp_t = AtlasRegistry._format_bank_template_text(
                            str(st_t.get("expected_answer") or ""), params_c, raw_env_c
                        ).strip()
                        dm_t = st_t.get("distractor_misconceptions") or {}
                        for dk_t in dm_t:
                            dk_fmt = AtlasRegistry._format_bank_template_text(str(dk_t), params_c, raw_env_c).strip()
                            if exp_t and (dk_fmt == exp_t or dk_fmt.strip("$ ") == exp_t.strip("$ ")):
                                return [
                                    f"vp_dict_cand[{c_idx}] on {kid}.{sid_t}: expected {exp_t!r} collides with distractor {dk_fmt!r}"
                                ]

        # 2. Check runtime L1 & L2 across seeds 0..check_seeds-1 (deduplicated by instantiated params)
        reg._unit_bank_cache[cache_key] = {kid: spec}
        for s in range(check_seeds):
            p_l1, _ = AtlasRegistry._instantiate_variant_pool(kid, vp, seed=s)
            k_l1 = json.dumps(p_l1, sort_keys=True, ensure_ascii=False, default=str)
            if k_l1 not in seen_l1:
                l1_inst = reg.get_sub_kc_bank_spec(kid, seed=s)
                if l1_inst is None:
                    return [f"L1 seed={s} on {kid} returned None"]
                seen_l1[k_l1] = l1_inst.stem_zh.strip()
                if mp._collect_instantiated_raw_placeholders(l1_inst):
                    return [f"L1 seed={s} on {kid} has raw placeholders"]
                t_errs = mp._collect_instantiated_text_integrity_errors(
                    kid, l1_inst, mode_label="L1(150)", seed_label=s
                )
                if t_errs:
                    return t_errs[:3]
                p_errs = mp._collect_unexpanded_param_and_domain_errors(
                    kid, spec, l1_inst, mode_label="L1(150)", seed_label=s
                )
                if p_errs:
                    return p_errs[:3]
                rt_errs = _check_cb_inst_runtime_integrity(
                    kid, l1_inst, kc, mode_label="L1(150)", seed_label=s, grade_cache=grade_cache
                )
                if rt_errs:
                    return rt_errs[:3]

            p_l2, _ = AtlasRegistry._instantiate_variant_pool(kid, vp, seed=f"{s}:l2")
            k_l2 = json.dumps(p_l2, sort_keys=True, ensure_ascii=False, default=str)
            if k_l2 not in seen_l1:
                l2_bank = reg.get_sub_kc_bank_spec(kid, seed=f"{s}:l2")
                if l2_bank is None:
                    return [f"L2 bank seed={s} on {kid} returned None"]
                seen_l1[k_l2] = l2_bank.stem_zh.strip()
                if mp._collect_instantiated_raw_placeholders(l2_bank):
                    return [f"L2 bank seed={s} on {kid} has raw placeholders"]
                t_errs = mp._collect_instantiated_text_integrity_errors(
                    kid, l2_bank, mode_label="L2_bank(150)", seed_label=s
                )
                if t_errs:
                    return t_errs[:3]
                p_errs = mp._collect_unexpanded_param_and_domain_errors(
                    kid, spec, l2_bank, mode_label="L2_bank(150)", seed_label=s
                )
                if p_errs:
                    return p_errs[:3]
                rt_errs = _check_cb_inst_runtime_integrity(
                    kid, l2_bank, kc, mode_label="L2_bank(150)", seed_label=s, grade_cache=grade_cache
                )
                if rt_errs:
                    return rt_errs[:3]

            same_stem = seen_l1[k_l1] == seen_l1[k_l2]
            l2_dedup_key = ("__UT_FALLBACK__" if same_stem else k_l2, same_stem)
            if l2_dedup_key not in seen_l2:
                seen_l2.add(l2_dedup_key)
                try:
                    l2_rt, _ = gate_runtime._resolve_problem_spec(kid, mode="L2", seed=s)
                except Exception as exc:
                    return [f"L2 _resolve_problem_spec failed on {kid} seed={s}: {exc}"]
                if l2_rt.stem_zh.strip() == seen_l1[k_l1]:
                    return [f"L2 seed={s} on {kid} stem_zh equals L0 stem_zh"]
                if mp._collect_instantiated_raw_placeholders(l2_rt):
                    return [f"L2 seed={s} on {kid} has raw placeholders"]
                t_errs = mp._collect_instantiated_text_integrity_errors(
                    kid, l2_rt, mode_label="L2(150)", seed_label=s
                )
                if t_errs:
                    return t_errs[:3]
                p_errs = mp._collect_unexpanded_param_and_domain_errors(
                    kid, spec, l2_rt, mode_label="L2(150)", seed_label=s
                )
                if p_errs:
                    return p_errs[:3]
                rt_errs = _check_cb_inst_runtime_integrity(
                    kid, l2_rt, kc, mode_label="L2(150)", seed_label=s, grade_cache=grade_cache
                )
                if rt_errs:
                    return rt_errs[:3]
        return errs
    finally:
        if had_prev_cache and prev_cache_val is not None:
            reg._unit_bank_cache[cache_key] = prev_cache_val
        elif not had_prev_cache:
            reg._unit_bank_cache.pop(cache_key, None)


def _prune_cb_variant_pool_strict(
    kid: str,
    spec: dict[str, Any],
    reg: AtlasRegistry,
    kc: Any,
    gate_runtime: StepScaffoldRuntime,
    *,
    full_symbolic: bool,
    is_union: bool,
    grade_cache: dict[tuple[Any, ...], Any] | None = None,
) -> dict[str, Any] | None:
    """Strictly filter variant_pool candidates across QG-1/2/3/5, hint2, eq integrity, POS_GRADE, and DISTRACTOR_FP."""
    candidates = _enumerate_cb_variant_candidates(spec.get("variant_pool"))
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
        if mp._collect_instantiated_text_integrity_errors(kid, inst, mode_label="prune", seed_label=0):
            continue
        if mp._collect_unexpanded_param_and_domain_errors(kid, probe, inst, mode_label="prune", seed_label=0):
            continue
        if _check_hchem_equations_integrity(kid, probe, [inst]):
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
        if _check_cb_inst_runtime_integrity(
            kid, inst, kc, mode_label="prune", seed_label=0, grade_cache=grade_cache
        ):
            continue
        try:
            l0_rt, _ = gate_runtime._resolve_problem_spec(kid, mode="L0", seed=0)
            l2_rt, _ = gate_runtime._resolve_problem_spec(kid, mode="L2", seed=0)
        except Exception:
            continue
        if l2_rt.stem_zh.strip() == l0_rt.stem_zh.strip():
            continue
        if _check_cb_inst_runtime_integrity(
            kid, l0_rt, kc, mode_label="prune_l0", seed_label=0, grade_cache=grade_cache
        ):
            continue
        if _check_cb_inst_runtime_integrity(
            kid, l2_rt, kc, mode_label="prune_l2", seed_label=0, grade_cache=grade_cache
        ):
            continue
        valid.append(cand)
        distinct_stems.add(inst.stem_zh.strip())
        if len(valid) >= 180 and len(distinct_stems) >= 3:
            break

    min_stems = 2 if is_union else 1
    if len(distinct_stems) < min_stems or not valid:
        return None
    pruned = deepcopy(spec)
    pruned["variant_pool"] = mp._stride_cap(valid, 60)
    return pruned


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent),
        prefix=f".{path.stem}_",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _scan_raw_dollar_var_leaks(obj: Any) -> list[str]:
    leaks: list[str] = []
    if isinstance(obj, str):
        masked = re.sub(r"\$\{\}(?=[_^])", "__ISOTOPE__", obj)
        leaks.extend(re.findall(r"\$\{[^{}]+\}", masked))
    elif isinstance(obj, list):
        for item in obj:
            leaks.extend(_scan_raw_dollar_var_leaks(item))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str):
                leaks.extend(_scan_raw_dollar_var_leaks(k))
            leaks.extend(_scan_raw_dollar_var_leaks(v))
    return leaks


def run_cb_ingestion(
    *,
    input_dir: Path,
    output_dir: Path,
    full_symbolic: bool,
    seed_count: int,
    sync_atlas_metadata: bool,
    dry_run: bool = False,
) -> dict[str, Any]:
    atlas_meta = load_cb_atlas_meta()
    reg = get_atlas_registry()

    anchor_ids = {k for k, m in atlas_meta.items() if m.get("is_placement_anchor")}
    flagship_set = set(FLAGSHIP_32_CB_IDS)
    union_targets = anchor_ids | flagship_set

    upstream_specs = load_cb_upstream_seed_specs(input_dir)
    upstream_by_id = {str(s["sub_kc_id"]): s for s in upstream_specs}

    candidate_by_id: dict[str, dict[str, Any]] = {}
    for kid, raw in upstream_by_id.items():
        if kid not in atlas_meta:
            continue
        candidate_by_id[kid] = sanitize_cb_seed_spec(
            raw,
            atlas_meta,
            is_union_target=(kid in union_targets),
        )

    missing_union = sorted(union_targets - set(candidate_by_id.keys()))
    if missing_union:
        raise RuntimeError(f"Missing Chem/Bio union targets from candidate specs: {missing_union}")

    kept_by_id: dict[str, dict[str, Any]] = {}
    dropped_non_union: list[tuple[str, list[str]]] = []
    failed_union: list[tuple[str, list[str]]] = []
    gate_runtime = StepScaffoldRuntime(registry=reg)
    grade_cache: dict[tuple[Any, ...], Any] = {}

    for kid in sorted(candidate_by_id.keys()):
        spec = candidate_by_id[kid]
        kc = reg.get_kc(kid)
        is_union = kid in union_targets
        qg_errs, insts = mp._evaluate_spec_qg(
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
        qg_errs.extend(_check_hchem_equations_integrity(kid, spec, insts))
        if not qg_errs:
            qg_errs.extend(
                _evaluate_cb_full_pool_and_150_seeds(
                    kid,
                    spec,
                    reg,
                    kc,
                    gate_runtime,
                    check_seeds=150,
                    grade_cache=grade_cache,
                )
            )

        if qg_errs:
            if all("unseen_transfer" in err for err in qg_errs):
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
                    qg_errs_ut, insts_ut = mp._evaluate_spec_qg(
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
                    qg_errs_ut.extend(_check_hchem_equations_integrity(kid, spec_ut_fixed, insts_ut))
                    if not qg_errs_ut:
                        qg_errs_ut.extend(
                            _evaluate_cb_full_pool_and_150_seeds(
                                kid,
                                spec_ut_fixed,
                                reg,
                                kc,
                                gate_runtime,
                                check_seeds=150,
                                grade_cache=grade_cache,
                            )
                        )
                    if not qg_errs_ut:
                        spec = spec_ut_fixed
                        qg_errs = []

        if qg_errs:
            pruned_spec = _prune_cb_variant_pool_strict(
                kid,
                spec,
                reg,
                kc,
                gate_runtime,
                full_symbolic=full_symbolic,
                is_union=is_union,
                grade_cache=grade_cache,
            )
            if pruned_spec is not None:
                qg_errs_pruned, insts_pruned = mp._evaluate_spec_qg(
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
                qg_errs_pruned.extend(_check_hchem_equations_integrity(kid, pruned_spec, insts_pruned))
                if not qg_errs_pruned:
                    qg_errs_pruned.extend(
                        _evaluate_cb_full_pool_and_150_seeds(
                            kid,
                            pruned_spec,
                            reg,
                            kc,
                            gate_runtime,
                            check_seeds=150,
                            grade_cache=grade_cache,
                        )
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

    # Deduplicate unseen_transfer.stem_zh (prioritize union targets first)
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
        raise RuntimeError("Duplicate unseen_transfer stems across Chem/Bio union specs:\n" + "\n".join(dup_ut_errs[:20]))

    if failed_union:
        detail_lines = [f"  - {kid}: {errs[0]}" for kid, errs in failed_union]
        raise RuntimeError(
            f"{len(failed_union)} Flagship/Anchor Chem/Bio union Sub-KCs failed QG-1..5:\n"
            + "\n".join(detail_lines)
        )

    dollar_var_leaks = _scan_raw_dollar_var_leaks(kept_by_id)
    if dollar_var_leaks:
        raise RuntimeError(f"Detected JS template ${{var}} leaks in kept specs: {dollar_var_leaks[:10]}")

    shards: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for kid in sorted(kept_by_id.keys()):
        parts = kid.split(".")
        shards[(parts[0], parts[1])].append(kept_by_id[kid])

    unit_counts: dict[str, int] = {}
    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)
        for sid in HS_CB_SUBJECTS:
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
            _atomic_write_json(bank_path, payload)
            unit_counts[uid] = len(spec_list)
    else:
        for (sid, unit_slug), spec_list in sorted(shards.items()):
            unit_counts[f"{sid}.{unit_slug}"] = len(spec_list)

    synced_changes = 0
    if sync_atlas_metadata and not dry_run:
        for sid in HS_CB_SUBJECTS:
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
                mp._check_main_steps_self_grade_and_distractors(
                    kid, l0_full, kc, mode_label="L0(post)", seed_label=s
                )
            )
            if s < 10:
                l2_broken.extend(
                    mp._collect_instantiated_text_integrity_errors(
                        kid, l0_full, mode_label="L0(post)", seed_label=s
                    )
                )
                l2_broken.extend(
                    mp._collect_unexpanded_param_and_domain_errors(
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
                mp._collect_unexpanded_param_and_domain_errors(
                    kid, raw_kept_spec, l1_item, mode_label="L1(post)", seed_label=s
                )
            )
        main_step_grade_errs.extend(
            mp._check_hint2_sub_options_and_runtime(kid, post_l1_insts, runtime, max_seeds=10)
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
                    mp._collect_unexpanded_param_and_domain_errors(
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
            if mp._BOILERPLATE_TRANSFER_PREFIX in l2_spec.stem_zh:
                l2_broken.append(f"{kid} seed={s}: L2 stem_zh contains boilerplate prefix")
            raw_phs = mp._collect_instantiated_raw_placeholders(l2_spec)
            if raw_phs:
                l2_broken.append(f"{kid} seed={s}: raw placeholders {raw_phs}")
            l2_broken.extend(
                mp._collect_instantiated_text_integrity_errors(
                    kid, l2_spec, mode_label="L2(post)", seed_label=s
                )
            )
            l2_broken.extend(
                mp._collect_unexpanded_param_and_domain_errors(
                    kid, raw_kept_spec, l2_spec, mode_label="L2(post)", seed_label=s
                )
            )
            main_step_grade_errs.extend(
                mp._check_main_steps_self_grade_and_distractors(
                    kid, l2_spec, kc, mode_label="L2(post)", seed_label=s
                )
            )
            all_l2_insts.append(l2_spec)
            if kid in union_targets:
                union_l2_insts.append(l2_spec)
        main_step_grade_errs.extend(
            _evaluate_cb_full_pool_and_150_seeds(
                kid,
                raw_kept_spec,
                fresh_reg,
                kc,
                runtime,
                check_seeds=150,
                check_vp_dict=False,
                grade_cache=grade_cache,
            )
        )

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

    if output_dir.resolve() != DEFAULT_OUTPUT_DIR.resolve() or dry_run:
        get_atlas_registry.cache_clear()

    return {
        "upstream_count": len(upstream_specs),
        "kept_total": len(kept_by_id),
        "kept_h_chem": sum(1 for k in kept_by_id if k.startswith("h_chem.")),
        "kept_h_bio": sum(1 for k in kept_by_id if k.startswith("h_bio.")),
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
    parser = argparse.ArgumentParser(description="Ingest & QG-verify High-School Chem/Bio S2B banks")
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
    summary = run_cb_ingestion(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        full_symbolic=args.full_symbolic,
        seed_count=seed_count,
        sync_atlas_metadata=sync_meta,
        dry_run=args.dry_run,
    )
    print(
        f"[ingest_hs_chem_bio_s2b_bank] upstream={summary['upstream_count']} "
        f"kept={summary['kept_total']} "
        f"(h_chem={summary['kept_h_chem']}, h_bio={summary['kept_h_bio']}) "
        f"dropped_non_union={len(summary['dropped_non_union'])} "
        f"flagships={summary['flagships_kept']}/32 anchors={summary['anchors_kept']}/67 "
        f"union={summary['union_kept']}/91 units={summary['unit_files_written']} "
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
