"""Domain D5 generators: Multivariable Calculus & ODEs (levels 193-224, 4 generators)."""

from __future__ import annotations

import random
from typing import Any

from ..base import CalcLevelSpec, CalcProblem
from ..ugly_filter import UglyNumberFilter, generate_with_filter


class MvChainPartialGenerator:
    generator_id = "mv_chain_partial"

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
            variant = ((level.level_no - 193) % 8 + rng.randint(0, 1)) % 4
            x, y, z = sp.symbols("x y z", real=True)
            a = rng.randint(1, 5)
            b = rng.choice([i for i in range(-5, 6) if i != 0])
            c = rng.randint(1, 5)
            d = rng.choice([i for i in range(-4, 5) if i != 0])

            if variant == 0:
                x0 = rng.randint(1, 3)
                y0 = rng.randint(1, 3)
                f = a * x**2 * y + b * x * y**2 + c * (x + y) ** 2
                ans = sp.simplify(sp.diff(f, x, y).subs({x: x0, y: y0}))
                prompt_latex = rf"z = {sp.latex(f)},\; \left.\frac{{\partial^2 z}}{{\partial x \partial y}}\right|_{{({x0},{y0})}}"
                hint_zh = "先固定 y 对 x 求偏导，再对结果求关于 y 的偏导。"
                hint_en = "Differentiate with respect to x first, keeping y fixed. Differentiate that result with respect to y."
            elif variant == 1:
                x0 = rng.randint(1, 3)
                y0 = rng.randint(0, 2)
                u, v = sp.symbols("u v", real=True)
                f_uv = u**2 + a * u * v + b * v**2
                u_expr = c * x + d * y
                v_expr = x - y
                comp = f_uv.subs({u: u_expr, v: v_expr})
                ans = sp.simplify(sp.diff(comp, x, y).subs({x: x0, y: y0}))
                prompt_latex = rf"z = u^2 + {a}uv {'+' if b > 0 else '-'} {abs(b)}v^2,\; u = {sp.latex(u_expr)},\; v = x - y,\; \left.\frac{{\partial^2 z}}{{\partial x \partial y}}\right|_{{({x0},{y0})}}"
                hint_zh = "画出从 x 到因变量的两条路径，再对得到的式子求偏导。"
                hint_en = "Draw both dependency paths from x before applying the chain rule a second time."
            elif variant == 2:
                # Implicit F(x, y, z) = a*x^2 + b*y^2 + c*z^2 + d*x*y*z = rhs at (1, 1, 1)
                x0, y0, z0 = 1, 1, 1
                F = a * x**2 + b * y**2 + c * z**2 + d * x * y * z
                Fz = sp.diff(F, z).subs({x: x0, y: y0, z: z0})
                if Fz == 0:
                    c += 2
                    F = a * x**2 + b * y**2 + c * z**2 + d * x * y * z
                    Fz = sp.diff(F, z).subs({x: x0, y: y0, z: z0})
                rhs = int(F.subs({x: x0, y: y0, z: z0}))
                ans = sp.Rational(-int(sp.diff(F, x).subs({x: x0, y: y0, z: z0})), int(Fz))
                prompt_latex = rf"{sp.latex(F)} = {rhs},\; \left.\frac{{\partial z}}{{\partial x}}\right|_{{(1,1,1)}}"
                hint_zh = "固定 y，把 z 看成 x 的函数。求导后检查 z 的导数前的系数是否非零。"
                hint_en = "Treat z as a function of x while holding y fixed. Check that its coefficient is nonzero."
            else:
                # Abstract z = f(a*x + b*y, c*x*y) given f'_1 = p, f'_2 = q at (x0, y0)
                x0 = rng.randint(1, 3)
                y0 = rng.randint(1, 3)
                p_val = rng.choice([i for i in range(-4, 5) if i != 0])
                q_val = rng.choice([i for i in range(-4, 5) if i != 0])
                ans = sp.Integer(a * p_val + c * y0 * q_val)
                prompt_latex = rf"z = f({a}x {'+' if b > 0 else '-'} {abs(b)}y, {c}xy),\; f'_1={p_val},\; f'_2={q_val},\quad (x,y)=({x0},{y0}),\; \frac{{\partial z}}{{\partial x}}"
                hint_zh = "沿两个中间变量分别追踪变化，把两条路径的贡献相加。"
                hint_en = "Trace the two paths through the arguments of the function and add their contributions."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D5",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="计算下列多元函数（复合/隐函数）偏导数值：",
                prompt_en="Find the indicated partial derivative.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
                expected_format_hint_en="Enter an integer or a reduced fraction.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_implicit_jacobian",
                subject_id="u_calc",
                primary_misconception_code="uc_partial_var_not_fixed",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class MvDoubleIntSwapPolarGenerator:
    generator_id = "mv_double_int_swap_polar"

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
            variant = ((level.level_no - 201) % 8 + rng.randint(0, 1)) % 4
            x, y, r = sp.symbols("x y r", real=True)
            a = rng.randint(1, 5)
            b = rng.randint(1, 5)
            c = rng.randint(1, 4)

            if variant == 0:
                # Triangular region 0 <= x <= a, 0 <= y <= b*x
                integrand = c * x + y
                ans = sp.integrate(sp.integrate(integrand, (y, 0, b * x)), (x, 0, a))
                prompt_latex = rf"\iint_{{D}} ({sp.latex(integrand)})\,dx\,dy,\; D: 0\le x\le {a},\; 0\le y\le {b if b != 1 else ''}x"
                hint_zh = "画出三角形区域，固定 x 后读出竖直切片的范围。"
                hint_en = "Sketch the triangular region and find the vertical extent of a slice at fixed x."
            elif variant == 1:
                # Polar disk x^2 + y^2 <= R^2
                R = rng.randint(1, 4)
                integrand = a + b * (x**2 + y**2)
                ans = sp.integrate(sp.integrate((a + b * r**2) * r, (r, 0, R)), (sp.Symbol("t"), 0, 2 * sp.pi))
                prompt_latex = rf"\iint_{{x^2+y^2 \le {R**2}}} ({sp.latex(integrand)})\,dx\,dy"
                hint_zh = "试用极坐标，检查面积微元里多出的因子。"
                hint_en = "Try polar coordinates and check the extra factor in the area element."
            elif variant == 2:
                # Swap order: \int_0^a dy \int_y^a k e^{x^2} dx = k/2 * (e^{a^2} - 1)
                a_lim = rng.randint(1, 3)
                k = rng.randint(1, 6)
                ans = sp.Rational(k, 2) * (sp.exp(a_lim**2) - 1)
                prompt_latex = rf"\int_{{0}}^{{{a_lim}}} dy \int_{{y}}^{{{a_lim}}} {k if k != 1 else ''}e^{{x^2}}\,dx"
                hint_zh = "交换积分次序后，看看内层积分能否提供一个 x 因子。"
                hint_en = "Reverse the order of integration. Look for a factor of x after evaluating the inner integral."
            else:
                # First-quadrant annulus r1 <= sqrt(x^2+y^2) <= r2
                r1 = rng.randint(1, 2)
                r2 = r1 + rng.randint(1, 3)
                ans = sp.Rational(c, 6) * sp.pi * (r2**3 - r1**3)
                prompt_latex = rf"\iint_{{D}} {c if c != 1 else ''}\sqrt{{x^2+y^2}}\,dx\,dy,\; D: {r1**2}\le x^2+y^2\le {r2**2},\; x\ge 0,y\ge 0"
                hint_zh = "先确定扇形的半径范围和张角，再写出极坐标下的面积微元。"
                hint_en = "Identify the radial bounds and the angle of the sector. Include the area element."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D5",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="计算下列二重积分（注意极坐标因子 r 或交换积分次序）：",
                prompt_en="Evaluate the double integral. Check the region and the area element.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="expr",
                expected_format_hint_zh="请输入最简分数、整数或含 pi/e 的精确值",
                expected_format_hint_en="Give an exact value, using pi or e if needed.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_multiple_integral",
                subject_id="u_calc",
                primary_misconception_code="uc_double_int_polar_r",
            )
            return prob, (ans,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class OdeFirstLinearBernoulliGenerator:
    generator_id = "ode_first_linear_bernoulli"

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
            is_bernoulli = level.atlas_kc_id == "u_calc.u07.t05.s1" or level.level_no >= 213
            x = sp.Symbol("x", real=True)
            C = sp.Symbol("C", real=True)

            if not is_bernoulli:
                variant = ((level.level_no - 209) + rng.randint(0, 1)) % 3
                a = rng.choice([i for i in range(-4, 5) if i != 0])
                p = rng.choice([i for i in range(-4, 5) if i != 0])
                q = rng.choice([i for i in range(-4, 5) if i != 0])
                if variant == 0:
                    # y' + a y = Q(x) where y_p = p*x + q -> Q(x) = p + a*(p*x + q)
                    y_p = p * x + q
                    Q_x = sp.expand(sp.diff(y_p, x) + a * y_p)
                    y_gen = C * sp.exp(-a * x) + y_p
                    a_s = f"+ {a}y" if a > 0 else f"- {-a}y"
                    prompt_latex = rf"y' {a_s} = {sp.latex(Q_x)}"
                    hint_zh = "从未知函数的系数出发，找能把左边合成乘积导数的积分因子。"
                    hint_en = (
                        "Find the integrating factor from the coefficient of the unknown function."
                    )
                    exp_tex = rf"y = {sp.latex(y_gen)}"
                    ode_ctx = {"ode_kind": "first_linear", "P": sp.latex(a), "Q": sp.latex(Q_x), "require_C": True}
                    in_kind = "equation"
                    fmt_hint = "请输入通解 y = ...（含任意常数 C）"
                    fmt_hint_en = "Write y = … and include an arbitrary constant C."
                elif variant == 1:
                    # Variable coeff: y' + (k/x) y = c x^m where y_p = b x^{m+1}
                    k = rng.randint(1, 3)
                    m = rng.randint(1, 3)
                    b = rng.choice([i for i in range(-3, 4) if i != 0])
                    c_rhs = b * (m + 1 + k)
                    y_gen = C * x ** (-k) + b * x ** (m + 1)
                    Q_x = c_rhs * x**m
                    prompt_latex = rf"y' + \frac{{{k}}}{{x}}y = {sp.latex(Q_x)}\; (x>0)"
                    hint_zh = "试着乘上 x 的一个幂，让左边成为乘积的导数。"
                    hint_en = (
                        "Look for a power of x that turns the left side into a product derivative."
                    )
                    exp_tex = rf"y = {sp.latex(y_gen)}"
                    ode_ctx = {"ode_kind": "first_linear", "P": f"{k}/x", "Q": sp.latex(Q_x), "require_C": True}
                    in_kind = "equation"
                    fmt_hint = "请输入通解 y = ...（含任意常数 C）"
                    fmt_hint_en = "Write y = … and include an arbitrary constant C."
                else:
                    # IVP: y' + a y = k e^{b x}, y(0) = y0 -> clean specific value y(x) or y(1)? General sol y(x)!
                    # Let's make IVP cleanly return y(x) = ... without C, OR general sol.
                    # Wait: SPEC §6.2 says "Missing +C on D3 indefinite integrals or D5 ODE general solutions -> uc_indef_const_c_missing"
                    # Keeping all general solutions with C ensures +C is consistently required!
                    k = rng.choice([i for i in range(-4, 5) if i != 0])
                    b = rng.choice([i for i in range(-3, 4) if i != 0 and i != -a])
                    y_p = sp.Rational(k, a + b) * sp.exp(b * x)
                    Q_x = k * sp.exp(b * x)
                    y_gen = C * sp.exp(-a * x) + y_p
                    a_s = f"+ {a}y" if a > 0 else f"- {-a}y"
                    prompt_latex = rf"y' {a_s} = {sp.latex(Q_x)}"
                    hint_zh = "试用指数函数作为积分因子，再检查它与右边相乘后指数怎样变化。"
                    hint_en = "Use an exponential integrating factor. Check the exponent after multiplying it into the right side."
                    exp_tex = rf"y = {sp.latex(y_gen)}"
                    ode_ctx = {"ode_kind": "first_linear", "P": sp.latex(a), "Q": sp.latex(Q_x), "require_C": True}
                    in_kind = "equation"
                    fmt_hint = "请输入通解 y = ...（含任意常数 C）"
                    fmt_hint_en = "Write y = … and include an arbitrary constant C."
            else:
                # Bernoulli: y' + P(x) y = Q(x) y^n -> z = y^{1-n}
                n = rng.choice([2, 3])
                a = rng.choice([i for i in range(-3, 4) if i != 0])
                b = rng.choice([i for i in range(-4, 5) if i != 0])
                # z' + (1-n)*P*z = (1-n)*Q
                # Pick P = a, z_p = b => Q = a * b
                # So y' + a y = (a*b) y^n => z = y^{1-n} = C e^{(n-1)*a*x} + b
                P_val = a
                Q_val = a * b
                y_gen = (C * sp.exp((n - 1) * a * x) + b) ** sp.Rational(1, 1 - n)
                a_s = f"+ {a}y" if a > 0 else f"- {-a}y"
                prompt_latex = rf"y' {a_s} = {Q_val}y^{{{n}}}"
                hint_zh = "先单独检查零解。对非零解试作幂次代换，把方程化成线性方程。"
                hint_en = "Check the zero solution separately. For nonzero solutions, try a power substitution to obtain a linear equation."
                exp_tex = rf"y = {sp.latex(y_gen)}"
                ode_ctx = {"ode_kind": "bernoulli", "P": str(P_val), "Q": str(Q_val), "n": n, "require_C": True}
                in_kind = "equation"
                fmt_hint = "请输入通解 y = ...（或隐式通解，含常数 C）"
                fmt_hint_en = "Give an explicit or implicit solution with an arbitrary constant C."

            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D5",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="求下列一阶微分方程的通解：",
                prompt_en="Find the general solution of this first-order differential equation.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind=in_kind,  # type: ignore[arg-type]
                expected_format_hint_zh=fmt_hint,
                expected_format_hint_en=fmt_hint_en,
                expected_answer=exp_tex,
                expected_latex=exp_tex,
                checker="check_ode_substitution",
                subject_id="u_calc",
                primary_misconception_code="uc_indef_const_c_missing",
                problem_context=ode_ctx,
            )
            return prob, (y_gen,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class OdeSecondConstCoeffGenerator:
    generator_id = "ode_second_const_coeff"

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
            variant = ((level.level_no - 217) % 8 + rng.randint(0, 3)) % 4
            x = sp.Symbol("x", real=True)
            C1, C2 = sp.symbols("C_1 C_2", real=True)

            if variant == 0:
                # Distinct real roots r1 != r2, homogeneous
                r1 = rng.choice([i for i in range(-6, 7) if i != 0])
                r2 = rng.choice([i for i in range(-6, 7) if i != 0 and i != r1])
                p = -(r1 + r2)
                q = r1 * r2
                y_gen = C1 * sp.exp(r1 * x) + C2 * sp.exp(r2 * x)
                p_s = "" if p == 0 else (f"+ {p if p != 1 else ''}y'" if p > 0 else f"- {-p if p != -1 else ''}y'")
                q_s = f"+ {q if q != 1 else ''}y" if q > 0 else f"- {-q if q != -1 else ''}y"
                prompt_latex = rf"y'' {p_s} {q_s} = 0"
                hint_zh = "找出两个不同的特征根，给它们对应的解各留一个独立常数。"
                hint_en = "Find the two distinct characteristic roots and associate a separate constant with each."
                ode_ctx = {"ode_kind": "second_const", "p": p, "q": q, "rhs": "0", "require_C": True}
            elif variant == 1:
                # Repeated real root r1 == r2
                r = rng.choice([i for i in range(-7, 8) if i != 0])
                p = -2 * r
                q = r * r
                y_gen = (C1 + C2 * x) * sp.exp(r * x)
                p_s = f"+ {p}y'" if p > 0 else f"- {-p}y'"
                q_s = f"+ {q}y" if q > 0 else f"- {-q}y"
                prompt_latex = rf"y'' {p_s} {q_s} = 0"
                hint_zh = "重根也需要两个线性无关的解，试试将已有的解乘以 x。"
                hint_en = "A repeated root requires two independent solutions. Check whether multiplying by x supplies the second."
                ode_ctx = {"ode_kind": "second_const", "p": p, "q": q, "rhs": "0", "require_C": True}
            elif variant == 2:
                # Complex conjugate roots alpha +/- beta i
                alpha = rng.choice([-4, -3, -2, -1, 0, 1, 2, 3, 4])
                beta = rng.randint(1, 6)
                p = -2 * alpha
                q = alpha**2 + beta**2
                y_gen = sp.exp(alpha * x) * (C1 * sp.cos(beta * x) + C2 * sp.sin(beta * x))
                p_s = "" if p == 0 else (f"+ {p}y'" if p > 0 else f"- {-p}y'")
                q_s = f"+ {q if q != 1 else ''}y"
                prompt_latex = rf"y'' {p_s} {q_s} = 0"
                hint_zh = "把共轭根的实部和虚部分开，分别看它们如何影响振幅和频率。"
                hint_en = "Separate the real and imaginary parts of the characteristic roots to find the envelope and frequency."
                ode_ctx = {"ode_kind": "second_const", "p": p, "q": q, "rhs": "0", "require_C": True}
            else:
                # Nonhomogeneous with distinct roots + clean e^{k x} particular solution
                r1 = rng.choice([-3, -2, -1, 1, 2])
                r2 = rng.choice([i for i in (-3, -2, -1, 1, 2, 3) if i != r1])
                k = rng.choice([i for i in (-2, -1, 1, 2, 3) if i not in (r1, r2)])
                A = rng.choice([-3, -2, -1, 1, 2, 3])
                p = -(r1 + r2)
                q = r1 * r2
                y_p = A * sp.exp(k * x)
                rhs = sp.expand(sp.diff(y_p, x, 2) + p * sp.diff(y_p, x) + q * y_p)
                y_gen = C1 * sp.exp(r1 * x) + C2 * sp.exp(r2 * x) + y_p
                p_s = "" if p == 0 else (f"+ {p if p != 1 else ''}y'" if p > 0 else f"- {-p if p != -1 else ''}y'")
                q_s = f"+ {q if q != 1 else ''}y" if q > 0 else f"- {-q if q != -1 else ''}y"
                prompt_latex = rf"y'' {p_s} {q_s} = {sp.latex(rhs)}"
                hint_zh = "先求齐次方程的通解，再照着右边的函数形式试一个特解。"
                hint_en = "Solve the homogeneous equation first, then test a particular solution with the same form as the forcing term."
                ode_ctx = {"ode_kind": "second_const", "p": p, "q": q, "rhs": sp.latex(rhs), "require_C": True}

            exp_tex = rf"y = {sp.latex(y_gen)}"
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D5",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="求下列二阶常系数线性微分方程的通解（用 C_1, C_2 表示任意常数）：",
                prompt_en="Find the general solution. Use two arbitrary constants.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="equation",
                expected_format_hint_zh="请输入通解 y = ...（含 C_1, C_2）",
                expected_format_hint_en="Write y = … using C_1 and C_2.",
                expected_answer=exp_tex,
                expected_latex=exp_tex,
                checker="check_ode_char_roots",
                subject_id="u_calc",
                primary_misconception_code="uc_ode_char_root_mult",
                problem_context=ode_ctx,
            )
            return prob, (y_gen,)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


D5_GENERATORS = (
    MvChainPartialGenerator(),
    MvDoubleIntSwapPolarGenerator(),
    OdeFirstLinearBernoulliGenerator(),
    OdeSecondConstCoeffGenerator(),
)
