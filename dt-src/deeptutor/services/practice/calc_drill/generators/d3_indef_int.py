"""Domain D3 generators: Indefinite Integrals (levels 105-152, 6 generators)."""

from __future__ import annotations

import random
from typing import Any

from ..base import CalcLevelSpec, CalcProblem
from ..ugly_filter import UglyNumberFilter, generate_with_filter


def _ln_abs_latex(inner_expr: Any) -> str:
    import sympy as sp

    return rf"\ln\left|{sp.latex(inner_expr)}\right|"


class IndefUSubGenerator:
    generator_id = "indef_u_sub"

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
            variant = ((level.level_no - 105) % 8 + rng.randint(0, 1)) % 5
            x = sp.Symbol("x", real=True)
            a = rng.randint(2, 6)
            b = rng.choice([i for i in range(-6, 7) if i != 0])
            k = rng.randint(1, 6)

            if variant == 0:
                n = rng.randint(2, 5)
                F_core = sp.Rational(k, a * (n + 1)) * (a * x + b) ** (n + 1)
                f_expr = k * (a * x + b) ** n
                exp_tex = rf"{sp.latex(F_core)} + C"
                hint_zh = "把内层的一次式当作新变量，留意它求导后多出的系数。"
                hint_en = "Use the inner linear expression as your variable. Check the factor introduced by its derivative."
                p_code = "coefficient_dropped"
            elif variant == 1:
                F_core = sp.Rational(k, a) * sp.log(sp.Abs(a * x + b))
                f_expr = sp.Rational(k, 1) / (a * x + b)
                coeff = sp.Rational(k, a)
                c_tex = "" if coeff == 1 else sp.latex(coeff)
                exp_tex = rf"{c_tex}{_ln_abs_latex(a * x + b)} + C"
                hint_zh = "先看分母在哪些区间变号，再检查对数的定义域和内层导数。"
                hint_en = "Check the sign of the inner expression before writing the logarithm, and account for the inner derivative."
                p_code = "uc_antideriv_abs_ln_miss"
            elif variant == 2:
                F_core = sp.Rational(k, 2 * a) * sp.exp(a * x**2 + b)
                f_expr = k * x * sp.exp(a * x**2 + b)
                exp_tex = rf"{sp.latex(F_core)} + C"
                hint_zh = "把指数求导，与指数函数前面的因子对照一下。"
                hint_en = "Differentiate the exponent. Compare that result with the factor multiplying the exponential."
                p_code = "uc_indef_const_c_missing"
            elif variant == 3:
                F_core = sp.Rational(k, a) * sp.sin(a * x + b)
                f_expr = k * sp.cos(a * x + b)
                exp_tex = rf"{sp.latex(F_core)} + C"
                hint_zh = "把角度当作新变量，看看微分需要补偿哪个系数。"
                hint_en = "Take the angle as the new variable and account for its coefficient."
                p_code = "coefficient_dropped"
            else:
                F_core = sp.Rational(k, a * abs(b)) * sp.atan(sp.Rational(a, abs(b)) * x)
                f_expr = sp.Rational(k, 1) / (a**2 * x**2 + b**2)
                exp_tex = rf"{sp.latex(F_core)} + C"
                hint_zh = "先提出分母中的常数，看看剩下的形式与哪种反三角函数的导数相似。"
                hint_en = "Factor out the constant in the denominator. Which inverse trigonometric derivative does the remaining fraction resemble?"
                p_code = "uc_indef_const_c_missing"

            prompt_latex = rf"\int {sp.latex(f_expr)} \, dx"
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D3",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="求下列不定积分（请勿遗漏积分常数 +C 与对数绝对值）：",
                prompt_en="Find an antiderivative. Include the constant of integration and check the domain of any logarithm.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="expr",
                expected_format_hint_zh="请输入原函数表达式并加 + C",
                expected_format_hint_en="Include the integration constant and use absolute values where required.",
                expected_answer=exp_tex,
                expected_latex=exp_tex,
                checker="check_du_scaling",
                subject_id="u_calc",
                primary_misconception_code=p_code,
            )
            return prob, (f_expr, F_core)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class IndefTrigRadicalSubGenerator:
    generator_id = "indef_trig_radical_sub"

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
            variant = ((level.level_no - 113) % 8 + rng.randint(0, 1)) % 4
            x = sp.Symbol("x", real=True)
            a = rng.randint(2, 7)
            k = rng.randint(1, 6)

            if variant == 0:
                F_core = k * sp.asin(x / a)
                f_expr = k / sp.sqrt(a**2 - x**2)
                hint_zh = "把根号里的式子化成平方差，试着作正弦代换。"
                hint_en = "Normalize the expression under the square root. Try a sine substitution."
            elif variant == 1:
                F_core = -k * sp.sqrt(a**2 - x**2)
                f_expr = k * x / sp.sqrt(a**2 - x**2)
                hint_zh = "把根号内的式子求导，与根号外的因子比较。"
                hint_en = "Compare the derivative of the radicand with the factor outside the root."
            elif variant == 2:
                F_core = sp.Rational(k, a**2) * x / sp.sqrt(x**2 + a**2)
                f_expr = k / (x**2 + a**2) ** sp.Rational(3, 2)
                hint_zh = "试作正切代换，回代时画一个直角三角形。"
                hint_en = "Try a tangent substitution. Draw a right triangle to return to the original variable."
            else:
                b = rng.randint(1, 5)
                F_core = sp.Rational(2 * k, a) * sp.sqrt(a * x + b)
                f_expr = k / sp.sqrt(a * x + b)
                hint_zh = "把整个根式当作新变量，先用它改写微分。"
                hint_en = "Use the square root as the new variable and express the differential in terms of it."

            exp_tex = rf"{sp.latex(F_core)} + C"
            prompt_latex = rf"\int {sp.latex(f_expr)} \, dx"
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D3",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="用三角代换或根式换元求不定积分：",
                prompt_en="Find an antiderivative by substitution.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="expr",
                expected_format_hint_zh="请输入回代原变量 x 后的原函数并加 + C",
                expected_format_hint_en="Write the antiderivative in x and include + C.",
                expected_answer=exp_tex,
                expected_latex=exp_tex,
                checker="check_trig_subst",
                subject_id="u_calc",
                primary_misconception_code="uc_trig_subst_back_var",
            )
            return prob, (f_expr, F_core)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class IndefByPartsCycleGenerator:
    generator_id = "indef_by_parts_cycle"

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
            variant = ((level.level_no - 121) % 8 + rng.randint(0, 1)) % 4
            x = sp.Symbol("x", real=True)
            a = rng.randint(1, 4)
            b = rng.randint(1, 5)
            k = rng.choice([i for i in range(-4, 5) if i != 0])

            if variant == 0:
                F_core = (a * x + b) * sp.exp(k * x)
                f_expr = sp.factor(sp.diff(F_core, x))
                hint_zh = "分部积分时，让多项式求导，让指数函数积分。"
                hint_en = "Differentiate the polynomial and integrate the exponential in your first integration by parts."
            elif variant == 1:
                F_core = (a * x + b) * sp.sin(abs(k) * x)
                f_expr = sp.collect(
                    sp.expand(sp.diff(F_core, x)), [sp.sin(abs(k) * x), sp.cos(abs(k) * x)]
                )
                hint_zh = "让多项式求导，三角函数积分时留意正负号。"
                hint_en = "Choose the polynomial as the factor to differentiate. Track the signs from integrating the trigonometric part."
            elif variant == 2:
                F_core = sp.Rational(k, 1) * (x * sp.log(a * x) - x)
                f_expr = k * sp.log(a * x)
                hint_zh = "把对数部分放在求导的一侧，剩下的部分积分。"
                hint_en = "Differentiate the logarithm and take the remaining differential as the part to integrate."
            else:
                a_p = rng.randint(1, 4)
                b_p = rng.randint(1, 4)
                denom = a_p**2 + b_p**2
                if rng.randint(0, 1) == 0:
                    f_expr = sp.exp(a_p * x) * sp.sin(b_p * x)
                    F_core = (
                        sp.exp(a_p * x) * (a_p * sp.sin(b_p * x) - b_p * sp.cos(b_p * x)) / denom
                    )
                else:
                    f_expr = sp.exp(a_p * x) * sp.cos(b_p * x)
                    F_core = (
                        sp.exp(a_p * x) * (a_p * sp.cos(b_p * x) + b_p * sp.sin(b_p * x)) / denom
                    )
                hint_zh = "沿同一方向做两次分部积分，找找等号两边有没有原来的积分。"
                hint_en = "Use integration by parts twice in the same direction. Look for the original integral on both sides."

            exp_tex = rf"{sp.latex(F_core)} + C"
            prompt_latex = rf"\int {sp.latex(f_expr)} \, dx"
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D3",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="使用分部积分法求下列不定积分：",
                prompt_en="Use integration by parts to find an antiderivative.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="expr",
                expected_format_hint_zh="请输入完整原函数表达式并加 + C",
                expected_format_hint_en="Include + C in your antiderivative.",
                expected_answer=exp_tex,
                expected_latex=exp_tex,
                checker="check_ibp_identity",
                subject_id="u_calc",
                primary_misconception_code="uc_ibp_sign_or_uv_swap",
            )
            return prob, (f_expr, F_core)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class IndefPartialFracGenerator:
    generator_id = "indef_partial_frac"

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
            variant = ((level.level_no - 129) % 8 + rng.randint(0, 1)) % 3
            x = sp.Symbol("x", real=True)
            A = rng.choice([i for i in range(-4, 5) if i != 0])
            B = rng.choice([i for i in range(-4, 5) if i != 0])
            r1 = rng.choice([i for i in range(-5, 6) if i != 0])
            r2 = rng.choice([i for i in range(-5, 6) if i != 0 and i != r1])

            if variant == 0:
                f_expr = sp.together(sp.Rational(A, 1) / (x - r1) + sp.Rational(B, 1) / (x - r2))
                F_core = A * sp.log(sp.Abs(x - r1)) + B * sp.log(sp.Abs(x - r2))
                t1 = f"{'' if A == 1 else ('-' if A == -1 else A)}{_ln_abs_latex(x - r1)}"
                b_sign = "+" if B > 0 else "-"
                b_abs = abs(B)
                t2 = f"{'' if b_abs == 1 else b_abs}{_ln_abs_latex(x - r2)}"
                exp_tex = rf"{t1} {b_sign} {t2} + C"
                hint_zh = "每个不同的一次因子对应一个分式，积分时留意对数的定义域。"
                hint_en = "Give each distinct linear factor its own partial fraction. Check absolute values in the logarithms."
            elif variant == 1:
                f_expr = sp.together(
                    sp.Rational(A, 1) / (x - r1) + sp.Rational(B, 1) / (x - r1) ** 2
                )
                F_core = A * sp.log(sp.Abs(x - r1)) - sp.Rational(B, 1) / (x - r1)
                t1 = f"{'' if A == 1 else ('-' if A == -1 else A)}{_ln_abs_latex(x - r1)}"
                rem_tex = sp.latex(-sp.Rational(B, 1) / (x - r1))
                joiner = "" if rem_tex.startswith("-") else "+ "
                exp_tex = rf"{t1} {joiner}{rem_tex} + C"
                hint_zh = "重因式从一次到最高次，每个幂都要对应一个分式。"
                hint_en = "Include a term for each power of the repeated linear factor."
            else:
                a = rng.randint(1, 4)
                # Combine the two x² terms before the term-count check. The
                # uncollected numerator forces every quadratic draw to retry.
                quadratic = x**2 + a**2
                numerator = sp.expand(A * quadratic + 2 * B * x * (x - r1))
                f_expr = numerator / ((x - r1) * quadratic)
                F_core = A * sp.log(sp.Abs(x - r1)) + B * sp.log(x**2 + a**2)
                t1 = f"{'' if A == 1 else ('-' if A == -1 else A)}{_ln_abs_latex(x - r1)}"
                b_sign = "+" if B > 0 else "-"
                b_abs = abs(B)
                t2 = rf"{'' if b_abs == 1 else b_abs}\ln({sp.latex(x**2 + a**2)})"
                exp_tex = rf"{t1} {b_sign} {t2} + C"
                hint_zh = "一次因子上方设常数，不可约二次因子上方设一次式。"
                hint_en = "Use a constant numerator for the linear factor and a linear numerator for the irreducible quadratic."

            prompt_latex = rf"\int {sp.latex(f_expr)} \, dx"
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D3",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="使用部分分式分解求下列有理函数不定积分：",
                prompt_en="Decompose the rational function into partial fractions, then integrate.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="expr",
                expected_format_hint_zh="请输入含 ln|...| 与 + C 的表达式",
                expected_format_hint_en="Use ln|…| where needed and include + C.",
                expected_answer=exp_tex,
                expected_latex=exp_tex,
                checker="check_partial_frac",
                subject_id="u_calc",
                primary_misconception_code="uc_antideriv_abs_ln_miss",
            )
            return prob, (f_expr, F_core)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class IndefTrigRationalGenerator:
    generator_id = "indef_trig_rational"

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
            variant = ((level.level_no - 137) % 8 + rng.randint(0, 3)) % 4
            x = sp.Symbol("x", real=True)
            k = rng.randint(1, 9)
            a = rng.randint(1, 8)

            if variant == 0:
                f_expr = k * sp.sin(a * x) ** 3
                F_core = sp.Rational(k, a) * (-sp.cos(a * x) + sp.cos(a * x) ** 3 / 3)
                hint_zh = "留出一个正弦因子，其余偶次幂用余弦改写。"
                hint_en = "Separate one sine factor and express the remaining even power in terms of cosine."
            elif variant == 1:
                f_expr = k * sp.cos(a * x) ** 2
                F_core = sp.Rational(k, 2) * x + sp.Rational(k, 4 * a) * sp.sin(2 * a * x)
                hint_zh = "先用倍角公式把平方降下来。"
                hint_en = "Use the double-angle identity to lower the power before integrating."
            elif variant == 2:
                b = rng.randint(1, 5)
                f_expr = k / (a**2 * sp.sin(x) ** 2 + b**2 * sp.cos(x) ** 2)
                F_core = sp.Rational(k, a * b) * sp.atan(sp.Rational(a, b) * sp.tan(x))
                hint_zh = "分子分母同除以余弦的平方，找一找正切的微分。"
                hint_en = "Divide both parts of the fraction by cosine squared. Look for the derivative of tangent."
            else:
                # Pythagorean pairs (a, b, c) with a > b > 0, sqrt(a^2 - b^2) = c
                a_t, b_t, c_t = rng.choice(
                    [(5, 3, 4), (5, 4, 3), (13, 5, 12), (10, 6, 8), (17, 8, 15)]
                )
                f_expr = k / (a_t + b_t * sp.cos(x))
                scale = sp.sqrt(sp.Rational(a_t - b_t, a_t + b_t))
                F_core = sp.Rational(2 * k, c_t) * sp.atan(scale * sp.tan(x / 2))
                hint_zh = "试用半角的正切作新变量，把余弦和微分都换过去。"
                hint_en = "Try the tangent of the half-angle. Express both the cosine and the differential in that variable."

            exp_tex = rf"{sp.latex(F_core)} + C"
            prompt_latex = rf"\int {sp.latex(f_expr)} \, dx"
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D3",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="求解下列三角有理式不定积分：",
                prompt_en="Find an antiderivative of the trigonometric expression.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="expr",
                expected_format_hint_zh="请输入原函数表达式并加 + C",
                expected_format_hint_en="Include + C in your antiderivative.",
                expected_answer=exp_tex,
                expected_latex=exp_tex,
                checker="check_trig_subst",
                subject_id="u_calc",
                primary_misconception_code="uc_indef_const_c_missing",
            )
            return prob, (f_expr, F_core)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class IndefReciprocalSubGenerator:
    generator_id = "indef_reciprocal_sub"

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
            variant = ((level.level_no - 145) % 8 + rng.randint(0, 1)) % 3
            x = sp.Symbol("x", real=True)
            k = rng.randint(1, 6)
            a = rng.randint(1, 5)

            if variant == 0:
                n = rng.randint(2, 5)
                f_expr = k / (x * (x**n + a))
                F_core = sp.Rational(k, n * a) * sp.log(sp.Abs(x**n / (x**n + a)))
                coeff = sp.Rational(k, n * a)
                c_tex = "" if coeff == 1 else sp.latex(coeff)
                exp_tex = rf"{c_tex}{_ln_abs_latex(x**n / (x**n + a))} + C"
                hint_zh = "找找能否凑出 x 的某个幂的微分，也可以试试倒代换。"
                hint_en = "Look for the differential of a power of x, or try replacing x by its reciprocal."
            elif variant == 1:
                f_expr = k / (x**2 * sp.sqrt(x**2 + a**2))
                F_core = -sp.Rational(k, a**2) * sp.sqrt(x**2 + a**2) / x
                exp_tex = rf"{sp.latex(F_core)} + C"
                hint_zh = "用 x 的倒数作新变量，检查微分的符号有没有变化。"
                hint_en = "Use the reciprocal as the new variable and check how the sign of the differential changes."
            else:
                f_expr = k / (x**2 * sp.sqrt(a**2 - x**2))
                F_core = -sp.Rational(k, a**2) * sp.sqrt(a**2 - x**2) / x
                exp_tex = rf"{sp.latex(F_core)} + C"
                hint_zh = "试着用倒代换把分母里的平方因子和微分合在一起。"
                hint_en = (
                    "Try a reciprocal substitution to absorb the squared factor in the denominator."
                )

            prompt_latex = rf"\int {sp.latex(f_expr)} \, dx"
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D3",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="运用倒代换或对称消元法求不定积分：",
                prompt_en="Use a reciprocal substitution or symmetry to integrate.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="expr",
                expected_format_hint_zh="请输入回代 x 后的原函数并加 + C",
                expected_format_hint_en="Write the antiderivative in x and include + C.",
                expected_answer=exp_tex,
                expected_latex=exp_tex,
                checker="check_trig_subst",
                subject_id="u_calc",
                primary_misconception_code="uc_indef_const_c_missing",
            )
            return prob, (f_expr, F_core)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


D3_GENERATORS = (
    IndefUSubGenerator(),
    IndefTrigRadicalSubGenerator(),
    IndefByPartsCycleGenerator(),
    IndefPartialFracGenerator(),
    IndefTrigRationalGenerator(),
    IndefReciprocalSubGenerator(),
)
