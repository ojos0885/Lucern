"""Lucern v1.1 Wave A Track E1 regression tests (16 teaching errors + 5 bank KaTeX hotfixes)."""

from __future__ import annotations

import json
from pathlib import Path
import re

import pytest

from deeptutor.learning.atlas.loader import AtlasRegistry
from deeptutor.learning.whiteboard_compiler import _resolve_kit_lab_block
from deeptutor.services.practice.step_scaffold_runtime import (
    StepScaffoldProblemSpec,
    _render_step_visualizer,
)
from deeptutor.services.practice.stem_verifiers.chemistry import check_redox_electrons
from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import _exec_single_template

_REPO_ROOT = Path(__file__).resolve().parents[3]
_ATLAS_ROOT = _REPO_ROOT / "dt-src" / "deeptutor" / "learning" / "atlas"
_BANKS_DIR = _ATLAS_ROOT / "banks"
_SUBJECTS_DIR = _ATLAS_ROOT / "subjects"

_OUTSIDE_DOLLAR_CMD_RE = re.compile(r"\\text\{")


def _strip_math_segments(text: str) -> str:
    return re.sub(r"\$[^$]*\$", "", text)


def _iter_strings(obj: object):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, list):
        for item in obj:
            yield from _iter_strings(item)
    elif isinstance(obj, dict):
        for val in obj.values():
            yield from _iter_strings(val)


def _load_raw_bank_kp(subj: str, unit_file: str, kp_id: str) -> dict:
    data = json.loads((_BANKS_DIR / subj / unit_file).read_text(encoding="utf-8"))
    if "specs" in data:
        specs = data["specs"]
        if isinstance(specs, dict):
            return specs[kp_id]
        if isinstance(specs, list):
            return next(item for item in specs if item.get("sub_kc_id") == kp_id)
    return data[kp_id]


def test_e1_01_h_chem_u02_t05_s1_limiting_reagent_and_steps() -> None:
    reg = AtlasRegistry()
    kid = "h_chem.u02.t05.s1"
    raw = _load_raw_bank_kp("h_chem", "u02.json", kid)
    # The new bank gives the reacted amount, not the starting amount.
    # Construct feeds on both sides of the limiting-reagent boundary.
    seen = set()
    for seed in range(120):
        spec = reg.get_sub_kc_bank_spec(kid, seed=seed)
        amount = int(re.search(r"实际参加反应的氯化氢有 (\d+) mmol", spec.stem_zh).group(1))
        seen.add(amount)
        equation, result = spec.steps
        assert equation.answer_type == "equation" and result.answer_type == "numeric"
        assert equation.prompt_zh != result.prompt_zh and equation.action_zh != result.action_zh
        assert all(t in equation.expected_answer for t in ("MnO2", "4HCl", "2H2O", "Cl2"))
        assert "变稀" in equation.why_zh and "难以继续" in equation.why_zh
        assert result.unit_suffix == "mmol"
        for a, b in [(amount / 4, amount + 4), (amount / 4 + 1, amount)]:
            predicted = min(a, b / 4)
            assert float(spec.final_answer.split()[0]) == pytest.approx(predicted)
            assert float(result.expected_answer) == pytest.approx(predicted)
            assert check_redox_electrons(f"{predicted:g}", result.expected_answer).passed
    assert seen == set(raw["variant_pool"]["params"]["qty"])
    transfer = raw["unseen_transfer"]
    assert 48 not in seen and float(transfer["expected_answer"].split()[0]) == 12


def test_e1_02_j_chem_u01_t01_s2_physical_vs_chemical_change() -> None:
    from tests.learning.chemistry_pairs import check_all_scenarios, check_pair

    reg = AtlasRegistry()
    key = "j_chem.u01.t01.s2"
    check_all_scenarios(key, _load_raw_bank_kp("j_chem", "u01.json", key))
    for seed in range(1, 46):
        spec = reg.get_sub_kc_bank_spec(key, seed=seed)
        a, b = spec.steps
        assert "新物质" in a.why_zh
        assert a.options[a.expected_answer] == "剪纸属于物理变化"
        check_pair(key, spec.stem_zh, spec.final_answer, b.options, b.expected_answer)


def test_e1_03_h_chem_u04_t01_s3_so2_co2_reagent_sequence() -> None:
    reg = AtlasRegistry()
    for s in range(1, 26):
        spec = reg.get_sub_kc_bank_spec("h_chem.u04.t01.s3", seed=s)
        all_txt = " ".join(_iter_strings(spec.model_dump()))
        assert "通过浓硫酸验证气体中是否存在" not in all_txt
        assert "通过饱和食盐水验证气体中是否存在" not in all_txt
        assert "除去氯化氢" not in spec.final_answer
        assert "先通过 浓硫酸" not in spec.stem_zh
        assert "先通过 饱和食盐水" not in spec.stem_zh
        assert spec.steps[0].options != spec.steps[1].options


def test_e1_04_j_chem_u06_t06_s2_copper_observations() -> None:
    from tests.learning.chemistry_pairs import check_all_scenarios, check_pair

    reg = AtlasRegistry()
    key = "j_chem.u06.t06.s2"
    raw = _load_raw_bank_kp("j_chem", "u06.json", key)
    check_all_scenarios(key, raw)
    for seed in range(1, 30):
        spec = reg.get_sub_kc_bank_spec(key, seed=seed)
        a, b = spec.steps
        assert a.options[a.expected_answer] == "黑色固体变为红色"
        assert "热铜被氧化" in a.why_zh
        assert not any(m in a.why_zh for m in ("铁", "锌", "锰", "铬"))
        check_pair(key, spec.stem_zh, spec.final_answer, b.options, b.expected_answer)
        review = b.hints[1]
        assert review.prompt_zh in spec.stem_zh
        assert review.sub_options[review.sub_expected] in spec.final_answer


def test_e1_05_h_phys_collision_momentum_bars_equal() -> None:
    cases = [
        {"m1": 4, "v1": 6, "m2": 2, "v2": 0, "e": 1.0},
        {"m1": 4, "v1": 6, "m2": 2, "v2": -3, "e": 0.5},
        {"m1": 1, "v1": 1, "m2": 4, "v2": -2, "e": 0.0},
    ]
    for p in cases:
        res = _exec_single_template("phys_collision_mom_energy_v1", p, exercise_all=True)
        for st in res["states"]:
            b1 = st["elements"]["cm-pbar1"]["attrs"]
            b2 = st["elements"]["cm-pbar2"]["attrs"]
            assert float(b1["x"]) == pytest.approx(float(b2["x"]), abs=0.2), (st["tag"], b1, b2)
            assert float(b1["width"]) == pytest.approx(float(b2["width"]), abs=0.2), (st["tag"], b1, b2)


def test_e1_06_j_phys_thermometer_level_matches_temp() -> None:
    res_15 = _exec_single_template("phys_measure_thermal_lab_v1", {"temp_c": 15, "stroke": 4})
    st0 = res_15["states"][0]
    merc_y = float(st0["elements"]["pm-merc"]["attrs"]["y"])
    merc_h = float(st0["elements"]["pm-merc"]["attrs"]["height"])
    zero_lines = [g for g in st0["allSvgGeom"] if g["tag"] == "line" and g["attrs"].get("stroke") == "var(--info)"]
    assert zero_lines, "Expected 0 C reference line"
    zero_y = float(zero_lines[0]["attrs"]["y1"])
    assert merc_y < zero_y - 16.0, f"At 15C meniscus y={merc_y} should be clearly above 0C line y={zero_y}"
    assert merc_y + merc_h > zero_y
    assert "15℃" in st0["elements"]["pm-t-svg"]["text"]
    assert float(st0["elements"]["pm-t-svg"]["attrs"]["y"]) < zero_y - 12.0
    svg_texts = [t["text"] for t in st0["texts"]]
    assert any("50" in t or "20" in t for t in svg_texts), f"Expected thermometer scale tick labels, got {svg_texts}"

    res_neg = _exec_single_template("phys_measure_thermal_lab_v1", {"temp_c": -10, "stage": 3})
    st_neg = res_neg["states"][0]
    assert float(st_neg["elements"]["pm-merc"]["attrs"]["y"]) > zero_y


def test_e1_07_h_math_u11_t05_s2_parabola_consistency_and_binding() -> None:
    raw = _load_raw_bank_kp("h_math", "u11.json", "h_math.u11.t05.s2")
    for idx, var in enumerate(raw["variant_pool"]):
        sc = var["sc"]
        p_eq = var["p"]
        if "y^2=" in sc:
            assert p_eq.startswith("y^2="), (idx, sc, p_eq)
        elif "x^2=" in sc:
            assert p_eq.startswith("x^2=") or "x^2" in p_eq and not p_eq.startswith("y^2="), (idx, sc, p_eq)

    u11 = json.loads((_SUBJECTS_DIR / "h_math" / "units" / "u11.json").read_text(encoding="utf-8"))
    kc = next(k for k in u11["sub_kcs"] if k["sub_kc_id"] == "h_math.u11.t05.s2")
    assert kc["visualizer_binding"]["default_params"]["e"] == pytest.approx(1.0)


def test_e1_08_h_math_u10_t01_s1_isotropic_45deg_slope() -> None:
    reg = AtlasRegistry()
    kc = reg.get_kc_or_none("h_math.u10.t01.s1")
    assert kc is not None
    spec = StepScaffoldProblemSpec(
        problem_id="p_slope",
        atlas_kc_id="h_math.u10.t01.s1",
        subject_id="h_math",
        stem_zh="直线斜率与倾斜角 45°",
        final_answer="1",
    )
    html_sc, _ = _render_step_visualizer(kc, spec, kc_id="h_math.u10.t01.s1")
    assert 'data-lucern-geom="v1"' not in html_sc
    blk = _resolve_kit_lab_block("h_math.u10.t01.s1", "blk_slope", "倾斜角")
    assert blk is not None and 'data-lucern-geom="v1"' not in blk.html

    dp = kc.visualizer_binding["default_params"]
    assert kc.visualizer_binding["template_id"] == "hmath_line_circle_v1"
    res = _exec_single_template(kc.visualizer_binding["template_id"], {**dp, "alpha": 45})
    st0 = res["states"][0]
    line_el = st0["elements"]["hlc-line"]["attrs"]
    dx = float(line_el["x2"]) - float(line_el["x1"])
    dy = float(line_el["y2"]) - float(line_el["y1"])
    # Screen y grows downward, so alpha = 45 deg gives -dy / dx == 1.0 (1:1 isotropic aspect)
    assert abs((-dy / dx) - 1.0) < 1e-3, (dx, dy, dp)


def test_e1_09_h_math_u10_t04_s3_conic_e0_circle_and_e09_closed_ellipse() -> None:
    res_09 = _exec_single_template(
        "hmath_conic_ecc_v1",
        {"e": 0.9, "k": 1.0, "m": 0.5},
        custom_actions=[
            {"type": "setSlider", "id": "ce-e", "value": "0"},
            {"type": "snapshot", "tag": "e_zero"},
        ],
    )
    st_09 = res_09["states"][0]
    d_09 = st_09["elements"]["ce-curve1"]["attrs"]["d"]
    coords_09 = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", d_09)]
    xs_09 = coords_09[0::2]
    ys_09 = coords_09[1::2]
    assert max(xs_09) <= 596.0 and min(xs_09) >= 44.0, (min(xs_09), max(xs_09))
    assert max(ys_09) <= 372.0 and min(ys_09) >= 28.0, (min(ys_09), max(ys_09))

    st_zero = next(s for s in res_09["states"] if s["tag"] == "e_zero")
    assert "0.00" in st_zero["byIdText"]["ce-k-e"]
    assert "圆" in st_zero["byIdText"]["ce-k-t"]
    assert "椭圆" not in st_zero["byIdText"]["ce-k-t"]
    assert "圆" in st_zero["byIdText"]["ce-type"]
    assert st_zero["elements"]["ce-dir"]["display"] == "none"


def test_e1_10_u_prob_u10_t01_s4_non_zero_beta_when_overlapping() -> None:
    u10 = json.loads((_SUBJECTS_DIR / "u_prob" / "units" / "u10.json").read_text(encoding="utf-8"))
    kc = next(k for k in u10["sub_kcs"] if k["sub_kc_id"] == "u_prob.u10.t01.s4")
    dp = kc["visualizer_binding"]["default_params"]
    res = _exec_single_template("prob_ci_ht_duality_power_v1", dp)
    st0 = res["states"][0]
    beta_txt = st0["byIdText"]["ph-beta"]
    pwr_txt = st0["byIdText"]["ph-power"]
    m_b = re.search(r"([0-9]+(?:\.[0-9]+)?)$", beta_txt)
    m_p = re.search(r"([0-9]+(?:\.[0-9]+)?)$", pwr_txt)
    assert m_b and m_p, (beta_txt, pwr_txt)
    assert float(m_b.group(1)) > 0.05, beta_txt
    assert float(m_p.group(1)) < 0.95, pwr_txt
    assert "β=0.00" not in st0["byIdText"]["ph-s2txt"]


def test_e1_11_12_u_prob_anova_defaults_neg_zero_and_f_scale() -> None:
    u10 = json.loads((_SUBJECTS_DIR / "u_prob" / "units" / "u10.json").read_text(encoding="utf-8"))
    kc = next(k for k in u10["sub_kcs"] if k["sub_kc_id"] == "u_prob.u10.t07.s3")
    dp = kc["visualizer_binding"]["default_params"]
    assert dp["alpha_pct"] == 5
    assert dp.get("preset") != "anova_equal_means"

    for extra in (dp, {"mode": "anova_1way", "preset": "anova_equal_means", "group_gap": 1.2, "noise": 0.7, "alpha_pct": 5}):
        res = _exec_single_template("prob_anova_regression_ols_v1", extra)
        for st in res["states"]:
            all_texts = [t["text"] for t in st["texts"]] + [k["text"] for k in st["kpis"]] + list(st["byIdText"].values())
            for txt in all_texts:
                assert "-0.00" not in txt, (extra, txt)
        if extra is dp:
            st0 = res["states"][0]
            f_txt = st0["byIdText"]["par-k4"]
            m_f = re.search(r"=\s*([0-9.]+)", f_txt)
            assert m_f and float(m_f.group(1)) > 0.5, f_txt
            # F-curve critical region spans readable horizontal width (not squashed spike)
            t_d = st0["elements"]["par-f-tail"]["attrs"]["d"]
            xs = [float(x) for x in re.findall(r"[ML](-?\d+(?:\.\d+)?)\s", t_d)]
            assert xs and (max(xs) - min(xs)) >= 35.0, (min(xs), max(xs), t_d[:120])


def test_e1_13_j_math_u08_t09_s1_no_unsimplified_3_plus_1_or_23_sq() -> None:
    reg = AtlasRegistry()
    for s in range(1, 26):
        spec = reg.get_sub_kc_bank_spec("j_math.u08.t09.s1", seed=s)
        dumped = " ".join(_iter_strings(spec.model_dump()))
        for bad in ("3+1", "4+1", "5+1", "6+1", "7+1", "23^2", "24^2", "25^2+25+1", "26^2", "27^2"):
            assert bad not in dumped, f"seed={s} contains {bad!r}: {spec.stem_zh} / {spec.final_answer}"


def test_e1_14_j_chem_u08_t07_s2_crude_salt_binding() -> None:
    reg = AtlasRegistry()
    kc = reg.get_kc_or_none("j_chem.u08.t07.s2")
    assert kc is not None
    assert kc.visualizer_binding["template_id"] == "jchem_separation_inference_flow_v1"
    spec = StepScaffoldProblemSpec(
        problem_id="p_salt",
        atlas_kc_id="j_chem.u08.t07.s2",
        subject_id="j_chem",
        stem_zh="粗盐提纯步骤与除杂",
        final_answer="过滤",
    )
    html_sc, _ = _render_step_visualizer(kc, spec, kc_id="j_chem.u08.t07.s2")
    assert "电解水" not in html_sc
    blk = _resolve_kit_lab_block("j_chem.u08.t07.s2", "blk_salt", "粗盐提纯")
    assert blk is not None and "电解水" not in blk.html


def test_e1_15_h_chem_u02_t06_s2_no_110_23_typo() -> None:
    raw = _load_raw_bank_kp("h_chem", "u02.json", "h_chem.u02.t06.s2")
    assert "110^{23}" not in json.dumps(raw, ensure_ascii=False)
    reg = AtlasRegistry()
    for seed in range(1, 31):
        spec = reg.get_sub_kc_bank_spec("h_chem.u02.t06.s2", seed=seed)
        m_stem = re.search(r"混合物的质量为 (\d+) g", spec.stem_zh)
        assert m_stem and "乙烯和丙烯" in spec.stem_zh
        mass = int(m_stem.group(1))
        # Same hydrogen fraction even at the two pure-component endpoints.
        by_ethene = mass * 4 / 28
        by_propene = mass * 6 / 42
        first, final = spec.steps
        assert float(first.expected_answer) == 14 and first.unit_suffix == "g/mol"
        assert float(final.expected_answer) == by_ethene == by_propene
        assert float(spec.final_answer.split()[0]) == by_ethene and final.unit_suffix == "mol"
        dumped = " ".join(_iter_strings(spec.model_dump()))
        assert "110^{23}" not in dumped
        assert "00000000" not in dumped, (seed, dumped)
        for txt in _iter_strings(spec.model_dump()):
            stripped = _strip_math_segments(txt)
            for pat in (r"\\times\b", r"\^\{", r"\\text\{", r"_\{"):
                assert re.search(pat, stripped) is None, f"seed={seed} un-delimited LaTeX ({pat}) in {txt!r}"
    for txt in _iter_strings(raw.get("unseen_transfer", {})):
        stripped = _strip_math_segments(txt)
        for pat in (r"\\times\b", r"\^\{", r"\\text\{", r"_\{"):
            assert re.search(pat, stripped) is None, f"unseen_transfer un-delimited LaTeX ({pat}) in {txt!r}"


def test_e1_16_h_math_u01_t08_s1_no_truncated_option_or_bare_vsq() -> None:
    raw = _load_raw_bank_kp("h_math", "u01.json", "h_math.u01.t08.s1")
    raw_no_pool = {k: v for k, v in raw.items() if k != "variant_pool"}
    raw_txt = json.dumps(raw_no_pool, ensure_ascii=False)
    assert "直接套用 2√" not in raw_txt
    assert re.search(r"(?<!\{)vsq(?!\})", raw_txt) is None
    reg = AtlasRegistry()
    for s in range(1, 9):
        spec = reg.get_sub_kc_bank_spec("h_math.u01.t08.s1", seed=s)
        dumped = " ".join(_iter_strings(spec.model_dump()))
        assert "直接套用 2√" not in dumped
        assert "vsq" not in dumped
        assert "{{" not in spec.stem_zh, spec.stem_zh


def test_e1_part_b_5_bank_kps_katex_compliance() -> None:
    reg = AtlasRegistry()
    targets = [
        ("h_chem.u13.t07.s1", 25),
        ("h_chem.u03.t08.s2", 25),
        ("h_chem.u11.t06.s4", 25),
        ("u_calc.u07.t11.s2", 20),
        ("j_math.u10.t07.s3", 25),
    ]
    for kp_id, n_seeds in targets:
        for s in range(1, n_seeds + 1):
            spec = reg.get_sub_kc_bank_spec(kp_id, seed=s)
            for txt in _iter_strings(spec.model_dump()):
                stripped = _strip_math_segments(txt)
                assert _OUTSIDE_DOLLAR_CMD_RE.search(stripped) is None, f"{kp_id} seed={s} naked LaTeX: {txt!r}"
                # Check no pure-Chinese block inside $...$
                for math_seg in re.findall(r"\$([^$]+)\$", txt):
                    no_tex_cmd = re.sub(r"\\text\{[^}]*\}", "", math_seg)
                    assert not re.fullmatch(r"[\s\\,]*[\u4e00-\u9fff][\u4e00-\u9fff\s,，。]*", no_tex_cmd), (
                        f"{kp_id} seed={s} pure Chinese inside $: {math_seg!r}"
                    )
            if kp_id == "j_math.u10.t07.s3":
                for st in spec.steps:
                    if isinstance(st.options, dict):
                        for v in st.options.values():
                            assert v not in ("$.$", "$分$", "$8$", "$4$", "$0$", "$5$", "$9$"), (s, st.options)
