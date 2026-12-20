"""Domain D4 generators: Definite & Improper Integrals (levels 153-192, 5 generators)."""

from __future__ import annotations

import math
import random
from typing import Any

from ..base import CalcLevelSpec, CalcProblem
from ..ugly_filter import UglyNumberFilter, generate_with_filter


class DefSymmetryPeriodicGenerator:
    generator_id = "def_symmetry_periodic"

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
            variant = ((level.level_no - 153) % 8 + rng.randint(0, 1)) % 4
            x = sp.Symbol("x", real=True)
            a = rng.randint(1, 5)
            b = rng.choice([i for i in range(-6, 7) if i != 0])
            c = rng.randint(1, 6)

            if variant == 0:
                d = rng.randint(1, 5)
                integrand = b * x**3 + c * x**2 + d * sp.sin(x)
                ans = sp.Rational(2 * c * a**3, 3)
                prompt_latex = rf"\int_{{-{a}}}^{{{a}}} \left({sp.latex(integrand)}\right) dx"
                hint_zh = "把互为相反数的两个输入配对，先分出奇函数部分。"
                hint_en = (
                    "Pair opposite inputs. Separate the odd part before integrating the even part."
                )
            elif variant == 1:
                d = rng.randint(1, 5)
                integrand = b * x * sp.cos(c * x) + d * sp.sqrt(a**2 - x**2)
                ans = sp.Rational(d * a**2, 2) * sp.pi
                prompt_latex = rf"\int_{{-{a}}}^{{{a}}} \left({sp.latex(integrand)}\right) dx"
                hint_zh = "先判断哪一项是奇函数，再看带根号的那一项对应什么图形的面积。"
                hint_en = "Check which term is odd. Interpret the square root geometrically on the remaining interval."
            elif variant == 2:
                k = rng.randint(1, 4)
                m = rng.choice([2, 4])
                ans = sp.Rational(c * a ** (m + 1), m + 1)
                prompt_latex = rf"\int_{{-{a}}}^{{{a}}} \frac{{{c if c != 1 else ''}x^{{{m}}}}}{{1 + e^{{{k if k != 1 else ''}x}}}} \, dx"
                hint_zh = "把互为相反数的输入代入被积函数并相加，看看两个指数分母怎样配合。"
                hint_en = "Add the integrand at opposite inputs. Notice how the two exponential denominators interact."
            else:
                d = rng.randint(1, 5)
                ans = sp.Rational(2 * c, d) * sp.atan(sp.Rational(a, d))
                prompt_latex = rf"\int_{{-{a}}}^{{{a}}} \frac{{{b if b != 1 else ''}x^3 + {c}}}{{x^2 + {d**2}}} \, dx"
                hint_zh = "先拆出分子中的奇次项，剩下的偶函数只需考虑一半区间。"
                hint_en = "Separate the odd numerator term first, then integrate the even part on half of the interval."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D4",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="利用对称性或奇偶拆分求定积分：",
                prompt_en="Use symmetry or split the integrand into odd and even parts.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="expr",
                expected_format_hint_zh="请输入精确数值或含 pi/arctan 的表达式",
                expected_format_hint_en="Give an exact value, using pi or arctan if needed.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_defint_symmetry",
                subject_id="u_calc",
                primary_misconception_code="uc_defint_sym_wallis_err",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class DefKingWallisGenerator:
    generator_id = "def_king_wallis"

    @staticmethod
    def _wallis_single(n: int, sp: Any) -> Any:
        if n == 0:
            return sp.pi / 2
        if n == 1:
            return sp.Integer(1)
        num = 1
        den = 1
        k = n
        while k >= 2:
            num *= k - 1
            den *= k
            k -= 2
        res = sp.Rational(num, den)
        if n % 2 == 0:
            res = res * (sp.pi / 2)
        return res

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
            variant = ((level.level_no - 161) % 8 + rng.randint(0, 1)) % 4
            k = rng.randint(1, 6)

            if variant == 0:
                n = rng.randint(3, 8)
                use_sin = rng.randint(0, 1) == 0
                fn_tex = rf"\sin^{{{n}}} x" if use_sin else rf"\cos^{{{n}}} x"
                ans = k * self._wallis_single(n, sp)
                k_tex = "" if k == 1 else f"{k}"
                prompt_latex = rf"\int_{{0}}^{{\frac{{\pi}}{{2}}}} {k_tex}{fn_tex} \, dx"
                hint_zh = "按华里士递推式每次把幂次降低 2，最后一步取决于原来的幂次是奇是偶。"
                hint_en = "Use the Wallis recurrence. The final factor depends on the parity of the exponent."
            elif variant == 1:
                m = rng.randint(2, 5)
                n = rng.randint(2, 5)
                # Beta( (m+1)/2, (n+1)/2 ) / 2
                ans = k * sp.Rational(1, 2) * sp.gamma(sp.Rational(m + 1, 2)) * sp.gamma(sp.Rational(n + 1, 2)) / sp.gamma(sp.Rational(m + n + 2, 2))
                ans = sp.simplify(ans)
                k_tex = "" if k == 1 else f"{k}"
                prompt_latex = rf"\int_{{0}}^{{\frac{{\pi}}{{2}}}} {k_tex}\sin^{{{m}}} x \cos^{{{n}}} x \, dx"
                hint_zh = "先比较正弦和余弦的幂次，再选择换元或降幂。"
                hint_en = "Compare the exponents of sine and cosine before choosing a substitution or a reduction formula."
            elif variant == 2:
                m = rng.randint(2, 7)
                ans = sp.Rational(k, 4) * sp.pi
                k_tex = "" if k == 1 else f"{k}"
                prompt_latex = rf"\int_{{0}}^{{\frac{{\pi}}{{2}}}} \frac{{{k_tex}\sin^{{{m}}} x}}{{\sin^{{{m}}} x + \cos^{{{m}}} x}} \, dx"
                hint_zh = "将积分区间关于中点翻转，再把变换前后的两个积分相加。"
                hint_en = "Reflect the interval about its midpoint and add the two representations of the integral."
            else:
                b = rng.randint(1, 4)
                # \int_0^\pi k x \sin x / (b^2 + \cos^2 x) dx = k \pi \int_0^{\pi/2} \sin x / (b^2 + \cos^2 x) dx
                # = k \pi / b * atan(1/b)
                ans = sp.Rational(k, b) * sp.pi * sp.atan(sp.Rational(1, b))
                k_tex = "" if k == 1 else f"{k}"
                prompt_latex = rf"\int_{{0}}^{{\pi}} \frac{{{k_tex}x \sin x}}{{{b**2} + \cos^2 x}} \, dx"
                hint_zh = "先把积分区间翻转，化简一次因子，再尝试用余弦换元。"
                hint_en = "Reflect the interval to simplify the linear factor first, then try substituting the cosine."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D4",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="运用区间再现（King公式）或 Wallis 公式求定积分：",
                prompt_en="Use reflection about the midpoint or the Wallis formula.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="expr",
                expected_format_hint_zh="请输入最简分数或含 pi/arctan 的精确值",
                expected_format_hint_en="Use a reduced fraction or an exact expression with pi or arctan.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_defint_symmetry",
                subject_id="u_calc",
                primary_misconception_code="uc_defint_sym_wallis_err",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class DefVarLimitDerivGenerator:
    generator_id = "def_var_limit_deriv"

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
            variant = ((level.level_no - 169) % 8 + rng.randint(0, 1)) % 3
            x, t = sp.symbols("x t", real=True)
            a = rng.randint(1, 5)
            b = rng.randint(1, 5)
            c = rng.randint(1, 5)

            if variant == 0:
                x0 = rng.randint(1, 3)
                g_x = b * x**2
                h_x = a * x
                f_t = t**2 + c
                deriv = f_t.subs(t, g_x) * sp.diff(g_x, x) - f_t.subs(t, h_x) * sp.diff(h_x, x)
                ans = sp.simplify(deriv.subs(x, x0))
                prompt_latex = rf"F(x) = \int_{{{sp.latex(h_x)}}}^{{{sp.latex(g_x)}}} ({sp.latex(f_t)}) \, dt,\; F'({x0})"
                hint_zh = "上、下限分别求导，注意下限的贡献要带负号。"
                hint_en = "Differentiate both moving endpoints and remember the minus sign for the lower endpoint."
                in_kind = "number"
                fmt_hint = "请输入整数或最简分数"
                fmt_hint_en = "Enter an integer or a reduced fraction."
            elif variant == 1:
                d = rng.randint(1, 4)
                # \lim_{x->0} (\int_0^{a x^2} \sin(b t) dt) / (c x^4) = (a^2 * b) / (2 * c)
                ans = sp.Rational(a * a * b, 2 * c)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\int_{{0}}^{{{a if a != 1 else ''}x^2}} \sin({b if b != 1 else ''}t) \, dt}}{{{c if c != 1 else ''}x^4}}"
                hint_zh = "确认是未定式后再求导，记得给变化的积分上限补上内层导数。"
                hint_en = "Check the indeterminate form, then apply the chain rule at the moving upper endpoint."
                in_kind = "number"
                fmt_hint = "请输入最简分数或整数"
                fmt_hint_en = "Enter an integer or a reduced fraction."
            else:
                x0 = rng.randint(1, 4)
                # d/dx \int_0^x (x - t)(a t + b) dt = \int_0^x (a t + b) dt -> F''(x0) = a x0 + b
                ans = sp.Integer(a * x0 + b)
                prompt_latex = rf"F(x) = \int_{{0}}^{{x}} (x - t)({a if a != 1 else ''}t + {b}) \, dt,\; F''({x0})"
                hint_zh = "先把与积分变量无关的因子提到积分号外，再求导。"
                hint_en = "Separate the factor that depends on x from the integral before differentiating."
                in_kind = "number"
                fmt_hint = "请输入整数"
                fmt_hint_en = "Enter an integer."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D4",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="计算变限积分的导数或极限：",
                prompt_en="Find the indicated derivative or limit of the integral.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind=in_kind,  # type: ignore[arg-type]
                expected_format_hint_zh=fmt_hint,
                expected_format_hint_en=fmt_hint_en,
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_leibniz_integral",
                subject_id="u_calc",
                primary_misconception_code="uc_var_upper_int_chain",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class DefAbsPiecewiseGenerator:
    generator_id = "def_abs_piecewise"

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
            variant = ((level.level_no - 177) % 8 + rng.randint(0, 1)) % 4

            if variant == 0:
                a = rng.randint(1, 4)
                r = rng.randint(1, 4)  # split point r
                c = a * r
                hi = r + rng.randint(1, 4)
                lo = r - rng.randint(1, 4)
                # \int_{lo}^{r} (c - ax) dx + \int_{r}^{hi} (ax - c) dx
                ans = sp.Rational(a * (r - lo) ** 2 + a * (hi - r) ** 2, 2)
                prompt_latex = rf"\int_{{{lo}}}^{{{hi}}} |{a if a != 1 else ''}x - {c}| \, dx"
                hint_zh = "找到绝对值内部的零点，在各段分别判断正负。"
                hint_en = "Split where the expression inside the absolute value vanishes. Check its sign on each interval."
            elif variant == 1:
                k = rng.randint(1, 6)
                m = rng.randint(1, 4)
                ans = sp.Integer(2 * k * m)
                m_tex = "" if m == 1 else f"{m}"
                pi_hi = r"\pi" if k == 1 else rf"{k}\pi"
                prompt_latex = rf"\int_{{0}}^{{{pi_hi}}} {m_tex}|\sin x| \, dx"
                hint_zh = "先找出正弦绝对值的周期，再数清区间里有几个完整周期。"
                hint_en = "Find the period of the absolute value of sine, then count the complete periods in the interval."
            elif variant == 2:
                a = rng.randint(1, 3)
                b = rng.randint(1, 3)
                k = rng.randint(1, 4)
                # \int_{-a}^{b} k |e^x - 1| dx
                part1 = (a - 1 + sp.exp(-a))
                part2 = (sp.exp(b) - 1 - b)
                ans = sp.simplify(k * (part1 + part2))
                k_tex = "" if k == 1 else f"{k}"
                prompt_latex = rf"\int_{{-{a}}}^{{{b}}} {k_tex}|e^x - 1| \, dx"
                hint_zh = "找到指数函数等于 1 的位置，再分别判断两边的符号。"
                hint_en = "Locate the point where the exponential crosses one, then check the sign on each side."
            else:
                a = rng.randint(1, 4)
                r = rng.randint(1, 4)
                c = a * r
                hi = r + rng.randint(1, 4)
                # \int_0^{hi} max(a*x, c) dx = r*c + \int_r^{hi} a*x dx
                ans = sp.Rational(r * c, 1) + sp.Rational(a * (hi**2 - r**2), 2)
                prompt_latex = rf"\int_{{0}}^{{{hi}}} \max({a if a != 1 else ''}x, {c}) \, dx"
                hint_zh = "先找出两个式子相等的位置，再比较两边各是哪一个更大。"
                hint_en = (
                    "Find where the two expressions are equal and compare them on either side."
                )

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D4",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="分段去绝对值（或分段极值）求定积分：",
                prompt_en="Split the interval where the integrand changes form.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="expr",
                expected_format_hint_zh="请输入最简分数、整数或含 e 的精确表达式",
                expected_format_hint_en="Give an exact value, using e if needed.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_riemann_mvt",
                subject_id="u_calc",
                primary_misconception_code="uc_defint_signed_area_mix",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class ImproperConvergeEvalGenerator:
    generator_id = "improper_converge_eval"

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
            variant = ((level.level_no - 185) % 8 + rng.randint(0, 1)) % 5
            k = rng.randint(1, 8)
            a = rng.randint(1, 6)
            b = rng.randint(1, 6)

            if variant == 0:
                ans = sp.Rational(k, a)
                prompt_latex = rf"\int_{{0}}^{{+\infty}} {k if k != 1 else ''}e^{{-{a if a != 1 else ''}x}} \, dx"
                hint_zh = "先把无穷上限换成有限的数，积分完成后再取极限。"
                hint_en = "Replace infinity by a finite upper bound and take the limit only after integrating."
            elif variant == 1:
                p = rng.randint(2, 4)
                ans = sp.Rational(k, (p - 1) * (a + b) ** (p - 1))
                prompt_latex = rf"\int_{{{a}}}^{{+\infty}} \frac{{{k}}}{{(x + {b})^{{{p}}}}} \, dx"
                hint_zh = "先把幂次与反常积分的收敛临界值比较。"
                hint_en = (
                    "Compare the exponent with the convergence threshold for a power integral."
                )
            elif variant == 2:
                ans = sp.Rational(k, 2 * a) * sp.pi
                prompt_latex = rf"\int_{{0}}^{{+\infty}} \frac{{{k}}}{{x^2 + {a**2}}} \, dx"
                hint_zh = "从分母中提出常数，找出反正切函数的导数形式。"
                hint_en = "Factor out the scale in the denominator and look for an inverse tangent."
            elif variant == 3:
                d = rng.randint(1, 4)
                hi = a + d * d
                ans = sp.Integer(2 * k * d)
                prompt_latex = rf"\int_{{{a}}}^{{{hi}}} \frac{{{k}}}{{\sqrt{{x - {a}}}}} \, dx"
                hint_zh = "把下限从瑕点往右移一点，完成积分后再取右极限。"
                hint_en = "Move the lower endpoint slightly to the right and take a one-sided limit after integrating."
            else:
                ans = sp.Rational(k, a * a)
                prompt_latex = rf"\int_{{0}}^{{+\infty}} {k if k != 1 else ''}x e^{{-{a if a != 1 else ''}x}} \, dx"
                hint_zh = "先做一次分部积分，再比较多项式增长与指数衰减的速度。"
                hint_en = "Use integration by parts and compare the growth of the polynomial with exponential decay."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D4",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="判别下列反常积分收敛性并求其值：",
                prompt_en="Check convergence of the improper integral and give its value.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="expr",
                expected_format_hint_zh="请输入最简分数、整数或含 pi 的精确表达式",
                expected_format_hint_en="Give an exact value, using pi if needed.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_interior_singularity",
                subject_id="u_calc",
                primary_misconception_code="uc_improper_sing_missed",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


D4_GENERATORS = (
    DefSymmetryPeriodicGenerator(),
    DefKingWallisGenerator(),
    DefVarLimitDerivGenerator(),
    DefAbsPiecewiseGenerator(),
    ImproperConvergeEvalGenerator(),
)
