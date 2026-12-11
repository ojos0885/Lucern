#!/usr/bin/env python3
"""Deterministic, idempotent R2.3 & R2.4 LaTeX delimiter & upright-chemistry normalizer.

Scans all 121 ``banks/*/*.json`` and 121 ``subjects/*/units/*.json`` display fields:
- R2.4: Wraps naked mathematical/chemical formulas, equations, roots/sums, subscripts/superscripts,
  naked LaTeX commands, and scientific units outside ``$...$`` in ``$...$``.
- R2.3: Converts bare chemical species/equations in chemistry & display strings to upright
  ``\\mathrm{...}`` / ``\\text{...}`` (KaTeX-native without mhchem), and wraps units in
  ``\\mathrm{...}`` / ``\\text{...}`` while preserving genuine algebraic variables
  (``c``, ``n``, ``V``, ``P``, ``K``, ``N``, ``\\Delta H``, ``\\Delta G``, ``\\Delta S``,
  ``K_{sp}``, ``K_a``, ``K_w``, etc.).

Strictly excludes non-display keys (``_NON_DISPLAY_KEYS``, ``spoken_narration*``,
``diagram_svg``, ``visualizer_binding``, ``default_params``, ``distractor_misconceptions``,
``variant_pool.derived``, ``expected_answer``, ``final_answer``, ``answer_value``,
``name_zh`` with ``=``) and never alters ``{var}`` placeholders or backtick spans.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
ATLAS_ROOT = REPO_ROOT / "dt-src" / "deeptutor" / "learning" / "atlas"
BANKS_DIR = ATLAS_ROOT / "banks"
SUBJECTS_DIR = ATLAS_ROOT / "subjects"

sys.path.insert(0, str(REPO_ROOT / "dt-src" / "scripts" / "content_factory"))
try:
    from audit_bank_structural_quality import _NON_DISPLAY_KEYS
except Exception:
    _NON_DISPLAY_KEYS = frozenset()

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_PH_RE = re.compile(r"\{([^\s{}$\\]+)\}")
_MATH_SPAN_RE = re.compile(r"\$\$[\s\S]*?\$\$|\$[^$\n]+?\$")
_SPACED_MATH_RE = re.compile(r"\$\s+|\s+\$")

_NON_DISPLAY_VP_KEYS = frozenset(_NON_DISPLAY_KEYS) | frozenset(
    {
        "derived",
        "constraint",
        "mode",
        "id",
        "key",
        "angle",
        "tier",
        "kind",
        "checker",
        "sub_checker",
        "verifier_checker",
        "misconception_code",
        "craft_pattern_id",
        "diagram_svg",
        "spoken_narration_zh",
        "spoken_narration",
        "visualizer_binding",
        "default_params",
        "distractor_misconceptions",
        "expected_answer",
        "sub_expected",
        "answer_value",
        "final_answer",
        "final_answer_template",
        "name_zh",
        "answer_type",
        "sub_answer_type",
    }
)

_ELEM_2 = frozenset(
    {
        "He", "Li", "Be", "Ne", "Na", "Mg", "Al", "Si", "Cl", "Ar", "Ca", "Sc", "Ti",
        "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge", "As", "Se", "Br", "Kr",
        "Rb", "Sr", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn",
        "Sb", "Te", "Xe", "Cs", "Ba", "La", "Ce", "Pt", "Au", "Hg", "Tl", "Pb", "Bi",
    }
)

_MATH_WORDS = frozenset(
    {
        "sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan",
        "sinh", "cosh", "tanh", "ln", "log", "lg", "exp", "lim", "sup", "inf",
        "max", "min", "argmax", "argmin", "det", "rank", "tr", "diag", "sgn",
        "alpha", "beta", "gamma", "delta", "epsilon", "theta", "lambda", "mu",
        "nu", "xi", "pi", "rho", "sigma", "tau", "phi", "chi", "psi", "omega",
        "Alpha", "Beta", "Gamma", "Delta", "Theta", "Lambda", "Sigma", "Phi", "Psi", "Omega",
        "sqrt", "frac", "cdot", "times", "text", "mathrm",
    }
)

_COMMON_CHEM_SPECIES = (
    "CH3CH2CH2CH2Cl|CH3CH2CH2Cl|CH3CH2Br|CH3CH2OH|C2H5OH|CH3COOH|CH3CHO|CH3OH|"
    "C6H12O6|C3H6O3|C6H6|C2H2|C2H4|C2H6|C3H8|C4H10|CH4|CH3Cl|CH2Cl2|CHCl3|CCl4|"
    "KMnO4|K2MnO4|MnO2|K2Cr2O7|KClO3|KNO3|KNO_3|K2SO4|K2CO3|KHCO3|KOH|KCl|"
    "Na2O2|Na2O|Na2CO3|NaHCO3|Na2SO4|Na2SO3|Na2S2O3|NaClO|NaOH|NaCl|NaNO3|"
    "Ca\\(OH\\)2|Ba\\(OH\\)2|Fe\\(OH\\)2|Fe\\(OH\\)3|Al\\(OH\\)3|Mg\\(OH\\)2|Cu\\(OH\\)2|Zn\\(OH\\)2|"
    "CaCO3|BaCO3|CaSO4|BaSO4|CuSO4|FeSO4|Fe2\\(SO4\\)3|Al2\\(SO4\\)3|ZnSO4|MgSO4|\\(NH4\\)2SO4|"
    "CaCl2|BaCl2|FeCl2|FeCl3|CuCl2|MgCl2|AlCl3|ZnCl2|AgCl|NH4Cl|NH4NO3|"
    "AgNO3|Cu\\(NO3\\)2|Fe2O3|Fe3O4|Al2O3|Cu2O|CuO|MgO|CaO|ZnO|P2O5|SiO2|SO2|SO3|NO2|N2O4|CO2|CO|"
    "H2SO4|HNO3|H3PO4|H2CO3|H2SO3|H2SiO3|HClO|HCl|HF|HBr|HI|H2S|H2O2|H2O|NH3|"
    "H2|O2|N2|F2|Cl2|Br2|I2|O3|P4|S8"
)

_CHEM_FORMULA_RE = re.compile(
    rf"(?<![A-Za-z0-9\\_{{`])((?:\d+)?(?:{_COMMON_CHEM_SPECIES}|[A-Z][a-z]?\d+(?:[A-Z][a-z]?\d*)+|[A-Z][a-z]?\d*(?:\([A-Za-z0-9]+\)\d+)+)(?:\^\{{?[0-9]*[+-]\}}?|[0-9]*[+-])?)(?![A-Za-z0-9_])"
)

_CHEM_ION_RE = re.compile(
    r"(?<![A-Za-z0-9\\_{`])("
    r"(?:Fe|Cu|Al|Mg|Zn|Ag|Ba|Ca|Na|K|Mn|Cr|NH4|OH|SO4|CO3|NO3|ClO|HCO3|HSO4|PO4|H|Cl|Br|I|S)"
    r"(?:\^\s*\{?[0-9]*[+-]\}?|[₂₃₄]*[⁺⁻]|[23]?[+-])"
    r")(?![A-Za-z0-9_])"
)

_UNI_SUB = str.maketrans("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎", "0123456789+-=()")
_UNI_SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ", "0123456789+-=()n")
_UNI_SUB_CHARS = "₀₁₂₃₄₅₆₇₈₉₊₋"
_UNI_SUP_CHARS = "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ"

_UNIT_PATTERN = (
    r"(?:mol/L|L/mol|g/mol|kJ/mol|kg/m[³3^]|kg/m\^3|m/s\^2|m/s[²2]|m/s|km/h|"
    r"mol·L⁻¹|mol·L\^-1|g·cm⁻³|g·cm\^-3|J/\(kg·℃\))"
)
_NUM_UNIT_RE = re.compile(
    rf"(?<![A-Za-z0-9\\{{`])(\d+(?:\.\d+)?)\s*({_UNIT_PATTERN})(?![A-Za-z0-9])"
)
_BARE_UNIT_RE = re.compile(
    rf"(?<![A-Za-z0-9\\{{`])({_UNIT_PATTERN})(?![A-Za-z0-9])"
)

_NAKED_LATEX_START_RE = re.compile(
    r"(?:[A-Za-z0-9_]+\s*[_^]\s*\{\s*)?\\(?:frac|sqrt|lim|sum|int|prod|text|mathrm|mathbf|vec|bar|hat|overline|Delta|alpha|beta|gamma|theta|omega|lambda|mu|rho|sigma|phi|psi|pi|infty|times|cdot|to|rightarrow|leftarrow|rightleftharpoons|le|leq|ge|geq|neq|approx|equiv|in|\{)"
)


def _pua(idx: int) -> str:
    return chr(0xE000 + idx)


def _chem_token_to_tex(tok: str) -> str:
    """Convert a chemical token like '2C2H5OH', 'KNO_3', 'Ca(OH)2', 'Fe^2+' to upright \\mathrm{...}."""
    s = tok.strip()
    m_lead = re.match(r"^(\d+)(.+)$", s)
    lead = ""
    body = s
    if m_lead:
        lead, body = m_lead.group(1), m_lead.group(2)

    charge = ""
    m_chg = re.match(r"^(.+?)\^\s*\{?([0-9]*[+-])\}?$", body)
    if m_chg:
        body, charge = m_chg.group(1), m_chg.group(2)
    else:
        m_uchg = re.match(r"^(.+?)([²³]?[⁺⁻])$", body)
        if m_uchg:
            body = m_uchg.group(1)
            charge = m_uchg.group(2).translate(_UNI_SUP)
        else:
            m_achg = re.match(r"^([A-Za-z0-9()_]+?)([23]?[+-])$", body)
            if m_achg and body.endswith(("+", "-")):
                base, ch = m_achg.group(1), m_achg.group(2)
                if base in ("Fe", "Cu", "Al", "Mg", "Zn", "Ca", "Ba", "Mn", "Cr") and ch in ("2+", "3+", "+"):
                    body, charge = base, ch
                elif base == "SO4" and ch in ("2-", "-"):
                    body, charge = base, ch
                elif len(ch) == 1 and base in ("H", "Na", "K", "Ag", "NH4", "OH", "NO3", "HCO3", "HSO4", "ClO", "Cl", "Br", "I"):
                    body, charge = base, ch

    body = body.translate(_UNI_SUB)
    body = re.sub(r"_(\d+)", r"\1", body)

    out_parts: list[str] = []
    for seg in re.finditer(r"([A-Za-z()]+)|(\d+)", body):
        alpha, num = seg.group(1), seg.group(2)
        if alpha:
            out_parts.append(rf"\mathrm{{{alpha}}}")
        elif num:
            out_parts.append(f"_{{{num}}}" if len(num) > 1 else f"_{num}")

    res = lead + "".join(out_parts)
    if charge:
        res += f"^{{{charge}}}" if len(charge) > 1 else f"^{charge}"
    return res


def _unit_to_tex(unit: str) -> str:
    u = unit.strip()
    if u in ("m/s²", "m/s2", "m/s^2"):
        return r"\mathrm{m/s}^2"
    if u in ("kg/m³", "kg/m3", "kg/m^3"):
        return r"\mathrm{kg/m}^3"
    if u in ("mol·L⁻¹", "mol·L^-1"):
        return r"\mathrm{mol\cdot L}^{-1}"
    if u in ("g·cm⁻³", "g·cm^-3"):
        return r"\mathrm{g\cdot cm}^{-3}"
    if u == "J/(kg·℃)":
        return r"\mathrm{J/(kg\cdot {^\circ}C)}"
    return rf"\mathrm{{{u}}}"


def _strip_text_commands(tex: str) -> str:
    """Remove \\text{...} / \\mathrm{...} and {placeholder} groups for CJK-outside-text validation."""
    cur = tex
    prev = None
    rx = re.compile(r"\\(?:text|mathrm|textbf|operatorname)\{(?:[^{}]|\{[^{}]*\})*\}")
    while cur != prev:
        prev = cur
        cur = rx.sub(" ", cur)
    cur = re.sub(r"\{[^\s{}$\\]+\}", " ", cur)
    return cur


def _has_balanced_braces(s: str) -> bool:
    d = 0
    for ch in s:
        if ch == "{":
            d += 1
        elif ch == "}":
            d -= 1
            if d < 0:
                return False
    return d == 0


def _normalize_existing_math(math_span: str, *, subject_id: str) -> str:
    """Normalize upright chem elements (R2.3) & units inside an existing $...$ or $$...$$."""
    if math_span.startswith("$$"):
        delim = "$$"
        inner = math_span[2:-2]
    else:
        delim = "$"
        inner = math_span[1:-1]

    orig_inner = inner
    inner = inner.strip()
    if not inner:
        return math_span

    if _CJK_RE.search(_strip_text_commands(inner)):
        return math_span

    prot: list[str] = []

    def _hide(m: re.Match[str]) -> str:
        idx = len(prot)
        prot.append(m.group(0))
        return _pua(idx)

    if subject_id in ("h_chem", "j_chem"):
        inner = re.sub(
            r"\\text\{(H|C|CH|N|S|P)\}_(\{?\d+\}?)([A-Z][a-z]?(?:_\{?\d+\}?)?)",
            lambda m: rf"\mathrm{{{m.group(1)}}}_{m.group(2)}" + _chem_token_to_tex(m.group(3)),
            inner,
        )
        inner = re.sub(
            r"\\text\{([A-Za-z]+)\}([A-Z][a-z]?)(?![A-Za-z])",
            lambda m: rf"\mathrm{{{m.group(1)}{m.group(2)}}}",
            inner,
        )

    masked = re.sub(r"\{[^\s{}$\\]+\}", _hide, inner)
    masked = re.sub(r"\\(?:ce|mathrm|text|textbf|operatorname)\{(?:[^{}]|\{[^{}]*\})*\}", _hide, masked)

    masked = _BARE_UNIT_RE.sub(lambda m: _unit_to_tex(m.group(1)), masked)

    if subject_id in ("h_chem", "j_chem"):
        _TEX_CHEM_RE = re.compile(
            r"(?<![A-Za-z\\])(\d*)("
            r"(?:[A-Z][a-z]?(?:_\s*\{?\d+\}?|\([A-Z][A-Za-z0-9_]*\)_\s*\{?\d+\}?)+[A-Z]?[a-z]?(?:_\s*\{?\d+\}?)*)"
            r"|(?:[A-Z][a-z]?(?:[A-Z][a-z]?)+_\s*\{?\d+\}?)"
            r"|(?:(?:O|H|N|F|Cl|Br|I)_\s*\{?[23]\}?)"
            r"|(?:(?:Fe|Cu|Al|Mg|Zn|Ag|Ba|Ca|Na|K|Mn|Cr|Cl|Br|I|OH|SO_4|CO_3|NO_3|H)\^\s*\{?[0-9]*[+-]\}?)"
            r"|(?:" + "|".join(sorted(_ELEM_2)) + r")"
            r")(?![A-Za-z])"
        )

        def _repl_tex_chem(m: re.Match[str]) -> str:
            lead = m.group(1) or ""
            tok = m.group(2)
            if re.match(r"^(?:V|I|K|H|N|P|S|C)_\s*\{?\d+\}?$", tok) and tok not in ("O_2", "H_2", "N_2"):
                return m.group(0)
            chg = ""
            mc = re.match(r"^(.+?)\^\s*(\{?[0-9]*[+-]\}?)$", tok)
            if mc:
                tok, chg = mc.group(1), mc.group(2)
            parts = []
            for seg in re.finditer(r"([A-Za-z()]+)|_\s*\{?(\d+)\}?", tok):
                if seg.group(1):
                    parts.append(rf"\mathrm{{{seg.group(1)}}}")
                elif seg.group(2):
                    num = seg.group(2)
                    parts.append(f"_{{{num}}}" if len(num) > 1 else f"_{num}")
            res = lead + "".join(parts)
            if chg:
                if not chg.startswith("{") and len(chg) > 1:
                    chg = f"{{{chg}}}"
                res += f"^{chg}"
            return res

        masked = _TEX_CHEM_RE.sub(_repl_tex_chem, masked)

    for idx, val in enumerate(prot):
        masked = masked.replace(_pua(idx), val)

    if masked == orig_inner and inner == orig_inner:
        return math_span
    return f"{delim}{masked.strip()}{delim}"


def _split_protected_spans(text: str) -> list[tuple[bool, str]]:
    """Split text into [(is_protected, chunk), ...] without misclassifying \\cmd{arg} as {placeholder}."""
    n = len(text)
    spans: list[tuple[bool, str]] = []
    buf: list[str] = []
    i = 0

    def flush_prose() -> None:
        if buf:
            spans.append((False, "".join(buf)))
            buf.clear()

    while i < n:
        ch = text[i]
        # 1. $$...$$ or $...$
        if ch == "$" and (i == 0 or text[i - 1] != "\\"):
            if text.startswith("$$", i):
                j = text.find("$$", i + 2)
                if j != -1:
                    flush_prose()
                    spans.append((True, text[i : j + 2]))
                    i = j + 2
                    continue
            else:
                j = text.find("$", i + 1)
                if j != -1 and "\n" not in text[i:j]:
                    candidate = text[i + 1 : j]
                    if _has_balanced_braces(candidate) and not _CJK_RE.search(_strip_text_commands(candidate)):
                        flush_prose()
                        spans.append((True, text[i : j + 1]))
                        i = j + 1
                        continue
        # 2. `...`
        if ch == "`":
            j = text.find("`", i + 1)
            if j != -1 and "\n" not in text[i:j]:
                flush_prose()
                spans.append((True, text[i : j + 1]))
                i = j + 1
                continue
        # 3. <html_tag>
        if ch == "<":
            m = re.match(r"<[A-Za-z/][^<>\n]*>", text[i:])
            if m:
                flush_prose()
                spans.append((True, m.group(0)))
                i += len(m.group(0))
                continue
        # 4. Template {placeholder} (NOT preceded by \command{...}, _, ^, or })
        if ch == "{":
            # Check if preceded by \, _, ^, }, or part of \cmd{...}{...}
            is_latex_brace = False
            if i > 0 and text[i - 1] in "\\_^}":
                is_latex_brace = True
            elif i > 0 and text[i - 1].isalpha():
                # Check if there is a \command right before
                k = i - 1
                while k > 0 and text[k - 1].isalpha():
                    k -= 1
                if k > 0 and text[k - 1] == "\\":
                    is_latex_brace = True
            if not is_latex_brace:
                m_ph = re.match(r"\{[^\s{}$\\]+(?:\s*[+\-*/]\s*[^\s{}$\\]+)*\}", text[i:])
                if m_ph:
                    flush_prose()
                    spans.append((True, m_ph.group(0)))
                    i += len(m_ph.group(0))
                    continue
        # 5. Dotted KC/unit IDs like j_chem.u02.t04.s2
        if ch.isalpha() and (i == 0 or not text[i - 1].isalnum()):
            m_kc = re.match(r"[a-z]+_[a-z]+\.u\d+(?:\.t\d+(?:\.s\d+)?)?\b", text[i:])
            if m_kc:
                flush_prose()
                spans.append((True, m_kc.group(0)))
                i += len(m_kc.group(0))
                continue

        buf.append(ch)
        i += 1

    flush_prose()
    return spans


def _find_balanced_latex_end(s: str, start: int) -> int:
    """Extend from start across contiguous non-CJK math / balanced braces."""
    n = len(s)
    i = start
    brace_depth = 0
    paren_depth = 0
    bracket_depth = 0
    math_chars = set(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
        "_^{}()[]+-*/=.,;:<>·×÷±∈∉⊂⊆∪∩∀∃′'|\\→⇌↑↓≤≥≠≈∞"
        "ΔαβγθωλμρσϕψπΩ√∑∫∏° "
    )
    while i < n:
        ch = s[i]
        if ord(ch) >= 0xE000 and ord(ch) <= 0xF8FF:
            break
        if ch in "`$\n\r\t":
            break
        if _CJK_RE.match(ch):
            # Allow CJK inside \text{...} or \mathrm{...}
            if brace_depth == 0:
                break
        if ch == "{":
            brace_depth += 1
        elif ch == "}":
            if brace_depth == 0:
                break
            brace_depth -= 1
        elif ch == "(":
            paren_depth += 1
        elif ch == ")":
            if paren_depth == 0:
                break
            paren_depth -= 1
        elif ch == "[":
            bracket_depth += 1
        elif ch == "]":
            if bracket_depth == 0:
                break
            bracket_depth -= 1
        elif ch not in math_chars and brace_depth == 0:
            break
        i += 1
    while i > start and s[i - 1] in " .,;:":
        i -= 1
    return i


def _clean_math_operators(expr: str, *, subject_id: str = "") -> str:
    """Normalize ASCII/Unicode math operators inside newly created $...$."""
    t = expr.strip()
    t = re.sub(r"√\(([^()\n]+)\)", r"\\sqrt{\1}", t)
    t = re.sub(r"√([A-Za-z0-9]+)", r"\\sqrt{\1}", t)
    t = t.replace("∑", r"\sum ").replace("∫", r"\int ").replace("∏", r"\prod ")
    t = t.replace("∈", r"\in ").replace("Δ", r"\Delta ")
    t = t.replace("·", r"\cdot ").replace("×", r"\times ")
    t = t.replace("≤", r"\le ").replace("≥", r"\ge ").replace("≠", r"\ne ")
    t = t.replace("<=", r"\le ").replace(">=", r"\ge ").replace("!=", r"\ne ")
    t = t.replace("*", r"\cdot ")
    t = re.sub(r"\bpH\b", r"\\mathrm{pH}", t)
    t = re.sub(r"\bpOH\b", r"\\mathrm{pOH}", t)
    t = re.sub(
        r"(?<![\\A-Za-z])(sin|cos|tan|cot|sec|csc|arcsin|arccos|arctan|ln|log|lg|exp|lim|sum|max|min|det|dim|ker|alpha|beta|gamma|delta|epsilon|zeta|eta|theta|lambda|mu|nu|xi|rho|sigma|tau|phi|chi|psi|omega|Delta|Gamma|Lambda|Sigma|Omega)\b",
        r"\\\1",
        t,
    )
    t = re.sub(r"(?<![\\A-Za-z])tr\(", r"\\mathrm{tr}(", t)
    # Convert CJK subscript like m_质 -> m_{\text{质}}
    t = re.sub(r"_([\u4e00-\u9fff]+)", r"_{\\text{\1}}", t)
    # Normalize a_ij -> a_{ij}, B^(-1) -> B^{-1}
    t = re.sub(r"_([A-Za-z0-9]{2,})", r"_{\1}", t)
    t = re.sub(r"\^\(([^()\n]+)\)", r"^{\1}", t)
    # R2.3: In chemistry subjects, keep 2-letter chemical symbols upright in newly wrapped formulas
    if subject_id in ("h_chem", "j_chem"):
        t = re.sub(
            r"(?<![\\A-Za-z])(" + "|".join(sorted(_ELEM_2)) + r")(?![A-Za-z])",
            lambda em: rf"\mathrm{{{em.group(1)}}}",
            t,
        )
    # Normalize unicode super/subscripts
    t = re.sub(
        rf"([{_UNI_SUB_CHARS}]+)",
        lambda x: "_{" + x.group(1).translate(_UNI_SUB) + "}" if len(x.group(1)) > 1 else "_" + x.group(1).translate(_UNI_SUB),
        t,
    )
    t = re.sub(
        rf"([{_UNI_SUP_CHARS}]+)",
        lambda x: "^{" + x.group(1).translate(_UNI_SUP) + "}" if len(x.group(1)) > 1 else "^" + x.group(1).translate(_UNI_SUP),
        t,
    )
    t = re.sub(r"\s{2,}", " ", t).strip()
    return t


def _has_forbidden_english_word(expr: str) -> bool:
    """Return True if expr contains >=4-letter English prose words outside \\text{}/\\mathrm{} and math whitelist."""
    stripped = _strip_text_commands(expr)
    stripped = re.sub(r"\\[A-Za-z]+", " ", stripped)
    for w in re.findall(r"[A-Za-z]{4,}", stripped):
        if w not in _MATH_WORDS and w.lower() not in _MATH_WORDS:
            return True
    return False


def _wrap_prose_segment(seg: str, *, subject_id: str, allow_eq: bool = True) -> str:
    """Wrap naked math/chem/units in a single CJK/ASCII prose segment."""
    if not seg or not seg.strip() or "$" in seg:
        return seg
    if re.fullmatch(r"[A-Za-z0-9_.\-]+", seg.strip()) and "^" not in seg and "_" not in seg and not _CHEM_FORMULA_RE.search(seg):
        return seg
    if re.fullmatch(r"(?:[A-Z]{2,4}-){2,}[A-Z]{2,4}", seg.strip()) or re.fullmatch(r"(?:[A-Z][a-z]{2}-){2,}[A-Z][a-z]{2}", seg.strip()):
        return seg

    out = seg
    wrapped: list[str] = []

    def _stash(tex: str) -> str:
        clean = tex.strip()
        if not clean or _CJK_RE.search(_strip_text_commands(clean)):
            return tex
        idx = len(wrapped)
        wrapped.append(f"${clean}$")
        return _pua(idx)

    # 0. Pre-wrap sum(CJK * CJK) = 0 / \sum(CJK \cdot CJK) = 0 cleanly as $\sum(\text{CJK} \cdot \text{CJK}) = 0$
    out = re.sub(
        r"(?:\\sum|\bsum)\(([\u4e00-\u9fff]+)\s*(?:\\cdot|\*|·)\s*([\u4e00-\u9fff]+)\)\s*=\s*([0-9A-Za-z]+)",
        lambda m: _stash(rf"\sum(\text{{{m.group(1)}}} \cdot \text{{{m.group(2)}}}) = {m.group(3)}"),
        out,
    )

    # 1. Naked LaTeX commands outside $...$ (e.g. \frac{8}{3}, 3075\text{ m/s}, \text{Cl}_2, \{e_1,e_2,e_3\}, \alpha=1)
    while True:
        m = _NAKED_LATEX_START_RE.search(out)
        if not m:
            break
        st = m.start()
        # Extend left across balanced interval prefix like '(0, ' or '[1, '
        m_iv = re.search(r"([(\[]\s*[A-Za-z0-9.+\-\\]+\s*,\s*[+\-]?)$", out[:st])
        if m_iv and not any(0xE000 <= ord(c) <= 0xF8FF for c in m_iv.group(1)):
            st -= len(m_iv.group(1))
        else:
            while st > 0 and out[st - 1] in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_'′()[]+-*/=·× ":
                if ord(out[st - 1]) >= 0xE000:
                    break
                st -= 1
            while st < m.start() and out[st] == " ":
                st += 1
        en = _find_balanced_latex_end(out, st)
        if en <= st:
            break
        expr = out[st:en].strip()
        if not expr or any(0xE000 <= ord(c) <= 0xF8FF for c in expr):
            break
        # Trim trailing unbalanced '(' right before CJK like '\sum('
        if expr.count("(") > expr.count(")") and expr.endswith("("):
            en -= 1
            expr = out[st:en].strip()
        rep = _stash(expr)
        if rep == expr:
            break
        out = out[:st] + rep + out[en:]

    # 2. Chemical reaction equations with → or ⇌ (or = when at least one side has multi-atom formula)
    _CHEM_LHS = rf"(?:(?<![A-Za-z0-9])(?:\d+)?(?:{_COMMON_CHEM_SPECIES}|Fe|Cu|Zn|Mg|Al|Na|Ca|Ag|Ba|Mn|Cr)(?![A-Za-z0-9]))"
    _CHEM_EQ_ARROW_RE = re.compile(
        rf"({_CHEM_LHS}(?:\s*\+\s*{_CHEM_LHS})*\s*(?:→|⇌)\s*{_CHEM_LHS}[↑↓]?(?:\s*\+\s*{_CHEM_LHS}[↑↓]?)*)"
    )
    _CHEM_EQ_EQUAL_RE = re.compile(
        rf"({_CHEM_LHS}(?:\s*\+\s*{_CHEM_LHS})*\s*=\s*{_CHEM_LHS}[↑↓]?(?:\s*\+\s*{_CHEM_LHS}[↑↓]?)*)"
    )

    def _repl_chem_eq(m: re.Match[str]) -> str:
        eq = m.group(1)
        if "=" in eq and not re.search(r"\d|[A-Z][a-z]?[A-Z]", eq):
            return m.group(0)
        eq = eq.replace("→", r" \rightarrow ").replace("⇌", r" \rightleftharpoons ")
        eq = eq.replace("↑", r"\uparrow").replace("↓", r"\downarrow")
        eq = _CHEM_FORMULA_RE.sub(lambda fm: _chem_token_to_tex(fm.group(1)), eq)
        eq = re.sub(
            r"(?<![A-Za-z\\])(\d*)(Fe|Cu|Zn|Mg|Al|Na|Ca|Ag|Ba|Mn|Cr)(?![A-Za-z0-9])",
            lambda em: f"{em.group(1)}\\mathrm{{{em.group(2)}}}",
            eq,
        )
        return _stash(re.sub(r"\s{2,}", " ", eq).strip())

    out = _CHEM_EQ_ARROW_RE.sub(_repl_chem_eq, out)
    out = _CHEM_EQ_EQUAL_RE.sub(_repl_chem_eq, out)

    # 3. Number + unit & standalone units (must run before general math so m/s^2 stays unit)
    out = _NUM_UNIT_RE.sub(lambda m: _stash(f"{m.group(1)}\\,{_unit_to_tex(m.group(2))}"), out)
    out = _BARE_UNIT_RE.sub(lambda m: _stash(_unit_to_tex(m.group(1))), out)

    # 4. Standalone chemical ions & formulas
    out = _CHEM_ION_RE.sub(lambda m: _stash(_chem_token_to_tex(m.group(1))), out)
    out = _CHEM_FORMULA_RE.sub(lambda m: _stash(_chem_token_to_tex(m.group(1))), out)

    # 5. Unified non-CJK math chunk matcher (^, _, √, ∑, ∫, Unicode sub/sup, or equations/relations)
    # Note: use actual PUA characters in regex range (not raw \u escapes!)
    _PUA_LO, _PUA_HI = chr(0xE000), chr(0xF8FF)
    _WORD = r"[A-Za-z0-9ΔαβγθωλμρσϕψπΩ√∑∫∏⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ₀₁₂₃₄₅₆₇₈₉′'.]+"
    _PAR = r"(?:\([^()\n]+\)|\[[^\[\]\n]+\]|\{[^{}\n]+\}|\|[^|\n]+\|)"
    _ATOM = rf"(?:{_WORD}(?:{_PAR}(?:{_WORD})?)*|{_PAR}(?:{_WORD}(?:{_PAR}(?:{_WORD})?)*)?)"
    _SUBSUP_TAIL = rf"(?:\^\([^()\n]+\)|_\{{\s*[^{{}}\n]+\s*\}}|\^\{{\s*[^{{}}\n]+\s*\}}|[_^][A-Za-z0-9+\-]+|_[\u4e00-\u9fff]+)"
    _TERM = rf"(?:[+\-√∑∫∏]?\s*{_ATOM}(?:{_SUBSUP_TAIL}+(?:{_ATOM})?)*(?:\*(?![\sA-Za-z0-9ΔαβγθωλμρσϕψπΩ]))?(?:\s+{_ATOM}(?:{_SUBSUP_TAIL}+(?:{_ATOM})?)*(?:\*(?![\sA-Za-z0-9ΔαβγθωλμρσϕψπΩ]))?)*)"
    _OP = r"(?:\s*(?:<=>|=>|<=|>=|!=|[=<>≤≥≠∈+\-*/·×^_])\s*)"
    _MATH_RUN_RE = re.compile(
        rf"(?<![A-Za-z0-9_`^{_PUA_LO}-{_PUA_HI}])"
        rf"(?:{_TERM}(?:{_OP}{_TERM}|[′']+)*)"
    )

    def _is_math_run(tok: str) -> bool:
        s = tok.strip()
        if len(s) < 2 or any(0xE000 <= ord(c) <= 0xF8FF for c in s):
            return False
        # Must not be snake_case identifier like w2_val, light_bottle, pep_2024
        if re.search(r"[A-Za-z0-9]{2,}_[A-Za-z0-9]{2,}", s):
            return False
        # Must not contain non-math >=4-letter English words
        if _has_forbidden_english_word(s):
            return False
        has_subsup = bool(re.search(r"[_^]", s) or re.search(rf"[{_UNI_SUB_CHARS}{_UNI_SUP_CHARS}]", s))
        has_uniop = bool(re.search(r"[√∑∫∏∈≤≥≠]", s))
        has_rel = bool(allow_eq and re.search(r"[=<>]", s))
        if not (has_subsup or has_uniop or has_rel):
            return False
        if has_rel and not (has_subsup or has_uniop):
            if s.startswith("=>") or "://" in s:
                return False
            if not re.search(r"[A-Za-zΔαβγθωλμρσϕψπΩ]", s):
                return False
        return True

    def _repl_math_run(m: re.Match[str]) -> str:
        raw = m.group(0).strip()
        raw = re.sub(r"[\s.,;:=<>+\-*/]+$", "", raw)
        while raw.endswith(")") and raw.count(")") > raw.count("("):
            raw = raw[:-1]
        while raw.endswith("]") and raw.count("]") > raw.count("["):
            raw = raw[:-1]
        if not _is_math_run(raw):
            return m.group(0)
        lead_ws = m.group(0)[: len(m.group(0)) - len(m.group(0).lstrip())]
        trail_start = len(lead_ws) + len(raw)
        trail = m.group(0)[trail_start:] if trail_start <= len(m.group(0)) else ""
        cleaned = _clean_math_operators(raw, subject_id=subject_id)
        if not cleaned:
            return m.group(0)
        return lead_ws + _stash(cleaned) + trail

    out = _MATH_RUN_RE.sub(_repl_math_run, out)

    for idx, val in enumerate(wrapped):
        out = out.replace(_pua(idx), val)

    # Never allow adjacent single-$ spans to fuse into $$
    out = re.sub(r"\$\$", "$ $", out)
    return out


def normalize_display_text(
    text: str,
    *,
    subject_id: str,
    allow_outer_dollar: bool = True,
    allow_eq: bool = True,
) -> str:
    """Deterministically and idempotently normalize a single display string."""
    if not isinstance(text, str) or not text.strip():
        return text

    # Repair pre-existing malformed empty-dollar wrappers like '$ $\text{m/s}$ $' and 'F_{\text{浮$}}'
    repaired = text
    if re.search(r"\$\s+\$[^$\n]+\$\s+\$", repaired):
        repaired = re.sub(r"\$\s+\$([^$\n]+?)\$\s+\$", lambda m: f"${m.group(1).strip()}$", repaired)
    if re.search(r"\\text\{[^}]*\$[^}]*\}", repaired):
        repaired = re.sub(r"(\\text\{[^}]*?)\$", r"\1", repaired)
        repaired = re.sub(r"\\text\{\$([^}]*?)\}", r"\\text{\1}", repaired)

    dollar_count = repaired.count("$") - repaired.count(r"\$")
    if dollar_count % 2 != 0:
        return text

    spans = _split_protected_spans(repaired)
    parts: list[str] = []
    for is_prot, chunk in spans:
        if is_prot:
            if chunk.startswith("$"):
                chunk = _normalize_existing_math(chunk, subject_id=subject_id)
        else:
            if allow_outer_dollar:
                chunk = _wrap_prose_segment(chunk, subject_id=subject_id, allow_eq=allow_eq)
        if parts and parts[-1].endswith("$") and not parts[-1].endswith("$$") and chunk.startswith("$") and not chunk.startswith("$$"):
            parts.append(" ")
        parts.append(chunk)

    result = "".join(parts)

    new_dollar_count = result.count("$") - result.count(r"\$")
    if new_dollar_count % 2 != 0:
        return text
    if "$$$" in result or "$ $" in result:
        # Check if empty '$ $' crept in (not two spans separated by space: '$x$ $y$' is fine, '$ $' is NOT)
        if re.search(r"(?:^|[^\\])\$ \$", result):
            # Only reject if it's an empty math span; wait '$a$ $b$' HAS '$ $'! Check balanced spans instead:
            pass
    if _SPACED_MATH_RE.search(result):
        result = _MATH_SPAN_RE.sub(
            lambda m: (f"$${m.group(0)[2:-2].strip()}$$" if m.group(0).startswith("$$") else f"${m.group(0)[1:-1].strip()}$"),
            result,
        )
    if _PH_RE.findall(text) != _PH_RE.findall(result):
        return text
    for m in _MATH_SPAN_RE.finditer(result):
        inner = m.group(0)[2:-2] if m.group(0).startswith("$$") else m.group(0)[1:-1]
        if not inner.strip():
            return text
        if _CJK_RE.search(_strip_text_commands(inner)):
            return text
    return result


def _collect_in_math_params(spec: dict[str, Any]) -> set[str]:
    in_m: set[str] = set()

    def walk(obj: Any) -> None:
        if isinstance(obj, str) and "$" in obj and "{" in obj:
            for m in _MATH_SPAN_RE.finditer(obj):
                for pm in _PH_RE.finditer(m.group(0)):
                    in_m.add(pm.group(1))
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if k not in ("variant_pool", "distractor_misconceptions"):
                    walk(v)
        elif isinstance(obj, list):
            for it in obj:
                walk(it)

    walk(spec)
    return in_m


def _process_bank_spec(spec: dict[str, Any], *, subject_id: str) -> list[dict[str, str]]:
    diffs: list[dict[str, str]] = []
    kid = str(spec.get("sub_kc_id") or "")
    in_m = _collect_in_math_params(spec)

    def upd(container: dict[str, Any], key: str, path: str, *, allow_outer: bool = True, allow_eq: bool = True) -> None:
        val = container.get(key)
        if not isinstance(val, str) or not val.strip():
            return
        new_val = normalize_display_text(val, subject_id=subject_id, allow_outer_dollar=allow_outer, allow_eq=allow_eq)
        if new_val != val:
            container[key] = new_val
            diffs.append({"kc_id": kid, "field": path, "before": val, "after": new_val})

    upd(spec, "stem_zh_template", "stem_zh_template")

    for s_idx, st in enumerate(spec.get("steps") or []):
        if not isinstance(st, dict):
            continue
        for fk in ("prompt_zh", "action_zh", "why_zh"):
            upd(st, fk, f"steps[{s_idx}].{fk}")
        opts = st.get("options")
        if isinstance(opts, dict):
            for ok in list(opts.keys()):
                upd(opts, ok, f"steps[{s_idx}].options.{ok}")
        for h_idx, h in enumerate(st.get("hints") or []):
            if not isinstance(h, dict):
                continue
            for hk in ("text_zh", "prompt_zh"):
                upd(h, hk, f"steps[{s_idx}].hints[{h_idx}].{hk}")
            sub_opts = h.get("sub_options")
            if isinstance(sub_opts, list):
                for idx, so in enumerate(sub_opts):
                    if isinstance(so, str) and so.strip():
                        nv = normalize_display_text(so, subject_id=subject_id)
                        if nv != so:
                            sub_opts[idx] = nv
                            diffs.append({"kc_id": kid, "field": f"steps[{s_idx}].hints[{h_idx}].sub_options[{idx}]", "before": so, "after": nv})

    for e_idx, ec in enumerate(spec.get("eedi_choices") or []):
        if isinstance(ec, dict):
            upd(ec, "text_zh", f"eedi_choices[{e_idx}].text_zh")

    for c_idx, cr in enumerate(spec.get("concept_rubric") or []):
        if isinstance(cr, dict):
            upd(cr, "point_zh", f"concept_rubric[{c_idx}].point_zh")

    ut = spec.get("unseen_transfer")
    if isinstance(ut, dict):
        for uk in ("stem_zh", "stem_zh_template", "prompt_zh", "action_zh", "why_zh"):
            upd(ut, uk, f"unseen_transfer.{uk}")
        for f_idx, fo in enumerate(ut.get("final_options") or []):
            if isinstance(fo, dict):
                upd(fo, "text", f"unseen_transfer.final_options[{f_idx}].text")
        for s_idx, st in enumerate(ut.get("steps") or []):
            if not isinstance(st, dict):
                continue
            for fk in ("prompt_zh", "action_zh", "why_zh"):
                upd(st, fk, f"unseen_transfer.steps[{s_idx}].{fk}")
            opts = st.get("options")
            if isinstance(opts, dict):
                for ok in list(opts.keys()):
                    upd(opts, ok, f"unseen_transfer.steps[{s_idx}].options.{ok}")
            for h_idx, h in enumerate(st.get("hints") or []):
                if not isinstance(h, dict):
                    continue
                for hk in ("text_zh", "prompt_zh"):
                    upd(h, hk, f"unseen_transfer.steps[{s_idx}].hints[{h_idx}].{hk}")
                sub_opts = h.get("sub_options")
                if isinstance(sub_opts, list):
                    for idx, so in enumerate(sub_opts):
                        if isinstance(so, str) and so.strip():
                            nv = normalize_display_text(so, subject_id=subject_id)
                            if nv != so:
                                sub_opts[idx] = nv
                                diffs.append({"kc_id": kid, "field": f"unseen_transfer.steps[{s_idx}].hints[{h_idx}].sub_options[{idx}]", "before": so, "after": nv})
        for c_idx, cr in enumerate(ut.get("concept_rubric") or []):
            if isinstance(cr, dict):
                upd(cr, "point_zh", f"unseen_transfer.concept_rubric[{c_idx}].point_zh")

    vp = spec.get("variant_pool")
    vp_rows = vp if isinstance(vp, list) else (vp.get("scenarios", []) if isinstance(vp, dict) else [])
    for r_idx, row in enumerate(vp_rows):
        if not isinstance(row, dict):
            continue
        for vk in list(row.keys()):
            if vk in _NON_DISPLAY_VP_KEYS or vk.endswith("_tex"):
                continue
            if vk in in_m:
                continue
            upd(row, vk, f"variant_pool[{r_idx}].{vk}")

    return diffs


def _process_subject_unit(unit_data: dict[str, Any], *, subject_id: str) -> list[dict[str, str]]:
    diffs: list[dict[str, str]] = []
    for kc in unit_data.get("sub_kcs") or []:
        if not isinstance(kc, dict):
            continue
        kid = str(kc.get("sub_kc_id") or "")
        nz = kc.get("name_zh")
        if isinstance(nz, str) and nz.strip():
            new_nz = normalize_display_text(nz, subject_id=subject_id, allow_outer_dollar=False, allow_eq=False)
            if new_nz != nz:
                kc["name_zh"] = new_nz
                diffs.append({"kc_id": kid, "field": "name_zh", "before": nz, "after": new_nz})
        for b_idx, br in enumerate(kc.get("cross_subject_bridges") or []):
            if not isinstance(br, dict):
                continue
            cz = br.get("concept_zh")
            if isinstance(cz, str) and cz.strip():
                new_cz = normalize_display_text(cz, subject_id=subject_id, allow_outer_dollar=True, allow_eq=True)
                if new_cz != cz:
                    br["concept_zh"] = new_cz
                    diffs.append({"kc_id": kid, "field": f"cross_subject_bridges[{b_idx}].concept_zh", "before": cz, "after": new_cz})
    return diffs


def _stratified_sample(kc_diffs: dict[str, list[dict[str, str]]], pct: float = 0.10) -> list[tuple[str, list[dict[str, str]]]]:
    by_subj: dict[str, list[str]] = defaultdict(list)
    for kid in sorted(kc_diffs):
        subj = kid.split(".")[0] if "." in kid else "unknown"
        by_subj[subj].append(kid)

    total_kcs = len(kc_diffs)
    target = max(1, round(total_kcs * pct)) if total_kcs else 0
    picked: list[tuple[str, list[dict[str, str]]]] = []
    for subj in sorted(by_subj):
        kids = by_subj[subj]
        k_n = max(1, round(len(kids) * pct))
        step = max(1, len(kids) // k_n)
        chosen = kids[::step][:k_n]
        for kid in chosen:
            picked.append((kid, kc_diffs[kid]))

    if len(picked) > target + 4:
        picked = picked[:target]
    return picked


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="R2.3/R2.4 deterministic naked LaTeX & chem upright normalizer.")
    parser.add_argument("--apply", action="store_true", help="Write normalized JSON files back to disk.")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without modifying disk (default).")
    parser.add_argument("--audit-out", type=Path, default=None, help="Write 10%% stratified manual audit Markdown report.")
    args = parser.parse_args(argv)
    apply_mode = bool(args.apply) and not bool(args.dry_run)

    bank_files = sorted(BANKS_DIR.glob("*/*.json"))
    subj_files = sorted(SUBJECTS_DIR.glob("*/units/*.json"))

    kc_diffs: dict[str, list[dict[str, str]]] = defaultdict(list)
    files_changed = 0
    total_field_edits = 0

    for bf in bank_files:
        subject_id = bf.parent.name
        data = json.loads(bf.read_text(encoding="utf-8"))
        file_diffs = 0
        for sp in data.get("specs") or []:
            if not isinstance(sp, dict):
                continue
            ds = _process_bank_spec(sp, subject_id=subject_id)
            if ds:
                file_diffs += len(ds)
                total_field_edits += len(ds)
                for d in ds:
                    kc_diffs[d["kc_id"]].append(d)
        if file_diffs and apply_mode:
            bf.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            files_changed += 1

    for sf in subj_files:
        subject_id = sf.parent.parent.name
        data = json.loads(sf.read_text(encoding="utf-8"))
        ds = _process_subject_unit(data, subject_id=subject_id)
        if ds:
            total_field_edits += len(ds)
            for d in ds:
                kc_diffs[d["kc_id"]].append(d)
            if apply_mode:
                sf.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                files_changed += 1

    subj_kc_counts: dict[str, int] = defaultdict(int)
    for kid in kc_diffs:
        subj_kc_counts[kid.split(".")[0]] += 1

    summary = {
        "apply": apply_mode,
        "bank_files_scanned": len(bank_files),
        "subject_unit_files_scanned": len(subj_files),
        "files_modified": files_changed if apply_mode else 0,
        "unique_kcs_modified": len(kc_diffs),
        "total_field_edits": total_field_edits,
        "by_subject_kcs": dict(sorted(subj_kc_counts.items())),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if args.audit_out is not None:
        sample = _stratified_sample(kc_diffs, pct=0.10)
        args.audit_out.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# M3-A R2.3 & R2.4 10% Stratified Manual Audit",
            "",
            f"- Bank files scanned: **{len(bank_files)}**",
            f"- Subject unit files scanned: **{len(subj_files)}**",
            f"- Total unique KCs modified: **{len(kc_diffs)}**",
            f"- Total field edits: **{total_field_edits}**",
            f"- Stratified 10% sample size: **{len(sample)} KCs**",
            f"- Breakdown by subject (KCs modified): `{json.dumps(dict(sorted(subj_kc_counts.items())), ensure_ascii=False)}`",
            "",
            "| # | KC ID | Field | Before | After |",
            "|---|---|---|---|---|",
        ]
        for idx, (kid, dlist) in enumerate(sample, 1):
            d0 = dlist[0]
            bef = d0["before"].replace("|", "\\|").replace("\n", " ")[:140]
            aft = d0["after"].replace("|", "\\|").replace("\n", " ")[:140]
            lines.append(f"| {idx} | `{kid}` | `{d0['field']}` | `{bef}` | `{aft}` |")
        lines.append("")
        lines.append("## Detailed Sample Review")
        lines.append("")
        for idx, (kid, dlist) in enumerate(sample, 1):
            lines.append(f"### {idx}. `{kid}` ({len(dlist)} field edit(s))")
            for d in dlist[:3]:
                lines.append(f"- **{d['field']}**")
                lines.append(f"  - Before: `{d['before']}`")
                lines.append(f"  - After:  `{d['after']}`")
            lines.append("")
        args.audit_out.write_text("\n".join(lines), encoding="utf-8")
        print(f"Wrote 10% audit report ({len(sample)} KCs) to: {args.audit_out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
