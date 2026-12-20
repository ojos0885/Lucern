"""Comprehensive adversarial & regression test suite for h_chem 25 verifiers & 45 v2 templates."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
import random
import re

import pytest

from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY
from deeptutor.learning.atlas.kc_templates import h_chem as h_chem_templates
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.stem_verifiers import CHECKER_TO_PLUGIN, dispatch_stem_answer
from deeptutor.services.practice.stem_verifiers import chemistry as chem
from deeptutor.services.practice.stem_verifiers.chemistry import (
    _CHECKER_TO_MISCONCEPTIONS,
    _CHECKER_TO_PRIMARY_CODE,
    _CHEMISTRY_HANDLERS,
    _HCHEM_ONLY_CHECKERS,
    CHEMISTRY_CHECKER_NAMES,
    _chem_ast_to_sympy,
    _compare_decimal_tracks,
    _is_chem_structural_formula,
    _is_unlabeled_chem_equation,
    verify_chemical_equation,
    verify_chemistry_answer,
    verify_chemistry_steps,
)
from deeptutor.services.practice.stem_verifiers.colloquial_normalizer import (
    normalize_colloquial_math,
)
from tests.learning.hs_cb_exemplars import FLAGSHIP_32_IDS

REPO_ROOT = Path(__file__).resolve().parents[3]
DT_SRC_ROOT = Path(__file__).resolve().parents[2]
HCHEM_UNITS_DIR = DT_SRC_ROOT / "deeptutor" / "learning" / "atlas" / "subjects" / "h_chem" / "units"
S2B_MISC_V2 = Path(r"D:\Lucern-Dev-Forge\gpu_runs\s2b_content_factory\ten_subject_misconceptions_v2.json")
S2B_EXEMPLARS = Path(r"D:\Lucern-Dev-Forge\gpu_runs\s2b_content_factory\ten_subject_exemplars_160.json")


def _mc(res: object) -> str:
    """Return misconception code from top-level or details (pre-M4A MISCONCEPTION_TAXONOMY)."""
    code = getattr(res, "misconception_code", "") or ""
    if code:
        return str(code)
    det = getattr(res, "details", None) or {}
    return str(det.get("misconception_code") or "")


def _load_all_120_hc_codes() -> set[str]:
    # The shipped taxonomy is independent of the verifier registry. Compare
    # it with the private authoring snapshot as well when it is available.
    public = {code for code in MISCONCEPTION_TAXONOMY if code.startswith("hc_")}
    assert len(public) == 120
    if not S2B_MISC_V2.exists():
        return public
    data = json.loads(S2B_MISC_V2.read_text(encoding="utf-8"))
    found: set[str] = set()

    def _walk(obj: object) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(k, str) and k.startswith("hc_"):
                    found.add(k)
                if k == "code" and isinstance(v, str) and v.startswith("hc_"):
                    found.add(v)
                _walk(v)
        elif isinstance(obj, list):
            for item in obj:
                if isinstance(item, str) and item.startswith("hc_"):
                    found.add(item)
                else:
                    _walk(item)

    _walk(data)
    assert public == found
    return found


def test_chemistry_exports_all_34_checkers_without_generic_stub() -> None:
    assert len(CHEMISTRY_CHECKER_NAMES) == 34
    assert len(_CHECKER_TO_PRIMARY_CODE) == 34
    assert len(_CHEMISTRY_HANDLERS) == 34
    assert len(_HCHEM_ONLY_CHECKERS) == 25
    assert set(CHEMISTRY_CHECKER_NAMES) == set(_CHEMISTRY_HANDLERS)
    assert set(CHEMISTRY_CHECKER_NAMES) == set(_CHECKER_TO_PRIMARY_CODE)
    assert not hasattr(chem, "_check_hchem_generic")

    jchem_names = {n for n in CHEMISTRY_CHECKER_NAMES if n.startswith("check_jchem_")}
    assert len(jchem_names) == 9
    assert set(CHEMISTRY_CHECKER_NAMES) - jchem_names == _HCHEM_ONLY_CHECKERS

    for cname in CHEMISTRY_CHECKER_NAMES:
        assert CHECKER_TO_PLUGIN.get(cname) == "chemistry"


def test_all_120_hc_misconception_codes_covered_and_routable() -> None:
    all_120 = _load_all_120_hc_codes()
    assert len(all_120) == 120

    mapped = {c for codes in _CHECKER_TO_MISCONCEPTIONS.values() for c in codes}
    assert all_120 <= mapped, f"Unmapped hc_* codes: {sorted(all_120 - mapped)}"

    # Verify distractor_misconceptions discriminates all 120 hc_* codes cleanly
    for cname, codes in _CHECKER_TO_MISCONCEPTIONS.items():
        for code in codes:
            res = verify_chemistry_answer(
                "CORRECT_OPTION",
                "WRONG_OPTION",
                checker=cname,
                subject_id="h_chem",
                distractor_misconceptions={"WRONG_OPTION": code},
            )
            assert res.passed is False
            assert _mc(res) == code


def test_unicode_normalization_and_boundary_a_guards() -> None:
    # Step 1-3 Unicode superscripts + NFKC + dash normalization
    r_ok = verify_chemistry_answer("SO4^2-", "SO₄²⁻", subject_id="h_chem")
    assert r_ok.passed is True

    # Malformed Unicode superscript digits remain distinct from subscript digits
    r_bad = verify_chemistry_answer("SO₄²⁻", "SO⁴₂⁻", subject_id="h_chem")
    assert r_bad.passed is False

    # Boundary A: math_scripts=False preserves chemistry scripts
    norm, _ = normalize_colloquial_math("H₂O + SO₄²⁻", math_scripts=False)
    assert "₂" in norm and "²" in norm

    # Structural bond strings vs physics variable subtraction
    assert _is_chem_structural_formula("H-H") is True
    assert _is_chem_structural_formula("Cl-Cl") is True
    assert _is_chem_structural_formula("H2-H1") is False
    assert _is_chem_structural_formula("U-PV") is False
    assert _chem_ast_to_sympy("H-H") is None

    # Physics algebra must not be hijacked as unlabeled chem equations
    assert _is_unlabeled_chem_equation("A = B") is False
    assert _is_unlabeled_chem_equation("2H2 + O2 = 2H2O") is True

    # Exponent DoS guard in Decimal & AST
    assert _compare_decimal_tracks("1.0", "1e9999999", "linear_rel") is None
    assert _chem_ast_to_sympy("x**100") is None


def test_three_track_decimal_and_ast_equivalence() -> None:
    # Track 1: log (abs <= 0.02)
    assert _compare_decimal_tracks("1.70", "1.715", "log") is True
    assert _compare_decimal_tracks("1.70", "1.75", "log") is False

    # Track 2: sci_rel / linear_rel (rel <= 0.015)
    assert _compare_decimal_tracks(r"1.8\times 10^{-5}", "0.000018", "sci_rel") is True
    assert _compare_decimal_tracks("100", "101.4", "linear_rel") is True
    assert _compare_decimal_tracks("100", "102.0", "linear_rel") is False

    # Track 3: exact_int (tol == 0)
    assert _compare_decimal_tracks("4", "4", "exact_int") is True
    assert _compare_decimal_tracks("4", "4.01", "exact_int") is False

    # AST symbolic equivalence: K expression, log, fractions
    r_k = verify_chemistry_answer(
        "c^2(CO)/c(CO2)",
        r"\frac{[CO]^2}{[CO2]}",
        checker="check_equilibrium_k",
        subject_id="h_chem",
    )
    assert r_k.passed is True


def test_hchem_25_checkers_happy_and_adversarial() -> None:
    # 1. check_atom_balance: happy + coprime non-primitive rejection
    assert verify_chemistry_answer("2H2 + O2 = 2H2O", r"2H_2 + O_2 = 2H_2O", checker="check_atom_balance", subject_id="h_chem").passed is True
    r1 = verify_chemistry_answer("2H2 + O2 = 2H2O", "4H2 + 2O2 = 4H2O", checker="check_atom_balance", subject_id="h_chem")
    assert r1.passed is False and r1.misconception_code == "hc_atom_not_balanced"

    # 2. check_charge_balance: redox ionic eq + AlO2^-/[Al(OH)4]^- + hydrolysis arrow error
    assert verify_chemistry_answer(
        "MnO4- + 5Fe2+ + 8H+ = Mn2+ + 5Fe3+ + 4H2O",
        "MnO₄⁻ + 5Fe²⁺ + 8H⁺ = Mn²⁺ + 5Fe³⁺ + 4H₂O",
        checker="check_charge_balance",
        subject_id="h_chem",
    ).passed is True
    assert verify_chemistry_answer(
        "Al(OH)3 + OH- = AlO2- + 2H2O",
        "Al(OH)3 + OH- = [Al(OH)4]-",
        checker="check_charge_balance",
        subject_id="h_chem",
    ).passed is True
    r2_ch = verify_chemistry_answer("2Fe3+ + Fe = 3Fe2+", "Fe3+ + Fe = 2Fe2+", checker="check_charge_balance", subject_id="h_chem")
    assert r2_ch.passed is False and _mc(r2_ch) == "hc_charge_not_balanced"
    r2_hyd = verify_chemistry_answer(
        "CO3^2- + H2O ⇌ HCO3- + OH-",
        "CO3^2- + H2O = HCO3- + OH-",
        checker="check_charge_balance",
        subject_id="h_chem",
    )
    assert r2_hyd.passed is False and _mc(r2_hyd) == "hc_hydrolysis_eq_arrow_err"

    # 3. check_ionic_splitting: precipitate/weak-acid split trap + unspaced BaCl2+(NH4)2SO4
    assert verify_chemistry_answer(
        "Ba2+ + SO4^2- = BaSO4",
        "Ba2+ + SO4^2- = BaSO4↓",
        checker="check_ionic_splitting",
        subject_id="h_chem",
    ).passed is True
    r3_split = verify_chemistry_answer(
        "CaCO3 + 2H+ = Ca2+ + H2O + CO2↑",
        "Ca2+ + CO3^2- + 2H+ = Ca2+ + H2O + CO2↑",
        checker="check_ionic_splitting",
        subject_id="h_chem",
    )
    assert r3_split.passed is False and _mc(r3_split) == "hc_weak_electrolyte_split"
    assert verify_chemical_equation("BaCl2+(NH4)2SO4=BaSO4+2NH4Cl", "BaCl2 + (NH4)2SO4 = BaSO4 + 2NH4Cl", subject_id="h_chem").passed is True

    # 4. check_redox_electrons: -ne^- forms + medium mismatch
    assert verify_chemistry_answer(
        "Al + 4OH- = [Al(OH)4]- + 3e-",
        "Al - 3e- + 4OH- = [Al(OH)4]-",
        checker="check_redox_electrons",
        subject_id="h_chem",
    ).passed is True
    r4_med = verify_chemistry_answer(
        "O2 + 4e- + 2H2O = 4OH-",
        "O2 + 4e- + 4H+ = 2H2O",
        checker="check_redox_electrons",
        subject_id="h_chem",
    )
    assert r4_med.passed is False and _mc(r4_med) == "hc_redox_medium_pad_err"

    # 5. check_stp_224_trap: symbolic N_A equivalence & non-gas trap
    assert verify_chemistry_answer("0.5N_A", r"\frac{1}{2}N_A", checker="check_stp_224_trap", subject_id="h_chem").passed is True
    r5 = verify_chemistry_answer("无法计算（标况下水为液态）", "1", checker="check_stp_224_trap", question="标准状况下 22.4 L 水的物质的量为多少？", subject_id="h_chem")
    assert r5.passed is False and _mc(r5) == "hc_stp_224_non_gas"

    # 6. check_limiting_reagent
    assert verify_chemistry_answer("0.3 mol", "0.30", checker="check_limiting_reagent", subject_id="h_chem").passed is True
    r6 = verify_chemistry_answer("0.3 mol", "0.4 mol", checker="check_limiting_reagent", subject_id="h_chem", problem_context={"excess_reagent_value": "0.4"})
    assert r6.passed is False and _mc(r6) == "hc_limiting_reagent_miss"

    # 7. check_equilibrium_k: solid omission + inverted K
    r7_sol = verify_chemistry_answer("c^2(CO)/c(CO2)", "c^2(CO)/(c(C)*c(CO2))", checker="check_equilibrium_k", subject_id="h_chem")
    assert r7_sol.passed is False and _mc(r7_sol) == "hc_eq_solid_in_k_expr"
    r7_inv = verify_chemistry_answer("c^2(CO)/c(CO2)", "c(CO2)/c^2(CO)", checker="check_equilibrium_k", subject_id="h_chem")
    assert r7_inv.passed is False and _mc(r7_inv) == "hc_eq_flag_const_var_err"

    # 8. check_lechatelier_shift
    assert verify_chemistry_answer("正向移动", "向右移动", checker="check_lechatelier_shift", subject_id="h_chem").passed is True
    r8 = verify_chemistry_answer("正向移动", "逆向移动", checker="check_lechatelier_shift", subject_id="h_chem")
    assert r8.passed is False and _mc(r8) == "hc_lechatelier_temp_dir"

    # 9. check_ph_mixing
    assert verify_chemistry_answer("1.7", "1.71", checker="check_ph_mixing", question="求混合溶液的 pH", subject_id="h_chem").passed is True
    r9_dil = verify_chemistry_answer("6.9", "8", checker="check_ph_mixing", question="将稀盐酸无限稀释后 pH 约为多少？", subject_id="h_chem")
    assert r9_dil.passed is False and _mc(r9_dil) == "hc_ph_dilute_cross_7"
    r9_kw = verify_chemistry_answer("6", "7", checker="check_ph_mixing", question="100℃ 时 Kw=10^-12，中性溶液的 pH 为多少？", subject_id="h_chem")
    assert r9_kw.passed is False and _mc(r9_kw) == "hc_kw_temp_neutral_ph7"

    # 10. check_electrochem_poles
    assert verify_chemistry_answer("正极", "正极", checker="check_electrochem_poles", subject_id="h_chem").passed is True
    r10 = verify_chemistry_answer("正极", "阳极", checker="check_electrochem_poles", subject_id="h_chem")
    assert r10.passed is False and _mc(r10) == "hc_electrochem_pole_swap"

    # 11. check_organic_valence
    assert verify_chemistry_answer("C4H8O2", "C4H8O2", checker="check_organic_valence", subject_id="h_chem").passed is True
    r11 = verify_chemistry_answer("C4H8O2", "C4H10O2", checker="check_organic_valence", subject_id="h_chem")
    assert r11.passed is False and _mc(r11) == "hc_organic_valence_over"

    # 12. check_molarity_solution
    assert verify_chemistry_answer("20%", "0.2", checker="check_molarity_solution", subject_id="h_chem").passed is True
    r12 = verify_chemistry_answer("偏高", "偏低", checker="check_molarity_solution", question="配制一定物质的量浓度溶液时俯视容量瓶刻度线", subject_id="h_chem")
    assert r12.passed is False and _mc(r12) == "hc_volumetric_flask_err"

    # 13. check_thermochem_hess
    assert verify_chemistry_answer(
        "H2(g) + 1/2O2(g) = H2O(l) ΔH = -285.8 kJ/mol",
        "H2(g) + 0.5O2(g) = H2O(l) ΔH = -285.8",
        checker="check_thermochem_hess",
        subject_id="h_chem",
    ).passed is True
    r13_state = verify_chemistry_answer(
        "H2(g) + 1/2O2(g) = H2O(l) ΔH = -285.8 kJ/mol",
        "H2 + 1/2O2 = H2O ΔH = -285.8 kJ/mol",
        checker="check_thermochem_hess",
        subject_id="h_chem",
    )
    assert r13_state.passed is False and _mc(r13_state) == "hc_thermochem_state_coef"
    r13_sign = verify_chemistry_answer("-393.5 kJ/mol", "+393.5 kJ/mol", checker="check_thermochem_hess", subject_id="h_chem")
    assert r13_sign.passed is False and _mc(r13_sign) == "hc_hess_law_rev_sign"

    # 14. check_ice_table_kp
    assert verify_chemistry_answer("Kp = 6.75", r"\frac{27}{4}", checker="check_ice_table_kp", subject_id="h_chem").passed is True
    r14 = verify_chemistry_answer("6.75", "1.5", checker="check_ice_table_kp", subject_id="h_chem")
    assert r14.passed is False and _mc(r14) == "hc_kp_mole_frac_err"

    # 15. check_three_conservations
    assert verify_chemistry_answer(
        "c(Na+) + c(H+) = c(OH-) + c(HCO3-) + 2c(CO3^2-)",
        "c(Na+) + c(H+) - c(OH-) - c(HCO3-) - 2c(CO3^2-) = 0",
        checker="check_three_conservations",
        subject_id="h_chem",
    ).passed is True
    r15 = verify_chemistry_answer(
        "c(Na+) + c(H+) = c(OH-) + c(HCO3-) + 2c(CO3^2-)",
        "c(Na+) + c(H+) = c(OH-) + c(HCO3-) + c(CO3^2-)",
        checker="check_three_conservations",
        subject_id="h_chem",
    )
    assert r15.passed is False and _mc(r15) == "hc_material_proton_bal_err"

    # 16. check_ksp_precipitation
    assert verify_chemistry_answer("2.0×10^-4 mol/L", "0.0002", checker="check_ksp_precipitation", subject_id="h_chem").passed is True
    r16 = verify_chemistry_answer("2.0×10^-4", "5.66×10^-6", checker="check_ksp_precipitation", question="分步沉淀先后顺序计算", subject_id="h_chem")
    assert r16.passed is False and _mc(r16) == "hc_ksp_step_precip_err"

    # 17. check_electron_config
    assert verify_chemistry_answer("[Ar]3d5 4s1", "1s2 2s2 2p6 3s2 3p6 4s1 3d5", checker="check_electron_config", subject_id="h_chem").passed is True
    r17_cr = verify_chemistry_answer("[Ar]3d5 4s1", "[Ar]3d4 4s2", checker="check_electron_config", subject_id="h_chem")
    assert r17_cr.passed is False and _mc(r17_cr) == "hc_cr_cu_hund_exception"
    r17_ion = verify_chemistry_answer("[Ar]3d6", "[Ar]3d4 4s2", checker="check_electron_config", subject_id="h_chem")
    assert r17_ion.passed is False and _mc(r17_ion) == "hc_ion_lose_4s_first_err"

    # 18. check_periodic_property
    assert verify_chemistry_answer("r(O^2-) > r(F-) > r(Na+)", "r(Na+) < r(F-) < r(O^2-)", checker="check_periodic_property", subject_id="h_chem").passed is True
    r18 = verify_chemistry_answer("N > O > C", "O > N > C", checker="check_periodic_property", question="比较 C、N、O 第一电离能大小", subject_id="h_chem")
    assert r18.passed is False and _mc(r18) == "hc_ie1_anomaly_miss"

    # 19. check_vsepr_hybrid
    assert verify_chemistry_answer("V形", "折线形", checker="check_vsepr_hybrid", subject_id="h_chem").passed is True
    r19 = verify_chemistry_answer("三角锥形", "四面体形", checker="check_vsepr_hybrid", subject_id="h_chem")
    assert r19.passed is False and _mc(r19) == "hc_vsepr_model_vs_shape"

    # 20. check_crystal_unit_cell
    assert verify_chemistry_answer("(1/2, 1/2, 1/2)", "(0.5, 0.5, 0.5)", checker="check_crystal_unit_cell", subject_id="h_chem").passed is True
    assert verify_chemistry_answer("4*M/(N_A*a^3*10^-30)", "4M/(N_A*(a*10^-10)^3)", checker="check_crystal_unit_cell", subject_id="h_chem").passed is True
    r20 = verify_chemistry_answer("8.96", "8.96e-30", checker="check_crystal_unit_cell", subject_id="h_chem")
    assert r20.passed is False and _mc(r20) == "hc_cell_density_unit_pm"

    # 21. check_organic_stoich_isomer
    assert verify_chemistry_answer("4", "4", checker="check_organic_stoich_isomer", subject_id="h_chem").passed is True
    r21 = verify_chemistry_answer("4", "5", checker="check_organic_stoich_isomer", subject_id="h_chem")
    assert r21.passed is False and _mc(r21) == "hc_organic_isomer_count"

    # 22. check_titration_quantitative
    assert verify_chemistry_answer("偏高", "偏大", checker="check_titration_quantitative", subject_id="h_chem").passed is True
    r22 = verify_chemistry_answer("偏高", "偏低", checker="check_titration_quantitative", subject_id="h_chem")
    assert r22.passed is False and _mc(r22) == "hc_titration_vol_dir_err"

    # 23. check_experiment_process_logic
    assert verify_chemistry_answer("饱和食盐水 -> 浓硫酸", "饱和食盐水、浓硫酸", checker="check_experiment_process_logic", subject_id="h_chem").passed is True
    r23 = verify_chemistry_answer("饱和食盐水 -> 浓硫酸", "浓硫酸 -> 饱和食盐水", checker="check_experiment_process_logic", question="除杂和干燥顺序", subject_id="h_chem")
    assert r23.passed is False and _mc(r23) == "hc_exp_gas_purify_order"

    # 24. check_substance_classification
    assert verify_chemistry_answer("混合物", "混合物", checker="check_substance_classification", subject_id="h_chem").passed is True
    r24 = verify_chemistry_answer("两性氧化物", "碱性氧化物", checker="check_substance_classification", subject_id="h_chem")
    assert r24.passed is False and _mc(r24) == "hc_oxide_class_cross_err"

    # 25. check_reaction_rate
    assert verify_chemistry_answer("0.6 mol/(L·min)", "0.01 mol/(L·s)", checker="check_reaction_rate", subject_id="h_chem").passed is True
    r25 = verify_chemistry_answer("0.1", "0.2", checker="check_reaction_rate", subject_id="h_chem")
    assert r25.passed is False and _mc(r25) == "hc_rate_stoich_var_err"


def test_hchem_verify_chemistry_steps_extensions_and_gibberish() -> None:
    # Thermochemical + half-reaction + numeric step verification
    res_ok = verify_chemistry_steps(
        [
            "H2(g) + 1/2O2(g) = H2O(l) ΔH = -285.8 kJ/mol",
            "负极: Al - 3e- + 4OH- = [Al(OH)4]-",
            "n = 4.4 / 44 = 0.1 mol",
        ],
        subject_id="h_chem",
    )
    assert res_ok is not None and res_ok["all_valid"] is True

    # Missing state tags in thermochemical step caught deterministically
    res_bad_state = verify_chemistry_steps(
        ["H2 + 1/2O2 = H2O ΔH = -285.8 kJ/mol"],
        subject_id="h_chem",
    )
    assert res_bad_state is not None
    assert res_bad_state["all_valid"] is False
    assert res_bad_state["misconception_code"] == "hc_thermochem_state_coef"

    # Gibberish step safety preserved
    assert verify_chemistry_steps(["blarg_not_a_chem_step"], expected_answer="x", subject_id="j_chem") is None
    assert verify_chemistry_steps(["2H2 + O2 = 2H2O", "blarg_not_a_chem_step"], subject_id="j_chem") is None


def test_jchem_regression_and_isolation_boundary() -> None:
    # HS-only checkers strictly blocked under j_chem and NEVER emit hc_*
    for hs_checker in sorted(_HCHEM_ONLY_CHECKERS):
        res = verify_chemistry_answer("2H2+O2=2H2O", "4H2+2O2=4H2O", checker=hs_checker, subject_id="j_chem")
        assert res.passed is False
        assert not str(res.misconception_code).startswith("hc_")

    # HS concepts blocked in j_chem answers
    r_mol = verify_chemistry_answer("4.4 g", "0.1 mol", subject_id="j_chem")
    assert r_mol.passed is False
    assert r_mol.misconception_code == "jc_quant_ratio_unit_err"

    # j_chem unit mismatch NOT silently stripped
    r_unit = dispatch_stem_answer("8.8 g", "8.8", subject_id="j_chem")
    assert r_unit is not None and r_unit.passed is False


def test_kc_templates_hchem_46_v1_plus_45_v2_union() -> None:
    # 1. Preserve all 46 v1 legacy templates including m3.k3
    v1_keys = [k for k in h_chem_templates.TEMPLATES if k.startswith("h_chem.m")]
    v2_keys = [k for k in h_chem_templates.TEMPLATES if k.startswith("h_chem.u")]
    assert len(v1_keys) == 46
    assert "h_chem.m3.k3" in h_chem_templates.TEMPLATES
    assert len(v2_keys) == 45
    assert len(set(h_chem_templates.TEMPLATES.values())) == 91

    # 2. Verify exact 45 union against subjects/h_chem/units/u*.json & exemplars
    assert HCHEM_UNITS_DIR.exists(), f"Missing subjects/h_chem units dir: {HCHEM_UNITS_DIR}"
    disk_kcs: dict[str, dict] = {}
    for p in sorted(HCHEM_UNITS_DIR.glob("u*.json")):
        u = json.loads(p.read_text(encoding="utf-8"))
        for sk in u.get("sub_kcs", []):
            disk_kcs[sk["sub_kc_id"]] = sk
    anchors = {k for k, v in disk_kcs.items() if v.get("is_placement_anchor")}
    flagships = {kid for kid in FLAGSHIP_32_IDS if kid.startswith("h_chem.")}
    if S2B_EXEMPLARS.exists():
        ex_raw = json.loads(S2B_EXEMPLARS.read_text(encoding="utf-8"))
        ex_list = ex_raw if isinstance(ex_raw, list) else ex_raw.get("exemplars", [])
        assert flagships == {
            x["sub_kc_id"] for x in ex_list if str(x.get("sub_kc_id", "")).startswith("h_chem.")
        }
    expected_union = anchors | flagships
    assert len(anchors) == 35 and len(flagships) == 16 and len(expected_union) == 45
    assert set(v2_keys) == expected_union

    # 3. Validate all 45 v2 templates for quality, seen/unseen distinction, KaTeX, CJK overlap, valid hc_* codes
    all_120 = _load_all_120_hc_codes()
    for k in sorted(v2_keys):
        assert k in KC_TEMPLATE_REGISTRY
        fn = h_chem_templates.TEMPLATES[k]
        s_seen = dataclasses.asdict(fn(random.Random(101), unseen=False))
        s_unseen = dataclasses.asdict(fn(random.Random(202), unseen=True))
        assert s_seen["stem_zh"] != s_unseen["stem_zh"], f"{k} seen and unseen stems must differ"

        for spec_d in (s_seen, s_unseen):
            opts_zh = [spec_d["correct_zh"]] + [x[0] for x in spec_d["distractors"]]
            opts_en = [spec_d["correct_en"]] + [x[1] for x in spec_d["distractors"]]
            assert len(opts_zh) == 4 and len(set(opts_zh)) == 4, f"{k} duplicate zh options"
            assert len(opts_en) == 4 and len(set(opts_en)) == 4, f"{k} duplicate en options"
            assert len(spec_d["steps_zh"]) == 3, f"{k} must have 3 steps_zh"
            for txt in [spec_d["stem_zh"], spec_d["stem_en"], spec_d["explanation_zh"], spec_d["explanation_en"], *opts_zh, *opts_en, *spec_d["steps_zh"]]:
                assert "{{" not in txt, f"{k} contains plain {{{{"
                assert txt.count("$") % 2 == 0, f"{k} unbalanced KaTeX $: {txt}"
                for leak in ("h_chem.", "check_", "hc_", "kc_spec"):
                    assert leak not in txt, f"{k} leaked internal token {leak}"
            for item in spec_d["distractors"]:
                assert len(item) >= 3 and item[2] in all_120, f"{k} invalid misc code {item}"

        # CJK bigram overlap with Sub-KC name_zh
        name_zh = disk_kcs[k]["name_zh"]
        cjk = "".join(re.findall(r"[\u4e00-\u9fff]+", name_zh))
        bigrams = {cjk[i : i + 2] for i in range(len(cjk) - 1)}
        hay = s_seen["stem_zh"] + s_seen["explanation_zh"] + s_seen["correct_zh"] + "".join(s_seen["steps_zh"])
        if bigrams:
            assert any(bg in hay for bg in bigrams), f"{k} lacks CJK bigram overlap with {name_zh}"


def test_r1_weak_electrolyte_split_branch2_and_redox_medium_guard() -> None:
    # Branch 2 counter-ion cancellation: CH3COOH split into H+ + CH3COO- -> CH3COO- cancels
    r_acid = verify_chemical_equation("H+ + OH- = H2O", "CH3COOH + OH- = CH3COO- + H2O", subject_id="h_chem")
    assert r_acid.passed is False and _mc(r_acid) == "hc_weak_electrolyte_split"

    # Branch 2 insoluble carbonate split: CaCO3 split into Ca^2+ + CO3^2- -> Ca^2+ cancels
    r_carb = verify_chemical_equation("CO3^2- + 2H+ = H2O + CO2", "CaCO3 + 2H+ = Ca^2+ + H2O + CO2", subject_id="h_chem")
    assert r_carb.passed is False and _mc(r_carb) == "hc_weak_electrolyte_split"

    # Non-redox NH4+ + OH- must NOT trigger hc_redox_medium_pad_err
    r_non_redox = verify_chemical_equation("NH4+ + H+ = NH3*H2O", "NH4+ + OH- = NH3*H2O", subject_id="h_chem")
    assert r_non_redox.passed is False and _mc(r_non_redox) != "hc_redox_medium_pad_err"

    # H2O excluded from Branch 2 so true redox half-reaction medium mismatch emits hc_redox_medium_pad_err
    r_redox = verify_chemical_equation("O2 + 4H+ + 4e- = 2H2O", "O2 + 2H2O + 4e- = 4OH-", subject_id="h_chem")
    assert r_redox.passed is False and _mc(r_redox) == "hc_redox_medium_pad_err"


def test_r2_unparenthesized_latex_log_and_sqrt_ast_sympy() -> None:
    import sympy as sp

    expr_lg = _chem_ast_to_sympy(r"\lg 10^{-5}")
    assert expr_lg is not None and sp.simplify(expr_lg - (-5)) == 0

    expr_neg_lg = _chem_ast_to_sympy(r"-\lg 10^{-5}")
    assert expr_neg_lg is not None and sp.simplify(expr_neg_lg - 5) == 0

    expr_sci = _chem_ast_to_sympy(r"\lg 1.8e-5")
    assert expr_sci is not None and abs(float(expr_sci.evalf()) - (-4.74472749)) < 1e-6

    expr_var = _chem_ast_to_sympy(r"\lg \text{K}_a")
    assert expr_var is not None and len(expr_var.free_symbols) == 1

    # Numeric comparison through verify_chemistry_answer
    r_ph = verify_chemistry_answer("5", r"-\lg(1.0\times 10^{-5})", checker="check_ph_kw_calculation", subject_id="h_chem")
    assert r_ph.passed is True


def test_r3_decimal_unicode_superscripts_fractional_powers_and_ast_cap() -> None:
    from decimal import Decimal
    import sympy as sp

    d_uni = chem._parse_chem_decimal("1.8×10⁻⁵")
    assert d_uni == Decimal("0.000018")

    d_frac = chem._parse_chem_decimal(r"10^{-5.4}")
    assert d_frac is not None and abs(float(d_frac) - 10 ** (-5.4)) < 1e-12

    d_frac_sci = chem._parse_chem_decimal(r"1.8\times 10^{-5.4}")
    assert d_frac_sci is not None and abs(float(d_frac_sci) - 1.8 * 10 ** (-5.4)) < 1e-12

    # Base-10 AST cap raised to 1000 while keeping non-10 and nested DoS guards
    expr_101 = _chem_ast_to_sympy("10**-101")
    assert expr_101 is not None and sp.simplify(expr_101 - sp.Rational(1, 10**101)) == 0
    assert _chem_ast_to_sympy("(10**1000)**100") is None
    assert _chem_ast_to_sympy("x**100") is None


def test_r4_unlabeled_chem_equation_filters_and_c_species() -> None:
    # Physics/algebra expressions must be rejected (False)
    for non_chem in ("PV = VP", "P + H = PH", "2In = In2", "H2V = H3V", "K = C", "pH = 7"):
        assert not _is_unlabeled_chem_equation(non_chem), f"Falsely accepted non-chem: {non_chem}"

    # Real unlabeled chemistry equations must be accepted (True)
    for chem_eq in ("2NO2 = N2O4", "3C2H2 = C6H6", "H2 + I2 = 2HI", "2H2 + O2 = 2H2O", "2K + I2 = 2KI", "CO + H2O = CO2 + H2"):
        assert _is_unlabeled_chem_equation(chem_eq), f"Falsely rejected chem: {chem_eq}"

    # Labeled chem equation spares K + I = KI while rejecting physics PV = VP
    assert chem._is_labeled_chem_equation("K + I = KI")
    assert not chem._is_labeled_chem_equation("PV = VP")

    # c(species) detector accepts chemistry and rejects physics
    assert chem._has_chem_c_species("c(H+)")
    assert chem._has_chem_c_species("c^2(NH3)")
    assert not chem._has_chem_c_species("c(N)")
    assert not chem._has_chem_c_species("c(PV)")
    assert not chem._has_chem_c_species("c(In2)")
    assert not chem._has_chem_c_species("c(P1V2)")


def test_c1_verify_chemistry_steps_units_and_parenthesized_lhs() -> None:
    res_hess = verify_chemistry_steps(["ΔH = -110.5 - 283.0 = -393.5 kJ/mol"], subject_id="h_chem")
    assert res_hess is not None and res_hess["all_valid"] is True

    res_mole = verify_chemistry_steps(["n = 2.8 / 28 = 0.1 mol", "V = 0.1 * 22.4 = 2.24 L"], subject_id="h_chem")
    assert res_mole is not None and res_mole["all_valid"] is True

    res_paren_err = verify_chemistry_steps(["n(H2) = 4 / 2 = 2 mol", "V(H2) = 2 * 22.4 = 22.4 L"], subject_id="h_chem")
    assert res_paren_err is not None and res_paren_err["all_valid"] is False and res_paren_err["earliest_error_step"] == 2

    assert verify_chemistry_steps(["completely invalid gibberish step"], subject_id="h_chem") is None


def test_c2_alkene_double_bond_equations_parse_and_verify() -> None:
    eq1 = verify_chemical_equation("CH2=CH2 + Br2 = CH2Br-CH2Br", "Br2 + CH2=CH2 = CH2Br-CH2Br", subject_id="h_chem")
    assert eq1.passed is True

    eq2 = verify_chemical_equation("CH2=CH2 + H2O = CH3CH2OH", r"H2O + CH2=CH2 \xrightarrow{催化剂} CH3CH2OH", subject_id="h_chem")
    assert eq2.passed is True

    eq3 = verify_chemical_equation("CH2=CH2 + 3O2 = 2CO2 + 2H2O", "3O2 + CH2=CH2 = 2H2O + 2CO2", subject_id="h_chem")
    assert eq3.passed is True

    parsed = chem.parse_chemical_equation("CH2=CH2 + 3O2 = 2CO2 + 2H2O")
    assert parsed is not None and len(parsed[0]) == 2 and len(parsed[1]) == 2
    meta = chem.extract_equation_metadata("CH2=CH2 + 3O2 = 2CO2 + 2H2O")
    assert meta["arrow_kind"] == "=" and "split_eq" in meta


def test_c3_latex_text_subscripts_grouping_brackets_and_nested_frac() -> None:
    r_k = verify_chemistry_answer(
        r"\frac{[\text{NH}_3]^2}{[\text{N}_2][\text{H}_2]^3}",
        r"\frac{c^2(\text{NH}_3)}{c(\text{N}_2)\cdot c^3(\text{H}_2)}",
        checker="check_equilibrium_k",
        subject_id="h_chem",
    )
    assert r_k.passed is True

    r_cons = verify_chemistry_answer(
        r"c(Na+) + c(H+) = c(OH-) + c(HCO3-) + 2c(CO3^2-)",
        r"c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + c(\text{HCO}_3^-) + 2c(\text{CO}_3^{2-})",
        checker="check_three_conservations",
        subject_id="h_chem",
    )
    assert r_cons.passed is True

    r_grp = verify_chemistry_answer(
        r"2*c(CO3^2-) + 2*c(HCO3-) + 2*c(H2CO3)",
        r"2[c(CO3^2-) + c(HCO3-) + c(H2CO3)]",
        checker="check_three_conservations",
        subject_id="h_chem",
    )
    assert r_grp.passed is True

    r_cell = verify_chemistry_answer(
        r"\frac{4M}{N_A a^3 \times 10^{-30}}",
        r"\frac{4M}{N_A \cdot (a \times 10^{-10})^3}",
        checker="check_crystal_cell_density",
        subject_id="h_chem",
    )
    assert r_cell.passed is True


def test_c4_thermochem_hess_species_bound_state_tags() -> None:
    r1 = verify_chemistry_answer(
        "C(s) + H2O(g) = CO(g) + H2(g)",
        "H2O(g) + C(s) = H2(g) + CO(g)",
        checker="check_thermochem_hess",
        subject_id="h_chem",
    )
    assert r1.passed is True

    r1_dh = verify_chemistry_answer(
        "C(s) + H2O(g) = CO(g) + H2(g) ΔH = +131.3 kJ/mol",
        "H2O(g) + C(s) = H2(g) + CO(g) ΔH = +131.3 kJ/mol",
        checker="check_thermochem_hess",
        subject_id="h_chem",
    )
    assert r1_dh.passed is True

    r2 = verify_chemistry_answer(
        "C(s) + 1/2O2(g) = CO(g)",
        "1/2O2(g) + C(s) = CO(g)",
        checker="check_thermochem_hess",
        subject_id="h_chem",
    )
    assert r2.passed is True

    # Wrong phase on same species still fails with hc_thermochem_state_coef
    r_bad_phase = verify_chemistry_answer(
        "C(s) + H2O(g) = CO(g) + H2(g)",
        "C(s) + H2O(l) = CO(g) + H2(g)",
        checker="check_thermochem_hess",
        subject_id="h_chem",
    )
    assert r_bad_phase.passed is False and _mc(r_bad_phase) == "hc_thermochem_state_coef"


def test_c5_c6_c7_flow_ph_window_stp_c5h12_and_equivalences() -> None:
    # C5: organic hc_flow_ph_window_err without problem_context["misconception_code"]
    r_flow = verify_chemistry_answer(
        "调节pH至3.2~4.7使Fe3+沉淀",
        "pH=1",
        checker="check_experiment_process_logic",
        question="除杂时调节pH范围控制Fe3+沉淀",
        subject_id="h_chem",
    )
    assert r_flow.passed is False and _mc(r_flow) == "hc_flow_ph_window_err"

    r_ksp_flow = verify_chemistry_answer(
        "pH=3.5",
        "pH=6",
        checker="check_ksp_precipitation",
        question="工业流程调节pH除杂沉淀Fe3+的pH范围",
        subject_id="h_chem",
    )
    assert r_ksp_flow.passed is False and _mc(r_ksp_flow) == "hc_flow_ph_window_err"

    # C6: C5H12 / 戊烷 STP non-gas trap even with "大于 NA" expected
    r_stp = verify_chemistry_answer(
        "大于 NA",
        "1 NA",
        checker="check_stp_224_trap",
        question="标况下22.4 L C5H12（戊烷）所含分子数",
        subject_id="h_chem",
    )
    assert r_stp.passed is False and _mc(r_stp) == "hc_stp_224_non_gas"

    # C7: 偏大/偏高 equivalence & $\text{sp}^3$ / sp3 equivalence
    r_mol = verify_chemistry_answer("偏高", "偏大", checker="check_molarity_solution", subject_id="h_chem")
    assert r_mol.passed is True

    r_hyb = verify_chemistry_answer("sp3", r"$\text{sp}^3$", checker="check_vsepr_hybrid", subject_id="h_chem")
    assert r_hyb.passed is True


def test_c8_all_45_v2_templates_multi_seed_variation() -> None:
    v2_keys = [k for k in h_chem_templates.TEMPLATES if k.startswith("h_chem.u")]
    assert len(v2_keys) == 45
    seeds = (1, 7, 42, 99)
    for k in sorted(v2_keys):
        fn = h_chem_templates.TEMPLATES[k]
        seen_stems = {fn(random.Random(s), unseen=False).stem_zh for s in seeds}
        unseen_stems = {fn(random.Random(s), unseen=True).stem_zh for s in seeds}
        assert len(seen_stems) >= 2, f"{k} seen mode is static across seeds {seeds}"
        assert len(unseen_stems) >= 2, f"{k} unseen mode is static across seeds {seeds}"
        assert not (seen_stems & unseen_stems), f"{k} seen and unseen stems overlap"


def test_r3_braced_exponents_and_coeff_before_functions_in_ast() -> None:
    import sympy as sp

    # 1. Braced exponents preserved until _replace_balanced_carets
    assert _chem_ast_to_sympy("10^{2+3}") == 100000
    assert _chem_ast_to_sympy("10^{2*3}") == 1000000
    assert verify_chemistry_answer("103", "10^{2+3}", checker="check_equilibrium_k", subject_id="h_chem").passed is False
    assert verify_chemistry_answer(r"10^{5}", r"10^{2+3}", checker="check_equilibrium_k", subject_id="h_chem").passed is True
    assert verify_chemistry_answer(r"\sqrt{K_a \cdot c_0}", r"(K_a\cdot c_0)^{1/2}", checker="check_equilibrium_k", subject_id="h_chem").passed is True
    assert verify_chemistry_answer("10**(pH-14)", r"10^{\text{pH}-14}", checker="check_ph_mixing", subject_id="h_chem").passed is True
    assert sp.simplify(_chem_ast_to_sympy(r"10^{\text{pH}-14}") - 10 ** (sp.Symbol("pH") - 14)) == 0
    assert sp.simplify(_chem_ast_to_sympy(r"(K_{sp}/4)^{1/3}") - (sp.Symbol("K_sp") / 4) ** sp.Rational(1, 3)) == 0
    assert verify_chemistry_answer("1.8e-5", "1.8×10⁻⁵", checker="check_equilibrium_k", subject_id="h_chem").passed is True
    assert _chem_ast_to_sympy("10^{-5.4}") is not None
    assert verify_chemistry_answer(r"c(\text{CO}_3^{2-}) + c(\text{H}^+)", r"c(CO3^2-) + c(H+)", checker="check_three_conservations", subject_id="h_chem").passed is True

    # 2. Coefficients before \sqrt, \lg, \ln, \log
    assert sp.simplify(_chem_ast_to_sympy(r"2\sqrt{2}") - sp.sqrt(8)) == 0
    assert verify_chemistry_answer(r"\sqrt{8}", r"2\sqrt{2}", checker="check_equilibrium_k", subject_id="h_chem").passed is True
    assert sp.simplify(_chem_ast_to_sympy(r"(a+b)\sqrt{2}") - (sp.Symbol("a") + sp.Symbol("b")) * sp.sqrt(2)) == 0
    assert sp.simplify(_chem_ast_to_sympy(r"2\lg(10)") - 2) == 0
    assert sp.simplify(_chem_ast_to_sympy(r"2\lg 10^{-5}") - (-10)) == 0
    assert sp.simplify(_chem_ast_to_sympy(r"2\ln(2)") - sp.log(4)) == 0
    assert sp.simplify(_chem_ast_to_sympy(r"2\ln 2") - sp.log(4)) == 0
    assert abs(float(_chem_ast_to_sympy(r"0.0592\lg(0.01)").evalf()) - (-0.1184)) < 1e-12
    assert sp.simplify(_chem_ast_to_sympy(r"2\log_{10}(100)") - 4) == 0
    assert verify_chemistry_answer("-0.1184", r"0.0592\lg(0.01)", checker="check_equilibrium_k", subject_id="h_chem").passed is True
    assert sp.simplify(_chem_ast_to_sympy(r"\lg\sqrt{10}") - sp.Rational(1, 2)) == 0


def test_r3_steps_unit_conversions_and_nested_paren_lhs() -> None:
    # Metric/SI unit conversions pass when equivalent and fail when wrong
    for valid_step in (
        "V = 100 mL = 0.1 L",
        "V = 100 cm3 = 0.1 dm3 = 0.1 L = 100 mL",
        "m = 2.5 kg = 2500 g = 2500000 mg",
        "Q = 1.5 kJ = 1500 J",
        "ΔH = -285.8 kJ/mol = -285800 J/mol",
        "t = 0.5 h = 30 min = 1800 s",
        "c = 0.5 mol/L = 0.5 M",
        "v = 0.6 mol/(L·min) = 0.01 mol/(L·s)",
    ):
        res = verify_chemistry_steps([valid_step], subject_id="h_chem")
        assert res is not None and res["all_valid"] is True, f"Expected valid for {valid_step}, got {res}"

    for invalid_step in (
        "V = 100 mL = 1 L",
        "m = 2.5 kg = 250 g",
        "Q = 1.5 kJ = 150 J",
        "t = 2 min = 60 s",
        "c = 0.5 mol/L = 0.05 M",
        "V = 100 mL = 100 g",
    ):
        res = verify_chemistry_steps([invalid_step], subject_id="h_chem")
        assert res is not None and res["all_valid"] is False, f"Expected invalid for {invalid_step}, got {res}"

    # Nested parentheses in LHS (e.g., n(Ca(OH)2), c(Al(OH)4-))
    r_bad_nested = verify_chemistry_steps(["n(Ca(OH)2) = 7.4 / 74 = 0.2 mol"], subject_id="h_chem")
    assert r_bad_nested is not None and r_bad_nested["all_valid"] is False
    r_ok_nested = verify_chemistry_steps(["n(Ca(OH)2) = 7.4 / 74 = 0.1 mol"], subject_id="h_chem")
    assert r_ok_nested is not None and r_ok_nested["all_valid"] is True
    r_bad_conc = verify_chemistry_steps(["c(Al(OH)4-) = 0.2 / 2 = 0.5 mol/L"], subject_id="h_chem")
    assert r_bad_conc is not None and r_bad_conc["all_valid"] is False


def test_r3_parser_polish_thermochem_arrows_unspaced_eq_and_hchem_valence() -> None:
    # 1. \rightarrow / \longrightarrow in thermochem Hess checker
    assert verify_chemistry_answer(
        "C(s) + H2O(g) = CO(g) + H2(g); ΔH = +131.3 kJ/mol",
        r"H2O(g) + C(s) \rightarrow H2(g) + CO(g); ΔH = +131.3 kJ/mol",
        checker="check_thermochem_hess",
        subject_id="h_chem",
    ).passed is True
    assert verify_chemistry_answer(
        "C(s) + H2O(g) = CO(g) + H2(g); ΔH = +131.3 kJ/mol",
        r"H2O(g) + C(s) \longrightarrow H2(g) + CO(g); ΔH = +131.3 kJ/mol",
        checker="check_thermochem_hess",
        subject_id="h_chem",
    ).passed is True

    # 2. Unlabeled h_chem does NOT leak jc_valence_sum_nonzero
    r_vp = verify_chemistry_answer("VP", "VP", subject_id="h_chem")
    assert r_vp.passed is True
    r_vp_bad = verify_chemistry_answer("VP", "PV", subject_id="h_chem")
    assert r_vp_bad.passed is False and not str(r_vp_bad.misconception_code).startswith("jc_")
    assert verify_chemistry_answer("K2Cr2O7", "K_2Cr_2O_7", subject_id="h_chem").passed is True

    # 3. Unspaced '=' alongside alkene C=C and parenthesized alkyl single bonds
    assert verify_chemical_equation("CH2=CH2+3O2=2CO2+2H2O", "CH2=CH2 + 3O2 = 2CO2 + 2H2O", subject_id="h_chem").passed is True
    assert verify_chemical_equation("CH2=CH2 + Br2=CH2Br-CH2Br", "CH2=CH2 + Br2 = CH2Br-CH2Br", subject_id="h_chem").passed is True
    assert verify_chemical_equation(
        "CH2=CH(CH2-CH3) + Br2 -> CH2Br-CHBr(CH2-CH3)",
        "Br2 + CH2=CH(CH2-CH3) = CH2Br-CHBr(CH2-CH3)",
        subject_id="h_chem",
    ).passed is True
