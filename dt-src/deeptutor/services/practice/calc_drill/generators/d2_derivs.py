"""Domain D2 generators: Derivatives & Differentials (levels 65-104, 5 generators)."""

from __future__ import annotations

import random
from typing import Any

from deeptutor.services.practice.math_verifier import _MUL_TERM_CAP

from ..base import CalcLevelSpec, CalcProblem
from ..ugly_filter import UglyNumberFilter, generate_with_filter


class DerivImplicitGenerator:
    generator_id = "deriv_implicit"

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
            variant = ((level.level_no - 65) % 8 + rng.randint(0, 1)) % 4
            x, y = sp.symbols("x y", real=True)
            a = rng.randint(1, 5)
            b = rng.choice([i for i in range(-5, 6) if i != 0])
            c = rng.randint(1, 5)
            x0 = rng.choice([i for i in range(-3, 4) if i != 0])

            if variant == 0:
                y0 = rng.choice([i for i in range(-3, 4) if i != 0])
                F = a * x**2 + b * x * y + c * y**2
                Fy_val = sp.diff(F, y).subs({x: x0, y: y0})
                if Fy_val == 0:
                    c += 1
                    F = a * x**2 + b * x * y + c * y**2
                    Fy_val = sp.diff(F, y).subs({x: x0, y: y0})
                rhs = int(F.subs({x: x0, y: y0}))
                ans = sp.Rational(-int(sp.diff(F, x).subs({x: x0, y: y0})), int(Fy_val))
                prompt_latex = (
                    rf"{sp.latex(F)} = {rhs},\; \left.\frac{{dy}}{{dx}}\right|_{{({x0},{y0})}}"
                )
                hint_zh = "把 y 看成 x 的函数，对方程两边求导，最后再代入点的坐标。"
                hint_en = "Differentiate both sides with respect to x, treating y as a function of x. Substitute the point last."
            elif variant == 1:
                y0 = 0
                d = rng.choice([i for i in range(-5, 6) if i != 0])
                F = a * sp.exp(y) + b * x * y + d * x
                Fy_val = sp.diff(F, y).subs({x: x0, y: y0})
                if Fy_val == 0:
                    a += 1
                    F = a * sp.exp(y) + b * x * y + d * x
                    Fy_val = sp.diff(F, y).subs({x: x0, y: y0})
                rhs = sp.simplify(F.subs({x: x0, y: y0}))
                ans = sp.simplify(-sp.diff(F, x).subs({x: x0, y: y0}) / Fy_val)
                prompt_latex = rf"{sp.latex(F)} = {sp.latex(rhs)},\; \left.\frac{{dy}}{{dx}}\right|_{{({x0},0)}}"
                hint_zh = "指数项要用链式法则，乘积项要对两个因子分别求导。"
                hint_en = "Apply the chain rule to the exponential and the product rule to the term containing xy."
            elif variant == 2:
                y0 = 0
                d = rng.choice([i for i in range(-5, 6) if i != 0])
                F = sp.sin(a * y) + b * x * y + d * x
                Fy_val = sp.diff(F, y).subs({x: x0, y: y0})
                if Fy_val == 0:
                    a += 2
                    F = sp.sin(a * y) + b * x * y + d * x
                    Fy_val = sp.diff(F, y).subs({x: x0, y: y0})
                rhs = sp.simplify(F.subs({x: x0, y: y0}))
                ans = sp.simplify(-sp.diff(F, x).subs({x: x0, y: y0}) / Fy_val)
                prompt_latex = rf"{sp.latex(F)} = {sp.latex(rhs)},\; \left.\frac{{dy}}{{dx}}\right|_{{({x0},0)}}"
                hint_zh = "先对正弦项和乘积项求导，再代入指定点的坐标。"
                hint_en = "Differentiate the sine and product terms before substituting the point."
            else:
                y0 = 0
                d = rng.choice([i for i in range(-5, 6) if i != 0])
                F = sp.log(1 + a * y) + b * x**2 + c * x * y + d * x
                Fy_val = sp.diff(F, y).subs({x: x0, y: y0})
                if Fy_val == 0:
                    a += 2
                    F = sp.log(1 + a * y) + b * x**2 + c * x * y + d * x
                    Fy_val = sp.diff(F, y).subs({x: x0, y: y0})
                rhs = sp.simplify(F.subs({x: x0, y: y0}))
                ans = sp.simplify(-sp.diff(F, x).subs({x: x0, y: y0}) / Fy_val)
                prompt_latex = rf"{sp.latex(F)} = {sp.latex(rhs)},\; \left.\frac{{dy}}{{dx}}\right|_{{({x0},0)}}"
                hint_zh = "对数的真数里含有 y，求导时记得保留内层导数。"
                hint_en = "The argument of the logarithm depends on y. Keep its derivative when differentiating implicitly."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D2",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="求隐函数在指定点处的导数值：",
                prompt_en="Find the derivative of the implicit function at the indicated point.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
                expected_format_hint_en="Enter an integer or a reduced fraction.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_implicit_diff",
                subject_id="u_calc",
                primary_misconception_code="uc_implicit_y_prime_miss",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class DerivParametric2ndGenerator:
    generator_id = "deriv_parametric_2nd"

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
            variant = ((level.level_no - 73) % 8 + rng.randint(0, 1)) % 4
            t = sp.Symbol("t", real=True)
            a = rng.randint(1, 5)
            b = rng.randint(1, 5)
            c = rng.choice([i for i in range(-4, 5) if i != 0])

            if variant == 0:
                x_t = a * t**2 + b * t
                y_t = c * t**3 + a * t
                t0 = rng.randint(1, 3)
                d1 = sp.diff(y_t, t) / sp.diff(x_t, t)
                d2 = sp.simplify((sp.diff(d1, t) / sp.diff(x_t, t)).subs(t, t0))
                ans = d2
                prompt_latex = rf"x = {sp.latex(x_t)},\; y = {sp.latex(y_t)},\; \left.\frac{{d^2y}}{{dx^2}}\right|_{{t={t0}}}"
                hint_zh = "把一阶斜率当成一个新函数，想想对 x 求导如何换成对参数求导。"
                hint_en = "For the second derivative, apply the derivative with respect to x to the first slope."
                in_kind = "number"
                fmt_hint = "请输入最简分数或整数"
                fmt_hint_en = "Enter an integer or a reduced fraction."
            elif variant == 1:
                x_t = a * sp.exp(t)
                y_t = b * sp.exp(2 * t) + c * t
                t0 = 0
                d1 = sp.diff(y_t, t) / sp.diff(x_t, t)
                ans = sp.simplify((sp.diff(d1, t) / sp.diff(x_t, t)).subs(t, t0))
                prompt_latex = rf"x = {sp.latex(x_t)},\; y = {sp.latex(y_t)},\; \left.\frac{{d^2y}}{{dx^2}}\right|_{{t=0}}"
                hint_zh = "先写出两个参数导数的比值，再对这个比值求导并换回对 x 的导数。"
                hint_en = "Write the first slope as a ratio of derivatives. Differentiate that ratio with respect to the parameter, then divide by the rate of change of x."
                in_kind = "number"
                fmt_hint = "请输入最简分数或整数"
                fmt_hint_en = "Enter an integer or a reduced fraction."
            elif variant == 2:
                x_t = a * sp.cos(t)
                y_t = b * sp.sin(t)
                t0 = rng.choice([sp.pi / 4, sp.pi / 3, sp.pi / 6])
                d1 = sp.diff(y_t, t) / sp.diff(x_t, t)
                ans = sp.simplify((sp.diff(d1, t) / sp.diff(x_t, t)).subs(t, t0))
                prompt_latex = rf"x = {sp.latex(x_t)},\; y = {sp.latex(y_t)},\; \left.\frac{{d^2y}}{{dx^2}}\right|_{{t={sp.latex(t0)}}}"
                hint_zh = "用正弦和余弦化简斜率，第二次求导时再做一次变量转换。"
                hint_en = "Simplify the first slope using sine and cosine. Remember to convert the second differentiation back to x."
                in_kind = "expr"
                fmt_hint = "请输入精确数值或根式表达式"
                fmt_hint_en = "Enter an exact value, using radicals if needed."
            else:
                k = rng.randint(1, 4)
                x_t = a * t + k
                y_t = b * t**3 + c * t**2
                d1 = sp.diff(y_t, t) / sp.diff(x_t, t)
                ans = sp.simplify(sp.diff(d1, t) / sp.diff(x_t, t))
                prompt_latex = (
                    rf"x = {sp.latex(x_t)},\; y = {sp.latex(y_t)},\; \frac{{d^2y}}{{dx^2}}"
                )
                hint_zh = "先看参数每变化一个单位，x 会怎样变化，再对斜率求导。"
                hint_en = (
                    "Check how the parameter changes x before differentiating the slope again."
                )
                in_kind = "expr"
                fmt_hint = "请输入关于参数 t 的表达式"
                fmt_hint_en = "Write your answer in terms of t."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D2",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="求下列参数方程的二阶导数：",
                prompt_en="Find the second derivative with respect to x.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind=in_kind,  # type: ignore[arg-type]
                expected_format_hint_zh=fmt_hint,
                expected_format_hint_en=fmt_hint_en,
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_param_deriv",
                subject_id="u_calc",
                primary_misconception_code="uc_param_d2y_dx2_omit_dt",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class DerivLogPowerGenerator:
    generator_id = "deriv_log_power"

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
            variant = ((level.level_no - 81) % 8 + rng.randint(0, 2)) % 3
            x = sp.Symbol("x", positive=True)
            a = rng.randint(1, 8)
            b = rng.randint(1, 8)
            c = rng.randint(1, 7)

            if variant == 0:
                expr = x ** (a * x + b)
                ans = sp.diff(expr, x).subs(x, 1)
                # Drop the factor (a*x + b) on the derivative of log(x).
                distractor = sp.Integer(1)
                code = "coefficient_dropped"
                prompt_latex = rf"f(x) = x^{{{a if a != 1 else ''}x + {b}}},\; f'(1)"
                hint_zh = "取对数后指数会变成乘积中的一个因子，先求导再代点。"
                hint_en = "Take logarithms to turn the variable exponent into a product. Substitute the point after differentiating."
                in_kind = "number"
                fmt_hint = "请输入整数或最简分数"
                fmt_hint_en = "Enter an integer or a reduced fraction."
            elif variant == 1:
                k = rng.randint(2, 9)
                expr = (x / sp.Integer(k)) ** (a * x + b)
                ans = sp.diff(expr, x).subs(x, k)
                distractor = k * ans  # Omit d(x/k)/dx.
                code = "chain_rule_missing_inner"
                prompt_latex = rf"f(x) = \left(\frac{{x}}{{{k}}}\right)^{{{a if a != 1 else ''}x + {b}}},\; f'({k})"
                hint_zh = "先对两边取对数并求导，留意代点后哪个对数项会变成零。"
                hint_en = "Use logarithmic differentiation and check which logarithm vanishes at the given point."
                in_kind = "number"
                fmt_hint = "请输入最简分数或整数"
                fmt_hint_en = "Enter an integer or a reduced fraction."
            else:
                p = rng.randint(1, 4)
                q = rng.randint(1, 4)
                r = rng.randint(1, 4)
                d = rng.randint(2, 5)
                # The parser bounds work before cancelling denominator factors.
                # A small derivative can still come from a 5*5*5 term quotient.
                # Equal numerator bases merge first, giving at most 9*5 terms.
                for _ in range(p + q - 2):
                    if a == b or (p + 1) * (q + 1) * (r + 1) <= _MUL_TERM_CAP:
                        break
                    if p > q:
                        p -= 1
                    else:
                        q -= 1
                expr_p = ((x + a) ** p * (x + b) ** q) / ((x + c) ** r)
                ans = sp.diff(expr_p, x).subs(x, d)
                # Adding instead of subtracting the denominator's log derivative
                # always changes the result since f(d), r and d+c are positive.
                distractor = ans + 2 * r * expr_p.subs(x, d) / (d + c)
                code = "sign_inversion"
                prompt_latex = (
                    rf"f(x) = \frac{{(x+{a})^{{{p}}}(x+{b})^{{{q}}}}}{{(x+{c})^{{{r}}}}},\; f'({d})"
                )
                hint_zh = "先把乘积和商的对数拆成和与差，再求导。"
                hint_en = "Expand the logarithm of the product and quotient before differentiating."
                in_kind = "number"
                fmt_hint = "请输入最简分数或整数"
                fmt_hint_en = "Enter an integer or a reduced fraction."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D2",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="利用对数求导法计算下列导数值：",
                prompt_en="Use logarithmic differentiation to evaluate the derivative.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind=in_kind,  # type: ignore[arg-type]
                expected_format_hint_zh=fmt_hint,
                expected_format_hint_en=fmt_hint_en,
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_chain_rule",
                subject_id="u_calc",
                primary_misconception_code="chain_rule_missing_inner",
                distractor_misconceptions={sp.latex(distractor): code},
            )
            return prob, (ans, distractor)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class DerivLeibnizNthGenerator:
    generator_id = "deriv_leibniz_nth"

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
            variant = ((level.level_no - 89) % 8 + rng.randint(0, 1)) % 3
            x = sp.Symbol("x", real=True)
            a = rng.choice([i for i in range(-4, 5) if i != 0])
            b = rng.choice([i for i in range(-5, 6) if i != 0])
            c = rng.choice([i for i in range(-5, 6) if i != 0])
            k = rng.choice([-3, -2, -1, 1, 2, 3])

            if variant == 0:
                n = rng.randint(4, 8)
                poly = a * x**2 + b * x + c
                expr = poly * sp.exp(k * x)
                deriv_n = sp.diff(expr, x, n)
                ans = sp.simplify(deriv_n.subs(x, 0))
                prompt_latex = rf"f(x) = ({sp.latex(poly)})e^{{{k if abs(k) != 1 else ('-' if k == -1 else '')}x}},\; f^{{({n})}}(0)"
                hint_zh = "多项式的求导次数超过它的次数后，莱布尼茨求和式中哪些项还会保留？"
                hint_en = "In the Leibniz sum, terms vanish once the order of differentiation exceeds the polynomial degree."
                in_kind = "number"
                fmt_hint = "请输入整数"
                fmt_hint_en = "Enter an integer."
            elif variant == 1:
                n = rng.randint(4, 7)
                poly = a * x**2 + b * x + c
                expr = poly * sp.sin(k * x)
                ans = sp.simplify(sp.diff(expr, x, n).subs(x, 0))
                prompt_latex = rf"f(x) = ({sp.latex(poly)})\sin({k}x),\; f^{{({n})}}(0)"
                hint_zh = "先找出多项式还有哪些非零导数，再利用正弦求导的周期。"
                hint_en = "Check which derivatives of the polynomial survive and use the cycle of sine derivatives at zero."
                in_kind = "number"
                fmt_hint = "请输入整数"
                fmt_hint_en = "Enter an integer."
            else:
                n = rng.randint(3, 6)
                poly = a * x + b
                expr = poly * sp.exp(k * x)
                ans = sp.factor(sp.diff(expr, x, n))
                prompt_latex = rf"f(x) = ({sp.latex(poly)})e^{{{k if abs(k) != 1 else ('-' if k == -1 else '')}x}},\; f^{{({n})}}(x)"
                hint_zh = "其中一个因子是一次式，找找莱布尼茨求和式里还能留下的两项。"
                hint_en = "Only two terms in the Leibniz sum survive when one factor is linear."
                in_kind = "expr"
                fmt_hint = "请输入关于 x 的表达式"
                fmt_hint_en = "Write your answer in terms of x."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D2",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="运用莱布尼茨高阶导数公式计算：",
                prompt_en="Apply the Leibniz rule to find the indicated derivative.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind=in_kind,  # type: ignore[arg-type]
                expected_format_hint_zh=fmt_hint,
                expected_format_hint_en=fmt_hint_en,
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_leibniz_deriv",
                subject_id="u_calc",
                primary_misconception_code="uc_leibniz_binom_miss",
            )
            # Multiplying a factored polynomial back out during answer entry
            # can expose coefficients larger than the printed factors.
            return prob, (ans, sp.expand(ans))

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class DerivPiecewiseDefGenerator:
    generator_id = "deriv_piecewise_def"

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
            variant = ((level.level_no - 97) % 8 + rng.randint(0, 1)) % 3
            a = rng.randint(1, 6)
            b = rng.randint(1, 6)
            c = rng.randint(1, 5)

            if variant == 0:
                k = rng.choice([i for i in range(-6, 7) if i != 0])
                x0 = rng.randint(0, 5)
                ans = sp.Rational((a + b) * k, c)
                prompt_latex = rf"f'({x0}) = {k},\; \lim_{{h \to 0}} \frac{{f({x0} + {a if a != 1 else ''}h) - f({x0} - {b if b != 1 else ''}h)}}{{{c if c != 1 else ''}h}}"
                hint_zh = "在共同的基点处拆开差商，注意两个自变量增量各自的倍数。"
                hint_en = "Split the difference quotient around the common base point. Track the scale of each increment."
            elif variant == 1:
                x0 = rng.randint(1, 5)
                # f(x) = |x - x0| * (a*x + b) -> f'_+(x0) = a*x0 + b
                ans = sp.Integer(a * x0 + b)
                prompt_latex = rf"f(x) = |x - {x0}|({a if a != 1 else ''}x + {b}),\; f'_+({x0})"
                hint_zh = "先看从右侧接近时绝对值里面的符号，再写差商。"
                hint_en = (
                    "Use the branch on the right of the point when simplifying the absolute value."
                )
            else:
                # Continuity + differentiability at x=0:
                # f(x) = a*x^2 + k*x + c (x>=0), c*cos(b*x) + d*x (x<0); match f'_+(0)=f'_-(0) -> k = d
                d_val = rng.choice([i for i in range(-7, 8) if i != 0])
                ans = sp.Integer(d_val)
                prompt_latex = rf"f(x)=\begin{{cases}}{a}x^2+kx+{c},&x\ge 0\\{c}\cos({b}x){'+' if d_val > 0 else '-'}{abs(d_val)}x,&x<0\end{{cases}},\quad \exists f^\prime(0),\quad k=?"
                hint_zh = "先检查分段点处是否连续，再分别计算左右导数并比较。"
                hint_en = (
                    "Check continuity at the join, then compare the left and right derivatives."
                )

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D2",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="根据导数定义与分段可导条件求解：",
                prompt_en="Use the definition of the derivative to find the requested value.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
                expected_format_hint_en="Enter an integer or a reduced fraction.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_limit_exact",
                subject_id="u_calc",
                primary_misconception_code="uc_deriv_def_h_scale_err",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


D2_GENERATORS = (
    DerivImplicitGenerator(),
    DerivParametric2ndGenerator(),
    DerivLogPowerGenerator(),
    DerivLeibnizNthGenerator(),
    DerivPiecewiseDefGenerator(),
)
