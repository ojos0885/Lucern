"""A variant's stem, feedback and worked methods must describe one exercise."""

from __future__ import annotations

from fractions import Fraction
import json
import re

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer
from deeptutor.services.practice.step_scaffold_runtime import StepScaffoldRuntime

_LHOPITAL = "u_calc.u03.t05.s2"


def test_all_exponential_limit_pairs_are_taught_with_their_own_coefficients():
    rt = StepScaffoldRuntime()
    seen: set[tuple[int, int]] = set()
    for seed in range(64):
        spec = rt.registry.get_sub_kc_bank_spec(_LHOPITAL, seed=seed)
        a, b = (spec.instantiated_params[k] for k in ("a", "b"))
        if (a, b) in seen:
            continue
        seen.add((a, b))
        card = rt.start_session(atlas_kc_id=_LHOPITAL, seed=seed, problem_spec=spec)
        sid = card["session_id"]
        hint = rt.request_hint(session_id=sid, step_id="s1", level=1)
        methods = card["kaoyan_enrichment"]["multi_method_cards"]
        assert len(methods) == 1
        card_data = methods[0]
        assert card_data["mini_example_stem_zh"] == card["stem_zh"]
        assert f"e^{{{a}x}}" in card_data["standard_method_zh"]
        assert f"{a}x" in card_data["fast_shortcut_zh"]
        assert "泰勒" in card_data["fast_shortcut_zh"]
        assert "cos" not in str(methods) and "余弦" not in str(methods)
        assert card["kaoyan_enrichment"]["step0_trees"][0]["stem_zh"] == card["stem_zh"]
        data = json.dumps([card, hint, spec.model_dump()], ensure_ascii=False, default=str)
        assert not re.search(r"(?<![\d.])1x|\bcdot\s*1\b", data)
        num = rt.submit_step(session_id=sid, step_id="s1", answer=f"{a}*exp({a}*x)-{a}")
        assert num["is_correct"] and not num["session_completed"]
        end = rt.submit_step(session_id=sid, step_id="s2", answer=str(Fraction(a * a, 2 * b)))
        assert end["is_correct"] and end["session_completed"]
    assert seen == {(a, b) for a in (3, 4, 5) for b in (1, 2, 3) if a != b}


@pytest.mark.parametrize("expression", ["e^(4x)-4", "exp(4*x)-4", "-4+e^(4*x)"])
def test_omitted_inner_derivative_gets_a_specific_next_move(expression: str):
    rt = StepScaffoldRuntime()
    card = rt.start_session(atlas_kc_id=_LHOPITAL, mode="L1", seed=0)
    sid = card["session_id"]
    assert r"{x^2}" in card["stem_zh"]
    result = rt.submit_step(session_id=sid, step_id="s1", answer=expression)
    assert not result["is_correct"]
    assert result["misconception_code"] == "chain_rule_missing_inner"
    assert "链式" in result["bridge_zh"] and "4x" in result["bridge_zh"]
    assert "左右极限" not in str(result)
    retry = rt.submit_step(session_id=sid, step_id="s1", answer="4*e^(4*x)-4")
    assert retry["is_correct"] and not retry["session_completed"]
    assert rt.submit_step(session_id=sid, step_id="s2", answer="8")["session_completed"]


@pytest.mark.parametrize("answer", ["x", "5*exp(4*x)-4", "0", "1/x", "e^(4*x)"])
def test_generic_mistakes_do_not_assert_a_specific_unseen_misconception(answer: str):
    rt = StepScaffoldRuntime()
    card = rt.start_session(atlas_kc_id=_LHOPITAL, seed=0)
    result = rt.submit_step(session_id=card["session_id"], step_id="s1", answer=answer)
    assert not result["is_correct"]
    assert result["misconception_code"] not in {"uc_one_sided_lim_sign", "chain_rule_missing_inner"}
    assert "arctan" not in result["feedback_zh"]
    assert (
        verify_univ_calc_answer("DNE", "1", checker="check_limit_exact").misconception_code
        == "uc_one_sided_lim_sign"
    )


def test_transfer_is_not_rewritten_as_the_exponential_exercise():
    rt = StepScaffoldRuntime()
    from deeptutor.services.practice.step_scaffold_runtime import _normalize_raw_transfer_entry

    transfer = rt.registry.load_unit_bank("u_calc", "u_calc.u03")[_LHOPITAL]["unseen_transfer"]
    other = _normalize_raw_transfer_entry(transfer, atlas_kc_id=_LHOPITAL, subject_id="u_calc")
    assert other is not None
    for spec in (None, other):
        card = rt.start_session(atlas_kc_id=_LHOPITAL, mode="L2", seed=0, problem_spec=spec)
        if spec is not None:
            assert "cos" in card["stem_zh"]
            assert "e^{4x}" not in card["stem_zh"]
        assert not card["can_use_hints"]
        assert card["kaoyan_enrichment"] is None
