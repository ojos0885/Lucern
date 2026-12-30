"""Per-KC parameterized STEM templates for ``j_math``."""

from __future__ import annotations

from fractions import Fraction
import math
import random

from . import KcSpecFn, KcTemplateSpec, fmt_frac, kc_spec


def _math_choices(
    *,
    stem_zh: str,
    stem_en: str,
    choices: tuple[str, str, str, str],
    explanation_zh: str,
    explanation_en: str,
    misc_codes: tuple[str, str, str],
    steps_zh: tuple[str, ...] = (),
) -> KcTemplateSpec:
    """Use the same four mathematical expressions in both locales, with the key first."""
    key, *distractors = (f"${expr}$" for expr in choices)
    return kc_spec(
        stem_zh=stem_zh,
        stem_en=stem_en,
        correct_zh=key,
        correct_en=key,
        distractors_zh=distractors,
        distractors_en=distractors,
        explanation_zh=explanation_zh,
        explanation_en=explanation_en,
        misc_codes=misc_codes,
        steps_zh=steps_zh,
    )


def _jm_m1_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([-7, -5, -3])
    d = rng.choice([4, 6, 8])
    if unseen:
        # Unknown direction (left OR right of A) -> two possible points!
        return kc_spec(
            stem_zh=f"数轴上点 $A$ 表示的有理数为 ${a}$，点 $B$ 到点 $A$ 的距离为 ${d}$（方向未定），则点 $B$ 表示的数为：",
            stem_en=f"On a number line, point $A$ is at ${a}$. Point $B$ is ${d}$ units from $A$ (either side). Possible values for $B$:",
            correct_zh=f"${a + d}$ 或 ${a - d}$",
            correct_en=f"${a + d}$ or ${a - d}$",
            distractors_zh=[f"只有 ${a + d}$", f"只有 ${a - d}$", f"${-a + d}$ 或 ${-a - d}$"],
            distractors_en=[f"Only ${a + d}$", f"Only ${a - d}$", f"${-a + d}$ or ${-a - d}$"],
            explanation_zh=f"到点 $A$ 距离为 ${d}$ 包含左侧 ${a}-{d}={a - d}$ 与右侧 ${a}+{d}={a + d}$ 两种情况。",
            explanation_en=f"Distance ${d}$ from ${a}$ gives both ${a - d}$ and ${a + d}$.",
            misc_codes=("jm_neg_num_order", "jm_abs_neg_sign_drop", "sign_inversion"),
        )
    p1 = a + d
    p2 = a - d
    return kc_spec(
        stem_zh=f"数轴上点 $A$ 表示的有理数为 ${a}$，点 $B$ 与点 $A$ 的距离为 ${d}$，且点 $B$ 位于点 $A$ 的右侧，则点 $B$ 表示的数为：",
        stem_en=f"On a number line, point $A$ is at ${a}$. Point $B$ is ${d}$ units to the right of $A$. What number does $B$ represent?",
        correct_zh=f"${p1}$",
        correct_en=f"${p1}$",
        distractors_zh=[f"${p2}$", f"${-p1}$", f"${d}$"],
        distractors_en=[f"${p2}$", f"${-p1}$", f"${d}$"],
        explanation_zh=f"向右移动距离 ${d}$ 对应加 ${d}$，故点 $B$ 为 ${a}+{d}={p1}$。",
        explanation_en=f"Moving ${d}$ units to the right adds ${d}$, giving ${a}+{d}={p1}$.",
        misc_codes=("jm_neg_num_order", "jm_abs_neg_sign_drop", "sign_inversion"),
    )


def _jm_m1_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    c = rng.choice([2, 3])
    x = rng.choice([-6, -5, -4])
    ans = c - x
    if unseen:
        # Inverse solve: given |x - c| = ans and x < 0, find x!
        return kc_spec(
            stem_zh=f"已知负数 $x$ 满足绝对值方程 $|x - {c}| = {ans}$（$x < 0$），则 $x$ 的值为：",
            stem_en=f"Given negative $x$ satisfying $|x - {c}| = {ans}$, find $x$:",
            correct_zh=f"${x}$",
            correct_en=f"${x}$",
            distractors_zh=[f"${c + ans}$", f"${-x}$", f"${x - c}$"],
            distractors_en=[f"${c + ans}$", f"${-x}$", f"${x - c}$"],
            explanation_zh=f"由 $|x - {c}| = {ans}$ 得 $x - {c} = \\pm {ans}$；结合 $x < 0$ 舍去正根 ${c + ans}$，得 $x = {x}$。",
            explanation_en=f"$x - {c} = \\pm {ans}$; since $x < 0$, $x = {x}$.",
            misc_codes=("jm_abs_neg_sign_drop", "jm_neg_num_order", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"已知 $x = {x}$，化简并计算 $|x - {c}|$ 的值为：",
        stem_en=f"Given $x = {x}$, evaluate $|x - {c}|$:",
        correct_zh=f"${ans}$",
        correct_en=f"${ans}$",
        distractors_zh=[f"${-ans}$", f"${abs(x) - c}$", f"${c + x}$"],
        distractors_en=[f"${-ans}$", f"${abs(x) - c}$", f"${c + x}$"],
        explanation_zh=f"因 $x - {c} = {x - c} < 0$，去绝对值需取相反数，得 $-( {x - c} ) = {ans}$。",
        explanation_en=f"Since $x - {c} = {x - c} < 0$, $|x - {c}| = -({x - c}) = {ans}$.",
        misc_codes=("jm_abs_neg_sign_drop", "jm_neg_num_order", "sign_inversion"),
    )


def _jm_m1_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m, n, p = rng.choice([(2, 3, 4), (3, 2, 5), (2, 4, 3), (3, 3, 2)])
    exp_ok = m * n + p
    if unseen:
        # Division + negative/even power trap! (a^m)^n / a^p
        exp_div = m * n - p
        return kc_spec(
            stem_zh=f"计算同底数幂的乘方与除法混合运算 $(a^{{{m}}})^{{{n}}} \\div a^{{{p}}}$（$a \\neq 0$）的结果是：",
            stem_en=f"Simplify $(a^{{{m}}})^{{{n}}} \\div a^{{{p}}}$ for $a \\neq 0$:",
            correct_zh=f"$a^{{{exp_div}}}$",
            correct_en=f"$a^{{{exp_div}}}$",
            distractors_zh=[
                f"$a^{{{m + n - p}}}$",
                f"$a^{{{exp_ok}}}$",
                f"$a^{{{m * n // p if (m * n) % p == 0 else m * n + 1}}}$",
            ],
            distractors_en=[
                f"$a^{{{m + n - p}}}$",
                f"$a^{{{exp_ok}}}$",
                f"$a^{{{m * n // p if (m * n) % p == 0 else m * n + 1}}}$",
            ],
            explanation_zh=f"先算 $(a^{{{m}}})^{{{n}}} = a^{{{m * n}}}$，再同底数幂相除指数相减：${m * n} - {p} = {exp_div}$。",
            explanation_en=f"$(a^{{{m}}})^{{{n}}} = a^{{{m * n}}}$, then subtract ${p}$ to get $a^{{{exp_div}}}$.",
            misc_codes=("jm_pow_add_vs_mul", "formula_misapplied", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"化简幂运算表达式 $(a^{{{m}}})^{{{n}}} \\cdot a^{{{p}}}$（$a \\neq 0$）的结果是：",
        stem_en=f"Simplify $(a^{{{m}}})^{{{n}}} \\cdot a^{{{p}}}$ for $a \\neq 0$:",
        correct_zh=f"$a^{{{exp_ok}}}$",
        correct_en=f"$a^{{{exp_ok}}}$",
        distractors_zh=[f"$a^{{{m + n + p}}}$", f"$a^{{{m * n * p}}}$", f"$a^{{{m + n * p}}}$"],
        distractors_en=[f"$a^{{{m + n + p}}}$", f"$a^{{{m * n * p}}}$", f"$a^{{{m + n * p}}}$"],
        explanation_zh=f"先算幂的乘方 $(a^{{{m}}})^{{{n}}} = a^{{{m * n}}}$，再同底数幂相乘指数相加：${m * n}+{p}={exp_ok}$，得 $a^{{{exp_ok}}}$。",
        explanation_en=f"First $(a^{{{m}}})^{{{n}}} = a^{{{m * n}}}$, then add exponents: ${m * n}+{p}={exp_ok}$, yielding $a^{{{exp_ok}}}$.",
        misc_codes=("jm_pow_add_vs_mul", "formula_misapplied", "sign_inversion"),
    )


def _jm_m1_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 4])
    b = rng.choice([3, 5, 7])
    if unseen:
        # Inverse: given x + y and xy, find x^2 + y^2 using (x+y)^2 - 2xy!
        s = a + b
        p = a * b
        ans_sq = s * s - 2 * p
        return kc_spec(
            stem_zh=f"已知实数 $x, y$ 满足 $x + y = {s}$ 且 $xy = {p}$，利用完全平方公式求 $x^2 + y^2$ 的值为：",
            stem_en=f"Given $x + y = {s}$ and $xy = {p}$, evaluate $x^2 + y^2$:",
            correct_zh=f"${ans_sq}$",
            correct_en=f"${ans_sq}$",
            distractors_zh=[f"${s * s}$", f"${s * s + 2 * p}$", f"${s * s - p}$"],
            distractors_en=[f"${s * s}$", f"${s * s + 2 * p}$", f"${s * s - p}$"],
            explanation_zh=f"由 $x^2+y^2 = (x+y)^2 - 2xy = {s}^2 - 2\\times {p} = {ans_sq}$。",
            explanation_en=f"$x^2+y^2 = (x+y)^2 - 2xy = {ans_sq}$.",
            misc_codes=("formula_misapplied", "jm_pow_add_vs_mul", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"展开完全平方公式 $({a}x - {b})^2$，结果正确的是：",
        stem_en=f"Expand $({a}x - {b})^2$:",
        correct_zh=f"${a * a}x^2 - {2 * a * b}x + {b * b}$",
        correct_en=f"${a * a}x^2 - {2 * a * b}x + {b * b}$",
        distractors_zh=[
            f"${a * a}x^2 - {b * b}$",
            f"${a * a}x^2 - {a * b}x + {b * b}$",
            f"${a * a}x^2 + {2 * a * b}x - {b * b}$",
        ],
        distractors_en=[
            f"${a * a}x^2 - {b * b}$",
            f"${a * a}x^2 - {a * b}x + {b * b}$",
            f"${a * a}x^2 + {2 * a * b}x - {b * b}$",
        ],
        explanation_zh=f"由 $(u-v)^2 = u^2 - 2uv + v^2$，得 $({a}x)^2 - 2\\cdot {a}x\\cdot {b} + {b}^2 = {a * a}x^2 - {2 * a * b}x + {b * b}$。",
        explanation_en=f"Using $(u-v)^2 = u^2 - 2uv + v^2$, we get ${a * a}x^2 - {2 * a * b}x + {b * b}$.",
        misc_codes=("formula_misapplied", "jm_pow_add_vs_mul", "sign_inversion"),
    )


def _jm_m1_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 4])
    b = rng.choice([3, 5, 7])
    x_val = rng.choice([-2, 2, 4])
    val = (2 * a - 1) * x_val + b
    if unseen:
        # Parameter independence ("value independent of x"): 3(ax - 2) - (6x + 5) -> a = 2
        k_u = rng.choice([2, 3, 4])
        return kc_spec(
            stem_zh=f"若关于 $x$ 的整式 $(m - {k_u})x^2 + 3x - 2(x^2 + x)$ 化简后不含 $x^2$ 项，则常数 $m$ 的值为：",
            stem_en=f"If $(m - {k_u})x^2 + 3x - 2(x^2 + x)$ has no $x^2$ term after simplifying, find $m$:",
            correct_zh=f"${k_u + 2}$",
            correct_en=f"${k_u + 2}$",
            distractors_zh=[f"${k_u}$", f"${k_u - 2}$", f"${-k_u - 2}$"],
            distractors_en=[f"${k_u}$", f"${k_u - 2}$", f"${-k_u - 2}$"],
            explanation_zh=f"合并 $x^2$ 项得 $(m - {k_u} - 2)x^2$，不含 $x^2$ 项则系数为 $0$，故 $m = {k_u + 2}$。",
            explanation_en=f"Combine $x^2$ coefficient $m - {k_u} - 2 = 0 \\implies m = {k_u + 2}$.",
            misc_codes=("jm_combine_unlike_terms", "jm_paren_minus_partial", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"先化简整式 $2({a}x + {b}) - (x + {b})$，再求当 $x = {x_val}$ 时的值为：",
        stem_en=f"Simplify $2({a}x + {b}) - (x + {b})$ and evaluate at $x = {x_val}$:",
        correct_zh=f"${val}$",
        correct_en=f"${val}$",
        distractors_zh=[f"${val + 2 * b}$", f"${val - 2 * b}$", f"${(2 * a + 1) * x_val + b}$"],
        distractors_en=[f"${val + 2 * b}$", f"${val - 2 * b}$", f"${(2 * a + 1) * x_val + b}$"],
        explanation_zh=f"去括号合并同类项得 $({2 * a}-1)x + {b} = {2 * a - 1}x + {b}$，代入 $x={x_val}$ 得 ${val}$。",
        explanation_en=f"Expanding gives $({2 * a}-1)x + {b}$, and substituting $x={x_val}$ yields ${val}$.",
        misc_codes=("jm_combine_unlike_terms", "jm_paren_minus_partial", "sign_inversion"),
    )


def _jm_m2_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    p = rng.choice([2, 3, 4])
    q = rng.choice([3, 5, 7])
    if unseen:
        # Pull GCF with negative sign / binomial common factor! -p*a*(x-y) + p*b*(y-x) = p*(x-y)*(-a-b) -> simpler: p*x*(x-y) - p*q*y*(y-x) = p*(x-y)*(x+q*y)
        return kc_spec(
            stem_zh=f"先变号再提公因式，将 ${p}x(x - y) + {p * q}y(y - x)$ 彻底因式分解的结果是：",
            stem_en=f"Factor ${p}x(x - y) + {p * q}y(y - x)$ completely:",
            correct_zh=f"${p}(x - y)(x - {q}y)$",
            correct_en=f"${p}(x - y)(x - {q}y)$",
            distractors_zh=[
                f"${p}(x - y)(x + {q}y)$",
                f"${p}(x - y)(x - {p * q}y)$",
                f"${p}(y - x)(x - {q}y)$",
            ],
            distractors_en=[
                f"${p}(x - y)(x + {q}y)$",
                f"${p}(x - y)(x - {p * q}y)$",
                f"${p}(y - x)(x - {q}y)$",
            ],
            explanation_zh=f"将 $y - x = -(x - y)$ 代入得 ${p}x(x - y) - {p * q}y(x - y) = {p}(x - y)(x - {q}y)$。",
            explanation_en=f"Rewrite $y - x = -(x - y)$ and extract GCF ${p}(x - y)$.",
            misc_codes=("jm_gcf_coeff_omit", "jm_factor_incomplete", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"将多项式 ${p}x^2 y - {p * q}x y^2$ 彻底因式分解，结果是：",
        stem_en=f"Factor ${p}x^2 y - {p * q}x y^2$ completely:",
        correct_zh=f"${p}xy(x - {q}y)$",
        correct_en=f"${p}xy(x - {q}y)$",
        distractors_zh=[f"${p}xy(x - {q})$", f"${p}xy({p}x - {q}y)$", f"${p}xy(x + {q}y)$"],
        distractors_en=[f"${p}xy(x - {q})$", f"${p}xy({p}x - {q}y)$", f"${p}xy(x + {q}y)$"],
        explanation_zh=f"提取各项最大公因式 ${p}xy$，括号内剩余 $(x - {q}y)$。",
        explanation_en=f"Factor out the greatest common factor ${p}xy$ to obtain ${p}xy(x - {q}y)$.",
        misc_codes=("jm_gcf_coeff_omit", "jm_combine_unlike_terms", "jm_fraction_add_denom"),
    )


def _jm_m2_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r1 = rng.choice([2, 3, 4])
    r2 = rng.choice([5, 6, 7])
    b = -(r1 + r2)
    c = r1 * r2
    if unseen:
        # GCF + difference of squares / double factoring: 2*(x^2 - r1^2) -> 2*(x-r1)*(x+r1)
        return kc_spec(
            stem_zh=f"将含有公因式的二次多项式 ${r1}x^2 - {r1 * r2 * r2}$ 彻底因式分解，最简结果是：",
            stem_en=f"Factor ${r1}x^2 - {r1 * r2 * r2}$ completely:",
            correct_zh=f"${r1}(x - {r2})(x + {r2})$",
            correct_en=f"${r1}(x - {r2})(x + {r2})$",
            distractors_zh=[
                f"${r1}(x + {r2})^2$",
                f"${r1}(x - {r2 * r2})(x + {r2 * r2})$",
                f"${r1}(x - {r2})^2$",
            ],
            distractors_en=[
                f"${r1}(x + {r2})^2$",
                f"${r1}(x - {r2 * r2})(x + {r2 * r2})$",
                f"${r1}(x - {r2})^2$",
            ],
            explanation_zh=f"先提整数公因数 ${r1}$ 得 ${r1}(x^2 - {r2 * r2})$，再用平方差分解为 ${r1}(x-{r2})(x+{r2})$。",
            explanation_en=f"Factor out ${r1}$ then apply difference of squares.",
            misc_codes=("jm_factor_incomplete", "jm_gcf_coeff_omit", "jm_factor_diff_sq_sign_err"),
        )
    return kc_spec(
        stem_zh=f"使用十字相乘法分解二次三项式 $x^2 {b:+}x + {c}$，结果为：",
        stem_en=f"Factor $x^2 {b:+}x + {c}$:",
        correct_zh=f"$(x - {r1})(x - {r2})$",
        correct_en=f"$(x - {r1})(x - {r2})$",
        distractors_zh=[
            f"$(x + {r1})(x + {r2})$",
            f"$(x - {r1})(x + {r2})$",
            f"$(x + {r1})(x - {r2})$",
        ],
        distractors_en=[
            f"$(x + {r1})(x + {r2})$",
            f"$(x - {r1})(x + {r2})$",
            f"$(x + {r1})(x - {r2})$",
        ],
        explanation_zh=f"两根之和为 ${r1 + r2}$、之积为 ${c}$，故分解为 $(x - {r1})(x - {r2})$。",
        explanation_en=f"Since $(-{r1})+(-{r2})={b}$ and $(-{r1})(-{r2})={c}$, it factors as $(x - {r1})(x - {r2})$.",
        misc_codes=("jm_factor_incomplete", "jm_gcf_coeff_omit", "jm_fraction_add_denom"),
    )


def _jm_m2_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 4, 5])
    if unseen:
        # Numerator = x^2 - a^2, Denominator = x + a -> x = a makes it 0 while x = -a is excluded!
        return kc_spec(
            stem_zh=f"当分式 $\\frac{{x^2 - {a * a}}}{{x + {a}}}$ 的值为 $0$ 时，实数 $x$ 应取：",
            stem_en=f"Find $x$ such that $\\frac{{x^2 - {a * a}}}{{x + {a}}} = 0$:",
            correct_zh=f"$x = {a}$",
            correct_en=f"$x = {a}$",
            distractors_zh=[f"$x = \\pm {a}$", f"$x = -{a}$", "不存在"],
            distractors_en=[f"$x = \\pm {a}$", f"$x = -{a}$", "No solution"],
            explanation_zh=f"分子 $x^2 - {a * a} = 0 \\implies x = \\pm {a}$，且分母 $x + {a} \\ne 0 \\implies x \\ne -{a}$，故只取 $x = {a}$。",
            explanation_en=f"Numerator zeros at $\\pm {a}$, denominator excludes $-{a}$, leaving $x = {a}$.",
            misc_codes=("jm_frac_zero_cond_miss", "jm_cancel_summand", "jm_fraction_add_denom"),
        )
    return kc_spec(
        stem_zh=rf"下列哪一项给出了方程 $\frac{{x-{a}}}{{x^2-{a * a}}}=0$ 的全部实数解？",
        stem_en=rf"Which choice gives all real solutions of $\frac{{x-{a}}}{{x^2-{a * a}}}=0$?",
        correct_zh="无解",
        correct_en="None",
        distractors_zh=[f"$x={a}$", f"$x=-{a}$", rf"$x=\pm{a}$"],
        distractors_en=[f"$x={a}$", f"$x=-{a}$", rf"$x=\pm{a}$"],
        explanation_zh=f"分子 $x - {a}=0 \\implies x={a}$，但此时分母 $x^2 - {a * a} = 0$ 使分式无意义，故无解。",
        explanation_en=f"Numerator $x-{a}=0$ gives $x={a}$, which makes the denominator $x^2-{a * a}=0$, so no solution exists.",
        misc_codes=("jm_frac_zero_cond_miss", "sign_inversion", "domain_boundary_omitted"),
    )


def _jm_m2_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a, b, c, d = rng.choice(
        [
            (1, 2, 1, 3),
            (1, 3, 2, 5),
            (2, 3, 1, 4),
            (3, 4, 1, 3),
            (2, 5, 3, 7),
            (1, 2, 3, 5),
            (2, 3, 3, 5),
        ]
    )
    exact = Fraction(a, b) + Fraction(c, d)
    if unseen:
        # Algebraic rational fraction subtraction! 1/(x-a) - 1/(x+a) = 2a / (x^2 - a^2)
        k_u = rng.choice([2, 3, 4])
        return kc_spec(
            stem_zh=f"化简分式减法 $\\frac{{1}}{{x - {k_u}}} - \\frac{{1}}{{x + {k_u}}}$（$x \\ne \\pm {k_u}$）的最简结果是：",
            stem_en=f"Simplify $\\frac{{1}}{{x - {k_u}}} - \\frac{{1}}{{x + {k_u}}}$ ($x \\ne \\pm {k_u}$):",
            correct_zh=f"$\\frac{{{2 * k_u}}}{{x^2 - {k_u * k_u}}}$",
            correct_en=f"$\\frac{{{2 * k_u}}}{{x^2 - {k_u * k_u}}}$",
            distractors_zh=[
                f"$\\frac{{2x}}{{x^2 - {k_u * k_u}}}$",
                f"$\\frac{{-{2 * k_u}}}{{x^2 - {k_u * k_u}}}$",
                "$0$",
            ],
            distractors_en=[
                f"$\\frac{{2x}}{{x^2 - {k_u * k_u}}}$",
                f"$\\frac{{-{2 * k_u}}}{{x^2 - {k_u * k_u}}}$",
                "$0$",
            ],
            explanation_zh=f"通分得 $\\frac{{(x+{k_u}) - (x-{k_u})}}{{x^2 - {k_u * k_u}}} = \\frac{{{2 * k_u}}}{{x^2 - {k_u * k_u}}}$。",
            explanation_en=f"Common denominator $(x-{k_u})(x+{k_u})$ gives numerator $(x+{k_u})-(x-{k_u})={2 * k_u}$.",
            misc_codes=("jm_fraction_add_denom", "jm_paren_minus_partial", "jm_cancel_summand"),
        )
    return kc_spec(
        stem_zh=f"通分计算异分母分数之和 $\\frac{{{a}}}{{{b}}} + \\frac{{{c}}}{{{d}}}$ 的最简结果是：",
        stem_en=f"Compute $\\frac{{{a}}}{{{b}}} + \\frac{{{c}}}{{{d}}}$ in lowest terms:",
        correct_zh=f"${fmt_frac(exact)}$",
        correct_en=f"${fmt_frac(exact)}$",
        distractors_zh=[
            f"${fmt_frac(Fraction(a + c, b + d))}$",
            f"${fmt_frac(Fraction(a + c, b * d))}$",
            f"${fmt_frac(abs(Fraction(a, b) - Fraction(c, d)))}$",
        ],
        distractors_en=[
            f"${fmt_frac(Fraction(a + c, b + d))}$",
            f"${fmt_frac(Fraction(a + c, b * d))}$",
            f"${fmt_frac(abs(Fraction(a, b) - Fraction(c, d)))}$",
        ],
        explanation_zh=f"公分母为 ${b * d}$，通分得 $\\frac{{{a * d} + {c * b}}}{{{b * d}}} = {fmt_frac(exact)}$。通分后只把分子相加，分母保持不变。",
        explanation_en=f"Using common denominator ${b * d}$ gives $\\frac{{{a * d} + {c * b}}}{{{b * d}}} = {fmt_frac(exact)}$.",
        misc_codes=("jm_fraction_add_denom", "jm_frac_zero_cond_miss", "jm_cancel_summand"),
    )


def _jm_m2_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 4])
    m = rng.choice([2, 3, 5])
    if unseen:
        k_ext = a - 1
        return kc_spec(
            stem_zh=f"若关于 $x$ 的分式方程 $\\frac{{x - 1}}{{x - {a}}} + \\frac{{k}}{{{a} - x}} = 2$ 有增根，则常数 $k$ 的值为：",
            stem_en=f"If $\\frac{{x - 1}}{{x - {a}}} + \\frac{{k}}{{{a} - x}} = 2$ has an extraneous root, find $k$:",
            correct_zh=f"$k = {k_ext}$",
            correct_en=f"$k = {k_ext}$",
            distractors_zh=[f"$k = {a + 1}$", f"$k = {-k_ext}$", f"$k = {a}$"],
            distractors_en=[f"$k = {a + 1}$", f"$k = {-k_ext}$", f"$k = {a}$"],
            explanation_zh=f"先将 ${a}-x = -(x-{a})$ 变号，两边同乘 $x-{a}$ 得整式方程 $x - 1 - k = 2(x - {a})$；增根必使公分母为 $0$ 即 $x = {a}$，代入整式方程得 ${a} - 1 - k = 0 \\implies k = {k_ext}$。",
            explanation_en=f"Clearing denominator $x-{a}$ gives $x - 1 - k = 2(x - {a})$; setting $x={a}$ gives $k = {k_ext}$.",
            misc_codes=("jm_rational_eq_extraneous", "jm_frac_zero_cond_miss", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=rf"下列哪一项给出了方程 $\frac{{x}}{{x-{a}}}-\frac{{{a}}}{{x-{a}}}={m}$ 的全部实数解？",
        stem_en=rf"Which choice gives all real solutions of $\frac{{x}}{{x-{a}}}-\frac{{{a}}}{{x-{a}}}={m}$?",
        correct_zh="无解",
        correct_en="None",
        distractors_zh=[f"$x={a}$", f"$x={a + m}$", f"$x=-{a}$"],
        distractors_en=[f"$x={a}$", f"$x={a + m}$", f"$x=-{a}$"],
        explanation_zh=f"去分母得 $x - {a} = {m}(x - {a})$，解得 $x = {a}$，代入最简公分母 $x - {a} = 0$ 为增根，故原方程无解。",
        explanation_en=f"Clearing denominators yields $x - {a} = {m}(x - {a}) \\implies x={a}$, which zeros the denominator $x-{a}$, so no solution.",
        misc_codes=("jm_rational_eq_extraneous", "jm_eq_clear_denom_omit_int", "sign_inversion"),
    )


def _jm_m3_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([3, 4, 5])
    b = rng.choice([2, 3])
    x0 = rng.choice([2, 4, 5])
    rhs = a * (x0 - b) - x0
    if unseen:
        # Inverse: given solution x = x_u (x_u > b so m_val != 0) of a(x - b) + m = 0, find m!
        x_u = b + rng.choice([2, 3])
        m_val = -a * (x_u - b)
        return kc_spec(
            stem_zh=f"已知 $x = {x_u}$ 是关于 $x$ 的一元一次方程 ${a}(x - {b}) + m = 0$ 的解，则参数 $m$ 的值为：",
            stem_en=f"If $x = {x_u}$ solves ${a}(x - {b}) + m = 0$, find $m$:",
            correct_zh=f"$m = {m_val}$",
            correct_en=f"$m = {m_val}$",
            distractors_zh=[f"$m = {-m_val}$", f"$m = {a * x_u - b}$", f"$m = {m_val + a}$"],
            distractors_en=[f"$m = {-m_val}$", f"$m = {a * x_u - b}$", f"$m = {m_val + a}$"],
            explanation_zh=f"将 $x = {x_u}$ 代入方程得 ${a}({x_u} - {b}) + m = 0$，即 ${-m_val} + m = 0 \\implies m = {m_val}$。",
            explanation_en=f"Substitute $x={x_u}$: ${-m_val} + m = 0 \\implies m = {m_val}$.",
            misc_codes=("jm_transposition_no_flip", "jm_paren_minus_partial", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"解一元一次方程 ${a}(x - {b}) - x = {rhs}$，解为：",
        stem_en=f"Solve ${a}(x - {b}) - x = {rhs}$:",
        correct_zh=f"$x = {x0}$",
        correct_en=f"$x = {x0}$",
        distractors_zh=[f"$x = {x0 + 2}$", f"$x = {-x0}$", f"$x = {x0 - 1}$"],
        distractors_en=[f"$x = {x0 + 2}$", f"$x = {-x0}$", f"$x = {x0 - 1}$"],
        explanation_zh=f"展开得 ${a}x - {a * b} - x = {rhs}$，即 ${a - 1}x = {rhs + a * b}$，故 $x = {x0}$。",
        explanation_en=f"Expanding gives ${a - 1}x = {rhs + a * b}$, so $x = {x0}$.",
        misc_codes=("jm_transposition_no_flip", "jm_paren_minus_partial", "jm_ineq_neg_no_flip"),
    )


def _jm_m3_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    x0 = rng.choice([3, 4, 5])
    y0 = rng.choice([1, 2])
    s = x0 + y0
    if unseen:
        c1 = 2 * x0 + y0
        c2 = x0 + 2 * y0
        return kc_spec(
            stem_zh=f"已知二元一次方程组 $\\begin{{cases}} 2x + y = {c1} \\\\ x + 2y = {c2} \\end{{cases}}$，直接利用两式相加或相减求 $x + y$ 的值为：",
            stem_en=f"Given $2x+y={c1}$ and $x+2y={c2}$, find $x + y$ directly:",
            correct_zh=f"${s}$",
            correct_en=f"${s}$",
            distractors_zh=[f"${3 * s}$", f"${x0 - y0}$", f"${c1 + c2 - s}$"],
            distractors_en=[f"${3 * s}$", f"${x0 - y0}$", f"${c1 + c2 - s}$"],
            explanation_zh=f"两式相加得 $3(x + y) = {c1 + c2}$，两边同除 $3$ 得 $x + y = {s}$。",
            explanation_en=f"Add both equations: $3(x+y)={c1 + c2} \\implies x+y={s}$.",
            misc_codes=(
                "jm_linear_sys_elim_err",
                "jm_transposition_no_flip",
                "jm_ineq_neg_no_flip",
            ),
        )
    return kc_spec(
        stem_zh=f"二元一次方程组 $\\begin{{cases}} x + y = {s} \\\\ 2x - y = {2 * x0 - y0} \\end{{cases}}$ 的解为：",
        stem_en=f"Solve $\\begin{{cases}} x + y = {s} \\\\ 2x - y = {2 * x0 - y0} \\end{{cases}}$:",
        correct_zh=f"$x = {x0},\\; y = {y0}$",
        correct_en=f"$x = {x0},\\; y = {y0}$",
        distractors_zh=[
            f"$x = {y0},\\; y = {x0}$",
            f"$x = {x0 + 1},\\; y = {y0 - 1}$",
            f"$x = {x0 + 2},\\; y = {s - (x0 + 2)}$",
        ],
        distractors_en=[
            f"$x = {y0},\\; y = {x0}$",
            f"$x = {x0 + 1},\\; y = {y0 - 1}$",
            f"$x = {x0 + 2},\\; y = {s - (x0 + 2)}$",
        ],
        explanation_zh=f"两式相加消去 $y$ 得 $3x = {3 * x0} \\implies x={x0}$，代回得 $y={s}-{x0}={y0}$。",
        explanation_en=f"Adding the equations gives $3x = {3 * x0}$, so $x={x0}$ and $y={y0}$.",
        misc_codes=("jm_linear_sys_elim_err", "jm_transposition_no_flip", "jm_ineq_neg_no_flip"),
    )


def _jm_m3_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([-2, -3, 2, 3])
    b = rng.choice([4, 6])
    x_int = Fraction(-b, k)
    if unseen:
        # Inverse: given two points (0, b) and (x1, y1), find linear equation y = kx + b!
        x1 = 2
        y1 = k * x1 + b
        return kc_spec(
            stem_zh=f"某一次函数图像经过点 $(0, {b})$ 和点 $({x1}, {y1})$，则该一次函数的解析式为：",
            stem_en=f"A linear function passes through $(0, {b})$ and $({x1}, {y1})$. Find its equation:",
            correct_zh=f"$y = {k}x + {b}$",
            correct_en=f"$y = {k}x + {b}$",
            distractors_zh=[f"$y = {-k}x + {b}$", f"$y = {b}x {k:+d}$", f"$y = {k}x - {b}$"],
            distractors_en=[f"$y = {-k}x + {b}$", f"$y = {b}x {k:+d}$", f"$y = {k}x - {b}$"],
            explanation_zh=f"由 $(0, {b})$ 得截距 $b = {b}$，再代入 $({x1}, {y1})$ 得 ${x1}k + {b} = {y1} \\implies k = {k}$，故解析式为 $y = {k}x + {b}$。",
            explanation_en=f"$b = {b}$ from $(0, {b})$, and $k = ({y1} - {b})/{x1} = {k}$.",
            misc_codes=("jm_linear_slope_int_swap", "jm_coord_sym_stat_err", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"一次函数 $y = {k}x + {b}$ 的图像与 $x$ 轴交点坐标和与 $y$ 轴交点坐标分别是：",
        stem_en=f"Find the $x$-intercept and $y$-intercept of $y = {k}x + {b}$:",
        correct_zh=f"$({fmt_frac(x_int)}, 0)$ 与 $(0, {b})$",
        correct_en=f"$({fmt_frac(x_int)}, 0)$ and $(0, {b})$",
        distractors_zh=[
            f"$(0, {fmt_frac(x_int)})$ 与 $({b}, 0)$",
            f"$({fmt_frac(-x_int)}, 0)$ 与 $(0, {b})$",
            f"$(-{b}, 0)$ 与 $(0, {b})$",
        ],
        distractors_en=[
            f"$(0, {fmt_frac(x_int)})$ and $({b}, 0)$",
            f"$({fmt_frac(-x_int)}, 0)$ and $(0, {b})$",
            f"$(-{b}, 0)$ and $(0, {b})$",
        ],
        explanation_zh=f"令 $y=0$ 得 $x={fmt_frac(x_int)}$；令 $x=0$ 得 $y={b}$。",
        explanation_en=f"Set $y=0$ for $x={fmt_frac(x_int)}$ and $x=0$ for $y={b}$.",
        misc_codes=("jm_linear_slope_int_swap", "jm_coord_sym_stat_err", "jm_ineq_neg_no_flip"),
    )


def _jm_m3_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4, 5])
    m = rng.randint(2, 7)
    rhs = k * m
    if unseen:
        return kc_spec(
            stem_zh=f"若关于 $x$ 的不等式 $(a - {k})x > a - {k}$ 的解集为 $x < 1$，则实数 $a$ 的取值范围是：",
            stem_en=f"If $(a - {k})x > a - {k}$ has solution $x < 1$, find the range of $a$:",
            correct_zh=f"$a < {k}$",
            correct_en=f"$a < {k}$",
            distractors_zh=[f"$a > {k}$", f"$a \\le {k}$", f"$a \\ne {k}$"],
            distractors_en=[f"$a > {k}$", f"$a \\le {k}$", f"$a \\ne {k}$"],
            explanation_zh=f"不等号方向由 $>$ 反转为 $<$，说明所除系数 $a - {k} < 0$，即 $a < {k}$。",
            explanation_en=f"Sign reversal implies the coefficient $a - {k} < 0$, so $a < {k}$.",
            misc_codes=("jm_ineq_neg_no_flip", "jm_neg_num_order", "jm_ineq_endpt_open_closed"),
        )
    return kc_spec(
        stem_zh=f"解一元一次不等式 $-{k}x + 1 > {rhs + 1}$，其解集为：",
        stem_en=f"Solve $-{k}x + 1 > {rhs + 1}$:",
        correct_zh=f"$x < -{m}$",
        correct_en=f"$x < -{m}$",
        distractors_zh=[f"$x > -{m}$", f"$x < {m}$", f"$x > {m}$"],
        distractors_en=[f"$x > -{m}$", f"$x < {m}$", f"$x > {m}$"],
        explanation_zh=f"移项得 $-{k}x > {rhs}$，两边同除以负数 $-{k}$ 须改变不等号方向，得 $x < -{m}$。",
        explanation_en=f"$-{k}x > {rhs}$; dividing by negative $-{k}$ reverses the inequality sign to $x < -{m}$.",
        misc_codes=("jm_ineq_neg_no_flip", "jm_neg_num_order", "jm_transposition_no_flip"),
    )


def _jm_m3_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([-2, -1, 1])
    b = a + rng.choice([3, 4, 5])
    cnt = b - a
    if unseen:
        return kc_spec(
            stem_zh=f"若关于 $x$ 的一元一次不等式组 $\\begin{{cases}} x > {b} \\\\ x \\le m \\end{{cases}}$ 无解，则实数 $m$ 的取值范围是：",
            stem_en=f"If $\\begin{{cases}} x > {b} \\\\ x \\le m \\end{{cases}}$ has NO solution, find the range of $m$:",
            correct_zh=f"$m \\le {b}$",
            correct_en=f"$m \\le {b}$",
            distractors_zh=[f"$m < {b}$", f"$m \\ge {b}$", f"$m > {b}$"],
            distractors_en=[f"$m < {b}$", f"$m \\ge {b}$", f"$m > {b}$"],
            explanation_zh=f"当 $m = {b}$ 时，$x > {b}$ 与 $x \\le {b}$ 依然没有公共部分（无解），故含等号 $m \\le {b}$。",
            explanation_en=f"Even at $m = {b}$, $x > {b}$ and $x \\le {b}$ do not overlap, so $m \\le {b}$.",
            misc_codes=(
                "jm_ineq_endpt_open_closed",
                "jm_ineq_set_union_swap",
                "jm_ineq_neg_no_flip",
            ),
        )
    return kc_spec(
        stem_zh=f"不等式组 $\\begin{{cases}} x > {a} \\\\ x \\le {b} \\end{{cases}}$ 的所有整数解的个数为：",
        stem_en=f"How many integer solutions satisfy $\\begin{{cases}} x > {a} \\\\ x \\le {b} \\end{{cases}}$?",
        correct_zh=f"${cnt}$ 个",
        correct_en=f"${cnt}$",
        distractors_zh=[f"${cnt + 1}$ 个", f"${cnt - 1}$ 个", f"${cnt + 2}$ 个"],
        distractors_en=[f"${cnt + 1}$", f"${cnt - 1}$", f"${cnt + 2}$"],
        explanation_zh=f"解集为 ${a} < x \\le {b}$，整数有 ${a + 1}, \\dots, {b}$，共 ${b}-({a})={cnt}$ 个。",
        explanation_en=f"The solution is ${a} < x \\le {b}$, containing ${cnt}$ integers from ${a + 1}$ to ${b}$.",
        misc_codes=("jm_ineq_set_union_swap", "jm_ineq_neg_no_flip", "jm_transposition_no_flip"),
    )


def _jm_m4_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    if unseen:
        # Strict quadratic constraint (2 distinct real roots -> m != k AND delta > 0)!
        return kc_spec(
            stem_zh=f"若关于 $x$ 的一元二次方程 $(m - {k})x^2 + 2x - 1 = 0$ 有两个不相等的实数根，则实数 $m$ 的取值范围是：",
            stem_en=f"If the quadratic equation $(m - {k})x^2 + 2x - 1 = 0$ has two distinct real roots, find $m$:",
            correct_zh=f"$m > {k - 1}$ 且 $m \\neq {k}$",
            correct_en=f"$m > {k - 1}$ and $m \\neq {k}$",
            distractors_zh=[
                f"$m > {k - 1}$",
                f"$m \\ge {k - 1}$ 且 $m \\neq {k}$",
                f"$m < {k - 1}$",
            ],
            distractors_en=[
                f"$m > {k - 1}$",
                f"$m \\ge {k - 1},\\; m \\neq {k}$",
                f"$m < {k - 1}$",
            ],
            explanation_zh=f"题干限定“一元二次方程”故 $m - {k} \\neq 0$，且两不等实根需 $\\Delta = 4 + 4(m - {k}) > 0 \\implies m > {k - 1}$，合并为 $m > {k - 1}$ 且 $m \\neq {k}$。",
            explanation_en=f"Quadratic degree requires $m \\ne {k}$, and two distinct roots require $\\Delta > 0 \\implies m > {k - 1}$.",
            misc_codes=(
                "jm_quad_leading_zero",
                "jm_quad_delta_coeff_sign",
                "jm_ineq_endpt_open_closed",
            ),
        )
    return kc_spec(
        stem_zh=f"若关于 $x$ 的方程 $(m - {k})x^2 + 2x - 1 = 0$ 至少有一个实数根，则实数 $m$ 的取值范围是：",
        stem_en=f"For $(m - {k})x^2 + 2x - 1 = 0$ to have at least one real root, $m$ must satisfy:",
        correct_zh=f"$m \\ge {k - 1}$",
        correct_en=f"$m \\ge {k - 1}$",
        distractors_zh=[
            f"$m \\ge {k - 1}$ 且 $m \\neq {k}$",
            f"$m > {k - 1}$",
            f"$m \\le {k - 1}$",
        ],
        distractors_en=[f"$m \\ge {k - 1},\\; m \\neq {k}$", f"$m > {k - 1}$", f"$m \\le {k - 1}$"],
        explanation_zh=f"当 $m={k}$ 时退化为 $2x-1=0$ 仍有实根 $x=1/2$；当 $m\\neq {k}$ 时 $\\Delta = 4 + 4(m-{k}) \\ge 0 \\implies m \\ge {k - 1}$。合并得 $m \\ge {k - 1}$。",
        explanation_en=f"At $m={k}$ it is linear with root $1/2$; for $m\\neq {k}$, $\\Delta \\ge 0 \\implies m \\ge {k - 1}$. Combined: $m \\ge {k - 1}$.",
        misc_codes=("jm_quad_leading_zero", "jm_vieta_sign_error", "jm_quad_vertex_shift_opp"),
    )


def _jm_m4_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    s = rng.choice([5, 6, 7])
    p = rng.choice([2, 3, 4])
    ans = s * s - 2 * p
    if unseen:
        # Inverse / 1/x1 + 1/x2 = s/p!
        inv_sum = Fraction(s, p)
        return kc_spec(
            stem_zh=f"设 $x_1, x_2$ 是方程 $x^2 - {s}x + {p} = 0$ 的两实根，则倒数和 $\\frac{{1}}{{x_1}} + \\frac{{1}}{{x_2}}$ 的值为：",
            stem_en=f"If $x_1, x_2$ are roots of $x^2 - {s}x + {p} = 0$, find $\\frac{{1}}{{x_1}} + \\frac{{1}}{{x_2}}$:",
            correct_zh=f"${fmt_frac(inv_sum)}$",
            correct_en=f"${fmt_frac(inv_sum)}$",
            distractors_zh=[
                f"${fmt_frac(-inv_sum)}$",
                f"${fmt_frac(Fraction(p, s))}$",
                f"${s * p}$",
            ],
            distractors_en=[
                f"${fmt_frac(-inv_sum)}$",
                f"${fmt_frac(Fraction(p, s))}$",
                f"${s * p}$",
            ],
            explanation_zh=f"通分得 $\\frac{{x_1+x_2}}{{x_1 x_2}} = \\frac{{{s}}}{{{p}}} = {fmt_frac(inv_sum)}$。",
            explanation_en=f"Combine fractions: $(x_1+x_2)/(x_1 x_2) = {fmt_frac(inv_sum)}$.",
            misc_codes=("jm_vieta_sign_error", "jm_fraction_add_denom", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"设 $x_1, x_2$ 是方程 $x^2 - {s}x + {p} = 0$ 的两实根，则 $x_1^2 + x_2^2$ 等于：",
        stem_en=f"If $x_1, x_2$ are roots of $x^2 - {s}x + {p} = 0$, compute $x_1^2 + x_2^2$:",
        correct_zh=f"${ans}$",
        correct_en=f"${ans}$",
        distractors_zh=[f"${s * s}$", f"${s * s + 2 * p}$", f"${s * s - 4 * p}$"],
        distractors_en=[f"${s * s}$", f"${s * s + 2 * p}$", f"${s * s - 4 * p}$"],
        explanation_zh=f"由韦达定理 $x_1+x_2={s}, x_1 x_2={p}$，故 $x_1^2+x_2^2 = (x_1+x_2)^2 - 2x_1 x_2 = {s}^2 - 2\\times {p} = {ans}$。",
        explanation_en=f"By Vieta, $x_1+x_2={s}, x_1 x_2={p}$, so $x_1^2+x_2^2 = {s}^2 - 2({p}) = {ans}$.",
        misc_codes=("jm_vieta_sign_error", "jm_quad_leading_zero", "jm_quad_vertex_shift_opp"),
    )


def _jm_m4_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    h = rng.choice([1, 2, 3])
    c = rng.choice([2, 5, 7])
    k = c - h * h
    if unseen:
        # Inverse: given vertex (h, k) and a=1, find b and c in y = x^2 + bx + c!
        return kc_spec(
            stem_zh=f"已知二次函数 $y = x^2 + bx + c$ 的顶点坐标为 $({h}, {k})$，则系数 $b$ 与 $c$ 的值分别为：",
            stem_en=f"A parabola $y = x^2 + bx + c$ has vertex $({h}, {k})$. Find $b$ and $c$:",
            correct_zh=f"$b = {-2 * h},\\; c = {c}$",
            correct_en=f"$b = {-2 * h},\\; c = {c}$",
            distractors_zh=[
                f"$b = {2 * h},\\; c = {c}$",
                f"$b = {-2 * h},\\; c = {k}$",
                f"$b = {-h},\\; c = {c}$",
            ],
            distractors_en=[
                f"$b = {2 * h},\\; c = {c}$",
                f"$b = {-2 * h},\\; c = {k}$",
                f"$b = {-h},\\; c = {c}$",
            ],
            explanation_zh=f"写出顶点式 $y = (x - {h})^2 + ({k}) = x^2 - {2 * h}x + {c}$，对照得 $b = {-2 * h}, c = {c}$。",
            explanation_en=f"Expand $(x - {h})^2 + ({k}) = x^2 - {2 * h}x + {c}$.",
            misc_codes=("jm_quad_vertex_shift_opp", "jm_linear_slope_int_swap", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"抛物线 $y = x^2 - {2 * h}x + {c}$ 的对称轴方程和顶点纵坐标分别为：",
        stem_en=f"Find the axis of symmetry and minimum $y$-value of $y = x^2 - {2 * h}x + {c}$:",
        correct_zh=f"$x = {h}$，顶点纵坐标 ${k}$",
        correct_en=f"$x = {h}$, min $y = {k}$",
        distractors_zh=[
            f"$x = -{h}$，顶点纵坐标 ${k}$",
            f"$x = {h}$，顶点纵坐标 ${c}$",
            f"$x = {2 * h}$，顶点纵坐标 ${k - 1}$",
        ],
        distractors_en=[
            f"$x = -{h}$, min $y = {k}$",
            f"$x = {h}$, min $y = {c}$",
            f"$x = {2 * h}$, min $y = {k - 1}$",
        ],
        explanation_zh=f"配方得 $y = (x - {h})^2 + ({k})$，故对称轴 $x = {h}$，顶点纵坐标为 ${k}$。",
        explanation_en=f"Completing the square gives $y = (x - {h})^2 + ({k})$, so axis $x={h}$ and minimum $y={k}$.",
        misc_codes=("jm_quad_vertex_shift_opp", "jm_linear_slope_int_swap", "jm_quad_leading_zero"),
    )


def _jm_m4_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    h = rng.choice([2, 3])
    peak = rng.choice([5, 6, 8])
    min_val = peak - h * h
    if unseen:
        # Axis OUTSIDE interval [h+1, h+3] for downward parabola -> monotone decreasing -> max at left, min at right!
        y_l = peak - 1
        y_r = peak - 9
        return kc_spec(
            stem_zh=f"二次函数 $y = -(x - {h})^2 + {peak}$ 在闭区间 $[{h + 1}, {h + 3}]$（对称轴在区间左侧）上的最大值是：",
            stem_en=f"Find the maximum of $y = -(x - {h})^2 + {peak}$ on $[{h + 1}, {h + 3}]$:",
            correct_zh=f"${y_l}$",
            correct_en=f"${y_l}$",
            distractors_zh=[f"${peak}$", f"${y_r}$", f"${peak - 4}$"],
            distractors_en=[f"${peak}$", f"${y_r}$", f"${peak - 4}$"],
            explanation_zh=f"对称轴 $x={h}$ 不在区间 $[{h + 1}, {h + 3}]$ 内，开口向下且在轴右侧单调递减，故最大值在左端点 $x={h + 1}$ 处取得，为 ${y_l}$。",
            explanation_en=f"Axis $x={h}$ lies left of $[{h + 1}, {h + 3}]$, so max is at $x={h + 1}$ giving ${y_l}$.",
            misc_codes=(
                "jm_quad_interval_vertex",
                "jm_quad_vertex_shift_opp",
                "jm_quad_leading_zero",
            ),
        )
    return kc_spec(
        stem_zh=f"二次函数 $y = -(x - {h})^2 + {peak}$ 在闭区间 $[0, {h + 1}]$ 上的最大值与最小值之差为：",
        stem_en=f"For $y = -(x - {h})^2 + {peak}$ on $[0, {h + 1}]$, find $\\max y - \\min y$:",
        correct_zh=f"${h * h}$",
        correct_en=f"${h * h}$",
        distractors_zh=[f"${h * h + 1}$", "$1$", f"${h * h - 1}$"],
        distractors_en=[f"${h * h + 1}$", "$1$", f"${h * h - 1}$"],
        explanation_zh=f"开口向下且对称轴 $x={h}\\in[0,{h + 1}]$，最大值为顶点 ${peak}$；端点 $x=0$ 离对称轴最远，最小值为 ${min_val}$，差为 ${h * h}$。",
        explanation_en=f"Max is ${peak}$ at $x={h}$; min is ${min_val}$ at $x=0$. Difference is ${h * h}$.",
        misc_codes=("jm_quad_interval_vertex", "jm_quad_vertex_shift_opp", "jm_quad_leading_zero"),
    )


def _jm_m4_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    dx = rng.choice([2, 3])
    dy = rng.choice([1, 4])
    if unseen:
        # Inverse: given new vertex and original parabola, deduce the translation vector!
        return kc_spec(
            stem_zh=f"抛物线 $y = 2x^2$ 经过平移后得到抛物线 $y = 2(x + {dx})^2 - {dy}$，则这次平移的过程是：",
            stem_en=f"How was $y = 2x^2$ translated to obtain $y = 2(x + {dx})^2 - {dy}$?",
            correct_zh=f"向左平移 ${dx}$ 个单位，再向下平移 ${dy}$ 个单位",
            correct_en=f"Left {dx}, down {dy}",
            distractors_zh=[
                f"向右平移 ${dx}$ 个单位，再向下平移 ${dy}$ 个单位",
                f"向左平移 ${dx}$ 个单位，再向上平移 ${dy}$ 个单位",
                f"向右平移 ${dx}$ 个单位，再向上平移 ${dy}$ 个单位",
            ],
            distractors_en=[
                f"Right {dx}, down {dy}",
                f"Left {dx}, up {dy}",
                f"Right {dx}, up {dy}",
            ],
            explanation_zh=f"新顶点坐标为 $(-{dx}, -{dy})$，对照原顶点 $(0,0)$ 可知向左平移 ${dx}$ 个单位、向下平移 ${dy}$ 个单位。",
            explanation_en=f"Vertex moves from $(0,0)$ to $(-{dx}, -{dy})$: left {dx}, down {dy}.",
            misc_codes=(
                "jm_quad_vertex_shift_opp",
                "jm_coord_translate_sign_flip",
                "sign_inversion",
            ),
        )
    return kc_spec(
        stem_zh=f"将抛物线 $y = 2x^2$ 向右平移 ${dx}$ 个单位，再向下平移 ${dy}$ 个单位，所得新抛物线解析式为：",
        stem_en=f"Shift $y = 2x^2$ right by ${dx}$ and down by ${dy}$. New equation:",
        correct_zh=f"$y = 2(x - {dx})^2 - {dy}$",
        correct_en=f"$y = 2(x - {dx})^2 - {dy}$",
        distractors_zh=[
            f"$y = 2(x + {dx})^2 - {dy}$",
            f"$y = 2(x - {dx})^2 + {dy}$",
            f"$y = 2x^2 - {dx}x - {dy}$",
        ],
        distractors_en=[
            f"$y = 2(x + {dx})^2 - {dy}$",
            f"$y = 2(x - {dx})^2 + {dy}$",
            f"$y = 2x^2 - {dx}x - {dy}$",
        ],
        explanation_zh=f"遵循“左加右减、上加下减”法则，向右平移 ${dx}$ 得 $y=2(x-{dx})^2$，再向下平移 ${dy}$ 得 $y=2(x-{dx})^2-{dy}$。",
        explanation_en=f"Shifting right by ${dx}$ replaces $x$ with $x-{dx}$; down by ${dy}$ subtracts ${dy}$.",
        misc_codes=("jm_quad_vertex_shift_opp", "jm_vieta_sign_error", "jm_quad_leading_zero"),
    )


def _jm_m5_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([35, 42, 48])
    ext = rng.choice([110, 120, 125])
    b = ext - a
    if unseen:
        # Three interior angles ratio or two exterior angles sum!
        return kc_spec(
            stem_zh=f"在 $\\triangle ABC$ 中，已知 $\\angle A={a}^\\circ$ 且 $\\angle B-\\angle A={b - a}^\\circ$，则与 $\\angle C$ 相邻的外角度数为：",
            stem_en=f"In $\\triangle ABC$, $\\angle A={a}^\\circ$ and $\\angle B-\\angle A={b - a}^\\circ$. Find the exterior angle at $C$:",
            correct_zh=f"${ext}^\\circ$",
            correct_en=f"${ext}^\\circ$",
            distractors_zh=[
                f"${180 - ext}^\\circ$",
                f"${360 - ext}^\\circ$",
                f"${90 + ext // 2}^\\circ$",
            ],
            distractors_en=[
                f"${180 - ext}^\\circ$",
                f"${360 - ext}^\\circ$",
                f"${90 + ext // 2}^\\circ$",
            ],
            explanation_zh=f"由角的差得 $\\angle B={b}^\\circ$，与 $\\angle C$ 相邻的外角等于不相邻两内角之和 $\\angle A + \\angle B = {ext}^\\circ$。",
            explanation_en=f"We have $\\angle B={b}^\\circ$, so the exterior angle at $C$ equals $\\angle A + \\angle B = {ext}^\\circ$.",
            misc_codes=("jm_geom_angle_cong_err", "jm_comp_supp_swap", "jm_similarity_ratio_sq"),
        )
    return kc_spec(
        stem_zh=f"在 $\\triangle ABC$ 中，$\\angle A = {a}^\\circ$，与 $\\angle C$ 相邻的外角为 ${ext}^\\circ$，则 $\\angle B$ 的度数为：",
        stem_en=f"In $\\triangle ABC$, $\\angle A = {a}^\\circ$ and the exterior angle at $C$ is ${ext}^\\circ$. Find $\\angle B$:",
        correct_zh=f"${b}^\\circ$",
        correct_en=f"${b}^\\circ$",
        distractors_zh=[f"${180 - ext}^\\circ$", f"${ext + a - 90}^\\circ$", f"${180 - a}^\\circ$"],
        distractors_en=[f"${180 - ext}^\\circ$", f"${ext + a - 90}^\\circ$", f"${180 - a}^\\circ$"],
        explanation_zh=f"三角形的一个外角等于不相邻两内角之和，故 $\\angle B = {ext}^\\circ - {a}^\\circ = {b}^\\circ$。",
        explanation_en=f"An exterior angle equals the sum of the two non-adjacent interior angles: ${ext}^\\circ - {a}^\\circ = {b}^\\circ$.",
        misc_codes=("jm_geom_angle_cong_err", "jm_pythagoras_hyp_swap", "jm_similarity_ratio_sq"),
    )


def _jm_m5_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    ang = rng.choice([50, 70, 80])
    base_if_vertex = (180 - ang) // 2
    if unseen:
        # Obtuse angle (unique apex!) or two sides (4, 9 -> unique perimeter 22)!
        obt = rng.choice([100, 110, 120])
        base_obt = (180 - obt) // 2
        return kc_spec(
            stem_zh=f"已知等腰三角形的一个内角为 ${obt}^\\circ$（钝角），则它的底角度数为：",
            stem_en=f"An isosceles triangle has an interior angle of ${obt}^\\circ$. Find its base angle:",
            correct_zh=f"只有 ${base_obt}^\\circ$",
            correct_en=f"Only ${base_obt}^\\circ$",
            distractors_zh=[
                f"${obt}^\\circ$ 或 ${base_obt}^\\circ$",
                f"只有 ${obt}^\\circ$",
                f"${180 - obt}^\\circ$",
            ],
            distractors_en=[
                f"${obt}^\\circ$ or ${base_obt}^\\circ$",
                f"Only ${obt}^\\circ$",
                f"${180 - obt}^\\circ$",
            ],
            explanation_zh=f"钝角 ${obt}^\\circ$ 不能作等腰三角形底角（两底角之和将超过 $180^\\circ$），故只能作顶角，底角为 $(180^\\circ-{obt}^\\circ)/2={base_obt}^\\circ$。",
            explanation_en=f"Obtuse ${obt}^\\circ$ must be the apex angle, giving base angle ${base_obt}^\\circ$.",
            misc_codes=(
                "jm_isosceles_case_split_miss",
                "jm_geom_angle_cong_err",
                "jm_comp_supp_swap",
            ),
        )
    return kc_spec(
        stem_zh=f"已知等腰三角形的一个内角为 ${ang}^\\circ$，则它的底角度数为：",
        stem_en=f"An isosceles triangle has an interior angle of ${ang}^\\circ$. Its base angle can be:",
        correct_zh=f"${ang}^\\circ$ 或 ${base_if_vertex}^\\circ$",
        correct_en=f"${ang}^\\circ$ or ${base_if_vertex}^\\circ$",
        distractors_zh=[
            f"只有 ${base_if_vertex}^\\circ$",
            f"只有 ${ang}^\\circ$",
            f"${180 - 2 * ang}^\\circ$ 或 ${ang}^\\circ$",
        ],
        distractors_en=[
            f"Only ${base_if_vertex}^\\circ$",
            f"Only ${ang}^\\circ$",
            f"${180 - 2 * ang}^\\circ$ or ${ang}^\\circ$",
        ],
        explanation_zh=f"因 ${ang}^\\circ < 90^\\circ$，既可作底角（底角 ${ang}^\\circ$），也可作顶角（底角 $(180^\\circ-{ang}^\\circ)/2={base_if_vertex}^\\circ$）。",
        explanation_en=f"Since ${ang}^\\circ < 90^\\circ$, it can be either a base angle (${ang}^\\circ$) or the apex angle (base ${base_if_vertex}^\\circ$).",
        misc_codes=("jm_geom_angle_cong_err", "jm_pythagoras_hyp_swap", "jm_similarity_ratio_sq"),
    )


def _jm_m5_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    scale = rng.choice([2, 3, 4])
    a, b, c = (3 * scale, 4 * scale, 5 * scale)
    if unseen:
        # Unspecified hypotenuse case! Two legs vs c as hypotenuse -> sqrt(a^2+b^2) or sqrt(b^2-a^2)
        diff_sq = b * b - a * a
        return kc_spec(
            stem_zh=f"已知直角三角形的两边长分别为 ${a}$ 和 ${b}$（未指明谁是斜边），则第三边的平方值为：",
            stem_en=f"Two sides of a right triangle are ${a}$ and ${b}$ (hypotenuse unspecified). Possible squares of the third side:",
            correct_zh=f"${c * c}$ 或 ${diff_sq}$",
            correct_en=f"${c * c}$ or ${diff_sq}$",
            distractors_zh=[f"仅 ${c * c}$", f"仅 ${diff_sq}$", f"${a + b}$ 或 ${b - a}$"],
            distractors_en=[f"Only ${c * c}$", f"Only ${diff_sq}$", f"${a + b}$ or ${b - a}$"],
            explanation_zh=f"若 ${b}$ 为直角边则第三边平方 ${a}^2+{b}^2={c * c}$；若 ${b}$ 为斜边则平方为 ${b}^2-{a}^2={diff_sq}$。",
            explanation_en=f"Third side squared is ${a}^2+{b}^2={c * c}$ or ${b}^2-{a}^2={diff_sq}$.",
            misc_codes=("jm_pythagoras_hyp_swap", "jm_sqrt_drop_abs", "jm_similarity_ratio_sq"),
        )
    return kc_spec(
        stem_zh=f"一个直角三角形的两条边长分别为 ${a}$ 和 ${c}$（其中 ${c}$ 为斜边），则另一条直角边长为：",
        stem_en=f"A right triangle has one leg ${a}$ and hypotenuse ${c}$. Find the other leg:",
        correct_zh=f"${b}$",
        correct_en=f"${b}$",
        distractors_zh=[f"$\\sqrt{{{a * a + c * c}}}$", f"${c - a}$", f"${a + 1}$"],
        distractors_en=[f"$\\sqrt{{{a * a + c * c}}}$", f"${c - a}$", f"${a + 1}$"],
        explanation_zh=f"由勾股定理得另一直角边为 $\\sqrt{{{c}^2 - {a}^2}} = \\sqrt{{{c * c - a * a}}} = {b}$。",
        explanation_en=f"By the Pythagorean theorem, $\\sqrt{{{c}^2 - {a}^2}} = {b}$.",
        misc_codes=("jm_pythagoras_hyp_swap", "jm_sqrt_drop_abs", "jm_similarity_ratio_sq"),
    )


def _jm_m5_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([3, 4, 5])
    p_small = rng.choice([12, 15, 18])
    if unseen:
        # Inverse: given area ratio 1 : k^2, find similarity ratio and corresponding altitude ratio!
        return kc_spec(
            stem_zh=f"已知 $\\triangle ABC \\sim \\triangle DEF$ 且面积之比为 $1:{k * k}$，若 $\\triangle DEF$ 的一边上的高为 ${p_small}$，则 $\\triangle ABC$ 对应高的长为：",
            stem_en=f"$\\triangle ABC \\sim \\triangle DEF$ with area ratio $1:{k * k}$. If an altitude of $DEF$ is ${p_small}$, find the corresponding altitude of $ABC$:",
            correct_zh=f"${fmt_frac(Fraction(p_small, k))}$",
            correct_en=f"${fmt_frac(Fraction(p_small, k))}$",
            distractors_zh=[
                f"${fmt_frac(Fraction(p_small, k * k))}$",
                f"${p_small * k}$",
                f"${p_small}$",
            ],
            distractors_en=[
                f"${fmt_frac(Fraction(p_small, k * k))}$",
                f"${p_small * k}$",
                f"${p_small}$",
            ],
            explanation_zh=f"相似比为 $1:\\sqrt{{{k * k}}}=1:{k}$，对应高之比等于相似比 $1:{k}$，故高为 ${p_small}/{k} = {fmt_frac(Fraction(p_small, k))}$。",
            explanation_en=f"Scale factor is $1:{k}$, so corresponding altitude is ${p_small}/{k}$.",
            misc_codes=(
                "jm_similarity_ratio_sq",
                "jm_geom_angle_cong_err",
                "jm_pythagoras_hyp_swap",
            ),
        )
    return kc_spec(
        stem_zh=f"已知 $\\triangle ABC \\sim \\triangle DEF$ 且相似比为 $1:{k}$，若 $\\triangle ABC$ 的周长为 ${p_small}$，则 $\\triangle DEF$ 的面积与 $\\triangle ABC$ 的面积之比、$\\triangle DEF$ 的周长分别为：",
        stem_en=f"$\\triangle ABC \\sim \\triangle DEF$ with ratio $1:{k}$. If $\\triangle ABC$ has perimeter ${p_small}$, find area ratio $\\text{{Area}}(DEF):\\text{{Area}}(ABC)$ and perimeter of $DEF$:",
        correct_zh=f"${k * k}:1$，周长 ${p_small * k}$",
        correct_en=f"${k * k}:1$, perimeter ${p_small * k}$",
        distractors_zh=[
            f"${k}:1$，周长 ${p_small * k}$",
            f"${k * k}:1$，周长 ${p_small * k * k}$",
            f"${2 * k}:1$，周长 ${p_small * k}$",
        ],
        distractors_en=[
            f"${k}:1$, perimeter ${p_small * k}$",
            f"${k * k}:1$, perimeter ${p_small * k * k}$",
            f"${2 * k}:1$, perimeter ${p_small * k}$",
        ],
        explanation_zh=f"相似三角形周长比等于相似比（$1:{k}$），故周长为 ${p_small * k}$；面积比等于相似比的平方，即 ${k * k}:1$。",
        explanation_en=f"Perimeters scale linearly (${p_small * k}$), while areas scale with the square of the ratio (${k * k}:1$).",
        misc_codes=("jm_similarity_ratio_sq", "jm_geom_angle_cong_err", "jm_pythagoras_hyp_swap"),
    )


def _jm_m6_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    d1 = rng.choice([6, 8, 10])
    d2 = rng.choice([8, 12, 14])
    area = d1 * d2 // 2
    if unseen:
        # Inverse: given rhombus area and one diagonal, find the other diagonal AND perimeter (using 6, 8 -> side 5)!
        a_h, b_h, side = rng.choice([(3, 4, 5), (6, 8, 10), (5, 12, 13)])
        d_a, d_b = 2 * a_h, 2 * b_h
        s_rh = d_a * d_b // 2
        return kc_spec(
            stem_zh=f"已知菱形的面积为 ${s_rh}$，其中一条对角线长为 ${d_a}$，则该菱形的另一条对角线长及周长分别是：",
            stem_en=f"A rhombus has area ${s_rh}$ and one diagonal ${d_a}$. Find the other diagonal and perimeter:",
            correct_zh=f"另一条对角线 ${d_b}$，周长 ${4 * side}$",
            correct_en=f"Diagonal ${d_b}$, perimeter ${4 * side}$",
            distractors_zh=[
                f"另一条对角线 ${d_b // 2}$，周长 ${4 * side}$",
                f"另一条对角线 ${d_b}$，周长 ${2 * side}$",
                f"另一条对角线 ${s_rh // d_a}$，周长 ${4 * (a_h + b_h)}$",
            ],
            distractors_en=[
                f"Diagonal ${d_b // 2}$, perimeter ${4 * side}$",
                f"Diagonal ${d_b}$, perimeter ${2 * side}$",
                f"Diagonal ${s_rh // d_a}$, perimeter ${4 * (a_h + b_h)}$",
            ],
            explanation_zh=f"由 $S = \\frac{{1}}{{2}}d_1 d_2$ 得 $d_2 = \\frac{{2\\times {s_rh}}}{{{d_a}}} = {d_b}$，半对角线为 ${a_h},{b_h}$，由勾股定理得边长 ${side}$，周长 ${4 * side}$。",
            explanation_en=f"$d_2 = 2S/d_1 = {d_b}$; side is $\\sqrt{{{a_h}^2+{b_h}^2}} = {side}$, perimeter ${4 * side}$.",
            misc_codes=(
                "jm_geom_angle_cong_err",
                "jm_pythagoras_hyp_swap",
                "jm_circle_tangent_angle",
            ),
        )
    return kc_spec(
        stem_zh=f"已知菱形的两条对角线长分别为 ${d1}$ 和 ${d2}$，则该菱形的面积为：",
        stem_en=f"A rhombus has diagonals ${d1}$ and ${d2}$. What is its area?",
        correct_zh=f"${area}$",
        correct_en=f"${area}$",
        distractors_zh=[f"${d1 * d2}$", f"${d1 + d2}$", f"${area + d1}$"],
        distractors_en=[f"${d1 * d2}$", f"${d1 + d2}$", f"${area + d1}$"],
        explanation_zh=f"菱形对角线互相垂直，面积等于对角线乘积的一半：$\\frac{{1}}{{2}}\\times {d1}\\times {d2} = {area}$。",
        explanation_en=f"Rhombus diagonals are perpendicular, so area is $\\frac{{1}}{{2}} \\times {d1} \\times {d2} = {area}$.",
        misc_codes=("jm_geom_angle_cong_err", "jm_circle_tangent_angle", "sign_inversion"),
    )


def _jm_m6_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([4, 6, 8])
    m = a + rng.choice([3, 4, 5])
    b = 2 * m - a
    if unseen:
        # Triangle midsegment vs trapezoid area with midsegment and height h!
        h_trap = rng.choice([4, 6])
        area_trap = m * h_trap
        return kc_spec(
            stem_zh=f"已知梯形的中位线长为 ${m}$、高为 ${h_trap}$，则该梯形的面积为：",
            stem_en=f"A trapezoid has midsegment ${m}$ and height ${h_trap}$. Find its area:",
            correct_zh=f"${area_trap}$",
            correct_en=f"${area_trap}$",
            distractors_zh=[f"${area_trap // 2}$", f"${area_trap * 2}$", f"${m + h_trap}$"],
            distractors_en=[f"${area_trap // 2}$", f"${area_trap * 2}$", f"${m + h_trap}$"],
            explanation_zh=f"梯形面积 $= \\frac{{a+b}}{{2}}\\cdot h = m\\cdot h = {m}\\times {h_trap} = {area_trap}$。",
            explanation_en=f"Area equals midsegment times height: ${m}\\times {h_trap} = {area_trap}$.",
            misc_codes=(
                "jm_similarity_ratio_sq",
                "jm_geom_angle_cong_err",
                "jm_circle_tangent_angle",
            ),
        )
    return kc_spec(
        stem_zh=f"梯形上底长为 ${a}$，中位线长为 ${m}$，则该梯形的下底长为：",
        stem_en=f"A trapezoid has top base ${a}$ and midsegment ${m}$. Find the bottom base:",
        correct_zh=f"${b}$",
        correct_en=f"${b}$",
        distractors_zh=[
            f"${((a + m) // 2 if (a + m) % 2 == 0 else m + 1)}$",
            f"${2 * m + a}$",
            f"${m - a}$",
        ],
        distractors_en=[
            f"${((a + m) // 2 if (a + m) % 2 == 0 else m + 1)}$",
            f"${2 * m + a}$",
            f"${m - a}$",
        ],
        explanation_zh=f"由梯形中位线定理 $m = \\frac{{a+b}}{{2}}$，得下底 $b = 2\\times {m} - {a} = {b}$。",
        explanation_en=f"Midsegment $m = \\frac{{a+b}}{{2}}$ gives bottom base $b = 2({m}) - {a} = {b}$.",
        misc_codes=("jm_similarity_ratio_sq", "jm_geom_angle_cong_err", "jm_circle_tangent_angle"),
    )


def _jm_m6_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r, d, half = rng.choice([(5, 3, 4), (10, 6, 8), (13, 5, 12)])
    chord = 2 * half
    if unseen:
        # Inverse: given chord length and distance from center d, find radius R!
        return kc_spec(
            stem_zh=f"在 $\\odot O$ 中，弦 $AB$ 的长为 ${chord}$，圆心 $O$ 到弦 $AB$ 的距离为 ${d}$，则 $\\odot O$ 的半径为：",
            stem_en=f"Chord $AB$ has length ${chord}$ and distance ${d}$ from circle center $O$. Find radius $R$:",
            correct_zh=f"${r}$",
            correct_en=f"${r}$",
            distractors_zh=[f"${half}$", f"${d + half}$", f"${2 * d}$"],
            distractors_en=[f"${half}$", f"${d + half}$", f"${2 * d}$"],
            explanation_zh=f"半弦长为 ${chord}/2 = {half}$，由勾股定理得 $R = \\sqrt{{{half}^2 + {d}^2}} = {r}$。",
            explanation_en=f"Half-chord is ${half}$, so $R = \\sqrt{{{half}^2 + {d}^2}} = {r}$.",
            misc_codes=(
                "jm_circle_tangent_angle",
                "jm_pythagoras_hyp_swap",
                "jm_chord_perp_bisect_cond",
            ),
        )
    return kc_spec(
        stem_zh=f"在半径为 ${r}$ 的圆 $O$ 中，圆心 $O$ 到弦 $AB$ 的距离（弦心距）为 ${d}$，则弦 $AB$ 的长度为：",
        stem_en=f"In a circle of radius ${r}$, the perpendicular distance from the center to chord $AB$ is ${d}$. Find length $AB$:",
        correct_zh=f"${chord}$",
        correct_en=f"${chord}$",
        distractors_zh=[f"${half}$", f"${r + half}$", f"${2 * d}$"],
        distractors_en=[f"${half}$", f"${r + half}$", f"${2 * d}$"],
        explanation_zh=f"由垂径定理与勾股定理，半弦长为 $\\sqrt{{{r}^2 - {d}^2}} = {half}$，故全弦长 $AB = 2\\times {half} = {chord}$。",
        explanation_en=f"Half-chord is $\\sqrt{{{r}^2 - {d}^2}} = {half}$, so full chord $AB = {chord}$.",
        misc_codes=("jm_circle_tangent_angle", "jm_pythagoras_hyp_swap", "sign_inversion"),
    )


def _jm_m6_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    ang_o = rng.choice([100, 110, 130, 140])
    ang_p = 180 - ang_o
    if unseen:
        # Inscribed angle ACB or chord-tangent angle! Given tangent angle APB, find inscribed angle ACB on major arc!
        inscribed = ang_o // 2
        return kc_spec(
            stem_zh=f"从圆外一点 $P$ 引 $\\odot O$ 的两条切线 $PA, PB$（切点 $A, B$），若 $\\angle APB = {ang_p}^\\circ$，点 $C$ 在优弧 $\\widehat{{AB}}$ 上，则圆周角 $\\angle ACB$ 的度数为：",
            stem_en=f"Tangents $PA, PB$ meet at $\\angle APB={ang_p}^\\circ$. For $C$ on major arc $AB$, find inscribed $\\angle ACB$:",
            correct_zh=f"${inscribed}^\\circ$",
            correct_en=f"${inscribed}^\\circ$",
            distractors_zh=[
                f"${ang_o}^\\circ$",
                f"${ang_p}^\\circ$",
                f"${180 - inscribed}^\\circ$",
            ],
            distractors_en=[
                f"${ang_o}^\\circ$",
                f"${ang_p}^\\circ$",
                f"${180 - inscribed}^\\circ$",
            ],
            explanation_zh=f"先求圆心角 $\\angle AOB = 180^\\circ - {ang_p}^\\circ = {ang_o}^\\circ$，再由圆周角定理得 $\\angle ACB = \\frac{{1}}{{2}}\\angle AOB = {inscribed}^\\circ$。",
            explanation_en=f"Central $\\angle AOB = 180^\\circ - {ang_p}^\\circ = {ang_o}^\\circ$, so inscribed $\\angle ACB = {inscribed}^\\circ$.",
            misc_codes=("jm_circle_tangent_angle", "jm_comp_supp_swap", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"从圆外一点 $P$ 引圆 $O$ 的两条切线 $PA, PB$（$A,B$ 为切点），若圆心角 $\\angle AOB = {ang_o}^\\circ$，则 $\\angle APB$ 等于：",
        stem_en=f"Tangents $PA, PB$ from $P$ touch circle $O$ at $A, B$. If $\\angle AOB = {ang_o}^\\circ$, find $\\angle APB$:",
        correct_zh=f"${ang_p}^\\circ$",
        correct_en=f"${ang_p}^\\circ$",
        distractors_zh=[
            f"${ang_o // 2}^\\circ$",
            f"${90 - ang_o // 2}^\\circ$",
            f"${ang_o}^\\circ$",
        ],
        distractors_en=[
            f"${ang_o // 2}^\\circ$",
            f"${90 - ang_o // 2}^\\circ$",
            f"${ang_o}^\\circ$",
        ],
        explanation_zh=f"切线垂直于过切点的半径，$\\angle OAP = \\angle OBP = 90^\\circ$，四边形内角和得 $\\angle APB = 180^\\circ - {ang_o}^\\circ = {ang_p}^\\circ$。",
        explanation_en=f"Since $\\angle OAP = \\angle OBP = 90^\\circ$, $\\angle APB = 180^\\circ - {ang_o}^\\circ = {ang_p}^\\circ$.",
        misc_codes=("jm_circle_tangent_angle", "jm_pythagoras_hyp_swap", "sign_inversion"),
    )


def _jm_m6_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n_deg, r = rng.choice([(60, 6), (90, 4), (120, 3), (120, 6)])
    arc_coeff = Fraction(n_deg * r, 180)
    area_coeff = Fraction(n_deg * r * r, 360)
    if unseen:
        # Inverse: given arc length and radius, find sector area via S = (1/2) * l * R!
        return kc_spec(
            stem_zh=f"已知某扇形的半径 $R = {r}$、弧长 $l = {fmt_frac(arc_coeff)}\\pi$，利用公式 $S = \\frac{{1}}{{2}}lR$ 求该扇形的面积为：",
            stem_en=f"A sector has radius $R={r}$ and arc length $l={fmt_frac(arc_coeff)}\\pi$. Find its area:",
            correct_zh=f"${fmt_frac(area_coeff)}\\pi$",
            correct_en=f"${fmt_frac(area_coeff)}\\pi$",
            distractors_zh=[
                f"${fmt_frac(area_coeff * 2)}\\pi$",
                f"${fmt_frac(arc_coeff)}\\pi$",
                f"${r * r}\\pi$",
            ],
            distractors_en=[
                f"${fmt_frac(area_coeff * 2)}\\pi$",
                f"${fmt_frac(arc_coeff)}\\pi$",
                f"${r * r}\\pi$",
            ],
            explanation_zh=f"由扇形面积弧长公式 $S = \\frac{{1}}{{2}}lR = \\frac{{1}}{{2}}\\times {fmt_frac(arc_coeff)}\\pi\\times {r} = {fmt_frac(area_coeff)}\\pi$。",
            explanation_en=f"Using $S = \\frac{{1}}{{2}}lR$ gives ${fmt_frac(area_coeff)}\\pi$.",
            misc_codes=("jm_circle_tangent_angle", "jm_similarity_ratio_sq", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"已知扇形的圆心角为 ${n_deg}^\\circ$、半径为 ${r}$，则该扇形的面积为：",
        stem_en=f"A sector has central angle ${n_deg}^\\circ$ and radius ${r}$. What is its area?",
        correct_zh=f"${fmt_frac(area_coeff)}\\pi$",
        correct_en=f"${fmt_frac(area_coeff)}\\pi$",
        distractors_zh=[
            f"${fmt_frac(arc_coeff)}\\pi$",
            f"${fmt_frac(area_coeff * 2)}\\pi$",
            f"${r * r}\\pi$",
        ],
        distractors_en=[
            f"${fmt_frac(arc_coeff)}\\pi$",
            f"${fmt_frac(area_coeff * 2)}\\pi$",
            f"${r * r}\\pi$",
        ],
        explanation_zh=f"扇形面积公式 $S = \\frac{{n\\pi R^2}}{{360}} = \\frac{{{n_deg}\\pi \\cdot {r}^2}}{{360}} = {fmt_frac(area_coeff)}\\pi$（注意与弧长 $\\frac{{n\\pi R}}{{180}}$ 区分）。",
        explanation_en=f"Sector area $S = \\frac{{{n_deg}\\pi \\cdot {r}^2}}{{360}} = {fmt_frac(area_coeff)}\\pi$.",
        misc_codes=("jm_circle_tangent_angle", "jm_similarity_ratio_sq", "sign_inversion"),
    )


def _jm_m7_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a, b, c = rng.choice([(3, 4, 5), (5, 12, 13), (8, 15, 17)])
    if unseen:
        # Angle B (swapped opposite/adjacent!)
        return kc_spec(
            stem_zh=f"在 $\\mathrm{{Rt}}\\triangle ABC$ 中，$\\angle C = 90^\\circ$，$BC = {a}$，$AC = {b}$，则锐角 $\\angle B$ 的正弦与余弦 $\\sin B, \\cos B$ 分别是：",
            stem_en=f"In right $\\triangle ABC$ ($\\angle C = 90^\\circ$) with $BC={a}, AC={b}$, find $\\sin B$ and $\\cos B$:",
            correct_zh=f"$\\sin B = \\frac{{{b}}}{{{c}}},\\; \\cos B = \\frac{{{a}}}{{{c}}}$",
            correct_en=f"$\\sin B = \\frac{{{b}}}{{{c}}},\\; \\cos B = \\frac{{{a}}}{{{c}}}$",
            distractors_zh=[
                f"$\\sin B = \\frac{{{a}}}{{{c}}},\\; \\cos B = \\frac{{{b}}}{{{c}}}$",
                f"$\\sin B = \\frac{{{b}}}{{{a}}},\\; \\cos B = \\frac{{{a}}}{{{b}}}$",
                f"$\\sin B = \\frac{{{c}}}{{{b}}},\\; \\cos B = \\frac{{{c}}}{{{a}}}$",
            ],
            distractors_en=[
                f"$\\sin B = \\frac{{{a}}}{{{c}}},\\; \\cos B = \\frac{{{b}}}{{{c}}}$",
                f"$\\sin B = \\frac{{{b}}}{{{a}}},\\; \\cos B = \\frac{{{a}}}{{{b}}}$",
                f"$\\sin B = \\frac{{{c}}}{{{b}}},\\; \\cos B = \\frac{{{c}}}{{{a}}}$",
            ],
            explanation_zh=f"$\\angle B$ 的对边是 $AC={b}$、邻边是 $BC={a}$、斜边 $AB={c}$，故 $\\sin B = \\frac{{{b}}}{{{c}}}, \\cos B = \\frac{{{a}}}{{{c}}}$。",
            explanation_en=f"For $\\angle B$, opposite is $AC={b}$ and adjacent is $BC={a}$.",
            misc_codes=("jm_trig_ratio_sides_swap", "jm_pythagoras_hyp_swap", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"在 $\\mathrm{{Rt}}\\triangle ABC$ 中，$\\angle C = 90^\\circ$，$BC = {a}$，$AC = {b}$，则 $\\sin A$ 与 $\\tan A$ 分别是：",
        stem_en=f"In right $\\triangle ABC$ ($\\angle C = 90^\\circ$) with $BC={a}, AC={b}$, find $\\sin A$ and $\\tan A$:",
        correct_zh=f"$\\sin A = \\frac{{{a}}}{{{c}}},\\; \\tan A = \\frac{{{a}}}{{{b}}}$",
        correct_en=f"$\\sin A = \\frac{{{a}}}{{{c}}},\\; \\tan A = \\frac{{{a}}}{{{b}}}$",
        distractors_zh=[
            f"$\\sin A = \\frac{{{b}}}{{{c}}},\\; \\tan A = \\frac{{{b}}}{{{a}}}$",
            f"$\\sin A = \\frac{{{a}}}{{{b}}},\\; \\tan A = \\frac{{{a}}}{{{c}}}$",
            f"$\\sin A = \\frac{{{b}}}{{{c}}},\\; \\tan A = \\frac{{{a}}}{{{b}}}$",
        ],
        distractors_en=[
            f"$\\sin A = \\frac{{{b}}}{{{c}}},\\; \\tan A = \\frac{{{b}}}{{{a}}}$",
            f"$\\sin A = \\frac{{{a}}}{{{b}}},\\; \\tan A = \\frac{{{a}}}{{{c}}}$",
            f"$\\sin A = \\frac{{{b}}}{{{c}}},\\; \\tan A = \\frac{{{a}}}{{{b}}}$",
        ],
        explanation_zh=f"斜边 $AB = \\sqrt{{{a}^2+{b}^2}} = {c}$；$\\angle A$ 对边为 $BC={a}$、邻边为 $AC={b}$，故 $\\sin A = \\frac{{{a}}}{{{c}}},\\;\\tan A = \\frac{{{a}}}{{{b}}}$。",
        explanation_en=f"Hypotenuse $AB={c}$; opposite $BC={a}$, adjacent $AC={b}$, so $\\sin A={a}/{c}$ and $\\tan A={a}/{b}$.",
        misc_codes=("jm_trig_ratio_sides_swap", "jm_pythagoras_hyp_swap", "sign_inversion"),
    )


def _jm_m7_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([4, 6, 8])
    ans = k // 2 + 1
    if unseen:
        # 2*cos 60° + sqrt(3)*tan 30° = 1 + 1 = 2; or k*cos 60° - sqrt(2)*sin 45° = k//2 - 1!
        ans_u = k // 2 - 1
        return kc_spec(
            stem_zh=f"计算特殊锐角三角函数表达式 ${k}\\cos 60^\\circ - \\sqrt{{2}}\\sin 45^\\circ$ 的值为：",
            stem_en=f"Evaluate ${k}\\cos 60^\\circ - \\sqrt{{2}}\\sin 45^\\circ$:",
            correct_zh=f"${ans_u}$",
            correct_en=f"${ans_u}$",
            distractors_zh=[f"${k}$", f"${k // 2 + 1}$", f"${k // 2}$"],
            distractors_en=[f"${k}$", f"${k // 2 + 1}$", f"${k // 2}$"],
            explanation_zh=f"代入 $\\cos 60^\\circ = \\frac{{1}}{{2}}$、$\\sin 45^\\circ = \\frac{{\\sqrt{{2}}}}{{2}}$，得 ${k}\\times\\frac{{1}}{{2}} - \\sqrt{{2}}\\times\\frac{{\\sqrt{{2}}}}{{2}} = {k // 2} - 1 = {ans_u}$。",
            explanation_en=f"With $\\cos 60^\\circ = 1/2$ and $\\sin 45^\\circ = \\sqrt{{2}}/2$, value is ${ans_u}$.",
            misc_codes=("jm_trig_ratio_sides_swap", "jm_sqrt_drop_abs", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"计算特殊角三角函数表达式 ${k}\\sin 30^\\circ + \\tan^2 45^\\circ$ 的值：",
        stem_en=f"Evaluate ${k}\\sin 30^\\circ + \\tan^2 45^\\circ$:",
        correct_zh=f"${ans}$",
        correct_en=f"${ans}$",
        distractors_zh=[f"${k + 1}$", f"${ans + 1}$", f"${k // 2}$"],
        distractors_en=[f"${k + 1}$", f"${ans + 1}$", f"${k // 2}$"],
        explanation_zh=f"代入 $\\sin 30^\\circ = \\frac{{1}}{{2}}$ 与 $\\tan 45^\\circ = 1$，得 ${k}\\times\\frac{{1}}{{2}} + 1^2 = {ans}$。",
        explanation_en=f"With $\\sin 30^\\circ = 1/2$ and $\\tan 45^\\circ = 1$, we get ${k}(1/2) + 1 = {ans}$.",
        misc_codes=("jm_trig_ratio_sides_swap", "jm_sqrt_drop_abs", "sign_inversion"),
    )


def _jm_m7_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a, b, c = rng.choice([(3, 4, 5), (5, 12, 13), (8, 15, 17)])
    if unseen:
        # Given tan(alpha) = a/b, find sin(alpha)!
        return kc_spec(
            stem_zh=f"已知 $\\alpha$ 为锐角且 $\\tan\\alpha = \\frac{{{a}}}{{{b}}}$，则 $\\sin\\alpha$ 的值为：",
            stem_en=f"If $\\alpha$ is acute and $\\tan\\alpha = \\frac{{{a}}}{{{b}}}$, find $\\sin\\alpha$:",
            correct_zh=f"$\\frac{{{a}}}{{{c}}}$",
            correct_en=f"$\\frac{{{a}}}{{{c}}}$",
            distractors_zh=[
                f"$\\frac{{{b}}}{{{c}}}$",
                f"$\\frac{{{b}}}{{{a}}}$",
                f"$\\frac{{{c}}}{{{a}}}$",
            ],
            distractors_en=[
                f"$\\frac{{{b}}}{{{c}}}$",
                f"$\\frac{{{b}}}{{{a}}}$",
                f"$\\frac{{{c}}}{{{a}}}$",
            ],
            explanation_zh=f"构造直角三角形对边 ${a}$、邻边 ${b}$，则斜边 ${c}$，故 $\\sin\\alpha = \\frac{{{a}}}{{{c}}}$。",
            explanation_en=f"Opposite ${a}$, adjacent ${b}$, hypotenuse ${c}$ gives $\\sin\\alpha = {a}/{c}$.",
            misc_codes=("jm_trig_ratio_sides_swap", "jm_pythagoras_hyp_swap", "formula_misapplied"),
        )
    return kc_spec(
        stem_zh=f"已知 $\\alpha$ 为锐角且 $\\cos\\alpha = \\frac{{{b}}}{{{c}}}$，则 $\\tan\\alpha$ 的值为：",
        stem_en=f"If $\\alpha$ is acute and $\\cos\\alpha = \\frac{{{b}}}{{{c}}}$, find $\\tan\\alpha$:",
        correct_zh=f"$\\frac{{{a}}}{{{b}}}$",
        correct_en=f"$\\frac{{{a}}}{{{b}}}$",
        distractors_zh=[
            f"$\\frac{{{b}}}{{{a}}}$",
            f"$\\frac{{{a}}}{{{c}}}$",
            f"$-\\frac{{{a}}}{{{b}}}$",
        ],
        distractors_en=[
            f"$\\frac{{{b}}}{{{a}}}$",
            f"$\\frac{{{a}}}{{{c}}}$",
            f"$-\\frac{{{a}}}{{{b}}}$",
        ],
        explanation_zh=f"由 $\\sin^2\\alpha + \\cos^2\\alpha = 1$ 且 $\\alpha$ 为锐角得 $\\sin\\alpha = \\frac{{{a}}}{{{c}}}$，从而 $\\tan\\alpha = \\frac{{\\sin\\alpha}}{{\\cos\\alpha}} = \\frac{{{a}}}{{{b}}}$。",
        explanation_en=f"Since $\\alpha$ is acute, $\\sin\\alpha = \\frac{{{a}}}{{{c}}}$, hence $\\tan\\alpha = \\frac{{{a}}}{{{b}}}$.",
        misc_codes=("jm_trig_ratio_sides_swap", "formula_misapplied", "sign_inversion"),
    )


def _jm_m7_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    h = rng.choice([10, 15, 20])
    if unseen:
        # Given slope i = 1 : 2.4 (or 3:4 -> 1:4/3) and vertical rise h, find horizontal run AND slope length!
        h_u = rng.choice([6, 9, 12])
        run_u = h_u * 4 // 3
        hyp_u = h_u * 5 // 3
        return kc_spec(
            stem_zh=f"某水库大坝背水坡的坡度为 $i = 3:4$，若坡面铅直高度为 ${h_u}\\text{{ m}}$，则该斜坡的水平宽度与坡面长度分别是：",
            stem_en=f"A dam slope has grade $i = 3:4$ and vertical height ${h_u}\\text{{ m}}$. Find horizontal run and slope length:",
            correct_zh=f"水平宽度 ${run_u}\\text{{ m}}$，坡面长 ${hyp_u}\\text{{ m}}$",
            correct_en=f"Run ${run_u}\\text{{ m}}$, slope ${hyp_u}\\text{{ m}}$",
            distractors_zh=[
                f"水平宽度 ${hyp_u}\\text{{ m}}$，坡面长 ${run_u}\\text{{ m}}$",
                f"水平宽度 ${h_u * 3 // 4}\\text{{ m}}$，坡面长 ${hyp_u}\\text{{ m}}$",
                f"水平宽度 ${run_u}\\text{{ m}}$，坡面长 ${h_u + run_u}\\text{{ m}}$",
            ],
            distractors_en=[
                f"Run ${hyp_u}$ m, slope ${run_u}$ m",
                f"Run ${h_u * 3 // 4}$ m",
                f"Slope ${h_u + run_u}$ m",
            ],
            explanation_zh=f"坡度 $i = h:l = 3:4$（铅直高比水平宽），故水平宽 ${run_u}\\text{{ m}}$，由勾股定理坡面长 $\\sqrt{{{h_u}^2+{run_u}^2}} = {hyp_u}\\text{{ m}}$。",
            explanation_en=f"Grade $i = \\text{{rise}}/\\text{{run}} = 3/4$ gives run ${run_u}$ m and slope ${hyp_u}$ m.",
            misc_codes=(
                "jm_trig_slope_ratio_invert",
                "jm_trig_ratio_sides_swap",
                "jm_pythagoras_hyp_swap",
            ),
        )
    return kc_spec(
        stem_zh=f"某山坡坡度 $i = 1:\\sqrt{{3}}$，一人沿斜坡向上行走了 ${2 * h}\\text{{ m}}$，则其上升的铅直高度为：",
        stem_en=f"A ramp has slope $i = 1:\\sqrt{{3}}$. After walking ${2 * h}\\text{{ m}}$ up the ramp, what vertical height is gained?",
        correct_zh=f"${h}\\text{{ m}}$",
        correct_en=f"${h}\\text{{ m}}$",
        distractors_zh=[
            f"${h}\\sqrt{{3}}\\text{{ m}}$",
            f"${2 * h}\\text{{ m}}$",
            f"${h}\\sqrt{{2}}\\text{{ m}}$",
        ],
        distractors_en=[
            f"${h}\\sqrt{{3}}\\text{{ m}}$",
            f"${2 * h}\\text{{ m}}$",
            f"${h}\\sqrt{{2}}\\text{{ m}}$",
        ],
        explanation_zh=f"坡度 $i = \\tan\\alpha = \\frac{{1}}{{\\sqrt{{3}}}} \\implies \\alpha = 30^\\circ$，铅直高度 $h = {2 * h}\\sin 30^\\circ = {h}\\text{{ m}}$。",
        explanation_en=f"Slope $\\tan\\alpha = 1/\\sqrt{{3}}$ implies $\\alpha = 30^\\circ$, so height $= {2 * h}\\sin 30^\\circ = {h}\\text{{ m}}$.",
        misc_codes=("jm_trig_ratio_sides_swap", "jm_linear_slope_int_swap", "sign_inversion"),
    )


def _jm_m7_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    h = rng.choice([4, 6, 8])
    if unseen:
        # Inverse: given BC = 2h and angle B = 30, A = 45, find base AB = h*(sqrt(3) + 1)!
        return kc_spec(
            stem_zh=f"在 $\\triangle ABC$ 中，$\\angle A = 45^\\circ$，$\\angle B = 30^\\circ$，已知 $BC = {2 * h}$，则底边 $AB$ 的长为：",
            stem_en=f"In $\\triangle ABC$, $\\angle A = 45^\\circ, \\angle B = 30^\\circ$, and $BC = {2 * h}$. Find side $AB$:",
            correct_zh=f"${h}(\\sqrt{{3}} + 1)$",
            correct_en=f"${h}(\\sqrt{{3}} + 1)$",
            distractors_zh=[
                f"${h}(\\sqrt{{3}} - 1)$",
                f"${2 * h}\\sqrt{{3}}$",
                f"${h}(\\sqrt{{2}} + 1)$",
            ],
            distractors_en=[
                f"${h}(\\sqrt{{3}} - 1)$",
                f"${2 * h}\\sqrt{{3}}$",
                f"${h}(\\sqrt{{2}} + 1)$",
            ],
            explanation_zh=f"过 $C$ 作高 $CD \\perp AB$，由 $BC={2 * h}, \\angle B=30^\\circ$ 得 $CD={h}, BD={h}\\sqrt{{3}}$；再由 $\\angle A=45^\\circ$ 得 $AD={h}$，故 $AB={h}(\\sqrt{{3}}+1)$。",
            explanation_en=f"Altitude $CD={h}$, $BD={h}\\sqrt{{3}}$, $AD={h}$, so $AB={h}(\\sqrt{{3}}+1)$.",
            misc_codes=("jm_trig_ratio_sides_swap", "jm_pythagoras_hyp_swap", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"在 $\\triangle ABC$ 中，$\\angle A = 45^\\circ$，$\\angle B = 30^\\circ$，过 $C$ 作高 $CD \\perp AB$ 且 $CD = {h}$，则边 $BC$ 与 $AD$ 的长分别为：",
        stem_en=f"In $\\triangle ABC$, $\\angle A=45^\\circ, \\angle B=30^\\circ$, altitude $CD \\perp AB$ has length $CD={h}$. Find $BC$ and $AD$:",
        correct_zh=f"$BC = {2 * h},\\; AD = {h}$",
        correct_en=f"$BC = {2 * h},\\; AD = {h}$",
        distractors_zh=[
            f"$BC = {h}\\sqrt{{3}},\\; AD = {h}$",
            f"$BC = {2 * h},\\; AD = {h}\\sqrt{{2}}$",
            f"$BC = {h}\\sqrt{{2}},\\; AD = {h}$",
        ],
        distractors_en=[
            f"$BC = {h}\\sqrt{{3}},\\; AD = {h}$",
            f"$BC = {2 * h},\\; AD = {h}\\sqrt{{2}}$",
            f"$BC = {h}\\sqrt{{2}},\\; AD = {h}$",
        ],
        explanation_zh=f"在 $\\mathrm{{Rt}}\\triangle BCD$ 中 $\\angle B=30^\\circ$ 故 $BC = 2CD = {2 * h}$；在等腰直角 $\\triangle ACD$ 中 $AD = CD = {h}$。",
        explanation_en=f"In right $\\triangle BCD$, $BC = 2\\,CD = {2 * h}$; in right $\\triangle ACD$, $AD = CD = {h}$.",
        misc_codes=("jm_trig_ratio_sides_swap", "jm_pythagoras_hyp_swap", "sign_inversion"),
    )


def _jm_m7_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([4, 6, 8])
    b = rng.choice([5, 6, 7])
    area = a * b // 2
    if unseen:
        # Angle A = 120° (obtuse angle sin 120 = sqrt(3)/2)!
        return kc_spec(
            stem_zh=f"在钝角 $\\triangle ABC$ 中，$AB = {a}$，$AC = {b}$，夹角 $\\angle A = 120^\\circ$，则 $\\triangle ABC$ 的面积为：",
            stem_en=f"In obtuse $\\triangle ABC$, $AB = {a}, AC = {b}$, and $\\angle A = 120^\\circ$. Find the area:",
            correct_zh=f"${fmt_frac(Fraction(area, 2))}\\sqrt{{3}}$",
            correct_en=f"${fmt_frac(Fraction(area, 2))}\\sqrt{{3}}$",
            distractors_zh=[
                f"${fmt_frac(Fraction(area, 2))}$",
                f"${area}\\sqrt{{3}}$",
                f"$-{fmt_frac(Fraction(area, 2))}\\sqrt{{3}}$",
            ],
            distractors_en=[
                f"${fmt_frac(Fraction(area, 2))}$",
                f"${area}\\sqrt{{3}}$",
                f"$-{fmt_frac(Fraction(area, 2))}\\sqrt{{3}}$",
            ],
            explanation_zh=f"过 $B$ 作直线 $AC$ 的垂线，垂足在 $CA$ 的延长线上。高 $h = {a}\\sin 60^\\circ = {a}\\cdot\\frac{{\\sqrt{{3}}}}{{2}}$，面积 $S = \\frac{{1}}{{2}}\\cdot {b}\\cdot h = {fmt_frac(Fraction(area, 2))}\\sqrt{{3}}$。",
            explanation_en=f"The altitude is ${a}\\sin 60^\\circ$, so the area is $\\frac{{1}}{{2}}({a})({b})\\sin 60^\\circ = {fmt_frac(Fraction(area, 2))}\\sqrt{{3}}$.",
            misc_codes=("jm_trig_ratio_sides_swap", "jm_similarity_ratio_sq", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"在 $\\triangle ABC$ 中，已知 $AB = {a}$，$AC = {b}$，$\\angle A = 30^\\circ$，则 $\\triangle ABC$ 的面积为：",
        stem_en=f"In $\\triangle ABC$, $AB = {a}$, $AC = {b}$, and $\\angle A = 30^\\circ$. Find the area:",
        correct_zh=f"${fmt_frac(Fraction(area, 2))}$",
        correct_en=f"${fmt_frac(Fraction(area, 2))}$",
        distractors_zh=[f"${area}$", f"${fmt_frac(Fraction(area, 2))}\\sqrt{{3}}$", f"${a * b}$"],
        distractors_en=[f"${area}$", f"${fmt_frac(Fraction(area, 2))}\\sqrt{{3}}$", f"${a * b}$"],
        explanation_zh=f"利用三角形面积公式 $S = \\frac{{1}}{{2}}\\cdot AB\\cdot AC\\cdot\\sin A = \\frac{{1}}{{2}}\\times {a}\\times {b}\\times \\frac{{1}}{{2}} = {fmt_frac(Fraction(area, 2))}$。",
        explanation_en=f"Area $= \\frac{{1}}{{2}}({a})({b})\\sin 30^\\circ = {fmt_frac(Fraction(area, 2))}$.",
        misc_codes=("jm_trig_ratio_sides_swap", "jm_similarity_ratio_sq", "sign_inversion"),
    )


def _jm_m8_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    x0 = rng.choice([-5, -2, 4])
    y0 = rng.choice([3, -6, 7])
    if unseen:
        # Reflection across ORIGIN + translation!
        dx = 3
        return kc_spec(
            stem_zh=f"将点 $P({x0}, {y0})$ 先关于原点对称，再向右平移 ${dx}$ 个单位，所得新点的坐标为：",
            stem_en=f"Reflect $P({x0}, {y0})$ across the origin, then shift right {dx} units. New coordinates:",
            correct_zh=f"$({-x0 + dx}, {-y0})$",
            correct_en=f"$({-x0 + dx}, {-y0})$",
            distractors_zh=[f"$({-x0 - dx}, {-y0})$", f"$({x0}, {-y0})$", f"$({-x0}, {y0})$"],
            distractors_en=[f"$({-x0 - dx}, {-y0})$", f"$({x0}, {-y0})$", f"$({-x0}, {y0})$"],
            explanation_zh=f"关于原点对称得 $({-x0}, {-y0})$，向右平移 ${dx}$ 横坐标加 ${dx}$ 得 $({-x0 + dx}, {-y0})$。",
            explanation_en=f"Origin reflection gives $({-x0}, {-y0})$, then $+{dx}$ in $x$ gives $({-x0 + dx}, {-y0})$.",
            misc_codes=("jm_coord_sym_stat_err", "jm_coord_translate_sign_flip", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"在平面直角坐标系中，点 $P({x0}, {y0})$ 关于 $y$ 轴对称的点 $P'$ 的坐标为：",
        stem_en=f"What is the reflection of $P({x0}, {y0})$ across the $y$-axis?",
        correct_zh=f"$({-x0}, {y0})$",
        correct_en=f"$({-x0}, {y0})$",
        distractors_zh=[f"$({x0}, {-y0})$", f"$({-x0}, {-y0})$", f"$({y0}, {x0})$"],
        distractors_en=[f"$({x0}, {-y0})$", f"$({-x0}, {-y0})$", f"$({y0}, {x0})$"],
        explanation_zh=f"关于 $y$ 轴对称时，纵坐标不变、横坐标互为相反数，故 $P'({-x0}, {y0})$。",
        explanation_en=f"Reflecting across the $y$-axis negates $x$ and keeps $y$, giving $({-x0}, {y0})$.",
        misc_codes=("jm_coord_sym_stat_err", "jm_linear_slope_int_swap", "sign_inversion"),
    )


def _jm_m8_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    x1, y1 = rng.choice([(1, 2), (-1, 3), (2, -1)])
    dx, dy = rng.choice([(3, 4), (6, 8), (5, 12)])
    x2, y2 = (x1 + dx, y1 + dy)
    dist = int(math.isqrt(dx * dx + dy * dy))
    if unseen:
        # Midpoint coordinates M((x1+x2)/2, (y1+y2)/2) — using 2*dx, 2*dy so midpoint is always integers!
        x2m, y2m = x1 + 2 * dx, y1 + 2 * dy
        mx, my = x1 + dx, y1 + dy
        return kc_spec(
            stem_zh=f"已知平面上两点 $A({x1}, {y1})$ 与 $B({x2m}, {y2m})$，则线段 $AB$ 的中点坐标为：",
            stem_en=f"Find the midpoint of $A({x1}, {y1})$ and $B({x2m}, {y2m})$:",
            correct_zh=f"$({mx}, {my})$",
            correct_en=f"$({mx}, {my})$",
            distractors_zh=[
                f"$({dx}, {dy})$",
                f"$({x2m - x1}, {y2m - y1})$",
                f"$({mx + x1}, {my + y1})$",
            ],
            distractors_en=[
                f"$({dx}, {dy})$",
                f"$({x2m - x1}, {y2m - y1})$",
                f"$({mx + x1}, {my + y1})$",
            ],
            explanation_zh=f"中点坐标公式 $(\\frac{{x_1+x_2}}{{2}}, \\frac{{y_1+y_2}}{{2}}) = ({mx}, {my})$（切勿误作坐标差）。",
            explanation_en=f"Midpoint is $(\\frac{{{x1}+{x2m}}}{{2}}, \\frac{{{y1}+{y2m}}}{{2}}) = ({mx}, {my})$.",
            misc_codes=("jm_coord_dist_midpoint_mix", "jm_coord_sym_stat_err", "sign_inversion"),
        )
    return kc_spec(
        stem_zh=f"平面上两点 $A({x1}, {y1})$ 与 $B({x2}, {y2})$ 之间的距离 $AB$ 为：",
        stem_en=f"Find the distance between $A({x1}, {y1})$ and $B({x2}, {y2})$:",
        correct_zh=f"${dist}$",
        correct_en=f"${dist}$",
        distractors_zh=[f"${dx + dy}$", f"${abs(dx - dy)}$", f"${dist * dist}$"],
        distractors_en=[f"${dx + dy}$", f"${abs(dx - dy)}$", f"${dist * dist}$"],
        explanation_zh=f"距离 $AB = \\sqrt{{({x2}-({x1}))^2 + ({y2}-({y1}))^2}} = \\sqrt{{{dx}^2 + {dy}^2}} = {dist}$。",
        explanation_en=f"$AB = \\sqrt{{{dx}^2 + {dy}^2}} = {dist}$.",
        misc_codes=("jm_coord_sym_stat_err", "jm_pythagoras_hyp_swap", "sign_inversion"),
    )


def _jm_m8_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    base = rng.choice([2, 3, 5])
    data = [base, base + 2, base + 2, base + 4, base + 7]
    med = base + 2
    mean = Fraction(sum(data), 5)
    if unseen:
        x_miss = base + 9
        known = [base, base + 2, base + 4, base + 5]

        m_int = (sum(known) + x_miss) // 5
        return kc_spec(
            stem_zh=f"已知五个数 ${known[0]}, {known[1]}, {known[2]}, {known[3]}, x$ 的平均数为 ${m_int}$，则 $x$ 的值与这五个数排序后的中位数分别是：",
            stem_en=f"Five numbers ${known[0]}, {known[1]}, {known[2]}, {known[3]}, x$ have mean ${m_int}$. Find $x$ and the median:",
            correct_zh=f"$x = {x_miss}$，中位数 ${base + 4}$",
            correct_en=f"$x = {x_miss}$, median ${base + 4}$",
            distractors_zh=[
                f"$x = {x_miss - 4}$，中位数 ${base + 2}$",
                f"$x = {x_miss}$，中位数 ${base + 2}$",
                f"$x = {m_int}$，中位数 ${base + 4}$",
            ],
            distractors_en=[
                f"$x = {x_miss - 4}$, median ${base + 2}$",
                f"$x = {x_miss}$, median ${base + 2}$",
                f"$x = {m_int}$, median ${base + 4}$",
            ],
            explanation_zh=f"总和为 $5\\times {m_int} = {5 * m_int}$，故 $x = {x_miss}$；排序后为 ${known[0]}, {known[1]}, {known[2]}, {known[3]}, {x_miss}$，中位数是 ${base + 4}$。",
            explanation_en=f"Sum is ${5 * m_int}$, so $x={x_miss}$ and sorted median is ${base + 4}$.",
            misc_codes=(
                "jm_stat_median_unsorted",
                "jm_coord_sym_stat_err",
                "jm_weighted_mean_denom_err",
            ),
        )
    return kc_spec(
        stem_zh=f"一组数据 ${data[0]}, {data[1]}, {data[2]}, {data[3]}, {data[4]}$ 的中位数与平均数分别是：",
        stem_en=f"Find the median and mean of ${data[0]}, {data[1]}, {data[2]}, {data[3]}, {data[4]}$:",
        correct_zh=f"中位数 ${med}$，平均数 ${fmt_frac(mean)}$",
        correct_en=f"median ${med}$, mean ${fmt_frac(mean)}$",
        distractors_zh=[
            f"中位数 ${base + 4}$，平均数 ${fmt_frac(mean)}$",
            f"中位数 ${med}$，平均数 ${med}$",
            f"中位数 ${base}$，平均数 ${fmt_frac(mean + 1)}$",
        ],
        distractors_en=[
            f"median ${base + 4}$, mean ${fmt_frac(mean)}$",
            f"median ${med}$, mean ${med}$",
            f"median ${base}$, mean ${fmt_frac(mean + 1)}$",
        ],
        explanation_zh=f"有序数列第 3 个数为中位数 ${med}$；五数之和为 ${sum(data)}$，平均数为 ${fmt_frac(mean)}$。",
        explanation_en=f"Middle sorted value is ${med}$; sum ${sum(data)}/5 = {fmt_frac(mean)}$.",
        misc_codes=("jm_coord_sym_stat_err", "jm_combine_unlike_terms", "sign_inversion"),
    )


def _jm_m8_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    red = rng.choice([2, 3])
    blue = rng.choice([3, 4])
    tot = red + blue
    prob = Fraction(2 * red * blue, tot * (tot - 1))
    if unseen:
        # WITH replacement (放回) contrast! Probability of 1 red and 1 white when drawing WITH replacement!
        prob_rep = Fraction(2 * red * blue, tot * tot)
        return kc_spec(
            stem_zh=f"不透明袋中有 ${red}$ 个红球和 ${blue}$ 个白球，各球除颜色外均相同。先随机摸出 $1$ 个球记下颜色后放回搅匀，再摸出 $1$ 个球，两次摸到恰好一红一白的概率为：",
            stem_en=f"A bag has ${red}$ red and ${blue}$ white balls. Draw $2$ WITH replacement; probability of $1$ red and $1$ white:",
            correct_zh=f"${fmt_frac(prob_rep)}$",
            correct_en=f"${fmt_frac(prob_rep)}$",
            distractors_zh=[
                f"${fmt_frac(prob)}$",
                f"${fmt_frac(Fraction(red * blue, tot * tot))}$",
                f"${fmt_frac(Fraction(red + blue - 1, tot * tot))}$",
            ],
            distractors_en=[
                f"${fmt_frac(prob)}$",
                f"${fmt_frac(Fraction(red * blue, tot * tot))}$",
                f"${fmt_frac(Fraction(red + blue - 1, tot * tot))}$",
            ],
            explanation_zh=f"给每个球编号，放回摸球共有 ${tot}^2 = {tot * tot}$ 种等可能结果，其中（红，白）与（白，红）共 $2\\times {red}\\times {blue} = {2 * red * blue}$ 种，概率 ${fmt_frac(prob_rep)}$。",
            explanation_en=f"With replacement has ${tot * tot}$ outcomes and $2({red})({blue})$ matching pairs, giving ${fmt_frac(prob_rep)}$.",
            misc_codes=(
                "jm_prob_replace_vs_noreplace",
                "jm_coord_sym_stat_err",
                "jm_fraction_add_denom",
            ),
        )
    return kc_spec(
        stem_zh=f"不透明袋中有 ${red}$ 个红球和 ${blue}$ 个白球，各球除颜色外均相同。从中随机连续摸出 $2$ 个球，中途不放回。恰好一红一白的概率为：",
        stem_en=f"A bag has ${red}$ red and ${blue}$ white balls. Draw $2$ without replacement; probability of $1$ red and $1$ white:",
        correct_zh=f"${fmt_frac(prob)}$",
        correct_en=f"${fmt_frac(prob)}$",
        distractors_zh=[
            f"${fmt_frac(Fraction(red * blue, tot * tot))}$",
            f"${fmt_frac(Fraction(red * blue, tot * (tot - 1)))}$",
            f"${fmt_frac(Fraction(red + blue - 1, tot * (tot - 1)))}$",
        ],
        distractors_en=[
            f"${fmt_frac(Fraction(red * blue, tot * tot))}$",
            f"${fmt_frac(Fraction(red * blue, tot * (tot - 1)))}$",
            f"${fmt_frac(Fraction(red + blue - 1, tot * (tot - 1)))}$",
        ],
        explanation_zh=f"给每个球编号，不放回时按先后顺序共有 ${tot}\\times {tot - 1} = {tot * (tot - 1)}$ 种等可能结果，其中一红一白（红白或白红）共 $2\\times {red}\\times {blue} = {2 * red * blue}$ 种，概率为 ${fmt_frac(prob)}$。",
        explanation_en=f"Tree diagram without replacement has ${tot}\\times {tot - 1} = {tot * (tot - 1)}$ equally likely outcomes; $1$ red and $1$ white occurs $2\\times {red}\\times {blue}={2 * red * blue}$ times, giving ${fmt_frac(prob)}$.",
        misc_codes=("jm_coord_sym_stat_err", "jm_fraction_add_denom", "sign_inversion"),
    )


def _jm_m8_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    sample_n = rng.choice([100, 200])
    good = rng.choice([88, 92, 95]) if sample_n == 100 else rng.choice([176, 184, 190])
    pop = rng.choice([1000, 2000])
    est = good * pop // sample_n
    if unseen:
        # Mark-recapture fish pond estimation! Tagged M, catch n with m tagged -> N = M*n/m
        tagged = rng.choice([40, 50])
        caught = rng.choice([60, 80])
        recap = rng.choice([4, 5])
        est_fish = tagged * caught // recap
        return kc_spec(
            stem_zh=f"用“标记重捕法”估算池塘鱼的总数：先捕捞 ${tagged}$ 条鱼做标记后放回，假定鱼群总数稳定、标记保留且鱼群已充分混合。几天后随机捕捞 ${caught}$ 条鱼发现其中有标记的鱼 ${recap}$ 条。据此估算池塘鱼约有：",
            stem_en=f"Capture-recapture: ${tagged}$ fish are tagged. Later, a catch of ${caught}$ has ${recap}$ tagged. Estimate total fish:",
            correct_zh=f"${est_fish}$ 条",
            correct_en=f"${est_fish}$ fish",
            distractors_zh=[
                f"${tagged * recap}$ 条",
                f"${caught * recap}$ 条",
                f"${est_fish * 2}$ 条",
            ],
            distractors_en=[
                f"${tagged * recap}$ fish",
                f"${caught * recap}$ fish",
                f"${est_fish * 2}$ fish",
            ],
            explanation_zh=f"以重捕样本的标记比例估计总体的标记比例，列出 $\\frac{{{tagged}}}{{N}} \\approx \\frac{{{recap}}}{{{caught}}}$ 解得 $N \\approx \\frac{{{tagged}\\times {caught}}}{{{recap}}} = {est_fish}$ 条。",
            explanation_en=f"Assuming thorough mixing, no tag loss and a stable population, use ${tagged}/N \\approx {recap}/{caught}$ to estimate $N\\approx {est_fish}$.",
            misc_codes=(
                "jm_coord_sym_stat_err",
                "jm_prob_freq_vs_theory",
                "jm_linear_slope_int_swap",
            ),
        )
    return kc_spec(
        stem_zh=f"某批次共 ${pop}$ 件产品，随机抽检 ${sample_n}$ 件发现合格 ${good}$ 件，据此估计该批次合格产品约有：",
        stem_en=f"In a lot of ${pop}$ items, a random sample of ${sample_n}$ has ${good}$ passing. Estimated passing count in the lot:",
        correct_zh=f"${est}$ 件",
        correct_en=f"${est}$ items",
        distractors_zh=[f"${pop - est}$ 件", f"${good * 2}$ 件", f"${est - 100}$ 件"],
        distractors_en=[f"${pop - est}$ items", f"${good * 2}$ items", f"${est - 100}$ items"],
        explanation_zh=f"样本合格率为 $\\frac{{{good}}}{{{sample_n}}}$，估计总体合格数为 ${pop}\\times\\frac{{{good}}}{{{sample_n}}} = {est}$ 件。",
        explanation_en=f"Sample pass rate ${good}/{sample_n}$ applied to ${pop}$ yields ${est}$ items.",
        misc_codes=("jm_coord_sym_stat_err", "jm_linear_slope_int_swap", "sign_inversion"),
    )


def _jm_m1_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a, b, c = rng.choice([(5, 3, 6), (4, 7, 2), (6, 2, 5), (3, 8, 4)])
    ans = a - b + c
    if unseen:
        # Algebraic parentheses removal with negative coefficient! 2*x - (3*x - c) -> -x + c
        return kc_spec(
            stem_zh=rf"化简含字母去括号表达式：$2x - (3x - {c})$ 的最简结果是：",
            stem_en=rf"Simplify $2x - (3x - {c})$:",
            correct_zh=rf"$-x + {c}$",
            correct_en=rf"$-x + {c}$",
            distractors_zh=[rf"$-x - {c}$", rf"$5x - {c}$", rf"$x + {c}$"],
            distractors_en=[rf"$-x - {c}$", rf"$5x - {c}$", rf"$x + {c}$"],
            misc_codes=("jm_paren_minus_partial", "sign_inversion", "jm_combine_unlike_terms"),
            explanation_zh=rf"括号前是负号，去括号各项均变号：$2x - 3x + {c} = -x + {c}$。",
            explanation_en=rf"Distributing minus gives $2x - 3x + {c} = -x + {c}$.",
            steps_zh=("去负括号各项全变号", rf"化为 $2x - 3x + {c}$", rf"合并同类项得 $-x + {c}$"),
        )
    return kc_spec(
        stem_zh=rf"计算有理数去括号运算：${a} - ({b} - {c})$ 的值为：",
        stem_en=rf"Evaluate the signed arithmetic expression ${a} - ({b} - {c})$:",
        correct_zh=rf"${ans}$",
        correct_en=rf"${ans}$",
        distractors_zh=[rf"${a - b - c}$", rf"${-ans}$", rf"${a + b - c}$"],
        distractors_en=[rf"${a - b - c}$", rf"${-ans}$", rf"${a + b - c}$"],
        misc_codes=("jm_paren_minus_partial", "sign_inversion", "jm_neg_num_order"),
        explanation_zh=rf"括号前是负号，去括号后括号内各项均变号：${a} - {b} + {c} = {ans}$。",
        explanation_en=rf"Distribute the leading minus across all terms inside parentheses: ${a} - {b} + {c} = {ans}$.",
        steps_zh=(
            "第1步（识别负号）：括号前为减号，去括号时括号内的每一项都要变号。",
            rf"第2步（展开计算）：${a} - ({b} - {c}) = {a} - {b} + {c}$。",
            rf"第3步（合并校验）：${a - b} + {c} = {ans}$，核对正负号后得出「${ans}$」。",
        ),
    )


def _jm_m1_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    val = rng.choice([-3, -4, -5, -7, -9])
    k = rng.choice([1, 2])
    ans = abs(val - k)
    if unseen:
        # Symbolic range: given x < k, simplify sqrt((x-k)^2) + x = (k-x) + x = k!
        return kc_spec(
            stem_zh=rf"已知实数 $x < {k}$，化简 $\sqrt{{(x - {k})^2}} + x$ 的值为：",
            stem_en=rf"Given $x < {k}$, simplify $\sqrt{{(x - {k})^2}} + x$:",
            correct_zh=rf"${k}$",
            correct_en=rf"${k}$",
            distractors_zh=[rf"$2x - {k}$", rf"$-{k}$", rf"${k} - 2x$"],
            distractors_en=[rf"$2x - {k}$", rf"$-{k}$", rf"${k} - 2x$"],
            misc_codes=("jm_sqrt_drop_abs", "jm_abs_neg_sign_drop", "sign_inversion"),
            explanation_zh=rf"因为 $x < {k}$，所以 $\sqrt{{(x-{k})^2}} = |x-{k}| = {k}-x$，再加 $x$ 得 ${k}$。",
            explanation_en=rf"Since $x < {k}$, $|x-{k}| = {k}-x$, so $({k}-x)+x = {k}$.",
            steps_zh=(
                rf"利用 $\sqrt{{u^2}}=|u|$ 得 $|x-{k}|$",
                rf"因 $x<{k}$ 去绝对值取 ${k}-x$",
                rf"与 $+x$ 合并得 ${k}$",
            ),
        )
    return kc_spec(
        stem_zh=rf"当 $x = {val}$ 时，算术平方根化简 $\sqrt{{(x - {k})^2}}$ 的值为：",
        stem_en=rf"When $x = {val}$, simplify the principal square root $\sqrt{{(x - {k})^2}}$:",
        correct_zh=rf"${ans}$",
        correct_en=rf"${ans}$",
        distractors_zh=[rf"${val - k}$", rf"$\pm {ans}$", rf"${abs(val) - k}$"],
        distractors_en=[rf"${val - k}$", rf"$\pm {ans}$", rf"${abs(val) - k}$"],
        misc_codes=("jm_sqrt_drop_abs", "jm_abs_neg_sign_drop", "sign_inversion"),
        explanation_zh=rf"算术平方根非负：$\sqrt{{(x - {k})^2}} = |x - {k}|$。代入 $x = {val}$ 得 $|{val - k}| = {ans}$。",
        explanation_en=rf"Principal root gives $\sqrt{{(x-{k})^2}} = |x-{k}| = |{val - k}| = {ans}$.",
        steps_zh=(
            "第1步，对实数 $u$ 有 $\\sqrt{u^2} = |u|$，因为算术平方根非负。",
            rf"第2步（代值判号）：$x - {k} = {val} - {k} = {val - k} < 0$。",
            rf"第3步（取相反数）：$|{val - k}| = -({val - k}) = {ans}$。",
        ),
    )


def _jm_m2_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 4, 5])
    if unseen:
        # Cancel after factoring (x^2 - 2ax + a^2)/(x^2 - a^2) = (x-a)/(x+a)!
        return kc_spec(
            stem_zh=rf"将分式 $\frac{{x^2 - {2 * a}x + {a * a}}}{{x^2 - {a * a}}}$（$x \neq \pm {a}$）约分至最简分式，结果是：",
            stem_en=rf"Reduce $\frac{{x^2 - {2 * a}x + {a * a}}}{{x^2 - {a * a}}}$ ($x \ne \pm {a}$):",
            correct_zh=rf"$\frac{{x - {a}}}{{x + {a}}}$",
            correct_en=rf"$\frac{{x - {a}}}{{x + {a}}}$",
            distractors_zh=[
                rf"$\frac{{-{2 * a}x}}{{-{a * a}}}$",
                rf"$\frac{{x + {a}}}{{x - {a}}}$",
                rf"$\frac{{1}}{{x + {a}}}$",
            ],
            distractors_en=[
                rf"$\frac{{-{2 * a}x}}{{-{a * a}}}$",
                rf"$\frac{{x + {a}}}{{x - {a}}}$",
                rf"$\frac{{1}}{{x + {a}}}$",
            ],
            misc_codes=("jm_cancel_summand", "jm_factor_incomplete", "jm_gcf_coeff_omit"),
            explanation_zh=rf"分子化为 $(x-{a})^2$，分母化为 $(x-{a})(x+{a})$，约去公因式 $(x-{a})$ 得 $\frac{{x-{a}}}{{x+{a}}}$。",
            explanation_en=rf"Factor as $\frac{{(x-{a})^2}}{{(x-{a})(x+{a})}} = \frac{{x-{a}}}{{x+{a}}}$.",
            steps_zh=(
                "分子完全平方分解，分母平方差分解",
                rf"约去公因式 $(x-{a})$",
                rf"得 $\frac{{x-{a}}}{{x+{a}}}$",
            ),
        )
    return kc_spec(
        stem_zh=rf"将分式 $\frac{{x^2 - {a * a}}}{{x^2 + {a}x}}$（$x \neq 0, -{a}$）约分至最简分式，结果是：",
        stem_en=rf"Reduce the rational expression $\frac{{x^2 - {a * a}}}{{x^2 + {a}x}}$ ($x \neq 0, -{a}$) to lowest terms:",
        correct_zh=rf"$\frac{{x - {a}}}{{x}}$",
        correct_en=rf"$\frac{{x - {a}}}{{x}}$",
        distractors_zh=[
            rf"$\frac{{-{a * a}}}{{{a}x}}$",
            rf"$\frac{{x + {a}}}{{x}}$",
            rf"$\frac{{x - {a}}}{{{a}}}$",
        ],
        distractors_en=[
            rf"$\frac{{-{a * a}}}{{{a}x}}$",
            rf"$\frac{{x + {a}}}{{x}}$",
            rf"$\frac{{x - {a}}}{{{a}}}$",
        ],
        misc_codes=("jm_cancel_summand", "jm_gcf_coeff_omit", "jm_factor_incomplete"),
        explanation_zh=rf"先因式分解再找公因式：$\frac{{(x-{a})(x+{a})}}{{x(x+{a})}}$ 约去公因式 $(x+{a})$ 得 $\frac{{x-{a}}}{{x}}$；不可直接约去加项 $x^2$。",
        explanation_en=rf"Factor numerator and denominator: $\frac{{(x-{a})(x+{a})}}{{x(x+{a})}} = \frac{{x-{a}}}{{x}}$; never cancel summands.",
        steps_zh=(
            rf"第1步（先分解因式）：分子用平方差 $(x-{a})(x+{a})$，分母提公因式 $x(x+{a})$。",
            rf"第2步（约去公因式）：在 $x \neq -{a}$ 前提下约去公因式 $(x+{a})$。",
            rf"第3步（验证最简）：分子 $x-{a}$ 与分母 $x$ 无公因式，结果为 $\frac{{x-{a}}}{{x}}$。",
        ),
    )


def _jm_m2_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 4])
    x_val = a + rng.choice([2, 3, 5])
    num = x_val - a
    if unseen:
        # Rational multiplication with restricted forbidden value choice!
        return kc_spec(
            stem_zh=rf"先化简 $\left(1 - \frac{{{a}}}{{x + {a}}}\right) \div \frac{{x}}{{x^2 - {a * a}}}$（$x \neq 0, \pm {a}$），并从 $-{a}, 0, {a}, {x_val}$ 中选一个使原式有意义的整数代入求值：",
            stem_en=rf"Simplify $\left(1 - \frac{{{a}}}{{x + {a}}}\right) \div \frac{{x}}{{x^2 - {a * a}}}$ and evaluate at valid integer $x={x_val}$:",
            correct_zh=rf"${num}$",
            correct_en=rf"${num}$",
            distractors_zh=[rf"${x_val + a}$", rf"${2 * a}$", "$0$"],
            distractors_en=[rf"${x_val + a}$", rf"${2 * a}$", "$0$"],
            misc_codes=("jm_frac_div_no_flip", "jm_frac_zero_cond_miss", "jm_fraction_add_denom"),
            explanation_zh=rf"原式化简为 $\frac{{x}}{{x+{a}}} \cdot \frac{{(x-{a})(x+{a})}}{{x}} = x - {a}$，注意 $x=0, \pm {a}$ 均使原式分母或除式为 $0$，代入合法值 $x={x_val}$ 得 ${num}$。",
            explanation_en=rf"Simplifies to $x - {a}$ ($x \ne 0, \pm {a}$); at $x={x_val}$ value is ${num}$.",
            steps_zh=(
                "括号内通分化为单分式",
                "除法转乘倒数并分解约分得 $x - a$",
                rf"排除增根后代入 $x={x_val}$ 得 ${num}$",
            ),
        )
    return kc_spec(
        stem_zh=rf"先化简分式运算 $\frac{{x^2 - {a * a}}}{{x}} \div \frac{{x + {a}}}{{x}}$（$x \neq 0, -{a}$），再求当 $x = {x_val}$ 时的值为：",
        stem_en=rf"Simplify $\frac{{x^2 - {a * a}}}{{x}} \div \frac{{x + {a}}}{{x}}$ and evaluate at $x = {x_val}$:",
        correct_zh=rf"${num}$",
        correct_en=rf"${num}$",
        distractors_zh=[
            rf"${x_val + a}$",
            rf"${fmt_frac(Fraction(x_val - a, x_val + a))}$",
            rf"${x_val * x_val - a * a}$",
        ],
        distractors_en=[
            rf"${x_val + a}$",
            rf"${fmt_frac(Fraction(x_val - a, x_val + a))}$",
            rf"${x_val * x_val - a * a}$",
        ],
        misc_codes=("jm_frac_div_no_flip", "jm_fraction_add_denom", "jm_frac_zero_cond_miss"),
        explanation_zh=rf"除以分式等于乘以其倒数：$\frac{{(x-{a})(x+{a})}}{{x}} \cdot \frac{{x}}{{x+{a}}} = x - {a}$，代入 $x = {x_val}$ 得 ${x_val} - {a} = {num}$。",
        explanation_en=rf"Invert the divisor: $\frac{{(x-{a})(x+{a})}}{{x}} \cdot \frac{{x}}{{x+{a}}} = x - {a}$; at $x={x_val}$, value is ${num}$.",
        steps_zh=(
            rf"第1步（除化为乘）：将除以 $\frac{{x+{a}}}{{x}}$ 改写为乘以倒数 $\frac{{x}}{{x+{a}}}$。",
            rf"第2步（分解约分）：$\frac{{(x-{a})(x+{a})}}{{x}}\cdot\frac{{x}}{{x+{a}}} = x - {a}$（$x\neq 0,-{a}$）。",
            rf"第3步（代值检验）：代入 $x={x_val}$ 得 ${x_val}-{a}={num}$。",
        ),
    )


def _jm_m3_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    b = rng.choice([5, 7, 9])
    rhs = rng.choice([1, 3])
    if unseen:
        # Clear denominator + transposition error check: (x+1)/2 - x = 3 -> x + 1 - 2x = 6
        return kc_spec(
            stem_zh=rf"解含分母方程 $\frac{{x + {b}}}{{2}} - x = {rhs}$ 时，去分母（两边同乘 $2$）后正确的变形方程是：",
            stem_en=rf"Clear denominators by multiplying $\frac{{x + {b}}}{{2}} - x = {rhs}$ by $2$:",
            correct_zh=rf"$x + {b} - 2x = {2 * rhs}$",
            correct_en=rf"$x + {b} - 2x = {2 * rhs}$",
            distractors_zh=[
                rf"$x + {b} - x = {2 * rhs}$",
                rf"$x + {b} - 2x = {rhs}$",
                rf"$x + {2 * b} - 2x = {2 * rhs}$",
            ],
            distractors_en=[
                rf"$x + {b} - x = {2 * rhs}$",
                rf"$x + {b} - 2x = {rhs}$",
                rf"$x + {2 * b} - 2x = {2 * rhs}$",
            ],
            misc_codes=(
                "jm_eq_clear_denom_omit_int",
                "jm_transposition_no_flip",
                "jm_paren_minus_partial",
            ),
            explanation_zh=rf"去分母必须给等式左右每一项都乘 $2$（包括 $-x$ 与常数 ${rhs}$），得 $x + {b} - 2x = {2 * rhs}$。",
            explanation_en=rf"Multiply every term by $2$: $x + {b} - 2x = {2 * rhs}$.",
            steps_zh=(
                "找出所有不含分母的整式项 $-x$ 与常数项",
                "左右每一项均乘公分母 $2$",
                rf"得 $x + {b} - 2x = {2 * rhs}$",
            ),
        )
    return kc_spec(
        stem_zh=rf"利用等式基本性质对一元一次方程 ${k}x - {b} = x + {rhs}$ 进行移项，下列变形完全正确的是：",
        stem_en=rf"Apply transposition rules to ${k}x - {b} = x + {rhs}$. Which equivalent equation is correct?",
        correct_zh=rf"${k}x - x = {rhs} + {b}$",
        correct_en=rf"${k}x - x = {rhs} + {b}$",
        distractors_zh=[
            rf"${k}x + x = {rhs} + {b}$",
            rf"${k}x - x = {rhs} - {b}$",
            rf"${k}x + x = {rhs} - {b}$",
        ],
        distractors_en=[
            rf"${k}x + x = {rhs} + {b}$",
            rf"${k}x - x = {rhs} - {b}$",
            rf"${k}x + x = {rhs} - {b}$",
        ],
        misc_codes=("jm_transposition_no_flip", "sign_inversion", "jm_paren_minus_partial"),
        explanation_zh=rf"等式两边移项必须变号：右边的 $+x$ 移到左边变为 $-x$，左边的 $-{b}$ 移到右边变为 $+{b}$。",
        explanation_en=rf"Moving a term across $=$ reverses its sign: $+x \to -x$ and $-{b} \to +{b}$.",
        steps_zh=(
            "第1步（明晰移项规则）：把某一项从等号一侧移到另一侧，本质是等式两边同加该项的相反数，因此必变号。",
            rf"第2步（分类移项）：含 $x$ 项移至左边得 ${k}x - x$，常数项移至右边得 ${rhs} + {b}$。",
            rf"第3步（核对符号）：确认未跨等号的 ${k}x$ 与 ${rhs}$ 符号不变，跨等号的均已反号。",
        ),
    )


def _jm_m3_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    price = rng.choice([12, 15, 18])
    budget = price * rng.choice([5, 6, 7]) + 4
    max_n = budget // price
    if unseen:
        # "At least" (>=) ceiling rounding! E.g. >= 55 yuan profit/delivery -> need ceil!
        min_n = max_n + 1
        target = price * max_n + 4
        return kc_spec(
            stem_zh=rf"某活动门票每张 ${price}$ 元，总收入需不少于 ${target}$ 元，设售出 $x$ 张门票，$x$ 为正整数，则 $x$ 的最小值为：",
            stem_en=rf"Tickets cost {price} yuan each and total revenue must be at least {target} yuan. Minimum integer tickets $x$:",
            correct_zh=rf"${min_n}$ 张",
            correct_en=rf"${min_n}$ tickets",
            distractors_zh=[rf"${max_n}$ 张", rf"${min_n + 1}$ 张", rf"${max_n - 1}$ 张"],
            distractors_en=[
                rf"${max_n}$ tickets",
                rf"${min_n + 1}$ tickets",
                rf"${max_n - 1}$ tickets",
            ],
            misc_codes=(
                "jm_ineq_endpt_open_closed",
                "jm_ineq_set_union_swap",
                "jm_ineq_neg_no_flip",
            ),
            explanation_zh=rf"“不少于”即 $\ge$：${price}x \ge {target} \implies x \ge {max_n} + \frac{{4}}{{{price}}}$，正整数必须向上取整得 $x = {min_n}$。",
            explanation_en=rf"Revenue $\ge {target}$ requires $x \ge {target / price:.2f}$, rounding up to ${min_n}$.",
            steps_zh=(
                rf"列不等式 ${price}x \ge {target}$",
                rf"求得下界 $x \ge {max_n} + \frac{{4}}{{{price}}}$",
                rf"正整数向上取整得 ${min_n}$ 张",
            ),
        )
    return kc_spec(
        stem_zh=rf"某文具单价为 ${price}$ 元，用不超过 ${budget}$ 元的预算购买该文具，设购买数量为正整数 $x$，列一次不等式建模可求得最多能买：",
        stem_en=rf"Each notebook costs {price} yuan and the budget is at most {budget} yuan. For integer count $x$, the maximum quantity is:",
        correct_zh=rf"${max_n}$ 件",
        correct_en=rf"${max_n}$ items",
        distractors_zh=[
            rf"${max_n + 1}$ 件",
            rf"${max_n - 1}$ 件",
            rf"${budget - price}$ 件",
        ],
        distractors_en=[
            rf"${max_n + 1}$ items",
            rf"${max_n - 1}$ items",
            rf"${budget - price}$ items",
        ],
        misc_codes=("jm_ineq_set_union_swap", "jm_linear_sys_elim_err", "jm_ineq_neg_no_flip"),
        explanation_zh=rf"「不超过」对应 $\le$：列不等式 ${price}x \le {budget}$，解得 $x \le {fmt_frac(Fraction(budget, price))}$，取正整数最大值 $x = {max_n}$。",
        explanation_en=rf"Model 'at most' as ${price}x \le {budget}$, so $x \le {budget / price:.2f}$ and max integer $x = {max_n}$.",
        steps_zh=(
            rf"第1步（翻译不等关系）：「不超过 {budget} 元」列为 ${price}x \le {budget}$。",
            rf"第2步（求解上界）：$x \le \frac{{{budget}}}{{{price}}} = {max_n} + \frac{{{budget % price}}}{{{price}}}$。",
            rf"第3步（结合实际取整）：数量 $x$ 必为正整数，向下取整得最多购买「${max_n}$ 件」。",
        ),
    )


def _jm_m4_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    p = rng.choice([4, 6, 8])
    half = p // 2
    c = rng.choice([1, 2, 3])
    rhs = half * half - c
    if unseen:
        # Leading coefficient a != 1 completing the square: 2x^2 + 2px - 2c = 0 -> (x+half)^2 = half^2 + c!
        return kc_spec(
            stem_zh=rf"用配方法解二次项系数不为 $1$ 的一元二次方程 $2x^2 + {2 * p}x - {2 * c} = 0$，配方后方程可化为：",
            stem_en=rf"Complete the square for $2x^2 + {2 * p}x - {2 * c} = 0$:",
            correct_zh=rf"$(x + {half})^2 = {half * half + c}$",
            correct_en=rf"$(x + {half})^2 = {half * half + c}$",
            distractors_zh=[
                rf"$(x + {half})^2 = {half * half + 2 * c}$",
                rf"$(x - {half})^2 = {half * half + c}$",
                rf"$(x + {half})^2 = {c}$",
            ],
            distractors_en=[
                rf"$(x + {half})^2 = {half * half + 2 * c}$",
                rf"$(x - {half})^2 = {half * half + c}$",
                rf"$(x + {half})^2 = {c}$",
            ],
            misc_codes=(
                "jm_quad_complete_sq_rhs_omit",
                "jm_factor_incomplete",
                "jm_transposition_no_flip",
            ),
            explanation_zh=rf"先两边同除 $2$ 化首一：$x^2 + {p}x = {c}$，再两边同加 ${half}^2 = {half * half}$ 得 $(x + {half})^2 = {half * half + c}$。",
            explanation_en=rf"Divide by $2$ first ($x^2+{p}x={c}$), then add ${half * half}$ to both sides.",
            steps_zh=(
                "先把二次项系数化为 $1$（同除 $2$）",
                rf"移项得 $x^2+{p}x={c}$",
                rf"两边同加 ${half}^2$ 得 $(x+{half})^2={half * half + c}$",
            ),
        )
    return kc_spec(
        stem_zh=rf"用配方法解一元二次方程 $x^2 + {p}x + {c} = 0$，配方变形后正确的等价方程是：",
        stem_en=rf"Complete the square for the quadratic equation $x^2 + {p}x + {c} = 0$:",
        correct_zh=rf"$(x + {half})^2 = {rhs}$",
        correct_en=rf"$(x + {half})^2 = {rhs}$",
        distractors_zh=[
            rf"$(x + {half})^2 = {half * half + c}$",
            rf"$(x + {p})^2 = {p * p - c}$",
            rf"$(x + {half})^2 = {-c}$",
        ],
        distractors_en=[
            rf"$(x + {half})^2 = {half * half + c}$",
            rf"$(x + {p})^2 = {p * p - c}$",
            rf"$(x + {half})^2 = {-c}$",
        ],
        misc_codes=("jm_factor_incomplete", "jm_vieta_sign_error", "jm_transposition_no_flip"),
        explanation_zh=rf"移项得 $x^2 + {p}x = -{c}$，两边同加一次项系数一半的平方 ${half}^2 = {half * half}$，得 $(x + {half})^2 = {half * half} - {c} = {rhs}$。",
        explanation_en=rf"Move ${c}$ to RHS ($-{c}$) and add $( {p}/2 )^2 = {half * half}$ to both sides: $(x+{half})^2 = {rhs}$.",
        steps_zh=(
            rf"第1步（移常数项）：$x^2 + {p}x = -{c}$。",
            rf"第2步（配半平方）：两边同加 $\left(\frac{{{p}}}{{2}}\right)^2 = {half * half}$。",
            rf"第3步（化完全平方）：$(x + {half})^2 = {half * half} - {c} = {rhs}$。",
        ),
    )


def _jm_m4_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    half_l = rng.choice([8, 12, 16])
    total_l = 2 * half_l
    max_area = (total_l * total_l) // 8
    if unseen:
        wall_max = (
            half_l - 4
        )  # e.g. total_l=16 -> wall=4 -> 16-2x <= 4 -> x >= 6 (vertex is 4 < 6!)
        x_bound = (total_l - wall_max) // 2
        area_bound = x_bound * wall_max
        return kc_spec(
            stem_zh=rf"用总长 ${total_l}\text{{ m}}$ 的篱笆一面靠墙围成矩形菜园，已知墙的最大可用长度只有 ${wall_max}\text{{ m}}$，设垂直于墙的一边为 $x\text{{ m}}$，则该菜园能围出的最大面积为：",
            stem_en=rf"A ${total_l}\text{{ m}}$ fence uses a wall of max length ${wall_max}\text{{ m}}$ on one side. Find maximum rectangle area:",
            correct_zh=rf"${area_bound}\text{{ m}}^2$",
            correct_en=rf"${area_bound}\text{{ m}}^2$",
            distractors_zh=[
                rf"${max_area}\text{{ m}}^2$",
                rf"${area_bound // 2}\text{{ m}}^2$",
                rf"${area_bound + 16}\text{{ m}}^2$",
            ],
            distractors_en=[
                rf"${max_area}\text{{ m}}^2$",
                rf"${area_bound // 2}\text{{ m}}^2$",
                rf"${area_bound + 16}\text{{ m}}^2$",
            ],
            misc_codes=(
                "jm_quad_model_domain_ignore",
                "jm_quad_interval_vertex",
                "jm_quad_leading_zero",
            ),
            explanation_zh=rf"由墙长限制 ${total_l}-2x \le {wall_max}$ 得定义域 $[{x_bound}, {half_l})$；对称轴 $x = {total_l // 4}$ 在区间左侧，故在左端点 $x = {x_bound}$（平行墙边取满 ${wall_max}\text{{ m}}$）取最大面积 ${area_bound}\text{{ m}}^2$。",
            explanation_en=rf"Wall limit requires $x \ge {x_bound}$, beyond vertex $x={total_l // 4}$, so max is ${area_bound}\text{{ m}}^2$.",
            steps_zh=(
                rf"列定义域限制 ${total_l}-2x \le {wall_max} \implies x \ge {x_bound}$",
                rf"判断对称轴 $x={total_l // 4} < {x_bound}$ 不在定义域内",
                rf"在端点 $x={x_bound}$ 取最大值 ${area_bound}\text{{ m}}^2$",
            ),
        )
    return kc_spec(
        stem_zh=rf"用总长 ${total_l}\text{{ m}}$ 的篱笆一面靠墙（墙足够长）围成矩形菜园，设垂直于墙的宽为 $x\text{{ m}}$，则矩形菜园面积的最大值为：",
        stem_en=rf"A rectangular garden uses ${total_l}\text{{ m}}$ of fencing on three sides against a wall. Find its maximum area:",
        correct_zh=rf"${max_area}\text{{ m}}^2$",
        correct_en=rf"${max_area}\text{{ m}}^2$",
        distractors_zh=[
            rf"${(total_l // 4) ** 2}\text{{ m}}^2$",
            rf"${2 * max_area}\text{{ m}}^2$",
            rf"${max_area - 8}\text{{ m}}^2$",
        ],
        distractors_en=[
            rf"${(total_l // 4) ** 2}\text{{ m}}^2$",
            rf"${2 * max_area}\text{{ m}}^2$",
            rf"${max_area - 8}\text{{ m}}^2$",
        ],
        misc_codes=("jm_quad_interval_vertex", "jm_quad_leading_zero", "jm_quad_vertex_shift_opp"),
        explanation_zh=rf"建立二次函数模型，长为 ${total_l} - 2x$，面积 $S(x) = x({total_l}-2x) = -2\left(x - {total_l // 4}\right)^2 + {max_area}$，在定义域 $(0, {half_l})$ 内当 $x = {total_l // 4}$ 时取最大值 ${max_area}\text{{ m}}^2$。",
        explanation_en=rf"Area $S(x) = x({total_l}-2x) = -2(x-{total_l // 4})^2 + {max_area}$, peaking at ${max_area}\text{{ m}}^2$.",
        steps_zh=(
            rf"第1步（建立二次函数）：宽为 $x$ 时长为 ${total_l}-2x$，故 $S = x({total_l}-2x) = -2x^2 + {total_l}x$（$0<x<{half_l}$）。",
            rf"第2步（配方求顶点）：$S = -2\left(x - {total_l // 4}\right)^2 + {max_area}$。",
            rf"第3步（验区间最值）：对称轴 $x = {total_l // 4}$ 在 $(0, {half_l})$ 内，故最大面积为「${max_area}\text{{ m}}^2$」。",
        ),
    )


def _jm_m5_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Given two angles (angle B = angle E, angle C = angle F) -> which extra side makes AAS vs ASA vs AAA!
        return kc_spec(
            stem_zh=r"在 $\triangle ABC$ 与 $\triangle DEF$ 中，已知 $\angle A = \angle D$、$\angle B = \angle E$，若再补充一个条件判定两三角形全等，不能判定全等的条件是：",
            stem_en=r"Given $\angle A = \angle D$ and $\angle B = \angle E$, which single extra condition CANNOT prove $\triangle ABC \cong \triangle DEF$?",
            correct_zh=r"$\angle C = \angle F$",
            correct_en=r"$\angle C = \angle F$",
            distractors_zh=[
                r"$AB = DE$",
                r"$BC = EF$",
                r"$AC = DF$",
            ],
            distractors_en=[
                r"$AB = DE$ (ASA)",
                r"$BC = EF$ (AAS)",
                r"$AC = DF$ (AAS)",
            ],
            misc_codes=(
                "jm_geom_angle_cong_err",
                "jm_similarity_ratio_sq",
                "jm_cong_vertex_order_swap",
            ),
            explanation_zh=r"三角对应相等（AAA）只能判定相似，必须至少有一组对应边相等（ASA 或 AAS）才能判定全等。",
            explanation_en=r"AAA only proves similarity; congruence requires at least one pair of equal corresponding sides (ASA or AAS).",
            steps_zh=("识别已知两角", "ASA 与 AAS 均含对应边可证全等", "排除缺边条件的 AAA"),
        )
    return kc_spec(
        stem_zh=r"在 $\triangle ABC$ 与 $\triangle DEF$ 中，已知 $AB = DE$、$AC = DF$，要判定 $\triangle ABC \cong \triangle DEF$，若仅再补充一个条件，下列条件中无法判定全等的是：",
        stem_en=r"Given $AB = DE$ and $AC = DF$ in $\triangle ABC$ and $\triangle DEF$, which single extra condition CANNOT prove congruence?",
        correct_zh=r"$\angle B = \angle E$",
        correct_en=r"$\angle B = \angle E$",
        distractors_zh=[
            r"$\angle A = \angle D$",
            r"$BC = EF$",
            r"$\angle B = \angle E = 90^\circ$",
        ],
        distractors_en=[
            r"$\angle A = \angle D$",
            r"$BC = EF$",
            r"$\angle B = \angle E = 90^\circ$",
        ],
        misc_codes=("jm_geom_angle_cong_err", "jm_circle_tangent_angle", "jm_similarity_ratio_sq"),
        explanation_zh=r"已知两边 $AB, AC$，若补充夹角 $\angle A=\angle D$ 为 SAS、补充第三边 $BC=EF$ 为 SSS、补充直角 $\angle B=\angle E=90^\circ$ 为 HL，均能判定全等；唯独一般 SSA（$\angle B=\angle E$）不能判定全等。",
        explanation_en=r"SAS, SSS, and HL prove congruence, whereas general SSA ($\angle B=\angle E$) can fail.",
        steps_zh=(
            r"第1步（标注已知要素）：已知两组对应边 $AB=DE$、$AC=DF$，其夹角为 $\angle A$ 与 $\angle D$。",
            r"第2步（逐项对照判定定理）：夹角 $\angle A=\angle D$ 构成 SAS；第三边 $BC=EF$ 构成 SSS；直角斜边构成 HL。",
            r"第3步（排除错判）：非夹角 $\angle B=\angle E$ 属边边角（SSA），不能唯一确定三角形形状。",
        ),
    )


def _jm_m5_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([3, 4, 5])
    s_small = rng.choice([6, 8, 10])
    s_large = s_small * k * k
    if unseen:
        # Inverse: given two similar polygons' areas (small and large), find perimeter of large given perimeter of small!
        p_small = rng.choice([14, 16, 18])
        return kc_spec(
            stem_zh=rf"两个相似多边形的面积分别为 ${s_small}\text{{ cm}}^2$ 与 ${s_large}\text{{ cm}}^2$，若较小多边形的周长为 ${p_small}\text{{ cm}}$，则较大多边形的周长为：",
            stem_en=rf"Two similar polygons have areas ${s_small}\text{{ cm}}^2$ and ${s_large}\text{{ cm}}^2$. If the smaller perimeter is ${p_small}\text{{ cm}}$, find the larger perimeter:",
            correct_zh=rf"${p_small * k}\text{{ cm}}$",
            correct_en=rf"${p_small * k}\text{{ cm}}$",
            distractors_zh=[
                rf"${p_small * k * k}\text{{ cm}}$",
                rf"${p_small * (k + 1)}\text{{ cm}}$",
                rf"${fmt_frac(Fraction(p_small, k))}\text{{ cm}}$",
            ],
            distractors_en=[
                rf"${p_small * k * k}\text{{ cm}}$",
                rf"${p_small * (k + 1)}\text{{ cm}}$",
                rf"${fmt_frac(Fraction(p_small, k))}\text{{ cm}}$",
            ],
            misc_codes=(
                "jm_similarity_ratio_sq",
                "jm_pythagoras_hyp_swap",
                "jm_geom_angle_cong_err",
            ),
            explanation_zh=rf"面积比为 $1:{k * k}$，开方得相似比 $1:{k}$；周长比等于相似比，故较大周长为 ${p_small}\times {k} = {p_small * k}\text{{ cm}}$。",
            explanation_en=rf"Area ratio $1:{k * k}$ gives linear scale $1:{k}$, so larger perimeter is ${p_small * k}$ cm.",
            steps_zh=(
                rf"由面积比 $1:{k * k}$ 开算术平方根得相似比 $1:{k}$",
                "周长比等于相似比（不再平方）",
                rf"计算 ${p_small}\times {k}={p_small * k}\text{{ cm}}$",
            ),
        )
    return kc_spec(
        stem_zh=rf"两个相似三角形的对应边之比（相似比）为 $1:{k}$，若较小三角形的面积为 ${s_small}\text{{ cm}}^2$，则较大三角形的面积为：",
        stem_en=rf"Two similar triangles have side ratio $1:{k}$. If the smaller has area ${s_small}\text{{ cm}}^2$, find the larger area:",
        correct_zh=rf"${s_large}\text{{ cm}}^2$",
        correct_en=rf"${s_large}\text{{ cm}}^2$",
        distractors_zh=[
            rf"${s_small * k}\text{{ cm}}^2$",
            rf"${s_small * 2 * k}\text{{ cm}}^2$",
            rf"${s_small * (k**3)}\text{{ cm}}^2$",
        ],
        distractors_en=[
            rf"${s_small * k}\text{{ cm}}^2$",
            rf"${s_small * 2 * k}\text{{ cm}}^2$",
            rf"${s_small * (k**3)}\text{{ cm}}^2$",
        ],
        misc_codes=("jm_similarity_ratio_sq", "jm_pythagoras_hyp_swap", "jm_geom_angle_cong_err"),
        explanation_zh=rf"相似多边形面积比等于相似比的平方：$1^2 : {k}^2 = 1:{k * k}$，故较大三角形面积为 ${s_small} \times {k * k} = {s_large}\text{{ cm}}^2$。",
        explanation_en=rf"Area scales by the square of the similarity ratio ($k^2={k * k}$), giving ${s_small}\times {k * k} = {s_large}\text{{ cm}}^2$.",
        steps_zh=(
            rf"第1步（区分周长比与面积比）：相似比为 $1:{k}$，周长比为 $1:{k}$，而面积比为 $1:{k}^2 = 1:{k * k}$。",
            rf"第2步（比例计算）：$S_{{\text{{大}}}} = {s_small} \times {k * k} = {s_large}$。",
            rf"第3步（核对单位与量纲）：面积平方律无误，答案为「${s_large}\text{{ cm}}^2$」。",
        ),
    )


def _jm_m5_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([1, 2, 3])
    ad, db = 4 * k, 9 * k
    cd = 6 * k
    if unseen:
        ad_u, ab_u, ac_u = 9 * k, 25 * k, 15 * k
        return kc_spec(
            stem_zh=rf"在 $\mathrm{{Rt}}\triangle ABC$ 中，$\angle C = 90^\circ$，$CD \perp AB$ 于 $D$。若直角边 $AC = {ac_u}$ 且斜边射影 $AD = {ad_u}$，利用母子相似求斜边 $AB$ 的长为：",
            stem_en=rf"In right $\triangle ABC$ ($\angle C=90^\circ$), $CD \perp AB$ with leg $AC={ac_u}$ and projection $AD={ad_u}$. Find hypotenuse $AB$:",
            correct_zh=rf"${ab_u}$",
            correct_en=rf"${ab_u}$",
            distractors_zh=[rf"${ad_u + ac_u}$", rf"${2 * ac_u}$", rf"${ac_u - ad_u + 1}$"],
            distractors_en=[rf"${ad_u + ac_u}$", rf"${2 * ac_u}$", rf"${ac_u - ad_u + 1}$"],
            misc_codes=(
                "jm_similarity_ratio_sq",
                "jm_pythagoras_hyp_swap",
                "jm_trig_ratio_sides_swap",
            ),
            explanation_zh=rf"由母子相似 $\triangle ACD \sim \triangle ABC$ 得射影定理 $AC^2 = AD \cdot AB$，故 $AB = \frac{{{ac_u}^2}}{{{ad_u}}} = {ab_u}$。",
            explanation_en=rf"By $\triangle ACD \sim \triangle ABC$, $AC^2 = AD \cdot AB \implies AB = {ab_u}$.",
            steps_zh=(
                r"证明母子相似 $\triangle ACD \sim \triangle ABC$",
                r"列出比例 $AC^2 = AD \cdot AB$",
                rf"算得 $AB = {ab_u}$",
            ),
        )
    return kc_spec(
        stem_zh=rf"在 $\mathrm{{Rt}}\triangle ABC$ 中，$\angle C = 90^\circ$，过直角顶点 $C$ 作斜边的高 $CD \perp AB$ 于点 $D$。若 $AD = {ad}$、$DB = {db}$，利用相似模型求斜边高 $CD$ 的长为：",
        stem_en=rf"In right $\triangle ABC$ ($\angle C=90^\circ$), altitude $CD \perp AB$ divides the hypotenuse into $AD={ad}$ and $DB={db}$. Find $CD$:",
        correct_zh=rf"${cd}$",
        correct_en=rf"${cd}$",
        distractors_zh=[
            rf"${fmt_frac(Fraction(ad + db, 2))}$",
            rf"${ad + db}$",
            rf"${cd * cd}$",
        ],
        distractors_en=[
            rf"${fmt_frac(Fraction(ad + db, 2))}$",
            rf"${ad + db}$",
            rf"${cd * cd}$",
        ],
        misc_codes=("jm_similarity_ratio_sq", "jm_trig_ratio_sides_swap", "jm_pythagoras_hyp_swap"),
        explanation_zh=rf"作高线构成母子相似 $\triangle ACD \sim \triangle CBD$（AA），得比例式 $\frac{{CD}}{{AD}} = \frac{{DB}}{{CD}} \implies CD^2 = AD\cdot DB = {ad}\times {db} = {cd * cd}$，故 $CD = {cd}$。",
        explanation_en=rf"By right-triangle altitude similarity $\triangle ACD \sim \triangle CBD$, $CD = \sqrt{{AD\cdot DB}} = \sqrt{{{ad}\cdot{db}}} = {cd}$.",
        steps_zh=(
            r"第1步（找相似三角形）：$\angle ACD + \angle BCD = 90^\circ = \angle B + \angle BCD \implies \angle ACD = \angle B$，故 $\triangle ACD \sim \triangle CBD$。",
            rf"第2步（列射影比例）：$\frac{{CD}}{{AD}} = \frac{{DB}}{{CD}} \implies CD^2 = {ad}\times {db} = {cd * cd}$。",
            rf"第3步（开方取正）：线段长度为正，故 $CD = {cd}$。",
        ),
    )


def _jm_m6_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r = rng.choice([4, 6, 8, 10])
    if unseen:
        # Inscribed SQUARE (central angle 90°, apothem = R/sqrt(2)*..., side = R*sqrt(2))!
        return kc_spec(
            stem_zh=rf"半径为 $R = {r}$ 的圆内接正方形，其中心角大小与边长分别是：",
            stem_en=rf"A square is inscribed in a circle of radius $R = {r}$. Find its central angle and side length:",
            correct_zh=rf"$90^\circ$，${r}\sqrt{{2}}$",
            correct_en=rf"$90^\circ$, ${r}\sqrt{{2}}$",
            distractors_zh=[
                rf"$90^\circ$，${r}$",
                rf"$60^\circ$，${r}\sqrt{{2}}$",
                rf"$90^\circ$，${2 * r}$",
            ],
            distractors_en=[
                rf"$90^\circ$, ${r}$",
                rf"$60^\circ$, ${r}\sqrt{{2}}$",
                rf"$90^\circ$, ${2 * r}$",
            ],
            misc_codes=(
                "jm_circle_tangent_angle",
                "jm_pythagoras_hyp_swap",
                "jm_trig_ratio_sides_swap",
            ),
            explanation_zh=rf"圆内接正方形中心角为 $360^\circ / 4 = 90^\circ$，两条半径构成等腰直角三角形，故边长为 $\sqrt{{R^2+R^2}} = {r}\sqrt{{2}}$。",
            explanation_en=rf"Central angle is $90^\circ$; side length is $\sqrt{{R^2+R^2}} = {r}\sqrt{{2}}$.",
            steps_zh=(
                r"求中心角 $360^\circ/4 = 90^\circ$",
                "等腰直角三角形斜边即正方形边长",
                rf"得边长 ${r}\sqrt{{2}}$",
            ),
        )
    return kc_spec(
        stem_zh=rf"半径为 $R = {r}$ 的圆内接正六边形，其中心角大小与正六边形周长分别为：",
        stem_en=rf"A regular hexagon is inscribed in a circle of radius $R = {r}$. Find its central angle and perimeter:",
        correct_zh=rf"$60^\circ$，${6 * r}$",
        correct_en=rf"$60^\circ$, ${6 * r}$",
        distractors_zh=[
            rf"$120^\circ$，${6 * r}$",
            rf"$60^\circ$，${3 * r}$",
            rf"$45^\circ$，${6 * r}\sqrt{{2}}$",
        ],
        distractors_en=[
            rf"$120^\circ$, ${6 * r}$",
            rf"$60^\circ$, ${3 * r}$",
            rf"$45^\circ$, ${6 * r}\sqrt{{2}}$",
        ],
        misc_codes=(
            "jm_circle_tangent_angle",
            "jm_trig_ratio_sides_swap",
            "jm_pythagoras_hyp_swap",
        ),
        explanation_zh=rf"正六边形中心角为 $\frac{{360^\circ}}{{6}} = 60^\circ$，每条边与两条半径构成正三角形，故边长等于半径 $R = {r}$，周长为 $6R = {6 * r}$。",
        explanation_en=rf"Central angle is $360^\circ/6 = 60^\circ$, forming equilateral triangles so side length $= R = {r}$ and perimeter $= {6 * r}$.",
        steps_zh=(
            r"第1步（求中心角）：圆内接正 $n$ 边形中心角为 $360^\circ / n = 360^\circ / 6 = 60^\circ$。",
            rf"第2步（求边长）：中心角 $60^\circ$ 与两半径构成等边三角形，故边长 $a = R = {r}$。",
            rf"第3步（求周长）：正六边形周长为 $6 \times {r} = {6 * r}$。",
        ),
    )


TEMPLATES: dict[str, KcSpecFn] = {
    "j_math.m1.k1": _jm_m1_k1,
    "j_math.m1.k2": _jm_m1_k2,
    "j_math.m1.k3": _jm_m1_k3,
    "j_math.m1.k4": _jm_m1_k4,
    "j_math.m1.k5": _jm_m1_k5,
    "j_math.m1.k6": _jm_m1_k6,
    "j_math.m1.k7": _jm_m1_k7,
    "j_math.m2.k1": _jm_m2_k1,
    "j_math.m2.k2": _jm_m2_k2,
    "j_math.m2.k3": _jm_m2_k3,
    "j_math.m2.k4": _jm_m2_k4,
    "j_math.m2.k5": _jm_m2_k5,
    "j_math.m2.k6": _jm_m2_k6,
    "j_math.m2.k7": _jm_m2_k7,
    "j_math.m3.k1": _jm_m3_k1,
    "j_math.m3.k2": _jm_m3_k2,
    "j_math.m3.k3": _jm_m3_k3,
    "j_math.m3.k4": _jm_m3_k4,
    "j_math.m3.k5": _jm_m3_k5,
    "j_math.m3.k6": _jm_m3_k6,
    "j_math.m3.k7": _jm_m3_k7,
    "j_math.m4.k1": _jm_m4_k1,
    "j_math.m4.k2": _jm_m4_k2,
    "j_math.m4.k3": _jm_m4_k3,
    "j_math.m4.k4": _jm_m4_k4,
    "j_math.m4.k5": _jm_m4_k5,
    "j_math.m4.k6": _jm_m4_k6,
    "j_math.m4.k7": _jm_m4_k7,
    "j_math.m5.k1": _jm_m5_k1,
    "j_math.m5.k2": _jm_m5_k2,
    "j_math.m5.k3": _jm_m5_k3,
    "j_math.m5.k4": _jm_m5_k4,
    "j_math.m5.k5": _jm_m5_k5,
    "j_math.m5.k6": _jm_m5_k6,
    "j_math.m5.k7": _jm_m5_k7,
    "j_math.m6.k1": _jm_m6_k1,
    "j_math.m6.k2": _jm_m6_k2,
    "j_math.m6.k3": _jm_m6_k3,
    "j_math.m6.k4": _jm_m6_k4,
    "j_math.m6.k5": _jm_m6_k5,
    "j_math.m6.k6": _jm_m6_k6,
    "j_math.m7.k1": _jm_m7_k1,
    "j_math.m7.k2": _jm_m7_k2,
    "j_math.m7.k3": _jm_m7_k3,
    "j_math.m7.k4": _jm_m7_k4,
    "j_math.m7.k5": _jm_m7_k5,
    "j_math.m7.k6": _jm_m7_k6,
    "j_math.m8.k1": _jm_m8_k1,
    "j_math.m8.k2": _jm_m8_k2,
    "j_math.m8.k3": _jm_m8_k3,
    "j_math.m8.k4": _jm_m8_k4,
    "j_math.m8.k5": _jm_m8_k5,
}


# ---------------------------------------------------------------------------
# v2 Junior Math Anchor & Flagship Sub-KCs (47 unique Sub-KCs)
# ---------------------------------------------------------------------------


def _jm_u01_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 4, 5])
    b = rng.choice([1, 2, 3])
    if unseen:
        # Reverse inequality (x > a) and reversed order inside |a - x|!
        val_u = a + b
        return kc_spec(
            stem_zh=f"已知实数 $x > {a}$，按绝对值代数意义去绝对值化简 $|{a} - x|$（若取 $x = {val_u}$ 可验算）：",
            stem_en=f"Given $x > {a}$, simplify $|{a} - x|$:",
            correct_zh=f"$x - {a}$",
            correct_en=f"$x - {a}$",
            distractors_zh=[f"${a} - x$", f"$-x - {a}$", f"${a} + x$"],
            distractors_en=[f"${a} - x$", f"$-x - {a}$", f"${a} + x$"],
            misc_codes=("jm_abs_neg_sign_drop", "jm_neg_num_order", "sign_inversion"),
            explanation_zh=f"因为 $x > {a}$，所以 ${a} - x < 0$，负数的绝对值等于它的相反数：$|{a} - x| = -({a} - x) = x - {a}$。",
            explanation_en=f"Since $x > {a}$, ${a} - x < 0$, so $|{a} - x| = x - {a}$.",
            steps_zh=(
                f"判断绝对值内代数式 ${a} - x$ 的正负号（负）",
                "负数的绝对值取相反数并整体变号",
                f"得到 $x - {a}$",
            ),
        )
    val = -(a - b)
    c = f"${a} - x$"
    d1 = f"$x - {a}$"
    d2 = f"$-x - {a}$"
    d3 = f"${a} + x$"
    return kc_spec(
        stem_zh=f"已知实数 $x < {a}$，按绝对值代数意义去绝对值化简 $|x - {a}|$（若取 $x = {val}$ 可验算）：",
        stem_en=f"Given $x < {a}$, simplify $|x - {a}|$:",
        correct_zh=c,
        correct_en=f"${a} - x$",
        distractors_zh=[d1, d2, d3],
        distractors_en=[f"$x - {a}$", f"$-x - {a}$", f"${a} + x$"],
        misc_codes=("jm_abs_neg_sign_drop", "jm_neg_num_order", "sign_inversion"),
        explanation_zh=f"因为 $x < {a}$，所以 $x - {a} < 0$，负数的绝对值等于它的相反数：$|x - {a}| = -(x - {a}) = {a} - x$。",
        explanation_en=f"Since $x < {a}$, $x - {a} < 0$, so $|x - {a}| = {a} - x$.",
        steps_zh=(
            "判断绝对值内代数式 $x-a$ 的正负号",
            "负数的绝对值取相反数并整体变号",
            f"得到 ${a} - x$",
        ),
    )


def _jm_u01_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    m = rng.choice([2, 3, 5])
    x_coef = k * 2 - 1
    c_coef = -(k * m + 1)
    if unseen:
        # Evaluate after simplifying at x_u < 0 so ans_u is strictly negative and distinct from -ans_u!
        x_u = rng.choice([-3, -2, -1])
        ans_u = x_coef * x_u + c_coef
        return kc_spec(
            stem_zh=f"先化简整式 ${k}(2x - {m}) - (x + 1)$，再代入 $x = {x_u}$ 求值，结果为：",
            stem_en=f"Simplify ${k}(2x - {m}) - (x + 1)$ and evaluate at $x = {x_u}$:",
            correct_zh=f"${ans_u}$",
            correct_en=f"${ans_u}$",
            distractors_zh=[f"${ans_u + 2}$", f"${(k * 2 + 1) * x_u + c_coef}$", f"${-ans_u}$"],
            distractors_en=[f"${ans_u + 2}$", f"${(k * 2 + 1) * x_u + c_coef}$", f"${-ans_u}$"],
            misc_codes=("jm_combine_unlike_terms", "jm_paren_minus_partial", "sign_inversion"),
            explanation_zh=f"先化简为 ${x_coef}x {c_coef:+d}$，代入 $x = {x_u}$ 得 ${ans_u}$。",
            explanation_en=f"Simplifies to ${x_coef}x {c_coef:+d}$, evaluating to ${ans_u}$ at $x={x_u}$.",
            steps_zh=(
                "去括号并注意负号分配给 $+1$",
                f"合并得 ${x_coef}x {c_coef:+d}$",
                f"代入 $x={x_u}$ 得 ${ans_u}$",
            ),
        )
    c = f"${x_coef}x {c_coef:+d}$"
    d1 = f"${x_coef}x {-(k * m - 1):+d}$"
    d2 = f"${k * 2 + 1}x {c_coef:+d}$"
    d3 = f"${x_coef}x {-m + 1:+d}$"
    return kc_spec(
        stem_zh=f"先去括号再合并同类项，化简整式 ${k}(2x - {m}) - (x + 1)$ 的结果为：",
        stem_en=f"Expand and combine like terms: ${k}(2x - {m}) - (x + 1)$:",
        correct_zh=c,
        correct_en=c,
        distractors_zh=[d1, d2, d3],
        distractors_en=[d1, d2, d3],
        misc_codes=("jm_combine_unlike_terms", "jm_paren_minus_partial", "sign_inversion"),
        explanation_zh=f"原式 $= {2 * k}x - {k * m} - x - 1 = ({2 * k}-1)x + (-{k * m}-1) = {x_coef}x {c_coef:+d}$。括号前为负号时括号内每一项都要变号。",
        explanation_en=f"Distribute both signs carefully to get {c}.",
        steps_zh=(
            "用分配律去掉前括号并把负号分配到后括号每一项",
            "合并 $x$ 项与常数项",
            f"得 ${x_coef}x {c_coef:+d}$",
        ),
    )


def _jm_u01_t11_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([1, 3, 5])
    k = rng.choice([1, 2])
    # (x - a)/2 + k = (2x + 1)/3 -> 3(x - a) + 6k = 2(2x + 1) -> x = 6k - 3a - 2
    ans = 6 * k - 3 * a - 2
    if unseen:
        # Subtraction numerator trap: (x + a)/2 - (2x - 1)/3 = k -> 3(x+a) - 2(2x-1) = 6k -> -x + 3a + 2 = 6k -> x = 3a + 2 - 6k!
        ans_u = 3 * a + 2 - 6 * k
        return kc_spec(
            stem_zh=f"去分母解含减号分子的一元一次方程 $\\frac{{x + {a}}}{{2}} - \\frac{{2x - 1}}{{3}} = {k}$，方程的解为：",
            stem_en=f"Solve $\\frac{{x + {a}}}{{2}} - \\frac{{2x - 1}}{{3}} = {k}$ by clearing denominators:",
            correct_zh=f"$x = {ans_u}$",
            correct_en=f"$x = {ans_u}$",
            distractors_zh=[f"$x = {ans_u - 4}$", f"$x = {3 * a + 2 - k}$", f"$x = {-ans_u + 1}$"],
            distractors_en=[f"$x = {ans_u - 4}$", f"$x = {3 * a + 2 - k}$", f"$x = {-ans_u + 1}$"],
            misc_codes=(
                "jm_eq_clear_denom_omit_int",
                "jm_paren_minus_partial",
                "jm_transposition_no_flip",
            ),
            explanation_zh=f"同乘 $6$ 得 $3(x + {a}) - 2(2x - 1) = {6 * k}$，注意 $-2(-1) = +2$，化简得 $-x + {3 * a + 2} = {6 * k} \\implies x = {ans_u}$。",
            explanation_en=f"Multiplying by 6 gives $3(x+{a}) - 2(2x-1) = {6 * k} \\implies x = {ans_u}$.",
            steps_zh=(
                "同乘公分母 $6$（常数项也乘 $6$）",
                "分子加括号去负号：$-2(2x-1) = -4x + 2$",
                f"解得 $x = {ans_u}$",
            ),
        )
    wrong_no_mul_k = k - 3 * a - 2
    wrong_no_paren = 6 * k - a - 2
    wrong_sign = 3 * a + 2 - 6 * k
    if wrong_sign == ans or wrong_sign == wrong_no_mul_k or wrong_sign == wrong_no_paren:
        wrong_sign = ans + 6
    return kc_spec(
        stem_zh=f"去分母解一元一次方程 $\\frac{{x - {a}}}{{2}} + {k} = \\frac{{2x + 1}}{{3}}$，方程的解为：",
        stem_en=f"Solve $\\frac{{x - {a}}}{{2}} + {k} = \\frac{{2x + 1}}{{3}}$ by clearing denominators:",
        correct_zh=f"$x = {ans}$",
        correct_en=f"$x = {ans}$",
        distractors_zh=[
            f"$x = {wrong_no_mul_k}$",
            f"$x = {wrong_no_paren}$",
            f"$x = {wrong_sign}$",
        ],
        distractors_en=[
            f"$x = {wrong_no_mul_k}$",
            f"$x = {wrong_no_paren}$",
            f"$x = {wrong_sign}$",
        ],
        misc_codes=(
            "jm_eq_clear_denom_omit_int",
            "jm_paren_minus_partial",
            "jm_transposition_no_flip",
        ),
        explanation_zh=f"两边同乘最简公分母 $6$（整数项 ${k}$ 也必须同乘 $6$），得 $3(x - {a}) + {6 * k} = 2(2x + 1)$，解得 $x = {ans}$。",
        explanation_en=f"Multiply every term including {k} by 6 to get $x = {ans}$.",
        steps_zh=(
            "两边每一项（含常数项）同乘 $6$",
            "分子作为整体加括号展开",
            f"移项合并得 $x = {ans}$",
        ),
    )


def _jm_u02_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    p, q, r = rng.choice([(2, 3, 4), (1, 2, 3), (2, 5, 3)])
    k = rng.choice([3, 4, 5])
    total = (p + q + r) * k
    bc_len = q * k
    if unseen:
        # Unspecified point order on line! Point C on line AB with AB=10, BC=4 -> AC = 14 or 6!
        ab_u = rng.choice([10, 12, 14])
        bc_u = rng.choice([4, 6])
        return kc_spec(
            stem_zh=f"已知三点 $A, B, C$ 在同一直线上（未指明点 $C$ 是否在线段 $AB$ 上），且 $AB = {ab_u}\\text{{ cm}}$，$BC = {bc_u}\\text{{ cm}}$，则线段 $AC$ 的长为：",
            stem_en=f"Collinear points $A, B, C$ satisfy $AB = {ab_u}\\text{{ cm}}$ and $BC = {bc_u}\\text{{ cm}}$ (order unspecified). Possible lengths of $AC$:",
            correct_zh=f"${ab_u + bc_u}\\text{{ cm}}$ 或 ${ab_u - bc_u}\\text{{ cm}}$",
            correct_en=f"${ab_u + bc_u}\\text{{ cm}}$ or ${ab_u - bc_u}\\text{{ cm}}$",
            distractors_zh=[
                f"只有 ${ab_u + bc_u}\\text{{ cm}}$",
                f"只有 ${ab_u - bc_u}\\text{{ cm}}$",
                f"${ab_u}\\text{{ cm}}$ 或 ${bc_u}\\text{{ cm}}$",
            ],
            distractors_en=[
                f"Only ${ab_u + bc_u}\\text{{ cm}}$",
                f"Only ${ab_u - bc_u}\\text{{ cm}}$",
                f"${ab_u}\\text{{ cm}}$ or ${bc_u}\\text{{ cm}}$",
            ],
            misc_codes=(
                "jm_seg_point_order_omit",
                "jm_angle_ray_in_out_omit",
                "jm_transposition_no_flip",
            ),
            explanation_zh=f"未给定点位置顺序须分类：①$C$ 在射线 $AB$ 上且在 $B$ 的外侧时 $AC = {ab_u}+{bc_u}={ab_u + bc_u}\\text{{ cm}}$；②$C$ 在线段 $AB$ 上时 $AC = {ab_u}-{bc_u}={ab_u - bc_u}\\text{{ cm}}$。",
            explanation_en=f"Without point order, $C$ may lie beyond $B$ ({ab_u + bc_u}) or between $A,B$ ({ab_u - bc_u}).",
            steps_zh=(
                "画直线并分类讨论点 $C$ 位于 $B$ 左侧或右侧",
                "分别做和与差计算",
                f"得 ${ab_u + bc_u}\\text{{ cm}}$ 或 ${ab_u - bc_u}\\text{{ cm}}$",
            ),
        )
    return kc_spec(
        stem_zh=f"点 $B, C$ 顺次在线段 $AD$ 上，且 $AB:BC:CD = {p}:{q}:{r}$，若总长 $AD = {total}\\text{{ cm}}$，则线段 $BC$ 的长为：",
        stem_en=f"Points $B, C$ lie on segment $AD$ in order with $AB:BC:CD = {p}:{q}:{r}$ and $AD = {total}\\text{{ cm}}$. Find $BC$:",
        correct_zh=f"${bc_len}\\text{{ cm}}$",
        correct_en=f"${bc_len}\\text{{ cm}}$",
        distractors_zh=[
            f"${p * k}\\text{{ cm}}$",
            f"${r * k}\\text{{ cm}}$",
            f"${total}\\text{{ cm}}$",
        ],
        distractors_en=[
            f"${p * k}\\text{{ cm}}$",
            f"${r * k}\\text{{ cm}}$",
            f"${total}\\text{{ cm}}$",
        ],
        misc_codes=(
            "jm_seg_point_order_omit",
            "jm_transposition_no_flip",
            "jm_paren_minus_partial",
        ),
        explanation_zh=f"设 $AB={p}k, BC={q}k, CD={r}k$，则 $({p}+{q}+{r})k = {total}$，解得 $k={k}$，故 $BC={q}k={bc_len}\\text{{ cm}}$。",
        explanation_en=f"Let segments be {p}k, {q}k, {r}k; k = {k}, so BC = {bc_len} cm.",
        steps_zh=(
            "按比例设每一份为 $k$",
            f"列方程 ${p + q + r}k = {total}$ 求 $k={k}$",
            f"计算 $BC = {q}k = {bc_len}\\text{{ cm}}$",
        ),
    )


def _jm_u02_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        deg = rng.choice((15, 20, 25, 35, 40, 50))
        total = 270 - 2 * deg
        return _math_choices(
            stem_zh=rf"一个锐角的余角与补角之和为 ${total}^\circ$。列方程求这个锐角的度数。",
            stem_en=rf"The complement and supplement of an acute angle add up to ${total}^\circ$. Find the angle.",
            choices=(
                rf"{deg}^\circ",
                rf"{90 - deg}^\circ",
                rf"{180 - deg}^\circ",
                rf"{2 * deg}^\circ",
            ),
            misc_codes=("jm_comp_supp_swap", "jm_geom_angle_cong_err", "jm_transposition_no_flip"),
            explanation_zh=rf"设锐角为 $x^\circ$，则余角为 $(90-x)^\circ$，补角为 $(180-x)^\circ$。由 $(90-x)+(180-x)={total}$ 得 $x={deg}$。",
            explanation_en=rf"Let the angle be $x^\circ$. Solve $90-x+180-x={total}$ to get $x={deg}$.",
            steps_zh=(
                r"余角与原角的和为 $90^\circ$，补角与原角的和为 $180^\circ$。",
                rf"列方程 $270-2x={total}$。",
                rf"解得 $x={deg}$，符合锐角范围。",
            ),
        )
    m, x = rng.choice([(2, 30), (4, 60), (2, 15)])
    offset = (180 - x) - m * (90 - x)
    rel = f"比它余角的 ${m}$ 倍多 ${offset}^\\circ$" if offset > 0 else f"恰好等于它余角的 ${m}$ 倍"
    return kc_spec(
        stem_zh=f"已知一个角的补角{rel}，设该角为 $\\alpha$，则 $\\alpha$ 的余角度数为：",
        stem_en=f"An angle's supplement is {offset} degrees more than {m} times its complement. Find its complement:",
        correct_zh=f"${90 - x}^\\circ$",
        correct_en=f"${90 - x}^\\circ$",
        distractors_zh=[f"${x}^\\circ$", f"${180 - x}^\\circ$", f"${abs(90 - 2 * x) + 5}^\\circ$"],
        distractors_en=[f"${x}^\\circ$", f"${180 - x}^\\circ$", f"${abs(90 - 2 * x) + 5}^\\circ$"],
        misc_codes=("jm_comp_supp_swap", "jm_transposition_no_flip", "jm_paren_minus_partial"),
        explanation_zh=f"余角为 $90^\\circ-\\alpha$，补角为 $180^\\circ-\\alpha$。列方程 $180-\\alpha = {m}(90-\\alpha){offset:+d}$，得 $\\alpha={x}^\\circ$，其余角为 ${90 - x}^\\circ$。",
        explanation_en=f"Solve $180 - \\alpha = {m}(90 - \\alpha) + {offset}$ to get $\\alpha = {x}^\\circ$, complement ${90 - x}^\\circ$.",
        steps_zh=(
            "写出余角 $90^\\circ-\\alpha$ 与补角 $180^\\circ-\\alpha$",
            "列一元一次方程求 $\\alpha$",
            f"注意题问的是“余角”，即 ${90 - x}^\\circ$",
        ),
    )


def _jm_u03_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Parallel line property deduction (given a // b, co-interior angles sum to 180)!
        ang1 = rng.choice([55, 65, 72])
        return kc_spec(
            stem_zh=f"直线 $a \\parallel b$ 被直线 $c$ 所截，若测得同旁内角中的一角 $\\angle 1 = {ang1}^\\circ$，则另一个同旁内角 $\\angle 2$ 的度数及推理依据是：",
            stem_en=f"Parallel lines $a \\parallel b$ are cut by transversal $c$ with co-interior $\\angle 1 = {ang1}^\\circ$. Find co-interior $\\angle 2$ and reason:",
            correct_zh=f"${180 - ang1}^\\circ$，依据为平行线的性质",
            correct_en=f"${180 - ang1}^\\circ$, by parallel-line property",
            distractors_zh=[
                f"${ang1}^\\circ$，依据为同旁内角相等",
                f"${180 - ang1}^\\circ$，依据为平行线的判定",
                f"${90 - ang1}^\\circ$，依据为同旁内角互余",
            ],
            distractors_en=[
                f"${ang1}^\\circ$, co-interior equal",
                f"${180 - ang1}^\\circ$, by parallel-line converse test",
                f"${90 - ang1}^\\circ$, complementary",
            ],
            misc_codes=(
                "jm_parallel_prop_vs_judge",
                "jm_parallel_transversal_mix",
                "jm_comp_supp_swap",
            ),
            explanation_zh=f"由线推角应使用平行线性质“两直线平行，同旁内角互补”，得 $180^\\circ - {ang1}^\\circ = {180 - ang1}^\\circ$。",
            explanation_en=f"Using parallel property, co-interior angles sum to $180^\\circ$, giving ${180 - ang1}^\\circ$.",
            steps_zh=(
                "识别已知平行求角度，选用平行线“性质”",
                "同旁内角互补",
                f"得 ${180 - ang1}^\\circ$",
            ),
        )
    a = rng.choice([55, 65, 72])
    return kc_spec(
        stem_zh=rf"两条直线被第三条直线所截。若一个内角为 ${a}^\circ$，它的同旁内角为多少度，就能判定这两条直线平行？",
        stem_en=rf"Two lines are cut by a transversal. One interior angle measures ${a}^\circ$. Which measure of the same-side interior angle proves that the lines are parallel?",
        correct_zh=rf"${180 - a}^\circ$",
        correct_en=rf"${180 - a}^\circ$",
        distractors_zh=[rf"${a}^\circ$", rf"${90 - a}^\circ$", rf"${90 + a}^\circ$"],
        distractors_en=[rf"${a}^\circ$", rf"${90 - a}^\circ$", rf"${90 + a}^\circ$"],
        misc_codes=(
            "jm_parallel_transversal_mix",
            "jm_comp_supp_swap",
            "jm_parallel_prop_vs_judge",
        ),
        explanation_zh=rf"同旁内角互补，两直线平行。用平角减去已知角，得 $180^\circ-{a}^\circ={180 - a}^\circ$。",
        explanation_en=rf"Supplementary same-side interior angles imply parallel lines, so the required angle is $180^\circ-{a}^\circ={180 - a}^\circ$.",
        steps_zh=(
            "先确认两角是同旁内角。",
            r"判定平行要求它们的和为 $180^\circ$。",
            rf"相减得 ${180 - a}^\circ$。",
        ),
    )


def _jm_u03_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    ang = rng.choice([52, 64, 70])
    ans = 180 - ang
    if unseen:
        # Angle -> parallel -> corresponding/alternate angle! Given co-interior sum 180 -> parallel -> corresponding angle = ang!
        return kc_spec(
            stem_zh=rf"直线 $a,b$ 被另一条直线所截。同旁内角 $\angle 1={ang}^\circ$ 和 $\angle 2={ans}^\circ$ 互补，可推出 $a\parallel b$。由此又推出同位角 $\angle 4=\angle 1$。两次推理依次用了什么？",
            stem_en=rf"A transversal cuts lines $a$ and $b$. Same-side interior angles of ${ang}^\circ$ and ${ans}^\circ$ establish $a\parallel b$. Then corresponding angles are equal. Which two reasons are used, in order?",
            correct_zh="先判定，后用性质",
            correct_en="Test then property",
            distractors_zh=["先用性质，后判定", "两次都用判定", "两次都用性质"],
            distractors_en=["Property then test", "Two tests", "Two properties"],
            misc_codes=(
                "jm_parallel_prop_vs_judge",
                "converse_confusion",
                "jm_parallel_prop_vs_judge",
            ),
            explanation_zh="由角相等/互补推平行称为“判定”；由已知平行推角相等/互补称为“性质”。",
            explanation_en="Angles -> parallel is a test; parallel -> angles is a property.",
            steps_zh=(
                "第一步由同旁内角互补推平行→判定",
                "第二步由平行推同位角相等→性质",
                "确认顺序：先判定后性质",
            ),
        )
    return kc_spec(
        stem_zh=rf"直线 $AB,CD$ 被直线 $EF$ 所截。已知内错角 $\angle 1=\angle 2={ang}^\circ$，由此判定 $AB\parallel CD$。若 $\angle 3$ 与 $\angle 1$ 是同旁内角，则 $\angle 3$ 的度数与这一步的依据分别是什么？",
        stem_en=rf"Lines $AB,CD$ are cut by $EF$. Equal alternate interior angles $\angle 1=\angle 2={ang}^\circ$ establish $AB\parallel CD$. If $\angle 3$ and $\angle 1$ are same-side interior angles, find $\angle 3$ and give the reason.",
        correct_zh=f"${ans}^\\circ$；两直线平行，同旁内角互补",
        correct_en=f"${ans}^\\circ$; parallel lines imply supplementary co-interior angles",
        distractors_zh=[
            f"${ans}^\\circ$；同旁内角互补，两直线平行",
            f"${ang}^\\circ$；两直线平行，同旁内角相等",
            f"${90 - ang}^\\circ$；两直线平行，内错角相等",
        ],
        distractors_en=[
            f"${ans}^\\circ$; supplementary co-interior implies parallel",
            f"${ang}^\\circ$; parallel lines imply co-interior equal",
            f"${90 - ang}^\\circ$; parallel lines imply alternate interior equal",
        ],
        misc_codes=(
            "jm_parallel_prop_vs_judge",
            "jm_parallel_transversal_mix",
            "jm_vertical_angle_nonline",
        ),
        explanation_zh=f"前半段用判定“内错角相等，两直线平行”；后半段已知平行求角，必须用性质“两直线平行，同旁内角互补”，得 $180^\\circ - {ang}^\\circ = {ans}^\\circ$。",
        explanation_en=f"Second step derives angle from parallel lines (property), giving $180^\\circ - {ang}^\\circ = {ans}^\\circ$.",
        steps_zh=(
            "前段由角相等用“判定”证平行",
            "后段由平行用“性质”求同旁内角",
            f"计算 $180^\\circ - {ang}^\\circ = {ans}^\\circ$",
        ),
    )


def _jm_u04_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    inner_sq, root_val = rng.choice([(16, 4), (81, 9), (625, 25)])
    first_root = int(inner_sq**0.5)
    ans = int(first_root**0.5)
    if unseen:
        # Contrast: square roots (+/-) of sqrt(inner_sq) vs arithmetic square root!
        return kc_spec(
            stem_zh=f"求 $\\sqrt{{{inner_sq}}}$ 的平方根（注意不是算术平方根），结果是：",
            stem_en=f"Find the square roots (both positive and negative) of $\\sqrt{{{inner_sq}}}$:",
            correct_zh=f"$\\pm {ans}$",
            correct_en=f"$\\pm {ans}$",
            distractors_zh=[f"${ans}$", f"$\\pm {first_root}$", f"${first_root}$"],
            distractors_en=[f"${ans}$", f"$\\pm {first_root}$", f"${first_root}$"],
            misc_codes=(
                "jm_sqrt_vs_arith_sqrt_sign",
                "jm_abs_neg_sign_drop",
                "jm_radical_domain_neg_miss",
            ),
            explanation_zh=f"先化简 $\\sqrt{{{inner_sq}}} = {first_root}$；再求 ${first_root}$ 的平方根（有两个且互为相反数），即 $\\pm {ans}$。",
            explanation_en=f"First simplify $\\sqrt{{{inner_sq}}}={first_root}$; its square roots are $\\pm {ans}$.",
            steps_zh=(
                f"先算出 $\\sqrt{{{inner_sq}}} = {first_root}$",
                f"求 ${first_root}$ 的平方根需带 $\\pm$",
                f"得 $\\pm {ans}$",
            ),
        )
    return kc_spec(
        stem_zh=f"计算嵌套算术平方根 $\\sqrt{{\\sqrt{{{inner_sq}}}}}$ 的正确结果是：",
        stem_en=f"Evaluate $\\sqrt{{\\sqrt{{{inner_sq}}}}}$:",
        correct_zh=f"${ans}$",
        correct_en=f"${ans}$",
        distractors_zh=[f"$\\pm {ans}$", f"${first_root}$", f"$\\pm {first_root}$"],
        distractors_en=[f"$\\pm {ans}$", f"${first_root}$", f"$\\pm {first_root}$"],
        misc_codes=(
            "jm_sqrt_vs_arith_sqrt_sign",
            "jm_abs_neg_sign_drop",
            "jm_radical_domain_neg_miss",
        ),
        explanation_zh=f"先算内层 $\\sqrt{{{inner_sq}}} = {first_root}$（非负算术平方根），再算外层 $\\sqrt{{{first_root}}} = {ans}$，算术平方根非负，不能带 $\\pm$。",
        explanation_en=f"First $\\sqrt{{{inner_sq}}} = {first_root}$, then $\\sqrt{{{first_root}}} = {ans}$ (principal non-negative root).",
        steps_zh=(
            f"先计算内层算术平方根 $\\sqrt{{{inner_sq}}} = {first_root}$",
            f"再计算外层 $\\sqrt{{{first_root}}} = {ans}$",
            "确认算术平方根只取非负值",
        ),
    )


def _jm_u04_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    x = rng.choice([-4, -3, 5])
    y = rng.choice([2, -6, 7])
    dx = abs(y)
    dy = abs(x)
    if unseen:
        # Inverse: point P in Quadrant II or IV with given distances d_x and d_y to axes -> find P(x, y)!
        d_x_axis = rng.choice([3, 5])
        d_y_axis = rng.choice([4, 6])
        return kc_spec(
            stem_zh=f"已知第二象限内一点 $P$ 到 $x$ 轴的距离为 ${d_x_axis}$，到 $y$ 轴的距离为 ${d_y_axis}$，则点 $P$ 的坐标是：",
            stem_en=f"Point $P$ in Quadrant II has distance ${d_x_axis}$ to the $x$-axis and ${d_y_axis}$ to the $y$-axis. Find $P$:",
            correct_zh=f"$(-{d_y_axis}, {d_x_axis})$",
            correct_en=f"$(-{d_y_axis}, {d_x_axis})$",
            distractors_zh=[
                f"$(-{d_x_axis}, {d_y_axis})$",
                f"$({d_y_axis}, -{d_x_axis})$",
                f"$({d_x_axis}, {d_y_axis})$",
            ],
            distractors_en=[
                f"$(-{d_x_axis}, {d_y_axis})$",
                f"$({d_y_axis}, -{d_x_axis})$",
                f"$({d_x_axis}, {d_y_axis})$",
            ],
            misc_codes=("jm_coord_axis_dist_swap", "jm_coord_sym_stat_err", "sign_inversion"),
            explanation_zh=f"到 $x$ 轴距离 ${d_x_axis}$ 得 $|y|={d_x_axis}$，到 $y$ 轴距离 ${d_y_axis}$ 得 $|x|={d_y_axis}$；第二象限 $x < 0, y > 0$，故 $P(-{d_y_axis}, {d_x_axis})$。",
            explanation_en=f"In Quadrant II ($x<0, y>0$), $|y|={d_x_axis}$ and $|x|={d_y_axis}$ give $(-{d_y_axis}, {d_x_axis})$.",
            steps_zh=(
                f"由“到 $x$ 轴看 $|y|$，到 $y$ 轴看 $|x|$”得 $|x|={d_y_axis}, |y|={d_x_axis}$",
                "第二象限符号为 $(-, +)$",
                f"写出坐标 $(-{d_y_axis}, {d_x_axis})$",
            ),
        )
    return kc_spec(
        stem_zh=f"在平面直角坐标系中，点 $P({x}, {y})$ 到 $x$ 轴、$y$ 轴的距离分别是：",
        stem_en=f"Find the distances from $P({x}, {y})$ to the $x$-axis and $y$-axis respectively:",
        correct_zh=f"到 $x$ 轴距离 ${dx}$，到 $y$ 轴距离 ${dy}$",
        correct_en=f"${dx}$ to x-axis, ${dy}$ to y-axis",
        distractors_zh=[
            f"到 $x$ 轴距离 ${dy}$，到 $y$ 轴距离 ${dx}$",
            f"到 $x$ 轴距离 ${y if y < 0 else -y}$，到 $y$ 轴距离 ${x if x < 0 else -x}$",
            f"到 $x$ 轴距离 ${abs(x + y)}$，到 $y$ 轴距离 ${abs(x - y)}$",
        ],
        distractors_en=[
            f"${dy}$ to x-axis, ${dx}$ to y-axis",
            f"${-abs(y)}$ to x-axis, ${-abs(x)}$ to y-axis",
            f"${abs(x + y)}$ to x-axis, ${abs(x - y)}$ to y-axis",
        ],
        misc_codes=("jm_coord_axis_dist_swap", "jm_abs_neg_sign_drop", "jm_coord_sym_stat_err"),
        explanation_zh=f"点 $P(x,y)$ 到 $x$ 轴的距离是纵坐标绝对值 $|y| = {dx}$，到 $y$ 轴的距离是横坐标绝对值 $|x| = {dy}$。",
        explanation_en=f"Distance to x-axis is $|y| = {dx}$; distance to y-axis is $|x| = {dy}$.",
        steps_zh=(
            "到 $x$ 轴的垂线段沿竖直方向，到 $y$ 轴的垂线段沿水平方向",
            f"计算 $|y| = |{y}| = {dx}$，$|x| = |{x}| = {dy}$",
            "距离均为非负数",
        ),
    )


def _jm_u05_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    x0, y0 = rng.choice([(2, -1), (3, 2), (-1, 4)])
    c1 = 2 * x0 + 3 * y0
    c2 = 3 * x0 - 2 * y0
    if unseen:
        # Inverse: given solution (x0, y0) of ax + y = ... and x - by = ..., find parameters (a, b) or a+b!
        a_p = rng.choice([2, 3])
        b_p = rng.choice([2, 4])
        rhs1 = a_p * x0 + y0
        rhs2 = x0 - b_p * y0
        return kc_spec(
            stem_zh=f"已知 $\\begin{{cases}} x = {x0} \\\\ y = {y0} \\end{{cases}}$ 是方程组 $\\begin{{cases}} ax + y = {rhs1} \\\\ x - by = {rhs2} \\end{{cases}}$ 的解，则 $a + b$ 的值为：",
            stem_en=f"If $(x, y) = ({x0}, {y0})$ solves $ax + y = {rhs1}$ and $x - by = {rhs2}$, find $a + b$:",
            correct_zh=f"${a_p + b_p}$",
            correct_en=f"${a_p + b_p}$",
            distractors_zh=[f"${a_p - b_p}$", f"${-a_p - b_p}$", f"${a_p * b_p + 1}$"],
            distractors_en=[f"${a_p - b_p}$", f"${-a_p - b_p}$", f"${a_p * b_p + 1}$"],
            misc_codes=("jm_linear_sys_elim_err", "jm_transposition_no_flip", "sign_inversion"),
            explanation_zh=f"将 $x={x0}, y={y0}$ 代入得 ${x0}a + ({y0}) = {rhs1} \\implies a={a_p}$，${x0} - ({y0})b = {rhs2} \\implies b={b_p}$，故 $a+b={a_p + b_p}$。",
            explanation_en=f"Substituting $({x0}, {y0})$ gives $a={a_p}$ and $b={b_p}$, sum ${a_p + b_p}$.",
            steps_zh=(
                f"把 $x={x0}, y={y0}$ 代入两个方程",
                f"解出 $a={a_p}$ 与 $b={b_p}$",
                f"求得 $a+b={a_p + b_p}$",
            ),
        )
    return kc_spec(
        stem_zh=f"用加减消元法解二元一次方程组 $\\begin{{cases}} 2x + 3y = {c1} \\\\ 3x - 2y = {c2} \\end{{cases}}$，正确的解是：",
        stem_en=f"Solve the linear system $2x + 3y = {c1}, 3x - 2y = {c2}$ by elimination:",
        correct_zh=f"$x = {x0},\\ y = {y0}$",
        correct_en=f"$x = {x0}, y = {y0}$",
        distractors_zh=[
            f"$x = {y0},\\ y = {x0}$",
            f"$x = {-x0},\\ y = {y0}$",
            f"$x = {x0},\\ y = {-y0}$",
        ],
        distractors_en=[
            f"$x = {y0}, y = {x0}$",
            f"$x = {-x0}, y = {y0}$",
            f"$x = {x0}, y = {-y0}$",
        ],
        misc_codes=("jm_linear_sys_elim_err", "jm_paren_minus_partial", "sign_inversion"),
        explanation_zh=f"①$\\times 2 +$ ②$\\times 3$ 消去 $y$ 得 $13x = {2 * c1 + 3 * c2}$，解得 $x = {x0}$，回代得 $y = {y0}$。",
        explanation_en=f"Eliminating $y$ via $2\\cdot(1)+3\\cdot(2)$ yields $x = {x0}, y = {y0}$.",
        steps_zh=(
            "找 $y$ 系数绝对值最小公倍数 $6$，①$\\times 2$ 且 ②$\\times 3$",
            "两式相加消去 $y$ 求 $x$",
            f"回代求得 $x={x0}, y={y0}$",
        ),
    )


def _jm_u05_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([-2, -3, -4])
    rhs = rng.choice([6, 12, -8])
    sol = rhs // k
    if unseen:
        # Linear inequality with negative coefficient & constant shift: 1 - k_pos*x >= rhs_u -> negative flip!
        kp = abs(k)
        b_u = 3
        sol_u = rng.choice([-2, 2, 4])
        rhs_u = b_u - kp * sol_u
        return kc_spec(
            stem_zh=f"解含有负系数的一次不等式 ${b_u} - {kp}x \\ge {rhs_u}$，并在数轴上确定端点开闭，解集为：",
            stem_en=f"Solve ${b_u} - {kp}x \\ge {rhs_u}$:",
            correct_zh=f"$x \\le {sol_u}$",
            correct_en=f"$x \\le {sol_u}$",
            distractors_zh=[f"$x \\ge {sol_u}$", f"$x < {sol_u}$", f"$x \\le {-sol_u - 1}$"],
            distractors_en=[f"$x \\ge {sol_u}$", f"$x < {sol_u}$", f"$x \\le {-sol_u - 1}$"],
            misc_codes=(
                "jm_ineq_neg_no_flip",
                "jm_ineq_endpt_open_closed",
                "jm_transposition_no_flip",
            ),
            explanation_zh=f"移项得 $-{kp}x \\ge {rhs_u - b_u}$，两边同除以负数 $-{kp}$ 时不等号方向必须反转为 $\\le$，得 $x \\le {sol_u}$。",
            explanation_en=f"$-{kp}x \\ge {rhs_u - b_u}$; dividing by negative $-{kp}$ flips to $x \\le {sol_u}$.",
            steps_zh=(
                "移常数项注意变号",
                f"同除以 $-{kp} < 0$ 时反转不等号",
                f"保留等号得 $x \\le {sol_u}$",
            ),
        )
    return kc_spec(
        stem_zh=f"依据不等式性质解不等式 ${k}x > {rhs}$，正确的解集是：",
        stem_en=f"Solve the inequality ${k}x > {rhs}$:",
        correct_zh=f"$x < {sol}$",
        correct_en=f"$x < {sol}$",
        distractors_zh=[f"$x > {sol}$", f"$x < {-sol}$", f"$x \\le {sol}$"],
        distractors_en=[f"$x > {sol}$", f"$x < {-sol}$", f"$x \\le {sol}$"],
        misc_codes=("jm_ineq_neg_no_flip", "jm_neg_num_order", "sign_inversion"),
        explanation_zh=f"不等式两边同除以负数 ${k}$ 时，不等号方向必须改变，因此由 ${k}x > {rhs}$ 得 $x < {sol}$。",
        explanation_en=f"Dividing both sides by negative {k} reverses the inequality sign: $x < {sol}$.",
        steps_zh=(f"识别系数 ${k} < 0$", "两边同除以负数时反转不等号方向", f"得 $x < {sol}$"),
    )


def _jm_u05_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    lo, hi, b = rng.choice([(-3, 7, -1), (-5, 5, 1), (-1, 9, -3)])
    left = (lo - b) // 2
    right = (hi - b) // 2
    if unseen:
        # Inequality system with exact integer count constraint -> find parameter range!
        return kc_spec(
            stem_zh=f"若不等式组 $\\begin{{cases}} x > {left} \\\\ x \\le a \\end{{cases}}$ 恰有 $3$ 个整数解，则实数 $a$ 的取值范围是：",
            stem_en=f"If $\\begin{{cases}} x > {left} \\\\ x \\le a \\end{{cases}}$ has exactly $3$ integer solutions, find the range of $a$:",
            correct_zh=f"${left + 3} \\le a < {left + 4}$",
            correct_en=f"${left + 3} \\le a < {left + 4}$",
            distractors_zh=[
                f"${left + 3} < a \\le {left + 4}$",
                f"${left + 2} < a \\le {left + 3}$",
                f"${left + 3} \\le a \\le {left + 4}$",
            ],
            distractors_en=[
                f"${left + 3} < a \\le {left + 4}$",
                f"${left + 2} < a \\le {left + 3}$",
                f"${left + 3} \\le a \\le {left + 4}$",
            ],
            misc_codes=(
                "jm_ineq_endpt_open_closed",
                "jm_ineq_set_union_swap",
                "jm_ineq_neg_no_flip",
            ),
            explanation_zh=f"大于 ${left}$ 的前 $3$ 个整数为 ${left + 1}, {left + 2}, {left + 3}$；结合 $x \\le a$（含端点）检验得 $a = {left + 3}$ 恰有 $3$ 个解，$a = {left + 4}$ 则有 $4$ 个解，故 ${left + 3} \\le a < {left + 4}$。",
            explanation_en=f"First 3 integers above ${left}$ end at ${left + 3}$; testing endpoints gives ${left + 3} \\le a < {left + 4}$.",
            steps_zh=(
                f"列出前 3 个整数解 ${left + 1}, {left + 2}, {left + 3}$",
                "分别代入端点值验证开闭是否合题意",
                f"确定 ${left + 3} \\le a < {left + 4}$",
            ),
        )
    return kc_spec(
        stem_zh=f"求解双连不等式 ${lo} < 2x {b:+d} \\le {hi}$，正确的解集是：",
        stem_en=f"Solve the compound inequality ${lo} < 2x {b:+d} \\le {hi}$:",
        correct_zh=f"${left} < x \\le {right}$",
        correct_en=f"${left} < x \\le {right}$",
        distractors_zh=[
            f"${left} \\le x < {right}$",
            f"${left - b} < x \\le {right - b}$",
            f"$x < {left}$ 或 $x \\ge {right}$",
        ],
        distractors_en=[
            f"${left} \\le x < {right}$",
            f"${left - b} < x \\le {right - b}$",
            f"$x < {left}$ or $x \\ge {right}$",
        ],
        misc_codes=("jm_ineq_set_union_swap", "jm_ineq_neg_no_flip", "jm_ineq_endpt_open_closed"),
        explanation_zh=f"三部分同时减去 ${b}$ 再同除以正数 $2$，端点开闭严格保留，得 ${left} < x \\le {right}$。",
        explanation_en=f"Subtract {b} across all three parts and divide by 2, preserving strict/inclusive bounds: ${left} < x \\le {right}$.",
        steps_zh=(
            f"左中右三段同加 ${-b}$",
            "三段同除以正数 $2$，不等号方向与开闭端不变",
            f"得解集 ${left} < x \\le {right}$",
        ),
    )


def _jm_u06_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a, b = rng.choice([(38, 62), (44, 74), (52, 68)])
    ext = a + b
    adj = 180 - ext
    if unseen:
        # Inverse: given exterior angle at C and angle A, find angle B (or polygon exterior angle sum 360)!
        return kc_spec(
            stem_zh=f"在 $\\triangle ABC$ 中，顶点 $C$ 处的一个外角为 ${ext}^\\circ$，且与它不相邻的内角 $\\angle A = {a}^\\circ$，则另一个不相邻内角 $\\angle B$ 与三角形内角 $\\angle ACB$ 分别是：",
            stem_en=f"In $\\triangle ABC$, exterior angle at $C$ is ${ext}^\\circ$ and $\\angle A = {a}^\\circ$. Find $\\angle B$ and $\\angle ACB$:",
            correct_zh=f"$\\angle B = {b}^\\circ$，$\\angle ACB = {adj}^\\circ$",
            correct_en=f"$\\angle B = {b}^\\circ,\\ \\angle ACB = {adj}^\\circ$",
            distractors_zh=[
                f"$\\angle B = {adj}^\\circ$，$\\angle ACB = {b}^\\circ$",
                f"$\\angle B = {ext}^\\circ$，$\\angle ACB = {adj}^\\circ$",
                f"$\\angle B = {b}^\\circ$，$\\angle ACB = {180 - a}^\\circ$",
            ],
            distractors_en=[
                f"$\\angle B = {adj}^\\circ,\\ \\angle ACB = {b}^\\circ$",
                f"$\\angle B = {ext}^\\circ,\\ \\angle ACB = {adj}^\\circ$",
                f"$\\angle B = {b}^\\circ,\\ \\angle ACB = {180 - a}^\\circ$",
            ],
            misc_codes=("jm_geom_angle_cong_err", "jm_comp_supp_swap", "jm_angle_ray_in_out_omit"),
            explanation_zh=f"外角等于不相邻两内角和：$\\angle B = {ext}^\\circ - {a}^\\circ = {b}^\\circ$；内角 $\\angle ACB$ 与外角互补，得 $180^\\circ - {ext}^\\circ = {adj}^\\circ$。",
            explanation_en=f"$\\angle B = {ext}^\\circ - {a}^\\circ = {b}^\\circ$ and supplementary $\\angle ACB = {adj}^\\circ$.",
            steps_zh=(
                f"用外角和性质算 $\\angle B = {ext}^\\circ - {a}^\\circ = {b}^\\circ$",
                f"用邻补角算 $\\angle ACB = 180^\\circ - {ext}^\\circ = {adj}^\\circ$",
                "核对内角和 $180^\\circ$",
            ),
        )
    return kc_spec(
        stem_zh=f"在 $\\triangle ABC$ 中，已知 $\\angle A = {a}^\\circ$，$\\angle B = {b}^\\circ$，则顶点 $C$ 处的一个外角度数为：",
        stem_en=f"In $\\triangle ABC$, $\\angle A = {a}^\\circ$ and $\\angle B = {b}^\\circ$. Find an exterior angle at $C$:",
        correct_zh=f"${ext}^\\circ$",
        correct_en=f"${ext}^\\circ$",
        distractors_zh=[f"${adj}^\\circ$", f"${180 - a}^\\circ$", f"${360 - ext}^\\circ$"],
        distractors_en=[f"${adj}^\\circ$", f"${180 - a}^\\circ$", f"${360 - ext}^\\circ$"],
        misc_codes=("jm_geom_angle_cong_err", "jm_comp_supp_swap", "jm_angle_ray_in_out_omit"),
        explanation_zh=f"三角形的一个外角等于与它不相邻的两个内角之和，将 $BC$ 延长至 $D$，则 $\\angle ACD = \\angle A + \\angle B = {a}^\\circ + {b}^\\circ = {ext}^\\circ$。",
        explanation_en=f"An exterior angle equals the sum of the two remote interior angles: ${a}^\\circ + {b}^\\circ = {ext}^\\circ$.",
        steps_zh=(
            "定位与 $C$ 处外角不相邻的内角 $\\angle A, \\angle B$",
            f"直接相加得 ${a}^\\circ + {b}^\\circ = {ext}^\\circ$",
            "避免误答为内角 $\\angle ACB$",
        ),
    )


def _jm_u06_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    side_pair = rng.choice(
        [
            ("AB = DC,\\ AC = DB", "SSS"),
            ("\\angle A = \\angle D,\\ \\angle ACB = \\angle DBC", "AAS"),
        ]
    )
    if unseen:
        # Bowtie / vertical-angle congruent pair: OA=OD, OB=OC -> vertical angles AOB=DOC -> SAS + vertex alignment!
        return kc_spec(
            stem_zh="线段 $AD$ 与 $BC$ 相交于点 $O$，若已知 $OA = OD$、$OB = OC$，利用隐含的对顶角条件可证全等。规范的结论与判定依据是：",
            stem_en="Segments $AD$ and $BC$ intersect at $O$ with $OA = OD$ and $OB = OC$. State the valid congruence and criterion:",
            correct_zh="$\\triangle AOB \\cong \\triangle DOC$，依据为 $SAS$",
            correct_en="$\\triangle AOB \\cong \\triangle DOC$ by $SAS$",
            distractors_zh=[
                "$\\triangle AOB \\cong \\triangle OCD$，依据为 $SAS$",
                "$\\triangle AOB \\cong \\triangle DOC$，依据为 $SSA$",
                "$\\triangle AOB \\cong \\triangle DOC$，依据为 $ASA$",
            ],
            distractors_en=[
                "$\\triangle AOB \\cong \\triangle OCD$ by $SAS$",
                "$\\triangle AOB \\cong \\triangle DOC$ by $SSA$",
                "$\\triangle AOB \\cong \\triangle DOC$ by $ASA$",
            ],
            misc_codes=(
                "jm_cong_vertex_order_swap",
                "jm_geom_angle_cong_err",
                "jm_vertical_angle_nonline",
            ),
            explanation_zh="对顶角 $\\angle AOB = \\angle DOC$ 恰为已知两边的夹角，构成 SAS；且 $A \\leftrightarrow D, O \\leftrightarrow O, B \\leftrightarrow C$，写为 $\\triangle AOB \\cong \\triangle DOC$。",
            explanation_en="Vertical angles $\\angle AOB = \\angle DOC$ are included between $OA, OB$ and $OD, OC$, giving SAS with aligned vertices.",
            steps_zh=(
                "找出隐含对顶角 $\\angle AOB = \\angle DOC$",
                "确认两对边夹此角构成 SAS",
                "按 $A\\leftrightarrow D, B\\leftrightarrow C$ 对齐顶点",
            ),
        )
    return kc_spec(
        stem_zh=f"已知 $\\triangle ABC$ 与 $\\triangle DCB$ 有公共边 $BC$，若补充条件 ${side_pair[0]}$，则判定 $\\triangle ABC \\cong \\triangle DCB$ 所用的规范全等依据及对应写法是：",
        stem_en=f"Triangles $ABC$ and $DCB$ share common side $BC$. With ${side_pair[0]}$, state the valid congruence criterion:",
        correct_zh=f"$\\triangle ABC \\cong \\triangle DCB$，依据为 ${side_pair[1]}$",
        correct_en=f"$\\triangle ABC \\cong \\triangle DCB$ by {side_pair[1]}",
        distractors_zh=[
            "$\\triangle ABC \\cong \\triangle BCD$，依据为 $SSA$",
            "$\\triangle ABC \\cong \\triangle DBC$，依据为 $AAA$",
            "$\\triangle ABC \\cong \\triangle DCB$，依据为 $SSA$",
        ],
        distractors_en=[
            "$\\triangle ABC \\cong \\triangle BCD$ by $SSA$",
            "$\\triangle ABC \\cong \\triangle DBC$ by $AAA$",
            "$\\triangle ABC \\cong \\triangle DCB$ by $SSA$",
        ],
        misc_codes=(
            "jm_geom_angle_cong_err",
            "jm_cong_vertex_order_swap",
            "jm_parallel_prop_vs_judge",
        ),
        explanation_zh=f"挖掘隐含条件“公共边 $BC = CB$”，结合给定条件按对应顶点对齐写出 $\\triangle ABC \\cong \\triangle DCB$（${side_pair[1]}$）。一般的两边和其中一边的对角相等，或只有三个角对应相等，都不足以保证全等。",
        explanation_en=f"Using common side $BC = CB$ and vertex alignment gives $\\triangle ABC \\cong \\triangle DCB$ by {side_pair[1]}; SSA/AAA are invalid.",
        steps_zh=(
            "写出公共边 $BC = CB$ 这一隐含条件",
            "逐一对照对应顶点位置（$A \\leftrightarrow D, B \\leftrightarrow C$）",
            f"给出合规依据 {side_pair[1]}",
        ),
    )


def _jm_u06_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    base_half = rng.choice([5, 6, 7])
    base = 2 * base_half
    top_half = rng.choice([25, 32, 35])
    if unseen:
        base_ang = rng.choice([55, 65, 70])
        top_ang = 180 - 2 * base_ang
        return kc_spec(
            stem_zh=f"在等腰 $\\triangle ABC$ 中，$AB = AC$，底角 $\\angle B = {base_ang}^\\circ$，点 $D$ 为底边 $BC$ 的中点。连接 $AD$ 后，$\\angle BAD$ 与 $\\angle ADB$ 的度数分别是：",
            stem_en=f"In isosceles $\\triangle ABC$ ($AB=AC$), $\\angle B = {base_ang}^\\circ$ and $D$ is the midpoint of $BC$. Find $\\angle BAD$ and $\\angle ADB$:",
            correct_zh=f"$\\angle BAD = {90 - base_ang}^\\circ$，$\\angle ADB = 90^\\circ$",
            correct_en=f"$\\angle BAD = {90 - base_ang}^\\circ,\\ \\angle ADB = 90^\\circ$",
            distractors_zh=[
                f"$\\angle BAD = {top_ang}^\\circ$，$\\angle ADB = 90^\\circ$",
                f"$\\angle BAD = {90 - base_ang}^\\circ$，$\\angle ADB = {base_ang}^\\circ$",
                f"$\\angle BAD = {base_ang}^\\circ$，$\\angle ADB = 90^\\circ$",
            ],
            distractors_en=[
                f"$\\angle BAD = {top_ang}^\\circ,\\ \\angle ADB = 90^\\circ$",
                f"$\\angle BAD = {90 - base_ang}^\\circ,\\ \\angle ADB = {base_ang}^\\circ$",
                f"$\\angle BAD = {base_ang}^\\circ,\\ \\angle ADB = 90^\\circ$",
            ],
            misc_codes=(
                "jm_isosceles_case_split_miss",
                "jm_angle_bisector_perp_miss",
                "jm_geom_angle_cong_err",
            ),
            explanation_zh=f"由等腰三角形“三线合一”，底边中线 $AD$ 也是顶角平分线和底边上的高，故 $\\angle ADB = 90^\\circ$，且 $\\angle BAD = 90^\\circ - {base_ang}^\\circ = {90 - base_ang}^\\circ$。",
            explanation_en=f"By three-lines-in-one, median $AD$ is perpendicular to $BC$ ($90^\\circ$) and bisects apex angle (${90 - base_ang}^\\circ$).",
            steps_zh=(
                "识别 $D$ 为底边中点",
                "应用三线合一得 $AD \\perp BC$ 且平分 $\\angle BAC$",
                f"得 $\\angle BAD={90 - base_ang}^\\circ, \\angle ADB=90^\\circ$",
            ),
        )
    return kc_spec(
        stem_zh=f"在等腰 $\\triangle ABC$ 中，$AB = AC$，顶角平分线 $AD$ 交底边 $BC$ 于 $D$；若 $BC = {base}\\text{{ cm}}$ 且 $\\angle BAD = {top_half}^\\circ$，则 $BD$ 与 $\\angle ADC$ 的大小分别为：",
        stem_en=f"In isosceles $\\triangle ABC$ ($AB=AC$), angle bisector $AD$ meets $BC={base}$ cm at $D$, with $\\angle BAD={top_half}^\\circ$. Find $BD$ and $\\angle ADC$:",
        correct_zh=f"$BD = {base_half}\\text{{ cm}}$，$\\angle ADC = 90^\\circ$",
        correct_en=f"$BD = {base_half}\\text{{ cm}},\\ \\angle ADC = 90^\\circ$",
        distractors_zh=[
            f"$BD = {base}\\text{{ cm}}$，$\\angle ADC = 90^\\circ$",
            f"$BD = {base_half}\\text{{ cm}}$，$\\angle ADC = {180 - 2 * top_half}^\\circ$",
            f"$BD = {base_half}\\text{{ cm}}$，$\\angle ADC = {90 - top_half}^\\circ$",
        ],
        distractors_en=[
            f"$BD = {base}\\text{{ cm}},\\ \\angle ADC = 90^\\circ$",
            f"$BD = {base_half}\\text{{ cm}},\\ \\angle ADC = {180 - 2 * top_half}^\\circ$",
            f"$BD = {base_half}\\text{{ cm}},\\ \\angle ADC = {90 - top_half}^\\circ$",
        ],
        misc_codes=(
            "jm_isosceles_case_split_miss",
            "jm_parallel_transversal_mix",
            "jm_angle_bisector_perp_miss",
        ),
        explanation_zh=f"由等腰三角形“三线合一”，顶角平分线 $AD$ 同时是底边中线与底边上的高，故 $BD = \\frac{{1}}{{2}}BC = {base_half}\\text{{ cm}}$ 且 $\\angle ADC = 90^\\circ$。",
        explanation_en=f"By the three-lines-in-one property of isosceles triangles, $AD$ bisects $BC$ perpendicularly: $BD={base_half}$ cm and $\\angle ADC=90^\\circ$.",
        steps_zh=(
            "确认 $AB=AC$ 的等腰三角形及顶角平分线 $AD$",
            "应用“三线合一”得中点与垂直关系",
            f"求得 $BD={base_half}\\text{{ cm}}, \\angle ADC=90^\\circ$",
        ),
    )


def _jm_u07_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    if unseen:
        # Inverse: given x^2 + m*x + k^2 is a perfect square trinomial, find m!
        return kc_spec(
            stem_zh=rf"二次三项式 $x^2+mxy+{k * k}y^2$ 是关于 $x,y$ 的完全平方式。根据乘法公式，求常数 $m$ 的全部可能值。",
            stem_en=f"If $x^2 + mxy + {k * k}y^2$ is a perfect square trinomial, find all possible values of $m$:",
            correct_zh=f"$\\pm {2 * k}$",
            correct_en=f"$\\pm {2 * k}$",
            distractors_zh=[f"仅 ${2 * k}$", rf"$\pm {k}$", f"仅 ${-2 * k}$"],
            distractors_en=[f"Only ${2 * k}$", rf"$\pm {k}$", f"Only ${-2 * k}$"],
            misc_codes=("formula_misapplied", "jm_quad_delta_coeff_sign", "sign_inversion"),
            explanation_zh=f"完全平方式可能是 $(x + {k}y)^2$ 或 $(x - {k}y)^2$，中间项系数为 $\\pm 2\\cdot 1\\cdot {k} = \\pm {2 * k}$（不可漏掉负号）。",
            explanation_en=f"Both $(x + {k}y)^2$ and $(x - {k}y)^2$ match, so $m = \\pm {2 * k}$.",
            steps_zh=(
                f"将首尾分别写成 $x^2$ 与 $({k}y)^2$",
                "回忆完全平方式中间项有正负两种符号 $\\pm 2ab$",
                f"得 $m = \\pm {2 * k}$",
            ),
        )
    return kc_spec(
        stem_zh=f"运用完全平方公式标准展开 $(x - {k}y)^2$，结果完全正确的是：",
        stem_en=f"Expand $(x - {k}y)^2$ using the square of a binomial:",
        correct_zh=f"$x^2 - {2 * k}xy + {k * k}y^2$",
        correct_en=f"$x^2 - {2 * k}xy + {k * k}y^2$",
        distractors_zh=[
            f"$x^2 - {k * k}y^2$",
            f"$x^2 - {k}xy + {k * k}y^2$",
            f"$x^2 - {2 * k}xy - {k * k}y^2$",
        ],
        distractors_en=[
            f"$x^2 - {k * k}y^2$",
            f"$x^2 - {k}xy + {k * k}y^2$",
            f"$x^2 - {2 * k}xy - {k * k}y^2$",
        ],
        misc_codes=("formula_misapplied", "jm_paren_minus_partial", "jm_pow_neg_base_paren"),
        explanation_zh=f"完全平方公式 $(a-b)^2 = a^2 - 2ab + b^2$，代入 $a=x, b={k}y$ 得 $x^2 - {2 * k}xy + {k * k}y^2$。中间项 $-2ab$ 来自两个 $-ab$ 相加。",
        explanation_en=f"Using $(a-b)^2=a^2-2ab+b^2$ gives $x^2 - {2 * k}xy + {k * k}y^2$.",
        steps_zh=(
            "套用完全平方差公式 $a^2-2ab+b^2$",
            f"注意 $({k}y)^2 = {k * k}y^2$ 且交叉项为 $-{2 * k}xy$",
            "核对各项符号无误",
        ),
    )


def _jm_u07_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    g = rng.choice([2, 3])
    r = rng.choice([2, 3, 4])
    const = g * r * r
    if unseen:
        # GCF + perfect square factoring: -g*x^2 + 2*g*r*x - g*r^2 = -g*(x - r)^2!
        return kc_spec(
            stem_zh=f"将带有负首项的多项式 $-{g}x^2 + {2 * g * r}x - {const}$ 彻底因式分解，最简结果是：",
            stem_en=f"Factor $-{g}x^2 + {2 * g * r}x - {const}$ completely:",
            correct_zh=f"$-{g}(x - {r})^2$",
            correct_en=f"$-{g}(x - {r})^2$",
            distractors_zh=[
                f"$-{g}(x - {2 * r})^2$",
                f"$-{g}(x + {r})^2$",
                f"${g}(x - {r})^2$",
            ],
            distractors_en=[
                f"$-{g}(x - {2 * r})^2$",
                f"$-{g}(x + {r})^2$",
                f"${g}(x - {r})^2$",
            ],
            misc_codes=("jm_factor_incomplete", "jm_gcf_coeff_omit", "sign_inversion"),
            explanation_zh=f"先提取负公因数 $-{g}$ 得 $-{g}(x^2 - {2 * r}x + {r * r})$，再套用完全平方公式得 $-{g}(x - {r})^2$。",
            explanation_en=f"Factor out $-{g}$ then apply perfect square trinomial: $-{g}(x-{r})^2$.",
            steps_zh=(
                f"先提负公因数 $-{g}$ 并把括号内各项变号",
                "用完全平方公式继续分解",
                f"得 $-{g}(x - {r})^2$",
            ),
        )
    return kc_spec(
        stem_zh=f"将多项式 ${g}x^3 - {const}x$ 在有理数范围内彻底因式分解，最简结果是：",
        stem_en=f"Factor ${g}x^3 - {const}x$ completely over the rationals:",
        correct_zh=f"${g}x(x - {r})(x + {r})$",
        correct_en=f"${g}x(x - {r})(x + {r})$",
        distractors_zh=[
            f"${g}x(x + {r})^2$",
            f"$x(x - {r})(x + {r})$",
            f"${g}x(x - {r})^2$",
        ],
        distractors_en=[
            f"${g}x(x + {r})^2$",
            f"$x(x - {r})(x + {r})$",
            f"${g}x(x - {r})^2$",
        ],
        misc_codes=("jm_factor_incomplete", "jm_gcf_coeff_omit", "jm_factor_diff_sq_sign_err"),
        explanation_zh=f"先提公因式 ${g}x$ 得 ${g}x(x^2 - {r * r})$，再套用平方差公式彻底分解为 ${g}x(x-{r})(x+{r})$。",
        explanation_en=f"Factor out GCF ${g}x$ then apply difference of squares to obtain ${g}x(x-{r})(x+{r})$.",
        steps_zh=(
            f"一提：提取公因式 ${g}x$ 得 ${g}x(x^2-{r * r})$",
            f"二套：平方差分解 $x^2-{r * r}=(x-{r})(x+{r})$",
            "检查所有因式不可再分",
        ),
    )


def _jm_u07_t11_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 4])
    if unseen:
        # Opposite denominator (a - x) sign-flip rational equation with valid non-extraneous solution!
        # (2x)/(x - a) + 1/(a - x) = 3 => (2x - 1)/(x - a) = 3 => 2x - 1 = 3x - 3a => x = 3a - 1 (check 3a - 1 != a since a >= 2)
        sol_u = 3 * a - 1
        return kc_spec(
            stem_zh=f"解分式方程 $\\frac{{2x}}{{x - {a}}} + \\frac{{1}}{{{a} - x}} = 3$ 并检验最简公分母，该方程的解是：",
            stem_en=f"Solve $\\frac{{2x}}{{x - {a}}} + \\frac{{1}}{{{a} - x}} = 3$ and verify the denominator:",
            correct_zh=f"$x = {sol_u}$",
            correct_en=f"$x = {sol_u}$",
            distractors_zh=[f"$x = {3 * a + 1}$", f"$x = {a}$", "无解"],
            distractors_en=[f"$x = {3 * a + 1}$", f"$x = {a}$", "No solution"],
            misc_codes=(
                "jm_rational_eq_extraneous",
                "jm_paren_minus_partial",
                "jm_eq_clear_denom_omit_int",
            ),
            explanation_zh=f"将 $\\frac{{1}}{{{a}-x}}$ 化为 $-\\frac{{1}}{{x-{a}}}$，去分母得 $2x - 1 = 3(x - {a})$，解得 $x = {sol_u}$；检验 $x - {a} = {2 * a - 1} \\ne 0$，有效。",
            explanation_en=f"Rewrite $1/({a}-x) = -1/(x-{a})$ and solve $2x-1 = 3(x-{a}) \\implies x={sol_u}$.",
            steps_zh=(
                f"先将 ${a}-x$ 变号为 $-(x-{a})$",
                "同乘最简公分母得 $2x - 1 = 3(x - a)$",
                f"检验有效根得 $x = {sol_u}$",
            ),
        )
    return kc_spec(
        stem_zh=rf"下列哪一项给出了方程 $\frac{{x}}{{x-{a}}}+1=\frac{{{a}}}{{x-{a}}}$ 的全部实数解？",
        stem_en=rf"Which choice gives all real solutions of $\frac{{x}}{{x-{a}}}+1=\frac{{{a}}}{{x-{a}}}$?",
        correct_zh="无解",
        correct_en="None",
        distractors_zh=[f"$x={a}$", rf"$x=\frac{{{a}}}{{2}}$", "$x=0$"],
        distractors_en=[f"$x={a}$", rf"$x=\frac{{{a}}}{{2}}$", "$x=0$"],
        misc_codes=(
            "jm_rational_eq_extraneous",
            "jm_eq_clear_denom_omit_int",
            "jm_paren_minus_partial",
        ),
        explanation_zh=f"去分母两边同乘 $x-{a}$ 得 $x + (x - {a}) = {a}$，解得 $x={a}$；代入最简公分母 $x-{a}=0$，故 $x={a}$ 是增根，原分式方程无解。",
        explanation_en=f"Clearing denominators gives $x={a}$, which zeros out $x-{a}$, so the equation has no solution.",
        steps_zh=(
            f"两边同乘最简公分母 $x-{a}$（$1$ 也要乘）",
            f"解整式方程得 $x={a}$",
            "代入最简公分母为 $0$，舍去增根得无解",
        ),
    )


def _jm_u08_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a, b = rng.choice([(1, 4), (2, 5), (0, 3)])
    ans = b - a
    if unseen:
        # Both signs negative (x < a): sqrt((x-a)^2) + sqrt((x-b)^2) = (a-x)+(b-x) = a + b - 2x!
        return kc_spec(
            stem_zh=f"已知实数 $x < {a}$，化简 $\\sqrt{{(x - {a})^2}} + \\sqrt{{(x - {b})^2}}$ 的结果是：",
            stem_en=f"Given $x < {a}$, simplify $\\sqrt{{(x - {a})^2}} + \\sqrt{{(x - {b})^2}}$:",
            correct_zh=f"${a + b} - 2x$",
            correct_en=f"${a + b} - 2x$",
            distractors_zh=[f"$2x - {a + b}$", f"${b - a}$", f"${a - b}$"],
            distractors_en=[f"$2x - {a + b}$", f"${b - a}$", f"${a - b}$"],
            misc_codes=("jm_sqrt_drop_abs", "jm_abs_neg_sign_drop", "jm_paren_minus_partial"),
            explanation_zh=f"当 $x < {a} < {b}$ 时，$x - {a} < 0$ 且 $x - {b} < 0$，两项去绝对值均取相反数：$( {a} - x ) + ( {b} - x ) = {a + b} - 2x$。",
            explanation_en=f"Both $x-{a} < 0$ and $x-{b} < 0$, so $({a}-x)+({b}-x) = {a + b}-2x$.",
            steps_zh=(
                "两项均化为 $|x-a|+|x-b|$",
                f"由 $x<{a}$ 判两项均负，全部取相反数",
                f"合并得 ${a + b}-2x$",
            ),
        )
    return kc_spec(
        stem_zh=f"已知实数 $x$ 满足 ${a} < x < {b}$，化简 $\\sqrt{{(x - {a})^2}} + |x - {b}|$ 的结果是：",
        stem_en=f"Given ${a} < x < {b}$, simplify $\\sqrt{{(x - {a})^2}} + |x - {b}|$:",
        correct_zh=f"${ans}$",
        correct_en=f"${ans}$",
        distractors_zh=[
            f"$2x - {a + b}$",
            f"$-{ans}$",
            f"$2x + {ans}$",
        ],
        distractors_en=[
            f"$2x - {a + b}$",
            f"$-{ans}$",
            f"$2x + {ans}$",
        ],
        misc_codes=("jm_sqrt_drop_abs", "jm_abs_neg_sign_drop", "jm_paren_minus_partial"),
        explanation_zh=f"先化为绝对值 $|x-{a}| + |x-{b}|$；因为 ${a} < x < {b}$，故 $x-{a}>0, x-{b}<0$，原式 $= (x-{a}) + ({b}-x) = {ans}$。",
        explanation_en=f"Since $\\sqrt{{(x-{a})^2}} = |x-{a}| = x-{a}$ and $|x-{b}| = {b}-x$, the sum is ${ans}$.",
        steps_zh=(
            "先把 $\\sqrt{A^2}$ 写成 $|A|$",
            f"由 ${a} < x < {b}$ 定号得 $(x-{a})+({b}-x)$",
            f"消去 $x$ 得常数 ${ans}$",
        ),
    )


def _jm_u08_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a, b = rng.choice([(3, 4), (6, 8), (5, 12)])
    c = int((a * a + b * b) ** 0.5)
    diff_sq = b * b - a * a
    if unseen:
        return kc_spec(
            stem_zh=f"某三角形的三边长分别为 ${a}, {b}, {c}$（已知 ${a}^2 + {b}^2 = {c}^2$），则该三角形的形状及最长边上的高分别是：",
            stem_en=f"A triangle has sides ${a}, {b}, {c}$. Identify its triangle type and the altitude to its longest side:",
            correct_zh=f"直角三角形；斜边高为 ${fmt_frac(Fraction(a * b, c))}$",
            correct_en=f"Right triangle; altitude ${fmt_frac(Fraction(a * b, c))}$",
            distractors_zh=[
                f"锐角三角形；最长边上的高为 ${fmt_frac(Fraction(a * b, c))}$",
                f"直角三角形；斜边高为 ${fmt_frac(Fraction(a + b, 2))}$",
                f"直角三角形；斜边高为 ${c}$",
            ],
            distractors_en=[
                f"Acute triangle; altitude ${fmt_frac(Fraction(a * b, c))}$",
                f"Right triangle; altitude ${fmt_frac(Fraction(a + b, 2))}$",
                f"Right triangle; altitude ${c}$",
            ],
            misc_codes=(
                "jm_pythagoras_hyp_swap",
                "jm_radical_not_simplest",
                "jm_geom_angle_cong_err",
            ),
            explanation_zh=f"由勾股定理逆定理 ${a}^2+{b}^2={c}^2$ 判为直角三角形，再用等面积法 $\\frac{{1}}{{2}}{a}\\cdot {b} = \\frac{{1}}{{2}}{c}\\cdot h$ 得 $h = \\frac{{{a * b}}}{{{c}}} = {fmt_frac(Fraction(a * b, c))}$。",
            explanation_en=f"Converse of Pythagoras proves right triangle; equal area gives $h = {a}\\cdot {b}/{c} = {fmt_frac(Fraction(a * b, c))}$.",
            steps_zh=(
                f"验算 ${a}^2+{b}^2={c}^2$ 用勾股定理逆定理定直角",
                "列面积等式 $ab = ch$",
                f"解得斜边高 ${fmt_frac(Fraction(a * b, c))}$",
            ),
        )
    return kc_spec(
        stem_zh=f"已知一个直角三角形的两边长分别为 ${a}$ 和 ${b}$（未指明哪条是斜边），则第三边的长为：",
        stem_en=f"Two sides of a right triangle have lengths ${a}$ and ${b}$ (hypotenuse unspecified). Find all possible third side lengths:",
        correct_zh=f"${c}$ 或 $\\sqrt{{{diff_sq}}}$",
        correct_en=f"${c}$ or $\\sqrt{{{diff_sq}}}$",
        distractors_zh=[
            f"仅 ${c}$",
            f"仅 $\\sqrt{{{diff_sq}}}$",
            f"${a + b}$ 或 ${b - a}$",
        ],
        distractors_en=[
            f"Only ${c}$",
            f"Only $\\sqrt{{{diff_sq}}}$",
            f"${a + b}$ or ${b - a}$",
        ],
        misc_codes=("jm_pythagoras_hyp_swap", "jm_radical_not_simplest", "jm_tri_side_ineq_eq_ok"),
        explanation_zh=f"未指明斜边须分类讨论：①若 ${a},{b}$ 均为直角边，斜边为 $\\sqrt{{{a}^2+{b}^2}}={c}$；②若 ${b}$ 为斜边，另一直角边为 $\\sqrt{{{b}^2-{a}^2}}=\\sqrt{{{diff_sq}}}$。",
        explanation_en=f"Case 1: {b} is a leg -> hypotenuse {c}. Case 2: {b} is hypotenuse -> leg $\\sqrt{{{diff_sq}}}$.",
        steps_zh=(
            f"分两类讨论：${b}$ 作直角边 vs ${b}$ 作斜边",
            "分别用勾股定理求和与求差开平方",
            f"得到两解 ${c}$ 或 $\\sqrt{{{diff_sq}}}$",
        ),
    )


def _jm_u09_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    if unseen:
        return kc_spec(
            stem_zh=rf"四边形 $ABCD$ 的对角线 $AC,BD$ 交于 $O$，且 $AO=OC={2 * k}$，$BO={k + 1}$，$DO=x+1$。若要使 $ABCD$ 为平行四边形，求 $x$。",
            stem_en=rf"Diagonals $AC,BD$ of quadrilateral $ABCD$ meet at $O$ with $AO=OC={2 * k}$, $BO={k + 1}$ and $DO=x+1$. What value of $x$ makes it a parallelogram?",
            correct_zh=f"$x={k}$",
            correct_en=f"$x={k}$",
            distractors_zh=[f"$x={k + 1}$", f"$x={2 * k}$", f"$x={2 * k + 1}$"],
            distractors_en=[f"$x={k + 1}$", f"$x={2 * k}$", f"$x={2 * k + 1}$"],
            misc_codes=(
                "jm_parallelogram_ssa_trap",
                "jm_cong_vertex_order_swap",
                "jm_transposition_no_flip",
            ),
            explanation_zh=rf"平行四边形的对角线互相平分，反过来也成立。已知 $AO=OC$，只需 $DO=BO$，即 $x+1={k + 1}$，得 $x={k}$。",
            explanation_en=rf"A quadrilateral is a parallelogram exactly when its diagonals bisect each other. Thus $x+1={k + 1}$ and $x={k}$.",
            steps_zh=(
                "确认点 $O$ 已经平分 $AC$。",
                "要使 $O$ 也平分 $BD$，须有 $BO=DO$。",
                rf"解 $x+1={k + 1}$ 得 $x={k}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"在凸四边形 $ABCD$ 中，$AB\parallel CD$，$AB={k + 4}$。补充下列哪一个条件，一定能判定 $ABCD$ 是平行四边形？",
        stem_en=rf"In a convex quadrilateral $ABCD$, $AB\parallel CD$ and $AB={k + 4}$. Which additional condition guarantees a parallelogram?",
        correct_zh=f"$CD={k + 4}$",
        correct_en=f"$CD={k + 4}$",
        distractors_zh=["$AD=BC$", "$AC=BD$", r"$\angle A=\angle B$"],
        distractors_en=["$AD=BC$", "$AC=BD$", r"$\angle A=\angle B$"],
        misc_codes=(
            "jm_parallelogram_ssa_trap",
            "jm_cong_vertex_order_swap",
            "jm_parallel_prop_vs_judge",
        ),
        explanation_zh=rf"若 $CD={k + 4}$，就有一组对边平行且相等，可判定为平行四边形。取上、下底不等的等腰梯形，以 $AB,CD$ 为两底，其两腰相等、对角线相等、同底两角相等，仍不是平行四边形。",
        explanation_en="One pair of opposite sides both parallel and equal suffices. An isosceles trapezoid with unequal bases $AB,CD$ satisfies all three other conditions.",
        steps_zh=(
            "已有 $AB$ 与 $CD$ 平行。",
            "需要确认同一组对边相等。",
            rf"由 $AB={k + 4}$ 知可补 $CD={k + 4}$。",
        ),
    )


def _jm_u09_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([1, 2, 3])
        return _math_choices(
            stem_zh=rf"正方形 $ABCD$ 的边长为 ${4 * k}$。点 $E,F$ 分别在线段 $BC,CD$ 的内部，$BE={3 * k}$，且 $AE\perp BF$。利用全等求 $BF$ 的长。",
            stem_en=rf"Square $ABCD$ has side ${4 * k}$. Points $E,F$ lie inside segments $BC,CD$ respectively. Given $BE={3 * k}$ and $AE\perp BF$, find $BF$.",
            choices=(f"{5 * k}", f"{4 * k}", f"{3 * k}", f"{7 * k}"),
            misc_codes=(
                "jm_square_cond_missing",
                "jm_cong_vertex_order_swap",
                "jm_pythagoras_hyp_swap",
            ),
            explanation_zh=rf"由 $AB\perp BC$ 及 $AE\perp BF$，可知锐角 $\angle BAE=\angle CBF$。又 $AB=BC$ 且 $\angle ABE=\angle BCF=90^\circ$，由角边角得 $\triangle ABE\cong\triangle BCF$。所以 $BF=AE=\sqrt{{{4 * k}^2+{3 * k}^2}}={5 * k}$。",
            explanation_en=rf"Both acute angles $\angle BAE$ and $\angle CBF$ are equal since their sides are respectively perpendicular. ASA gives $\triangle ABE\cong\triangle BCF$. Thus $BF=AE={5 * k}$.",
            steps_zh=(
                r"$\angle BAE$ 与 $\angle CBF$ 都是 $\angle AEB$ 的余角。",
                r"利用 $AB=BC$ 和两个直角证明 $\triangle ABE\cong\triangle BCF$。",
                rf"由勾股定理求得 $AE={5 * k}$，故 $BF={5 * k}$。",
            ),
        )
    side = rng.choice([4, 6, 8])
    area_sub = (side * side) // 4
    return kc_spec(
        stem_zh=f"在边长为 ${side}$ 的正方形 $ABCD$ 中，对角线交于点 $O$，将直角三角板顶点放在 $O$ 处旋转，两直角边分别交 $BC, CD$ 于 $E, F$，两交点均不是正方形的顶点。关于四边形 $OECF$ 的面积及矩形升级为正方形所需条件，正确的是：",
        stem_en=f"In square $ABCD$ (side ${side}$) with center $O$, a right angle at $O$ cuts $BC, CD$ at interior points $E, F$. Find area $OECF$ and what upgrades a rectangle to a square:",
        correct_zh=f"面积为 ${area_sub}$，矩形补“邻边相等或对角线垂直”",
        correct_en=f"Area ${area_sub}$, rectangle adds equal adjacent sides or perpendicular diagonals",
        distractors_zh=[
            f"面积为 ${area_sub}$，矩形只要对角线相等即为正方形",
            f"面积为 ${area_sub * 2}$，矩形只要对边平行即为正方形",
            f"面积为 ${side}$，矩形只要四个角为直角即为正方形",
        ],
        distractors_en=[
            f"Area ${area_sub}$, rectangle with equal diagonals is a square",
            f"Area ${area_sub * 2}$, rectangle with parallel opposite sides is a square",
            f"Area ${side}$, rectangle with four right angles is a square",
        ],
        misc_codes=(
            "jm_square_cond_missing",
            "jm_cong_vertex_order_swap",
            "jm_geom_angle_cong_err",
        ),
        explanation_zh=f"由 $\\angle EOB = \\angle FOC$、$OB=OC$、$\\angle OBE=\\angle OCF=45^\\circ$ 得 $\\triangle OBE \\cong \\triangle OCF$，故 $S_{{OECF}} = S_{{\\triangle OBC}} = \\frac{{1}}{{4}}\\times {side}^2 = {area_sub}$；矩形升级为正方形需补菱形条件（邻边相等或对角线互相垂直）。",
        explanation_en=f"$\\triangle OBE \\cong \\triangle OCF$ gives area $OECF = \\frac{{1}}{{4}}\\cdot {side}^2 = {area_sub}$; a rectangle needs a rhombus property to become a square.",
        steps_zh=(
            "证 $\\triangle OBE \\cong \\triangle OCF$ 将四边形面积转化为 $\\triangle OBC$",
            f"计算 $S_{{OECF}} = \\frac{{1}}{{4}}\\times {side}^2 = {area_sub}$",
            "确认矩形需补充“邻边相等或对角线互相垂直”",
        ),
    )


def _jm_u10_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        b_abs, area_u, k_abs = rng.choice([(4, 8, 1), (6, 9, 2), (6, 6, 3)])
        x_int_abs = (2 * area_u) // b_abs
        return kc_spec(
            stem_zh=f"已知一次函数 $y = kx + {b_abs}$（$k \\ne 0$）的图像与两坐标轴围成的三角形面积为 ${area_u}$，则 $k$ 的所有可能值为：",
            stem_en=f"The line $y = kx + {b_abs}$ ($k \\ne 0$) forms a triangle of area ${area_u}$ with the coordinate axes. Find all possible values of $k$:",
            correct_zh=f"$k = \\pm {k_abs}$",
            correct_en=f"$k = \\pm {k_abs}$",
            distractors_zh=[
                f"仅 $k = {k_abs}$",
                f"仅 $k = -{k_abs}$",
                f"$k = \\pm {2 * k_abs}$",
            ],
            distractors_en=[
                f"Only $k = {k_abs}$",
                f"Only $k = -{k_abs}$",
                f"$k = \\pm {2 * k_abs}$",
            ],
            misc_codes=("jm_coord_axis_dist_swap", "jm_linear_slope_int_swap", "sign_inversion"),
            explanation_zh=f"图像过 $(0,{b_abs})$ 且与 $x$ 轴交于 $(-\\frac{{{b_abs}}}{{k}}, 0)$，由 $\\frac{{1}}{{2}} \\cdot {b_abs} \\cdot \\left|\\frac{{{b_abs}}}{{k}}\\right| = {area_u}$ 得 $\\left|\\frac{{{b_abs}}}{{k}}\\right| = {x_int_abs}$，故 $k = {k_abs}$ 或 $k = -{k_abs}$。",
            explanation_en=f"From $\\frac{{1}}{{2}} \\cdot {b_abs} \\cdot |x_0| = {area_u}$, $|x_0| = {x_int_abs}$, giving both $k = {k_abs}$ and $k = -{k_abs}$.",
            steps_zh=(
                f"列面积方程 $\\frac{{1}}{{2}} \\cdot {b_abs} \\cdot |x_0| = {area_u}$",
                f"求得与 $x$ 轴交点横坐标 $x_0 = \\pm {x_int_abs}$",
                f"回代得斜率两解 $k = \\pm {k_abs}$",
            ),
        )
    m, b = rng.choice([(2, -4), (-3, 6), (2, 6)])
    x_int = -b // m
    area = abs(x_int * b) // 2
    return kc_spec(
        stem_zh=f"已知一次函数 $y = {m}x {b:+d}$，则它与两坐标轴围成的三角形面积为：",
        stem_en=f"Find the area of the triangle formed by $y = {m}x {b:+d}$ and the coordinate axes:",
        correct_zh=f"${area}$",
        correct_en=f"${area}$",
        distractors_zh=[
            f"${area * 2}$",
            f"${abs(m) + abs(b)}$",
            f"${-area}$",
        ],
        distractors_en=[
            f"${area * 2}$",
            f"${abs(m) + abs(b)}$",
            f"${-area}$",
        ],
        misc_codes=("jm_linear_slope_int_swap", "jm_coord_axis_dist_swap", "sign_inversion"),
        explanation_zh=f"令 $x=0$ 得 $y={b}$；令 $y=0$ 得 $x={x_int}$。三角形面积 $= \\frac{{1}}{{2}}|{x_int}|\\cdot|{b}| = {area}$。",
        explanation_en=f"Intercepts are ({x_int}, 0) and (0, {b}), so area is $\\frac{{1}}{{2}}|{x_int}\\cdot {b}| = {area}$.",
        steps_zh=(
            f"分别令 $x=0, y=0$ 求两轴交点 $(0,{b})$ 与 $({x_int},0)$",
            "对截距取绝对值作直角边长",
            f"面积 $S = \\frac{{1}}{{2}}\\times|{x_int}|\\times|{b}| = {area}$",
        ),
    )


def _jm_u10_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        nums_u, mean_u, x_u, med_u, wrong_mid = rng.choice(
            [
                ([9, 2, 7, 2], 5, 5, 5, 7),
                ([10, 3, 8, 3], 6, 6, 6, 8),
            ]
        )
        return kc_spec(
            stem_zh=f"已知五个数 ${nums_u[0]}, {nums_u[1]}, {nums_u[2]}, {nums_u[3]}, x$ 的平均数为 ${mean_u}$，则这组数据的中位数和众数分别是：",
            stem_en=f"Five numbers ${nums_u[0]}, {nums_u[1]}, {nums_u[2]}, {nums_u[3]}, x$ have mean ${mean_u}$. Find the median and mode:",
            correct_zh=f"中位数 ${med_u}$，众数 ${nums_u[1]}$",
            correct_en=f"Median ${med_u}$, mode ${nums_u[1]}$",
            distractors_zh=[
                f"中位数 ${wrong_mid}$，众数 ${nums_u[1]}$",
                f"中位数 ${nums_u[1]}$，众数 ${med_u}$",
                f"中位数 ${mean_u + 1}$，众数 ${nums_u[0]}$",
            ],
            distractors_en=[
                f"Median ${wrong_mid}$, mode ${nums_u[1]}$",
                f"Median ${nums_u[1]}$, mode ${med_u}$",
                f"Median ${mean_u + 1}$, mode ${nums_u[0]}$",
            ],
            misc_codes=(
                "jm_stat_median_unsorted",
                "jm_weighted_mean_denom_err",
                "jm_neg_num_order",
            ),
            explanation_zh=f"先由总和 $5 \\times {mean_u} = {5 * mean_u}$ 解得 $x = {x_u}$，再从小到大排序得 $[{nums_u[1]}, {nums_u[1]}, {med_u}, {wrong_mid}, {nums_u[0]}]$，中位数为第 3 个数 ${med_u}$，众数为 ${nums_u[1]}$。",
            explanation_en=f"Sum is $5 \\times {mean_u} = {5 * mean_u}$, so $x={x_u}$. Sorting gives median ${med_u}$ and mode ${nums_u[1]}$.",
            steps_zh=(
                f"先用平均数反求未知数 $x = 5 \\times {mean_u} - {sum(nums_u)} = {x_u}$",
                "将 5 个数从小到大排序后再找第 3 个数",
                f"确认中位数 ${med_u}$ 与众数 ${nums_u[1]}$",
            ),
        )
    nums = rng.choice([[7, 2, 9, 4, 2, 10], [8, 3, 5, 11, 3, 6]])
    s_nums = sorted(nums)
    # 6 items: median = (s_nums[2] + s_nums[3]) / 2; mode is repeated value (2 or 3)
    med_num = s_nums[2] + s_nums[3]
    med_str = f"{med_num // 2}" if med_num % 2 == 0 else f"{med_num / 2}"
    mode_val = 2 if 2 in nums else 3
    unsorted_mid = (nums[2] + nums[3]) / 2
    unsorted_str = (
        f"{int(unsorted_mid)}" if unsorted_mid == int(unsorted_mid) else f"{unsorted_mid}"
    )
    return kc_spec(
        stem_zh=f"一组数据按采集先后记为 ${', '.join(map(str, nums))}$，则这组数据的中位数和众数分别是：",
        stem_en=f"For the data {', '.join(map(str, nums))}, find the median and mode:",
        correct_zh=f"中位数 ${med_str}$，众数 ${mode_val}$",
        correct_en=f"Median ${med_str}$, mode ${mode_val}$",
        distractors_zh=[
            f"中位数 ${unsorted_str}$，众数 ${mode_val}$",
            f"中位数 ${mode_val}$，众数 ${med_str}$",
            f"中位数 ${s_nums[2]}$，众数 ${mode_val}$",
        ],
        distractors_en=[
            f"Median ${unsorted_str}$, mode ${mode_val}$",
            f"Median ${mode_val}$, mode ${med_str}$",
            f"Median ${s_nums[2]}$, mode ${mode_val}$",
        ],
        misc_codes=("jm_stat_median_unsorted", "jm_weighted_mean_denom_err", "jm_neg_num_order"),
        explanation_zh=f"按从小到大的顺序排列，得到 ${s_nums}$。第 3、4 个数的平均数是 ${med_str}$，这就是中位数。出现次数最多的是 ${mode_val}$，即众数。",
        explanation_en=f"Sort first: {s_nums}. Median of 6 values is average of 3rd and 4th (${med_str}$); mode is {mode_val}.",
        steps_zh=(
            "先将全部数据从小到大排序",
            "偶数个数据取中间两项平均数得中位数",
            f"找出出现频次最高的众数 ${mode_val}$",
        ),
    )


def _jm_u11_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        p_u = rng.choice([2, 4])
        c_u = rng.choice([1, 3])
        # 2x^2 - 2*p_u*x - c_u = 0 => x^2 - p_u*x = c_u/2 => (x - p_u/2)^2 = c_u/2 + (p_u/2)^2
        half_u = p_u // 2
        rhs_frac = Fraction(c_u, 2) + Fraction(half_u * half_u, 1)
        wrong_nodiv = c_u + half_u * half_u
        return kc_spec(
            stem_zh=f"用配方法解二次项系数不为 $1$ 的方程 $2x^2 - {2 * p_u}x - {c_u} = 0$，配方后方程可化为：",
            stem_en=f"Complete the square on $2x^2 - {2 * p_u}x - {c_u} = 0$:",
            correct_zh=f"$(x - {half_u})^2 = {fmt_frac(rhs_frac)}$",
            correct_en=f"$(x - {half_u})^2 = {fmt_frac(rhs_frac)}$",
            distractors_zh=[
                f"$(x - {half_u})^2 = {wrong_nodiv}$",
                f"$(x - {half_u})^2 = {fmt_frac(Fraction(c_u, 2))}$",
                f"$(x + {half_u})^2 = {fmt_frac(rhs_frac)}$",
            ],
            distractors_en=[
                f"$(x - {half_u})^2 = {wrong_nodiv}$",
                f"$(x - {half_u})^2 = {fmt_frac(Fraction(c_u, 2))}$",
                f"$(x + {half_u})^2 = {fmt_frac(rhs_frac)}$",
            ],
            misc_codes=(
                "jm_quad_complete_sq_rhs_omit",
                "formula_misapplied",
                "jm_transposition_no_flip",
            ),
            explanation_zh=f"两边同除以 $2$，使二次项系数为 $1$，得到 $x^2 - {p_u}x = \\frac{{{c_u}}}{{2}}$，再加 $({half_u})^2$ 得 $(x - {half_u})^2 = {fmt_frac(rhs_frac)}$。等式右边的常数项也要除以 $2$。",
            explanation_en=f"Divide by $2$ first ($x^2 - {p_u}x = {c_u}/2$), then add $({half_u})^2$ to both sides.",
            steps_zh=(
                "先两边同除二次项系数 $2$（含常数项）",
                f"移项后两边同加 $({half_u})^2$",
                f"化为 $(x - {half_u})^2 = {fmt_frac(rhs_frac)}$",
            ),
        )
    p = rng.choice([4, 6, 8])
    c = rng.choice([1, 3, 5])
    half = p // 2
    rhs = c + half * half
    return kc_spec(
        stem_zh=f"用配方法解一元二次方程 $x^2 - {p}x - {c} = 0$，配方后方程可化为：",
        stem_en=f"Rewrite $x^2 - {p}x - {c} = 0$ by completing the square:",
        correct_zh=f"$(x - {half})^2 = {rhs}$",
        correct_en=f"$(x - {half})^2 = {rhs}$",
        distractors_zh=[
            f"$(x - {half})^2 = {c}$",
            f"$(x - {p})^2 = {c + p * p}$",
            f"$(x + {half})^2 = {rhs}$",
        ],
        distractors_en=[
            f"$(x - {half})^2 = {c}$",
            f"$(x - {p})^2 = {c + p * p}$",
            f"$(x + {half})^2 = {rhs}$",
        ],
        misc_codes=(
            "jm_quad_complete_sq_rhs_omit",
            "formula_misapplied",
            "jm_transposition_no_flip",
        ),
        explanation_zh=f"移项得 $x^2 - {p}x = {c}$，两边同时加上一次项系数一半的平方 $({half})^2 = {half * half}$，得 $(x - {half})^2 = {rhs}$。",
        explanation_en=f"Move {c} to RHS and add ({half})^2 = {half * half} to both sides: $(x - {half})^2 = {rhs}$.",
        steps_zh=(
            f"移常数项得 $x^2 - {p}x = {c}$",
            f"两边同加 $({half})^2 = {half * half}$",
            f"写成 $(x - {half})^2 = {rhs}$",
        ),
    )


def _jm_u11_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a_u, b_u, d_u = rng.choice([(2, -4, 3), (3, -6, 4)])
        # a_u*x^2 + b_u*x = d_u => c = -d_u => delta = b^2 + 4*a*d > 0
        delta_u = b_u * b_u + 4 * a_u * d_u
        wrong_nod_flip = b_u * b_u - 4 * a_u * d_u
        return kc_spec(
            stem_zh=rf"方程 ${a_u}x^2{b_u:+d}x={d_u}$ 化为一般式后，判别式 $\Delta$ 与不同实根的个数依次是多少？",
            stem_en=f"Write ${a_u}x^2{b_u:+d}x={d_u}$ in standard form. Give the discriminant and the number of distinct real roots, in that order.",
            correct_zh=f"$({delta_u},2)$",
            correct_en=f"$({delta_u},2)$",
            distractors_zh=[
                f"$({wrong_nod_flip},0)$",
                f"$({delta_u},1)$",
                f"$({b_u * b_u + 2 * a_u * d_u},2)$",
            ],
            distractors_en=[
                f"$({wrong_nod_flip},0)$",
                f"$({delta_u},1)$",
                f"$({b_u * b_u + 2 * a_u * d_u},2)$",
            ],
            misc_codes=(
                "jm_transposition_no_flip",
                "jm_quad_inter_x_delta_mix",
                "jm_quad_delta_coeff_sign",
            ),
            explanation_zh=f"先移项化为一般式 ${a_u}x^2 {b_u:+d}x - {d_u} = 0$，得 $c = -{d_u}$，所以 $\\Delta = ({b_u})^2 - 4\\times {a_u}\\times(-{d_u}) = {delta_u} > 0$，有两个不相等的实数根。",
            explanation_en=f"Standard form has $c = -{d_u}$, so $\\Delta = ({b_u})^2 - 4({a_u})(-{d_u}) = {delta_u} > 0$ (2 distinct real roots).",
            steps_zh=(
                f"移项化一般式得常数项 $c = -{d_u}$",
                f"代公式 $\\Delta = b^2 - 4ac = {delta_u} > 0$",
                "判定有两个不相等的实数根",
            ),
        )
    a = rng.choice([2, 3])
    b = rng.choice([-5, -3])
    c = rng.choice([1, -2])
    delta = b * b - 4 * a * c
    wrong_no_flip = b * b + 4 * a * c
    return kc_spec(
        stem_zh=rf"对于一元二次方程 ${a}x^2 {b:+d}x {c:+d}=0$，用求根公式求实根前，先计算判别式 $\Delta=b^2-4ac$ 与 $2a$。两者分别是多少？",
        stem_en=rf"For ${a}x^2 {b:+d}x {c:+d}=0$, compute $\Delta=b^2-4ac$ and $2a$ before deciding whether real roots exist.",
        correct_zh=f"$\\Delta = {delta}$，公式中的 $2a={2 * a}$",
        correct_en=f"$\\Delta = {delta}$, $2a={2 * a}$",
        distractors_zh=[
            f"$\\Delta = {wrong_no_flip}$，公式中的 $2a={2 * a}$",
            f"$\\Delta = {delta}$，公式中的 $2a={a}$",
            f"$\\Delta = {b * b - 2 * a * c}$，公式中的 $2a={2 * a}$",
        ],
        distractors_en=[
            f"$\\Delta = {wrong_no_flip}$, $2a={2 * a}$",
            f"$\\Delta = {delta}$, $2a={a}$",
            f"$\\Delta = {b * b - 2 * a * c}$, $2a={2 * a}$",
        ],
        misc_codes=("jm_quad_delta_coeff_sign", "sign_inversion", "jm_quad_leading_zero"),
        explanation_zh=rf"识别 $a={a}, b={b}, c={c}$，得 $\Delta=({b})^2-4\times{a}\times({c})={delta}$，$2a={2 * a}$。"
        + (
            "判别式小于零，方程没有实根。"
            if delta < 0
            else "判别式大于零，可用求根公式求两个不同实根。"
        ),
        explanation_en=rf"With $a={a}, b={b}, c={c}$ the discriminant is ${delta}$ and $2a={2 * a}$. "
        + ("No real roots exist." if delta < 0 else "There are two distinct real roots."),
        steps_zh=(
            f"读出 $a={a},b={b},c={c}$。",
            rf"代入 $\Delta=b^2-4ac={delta}$。",
            f"算得 $2a={2 * a}$。判别式非负时才能在实数范围内开方。",
        ),
    )


def _jm_u11_t03_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    b = rng.choice([2, 4, 6])
    half_sq = (b // 2) ** 2
    if unseen:
        # (m - 1)x^2 - b x + 1 = 0 is a quadratic equation with real roots (Delta >= 0 AND m != 1)!
        bound_u = half_sq + 1
        return kc_spec(
            stem_zh=f"若关于 $x$ 的一元二次方程 $(m - 1)x^2 - {b}x + 1 = 0$ 有实数根，则实数 $m$ 的取值范围是：",
            stem_en=f"Find $m$ such that the quadratic equation $(m - 1)x^2 - {b}x + 1 = 0$ has real roots:",
            correct_zh=f"$m \\le {bound_u}$ 且 $m \\ne 1$",
            correct_en=f"$m \\le {bound_u}$ and $m \\ne 1$",
            distractors_zh=[
                f"$m \\le {bound_u}$",
                f"$m < {bound_u}$ 且 $m \\ne 1$",
                f"$m \\ge {bound_u}$",
            ],
            distractors_en=[
                f"$m \\le {bound_u}$",
                f"$m < {bound_u}$ and $m \\ne 1$",
                f"$m \\ge {bound_u}$",
            ],
            misc_codes=(
                "jm_quad_leading_zero",
                "jm_quad_delta_coeff_sign",
                "jm_ineq_endpt_open_closed",
            ),
            explanation_zh=f"题干限定“一元二次方程”，故 $m - 1 \\ne 0$ 即 $m \\ne 1$；又“有实数根”含两个相等实根情形，故 $\\Delta = {b}^2 - 4(m - 1) \\ge 0 \\Rightarrow m \\le {bound_u}$。",
            explanation_en=f"Quadratic requires $m \\ne 1$, and real roots require $\\Delta \\ge 0 \\implies m \\le {bound_u}$.",
            steps_zh=(
                "先扣首项系数条件 $m - 1 \\ne 0$ 得 $m \\ne 1$",
                f"再由 $\\Delta = {b}^2 - 4(m - 1) \\ge 0$ 得 $m \\le {bound_u}$",
                f"联立得 $m \\le {bound_u}$ 且 $m \\ne 1$",
            ),
        )
    return kc_spec(
        stem_zh=f"若关于 $x$ 的一元二次方程 $kx^2 + {b}x + 1 = 0$ 有两个不相等的实数根，则实数 $k$ 的取值范围是：",
        stem_en=f"Find the range of $k$ so that $kx^2 + {b}x + 1 = 0$ is a quadratic equation with two distinct real roots:",
        correct_zh=f"$k < {half_sq}$ 且 $k \\ne 0$",
        correct_en=f"$k < {half_sq}$ and $k \\ne 0$",
        distractors_zh=[
            f"$k < {half_sq}$",
            f"$k \\le {half_sq}$ 且 $k \\ne 0$",
            f"$k > {half_sq}$",
        ],
        distractors_en=[
            f"$k < {half_sq}$",
            f"$k \\le {half_sq}$ and $k \\ne 0$",
            f"$k > {half_sq}$",
        ],
        misc_codes=(
            "jm_quad_leading_zero",
            "jm_quad_delta_coeff_sign",
            "jm_ineq_endpt_open_closed",
        ),
        explanation_zh=f"既为“一元二次方程”且有两个不等实根，须同时满足二次项系数 $k \\ne 0$ 与 $\\Delta = {b}^2 - 4k > 0 \\Rightarrow k < {half_sq}$。",
        explanation_en=f"Requires $k \\ne 0$ for quadratic degree and $\\Delta = {b}^2 - 4k > 0 \\implies k < {half_sq}$.",
        steps_zh=(
            "先写前提条件：二次项系数 $k \\ne 0$",
            f"再列 $\\Delta = {b}^2 - 4k > 0$ 得 $k < {half_sq}$",
            f"联立得 $k < {half_sq}$ 且 $k \\ne 0$",
        ),
    )


def _jm_u11_t03_s4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    b = rng.choice([2, 4])
    bound = (b // 2) ** 2
    if unseen:
        # ax^2 + bx + 1 = 0 has EXACTLY ONE real root (either linear a=0 OR double root a=bound)!
        return kc_spec(
            stem_zh=f"若关于 $x$ 的方程 $ax^2 + {b}x + 1 = 0$（未限定为一元二次方程）有且仅有一个实数根，则实数 $a$ 的值是：",
            stem_en=f"If $ax^2 + {b}x + 1 = 0$ (degree unspecified) has exactly one real root, find all possible values of $a$:",
            correct_zh=f"$a = 0$ 或 $a = {bound}$",
            correct_en=f"$a = 0$ or $a = {bound}$",
            distractors_zh=[
                f"仅 $a = {bound}$",
                "仅 $a = 0$",
                f"$a \\le {bound}$",
            ],
            distractors_en=[
                f"Only $a = {bound}$",
                "Only $a = 0$",
                f"$a \\le {bound}$",
            ],
            misc_codes=(
                "jm_quad_leading_zero",
                "jm_quad_delta_coeff_sign",
                "jm_ineq_endpt_open_closed",
            ),
            explanation_zh=f"①当 $a = 0$ 时为一元一次方程 ${b}x + 1 = 0$，恰有唯一实根；②当 $a \\ne 0$ 时须 $\\Delta = {b}^2 - 4a = 0 \\Rightarrow a = {bound}$，有两个相等实根（仍是一个值）。两者均符合。",
            explanation_en=f"Case 1: $a=0$ gives a linear equation with 1 root. Case 2: $a \\ne 0$ and $\\Delta = {b}^2 - 4a = 0 \\implies a = {bound}$.",
            steps_zh=(
                "分 $a=0$（一次方程）与 $a\\ne 0$（二次方程）两类",
                f"一次方程必有唯一实根 $x = -1/{b}$",
                f"二次方程令 $\\Delta = 0$ 得 $a = {bound}$",
            ),
        )
    return kc_spec(
        stem_zh=f"若关于 $x$ 的方程 $(m - 1)x^2 + {b}x + 1 = 0$ 至少有一个实数根（未限定为二次方程），则实数 $m$ 的取值范围是：",
        stem_en=f"If $(m - 1)x^2 + {b}x + 1 = 0$ has at least one real root (equation degree unspecified), find the range of $m$:",
        correct_zh=f"$m \\le {bound + 1}$",
        correct_en=f"$m \\le {bound + 1}$",
        distractors_zh=[
            f"$m \\le {bound + 1}$ 且 $m \\ne 1$",
            f"$m < {bound + 1}$ 且 $m \\ne 1$",
            f"$m \\ge {bound + 1}$",
        ],
        distractors_en=[
            f"$m \\le {bound + 1}$ and $m \\ne 1$",
            f"$m < {bound + 1}$ and $m \\ne 1$",
            f"$m \\ge {bound + 1}$",
        ],
        misc_codes=(
            "jm_quad_leading_zero",
            "jm_quad_delta_coeff_sign",
            "jm_ineq_endpt_open_closed",
        ),
        explanation_zh=f"题目只说“方程”而非“一元二次方程”：①当 $m-1=0$ 即 $m=1$ 时退化为一次方程 ${b}x+1=0$，有 1 实根；②当 $m\\ne 1$ 且 $\\Delta={b}^2-4(m-1)\\ge 0$ 时 $m\\le {bound + 1}$ 且 $m\\ne 1$。两者取并集得 $m \\le {bound + 1}$。",
        explanation_en=f"Union of linear case ($m=1$) and quadratic case ($m \\ne 1, m \\le {bound + 1}$) gives $m \\le {bound + 1}$.",
        steps_zh=(
            "先讨论二次项系数为 0（$m=1$）的一次方程退化情况",
            f"再讨论 $m \\ne 1$ 且 $\\Delta \\ge 0$ 得 $m \\le {bound + 1}$",
            "两分支取并集，注意含端点及 $m=1$",
        ),
    )


def _jm_u11_t04_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        k_u, m_u = rng.choice([(4, 3), (5, 2), (6, 4)])
        # (x - k_u)^2 = m_u*(k_u - x) => (x - k_u)(x - k_u + m_u) = 0 => x1 = k_u, x2 = k_u - m_u
        r2_u = k_u - m_u
        return kc_spec(
            stem_zh=f"解方程 $(x - {k_u})^2 = {m_u}({k_u} - x)$ 时，先统一括号符号再提公因式，方程的全部根是：",
            stem_en=f"Solve $(x - {k_u})^2 = {m_u}({k_u} - x)$ by aligning signs and factoring (no variable division):",
            correct_zh=f"$x_1 = {k_u},\\ x_2 = {r2_u}$",
            correct_en=f"$x_1 = {k_u}, x_2 = {r2_u}$",
            distractors_zh=[
                f"仅 $x = {r2_u}$",
                f"$x_1 = {k_u},\\ x_2 = {k_u + m_u}$",
                f"仅 $x = {k_u}$",
            ],
            distractors_en=[
                f"Only $x = {r2_u}$",
                f"$x_1 = {k_u}, x_2 = {k_u + m_u}$",
                f"Only $x = {k_u}$",
            ],
            misc_codes=(
                "jm_quad_cancel_var_root_loss",
                "jm_factor_incomplete",
                "jm_transposition_no_flip",
            ),
            explanation_zh=f"将右边 ${m_u}({k_u}-x)$ 改写为 $-{m_u}(x-{k_u})$ 并移到左边得 $(x-{k_u})(x-{k_u}+{m_u}) = 0$，解得 $x_1 = {k_u}, x_2 = {r2_u}$。若直接约去 $(x-{k_u})$，就会漏掉根 $x={k_u}$。",
            explanation_en=f"Rewrite RHS as $-{m_u}(x-{k_u})$, move to LHS, and factor $(x-{k_u})(x-{r2_u}) = 0$.",
            steps_zh=(
                f"先将 ${k_u}-x$ 变号为 $-(x-{k_u})$",
                f"移项提公因式 $(x-{k_u})(x-{r2_u})=0$",
                f"解得 $x_1={k_u}, x_2={r2_u}$",
            ),
        )
    k, m = rng.choice([(3, 2), (4, 3), (5, 2)])
    return kc_spec(
        stem_zh=f"把方程 $x(x - {k}) = {m}(x - {k})$ 的各项移到左边，再提取公因式。这个方程的全部根是什么？",
        stem_en=f"Find all roots of $x(x - {k}) = {m}(x - {k})$ by moving all terms to one side and factoring.",
        correct_zh=f"$x_1 = {k},\\ x_2 = {m}$",
        correct_en=f"$x_1 = {k}, x_2 = {m}$",
        distractors_zh=[
            f"仅 $x = {m}$",
            f"仅 $x = {k}$",
            f"$x_1 = -{k},\\ x_2 = {m}$",
        ],
        distractors_en=[
            f"Only $x = {m}$",
            f"Only $x = {k}$",
            f"$x_1 = -{k}, x_2 = {m}$",
        ],
        misc_codes=(
            "jm_quad_cancel_var_root_loss",
            "jm_factor_incomplete",
            "jm_transposition_no_flip",
        ),
        explanation_zh=f"移项得 $(x - {k})(x - {m}) = 0$，由 $AB=0 \\Leftrightarrow A=0$ 或 $B=0$ 得 $x_1={k}, x_2={m}$；若同除 $(x-{k})$ 会丢失根 $x={k}$。",
        explanation_en=f"Move all terms to LHS: $(x-{k})(x-{m})=0$, giving both $x={k}$ and $x={m}$.",
        steps_zh=(
            f"因式 $x-{k}$ 可能为零，先保留这个因式",
            f"移项提公因式 $(x-{k})(x-{m})=0$",
            f"解得 $x_1={k}, x_2={m}$",
        ),
    )


def _jm_u11_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    s, p = rng.choice([(5, 2), (6, 4), (7, 3)])
    if unseen:
        # 1/x1 + 1/x2 = (x1 + x2)/(x1 * x2) = s/p
        ans_frac = fmt_frac(Fraction(s, p))
        neg_frac = fmt_frac(Fraction(-s, p))
        inv_frac = fmt_frac(Fraction(p, s))
        rec_s = fmt_frac(Fraction(1, s))
        return kc_spec(
            stem_zh=f"已知 $x_1, x_2$ 是方程 $x^2 - {s}x + {p} = 0$ 的两实根，利用韦达定理求倒数和 $\\frac{{1}}{{x_1}} + \\frac{{1}}{{x_2}}$ 的值为：",
            stem_en=f"If $x_1, x_2$ are roots of $x^2 - {s}x + {p} = 0$, find $\\frac{{1}}{{x_1}} + \\frac{{1}}{{x_2}}$ using Vieta's formulas:",
            correct_zh=f"${ans_frac}$",
            correct_en=f"${ans_frac}$",
            distractors_zh=[
                f"${neg_frac}$",
                f"${inv_frac}$",
                f"${rec_s}$",
            ],
            distractors_en=[
                f"${neg_frac}$",
                f"${inv_frac}$",
                f"${rec_s}$",
            ],
            misc_codes=("jm_vieta_sign_error", "formula_misapplied", "jm_fraction_add_denom"),
            explanation_zh=f"由韦达定理得 $x_1 + x_2 = {s}, x_1 x_2 = {p}$，两根的乘积非零，通分得 $\\frac{{x_1+x_2}}{{x_1 x_2}} = {ans_frac}$。",
            explanation_en=f"Vieta gives $x_1+x_2={s}, x_1x_2={p}$, so $\\frac{{1}}{{x_1}}+\\frac{{1}}{{x_2}} = \\frac{{x_1+x_2}}{{x_1 x_2}} = {ans_frac}$.",
            steps_zh=(
                f"写出韦达定理 $x_1+x_2={s}, x_1x_2={p}$",
                "通分变形 $\\frac{1}{x_1}+\\frac{1}{x_2}=\\frac{x_1+x_2}{x_1 x_2}$",
                f"代入得 ${ans_frac}$",
            ),
        )
    # x^2 - s*x + p = 0 -> x1 + x2 = s, x1*x2 = p -> x1^2 + x2^2 = s^2 - 2p
    ans = s * s - 2 * p
    return kc_spec(
        stem_zh=f"已知 $x_1, x_2$ 是方程 $x^2 - {s}x + {p} = 0$ 的两实根，利用根与系数的关系求平方和 $x_1^2 + x_2^2$ 的值为：",
        stem_en=f"If $x_1, x_2$ are roots of $x^2 - {s}x + {p} = 0$, use Vieta's formulas to find $x_1^2 + x_2^2$:",
        correct_zh=f"${ans}$",
        correct_en=f"${ans}$",
        distractors_zh=[
            f"${s * s + 2 * p}$",
            f"${s * s - p}$",
            f"${s * s}$",
        ],
        distractors_en=[
            f"${s * s + 2 * p}$",
            f"${s * s - p}$",
            f"${s * s}$",
        ],
        misc_codes=("jm_vieta_sign_error", "formula_misapplied", "jm_fraction_add_denom"),
        explanation_zh=f"检验 $\\Delta={s}^2-4\\times{p}>0$，由韦达定理 $x_1+x_2={s}, x_1x_2={p}$，故 $x_1^2+x_2^2=(x_1+x_2)^2-2x_1x_2={s}^2-2\\times{p}={ans}$。",
        explanation_en=f"By Vieta, $x_1+x_2={s}$ and $x_1x_2={p}$, so $x_1^2+x_2^2 = {s}^2 - 2({p}) = {ans}$.",
        steps_zh=(
            f"先验 $\\Delta > 0$ 并写 $x_1+x_2={s}, x_1x_2={p}$",
            "恒等变形 $(x_1+x_2)^2 - 2x_1x_2$",
            f"代入得 ${ans}$",
        ),
    )


def _jm_u11_t06_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Rectangular garden width w with border x on both sides => w - 2x > 0 => discard larger root r2!
        length, w_u, r1_u, r2_u = rng.choice([(10, 6, 1, 7), (8, 8, 2, 6)])
        inner = (length - 2 * r1_u) * (w_u - 2 * r1_u)
        half_w = w_u // 2
        return kc_spec(
            stem_zh=rf"一块矩形地长 ${length}$ 米、宽 ${w_u}$ 米，在内部沿四边修等宽小路，余下面积为 ${inner}$ 平方米。设路宽为 $x$ 米，面积方程的两个正根为 ${r1_u}$ 和 ${r2_u}$。路宽是多少？",
            stem_en=rf"A rectangular plot is ${length}$ m by ${w_u}$ m. A path of uniform width $x$ runs inside all four sides, leaving ${inner}$ square meters. The resulting roots are ${r1_u}$ and ${r2_u}$. Find the width.",
            correct_zh=f"$x = {r1_u}\\text{{ m}}$",
            correct_en=f"$x = {r1_u}\\text{{ m}}$",
            distractors_zh=[
                f"$x = {r2_u}\\text{{ m}}$",
                f"$x = {r1_u}$ 或 $x = {r2_u}$ 均可",
                f"$x = {half_w}\\text{{ m}}$",
            ],
            distractors_en=[
                f"$x = {r2_u}\\text{{ m}}$",
                f"Both $x={r1_u}$ and $x={r2_u}$",
                f"$x = {half_w}\\text{{ m}}$",
            ],
            misc_codes=(
                "jm_quad_model_domain_ignore",
                "jm_word_rate_work_unit",
                "jm_ineq_endpt_open_closed",
            ),
            explanation_zh=f"由几何实际意义 ${w_u} - 2x > 0 \\Rightarrow x < {half_w}$，虽 $x_2 = {r2_u} > 0$ 但使花坛宽度为负，必须舍去，只留 $x = {r1_u}\\text{{ m}}$。",
            explanation_en=f"Geometric domain ${w_u} - 2x > 0$ requires $x < {half_w}$, so $x_2 = {r2_u}$ is rejected even though it is positive.",
            steps_zh=(
                f"根据花坛剩余宽 ${w_u} - 2x > 0$ 列出实际定义域 $0 < x < {half_w}$",
                f"检验 $x_2 = {r2_u} > {half_w}$ 不合题意应舍去",
                f"取有效根 $x = {r1_u}\\text{{ m}}$",
            ),
        )
    # (20 - x)(5 + x) = 100 + 15x - x². Both price cuts yield the requested profit.
    r1, r2 = rng.choice([(5, 10), (4, 11)])
    return kc_spec(
        stem_zh=rf"一种商品每件降价 $x$ 元后，每件利润为 $(20-x)$ 元，每天能售出 $(5+x)$ 件。若每天利润为 ${100 + r1 * r2}$ 元，且店主希望尽快减少库存，应选哪种降价方案？",
        stem_en=rf"After a price cut of $x$ yuan the profit per item is $20-x$ yuan, and $5+x$ items sell daily. Which price cut achieves a daily profit of ${100 + r1 * r2}$ yuan and clears inventory faster?",
        correct_zh=f"$x = {r2}$ 元",
        correct_en=f"$x = {r2}$",
        distractors_zh=[
            f"$x = {r1}$ 元",
            f"$x = {r1}$ 或 $x = {r2}$ 元均可",
            f"$x = {r1 + r2}$ 元",
        ],
        distractors_en=[
            f"$x = {r1}$",
            f"Either $x={r1}$ or $x={r2}$",
            f"$x = {r1 + r2}$",
        ],
        misc_codes=(
            "jm_quad_model_domain_ignore",
            "jm_word_rate_work_unit",
            "jm_ineq_endpt_open_closed",
        ),
        explanation_zh=rf"由 $(20-x)(5+x)={100 + r1 * r2}$ 得 $(x-{r1})(x-{r2})=0$。两解均使单件利润为正。降价 ${r2}$ 元时每天售出 ${5 + r2}$ 件，比降价 ${r1}$ 元时多 ${r2 - r1}$ 件。",
        explanation_en=rf"The profit equation $(20-x)(5+x)={100 + r1 * r2}$ has roots ${r1}$ and ${r2}$. Daily sales of ${5 + r2}$ exceed ${5 + r1}$, so choose $x={r2}$.",
        steps_zh=(
            rf"列式 $(20-x)(5+x)={100 + r1 * r2}$。",
            rf"移项整理得 $(x-{r1})(x-{r2})=0$。",
            rf"代入销量 $5+x$ 比较，选 $x={r2}$。",
        ),
    )


def _jm_u11_t08_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Inverse translation: start from y = 3(x - h0)^2 + k0, shift left d1 and down d2
        h0, d1, k0, d2 = rng.choice([(2, 5, 4, 6), (1, 4, 3, 5), (3, 5, 2, 7)])
        h_new = h0 - d1  # negative
        k_new = k0 - d2  # negative
        return kc_spec(
            stem_zh=f"将抛物线 $y = 3(x - {h0})^2 + {k0}$ 先向左平移 ${d1}$ 个单位，再向下平移 ${d2}$ 个单位，所得新抛物线的解析式及顶点坐标分别是：",
            stem_en=f"Shift $y = 3(x - {h0})^2 + {k0}$ left by ${d1}$ and down by ${d2}$. Find the new equation and vertex:",
            correct_zh=f"$y = 3(x + {-h_new})^2 {k_new:+d}$，顶点 $({h_new}, {k_new})$",
            correct_en=f"$y = 3(x + {-h_new})^2 {k_new:+d}$, vertex $({h_new}, {k_new})$",
            distractors_zh=[
                f"$y = 3(x - {h0 + d1})^2 {k_new:+d}$，顶点 $({h0 + d1}, {k_new})$",
                f"$y = 3(x - {-h_new})^2 {k0 + d2:+d}$，顶点 $({-h_new}, {k0 + d2})$",
                f"$y = 3(x + {-h_new})^2 {k0 + d2:+d}$，顶点 $({h_new}, {k0 + d2})$",
            ],
            distractors_en=[
                f"$y = 3(x - {h0 + d1})^2 {k_new:+d}$, vertex $({h0 + d1}, {k_new})$",
                f"$y = 3(x - {-h_new})^2 {k0 + d2:+d}$, vertex $({-h_new}, {k0 + d2})$",
                f"$y = 3(x + {-h_new})^2 {k0 + d2:+d}$, vertex $({h_new}, {k0 + d2})$",
            ],
            misc_codes=(
                "jm_quad_vertex_shift_opp",
                "jm_coord_translate_sign_flip",
                "sign_inversion",
            ),
            explanation_zh=f"原顶点为 $({h0}, {k0})$，左移 ${d1}$、下移 ${d2}$ 后新顶点为 $({h0}-{d1}, {k0}-{d2}) = ({h_new}, {k_new})$；按“左加右减、上加下减”得 $y = 3(x + {-h_new})^2 {k_new:+d}$。",
            explanation_en=f"Original vertex $({h0}, {k0})$ moves to $({h_new}, {k_new})$, giving $y = 3(x + {-h_new})^2 {k_new:+d}$.",
            steps_zh=(
                f"先求原顶点坐标 $({h0}, {k0})$",
                f"横坐标减 ${d1}$ 得 ${h_new}$，纵坐标减 ${d2}$ 得 ${k_new}$",
                f"代入顶点式得 $y = 3(x + {-h_new})^2 {k_new:+d}$",
            ),
        )
    h = rng.choice([2, 3, 4])
    k = rng.choice([-5, -3, 4])
    return kc_spec(
        stem_zh=f"抛物线 $y = -2(x + {h})^2 {k:+d}$ 的顶点坐标以及由 $y = -2x^2$ 平移得到它的方式分别是：",
        stem_en=f"Find the vertex of $y = -2(x + {h})^2 {k:+d}$ and the translation from $y = -2x^2$:",
        correct_zh=f"$(-{h}, {k})$；向左平移 ${h}$ 个单位，再{'向上' if k > 0 else '向下'}平移 ${abs(k)}$ 个单位",
        correct_en=f"$(-{h}, {k})$; shift left {h}, {'up' if k > 0 else 'down'} {abs(k)}",
        distractors_zh=[
            f"$({h}, {k})$；向右平移 ${h}$ 个单位，再{'向上' if k > 0 else '向下'}平移 ${abs(k)}$ 个单位",
            f"$(-{h}, {-k})$；向左平移 ${h}$ 个单位，再{'向下' if k > 0 else '向上'}平移 ${abs(k)}$ 个单位",
            f"$({h}, {-k})$；向右平移 ${h}$ 个单位，再{'向下' if k > 0 else '向上'}平移 ${abs(k)}$ 个单位",
        ],
        distractors_en=[
            f"$({h}, {k})$; shift right {h}",
            f"$(-{h}, {-k})$; opposite vertical shift",
            f"$({h}, {-k})$; both flipped",
        ],
        misc_codes=("jm_quad_vertex_shift_opp", "jm_coord_translate_sign_flip", "sign_inversion"),
        explanation_zh=f"将 $x+{h}$ 改写为 $x-(-{h})$，故顶点横坐标为 $-{h}$（左加右减：加 ${h}$ 即左移 ${h}$），纵坐标为 ${k}$。",
        explanation_en=f"In $a(x-h)^2+k$, $h = -{h}$ (left shift {h}) and $k = {k}$.",
        steps_zh=(
            f"改写为 $y=-2(x-(-{h}))^2{k:+d}$",
            "横坐标遵从“左加右减”，纵坐标“上加下减”",
            f"得顶点 $(-{h}, {k})$",
        ),
    )


def _jm_u11_t09_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    h = rng.choice([2, 3])
    c = rng.choice([5, 7, 9])
    if unseen:
        # Negative leading coeff: y = -2x^2 - 4*h*x + c = -2(x + h)^2 + (c + 2*h^2)
        b_u = -4 * h
        k_u = c + 2 * h * h
        wrong_k = c - 2 * h * h
        return kc_spec(
            stem_zh=f"把负首项二次函数 $y = -2x^2 {b_u:+d}x + {c}$ 配方化为顶点式并求顶点坐标，结果正确的是：",
            stem_en=f"Complete the square on $y = -2x^2 {b_u:+d}x + {c}$ to find its vertex form and vertex:",
            correct_zh=f"$y = -2(x + {h})^2 {k_u:+d}$，顶点 $(-{h}, {k_u})$",
            correct_en=f"$y = -2(x + {h})^2 {k_u:+d}$, vertex $(-{h}, {k_u})$",
            distractors_zh=[
                f"$y = -2(x + {h})^2 {wrong_k:+d}$，顶点 $(-{h}, {wrong_k})$",
                f"$y = -2(x - {h})^2 {k_u:+d}$，顶点 $({h}, {k_u})$",
                f"$y = -2(x + {h})^2 {c + h * h:+d}$，顶点 $(-{h}, {c + h * h})$",
            ],
            distractors_en=[
                f"$y = -2(x + {h})^2 {wrong_k:+d}$, vertex $(-{h}, {wrong_k})$",
                f"$y = -2(x - {h})^2 {k_u:+d}$, vertex $({h}, {k_u})$",
                f"$y = -2(x + {h})^2 {c + h * h:+d}$, vertex $(-{h}, {c + h * h})$",
            ],
            misc_codes=(
                "jm_quad_vertex_shift_opp",
                "jm_quad_complete_sq_rhs_omit",
                "sign_inversion",
            ),
            explanation_zh=f"提取 $-2$ 得 $y = -2(x^2 + {2 * h}x) + {c} = -2[(x+{h})^2 - {h * h}] + {c} = -2(x+{h})^2 {k_u:+d}$；注意 $-2 \\times (-{h * h}) = +{2 * h * h}$！",
            explanation_en=f"Factor out $-2$: $-2[(x+{h})^2 - {h * h}] + {c} = -2(x+{h})^2 {k_u:+d}$, vertex $(-{h}, {k_u})$.",
            steps_zh=(
                "提取负公因数 $-2$ 并使括号内 $x$ 项变号",
                f"括号内加减 $({h})^2$，出括号乘以 $-2$ 变为 $+{2 * h * h}$",
                f"得顶点 $(-{h}, {k_u})$",
            ),
        )
    # y = 2x^2 - 4hx + c -> 2(x - h)^2 + (c - 2h^2)
    b = -4 * h
    k = c - 2 * h * h
    return kc_spec(
        stem_zh=f"把二次函数一般式 $y = 2x^2 {b:+d}x + {c}$ 配方化为顶点式并求顶点坐标，结果正确的是：",
        stem_en=f"Complete the square on $y = 2x^2 {b:+d}x + {c}$ to find its vertex form and vertex:",
        correct_zh=f"$y = 2(x - {h})^2 {k:+d}$，顶点 $({h}, {k})$",
        correct_en=f"$y = 2(x - {h})^2 {k:+d}$, vertex $({h}, {k})$",
        distractors_zh=[
            f"$y = 2(x - {h})^2 {c - h * h:+d}$，顶点 $({h}, {c - h * h})$",
            f"$y = 2(x + {h})^2 {k:+d}$，顶点 $(-{h}, {k})$",
            f"$y = 2(x - {2 * h})^2 {c - 8 * h * h:+d}$，顶点 $({2 * h}, {c - 8 * h * h})$",
        ],
        distractors_en=[
            f"$y = 2(x - {h})^2 {c - h * h:+d}$, vertex $({h}, {c - h * h})$",
            f"$y = 2(x + {h})^2 {k:+d}$, vertex $(-{h}, {k})$",
            f"$y = 2(x - {2 * h})^2 {c - 8 * h * h:+d}$, vertex $({2 * h}, {c - 8 * h * h})$",
        ],
        misc_codes=(
            "jm_quad_complete_sq_rhs_omit",
            "jm_quad_vertex_shift_opp",
            "formula_misapplied",
        ),
        explanation_zh=f"提取二次项系数 $2$：$y = 2(x^2 - {2 * h}x) + {c} = 2[(x - {h})^2 - {h * h}] + {c} = 2(x - {h})^2 {k:+d}$，展开括号时常数 ${-h * h}$ 必须乘 $2$。",
        explanation_en=f"Factor 2 from $x$ terms carefully: $y = 2(x - {h})^2 {k:+d}$ with vertex $({h}, {k})$.",
        steps_zh=(
            "提取 $x^2, x$ 项公因数 $2$",
            f"括号内加减 $({h})^2$，出括号乘以 $2$",
            f"得顶点 $({h}, {k})$",
        ),
    )


def _jm_u11_t09_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    x_sym = rng.choice([1, 2])
    if unseen:
        return kc_spec(
            stem_zh=f"已知抛物线 $y = ax^2 + bx + c$（$a \\ne 0$）开口向上，对称轴为直线 $x = -{x_sym}$，与 $y$ 轴交于负半轴且与 $x$ 轴有两个不同交点。下列组合符号结论中一定正确的是：",
            stem_en=f"A parabola $y=ax^2+bx+c$ opens upward, has axis $x=-{x_sym}$, negative y-intercept, and 2 x-intercepts. Which holds?",
            correct_zh="$a > 0,\\ b > 0,\\ c < 0,\\ b^2 - 4ac > 0$",
            correct_en="$a > 0, b > 0, c < 0, b^2 - 4ac > 0$",
            distractors_zh=[
                "$a > 0,\\ b < 0,\\ c < 0,\\ b^2 - 4ac > 0$",
                "$a > 0,\\ b > 0,\\ c > 0,\\ b^2 - 4ac > 0$",
                "$a < 0,\\ b < 0,\\ c < 0,\\ b^2 - 4ac < 0$",
            ],
            distractors_en=[
                "$a > 0, b < 0, c < 0, b^2 - 4ac > 0$",
                "$a > 0, b > 0, c > 0, b^2 - 4ac > 0$",
                "$a < 0, b < 0, c < 0, b^2 - 4ac < 0$",
            ],
            misc_codes=(
                "jm_quad_abc_graph_sign_err",
                "jm_quad_vertex_shift_opp",
                "jm_quad_delta_coeff_sign",
            ),
            explanation_zh=f"开口向上得 $a>0$；对称轴 $x = -\\frac{{b}}{{2a}} = -{x_sym} < 0$（左同右异：轴在 $y$ 轴左侧故 $a, b$ 同号）得 $b>0$；交负半轴得 $c<0$；两交点得 $\\Delta>0$。",
            explanation_en="Upward => a>0; left axis => b>0 (same sign as a); negative y-intercept => c<0; 2 roots => delta>0.",
            steps_zh=(
                "由开口向上定 $a>0$，由 $y$ 轴负半轴交点定 $c<0$",
                "由“左同右异”知轴在左则 $a,b$ 同号，故 $b>0$",
                "由 $x$ 轴两交点定 $b^2-4ac>0$",
            ),
        )
    return kc_spec(
        stem_zh=f"已知抛物线 $y = ax^2 + bx + c$（$a \\ne 0$）开口向下，对称轴为直线 $x = {x_sym}$，与 $y$ 轴交于正半轴且与 $x$ 轴有两个不同交点。下列组合符号结论中一定正确的是：",
        stem_en=f"A parabola $y=ax^2+bx+c$ opens downward, has axis $x={x_sym}$, positive y-intercept, and 2 x-intercepts. Which holds?",
        correct_zh="$a < 0,\\ b > 0,\\ c > 0,\\ b^2 - 4ac > 0$",
        correct_en="$a < 0, b > 0, c > 0, b^2 - 4ac > 0$",
        distractors_zh=[
            "$a < 0,\\ b < 0,\\ c > 0,\\ b^2 - 4ac > 0$",
            "$a > 0,\\ b < 0,\\ c > 0,\\ b^2 - 4ac > 0$",
            "$a < 0,\\ b > 0,\\ c < 0,\\ b^2 - 4ac < 0$",
        ],
        distractors_en=[
            "$a < 0, b < 0, c > 0, b^2 - 4ac > 0$",
            "$a > 0, b < 0, c > 0, b^2 - 4ac > 0$",
            "$a < 0, b > 0, c < 0, b^2 - 4ac < 0$",
        ],
        misc_codes=(
            "jm_quad_abc_graph_sign_err",
            "jm_quad_vertex_shift_opp",
            "jm_quad_delta_coeff_sign",
        ),
        explanation_zh=f"开口向下得 $a<0$；对称轴 $x=-\\frac{{b}}{{2a}}={x_sym}>0$（左同右异：轴在 $y$ 轴右侧故 $a,b$ 异号）得 $b>0$；交正半轴得 $c>0$；两交点得 $\\Delta>0$。",
        explanation_en="Downward => a<0; right axis => b>0 (opposite to a); positive y-intercept => c>0; 2 roots => delta>0.",
        steps_zh=(
            "由开口定 $a<0$，由 $y$ 轴交点定 $c>0$",
            "由“左同右异”知轴在右则 $a,b$ 异号，故 $b>0$",
            "由 $x$ 轴两交点定 $b^2-4ac>0$",
        ),
    )


def _jm_u11_t10_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Given vertex (h, k) and y-intercept (0, y0), solve for exact equation!
        h_u, k_u, y0_u, a_u = rng.choice([(2, -3, 5, 2), (1, 4, 1, -3), (2, 1, -7, -2)])
        return kc_spec(
            stem_zh=f"已知抛物线的顶点坐标为 $({h_u}, {k_u})$，且图像经过点 $(0, {y0_u})$。利用顶点式求得该抛物线的解析式为：",
            stem_en=f"A parabola has vertex $({h_u}, {k_u})$ and passes through $(0, {y0_u})$. Find its equation:",
            correct_zh=f"$y = {a_u}(x - {h_u})^2 {k_u:+d}$",
            correct_en=f"$y = {a_u}(x - {h_u})^2 {k_u:+d}$",
            distractors_zh=[
                f"$y = {a_u}(x + {h_u})^2 {k_u:+d}$",
                f"$y = (x - {h_u})^2 {k_u:+d}$",
                f"$y = {-a_u}(x - {h_u})^2 {k_u:+d}$",
            ],
            distractors_en=[
                f"$y = {a_u}(x + {h_u})^2 {k_u:+d}$",
                f"$y = (x - {h_u})^2 {k_u:+d}$",
                f"$y = {-a_u}(x - {h_u})^2 {k_u:+d}$",
            ],
            misc_codes=("jm_quad_vertex_shift_opp", "jm_quad_leading_zero", "sign_inversion"),
            explanation_zh=f"已知顶点优先设顶点式 $y = a(x - {h_u})^2 {k_u:+d}$，代入 $(0, {y0_u})$ 得 ${y0_u} = a \\cdot {h_u * h_u} {k_u:+d}$，解得 $a = {a_u}$。",
            explanation_en=f"Set vertex form $y = a(x - {h_u})^2 {k_u:+d}$ and plug in $(0, {y0_u})$ to get $a = {a_u}$.",
            steps_zh=(
                f"设顶点式 $y = a(x - {h_u})^2 {k_u:+d}$",
                f"代入 $(0, {y0_u})$ 解出 $a = {a_u}$",
                f"写出解析式 $y = {a_u}(x - {h_u})^2 {k_u:+d}$",
            ),
        )
    r1, r2 = rng.choice([(-1, 3), (-2, 4), (1, 5)])
    y0 = rng.choice([3, 4, -6])
    a = Fraction(y0, r1 * r2)
    left, right = f"(x{-r1:+d})", f"(x{-r2:+d})"
    return _math_choices(
        stem_zh=rf"抛物线与 $x$ 轴交于 $({r1},0)$ 和 $({r2},0)$，且经过点 $(0,{y0})$。用交点式求抛物线的解析式。",
        stem_en=rf"A parabola passes through $({r1},0)$, $({r2},0)$ and $(0,{y0})$. Find its equation in factored form.",
        choices=(
            rf"y={fmt_frac(a)}{left}{right}",
            rf"y={fmt_frac(-a)}{left}{right}",
            rf"y={fmt_frac(a)}(x{r1:+d}){right}",
            rf"y={y0}{left}{right}",
        ),
        misc_codes=("sign_inversion", "jm_quad_vertex_shift_opp", "jm_quad_leading_zero"),
        explanation_zh=rf"由两个交点设 $y=a{left}{right}$。代入 $(0,{y0})$ 得 ${y0}={r1 * r2}a$，所以 $a={fmt_frac(a)}$。",
        explanation_en=rf"The roots give $y=a{left}{right}$. At $x=0$ we have ${y0}={r1 * r2}a$, so $a={fmt_frac(a)}$.",
        steps_zh=(
            "利用两个零点写出交点式。",
            rf"代入纵截距得 ${r1 * r2}a={y0}$。",
            rf"解得 $a={fmt_frac(a)}$，代回交点式。",
        ),
    )


def _jm_u11_t11_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Downward parabola y = -(x - h)^2 + 5 on [m, n] with m < h < n and h closer to m => minimum at right endpoint n!
        m_u, h_u, n_u = rng.choice([(1, 2, 5), (0, 1, 4)])
        return kc_spec(
            stem_zh=f"对于开口向下的二次函数 $y = -(x - {h_u})^2 + 5$ 在闭区间 $[{m_u}, {n_u}]$ 上的最值，该函数的最小值在何处取得？",
            stem_en=f"For the downward parabola $y = -(x - {h_u})^2 + 5$ on $[{m_u}, {n_u}]$, where is the minimum achieved?",
            correct_zh=f"右端点 $x = {n_u}$ 处",
            correct_en=f"Right endpoint $x = {n_u}$",
            distractors_zh=[
                f"顶点 $x = {h_u}$ 处",
                f"左端点 $x = {m_u}$ 处",
                f"区间中点 $x = {(m_u + n_u) / 2}$ 处",
            ],
            distractors_en=[
                f"Vertex $x = {h_u}$",
                f"Left endpoint $x = {m_u}$ (closer)",
                f"Midpoint $x = {(m_u + n_u) / 2}$",
            ],
            misc_codes=(
                "jm_quad_interval_vertex",
                "jm_quad_vertex_shift_opp",
                "jm_ineq_endpt_open_closed",
            ),
            explanation_zh=f"抛物线开口向下，离对称轴 $x={h_u}$ 越远函数值越小；$|{n_u}-{h_u}| = {n_u - h_u} > |{m_u}-{h_u}| = {h_u - m_u}$，故最小值在右端点 $x = {n_u}$ 处取得。",
            explanation_en=f"Opening downward means values decrease away from $x={h_u}$; $x={n_u}$ is farther than $x={m_u}$, giving the minimum.",
            steps_zh=(
                f"确认开口向下，顶点 $x={h_u}$ 为最大值点",
                f"比较两端点到对称轴距离：$|{n_u}-{h_u}| > |{m_u}-{h_u}|$",
                f"选出最小值在右端点 $x={n_u}$ 处取得",
            ),
        )
    m, n = rng.choice([(1, 4), (2, 5)])
    return kc_spec(
        stem_zh=f"对于开口向上的二次函数 $y = (x - h)^2 + 1$ 在闭区间 $[{m}, {n}]$ 上的最值讨论，若对称轴 $x = h$ 满足 $h < {m}$（对称轴在区间左侧），则最小值在何处取得？",
        stem_en=f"For $y = (x - h)^2 + 1$ on $[{m}, {n}]$ with axis $h < {m}$ (left of interval), where is the minimum achieved?",
        correct_zh=f"左端点 $x = {m}$ 处",
        correct_en=f"At the left endpoint $x = {m}$",
        distractors_zh=[
            "顶点 $x = h$ 处",
            f"右端点 $x = {n}$ 处",
            f"区间中点 $x = {(m + n) / 2}$ 处",
        ],
        distractors_en=[
            "At the vertex $x = h$",
            f"At the right endpoint $x = {n}$",
            f"At the midpoint $x = {(m + n) / 2}$",
        ],
        misc_codes=(
            "jm_quad_interval_vertex",
            "jm_quad_vertex_shift_opp",
            "jm_ineq_endpt_open_closed",
        ),
        explanation_zh=f"开口向上且对称轴 $x=h < {m}$，函数在 $[{m}, {n}]$ 上单调递增，顶点不在区间内，故最小值在左端点 $x={m}$ 处取得。",
        explanation_en=f"Since $h < {m}$ and parabola opens up, it increases on $[{m}, {n}]$, attaining its minimum at $x={m}$.",
        steps_zh=(
            f"比较对称轴 $x=h$ 与区间 $[{m},{n}]$ 的左右关系",
            "轴在区间左侧且开口向上，区间内单调递增",
            f"最小值在左端点 $x={m}$ 取得",
        ),
    )


def _jm_u11_t11_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Downward parabola y = -(x - h)^2 + 4 on [left, right] with h < left (vertex outside interval!)
        h_u, left_u, right_u = rng.choice([(1, 2, 4), (1, 3, 5)])
        max_u = -((left_u - h_u) ** 2) + 4
        min_u = -((right_u - h_u) ** 2) + 4
        diff_u = max_u - min_u
        return kc_spec(
            stem_zh=f"求二次函数 $y = -(x - {h_u})^2 + 4$ 在闭区间 $[{left_u}, {right_u}]$（顶点不在区间内）上的最大值、最小值以及最值差：",
            stem_en=f"Find max, min, and max-min difference of $y = -(x - {h_u})^2 + 4$ on $[{left_u}, {right_u}]$:",
            correct_zh=f"最大值 ${max_u}$，最小值 ${min_u}$，差 ${diff_u}$",
            correct_en=f"max {max_u}, min {min_u}, diff {diff_u}",
            distractors_zh=[
                f"最大值 $4$，最小值 ${min_u}$，差 ${4 - min_u}$",
                f"最大值 ${min_u}$，最小值 ${max_u}$，差 ${-diff_u}$",
                f"最大值 $4$，最小值 ${max_u}$，差 ${4 - max_u}$",
            ],
            distractors_en=[
                f"max 4, min {min_u}, diff {4 - min_u}",
                f"max {min_u}, min {max_u}, diff {-diff_u}",
                f"max 4, min {max_u}, diff {4 - max_u}",
            ],
            misc_codes=("jm_quad_interval_vertex", "jm_quad_vertex_shift_opp", "sign_inversion"),
            explanation_zh=f"顶点 $x={h_u} < {left_u}$ 不在区间 $[{left_u}, {right_u}]$ 内，开口向下且在对称轴右侧，故在 $[{left_u}, {right_u}]$ 上单调递减，不能直接取顶点值 $4$！最大值 $y({left_u})={max_u}$，最小值 $y({right_u})={min_u}$，差为 ${diff_u}$。",
            explanation_en=f"Vertex $x={h_u}$ is outside $[{left_u},{right_u}]$; decreasing on interval gives max {max_u}, min {min_u}, diff {diff_u}.",
            steps_zh=(
                f"先检验顶点 $x={h_u}$ 是否落在 $[{left_u}, {right_u}]$ 内（不在）",
                f"由开口向下且轴在左知区间单调递减，端点求最值 ${max_u}, {min_u}$",
                f"求最值差 ${max_u} - ({min_u}) = {diff_u}$",
            ),
        )
    # y = (x - 2)^2 - 1 on [0, 5] -> min = -1 at x=2, max = 8 at x=5 -> diff = 9
    h, left, right = rng.choice([(2, 0, 5), (1, 0, 4)])
    min_y = -1
    max_y = (right - h) ** 2 - 1
    return kc_spec(
        stem_zh=f"求二次函数 $y = (x - {h})^2 - 1$ 在闭区间 $[{left}, {right}]$ 上的最大值、最小值以及最值差（最大值减最小值）：",
        stem_en=f"Find the maximum, minimum, and max-min difference of $y = (x - {h})^2 - 1$ on $[{left}, {right}]$:",
        correct_zh=f"最大值 ${max_y}$，最小值 ${min_y}$，差 ${max_y - min_y}$",
        correct_en=f"max {max_y}, min {min_y}, diff {max_y - min_y}",
        distractors_zh=[
            f"最大值 ${(left - h) ** 2 - 1}$，最小值 ${min_y}$，差 ${(left - h) ** 2}$",
            f"最大值 ${max_y}$，最小值 ${(left - h) ** 2 - 1}$，差 ${max_y - ((left - h) ** 2 - 1)}$",
            f"最大值 ${max_y}$，最小值 ${-min_y}$，差 ${max_y + min_y}$",
        ],
        distractors_en=[
            f"max {(left - h) ** 2 - 1}, min {min_y}, diff {(left - h) ** 2}",
            f"max {max_y}, min {(left - h) ** 2 - 1}, diff {max_y - ((left - h) ** 2 - 1)}",
            f"max {max_y}, min {-min_y}, diff {max_y + min_y}",
        ],
        misc_codes=("jm_quad_interval_vertex", "jm_quad_interval_vertex", "sign_inversion"),
        explanation_zh=f"顶点 $x={h} \\in [{left}, {right}]$，开口向上故最小值为顶点纵坐标 ${min_y}$；比较两端点 $y({left})={(left - h) ** 2 - 1}$ 与 $y({right})={max_y}$，得最大值为 ${max_y}$，最值差为 ${max_y - min_y}$。",
        explanation_en=f"Vertex $x={h}$ is inside $[{left},{right}]$, giving min {min_y}; max at $x={right}$ is {max_y}; difference is {max_y - min_y}.",
        steps_zh=(
            f"确认顶点 $x={h}$ 落在 $[{left},{right}]$ 内得最小值 ${min_y}$",
            f"比较离对称轴最远的端点 $x={right}$ 得最大值 ${max_y}$",
            f"计算最值差 ${max_y} - ({min_y}) = {max_y - min_y}$",
        ),
    )


def _jm_u11_t12_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r1, r2 = rng.choice([(-1, 3), (-2, 4), (1, 5)])
    if unseen:
        return kc_spec(
            stem_zh=f"已知开口向上的抛物线 $y_1 = ax^2 + bx + c$（$a > 0$）与直线 $y_2 = kx + d$ 相交于横坐标为 ${r1}$ 和 ${r2}$ 的两点，则不等式 $y_1 \\ge y_2$（含等于）的解集为：",
            stem_en=f"An upward parabola $y_1$ ($a>0$) meets line $y_2$ at $x={r1}$ and $x={r2}$. Solve $y_1 \\ge y_2$:",
            correct_zh=f"$x \\le {r1}$ 或 $x \\ge {r2}$",
            correct_en=f"$x \\le {r1}$ or $x \\ge {r2}$",
            distractors_zh=[
                f"${r1} \\le x \\le {r2}$",
                f"$x < {r1}$ 或 $x > {r2}$",
                f"${r1} < x < {r2}$",
            ],
            distractors_en=[
                f"${r1} \\le x \\le {r2}$",
                f"$x < {r1}$ or $x > {r2}$",
                f"${r1} < x < {r2}$",
            ],
            misc_codes=(
                "jm_quad_inter_x_delta_mix",
                "jm_linear_ineq_graph_region",
                "jm_ineq_endpt_open_closed",
            ),
            explanation_zh=f"开口向上抛物线在两交点外侧高于直线（$y_1 \\ge y_2$），且不等号带等号故取闭端点，解集为 $x \\le {r1}$ 或 $x \\ge {r2}$。",
            explanation_en=f"Since $a>0$, the parabola lies above or on the line outside $[{r1}, {r2}]$, so $x \\le {r1}$ or $x \\ge {r2}$.",
            steps_zh=(
                "先看交点横坐标分割数轴为三段",
                "开口向上时两外侧抛物线在直线上方",
                f"含等号闭合端点得 $x \\le {r1}$ 或 $x \\ge {r2}$",
            ),
        )
    return kc_spec(
        stem_zh=f"已知开口向下的抛物线 $y = ax^2 + bx + c$（$a < 0$）与 $x$ 轴交于 $({r1}, 0)$ 和 $({r2}, 0)$ 两点，利用图像直读不等式 $ax^2 + bx + c > 0$ 的解集为：",
        stem_en=f"A downward parabola ($a<0$) intersects the x-axis at $({r1},0)$ and $({r2},0)$. Read the solution to $ax^2+bx+c > 0$:",
        correct_zh=f"${r1} < x < {r2}$",
        correct_en=f"${r1} < x < {r2}$",
        distractors_zh=[
            f"$x < {r1}$ 或 $x > {r2}$",
            f"${r1} \\le x \\le {r2}$",
            f"$x > {r2}$",
        ],
        distractors_en=[
            f"$x < {r1}$ or $x > {r2}$",
            f"${r1} \\le x \\le {r2}$",
            f"$x > {r2}$",
        ],
        misc_codes=(
            "jm_quad_inter_x_delta_mix",
            "jm_linear_ineq_graph_region",
            "jm_ineq_endpt_open_closed",
        ),
        explanation_zh=f"因为 $a < 0$ 开口向下，图像在 $x$ 轴上方（$y > 0$）的部分夹在两交点之间，且严格大于不含端点，故解集为 ${r1} < x < {r2}$。",
        explanation_en=f"Opening downward places the $y > 0$ arc strictly between the two x-intercepts: ${r1} < x < {r2}$.",
        steps_zh=(
            "注意开口向下（$a<0$），抛物线中段在 $x$ 轴上方",
            "严格大于 $>$ 不包含交点本身",
            f"读出解集 ${r1} < x < {r2}$",
        ),
    )


def _jm_u11_t13_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Three vertical fence sides (middle divider!) + 1 parallel side <= wall_max
        fence_u, wall_u = rng.choice([(18, 9), (24, 12)])
        # 0 < fence_u - 3x <= wall_u => (fence_u - wall_u)/3 <= x < fence_u/3
        x_min_u = (fence_u - wall_u) // 3
        x_max_u = fence_u // 3
        return kc_spec(
            stem_zh=f"用总长 ${fence_u}\\text{{ m}}$ 的篱笆一面靠墙（墙长 ${wall_u}\\text{{ m}}$）围成带一道垂直隔墙的双格矩形花圃（垂直于墙的共有 $3$ 段长均为 $x\\text{{ m}}$），则 $x$ 的取值范围是：",
            stem_en=f"A {fence_u} m fence uses a {wall_u} m wall and includes a divider so 3 segments of length $x$ are perpendicular to the wall. Find the domain of $x$:",
            correct_zh=f"${x_min_u} \\le x < {x_max_u}$",
            correct_en=f"${x_min_u} \\le x < {x_max_u}$",
            distractors_zh=[
                f"$0 < x < {x_max_u}$",
                f"${(fence_u - wall_u) // 2} \\le x < {fence_u // 2}$",
                f"${x_min_u} < x \\le {x_max_u}$",
            ],
            distractors_en=[
                f"$0 < x < {x_max_u}$",
                f"${(fence_u - wall_u) // 2} \\le x < {fence_u // 2}$",
                f"${x_min_u} < x \\le {x_max_u}$",
            ],
            misc_codes=(
                "jm_quad_model_domain_ignore",
                "jm_quad_interval_vertex",
                "jm_word_rate_work_unit",
            ),
            explanation_zh=f"平行于墙的一边长为 ${fence_u} - 3x$，须满足 $0 < {fence_u} - 3x \\le {wall_u}$，即 ${x_min_u} \\le x < {x_max_u}$（端点含左不含右）。",
            explanation_en=f"Parallel edge is ${fence_u} - 3x$, requiring $0 < {fence_u} - 3x \\le {wall_u}$, i.e., ${x_min_u} \\le x < {x_max_u}$.",
            steps_zh=(
                f"计入隔墙共 $3$ 段 $x$，平行边为 ${fence_u} - 3x$",
                f"列双限制 $0 < {fence_u} - 3x \\le {wall_u}$",
                f"解得 ${x_min_u} \\le x < {x_max_u}$",
            ),
        )
    fence = rng.choice([12, 16, 20])

    wall_max = fence - 4
    # fence - 2x > 0 => x < fence/2; and fence - 2x <= wall_max => x >= 2
    x_min = (fence - wall_max) // 2
    x_max = fence // 2
    return kc_spec(
        stem_zh=f"用总长 ${fence}\\text{{ m}}$ 的篱笆一面靠墙（墙长 ${wall_max}\\text{{ m}}$）围成矩形菜园，设垂直于墙的一边长为 $x\\text{{ m}}$，则在二次函数建模前务必列出的 $x$ 定义域是：",
        stem_en=f"A {fence} m fence uses a {wall_max} m wall on one side of a rectangle with width $x$ perpendicular to the wall. Find the domain of $x$:",
        correct_zh=f"${x_min} \\le x < {x_max}$",
        correct_en=f"${x_min} \\le x < {x_max}$",
        distractors_zh=[
            f"$0 < x < {fence}$",
            f"$0 < x < {x_max}$",
            f"$x \\le {x_max}$",
        ],
        distractors_en=[
            f"$0 < x < {fence}$",
            f"$0 < x < {x_max}$",
            f"$x \\le {x_max}$",
        ],
        misc_codes=(
            "jm_quad_model_domain_ignore",
            "jm_quad_interval_vertex",
            "jm_word_rate_work_unit",
        ),
        explanation_zh=f"平行于墙的边长为 ${fence} - 2x$，须同时满足 $> 0$（得 $x < {x_max}$）与 $\\le {wall_max}$（受墙长限制得 $x \\ge {x_min}$），故定义域为 ${x_min} \\le x < {x_max}$。",
        explanation_en=f"Side parallel to the wall is ${fence}-2x$, needing $0 < {fence}-2x \\le {wall_max}$, i.e., ${x_min} \\le x < {x_max}$.",
        steps_zh=(
            f"写出平行墙边长为 ${fence} - 2x$",
            f"列双限制：$0 < {fence}-2x \\le {wall_max}$",
            f"解得定义域 ${x_min} \\le x < {x_max}$",
        ),
    )


def _jm_u11_t13_s4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Parallelogram existence with 3 fixed non-collinear points A, B, C: find count & all 3 positions of D!
        ax, ay, bx, by, cx, cy = rng.choice([(0, 0, 2, 1, 1, 3), (1, 0, 3, 2, 0, 4)])
        d1 = (bx + cx - ax, by + cy - ay)
        d2 = (ax + cx - bx, ay + cy - by)
        d3 = (ax + bx - cx, ay + by - cy)
        return kc_spec(
            stem_zh=f"在平行四边形存在性问题中，已知不共线三点 $A({ax},{ay}), B({bx},{by}), C({cx},{cy})$，在平面内找点 $D$ 使以 $A, B, C, D$ 为顶点的四边形为平行四边形（未指定顶点顺序），满足条件的点 $D$ 共有几个及坐标分别是：",
            stem_en=f"Given non-collinear $A({ax},{ay}), B({bx},{by}), C({cx},{cy})$, how many points $D$ form a parallelogram $ABCD$ (any vertex order) and what are they?",
            correct_zh=f"共 3 个：$({d1[0]},{d1[1]}),\\ ({d2[0]},{d2[1]}),\\ ({d3[0]},{d3[1]})$",
            correct_en=f"3 points: $({d1[0]},{d1[1]}), ({d2[0]},{d2[1]}), ({d3[0]},{d3[1]})$",
            distractors_zh=[
                f"共 1 个：仅 $({d1[0]},{d1[1]})$",
                f"共 2 个：$({d1[0]},{d1[1]})$ 与 $({d2[0]},{d2[1]})$ 两组",
                f"共 3 个：$({d1[0]},{d1[1]}),\\ ({d2[0]},{-d2[1]}),\\ ({d3[0]},{d3[1]})$",
            ],
            distractors_en=[
                f"1 point: only $({d1[0]},{d1[1]})$",
                f"2 points: $({d1[0]},{d1[1]})$ and $({d2[0]},{d2[1]})$",
                f"3 points: $({d1[0]},{d1[1]}), ({d2[0]},{-d2[1]}), ({d3[0]},{d3[1]})$",
            ],
            misc_codes=(
                "jm_quad_exist_case_miss",
                "jm_coord_dist_midpoint_mix",
                "jm_quad_interval_vertex",
            ),
            explanation_zh="未规定顶点顺序时，分别以 $AB, AC, BC$ 为对角线分三类讨论，利用“对角线中点坐标相等”（即对角线两端点坐标和相等）求得 3 个不同点 $D$。",
            explanation_en="Without fixed vertex order, each of $AB, AC, BC$ can serve as a diagonal, yielding 3 positions via opposite-vertex sum equality.",
            steps_zh=(
                "分 $BC, AC, AB$ 为对角线三类讨论",
                "套用对角线中点相同公式 $P+Q = R+D$",
                f"求得 3 个坐标 $({d1[0]},{d1[1]}), ({d2[0]},{d2[1]}), ({d3[0]},{d3[1]})$",
            ),
        )
    w = rng.choice((4, 6, 8))
    k = rng.choice((1, 2, 3))
    a = k * w**3 // 8
    return _math_choices(
        stem_zh=rf"已知 $A(0,0)$，$B({w},{w})$。点 $P(x,y)$ 在二次函数 $y=x+{k}x({w}-x)$ 的图像上运动，$0<x<{w}$。求 $\triangle PAB$ 的面积最大值。",
        stem_en=rf"Let $A(0,0)$ and $B({w},{w})$. Point $P(x,y)$ moves along $y=x+{k}x({w}-x)$ for $0<x<{w}$. Find the maximum area of $\triangle PAB$.",
        choices=(f"{a}", f"{2 * a}", f"{k * w * w // 4}", f"{3 * a}"),
        explanation_zh=rf"过 $P$ 作竖线交 $AB$ 于 $Q(x,x)$。两小三角形以 $PQ$ 为公共底边，高之和为 ${w}$。故 $S={w // 2}\cdot {k}x({w}-x)$，由 $x({w}-x)={w * w // 4}-(x-{w // 2})^2$，知 $x={w // 2}$ 时取得最大值 ${a}$。",
        explanation_en=rf"The vertical gap from $P$ to $AB$ is ${k}x({w}-x)$. The two triangles with this common base have heights summing to ${w}$. The area is maximized at $x={w // 2}$, giving ${a}$.",
        misc_codes=(
            "jm_quad_exist_case_miss",
            "jm_coord_dist_midpoint_mix",
            "jm_quad_interval_vertex",
        ),
        steps_zh=(
            rf"直线 $AB$ 的方程为 $y=x$，所以 $PQ={k}x({w}-x)$。",
            rf"将面积分成两部分，相加得 $S={w // 2}\cdot PQ$。",
            rf"配方求顶点，并检验 $0<{w // 2}<{w}$，最大面积为 ${a}$。",
        ),
    )


def _jm_u12_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # (r, d, half_chord) triple
    r, d, half = rng.choice([(5, 3, 4), (13, 5, 12), (10, 6, 8)])
    chord = 2 * half
    if unseen:
        # Sagitta reverse: given chord AB = 2*half and sagitta MC = r - d, find radius R!
        sag = r - d
        return kc_spec(
            stem_zh=f"“圆材埋壁”问题：一根圆柱形木材横截面中，测得水平弦 $AB = {chord}\\text{{ cm}}$，拱高（弦中点 $M$ 到劣弧中点 $C$ 的距离）$MC = {sag}\\text{{ cm}}$，则该圆的半径 $R$ 为：",
            stem_en=f"A circular cross-section has chord $AB={chord}$ cm and arch height (sagitta) $MC={sag}$ cm. Find radius $R$:",
            correct_zh=f"${r}\\text{{ cm}}$",
            correct_en=f"${r}\\text{{ cm}}$",
            distractors_zh=[
                f"${half}\\text{{ cm}}$",
                f"${d}\\text{{ cm}}$",
                f"${r + sag}\\text{{ cm}}$",
            ],
            distractors_en=[
                f"${half}\\text{{ cm}}$",
                f"${d}\\text{{ cm}}$",
                f"${r + sag}\\text{{ cm}}$",
            ],
            misc_codes=(
                "jm_pythagoras_hyp_swap",
                "jm_chord_perp_bisect_cond",
                "jm_circle_tangent_angle",
            ),
            explanation_zh=f"设半径 $R$，弦心距 $OM = R - {sag}$，半弦 $AM = {half}$，由勾股定理 $R^2 = (R - {sag})^2 + {half}^2$，解得 $R = {r}\\text{{ cm}}$。",
            explanation_en=f"Let radius be $R$. Then $R^2 = (R - {sag})^2 + {half}^2 \\implies R = {r}$ cm.",
            steps_zh=(
                f"设半径为 $R$，得弦心距 $OM = R - {sag}$",
                f"取半弦 $AM = {half}$ 列方程 $R^2 = (R - {sag})^2 + {half}^2$",
                f"解得 $R = {r}\\text{{ cm}}$",
            ),
        )
    return kc_spec(
        stem_zh=f"在半径为 $R = {r}\\text{{ cm}}$ 的 $\\odot O$ 中，弦 $AB$ 的弦心距 $d = {d}\\text{{ cm}}$，利用垂径定理求弦 $AB$ 的长为：",
        stem_en=f"In circle $O$ of radius $R={r}$ cm, chord $AB$ has distance $d={d}$ cm from center. Find chord length $AB$:",
        correct_zh=f"${chord}\\text{{ cm}}$",
        correct_en=f"${chord}\\text{{ cm}}$",
        distractors_zh=[
            f"${half}\\text{{ cm}}$",
            f"${2 * r}\\text{{ cm}}$",
            f"${r - d}\\text{{ cm}}$",
        ],
        distractors_en=[
            f"${half}\\text{{ cm}}$",
            f"${2 * r}\\text{{ cm}}$",
            f"${r - d}\\text{{ cm}}$",
        ],
        misc_codes=(
            "jm_pythagoras_hyp_swap",
            "jm_chord_perp_bisect_cond",
            "jm_circle_tangent_angle",
        ),
        explanation_zh=f"由垂径定理及勾股定理，$R^2 = d^2 + (AB/2)^2$，故半弦长 $AB/2 = \\sqrt{{{r}^2 - {d}^2}} = {half}\\text{{ cm}}$，切记乘 $2$ 得整条弦长 $AB = {chord}\\text{{ cm}}$。",
        explanation_en=f"Half-chord is $\\sqrt{{{r}^2 - {d}^2}} = {half}$ cm, so full chord $AB = {chord}$ cm.",
        steps_zh=(
            "连接 $OA$，过 $O$ 作 $OM\\perp AB$，垂足为 $M$，则 $OM=d$",
            f"求半弦长 $\\sqrt{{{r}^2-{d}^2}} = {half}$",
            f"乘 $2$ 得弦长 $AB = {chord}\\text{{ cm}}$",
        ),
    )


def _jm_u12_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Tangent property quantitative application: PA tangent at A, OA=r, OP=c => PA=b, angle OAP=90 deg!
        r_u, b_u, c_u = rng.choice([(3, 4, 5), (5, 12, 13), (6, 8, 10)])
        return kc_spec(
            stem_zh=f"已知 $PA$ 是 $\\odot O$ 的切线，切点为 $A$；若圆的半径 $OA = {r_u}\\text{{ cm}}$，圆外一点 $P$ 到圆心距离 $OP = {c_u}\\text{{ cm}}$，则切线长 $PA$ 及 $\\angle OAP$ 分别为：",
            stem_en=f"$PA$ is tangent to circle $O$ at $A$. With radius $OA={r_u}$ cm and $OP={c_u}$ cm, find $PA$ and $\\angle OAP$:",
            correct_zh=f"$PA = {b_u}\\text{{ cm}}$，$\\angle OAP = 90^\\circ$",
            correct_en=f"$PA = {b_u}\\text{{ cm}}$, $\\angle OAP = 90^\\circ$",
            distractors_zh=[
                f"$PA = {c_u + r_u}\\text{{ cm}}$，$\\angle OAP = 90^\\circ$",
                f"$PA = {b_u}\\text{{ cm}}$，$\\angle OAP = 60^\\circ$",
                f"$PA = {c_u - r_u}\\text{{ cm}}$，$\\angle OAP = 90^\\circ$",
            ],
            distractors_en=[
                f"$PA = {c_u + r_u}$ cm, $\\angle OAP = 90^\\circ$",
                f"$PA = {b_u}$ cm, $\\angle OAP = 60^\\circ$",
                f"$PA = {c_u - r_u}$ cm, $\\angle OAP = 90^\\circ$",
            ],
            misc_codes=(
                "jm_tangent_proof_method_mix",
                "jm_circle_tangent_angle",
                "jm_pythagoras_hyp_swap",
            ),
            explanation_zh=f"由切线性质知过切点的半径垂直于切线，故 $\\angle OAP = 90^\\circ$，且 $OP$ 为斜边，由勾股定理 $PA = \\sqrt{{{c_u}^2 - {r_u}^2}} = {b_u}\\text{{ cm}}$。",
            explanation_en=f"Radius to tangency point is perpendicular ($\\angle OAP = 90^\\circ$), so $PA = \\sqrt{{{c_u}^2 - {r_u}^2}} = {b_u}$ cm.",
            steps_zh=(
                "连切点半径 $OA$，由切线性质得 $\\angle OAP = 90^\\circ$",
                f"确认 $OP = {c_u}$ 为斜边",
                f"勾股定理求 $PA = \\sqrt{{{c_u}^2 - {r_u}^2}} = {b_u}\\text{{ cm}}$",
            ),
        )
    if rng.choice((True, False)):
        return kc_spec(
            stem_zh=r"已知点 $P$ 既在直线 $l$ 上又在圆 $O$ 上。连接半径 $OP$ 后，再证明哪一项就能判定 $l$ 是圆的切线？",
            stem_en=r"Point $P$ lies on both line $l$ and circle $O$. Which additional fact about the radius $OP$ proves tangency?",
            correct_zh=r"$OP\perp l$",
            correct_en=r"$OP\perp l$",
            distractors_zh=[
                "$O$ 在直线 $l$ 上",
                r"$OP$ 与 $l$ 所成的角为 $45^\circ$",
                "直线 $l$ 上另有一点 $Q$ 也在圆上",
            ],
            distractors_en=[
                "$O$ lies on $l$",
                r"$OP$ makes a $45^\circ$ angle with $l$",
                "A second point $Q$ of $l$ is on the circle",
            ],
            misc_codes=(
                "jm_tangent_proof_method_mix",
                "jm_circle_tangent_angle",
                "jm_chord_perp_bisect_cond",
            ),
            explanation_zh=r"过圆上一点，且垂直于经过这点的半径的直线是圆的切线。已知公共点 $P$，只需证明 $OP\perp l$。",
            explanation_en=r"The line already passes through $P$ on the circle. It is tangent exactly when it is perpendicular to $OP$.",
            steps_zh=(
                "连接圆心与已知公共点。",
                "确定 $OP$ 是半径。",
                r"证明 $OP\perp l$，使用切线判定定理。",
            ),
        )
    return _math_choices(
        stem_zh=r"圆 $O$ 的半径为 $r>0$，圆心不在直线 $l$ 上，未指定公共点。过 $O$ 作 $OH\perp l$，垂足为 $H$。要判定直线 $l$ 是圆的切线，应证明什么？",
        stem_en=r"A circle with center $O$ has radius $r>0$. The center is off line $l$ and no contact point is given. Drop $OH\perp l$ with foot $H$. Which condition proves tangency?",
        choices=("OH=r", "OH=2r", "0<OH<r", "OH^2=2r^2"),
        misc_codes=(
            "jm_tangent_proof_method_mix",
            "jm_circle_tangent_angle",
            "jm_angle_bisector_perp_miss",
        ),
        explanation_zh=r"垂线段长 $OH$ 是圆心到直线的距离。要证明相切，需证 $OH=r$，此时垂足 $H$ 在圆上。若距离大于半径则相离，小于半径则相交。",
        explanation_en=r"The center-to-line distance is $OH$. It must equal $r$, placing the foot $H$ on the circle. A larger distance gives no intersection and a smaller one gives two.",
        steps_zh=(
            r"从圆心向直线作垂线，垂足为 $H$。",
            r"计算或证明 $OH=r$。",
            r"此时 $H$ 在圆上且 $OH\perp l$，故 $l$ 为切线。",
        ),
    )


def _jm_u12_t12_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n_red = rng.choice([2, 3])
    n_blue = rng.choice([2, 3])
    total = n_red + n_blue
    if unseen:
        # P(one red and one blue) without replacement = 2 * n_red * n_blue / (total * (total - 1))
        p_mixed = Fraction(2 * n_red * n_blue, total * (total - 1))
        p_ordered = Fraction(n_red * n_blue, total * (total - 1))
        p_repl = Fraction(2 * n_red * n_blue, total * total)
        p_wrong_denom = Fraction(n_red + n_blue - 1, total * total)
        return kc_spec(
            stem_zh=f"不透明袋中有 ${n_red}$ 个红球和 ${n_blue}$ 个蓝球（除颜色外无差别）。连续随机摸出 $2$ 个球（不放回），求恰好摸到一红一蓝的概率：",
            stem_en=f"A bag has {n_red} red and {n_blue} blue balls. Two are drawn without replacement. Find P(one red and one blue):",
            correct_zh=f"${fmt_frac(p_mixed)}$",
            correct_en=f"${fmt_frac(p_mixed)}$",
            distractors_zh=[
                f"${fmt_frac(p_ordered)}$",
                f"${fmt_frac(p_repl)}$",
                f"${fmt_frac(p_wrong_denom)}$",
            ],
            distractors_en=[
                f"${fmt_frac(p_ordered)}$",
                f"${fmt_frac(p_repl)}$",
                f"${fmt_frac(p_wrong_denom)}$",
            ],
            misc_codes=(
                "jm_prob_replace_vs_noreplace",
                "jm_prob_freq_vs_theory",
                "jm_fraction_add_denom",
            ),
            explanation_zh=f"不放回共 ${total * (total - 1)}$ 种有序结果，“先红后蓝”有 ${n_red}\\times{n_blue}$ 种、“先蓝后红”也有 ${n_blue}\\times{n_red}$ 种，合并共 ${2 * n_red * n_blue}$ 种，故概率为 ${fmt_frac(p_mixed)}$。先后次序不同，计数时两种情况都要考虑。",
            explanation_en=f"Both (red, blue) and (blue, red) count: $2\\times {n_red}\\times {n_blue} / ({total}\\times {total - 1}) = {fmt_frac(p_mixed)}$.",
            steps_zh=(
                "用树状图列出“红蓝”与“蓝红”两条分支",
                f"计算总等可能数 ${total * (total - 1)}$ 与有利数 ${2 * n_red * n_blue}$",
                f"约分得 ${fmt_frac(p_mixed)}$",
            ),
        )
    # Draw 2 without replacement: both red -> n_red*(n_red-1) / (total*(total-1))
    prob = Fraction(n_red * (n_red - 1), total * (total - 1))
    with_repl = Fraction(n_red * n_red, total * total)
    return kc_spec(
        stem_zh=f"不透明袋中有 ${n_red}$ 个红球和 ${n_blue}$ 个蓝球（除颜色外无差别）。连续随机摸出 $2$ 个球（不放回），用列表法或树状图法求摸到两个都是红球的精确概率：",
        stem_en=f"A bag has {n_red} red and {n_blue} blue balls. Two are drawn without replacement. Find P(both red):",
        correct_zh=f"${fmt_frac(prob)}$",
        correct_en=f"${fmt_frac(prob)}$",
        distractors_zh=[
            f"${fmt_frac(with_repl)}$",
            f"${fmt_frac(Fraction(n_red, total))}$",
            f"${fmt_frac(Fraction(n_red * n_red, total * (total - 1)))}$",
        ],
        distractors_en=[
            f"${fmt_frac(with_repl)}$",
            f"${fmt_frac(Fraction(n_red, total))}$",
            f"${fmt_frac(Fraction(n_red * n_red, total * (total - 1)))}$",
        ],
        misc_codes=(
            "jm_prob_replace_vs_noreplace",
            "jm_prob_freq_vs_theory",
            "jm_fraction_add_denom",
        ),
        explanation_zh=f"不放回两步共 ${total}\\times{total - 1}={total * (total - 1)}$ 种等可能结果，其中两红有 ${n_red}\\times{n_red - 1}={n_red * (n_red - 1)}$ 种，故概率为 ${fmt_frac(prob)}$（不可按放回算 ${fmt_frac(with_repl)}$）。",
        explanation_en=f"Without replacement: ({n_red}*{n_red - 1})/({total}*{total - 1}) = {fmt_frac(prob)}.",
        steps_zh=(
            "区分“不放回”与“放回”，确定第二层分支少 1 球",
            f"计算总等可能结果数 ${total * (total - 1)}$ 与两红结果数 ${n_red * (n_red - 1)}$",
            f"约分得精确分数 ${fmt_frac(prob)}$",
        ),
    )


def _jm_u13_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    area = rng.choice([3, 4, 5])
    if unseen:
        # Rectangle OAPB in Quadrant I or III => |k| = area (NOT 2*area!), and k > 0!
        quad_u = rng.choice(["第一象限", "第三象限"])
        return kc_spec(
            stem_zh=f"点 $P$ 是反比例函数 $y = \\frac{{k}}{{x}}$ 在{quad_u}图像上的一点，分别过 $P$ 作 $PA \\perp x$ 轴于 $A$、$PB \\perp y$ 轴于 $B$。若矩形 $OAPB$ 的面积为 ${area}$，则 $k$ 的精确值是：",
            stem_en=f"Point $P$ lies on $y = k/x$ in Quadrant {'I' if '一' in quad_u else 'III'}. Perpendiculars to both axes form rectangle $OAPB$ of area {area}. Find $k$:",
            correct_zh=f"$k = {area}$",
            correct_en=f"$k = {area}$",
            distractors_zh=[
                f"$k = {area * 2}$",
                f"$k = {-area}$",
                f"$k = {-area * 2}$",
            ],
            distractors_en=[
                f"$k = {area * 2}$",
                f"$k = {-area}$",
                f"$k = {-area * 2}$",
            ],
            misc_codes=("jm_inv_prop_k_area_sign", "jm_abs_neg_sign_drop", "sign_inversion"),
            explanation_zh=f"矩形面积 $S_{{OAPB}} = |x_P \\cdot y_P| = |k| = {area}$（注意矩形面积直接等于 $|k|$ 而非 $\\frac{{1}}{{2}}|k|$）；又点 $P$ 位于{quad_u}，故 $k > 0$，得 $k = {area}$。",
            explanation_en=f"Rectangle area is $|k| = {area}$ (not $|k|/2$); in quadrant {'I' if '一' in quad_u else 'III'}, $k > 0$, so $k = {area}$.",
            steps_zh=(
                f"区分矩形面积 $|k| = {area}$ 与三角形面积 $\\frac{{1}}{{2}}|k|$",
                f"由图像位于{quad_u}确定 $k > 0$",
                f"得出精确值 $k = {area}$",
            ),
        )
    quad = rng.choice(["第二象限", "第四象限"])
    k_val = -area
    return kc_spec(
        stem_zh=f"点 $P$ 是反比例函数 $y = \\frac{{k}}{{x}}$ 在{quad}图像上的一点，过 $P$ 作 $PA \\perp x$ 轴于 $A$，连接 $PO$。若 $\\triangle POA$ 的面积为 ${area}$，则 $k$ 的精确值与符号是：",
        stem_en=f"Point $P$ lies on $y = k/x$ in Quadrant {'II' if '二' in quad else 'IV'}. If $\\triangle POA$ (with $PA \\perp x$-axis) has area {area}, find $k$:",
        correct_zh=f"$k = {k_val * 2}$",
        correct_en=f"$k = {k_val * 2}$",
        distractors_zh=[
            f"$k = {area * 2}$",
            f"$k = {k_val}$",
            f"$k = {area}$",
        ],
        distractors_en=[
            f"$k = {area * 2}$",
            f"$k = {k_val}$",
            f"$k = {area}$",
        ],
        misc_codes=("jm_inv_prop_k_area_sign", "jm_abs_neg_sign_drop", "sign_inversion"),
        explanation_zh=f"三角形面积 $S_{{\\triangle POA}} = \\frac{{1}}{{2}}|k| = {area}$，故 $|k| = {area * 2}$；又点 $P$ 位于{quad}，反比例函数 $k < 0$，所以 $k = {k_val * 2}$。",
        explanation_en=f"Triangle area is $|k|/2 = {area} \\implies |k| = {area * 2}$; in quadrant {'II' if '二' in quad else 'IV'}, $k < 0$, so $k = {k_val * 2}$.",
        steps_zh=(
            f"由面积公式 $\\frac{{1}}{{2}}|k| = {area}$ 得 $|k| = {area * 2}$",
            f"由图像位于{quad}确定 $k < 0$",
            f"得出精确值 $k = {k_val * 2}$",
        ),
    )


def _jm_u13_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    p, q = rng.choice([(1, 4), (4, 9), (9, 16)])
    sp, sq = int(p**0.5), int(q**0.5)
    if unseen:
        # Reverse: perimeter ratio sp:sq and S_ABC => find S_DEF (area ratio = (sq/sp)^2 = q/p)!
        s1_u = (
            rng.choice([8, 12])
            if p == 4
            else (rng.choice([18, 27]) if p == 9 else rng.choice([5, 7]))
        )
        s2_u = s1_u * q // p
        wrong_linear = fmt_frac(Fraction(s1_u * sq, sp))
        wrong_inv = fmt_frac(Fraction(s1_u * p, q))
        return kc_spec(
            stem_zh=f"已知 $\\triangle ABC \\sim \\triangle DEF$，它们的周长比为 ${sp}:{sq}$。若 $\\triangle ABC$ 的面积为 ${s1_u}\\text{{ cm}}^2$，则 $\\triangle DEF$ 的面积为：",
            stem_en=f"Given $\\triangle ABC \\sim \\triangle DEF$ with perimeter ratio ${sp}:{sq}$ and $\\text{{Area}}(\\triangle ABC)={s1_u}\\text{{ cm}}^2$, find $\\text{{Area}}(\\triangle DEF)$:",
            correct_zh=f"${s2_u}\\text{{ cm}}^2$",
            correct_en=f"${s2_u}\\text{{ cm}}^2$",
            distractors_zh=[
                f"${wrong_linear}\\text{{ cm}}^2$",
                f"${wrong_inv}\\text{{ cm}}^2$",
                f"${s1_u + q}\\text{{ cm}}^2$",
            ],
            distractors_en=[
                f"${wrong_linear}\\text{{ cm}}^2$",
                f"${wrong_inv}\\text{{ cm}}^2$",
                f"${s1_u + q}\\text{{ cm}}^2$",
            ],
            misc_codes=(
                "jm_similarity_ratio_sq",
                "jm_sqrt_vs_arith_sqrt_sign",
                "jm_radical_not_simplest",
            ),
            explanation_zh=f"相似三角形周长比等于相似比 ${sp}:{sq}$，而面积比等于相似比的平方 ${p}:{q}$，故 $S_{{\\triangle DEF}} = {s1_u} \\times \\frac{{{q}}}{{{p}}} = {s2_u}\\text{{ cm}}^2$。",
            explanation_en=f"Perimeter ratio ${sp}:{sq}$ squares to area ratio ${p}:{q}$, giving $S_{{DEF}} = {s2_u}\\text{{ cm}}^2$.",
            steps_zh=(
                f"由周长比定相似比 ${sp}:{sq}$",
                f"平方得面积比 ${p}:{q}$",
                f"计算 $S_{{\\triangle DEF}} = {s1_u} \\times \\frac{{{q}}}{{{p}}} = {s2_u}\\text{{ cm}}^2$",
            ),
        )
    side1 = rng.choice([6, 12])
    side2 = side1 * sq // sp
    return kc_spec(
        stem_zh=f"已知 $\\triangle ABC \\sim \\triangle DEF$，它们的面积比为 ${p}:{q}$。若 $AB = {side1}\\text{{ cm}}$，则对应边 $DE$ 的长为：",
        stem_en=f"Given $\\triangle ABC \\sim \\triangle DEF$ with area ratio ${p}:{q}$ and $AB={side1}$ cm, find $DE$:",
        correct_zh=f"${side2}\\text{{ cm}}$",
        correct_en=f"${side2}\\text{{ cm}}$",
        distractors_zh=[
            f"${side1 * q // p}\\text{{ cm}}$",
            f"${side1 * sp // sq}\\text{{ cm}}$",
            f"${side1 * p // q}\\text{{ cm}}$",
        ],
        distractors_en=[
            f"${side1 * q // p}\\text{{ cm}}$",
            f"${side1 * sp // sq}\\text{{ cm}}$",
            f"${side1 * p // q}\\text{{ cm}}$",
        ],
        misc_codes=(
            "jm_similarity_ratio_sq",
            "jm_sqrt_vs_arith_sqrt_sign",
            "jm_radical_not_simplest",
        ),
        explanation_zh=f"相似三角形面积比等于相似比的平方，因此相似比 $k = \\sqrt{{\\frac{{{p}}}{{{q}}}}} = \\frac{{{sp}}}{{{sq}}}$，故 $DE = {side1}\\times\\frac{{{sq}}}{{{sp}}} = {side2}\\text{{ cm}}$。",
        explanation_en=f"Area ratio equals similarity ratio squared, so scale is {sp}:{sq} and $DE={side2}$ cm.",
        steps_zh=(
            f"面积比 ${p}:{q}$ 开算术平方根得相似比 ${sp}:{sq}$",
            "注意比例顺序 $AB:DE = sp:sq$",
            f"求得 $DE = {side2}\\text{{ cm}}$",
        ),
    )


def _jm_u14_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a, b, c = rng.choice([(3, 4, 5), (5, 12, 13), (8, 15, 17)])
    tan_a = Fraction(a, b)
    sin_a = Fraction(a, c)
    cos_a = Fraction(b, c)
    if unseen:
        # Given leg a and hypotenuse c, find tan A = a / b (must compute b = sqrt(c^2 - a^2) first!)
        cot_a = Fraction(b, a)
        return kc_spec(
            stem_zh=f"在 $\\text{{Rt}}\\triangle ABC$ 中，$\\angle C = 90^\\circ$，已知一条直角边 $BC=a = {a}$ 和斜边 $AB=c = {c}$，则 $\\tan A$ 的值为：",
            stem_en=f"In right $\\triangle ABC$ ($\\angle C=90^\\circ$) with leg $a={a}$ and hypotenuse $c={c}$, find $\\tan A$:",
            correct_zh=f"$\\frac{{{tan_a.numerator}}}{{{tan_a.denominator}}}$",
            correct_en=f"$\\frac{{{tan_a.numerator}}}{{{tan_a.denominator}}}$",
            distractors_zh=[
                f"$\\frac{{{sin_a.numerator}}}{{{sin_a.denominator}}}$",
                f"$\\frac{{{cos_a.numerator}}}{{{cos_a.denominator}}}$",
                f"$\\frac{{{cot_a.numerator}}}{{{cot_a.denominator}}}$",
            ],
            distractors_en=[
                f"$\\frac{{{sin_a.numerator}}}{{{sin_a.denominator}}}$",
                f"$\\frac{{{cos_a.numerator}}}{{{cos_a.denominator}}}$",
                f"$\\frac{{{cot_a.numerator}}}{{{cot_a.denominator}}}$",
            ],
            misc_codes=(
                "jm_trig_ratio_sides_swap",
                "jm_pythagoras_hyp_swap",
                "jm_radical_not_simplest",
            ),
            explanation_zh=f"先由勾股定理得另一直角边（邻边）$b = \\sqrt{{{c}^2 - {a}^2}} = {b}$，再由正切定义 $\\tan A = \\frac{{\\text{{对边}}}}{{\\text{{邻边}}}} = \\frac{{{a}}}{{{b}}}$（切勿直接用斜边 ${c}$ 作分母）。",
            explanation_en=f"Adjacent leg is $b = \\sqrt{{{c}^2-{a}^2}} = {b}$, so $\\tan A = \\text{{opp}}/\\text{{adj}} = {a}/{b}$.",
            steps_zh=(
                f"先求邻边 $b = \\sqrt{{{c}^2 - {a}^2}} = {b}$",
                "确认 $\\tan A = \\text{对边}/\\text{邻边} = a/b$（不含斜边）",
                f"得出 $\\tan A = {a}/{b}$",
            ),
        )
    return kc_spec(
        stem_zh=f"在 $\\text{{Rt}}\\triangle ABC$ 中，$\\angle C = 90^\\circ$，已知两直角边 $BC=a = {a}$、$AC=b = {b}$，先由勾股定理求斜边再求 $\\sin A$ 的值为：",
        stem_en=f"In right $\\triangle ABC$ ($\\angle C=90^\\circ$) with legs $a={a}, b={b}$, find $\\sin A$:",
        correct_zh=f"$\\frac{{{sin_a.numerator}}}{{{sin_a.denominator}}}$",
        correct_en=f"$\\frac{{{sin_a.numerator}}}{{{sin_a.denominator}}}$",
        distractors_zh=[
            f"$\\frac{{{cos_a.numerator}}}{{{cos_a.denominator}}}$",
            f"$\\frac{{{tan_a.numerator}}}{{{tan_a.denominator}}}$",
            f"$\\frac{{{c}}}{{{a}}}$",
        ],
        distractors_en=[
            f"$\\frac{{{cos_a.numerator}}}{{{cos_a.denominator}}}$",
            f"$\\frac{{{tan_a.numerator}}}{{{tan_a.denominator}}}$",
            f"$\\frac{{{c}}}{{{a}}}$",
        ],
        misc_codes=(
            "jm_trig_ratio_sides_swap",
            "jm_pythagoras_hyp_swap",
            "jm_radical_not_simplest",
        ),
        explanation_zh=f"先由勾股定理得斜边 $c = \\sqrt{{{a}^2+{b}^2}} = {c}$，再由定义 $\\sin A = \\frac{{\\text{{对边}}}}{{\\text{{斜边}}}} = \\frac{{{a}}}{{{c}}}$。",
        explanation_en=f"Hypotenuse is $c={c}$ by Pythagoras, so $\\sin A = \\text{{opp}}/\\text{{hyp}} = {a}/{c}$.",
        steps_zh=(
            f"先求斜边 $c = \\sqrt{{{a}^2+{b}^2}} = {c}$",
            "区分 $\\sin A = a/c$（对边比斜边）与 $\\cos A = b/c$",
            f"得出 $\\sin A = {a}/{c}$",
        ),
    )


def _jm_u14_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Back-to-back (opposite sides of tower AB = h): angles 45 and 60, CD = d => h + h/sqrt(3) = d => h = d*(3 - sqrt(3))/2
        d_u = rng.choice([20, 40, 60])
        half_d = d_u // 2
        return kc_spec(
            stem_zh=f"测量垂直于地面的塔高 $AB = h$：从塔底 $B$ 两侧水平地面上的两点 $C, D$（$B$ 在 $C, D$ 之间，$CD = {d_u}\\text{{ m}}$）测得塔顶 $A$ 的仰角分别为 $45^\\circ$ 和 $60^\\circ$（背靠背双直角三角形）。列方程求塔高 $h$ 为：",
            stem_en=f"From points $C, D$ on opposite sides of tower $AB=h$ with $CD={d_u}$ m, elevation angles are $45^\\circ$ and $60^\\circ$. Find $h$:",
            correct_zh=f"${half_d}(3 - \\sqrt{{3}})\\text{{ m}}$",
            correct_en=f"${half_d}(3 - \\sqrt{{3}})\\text{{ m}}$",
            distractors_zh=[
                f"${half_d}(3 + \\sqrt{{3}})\\text{{ m}}$",
                f"${half_d}(\\sqrt{{3}} - 1)\\text{{ m}}$",
                f"${d_u}(3 - \\sqrt{{3}})\\text{{ m}}$",
            ],
            distractors_en=[
                f"${half_d}(3 + \\sqrt{{3}})\\text{{ m}}$",
                f"${half_d}(\\sqrt{{3}} - 1)\\text{{ m}}$",
                f"${d_u}(3 - \\sqrt{{3}})\\text{{ m}}$",
            ],
            misc_codes=(
                "jm_trig_slope_ratio_invert",
                "jm_trig_ratio_sides_swap",
                "jm_transposition_no_flip",
            ),
            explanation_zh=f"由“背靠背”位置关系得 $BC + BD = CD = {d_u}$；其中 $BC = h/\\tan 45^\\circ = h$，$BD = h/\\tan 60^\\circ = \\frac{{h}}{{\\sqrt{{3}}}}$，故 $h(1 + \\frac{{1}}{{\\sqrt{{3}}}}) = {d_u}$，解得 $h = \\frac{{{d_u}\\sqrt{{3}}}}{{\\sqrt{{3}} + 1}} = {half_d}(3 - \\sqrt{{3}})\\text{{ m}}$。",
            explanation_en=f"$BC + BD = h + h/\\sqrt{{3}} = {d_u} \\implies h = {half_d}(3 - \\sqrt{{3}})$ m.",
            steps_zh=(
                "分列两侧投影 $BC = h$ 与 $BD = h/\\sqrt{3}$",
                f"由背靠背关系列求和方程 $BC + BD = {d_u}$",
                f"分母有理化得 ${half_d}(3 - \\sqrt{{3}})\\text{{ m}}$",
            ),
        )
    # Back-to-back or mother-son right triangle: height h, elevation angles 45 and 30 => horizontal dist = h*(sqrt(3)-1) or h*(sqrt(3)+1)
    h = rng.choice([10, 20, 30])
    return kc_spec(
        stem_zh=f"测量一座垂直于地面的塔高 $AB = h$：从塔底 $B$ 同一侧的水平地面上两点 $C, D$（$B,C,D$ 依次共线，$CD = {h}\\text{{ m}}$）测得塔顶 $A$ 的仰角分别为 $45^\\circ$ 和 $30^\\circ$（母子型双直角三角形）。列方程求塔高 $h$ 为：",
        stem_en=f"From points $C, D$ on the same horizontal ray from the foot $B$ of a vertical tower $AB=h$ with $CD={h}$ m, elevation angles are $45^\\circ$ and $30^\\circ$. Find $h$:",
        correct_zh=f"$\\frac{{{h}(\\sqrt{{3}} + 1)}}{{2}}\\text{{ m}}$",
        correct_en=f"$\\frac{{{h}(\\sqrt{{3}} + 1)}}{{2}}\\text{{ m}}$",
        distractors_zh=[
            f"$\\frac{{{h}(\\sqrt{{3}} - 1)}}{{2}}\\text{{ m}}$",
            f"${h}\\sqrt{{3}}\\text{{ m}}$",
            f"${h}(\\sqrt{{3}} + 1)\\text{{ m}}$",
        ],
        distractors_en=[
            f"$\\frac{{{h}(\\sqrt{{3}} - 1)}}{{2}}\\text{{ m}}$",
            f"${h}\\sqrt{{3}}\\text{{ m}}$",
            f"${h}(\\sqrt{{3}} + 1)\\text{{ m}}$",
        ],
        misc_codes=(
            "jm_trig_slope_ratio_invert",
            "jm_trig_ratio_sides_swap",
            "jm_transposition_no_flip",
        ),
        explanation_zh=f"设 $AB=h$，在 $\\text{{Rt}}\\triangle ABC$ 中 $BC = h/\\tan 45^\\circ = h$，在 $\\text{{Rt}}\\triangle ABD$ 中 $BD = h/\\tan 30^\\circ = \\sqrt{{3}}h$；由 $BD - BC = CD = {h}$ 得 $(\\sqrt{{3}}-1)h = {h}$，分母有理化得 $h = \\frac{{{h}(\\sqrt{{3}}+1)}}{{2}}\\text{{ m}}$。",
        explanation_en=f"$BD - BC = \\sqrt{{3}}h - h = {h} \\implies h = {h}(\\sqrt{{3}}+1)/2$ m.",
        steps_zh=(
            "在两个直角三角形中分别用公共直角边 $h$ 表示 $BC$ 与 $BD$",
            f"利用母子型 $BD - BC = {h}$ 列方程",
            f"解出并分母有理化得 $\\frac{{{h}(\\sqrt{{3}}+1)}}{{2}}\\text{{ m}}$",
        ),
    )


TEMPLATES.update(
    {
        "j_math.u01.t02.s2": _jm_u01_t02_s2,
        "j_math.u01.t07.s2": _jm_u01_t07_s2,
        "j_math.u01.t11.s2": _jm_u01_t11_s2,
        "j_math.u02.t03.s2": _jm_u02_t03_s2,
        "j_math.u02.t05.s2": _jm_u02_t05_s2,
        "j_math.u03.t04.s2": _jm_u03_t04_s2,
        "j_math.u03.t06.s2": _jm_u03_t06_s2,
        "j_math.u04.t01.s2": _jm_u04_t01_s2,
        "j_math.u04.t06.s2": _jm_u04_t06_s2,
        "j_math.u05.t02.s2": _jm_u05_t02_s2,
        "j_math.u05.t05.s2": _jm_u05_t05_s2,
        "j_math.u05.t07.s2": _jm_u05_t07_s2,
        "j_math.u06.t02.s2": _jm_u06_t02_s2,
        "j_math.u06.t05.s2": _jm_u06_t05_s2,
        "j_math.u06.t10.s2": _jm_u06_t10_s2,
        "j_math.u07.t04.s2": _jm_u07_t04_s2,
        "j_math.u07.t06.s2": _jm_u07_t06_s2,
        "j_math.u07.t11.s2": _jm_u07_t11_s2,
        "j_math.u08.t02.s2": _jm_u08_t02_s2,
        "j_math.u08.t05.s2": _jm_u08_t05_s2,
        "j_math.u09.t02.s2": _jm_u09_t02_s2,
        "j_math.u09.t06.s2": _jm_u09_t06_s2,
        "j_math.u10.t03.s2": _jm_u10_t03_s2,
        "j_math.u10.t07.s2": _jm_u10_t07_s2,
        "j_math.u11.t02.s2": _jm_u11_t02_s2,
        "j_math.u11.t03.s1": _jm_u11_t03_s1,
        "j_math.u11.t03.s3": _jm_u11_t03_s3,
        "j_math.u11.t03.s4": _jm_u11_t03_s4,
        "j_math.u11.t04.s1": _jm_u11_t04_s1,
        "j_math.u11.t05.s2": _jm_u11_t05_s2,
        "j_math.u11.t06.s3": _jm_u11_t06_s3,
        "j_math.u11.t08.s1": _jm_u11_t08_s1,
        "j_math.u11.t09.s1": _jm_u11_t09_s1,
        "j_math.u11.t09.s3": _jm_u11_t09_s3,
        "j_math.u11.t10.s1": _jm_u11_t10_s1,
        "j_math.u11.t11.s1": _jm_u11_t11_s1,
        "j_math.u11.t11.s2": _jm_u11_t11_s2,
        "j_math.u11.t12.s2": _jm_u11_t12_s2,
        "j_math.u11.t13.s1": _jm_u11_t13_s1,
        "j_math.u11.t13.s4": _jm_u11_t13_s4,
        "j_math.u12.t04.s2": _jm_u12_t04_s2,
        "j_math.u12.t07.s2": _jm_u12_t07_s2,
        "j_math.u12.t12.s2": _jm_u12_t12_s2,
        "j_math.u13.t03.s2": _jm_u13_t03_s2,
        "j_math.u13.t08.s2": _jm_u13_t08_s2,
        "j_math.u14.t01.s2": _jm_u14_t01_s2,
        "j_math.u14.t04.s2": _jm_u14_t04_s2,
    }
)
