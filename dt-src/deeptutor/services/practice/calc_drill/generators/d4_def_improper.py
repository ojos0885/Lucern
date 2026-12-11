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
                hint_zh = "对称区间 [-a, a] 上奇函数积分为 0，偶函数为 [0, a] 积分的 2 倍。"
            elif variant == 1:
                d = rng.randint(1, 5)
                integrand = b * x * sp.cos(c * x) + d * sp.sqrt(a**2 - x**2)
                ans = sp.Rational(d * a**2, 2) * sp.pi
                prompt_latex = rf"\int_{{-{a}}}^{{{a}}} \left({sp.latex(integrand)}\right) dx"
                hint_zh = "奇函数 bx cos(cx) 积分为 0，sqrt(a^2 - x^2) 在 [-a, a] 上为半圆面积 pi a^2 / 2。"
            elif variant == 2:
                k = rng.randint(1, 4)
                m = rng.choice([2, 4])
                ans = sp.Rational(c * a ** (m + 1), m + 1)
                prompt_latex = rf"\int_{{-{a}}}^{{{a}}} \frac{{{c if c != 1 else ''}x^{{{m}}}}}{{1 + e^{{{k if k != 1 else ''}x}}}} \, dx"
                hint_zh = "对称区间配对 f(x) + f(-x)：利用 1/(1+e^{kx}) + 1/(1+e^{-kx}) = 1 消去指数分母。"
            else:
                d = rng.randint(1, 5)
                ans = sp.Rational(2 * c, d) * sp.atan(sp.Rational(a, d))
                prompt_latex = rf"\int_{{-{a}}}^{{{a}}} \frac{{{b if b != 1 else ''}x^3 + {c}}}{{x^2 + {d**2}}} \, dx"
                hint_zh = "拆去奇函数 x^3 / (x^2 + d^2)，只对偶部 c / (x^2 + d^2) 在 [0, a] 求 2 倍。"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D4",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="利用对称性或奇偶拆分求定积分：",
                hint_zh=hint_zh,
                input_kind="expr",
                expected_format_hint_zh="请输入精确数值或含 pi/arctan 的表达式",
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
                hint_zh = "使用华里士（点火）公式：从 (n-1)/n 隔 2 连乘，偶次幂末尾乘 pi/2。"
            elif variant == 1:
                m = rng.randint(2, 5)
                n = rng.randint(2, 5)
                # Beta( (m+1)/2, (n+1)/2 ) / 2
                ans = k * sp.Rational(1, 2) * sp.gamma(sp.Rational(m + 1, 2)) * sp.gamma(sp.Rational(n + 1, 2)) / sp.gamma(sp.Rational(m + n + 2, 2))
                ans = sp.simplify(ans)
                k_tex = "" if k == 1 else f"{k}"
                prompt_latex = rf"\int_{{0}}^{{\frac{{\pi}}{{2}}}} {k_tex}\sin^{{{m}}} x \cos^{{{n}}} x \, dx"
                hint_zh = "利用 Wallis 乘积公式或 Beta 函数配对计算 [0, pi/2] 上三角乘积积分。"
            elif variant == 2:
                m = rng.randint(2, 7)
                ans = sp.Rational(k, 4) * sp.pi
                k_tex = "" if k == 1 else f"{k}"
                prompt_latex = rf"\int_{{0}}^{{\frac{{\pi}}{{2}}}} \frac{{{k_tex}\sin^{{{m}}} x}}{{\sin^{{{m}}} x + \cos^{{{m}}} x}} \, dx"
                hint_zh = "应用区间再现（King公式）x -> pi/2 - x，令 I + I 相加直接消去被积式得 pi/4。"
            else:
                b = rng.randint(1, 4)
                # \int_0^\pi k x \sin x / (b^2 + \cos^2 x) dx = k \pi \int_0^{\pi/2} \sin x / (b^2 + \cos^2 x) dx
                # = k \pi / b * atan(1/b)
                ans = sp.Rational(k, b) * sp.pi * sp.atan(sp.Rational(1, b))
                k_tex = "" if k == 1 else f"{k}"
                prompt_latex = rf"\int_{{0}}^{{\pi}} \frac{{{k_tex}x \sin x}}{{{b**2} + \cos^2 x}} \, dx"
                hint_zh = "先用 x -> pi - x 消去分子中的 x，再令 u = cos x 求 arctan 积分。"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D4",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="运用区间再现（King公式）或 Wallis 公式求定积分：",
                hint_zh=hint_zh,
                input_kind="expr",
                expected_format_hint_zh="请输入最简分数或含 pi/arctan 的精确值",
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
                hint_zh = "使用变上下限求导公式 F'(x) = f(g(x))g'(x) - f(h(x))h'(x)，切勿漏乘上下限导数。"
                in_kind = "number"
                fmt_hint = "请输入整数或最简分数"
            elif variant == 1:
                d = rng.randint(1, 4)
                # \lim_{x->0} (\int_0^{a x^2} \sin(b t) dt) / (c x^4) = (a^2 * b) / (2 * c)
                ans = sp.Rational(a * a * b, 2 * c)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\int_{{0}}^{{{a if a != 1 else ''}x^2}} \sin({b if b != 1 else ''}t) \, dt}}{{{c if c != 1 else ''}x^4}}"
                hint_zh = "0/0 型先洛必达并对变上限积分求导，注意链式因子 (a x^2)' = 2ax。"
                in_kind = "number"
                fmt_hint = "请输入最简分数或整数"
            else:
                x0 = rng.randint(1, 4)
                # d/dx \int_0^x (x - t)(a t + b) dt = \int_0^x (a t + b) dt -> F''(x0) = a x0 + b
                ans = sp.Integer(a * x0 + b)
                prompt_latex = rf"F(x) = \int_{{0}}^{{x}} (x - t)({a if a != 1 else ''}t + {b}) \, dt,\; F''({x0})"
                hint_zh = "被积函数含 x 须先拆成 x int f(t)dt - int t f(t)dt 后再连续求两次导。"
                in_kind = "number"
                fmt_hint = "请输入整数"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D4",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="计算变限积分的导数或极限：",
                hint_zh=hint_zh,
                input_kind=in_kind,  # type: ignore[arg-type]
                expected_format_hint_zh=fmt_hint,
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
                hint_zh = f"在零点 x = {r} 处拆分区间，分别去掉绝对值号积分。"
            elif variant == 1:
                k = rng.randint(1, 6)
                m = rng.randint(1, 4)
                ans = sp.Integer(2 * k * m)
                m_tex = "" if m == 1 else f"{m}"
                pi_hi = r"\pi" if k == 1 else rf"{k}\pi"
                prompt_latex = rf"\int_{{0}}^{{{pi_hi}}} {m_tex}|\sin x| \, dx"
                hint_zh = "利用周期性，每个 pi 区间上 |sin x| 的积分均等于 2。"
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
                hint_zh = "以 x = 0 为界拆成 [-a, 0] 上 (1 - e^x) 与 [0, b] 上 (e^x - 1) 积分。"
            else:
                a = rng.randint(1, 4)
                r = rng.randint(1, 4)
                c = a * r
                hi = r + rng.randint(1, 4)
                # \int_0^{hi} max(a*x, c) dx = r*c + \int_r^{hi} a*x dx
                ans = sp.Rational(r * c, 1) + sp.Rational(a * (hi**2 - r**2), 2)
                prompt_latex = rf"\int_{{0}}^{{{hi}}} \max({a if a != 1 else ''}x, {c}) \, dx"
                hint_zh = f"比较 ax 与 {c} 大小，在 x = {r} 处分段后再积分。"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D4",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="分段去绝对值（或分段极值）求定积分：",
                hint_zh=hint_zh,
                input_kind="expr",
                expected_format_hint_zh="请输入最简分数、整数或含 e 的精确表达式",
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
                hint_zh = "先计算 [0, M] 积分再令 M -> +inf，注意指数衰减极限为 0。"
            elif variant == 1:
                p = rng.randint(2, 4)
                ans = sp.Rational(k, (p - 1) * (a + b) ** (p - 1))
                prompt_latex = rf"\int_{{{a}}}^{{+\infty}} \frac{{{k}}}{{(x + {b})^{{{p}}}}} \, dx"
                hint_zh = "由于 p > 1 收敛，求原函数后代入上极限 +inf（趋于 0）减下限。"
            elif variant == 2:
                ans = sp.Rational(k, 2 * a) * sp.pi
                prompt_latex = rf"\int_{{0}}^{{+\infty}} \frac{{{k}}}{{x^2 + {a**2}}} \, dx"
                hint_zh = "原函数为 (k/a) arctan(x/a)，x -> +inf 时 arctan -> pi/2。"
            elif variant == 3:
                d = rng.randint(1, 4)
                hi = a + d * d
                ans = sp.Integer(2 * k * d)
                prompt_latex = rf"\int_{{{a}}}^{{{hi}}} \frac{{{k}}}{{\sqrt{{x - {a}}}}} \, dx"
                hint_zh = f"被积函数在左端点 x = {a} 无界（瑕点），取右极限 t -> {a}^+ 后值为 2k sqrt(x-a)。"
            else:
                ans = sp.Rational(k, a * a)
                prompt_latex = rf"\int_{{0}}^{{+\infty}} {k if k != 1 else ''}x e^{{-{a if a != 1 else ''}x}} \, dx"
                hint_zh = "分部积分得 -((ax+1)/a^2) e^{-ax}，在 +inf 处指数衰减压倒多项式。"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D4",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="判别下列反常积分收敛性并求其值：",
                hint_zh=hint_zh,
                input_kind="expr",
                expected_format_hint_zh="请输入最简分数、整数或含 pi 的精确表达式",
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
