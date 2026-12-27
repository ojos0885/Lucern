"""Content checks for the same bilingual data used by the sheet, PDF and Markdown."""

from deeptutor.services.practice.closed_loop_engine.exam_review_content import (
    _SUBJECT_CORE_FORMULAS,
    _SUBJECT_REDLINES,
)


def test_integration_by_parts_shows_both_integrals_without_a_dangling_comma():
    for lang in ("zh", "en"):
        card = _SUBJECT_CORE_FORMULAS["u_calc"][2]
        formula = card["formula_" + lang]
        assert formula.count(r"\int") == 2
        assert formula.startswith(r"$\displaystyle")
        assert formula.endswith("$")
        assert r"u\,dv" in formula and r"v\,du" in formula
        assert "$dv$" in card["conclusion_" + lang]


def test_calculus_conditions_are_explicit_for_centered_series_and_variable_limits():
    formulas = _SUBJECT_CORE_FORMULAS["u_calc"]
    for lang in ("zh", "en"):
        assert r"x_0\pm R" in _SUBJECT_REDLINES["u_calc"][2]["rx_" + lang]
        assert r"\partial" in formulas[3]["conclusion_" + lang]
        assert "$[a,b]$" in formulas[1]["conclusion_" + lang]
        assert "$(a,b)$" in formulas[1]["conclusion_" + lang]
    assert "极限存在" in formulas[4]["formula_zh"]
    assert "limit exists" in formulas[4]["formula_en"]
