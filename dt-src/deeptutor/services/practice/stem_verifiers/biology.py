"""Deterministic 0-token verifier for High School Biology (`h_bio`).

Uses pure Python `fractions.Fraction` for exact Mendelian, X/Z-linked, lethal,
Hardy-Weinberg, replication, stoichiometry, PCR, gel electrophoresis, ecology,
and electrophysiology calculations (zero float drift, zero `eval()`).

Respects Boundary A: NEVER imports or calls `latex_to_python_expr`, and calls
`normalize_colloquial_math(..., math_scripts=False)`.

Exports all 25 canonical Phase 3 `h_bio` checkers (`CANONICAL_25_BIO_CHECKERS`)
plus 22 legacy v1 aliases (`_CHECKER_ALIASES`) in `BIOLOGY_CHECKER_NAMES` (47
registered names total).
"""

from __future__ import annotations

from collections import Counter
from fractions import Fraction
import re
from typing import Any, Literal

from .colloquial_normalizer import normalize_colloquial_math
from .protocol import StemVerifyResult, make_misconception_result
from .univ_stem import _bounded_step_batch

__all__ = [
    "BIOLOGY_CHECKER_NAMES",
    "CANONICAL_25_BIO_CHECKERS",
    "CODON_TABLE",
    "_CHECKER_ALIASES",
    "count_multi_allele_genotypes",
    "simulate_galvanometer",
    "solve_allele_freq_from_counts",
    "solve_division_counts",
    "solve_epistasis_testcross",
    "solve_hardy_weinberg_carrier",
    "solve_mark_recapture",
    "solve_microbe_count",
    "solve_pcr_and_primer",
    "solve_pedigree_cond_prob",
    "solve_peptide_stoich",
    "solve_plasmid_digest_and_gel",
    "solve_punnett_fractions",
    "solve_replication_and_isotope",
    "solve_resp_liquid_drop",
    "solve_selfing_vs_random",
    "solve_trophic_energy",
    "transcribe_dna_to_mrna",
    "translate_mrna",
    "verify_biology_answer",
    "verify_biology_steps",
    "verify_calvin_and_light_shift",
]


def _sv_ok(msg: str, exp: str = "", act: str = "") -> StemVerifyResult:
    return StemVerifyResult(
        passed=True,
        tier="stem_biology",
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
        tier="stem_biology",
        misconception_code=code,
        expected_answer=expected_answer,
        zh=zh,
        details=d,
    )


CODON_TABLE: dict[str, str] = {
    "UUU": "Phe",
    "UUC": "Phe",
    "UUA": "Leu",
    "UUG": "Leu",
    "UCU": "Ser",
    "UCC": "Ser",
    "UCA": "Ser",
    "UCG": "Ser",
    "UAU": "Tyr",
    "UAC": "Tyr",
    "UAA": "STOP",
    "UAG": "STOP",
    "UGU": "Cys",
    "UGC": "Cys",
    "UGA": "STOP",
    "UGG": "Trp",
    "CUU": "Leu",
    "CUC": "Leu",
    "CUA": "Leu",
    "CUG": "Leu",
    "CCU": "Pro",
    "CCC": "Pro",
    "CCA": "Pro",
    "CCG": "Pro",
    "CAU": "His",
    "CAC": "His",
    "CAA": "Gln",
    "CAG": "Gln",
    "CGU": "Arg",
    "CGC": "Arg",
    "CGA": "Arg",
    "CGG": "Arg",
    "AUU": "Ile",
    "AUC": "Ile",
    "AUA": "Ile",
    "AUG": "Met",
    "ACU": "Thr",
    "ACC": "Thr",
    "ACA": "Thr",
    "ACG": "Thr",
    "AAU": "Asn",
    "AAC": "Asn",
    "AAA": "Lys",
    "AAG": "Lys",
    "AGU": "Ser",
    "AGC": "Ser",
    "AGA": "Arg",
    "AGG": "Arg",
    "GUU": "Val",
    "GUC": "Val",
    "GUA": "Val",
    "GUG": "Val",
    "GCU": "Ala",
    "GCC": "Ala",
    "GCA": "Ala",
    "GCG": "Ala",
    "GAU": "Asp",
    "GAC": "Asp",
    "GAA": "Glu",
    "GAG": "Glu",
    "GGU": "Gly",
    "GGC": "Gly",
    "GGA": "Gly",
    "GGG": "Gly",
}

CANONICAL_25_BIO_CHECKERS: tuple[str, ...] = (
    "check_action_potential",
    "check_base_pairing",
    "check_calvin_and_light_shift",
    "check_concept_rubric",
    "check_division_counts",
    "check_double_digest_electrophoresis",
    "check_epistasis_and_linkage",
    "check_free_dntp_and_isotope",
    "check_galvanometer_deflection",
    "check_hardy_weinberg",
    "check_lethal_renorm",
    "check_logistic_k_half",
    "check_mark_recapture",
    "check_microbe_dilution_count",
    "check_net_gross_photo",
    "check_pcr_cycles_and_primer",
    "check_pedigree_cond_prob",
    "check_pedigree_mode",
    "check_peptide_stoich",
    "check_resp_liquid_drop",
    "check_respiration_ratio",
    "check_selfing_vs_random",
    "check_semiconserv_rep",
    "check_trophic_energy_bounds",
    "check_two_trait_prob",
)

_CHECKER_ALIASES: dict[str, str] = {
    "check_antiparallel_dir": "check_base_pairing",
    "check_breeding_flow": "check_concept_rubric",
    "check_calvin_c3_c5": "check_calvin_and_light_shift",
    "check_cell_fate": "check_concept_rubric",
    "check_cell_molecules": "check_concept_rubric",
    "check_enzyme_kinetics": "check_concept_rubric",
    "check_free_dntp_count": "check_free_dntp_and_isotope",
    "check_hormone_feedback": "check_concept_rubric",
    "check_immunity": "check_concept_rubric",
    "check_light_curve": "check_calvin_and_light_shift",
    "check_meiosis_synapsis": "check_division_counts",
    "check_membrane_transport": "check_concept_rubric",
    "check_nondisjunction": "check_division_counts",
    "check_organelles": "check_concept_rubric",
    "check_osmosis": "check_concept_rubric",
    "check_peptide_count": "check_peptide_stoich",
    "check_plant_hormone": "check_concept_rubric",
    "check_respiration_stages": "check_concept_rubric",
    "check_synapse": "check_galvanometer_deflection",
    "check_translation": "check_base_pairing",
    "check_trophic_energy": "check_trophic_energy_bounds",
    "check_variation_types": "check_concept_rubric",
}

BIOLOGY_CHECKER_NAMES: tuple[str, ...] = tuple(
    sorted(set(CANONICAL_25_BIO_CHECKERS) | set(_CHECKER_ALIASES))
)

_CHECKER_TO_CODE: dict[str, str] = {
    # Canonical 25
    "check_action_potential": "hb_action_potential_ion",
    "check_base_pairing": "hb_dna_base_pair_swap",
    "check_calvin_and_light_shift": "hb_photo_c3_c5_shift_err",
    "check_concept_rubric": "hb_concept_wording_causal_gap",
    "check_division_counts": "hb_mitosis_meiosis_count",
    "check_double_digest_electrophoresis": "hb_restrict_enzyme_rev_cut",
    "check_epistasis_and_linkage": "hb_epistasis_9331_testcross_err",
    "check_free_dntp_and_isotope": "hb_free_dntp_formula",
    "check_galvanometer_deflection": "hb_galvanometer_deflect_count",
    "check_hardy_weinberg": "hb_hw_carrier_denom",
    "check_lethal_renorm": "hb_lethal_not_renorm",
    "check_logistic_k_half": "hb_s_curve_k_half_rate",
    "check_mark_recapture": "hb_mark_recapture_bias",
    "check_microbe_dilution_count": "hb_microbe_culture_dilution_err",
    "check_net_gross_photo": "hb_net_vs_gross_photo",
    "check_pcr_cycles_and_primer": "hb_pcr_cycle_count_electro_err",
    "check_pedigree_cond_prob": "hb_pedigree_cond_joint_swap",
    "check_pedigree_mode": "hb_sex_linked_pedigree",
    "check_peptide_stoich": "hb_peptide_bond_water_err",
    "check_resp_liquid_drop": "hb_resp_drop_liquid_dir_err",
    "check_respiration_ratio": "hb_resp_co2_o2_ratio",
    "check_selfing_vs_random": "hb_selfing_vs_random",
    "check_semiconserv_rep": "hb_semiconserv_ratio",
    "check_trophic_energy_bounds": "hb_energy_flow_10_20_pct",
    "check_two_trait_prob": "hb_two_trait_cond_prob",
    # Legacy v1 22 aliases
    "check_antiparallel_dir": "hb_strand_dir_unreversed",
    "check_breeding_flow": "hb_breeding_ploidy_step",
    "check_calvin_c3_c5": "hb_photo_c3_c5_shift_err",
    "check_cell_fate": "hb_cell_diff_totipotency",
    "check_cell_molecules": "hb_water_salt_func_mix",
    "check_enzyme_kinetics": "hb_enzyme_temp_ph_denat",
    "check_free_dntp_count": "hb_free_dntp_formula",
    "check_hormone_feedback": "hb_hormone_feedback_err",
    "check_immunity": "hb_immune_humoral_cell",
    "check_light_curve": "hb_light_comp_sat_shift",
    "check_meiosis_synapsis": "hb_synapsis_crossover_err",
    "check_membrane_transport": "hb_transport_energy_carrier",
    "check_nondisjunction": "hb_meiosis_non_disjunct",
    "check_organelles": "hb_organelle_membrane_err",
    "check_osmosis": "hb_osmosis_conc_dir_err",
    "check_peptide_count": "hb_peptide_bond_water_err",
    "check_plant_hormone": "hb_auxin_polar_transport",
    "check_respiration_stages": "hb_aerobic_resp_stage_loc",
    "check_synapse": "hb_synapse_one_way_err",
    "check_translation": "hb_transcription_codon_mix",
    "check_trophic_energy": "hb_energy_flow_10_20_pct",
    "check_variation_types": "hb_mutation_vs_recomb_err",
}

_VALID_AA_3 = frozenset(v for v in CODON_TABLE.values() if v != "STOP")

_DECIMAL_LITERAL = r"[+-]?(?:[0-9]{1,64}(?:\.[0-9]{0,64})?|\.[0-9]{1,64})"
_TEN_EXPONENT = r"(?:[+-]?[0-9]{1,3}|\{\s*[+-]?[0-9]{1,3}\s*\})"
_SCI_TIMES_RE = re.compile(
    rf"({_DECIMAL_LITERAL})\s*(?:\\times|×|\*)\s*10\s*\^\s*({_TEN_EXPONENT})"
)
_SCI_TEN_POW_RE = re.compile(rf"([+-]?)\s*10\s*\^\s*({_TEN_EXPONENT})")
_SCI_E_RE = re.compile(rf"({_DECIMAL_LITERAL})[eE]([+-]?[0-9]{{1,3}})")
_SIMPLE_NUMBER_RE = re.compile(rf"({_DECIMAL_LITERAL})(?:\s*/\s*({_DECIMAL_LITERAL}))?")
_LATEX_RATIO_RE = re.compile(
    rf"([+-]?)\s*\\(?:frac|dfrac|tfrac)\s*"
    rf"\{{\s*({_DECIMAL_LITERAL})\s*\}}\s*\{{\s*({_DECIMAL_LITERAL})\s*\}}"
)


# ---------------------------------------------------------------------------
# Core Parsers (Pure Python / Fraction — strict Boundary A)
# ---------------------------------------------------------------------------


_BIO_UNIT_SUFFIX_RE = re.compile(
    r"(?<=[\d\}])\s*(?:"
    r"cells/m[lL]|cell/m[lL]|(?:CFU|cfu)/[mM][lL]|个/m[lL]|"
    r"mg/h|mmol/[lL]|mol/[lL]|g/[lL]|mg/[lL]|[μ\u00b5]mol|mmol|mol|mL|ml|bp|kb|mV|kJ|mm|cm|min|"
    r"只|条|个|对|尾|株|粒|次|倍|h"
    r")\s*$"
)

# Scale-convertible units for ratio & standalone comparison normalization (keys lowercased).
_BIO_UNIT_SCALES: dict[str, tuple[str, Fraction]] = {
    "μmol": ("amount", Fraction(1, 1_000_000)),
    "\u00b5mol": ("amount", Fraction(1, 1_000_000)),
    "mmol": ("amount", Fraction(1, 1_000)),
    "mol": ("amount", Fraction(1)),
    "bp": ("length_nt", Fraction(1)),
    "kb": ("length_nt", Fraction(1_000)),
    "mm": ("length", Fraction(1, 1_000)),
    "cm": ("length", Fraction(1, 100)),
    "min": ("time", Fraction(60)),
    "h": ("time", Fraction(3_600)),
    "mg/l": ("mass_conc", Fraction(1, 1_000)),
    "g/l": ("mass_conc", Fraction(1)),
    "mmol/l": ("molar_conc", Fraction(1, 1_000)),
    "mol/l": ("molar_conc", Fraction(1)),
    "ml": ("vol", Fraction(1, 1_000)),
    "mv": ("voltage", Fraction(1, 1_000)),
    "kj": ("energy", Fraction(1_000)),
    "mg/h": ("rate", Fraction(1)),
}


def _norm_bio_unit(unit: str) -> str:
    return (unit or "").strip().replace("\u00b5", "\u03bc").lower()


def _strip_latex_wrappers(raw: str) -> str:
    s = (raw or "").strip().replace("$", "").strip()
    s = re.sub(r"\\(?:left|right)\b", "", s)
    for _ in range(3):
        nxt = re.sub(r"\\(?:text|mathrm|mathbf|mathit)\{([^{}]*)\}", r"\1", s)
        if nxt == s:
            break
        s = nxt
    return s.strip()


def _normalize_bio_ions(raw: str) -> str:
    s = _strip_latex_wrappers(raw)
    s = s.replace("⁺", "+").replace("⁻", "-")
    s = re.sub(r"(?<![A-Za-z])(Na|K|Cl|Ca|Mg|H)\s*\^\s*\{?\s*([23]?[+-])\s*\}?", r"\1\2", s)
    return s


def _parse_fraction_with_unit(raw: str) -> tuple[Fraction | None, str]:
    """Parse one bounded, exact value. A percent sign scales the parsed value."""
    if not isinstance(raw, str) or len(raw) > 1024:
        return None, ""
    s = raw.strip()
    for _ in range(2):
        if len(s) >= 2 and s.startswith("$") and s.endswith("$"):
            s = s[1:-1].strip()
    if "$" in s:
        return None, ""
    s = _strip_latex_wrappers(s).replace("−", "-").replace(r"\cdot", "*")
    unit = ""
    suffix = _BIO_UNIT_SUFFIX_RE.search(s)
    if suffix:
        unit = suffix[0].strip()
        s = s[: suffix.start()].strip()

    s = s.replace(r"\%", "%").replace("％", "%")
    percent = s.endswith("%")
    if percent:
        s = s[:-1].strip()

    sci = _SCI_E_RE.fullmatch(s) or _SCI_TIMES_RE.fullmatch(s)
    power = _SCI_TEN_POW_RE.fullmatch(s)
    if sci or power:
        match = sci or power
        assert match is not None
        exponent = int(match[2].strip("{}"))
        if abs(exponent) > 30:
            return None, ""
        coefficient = match[1] if sci else match[1] + "1"
        value = Fraction(coefficient) * Fraction(10) ** exponent
    else:
        ratio = _LATEX_RATIO_RE.fullmatch(s)
        simple = _SIMPLE_NUMBER_RE.fullmatch(s)
        if ratio:
            sign = -1 if ratio[1] == "-" else 1
            top, bottom = ratio[2], ratio[3]
        elif simple:
            sign = 1
            top, bottom = simple[1], simple[2] or "1"
        else:
            return None, ""
        denominator = Fraction(bottom)
        if not denominator:
            return None, ""
        value = sign * Fraction(top) / denominator

    return (value / 100 if percent else value), unit


def _parse_fraction(raw: str) -> Fraction | None:
    val, _ = _parse_fraction_with_unit(raw)
    return val


def _compare_numeric_with_unit(
    exp_norm: str, ans_norm: str
) -> tuple[bool, Fraction, Fraction, bool] | None:
    """Compare two numeric values while enforcing unit compatibility & scale conversion."""
    fe, ue = _parse_fraction_with_unit(exp_norm)
    fa, ua = _parse_fraction_with_unit(ans_norm)
    if fe is None or fa is None:
        return None
    return _compare_parsed_values((fe, ue), (fa, ua))


def _compare_parsed_values(
    expected: tuple[Fraction, str],
    actual: tuple[Fraction, str],
) -> tuple[bool, Fraction, Fraction, bool]:
    fe, ue = expected
    fa, ua = actual
    ue_norm = _norm_bio_unit(ue)
    ua_norm = _norm_bio_unit(ua)
    if not ue_norm or not ua_norm or ue_norm == ua_norm:
        return (fe == fa, fe, fa, False)
    if ue_norm in _BIO_UNIT_SCALES and ua_norm in _BIO_UNIT_SCALES:
        dim_e, scale_e = _BIO_UNIT_SCALES[ue_norm]
        dim_a, scale_a = _BIO_UNIT_SCALES[ua_norm]
        if dim_e == dim_a:
            fe_scaled = fe * scale_e
            fa_scaled = fa * scale_a
            return (fe_scaled == fa_scaled, fe_scaled, fa_scaled, False)
    return (False, fe, fa, True)


def _same_numeric_group(
    expected: list[tuple[Fraction, str]], actual: list[tuple[Fraction, str]]
) -> bool:
    return len(expected) == len(actual) and all(
        _compare_parsed_values(left, right)[0] for left, right in zip(expected, actual, strict=True)
    )


def _parse_numeric_tuple_or_interval(raw: str) -> tuple[str, list[tuple[Fraction, str]]] | None:
    """Keep every field, bracket and unit when reading a numeric group."""
    if not isinstance(raw, str) or len(raw) > 4096:
        return None
    s = raw.strip().translate(str.maketrans("（）［］，；", "()[],;"))
    if s.startswith("$") and s.endswith("$"):
        s = s[1:-1].strip()
    s = s.replace(r"\left", "").replace(r"\right", "").replace("−", "-")
    if not s:
        return None

    kind = "tuple"
    if s[0] in "([" and s[-1] in ")]":
        kind = s[0] + s[-1]
        parts = re.split(r"[,;、]", s[1:-1])
    elif re.search(r"[,;、]", s):
        parts = re.split(r"[,;、]", s)
    elif re.search(r"[~～]", s):
        kind = "[]"
        parts = re.split(r"[~～]", s)
        if len(parts) != 2:
            return None
    else:
        # The minus signs in a signed range are part of the endpoints.
        endpoint = rf"({_DECIMAL_LITERAL}\s*[%％]?)"
        match = re.fullmatch(rf"{endpoint}\s*[-–—]\s*{endpoint}", s)
        if not match:
            return None
        kind = "[]"
        parts = [match[1], match[2]]

    if not 2 <= len(parts) <= 64 or (kind in {"[)", "(]"} and len(parts) != 2):
        return None
    values = []
    for text in parts:
        val, unit = _parse_fraction_with_unit(text.strip())
        if val is None:
            return None
        values.append((val, unit))
    return kind, values


def _canonical_pair(a: str, b: str) -> str:
    if a.isupper() and b.islower():
        return a + b
    if b.isupper() and a.islower():
        return b + a
    return a + b


def _split_loci(genotype: str) -> list[tuple[str, str]]:
    """Split `'AaBb'` into `[('A','a'), ('B','b')]` cleanly."""
    clean = re.sub(r"\s+", "", genotype or "")
    if len(clean) % 2 != 0 or not clean.isalpha():
        return []
    loci: list[tuple[str, str]] = []
    for i in range(0, len(clean), 2):
        a, b = clean[i], clean[i + 1]
        if a.lower() != b.lower():
            return []
        loci.append((a, b))
    return loci


def _canonical_sex_pair(a1: str, a2: str) -> str:
    """Order sex chromosomes (`X`/`Z` before `Y`/`W`, dominant uppercase first)."""
    is_xz_1 = a1.startswith(("X^", "Z^"))
    is_xz_2 = a2.startswith(("X^", "Z^"))
    is_yw_1 = a1 in ("Y", "W") or a1.startswith(("Y^", "W^"))
    is_yw_2 = a2 in ("Y", "W") or a2.startswith(("Y^", "W^"))

    if is_yw_1 and is_xz_2:
        return f"{a2}{a1}"
    if is_xz_1 and is_yw_2:
        return f"{a1}{a2}"
    if is_xz_1 and is_xz_2:
        al1 = a1.split("^", 1)[1]
        al2 = a2.split("^", 1)[1]
        if (al2.isupper() and al1.islower()) or (al2 == "+" and al1 != "+"):
            return f"{a2}{a1}"
        if al1.isupper() == al2.isupper() and al2 < al1:
            return f"{a2}{a1}"
    return f"{a1}{a2}"


_SEX_PAIR_RE = re.compile(
    r"^(?:"
    r"(?P<a1>[XZ]\^[A-Za-z0-9+]+)(?P<a2>[XZ]\^[A-Za-z0-9+]+|[YW]\^[A-Za-z0-9+]+|[YW])"
    r"|(?P<b1>[YW]\^[A-Za-z0-9+]+|[YW])(?P<b2>[XZ]\^[A-Za-z0-9+]+)"
    r")"
)


def _split_genotype_tokens(raw: str) -> list[str]:
    """Tokenize autosomal (`Aa`, `A_`), multi-locus (`AaBb`), and sex-linked (`X^BX^b`, `Z^BW`) genotypes."""
    s = _strip_latex_wrappers(raw).replace(" ", "")
    s = re.sub(r"\^\{([^{}]+)\}", r"^\1", s)
    if not s:
        return []

    tokens: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        m_sex = _SEX_PAIR_RE.match(s[i:])
        if m_sex:
            p1 = m_sex.group("a1") or m_sex.group("b1")
            p2 = m_sex.group("a2") or m_sex.group("b2")
            tokens.append(_canonical_sex_pair(p1, p2))
            i += len(m_sex.group(0))
            continue
        if i + 1 < n and s[i].isalpha() and s[i + 1] == "_":
            tokens.append(f"{s[i]}_")
            i += 2
            continue
        if i + 1 < n and s[i].isalpha() and s[i + 1].isalpha() and s[i].lower() == s[i + 1].lower():
            tokens.append(_canonical_pair(s[i], s[i + 1]))
            i += 2
            continue
        return []
    return tokens


def _normalize_genotype(raw: str) -> str | None:
    """Canonicalize autosomal (`aA`->`Aa`, `bBAa`->`AaBb`, `A_bb`), wildcard, and sex-linked (`X^bX^B`, `WZ^B`, `Y^BX^b`) genotypes."""
    tokens = _split_genotype_tokens(raw)
    if not tokens:
        return None
    sex_toks = [t for t in tokens if "^" in t]
    auto_toks = sorted((t for t in tokens if "^" not in t), key=lambda x: x[0].lower())
    return "".join(auto_toks + sex_toks)


def _parse_genotype_set_or_cross(raw: str) -> tuple[str, Any] | None:
    """Parse unordered cross `P1 × P2` or multi-genotype set `'A_bb 和 aaB_'`."""
    s = _strip_latex_wrappers(raw)
    if not s or "；" in s or ";" in s:
        return None

    # Unordered cross: P1 × P2 (skip if explicit sex labels ♂/♀ distinguish parent sex)
    if "♂" not in s and "♀" not in s:
        cross_parts = re.split(r"\s*(?:×|\\times|\s+[xX*]\s+)\s*", s)
        if len(cross_parts) == 2 and all(cross_parts):
            g1 = _normalize_genotype(cross_parts[0])
            g2 = _normalize_genotype(cross_parts[1])
            if g1 is not None and g2 is not None:
                return ("cross", tuple(sorted((g1, g2))))

    # Multi-genotype set: 'A_bb 和 aaB_' / 'aaB_、A_bb'
    if any(sep in s for sep in ("和", "与", "、", ",", "，")):
        parts = [p.strip() for p in re.split(r"\s*(?:和|与|、|,|，)\s*", s) if p.strip()]
        if len(parts) >= 2:
            gs: list[str] = []
            for part in parts:
                g = _normalize_genotype(part)
                if g is None:
                    return None
                gs.append(g)
            return ("set", Counter(gs))
    return None


def _is_genotype_lethal(g: str, lethal_genotypes: set[str]) -> bool:
    """Locus-aware lethal genotype check (never `lg in g` raw substring across loci!)."""
    if g in lethal_genotypes:
        return True
    g_loci = _split_genotype_tokens(g)
    if not g_loci:
        g_loci = [g[i : i + 2] for i in range(0, len(g), 2)]
    g_set = set(g_loci)
    for lg in lethal_genotypes:
        lg_toks = _split_genotype_tokens(lg)
        if not lg_toks:
            continue
        if len(lg_toks) == 1:
            if lg_toks[0] in g_set:
                return True
        elif len(lg_toks) <= len(g_loci) and all(t in g_set for t in lg_toks):
            return True
    return False


# ---------------------------------------------------------------------------
# Public Solvers (Existing Upgraded + 12 New Deterministic Solvers)
# ---------------------------------------------------------------------------


def solve_punnett_fractions(
    p1: str,
    p2: str,
    *,
    lethal_genotypes: set[str] | None = None,
    gamete_viability_male: dict[str, Fraction] | None = None,
    gamete_viability_female: dict[str, Fraction] | None = None,
) -> dict[str, Fraction]:
    """Exact pure-`Fraction` Punnett solver for 1-3 autosomal loci, with locus-safe lethal & gamete viability."""
    loci1 = _split_loci(p1)
    loci2 = _split_loci(p2)
    if not loci1 or len(loci1) != len(loci2):
        return {}

    def _gamete_weights(
        alleles: tuple[str, str], viab: dict[str, Fraction] | None
    ) -> dict[str, Fraction]:
        raw_w: dict[str, Fraction] = {}
        for al in alleles:
            w = Fraction(viab.get(al, 1)) if viab else Fraction(1)
            if w > 0:
                raw_w[al] = raw_w.get(al, Fraction(0)) + w
        tot = sum(raw_w.values(), Fraction(0))
        if tot <= 0:
            return {}
        return {al: w / tot for al, w in raw_w.items()}

    dist: dict[str, Fraction] = {"": Fraction(1)}
    for (a1, a2), (b1, b2) in zip(loci1, loci2, strict=True):
        w1 = _gamete_weights((a1, a2), gamete_viability_male)
        w2 = _gamete_weights((b1, b2), gamete_viability_female)
        if not w1 or not w2:
            return {}
        locus_probs: dict[str, Fraction] = {}
        for ga, pa in w1.items():
            for gb, pb in w2.items():
                cg = _canonical_pair(ga, gb)
                locus_probs[cg] = locus_probs.get(cg, Fraction(0)) + pa * pb

        next_dist: dict[str, Fraction] = {}
        for prefix, p_prob in dist.items():
            for geno, g_prob in locus_probs.items():
                key = prefix + geno
                next_dist[key] = next_dist.get(key, Fraction(0)) + p_prob * g_prob
        dist = next_dist

    if lethal_genotypes:
        surviving = {g: p for g, p in dist.items() if not _is_genotype_lethal(g, lethal_genotypes)}
        total = sum(surviving.values(), Fraction(0))
        if total > 0:
            return {g: p / total for g, p in surviving.items()}
        return {}
    return dist


def solve_selfing_vs_random(
    population: dict[str, Fraction],
    *,
    male_pop: dict[str, Fraction] | None = None,
    female_pop: dict[str, Fraction] | None = None,
) -> tuple[dict[str, Fraction], dict[str, Fraction]]:
    """Return `(selfing_offspring_dist, random_mating_offspring_dist)` using exact `Fraction`."""
    self_dist: dict[str, Fraction] = {}

    def _pool_alleles(pop: dict[str, Fraction]) -> dict[str, Fraction]:
        af: dict[str, Fraction] = {}
        tot = sum(pop.values(), Fraction(0))
        if tot <= 0:
            return af
        for geno, freq in pop.items():
            norm_g = _normalize_genotype(geno) or geno
            if len(norm_g) != 2:
                continue
            w = freq / tot
            af[norm_g[0]] = af.get(norm_g[0], Fraction(0)) + w * Fraction(1, 2)
            af[norm_g[1]] = af.get(norm_g[1], Fraction(0)) + w * Fraction(1, 2)
        return af

    tot_pop = sum(population.values(), Fraction(0))
    if tot_pop > 0:
        for geno, freq in population.items():
            norm_g = _normalize_genotype(geno) or geno
            if len(norm_g) != 2:
                continue
            cross = solve_punnett_fractions(norm_g, norm_g)
            w = freq / tot_pop
            for cg, cp in cross.items():
                self_dist[cg] = self_dist.get(cg, Fraction(0)) + w * cp

    male_af = _pool_alleles(male_pop) if male_pop else _pool_alleles(population)
    female_af = _pool_alleles(female_pop) if female_pop else _pool_alleles(population)

    rand_dist: dict[str, Fraction] = {}
    for a1, f1 in male_af.items():
        for a2, f2 in female_af.items():
            cg = _canonical_pair(a1, a2)
            rand_dist[cg] = rand_dist.get(cg, Fraction(0)) + f1 * f2
    return self_dist, rand_dist


def count_multi_allele_genotypes(n_alleles: int, *, self_incompat: bool = False) -> int:
    """Count distinct diploid genotypes for `n_alleles` (`n(n+1)/2` normal vs `n(n-1)/2` self-incompatible)."""
    if n_alleles <= 0:
        return 0
    if self_incompat:
        return n_alleles * (n_alleles - 1) // 2
    return n_alleles * (n_alleles + 1) // 2


def solve_hardy_weinberg_carrier(q: Fraction) -> Fraction:
    """Conditional probability `P(Aa | normal) = 2pq / (p^2 + 2pq) = 2q / (1 + q)`."""
    return (2 * q) / (1 + q)


def solve_allele_freq_from_counts(
    aa_dom: int,
    aa_het: int,
    aa_rec: int,
    *,
    x_linked: bool = False,
    male_dom: int = 0,
    male_rec: int = 0,
) -> dict[str, Fraction]:
    """Compute exact allele frequencies `(p, q)` from genotype counts (autosomal `2N` or X-linked `2N_f + N_m`)."""
    if x_linked:
        total = 2 * (aa_dom + aa_het + aa_rec) + male_dom + male_rec
        if total <= 0:
            return {"p": Fraction(0), "q": Fraction(0)}
        p = Fraction(2 * aa_dom + aa_het + male_dom, total)
    else:
        total = 2 * (aa_dom + aa_het + aa_rec)
        if total <= 0:
            return {"p": Fraction(0), "q": Fraction(0)}
        p = Fraction(2 * aa_dom + aa_het, total)
    q = Fraction(1) - p
    return {"p": p, "q": q, "carrier_normal": solve_hardy_weinberg_carrier(q)}


_DIVISION_STAGES_MITOSIS = {
    "interphase_g1": (1, 0, 1),  # (chrom_mult, chromatid_mult, dna_mult) relative to 2n
    "interphase_g2": (1, 2, 2),
    "prophase": (1, 2, 2),
    "metaphase": (1, 2, 2),
    "anaphase": (2, 0, 2),
    "telophase": (1, 0, 1),
}

_DIVISION_STAGES_MEIOSIS_I = {
    "interphase_g1": (1, 0, 1),
    "interphase_g2": (1, 2, 2),
    "prophase": (1, 2, 2),
    "metaphase": (1, 2, 2),
    "anaphase": (1, 2, 2),
    "telophase": (Fraction(1, 2), 1, 1),
}

_DIVISION_STAGES_MEIOSIS_II = {
    "prophase": (Fraction(1, 2), 1, 1),
    "metaphase": (Fraction(1, 2), 1, 1),
    "anaphase": (1, 0, 1),
    "telophase": (Fraction(1, 2), 0, Fraction(1, 2)),
}

_MICROGRAPH_STAGE_ALIASES: dict[str, str] = {
    "有丝间期": "有丝间期",
    "有丝分裂间期": "有丝间期",
    "有丝前期": "有丝前期",
    "有丝分裂前期": "有丝前期",
    "有丝中期": "有丝中期",
    "有丝分裂中期": "有丝中期",
    "有丝后期": "有丝后期",
    "有丝分裂后期": "有丝后期",
    "有丝末期": "有丝末期",
    "有丝分裂末期": "有丝末期",
    "减i前期": "减I前期",
    "减数第一次分裂前期": "减I前期",
    "mi前期": "减I前期",
    "减i中期": "减I中期",
    "减数第一次分裂中期": "减I中期",
    "mi中期": "减I中期",
    "减i后期": "减I后期",
    "减i后": "减I后期",
    "减数第一次分裂后期": "减I后期",
    "mi后期": "减I后期",
    "减i末期": "减I末期",
    "减数第一次分裂末期": "减I末期",
    "mi末期": "减I末期",
    "减ii前期": "减II前期",
    "减数第二次分裂前期": "减II前期",
    "mii前期": "减II前期",
    "减ii中期": "减II中期",
    "减数第二次分裂中期": "减II中期",
    "mii中期": "减II中期",
    "减ii后期": "减II后期",
    "减ii后": "减II后期",
    "减数第二次分裂后期": "减II后期",
    "mii后期": "减II后期",
    "减ii末期": "减II末期",
    "减数第二次分裂末期": "减II末期",
    "mii末期": "减II末期",
}

_NONDISJUNCT_TABLE: dict[str, str] = {
    "X^BX^BY": "母方减II",
    "X^bX^bY": "母方减II",
    "X^BX^bY": "母方减I或父方减I",
    "X^bO": "父方减I或减II或母方减I或减II",
    "X^BY^B": "父方减I",
    "X^bYY": "父方减II",
    "X^BYY": "父方减II",
}


def solve_division_counts(
    two_n: int,
    division_type: Literal["mitosis", "meiosis_I", "meiosis_II"],
    stage: str,
    *,
    cycle_hours: dict[str, Fraction] | None = None,
    phase_counts: dict[str, int] | None = None,
    ploidy_spec: tuple[int, int] | None = None,
    stage_enum: str | None = None,
    nondisjunct_case: str | None = None,
) -> dict[str, Any]:
    """Deterministic solver for mitosis/meiosis chromosome/chromatid/DNA counts, cell cycle timing, somatic hybrids, micrographs, and nondisjunction."""
    table = {
        "mitosis": _DIVISION_STAGES_MITOSIS,
        "meiosis_I": _DIVISION_STAGES_MEIOSIS_I,
        "meiosis_II": _DIVISION_STAGES_MEIOSIS_II,
    }.get(division_type, _DIVISION_STAGES_MITOSIS)
    c_mult, cm_mult, d_mult = table.get(stage, (1, 0, 1))
    chromosomes = int(two_n * c_mult)
    chromatids = int(two_n * cm_mult)
    nuclear_dna = int(two_n * d_mult)
    homolog_pairs = (
        two_n // 2 if division_type in ("mitosis", "meiosis_I") and stage != "telophase" else 0
    )
    tetrads = (
        two_n // 2 if division_type == "meiosis_I" and stage in ("prophase", "metaphase") else 0
    )

    out: dict[str, Any] = {
        "chromosomes": chromosomes,
        "chromatids": chromatids,
        "nuclear_dna": nuclear_dna,
        "homolog_pairs": homolog_pairs,
        "tetrads": tetrads,
    }
    if cycle_hours and phase_counts:
        total_cells = sum(phase_counts.values())
        total_t = sum(cycle_hours.values(), Fraction(0))
        if total_cells > 0 and total_t > 0:
            out["phase_hours"] = {
                k: total_t * Fraction(v, total_cells) for k, v in phase_counts.items()
            }
    if ploidy_spec is not None:
        out["hybrid_chromosomes"] = ploidy_spec[0] + ploidy_spec[1]
    if stage_enum is not None:
        key = re.sub(r"\s+", "", stage_enum).lower()
        out["canonical_stage"] = _MICROGRAPH_STAGE_ALIASES.get(key, "")
    if nondisjunct_case is not None:
        out["nondisjunct_origin"] = _NONDISJUNCT_TABLE.get(nondisjunct_case.strip(), "")
    return out


def solve_peptide_stoich(
    n_aa: int,
    chains: int,
    cyclic: bool = False,
    disulfide: int = 0,
    avg_mw: int = 128,
    r_n: int = 0,
    r_o: int = 0,
    r_h: int = 0,
    cut_positions: list[int] | None = None,
    removed_indices: list[int] | None = None,
    include_stop_codon: bool = False,
) -> dict[str, int]:
    """Deterministic dehydration condensation, H/N/O conservation, peptidase cleavage, and 6:3:1 coding ratios."""
    bonds = n_aa if cyclic else max(0, n_aa - chains)
    water = bonds
    mw = n_aa * avg_mw - 18 * water - 2 * disulfide
    total_n = n_aa + r_n
    total_o = n_aa + (0 if cyclic else chains) + r_o
    total_h = 4 * n_aa + r_h - 2 * water - 2 * disulfide
    min_amino = 0 if cyclic else chains
    min_carboxyl = 0 if cyclic else chains

    mrna_min = 3 * (n_aa + (1 if include_stop_codon else 0))
    dna_min = 2 * mrna_min

    out: dict[str, int] = {
        "bonds": bonds,
        "water": water,
        "mw": mw,
        "total_n": total_n,
        "total_o": total_o,
        "total_h": total_h,
        "min_amino": min_amino,
        "min_carboxyl": min_carboxyl,
        "mrna_min": mrna_min,
        "dna_min": dna_min,
    }

    if cut_positions is not None or removed_indices is not None:
        broken_bonds: set[int] = set()
        if cut_positions:
            for pos in cut_positions:
                if 1 <= pos < n_aa:
                    broken_bonds.add(pos)
        if removed_indices:
            rem_set = set(removed_indices)
            for idx in rem_set:
                if idx > 1:
                    broken_bonds.add(idx - 1)
                if idx < n_aa:
                    broken_bonds.add(idx)
            kept = [i for i in range(1, n_aa + 1) if i not in rem_set]
        else:
            kept = list(range(1, n_aa + 1))

        # Count contiguous segments remaining
        segments = 0
        prev = None
        for idx in kept:
            if prev is None or idx != prev + 1 or prev in broken_bonds:
                segments += 1
            prev = idx

        water_consumed = len(broken_bonds)
        out["broken_bonds"] = water_consumed
        out["water_consumed"] = water_consumed
        out["resulting_peptides"] = segments
        out["o_increase"] = water_consumed
        out["h_increase"] = 2 * water_consumed
    return out


def solve_resp_liquid_drop(
    d_naoh_left: Fraction,
    d_water_right: Fraction,
    d_dead_ctrl_right: Fraction = Fraction(0),
    substrate: Literal["glucose", "lipid"] = "glucose",
) -> dict[str, Any]:
    """Solve sealed dual-flask droplet shift with dead-seed physical correction & RQ<1 lipid guard."""
    o2_corr = Fraction(d_naoh_left) + Fraction(d_dead_ctrl_right)
    net_corr = Fraction(d_water_right) - Fraction(d_dead_ctrl_right)
    co2_corr = o2_corr + net_corr

    if o2_corr == 0:
        return {
            "o2": o2_corr,
            "co2": co2_corr,
            "rq": None,
            "pure_anaerobic": True,
            "g_aer": Fraction(0),
            "g_anaer": co2_corr / 2,
            "ratio_aer_anaer": None,
        }

    rq = co2_corr / o2_corr
    if substrate == "lipid" or rq < 1:
        return {
            "o2": o2_corr,
            "co2": co2_corr,
            "rq": rq,
            "pure_anaerobic": False,
            "lipid_dominant": rq < 1,
            "g_aer": None,
            "g_anaer": None,
            "ratio_aer_anaer": None,
        }

    g_aer = o2_corr / 6
    g_anaer = (co2_corr - o2_corr) / 2
    ratio = (g_aer / g_anaer) if g_anaer > 0 else None
    return {
        "o2": o2_corr,
        "co2": co2_corr,
        "rq": rq,
        "pure_anaerobic": False,
        "lipid_dominant": False,
        "g_aer": g_aer,
        "g_anaer": g_anaer,
        "ratio_aer_anaer": ratio,
    }


_CALVIN_LIGHT_TABLE: dict[str, dict[str, str]] = {
    "light_off": {"C3": "up", "C5": "down", "ATP": "down", "NADPH": "down"},
    "light_on": {"C3": "down", "C5": "up", "ATP": "up", "NADPH": "up"},
    "co2_drop": {"C3": "down", "C5": "up", "ATP": "up", "NADPH": "up"},
    "co2_rise": {"C3": "up", "C5": "down", "ATP": "down", "NADPH": "down"},
    "mg_def": {"comp_shift": "right", "sat_shift": "down_left"},
    "temp_drop": {"comp_shift": "left", "sat_shift": "down_left"},
    "co2_enrich": {"comp_shift": "left", "sat_shift": "up_right"},
}


_SHIFT_SPECIES_RE = re.compile(
    r"^(?:c_?\{?3\}?|c_?\{?5\}?|atp|nadph|\[h\]|光补偿点|光饱和点|补偿点|饱和点)(?:含量|浓度|水平)?",
    re.I,
)


def _norm_shift_token(val: str) -> str:
    s = _strip_latex_wrappers(val or "")
    s = re.sub(r"[\s]+", "", s).lower()
    s = _SHIFT_SPECIES_RE.sub("", s)
    if s in ("↑", "up", "上升", "升高", "增多", "增加", "变大", "右移", "right", "→"):
        if s in ("右移", "right", "→"):
            return "right"
        return "up"
    if s in ("↓", "down", "下降", "降低", "减少", "减小", "变小", "左移", "left", "←"):
        if s in ("左移", "left", "←"):
            return "left"
        return "down"
    if "左下" in s or "down_left" in s or "↙" in s:
        return "down_left"
    if "右上" in s or "up_right" in s or "↗" in s:
        return "up_right"
    if "左" in s:
        return "left"
    if "右" in s:
        return "right"
    return s


def verify_calvin_and_light_shift(event: str, answer_vec: dict[str, str]) -> StemVerifyResult:
    """Deterministic causal truth table for Calvin C3/C5 & light curve shifts."""
    expected_vec = _CALVIN_LIGHT_TABLE.get(event)
    if expected_vec is None:
        return _sv_fail("hb_photo_c3_c5_shift_err", details=f"未知光合扰动事件: {event}")

    is_light_curve = "comp_shift" in expected_vec
    fail_code = "hb_light_comp_sat_shift" if is_light_curve else "hb_photo_c3_c5_shift_err"

    for key, exp_dir in expected_vec.items():
        if key not in answer_vec:
            continue
        act_dir = _norm_shift_token(answer_vec[key])
        if act_dir != exp_dir:
            return _sv_fail(
                fail_code,
                details=f"{event} 下 {key} 变化方向应为 {exp_dir}，实际为 {answer_vec[key]}。",
                expected_answer=str(expected_vec),
            )
    if not any(k in answer_vec for k in expected_vec):
        return _sv_fail(fail_code, details="未提供有效的方向向量字段。")
    return _sv_ok("光合暗反应/光曲线变化方向完全正确。", str(expected_vec), str(answer_vec))


def solve_epistasis_testcross(
    f2_ratio: tuple[int, ...],
    *,
    linkage_r: Fraction | None = None,
    system: Literal["XY", "ZW", "sex_inf"] = "XY",
    n_alleles: int | None = None,
    self_incompat: bool = False,
) -> dict[str, Any]:
    """Decompose sum-16 epistasis F2 ratios into 9:3:3:1 blocks, compute testcross ratios, linkage gametes, and multi-allele counts."""
    out: dict[str, Any] = {"system": system}

    if n_alleles is not None:
        out["multi_allele_genotypes"] = count_multi_allele_genotypes(
            n_alleles, self_incompat=self_incompat
        )

    if linkage_r is not None:
        r = Fraction(linkage_r)
        out["gamete_freqs"] = (
            (1 - r) / 2,
            (1 - r) / 2,
            r / 2,
            r / 2,
        )

    if f2_ratio and sum(f2_ratio) == 16:
        # Canonical 9:3:3:1 block decomposition
        # Each F2 phenotype cluster corresponds to a subset of {9(A_B_), 3(A_bb), 3(aaB_), 1(aabb)}
        # whose counts in the testcross AaBb x aabb are {1(AaBb), 1(Aabb), 1(aaBb), 1(aabb)}.
        blocks = [("A_B_", 9, 1), ("A_bb", 3, 1), ("aaB_", 3, 1), ("aabb", 1, 1)]
        used = [False, False, False, False]
        clusters: list[tuple[list[str], int]] = []

        def _backtrack(idx: int) -> bool:
            if idx == len(f2_ratio):
                return all(used)
            target = f2_ratio[idx]
            # Find subsets of unused blocks summing to target
            for mask in range(1, 16):
                if any(used[j] for j in range(4) if (mask >> j) & 1):
                    continue
                s = sum(blocks[j][1] for j in range(4) if (mask >> j) & 1)
                if s == target:
                    for j in range(4):
                        if (mask >> j) & 1:
                            used[j] = True
                    names = [blocks[j][0] for j in range(4) if (mask >> j) & 1]
                    tc_cnt = sum(blocks[j][2] for j in range(4) if (mask >> j) & 1)
                    clusters.append((names, tc_cnt))
                    if _backtrack(idx + 1):
                        return True
                    clusters.pop()
                    for j in range(4):
                        if (mask >> j) & 1:
                            used[j] = False
            return False

        if _backtrack(0):
            tc_counts = [c[1] for c in clusters]
            out["clusters"] = [c[0] for c in clusters]
            out["testcross_ratio"] = ":".join(str(x) for x in tc_counts)
            # True-breeding homozygotes in F2: AABB(1), AAbb(1), aaBB(1), aabb(1)
            out["homozygote_frac"] = Fraction(4, 16)
    return out


def solve_replication_and_isotope(
    n_rounds: int,
    base_m: int,
    *,
    single_ratio: Fraction | None = None,
    gc_pct: Fraction | None = None,
    bp_len: int | None = None,
    circular: bool = False,
    two_n: int = 4,
    mitosis_n: int = 1,
    meiosis_after: bool = False,
    count_scope: Literal["single_cell_4", "all_8"] = "single_cell_4",
) -> dict[str, Any]:
    """Solve semiconservative replication, free dNTPs, strand ratios, DNA topology, and isotope division bounds."""
    total_dna = 2**n_rounds
    labeled_dna = 2
    labeled_mol_frac = Fraction(labeled_dna, total_dna)
    labeled_strand_frac = Fraction(2, 2 ** (n_rounds + 1))
    dntp_total = (total_dna - 1) * base_m
    dntp_nth = (2 ** (n_rounds - 1)) * base_m if n_rounds >= 1 else 0

    out: dict[str, Any] = {
        "total_dna": total_dna,
        "labeled_dna": labeled_dna,
        "labeled_mol_frac": labeled_mol_frac,
        "labeled_strand_frac": labeled_strand_frac,
        "dntp_total": dntp_total,
        "dntp_nth": dntp_nth,
    }
    if single_ratio is not None and single_ratio > 0:
        out["comp_single_ratio"] = Fraction(1) / Fraction(single_ratio)
    if bp_len is not None and bp_len > 0:
        out["diversity"] = 4**bp_len
        out["free_phosphates"] = 0 if circular else 2
        out["phosphodiester_bonds"] = 2 * bp_len if circular else 2 * bp_len - 2
        if gc_pct is not None:
            gc_pairs = int(bp_len * Fraction(gc_pct))
            at_pairs = bp_len - gc_pairs
            out["h_bonds"] = 2 * at_pairs + 3 * gc_pairs

    n_pairs = max(1, two_n // 2)
    if meiosis_after:
        if count_scope == "all_8":
            out["labeled_cell_range"] = [4, 8] if n_pairs >= 2 else [4, 4]
        else:
            out["labeled_cell_range"] = [2, 4] if n_pairs >= 2 else [2, 2]
    elif mitosis_n >= 2:
        out["labeled_cell_range"] = [2, 4] if two_n >= 2 else [2, 2]
    else:
        out["labeled_cell_range"] = [2, 2]
    return out


def simulate_galvanometer(
    electrodes: tuple[float, float],
    stim_pos: float,
    synapses: list[tuple[float, Literal["R", "L"]]] | None = None,
    electrode_mode: Literal["both_outer", "one_inner_one_outer"] = "both_outer",
) -> dict[str, Any]:
    """Deterministic 1D axon/synapse impulse simulator for galvanometer deflection counts & directions."""
    e_left, e_right = electrodes
    syns = synapses or []

    def _can_reach(target: float) -> bool:
        lo, hi = min(stim_pos, target), max(stim_pos, target)
        moving_right = target > stim_pos
        for syn_pos, syn_dir in syns:
            if lo < syn_pos < hi or syn_pos == target or syn_pos == stim_pos:
                if moving_right and syn_dir == "L":
                    return False
                if (not moving_right) and syn_dir == "R":
                    return False
        return True

    if electrode_mode == "one_inner_one_outer":
        # Inner electrode is electrodes[1] (or reachable active recording electrode)
        reach_1 = _can_reach(e_left)
        reach_2 = _can_reach(e_right)
        count = 1 if (reach_1 or reach_2) else 0
        return {
            "deflections": count,
            "directions": ["反偏越零"] if count == 1 else [],
            "reach": (reach_1, reach_2),
        }

    r_l = _can_reach(e_left)
    r_r = _can_reach(e_right)
    t_l = abs(e_left - stim_pos) if r_l else None
    t_r = abs(e_right - stim_pos) if r_r else None

    if t_l is not None and t_r is not None:
        if t_l == t_r:
            return {"deflections": 0, "directions": [], "reach": (True, True)}
        if t_l < t_r:
            return {"deflections": 2, "directions": ["左", "右"], "reach": (True, True)}
        return {"deflections": 2, "directions": ["右", "左"], "reach": (True, True)}
    if t_l is not None:
        return {"deflections": 1, "directions": ["左"], "reach": (True, False)}
    if t_r is not None:
        return {"deflections": 1, "directions": ["右"], "reach": (False, True)}
    return {"deflections": 0, "directions": [], "reach": (False, False)}


def solve_trophic_energy(
    ingestion: Fraction | None,
    feces: Fraction | None,
    resp: Fraction | None,
    chain_links: int,
    direction: Literal["up", "down"],
    mode: Literal["max", "min"],
    feed_input: Fraction = Fraction(0),
) -> Fraction:
    """Exact trophic assimilation (`ingestion - feces + feed_input`) & 10%..20% transfer bounds."""
    base = Fraction(0)
    if ingestion is not None:
        base = Fraction(ingestion) - Fraction(feces or 0) + Fraction(feed_input)
    elif resp is not None:
        base = Fraction(resp) + Fraction(feed_input)
    else:
        base = Fraction(feed_input)

    eff_low = Fraction(1, 10)
    eff_high = Fraction(1, 5)
    if direction == "up":
        # Energy reaching top consumer from producer: max uses 20%, min uses 10%
        eff = eff_high if mode == "max" else eff_low
        return base * (eff**chain_links)
    # direction == "down": producer energy required to support consumer: max uses 10%, min uses 20%
    eff = eff_low if mode == "max" else eff_high
    return base / (eff**chain_links)


def solve_microbe_count(
    plate_counts: list[int],
    volume_ml: Fraction,
    dilution_factor: int,
    hemocytometer: Literal["16x25", "25x16"] | None = None,
    counted_cells: int = 0,
) -> dict[str, Fraction]:
    """Plate dilution count (filtering 30<=c<=300) & hemocytometer 16x25 (4e4*M) vs 25x16 (5e4*M)."""
    out: dict[str, Fraction] = {}
    valid = [c for c in plate_counts if 30 <= c <= 300]
    if valid and volume_ml > 0:
        avg = Fraction(sum(valid), len(valid))
        out["cfu_per_ml"] = (avg / Fraction(volume_ml)) * Fraction(dilution_factor)
    if hemocytometer == "16x25":
        # 4 corner middle squares = 100 / 400 small squares -> factor 4 * 10^4
        out["cells_per_ml"] = Fraction(counted_cells) * Fraction(40000) * Fraction(dilution_factor)
    elif hemocytometer == "25x16":
        # 5 middle squares = 80 / 400 small squares -> factor 5 * 10^4
        out["cells_per_ml"] = Fraction(counted_cells) * Fraction(50000) * Fraction(dilution_factor)
    return out


def _rev_comp_dna(seq_5to3: str) -> str:
    comp = {"A": "T", "T": "A", "C": "G", "G": "C"}
    clean = re.sub(r"[^ATCGatcg]", "", seq_5to3 or "").upper()
    return "".join(comp[b] for b in reversed(clean) if b in comp)


def solve_pcr_and_primer(
    n_cycles: int,
    n0: int = 1,
    base_m: int = 0,
    primer_bases: tuple[int, int] = (0, 0),
    template_mode: Literal["long_genomic", "exact_target"] = "long_genomic",
    target_region_only: bool = False,
    deduct_primer_bases: bool = False,
    top_5to3: str = "",
    enzyme_site_5: str = "",
) -> dict[str, Any]:
    """Solve PCR exponential counts, exact_target vs long_genomic dNTP boundaries, and 5'->3' primer design."""
    total_dna = n0 * (2**n_cycles)
    if template_mode == "exact_target":
        target_len = total_dna
    else:
        target_len = n0 * max(0, (2**n_cycles) - 2 * n_cycles)
    cum_primers = n0 * ((2 ** (n_cycles + 1)) - 2)
    round_n_primers = n0 * (2**n_cycles) if n_cycles >= 1 else 0

    dntp_free: int | None = None
    if base_m > 0 and (template_mode == "exact_target" or target_region_only):
        eff_m = base_m - (primer_bases[0] + primer_bases[1]) if deduct_primer_bases else base_m
        dntp_free = n0 * ((2**n_cycles) - 1) * max(0, eff_m)

    _site_str = str(enzyme_site_5 or "").strip().replace("′", "'").replace("’", "'")
    out: dict[str, Any] = {
        "total_dna": total_dna,
        "target_len": target_len,
        "cum_primers": cum_primers,
        "round_n_primers": round_n_primers,
        "dntp_free": dntp_free,
        "site_placement_valid": not ("3'" in _site_str and not _site_str.startswith("5'")),
    }
    if top_5to3:
        clean_top = re.sub(r"[^ATCGatcg]", "", top_5to3).upper()
        site = re.sub(r"[^ATCGatcg]", "", enzyme_site_5).upper()
        # Upstream primer matches 5' end of sense (top 5'->3') strand; downstream is rev-comp of 3' end
        k = min(6, len(clean_top))
        fwd = f"5'-{site}{clean_top[:k]}-3'"
        rev = f"5'-{site}{_rev_comp_dna(clean_top[-k:])}-3'"
        out["forward_primer"] = fwd
        out["reverse_primer"] = rev
    return out


def solve_plasmid_digest_and_gel(
    plasmid_len: int,
    sites: dict[str, list[int]],
    insert_len: int,
    chosen_enzymes: list[str],
    markers: dict[str, tuple[int, int]],
    *,
    enzyme_overhangs: dict[str, str] | None = None,
    reporter_type: Literal["antibiotic", "lacZ", "GFP"] = "antibiotic",
    promoter_pos: int | None = None,
    sense_dir: Literal["CW", "CCW"] = "CW",
    gene_range: tuple[int, int] | None = None,
    ori_range: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """Solve plasmid double-digest validity, isoschizomers, marker phenotypes, and descending gel bands."""
    cuts: list[int] = []
    for enz in chosen_enzymes:
        cuts.extend(sites.get(enz, []))

    def _in_range(pos: int, rng: tuple[int, int] | None) -> bool:
        if rng is None:
            return False
        if rng[1] - rng[0] >= plasmid_len:
            return True
        p = pos % plasmid_len
        s = rng[0] % plasmid_len
        e = rng[1] % plasmid_len
        if s <= e:
            return s <= p <= e
        return p >= s or p <= e

    destroys_ori = any(_in_range(c, ori_range) for c in cuts)
    destroys_gene = any(_in_range(c, gene_range) for c in cuts)

    same_overhang = len(chosen_enzymes) < 2
    if not same_overhang and enzyme_overhangs:
        ohs = [enzyme_overhangs.get(e, e) for e in chosen_enzymes]
        if len(set(ohs)) < len(chosen_enzymes):
            same_overhang = True

    surviving_markers: dict[str, bool] = {}
    for m_name, m_rng in markers.items():
        surviving_markers[m_name] = not any(_in_range(c, m_rng) for c in cuts)

    if reporter_type == "lacZ":
        phenotype = "white" if not surviving_markers.get("lacZ", True) else "blue"
    elif reporter_type == "GFP":
        phenotype = "non_fluorescent" if not surviving_markers.get("GFP", True) else "fluorescent"
    else:
        phenotype = ",".join(
            f"{k}:{'+' if v else '-'}" for k, v in sorted(surviving_markers.items())
        )

    # Compute digested fragment lengths (circular plasmid)
    uniq_cuts = sorted(set(c % plasmid_len for c in cuts))
    if not uniq_cuts:
        gel_bands = [plasmid_len]
    elif len(uniq_cuts) == 1:
        gel_bands = [plasmid_len]
    else:
        frags = [uniq_cuts[i + 1] - uniq_cuts[i] for i in range(len(uniq_cuts) - 1)] + [
            plasmid_len - uniq_cuts[-1] + uniq_cuts[0]
        ]
        gel_bands = sorted(frags, reverse=True)

    def _in_open_arc(pos: int, start: int, end: int) -> bool:
        if start < end:
            return start < pos < end
        return pos > start or pos < end

    backbone_arc: tuple[int, int] | None = None
    backbone_len: int | None = None
    if len(uniq_cuts) >= 2:
        arcs = [(uniq_cuts[i], uniq_cuts[(i + 1) % len(uniq_cuts)]) for i in range(len(uniq_cuts))]
        backbone_arc = max(arcs, key=lambda ab: (ab[1] - ab[0]) % plasmid_len)
        if ori_range is not None:
            ori_s = ori_range[0] % plasmid_len
            ori_e = ori_range[1] % plasmid_len
            ori_span = (ori_e - ori_s) % plasmid_len
            ori_mid = (ori_s + ori_span // 2) % plasmid_len
            for ab in arcs:
                if _in_open_arc(ori_mid, ab[0], ab[1]):
                    backbone_arc = ab
                    break
        backbone_len = (backbone_arc[1] - backbone_arc[0]) % plasmid_len

    forward_orientation_ok = True
    if promoter_pos is not None:
        if (
            len(uniq_cuts) < 2
            or same_overhang
            or destroys_ori
            or destroys_gene
            or backbone_arc is None
        ):
            forward_orientation_ok = False
        else:
            p_mod = promoter_pos % plasmid_len
            if p_mod in uniq_cuts:
                forward_orientation_ok = False
            else:
                forward_orientation_ok = _in_open_arc(p_mod, backbone_arc[0], backbone_arc[1])

    if len(gel_bands) >= 2 and insert_len > 0 and backbone_len is not None:
        recomb_bands_desc = [backbone_len + insert_len]
    else:
        recomb_bands_desc = gel_bands

    return {
        "valid_double_digest": (
            len(chosen_enzymes) >= 2
            and len(uniq_cuts) >= 2
            and not same_overhang
            and not destroys_ori
            and not destroys_gene
            and any(surviving_markers.values())
        ),
        "same_overhang": same_overhang,
        "destroys_ori": destroys_ori,
        "destroys_gene": destroys_gene,
        "surviving_markers": surviving_markers,
        "phenotype": phenotype,
        "gel_bands_desc": gel_bands,
        "recomb_bands_desc": sorted(recomb_bands_desc, reverse=True),
        "forward_orientation_ok": forward_orientation_ok,
        "sense_dir": sense_dir,
    }


_MARK_RECAPTURE_BIAS: dict[str, str] = {
    "tag_loss": "overestimate",
    "trap_shy": "overestimate",
    "predation_marked": "overestimate",
    "trap_happy": "underestimate",
    "equal_mortality": "unbiased",
}


def solve_mark_recapture(
    m_cap: int,
    n_recap: int,
    m_marked: int,
    bias_event: Literal["tag_loss", "trap_shy", "predation_marked", "trap_happy", "equal_mortality"]
    | None = None,
) -> dict[str, Any]:
    """Exact `Fraction` mark-recapture population estimator (zero `//` truncation) + bias truth table."""
    est = Fraction(m_cap * n_recap, m_marked)
    out: dict[str, Any] = {
        "estimate": est,
        "is_exact_int": est.denominator == 1,
        "rounded": int((est.numerator + est.denominator // 2) // est.denominator)
        if est.denominator != 1
        else est.numerator,
    }
    if bias_event is not None:
        out["bias"] = _MARK_RECAPTURE_BIAS.get(bias_event, "unbiased")
    return out


def solve_pedigree_cond_prob(
    parent_a_geno_dist: dict[str, Fraction],
    parent_b_geno_dist: dict[str, Fraction],
    mode: Literal["autosomal_rec", "autosomal_dom", "x_rec", "x_dom"],
    target_event: Literal[
        "carrier_given_normal", "affected", "affected_boy", "boy_affected", "affected_girl"
    ],
) -> Fraction:
    """Exact `Fraction` pedigree conditional probability (`affected_boy` vs `boy_affected` vs `carrier_given_normal`)."""

    def _norm_dist(d: dict[str, Fraction]) -> dict[str, Fraction]:
        tot = sum(d.values(), Fraction(0))
        return {k: v / tot for k, v in d.items()} if tot > 0 else {}

    pa = _norm_dist(parent_a_geno_dist)
    pb = _norm_dist(parent_b_geno_dist)

    if mode in ("autosomal_rec", "autosomal_dom"):
        offspring: dict[str, Fraction] = {}
        for ga, fa in pa.items():
            for gb, fb in pb.items():
                cross = solve_punnett_fractions(ga, gb)
                for cg, cp in cross.items():
                    offspring[cg] = offspring.get(cg, Fraction(0)) + fa * fb * cp
        if mode == "autosomal_rec":
            aff = offspring.get("aa", Fraction(0))
            norm = offspring.get("AA", Fraction(0)) + offspring.get("Aa", Fraction(0))
            if target_event == "carrier_given_normal":
                return offspring.get("Aa", Fraction(0)) / norm if norm > 0 else Fraction(0)
        else:
            aff = offspring.get("AA", Fraction(0)) + offspring.get("Aa", Fraction(0))
            norm = offspring.get("aa", Fraction(0))
            if target_event == "carrier_given_normal":
                return Fraction(0)
        if target_event == "affected":
            return aff
        if target_event == "boy_affected":
            return aff
        if target_event in ("affected_boy", "affected_girl"):
            return aff * Fraction(1, 2)
        return Fraction(0)

    # X-linked: parent_a is mother (X^AX^a etc), parent_b is father (X^AY etc)
    # Gametes: mother yields X alleles, father yields X allele (1/2 -> girl) and Y (1/2 -> boy)
    _x_pat = re.compile(r"X\^(?:\{([^}]+)\}|([A-Za-z0-9+\-]+?))(?=X\^|Y|\s|$)")

    def _extract_x_alleles(geno: str) -> list[str]:
        return [f"X^{m1 or m2}" for m1, m2 in _x_pat.findall(geno.strip())]

    m_gametes: dict[str, Fraction] = {}
    for g, f in pa.items():
        toks = _extract_x_alleles(g)
        for t in toks:
            m_gametes[t] = m_gametes.get(t, Fraction(0)) + f * Fraction(1, 2)
    f_x: dict[str, Fraction] = {}
    for g, f in pb.items():
        toks = _extract_x_alleles(g)
        for t in toks:
            f_x[t] = f_x.get(t, Fraction(0)) + f

    def _is_rec_allele(x: str) -> bool:
        al = x.split("^", 1)[1].strip("{}")
        return al.islower()

    boy_aff = Fraction(0)
    girl_aff = Fraction(0)
    girl_carrier = Fraction(0)
    girl_norm = Fraction(0)
    for mg, mf in m_gametes.items():
        if mode == "x_rec":
            if _is_rec_allele(mg):
                boy_aff += mf
        else:
            if not _is_rec_allele(mg):
                boy_aff += mf
        for fg, ff in f_x.items():
            if mode == "x_rec":
                if _is_rec_allele(mg) and _is_rec_allele(fg):
                    girl_aff += mf * ff
                else:
                    girl_norm += mf * ff
                    if _is_rec_allele(mg) != _is_rec_allele(fg):
                        girl_carrier += mf * ff
            else:
                if (not _is_rec_allele(mg)) or (not _is_rec_allele(fg)):
                    girl_aff += mf * ff
                else:
                    girl_norm += mf * ff

    if target_event == "boy_affected":
        return boy_aff
    if target_event == "affected_boy":
        return boy_aff * Fraction(1, 2)
    if target_event == "affected_girl":
        return girl_aff * Fraction(1, 2)
    if target_event == "affected":
        return (boy_aff + girl_aff) * Fraction(1, 2)
    if target_event == "carrier_given_normal":
        return girl_carrier / girl_norm if girl_norm > 0 else Fraction(0)
    return Fraction(0)


# ---------------------------------------------------------------------------
# Strand, Polypeptide, Ratio, Mode & Rubric Checkers
# ---------------------------------------------------------------------------


def transcribe_dna_to_mrna(template_strand: str) -> str:
    """Transcribe a `3'->5'` DNA template strand to `5'->3'` mRNA (antiparallel!)."""
    s = re.sub(r"[^ATCGatcg]", "", template_strand or "").upper()
    pair = {"A": "U", "T": "A", "C": "G", "G": "C"}
    return "".join(pair[b] for b in s if b in pair)


def translate_mrna(mrna_5to3: str) -> list[str]:
    """Translate `5'->3'` mRNA starting at AUG until stop codon."""
    seq = re.sub(r"[^AUCGaucg]", "", mrna_5to3 or "").upper()
    start = seq.find("AUG")
    if start < 0:
        start = 0
    peptides: list[str] = []
    for i in range(start, len(seq) - 2, 3):
        codon = seq[i : i + 3]
        aa = CODON_TABLE.get(codon, "")
        if not aa or aa == "STOP":
            break
        peptides.append(aa)
    return peptides


def _parse_strand_with_dir(raw: str) -> tuple[str, str, str] | None:
    """Parse `'5'-AUG CCU-3''`, `'$5'\\text{-AUG CCU-}3'$'`, or `'5^{\\prime}-AUGCCU-3^{\\prime}'`."""
    s = _strip_latex_wrappers(raw)
    s = re.sub(r"\^\{?\\prime\}?", "'", s)
    s = s.replace("\\prime", "'").replace("’", "'").replace("′", "'")
    s = re.sub(r"\\(?:to|rightarrow)", "-", s).replace("→", "-")
    m = re.fullmatch(
        r"([35])\s*'?\s*[-–>]?\s*([AUCGTaucgt\s\-]+?)\s*[-–>]?\s*([35])\s*'?",
        s,
    )
    if not m:
        return None
    bases = re.sub(r"[\s\-]", "", m.group(2)).upper()
    if len(bases) < 3:
        return None
    return m.group(1), bases, m.group(3)


def _canonical_5to3(parsed: tuple[str, str, str]) -> str | None:
    l_dir, bases, r_dir = parsed
    if l_dir == "5" and r_dir == "3":
        return bases
    if l_dir == "3" and r_dir == "5":
        return bases[::-1]
    return None


def _parse_polypeptide(raw: str) -> list[str] | None:
    s = _strip_latex_wrappers(raw)
    parts = [p.strip() for p in re.split(r"[-–—,\s]+", s) if p.strip()]
    if len(parts) < 2:
        return None
    normed = [p.capitalize() for p in parts]
    if all(p in _VALID_AA_3 for p in normed):
        return normed
    return None


def _parse_labeled_or_unlabeled_ratio(
    raw: str,
) -> tuple[dict[str, Fraction] | None, list[Fraction] | None]:
    """Parse either `'2/3 Aa : 1/3 aa'` / `'2Aa:1aa'` (labeled dict) or `'9:3:3:1'` (numeric list)."""
    s = (raw or "").strip()
    if ":" not in s and "：" not in s:
        return None, None
    # Do not chop multi-clause Chinese sentences containing ':'
    if "；" in s or ";" in s:
        return None, None
    parts = [p.strip() for p in re.split(r"[:：]", s)]
    if not 2 <= len(parts) <= 64 or not all(parts):
        return None, None

    parsed_parts = [_parse_fraction_with_unit(p) for p in parts]
    if all(v is not None for v, _ in parsed_parts):
        vals = [v for v, _ in parsed_parts if v is not None]
        units = [_norm_bio_unit(u) for _, u in parsed_parts]
        if all(u == "" for u in units) or len(set(units)) == 1:
            return None, vals
        if all(u in _BIO_UNIT_SCALES for u in units):
            dims = {_BIO_UNIT_SCALES[u][0] for u in units}
            if len(dims) == 1:
                return None, [v * _BIO_UNIT_SCALES[u][1] for v, u in zip(vals, units, strict=True)]
        # Heterogeneous or incompatible units (e.g. '2mmol : 1', '2mmol : 1kb', '2只 : 1条'): do not strip into bare numbers
        return None, None

    labeled: dict[str, Fraction] = {}
    for part in parts:
        part_clean = _strip_latex_wrappers(part)
        part_clean = re.sub(
            r"\\(?:frac|dfrac|tfrac)\{([^{}]+)\}\{([^{}]+)\}",
            r"\1/\2",
            part_clean,
        ).strip()
        # Support '2/3 Aa', '2Aa', '1/3 X^BX^b' (optional space before genotype/word label)
        m1 = re.match(
            r"^([+-]?\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)?%?)\s*([A-Za-z_][A-Za-z0-9_\^\{\}]*)$",
            part_clean,
        )
        if not m1:
            m1 = re.match(r"^([+-]?\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)?%?)\s+(.+)$", part_clean)
        m2 = re.match(r"^(.+?)\s+([+-]?\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)?%?)$", part_clean)
        frac: Fraction | None = None
        label = ""
        if m1:
            frac = _parse_fraction(m1.group(1))
            label = m1.group(2).strip()
        elif m2:
            frac = _parse_fraction(m2.group(2))
            label = m2.group(1).strip()
        if frac is None or not label:
            return None, None
        norm_g = _normalize_genotype(label) or label
        labeled[norm_g] = labeled.get(norm_g, Fraction(0)) + frac
    return labeled, None


def _ratios_proportional(r1: list[Fraction], r2: list[Fraction]) -> bool:
    if len(r1) != len(r2) or any(x <= 0 for x in r1) or any(x <= 0 for x in r2):
        return False
    s1 = sum(r1)
    s2 = sum(r2)
    return all(a / s1 == b / s2 for a, b in zip(r1, r2, strict=True))


def _labeled_ratios_proportional(d1: dict[str, Fraction], d2: dict[str, Fraction]) -> bool:
    if set(d1.keys()) != set(d2.keys()) or not d1:
        return False
    s1 = sum(d1.values())
    s2 = sum(d2.values())
    if s1 <= 0 or s2 <= 0:
        return False
    return all(d1[k] / s1 == d2[k] / s2 for k in d1)


def _check_strand_or_translation(
    exp_s: str,
    ans_s: str,
    bare_checker: str,
    zh: bool,
) -> StemVerifyResult | None:
    pep_e = _parse_polypeptide(exp_s)
    pep_a = _parse_polypeptide(ans_s)
    se = _parse_strand_with_dir(exp_s)
    sa = _parse_strand_with_dir(ans_s)

    if pep_e is not None and pep_a is not None:
        if pep_e == pep_a:
            return _sv_ok("多肽氨基酸序列一致。", exp_s, ans_s)
        return _sv_fail(
            "hb_transcription_codon_mix",
            details="多肽氨基酸序列不匹配。",
            expected_answer=exp_s,
            zh=zh,
        )

    if pep_e is not None and sa is not None:
        c53 = _canonical_5to3(sa)
        if c53 and translate_mrna(c53) == pep_e:
            return _sv_ok("mRNA 序列翻译产物与参考多肽一致。", exp_s, ans_s)
        return _sv_fail(
            "hb_transcription_codon_mix",
            details="mRNA 翻译产物与参考多肽不一致。",
            expected_answer=exp_s,
            zh=zh,
        )

    if pep_a is not None and se is not None:
        c53 = _canonical_5to3(se)
        if c53 and translate_mrna(c53) == pep_a:
            return _sv_ok("多肽序列与参考 mRNA 翻译结果一致。", exp_s, ans_s)
        return _sv_fail(
            "hb_transcription_codon_mix",
            details="多肽序列与参考 mRNA 翻译结果不一致。",
            expected_answer=exp_s,
            zh=zh,
        )

    if se is not None and sa is not None:
        c53_e = _canonical_5to3(se)
        c53_a = _canonical_5to3(sa)
        if c53_e and c53_a:
            if c53_e == c53_a:
                return _sv_ok("核酸链碱基与 5'→3' 方向完全匹配。", exp_s, ans_s)
            if c53_e == c53_a[::-1]:
                return _sv_fail(
                    "hb_strand_dir_unreversed",
                    details="碱基序列与方向互为反向（未按反向平行原则标注 5'/3' 端）。",
                    expected_answer=exp_s,
                    zh=zh,
                )
            if ("T" in c53_a and "U" in c53_e) or ("U" in c53_a and "T" in c53_e):
                return _sv_fail(
                    "hb_dna_base_pair_swap",
                    details="DNA 使用 T 而 mRNA 使用 U，碱基 T/U 混用。",
                    expected_answer=exp_s,
                    zh=zh,
                )
            return _sv_fail(
                _CHECKER_TO_CODE.get(bare_checker, "hb_dna_base_pair_swap"),
                details="核酸链碱基配对错误。",
                expected_answer=exp_s,
                zh=zh,
            )

    return None


_PEDIGREE_MODE_ALIASES: dict[str, str] = {
    "ar": "常染色体隐性遗传",
    "常隐": "常染色体隐性遗传",
    "常染色体隐性": "常染色体隐性遗传",
    "常染色体隐性遗传": "常染色体隐性遗传",
    "autosomalrecessive": "常染色体隐性遗传",
    "ad": "常染色体显性遗传",
    "常显": "常染色体显性遗传",
    "常染色体显性": "常染色体显性遗传",
    "常染色体显性遗传": "常染色体显性遗传",
    "autosomaldominant": "常染色体显性遗传",
    "xr": "伴X染色体隐性遗传",
    "伴x隐": "伴X染色体隐性遗传",
    "伴x隐性": "伴X染色体隐性遗传",
    "伴x隐性遗传": "伴X染色体隐性遗传",
    "伴x染色体隐性遗传": "伴X染色体隐性遗传",
    "xlinkedrecessive": "伴X染色体隐性遗传",
    "xd": "伴X染色体显性遗传",
    "伴x显": "伴X染色体显性遗传",
    "伴x显性": "伴X染色体显性遗传",
    "伴x显性遗传": "伴X染色体显性遗传",
    "伴x染色体显性遗传": "伴X染色体显性遗传",
    "xlinkeddominant": "伴X染色体显性遗传",
    "yl": "伴Y染色体遗传",
    "伴y": "伴Y染色体遗传",
    "伴y遗传": "伴Y染色体遗传",
    "伴y染色体遗传": "伴Y染色体遗传",
    "显性遗传": "显性遗传",
    "隐性遗传": "隐性遗传",
}


def _norm_pedigree_mode(raw: str) -> str | None:
    s = re.sub(r"[\s\-]+", "", _strip_latex_wrappers(raw)).lower()
    return _PEDIGREE_MODE_ALIASES.get(s)


def _norm_pedigree_mode_set(raw: str) -> frozenset[str] | None:
    parts = [
        p.strip()
        for p in re.split(
            r"[,，;；、/&]|或者|以及|或|和|与|及|(?<![A-Za-z])(?:and|or)(?![A-Za-z])",
            _strip_latex_wrappers(raw),
            flags=re.IGNORECASE,
        )
        if p.strip()
    ]
    if not parts:
        return None
    modes = [_norm_pedigree_mode(p) for p in parts]
    if all(m is not None for m in modes):
        return frozenset(m for m in modes if m is not None)
    return None


def _check_pedigree_mode_answer(exp_raw: str, ans_raw: str, zh: bool) -> StemVerifyResult | None:
    # Support compound "mode；P1 × P2"
    if "；" in exp_raw or ";" in exp_raw:
        e_parts = [p.strip() for p in re.split(r"[；;]", exp_raw) if p.strip()]
        a_parts = [p.strip() for p in re.split(r"[；;]", ans_raw) if p.strip()]
        if len(e_parts) == 2 and len(a_parts) == 2:
            em = _norm_pedigree_mode_set(e_parts[0])
            am = _norm_pedigree_mode_set(a_parts[0])
            ec = _parse_genotype_set_or_cross(e_parts[1])
            ac = _parse_genotype_set_or_cross(a_parts[1])
            if em and am and ec and ac:
                if em == am and ec == ac:
                    return _sv_ok("遗传方式与亲本基因型组合完全匹配。", exp_raw, ans_raw)
                return _sv_fail(
                    "hb_sex_linked_pedigree",
                    details=f"遗传方式或亲本组合有误（期望 {e_parts[0]}；{e_parts[1]}）。",
                    expected_answer=exp_raw,
                    zh=zh,
                )
    em = _norm_pedigree_mode_set(exp_raw)
    am = _norm_pedigree_mode_set(ans_raw)
    if em and am:
        if em == am:
            return _sv_ok("系谱图遗传方式判别正确。", exp_raw, ans_raw)
        return _sv_fail(
            "hb_sex_linked_pedigree",
            details=f"系谱图遗传方式判别错误（期望 {exp_raw}，实际 {ans_raw}）。",
            expected_answer=exp_raw,
            zh=zh,
        )
    return None


def _check_action_potential_answer(exp_raw: str, ans_raw: str, zh: bool) -> StemVerifyResult | None:
    def _normalize_ap_english(text: str) -> str:
        t = text
        t = re.sub(r"\baction\s+potentials?\b", "动作电位", t, flags=re.I)
        t = re.sub(r"\bresting\s+potentials?\b", "静息电位", t, flags=re.I)
        t = re.sub(r"\bdepolarizations?\b", "去极化", t, flags=re.I)
        t = re.sub(r"\bfacilitated\s+diffusion\b", "协助扩散", t, flags=re.I)
        t = re.sub(r"\bpassive\s+transport\b", "被动运输", t, flags=re.I)
        t = re.sub(
            r"\b(?:(?:is|are)\s+not\s+(?:via\s+|by\s+|through\s+)?|(?:does|do)\s+not\s+(?:use|require|involve)\s+|not\s+(?:(?:via|by|through|using)\s+)?|without\s+|no\s+|non[-\s]?)active\s+transport\b",
            "非主动运输",
            t,
            flags=re.I,
        )
        t = re.sub(r"\bactive\s+transport\b", "主动运输", t, flags=re.I)
        t = re.sub(r"\bsimple\s+diffusion\b", "自由扩散", t, flags=re.I)
        t = re.sub(
            r"\b(?:without|no|does\s+not\s+(?:consume|require|use)|do\s+not\s+(?:consume|require|use)|not\s+consum(?:e|ing))\s+(?:direct\s+)?atp\b",
            "不消耗ATP",
            t,
            flags=re.I,
        )
        t = re.sub(r"\b(?:consumes?|requires?|uses?|needs?)\s+atp\b", "消耗ATP", t, flags=re.I)
        t = re.sub(r"\b(?:influx|inflow)\b", "内流", t, flags=re.I)
        t = re.sub(r"\b(?:efflux|outflow)\b", "外流", t, flags=re.I)
        t = re.sub(r"\bsodium\s+ions?\b", "Na+", t, flags=re.I)
        t = re.sub(r"\bpotassium\s+ions?\b", "K+", t, flags=re.I)
        t = re.sub(r"\bchloride\s+ions?\b", "Cl-", t, flags=re.I)
        t = re.sub(r"\brather\s+than\b|\binstead\s+of\b", "而不是", t, flags=re.I)
        t = re.sub(r"\band\b", "和", t, flags=re.I)
        t = re.sub(r"\bvia\b", "通过", t, flags=re.I)
        return t

    def _extract_ap_clause(cl: str) -> dict[str, Any]:
        cl_no_paren = re.sub(r"（[^）]*）|\([^)]*\)", "", cl)
        feats: dict[str, Any] = {}
        if "静息" in cl_no_paren:
            feats["role"] = "resting"
        elif "动作" in cl_no_paren or "上升支" in cl_no_paren or "去极化" in cl_no_paren:
            feats["role"] = "action"

        pol_hits: list[tuple[int, str]] = []
        for pat, label in (
            (r"内负外正|外正内负|膜外正[^，；]*膜内负|膜内负[^，；]*膜外正", "resting"),
            (r"内正外负|外负内正|膜内正[^，；]*膜外负|膜外负[^，；]*膜内正", "active"),
        ):
            for m in re.finditer(pat, cl):
                pol_hits.append((m.start(), label))
        if pol_hits:
            pol_hits.sort(key=lambda x: x[0])
            feats["polarity"] = tuple(lbl for _, lbl in pol_hits)

        ion_pat = re.compile(r"(Na\+|钠离子|K\+|钾离子|Cl-|氯离子)")
        dir_pat = re.compile(r"(内流|外流)")
        tokens: list[tuple[int, int, str, str]] = []
        ions_seen: set[str] = set()
        dirs_seen: set[str] = set()
        for m in ion_pat.finditer(cl):
            tok = m.group(1)
            canon_ion = (
                "Na+" if tok in ("Na+", "钠离子") else ("K+" if tok in ("K+", "钾离子") else "Cl-")
            )
            ions_seen.add(canon_ion)
            tokens.append((m.start(), m.end(), "ion", canon_ion))
        for m in dir_pat.finditer(cl):
            dirs_seen.add(m.group(1))
            tokens.append((m.start(), m.end(), "dir", m.group(1)))
        tokens.sort(key=lambda x: x[0])

        ion_dir_pairs: list[tuple[str, str]] = []
        pending_ions: list[str] = []
        pending_dirs: list[str] = []
        active_dirs: list[str] = []
        last_ion_end = -1
        for start, end, kind, val in tokens:
            if kind == "ion":
                if pending_dirs:
                    for d in pending_dirs:
                        ion_dir_pairs.append((val, d))
                    active_dirs = list(pending_dirs)
                    pending_dirs.clear()
                    pending_ions.clear()
                else:
                    gap = cl[last_ion_end:start] if last_ion_end >= 0 else ""
                    if active_dirs and re.fullmatch(r"[、和与及/]*", gap):
                        for d in active_dirs:
                            ion_dir_pairs.append((val, d))
                    elif pending_ions and re.fullmatch(r"[、和与及/]*", gap):
                        active_dirs.clear()
                        if val not in pending_ions:
                            pending_ions.append(val)
                    else:
                        active_dirs.clear()
                        pending_ions = [val]
                last_ion_end = end
            else:
                active_dirs.clear()
                if pending_ions:
                    for ion_name in pending_ions:
                        ion_dir_pairs.append((ion_name, val))
                    pending_ions.clear()
                else:
                    pending_dirs.append(val)

        if ions_seen:
            feats["ions"] = tuple(sorted(ions_seen))
        if dirs_seen:
            feats["dir"] = tuple(sorted(dirs_seen))
        if ion_dir_pairs:
            feats["ion_dirs"] = tuple(sorted(set(ion_dir_pairs)))

        if "协助扩散" in cl or "被动运输" in cl:
            feats["mode"] = "协助扩散"
        elif "主动运输" in cl:
            feats["mode"] = "主动运输"
        elif "自由扩散" in cl:
            feats["mode"] = "自由扩散"

        if re.search(
            r"(?:(?:不(?:需要|直接|用|需)?|无需)(?:消耗)?(?:ATP|能量)|不耗能|非耗能)", cl, re.I
        ):
            feats["energy"] = "no_atp"
        elif re.search(r"(?:(?:需要|直接)?消耗(?:ATP|能量)|耗能)", cl, re.I):
            feats["energy"] = "atp"
        if "energy" not in feats and feats.get("mode") in ("协助扩散", "自由扩散"):
            feats["energy"] = "no_atp"

        if any(
            neg in cl
            for neg in (
                "不受",
                "不影响",
                "无关",
                "独立于",
                "无法内流",
                "不能内流",
                "无法外流",
                "不能外流",
            )
        ):
            feats["neg"] = True

        conc_conds: list[tuple[str, str]] = []
        for ion in ("Na+", "K+", "Cl-"):
            esc = re.escape(ion)
            if re.search(rf"(?:高外|外高|增大细胞外液|提高[^，；]*外液){esc}", cl) or re.search(
                rf"{esc}浓度(?:升高|增大|提高|变大|增加)", cl
            ):
                conc_conds.append((ion, "high"))
            elif re.search(
                rf"(?:低外|外低|降低[^，；]*外液|减小[^，；]*外液){esc}", cl
            ) or re.search(rf"{esc}浓度(?:降低|减小|下降|变小|减少)", cl):
                conc_conds.append((ion, "low"))
        if conc_conds:
            feats["conc"] = tuple(conc_conds)

        m_pk = re.search(
            r"(?:峰值|幅度|绝对值)[^；;，,。浓度]{0,8}?(升高|增大|变大|翻倍|提高|降低|减小|变小)",
            cl,
        )
        if not m_pk:
            m_pk = re.search(
                r"(?:膜电位|静息电位|动作电位)[^；;，,。浓度]{0,6}?(升高|增大|变大|翻倍|提高|降低|减小|变小)",
                cl,
            )
        if not m_pk:
            m_pk = re.search(
                r"(升高|增大|变大|提高|降低|减小|变小)(?:动作电位|静息电位)?(?:峰值|幅度|绝对值)",
                cl,
            )
        if m_pk:
            word = m_pk.group(1)
            feats["peak"] = "up" if word in ("升高", "增大", "变大", "翻倍", "提高") else "down"
        elif "conc" not in feats:
            if any(w in cl for w in ("升高", "增大", "变大", "提高")):
                feats["peak"] = "up"
            elif any(w in cl for w in ("降低", "减小", "变小")):
                feats["peak"] = "down"

        return feats

    substantive_keys = (
        "polarity",
        "ions",
        "dir",
        "ion_dirs",
        "mode",
        "energy",
        "peak",
        "neg",
        "conc",
    )

    def _split_clauses(s: str) -> list[dict[str, Any]]:
        t = _normalize_ap_english(_normalize_bio_ions(s)).replace(" ", "")
        t = re.sub(
            r"(?:不(?:通过|需要?|用|靠|经|依赖|是)|无需|并非|非)(?:通过|经|靠)?主动运输",
            "",
            t,
        )
        t = re.sub(r"(?:而不是|而非|(?<!而)不是|并非)(?:(?!而是)[^，,；;。\)）])*", "", t)
        raw_clauses = [c.strip() for c in re.split(r"[；;，,。]", t) if c.strip()]
        expanded: list[str] = []
        for c in raw_clauses:
            if "静息" in c and "动作" in c:
                sub = [
                    x.strip()
                    for x in re.split(r"(?<!使)(?<!对)(?<!于)(?=动作电位|静息电位)", c)
                    if x.strip()
                ]
                expanded.extend(sub if len(sub) > 1 else [c])
            else:
                expanded.append(c)
        clauses = [_extract_ap_clause(c) for c in expanded]
        pending_role = ""
        last_role = ""
        for f in clauses:
            if f.get("role"):
                last_role = f["role"]
                if not any(k in f for k in substantive_keys):
                    pending_role = f["role"]
                else:
                    pending_role = ""
            else:
                has_topic_payload = any(
                    k in f for k in ("polarity", "ions", "dir", "ion_dirs", "peak", "neg", "conc")
                )
                if pending_role and has_topic_payload:
                    f["role"] = pending_role
                elif last_role and "ion_dirs" in f:
                    f["role"] = last_role
        return clauses

    e_all = _split_clauses(exp_raw)
    a_all = _split_clauses(ans_raw)

    e_clauses = [f for f in e_all if any(k in f for k in substantive_keys)]
    a_clauses = [f for f in a_all if any(k in f for k in substantive_keys)]
    if not e_clauses or not a_clauses:
        return None

    ap_signal_keys = ("polarity", "dir", "peak", "mode", "energy", "neg")
    if not any(k in f for f in e_clauses for k in ap_signal_keys):
        return None
    if not any(k in f for f in a_clauses for k in ap_signal_keys):
        return None

    def _clause_matches(ef: dict[str, Any], af: dict[str, Any]) -> tuple[bool, str]:
        if ef.get("role") and af.get("role") and ef["role"] != af["role"]:
            return False, "hb_action_potential_ion"
        if ef.get("role") and len(e_clauses) > 1 and af.get("role") != ef["role"]:
            return False, "hb_action_potential_ion"
        if bool(ef.get("neg")) != bool(af.get("neg")):
            return False, "hb_action_potential_ion"
        if ef.get("energy") and af.get("energy") and ef["energy"] != af["energy"]:
            return False, "hb_transport_energy_carrier"
        if af.get("energy") == "atp" and ef.get("energy") != "atp":
            return False, "hb_transport_energy_carrier"
        if ef.get("mode") and af.get("mode") and ef["mode"] != af["mode"]:
            if "主动运输" in (ef["mode"], af["mode"]):
                return False, "hb_transport_energy_carrier"
            return False, "hb_action_potential_ion"
        if af.get("mode") == "主动运输" and ef.get("mode") != "主动运输":
            return False, "hb_transport_energy_carrier"
        for k in substantive_keys:
            if k in ef:
                if k not in af or ef[k] != af[k]:
                    if k == "energy":
                        return False, "hb_transport_energy_carrier"
                    return False, "hb_action_potential_ion"
        return True, ""

    def _has_transport_energy_mismatch() -> bool:
        for af in a_clauses:
            if af.get("mode") == "主动运输" and all(
                ef.get("mode") != "主动运输" for ef in e_clauses
            ):
                return True
            if af.get("energy") == "atp" and all(ef.get("energy") != "atp" for ef in e_clauses):
                return True
        if any(ef.get("energy") for ef in e_clauses) and any(af.get("energy") for af in a_clauses):
            e_energies = {ef["energy"] for ef in e_clauses if ef.get("energy")}
            a_energies = {af["energy"] for af in a_clauses if af.get("energy")}
            if e_energies != a_energies:
                return True
        return False

    if len(e_clauses) == 1 and len(a_clauses) == 1:
        ok, err_code = _clause_matches(e_clauses[0], a_clauses[0])
        if ok:
            return _sv_ok("膜电位极性/离子流向/机制/峰值变化判断正确。", exp_raw, ans_raw)
        if err_code == "hb_transport_energy_carrier":
            return _sv_fail(
                "hb_transport_energy_carrier",
                details="静息/动作电位离子跨膜方式属顺浓度梯度的协助扩散（不直接消耗 ATP），而非耗能的主动运输。",
                expected_answer=exp_raw,
                zh=zh,
            )
        return _sv_fail(
            "hb_action_potential_ion",
            details=f"膜电位极性或离子流向判断错误（期望 {exp_raw}）。",
            expected_answer=exp_raw,
            zh=zh,
        )

    if len(e_clauses) != len(a_clauses):
        if _has_transport_energy_mismatch():
            return _sv_fail(
                "hb_transport_energy_carrier",
                details="静息/动作电位离子跨膜方式属顺浓度梯度的协助扩散（不直接消耗 ATP），而非耗能的主动运输。",
                expected_answer=exp_raw,
                zh=zh,
            )
        simple_keys = {"role", "ions", "dir", "ion_dirs", "mode", "energy"}
        if all(set(f.keys()) <= simple_keys for f in e_clauses) and all(
            set(f.keys()) <= simple_keys for f in a_clauses
        ):
            e_roles = {f["role"] for f in e_clauses if f.get("role")}
            a_roles = {f["role"] for f in a_clauses if f.get("role")}
            e_modes = {f["mode"] for f in e_clauses if f.get("mode")}
            a_modes = {f["mode"] for f in a_clauses if f.get("mode")}
            e_energies = {f["energy"] for f in e_clauses if f.get("energy")}
            a_energies = {f["energy"] for f in a_clauses if f.get("energy")}
            if ("主动运输" in a_modes and "主动运输" not in e_modes) or (
                "atp" in a_energies and "atp" not in e_energies
            ):
                return _sv_fail(
                    "hb_transport_energy_carrier",
                    details="静息/动作电位离子跨膜方式属顺浓度梯度的协助扩散（不直接消耗 ATP），而非耗能的主动运输。",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            e_ions = {ion for f in e_clauses for ion in f.get("ions", ())}
            a_ions = {ion for f in a_clauses for ion in f.get("ions", ())}
            e_dirs = {d for f in e_clauses for d in f.get("dir", ())}
            a_dirs = {d for f in a_clauses for d in f.get("dir", ())}
            e_pairs = {p for f in e_clauses for p in f.get("ion_dirs", ())}
            a_pairs = {p for f in a_clauses for p in f.get("ion_dirs", ())}
            e_role_pairs = {
                (f.get("role", ""), p) for f in e_clauses for p in f.get("ion_dirs", ())
            }
            a_role_pairs = {
                (f.get("role", ""), p) for f in a_clauses for p in f.get("ion_dirs", ())
            }
            roles_ok = (
                (e_roles == a_roles and e_role_pairs == a_role_pairs)
                if (e_roles and a_roles)
                else (not e_roles and len(a_roles) <= 1)
            )
            if (
                e_pairs
                and e_pairs == a_pairs
                and e_ions == a_ions
                and e_dirs == a_dirs
                and roles_ok
                and (not e_modes or e_modes == a_modes)
                and ("主动运输" not in a_modes or "主动运输" in e_modes)
                and (not e_energies or e_energies == a_energies)
                and ("atp" not in a_energies or "atp" in e_energies)
            ):
                return _sv_ok("膜电位极性/离子流向/机制/峰值变化判断正确。", exp_raw, ans_raw)
        return _sv_fail(
            "hb_action_potential_ion",
            details=f"膜电位复合叙述维度或结论不完整/不匹配（期望 {exp_raw}）。",
            expected_answer=exp_raw,
            zh=zh,
        )

    used: list[bool] = [False] * len(a_clauses)

    def _bt_match(idx: int) -> bool:
        if idx == len(e_clauses):
            return True
        for j, af in enumerate(a_clauses):
            if not used[j] and _clause_matches(e_clauses[idx], af)[0]:
                used[j] = True
                if _bt_match(idx + 1):
                    return True
                used[j] = False
        return False

    if _bt_match(0):
        return _sv_ok("膜电位极性/离子流向/机制/峰值变化判断正确。", exp_raw, ans_raw)

    if _has_transport_energy_mismatch():
        return _sv_fail(
            "hb_transport_energy_carrier",
            details="静息/动作电位离子跨膜方式属顺浓度梯度的协助扩散（不直接消耗 ATP），而非耗能的主动运输。",
            expected_answer=exp_raw,
            zh=zh,
        )
    return _sv_fail(
        "hb_action_potential_ion",
        details=f"膜电位极性或离子流向判断错误（期望 {exp_raw}）。",
        expected_answer=exp_raw,
        zh=zh,
    )


def _norm_galv_tokens(raw: str) -> tuple[int | None, list[str]]:
    s = _strip_latex_wrappers(raw).replace(" ", "")
    cnt: int | None = None
    if any(k in s for k in ("不偏转", "0次", "零次")) or s == "0":
        cnt = 0
    elif any(k in s for k in ("一次", "1次")) or s == "1":
        cnt = 1
    elif any(k in s for k in ("两次", "2次")) or s == "2":
        cnt = 2

    dirs: list[str] = []
    if "先左后右" in s:
        dirs = ["左", "右"]
    elif "先右后左" in s:
        dirs = ["右", "左"]
    elif "两次相反" in s or "方向相反" in s:
        dirs = ["opposite_2"]
    elif "同向" in s:
        dirs = ["same_2"]
    return cnt, dirs


def _check_galvanometer_answer(
    exp_raw: str, ans_raw: str, question: str, zh: bool
) -> StemVerifyResult | None:
    ec, ed = _norm_galv_tokens(exp_raw)
    ac, ad = _norm_galv_tokens(ans_raw)
    if ec is not None and ac is not None:
        if ec != ac:
            code = (
                "hb_synapse_one_way_err"
                if ("突触" in question or "突触" in exp_raw) and ac > ec
                else "hb_galvanometer_deflect_count"
            )
            return _sv_fail(
                code,
                details=f"电流表偏转次数错误（期望 {ec} 次，实际 {ac} 次）。",
                expected_answer=exp_raw,
                zh=zh,
            )
        if ed and ad:
            if ed == ad or (
                "opposite_2" in (ed + ad) and len(ed) + len(ad) >= 2 and "same_2" not in (ed + ad)
            ):
                return _sv_ok("电流表偏转次数与方向序列正确。", exp_raw, ans_raw)
            return _sv_fail(
                "hb_galvanometer_deflect_count",
                details="电流表偏转方向序列有误。",
                expected_answer=exp_raw,
                zh=zh,
            )
        return _sv_ok("电流表偏转次数正确。", exp_raw, ans_raw)
    if ed and ad:
        if ed == ad:
            return _sv_ok("电流表偏转方向正确。", exp_raw, ans_raw)
        return _sv_fail(
            "hb_galvanometer_deflect_count",
            details="电流表偏转方向错误。",
            expected_answer=exp_raw,
            zh=zh,
        )
    return None


def _extract_calvin_species(part: str) -> tuple[str | None, str]:
    s = re.sub(r"[\s]+", "", _strip_latex_wrappers(part)).lower()
    m = _SHIFT_SPECIES_RE.match(s)
    sp: str | None = None
    if m:
        raw_sp = m.group(0)
        if "3" in raw_sp:
            sp = "C3"
        elif "5" in raw_sp:
            sp = "C5"
        elif "atp" in raw_sp:
            sp = "ATP"
        elif "nadph" in raw_sp or "[h]" in raw_sp:
            sp = "NADPH"
        elif "补偿" in raw_sp:
            sp = "comp_shift"
        elif "饱和" in raw_sp:
            sp = "sat_shift"
    return sp, _norm_shift_token(part)


def _check_calvin_answer(
    exp_raw: str, ans_raw: str, bare_checker: str, zh: bool
) -> StemVerifyResult | None:
    if len(re.findall(r"[①②③④⑤]", exp_raw)) >= 2 or len(re.findall(r"[①②③④⑤]", ans_raw)) >= 2:
        return None
    e_parts = [
        p.strip()
        for p in re.split(
            r"[；;，,、&]|以及|或者|和|与|及|且|(?<![A-Za-z])and(?![A-Za-z])",
            _strip_latex_wrappers(exp_raw),
            flags=re.IGNORECASE,
        )
        if p.strip()
    ]
    a_parts = [
        p.strip()
        for p in re.split(
            r"[；;，,、&]|以及|或者|和|与|及|且|(?<![A-Za-z])and(?![A-Za-z])",
            _strip_latex_wrappers(ans_raw),
            flags=re.IGNORECASE,
        )
        if p.strip()
    ]
    valid = {"up", "down", "left", "right", "down_left", "up_right"}
    if len(e_parts) >= 2 or len(a_parts) >= 2:
        if len(e_parts) == len(a_parts):
            e_items = [_extract_calvin_species(p) for p in e_parts]
            a_items = [_extract_calvin_species(p) for p in a_parts]
            e_dirs = [d for _, d in e_items]
            a_dirs = [d for _, d in a_items]
            if all(x in valid for x in e_dirs) and all(x in valid for x in a_dirs):
                e_has_sp = all(sp is not None for sp, _ in e_items)
                a_has_sp = all(sp is not None for sp, _ in a_items)
                if e_has_sp and a_has_sp:
                    e_map = {sp: d for sp, d in e_items if sp is not None}
                    a_map = {sp: d for sp, d in a_items if sp is not None}
                    matched = (
                        len(e_map) == len(e_items) and len(a_map) == len(a_items) and e_map == a_map
                    )
                else:
                    matched = e_dirs == a_dirs
                if matched:
                    return _sv_ok("光合暗反应或光曲线变化方向完全正确。", exp_raw, ans_raw)
                code = (
                    "hb_light_comp_sat_shift"
                    if any(x in ("left", "right", "down_left", "up_right") for x in e_dirs)
                    else "hb_photo_c3_c5_shift_err"
                )
                return _sv_fail(
                    code,
                    details=f"变化方向不匹配（期望 {exp_raw}）。",
                    expected_answer=exp_raw,
                    zh=zh,
                )
        return None
    e_sp, ed = _extract_calvin_species(exp_raw)
    a_sp, ad = _extract_calvin_species(ans_raw)
    if ed in valid and ad in valid:
        if e_sp and a_sp and e_sp != a_sp:
            code = (
                "hb_light_comp_sat_shift"
                if ed in ("left", "right", "down_left", "up_right")
                else _CHECKER_TO_CODE.get(bare_checker, "hb_photo_c3_c5_shift_err")
            )
            return _sv_fail(
                code, details=f"指标对象不匹配（期望 {exp_raw}）。", expected_answer=exp_raw, zh=zh
            )
        if ed == ad:
            return _sv_ok("变化方向判断正确。", exp_raw, ans_raw)
        code = (
            "hb_light_comp_sat_shift"
            if ed in ("left", "right", "down_left", "up_right")
            else _CHECKER_TO_CODE.get(bare_checker, "hb_photo_c3_c5_shift_err")
        )
        return _sv_fail(
            code, details=f"变化方向有误（期望 {exp_raw}）。", expected_answer=exp_raw, zh=zh
        )
    return None


def _check_double_digest_answer(exp_raw: str, ans_raw: str, zh: bool) -> StemVerifyResult | None:
    # 1. Descending gel band length lists (e.g. "4000, 1500" == "4000 bp、1500 bp")
    et = _parse_numeric_tuple_or_interval(exp_raw)
    at = _parse_numeric_tuple_or_interval(ans_raw)
    if et is not None and at is not None and et[0] == "tuple" and at[0] == "tuple":
        if _same_numeric_group(et[1], at[1]):
            return _sv_ok("凝胶电泳条带长度列表（降序）完全正确。", exp_raw, ans_raw)
        return _sv_fail(
            "hb_pcr_cycle_count_electro_err",
            details=f"电泳条带长度或顺序错误（期望 {exp_raw}）。",
            expected_answer=exp_raw,
            zh=zh,
        )

    # 2. Unordered enzyme pairs (e.g. "EcoRI 和 BamHI" == "BamHI、EcoRI")
    known_enz = re.compile(
        r"^(?:EcoRI|BamHI|HindIII|SmaI|PstI|SalI|XbaI|KpnI|NotI|XhoI|BglII|NcoI|NdeI|SpeI)$", re.I
    )
    ep = [
        p.strip()
        for p in re.split(r"\s*(?:和|与|、|,|，|\+|&)\s*", _strip_latex_wrappers(exp_raw))
        if p.strip()
    ]
    ap = [
        p.strip()
        for p in re.split(r"\s*(?:和|与|、|,|，|\+|&)\s*", _strip_latex_wrappers(ans_raw))
        if p.strip()
    ]
    if ep and ap and all(known_enz.match(x) for x in ep) and all(known_enz.match(x) for x in ap):
        if Counter(x.lower() for x in ep) == Counter(x.lower() for x in ap):
            return _sv_ok("双酶切限制酶组合匹配。", exp_raw, ans_raw)
        return _sv_fail(
            "hb_restrict_enzyme_rev_cut",
            details=f"限制酶组合错误（期望 {exp_raw}）。",
            expected_answer=exp_raw,
            zh=zh,
        )
    return None


def _check_pcr_primer_answer(exp_raw: str, ans_raw: str, zh: bool) -> StemVerifyResult | None:
    se = _parse_strand_with_dir(exp_raw)
    sa = _parse_strand_with_dir(ans_raw)
    if se is not None and sa is not None:
        c53_e = _canonical_5to3(se)
        c53_a = _canonical_5to3(sa)
        if c53_e and c53_a:
            if c53_e == c53_a:
                return _sv_ok("PCR 引物 5'→3' 序列与酶切位点位置完全正确。", exp_raw, ans_raw)
            if c53_e == c53_a[::-1]:
                return _sv_fail(
                    "hb_pcr_primer_dir_err",
                    details="PCR 引物 5'/3' 方向颠倒或酶切位点误加在 3' 端。",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            return _sv_fail(
                "hb_pcr_primer_dir_err",
                details="PCR 引物序列或酶切位点加端有误（酶切位点必加在 5' 端）。",
                expected_answer=exp_raw,
                zh=zh,
            )
    return None


def _check_concept_rubric_answer(exp_raw: str, ans_raw: str, zh: bool) -> StemVerifyResult | None:
    neg_pairs = [
        ("不消耗", "消耗"),
        ("不能", "能"),
        ("不会", "会"),
        ("不改变", "改变"),
        ("不遗传", "可遗传"),
        ("不是", "是"),
        ("无关", "有关"),
        ("无", "有"),
    ]
    e_clean = re.sub(r"[\s$]+", "", exp_raw)
    a_clean = re.sub(r"[\s$]+", "", ans_raw)
    if e_clean == a_clean:
        return _sv_ok("核心概念表述准确。", exp_raw, ans_raw)
    for neg, pos in neg_pairs:
        if (neg in e_clean and neg not in a_clean and pos in a_clean) or (
            neg in a_clean and neg not in e_clean and pos in e_clean
        ):
            return _sv_fail(
                "hb_concept_wording_causal_gap",
                details="否定极性与核心结论相反。",
                expected_answer=exp_raw,
                zh=zh,
            )
    return None


def _classify_bio_fraction_error(
    bare_checker: str,
    raw_bare_checker: str,
    fe: Fraction,
    fa: Fraction,
    question: str,
    exp_raw: str,
    zh: bool,
) -> StemVerifyResult:
    if bare_checker == "check_hardy_weinberg" and fe > 0 and fa > 0:
        if fe == Fraction(2 * fa) / (1 + fa):
            return _sv_fail(
                "hb_hw_carrier_denom",
                details="正常人群中携带者条件概率应以 (p² + 2pq) 为分母，不能直接用 2pq。",
                expected_answer=exp_raw,
                zh=zh,
            )
    if bare_checker == "check_pedigree_cond_prob":
        return _sv_fail(
            "hb_pedigree_cond_joint_swap",
            details="系谱条件概率或患病男孩/男孩患病样本空间有误。",
            expected_answer=exp_raw,
            zh=zh,
        )
    if bare_checker == "check_lethal_renorm":
        return _sv_fail(
            "hb_lethal_not_renorm",
            details="纯合致死后未对存活后代重新归一化。",
            expected_answer=exp_raw,
            zh=zh,
        )
    if bare_checker == "check_selfing_vs_random":
        return _sv_fail(
            "hb_selfing_vs_random",
            details="自交与自由交配子代基因型频率混淆。",
            expected_answer=exp_raw,
            zh=zh,
        )
    if bare_checker == "check_trophic_energy_bounds":
        return _sv_fail(
            "hb_energy_flow_10_20_pct",
            details="营养级能量传递效率（10%~20%）或同化量计算错误。",
            expected_answer=exp_raw,
            zh=zh,
        )
    if bare_checker == "check_mark_recapture":
        return _sv_fail(
            "hb_mark_recapture_bias",
            details="标记重捕法 N = M·n/m 计算（注意不得地板除截断）或偏差方向有误。",
            expected_answer=exp_raw,
            zh=zh,
        )
    if bare_checker == "check_free_dntp_and_isotope":
        if "单链" in question or "互补" in question:
            return _sv_fail(
                "hb_dna_double_helix_ratio_err",
                details="DNA 双螺旋与互补单链碱基比例计算错误。",
                expected_answer=exp_raw,
                zh=zh,
            )
        if "标记" in question or "子细胞" in question:
            return _sv_fail(
                "hb_division_isotope_track_err",
                details="同位素标记染色体分裂带标子细胞计数错误。",
                expected_answer=exp_raw,
                zh=zh,
            )
        return _sv_fail(
            "hb_free_dntp_formula",
            details="游离 dNTP 消耗量 (2^n - 1)m 或第 n 轮 2^{n-1}m 计算错误。",
            expected_answer=exp_raw,
            zh=zh,
        )

    code = _CHECKER_TO_CODE.get(raw_bare_checker) or _CHECKER_TO_CODE.get(
        bare_checker, "hb_concept_wording_causal_gap"
    )
    return _sv_fail(
        code, details=f"数值不一致（期望 {fe}，实际 {fa}）。", expected_answer=exp_raw, zh=zh
    )


def _run_specific_bio_checker(
    bare_checker: str,
    raw_bare_checker: str,
    exp_norm: str,
    ans_norm: str,
    exp_raw: str,
    ans_raw: str,
    question: str,
    zh: bool,
) -> StemVerifyResult | None:
    """Checker-specific deterministic routing BEFORE generic ratio splitting."""
    code = _CHECKER_TO_CODE.get(raw_bare_checker) or _CHECKER_TO_CODE.get(
        bare_checker, "hb_concept_wording_causal_gap"
    )

    if bare_checker in ("check_base_pairing", "check_pcr_cycles_and_primer"):
        if bare_checker == "check_pcr_cycles_and_primer":
            pcr_res = _check_pcr_primer_answer(exp_raw, ans_raw, zh)
            if pcr_res is not None:
                return pcr_res
        strand_res = _check_strand_or_translation(exp_raw, ans_raw, raw_bare_checker, zh)
        if strand_res is not None:
            return strand_res

    if bare_checker == "check_pedigree_mode":
        pm_res = _check_pedigree_mode_answer(exp_raw, ans_raw, zh)
        if pm_res is not None:
            return pm_res

    if bare_checker == "check_action_potential":
        ap_res = _check_action_potential_answer(exp_raw, ans_raw, zh)
        if ap_res is not None:
            return ap_res

    if bare_checker == "check_calvin_and_light_shift":
        cal_res = _check_calvin_answer(exp_raw, ans_raw, raw_bare_checker, zh)
        if cal_res is not None:
            return cal_res

    if bare_checker == "check_galvanometer_deflection":
        galv_res = _check_galvanometer_answer(exp_raw, ans_raw, question, zh)
        if galv_res is not None:
            return galv_res

    if bare_checker == "check_double_digest_electrophoresis":
        dd_res = _check_double_digest_answer(exp_raw, ans_raw, zh)
        if dd_res is not None:
            return dd_res

    if bare_checker == "check_division_counts":
        ek = re.sub(r"\s+", "", _strip_latex_wrappers(exp_raw)).lower()
        ak = re.sub(r"\s+", "", _strip_latex_wrappers(ans_raw)).lower()
        if ek in _MICROGRAPH_STAGE_ALIASES and ak in _MICROGRAPH_STAGE_ALIASES:
            if _MICROGRAPH_STAGE_ALIASES[ek] == _MICROGRAPH_STAGE_ALIASES[ak]:
                return _sv_ok("细胞分裂显微时期判定正确。", exp_raw, ans_raw)
            return _sv_fail(
                "hb_mitosis_meiosis_micrograph",
                details="分裂显微图像时期判断错误。",
                expected_answer=exp_raw,
                zh=zh,
            )
        if ek in ("母方减i", "母方减ii", "父方减i", "父方减ii") and ak in (
            "母方减i",
            "母方减ii",
            "父方减i",
            "父方减ii",
        ):
            if ek == ak:
                return _sv_ok("减数分裂异常来源判定正确。", exp_raw, ans_raw)
            return _sv_fail(
                "hb_meiosis_non_disjunct",
                details="减数分裂异常亲本或分裂时期判断错误。",
                expected_answer=exp_raw,
                zh=zh,
            )

    if bare_checker == "check_logistic_k_half":
        trend_map = {
            "增长": "up",
            "上升": "up",
            "增加": "up",
            "下降": "down",
            "减少": "down",
            "稳定": "const",
            "最大值": "max",
        }
        e_t = trend_map.get(_strip_latex_wrappers(exp_raw))
        a_t = trend_map.get(_strip_latex_wrappers(ans_raw))
        if e_t and a_t:
            if e_t == a_t:
                return _sv_ok("种群数量变化趋势判定正确。", exp_raw, ans_raw)
            return _sv_fail(
                "hb_pop_lambda_vs_growth_rate",
                details="λ>1 时种群数量持续增长，λ=1 时达最大值。",
                expected_answer=exp_raw,
                zh=zh,
            )

    if bare_checker == "check_mark_recapture":
        bias_words = {
            "偏大": "overestimate",
            "偏高": "overestimate",
            "偏小": "underestimate",
            "偏低": "underestimate",
            "不变": "unbiased",
            "无偏差": "unbiased",
        }
        eb = bias_words.get(_strip_latex_wrappers(exp_raw))
        ab = bias_words.get(_strip_latex_wrappers(ans_raw))
        if eb and ab:
            if eb == ab:
                return _sv_ok("标记重捕法偏差方向判断正确。", exp_raw, ans_raw)
            return _sv_fail(
                "hb_mark_recapture_bias",
                details="标记重捕法偏差方向判断错误。",
                expected_answer=exp_raw,
                zh=zh,
            )

    # Intervals & numeric tuples (e.g. [2, 4] vs [4, 8])
    et = _parse_numeric_tuple_or_interval(exp_raw)
    at = _parse_numeric_tuple_or_interval(ans_raw)
    if et is not None and at is not None:
        if et[0] == at[0] and _same_numeric_group(et[1], at[1]):
            return _sv_ok("区间或数值元组完全匹配。", exp_raw, ans_raw)
        err_c = (
            "hb_division_isotope_track_err"
            if bare_checker == "check_free_dntp_and_isotope"
            else code
        )
        return _sv_fail(
            err_c,
            details=f"区间或数值列表不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
            expected_answer=exp_raw,
            zh=zh,
        )

    # Unordered cross / wildcard genotype set
    ep_sc = _parse_genotype_set_or_cross(exp_raw)
    ap_sc = _parse_genotype_set_or_cross(ans_raw)
    if ep_sc is not None and ap_sc is not None:
        if ep_sc == ap_sc:
            return _sv_ok("基因型集合或杂交亲本组合等价匹配。", exp_raw, ans_raw)
        return _sv_fail(
            code,
            details=f"基因型集合或杂交亲本组合不匹配（期望 {exp_raw}）。",
            expected_answer=exp_raw,
            zh=zh,
        )

    # Single/multi-locus/sex-linked genotype
    ge = _normalize_genotype(exp_raw)
    ga = _normalize_genotype(ans_raw)
    if ge is not None and ga is not None:
        if ge == ga:
            return _sv_ok("基因型等价匹配。", exp_raw, ans_raw)
        return _sv_fail(
            code, details=f"基因型不匹配（期望 {ge}，实际 {ga}）。", expected_answer=exp_raw, zh=zh
        )

    # Exact Fraction (including scientific notation) with unit/scale awareness
    num_cmp = _compare_numeric_with_unit(exp_norm, ans_norm)
    if num_cmp is not None:
        matched, fe_cmp, fa_cmp, unit_incompat = num_cmp
        if matched:
            return _sv_ok("生物学定量数值精确匹配。", exp_raw, ans_raw)
        if unit_incompat:
            return _sv_fail(
                code,
                details=f"单位不兼容（期望 {exp_raw}，实际 {ans_raw}）。",
                expected_answer=exp_raw,
                zh=zh,
            )
        return _classify_bio_fraction_error(
            bare_checker, raw_bare_checker, fe_cmp, fa_cmp, question, exp_raw, zh
        )

    if bare_checker == "check_concept_rubric":
        rubric_res = _check_concept_rubric_answer(exp_raw, ans_raw, zh)
        if rubric_res is not None:
            return rubric_res

    return None


def verify_biology_answer(
    expected: str,
    answer: str,
    *,
    question: str = "",
    checker: str = "",
    zh: bool = True,
    subject_id: str = "",
    language: str = "zh",
    distractor_misconceptions: dict[str, str] | None = None,
    answer_type: str = "",
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    """Verify high school biology answers across all 25 canonical + 22 alias checkers."""
    if language:
        zh = language.startswith("zh")
    if not all(isinstance(v, str) and len(v) <= 4096 for v in (expected, answer)):
        return None
    exp_raw = str(expected or "").strip()
    ans_raw = str(answer or "").strip()
    if not exp_raw or not ans_raw:
        return None

    raw_bare = checker.split(".")[-1].strip() if "." in checker else checker.strip()
    bare_checker = _CHECKER_ALIASES.get(raw_bare, raw_bare)
    fallback_code = _CHECKER_TO_CODE.get(raw_bare) or _CHECKER_TO_CODE.get(
        bare_checker, "hb_concept_wording_causal_gap"
    )

    if distractor_misconceptions:
        for d_key, d_code in distractor_misconceptions.items():
            if ans_raw == d_key or ans_raw.strip("$ ") == d_key.strip("$ "):
                return _sv_fail(
                    d_code, details=f"命中干扰项误区 ({d_key})。", expected_answer=exp_raw, zh=zh
                )

    # Choice priority: exact normalized match before ratio/':' splitting (protects compound choices with ':')
    if answer_type == "choice":
        ce = re.sub(r"[\s$]+", "", exp_raw)
        ca = re.sub(r"[\s$]+", "", ans_raw)
        if ce and ca and ce == ca:
            return _sv_ok("选择题生物学表述一致。", exp_raw, ans_raw)

    exp_norm, _ = normalize_colloquial_math(exp_raw, math_scripts=False)
    ans_norm, _ = normalize_colloquial_math(ans_raw, math_scripts=False)

    # 1. Run specialized checker logic BEFORE generic ':' ratio branch
    if bare_checker in _CHECKER_TO_CODE or raw_bare in _CHECKER_TO_CODE:
        spec_res = _run_specific_bio_checker(
            bare_checker, raw_bare, exp_norm, ans_norm, exp_raw, ans_raw, question, zh
        )
        if spec_res is not None:
            return spec_res

    # 2. Strand / polypeptide auto-detection
    strand_res = _check_strand_or_translation(exp_raw, ans_raw, raw_bare, zh)
    if strand_res is not None:
        return strand_res

    # 3. Genotype / cross / wildcard set auto-detection
    ep_sc = _parse_genotype_set_or_cross(exp_raw)
    ap_sc = _parse_genotype_set_or_cross(ans_raw)
    if ep_sc is not None and ap_sc is not None:
        if ep_sc == ap_sc:
            return _sv_ok("基因型集合或杂交亲本匹配。", exp_raw, ans_raw)
        return _sv_fail(
            fallback_code, details="基因型集合或杂交亲本不匹配。", expected_answer=exp_raw, zh=zh
        )

    ge = _normalize_genotype(exp_raw)
    ga = _normalize_genotype(ans_raw)
    if ge is not None and ga is not None:
        if ge == ga:
            return _sv_ok("基因型匹配。", exp_raw, ans_raw)
        return _sv_fail(
            fallback_code,
            details=f"基因型不匹配（期望 {ge}，实际 {ga}）。",
            expected_answer=exp_raw,
            zh=zh,
        )

    # 4. Exact Fraction comparison (incl. scientific notation & unit/scale checks)
    num_cmp = _compare_numeric_with_unit(exp_norm, ans_norm)
    if num_cmp is not None:
        matched, fe_cmp, fa_cmp, unit_incompat = num_cmp
        if matched:
            return _sv_ok("生物定量结果精确匹配。", exp_raw, ans_raw)
        if unit_incompat:
            return _sv_fail(
                fallback_code,
                details=f"单位不兼容（期望 {exp_raw}，实际 {ans_raw}）。",
                expected_answer=exp_raw,
                zh=zh,
            )
        return _sv_fail(
            fallback_code,
            details=f"数值不一致（期望 {fe_cmp}，实际 {fa_cmp}）。",
            expected_answer=exp_raw,
            zh=zh,
        )

    # 5. Labeled unordered proportional ratio OR numeric ratio ('2/3 Aa : 1/3 aa' == '2Aa:1aa', '8:6' == '4:3')
    le, ne = _parse_labeled_or_unlabeled_ratio(exp_raw)
    la, na = _parse_labeled_or_unlabeled_ratio(ans_raw)
    if le is not None and la is not None:
        if _labeled_ratios_proportional(le, la):
            return _sv_ok("带标签基因型/表型比例分布一致。", exp_raw, ans_raw)
        ratio_fail_code = _CHECKER_TO_CODE.get(raw_bare) or _CHECKER_TO_CODE.get(
            bare_checker, "hb_lethal_not_renorm"
        )
        return _sv_fail(
            ratio_fail_code, details="带标签比例分布不匹配。", expected_answer=exp_raw, zh=zh
        )
    if ne is not None and na is not None:
        if _ratios_proportional(ne, na):
            return _sv_ok("比例系数等价。", exp_raw, ans_raw)
        return _sv_fail(fallback_code, details="比例关系不匹配。", expected_answer=exp_raw, zh=zh)

    # An invalid numeric answer must not be rescued by removing internal
    # whitespace or dollar signs in the qualitative text fallback.
    if _parse_fraction(exp_norm) is not None:
        return _sv_fail(
            fallback_code,
            details="数值表达式格式不合法。",
            expected_answer=exp_raw,
            zh=zh,
        )

    # 6. Exact normalized string match for qualitative / rubric answers
    ce = re.sub(r"[\s$]+", "", exp_raw)
    ca = re.sub(r"[\s$]+", "", ans_raw)
    if ce and ca and ce == ca:
        return _sv_ok("生物学表述一致。", exp_raw, ans_raw)

    return _sv_fail(
        fallback_code,
        details=f"生物学作答与参考答案不一致（期望 {exp_raw}，实际 {ans_raw}）。",
        expected_answer=exp_raw,
        zh=zh,
    )


def verify_biology_steps(
    steps: list[str],
    *,
    expected_answer: str = "",
    question: str = "",
    subject_id: str = "",
    checker: str = "",
    language: str = "zh",
) -> dict[str, Any] | None:
    """Verify multi-step biology reasoning (action potential, transport, replication, peptide, mark-recapture, photo)."""
    if not _bounded_step_batch(steps):
        return None
    zh = (language or "zh").startswith("zh")
    errors: list[dict[str, Any]] = []
    q = _normalize_bio_ions(question or "")

    for idx, step in enumerate(steps):
        st_raw = str(step or "").strip()
        if not st_raw:
            continue
        st = _normalize_bio_ions(st_raw)

        # 1. Action potential vs resting potential ionic mechanism (preserve unrepeated ion across 不是/并非...而是, then strip negated tails)
        def _preserve_contrast_ion(m: re.Match[str]) -> str:
            neg, sep, tail = m.group(1), m.group(2), m.group(3)
            if not re.search(r"Na\+|钠离子|K\+|钾离子", tail):
                has_na = bool(re.search(r"Na\+|钠离子", neg))
                has_k = bool(re.search(r"K\+|钾离子", neg))
                if has_na and not has_k:
                    return f" Na+ {sep}{tail}"
                if has_k and not has_na:
                    return f" K+ {sep}{tail}"
            return f"{sep}{tail}"

        st_aff = re.sub(
            r"(?:(?<!而)不是|并非)((?:(?!而是|(?<!而)不是|并非)[^，,；;。])*)([，,]?\s*而是)([^，,；;。]*)",
            _preserve_contrast_ion,
            st,
        )
        st_aff = re.sub(
            r"(?:而不是|而非|(?<!而)不是|并非|不会|不能|没有|不发生|不存在)(?:(?!而是)[^，,；;。])*",
            "",
            st_aff,
        )
        st_aff = re.sub(
            r"(?:不(?:通过|需要?|用|靠|经|依赖|是)|无需|并非|非)主动运输",
            "",
            st_aff,
        )
        st_aff = re.sub(r"(?:Na\+|钠离子|K\+|钾离子)?(?:不|未)(?:外流|内流)", "", st_aff)

        q_role = (
            "action"
            if ("动作电位" in q and "静息电位" not in q)
            else ("resting" if ("静息电位" in q and "动作电位" not in q) else "")
        )
        cur_role = q_role
        cur_ion = ""
        ap_err: dict[str, Any] | None = None
        for cl in re.split(r"[；;，,。]|(?<=内流)、|(?<=外流)、|(?<=扩散)、|(?<=运输)、", st_aff):
            cl = cl.strip()
            if not cl:
                continue
            has_act = any(w in cl for w in ("动作电位", "去极化", "上升支", "兴奋"))
            has_rest = "静息电位" in cl or "静息" in cl
            if has_act and not has_rest:
                cur_role = "action"
            elif has_rest and not has_act:
                cur_role = "resting"
            elif has_act and has_rest:
                cur_role = "both"

            has_na = "Na+" in cl or "钠离子" in cl
            has_k = "K+" in cl or "钾离子" in cl
            if has_na and not has_k:
                cur_ion = "Na+"
            elif has_k and not has_na:
                cur_ion = "K+"
            elif has_na and has_k:
                cur_ion = "both"

            in_action = has_act or (cur_role == "action")
            in_resting = has_rest or (cur_role == "resting")
            eff_na = has_na or (not has_k and cur_ion == "Na+")
            eff_k = has_k or (not has_na and cur_ion == "K+")

            if in_action and eff_na and "外流" in cl:
                ap_err = {
                    "step_index": idx,
                    "error_type": "hb_action_potential_ion",
                    "detail": "动作电位产生是由 Na⁺ 内流引起去极化，而非 Na⁺ 外流；静息电位与复极化主要涉及 K⁺ 外流。",
                }
                break
            if in_action and eff_na and "主动运输" in cl and "钠钾泵" not in cl:
                ap_err = {
                    "step_index": idx,
                    "error_type": "hb_transport_energy_carrier",
                    "detail": "动作电位时 Na⁺ 顺浓度梯度通过电压门控通道内流属于协助扩散，而非主动运输。",
                }
                break
            if in_resting and (
                (eff_na and "内流" in cl)
                or (eff_k and ("内流" in cl or ("主动运输" in cl and "钠钾泵" not in cl)))
            ):
                ap_err = {
                    "step_index": idx,
                    "error_type": "hb_action_potential_ion",
                    "detail": "静息电位主要由 K⁺ 顺浓度梯度协助扩散外流维持，而非 Na⁺ 内流、K⁺ 内流或 K⁺ 主动运输。",
                }
                break
        if ap_err is not None:
            errors.append(ap_err)
            continue

        # 2. Active transport misconceptions
        if "主动运输" in st and (
            "不需要消耗能量" in st or "不耗能" in st or ("顺浓度梯度" in st and "不耗能" in st)
        ):
            errors.append(
                {
                    "step_index": idx,
                    "error_type": "hb_transport_energy_carrier",
                    "detail": "主动运输通常逆浓度梯度且需要载体蛋白并消耗能量（ATP）。",
                }
            )
            continue
        if ("K+" in st or "Na+" in st or "静息电位" in st) and "协助扩散" in st and "钠钾泵" in st:
            errors.append(
                {
                    "step_index": idx,
                    "error_type": "hb_transport_energy_carrier",
                    "detail": "钠钾泵维持离子浓度梯度属于主动运输（耗能），而静息时 K⁺ 外流与动作电位时 Na⁺ 内流属于协助扩散。",
                }
            )
            continue

        # 3. Semiconservative DNA replication (accept 2^3 or 2^{3}, reject 2*3)
        if ("半保留复制" in q or "DNA复制" in q or "半保留复制" in st) and re.search(
            r"2\s*\*\s*\d+", st
        ):
            if not re.search(r"2\s*\^\s*\{?\d+\}?", st) and (
                "个DNA" in st or "条" in st or "分子" in st
            ):
                errors.append(
                    {
                        "step_index": idx,
                        "error_type": "hb_semiconserv_ratio",
                        "detail": "DNA 半保留复制 n 代后总 DNA 分子数为 2^n（如 2^{3}=8），而非 2n。",
                    }
                )
                continue

        # 4. Multi-chain peptide bond formula (n - m, not n - 1)
        if ("肽链" in q or "肽键" in st) and ("条肽链" in q or "2条" in q or "m条" in q):
            if re.search(r"肽键数\s*=\s*\d+\s*-\s*1\b", st) and "1条" not in q:
                errors.append(
                    {
                        "step_index": idx,
                        "error_type": "hb_peptide_bond_water_err",
                        "detail": "多条肽链脱水缩合时，肽键数 = 氨基酸数 - 肽链条数（n - m），不能一律减 1。",
                    }
                )
                continue

        # 5. Mark-recapture bias inversion ("m偏小" -> "N偏小")
        if "标记重捕" in q or "标志重捕" in q or "标记脱落" in st or re.search(r"m\s*偏小", st):
            if re.search(r"m\s*偏小.*?(?:N|估算值?).*?偏小", st):
                errors.append(
                    {
                        "step_index": idx,
                        "error_type": "hb_mark_recapture_bias",
                        "detail": "由 N = M·n/m，分母 m 偏小时估算值 N 应偏大，而非偏小。",
                    }
                )
                continue

        # 6. Net vs gross photosynthesis inversion ("总光合 = 净光合 - 呼吸")
        if re.search(
            r"总光合(?:速率|量|作用)?\s*=\s*净光合(?:速率|量|作用)?\s*[-−－]\s*(?:细胞)?呼吸", st
        ):
            errors.append(
                {
                    "step_index": idx,
                    "error_type": "hb_net_vs_gross_photo",
                    "detail": "总光合速率 = 净光合速率 + 呼吸速率，不能减去呼吸速率。",
                }
            )
            continue

    if not errors:
        return None

    earliest = errors[0]["step_index"]
    return {
        "all_valid": False,
        "verified_all": False,
        "earliest_error_step": earliest + 1,
        "earliest_error_index": earliest,
        "earliest_error_text": str(steps[earliest]),
        "errors": errors,
        "misconception_code": errors[0]["error_type"],
        "verification_tier": "stem_biology",
        "details": errors[0]["detail"],
    }
