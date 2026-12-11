"""Per-KC parameterized STEM templates for ``h_math``."""

from __future__ import annotations

from fractions import Fraction
import math
import random

from . import KcSpecFn, KcTemplateSpec, fmt_frac, kc_spec


def _hm_m1_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 4])
    return kc_spec(stem_zh=f'已知集合 $A = \\{{x \\mid x^2 - {a * a} = 0\\}}$，$B = \\{{x \\mid mx - 1 = 0\\}}$，若 $B \\subseteq A$，则实数 $m$ 的所有可能取值构成的集合含元素个数为：', stem_en=f'Let $A = \\{{x \\mid x^2 - {a * a} = 0\\}}$ and $B = \\{{x \\mid mx - 1 = 0\\}}$. If $B \\subseteq A$, how many real values of $m$ exist?', correct_zh='$3$ 个', correct_en='$3$ values', distractors_zh=['$2$ 个' if a == 2 else f'$2$ 个', '$1$ 个', '$4$ 个'], distractors_en=[f'$2$ values', '$1$ value', '$4$ values'], explanation_zh=f'$A=\\{{-{a},{a}\\}}$。当 $B=\\emptyset$ 时 $m=0$ 满足 $\\emptyset\\subseteq A$；当 $B\\neq\\emptyset$ 时 $1/m = \\pm {a} \\implies m=\\pm 1/{a}$，共 $3$ 个。', explanation_en=f'$B=\\emptyset$ when $m=0$, plus $1/m = \\pm {a}$, giving $3$ valid values of $m$.', misc_codes=('hm_empty_set_omitted', 'hm_set_unique_violated', 'converse_confusion'))


def _hm_m1_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    k = rng.choice([1, 2, 3])
    return kc_spec(stem_zh=f'设 $x \\in \\mathbb{{R}}$，则「$x > {k + 2}$」是「$x^2 > {k * k}$」的：', stem_en=f"For $x \\in \\mathbb{{R}}$, '$x > {k + 2}$' is a ______ condition for '$x^2 > {k * k}$':", correct_zh='充分不必要条件', correct_en='Sufficient but not necessary', distractors_zh=['必要不充分条件', '充要条件', '既不充分也不必要条件'], distractors_en=['Necessary but not sufficient', 'Necessary and sufficient', 'Neither sufficient nor necessary'], explanation_zh=f'$x > {k + 2} \\implies x^2 > {(k + 2) ** 2} > {k * k}$ 充分；反之 $x^2 > {k * k}$ 也可由 $x < -{k}$ 满足，故不必要。', explanation_en=f'$x>{k + 2}$ implies $x^2>{(k + 2) ** 2}>{k * k}$, while $x^2>{k * k}$ also holds for $x<-{k}$, so it is sufficient but not necessary.', misc_codes=('converse_confusion', 'hm_quantifier_neg_err', 'hm_empty_set_omitted'))


def _hm_m1_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    c = rng.choice([1, 2, 4])
    return kc_spec(stem_zh=f'命题「$\\forall x \\in \\mathbb{{R}},\\; x^2 - {c}x + {c} > 0$」的否定是：', stem_en=f'What is the negation of $\\forall x \\in \\mathbb{{R}},\\; x^2 - {c}x + {c} > 0$?', correct_zh=f'$\\exists x_0 \\in \\mathbb{{R}},\\; x_0^2 - {c}x_0 + {c} \\le 0$', correct_en=f'$\\exists x_0 \\in \\mathbb{{R}},\\; x_0^2 - {c}x_0 + {c} \\le 0$', distractors_zh=[f'$\\exists x_0 \\in \\mathbb{{R}},\\; x_0^2 - {c}x_0 + {c} < 0$', f'$\\forall x \\in \\mathbb{{R}},\\; x^2 - {c}x + {c} \\le 0$', f'$\\forall x \\in \\mathbb{{R}},\\; x^2 - {c}x + {c} < 0$'], distractors_en=[f'$\\exists x_0 \\in \\mathbb{{R}},\\; x_0^2 - {c}x_0 + {c} < 0$', f'$\\forall x \\in \\mathbb{{R}},\\; x^2 - {c}x + {c} \\le 0$', f'$\\forall x \\in \\mathbb{{R}},\\; x^2 - {c}x + {c} < 0$'], explanation_zh='全称命题否定规则为“改量词、否结论”，$\\forall$ 变为 $\\exists$，$>0$ 的否定为 $\\le 0$。', explanation_en='Negating a universal statement switches $\\forall$ to $\\exists$ and negates $>0$ to $\\le 0$.', misc_codes=('hm_quantifier_neg_err', 'converse_confusion', 'hm_empty_set_omitted'))


def _hm_m1_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a = rng.choice([9, 16, 25])
    r = int(math.isqrt(a))
    min_v = 2 * r + 1
    return kc_spec(stem_zh=f'已知 $x > 1$，则函数 $y = x + \\frac{{{a}}}{{x - 1}}$ 的最小值为：', stem_en=f'For $x > 1$, find the minimum value of $y = x + \\frac{{{a}}}{{x - 1}}$:', correct_zh=f'${min_v}$', correct_en=f'${min_v}$', distractors_zh=[f'${2 * r}$', f'${min_v - 2}$', f'${a + 1}$'], distractors_en=[f'${2 * r}$', f'${min_v - 2}$', f'${a + 1}$'], explanation_zh=f'由基本不等式配凑定积：$y = (x - 1) + \\frac{{{a}}}{{x - 1}} + 1 \\ge 2\\sqrt{{{a}}} + 1 = {min_v}$，当 $x = {r + 1}$ 时满足一正二定三相等并取等号。', explanation_en=f'By AM-GM, rewrite as $(x-1) + \\frac{{{a}}}{{x-1}} + 1 \\ge 2\\sqrt{{{a}}} + 1 = {min_v}$.', misc_codes=('hm_am_gm_eq_unverified', 'domain_boundary_omitted', 'converse_confusion'))


def _hm_m1_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    c = rng.choice([2, 3, 4])
    k = rng.choice([1, 2])
    return kc_spec(stem_zh=f'绝对值不等式 $|x - {k}| > {c}$ 的实数解集为：', stem_en=f'Solve the inequality $|x - {k}| > {c}$:', correct_zh=f'$(-\\infty, {k - c}) \\cup ({k + c}, +\\infty)$', correct_en=f'$(-\\infty, {k - c}) \\cup ({k + c}, +\\infty)$', distractors_zh=[f'$({k - c}, {k + c})$', f'$({k + c}, +\\infty)$', f'$(-\\infty, -{c}) \\cup ({c}, +\\infty)$'], distractors_en=[f'$({k - c}, {k + c})$', f'$({k + c}, +\\infty)$', f'$(-\\infty, -{c}) \\cup ({c}, +\\infty)$'], explanation_zh=f'大于取两边：$x - {k} > {c}$ 或 $x - {k} < -{c}$，解得 $x > {k + c}$ 或 $x < {k - c}$。', explanation_en=f'$x - {k} > {c}$ or $x - {k} < -{c}$ gives $(-\\infty, {k - c}) \\cup ({k + c}, +\\infty)$.', misc_codes=('hm_abs_neg_branch_drop', 'hm_am_gm_eq_unverified', 'converse_confusion'))


def _hm_m2_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a = rng.choice([1, 2, 3])
    b = a + rng.choice([2, 3])
    return kc_spec(stem_zh=f'函数 $f(x) = \\frac{{\\sqrt{{x - {a}}}}}{{x - {b}}}$ 的定义域为：', stem_en=f'Find the domain of $f(x) = \\frac{{\\sqrt{{x - {a}}}}}{{x - {b}}}$:', correct_zh=f'$[{a}, {b}) \\cup ({b}, +\\infty)$', correct_en=f'$[{a}, {b}) \\cup ({b}, +\\infty)$', distractors_zh=[f'$({a}, {b}) \\cup ({b}, +\\infty)$', f'$[{a}, +\\infty)$', f'$({a}, +\\infty)$'], distractors_en=[f'$({a}, {b}) \\cup ({b}, +\\infty)$', f'$[{a}, +\\infty)$', f'$({a}, +\\infty)$'], explanation_zh=f'偶次根式要求被开方数 $x - {a} \\ge 0$ 且分母 $x - {b} \\neq 0$，故为 $[{a},{b})\\cup({b},+\\infty)$。', explanation_en=f'Require $x - {a} \\ge 0$ and $x - {b} \\neq 0$, giving $[{a},{b})\\cup({b},+\\infty)$.', misc_codes=('domain_boundary_omitted', 'hm_log_arg_domain_drop', 'hm_piecewise_branch_err'))


def _hm_m2_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 5])
    x0 = rng.choice([2, 3])
    val = a * x0 ** 3 + x0
    return kc_spec(stem_zh=f'已知定义在 $\\mathbb{{R}}$ 上的奇函数 $f(x)$ 在 $x > 0$ 时满足 $f(x) = {a}x^3 + x$，则 $f(-{x0})$ 等于：', stem_en=f'An odd function $f$ on $\\mathbb{{R}}$ satisfies $f(x) = {a}x^3 + x$ for $x > 0$. Evaluate $f(-{x0})$:', correct_zh=f'${-val}$', correct_en=f'${-val}$', distractors_zh=[f'${val}$', f'${-a * x0 ** 3 + x0}$', f'${a * x0 ** 3 - x0}$'], distractors_en=[f'${val}$', f'${-a * x0 ** 3 + x0}$', f'${a * x0 ** 3 - x0}$'], explanation_zh=f'奇函数满足 $f(-{x0}) = -f({x0}) = -({a}\\cdot {x0}^3 + {x0}) = {-val}$。', explanation_en=f'Since $f$ is odd, $f(-{x0}) = -f({x0}) = -{val}$.', misc_codes=('hm_parity_domain_sym_miss', 'hm_monotone_interval_union', 'domain_boundary_omitted'))


def _hm_m2_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    v1 = rng.choice([3, 5, 7])
    return kc_spec(stem_zh=f'已知定义在 $\\mathbb{{R}}$ 上的奇函数 $f(x)$ 满足 $f(x + 2) = -f(x)$，且 $f(1) = {v1}$，则 $f(7)$ 的值为：', stem_en=f'An odd function $f$ on $\\mathbb{{R}}$ satisfies $f(x+2)=-f(x)$ and $f(1)={v1}$. Find $f(7)$:', correct_zh=f'${-v1}$', correct_en=f'${-v1}$', distractors_zh=[f'${v1}$', f'$0$', f'${2 * v1}$'], distractors_en=[f'${v1}$', f'$0$', f'${2 * v1}$'], explanation_zh=f'由 $f(x+4)=-f(x+2)=f(x)$ 知周期 $T=4$，故 $f(7) = f(7-8) = f(-1) = -f(1) = {-v1}$。', explanation_en=f'$f(x+4)=f(x)$ gives period $4$, so $f(7) = f(-1) = -f(1) = {-v1}$.', misc_codes=('hm_func_shift_reflect_err', 'hm_parity_domain_sym_miss', 'domain_boundary_omitted'))


def _hm_m2_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    b = rng.choice([4, 6, 8])
    return kc_spec(stem_zh=f'已知函数 $f(x)$ 的定义域为 $[0, {b}]$，则复合函数 $g(x) = f(2x)$ 的定义域是：', stem_en=f'If the domain of $f(x)$ is $[0, {b}]$, find the domain of $g(x) = f(2x)$:', correct_zh=f'$[0, {b // 2}]$', correct_en=f'$[0, {b // 2}]$', distractors_zh=[f'$[0, {2 * b}]$', f'$[0, {b}]$', f'$[{b // 2}, {b}]$'], distractors_en=[f'$[0, {2 * b}]$', f'$[0, {b}]$', f'$[{b // 2}, {b}]$'], explanation_zh=f'令内层 $2x$ 落在 $f$ 的定义域 $[0, {b}]$ 内，即 $0 \\le 2x \\le {b} \\implies 0 \\le x \\le {b // 2}$。', explanation_en=f'Require $0 \\le 2x \\le {b}$, giving $0 \\le x \\le {b // 2}$.', misc_codes=('hm_composite_inner_dom', 'hm_piecewise_branch_err', 'domain_boundary_omitted'))


def _hm_m2_k7(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    c, lo, hi = rng.choice([(5, 1, 2), (10, 2, 3), (18, 3, 4)])
    return kc_spec(stem_zh=f'单调递增函数 $f(x) = 2^x + x - {c}$ 的唯一零点所在的整数区间是：', stem_en=f'In which integer interval does the unique zero of $f(x) = 2^x + x - {c}$ lie?', correct_zh=f'$({lo}, {hi})$', correct_en=f'$({lo}, {hi})$', distractors_zh=[f'$({lo - 1}, {lo})$', f'$({hi}, {hi + 1})$', f'$({hi + 1}, {hi + 2})$'], distractors_en=[f'$({lo - 1}, {lo})$', f'$({hi}, {hi + 1})$', f'$({hi + 1}, {hi + 2})$'], explanation_zh=f'计算端点值：$f({lo}) = {2 ** lo + lo - c} < 0$ 而 $f({hi}) = {2 ** hi + hi - c} > 0$，由零点存在定理与单调性知零点在 $({lo},{hi})$。', explanation_en=f'$f({lo})={2 ** lo + lo - c}<0$ and $f({hi})={2 ** hi + hi - c}>0$, so by IVT the root lies in $({lo},{hi})$.', misc_codes=('hm_zero_thm_endpt_miss', 'hm_monotone_interval_union', 'domain_boundary_omitted'))


def _hm_m3_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    base = rng.choice([3, 4, 5])
    return kc_spec(stem_zh=f'计算分数指数幂 $({base}^3)^{{2/3}} + {base}^0$ 的精确值为：', stem_en=f'Evaluate $({base}^3)^{{2/3}} + {base}^0$:', correct_zh=f'${base * base + 1}$', correct_en=f'${base * base + 1}$', distractors_zh=[f'${base * base}$', f'${base * 2 + 1}$', f'${base ** 3 + 1}$'], distractors_en=[f'${base * base}$', f'${base * 2 + 1}$', f'${base ** 3 + 1}$'], explanation_zh=f'$({base}^3)^{{2/3}} = {base}^2 = {base * base}$，且 ${base}^0 = 1$，相加得 ${base * base + 1}$。', explanation_en=f'$({base}^3)^{{2/3}} = {base}^2 = {base * base}$ and ${base}^0 = 1$, sum $= {base * base + 1}$.', misc_codes=('hm_exp_base_mono_swap', 'domain_boundary_omitted', 'hm_log_arg_domain_drop'))


def _hm_m3_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    k = rng.choice([2, 3])
    rhs = Fraction(k * k + 1, k)
    return kc_spec(stem_zh=f'指数函数 $y = a^x$（$a>0, a\\neq 1$）在 $[-1, 1]$ 上的最大值与最小值之和为 ${fmt_frac(rhs)}$，则底数 $a$ 等于：', stem_en=f'If $y = a^x$ ($a>0, a\\neq 1$) on $[-1, 1]$ satisfies $\\max y + \\min y = {fmt_frac(rhs)}$, find $a$:', correct_zh=f'${k}$ 或 $\\frac{{1}}{{{k}}}$', correct_en=f'${k}$ or $\\frac{{1}}{{{k}}}$', distractors_zh=[f'仅 ${k}$', f'仅 $\\frac{{1}}{{{k}}}$', f'${k + 1}$ 或 $\\frac{{1}}{{{k + 1}}}$'], distractors_en=[f'Only ${k}$', f'Only $\\frac{{1}}{{{k}}}$', f'${k + 1}$ or $\\frac{{1}}{{{k + 1}}}$'], explanation_zh=f'无论 $a>1$ 还是 $0<a<1$，最值均在 $x=\\pm 1$ 取到，故 $a + \\frac{{1}}{{a}} = {fmt_frac(rhs)}$，解得 $a = {k}$ 或 $a = \\frac{{1}}{{{k}}}$。', explanation_en=f'Extrema occur at $x=\\pm 1$, so $a + 1/a = {fmt_frac(rhs)} \\implies a = {k}$ or $1/{k}$.', misc_codes=('hm_exp_base_mono_swap', 'hm_func_shift_reflect_err', 'hm_log_arg_domain_drop'))


def _hm_m3_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    p, q = rng.choice([(2, 3), (2, 5), (3, 5), (4, 3), (4, 5)])
    ans = Fraction(q, p)
    return kc_spec(stem_zh=f'利用对数换底公式化简计算 $\\log_{{2^{{{p}}}}} 2^{{{q}}} \\cdot \\log_3 9$ 的值为：', stem_en=f'Evaluate $\\log_{{2^{{{p}}}}} 2^{{{q}}} \\cdot \\log_3 9$:', correct_zh=f'${fmt_frac(2 * ans)}$', correct_en=f'${fmt_frac(2 * ans)}$', distractors_zh=[f'${fmt_frac(ans)}$', f'${fmt_frac(Fraction(2 * p, q))}$', f'${2 * p * q}$'], distractors_en=[f'${fmt_frac(ans)}$', f'${fmt_frac(Fraction(2 * p, q))}$', f'${2 * p * q}$'], explanation_zh=f'由换底公式 $\\log_{{a^m}} b^n = \\frac{{n}}{{m}}\\log_a b$，得 $\\frac{{{q}}}{{{p}}} \\times 2 = {fmt_frac(2 * ans)}$。', explanation_en=f'$\\log_{{2^{{{p}}}}} 2^{{{q}}} = {q}/{p}$ and $\\log_3 9 = 2$, product is ${fmt_frac(2 * ans)}$.', misc_codes=('hm_log_change_base_err', 'hm_log_arg_domain_drop', 'hm_exp_base_mono_swap'))


def _hm_m3_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a = rng.choice([1, 2, 3])
    return kc_spec(stem_zh=f'对数函数 $f(x) = \\log_{{a}}(x - {a})$（$a>0$ 且 $a\\neq 1$）的定义域及图像恒过的定点分别是：', stem_en=f'Find the domain and fixed point of $f(x) = \\log_{{a}}(x - {a})$ ($a>0, a\\neq 1$):', correct_zh=f'$({a}, +\\infty)$，定点 $({a + 1}, 0)$', correct_en=f'$({a}, +\\infty)$, fixed point $({a + 1}, 0)$', distractors_zh=[f'$[{a}, +\\infty)$，定点 $({a + 1}, 0)$', f'$({a}, +\\infty)$，定点 $({a}, 1)$', f'$(0, +\\infty)$，定点 $(1, 0)$'], distractors_en=[f'$[{a}, +\\infty)$, fixed point $({a + 1}, 0)$', f'$({a}, +\\infty)$, fixed point $({a}, 1)$', f'$(0, +\\infty)$, fixed point $(1, 0)$'], explanation_zh=f'真数 $x - {a} > 0 \\implies x > {a}$；令 $x - {a} = 1$ 得 $x = {a + 1}, y = \\log_a 1 = 0$。', explanation_en=f'Argument $x-{a}>0$ gives domain $({a},+\\infty)$; setting $x-{a}=1$ yields fixed point $({a + 1}, 0)$.', misc_codes=('hm_log_arg_domain_drop', 'hm_log_change_base_err', 'hm_exp_base_mono_swap'))


def _hm_m3_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    case = rng.choice([
        (
            r"$y = x^{-1/2}$",
            r"$y = x^{-1/2}$",
            r"定义域为 $(0, +\infty)$，在第一象限单调递减，图像过定点 $(1, 1)$",
            r"Domain $(0, +\infty)$, strictly decreasing, passes through $(1, 1)$",
            [
                r"定义域为 $[0, +\infty)$，图像过原点 $(0, 0)$",
                r"定义域为 $\{x \mid x \neq 0\}$，图像关于原点对称",
                r"定义域为 $(0, +\infty)$，在第一象限单调递增",
            ],
            [
                r"Domain $[0, +\infty)$, passes through $(0, 0)$",
                r"Domain $\{x \mid x \neq 0\}$, symmetric about the origin",
                r"Domain $(0, +\infty)$, strictly increasing",
            ],
            r"幂函数 $y = x^{-1/2} = \frac{1}{\sqrt{x}}$ 要求被开方数大于 $0$ 且分母非零，故定义域为 $(0, +\infty)$，指数 $-1/2 < 0$ 使其在 $(0, +\infty)$ 上单调递减且恒过 $(1,1)$。",
            r"$x^{-1/2} = 1/\sqrt{x}$ requires $x > 0$ (domain $(0,+\infty)$); negative exponent means decreasing on $(0,+\infty)$ through $(1,1)$.",
        ),
        (
            r"$y = x^{1/2}$",
            r"$y = x^{1/2}$",
            r"定义域为 $[0, +\infty)$，在 $[0, +\infty)$ 单调递增且是上凸函数",
            r"Domain $[0, +\infty)$, strictly increasing on $[0, +\infty)$",
            [
                r"定义域为 $\mathbb{R}$，且为奇函数",
                r"定义域为 $(0, +\infty)$，图像不过原点 $(0, 0)$",
                r"定义域为 $[0, +\infty)$，在第一象限单调递减",
            ],
            [
                r"Domain $\mathbb{R}$ and odd function",
                r"Domain $(0, +\infty)$, does not pass through $(0,0)$",
                r"Domain $[0, +\infty)$, decreasing in Quadrant I",
            ],
            r"幂函数 $y = x^{1/2} = \sqrt{x}$ 指数大于 $0$，允许 $x=0$ 故定义域为 $[0, +\infty)$，过 $(0,0)$ 与 $(1,1)$ 且在 $[0,+\infty)$ 上单调递增。",
            r"$x^{1/2} = \sqrt{x}$ has domain $[0, +\infty)$ (includes $0$), passes through $(0,0)$ and $(1,1)$, and increases.",
        ),
    ])
    return kc_spec(
        stem_zh=rf"关于常见幂函数 {case[0]} 的定义域与单调性特征，下列说法正确的是：",
        stem_en=rf"Which property holds for the power function {case[1]}?",
        correct_zh=case[2],
        correct_en=case[3],
        distractors_zh=case[4],
        distractors_en=case[5],
        misc_codes=("domain_boundary_omitted", "hm_parity_domain_sym_miss", "hm_exp_base_mono_swap"),
        explanation_zh=case[6],
        explanation_en=case[7],
    )


def _hm_m3_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='当自变量 $x \\to +\\infty$ 时，比较三类基本初等函数 $y_1 = 2^x$、$y_2 = x^{10}$、$y_3 = \\log_2 x$ 的增长速度，由快到慢排列是：', stem_en='As $x \\to +\\infty$, order $y_1 = 2^x$, $y_2 = x^{10}$, and $y_3 = \\log_2 x$ from fastest to slowest growth:', correct_zh='$2^x > x^{10} > \\log_2 x$', correct_en='$2^x > x^{10} > \\log_2 x$', distractors_zh=['$x^{10} > 2^x > \\log_2 x$', '$2^x > \\log_2 x > x^{10}$', '$\\log_2 x > x^{10} > 2^x$'], distractors_en=['$x^{10} > 2^x > \\log_2 x$', '$2^x > \\log_2 x > x^{10}$', '$\\log_2 x > x^{10} > 2^x$'], explanation_zh='在趋于无穷大时，底数大于 $1$ 的指数函数增长速度最终远超任何固定幂函数，幂函数又远超对数函数。', explanation_en='Asymptotically as $x\\to+\\infty$, exponential growth dominates any polynomial/power, which dominates logarithm.', misc_codes=('hm_exp_base_mono_swap', 'hm_zero_thm_endpt_miss', 'hm_log_arg_domain_drop'))


def _hm_m4_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    alpha = rng.choice([2, 3, 4])
    r = rng.choice([3, 4, 5])
    area = Fraction(alpha * r * r, 2)
    return kc_spec(stem_zh=f'已知扇形的圆心角为 ${alpha}\\text{{ rad}}$，半径为 ${r}$，则该扇形的面积为：', stem_en=f'A sector has central angle ${alpha}\\text{{ rad}}$ and radius ${r}$. Find its area:', correct_zh=f'${fmt_frac(area)}$', correct_en=f'${fmt_frac(area)}$', distractors_zh=[f'${alpha * r}$', f'${alpha * r * r}$', f'${fmt_frac(area)}\\pi$'], distractors_en=[f'${alpha * r}$', f'${alpha * r * r}$', f'${fmt_frac(area)}\\pi$'], explanation_zh=f'弧度制扇形面积公式 $S = \\frac{{1}}{{2}}\\alpha R^2 = \\frac{{1}}{{2}}\\times {alpha}\\times {r}^2 = {fmt_frac(area)}$（无需再乘 $\\pi$）。', explanation_en=f'In radians, $S = \\frac{{1}}{{2}}\\alpha R^2 = \\frac{{1}}{{2}}({alpha})({r}^2) = {fmt_frac(area)}$.', misc_codes=('hm_trig_quadrant_sign', 'hm_trig_induction_sign', 'hm_trig_phase_shift_dir'))


def _hm_m4_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a, b, c = rng.choice([(3, 4, 5), (5, 12, 13)])
    return kc_spec(stem_zh=f'已知 $\\alpha$ 为第二象限角，且 $\\sin\\alpha = \\frac{{{a}}}{{{c}}}$，则 $\\cos\\alpha$ 与 $\\tan\\alpha$ 分别是：', stem_en=f'$\\alpha$ is in Quadrant II with $\\sin\\alpha = \\frac{{{a}}}{{{c}}}$. Find $\\cos\\alpha$ and $\\tan\\alpha$:', correct_zh=f'$-\\frac{{{b}}}{{{c}}}$ 与 $-\\frac{{{a}}}{{{b}}}$', correct_en=f'$-\\frac{{{b}}}{{{c}}}$ and $-\\frac{{{a}}}{{{b}}}$', distractors_zh=[f'$\\frac{{{b}}}{{{c}}}$ 与 $\\frac{{{a}}}{{{b}}}$', f'$-\\frac{{{b}}}{{{c}}}$ 与 $\\frac{{{a}}}{{{b}}}$', f'$\\frac{{{b}}}{{{c}}}$ 与 $-\\frac{{{a}}}{{{b}}}$'], distractors_en=[f'$\\frac{{{b}}}{{{c}}}$ and $\\frac{{{a}}}{{{b}}}$', f'$-\\frac{{{b}}}{{{c}}}$ and $\\frac{{{a}}}{{{b}}}$', f'$\\frac{{{b}}}{{{c}}}$ and $-\\frac{{{a}}}{{{b}}}$'], explanation_zh=f'第二象限 $\\cos\\alpha < 0$，由 $\\sin^2\\alpha+\\cos^2\\alpha=1$ 得 $\\cos\\alpha=-\\frac{{{b}}}{{{c}}}$，$\\tan\\alpha = \\frac{{\\sin\\alpha}}{{\\cos\\alpha}} = -\\frac{{{a}}}{{{b}}}$。', explanation_en=f'In QII $\\cos\\alpha < 0$, so $\\cos\\alpha = -{b}/{c}$ and $\\tan\\alpha = -{a}/{b}$.', misc_codes=('hm_trig_quadrant_sign', 'hm_trig_induction_sign', 'hm_trig_phase_shift_dir'))


def _hm_m4_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    num, den = rng.choice([(1, 3), (1, 4), (2, 5)])
    ans = Fraction(1) - 2 * Fraction(num, den) ** 2
    return kc_spec(stem_zh=f'已知 $\\sin\\alpha = \\frac{{{num}}}{{{den}}}$，则二倍角 $\\cos 2\\alpha$ 的值为：', stem_en=f'Given $\\sin\\alpha = \\frac{{{num}}}{{{den}}}$, compute $\\cos 2\\alpha$:', correct_zh=f'${fmt_frac(ans)}$', correct_en=f'${fmt_frac(ans)}$', distractors_zh=[f'${fmt_frac(2 * Fraction(num, den))}$', f'${fmt_frac(1 - Fraction(num, den) ** 2)}$', f'${fmt_frac(2 * Fraction(num, den) ** 2 - 1)}$'], distractors_en=[f'${fmt_frac(2 * Fraction(num, den))}$', f'${fmt_frac(1 - Fraction(num, den) ** 2)}$', f'${fmt_frac(2 * Fraction(num, den) ** 2 - 1)}$'], explanation_zh=f'由二倍角公式 $\\cos 2\\alpha = 1 - 2\\sin^2\\alpha = 1 - 2\\times \\frac{{{num * num}}}{{{den * den}}} = {fmt_frac(ans)}$。', explanation_en=f'$\\cos 2\\alpha = 1 - 2\\sin^2\\alpha = {fmt_frac(ans)}$.', misc_codes=('hm_trig_double_angle_err', 'hm_trig_induction_sign', 'hm_trig_quadrant_sign'))


def _hm_m4_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    w = rng.choice([2, 3])
    shift_den = rng.choice([6, 12])
    phi_num = w
    phi = Fraction(w, shift_den)
    phi_str = f'\\frac{{\\pi}}{{{phi.denominator}}}' if phi.numerator == 1 else f'\\frac{{{phi.numerator}\\pi}}{{{phi.denominator}}}'
    wrong_no_w = f'\\frac{{\\pi}}{{{shift_den}}}'
    return kc_spec(stem_zh=f'将函数 $y = \\sin({w}x)$ 的图像向左平移 $\\frac{{\\pi}}{{{shift_den}}}$ 个单位，所得图像对应的函数解析式为：', stem_en=f'Shift $y = \\sin({w}x)$ left by $\\frac{{\\pi}}{{{shift_den}}}$. Resulting function:', correct_zh=f'$y = \\sin\\left({w}x + {phi_str}\\right)$', correct_en=f'$y = \\sin\\left({w}x + {phi_str}\\right)$', distractors_zh=[f'$y = \\sin\\left({w}x + {wrong_no_w}\\right)$', f'$y = \\sin\\left({w}x - {phi_str}\\right)$', f'$y = \\sin\\left({w}x - {wrong_no_w}\\right)$'], distractors_en=[f'$y = \\sin\\left({w}x + {wrong_no_w}\\right)$', f'$y = \\sin\\left({w}x - {phi_str}\\right)$', f'$y = \\sin\\left({w}x - {wrong_no_w}\\right)$'], explanation_zh=f'相位平移只针对 $x$ 本身替换：$x \\mapsto x + \\frac{{\\pi}}{{{shift_den}}}$，展开即 ${w}\\left(x+\\frac{{\\pi}}{{{shift_den}}}\\right) = {w}x + {phi_str}$。', explanation_en=f'Replace $x$ with $x + \\frac{{\\pi}}{{{shift_den}}}$ inside $\\sin({w}x)$ to get $\\sin({w}x + {phi_str})$.', misc_codes=('hm_trig_phase_shift_dir', 'hm_func_shift_reflect_err', 'hm_trig_quadrant_sign'))


def _hm_m4_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a, b, r = rng.choice([(3, 4, 5), (1, 1, 0), (5, 12, 13)])
    if r == 0:
        max_s = '\\sqrt{2}'
        w1, w2, w3 = ('2', '1', '2\\sqrt{2}')
    else:
        max_s = str(r)
        w1, w2, w3 = (str(a + b), str(b), str(abs(b - a)))
    return kc_spec(stem_zh=f'函数 $f(x) = {a}\\sin x + {b}\\cos x$ 的最大值为：', stem_en=f'Find the maximum value of $f(x) = {a}\\sin x + {b}\\cos x$:', correct_zh=f'${max_s}$', correct_en=f'${max_s}$', distractors_zh=[f'${w1}$', f'${w2}$', f'${w3}$'], distractors_en=[f'${w1}$', f'${w2}$', f'${w3}$'], explanation_zh=f'由辅助角公式 $a\\sin x + b\\cos x = \\sqrt{{a^2+b^2}}\\sin(x+\\varphi)$，最大值为 $\\sqrt{{{a}^2+{b}^2}} = {max_s}$。', explanation_en=f'By harmonic addition, max value is $\\sqrt{{{a}^2+{b}^2}} = {max_s}$.', misc_codes=('hm_trig_aux_angle_err', 'hm_trig_double_angle_err', 'hm_trig_quadrant_sign'))


def _hm_m5_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    x1 = rng.choice([2, 4])
    y1 = rng.choice([3, 5])
    k = rng.choice([2, -2, 3])
    y2 = k * y1
    x2 = k * x1
    return kc_spec(stem_zh=f'已知平面向量 $\\vec{{a}} = ({x1}, {y1})$，$\\vec{{b}} = (m, {y2})$，若 $\\vec{{a}} \\parallel \\vec{{b}}$，则实数 $m$ 的值为：', stem_en=f'Given $\\vec{{a}} = ({x1}, {y1})$ and $\\vec{{b}} = (m, {y2})$ with $\\vec{{a}} \\parallel \\vec{{b}}$, find $m$:', correct_zh=f'${x2}$', correct_en=f'${x2}$', distractors_zh=[f'${-x2}$', f'${fmt_frac(Fraction(-y1 * y2, x1))}$', f'${x2 + 1}$'], distractors_en=[f'${-x2}$', f'${fmt_frac(Fraction(-y1 * y2, x1))}$', f'${x2 + 1}$'], explanation_zh=f'两向量共线满足 $x_1 y_2 - x_2 y_1 = 0$，即 ${x1}\\times ({y2}) - {y1}m = 0 \\implies m = {x2}$。', explanation_en=f'Collinearity requires ${x1}({y2}) - {y1}m = 0 \\implies m = {x2}$.', misc_codes=('hm_vec_collinear_coord_err', 'hm_vector_angle_origin', 'hm_law_sine_ambiguous'))


def _hm_m5_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    s = rng.choice([2, 4, 6])
    ans = -(s * s) // 2
    return kc_spec(stem_zh=f'在边长为 ${s}$ 的正三角形 $ABC$ 中，数量积 $\\overrightarrow{{AB}} \\cdot \\overrightarrow{{BC}}$ 的值为：', stem_en=f'In an equilateral triangle $ABC$ of side ${s}$, compute $\\overrightarrow{{AB}} \\cdot \\overrightarrow{{BC}}$:', correct_zh=f'${ans}$', correct_en=f'${ans}$', distractors_zh=[f'${-ans}$', f'${s * s}$', f'$0$'], distractors_en=[f'${-ans}$', f'${s * s}$', f'$0$'], explanation_zh=f'$\\overrightarrow{{AB}}$ 与 $\\overrightarrow{{BC}}$ 共起点时夹角为 $180^\\circ - 60^\\circ = 120^\\circ$，故 $\\overrightarrow{{AB}}\\cdot\\overrightarrow{{BC}} = {s}\\times {s}\\cos 120^\\circ = {ans}$。', explanation_en=f'Placing $\\overrightarrow{{AB}}$ and $\\overrightarrow{{BC}}$ tail-to-tail gives angle $120^\\circ$, so dot product is ${s}^2\\cos 120^\\circ = {ans}$.', misc_codes=('hm_vector_angle_origin', 'hm_vec_collinear_coord_err', 'hm_law_sine_ambiguous'))


def _hm_m5_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a = rng.choice([4, 5, 7, 9])
    return kc_spec(stem_zh=f'在 $\\triangle ABC$ 中，已知边 $a = {a}$ 所对内角 $A = 30^\\circ$，则 $\\triangle ABC$ 的外接圆半径 $R$ 为：', stem_en=f'In $\\triangle ABC$, side $a = {a}$ is opposite $\\angle A = 30^\\circ$. Circumradius $R$:', correct_zh=f'${a}$', correct_en=f'${a}$', distractors_zh=[f'${2 * a}$', f'${fmt_frac(Fraction(a, 2))}$', f'${a}\\sqrt{{3}}$'], distractors_en=[f'${2 * a}$', f'${fmt_frac(Fraction(a, 2))}$', f'${a}\\sqrt{{3}}$'], explanation_zh=f'由正弦定理 $\\frac{{a}}{{\\sin A}} = 2R$，得 $2R = \\frac{{{a}}}{{1/2}} = {2 * a} \\implies R = {a}$。', explanation_en=f'By the Law of Sines, $2R = a/\\sin 30^\\circ = {2 * a}$, so $R = {a}$.', misc_codes=('hm_law_sine_ambiguous', 'hm_trig_quadrant_sign', 'hm_vector_angle_origin'))


def _hm_m5_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    scale = rng.choice([1, 2, 3])
    a, b, c = (3 * scale, 5 * scale, 7 * scale)
    return kc_spec(stem_zh=f'在 $\\triangle ABC$ 中，三边长分别为 $a={a}, b={b}, c={c}$，则最大角 $C$ 的度数为：', stem_en=f'A triangle has sides $a={a}, b={b}, c={c}$. Find the largest angle $C$:', correct_zh='$120^\\circ$', correct_en='$120^\\circ$', distractors_zh=['$60^\\circ$', '$150^\\circ$', '$135^\\circ$'], distractors_en=['$60^\\circ$', '$150^\\circ$', '$135^\\circ$'], explanation_zh=f'由余弦定理 $\\cos C = \\frac{{{a}^2+{b}^2-{c}^2}}{{2\\cdot {a}\\cdot {b}}} = -\\frac{{1}}{{2}}$，故 $C = 120^\\circ$。', explanation_en=f'Law of Cosines gives $\\cos C = \\frac{{{a}^2+{b}^2-{c}^2}}{{2({a})({b})}} = -1/2$, so $C = 120^\\circ$.', misc_codes=('hm_law_sine_ambiguous', 'hm_vector_angle_origin', 'hm_vec_collinear_coord_err'))


def _hm_m6_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    c = rng.choice([1, 2, 3])
    a1 = 1 + c
    a3 = 2 * 3 - 1
    return kc_spec(stem_zh=f'已知数列 $\\{{a_n\\}}$ 的前 $n$ 项和 $S_n = n^2 + {c}$，则 $a_1$ 与 $a_3$ 的值分别是：', stem_en=f'A sequence has partial sums $S_n = n^2 + {c}$. Find $a_1$ and $a_3$:', correct_zh=f'$a_1 = {a1},\\; a_3 = {a3}$', correct_en=f'$a_1 = {a1},\\; a_3 = {a3}$', distractors_zh=[f'$a_1 = 1,\\; a_3 = {a3}$', f'$a_1 = {a1},\\; a_3 = {a3 + c}$', f'$a_1 = {1 + c},\\; a_3 = {9 + c}$'], distractors_en=[f'$a_1 = 1,\\; a_3 = {a3}$', f'$a_1 = {a1},\\; a_3 = {a3 + c}$', f'$a_1 = {1 + c},\\; a_3 = {9 + c}$'], explanation_zh=f'$n=1$ 时必须用 $a_1 = S_1 = {a1}$；$n\\ge 2$ 时 $a_n = S_n - S_{{n-1}} = 2n-1$，故 $a_3 = {a3}$。', explanation_en=f'At $n=1$, $a_1 = S_1 = {a1}$; for $n\\ge 2$, $a_n = S_n - S_{{n-1}} = 2n-1$, so $a_3 = {a3}$.', misc_codes=('hm_seq_n1_not_checked', 'hm_arith_geom_index_err', 'hm_geom_sum_q1_omitted'))


def _hm_m6_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a4 = rng.choice([6, 8, 10])
    s7 = 7 * a4
    return kc_spec(stem_zh=f'在等差数列 $\\{{a_n\\}}$ 中，已知 $a_2 + a_6 = {2 * a4}$，则该数列前 $7$ 项和 $S_7$ 为：', stem_en=f'In an arithmetic sequence with $a_2 + a_6 = {2 * a4}$, find $S_7$:', correct_zh=f'${s7}$', correct_en=f'${s7}$', distractors_zh=[f'${s7 * 2}$', f'${a4 * 6}$', f'${a4 * 8}$'], distractors_en=[f'${s7 * 2}$', f'${a4 * 6}$', f'${a4 * 8}$'], explanation_zh=f'由等差中项性质 $2a_4 = a_2 + a_6 = {2 * a4} \\implies a_4 = {a4}$，故 $S_7 = \\frac{{7(a_1+a_7)}}{{2}} = 7a_4 = {s7}$。', explanation_en=f'$2a_4 = a_2 + a_6 \\implies a_4 = {a4}$, hence $S_7 = 7a_4 = {s7}$.', misc_codes=('hm_arith_geom_index_err', 'hm_seq_n1_not_checked', 'hm_geom_sum_q1_omitted'))


def _hm_m6_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a1 = rng.choice([2, 3, 5])
    n = rng.choice([4, 5, 6])
    return kc_spec(stem_zh=f'等比数列首项 $a_1 = {a1}$，当公比 $q = 1$ 时，前 ${n}$ 项和 $S_{{{n}}}$ 等于：', stem_en=f'A geometric sequence has $a_1 = {a1}$ and ratio $q = 1$. Find sum $S_{{{n}}}$:', correct_zh=f'${a1 * n}$', correct_en=f'${a1 * n}$', distractors_zh=['$0/0$ 无意义', f'${a1}$', f'${a1 * (n - 1)}$'], distractors_en=['Undefined ($0/0$)', f'${a1}$', f'${a1 * (n - 1)}$'], explanation_zh=f'$q=1$ 时等比数列为常数列，不可直接套 $\\frac{{a_1(1-q^n)}}{{1-q}}$，应按 $S_n = n a_1 = {a1 * n}$ 计算。', explanation_en=f'At $q=1$ every term equals $a_1$, so $S_{{{n}}} = {n}\\cdot {a1} = {a1 * n}$.', misc_codes=('hm_geom_sum_q1_omitted', 'hm_arith_geom_index_err', 'hm_seq_n1_not_checked'))


def _hm_m6_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n = rng.choice([9, 15, 24])
    ans = Fraction(n, n + 1)
    return kc_spec(stem_zh=f'利用裂项相消法计算数列前 ${n}$ 项和 $\\sum_{{k=1}}^{{{n}}} \\frac{{1}}{{k(k+1)}}$ 的结果是：', stem_en=f'Use telescoping sums to evaluate $\\sum_{{k=1}}^{{{n}}} \\frac{{1}}{{k(k+1)}}$:', correct_zh=f'${fmt_frac(ans)}$', correct_en=f'${fmt_frac(ans)}$', distractors_zh=[f'${fmt_frac(Fraction(1, n + 1))}$', f'${fmt_frac(Fraction(n + 1, n))}$', f'${fmt_frac(Fraction(n - 1, n))}$'], distractors_en=[f'${fmt_frac(Fraction(1, n + 1))}$', f'${fmt_frac(Fraction(n + 1, n))}$', f'${fmt_frac(Fraction(n - 1, n))}$'], explanation_zh=f'因为 $\\frac{{1}}{{k(k+1)}} = \\frac{{1}}{{k}} - \\frac{{1}}{{k+1}}$，前后相消后得 $1 - \\frac{{1}}{{{n + 1}}} = {fmt_frac(ans)}$。', explanation_en=f'Since $\\frac{{1}}{{k(k+1)}} = \\frac{{1}}{{k}} - \\frac{{1}}{{k+1}}$, telescoping leaves $1 - \\frac{{1}}{{{n + 1}}} = {fmt_frac(ans)}$.', misc_codes=('hm_seq_telescoping_rem', 'hm_geom_sum_q1_omitted', 'hm_seq_n1_not_checked'))


def _hm_m7_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    variant = rng.choice(['sphere', 'cone', 'frustum', 'cuboid_sphere']) if unseen else rng.choice(['sphere', 'cone', 'cuboid_sphere'])
    if variant == 'sphere':
        r = rng.choice([3, 6])
        surf = 4 * r * r
        vol = Fraction(4 * r ** 3, 3)
        return kc_spec(stem_zh=f'已知一个实心球的半径 $R = {r}$，则该球的表面积 $S$ 与体积 $V$ 分别为：', stem_en=f'A solid sphere has radius $R = {r}$. Find its surface area $S$ and volume $V$:', correct_zh=f'$S = {surf}\\pi,\\; V = {fmt_frac(vol)}\\pi$', correct_en=f'$S = {surf}\\pi,\\; V = {fmt_frac(vol)}\\pi$', distractors_zh=[f'$S = {r * r}\\pi,\\; V = {fmt_frac(vol)}\\pi$', f'$S = {surf}\\pi,\\; V = {4 * r ** 3}\\pi$', f'$S = {2 * r * r}\\pi,\\; V = {fmt_frac(Fraction(2 * r ** 3, 3))}\\pi$'], distractors_en=[f'$S = {r * r}\\pi,\\; V = {fmt_frac(vol)}\\pi$', f'$S = {surf}\\pi,\\; V = {4 * r ** 3}\\pi$', f'$S = {2 * r * r}\\pi,\\; V = {fmt_frac(Fraction(2 * r ** 3, 3))}\\pi$'], explanation_zh=f'球表面积 $S = 4\\pi R^2 = 4\\pi\\cdot {r}^2 = {surf}\\pi$，球体积 $V = \\frac{{4}}{{3}}\\pi R^3 = {fmt_frac(vol)}\\pi$。', explanation_en=f'Sphere surface area $4\\pi R^2 = {surf}\\pi$ and volume $\\frac{{4}}{{3}}\\pi R^3 = {fmt_frac(vol)}\\pi$.', misc_codes=('hm_solid_geom_perp_miss', 'hm_law_sine_ambiguous', 'domain_boundary_omitted'))
    if variant == 'cone':
        scale = rng.choice([1, 2])
        r, h, slant = (3 * scale, 4 * scale, 5 * scale)
        lat = r * slant
        vol = r * r * h // 3
        return kc_spec(stem_zh=f'圆锥的底面半径 $r = {r}$，高 $h = {h}$，则该圆锥的侧面积与体积分别是：', stem_en=f'A right circular cone has base radius $r = {r}$ and height $h = {h}$. Find lateral area and volume:', correct_zh=f'侧面积 ${lat}\\pi$，体积 ${vol}\\pi$', correct_en=f'Lateral area ${lat}\\pi$, volume ${vol}\\pi$', distractors_zh=[f'侧面积 ${r * h}\\pi$，体积 ${vol}\\pi$', f'侧面积 ${lat}\\pi$，体积 ${3 * vol}\\pi$', f'侧面积 ${2 * lat}\\pi$，体积 ${vol}\\pi$'], distractors_en=[f'Lateral area ${r * h}\\pi$, volume ${vol}\\pi$', f'Lateral area ${lat}\\pi$, volume ${3 * vol}\\pi$', f'Lateral area ${2 * lat}\\pi$, volume ${vol}\\pi$'], explanation_zh=f'母线 $l = \\sqrt{{r^2+h^2}} = {slant}$，侧面积 $S_{{\\text{{侧}}}} = \\pi r l = {lat}\\pi$，体积 $V = \\frac{{1}}{{3}}\\pi r^2 h = {vol}\\pi$。', explanation_en=f'Slant height $l=\\sqrt{{r^2+h^2}}={slant}$, lateral area $\\pi r l = {lat}\\pi$, volume $\\frac{{1}}{{3}}\\pi r^2 h = {vol}\\pi$.', misc_codes=('hm_solid_geom_perp_miss', 'hm_law_sine_ambiguous', 'domain_boundary_omitted'))
    if variant == 'frustum':
        k = rng.choice([1, 2])
        s1, s2, h = (k * k, 4 * k * k, 6)
        geom = int(math.isqrt(s1 * s2))
        vol = h * (s1 + s2 + geom) // 3
        return kc_spec(stem_zh=f'一个棱台的上底面面积 $S_1 = {s1}$，下底面面积 $S_2 = {s2}$，高 $h = {h}$，则该棱台的体积为：', stem_en=f'A frustum has top area $S_1 = {s1}$, bottom area $S_2 = {s2}$, and height $h = {h}$. Find its volume:', correct_zh=f'${vol}$', correct_en=f'${vol}$', distractors_zh=[f'${h * (s1 + s2) // 2}$', f'${h * (s1 + s2) // 3}$', f'${h * (s1 + s2 + geom)}$'], distractors_en=[f'${h * (s1 + s2) // 2}$', f'${h * (s1 + s2) // 3}$', f'${h * (s1 + s2 + geom)}$'], explanation_zh=f'棱台体积公式 $V = \\frac{{1}}{{3}}h(S_1 + S_2 + \\sqrt{{S_1 S_2}}) = \\frac{{1}}{{3}}\\times {h}({s1}+{s2}+{geom}) = {vol}$。', explanation_en=f'Frustum volume $V = \\frac{{1}}{{3}}h(S_1 + S_2 + \\sqrt{{S_1 S_2}}) = {vol}$.', misc_codes=('hm_solid_geom_perp_miss', 'hm_law_sine_ambiguous', 'domain_boundary_omitted'))
    a, b, c, diag = rng.choice([(2, 3, 6, 7), (1, 2, 2, 3), (3, 4, 12, 13)])
    return kc_spec(stem_zh=f'长方体的长、宽、高分别为 ${a}, {b}, {c}$，其八个顶点都在同一个球面上，则该外接球的表面积为：', stem_en=f'A rectangular box has edges ${a}, {b}, {c}$. Find the surface area of its circumscribed sphere:', correct_zh=f'${diag * diag}\\pi$', correct_en=f'${diag * diag}\\pi$', distractors_zh=[f'${4 * diag * diag}\\pi$', f'${fmt_frac(Fraction(diag * diag, 4))}\\pi$', f'${2 * (a * b + b * c + a * c)}\\pi$'], distractors_en=[f'${4 * diag * diag}\\pi$', f'${fmt_frac(Fraction(diag * diag, 4))}\\pi$', f'${2 * (a * b + b * c + a * c)}\\pi$'], explanation_zh=f'长方体外接球直径等于体对角线 $2R = \\sqrt{{{a}^2+{b}^2+{c}^2}} = {diag}$，故球表面积 $S = 4\\pi R^2 = \\pi(2R)^2 = {diag * diag}\\pi$。', explanation_en=f'Sphere diameter equals space diagonal $2R = \\sqrt{{{a}^2+{b}^2+{c}^2}} = {diag}$, so surface area is $4\\pi R^2 = {diag * diag}\\pi$.', misc_codes=('hm_solid_geom_perp_miss', 'hm_law_sine_ambiguous', 'domain_boundary_omitted'))


def _hm_m7_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(stem_zh='在正方体 $ABCD-A_1B_1C_1D_1$ 中，异面直线 $AD_1$ 与 $BC_1$ 经平移后的位置关系，以及 $AD_1$ 与 $DC_1$ 所成角的大小分别是：', stem_en='In cube $ABCD-A_1B_1C_1D_1$, find the relationship between $AD_1, BC_1$ and the angle between skew lines $AD_1$ and $DC_1$:', correct_zh='平行，$60^\\circ$', correct_en='Parallel, $60^\\circ$', distractors_zh=['异面，$90^\\circ$', '平行，$45^\\circ$', '相交，$60^\\circ$'], distractors_en=['Skew, $90^\\circ$', 'Parallel, $45^\\circ$', 'Intersecting, $60^\\circ$'], explanation_zh='$AD_1 \\parallel BC_1$（面对角线同向平行）；把 $DC_1$ 平移为 $AB_1$，在等边 $\\triangle AB_1D_1$ 中 $\\angle B_1AD_1 = 60^\\circ$。', explanation_en='$AD_1 \\parallel BC_1$; shifting $DC_1$ to $AB_1$ forms equilateral $\\triangle AB_1D_1$, giving angle $60^\\circ$.', misc_codes=('hm_solid_geom_perp_miss', 'converse_confusion', 'domain_boundary_omitted'))
    return kc_spec(stem_zh='空间中直线与平面的位置关系中，能唯一确定一个平面的条件是：', stem_en='Which condition uniquely determines a plane in 3D space?', correct_zh='两条平行直线，或过不共线三点', correct_en='Two parallel lines, or three non-collinear points', distractors_zh=['空间中任意三个不同的点', '一条直线与该直线上的一个点', '空间中互相垂直的两条异面直线'], distractors_en=['Any three distinct points in space', 'A line and one point lying on that line', 'Two perpendicular skew lines in space'], explanation_zh='公理推论：不共线三点、一条直线与线外一点、两条相交直线或两条平行直线可唯一确定一个平面。', explanation_en='Three non-collinear points or two parallel/intersecting lines uniquely determine a plane.', misc_codes=('hm_solid_geom_perp_miss', 'converse_confusion', 'domain_boundary_omitted'))


def _hm_m7_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(stem_zh='若直线 $l \\parallel$ 平面 $\\alpha$，且平面 $\\beta$ 经过直线 $l$ 并与 $\\alpha$ 交于直线 $m$，则直线 $l$ 与 $m$ 的位置关系是：', stem_en='If line $l \\parallel$ plane $\\alpha$ and plane $\\beta$ contains $l$ with $\\beta \\cap \\alpha = m$, how are $l$ and $m$ related?', correct_zh='$l \\parallel m$', correct_en='$l \\parallel m$', distractors_zh=['$l$ 与 $m$ 异面但不相交', '$l$ 与 $m$ 垂直相交', '$l$ 与 $m$ 可能平行也可能相交'], distractors_en=['$l$ and $m$ are skew', '$l$ and $m$ intersect orthogonally', '$l$ and $m$ may be parallel or intersecting'], explanation_zh='线面平行性质定理：一条直线与平面平行，则过该直线的任一平面与此平面的交线与该直线平行。', explanation_en='By the line-plane parallelism property, $l \\subset \\beta, l \\parallel \\alpha, \\alpha \\cap \\beta = m \\implies l \\parallel m$.', misc_codes=('hm_solid_geom_perp_miss', 'hm_vec_collinear_coord_err', 'domain_boundary_omitted'))
    return kc_spec(stem_zh='判定两个平面 $\\alpha \\parallel \\beta$ 成立的充分条件是：', stem_en='Which condition guarantees two planes $\\alpha$ and $\\beta$ are parallel?', correct_zh='平面 $\\alpha$ 内有两条相交直线均平行于平面 $\\beta$', correct_en='Two intersecting lines in $\\alpha$ are both parallel to $\\beta$', distractors_zh=['平面 $\\alpha$ 内有无数条直线均平行于平面 $\\beta$', '平面 $\\alpha$ 内有一条直线平行于平面 $\\beta$', '平面 $\\alpha$ 与 $\\beta$ 同时垂直于同一平面 $\\gamma$'], distractors_en=['Infinitely many parallel lines in $\\alpha$ are parallel to $\\beta$', 'One line in $\\alpha$ is parallel to $\\beta$', 'Both $\\alpha$ and $\\beta$ are perpendicular to plane $\\gamma$'], explanation_zh='面面平行判定定理要求两条「相交」直线；若无数条直线互相平行，两平面仍可能相交。', explanation_en='The plane-plane parallelism theorem requires two intersecting lines in $\\alpha$ parallel to $\\beta$.', misc_codes=('hm_solid_geom_perp_miss', 'hm_vec_collinear_coord_err', 'domain_boundary_omitted'))


def _hm_m7_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(stem_zh='已知 $PA \\perp$ 平面 $ABC$，且在平面 $ABC$ 内过点 $A$ 作 $AD \\perp BC$ 垂足为 $D$，连接 $PD$，则下列垂直关系成立的是：', stem_en='Given $PA \\perp$ plane $ABC$ and $AD \\perp BC$ in plane $ABC$, what holds for $PD$ and $BC$?', correct_zh='$PD \\perp BC$', correct_en='$PD \\perp BC$', distractors_zh=['$PD \\perp AB$ 且 $PD \\parallel BC$', '$PB \\perp AC$ 且 $PC \\perp AB$', '$BC \\perp$ 平面 $PAB$'], distractors_en=['$PD \\perp AB$ and $PD \\parallel BC$', '$PB \\perp AC$ and $PC \\perp AB$', '$BC \\perp$ plane $PAB$'], explanation_zh='因 $PA \\perp$ 面 $ABC$ 得 $PA \\perp BC$，又 $AD \\perp BC$ 且 $PA \\cap AD = A$，故 $BC \\perp$ 面 $PAD$，从而 $BC \\perp PD$。', explanation_en='Since $PA \\perp BC$ and $AD \\perp BC$, $BC \\perp$ plane $PAD$, hence $PD \\perp BC$.', misc_codes=('hm_solid_geom_perp_miss', 'hm_vector_angle_origin', 'domain_boundary_omitted'))
    return kc_spec(stem_zh='设 $m, n$ 为两条不同直线，$\\alpha, \\beta$ 为两个不同平面，下列关于空间垂直的命题正确的是：', stem_en='Let $m, n$ be distinct lines and $\\alpha, \\beta$ distinct planes. Which perpendicularity statement is true?', correct_zh='若 $m \\perp \\alpha$ 且 $m \\subset \\beta$，则 $\\alpha \\perp \\beta$', correct_en='If $m \\perp \\alpha$ and $m \\subset \\beta$, then $\\alpha \\perp \\beta$', distractors_zh=['若 $m \\perp n$ 且 $n \\subset \\alpha$，则 $m \\perp \\alpha$', '若 $\\alpha \\perp \\gamma$ 且 $\\beta \\perp \\gamma$，则 $\\alpha \\parallel \\beta$', '若 $m \\perp \\alpha$ 且 $n \\perp m$，则 $n \\subset \\alpha$'], distractors_en=['If $m \\perp n$ and $n \\subset \\alpha$, then $m \\perp \\alpha$', 'If $\\alpha \\perp \\gamma$ and $\\beta \\perp \\gamma$, then $\\alpha \\parallel \\beta$', 'If $m \\perp \\alpha$ and $n \\perp m$, then $n \\subset \\alpha$'], explanation_zh='面面垂直判定定理：一个平面过另一个平面的垂线，则这两个平面互相垂直。其余选项均漏掉相交条件或存在平行反例。', explanation_en='A plane containing a line perpendicular to another plane is perpendicular to that plane.', misc_codes=('hm_solid_geom_perp_miss', 'hm_vector_angle_origin', 'domain_boundary_omitted'))


def _hm_m7_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a = rng.choice([1, 2, 3])
    b = rng.choice([1, 2, 4])
    return kc_spec(stem_zh=f'在空间直角坐标系中，平面 $\\alpha$ 内两个不共线向量为 $\\vec{{u}} = (1, 0, {a})$ 和 $\\vec{{v}} = (0, 1, {b})$，则平面 $\\alpha$ 的一个法向量 $\\vec{{n}}$ 可以是：', stem_en=f'In 3D coordinates, plane $\\alpha$ contains $\\vec{{u}} = (1, 0, {a})$ and $\\vec{{v}} = (0, 1, {b})$. A normal vector $\\vec{{n}}$ is:', correct_zh=f'$({a}, {b}, -1)$', correct_en=f'$({a}, {b}, -1)$', distractors_zh=[f'$({a}, {b}, 1)$', f'$(1, 1, {a + b})$', f'$({-a}, {b}, 1)$'], distractors_en=[f'$({a}, {b}, 1)$', f'$(1, 1, {a + b})$', f'$({-a}, {b}, 1)$'], explanation_zh=f'设 $\\vec{{n}}=(x,y,z)$，由 $\\vec{{n}}\\cdot\\vec{{u}} = x + {a}z = 0$ 与 $\\vec{{n}}\\cdot\\vec{{v}} = y + {b}z = 0$，取 $z=-1$ 得 $\\vec{{n}} = ({a},{b},-1)$。', explanation_en=f'Solving $x+{a}z=0$ and $y+{b}z=0$ with $z=-1$ gives $\\vec{{n}}=({a},{b},-1)$.', misc_codes=('hm_vec_collinear_coord_err', 'hm_vector_angle_origin', 'hm_solid_geom_perp_miss'))


def _hm_m7_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    choice = rng.choice(['line_plane_angle', 'point_to_plane', 'dihedral']) if unseen else rng.choice(['line_plane_angle', 'point_to_plane'])
    if choice == 'line_plane_angle':
        k = rng.choice([1, 2])
        return kc_spec(stem_zh=f'已知直线 $l$ 的方向向量 $\\vec{{d}} = ({k}, {k}, 0)$，平面 $\\alpha$ 的法向量 $\\vec{{n}} = ({k}, 0, {k})$，则直线 $l$ 与平面 $\\alpha$ 所成的角 $\\theta$ 为：', stem_en=f'Line $l$ has direction $\\vec{{d}} = ({k}, {k}, 0)$ and plane $\\alpha$ has normal $\\vec{{n}} = ({k}, 0, {k})$. Line-plane angle $\\theta$:', correct_zh='$30^\\circ$', correct_en='$30^\\circ$', distractors_zh=['$60^\\circ$', '$45^\\circ$', '$150^\\circ$'], distractors_en=['$60^\\circ$', '$45^\\circ$', '$150^\\circ$'], explanation_zh=f'线面角满足 $\\sin\\theta = |\\cos\\langle\\vec{{d}},\\vec{{n}}\\rangle| = \\frac{{|\\vec{{d}}\\cdot\\vec{{n}}|}}{{|\\vec{{d}}||\\vec{{n}}|}} = \\frac{{{k}^2}}{{\\sqrt{{2}}{k}\\cdot \\sqrt{{2}}{k}}} = \\frac{{1}}{{2}}$，因 $\\theta\\in[0^\\circ,90^\\circ]$ 故 $\\theta = 30^\\circ$。', explanation_en=f'$\\sin\\theta = \\frac{{|\\vec{{d}}\\cdot\\vec{{n}}|}}{{|\\vec{{d}}||\\vec{{n}}|}} = \\frac{{1}}{{2}}$, so $\\theta = 30^\\circ$ (not $\\cos\\theta=1/2$).', misc_codes=('hm_solid_geom_perp_miss', 'hm_vector_angle_origin', 'domain_boundary_omitted'))
    if choice == 'dihedral':
        k = rng.choice([1, 2])
        return kc_spec(stem_zh=f'两平面的法向量分别为 $\\vec{{n}}_1 = ({k}, {k}, 0)$ 与 $\\vec{{n}}_2 = (0, {k}, {k})$，则这两个平面所成锐二面角的大小为：', stem_en=f'Two planes have normals $\\vec{{n}}_1 = ({k}, {k}, 0)$ and $\\vec{{n}}_2 = (0, {k}, {k})$. Find the acute dihedral angle:', correct_zh='$60^\\circ$', correct_en='$60^\\circ$', distractors_zh=['$30^\\circ$', '$45^\\circ$', '$120^\\circ$'], distractors_en=['$30^\\circ$', '$45^\\circ$', '$120^\\circ$'], explanation_zh=f'锐二面角 $\\varphi$ 满足 $\\cos\\varphi = \\frac{{|\\vec{{n}}_1\\cdot\\vec{{n}}_2|}}{{|\\vec{{n}}_1||\\vec{{n}}_2|}} = \\frac{{{k}^2}}{{\\sqrt{{2}}{k}\\cdot \\sqrt{{2}}{k}}} = \\frac{{1}}{{2}}$，故 $\\varphi = 60^\\circ$。', explanation_en=f'Acute dihedral angle satisfies $\\cos\\varphi = \\frac{{|\\vec{{n}}_1\\cdot\\vec{{n}}_2|}}{{|\\vec{{n}}_1||\\vec{{n}}_2|}} = \\frac{{1}}{{2}} \\implies \\varphi = 60^\\circ$.', misc_codes=('hm_solid_geom_perp_miss', 'hm_vector_angle_origin', 'domain_boundary_omitted'))
    k = rng.choice([1, 2, 3])
    return kc_spec(stem_zh=f'平面 $\\alpha$ 过原点 $O(0,0,0)$ 且法向量为 $\\vec{{n}}=(1, 2, 2)$，则点 $P({k}, {2 * k}, {2 * k})$ 到平面 $\\alpha$ 的距离为：', stem_en=f'Plane $\\alpha$ passes through $(0,0,0)$ with normal $\\vec{{n}}=(1,2,2)$. Distance from $P({k}, {2 * k}, {2 * k})$ to $\\alpha$:', correct_zh=f'${3 * k}$', correct_en=f'${3 * k}$', distractors_zh=[f'${9 * k}$', f'${k}$', f'${fmt_frac(Fraction(3 * k, 2))}$'], distractors_en=[f'${9 * k}$', f'${k}$', f'${fmt_frac(Fraction(3 * k, 2))}$'], explanation_zh=f'点到平面距离公式 $d = \\frac{{|\\overrightarrow{{OP}}\\cdot\\vec{{n}}|}}{{|\\vec{{n}}|}} = \\frac{{|{k}+{4 * k}+{4 * k}|}}{{\\sqrt{{1+4+4}}}} = \\frac{{{9 * k}}}{{3}} = {3 * k}$。', explanation_en=f'Distance $d = \\frac{{|\\overrightarrow{{OP}}\\cdot\\vec{{n}}|}}{{|\\vec{{n}}|}} = \\frac{{{9 * k}}}{{3}} = {3 * k}$.', misc_codes=('hm_solid_geom_perp_miss', 'hm_vector_angle_origin', 'domain_boundary_omitted'))


def _hm_m8_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    x0 = rng.choice([2, 3, 4])
    y0 = rng.choice([1, 5])
    return kc_spec(stem_zh=f'过点 $P({x0}, {y0})$ 且倾斜角为 $90^\\circ$ 的直线方程为：', stem_en=f'Equation of the line through $P({x0}, {y0})$ with inclination $90^\\circ$:', correct_zh=f'$x = {x0}$', correct_en=f'$x = {x0}$', distractors_zh=[f'$y = {y0}$', f'$y - {y0} = x - {x0}$', f'$x + y = {x0 + y0}$'], distractors_en=[f'$y = {y0}$', f'$y - {y0} = x - {x0}$', f'$x + y = {x0 + y0}$'], explanation_zh=f'倾斜角为 $90^\\circ$ 的直线垂直于 $x$ 轴、斜率不存在，无法写成点斜式，其方程为 $x = {x0}$。', explanation_en=f'A $90^\\circ$ line is vertical with undefined slope, giving $x = {x0}$.', misc_codes=('hm_line_slope_undef', 'hm_vec_collinear_coord_err', 'hm_conic_focus_ecc_err'))


def _hm_m8_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    scale = rng.choice([1, 2])
    r = 5 * scale
    d = 3 * scale
    chord = 8 * scale
    c_val = 5 * d
    return kc_spec(stem_zh=f'圆 $x^2 + y^2 = {r * r}$ 被直线 $3x + 4y - {c_val} = 0$ 所截得的弦长为：', stem_en=f'Find the chord length cut from $x^2 + y^2 = {r * r}$ by $3x + 4y - {c_val} = 0$:', correct_zh=f'${chord}$', correct_en=f'${chord}$', distractors_zh=[f'${chord // 2}$', f'${d}$', f'${2 * r}$'], distractors_en=[f'${chord // 2}$', f'${d}$', f'${2 * r}$'], explanation_zh=f'圆心 $(0,0)$ 到直线距离 $d = \\frac{{|{c_val}|}}{{\\sqrt{{3^2+4^2}}}} = {d}$，弦长 $= 2\\sqrt{{{r}^2 - {d}^2}} = {chord}$。', explanation_en=f'Distance from origin is $d = {c_val}/5 = {d}$, so chord length $= 2\\sqrt{{{r}^2 - {d}^2}} = {chord}$.', misc_codes=('hm_line_slope_undef', 'hm_conic_vieta_delta_miss', 'hm_conic_focus_ecc_err'))


def _hm_m8_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a, b, c = rng.choice([(5, 4, 3), (5, 3, 4), (10, 6, 8)])
    e = Fraction(c, a)
    return kc_spec(stem_zh=f'椭圆 $\\frac{{x^2}}{{{a * a}}} + \\frac{{y^2}}{{{b * b}}} = 1$ 的离心率 $e$ 与左、右焦点构成的焦点三角形 $\\triangle PF_1F_2$ 的周长分别是：', stem_en=f'For ellipse $\\frac{{x^2}}{{{a * a}}} + \\frac{{y^2}}{{{b * b}}} = 1$, find eccentricity $e$ and focal triangle $\\triangle PF_1F_2$ perimeter:', correct_zh=f'$e = {fmt_frac(e)}$，周长 ${2 * a + 2 * c}$', correct_en=f'$e = {fmt_frac(e)}$, perimeter ${2 * a + 2 * c}$', distractors_zh=[f'$e = {fmt_frac(Fraction(b, a))}$，周长 ${2 * a + 2 * c}$', f'$e = {fmt_frac(e)}$，周长 ${2 * a}$', f'$e = {fmt_frac(Fraction(c, b))}$，周长 ${2 * a + 2 * c}$'], distractors_en=[f'$e = {fmt_frac(Fraction(b, a))}$, perimeter ${2 * a + 2 * c}$', f'$e = {fmt_frac(e)}$, perimeter ${2 * a}$', f'$e = {fmt_frac(Fraction(c, b))}$, perimeter ${2 * a + 2 * c}$'], explanation_zh=f'$a={a}, b={b}, c=\\sqrt{{a^2-b^2}}={c}$，故 $e=\\frac{{c}}{{a}}={fmt_frac(e)}$；周长 $|PF_1|+|PF_2|+|F_1F_2| = 2a+2c = {2 * a + 2 * c}$。', explanation_en=f'$c=\\sqrt{{{a}^2-{b}^2}}={c}$, $e=c/a={fmt_frac(e)}$, and perimeter $=2a+2c={2 * a + 2 * c}$.', misc_codes=('hm_conic_focus_ecc_err', 'hm_conic_vieta_delta_miss', 'hm_line_slope_undef'))


def _hm_m8_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 4])
    b = rng.choice([3, 5])
    if a == b:
        b += 1
    slope = Fraction(b, a)
    return kc_spec(stem_zh=f'双曲线 $\\frac{{x^2}}{{{a * a}}} - \\frac{{y^2}}{{{b * b}}} = 1$ 的渐近线方程为：', stem_en=f'Asymptotes of the hyperbola $\\frac{{x^2}}{{{a * a}}} - \\frac{{y^2}}{{{b * b}}} = 1$:', correct_zh=f'$y = \\pm {fmt_frac(slope)}x$', correct_en=f'$y = \\pm {fmt_frac(slope)}x$', distractors_zh=[f'$y = \\pm {fmt_frac(Fraction(a, b))}x$', f'$y = \\pm \\frac{{{b * b}}}{{{a * a}}}x$', f'$y = \\pm \\frac{{{a * a}}}{{{b * b}}}x$'], distractors_en=[f'$y = \\pm {fmt_frac(Fraction(a, b))}x$', f'$y = \\pm \\frac{{{b * b}}}{{{a * a}}}x$', f'$y = \\pm \\frac{{{a * a}}}{{{b * b}}}x$'], explanation_zh=f'令双曲线右端为 $0$：$\\frac{{x^2}}{{{a * a}}} - \\frac{{y^2}}{{{b * b}}} = 0 \\implies y = \\pm {fmt_frac(slope)}x$。', explanation_en=f'Setting the right-hand side to $0$ yields $y = \\pm {fmt_frac(slope)}x$.', misc_codes=('hm_conic_focus_ecc_err', 'hm_line_slope_undef', 'hm_conic_vieta_delta_miss'))


def _hm_m8_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    p = rng.choice([2, 4, 6])
    x0 = rng.choice([3, 4, 5])
    dist = Fraction(2 * x0 + p, 2)
    return kc_spec(stem_zh=f'抛物线 $y^2 = {2 * p}x$ 上横坐标为 $x_0 = {x0}$ 的一点 $P$ 到其焦点 $F$ 的距离 $|PF|$ 为：', stem_en=f'Point $P$ on parabola $y^2 = {2 * p}x$ has $x_0 = {x0}$. Find focal distance $|PF|$:', correct_zh=f'${fmt_frac(dist)}$', correct_en=f'${fmt_frac(dist)}$', distractors_zh=[f'${x0 + p}$', f'${x0}$', f'${fmt_frac(Fraction(2 * x0 - p, 2))}$'], distractors_en=[f'${x0 + p}$', f'${x0}$', f'${fmt_frac(Fraction(2 * x0 - p, 2))}$'], explanation_zh=f'$2p = {2 * p} \\implies p = {p}$，准线 $x = -\\frac{{p}}{{2}}$，由焦半径公式 $|PF| = x_0 + \\frac{{p}}{{2}} = {fmt_frac(dist)}$。', explanation_en=f'Here $p = {p}$, so focal radius $|PF| = x_0 + p/2 = {fmt_frac(dist)}$.', misc_codes=('hm_conic_focus_ecc_err', 'hm_conic_vieta_delta_miss', 'hm_line_slope_undef'))


def _hm_m9_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a = rng.choice([1, 2])
    slope = 3 - a
    return kc_spec(stem_zh=f'曲线 $y = x^3 - {a}x$ 在点 $(1, {1 - a})$ 处的切线方程为：', stem_en=f'Find the tangent line to $y = x^3 - {a}x$ at $(1, {1 - a})$:', correct_zh=f'$y = {slope}x - 2$', correct_en=f'$y = {slope}x - 2$', distractors_zh=[f'$y = {slope}x + 2$', f'$y = {3 - 2 * a}x - 1$', f'$y = {slope + 1}x - 3$'], distractors_en=[f'$y = {slope}x + 2$', f'$y = {3 - 2 * a}x - 1$', f'$y = {slope + 1}x - 3$'], explanation_zh=f"求导 $y' = 3x^2 - {a}$，在 $x=1$ 处切线斜率 $k = 3 - {a} = {slope}$，点斜式得 $y - ({1 - a}) = {slope}(x-1)$，即 $y = {slope}x - 2$。", explanation_en=f"$y'(1) = 3(1)^2 - {a} = {slope}$; point-slope form yields $y = {slope}x - 2$.", misc_codes=('hm_tangent_point_vs_pass', 'hm_deriv_sign_not_checked', 'domain_boundary_omitted'))


def _hm_m9_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    return kc_spec(stem_zh=f"设函数 $f(x) = e^{{{k}x}} \\cdot x$，则其一阶导数 $f'(x)$ 等于：", stem_en=f'Differentiate $f(x) = x\\, e^{{{k}x}}$:', correct_zh=f'$({k}x + 1)e^{{{k}x}}$', correct_en=f'$({k}x + 1)e^{{{k}x}}$', distractors_zh=[f'${k}e^{{{k}x}}$', f'$(x + 1)e^{{{k}x}}$', f'$({k}x - 1)e^{{{k}x}}$'], distractors_en=[f'${k}e^{{{k}x}}$', f'$(x + 1)e^{{{k}x}}$', f'$({k}x - 1)e^{{{k}x}}$'], explanation_zh=f"由乘积与链式法则：$f'(x) = 1\\cdot e^{{{k}x}} + x\\cdot {k}e^{{{k}x}} = ({k}x + 1)e^{{{k}x}}$。", explanation_en=f'Product and chain rules yield $e^{{{k}x}} + {k}xe^{{{k}x}} = ({k}x+1)e^{{{k}x}}$.', misc_codes=('hm_tangent_point_vs_pass', 'hm_composite_inner_dom', 'hm_deriv_sign_not_checked'))


def _hm_m9_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a = rng.choice([1, 2, 3])
    min_val = -2 * a ** 3
    return kc_spec(stem_zh=f'函数 $f(x) = x^3 - {3 * a * a}x$ 的极小值点与极小值分别为：', stem_en=f'Find the local minimum point and value of $f(x) = x^3 - {3 * a * a}x$:', correct_zh=f'$x = {a}$，极小值 ${min_val}$', correct_en=f'$x = {a}$, local min ${min_val}$', distractors_zh=[f'$x = -{a}$，极小值 ${-min_val}$', f'$x = {a}$，极小值 ${-min_val}$', f'$x = 0$，极小值 $0$'], distractors_en=[f'$x = -{a}$, local min ${-min_val}$', f'$x = {a}$, local min ${-min_val}$', f'$x = 0$, local min $0$'], explanation_zh=f"$f'(x) = 3(x-{a})(x+{a})$，在 $x={a}$ 左侧 $f'<0$、右侧 $f'>0$，故 $x={a}$ 为极小值点，$f({a}) = {min_val}$。", explanation_en=f"$f'(x)=3(x-{a})(x+{a})$ changes from $-$ to $+$ at $x={a}$, giving local min $f({a})={min_val}$.", misc_codes=('hm_deriv_sign_not_checked', 'hm_monotone_interval_union', 'hm_tangent_point_vs_pass'))


def _hm_m9_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    c = rng.choice([3, 5, 7])
    return kc_spec(stem_zh=f'函数 $f(x) = x^3 - 3x + {c}$ 在闭区间 $[0, 2]$ 上的最大值与最小值分别是：', stem_en=f'Find the absolute maximum and minimum of $f(x) = x^3 - 3x + {c}$ on $[0, 2]$:', correct_zh=f'最大值 ${c + 2}$，最小值 ${c - 2}$', correct_en=f'max ${c + 2}$, min ${c - 2}$', distractors_zh=[f'最大值 ${c}$，最小值 ${c - 2}$', f'最大值 ${c + 2}$，最小值 ${c}$', f'最大值 ${c + 4}$，最小值 ${c - 2}$'], distractors_en=[f'max ${c}$, min ${c - 2}$', f'max ${c + 2}$, min ${c}$', f'max ${c + 4}$, min ${c - 2}$'], explanation_zh=f'驻点为 $x=1\\in[0,2]$，$f(0)={c}, f(1)={c - 2}, f(2)={c + 2}$，比较端点与极值点得最大 ${c + 2}$、最小 ${c - 2}$。', explanation_en=f'Comparing $f(0)={c}, f(1)={c - 2}, f(2)={c + 2}$ gives max ${c + 2}$ and min ${c - 2}$.', misc_codes=('hm_deriv_sign_not_checked', 'hm_am_gm_eq_unverified', 'hm_tangent_point_vs_pass'))


def _hm_m9_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    b = rng.choice([2, 4])
    h = b // 2
    min_poly = -(h * h)
    req_a = h * h
    return kc_spec(stem_zh=f'若不等式 $x^2 - {b}x + a \\ge 0$ 对任意 $x \\in [0, {b + 1}]$ 恒成立，则实数 $a$ 的最小值为：', stem_en=f'If $x^2 - {b}x + a \\ge 0$ holds for all $x \\in [0, {b + 1}]$, find the minimum possible value of $a$:', correct_zh=f'${req_a}$', correct_en=f'${req_a}$', distractors_zh=[f'$0$', f'${req_a + 1}$', f'${-req_a}$'], distractors_en=[f'$0$', f'${req_a + 1}$', f'${-req_a}$'], explanation_zh=f'分离参数得 $a \\ge -x^2 + {b}x$，右侧在 $x={h}\\in[0,{b + 1}]$ 处取得最大值 ${req_a}$，故 $a \\ge {req_a}$。', explanation_en=f'$a \\ge -x^2 + {b}x$, whose maximum on $[0,{b + 1}]$ is ${req_a}$ at $x={h}$.', misc_codes=('hm_deriv_sign_not_checked', 'hm_zero_thm_endpt_miss', 'hm_tangent_point_vs_pass'))


def _hm_m10_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n = rng.choice([4, 5])
    ans = math.factorial(n - 1) * 2
    return kc_spec(stem_zh=f'将 ${n}$ 名同学排成一排照相，要求甲、乙两名同学必须相邻，共有多少种不同的排法？', stem_en=f'In how many ways can ${n}$ students stand in a row if Alice and Bob must sit together?', correct_zh=f'${ans}$ 种', correct_en=f'${ans}$', distractors_zh=[f'${math.factorial(n - 1)}$ 种', f'${math.factorial(n)}$ 种', f'${math.factorial(n - 2) * 2}$ 种'], distractors_en=[f'${math.factorial(n - 1)}$', f'${math.factorial(n)}$', f'${math.factorial(n - 2) * 2}$'], explanation_zh=f'用捆绑法把甲乙视作 $1$ 个整体，与其余 ${n - 2}$ 人全排列有 $A_{{{n - 1}}}^{{{n - 1}}}={math.factorial(n - 1)}$ 种，再乘甲乙内部排列 $2$，共 ${ans}$ 种。', explanation_en=f'Bind Alice and Bob as one unit: $({n - 1})! \\times 2! = {ans}$.', misc_codes=('hm_comb_perm_order_err', 'hm_set_unique_violated', 'hm_binom_coeff_vs_term'))


def _hm_m10_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 4])
    const_term = 6 * a * a
    return kc_spec(stem_zh=f'二项式 $\\left(x + \\frac{{{a}}}{{x}}\\right)^4$ 展开式中的常数项为：', stem_en=f'Find the constant term in the expansion of $\\left(x + \\frac{{{a}}}{{x}}\\right)^4$:', correct_zh=f'${const_term}$', correct_en=f'${const_term}$', distractors_zh=[f'${4 * a}$', f'${6 * a}$', f'${a ** 4}$'], distractors_en=[f'${4 * a}$', f'${6 * a}$', f'${a ** 4}$'], explanation_zh=f'通项 $T_{{r+1}} = \\binom{{4}}{{r}} x^{{4-2r}} {a}^r$，令 $4-2r=0 \\implies r=2$，常数项为 $\\binom{{4}}{{2}}\\cdot {a}^2 = {const_term}$。', explanation_en=f'Setting $4-2r=0$ gives $r=2$, so constant term $= \\binom{{4}}{{2}}({a})^2 = {const_term}$.', misc_codes=('hm_binom_coeff_vs_term', 'hm_comb_perm_order_err', 'domain_boundary_omitted'))


def _hm_m10_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n = rng.choice([3, 4])
    denom = 2 ** n
    prob = Fraction(denom - 1, denom)
    return kc_spec(stem_zh=f'连续抛掷一枚质地均匀的硬币 ${n}$ 次，至少出现一次正面的概率为：', stem_en=f'A fair coin is tossed ${n}$ times. Probability of getting at least one heads:', correct_zh=f'${fmt_frac(prob)}$', correct_en=f'${fmt_frac(prob)}$', distractors_zh=[f'${fmt_frac(Fraction(1, denom))}$', f'${fmt_frac(Fraction(n, denom))}$', f'${fmt_frac(Fraction(1, 2))}$'], distractors_en=[f'${fmt_frac(Fraction(1, denom))}$', f'${fmt_frac(Fraction(n, denom))}$', f'${fmt_frac(Fraction(1, 2))}$'], explanation_zh=f'利用对立事件：全反面的概率为 $\\left(\\frac{{1}}{{2}}\\right)^{{{n}}} = \\frac{{1}}{{{denom}}}$，故至少一次正面的概率为 $1 - \\frac{{1}}{{{denom}}} = {fmt_frac(prob)}$。', explanation_en=f'Complement of all tails: $1 - (1/2)^{{{n}}} = {fmt_frac(prob)}$.', misc_codes=('hm_comb_perm_order_err', 'hm_empty_set_omitted', 'hm_binom_coeff_vs_term'))


def _hm_m10_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    p1, p2 = rng.choice([(Fraction(2, 5), Fraction(1, 2)), (Fraction(1, 3), Fraction(2, 5)), (Fraction(2, 5), Fraction(3, 4)), (Fraction(3, 5), Fraction(4, 5))])
    ans = 1 - (1 - p1) * (1 - p2)
    return kc_spec(stem_zh=f'甲、乙两人独立破译同一份密码，各自成功的概率分别为 ${fmt_frac(p1)}$ 和 ${fmt_frac(p2)}$，则密码被成功破译的概率为：', stem_en=f'Alice and Bob independently try to decode a message with probabilities ${fmt_frac(p1)}$ and ${fmt_frac(p2)}$. Probability at least one succeeds:', correct_zh=f'${fmt_frac(ans)}$', correct_en=f'${fmt_frac(ans)}$', distractors_zh=[f'${fmt_frac(p1 * p2)}$', f'${fmt_frac((1 - p1) * (1 - p2))}$', f'${fmt_frac(p1 + p2 - p1 * p2 * 2)}$'], distractors_en=[f'${fmt_frac(p1 * p2)}$', f'${fmt_frac((1 - p1) * (1 - p2))}$', f'${fmt_frac(p1 + p2 - p1 * p2 * 2)}$'], explanation_zh=f'均未破译的概率为 $(1-{fmt_frac(p1)})(1-{fmt_frac(p2)}) = {fmt_frac((1 - p1) * (1 - p2))}$，故至少一人破译的概率为 ${fmt_frac(ans)}$。', explanation_en=f'Neither succeeds with prob ${fmt_frac((1 - p1) * (1 - p2))}$, so at least one succeeds with prob ${fmt_frac(ans)}$.', misc_codes=('hm_comb_perm_order_err', 'hm_binom_coeff_vs_term', 'domain_boundary_omitted'))


def _hm_m10_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    pa, pab = rng.choice([(Fraction(3, 5), Fraction(1, 5)), (Fraction(3, 4), Fraction(1, 4)), (Fraction(2, 3), Fraction(1, 6)), (Fraction(4, 5), Fraction(1, 5))])
    pba = pab / pa
    return kc_spec(stem_zh=f'已知事件 $A, B$ 满足 $P(A) = {fmt_frac(pa)}$，$P(AB) = {fmt_frac(pab)}$，则条件概率 $P(B \\mid A)$ 等于：', stem_en=f'Given $P(A) = {fmt_frac(pa)}$ and $P(AB) = {fmt_frac(pab)}$, find $P(B \\mid A)$:', correct_zh=f'${fmt_frac(pba)}$', correct_en=f'${fmt_frac(pba)}$', distractors_zh=[f'${fmt_frac(pab * pa)}$', f'${fmt_frac(pa - pab)}$', f'${fmt_frac(pab)}$'], distractors_en=[f'${fmt_frac(pab * pa)}$', f'${fmt_frac(pa - pab)}$', f'${fmt_frac(pab)}$'], explanation_zh=f'由条件概率公式 $P(B\\mid A) = \\frac{{P(AB)}}{{P(A)}} = \\frac{{{fmt_frac(pab)}}}{{{fmt_frac(pa)}}} = {fmt_frac(pba)}$。', explanation_en=f'By definition, $P(B\\mid A) = P(AB)/P(A) = {fmt_frac(pba)}$.', misc_codes=('hm_comb_perm_order_err', 'converse_confusion', 'hm_binom_coeff_vs_term'))


def _hm_m2_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Piecewise function f(x) = x^2 (x <= 0), 2x + a (x > 0), solve f(x) = target
    a = rng.choice([1, 2, 3])
    target = rng.choice([4, 9])
    # x <= 0: x^2 = target -> x = -sqrt(target); x > 0: 2x + a = target -> x = (target - a)/2 > 0
    neg_root = -int(math.isqrt(target))
    pos_cand = Fraction(target - a, 2)
    return kc_spec(
        stem_zh=rf"已知分段函数 $f(x) = \begin{{cases}} x^2, & x \le 0 \\ 2x + {a}, & x > 0 \end{{cases}}$，若 $f(x) = {target}$，则满足条件的全部实数 $x$ 为：",
        stem_en=rf"Given piecewise $f(x) = x^2$ ($x\le 0$) and $2x+{a}$ ($x>0$), solve $f(x) = {target}$:",
        correct_zh=rf"$x = {neg_root}$ 或 $x = {fmt_frac(pos_cand)}$",
        correct_en=rf"$x = {neg_root}$ or $x = {fmt_frac(pos_cand)}$",
        distractors_zh=[
            rf"$x = {-neg_root}$ 或 $x = {neg_root}$ 或 $x = {fmt_frac(pos_cand)}$",
            rf"仅 $x = {fmt_frac(pos_cand)}$",
            rf"仅 $x = {-neg_root}$ 或 $x = {neg_root}$",
        ],
        distractors_en=[
            rf"$x = {-neg_root}$, ${neg_root}$, or ${fmt_frac(pos_cand)}$",
            rf"Only $x = {fmt_frac(pos_cand)}$",
            rf"Only $x = \pm {-neg_root}$",
        ],
        misc_codes=("hm_piecewise_branch_err", "domain_boundary_omitted", "hm_abs_neg_branch_drop"),
        explanation_zh=rf"必须逐段求解并回验区间：当 $x \le 0$ 时 $x^2={target}\implies x={neg_root}$（舍去正根 ${-neg_root}$）；当 $x>0$ 时 $2x+{a}={target}\implies x={fmt_frac(pos_cand)} > 0$（保留）。",
        explanation_en=rf"Verify branch domains: for $x\le 0$, $x^2={target}$ yields $x={neg_root}$ (reject $+{-neg_root}$); for $x>0$, $2x+{a}={target}$ yields $x={fmt_frac(pos_cand)}>0$.",
        steps_zh=(
            r"第1步（按分段条件拆支）：分 $x \le 0$ 与 $x > 0$ 两段分别列方程。",
            rf"第2步（各段求解并验范围）：$x\le 0$ 段得 $x={neg_root}$（舍去 ${-neg_root}>0$）；$x>0$ 段得 $x={fmt_frac(pos_cand)}>0$。",
            rf"第3步（合并合法解）：合集为 $x={neg_root}$ 或 $x={fmt_frac(pos_cand)}$。",
        ),
    )


def _hm_m5_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    c1 = rng.choice([2, 3])
    c2 = rng.choice([4, 5])
    return kc_spec(
        stem_zh=rf"已知 $\vec{{e}}_1, \vec{{e}}_2$ 是平面内一组**不共线**向量，若向量 $\vec{{a}} = {c1}\vec{{e}}_1 + {c2}\vec{{e}}_2$ 与 $\vec{{b}} = (m-1)\vec{{e}}_1 + {c2}\vec{{e}}_2$ 相等，且求平面向量基底正交分解 $(3, 4)$ 在标准正交基 $\vec{{i}}, \vec{{j}}$ 下的表示，则实数 $m$ 与基底表示分别是：",
        stem_en=rf"If $\vec{{e}}_1, \vec{{e}}_2$ are non-collinear and ${c1}\vec{{e}}_1 + {c2}\vec{{e}}_2 = (m-1)\vec{{e}}_1 + {c2}\vec{{e}}_2$, find $m$ and the orthogonal decomposition of $(3, 4)$:",
        correct_zh=rf"$m = {c1 + 1}$；$3\vec{{i}} + 4\vec{{j}}$",
        correct_en=rf"$m = {c1 + 1}$; $3\vec{{i}} + 4\vec{{j}}$",
        distractors_zh=[
            rf"$m = {c1}$；$3\vec{{i}} + 4\vec{{j}}$",
            rf"$m = {c1 + 1}$；$4\vec{{i}} + 3\vec{{j}}$",
            rf"$m$ 可取任意实数；$3\vec{{i}} + 4\vec{{j}}$",
        ],
        distractors_en=[
            rf"$m = {c1}$; $3\vec{{i}} + 4\vec{{j}}$",
            rf"$m = {c1 + 1}$; $4\vec{{i}} + 3\vec{{j}}$",
            rf"$m$ can be arbitrary; $3\vec{{i}} + 4\vec{{j}}$",
        ],
        misc_codes=("hm_vec_collinear_coord_err", "hm_vector_angle_origin", "converse_confusion"),
        explanation_zh=rf"由平面向量基本定理，不共线基底分解系数唯一：故 $m - 1 = {c1} \implies m = {c1 + 1}$；正交分解 $(3,4)$ 即 $3\vec{{i}} + 4\vec{{j}}$。",
        explanation_en=rf"By the Planar Vector Basis Theorem, coefficients on non-collinear vectors are unique: $m-1={c1} \implies m={c1 + 1}$.",
        steps_zh=(
            r"第1步（应用平面向量基本定理）：同一平面内任意向量在一组不共线基底下的分解系数唯一。",
            rf"第2步（比对基底系数）：令 $\vec{{e}}_1$ 系数相等得 $m - 1 = {c1} \implies m = {c1 + 1}$。",
            r"第3步（正交分解坐标对应）：$(3,4)$ 对应横纵正交基组合 $3\vec{i}+4\vec{j}$。",
        ),
    )


def _hm_m6_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Periodic sequence: a_1 = k, a_{n+1} = 1 / (1 - a_n) -> period 3: k, 1/(1-k), (k-1)/k, k
    k = rng.choice([2, 3, 4])
    a2 = Fraction(1, 1 - k)
    a3 = Fraction(k - 1, k)
    n_idx = rng.choice([2024, 2025, 2026])
    rem = n_idx % 3
    ans = k if rem == 1 else (a2 if rem == 2 else a3)
    ans_str = str(ans) if isinstance(ans, int) else fmt_frac(ans)
    d1 = fmt_frac(a2) if rem != 2 else str(k)
    d2 = fmt_frac(a3) if rem != 0 else str(k)
    d3 = str(k + 1)
    return kc_spec(
        stem_zh=rf"已知数列 $\{{a_n\}}$ 满足首项 $a_1 = {k}$ 及递推公式 $a_{{n+1}} = \frac{{1}}{{1 - a_n}}$，通过观察前几项的周期性，求第 ${n_idx}$ 项 $a_{{{n_idx}}}$ 的值：",
        stem_en=rf"A sequence satisfies $a_1 = {k}$ and $a_{{n+1}} = \frac{{1}}{{1 - a_n}}$. Find $a_{{{n_idx}}}$ by observing its period:",
        correct_zh=rf"$a_{{{n_idx}}} = {ans_str}$",
        correct_en=rf"$a_{{{n_idx}}} = {ans_str}$",
        distractors_zh=[
            rf"$a_{{{n_idx}}} = {d1}$",
            rf"$a_{{{n_idx}}} = {d2}$",
            rf"$a_{{{n_idx}}} = {d3}$",
        ],
        distractors_en=[
            rf"$a_{{{n_idx}}} = {d1}$",
            rf"$a_{{{n_idx}}} = {d2}$",
            rf"$a_{{{n_idx}}} = {d3}$",
        ],
        misc_codes=("hm_seq_n1_not_checked", "hm_arith_geom_index_err", "hm_geom_sum_q1_omitted"),
        explanation_zh=rf"依次算出 $a_1={k},\; a_2={fmt_frac(a2)},\; a_3={fmt_frac(a3)},\; a_4={k}=a_1$，发现周期 $T=3$。因为 ${n_idx} \equiv {rem} \pmod 3$，故 $a_{{{n_idx}}} = {ans_str}$。",
        explanation_en=rf"Terms repeat with period $T=3$: $a_1={k}, a_2={fmt_frac(a2)}, a_3={fmt_frac(a3)}, a_4={k}$; ${n_idx}\bmod 3 = {rem}$ gives ${ans_str}$.",
        steps_zh=(
            rf"第1步（计算前 4 项）：$a_1={k}$，$a_2={fmt_frac(a2)}$，$a_3={fmt_frac(a3)}$，$a_4={k}$。",
            r"第2步（确定递推周期）：因 $a_4 = a_1$，数列周期为 $T = 3$。",
            rf"第3步（求余定值）：${n_idx} \bmod 3 = {rem}$，对应周期内第 {'3' if rem == 0 else str(rem)} 项为「${ans_str}$」。",
        ),
    )


def _hm_m10_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([3, 4, 5])
    b = rng.choice([2, 3, 4])
    c = rng.choice([2, 3])
    total_way = a + b
    step_way = a * c
    return kc_spec(
        stem_zh=rf"从甲地到乙地有 ${a}$ 条公路和 ${b}$ 条铁路；从乙地到丙地有 ${c}$ 条航线。则「从甲地直接到乙地」以及「经乙地从甲地到丙地」的不同走法种数分别是：",
        stem_en=rf"There are ${a}$ highways and ${b}$ railways from A to B, and ${c}$ flights from B to C. Count routes A$\to$B and A$\to$B$\to$C:",
        correct_zh=rf"${total_way}$ 种；${step_way + b * c}$ 种",
        correct_en=rf"${total_way}$ ways; ${step_way + b * c}$ ways",
        distractors_zh=[
            rf"${a * b}$ 种；${total_way + c}$ 种",
            rf"${total_way}$ 种；${total_way + c}$ 种",
            rf"${a * b}$ 种；${step_way + b * c}$ 种",
        ],
        distractors_en=[
            rf"${a * b}$ ways; ${total_way + c}$ ways",
            rf"${total_way}$ ways; ${total_way + c}$ ways",
            rf"${a * b}$ ways; ${step_way + b * c}$ ways",
        ],
        misc_codes=("hm_comb_perm_order_err", "hm_binom_coeff_vs_term", "hm_empty_set_omitted"),
        explanation_zh=rf"甲 $\to$ 乙属两类互斥方式（分类加法）：${a}+{b}={total_way}$ 种；甲 $\to$ 乙 $\to$ 丙分两步完成（分步乘法）：$({a}+{b})\times {c} = {step_way + b * c}$ 种。",
        explanation_en=rf"A$\to$B uses addition rule (${a}+{b}={total_way}$); A$\to$B$\to$C uses multiplication rule (${total_way}\times {c}={step_way + b * c}$).",
        steps_zh=(
            rf"第1步（判别分类加法）：甲直接到乙可走公路或铁路，任选一类即可完成，用加法 ${a}+{b}={total_way}$。",
            rf"第2步（判别分步乘法）：甲到丙必须先甲$\to$乙、再乙$\to$丙两步都完成，用乘法 $({a}+{b})\times {c}$。",
            rf"第3步（核对结果）：分别为「${total_way}$ 种；${step_way + b * c}$ 种」。",
        ),
    )


def _hm_u01_t02_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    if unseen:
        return kc_spec(
            stem_zh=rf"已知含参子集关系 $B \subseteq A$，其中集合 $A = \{{x \mid x^2 - {k * k} = 0\}}$，集合 $B = \{{x \mid mx - 2 = 0\}}$，则实数 $m$ 的所有可能取值构成的集合元素个数为：",
            stem_en=rf"Let $A = \{{x \mid x^2 - {k * k} = 0\}}$ and $B = \{{x \mid mx - 2 = 0\}}$. If $B \subseteq A$, how many real values of $m$ satisfy this?",
            correct_zh="$3$ 个",
            correct_en="$3$ values",
            distractors_zh=[
                rf"$2$ 个",
                "$1$ 个",
                rf"$4$ 个",
            ],
            distractors_en=[
                rf"$2$ values",
                "$1$ value",
                rf"$4$ values",
            ],
            misc_codes=("hm_empty_set_omitted", "hm_ineq_endpt_eq_err", "hm_set_unique_violated"),
            explanation_zh=rf"$A=\{{-{k},{k}\}}$。当 $B=\emptyset$ 时 $m=0$ 满足 $\emptyset\subseteq A$；当 $B\neq\emptyset$ 时 $\frac{{2}}{{m}}=\pm {k}\implies m=\pm\frac{{2}}{{{k}}}$，共 $3$ 个。",
            explanation_en=rf"$B=\emptyset$ gives $m=0$, and $2/m=\pm {k}$ gives $m=\pm 2/{k}$, totaling $3$ values.",
            steps_zh=(
                "第1步（先验空集情形）：令 $m=0$ 得 $B=\\emptyset$，空集是任何集合的子集。",
                rf"第2步（再求非空端点）：当 $m\neq 0$ 时 $\frac{{2}}{{m}}\in\{{-{k},{k}\}}$，解得 $m=\pm\frac{{2}}{{{k}}}$。",
                "第3步（合并计数）：共有 $3$ 个合法实数 $m$。",
            ),
        )
    a = rng.choice([3, 4, 5])
    return kc_spec(
        stem_zh=rf"已知闭区间集合 $A = [-2, {a}]$，含参集合 $B = [a, 2a - 1]$，若 $B \subseteq A$，则实数 $a$ 的取值范围是：",
        stem_en=rf"Given $A = [-2, {a}]$ and $B = [a, 2a - 1]$, find the real range of $a$ such that $B \subseteq A$:",
        correct_zh=rf"$(-\infty, {Fraction(a + 1, 2).numerator if (a + 1) % 2 == 0 else fmt_frac(Fraction(a + 1, 2))}]$",
        correct_en=rf"$(-\infty, {Fraction(a + 1, 2).numerator if (a + 1) % 2 == 0 else fmt_frac(Fraction(a + 1, 2))}]$",
        distractors_zh=[
            rf"$[-2, {Fraction(a + 1, 2).numerator if (a + 1) % 2 == 0 else fmt_frac(Fraction(a + 1, 2))}]$",
            rf"$(-2, {Fraction(a + 1, 2).numerator if (a + 1) % 2 == 0 else fmt_frac(Fraction(a + 1, 2))})$",
            rf"$[1, {Fraction(a + 1, 2).numerator if (a + 1) % 2 == 0 else fmt_frac(Fraction(a + 1, 2))}]$",
        ],
        distractors_en=[
            rf"$[-2, {Fraction(a + 1, 2).numerator if (a + 1) % 2 == 0 else fmt_frac(Fraction(a + 1, 2))}]$",
            rf"$(-2, {Fraction(a + 1, 2).numerator if (a + 1) % 2 == 0 else fmt_frac(Fraction(a + 1, 2))})$",
            rf"$[1, {Fraction(a + 1, 2).numerator if (a + 1) % 2 == 0 else fmt_frac(Fraction(a + 1, 2))}]$",
        ],
        misc_codes=("hm_empty_set_omitted", "hm_ineq_endpt_eq_err", "hm_set_unique_violated"),
        explanation_zh=rf"先分 $B=\emptyset$：$a > 2a-1 \implies a < 1$ 满足；再分 $B\neq\emptyset$：$1 \le a$ 且 $-2 \le a,\; 2a-1 \le {a} \implies 1 \le a \le {fmt_frac(Fraction(a + 1, 2))}$。取并集得 $(-\infty, {fmt_frac(Fraction(a + 1, 2))}]$。",
        explanation_en=rf"$B=\emptyset$ gives $a<1$; non-empty $B$ gives $1 \le a \le {fmt_frac(Fraction(a + 1, 2))}$. Union is $(-\infty, {fmt_frac(Fraction(a + 1, 2))}]$.",
        steps_zh=(
            "第1步（讨论 $B=\\emptyset$）：由左端点大于右端点 $a > 2a-1$ 得 $a < 1$。",
            rf"第2步（讨论 $B\neq\emptyset$）：联立 $a \ge 1, a \ge -2, 2a-1 \le {a}$ 得 $1 \le a \le {fmt_frac(Fraction(a + 1, 2))}$。",
            rf"第3步（合并区间）：两支并集为 $(-\infty, {fmt_frac(Fraction(a + 1, 2))}]$。",
        ),
    )


def _hm_u01_t04_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r = rng.choice([2, 3, 4])
    if unseen:
        return kc_spec(
            stem_zh=rf"已知命题 $p$: $x \in (1, {r + 1})$，$q$: $x \in (0, {r + 3})$，根据集合“小推大”原则，则 $q$ 是 $p$ 的：",
            stem_en=rf"Given $p: x \in (1, {r + 1})$ and $q: x \in (0, {r + 3})$, by set inclusion, $q$ is a ______ condition for $p$:",
            correct_zh="必要不充分条件",
            correct_en="Necessary but not sufficient",
            distractors_zh=["充分不必要条件", "充要条件", "既不充分也不必要条件"],
            distractors_en=["Sufficient but not necessary", "Necessary and sufficient", "Neither sufficient nor necessary"],
            misc_codes=("converse_confusion", "hm_empty_set_omitted", "hm_ineq_endpt_eq_err"),
            explanation_zh=rf"对应集合 $P=(1,{r+1}) \subsetneq Q=(0,{r+3})$，由“小集合推大集合”得 $p \Rightarrow q$ 而 $q \not\Rightarrow p$，故 $q$ 是 $p$ 的必要不充分条件。",
            explanation_en=r"Since $P \subsetneq Q$, $p \implies q$ but $q \not\implies p$, so $q$ is necessary but not sufficient for $p$.",
            steps_zh=(
                rf"第1步（确定集合包含）：$P=(1,{r+1})$ 真包含于 $Q=(0,{r+3})$。",
                "第2步（应用小推大）：箭头从 $P$ 指向 $Q$，即 $p \\Rightarrow q$。",
                "第3步（判别箭尾箭头）：问题问 $q$ 是 $p$ 的什么条件，故为必要不充分条件。",
            ),
        )
    return kc_spec(
        stem_zh=rf"设实数 $x$ 满足命题 $p$: $1 < x < {r + 1}$ 与命题 $q$: $0 < x < {r + 2}$，则“$p$ 是 $q$ 的什么条件”：",
        stem_en=rf"Let $p: 1 < x < {r + 1}$ and $q: 0 < x < {r + 2}$. What condition is $p$ for $q$?",
        correct_zh="充分不必要条件",
        correct_en="Sufficient but not necessary",
        distractors_zh=["必要不充分条件", "充要条件", "既不充分也不必要条件"],
        distractors_en=["Necessary but not sufficient", "Necessary and sufficient", "Neither sufficient nor necessary"],
        misc_codes=("converse_confusion", "hm_empty_set_omitted", "hm_ineq_endpt_eq_err"),
        explanation_zh=rf"命题 $p$ 对应小集合 $P=(1, {r + 1})$，$q$ 对应大集合 $Q=(0, {r + 2})$，因 $P \subsetneq Q$，小推大得 $p \Rightarrow q$ 且反推不成立，故 $p$ 是 $q$ 的充分不必要条件。",
        explanation_en=rf"Since $P=(1,{r+1}) \subsetneq Q=(0,{r+2})$, $p \implies q$ strictly, so $p$ is sufficient but not necessary.",
        steps_zh=(
            rf"第1步（集合化）：$P=(1,{r+1})$，$Q=(0,{r+2})$。",
            "第2步（小推大）：$P \\subsetneq Q \\implies (p \\Rightarrow q)$。",
            "第3步（下结论）：$p$ 是 $q$ 的充分不必要条件。",
        ),
    )


def _hm_u01_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice([2, 3, 4])
        c = rng.choice([4, 9, 16])
        r = int(math.isqrt(c))
        ans = 2 * r + a
        return kc_spec(
            stem_zh=rf"已知 $x > {a}$，利用配凑定积与基本不等式求 $y = x + \frac{{{c}}}{{x - {a}}}$ 的最小值（验证取等条件）：",
            stem_en=rf"For $x > {a}$, find the minimum of $y = x + \frac{{{c}}}{{x - {a}}}$ by AM-GM:",
            correct_zh=rf"${ans}$",
            correct_en=rf"${ans}$",
            distractors_zh=[
                rf"${2 * r}$",
                rf"${ans + 2}$",
                rf"${ans + 4}$",
            ],
            distractors_en=[
                rf"${2 * r}$",
                rf"${ans + 2}$",
                rf"${ans + 4}$",
            ],
            misc_codes=("hm_am_gm_eq_unverified", "hm_am_gm_sign_neg_miss", "domain_boundary_omitted"),
            explanation_zh=rf"配凑定积：$y = (x - {a}) + \frac{{{c}}}{{x - {a}}} + {a} \ge 2\sqrt{{{c}}} + {a} = {ans}$，当且仅当 $x - {a} = {r} \implies x = {a + r} > {a}$ 时取等。",
            explanation_en=rf"Write $(x-{a}) + \frac{{{c}}}{{x-{a}}} + {a} \ge 2\sqrt{{{c}}} + {a} = {ans}$, achieved at $x={a + r}>{a}$.",
            steps_zh=(
                rf"第1步（配凑定积）：写为 $(x - {a}) + \frac{{{c}}}{{x - {a}}} + {a}$。",
                rf"第2步（用均值不等式）：$2\sqrt{{{c}}} + {a} = {ans}$。",
                rf"第3步（验取等）：$x = {a + r} > {a}$ 合法可达。",
            ),
        )
    s = rng.choice([6, 8, 10])
    ans = Fraction(s * s, 4)
    return kc_spec(
        stem_zh=rf"已知正实数 $x, y > 0$ 且满足和定条件 $x + y = {s}$，则乘积 $xy$ 的最大值及取等条件是：",
        stem_en=rf"For positive reals $x, y > 0$ with $x + y = {s}$, find the maximum of $xy$ and equality condition:",
        correct_zh=rf"${fmt_frac(ans)}$",
        correct_en=rf"${fmt_frac(ans)}$",
        distractors_zh=[
            rf"${s * s}$",
            rf"${s * s // 2}$",
            rf"${ans - 1}$",
        ],
        distractors_en=[
            rf"${s * s}$",
            rf"${s * s // 2}$",
            rf"${ans - 1}$",
        ],
        misc_codes=("hm_am_gm_eq_unverified", "hm_am_gm_sign_neg_miss", "domain_boundary_omitted"),
        explanation_zh=rf"和定积最大：由 $xy \le \left(\frac{{x+y}}{{2}}\right)^2 = \left(\frac{{{s}}}{{2}}\right)^2 = {fmt_frac(ans)}$，当 $x=y={s // 2}>0$ 时取等。",
        explanation_en=rf"By AM-GM, $xy \le ((x+y)/2)^2 = {fmt_frac(ans)}$ when $x=y={s // 2}$.",
        steps_zh=(
            "第1步（验一正）：$x>0, y>0$ 满足正数前提。",
            rf"第2步（求最值）：$xy \le ({s}/2)^2 = {fmt_frac(ans)}$。",
            rf"第3步（验三相等）：$x=y={s // 2}$ 满足和为 ${s}$。",
        ),
    )


def _hm_u02_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([1, 2, 3])
    b = a + rng.choice([2, 3, 4])
    if unseen:
        return kc_spec(
            stem_zh=rf"求含零次幂与偶次根式的函数 $g(x) = \frac{{\sqrt{{{b} - x}}}}{{(x - {a})^0}}$ 的规范定义域：",
            stem_en=rf"Find the domain of $g(x) = \frac{{\sqrt{{{b} - x}}}}{{(x - {a})^0}}$ in interval notation:",
            correct_zh=rf"$(-\infty, {a}) \cup ({a}, {b}]$",
            correct_en=rf"$(-\infty, {a}) \cup ({a}, {b}]$",
            distractors_zh=[
                rf"$(-\infty, {b}]$",
                rf"$(-\infty, {a}) \cup ({a}, {b})$",
                rf"$[{a}, {b}]$",
            ],
            distractors_en=[
                rf"$(-\infty, {b}]$",
                rf"$(-\infty, {a}) \cup ({a}, {b})$",
                rf"$[{a}, {b}]$",
            ],
            misc_codes=("domain_boundary_omitted", "hm_ineq_endpt_eq_err", "hm_frac_ineq_cross_mul"),
            explanation_zh=rf"偶次根式要求 ${b} - x \ge 0 \implies x \le {b}$，零次幂底数要求 $x - {a} \neq 0 \implies x \neq {a}$，联立得 $(-\infty, {a}) \cup ({a}, {b}]$。",
            explanation_en=rf"Require ${b} - x \ge 0$ and $x - {a} \neq 0$, giving $(-\infty, {a}) \cup ({a}, {b}]$.",
            steps_zh=(
                rf"第1步（列不等式组）：${b}-x\ge 0$ 且 $x-{a}\neq 0$。",
                rf"第2步（数轴挖孔）：从 $(-\infty, {b}]$ 中挖去 $x={a}$。",
                rf"第3步（规范写区间）：$(-\infty, {a}) \cup ({a}, {b}]$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"复合根式分式函数 $f(x) = \frac{{\sqrt{{x - {a}}}}}{{x - {b}}}$ 的规范定义域区间写法为：",
        stem_en=rf"Find the domain of $f(x) = \frac{{\sqrt{{x - {a}}}}}{{x - {b}}}$:",
        correct_zh=rf"$[{a}, {b}) \cup ({b}, +\infty)$",
        correct_en=rf"$[{a}, {b}) \cup ({b}, +\infty)$",
        distractors_zh=[
            rf"$({a}, {b}) \cup ({b}, +\infty)$",
            rf"$[{a}, +\infty)$",
            rf"$[{a}, {b})$",
        ],
        distractors_en=[
            rf"$({a}, {b}) \cup ({b}, +\infty)$",
            rf"$[{a}, +\infty)$",
            rf"$[{a}, {b})$",
        ],
        misc_codes=("domain_boundary_omitted", "hm_ineq_endpt_eq_err", "hm_frac_ineq_cross_mul"),
        explanation_zh=rf"联立 $x - {a} \ge 0$ 与分母 $x - {b} \neq 0$，得 $[{a}, {b}) \cup ({b}, +\infty)$（端点 ${a}$ 为闭区间，${b}$ 处挖空）。",
        explanation_en=rf"$x \ge {a}$ and $x \neq {b}$ yields $[{a}, {b}) \cup ({b}, +\infty)$.",
        steps_zh=(
            rf"第1步（定根式）：$x - {a} \ge 0 \implies x \ge {a}$。",
            rf"第2步（定分母）：$x - {b} \neq 0 \implies x \neq {b}$。",
            rf"第3步（区间并集）：$[{a}, {b}) \cup ({b}, +\infty)$。",
        ),
    )


def _hm_u02_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    if unseen:
        return kc_spec(
            stem_zh=rf"用定义法证明 $f(x) = x + \frac{{{k}}}{{x}}$ 在 $({k}, +\infty)$ 上单调递增时，对任意 $x_1 > x_2 > {k}$，作差变形 $f(x_1) - f(x_2)$ 因式分解后应化为：",
            stem_en=rf"Using the definition to prove $f(x) = x + \frac{{{k}}}{{x}}$ increases on $({k}, +\infty)$ for $x_1 > x_2 > {k}$, factor $f(x_1) - f(x_2)$ as:",
            correct_zh=rf"$\frac{{(x_1 - x_2)(x_1 x_2 - {k})}}{{x_1 x_2}}$",
            correct_en=rf"$\frac{{(x_1 - x_2)(x_1 x_2 - {k})}}{{x_1 x_2}}$",
            distractors_zh=[
                rf"$\frac{{(x_1 - x_2)(x_1 x_2 + {k})}}{{x_1 x_2}}$",
                rf"$\frac{{(x_1 + x_2)(x_1 x_2 - {k})}}{{x_1 x_2}}$",
                rf"$\frac{{(x_2 - x_1)(x_1 x_2 - {k})}}{{x_1 x_2}}$",
            ],
            distractors_en=[
                rf"$\frac{{(x_1 - x_2)(x_1 x_2 + {k})}}{{x_1 x_2}}$",
                rf"$\frac{{(x_1 + x_2)(x_1 x_2 - {k})}}{{x_1 x_2}}$",
                rf"$\frac{{(x_2 - x_1)(x_1 x_2 - {k})}}{{x_1 x_2}}$",
            ],
            misc_codes=("hm_monotone_interval_union", "hm_frac_ineq_cross_mul", "domain_boundary_omitted"),
            explanation_zh=rf"$f(x_1)-f(x_2)=(x_1-x_2)+\frac{{{k}(x_2-x_1)}}{{x_1 x_2}}=\frac{{(x_1-x_2)(x_1 x_2-{k})}}{{x_1 x_2}}$，各因式正负一目了然。",
            explanation_en=rf"$f(x_1)-f(x_2)=\frac{{(x_1-x_2)(x_1 x_2-{k})}}{{x_1 x_2}}$.",
            steps_zh=(
                "第1步（取值）：任取 $x_1 > x_2 > \\sqrt{k}$。",
                rf"第2步（作差通分因式分解）：化为 $\frac{{(x_1 - x_2)(x_1 x_2 - {k})}}{{x_1 x_2}}$。",
                "第3步（定号下结论）：各因子均正，故单调递增。",
            ),
        )
    return kc_spec(
        stem_zh=rf"按照定义法证明函数 $f(x) = \frac{{{k}}}{{x}}$ 在区间 $(-\infty, 0)$ 与 $(0, +\infty)$ 上的单调性，下列步骤与结论完全规范的是：",
        stem_en=rf"Which statement correctly describes the definition-based monotonicity proof and conclusion for $f(x) = \frac{{{k}}}{{x}}$?",
        correct_zh="取值→作差变形→定号→下结论；在 $(-\\infty, 0)$ 和 $(0, +\\infty)$ 上分别递减",
        correct_en="Pick points, take difference, determine sign, conclude decreasing on $(-\\infty, 0)$ and $(0, +\\infty)$ separately",
        distractors_zh=[
            "在 $(-\\infty, 0) \\cup (0, +\\infty)$ 上单调递减",
            "只检验端点 $x=1$ 与 $x=2$ 的函数值大小即可证明",
            "只需验证分子符号，不必通分管分母 $x_1 x_2$ 的符号",
        ],
        distractors_en=[
            "Decreasing on $(-\\infty, 0) \\cup (0, +\\infty)$",
            "Checking two sample points suffices",
            "Only numerator sign matters without $x_1 x_2$",
        ],
        misc_codes=("hm_monotone_interval_union", "hm_frac_ineq_cross_mul", "domain_boundary_omitted"),
        explanation_zh=rf"定义法四步曲为“取值→作差变形→定号→下结论”；由于 $f(-1)=-{k} < f(1)={k}$，两断开递减区间严禁使用 $\\cup$ 连接，须用“和”或逗号隔开。",
        explanation_en="Follow the 4-step proof and never join disconnected monotone intervals with union.",
        steps_zh=(
            "第1步（明确四步曲）：取值、作差变形、定号、下结论。",
            rf"第2步（作差定号）：$f(x_1)-f(x_2)=\frac{{{k}(x_2-x_1)}}{{x_1 x_2}}$。",
            "第3步（禁用并集符号）：分别在 $(-\\infty, 0)$ 和 $(0, +\\infty)$ 上单调递减。",
        ),
    )


def _hm_u02_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    b = rng.choice([4, 6, 8])
    if unseen:
        return kc_spec(
            stem_zh=rf"已知复合函数 $f(2x - 1)$ 的定义域为 $[1, {b // 2 + 1}]$，利用“同括号等范围”两步法求原函数 $f(x)$ 的定义域：",
            stem_en=rf"If $f(2x - 1)$ has domain $[1, {b // 2 + 1}]$, find the domain of $f(x)$:",
            correct_zh=rf"$[1, {b + 1}]$",
            correct_en=rf"$[1, {b + 1}]$",
            distractors_zh=[
                rf"$[1, {b // 2 + 1}]$",
                rf"$[0, {b // 2}]$",
                rf"$[1, {b}]$",
            ],
            distractors_en=[
                rf"$[1, {b // 2 + 1}]$",
                rf"$[0, {b // 2}]$",
                rf"$[1, {b}]$",
            ],
            misc_codes=("hm_composite_inner_dom", "domain_boundary_omitted", "hm_ineq_endpt_eq_err"),
            explanation_zh=rf"定义域永远指自变量 $x$ 的范围：由 $1 \le x \le {b // 2 + 1}$ 算出内层 $2x-1 \in [1, {b + 1}]$，即 $f$ 括号内的统一取值范围为 $[1, {b + 1}]$。",
            explanation_en=rf"Since $x \in [1, {b // 2 + 1}]$, the inner argument $2x-1$ spans $[1, {b + 1}]$, which is the domain of $f$.",
            steps_zh=(
                rf"第1步（定 $x$ 范围）：$1 \le x \le {b // 2 + 1}$。",
                rf"第2步（算内层值域）：$1 \le 2x - 1 \le {b + 1}$。",
                rf"第3步（同括号迁移）：$f(x)$ 定义域为 $[1, {b + 1}]$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"已知函数 $f(x)$ 的定义域为 $[0, {b}]$，则函数 $y = f(x + 1)$ 的定义域是：",
        stem_en=rf"Given the domain of $f(x)$ is $[0, {b}]$, find the domain of $y = f(x + 1)$:",
        correct_zh=rf"$[-1, {b - 1}]$",
        correct_en=rf"$[-1, {b - 1}]$",
        distractors_zh=[
            rf"$[1, {b + 1}]$",
            rf"$[0, {b}]$",
            rf"$[-1, {b}]$",
        ],
        distractors_en=[
            rf"$[1, {b + 1}]$",
            rf"$[0, {b}]$",
            rf"$[-1, {b}]$",
        ],
        misc_codes=("hm_composite_inner_dom", "domain_boundary_omitted", "hm_ineq_endpt_eq_err"),
        explanation_zh=rf"令同一对应法则括号内的式子落在 $[0, {b}]$ 内：由 $0 \le x + 1 \le {b}$ 解得 $-1 \le x \le {b - 1}$。",
        explanation_en=rf"Require $0 \le x + 1 \le {b}$, giving $-1 \le x \le {b - 1}$.",
        steps_zh=(
            rf"第1步（套外层界）：令 $0 \le x + 1 \le {b}$。",
            rf"第2步（解新自变量）：各端减 $1$ 得 $-1 \le x \le {b - 1}$。",
            rf"第3步（写出区间）：$[-1, {b - 1}]$。",
        ),
    )


def _hm_u03_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    p, q = rng.choice([(2, 3), (2, 5), (3, 5), (3, 7)])
    if unseen:
        return kc_spec(
            stem_zh=rf"利用换底公式计算连乘消元式 $\log_2 3 \cdot \log_3 5 \cdot \log_5 {2 ** p}$ 的精确值为：",
            stem_en=rf"Use the change-of-base formula to evaluate $\log_2 3 \cdot \log_3 5 \cdot \log_5 {2 ** p}$:",
            correct_zh=rf"${p}$",
            correct_en=rf"${p}$",
            distractors_zh=[rf"${2 ** p}$", rf"$\frac{{1}}{{{p}}}$", rf"${p + 1}$"],
            distractors_en=[rf"${2 ** p}$", rf"$\frac{{1}}{{{p}}}$", rf"${p + 1}$"],
            misc_codes=("hm_log_change_base_err", "hm_log_sum_as_prod_err", "hm_log_arg_domain_drop"),
            explanation_zh=rf"换底为自然对数连乘消元：$\frac{{\ln 3}}{{\ln 2}}\cdot\frac{{\ln 5}}{{\ln 3}}\cdot\frac{{\ln 2^{{{p}}}}}{{\ln 5}} = \log_2 2^{{{p}}} = {p}$。",
            explanation_en=rf"Telescoping via change of base gives $\log_2 2^{{{p}}} = {p}$.",
            steps_zh=(
                "第1步（统一换底）：全部改写为 $\\frac{\\ln b}{\\ln a}$。",
                "第2步（约分消元）：中间项 $\\ln 3, \\ln 5$ 消去，剩 $\\log_2 2^p$。",
                rf"第3步（求值）：结果为 ${p}$。",
            ),
        )
    ans = Fraction(q, p)
    return kc_spec(
        stem_zh=rf"利用对数换底公式推论 $\log_{{a^m}} b^n = \frac{{n}}{{m}}\log_a b$，计算 $\log_{{2^{{{p}}}}} 3^{{{q}}} \cdot \log_3 2$ 的值为：",
        stem_en=rf"Evaluate $\log_{{2^{{{p}}}}} 3^{{{q}}} \cdot \log_3 2$ using the change-of-base formula:",
        correct_zh=rf"${fmt_frac(ans)}$",
        correct_en=rf"${fmt_frac(ans)}$",
        distractors_zh=[
            rf"${fmt_frac(Fraction(p, q))}$",
            rf"${p * q}$",
            rf"${q - p}$",
        ],
        distractors_en=[
            rf"${fmt_frac(Fraction(p, q))}$",
            rf"${p * q}$",
            rf"${q - p}$",
        ],
        misc_codes=("hm_log_change_base_err", "hm_log_sum_as_prod_err", "hm_log_arg_domain_drop"),
        explanation_zh=rf"$\log_{{2^{{{p}}}}} 3^{{{q}}} = \frac{{{q}}}{{{p}}}\log_2 3$，乘以 $\log_3 2 = \frac{{1}}{{\log_2 3}}$ 后相消得 ${fmt_frac(ans)}$。",
        explanation_en=rf"$\frac{{{q}}}{{{p}}}\log_2 3 \cdot \log_3 2 = {fmt_frac(ans)}$.",
        steps_zh=(
            rf"第1步（提指数）：$\log_{{2^{{{p}}}}} 3^{{{q}}} = \frac{{{q}}}{{{p}}}\log_2 3$。",
            "第2步（互倒消元）：$\\log_2 3 \\cdot \\log_3 2 = 1$。",
            rf"第3步（得结果）：${fmt_frac(ans)}$。",
        ),
    )


def _hm_u03_t05_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    if unseen:
        return kc_spec(
            stem_zh=rf"函数 $f(x) = \log_a(x - {k}) + 2$（$a > 0$ 且 $a \neq 1$）的定义域及图像恒过的定点分别为：",
            stem_en=rf"Find the domain and fixed point of $f(x) = \log_a(x - {k}) + 2$ ($a > 0, a \neq 1$):",
            correct_zh=rf"$({k}, +\infty)$，定点 $({k + 1}, 2)$",
            correct_en=rf"$({k}, +\infty)$, fixed point $({k + 1}, 2)$",
            distractors_zh=[
                rf"$[{k}, +\infty)$，定点 $({k + 1}, 2)$",
                rf"$({k}, +\infty)$，定点 $({k}, 2)$",
                r"$(0, +\infty)$，定点 $(1, 0)$",
            ],
            distractors_en=[
                rf"$[{k}, +\infty)$, fixed point $({k + 1}, 2)$",
                rf"$({k}, +\infty)$, fixed point $({k}, 2)$",
                r"$(0, +\infty)$, fixed point $(1, 0)$",
            ],
            misc_codes=("hm_log_arg_domain_drop", "hm_exp_base_mono_swap", "domain_boundary_omitted"),
            explanation_zh=rf"真数严格大于零：$x - {k} > 0 \implies x > {k}$；令真数等于 $1$ 即 $x - {k} = 1 \implies x = {k + 1}$，此时 $f({k + 1}) = 0 + 2 = 2$。",
            explanation_en=rf"Argument $x - {k} > 0$ gives $({k}, +\infty)$; setting $x - {k} = 1$ gives $({k + 1}, 2)$.",
            steps_zh=(
                rf"第1步（定定义域）：真数 $x - {k} > 0$（开区间）。",
                rf"第2步（令真数为 $1$）：$x = {k + 1}$ 时对数项归零。",
                rf"第3步（求定点纵坐标）：$y = 0 + 2 = 2$，定点 $({k + 1}, 2)$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"已知对数型函数 $y = \log_{{a - 1}}(x - {k})$ 有意义且恒过定点，则底数 $a$ 的限制条件与定点坐标分别是：",
        stem_en=rf"For $y = \log_{{a - 1}}(x - {k})$, find the constraint on base $a$ and the fixed point:",
        correct_zh=rf"$a > 1$ 且 $a \neq 2$，定点 $({k + 1}, 0)$",
        correct_en=rf"$a > 1$ and $a \neq 2$, fixed point $({k + 1}, 0)$",
        distractors_zh=[
            rf"$a > 1$，定点 $({k + 1}, 0)$",
            rf"$a > 0$ 且 $a \neq 1$，定点 $({k}, 1)$",
            r"$a > 1$ 且 $a \neq 2$，定点 $(1, 0)$",
        ],
        distractors_en=[
            rf"$a > 1$, fixed point $({k + 1}, 0)$",
            rf"$a > 0$ and $a \neq 1$, fixed point $({k}, 1)$",
            r"$a > 1$ and $a \neq 2$, fixed point $(1, 0)$",
        ],
        misc_codes=("hm_log_arg_domain_drop", "hm_exp_base_mono_swap", "domain_boundary_omitted"),
        explanation_zh=rf"对数底数满足 $a - 1 > 0$ 且 $a - 1 \neq 1 \implies a > 1$ 且 $a \neq 2$；令真数 $x - {k} = 1$ 得定点 $({k + 1}, 0)$。",
        explanation_en=rf"Base $a - 1 > 0, \neq 1 \implies a > 1, a \neq 2$; fixed point is $({k + 1}, 0)$.",
        steps_zh=(
            "第1步（底数双约束）：$a - 1 > 0$ 且 $a - 1 \\neq 1$。",
            rf"第2步（真数定 $x$）：令 $x - {k} = 1$ 得 $x = {k + 1}$。",
            rf"第3步（定结论）：$a > 1$ 且 $a \neq 2$，定点 $({k + 1}, 0)$。",
        ),
    )


def _hm_u04_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    t = rng.choice([2, 3, 4])
    if unseen:
        val = Fraction(t * t - 1, t * t + 1)
        return kc_spec(
            stem_zh=rf"已知 $\tan\alpha = {t}$，利用齐次整式“补 $1$”（$1=\sin^2\alpha+\cos^2\alpha$）切化弦求 $\sin^2\alpha - \cos^2\alpha$ 的值为：",
            stem_en=rf"Given $\tan\alpha = {t}$, evaluate $\sin^2\alpha - \cos^2\alpha$ by dividing by $\sin^2\alpha + \cos^2\alpha$:",
            correct_zh=rf"${fmt_frac(val)}$",
            correct_en=rf"${fmt_frac(val)}$",
            distractors_zh=[
                rf"${fmt_frac(Fraction(t - 1, t + 1))}$",
                rf"${fmt_frac(Fraction(t * t + 1, t * t - 1))}$",
                rf"${t * t - 1}$",
            ],
            distractors_en=[
                rf"${fmt_frac(Fraction(t - 1, t + 1))}$",
                rf"${fmt_frac(Fraction(t * t + 1, t * t - 1))}$",
                rf"${t * t - 1}$",
            ],
            misc_codes=("hm_trig_quadrant_sign", "domain_boundary_omitted", "formula_misapplied"),
            explanation_zh=rf"补分母 $\sin^2\alpha+\cos^2\alpha$ 后同除 $\cos^2\alpha$：$\frac{{\tan^2\alpha - 1}}{{\tan^2\alpha + 1}} = \frac{{{t * t} - 1}}{{{t * t} + 1}} = {fmt_frac(val)}$。",
            explanation_en=rf"$\frac{{\sin^2\alpha-\cos^2\alpha}}{{\sin^2\alpha+\cos^2\alpha}} = \frac{{\tan^2\alpha-1}}{{\tan^2\alpha+1}} = {fmt_frac(val)}$.",
            steps_zh=(
                "第1步（补分母 $1$）：改写为 $\\frac{\\sin^2\\alpha - \\cos^2\\alpha}{\\sin^2\\alpha + \\cos^2\\alpha}$。",
                "第2步（齐次切化弦）：分子分母同除以 $\\cos^2\\alpha$。",
                rf"第3步（代值）：$\frac{{{t*t}-1}}{{{t*t}+1}} = {fmt_frac(val)}$。",
            ),
        )
    a, b, c = rng.choice([(3, 4, 5), (5, 12, 13)])
    return kc_spec(
        stem_zh=rf"同角“知一求二”：已知 $\alpha$ 是第四象限角且 $\cos\alpha = \frac{{{b}}}{{{c}}}$，则 $\sin\alpha$ 与齐次分式 $\frac{{2\sin\alpha + \cos\alpha}}{{\sin\alpha - \cos\alpha}}$ 的值分别为：",
        stem_en=rf"If $\alpha$ is in QIV with $\cos\alpha = \frac{{{b}}}{{{c}}}$, find $\sin\alpha$ and $\frac{{2\sin\alpha + \cos\alpha}}{{\sin\alpha - \cos\alpha}}$:",
        correct_zh=rf"$\sin\alpha = -\frac{{{a}}}{{{c}}}$，$\frac{{{2 * a - b}}}{{{a + b}}}$",
        correct_en=rf"$\sin\alpha = -\frac{{{a}}}{{{c}}}$, $\frac{{{2 * a - b}}}{{{a + b}}}$",
        distractors_zh=[
            rf"$\sin\alpha = \frac{{{a}}}{{{c}}}$，$\frac{{{2 * a + b}}}{{{a - b}}}$",
            rf"$\sin\alpha = -\frac{{{a}}}{{{c}}}$，$-\frac{{{2 * a - b}}}{{{a + b}}}$",
            rf"$\sin\alpha = -\frac{{{a}}}{{{c}}}$，$\frac{{{2 * a + b}}}{{{a + b}}}$",
        ],
        distractors_en=[
            rf"$\sin\alpha = \frac{{{a}}}{{{c}}}$, $\frac{{{2 * a + b}}}{{{a - b}}}$",
            rf"$\sin\alpha = -\frac{{{a}}}{{{c}}}$, $-\frac{{{2 * a - b}}}{{{a + b}}}$",
            rf"$\sin\alpha = -\frac{{{a}}}{{{c}}}$, $\frac{{{2 * a + b}}}{{{a + b}}}$",
        ],
        misc_codes=("hm_trig_quadrant_sign", "domain_boundary_omitted", "formula_misapplied"),
        explanation_zh=rf"第四象限 $\sin\alpha < 0$，得 $\sin\alpha = -\frac{{{a}}}{{{c}}}, \tan\alpha = -\frac{{{a}}}{{{b}}}$；齐次式分子分母同除 $\cos\alpha$ 得 $\frac{{2(-{a}/{b})+1}}{{(-{a}/{b})-1}} = \frac{{{2 * a - b}}}{{{a + b}}}$。",
        explanation_en=rf"In QIV, $\sin\alpha = -{a}/{c}$ and $\tan\alpha = -{a}/{b}$, giving $\frac{{{2*a-b}}}{{{a+b}}}$.",
        steps_zh=(
            rf"第1步（定象限符号）：第四象限 $\sin\alpha = -\frac{{{a}}}{{{c}}}$。",
            r"第2步（齐次切化弦）：$\frac{2\tan\alpha + 1}{\tan\alpha - 1}$。",
            rf"第3步（代值化简）：结果为 $\frac{{{2 * a - b}}}{{{a + b}}}$。",
        ),
    )


def _hm_u04_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    if unseen:
        return kc_spec(
            stem_zh=r"已知 $\alpha \in (\pi, 2\pi)$，利用升幂缩角公式化简 $\sqrt{\frac{1 + \cos 2\alpha}{2}}$（注意开偶次方带绝对值）的结果是：",
            stem_en=r"For $\alpha \in (\pi, 2\pi)$, simplify $\sqrt{\frac{1 + \cos 2\alpha}{2}}$:",
            correct_zh=r"$|\cos\alpha|$",
            correct_en=r"$|\cos\alpha|$",
            distractors_zh=[
                "恒等于 $\\cos\\alpha$",
                "恒等于 $\\sin\\alpha$",
                "恒等于 $-\\cos\\alpha$",
            ],
            distractors_en=[
                "Identically $\\cos\\alpha$",
                "Identically $\\sin\\alpha$",
                "Identically $-\\cos\\alpha$",
            ],
            misc_codes=("hm_trig_double_angle_err", "hm_trig_quadrant_sign", "hm_even_root_abs_drop"),
            explanation_zh=r"由降幂逆用 $\frac{1+\cos 2\alpha}{2}=\cos^2\alpha$，开算术平方根必加绝对值 $|\cos\alpha|$；而在 $(\pi, 2\pi)$ 内 $\cos\alpha$ 在第三象限为负、第四象限为正。",
            explanation_en=r"$\sqrt{\cos^2\alpha} = |\cos\alpha|$; sign flips between QIII and QIV.",
            steps_zh=(
                "第1步（升幂缩角）：$\\frac{1 + \\cos 2\\alpha}{2} = \\cos^2\\alpha$。",
                "第2步（开方加绝对值）：$\\sqrt{\\cos^2\\alpha} = |\\cos\\alpha|$。",
                "第3步（分象限定号）：三象限取负、四象限取正。",
            ),
        )
    return kc_spec(
        stem_zh=rf"利用降幂扩角公式 $\cos^2\alpha = \frac{{1 + \cos 2\alpha}}{{2}}$，将函数 $f(x) = {k}\cos^2 x - \frac{{{k}}}{{2}}$ 化简为一角一函数形式：",
        stem_en=rf"Simplify $f(x) = {k}\cos^2 x - \frac{{{k}}}{{2}}$ using power-reduction:",
        correct_zh=rf"${fmt_frac(Fraction(k, 2))}\cos 2x$",
        correct_en=rf"${fmt_frac(Fraction(k, 2))}\cos 2x$",
        distractors_zh=[
            rf"${k}\cos 2x$",
            rf"${fmt_frac(Fraction(k, 2))}\sin 2x$",
            rf"$-{fmt_frac(Fraction(k, 2))}\cos 2x$",
        ],
        distractors_en=[
            rf"${k}\cos 2x$",
            rf"${fmt_frac(Fraction(k, 2))}\sin 2x$",
            rf"$-{fmt_frac(Fraction(k, 2))}\cos 2x$",
        ],
        misc_codes=("hm_trig_double_angle_err", "hm_trig_quadrant_sign", "hm_even_root_abs_drop"),
        explanation_zh=rf"${k}\cdot\frac{{1+\cos 2x}}{{2}} - \frac{{{k}}}{{2}} = \frac{{{k}}}{{2}}\cos 2x = {fmt_frac(Fraction(k, 2))}\cos 2x$。",
        explanation_en=rf"${k}(1+\cos 2x)/2 - {k}/2 = {fmt_frac(Fraction(k, 2))}\cos 2x$.",
        steps_zh=(
            r"第1步（代降幂公式）：$\cos^2 x = \frac{1+\cos 2x}{2}$。",
            rf"第2步（抵消常数）：$\frac{{{k}}}{{2}} - \frac{{{k}}}{{2}} = 0$。",
            rf"第3步（得化简式）：${fmt_frac(Fraction(k, 2))}\cos 2x$。",
        ),
    )


def _hm_u04_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    w = rng.choice([2, 3])
    if unseen:
        return kc_spec(
            stem_zh=rf"要由函数 $y = \cos({w}x)$ 的图像经最短平移得到函数 $y = \sin({w}x)$ 的图像（同名化异名），应如何平移？",
            stem_en=rf"What is the shortest horizontal shift from $y = \cos({w}x)$ to $y = \sin({w}x)$?",
            correct_zh=rf"向右平移 $\frac{{\pi}}{{{2 * w}}}$ 个单位",
            correct_en=rf"Shift right by $\frac{{\pi}}{{{2 * w}}}$",
            distractors_zh=[
                rf"向左平移 $\frac{{\pi}}{{{2 * w}}}$ 个单位",
                r"向右平移 $\frac{\pi}{2}$ 个单位",
                rf"向左平移 $\frac{{\pi}}{{{w}}}$ 个单位",
            ],
            distractors_en=[
                rf"Shift left by $\frac{{\pi}}{{{2 * w}}}$",
                r"Shift right by $\frac{\pi}{2}$",
                rf"Shift left by $\frac{{\pi}}{{{w}}}$",
            ],
            misc_codes=("hm_trig_phase_shift_dir", "hm_trig_induction_sign", "hm_func_shift_reflect_err"),
            explanation_zh=rf"利用诱导公式 $\sin({w}x) = \cos\left({w}x - \frac{{\pi}}{{2}}\right) = \cos\left[{w}\left(x - \frac{{\pi}}{{{2 * w}}}\right)\right]$，故向右平移 $\frac{{\pi}}{{{2 * w}}}$ 个单位。",
            explanation_en=rf"$\sin({w}x) = \cos({w}(x - \pi/{2 * w}))$, so shift right by $\pi/{2 * w}$.",
            steps_zh=(
                "第1步（同名化）：利用诱导公式 $\\sin\\theta = \\cos(\\theta - \\pi/2)$。",
                rf"第2步（提 $\omega$）：化为 $\cos\left[{w}\left(x - \frac{{\pi}}{{{2 * w}}}\right)\right]$。",
                rf"第3步（定方向距离）：向右平移 $\frac{{\pi}}{{{2 * w}}}$ 个单位。",
            ),
        )
    shift_den = rng.choice([6, 12])
    phi = Fraction(1, shift_den)
    return kc_spec(
        stem_zh=rf"将函数 $y = \sin\left({w}x - \frac{{\pi}}{{{shift_den}}}\right)$ 的图像向左平移几个单位可得到偶函数或基本正弦函数 $y = \sin({w}x)$？",
        stem_en=rf"How far left must $y = \sin\left({w}x - \frac{{\pi}}{{{shift_den}}}\right)$ be shifted to obtain $y = \sin({w}x)$?",
        correct_zh=rf"向左平移 $\frac{{\pi}}{{{w * shift_den}}}$ 个单位",
        correct_en=rf"Left by $\frac{{\pi}}{{{w * shift_den}}}$",
        distractors_zh=[
            rf"向左平移 $\frac{{\pi}}{{{shift_den}}}$ 个单位",
            rf"向右平移 $\frac{{\pi}}{{{w * shift_den}}}$ 个单位",
            rf"向左平移 $\frac{{{w}\pi}}{{{shift_den}}}$ 个单位",
        ],
        distractors_en=[
            rf"Left by $\frac{{\pi}}{{{shift_den}}}$",
            rf"Right by $\frac{{\pi}}{{{w * shift_den}}}$",
            rf"Left by $\frac{{{w}\pi}}{{{shift_den}}}$",
        ],
        misc_codes=("hm_trig_phase_shift_dir", "hm_trig_induction_sign", "hm_func_shift_reflect_err"),
        explanation_zh=rf"先提系数 ${w}$：$y = \sin\left[{w}\left(x - \frac{{\pi}}{{{w * shift_den}}}\right)\right]$，要消去 $-\frac{{\pi}}{{{w * shift_den}}}$ 需向左平移 $\frac{{\pi}}{{{w * shift_den}}}$ 个单位（即 $x \mapsto x + \frac{{\pi}}{{{w * shift_den}}}$）。",
        explanation_en=rf"Factor out ${w}$: $\sin({w}(x - \pi/{w * shift_den}))$, so shift left by $\pi/{w * shift_den}$.",
        steps_zh=(
            rf"第1步（提系数 $\omega={w}$）：$\sin\left[{w}\left(x - \frac{{\pi}}{{{w * shift_den}}}\right)\right]$。",
            rf"第2步（左加右减）：$x \mapsto x + \frac{{\pi}}{{{w * shift_den}}}$。",
            rf"第3步（验证）：得到 $\sin({w}x)$。",
        ),
    )


def _hm_u05_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    s = rng.choice([2, 4, 6])
    if unseen:
        a = rng.choice([3, 4])
        mod_sq = a * a + s * s + a * s
        return kc_spec(
            stem_zh=rf"已知 $|\vec{{a}}| = {a}$，$|\vec{{b}}| = {s}$，且两向量夹角为 $60^\circ$，利用模长平方公式求 $|\vec{{a}} + \vec{{b}}|$ 的值为：",
            stem_en=rf"Given $|\vec{{a}}| = {a}$, $|\vec{{b}}| = {s}$, and angle $60^\circ$, compute $|\vec{{a}} + \vec{{b}}|$:",
            correct_zh=rf"$\sqrt{{{mod_sq}}}$",
            correct_en=rf"$\sqrt{{{mod_sq}}}$",
            distractors_zh=[
                rf"${a + s}$",
                rf"$\sqrt{{{a * a + s * s}}}$",
                rf"$\sqrt{{{a * a + s * s - a * s}}}$",
            ],
            distractors_en=[
                rf"${a + s}$",
                rf"$\sqrt{{{a * a + s * s}}}$",
                rf"$\sqrt{{{a * a + s * s - a * s}}}$",
            ],
            misc_codes=("hm_vector_angle_origin", "hm_vec_dot_cancel_law", "hm_trig_quadrant_sign"),
            explanation_zh=rf"先平方再开方：$|\vec{{a}}+\vec{{b}}|^2 = |\vec{{a}}|^2 + 2\vec{{a}}\cdot\vec{{b}} + |\vec{{b}}|^2 = {a}^2 + 2\cdot {a}\cdot {s}\cdot\frac{{1}}{{2}} + {s}^2 = {mod_sq}$，故模长为 $\sqrt{{{mod_sq}}}$。",
            explanation_en=rf"$|\vec{{a}}+\vec{{b}}|^2 = {a}^2 + 2({a})({s})\cos 60^\circ + {s}^2 = {mod_sq}$.",
            steps_zh=(
                r"第1步（先平方）：$|\vec{a}+\vec{b}|^2 = |\vec{a}|^2 + 2\vec{a}\cdot\vec{b} + |\vec{b}|^2$。",
                rf"第2步（代入算点积）：${a * a} + {a * s} + {s * s} = {mod_sq}$。",
                rf"第3步（开方取正）：$\sqrt{{{mod_sq}}}$。",
            ),
        )
    ans = -(s * s) // 2
    return kc_spec(
        stem_zh=rf"在边长为 ${s}$ 的等边三角形 $ABC$ 中，注意共起点夹角，数量积 $\overrightarrow{{AB}} \cdot \overrightarrow{{BC}}$ 等于：",
        stem_en=rf"In equilateral $\triangle ABC$ of side ${s}$, compute $\overrightarrow{{AB}} \cdot \overrightarrow{{BC}}$:",
        correct_zh=rf"${ans}$",
        correct_en=rf"${ans}$",
        distractors_zh=[rf"${-ans}$", rf"${s * s}$", "$0$"],
        distractors_en=[rf"${-ans}$", rf"${s * s}$", "$0$"],
        misc_codes=("hm_vector_angle_origin", "hm_vec_dot_cancel_law", "hm_trig_quadrant_sign"),
        explanation_zh=rf"向量夹角必须先平移至共起点：$\overrightarrow{{AB}}$ 与 $\overrightarrow{{BC}}$ 夹角为 $180^\circ - 60^\circ = 120^\circ$，故数量积为 ${s}\times {s}\cos 120^\circ = {ans}$。",
        explanation_en=rf"Tail-to-tail angle is $120^\circ$, giving ${s}^2\cos 120^\circ = {ans}$.",
        steps_zh=(
            "第1步（平移共起点）：将 $\\overrightarrow{AB}$ 改为 $-\\overrightarrow{BA}$。",
            "第2步（定夹角）：$\\langle\\overrightarrow{AB}, \\overrightarrow{BC}\\rangle = 120^\\circ$。",
            rf"第3步（算数量积）：${s}^2 \cdot (-\frac{{1}}{{2}}) = {ans}$。",
        ),
    )


def _hm_u05_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    case = rng.choice(["sin_law", "cos_law"]) if unseen else "sin_law"
    if unseen and case == "cos_law":
        return kc_spec(
            stem_zh="在 $\\triangle ABC$ 中，已知边角关系 $\\sin^2 A + \\sin^2 B - \\sin^2 C = \\sin A \\sin B$，齐次边角互化后求内角 $C$ 的度数为：",
            stem_en="In $\\triangle ABC$, $\\sin^2 A + \\sin^2 B - \\sin^2 C = \\sin A \\sin B$. Find $\\angle C$:",
            correct_zh="$60^\\circ$",
            correct_en="$60^\\circ$",
            distractors_zh=["$120^\\circ$", "$30^\\circ$", "$45^\\circ$"],
            distractors_en=["$120^\\circ$", "$30^\\circ$", "$45^\\circ$"],
            misc_codes=("hm_trig_induction_sign", "hm_trig_quadrant_sign", "formula_misapplied"),
            explanation_zh="由正弦定理齐次角化边：$a^2 + b^2 - c^2 = ab$，再由余弦定理 $\\cos C = \\frac{a^2+b^2-c^2}{2ab} = \\frac{1}{2}$，因 $C\\in(0,\\pi)$ 故 $C = 60^\\circ$。",
            explanation_en="Law of Sines turns this into $a^2+b^2-c^2=ab$, so $\\cos C = 1/2 \\implies C=60^\\circ$.",
            steps_zh=(
                "第1步（正弦齐次角化边）：$a^2 + b^2 - c^2 = ab$。",
                "第2步（代入余弦定理）：$\\cos C = \\frac{ab}{2ab} = \\frac{1}{2}$。",
                "第3步（定角）：$C = 60^\\circ$。",
            ),
        )
    k = rng.choice([2, 3])
    if unseen:
        return kc_spec(
            stem_zh=rf"在 $\triangle ABC$ 中，若 $b\cos C + c\cos B = {k}a\cos A$（$a,b,c$ 为对边），齐次边化角结合 $A+B+C=\pi$ 求 $\cos A$ 的值为：",
            stem_en=rf"In $\triangle ABC$, $b\cos C + c\cos B = {k}a\cos A$. Find $\cos A$:",
            correct_zh=rf"$\frac{{1}}{{{k}}}$",
            correct_en=rf"$\frac{{1}}{{{k}}}$",
            distractors_zh=[rf"$\frac{{1}}{{{2 * k}}}$", rf"$-\frac{{1}}{{{k}}}$", rf"${k}$"],
            distractors_en=[rf"$\frac{{1}}{{{2 * k}}}$", rf"$-\frac{{1}}{{{k}}}$", rf"${k}$"],
            misc_codes=("hm_trig_induction_sign", "hm_trig_quadrant_sign", "formula_misapplied"),
            explanation_zh=rf"边化角得 $\sin B\cos C + \sin C\cos B = \sin(B+C) = \sin A = {k}\sin A\cos A$，由 $\sin A > 0$ 约去得 $\cos A = \frac{{1}}{{{k}}}$。",
            explanation_en=rf"$\sin(B+C)=\sin A={k}\sin A\cos A \implies \cos A = 1/{k}$.",
            steps_zh=(
                "第1步（边化角）：$\\sin B\\cos C + \\sin C\\cos B = {k}\\sin A\\cos A$。".replace("{k}", str(k)),
                "第2步（两角和与内角和）：$\\sin(B+C)=\\sin(\\pi-A)=\\sin A$。",
                rf"第3步（约去正项）：因 $\sin A > 0$，得 $\cos A = \frac{{1}}{{{k}}}$。",
            ),
        )
    return kc_spec(
        stem_zh="在 $\\triangle ABC$ 中，已知 $a\\cos B - b\\cos A = c$，利用正弦定理齐次边化角并结合 $A+B+C=\\pi$ 化简可推出哪个角必为直角？",
        stem_en="In $\\triangle ABC$, if $a\\cos B - b\\cos A = c$, which angle must be $90^\\circ$?",
        correct_zh="$A = 90^\\circ$",
        correct_en="$A = 90^\\circ$",
        distractors_zh=[
            "$C = 90^\\circ$",
            "$B = 90^\\circ$",
            "等腰三角形但不一定是直角三角形",
        ],
        distractors_en=[
            "$C = 90^\\circ$",
            "$B = 90^\\circ$",
            "Isosceles but not right triangle",
        ],
        misc_codes=("hm_trig_induction_sign", "hm_trig_quadrant_sign", "formula_misapplied"),
        explanation_zh="边化角得 $\\sin A\\cos B - \\sin B\\cos A = \\sin C = \\sin(A+B) = \\sin A\\cos B + \\cos A\\sin B$，移项合并得 $2\\sin B\\cos A = 0$，因 $\\sin B > 0$ 故 $\\cos A = 0 \\implies A = 90^\\circ$。",
        explanation_en="Using $\\sin C = \\sin(A+B)$ yields $2\\sin B\\cos A = 0 \\implies A = 90^\\circ$.",
        steps_zh=(
            "第1步（正弦齐次边化角）：$\\sin A\\cos B - \\sin B\\cos A = \\sin C$。",
            "第2步（替换 $\\sin C$）：$\\sin C = \\sin(A+B) = \\sin A\\cos B + \\cos A\\sin B$。",
            "第3步（定号）：$2\\sin B\\cos A = 0 \\implies A = 90^\\circ$。",
        ),
    )


def _hm_u06_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a, b, c = rng.choice([(3, 4, 5), (5, 12, 13), (6, 8, 10)])
    if unseen:
        return kc_spec(
            stem_zh=rf"已知复数 $z = {a} - {b}i$（$i$ 为虚数单位），求共轭复数 $\bar{{z}}$ 的虚部及 $|z|$ 的值分别是：",
            stem_en=rf"For complex number $z = {a} - {b}i$, find the imaginary part of $\bar{{z}}$ and modulus $|z|$:",
            correct_zh=rf"虚部为 ${b}$，$|z| = {c}$",
            correct_en=rf"Imaginary part ${b}$, $|z| = {c}$",
            distractors_zh=[
                rf"虚部为 ${b}i$，$|z| = {c}$",
                rf"虚部为 $-{b}$，$|z| = {c * c}$",
                rf"虚部为 ${b}$，$|z| = {c * c}$",
            ],
            distractors_en=[
                rf"Imaginary part ${b}i$, $|z| = {c}$",
                rf"Imaginary part $-{b}$, $|z| = {c * c}$",
                rf"Imaginary part ${b}$, $|z| = {c * c}$",
            ],
            misc_codes=("hm_complex_mod_vs_square", "hm_complex_imag_part_with_i", "sign_inversion"),
            explanation_zh=rf"$\bar{{z}} = {a} + {b}i$ 虚部是不带 $i$ 的实数 ${b}$；模长 $|z| = \sqrt{{{a}^2 + (-{b})^2}} = {c}$（记得开方）。",
            explanation_en=rf"$\bar{{z}}={a}+{b}i$ has imaginary part ${b}$ (real scalar); $|z| = \sqrt{{{a}^2+{b}^2}} = {c}$.",
            steps_zh=(
                rf"第1步（写共轭复数）：实部不变虚部反号得 $\bar{{z}} = {a} + {b}i$。",
                rf"第2步（读虚部）：虚部为纯实数 ${b}$（不带 $i$）。",
                rf"第3步（算模长）：$|z| = \sqrt{{{a}^2 + {b}^2}} = {c}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"已知复数 $z = -{a} + {b}i$ 在复平面内对应点 $Z$，则共轭复数 $\bar{{z}}$ 对应的点与模长 $|z|$ 分别是：",
        stem_en=rf"Complex number $z = -{a} + {b}i$ corresponds to point $Z$. Find the point for $\bar{{z}}$ and $|z|$:",
        correct_zh=rf"$(-{a}, -{b})$，$|z| = {c}$",
        correct_en=rf"$(-{a}, -{b})$, $|z| = {c}$",
        distractors_zh=[
            rf"$({a}, {b})$，$|z| = {c}$",
            rf"$(-{a}, -{b})$，$|z| = {c * c}$",
            rf"$({a}, -{b})$，$|z| = {c}$",
        ],
        distractors_en=[
            rf"$({a}, {b})$, $|z| = {c}$",
            rf"$(-{a}, -{b})$, $|z| = {c * c}$",
            rf"$({a}, -{b})$, $|z| = {c}$",
        ],
        misc_codes=("hm_complex_mod_vs_square", "hm_complex_imag_part_with_i", "sign_inversion"),
        explanation_zh=rf"共轭复数与原复数关于实轴（$x$ 轴）对称，故 $\bar{{z}} = -{a} - {b}i$ 对应点 $(-{a}, -{b})$；模长 $|z| = \sqrt{{(-{a})^2 + {b}^2}} = {c}$。",
        explanation_en=rf"Conjugate reflects across the real axis to $(-{a}, -{b})$, and $|z| = {c}$.",
        steps_zh=(
            rf"第1步（共轭实轴对称）：$\bar{{z}} = -{a} - {b}i \leftrightarrow (-{a}, -{b})$。",
            rf"第2步（模长开方）：$\sqrt{{(-{a})^2 + {b}^2}} = {c}$。",
            rf"第3步（核对）：不要漏开根号成 ${c * c}$。",
        ),
    )


def _hm_u06_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        k = rng.choice([2, 3, 4])
        # (2k + ki) / (1 + 2i) -> (2k + ki)(1 - 2i) / 5 = (4k - 3ki) / 5
        re_num = 4 * k
        im_num = -3 * k
        return kc_spec(
            stem_zh=rf"复数除法实数化运算：计算 $\frac{{{2 * k} + {k}i}}{{1 + 2i}}$ 的标准 $a + bi$ 形式结果是：",
            stem_en=rf"Compute $\frac{{{2 * k} + {k}i}}{{1 + 2i}}$ in standard $a + bi$ form:",
            correct_zh=rf"${fmt_frac(Fraction(re_num, 5))} - {fmt_frac(Fraction(-im_num, 5))}i$",
            correct_en=rf"${fmt_frac(Fraction(re_num, 5))} - {fmt_frac(Fraction(-im_num, 5))}i$",
            distractors_zh=[
                rf"${fmt_frac(Fraction(re_num, 3))} - {fmt_frac(Fraction(-im_num, 3))}i$",
                rf"${fmt_frac(Fraction(re_num, 5))} + {fmt_frac(Fraction(-im_num, 5))}i$",
                rf"${fmt_frac(Fraction(0, 5))} + {fmt_frac(Fraction(-im_num, 5))}i$",
            ],
            distractors_en=[
                rf"${fmt_frac(Fraction(re_num, 3))} - {fmt_frac(Fraction(-im_num, 3))}i$",
                rf"${fmt_frac(Fraction(re_num, 5))} + {fmt_frac(Fraction(-im_num, 5))}i$",
                rf"$0 + {fmt_frac(Fraction(-im_num, 5))}i$",
            ],
            misc_codes=("hm_complex_div_conj_sign", "hm_complex_imag_part_with_i", "hm_complex_mod_vs_square"),
            explanation_zh=rf"分子分母同乘共轭复数 $1 - 2i$，分母为 $1^2 + 2^2 = 5$（切勿算成 $1-4=-3$），分子 $({2 * k} + {k}i)(1 - 2i) = {re_num} - {-im_num}i$。",
            explanation_en=rf"Multiply by $1-2i$: denominator is $1^2+2^2=5$, numerator is ${re_num}-{-im_num}i$.",
            steps_zh=(
                "第1步（乘共轭）：分子分母同乘 $1 - 2i$。",
                "第2步（算分母）：$(1+2i)(1-2i) = 1^2 + 2^2 = 5$。",
                rf"第3步（化简）：${fmt_frac(Fraction(re_num, 5))} - {fmt_frac(Fraction(-im_num, 5))}i$。",
            ),
        )
    a = rng.choice([2, 3, 4])
    # (a + ai) / (1 - i) = a(1+i)^2 / 2 = a(2i)/2 = ai
    return kc_spec(
        stem_zh=rf"计算复数商 $\frac{{{a} + {a}i}}{{1 - i}}$（分子分母同乘分母共轭复数）的结果是：",
        stem_en=rf"Evaluate $\frac{{{a} + {a}i}}{{1 - i}}$ by multiplying numerator and denominator by the conjugate:",
        correct_zh=rf"${a}i$",
        correct_en=rf"${a}i$",
        distractors_zh=[rf"$-{a}i$", rf"${a}$", rf"${a} + {a}i$"],
        distractors_en=[rf"$-{a}i$", rf"${a}$", rf"${a} + {a}i$"],
        misc_codes=("hm_complex_div_conj_sign", "hm_complex_imag_part_with_i", "hm_complex_mod_vs_square"),
        explanation_zh=rf"同乘共轭复数 $1 + i$：分母 $(1-i)(1+i)=1^2+1^2=2$，分子 ${a}(1+i)^2 = {a}(2i)$，相除得 ${a}i$。",
        explanation_en=rf"Multiply by $1+i$: $\frac{{{a}(1+i)^2}}{{1^2+1^2}} = \frac{{{2*a}i}}{{2}} = {a}i$.",
        steps_zh=(
            "第1步（乘共轭）：同乘 $1 + i$。",
            "第2步（分母实数化）：$1^2 + 1^2 = 2$。",
            rf"第3步（分子展开约分）：${a}(2i)/2 = {a}i$。",
        ),
    )


def _hm_u07_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        k = rng.choice([1, 2])
        s1, s2, h = k * k, 4 * k * k, 6
        geom = int(math.isqrt(s1 * s2))
        vol = h * (s1 + s2 + geom) // 3
        return kc_spec(
            stem_zh=rf"正四棱台的上底面面积 $S_1 = {s1}$，下底面面积 $S_2 = {s2}$，高 $h = {h}$，利用棱台体积公式 $V = \frac{{1}}{{3}}h(S_1 + S_2 + \sqrt{{S_1 S_2}})$ 求其体积：",
            stem_en=rf"A frustum has top area $S_1={s1}$, bottom area $S_2={s2}$, and height $h={h}$. Find its volume:",
            correct_zh=rf"${vol}$",
            correct_en=rf"${vol}$",
            distractors_zh=[
                rf"${h * (s1 + s2) // 2}$",
                rf"${h * (s1 + s2) // 3}$",
                rf"${h * (s1 + s2 + geom)}$",
            ],
            distractors_en=[
                rf"${h * (s1 + s2) // 2}$",
                rf"${h * (s1 + s2) // 3}$",
                rf"${h * (s1 + s2 + geom)}$",
            ],
            misc_codes=("hm_solid_cone_frustum_slant", "hm_radian_deg_mix_formula", "hm_oblique_draw_area_ratio"),
            explanation_zh=rf"代入棱台体积公式：$V = \frac{{1}}{{3}}\times {h}({s1} + {s2} + \sqrt{{{s1}\cdot {s2}}}) = 2({s1 + s2 + geom}) = {vol}$。",
            explanation_en=rf"$V = \frac{{1}}{{3}}({h})({s1}+{s2}+{geom}) = {vol}$.",
            steps_zh=(
                rf"第1步（算几何平均项）：$\sqrt{{S_1 S_2}} = {geom}$。",
                rf"第2步（代入台体公式）：$\frac{{1}}{{3}} \times {h} \times ({s1}+{s2}+{geom})$。",
                rf"第3步（求值）：$V = {vol}$。",
            ),
        )
    scale = rng.choice([1, 2])
    r, h, l_slant = 3 * scale, 4 * scale, 5 * scale
    lat = r * l_slant
    deg = round(360 * r / l_slant)
    return kc_spec(
        stem_zh=rf"圆锥底面半径 $r = {r}$，高 $h = {h}$，则该圆锥侧面展开扇形的面积与圆心角度数分别是：",
        stem_en=rf"A right cone has base radius $r={r}$ and height $h={h}$. Find its lateral surface area and sector central angle:",
        correct_zh=rf"侧面积 ${lat}\pi$，圆心角 ${deg}^\circ$",
        correct_en=rf"Lateral area ${lat}\pi$, central angle ${deg}^\circ$",
        distractors_zh=[
            rf"侧面积 ${r * h}\pi$，圆心角 ${deg}^\circ$",
            rf"侧面积 ${lat}\pi$，圆心角 ${180}^\circ$",
            rf"侧面积 ${2 * lat}\pi$，圆心角 ${deg}^\circ$",
        ],
        distractors_en=[
            rf"Lateral area ${r * h}\pi$, central angle ${deg}^\circ$",
            rf"Lateral area ${lat}\pi$, central angle $180^\circ$",
            rf"Lateral area ${2 * lat}\pi$, central angle ${deg}^\circ$",
        ],
        misc_codes=("hm_solid_cone_frustum_slant", "hm_radian_deg_mix_formula", "hm_oblique_draw_area_ratio"),
        explanation_zh=rf"母线 $l = \sqrt{{r^2+h^2}} = {l_slant}$（勿用高 $h={h}$ 代母线），侧面积 $\pi rl = {lat}\pi$；由弧长等于底面周长 $2\pi r = \theta\cdot l$ 得圆心角 $\frac{{r}}{{l}}\times 360^\circ = {deg}^\circ$。",
        explanation_en=rf"Slant $l=\sqrt{{r^2+h^2}}={l_slant}$, lateral area $\pi rl={lat}\pi$, central angle $(r/l)360^\circ={deg}^\circ$.",
        steps_zh=(
            rf"第1步（算母线）：$l = \sqrt{{{r}^2 + {h}^2}} = {l_slant}$。",
            rf"第2步（算侧面积）：$S_{{\text{{侧}}}} = \pi r l = {lat}\pi$。",
            rf"第3步（求扇形圆心角）：$\frac{{{r}}}{{{l_slant}}}\times 360^\circ = {deg}^\circ$。",
        ),
    )


def _hm_u07_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh=r"在三棱锥 $P-ABC$ 中，已知 $PA \perp$ 底面 $ABC$，且底面满足 $AB \perp BC$，则下列线面垂直与线线垂直互推关系中一定成立的是：",
            stem_en=r"In tetrahedron $P-ABC$, $PA \perp$ base $ABC$ and $AB \perp BC$. Which perpendicularity holds?",
            correct_zh="$BC \\perp$ 平面 $PAB$，进而 $BC \\perp PB$",
            correct_en="$BC \\perp$ plane $PAB$, hence $BC \\perp PB$",
            distractors_zh=[
                "$AB \\perp$ 平面 $PBC$，进而 $AB \\perp PC$",
                "$AC \\perp$ 平面 $PAB$，进而 $AC \\perp PB$",
                "$PB \\perp$ 平面 $ABC$，进而 $PB \\perp AC$",
            ],
            distractors_en=[
                "$AB \\perp$ plane $PBC$, hence $AB \\perp PC$",
                "$AC \\perp$ plane $PAB$, hence $AC \\perp PB$",
                "$PB \\perp$ plane $ABC$, hence $PB \\perp AC$",
            ],
            misc_codes=("hm_solid_geom_perp_miss", "domain_boundary_omitted", "converse_confusion"),
            explanation_zh="由 $PA\\perp$ 面 $ABC$ 得 $PA\\perp BC$，又已知 $AB\\perp BC$ 且 $PA\\cap AB=A$，故 $BC\\perp$ 平面 $PAB$，由线面垂直性质得 $BC\\perp PB$。",
            explanation_en="$PA \\perp BC$ and $AB \\perp BC$ imply $BC \\perp$ plane $PAB$, so $BC \\perp PB$.",
            steps_zh=(
                "第1步（线面推线线）：$PA \\perp$ 面 $ABC \\implies PA \\perp BC$。",
                "第2步（线线推线面）：结合 $AB \\perp BC$ 得 $BC \\perp$ 面 $PAB$。",
                "第3步（再推线线）：$BC \\perp PB$。",
            ),
        )
    s = rng.choice([2, 3, 4])
    return kc_spec(
        stem_zh=rf"在菱形 $ABCD$ 中，对角线 $AC, BD$ 交于点 $O$；在平面 $ABCD$ 外一点 $P$ 满足 $PA = PC = {s + 2}$ 且 $PB = PD = {s + 3}$，利用等腰三线合一可证得：",
        stem_en=rf"Rhombus $ABCD$ has diagonals intersecting at $O$. Point $P$ outside satisfies $PA=PC={s+2}$ and $PB=PD={s+3}$. What follows?",
        correct_zh="$PO \\perp$ 平面 $ABCD$",
        correct_en="$PO \\perp$ plane $ABCD$",
        distractors_zh=[
            "$PA \\perp$ 平面 $ABCD$",
            "$AC \\perp$ 平面 $PBD$ 但 $PO$ 不垂直平面 $ABCD$",
            "仅能证明 $PO \\perp AC$，无法判断 $PO$ 与 $BD$ 的关系",
        ],
        distractors_en=[
            "$PA \\perp$ plane $ABCD$",
            "$AC \\perp$ plane $PBD$ only",
            "Only $PO \\perp AC$ holds",
        ],
        misc_codes=("hm_solid_geom_perp_miss", "domain_boundary_omitted", "converse_confusion"),
        explanation_zh="等腰 $\\triangle PAC$ 与等腰 $\\triangle PBD$ 中 $O$ 均为底边中点，由三线合一得 $PO\\perp AC$ 且 $PO\\perp BD$；又 $AC\\cap BD=O$（两相交直线），故 $PO\\perp$ 平面 $ABCD$。",
        explanation_en="By isosceles triangle median-altitude property, $PO \\perp AC$ and $PO \\perp BD$ (intersecting), so $PO \\perp$ plane $ABCD$.",
        steps_zh=(
            "第1步（等腰三线合一）：$PO \\perp AC$ 且 $PO \\perp BD$。",
            "第2步（验平面内相交）：$AC \\cap BD = O$。",
            "第3步（线面垂直判定）：$PO \\perp$ 平面 $ABCD$。",
        ),
    )


def _hm_u08_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        w = 10
        h1 = rng.choice([0.02, 0.03])
        h2 = 0.04
        # total area = 10*(h1 + h2 + h3) = 1 -> h3 = 0.1 - h1 - h2
        h3 = round(0.1 - h1 - h2, 3)
        n_tot = rng.choice([100, 200])
        freq_cnt = round(n_tot * (h2 * w))
        return kc_spec(
            stem_zh=rf"容量为 ${n_tot}$ 的样本频率分布直方图共分 $3$ 组，组距均为 ${w}$，三组矩形高依次为 ${h1}, {h2}, {h3}$。则第二组的频率与频数分别是：",
            stem_en=rf"A histogram of size ${n_tot}$ has 3 bins of width ${w}$ and heights ${h1}, {h2}, {h3}$. Frequency and count of bin 2:",
            correct_zh=rf"频率 ${h2 * w:g}$，频数 ${freq_cnt}$",
            correct_en=rf"Relative frequency ${h2 * w:g}$, count ${freq_cnt}$",
            distractors_zh=[
                rf"频率 ${h2:g}$，频数 ${round(n_tot * h2)}$",
                rf"频率 ${h2 * w:g}$，频数 ${round(n_tot * h1 * w)}$",
                rf"频率 ${h2 / w:g}$，频数 ${freq_cnt}$",
            ],
            distractors_en=[
                rf"Relative frequency ${h2:g}$, count ${round(n_tot * h2)}$",
                rf"Relative frequency ${h2 * w:g}$, count ${round(n_tot * h1 * w)}$",
                rf"Relative frequency ${h2 / w:g}$, count ${freq_cnt}$",
            ],
            misc_codes=("hm_hist_height_as_freq", "hm_ineq_endpt_eq_err", "formula_misapplied"),
            explanation_zh=rf"频率分布直方图纵轴是“频率/组距”，而非频率本身！故第二组频率 $= {h2} \times {w} = {h2 * w:g}$，频数 $= {n_tot}\times {h2 * w:g} = {freq_cnt}$。",
            explanation_en=rf"Area = height $\times$ width $= {h2}\times {w} = {h2*w:g}$; count $= {freq_cnt}$.",
            steps_zh=(
                rf"第1步（面积即频率）：第二组面积 $= {h2} \times {w} = {h2 * w:g}$。",
                rf"第2步（乘样本容量）：频数 $= {n_tot} \times {h2 * w:g} = {freq_cnt}$。",
                "第3步（防误区）：切勿把矩形高度直接当频率。",
            ),
        )
    w = rng.choice([10, 20])
    # 3 bins: [0,w), [w,2w), [2w,3w) -> area = w*(a + 3a + a) = 5wa = 1 => a = 1/(5w)
    a_val = Fraction(1, 5 * w)
    mid1, mid2, mid3 = w * 0.5, w * 1.5, w * 2.5
    mean_v = float(Fraction(1, 5) * Fraction(mid1) + Fraction(3, 5) * Fraction(mid2) + Fraction(1, 5) * Fraction(mid3))
    return kc_spec(
        stem_zh=rf"某频率分布直方图组距为 ${w}$，三组矩形的高依次为 $a$、$3a$、$a$，利用直方图总面积等于 $1$ 反求未知高度 $a$ 的值为：",
        stem_en=rf"A frequency histogram has bin width ${w}$ and three bar heights $a, 3a, a$. Find $a$:",
        correct_zh=rf"${fmt_frac(a_val)}$",
        correct_en=rf"${fmt_frac(a_val)}$",
        distractors_zh=[
            rf"${fmt_frac(Fraction(1, 5))}$",
            rf"${fmt_frac(Fraction(1, 3 * w))}$",
            rf"${fmt_frac(Fraction(1, 4 * w))}$",
        ],
        distractors_en=[
            rf"${fmt_frac(Fraction(1, 5))}$",
            rf"${fmt_frac(Fraction(1, 3 * w))}$",
            rf"${fmt_frac(Fraction(1, 4 * w))}$",
        ],
        misc_codes=("hm_hist_height_as_freq", "hm_ineq_endpt_eq_err", "formula_misapplied"),
        explanation_zh=rf"各矩形面积之和等于 $1$：${w}(a + 3a + a) = {5 * w}a = 1 \implies a = \frac{{1}}{{{5 * w}}}$（注意乘以组距 ${w}$）。",
        explanation_en=rf"Total area ${w}(a+3a+a)=1 \implies a = {fmt_frac(a_val)}$.",
        steps_zh=(
            rf"第1步（列总面积方程）：${w}(a + 3a + a) = 1$。",
            rf"第2步（求解参数）：${5 * w}a = 1 \implies a = {fmt_frac(a_val)}$。",
            rf"第3步（估计均值）：组中值加权平均可得 $\bar{{x}} = {mean_v:g}$。",
        ),
    )


def _hm_u08_t09_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    p1 = rng.choice([Fraction(1, 2), Fraction(2, 5), Fraction(3, 5)])
    p2 = rng.choice([Fraction(1, 3), Fraction(1, 4)])
    if unseen:
        p_union = p1 + p2 - p1 * p2
        return kc_spec(
            stem_zh=rf"设事件 $A, B$ 相互独立且 $P(A)={fmt_frac(p1)}, P(B)={fmt_frac(p2)}$，则 $P(AB)$ 与并事件 $P(A \cup B)$ 分别为：",
            stem_en=rf"If $A$ and $B$ are independent with $P(A)={fmt_frac(p1)}$ and $P(B)={fmt_frac(p2)}$, find $P(AB)$ and $P(A\cup B)$:",
            correct_zh=rf"$P(AB)={fmt_frac(p1 * p2)}$，$P(A\cup B)={fmt_frac(p_union)}$",
            correct_en=rf"$P(AB)={fmt_frac(p1 * p2)}$, $P(A\cup B)={fmt_frac(p_union)}$",
            distractors_zh=[
                rf"$P(AB)={fmt_frac(p1 * p2)}$，$P(A\cup B)={fmt_frac(p1 + p2)}$",
                rf"$P(AB)=0$，$P(A\cup B)={fmt_frac(p1 + p2)}$",
                rf"$P(AB)={fmt_frac(p1 + p2)}$，$P(A\cup B)={fmt_frac(p_union)}$",
            ],
            distractors_en=[
                rf"$P(AB)={fmt_frac(p1 * p2)}$, $P(A\cup B)={fmt_frac(p1 + p2)}$",
                rf"$P(AB)=0$, $P(A\cup B)={fmt_frac(p1 + p2)}$",
                rf"$P(AB)={fmt_frac(p1 + p2)}$, $P(A\cup B)={fmt_frac(p_union)}$",
            ],
            misc_codes=("hm_mutually_excl_vs_indep", "hm_prob_union_double_count", "converse_confusion"),
            explanation_zh=rf"独立事件满足 $P(AB)=P(A)P(B)={fmt_frac(p1 * p2)} > 0$（并不互斥！）；由容斥原理 $P(A\cup B) = P(A)+P(B)-P(AB) = {fmt_frac(p_union)}$。",
            explanation_en=rf"Independence gives $P(AB)={fmt_frac(p1 * p2)}$ and inclusion-exclusion gives $P(A\cup B)={fmt_frac(p_union)}$.",
            steps_zh=(
                rf"第1步（算积事件）：$P(AB)=P(A)P(B)={fmt_frac(p1*p2)}$。",
                rf"第2步（用容斥原理）：$P(A)+P(B)-P(AB)={fmt_frac(p_union)}$。",
                "第3步（防混互斥）：独立事件可同时发生，不能直接相加。",
            ),
        )
    return kc_spec(
        stem_zh=rf"两随机事件 $A, B$ 满足 $P(A) = {fmt_frac(p1)} > 0$，$P(B) = {fmt_frac(p2)} > 0$。若 $A$ 与 $B$ 互斥，则关于“$A$ 与 $B$ 是否相互独立”的结论正确的是：",
        stem_en=rf"Events $A, B$ have $P(A)={fmt_frac(p1)}>0$ and $P(B)={fmt_frac(p2)}>0$. If $A$ and $B$ are mutually exclusive, are they independent?",
        correct_zh="一定不独立",
        correct_en="Cannot be independent ($P(AB)=0 \\neq P(A)P(B)$)",
        distractors_zh=[
            "一定相互独立",
            "可能独立也可能不独立",
            "同时满足 $P(A\\cup B) = P(A) + P(B) - P(A)P(B)$",
        ],
        distractors_en=[
            "Must be independent",
            "May or may not be independent",
            "Satisfies $P(A\\cup B)=P(A)+P(B)-P(A)P(B)$",
        ],
        misc_codes=("hm_mutually_excl_vs_indep", "hm_prob_union_double_count", "converse_confusion"),
        explanation_zh=rf"互斥意味着不能同时发生即 $P(AB)=0$；而 $P(A)P(B)={fmt_frac(p1*p2)} > 0 \neq 0$，违背相互独立充要定义 $P(AB)=P(A)P(B)$，故正概率两事件互斥必不独立！",
        explanation_en=rf"Mutually exclusive implies $P(AB)=0$, while $P(A)P(B)={fmt_frac(p1*p2)}>0$, violating independence.",
        steps_zh=(
            "第1步（互斥性质）：$A, B$ 互斥 $\\implies P(AB) = 0$。",
            rf"第2步（对比独立定义）：$P(A)P(B) = {fmt_frac(p1 * p2)} > 0$。",
            "第3步（下结论）：两者不相等，故必不独立。",
        ),
    )


def _hm_u09_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([1, 2])
    b = rng.choice([1, 3])
    c = rng.choice([2, 3])
    if unseen:
        # u=(1, a, 0), v=(0, b, c) -> take y=-b? Let's take x=a*c, y=-c, z=b -> x + a*y = 0, b*y + c*z = 0
        nx, ny, nz = a * c, -c, b
        return kc_spec(
            stem_zh=rf"在空间直角坐标系中，平面 $\alpha$ 内的两个不共线向量为 $\vec{{u}} = (1, {a}, 0)$ 与 $\vec{{v}} = (0, {b}, {c})$，通过列齐次方程组并赋非零值，求平面 $\alpha$ 的一个法向量 $\vec{{n}}$：",
            stem_en=rf"Plane $\alpha$ contains $\vec{{u}}=(1, {a}, 0)$ and $\vec{{v}}=(0, {b}, {c})$. Find a normal vector $\vec{{n}}$:",
            correct_zh=rf"$({nx}, {ny}, {nz})$",
            correct_en=rf"$({nx}, {ny}, {nz})$",
            distractors_zh=[
                rf"$({nx}, {-ny}, {nz})$",
                "$(0, 0, 0)$",
                rf"$({a}, {b}, {c})$",
            ],
            distractors_en=[
                rf"$({nx}, {-ny}, {nz})$",
                "$(0, 0, 0)$",
                rf"$({a}, {b}, {c})$",
            ],
            misc_codes=("hm_normal_vec_zero_or_sign", "hm_vec_collinear_coord_err", "hm_space_coord_axis_nonorthog"),
            explanation_zh=rf"设 $\vec{{n}}=(x,y,z)$，列 $x+{a}y=0$ 与 ${b}y+{c}z=0$；巧取 $y={ny}$ 得 $x={nx}, z={nz}$，验证 $\vec{{n}}\cdot\vec{{u}}=0$ 且 $\vec{{n}}\cdot\vec{{v}}=0$。",
            explanation_en=rf"Solving $x+{a}y=0$ and ${b}y+{c}z=0$ with $y={ny}$ gives $({nx}, {ny}, {nz})$.",
            steps_zh=(
                rf"第1步（列齐次组）：$x+{a}y=0$，${b}y+{c}z=0$。",
                rf"第2步（巧赋非零值）：令 $y={ny}$ 解得 $x={nx}, z={nz}$。",
                rf"第3步（排除零向量）：得法向量 $({nx}, {ny}, {nz})$。",
            ),
        )
    # u=(a, 0, b), v=(0, c, b) -> n=(b*c, a*b, -a*c)
    nx, ny, nz = b * c, a * b, -a * c
    return kc_spec(
        stem_zh=rf"已知平面内两不共线向量 $\vec{{u}} = ({a}, 0, {b})$ 和 $\vec{{v}} = (0, {c}, {b})$，利用法向量方程组 $\vec{{n}}\cdot\vec{{u}}=0, \vec{{n}}\cdot\vec{{v}}=0$ 求得的一个非零法向量 $\vec{{n}}$ 为：",
        stem_en=rf"Given $\vec{{u}}=({a}, 0, {b})$ and $\vec{{v}}=(0, {c}, {b})$ in a plane, find a nonzero normal vector $\vec{{n}}$:",
        correct_zh=rf"$({nx}, {ny}, {nz})$",
        correct_en=rf"$({nx}, {ny}, {nz})$",
        distractors_zh=[
            rf"$({nx}, {ny}, {-nz})$",
            "$(0, 0, 0)$",
            rf"$({nx}, {-ny}, {nz})$",
        ],
        distractors_en=[
            rf"$({nx}, {ny}, {-nz})$",
            "$(0, 0, 0)$",
            rf"$({nx}, {-ny}, {nz})$",
        ],
        misc_codes=("hm_normal_vec_zero_or_sign", "hm_vec_collinear_coord_err", "hm_space_coord_axis_nonorthog"),
        explanation_zh=rf"由 ${a}x+{b}z=0$ 与 ${c}y+{b}z=0$，巧取 $z={nz}$ 得 $x={nx}, y={ny}$，即 $\vec{{n}}=({nx}, {ny}, {nz})$。",
        explanation_en=rf"With $z={nz}$, ${a}x+{b}z=0$ and ${c}y+{b}z=0$ give $({nx}, {ny}, {nz})$.",
        steps_zh=(
            rf"第1步（列点积为零）：${a}x+{b}z=0$ 且 ${c}y+{b}z=0$。",
            rf"第2步（赋非零值）：取 $z={nz}$ 消分数得 $x={nx}, y={ny}$。",
            rf"第3步（回代验正负）：$({nx}, {ny}, {nz})$。",
        ),
    )


def _hm_u09_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([1, 2])
    if unseen:
        # d=(k, k, 0), n=(k, 0, k) -> sin theta = 1/2, ask cos theta = sqrt(3)/2!
        return kc_spec(
            stem_zh=rf"已知直线 $l$ 的方向向量 $\vec{{d}} = ({k}, {k}, 0)$，平面 $\alpha$ 的法向量 $\vec{{n}} = ({k}, 0, {k})$，求直线 $l$ 与平面 $\alpha$ 所成角 $\theta$ 的余弦值 $\cos\theta$：",
            stem_en=rf"Line $l$ has direction $\vec{{d}}=({k},{k},0)$ and plane $\alpha$ has normal $\vec{{n}}=({k},0,{k})$. Find $\cos\theta$ of the line-plane angle $\theta$:",
            correct_zh=r"$\frac{\sqrt{3}}{2}$",
            correct_en=r"$\frac{\sqrt{3}}{2}$",
            distractors_zh=[
                r"$\frac{1}{2}$",
                r"$-\frac{1}{2}$",
                r"$\frac{\sqrt{2}}{2}$",
            ],
            distractors_en=[
                r"$\frac{1}{2}$",
                r"$-\frac{1}{2}$",
                r"$\frac{\sqrt{2}}{2}$",
            ],
            misc_codes=("hm_line_plane_sin_cos_swap", "hm_normal_vec_zero_or_sign", "hm_space_coord_axis_nonorthog"),
            explanation_zh=rf"先算线面角正弦值 $\sin\theta = |\cos\langle\vec{{d}},\vec{{n}}\rangle| = \frac{{{k}^2}}{{\sqrt{{2}}{k}\cdot\sqrt{{2}}{k}}} = \frac{{1}}{{2}}$，因 $\theta\in[0,\frac{{\pi}}{{2}}]$ 故 $\cos\theta = \sqrt{{1-\sin^2\theta}} = \frac{{\sqrt{{3}}}}{{2}}$。",
            explanation_en=r"$\sin\theta = |\cos\langle\vec{d},\vec{n}\rangle| = 1/2$, so $\cos\theta = \sqrt{1-(1/2)^2} = \sqrt{3}/2$.",
            steps_zh=(
                "第1步（求线面角正弦）：$\\sin\\theta = |\\cos\\langle\\vec{d},\\vec{n}\\rangle| = \\frac{1}{2}$。",
                "第2步（同角转换）：$\\cos\\theta = \\sqrt{1 - \\sin^2\\theta}$。",
                "第3步（定值）：$\\cos\\theta = \\frac{\\sqrt{3}}{2}$。",
            ),
        )
    # d=(k, 2k, 2k) |d|=3k, n=(0, 0, 1) -> sin theta = 2/3
    return kc_spec(
        stem_zh=rf"建系求法向量后算得直线 $l$ 的方向向量 $\vec{{d}} = ({k}, {2 * k}, {2 * k})$，底面法向量 $\vec{{n}} = (0, 0, 1)$，则直线 $l$ 与底面所成角 $\theta$ 的正弦值 $\sin\theta$ 为：",
        stem_en=rf"Line $l$ has direction $\vec{{d}}=({k},{2*k},{2*k})$ and plane normal $\vec{{n}}=(0,0,1)$. Find $\sin\theta$:",
        correct_zh=r"$\frac{2}{3}$",
        correct_en=r"$\frac{2}{3}$",
        distractors_zh=[
            r"$\frac{\sqrt{5}}{3}$",
            r"$\frac{1}{3}$",
            r"$\frac{2}{\sqrt{5}}$",
        ],
        distractors_en=[
            r"$\frac{\sqrt{5}}{3}$",
            r"$\frac{1}{3}$",
            r"$\frac{2}{\sqrt{5}}$",
        ],
        misc_codes=("hm_line_plane_sin_cos_swap", "hm_normal_vec_zero_or_sign", "hm_space_coord_axis_nonorthog"),
        explanation_zh=rf"线面角正弦值公式 $\sin\theta = \frac{{|\vec{{d}}\cdot\vec{{n}}|}}{{|\vec{{d}}||\vec{{n}}|}} = \frac{{{2 * k}}}{{\sqrt{{{k}^2+4{k}^2+4{k}^2}}\cdot 1}} = \frac{{{2 * k}}}{{{3 * k}}} = \frac{{2}}{{3}}$。",
        explanation_en=rf"$\sin\theta = |\vec{{d}}\cdot\vec{{n}}| / (|\vec{{d}}||\vec{{n}}|) = {2*k}/(3{k}) = 2/3$.",
        steps_zh=(
            rf"第1步（算向量模与点积）：$|\vec{{d}}|={3*k}$，$\vec{{d}}\cdot\vec{{n}}={2*k}$。",
            "第2步（代入线面角公式）：$\\sin\\theta = |\\cos\\langle\\vec{d},\\vec{n}\\rangle|$。",
            "第3步（得正弦值）：$\\frac{2}{3}$。",
        ),
    )


def _hm_u10_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    x0 = rng.choice([2, 3, 4])
    y0 = rng.choice([1, 5])
    if unseen:
        # Line through (x0, y0) with equal intercepts on axes (or x=x0 + slope k) -> let's do distance from origin to line through (x0, y0)
        return kc_spec(
            stem_zh=rf"过点 $P({x0}, {y0})$ 作直线 $l$ 使原点 $O(0,0)$ 到直线 $l$ 的距离为 ${x0}$，若直接设点斜式 $y - {y0} = k(x - {x0})$ 会漏掉哪条斜率不存在的直线？",
            stem_en=rf"Lines through $P({x0}, {y0})$ at distance ${x0}$ from the origin: using $y - {y0} = k(x - {x0})$ misses which vertical line?",
            correct_zh=rf"$x = {x0}$",
            correct_en=rf"$x = {x0}$",
            distractors_zh=[
                rf"$y = {y0}$",
                rf"$x = -{x0}$",
                "不存在漏解",
            ],
            distractors_en=[
                rf"$y = {y0}$",
                rf"$x = -{x0}$",
                "No line is missed",
            ],
            misc_codes=("hm_line_slope_undef", "hm_line_intercept_zero_miss", "hm_inclination_slope_mono_break"),
            explanation_zh=rf"点斜式只能表示斜率存在的直线；检验垂直于 $x$ 轴的直线 $x = {x0}$，原点到其距离恰好等于 ${x0}$，故漏掉 $x = {x0}$。",
            explanation_en=rf"Point-slope form omits vertical lines; checking $x = {x0}$ gives distance ${x0}$ from origin.",
            steps_zh=(
                "第1步（意识点斜式盲区）：点斜式无法表示斜率不存在的直线。",
                rf"第2步（单列竖直分支）：检验 $x = {x0}$ 到原点距离为 $|{x0}| = {x0}$。",
                rf"第3步（补全方程）：必须补上 $x = {x0}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"求过点 $P({x0}, {y0})$ 且在两坐标轴上截距的绝对值相等（或斜率不存在）中，强制单独检验斜率不存在时得到的垂直于 $x$ 轴且过点 $P$ 的直线方程：",
        stem_en=rf"Write the equation of the vertical line (undefined slope) passing through $P({x0}, {y0})$:",
        correct_zh=rf"$x = {x0}$",
        correct_en=rf"$x = {x0}$",
        distractors_zh=[
            rf"$y = {y0}$",
            rf"$y - {y0} = x - {x0}$",
            rf"$x + y = {x0 + y0}$",
        ],
        distractors_en=[
            rf"$y = {y0}$",
            rf"$y - {y0} = x - {x0}$",
            rf"$x + y = {x0 + y0}$",
        ],
        misc_codes=("hm_line_slope_undef", "hm_line_intercept_zero_miss", "hm_inclination_slope_mono_break"),
        explanation_zh=rf"倾斜角为 $90^\circ$ 的直线斜率不存在，所有点横坐标恒为 $x_0={x0}$，方程为 $x = {x0}$。",
        explanation_en=rf"A vertical line through $({x0}, {y0})$ has undefined slope and equation $x = {x0}$.",
        steps_zh=(
            "第1步（分两类讨论）：斜率不存在 vs 斜率存在。",
            rf"第2步（写竖直直线）：过点 $({x0}, {y0})$ 且垂直于 $x$ 轴的直线为 $x = {x0}$。",
            "第3步（防混淆）：$y = y_0$ 是水平直线（斜率为 $0$）。",
        ),
    )


def _hm_u10_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r = rng.choice([3, 4, 5])
    if unseen:
        # Tangent length from P(r+2, r) to circle x^2 + y^2 = r^2? Let's use clean Pythagorean: |PC|=5, r=3 -> tangent len=4; |PC|=13, r=5 -> 12
        pc, r_c, tlen = rng.choice([(5, 3, 4), (13, 5, 12), (10, 6, 8)])
        return kc_spec(
            stem_zh=rf"已知圆 $C$ 的半径为 $r = {r_c}$，圆外一点 $P$ 到圆心 $C$ 的距离 $|PC| = {pc}$，则过点 $P$ 向圆 $C$ 所作两条切线的条数及切线长分别为：",
            stem_en=rf"A circle $C$ has radius $r={r_c}$ and external point $P$ has $|PC|={pc}$. Number of tangents from $P$ and tangent length:",
            correct_zh=rf"$2$ 条，切线长 ${tlen}$",
            correct_en=rf"$2$ tangents, length ${tlen}$",
            distractors_zh=[
                rf"$1$ 条，切线长 ${tlen}$",
                rf"$2$ 条，切线长 ${pc - r_c}$",
                rf"$2$ 条，切线长 $\sqrt{{{pc * pc + r_c * r_c}}}$",
            ],
            distractors_en=[
                rf"$1$ tangent, length ${tlen}$",
                rf"$2$ tangents, length ${pc - r_c}$",
                rf"$2$ tangents, length $\sqrt{{{pc * pc + r_c * r_c}}}$",
            ],
            misc_codes=("hm_circle_tangent_ext_one_line", "hm_line_slope_undef", "formula_misapplied"),
            explanation_zh=rf"过圆外一点必有两条切线（若用点斜式只解出一个 $k$，另一条必为斜率不存在的竖直线）；切线长公式 $l = \sqrt{{|PC|^2 - r^2}} = \sqrt{{{pc}^2 - {r_c}^2}} = {tlen}$。",
            explanation_en=rf"From outside a circle there are $2$ tangents, each of length $\sqrt{{|PC|^2 - r^2}} = {tlen}$.",
            steps_zh=(
                "第1步（定切线条数）：圆外一点必有 $2$ 条切线。",
                rf"第2步（算切线长）：$\sqrt{{|PC|^2 - r^2}} = \sqrt{{{pc}^2 - {r_c}^2}} = {tlen}$。",
                "第3步（防漏解）：若斜率只求出一条，须补斜率不存在的切线。",
            ),
        )
    scale = rng.choice([1, 2])
    r_c = 5 * scale
    d = 3 * scale
    chord = 8 * scale
    return kc_spec(
        stem_zh=rf"利用垂径定理求弦长：圆 $x^2 + y^2 = {r_c * r_c}$ 被直线 $3x + 4y - {5 * d} = 0$ 所截得的弦长 $L$ 为：",
        stem_en=rf"Using the perpendicular chord theorem, find the chord length cut from $x^2+y^2={r_c * r_c}$ by $3x+4y-{5 * d}=0$:",
        correct_zh=rf"${chord}$",
        correct_en=rf"${chord}$",
        distractors_zh=[rf"${chord // 2}$", rf"${d}$", rf"${2 * r_c}$"],
        distractors_en=[rf"${chord // 2}$", rf"${d}$", rf"${2 * r_c}$"],
        misc_codes=("hm_circle_tangent_ext_one_line", "hm_line_slope_undef", "formula_misapplied"),
        explanation_zh=rf"圆心 $(0,0)$ 到直线距离 $d = \frac{{|{5 * d}|}}{{\sqrt{{3^2+4^2}}}} = {d}$，半弦长 $\sqrt{{r^2-d^2}} = {chord // 2}$，故全弦长 $L = 2\sqrt{{r^2-d^2}} = {chord}$。",
        explanation_en=rf"Distance $d={d}$, so full chord length $2\sqrt{{{r_c}^2-{d}^2}} = {chord}$.",
        steps_zh=(
            rf"第1步（算圆心到线距）：$d = {d}$。",
            rf"第2步（用垂径定理）：半弦长 $= \sqrt{{{r_c}^2 - {d}^2}} = {chord // 2}$。",
            rf"第3步（乘以 $2$）：全弦长 $L = {chord}$。",
        ),
    )


def _hm_u11_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a, b, c = rng.choice([(5, 4, 3), (5, 3, 4), (10, 6, 8)])
    if unseen:
        # Area of focal triangle with angle F1PF2 = 60 deg: S = b^2 * tan(60/2) = b^2 / sqrt(3)
        return kc_spec(
            stem_zh=rf"椭圆 $\frac{{x^2}}{{{a * a}}} + \frac{{y^2}}{{{b * b}}} = 1$ 上一点 $P$ 与两焦点 $F_1, F_2$ 构成焦点三角形 $\triangle PF_1F_2$，若 $\angle F_1PF_2 = 90^\circ$，则 $\triangle PF_1F_2$ 的面积为：",
            stem_en=rf"On ellipse $\frac{{x^2}}{{{a*a}}}+\frac{{y^2}}{{{b*b}}}=1$, $\angle F_1PF_2 = 90^\circ$. Find the area of focal triangle $\triangle PF_1F_2$:",
            correct_zh=rf"${b * b}$",
            correct_en=rf"${b * b}$",
            distractors_zh=[rf"${2 * b * b}$", rf"${a * b}$", rf"${c * c}$"],
            distractors_en=[rf"${2 * b * b}$", rf"${a * b}$", rf"${c * c}$"],
            misc_codes=("hm_conic_focus_ecc_err", "hm_ellipse_hyperb_def_boundary", "formula_misapplied"),
            explanation_zh=rf"由焦点三角形面积公式 $S = b^2 \tan\frac{{\theta}}{{2}}$，当 $\theta = 90^\circ$ 时 $\tan 45^\circ = 1$，故 $S = b^2 = {b * b}$。",
            explanation_en=rf"Focal triangle area $S = b^2\tan(\theta/2) = b^2\tan 45^\circ = {b * b}$.",
            steps_zh=(
                rf"第1步（联立椭圆定义与勾股）：$|PF_1|+|PF_2|={2*a}$ 且 $|PF_1|^2+|PF_2|^2=4c^2$。",
                rf"第2步（求乘积）：$|PF_1||PF_2| = 2b^2 = {2 * b * b}$。",
                rf"第3步（求面积）：$S = \frac{{1}}{{2}}|PF_1||PF_2| = b^2 = {b * b}$。",
            ),
        )
    e = Fraction(c, a)
    return kc_spec(
        stem_zh=rf"椭圆 $\frac{{x^2}}{{{a * a}}} + \frac{{y^2}}{{{b * b}}} = 1$ 的左右焦点为 $F_1, F_2$，$P$ 为椭圆上任意一点（不共线），则焦点三角形 $\triangle PF_1F_2$ 的周长与椭圆离心率分别是：",
        stem_en=rf"For ellipse $\frac{{x^2}}{{{a*a}}}+\frac{{y^2}}{{{b*b}}}=1$, find the perimeter of $\triangle PF_1F_2$ and eccentricity $e$:",
        correct_zh=rf"周长 ${2 * a + 2 * c}$，$e = {fmt_frac(e)}$",
        correct_en=rf"Perimeter ${2 * a + 2 * c}$, $e = {fmt_frac(e)}$",
        distractors_zh=[
            rf"周长 ${2 * a}$，$e = {fmt_frac(e)}$",
            rf"周长 ${2 * a + 2 * c}$，$e = {fmt_frac(Fraction(b, a))}$",
            rf"周长 ${2 * a + 2 * c}$，$e = {fmt_frac(Fraction(c, b))}$",
        ],
        distractors_en=[
            rf"Perimeter ${2 * a}$, $e = {fmt_frac(e)}$",
            rf"Perimeter ${2 * a + 2 * c}$, $e = {fmt_frac(Fraction(b, a))}$",
            rf"Perimeter ${2 * a + 2 * c}$, $e = {fmt_frac(Fraction(c, b))}$",
        ],
        misc_codes=("hm_conic_focus_ecc_err", "hm_ellipse_hyperb_def_boundary", "formula_misapplied"),
        explanation_zh=rf"由椭圆定义 $|PF_1|+|PF_2|=2a={2*a}$，焦距 $|F_1F_2|=2c={2*c}$，故周长为 $2a+2c={2*a+2*c}$；离心率 $e=\frac{{c}}{{a}}={fmt_frac(e)}$。",
        explanation_en=rf"Perimeter is $|PF_1|+|PF_2|+|F_1F_2|=2a+2c={2*a+2*c}$; eccentricity $e=c/a={fmt_frac(e)}$.",
        steps_zh=(
            rf"第1步（算 $c$）：$c = \sqrt{{{a}^2 - {b}^2}} = {c}$。",
            rf"第2步（算焦点三角形周长）：$2a + 2c = {2 * a + 2 * c}$。",
            rf"第3步（算离心率）：$e = \frac{{c}}{{a}} = {fmt_frac(e)}$。",
        ),
    )


def _hm_u11_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    p, q = rng.choice([(3, 4), (5, 12)])
    h = int(math.isqrt(p * p + q * q))
    e1 = Fraction(h, p)
    e2 = Fraction(h, q)
    if unseen:
        return kc_spec(
            stem_zh=rf"已知双曲线的离心率 $e = {fmt_frac(e1)}$ 且半焦距 $c = {h}$（焦点在 $x$ 轴上，实半轴 $a={p}$），则双曲线的焦点到一条渐近线的距离为：",
            stem_en=rf"A hyperbola has eccentricity $e={fmt_frac(e1)}$, $c={h}$, and $a={p}$. Distance from a focus to an asymptote:",
            correct_zh=rf"${q}$",
            correct_en=rf"${q}$",
            distractors_zh=[rf"${p}$", rf"${h}$", rf"${fmt_frac(Fraction(p * q, h))}$"],
            distractors_en=[rf"${p}$", rf"${h}$", rf"${fmt_frac(Fraction(p * q, h))}$"],
            misc_codes=("hm_hyperb_asymp_axis_swap", "hm_conic_focus_ecc_err", "hm_abs_neg_branch_drop"),
            explanation_zh=rf"由 $b = \sqrt{{c^2 - a^2}} = \sqrt{{{h}^2 - {p}^2}} = {q}$，双曲线焦点到渐近线的距离恒等于虚半轴长 $b = {q}$。",
            explanation_en=rf"Distance from a hyperbola focus to its asymptote always equals $b = \sqrt{{c^2-a^2}} = {q}$.",
            steps_zh=(
                rf"第1步（求虚半轴 $b$）：$b = \sqrt{{{h}^2 - {p}^2}} = {q}$。",
                "第2步（用几何性质）：焦点 $(c,0)$ 到 $bx - ay = 0$ 的距离为 $\\frac{bc}{\\sqrt{a^2+b^2}} = b$。",
                rf"第3步（定值）：距离为 ${q}$。",
            ),
        )
    slope = Fraction(q, p)
    return kc_spec(
        stem_zh=rf"已知双曲线的两条渐近线方程为 $y = \pm {fmt_frac(slope)}x$（未指明焦点在哪个坐标轴上），则该双曲线离心率 $e$ 的所有可能值为：",
        stem_en=rf"A hyperbola has asymptotes $y = \pm {fmt_frac(slope)}x$ (focal axis unspecified). Possible eccentricities $e$:",
        correct_zh=rf"${fmt_frac(e1)}$ 或 ${fmt_frac(e2)}$",
        correct_en=rf"${fmt_frac(e1)}$ or ${fmt_frac(e2)}$",
        distractors_zh=[
            rf"只有 ${fmt_frac(e1)}$",
            rf"只有 ${fmt_frac(e2)}$",
            rf"${fmt_frac(Fraction(p, q))}$ 或 ${fmt_frac(Fraction(q, p))}$",
        ],
        distractors_en=[
            rf"Only ${fmt_frac(e1)}$",
            rf"Only ${fmt_frac(e2)}$",
            rf"${fmt_frac(Fraction(p, q))}$ or ${fmt_frac(Fraction(q, p))}$",
        ],
        misc_codes=("hm_hyperb_asymp_axis_swap", "hm_conic_focus_ecc_err", "hm_abs_neg_branch_drop"),
        explanation_zh=rf"焦点在 $x$ 轴时 $\frac{{b}}{{a}}={fmt_frac(slope)} \implies e = \sqrt{{1+(b/a)^2}} = {fmt_frac(e1)}$；焦点在 $y$ 轴时 $\frac{{a}}{{b}}={fmt_frac(slope)} \implies e = \sqrt{{1+(b/a)^2}} = {fmt_frac(e2)}$，必分两解！",
        explanation_en=rf"Without knowing the focal axis, both $b/a={fmt_frac(slope)}$ ($e={fmt_frac(e1)}$) and $a/b={fmt_frac(slope)}$ ($e={fmt_frac(e2)}$) are valid.",
        steps_zh=(
            rf"第1步（焦点在 $x$ 轴）：$b/a={fmt_frac(slope)} \implies e={fmt_frac(e1)}$。",
            rf"第2步（焦点在 $y$ 轴）：$a/b={fmt_frac(slope)} \implies e={fmt_frac(e2)}$。",
            "第3步（防漏解）：焦点轴未知时必须保留两个离心率解。",
        ),
    )


def _hm_u11_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    if unseen:
        return kc_spec(
            stem_zh=rf"直线与抛物线 $y^2 = {2 * k}x$ 联立时，为了避免讨论斜率不存在且化简消元（消去 $x$），下列最规范的设法与联立首步判别是：",
            stem_en=rf"When intersecting a line through $(1,0)$ with parabola $y^2={2*k}x$, what is the standard line parameterization and discriminant check?",
            correct_zh=rf"反设 $x = my + t$，消去 $x$ 得 $y^2 - {2 * k}my - {2 * k}t = 0$，再验 $\Delta > 0$",
            correct_en=rf"Set $x=my+t$, eliminate $x$ to get $y^2-{2*k}my-{2*k}t=0$, then check $\Delta>0$",
            distractors_zh=[
                r"直接设 $y = kx + b$ 消元，无需考虑斜率不存在且无需验 $\Delta > 0$",
                "直接套用韦达定理 $y_1 + y_2$，联立后不用检验二次项系数 $A \\neq 0$",
                "反设 $x = my + t$ 同样会漏掉斜率不存在的竖直直线",
            ],
            distractors_en=[
                "Use $y=kx+b$ without checking undefined slope or $\\Delta>0$",
                "Apply Vieta without checking $A \\neq 0$",
                "Using $x=my+t$ also misses vertical lines",
            ],
            misc_codes=("hm_conic_vieta_delta_miss", "hm_line_slope_undef", "hm_quad_ineq_param_a0_miss"),
            explanation_zh="反设 $x = my + t$ 可直接覆盖竖直直线 $x = t$（$m=0$），只需单独排除水平直线 $y = 0$；消元后必验二次项非零且 $\\Delta > 0$ 方可使用韦达定理。",
            explanation_en="Setting $x=my+t$ captures vertical lines ($m=0$); always verify $A\\neq 0$ and $\\Delta>0$ before Vieta.",
            steps_zh=(
                "第1步（选反设）：设 $x = my + t$ 覆盖竖直线。",
                rf"第2步（消元化标准型）：$y^2 - {2*k}my - {2*k}t = 0$。",
                "第3步（验 $\\Delta>0$ 后写韦达）：保证两交点真实存在。",
            ),
        )
    return kc_spec(
        stem_zh=rf"在直线 $y = kx + {k}$ 与双曲线 $x^2 - y^2 = 1$ 联立消元得到 $(1 - k^2)x^2 - {2 * k}kx - {k * k + 1} = 0$ 后，欲保证两曲线有两个不同交点，应用韦达定理前必须检验哪两项？",
        stem_en=rf"After eliminating $y$ between $y=kx+{k}$ and $x^2-y^2=1$ to get $(1-k^2)x^2-{2*k}kx-{k*k+1}=0$, what two checks precede Vieta's formulas for 2 distinct intersections?",
        correct_zh="先验二次项系数 $1 - k^2 \\neq 0$，再验判别式 $\\Delta > 0$",
        correct_en="Check leading coefficient $1 - k^2 \\neq 0$ and discriminant $\\Delta > 0$",
        distractors_zh=[
            "只需检验 $\\Delta \\ge 0$，二次项系数 $1 - k^2$ 可任意取值",
            "直接写出 $x_1 + x_2 = \\frac{2k^2}{1 - k^2}$，无需检验 $\\Delta$ 符号",
            "只需检验 $1 - k^2 > 0$，无需检验判别式 $\\Delta$",
        ],
        distractors_en=[
            "Only $\\Delta \\ge 0$ is needed",
            "Write Vieta directly without checking $\\Delta$",
            "Only $1 - k^2 > 0$ is needed",
        ],
        misc_codes=("hm_conic_vieta_delta_miss", "hm_line_slope_undef", "hm_quad_ineq_param_a0_miss"),
        explanation_zh="联立消元规范前三步为：设线→验二次项系数 $A\\neq 0$（双曲线中 $1-k^2=0$ 对应与渐近线平行仅一交点）→验 $\\Delta > 0$→写韦达定理。",
        explanation_en="Always verify leading term $A \\neq 0$ (no asymptote-parallel degeneration) and $\\Delta > 0$ before Vieta.",
        steps_zh=(
            "第1步（验二次项非零）：$1 - k^2 \\neq 0$。",
            "第2步（验判别式严格大于零）：$\\Delta > 0$。",
            "第3步（安全写韦达）：两根和与积才有实数交点意义。",
        ),
    )


def _hm_u12_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    c = rng.choice([1, 2, 3])
    if unseen:
        # S_n = 2^n + c -> a_1 = 2 + c, n>=2: a_n = 2^{n-1}
        a1 = 2 + c
        return kc_spec(
            stem_zh=rf"已知数列 $\{{a_n\}}$ 的前 $n$ 项和 $S_n = 2^n + {c}$，则其通项公式 $a_n$ 必须写为：",
            stem_en=rf"A sequence has partial sums $S_n = 2^n + {c}$. Find its general term $a_n$:",
            correct_zh=rf"$a_n = \begin{{cases}} {a1}, & n = 1 \\ 2^{{n-1}}, & n \ge 2 \end{{cases}}$",
            correct_en=rf"$a_1={a1}$ and $a_n=2^{{n-1}}$ for $n \ge 2$",
            distractors_zh=[
                "$a_n = 2^{n-1}$（$n \\in \\mathbb{N}^*$）",
                rf"$a_n = 2^{{n-1}} + {c}$（$n \in \mathbb{{N}}^*$）",
                r"$a_n = \begin{cases} 1, & n = 1 \\ 2^{n-1}, & n \ge 2 \end{cases}$",
            ],
            distractors_en=[
                "$a_n = 2^{n-1}$ for all $n \\ge 1$",
                rf"$a_n = 2^{{n-1}} + {c}$ for all $n \ge 1$",
                "$a_1 = 1$ and $a_n = 2^{n-1}$ for $n \\ge 2$",
            ],
            misc_codes=("hm_seq_n1_not_checked", "sign_inversion", "hm_piecewise_branch_err"),
            explanation_zh=rf"当 $n=1$ 时 $a_1 = S_1 = 2^1+{c}={a1}$；当 $n\ge 2$ 时 $a_n = S_n - S_{{n-1}} = 2^{{n-1}}$。因 $n=1$ 代入 $2^{{n-1}}$ 得 $1 \neq {a1}$，故不能合并，必写分段式。",
            explanation_en=rf"$a_1=S_1={a1}$ while $S_n-S_{{n-1}}=2^{{n-1}}$ gives $1$ at $n=1$, so piecewise form is mandatory.",
            steps_zh=(
                rf"第1步（单算首项）：$a_1 = S_1 = {a1}$。",
                "第2步（作差求 $n\\ge 2$）：$a_n = S_n - S_{n-1} = 2^{n-1}$。",
                rf"第3步（检验能否合并）：$2^0 = 1 \neq {a1}$，保留分段表达式。",
            ),
        )
    a1 = 1 + c
    return kc_spec(
        stem_zh=rf"已知数列 $\{{a_n\}}$ 的前 $n$ 项和 $S_n = n^2 + {c}$，分两步求 $a_1$ 与 $a_n$（$n \ge 2$）后的规范分段通项是：",
        stem_en=rf"If $S_n = n^2 + {c}$, write the proper piecewise formula for $a_n$:",
        correct_zh=rf"$a_n = \begin{{cases}} {a1}, & n = 1 \\ 2n - 1, & n \ge 2 \end{{cases}}$",
        correct_en=rf"$a_1 = {a1}$ and $a_n = 2n - 1$ for $n \ge 2$",
        distractors_zh=[
            "$a_n = 2n - 1$",
            rf"$a_n = 2n - 1 + {c}$（对所有 $n \ge 1$）",
            r"$a_n = \begin{cases} 1, & n = 1 \\ 2n - 1, & n \ge 2 \end{cases}$",
        ],
        distractors_en=[
            "$a_n = 2n - 1$ for all $n \\ge 1$",
            rf"$a_n = 2n - 1 + {c}$ for all $n \ge 1$",
            "$a_1 = 1$ and $a_n = 2n - 1$ for $n \\ge 2$",
        ],
        misc_codes=("hm_seq_n1_not_checked", "sign_inversion", "hm_piecewise_branch_err"),
        explanation_zh=rf"$n=1$ 时 $a_1 = S_1 = 1 + {c} = {a1}$；$n\ge 2$ 时 $a_n = n^2 + {c} - [(n-1)^2 + {c}] = 2n-1$。验证 $2(1)-1=1 \neq {a1}$，故不可合写。",
        explanation_en=rf"$a_1=S_1={a1} \neq 2(1)-1=1$, so piecewise form is required.",
        steps_zh=(
            rf"第1步（算 $n=1$）：$a_1 = S_1 = {a1}$。",
            "第2步（算 $n\\ge 2$）：$a_n = S_n - S_{n-1} = 2n - 1$。",
            "第3步（写分段式）：$n=1$ 不满足 $2n-1$，必须分段书写。",
        ),
    )


def _hm_u12_t06_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a1 = rng.choice([2, 3, 5])
    n = rng.choice([4, 5, 6])
    if unseen:
        # Sum of 1 + x + x^2 + ... + x^{n-1} with parameter x
        return kc_spec(
            stem_zh=rf"用错位相减或分类法求含参等比数列前 ${n}$ 项和 $S_{{{n}}} = {a1} + {a1}q + {a1}q^2 + \cdots + {a1}q^{{{n - 1}}}$，下列完整分类表达式正确的是：",
            stem_en=rf"Express the partial sum $S_{{{n}}} = \sum_{{k=0}}^{{{n-1}}} {a1}q^k$ with complete case splitting on $q$:",
            correct_zh=rf"当 $q=1$ 时 $S_{{{n}}}={a1 * n}$；当 $q\neq 1$ 时 $S_{{{n}}}=\frac{{{a1}(1-q^{{{n}}})}}{{1-q}}$",
            correct_en=rf"If $q=1$, $S_{{{n}}}={a1 * n}$; if $q\neq 1$, $S_{{{n}}}=\frac{{{a1}(1-q^{{{n}}})}}{{1-q}}$",
            distractors_zh=[
                rf"对一切实数 $q$ 均有 $S_{{{n}}} = \frac{{{a1}(1 - q^{{{n}}})}}{{1 - q}}$",
                rf"当 $q=1$ 时 $S_{{{n}}}={a1}$；当 $q\neq 1$ 时 $S_{{{n}}}=\frac{{{a1}(1-q^{{{n}}})}}{{1-q}}$",
                rf"当 $q=1$ 时无意义；当 $q\neq 1$ 时 $S_{{{n}}}=\frac{{{a1}(1-q^{{{n-1}}})}}{{1-q}}$",
            ],
            distractors_en=[
                rf"$\frac{{{a1}(1-q^{{{n}}})}}{{1-q}}$ for all $q$",
                rf"$S_{{{n}}}={a1}$ when $q=1$",
                "Undefined when $q=1$",
            ],
            misc_codes=("hm_geom_sum_q1_omitted", "domain_boundary_omitted", "formula_misapplied"),
            explanation_zh=rf"公比含参必须先讨论 $q=1$ 常数列情形（$S_{{{n}}} = {n}a_1 = {a1 * n}$），再在 $q \neq 1$ 时使用公式 $\frac{{{a1}(1-q^{{{n}}})}}{{1-q}}$。",
            explanation_en=rf"When $q=1$ it is constant ($S_{{{n}}}={a1*n}$); when $q\neq 1$ apply $\frac{{{a1}(1-q^{{{n}}})}}{{1-q}}$.",
            steps_zh=(
                rf"第1步（先判 $q=1$）：此时各项均为 ${a1}$，和为 ${a1 * n}$。",
                rf"第2步（再算 $q\neq 1$）：$S_{{{n}}} = \frac{{{a1}(1 - q^{{{n}}})}}{{1 - q}}$。",
                "第3步（防 $0/0$）：严禁未分情况直接套分式公式。",
            ),
        )
    return kc_spec(
        stem_zh=rf"含参等比数列首项 $a_1 = {a1}$，当公比恰好取 $q = 1$ 时，其前 ${n}$ 项和 $S_{{{n}}}$ 应如何求解及结果为何？",
        stem_en=rf"A geometric sequence has $a_1 = {a1}$ and ratio $q = 1$. Find $S_{{{n}}}$:",
        correct_zh=rf"按常数列求和，$S_{{{n}}} = {n}a_1 = {a1 * n}$",
        correct_en=rf"Constant sequence sum: $S_{{{n}}} = {n}a_1 = {a1 * n}$",
        distractors_zh=[
            "$0/0$ 无法求和",
            rf"${a1}$",
            rf"${a1 * (n - 1)}$",
        ],
        distractors_en=[
            "Undefined ($0/0$)",
            rf"${a1}$",
            rf"${a1 * (n - 1)}$",
        ],
        misc_codes=("hm_geom_sum_q1_omitted", "domain_boundary_omitted", "formula_misapplied"),
        explanation_zh=rf"等比数列公式 $\frac{{a_1(1-q^n)}}{{1-q}}$ 仅在 $q \neq 1$ 时有意义；$q=1$ 时每一项都是 ${a1}$，故 $S_{{{n}}} = {n}\times {a1} = {a1 * n}$。",
        explanation_en=rf"At $q=1$ every term is ${a1}$, so $S_{{{n}}} = {n} \times {a1} = {a1 * n}$.",
        steps_zh=(
            "第1步（识别临界 $q=1$）：不能直接套用分母为 $1-q$ 的求和公式。",
            rf"第2步（常数列求和）：$S_{{{n}}} = {n} \cdot {a1}$。",
            rf"第3步（得值）：${a1 * n}$。",
        ),
    )


def _hm_u13_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([5, 7])
    b = -2
    c = 4
    coef = Fraction(a - b, c)
    if unseen:
        # Tangent slope at x0: lim_{dx->0} (f(x0 - a*dx) - f(x0))/dx = -a * f'(x0)
        f_p = rng.choice([2, 3])
        return kc_spec(
            stem_zh=rf"已知曲线 $y = f(x)$ 在点 $(x_0, f(x_0))$ 处的切线斜率（瞬时变化率）为 ${f_p}$，则导数极限 $\lim_{{\Delta x \to 0}} \frac{{f(x_0 - {a}\Delta x) - f(x_0)}}{{\Delta x}}$ 的值为：",
            stem_en=rf"If the tangent slope to $y=f(x)$ at $x_0$ is ${f_p}$, evaluate $\lim_{{\Delta x \to 0}} \frac{{f(x_0 - {a}\Delta x) - f(x_0)}}{{\Delta x}}$:",
            correct_zh=rf"${-a * f_p}$",
            correct_en=rf"${-a * f_p}$",
            distractors_zh=[
                rf"${a * f_p}$",
                rf"${f_p}$",
                rf"${fmt_frac(Fraction(-f_p, a))}$",
            ],
            distractors_en=[
                rf"${a * f_p}$",
                rf"${f_p}$",
                rf"${fmt_frac(Fraction(-f_p, a))}$",
            ],
            misc_codes=("hm_deriv_def_h_coef_err", "hm_deriv_secant_vs_tangent", "sign_inversion"),
            explanation_zh=rf"切线斜率即 $f'(x_0)={f_p}$；分子自变量增量为 $-{a}\Delta x$，配凑分母得 $-{a}\lim_{{\Delta x\to 0}}\frac{{f(x_0-{a}\Delta x)-f(x_0)}}{{-{a}\Delta x}} = -{a}f'(x_0) = {-a * f_p}$。",
            explanation_en=rf"Increment is $-{a}\Delta x$, giving $-{a}f'(x_0) = {-a * f_p}$.",
            steps_zh=(
                rf"第1步（定 $f'(x_0)$）：切线斜率即 $f'(x_0) = {f_p}$。",
                rf"第2步（算增量系数比）：$\frac{{-{a} - 0}}{{1}} = -{a}$。",
                rf"第3步（相乘）：$-{a} \times {f_p} = {-a * f_p}$。",
            ),
        )
    f_p = rng.choice([3, 6])
    ans = coef * f_p
    return kc_spec(
        stem_zh=rf"设可导函数 $f(x)$ 满足 $f'(x_0) = {f_p}$，则利用导数极限定义求 $\lim_{{h \to 0}} \frac{{f(x_0 + {a}h) - f(x_0 + ({b})h)}}{{{c}h}}$ 的值为：",
        stem_en=rf"Given $f'(x_0)={f_p}$, evaluate $\lim_{{h\to 0}} \frac{{f(x_0+{a}h)-f(x_0+({b})h)}}{{{c}h}}$:",
        correct_zh=rf"${fmt_frac(ans)}$",
        correct_en=rf"${fmt_frac(ans)}$",
        distractors_zh=[
            rf"${fmt_frac(Fraction(a + b, c) * f_p)}$",
            rf"${f_p}$",
            rf"${fmt_frac(Fraction(c, a - b) * f_p)}$",
        ],
        distractors_en=[
            rf"${fmt_frac(Fraction(a + b, c) * f_p)}$",
            rf"${f_p}$",
            rf"${fmt_frac(Fraction(c, a - b) * f_p)}$",
        ],
        misc_codes=("hm_deriv_def_h_coef_err", "hm_deriv_secant_vs_tangent", "sign_inversion"),
        explanation_zh=rf"使用导数极限定义系数比 $\frac{{a - b}}{{c}}f'(x_0) = \frac{{{a} - ({b})}}{{{c}}}\times {f_p} = {fmt_frac(ans)}$（切勿忽略减去负系数 ${b}$）。",
        explanation_en=rf"Coefficient ratio $\frac{{{a}-({b})}}{{{c}}}f'(x_0) = {fmt_frac(ans)}$.",
        steps_zh=(
            rf"第1步（求分子增量差）：${a}h - ({b}h) = {a - b}h$。",
            rf"第2步（配凑分母比）：$\frac{{{a - b}}}{{{c}}}f'(x_0)$。",
            rf"第3步（代值）：${fmt_frac(ans)}$。",
        ),
    )


def _hm_u13_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 5])
    if unseen:
        return kc_spec(
            stem_zh=rf"求基本初等函数线性组合 $f(x) = \log_{{{a}}} x + \cos x$ 的导函数 $f'(x)$：",
            stem_en=rf"Differentiate $f(x) = \log_{{{a}}} x + \cos x$:",
            correct_zh=rf"$\frac{{1}}{{x\ln {a}}} - \sin x$",
            correct_en=rf"$\frac{{1}}{{x\ln {a}}} - \sin x$",
            distractors_zh=[
                rf"$\frac{{\ln {a}}}{{x}} - \sin x$",
                rf"$\frac{{1}}{{x\ln {a}}} + \sin x$",
                r"$\frac{1}{x} - \sin x$",
            ],
            distractors_en=[
                rf"$\frac{{\ln {a}}}{{x}} - \sin x$",
                rf"$\frac{{1}}{{x\ln {a}}} + \sin x$",
                r"$\frac{1}{x} - \sin x$",
            ],
            misc_codes=("hm_deriv_elem_formula_err", "sign_inversion", "formula_misapplied"),
            explanation_zh=rf"$(\log_a x)' = \frac{{1}}{{x\ln a}}$（$\ln a$ 在分母），$(\cos x)' = -\sin x$（带负号），合并得 $\frac{{1}}{{x\ln {a}}} - \sin x$。",
            explanation_en=rf"$(\log_{{{a}}} x)' = \frac{{1}}{{x\ln {a}}}$ and $(\cos x)' = -\sin x$.",
            steps_zh=(
                rf"第1步（对数求导）：$(\log_{{{a}}} x)' = \frac{{1}}{{x\ln {a}}}$。",
                "第2步（余弦求导）：$(\\cos x)' = -\\sin x$。",
                rf"第3步（线性相加）：$\frac{{1}}{{x\ln {a}}} - \sin x$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"精准速记基本初等函数导数公式：求 $f(x) = {a}^x - \sqrt{{x}}$ 的导数 $f'(x)$：",
        stem_en=rf"Differentiate $f(x) = {a}^x - \sqrt{{x}}$:",
        correct_zh=rf"${a}^x \ln {a} - \frac{{1}}{{2\sqrt{{x}}}}$",
        correct_en=rf"${a}^x \ln {a} - \frac{{1}}{{2\sqrt{{x}}}}$",
        distractors_zh=[
            rf"${a}^x - \frac{{1}}{{2\sqrt{{x}}}}$",
            rf"$x \cdot {a}^{{x - 1}} - \frac{{1}}{{2\sqrt{{x}}}}$",
            rf"$\frac{{{a}^x}}{{\ln {a}}} - \frac{{1}}{{\sqrt{{x}}}}$",
        ],
        distractors_en=[
            rf"${a}^x - \frac{{1}}{{2\sqrt{{x}}}}$",
            rf"$x \cdot {a}^{{x - 1}} - \frac{{1}}{{2\sqrt{{x}}}}$",
            rf"$\frac{{{a}^x}}{{\ln {a}}} - \frac{{1}}{{\sqrt{{x}}}}$",
        ],
        misc_codes=("hm_deriv_elem_formula_err", "sign_inversion", "formula_misapplied"),
        explanation_zh=r"一般指数函数导数为 $(a^x)' = a^x \ln a$（不可套幂函数求导），$(\sqrt{x})' = (x^{1/2})' = \frac{1}{2\sqrt{x}}$。",
        explanation_en=rf"$({a}^x)' = {a}^x \ln {a}$ and $(\sqrt{{x}})' = \frac{{1}}{{2\sqrt{{x}}}}$.",
        steps_zh=(
            rf"第1步（指数函数）：$({a}^x)' = {a}^x\ln {a}$。",
            "第2步（幂函数）：$(x^{1/2})' = \\frac{1}{2}x^{-1/2} = \\frac{1}{2\\sqrt{x}}$。",
            rf"第3步（合并）：${a}^x\ln {a} - \frac{{1}}{{2\sqrt{{x}}}}$。",
        ),
    )


def _hm_u13_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    if unseen:
        # Quotient rule: (x / (x + k))' = k / (x + k)^2
        return kc_spec(
            stem_zh=rf"利用导数商法则 $\left(\frac{{u}}{{v}}\right)' = \frac{{u'v - uv'}}{{v^2}}$，求函数 $f(x) = \frac{{x}}{{x + {k}}}$ 的导数 $f'(x)$：",
            stem_en=rf"Differentiate $f(x) = \frac{{x}}{{x + {k}}}$ using the quotient rule:",
            correct_zh=rf"$\frac{{{k}}}{{(x + {k})^2}}$",
            correct_en=rf"$\frac{{{k}}}{{(x + {k})^2}}$",
            distractors_zh=[
                rf"$\frac{{-{k}}}{{(x + {k})^2}}$",
                rf"$\frac{{2x + {k}}}{{(x + {k})^2}}$",
                "$1$",
            ],
            distractors_en=[
                rf"$\frac{{-{k}}}{{(x + {k})^2}}$",
                rf"$\frac{{2x + {k}}}{{(x + {k})^2}}$",
                "$1$",
            ],
            misc_codes=("hm_deriv_prod_quot_rule_err", "formula_misapplied", "sign_inversion"),
            explanation_zh=rf"套商法则：$f'(x) = \frac{{1\cdot (x+{k}) - x\cdot 1}}{{(x+{k})^2}} = \frac{{{k}}}{{(x+{k})^2}}$（分子中间为减号且分母须平方）。",
            explanation_en=rf"$\frac{{(1)(x+{k}) - x(1)}}{{(x+{k})^2}} = \frac{{{k}}}{{(x+{k})^2}}$.",
            steps_zh=(
                rf"第1步（写分子）：$u'v - uv' = (x+{k}) - x = {k}$。",
                rf"第2步（写分母平方）：$(x+{k})^2$。",
                rf"第3步（得结果）：$\frac{{{k}}}{{(x+{k})^2}}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"利用导数乘积法则 $(uv)' = u'v + uv'$，求 $f(x) = x^{{{k}}}\sin x$ 的导数 $f'(x)$：",
        stem_en=rf"Differentiate $f(x) = x^{{{k}}}\sin x$ using the product rule:",
        correct_zh=rf"${k}x^{{{k - 1}}}\sin x + x^{{{k}}}\cos x$",
        correct_en=rf"${k}x^{{{k - 1}}}\sin x + x^{{{k}}}\cos x$",
        distractors_zh=[
            rf"${k}x^{{{k - 1}}}\cos x$",
            rf"${k}x^{{{k - 1}}}\sin x - x^{{{k}}}\cos x$",
            rf"$x^{{{k - 1}}}\sin x + x^{{{k}}}\cos x$",
        ],
        distractors_en=[
            rf"${k}x^{{{k - 1}}}\cos x$",
            rf"${k}x^{{{k - 1}}}\sin x - x^{{{k}}}\cos x$",
            rf"$x^{{{k - 1}}}\sin x + x^{{{k}}}\cos x$",
        ],
        misc_codes=("hm_deriv_prod_quot_rule_err", "formula_misapplied", "sign_inversion"),
        explanation_zh=rf"严禁误用 $(uv)'=u'v'$！按乘积法则得 $(x^{{{k}}})'\sin x + x^{{{k}}}(\sin x)' = {k}x^{{{k - 1}}}\sin x + x^{{{k}}}\cos x$。",
        explanation_en=rf"Product rule gives ${k}x^{{{k-1}}}\sin x + x^{{{k}}}\cos x$.",
        steps_zh=(
            rf"第1步（拆 $u, v$）：$u=x^{{{k}}},\; v=\sin x$。",
            rf"第2步（套前导后不导+前不导后导）：${k}x^{{{k-1}}}\sin x + x^{{{k}}}\cos x$。",
            "第3步（防直接相乘求导）：绝不可只写成 $u'v'$。",
        ),
    )


def _hm_u13_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 4])
    b = rng.choice([1, 5])
    if unseen:
        return kc_spec(
            stem_zh=rf"利用复合函数链式求导法则，求函数 $f(x) = \ln({a}x^2 + {b})$ 的导数 $f'(x)$：",
            stem_en=rf"Use the chain rule to differentiate $f(x) = \ln({a}x^2 + {b})$:",
            correct_zh=rf"$\frac{{{2 * a}x}}{{{a}x^2 + {b}}}$",
            correct_en=rf"$\frac{{{2 * a}x}}{{{a}x^2 + {b}}}$",
            distractors_zh=[
                rf"$\frac{{1}}{{{a}x^2 + {b}}}$",
                rf"$\frac{{{a}x}}{{{a}x^2 + {b}}}$",
                rf"$\frac{{1}}{{{2 * a}x}}$",
            ],
            distractors_en=[
                rf"$\frac{{1}}{{{a}x^2 + {b}}}$",
                rf"$\frac{{{a}x}}{{{a}x^2 + {b}}}$",
                rf"$\frac{{1}}{{{2 * a}x}}$",
            ],
            misc_codes=("hm_deriv_chain_inner_drop", "formula_misapplied", "hm_deriv_elem_formula_err"),
            explanation_zh=rf"外层 $(\ln u)'=\frac{{1}}{{u}}$，再乘内层导数 $({a}x^2 + {b})' = {2 * a}x$，得 $\frac{{{2 * a}x}}{{{a}x^2 + {b}}}$。",
            explanation_en=rf"Chain rule multiplies $\frac{{1}}{{{a}x^2+{b}}}$ by inner derivative ${2*a}x$.",
            steps_zh=(
                rf"第1步（外层求导）：$\frac{{1}}{{{a}x^2 + {b}}}$。",
                rf"第2步（乘内层导数）：$({a}x^2 + {b})' = {2 * a}x$。",
                rf"第3步（合并）：$\frac{{{2 * a}x}}{{{a}x^2 + {b}}}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"结合链式法则与乘积法则，求复合函数 $f(x) = e^{{{a}x + {b}}}\cos x$ 的导数 $f'(x)$：",
        stem_en=rf"Differentiate $f(x) = e^{{{a}x + {b}}}\cos x$ using chain and product rules:",
        correct_zh=rf"$e^{{{a}x + {b}}}({a}\cos x - \sin x)$",
        correct_en=rf"$e^{{{a}x + {b}}}({a}\cos x - \sin x)$",
        distractors_zh=[
            rf"$e^{{{a}x + {b}}}(\cos x - \sin x)$",
            rf"$e^{{{a}x + {b}}}({a}\cos x + \sin x)$",
            rf"$-{a}e^{{{a}x + {b}}}\sin x$",
        ],
        distractors_en=[
            rf"$e^{{{a}x + {b}}}(\cos x - \sin x)$",
            rf"$e^{{{a}x + {b}}}({a}\cos x + \sin x)$",
            rf"$-{a}e^{{{a}x + {b}}}\sin x$",
        ],
        misc_codes=("hm_deriv_chain_inner_drop", "formula_misapplied", "hm_deriv_elem_formula_err"),
        explanation_zh=rf"$(e^{{{a}x+{b}}})' = {a}e^{{{a}x+{b}}}$（别漏内层系数 ${a}$），再套乘积法则得 ${a}e^{{{a}x+{b}}}\cos x - e^{{{a}x+{b}}}\sin x = e^{{{a}x+{b}}}({a}\cos x - \sin x)$。",
        explanation_en=rf"$(e^{{{a}x+{b}}})' = {a}e^{{{a}x+{b}}}$; product rule gives $e^{{{a}x+{b}}}({a}\cos x - \sin x)$.",
        steps_zh=(
            rf"第1步（链式求指数导）：$(e^{{{a}x+{b}}})' = {a}e^{{{a}x+{b}}}$。",
            "第2步（乘积展开）：加 $e^{ax+b}(-\\sin x)$。",
            rf"第3步（提取公因式）：$e^{{{a}x + {b}}}({a}\cos x - \sin x)$。",
        ),
    )


def _hm_u13_t04_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Tangent to y = x^3 - 3x passing through (2, -2) (which is ON the curve: 8-6=2? Wait: (2, 2) is on y=x^3-3x! Let's check: y = x^3 at (1, 1) -> tangent AT (1,1) is y=3x-2; tangent PASSING THROUGH (1,1): t^3 - 3t^2(t-1)=1 -> 2t^3-3t^2+1=0 -> (t-1)^2(2t+1)=0 -> t=1 or t=-1/2 -> TWO tangents!)
        a = rng.choice([1, 2])
        return kc_spec(
            stem_zh=rf"已知点 $P({a}, {a ** 3})$ 在曲线 $y = x^3$ 上，则“过点 $P$”作曲线 $y = x^3$ 的切线，共有几条不同的切线？",
            stem_en=rf"Point $P({a}, {a ** 3})$ lies on $y = x^3$. How many distinct tangent lines to $y=x^3$ pass through $P$?",
            correct_zh="$2$ 条",
            correct_en="$2$ tangents",
            distractors_zh=[
                "$1$ 条",
                "$3$ 条",
                "$0$ 条",
            ],
            distractors_en=[
                "$1$ tangent only",
                "$3$ tangents",
                "$0$ tangents",
            ],
            misc_codes=("hm_tangent_point_vs_pass", "hm_line_slope_undef", "sign_inversion"),
            explanation_zh=rf"设切点 $(t, t^3)$，切线方程 $y - t^3 = 3t^2(x - t)$ 代入 $({a}, {a**3})$ 得 $(t-{a})^2(2t+{a})=0$，解得 $t={a}$（$P$ 为切点）与 $t=-{fmt_frac(Fraction(a, 2))}$（另一切点），共 $2$ 条！",
            explanation_en=rf"Setting tangent at $(t, t^3)$ through $({a}, {a**3})$ gives $(t-{a})^2(2t+{a})=0$, yielding $2$ distinct tangents.",
            steps_zh=(
                "第1步（区别“在”与“过”）：点在曲线上但题干问“过点”时，该点未必是切点。",
                "第2步（设切点列方程）：代入点坐标得三次方程 $(t-x_0)^2(2t+x_0)=0$。",
                "第3步（统计不同切点）：$2$ 个相异切点对应 $2$ 条切线。",
            ),
        )
    x0 = rng.choice([1, 2])
    y0 = x0 ** 3
    slope = 3 * x0 * x0
    inter = y0 - slope * x0
    return kc_spec(
        stem_zh=rf"求曲线 $y = x^3$ 在点 $P({x0}, {y0})$ 处的切线方程（注意“在某点处”意味着 $P$ 是唯一切点）：",
        stem_en=rf"Find the tangent line to $y = x^3$ at point $P({x0}, {y0})$:",
        correct_zh=rf"$y = {slope}x - {-inter}$",
        correct_en=rf"$y = {slope}x - {-inter}$",
        distractors_zh=[
            rf"$y = {slope}x + {-inter}$",
            rf"$y = {slope}x - {-inter}$ 或其他另一条切线",
            rf"$y = {3 * x0 * x0 + 1}x - {3 * x0 * x0}$",
        ],
        distractors_en=[
            rf"$y = {slope}x + {-inter}$",
            "Two distinct tangent lines",
            rf"$y = {3 * x0 * x0 + 1}x - {3 * x0 * x0}$",
        ],
        misc_codes=("hm_tangent_point_vs_pass", "hm_line_slope_undef", "sign_inversion"),
        explanation_zh=rf"“在点 $P$ 处”明确 $P({x0}, {y0})$ 就是唯一切点，斜率 $k = y'|_{{x={x0}}} = 3({x0})^2 = {slope}$，点斜式得 $y = {slope}x - {-inter}$。",
        explanation_en=rf"Tangent at $P({x0},{y0})$ has unique contact point $P$, slope $3({x0})^2={slope}$, equation $y={slope}x-{-inter}$.",
        steps_zh=(
            "第1步（定唯一切点）：题干说“在某点处”，直接令 $x_0 = " + str(x0) + "$。",
            rf"第2步（求切线斜率）：$y' = 3x^2 \implies k = {slope}$。",
            rf"第3步（点斜式化简）：$y = {slope}x - {-inter}$。",
        ),
    )


def _hm_u13_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice([2, 3, 4])
        # f(x) = e^x * (x^2 - 2ax + 1): wait simpler: f(x) = x^2 * e^{-x} or (x - a) / e^x
        # f(x) = (x - a) / e^x -> f'(x) = (1 - x + a) / e^x; >0 on (-oo, a+1), <0 on (a+1, +oo)
        crit = a + 1
        return kc_spec(
            stem_zh=rf"按“定域→求导通分→求驻点→列表”标准步骤求分式指数函数 $f(x) = \frac{{x - {a}}}{{e^x}}$ 的单调递增区间与单调递减区间（注意两段不可误用并集 $\cup$）：",
            stem_en=rf"Find the increasing and decreasing intervals of $f(x) = (x - {a})/e^x$:",
            correct_zh=rf"在 $(-\infty, {crit})$ 上单调递增，在 $({crit}, +\infty)$ 上单调递减",
            correct_en=rf"Increasing on $(-\infty, {crit})$, decreasing on $({crit}, +\infty)$",
            distractors_zh=[
                rf"在 $(-\infty, {crit})$ 与 $({crit}, +\infty)$ 上各自单调，写成 $(-\infty, {crit}) \cup ({crit}, +\infty)$",
                rf"在 $(0, {crit})$ 上单调递增",
                rf"在 $(-\infty, {a})$ 上单调递增，在 $({a}, +\infty)$ 上单调递减",
            ],
            distractors_en=[
                rf"$(-\infty, {crit}) \cup ({crit}, +\infty)$ joined with union symbol",
                rf"Increasing only on $(0, {crit})$",
                rf"Increasing on $(-\infty, {a})$, decreasing on $({a}, +\infty)$",
            ],
            misc_codes=("hm_monotone_interval_union", "hm_log_arg_domain_drop", "domain_boundary_omitted"),
            explanation_zh=rf"定义域为 $\mathbb{{R}}$，$f'(x) = \frac{{1 - (x - {a})}}{{e^x}} = \frac{{{crit} - x}}{{e^x}}$；令 $f'(x) = 0$ 得驻点 $x = {crit}$，列表知 $(-\infty, {crit})$ 上 $f'(x) > 0$ 单调递增，$({crit}, +\infty)$ 上 $f'(x) < 0$ 单调递减，且同号区间亦禁直接用 $\cup$ 连接。",
            explanation_en=rf"Domain is $\mathbb{{R}}$, $f'(x) = ({crit}-x)/e^x$; increasing on $(-\infty,{crit})$ and decreasing on $({crit},+\infty)$.",
            steps_zh=(
                r"第1步（定定义域）：指数函数 $e^x > 0$ 恒成立，定义域为 $\mathbb{R}$。",
                rf"第2步（求导通分定驻点）：$f'(x) = \frac{{{crit} - x}}{{e^x}} = 0 \implies x = {crit}$。",
                rf"第3步（列表判号）：$(-\infty, {crit})$ 递增，$({crit}, +\infty)$ 递减。",
            ),
        )
    a = rng.choice([2, 3, 4, 5])
    return kc_spec(
        stem_zh=rf"按“先定域→求导通分→求驻点→列表”标准步骤求含 $\ln x$ 函数 $f(x) = x - {a}\ln x$ 的单调递减区间和单调递增区间：",
        stem_en=rf"Find the monotone decreasing and increasing intervals of $f(x) = x - {a}\ln x$:",
        correct_zh=rf"先定定义域 $(0, +\infty)$，在 $(0, {a})$ 上单调递减，在 $({a}, +\infty)$ 上单调递增",
        correct_en=rf"Domain $(0,+\infty)$; decreasing on $(0,{a})$, increasing on $({a},+\infty)$",
        distractors_zh=[
            rf"在 $(-\infty, {a})$ 上单调递减，在 $({a}, +\infty)$ 上单调递增",
            rf"在 $(0, {a}) \cup ({a}, +\infty)$ 上单调递减",
            rf"仅在 $(0, {a})$ 上单调递增，在 $({a}, +\infty)$ 上单调递减",
        ],
        distractors_en=[
            rf"Decreasing on $(-\infty, {a})$, increasing on $({a}, +\infty)$",
            rf"Monotone on $(0, {a}) \cup ({a}, +\infty)$ with union symbol",
            rf"Increasing on $(0, {a})$ and decreasing on $({a}, +\infty)$",
        ],
        misc_codes=("hm_log_arg_domain_drop", "hm_monotone_interval_union", "domain_boundary_omitted"),
        explanation_zh=rf"第一步先锁定义域 $x \in (0, +\infty)$；第二步求导通分得 $f'(x) = 1 - \frac{{{a}}}{{x}} = \frac{{x - {a}}}{{x}}$；第三步令分子为零得驻点 $x = {a}$；第四步列表判号得 $(0, {a})$ 递减、$({a}, +\infty)$ 递增。",
        explanation_en=rf"Lock domain $x > 0$, differentiate $f'(x) = (x - {a})/x$: decreasing on $(0, {a})$, increasing on $({a}, +\infty)$.",
        steps_zh=(
            r"第1步（先定定义域）：$\ln x$ 真数必须满足 $x > 0$。",
            rf"第2步（求导通分定驻点）：$f'(x) = \frac{{x - {a}}}{{x}} = 0 \implies x = {a}$。",
            rf"第3步（列表写出单调区间）：$(0, {a})$ 递减，$({a}, +\infty)$ 递增，不用 $\cup$。",
        ),
    )


def _hm_u13_t05_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    if unseen:
        # f(x) = x^3 + a*x^2 + 3x + 1 monotone increasing on R -> 3x^2 + 2ax + 3 >= 0 -> delta = 4a^2 - 36 <= 0 -> [-3, 3]
        c = k * k * 3
        b_lim = 3 * k
        return kc_spec(
            stem_zh=rf"已知三次函数 $f(x) = x^3 + ax^2 + {c // 3}x + 1$ 在 $\mathbb{{R}}$ 上单调递增，反求实数 $a$ 的取值范围（注意恒成立可取等号且不恒为零）：",
            stem_en=rf"If $f(x) = x^3 + ax^2 + {c // 3}x + 1$ increases on $\mathbb{{R}}$, find the range of $a$:",
            correct_zh=rf"$[-{b_lim}, {b_lim}]$",
            correct_en=rf"$[-{b_lim}, {b_lim}]$",
            distractors_zh=[
                rf"$(-{b_lim}, {b_lim})$",
                rf"$(-\infty, -{b_lim}] \cup [{b_lim}, +\infty)$",
                rf"$[0, {b_lim}]$",
            ],
            distractors_en=[
                rf"$(-{b_lim}, {b_lim})$",
                rf"$(-\infty, -{b_lim}] \cup [{b_lim}, +\infty)$",
                rf"$[0, {b_lim}]$",
            ],
            misc_codes=("hm_mono_param_eq_boundary_drop", "hm_quad_ineq_param_a0_miss", "hm_abs_neg_branch_drop"),
            explanation_zh=rf"在 $\mathbb{{R}}$ 上单调递增需 $f'(x) = 3x^2 + 2ax + {c // 3} \ge 0$ 恒成立（允许孤立零点 $\Delta = 0$，因不恒为零），故 $\Delta = 4a^2 - 4\cdot 3 \cdot {c // 3} \le 0 \implies -{b_lim} \le a \le {b_lim}$。",
            explanation_en=rf"Require $f'(x) = 3x^2+2ax+{c//3} \ge 0$ everywhere: $\Delta \le 0$ allows equality, giving $[-{b_lim}, {b_lim}]$.",
            steps_zh=(
                rf"第1步（列导数非负）：$f'(x) = 3x^2 + 2ax + {c // 3} \ge 0$。",
                r"第2步（验可取等号）：$\Delta = 0$ 时 $f'(x)$ 仅在孤立点为零，不恒为零。",
                rf"第3步（解判别式）：$4a^2 \le {4 * c} \implies a \in [-{b_lim}, {b_lim}]$。",
            ),
        )
    # f(x) = ax - ln x increasing on [1, +oo) -> a - 1/x >= 0 -> a >= 1
    m = rng.choice([1, 2, 3])
    return kc_spec(
        stem_zh=rf"已知函数 $f(x) = ax - {m}\ln x$ 在区间 $[1, +\infty)$ 上单调递增，则实数 $a$ 的取值范围是：",
        stem_en=rf"If $f(x) = ax - {m}\ln x$ is increasing on $[1, +\infty)$, find the range of $a$:",
        correct_zh=rf"$[{m}, +\infty)$",
        correct_en=rf"$[{m}, +\infty)$",
        distractors_zh=[
            rf"$({m}, +\infty)$",
            rf"$(-\infty, {m}]$",
            rf"$(0, {m}]$",
        ],
        distractors_en=[
            rf"$({m}, +\infty)$",
            rf"$(-\infty, {m}]$",
            rf"$(0, {m}]$",
        ],
        misc_codes=("hm_mono_param_eq_boundary_drop", "hm_quad_ineq_param_a0_miss", "hm_abs_neg_branch_drop"),
        explanation_zh=rf"由 $f'(x) = a - \frac{{{m}}}{{x}} \ge 0$ 在 $[1, +\infty)$ 恒成立，得 $a \ge \left(\frac{{{m}}}{{x}}\right)_{{\max}} = {m}$；当 $a={m}$ 时 $f'(x)={m}-\frac{{{m}}}{{x}}$ 仅在 $x=1$ 处为零不恒为零，故可取等。",
        explanation_en=rf"$f'(x) = a - {m}/x \ge 0$ on $[1,+\infty) \implies a \ge {m}$; at $a={m}$, $f'(x)$ vanishes only at $x=1$.",
        steps_zh=(
            rf"第1步（求导列恒成立）：$a - \frac{{{m}}}{{x}} \ge 0$（$x \ge 1$）。",
            rf"第2步（参变分离）：$a \ge \frac{{{m}}}{{x}}$ 在 $x=1$ 取最大值 ${m}$。",
            rf"第3步（验等号不恒零）：$a={m}$ 成立，故 $[{m}, +\infty)$。",
        ),
    )


def _hm_u13_t06_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        k = rng.choice([2, 3, 4])
        return kc_spec(
            stem_zh=rf"关于可导函数在某区间上的“局部极值”与“全局最值”的辨析，已知 $f(x) = x^3 - {3 * k * k}x$，下列说法正确的是：",
            stem_en=rf"For $f(x) = x^3 - {3 * k * k}x$, distinguish local extrema from global extrema:",
            correct_zh="局部极大值不一定大于局部极小值",
            correct_en="Local max need not exceed global max, and local extrema need not be global extrema",
            distractors_zh=[
                "凡是函数的极大值必然严格大于它的全局最小值",
                "只要函数在某点导数为零 $f'(x_0)=0$，该点就一定是极值点",
                "函数在一个闭区间上的极大值就等于该区间上的最大值",
            ],
            distractors_en=[
                "Local maxima exceed all local minima globally",
                "$f'(x_0)=0$ guarantees an extremum",
                "Local max on a closed interval equals global max",
            ],
            misc_codes=("hm_deriv_sign_not_checked", "converse_confusion", "formula_misapplied"),
            explanation_zh="极值是局部性质（只需在邻域内最大/小），而最值是整体性质；函数在 $\\mathbb{R}$ 上有极值但值域无界时无最值，且驻点 $f'(x_0)=0$ 必须左右变号才是极值点。",
            explanation_en="Extrema are local and require sign change of $f'$; global extrema compare all local extrema and endpoints.",
            steps_zh=(
                "第1步（区别局部与整体）：极值看邻域，最值看全区间。",
                "第2步（驻点判极值）：$f'(x_0)=0$ 只是必要非充分条件。",
                "第3步（比对边界）：闭区间最值须比较端点与极值。",
            ),
        )
    k = rng.choice([1, 2, 3])
    return kc_spec(
        stem_zh=rf"对于函数 $f(x) = (x - {k})^3$，在 $x_0 = {k}$ 处满足 $f'({k}) = 0$，则 $x = {k}$ 是否为 $f(x)$ 的极值点？",
        stem_en=rf"For $f(x) = (x - {k})^3$, we have $f'({k}) = 0$. Is $x = {k}$ an extremum?",
        correct_zh=rf"不是极值点",
        correct_en=rf"Not an extremum",
        distractors_zh=[
            rf"是极小值点",
            rf"是极大值点",
            "既是极大值点也是极小值点",
        ],
        distractors_en=[
            "Local minimum",
            "Local maximum",
            "Both local max and min",
        ],
        misc_codes=("hm_deriv_sign_not_checked", "converse_confusion", "formula_misapplied"),
        explanation_zh=rf"$f'(x) = 3(x - {k})^2$ 在 $x={k}$ 左侧和右侧均大于零，导数符号未发生正负变化，说明驻点 $f'({k})=0$ 只是极值的必要非充分条件。",
        explanation_en=rf"$f'(x)=3(x-{k})^2 \ge 0$ on both sides of $x={k}$, so $x={k}$ is not an extremum.",
        steps_zh=(
            rf"第1步（求导找驻点）：$f'(x) = 3(x - {k})^2$，驻点 $x = {k}$。",
            rf"第2步（验左右变号）：$x < {k}$ 与 $x > {k}$ 时 $f'(x)$ 均大于 $0$。",
            "第3步（下结论）：不变号故不是极值点。",
        ),
    )


def _hm_u13_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    c = rng.choice([3, 5, 7])
    if unseen:
        # f(x) = x^3 - 3x + c on [-2, 0] -> f'(x)=3(x-1)(x+1) -> x=-1 in [-2,0] is local max; f(-2)=-2+c, f(-1)=2+c, f(0)=c -> max=2+c, min=-2+c
        return kc_spec(
            stem_zh=rf"求三次函数 $f(x) = x^3 - 3x + {c}$ 在闭区间 $[-2, 0]$ 上的最大值与最小值分别是：",
            stem_en=rf"Find the absolute max and min of $f(x) = x^3 - 3x + {c}$ on $[-2, 0]$:",
            correct_zh=rf"最大值 ${c + 2}$，最小值 ${c - 2}$",
            correct_en=rf"Max ${c + 2}$, min ${c - 2}$",
            distractors_zh=[
                rf"最大值 ${c}$，最小值 ${c - 2}$",
                rf"最大值 ${c + 2}$，最小值 ${c}$",
                rf"最大值 ${c + 4}$，最小值 ${c - 2}$",
            ],
            distractors_en=[
                rf"Max ${c}$, min ${c - 2}$",
                rf"Max ${c + 2}$, min ${c}$",
                rf"Max ${c + 4}$, min ${c - 2}$",
            ],
            misc_codes=("hm_deriv_closed_int_endpt_miss", "hm_deriv_x_vs_fx_value_swap", "sign_inversion"),
            explanation_zh=rf"求导 $f'(x)=3(x-1)(x+1)$，区间 $[-2,0]$ 内驻点为 $x=-1$。逐一比对：$f(-2)={c - 2}$，$f(-1)={c + 2}$，$f(0)={c}$，故最大 ${c + 2}$、最小 ${c - 2}$。",
            explanation_en=rf"Stationary point in $[-2,0]$ is $x=-1$; comparing $f(-2)={c-2}, f(-1)={c+2}, f(0)={c}$ gives max ${c+2}$, min ${c-2}$.",
            steps_zh=(
                "第1步（找区间内驻点）：$x = -1 \\in [-2, 0]$（舍去 $x=1$）。",
                rf"第2步（逐一算值）：$f(-2)={c-2}, f(-1)={c+2}, f(0)={c}$。",
                rf"第3步（比大小定最值）：最大 ${c+2}$，最小 ${c-2}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"求函数 $f(x) = x^3 - 3x + {c}$ 在闭区间 $[0, 3]$ 上的最大值与最小值分别是：",
        stem_en=rf"Find the absolute maximum and minimum of $f(x) = x^3 - 3x + {c}$ on $[0, 3]$:",
        correct_zh=rf"最大值 ${c + 18}$，最小值 ${c - 2}$",
        correct_en=rf"Max ${c + 18}$, min ${c - 2}$",
        distractors_zh=[
            rf"最大值 ${c}$，最小值 ${c - 2}$",
            rf"最大值 ${c + 18}$，最小值 ${c}$",
            r"最大值 $1$，最小值 $-1$",
        ],
        distractors_en=[
            rf"Max ${c}$, min ${c - 2}$",
            rf"Max ${c + 18}$, min ${c}$",
            "Max $1$, min $-1$",
        ],
        misc_codes=("hm_deriv_closed_int_endpt_miss", "hm_deriv_x_vs_fx_value_swap", "sign_inversion"),
        explanation_zh=rf"区间 $[0,3]$ 内驻点 $x=1$ 对应极小值 $f(1)={c-2}$；比对区间端点 $f(0)={c}, f(3)=27-9+{c}={c+18}$，得最大值在右端点取得为 ${c+18}$，最小值为 ${c-2}$。",
        explanation_en=rf"Compare $f(0)={c}, f(1)={c-2}, f(3)={c+18}$ to get max ${c+18}$ and min ${c-2}$.",
        steps_zh=(
            "第1步（找驻点）：$f'(x)=3(x^2-1)=0$ 在 $[0,3]$ 得 $x=1$。",
            rf"第2步（比端点与极值）：$f(0)={c}, f(1)={c-2}, f(3)={c+18}$。",
            rf"第3步（写最值）：最大 ${c + 18}$，最小 ${c - 2}$。",
        ),
    )


def _hm_u13_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        k = rng.choice([2, 3])
        return kc_spec(
            stem_zh=rf"已知可因式分解含参导函数 $f'(x) = \frac{{(x - {k})(ax - 1)}}{{x}}$（$x > 0$），当参数 $a$ 满足 $0 < a < \frac{{1}}{{{k}}}$ 时，比较两根 $x_1 = {k}$ 与 $x_2 = \frac{{1}}{{a}}$ 的大小及单调区间分布：",
            stem_en=rf"Given $f'(x) = \frac{{(x-{k})(ax-1)}}{{x}}$ ($x>0$) and $0 < a < \frac{{1}}{{{k}}}$, order roots ${k}$ and $\frac{{1}}{{a}}$ and state the monotone intervals:",
            correct_zh=rf"${k} < \frac{{1}}{{a}}$；在 $(0, {k})$ 和 $(\frac{{1}}{{a}}, +\infty)$ 递增，在 $({k}, \frac{{1}}{{a}})$ 递减",
            correct_en=rf"${k} < \frac{{1}}{{a}}$; increasing on $(0, {k})$ and $(\frac{{1}}{{a}}, +\infty)$, decreasing on $({k}, \frac{{1}}{{a}})$",
            distractors_zh=[
                rf"$\frac{{1}}{{a}} < {k}$；在 $(0, \frac{{1}}{{a}})$ 和 $({k}, +\infty)$ 递增",
                rf"在 $(0, {k}) \cup (\frac{{1}}{{a}}, +\infty)$ 上单调递增",
                rf"在 $(0, {k})$ 递减，在 $({k}, \frac{{1}}{{a}})$ 递增",
            ],
            distractors_en=[
                rf"$\frac{{1}}{{a}} < {k}$",
                rf"Increasing on $(0, {k}) \cup (\frac{{1}}{{a}}, +\infty)$",
                rf"Decreasing on $(0, {k})$ and increasing on $({k}, \frac{{1}}{{a}})$",
            ],
            misc_codes=("hm_deriv_param_root_order_miss", "hm_monotone_interval_union", "hm_log_arg_domain_drop"),
            explanation_zh=rf"由 $0 < a < \frac{{1}}{{{k}}}$ 得 $\frac{{1}}{{a}} > {k}$；结合 $a > 0$ 分子二次函数开口向上，故 $(0,{k})$ 与 $(\frac{{1}}{{a}},+\infty)$ 上 $f'>0$ 递增（两区间用“和”连接禁 $\\cup$），$({k},\frac{{1}}{{a}})$ 上递减。",
            explanation_en=rf"Since $0 < a < 1/{k}$, $1/a > {k}$; $a > 0$ makes $f'>0$ on $(0,{k})$ and $(1/a,+\infty)$.",
            steps_zh=(
                rf"第1步（定两根大小）：$0 < a < \frac{{1}}{{{k}}} \implies {k} < \frac{{1}}{{a}}$。",
                "第2步（看首项符号）：$a > 0$，两根之间取负、两侧取正。",
                "第3步（规范写区间）：两增区间之间用“和”字隔开。",
            ),
        )
    return kc_spec(
        stem_zh="已知定义在 $(0, +\\infty)$ 上的函数导数为 $f'(x) = \\frac{(x - 1)(ax - 1)}{x}$（$a \\in \\mathbb{R}$），在分类讨论其单调区间时，必须划分哪四类参数分支？",
        stem_en="For $f'(x) = \\frac{(x-1)(ax-1)}{x}$ on $(0, +\\infty)$, what four parameter cases classify its monotonicity?",
        correct_zh="$a \\le 0$，$0 < a < 1$，$a = 1$，$a > 1$",
        correct_en="$a \\le 0$, $0 < a < 1$, $a = 1$, $a > 1$",
        distractors_zh=[
            "只需分 $a < 1$ 与 $a > 1$ 两类",
            "只需分 $a < 0$，$a = 0$，$a > 0$ 三类",
            "只要将两递增区间直接用 $\\cup$ 连接，无需比较 $1$ 与 $\\frac{1}{a}$ 的大小",
        ],
        distractors_en=[
            "Only $a < 1$ and $a > 1$",
            "Only $a < 0$, $a = 0$, $a > 0$",
            "Join intervals with $\\cup$ without comparing $1$ and $1/a$",
        ],
        misc_codes=("hm_deriv_param_root_order_miss", "hm_monotone_interval_union", "hm_log_arg_domain_drop"),
        explanation_zh="含参导数 $\\frac{(x-1)(ax-1)}{x}$ 在 $(0, +\\infty)$ 须讨论：$a\\le 0$ 时 $\\frac{1}{a}$ 不在 $(0,+\\infty)$；$a>0$ 时需比较 $1$ 与 $\\frac{1}{a}$ 大小得 $0<a<1$、$a=1$（重根恒非负）、$a>1$，共完整四分支。",
        explanation_en="Classify by whether $1/a$ enters $(0,+\\infty)$ and how it orders against $1$: $a\\le 0$, $0<a<1$, $a=1$, $a>1$.",
        steps_zh=(
            "第1步（判第二根是否在定义域）：$a \\le 0$ 时无第二正根。",
            "第2步（判两正根大小与重根）：$a=1$ 重根，$0<a<1$ 时 $1/a > 1$，$a>1$ 时 $1/a < 1$。",
            "第3步（汇总四分支）：$a\\le 0$，$0<a<1$，$a=1$，$a>1$。",
        ),
    )


def _hm_u13_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([1, 2])
    if unseen:
        # Prove x - 1 >= ln x -> g(x) = x - 1 - ln x -> g'(x) = 1 - 1/x -> min at x=1 is 0
        return kc_spec(
            stem_zh=rf"利用作差构造辅助函数证明切线放缩不等式 $\ln x \le x - {k} + {k - 1}$（即 $\ln x \le x - 1$，$x > 0$）时，辅助函数 $g(x) = x - 1 - \ln x$ 的最小值点与最小值分别是：",
            stem_en=rf"To prove $\ln x \le x - 1$ ($x>0$) via $g(x) = x - 1 - \ln x$ (with offset ${k}$), find the minimizer and minimum of $g(x)$:",
            correct_zh="$x = 1$，最小值为 $0$",
            correct_en="$x = 1$, minimum $0$",
            distractors_zh=[
                "$x = e$，最小值为 $e - 2$",
                "$x = 1$，最小值为 $1$",
                "$x = 0$，最小值为 $0$",
            ],
            distractors_en=[
                "$x = e$, minimum $e - 2$",
                "$x = 1$, minimum $1$",
                "$x = 0$, minimum $0$",
            ],
            misc_codes=("hm_deriv_sign_not_checked", "hm_log_arg_domain_drop", "hm_ineq_endpt_eq_err"),
            explanation_zh=r"$g'(x) = 1 - \frac{1}{x} = \frac{x - 1}{x}$（$x > 0$），在 $(0, 1)$ 递减、$(1, +\infty)$ 递增，故 $x=1$ 为极小值点且为全局最小值 $g(1) = 1 - 1 - \ln 1 = 0$，从而 $\ln x \le x - 1$。",
            explanation_en=r"$g'(x) = (x-1)/x$ decreases on $(0,1)$ and increases on $(1,+\infty)$, giving global min $g(1)=0$.",
            steps_zh=(
                "第1步（作差构造）：$g(x) = x - 1 - \\ln x$（$x > 0$）。",
                "第2步（求导定单调）：在 $(0,1)$ 减、$(1,+\\infty)$ 增。",
                "第3步（算最值证结论）：$g(x) \\ge g(1) = 0$。",
            ),
        )
    return kc_spec(
        stem_zh="证明超越不等式 $e^{x - 1} \\ge 1 + \\ln x$（$x > 0$）时，构造辅助函数 $g(x) = e^{x - 1} - 1 - \\ln x$，下列关于 $g(x)$ 单调性与最值证明链条正确的是：",
        stem_en="To prove $e^{x-1} \\ge 1 + \\ln x$ ($x>0$) using $g(x) = e^{x-1} - 1 - \\ln x$, which chain holds?",
        correct_zh="$g'(x)=e^{x-1}-\\frac{1}{x}$ 递增且 $g'(1)=0$，故 $g(x)$ 在 $(0,1)$ 减、$(1,+\\infty)$ 增，最小值为 $g(1)=0$",
        correct_en="$g'(x)=e^{x-1}-1/x$ increases with $g'(1)=0$, so $g$ has global min $g(1)=0$",
        distractors_zh=[
            "$g'(x) = e^{x - 1} - \\frac{1}{x} \\ge 0$ 对一切 $x > 0$ 恒成立",
            "$g(x)$ 在 $x = 1$ 处取得极大值 $0$",
            "$g'(x) = e^{x - 1} - \\ln x$ 恒正，无需找驻点",
        ],
        distractors_en=[
            "$g'(x) \\ge 0$ for all $x > 0$",
            "$g(x)$ has a local maximum at $x = 1$",
            "$g'(x) = e^{x-1} - \\ln x > 0$",
        ],
        misc_codes=("hm_deriv_sign_not_checked", "hm_log_arg_domain_drop", "hm_ineq_endpt_eq_err"),
        explanation_zh="因 $g'(x) = e^{x-1} - \\frac{1}{x}$ 在 $(0,+\\infty)$ 单调递增且 $g'(1) = 1 - 1 = 0$，故 $x\\in(0,1)$ 时 $g'(x)<0$、$x\\in(1,+\\infty)$ 时 $g'(x)>0$，最小值为 $g(1)=1-1-0=0$。",
        explanation_en="$g'(x)$ increases strictly with zero at $x=1$, giving global minimum $g(1)=0$.",
        steps_zh=(
            "第1步（作差构造）：$g(x) = e^{x - 1} - 1 - \\ln x$（$x > 0$）。",
            "第2步（单调性判导数零点）：$g'(x)$ 递增且唯一零点为 $x=1$。",
            "第3步（求最小证成立）：$g(x) \\ge g(1) = 0$。",
        ),
    )


def _hm_u13_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    if unseen:
        # Existential quantifier: exists x in [1, 2] s.t. a <= x^2 + k -> a <= max(x^2 + k) = 4 + k
        max_v = 4 + k
        return kc_spec(
            stem_zh=rf"若存在 $x \in [1, 2]$ 使得不等式 $a \le x^2 + {k}$ 成立，注意存在量词与全称量词的区别，则实数 $a$ 的取值范围是：",
            stem_en=rf"If there exists $x \in [1, 2]$ such that $a \le x^2 + {k}$, find the range of $a$:",
            correct_zh=rf"$(-\infty, {max_v}]$",
            correct_en=rf"$(-\infty, {max_v}]$ (at most the maximum on $[1, 2]$)",
            distractors_zh=[
                rf"$(-\infty, {1 + k}]$",
                rf"$(-\infty, {max_v})$",
                rf"$[{max_v}, +\infty)$",
            ],
            distractors_en=[
                rf"$(-\infty, {1 + k}]$",
                rf"$(-\infty, {max_v})$",
                rf"$[{max_v}, +\infty)$",
            ],
            misc_codes=("hm_ineq_endpt_eq_err", "hm_const_hold_exist_quant_swap", "hm_deriv_x_vs_fx_value_swap"),
            explanation_zh=rf"“存在 $x\in[1,2]$ 使 $a \le f(x)$ 成立”等价于 $a \le f(x)_{{\max}}$（能成立取最大，恒成立才取最小），在 $[1,2]$ 上 $x^2+{k}$ 最大值为 $2^2+{k}={max_v}$，故 $a \le {max_v}$。",
            explanation_en=rf"Existential $a \le f(x)$ means $a \le \max f = {max_v}$.",
            steps_zh=(
                "第1步（辨别存在量词）：存在性问题对应“能成立”。",
                rf"第2步（定最值方向）：$a \le (x^2 + {k})_{{\max}} = {max_v}$。",
                rf"第3步（定闭区间）：$a \in (-\infty, {max_v}]$。",
            ),
        )
    # Universal: for all x in (1, +oo), a <= x + k/(x-1) -> x-1 > 0, min = 2*sqrt(k) + 1 (let k in {1, 4, 9})
    c = rng.choice([1, 4, 9])
    r = int(math.isqrt(c))
    min_v = 2 * r + 1
    return kc_spec(
        stem_zh=rf"若对任意 $x > 1$，不等式 $a(x - 1) \le x(x - 1) + {c}$ 恒成立，利用参变分离法（先判分母 $x-1>0$ 不变号）求实数 $a$ 的取值范围：",
        stem_en=rf"If $a(x - 1) \le x(x - 1) + {c}$ holds for all $x > 1$, find the range of $a$:",
        correct_zh=rf"$(-\infty, {min_v}]$",
        correct_en=rf"$(-\infty, {min_v}]$",
        distractors_zh=[
            rf"$(-\infty, {min_v})$",
            rf"$[{min_v}, +\infty)$",
            rf"$(-\infty, {2 * r}]$",
        ],
        distractors_en=[
            rf"$(-\infty, {min_v})$",
            rf"$[{min_v}, +\infty)$",
            rf"$(-\infty, {2 * r}]$",
        ],
        misc_codes=("hm_ineq_endpt_eq_err", "hm_const_hold_exist_quant_swap", "hm_deriv_x_vs_fx_value_swap"),
        explanation_zh=rf"因 $x > 1$ 故 $x - 1 > 0$，同除 $(x - 1)$ 不变号得 $a \le x + \frac{{{c}}}{{x - 1}} = (x - 1) + \frac{{{c}}}{{x - 1}} + 1$，右侧最小值为 $2\sqrt{{{c}}} + 1 = {min_v}$，故 $a \le {min_v}$。",
        explanation_en=rf"Dividing by $x - 1 > 0$ yields $a \le (x-1) + \frac{{{c}}}{{x-1}} + 1$, whose min is ${min_v}$.",
        steps_zh=(
            "第1步（先判分母符号）：$x - 1 > 0$，不等号不反转。",
            rf"第2步（参变分离求最值）：$a \le \left(x + \frac{{{c}}}{{x-1}}\right)_{{\min}} = {min_v}$。",
            rf"第3步（验等号）：$x = {r + 1}$ 取到，故 $(-\infty, {min_v}]$。",
        ),
    )


def _hm_u13_t09_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([1, 2])
    if unseen:
        return kc_spec(
            stem_zh=rf"用端点效应解决半参恒成立：已知对任意 $x \ge 0$，$e^{{{k}x}} - 1 - ax \ge 0$ 恒成立。先由端点 $f(0)=0$ 必要性探路得 $f'(0) \ge 0$，再做充分性补证，求实数 $a$ 的完整范围：",
            stem_en=rf"Using endpoint effect on $e^{{{k}x}} - 1 - ax \ge 0$ for all $x \ge 0$, find the range of $a$:",
            correct_zh=rf"$(-\infty, {k}]$",
            correct_en=rf"$(-\infty, {k}]$",
            distractors_zh=[
                rf"$(-\infty, {k})$",
                rf"$[{k}, +\infty)$",
                rf"$(-\infty, {k + 1}]$",
            ],
            distractors_en=[
                rf"$(-\infty, {k})$",
                rf"$[{k}, +\infty)$",
                rf"$(-\infty, {k + 1}]$",
            ],
            misc_codes=("hm_deriv_chain_inner_drop", "hm_const_hold_exist_quant_swap", "converse_confusion"),
            explanation_zh=rf"设 $f(x)=e^{{{k}x}}-1-ax$，因 $f(0)=0$，必要性要求 $f'(0) = {k} - a \ge 0 \implies a \le {k}$；充分性检验：当 $a \le {k}$ 时 $f'(x) = {k}e^{{{k}x}} - a \ge {k} - a \ge 0$（$x \ge 0$），故 $f(x) \ge f(0)=0$。",
            explanation_en=rf"$f(0)=0$ requires $f'(0)={k}-a \ge 0 \implies a \le {k}$; for $a \le {k}$, $f'(x) \ge {k}-a \ge 0$ proves sufficiency.",
            steps_zh=(
                rf"第1步（必要性探路）：$f(0)=0 \implies f'(0)={k}-a \ge 0 \implies a \le {k}$。",
                rf"第2步（充分性补证）：$a \le {k}$ 时 $f'(x)={k}e^{{{k}x}}-a \ge 0$。",
                rf"第3步（定结论）：$a \in (-\infty, {k}]$。",
            ),
        )
    return kc_spec(
        stem_zh=r"关于端点效应“必要性探路 + 充分性补证”解法（如证 $f(x) \ge 0$ 在 $[x_0, +\infty)$ 恒成立且 $f(x_0)=0$），为什么在求出 $f'(x_0) \ge 0$ 的参数范围后还必须做充分性补证？",
        stem_en="When $f(x_0)=0$ and we require $f(x)\\ge 0$ on $[x_0,+\\infty)$, why is sufficiency verification still required after finding $f'(x_0) \\ge 0$?",
        correct_zh="因为 $f'(x_0) \\ge 0$ 仅保证在 $x_0$ 右邻域递增，不能保证整个区间 $[x_0, +\\infty)$ 上导数均非负",
        correct_en="$f'(x_0)\\ge 0$ is only necessary locally near $x_0$ and does not guarantee $f\\ge 0$ globally on $[x_0,+\\infty)$",
        distractors_zh=[
            "不需要补证，只要 $f'(x_0) \\ge 0$ 就能充要推出 $f(x) \\ge 0$",
            "只需要验证左端邻域，不需要管 $x > x_0$ 的趋势",
            "只有当 $f'(x_0) = 0$ 时才需要补证，$f'(x_0) > 0$ 时不需补证",
        ],
        distractors_en=[
            "No proof needed once $f'(x_0) \\ge 0$",
            "Only left neighborhood matters",
            "Only needed when $f'(x_0)=0$",
        ],
        misc_codes=("hm_deriv_chain_inner_drop", "hm_const_hold_exist_quant_swap", "converse_confusion"),
        explanation_zh="端点处 $f(x_0)=0$ 时，$f'(x_0)\\ge 0$ 是 $f(x)\\ge 0$ 的必要条件而非充分条件（例如后续二阶导可能变负导致函数回落穿过 $x$ 轴），因此必须补证充分性！",
        explanation_en="$f'(x_0) \\ge 0$ is necessary (not sufficient) because $f$ might turn downward later on $[x_0, +\\infty)$.",
        steps_zh=(
            "第1步（必要性探路）：由 $f(x_0)=0$ 得出 $f'(x_0)\\ge 0$ 缩小参数范围。",
            "第2步（防逆推谬误）：局部非负不等于全局非负。",
            "第3步（充分性补证）：验证在该参数下整个区间满足 $f(x)\\ge 0$。",
        ),
    )


def _hm_u13_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # g(x) = x * e^{-x}: g'(x) = (1-x)e^{-x}, max at x=1 is 1/e; as x->+oo, g(x)->0+; as x->-oo, g(x)->-oo
    if unseen:
        k = rng.choice([2, 3])
        return kc_spec(
            stem_zh=r"已知函数 $g(x) = \frac{\ln x}{x}$（$x > 0$），结合导数单调性与渐近线趋势（$x\to +\infty$ 时 $g(x)\to 0^+$），则方程 $\frac{\ln x}{x} = k$ 恰有 $2$ 个不同实根时，实数 $k$ 的取值范围是：",
            stem_en=rf"Using the graph and asymptote ($x\to+\infty \implies g(x)\to 0^+$) of $g(x)=\frac{{\ln x}}{{x}}$ (scaled parameter ${k}$ context), find $k$ so $\frac{{\ln x}}{{x}} = k$ has $2$ distinct roots:",
            correct_zh=r"$\left(0, \frac{1}{e}\right)$",
            correct_en=r"$\left(0, \frac{1}{e}\right)$",
            distractors_zh=[
                r"$\left(-\infty, \frac{1}{e}\right)$",
                r"$\left[0, \frac{1}{e}\right)$",
                r"$\left(0, \frac{1}{e}\right]$",
            ],
            distractors_en=[
                r"$\left(-\infty, \frac{1}{e}\right)$",
                r"$\left[0, \frac{1}{e}\right)$",
                r"$\left(0, \frac{1}{e}\right]$",
            ],
            misc_codes=("hm_zero_deriv_limit_trend_miss", "hm_ineq_endpt_eq_err", "hm_deriv_x_vs_fx_value_swap"),
            explanation_zh=rf"$g(x)=\frac{{\ln x}}{{x}}$ 在 $(0,e)$ 递增、$(e,+\infty)$ 递减，极大值为 $g(e)=\frac{{1}}{{e}}$；$x\to 0^+$ 时趋于 $-\infty$，$x\to +\infty$ 时趋于 $0^+$（提示尺度参量 ${k}$），故恰有 $2$ 根需 $0 < k < \frac{{1}}{{e}}$。",
            explanation_en=r"$g(x)=\ln x / x$ peaks at $g(e)=1/e$ and decays to $0^+$ as $x\to+\infty$, giving $2$ roots for $k \in (0, 1/e)$.",
            steps_zh=(
                "第1步（定单调极值）：$(0,e)$ 增，$(e,+\\infty)$ 减，极大值 $1/e$。",
                "第2步（定两端极限）：$x\\to 0^+$ 趋于 $-\\infty$，$x\\to +\\infty$ 趋于 $0^+$。",
                "第3步（水平线截图）：$y=k$ 与图像两交点对应 $(0, 1/e)$。",
            ),
        )
    a = rng.choice([2, 3, 4])
    return kc_spec(
        stem_zh=rf"利用参变分离与函数 $g(x) = {a}x e^{{-x}}$ 的草图（注意 $x \to +\infty$ 时 $g(x) \to 0^+$），判定方程 ${a}x e^{{-x}} = m$ 恰有 $2$ 个不同实数根时，$m$ 的取值范围是：",
        stem_en=rf"Using $g(x) = {a}x e^{{-x}}$ ($g(x)\to 0^+$ as $x\to+\infty$), find $m$ so ${a}xe^{{-x}} = m$ has $2$ distinct real roots:",
        correct_zh=rf"$\left(0, \frac{{{a}}}{{e}}\right)$",
        correct_en=rf"$\left(0, \frac{{{a}}}{{e}}\right)$",
        distractors_zh=[
            rf"$\left(-\infty, \frac{{{a}}}{{e}}\right)$",
            rf"$\left[0, \frac{{{a}}}{{e}}\right)$",
            rf"$\left(0, \frac{{{a}}}{{e}}\right]$",
        ],
        distractors_en=[
            rf"$\left(-\infty, \frac{{{a}}}{{e}}\right)$",
            rf"$\left[0, \frac{{{a}}}{{e}}\right)$",
            rf"$\left(0, \frac{{{a}}}{{e}}\right]$",
        ],
        misc_codes=("hm_zero_deriv_limit_trend_miss", "hm_ineq_endpt_eq_err", "hm_deriv_x_vs_fx_value_swap"),
        explanation_zh=rf"$g'(x)={a}(1-x)e^{{-x}}$ 在 $(-\infty,1)$ 增、$(1,+\infty)$ 减，极大值 $g(1)=\frac{{{a}}}{{e}}$；由于 $x>0$ 时 $g(x)>0$ 且 $x\to+\infty$ 时 $g(x)\to 0^+$，故恰有两根须 $0 < m < \frac{{{a}}}{{e}}$。",
        explanation_en=rf"$g(x)$ peaks at $g(1)={a}/e$ and approaches $0^+$ as $x\to+\infty$, yielding $2$ roots on $(0, {a}/e)$.",
        steps_zh=(
            rf"第1步（求极值点）：$g'(x)=0 \implies x=1$，极大值 $\frac{{{a}}}{{e}}$。",
            "第2步（看渐近极限）：$x\\to -\\infty$ 趋于 $-\\infty$，$x\\to +\\infty$ 趋于 $0^+$。",
            rf"第3步（定两根范围）：$0 < m < \frac{{{a}}}{{e}}$。",
        ),
    )


def _hm_u13_t11_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Hidden zero substitution: f'(x) = e^x - 1/x = 0 -> e^{x0} = 1/x0 -> -ln x0 = x0
    if unseen:
        k = rng.choice([2, 3])
        return kc_spec(
            stem_zh=rf"已知函数 $f(x) = e^x - {k}\ln x$ 存在唯一隐零点 $x_0$（即 $f'(x_0) = e^{{x_0}} - \frac{{{k}}}{{x_0}} = 0$），则通过整体代换将超越项消去后，可把 $\ln x_0$ 替换为：",
            stem_en=rf"If $f(x) = e^x - {k}\ln x$ has hidden zero $x_0$ of $f'(x_0)=e^{{x_0}} - \frac{{{k}}}{{x_0}} = 0$, eliminate $\ln x_0$ as:",
            correct_zh=rf"$\ln {k} - x_0$",
            correct_en=rf"$\ln {k} - x_0$",
            distractors_zh=[
                rf"$\ln {k} + x_0$",
                rf"$x_0 - \ln {k}$",
                rf"$e^{{x_0}} - {k}$",
            ],
            distractors_en=[
                rf"$\ln {k} + x_0$",
                rf"$x_0 - \ln {k}$",
                rf"$e^{{x_0}} - {k}$",
            ],
            misc_codes=("hm_am_gm_eq_unverified", "sign_inversion", "hm_deriv_hidden_zero_subst_err"),
            explanation_zh=rf"由隐零点方程 $e^{{x_0}} = \frac{{{k}}}{{x_0}}$，两边同时取自然对数得 $x_0 = \ln {k} - \ln x_0$，移项即 $\ln x_0 = \ln {k} - x_0$，从而消去全部超越项并定号。",
            explanation_en=rf"From $e^{{x_0}} = {k}/x_0$, $\ln$ gives $x_0 = \ln {k} - \ln x_0 \implies \ln x_0 = \ln {k} - x_0$.",
            steps_zh=(
                rf"第1步（写隐零点方程）：$e^{{x_0}} = \frac{{{k}}}{{x_0}}$。",
                rf"第2步（双边取对数）：$x_0 = \ln {k} - \ln x_0$。",
                rf"第3步（整体代换）：$\ln x_0 = \ln {k} - x_0$。",
            ),
        )
    a = rng.choice([2, 3])
    return kc_spec(
        stem_zh=rf"在证明 $f(x) = e^x - \ln x > {a} - 1$（$x > 0$）时，导数零点 $x_0$ 满足 $e^{{x_0}} = \frac{{1}}{{x_0}}$，利用隐零点整体代换将极小值 $f(x_0) = e^{{x_0}} - \ln x_0$ 化简为纯代数式：",
        stem_en=rf"Using the hidden zero condition $e^{{x_0}} = \frac{{1}}{{x_0}}$, simplify $f(x_0) = e^{{x_0}} - \ln x_0$ (with offset context ${a}$) algebraically:",
        correct_zh=r"$\frac{1}{x_0} + x_0$",
        correct_en=r"$\frac{1}{x_0} + x_0$",
        distractors_zh=[
            r"$\frac{1}{x_0} - x_0$",
            r"$x_0 - \frac{1}{x_0}$",
            r"$e^{x_0} + \frac{1}{x_0}$",
        ],
        distractors_en=[
            r"$\frac{1}{x_0} - x_0$",
            r"$x_0 - \frac{1}{x_0}$",
            r"$e^{x_0} + \frac{1}{x_0}$",
        ],
        misc_codes=("hm_am_gm_eq_unverified", "sign_inversion", "hm_deriv_hidden_zero_subst_err"),
        explanation_zh=rf"由 $e^{{x_0}} = \frac{{1}}{{x_0}}$ 取对数得 $x_0 = -\ln x_0$，即 $-\ln x_0 = +x_0$！整体代入 $f(x_0) = \frac{{1}}{{x_0}} + x_0 > 2\sqrt{{1}} = 2 > {a} - 1$（当 ${a}=2$ 时成立）。",
        explanation_en=r"Since $e^{x_0}=1/x_0$ implies $-\ln x_0 = x_0$, $f(x_0) = 1/x_0 + x_0 > 2$.",
        steps_zh=(
            "第1步（取对数消 $\\ln$）：$e^{x_0}=1/x_0 \\implies -\\ln x_0 = x_0$。",
            "第2步（整体代换）：$f(x_0) = \\frac{1}{x_0} + x_0$。",
            "第3步（均值定号）：$x_0 \\neq 1$ 故 $\\frac{1}{x_0} + x_0 > 2$。",
        ),
    )


def _hm_u13_t12_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    x0 = rng.choice([2, 3, 4])
    if unseen:
        # Multiplicative extremum shift on (0, +oo): x1 < x0 < x2, show x1 * x2 > x0^2 -> construct F(x) = f(x) - f(x0^2 / x)
        return kc_spec(
            stem_zh=rf"已知定义在 $(0, +\infty)$ 上的函数 $f(x)$ 在 $x_0 = {x0}$ 处取得唯一极小值，若 $f(x_1) = f(x_2)$（$0 < x_1 < {x0} < x_2$），欲证明乘积型极值点偏移 $x_1 x_2 > {x0 * x0}$，应构造哪个对称辅助函数？",
            stem_en=rf"Function $f(x)$ on $(0,+\infty)$ has unique minimum at $x_0={x0}$. To prove $x_1 x_2 > {x0*x0}$ when $f(x_1)=f(x_2)$ ($0<x_1<{x0}<x_2$), construct:",
            correct_zh=rf"$F(x) = f(x) - f\left(\frac{{{x0 * x0}}}{{x}}\right)$",
            correct_en=rf"$F(x) = f(x) - f\left(\frac{{{x0 * x0}}}{{x}}\right)$",
            distractors_zh=[
                rf"$F(x) = f(x) - f({2 * x0} - x)$",
                rf"$F(x) = f(x) + f\left(\frac{{{x0 * x0}}}{{x}}\right)$",
                rf"$F(x) = f(x) - f\left(\frac{{{x0}}}{{x}}\right)$",
            ],
            distractors_en=[
                rf"$F(x) = f(x) - f({2 * x0} - x)$",
                rf"$F(x) = f(x) + f\left(\frac{{{x0 * x0}}}{{x}}\right)$",
                rf"$F(x) = f(x) - f\left(\frac{{{x0}}}{{x}}\right)$",
            ],
            misc_codes=("hm_deriv_chain_inner_drop", "hm_extremum_shift_sym_dir_err", "domain_boundary_omitted"),
            explanation_zh=rf"证明 $x_1 x_2 > {x0 * x0}$ 即证 $x_2 > \frac{{{x0 * x0}}}{{x_1}}$，因此将 $\frac{{{x0 * x0}}}{{x}}$ 代入 $f$ 构造乘积对称差函数 $F(x) = f(x) - f\left(\frac{{{x0 * x0}}}{{x}}\right)$。",
            explanation_en=rf"To compare $x_2$ against ${x0*x0}/x_1$, construct $F(x) = f(x) - f({x0*x0}/x)$.",
            steps_zh=(
                rf"第1步（目标转化）：$x_1 x_2 > {x0*x0} \iff x_2 > \frac{{{x0*x0}}}{{x_1}}$。",
                rf"第2步（对称构造）：$F(x) = f(x) - f\left(\frac{{{x0*x0}}}{{x}}\right)$。",
                "第3步（求导判单调）：求 $F'(x)$ 时注意链式乘 $-\\frac{x_0^2}{x^2}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"已知函数 $f(x)$ 在 $x_0 = {x0}$ 处取得唯一极小值（先减后增），若 $f(x_1) = f(x_2)$ 且 $x_1 < {x0} < x_2$，欲严证极值点偏移 $x_1 + x_2 > {2 * x0}$，构造对称辅助函数 $F(x) = f(x) - f({2 * x0} - x)$ 后，在区间 $(0, {x0})$ 上通常需证明 $F(x)$ 的单调性与符号满足：",
        stem_en=rf"To prove $x_1 + x_2 > {2 * x0}$ using $F(x) = f(x) - f({2 * x0} - x)$ where $f$ decreases then increases around $x_0 = {x0}$, what should hold on $(0, {x0})$?",
        correct_zh=rf"$F(x)$ 在 $(0, {x0})$ 单调递减（$F'(x) < 0$）从而 $F(x_1) > F({x0}) = 0 \implies f(x_2) > f({2 * x0} - x_1)$",
        correct_en=rf"$F(x)$ decreases on $(0, {x0})$ so $F(x_1) > F({x0}) = 0 \implies f(x_2) > f({2 * x0} - x_1)$",
        distractors_zh=[
            rf"$F(x)$ 在 $(0, {x0})$ 单调递增从而 $F(x_1) < 0$",
            rf"只需证明 $F({x0}) = 0$，无需对 $F(x)$ 求导判断左右导数符号",
            rf"在区间 $({x0}, +\infty)$ 上得到 $x_2 < {2 * x0} - x_1$ 即证明了 $x_1 + x_2 > {2 * x0}$",
        ],
        distractors_en=[
            rf"$F(x)$ increases on $(0, {x0})$ giving $F(x_1) < 0$",
            "Only $F(x_0)=0$ is needed",
            rf"$x_2 < {2*x0}-x_1$ proves $x_1+x_2 > {2*x0}$",
        ],
        misc_codes=("hm_deriv_chain_inner_drop", "hm_extremum_shift_sym_dir_err", "domain_boundary_omitted"),
        explanation_zh=rf"由 $F(x_1) = f(x_1) - f({2*x0}-x_1) > 0$ 与 $f(x_1)=f(x_2)$ 得 $f(x_2) > f({2*x0}-x_1)$；因 $x_2 > {x0}$ 且 ${2*x0}-x_1 > {x0}$ 同处单调递增区，故 $x_2 > {2*x0}-x_1 \implies x_1+x_2 > {2*x0}$。",
        explanation_en=rf"$F$ decreasing on $(0, {x0})$ gives $f(x_2)=f(x_1)>f({2*x0}-x_1)$; monotonicity on $({x0},+\infty)$ yields $x_2 > {2*x0}-x_1$.",
        steps_zh=(
            rf"第1步（对称构造）：$F(x) = f(x) - f({2 * x0} - x)$，$F({x0}) = 0$。",
            rf"第2步（判符号）：$x_1 < {x0}$ 时若 $F'(x) < 0$，则 $f(x_2) > f({2 * x0} - x_1)$。",
            rf"第3步（同侧脱 $f$）：同在递增区 $({x0}, +\infty)$ 推出 $x_1 + x_2 > {2 * x0}$。",
        ),
    )


def _hm_u14_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([3, 4, 5])
    b = rng.choice([2, 3])
    c = rng.choice([2, 4])
    if unseen:
        # Either direct A->C (c ways) OR A->B->C (a*b ways): total = c + a*b
        tot = c + a * b
        return kc_spec(
            stem_zh=rf"从甲地到丙地有两种互斥方案：方案一从甲地直达丙地有 ${c}$ 条航线；方案二必须经乙地中转（甲到乙有 ${a}$ 条路，乙到丙有 ${b}$ 条路）。按照分类相加与分步相乘原则，共有多少种不同走法？",
            stem_en=rf"To travel A to C: either ${c}$ direct flights, or via B with ${a}$ A$\to$B routes and ${b}$ B$\to$C routes. Total ways:",
            correct_zh=rf"${tot}$ 种",
            correct_en=rf"${tot}$ ways (${a}\times {b} + {c}$)",
            distractors_zh=[
                rf"${c * a * b}$ 种",
                rf"${c + a + b}$ 种",
                rf"${(c + a) * b}$ 种",
            ],
            distractors_en=[
                rf"${c * a * b}$ ways",
                rf"${c + a + b}$ ways",
                rf"${(c + a) * b}$ ways",
            ],
            misc_codes=("hm_counting_overlap_or_omit", "hm_empty_set_omitted", "converse_confusion"),
            explanation_zh=rf"两类方案互斥且各自能独立完成“甲到丙”，用分类加法；方案二内部需“甲$\to$乙”和“乙$\to$丙”两步缺一不可，用分步乘法：${c} + {a}\times {b} = {tot}$ 种。",
            explanation_en=rf"Addition across mutually exclusive cases, multiplication across sequential steps: ${c} + {a}\times {b} = {tot}$.",
            steps_zh=(
                rf"第1步（算中转类）：分步相乘得 ${a} \times {b} = {a * b}$ 种。",
                rf"第2步（与直达类相加）：分类相加得 ${c} + {a * b}$。",
                rf"第3步（防重漏）：共 ${tot}$ 种。",
            ),
        )
    return kc_spec(
        stem_zh=rf"书架第一层放有 ${a}$ 本不同数学书，第二层放有 ${b}$ 本不同物理书，第三层放有 ${c}$ 本不同化学书。“任取 $1$ 本书”与“从每层各取 $1$ 本书”的取法种数分别是：",
        stem_en=rf"A shelf has ${a}$ math, ${b}$ physics, and ${c}$ chemistry books. Ways to pick 1 book vs. 1 from each layer:",
        correct_zh=rf"${a + b + c}$ 种；${a * b * c}$ 种",
        correct_en=rf"${a + b + c}$ ways; ${a * b * c}$ ways",
        distractors_zh=[
            rf"${a * b * c}$ 种；${a + b + c}$ 种",
            rf"${a + b + c}$ 种；${a + b + c}$ 种",
            rf"${a * b * c}$ 种；${a * b * c}$ 种",
        ],
        distractors_en=[
            rf"${a * b * c}$ ways; ${a + b + c}$ ways",
            rf"${a + b + c}$ ways; ${a + b + c}$ ways",
            rf"${a * b * c}$ ways; ${a * b * c}$ ways",
        ],
        misc_codes=("hm_counting_overlap_or_omit", "hm_empty_set_omitted", "converse_confusion"),
        explanation_zh=rf"任取 $1$ 本书：任选一层即可独立完成（分类加法），共 ${a}+{b}+{c}={a+b+c}$ 种；每层各取 $1$ 本：三步缺一不可（分步乘法），共 ${a}\times {b}\times {c}={a*b*c}$ 种。",
        explanation_en=rf"Picking 1 book uses addition (${a+b+c}$); picking 1 per layer uses multiplication (${a*b*c}$).",
        steps_zh=(
            "第1步（界定“独立完成”）：任取一本用分类加法。",
            "第2步（界定“缺一不可”）：每层各取一本用分步乘法。",
            rf"第3步（核对结果）：${a + b + c}$ 种与 ${a * b * c}$ 种。",
        ),
    )


def _hm_u14_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # P(B1)=0.6, P(B2)=0.4; P(A|B1)=0.1, P(A|B2)=0.05 -> P(A)=0.06+0.02=0.08; P(B1|A)=0.06/0.08=3/4
    # Vary P(B1) in {0.5, 0.6, 0.8}
    p_b1, p_a1, p_a2 = rng.choice([
        (Fraction(3, 5), Fraction(1, 10), Fraction(1, 20)),
        (Fraction(7, 10), Fraction(1, 5), Fraction(1, 10)),
        (Fraction(4, 5), Fraction(1, 20), Fraction(1, 10)),
    ])
    p_b2 = 1 - p_b1
    p_a = p_b1 * p_a1 + p_b2 * p_a2
    p_post = (p_b1 * p_a1) / p_a
    if unseen:
        return kc_spec(
            stem_zh=rf"某工厂由甲、乙两台机床加工同一种零件，甲机床产量占 ${fmt_frac(p_b1)}$、乙机床占 ${fmt_frac(p_b2)}$，甲、乙次品率分别为 ${fmt_frac(p_a1)}$ 与 ${fmt_frac(p_a2)}$。现从总产品中任抽 $1$ 件发现是次品，由贝叶斯公式求该次品出自甲机床的后验概率：",
            stem_en=rf"Machines A and B produce fractions ${fmt_frac(p_b1)}$ and ${fmt_frac(p_b2)}$ with defect rates ${fmt_frac(p_a1)}$ and ${fmt_frac(p_a2)}$. Given a defective part, find $P(\text{{A}} \mid \text{{defect}})$:",
            correct_zh=rf"${fmt_frac(p_post)}$",
            correct_en=rf"${fmt_frac(p_post)}$",
            distractors_zh=[
                rf"${fmt_frac(p_a1)}$",
                rf"${fmt_frac(p_b1 * p_a1)}$",
                rf"${fmt_frac(1 - p_post)}$",
            ],
            distractors_en=[
                rf"${fmt_frac(p_a1)}$",
                rf"${fmt_frac(p_b1 * p_a1)}$",
                rf"${fmt_frac(1 - p_post)}$",
            ],
            misc_codes=("hm_total_prob_partition_gap", "hm_cond_prob_swap_given", "formula_misapplied"),
            explanation_zh=rf"先用全概率公式算 $P(A)={fmt_frac(p_b1)}\cdot {fmt_frac(p_a1)}+{fmt_frac(p_b2)}\cdot {fmt_frac(p_a2)}={fmt_frac(p_a)}$，再由贝叶斯公式“由果溯因”得 $P(B_1\mid A)=\frac{{{fmt_frac(p_b1 * p_a1)}}}{{{fmt_frac(p_a)}}}={fmt_frac(p_post)}$。",
            explanation_en=rf"Total probability $P(A)={fmt_frac(p_a)}$; Bayes gives $P(B_1\mid A) = {fmt_frac(p_post)}$.",
            steps_zh=(
                rf"第1步（全概率求分母）：$P(A) = {fmt_frac(p_a)}$。",
                rf"第2步（贝叶斯求分子）：$P(B_1 A) = {fmt_frac(p_b1 * p_a1)}$。",
                rf"第3步（相除得后验）：${fmt_frac(p_post)}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"甲、乙两车间生产同一产品，产量占比分别为 ${fmt_frac(p_b1)}$ 与 ${fmt_frac(p_b2)}$（构成样本空间完整划分），已知次品率分别为 ${fmt_frac(p_a1)}$ 与 ${fmt_frac(p_a2)}$。利用全概率公式求任取一件产品为次品的概率 $P(A)$：",
        stem_en=rf"Workshops 1 and 2 make fractions ${fmt_frac(p_b1)}$ and ${fmt_frac(p_b2)}$ with defect rates ${fmt_frac(p_a1)}$ and ${fmt_frac(p_a2)}$. Find total defect probability $P(A)$:",
        correct_zh=rf"${fmt_frac(p_a)}$",
        correct_en=rf"${fmt_frac(p_a)}$",
        distractors_zh=[
            rf"${fmt_frac((p_a1 + p_a2) / 2)}$",
            rf"${fmt_frac(p_a1 + p_a2)}$",
            rf"${fmt_frac(p_b1 * p_a1)}$",
        ],
        distractors_en=[
            rf"${fmt_frac((p_a1 + p_a2) / 2)}$",
            rf"${fmt_frac(p_a1 + p_a2)}$",
            rf"${fmt_frac(p_b1 * p_a1)}$",
        ],
        misc_codes=("hm_total_prob_partition_gap", "hm_cond_prob_swap_given", "formula_misapplied"),
        explanation_zh=rf"全概率公式必须按各分支概率加权求和：$P(A)=P(B_1)P(A\mid B_1)+P(B_2)P(A\mid B_2)={fmt_frac(p_b1)}\cdot {fmt_frac(p_a1)}+{fmt_frac(p_b2)}\cdot {fmt_frac(p_a2)}={fmt_frac(p_a)}$。",
        explanation_en=rf"Law of Total Probability weights each branch: $P(A) = {fmt_frac(p_a)}$.",
        steps_zh=(
            "第1步（验证完备划分）：两车间占比之和为 $1$。",
            rf"第2步（多分支加权求和）：${fmt_frac(p_b1*p_a1)} + {fmt_frac(p_b2*p_a2)}$。",
            rf"第3步（得总概率）：${fmt_frac(p_a)}$。",
        ),
    )


def _hm_u14_t09_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n_tot = rng.choice([10, 12])
    m_def = rng.choice([3, 4])
    k_draw = rng.choice([2, 3])
    if unseen:
        return kc_spec(
            stem_zh=rf"某批产品共有 ${n_tot}$ 件，其中次品有 ${m_def}$ 件，现采用有放回方式依次抽取 ${k_draw}$ 件，记抽到的次品数为 $X$，则 $X$ 服从的分布及期望 $E(X)$ 分别是：",
            stem_en=rf"From ${n_tot}$ items (${m_def}$ defective), draw ${k_draw}$ with replacement. Distribution and expectation $E(X)$ of defect count $X$:",
            correct_zh=rf"二项分布 $X \sim B\left({k_draw}, \frac{{{m_def}}}{{{n_tot}}}\right)$，$E(X) = {fmt_frac(Fraction(k_draw * m_def, n_tot))}$",
            correct_en=rf"Binomial $B\left({k_draw}, \frac{{{m_def}}}{{{n_tot}}}\right)$, $E(X) = {fmt_frac(Fraction(k_draw * m_def, n_tot))}$",
            distractors_zh=[
                rf"超几何分布 $H({k_draw}, {m_def}, {n_tot})$，$E(X) = {fmt_frac(Fraction(k_draw * m_def, n_tot))}$",
                rf"二项分布 $B\left({n_tot}, \frac{{{k_draw}}}{{{n_tot}}}\right)$，$E(X) = {k_draw}$",
                rf"正态分布，$E(X) = {m_def}$",
            ],
            distractors_en=[
                rf"Hypergeometric $H({k_draw}, {m_def}, {n_tot})$",
                rf"Binomial $B({n_tot}, {k_draw}/{n_tot})$",
                "Normal distribution",
            ],
            misc_codes=("hm_binom_vs_hypergeom_mix", "hm_rv_pmf_sum_not_one", "hm_mutually_excl_vs_indep"),
            explanation_zh=rf"有放回抽取时每次抽到次品概率独立且恒为 $p = \frac{{{m_def}}}{{{n_tot}}}$，故服从二项分布 $B({k_draw}, p)$，期望 $E(X) = np = {fmt_frac(Fraction(k_draw * m_def, n_tot))}$。",
            explanation_en=rf"Sampling with replacement keeps probability constant, giving Binomial $B({k_draw}, {m_def}/{n_tot})$.",
            steps_zh=(
                "第1步（判放回方式）：有放回抽样各次试验相互独立。",
                rf"第2步（定二项分布）：$n={k_draw},\; p={fmt_frac(Fraction(m_def, n_tot))}$。",
                rf"第3步（求期望）：$E(X)=np={fmt_frac(Fraction(k_draw * m_def, n_tot))}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"从 ${n_tot}$ 件产品（其中含 ${m_def}$ 件次品）中一次性不放回随机抽取 ${k_draw}$ 件，记其中次品件数为 $X$，则随机变量 $X$ 服从的分布类型是：",
        stem_en=rf"From ${n_tot}$ items (${m_def}$ defective), draw ${k_draw}$ without replacement. What distribution does defect count $X$ follow?",
        correct_zh=rf"超几何分布",
        correct_en=r"Hypergeometric distribution",
        distractors_zh=[
            rf"二项分布 $B\left({k_draw}, \frac{{{m_def}}}{{{n_tot}}}\right)$",
            rf"二项分布 $B\left({n_tot}, \frac{{{m_def}}}{{{n_tot}}}\right)$",
            "标准正态分布 $N(0, 1)$",
        ],
        distractors_en=[
            rf"Binomial $B({k_draw}, {m_def}/{n_tot})$",
            rf"Binomial $B({n_tot}, {m_def}/{n_tot})$",
            "Standard normal $N(0, 1)$",
        ],
        misc_codes=("hm_binom_vs_hypergeom_mix", "hm_rv_pmf_sum_not_one", "hm_mutually_excl_vs_indep"),
        explanation_zh=rf"有限总体（$N={n_tot}$）且不放回抽样时每次抽取不再独立、概率改变，因此 $X$ 严格服从超几何分布，而非二项分布。",
        explanation_en=rf"Finite population ($N={n_tot}$) without replacement breaks independence, yielding the hypergeometric distribution.",
        steps_zh=(
            rf"第1步（看总体与放回）：有限总体 $N={n_tot}$ 且不放回。",
            "第2步（判独立性）：各次抽取概率改变，非独立重复试验。",
            "第3步（定分布）：$X$ 服从超几何分布。",
        ),
    )


TEMPLATES: dict[str, KcSpecFn] = {
    "h_math.m1.k2": _hm_m1_k2,
    "h_math.m1.k3": _hm_m1_k3,
    "h_math.m1.k4": _hm_m1_k4,
    "h_math.m1.k5": _hm_m1_k5,
    "h_math.m1.k6": _hm_m1_k6,
    "h_math.m2.k1": _hm_m2_k1,
    "h_math.m2.k2": _hm_m2_k2,
    "h_math.m2.k4": _hm_m2_k4,
    "h_math.m2.k5": _hm_m2_k5,
    "h_math.m2.k6": _hm_m2_k6,
    "h_math.m2.k7": _hm_m2_k7,
    "h_math.m3.k1": _hm_m3_k1,
    "h_math.m3.k2": _hm_m3_k2,
    "h_math.m3.k3": _hm_m3_k3,
    "h_math.m3.k4": _hm_m3_k4,
    "h_math.m3.k5": _hm_m3_k5,
    "h_math.m3.k6": _hm_m3_k6,
    "h_math.m4.k1": _hm_m4_k1,
    "h_math.m4.k2": _hm_m4_k2,
    "h_math.m4.k4": _hm_m4_k4,
    "h_math.m4.k5": _hm_m4_k5,
    "h_math.m4.k6": _hm_m4_k6,
    "h_math.m5.k1": _hm_m5_k1,
    "h_math.m5.k2": _hm_m5_k2,
    "h_math.m5.k3": _hm_m5_k3,
    "h_math.m5.k4": _hm_m5_k4,
    "h_math.m5.k5": _hm_m5_k5,
    "h_math.m6.k1": _hm_m6_k1,
    "h_math.m6.k2": _hm_m6_k2,
    "h_math.m6.k3": _hm_m6_k3,
    "h_math.m6.k4": _hm_m6_k4,
    "h_math.m6.k5": _hm_m6_k5,
    "h_math.m7.k1": _hm_m7_k1,
    "h_math.m7.k2": _hm_m7_k2,
    "h_math.m7.k3": _hm_m7_k3,
    "h_math.m7.k4": _hm_m7_k4,
    "h_math.m7.k5": _hm_m7_k5,
    "h_math.m7.k6": _hm_m7_k6,
    "h_math.m8.k1": _hm_m8_k1,
    "h_math.m8.k3": _hm_m8_k3,
    "h_math.m8.k4": _hm_m8_k4,
    "h_math.m8.k5": _hm_m8_k5,
    "h_math.m8.k6": _hm_m8_k6,
    "h_math.m9.k1": _hm_m9_k1,
    "h_math.m9.k2": _hm_m9_k2,
    "h_math.m9.k3": _hm_m9_k3,
    "h_math.m9.k4": _hm_m9_k4,
    "h_math.m9.k5": _hm_m9_k5,
    "h_math.m10.k1": _hm_m10_k1,
    "h_math.m10.k2": _hm_m10_k2,
    "h_math.m10.k3": _hm_m10_k3,
    "h_math.m10.k4": _hm_m10_k4,
    "h_math.m10.k5": _hm_m10_k5,
    "h_math.m10.k6": _hm_m10_k6,
    # v2 union (16 flagships + 31 non-overlapping anchors = 47)
    "h_math.u01.t02.s3": _hm_u01_t02_s3,
    "h_math.u01.t04.s1": _hm_u01_t04_s1,
    "h_math.u01.t07.s2": _hm_u01_t07_s2,
    "h_math.u02.t02.s2": _hm_u02_t02_s2,
    "h_math.u02.t04.s2": _hm_u02_t04_s2,
    "h_math.u02.t09.s2": _hm_u02_t09_s2,
    "h_math.u03.t04.s2": _hm_u03_t04_s2,
    "h_math.u03.t05.s1": _hm_u03_t05_s1,
    "h_math.u04.t03.s2": _hm_u04_t03_s2,
    "h_math.u04.t07.s2": _hm_u04_t07_s2,
    "h_math.u04.t09.s2": _hm_u04_t09_s2,
    "h_math.u05.t02.s2": _hm_u05_t02_s2,
    "h_math.u05.t07.s2": _hm_u05_t07_s2,
    "h_math.u06.t02.s2": _hm_u06_t02_s2,
    "h_math.u06.t04.s2": _hm_u06_t04_s2,
    "h_math.u07.t02.s2": _hm_u07_t02_s2,
    "h_math.u07.t07.s2": _hm_u07_t07_s2,
    "h_math.u08.t02.s2": _hm_u08_t02_s2,
    "h_math.u08.t09.s1": _hm_u08_t09_s1,
    "h_math.u09.t04.s2": _hm_u09_t04_s2,
    "h_math.u09.t07.s2": _hm_u09_t07_s2,
    "h_math.u10.t03.s2": _hm_u10_t03_s2,
    "h_math.u10.t07.s2": _hm_u10_t07_s2,
    "h_math.u11.t02.s2": _hm_u11_t02_s2,
    "h_math.u11.t04.s2": _hm_u11_t04_s2,
    "h_math.u11.t08.s2": _hm_u11_t08_s2,
    "h_math.u12.t02.s2": _hm_u12_t02_s2,
    "h_math.u12.t06.s3": _hm_u12_t06_s3,
    "h_math.u13.t01.s1": _hm_u13_t01_s1,
    "h_math.u13.t02.s1": _hm_u13_t02_s1,
    "h_math.u13.t02.s2": _hm_u13_t02_s2,
    "h_math.u13.t03.s2": _hm_u13_t03_s2,
    "h_math.u13.t04.s1": _hm_u13_t04_s1,
    "h_math.u13.t05.s2": _hm_u13_t05_s2,
    "h_math.u13.t05.s3": _hm_u13_t05_s3,
    "h_math.u13.t06.s1": _hm_u13_t06_s1,
    "h_math.u13.t06.s2": _hm_u13_t06_s2,
    "h_math.u13.t07.s2": _hm_u13_t07_s2,
    "h_math.u13.t08.s2": _hm_u13_t08_s2,
    "h_math.u13.t09.s2": _hm_u13_t09_s2,
    "h_math.u13.t09.s3": _hm_u13_t09_s3,
    "h_math.u13.t10.s2": _hm_u13_t10_s2,
    "h_math.u13.t11.s2": _hm_u13_t11_s2,
    "h_math.u13.t12.s3": _hm_u13_t12_s3,
    "h_math.u14.t01.s1": _hm_u14_t01_s1,
    "h_math.u14.t06.s2": _hm_u14_t06_s2,
    "h_math.u14.t09.s1": _hm_u14_t09_s1,
}
