"""Adversarial unit tests for all 33 `u_prob` verifiers, mpmath bisection quantiles, FSM & routing (Phase 4 M2)."""

from __future__ import annotations

import inspect
import re

from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.stem_verifiers import (
    CHECKER_TO_PLUGIN,
    _infer_plugin,
    dispatch_stem_answer,
    univ_stem,
)
from deeptutor.services.practice.stem_verifiers.univ_stem import (
    _PROB_ALIASES,
    UNIV_PROB_CHECKER_NAMES,
    exact_chi2_quantile,
    exact_f_quantile,
    exact_t_quantile,
    verify_prob_answer,
    verify_univ_steps,
)
from deeptutor.services.practice.taxonomy import _EXPLICIT_SUBJECT_PATTERNS


def test_u_prob_registry_and_zero_findroot_invariant() -> None:
    assert len(UNIV_PROB_CHECKER_NAMES) == 33
    assert _PROB_ALIASES == {}
    for chk in UNIV_PROB_CHECKER_NAMES:
        assert CHECKER_TO_PLUGIN.get(chk) == "u_prob", chk

    for code, meta in MISCONCEPTION_TAXONOMY.items():
        if meta.get("subject_id") == "u_prob":
            bare = str(meta.get("checker", "")).split(".")[-1]
            assert CHECKER_TO_PLUGIN.get(bare) == "u_prob", (code, bare)

    src = inspect.getsource(univ_stem)
    assert "findroot" not in src


def test_u_prob_hypothesis_fsm_across_all_three_checkers() -> None:
    for chk in ("check_hypothesis_decision", "check_chi2_gof_conting", "check_anova_oneway"):
        r_inv = verify_prob_answer("不能拒绝H0", "拒绝H0", checker=chk)
        assert r_inv.passed is False and r_inv.misconception_code == "up_pval_reject_inverted", chk

        assert verify_prob_answer("不能拒绝H0", "不拒绝H0", checker=chk).passed is True
        assert verify_prob_answer("拒绝H0", "不接受H0", checker=chk).passed is True

        r_h1 = verify_prob_answer("拒绝H0", "拒绝H1，接受H0", checker=chk)
        assert r_h1.passed is False and r_h1.misconception_code == "up_pval_reject_inverted", chk

        r_acc = verify_prob_answer("不能拒绝H0", "接受H0", checker=chk)
        assert r_acc.passed is True

        r_true = verify_prob_answer("不能拒绝H0", "证明H0为真", checker=chk)
        assert r_true.passed is False and r_true.misconception_code == "up_accept_h0_proves_true", chk

        r_pval = verify_prob_answer("不能拒绝H0", "H0为真的概率是0.08", checker=chk)
        assert r_pval.passed is False and r_pval.misconception_code == "up_pval_as_prob_h0_true", chk

        # H1 negated phrasing must NEVER invert H0 polarity
        r_not_acc_h1_bad = verify_prob_answer("拒绝H0", "不接受H1", checker=chk)
        assert r_not_acc_h1_bad.passed is False and r_not_acc_h1_bad.misconception_code == "up_pval_reject_inverted", chk
        assert verify_prob_answer("不能拒绝H0", "不接受H1", checker=chk).passed is True, chk
        assert verify_prob_answer("不能拒绝H0", "do not accept H1", checker=chk).passed is True, chk
        assert verify_prob_answer("拒绝H0", "不拒绝H1", checker=chk).passed is True, chk
        assert verify_prob_answer("拒绝H0", "do not reject H1", checker=chk).passed is True, chk
        r_not_rej_h1_bad = verify_prob_answer("不能拒绝H0", "不拒绝H1", checker=chk)
        assert r_not_rej_h1_bad.passed is False and r_not_rej_h1_bad.misconception_code == "up_pval_reject_inverted", chk

        # Chinese negated-rejection variants (`未能拒绝` / `未拒绝` / `没有拒绝`) for H0 and H1
        for neg_h0 in ("未能拒绝H0", "未拒绝H0", "没有拒绝H0", "未能拒绝原假设", "未拒绝零假设"):
            assert verify_prob_answer("不能拒绝H0", neg_h0, checker=chk).passed is True, (chk, neg_h0)
            r_inv_neg = verify_prob_answer("拒绝H0", neg_h0, checker=chk)
            assert r_inv_neg.passed is False and r_inv_neg.misconception_code == "up_pval_reject_inverted", (chk, neg_h0)

        for neg_h1 in ("未能拒绝H1", "未拒绝H1", "没有拒绝H1"):
            assert verify_prob_answer("拒绝H0", neg_h1, checker=chk).passed is True, (chk, neg_h1)
            r_inv_h1 = verify_prob_answer("不能拒绝H0", neg_h1, checker=chk)
            assert r_inv_h1.passed is False and r_inv_h1.misconception_code == "up_pval_reject_inverted", (chk, neg_h1)

        for neg_acc_h0 in ("未接受H0", "没有接受H0", "未能接受H0"):
            r_na = verify_prob_answer("拒绝H0", neg_acc_h0, checker=chk)
            assert r_na.passed is True and not (r_na.details or {}).get("note"), (chk, neg_acc_h0)


def test_u_prob_bounds_bug_fix() -> None:
    assert verify_prob_answer(
        "2", "2", question="求均匀分布 U(0, 0.5) 概率密度 f(x)", checker="check_norm_constant"
    ).passed is True
    assert verify_prob_answer(
        "5", "5", question="求期望 E(X) 与概率", checker="check_expect_var"
    ).passed is True
    assert verify_prob_answer(
        "5", "5", question="求 Var(X-Y)", checker="check_var_sum_cov"
    ).passed is True
    assert verify_prob_answer(
        "-1.96", "-1.96", question="求下侧正态分位数", checker="check_sampling_dist"
    ).passed is True

    r_oob = verify_prob_answer("0.4", "1.2", question="求事件 A 的概率 P(A)", checker="check_prob_bounds")
    assert r_oob.passed is False and r_oob.misconception_code == "up_prob_out_of_bounds"

    r_norm = verify_prob_answer("2", "3", question="求概率密度常数 k", checker="check_norm_constant")
    assert r_norm.passed is False and r_norm.misconception_code == "up_pmf_pdf_norm_const"


def test_u_prob_mpmath_bisection_quantiles() -> None:
    assert abs(float(exact_chi2_quantile(0.05, 10)) - 18.307038053275146) < 1e-10
    assert abs(float(exact_chi2_quantile(0.975, 1)) - 0.0009820691171752555) < 1e-10
    assert abs(float(exact_chi2_quantile(0.025, 100)) - 129.5611971858366) < 1e-10
    assert abs(float(exact_t_quantile(0.025, 10)) - 2.2281388519649385) < 1e-10
    assert abs(float(exact_f_quantile(0.05, 5, 10)) - 3.325834530413011) < 1e-10

    # Reciprocal identity F_{1-a}(d1, d2) * F_a(d2, d1) == 1
    for a, d1, d2 in ((0.05, 5, 10), (0.025, 3, 12), (0.01, 8, 15)):
        prod = float(exact_f_quantile(1 - a, d1, d2) * exact_f_quantile(a, d2, d1))
        assert abs(prod - 1.0) < 1e-10


def test_u_prob_11_engines_5_new_checkers_and_preproc() -> None:
    # 5 newly promoted checkers
    assert verify_prob_answer(
        "10", "2", checker="check_desc_stats", problem_context={"height": 2}
    ).misconception_code == "up_hist_height_vs_freq"
    assert verify_prob_answer(
        "sqrt(3*A2)", "sqrt(3*S2)", checker="check_mom_estimator"
    ).misconception_code == "up_mom_sample_moment_err"
    assert verify_prob_answer(
        "0.5, 0.5", "0.4, 0.4", checker="check_estimator_criteria", problem_context={"require_sum_one": True}
    ).misconception_code == "up_unbiased_lin_comb_sum1"
    assert verify_prob_answer(
        "0.5, 0.5", "0.3, 0.7", checker="check_estimator_criteria", problem_context={"require_sum_one": True}
    ).passed is True
    assert verify_prob_answer(
        "0.5, 0.5", "1/3, 2/3", checker="check_estimator_criteria", problem_context={"require_sum_one": True}
    ).passed is True
    assert verify_prob_answer(
        "12.5", "12.5001", checker="check_chi2_gof_conting"
    ).passed is True
    assert verify_prob_answer("12 和 3", "3 和 12", checker="check_anova_oneway").passed is False
    assert verify_prob_answer(
        "4.0", "2.0", checker="check_anova_oneway", problem_context={"ss_a": 20, "ss_e": 10}
    ).misconception_code == "up_anova_f_ms_vs_ss"

    # CI swapped bounds
    r_swap = verify_prob_answer("[1.2, 3.4]", "[3.4, 1.2]", checker="check_ci_pivot")
    assert r_swap.passed is False and r_swap.misconception_code == "up_ci_var_chi2_bounds_swap"

    # Local u_prob preprocessor & structural comparators
    assert verify_prob_answer("theta >= 4.2", "4.2 <= theta", checker="check_mle").passed is True
    assert verify_prob_answer(r"\binom{5}{2}", "10", checker="check_binom_poisson").passed is True
    assert verify_prob_answer(r"\bar{x} + \hat{\theta}", r"\hat{\theta} + \bar{x}", checker="check_mle").passed is True
    assert verify_prob_answer("mu", "m*u", checker="check_mle").passed is False
    assert verify_prob_answer("xi", "x*i", checker="check_mle").passed is False
    assert verify_prob_answer("N(0, 4)", "N(0, 2^2)", checker="check_normal_z_score").passed is True
    assert verify_prob_answer("50%", "0.5", checker="check_prob_bounds").passed is True

    # Chained inequalities & optional estimator LHS stripping
    assert verify_prob_answer("0 <= x <= 1 且 0 <= y <= 1-x", "1 >= x >= 0 且 0 <= y <= 1-x", checker="check_joint_pdf").passed is True
    assert verify_prob_answer("0 <= x <= 1", "1 >= x >= 0", checker="check_joint_pdf").passed is True
    assert verify_prob_answer("0 <= x <= 1", "0 <= x <= 2", checker="check_joint_pdf").passed is False
    assert verify_prob_answer(r"\bar{X}", r"\hat{\theta} = \bar{X}", checker="check_mle").passed is True
    assert verify_prob_answer(r"\hat{\theta} = \bar{X}", r"theta_hat = \bar{X}", checker="check_mom_estimator").passed is True
    assert verify_prob_answer(r"\bar{X}", r"\hat{\theta} = 2*\bar{X}", checker="check_mle").passed is False


def test_u_prob_steps_d_x_and_anchored_var() -> None:
    for bad_step in (
        ["Var(2X+3) = 4*Var(X) + 3"],
        ["Var(2X+3) = 4*Var(X) + 3^2"],
        ["Var(2X+3) = 4*Var(X) + 3**2"],
        ["Var(X+3) = Var(X) + 3"],
        ["D(2X+3) = 2*D(X)"],
        ["Var(0.5X) = 0.5*Var(X)"],
    ):
        r = verify_univ_steps(bad_step, subject_id="u_prob")
        assert r is not None and r["all_valid"] is False, bad_step
        assert r["misconception_code"] == "up_var_scale_no_square", bad_step

    r_var_pow_ok = verify_univ_steps(["Var(2X+3) = 2^2*Var(X)"], subject_id="u_prob")
    assert r_var_pow_ok is not None and r_var_pow_ok["all_valid"] is True

    r_ok = verify_univ_steps(["D(2X+3) = 4*D(X)"], subject_id="u_prob")
    assert r_ok is not None and r_ok["all_valid"] is True
    assert verify_univ_steps(["some unparseable gibberish ???"], subject_id="u_prob") is None


def test_u_prob_routing_and_taxonomy_fixes() -> None:
    # Explicit subject_id=u_prob commutative events AB == BA
    r_ev = dispatch_stem_answer(
        "AB",
        "BA",
        question="设事件A与B，交事件AB等于：",
        subject_id="u_prob",
        verifier_plugin="univ_stem",
        checker="check_prob_bounds",
    )
    assert r_ev is not None and r_ev.passed is True and r_ev.tier == "stem_univ_prob"

    # Unlabelled routing fixes
    for prompt in (
        "求二维随机变量的协方差矩阵",
        "用雅可比行列式求瑞利分布密度",
        "电阻值服从正态分布，求假设检验 p 值",
        "三个独立元件串联系统的可靠度",
        "单因素方差分析 ANOVA F检验",
        "列联表独立性卡方检验",
        "一元线性回归最小二乘估计",
        "计算 P(A|B) 与 P(AB)",
    ):
        assert _infer_plugin(prompt, "", "") == "u_prob", prompt

    # Backtracking fix on F^{-1}(0.95) and (x+1)^{-1}, while (AB)^{-1} stays u_linalg
    assert _infer_plugin("求 F^{-1}(0.95) 的值", "", "") != "u_linalg"
    assert _infer_plugin("计算 (x+1)^{-1} 的不定积分", "", "") != "u_linalg"
    assert _infer_plugin("化简 (AB)^{-1}", "", "") == "u_linalg"

    # Taxonomy Tier 1 & Tier 2 matches
    def _match_tax(text: str) -> str:
        for sid, pat in _EXPLICIT_SUBJECT_PATTERNS:
            if pat.search(text):
                return sid
        return ""

    assert _match_tax("数理统计期中复习") == "u_prob"
    for topic_txt in ("极大似然估计专题", "方差分析 ANOVA", "卡方拟合优度检验", "一元线性回归最小二乘"):
        assert _match_tax(topic_txt) == "u_prob", topic_txt
