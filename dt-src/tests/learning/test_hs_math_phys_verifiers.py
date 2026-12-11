"""Adversarial unit tests for HS Math (h_math) and HS Physics (h_phys) verifiers & misconceptions."""
from __future__ import annotations

import pytest

from deeptutor.learning.atlas import validator
from deeptutor.services.practice import misconceptions as mc
from deeptutor.services.practice.stem_verifiers import (
    CHECKER_TO_PLUGIN,
    dispatch_stem_answer,
    normalize_colloquial_math,
)
from deeptutor.services.practice.stem_verifiers import (
    math_school as math_school_mod,
)
from deeptutor.services.practice.stem_verifiers import (
    physics as phys_mod,
)

CANONICAL_12_HMATH = (
    "check_complex_arith_mod_conj",
    "check_interval_union_mono",
    "check_parity_symmetry_period",
    "check_trig_identity_simplify",
    "check_space_normal_vec",
    "check_solid_angle_dist",
    "check_conic_geom_props",
    "check_conic_vieta_step",
    "check_seq_general_sum",
    "check_deriv_tangent_param",
    "check_counting_binom_coeff",
    "check_prob_dist_stats_reg",
)

LEGACY_13_HMATH_ROUTES = {
    "check_complex_value": "check_complex_arith_mod_conj",
    "check_monotone_intervals": "check_interval_union_mono",
    "check_domain_guard": "check_interval_union_mono",
    "check_parity_domain": "check_parity_symmetry_period",
    "check_trig_identities": "check_trig_identity_simplify",
    "check_phase_shift": "check_trig_identity_simplify",
    "check_solid_geom": "check_solid_angle_dist",
    "check_conic_params": "check_conic_geom_props",
    "check_conic_vieta": "check_conic_vieta_step",
    "check_seq_sum_method": "check_seq_general_sum",
    "check_seq_n1_check": "check_seq_general_sum",
    "check_tangent_line": "check_deriv_tangent_param",
    "check_binomial_term": "check_counting_binom_coeff",
}

CANONICAL_27_HPHYS = (
    "check_vector_sign",
    "check_brake_stop_time",
    "check_fbd_balance",
    "check_friction_regime",
    "check_incline_decomp",
    "check_centripetal_net",
    "check_work_dot",
    "check_energy_dissipation",
    "check_momentum_vector",
    "check_closed_circuit_r",
    "check_lorentz_zero_work",
    "check_faraday_emf",
    "check_si_dimensions",
    "check_kinematic_multi_stage",
    "check_dynamic_equilibrium",
    "check_newton_instant_cut",
    "check_conveyor_plank_crit",
    "check_projectile_orbit",
    "check_collision_conservation",
    "check_electrostatic_cap",
    "check_instrument_reading",
    "check_circuit_experiment",
    "check_magnetic_circle",
    "check_em_induction_rod",
    "check_ac_transformer",
    "check_wave_optics_multi",
    "check_thermo_modern",
)


def test_hs_50_checkers_and_aliases_registered_in_plugin_map() -> None:
    for chk in CANONICAL_12_HMATH:
        assert CHECKER_TO_PLUGIN.get(chk) == "math_school", f"missing {chk}"
    for legacy in LEGACY_13_HMATH_ROUTES:
        assert CHECKER_TO_PLUGIN.get(legacy) == "math_school", f"missing legacy {legacy}"
    for chk in CANONICAL_27_HPHYS:
        assert CHECKER_TO_PLUGIN.get(chk) == "physics", f"missing {chk}"
    for legacy in phys_mod._CHECKER_ALIASES:
        assert CHECKER_TO_PLUGIN.get(legacy) == "physics", f"missing legacy {legacy}"


def test_colloquial_math_scripts_flag_isolated() -> None:
    s_true, _ = normalize_colloquial_math("x² + aₙ", math_scripts=True)
    s_false, _ = normalize_colloquial_math("x² + aₙ", math_scripts=False)
    assert "^{2}" in s_true or "^2" in s_true
    assert "a_n" in s_true or "a_{n}" in s_true
    assert "²" in s_false or "^2" in s_false


def test_hmath_complex_arith_mod_conj_and_imag_trap() -> None:
    r_ok = dispatch_stem_answer(
        "1 + 2i",
        "2i + 1",
        subject_id="h_math",
        checker="math_school.check_complex_arith_mod_conj",
        question="复数 z = 1 + 2i，求 z",
    )
    assert r_ok is not None and r_ok.passed is True

    r_imag = dispatch_stem_answer(
        "3",
        "3i",
        subject_id="h_math",
        checker="math_school.check_complex_arith_mod_conj",
        question="已知复数 z = 2 + 3i，求复数 z 的虚部。",
    )
    assert r_imag is not None and r_imag.passed is False
    assert r_imag.misconception_code == "hm_complex_imag_part_with_i"

    r_conj = dispatch_stem_answer(
        "i",
        "-i",
        subject_id="h_math",
        checker="check_complex_value",
        question="计算复数 (1+i)/(1-i) 的值",
    )
    assert r_conj is not None and r_conj.passed is False
    assert r_conj.misconception_code in {"hm_complex_div_conj_sign", "hm_complex_i_power_cycle"}


def test_hmath_interval_union_mono_rules_and_kwarg_forwarding() -> None:
    # Monotone intervals reject \cup -> hm_monotone_interval_union, but accept ',' / '和'
    r_ok = dispatch_stem_answer(
        "(-∞, 0), (0, +∞)",
        "(-oo, 0) 和 (0, +oo)",
        subject_id="h_math",
        checker="check_interval_union_mono",
        question="求函数 f(x) = -1/x 的单调递增区间",
    )
    assert r_ok is not None and r_ok.passed is True

    r_cup = dispatch_stem_answer(
        "(-∞, 0), (0, +∞)",
        "(-∞, 0) \\cup (0, +∞)",
        subject_id="h_math",
        checker="check_monotone_intervals",
        question="求函数 f(x) = -1/x 的单调递增区间",
    )
    assert r_cup is not None and r_cup.passed is False
    assert r_cup.misconception_code == "hm_monotone_interval_union"

    # Optional closed endpoints pass, must_be_open_at rejects closed bracket
    r_opt_pass = dispatch_stem_answer(
        "(0, 1)",
        "[0, 1)",
        subject_id="h_math",
        checker="check_interval_union_mono",
        question="求函数单调增区间",
        optional_closed_at=["0"],
        must_be_open_at=["1"],
    )
    assert r_opt_pass is not None and r_opt_pass.passed is True

    r_must_open = dispatch_stem_answer(
        "(0, 1)",
        "(0, 1]",
        subject_id="h_math",
        checker="check_interval_union_mono",
        question="求函数单调增区间",
        optional_closed_at=["0"],
        must_be_open_at=["1"],
    )
    assert r_must_open is not None and r_must_open.passed is False
    assert r_must_open.misconception_code == "domain_boundary_omitted"


def test_hmath_parity_symmetry_period_and_trig_identity() -> None:
    r_par = dispatch_stem_answer(
        "非奇非偶函数",
        "偶函数",
        subject_id="h_math",
        checker="check_parity_symmetry_period",
        question="判断函数 f(x) = x^2 (x ∈ (-1, 2]) 的奇偶性（注意定义域对称性）",
    )
    assert r_par is not None and r_par.passed is False
    assert r_par.misconception_code == "hm_parity_domain_sym_miss"

    r_trig_ok = dispatch_stem_answer(
        "sin(2*x + pi/3)",
        "sin(2*(x + pi/6))",
        subject_id="h_math",
        checker="check_trig_identity_simplify",
        question="化简三角函数解析式",
    )
    assert r_trig_ok is not None and r_trig_ok.passed is True

    r_phase_err = dispatch_stem_answer(
        "sin(2*x + pi/3)",
        "sin(2*x + pi/6)",
        subject_id="h_math",
        checker="check_phase_shift",
        question="将 y = sin(2x) 向左平移 π/6 个单位后的解析式",
    )
    assert r_phase_err is not None and r_phase_err.passed is False
    assert r_phase_err.misconception_code == "hm_trig_phase_shift_dir"


def test_hmath_space_normal_vec_solid_angle_and_conic() -> None:
    # Zero normal vector rejected; nonzero collinear multiple accepted
    r_zero = dispatch_stem_answer(
        "(1, -2, 3)",
        "(0, 0, 0)",
        subject_id="h_math",
        checker="check_space_normal_vec",
        question="求平面 α 的一个法向量",
    )
    assert r_zero is not None and r_zero.passed is False
    assert r_zero.misconception_code == "hm_normal_vec_zero_or_sign"

    r_scaled = dispatch_stem_answer(
        "(1, -2, 3)",
        "(-2, 4, -6)",
        subject_id="h_math",
        checker="check_space_normal_vec",
        question="求平面 α 的一个法向量",
    )
    assert r_scaled is not None and r_scaled.passed is True

    # Exact vec_coord preserved without collinear context
    r_exact_vec = dispatch_stem_answer(
        "(1, 2)",
        "(2, 4)",
        subject_id="h_math",
        checker="check_vec_coord",
        question="已知向量 a = (1, 2)，求向量 a 的坐标",
    )
    assert r_exact_vec is not None and r_exact_vec.passed is False

    # Solid angle: sin <-> cos line-plane angle swap
    r_lp = dispatch_stem_answer(
        "3/5",
        "4/5",
        subject_id="h_math",
        checker="check_solid_angle_dist",
        question="求直线与平面所成角 θ 的正弦值 sinθ",
    )
    assert r_lp is not None and r_lp.passed is False
    assert r_lp.misconception_code == "hm_line_plane_sin_cos_swap"

    # Conic asymptotes and Vieta step
    r_asym_ok = dispatch_stem_answer(
        "y = \\pm \\frac{3}{4} x",
        "y = ±3/4*x",
        subject_id="h_math",
        checker="check_conic_geom_props",
        question="求双曲线 x^2/16 - y^2/9 = 1 的渐近线方程",
    )
    assert r_asym_ok is not None and r_asym_ok.passed is True

    r_asym_swap = dispatch_stem_answer(
        "y = ±(3/4)*x",
        "y = ±(4/3)*x",
        subject_id="h_math",
        checker="check_conic_params",
        question="求双曲线渐近线方程",
    )
    assert r_asym_swap is not None and r_asym_swap.passed is False
    assert r_asym_swap.misconception_code == "hm_hyperb_asymp_axis_swap"

    r_chord = dispatch_stem_answer(
        "4*sqrt(2)",
        "4",
        subject_id="h_math",
        checker="check_conic_vieta_step",
        question="直线斜率 k=1 与椭圆相交，用弦长公式求弦长 |AB|",
    )
    assert r_chord is not None and r_chord.passed is False
    assert r_chord.misconception_code == "hm_chord_len_sqrt_1k2_miss"


def test_hmath_seq_deriv_counting_and_prob() -> None:
    # Seq n=1 not checked
    r_seq_n1 = dispatch_stem_answer(
        "2*n + 1 (n >= 2); 4 (n = 1)",
        "2*n + 1",
        subject_id="h_math",
        checker="check_seq_general_sum",
        question="已知数列前 n 项和 S_n = n^2 + 2n + 1，求通项公式 a_n",
    )
    assert r_seq_n1 is not None and r_seq_n1.passed is False
    assert r_seq_n1.misconception_code == "hm_seq_n1_not_checked"

    # Shifted subscripts a_{n+1}
    r_seq_sub = dispatch_stem_answer(
        "a_{n+1} - a_n = 2",
        "a_{n+1} = a_n + 2",
        subject_id="h_math",
        checker="check_seq_sum_method",
        question="递推关系",
    )
    assert r_seq_sub is not None and r_seq_sub.passed is True

    # Multi-tangent set: strict subset missing 2nd tangent line -> hm_tangent_point_vs_pass
    r_tan_sub = dispatch_stem_answer(
        "y = 0, 3*x - y - 2 = 0",
        "3*x - y - 2 = 0",
        subject_id="h_math",
        checker="check_deriv_tangent_param",
        question="过点 P 求曲线的切线方程",
    )
    assert r_tan_sub is not None and r_tan_sub.passed is False
    assert r_tan_sub.misconception_code == "hm_tangent_point_vs_pass"

    # Counting binomial C_5^2 vs A_5^2
    r_cnt_ok = dispatch_stem_answer(
        "10",
        "C_5^2",
        subject_id="h_math",
        checker="check_counting_binom_coeff",
        question="从 5 人中选 2 人参加竞赛，共有多少种选法？",
    )
    assert r_cnt_ok is not None and r_cnt_ok.passed is True

    r_cnt_perm = dispatch_stem_answer(
        "10",
        "20",
        subject_id="h_math",
        checker="check_binomial_term",
        question="从 5 人中选 2 人构成一组（组合），共有多少种？",
    )
    assert r_cnt_perm is not None and r_cnt_perm.passed is False
    assert r_cnt_perm.misconception_code == "hm_comb_perm_order_err"

    # Probability linear variance D(2X + 1) = 4*D(X) vs 2*D(X)
    r_var = dispatch_stem_answer(
        "12",
        "6",
        subject_id="h_math",
        checker="check_prob_dist_stats_reg",
        question="已知随机变量方差 D(X) = 3，求 D(2X + 1)",
    )
    assert r_var is not None and r_var.passed is False
    assert r_var.misconception_code == "hm_rv_var_linear_no_sq"


def test_hphys_units_scoping_and_case_sensitivity() -> None:
    # mHz vs MHz (1e-3 Hz vs 1e6 Hz), meV vs MeV, cmHg == 10*mmHg
    r_mhz = dispatch_stem_answer("1 MHz", "1000 mHz", subject_id="h_phys", checker="check_si_dimensions")
    assert r_mhz is not None and r_mhz.passed is False

    r_mev = dispatch_stem_answer("1 MeV", "1000 meV", subject_id="h_phys", checker="check_si_dimensions")
    assert r_mev is not None and r_mev.passed is False

    r_cmhg = dispatch_stem_answer("76 cmHg", "760 mmHg", subject_id="h_phys", checker="check_thermo_modern")
    assert r_cmhg is not None and r_cmhg.passed is True

    # rad/s vs Hz unit_family isolation
    r_rad_hz = dispatch_stem_answer("10 rad/s", "10 Hz", subject_id="h_phys", checker="check_si_dimensions")
    assert r_rad_hz is not None and r_rad_hz.passed is False

    # u <-> 931.5 MeV equivalence
    r_u_mev = dispatch_stem_answer("0.02 u", "18.63 MeV", subject_id="h_phys", checker="check_thermo_modern", question="计算核反应释放核能")
    assert r_u_mev is not None and r_u_mev.passed is True

    # j_phys vs h_phys instrument reading scoping
    r_jp_ruler = dispatch_stem_answer("2.40 cm", "2.4 cm", subject_id="j_phys", checker="check_instrument_reading", question="刻度尺估读长度")
    assert r_jp_ruler is not None and r_jp_ruler.passed is False
    assert r_jp_ruler.misconception_code == "jp_reading_parallax_div_err"

    r_hp_vernier = dispatch_stem_answer("11.4 mm", "11.40 mm", subject_id="h_phys", checker="check_instrument_reading", question="用10分度游标卡尺测长度")
    assert r_hp_vernier is not None and r_hp_vernier.passed is False
    assert r_hp_vernier.misconception_code == "hp_vernier_est_read_err"

    r_hp_micro_half = dispatch_stem_answer("2.500 mm", "2.000 mm", subject_id="h_phys", checker="check_instrument_reading", question="用螺旋测微器测金属丝直径")
    assert r_hp_micro_half is not None and r_hp_micro_half.passed is False
    assert r_hp_micro_half.misconception_code == "hp_micrometer_half_mm_miss"

    r_hp_micro_ok = dispatch_stem_answer("2.500 mm", "2.501 mm", subject_id="h_phys", checker="check_instrument_reading", question="用螺旋测微器测金属丝直径")
    assert r_hp_micro_ok is not None and r_hp_micro_ok.passed is True


def test_hphys_27_verifiers_and_aliases_behaviors() -> None:
    # 1. check_vector_sign
    r1 = dispatch_stem_answer("-5 m/s", "5 m/s", subject_id="h_phys", checker="check_vector_sign")
    assert r1 is not None and not r1.passed and r1.misconception_code == "hp_vector_sign_unassigned"

    # 2. check_brake_stop_time
    r2 = dispatch_stem_answer("16 m", "12 m", subject_id="h_phys", checker="check_brake_stop_time", question="刹车位移")
    assert r2 is not None and not r2.passed and r2.misconception_code == "hp_brake_stop_overshoot"

    # 3. check_incline_decomp (sin/cos swap)
    r3 = dispatch_stem_answer("30 N", "40 N", subject_id="h_phys", checker="check_incline_decomp", question="37°斜面分解")
    assert r3 is not None and not r3.passed and r3.misconception_code == "hp_incline_sin_cos_swap"

    # 4. check_work_dot (cos omitted)
    r4 = dispatch_stem_answer("10 J", "20 J", subject_id="h_phys", checker="check_work_dot", question="恒力夹角60°做功")
    assert r4 is not None and not r4.passed and r4.misconception_code == "hp_work_angle_cos_omitted"

    # 5. check_closed_circuit_r (internal r omitted)
    r5 = dispatch_stem_answer("2 A", "3 A", subject_id="h_phys", checker="check_closed_circuit_r", question="闭合电路求电流")
    assert r5 is not None and not r5.passed and r5.misconception_code == "hp_internal_res_omitted"

    # 6. check_lorentz_zero_work
    r6 = dispatch_stem_answer("0 J", "4 J", subject_id="h_phys", checker="check_lorentz_zero_work")
    assert r6 is not None and not r6.passed and r6.misconception_code == "hp_lorentz_work_nonzero"

    # 7. check_faraday_emf (turns N dropped)
    r7 = dispatch_stem_answer("20 V", "2 V", subject_id="h_phys", checker="check_faraday_emf", question="10匝线圈感应电动势")
    assert r7 is not None and not r7.passed and r7.misconception_code == "hp_faraday_turns_n_drop"

    # 8. check_si_dimensions base set
    r8 = dispatch_stem_answer("kg, m, s, A", "kg, m, s, N", subject_id="h_phys", checker="check_si_dimensions")
    assert r8 is not None and not r8.passed and r8.misconception_code == "hp_si_base_unit_mix"

    # 9. check_kinematic_multi_stage (difference method 6T^2 vs 9T^2)
    r9 = dispatch_stem_answer("2 m/s^2", "3 m/s^2", subject_id="h_phys", checker="check_kinematic_multi_stage", question="用逐差法求6段纸带加速度")
    assert r9 is not None and not r9.passed and r9.misconception_code == "hp_diff_method_odd_drop"

    # 10. check_newton_instant_cut tuple pass & swap trap
    r10_ok = dispatch_stem_answer("(2g, 0)", "(2*g, 0)", subject_id="h_phys", checker="check_newton_instant_cut")
    assert r10_ok is not None and r10_ok.passed is True
    r10_bad = dispatch_stem_answer("(2g, 0)", "(0, 2g)", subject_id="h_phys", checker="check_instant_accel")
    assert r10_bad is not None and not r10_bad.passed and r10_bad.misconception_code == "hp_spring_vs_rope_cut"

    # 11. check_conveyor_plank_crit piecewise integrator + scratch trap
    kin = phys_mod._compute_conveyor_plank_kinematics(m=1.0, M=2.0, mu1=0.2, mu2=0.1, v0=0.0, v_belt=4.0, g=10.0)
    assert abs(kin["t_eq"] - 2.0) < 1e-6 and abs(kin["scratch_ds"] - 4.0) < 1e-6 and abs(kin["critical_F"] - 9.0) < 1e-6
    r11 = dispatch_stem_answer("4 m", "3 m", subject_id="h_phys", checker="check_conveyor_plank_crit", question="求传送带划痕长度")
    assert r11 is not None and not r11.passed and r11.misconception_code == "hp_conveyor_scratch_vs_disp"

    # 12. check_projectile_orbit (rope velocity projection)
    r12 = dispatch_stem_answer("v*cos(theta)", "v/cos(theta)", subject_id="h_phys", checker="check_projectile_orbit", question="绳关联速度")
    assert r12 is not None and not r12.passed and r12.misconception_code == "hp_rope_proj_vel_decomp"

    # 13. check_collision_conservation (boat-person)
    r13 = dispatch_stem_answer("0.5 m", "1.0 m", subject_id="h_phys", checker="check_collision_conservation", question="人船模型求船对地位移")
    assert r13 is not None and not r13.passed and r13.misconception_code == "hp_boat_person_ground_rel_mix"

    # 14. check_electrostatic_cap (const Q/U 4-tuple)
    r14_ok = dispatch_stem_answer("减小, 不变, 增大, 不变", "(减小, 不变, 增大, 不变)", subject_id="h_phys", checker="check_electrostatic_cap")
    assert r14_ok is not None and r14_ok.passed is True
    r14_bad = dispatch_stem_answer("减小, 不变, 增大, 不变", "减小, 减小, 不变, 减小", subject_id="h_phys", checker="check_capacitor_dynamic")
    assert r14_bad is not None and not r14_bad.passed and r14_bad.misconception_code == "hp_cap_const_q_vs_u"

    # 15. check_magnetic_circle (chord-tangent 2x time error)
    r15 = dispatch_stem_answer("2 s", "1 s", subject_id="h_phys", checker="check_magnetic_circle", question="有界磁场运动时间偏向角")
    assert r15 is not None and not r15.passed and r15.misconception_code == "hp_mag_circle_center_geom_err"

    # 16. check_em_induction_rod (rotating rod 1/2 omitted)
    r16 = dispatch_stem_answer("1/2*B*L^2*omega", "B*L^2*omega", subject_id="h_phys", checker="check_em_induction_rod", question="导体棒绕端点转动切割")
    assert r16 is not None and not r16.passed and r16.misconception_code == "hp_rot_rod_emf_half_omit"

    # 17. check_ac_transformer (non-sine RMS / sqrt(2))
    r17 = dispatch_stem_answer("5 V", "5/sqrt(2) V", subject_id="h_phys", checker="check_ac_transformer", question="半波整流非正弦电流有效值")
    assert r17 is not None and not r17.passed and r17.misconception_code == "hp_ac_rms_non_sine_root2"

    # 18. check_wave_optics_multi (bidirectional + n integer set vs missing branch)
    r18_ok = dispatch_stem_answer(
        "4/(4*n+1) m/s 或 4/(4*n+3) m/s",
        "4/(4*n+3) m/s 或 4/(4*n+1) m/s",
        subject_id="h_phys",
        checker="check_wave_optics_multi",
    )
    assert r18_ok is not None and r18_ok.passed is True
    r18_miss = dispatch_stem_answer(
        "4/(4*n+1) m/s 或 4/(4*n+3) m/s",
        "4/(4*n+1) m/s",
        subject_id="h_phys",
        checker="check_mechanical_wave",
    )
    assert r18_miss is not None and not r18_miss.passed and r18_miss.misconception_code == "hp_wave_multi_sol_dir_err"

    # 19. check_thermo_modern: Celsius-vs-Kelvin ratio trap
    r19 = dispatch_stem_answer(
        "109.05 kPa",
        "200 kPa",
        subject_id="h_phys",
        checker="check_thermo_modern",
        question="一定质量理想气体从 27°C 等容升温到 54°C，原压强 100 kPa，求末压强",
    )
    assert r19 is not None and not r19.passed and r19.misconception_code == "hp_gas_temp_celsius_vs_kelvin"


def test_hs_240_misconceptions_taxonomy_and_universal_hydration() -> None:
    hm = {k: v for k, v in mc.MISCONCEPTION_TAXONOMY.items() if k.startswith("hm_")}
    hp = {k: v for k, v in mc.MISCONCEPTION_TAXONOMY.items() if k.startswith("hp_")}
    assert len(hm) == 120
    assert len(hp) == 120

    hm_univ = {k for k, v in hm.items() if v.get("universal") is True}
    hp_univ = {k for k, v in hp.items() if v.get("universal") is True}
    assert len(hm_univ) == 10
    assert len(hp_univ) == 24

    canon27_set = set(CANONICAL_27_HPHYS)
    for code, meta in {**hm, **hp}.items():
        for field in ("tag_zh", "tag_en", "reason_zh", "reason_en", "bridge_zh", "bridge_en", "prerequisite_atlas_id", "checker"):
            assert str(meta.get(field, "")).strip(), f"{code} has empty {field}"
        bare = meta["checker"].split(".")[-1]
        assert bare in CHECKER_TO_PLUGIN, f"{code} uses unregistered checker {meta['checker']}"
        if code.startswith("hp_"):
            assert bare in canon27_set, f"{code} points to non-canonical {meta['checker']}"

    hydrated = validator.get_universal_misconception_codes()
    assert hm_univ.issubset(hydrated)
    assert hp_univ.issubset(hydrated)


def test_hmath_iter2_adversarial_regressions() -> None:
    # Finding 2: radian vs degree mixing must emit hm_radian_deg_mix_formula (even when SymPy cannot parse °)
    r_deg = dispatch_stem_answer("pi/6", "30°", subject_id="h_math", checker="check_trig_identity_simplify", question="弧度角")
    assert r_deg is not None and not r_deg.passed and r_deg.misconception_code == "hm_radian_deg_mix_formula"
    r_deg_rev = dispatch_stem_answer("30°", "pi/6", subject_id="h_math", checker="check_trig_identity_simplify", question="弧度角")
    assert r_deg_rev is not None and not r_deg_rev.passed and r_deg_rev.misconception_code == "hm_radian_deg_mix_formula"

    # Finding 3: numeric integer 0 must not be dropped by falsy-zero in must_be_open_at / optional_closed_at
    r_opt0 = dispatch_stem_answer(
        "(0, 2)",
        "[0, 2)",
        subject_id="h_math",
        checker="check_interval_union_mono",
        question="求单调区间",
        optional_closed_at=[0],
    )
    assert r_opt0 is not None and r_opt0.passed is True
    r_open0 = dispatch_stem_answer(
        "(0, 2)",
        "[0, 2)",
        subject_id="h_math",
        checker="check_interval_union_mono",
        question="求定义域",
        must_be_open_at=[0],
    )
    assert r_open0 is not None and not r_open0.passed and r_open0.misconception_code == "domain_boundary_omitted"

    # Finding 4: piecewise sequence parsing (\begin{cases}, parenthesized conditions, a_1=...; a_n=..., merging)
    assert math_school_mod._parse_seq_piecewise(r"\begin{cases} 1, & n=1 \\ 2n-1, & n\ge 2 \end{cases}") is not None
    assert math_school_mod._parse_seq_piecewise("2*n + 1 (n >= 2); 4 (n = 1)") is not None
    assert math_school_mod._parse_seq_piecewise("a_1=3, n=1; a_n=2n-1, n>=2") is not None

    r_seq_merged = dispatch_stem_answer(
        "2*n + 1 (n >= 2); 3 (n = 1)",
        "2*n + 1",
        subject_id="h_math",
        checker="check_seq_general_sum",
        question="求通项公式",
    )
    assert r_seq_merged is not None and r_seq_merged.passed is True

    r_seq_cases = dispatch_stem_answer(
        r"\begin{cases} 3, & n=1 \\ 2n-1, & n\ge 2 \end{cases}",
        r"a_n = \begin{cases} 2n-1, & n\ge 2 \\ 3, & n=1 \end{cases}",
        subject_id="h_math",
        checker="check_seq_general_sum",
        question="求数列通项",
    )
    assert r_seq_cases is not None and r_seq_cases.passed is True

    # Finding 5: check_vec_coord preserves exact coordinates even with '共线' in question and accepts (0, 0)
    r_vec_zero = dispatch_stem_answer(
        "(0, 0)",
        "(0, 0)",
        subject_id="h_math",
        checker="check_vec_coord",
        question="求零向量的坐标",
    )
    assert r_vec_zero is not None and r_vec_zero.passed is True

    r_vec_col = dispatch_stem_answer(
        "(6, 8)",
        "(3, 4)",
        subject_id="h_math",
        checker="check_vec_coord",
        question="已知向量b与a共线且模为10，求向量b的坐标",
    )
    assert r_vec_col is not None and r_vec_col.passed is False

    # Finding 6: monotone union rejection on '增区间'/'减区间' and check_monotone_intervals without literal '单调'
    r_dec = dispatch_stem_answer(
        "(-inf, 0), (0, +inf)",
        "(-inf, 0) ∪ (0, +inf)",
        subject_id="h_math",
        checker="check_interval_union_mono",
        question="求函数 f(x)=1/x 的减区间",
    )
    assert r_dec is not None and not r_dec.passed and r_dec.misconception_code == "hm_monotone_interval_union"

    r_mono_chk = dispatch_stem_answer(
        "(-inf, 0), (0, +inf)",
        "(-inf, 0) \\cup (0, +inf)",
        subject_id="h_math",
        checker="check_monotone_intervals",
        question="求递增范围",
    )
    assert r_mono_chk is not None and not r_mono_chk.passed and r_mono_chk.misconception_code == "hm_monotone_interval_union"

    # Finding 7: check_conic_vieta_step strips leading e= / a= on eccentricity scalars
    r_vieta_e = dispatch_stem_answer(
        "e=sqrt(3)/2",
        "sqrt(3)/2",
        subject_id="h_math",
        checker="check_conic_vieta_step",
        question="求椭圆离心率",
    )
    assert r_vieta_e is not None and r_vieta_e.passed is True


def test_hphys_iter2_adversarial_regressions() -> None:
    # Finding 1: composite SI number+unit equivalence against named SI units while isolating rad/s vs Hz
    assert dispatch_stem_answer("1 kg*m^2/s^3", "1 W", subject_id="h_phys", checker="check_si_dimensions").passed is True
    assert dispatch_stem_answer("10 kg*m/s^2", "10 N", subject_id="h_phys", checker="check_fbd_balance").passed is True
    assert dispatch_stem_answer("1 N*m", "1 J", subject_id="h_phys", checker="check_work_dot").passed is True
    assert dispatch_stem_answer("5 J/C", "5 V", subject_id="h_phys", checker="check_si_dimensions").passed is True
    assert dispatch_stem_answer("3 Wb/m^2", "3 T", subject_id="h_phys", checker="check_si_dimensions").passed is True
    assert dispatch_stem_answer("10 rad/s", "10 Hz", subject_id="h_phys", checker="check_si_dimensions").passed is False

    # Finding 8: Celsius-vs-Kelvin unitless & single-initial-temp ratio traps
    r_unitless = dispatch_stem_answer(
        "120 K",
        "60",
        subject_id="h_phys",
        checker="check_thermo_modern",
        question="理想气体初始温度为 30°C，求某温度",
    )
    assert r_unitless is not None and not r_unitless.passed and r_unitless.misconception_code == "hp_gas_temp_celsius_vs_kelvin"

    r_single_c = dispatch_stem_answer(
        "606.3 K",
        "60 °C",
        subject_id="h_phys",
        checker="check_thermo_modern",
        question="理想气体在30°C时压强为p，等容升压至2p，求末态温度",
    )
    assert r_single_c is not None and not r_single_c.passed and r_single_c.misconception_code == "hp_gas_temp_celsius_vs_kelvin"

    # Finding 9: comma-separated multi-solution wave expressions
    r_wave_comma = dispatch_stem_answer(
        "4/(4*n+1) m/s, 4/(4*n+3) m/s",
        "4/(4*n+3) m/s 或 4/(4*n+1) m/s",
        subject_id="h_phys",
        checker="check_wave_optics_multi",
        question="求机械波波速通解",
    )
    assert r_wave_comma is not None and r_wave_comma.passed is True


def test_hmath_iter3_proportional_eq_and_seq_piecewise_regressions() -> None:
    # Conic eccentricity & constant-equation false-acceptance regressions
    for chk in ("check_conic_vieta_step", "check_conic_geom_props"):
        r_mismatch = dispatch_stem_answer(
            "e = 1/2",
            "e = sqrt(3)/2",
            question="求椭圆离心率",
            checker=chk,
            subject_id="h_math",
        )
        assert r_mismatch is not None and r_mismatch.passed is False

        r_hyper = dispatch_stem_answer(
            "e = 2",
            "e = 3",
            question="求双曲线离心率",
            checker=chk,
            subject_id="h_math",
        )
        assert r_hyper is not None and r_hyper.passed is False

        r_zero = dispatch_stem_answer(
            "e = 0",
            "e = 1/2",
            question="求离心率",
            checker=chk,
            subject_id="h_math",
        )
        assert r_zero is not None and r_zero.passed is False

        r_const = dispatch_stem_answer(
            "1 = 2",
            "3 = 4",
            question="求椭圆离心率",
            checker=chk,
            subject_id="h_math",
        )
        assert r_const is not None and r_const.passed is False

        r_e2_bad = dispatch_stem_answer(
            "e^2 = 1/4",
            "e^2 = 3/4",
            question="求椭圆离心率",
            checker=chk,
            subject_id="h_math",
        )
        assert r_e2_bad is not None and r_e2_bad.passed is False

        assert dispatch_stem_answer("e = sqrt(3)/2", "sqrt(3)/2", question="求椭圆离心率", checker=chk, subject_id="h_math").passed is True
        assert dispatch_stem_answer("e = 1/2", "1/2", question="求椭圆离心率", checker=chk, subject_id="h_math").passed is True
        assert dispatch_stem_answer("e = sqrt(3)/2", "e = sqrt(3)/2", question="求椭圆离心率", checker=chk, subject_id="h_math").passed is True
        assert dispatch_stem_answer("x^2/4 + y^2/3 = 1", "3*x^2 + 4*y^2 - 12 = 0", question="求椭圆方程", checker=chk, subject_id="h_math").passed is True
        assert dispatch_stem_answer("e^2 = 1/4", "4*e^2 - 1 = 0", question="求椭圆离心率", checker=chk, subject_id="h_math").passed is True

    r_ecc_swap = dispatch_stem_answer(
        "e = 1/2",
        "e = 2",
        question="求椭圆离心率",
        checker="check_conic_geom_props",
        subject_id="h_math",
    )
    assert r_ecc_swap is not None and r_ecc_swap.passed is False
    assert r_ecc_swap.misconception_code == "hm_conic_focus_ecc_err"

    # General fallback proportional check must not accept e=1 vs e=2 or 1=2 vs 3=4
    for chk in ("check_deriv_tangent_param", "check_seq_general_sum"):
        r_e_const = dispatch_stem_answer(
            "e=1",
            "e=2",
            question="求参数",
            checker=chk,
            subject_id="h_math",
        )
        assert r_e_const is not None and r_e_const.passed is False

    # _parse_seq_piecewise Chinese condition wrappers & CJK adjacent to n=1 / n>=2
    pw_wrapped = math_school_mod._parse_seq_piecewise(
        r"\begin{cases} 1, & \text{当 n=1 时} \\ 2n-1, & \text{当 n\ge 2 时} \end{cases}"
    )
    pw_cjk_adj = math_school_mod._parse_seq_piecewise(
        r"\begin{cases} 1, & n=1时 \\ 2n-1, & n\ge 2时 \end{cases}"
    )
    assert pw_wrapped is not None and str(pw_wrapped[0]) == "1" and str(pw_wrapped[1]) == "2*n - 1"
    assert pw_cjk_adj is not None and str(pw_cjk_adj[0]) == "1" and str(pw_cjk_adj[1]) == "2*n - 1"

    r_seq_cn = dispatch_stem_answer(
        r"\begin{cases} 1, & \text{当 n=1 时} \\ 2n-1, & \text{当 n\ge 2 时} \end{cases}",
        r"a_n = \begin{cases} 1, & n=1时 \\ 2n-1, & n\ge 2时 \end{cases}",
        question="求通项公式",
        checker="check_seq_general_sum",
        subject_id="h_math",
    )
    assert r_seq_cn is not None and r_seq_cn.passed is True


def test_hmath_iter4_implicit_coeff_symbolic_guard_euler_and_nested_text_regressions() -> None:
    # 1. Implicit numeric coefficients on bare symbol e must not bypass _proportional_eq_equiv
    for chk in ("check_conic_geom_props", "check_conic_vieta_step", ""):
        for exp, ans in (
            ("4e^2 - 1 = 0", "4e^2 - 3 = 0"),
            ("3e^2 - 5e + 2 = 0", "3e^2 - 5e + 1 = 0"),
            ("2e = 1", "2e = 2"),
            ("(2e)^2 = 1", "(2e)^2 = 4"),
        ):
            r_bad = dispatch_stem_answer(
                exp,
                ans,
                question="求椭圆离心率",
                checker=chk,
                subject_id="h_math",
            )
            assert r_bad is not None and r_bad.passed is False, f"{chk!r} false-accepted {exp!r} vs {ans!r}"

        for exp, ans in (
            ("2e = 1", "e = 1/2"),
            ("3e^2 - 1 = 0", "6e^2 - 2 = 0"),
        ):
            r_ok = dispatch_stem_answer(
                exp,
                ans,
                question="求椭圆离心率",
                checker=chk,
                subject_id="h_math",
            )
            assert r_ok is not None and r_ok.passed is True, f"{chk!r} rejected equivalent {exp!r} vs {ans!r}"

    # 2. Symbolic answers with real=True must not raise TypeError in relational comparisons
    for ans in ("e = e", "e = a + 1", "2*k", "a"):
        r_sym = dispatch_stem_answer(
            "e = 1/2",
            ans,
            question="求椭圆离心率",
            checker="check_conic_geom_props",
            subject_id="h_math",
        )
        assert r_sym is not None and r_sym.passed is False

    r_sym_bare = dispatch_stem_answer(
        "1/2",
        "a",
        question="求椭圆离心率",
        checker="check_conic_geom_props",
        subject_id="h_math",
    )
    assert r_sym_bare is not None and r_sym_bare.passed is False

    for q_solid in ("求点到平面的距离", "求线面角正弦"):
        r_solid_sym = dispatch_stem_answer(
            "1/2",
            "x",
            question=q_solid,
            checker="check_solid_angle_dist",
            subject_id="h_math",
        )
        assert r_solid_sym is not None and r_solid_sym.passed is False

    # 3. bare_e_sym scoping: Euler's e^x / exp(x) must not be hijacked on non-conic checkers or parabola questions
    r_parab_tan = dispatch_stem_answer(
        "y = e^x",
        "y = exp(x)",
        question="求与抛物线相关的切线方程",
        checker="check_deriv_tangent_param",
        subject_id="h_math",
    )
    assert r_parab_tan is not None and r_parab_tan.passed is True

    r_ellipse_tan = dispatch_stem_answer(
        "y = e*x",
        "y = exp(1)*x",
        question="求椭圆的切线方程",
        checker="check_deriv_tangent_param",
        subject_id="h_math",
    )
    assert r_ellipse_tan is not None and r_ellipse_tan.passed is True

    r_parab_fallback = dispatch_stem_answer(
        "y = e^x",
        "y = exp(x)",
        question="求与抛物线相关的切线方程",
        checker="",
        subject_id="h_math",
    )
    assert r_parab_fallback is not None and r_parab_fallback.passed is True

    # 4. Recursive _unwrap_tex_text_wrappers handles nested \text / \mathrm / \mbox
    pw_nested_text = math_school_mod._parse_seq_piecewise(
        r"\begin{cases} 1, & \text{当 \text{n=1} 时} \\ 2n-1, & \text{当 n\ge 2 时} \end{cases}"
    )
    pw_nested_rm = math_school_mod._parse_seq_piecewise(
        r"\begin{cases} 1, & \text{当 \mathrm{n=1} 时} \\ 2n-1, & \text{当 \mbox{n\ge 2} 时} \end{cases}"
    )
    assert pw_nested_text is not None and str(pw_nested_text[0]) == "1" and str(pw_nested_text[1]) == "2*n - 1"
    assert pw_nested_rm is not None and str(pw_nested_rm[0]) == "1" and str(pw_nested_rm[1]) == "2*n - 1"

    r_seq_nested = dispatch_stem_answer(
        r"\begin{cases} 1, & \text{当 \text{n=1} 时} \\ 2n-1, & \text{当 \mathrm{n\ge 2} 时} \end{cases}",
        r"a_n = \begin{cases} 1, & n=1时 \\ 2n-1, & n\ge 2时 \end{cases}",
        question="求通项公式",
        checker="check_seq_general_sum",
        subject_id="h_math",
    )
    assert r_seq_nested is not None and r_seq_nested.passed is True


def test_zero_trailing_unit_or_symbol_bypass_rejected() -> None:
    """Zero expected must reject trailing units/symbols like '0 cm', '0 kg', '0 xyz', '0x' across j_math/h_math."""
    for sid, chk in (
        ("j_math", "check_linear_solve"),
        ("h_math", "check_linear_solve"),
        ("h_math", "check_interval_union_mono"),
        ("h_math", "check_deriv_tangent_param"),
        ("h_math", "check_trig_identity_simplify"),
        ("h_math", "check_seq_general_sum"),
    ):
        for bad_ans in ("0 cm", "0 kg", "0 xyz", "0x", "0*x", r"0\mathrm{cm}"):
            res = dispatch_stem_answer(
                "0",
                bad_ans,
                subject_id=sid,
                verifier_plugin="math_school",
                checker=chk,
            )
            assert res is not None and res.passed is False, (sid, chk, bad_ans, res)

    for exp, bad_ans in (
        ("x = 0", "x = 0 cm"),
        ("y = 0", "y = 0 cm"),
        ("(0, 0)", "(0 cm, 0)"),
        ("(0, 1)", "(0 cm, 1)"),
        ("{0}", "{0 cm}"),
    ):
        res_eq = dispatch_stem_answer(
            exp,
            bad_ans,
            subject_id="h_math",
            verifier_plugin="math_school",
            checker="check_linear_solve",
        )
        assert res_eq is not None and res_eq.passed is False, (exp, bad_ans, res_eq)

    # Legitimate mathematically equivalent zero representations must still pass
    for chk, ok_ans in (
        ("check_linear_solve", "0.0"),
        ("check_trig_identity_simplify", "sin(0)"),
        ("check_trig_identity_simplify", r"\cos(\frac{\pi}{2})"),
        ("check_complex_arith_mod_conj", "0 + 0i"),
    ):
        res_ok = dispatch_stem_answer(
            "0",
            ok_ans,
            subject_id="h_math",
            verifier_plugin="math_school",
            checker=chk,
        )
        assert res_ok is not None and res_ok.passed is True, (chk, ok_ans, res_ok)


def test_hmath_complex_zero_question_vars_and_structured_zero_cm_regressions() -> None:
    """Verify '0' vs '0 + 0i' (complex context), '0' vs 'a - a' (question var), and structured '0 cm' rejections."""
    # 1. '0' vs '0 + 0i' (question='复数') passes across all 79 algebraic math_school checkers (including all 25 h_math checkers)
    algebraic_checkers = [c for c in math_school_mod.MATH_SCHOOL_CHECKER_NAMES if c != "check_solid_net_view"]
    for chk in algebraic_checkers:
        res_c = dispatch_stem_answer(
            "0",
            "0 + 0i",
            question="复数",
            subject_id="h_math",
            verifier_plugin="math_school",
            checker=chk,
        )
        assert res_c is not None and res_c.passed is True, (chk, res_c)

    # 2. '0' vs 'a - a' passes ONLY when 'a' is a legitimate variable in question (never as '0*a' / '0a')
    for chk in (*CANONICAL_12_HMATH, *LEGACY_13_HMATH_ROUTES, "check_linear_solve"):
        res_qvar = dispatch_stem_answer(
            "0",
            "a - a",
            question="计算 a - a 的值",
            subject_id="h_math",
            verifier_plugin="math_school",
            checker=chk,
        )
        assert res_qvar is not None and res_qvar.passed is True, (chk, res_qvar)

        for bad_qvar in ("0*a", "0a", "x - x"):
            res_bad_qvar = dispatch_stem_answer(
                "0",
                bad_qvar,
                question="计算 a - a 的值",
                subject_id="h_math",
                verifier_plugin="math_school",
                checker=chk,
            )
            assert res_bad_qvar is not None and res_bad_qvar.passed is False, (chk, bad_qvar, res_bad_qvar)

        res_no_q = dispatch_stem_answer(
            "0",
            "a - a",
            question="",
            subject_id="h_math",
            verifier_plugin="math_school",
            checker=chk,
        )
        assert res_no_q is not None and res_no_q.passed is False, (chk, res_no_q)

    # 3. Structured sub-path '0 cm' / '0*x' bypasses must be rejected
    structured_cases = [
        ("x = 0, y = 1", "x = 0 cm, y = 1", "", "check_linear_system"),
        ("x = 0, y = 1", "x = 0 cm, y = 1", "", "check_linear_solve"),
        ("x_1 = 0, x_2 = 1", "x_1 = 0 cm, x_2 = 1", "", "check_linear_solve"),
        ("x_1 = 0, x_2 = 1", "x_1 = 0 cm, x_2 = 1", "", "check_quad_degenerate"),
        ("min = 0, max = 1", "min = 0 cm, max = 1", "", "check_deriv_tangent_param"),
        ("min = 0, max = 1", "min = 0 cm, max = 1", "", "check_conic_vieta_step"),
        ("(0, 1)", "(0 cm, 1)", "", "check_vec_coord"),
        ("(0, 1)", "(0 cm, 1)", "", "check_vec_dot_sign"),
        ("(0, 1)", "(0 cm, 1)", "", "check_space_normal_vec"),
        ("(0, 1)", "(0 cm, 1)", "", "check_solid_angle_dist"),
        ("(0, 1)", "(0 cm, 1)", "", "check_solid_geom"),
        ("(0, 0, 1)", "(0 cm, 0, 1)", "", "check_space_normal_vec"),
        ("(0, 1, 0)", "(0 cm, 1, 0)", "求平面法向量", "check_space_normal_vec"),
        ("(0, 0, 1)", "(0 cm, 0, 1)", "", "check_solid_angle_dist"),
        ("(0, 0, 1)", "(0 cm, 0, 1)", "", "check_solid_geom"),
        ("e = 0", "e = 0 cm", "", "check_conic_geom_props"),
        ("e = 0", "e = 0 cm", "", "check_conic_vieta_step"),
        ("d = 0", "d = 0 cm", "", "check_solid_angle_dist"),
        ("d = 0", "d = 0 cm", "", "check_solid_geom"),
        ("x = 0", "x = 0 cm", "", "check_complex_arith_mod_conj"),
        ("x = 0", "x = 0 cm", "", "check_complex_value"),
        ("x = 0", "x = 0 cm", "", "check_inv_prop_area"),
        ("{0, x}", "{0*x, x}", "", "check_linear_solve"),
        ("{0, x}", "{0*x, x}", "", "check_empty_set_case"),
        ("0:1", "0 cm:1", "", "check_similarity_scale"),
    ]
    for exp, bad_ans, q, chk in structured_cases:
        res = dispatch_stem_answer(
            exp,
            bad_ans,
            question=q,
            subject_id="h_math",
            verifier_plugin="math_school",
            checker=chk,
        )
        assert res is not None and res.passed is False, (exp, bad_ans, q, chk, res)


def test_hmath_r4_piecewise_seq_subscript_interval_complex_regressions() -> None:
    """Verify R4 fixes: piecewise seq 0 cm/0*x guard, subscripted question vars, complex interval, and tight allow_complex."""
    # 1. Piecewise sequence branches must block '0 cm' and '0*x' in both n=1 and n>=2 (piecewise & merged)
    for exp, bad_ans in (
        ("a_1 = 0, a_n = 2*n (n >= 2)", "a_1 = 0 cm, a_n = 2*n (n >= 2)"),
        ("a_1 = 0, a_n = 2*n (n >= 2)", "a_1 = 0*x, a_n = 2*n (n >= 2)"),
        ("a_1 = 1, a_n = 0 (n >= 2)", "a_1 = 1, a_n = 0 cm (n >= 2)"),
        ("a_1 = 0, a_n = 0 (n >= 2)", "0 cm"),
        ("n - 1", "a_1 = 0 cm, a_n = n - 1 (n >= 2)"),
    ):
        res_pw = dispatch_stem_answer(
            exp,
            bad_ans,
            subject_id="h_math",
            verifier_plugin="math_school",
            checker="check_seq_general_sum",
        )
        assert res_pw is not None and res_pw.passed is False, (exp, bad_ans, res_pw)

    assert (
        dispatch_stem_answer(
            "a_1 = 0, a_n = 2*n (n >= 2)",
            "a_1 = 0, a_n = 2*n (n >= 2)",
            subject_id="h_math",
            verifier_plugin="math_school",
            checker="check_seq_general_sum",
        ).passed
        is True
    )

    # 2. Subscripted question variables (a_1 / a_{1} / x_1) match flattened AST names while rejecting 0*a_1 / 0a_1 / 0 cm
    for ok_ans, q_txt in (
        ("a_1 - a_1", "求 a_1 的值"),
        ("a_{1} - a_{1}", "求 a_1 的值"),
        ("x_1 - x_1", "已知 x_1 = 2，求 x_1 - x_1"),
    ):
        r_sub_ok = dispatch_stem_answer(
            "0",
            ok_ans,
            question=q_txt,
            subject_id="h_math",
            verifier_plugin="math_school",
            checker="check_linear_solve",
        )
        assert r_sub_ok is not None and r_sub_ok.passed is True, (ok_ans, q_txt, r_sub_ok)

    for bad_ans in ("0*a_1", "0a_1", "0 cm"):
        r_sub_bad = dispatch_stem_answer(
            "0",
            bad_ans,
            question="求 a_1 的值",
            subject_id="h_math",
            verifier_plugin="math_school",
            checker="check_linear_solve",
        )
        assert r_sub_bad is not None and r_sub_bad.passed is False, (bad_ans, r_sub_bad)

    # 3. _interval_zero_blocked propagates allow_complex_i=allow_complex across all 79 algebraic checkers
    algebraic_checkers = [c for c in math_school_mod.MATH_SCHOOL_CHECKER_NAMES if c != "check_solid_net_view"]
    for chk in algebraic_checkers:
        r_iv_ok = dispatch_stem_answer(
            "(0, 1)",
            "(0 + 0i, 1)",
            question="复数",
            subject_id="h_math",
            verifier_plugin="math_school",
            checker=chk,
        )
        assert r_iv_ok is not None and r_iv_ok.passed is True, (chk, r_iv_ok)

        r_iv_bad = dispatch_stem_answer(
            "(0, 1)",
            "(0 cm + 0i, 1)",
            question="复数",
            subject_id="h_math",
            verifier_plugin="math_school",
            checker=chk,
        )
        assert r_iv_bad is not None and r_iv_bad.passed is False, (chk, r_iv_bad)

    # 4. Tight allow_complex must not match 'i' inside sin/min/lim/pi or bare '0 i' without complex context
    for exp, bad_ans, q_txt, chk in (
        ("0", "i - i", "求 sin(x) 的值", "check_trig_identity_simplify"),
        ("0", "0 i", "", "check_linear_solve"),
        ("0", "0 i", "求 min(a, b) 与 lim_{x->0} x 的值", "check_linear_solve"),
        ("0", "i - i", "已知向量 b 与 a 共线且模为 10", "check_vec_coord"),
    ):
        r_non_c = dispatch_stem_answer(
            exp,
            bad_ans,
            question=q_txt,
            subject_id="h_math",
            verifier_plugin="math_school",
            checker=chk,
        )
        assert r_non_c is not None and r_non_c.passed is False, (exp, bad_ans, q_txt, chk, r_non_c)

    # Legitimate standalone i / 2i / \mathrm{i} without Chinese keyword still passes when expected or question has complex i
    assert (
        dispatch_stem_answer(
            "3 + 2i",
            "2i + 3",
            question="",
            subject_id="h_math",
            verifier_plugin="math_school",
            checker="check_linear_solve",
        ).passed
        is True
    )
    assert (
        dispatch_stem_answer(
            "0",
            "0 + 0i",
            question="已知 z = 1 + i，求实数结果",
            subject_id="h_math",
            verifier_plugin="math_school",
            checker="check_linear_solve",
        ).passed
        is True
    )
