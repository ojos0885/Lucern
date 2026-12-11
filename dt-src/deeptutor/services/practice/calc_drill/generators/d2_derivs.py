"""Domain D2 generators: Derivatives & Differentials (levels 65-104, 5 generators)."""

from __future__ import annotations

import random
from typing import Any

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
                prompt_latex = rf"{sp.latex(F)} = {rhs},\; \left.\frac{{dy}}{{dx}}\right|_{{({x0},{y0})}}"
                hint_zh = "方程两边同时对 x 求导，把 y 视为 x 的复合函数，再代入点坐标。"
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
                hint_zh = "注意 (e^y)' = e^y y' 与 (xy)' = y + xy'，代入 y=0 化简。"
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
                hint_zh = "两边对 x 求导得 a cos(ay) y' + b(y + xy') + d = 0，再代 (x0, 0)。"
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
                hint_zh = "利用 (ln(1+ay))' = a y' / (1+ay) 对方程两边求导并代点。"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D2",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="求隐函数在指定点处的导数值：",
                hint_zh=hint_zh,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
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
                hint_zh = "牢记二阶公式 d^2y/dx^2 = [d(y'_x)/dt] / x'(t)，切勿直接 y''(t)/x''(t)。"
                in_kind = "number"
                fmt_hint = "请输入最简分数或整数"
            elif variant == 1:
                x_t = a * sp.exp(t)
                y_t = b * sp.exp(2 * t) + c * t
                t0 = 0
                d1 = sp.diff(y_t, t) / sp.diff(x_t, t)
                ans = sp.simplify((sp.diff(d1, t) / sp.diff(x_t, t)).subs(t, t0))
                prompt_latex = rf"x = {sp.latex(x_t)},\; y = {sp.latex(y_t)},\; \left.\frac{{d^2y}}{{dx^2}}\right|_{{t=0}}"
                hint_zh = "先算 y'_x = y'(t)/x'(t)，再对 t 求导后除以 x'(t)。"
                in_kind = "number"
                fmt_hint = "请输入最简分数或整数"
            elif variant == 2:
                x_t = a * sp.cos(t)
                y_t = b * sp.sin(t)
                t0 = rng.choice([sp.pi / 4, sp.pi / 3, sp.pi / 6])
                d1 = sp.diff(y_t, t) / sp.diff(x_t, t)
                ans = sp.simplify((sp.diff(d1, t) / sp.diff(x_t, t)).subs(t, t0))
                prompt_latex = rf"x = {sp.latex(x_t)},\; y = {sp.latex(y_t)},\; \left.\frac{{d^2y}}{{dx^2}}\right|_{{t={sp.latex(t0)}}}"
                hint_zh = "求出 y'_x = -(b/a) cot(t) 后对 t 求导并再除以 x'(t) = -a sin(t)。"
                in_kind = "expr"
                fmt_hint = "请输入精确数值或根式表达式"
            else:
                k = rng.randint(1, 4)
                x_t = a * t + k
                y_t = b * t**3 + c * t**2
                d1 = sp.diff(y_t, t) / sp.diff(x_t, t)
                ans = sp.simplify(sp.diff(d1, t) / sp.diff(x_t, t))
                prompt_latex = rf"x = {sp.latex(x_t)},\; y = {sp.latex(y_t)},\; \frac{{d^2y}}{{dx^2}}"
                hint_zh = "先求 y'_x，再对 t 求导并除以 x'(t) = a。"
                in_kind = "expr"
                fmt_hint = "请输入关于参数 t 的表达式"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D2",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="求下列参数方程的二阶导数：",
                hint_zh=hint_zh,
                input_kind=in_kind,  # type: ignore[arg-type]
                expected_format_hint_zh=fmt_hint,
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
                deriv = sp.simplify(sp.diff(expr, x))
                ans_val = sp.simplify(deriv.subs(x, 1))
                prompt_latex = rf"f(x) = x^{{{a if a != 1 else ''}x + {b}}},\; f'(1)"
                hint_zh = "取对数 ln f(x) = (ax+b) ln x 两边求导，或化为 e^{(ax+b) ln x} 再代入 x=1。"
                ans = ans_val
                in_kind = "number"
                fmt_hint = "请输入整数或最简分数"
            elif variant == 1:
                k = rng.randint(2, 9)
                expr = (x / sp.Integer(k)) ** (a * x + b)
                deriv = sp.simplify(sp.diff(expr, x))
                ans = sp.simplify(deriv.subs(x, k))
                prompt_latex = rf"f(x) = \left(\frac{{x}}{{{k}}}\right)^{{{a if a != 1 else ''}x + {b}}},\; f'({k})"
                hint_zh = "用对数求导法求出 f'(x) 后代入 x=k（此时 ln(x/k) = 0 大幅化简）。"
                in_kind = "number"
                fmt_hint = "请输入最简分数或整数"
            else:
                expr = (1 + a * x) ** (sp.Integer(b) / x)
                # At x -> 0 or symbolic at x=1? Better: evaluate f'(x) for rational product!
                p = rng.randint(1, 4)
                q = rng.randint(1, 4)
                r = rng.randint(1, 4)
                d = rng.randint(2, 5)
                expr_p = ((x + a) ** p * (x + b) ** q) / ((x + c) ** r)
                deriv_p = sp.simplify(sp.diff(expr_p, x).subs(x, d))
                ans = deriv_p
                prompt_latex = rf"f(x) = \frac{{(x+{a})^{{{p}}}(x+{b})^{{{q}}}}}{{(x+{c})^{{{r}}}}},\; f'({d})"
                hint_zh = "先取对数化为加减形式 p ln(x+a) + q ln(x+b) - r ln(x+c)，再求导代入。"
                in_kind = "number"
                fmt_hint = "请输入最简分数或整数"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D2",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="利用对数求导法计算下列导数值：",
                hint_zh=hint_zh,
                input_kind=in_kind,  # type: ignore[arg-type]
                expected_format_hint_zh=fmt_hint,
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_implicit_diff",
                subject_id="u_calc",
                primary_misconception_code="uc_log_diff_power_base_mix",
            )
            return prob, (ans,)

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
                hint_zh = "套用莱布尼茨公式对 u(x)=多项式 求 0, 1, 2 阶导数即可（3阶及以上为0）。"
                in_kind = "number"
                fmt_hint = "请输入整数"
            elif variant == 1:
                n = rng.randint(4, 7)
                poly = a * x**2 + b * x + c
                expr = poly * sp.sin(k * x)
                ans = sp.simplify(sp.diff(expr, x, n).subs(x, 0))
                prompt_latex = rf"f(x) = ({sp.latex(poly)})\sin({k}x),\; f^{{({n})}}(0)"
                hint_zh = "用莱布尼茨公式展开到 u''(x)，注意 sin(kx) 在 x=0 的高阶导周期。"
                in_kind = "number"
                fmt_hint = "请输入整数"
            else:
                n = rng.randint(3, 6)
                poly = a * x + b
                expr = poly * sp.exp(k * x)
                ans = sp.factor(sp.diff(expr, x, n))
                prompt_latex = rf"f(x) = ({sp.latex(poly)})e^{{{k if abs(k) != 1 else ('-' if k == -1 else '')}x}},\; f^{{({n})}}(x)"
                hint_zh = "使用莱布尼茨公式展开 (uv)^{(n)} = u v^{(n)} + n u' v^{(n-1)}。"
                in_kind = "expr"
                fmt_hint = "请输入关于 x 的表达式"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D2",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="运用莱布尼茨高阶导数公式计算：",
                hint_zh=hint_zh,
                input_kind=in_kind,  # type: ignore[arg-type]
                expected_format_hint_zh=fmt_hint,
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_leibniz_deriv",
                subject_id="u_calc",
                primary_misconception_code="uc_leibniz_binom_miss",
            )
            return prob, (ans,)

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
                hint_zh = "利用导数定义拆分差商并核对增量系数 (a - (-b)) / c。"
            elif variant == 1:
                x0 = rng.randint(1, 5)
                # f(x) = |x - x0| * (a*x + b) -> f'_+(x0) = a*x0 + b
                ans = sp.Integer(a * x0 + b)
                prompt_latex = rf"f(x) = |x - {x0}|({a if a != 1 else ''}x + {b}),\; f'_+({x0})"
                hint_zh = "在 x > x0 一侧去掉绝对值号后用右导数定义求极限。"
            else:
                # Continuity + differentiability at x=0:
                # f(x) = a*x^2 + k*x + c (x>=0), c*cos(b*x) + d*x (x<0); match f'_+(0)=f'_-(0) -> k = d
                d_val = rng.choice([i for i in range(-7, 8) if i != 0])
                ans = sp.Integer(d_val)
                prompt_latex = rf"f(x)=\begin{{cases}}{a}x^2+kx+{c},&x\ge 0\\{c}\cos({b}x){'+' if d_val > 0 else '-'}{abs(d_val)}x,&x<0\end{{cases}}\text{{ 在 }}x=0\text{{ 可导}}, k"
                hint_zh = "分段点可导需左右极限连续且左右导数相等：f'_+(0) = f'_-(0)。"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D2",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="根据导数定义与分段可导条件求解：",
                hint_zh=hint_zh,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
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
