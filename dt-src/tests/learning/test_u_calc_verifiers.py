"""Adversarial unit tests for all 43 canonical + 9 legacy `u_calc` deterministic verifiers (Phase 4 M2)."""

from __future__ import annotations

import time

import pytest

from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.stem_verifiers import (
    CHECKER_TO_PLUGIN,
    _infer_plugin,
    dispatch_stem_answer,
    dispatch_stem_steps,
)
from deeptutor.services.practice.stem_verifiers.univ_stem import (
    _CALC_ALIASES,
    UNIV_CALC_CHECKER_NAMES,
    parse_interval_set,
    parse_multi_assign,
    parse_number_set,
    parse_vector_tuple,
    verify_univ_calc_answer,
    verify_univ_steps,
)


def test_u_calc_registry_routing_and_aliases() -> None:
    assert len(UNIV_CALC_CHECKER_NAMES) == 43
    assert len(_CALC_ALIASES) == 9
    for chk in UNIV_CALC_CHECKER_NAMES:
        assert CHECKER_TO_PLUGIN.get(chk) == "u_calc", chk
    for legacy, canon in _CALC_ALIASES.items():
        assert CHECKER_TO_PLUGIN.get(legacy) == "u_calc", legacy
        assert canon in UNIV_CALC_CHECKER_NAMES, (legacy, canon)

    # All u_calc misconceptions in MISCONCEPTION_TAXONOMY resolve cleanly
    for code, meta in MISCONCEPTION_TAXONOMY.items():
        if meta.get("subject_id") == "u_calc":
            bare = str(meta.get("checker", "")).split(".")[-1]
            assert CHECKER_TO_PLUGIN.get(bare) == "u_calc", (code, bare)

    # +C not hijacked by u_prob
    res_c = dispatch_stem_answer(
        "x**2 + C",
        "x**2",
        subject_id="u_calc",
        verifier_plugin="univ_stem",
        checker="check_antideriv_const",
    )
    assert res_c is not None and res_c.passed is False
    assert res_c.tier == "stem_univ_calc"
    assert res_c.misconception_code == "uc_indef_const_c_missing"

    # (x+1)^{-1} must NOT hijack to u_linalg
    assert _infer_plugin("计算 (x+1)^{-1} 的不定积分", "", "") != "u_linalg"
    res_pow = dispatch_stem_answer(
        "-(x+1)**(-2)",
        "-(x+1)^{-2}",
        question="求 (x+1)^{-1} 的导数",
        subject_id="u_calc",
        checker="check_chain_rule",
    )
    assert res_pow is not None and res_pow.passed is True

    # Contextual routing of legacy check_green_stokes
    r_green = verify_univ_calc_answer(
        "2*pi",
        "-2*pi",
        checker="check_green_stokes",
        problem_context={"sub_kc_id": "u_calc.u11.t03.s1"},
    )
    assert r_green is not None and r_green.passed is False
    assert r_green.details.get("resolved_checker") == "check_line_green"
    assert r_green.misconception_code == "uc_green_hole_orient_sign"

    r_stokes = verify_univ_calc_answer(
        "4*pi",
        "-4*pi",
        question="利用高斯公式计算曲面积分通量",
        checker="check_green_stokes",
        problem_context={"sub_kc_id": "u_calc.u11.t09.s1"},
    )
    assert r_stokes is not None and r_stokes.passed is False
    assert r_stokes.details.get("resolved_checker") == "check_surf_gauss_stokes"
    assert r_stokes.misconception_code == "uc_surf_int2_side_sign_err"


def test_u_calc_parser_hardening() -> None:
    assert (
        verify_univ_calc_answer(
            r"x\ln x - x + C", "x*ln(x) - x + C", checker="check_antideriv_const"
        ).passed
        is True
    )
    assert verify_univ_calc_answer(r"r\sin\theta", "r*sin(theta)").passed is True
    assert verify_univ_calc_answer(r"x\sqrt{1-x^2}", "x*sqrt(1-x**2)").passed is True
    assert verify_univ_calc_answer(r"p\left(x\right)", "p(x)").passed is True
    assert verify_univ_calc_answer(r"\sin^{2}x", "(sin(x))**2").passed is True
    assert (
        verify_univ_calc_answer(r"\sec^{2}x", "1/cos(x)**2", checker="check_trig_deriv").passed
        is True
    )
    assert verify_univ_calc_answer(r"\ln^{2}x", "(ln(x))**2").passed is True
    assert verify_univ_calc_answer(r"\sin^{2}\frac{x}{2}", "(sin(x/2))**2").passed is True
    assert (
        verify_univ_calc_answer(
            r"\frac{1}{2}\ln\left\lvert\frac{x-1}{x+1}\right\rvert + C",
            "0.5*ln(abs((x-1)/(x+1))) + C",
            checker="check_antideriv_const",
        ).passed
        is True
    )
    assert verify_univ_calc_answer("cbrt(x)", r"\sqrt[3]{x}").passed is True
    assert verify_univ_calc_answer("real_root(x, 3)", "cbrt(x)").passed is True
    assert (
        verify_univ_calc_answer("x dx - y dy", "y dx - x dy", checker="check_partial_diff").passed
        is False
    )
    assert (
        verify_univ_calc_answer(r"p\frac{dp}{dy}", "p/y", checker="check_ode_char_roots").passed
        is False
    )
    assert (
        verify_univ_calc_answer("f(x, y)", "f(x, y)", checker="check_implicit_jacobian").passed
        is True
    )
    assert verify_univ_calc_answer(r"\operatorname{arccot}(x)", "acot(x)").passed is True
    assert verify_univ_calc_answer(r"+\infty", "oo", checker="check_limit_exact").passed is True
    assert verify_univ_calc_answer(r"-\infty", "-oo", checker="check_limit_exact").passed is True
    assert verify_univ_calc_answer("DNE", "不存在", checker="check_limit_exact").passed is True
    assert (
        verify_univ_calc_answer(r"+\infty", r"-\infty", checker="check_limit_exact").passed is False
    )
    assert verify_univ_calc_answer("0", "1e-400") is None


def test_desktop_shortcut_notation_and_numeric_equivalence() -> None:
    for expected, typed in (
        ("pi/4", "π/4"),
        ("2*pi", "2π"),
        ("exp(x)", "e^(x)"),
        ("x**2", "(x)^2"),
        ("sqrt(x)", "sqrt(x)"),
        (r"+\infty", "∞"),
    ):
        result = verify_univ_calc_answer(expected, typed, checker="check_limit_exact")
        assert result and result.passed, (expected, typed)
    for expected, typed in (("pi/4", "-π/4"), ("pi", "2π"), (r"-\infty", "∞")):
        result = verify_univ_calc_answer(expected, typed, checker="check_limit_exact")
        assert result and not result.passed
    for typed, correct in (("ln|x|+C", True), ("ln|x|", False), ("ln(x)+C", False)):
        result = verify_univ_calc_answer("ln|x|+C", typed, checker="check_antideriv_const")
        assert result and result.passed is correct


def test_u_calc_additive_c_strip_log_abs_and_real_domain_probe() -> None:
    # Valid +C equivalents
    for exp_s, ans_s in (
        ("x**2 + C", "C + x**2"),
        ("x**2 + C", "x**2 - C"),
        ("x**2 + C", "x**2 + c"),
        ("sin(x)**2 + C", "-cos(x)**2 + C"),
        ("x**(1/3) + ln|x| + C", "real_root(x, 3) + ln(abs(x)) + C"),
        ("ln|x+5| + C", "ln(abs(x+5)) + C"),
        ("ln(1+|x|)+C", "ln(1+abs(x))+C"),
    ):
        r = verify_univ_calc_answer(exp_s, ans_s, checker="check_antideriv_const")
        assert r is not None and r.passed is True, (exp_s, ans_s, r)

    # Invalid/missing +C -> uc_indef_const_c_missing
    for exp_s, ans_s in (
        ("C + x**2", "x**2"),
        ("x**2 + C", "x**2 + C*x"),
        ("x**2 + C", "x**2 + C**2"),
    ):
        r = verify_univ_calc_answer(exp_s, ans_s, checker="check_antideriv_const")
        assert r is not None and r.passed is False, (exp_s, ans_s, r)
        assert r.misconception_code == "uc_indef_const_c_missing", (exp_s, ans_s, r)

    # Real-domain sp.log probe catches missing abs(...) & branch split
    for exp_s, ans_s in (
        ("ln|x| + C", "ln(x) + C"),
        ("ln|x+5| + C", "ln(x+5) + C"),
        ("ln|1-x^2| + C", "ln(1-x^2) + C"),
        ("ln|(x-1)/(x+1)| + C", "ln(x-1) - ln(x+1) + C"),
        ("ln(x**2) + C", "2*ln(x) + C"),
    ):
        r = verify_univ_calc_answer(exp_s, ans_s, checker="check_antideriv_const")
        assert r is not None and r.passed is False, (exp_s, ans_s, r)
        assert r.misconception_code == "uc_antideriv_abs_ln_miss", (exp_s, ans_s, r)

    # Inside Add `ln(1+|x|)` vs `ln(1+x)` MUST NOT strip Abs -> fails!
    r_add_abs = verify_univ_calc_answer("ln(1+|x|)+C", "ln(1+x)+C", checker="check_antideriv_const")
    assert r_add_abs is not None and r_add_abs.passed is False

    # Do NOT strip +C when expected has NO +C
    assert verify_univ_calc_answer("x**2 + 1", "x**2 + C").passed is False


def test_u_calc_250ms_timeout_presimplify_and_mpmath_quad_fallback() -> None:
    t0 = time.perf_counter()
    r1 = verify_univ_calc_answer(
        r"\int_{1}^{2} \sqrt{1 + (x - \frac{1}{4x})^2} dx",
        r"\frac{3}{2} + \frac{1}{4}\ln 2",
        checker="check_geom_integral_app",
    )
    ms1 = (time.perf_counter() - t0) * 1000.0
    assert r1 is not None and r1.passed is True
    assert ms1 < 250.0

    t1 = time.perf_counter()
    r2 = verify_univ_calc_answer(
        r"\int_{0}^{2\pi} \sqrt{2 - 2\cos t} dt",
        "8",
        checker="check_geom_integral_app",
    )
    ms2 = (time.perf_counter() - t1) * 1000.0
    assert r2 is not None and r2.passed is True
    assert ms2 < 250.0

    t2 = time.perf_counter()
    r3 = verify_univ_calc_answer(
        r"\int_{0}^{1} e^{-x^2} dx",
        "0.746824132812427",
        checker="check_geom_integral_app",
    )
    ms3 = (time.perf_counter() - t2) * 1000.0
    assert r3 is not None and r3.passed is True
    assert ms3 < 250.0

    # Parametric cycloid arc-length: Pythagorean expansion + half-angle + fast quad < 250ms
    t3 = time.perf_counter()
    r4 = verify_univ_calc_answer(
        r"\int_{0}^{2\pi} \sqrt{(1-\cos t)^2 + \sin^2 t} dt",
        "8",
        checker="check_geom_integral_app",
    )
    ms4 = (time.perf_counter() - t3) * 1000.0
    assert r4 is not None and r4.passed is True
    assert ms4 < 250.0, f"Cycloid arc-length took {ms4:.1f}ms >= 250ms"


def test_u_calc_abs_interior_cusp_integrals_and_timing() -> None:
    # Warm up SymPy/mpmath once so timing checks measure warm verifier latency
    assert (
        verify_univ_calc_answer(r"\int_0^1 x dx", "1/2", checker="check_geom_integral_app").passed
        is True
    )

    abs_cases = [
        (r"\int_{-1}^{1} |x| dx", "1", True),
        (r"\int_{-1}^{1} |x| dx", "0", False),
        (r"\int_0^{4\pi} \sqrt{(1-\cos t)^2 + \sin^2 t} dt", "16", True),
        (r"\int_0^{2\pi} \sqrt{(1-\cos t)^2 + \sin^2 t} dt", "8", True),
        (r"\int_0^2 |x-1| dx", "1", True),
        (r"\int_0^{2\pi} |\cos t| dt", "4", True),
        (r"\int_0^{2\pi} \sqrt{1 - \cos(2x)} dx", "4*sqrt(2)", True),
        (r"\int_0^{2\pi} \sqrt{1 - \cos^2 x} dx", "4", True),
        (r"\int_1^{-1} |x| dx", "-1", True),
        (r"\int_{-2}^{2} ||x| - 1| dx", "2", True),
    ]
    for expr, ans, expected_pass in abs_cases:
        t0 = time.perf_counter()
        res = verify_univ_calc_answer(expr, ans, checker="check_geom_integral_app")
        ms = (time.perf_counter() - t0) * 1000.0
        assert res is not None and res.passed is expected_pass, (expr, ans, res)
        assert ms < 250.0, f"{expr} took {ms:.1f}ms >= 250ms"

    # Transcendental Abs integrand requiring numeric scan + bisection breakpoint fallback
    res_trans = verify_univ_calc_answer(
        r"\int_0^4 |\sin x - 0.3x| dx",
        "2.495074260106101",
        checker="check_geom_integral_app",
    )
    assert res_trans is not None and res_trans.passed is True


def test_u_calc_structured_parsers_and_all_43_checkers() -> None:
    # Structured parsers
    ma = parse_multi_assign(r"u' = 2ax + b 和 v' = 2dx")
    assert ma is not None and set(ma.keys()) == {"u'", "v'"}
    assert parse_interval_set(r"(-\infty, 2] \cap (-\infty, 1]") == parse_interval_set(
        r"(-\infty, 1]"
    )
    assert parse_interval_set(r"x \neq 1 \pm \sqrt{2}") is not None
    assert parse_vector_tuple(r"2\vec{i} - 3\vec{j} + \vec{k}").tolist() == [[2], [-3], [1]]
    assert parse_vector_tuple(r"\langle 1, -2, 3 \rangle").tolist() == [[1], [-2], [3]]
    assert len(parse_number_set(r"x = -\frac{c}{3a} 和 x = \frac{b}{3a}")) == 2

    # 1. check_func_domain
    assert (
        verify_univ_calc_answer(
            r"(-\infty, 1] \cap (-\infty, 2]", r"(-\infty, 1]", checker="check_func_domain"
        ).passed
        is True
    )
    assert (
        verify_univ_calc_answer(
            r"x \neq 1 \pm \sqrt{2}",
            r"x \neq 1 + \sqrt{2}, x \neq 1 - \sqrt{2}",
            checker="check_func_domain",
        ).passed
        is True
    )
    # 2. check_eps_delta
    assert (
        verify_univ_calc_answer(
            r"\delta = \varepsilon/3",
            r"\delta = \varepsilon/5",
            checker="check_eps_delta",
            problem_context={"f_expr": "3*x - 1", "x0": 2, "L": 5},
        ).passed
        is True
    )
    assert (
        verify_univ_calc_answer(
            r"\delta = \varepsilon/3",
            r"\delta = 2*\varepsilon",
            checker="check_eps_delta",
            problem_context={"f_expr": "3*x - 1", "x0": 2, "L": 5},
        ).misconception_code
        == "uc_eps_delta_quantifier"
    )
    # 3. check_limit_exact
    assert (
        verify_univ_calc_answer("DNE", "1", checker="check_limit_exact").misconception_code
        == "uc_one_sided_lim_sign"
    )
    # 4. check_discontinuity
    assert (
        verify_univ_calc_answer("可去间断点", "可去间断点", checker="check_discontinuity").passed
        is True
    )
    # 5. check_trig_deriv
    assert (
        verify_univ_calc_answer("-sin(x)", "sin(x)", checker="check_trig_deriv").misconception_code
        == "uc_quotient_rule_sign_denom"
    )
    # 6. check_chain_rule
    assert (
        verify_univ_calc_answer(
            "2*cos(2*x)", "cos(2*x)", checker="check_chain_rule"
        ).misconception_code
        == "chain_rule_missing_inner"
    )
    # 7. check_implicit_diff
    assert verify_univ_calc_answer("-x/y", "-y/x", checker="check_implicit_diff").passed is False
    # 8. check_param_deriv
    assert (
        verify_univ_calc_answer("1/(3*t)", "2/3", checker="check_param_deriv").misconception_code
        == "uc_param_d2y_dx2_omit_dt"
    )
    # 9. check_leibniz_deriv
    assert (
        verify_univ_calc_answer("u(x)*v(x)", "v(x)*u(x)", checker="check_leibniz_deriv").passed
        is True
    )
    # 10. check_lhopital_form
    assert (
        verify_univ_calc_answer("2", "1", checker="check_lhopital_form").misconception_code
        == "uc_lhopital_not_indet"
    )
    # 11. check_mvt_aux
    assert (
        verify_univ_calc_answer("x = -1 或 x = 2", "2, -1", checker="check_mvt_aux").passed is True
    )
    # 12. check_curve_shape_asymptote
    assert (
        verify_univ_calc_answer(
            "y = 2*x + 1", "2*x - y + 1 = 0", checker="check_curve_shape_asymptote"
        ).passed
        is True
    )
    # 13. check_curvature
    assert (
        verify_univ_calc_answer(
            "1/(1+x^2)^(3/2)", "1/(1+x^2)^(1/2)", checker="check_curvature"
        ).misconception_code
        == "uc_curvature_denom_power"
    )
    # 14. check_taylor_cancel
    assert (
        verify_univ_calc_answer("-x^3/6", "0", checker="check_taylor_cancel").misconception_code
        == "uc_equiv_inf_in_sum"
    )
    # 15. check_taylor_order
    assert (
        verify_univ_calc_answer(
            "1 + (x-1) + (x-1)^2/2", "1 + x + x^2/2", checker="check_taylor_order"
        ).misconception_code
        == "uc_taylor_remainder_order"
    )
    # 16. check_antideriv_const -> tested above
    # 17. check_du_scaling
    assert (
        verify_univ_calc_answer(
            "sin(3*x)/3 + C", "sin(3*x) + C", checker="check_du_scaling"
        ).misconception_code
        == "coefficient_dropped"
    )
    # 18. check_trig_subst
    assert (
        verify_univ_calc_answer(
            "asin(x) + C", "t + C", checker="check_trig_subst"
        ).misconception_code
        == "uc_trig_subst_back_var"
    )
    # 19. check_partial_frac
    assert (
        verify_univ_calc_answer(
            "1/(x-1) - 1/(x+1)", "2/(x^2-1)", checker="check_partial_frac"
        ).passed
        is True
    )
    # 20. check_ibp_identity
    assert (
        verify_univ_calc_answer(
            "x*e^x - e^x + C", "x*e^x + e^x + C", checker="check_ibp_identity"
        ).misconception_code
        == "uc_ibp_sign_or_uv_swap"
    )
    # 21. check_riemann_mvt
    assert (
        verify_univ_calc_answer("4", "-4", checker="check_riemann_mvt").misconception_code
        == "uc_defint_signed_area_mix"
    )
    # 22. check_leibniz_integral
    assert (
        verify_univ_calc_answer(
            "2*x*sin(x^2)", "sin(x^2)", checker="check_leibniz_integral"
        ).misconception_code
        == "uc_var_upper_int_chain"
    )
    # 23. check_defint_bounds
    assert (
        verify_univ_calc_answer(
            "[0, 1]", "[0, pi/2]", checker="check_defint_bounds"
        ).misconception_code
        == "integral_bounds_not_updated"
    )
    # 24. check_defint_symmetry
    assert (
        verify_univ_calc_answer("pi/4", "1/2", checker="check_defint_symmetry").misconception_code
        == "uc_defint_sym_wallis_err"
    )
    # 25. check_interior_singularity
    assert (
        verify_univ_calc_answer(
            "DNE", "-2", checker="check_interior_singularity"
        ).misconception_code
        == "uc_improper_sing_missed"
    )
    # 26. check_geom_integral_app
    assert (
        verify_univ_calc_answer(
            r"\int_0^{2\pi} \frac{1}{2} r^2 d\theta", "4", checker="check_geom_integral_app"
        ).passed
        is False
    )
    # 27. check_phys_econ_integral
    assert (
        verify_univ_calc_answer("18", "9", checker="check_phys_econ_integral").misconception_code
        == "uc_phys_work_depth_var_err"
    )
    # 28. check_ode_substitution
    assert (
        verify_univ_calc_answer(
            "C*e^x + x", "C*e^x", checker="check_ode_substitution"
        ).misconception_code
        == "uc_ode_homog_only"
    )
    # 29. check_ode_char_roots
    assert (
        verify_univ_calc_answer(
            "C_1*e**x + C_2*x*e**x", "C_1*e**x + C_2*e**x", checker="check_ode_char_roots"
        ).misconception_code
        == "uc_ode_char_root_mult"
    )
    assert (
        verify_univ_calc_answer(
            "C_1*e**x + C_2*x*e**x", "C_2*e**x + C_1*x*e**x", checker="check_ode_char_roots"
        ).passed
        is True
    )
    # 30. check_vector_geom (3D symmetric line with 0 denominator!)
    assert (
        verify_univ_calc_answer(
            "(x-1)/0 = (y-2)/1 = (z-3)/2",
            "(x-1)/0 = (y-4)/2 = (z-7)/4",
            checker="check_vector_geom",
        ).passed
        is True
    )
    assert (
        verify_univ_calc_answer(
            r"2\vec{i} - \vec{j} + 3\vec{k}",
            r"\langle 2, -1, 3 \rangle",
            checker="check_vector_geom",
        ).passed
        is True
    )
    # 31. check_surface_proj
    assert (
        verify_univ_calc_answer(
            "x^2 + y^2 = 4, z = 0", "x^2 + y^2 = 4", checker="check_surface_proj"
        ).misconception_code
        == "uc_quadric_proj_cylinder_err"
    )
    assert (
        verify_univ_calc_answer(
            "x^2 + y^2 = 4, z = 0", "z = 0 且 2*x^2 + 2*y^2 - 8 = 0", checker="check_surface_proj"
        ).passed
        is True
    )
    # 32. check_multivar_limit
    assert (
        verify_univ_calc_answer("DNE", "0", checker="check_multivar_limit").misconception_code
        == "uc_multivar_limit_path"
    )
    # 33. check_partial_diff
    assert (
        verify_univ_calc_answer(
            r"u' = 2ax + b 和 v' = 2dx", r"v' = 2*d*x, u' = b + 2*a*x", checker="check_partial_diff"
        ).passed
        is True
    )
    # 34. check_implicit_jacobian
    assert (
        verify_univ_calc_answer(
            "-F_x/F_z", "F_x/F_z", checker="check_implicit_jacobian"
        ).misconception_code
        == "uc_implicit_sys_jacobian_sign"
    )
    # 35. check_tangent_normal_geom
    assert (
        verify_univ_calc_answer(
            "(2, 4, -1)", "(2, 4, 1)", checker="check_tangent_normal_geom"
        ).misconception_code
        == "uc_tangent_plane_normal_swap"
    )
    # 36. check_grad_lagrange
    assert (
        verify_univ_calc_answer("3/5", "3", checker="check_grad_lagrange").misconception_code
        == "uc_grad_dir_deriv_unit"
    )
    # 37. check_multiple_integral
    assert (
        verify_univ_calc_answer("pi/2", "pi", checker="check_multiple_integral").misconception_code
        == "uc_double_int_polar_r"
    )
    # 38. check_line_green
    assert (
        verify_univ_calc_answer("2*pi", "-2*pi", checker="check_line_green").misconception_code
        == "uc_green_hole_orient_sign"
    )
    # 39. check_surf_gauss_stokes
    assert (
        verify_univ_calc_answer(
            "4*pi", "-4*pi", checker="check_surf_gauss_stokes"
        ).misconception_code
        == "uc_surf_int2_side_sign_err"
    )
    # 40. check_series_divergence
    assert (
        verify_univ_calc_answer(
            "发散", "收敛", checker="check_series_divergence"
        ).misconception_code
        == "uc_series_nth_test_rev"
    )
    # 41. check_series_conv
    assert (
        verify_univ_calc_answer(
            "条件收敛", "绝对收敛", checker="check_series_conv"
        ).misconception_code
        == "uc_pos_series_ratio_eq1"
    )
    # 42. check_power_series
    assert (
        verify_univ_calc_answer(
            "(-1, 1]", "(-1, 1)", checker="check_power_series"
        ).misconception_code
        == "uc_power_series_endpt"
    )
    # 43. check_fourier_series
    assert (
        verify_univ_calc_answer("1/2", "1", checker="check_fourier_series").misconception_code
        == "uc_fourier_dirichlet_jump"
    )


def test_u_calc_verify_univ_steps_six_chains_and_gibberish() -> None:
    # 1. Limit chain
    r_lim = verify_univ_steps(
        ["0/0", "sin(x)/x = sin(x)/x"], subject_id="u_calc", checker="check_limit_exact"
    )
    assert r_lim is not None and r_lim["all_valid"] is True

    # 2. Integral chain (u-du)
    r_du_bad = dispatch_stem_steps(
        ["u = 3*x", "du = 1 dx"], question=r"\int \cos(3x) dx", subject_id="u_calc"
    )
    assert r_du_bad is not None and r_du_bad["misconception_code"] == "coefficient_dropped"
    r_ibp_bad = verify_univ_steps(
        [r"u*v + \int v du"],
        expected_answer=r"x*e^x - e^x + C",
        subject_id="u_calc",
        checker="check_ibp_identity",
    )
    assert r_ibp_bad is not None and r_ibp_bad["misconception_code"] == "uc_ibp_sign_or_uv_swap"

    # 3. 2nd-order ODE chain (W == 0 trap)
    r_ode_bad = verify_univ_steps(
        ["r^2 - 2*r + 1 = 0", "y = C_1*e^x + C_2*e^x"],
        subject_id="u_calc",
        checker="check_ode_char_roots",
    )
    assert r_ode_bad is not None and r_ode_bad["misconception_code"] == "uc_ode_char_root_mult"
    r_ode_ok = verify_univ_steps(
        ["r^2 - 2*r + 1 = 0", "y = C_1*e^x + C_2*x*e^x"],
        subject_id="u_calc",
        checker="check_ode_char_roots",
    )
    assert r_ode_ok is not None and r_ode_ok["all_valid"] is True

    # 4. Multiple integral polar/spherical Jacobian chain
    r_pol_bad = verify_univ_steps(
        ["dx dy = dr dtheta"], subject_id="u_calc", checker="check_multiple_integral"
    )
    assert r_pol_bad is not None and r_pol_bad["misconception_code"] == "uc_double_int_polar_r"
    r_pol_ok = verify_univ_steps(
        ["dx dy = r dr dtheta"], subject_id="u_calc", checker="check_multiple_integral"
    )
    assert r_pol_ok is not None and r_pol_ok["all_valid"] is True

    # 5. Improper integral interior singularity chain
    r_imp = verify_univ_steps(
        ["F(x) = -1/x", "I = (-1/1) - (-1/(-1)) = -2"],
        question=r"计算反常积分 \int_{-1}^{1} 1/x^2 dx",
        subject_id="u_calc",
    )
    assert r_imp is not None and r_imp["misconception_code"] == "uc_improper_sing_missed"

    # 6. Power/Fourier series radius step + Gibberish safety
    r_rad = verify_univ_steps(["R = 1"], subject_id="u_calc", checker="check_power_series")
    assert r_rad is not None and r_rad["all_valid"] is True
    assert verify_univ_steps(["some unparseable gibberish ???"], subject_id="u_calc") is None
    assert (
        verify_univ_steps(
            ["u = x + 1", "du = dx", "some unparseable gibberish ???"], subject_id="u_calc"
        )
        is None
    )
