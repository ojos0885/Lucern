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
                hint_zh = "令 u = ax + b 凑微分 du = a dx，记得补上 1/a 与积分常数 +C。"
                p_code = "coefficient_dropped"
            elif variant == 1:
                F_core = sp.Rational(k, a) * sp.log(sp.Abs(a * x + b))
                f_expr = sp.Rational(k, 1) / (a * x + b)
                coeff = sp.Rational(k, a)
                c_tex = "" if coeff == 1 else sp.latex(coeff)
                exp_tex = rf"{c_tex}{_ln_abs_latex(a * x + b)} + C"
                hint_zh = "注意 1/u 的原函数是 ln|u| + C（不可漏绝对值和 +C），且凑微分需除以 a。"
                p_code = "uc_antideriv_abs_ln_miss"
            elif variant == 2:
                F_core = sp.Rational(k, 2 * a) * sp.exp(a * x**2 + b)
                f_expr = k * x * sp.exp(a * x**2 + b)
                exp_tex = rf"{sp.latex(F_core)} + C"
                hint_zh = "将 x dx 凑成 d(ax^2 + b) / (2a)，再积分指数函数并加 +C。"
                p_code = "uc_indef_const_c_missing"
            elif variant == 3:
                F_core = sp.Rational(k, a) * sp.sin(a * x + b)
                f_expr = k * sp.cos(a * x + b)
                exp_tex = rf"{sp.latex(F_core)} + C"
                hint_zh = "令 u = ax + b 凑微分，cos u 原函数为 sin u，注意除内层系数 a 并加 +C。"
                p_code = "coefficient_dropped"
            else:
                F_core = sp.Rational(k, a * abs(b)) * sp.atan(sp.Rational(a, abs(b)) * x)
                f_expr = sp.Rational(k, 1) / (a**2 * x**2 + b**2)
                exp_tex = rf"{sp.latex(F_core)} + C"
                hint_zh = "提取分母常数化为 1/(1 + (ax/b)^2) 凑微分得 arctan 型，别忘了 +C。"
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
                hint_zh=hint_zh,
                input_kind="expr",
                expected_format_hint_zh="请输入原函数表达式并加 + C（如 1/2 * ln|2x+1| + C）",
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
                hint_zh = "令 x = a sin t 回代，或直接化为 1/sqrt(1 - (x/a)^2) d(x/a) = arcsin(x/a) + C。"
            elif variant == 1:
                F_core = -k * sp.sqrt(a**2 - x**2)
                f_expr = k * x / sp.sqrt(a**2 - x**2)
                hint_zh = "把 x dx 凑成 -1/2 d(a^2 - x^2)，或三角代换后用直角三角形回代 x。"
            elif variant == 2:
                F_core = sp.Rational(k, a**2) * x / sp.sqrt(x**2 + a**2)
                f_expr = k / (x**2 + a**2) ** sp.Rational(3, 2)
                hint_zh = "令 x = a tan t，积出 sin t 后借直角三角形回代为 x / sqrt(x^2 + a^2)。"
            else:
                b = rng.randint(1, 5)
                F_core = sp.Rational(2 * k, a) * sp.sqrt(a * x + b)
                f_expr = k / sp.sqrt(a * x + b)
                hint_zh = "令 t = sqrt(ax + b) 去根号，dx = (2t/a) dt，积分后回代 x 并加 +C。"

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
                hint_zh=hint_zh,
                input_kind="expr",
                expected_format_hint_zh="请输入回代原变量 x 后的原函数并加 + C",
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
                hint_zh = "按「反对幂指三」选多项式为 u、指数为 dv 执行分部积分，别忘 +C。"
            elif variant == 1:
                F_core = (a * x + b) * sp.sin(abs(k) * x)
                f_expr = sp.collect(sp.expand(sp.diff(F_core, x)), [sp.sin(abs(k) * x), sp.cos(abs(k) * x)])
                hint_zh = "对多项式乘三角部分使用分部积分法，注意正负号与 +C。"
            elif variant == 2:
                F_core = sp.Rational(k, 1) * (x * sp.log(a * x) - x)
                f_expr = k * sp.log(a * x)
                hint_zh = "设 u = ln(ax), dv = dx，利用分部积分公式 uv - int v du。"
            else:
                a_p = rng.randint(1, 4)
                b_p = rng.randint(1, 4)
                denom = a_p**2 + b_p**2
                if rng.randint(0, 1) == 0:
                    f_expr = sp.exp(a_p * x) * sp.sin(b_p * x)
                    F_core = sp.exp(a_p * x) * (a_p * sp.sin(b_p * x) - b_p * sp.cos(b_p * x)) / denom
                else:
                    f_expr = sp.exp(a_p * x) * sp.cos(b_p * x)
                    F_core = sp.exp(a_p * x) * (a_p * sp.cos(b_p * x) + b_p * sp.sin(b_p * x)) / denom
                hint_zh = "连续两次同向分部积分出现原积分 I，移项合并解出 I 后补 +C。"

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
                hint_zh=hint_zh,
                input_kind="expr",
                expected_format_hint_zh="请输入完整原函数表达式并加 + C",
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
                hint_zh = "用留数/待定系数拆成 A/(x-r1) + B/(x-r2)，对数原函数必带绝对值并加 +C。"
            elif variant == 1:
                f_expr = sp.together(sp.Rational(A, 1) / (x - r1) + sp.Rational(B, 1) / (x - r1) ** 2)
                F_core = A * sp.log(sp.Abs(x - r1)) - sp.Rational(B, 1) / (x - r1)
                t1 = f"{'' if A == 1 else ('-' if A == -1 else A)}{_ln_abs_latex(x - r1)}"
                rem_tex = sp.latex(-sp.Rational(B, 1) / (x - r1))
                joiner = "" if rem_tex.startswith("-") else "+ "
                exp_tex = rf"{t1} {joiner}{rem_tex} + C"
                hint_zh = "重因式拆为 A/(x-r1) + B/(x-r1)^2，注意一次分式积分出 ln|x-r1|。"
            else:
                a = rng.randint(1, 4)
                f_expr = sp.together(sp.Rational(A, 1) / (x - r1) + (2 * B * x) / (x**2 + a**2))
                F_core = A * sp.log(sp.Abs(x - r1)) + B * sp.log(x**2 + a**2)
                t1 = f"{'' if A == 1 else ('-' if A == -1 else A)}{_ln_abs_latex(x - r1)}"
                b_sign = "+" if B > 0 else "-"
                b_abs = abs(B)
                t2 = rf"{'' if b_abs == 1 else b_abs}\ln({sp.latex(x**2 + a**2)})"
                exp_tex = rf"{t1} {b_sign} {t2} + C"
                hint_zh = "拆出一次因子与不可约二次因式，注意 ln|x-r1| 的绝对值以及 +C。"

            prompt_latex = rf"\int {sp.latex(f_expr)} \, dx"
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D3",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="使用部分分式分解求下列有理函数不定积分：",
                hint_zh=hint_zh,
                input_kind="expr",
                expected_format_hint_zh="请输入含 ln|...| 与 + C 的表达式",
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
                hint_zh = "奇次幂凑微分：将 sin^3 u dx 拆成 (1 - cos^2 u) sin u dx = -(1 - cos^2 u) d(cos u)。"
            elif variant == 1:
                f_expr = k * sp.cos(a * x) ** 2
                F_core = sp.Rational(k, 2) * x + sp.Rational(k, 4 * a) * sp.sin(2 * a * x)
                hint_zh = "利用降幂公式 cos^2 u = (1 + cos 2u) / 2 后积分并加 +C。"
            elif variant == 2:
                b = rng.randint(1, 5)
                f_expr = k / (a**2 * sp.sin(x) ** 2 + b**2 * sp.cos(x) ** 2)
                F_core = sp.Rational(k, a * b) * sp.atan(sp.Rational(a, b) * sp.tan(x))
                hint_zh = "分子分母同除 cos^2 x，化为 sec^2 x dx = d(tan x) 凑微分。"
            else:
                # Pythagorean pairs (a, b, c) with a > b > 0, sqrt(a^2 - b^2) = c
                a_t, b_t, c_t = rng.choice([(5, 3, 4), (5, 4, 3), (13, 5, 12), (10, 6, 8), (17, 8, 15)])
                f_expr = k / (a_t + b_t * sp.cos(x))
                scale = sp.sqrt(sp.Rational(a_t - b_t, a_t + b_t))
                F_core = sp.Rational(2 * k, c_t) * sp.atan(scale * sp.tan(x / 2))
                hint_zh = "利用万能代换 t = tan(x/2)，cos x = (1-t^2)/(1+t^2), dx = 2dt/(1+t^2)。"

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
                hint_zh=hint_zh,
                input_kind="expr",
                expected_format_hint_zh="请输入原函数表达式并加 + C",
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
                hint_zh = "分子分母同乘 x^{n-1} 凑 d(x^n)，或令 x = 1/t 倒代换拆项积分。"
            elif variant == 1:
                f_expr = k / (x**2 * sp.sqrt(x**2 + a**2))
                F_core = -sp.Rational(k, a**2) * sp.sqrt(x**2 + a**2) / x
                exp_tex = rf"{sp.latex(F_core)} + C"
                hint_zh = "令 x = 1/t 执行倒代换（注意区间符号或直接化成 t/sqrt(1+a^2 t^2) dt）。"
            else:
                f_expr = k / (x**2 * sp.sqrt(a**2 - x**2))
                F_core = -sp.Rational(k, a**2) * sp.sqrt(a**2 - x**2) / x
                exp_tex = rf"{sp.latex(F_core)} + C"
                hint_zh = "令 x = 1/t 倒代换，把分母 x^2 消去后根号内变为 a^2 t^2 - 1。"

            prompt_latex = rf"\int {sp.latex(f_expr)} \, dx"
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D3",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="运用倒代换或对称消元法求不定积分：",
                hint_zh=hint_zh,
                input_kind="expr",
                expected_format_hint_zh="请输入回代 x 后的原函数并加 + C",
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
