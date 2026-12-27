"""Every shipped whiteboard card must preserve the scope of its local checks."""

import gzip
import json
from pathlib import Path
import re

from deeptutor.learning import whiteboard_compiler
from deeptutor.services.formula_anatomy.sympy_sandbox import (
    _split_top_level_equals,
    normalize_formula_latex,
    verify_formula_with_sympy,
)


def test_course_cards_do_not_certify_a_product_or_a_prefix_in_place_of_the_formula():
    directory = Path(whiteboard_compiler.__file__).parent / "atlas/offline_packs/whiteboard_frames"
    seen = set()
    compositions = chains = 0
    for path in directory.glob("*.jsonl.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                card = json.loads(line).get("formula_anatomy_card") or {}
                raw = card.get("hero_formula_latex")
                if not raw or raw in seen:
                    continue
                seen.add(raw)
                tex = normalize_formula_latex(raw)
                plain = re.sub(r"\\(?:left|right)", "", tex)
                composite = re.search(r"(?<![a-zA-Z\\])[fgh]\s*\(\s*[fgh]\s*\(", plain)
                chained = len(_split_top_level_equals(tex)) > 2
                if not (chained or composite):
                    continue
                chains += int(chained)
                compositions += int(bool(composite))
                result, steps = verify_formula_with_sympy(raw)
                assert not result.sympy_verified, raw
                assert result.status == "partial" and result.simplified_form == tex, raw
                assert all(item.kind != "numerical_probe" for item in result.checks), raw
                assert [step.latex for step in steps] == [tex], raw
    assert len(seen) > 1000 and compositions > 0 and chains > 0


def test_a_teaching_response_must_not_claim_verification_in_any_desktop_locale():
    locales = Path(__file__).resolve().parents[2] / "web/locales"
    inspected = set()
    for path in locales.glob("*/app.json"):
        messages = json.loads(path.read_text(encoding="utf-8"))
        if "v130Formula.llmEnrichedBadge" not in messages:
            continue
        inspected.add(path.parent.name)
        for key in ("llmEnrichedBadge", "offlineModeBadge", "cacheHitBadge"):
            text = messages["v130Formula." + key]
            assert not re.search(
                r"验算|验真|已验证|验证通过|SymPy|verifi(?:ed|cation)", text, re.I
            ), text
        assert messages["v130Formula.notVerified"] != messages["v130Formula.sympyVerified"]
    assert {"zh", "en"} <= inspected


def test_parameter_integrals_retain_the_question_until_the_domain_is_known():
    for tex, lang, cue in [
        (r"\int_0^x a t^m\,dt=\dfrac{a}{m+1}x^{m+1}", "zh", "大于 −1"),
        (r"\frac{x^{k+1}}{k+1}=\int_0^x t^k\,dt", "en", "greater than −1"),
        (r"\int_0^x \sin(at)\,dt=\frac{1-\cos(ax)}{a}", "zh", "参数"),
        (r"\int_1^x t^m\,dt=\frac{x^{m+1}-1}{m+1}", "en", "parameter"),
    ]:
        result, steps = verify_formula_with_sympy(tex, locale=lang)
        assert result.status == "partial" and not result.sympy_verified, tex
        assert cue in result.summary and result.simplified_form == normalize_formula_latex(tex)
        assert {item.kind for item in result.checks} == {"parse"}
        assert [step.latex for step in steps] == [result.simplified_form]
        assert cue in steps[0].explanation
        if "int_1" in tex:
            assert "−1" not in result.summary


def test_definite_integrals_can_check_both_sides_and_show_a_real_counterexample():
    for tex, correct in [
        (r"\int_0^x at^3\,dt=\frac{a}{4}x^4", True),
        (r"\int_0^x e^t\,dt=e^x-1", True),
        (r"\int_0^x t^3\,dt=\frac{x^4}{3}", False),
        (r"\int_0^1 t\,dt=7", False),
    ]:
        result, _ = verify_formula_with_sympy(tex, locale="zh")
        assert result.sympy_verified == correct
        assert result.status == ("verified" if correct else "flagged")
        probe = next(item for item in result.checks if item.kind == "numerical_probe")
        assert "左端" in probe.detail and "右端" in probe.detail, tex
        assert probe.passed == correct


def test_one_numeric_side_or_a_few_matching_points_do_not_prove_an_equation():
    for tex in [r"m+1=n", r"x^m+x=0"]:
        result, _ = verify_formula_with_sympy(tex)
        assert not result.sympy_verified, tex
        assert not any(item.kind == "identity" and item.passed for item in result.checks)
