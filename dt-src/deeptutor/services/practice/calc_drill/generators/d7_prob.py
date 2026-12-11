"""Domain D7 generators: Probability & Statistics (levels 265-300, 4 generators)."""

from __future__ import annotations

import random
from typing import Any

from ..base import CalcLevelSpec, CalcProblem
from ..ugly_filter import UglyNumberFilter, generate_with_filter


class ProbCommonMomentsGenerator:
    generator_id = "prob_common_moments"

    def generate(
        self,
        level: CalcLevelSpec,
        seed: int,
        *,
        ugly_filter: UglyNumberFilter | None = None,
    ) -> CalcProblem:
        def _build(s: int) -> tuple[CalcProblem, tuple[Any, ...]]:
            import sympy as sp

            rng = random.Random(s)
            variant = ((level.level_no - 265) % 9 + rng.randint(0, 3)) % 4

            if variant == 0:
                # Binomial B(n, p) -> E(X^2) = np(1-p) + (np)^2
                den = rng.randint(2, 8)
                num = rng.randint(1, den - 1)
                p = sp.Rational(num, den)
                n = rng.randint(2, 16)
                ex = n * p
                dx = n * p * (1 - p)
                ans = dx + ex**2
                prompt_latex = rf"X \sim B\!\left({n},\, {sp.latex(p)}\right),\; E(X^2)"
                hint_zh = "牢记 E(X^2) = D(X) + [E(X)]^2 = np(1-p) + (np)^2，切勿漏掉 D(X) 或平方。"
                p_code = "up_expect_var_e_x2_err"
                checker = "check_expect_var"
                ctx: dict[str, Any] = {}
            elif variant == 1:
                # Poisson P(lam) -> E(X^2) = lam + lam^2
                lam = sp.Rational(rng.randint(1, 12), rng.choice([1, 2, 3]))
                ans = lam + lam**2
                prompt_latex = rf"X \sim P({sp.latex(lam)}),\; E(X^2)"
                hint_zh = "泊松分布 E(X) = D(X) = lambda，因此 E(X^2) = D(X) + [E(X)]^2 = lambda + lambda^2。"
                p_code = "up_expect_var_e_x2_err"
                checker = "check_expect_var"
                ctx = {}
            elif variant == 2:
                # Variance linear scale: X ~ N(mu, sigma^2), Y = a*X + b -> D(Y) = a^2 * sigma^2
                mu = rng.randint(-6, 6)
                sig2 = rng.randint(1, 8)
                a = rng.choice([i for i in range(-6, 7) if i not in (0, 1, -1)])
                b = rng.choice([i for i in range(-8, 9) if i != 0])
                ans = sp.Integer(a * a * sig2)
                b_str = f"+ {b}" if b > 0 else f"- {-b}"
                prompt_latex = rf"X \sim N({mu}, {sig2}),\; Y = {a}X {b_str},\; D(Y)"
                hint_zh = "方差性质 D(aX + b) = a^2 D(X)，常数项 b 不影响方差且系数 a 必须平方！"
                p_code = "up_var_scale_no_square"
                checker = "check_var_linear_scale"
                ctx = {"a": str(a), "var_x": str(sig2)}
            else:
                # Exponential E(lam) -> E(X^2) = 2 / lam^2
                lam = rng.randint(1, 12)
                ans = sp.Rational(2, lam * lam)
                prompt_latex = rf"X \sim E({lam}),\; E(X^2)"
                hint_zh = "参数为 lambda 的指数分布 E(X) = 1/lambda, D(X) = 1/lambda^2，故 E(X^2) = 2/lambda^2。"
                p_code = "up_expect_var_e_x2_err"
                checker = "check_expect_var"
                ctx = {}

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D7",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="计算下列随机变量的数字特征：",
                hint_zh=hint_zh,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker=checker,
                subject_id="u_prob",
                primary_misconception_code=p_code,
                problem_context=ctx,
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class Prob2dMarginalIndepGenerator:
    generator_id = "prob_2d_marginal_indep"

    def generate(
        self,
        level: CalcLevelSpec,
        seed: int,
        *,
        ugly_filter: UglyNumberFilter | None = None,
    ) -> CalcProblem:
        def _build(s: int) -> tuple[CalcProblem, tuple[Any, ...]]:
            import sympy as sp

            rng = random.Random(s)
            variant = ((level.level_no - 274) % 9 + rng.randint(0, 3)) % 4
            x = sp.Symbol("x", real=True)

            if variant == 0:
                # Triangular domain 0 < x < y < a, f(x, y) = c * x^m * y^n -> norm constant c
                a = rng.randint(1, 6)
                m = rng.choice([0, 1, 2])
                n = rng.choice([0, 1, 2])
                # \int_0^a \int_x^a x^m y^n dy dx
                x_s, y_s = sp.symbols("x y", real=True)
                mass = sp.integrate(sp.integrate(x_s**m * y_s**n, (y_s, x_s, a)), (x_s, 0, a))
                ans = sp.Rational(1, 1) / mass
                kern = sp.latex(x_s**m * y_s**n) if (m or n) else ""
                c_kern = f"c {kern}" if kern else "c"
                prompt_latex = rf"f(x,y) = {c_kern}\; (0 < x < y < {a}),\; \text{{归一化常数 }}c"
                hint_zh = "利用全概率归一化 int_0^a dx int_x^a f(x,y) dy = 1，切勿将积分限误作矩形域。"
                in_kind = "number"
                fmt_hint = "请输入最简分数或整数"
                p_code = "up_joint_pdf_region_lim"
                checker = "check_joint_pdf"
            elif variant == 1:
                # Triangular marginal f_X(x) for 0 < x < y < a with f(x,y) = c * y^m
                a = rng.randint(2, 7)
                m = rng.choice([0, 1, 2])
                x_s, y_s = sp.symbols("x y", real=True)
                mass = sp.integrate(sp.integrate(y_s**m, (y_s, x_s, a)), (x_s, 0, a))
                c_val = sp.Rational(1, 1) / mass
                ans = sp.simplify(sp.integrate(c_val * y_s**m, (y_s, x, a)))
                f_tex = sp.latex(c_val * y_s**m)
                prompt_latex = rf"f(x,y) = {f_tex}\; (0 < x < y < {a}),\; f_X(x)\; (0<x<{a})"
                hint_zh = "求 f_X(x) 需固定 x 对 y 在 [x, a] 上积分，注意下限是 x 而非 0！"
                in_kind = "expr"
                fmt_hint = "请输入关于 x 的表达式"
                p_code = "up_marginal_int_var_swap"
                checker = "check_marginal_pdf"
            elif variant == 2:
                # Rectangular domain [0, a] x [0, b], f(x, y) = c*(x + k*y) -> norm const c
                a = rng.randint(1, 4)
                b = rng.randint(1, 4)
                k = rng.randint(1, 4)
                x_s, y_s = sp.symbols("x y", real=True)
                mass = sp.integrate(sp.integrate(x_s + k * y_s, (y_s, 0, b)), (x_s, 0, a))
                ans = sp.Rational(1, 1) / mass
                prompt_latex = rf"f(x,y) = c({sp.latex(x_s + k * y_s)})\; (0\le x\le {a},\; 0\le y\le {b}),\; c"
                hint_zh = "在矩形区域 [0, a] x [0, b] 上求二重积分令其等于 1，解出 c。"
                in_kind = "number"
                fmt_hint = "请输入最简分数或整数"
                p_code = "up_pmf_pdf_norm_const"
                checker = "check_norm_constant"
            else:
                # Cov(aX + bY, cX + dY) for independent X, Y with known D(X), D(Y)
                dx = rng.randint(1, 5)
                dy = rng.randint(1, 5)
                a = rng.choice([-3, -2, -1, 1, 2, 3])
                b = rng.choice([-3, -2, -1, 1, 2, 3])
                c = rng.choice([-3, -2, -1, 1, 2, 3])
                d = rng.choice([-3, -2, -1, 1, 2, 3])
                ans = sp.Integer(a * c * dx + b * d * dy)
                prompt_latex = rf"X,Y\text{{ 独立 }},\; D(X)={dx}, D(Y)={dy},\; \mathrm{{Cov}}({a}X{'+' if b>0 else ''}{b}Y,\, {c}X{'+' if d>0 else ''}{d}Y)"
                hint_zh = "独立随机变量 Cov(X,Y)=0，利用双线性性展开为 ac D(X) + bd D(Y)。"
                in_kind = "number"
                fmt_hint = "请输入整数"
                p_code = "up_var_sum_drop_cov"
                checker = "check_var_sum_cov"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D7",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="计算二维随机变量的归一化常数、边缘密度或协方差：",
                hint_zh=hint_zh,
                input_kind=in_kind,  # type: ignore[arg-type]
                expected_format_hint_zh=fmt_hint,
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker=checker,
                subject_id="u_prob",
                primary_misconception_code=p_code,
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class ProbMleMomEstGenerator:
    generator_id = "prob_mle_mom_est"

    def generate(
        self,
        level: CalcLevelSpec,
        seed: int,
        *,
        ugly_filter: UglyNumberFilter | None = None,
    ) -> CalcProblem:
        def _build(s: int) -> tuple[CalcProblem, tuple[Any, ...]]:
            import sympy as sp

            rng = random.Random(s)
            variant = ((level.level_no - 283) % 9 + rng.randint(0, 1)) % 4

            if variant == 0:
                # Exponential E(lam) MLE given n and sample sum S = sum X_i -> hat_lam = n / S
                n = rng.randint(5, 25)
                S = rng.randint(2, 20)
                ans = sp.Rational(n, S)
                prompt_latex = rf"X_i \stackrel{{iid}}{{\sim}} E(\lambda),\; n={n},\; \sum_{{i=1}}^{{n}} X_i = {S},\; \hat{{\lambda}}_{{\text{{MLE}}}}"
                hint_zh = "写出对数似然 l(lam) = n ln(lam) - lam sum X_i，对 lam 求导置零解得 n / sum X_i。"
                p_code = "up_mle_log_deriv_miss"
                checker = "check_mle"
            elif variant == 1:
                # Power-law PDF f(x; theta) = theta * x^{theta - 1} (0<x<1), given n and sum ln X_i = -K -> hat_theta_MLE = n / K
                n = rng.randint(4, 20)
                K = rng.randint(2, 15)
                ans = sp.Rational(n, K)
                prompt_latex = rf"f(x;\theta)=\theta x^{{\theta-1}}\; (0<x<1),\; n={n},\; \sum_{{i=1}}^{{n}}\ln X_i = -{K},\; \hat{{\theta}}_{{\text{{MLE}}}}"
                hint_zh = "似然函数取对数得 n ln(theta) + (theta - 1) sum ln X_i，对 theta 求导置零。"
                p_code = "up_mle_log_deriv_miss"
                checker = "check_mle"
            elif variant == 2:
                # Uniform U(0, theta) MOM given sample mean x_bar = p / q -> hat_theta_MOM = 2 * x_bar
                q = rng.randint(2, 9)
                p = rng.randint(1, 15)
                x_bar = sp.Rational(p, q)
                ans = 2 * x_bar
                prompt_latex = rf"X_i \stackrel{{iid}}{{\sim}} U(0, \theta),\; \bar{{X}} = {sp.latex(x_bar)},\; \hat{{\theta}}_{{\text{{MOM}}}}"
                hint_zh = "一阶矩方程 E(X) = theta / 2 = X_bar，因此矩估计量 hat_theta = 2 * X_bar。"
                p_code = "up_mom_sample_moment_err"
                checker = "check_mom_estimator"
            else:
                # Power-law PDF f(x; theta) = theta * x^{theta - 1} MOM given x_bar = p / q (p < q) -> theta = x_bar / (1 - x_bar)
                q = rng.randint(3, 12)
                p = rng.randint(1, q - 1)
                x_bar = sp.Rational(p, q)
                ans = sp.Rational(p, q - p)
                prompt_latex = rf"f(x;\theta)=\theta x^{{\theta-1}}\; (0<x<1),\; \bar{{X}} = {sp.latex(x_bar)},\; \hat{{\theta}}_{{\text{{MOM}}}}"
                hint_zh = "先算 E(X) = int_0^1 theta x^theta dx = theta / (theta + 1)，令其等于样本均值解出 theta。"
                p_code = "up_mom_sample_moment_err"
                checker = "check_mom_estimator"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D7",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="求参数的极大似然估计或矩估计值：",
                hint_zh=hint_zh,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker=checker,
                subject_id="u_prob",
                primary_misconception_code=p_code,
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class ProbSamplingChiTFGenerator:
    generator_id = "prob_sampling_chi_t_f"

    def generate(
        self,
        level: CalcLevelSpec,
        seed: int,
        *,
        ugly_filter: UglyNumberFilter | None = None,
    ) -> CalcProblem:
        def _build(s: int) -> tuple[CalcProblem, tuple[Any, ...]]:
            import sympy as sp

            rng = random.Random(s)
            variant = ((level.level_no - 292) % 9 + rng.randint(0, 1)) % 4

            if variant == 0:
                # Non-standard normal quadratic sum c * sum_{i=1}^n (X_i - mu)^2 ~ chi2(n) -> c = 1 / sigma^2
                n = rng.randint(4, 16)
                mu = rng.randint(-4, 4)
                sig2 = rng.randint(2, 9)
                ans = sp.Rational(1, sig2)
                mu_s = f"- {mu}" if mu > 0 else (f"+ {-mu}" if mu < 0 else "")
                prompt_latex = rf"X_i \stackrel{{iid}}{{\sim}} N({mu}, {sig2}),\; c\sum_{{i=1}}^{{{n}}}(X_i {mu_s})^2 \sim \chi^2({n}),\; c"
                hint_zh = "先将 (X_i - mu) 除以标准差 sigma 化为标准正态平方和，即除方差 sigma^2。"
            elif variant == 1:
                # Sample variance chi2 scaling: c * S^2 ~ chi2(n - 1) -> c = (n - 1) / sigma^2
                n = rng.randint(5, 20)
                sig2 = rng.randint(2, 8)
                mu = rng.randint(-3, 3)
                ans = sp.Rational(n - 1, sig2)
                prompt_latex = rf"X_i \stackrel{{iid}}{{\sim}} N({mu}, {sig2})\; (n={n}),\; c S^2 \sim \chi^2({n-1}),\; c"
                hint_zh = "牢记抽样分布核心定理：(n-1)S^2 / sigma^2 ~ chi^2(n-1)，切勿把自由度 n-1 误写为 n。"
            elif variant == 2:
                # F-distribution scaling: c * (sum_{i=1}^m X_i^2) / (sum_{j=1}^n Y_j^2) ~ F(m, n)
                m = rng.randint(2, 8)
                n = rng.randint(3, 9)
                s1_sq = rng.randint(2, 6)
                s2_sq = rng.randint(2, 6)
                ans = sp.Rational(n * s2_sq, m * s1_sq)
                prompt_latex = rf"X_i\sim N(0,{s1_sq})\; (i\le {m}),\; Y_j\sim N(0,{s2_sq})\; (j\le {n})\text{{ 独立}},\; c\frac{{\sum X_i^2}}{{\sum Y_j^2}}\sim F({m},{n}),\; c"
                hint_zh = "F(m,n) 定义为 (chi^2(m)/m) / (chi^2(n)/n)，先各自除方差再各自除自由度。"
            else:
                # Chi2 moments: Y ~ chi2(n) -> D(a Y + b) = 2 * a^2 * n
                n = rng.randint(3, 15)
                a = rng.choice([-3, -2, 1, 2, 3])
                b = rng.randint(-5, 5)
                ans = sp.Integer(2 * a * a * n)
                b_s = f"+ {b}" if b > 0 else (f"- {-b}" if b < 0 else "")
                prompt_latex = rf"Y \sim \chi^2({n}),\; D({a if abs(a) != 1 else ('-' if a == -1 else '')}Y {b_s})"
                hint_zh = "卡方分布 chi^2(n) 满足 E(Y) = n, D(Y) = 2n，再套用 D(aY+b) = a^2 D(Y)。"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D7",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="根据三大抽样分布构造与性质求常数系数或方差：",
                hint_zh=hint_zh,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_sampling_dist",
                subject_id="u_prob",
                primary_misconception_code="up_chi2_t_f_dof_err",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


D7_GENERATORS = (
    ProbCommonMomentsGenerator(),
    Prob2dMarginalIndepGenerator(),
    ProbMleMomEstGenerator(),
    ProbSamplingChiTFGenerator(),
)
