"""Chemistry deterministic verification plugin (Track 0C + Phase 3, j_chem + h_chem).

Implements:
- Case-sensitive 118-element chemical formula & ion parser (CO != Co, NO != N).
- _unwrap_ion_guard_shell using balanced.read_group + strict ion charge syntax checks.
- 3-step Unicode normalization (charge superscripts -> NFKC -> minus/dot) without NFKC collapse.
- extract_equation_metadata & parse_chemical_equation_with_meta (2-tuple parse_chemical_equation preserved).
- 2-phase iterative _split_side & _normalize_minus_electrons (with 3-constraint +-ne- fallback).
- Fail-closed verify_chemical_equation with case-sensitive species/stoich maps,
  60+ species dual-branch weak-electrolyte intact-splitting signatures (excluding H2O from Branch 2).
- 3-track Decimal tolerance comparator (log 0.02 abs, sci_rel/linear_rel 0.015 with strict 0, exact_int 0)
  + bounded _chem_ast_to_sympy (zero eval/exec/bare sympify, anti-DoS exponent cap).
- All 34 chemistry.* checkers (9 check_jchem_* + 25 dedicated h_chem verifiers covering 120 hc_* codes)
  and extended verify_chemistry_steps.
"""

from __future__ import annotations

import ast
from collections import Counter
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import json
import math
import re
import time
from typing import Any, Callable, Literal, Mapping, Sequence
import unicodedata

from deeptutor.services.practice.math_verifier import _est_terms
from deeptutor.utils.latex.balanced import read_group

from .protocol import StemVerifyResult, make_misconception_result
from .univ_stem import (
    _bounded_math_text,
    _bounded_step_batch,
    _check_exponent_offset,
    _exponent_out_of_range,
    _fold_constant_logs,
    _simplify_checked,
    _within_calc_ast_budget,
)

__all__ = [
    "CHEMISTRY_CHECKER_NAMES",
    "INCOMPATIBLE_DESICCANTS",
    "JCHEM_ATOMIC_MASS",
    "JCHEM_GAS_PROPS",
    "JCHEM_PRECIPITATE_META",
    "JCHEM_RADICALS",
    "JCHEM_SOLUBILITY",
    "METAL_ACTIVITY_SERIES",
    "VALID_ELEMENTS",
    "balance_chemical_equation",
    "check_jchem_double_disp",
    "check_jchem_equation",
    "check_jchem_formula_mass",
    "check_jchem_formula_valence",
    "check_jchem_gas_apparatus",
    "check_jchem_impurity",
    "check_jchem_metal_disp",
    "check_jchem_numeric_ratio",
    "check_jchem_solubility",
    "extract_equation_metadata",
    "parse_chemical_equation",
    "parse_chemical_equation_with_meta",
    "parse_species",
    "verify_chemical_equation",
    "verify_chemistry_answer",
    "verify_chemistry_steps",
    "verify_double_displacement",
    "verify_formula_mass_calc",
    "verify_formula_valence",
    "verify_gas_apparatus_combo",
    "verify_impurity_removal",
    "verify_jchem_numeric_ratio",
    "verify_metal_displacement",
    "verify_solubility_mass_percent",
]


def _sv_ok(msg: str, exp: str = "", act: str = "") -> StemVerifyResult:
    return StemVerifyResult(
        passed=True,
        tier="stem_chemistry",
        zero_spoiler_hint="",
        details={"message": msg, "expected": exp, "actual": act},
    )


def _sv_fail(
    code: str,
    *,
    details: str = "",
    expected_answer: str = "",
    zh: bool = True,
) -> StemVerifyResult:
    d: dict[str, Any] = {"misconception_code": code}
    if details:
        d["message"] = details
    return make_misconception_result(
        passed=False,
        tier="stem_chemistry",
        misconception_code=code,
        expected_answer=expected_answer,
        zh=zh,
        details=d,
    )


VALID_ELEMENTS: frozenset[str] = frozenset(
    {
        "H",
        "He",
        "Li",
        "Be",
        "B",
        "C",
        "N",
        "O",
        "F",
        "Ne",
        "Na",
        "Mg",
        "Al",
        "Si",
        "P",
        "S",
        "Cl",
        "Ar",
        "K",
        "Ca",
        "Sc",
        "Ti",
        "V",
        "Cr",
        "Mn",
        "Fe",
        "Co",
        "Ni",
        "Cu",
        "Zn",
        "Ga",
        "Ge",
        "As",
        "Se",
        "Br",
        "Kr",
        "Rb",
        "Sr",
        "Y",
        "Zr",
        "Nb",
        "Mo",
        "Tc",
        "Ru",
        "Rh",
        "Pd",
        "Ag",
        "Cd",
        "In",
        "Sn",
        "Sb",
        "Te",
        "I",
        "Xe",
        "Cs",
        "Ba",
        "La",
        "Ce",
        "Pr",
        "Nd",
        "Pm",
        "Sm",
        "Eu",
        "Gd",
        "Tb",
        "Dy",
        "Ho",
        "Er",
        "Tm",
        "Yb",
        "Lu",
        "Hf",
        "Ta",
        "W",
        "Re",
        "Os",
        "Ir",
        "Pt",
        "Au",
        "Hg",
        "Tl",
        "Pb",
        "Bi",
        "Po",
        "At",
        "Rn",
        "Fr",
        "Ra",
        "Ac",
        "Th",
        "Pa",
        "U",
        "Np",
        "Pu",
        "Am",
        "Cm",
        "Bk",
        "Cf",
        "Es",
        "Fm",
        "Md",
        "No",
        "Lr",
        "Rf",
        "Db",
        "Sg",
        "Bh",
        "Hs",
        "Mt",
        "Ds",
        "Rg",
        "Cn",
        "Nh",
        "Fl",
        "Mc",
        "Lv",
        "Ts",
        "Og",
    }
)

ATOMIC_MASSES: dict[str, float] = {
    "H": 1.0,
    "He": 4.0,
    "Li": 7.0,
    "Be": 9.0,
    "B": 11.0,
    "C": 12.0,
    "N": 14.0,
    "O": 16.0,
    "F": 19.0,
    "Ne": 20.0,
    "Na": 23.0,
    "Mg": 24.0,
    "Al": 27.0,
    "Si": 28.0,
    "P": 31.0,
    "S": 32.0,
    "Cl": 35.5,
    "Ar": 40.0,
    "K": 39.0,
    "Ca": 40.0,
    "Mn": 55.0,
    "Fe": 56.0,
    "Cu": 64.0,
    "Zn": 65.0,
    "Br": 80.0,
    "Ag": 108.0,
    "I": 127.0,
    "Ba": 137.0,
    "Hg": 201.0,
    "Pb": 207.0,
}

CHEMISTRY_CHECKER_NAMES: tuple[str, ...] = (
    "check_atom_balance",
    "check_charge_balance",
    "check_crystal_unit_cell",
    "check_electrochem_poles",
    "check_electron_config",
    "check_equilibrium_k",
    "check_experiment_process_logic",
    "check_ice_table_kp",
    "check_ionic_splitting",
    "check_jchem_double_disp",
    "check_jchem_equation",
    "check_jchem_formula_mass",
    "check_jchem_formula_valence",
    "check_jchem_gas_apparatus",
    "check_jchem_impurity",
    "check_jchem_metal_disp",
    "check_jchem_numeric_ratio",
    "check_jchem_solubility",
    "check_ksp_precipitation",
    "check_lechatelier_shift",
    "check_limiting_reagent",
    "check_molarity_solution",
    "check_organic_stoich_isomer",
    "check_organic_valence",
    "check_periodic_property",
    "check_ph_mixing",
    "check_reaction_rate",
    "check_redox_electrons",
    "check_stp_224_trap",
    "check_substance_classification",
    "check_thermochem_hess",
    "check_three_conservations",
    "check_titration_quantitative",
    "check_vsepr_hybrid",
)

_CHECKER_TO_PRIMARY_CODE: dict[str, str] = {
    "check_atom_balance": "hc_atom_not_balanced",
    "check_charge_balance": "hc_charge_not_balanced",
    "check_crystal_unit_cell": "hc_unit_cell_share_err",
    "check_electrochem_poles": "hc_electrochem_pole_swap",
    "check_electron_config": "hc_cr_cu_hund_exception",
    "check_equilibrium_k": "hc_eq_solid_in_k_expr",
    "check_experiment_process_logic": "hc_exp_gas_purify_order",
    "check_ice_table_kp": "hc_kp_mole_frac_err",
    "check_ionic_splitting": "hc_weak_electrolyte_split",
    "check_jchem_double_disp": "jc_double_disp_no_driving",
    "check_jchem_equation": "jc_eq_atom_unbalanced",
    "check_jchem_formula_mass": "jc_formula_mr_add_mul_err",
    "check_jchem_formula_valence": "jc_valence_sum_nonzero",
    "check_jchem_gas_apparatus": "jc_gas_apparatus_funnel_seal",
    "check_jchem_impurity": "jc_impurity_intro_new_ion",
    "check_jchem_metal_disp": "jc_metal_activity_cu_acid",
    "check_jchem_numeric_ratio": "jc_eq_stoich_ratio_coef_miss",
    "check_jchem_solubility": "jc_solubility_per_100g_solution",
    "check_ksp_precipitation": "hc_ksp_precip_conv_err",
    "check_lechatelier_shift": "hc_lechatelier_temp_dir",
    "check_limiting_reagent": "hc_limiting_reagent_miss",
    "check_molarity_solution": "hc_conc_dilute_vol_mix",
    "check_organic_stoich_isomer": "hc_organic_isomer_count",
    "check_organic_valence": "hc_organic_valence_over",
    "check_periodic_property": "hc_periodic_radius_trend",
    "check_ph_mixing": "hc_ph_mix_no_neutralize",
    "check_reaction_rate": "hc_rate_stoich_var_err",
    "check_redox_electrons": "hc_redox_e_not_balanced",
    "check_stp_224_trap": "hc_stp_224_non_gas",
    "check_substance_classification": "hc_pure_mixture_allotrope_err",
    "check_thermochem_hess": "hc_thermochem_state_coef",
    "check_three_conservations": "hc_hydrolysis_ion_order",
    "check_titration_quantitative": "hc_titration_vol_dir_err",
    "check_vsepr_hybrid": "hc_vsepr_lp_omit_err",
}

INTACT_SPLIT_SIGNATURES: dict[str, tuple[tuple[str, str], ...]] = {
    # Weak acids & stepwise conjugate anions (HSO4^- is strong in aqueous -> strictly excluded)
    "CH3COOH": (("CH3COO^1-", "H^1+"),),
    "HCOOH": (("HCOO^1-", "H^1+"),),
    "H2CO3": (("H^1+", "HCO3^1-"), ("H^1+", "CO3^2-")),
    "HCO3^1-": (("H^1+", "CO3^2-"),),
    "HF": (("H^1+", "F^1-"),),
    "HClO": (("H^1+", "ClO^1-"),),
    "H2S": (("H^1+", "HS^1-"), ("H^1+", "S^2-")),
    "HS^1-": (("H^1+", "S^2-"),),
    "H2SO3": (("H^1+", "HSO3^1-"), ("H^1+", "SO3^2-")),
    "HSO3^1-": (("H^1+", "SO3^2-"),),
    "HNO2": (("H^1+", "NO2^1-"),),
    "H3PO4": (("H^1+", "H2PO4^1-"), ("H^1+", "HPO4^2-"), ("H^1+", "PO4^3-")),
    "H2PO4^1-": (("H^1+", "HPO4^2-"), ("H^1+", "PO4^3-")),
    "HPO4^2-": (("H^1+", "PO4^3-"),),
    "H2C2O4": (("H^1+", "HC2O4^1-"), ("H^1+", "C2O4^2-")),
    "HC2O4^1-": (("H^1+", "C2O4^2-"),),
    "H2SiO3": (("H^1+", "SiO3^2-"),),
    "HCN": (("H^1+", "CN^1-"),),
    "C6H5OH": (("C6H5O^1-", "H^1+"),),
    # Weak bases & water
    "NH3*H2O": (("NH4^1+", "OH^1-"),),
    "H2O": (("H^1+", "OH^1-"),),
    # Insoluble / slightly soluble salts & hydroxides
    "CaCO3": (("Ca^2+", "CO3^2-"),),
    "BaCO3": (("Ba^2+", "CO3^2-"),),
    "MgCO3": (("Mg^2+", "CO3^2-"),),
    "SrCO3": (("Sr^2+", "CO3^2-"),),
    "FeCO3": (("Fe^2+", "CO3^2-"),),
    "CaSO3": (("Ca^2+", "SO3^2-"),),
    "BaSO3": (("Ba^2+", "SO3^2-"),),
    "CaC2O4": (("Ca^2+", "C2O4^2-"),),
    "CaF2": (("Ca^2+", "F^1-"),),
    "Ca3(PO4)2": (("Ca^2+", "PO4^3-"),),
    "BaSO4": (("Ba^2+", "SO4^2-"),),
    "PbSO4": (("Pb^2+", "SO4^2-"),),
    "CaSO4": (("Ca^2+", "SO4^2-"),),
    "Ag2SO4": (("Ag^1+", "SO4^2-"),),
    "AgCl": (("Ag^1+", "Cl^1-"),),
    "AgBr": (("Ag^1+", "Br^1-"),),
    "AgI": (("Ag^1+", "I^1-"),),
    "Ag2CO3": (("Ag^1+", "CO3^2-"),),
    "Ag2CrO4": (("Ag^1+", "CrO4^2-"),),
    "CuS": (("Cu^2+", "S^2-"),),
    "PbS": (("Pb^2+", "S^2-"),),
    "FeS": (("Fe^2+", "S^2-"),),
    "ZnS": (("Zn^2+", "S^2-"),),
    "Ag2S": (("Ag^1+", "S^2-"),),
    "Fe(OH)3": (("Fe^3+", "OH^1-"),),
    "Fe(OH)2": (("Fe^2+", "OH^1-"),),
    "Cu(OH)2": (("Cu^2+", "OH^1-"),),
    "Mg(OH)2": (("Mg^2+", "OH^1-"),),
    "Al(OH)3": (("Al^3+", "OH^1-"),),
    "Zn(OH)2": (("Zn^2+", "OH^1-"),),
    "Ca(OH)2": (("Ca^2+", "OH^1-"),),
    "PbI2": (("Pb^2+", "I^1-"),),
    "PbCl2": (("Pb^2+", "Cl^1-"),),
    # Metal & nonmetal oxides / peroxides
    "Fe2O3": (("Fe^3+", "O^2-"),),
    "FeO": (("Fe^2+", "O^2-"),),
    "CuO": (("Cu^2+", "O^2-"),),
    "Al2O3": (("Al^3+", "O^2-"),),
    "MgO": (("Mg^2+", "O^2-"),),
    "CaO": (("Ca^2+", "O^2-"),),
    "ZnO": (("Zn^2+", "O^2-"),),
    "Na2O": (("Na^1+", "O^2-"),),
    "Na2O2": (("Na^1+", "O2^2-"),),
    "SiO2": (("Si^4+", "O^2-"),),
}

_SPECTATOR_STRONG_ELECTROLYTES: frozenset[str] = frozenset(
    {
        "NaCl",
        "KCl",
        "NaNO3",
        "KNO3",
        "Na2SO4",
        "K2SO4",
        "NaOH",
        "KOH",
        "HCl",
        "HNO3",
        "H2SO4",
        "Na2CO3",
        "K2CO3",
        "NaHCO3",
        "KHCO3",
        "NH4Cl",
        "BaCl2",
        "CaCl2",
        "CuSO4",
        "FeCl3",
        "FeCl2",
        "AlCl3",
        "MgCl2",
        "AgNO3",
        "CH3COONa",
        "NaHSO4",
        "KHSO4",
        "Ba(OH)2",
    }
)

METAL_ACTIVITY_ORDER: list[str] = [
    "K",
    "Ca",
    "Na",
    "Mg",
    "Al",
    "Zn",
    "Fe",
    "Sn",
    "Pb",
    "H",
    "Cu",
    "Hg",
    "Ag",
    "Pt",
    "Au",
]
METAL_ACTIVITY_RANK: dict[str, int] = {m: i for i, m in enumerate(METAL_ACTIVITY_ORDER)}

_UNICODE_SUB = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_UNICODE_SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")

RAW_ION_SUB1_RE = re.compile(
    r"(?:(?<=[A-Za-z0-9\)\]\}\u2080-\u2089])_\s*\{\s*1\s*\}|(?<=[A-Za-z0-9\)\]\}\u2080-\u2089])[1₁])"
    r"(?=(?:\s*\^|\s*\{|\s*(?:\d*[+-]|[+-]\d*)|[⁰¹²³⁴⁵⁶⁷⁸⁹]*[⁺⁻]))"
    r"|"
    r"(?:OH|NO3|NO2|SO4|SO3|CO3|HCO3|PO4|H2PO4|HPO4|NH4|CH3COO|MnO4|ClO3|ClO4|[A-Z][a-z]?)\s*1\s*"
    r"(?=(?:\^?\s*\{?\s*(?:\d*[+-]|[+-]\d*)\s*\}?|[⁰¹²³⁴⁵⁶⁷⁸⁹]*[⁺⁻]))"
)
EXPLICIT_SUB1_BODY_RE = re.compile(
    r"(?:(?<=[A-Za-z\)\]\}\u2080-\u2089])_\s*\{\s*1\s*\}|(?<=[A-Za-z\)\]\}\u2080-\u2089])[1₁])(?![0-9₀-₉])"
    r"|(?:\*|·|•|\\cdot)\s*\{?\s*1\s*\}?(?=[A-Z])"
)


def _protect_unicode_superscripts(s: str, *, keep_braces: bool = False) -> str:
    """Step 1 of 3-step Unicode norm: convert Unicode superscripts to ^... BEFORE NFKC."""
    # Inside ^{...}, convert Unicode superscripts without adding an extra '^'
    out = re.sub(
        r"\^\s*\{([^{}]*)\}",
        lambda m: (
            ("^{" + m.group(1).translate(_UNICODE_SUP) + "}")
            if keep_braces
            else ("^" + m.group(1).translate(_UNICODE_SUP))
        ),
        s,
    )
    # Bare Unicode superscript runs (including decimal powers like 10⁻⁵.⁴)
    out = re.sub(
        r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+(?:\.[⁰¹²³⁴⁵⁶⁷⁸⁹]+)?)",
        lambda m: (
            ("^{" + m.group(1).translate(_UNICODE_SUP) + "}")
            if keep_braces
            else ("^" + m.group(1).translate(_UNICODE_SUP))
        ),
        out,
    )
    return out


def _strip_trailing_chem_punct(s: str) -> str:
    return re.sub(r"[。.，,；;]+$", "", s).strip()


def _unwrap_ion_guard_shell(s: str) -> str:
    """Safely unwrap \\mathrm{...}, \\text{...}, \\ce{...}, \\operatorname{...} and outer {...} via fixed-point loop."""
    cur = _strip_trailing_chem_punct(str(s or "").strip())
    for _ in range(8):
        prev = cur
        if (cur.startswith("$$") and cur.endswith("$$")) or (
            cur.startswith("$") and cur.endswith("$")
        ):
            cur = _strip_trailing_chem_punct(cur.strip("$").strip())
        elif (cur.startswith(r"\(") and cur.endswith(r"\)")) or (
            cur.startswith(r"\[") and cur.endswith(r"\]")
        ):
            cur = _strip_trailing_chem_punct(cur[2:-2].strip())
        elif cur.startswith("{") and cur.endswith("}"):
            inner_g, end_i = read_group(cur, 0)
            if end_i == len(cur):
                cur = _strip_trailing_chem_punct(inner_g.strip())
                continue
        out: list[str] = []
        i = 0
        n = len(cur)
        while i < n:
            matched = False
            for cmd in (r"\operatorname", r"\mathrm", r"\mathbf", r"\text", r"\ce", r"\rm"):
                if cur.startswith(cmd, i):
                    j = i + len(cmd)
                    while j < n and cur[j].isspace():
                        j += 1
                    if j < n and cur[j] == "{":
                        inner, next_i = read_group(cur, j)
                        unwrapped = _unwrap_ion_guard_shell(inner)
                        # Insert word-boundary space if preceded directly by a LaTeX control word like \rightleftharpoons
                        prefix_s = "".join(out)
                        if (
                            unwrapped
                            and unwrapped[0].isalpha()
                            and re.search(r"\\[A-Za-z]+$", prefix_s)
                        ):
                            out.append(" ")
                        out.append(unwrapped)
                        i = next_i
                        matched = True
                        break
            if not matched:
                out.append(cur[i])
                i += 1
        cur = _strip_trailing_chem_punct("".join(out).strip())
        if cur == prev:
            break
    return cur


def _strip_latex_chem(s: str) -> str:
    """Strip LaTeX decorations via 3-step Unicode norm without altering element letter casing."""
    t = _strip_trailing_chem_punct(str(s or "").strip().replace("$", ""))
    t = _unwrap_ion_guard_shell(t)
    # Step 1: Unicode charge/superscripts -> ^... BEFORE NFKC
    t = _protect_unicode_superscripts(t)
    # An explicit subscript always counts atoms. Only following baseline digits
    # may specify charge (SO₄2-). Mark a bare sign as unit charge before NFKC
    # would collapse Fe₃+ into the ambiguous legacy spelling Fe3+.
    t = re.sub(
        r"([₀-₉]+)([0-9]*)([+−-])(?=\s*$|\s*(?:[=,;)+→⇌⇄]|->|-->|\\(?:xlongequal|stackrel|xrightarrow|xrightleftharpoons|longrightarrow|rightarrow|rightleftharpoons)\b))",
        lambda m: f"{m[1].translate(_UNICODE_SUB)}^{m[2]}{m[3]}",
        t,
    )
    # Step 2: NFKC (turns Unicode subscripts ₀-₉ -> 0-9, fullwidth -> ASCII)
    t = unicodedata.normalize("NFKC", t)
    # Step 3: Unicode minus/dash -> '-' and middots -> '*'
    t = t.replace("−", "-").replace("–", "-").replace("—", "-")
    t = t.replace("·", "*").replace("⋅", "*").replace("•", "*").replace(r"\cdot", "*")
    t = re.sub(r"\\equiv\s*", "≡", t)
    t = t.replace("↑", "").replace("↓", "")
    t = re.sub(r"\\uparrow|\\downarrow", "", t)
    t = re.sub(r"\((?:g|l|s|aq)\)\s*$", "", t)
    t = re.sub(r"_\s*\{\s*([^}]*?)\s*\}", lambda m: re.sub(r"\s+", "", m.group(1)), t)
    t = re.sub(r"_\s*(\d+)", r"\1", t)
    t = re.sub(r"\^\s*\{\s*([^}]*?)\s*\}", lambda m: "^" + re.sub(r"\s+", "", m.group(1)), t)
    t = t.replace("{", "").replace("}", "")
    return _strip_trailing_chem_punct(t)


def _parse_formula_group(group_str: str) -> dict[str, int] | None:
    """Strictly parse a chemical formula body into element counts."""
    if not group_str:
        return None
    if group_str.startswith("*") or group_str.endswith("*") or "**" in group_str:
        return None

    def _parse_segment(seg: str) -> dict[str, int] | None:
        if not seg:
            return None
        m_lead = re.match(r"^(\d+)(.+)$", seg)
        seg_mult = 1
        body = seg
        if m_lead:
            seg_mult = int(m_lead.group(1))
            if seg_mult <= 0:
                return None
            body = m_lead.group(2)

        def _parse_seq(
            text: str,
            pos: int,
            stop_char: str | None,
            *,
            allow_bonds: bool = False,
        ) -> tuple[dict[str, int], int] | None:
            counts: Counter[str] = Counter()
            n = len(text)
            start_pos = pos
            while pos < n:
                ch = text[pos]
                if stop_char and ch == stop_char:
                    return dict(counts), pos + 1
                if allow_bonds and ch in ("-", "=", "≡") and pos > start_pos:
                    # Organic condensed bond (-, =, ==, ≡) inside or outside (...)
                    if ch == "=" and pos + 1 < n and text[pos + 1] == "=":
                        pos += 2
                    else:
                        pos += 1
                    if pos >= n or text[pos] in ("-", "=", "≡", ")", "]"):
                        return None
                    if text[pos].isdigit():
                        return None
                    continue
                if ch in ("(", "["):
                    close_ch = ")" if ch == "(" else "]"
                    inner_res = _parse_seq(text, pos + 1, close_ch, allow_bonds=allow_bonds)
                    if inner_res is None:
                        return None
                    sub_counts, pos = inner_res
                    if not sub_counts:
                        return None
                    num_start = pos
                    while pos < n and text[pos].isascii() and text[pos].isdigit():
                        pos += 1
                    if pos > num_start:
                        mult = int(text[num_start:pos])
                        if mult <= 0:
                            return None
                    else:
                        mult = 1
                    for el, cnt in sub_counts.items():
                        counts[el] += cnt * mult
                elif ch.isupper() and ch.isascii():
                    el = ch
                    pos += 1
                    if pos < n and text[pos].islower() and text[pos].isascii():
                        cand = el + text[pos]
                        if cand in VALID_ELEMENTS:
                            el = cand
                            pos += 1
                    if el not in VALID_ELEMENTS:
                        return None
                    num_start = pos
                    while pos < n and text[pos].isascii() and text[pos].isdigit():
                        pos += 1
                    if pos > num_start:
                        cnt = int(text[num_start:pos])
                        if cnt <= 0:
                            return None
                    else:
                        cnt = 1
                    counts[el] += cnt
                else:
                    return None
            if stop_char is not None:
                return None
            return dict(counts), pos

        parsed = _parse_seq(body, 0, None)
        if parsed is None and any(b in body for b in ("=", "-", "≡")):
            if re.fullmatch(r"[A-Za-z0-9()\[\]]+(?:(?:-|={1,2}|≡)[A-Za-z0-9()\[\]]+)+", body):
                _ORG_BOND_ELEMS = frozenset(
                    {
                        "C",
                        "H",
                        "O",
                        "N",
                        "F",
                        "Cl",
                        "Br",
                        "I",
                        "S",
                        "P",
                        "Si",
                        "B",
                        "Na",
                        "K",
                    }
                )
                # Reject inorganic X2=/H2O= fragments masquerading as organic double bonds
                if not re.search(
                    r"(?:^|[=+\s])(?:H2O|Br2|Cl2|I2|F2|O2|N2|H2)=|=(?:H2O|Br2|Cl2|I2|F2|O2|N2|H2)(?:$|[=+\s])",
                    body,
                ):
                    bond_res = _parse_seq(body, 0, None, allow_bonds=True)
                    if bond_res is not None and bond_res[1] == len(body) and bond_res[0]:
                        agg = bond_res[0]
                        if "C" in agg and set(agg).issubset(_ORG_BOND_ELEMS):
                            parsed = (dict(agg), len(body))
        if parsed is None:
            return None
        res, end_pos = parsed
        if end_pos != len(body) or not res:
            return None
        if seg_mult != 1:
            return {k: v * seg_mult for k, v in res.items()}
        return res

    total: Counter[str] = Counter()
    for part in group_str.split("*"):
        part_clean = part.strip()
        if not part_clean:
            return None
        part_counts = _parse_segment(part_clean)
        if part_counts is None:
            return None
        for k, v in part_counts.items():
            total[k] += v
    return dict(total) if total else None


def _is_valid_ion_notation(raw_token: str, stripped_body: str = "") -> bool:
    """Reject malformed ion notations like Fe^{+2}, Mg+2, Fe^{++}, O--, H_1, 1+ after shell unwrapping."""
    shell = _unwrap_ion_guard_shell(str(raw_token or "").strip())
    shell_sup = _protect_unicode_superscripts(shell)
    shell_sup = shell_sup.replace("−", "-").replace("–", "-")
    # 1. Explicit subscript 1 before charge (guard against false positive C10H21^+)
    if "C10H21" not in shell_sup and RAW_ION_SUB1_RE.search(shell_sup):
        return False
    # 2. Explicit subscript 1 in body (when body provided or extractable)
    body_check = re.sub(r"\^\s*\{?[^}]*\}?$", "", shell_sup)
    if EXPLICIT_SUB1_BODY_RE.search(body_check):
        return False
    # 3. Repeated ++ or --
    if re.search(r"\^\s*\{?\s*(?:\+{2,}|-{2,})\s*\}?\s*$", shell_sup) or re.search(
        r"[A-Za-z0-9\)\]\}]\s*(?:\+{2,}|-{2,})\s*$", shell_sup
    ):
        return False
    # 4. Sign before digit (+2 / -2 instead of 2+ / 2-)
    if (
        re.search(r"\^\s*\{?\s*[+-]\s*\d+\s*\}?\s*$", shell_sup)
        or re.search(r"[A-Za-z0-9\)\]\}]\s+[+-]\s*\d+\s*$", shell_sup)
        or re.search(r"[A-Za-z0-9\)\]\}]\s*[+-]\s*\d+\s*$", shell_sup)
    ):
        return False
    # 5. Unomitted unit charge 1+ / 1-
    if re.search(r"\^\s*\{?\s*(?:1\s*[+-]|[+-]\s*1)\s*\}?\s*$", shell_sup) or re.search(
        r"(?:OH|NO3|NO2|SO4|SO3|CO3|HCO3|PO4|H2PO4|HPO4|NH4|CH3COO|MnO4|ClO3|ClO4|[A-Z][a-z]?)\s*1\s*[+-]\s*$",
        shell_sup,
    ):
        return False
    return True


def parse_species(raw_species: str) -> tuple[int, str, dict[str, int], int] | None:
    """Parse one chemical species token into (coeff, canonical_formula, atom_counts_total, total_charge)."""
    raw = str(raw_species or "").strip()
    if not raw:
        return None
    s = _strip_latex_chem(raw)
    if not s:
        return None

    if s in ("e", "E"):
        return None

    m_coef = re.match(r"^(\d+)\s*(.+)$", s)
    coeff = 1
    body = s
    if m_coef:
        coeff = int(m_coef.group(1))
        if coeff <= 0:
            return None
        body = m_coef.group(2).strip()

    if re.fullmatch(r"e\^?(?:1?-)", body):
        return coeff, "e^1-", {}, -coeff

    if not _is_valid_ion_notation(raw, body):
        return None

    charge = 0
    formula_body = body

    m_caret = re.match(r"^(.*)\^([1-9]\d*)?([+-])$", body)
    if m_caret:
        formula_body = m_caret.group(1)
        mag = int(m_caret.group(2)) if m_caret.group(2) else 1
        charge = mag if m_caret.group(3) == "+" else -mag
    else:
        m_sign = re.match(r"^(.*?)([+-])$", body)
        if m_sign:
            left = m_sign.group(1)
            sign = 1 if m_sign.group(2) == "+" else -1
            m_br = re.match(r"^(.*[)\]])(\d+)$", left)
            if m_br:
                formula_body = m_br.group(1)
                charge = sign * int(m_br.group(2))
            else:
                # Polyatomic oxyanions ending with charge digit after O_n (SO42-, CO32-, PO43-, Cr2O72-)
                # or monatomic multivalent ions (Ca2+, Fe3+, Cu2+, Al3+, S2-, N3-)
                m_poly_chg = re.match(
                    r"^(.*(?:O\d+|S2O3|C2O4|Cr2O7|PO4|SO4|SO3|CO3|SiO3|CrO4))([23])$", left
                )
                m_mono_chg = re.match(r"^([A-Z][a-z]?)([2-4])$", left)
                if (
                    m_poly_chg
                    and sign < 0
                    and _parse_formula_group(m_poly_chg.group(1)) is not None
                ):
                    formula_body = m_poly_chg.group(1)
                    charge = sign * int(m_poly_chg.group(2))
                elif (
                    m_mono_chg
                    and not (left == "O2" and sign < 0)
                    and _parse_formula_group(m_mono_chg.group(1)) is not None
                ):
                    formula_body = m_mono_chg.group(1)
                    charge = sign * int(m_mono_chg.group(2))
                elif _parse_formula_group(left) is not None and not re.match(
                    r"^(?:Ca|Mg|Ba|Zn|Fe|Cu|Al|Pb|Sn|Hg|Ag|Cr|Mn|Ni|Co)(\d)$", left
                ):
                    formula_body = left
                    charge = sign
                else:
                    m_tail_d = re.match(r"^(.*?)([2-9])$", left)
                    if m_tail_d and _parse_formula_group(m_tail_d.group(1)) is not None:
                        formula_body = m_tail_d.group(1)
                        charge = sign * int(m_tail_d.group(2))
                    elif _parse_formula_group(left) is not None:
                        formula_body = left
                        charge = sign
                    else:
                        return None

    if charge != 0 and formula_body.startswith("[") and formula_body.endswith("]"):
        inner_fb = formula_body[1:-1]
        if (
            "[" not in inner_fb
            and "]" not in inner_fb
            and _parse_formula_group(inner_fb) is not None
        ):
            formula_body = inner_fb

    if formula_body == "NH3H2O":
        formula_body = "NH3*H2O"
    if "*" in formula_body:
        parts = [re.sub(r"\s+", "", p) for p in formula_body.split("*")]
        if any(not p for p in parts):
            return None
        formula_body = "*".join(parts)

    atoms = _parse_formula_group(formula_body)
    if atoms is None:
        return None

    canon = formula_body
    if charge != 0:
        canon = f"{formula_body}^{abs(charge)}{'+' if charge > 0 else '-'}"

    total_atoms = {el: cnt * coeff for el, cnt in atoms.items()}
    return coeff, canon, total_atoms, charge * coeff


_EQ_ARROW_SENTINEL = " \x00CHEMEQ\x00 "


def extract_equation_metadata(raw_eq: str) -> dict[str, Any]:
    """Extract arrow kind ('=' vs '⇌'), condition tokens, gas/precip flags, and normalized equation body."""
    s = _strip_trailing_chem_punct(str(raw_eq or "").strip().replace("$", ""))
    s = _unwrap_ion_guard_shell(s)
    conditions: set[str] = set()
    arrow_kind = "="
    has_explicit_arrow = False

    out: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        if (
            s.startswith(r"\xlongequal", i)
            or s.startswith(r"\xrightarrow", i)
            or s.startswith(r"\xrightleftharpoons", i)
        ):
            has_explicit_arrow = True
            is_rev = s.startswith(r"\xrightleftharpoons", i)
            if is_rev:
                arrow_kind = "⇌"
            j = i + (
                len(r"\xrightleftharpoons")
                if is_rev
                else len(r"\xlongequal")
                if s.startswith(r"\xlongequal", i)
                else len(r"\xrightarrow")
            )
            while j < n and s[j].isspace():
                j += 1
            if j < n and s[j] == "[":
                bot, j = read_group(s, j, "[", "]")
                if bot.strip():
                    conditions.add(bot.strip())
                while j < n and s[j].isspace():
                    j += 1
            if j < n and s[j] == "{":
                top, j = read_group(s, j)
                if top.strip():
                    conditions.add(top.strip())
            out.append(_EQ_ARROW_SENTINEL)
            i = j
            continue
        if s.startswith(r"\stackrel", i):
            j = i + len(r"\stackrel")
            while j < n and s[j].isspace():
                j += 1
            if j < n and s[j] == "{":
                top, j = read_group(s, j)
                if top.strip():
                    conditions.add(top.strip())
                while j < n and s[j].isspace():
                    j += 1
                if j < n and s[j] == "{":
                    bot, j = read_group(s, j)
                    has_explicit_arrow = True
                    if "⇌" in bot or "rightleftharpoons" in bot:
                        arrow_kind = "⇌"
                    out.append(_EQ_ARROW_SENTINEL)
                    i = j
                    continue
        if s.startswith(r"\underset", i):
            j = i + len(r"\underset")
            while j < n and s[j].isspace():
                j += 1
            if j < n and s[j] == "{":
                bot, j = read_group(s, j)
                if bot.strip():
                    conditions.add(bot.strip())
                while j < n and s[j].isspace():
                    j += 1
                if j < n and s[j] == "{":
                    top, j = read_group(s, j)
                    has_explicit_arrow = True
                    if "⇌" in top or "rightleftharpoons" in top:
                        arrow_kind = "⇌"
                    out.append(_EQ_ARROW_SENTINEL)
                    i = j
                    continue
        out.append(s[i])
        i += 1
    body = "".join(out)

    m_cond = re.search(r"==([^=]+)==", body)
    if m_cond:
        has_explicit_arrow = True
        conditions.add(m_cond.group(1).strip())
        body = body.replace(m_cond.group(0), _EQ_ARROW_SENTINEL)

    for sep in (
        r"\xrightleftharpoons",
        r"\rightleftharpoons",
        r"\leftrightharpoons",
        "⇌",
        "⇄",
        "<=>",
        "↔",
    ):
        if sep in body:
            has_explicit_arrow = True
            arrow_kind = "⇌"
            body = body.replace(sep, _EQ_ARROW_SENTINEL)
    for sep in (r"\longrightarrow", r"\rightarrow", "→", "-->", "->", "===", "=="):
        if sep in body:
            has_explicit_arrow = True
            body = body.replace(sep, _EQ_ARROW_SENTINEL)

    body = (
        body.replace(r"\Delta", "△").replace("Δ", "△").replace("∆", "△").replace(r"\triangle", "△")
    )
    norm_conds: set[str] = set()
    for c in conditions:
        c_clean = (
            _strip_latex_chem(c)
            .replace(r"\Delta", "△")
            .replace("Δ", "△")
            .replace("∆", "△")
            .replace(r"\triangle", "△")
        )
        c_clean = c_clean.replace("_", "").replace("{", "").replace("}", "")
        if c_clean:
            for part in re.split(r"[+,，、/\s]+", c_clean):
                if part:
                    norm_conds.add("△" if part in ("△", "加热") else part)

    gas_precip_flags: set[str] = set()
    if "↑" in s or r"\uparrow" in s:
        gas_precip_flags.add("↑")
    if "↓" in s or r"\downarrow" in s:
        gas_precip_flags.add("↓")

    if has_explicit_arrow:
        split_eq = body.strip()
    elif body.count("=") >= 2 and " = " in body:
        split_eq = re.sub(r"\s+=\s+", _EQ_ARROW_SENTINEL, body, count=1).strip()
    elif body.count("=") >= 2:
        # Unspaced reaction '=' alongside alkene C=C double bonds (e.g. CH2=CH2+3O2=2CO2+2H2O or CH2=CH2 + Br2=CH2Br-CH2Br)
        best_idx: int | None = None
        best_score = -1
        for eq_i, ch in enumerate(body):
            if ch != "=" or eq_i == 0 or eq_i == len(body) - 1:
                continue
            cand_l = body[:eq_i].strip()
            cand_r = body[eq_i + 1 :].strip()
            if not cand_l or not cand_r:
                continue
            sl = _split_side(cand_l)
            sr = _split_side(cand_r)
            if sl is None or sr is None:
                continue
            lhs_elems = {el for _, _, at, _ in sl for el in at}
            rhs_elems = {el for _, _, at, _ in sr for el in at}
            score = 1
            if lhs_elems and lhs_elems == rhs_elems:
                score += 4
            if body[eq_i - 1].isspace() or body[eq_i + 1].isspace():
                score += 2
            if not re.search(r"(?:^|[+\s])(?:CH\d*|C)$", cand_l):
                score += 1
            if score > best_score:
                best_score = score
                best_idx = eq_i
        if best_idx is not None:
            split_eq = (body[:best_idx] + _EQ_ARROW_SENTINEL + body[best_idx + 1 :]).strip()
        else:
            split_eq = body.replace("=", _EQ_ARROW_SENTINEL).strip()
    else:
        split_eq = body.replace("=", _EQ_ARROW_SENTINEL).strip()
    clean_eq = body.replace(_EQ_ARROW_SENTINEL, " = ").strip()

    return {
        "arrow_kind": arrow_kind,
        "conditions": frozenset(norm_conds),
        "gas_precip_flags": frozenset(gas_precip_flags),
        "clean_eq": clean_eq,
        "split_eq": split_eq,
        "has_explicit_arrow": has_explicit_arrow,
    }


_AMBIGUOUS_CATION_PREFIX = frozenset({"Li", "Na", "K", "Rb", "Cs", "Ag", "Cu"})
_NO_SPACE_PLUS_LOCK = frozenset({"Li", "Na", "K", "Rb", "Cs", "Ag"})


def _split_side(side_str: str) -> list[tuple[int, str, dict[str, int], int]] | None:
    """2-phase iterative chemical term splitter with Design II guard for Na+ O2 vs 2Na+ Cl2."""
    s = side_str.strip()
    if not s:
        return None
    # Split on explicit ' + ', or '+' directly after charge/delimiter and before next species/electron
    raw_chunks = [
        c.strip()
        for c in re.split(
            r"\s+\+\s+|(?<=[+-])\s*\+\s*(?=[A-Za-z0-9\\(\[]|e\^?-)|(?<=[A-Za-z0-9\)\]])\s*\+\s*(?=\(?[A-Z(]|e\^?-)",
            s,
        )
        if c.strip()
    ]
    if not raw_chunks:
        return None

    parsed_terms: list[tuple[int, str, dict[str, int], int]] = []
    for chunk in raw_chunks:
        # Design II lock: e.g. "Na+ O2" (no leading coeff before +) -> refuse split unless coeff >= 2
        m_lock = re.fullmatch(r"([A-Za-z]+)\+\s+(.+)", chunk)
        if m_lock and m_lock.group(1) in _NO_SPACE_PLUS_LOCK:
            return None
        # Coordination ion lock: [Ag(NH3)2]+ OH- without space between ions
        if re.search(r"\]\+\s*[A-Z]", chunk) and " + " not in chunk:
            return None
        direct = parse_species(chunk)
        if direct is not None:
            parsed_terms.append(direct)
            continue
        sub_parsed = _split_unspaced_plus(chunk)
        if sub_parsed is None:
            return None
        parsed_terms.extend(sub_parsed)
    return parsed_terms


def _split_unspaced_plus(chunk: str) -> list[tuple[int, str, dict[str, int], int]] | None:
    direct = parse_species(chunk)
    if direct is not None:
        return [direct]
    for i, ch in enumerate(chunk):
        if ch != "+" or i == 0 or i == len(chunk) - 1:
            continue
        if chunk[i + 1 : i + 2] == " ":
            # Space only after '+', e.g. "Na+ O2" -> check coeff
            left_body = chunk[:i].strip()
            if left_body in _NO_SPACE_PLUS_LOCK:
                return None
        left = chunk[:i].strip()
        right = chunk[i + 1 :].strip()
        if not right:
            continue
        if left in ("H", "NH4", "H3O") or left.endswith(("^", "+", "-")):
            continue
        lp = parse_species(left)
        if lp is not None:
            rp = _split_unspaced_plus(right)
            if rp is not None:
                return [lp, *rp]
    return None


def _normalize_minus_electrons(
    lhs_str: str,
    rhs_str: str,
    *,
    expected_species: set[str] | None = None,
) -> tuple[str, str]:
    """Move `- ne-` terms to opposite side as `+ ne-`, with 3-constraint `+-ne-` fallback."""

    def _clean_plus_runs(t: str) -> str:
        t = re.sub(r"\s+", " ", t).strip()
        t = re.sub(r"^\+(?=\s|$)", "", t).strip()
        t = re.sub(r"(?:^|\s)\+$", "", t).strip()
        t = re.sub(r"(?:^|\s)\+\s+\+\s*", " + ", t)
        return t.strip()

    def _move_unambiguous(l_s: str, r_s: str) -> tuple[str, str]:
        # Match `- ne-` when preceded by start, whitespace, or non-'+' charge/letter/digit (e.g. Al-3e-, 2Cl--2e-, Cu - 2e-)
        pat = re.compile(
            r"(?:^|(?<=[\sA-Za-z0-9\)\]\}-]))-\s*(\d*)\s*e(?:\^?(?:1?-)|⁻)(?=$|[\s+\-]|(?=[A-Z]))"
        )
        l_out, r_out = l_s, r_s
        l_hits = pat.findall(l_out)
        if l_hits:
            l_out = pat.sub(" ", l_out)
            for c in l_hits:
                r_out = f"{r_out} + {c or '1'}e-"
        r_hits = pat.findall(r_out)
        if r_hits:
            r_out = pat.sub(" ", r_out)
            for c in r_hits:
                l_out = f"{l_out} + {c or '1'}e-"
        return _clean_plus_runs(l_out), _clean_plus_runs(r_out)

    # Pre-normalize unicode minus/superscript e⁻ for electron matching
    l_pre = _protect_unicode_superscripts(lhs_str).replace("−", "-").replace("–", "-")
    r_pre = _protect_unicode_superscripts(rhs_str).replace("−", "-").replace("–", "-")

    # Check if unambiguous or +-ne- exists
    direct_l, direct_r = _move_unambiguous(l_pre, r_pre)
    # Also move explicit caret/multivalent-digit `+-ne-` where '+' clearly belongs to the ion (e.g. Fe^2+-3e-, Fe2+-3e-, Cu^+-2e-)
    explicit_ion_minus_e = re.compile(
        r"((?:\^[1-9]?\+)|(?:[A-Z][a-z]?[2-4]\+))\s*-\s*(\d*)\s*e(?:\^?(?:1?-))(?=$|[\s+\-])"
    )
    for is_lhs in (True, False):
        cur = direct_l if is_lhs else direct_r
        hits = explicit_ion_minus_e.findall(cur)
        if hits:
            cur = explicit_ion_minus_e.sub(r"\1", cur)
            if is_lhs:
                direct_l = _clean_plus_runs(cur)
                for _, cnt_s in hits:
                    direct_r = _clean_plus_runs(f"{direct_r} + {cnt_s or '1'}e-")
            else:
                direct_r = _clean_plus_runs(cur)
                for _, cnt_s in hits:
                    direct_l = _clean_plus_runs(f"{direct_l} + {cnt_s or '1'}e-")

    # Now handle un-careted `+-ne-` (e.g., Cu+-e- or Cu+-2e-)
    ambig_pat = re.compile(r"(?<=[A-Za-z\)\]])\s*\+\s*-\s*(\d*)\s*e(?:\^?(?:1?-))(?=$|[\s+\-])")
    has_ambig = bool(ambig_pat.search(direct_l) or ambig_pat.search(direct_r))
    if not has_ambig:
        return direct_l, direct_r

    # Direct parse: treat '+' as monovalent cation charge, move '- ne-' to opposite side
    dir_only_pat = re.compile(r"(?<=[A-Za-z\)\]]\+)\s*-\s*(\d*)\s*e(?:\^?(?:1?-))(?=$|[\s+\-])")
    d_l, d_r = direct_l, direct_r
    for c in dir_only_pat.findall(d_l):
        d_r = _clean_plus_runs(f"{d_r} + {c or '1'}e-")
    d_l = _clean_plus_runs(dir_only_pat.sub("", d_l))
    for c in dir_only_pat.findall(d_r):
        d_l = _clean_plus_runs(f"{d_l} + {c or '1'}e-")
    d_r = _clean_plus_runs(dir_only_pat.sub("", d_r))

    dl_parsed = _split_side(d_l)
    dr_parsed = _split_side(d_r)
    if dl_parsed is not None and dr_parsed is not None:
        dl_at, dl_ch = _sum_atoms_and_charge(dl_parsed)
        dr_at, dr_ch = _sum_atoms_and_charge(dr_parsed)
        if dl_at == dr_at and dl_ch == dr_ch:
            return d_l, d_r

    # Fallback: strip '+' in `+-ne-` (subject to 3 constraints)
    fb_l, fb_r = direct_l, direct_r
    for c in ambig_pat.findall(fb_l):
        fb_r = _clean_plus_runs(f"{fb_r} + {c or '1'}e-")
    fb_l = _clean_plus_runs(ambig_pat.sub("", fb_l))
    for c in ambig_pat.findall(fb_r):
        fb_l = _clean_plus_runs(f"{fb_l} + {c or '1'}e-")
    fb_r = _clean_plus_runs(ambig_pat.sub("", fb_r))

    fl_parsed = _split_side(fb_l)
    fr_parsed = _split_side(fb_r)
    if fl_parsed is not None and fr_parsed is not None:
        fl_at, fl_ch = _sum_atoms_and_charge(fl_parsed)
        fr_at, fr_ch = _sum_atoms_and_charge(fr_parsed)
        # Constraint (b): fallback must satisfy both atom balance and net charge balance
        if fl_at == fr_at and fl_ch == fr_ch:
            # Constraint (c): if expected species given and direct intersection > fallback intersection, forbid rewrite
            if expected_species and dl_parsed is not None and dr_parsed is not None:
                dir_sp = {sp[1] for sp in dl_parsed + dr_parsed}
                fb_sp = {sp[1] for sp in fl_parsed + fr_parsed}
                if len(dir_sp & expected_species) > len(fb_sp & expected_species):
                    return d_l, d_r
            return fb_l, fb_r

    return d_l, d_r


def parse_chemical_equation_with_meta(
    raw_eq: str,
    *,
    expected_eq: str = "",
) -> (
    tuple[
        list[tuple[int, str, dict[str, int], int]],
        list[tuple[int, str, dict[str, int], int]],
        dict[str, Any],
    ]
    | None
):
    """Parse chemical equation into (lhs_species, rhs_species, metadata)."""
    meta = extract_equation_metadata(raw_eq)
    split_eq = meta.get("split_eq") or meta["clean_eq"]
    if _EQ_ARROW_SENTINEL not in split_eq:
        return None
    parts = [p.strip() for p in split_eq.split(_EQ_ARROW_SENTINEL)]
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return None

    exp_sp: set[str] | None = None
    if expected_eq:
        exp_p = parse_chemical_equation_with_meta(expected_eq)
        if exp_p is not None:
            exp_sp = {sp[1] for sp in exp_p[0] + exp_p[1]}

    lhs_str, rhs_str = _normalize_minus_electrons(parts[0], parts[1], expected_species=exp_sp)
    lhs = _split_side(lhs_str)
    rhs = _split_side(rhs_str)
    if lhs is None or rhs is None:
        return None
    return lhs, rhs, meta


def parse_chemical_equation(
    raw_eq: str,
) -> (
    tuple[list[tuple[int, str, dict[str, int], int]], list[tuple[int, str, dict[str, int], int]]]
    | None
):
    """Backward-compatible 2-tuple return: (lhs_species, rhs_species) | None."""
    res = parse_chemical_equation_with_meta(raw_eq)
    if res is None:
        return None
    return res[0], res[1]


def _sum_atoms_and_charge(
    terms: list[tuple[int, str, dict[str, int], int]],
) -> tuple[Counter[str], int]:
    atoms: Counter[str] = Counter()
    charge = 0
    for _, _, at, ch in terms:
        atoms.update(at)
        charge += ch
    return atoms, charge


def _species_stoich_map(terms: list[tuple[int, str, dict[str, int], int]]) -> Counter[str]:
    m: Counter[str] = Counter()
    for coeff, canon, _, _ in terms:
        m[canon] += coeff
    return m


def balance_chemical_equation(raw_eq_or_lhs: Any, rhs_arg: Any = None) -> Any:
    """Balance an equation.

    Backward-compatible with BOTH signatures:
    - 1-arg `balance_chemical_equation("H2 + O2 = H2O")` -> balanced equation `str | None`
    - 2-arg `balance_chemical_equation(lhs_species, rhs_species)` -> `list[int] | None` of coefficients
    """
    two_arg = rhs_arg is not None
    if two_arg:
        lhs, rhs = raw_eq_or_lhs, rhs_arg
    else:
        parsed = parse_chemical_equation(str(raw_eq_or_lhs or ""))
        if parsed is None:
            return None
        lhs, rhs = parsed
    try:
        import sympy as sp
    except Exception:
        return None

    n_lhs = len(lhs)
    unit_terms: list[tuple[str, dict[str, int], int]] = []
    for coeff, canon, at, ch in lhs + rhs:
        unit_at = {el: cnt // coeff for el, cnt in at.items()}
        unit_ch = ch // coeff
        unit_terms.append((canon, unit_at, unit_ch))

    elems = sorted({el for _, at, _ in unit_terms for el in at})
    has_charge = any(ch != 0 for _, _, ch in unit_terms)
    rows: list[list[sp.Rational]] = []
    for el in elems:
        row = []
        for idx, (_, at, _) in enumerate(unit_terms):
            val = at.get(el, 0)
            row.append(sp.Rational(val if idx < n_lhs else -val))
        rows.append(row)
    if has_charge:
        row = []
        for idx, (_, _, ch) in enumerate(unit_terms):
            row.append(sp.Rational(ch if idx < n_lhs else -ch))
        rows.append(row)

    mat = sp.Matrix(rows)
    ns = mat.nullspace()
    if len(ns) != 1:
        return None
    vec = ns[0]
    denoms = [sp.fraction(x)[1] for x in vec]
    lcm_d = sp.ilcm(*denoms) if denoms else 1
    ints = [int(x * lcm_d) for x in vec]
    if all(v < 0 for v in ints):
        ints = [-v for v in ints]
    if any(v <= 0 for v in ints):
        return None
    g = math.gcd(*ints)
    ints = [v // g for v in ints]

    if two_arg:
        return ints

    def _fmt(idx: int, c: int) -> str:
        canon = unit_terms[idx][0].replace("^1-", "-").replace("^1+", "+")
        return f"{c if c > 1 else ''}{canon}"

    lhs_str = " + ".join(_fmt(i, ints[i]) for i in range(n_lhs))
    rhs_str = " + ".join(_fmt(i, ints[i]) for i in range(n_lhs, len(unit_terms)))
    return f"{lhs_str} = {rhs_str}"


# Junior Chemistry Static Knowledge Tables (§5.2.1)
JCHEM_ATOMIC_MASS: dict[str, Fraction] = {
    "H": Fraction(1),
    "He": Fraction(4),
    "Li": Fraction(7),
    "Be": Fraction(9),
    "B": Fraction(11),
    "C": Fraction(12),
    "N": Fraction(14),
    "O": Fraction(16),
    "F": Fraction(19),
    "Ne": Fraction(20),
    "Na": Fraction(23),
    "Mg": Fraction(24),
    "Al": Fraction(27),
    "Si": Fraction(28),
    "P": Fraction(31),
    "S": Fraction(32),
    "Cl": Fraction(71, 2),
    "Ar": Fraction(40),
    "K": Fraction(39),
    "Ca": Fraction(40),
    "Cr": Fraction(52),
    "Mn": Fraction(55),
    "Fe": Fraction(56),
    "Cu": Fraction(64),
    "Zn": Fraction(65),
    "Br": Fraction(80),
    "Ag": Fraction(108),
    "Sn": Fraction(119),
    "I": Fraction(127),
    "Ba": Fraction(137),
    "W": Fraction(184),
    "Pt": Fraction(195),
    "Au": Fraction(197),
    "Hg": Fraction(201),
    "Pb": Fraction(207),
}

METAL_ACTIVITY_SERIES: tuple[str, ...] = tuple(METAL_ACTIVITY_ORDER)
METAL_SALT_VALENCE: dict[str, int] = {
    "K": 1,
    "Ca": 2,
    "Na": 1,
    "Mg": 2,
    "Al": 3,
    "Zn": 2,
    "Fe": 2,
    "Sn": 2,
    "Pb": 2,
    "Cu": 2,
    "Hg": 2,
    "Ag": 1,
}

# 16 radicals: canonical_body -> (charge, {elem: count})
JCHEM_RADICALS: dict[str, tuple[int, dict[str, int]]] = {
    "OH": (-1, {"O": 1, "H": 1}),
    "NO3": (-1, {"N": 1, "O": 3}),
    "NO2": (-1, {"N": 1, "O": 2}),
    "SO4": (-2, {"S": 1, "O": 4}),
    "SO3": (-2, {"S": 1, "O": 3}),
    "CO3": (-2, {"C": 1, "O": 3}),
    "HCO3": (-1, {"H": 1, "C": 1, "O": 3}),
    "HSO4": (-1, {"H": 1, "S": 1, "O": 4}),
    "PO4": (-3, {"P": 1, "O": 4}),
    "H2PO4": (-1, {"H": 2, "P": 1, "O": 4}),
    "HPO4": (-2, {"H": 1, "P": 1, "O": 4}),
    "NH4": (+1, {"N": 1, "H": 4}),
    "CH3COO": (-1, {"C": 2, "H": 3, "O": 2}),
    "MnO4": (-1, {"Mn": 1, "O": 4}),
    "ClO3": (-1, {"Cl": 1, "O": 3}),
    "ClO4": (-1, {"Cl": 1, "O": 4}),
}

JCHEM_COMMON_VALENCES: dict[str, tuple[int, ...]] = {
    "H": (1, -1),
    "K": (1,),
    "Na": (1,),
    "Li": (1,),
    "Ag": (1,),
    "Ca": (2,),
    "Mg": (2,),
    "Ba": (2,),
    "Zn": (2,),
    "Be": (2,),
    "Al": (3,),
    "B": (3,),
    "Fe": (2, 3),
    "Cu": (2, 1),
    "Hg": (2, 1),
    "Mn": (2, 4, 6, 7),
    "C": (4, 2, -4),
    "Si": (4, -4),
    "N": (-3, 1, 2, 3, 4, 5),
    "P": (5, 3, -3),
    "O": (-2, -1),
    "S": (-2, 4, 6),
    "F": (-1,),
    "Cl": (-1, 1, 5, 7),
    "Br": (-1,),
    "I": (-1,),
}

WHOLE_HYDRATE_WL: frozenset[str] = frozenset({"NH3*H2O", "KAl(SO4)2*12H2O"})
ANHYDROUS_COMPOUND_WL: frozenset[str] = frozenset(
    {"Fe3O4", "H2O2", "Na2O2", "FeS2", "Hg2Cl2", "Cu2(OH)2CO3", "C60", "O3", "CO", "NH3"}
)
JCHEM_METALS: frozenset[str] = frozenset(
    {
        "K",
        "Ca",
        "Na",
        "Mg",
        "Al",
        "Zn",
        "Fe",
        "Sn",
        "Pb",
        "Cu",
        "Hg",
        "Ag",
        "Pt",
        "Au",
        "Ba",
        "Li",
        "Mn",
        "Cr",
    }
)

# 12 cations x 8 anions solubility matrix (S, MS, I, D)
JCHEM_SOLUBILITY: dict[tuple[str, str], str] = {}
_JCHEM_CATIONS_12 = (
    "H+",
    "NH4+",
    "K+",
    "Na+",
    "Ba2+",
    "Ca2+",
    "Mg2+",
    "Al3+",
    "Zn2+",
    "Fe2+",
    "Fe3+",
    "Cu2+",
    "Ag+",
)
_JCHEM_ANIONS_8 = ("NO3-", "CH3COO-", "Cl-", "SO4^2-", "OH-", "CO3^2-", "HCO3-", "PO4^3-")


def _init_jchem_solubility() -> dict[tuple[str, str], str]:
    mat: dict[tuple[str, str], str] = {}
    for cat in _JCHEM_CATIONS_12:
        mat[(cat, "NO3-")] = "S"
        mat[(cat, "CH3COO-")] = "MS" if cat == "Ag+" else "S"
        mat[(cat, "Cl-")] = "I" if cat == "Ag+" else "S"
        if cat == "Ba2+":
            mat[(cat, "SO4^2-")] = "I"
        elif cat in ("Ca2+", "Ag+"):
            mat[(cat, "SO4^2-")] = "MS"
        else:
            mat[(cat, "SO4^2-")] = "S"
        if cat in ("H+", "NH4+", "K+", "Na+", "Ba2+"):
            mat[(cat, "OH-")] = "S"
        elif cat == "Ca2+":
            mat[(cat, "OH-")] = "MS"
        elif cat == "Ag+":
            mat[(cat, "OH-")] = "D"
        else:
            mat[(cat, "OH-")] = "I"
        if cat in ("H+", "NH4+", "K+", "Na+"):
            mat[(cat, "CO3^2-")] = "S"
        elif cat == "Mg2+":
            mat[(cat, "CO3^2-")] = "MS"
        elif cat in ("Al3+", "Fe3+", "Cu2+"):
            mat[(cat, "CO3^2-")] = "D"
        else:
            mat[(cat, "CO3^2-")] = "I"
        if cat in ("Al3+", "Fe3+", "Cu2+", "Ag+"):
            mat[(cat, "HCO3-")] = "D"
        else:
            mat[(cat, "HCO3-")] = "S"
        mat[(cat, "PO4^3-")] = "S" if cat in ("H+", "NH4+", "K+", "Na+") else "I"
    return mat


JCHEM_SOLUBILITY = _init_jchem_solubility()
JCHEM_ALWAYS_GASES: frozenset[str] = frozenset(
    {"H2", "O2", "N2", "Cl2", "CO", "CO2", "SO2", "NO", "NO2", "NH3", "H2S", "CH4"}
)
JCHEM_AQUEOUS_ACID_GASES: frozenset[str] = frozenset({"HCl"})
JCHEM_EXTRA_INSOLUBLE_PRECIPS: frozenset[str] = frozenset({"CaSO3", "BaSO3"})

JCHEM_PRECIPITATE_META: dict[str, dict[str, Any]] = {
    "BaSO4": {"color": "白", "acid_soluble": False, "gas": False},
    "AgCl": {"color": "白", "acid_soluble": False, "gas": False},
    "CaCO3": {"color": "白", "acid_soluble": True, "gas": True},
    "BaCO3": {"color": "白", "acid_soluble": True, "gas": True},
    "Mg(OH)2": {"color": "白", "acid_soluble": True, "gas": False},
    "Al(OH)3": {"color": "白", "acid_soluble": True, "gas": False},
    "Cu(OH)2": {"color": "蓝", "acid_soluble": True, "gas": False},
    "Fe(OH)3": {"color": "红褐", "acid_soluble": True, "gas": False},
}
JCHEM_ION_COLORS: dict[str, str] = {
    "Cu2+": "蓝",
    "Fe2+": "浅绿",
    "Fe3+": "黄",
    "MnO4-": "紫红",
}

STRONG_ACIDS: frozenset[str] = frozenset({"HCl", "H2SO4", "HNO3"})
MEDIUM_ORGANIC_ACIDS: frozenset[str] = frozenset({"CH3COOH"})
VERY_WEAK_ACIDS: frozenset[str] = frozenset({"H2CO3", "H2S"})
ACID_INSOLUBLE_SALTS: frozenset[str] = frozenset({"BaSO4", "AgCl"})
NONMETAL_OXIDES: frozenset[str] = frozenset({"CO2", "SO2", "SO3"})
METAL_OXIDES: frozenset[str] = frozenset(
    {"CuO", "Fe2O3", "Fe3O4", "FeO", "MgO", "CaO", "ZnO", "Al2O3"}
)

JCHEM_GAS_PROPS: dict[str, dict[str, Any]] = {
    "O2": {
        "Mr": 32,
        "soluble": "微溶",
        "acid_base": "neutral",
        "reacts_with_air": False,
        "toxic_tail_gas": False,
    },
    "CO2": {
        "Mr": 44,
        "soluble": "能溶",
        "acid_base": "acid",
        "reacts_with_air": False,
        "toxic_tail_gas": False,
    },
    "H2": {
        "Mr": 2,
        "soluble": "难溶",
        "acid_base": "neutral",
        "reacts_with_air": False,
        "toxic_tail_gas": False,
    },
    "NH3": {
        "Mr": 17,
        "soluble": "极易溶",
        "acid_base": "base",
        "reacts_with_air": False,
        "toxic_tail_gas": True,
    },
    "HCl": {
        "Mr": 36.5,
        "soluble": "极易溶",
        "acid_base": "acid",
        "reacts_with_air": False,
        "toxic_tail_gas": True,
    },
    "CH4": {
        "Mr": 16,
        "soluble": "难溶",
        "acid_base": "neutral",
        "reacts_with_air": False,
        "toxic_tail_gas": False,
    },
    "NO": {
        "Mr": 30,
        "soluble": "不溶",
        "acid_base": "neutral",
        "reacts_with_air": True,
        "toxic_tail_gas": True,
    },
    "CO": {
        "Mr": 28,
        "soluble": "难溶",
        "acid_base": "neutral",
        "reacts_with_air": False,
        "toxic_tail_gas": True,
    },
    "SO2": {
        "Mr": 64,
        "soluble": "易溶",
        "acid_base": "acid",
        "reacts_with_air": False,
        "toxic_tail_gas": True,
    },
    "H2S": {
        "Mr": 34,
        "soluble": "能溶",
        "acid_base": "acid",
        "reacts_with_air": False,
        "toxic_tail_gas": True,
    },
}
INCOMPATIBLE_DESICCANTS: frozenset[tuple[str, str]] = frozenset(
    {
        ("NH3", "cacl2"),
        ("NH3", "conc_h2so4"),
        ("H2S", "conc_h2so4"),
        ("H2S", "naoh"),
        ("H2S", "cao"),
        ("H2S", "soda_lime"),
        ("CO2", "naoh"),
        ("CO2", "cao"),
        ("CO2", "soda_lime"),
        ("HCl", "naoh"),
        ("HCl", "cao"),
        ("HCl", "soda_lime"),
        ("SO2", "naoh"),
        ("SO2", "cao"),
        ("SO2", "soda_lime"),
    }
)


def _species_solubility_status(canon: str) -> str:
    """Look up JCHEM_SOLUBILITY status for an inorganic formula."""
    c = canon.replace("^1+", "+").replace("^1-", "-")
    if c in JCHEM_EXTRA_INSOLUBLE_PRECIPS or c in JCHEM_PRECIPITATE_META:
        return "I"
    if c in ("HCl", "H2SO4", "HNO3", "CH3COOH", "H2CO3", "NaOH", "KOH", "NH3*H2O", "Ba(OH)2"):
        return "S"
    if c == "Ca(OH)2":
        return "MS"
    _cat_stem_chg = {
        "H+": ("H", 1),
        "NH4+": ("NH4", 1),
        "K+": ("K", 1),
        "Na+": ("Na", 1),
        "Ag+": ("Ag", 1),
        "Ba2+": ("Ba", 2),
        "Ca2+": ("Ca", 2),
        "Mg2+": ("Mg", 2),
        "Zn2+": ("Zn", 2),
        "Fe2+": ("Fe", 2),
        "Cu2+": ("Cu", 2),
        "Al3+": ("Al", 3),
        "Fe3+": ("Fe", 3),
    }
    _an_stem_chg = {
        "NO3-": ("NO3", 1),
        "CH3COO-": ("CH3COO", 1),
        "Cl-": ("Cl", 1),
        "OH-": ("OH", 1),
        "HCO3-": ("HCO3", 1),
        "SO4^2-": ("SO4", 2),
        "CO3^2-": ("CO3", 2),
        "PO4^3-": ("PO4", 3),
    }
    # Match known formulas quickly against 12x8 grid
    for (cat, an), st in JCHEM_SOLUBILITY.items():
        if cat not in _cat_stem_chg or an not in _an_stem_chg:
            continue
        cat_sym, cat_chg = _cat_stem_chg[cat]
        an_sym, an_chg = _an_stem_chg[an]
        g = math.gcd(cat_chg, an_chg)
        nc, na = an_chg // g, cat_chg // g
        c_part = (
            f"({cat_sym}){nc}"
            if nc > 1 and any(d.isdigit() for d in cat_sym)
            else (f"{cat_sym}{nc}" if nc > 1 else cat_sym)
        )
        a_part = (
            f"({an_sym}){na}"
            if na > 1
            and (len(re.findall(r"[A-Z]", an_sym)) > 1 or any(d.isdigit() for d in an_sym))
            else (f"{an_sym}{na}" if na > 1 else an_sym)
        )
        if c == f"{c_part}{a_part}":
            return st
        # Also match organic acetate formula order CH3COONa / (CH3COO)2Ba / CH3COOAg
        if an == "CH3COO-":
            org_formula = f"({an_sym}){na}{c_part}" if na > 1 else f"{an_sym}{c_part}"
            if c == org_formula:
                return st
    return "S"


def _verify_jchem_equation_arrows_and_medium(
    stu_raw: str,
    stu_lhs: list[tuple[int, str, dict[str, int], int]],
    stu_rhs: list[tuple[int, str, dict[str, int], int]],
    stu_meta: dict[str, Any],
    *,
    reaction_medium: str = "auto",
    require_arrows: bool = False,
) -> tuple[str, StemVerifyResult | None]:
    """Resolve `reaction_medium` ('auto'|'aqueous'|'solid_or_gas') and enforce the 4 j_chem arrow rules."""
    conds = stu_meta["conditions"]
    lhs_canons = [sp_t[1] for sp_t in stu_lhs]
    rhs_canons = [sp_t[1] for sp_t in stu_rhs]

    def _is_non_ms_solid_or_oxide_or_gas(canon: str) -> bool:
        if (
            canon in JCHEM_ALWAYS_GASES
            or canon in METAL_OXIDES
            or canon in NONMETAL_OXIDES
            or canon == "H2O"
        ):
            return True
        # Single element
        p = parse_species(canon)
        if p and len(p[2]) == 1:
            return True
        if _species_solubility_status(canon) == "I":
            return True
        return False

    def _is_aqueous_acid(canon: str) -> bool:
        return canon in STRONG_ACIDS or canon in MEDIUM_ORGANIC_ACIDS

    # Resolve reaction_medium when "auto"
    if reaction_medium == "auto":
        if conds & {"点燃", "高温", "通电"}:
            resolved_medium = "solid_or_gas"
        elif "△" in conds and (
            len(stu_lhs) == 1
            or (
                len(stu_lhs) >= 2
                and not any(_is_aqueous_acid(c) for c in lhs_canons)
                and any(
                    _is_non_ms_solid_or_oxide_or_gas(c) or _species_solubility_status(c) == "MS"
                    for c in lhs_canons
                )
            )
        ):
            resolved_medium = "solid_or_gas"
        elif (
            "△" not in conds
            and not any(_is_aqueous_acid(c) for c in lhs_canons)
            and all(_is_non_ms_solid_or_oxide_or_gas(c) for c in lhs_canons)
        ):
            resolved_medium = "solid_or_gas"
        else:
            resolved_medium = "aqueous"
    else:
        resolved_medium = reaction_medium

    if not require_arrows:
        return resolved_medium, None

    # Check raw sides for arrow placement
    meta_clean = extract_equation_metadata(stu_raw)
    raw_sides = meta_clean["clean_eq"].split("=", 1)
    lhs_raw_str = raw_sides[0] if len(raw_sides) == 2 else ""
    rhs_raw_str = raw_sides[1] if len(raw_sides) == 2 else ""

    # Rule (a): No ↑ or ↓ on LHS
    if any(tok in lhs_raw_str for tok in ("↑", "↓", r"\uparrow", r"\downarrow")):
        return resolved_medium, _sv_fail(
            "jc_eq_missing_cond_arrow",
            details="气体/沉淀符号 ↑/↓ 只能标在生成物（右侧），不能标在反应物（左侧）。",
            expected_answer="",
        )

    lhs_has_gas = any(c in JCHEM_ALWAYS_GASES for c in lhs_canons)
    rhs_gases = [c for c in rhs_canons if c in JCHEM_ALWAYS_GASES]
    # Note HCl is only gas if non-aqueous, not in aqueous
    rhs_has_up = "↑" in rhs_raw_str or r"\uparrow" in rhs_raw_str
    rhs_has_down = "↓" in rhs_raw_str or r"\downarrow" in rhs_raw_str

    # Rule (b): Gases on RHS require ↑ iff no gas on LHS
    if rhs_gases and not lhs_has_gas and not rhs_has_up:
        return resolved_medium, _sv_fail(
            "jc_eq_missing_cond_arrow",
            details=f"反应物无气体而生成气体 {rhs_gases[0]}，必须标注气体符号 ↑。",
            expected_answer="",
        )
    if lhs_has_gas and rhs_has_up:
        return resolved_medium, _sv_fail(
            "jc_eq_missing_cond_arrow",
            details="反应物中已有气体参与，生成物气体不应标注 ↑。",
            expected_answer="",
        )
    if not rhs_gases and rhs_has_up:
        return resolved_medium, _sv_fail(
            "jc_eq_missing_cond_arrow",
            details="生成物中无气体，不应错误标注 ↑。",
            expected_answer="",
        )

    # Rule (c) & (d): Precipitates ↓
    lhs_has_insol = any(
        _species_solubility_status(c) == "I" or (c in METAL_OXIDES) for c in lhs_canons
    )
    rhs_precips = [
        c
        for c in rhs_canons
        if _species_solubility_status(c) == "I" or c in JCHEM_EXTRA_INSOLUBLE_PRECIPS
    ]
    if resolved_medium == "solid_or_gas" and rhs_has_down:
        return resolved_medium, _sv_fail(
            "jc_eq_missing_cond_arrow",
            details="非溶液（固相/气相）反应产物严禁标注沉淀符号 ↓。",
            expected_answer="",
        )
    if resolved_medium == "aqueous":
        if rhs_precips and not lhs_has_insol and not rhs_has_down:
            return resolved_medium, _sv_fail(
                "jc_eq_missing_cond_arrow",
                details=f"溶液中生成难溶沉淀 {rhs_precips[0]}，应标注 ↓。",
                expected_answer="",
            )
        if not rhs_precips and rhs_has_down:
            return resolved_medium, _sv_fail(
                "jc_eq_missing_cond_arrow",
                details="产物中不存在难溶沉淀（微溶物/单质不标 ↓），不应标注 ↓。",
                expected_answer="",
            )

    return resolved_medium, None


def _normalize_aluminate_equiv(stoich_map: Counter[str]) -> Counter[str]:
    """Normalize Al(OH)4^- <-> AlO2^- + 2H2O equivalence within one side's stoichiometry."""
    out: Counter[str] = Counter(stoich_map)
    for key in ("Al(OH)4^1-", "[Al(OH)4]^1-"):
        cnt = out.pop(key, 0)
        if cnt:
            out["AlO2^1-"] += cnt
            out["H2O"] += 2 * cnt
    return +out


def _aluminate_sides_equiv(
    exp_lhs: Counter[str],
    exp_rhs: Counter[str],
    stu_lhs: Counter[str],
    stu_rhs: Counter[str],
) -> bool:
    el = _normalize_aluminate_equiv(exp_lhs)
    er = _normalize_aluminate_equiv(exp_rhs)
    sl = _normalize_aluminate_equiv(stu_lhs)
    sr = _normalize_aluminate_equiv(stu_rhs)
    # Cancel common H2O produced/consumed by AlO2^- <-> Al(OH)4^- rewrite
    e_common = min(el.get("H2O", 0), er.get("H2O", 0))
    if e_common:
        el["H2O"] -= e_common
        er["H2O"] -= e_common
    s_common = min(sl.get("H2O", 0), sr.get("H2O", 0))
    if s_common:
        sl["H2O"] -= s_common
        sr["H2O"] -= s_common
    return (+el == +sl) and (+er == +sr)


_FIXED_OX_STATES: dict[str, float] = {
    "Li": 1.0,
    "Na": 1.0,
    "K": 1.0,
    "Rb": 1.0,
    "Cs": 1.0,
    "Fr": 1.0,
    "Be": 2.0,
    "Mg": 2.0,
    "Ca": 2.0,
    "Sr": 2.0,
    "Ba": 2.0,
    "Ra": 2.0,
    "Al": 3.0,
    "Zn": 2.0,
    "Ag": 1.0,
    "F": -1.0,
}


def _estimate_species_ox_states(
    canon: str, atoms: dict[str, int], charge: int, coeff: int
) -> dict[str, float]:
    if canon == "e^1-" or not atoms or coeff <= 0:
        return {}
    unit_at = {el: cnt // coeff for el, cnt in atoms.items()}
    unit_ch = charge / coeff
    if len(unit_at) == 1:
        el, cnt = next(iter(unit_at.items()))
        return {el: unit_ch / cnt}
    known: dict[str, float] = {}
    body = canon.split("^", 1)[0]
    for el in unit_at:
        if el in _FIXED_OX_STATES:
            known[el] = _FIXED_OX_STATES[el]
    if "H" in unit_at and "H" not in known:
        if len(unit_at) == 2 and any(
            el in _FIXED_OX_STATES and _FIXED_OX_STATES[el] > 0 for el in unit_at
        ):
            known["H"] = -1.0
        else:
            known["H"] = 1.0
    if "O" in unit_at and "O" not in known:
        if body in ("H2O2", "Na2O2", "BaO2", "O2"):
            known["O"] = -1.0
        elif body == "KO2":
            known["O"] = -0.5
        elif body == "OF2":
            known["O"] = 2.0
        else:
            known["O"] = -2.0
    unknown = [el for el in unit_at if el not in known]
    if len(unknown) == 1:
        u_el = unknown[0]
        rem = unit_ch - sum(known[el] * unit_at[el] for el in known)
        known[u_el] = rem / unit_at[u_el]
    return known


def _is_redox_equation(
    lhs: list[tuple[int, str, dict[str, int], int]],
    rhs: list[tuple[int, str, dict[str, int], int]],
) -> bool:
    if any(canon == "e^1-" for _, canon, _, _ in lhs + rhs):
        return True
    if any(len(at) == 1 and ch == 0 for _, _, at, ch in lhs + rhs):
        return True
    lhs_ox: dict[str, set[float]] = {}
    rhs_ox: dict[str, set[float]] = {}
    for coeff, canon, at, ch in lhs:
        for el, val in _estimate_species_ox_states(canon, at, ch, coeff).items():
            lhs_ox.setdefault(el, set()).add(round(val, 4))
    for coeff, canon, at, ch in rhs:
        for el, val in _estimate_species_ox_states(canon, at, ch, coeff).items():
            rhs_ox.setdefault(el, set()).add(round(val, 4))
    for el in set(lhs_ox) & set(rhs_ox):
        if lhs_ox[el] != rhs_ox[el]:
            return True
    return False


def verify_chemical_equation(
    student_eq: str,
    expected_eq: str = "",
    *,
    subject_id: str = "",
    require_conditions: bool = False,
    require_arrows: bool = False,
    expected_conditions: frozenset[str] = frozenset(),
    reaction_medium: str = "auto",
    require_reversible: bool | None = None,
    forbid_gas_precip: bool = False,
    zh: bool = True,
) -> StemVerifyResult:
    """Verify student's chemical/ionic equation atom balance, charge balance, and species match."""
    stu_parsed = parse_chemical_equation_with_meta(student_eq, expected_eq=expected_eq)
    if stu_parsed is None:
        return _sv_fail(
            "jc_eq_atom_unbalanced" if subject_id == "j_chem" else "hc_atom_not_balanced",
            details="化学方程式或离子方程式格式无法解析。",
            expected_answer=expected_eq,
            zh=zh,
        )
    stu_lhs, stu_rhs, stu_meta = stu_parsed
    stu_lhs_at, stu_lhs_ch = _sum_atoms_and_charge(stu_lhs)
    stu_rhs_at, stu_rhs_ch = _sum_atoms_and_charge(stu_rhs)

    exp_parsed = parse_chemical_equation_with_meta(expected_eq) if expected_eq else None

    if subject_id != "j_chem" and exp_parsed is not None:
        exp_lhs_m = _species_stoich_map(exp_parsed[0])
        exp_rhs_m = _species_stoich_map(exp_parsed[1])
        stu_lhs_m = _species_stoich_map(stu_lhs)
        stu_rhs_m = _species_stoich_map(stu_rhs)
        stu_all = stu_lhs_m + stu_rhs_m
        exp_all = exp_lhs_m + exp_rhs_m
        exp_lhs_set, exp_rhs_set = set(exp_lhs_m), set(exp_rhs_m)
        stu_lhs_set, stu_rhs_set = set(stu_lhs_m), set(stu_rhs_m)

        for exp_s_set, stu_s_set, exp_bar_set, stu_bar_set in (
            (exp_lhs_set, stu_lhs_set, exp_rhs_set, stu_rhs_set),
            (exp_rhs_set, stu_rhs_set, exp_lhs_set, stu_lhs_set),
        ):
            stu_only = stu_s_set - exp_s_set
            exp_bar_only = exp_bar_set - stu_bar_set
            for intact in exp_s_set:
                if intact not in INTACT_SPLIT_SIGNATURES or intact in stu_s_set:
                    continue
                for ion_a, ion_b in INTACT_SPLIT_SIGNATURES[intact]:
                    # Branch 1: un-cancelled split ions on the same side
                    if ion_a in stu_s_set and ion_b in stu_s_set:
                        return _sv_fail(
                            "hc_weak_electrolyte_split",
                            details=f"弱电解质/难溶物/氧化物 {intact} 在离子方程式中不能拆写。",
                            expected_answer=expected_eq,
                            zh=zh,
                        )
                    # Branch 2: counter-ion cancelled split (explicitly excluding H2O)
                    if intact != "H2O":
                        if (ion_a in stu_only and ion_b in exp_bar_only) or (
                            ion_b in stu_only and ion_a in exp_bar_only
                        ):
                            return _sv_fail(
                                "hc_weak_electrolyte_split",
                                details=f"弱电解质/难溶物/氧化物 {intact} 在离子方程式中不能拆写后消去反离子。",
                                expected_answer=expected_eq,
                                zh=zh,
                            )
        # Also detect spectator ions left uncancelled on both sides when expected omits them
        for spec in _SPECTATOR_STRONG_ELECTROLYTES:
            if spec in stu_lhs_m and spec in stu_rhs_m and spec not in exp_all:
                return _sv_fail(
                    "hc_weak_electrolyte_split",
                    details=f"强电解质旁观离子 {spec} 应消去，且不应错误拆写/保留。",
                    expected_answer=expected_eq,
                    zh=zh,
                )

    has_electrons = any(c == "e^1-" for _, c, _, _ in stu_lhs + stu_rhs) or (
        exp_parsed is not None and any(c == "e^1-" for _, c, _, _ in exp_parsed[0] + exp_parsed[1])
    )

    if stu_lhs_at != stu_rhs_at:
        diff_elems = sorted(
            k for k in (set(stu_lhs_at) | set(stu_rhs_at)) if stu_lhs_at[k] != stu_rhs_at[k]
        )
        return _sv_fail(
            "jc_eq_atom_unbalanced" if subject_id == "j_chem" else "hc_atom_not_balanced",
            details=f"原子不守恒（未配平元素: {', '.join(diff_elems)}）。",
            expected_answer=expected_eq,
            zh=zh,
        )

    if stu_lhs_ch != stu_rhs_ch:
        return _sv_fail(
            "hc_redox_e_not_balanced"
            if (has_electrons and subject_id != "j_chem")
            else "hc_charge_not_balanced",
            details=f"电荷/得失电子不守恒（左端总电荷 {stu_lhs_ch}，右端总电荷 {stu_rhs_ch}）。",
            expected_answer=expected_eq,
            zh=zh,
        )

    if expected_eq:
        if exp_parsed is None:
            return _sv_fail(
                "jc_eq_atom_unbalanced" if subject_id == "j_chem" else "hc_atom_not_balanced",
                details="参考化学方程式解析失败，无法确认等价性。",
                expected_answer=expected_eq,
                zh=zh,
            )
        exp_lhs, exp_rhs, exp_meta = exp_parsed
        exp_lhs_map = _species_stoich_map(exp_lhs)
        exp_rhs_map = _species_stoich_map(exp_rhs)
        stu_lhs_map = _species_stoich_map(stu_lhs)
        stu_rhs_map = _species_stoich_map(stu_rhs)

        # Hydrolysis / weak-electrolyte arrow & gas/precip rules before species mismatch if arrow/flag differs
        eff_req_rev = require_reversible
        if eff_req_rev is None and subject_id != "j_chem" and exp_meta["arrow_kind"] == "⇌":
            eff_req_rev = True
        eff_forbid_gp = forbid_gas_precip or (
            subject_id != "j_chem"
            and exp_meta["arrow_kind"] == "⇌"
            and not exp_meta["gas_precip_flags"]
        )

        if eff_forbid_gp and stu_meta["gas_precip_flags"] and subject_id != "j_chem":
            return _sv_fail(
                "hc_hydrolysis_eq_arrow_err",
                details="微弱水解/可逆离子方程式不标注气体(↑)或沉淀(↓)符号。",
                expected_answer=expected_eq,
                zh=zh,
            )

        species_exact = (exp_lhs_map == stu_lhs_map and exp_rhs_map == stu_rhs_map) or (
            subject_id != "j_chem"
            and _aluminate_sides_equiv(exp_lhs_map, exp_rhs_map, stu_lhs_map, stu_rhs_map)
        )

        if not species_exact:
            if set(exp_lhs_map) == set(stu_lhs_map) and set(exp_rhs_map) == set(stu_rhs_map):
                return _sv_fail(
                    "jc_eq_atom_unbalanced"
                    if subject_id == "j_chem"
                    else ("hc_redox_e_not_balanced" if has_electrons else "hc_atom_not_balanced"),
                    details="物种正确但化学计量数与参考方程式不一致。",
                    expected_answer=expected_eq,
                    zh=zh,
                )
            # Detect H2O / H+ / OH- medium swap in redox / electrode equations only
            is_redox_ctx = (
                has_electrons
                or _is_redox_equation(exp_lhs, exp_rhs)
                or _is_redox_equation(stu_lhs, stu_rhs)
            )
            if (
                subject_id != "j_chem"
                and is_redox_ctx
                and (
                    ("H^1+" in exp_lhs_map or "H^1+" in exp_rhs_map)
                    and ("OH^1-" in stu_lhs_map or "OH^1-" in stu_rhs_map)
                    or ("OH^1-" in exp_lhs_map or "OH^1-" in exp_rhs_map)
                    and ("H^1+" in stu_lhs_map or "H^1+" in stu_rhs_map)
                )
            ):
                return _sv_fail(
                    "hc_redox_medium_pad_err",
                    details="氧化还原配平介质粒子（H⁺/OH⁻/H₂O）与题目酸碱环境不符。",
                    expected_answer=expected_eq,
                    zh=zh,
                )
            return _sv_fail(
                "jc_eq_atom_unbalanced" if subject_id == "j_chem" else "hc_atom_not_balanced",
                details="反应物或生成物化学式（区分大小写）与参考方程式不一致。",
                expected_answer=expected_eq,
                zh=zh,
            )

        if eff_req_rev is True and stu_meta["arrow_kind"] != "⇌":
            return _sv_fail(
                "jc_eq_missing_cond_arrow"
                if subject_id == "j_chem"
                else "hc_hydrolysis_eq_arrow_err",
                details="该反应/水解/电离过程应使用可逆符号 ⇌。",
                expected_answer=expected_eq,
                zh=zh,
            )
        if require_conditions:
            raw_req = expected_conditions or exp_meta["conditions"]
            req_c = frozenset("△" if c in ("△", "加热") else c for c in raw_req)
            if req_c and not req_c.issubset(stu_meta["conditions"]):
                return _sv_fail(
                    "jc_eq_missing_cond_arrow",
                    details=f"缺少反应条件标注: {', '.join(sorted(req_c))}。",
                    expected_answer=expected_eq,
                    zh=zh,
                )

    resolved_medium, arrow_err = _verify_jchem_equation_arrows_and_medium(
        student_eq,
        stu_lhs,
        stu_rhs,
        stu_meta,
        reaction_medium=reaction_medium,
        require_arrows=require_arrows,
    )
    if arrow_err is not None:
        return arrow_err

    if expected_eq and require_arrows:
        if (
            exp_parsed is not None
            and exp_parsed[2]["gas_precip_flags"]
            and not exp_parsed[2]["gas_precip_flags"].issubset(stu_meta["gas_precip_flags"])
        ):
            return _sv_fail(
                "jc_eq_missing_cond_arrow",
                details=f"缺少气体/沉淀符号: {', '.join(sorted(exp_parsed[2]['gas_precip_flags']))}。",
                expected_answer=expected_eq,
                zh=zh,
            )

    res = _sv_ok("化学方程式原子守恒、电荷守恒且物种计量匹配。", expected_eq, student_eq)
    det = dict(res.details or {})
    det.update(
        {
            "conditions": sorted(stu_meta["conditions"]),
            "condition_ok": True,
            "arrows_ok": True,
            "resolved_medium": resolved_medium,
        }
    )
    return StemVerifyResult(passed=True, tier="stem_chemistry", zero_spoiler_hint="", details=det)


_LABELED_CHEM_EQ_RE = re.compile(
    r"(?:化学|离子|热化学|电极|总|正极|负极|阳极|阴极)?(?:方程式|反应式|反应)\s*[:：=]"
)


_ALLOTROPE_ATOMICITY_PAIRS: dict[str, tuple[tuple[int, int], ...]] = {
    "O": ((1, 2), (2, 3)),
    "P": ((1, 4),),
    "S": ((1, 2), (1, 8), (2, 8)),
    "C": ((1, 60),),
    "H": ((1, 2),),
    "N": ((1, 2),),
    "F": ((1, 2),),
    "Cl": ((1, 2),),
    "Br": ((1, 2),),
    "I": ((1, 2),),
}
_DIATOMIC_HETERONUC_WL: frozenset[str] = frozenset({"CO", "NO", "HF", "HI"})
_HOMONUCLEAR_MOL_WL: frozenset[str] = frozenset(
    {
        "H2",
        "N2",
        "O2",
        "O3",
        "F2",
        "Cl2",
        "Br2",
        "I2",
        "P4",
        "S2",
        "S4",
        "S6",
        "S8",
        "C60",
    }
)
_CONC_HOMONUCLEAR_WL: frozenset[str] = frozenset(
    {
        "H2",
        "O2",
        "N2",
        "F2",
        "Cl2",
        "Br2",
        "I2",
        "S2",
        "O3",
        "P4",
        "S8",
    }
)
_CONC_DIATOMIC_WL: frozenset[str] = frozenset({"CO", "NO", "HF", "HI", "KI", "KF"})
_DIMER_CHNOSP: frozenset[str] = frozenset({"C", "H", "N", "O", "S", "P"})


def _has_explicit_sub1_in_equation(raw: str) -> bool:
    for tok in re.split(r"[\s+=→⇌⇄<>\-]+", str(raw or "")):
        t = tok.strip()
        if not t or "C10H21" in t:
            continue
        if RAW_ION_SUB1_RE.search(t) or EXPLICIT_SUB1_BODY_RE.search(t):
            return True
    return False


def _is_labeled_chem_equation(s: str) -> bool:
    raw = str(s or "").strip()
    if not raw:
        return False
    if _LABELED_CHEM_EQ_RE.search(raw):
        return True
    parsed = parse_chemical_equation_with_meta(raw)
    if parsed is None:
        return False
    lhs, rhs, _ = parsed
    lhs_elems = {el for _, _, at, _ in lhs for el in at}
    rhs_elems = {el for _, _, at, _ in rhs for el in at}
    if not lhs_elems or lhs_elems != rhs_elems:
        return False
    if not lhs_elems.issubset(VALID_ELEMENTS):
        return False
    if {c for _, c, _, _ in lhs} == {c for _, c, _, _ in rhs}:
        return False
    # Exclude pure commutative math product PV = VP even under labeled mode
    if len(lhs) == 1 and len(rhs) == 1 and lhs[0][3] == rhs[0][3]:
        lu = {k: v // lhs[0][0] for k, v in lhs[0][2].items()}
        ru = {k: v // rhs[0][0] for k, v in rhs[0][2].items()}
        if lu == ru and not ("C" in lu and "H" in lu):
            return False
    return True


def _is_unlabeled_chem_equation(s: str) -> bool:
    raw = str(s or "").strip()
    if not raw:
        return False
    if _has_explicit_sub1_in_equation(raw):
        return False
    parsed = parse_chemical_equation_with_meta(raw)
    if parsed is None:
        return False
    lhs, rhs, _ = parsed
    all_terms = lhs + rhs
    lhs_elems = {el for _, _, at, _ in lhs for el in at}
    rhs_elems = {el for _, _, at, _ in rhs for el in at}
    if not lhs_elems or lhs_elems != rhs_elems:
        return False
    if not lhs_elems.issubset(VALID_ELEMENTS):
        return False
    if {c for _, c, _, _ in lhs} == {c for _, c, _, _ in rhs}:
        return False

    all_neutral = all(ch == 0 for _, _, _, ch in all_terms)

    # Filter 1: Commutative products (e.g. PV = VP, P2V = VP2, PV -> VP), preserving C/H isomers and dimers
    if len(lhs) == 1 and len(rhs) == 1:
        l_unit = {k: v // lhs[0][0] for k, v in lhs[0][2].items()}
        r_unit = {k: v // rhs[0][0] for k, v in rhs[0][2].items()}
        if l_unit == r_unit and lhs[0][3] == rhs[0][3] and not ("C" in l_unit and "H" in l_unit):
            return False

    # Filter 2: 1-to-1 polymerization / dimerization strict integer ratio (CHNOSP only, k >= 2)
    if len(lhs) == 1 and len(rhs) == 1 and all_neutral:
        l_unit = {k: v // lhs[0][0] for k, v in lhs[0][2].items()}
        r_unit = {k: v // rhs[0][0] for k, v in rhs[0][2].items()}
        if len(l_unit) >= 2 and l_unit != r_unit:
            if not set(l_unit).issubset(_DIMER_CHNOSP) or set(l_unit) != set(r_unit):
                return False
            ratios_lr = {r_unit[e] / l_unit[e] for e in l_unit}
            ratios_rl = {l_unit[e] / r_unit[e] for e in l_unit}
            valid_lr = (
                len(ratios_lr) == 1
                and next(iter(ratios_lr)).is_integer()
                and next(iter(ratios_lr)) >= 2
            )
            valid_rl = (
                len(ratios_rl) == 1
                and next(iter(ratios_rl)).is_integer()
                and next(iter(ratios_rl)) >= 2
            )
            if not (valid_lr or valid_rl):
                return False

    # Filter 3: Single-element neutral allotrope whitelist
    if len(lhs_elems) == 1 and all_neutral:
        if len(lhs) != 1 or len(rhs) != 1:
            return False
        el = next(iter(lhs_elems))
        a1 = lhs[0][2][el] // lhs[0][0]
        a2 = rhs[0][2][el] // rhs[0][0]
        pair = (min(a1, a2), max(a1, a2))
        if pair not in _ALLOTROPE_ATOMICITY_PAIRS.get(el, ()):
            return False

    # Filter 4: Concatenation sum-products & homonuclear neutral molecule whitelist
    if all_neutral:
        if (len(lhs) >= 2 and len(rhs) == 1) or (len(rhs) >= 2 and len(lhs) == 1):
            multi_side = lhs if len(lhs) >= 2 else rhs
            single_side = rhs if len(lhs) >= 2 else lhs
            single_unit_at = {k: v // single_side[0][0] for k, v in single_side[0][2].items()}
            multi_all_mono = all(
                sum(v // c for v in at.values()) == 1 for c, _, at, _ in multi_side
            )
            single_all_sub1 = all(cnt == 1 for cnt in single_unit_at.values())
            if (
                multi_all_mono
                and single_all_sub1
                and single_side[0][1] not in _DIATOMIC_HETERONUC_WL
            ):
                return False
        for coeff, canon, at, ch in all_terms:
            if ch == 0 and len(at) == 1:
                unit_cnt = next(iter(at.values())) // coeff
                if unit_cnt >= 2 and canon not in _HOMONUCLEAR_MOL_WL:
                    return False

    return True


def _unwrap_text_commands_for_chem(s: str) -> str:
    """Unwrap \\text/\\mathrm/\\operatorname/\\ce while inserting space after LaTeX control words."""
    cur = str(s or "")
    for _ in range(6):
        prev = cur
        out: list[str] = []
        i = 0
        n = len(cur)
        while i < n:
            matched = False
            for cmd in (r"\operatorname", r"\mathrm", r"\mathbf", r"\text", r"\ce", r"\rm"):
                if cur.startswith(cmd, i):
                    j = i + len(cmd)
                    while j < n and cur[j].isspace():
                        j += 1
                    if j < n and cur[j] == "{":
                        grp = read_group(cur, j)
                        if grp is not None:
                            inner, next_i = grp
                            prefix_s = "".join(out)
                            if (
                                inner
                                and (inner[0].isalnum())
                                and (
                                    re.search(r"\\[A-Za-z]+$", prefix_s)
                                    or re.search(r"\b(?:log10|log|ln|lg|sqrt)$", prefix_s)
                                )
                            ):
                                out.append(" ")
                            out.append(inner)
                            i = next_i
                            matched = True
                            break
            if not matched:
                out.append(cur[i])
                i += 1
        cur = "".join(out)
        if cur == prev:
            break
    return cur


def _has_chem_c_species(s: str) -> bool:
    text = _unwrap_text_commands_for_chem(str(s or ""))
    pat = re.compile(r"(?:^|(?<=[^A-Za-z0-9_]))c(?:\^\{?[+-]?\d+\}?|²|³)?\s*\(")
    for m in pat.finditer(text):
        paren_idx = m.end() - 1
        grp = read_group(text, paren_idx, "(", ")")
        if grp is None:
            continue
        inner = grp[0].strip()
        if not inner:
            continue
        inner_clean = _strip_latex_chem(inner)
        if not inner_clean:
            continue
        # 1) Reject explicit subscript "1" (e.g. c(P1V2), c(U1V2)), allow C10H8/C10H21
        if "C10H" not in inner_clean and (
            RAW_ION_SUB1_RE.search(inner)
            or EXPLICIT_SUB1_BODY_RE.search(inner)
            or re.search(r"(?<=[A-Za-z\)\]])1(?![0-9])", inner_clean)
        ):
            continue
        sp = parse_species(inner)
        if sp is not None:
            coeff, canon, atoms, charge = sp
            if coeff != 1:
                continue
            # 3) Reject neutral monoatomic variable (e.g. c(N), c(C), c(V), c(He))
            if charge == 0 and len(atoms) == 1 and sum(atoms.values()) == 1:
                continue
            # 4) Neutral single-element polyatomic species must be in homonuclear whitelist
            if charge == 0 and len(atoms) == 1 and sum(atoms.values()) >= 2:
                if canon not in _CONC_HOMONUCLEAR_WL:
                    continue
            # 5) Neutral no-subscript two-single-letter species must be in diatomic whitelist
            if (
                charge == 0
                and len(atoms) == 2
                and all(len(el) == 1 and cnt == 1 for el, cnt in atoms.items())
                and canon not in _CONC_DIATOMIC_WL
            ):
                continue
            return True
        # 6) Allow generic high-school formula placeholders with charge or H/O/D/T (c(H2A), c(HA-), c(A^2-), c(D+), c(OD-))
        if re.fullmatch(r"[A-Za-z0-9\^\{\}\+\-\(\)\[\]]+", inner_clean):
            if ("+" in inner_clean or "-" in inner_clean) and re.match(r"^[A-Z]", inner_clean):
                return True
            if re.fullmatch(r"H\d*[ABX]\d*|[DT]2O|[ABX]H\d*", inner_clean):
                return True
    return False


_STRUCT_TOKEN_RE = re.compile(
    r"^(?:H|He|F|Cl|Br|I|O|S|N|P|C|Si|B|CH3|CH2|CH|OH|SH|NH2|NH|NO2|CN|CHO|COOH|COO|C6H5|C2H5)$"
)


def _is_chem_structural_formula(s: str) -> bool:
    """Detect bond/structural expressions like H-H, Cl-Cl, O=O, CH3-CH3, CH\\equiv CH while NOT hijacking H2-H1 or U-PV."""
    raw = _strip_trailing_chem_punct(str(s or "").strip())
    if not raw:
        return False
    t = _strip_latex_chem(raw)
    if not t or any(ch.isspace() for ch in t) or not any(sep in t for sep in ("-", "=", "≡")):
        return False
    if re.search(r"(?<=[A-Za-z\)\]])1(?![0-9])", t):
        return False
    parts = re.split(r"(?:-|={1,2}|≡)", t)
    if len(parts) < 2 or any(not p for p in parts):
        return False
    return all(_STRUCT_TOKEN_RE.match(p) for p in parts)


def _norm_choice_chem(s: str) -> str:
    """Normalize MCQ labels, Unicode subscripts/superscripts, and LaTeX spacing for distractor/option checks."""
    t = _strip_latex_chem(str(s or "").strip())
    t = re.sub(r"^[（(]?([A-Da-d])[)）]?[.、:：\s]+", r"\1 ", t)
    t = re.sub(r"[。；，,;.\s]+$", "", t)
    t = re.sub(r"\s+", "", t)
    return t


def _replace_balanced_latex_math_cmds(text: str) -> str:
    """Replace \\frac/\\dfrac/\\tfrac and \\sqrt[n]{...}/\\sqrt{...} using balanced brace parsing."""
    cur = text
    for _ in range(10):
        prev = cur
        out: list[str] = []
        i = 0
        n = len(cur)
        while i < n:
            matched = False
            for fcmd in (r"\dfrac", r"\tfrac", r"\frac"):
                if cur.startswith(fcmd, i) and (
                    i + len(fcmd) == n or not cur[i + len(fcmd)].isalpha()
                ):
                    j = i + len(fcmd)
                    while j < n and cur[j].isspace():
                        j += 1
                    g1 = read_group(cur, j) if j < n and cur[j] == "{" else None
                    if g1 is not None:
                        num, j2 = g1
                        while j2 < n and cur[j2].isspace():
                            j2 += 1
                        g2 = read_group(cur, j2) if j2 < n and cur[j2] == "{" else None
                        if g2 is not None:
                            den, next_i = g2
                            out.append(f"(({num})/({den}))")
                            i = next_i
                            matched = True
                            break
            if matched:
                continue
            if cur.startswith(r"\sqrt", i) and (i + 5 == n or not cur[i + 5].isalpha()):
                prefix_s = "".join(out)
                if prefix_s:
                    if re.search(r"\\[A-Za-z]+$", prefix_s):
                        out.append(" ")
                    elif prefix_s[-1].isalnum() or prefix_s[-1] in (")", "]", "}"):
                        out.append("*")
                j = i + 5
                while j < n and cur[j].isspace():
                    j += 1
                root_n: str | None = None
                if j < n and cur[j] == "[":
                    rg = read_group(cur, j, "[", "]")
                    if rg is not None:
                        root_n, j = rg
                        while j < n and cur[j].isspace():
                            j += 1
                if j < n and cur[j] == "{":
                    bg = read_group(cur, j)
                    if bg is not None:
                        body, next_i = bg
                        if root_n is not None and root_n.strip():
                            out.append(f"(({body})**(1/({root_n})))")
                        else:
                            out.append(f"sqrt({body})")
                        i = next_i
                        continue
                out.append("sqrt ")
                i = i + 5
                continue
            out.append(cur[i])
            i += 1
        cur = "".join(out)
        if cur == prev:
            break
    return cur


def _canonicalize_conc_species(raw_inner: str) -> str:
    """Canonicalize species inside c(...) or [...] into a safe SymPy identifier suffix."""
    unwrapped = _unwrap_text_commands_for_chem(raw_inner.strip())
    sp_p = parse_species(unwrapped)
    if sp_p is not None and sp_p[0] == 1:
        key = sp_p[1]
    else:
        key = _strip_latex_chem(unwrapped)
        key = re.sub(r"\s+", "", key)
        key = re.sub(r"(?<![\^0-9])([+-])$", r"^1\1", key)
    return re.sub(r"[^A-Za-z0-9]", "_", key)


def _replace_conc_expressions(text: str) -> str:
    """Replace c^n(X), c(X), [X]^n, [X] (when X is a species), turning grouping [...] into (...)."""
    # Pass 1: c^n(...) and c(...)
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "c" and (i == 0 or not (text[i - 1].isalpha() or text[i - 1] == "_")):
            m_pow = re.match(r"c(?:\^\{\s*(\d+)\s*\}|\^(\d+)|([²³]))?\s*\(", text[i:])
            if m_pow:
                exp_s = (
                    m_pow.group(1)
                    or m_pow.group(2)
                    or ("2" if m_pow.group(3) == "²" else "3" if m_pow.group(3) == "³" else "")
                )
                paren_pos = i + m_pow.end() - 1
                grp = read_group(text, paren_pos, "(", ")")
                if grp is not None:
                    inner, next_i = grp
                    canon_id = f"c_{_canonicalize_conc_species(inner)}"
                    if exp_s:
                        out.append(f"({canon_id}**{exp_s})")
                    else:
                        out.append(f"({canon_id})")
                    i = next_i
                    continue
        out.append(text[i])
        i += 1
    cur = "".join(out)

    # Pass 2: [X]^n / [X] vs grouping brackets [...]
    out2: list[str] = []
    i = 0
    n = len(cur)
    while i < n:
        if cur[i] == "[":
            grp = read_group(cur, i, "[", "]")
            if grp is not None:
                inner, next_i = grp
                inner_s = inner.strip()
                unwrapped_inner = _unwrap_text_commands_for_chem(inner_s)
                sp_p = parse_species(unwrapped_inner)
                is_conc = False
                if (
                    "(c_" not in inner_s
                    and "c_" not in inner_s
                    and not re.search(r"[*/=()]|\s+[+-]\s+", inner_s)
                ):
                    if sp_p is not None and sp_p[0] == 1:
                        is_conc = True
                    elif re.fullmatch(
                        r"[A-Z][A-Za-z0-9_\\{}\^]*(?:\^\{?\d*[+-]\}?|[+-])?",
                        unwrapped_inner.replace(" ", ""),
                    ):
                        is_conc = True
                if is_conc:
                    canon_id = f"c_{_canonicalize_conc_species(inner_s)}"
                    m_tail = re.match(r"\s*(?:\^\{\s*(\d+)\s*\}|\^(\d+)|([²³]))", cur[next_i:])
                    if m_tail:
                        exp_s = (
                            m_tail.group(1)
                            or m_tail.group(2)
                            or ("2" if m_tail.group(3) == "²" else "3")
                        )
                        out2.append(f"({canon_id}**{exp_s})")
                        i = next_i + m_tail.end()
                    else:
                        out2.append(f"({canon_id})")
                        i = next_i
                    continue
                # Grouping bracket -> (...)
                out2.append(f"({inner})")
                i = next_i
                continue
        out2.append(cur[i])
        i += 1
    return "".join(out2)


def _replace_balanced_carets(text: str) -> str:
    """Convert ^{...} with arbitrary balanced braces into **(...) and bare ^ into **."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "^":
            j = i + 1
            while j < n and text[j].isspace():
                j += 1
            if j < n and text[j] == "{":
                grp = read_group(text, j)
                if grp is not None:
                    inner, next_i = grp
                    out.append(f"**({inner})")
                    i = next_i
                    continue
            out.append("**")
            i += 1
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _chem_ast_to_sympy(expr: str) -> Any:
    """Bounded 4-stage AST -> SymPy evaluator (depth <= 12, zero eval/exec, zero bare sympify)."""
    try:
        import sympy as sp
    except Exception:
        return None

    deadline = time.monotonic() + 0.25
    clean = str(expr or "").strip()
    if not clean or not _bounded_math_text(clean, 2048, scalar=True):
        return None
    if _is_chem_structural_formula(clean) or _duplicate_chem_units(clean):
        return None

    # Stage 1: Strip math delimiters, standardize operators, balanced \frac/\sqrt, log keywords
    if clean.startswith("$$") and clean.endswith("$$") and len(clean) >= 4:
        clean = clean[2:-2].strip()
    elif clean.startswith("$") and clean.endswith("$") and len(clean) >= 2:
        clean = clean[1:-1].strip()
    elif (clean.startswith(r"\(") and clean.endswith(r"\)")) or (
        clean.startswith(r"\[") and clean.endswith(r"\]")
    ):
        clean = clean[2:-2].strip()
    clean = re.sub(r"\\(?:left|right|[Bb]ig+[lr]?)\b", "", clean)
    clean = clean.replace("−", "-").replace("–", "-").replace("—", "-")
    clean = clean.replace("×", "*").replace("·", "*").replace("⋅", "*").replace("•", "*")
    clean = clean.replace(r"\times", "*").replace(r"\cdot", "*").replace(r"\div", "/")

    clean = _replace_balanced_latex_math_cmds(clean)
    # Preserve trailing space on log10 / ln so \lg\text{K}_a and \lg 10^{-5} never glue together,
    # and insert '*' when immediately preceded by a coefficient/closing paren/symbol (e.g. 2\lg(10), 0.0592\lg(0.01)).
    clean = re.sub(r"(?<=[A-Za-z0-9\)\]\}\.])\\log_\s*\{?\s*10\s*\}?", "*log10 ", clean)
    clean = re.sub(r"\\log_\s*\{?\s*10\s*\}?", "log10 ", clean)
    clean = re.sub(r"(?<=[A-Za-z0-9\)\]\}\.])\\lg\b", "*log10 ", clean)
    clean = re.sub(r"\\lg\b", "log10 ", clean)
    clean = re.sub(r"(?<=[A-Za-z0-9\)\]\}\.])\\ln\b", "*ln ", clean)
    clean = re.sub(r"\\ln\b", "ln ", clean)
    clean = re.sub(r"(?<=[A-Za-z0-9\)\]\}\.])\\log\b", "*log10 ", clean)
    clean = re.sub(r"\\log\b", "log10 ", clean)
    clean = re.sub(r"(?<=[0-9\)\]])lg(?=\s|\(|\[|[0-9\\])", "*log10 ", clean)
    clean = re.sub(r"(?<![A-Za-z_])lg(?=\s|\(|\[|[0-9\\])", "log10 ", clean)
    clean = re.sub(r"(?<=[0-9\)\]])ln(?=\s|\(|\[|[0-9\\])", "*ln ", clean)
    clean = re.sub(r"(?<![A-Za-z_])ln(?=\s|\(|\[|[0-9\\])", "ln ", clean)

    # Stage 2: Unwrap \text/\mathrm and replace chemistry concentration symbols c^n(X) / [X]^n / c(X) / grouping [...]
    clean = _unwrap_text_commands_for_chem(clean)
    clean = _protect_unicode_superscripts(clean, keep_braces=True)
    clean = unicodedata.normalize("NFKC", clean)
    clean = clean.replace("−", "-").replace("–", "-")
    clean = re.sub(r"(?<![A-Za-z])N_?\{?A\}?(?![A-Za-z0-9])", "NA", clean)
    if (
        not _bounded_math_text(clean, 4096, scalar=True)
        or re.search(r"(?<!\w)_num\d+", clean)
        or time.monotonic() >= deadline
    ):
        return None
    clean = _replace_conc_expressions(clean)

    # Stage 3: Variable subscripts, powers, exact Decimal/sci literals, unparenthesized log wrapping, implicit *
    clean = re.sub(r"(?<=[A-Za-z])_\{\s*([A-Za-z0-9]+)\s*\}", r"_\1", clean)
    clean = _replace_balanced_carets(clean)
    clean = clean.replace("{", "(").replace("}", ")")

    num_cache: dict[str, Any] = {}

    def _cache_dec(dec_str: str) -> str:
        try:
            d = Decimal(dec_str)
        except InvalidOperation:
            return dec_str
        if not d.is_finite() or abs(d.adjusted()) > 1000:
            raise ValueError("Decimal magnitude out of bounds")
        tok = f"_num{len(num_cache)}"
        fr = Fraction(d)
        num_cache[tok] = sp.Rational(fr.numerator, fr.denominator)
        return tok

    try:
        clean = re.sub(
            r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)[eE]([+-]?\d+)(?![A-Za-z0-9_])",
            lambda m: _cache_dec(f"{m.group(1)}e{m.group(2)}"),
            clean,
        )
        clean = re.sub(
            r"(?<![A-Za-z0-9_])\d+\.\d+(?![A-Za-z0-9_])", lambda m: _cache_dec(m.group(0)), clean
        )
    except ValueError:
        return None

    # Wrap unparenthesized log10 / ln / sqrt arguments AFTER sci/decimal literal caching
    _unparen_arg = (
        r"\b(log10|ln|sqrt)\s+(?!\()"
        r"([+-]?(?:(?:log10|log|ln|lg|sqrt)\([^()]*(?:\([^()]*\)[^()]*)*\)|\d+|_num\d+|[A-Za-z][A-Za-z0-9_]*)"
        r"(?:\*\*(?:[+-]?(?:\d+|_num\d+|[A-Za-z][A-Za-z0-9_]*)|\([^()]*(?:\([^()]*\)[^()]*)*\)))*)"
    )
    for _ in range(4):
        nxt = re.sub(_unparen_arg, r"\1(\2)", clean)
        if nxt == clean:
            break
        clean = nxt

    # Insert '*' for spaces between adjacent operands (e.g., 'N_A a^3' -> 'NA*a**3') while sparing 'log10 ('
    def _space_mul(m: re.Match[str]) -> str:
        before = clean[: m.start()]
        if re.search(r"(?:^|[^A-Za-z0-9_])(?:log10|log|ln|lg|sqrt)$", before):
            return ""
        return "*"

    clean = re.sub(r"(?<=[A-Za-z0-9_\)])\s+(?=[A-Za-z0-9_\(])", _space_mul, clean)
    clean = re.sub(r"\s+", "", clean)

    # Protect log10( before inserting implicit multiplication after digits (use 'lg(' with no trailing digit)
    clean = clean.replace("log10(", "lg(")
    for fn_tok in ("log(", "ln(", "lg(", "sqrt("):
        clean = clean.replace(fn_tok, f"\x01{fn_tok}")
    clean = re.sub(r"(\d|\))(?=[A-Za-z\(\x01]|_num\d+)", r"\1*", clean)
    clean = re.sub(r"(_num\d+)(?=[A-Za-z\(\x01]|_num\d+)", r"\1*", clean)
    clean = clean.replace("\x01", "")

    # Stage 4: Safe bounded AST conversion
    try:
        if (
            len(clean) > 4096
            or "\\" in clean
            or time.monotonic() >= deadline
            or not clean.isascii()
        ):
            return None
        tree = ast.parse(clean, mode="eval")
        if not _within_calc_ast_budget(tree):
            return None
    except (SyntaxError, RecursionError, ValueError, OverflowError):
        return None

    _ALLOWED_FUNCS = {"log10", "log", "ln", "lg", "sqrt"}

    def _conv(node: ast.AST, depth: int) -> Any:
        if depth > 12 or time.monotonic() >= deadline:
            raise ValueError("Chemistry expression budget exhausted")
        value = _convert(node, depth)
        if value.has(sp.oo, -sp.oo, sp.nan, sp.zoo) or (value.is_number and value.is_real is False):
            raise ValueError("Non-real or nonfinite chemistry subexpression")
        if value.is_Rational and max(int(value.p).bit_length(), int(value.q).bit_length()) > 3325:
            raise ValueError("Oversized chemistry rational")
        if value.is_Pow and value.exp.is_Integer and abs(value.exp) > 20 and value.base != 10:
            raise ValueError("Excessive combined power")
        if value.has(sp.Add) and _est_terms(value) > 64:
            raise ValueError("Expression expansion exceeds budget")
        return value

    def _convert(node: ast.AST, depth: int) -> Any:
        if isinstance(node, ast.Expression):
            return _conv(node.body, depth + 1)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            literal = ast.get_source_segment(clean, node) or ""
            if not re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", literal):
                raise ValueError("Invalid number")
            if isinstance(node.value, int):
                return sp.Integer(node.value)
            return num_cache[_cache_dec(literal)]
        if isinstance(node, ast.UnaryOp):
            v = _conv(node.operand, depth + 1)
            if isinstance(node.op, ast.UAdd):
                return v
            if isinstance(node.op, ast.USub):
                return -v
            raise ValueError("Unsupported unary op")
        if isinstance(node, ast.BinOp):
            left = _conv(node.left, depth + 1)
            right = _conv(node.right, depth + 1)
            if isinstance(node.op, ast.Add):
                return _fold_constant_logs(left + right, sp)
            if isinstance(node.op, ast.Sub):
                return _fold_constant_logs(left - right, sp)
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                if right.is_zero or (right.is_number and right.is_zero is not False):
                    raise ZeroDivisionError()
                return left / right
            if isinstance(node.op, ast.Pow):
                max_exp = 1000 if left == 10 else 20
                _check_exponent_offset(right, max_exp, sp)
                if right.is_number:
                    exp_f = float(right)
                    if (
                        not math.isfinite(exp_f)
                        or _exponent_out_of_range(right, max_exp)
                        or (
                            exp_f <= 0
                            and (left.is_zero or (left.is_number and left.is_zero is not False))
                        )
                    ):
                        raise ValueError("Exponent out of bounds")
                    if left.is_Rational and right.is_Integer:
                        bits = max(int(left.p).bit_length(), int(left.q).bit_length())
                        if (bits - 1) * abs(int(right)) > 3325:
                            raise ValueError("Power would allocate an oversized fraction")
                    if left.is_number and not left.is_zero:
                        try:
                            mag_left = math.log10(abs(float(left)))
                        except (OverflowError, ValueError):
                            mag_left = float(sp.log(sp.Abs(left), 10).evalf())
                        if not math.isfinite(mag_left) or abs(exp_f * mag_left) > 1000.5:
                            raise ValueError("Power magnitude exceeds 1000.5")
                elif any(abs(integer) > 1000 for integer in right.atoms(sp.Integer)):
                    raise ValueError("Symbolic exponent too large")
                return left**right
            raise ValueError("Unsupported bin op")
        if isinstance(node, ast.Call):
            if (
                not isinstance(node.func, ast.Name)
                or node.func.id not in _ALLOWED_FUNCS
                or node.keywords
            ):
                raise ValueError("Unsupported function call")
            args = [_conv(a, depth + 1) for a in node.args]
            fn = node.func.id
            if args and fn in {"log10", "lg", "log", "ln"}:
                if (
                    args[0].is_positive is False
                    or (args[0].is_number and not args[0].is_positive)
                    or (
                        len(args) > 1
                        and (
                            args[1].is_positive is False
                            or args[1] == 1
                            or (args[1].is_number and (args[1] - 1).is_zero is not False)
                        )
                    )
                ):
                    raise ValueError("Invalid logarithm")
            if fn in ("log10", "lg") and len(args) == 1:
                return sp.log(args[0], 10)
            if fn == "log":
                if len(args) == 1:
                    return sp.log(args[0], 10)
                if len(args) == 2:
                    return sp.log(args[0], args[1])
            if fn == "ln" and len(args) == 1:
                return sp.log(args[0])
            if fn == "sqrt" and len(args) == 1:
                return sp.sqrt(args[0])
            raise ValueError("Unsupported function arity")
        if isinstance(node, ast.Name):
            if node.id in num_cache:
                return num_cache[node.id]
            if node.id.startswith("_"):
                raise ValueError("Private symbol disallowed")
            return sp.Symbol(node.id)
        raise ValueError("Unsupported AST node")

    try:
        result = _conv(tree, 0)
        return result if time.monotonic() < deadline else None
    except Exception:
        return None


_CHEM_LABEL_PREFIX_RE = re.compile(
    r"^(?:\\Delta\s*H|ΔH|pH|pOH|K_?(?:a|b|w|sp|p|c|h)?|E°?|n|c|m|V|v|ρ|w|α|M)\s*[=≈]\s*",
    re.IGNORECASE,
)
_STEP_UNIT_SCALES: dict[str, tuple[str, Fraction]] = {
    # Volume (base: L)
    "m^3": ("vol", Fraction(1000)),
    "m3": ("vol", Fraction(1000)),
    "m³": ("vol", Fraction(1000)),
    "dm^3": ("vol", Fraction(1)),
    "dm3": ("vol", Fraction(1)),
    "dm³": ("vol", Fraction(1)),
    "L": ("vol", Fraction(1)),
    "l": ("vol", Fraction(1)),
    "mL": ("vol", Fraction(1, 1000)),
    "ml": ("vol", Fraction(1, 1000)),
    "cm^3": ("vol", Fraction(1, 1000)),
    "cm3": ("vol", Fraction(1, 1000)),
    "cm³": ("vol", Fraction(1, 1000)),
    # Mass (base: g)
    "t": ("mass", Fraction(1_000_000)),
    "kg": ("mass", Fraction(1000)),
    "g": ("mass", Fraction(1)),
    "mg": ("mass", Fraction(1, 1000)),
    # Energy (base: J)
    "kJ": ("energy", Fraction(1000)),
    "J": ("energy", Fraction(1)),
    # Molar energy (base: J/mol)
    "kJ/mol": ("molar_energy", Fraction(1000)),
    "kJ*mol^-1": ("molar_energy", Fraction(1000)),
    "J/mol": ("molar_energy", Fraction(1)),
    "J*mol^-1": ("molar_energy", Fraction(1)),
    # Time (base: s)
    "h": ("time", Fraction(3600)),
    "min": ("time", Fraction(60)),
    "s": ("time", Fraction(1)),
    # Concentration (base: mol/L)
    "mol/L": ("conc", Fraction(1)),
    "mol*L^-1": ("conc", Fraction(1)),
    "mol/dm^3": ("conc", Fraction(1)),
    "mol/dm3": ("conc", Fraction(1)),
    "mol/dm³": ("conc", Fraction(1)),
    "mol*dm^-3": ("conc", Fraction(1)),
    "M": ("conc", Fraction(1)),
    "mmol/L": ("conc", Fraction(1, 1000)),
    "mmol*L^-1": ("conc", Fraction(1, 1000)),
    # Reaction rate (base: mol/(L*s))
    "mol/(L*s)": ("rate", Fraction(1)),
    "mol*L^-1*s^-1": ("rate", Fraction(1)),
    "mol/(L*min)": ("rate", Fraction(1, 60)),
    "mol*L^-1*min^-1": ("rate", Fraction(1, 60)),
    "mol/(L*h)": ("rate", Fraction(1, 3600)),
    "mol*L^-1*h^-1": ("rate", Fraction(1, 3600)),
    # Amount (base: mol)
    "mol": ("mol", Fraction(1)),
    "mmol": ("mol", Fraction(1, 1000)),
    # Pressure (base: Pa)
    "MPa": ("press", Fraction(1_000_000)),
    "kPa": ("press", Fraction(1000)),
    "Pa": ("press", Fraction(1)),
    # Length (base: m)
    "m": ("len", Fraction(1)),
    "cm": ("len", Fraction(1, 100)),
    "nm": ("len", Fraction(1, 10**9)),
    "pm": ("len", Fraction(1, 10**12)),
    # Density (base: g/cm3)
    "g/cm^3": ("density", Fraction(1)),
    "g/cm3": ("density", Fraction(1)),
    "g/cm³": ("density", Fraction(1)),
    "g*cm^-3": ("density", Fraction(1)),
    "g/mL": ("density", Fraction(1)),
    "g*mL^-1": ("density", Fraction(1)),
    # Molar mass (base: g/mol)
    "g/mol": ("molar_mass", Fraction(1)),
    "g*mol^-1": ("molar_mass", Fraction(1)),
    # Temperature & %
    "℃": ("celsius", Fraction(1)),
    "°C": ("celsius", Fraction(1)),
    "K": ("temp", Fraction(1)),
    "%": ("pct", Fraction(1, 100)),
}
# A single complete suffix, preceded by a quantity. Repeating an alternation
# of overlapping units such as K, J and kJ led to ambiguous backtracking.
_SORTED_STEP_UNITS = sorted(_STEP_UNIT_SCALES, key=len, reverse=True)
_CHEM_UNIT_SUFFIX_RE = re.compile(
    r"(?<=[0-9)}])\s*(?P<unit>" + "|".join(map(re.escape, _SORTED_STEP_UNITS)) + r")\Z"
)

_CHEM_UNIT_TOKEN = re.compile("|".join(map(re.escape, _SORTED_STEP_UNITS)))
_QUANTITY_PREFIX = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?\s*")


def _duplicate_chem_units(raw: str) -> bool:
    """Catch malformed suffixes before a zero product can erase them."""
    body, unit = _chem_quantity_parts(raw)
    if unit is not None:
        return False
    number = _QUANTITY_PREFIX.match(body)
    if number is None:
        return False
    pos = number.end()
    count = 0
    while pos < len(body):
        item = _CHEM_UNIT_TOKEN.match(body, pos)
        if item is None:
            return False
        count += 1
        pos = item.end()
        if pos < len(body) and body[pos] == "/":
            pos += 1
        while pos < len(body) and body[pos].isspace():
            pos += 1
    return count > 1


def _chem_quantity_parts(
    s: str, strip_units: bool = True
) -> tuple[str, tuple[str, Fraction] | None]:
    t = str(s or "").strip()
    if not t or not _bounded_math_text(t, 2048, scalar=True):
        return "", None
    if t.startswith("$$") and t.endswith("$$") and len(t) >= 4:
        t = t[2:-2].strip()
    elif t.startswith("$") and t.endswith("$") and len(t) >= 2:
        t = t[1:-1].strip()
    elif (t.startswith(r"\(") and t.endswith(r"\)")) or (t.startswith(r"\[") and t.endswith(r"\]")):
        t = t[2:-2].strip()

    # Step 1: Unicode superscript protection BEFORE NFKC
    t = _protect_unicode_superscripts(t)
    t = _unwrap_text_commands_for_chem(t).replace(r"\,", " ").replace(r"\%", "%")
    t = t.replace(r"\Delta", "Δ").replace("∆", "Δ")
    t = unicodedata.normalize("NFKC", t)
    t = t.replace("−", "-").replace("–", "-").replace("—", "-")
    t = t.replace("×", "*").replace("·", "*").replace("⋅", "*").replace("•", "*")
    t = t.replace(r"\times", "*").replace(r"\cdot", "*").replace(r"\div", "/")
    if not _bounded_math_text(t, 4096, scalar=True):
        return "", None
    # Collapse spaces around *, /, ^ and unwrap ^{...} before unit suffix stripping
    t = re.sub(r"\s*([*/^])\s*", r"\1", t)
    t = re.sub(r"\^\{\s*([^{}]+?)\s*\}", lambda m: "^" + re.sub(r"\s+", "", m.group(1)), t)

    if strip_units:
        t = _CHEM_LABEL_PREFIX_RE.sub("", t).strip().rstrip("。；，,.").strip()
        match = _CHEM_UNIT_SUFFIX_RE.search(t)
        if match:
            return t[: match.start()].rstrip(), _STEP_UNIT_SCALES[match["unit"]]
    return t, None


def _convert_chem_quantity(
    value: Decimal, source: tuple[str, Fraction], target: tuple[str, Fraction]
) -> Decimal | None:
    """Express the answer in the reference unit so that its tolerance is unchanged."""
    from decimal import localcontext

    dim, scale = source
    dest, dest_scale = target
    if source == target:
        return value
    if dim != dest:
        if {dim, dest} != {"celsius", "temp"}:
            return None
        return value + Decimal("273.15") if dim == "celsius" else value - Decimal("273.15")
    ratio = scale / dest_scale
    with localcontext() as ctx:
        ctx.prec = max(40, len(value.as_tuple().digits) + 12)
        return value * Decimal(ratio.numerator) / Decimal(ratio.denominator)


_GROUPED_INTEGER_RE = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+$")


def _parse_chem_decimal(s: str, *, strip_units: bool = True) -> Decimal | None:
    """Parse chemistry scalar/fraction/sci-notation string into exact Decimal with exponent guard."""
    from decimal import localcontext

    t, _ = _chem_quantity_parts(s, strip_units)
    t_ns = re.sub(r"\s+", "", t)
    if not t_ns:
        return None
    if _GROUPED_INTEGER_RE.fullmatch(t_ns):
        t_ns = t_ns.replace(",", "")

    # \frac{a}{b} or a/b
    m_frac = re.fullmatch(
        r"([+-]?)\\?(?:d|t)?frac\{([+-]?\d+(?:\.\d+)?)\}\{([+-]?\d+(?:\.\d+)?)\}", t_ns
    )
    if m_frac:
        sign = Decimal(-1) if m_frac.group(1) == "-" else Decimal(1)
        try:
            den = Decimal(m_frac.group(3))
            if den == 0:
                return None
            return sign * (Decimal(m_frac.group(2)) / den)
        except InvalidOperation:
            return None

    m_slash = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)/([+-]?\d+(?:\.\d+)?)", t_ns)
    if m_slash:
        try:
            den = Decimal(m_slash.group(2))
            if den == 0:
                return None
            return Decimal(m_slash.group(1)) / den
        except InvalidOperation:
            return None

    # ±(a *)? 10^{b} including fractional powers like 10^{-5.4} or 1.8*10^{-5.4}
    m_sci = re.fullmatch(r"([+-]?)(?:(\d+(?:\.\d+)?)\*)?10\^\{?([+-]?\d+(?:\.\d+)?)\}?", t_ns)
    if m_sci:
        try:
            sign = Decimal(-1) if m_sci.group(1) == "-" else Decimal(1)
            mant = Decimal(m_sci.group(2)) if m_sci.group(2) is not None else Decimal(1)
            exp_d = Decimal(m_sci.group(3))
            if abs(exp_d) > 1000:
                return None
            if exp_d == exp_d.to_integral_value():
                val = sign * mant * (Decimal(10) ** int(exp_d))
            else:
                with localcontext() as ctx:
                    ctx.prec = 34
                    val = sign * mant * (exp_d * Decimal(10).ln()).exp()
            if not val.is_finite() or (val != 0 and abs(val.adjusted()) > 1000):
                return None
            return val
        except (InvalidOperation, ValueError):
            return None

    try:
        d = Decimal(t_ns)
        if not d.is_finite() or abs(d.adjusted()) > 1000:
            return None
        return d
    except InvalidOperation:
        return None


def _infer_numeric_track(
    checker: str,
    question: str = "",
    expected: str = "",
    problem_context: dict[str, Any] | None = None,
) -> str:
    """Infer one of 3 Decimal tracks: 'log' (abs 0.02), 'sci_rel'/'linear_rel' (rel 0.015), 'exact_int' (0)."""
    if problem_context and problem_context.get("numeric_scale") in (
        "log",
        "sci_rel",
        "linear_rel",
        "exact_int",
    ):
        return str(problem_context["numeric_scale"])
    q = str(question or "")
    e = str(expected or "")
    if checker == "check_ph_mixing" or (
        ("pH" in q or "pOH" in q) and "×10" not in e and "*10" not in e and "mol/L" not in e
    ):
        if "×10" not in e and "*10" not in e and "e-" not in e.lower():
            return "log"
    if any(tok in e for tok in ("×10", "*10", "10^", "e-", "E-", "e+", "E+")):
        return "sci_rel"
    if checker in (
        "check_electron_config",
        "check_vsepr_hybrid",
        "check_organic_valence",
    ) and re.fullmatch(r"[+-]?\d+", e.strip()):
        return "exact_int"
    if re.search(
        r"(?:配位数|手性碳|未成对电子|等价氢|同分异构体|孤电子对|σ键|π键)(?:个数|数目|数|种数)?", q
    ) and re.fullmatch(r"[+-]?\d+", e.strip()):
        return "exact_int"
    return "linear_rel"


def _compare_decimal_tracks(
    exp_str: str,
    ans_str: str,
    track: str = "linear_rel",
    *,
    strip_units: bool = True,
    rel_tol: Decimal | None = None,
    log_tol: Decimal | None = None,
) -> bool | None:
    """3-track pure Decimal tolerance comparator."""
    de = _parse_chem_decimal(exp_str, strip_units=strip_units)
    da = _parse_chem_decimal(ans_str, strip_units=strip_units)
    if de is None or da is None:
        return None
    if strip_units:
        _, expected_unit = _chem_quantity_parts(exp_str)
        _, answer_unit = _chem_quantity_parts(ans_str)
        if expected_unit is not None and answer_unit is not None:
            converted = _convert_chem_quantity(da, answer_unit, expected_unit)
            if converted is None:
                return False
            da = converted
    eff_rel, eff_log = _chem_strictness_tols(None)
    if rel_tol is not None:
        eff_rel = rel_tol
    if log_tol is not None:
        eff_log = log_tol
    if track == "exact_int":
        return de == da
    if track == "log":
        return abs(de - da) <= eff_log
    if de == 0:
        return da == 0
    return abs(de - da) / abs(de) <= eff_rel


_POLY_MISSING_PAREN_RE = re.compile(
    r"(?:OH|NO3|NO2|SO4|SO3|CO3|HCO3|PO4|H2PO4|HPO4|NH4|CH3COO|MnO4|ClO3|ClO4)\d+"
)
_HYPOCHLORITE_CHLORATE_RE = re.compile(r"^(?:(?:Ca|Mg|Ba|Zn|Fe|Cu|Hg|Pb)ClO2|(?:Al|Fe)ClO3)$")
_FLAT_WRONG_FORMULA_SET = frozenset(
    {"CaO2H2", "BaO2H2", "MgO2H2", "CuO2H2", "FeO3H3", "AlO3H3", "N2H4O3", "NH4NO3_bad"}
)


def _try_json_ctx(raw: str, problem_context: dict[str, Any] | None) -> dict[str, Any]:
    ctx = dict(problem_context) if isinstance(problem_context, dict) else {}
    s = str(raw or "").strip()
    if s.startswith("{") and s.endswith("}"):
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                ctx.update(obj)
        except Exception:
            pass
    return ctx


def _check_organic_cxhyoz(atoms: dict[str, int]) -> bool:
    if not set(atoms).issubset({"C", "H", "O"}) or "C" not in atoms or "H" not in atoms:
        return False
    c_n, h_n = atoms["C"], atoms["H"]
    # Carbon tetravalence bound: H must be even and 2 <= H <= 2*C + 2
    return h_n % 2 == 0 and 2 <= h_n <= 2 * c_n + 2


def _check_inorganic_valence_balance(core_body: str, atoms: dict[str, int]) -> bool:
    if core_body in ANHYDROUS_COMPOUND_WL:
        return True
    if _check_organic_cxhyoz(atoms):
        return True
    # Binary compound check
    elems = list(atoms.keys())
    if len(elems) == 1:
        # Single element substance e.g. O2, Fe, N2, P, C, S
        return True
    if len(elems) == 2:
        e1, e2 = elems[0], elems[1]
        c1, c2 = atoms[e1], atoms[e2]
        if math.gcd(c1, c2) != 1 and core_body not in ("H2O2", "Na2O2", "Hg2Cl2"):
            return False
        v1s = JCHEM_COMMON_VALENCES.get(e1, ())
        v2s = JCHEM_COMMON_VALENCES.get(e2, ())
        for v1 in v1s:
            for v2 in v2s:
                if v1 * c1 + v2 * c2 == 0 and v1 * v2 < 0:
                    return True
        return False

    # Ternary/quaternary core: must decompose via JCHEM_RADICALS (no bare atom fallback!)
    def _decompose(body: str) -> list[tuple[int, int]] | None:
        # Match acetate salt prefix CH3COO...
        m_ac = re.match(r"^(?:\((CH3COO)\)(\d+)|(CH3COO))(.+)$", body)
        if m_ac:
            ac_cnt = int(m_ac.group(2)) if m_ac.group(2) else 1
            cat_part = m_ac.group(4)
            cat_sp = parse_species(cat_part)
            if cat_sp is not None and len(cat_sp[2]) == 1:
                el = next(iter(cat_sp[2]))
                c_cnt = cat_sp[2][el]
                for v in JCHEM_COMMON_VALENCES.get(el, ()):
                    if v > 0 and v * c_cnt - ac_cnt == 0 and math.gcd(c_cnt, ac_cnt) == 1:
                        return [(v, c_cnt), (-1, ac_cnt)]
            if cat_part == "NH4" and ac_cnt == 1:
                return [(+1, 1), (-1, 1)]
        # Match cation/NH4 prefix + anion/radical tail
        for rad, (rad_chg, _) in sorted(
            JCHEM_RADICALS.items(), key=lambda kv: len(kv[0]), reverse=True
        ):
            # e.g. ...SO4 or ...(SO4)2
            m_tail = re.fullmatch(
                rf"(.+?)(?:\(({re.escape(rad)})\)(\d+)|({re.escape(rad)}))$", body
            )
            if not m_tail:
                continue
            cat_str = m_tail.group(1)
            rad_cnt = int(m_tail.group(3)) if m_tail.group(3) else 1
            if math.gcd(rad_cnt, 1) > 1 and "(" not in body:
                continue
            if cat_str == "NH4" or re.fullmatch(r"\(NH4\)(\d+)", cat_str):
                m_nh = re.fullmatch(r"\(NH4\)(\d+)", cat_str)
                c_cnt = int(m_nh.group(1)) if m_nh else 1
                if c_cnt * 1 + rad_cnt * rad_chg == 0 and math.gcd(c_cnt, rad_cnt) == 1:
                    return [(+1, c_cnt), (rad_chg, rad_cnt)]
            m_el = re.fullmatch(r"([A-Z][a-z]?)(\d*)", cat_str)
            if m_el and m_el.group(1) in JCHEM_COMMON_VALENCES:
                el = m_el.group(1)
                c_cnt = int(m_el.group(2)) if m_el.group(2) else 1
                for v in JCHEM_COMMON_VALENCES[el]:
                    if (
                        v > 0
                        and v * c_cnt + rad_cnt * rad_chg == 0
                        and math.gcd(c_cnt, rad_cnt) == 1
                    ):
                        return [(v, c_cnt), (rad_chg, rad_cnt)]
        # Match NH4 + halide e.g. NH4Cl
        m_nhx = re.fullmatch(r"(?:\(NH4\)(\d+)|NH4)([A-Z][a-z]?)(\d*)", body)
        if m_nhx:
            c_cnt = int(m_nhx.group(1)) if m_nhx.group(1) else 1
            an_el = m_nhx.group(2)
            a_cnt = int(m_nhx.group(3)) if m_nhx.group(3) else 1
            for av in JCHEM_COMMON_VALENCES.get(an_el, ()):
                if av < 0 and c_cnt * 1 + a_cnt * av == 0 and math.gcd(c_cnt, a_cnt) == 1:
                    return [(+1, c_cnt), (av, a_cnt)]
        return None

    return _decompose(core_body) is not None


def verify_formula_valence(
    student_formula: str,
    expected_formula: str = "",
    *,
    mode: str = "compound",
    target_valence_query: str = "",
    zh: bool = True,
) -> StemVerifyResult:
    """5-stage deterministic verifier for junior chemistry formulas, ions, hydrates, and valence marks."""
    stu_raw = str(student_formula or "").strip()
    exp_raw = str(expected_formula or "").strip()

    if not stu_raw:
        return _sv_fail(
            "jc_valence_sum_nonzero",
            details="化学式或化合价作答为空。",
            expected_answer=exp_raw,
            zh=zh,
        )

    # Valence mark mode (\overset{+2}{\text{Mg}}\text{O}, \overset{-1}{\text{OH}}, or direct +2)
    if mode == "valence_mark" or r"\overset" in stu_raw or re.fullmatch(r"[+-][1-9]\d*|0", stu_raw):
        marks: list[str] = []
        idx_s = 0
        while idx_s < len(stu_raw):
            if stu_raw.startswith(r"\overset", idx_s):
                j = idx_s + len(r"\overset")
                while j < len(stu_raw) and stu_raw[j].isspace():
                    j += 1
                if j < len(stu_raw) and stu_raw[j] == "{":
                    top_m, j = read_group(stu_raw, j)
                    marks.append(_strip_latex_chem(top_m))
                    idx_s = j
                    continue
            idx_s += 1
        if marks:
            for mk in marks:
                if not re.fullmatch(r"(?:0|[+-][1-9]\d*)", mk):
                    return _sv_fail(
                        "jc_valence_vs_ion_notation",
                        details=f"化合价标号格式错误（{mk}），符号应在数字前。",
                        expected_answer=exp_raw,
                        zh=zh,
                    )
            if target_valence_query and target_valence_query in marks:
                return _sv_ok("元素/原子团化合价标号正确。", exp_raw, stu_raw)
        if re.fullmatch(r"(?:0|[+-][1-9]\d*)", stu_raw) and exp_raw:
            exp_mk = exp_raw.strip()
            if stu_raw == exp_mk:
                return _sv_ok("化合价数值与正负号完全正确。", exp_raw, stu_raw)
            if stu_raw.lstrip("+-") == exp_mk.lstrip("+-"):
                return _sv_fail(
                    "jc_valence_sum_nonzero",
                    details="化合价正负号相反。",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            return _sv_fail(
                "jc_valence_sum_nonzero",
                details=f"化合价计算错误（期望 {exp_mk}，实际 {stu_raw}）。",
                expected_answer=exp_raw,
                zh=zh,
            )
        if re.fullmatch(r"\d+[+-]", stu_raw):
            return _sv_fail(
                "jc_valence_vs_ion_notation",
                details="混淆了化合价（+2在正上方）与离子电荷（2+在右上角）。",
                expected_answer=exp_raw,
                zh=zh,
            )

    # Stage 1: Raw shell unwrapping & ion/sub1 notation guard
    shell = _unwrap_ion_guard_shell(stu_raw)
    if not _is_valid_ion_notation(shell):
        if any(tok in shell for tok in ("+", "-", "⁺", "⁻")):
            return _sv_fail(
                "jc_ion_charge_sign_pos",
                details="离子电荷写法不规范（如符号在前、未省1、重复++/--或显式下标1）。",
                expected_answer=exp_raw,
                zh=zh,
            )
        return _sv_fail(
            "jc_formula_subscript_mix",
            details="化学式角标书写不规范（禁止显式下标 1 或非法角标）。",
            expected_answer=exp_raw,
            zh=zh,
        )

    if re.search(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]\s*[A-Za-z]|[A-Za-z]\s*[⁺⁻][A-Za-z]", shell):
        return _sv_fail(
            "jc_formula_subscript_mix", details="上下标位置错乱。", expected_answer=exp_raw, zh=zh
        )

    # Stage 2: parse_species + missing parenthesis + hydrate validation
    ap = parse_species(stu_raw)
    if ap is None:
        return _sv_fail(
            "jc_formula_subscript_mix",
            details="化学式无法解析或存在非法元素/空水合物段。",
            expected_answer=exp_raw,
            zh=zh,
        )
    stu_coeff, stu_canon, stu_atoms, stu_charge = ap
    body_no_chg = stu_canon.split("^", 1)[0]

    if (
        body_no_chg in _FLAT_WRONG_FORMULA_SET
        or _POLY_MISSING_PAREN_RE.search(body_no_chg)
        or _HYPOCHLORITE_CHLORATE_RE.search(body_no_chg)
    ):
        return _sv_fail(
            "jc_formula_subscript_mix",
            details="多原子团角标漏加括号或平铺错式。",
            expected_answer=exp_raw,
            zh=zh,
        )

    if mode == "compound" and not exp_raw and (stu_coeff != 1 or stu_charge != 0):
        return _sv_fail(
            "jc_valence_sum_nonzero",
            details="化合物模式要求单一中性化学式（无前系数且总电荷为 0）。",
            expected_answer=exp_raw,
            zh=zh,
        )

    # Stage 3: Ion mode
    if stu_charge != 0 or mode == "ion":
        if exp_raw:
            ep = parse_species(exp_raw)
            if ep is not None:
                if ep[0] == stu_coeff and ep[1] == stu_canon:
                    return _sv_ok("离子符号匹配（区分大小写）。", exp_raw, stu_raw)
                misplaced = re.fullmatch(r"(\d*[A-Z][a-z]?)([₀-₉]+)([+−-])", shell)
                if misplaced:
                    as_charge = (
                        f"{misplaced[1]}^{misplaced[2].translate(_UNICODE_SUB)}{misplaced[3]}"
                    )
                    if parse_species(as_charge) == ep:
                        return _sv_fail(
                            "jc_ion_charge_sign_pos",
                            details="下标表示原子个数。若要表示离子电荷，请将电荷数写在右上角。",
                            expected_answer=exp_raw,
                            zh=zh,
                        )
                return _sv_fail(
                    "jc_valence_vs_ion_notation",
                    details=f"离子符号或电荷不匹配（期望 {ep[1]}，实际 {stu_canon}）。",
                    expected_answer=exp_raw,
                    zh=zh,
                )
        rad_entry = JCHEM_RADICALS.get(body_no_chg)
        if rad_entry and rad_entry[0] == stu_charge // stu_coeff:
            return _sv_ok("常见原子团离子符号合法。", exp_raw, stu_raw)

    # Stage 4: Hydrate core validation
    if "*" in body_no_chg:
        if body_no_chg not in WHOLE_HYDRATE_WL:
            if body_no_chg.count("*") > 1:
                return _sv_fail(
                    "jc_formula_subscript_mix",
                    details="结晶水合物格式非法（存在多余点号）。",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            core_part, water_part = body_no_chg.split("*", 1)
            if not re.fullmatch(r"(?:[2-9]|[1-9]\d+)?H2O", water_part):
                return _sv_fail(
                    "jc_formula_subscript_mix",
                    details="结晶水合物尾部必须为合法水分子（禁止 *1H2O 或非水分子）。",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            core_sp = parse_species(core_part)
            if (
                core_sp is None
                or core_part in ANHYDROUS_COMPOUND_WL
                or core_part in ("H2O", "CO2", "CH4", "CaO")
            ):
                return _sv_fail(
                    "jc_formula_subscript_mix",
                    details="非盐/碱物质不能组成合法结晶水合物。",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            core_atoms = core_sp[2]
            has_metal_or_nh4 = ("NH4" in core_part) or any(el in JCHEM_METALS for el in core_atoms)
            if not has_metal_or_nh4 or len(core_atoms) < 2:
                return _sv_fail(
                    "jc_formula_subscript_mix",
                    details="水合物核心必须为含金属或铵根的盐/碱。",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            if len(core_atoms) == 2 and not any(
                an in core_atoms for an in ("Cl", "Br", "I", "F", "S")
            ):
                return _sv_fail(
                    "jc_formula_subscript_mix",
                    details="二元氧化物/单质不能伪装为结晶水合物。",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            if not _check_inorganic_valence_balance(core_part, core_atoms):
                return _sv_fail(
                    "jc_valence_sum_nonzero",
                    details="水合物无水核心化合价代数和不为 0。",
                    expected_answer=exp_raw,
                    zh=zh,
                )
    else:
        # Stage 5: Anhydrous core valence & radical decomposition check
        if stu_charge == 0 and not _check_inorganic_valence_balance(body_no_chg, stu_atoms):
            return _sv_fail(
                "jc_valence_sum_nonzero",
                details=f"化学式 {body_no_chg} 化合价代数和不为 0 或结构不合法。",
                expected_answer=exp_raw,
                zh=zh,
            )

    if exp_raw:
        ep = parse_species(exp_raw)
        if ep is not None:
            if (
                ep[0] == stu_coeff
                and ep[1] == stu_canon
                and ep[2] == stu_atoms
                and ep[3] == stu_charge
            ):
                return _sv_ok("化学式/离子符号匹配（区分大小写）。", exp_raw, stu_raw)
            if ep[1].casefold() == stu_canon.casefold() and ep[1] != stu_canon:
                return _sv_fail(
                    "jc_formula_subscript_mix",
                    details=f"元素符号大小写错误（期望 {ep[1]}，实际 {stu_canon}）。",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            if set(ep[2]) == set(stu_atoms) and ep[2] != stu_atoms:
                return _sv_fail(
                    "jc_formula_subscript_mix",
                    details=f"化学式角标配比错误（期望 {ep[1]}，实际 {stu_canon}）。",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            return _sv_fail(
                "jc_valence_sum_nonzero",
                details=f"化学式与参考答案不一致（期望 {ep[1]}，实际 {stu_canon}）。",
                expected_answer=exp_raw,
                zh=zh,
            )

    return _sv_ok("化学式与化合价规则合法。", exp_raw, stu_raw)


def check_jchem_formula_valence(
    expected: str, answer: str, *, question: str = "", zh: bool = True, **kwargs: Any
) -> StemVerifyResult:
    ctx = _try_json_ctx(expected, kwargs.get("problem_context"))
    mode = str(kwargs.get("mode") or ctx.get("mode") or "compound")
    exp_f = str(
        kwargs.get("expected_formula")
        or ctx.get("expected_formula")
        or ("" if str(expected).strip().startswith("{") else expected)
    )
    t_query = str(kwargs.get("target_valence_query") or ctx.get("target_valence_query") or "")
    exp_s = str(exp_f or "").strip()
    ans_s = str(answer or "").strip()
    res = verify_formula_valence(ans_s, exp_s, mode=mode, target_valence_query=t_query, zh=zh)
    if (
        res.passed is False
        and exp_s
        and exp_s == ans_s
        and res.misconception_code == "jc_valence_sum_nonzero"
    ):
        return _sv_ok("化学概念与符号表述一致。", exp_s, ans_s)
    return res


def check_jchem_equation(
    expected: str, answer: str, *, question: str = "", zh: bool = True, **kwargs: Any
) -> StemVerifyResult:
    ctx = _try_json_ctx(expected, kwargs.get("problem_context"))
    exp_s = str(
        ctx.get("expected_eq") or ("" if str(expected).strip().startswith("{") else expected) or ""
    ).strip()
    ans_s = str(answer or "").strip()
    if not ans_s:
        return _sv_fail(
            "jc_eq_atom_unbalanced", details="方程式作答为空。", expected_answer=exp_s, zh=zh
        )

    # Check raw ion/sub1 traps on stripped equation sides BEFORE stripping
    shell_ans = _unwrap_ion_guard_shell(ans_s)
    if "C10H21" not in shell_ans and (
        RAW_ION_SUB1_RE.search(shell_ans) or EXPLICIT_SUB1_BODY_RE.search(shell_ans)
    ):
        return _sv_fail(
            "jc_formula_subscript_mix",
            details="化学方程式中禁止出现显式下标 1。",
            expected_answer=exp_s,
            zh=zh,
        )

    # Fe2+ vs Fe3+ trap priority
    if (
        exp_s
        and ("FeCl2" in exp_s or "FeSO4" in exp_s or "Fe2+" in exp_s)
        and any(t in ans_s for t in ("FeCl3", "Fe2(SO4)3", "Fe(NO3)3", "Fe3+"))
    ):
        return _sv_fail(
            "jc_metal_fe_fe3_in_acid",
            details="铁单质与稀酸/盐溶液置换只能生成亚铁盐（+2 价）。",
            expected_answer=exp_s,
            zh=zh,
        )

    if (
        parse_chemical_equation(exp_s) is not None
        or parse_chemical_equation(ans_s) is not None
        or any(
            tok in (exp_s + ans_s)
            for tok in (
                "=",
                "→",
                "⇌",
                r"\xlongequal",
                r"\stackrel",
                r"\xrightarrow",
                r"\rightarrow",
            )
        )
    ):
        req_cond = bool(kwargs.get("require_conditions", ctx.get("require_conditions", True)))
        req_arr = bool(kwargs.get("require_arrows", ctx.get("require_arrows", True)))
        exp_conds = frozenset(
            kwargs.get("expected_conditions") or ctx.get("expected_conditions") or ()
        )
        med = str(kwargs.get("reaction_medium") or ctx.get("reaction_medium") or "auto")
        return verify_chemical_equation(
            ans_s,
            exp_s,
            subject_id="j_chem",
            require_conditions=req_cond,
            require_arrows=req_arr,
            expected_conditions=exp_conds,
            reaction_medium=med,
            zh=zh,
        )
    deq = _compare_decimal_tracks(exp_s, ans_s, "linear_rel")
    if deq is True:
        return _sv_ok("化学定量结果匹配。", exp_s, ans_s)
    if exp_s and exp_s == ans_s:
        return _sv_ok("化学作答匹配。", exp_s, ans_s)
    return _sv_fail(
        "jc_eq_atom_unbalanced",
        details=f"作答与参考答案不一致（期望 {exp_s}，实际 {ans_s}）。",
        expected_answer=exp_s,
        zh=zh,
    )


def _extract_salt_parts(salt: str) -> tuple[str, str, int] | None:
    """Split binary/ternary inorganic salt formula into (cation_symbol, anion_part, cation_valence)."""
    sp_p = parse_species(salt)
    if sp_p is None:
        return None
    body = sp_p[1]
    for an in ("NO3", "SO4", "Cl", "CO3"):
        m = re.fullmatch(rf"(?:\(?([A-Z][a-z]?)\)?(\d*))\(?{an}\)?(\d*)", body)
        if m:
            cat = m.group(1)
            an_cnt = int(m.group(3)) if m.group(3) else 1
            cat_cnt = int(m.group(2)) if m.group(2) else 1
            an_chg = 2 if an in ("SO4", "CO3") else 1
            val = (an_cnt * an_chg) // cat_cnt
            return cat, an, val
    return None


def verify_metal_displacement(
    mode: str,
    student_ans: str,
    *,
    metal: str = "",
    reagent: str = "",
    metals_pool: Sequence[str] = (),
    salt_list: Sequence[str] = (),
    zone_index: int = 0,
    expected: str = "",
    zh: bool = True,
) -> StemVerifyResult:
    """Verify metal activity series, 3-metal sandwich experimental design, 2*k+1 filtrate zones, and mass_delta."""
    ans_s = str(student_ans or "").strip()
    if mode == "single_rxn":
        m = metal.strip()
        r = reagent.strip()
        if m in ("K", "Ca", "Na") and r not in ("HCl", "H2SO4"):
            return _sv_fail(
                "jc_metal_k_ca_na_salt_trap",
                details="K/Ca/Na 先与水剧烈反应生成碱，不能从盐溶液中直接置换金属。",
                expected_answer=expected,
                zh=zh,
            )
        if r in ("AgCl", "BaSO4", "CaCO3"):
            return _sv_fail(
                "jc_metal_k_ca_na_salt_trap",
                details=f"难溶盐 {r} 不能与金属发生溶液置换反应。",
                expected_answer=expected,
                zh=zh,
            )
        if m == "Fe" and any(t in ans_s for t in ("FeCl3", "Fe2(SO4)3", "Fe(NO3)3", "Fe3+")):
            return _sv_fail(
                "jc_metal_fe_fe3_in_acid",
                details="铁置换酸或盐溶液生成亚铁盐（+2 价）。",
                expected_answer=expected,
                zh=zh,
            )
        if (
            m in METAL_ACTIVITY_RANK
            and METAL_ACTIVITY_RANK[m] > METAL_ACTIVITY_RANK["H"]
            and r in ("HCl", "H2SO4")
        ):
            if "不反应" not in ans_s and "无明显现象" not in ans_s and ans_s != expected:
                return _sv_fail(
                    "jc_metal_activity_cu_acid",
                    details=f"{m} 排在 H 后，不能与稀酸发生置换反应。",
                    expected_answer=expected,
                    zh=zh,
                )
        if expected and parse_chemical_equation(expected) and parse_chemical_equation(ans_s):
            return check_jchem_equation(expected, ans_s, zh=zh)

    elif mode == "activity_order":
        # Case A: direct ranking e.g. "Zn > Fe > Cu"
        toks = [x.strip() for x in re.split(r"[>＞,，、\s]+", ans_s) if x.strip()]
        if toks and all(t in METAL_ACTIVITY_RANK for t in toks):
            ref_pool = (
                list(metals_pool)
                if metals_pool
                else [
                    x.strip()
                    for x in re.split(r"[>＞,，、\s]+", expected)
                    if x.strip() in METAL_ACTIVITY_RANK
                ]
            )
            expected_sorted = sorted(ref_pool, key=lambda x: METAL_ACTIVITY_RANK[x])
            if toks == expected_sorted:
                return _sv_ok("金属活动性排序完全正确。", expected, ans_s)
            return _sv_fail(
                "jc_metal_activity_cu_acid",
                details="金属活动性顺序排列错误。",
                expected_answer=expected,
                zh=zh,
            )
        # Case B: 3-metal sandwich reagent combination check
        if len(metals_pool) == 3:
            if any(x in ("K", "Ca", "Na", "AgCl", "BaSO4") for x in toks):
                return _sv_fail(
                    "jc_metal_k_ca_na_salt_trap",
                    details="验证方案中严禁使用 K/Ca/Na 置换盐溶液或难溶盐 AgCl。",
                    expected_answer=expected,
                    zh=zh,
                )
            ordered_3 = sorted(metals_pool, key=lambda x: METAL_ACTIVITY_RANK[x])
            hi, mid, lo = ordered_3[0], ordered_3[1], ordered_3[2]
            # Valid sandwich: {hi_metal, lo_metal, mid_salt} or {hi_salt, lo_salt, mid_metal}
            salts_in = [
                t for t in toks if t not in metals_pool and _extract_salt_parts(t) is not None
            ]
            metals_in = [t for t in toks if t in metals_pool]
            has_acid = any(t in ("HCl", "H2SO4") for t in toks)
            can_distinguish = False
            if len(metals_in) == 2 and len(salts_in) == 1:
                sp_cat = _extract_salt_parts(salts_in[0])[0]  # type: ignore[index]
                if set(metals_in) == {hi, lo} and sp_cat == mid:
                    can_distinguish = True
            elif len(metals_in) == 1 and len(salts_in) == 2:
                cats = {_extract_salt_parts(s)[0] for s in salts_in}  # type: ignore[index]
                if metals_in[0] == mid and cats == {hi, lo}:
                    can_distinguish = True
            elif (
                has_acid
                and len(metals_in) == 3
                and METAL_ACTIVITY_RANK[mid] < METAL_ACTIVITY_RANK["H"] < METAL_ACTIVITY_RANK[lo]
            ):
                # Acid + 3 metals only distinguishes if 1 > H > 2? Actually still ambiguous between hi & mid unless rate compared or mid < H < lo? No, hi & mid both bubble!
                can_distinguish = False
            if can_distinguish:
                return _sv_ok("三金属活动性验证夹心方案可唯一确定全序。", expected, ans_s)
            return _sv_fail(
                "jc_metal_activity_exp_design",
                details="该试剂组合无法唯一确定三种金属的活动性全序（如两种金属都不与酸反应或均反应）。",
                expected_answer=expected,
                zh=zh,
            )

    elif mode == "filtrate_5zone":
        m = metal.strip()
        if m in ("K", "Ca", "Na") or any(_species_solubility_status(s) == "I" for s in salt_list):
            return _sv_fail(
                "jc_metal_k_ca_na_salt_trap",
                details="金属为 K/Ca/Na 或混合液含难溶盐，无法按常规金属盐置换区间计算。",
                expected_answer=expected,
                zh=zh,
            )
        if m not in METAL_ACTIVITY_RANK:
            return _sv_fail(
                "jc_metal_filtrate_order_err",
                details="未知置换金属。",
                expected_answer=expected,
                zh=zh,
            )
        m_rank = METAL_ACTIVITY_RANK[m]
        m_val = METAL_SALT_VALENCE.get(m, 2)
        displaceable: list[tuple[int, str, str, str]] = []
        spectators: list[str] = []
        for s in salt_list:
            sp_parts = _extract_salt_parts(s)
            if sp_parts is None:
                continue
            cat, an, _ = sp_parts
            if cat in METAL_ACTIVITY_RANK and m_rank < METAL_ACTIVITY_RANK[cat]:
                displaceable.append((METAL_ACTIVITY_RANK[cat], cat, an, s))
            else:
                spectators.append(s)
        # Group distinct displaceable cations sorted by furthest activity rank first (reverse=True)
        distinct_ranks = sorted({d[0] for d in displaceable}, reverse=True)
        k = len(distinct_ranks)
        total_zones = 2 * k + 1
        if zone_index < 1 or zone_index > total_zones:
            return _sv_fail(
                "jc_metal_filtrate_order_err",
                details=f"区间编号 {zone_index} 超出 1..{total_zones}。",
                expected_answer=expected,
                zh=zh,
            )
        residue: list[str] = []
        filtrate: list[str] = list(spectators)
        # Displace cations sequentially from rank_idx 0..k-1
        for idx_r, rk in enumerate(distinct_ranks):
            group = [d for d in displaceable if d[0] == rk]
            cat_sym = group[0][1]
            # New salt formed from m + anion
            for _, _, an, orig_salt in group:
                an_chg = 2 if an in ("SO4", "CO3") else 1
                g = math.gcd(m_val, an_chg)
                mc, ac = an_chg // g, m_val // g
                m_str = f"{m}{mc if mc > 1 else ''}"
                a_str = (
                    f"({an}){ac}"
                    if ac > 1 and len(re.findall(r"[A-Z]", an)) > 1
                    else f"{an}{ac if ac > 1 else ''}"
                )
                new_salt = f"{m_str}{a_str}"
                if zone_index >= 2 * idx_r + 1:
                    if new_salt not in filtrate:
                        filtrate.append(new_salt)
                    if cat_sym not in residue:
                        residue.append(cat_sym)
                if zone_index == 2 * idx_r + 1:
                    if orig_salt not in filtrate:
                        filtrate.append(orig_salt)
                elif zone_index < 2 * idx_r + 1:
                    if orig_salt not in filtrate:
                        filtrate.append(orig_salt)
        if zone_index == total_zones:
            residue.append(m)

        if ans_s.startswith("{") and ans_s.endswith("}"):
            try:
                ans_obj = json.loads(ans_s)
                if set(ans_obj.get("residue", [])) == set(residue) and set(
                    ans_obj.get("filtrate", [])
                ) == set(filtrate):
                    return _sv_ok(
                        "混合盐置换区间滤渣与滤液成分精确匹配。",
                        expected,
                        ans_s,
                    )
                return _sv_fail(
                    "jc_metal_filtrate_order_err",
                    details=f"滤渣或滤液成分错误（期望滤渣 {residue}，滤液 {filtrate}）。",
                    expected_answer=expected,
                    zh=zh,
                )
            except Exception:
                pass
        if expected and ans_s == expected:
            return _sv_ok("混合盐置换滤渣与滤液判断正确。", expected, ans_s)
        return _sv_fail(
            "jc_metal_filtrate_order_err",
            details="金属置换优先顺序或临界点滤液滤渣成分错误。",
            expected_answer=expected,
            zh=zh,
        )

    elif mode == "mass_delta":
        if expected and ans_s == expected:
            return _sv_ok("金属置换溶液质量变化判断正确。", expected, ans_s)
        if any(w in expected for w in ("增大", "增重")) and any(
            w in ans_s for w in ("减小", "减轻", "不变")
        ):
            return _sv_fail(
                "jc_metal_mass_change_sol",
                details="溶液质量变化方向判反（应增大）。",
                expected_answer=expected,
                zh=zh,
            )
        if any(w in expected for w in ("减小", "减轻")) and any(
            w in ans_s for w in ("增大", "增重", "不变")
        ):
            return _sv_fail(
                "jc_metal_mass_change_sol",
                details="溶液质量变化方向判反（应减小）。",
                expected_answer=expected,
                zh=zh,
            )

    if expected and ans_s == expected:
        return _sv_ok("金属置换/活动性判断正确。", expected, ans_s)
    return _sv_fail(
        "jc_metal_activity_cu_acid",
        details="金属活动性顺序或置换产物判断错误。",
        expected_answer=expected,
        zh=zh,
    )


def check_jchem_metal_disp(
    expected: str, answer: str, *, question: str = "", zh: bool = True, **kwargs: Any
) -> StemVerifyResult:
    ctx = _try_json_ctx(expected, kwargs.get("problem_context"))
    mode = str(kwargs.get("mode") or ctx.get("mode") or "")
    if mode:
        return verify_metal_displacement(
            mode,
            answer,
            metal=str(kwargs.get("metal") or ctx.get("metal") or ""),
            reagent=str(kwargs.get("reagent") or ctx.get("reagent") or ""),
            metals_pool=kwargs.get("metals_pool") or ctx.get("metals_pool") or (),
            salt_list=kwargs.get("salt_list") or ctx.get("salt_list") or (),
            zone_index=int(kwargs.get("zone_index") or ctx.get("zone_index") or 0),
            expected=str(
                ctx.get("expected") or ("" if str(expected).strip().startswith("{") else expected)
            ),
            zh=zh,
        )
    if parse_chemical_equation(expected) and parse_chemical_equation(answer):
        if "Fe" in expected and any(
            t in answer for t in ("FeCl3", "Fe2(SO4)3", "Fe(NO3)3", "Fe3+")
        ):
            return _sv_fail(
                "jc_metal_fe_fe3_in_acid",
                details="铁与稀酸或硫酸铜置换生成亚铁盐 Fe²⁺。",
                expected_answer=expected,
                zh=zh,
            )
        return check_jchem_equation(expected, answer, question=question, zh=zh)
    if str(expected).strip() == str(answer).strip():
        return _sv_ok("金属置换/活动性判断正确。", expected, answer)
    return _sv_fail(
        "jc_metal_activity_cu_acid",
        details="金属活动性顺序或置换产物判断错误。",
        expected_answer=expected,
        zh=zh,
    )


def verify_double_displacement(
    mode: str,
    student_ans: str,
    *,
    reactants: tuple[str, str] = ("", ""),
    ions: Sequence[str] = (),
    hidden_cond: str = "",
    expected: str = "",
    zh: bool = True,
) -> StemVerifyResult:
    """Verify 12x8 solubility double displacement feasibility, ion coexistence, and precipitate IDs."""
    ans_s = str(student_ans or "").strip()
    if mode == "feasibility" and reactants[0] and reactants[1]:
        r1, r2 = reactants[0].strip(), reactants[1].strip()
        is_nm_ox = (r1 in NONMETAL_OXIDES) or (r2 in NONMETAL_OXIDES)
        is_m_ox = (r1 in METAL_OXIDES) or (r2 in METAL_OXIDES)
        other = r2 if (r1 in NONMETAL_OXIDES or r1 in METAL_OXIDES) else r1
        occurs = False
        is_dd = False
        is_neut = False
        driving: list[str] = []
        precips: list[str] = []
        ms_species: list[str] = []
        ms_warn = False

        if is_nm_ox:
            st = _species_solubility_status(other)
            if other in ("NaOH", "KOH", "Ba(OH)2", "Ca(OH)2") or st in ("S", "MS"):
                occurs = True
                is_dd = False
                is_neut = False
        elif is_m_ox:
            if other in STRONG_ACIDS or other in MEDIUM_ORGANIC_ACIDS:
                occurs = True
                is_dd = True
                is_neut = False
                driving = ["water"]
        else:
            if r1 in ACID_INSOLUBLE_SALTS or r2 in ACID_INSOLUBLE_SALTS:
                occurs = False
            elif (r1 in VERY_WEAK_ACIDS and _species_solubility_status(r2) == "I") or (
                r2 in VERY_WEAK_ACIDS and _species_solubility_status(r1) == "I"
            ):
                occurs = False
            else:
                # Acid-base neutralization or double displacement check
                is_acid1 = r1 in STRONG_ACIDS or r1 in MEDIUM_ORGANIC_ACIDS
                is_acid2 = r2 in STRONG_ACIDS or r2 in MEDIUM_ORGANIC_ACIDS
                is_base1 = "OH" in r1 and r1 != "CH3COOH"
                is_base2 = "OH" in r2 and r2 != "CH3COOH"
                if (is_acid1 and is_base2) or (is_acid2 and is_base1):
                    occurs, is_dd, is_neut, driving = True, True, True, ["water"]
                elif is_acid1 or is_acid2:
                    salt = r2 if is_acid1 else r1
                    if "CO3" in salt or "HCO3" in salt or "SO3" in salt:
                        occurs, is_dd, driving = True, True, ["gas", "water"]
                    elif "AgNO3" in (r1, r2) and "HCl" in (r1, r2):
                        occurs, is_dd, driving, precips = True, True, ["precipitate"], ["AgCl"]
                    elif "AgNO3" in (r1, r2) and "H2SO4" in (r1, r2):
                        occurs, is_dd, ms_warn, ms_species = False, False, True, ["Ag2SO4"]
                    elif "BaCl2" in (r1, r2) and "H2SO4" in (r1, r2):
                        occurs, is_dd, driving, precips = True, True, ["precipitate"], ["BaSO4"]
                else:
                    # Two salts or base + salt: both reactants must be S or MS
                    st1, st2 = _species_solubility_status(r1), _species_solubility_status(r2)
                    if st1 in ("S", "MS") and st2 in ("S", "MS"):
                        # Check simple ion swap for known precipitates / NH3+H2O
                        p1, p2 = _extract_salt_parts(r1), _extract_salt_parts(r2)
                        if p1 and p2:
                            c1, a1, v1 = p1
                            c2, a2, v2 = p2
                            # Form candidate swapped products
                            for cat_x, val_x, an_y in ((c1, v1, a2), (c2, v2, a1)):
                                an_chg = 2 if an_y in ("SO4", "CO3") else 1
                                g = math.gcd(val_x, an_chg)
                                mc, ac = an_chg // g, val_x // g
                                prod = f"{cat_x}{mc if mc > 1 else ''}{'(' + an_y + ')' + str(ac) if ac > 1 and len(re.findall(r'[A-Z]', an_y)) > 1 else an_y + (str(ac) if ac > 1 else '')}"
                                pst = _species_solubility_status(prod)
                                if pst in ("I", "D"):
                                    occurs, is_dd = True, True
                                    if "precipitate" not in driving:
                                        driving.append("precipitate")
                                    precips.append(prod)
                                elif pst == "MS":
                                    ms_warn = True
                                    ms_species.append(prod)
                        if ("NH4" in r1 and "OH" in r2) or ("NH4" in r2 and "OH" in r1):
                            occurs, is_dd = True, True
                            if "gas" not in driving:
                                driving.append("gas")
                            if "water" not in driving:
                                driving.append("water")

        det = {
            "occurs": occurs,
            "is_double_displacement": is_dd,
            "is_neutralization": is_neut,
            "driving_forces": driving,
            "precipitates": precips,
            "ms_turbidity_warning": ms_warn,
            "ms_species": ms_species,
        }
        # Evaluate student answer against computed truth
        exp_flag = expected.lower() in ("true", "yes", "能", "发生", "是") if expected else occurs
        if ans_s.lower() in ("true", "yes", "能", "发生", "是", "可以"):
            stu_flag = True
        elif ans_s.lower() in ("false", "no", "不能", "不发生", "否", "不可以"):
            stu_flag = False
        else:
            stu_flag = None
        if stu_flag is not None:
            if stu_flag == exp_flag:
                res = _sv_ok("复分解反应条件判定正确。", expected, ans_s)
                return StemVerifyResult(
                    passed=True, tier="stem_chemistry", details={**(res.details or {}), **det}
                )
            return _sv_fail(
                "jc_double_disp_no_driving",
                details="复分解反应条件或溶解性驱动力判错。",
                expected_answer=expected,
                zh=zh,
            )

    elif mode == "coexistence":
        ion_list = [x.strip() for x in ions]
        hc = hidden_cond.lower()
        incompatible = False
        if "colorless" in hc or "无色" in hc:
            if any(
                x in {"Cu2+", "Cu^2+", "Fe2+", "Fe^2+", "Fe3+", "Fe^3+", "MnO4-", "MnO4^-"}
                for x in ion_list
            ):
                incompatible = True
        if "ph<7" in hc or "酸性" in hc:
            ion_list.append("H+")
        if "ph>7" in hc or "碱性" in hc:
            ion_list.append("OH-")
        norm_ions = {x.replace("^", "") for x in ion_list}
        for pair in (
            {"H+", "CO32-"},
            {"H+", "HCO3-"},
            {"OH-", "NH4+"},
            {"H+", "OH-"},
            {"OH-", "HCO3-"},
            {"H+", "PO43-"},
            {"H+", "CH3COO-"},
            {"Ba2+", "SO42-"},
            {"Ba2+", "CO32-"},
            {"Ca2+", "CO32-"},
            {"Ag+", "Cl-"},
            {"Ag+", "OH-"},
            {"Cu2+", "OH-"},
            {"Fe3+", "OH-"},
            {"Fe2+", "OH-"},
            {"Mg2+", "OH-"},
            {"Al3+", "OH-"},
        ):
            if pair.issubset(norm_ions):
                incompatible = True
        can_coexist = not incompatible
        stu_co = ans_s.lower() in ("true", "yes", "能", "共存", "可以", "能共存")
        if stu_co == can_coexist:
            return _sv_ok("离子共存与隐含条件判断正确。", expected, ans_s)
        return _sv_fail(
            "jc_ion_coexist_hidden_jchem",
            details="遗漏无色或酸碱性隐含条件导致离子共存判错。",
            expected_answer=expected,
            zh=zh,
        )

    elif mode == "precipitate_id":
        if expected and ans_s == expected:
            return _sv_ok("沉淀颜色与溶酸性鉴别正确。", expected, ans_s)
        return _sv_fail(
            "jc_salt_precipitate_color_err",
            details="沉淀颜色、溶酸现象或离子溶液颜色判断错误。",
            expected_answer=expected,
            zh=zh,
        )

    if parse_chemical_equation(expected) and parse_chemical_equation(ans_s):
        return check_jchem_equation(expected, ans_s, zh=zh)
    if expected and expected.strip() == ans_s:
        return _sv_ok("复分解反应/酸碱盐判断正确。", expected, ans_s)
    return _sv_fail(
        "jc_double_disp_no_driving",
        details="复分解反应条件或酸碱盐性质判断有误。",
        expected_answer=expected,
        zh=zh,
    )


def check_jchem_double_disp(
    expected: str, answer: str, *, question: str = "", zh: bool = True, **kwargs: Any
) -> StemVerifyResult:
    ctx = _try_json_ctx(expected, kwargs.get("problem_context"))
    mode = str(kwargs.get("mode") or ctx.get("mode") or "")
    if mode:
        r_pair = tuple(kwargs.get("reactants") or ctx.get("reactants") or ("", ""))
        return verify_double_displacement(
            mode,
            answer,
            reactants=(str(r_pair[0]), str(r_pair[1])) if len(r_pair) == 2 else ("", ""),
            ions=kwargs.get("ions") or ctx.get("ions") or (),
            hidden_cond=str(kwargs.get("hidden_cond") or ctx.get("hidden_cond") or ""),
            expected=str(
                ctx.get("expected") or ("" if str(expected).strip().startswith("{") else expected)
            ),
            zh=zh,
        )
    if parse_chemical_equation(expected) and parse_chemical_equation(answer):
        return check_jchem_equation(expected, answer, question=question, zh=zh)
    if str(expected).strip() == str(answer).strip():
        return _sv_ok("复分解反应/酸碱盐判断正确。", expected, answer)
    return _sv_fail(
        "jc_double_disp_no_driving",
        details="复分解反应条件或酸碱盐性质判断有误。",
        expected_answer=expected,
        zh=zh,
    )


def _parse_frac_num(s: str) -> Fraction | None:
    t = str(s or "").strip().replace("%", "").replace("g", "").replace("kg", "").replace(" ", "")
    if not t:
        return None
    if "/" in t:
        parts = t.split("/", 1)
        try:
            n, d = Fraction(parts[0]), Fraction(parts[1])
            return n / d if d != 0 else None
        except Exception:
            return None
    try:
        return Fraction(t)
    except Exception:
        return None


def verify_solubility_mass_percent(
    mode: str,
    student_ans: str,
    *,
    S1: str = "",
    S2: str = "",
    mass_sol: str = "",
    mass_solute: str = "",
    mass_solvent: str = "",
    evap_water: str = "",
    w1: str = "",
    w2: str = "",
    is_caoh2: bool = False,
    mass_equal_known: bool = True,
    error_op: str = "",
    tol_pct: float = 0.0,
    expected: str = "",
    zh: bool = True,
) -> StemVerifyResult:
    """Exact Fraction solver & diagnostic verifier for all 6 j_chem solubility & solution modes."""
    ans_s = str(student_ans or "").strip()
    exact_val: Fraction | None = None
    trap_val: Fraction | None = None
    trap_code = "jc_solubility_per_100g_solution"

    s1_f = _parse_frac_num(S1)
    s2_f = _parse_frac_num(S2)
    msol_f = _parse_frac_num(mass_sol)
    mqual_f = _parse_frac_num(mass_solute)
    msolv_f = _parse_frac_num(mass_solvent)
    evap_f = _parse_frac_num(evap_water)

    if mode == "sat_w" and s1_f is not None:
        exact_val = s1_f / (100 + s1_f)
        trap_val = s1_f / 100
        trap_code = "jc_solubility_per_100g_solution"
    elif mode == "mass_fraction":
        if mqual_f is not None and msolv_f is not None:
            max_diss = mqual_f if s1_f is None else min(mqual_f, msolv_f * s1_f / 100)
            exact_val = max_diss / (max_diss + msolv_f)
            trap_val = mqual_f / msolv_f if msolv_f != 0 else None
    elif mode == "cooling_crystal":
        if is_caoh2:
            exact_val = Fraction(0)
            trap_code = "jc_caoh2_cooling_precipitate"
        elif not mass_equal_known:
            return _sv_fail(
                "jc_sol_curve_no_mass_compare",
                details="未指明溶液总质量相等，不能直接比较降温析出晶体质量。",
                expected_answer=expected,
                zh=zh,
            )
        elif s1_f is not None and s2_f is not None:
            if mqual_f is not None and msolv_f is not None:
                m_diss_init = min(mqual_f, msolv_f * s1_f / 100)
                exact_val = max(Fraction(0), m_diss_init - msolv_f * s2_f / 100)
            elif msol_f is not None:
                exact_val = max(Fraction(0), msol_f * (s1_f - s2_f) / (100 + s1_f))
    elif mode == "evap_crystal" and s1_f is not None and evap_f is not None:
        if msol_f is not None and mqual_f is None and msolv_f is None:
            mqual_f = msol_f * s1_f / (100 + s1_f)
            msolv_f = msol_f * 100 / (100 + s1_f)
        if mqual_f is not None and msolv_f is not None:
            m_diss_init = min(mqual_f, msolv_f * s1_f / 100)
            m_solv_rem = max(Fraction(0), msolv_f - evap_f)
            m_diss_fin = min(m_diss_init, m_solv_rem * s1_f / 100)
            exact_val = m_diss_init - m_diss_fin
    elif mode == "dilution" and msol_f is not None:
        w1_f = _parse_frac_num(w1)
        w2_f = _parse_frac_num(w2)
        if w1_f is not None and w2_f is not None and w2_f != 0:
            if "%" in w1 or w1_f > 1:
                w1_f = w1_f / 100
            if "%" in w2 or w2_f > 1:
                w2_f = w2_f / 100
            m_dilute = msol_f * w1_f / w2_f
            exact_val = m_dilute - msol_f
            trap_val = m_dilute
            trap_code = "jc_dilute_solvent_not_solution"
    elif mode == "prep_error":
        prep_map = {
            "量筒仰视": "low",
            "左码右物": "low",
            "转移洒出": "unchanged",
            "装瓶洒出": "unchanged",
            "俯视量水": "high",
            "固体不纯": "low",
        }
        bias = prep_map.get(error_op, expected)
        if (
            ans_s == bias
            or (bias == "low" and "偏小" in ans_s)
            or (bias == "high" and "偏大" in ans_s)
            or (bias == "unchanged" and "不变" in ans_s)
        ):
            return _sv_ok("配制溶液误差方向判定正确。", expected, ans_s)
        return _sv_fail(
            "jc_prep_solution_error_dir",
            details="配液操作引起的溶质质量分数误差方向判断有误。",
            expected_answer=expected,
            zh=zh,
        )

    if exact_val is not None:
        ans_f = _parse_frac_num(ans_s)
        if ans_f is not None:
            # Handle percentage normalization for sat_w / mass_fraction
            ans_cmp = (
                ans_f / 100
                if (mode in ("sat_w", "mass_fraction") and ("%" in ans_s or "%" in expected))
                else ans_f
            )
            if (
                mode in ("sat_w", "mass_fraction")
                and exact_val <= 1
                and ans_f > 1
                and "%" not in ans_s
            ):
                ans_cmp = ans_f / 100
            rel_tol = max(1e-9, tol_pct / 100.0 if tol_pct > 0 else 1e-4)
            if ans_cmp == exact_val or abs(float(ans_cmp) - float(exact_val)) <= rel_tol * max(
                1.0, abs(float(exact_val))
            ):
                return _sv_ok("溶液与溶解度精确有理数计算正确。", str(exact_val), ans_s)
            if trap_val is not None and abs(float(ans_cmp) - float(trap_val)) <= 1e-3 * max(
                1.0, abs(float(trap_val))
            ):
                return _sv_fail(
                    trap_code, details="落入溶液/溶解度典型误区。", expected_answer=expected, zh=zh
                )
            return _sv_fail(
                "jc_solubility_per_100g_solution",
                details=f"溶解度或溶质质量分数数值错误（期望 {float(exact_val):.4g}）。",
                expected_answer=expected,
                zh=zh,
            )

    dec_eq = _compare_decimal_tracks(str(expected), ans_s, "linear_rel")
    if dec_eq is True:
        return _sv_ok("溶解度/溶质质量分数计算正确。", expected, ans_s)
    if expected and str(expected).strip() == ans_s:
        return _sv_ok("溶液/溶解度判断正确。", expected, ans_s)
    return _sv_fail(
        "jc_solubility_per_100g_solution",
        details="溶解度定义（100g 溶剂）或溶质质量分数换算有误。",
        expected_answer=expected,
        zh=zh,
    )


def check_jchem_solubility(
    expected: str, answer: str, *, question: str = "", zh: bool = True, **kwargs: Any
) -> StemVerifyResult:
    ctx = _try_json_ctx(expected, kwargs.get("problem_context"))
    mode = str(kwargs.get("mode") or ctx.get("mode") or "")
    if mode:
        return verify_solubility_mass_percent(
            mode,
            answer,
            S1=str(kwargs.get("S1") or ctx.get("S1") or ""),
            S2=str(kwargs.get("S2") or ctx.get("S2") or ""),
            mass_sol=str(kwargs.get("mass_sol") or ctx.get("mass_sol") or ""),
            mass_solute=str(kwargs.get("mass_solute") or ctx.get("mass_solute") or ""),
            mass_solvent=str(kwargs.get("mass_solvent") or ctx.get("mass_solvent") or ""),
            evap_water=str(kwargs.get("evap_water") or ctx.get("evap_water") or ""),
            w1=str(kwargs.get("w1") or ctx.get("w1") or ""),
            w2=str(kwargs.get("w2") or ctx.get("w2") or ""),
            is_caoh2=bool(kwargs.get("is_caoh2", ctx.get("is_caoh2", False))),
            mass_equal_known=bool(
                kwargs.get("mass_equal_known", ctx.get("mass_equal_known", True))
            ),
            error_op=str(kwargs.get("error_op") or ctx.get("error_op") or ""),
            tol_pct=float(kwargs.get("tol_pct") or ctx.get("tol_pct") or 0.0),
            expected=str(
                ctx.get("expected") or ("" if str(expected).strip().startswith("{") else expected)
            ),
            zh=zh,
        )
    dec_eq = _compare_decimal_tracks(str(expected), str(answer), "linear_rel")
    if dec_eq is True:
        return _sv_ok("溶解度/溶质质量分数计算正确。", expected, answer)
    if str(expected).strip() == str(answer).strip():
        return _sv_ok("溶液/溶解度判断正确。", expected, answer)
    return _sv_fail(
        "jc_solubility_per_100g_solution",
        details="溶解度定义（100g 溶剂）或溶质质量分数换算有误。",
        expected_answer=expected,
        zh=zh,
    )


def verify_formula_mass_calc(
    mode: str,
    student_ans: str,
    *,
    formula: str,
    target_elem: str = "",
    sample_mass: str = "",
    label_pct: str = "",
    expected: str = "",
    zh: bool = True,
) -> StemVerifyResult:
    """Exact Fraction verifier for Mr, LCM-scaled mass_ratio (NaCl -> 46:71), mass_fraction, elem_mass, and purity."""
    sp_p = parse_species(formula)
    ans_s = str(student_ans or "").strip().replace("：", ":")
    if sp_p is None:
        return _sv_fail(
            "jc_formula_mr_add_mul_err", details="化学式无法解析。", expected_answer=expected, zh=zh
        )
    atoms = sp_p[2]
    try:
        mr = sum(JCHEM_ATOMIC_MASS[el] * cnt for el, cnt in atoms.items())
    except KeyError:
        return _sv_fail(
            "jc_formula_mr_add_mul_err",
            details="化学式包含未知相对原子质量的元素。",
            expected_answer=expected,
            zh=zh,
        )

    if mode == "mr":
        ans_f = _parse_frac_num(ans_s)
        if ans_f is not None and ans_f == mr:
            return _sv_ok("相对分子质量精确匹配。", str(mr), ans_s)
        return _sv_fail(
            "jc_formula_mr_add_mul_err",
            details=f"相对分子质量计算错误（期望 {mr}）。",
            expected_answer=str(mr),
            zh=zh,
        )

    if mode == "mass_ratio":
        masses = [JCHEM_ATOMIC_MASS[el] * atoms[el] for el in atoms]
        denoms = [m.denominator for m in masses]
        lcm_d = 1
        for d in denoms:
            lcm_d = lcm_d * d // math.gcd(lcm_d, d)
        ints = [int(m * lcm_d) for m in masses]
        g = math.gcd(*ints) if ints else 1
        reduced = [v // g for v in ints]
        exp_ratio = ":".join(str(x) for x in reduced)
        # Check student ratio terms
        s_parts = [p.strip() for p in ans_s.split(":") if p.strip()]
        if all(re.fullmatch(r"\d+", p) for p in s_parts) and len(s_parts) == len(reduced):
            s_ints = [int(p) for p in s_parts]
            if s_ints == reduced:
                return _sv_ok("元素质量比最简整数比匹配。", exp_ratio, ans_s)
            if math.gcd(*s_ints) > 1 and [v // math.gcd(*s_ints) for v in s_ints] == reduced:
                return _sv_fail(
                    "jc_quant_ratio_unit_err",
                    details="元素质量比尚未约成最简整数比。",
                    expected_answer=exp_ratio,
                    zh=zh,
                )
        # Trap: atom count ratio instead of mass ratio
        cnts = list(atoms.values())
        cg = math.gcd(*cnts) if cnts else 1
        if s_parts == [str(v // cg) for v in cnts]:
            return _sv_fail(
                "jc_formula_elem_mass_vs_count",
                details="误将原子个数比当作元素质量比。",
                expected_answer=exp_ratio,
                zh=zh,
            )
        return _sv_fail(
            "jc_formula_elem_mass_vs_count",
            details=f"元素质量比错误（期望 {exp_ratio}）。",
            expected_answer=exp_ratio,
            zh=zh,
        )

    if mode == "mass_fraction" and target_elem in atoms:
        w = (JCHEM_ATOMIC_MASS[target_elem] * atoms[target_elem]) / mr
        ans_f = _parse_frac_num(ans_s)
        if ans_f is not None:
            ans_cmp = ans_f / 100 if ("%" in ans_s or ans_f > 1) else ans_f
            if abs(float(ans_cmp) - float(w)) <= 1e-3 * max(1.0, float(w)):
                return _sv_ok("元素质量分数计算正确。", str(w), ans_s)
            if abs(float(ans_f) - float(w)) <= 1e-3 and "%" not in ans_s:
                return _sv_fail(
                    "jc_formula_mass_frac_100",
                    details="计算质量分数忘记乘以 100%。",
                    expected_answer=expected,
                    zh=zh,
                )
        return _sv_fail(
            "jc_formula_mass_frac_100",
            details="元素质量分数计算错误。",
            expected_answer=expected,
            zh=zh,
        )

    if mode == "elem_mass" and target_elem in atoms:
        sm_f = _parse_frac_num(sample_mass)
        if sm_f is not None:
            em = sm_f * (JCHEM_ATOMIC_MASS[target_elem] * atoms[target_elem]) / mr
            ans_f = _parse_frac_num(ans_s)
            if ans_f is not None and abs(float(ans_f) - float(em)) <= 1e-3 * max(
                1.0, abs(float(em))
            ):
                return _sv_ok("样品中元素质量计算精确匹配。", str(em), ans_s)
            return _sv_fail(
                "jc_formula_mr_add_mul_err",
                details=f"元素质量计算有误（期望 {float(em):g}）。",
                expected_answer=str(em),
                zh=zh,
            )

    if mode == "purity" and target_elem in atoms:
        lp_f = _parse_frac_num(label_pct)
        if lp_f is not None:
            if "%" in label_pct or lp_f > 1:
                lp_f = lp_f / 100
            pure_w = (JCHEM_ATOMIC_MASS[target_elem] * atoms[target_elem]) / mr
            purity = lp_f / pure_w
            ans_f = _parse_frac_num(ans_s)
            if ans_f is not None:
                ans_cmp = ans_f / 100 if ("%" in ans_s or ans_f > 1) else ans_f
                if abs(float(ans_cmp) - float(purity)) <= 1e-3 * max(1.0, float(purity)):
                    return _sv_ok("样品纯度计算正确。", str(purity), ans_s)
        return _sv_fail(
            "jc_formula_mass_frac_100",
            details="样品纯度计算错误。",
            expected_answer=expected,
            zh=zh,
        )

    return _sv_fail(
        "jc_formula_mr_add_mul_err", details="化学式定量计算错误。", expected_answer=expected, zh=zh
    )


def check_jchem_formula_mass(
    expected: str, answer: str, *, question: str = "", zh: bool = True, **kwargs: Any
) -> StemVerifyResult:
    ctx = _try_json_ctx(expected, kwargs.get("problem_context"))
    mode = str(kwargs.get("mode") or ctx.get("mode") or "")
    formula = str(kwargs.get("formula") or ctx.get("formula") or "")
    if mode and formula:
        return verify_formula_mass_calc(
            mode,
            answer,
            formula=formula,
            target_elem=str(kwargs.get("target_elem") or ctx.get("target_elem") or ""),
            sample_mass=str(kwargs.get("sample_mass") or ctx.get("sample_mass") or ""),
            label_pct=str(kwargs.get("label_pct") or ctx.get("label_pct") or ""),
            expected=str(
                ctx.get("expected") or ("" if str(expected).strip().startswith("{") else expected)
            ),
            zh=zh,
        )
    e_num = re.sub(r"\s*(?:g/mol|g|%)\s*$", "", str(expected).strip())
    a_num = re.sub(r"\s*(?:g/mol|g|%)\s*$", "", str(answer).strip())
    dec_eq = _compare_decimal_tracks(e_num, a_num, "linear_rel")
    if dec_eq is True:
        return _sv_ok("相对分子质量/元素质量比/质量分数计算正确。", expected, answer)
    if str(expected).strip() == str(answer).strip():
        return _sv_ok("化学式计算结果一致。", expected, answer)
    return _sv_fail(
        "jc_formula_mr_add_mul_err",
        details="化学式相对分子质量或元素质量分数计算有误。",
        expected_answer=expected,
        zh=zh,
    )


def verify_gas_apparatus_combo(
    gas: str,
    reactant_state: str,
    heating: bool,
    student_combo: Mapping[str, Any],
    *,
    check_slots: tuple[str, ...] | None = None,
    require_tail_gas: bool = False,
    zh: bool = True,
) -> StemVerifyResult:
    """Verify gas generator, collection/universal bottle, drying desiccant, and tail-gas slots."""
    props = JCHEM_GAS_PROPS.get(gas)
    if props is None:
        return _sv_fail("jc_gas_apparatus_funnel_seal", details=f"未知目标气体 {gas}。", zh=zh)
    slots = check_slots if check_slots is not None else tuple(student_combo.keys())
    if not slots:
        return _sv_fail("jc_gas_apparatus_funnel_seal", details="未提供任何装置槽位。", zh=zh)

    if "generator" in slots and "generator" in student_combo:
        gen = student_combo["generator"]
        if isinstance(gen, dict):
            if gen.get("liquid_seal") is False:
                return _sv_fail(
                    "jc_gas_apparatus_funnel_seal",
                    details="长颈漏斗下端未伸入液面以下形成液封，气体会从漏斗口逸出。",
                    zh=zh,
                )
            if gen.get("porous_plate") and "powder" in reactant_state:
                return _sv_fail(
                    "jc_gas_apparatus_funnel_seal",
                    details="粉末状固体反应物不能使用带多孔隔板的启普发生器原理装置。",
                    zh=zh,
                )
            if heating and gen.get("tube_tilt") == "up":
                return _sv_fail(
                    "jc_heating_tube_angle_err",
                    details="固固加热试管口必须略向下倾斜，防止冷凝水倒流炸裂试管。",
                    zh=zh,
                )

    if "collection" in slots and "collection" in student_combo:
        col = str(student_combo["collection"]).strip()
        if (props["reacts_with_air"] or abs(props["Mr"] - 29) < 3) and "air" in col.lower():
            return _sv_fail(
                "jc_co2_collect_water_err",
                details=f"{gas} 与空气反应或密度接近空气（Mr={props['Mr']}），严禁使用排空气法。",
                zh=zh,
            )
        if col == "water" and props["soluble"] in ("能溶", "易溶", "极易溶"):
            return _sv_fail(
                "jc_co2_collect_water_err", details=f"{gas} 能/易溶于水，不能用排水法收集。", zh=zh
            )
        if col == "upward_air" and props["Mr"] < 29:
            return _sv_fail(
                "jc_co2_collect_water_err",
                details=f"{gas} 密度小于空气，应向下排空气法而非向上排空气法。",
                zh=zh,
            )
        if col == "downward_air" and props["Mr"] > 29:
            return _sv_fail(
                "jc_co2_collect_water_err",
                details=f"{gas} 密度大于空气，应向上排空气法而非向下排空气法。",
                zh=zh,
            )

    if "universal_bottle_in" in slots and "universal_bottle_in" in student_combo:
        ub = str(student_combo["universal_bottle_in"]).strip()
        if ub == "water_long_in":
            return _sv_fail(
                "jc_gas_apparatus_funnel_seal",
                details="万能瓶排水集气必须短管进气、长管排水（water_short_in）。",
                zh=zh,
            )
        if ub == "short_in" and props["Mr"] > 29 and not props["reacts_with_air"]:
            return _sv_fail(
                "jc_gas_apparatus_funnel_seal",
                details=f"{gas} 密度比空气大，万能瓶排空气应长进短出（long_in）。",
                zh=zh,
            )
        if ub == "long_in" and props["Mr"] < 29:
            return _sv_fail(
                "jc_gas_apparatus_funnel_seal",
                details=f"{gas} 密度比空气小，万能瓶排空气应短进长出（short_in）。",
                zh=zh,
            )

    if "purify" in slots or "dry" in slots or "desiccant" in student_combo:
        wash_idx = student_combo.get("wash_index")
        dry_idx = student_combo.get("dry_index")
        if wash_idx is not None and dry_idx is not None and int(wash_idx) >= int(dry_idx):
            return _sv_fail(
                "jc_gas_dry_alkali_acid_mix",
                details="混合气体净化必须“先除杂、后干燥”（干燥在最后，避免气体再带出水蒸气）。",
                zh=zh,
            )
        des = str(student_combo.get("desiccant") or student_combo.get("dry") or "").strip().lower()
        if (gas, des) in INCOMPATIBLE_DESICCANTS:
            return _sv_fail(
                "jc_gas_dry_alkali_acid_mix",
                details=f"干燥剂 {des} 会与目标气体 {gas} 发生化学反应。",
                zh=zh,
            )

    if (require_tail_gas or "tail_gas" in slots) and props["toxic_tail_gas"]:
        if not student_combo.get("tail_gas"):
            return _sv_fail(
                "jc_co_reduction_order_tail",
                details=f"{gas} 有毒污染空气，必须配套尾气点燃或吸收装置。",
                zh=zh,
            )

    return _sv_ok("气体制取、净化干燥与收集装置选型正确。", gas, str(dict(student_combo)))


def check_jchem_gas_apparatus(
    expected: str, answer: str, *, question: str = "", zh: bool = True, **kwargs: Any
) -> StemVerifyResult:
    ctx = _try_json_ctx(expected, kwargs.get("problem_context"))
    a_obj = _try_json_ctx(answer, None)
    gas = str(kwargs.get("gas") or ctx.get("gas") or "")
    if gas and a_obj:
        return verify_gas_apparatus_combo(
            gas,
            str(kwargs.get("reactant_state") or ctx.get("reactant_state") or "solid_liquid"),
            bool(kwargs.get("heating", ctx.get("heating", False))),
            a_obj,
            check_slots=tuple(kwargs.get("check_slots") or ctx.get("check_slots") or ()) or None,
            require_tail_gas=bool(
                kwargs.get("require_tail_gas", ctx.get("require_tail_gas", False))
            ),
            zh=zh,
        )
    if str(expected).strip() == str(answer).strip():
        return _sv_ok("气体制备与实验装置选择正确。", expected, answer)
    return _sv_fail(
        "jc_gas_apparatus_funnel_seal",
        details="气体发生、收集或干燥实验装置判断错误。",
        expected_answer=expected,
        zh=zh,
    )


def verify_impurity_removal(
    host: str,
    impurity: str,
    student_reagent: str = "",
    separation_op: str = "",
    *,
    task_mode: str = "purify",
    step_sequence: Sequence[str] = (),
    zh: bool = True,
) -> StemVerifyResult:
    """Verify impurity removal (no host loss, no new ion, crude salt 5-rule order) and NaOH deterioration test."""
    reagent = str(student_reagent or "").strip()
    seq = [str(x).strip() for x in step_sequence if str(x).strip()]

    if task_mode == "deterioration_test":
        if seq:
            low_seq = [x.lower() for x in seq]
            # Forbid phenolphthalein before removing carbonate
            if "phenolphthalein" in low_seq and any(
                r in low_seq for r in ("cacl2", "bacl2", "ca(no3)2", "ba(no3)2")
            ):
                p_idx = low_seq.index("phenolphthalein")
                r_idx = min(
                    low_seq.index(r)
                    for r in ("cacl2", "bacl2", "ca(no3)2", "ba(no3)2")
                    if r in low_seq
                )
                if p_idx < r_idx:
                    return _sv_fail(
                        "jc_alkali_deterioration_test",
                        details="不能先滴加酚酞后加中性盐除碳酸根，碳酸钠也呈碱性会干扰。",
                        zh=zh,
                    )
            # Forbid Ca(OH)2 / Ba(OH)2
            if any(x in ("Ca(OH)2", "Ba(OH)2") for x in seq):
                return _sv_fail(
                    "jc_alkali_deterioration_test",
                    details="除碳酸钠不能用 Ca(OH)2/Ba(OH)2，会引入新的 OH- 干扰后续氢氧化钠检验。",
                    zh=zh,
                )
            # Forbid Ba2+/Ca2+ paired with SO4^2- salt, or Cl- paired with AgNO3
            has_ba_ca = any(
                any(k in x for k in ("BaCl2", "Ba(NO3)2", "CaCl2", "Ca(NO3)2")) for x in seq
            )
            has_so4 = any("SO4" in x for x in seq)
            if has_ba_ca and has_so4:
                return _sv_fail(
                    "jc_alkali_deterioration_test",
                    details="前步引入的 Ba²⁺/Ca²⁺ 会与后续硫酸盐生成硫酸钡/硫酸钙白色沉淀干扰检验。",
                    zh=zh,
                )
            has_cl = any(any(k in x for k in ("CaCl2", "BaCl2", "HCl")) for x in seq)
            has_ag = any("AgNO3" in x for x in seq)
            if has_cl and has_ag:
                return _sv_fail(
                    "jc_alkali_deterioration_test",
                    details="前步引入的 Cl⁻ 会与后续 AgNO3 生成 AgCl 白色沉淀干扰。",
                    zh=zh,
                )
        if reagent in ("Ca(OH)2", "Ba(OH)2"):
            return _sv_fail(
                "jc_alkali_deterioration_test",
                details="检验部分变质时加入 Ca(OH)2 会生成新 OH-，干扰原 NaOH 存在判断。",
                zh=zh,
            )
        if reagent in STRONG_ACIDS or reagent in MEDIUM_ORGANIC_ACIDS:
            return _sv_fail(
                "jc_neutralization_heat_vs_ph",
                details="酸会与目标物 NaOH 发生中和反应，不能用于除杂后留存碱检验。",
                zh=zh,
            )
        if reagent in ("Na2SO4", "NaCl", "KNO3", "KCl"):
            return _sv_fail(
                "jc_double_disp_no_driving",
                details=f"{reagent} 不与 Na2CO3 发生反应，无法除去碳酸根干扰。",
                zh=zh,
            )
        return _sv_ok("碱变质防干扰检验方案正确。", host, reagent or str(seq))

    # Purify mode
    if seq:
        # Crude salt soluble impurity 5-rule exact check
        req_core = {"NaOH", "BaCl2", "Na2CO3", "filter", "HCl"}
        seq_set = set(seq) - {"evaporate"}
        if seq_set != req_core or len(seq) != len(set(seq)):
            return _sv_fail(
                "jc_impurity_intro_new_ion",
                details="粗盐除可溶性杂质步骤集不完整或含多余/重复步骤。",
                zh=zh,
            )
        idx_map = {step_k: i for i, step_k in enumerate(seq)}
        if not (max(idx_map["NaOH"], idx_map["BaCl2"], idx_map["Na2CO3"]) < idx_map["filter"]):
            return _sv_fail(
                "jc_impurity_intro_new_ion",
                details="三种除杂沉淀剂（NaOH、BaCl2、Na2CO3）必须全部在过滤之前加入。",
                zh=zh,
            )
        if not (idx_map["BaCl2"] < idx_map["Na2CO3"]):
            return _sv_fail(
                "jc_impurity_intro_new_ion",
                details="Na2CO3 必须在 BaCl2 之后加入，才能一并除去过量的 Ba²⁺。",
                zh=zh,
            )
        if not (idx_map["filter"] < idx_map["HCl"]):
            return _sv_fail(
                "jc_impurity_intro_new_ion",
                details="稀盐酸必须在过滤之后加入，否则会重新溶解沉淀杂质。",
                zh=zh,
            )
        if "evaporate" in idx_map and not (idx_map["HCl"] < idx_map["evaporate"]):
            return _sv_fail(
                "jc_impurity_intro_new_ion",
                details="蒸发结晶应在加稀盐酸之后，使过量 HCl 挥发除净。",
                zh=zh,
            )
        return _sv_ok("粗盐多步除杂工艺链顺序与试剂完全正确。", host, str(seq))

    # Single-step common purify traps
    if host == "CO2" and impurity == "CO" and any(k in reagent for k in ("点燃", "O2", "氧气")):
        return _sv_fail(
            "jc_co_vs_co2_limewater",
            details="CO2 中混有少量 CO 不能用点燃法除去（大量 CO2 中 CO 点不着且易引入 O2 杂质）。",
            zh=zh,
        )
    if host == "NaOH" and impurity == "Na2CO3" and "BaCl2" in reagent:
        return _sv_fail(
            "jc_impurity_intro_new_ion",
            details="用 BaCl2 除去 NaOH 中的 Na2CO3 会引入新杂质 Cl⁻（应选用 Ca(OH)2 或 Ba(OH)2）。",
            zh=zh,
        )
    if reagent and host and reagent == host:
        return _sv_fail(
            "jc_impurity_intro_new_ion", details="所选试剂不能引入目标物自身或消耗主体物质。", zh=zh
        )
    return _sv_ok("除杂试剂与分离操作符合不减、不增、易分离原则。", host, reagent)


def check_jchem_impurity(
    expected: str, answer: str, *, question: str = "", zh: bool = True, **kwargs: Any
) -> StemVerifyResult:
    ctx = _try_json_ctx(expected, kwargs.get("problem_context"))
    host = str(kwargs.get("host") or ctx.get("host") or "")
    impurity = str(kwargs.get("impurity") or ctx.get("impurity") or "")
    task_mode = str(kwargs.get("task_mode") or ctx.get("task_mode") or "purify")
    a_obj = _try_json_ctx(answer, None)
    seq = (
        list(kwargs.get("step_sequence") or a_obj.get("step_sequence") or ())
        if isinstance(a_obj, dict)
        else list(kwargs.get("step_sequence") or ())
    )
    if host or seq or task_mode == "deterioration_test":
        reagent = (
            str(a_obj.get("student_reagent") or "")
            if isinstance(a_obj, dict) and a_obj
            else str(answer or "").strip()
        )
        return verify_impurity_removal(
            host=host,
            impurity=impurity,
            student_reagent=reagent,
            separation_op=str(kwargs.get("separation_op") or a_obj.get("separation_op") or ""),
            task_mode=task_mode,
            step_sequence=seq,
            zh=zh,
        )
    if str(expected).strip() == str(answer).strip():
        return _sv_ok("除杂/鉴别与工艺流程判断正确。", expected, answer)
    return _sv_fail(
        "jc_impurity_intro_new_ion",
        details="物质鉴别或除杂方案错误。",
        expected_answer=expected,
        zh=zh,
    )


def verify_jchem_numeric_ratio(
    student_ans: str,
    expected_ans: str,
    *,
    mode: str = "scalar_unit",
    expected_unit: str = "",
    allow_ratio_percent_equiv: bool = False,
    require_coprime: bool = False,
    trap_map: Mapping[str, str] | None = None,
    zh: bool = True,
) -> StemVerifyResult:
    """Fraction & math.gcd verifier across scalar_unit, ratio, ordered_tuple, kv_tuple, and ph_int modes."""

    def _norm_punct(s: str) -> str:
        return str(s or "").strip().replace("：", ":").replace("，", ",").replace("；", ";")

    stu_s = _norm_punct(student_ans)
    exp_s = _norm_punct(expected_ans)
    if trap_map:
        for tk, tc in trap_map.items():
            if stu_s == _norm_punct(tk):
                return _sv_fail(
                    tc, details=f"命中定量诱错值 ({tk})。", expected_answer=exp_s, zh=zh
                )

    if mode == "ph_int":
        if not re.fullmatch(r"\d+", stu_s) or not (0 <= int(stu_s) <= 14):
            return _sv_fail(
                "jc_ph_paper_prewet",
                details="广泛 pH 试纸只能读取 0–14 的整数。",
                expected_answer=exp_s,
                zh=zh,
            )
        if int(stu_s) == int(exp_s):
            return _sv_ok("广泛 pH 试纸整数读数正确。", exp_s, stu_s)
        return _sv_fail(
            "jc_ph_paper_prewet",
            details=f"pH 读数不匹配（期望 {exp_s}，实际 {stu_s}）。",
            expected_answer=exp_s,
            zh=zh,
        )

    if mode == "kv_tuple":

        def _parse_kv(s: str) -> dict[str, Fraction] | None:
            out: dict[str, Fraction] = {}
            for seg in [p.strip() for p in s.split(",") if p.strip()]:
                if ":" not in seg:
                    return None
                k, v = (x.strip() for x in seg.split(":", 1))
                fv = _parse_frac_num(v)
                if not k or fv is None:
                    return None
                if fv != 0:
                    out[k] = fv
            return out

        dk_e, dk_a = _parse_kv(exp_s), _parse_kv(stu_s)
        if dk_e is not None and dk_a is not None and dk_e == dk_a:
            return _sv_ok("原子/组分计数键值对完全匹配。", exp_s, stu_s)
        return _sv_fail(
            "jc_eq_atom_unbalanced",
            details=f"键值对计数不匹配（期望 {exp_s}，实际 {stu_s}）。",
            expected_answer=exp_s,
            zh=zh,
        )

    if mode == "ordered_tuple":

        def _parse_tuple(s: str) -> list[Fraction] | None:
            parts = [
                p.strip()
                for p in re.split(
                    r"[,，;；、&]|以及|或者|和|与|及|或|(?<![A-Za-z])(?:and|or)(?![A-Za-z])",
                    s,
                    flags=re.IGNORECASE,
                )
                if p.strip()
            ]
            vals = [_parse_frac_num(p) for p in parts]
            return vals if parts and all(v is not None for v in vals) else None  # type: ignore[return-value]

        te, ta = _parse_tuple(exp_s), _parse_tuple(stu_s)
        if te is not None and ta is not None and te == ta:
            return _sv_ok("有序数值元组逐位精确匹配（未约简）。", exp_s, stu_s)
        return _sv_fail(
            "jc_eq_stoich_ratio_coef_miss",
            details=f"有序元组数值不匹配（期望 {exp_s}，实际 {stu_s}）。",
            expected_answer=exp_s,
            zh=zh,
        )

    if mode == "ratio":

        def _parse_int_ratio(s: str) -> tuple[list[int] | None, bool]:
            parts = [p.strip() for p in s.split(":") if p.strip()]
            if len(parts) < 2:
                return None, False
            if not all(re.fullmatch(r"\d+", p) for p in parts):
                return None, True  # non-integer ratio flag
            nums = [int(p) for p in parts]
            if any(x <= 0 for x in nums):
                return None, True
            return nums, False

        re_nums, _ = _parse_int_ratio(exp_s)
        ra_nums, non_int = _parse_int_ratio(stu_s)
        if non_int or re_nums is None or ra_nums is None:
            return _sv_fail(
                "jc_quant_ratio_unit_err",
                details="化学比例必须为正整数连比（如 a:b:c）。",
                expected_answer=exp_s,
                zh=zh,
            )
        if len(re_nums) != len(ra_nums):
            return _sv_fail(
                "jc_eq_stoich_ratio_coef_miss",
                details="比例项数不匹配。",
                expected_answer=exp_s,
                zh=zh,
            )
        ge = math.gcd(*re_nums)
        ga = math.gcd(*ra_nums)
        re_red = [x // ge for x in re_nums]
        ra_red = [x // ga for x in ra_nums]
        if ra_red == re_red:
            if require_coprime and ga > 1:
                return _sv_fail(
                    "jc_quant_ratio_unit_err",
                    details="比值比例方向正确，但尚未约成最简互质整数比。",
                    expected_answer=exp_s,
                    zh=zh,
                )
            return _sv_ok("化学比例数值等价匹配。", exp_s, stu_s)
        return _sv_fail(
            "jc_eq_stoich_ratio_coef_miss",
            details=f"化学比例错误（期望 {exp_s}，实际 {stu_s}）。",
            expected_answer=exp_s,
            zh=zh,
        )

    # scalar_unit mode
    _UNIT_SCALES: dict[str, tuple[str, Fraction]] = {
        "t": ("mass", Fraction(10**6)),
        "kg": ("mass", Fraction(1000)),
        "g": ("mass", Fraction(1)),
        "mg": ("mass", Fraction(1, 1000)),
        "L": ("vol", Fraction(1000)),
        "l": ("vol", Fraction(1000)),
        "mL": ("vol", Fraction(1)),
        "ml": ("vol", Fraction(1)),
        "cm³": ("vol", Fraction(1)),
        "cm3": ("vol", Fraction(1)),
        "cm^3": ("vol", Fraction(1)),
        "%": ("pct", Fraction(1, 100)),
        "°C": ("temp", Fraction(1)),
        "℃": ("temp", Fraction(1)),
    }

    def _split_val_unit(s: str) -> tuple[Fraction | None, str]:
        m_u = re.match(r"^(.+?)\s*(t|kg|mg|g|mL|ml|L|l|cm³|cm3|cm\^3|%|°C|℃)\s*$", s)
        if m_u:
            return _parse_frac_num(m_u.group(1)), m_u.group(2)
        return _parse_frac_num(s), ""

    ve, ue = _split_val_unit(exp_s)
    va, ua = _split_val_unit(stu_s)
    target_u = expected_unit or ue
    if ve is not None and va is not None:
        # 3-tier percent scale disambiguation
        is_pct_target = (target_u == "%") or exp_s.endswith("%")
        if allow_ratio_percent_equiv:
            ve_n = ve * Fraction(1, 100) if ue == "%" else ve
            va_n = va * Fraction(1, 100) if ua == "%" else va
            if ve_n == va_n:
                return _sv_ok("比值/百分数等价匹配。", exp_s, stu_s)
        elif is_pct_target:
            # Bare number in % slot is interpreted as percentage points (50 == 50%, 0.5 != 50%)
            if ua and ua != "%":
                return _sv_fail(
                    "jc_quant_ratio_unit_err",
                    details=f"单位维度冲突（期望百分数 %，实际带单位 {ua}）。",
                    expected_answer=exp_s,
                    zh=zh,
                )
            if ve == va:
                return _sv_ok("百分数数值匹配。", exp_s, stu_s)
            if va * 100 == ve and not ua:
                return _sv_fail(
                    "jc_formula_mass_frac_100",
                    details="漏乘 100%，直接提交了小数形式。",
                    expected_answer=exp_s,
                    zh=zh,
                )
            return _sv_fail(
                "jc_eq_stoich_ratio_coef_miss",
                details=f"百分数结果不匹配（期望 {exp_s}，实际 {stu_s}）。",
                expected_answer=exp_s,
                zh=zh,
            )
        else:
            # Dimension check when units are given
            if ua and target_u and ua in _UNIT_SCALES and target_u in _UNIT_SCALES:
                fam_a, sc_a = _UNIT_SCALES[ua]
                fam_e, sc_e = _UNIT_SCALES[target_u]
                if fam_a != fam_e:
                    return _sv_fail(
                        "jc_quant_ratio_unit_err",
                        details=f"单位量纲冲突（期望 {target_u}，实际 {ua}）。",
                        expected_answer=exp_s,
                        zh=zh,
                    )
                if ve * sc_e == va * sc_a:
                    return _sv_ok("物理/化学量单位换算精确匹配。", exp_s, stu_s)
            elif not ua and ue:
                if ve == va:
                    return _sv_ok("化学定量数值匹配。", exp_s, stu_s)
            elif not target_u and not ua:
                if ve == va:
                    return _sv_ok("无量纲精确数值匹配。", exp_s, stu_s)
                if ua == "%" and va * Fraction(1, 100) == ve:
                    return _sv_ok("无量纲与百分数等价。", exp_s, stu_s)
            elif not target_u and ua == "%" and va * Fraction(1, 100) == ve:
                return _sv_ok("无量纲与百分数等价。", exp_s, stu_s)
            # Fall back to Decimal tolerance if needed
            deq = _compare_decimal_tracks(str(float(ve)), str(float(va)), "linear_rel")
            if deq is True and (not ua or not target_u or ua == target_u):
                return _sv_ok("化学定量数值在允许误差内匹配。", exp_s, stu_s)
            return _sv_fail(
                "jc_eq_stoich_ratio_coef_miss",
                details=f"定量计算结果不匹配（期望 {exp_s}，实际 {stu_s}）。",
                expected_answer=exp_s,
                zh=zh,
            )

    if exp_s and exp_s == stu_s:
        return _sv_ok("定量结果一致。", exp_s, stu_s)
    return _sv_fail(
        "jc_eq_stoich_ratio_coef_miss",
        details="化学定量计算结果不匹配。",
        expected_answer=exp_s,
        zh=zh,
    )


def check_jchem_numeric_ratio(
    expected: str, answer: str, *, question: str = "", zh: bool = True, **kwargs: Any
) -> StemVerifyResult:
    ctx = _try_json_ctx(expected, kwargs.get("problem_context"))
    mode = str(kwargs.get("mode") or ctx.get("mode") or "")
    allow_equiv = bool(
        kwargs.get("allow_ratio_percent_equiv", ctx.get("allow_ratio_percent_equiv", False))
    )
    require_coprime = bool(kwargs.get("require_coprime", ctx.get("require_coprime", False)))
    expected_unit = str(kwargs.get("expected_unit") or ctx.get("expected_unit") or "")
    trap_map = kwargs.get("trap_map") or ctx.get("trap_map")
    exp_val = str(
        ctx.get("expected") or ("" if str(expected).strip().startswith("{") else expected)
    )
    if not mode:
        exp_norm = exp_val.replace("：", ":").replace("，", ",")
        ans_norm = str(answer).replace("：", ":")
        if ":" in exp_norm and "," in exp_norm:
            mode = "kv_tuple"
        elif ":" in exp_norm and ":" in ans_norm:
            mode = "ratio"
        else:
            mode = "scalar_unit"
    return verify_jchem_numeric_ratio(
        answer,
        exp_val,
        mode=mode,
        expected_unit=expected_unit,
        allow_ratio_percent_equiv=allow_equiv,
        require_coprime=require_coprime,
        trap_map=trap_map,
        zh=zh,
    )


_CHECKER_TO_MISCONCEPTIONS: dict[str, tuple[str, ...]] = {
    "check_atom_balance": (
        "hc_atom_not_balanced",
        "hc_na2o2_fe_al_stoich",
        "hc_al_amphoteric_curve_err",
        "hc_fountain_no2_vol_err",
        "hc_cl2_water_bleach_err",
        "hc_n_s_cl_redox_prod",
        "hc_sio2_acid_reaction_err",
        "hc_na2co3_nahco3_drop_err",
    ),
    "check_charge_balance": (
        "hc_charge_not_balanced",
        "hc_ion_coexist_hidden_err",
        "hc_ion_test_order_interfere",
        "hc_fe2_fe3_test_mix",
        "hc_hydrolysis_eq_arrow_err",
        "hc_hydrolysis_ion_order",
        "hc_material_proton_bal_err",
    ),
    "check_ionic_splitting": (
        "hc_weak_electrolyte_split",
        "hc_electrolyte_self_ion",
        "hc_acid_salt_ratio_err",
    ),
    "check_redox_electrons": (
        "hc_redox_e_not_balanced",
        "hc_redox_medium_pad_err",
        "hc_oxidant_reductant_swap",
        "hc_ox_state_assign_err",
        "hc_disprop_e_count_err",
        "hc_so2_bleach_vs_redox",
    ),
    "check_stp_224_trap": (
        "hc_stp_224_non_gas",
        "hc_avogadro_tp_cond_miss",
        "hc_molar_mass_na_unit",
        "hc_mole_micro_scope_err",
    ),
    "check_limiting_reagent": ("hc_limiting_reagent_miss", "hc_tga_mass_loss_err"),
    "check_equilibrium_k": (
        "hc_eq_solid_in_k_expr",
        "hc_eq_flag_const_var_err",
        "hc_catalyst_shift_yield_err",
    ),
    "check_lechatelier_shift": (
        "hc_lechatelier_temp_dir",
        "hc_catalyst_shift_yield_err",
        "hc_rate_inert_gas_err",
    ),
    "check_ph_mixing": (
        "hc_ph_mix_no_neutralize",
        "hc_ph_dilute_cross_7",
        "hc_kw_temp_neutral_ph7",
        "hc_weak_elec_dilute_ka",
        "hc_delta_ph_pka_read_err",
        "hc_water_ion_suppress_err",
        "hc_kh_ka_relation_err",
    ),
    "check_electrochem_poles": (
        "hc_electrochem_pole_swap",
        "hc_active_anode_discharge_err",
        "hc_electron_in_solution_err",
        "hc_ion_membrane_migrate_err",
        "hc_salt_bridge_dir_err",
        "hc_fuel_cell_medium_err",
        "hc_recharge_pole_connect_err",
        "hc_metal_corrode_cathode",
    ),
    "check_organic_valence": (
        "hc_organic_valence_over",
        "hc_ch4_planar_isomer_err",
        "hc_organic_coplanar_err",
        "hc_hybrid_bond_angle_err",
        "hc_sigma_pi_count_err",
        "hc_lewis_bond_type_err",
    ),
    "check_molarity_solution": ("hc_conc_dilute_vol_mix", "hc_volumetric_flask_err"),
    "check_thermochem_hess": (
        "hc_hess_law_rev_sign",
        "hc_bond_energy_sign_swap",
        "hc_thermochem_state_coef",
        "hc_endo_exo_cond_mix",
        "hc_neutralization_heat_err",
        "hc_gibbs_spont_temp_err",
    ),
    "check_ice_table_kp": ("hc_kp_mole_frac_err", "hc_limiting_reagent_miss"),
    "check_three_conservations": ("hc_material_proton_bal_err", "hc_hydrolysis_ion_order"),
    "check_ksp_precipitation": ("hc_ksp_precip_conv_err", "hc_ksp_step_precip_err"),
    "check_electron_config": (
        "hc_cr_cu_hund_exception",
        "hc_ion_lose_4s_first_err",
        "hc_unpaired_e_count_err",
        "hc_isotope_nuclide_mix",
        "hc_nuclide_mass_num_err",
    ),
    "check_periodic_property": (
        "hc_ie1_anomaly_miss",
        "hc_periodic_radius_trend",
        "hc_electroneg_polarity_err",
        "hc_nonmetal_acidity_err",
    ),
    "check_vsepr_hybrid": (
        "hc_vsepr_lp_omit_err",
        "hc_vsepr_model_vs_shape",
        "hc_hybrid_bond_angle_err",
        "hc_sigma_pi_count_err",
        "hc_complex_coord_num_err",
        "hc_hbond_stability_mix",
        "hc_intramol_hbond_bp_err",
        "hc_lewis_bond_type_err",
    ),
    "check_crystal_unit_cell": (
        "hc_unit_cell_share_err",
        "hc_cell_density_unit_pm",
        "hc_frac_coord_proj_err",
        "hc_crystal_type_mp_err",
    ),
    "check_organic_stoich_isomer": (
        "hc_organic_isomer_count",
        "hc_chiral_cis_trans_err",
        "hc_nmr_equiv_h_err",
        "hc_add_vs_sub_mech_err",
        "hc_haloalkane_sub_elim_swap",
        "hc_alcohol_ox_alpha_h_err",
        "hc_ethanol_ester_bond_err",
        "hc_phenol_co2_product_err",
        "hc_hcho_silver_ratio_err",
        "hc_func_group_hydrolysis",
        "hc_amide_hydrolysis_medium",
        "hc_organic_func_interfere",
        "hc_protect_group_omit_err",
        "hc_polymer_monomer_rev_err",
        "hc_sugar_hydrolysis_no_base",
        "hc_sugar_polymer_isomer_err",
        "hc_atom_economy_yield_mix",
    ),
    "check_titration_quantitative": ("hc_titration_vol_dir_err", "hc_titration_indicator_err"),
    "check_experiment_process_logic": (
        "hc_flow_ph_window_err",
        "hc_flow_leach_rate_err",
        "hc_flow_crystal_wash_err",
        "hc_exp_gas_purify_order",
        "hc_airtight_check_err",
        "hc_extract_distill_op_err",
        "hc_feoh2_prep_ox_err",
        "hc_brine_purify_order_err",
        "hc_anhydrous_hydrolysis_err",
        "hc_competing_selectivity_err",
    ),
    "check_substance_classification": (
        "hc_oxide_class_cross_err",
        "hc_pure_mixture_allotrope_err",
        "hc_colloid_essence_err",
        "hc_coal_oil_phys_chem_err",
        "hc_isotope_nuclide_mix",
    ),
    "check_reaction_rate": (
        "hc_rate_stoich_var_err",
        "hc_rate_inert_gas_err",
        "hc_activation_rds_err",
    ),
}


def _hchem_norm_text(s: str) -> str:
    t = _strip_latex_chem(str(s or "").strip())
    t = re.sub(r"[。；，,;.\s]+$", "", t)
    return re.sub(r"\s+", "", t)


_ACTIVE_CHEM_STRICTNESS: ContextVar[str | None] = ContextVar(
    "_ACTIVE_CHEM_STRICTNESS", default=None
)


def _chem_strictness_tols(strictness_profile: str | None) -> tuple[Decimal, Decimal]:
    eff = strictness_profile if strictness_profile is not None else _ACTIVE_CHEM_STRICTNESS.get()
    if eff == "university":
        return Decimal("0.005"), Decimal("0.01")
    if eff == "junior":
        return Decimal("0.02"), Decimal("0.02")
    return Decimal("0.015"), Decimal("0.02")


def _hchem_compare_quantity(
    exp_s: str,
    ans_s: str,
    *,
    checker: str,
    question: str = "",
    problem_context: dict[str, Any] | None = None,
    allow_percent_equiv: bool = False,
    strictness_profile: str | None = None,
) -> bool | None:
    """Compare quantitative/algebraic chemistry values using 3-track Decimal and bounded SymPy."""
    if _is_chem_structural_formula(exp_s) or _is_chem_structural_formula(ans_s):
        return None
    track = _infer_numeric_track(checker, question, exp_s, problem_context)
    rel_tol, log_tol = _chem_strictness_tols(strictness_profile)
    # Optional percent equivalence (e.g. "25%" vs "25" when strip_percent or conversion)
    deq = _compare_decimal_tracks(exp_s, ans_s, track, rel_tol=rel_tol, log_tol=log_tol)
    if deq is True:
        return True
    if allow_percent_equiv and track in ("linear_rel", "sci_rel"):
        e_has_pct = "%" in exp_s
        a_has_pct = "%" in ans_s
        if (
            e_has_pct != a_has_pct
            and _chem_quantity_parts(ans_s if e_has_pct else exp_s)[1] is None
        ):
            de = _parse_chem_decimal(exp_s)
            da = _parse_chem_decimal(ans_s)
            if de is not None and da is not None and de != 0:
                if e_has_pct and abs(de - da * Decimal(100)) / abs(de) <= rel_tol:
                    return True
                if a_has_pct and abs(de * Decimal(100) - da) / abs(de * Decimal(100)) <= rel_tol:
                    return True
    if deq is False:
        return False

    # Symbolic fallback (e.g. 0.5N_A == N_A/2, lg2, Ksp=4s^3, etc.)
    e_sym_in = re.sub(r"\bN_?A\b", "NA", exp_s).replace("−", "-")
    a_sym_in = re.sub(r"\bN_?A\b", "NA", ans_s).replace("−", "-")
    se = _chem_ast_to_sympy(e_sym_in)
    sa = _chem_ast_to_sympy(a_sym_in)
    if se is not None and sa is not None:
        try:
            if _simplify_checked(se - sa) == 0:
                return True
            if se.free_symbols == sa.free_symbols and not se.free_symbols:
                if track == "exact_int":
                    return False
                if not all(v.is_real and v.is_finite for v in (se, sa)):
                    return False
                # Float conversion turns very small opposite values into signed zeros.
                de, da = (Decimal(str(v.evalf(35))) for v in (se, sa))
                if not (de.is_finite() and da.is_finite()):
                    return False
                if track == "log":
                    return abs(de - da) <= log_tol
                if de == 0 or da == 0 or (de > 0) != (da > 0):
                    return False
                return abs(de - da) <= rel_tol * abs(de)
            return False
        except Exception:
            pass
    return None


def _check_positive_species_or_text(exp_s: str, ans_s: str) -> bool:
    if not exp_s or not ans_s:
        return False
    if exp_s == ans_s or _hchem_norm_text(exp_s) == _hchem_norm_text(ans_s):
        return True
    ep = parse_species(exp_s)
    ap = parse_species(ans_s)
    if ep is not None and ap is not None and ep[0] == ap[0] and ep[1] == ap[1]:
        return True
    return False


def _canonicalize_inequality_chain(s: str) -> list[str] | None:
    """Normalize monotonic chains `A > B > C` and `C < B < A` to descending tuple."""
    t = _strip_latex_chem(str(s or "").strip()).replace(" ", "")
    t = t.replace("＞", ">").replace("＜", "<").replace(">=", "≥").replace("<=", "≤")
    if ">" in t and "<" not in t and "≥" not in t and "≤" not in t:
        return [p for p in t.split(">") if p]
    if "<" in t and ">" not in t and "≥" not in t and "≤" not in t:
        parts = [p for p in t.split("<") if p]
        return list(reversed(parts)) if len(parts) >= 2 else None
    return None


def _parse_electron_config_map(s: str) -> dict[str, int] | None:
    """Parse ground-state or ion electron configurations (with [He]/[Ne]/[Ar]/[Kr]/[Xe] cores) into subshell counts."""
    t = _protect_unicode_superscripts(str(s or "").strip())
    t = t.replace("^", "").replace("{", "").replace("}", "").replace(" ", "")
    cores: dict[str, dict[str, int]] = {
        "[He]": {"1s": 2},
        "[Ne]": {"1s": 2, "2s": 2, "2p": 6},
        "[Ar]": {"1s": 2, "2s": 2, "2p": 6, "3s": 2, "3p": 6},
        "[Kr]": {"1s": 2, "2s": 2, "2p": 6, "3s": 2, "3p": 6, "3d": 10, "4s": 2, "4p": 6},
        "[Xe]": {
            "1s": 2,
            "2s": 2,
            "2p": 6,
            "3s": 2,
            "3p": 6,
            "3d": 10,
            "4s": 2,
            "4p": 6,
            "4d": 10,
            "5s": 2,
            "5p": 6,
        },
    }
    occ: dict[str, int] = {}
    for core, cmap in cores.items():
        if t.startswith(core):
            occ.update(cmap)
            t = t[len(core) :]
            break
    if not t and not occ:
        return None
    idx = 0
    while idx < len(t):
        m = re.match(r"([1-7][spdf])(\d{1,2}?)(?=[1-7][spdf]|$)", t[idx:])
        if not m:
            return None
        sub = m.group(1)
        cnt = int(m.group(2))
        cap = {"s": 2, "p": 6, "d": 10, "f": 14}[sub[1]]
        if cnt < 0 or cnt > cap:
            return None
        occ[sub] = occ.get(sub, 0) + cnt
        idx += len(m.group(0))
    return occ if occ else None


def _split_thermochem_equation(s: str) -> tuple[str, str] | None:
    """Split 'H2(g) + 1/2O2(g) = H2O(l) ΔH = -285.8 kJ/mol' into (eq_part, delta_h_part)."""
    m = re.search(
        r"[;；,，\s]*(?:\\Delta\s*H|ΔH)\s*([=≈]\s*.+)$", str(s or "").strip(), re.IGNORECASE
    )
    if not m:
        return None
    eq_part = str(s[: m.start()]).strip().rstrip(";；,，")
    dh_part = "ΔH " + m.group(1).strip()
    if not eq_part:
        return None
    return eq_part, dh_part


_STP_NONGAS_KEYWORDS: tuple[str, ...] = (
    "水",
    "H2O",
    "乙醇",
    "C2H5OH",
    "甲醇",
    "CH3OH",
    "CCl4",
    "四氯化碳",
    "苯",
    "C6H6",
    "SO3",
    "三氧化硫",
    "HF",
    "戊烷",
    "C5H12",
    "己烷",
    "C6H14",
    "庚烷",
    "C7H16",
    "辛烷",
    "C8H18",
    "CHCl3",
    "三氯甲烷",
    "氯仿",
    "CS2",
    "CH2Cl2",
    "二氯甲烷",
    "Br2",
    "液溴",
    "I2",
    "Hg",
    "水银",
    "硝基苯",
    "苯酚",
    "SiO2",
    "固体",
    "液态",
)


def _extract_thermochem_species_phases(
    eq_str: str,
) -> tuple[Counter[tuple[str, str]], Counter[tuple[str, str]], int] | None:
    """Parse thermochemical equation into species-bound phase Counters (canon, phase) for LHS and RHS."""
    t = _unwrap_text_commands_for_chem(str(eq_str or "").strip().replace("$", ""))
    t = re.sub(r"\\(?:d|t)?frac\{(\d+)\}\{(\d+)\}", r"\1/\2", t)
    m_arr = re.search(
        r"(\s*(?:⇌|→|\\xrightleftharpoons(?:\[[^\]]*\])?\{[^{}]*\}|\\rightleftharpoons|\\xrightarrow(?:\[[^\]]*\])?\{[^{}]*\}|\\xlongequal(?:\[[^\]]*\])?\{[^{}]*\}|\\longrightarrow|\\rightarrow|==|=)\s*)",
        t,
    )
    if not m_arr:
        return None
    lhs_raw = t[: m_arr.start()].strip()
    rhs_raw = t[m_arr.end() :].strip()
    if not lhs_raw or not rhs_raw:
        return None

    def _side_phases(side: str) -> tuple[Counter[tuple[str, str]], int] | None:
        counts: Counter[tuple[str, str]] = Counter()
        total_terms = 0
        for chunk in re.split(r"\s+\+\s+|(?<=[A-Za-z0-9\)\]])\+(?=[A-Z0-9\(])", side):
            c = chunk.strip()
            if not c:
                return None
            total_terms += 1
            m_coef = re.match(r"^(\d+/\d+|\d+(?:\.\d+)?)\s*(.+)$", c)
            body = m_coef.group(2).strip() if m_coef else c
            m_ph = re.search(r"\((s|l|g|aq)\)\s*$", body)
            if not m_ph:
                return None
            phase = m_ph.group(1)
            sp_body = body[: m_ph.start()].strip()
            sp_p = parse_species(sp_body)
            canon = sp_p[1] if sp_p is not None else _strip_latex_chem(sp_body)
            counts[(canon, phase)] += 1
        return counts, total_terms

    lp = _side_phases(lhs_raw)
    rp = _side_phases(rhs_raw)
    if lp is None or rp is None:
        return None
    return lp[0], rp[0], lp[1] + rp[1]


def _strip_chem_states(s: str) -> tuple[str, list[str]]:
    """Extract & strip thermochemical phase tags (s)/(l)/(g)/(aq) from an equation."""
    tags = re.findall(r"\((s|l|g|aq)\)", s)
    cleaned = re.sub(r"\((?:s|l|g|aq)\)", "", s)
    return cleaned, tags


def _scale_thermochem_equation(eq_str: str) -> tuple[str, int] | None:
    """Scale fractional/decimal coefficients in a thermochemical equation to coprime/LCM integers."""
    t = re.sub(r"\\(?:d|t)?frac\{(\d+)\}\{(\d+)\}", r"\1/\2", str(eq_str or "").strip())
    m_arr = re.search(
        r"(\s*(?:⇌|→|\\xrightleftharpoons(?:\[[^\]]*\])?\{[^{}]*\}|\\rightleftharpoons|\\xrightarrow(?:\[[^\]]*\])?\{[^{}]*\}|\\xlongequal(?:\[[^\]]*\])?\{[^{}]*\}|\\longrightarrow|\\rightarrow|==|=)\s*)",
        t,
    )
    if not m_arr:
        return None
    arrow = m_arr.group(1)
    lhs_raw = t[: m_arr.start()].strip()
    rhs_raw = t[m_arr.end() :].strip()
    if not lhs_raw or not rhs_raw:
        return None

    def _parse_terms(side: str) -> list[tuple[Fraction, str]] | None:
        out: list[tuple[Fraction, str]] = []
        for chunk in re.split(r"\s+\+\s+|(?<=[A-Za-z0-9\)\]])\+(?=[A-Z0-9\(])", side):
            c = chunk.strip()
            if not c:
                return None
            m_coef = re.match(r"^(\d+/\d+|\d+(?:\.\d+)?)\s*([A-Za-z\(\[].*)$", c)
            if m_coef:
                try:
                    fr = Fraction(m_coef.group(1))
                except (ValueError, ZeroDivisionError):
                    return None
                if fr <= 0:
                    return None
                out.append((fr, m_coef.group(2).strip()))
            else:
                out.append((Fraction(1), c))
        return out

    lhs_terms = _parse_terms(lhs_raw)
    rhs_terms = _parse_terms(rhs_raw)
    if lhs_terms is None or rhs_terms is None:
        return None
    lcm_den = 1
    for fr, _ in lhs_terms + rhs_terms:
        lcm_den = math.lcm(lcm_den, fr.denominator)

    def _fmt(terms: list[tuple[Fraction, str]]) -> str:
        parts = []
        for fr, sp_s in terms:
            c_int = int(fr * lcm_den)
            parts.append(f"{'' if c_int == 1 else c_int}{sp_s}")
        return " + ".join(parts)

    return f"{_fmt(lhs_terms)}{arrow}{_fmt(rhs_terms)}", lcm_den


def _infer_hchem_misconception(
    checker: str,
    expected: str,
    answer: str,
    question: str = "",
    problem_context: dict[str, Any] | None = None,
    fallback: str = "hc_atom_not_balanced",
) -> str:
    """Deterministically infer specific hc_* misconception from (checker, question, expected, answer, context)."""
    if problem_context and problem_context.get("misconception_code"):
        return str(problem_context["misconception_code"])
    q = str(question or "")
    e = str(expected or "")
    a = str(answer or "")
    qa = q + " " + a + " " + e

    if checker == "check_atom_balance":
        if "Na2O2" in qa or ("Fe" in qa and "Fe2O3" in qa and "Fe3O4" in qa):
            return "hc_na2o2_fe_al_stoich"
        if any(k in qa for k in ("Al(OH)3", "AlO2", "[Al(OH)4]", "偏铝酸", "四羟基合铝")):
            return "hc_al_amphoteric_curve_err"
        if any(k in qa for k in ("喷泉", "NO2", "4NO2+O2", "3NO2+H2O")):
            return "hc_fountain_no2_vol_err"
        if any(k in qa for k in ("氯水", "HClO", "漂白粉", "Ca(ClO)2")):
            return "hc_cl2_water_bleach_err"
        if any(k in qa for k in ("HNO3", "浓硝酸", "稀硝酸", "浓硫酸", "SO2", "NO", "NO2")):
            return "hc_n_s_cl_redox_prod"
        if any(k in qa for k in ("SiO2", "氢氟酸", "HF", "Na2SiO3")):
            return "hc_sio2_acid_reaction_err"
        if any(k in qa for k in ("Na2CO3", "NaHCO3", "逐滴", "互滴")):
            return "hc_na2co3_nahco3_drop_err"
    elif checker == "check_charge_balance":
        if any(k in qa for k in ("共存", "不能大量共存", "隐藏")):
            return "hc_ion_coexist_hidden_err"
        if any(k in qa for k in ("检验", "BaCl2", "AgNO3", "干扰")):
            return "hc_ion_test_order_interfere"
        if any(k in qa for k in ("KSCN", "Fe2+", "Fe3+", "Fe^2+", "Fe^3+", "铁氰化钾")):
            return "hc_fe2_fe3_test_mix"
        if any(k in qa for k in ("水解", "⇌")) and ("=" in a or "↑" in a or "↓" in a):
            return "hc_hydrolysis_eq_arrow_err"
        if any(k in qa for k in ("离子浓度", "大小顺序", "由大到小")):
            return "hc_hydrolysis_ion_order"
        if any(k in qa for k in ("物料守恒", "质子守恒", "电荷守恒")):
            return "hc_material_proton_bal_err"
    elif checker == "check_ionic_splitting":
        if any(k in qa for k in ("导电", "自身电离", "非电解质", "BaSO4")):
            return "hc_electrolyte_self_ion"
        if any(k in qa for k in ("过量", "少量", "酸式盐", "NH4HSO4", "NaHCO3", "Ca(OH)2")):
            return "hc_acid_salt_ratio_err"
    elif checker == "check_redox_electrons":
        if any(k in qa for k in ("H+", "OH-", "H2O", "酸性", "碱性", "介质")):
            return "hc_redox_medium_pad_err"
        if any(k in qa for k in ("氧化剂", "还原剂", "氧化产物", "还原产物")):
            return "hc_oxidant_reductant_swap"
        if any(k in qa for k in ("化合价", "FeS2", "CrO5", "Na2O2", "K2FeO4")):
            return "hc_ox_state_assign_err"
        if any(k in qa for k in ("歧化", "Cl2+2NaOH", "3NO2+H2O", "2Na2O2")):
            return "hc_disprop_e_count_err"
        if any(k in qa for k in ("SO2", "品红", "KMnO4", "溴水", "漂白")):
            return "hc_so2_bleach_vs_redox"
    elif checker == "check_stp_224_trap":
        if any(k in qa for k in ("标况", "标准状况")) and any(
            k in qa for k in _STP_NONGAS_KEYWORDS
        ):
            return "hc_stp_224_non_gas"
        if any(k in qa for k in ("常温", "25", "非标况", "101kPa")) and "22.4" in qa:
            return "hc_avogadro_tp_cond_miss"
        if any(k in qa for k in ("摩尔质量", "相对分子质量", "g/mol")):
            return "hc_molar_mass_na_unit"
        if any(
            k in qa for k in ("NA", "N_A", "阿伏伽德罗", "微粒", "极性键", "共价键", "阴阳离子")
        ):
            return "hc_mole_micro_scope_err"
    elif checker == "check_limiting_reagent":
        if any(k in qa for k in ("热重", "失重", "结晶水", "TG", "残留固体")):
            return "hc_tga_mass_loss_err"
    elif checker == "check_equilibrium_k":
        if any(k in qa for k in ("催化剂", "正反应速率", "逆反应速率")):
            return "hc_catalyst_shift_yield_err"
        if any(k in qa for k in ("标志", "不变", "温度", "只与温度有关")):
            return "hc_eq_flag_const_var_err"
    elif checker == "check_lechatelier_shift":
        if any(k in qa for k in ("催化剂",)):
            return "hc_catalyst_shift_yield_err"
        if any(k in qa for k in ("惰性气体", "恒容", "Ar", "He", "N2")):
            return "hc_rate_inert_gas_err"
    elif checker == "check_ph_mixing":
        if any(k in qa for k in ("稀释", "加水", "10^")) and any(
            k in qa for k in ("7", "弱酸", "弱碱", "Ka")
        ):
            return (
                "hc_weak_elec_dilute_ka"
                if any(k in qa for k in ("Ka", "弱酸", "弱碱", "CH3COOH", "NH3·H2O"))
                else "hc_ph_dilute_cross_7"
            )
        if any(k in qa for k in ("100", "Kw", "中性")):
            return "hc_kw_temp_neutral_ph7"
        if any(k in qa for k in ("pKa", "lg", "分布系数", "交叉点")):
            return "hc_delta_ph_pka_read_err"
        if any(k in qa for k in ("水的电离", "抑制", "促进")):
            return "hc_water_ion_suppress_err"
        if any(k in qa for k in ("Kh", "水解常数")):
            return "hc_kh_ka_relation_err"
    elif checker == "check_electrochem_poles":
        if any(k in qa for k in ("活性电极", "Cu阳极", "Fe阳极", "Ag阳极")):
            return "hc_active_anode_discharge_err"
        if any(k in qa for k in ("溶液中", "通过溶液", "电子进入溶液", "电子通过盐桥")):
            return "hc_electron_in_solution_err"
        if any(k in qa for k in ("交换膜", "阳离子膜", "阴离子膜", "迁移")):
            return "hc_ion_membrane_migrate_err"
        if any(k in qa for k in ("盐桥",)):
            return "hc_salt_bridge_dir_err"
        if any(k in qa for k in ("燃料电池", "熔融", "碱性", "酸性")):
            return "hc_fuel_cell_medium_err"
        if any(k in qa for k in ("充电", "二次电池", "正极接", "负极接")):
            return "hc_recharge_pole_connect_err"
        if any(k in qa for k in ("吸氧腐蚀", "析氢腐蚀", "牺牲阳极", "外加电流")):
            return "hc_metal_corrode_cathode"
    elif checker == "check_organic_valence":
        if any(k in qa for k in ("CH2Cl2", "正四面体", "平面正方形")):
            return "hc_ch4_planar_isomer_err"
        if any(k in qa for k in ("共面", "共线", "最多")):
            return "hc_organic_coplanar_err"
        if any(k in qa for k in ("键角", "杂化")):
            return "hc_hybrid_bond_angle_err"
        if any(k in qa for k in ("σ键", "π键", "sigma", "pi")):
            return "hc_sigma_pi_count_err"
        if any(k in qa for k in ("电子式", "共价键", "离子键")):
            return "hc_lewis_bond_type_err"
    elif checker == "check_molarity_solution":
        if any(k in qa for k in ("容量瓶", "定容", "俯视", "仰视", "偏高", "偏低", "洗涤")):
            return "hc_volumetric_flask_err"
    elif checker == "check_thermochem_hess":
        if any(k in qa for k in ("键能", "断键", "成键")):
            return "hc_bond_energy_sign_swap"
        if any(k in qa for k in ("聚集状态", "(s)", "(l)", "(g)", "热化学方程式")):
            return "hc_thermochem_state_coef"
        if any(k in qa for k in ("铝热", "条件", "点燃", "吸热", "放热")):
            return "hc_endo_exo_cond_mix"
        if any(k in qa for k in ("中和热", "57.3")):
            return "hc_neutralization_heat_err"
        if any(k in qa for k in ("ΔG", "吉布斯", "自发")):
            return "hc_gibbs_spont_temp_err"
    elif checker == "check_ice_table_kp":
        if any(k in qa for k in ("过量", "转化率")):
            return "hc_limiting_reagent_miss"
    elif checker == "check_three_conservations":
        if any(k in qa for k in ("大小顺序", "由大到小", ">")):
            return "hc_hydrolysis_ion_order"
    elif checker == "check_ksp_precipitation":
        if any(k in qa for k in ("调pH", "调节pH", "pH范围", "pH窗口", "化工流程", "除杂")):
            return "hc_flow_ph_window_err"
        if any(k in qa for k in ("分步沉淀", "先后顺序", "10^-5")):
            return "hc_ksp_step_precip_err"
    elif checker == "check_electron_config":
        if any(k in qa for k in ("未成对电子",)):
            return "hc_unpaired_e_count_err"
        if any(k in qa for k in ("Fe2+", "Fe3+", "Cu2+", "Mn2+", "Ti2+", "离子", "4s")):
            return "hc_ion_lose_4s_first_err"
        if any(k in qa for k in ("同位素", "核素", "同素异形体")):
            return "hc_isotope_nuclide_mix"
        if any(k in qa for k in ("质量数", "中子数", "质子数")):
            return "hc_nuclide_mass_num_err"
    elif checker == "check_periodic_property":
        if any(k in qa for k in ("半径",)):
            return "hc_periodic_radius_trend"
        if any(k in qa for k in ("电负性", "极性", "化合价")):
            return "hc_electroneg_polarity_err"
        if any(k in qa for k in ("酸性", "非金属性", "最高价")):
            return "hc_nonmetal_acidity_err"
    elif checker == "check_vsepr_hybrid":
        if any(k in qa for k in ("电子对互斥模型", "空间构型", "三角锥", "V形", "四面体")) and any(
            k in qa for k in ("模型", "构型")
        ):
            return "hc_vsepr_model_vs_shape"
        if any(k in qa for k in ("键角",)):
            return "hc_hybrid_bond_angle_err"
        if any(k in qa for k in ("σ", "π", "sigma", "pi")):
            return "hc_sigma_pi_count_err"
        if any(k in qa for k in ("配位数", "配体", "配合物")):
            return "hc_complex_coord_num_err"
        if any(k in qa for k in ("分子内氢键", "邻羟基", "对羟基")):
            return "hc_intramol_hbond_bp_err"
        if any(k in qa for k in ("氢键", "热稳定性", "沸点")):
            return "hc_hbond_stability_mix"
        if any(k in qa for k in ("配位键", "电子式", "共价键", "离子键")):
            return "hc_lewis_bond_type_err"
    elif checker == "check_crystal_unit_cell":
        if any(k in qa for k in ("密度", "pm", "10^-30", "10^-21", "g/cm", "g·cm")):
            return "hc_cell_density_unit_pm"
        if any(k in qa for k in ("分数坐标", "投影")):
            return "hc_frac_coord_proj_err"
        if any(k in qa for k in ("晶体类型", "熔点", "共价晶体", "离子晶体", "分子晶体")):
            return "hc_crystal_type_mp_err"
    elif checker == "check_organic_stoich_isomer":
        if any(k in qa for k in ("手性", "顺反")):
            return "hc_chiral_cis_trans_err"
        if any(k in qa for k in ("核磁共振", "NMR", "等效氢")):
            return "hc_nmr_equiv_h_err"
        if any(k in qa for k in ("加成", "取代")):
            return "hc_add_vs_sub_mech_err"
        if any(k in qa for k in ("消去", "NaOH醇", "卤代烃")):
            return "hc_haloalkane_sub_elim_swap"
        if any(k in qa for k in ("催化氧化", "α-H", "叔醇")):
            return "hc_alcohol_ox_alpha_h_err"
        if any(k in qa for k in ("酯化", "18O", "断键")):
            return "hc_ethanol_ester_bond_err"
        if any(k in qa for k in ("苯酚钠", "CO2", "NaHCO3")):
            return "hc_phenol_co2_product_err"
        if any(k in qa for k in ("HCHO", "甲醛", "银镜", "Cu(OH)2")):
            return "hc_hcho_silver_ratio_err"
        if any(k in qa for k in ("酚酯", "NaOH")) and "水解" in qa:
            return "hc_func_group_hydrolysis"
        if any(k in qa for k in ("酰胺", "肽键")):
            return "hc_amide_hydrolysis_medium"
        if any(k in qa for k in ("干扰", "双键", "醛基")):
            return "hc_organic_func_interfere"
        if any(k in qa for k in ("保护", "-NH2", "-OH")):
            return "hc_protect_group_omit_err"
        if any(k in qa for k in ("单体", "加聚", "缩聚")):
            return "hc_polymer_monomer_rev_err"
        if any(k in qa for k in ("蔗糖", "淀粉", "中和", "碱")):
            return "hc_sugar_hydrolysis_no_base"
        if any(k in qa for k in ("淀粉", "纤维素", "同分异构体")):
            return "hc_sugar_polymer_isomer_err"
        if any(k in qa for k in ("原子利用率", "产率")):
            return "hc_atom_economy_yield_mix"
    elif checker == "check_titration_quantitative":
        if any(k in qa for k in ("指示剂", "酚酞", "甲基橙", "终点颜色")):
            return "hc_titration_indicator_err"
    elif checker == "check_experiment_process_logic":
        if "粗盐" not in qa and any(
            k in qa for k in ("调pH", "调节pH", "pH范围", "pH窗口", "除杂调pH", "控制pH")
        ):
            return "hc_flow_ph_window_err"
        if any(k in qa for k in ("浸出率", "粉碎", "温度")):
            return "hc_flow_leach_rate_err"
        if any(k in qa for k in ("洗涤", "乙醇洗", "冰水")):
            return "hc_flow_crystal_wash_err"
        if any(k in qa for k in ("除杂", "干燥", "顺序")):
            return "hc_exp_gas_purify_order"
        if any(k in qa for k in ("气密性",)):
            return "hc_airtight_check_err"
        if any(k in qa for k in ("萃取", "分液", "蒸馏")):
            return "hc_extract_distill_op_err"
        if any(k in qa for k in ("Fe(OH)2", "煮沸", "植物油")):
            return "hc_feoh2_prep_ox_err"
        if any(k in qa for k in ("粗盐", "BaCl2", "Na2CO3")):
            return "hc_brine_purify_order_err"
        if any(k in qa for k in ("无水", "HCl气流", "蒸干", "灼烧")):
            return "hc_anhydrous_hydrolysis_err"
        if any(k in qa for k in ("选择性", "竞争反应")):
            return "hc_competing_selectivity_err"
    elif checker == "check_substance_classification":
        if any(
            k in qa
            for k in ("氧化物", "两性", "碱性", "酸性", "不成盐", "过氧化物", "Al2O3", "Mn2O7")
        ):
            return "hc_oxide_class_cross_err"
        if any(k in qa for k in ("纯净物", "混合物", "同素异形体", "CuSO4·5H2O", "聚乙烯")):
            return "hc_pure_mixture_allotrope_err"
        if any(k in qa for k in ("胶体", "丁达尔", "半透膜", "1~100", "1-100")):
            return "hc_colloid_essence_err"
        if any(k in qa for k in ("煤", "石油", "干馏", "分馏", "裂化", "裂解")):
            return "hc_coal_oil_phys_chem_err"
        if any(k in qa for k in ("同位素", "核素")):
            return "hc_isotope_nuclide_mix"
    elif checker == "check_reaction_rate":
        if any(k in qa for k in ("惰性气体", "恒容", "恒压")):
            return "hc_rate_inert_gas_err"
        if any(k in qa for k in ("活化能", "决速步", "基元反应")):
            return "hc_activation_rds_err"
    return fallback


def _run_hchem_common_or_fail(
    checker: str,
    exp_s: str,
    ans_s: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
    allow_equation: bool = True,
    allow_percent_equiv: bool = False,
) -> StemVerifyResult:
    """Shared authentic equivalence check + contextual misconception inference for specialized h_chem checkers."""
    primary = _CHECKER_TO_PRIMARY_CODE.get(checker, "hc_atom_not_balanced")
    if allow_equation and (
        _is_unlabeled_chem_equation(exp_s) or _is_unlabeled_chem_equation(ans_s)
    ):
        eq_res = verify_chemical_equation(
            ans_s,
            exp_s,
            subject_id=subject_id or "h_chem",
            require_conditions=bool((problem_context or {}).get("require_conditions", False)),
            require_reversible=(problem_context or {}).get("require_reversible"),
            forbid_gas_precip=bool((problem_context or {}).get("forbid_gas_precip", False)),
            zh=zh,
        )
        if eq_res.passed:
            return eq_res
        if eq_res.misconception_code:
            return eq_res

    q_cmp = _hchem_compare_quantity(
        exp_s,
        ans_s,
        checker=checker,
        question=question,
        problem_context=problem_context,
        allow_percent_equiv=allow_percent_equiv,
    )
    if q_cmp is True:
        return _sv_ok("化学定量/符号推导结果与参考答案等价。", exp_s, ans_s)
    # Invalid arithmetic cannot gain credit through literal identity. Keep
    # chemical species and non-mathematical conclusions in their own grammar.
    if (
        q_cmp is None
        and checker != "check_equilibrium_k"
        and _check_positive_species_or_text(exp_s, ans_s)
    ):
        return _sv_ok("化学表达精确匹配。", exp_s, ans_s)

    code = _infer_hchem_misconception(checker, exp_s, ans_s, question, problem_context, primary)
    return _sv_fail(
        code,
        details=f"作答与参考答案不一致（期望 {exp_s}，实际 {ans_s}）。",
        expected_answer=exp_s,
        zh=zh,
    )


def check_atom_balance(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    if parse_chemical_equation(exp_s) is not None or parse_chemical_equation(ans_s) is not None:
        return verify_chemical_equation(ans_s, exp_s, subject_id=subject_id or "h_chem", zh=zh)
    return _run_hchem_common_or_fail(
        "check_atom_balance",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
    )


def check_charge_balance(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    if parse_chemical_equation(exp_s) is not None or parse_chemical_equation(ans_s) is not None:
        return verify_chemical_equation(
            ans_s,
            exp_s,
            subject_id=subject_id or "h_chem",
            require_reversible=(problem_context or {}).get("require_reversible"),
            forbid_gas_precip=bool((problem_context or {}).get("forbid_gas_precip", False)),
            zh=zh,
        )
    e_chain, a_chain = _canonicalize_inequality_chain(exp_s), _canonicalize_inequality_chain(ans_s)
    if e_chain is not None and a_chain is not None:
        if [_hchem_norm_text(x) for x in e_chain] == [_hchem_norm_text(x) for x in a_chain]:
            return _sv_ok("溶液中离子浓度大小顺序正确。", exp_s, ans_s)
        return _sv_fail(
            "hc_hydrolysis_ion_order",
            details="离子浓度排序与电解质电离/水解规律不符。",
            expected_answer=exp_s,
            zh=zh,
        )
    return _run_hchem_common_or_fail(
        "check_charge_balance",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
    )


def check_ionic_splitting(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    if parse_chemical_equation(exp_s) is not None or parse_chemical_equation(ans_s) is not None:
        return verify_chemical_equation(ans_s, exp_s, subject_id=subject_id or "h_chem", zh=zh)
    return _run_hchem_common_or_fail(
        "check_ionic_splitting",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
    )


def check_redox_electrons(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    if parse_chemical_equation(exp_s) is not None or parse_chemical_equation(ans_s) is not None:
        res = verify_chemical_equation(ans_s, exp_s, subject_id=subject_id or "h_chem", zh=zh)
        if not res.passed and res.misconception_code == "hc_charge_not_balanced":
            return _sv_fail(
                "hc_redox_e_not_balanced",
                details=str((res.details or {}).get("message") or "得失电子不守恒。"),
                expected_answer=exp_s,
                zh=zh,
            )
        return res
    return _run_hchem_common_or_fail(
        "check_redox_electrons",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
    )


def check_stp_224_trap(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    res = _run_hchem_common_or_fail(
        "check_stp_224_trap",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
    )
    if res.passed:
        return res
    qa = f"{question} {exp_s} {ans_s}"
    if any(k in qa for k in ("标况", "标准状况")) and any(k in qa for k in _STP_NONGAS_KEYWORDS):
        if (
            _parse_chem_decimal(ans_s) is not None
            or re.search(r"\bN_?A\b", ans_s)
            or "mol" in ans_s.lower()
        ):
            return _sv_fail(
                "hc_stp_224_non_gas",
                details="22.4 L/mol 仅适用于标准状况下的气体，不能直接用于液体/固体。",
                expected_answer=exp_s,
                zh=zh,
            )
    return res


def check_limiting_reagent(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    res = _run_hchem_common_or_fail(
        "check_limiting_reagent",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_percent_equiv=True,
    )
    if not res.passed and problem_context:
        excess_val = problem_context.get("excess_reagent_value")
        if (
            excess_val is not None
            and _compare_decimal_tracks(str(excess_val), ans_s, "linear_rel") is True
        ):
            return _sv_fail(
                "hc_limiting_reagent_miss",
                details="按过量反应物进行计算（未先判断限量试剂）。",
                expected_answer=exp_s,
                zh=zh,
            )
    return res


def check_equilibrium_k(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    # Strip outer $ before stripping leading "K=" / "K_c=" for algebraic K expressions
    e_raw = exp_s.strip("$").strip()
    a_raw = ans_s.strip("$").strip()
    e_body = re.sub(r"^K(?:_?\{?[cep]\}?)?\s*=\s*", "", e_raw, flags=re.IGNORECASE)
    a_body = re.sub(r"^K(?:_?\{?[cep]\}?)?\s*=\s*", "", a_raw, flags=re.IGNORECASE)
    # Numeric quantities must retain their units even when multiplied by zero.
    if (
        (_chem_quantity_parts(e_body)[1] is not None or _chem_quantity_parts(a_body)[1] is not None)
        and _parse_chem_decimal(e_body) is not None
        and _parse_chem_decimal(a_body) is not None
    ):
        return _run_hchem_common_or_fail(
            "check_equilibrium_k",
            e_body,
            a_body,
            question=question,
            subject_id=subject_id,
            zh=zh,
            problem_context=problem_context,
            allow_equation=False,
        )
    se = _chem_ast_to_sympy(e_body)
    sa = _chem_ast_to_sympy(a_body)
    if se is not None and sa is not None:
        try:
            if _simplify_checked(se - sa) == 0:
                return _sv_ok("化学平衡常数表达式/数值等价。", exp_s, ans_s)
            e_syms = {str(sym) for sym in se.free_symbols}
            a_syms = {str(sym) for sym in sa.free_symbols}
            extra_solids = a_syms - e_syms
            if any(
                s in extra_solids
                for s in (
                    "c_C",
                    "c_CaCO3",
                    "c_Fe",
                    "c_Fe3O4",
                    "c_Fe2O3",
                    "c_H2O",
                    "c_Cu",
                    "c_Ag",
                    "c_S",
                )
            ):
                return _sv_fail(
                    "hc_eq_solid_in_k_expr",
                    details="平衡常数表达式中不能写入纯固体或纯液体的浓度项。",
                    expected_answer=exp_s,
                    zh=zh,
                )
            if _simplify_checked(se * sa - 1) == 0:
                return _sv_fail(
                    "hc_eq_flag_const_var_err",
                    details="平衡常数表达式分子分母（生成物与反应物）倒置。",
                    expected_answer=exp_s,
                    zh=zh,
                )
        except Exception:
            pass
    return _run_hchem_common_or_fail(
        "check_equilibrium_k",
        e_body,
        a_body,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
    )


def check_lechatelier_shift(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    _canon = {
        "正向移动": "正",
        "向右移动": "正",
        "向右": "正",
        "正移": "正",
        "右移": "正",
        "逆向移动": "逆",
        "向左移动": "逆",
        "向左": "逆",
        "逆移": "逆",
        "左移": "逆",
        "不移动": "不",
        "平衡不移动": "不",
        "不变": "不",
    }
    ce, ca = _canon.get(_hchem_norm_text(exp_s)), _canon.get(_hchem_norm_text(ans_s))
    if ce and ca:
        if ce == ca:
            return _sv_ok("平衡移动方向判断正确。", exp_s, ans_s)
        code = _infer_hchem_misconception(
            "check_lechatelier_shift",
            exp_s,
            ans_s,
            question,
            problem_context,
            "hc_lechatelier_temp_dir",
        )
        return _sv_fail(
            code,
            details=f"平衡移动方向错误（期望 {exp_s}，实际 {ans_s}）。",
            expected_answer=exp_s,
            zh=zh,
        )
    return _run_hchem_common_or_fail(
        "check_lechatelier_shift",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
    )


def check_ph_mixing(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    track = _infer_numeric_track("check_ph_mixing", question, exp_s, problem_context)
    de = _parse_chem_decimal(exp_s)
    da = _parse_chem_decimal(ans_s)
    if de is not None and da is not None:
        if _compare_decimal_tracks(exp_s, ans_s, track) is True:
            return _sv_ok("pH / 酸碱混合定量结果匹配。", exp_s, ans_s)
        if track == "log":
            if ("酸" in question and "稀释" in question and de < 7 and da >= 7) or (
                "碱" in question and "稀释" in question and de > 7 and da <= 7
            ):
                return _sv_fail(
                    "hc_ph_dilute_cross_7",
                    details="无限稀释酸/碱溶液时需考虑水的电离，25℃下 pH 不会越过 7。",
                    expected_answer=exp_s,
                    zh=zh,
                )
            if "中性" in question and da == Decimal(7) and de != Decimal(7):
                return _sv_fail(
                    "hc_kw_temp_neutral_ph7",
                    details="非 25℃ 时水的 Kw 改变，中性溶液 pH = -lg√Kw ≠ 7。",
                    expected_answer=exp_s,
                    zh=zh,
                )
        code = _infer_hchem_misconception(
            "check_ph_mixing", exp_s, ans_s, question, problem_context, "hc_ph_mix_no_neutralize"
        )
        return _sv_fail(
            code,
            details=f"pH 或酸碱计算误差超出容差（期望 {exp_s}，实际 {ans_s}）。",
            expected_answer=exp_s,
            zh=zh,
        )
    return _run_hchem_common_or_fail(
        "check_ph_mixing",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
    )


def check_electrochem_poles(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    if parse_chemical_equation(exp_s) is not None or parse_chemical_equation(ans_s) is not None:
        eq_res = verify_chemical_equation(ans_s, exp_s, subject_id=subject_id or "h_chem", zh=zh)
        if eq_res.passed:
            return eq_res
        if (
            any(k in question for k in ("碱性", "KOH", "NaOH", "碳酸盐", "熔融"))
            and ("H^1+" in ans_s or "H+" in ans_s)
            and "H+" not in exp_s
        ):
            return _sv_fail(
                "hc_fuel_cell_medium_err",
                details="电极反应式介质离子（H⁺/OH⁻）与电解质环境不匹配。",
                expected_answer=exp_s,
                zh=zh,
            )
        return eq_res
    # Strict pole polarity guard: 正极!=阳极, 负极!=阴极
    pole_swap_pairs = {("正极", "负极"), ("阴极", "阳极"), ("正极", "阳极"), ("负极", "阴极")}
    ne, na = _hchem_norm_text(exp_s), _hchem_norm_text(ans_s)
    if (ne, na) in pole_swap_pairs or (na, ne) in pole_swap_pairs:
        return _sv_fail(
            "hc_electrochem_pole_swap",
            details=f"电极极性判断混淆（期望 {exp_s}，实际 {ans_s}）。",
            expected_answer=exp_s,
            zh=zh,
        )
    return _run_hchem_common_or_fail(
        "check_electrochem_poles",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
    )


def check_organic_valence(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    ep, ap = parse_species(exp_s), parse_species(ans_s)
    if ep is not None and ap is not None and ep[0] == 1 and ap[0] == 1:
        if ep[2] == ap[2] and ep[3] == ap[3]:
            return _sv_ok("有机分子式原子组成正确。", exp_s, ans_s)
        return _sv_fail(
            "hc_organic_valence_over",
            details=f"分子式组成或碳四价成键数错误（期望 {exp_s}，实际 {ans_s}）。",
            expected_answer=exp_s,
            zh=zh,
        )
    return _run_hchem_common_or_fail(
        "check_organic_valence",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
    )


def check_molarity_solution(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    ne, na = _hchem_norm_text(exp_s), _hchem_norm_text(ans_s)
    _dir_canon = {
        "偏高": "偏高",
        "偏大": "偏高",
        "偏低": "偏低",
        "偏小": "偏低",
        "无影响": "无影响",
        "不变": "无影响",
    }
    if ne in _dir_canon and na in _dir_canon:
        if _dir_canon[ne] == _dir_canon[na]:
            return _sv_ok("溶液配制误差方向判断正确。", exp_s, ans_s)
        return _sv_fail(
            "hc_volumetric_flask_err",
            details=f"溶液浓度误差方向错误（期望 {exp_s}，实际 {ans_s}）。",
            expected_answer=exp_s,
            zh=zh,
        )
    return _run_hchem_common_or_fail(
        "check_molarity_solution",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
        allow_percent_equiv=True,
    )


def check_thermochem_hess(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    sp_e = _split_thermochem_equation(exp_s)
    sp_a = _split_thermochem_equation(ans_s)
    if sp_e is None and sp_a is None:
        _, e_tags_only = _strip_chem_states(exp_s)
        _arr_toks = (
            "=",
            "→",
            "⇌",
            r"\rightarrow",
            r"\longrightarrow",
            r"\xrightarrow",
            r"\xlongequal",
            r"\rightleftharpoons",
        )
        if (
            e_tags_only
            and any(tok in exp_s for tok in _arr_toks)
            and any(tok in ans_s for tok in _arr_toks)
        ):
            sp_e = (exp_s, "")
            sp_a = (ans_s, "")
    if sp_e is not None and sp_a is not None:
        e_phases = _extract_thermochem_species_phases(sp_e[0])
        a_phases = _extract_thermochem_species_phases(sp_a[0])
        e_eq_clean, e_tags = _strip_chem_states(sp_e[0])
        a_eq_clean, a_tags = _strip_chem_states(sp_a[0])
        if e_tags and not a_tags:
            return _sv_fail(
                "hc_thermochem_state_coef",
                details="热化学方程式必须标明各物质的聚集状态 (s)/(l)/(g)/(aq)。",
                expected_answer=exp_s,
                zh=zh,
            )
        if e_phases is not None:
            if a_phases is None or e_phases[0] != a_phases[0] or e_phases[1] != a_phases[1]:
                return _sv_fail(
                    "hc_thermochem_state_coef",
                    details="热化学方程式中物质聚集状态标签不一致。",
                    expected_answer=exp_s,
                    zh=zh,
                )
        elif sorted(e_tags) != sorted(a_tags):
            return _sv_fail(
                "hc_thermochem_state_coef",
                details="热化学方程式中物质聚集状态标签不一致。",
                expected_answer=exp_s,
                zh=zh,
            )
        e_scaled_pair = _scale_thermochem_equation(e_eq_clean)
        a_scaled_pair = _scale_thermochem_equation(a_eq_clean)
        e_eq_use, e_lcm = e_scaled_pair if e_scaled_pair is not None else (e_eq_clean, 1)
        a_eq_use, a_lcm = a_scaled_pair if a_scaled_pair is not None else (a_eq_clean, 1)
        eq_res = verify_chemical_equation(
            a_eq_use, e_eq_use, subject_id=subject_id or "h_chem", zh=zh
        )
        if not eq_res.passed:
            return _sv_fail(
                "hc_thermochem_state_coef",
                details=str((eq_res.details or {}).get("message") or "热化学方程式计量数未配平。"),
                expected_answer=exp_s,
                zh=zh,
            )
        if not sp_e[1] and not sp_a[1]:
            return _sv_ok("热化学方程式状态与计量数均正确。", exp_s, ans_s)
        exp_dh = _parse_chem_decimal(sp_e[1])
        ans_dh = _parse_chem_decimal(sp_a[1])
        if exp_dh is not None and ans_dh is not None:
            sc_exp = exp_dh * Decimal(e_lcm)
            sc_ans = ans_dh * Decimal(a_lcm)
            if sc_exp == -sc_ans and sc_exp != 0:
                return _sv_fail(
                    "hc_hess_law_rev_sign",
                    details="热化学反应焓变 ΔH 正负号反转。",
                    expected_answer=exp_s,
                    zh=zh,
                )
            if sc_exp == 0:
                if sc_ans == 0:
                    return _sv_ok("热化学方程式状态、计量数与 ΔH 均正确。", exp_s, ans_s)
            elif abs(sc_exp - sc_ans) / abs(sc_exp) <= Decimal("0.015"):
                return _sv_ok("热化学方程式状态、计量数与 ΔH 均正确。", exp_s, ans_s)
            return _sv_fail(
                "hc_thermochem_state_coef",
                details="热化学方程式 ΔH 数值与化学计量数不匹配。",
                expected_answer=exp_s,
                zh=zh,
            )

    de = _parse_chem_decimal(exp_s)
    da = _parse_chem_decimal(ans_s)
    if de is not None and da is not None:
        if _compare_decimal_tracks(exp_s, ans_s, "linear_rel") is True:
            return _sv_ok("热化学焓变数值计算正确。", exp_s, ans_s)
        if de == -da and de != 0:
            code = (
                "hc_bond_energy_sign_swap"
                if any(k in question for k in ("键能", "断键", "成键"))
                else "hc_hess_law_rev_sign"
            )
            return _sv_fail(
                code,
                details="焓变 ΔH 正负号错误（放热为负、吸热为正；ΔH=反应物键能和-生成物键能和）。",
                expected_answer=exp_s,
                zh=zh,
            )
    return _run_hchem_common_or_fail(
        "check_thermochem_hess",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
    )


def check_ice_table_kp(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    e_body = re.sub(r"^K_?\{?p\}?\s*=\s*", "", exp_s.strip("$").strip(), flags=re.IGNORECASE)
    a_body = re.sub(r"^K_?\{?p\}?\s*=\s*", "", ans_s.strip("$").strip(), flags=re.IGNORECASE)
    return _run_hchem_common_or_fail(
        "check_ice_table_kp",
        e_body,
        a_body,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
        allow_percent_equiv=True,
    )


def check_three_conservations(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    e_math = exp_s.strip("$").strip()
    a_math = ans_s.strip("$").strip()
    if "=" in e_math and "=" in a_math:
        el, er = e_math.split("=", 1)
        al, ar = a_math.split("=", 1)
        se = _chem_ast_to_sympy(f"({el}) - ({er})")
        sa = _chem_ast_to_sympy(f"({al}) - ({ar})")
        if se is not None and sa is not None:
            try:
                if _simplify_checked(se) == 0 or _simplify_checked(sa) == 0:
                    pass
                else:
                    ratio = _simplify_checked(se / sa)
                    if ratio.is_number and ratio != 0:
                        return _sv_ok(
                            "溶液中三大守恒（电荷/物料/质子守恒）表达式等价。", exp_s, ans_s
                        )
                return _sv_fail(
                    "hc_material_proton_bal_err",
                    details="守恒关系式中粒子浓度系数或种类不正确。",
                    expected_answer=exp_s,
                    zh=zh,
                )
            except Exception:
                pass
    e_chain, a_chain = _canonicalize_inequality_chain(exp_s), _canonicalize_inequality_chain(ans_s)
    if e_chain is not None and a_chain is not None:
        if [_hchem_norm_text(x) for x in e_chain] == [_hchem_norm_text(x) for x in a_chain]:
            return _sv_ok("溶液中微粒浓度大小顺序正确。", exp_s, ans_s)
        return _sv_fail(
            "hc_hydrolysis_ion_order",
            details="离子浓度排序与盐类水解及电离主导地位不符。",
            expected_answer=exp_s,
            zh=zh,
        )
    return _run_hchem_common_or_fail(
        "check_three_conservations",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
    )


def check_ksp_precipitation(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    return _run_hchem_common_or_fail(
        "check_ksp_precipitation",
        str(expected or "").strip(),
        str(answer or "").strip(),
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
    )


def check_electron_config(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    ec_e = _parse_electron_config_map(exp_s)
    ec_a = _parse_electron_config_map(ans_s)
    if ec_e is not None and ec_a is not None:
        if ec_e == ec_a:
            return _sv_ok("核外电子排布式等价（含简写原子实展开）。", exp_s, ans_s)
        # Check Cr/Cu Hund exception (4s2 3d4 or 4s2 3d9)
        if (
            ec_e.get("4s") == 1
            and ec_e.get("3d") in (5, 10)
            and ec_a.get("4s") == 2
            and ec_a.get("3d") in (4, 9)
        ):
            return _sv_fail(
                "hc_cr_cu_hund_exception",
                details="Cr/Cu 原子受洪特规则特例影响，应为半充满 3d⁵4s¹ 或全充满 3d¹⁰4s¹。",
                expected_answer=exp_s,
                zh=zh,
            )
        # Check transition metal ion losing 3d before 4s
        if ec_e.get("4s", 0) == 0 and ec_a.get("4s", 0) > 0:
            return _sv_fail(
                "hc_ion_lose_4s_first_err",
                details="过渡金属阳离子形成时应先失去最外层 4s 电子，再失去 3d 电子。",
                expected_answer=exp_s,
                zh=zh,
            )
        return _sv_fail(
            "hc_cr_cu_hund_exception",
            details="电子排布式亚层电子数错误。",
            expected_answer=exp_s,
            zh=zh,
        )
    return _run_hchem_common_or_fail(
        "check_electron_config",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
    )


def check_periodic_property(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    e_chain = _canonicalize_inequality_chain(exp_s)
    a_chain = _canonicalize_inequality_chain(ans_s)
    if e_chain is not None and a_chain is not None:
        if [_hchem_norm_text(x) for x in e_chain] == [_hchem_norm_text(x) for x in a_chain]:
            return _sv_ok("元素周期律大小递变顺序正确。", exp_s, ans_s)
        code = _infer_hchem_misconception(
            "check_periodic_property",
            exp_s,
            ans_s,
            question,
            problem_context,
            "hc_ie1_anomaly_miss",
        )
        return _sv_fail(
            code,
            details=f"周期律递变顺序错误（期望 {exp_s}，实际 {ans_s}）。",
            expected_answer=exp_s,
            zh=zh,
        )
    return _run_hchem_common_or_fail(
        "check_periodic_property",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
    )


def check_vsepr_hybrid(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    _shape_canon = {
        "v形": "V形",
        "角形": "V形",
        "折线形": "V形",
        "三角锥形": "三角锥形",
        "三角锥": "三角锥形",
        "平面三角形": "平面三角形",
        "正三角形": "平面三角形",
        "正四面体形": "正四面体形",
        "正四面体": "正四面体形",
        "四面体形": "四面体形",
        "四面体": "四面体形",
        "直线形": "直线形",
        "直线": "直线形",
        "sp": "sp",
        "sp2": "sp2",
        "sp3": "sp3",
        "sp3d": "sp3d",
        "sp3d2": "sp3d2",
        "dsp2": "dsp2",
        "d2sp3": "d2sp3",
    }

    def _norm_vsepr(s: str) -> str:
        t = re.sub(r"[\^{}\s]|杂化$", "", _hchem_norm_text(s).lower())
        return _shape_canon.get(t, _hchem_norm_text(s))

    ne = _norm_vsepr(exp_s)
    na = _norm_vsepr(ans_s)
    if ne and ne == na:
        return _sv_ok("VSEPR 空间构型 / 杂化类型判断正确。", exp_s, ans_s)
    if ne in ("三角锥形", "V形") and na in ("正四面体形", "四面体形", "平面三角形"):
        return _sv_fail(
            "hc_vsepr_model_vs_shape",
            details="混淆了 VSEPR 电子对互斥模型与实际分子空间构型（忽略孤电子对占位不计入构型）。",
            expected_answer=exp_s,
            zh=zh,
        )
    return _run_hchem_common_or_fail(
        "check_vsepr_hybrid",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
    )


def check_crystal_unit_cell(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    # Fractional coordinate tuples (1/2, 1/2, 1/2) == (0.5, 0.5, 0.5)
    m_ec = re.fullmatch(r"[（(]([^,，]+)[,，]([^,，]+)[,，]([^,，]+)[)）]", exp_s.replace(" ", ""))
    m_ac = re.fullmatch(r"[（(]([^,，]+)[,，]([^,，]+)[,，]([^,，]+)[)）]", ans_s.replace(" ", ""))
    if m_ec and m_ac:
        if all(
            _compare_decimal_tracks(m_ec.group(i), m_ac.group(i), "linear_rel") is True
            for i in (1, 2, 3)
        ):
            return _sv_ok("晶胞原子分数坐标匹配。", exp_s, ans_s)
        return _sv_fail(
            "hc_frac_coord_proj_err", details="晶胞原子分数坐标错误。", expected_answer=exp_s, zh=zh
        )
    # Check 10^30 / 10^21 density pm/nm conversion traps when numeric
    de, da = _parse_chem_decimal(exp_s), _parse_chem_decimal(ans_s)
    if de is not None and da is not None and da != 0:
        if _compare_decimal_tracks(exp_s, ans_s, "linear_rel") is True:
            return _sv_ok("晶胞均摊/密度计算正确。", exp_s, ans_s)
        ratio = abs(de / da)
        for p10 in (
            Decimal("1e30"),
            Decimal("1e-30"),
            Decimal("1e21"),
            Decimal("1e-21"),
            Decimal("1e10"),
            Decimal("1e-10"),
        ):
            if abs(ratio - p10) / p10 <= Decimal("0.02"):
                return _sv_fail(
                    "hc_cell_density_unit_pm",
                    details="晶胞密度计算时长度单位（pm/nm -> cm）立方换算系数错误。",
                    expected_answer=exp_s,
                    zh=zh,
                )
    return _run_hchem_common_or_fail(
        "check_crystal_unit_cell",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
    )


def check_organic_stoich_isomer(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    return _run_hchem_common_or_fail(
        "check_organic_stoich_isomer",
        str(expected or "").strip(),
        str(answer or "").strip(),
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_percent_equiv=True,
    )


def check_titration_quantitative(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    ne, na = _hchem_norm_text(exp_s), _hchem_norm_text(ans_s)
    if ne in ("偏高", "偏大", "偏低", "偏小", "无影响") and na in (
        "偏高",
        "偏大",
        "偏低",
        "偏小",
        "无影响",
    ):
        canon = {"偏高": "偏高", "偏大": "偏高", "偏低": "偏低", "偏小": "偏低", "无影响": "无影响"}
        if canon[ne] == canon[na]:
            return _sv_ok("滴定误差分析方向正确。", exp_s, ans_s)
        return _sv_fail(
            "hc_titration_vol_dir_err",
            details=f"滴定误差方向错误（期望 {exp_s}，实际 {ans_s}）。",
            expected_answer=exp_s,
            zh=zh,
        )
    return _run_hchem_common_or_fail(
        "check_titration_quantitative",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
        allow_percent_equiv=True,
    )


def check_experiment_process_logic(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    # Normalize reagent/purification order lists: A->B->C or A、B、C
    e_seq = [
        p
        for p in re.split(
            r"(?:->|→|、|,|，|;|；|和|与|以及|及)+", _strip_latex_chem(exp_s).replace(" ", "")
        )
        if p
    ]
    a_seq = [
        p
        for p in re.split(
            r"(?:->|→|、|,|，|;|；|和|与|以及|及)+", _strip_latex_chem(ans_s).replace(" ", "")
        )
        if p
    ]
    if len(e_seq) >= 2 and e_seq == a_seq:
        return _sv_ok("实验步骤/除杂顺序正确。", exp_s, ans_s)
    return _run_hchem_common_or_fail(
        "check_experiment_process_logic",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_percent_equiv=True,
    )


def check_substance_classification(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    return _run_hchem_common_or_fail(
        "check_substance_classification",
        str(expected or "").strip(),
        str(answer or "").strip(),
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
    )


def check_reaction_rate(
    expected: str,
    answer: str,
    *,
    question: str = "",
    subject_id: str = "",
    zh: bool = True,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    exp_s, ans_s = str(expected or "").strip(), str(answer or "").strip()
    # The shared comparator converts concentrations per second, minute or hour.
    return _run_hchem_common_or_fail(
        "check_reaction_rate",
        exp_s,
        ans_s,
        question=question,
        subject_id=subject_id,
        zh=zh,
        problem_context=problem_context,
        allow_equation=False,
    )


_CHEMISTRY_HANDLERS: dict[str, Callable[..., StemVerifyResult]] = {
    "check_jchem_formula_valence": check_jchem_formula_valence,
    "check_jchem_equation": check_jchem_equation,
    "check_jchem_metal_disp": check_jchem_metal_disp,
    "check_jchem_double_disp": check_jchem_double_disp,
    "check_jchem_solubility": check_jchem_solubility,
    "check_jchem_formula_mass": check_jchem_formula_mass,
    "check_jchem_gas_apparatus": check_jchem_gas_apparatus,
    "check_jchem_impurity": check_jchem_impurity,
    "check_jchem_numeric_ratio": check_jchem_numeric_ratio,
    "check_atom_balance": check_atom_balance,
    "check_charge_balance": check_charge_balance,
    "check_ionic_splitting": check_ionic_splitting,
    "check_redox_electrons": check_redox_electrons,
    "check_stp_224_trap": check_stp_224_trap,
    "check_limiting_reagent": check_limiting_reagent,
    "check_equilibrium_k": check_equilibrium_k,
    "check_lechatelier_shift": check_lechatelier_shift,
    "check_ph_mixing": check_ph_mixing,
    "check_electrochem_poles": check_electrochem_poles,
    "check_organic_valence": check_organic_valence,
    "check_molarity_solution": check_molarity_solution,
    "check_thermochem_hess": check_thermochem_hess,
    "check_ice_table_kp": check_ice_table_kp,
    "check_three_conservations": check_three_conservations,
    "check_ksp_precipitation": check_ksp_precipitation,
    "check_electron_config": check_electron_config,
    "check_periodic_property": check_periodic_property,
    "check_vsepr_hybrid": check_vsepr_hybrid,
    "check_crystal_unit_cell": check_crystal_unit_cell,
    "check_organic_stoich_isomer": check_organic_stoich_isomer,
    "check_titration_quantitative": check_titration_quantitative,
    "check_experiment_process_logic": check_experiment_process_logic,
    "check_substance_classification": check_substance_classification,
    "check_reaction_rate": check_reaction_rate,
}


_HCHEM_ONLY_CHECKERS: frozenset[str] = frozenset(
    {
        "check_atom_balance",
        "check_charge_balance",
        "check_crystal_unit_cell",
        "check_electrochem_poles",
        "check_electron_config",
        "check_equilibrium_k",
        "check_experiment_process_logic",
        "check_ice_table_kp",
        "check_ionic_splitting",
        "check_ksp_precipitation",
        "check_lechatelier_shift",
        "check_limiting_reagent",
        "check_molarity_solution",
        "check_organic_stoich_isomer",
        "check_organic_valence",
        "check_periodic_property",
        "check_ph_mixing",
        "check_reaction_rate",
        "check_redox_electrons",
        "check_stp_224_trap",
        "check_substance_classification",
        "check_thermochem_hess",
        "check_three_conservations",
        "check_titration_quantitative",
        "check_vsepr_hybrid",
    }
)
_HS_CONCEPT_RE = re.compile(
    r"(?:\b22\.4\s*L?\b|\bK_?(?:a|b|w|sp|eq)\b|\bmol(?:/L|·L\^-1)?\b|物质的量|摩尔(?:质量|体积)?|标准状况|标况|溶度积|电离平衡|盐类水解)",
    re.IGNORECASE,
)


def _guard_jchem_result(
    res: StemVerifyResult, subject_id: str, exp_s: str, zh: bool
) -> StemVerifyResult:
    """Ensure subject_id == 'j_chem' NEVER leaks any hc_* misconception code."""
    if (
        subject_id == "j_chem"
        and res.passed is False
        and str(res.misconception_code or "").startswith("hc_")
    ):
        return _sv_fail(
            "jc_valence_sum_nonzero",
            details=str((res.details or {}).get("message") or res.zero_spoiler_hint),
            expected_answer=exp_s,
            zh=zh,
        )
    return res


def verify_chemistry_answer(
    expected: str,
    answer: str,
    *,
    question: str = "",
    checker: str = "",
    subject_id: str = "",
    language: str = "zh",
    distractor_misconceptions: dict[str, str] | None = None,
    answer_type: str = "",
    problem_context: dict[str, Any] | None = None,
    strictness_profile: Literal["junior", "senior", "university"] | None = None,
) -> StemVerifyResult:
    """Verify a chemistry answer (DO NOT call normalize_colloquial_math(math_scripts=True))."""
    zh = (language or "zh").startswith("zh")
    exp_s = str(expected or "").strip()
    ans_s = str(answer or "").strip()
    bare_checker = checker.split(".")[-1] if "." in checker else checker

    if not ans_s or any(len(raw) > 4096 or "\0" in raw for raw in (exp_s, ans_s)):
        code = _CHECKER_TO_PRIMARY_CODE.get(
            bare_checker,
            "jc_eq_atom_unbalanced" if subject_id == "j_chem" else "hc_atom_not_balanced",
        )
        if subject_id == "j_chem" and code.startswith("hc_"):
            code = "jc_valence_sum_nonzero"
        details = (
            "作答为空。"
            if not ans_s
            else ("作答过长或含非法字符。" if zh else "Answer too long or invalid.")
        )
        return _sv_fail(code, details=details, expected_answer=exp_s[:256], zh=zh)

    # Strict junior boundary: block HS-only checkers & HS concepts under subject_id == "j_chem"
    if subject_id == "j_chem":
        if bare_checker in _HCHEM_ONLY_CHECKERS:
            return _sv_fail(
                "jc_valence_sum_nonzero",
                details=f"初中化学不包含高中专属校验器 ({bare_checker})。",
                expected_answer=exp_s,
                zh=zh,
            )
        if _HS_CONCEPT_RE.search(ans_s) and not _HS_CONCEPT_RE.search(exp_s):
            return _sv_fail(
                "jc_quant_ratio_unit_err",
                details="作答使用了高中超纲概念（如 mol、22.4 L/mol、Ka、Ksp），初中化学应使用质量/质量比直接求解。",
                expected_answer=exp_s,
                zh=zh,
            )

    if distractor_misconceptions:
        ans_norm = _norm_choice_chem(ans_s)
        ans_stripped = _strip_latex_chem(ans_s)
        for d_key, d_code in distractor_misconceptions.items():
            if (
                ans_s == d_key
                or ans_stripped == _strip_latex_chem(d_key)
                or (ans_norm and ans_norm == _norm_choice_chem(d_key))
            ):
                return _guard_jchem_result(
                    _sv_fail(
                        d_code, details=f"命中干扰项误区 ({d_key})。", expected_answer=exp_s, zh=zh
                    ),
                    subject_id,
                    exp_s,
                    zh,
                )

    # Build candidate expected answers (primary + accepted_answers from problem_context)
    candidates = [exp_s]
    if problem_context and isinstance(problem_context.get("accepted_answers"), (list, tuple)):
        for alt in problem_context["accepted_answers"]:
            alt_s = str(alt or "").strip()
            if alt_s and alt_s not in candidates:
                candidates.append(alt_s)

    if bare_checker in _CHEMISTRY_HANDLERS:
        token = _ACTIVE_CHEM_STRICTNESS.set(strictness_profile)
        try:
            primary_res: StemVerifyResult | None = None
            for cand in candidates:
                res = _CHEMISTRY_HANDLERS[bare_checker](
                    cand,
                    ans_s,
                    question=question,
                    subject_id=subject_id,
                    zh=zh,
                    problem_context=problem_context,
                )
                if res.passed:
                    return res
                if primary_res is None:
                    primary_res = res
            return _guard_jchem_result(
                primary_res or _sv_fail("hc_atom_not_balanced", expected_answer=exp_s, zh=zh),
                subject_id,
                exp_s,
                zh,
            )
        finally:
            _ACTIVE_CHEM_STRICTNESS.reset(token)

    # Boundary A / fallback routing (equations -> species -> numeric/SymPy -> text)
    if (
        answer_type == "chemical_equation"
        or _is_labeled_chem_equation(exp_s)
        or _is_unlabeled_chem_equation(exp_s)
        or _is_unlabeled_chem_equation(ans_s)
    ):
        return _guard_jchem_result(
            verify_chemical_equation(
                ans_s,
                exp_s,
                subject_id=subject_id,
                require_reversible=(problem_context or {}).get("require_reversible"),
                forbid_gas_precip=bool((problem_context or {}).get("forbid_gas_precip", False)),
                zh=zh,
            ),
            subject_id,
            exp_s,
            zh,
        )

    ep = parse_species(exp_s)
    if ep is not None:
        val_res = verify_formula_valence(
            ans_s, exp_s, mode="ion" if ep[3] != 0 else "compound", zh=zh
        )
        if subject_id == "h_chem" and val_res.passed is False:
            ap = parse_species(ans_s)
            if val_res.misconception_code == "jc_valence_sum_nonzero" and (
                exp_s == ans_s or (ap is not None and ep == ap and _is_valid_ion_notation(ans_s))
            ):
                return _sv_ok("化学式/符号表达一致。", exp_s, ans_s)
            mapped_code = (
                "hc_charge_not_balanced"
                if val_res.misconception_code
                in ("jc_valence_vs_ion_notation", "jc_ion_charge_sign_pos")
                else "hc_atom_not_balanced"
            )
            return _sv_fail(
                mapped_code,
                details=str((val_res.details or {}).get("message") or val_res.zero_spoiler_hint),
                expected_answer=exp_s,
                zh=zh,
            )
        return _guard_jchem_result(val_res, subject_id, exp_s, zh)

    if not _is_chem_structural_formula(exp_s):
        rel_tol, log_tol = _chem_strictness_tols(strictness_profile)
        q_cmp = (
            _hchem_compare_quantity(
                exp_s,
                ans_s,
                checker=bare_checker,
                question=question,
                problem_context=problem_context,
                strictness_profile=strictness_profile,
            )
            if subject_id != "j_chem"
            else _compare_decimal_tracks(
                exp_s, ans_s, "linear_rel", strip_units=False, rel_tol=rel_tol, log_tol=log_tol
            )
        )
        if q_cmp is True:
            return _sv_ok("化学定量/表达式等价。", exp_s, ans_s)

    if exp_s == ans_s or _hchem_norm_text(exp_s) == _hchem_norm_text(ans_s):
        return _sv_ok("化学作答一致。", exp_s, ans_s)

    default_code = "jc_valence_sum_nonzero" if subject_id == "j_chem" else "hc_atom_not_balanced"
    return _sv_fail(
        default_code,
        details=f"化学作答与参考答案不一致（期望 {exp_s}，实际 {ans_s}）。",
        expected_answer=exp_s,
        zh=zh,
    )


def verify_chemistry_steps(
    steps: list[str],
    *,
    expected_answer: str = "",
    question: str = "",
    subject_id: str = "",
    checker: str = "",
    language: str = "zh",
    strictness_profile: Literal["junior", "senior", "university"] | None = None,
) -> dict[str, Any] | None:
    """Check multi-step chemistry derivations using raw step strings (no math_scripts)."""
    zh = (language or "zh").startswith("zh")
    errors: list[dict[str, Any]] = []
    if not _bounded_step_batch(steps, chemical=True):
        return None
    non_empty_indices = [i for i, s in enumerate(steps) if str(s or "").strip()]
    verified_indices: set[int] = set()
    bare_checker = checker.split(".")[-1] if "." in checker else checker

    for idx, step in enumerate(steps):
        raw_st = str(step or "").strip()
        if not raw_st:
            continue

        # 1) Thermochemical step: "H2(g) + 1/2O2(g) = H2O(l) ; ΔH = -285.8 kJ/mol"
        tc_split = _split_thermochem_equation(raw_st)
        if tc_split is not None and subject_id != "j_chem":
            eq_clean, tags = _strip_chem_states(tc_split[0])
            if not tags:
                errors.append(
                    {
                        "step_index": idx,
                        "error_type": "hc_thermochem_state_coef",
                        "detail": "热化学方程式步骤缺少聚集状态标注 (s)/(l)/(g)/(aq)。",
                    }
                )
                continue
            scaled_pair = _scale_thermochem_equation(eq_clean)
            eq_to_check = scaled_pair[0] if scaled_pair is not None else eq_clean
            eq_res = verify_chemical_equation(
                eq_to_check, "", subject_id=subject_id or "h_chem", zh=zh
            )
            if eq_res.passed is False:
                errors.append(
                    {
                        "step_index": idx,
                        "error_type": "hc_thermochem_state_coef",
                        "detail": str(
                            (eq_res.details or {}).get("message") or eq_res.zero_spoiler_hint
                        ),
                    }
                )
                continue
            if _parse_chem_decimal(tc_split[1]) is not None:
                verified_indices.add(idx)
                continue

        # 2) Chemical / ionic / half-reaction equations
        eq_candidate = raw_st
        if ":" in raw_st or "：" in raw_st:
            eq_candidate = re.split(r"[:：]", raw_st, maxsplit=1)[-1].strip()
        has_eq_arrow = any(
            tok in raw_st
            for tok in (
                r"\xlongequal",
                r"\stackrel",
                r"\xrightarrow",
                r"\longrightarrow",
                r"\rightarrow",
                r"\xrightleftharpoons",
                r"\rightleftharpoons",
                "==",
                "⇌",
                "→",
            )
        ) or ("=" in eq_candidate and parse_chemical_equation(eq_candidate) is not None)
        if has_eq_arrow:
            parsed_eq = parse_chemical_equation_with_meta(eq_candidate)
            if parsed_eq is not None:
                exp_for_step = ""
                if (
                    idx == (non_empty_indices[-1] if non_empty_indices else -1)
                    and expected_answer
                    and parse_chemical_equation(expected_answer) is not None
                ):
                    exp_for_step = expected_answer
                eq_res = verify_chemical_equation(
                    eq_candidate, exp_for_step, subject_id=subject_id, zh=zh
                )
                if eq_res.passed is False:
                    err_code = eq_res.misconception_code or (
                        "jc_eq_atom_unbalanced"
                        if subject_id == "j_chem"
                        else "hc_atom_not_balanced"
                    )
                    if subject_id == "j_chem" and err_code.startswith("hc_"):
                        err_code = "jc_eq_atom_unbalanced"
                    errors.append(
                        {
                            "step_index": idx,
                            "error_type": err_code,
                            "detail": str(
                                (eq_res.details or {}).get("message") or eq_res.zero_spoiler_hint
                            ),
                        }
                    )
                    continue
                if eq_res.passed is True:
                    verified_indices.add(idx)
                    continue

        # 3) High-school specific numeric / conceptual step verification
        if subject_id != "j_chem":
            if "22.4" in raw_st and any(
                k in raw_st for k in ("水", "H2O(l)", "乙醇", "CCl4", "固体", "溶液", "非标况")
            ):
                if "非气体" not in raw_st and "不能用" not in raw_st and "错误" not in raw_st:
                    errors.append(
                        {
                            "step_index": idx,
                            "error_type": "hc_stp_224_non_gas",
                            "detail": "22.4 L/mol 仅适用于标准状况下的气体，不能用于液体/固体或非标况。",
                        }
                    )
                    continue

            # Multi-step numeric equality verification: e.g. "n = 4.4 / 44 = 0.1 mol" or "ΔH = -110.5 - 283.0 = -393.5 kJ/mol"
            if "=" in raw_st and "⇌" not in raw_st and "→" not in raw_st:

                def _is_step_var_lhs(lhs_tok: str) -> bool:
                    lt = _unwrap_text_commands_for_chem(lhs_tok.strip().strip("$").strip())
                    if not lt or _parse_chem_decimal(lt) is not None:
                        return False
                    if re.fullmatch(
                        r"(?:\\Delta\s*[HGS]|Δ[HGS]|pH|pOH|pK_?[ab]?|K_?(?:[abwpc]|sp)?|[ncmVvρwαM](?:_?[A-Za-z0-9]+)?|\[[^\]]+\])",
                        lt,
                    ):
                        return True
                    m_var_paren = re.match(r"^([ncmVvρwαM](?:_?[A-Za-z0-9]+)?)\s*\(", lt)
                    if m_var_paren:
                        grp = read_group(lt, m_var_paren.end() - 1, "(", ")")
                        if grp is not None and grp[1] == len(lt):
                            return True
                    return _chem_ast_to_sympy(lt) is not None and not re.search(r"\d", lt)

                def _extract_step_val_and_unit(seg: str) -> tuple[str, tuple[str, Fraction] | None]:
                    t = _protect_unicode_superscripts(seg.strip())
                    t = _unwrap_text_commands_for_chem(t)
                    t = unicodedata.normalize("NFKC", t)
                    t = (
                        t.replace("−", "-")
                        .replace("–", "-")
                        .replace("×", "*")
                        .replace("·", "*")
                        .replace("⋅", "*")
                    )
                    t = re.sub(
                        r"\^\{\s*([^{}]+?)\s*\}", lambda m: "^" + re.sub(r"\s+", "", m.group(1)), t
                    )
                    t = t.rstrip("。；，,")
                    if t.endswith(".") and not re.search(r"\d\.$", t):
                        t = t[:-1].rstrip()
                    for u_key in _SORTED_STEP_UNITS:
                        if t.endswith(u_key):
                            prefix = t[: -len(u_key)]
                            prefix_stripped = prefix.rstrip()
                            if prefix_stripped and (
                                (prefix and prefix[-1].isspace())
                                or re.search(r"[\d\)]$", prefix_stripped)
                            ):
                                return prefix_stripped.rstrip("。；，,."), _STEP_UNIT_SCALES[u_key]
                    m_u = _CHEM_UNIT_SUFFIX_RE.search(t)
                    if m_u and m_u.start() > 0:
                        prefix = t[: m_u.start()].rstrip()
                        if prefix and re.search(r"[\d\)]$", prefix):
                            return prefix.rstrip("。；，,."), None
                    return seg.strip(), None

                def _compare_step_pair(
                    val_a: str,
                    unit_a: tuple[str, Fraction] | None,
                    val_b: str,
                    unit_b: tuple[str, Fraction] | None,
                ) -> bool | None:
                    if unit_a is not None and unit_b is not None:
                        dim_a, sc_a = unit_a
                        dim_b, sc_b = unit_b
                        if {dim_a, dim_b} == {"celsius", "temp"}:
                            da = _parse_chem_decimal(val_a, strip_units=False)
                            db = _parse_chem_decimal(val_b, strip_units=False)
                            if da is None or db is None:
                                return False
                            converted = _convert_chem_quantity(db, unit_b, unit_a)
                            return converted is not None and _compare_decimal_tracks(
                                str(da), str(converted), strip_units=False
                            )
                        if dim_a != dim_b:
                            return False
                        if sc_a != sc_b:
                            da = _parse_chem_decimal(val_a, strip_units=False)
                            db = _parse_chem_decimal(val_b, strip_units=False)
                            if da is not None and db is not None:
                                from decimal import localcontext

                                with localcontext() as ctx:
                                    ctx.prec = 34
                                    da_sc = da * Decimal(sc_a.numerator) / Decimal(sc_a.denominator)
                                    db_sc = db * Decimal(sc_b.numerator) / Decimal(sc_b.denominator)
                                track = _infer_numeric_track(bare_checker, question, val_a)
                                return _compare_decimal_tracks(
                                    str(da_sc), str(db_sc), track, strip_units=False
                                )
                            expr_a = f"({val_a})*({sc_a.numerator}/{sc_a.denominator})"
                            expr_b = f"({val_b})*({sc_b.numerator}/{sc_b.denominator})"
                            return _hchem_compare_quantity(
                                expr_a, expr_b, checker=bare_checker, question=question
                            )
                    return _hchem_compare_quantity(
                        val_a, val_b, checker=bare_checker, question=question
                    )

                eq_parts = [p.strip() for p in raw_st.split("=")]
                num_parts = (
                    eq_parts[1:]
                    if len(eq_parts) >= 3 and _is_step_var_lhs(eq_parts[0])
                    else eq_parts
                )
                if len(num_parts) >= 2:
                    extracted_parts = [_extract_step_val_and_unit(p) for p in num_parts]
                    stripped_parts = [v for v, _ in extracted_parts]
                    vals = [_parse_chem_decimal(p) for p in stripped_parts]
                    if all(v is None for v in vals) and all(
                        _chem_ast_to_sympy(p) is None for p in stripped_parts
                    ):
                        pass
                    else:
                        # Check consecutive pairs where both parse via Decimal or AST-SymPy
                        pair_checked = False
                        pair_ok = True
                        for raw_a, raw_b, (a_seg, a_unit), (b_seg, b_unit) in zip(
                            num_parts, num_parts[1:], extracted_parts, extracted_parts[1:]
                        ):
                            cmp_res = _compare_step_pair(a_seg, a_unit, b_seg, b_unit)
                            if cmp_res is None:
                                pair_ok = False
                                break
                            pair_checked = True
                            if cmp_res is False:
                                err_c = (
                                    "hc_hess_law_rev_sign"
                                    if ("ΔH" in raw_st or bare_checker == "check_thermochem_hess")
                                    else _CHECKER_TO_PRIMARY_CODE.get(
                                        bare_checker, "hc_limiting_reagent_miss"
                                    )
                                )
                                errors.append(
                                    {
                                        "step_index": idx,
                                        "error_type": err_c,
                                        "detail": f"定量推导等式不成立: {raw_a} ≠ {raw_b}。",
                                    }
                                )
                                pair_ok = False
                                break
                        if pair_checked and pair_ok:
                            verified_indices.add(idx)
                            continue

        if "稀释浓硫酸" in raw_st and "将水" in raw_st and "倒入浓硫酸" in raw_st:
            errors.append(
                {
                    "step_index": idx,
                    "error_type": "jc_conc_h2so4_dilute_order",
                    "detail": "稀释浓硫酸应将浓硫酸沿烧杯内壁缓慢倒入水中并搅拌，切勿将水倒入浓硫酸。",
                }
            )

    if not errors:
        verified_all = bool(non_empty_indices) and len(verified_indices) == len(non_empty_indices)
        if not verified_all:
            return None

    earliest = errors[0]["step_index"] if errors else None
    return {
        "all_valid": earliest is None,
        "verified_all": earliest is None,
        "earliest_error_step": (earliest + 1) if earliest is not None else None,
        "earliest_error_index": earliest,
        "earliest_error_text": str(steps[earliest]) if earliest is not None else "",
        "errors": errors,
        "misconception_code": errors[0]["error_type"] if errors else "",
        "verification_tier": "stem_chemistry",
        "details": errors[0]["detail"]
        if errors
        else ("化学推导步骤校验通过。" if zh else "Chemistry steps verified."),
    }
