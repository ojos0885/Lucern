"""Domain D1 generators: Limits & Infinitesimals (levels 1-64, 8 generators)."""

from __future__ import annotations

import random
from typing import Any

from ..base import CalcLevelSpec, CalcProblem
from ..ugly_filter import UglyNumberFilter, generate_with_filter


class LimRationalizeGenerator:
    generator_id = "lim_rationalize"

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
            variant = ((level.level_no - 1) % 8 + rng.randint(0, 1)) % 4
            a = rng.randint(1, 6)
            b = rng.choice([i for i in range(-9, 10) if i != 0])
            c = rng.randint(1, 6)
            d = rng.choice([i for i in range(-8, 9) if i != 0])

            if variant == 0:
                ans = sp.Rational(b, 2 * a * c)
                inner = a * a + sp.Symbol("x") * b
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\sqrt{{{sp.latex(inner)}}} - {a}}}{{{c if c != 1 else ''}x}}"
                hint_zh = "先把分子、分母同乘分子的共轭式，再找能约掉的因子。"
                hint_en = "Multiply the numerator and denominator by the conjugate. Look for a common factor of x."
            elif variant == 1:
                ans = sp.Rational(b, 2 * a)
                a2 = a * a
                b_str = f"+ {b}x" if b > 0 else f"- {-b}x"
                d_str = f"+ {d}" if d > 0 else f"- {-d}"
                prompt_latex = rf"\lim_{{x \to +\infty}} \left(\sqrt{{{a2 if a2 != 1 else ''}x^2 {b_str} {d_str}}} - {a if a != 1 else ''}x\right)"
                hint_zh = "把两个差项合成一个分式，再比较分子、分母的最高次项。"
                hint_en = (
                    "Combine the terms using the conjugate, then compare the highest powers of x."
                )
            elif variant == 2:
                if b + d == 0:
                    d = d + 1 if d != -1 else 2
                ans = sp.Rational(b + d, 2 * a * c)
                a2 = a * a
                p1 = f"{a2} + {b}x" if b > 0 else f"{a2} - {-b}x"
                p2 = f"{a2} - {d}x" if d > 0 else f"{a2} + {-d}x"
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\sqrt{{{p1}}} - \sqrt{{{p2}}}}}{{{c if c != 1 else ''}x}}"
                hint_zh = "试着用两个根式的和去乘它们的差，看看根号能否一起消去。"
                hint_en = (
                    "Use the sum of the two square roots as the conjugate of their difference."
                )
            else:
                ans = sp.Rational(b, 3 * a * a * c)
                a3 = a * a * a
                p1 = f"{a3} + {b}x" if b > 0 else f"{a3} - {-b}x"
                prompt_latex = (
                    rf"\lim_{{x \to 0}} \frac{{\sqrt[3]{{{p1}}} - {a}}}{{{c if c != 1 else ''}x}}"
                )
                hint_zh = "回想立方差公式，哪一个因子能让分子中的立方根消失？"
                hint_en = "Treat the numerator as a difference of cube roots. Which factor produces a difference of cubes?"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="计算下列极限的值：",
                prompt_en="Evaluate the limit.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
                expected_format_hint_en="Enter an integer or a reduced fraction.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_limit_exact",
                subject_id="u_calc",
                primary_misconception_code="uc_limit_arith_exist_req",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class LimEquivInfinitesimalGenerator:
    generator_id = "lim_equiv_infinitesimal"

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
            variant = ((level.level_no - 9) % 8 + rng.randint(0, 1)) % 4
            a = rng.randint(1, 7)
            b = rng.randint(1, 7)
            c = rng.randint(1, 7)
            d = rng.randint(1, 5)

            if variant == 0:
                ans = sp.Rational(a * b, c)
                prompt_latex = (
                    rf"\lim_{{x \to 0}} \frac{{\sin({a}x)\tan({b}x)}}{{{c if c != 1 else ''}x^2}}"
                )
                hint_zh = "正弦和正切的自变量都趋近于零时，看看哪些因子可以等价替换。"
                hint_en = "For factors near zero, compare each sine or tangent with its argument."
            elif variant == 1:
                ans = sp.Rational(a * b * b, 2 * c)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\left(e^{{{a}x}} - 1\right)\left(1 - \cos({b}x)\right)}}{{{c if c != 1 else ''}x^3}}"
                hint_zh = "先比较余弦差和指数差各自从几次项开始。"
                hint_en = "The cosine difference starts at second order. Compare it with the first-order exponential difference."
            elif variant == 2:
                p = rng.randint(2, 5)
                ans = sp.Rational(2 * p * a, b * b)
                prompt_latex = (
                    rf"\lim_{{x \to 0}} \frac{{(1 + {a}x^2)^{{{p}}} - 1}}{{1 - \cos({b}x)}}"
                )
                hint_zh = "两个差式分别从几次项开始？先找各自的首个非零项。"
                hint_en = "Look for the first nonzero term of each difference before dividing."
            else:
                ans = sp.Rational(a * b, c * d)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\arcsin({a}x)\ln(1 + {b}x)}}{{\arctan({c}x)\left(e^{{{d}x}} - 1\right)}}"
                hint_zh = "把乘除式拆成因子，逐个找出首个非零项。"
                hint_en = "Identify the leading term of each factor in the product or quotient."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="利用等价无穷小替换求极限：",
                prompt_en="Use equivalent infinitesimals to find the limit.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
                expected_format_hint_en="Enter an integer or a reduced fraction.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_limit_exact",
                subject_id="u_calc",
                primary_misconception_code="uc_important_lim_form",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class LimLhopitalGuardGenerator:
    generator_id = "lim_lhopital_guard"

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
            variant = ((level.level_no - 17) % 8 + rng.randint(0, 1)) % 4
            a = rng.randint(1, 6)
            b = rng.randint(1, 6)
            if a == b:
                b = a + 1
            c = rng.randint(1, 5)

            if variant == 0:
                ans = sp.Rational(a * a - b * b, 2 * c)
                diff_ab = a - b
                lin = f"- {diff_ab}x" if diff_ab > 0 else f"+ {-diff_ab}x"
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{e^{{{a}x}} - e^{{{b}x}} {lin}}}{{{c if c != 1 else ''}x^2}}"
                hint_zh = "每求导一次，先看余下的式子还是不是未定式，再决定下一步。"
                hint_en = "Check the indeterminate form after each differentiation. Keep track of the inner coefficients."
            elif variant == 1:
                ans = sp.Rational(a**3, 6 * c)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{{a if a != 1 else ''}x - \sin({a}x)}}{{{c if c != 1 else ''}x^3}}"
                hint_zh = "先确认是 0/0 型，求导一次后留意正弦项在零点附近的变化。"
                hint_en = "Check for the 0/0 form, then differentiate once and look at the sine term near zero."
            elif variant == 2:
                ans = sp.Rational(-a * a, 2 * c)
                prompt_latex = (
                    rf"\lim_{{x \to 0}} \frac{{\ln(\cos({a}x))}}{{{c if c != 1 else ''}x^2}}"
                )
                hint_zh = "对数里面还有一层函数，求导后检查余弦因子在极限处是否为零。"
                hint_en = "Remember the inner derivative of the logarithm. Check which cosine factor stays nonzero."
            else:
                ans = sp.Rational(b * b, 2 * c)
                prompt_latex = rf"\lim_{{x \to {a}}} \frac{{e^{{{b}(x - {a})}} - 1 - {b}(x - {a})}}{{{c if c != 1 else ''}(x - {a})^2}}"
                hint_zh = "把变量平移到零点附近，再比较分子、分母的首个非零项。"
                hint_en = "Shift the variable to put the limit at zero and compare the first nonzero terms."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="判断能否用洛必达法则，再求出极限。",
                prompt_en="Evaluate the limit using L’Hôpital’s rule where it applies.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
                expected_format_hint_en="Enter an integer or a reduced fraction.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_lhopital_form",
                subject_id="u_calc",
                primary_misconception_code="uc_lhopital_not_indet",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class LimTaylorCancelGenerator:
    generator_id = "lim_taylor_cancel"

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
            variant = ((level.level_no - 25) % 8 + rng.randint(0, 3)) % 4
            a = rng.randint(1, 8)
            b = rng.randint(1, 9)
            c = rng.randint(1, 8)

            if variant == 0:
                ans = sp.Rational(a**3, 2 * c)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\tan({a}x) - \sin({a}x)}}{{{c if c != 1 else ''}x^3}}"
                hint_zh = "一次项会抵消，把正弦展开到三次项再看。"
                hint_en = "The linear terms cancel. Keep the cubic term when expanding the sine."
            elif variant == 1:
                ans = sp.Rational(a**3, 6 * c)
                a2 = sp.Rational(a * a, 2)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{e^{{{a}x}} - 1 - {a}x - {sp.latex(a2)}x^2}}{{{c if c != 1 else ''}x^3}}"
                hint_zh = "指数函数展开后，哪些项恰好会被减去？再多保留一项。"
                hint_en = (
                    "Expand the exponential far enough to see which term survives the subtraction."
                )
            elif variant == 2:
                ans = sp.Rational(a**4, 24 * c)
                a2 = sp.Rational(a * a, 2)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\cos({a}x) - 1 + {sp.latex(a2)}x^2}}{{{c if c != 1 else ''}x^4}}"
                hint_zh = "分母是四阶无穷小，余弦展开也要保留到四次项。"
                hint_en = "The denominator is fourth order. Keep the fourth-order term in the cosine expansion."
            else:
                ans = sp.Rational(-(a**3) + 6 * b, 6 * c)
                if ans == 0:
                    b += 1
                    ans = sp.Rational(-(a**3) + 6 * b, 6 * c)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\sin({a}x) - {a}x + {b}x^3}}{{{c if c != 1 else ''}x^3}}"
                hint_zh = "把正弦展开到三次项，再合并同类项。"
                hint_en = "Expand the sine through the cubic term before combining like powers."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="用泰勒展开求极限，注意分母的阶数。",
                prompt_en="Expand to the order needed to evaluate this limit.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
                expected_format_hint_en="Enter an integer or a reduced fraction.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_taylor_cancel",
                subject_id="u_calc",
                primary_misconception_code="uc_equiv_inf_in_sum",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class LimOneInfPowerGenerator:
    generator_id = "lim_one_inf_power"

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
            variant = ((level.level_no - 33) % 8 + rng.randint(0, 1)) % 4
            a = rng.choice([i for i in range(-6, 7) if i != 0])
            b = rng.randint(1, 6)
            c = rng.randint(1, 6)
            d = rng.randint(1, 5)

            if variant == 0:
                exp_val = sp.Integer(a * b)
                a_sign = f"+ \\frac{{{a}}}{{x + {d}}}" if a > 0 else f"- \\frac{{{-a}}}{{x + {d}}}"
                prompt_latex = rf"\lim_{{x \to \infty}} \left(1 {a_sign}\right)^{{{b if b != 1 else ''}x + {c}}}"
                hint_zh = "先取对数，把指数变成乘法因子。"
                hint_en = "Take the logarithm first so the exponent becomes a factor."
            elif variant == 1:
                if a == d:
                    d = a + 1
                exp_val = sp.Integer((a - d) * b)
                a_s = f"+ {a}x" if a > 0 else f"- {-a}x"
                prompt_latex = rf"\lim_{{x \to 0}} \left(\frac{{1 {a_s}}}{{1 + {d}x}}\right)^{{\frac{{{b}}}{{x}}}}"
                hint_zh = "把底数减去 1 并通分，再看它与指数相乘后的变化。"
                hint_en = (
                    "Subtract one from the base and put the difference over a common denominator."
                )
            elif variant == 2:
                exp_val = sp.Rational(-a * a * b, 2)
                prompt_latex = (
                    rf"\lim_{{x \to 0}} \left(\cos({abs(a)}x)\right)^{{\frac{{{b}}}{{x^2}}}}"
                )
                hint_zh = "比较余弦与 1 的差趋于零的速度和指数增长的速度。"
                hint_en = (
                    "Compare the order of the cosine difference with the growth of the exponent."
                )
            else:
                if a + d == 0:
                    d += 1
                exp_val = sp.Integer((a + d) * b)
                prompt_latex = (
                    rf"\lim_{{x \to 0}} \left(e^{{{a}x}} + {d}x\right)^{{\frac{{{b}}}{{x}}}}"
                )
                hint_zh = "先找底数减 1 后的一次项，再看它与指数相乘的结果。"
                hint_en = (
                    "Compare the first-order change in the base with the size of the exponent."
                )

            ans = sp.exp(exp_val)
            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="求解下列 1^∞ 幂指型极限：",
                prompt_en="Evaluate the limit of the power.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="expr",
                expected_format_hint_zh="请输入含 e 的幂次表达式",
                expected_format_hint_en="Enter an exact power of e.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_limit_exact",
                subject_id="u_calc",
                primary_misconception_code="uc_important_lim_form",
            )
            return prob, (ans, exp_val)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class LimRiemannSumGenerator:
    generator_id = "lim_riemann_sum"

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
            variant = ((level.level_no - 41) % 8 + rng.randint(0, 1)) % 4
            a = rng.randint(1, 5)
            b = rng.randint(1, 6)
            c = rng.randint(1, 5)

            if variant == 0:
                m = rng.randint(1, 3)
                x = sp.Symbol("x", real=True)
                ans = sp.integrate((a + b * x) ** m, (x, 0, 1))
                prompt_latex = rf"\lim_{{n \to \infty}} \frac{{1}}{{n}} \sum_{{k=1}}^{{n}} \left({a} + {b if b != 1 else ''}\frac{{k}}{{n}}\right)^{{{m}}}"
                hint_zh = "把求和下标与总项数之比看成取样点，找出小区间的宽度。"
                hint_en = "Use the fraction of the interval reached at step k as the sample point and identify the mesh width."
            elif variant == 1:
                ans = sp.Rational(a, c) * sp.log(sp.Rational(b + c, b))
                prompt_latex = rf"\lim_{{n \to \infty}} \sum_{{k=1}}^{{n}} \frac{{{a}}}{{{b if b != 1 else ''}n + {c if c != 1 else ''}k}}"
                hint_zh = "先用总项数除每一项的分母，找出对应的小区间宽度。"
                hint_en = "Divide each denominator by n and look for the width of each subinterval."
            elif variant == 2:
                ans = (sp.exp(a) - 1) / sp.Integer(a) * sp.Integer(b)
                prompt_latex = rf"\lim_{{n \to \infty}} \frac{{{b}}}{{n}} \sum_{{k=1}}^{{n}} e^{{\frac{{{a if a != 1 else ''}k}}{{n}}}}"
                hint_zh = "把指数写成取样点的函数，看看取样点铺满了哪个区间。"
                hint_en = (
                    "Read the exponent as a function of the sample point on the unit interval."
                )
            else:
                ans = sp.Rational(a, b) * sp.atan(b)
                b2 = b * b
                prompt_latex = rf"\lim_{{n \to \infty}} \sum_{{k=1}}^{{n}} \frac{{{a if a != 1 else ''}n}}{{n^2 + {b2 if b2 != 1 else ''}k^2}}"
                hint_zh = "从分母提取总项数的最高次幂，再辨认黎曼和里的区间宽度。"
                hint_en = "Factor the leading power of n out of the denominator and look for a Riemann sum."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="利用定积分定义求下列 n 项和式的极限：",
                prompt_en="Interpret the sum as a Riemann sum and find its limit.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="expr",
                expected_format_hint_zh="请输入精确数或含 ln/arctan/e 的表达式",
                expected_format_hint_en="Give an exact value, using ln, arctan or e if needed.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_riemann_mvt",
                subject_id="u_calc",
                primary_misconception_code="uc_riemann_sum_dx_range",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class LimSqueezeGenerator:
    generator_id = "lim_squeeze"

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
            variant = ((level.level_no - 49) % 8 + rng.randint(0, 1)) % 4

            if variant == 0:
                vals = sorted(rng.sample(range(2, 16), 3))
                a, b, c = vals
                ans = sp.Integer(c)
                prompt_latex = (
                    rf"\lim_{{n \to \infty}} \left({a}^n + {b}^n + {c}^n\right)^{{\frac{{1}}{{n}}}}"
                )
                hint_zh = "先提出底数最大的那一项，再给根号内的余式找上下界。"
                hint_en = (
                    "Factor out the largest exponential term before bounding the remaining root."
                )
            elif variant == 1:
                a = rng.randint(1, 9)
                b = rng.randint(1, 9)
                c = rng.randint(1, 9)
                d = rng.randint(1, 6)
                ans = sp.Rational(a, d)
                prompt_latex = rf"\lim_{{n \to \infty}} \sum_{{k=1}}^{{n}} \frac{{{a if a != 1 else ''}n + {b}}}{{{d if d != 1 else ''}n^2 + {c if c != 1 else ''}k}}"
                hint_zh = "用首项和末项的分母分别估计每一项，再比较所得的两个界。"
                hint_en = "Use the first and last denominators to bound every term of the sum."
            elif variant == 2:
                a = rng.randint(1, 7)
                b = rng.randint(2, 11)
                c = rng.randint(1, 6)
                ans = sp.Rational(a * b, c)
                prompt_latex = rf"\lim_{{x \to 0^+}} \frac{{{a if a != 1 else ''}x \left\lfloor \frac{{{b}}}{{x}} \right\rfloor}}{{{c}}}"
                hint_zh = "向下取整与原数相差不到 1，先用这个性质给式子找上下界。"
                hint_en = "A floor differs from its argument by less than one. Bound the two sides before taking limits."
            else:
                a = rng.randint(1, 10)
                b = rng.randint(1, 9)
                c = rng.randint(1, 8)
                d = rng.randint(1, 7)
                k = rng.randint(1, 9)
                ans = sp.Rational(a, d)
                prompt_latex = rf"\lim_{{n \to \infty}} \frac{{{a if a != 1 else ''}n^2 + {b}\sin({c}n)}}{{{d if d != 1 else ''}n^2 + {k}}}"
                hint_zh = "先用正弦的取值范围夹住波动项，再比较二次项。"
                hint_en = "Bound the sine term by its amplitude and compare the quadratic terms."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="利用夹逼准则或放缩法求极限：",
                prompt_en="Find the limit using bounds.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
                expected_format_hint_en="Enter an integer or a reduced fraction.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_limit_exact",
                subject_id="u_calc",
                primary_misconception_code="uc_squeeze_mono_bound_miss",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class LimMonotoneRecurrenceGenerator:
    generator_id = "lim_monotone_recurrence"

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
            variant = ((level.level_no - 57) % 8 + rng.randint(0, 1)) % 3

            if variant == 0:
                L = rng.randint(2, 12)
                a = rng.randint(1, L - 1)
                c = L * (L - a)
                x1 = rng.randint(1, L + 5)
                if x1 == L:
                    x1 = L + 1
                ans = sp.Integer(L)
                a_str = "x_n" if a == 1 else f"{a}x_n"
                prompt_latex = rf"x_1 = {x1},\; x_{{n+1}} = \sqrt{{{c} + {a_str}}},\; \lim_{{n \to \infty}} x_n"
                hint_zh = "先找界并检查单调性，再看正的不动点需要满足什么方程。"
                hint_en = (
                    "Establish a bound and monotonicity before looking for a positive fixed point."
                )
            elif variant == 1:
                L_num = rng.randint(1, 9)
                L_den = rng.randint(1, 5)
                a = rng.randint(1, 5)
                c = a + rng.randint(1, 6)
                L = sp.Rational(L_num, L_den)
                # x_{n+1} = (a x_n + b) / c with L = (a L + b)/c => b = L*(c - a)
                b = L * (c - a)
                if b.q != 1:
                    L = sp.Integer(L_num)
                    b = L * (c - a)
                x1 = rng.randint(1, 10)
                ans = L
                prompt_latex = rf"x_1 = {x1},\; x_{{n+1}} = \frac{{{a if a != 1 else ''}x_n + {int(b)}}}{{{c}}},\; \lim_{{n \to \infty}} x_n"
                hint_zh = "两边都减去同一个不动点，观察相邻两项与它的距离之比。"
                hint_en = "Subtract the fixed point from both sides and check the ratio of successive errors."
            else:
                L = rng.randint(2, 12)
                x1 = rng.randint(1, 15)
                if x1 == L:
                    x1 = L + 2
                ans = sp.Integer(L)
                prompt_latex = rf"x_1 = {x1},\; x_{{n+1}} = \frac{{1}}{{2}}\left(x_n + \frac{{{L * L}}}{{x_n}}\right),\; \lim_{{n \to \infty}} x_n"
                hint_zh = "先用均值不等式找下界，再检查从哪一项起单调。"
                hint_en = "Use the arithmetic–geometric mean inequality to bound the iterates, then check monotonicity."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="先检查递推数列是否收敛，再填写极限值。",
                prompt_en="Check convergence first, then enter the limit of the sequence.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
                expected_format_hint_en="Enter an integer or a reduced fraction.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_limit_exact",
                subject_id="u_calc",
                primary_misconception_code="uc_squeeze_mono_bound_miss",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


D1_GENERATORS = (
    LimRationalizeGenerator(),
    LimEquivInfinitesimalGenerator(),
    LimLhopitalGuardGenerator(),
    LimTaylorCancelGenerator(),
    LimOneInfPowerGenerator(),
    LimRiemannSumGenerator(),
    LimSqueezeGenerator(),
    LimMonotoneRecurrenceGenerator(),
)
