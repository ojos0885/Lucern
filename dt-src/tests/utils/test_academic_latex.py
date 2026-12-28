"""The Python wheel and browser consume the same academic math contract."""

import json

import pytest

from deeptutor.utils.latex.balanced import read_group
from deeptutor.utils.latex.json_escape import sanitize_latex_json_escapes
from deeptutor.utils.latex.macros import expand_macros, normalize_extended_latex
from deeptutor.utils.latex.mhchem import expand_mhchem
from deeptutor.utils.latex.refs import resolve_equation_refs
from deeptutor.utils.latex.scanner import extract_math_islands, scan_spans
from deeptutor.utils.latex.spec_loader import academic_spec


@pytest.mark.parametrize("example", academic_spec()["goldens"])
def test_normalization_matches_shared_examples(example):
    assert normalize_extended_latex(example["tex"]) == example["normalized"]


def test_formulas_ignore_currency_and_code():
    source = (
        "Pay $5 and $10. Keep "
        + chr(96)
        + "$a$"
        + chr(96)
        + " and $z$\n~~~text\n$$code$$\n~~~\n"
        + r"\(\alpha\) \[b=c\]"
    )
    assert [s.body for s in extract_math_islands(source)] == ["z", r"\alpha", "b=c"]
    assert "".join(source[s.start : s.end] for s in scan_spans(source)) == source


def test_groups_and_nested_academic_macros():
    assert read_group(r"[x{]}y]z", 0, "[", "]") == ("x{]}y", 7)
    assert read_group(r"{x\}y}", 0) == (r"x\}y", 6)
    assert read_group("{x", 0) is None
    assert expand_macros(r"\norm{\bm{x}}") == r"\left\|\boldsymbol{x}\right\|"
    assert expand_macros(r"\qty[x+y]") == r"\left[x+y\right]"
    assert expand_macros(r"\dv{x}") == r"\dv{x}"


def test_equation_references_preserve_code():
    code = chr(96) + r"\eqref{eq:e}" + chr(96)
    source = r"See \eqref{eq:e}. $$E=mc^2\label{eq:e}$$ " + code
    assert (
        resolve_equation_refs(source)
        == r"See [(1)](#dt-eq-eq-e). $$E=mc^2\label{eq:e}\tag{1}$$ " + code
    )


def test_chemical_subscripts_units_and_arrows():
    assert (
        expand_mhchem(r"\ce{2H2 + O2 -> 2H2O}")
        == r"2\mathrm{H}_{2} + \mathrm{O}_{2} \rightarrow 2\mathrm{H}_{2}\mathrm{O}"
    )
    assert expand_mhchem(r"\pu{4 kg}") == r"4\,\mathrm{kg}"


def test_ionic_charge_arrow_conditions_and_unit_exponents():
    assert expand_mhchem(r"\ce{Ca^2+ + Cl-}") == r"\mathrm{Ca}^{2+} + \mathrm{Cl}^{-}"
    assert expand_mhchem(r"\ce{A ->[warm][slow] B}") == (
        r"\mathrm{A} \overset{\text{warm}}{\underset{\text{slow}}{\rightarrow}} \mathrm{B}"
    )
    assert expand_mhchem(r"\pu{9.81 m s-2}") == r"9.81\,\mathrm{m}\,\mathrm{s}^{-2}"


def test_single_tex_escapes_are_repaired_without_damaging_json_escapes():
    raw = r'{"tex":"\frac{\beta}{\theta}+\comm{x}{y}+\eqref{a}", "ordinary":"one\ntwo\tthree\u4e00", "encoded":"\\nabla"}'
    assert json.loads(sanitize_latex_json_escapes(raw)) == {
        "tex": r"\frac{\beta}{\theta}+\comm{x}{y}+\eqref{a}",
        "ordinary": "one\ntwo\tthree一",
        "encoded": r"\nabla",
    }
    assert sanitize_latex_json_escapes(
        sanitize_latex_json_escapes(raw)
    ) == sanitize_latex_json_escapes(raw)


@pytest.mark.parametrize("delimiter", ["$", "$$"])
def test_display_exponential_after_json_newline_remains_an_exponential(delimiter):
    math = delimiter + "\ne^{x^2}-1\\sim x^2\n" + delimiter
    source = json.dumps({"board_markdown": math})
    repaired = sanitize_latex_json_escapes(source)
    assert json.loads(repaired)["board_markdown"] == math
    assert sanitize_latex_json_escapes(repaired) == repaired
    # A relation inside a formula may have been sent as an unescaped TeX command.
    raw = r'{"board_markdown":"$x\ne y$ or $x\neq 0$, $a\ne^2 b$"}'
    assert json.loads(sanitize_latex_json_escapes(raw))["board_markdown"] == (
        r"$x\ne y$ or $x\neq 0$, $a\ne^2 b$"
    )
