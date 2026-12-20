"""Lucern v1.1 Polish Wave B Track E2 multi-seed (>= 10 seeds) & OOD regression tests."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import shutil
from typing import Any

import pytest

from deeptutor.learning.atlas import get_atlas_registry
from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html
from deeptutor.learning.atlas.kit_v2.geom_solver import (
    compute_viewport_transform,
    normalize_analytic2d_scene_viewport,
)
from deeptutor.learning.atlas.kit_v2.param_schemas import DECORATIVE_KEYS, PARAM_SCHEMAS
from deeptutor.learning.atlas.kit_v2.registry import (
    WAVE_B_6_TEMPLATE_IDS,
    render_visualizer_template,
)
from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene
from deeptutor.learning.whiteboard_compiler import (
    FormulaAnatomyCardSpec,
    FormulaAnatomySymbolItem,
    _clean_student_heading,
    _normalize_micro_chart_spec,
    compile_whiteboard_deck,
    normalize_chem_board_text,
    normalize_chem_latex_inside_math,
)
from deeptutor.services.practice.step_scaffold_runtime import _prepare_problem_spec
from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import (
    _exec_single_template,
    _parse_html_for_node,
    _run_node_templates,
)

_DT_SRC = Path(__file__).resolve().parents[2]
_ATLAS_ROOT = _DT_SRC / "deeptutor" / "learning" / "atlas"
_BANKS_ROOT = _ATLAS_ROOT / "banks"
_SUBJECTS_ROOT = _ATLAS_ROOT / "subjects"

_UNEVAL_DIGIT_ADD_RE = re.compile(
    r"(?:^|[$,\s\\])\d+\s*\+\s*\d+(?:$|[$,\s])(?!\\(?:sin|cos|tan|sec|csc|cot))"
)
_SLICE_PLACEHOLDER_RE = re.compile(r"\{[A-Za-z_]\w*\[[^\]]+\]\}")
_FLOAT_NOISE_RE = re.compile(r"\d+\.\d*(?:0{5,}|9{5,})\d+")


def _iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, list):
        for item in obj:
            yield from _iter_strings(item)
    elif isinstance(obj, dict):
        for val in obj.values():
            yield from _iter_strings(val)


def _load_bank_spec(subj: str, unit_file: str, kc_id: str) -> dict[str, Any]:
    data = json.loads((_BANKS_ROOT / subj / unit_file).read_text(encoding="utf-8"))
    return next(sp for sp in data["specs"] if sp.get("sub_kc_id") == kc_id)


# ── 1. {var}+num / unevaluated digit+digit & {p[...]} slicing (>= 12 seeds) ──


@pytest.mark.parametrize(
    "kc_id",
    [
        "j_math.u01.t01.s1",
        "j_math.u01.t03.s1",
        "j_math.u02.t05.s3",
        "j_math.u06.t11.s2",
        "j_phys.u11.t02.s3",
        "u_linalg.u07.t08.s2",
        "j_math.u06.t04.s3",
        "j_math.u06.t05.s2",
        "j_phys.u02.t06.s2",
        "u_calc.u08.t03.s2",
        "u_prob.u05.t02.s1",
    ],
)
def test_e2_01_concat_and_slicing_multi_seed_evaluated(kc_id: str) -> None:
    reg = get_atlas_registry()
    for seed in range(12):
        sp = reg.get_sub_kc_bank_spec(kc_id, seed=seed)
        assert sp is not None
        prep, _ = _prepare_problem_spec(sp, seed=str(seed))
        for txt in _iter_strings(prep.model_dump()):
            assert not _SLICE_PLACEHOLDER_RE.search(txt), (kc_id, seed, txt)
            assert "{{" not in txt and "}}" not in txt, (kc_id, seed, txt)
        for st in prep.steps:
            if isinstance(st.options, dict):
                for opt in st.options.values():
                    assert not _UNEVAL_DIGIT_ADD_RE.search(str(opt)), (kc_id, seed, opt)


# ── 2. min/max, derived arithmetic/stoichiometry & 22.4 float precision ───────


@pytest.mark.parametrize(
    ("kc_id", "subj", "ufile"),
    [
        ("h_chem.u01.t06.s2", "h_chem", "u01.json"),
        ("h_chem.u01.t08.s3", "h_chem", "u01.json"),
        ("h_chem.u02.t09.s3", "h_chem", "u02.json"),
        ("h_chem.u03.t03.s2", "h_chem", "u03.json"),
        ("h_chem.u07.t08.s3", "h_chem", "u07.json"),
        ("j_chem.u01.t02.s1", "j_chem", "u01.json"),
        ("j_phys.u09.t03.s1", "j_phys", "u09.json"),
        ("j_phys.u03.t06.s1", "j_phys", "u03.json"),
    ],
)
def test_e2_02_minmax_derived_and_224_precision_multi_seed(
    kc_id: str, subj: str, ufile: str
) -> None:
    raw = _load_bank_spec(subj, ufile, kc_id)
    vp = raw.get("variant_pool")
    derived_dicts: list[dict[str, Any]] = []
    if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
        derived_dicts.append(vp["derived"])
    elif isinstance(vp, list):
        for row in vp:
            if isinstance(row, dict) and isinstance(row.get("derived"), dict):
                derived_dicts.append(row["derived"])
    for derived in derived_dicts:
        for dv in derived.values():
            dv_s = str(dv)
            assert not re.fullmatch(r"\s*a\s*\*\s*b\s*", dv_s), (kc_id, dv_s)
            assert not ("temp" in dv_s and "time" in dv_s), (kc_id, dv_s)
            if "22.4" in dv_s:
                assert "round(" in dv_s, (kc_id, dv_s)

    reg = get_atlas_registry()
    for seed in range(12):
        sp = reg.get_sub_kc_bank_spec(kc_id, seed=seed)
        assert sp is not None
        prep, _ = _prepare_problem_spec(sp, seed=str(seed))
        for txt in _iter_strings(prep.model_dump()):
            assert not _FLOAT_NOISE_RE.search(txt), (kc_id, seed, txt)
            assert "min(" not in txt and "max(" not in txt, (kc_id, seed, txt)


# ── 3. Physical vs chemical change & gas testing sequence (>= 15 seeds) ──────


def test_e2_03_phys_vs_chem_change_and_gas_testing_multi_seed() -> None:
    reg = get_atlas_registry()
    for kc_id in ("j_chem.u01.t01.s2", "j_chem.u01.t02.s1", "h_chem.u01.t01.s1"):
        for seed in range(15):
            sp = reg.get_sub_kc_bank_spec(kc_id, seed=seed)
            assert sp is not None
            prep, _ = _prepare_problem_spec(sp, seed=str(seed))
            assert prep.steps, (kc_id, seed)
            for st in prep.steps:
                if isinstance(st.options, dict) and st.options:
                    vals = [str(v).strip() for v in st.options.values()]
                    assert len(vals) == len(set(vals)), (kc_id, seed, st.options)
            if kc_id in {"j_chem.u01.t01.s2", "j_chem.u01.t02.s1"}:
                from tests.learning.chemistry_pairs import check_pair

                final = prep.steps[-1]
                check_pair(
                    kc_id, prep.stem_zh, prep.final_answer, final.options, final.expected_answer
                )

    from tests.learning.chemistry_pairs import check_all_scenarios

    raw = json.loads((_BANKS_ROOT / "j_chem/u01.json").read_text(encoding="utf-8"))
    key = "j_chem.u01.t02.s1"
    check_all_scenarios(key, next(x for x in raw["specs"] if x["sub_kc_id"] == key))

    for kc_id in ("h_chem.u04.t01.s3", "j_chem.u06.t05.s2", "h_chem.u13.t02.s1"):
        for seed in range(15):
            sp = reg.get_sub_kc_bank_spec(kc_id, seed=seed)
            assert sp is not None
            prep, _ = _prepare_problem_spec(sp, seed=str(seed))
            for st in prep.steps:
                if isinstance(st.options, dict) and st.options:
                    vals = [str(v).strip() for v in st.options.values()]
                    assert len(vals) == len(set(vals)), (kc_id, seed, st.options)


# ── 4. Equal-aspect scales in kit_v2 & analytic2d aspect normalization ─────────


def test_e2_04_equal_aspect_kit_v2_and_analytic2d_multi_seed() -> None:
    # 1) analytic2d scene viewport normalization across h_math.u10.t01.slope_inclination + OOD non-square bounds
    sc = get_geom_scene("h_math.u10.t01.slope_inclination")
    assert sc is not None
    norm_sc = normalize_analytic2d_scene_viewport(sc)
    vt = compute_viewport_transform(norm_sc)
    assert vt.scale_x == pytest.approx(vt.scale_y, rel=1e-4)

    ood_scene = {
        "engine": "analytic2d",
        "viewport": {"width": 640, "height": 400, "padding_px": 28, "bounds": [-5, 5, -5, 5]},
    }
    vt_ood = compute_viewport_transform(ood_scene)
    assert vt_ood.scale_x == pytest.approx(vt_ood.scale_y, rel=1e-4)
    # 45 deg line in equal-aspect analytic2d has |px1 - px0| == |py1 - py0|
    px0, py0 = vt_ood.to_pixel(0.0, 0.0)
    px1, py1 = vt_ood.to_pixel(2.0, 2.0)
    assert abs((px1 - px0) - (py0 - py1)) < 1e-3

    # 2) kit_v2 math_func_linear_quad_inv_v1 uses equal px/py scale factors in rendered JS
    for fn_type in ("coord", "linear", "quad", "inv"):
        html = render_visualizer_template("math_func_linear_quad_inv_v1", {"fn_type": fn_type})
        assert re.search(
            r"function px\([^)]*\)\{[^}]*\*(\d+)[^}]*\}function py\([^)]*\)\{[^}]*\*\1\b",
            html,
        ), f"Unequal px/py scale in math_func_linear_quad_inv_v1 ({fn_type})"

    # 3) hmath_line_circle_v1 renders true isotropic slope tan(alpha) across 10 angles
    if shutil.which("node") is not None:
        angles = [15, 25, 35, 45, 55, 65, 115, 135, 150, 165]
        cases = []
        for ang in angles:
            html = render_visualizer_template(
                "hmath_line_circle_v1", {"mode": "slope_angle", "alpha": ang, "d": 1.0, "r": 2.0}
            )
            dom, scripts, _ = _parse_html_for_node(html)
            cases.append({"id": f"ang_{ang}", "dom": dom, "scripts": scripts, "exerciseAll": False})
        results = _run_node_templates(cases)
        for ang, res in zip(angles, results):
            assert res["ok"], res
            line_attrs = res["states"][0]["elements"]["hlc-line"]["attrs"]
            dx = float(line_attrs["x2"]) - float(line_attrs["x1"])
            dy = float(line_attrs["y2"]) - float(line_attrs["y1"])
            measured_k = -dy / dx
            expected_k = math.tan(math.radians(ang))
            assert abs(measured_k - expected_k) < 1e-2, (ang, measured_k, expected_k)


# ── 5. sub_scaffold $...$, CJK \,{var}, and chemistry typos (>= 12 seeds) ────


@pytest.mark.parametrize(
    "kc_id",
    [
        "h_chem.u13.t07.s1",
        "h_chem.u06.t02.s4",
        "h_chem.u03.t08.s2",
        "h_chem.u01.t03.s2",
        "j_chem.u09.t04.s2",
        "j_math.u01.t02.s1",
        "j_phys.u09.t06.s1",
    ],
)
def test_e2_05_sub_scaffold_katex_thin_space_and_chem_typos_multi_seed(kc_id: str) -> None:
    reg = get_atlas_registry()
    bad_chem_typos = (
        re.compile(r"H-O-C=Cl"),
        re.compile(r"(?:Na_?2O_?2|过氧化钠).*O=O"),
        re.compile(r"\b(?:NaCO3|NaCO_3|H2CO4|H_2CO_4)\b"),
    )
    for seed in range(12):
        sp = reg.get_sub_kc_bank_spec(kc_id, seed=seed)
        assert sp is not None
        prep, _ = _prepare_problem_spec(sp, seed=str(seed))
        for st in prep.steps:
            for h in st.hints:
                if h.kind == "sub_scaffold":
                    for val in [h.sub_expected or ""] + list(h.sub_options or []):
                        assert not re.search(r"(?<!\$)\\[A-Za-z]+", val) or "$" in val, (kc_id, seed, val)
        for txt in _iter_strings(prep.model_dump()):
            # Zero \, wrapping CJK characters directly
            assert not re.search(r"\\,\s*[\u4e00-\u9fff]", txt), (kc_id, seed, txt)
            for pat in bad_chem_typos:
                assert not pat.search(txt), (kc_id, seed, pat.pattern, txt)


# ── 6. Decoupled templates, 6 Wave B templates, wired params & spatial3d ─────


def test_e2_06_decoupled_and_wave_b_6_templates_multi_seed_and_ood() -> None:
    assert DECORATIVE_KEYS == {}

    # Decoupled checks: no 4-stroke inside thermal lab, no solid_net_view inside cong_transform
    assert "stroke" not in PARAM_SCHEMAS["phys_measure_thermal_lab_v1"]
    assert "four_stroke" not in PARAM_SCHEMAS["phys_measure_thermal_lab_v1"]["mode"].choices
    assert "solid_net_view" not in PARAM_SCHEMAS["math_cong_transform_v1"]["mode"].choices
    assert "四冲程" not in render_visualizer_template("phys_measure_thermal_lab_v1", {})

    # All 6 WAVE_B_6_TEMPLATE_IDS execute cleanly in Node V8 across >= 10 param seeds
    if shutil.which("node") is not None:
        cases: list[dict[str, Any]] = []
        param_grids: dict[str, list[dict[str, Any]]] = {
            "math_solid_net_view_v1": [
                {"mode": m, "pattern": p, "view": v}
                for m, p, v in [
                    ("cube_net", "141", "all"),
                    ("cube_net", "231", "all"),
                    ("cube_net", "222", "all"),
                    ("cube_net", "33", "all"),
                    ("three_view", "141", "front"),
                    ("three_view", "141", "left"),
                    ("three_view", "141", "top"),
                    ("three_view", "141", "all"),
                    ("cube_net", "141", "front"),
                    ("cube_net", "231", "top"),
                ]
            ],
            "phys_j_thermal_engine_v1": [
                {"mode": "4stroke" if i < 5 else "efficiency", "stroke": (i % 4) + 1, "eff_pct": 20 + i * 3}
                for i in range(10)
            ],
            "hmath_line_circle_v1": [
                {"mode": ("slope_angle", "line_circle", "circle_circle")[i % 3], "alpha": 15 + i * 15, "d": 0.5 + i * 0.4, "r": 1.5 + (i % 4) * 0.5}
                for i in range(10)
            ],
            "hmath_seq_induction_v1": [
                {"mode": ("arith_geom", "telescope", "induction")[i % 3], "n": 2 + (i % 8), "q": -1.5 + i * 0.4}
                for i in range(10)
            ],
            "chem_salt_purify_lab_v1": [
                {"mode": ("brine_purify", "sulfate_test", "cation_sep")[i % 3], "step": (i % 4) + 1, "reagent": ("BaCl2", "NaOH", "Na2CO3", "HCl")[i % 4]}
                for i in range(10)
            ],
            "chem_conc_acid_lab_v1": [
                {"acid": ("conc_H2SO4", "conc_HNO3", "dilute_HNO3", "dilute_H2SO4")[i % 4], "metal": ("Cu", "Fe", "C")[i % 3], "heated": bool(i % 2)}
                for i in range(10)
            ],
        }
        assert set(param_grids.keys()) == set(WAVE_B_6_TEMPLATE_IDS)
        for tid, plist in param_grids.items():
            for idx, p in enumerate(plist):
                html = render_visualizer_template(tid, p)
                dom, scripts, _ = _parse_html_for_node(html)
                cases.append({"id": f"{tid}::{idx}", "dom": dom, "scripts": scripts, "exerciseAll": False})
        results = _run_node_templates(cases)
        bad_tok = re.compile(r"\b(?:NaN|Infinity|undefined)\b")
        for res in results:
            assert res["ok"], res
            st0 = res["states"][0]
            for kpi in st0["kpis"]:
                assert not bad_tok.search(kpi["text"]), (res["id"], kpi)

    # chem_redox_stepper_v1 wires `equation` into rendered DOM
    eq_a = "Zn + 2HCl = ZnCl2 + H2"
    eq_b = "MnO2 + 4HCl = MnCl2 + Cl2 + 2H2O"
    html_a = render_visualizer_template("chem_redox_stepper_v1", {"equation": eq_a})
    html_b = render_visualizer_template("chem_redox_stepper_v1", {"equation": eq_b})
    assert "Zn" in html_a and "MnO2" in html_b and html_a != html_b

    # bio_punnett_pedigree_v1 wires `p1`/`p2` into rendered DOM
    pun_a = render_visualizer_template("bio_punnett_pedigree_v1", {"mode": "monohybrid", "p1": "Aa", "p2": "aa"})
    pun_b = render_visualizer_template("bio_punnett_pedigree_v1", {"mode": "monohybrid", "p1": "BB", "p2": "bb"})
    assert "Aa×aa" in pun_a and "BB×bb" in pun_b and pun_a != pun_b

    # Chemistry spatial3d scenes suppress 斜二测 / 主视 / data-view-presets="1"
    u09 = json.loads((_SUBJECTS_ROOT / "h_chem" / "units" / "u09.json").read_text(encoding="utf-8"))
    checked_3d = 0
    for kc in u09["sub_kcs"]:
        vb = kc.get("visualizer_binding") or {}
        if vb.get("engine") == "lucern_geom_v1" or vb.get("optional_upgrade_engine") == "lucern_geom_v1":
            sc = get_geom_scene(str(vb.get("scene_id") or ""))
            if sc and sc.get("engine") == "spatial3d":
                checked_3d += 1
                html = render_geom_scene_html(sc, overrides=vb.get("default_params"), kc_id=kc["sub_kc_id"])
                assert 'data-view-presets="1"' not in html
                assert "斜二测" not in html
                assert "主视" not in html
    assert checked_3d >= 1


# ── 7. whiteboard_compiler serve-time chem normalization & ID stripping ──────


def test_e2_07_whiteboard_compiler_chem_upright_and_internal_id_strip() -> None:
    # 1) Serve-time chemistry normalization wraps species & units, preserves algebraic physics/chem variables
    assert "\\mathrm{H_2O}" in normalize_chem_latex_inside_math("H_2O")
    assert "\\mathrm{FeCl_3}" in normalize_chem_latex_inside_math("2FeCl_3 + Cu = 2FeCl_2 + CuCl_2")
    assert "\\mathrm{SO_4^{2-}}" in normalize_chem_latex_inside_math("SO_4^{2-}")
    assert "\\mathrm{mol/L}" in normalize_chem_latex_inside_math("c = 0.5 mol/L")

    # OOD / negative check: algebraic quantity symbols c, n, V, \Delta H, K_{sp} must stay algebraic (no \mathrm{c}, \mathrm{n}, \mathrm{V})
    preserved = normalize_chem_latex_inside_math("c = \\frac{n}{V}, \\Delta H < 0, K_{sp}")
    assert "\\mathrm{c}" not in preserved
    assert "\\mathrm{n}" not in preserved
    assert "\\mathrm{V}" not in preserved
    assert "\\Delta H" in preserved

    # Prose + inline math normalization
    board_txt = normalize_chem_board_text("将 $FeCl_3$ 溶于 $H_2O$ 中，测得 $c = n/V$，单位 g/mol。")
    assert "\\mathrm{FeCl_3}" in board_txt
    assert "\\mathrm{H_2O}" in board_txt
    assert "\\mathrm{g/mol}" in board_txt
    assert "\\mathrm{c}" not in board_txt

    # Micro chart normalization for chemistry subjects
    card = FormulaAnatomyCardSpec(
        kind="formula_anatomy_card",
        title_zh="物质的量浓度（科内并行起点 #1）(I10)",
        intuition_one_liner_zh="比较 $H_2SO_4$ 与 $NaOH$ 溶液浓度",
        problem_it_solves_zh="计算 $c = n/V$ 与溶质质量",
        prev_next_bridge_zh="衔接 $FeCl_3$ 水解 (M2)",
        hero_formula_latex="c = \\frac{n}{V}, H_2O",
        symbol_breakdowns=[
            FormulaAnatomySymbolItem(
                symbol_latex="H_2SO_4",
                role_label_zh="溶质（科内并行起点 #2）",
                explanation_zh="摩尔质量单位 g/mol",
                semantic_tone="focal",
            )
        ],
    )
    norm_card = _normalize_micro_chart_spec(card, is_chem=True)
    assert isinstance(norm_card, FormulaAnatomyCardSpec)
    assert "科内并行起点" not in norm_card.title_zh
    assert "(I10)" not in norm_card.title_zh
    assert "\\mathrm{H_2O}" in norm_card.hero_formula_latex
    assert "\\mathrm{H_2SO_4}" in norm_card.symbol_breakdowns[0].symbol_latex
    assert "\\mathrm{g/mol}" in norm_card.symbol_breakdowns[0].explanation_zh

    # Internal heading markers stripped cleanly
    assert _clean_student_heading("牛顿第一定律（科内并行起点 #3）(I10)") == "牛顿第一定律"
    assert _clean_student_heading("集合运算 (M2) (L1)") == "集合运算"

    # End-to-end compile_whiteboard_deck on real h_chem KC strips internal IDs & normalizes chem formulas
    deck = compile_whiteboard_deck("h_chem.u02.t01.s1", subject_id="h_chem")
    assert deck is not None
    dumped = json.dumps(deck.model_dump(), ensure_ascii=False)
    assert "科内并行起点" not in dumped
    assert not re.search(r"[（(]\s*[IM]\d+\s*[）)]", dumped)


_BETWEEN_INEQ_RE = re.compile(
    r"(-?\d+(?:\.\d+)?)\s*(?:<|\\le|≤)\s*x\s*(?:<|\\le|≤)\s*(-?\d+(?:\.\d+)?)"
)
_OUTSIDE_INEQ_RE = re.compile(
    r"x\s*(?:<|\\le|≤)\s*(-?\d+(?:\.\d+)?)\s*(?:或|\\text\{\s*或\s*\})\s*x\s*(?:>|\\ge|≥)\s*(-?\d+(?:\.\d+)?)"
)
_PARAM_BOILERPLATE_RE = re.compile(r"(?<![提取选])取参数")


def _assert_no_inverted_ineq_or_unbalanced_math(
    texts: list[str], *, context: Any
) -> None:
    for txt in texts:
        assert txt.count("$") % 2 == 0, ("Unbalanced $ delimiter", context, txt)
        for m in _BETWEEN_INEQ_RE.finditer(txt):
            r1, r2 = float(m.group(1)), float(m.group(2))
            assert r1 < r2, ("Inverted between-roots inequality", context, m.group(0), txt)
        for m in _OUTSIDE_INEQ_RE.finditer(txt):
            r1, r2 = float(m.group(1)), float(m.group(2))
            assert r1 < r2, ("Inverted outside-roots inequality", context, m.group(0), txt)


def test_e2_10_j_math_u11_t12_s2_ood_inequality_roots_and_unseen_transfer() -> None:
    import sympy as sp
    from sympy.parsing.sympy_parser import (
        convert_xor,
        implicit_multiplication_application,
        parse_expr,
        standard_transformations,
    )

    raw = _load_bank_spec("j_math", "u11.json", "j_math.u11.t12.s2")
    vp = raw["variant_pool"]
    assert isinstance(vp, list) and len(vp) >= 16

    for idx, row in enumerate(vp):
        a, b, c, d, e = float(row["a"]), float(row["b"]), float(row["c"]), float(row["d"]), float(row["e"])
        r_min, r_max = float(row["r_min"]), float(row["r_max"])
        assert a != 0.0
        assert r_min < r_max, (idx, row)
        for r in (r_min, r_max):
            assert abs(a * r * r + (b - d) * r + (c - e)) < 1e-9, (idx, r, row)
        mid = 0.5 * (r_min + r_max)
        diff_mid = a * mid * mid + (b - d) * mid + (c - e)
        if a < 0:
            assert diff_mid > 0
            assert row["sol_set"] == f"{row['r_min']} < x < {row['r_max']}"
        else:
            assert diff_mid < 0
            assert row["sol_set"] == f"x < {row['r_min']} 或 x > {row['r_max']}"

    ut = raw.get("unseen_transfer")
    assert isinstance(ut, dict)
    _assert_no_inverted_ineq_or_unbalanced_math(
        [s for s in _iter_strings(ut) if not s.lstrip().startswith("<svg")],
        context="unseen_transfer",
    )

    x_sym = sp.Symbol("x", real=True)
    xf = standard_transformations + (implicit_multiplication_application, convert_xor)
    reg = get_atlas_registry()
    saw_a_pos = False
    saw_a_neg = False

    for seed in range(121):
        spec = reg.get_sub_kc_bank_spec("j_math.u11.t12.s2", seed=seed)
        assert spec is not None
        prep, _ = _prepare_problem_spec(spec, seed=str(seed))

        spec_texts = [
            s for k, v in spec.model_dump().items() if k != "diagram_svg" for s in _iter_strings(v)
        ]
        prep_texts = [
            s for k, v in prep.model_dump().items() if k != "diagram_svg" for s in _iter_strings(v)
        ]
        raw_choice_texts = [str(ch.get("text_zh") or "") for ch in raw.get("eedi_choices", [])]
        _assert_no_inverted_ineq_or_unbalanced_math(
            spec_texts + prep_texts + raw_choice_texts,
            context=("j_math.u11.t12.s2", seed),
        )

        # Verify solution matches parabola > line mathematically
        m_eq = re.search(
            r"抛物线\s*\$y=([^$]+)\$\s*与直线\s*\$y=([^$]+)\$",
            prep.steps[0].prompt_zh,
        )
        assert m_eq is not None, (seed, prep.steps[0].prompt_zh)
        parab_expr = parse_expr(m_eq.group(1), local_dict={"x": x_sym}, transformations=xf)
        line_expr = parse_expr(m_eq.group(2), local_dict={"x": x_sym}, transformations=xf)
        diff_poly = sp.Poly(sp.expand(parab_expr - line_expr), x_sym)
        lead = float(diff_poly.LC())
        roots = sorted(float(r) for r in sp.real_roots(diff_poly))
        assert len(roots) == 2 and roots[0] < roots[1], (seed, roots)

        if lead > 0:
            saw_a_pos = True
            m_ans = _OUTSIDE_INEQ_RE.fullmatch(prep.final_answer.strip())
            assert m_ans is not None, (seed, lead, prep.final_answer)
            ans_r1, ans_r2 = float(m_ans.group(1)), float(m_ans.group(2))
        else:
            saw_a_neg = True
            m_ans = _BETWEEN_INEQ_RE.fullmatch(prep.final_answer.strip())
            assert m_ans is not None, (seed, lead, prep.final_answer)
            ans_r1, ans_r2 = float(m_ans.group(1)), float(m_ans.group(2))

        assert ans_r1 == pytest.approx(roots[0], abs=1e-6), (seed, ans_r1, roots)
        assert ans_r2 == pytest.approx(roots[1], abs=1e-6), (seed, ans_r2, roots)

        # Explicitly verify seeds 50 and 100 satisfy a > 0 outside-roots correctness
        if seed in (50, 100):
            assert lead > 0, (seed, lead, m_eq.groups(), prep.final_answer)
            assert _OUTSIDE_INEQ_RE.fullmatch(prep.final_answer.strip()), (seed, prep.final_answer)

    assert saw_a_pos and saw_a_neg


def test_e2_11_zero_param_boilerplate_across_all_banks() -> None:
    bank_files = sorted(_BANKS_ROOT.glob("*/*.json"))
    assert len(bank_files) == 121
    for path in bank_files:
        data = json.loads(path.read_text(encoding="utf-8"))
        for txt in _iter_strings(data):
            assert "基准参数" not in txt, (str(path), txt[:160])
            assert not _PARAM_BOILERPLATE_RE.search(txt), (str(path), txt[:160])

    reg = get_atlas_registry()
    for seed in range(121):
        spec = reg.get_sub_kc_bank_spec("h_math.u09.t08.s3", seed=seed)
        assert spec is not None
        prep, _ = _prepare_problem_spec(spec, seed=str(seed))
        for container in (spec.model_dump(), prep.model_dump()):
            for k, v in container.items():
                if k == "diagram_svg":
                    continue
                for txt in _iter_strings(v):
                    assert "基准参数" not in txt, (seed, txt)
                    assert not _PARAM_BOILERPLATE_RE.search(txt), (seed, txt)
                    assert txt.count("$") % 2 == 0, ("Unbalanced $", seed, txt)
