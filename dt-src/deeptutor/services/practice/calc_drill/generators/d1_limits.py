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
                hint_zh = "分子分母同乘共轭根式进行有理化消去零因子 x。"
            elif variant == 1:
                ans = sp.Rational(b, 2 * a)
                a2 = a * a
                b_str = f"+ {b}x" if b > 0 else f"- {-b}x"
                d_str = f"+ {d}" if d > 0 else f"- {-d}"
                prompt_latex = rf"\lim_{{x \to +\infty}} \left(\sqrt{{{a2 if a2 != 1 else ''}x^2 {b_str} {d_str}}} - {a if a != 1 else ''}x\right)"
                hint_zh = "将无穷减无穷型通分有理化后上下同除 x。"
            elif variant == 2:
                if b + d == 0:
                    d = d + 1 if d != -1 else 2
                ans = sp.Rational(b + d, 2 * a * c)
                a2 = a * a
                p1 = f"{a2} + {b}x" if b > 0 else f"{a2} - {-b}x"
                p2 = f"{a2} - {d}x" if d > 0 else f"{a2} + {-d}x"
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\sqrt{{{p1}}} - \sqrt{{{p2}}}}}{{{c if c != 1 else ''}x}}"
                hint_zh = "利用平方差共轭因子同时消去两个平方根。"
            else:
                ans = sp.Rational(b, 3 * a * a * c)
                a3 = a * a * a
                p1 = f"{a3} + {b}x" if b > 0 else f"{a3} - {-b}x"
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\sqrt[3]{{{p1}}} - {a}}}{{{c if c != 1 else ''}x}}"
                hint_zh = "利用立方差公式 u^3 - v^3 = (u - v)(u^2 + uv + v^2) 有理化。"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="计算下列极限的值：",
                hint_zh=hint_zh,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数（例如 3/4 或 -2）",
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
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\sin({a}x)\tan({b}x)}}{{{c if c != 1 else ''}x^2}}"
                hint_zh = "乘除因子中可使用 sin(u) ~ u 与 tan(u) ~ u。"
            elif variant == 1:
                ans = sp.Rational(a * b * b, 2 * c)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\left(e^{{{a}x}} - 1\right)\left(1 - \cos({b}x)\right)}}{{{c if c != 1 else ''}x^3}}"
                hint_zh = "注意 1 - cos(bx) ~ (bx)^2 / 2 且 e^(ax) - 1 ~ ax。"
            elif variant == 2:
                p = rng.randint(2, 5)
                ans = sp.Rational(2 * p * a, b * b)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{(1 + {a}x^2)^{{{p}}} - 1}}{{1 - \cos({b}x)}}"
                hint_zh = "利用 (1 + u)^p - 1 ~ pu 与 1 - cos(u) ~ u^2 / 2。"
            else:
                ans = sp.Rational(a * b, c * d)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\arcsin({a}x)\ln(1 + {b}x)}}{{\arctan({c}x)\left(e^{{{d}x}} - 1\right)}}"
                hint_zh = "因子全部为乘除关系，逐项用等价无穷小替换即可。"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="利用等价无穷小替换求极限：",
                hint_zh=hint_zh,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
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
                hint_zh = "验证 0/0 型后连续洛必达两次，注意分子导数系数。"
            elif variant == 1:
                ans = sp.Rational(a ** 3, 6 * c)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{{a if a != 1 else ''}x - \sin({a}x)}}{{{c if c != 1 else ''}x^3}}"
                hint_zh = "先确认 0/0 型，洛必达一次后可结合等价无穷小 sin u ~ u 提速。"
            elif variant == 2:
                ans = sp.Rational(-a * a, 2 * c)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\ln(\cos({a}x))}}{{{c if c != 1 else ''}x^2}}"
                hint_zh = "洛必达求导后注意对数复合求导链式法则并提取非零 cos(ax) 因子。"
            else:
                ans = sp.Rational(b * b, 2 * c)
                prompt_latex = rf"\lim_{{x \to {a}}} \frac{{e^{{{b}(x - {a})}} - 1 - {b}(x - {a})}}{{{c if c != 1 else ''}(x - {a})^2}}"
                hint_zh = "令 t = x - a 或直接对 x 连续洛必达两次。"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="用洛必达法则（结合非零因子提纯）求极限：",
                hint_zh=hint_zh,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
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
                ans = sp.Rational(a ** 3, 2 * c)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\tan({a}x) - \sin({a}x)}}{{{c if c != 1 else ''}x^3}}"
                hint_zh = "加减项严禁直接等价为 x-x=0！需展开到 x^3 同阶项。"
            elif variant == 1:
                ans = sp.Rational(a ** 3, 6 * c)
                a2 = sp.Rational(a * a, 2)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{e^{{{a}x}} - 1 - {a}x - {sp.latex(a2)}x^2}}{{{c if c != 1 else ''}x^3}}"
                hint_zh = "对 e^(ax) 展开至 x^3 项后再与前两项相消。"
            elif variant == 2:
                ans = sp.Rational(a ** 4, 24 * c)
                a2 = sp.Rational(a * a, 2)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\cos({a}x) - 1 + {sp.latex(a2)}x^2}}{{{c if c != 1 else ''}x^4}}"
                hint_zh = "将 cos(ax) 展开至 x^4 项以匹配分母阶数。"
            else:
                ans = sp.Rational(-a ** 3 + 6 * b, 6 * c)
                if ans == 0:
                    b += 1
                    ans = sp.Rational(-a ** 3 + 6 * b, 6 * c)
                prompt_latex = rf"\lim_{{x \to 0}} \frac{{\sin({a}x) - {a}x + {b}x^3}}{{{c if c != 1 else ''}x^3}}"
                hint_zh = "将 sin(ax) 展开至 x^3 项后再合并同类项。"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="运用“上下同阶”泰勒展开求解极限：",
                hint_zh=hint_zh,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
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
                hint_zh = "使用 1^∞ 模板 exp(lim (u - 1) * v)。"
            elif variant == 1:
                if a == d:
                    d = a + 1
                exp_val = sp.Integer((a - d) * b)
                a_s = f"+ {a}x" if a > 0 else f"- {-a}x"
                prompt_latex = rf"\lim_{{x \to 0}} \left(\frac{{1 {a_s}}}{{1 + {d}x}}\right)^{{\frac{{{b}}}{{x}}}}"
                hint_zh = "先算 (u - 1) 并化简分母为 1 + dx，再乘以 b/x 求极限。"
            elif variant == 2:
                exp_val = sp.Rational(-a * a * b, 2)
                prompt_latex = rf"\lim_{{x \to 0}} \left(\cos({abs(a)}x)\right)^{{\frac{{{b}}}{{x^2}}}}"
                hint_zh = "将 cos(ax) - 1 等价替换或展开为 -(ax)^2 / 2 再乘幂指数。"
            else:
                if a + d == 0:
                    d += 1
                exp_val = sp.Integer((a + d) * b)
                prompt_latex = rf"\lim_{{x \to 0}} \left(e^{{{a}x}} + {d}x\right)^{{\frac{{{b}}}{{x}}}}"
                hint_zh = "底数减 1 得 (e^(ax) - 1) + dx ~ (a + d)x，再乘以 b/x。"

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
                hint_zh=hint_zh,
                input_kind="expr",
                expected_format_hint_zh="请输入含 e 的幂次表达式（例如 e^6 或 e^{-2/3}）",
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
                hint_zh = "令 x_k = k/n, dx = 1/n，转化为 [0, 1] 上的定积分。"
            elif variant == 1:
                ans = sp.Rational(a, c) * sp.log(sp.Rational(b + c, b))
                prompt_latex = rf"\lim_{{n \to \infty}} \sum_{{k=1}}^{{n}} \frac{{{a}}}{{{b if b != 1 else ''}n + {c if c != 1 else ''}k}}"
                hint_zh = "分子分母同除 n，凑出 dx = 1/n 后化为 int_0^1 a/(b+cx) dx。"
            elif variant == 2:
                ans = (sp.exp(a) - 1) / sp.Integer(a) * sp.Integer(b)
                prompt_latex = rf"\lim_{{n \to \infty}} \frac{{{b}}}{{n}} \sum_{{k=1}}^{{n}} e^{{\frac{{{a if a != 1 else ''}k}}{{n}}}}"
                hint_zh = "化为 [0, 1] 上对 b e^(ax) 的定积分。"
            else:
                ans = sp.Rational(a, b) * sp.atan(b)
                b2 = b * b
                prompt_latex = rf"\lim_{{n \to \infty}} \sum_{{k=1}}^{{n}} \frac{{{a if a != 1 else ''}n}}{{n^2 + {b2 if b2 != 1 else ''}k^2}}"
                hint_zh = "上下同除 n^2，化为 int_0^1 a / (1 + (bx)^2) dx。"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="利用定积分定义求下列 n 项和式的极限：",
                hint_zh=hint_zh,
                input_kind="expr",
                expected_format_hint_zh="请输入精确数或含 ln/arctan/e 的表达式",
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
                prompt_latex = rf"\lim_{{n \to \infty}} \left({a}^n + {b}^n + {c}^n\right)^{{\frac{{1}}{{n}}}}"
                hint_zh = "提取最大底数项 c^n 到根号外，对剩余项用夹逼准则。"
            elif variant == 1:
                a = rng.randint(1, 9)
                b = rng.randint(1, 9)
                c = rng.randint(1, 9)
                d = rng.randint(1, 6)
                ans = sp.Rational(a, d)
                prompt_latex = rf"\lim_{{n \to \infty}} \sum_{{k=1}}^{{n}} \frac{{{a if a != 1 else ''}n + {b}}}{{{d if d != 1 else ''}n^2 + {c if c != 1 else ''}k}}"
                hint_zh = "将分母放缩为最小项 dn^2+c 与最大项 dn^2+cn，两端极限一致。"
            elif variant == 2:
                a = rng.randint(1, 7)
                b = rng.randint(2, 11)
                c = rng.randint(1, 6)
                ans = sp.Rational(a * b, c)
                prompt_latex = rf"\lim_{{x \to 0^+}} \frac{{{a if a != 1 else ''}x \left\lfloor \frac{{{b}}}{{x}} \right\rfloor}}{{{c if c != 1 else ''}}}"
                hint_zh = "利用取整不等式 b/x - 1 < floor(b/x) <= b/x 进行夹逼。"
            else:
                a = rng.randint(1, 10)
                b = rng.randint(1, 9)
                c = rng.randint(1, 8)
                d = rng.randint(1, 7)
                k = rng.randint(1, 9)
                ans = sp.Rational(a, d)
                prompt_latex = rf"\lim_{{n \to \infty}} \frac{{{a if a != 1 else ''}n^2 + {b}\sin({c}n)}}{{{d if d != 1 else ''}n^2 + {k}}}"
                hint_zh = "利用 |sin(cn)| <= 1 夹逼，抓主部 n^2 系数比。"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="利用夹逼准则或放缩法求极限：",
                hint_zh=hint_zh,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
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
                hint_zh = "先证数列单调有界，再由 L = sqrt(c + aL) 解出正不动点。"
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
                hint_zh = "构造等比数列 x_{n+1} - L = (a/c)(x_n - L)，注意 |a/c| < 1。"
            else:
                L = rng.randint(2, 12)
                x1 = rng.randint(1, 15)
                if x1 == L:
                    x1 = L + 2
                ans = sp.Integer(L)
                prompt_latex = rf"x_1 = {x1},\; x_{{n+1}} = \frac{{1}}{{2}}\left(x_n + \frac{{{L * L}}}{{x_n}}\right),\; \lim_{{n \to \infty}} x_n"
                hint_zh = "由均值不等式知 x_n >= L (n >= 2) 且单调递减，正不动点为 sqrt(L^2)。"

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D1",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="证明递推数列收敛并求其极限：",
                hint_zh=hint_zh,
                input_kind="number",
                expected_format_hint_zh="请输入最简分数或整数",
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
