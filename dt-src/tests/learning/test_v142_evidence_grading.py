"""Guard against passing choices by matching only a direction or a final number."""

from deeptutor.learning.atlas import get_atlas_registry, render_diagnostic_item
from deeptutor.services.practice.stem_verifiers.math_school import verify_math_school_answer
from deeptutor.services.practice.stem_verifiers.physics import verify_physics_answer


def test_reflected_points_are_ordered_triples_but_normals_have_scale_freedom():
    kc = get_atlas_registry().get_kc("h_math.u09.t03.s1")
    diag = render_diagnostic_item(kc.diagnostic_template_id, seed=0)
    assert diag.checker == kc.verifier_binding["checker"] == "check_vec_coord"
    for opt, value in diag.options.items():
        result = verify_math_school_answer(
            diag.options[diag.correct_answer],
            value,
            subject_id="h_math",
            checker=diag.checker,
            question=diag.prompt_zh,
            answer_type="choice",
        )
        assert result.passed == (opt == diag.correct_answer)
    assert verify_math_school_answer(
        "(5,7,-1)",
        "(-5,-7,1)",
        subject_id="h_math",
        checker="check_space_normal_vec",
    ).passed


def test_zero_emf_is_not_a_zero_flux_change_over_a_finite_rotation():
    kw = dict(subject_id="h_phys", checker="check_faraday_emf", answer_type="choice")
    expected = r"此时磁通量 $\Phi$ 达最大值，感应电动势 $e=0$"
    assert verify_physics_answer(expected, expected, **kw).passed
    assert not verify_physics_answer(
        expected, r"线圈翻转 $110^\circ$，磁通量变化 $\Delta\Phi=0$", **kw
    ).passed
    assert not verify_physics_answer("e=0", r"$\Phi=0$", **kw).passed
    assert verify_physics_answer("e=1 V", "e = 1000 mV", **kw).passed
    assert verify_physics_answer("1 V", "e = 1000 mV", **{**kw, "answer_type": "numeric"}).passed


def test_combination_arguments_keep_groups_and_the_transfer_is_self_contained():
    reg = get_atlas_registry()
    args = {"N": 10, "n": 3, "j": 2}
    for cmd in (r"\binom", r"\dbinom", r"\tbinom"):
        render = reg._format_bank_template_text
        assert render(cmd + "{N}{n}", args) == cmd + "{N}{n}"
        assert render(cmd + "{{N}}{{n}}", args) == cmd + "{10}{3}"
        assert render(cmd + "{N-1}{n-1}", args) == cmd + "{9}{2}"
    for seed in range(20):
        sp = reg.get_sub_kc_bank_spec("u_prob.u02.t06.s3", seed=seed)
        assert r"\binom{" in sp.steps[0].prompt_zh
        assert r"\binom103" not in sp.steps[0].why_zh
    from deeptutor.services.practice.step_scaffold_runtime import _normalize_raw_transfer_entry

    kid = "u_linalg.u05.t06.s3"
    bank = reg.load_unit_bank("u_linalg", "u_linalg.u05")
    entry = bank[kid] if kid in bank else next(o for o in bank["specs"] if o["sub_kc_id"] == kid)
    transfer = _normalize_raw_transfer_entry(
        entry["unseen_transfer"], atlas_kc_id=kid, subject_id="u_linalg"
    )
    assert transfer and all("{sc}" not in str(point) for point in transfer.concept_rubric)
