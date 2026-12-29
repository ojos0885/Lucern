"""Per-KC parameterized STEM templates for ``u_calc``."""

from __future__ import annotations

from fractions import Fraction
import math
import random

from . import KcSpecFn, KcTemplateSpec, fmt_frac, kc_spec


def _uc_m1_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 5))
        b = a + 1
        return kc_spec(
            stem_zh=rf"用夹逼准则求 $\lim_{{n\to\infty}}({a}+(-1)^n/\sqrt n)$。",
            stem_en=rf"Use the squeeze theorem to evaluate $\lim_{{n\to\infty}}({a}+(-1)^n/\sqrt n)$.",
            correct_zh=rf"${a}$",
            correct_en=rf"${a}$",
            distractors_zh=[rf"${b}$", rf"$-{a}$", "振荡发散"],
            distractors_en=[rf"${b}$", rf"$-{a}$", "Oscillatory divergence"],
            misc_codes=(
                "uc_squeeze_mono_bound_miss",
                "uc_important_lim_form",
                "uc_limit_arith_exist_req",
            ),
            explanation_zh=rf"与 ${a}$ 的距离恰为 $1/\sqrt n$，两侧界都趋于 ${a}$。",
            explanation_en=rf"The distance to ${a}$ is exactly $1/\sqrt n$, which tends to zero.",
        )
    k = rng.choice([2, 3, 5])
    return kc_spec(
        stem_zh=f"利用夹逼准则计算数列极限 $\\lim_{{n\\to\\infty}} \\frac{{n + \\sin({k}n)}}{{n}}$ 的值为：",
        stem_en=f"Use the squeeze theorem to evaluate $\\lim_{{n\\to\\infty}} \\frac{{n + \\sin({k}n)}}{{n}}$:",
        correct_zh="$1$",
        correct_en="$1$",
        distractors_zh=[f"${k}$", "$0$", "不存在"],
        distractors_en=[f"${k}$", "$0$", "Does not exist"],
        explanation_zh=f"由 $|\\sin({k}n)|\\le 1$ 得 $1 - \\frac{{1}}{{n}} \\le \\frac{{n+\\sin({k}n)}}{{n}} \\le 1 + \\frac{{1}}{{n}}$，两端均趋于 $1$，故极限为 $1$。",
        explanation_en=f"Since $1 - 1/n \\le 1 + \\sin({k}n)/n \\le 1 + 1/n$, both bounds tend to $1$.",
        misc_codes=(
            "uc_squeeze_mono_bound_miss",
            "uc_limit_arith_exist_req",
            "uc_equiv_inf_in_sum",
        ),
    )


def _uc_m1_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 5))
        b = 2 * a
        answers = (rf"$e^{{-{b}}}$", rf"$e^{{{b}}}$", "$1$", rf"$e^{{-{a}}}$")
        return kc_spec(
            stem_zh=rf"求 $\lim_{{x\to0}}(1-{a} x)^{{2/x}}$。",
            stem_en=rf"Evaluate $\lim_{{x\to0}}(1-{a} x)^{{2/x}}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_important_lim_form",
                "uc_lhopital_power_indet_direct",
                "coefficient_dropped",
            ),
            explanation_zh=rf"零点附近底数为正，取对数后 $2\ln(1-{a} x)/x\to-{b}$，再取指数。",
            explanation_en=rf"The base is positive near zero. The logarithm $2\ln(1-{a} x)/x$ tends to $-{b}$. Exponentiate.",
        )
    k = rng.choice([2, 3, 4])
    return kc_spec(
        stem_zh=f"利用第二重要极限计算 $\\lim_{{x\\to\\infty}} \\left(1 + \\frac{{{k}}}{{x}}\\right)^x$ 等于：",
        stem_en=f"Evaluate $\\lim_{{x\\to\\infty}} \\left(1 + \\frac{{{k}}}{{x}}\\right)^x$:",
        correct_zh=f"$e^{{{k}}}$",
        correct_en=f"$e^{{{k}}}$",
        distractors_zh=["$e$", "$e^{-1}$", f"$e^{{1/{k}}}$"],
        distractors_en=["$e$", "$e^{-1}$", f"$e^{{1/{k}}}$"],
        explanation_zh=f"变形为 $\\left[\\left(1 + \\frac{{{k}}}{{x}}\\right)^{{x/{k}}}\\right]^{{{k}}} \\to e^{{{k}}}$。",
        explanation_en=f"Rewrite as $\\left[\\left(1 + {k}/x\\right)^{{x/{k}}}\\right]^{{{k}}} \\to e^{{{k}}}$.",
        misc_codes=("uc_important_lim_form", "uc_squeeze_mono_bound_miss", "uc_equiv_inf_in_sum"),
    )


def _uc_m1_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 4, 6))
        b = a * a // 2
        answers = (rf"$-{b}$", "$0$", rf"${b}$", "$-1/2$")
        return kc_spec(
            stem_zh=rf"求 $\lim_{{x\to0}}\frac{{\ln(1+{a} x)-{a} x}}{{x^2}}$。",
            stem_en=rf"Evaluate $\lim_{{x\to0}}\frac{{\ln(1+{a} x)-{a} x}}{{x^2}}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("uc_equiv_inf_in_sum", "uc_taylor_remainder_order", "coefficient_dropped"),
            explanation_zh=rf"展开至二阶得 $\ln(1+{a} x)={a} x-{b} x^2+o(x^2)$。一次项相消。",
            explanation_en=rf"The linear terms cancel since $\ln(1+{a} x)={a} x-{b} x^2+o(x^2)$.",
        )
    a = rng.choice([2, 3, 4])
    val = Fraction(a**3, 6)
    return kc_spec(
        stem_zh=f"计算极限 $\\lim_{{x\\to 0}} \\frac{{{a}x - \\sin({a}x)}}{{x^3}}$的值：",
        stem_en=f"Evaluate $\\lim_{{x\\to 0}} \\frac{{{a}x - \\sin({a}x)}}{{x^3}}$:",
        correct_zh=f"${fmt_frac(val)}$",
        correct_en=f"${fmt_frac(val)}$",
        distractors_zh=["$0$", f"${fmt_frac(Fraction(a, 6))}$", f"${fmt_frac(Fraction(a**3, 3))}$"],
        distractors_en=["$0$", f"${fmt_frac(Fraction(a, 6))}$", f"${fmt_frac(Fraction(a**3, 3))}$"],
        explanation_zh=f"加减项不可直接用 $\\sin({a}x)\\sim {a}x$ 消为零；由泰勒展开 $\\sin({a}x) = {a}x - \\frac{{({a}x)^3}}{{6}} + o(x^3)$，得极限 ${fmt_frac(val)}$。",
        explanation_en=f"Taylor expand $\\sin({a}x) = {a}x - ({a}x)^3/6 + o(x^3)$, yielding ${fmt_frac(val)}$.",
        misc_codes=("uc_equiv_inf_in_sum", "uc_taylor_remainder_order", "uc_eps_delta_quantifier"),
    )


def _uc_m1_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((3, 5, 7))
        answers = (rf"$2/{a}$", rf"$1/{a}$", rf"${a}/2$", "$0$")
        return kc_spec(
            stem_zh=rf"求比值极限 $\lim_{{x\to0}}\frac{{\tan(2x)}}{{e^{{{a} x}}-1}}$。",
            stem_en=rf"Evaluate $\lim_{{x\to0}}\frac{{\tan(2x)}}{{e^{{{a} x}}-1}}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "coefficient_dropped",
                "uc_important_lim_form",
                "uc_infinitesimal_order_swap",
            ),
            explanation_zh=rf"分子与 $2x$ 等价，分母与 ${a} x$ 等价，故极限为 $2/{a}$。",
            explanation_en=rf"The numerator is asymptotic to $2x$ and the denominator to ${a} x$. Their ratio tends to $2/{a}$.",
        )
    k = rng.choice([2, 3, 5])
    return kc_spec(
        stem_zh=f"计算乘除因式极限 $\\lim_{{x\\to 0}} \\frac{{\\ln(1 + {k}x)}}{{\\sin x}}$ 的值为：",
        stem_en=f"Evaluate $\\lim_{{x\\to 0}} \\frac{{\\ln(1 + {k}x)}}{{\\sin x}}$:",
        correct_zh=f"${k}$",
        correct_en=f"${k}$",
        distractors_zh=[f"${k * k}$", rf"$e^{{{k}}}$", f"$\\frac{{1}}{{{k}}}$"],
        distractors_en=[f"${k * k}$", rf"$e^{{{k}}}$", f"$\\frac{{1}}{{{k}}}$"],
        explanation_zh=f"乘除因子可安全替换：$\\ln(1+{k}x)\\sim {k}x$，$\\sin x\\sim x$，故比值极限为 ${k}$。",
        explanation_en=f"For products/quotients, $\\ln(1+{k}x)\\sim {k}x$ and $\\sin x\\sim x$, giving ${k}$.",
        misc_codes=("uc_equiv_inf_in_sum", "uc_important_lim_form", "uc_eps_delta_quantifier"),
    )


def _uc_m1_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        answers = (r"$(0,+\infty)$", r"$(+\infty,0)$", r"$(-\infty,+\infty)$", "$(0,0)$")
        return kc_spec(
            stem_zh=rf"求 $f(x)=e^{{1/(x-{a})}}$ 在 $x={a}$ 处的左、右极限，按此顺序排列。",
            stem_en=rf"Find the ordered pair of left and right limits of $e^{{1/(x-{a})}}$ at $x={a}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_one_sided_lim_sign",
                "uc_piecewise_abs_domain_err",
                "uc_discontinuity_type_err",
            ),
            explanation_zh=r"左侧指数趋于 $-\infty$，指数函数趋于 $0$。右侧指数趋于 $+\infty$，函数无限增大。",
            explanation_en=r"The exponent tends to $-\infty$ from the left and $+\infty$ from the right. Exponentiation gives the indicated pair.",
        )
    k = rng.choice([2, 3, 4])
    return kc_spec(
        stem_zh=f"考察函数 $f(x) = \\frac{{|x - {k}|}}{{x - {k}}}$ 在 $x \\to {k}$ 处的左右极限及总体极限存在性：",
        stem_en=f"Examine the left/right limits of $f(x) = \\frac{{|x - {k}|}}{{x - {k}}}$ as $x \\to {k}$:",
        correct_zh="左极限为 $-1$、右极限为 $1$，极限不存在",
        correct_en="Left limit $-1$, right limit $1$; overall limit does not exist",
        distractors_zh=[
            "左、右极限均为 $1$，故极限为 $1$",
            "左、右极限均为 $0$，故极限为 $0$",
            "左极限为 $1$、右极限为 $-1$，极限存在",
        ],
        distractors_en=[
            "Both one-sided limits equal $1$",
            "Both one-sided limits equal $0$",
            "Left limit $1$, right limit $-1$; limit exists",
        ],
        explanation_zh=f"$x\\to {k}^-$ 时 $|x-{k}| = -(x-{k})$ 比值为 $-1$；$x\\to {k}^+$ 时为 $1$，左右极限不等故极限不存在。",
        explanation_en="Left-hand limit is $-1$ and right-hand limit is $+1$, so the two-sided limit does not exist.",
        misc_codes=("uc_discontinuity_type_err", "uc_limit_arith_exist_req", "uc_equiv_inf_in_sum"),
    )


def _uc_m2_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((3, 5, 7))
        b = a + 2
        answers = (rf"${b}/2$", rf"${b}$", rf"${a}/2$", rf"$2/{b}$")
        return kc_spec(
            stem_zh=rf"设 $f(x)=x+{a}$ 当 $x<2$，$f(x)=kx$ 当 $x\ge2$。求使 $f$ 连续的 $k$。",
            stem_en=rf"Let $f(x)=x+{a}$ for $x<2$ and $f(x)=kx$ for $x\ge2$. Which $k$ gives continuity?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_discontinuity_type_err",
                "uc_piecewise_abs_domain_err",
                "coefficient_dropped",
            ),
            explanation_zh=rf"接缝处左极限为 ${b}$，右极限与函数值均为 $2k$，故 $2k={b}$。",
            explanation_en=rf"At the join the left limit is ${b}$, while the right limit and value are $2k$. Solve $2k={b}$.",
        )
    a = rng.choice([2, 3, 4])
    k = 1 + a
    return kc_spec(
        stem_zh=f"分段函数 $f(x) = \\begin{{cases}} x + {a}, & x < 1 \\\\ kx^2, & x \\ge 1 \\end{{cases}}$ 在 $x = 1$ 处连续，则常数 $k$ 等于：",
        stem_en=f"For $f(x) = \\begin{{cases}} x + {a}, & x < 1 \\\\ kx^2, & x \\ge 1 \\end{{cases}}$ to be continuous at $x = 1$, find $k$:",
        correct_zh=f"${k}$",
        correct_en=f"${k}$",
        distractors_zh=[f"${a}$", f"$1/{k}$", f"$-{a}$"],
        distractors_en=[f"${a}$", f"$1/{k}$", f"$-{a}$"],
        explanation_zh=f"连续要求 $\\lim_{{x\\to 1^-}} f(x) = f(1) = \\lim_{{x\\to 1^+}} f(x)$，即 $1 + {a} = k \\implies k = {k}$。",
        explanation_en=f"Continuity requires $\\lim_{{x\\to 1^-}} f(x) = 1+{a} = k\\cdot 1^2 = f(1)$, so $k = {k}$.",
        misc_codes=(
            "uc_discontinuity_type_err",
            "uc_eps_delta_quantifier",
            "uc_ivt_rolle_endpt_miss",
        ),
    )


def _uc_m2_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        return kc_spec(
            stem_zh=rf"函数 $f(x)=\lfloor x\rfloor$ 在 $x={a}$ 处有何性质？",
            stem_en=rf"Classify $f(x)=\lfloor x\rfloor$ at $x={a}$.",
            correct_zh="跳跃间断",
            correct_en="Jump discontinuity",
            distractors_zh=["可去间断", "连续但有折角", "振荡间断"],
            distractors_en=[
                "Removable discontinuity",
                "Continuous with a corner",
                "Oscillatory discontinuity",
            ],
            misc_codes=(
                "uc_discontinuity_type_err",
                "uc_one_sided_lim_sign",
                "uc_piecewise_abs_domain_err",
            ),
            explanation_zh=rf"左极限为 ${a}-1$，右极限为 ${a}$。两侧有限而不等。",
            explanation_en=rf"The left and right limits are ${a}-1$ and ${a}$. They are finite and unequal.",
        )
    a = rng.choice([1, 2, 3])
    return kc_spec(
        stem_zh=f"函数 $f(x) = \\frac{{x^2 - {a * a}}}{{x - {a}}}$ 在点 $x = {a}$ 处有何性质？",
        stem_en=f"Classify the behavior of $f(x) = \\frac{{x^2 - {a * a}}}{{x - {a}}}$ at $x = {a}$:",
        correct_zh="第一类可去间断点",
        correct_en="Removable discontinuity",
        distractors_zh=["第一类跳跃间断点", "第二类无穷间断点", "该点连续且函数值为零"],
        distractors_en=[
            "Jump discontinuity",
            "Infinite discontinuity",
            "Continuous with value zero",
        ],
        explanation_zh=f"在 $x={a}$ 处函数无定义，但极限 $\\lim_{{x\\to {a}}} (x+{a}) = {2 * a}$ 存在且有限，故为可去间断点。",
        explanation_en=f"$f({a})$ is undefined while $\\lim_{{x\\to {a}}} f(x) = {2 * a}$ is finite, so it is removable.",
        misc_codes=(
            "uc_discontinuity_type_err",
            "uc_diff_vs_cont_converse",
            "uc_ivt_rolle_endpt_miss",
        ),
    )


def _uc_m2_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = a * a
        return kc_spec(
            stem_zh=rf"$x\mapsto x^2$ 在 $[-{a},{a})$ 上的最值怎样？",
            stem_en=rf"Which extrema does $x\mapsto x^2$ attain on $[-{a},{a})$?",
            correct_zh=rf"最大值 ${b}$ 与最小值 $0$",
            correct_en=rf"Maximum ${b}$ and minimum $0$",
            distractors_zh=["只有最小值 $0$", rf"只有最大值 ${b}$", "无界且无最值"],
            distractors_en=[
                "Only a minimum of $0$",
                rf"Only a maximum of ${b}$",
                "Unbounded with no extrema",
            ],
            misc_codes=(
                "uc_ivt_rolle_endpt_miss",
                "uc_fermat_boundary_non_diff",
                "uc_domain_comp_inv_miss",
            ),
            explanation_zh=rf"右端点未取，左端点 $-{a}$ 却同样给出最大值 ${b}$。零点在区间内。",
            explanation_en=rf"The omitted right endpoint is unnecessary since the included left endpoint gives ${b}$. Zero is attained in the interior.",
        )
    return kc_spec(
        stem_zh="关于初等函数连续性及闭区间上连续函数性质的说法，正确的是：",
        stem_en="Which property holds for elementary functions and continuous functions on closed intervals $[a, b]$?",
        correct_zh="一切初等函数在其定义区间内都是连续的，闭区间 $[a, b]$ 上连续函数必有界且能取到最大最小值",
        correct_en="Elementary functions are continuous on their domain intervals; continuous functions on $[a,b]$ are bounded and attain extrema",
        distractors_zh=[
            "开区间 $(a, b)$ 上的连续函数也保证能取到最大值和最小值",
            "一切分段函数在分段点处都属于第一类间断点",
            "函数在某点有定义且极限存在，但无需二者相等即连续",
        ],
        distractors_en=[
            "Continuous functions on open $(a, b)$ must attain both extrema",
            "Every join of a piecewise function is a first-kind discontinuity",
            "A finite limit and a defined value suffice even if unequal",
        ],
        explanation_zh="闭区间（$[a,b]$）与连续性是极值定理和有界性定理的充分前提，开区间 $(0,1)$ 上 $1/x$ 连续但无界。",
        explanation_en="Continuity on $[a,b]$ guarantees both extrema. On $(0,1)$ the continuous function $1/x$ is unbounded.",
        misc_codes=(
            "uc_discontinuity_type_err",
            "uc_ivt_rolle_endpt_miss",
            "chain_rule_missing_inner",
        ),
    )


def _uc_m2_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 5))
        return kc_spec(
            stem_zh=rf"在 $(0,{a})$ 上考察 $f(x)=x$。哪项成立？",
            stem_en=rf"Which claim holds for $f(x)=x$ on $(0,{a})$?",
            correct_zh="有界但无最大值或最小值",
            correct_en="Bounded with neither a maximum nor a minimum",
            distractors_zh=[rf"有界且取到最大值 ${a}$", "在左端无界", "取到最小值 $0$"],
            distractors_en=[
                rf"Bounded with maximum ${a}$",
                "Unbounded near the left endpoint",
                "Attains the minimum $0$",
            ],
            misc_codes=(
                "uc_ivt_rolle_endpt_miss",
                "uc_discontinuity_type_err",
                "uc_domain_comp_inv_miss",
            ),
            explanation_zh=rf"值域为 $(0,{a})$，上下确界有限且均不取到。",
            explanation_en=rf"The range is $(0,{a})$. Both bounds are finite and neither is attained.",
        )
    return kc_spec(
        stem_zh="$f(x)=1/x$ 在 $(0,1)$ 连续。哪项直接说明它在该区间无上界，因而无最大值？",
        stem_en="The function $f(x)=1/x$ is continuous on $(0,1)$. Which fact proves that it is unbounded above there and has no maximum?",
        correct_zh=r"$x\to0^+$ 时 $f(x)\to+\infty$",
        correct_en=r"$f(x)\to+\infty$ as $x\to0^+$",
        distractors_zh=[
            "区间为开区间，故函数必无界",
            "严格递减函数在任何区间都无界",
            "$x=1/2$ 是无穷间断点",
        ],
        distractors_en=[
            "Every function on an open interval is unbounded",
            "Strict decrease on any interval implies unboundedness",
            "There is an infinite discontinuity at $1/2$",
        ],
        misc_codes=(
            "uc_ivt_rolle_endpt_miss",
            "uc_domain_comp_inv_miss",
            "uc_discontinuity_type_err",
        ),
        explanation_zh="例如 $x=1/n$，整数 $n>1$ 可任意大，$f(1/n)=n$。仅凭区间开不能推出无界。",
        explanation_en="For integers $n>1$, the points $1/n$ lie in the interval and $f(1/n)=n$. An open interval alone does not imply unboundedness.",
    )


def _uc_m2_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        return kc_spec(
            stem_zh=rf"$f(x)=x^3-{a} x$ 在 $[-1,1]$ 内有几个零点？",
            stem_en=rf"How many zeros does $f(x)=x^3-{a} x$ have in $[-1,1]$?",
            correct_zh="$1$",
            correct_en="$1$",
            distractors_zh=["$3$", "$0$", "仅由端点异号即可知恰有两个"],
            distractors_en=["$3$", "$0$", "Opposite endpoint signs alone imply exactly two"],
            misc_codes=(
                "uc_ivt_rolle_endpt_miss",
                "uc_fermat_boundary_non_diff",
                "uc_ineq_mono_endpt_sign",
            ),
            explanation_zh=rf"$f(x)=x(x^2-{a})$ 且 $x^2\le1<{a}$。只有 $0$ 是区间内的根。端点异号只保证存在性。",
            explanation_en=rf"Factor as $x(x^2-{a})$. Since $x^2\le1<{a}$, only zero remains. The sign change guarantees existence alone.",
        )
    return kc_spec(
        stem_zh="对于函数 $f(x) = x^5 + x - 1$，闭区间 $[0, 1]$ 上零点存在性判断正确的是：",
        stem_en="Apply the Intermediate Value Theorem to $f(x) = x^5 + x - 1$ on $[0, 1]$:",
        correct_zh="$f(0)=-1 < 0$，$f(1)=1 > 0$ 且连续严格单调递增，在 $(0,1)$ 内有唯一零点",
        correct_en="$f(0)=-1 < 0$, $f(1)=1 > 0$, continuous and strictly increasing: unique zero in $(0,1)$",
        distractors_zh=[
            "因为存在 $x^5$ 高次项，无法判断 $(0,1)$ 内零点个数",
            "$f(0)f(1) > 0$，故在 $(0,1)$ 内没有实数零点",
            "在 $(0,1)$ 内至少存在两个不同的实数零点",
        ],
        distractors_en=[
            "High degree prevents determining root uniqueness",
            "$f(0)f(1) > 0$, so there are no roots in $(0,1)$",
            "There must be at least two distinct roots in $(0,1)$",
        ],
        explanation_zh="由 $f(0)f(1) = -1 < 0$ 与零点定理知至少有一零点；又 $f'(x) = 5x^4 + 1 > 0$ 严格递增，故唯一。",
        explanation_en="By IVT $f(0)=-1<0<1=f(1)$ guarantees a root, and $f'(x)=5x^4+1>0$ ensures uniqueness.",
        misc_codes=(
            "uc_ivt_rolle_endpt_miss",
            "uc_discontinuity_type_err",
            "chain_rule_missing_inner",
        ),
    )


def _uc_m3_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        return kc_spec(
            stem_zh=rf"若 $f(x)={a} x|x|$，关于 $f'(0)$ 哪项正确？",
            stem_en=rf"For $f(x)={a} x|x|$, which statement about $f'(0)$ is correct?",
            correct_zh="$f'(0)=0$",
            correct_en="$f'(0)=0$",
            distractors_zh=["左右导数不等", rf"$f'(0)={a}$", "函数不连续故不可导"],
            distractors_en=[
                "The one-sided derivatives differ",
                rf"$f'(0)={a}$",
                "Discontinuous and hence not differentiable",
            ],
            misc_codes=(
                "uc_diff_vs_cont_converse",
                "uc_deriv_def_h_scale_err",
                "uc_piecewise_abs_domain_err",
            ),
            explanation_zh=rf"差商为 ${a}|h|$，左右两侧均趋于零。",
            explanation_en=rf"The difference quotient ${a}|h|$ tends to zero from both sides.",
        )
    return kc_spec(
        stem_zh="考察函数 $f(x) = |x|$ 在 $x = 0$ 处的连续性与可导性，正确的结论是：",
        stem_en="Examine continuity and differentiability of $f(x) = |x|$ at $x = 0$:",
        correct_zh="在 $x = 0$ 处连续，但不可导",
        correct_en="Continuous at $x = 0$ but not differentiable",
        distractors_zh=[
            "在 $x = 0$ 处既不连续也不可导",
            "在 $x = 0$ 处可导，导数值为 $0$",
            "在 $x = 0$ 处左导数等于右导数均为 $1$",
        ],
        distractors_en=[
            "Neither continuous nor differentiable at $x = 0$",
            "Differentiable at $x = 0$ with $f'(0) = 0$",
            "Left and right derivatives both equal $1$",
        ],
        explanation_zh="可导必连续，但连续不一定可导。$|x|$ 在 $0$ 点连续，但左导数为 $-1$、右导数为 $+1$ 不相等，故不可导。",
        explanation_en="Continuity does not imply differentiability: $|x|$ has a corner at $0$ with one-sided derivatives $-1$ and $+1$.",
        misc_codes=(
            "uc_diff_vs_cont_converse",
            "uc_discontinuity_type_err",
            "chain_rule_missing_inner",
        ),
    )


def _uc_m3_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4, 5))
        b = 2 * a
        answers = (
            rf"${b} x\cos({a} x^2)$",
            rf"$\cos({a} x^2)$",
            rf"$-{b} x\sin({a} x^2)$",
            rf"${a} x\cos({a} x^2)$",
        )
        return kc_spec(
            stem_zh=rf"求 $y=\sin({a} x^2)$ 的导数。",
            stem_en=rf"Differentiate $y=\sin({a} x^2)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("chain_rule_missing_inner", "trig_function_swap", "coefficient_dropped"),
            explanation_zh=rf"先求外层正弦的导数，再乘以 $({a} x^2)'={b} x$。",
            explanation_en=rf"Differentiate the sine and multiply by the inner derivative ${b} x$.",
        )
    k = rng.choice([2, 3, 4, 5])
    return kc_spec(
        stem_zh=f"求复合三角函数 $f(x) = \\cos({k}x)$ 的导数 $f'(x)$：",
        stem_en=f"Differentiate $f(x) = \\cos({k}x)$:",
        correct_zh=f"$-{k}\\sin({k}x)$",
        correct_en=f"$-{k}\\sin({k}x)$",
        distractors_zh=[f"${k}\\sin({k}x)$", f"$-\\sin({k}x)$", f"$-{k}\\cos({k}x)$"],
        distractors_en=[f"${k}\\sin({k}x)$", f"$-\\sin({k}x)$", f"$-{k}\\cos({k}x)$"],
        explanation_zh=f"$(\\cos u)' = -\\sin u$ 再乘内层导数 $({k}x)' = {k}$，得 $-{k}\\sin({k}x)$。",
        explanation_en=f"Chain rule gives $-\\sin({k}x)\\cdot {k} = -{k}\\sin({k}x)$.",
        misc_codes=(
            "trig_function_swap",
            "uc_quotient_rule_sign_denom",
            "chain_rule_missing_inner",
        ),
    )


def _uc_m3_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((3, 5, 7))
        answers = (rf"$-{a}/2$", rf"${a}/2$", rf"$-{a}$", rf"$-2/{a}$")
        return kc_spec(
            stem_zh=rf"在点 $(1,{a})$ 处由 $xy+y={a}\cdot2$ 确定 $y=y(x)$，求 $y'$。",
            stem_en=rf"Find $y'$ on $xy+y=2\cdot {a}$ at $(1,{a})$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_implicit_sys_jacobian_sign",
                "uc_implicit_y_prime_miss",
                "uc_inv_func_deriv_var_swap",
            ),
            explanation_zh=rf"求导得 $y+(x+1)y'=0$，该点 $x+1=2$，故 $y'=-{a}/2$。",
            explanation_en=rf"Differentiate to get $y+(x+1)y'=0$. Here $x+1=2$, giving $y'=-{a}/2$.",
        )
    x0, y0, r = rng.choice([(3, 4, 5), (4, 3, 5), (1, 2, 0)])
    r_sq = x0 * x0 + y0 * y0
    slope = Fraction(-x0, y0)
    return kc_spec(
        stem_zh=f"由隐函数方程 $x^2 + y^2 = {r_sq}$ 确定 $y=y(x)$，则在点 $({x0}, {y0})$ 处的导数 $\\frac{{dy}}{{dx}}$ 为：",
        stem_en=f"For $x^2 + y^2 = {r_sq}$, use implicit differentiation to find $\\frac{{dy}}{{dx}}$ at $({x0}, {y0})$:",
        correct_zh=f"${fmt_frac(slope)}$",
        correct_en=f"${fmt_frac(slope)}$",
        distractors_zh=[
            f"${fmt_frac(-slope)}$",
            f"${fmt_frac(Fraction(-y0, x0))}$",
            f"${fmt_frac(Fraction(-x0, 2 * y0 * y0))}$",
        ],
        distractors_en=[
            f"${fmt_frac(-slope)}$",
            f"${fmt_frac(Fraction(-y0, x0))}$",
            f"${fmt_frac(Fraction(-x0, 2 * y0 * y0))}$",
        ],
        explanation_zh=f"两边对 $x$ 求导得 $2x + 2y\\frac{{dy}}{{dx}} = 0 \\implies \\frac{{dy}}{{dx}} = -\\frac{{x}}{{y}} = {fmt_frac(slope)}$。",
        explanation_en=f"Differentiating gives $2x + 2y\\,y'=0 \\implies y' = -x/y = {fmt_frac(slope)}$.",
        misc_codes=("uc_implicit_y_prime_miss", "chain_rule_missing_inner", "trig_function_swap"),
    )


def _uc_m3_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4, 5))
        b = 2 * a
        c = 4 * a
        answers = (rf"$3/{c}$", "$3/2$", rf"$6\cdot {a}$", rf"$3/{b}$")
        return kc_spec(
            stem_zh=rf"设 $x=t^2,\ y=t^3$。求 $t={a}$ 时的二阶导数 $d^2y/dx^2$。",
            stem_en=rf"Given $x=t^2,\ y=t^3$, find $d^2y/dx^2$ at $t={a}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_param_d2y_dx2_omit_dt",
                "chain_rule_missing_inner",
                "coefficient_dropped",
            ),
            explanation_zh="一阶导数是 $3t/2$。再对 $t$ 求导并除以 $2t$ 得 $3/(4t)$。",
            explanation_en="First $dy/dx=3t/2$. Differentiate with respect to $t$ and divide by $2t$ to get $3/(4t)$.",
        )
    a = rng.choice([2, 3])
    b = rng.choice([2, 4])
    t0 = b
    slope = Fraction(3 * a * t0, 2)
    return kc_spec(
        stem_zh=f"参数方程 $\\begin{{cases}} x = t^2 \\\\ y = {a}t^3 \\end{{cases}}$ 在参数 $t = {t0}$ 处的一阶导数 $\\frac{{dy}}{{dx}}$ 等于：",
        stem_en=f"For parametric curve $x = t^2,\\; y = {a}t^3$, find $\\frac{{dy}}{{dx}}$ at $t = {t0}$:",
        correct_zh=f"${fmt_frac(slope)}$",
        correct_en=f"${fmt_frac(slope)}$",
        distractors_zh=[
            f"${3 * a * t0 * t0}$",
            f"${fmt_frac(Fraction(2, 3 * a * t0))}$",
            f"${fmt_frac(Fraction(3 * a, 2))}$",
        ],
        distractors_en=[
            f"${3 * a * t0 * t0}$",
            f"${fmt_frac(Fraction(2, 3 * a * t0))}$",
            f"${fmt_frac(Fraction(3 * a, 2))}$",
        ],
        explanation_zh=f"$\\frac{{dy}}{{dx}} = \\frac{{dy/dt}}{{dx/dt}} = \\frac{{{3 * a}t^2}}{{2t}} = \\frac{{{3 * a}}}{{2}}t$，代入 $t={t0}$ 得 ${fmt_frac(slope)}$。",
        explanation_en=f"$\\frac{{dy}}{{dx}} = \\frac{{dy/dt}}{{dx/dt}} = \\frac{{{3 * a}t^2}}{{2t}} = {fmt_frac(slope)}$ at $t={t0}$.",
        misc_codes=(
            "uc_param_d2y_dx2_omit_dt",
            "uc_implicit_y_prime_miss",
            "chain_rule_missing_inner",
        ),
    )


def _uc_m3_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = 2 * a
        answers = (rf"$1.0{b}$", rf"$1.0{a}$", rf"$1-0.0{b}$", rf"$0.0{b}$")
        return kc_spec(
            stem_zh=rf"用 $f(x)=x^2$ 在 $x=1$ 的一阶近似估算 $(1+0.0{a})^2$。",
            stem_en=rf"Estimate $(1+0.0{a})^2$ by linearizing $x^2$ at $1$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_deriv_def_h_scale_err",
                "uc_diff_invariance_misuse",
                "coefficient_dropped",
            ),
            explanation_zh=rf"线性部分是 $1+2(x-1)$，取增量 $0.0{a}$ 得 $1.0{b}$。",
            explanation_en=rf"Use $1+2(x-1)$ with increment $0.0{a}$ to obtain $1.0{b}$.",
        )
    dx = rng.choice([0.04, 0.08, 0.12])
    approx = round(2.0 + dx / 4.0, 3)
    return kc_spec(
        stem_zh=f"取 $x_0=4$，利用一阶线性近似公式 $f(x_0+\\Delta x) \\approx f(x_0) + f'(x_0)\\Delta x$ 估算 $\\sqrt{{{4 + dx:g}}}$ 的近似值为：",
        stem_en=f"Use linear differential approximation at $x_0=4$ to estimate $\\sqrt{{{4 + dx:g}}}$:",
        correct_zh=f"${approx:g}$",
        correct_en=f"${approx:g}$",
        distractors_zh=[
            f"${round(2.0 + dx / 2.0, 3):g}$",
            f"${round(2.0 + dx, 3):g}$",
            f"${round(2.0 + dx / 8.0, 4):g}$",
        ],
        distractors_en=[
            f"${round(2.0 + dx / 2.0, 3):g}$",
            f"${round(2.0 + dx, 3):g}$",
            f"${round(2.0 + dx / 8.0, 4):g}$",
        ],
        explanation_zh=f"取 $f(x)=\\sqrt{{x}}, x_0=4, \\Delta x={dx:g}$，则 $f'(4) = \\frac{{1}}{{2\\sqrt{{4}}}} = \\frac{{1}}{{4}}$，故 $\\sqrt{{{4 + dx:g}}} \\approx 2 + \\frac{{1}}{{4}}({dx:g}) = {approx:g}$。",
        explanation_en=f"With $f(x)=\\sqrt{{x}}$ at $x_0=4$, $f'(4)=1/4$, so $2 + (1/4)({dx:g}) = {approx:g}$.",
        misc_codes=("coefficient_dropped", "chain_rule_missing_inner", "trig_function_swap"),
    )


def _uc_m4_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 5))
        answers = (
            rf"$e^{{-{a} x}}f(x)$",
            rf"$e^{{{a} x}}f(x)$",
            "$xf(x)$",
            rf"$e^{{-{a} x}}+f(x)$",
        )
        return kc_spec(
            stem_zh=rf"设 $f$ 在 $[0,1]$ 连续、在 $(0,1)$ 可导，且 $f(1)=e^{{{a}}}f(0)$。欲用罗尔定理证明存在内点满足 $f'={a} f$，可统一选哪个辅助函数？",
            stem_en=rf"Let $f$ be continuous on $[0,1]$, differentiable on $(0,1)$, with $f(1)=e^{{{a}}}f(0)$. Which auxiliary function gives $f'={a} f$ somewhere inside by Rolle's theorem for every such $f$?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_ivt_rolle_endpt_miss",
                "uc_implicit_y_prime_miss",
                "chain_rule_missing_inner",
            ),
            explanation_zh=rf"乘以 $e^{{-{a} x}}$ 后端值相等，导数为 $e^{{-{a} x}}(f'-{a} f)$。指数因子不为零。",
            explanation_en=rf"Multiplying by $e^{{-{a} x}}$ gives equal endpoint values. Its derivative is $e^{{-{a} x}}(f'-{a} f)$ and the exponential factor never vanishes.",
        )
    return kc_spec(
        stem_zh="设 $a<b$，$f$ 在 $[a,b]$ 上连续、在 $(a,b)$ 内可导。要利用罗尔定理证明方程 $f'(x) + f(x) = 0$ 在 $(a, b)$ 内至少有一个实根（已知 $e^a f(a) = e^b f(b)$），应构造的辅助函数 $F(x)$ 是：",
        stem_en="Let $a<b$ and let $f$ be continuous on $[a,b]$ and differentiable on $(a,b)$. To prove $f'(x) + f(x) = 0$ has a root in $(a,b)$ via Rolle's theorem (given $e^a f(a)=e^b f(b)$), which auxiliary function works in general?",
        correct_zh="$F(x) = e^x f(x)$",
        correct_en="$F(x) = e^x f(x)$",
        distractors_zh=["$F(x) = e^{-x} f(x)$", "$F(x) = x f(x)$", "$F(x) = e^x + f(x)$"],
        distractors_en=["$F(x) = e^{-x} f(x)$", "$F(x) = x f(x)$", "$F(x) = e^x + f(x)$"],
        explanation_zh="求导检验：$F'(x) = e^x(f'(x) + f(x))$，且 $F(a) = F(b)$ 满足罗尔定理条件。",
        explanation_en="$F'(x) = e^x(f'(x)+f(x))$ and $F(a)=F(b)$ satisfies Rolle's theorem.",
        misc_codes=("uc_ivt_rolle_endpt_miss", "uc_diff_vs_cont_converse", "uc_lhopital_not_indet"),
    )


def _uc_m4_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 5))
        b = a + 2
        c = a + 1
        answers = (
            rf"$\sqrt{{{a}\cdot {b}}}$",
            rf"${c}$",
            rf"$-\sqrt{{{a}\cdot {b}}}$",
            rf"${a}\cdot {b}$",
        )
        return kc_spec(
            stem_zh=rf"对 $f(x)=1/x$ 在 $[{a},{b}]$ 应用拉格朗日中值定理，求中值点。",
            stem_en=rf"Find the mean value point for $f(x)=1/x$ on $[{a},{b}]$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_ivt_rolle_endpt_miss",
                "uc_deriv_def_h_scale_err",
                "coefficient_dropped",
            ),
            explanation_zh=rf"割线斜率为 $-1/({a}\cdot {b})$。令 $-1/\xi^2$ 等于该斜率，选区间内正根。",
            explanation_en=rf"The secant slope is $-1/({a}\cdot {b})$. Set $-1/\xi^2$ equal to this slope and take the positive root inside the interval.",
        )
    return kc_spec(
        stem_zh="函数 $f(x) = x^3$ 在闭区间 $[0, 2]$ 上满足拉格朗日中值定理，其中值点 $\\xi \\in (0, 2)$ 的精确值为：",
        stem_en="Apply the Mean Value Theorem to $f(x) = x^3$ on $[0, 2]$. Find the exact value $\\xi \\in (0, 2)$:",
        correct_zh="$2/\\sqrt{3}$",
        correct_en="$2/\\sqrt{3}$",
        distractors_zh=["$1$", "$\\sqrt{2}$", "$4/3$"],
        distractors_en=["$1$", "$\\sqrt{2}$", "$4/3$"],
        explanation_zh="由 $f'(\\xi) = \\frac{f(2)-f(0)}{2-0} = \\frac{8}{2} = 4$，即 $3\\xi^2 = 4 \\implies \\xi = \\frac{2}{\\sqrt{3}}$（取正根落入 $(0,2)$）。",
        explanation_en="Solve $3\\xi^2 = (8-0)/2 = 4$ for $\\xi \\in (0,2)$, yielding $\\xi = 2/\\sqrt{3}$.",
        misc_codes=(
            "uc_ivt_rolle_endpt_miss",
            "uc_lhopital_not_indet",
            "uc_taylor_remainder_order",
        ),
    )


def _uc_m4_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((3, 4, 5))
        b = a * a
        answers = (rf"$-{b}/2$", rf"$-{a}/2$", f"${fmt_frac(Fraction(-1, 2))}$", rf"${b}/2$")
        return kc_spec(
            stem_zh=rf"用洛必达法则计算 $\lim_{{x\to0}}\frac{{\cos({a} x)-1}}{{x^2}}$。",
            stem_en=rf"Use L'Hôpital's rule to evaluate $\lim_{{x\to0}}\frac{{\cos({a} x)-1}}{{x^2}}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("coefficient_dropped", "uc_equiv_inf_in_sum", "uc_lhopital_not_indet"),
            explanation_zh=rf"两次均为 $0/0$ 型，去心邻域上对应分母导数不为零。二次求导之比为 $-{b}\cos({a} x)/2$。",
            explanation_en=rf"Both ratios initially have form $0/0$, with nonzero denominator derivatives off zero. The second derivatives give $-{b}\cos({a} x)/2$.",
        )
    a = rng.choice([2, 3, 4])
    return kc_spec(
        stem_zh=f"利用洛必达法则求未定式极限 $\\lim_{{x\\to 0}} \\frac{{e^{{{a}x}} - 1 - {a}x}}{{x^2}}$ 的值是：",
        stem_en=f"Evaluate $\\lim_{{x\\to 0}} \\frac{{e^{{{a}x}} - 1 - {a}x}}{{x^2}}$ using L'Hopital's rule:",
        correct_zh=f"${fmt_frac(Fraction(a * a, 2))}$",
        correct_en=f"${fmt_frac(Fraction(a * a, 2))}$",
        distractors_zh=[f"${a * a}$", f"${fmt_frac(Fraction(a, 2))}$", "发散至正无穷"],
        distractors_en=[
            f"${a * a}$",
            f"${fmt_frac(Fraction(a, 2))}$",
            "Diverges to positive infinity",
        ],
        explanation_zh=f"满足 $0/0$ 型：求导一次得 $\\lim_{{x\\to 0}} \\frac{{{a}e^{{{a}x}} - {a}}}{{2x}}$（仍为 $0/0$），再求导得 $\\lim_{{x\\to 0}} \\frac{{{a * a}e^{{{a}x}}}}{{2}} = {fmt_frac(Fraction(a * a, 2))}$。",
        explanation_en=f"Two applications of L'Hopital on $0/0$ give $\\lim_{{x\\to 0}} \\frac{{{a * a}e^{{{a}x}}}}{{2}} = {fmt_frac(Fraction(a * a, 2))}$.",
        misc_codes=("uc_lhopital_not_indet", "uc_equiv_inf_in_sum", "uc_taylor_remainder_order"),
    )


def _uc_m4_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        answers = (rf"$-{a}^3/6$", rf"${a}^3/6$", rf"$-{a}/6$", rf"$-{a}^3$")
        return kc_spec(
            stem_zh=rf"求 $\sin({a} x)$ 在零点三阶麦克劳林多项式中 $x^3$ 的系数。",
            stem_en=rf"Find the coefficient of $x^3$ in the third-order Maclaurin polynomial for $\sin({a} x)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("sign_inversion", "chain_rule_missing_inner", "coefficient_dropped"),
            explanation_zh=rf"三次求导各带出一个 ${a}$。零点的三阶导数为 $-{a}^3$，求三次项系数还需除以 $3!$。",
            explanation_en=rf"Each differentiation contributes a factor of ${a}$. Divide the third derivative at zero, $-{a}^3$, by $3!$ for the cubic coefficient.",
        )
    return kc_spec(
        stem_zh="函数 $\\cos x$ 在 $x = 0$ 处的 $2$ 阶麦克劳林展开式（带佩亚诺余项）为：",
        stem_en="Write the 2nd-order Maclaurin expansion of $\\cos x$ with Peano remainder:",
        correct_zh="$1 - \\frac{x^2}{2} + o(x^2)$",
        correct_en="$1 - \\frac{x^2}{2} + o(x^2)$",
        distractors_zh=[
            "$1 + \\frac{x^2}{2} + o(x^2)$",
            "$x - \\frac{x^3}{6} + o(x^3)$",
            "$1 - x^2 + o(x^2)$",
        ],
        distractors_en=[
            "$1 + \\frac{x^2}{2} + o(x^2)$",
            "$x - \\frac{x^3}{6} + o(x^3)$",
            "$1 - x^2 + o(x^2)$",
        ],
        explanation_zh="$\\cos(0)=1, \\cos'(0)=0, \\cos''(0)=-1$，故二阶展开为 $1 - \\frac{x^2}{2!} + o(x^2)$。",
        explanation_en="$\\cos(0)=1, \\cos'(0)=0, \\cos''(0)=-1$ give $1 - x^2/2 + o(x^2)$.",
        misc_codes=("uc_taylor_remainder_order", "uc_equiv_inf_in_sum", "uc_lhopital_not_indet"),
    )


def _uc_m4_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        return kc_spec(
            stem_zh=rf"曲线 $y=(x-{a})^4$ 在 $({a},0)$ 处有何性质？",
            stem_en=rf"How should $({a},0)$ on $y=(x-{a})^4$ be classified?",
            correct_zh="严格极小点，非拐点",
            correct_en="Strict minimum and no inflection",
            distractors_zh=["水平切线拐点", "严格极大点", "不可导的尖点"],
            distractors_en=[
                "Inflection point with a horizontal tangent",
                "Strict maximum",
                "Nondifferentiable cusp",
            ],
            misc_codes=(
                "uc_inflection_f2_zero_only",
                "uc_fermat_boundary_non_diff",
                "uc_piecewise_abs_domain_err",
            ),
            explanation_zh=rf"四次幂非负且只在该点为零。二阶导数 $12(x-{a})^2$ 在两侧均为正。",
            explanation_en=rf"The fourth power is positive away from the zero. On either side $12(x-{a})^2$ is positive.",
        )
    a = rng.choice([1, 2, 3])
    return kc_spec(
        stem_zh=f"求曲线 $f(x) = (x - {a})^3$ 的拐点坐标为：",
        stem_en=f"Find the inflection point of $f(x) = (x - {a})^3$:",
        correct_zh=f"$({a}, 0)$",
        correct_en=f"$({a}, 0)$",
        distractors_zh=[f"$(0, {-(a**3)})$", f"$({-a}, 0)$", "不存在拐点"],
        distractors_en=[f"$(0, {-(a**3)})$", f"$({-a}, 0)$", "No inflection point"],
        explanation_zh=f"$f''(x) = 6(x - {a})$，在 $x={a}$ 两侧二阶导数由负变正（凹凸性发生改变），故 $({a}, 0)$ 为拐点。",
        explanation_en=f"$f''(x) = 6(x - {a})$ changes sign at $x = {a}$, so $({a}, 0)$ is an inflection point.",
        misc_codes=(
            "uc_lhopital_not_indet",
            "uc_diff_vs_cont_converse",
            "uc_taylor_remainder_order",
        ),
    )


def _uc_m5_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = a + 1
        answers = (
            rf"$-x^{{-{a}}}/{a}+C$",
            rf"$-x^{{-{a}}}/{a}$",
            rf"$x^{{-{a}}}/{a}+C$",
            r"$\ln x+C$",
        )
        return kc_spec(
            stem_zh=rf"在 $x>0$ 上求 $\int x^{{-{b}}}\,dx$ 的完整原函数族。",
            stem_en=rf"Find the full family of antiderivatives of $x^{{-{b}}}$ on $x>0$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_indef_const_c_missing",
                "coefficient_dropped",
                "uc_integral_table_arctan_ln",
            ),
            explanation_zh=rf"$(-x^{{-{a}}}/{a})'=x^{{-{b}}}$，在该区间上还可加任意常数。",
            explanation_en=rf"Differentiate $-x^{{-{a}}}/{a}$ to obtain $x^{{-{b}}}$ and allow an arbitrary additive constant.",
        )
    p = rng.choice([2, 3, 4])
    return kc_spec(
        stem_zh=f"求不定积分 $\\int x^{{{p}}}\\,dx$ 的完整规范表达式为：",
        stem_en=f"Evaluate the indefinite integral $\\int x^{{{p}}}\\,dx$:",
        correct_zh=f"$\\frac{{x^{{{p + 1}}}}}{{{p + 1}}} + C$",
        correct_en=f"$\\frac{{x^{{{p + 1}}}}}{{{p + 1}}} + C$",
        distractors_zh=[
            f"$\\frac{{x^{{{p + 1}}}}}{{{p + 1}}}$",
            f"${p}x^{{{p - 1}}} + C$",
            f"$x^{{{p + 1}}} + C$",
        ],
        distractors_en=[
            f"$\\frac{{x^{{{p + 1}}}}}{{{p + 1}}}$",
            f"${p}x^{{{p - 1}}} + C$",
            f"$x^{{{p + 1}}} + C$",
        ],
        explanation_zh=f"不定积分表示全体原函数族，幂函数积分升幂除以新指数并必带任意常数 $+C$，即 $\\frac{{x^{{{p + 1}}}}}{{{p + 1}}} + C$。",
        explanation_en=f"Indefinite integrals represent the full family of antiderivatives, so include $+C$: $\\frac{{x^{{{p + 1}}}}}{{{p + 1}}} + C$.",
        misc_codes=("uc_indef_const_c_missing", "coefficient_dropped", "uc_ibp_sign_or_uv_swap"),
    )


def _uc_m5_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        answers = (
            rf"$\sin({a} x)/{a}+C$",
            rf"$\sin({a} x)+C$",
            rf"${a}\sin({a} x)+C$",
            rf"$\sin({a} x)/{a}$",
        )
        return kc_spec(
            stem_zh=rf"求 $\int\cos({a} x)\,dx$ 的完整原函数族。",
            stem_en=rf"Give the full antiderivative family for $\cos({a} x)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "coefficient_dropped",
                "chain_rule_missing_inner",
                "uc_indef_const_c_missing",
            ),
            explanation_zh=rf"$(\sin({a} x))'={a}\cos({a} x)$，所以积分须除以 ${a}$ 再加常数。",
            explanation_en=rf"Since $(\sin({a} x))'={a}\cos({a} x)$, divide by ${a}$ and add a constant.",
        )
    k = rng.choice([2, 3, 5])
    return kc_spec(
        stem_zh=f"利用凑微分（第一类换元法）计算 $\\int e^{{{k}x}}\\,dx$ 的结果是：",
        stem_en=f"Evaluate $\\int e^{{{k}x}}\\,dx$ using $u$-substitution:",
        correct_zh=f"$\\frac{{1}}{{{k}}}e^{{{k}x}} + C$",
        correct_en=f"$\\frac{{1}}{{{k}}}e^{{{k}x}} + C$",
        distractors_zh=[
            f"$e^{{{k}x}} + C$",
            f"${k}e^{{{k}x}} + C$",
            f"$\\frac{{1}}{{{k}}}e^{{{k}x}}$",
        ],
        distractors_en=[
            f"$e^{{{k}x}} + C$",
            f"${k}e^{{{k}x}} + C$",
            f"$\\frac{{1}}{{{k}}}e^{{{k}x}}$",
        ],
        explanation_zh=f"凑微分 $dx = \\frac{{1}}{{{k}}}d({k}x)$，故积分得 $\\frac{{1}}{{{k}}}e^{{{k}x}} + C$（求导可逆向验算）。",
        explanation_en=f"Substituting $u={k}x$ gives $dx = du/{k}$, so the integral is $\\frac{{1}}{{{k}}}e^{{{k}x}} + C$.",
        misc_codes=("coefficient_dropped", "uc_indef_const_c_missing", "uc_ibp_sign_or_uv_swap"),
    )


def _uc_m5_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 5))
        b = a * a
        answers = (
            rf"$-\sqrt{{{b}-x^2}}+C$",
            rf"$\sqrt{{{b}-x^2}}+C$",
            rf"$-2\sqrt{{{b}-x^2}}+C$",
            rf"$\arcsin(x/{a})+C$",
        )
        return kc_spec(
            stem_zh=rf"在 $|x|<{a}$ 上求 $\int x/\sqrt{{{b}-x^2}}\,dx$。",
            stem_en=rf"Find $\int x/\sqrt{{{b}-x^2}}\,dx$ on $|x|<{a}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("uc_subst_sqrt_quad_sign", "coefficient_dropped", "uc_trig_subst_back_var"),
            explanation_zh=rf"令 $u={b}-x^2>0$，则 $du=-2x\,dx$，积分为 $-\sqrt u+C$，再回代。",
            explanation_en=rf"Substitute $u={b}-x^2>0$ with $du=-2x\,dx$ to obtain $-\sqrt u+C$, then substitute back.",
        )
    a = rng.choice([2, 3, 4])
    return kc_spec(
        stem_zh=f"利用三角代换 $x = {a}\\sin t$（$|t|<\\pi/2$）计算不定积分 $\\int \\frac{{1}}{{\\sqrt{{{a * a} - x^2}}}}\\,dx$ 的结果是：",
        stem_en=f"Evaluate $\\int \\frac{{1}}{{\\sqrt{{{a * a} - x^2}}}}\\,dx$:",
        correct_zh=f"$\\arcsin\\frac{{x}}{{{a}}} + C$",
        correct_en=f"$\\arcsin\\left(\\frac{{x}}{{{a}}}\\right) + C$",
        distractors_zh=[
            f"$\\frac{{1}}{{{a}}}\\arcsin\\frac{{x}}{{{a}}} + C$",
            f"$\\ln|x + \\sqrt{{{a * a}-x^2}}| + C$",
            f"$\\arctan\\frac{{x}}{{{a}}} + C$",
        ],
        distractors_en=[
            f"$\\frac{{1}}{{{a}}}\\arcsin\\left(\\frac{{x}}{{{a}}}\\right) + C$",
            f"$\\ln|x + \\sqrt{{{a * a}-x^2}}| + C$",
            f"$\\arctan\\left(\\frac{{x}}{{{a}}}\\right) + C$",
        ],
        explanation_zh=f"令 $x={a}\\sin t, dx={a}\\cos t\\,dt$，分母为 ${a}\\cos t$ 约去，积分为 $\\int dt = t + C = \\arcsin\\frac{{x}}{{{a}}} + C$（注意前面没有 $\\frac{{1}}{{{a}}}$！）。",
        explanation_en=f"Substituting $x={a}\\sin t$ cancels ${a}\\cos t$, leaving $\\arcsin(x/{a}) + C$ (no $1/{a}$ factor).",
        misc_codes=("uc_trig_subst_back_var", "uc_indef_const_c_missing", "coefficient_dropped"),
    )


def _uc_m5_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((6, 7, 8))
        b = a * a
        answers = (
            rf"$({a} x-1)e^{{{a} x}}/{b}+C$",
            rf"$({a} x+1)e^{{{a} x}}/{b}+C$",
            rf"$(x-1)e^{{{a} x}}+C$",
            rf"$({a} x-1)e^{{{a} x}}/{b}$",
        )
        return kc_spec(
            stem_zh=rf"求 $\int xe^{{{a} x}}\,dx$ 的完整原函数族。",
            stem_en=rf"Find the full family generated by $\int xe^{{{a} x}}\,dx$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_ibp_sign_or_uv_swap",
                "coefficient_dropped",
                "uc_indef_const_c_missing",
            ),
            explanation_zh=rf"分部积分取 $u=x$，$v=e^{{{a} x}}/{a}$。从 $uv$ 中减去 $e^{{{a} x}}/{b}$ 再加常数。",
            explanation_en=rf"Integrate by parts with $u=x$, $v=e^{{{a} x}}/{a}$. Subtract $e^{{{a} x}}/{b}$ from $uv$ and add a constant.",
        )
    return kc_spec(
        stem_zh="利用分部积分法计算 $\\int x e^x\\,dx$，其正确结果为：",
        stem_en="Use integration by parts to evaluate $\\int x e^x\\,dx$:",
        correct_zh="$(x - 1)e^x + C$",
        correct_en="$(x - 1)e^x + C$",
        distractors_zh=["$(x + 1)e^x + C$", "$x e^x + C$", "$\\frac{1}{2}x^2 e^x + C$"],
        distractors_en=["$(x + 1)e^x + C$", "$x e^x + C$", "$\\frac{1}{2}x^2 e^x + C$"],
        explanation_zh="取 $u=x, dv=e^x dx$，由 $\\int u\\,dv = uv - \\int v\\,du$ 得 $xe^x - \\int e^x dx = (x-1)e^x + C$。",
        explanation_en="With $u=x, dv=e^x dx$, $\\int x e^x dx = x e^x - \\int e^x dx = (x-1)e^x + C$.",
        misc_codes=("uc_ibp_sign_or_uv_swap", "uc_indef_const_c_missing", "coefficient_dropped"),
    )


def _uc_m5_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        answers = (
            rf"$\ln(x/(x+{a}))+C$",
            rf"$\ln((x+{a})/x)+C$",
            rf"$\ln(x(x+{a}))+C$",
            rf"$\ln(x-{a})+C$",
        )
        return kc_spec(
            stem_zh=rf"在 $x>0$ 上求 $\int\frac{{{a}}}{{x(x+{a})}}\,dx$。",
            stem_en=rf"Evaluate $\int\frac{{{a}}}{{x(x+{a})}}\,dx$ for $x>0$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_partial_frac_deg_err",
                "uc_integral_table_arctan_ln",
                "uc_antideriv_abs_ln_miss",
            ),
            explanation_zh=rf"被积式等于 $1/x-1/(x+{a})$，因两个分母均为正，可合并为对数之差。",
            explanation_en=rf"The integrand is $1/x-1/(x+{a})$. Both denominators are positive, giving a difference of logarithms.",
        )
    a = rng.choice([1, 2, 3])
    return kc_spec(
        stem_zh=f"在不含分母零点的任一区间上，用部分分式法计算 $\\int \\frac{{{2 * a}}}{{x^2 - {a * a}}}\\,dx$ 的结果是：",
        stem_en=f"On any interval avoiding the poles, use partial fractions to evaluate $\\int \\frac{{{2 * a}}}{{x^2 - {a * a}}}\\,dx$:",
        correct_zh=f"$\\ln\\left|\\frac{{x - {a}}}{{x + {a}}}\\right| + C$",
        correct_en=f"$\\ln\\left|\\frac{{x - {a}}}{{x + {a}}}\\right| + C$",
        distractors_zh=[
            f"$\\ln\\left|\\frac{{x + {a}}}{{x - {a}}}\\right| + C$",
            f"$\\arctan\\frac{{x}}{{{a}}} + C$",
            f"$\\frac{{1}}{{{a}}}\\ln|x^2 - {a * a}| + C$",
        ],
        distractors_en=[
            f"$\\ln\\left|\\frac{{x + {a}}}{{x - {a}}}\\right| + C$",
            f"$\\arctan\\left(\\frac{{x}}{{{a}}}\\right) + C$",
            f"$\\frac{{1}}{{{a}}}\\ln|x^2 - {a * a}| + C$",
        ],
        explanation_zh=f"裂项得 $\\frac{{{2 * a}}}{{(x-{a})(x+{a})}} = \\frac{{1}}{{x-{a}}} - \\frac{{1}}{{x+{a}}}$，积分即 $\\ln\\left|\\frac{{x-{a}}}{{x+{a}}}\\right| + C$。",
        explanation_en=f"Partial fractions $\\frac{{1}}{{x-{a}}} - \\frac{{1}}{{x+{a}}}$ integrate to $\\ln|(x-{a})/(x+{a})| + C$.",
        misc_codes=("uc_partial_frac_deg_err", "uc_indef_const_c_missing", "coefficient_dropped"),
    )


def _uc_m6_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3))
        b = a * a
        answers = (rf"$e^{{{b}}}-e$", rf"$e^{{{a}}}-e$", rf"$2(e^{{{b}}}-e)$", rf"$e-e^{{{b}}}$")
        return kc_spec(
            stem_zh=rf"换元计算 $\int_1^{{{a}}}2x e^{{x^2}}\,dx$。",
            stem_en=rf"Use substitution to find $\int_1^{{{a}}}2x e^{{x^2}}\,dx$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "integral_bounds_not_updated",
                "coefficient_dropped",
                "uc_defint_subst_non_mono",
            ),
            explanation_zh=rf"令 $u=x^2$，新上下限为 ${b}$ 和 $1$，积分为 $[e^u]_1^{{{b}}}$。",
            explanation_en=rf"With $u=x^2$ the new interval is $[1,{b}]$. Evaluate $[e^u]_1^{{{b}}}$.",
        )
    p = rng.choice([2, 3])
    return kc_spec(
        stem_zh=f"计算定积分 $\\int_0^1 {p}x^{{{p - 1}}} e^{{x^{p}}}\\,dx$（换元时注意同步改上下限）的精确值为：",
        stem_en=f"Evaluate the definite integral $\\int_0^1 {p}x^{{{p - 1}}} e^{{x^{p}}}\\,dx$:",
        correct_zh="$e - 1$",
        correct_en="$e - 1$",
        distractors_zh=["$e$", "$e + 1$", f"${p}(e - 1)$"],
        distractors_en=["$e$", "$e + 1$", f"${p}(e - 1)$"],
        explanation_zh=f"令 $u = x^{{{p}}}$，$du = {p}x^{{{p - 1}}}dx$，当 $x\\in[0,1]$ 时 $u\\in[0,1]$，故原式 $= \\int_0^1 e^u du = e - 1$。",
        explanation_en=f"Let $u=x^{{{p}}}$ ($u\\in[0,1]$): $\\int_0^1 e^u du = e - 1$.",
        misc_codes=(
            "integral_bounds_not_updated",
            "coefficient_dropped",
            "uc_improper_sing_missed",
        ),
    )


def _uc_m6_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3))
        answers = (
            rf"$-2\cdot {a} x e^{{-{a} x^2}}$",
            rf"$2\cdot {a} x e^{{-{a} x^2}}$",
            rf"$-{a} x e^{{-{a} x^2}}$",
            rf"$-e^{{-{a} x^2}}$",
        )
        return kc_spec(
            stem_zh=rf"求 $\frac{{d}}{{dx}}\int_{{{a} x^2}}^1 e^{{-t}}\,dt$。",
            stem_en=rf"Find $\frac{{d}}{{dx}}\int_{{{a} x^2}}^1 e^{{-t}}\,dt$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_var_upper_int_chain",
                "coefficient_dropped",
                "chain_rule_missing_inner",
            ),
            explanation_zh=rf"变下限贡献负号，且 $({a} x^2)'=2\cdot {a} x$，再乘以该下限处的被积函数。",
            explanation_en=rf"The lower limit contributes a minus sign. Multiply the integrand there by $-2\cdot {a} x$.",
        )
    k = rng.choice([2, 3])
    return kc_spec(
        stem_zh=f"设变上限积分函数 $F(x) = \\int_0^{{{k}x}} \\cos(t^2)\\,dt$，则其导数 $F'(x)$ 为：",
        stem_en=f"Differentiate $F(x) = \\int_0^{{{k}x}} \\cos(t^2)\\,dt$:",
        correct_zh=f"${k}\\cos({k * k}x^2)$",
        correct_en=f"${k}\\cos({k * k}x^2)$",
        distractors_zh=[f"$\\cos({k * k}x^2)$", f"$\\cos({k}x^2)$", f"${k}\\cos(x^2)$"],
        distractors_en=[f"$\\cos({k * k}x^2)$", f"$\\cos({k}x^2)$", f"${k}\\cos(x^2)$"],
        explanation_zh=f"由微积分基本定理与链式法则：$\\frac{{d}}{{dx}}\\int_a^{{g(x)}} f(t)dt = f(g(x))g'(x) = \\cos(({k}x)^2)\\cdot {k} = {k}\\cos({k * k}x^2)$。",
        explanation_en=f"By FTC + chain rule, $F'(x) = \\cos(({k}x)^2)\\cdot {k} = {k}\\cos({k * k}x^2)$.",
        misc_codes=(
            "uc_var_upper_int_chain",
            "chain_rule_missing_inner",
            "integral_bounds_not_updated",
        ),
    )


def _uc_m6_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = 2 * a**3
        c = a**3
        answers = (rf"${b}$", "$0$", rf"${6 * a**3}$", rf"${c}$")
        return kc_spec(
            stem_zh=rf"计算 $\int_{{-{a}}}^{{{a}}}(3x^2+\sin x)\,dx$。",
            stem_en=rf"Evaluate $\int_{{-{a}}}^{{{a}}}(3x^2+\sin x)\,dx$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_defint_sym_wallis_err",
                "uc_defint_signed_area_mix",
                "coefficient_dropped",
            ),
            explanation_zh=rf"奇项在对称区间积分为零，偶项给出 $2[x^3]_0^{{{a}}}={b}$。",
            explanation_en=rf"The odd part integrates to zero. The even part gives $2[x^3]_0^{{{a}}}={b}$.",
        )
    a = rng.choice([2, 3, 5])
    return kc_spec(
        stem_zh=f"利用对称区间奇偶性简化计算定积分 $\\int_{{-{a}}}^{{{a}}} (x^3 \\cos x + 2)\\,dx$ 的值为：",
        stem_en=f"Use symmetry on $[-{a}, {a}]$ to evaluate $\\int_{{-{a}}}^{{{a}}} (x^3 \\cos x + 2)\\,dx$:",
        correct_zh=f"${4 * a}$",
        correct_en=f"${4 * a}$",
        distractors_zh=[f"${2 * a}$", "$2$", rf"${4 * a}+{2 * a**4}\cos({a})$"],
        distractors_en=[f"${2 * a}$", "$2$", rf"${4 * a}+{2 * a**4}\cos({a})$"],
        explanation_zh=f"$x^3\\cos x$ 为奇函数在对称区间 $[-{a},{a}]$ 上积分为 $0$；常数 $2$ 积分为 $2\\times (2\\cdot {a}) = {4 * a}$。",
        explanation_en=f"Odd $x^3\\cos x$ integrates to $0$ over $[-{a},{a}]$, leaving $\\int_{{-{a}}}^{{{a}}} 2\\,dx = {4 * a}$.",
        misc_codes=(
            "uc_defint_sym_wallis_err",
            "integral_bounds_not_updated",
            "uc_improper_sing_missed",
        ),
    )


def _uc_m6_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 5))
        return kc_spec(
            stem_zh=rf"如何判定通常意义的反常积分 $\int_{{-{a}}}^{{{a}}}dx/x$？",
            stem_en=rf"Classify the ordinary improper integral $\int_{{-{a}}}^{{{a}}}dx/x$.",
            correct_zh="发散但柯西主值为零",
            correct_en="Diverges with Cauchy principal value zero",
            distractors_zh=["收敛且值为零", "发散且两侧均趋于正无穷", rf"收敛且值为 $2\ln {a}$"],
            distractors_en=[
                "Converges to zero",
                "Diverges with both parts tending to positive infinity",
                rf"Converges to $2\ln {a}$",
            ],
            misc_codes=(
                "uc_improper_cauchy_pv_mix",
                "uc_improper_sing_missed",
                "uc_defint_sym_wallis_err",
            ),
            explanation_zh=r"由 $\ln|x|$ 知左右部分分别发散到负、正无穷。仅对称截断时两者相抵。",
            explanation_en=r"The primitive $\ln|x|$ shows opposite infinite limits. Only symmetric truncation makes the two sides cancel.",
        )
    return kc_spec(
        stem_zh="判断反常积分 $\\int_{-1}^{1} \\frac{1}{x^2}\\,dx$ 的敛散性与取值，下列说法正确的是：",
        stem_en="Determine the convergence of improper integral $\\int_{-1}^{1} \\frac{1}{x^2}\\,dx$:",
        correct_zh="在内部瑕点 $x=0$ 处拆分为两段后均发散，故原积分发散",
        correct_en="Splitting at the interior singularity $x=0$ shows both pieces diverge, so it diverges",
        distractors_zh=[
            "直接套用牛顿-莱布尼茨公式得 $-\\frac{1}{x}\\big|_{-1}^1 = -2$",
            "因被积函数为偶函数，积分收敛于正数 $2$",
            "瑕点仅在积分区间内部，可以忽略并直接收敛",
        ],
        distractors_en=[
            "Evaluates to $-1/x\\big|_{-1}^1 = -2$ directly",
            "Converges to $+2$ by symmetry",
            "Interior singularities cancel out to yield a finite value",
        ],
        explanation_zh="$x=0$ 为区间内部无穷间断点（瑕点），必须拆为 $\\int_{-1}^0 + \\int_0^1$；由于 $\\lim_{\\varepsilon\\to 0^+}[-1/x]_\\varepsilon^1 = +\\infty$，积分发散。",
        explanation_en="$x=0$ is an interior singularity; $\\int_0^1 x^{-2}dx$ diverges, so Newton-Leibniz cannot be applied across $0$.",
        misc_codes=(
            "uc_improper_sing_missed",
            "integral_bounds_not_updated",
            "uc_var_upper_int_chain",
        ),
    )


def _uc_m6_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((4, 5, 6))
        b = 2 * a**3
        c = a**3
        answers = (rf"${b}\pi/3$", rf"${c}\pi/3$", rf"${c}\pi$", rf"${a}^2\pi$")
        return kc_spec(
            stem_zh=rf"由 $y=x,\ x={a}$ 和 $x$ 轴围成的区域绕 $y$ 轴旋转一周，求体积。",
            stem_en=rf"Rotate the region bounded by $y=x$, $x={a}$ and the $x$-axis about the $y$-axis. Find its volume.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_rev_shell_vs_disk_mix",
                "uc_rev_vol_washer_sub_err",
                "coefficient_dropped",
            ),
            explanation_zh=rf"壳半径与高度均为 $x$，故 $V=2\pi\int_0^{{{a}}}x^2\,dx={b}\pi/3$。",
            explanation_en=rf"Radius and height both equal $x$. The shell integral is $2\pi\int_0^{{{a}}}x^2\,dx={b}\pi/3$.",
        )
    h = rng.choice([3, 6])
    vol = h**3 // 3
    return kc_spec(
        stem_zh=f"由曲线 $y = x$、直线 $x = {h}$ 与 $x$ 轴所围平面图形绕 $x$ 轴旋转一周所得旋转体的体积为：",
        stem_en=f"Rotate the region bounded by $y = x$, $x = {h}$, and the $x$-axis around the $x$-axis. Volume:",
        correct_zh=f"${vol}\\pi$",
        correct_en=f"${vol}\\pi$",
        distractors_zh=[
            f"${h**3}\\pi$",
            f"${fmt_frac(Fraction(h**2, 2))}\\pi$",
            f"${2 * vol}\\pi$",
        ],
        distractors_en=[
            f"${h**3}\\pi$",
            f"${fmt_frac(Fraction(h**2, 2))}\\pi$",
            f"${2 * vol}\\pi$",
        ],
        explanation_zh=f"圆盘法旋转体体积 $V = \\pi \\int_0^{{{h}}} x^2\\,dx = \\pi\\left[\\frac{{x^3}}{{3}}\\right]_0^{{{h}}} = {vol}\\pi$。",
        explanation_en=f"Disk method gives $V = \\pi\\int_0^{{{h}}} x^2 dx = {vol}\\pi$.",
        misc_codes=(
            "uc_defint_sym_wallis_err",
            "uc_double_int_polar_r",
            "integral_bounds_not_updated",
        ),
    )


def _uc_m7_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((4, 7, 8))
        b = a + 3
        return kc_spec(
            stem_zh=rf"方程 $(y')^{{{a}}}+y'''+y=0$ 的阶数为多少？",
            stem_en=rf"What is the order of $(y')^{{{a}}}+y'''+y=0$?",
            correct_zh="$3$",
            correct_en="$3$",
            distractors_zh=[rf"${a}$", "非线性方程的阶数不存在", rf"${b}$"],
            distractors_en=[rf"${a}$", "Nonlinear equations have no order", rf"${b}$"],
            misc_codes=("uc_ode_superposition_err", "uc_ode_char_root_mult", "coefficient_dropped"),
            explanation_zh=rf"最高阶导数是 $y'''$，${a}$ 是一阶导数的幂次。",
            explanation_en=rf"The highest derivative is $y'''$. The number ${a}$ is an exponent on the first derivative.",
        )
    return kc_spec(
        stem_zh="微分方程 $(y'')^3 + 4x(y')^5 - y = \\sin x$ 的「阶数」是：",
        stem_en="What is the order of the ODE $(y'')^3 + 4x(y')^5 - y = \\sin x$?",
        correct_zh="$2$ 阶",
        correct_en="Order $2$",
        distractors_zh=["$3$ 阶", "$5$ 阶", "$8$ 阶"],
        distractors_en=["Order $3$", "Order $5$", "Order $8$"],
        explanation_zh="微分方程的阶数定义为方程中出现的未知函数「最高阶导数」的阶数（$y''$ 为二阶），与导数的幂次无关。",
        explanation_en="Order is the highest derivative present ($y''$ is 2nd order), regardless of exponents.",
        misc_codes=("uc_ode_homog_only", "uc_indef_const_c_missing", "uc_ode_char_root_mult"),
    )


def _uc_m7_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        answers = (
            "$y=1$",
            rf"$y=1+e^{{{a} x^2/2}}$",
            rf"$y=e^{{{a} x^2/2}}$",
            rf"$y=e^{{-{a} x^2/2}}$",
        )
        return kc_spec(
            stem_zh=rf"解初值问题 $y'={a} x(y-1),\ y(0)=1$。",
            stem_en=rf"Solve $y'={a} x(y-1),\ y(0)=1$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_ode_sep_singular_sol_loss",
                "uc_ode_homog_only",
                "uc_ode_linear_int_factor_sign",
            ),
            explanation_zh=rf"令 $z=y-1$，则 $(e^{{-{a} x^2/2}}z)'=0$ 且 $z(0)=0$。直接除以 $y-1$ 会丢失所求解。",
            explanation_en=rf"For $z=y-1$ one has $(e^{{-{a} x^2/2}}z)'=0$ with $z(0)=0$. Dividing by $y-1$ would discard this solution.",
        )
    k = rng.choice([2, 3, 4])
    return kc_spec(
        stem_zh=f"可分离变量微分方程 $\\frac{{dy}}{{dx}} = {k}xy$ 满足初值条件 $y(0) = 1$ 的特解为：",
        stem_en=f"Solve the separable ODE $\\frac{{dy}}{{dx}} = {k}xy$ with $y(0) = 1$:",
        correct_zh=f"$y = e^{{{fmt_frac(Fraction(k, 2))}x^2}}$"
        if k % 2 != 0
        else f"$y = e^{{{k // 2}x^2}}$",
        correct_en=f"$y = e^{{{fmt_frac(Fraction(k, 2))}x^2}}$"
        if k % 2 != 0
        else f"$y = e^{{{k // 2}x^2}}$",
        distractors_zh=[f"$y = e^{{{k}x^2}}$", f"$y = {k}x^2 + 1$", f"$y = e^{{{k}x}}$"],
        distractors_en=[f"$y = e^{{{k}x^2}}$", f"$y = {k}x^2 + 1$", f"$y = e^{{{k}x}}$"],
        explanation_zh=f"初值排除零解，在 $y>0$ 的邻域内分离变量 $\\frac{{dy}}{{y}} = {k}x\\,dx$，积分得 $\\ln|y| = \\frac{{{k}}}{{2}}x^2 + C_1$，由 $y(0)=1$ 得特解。",
        explanation_en=f"The zero solution fails the initial condition. Locally $y>0$, so separation gives $\\ln|y| = \\frac{{{k}}}{{2}}x^2 + C_1$, and $y(0)=1$ gives $C_1=0$. This positive solution extends to the real line.",
        misc_codes=("uc_ode_homog_only", "uc_indef_const_c_missing", "uc_ode_char_root_mult"),
    )


def _uc_m7_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 5))
        answers = (rf"$y=e^{{{a} x}}-1$", rf"$y=1-e^{{-{a} x}}$", "$y=e^x-1$", rf"$y=e^{{{a} x}}$")
        return kc_spec(
            stem_zh=rf"解 $y'-{a} y={a},\ y(0)=0$。",
            stem_en=rf"Solve $y'-{a} y={a},\ y(0)=0$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_ode_linear_int_factor_sign",
                "coefficient_dropped",
                "uc_ode_homog_only",
            ),
            explanation_zh=rf"设 $z=y+1$，则 $z'={a} z$ 且 $z(0)=1$。解得 $z=e^{{{a} x}}$。",
            explanation_en=rf"Set $z=y+1$. Then $z'={a} z$ and $z(0)=1$, hence $z=e^{{{a} x}}$.",
        )
    return kc_spec(
        stem_zh="设 $P,Q$ 在所考察的区间上连续。求解一阶线性微分方程 $y' + P(x)y = Q(x)$ 时，使方程左边恰为 $(I(x)y)'$ 的一般积分因子公式是：",
        stem_en="For arbitrary continuous $P,Q$ on an interval, which integrating factor $I(x)$ solves the linear ODE $y' + P(x)y = Q(x)$?",
        correct_zh="$I(x) = e^{\\int P(x)\\,dx}$",
        correct_en="$I(x) = e^{\\int P(x)\\,dx}$",
        distractors_zh=[
            "$I(x) = e^{-\\int P(x)\\,dx}$",
            "$I(x) = \\int P(x)\\,dx$",
            "$I(x) = e^{\\int Q(x)\\,dx}$",
        ],
        distractors_en=[
            "$I(x) = e^{-\\int P(x)\\,dx}$",
            "$I(x) = \\int P(x)\\,dx$",
            "$I(x) = e^{\\int Q(x)\\,dx}$",
        ],
        explanation_zh="两边乘 $I(x)=e^{\\int P(x)dx}$ 后，左边恰化为 $\\frac{d}{dx}[y\\,e^{\\int P(x)dx}]$。",
        explanation_en="Multiplying by $e^{\\int P(x)dx}$ turns the left-hand side into $(y\\,e^{\\int P(x)dx})'$.",
        misc_codes=("uc_ode_homog_only", "uc_ibp_sign_or_uv_swap", "uc_ode_char_root_mult"),
    )


def _uc_m7_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4, 5))
        b = a * a
        answers = (
            rf"$C_1\cos({a} x)+C_2\sin({a} x)$",
            rf"$C_1e^{{{a} x}}+C_2e^{{-{a} x}}$",
            rf"$C_1\cos({a} x)$",
            rf"$C_1\cos({b} x)+C_2\sin({b} x)$",
        )
        return kc_spec(
            stem_zh=rf"求 $y''+{b} y=0$ 的实通解。",
            stem_en=rf"Give the real general solution of $y''+{b} y=0$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("uc_ode_char_root_mult", "uc_ode_superposition_err", "coefficient_dropped"),
            explanation_zh=rf"特征根为 $\pm {a} i$，对应一对线性无关的同频正弦、余弦解。",
            explanation_en=rf"The roots $\pm {a} i$ yield two independent real solutions of frequency ${a}$.",
        )
    r1 = rng.choice([1, 2])
    r2 = r1 + rng.choice([1, 2])
    b = -(r1 + r2)
    c = r1 * r2
    return kc_spec(
        stem_zh=f"二阶常系数齐次线性微分方程 $y'' {b:+}y' + {c}y = 0$ 的通解是：",
        stem_en=f"General solution of $y'' {b:+}y' + {c}y = 0$:",
        correct_zh=f"$y = C_1 e^{{{r1}x}} + C_2 e^{{{r2}x}}$",
        correct_en=f"$y = C_1 e^{{{r1}x}} + C_2 e^{{{r2}x}}$",
        distractors_zh=[
            f"$y = C_1 e^{{-{r1}x}} + C_2 e^{{-{r2}x}}$",
            f"$y = (C_1 + C_2 x)e^{{{r1}x}}$",
            f"$y = C_1 \\cos({r1}x) + C_2 \\sin({r2}x)$",
        ],
        distractors_en=[
            f"$y = C_1 e^{{-{r1}x}} + C_2 e^{{-{r2}x}}$",
            f"$y = (C_1 + C_2 x)e^{{{r1}x}}$",
            f"$y = C_1 \\cos({r1}x) + C_2 \\sin({r2}x)$",
        ],
        explanation_zh=f"特征方程 $r^2 {b:+}r + {c} = 0$ 的两相异实根为 $r_1={r1}, r_2={r2}$，故通解为 $C_1 e^{{{r1}x}} + C_2 e^{{{r2}x}}$。",
        explanation_en=f"Characteristic roots $r^2 {b:+}r + {c} = 0$ are $r_1={r1}, r_2={r2}$.",
        misc_codes=("uc_ode_homog_only", "uc_ode_char_root_mult", "chain_rule_missing_inner"),
    )


def _uc_m7_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = 2 * a
        c = a * a
        answers = (
            rf"$xe^{{-{a} x}}$",
            rf"$xe^{{{a} x}}$",
            rf"$e^{{-{a} x}}$",
            rf"${a} xe^{{-{a} x}}$",
        )
        return kc_spec(
            stem_zh=rf"求 $y''+{b} y'+{c} y=0,\ y(0)=0,\ y'(0)=1$ 的解。",
            stem_en=rf"Solve $y''+{b} y'+{c} y=0,\ y(0)=0,\ y'(0)=1$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("uc_ode_char_root_mult", "uc_ode_superposition_err", "coefficient_dropped"),
            explanation_zh=rf"特征方程是 $(r+{a})^2=0$，解为 $(C_1+C_2x)e^{{-{a} x}}$。两初值依次给 $C_1=0,\ C_2=1$。",
            explanation_en=rf"The double root $-{a}$ gives $(C_1+C_2x)e^{{-{a} x}}$. The two initial conditions yield $C_1=0$ and $C_2=1$.",
        )
    r = rng.choice([5, 6])
    return kc_spec(
        stem_zh=f"二阶常系数微分方程 $y'' - {2 * r}y' + {r * r}y = 0$（特征方程有二重根）的通解为：",
        stem_en=f"General solution of $y'' - {2 * r}y' + {r * r}y = 0$ (repeated root):",
        correct_zh=f"$y = (C_1 + C_2 x)e^{{{r}x}}$",
        correct_en=f"$y = (C_1 + C_2 x)e^{{{r}x}}$",
        distractors_zh=[
            f"$y = C_1 e^{{{r}x}} + C_2 e^{{-{r}x}}$",
            f"$y = C_1 e^{{{r}x}}$",
            f"$y = (C_1 + C_2 x)e^{{-{r}x}}$",
        ],
        distractors_en=[
            f"$y = C_1 e^{{{r}x}} + C_2 e^{{-{r}x}}$",
            f"$y = C_1 e^{{{r}x}}$",
            f"$y = (C_1 + C_2 x)e^{{-{r}x}}$",
        ],
        explanation_zh=f"特征方程 $(r-{r})^2=0$ 有二重实根 $r={r}$，通解须补乘 $x$ 以保证线性无关，得 $(C_1+C_2 x)e^{{{r}x}}$。",
        explanation_en=f"Repeated root $r={r}$ requires multiplying the second solution by $x$: $(C_1+C_2 x)e^{{{r}x}}$.",
        misc_codes=("uc_ode_char_root_mult", "uc_ode_homog_only", "chain_rule_missing_inner"),
    )


def _uc_m8_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        return kc_spec(
            stem_zh=rf"判断 $f(x,y)={a} x^2y/(x^4+y^2)$ 在原点的极限。",
            stem_en=rf"Classify the limit of ${a} x^2y/(x^4+y^2)$ at the origin.",
            correct_zh="极限不存在，抛物线与横轴给出不同结果",
            correct_en="No limit because a parabola and the horizontal axis disagree",
            distractors_zh=[
                "沿直线均趋于零故极限为零",
                rf"沿 $y=x^2$ 即得总极限为 ${a}/2$",
                "分母趋于零故极限为正无穷",
            ],
            distractors_en=[
                "Every line yields zero, hence the limit is zero",
                rf"The path $y=x^2$ proves a full limit of ${a}/2$",
                "Vanishing denominator implies a limit of positive infinity",
            ],
            misc_codes=(
                "uc_multivar_limit_path",
                "uc_limit_arith_exist_req",
                "uc_squeeze_mono_bound_miss",
            ),
            explanation_zh=rf"沿 $y=0$ 得零，沿 $y=x^2$ 得 ${a}/2$。尽管所有直线都给零，也不能由此证明极限存在。",
            explanation_en=rf"Along $y=0$ the value is zero and along $y=x^2$ it is ${a}/2$. Agreement on all lines does not suffice.",
        )
    return kc_spec(
        stem_zh="考察二元函数极限 $\\lim_{(x,y)\\to(0,0)} \\frac{xy}{x^2 + y^2}$，沿直线 $y = kx$ 趋近 $(0, 0)$ 时所得极限及原极限存在性为：",
        stem_en="Approach $(0, 0)$ along lines $y = kx$ for $\\frac{xy}{x^2 + y^2}$. Limit along $y=kx$ and overall existence:",
        correct_zh="沿 $y=kx$ 极限为 $\\frac{k}{1+k^2}$，故原二元极限不存在",
        correct_en="Limit along $y=kx$ is $\\frac{k}{1+k^2}$, so overall limit does not exist",
        distractors_zh=[
            "沿任何直线趋近均为 $0$，故原二元极限为 $0$",
            "沿 $y=kx$ 极限恒为 $1/2$，故原二元极限存在且为 $1/2$",
            "沿 $y=x$ 趋近时函数趋于 $+\\infty$",
        ],
        distractors_en=[
            "Limit is $0$ along all lines, so overall limit is $0$",
            "Limit is $1/2$ for all $k$ and the full limit is $1/2$",
            "Function diverges to $+\\infty$ along $y=x$",
        ],
        explanation_zh="沿 $y=0$ 极限为 $0$，沿 $y=x$ 极限为 $1/2$，不同路径极限不等，故二重极限不存在。",
        explanation_en="Along $y=0$ the limit is $0$, along $y=x$ it is $1/2$: path dependence proves nonexistence.",
        misc_codes=(
            "uc_multivar_limit_path",
            "uc_limit_arith_exist_req",
            "uc_partial_var_not_fixed",
        ),
    )


def _uc_m8_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 5, 6))
        answers = (rf"$4+{a}$", rf"$\sqrt{{{16 + (4 + a) ** 2}}}$", "$4$", rf"${a}$")
        return kc_spec(
            stem_zh=rf"已知 $z=x^2y+{a} y$，求 $z_y(2,1)$。",
            stem_en=rf"For $z=x^2y+{a} y$, find $z_y(2,1)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_grad_dir_deriv_unit",
                "uc_partial_var_not_fixed",
                "coefficient_dropped",
            ),
            explanation_zh=rf"固定 $x$，保留变量 $y$ 求导得到 $z_y=x^2+{a}$，再代入 $(2,1)$。梯度长度还包含 $x$ 方向的变化，给出的是最大方向导数。",
            explanation_en=rf"Hold $x$ fixed and differentiate in $y$ to get $z_y=x^2+{a}$. Then evaluate at $(2,1)$. The gradient norm also involves the partial in $x$ and gives the maximum directional derivative.",
        )
    a = rng.choice([2, 3])
    b = rng.choice([4, 5])
    return kc_spec(
        stem_zh=f"设二元函数 $z = x^{{{a}}} y^{{{b}}} + 3y$，则偏导数 $\\frac{{\\partial z}}{{\\partial x}}$ 在点 $(1, 1)$ 处的值为：",
        stem_en=f"For $z = x^{{{a}}} y^{{{b}}} + 3y$, evaluate $\\frac{{\\partial z}}{{\\partial x}}$ at $(1, 1)$:",
        correct_zh=f"${a}$",
        correct_en=f"${a}$",
        distractors_zh=["偏导数不存在", f"${b + 3}$", f"${a * b + 3}$"],
        distractors_en=["The partial derivative does not exist", f"${b + 3}$", f"${a * b + 3}$"],
        explanation_zh=f"对 $x$ 求偏导时视 $y$ 为常数，得 $\\frac{{\\partial z}}{{\\partial x}} = {a}x^{{{a - 1}}}y^{{{b}}}$，在 $(1,1)$ 处值为 ${a}$。",
        explanation_en=f"Holding $y$ constant, $\\partial z/\\partial x = {a}x^{{{a - 1}}}y^{{{b}}}$, which equals ${a}$ at $(1,1)$.",
        misc_codes=("uc_partial_var_not_fixed", "uc_multivar_limit_path", "uc_grad_dir_deriv_unit"),
    )


def _uc_m8_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = 2 * a
        answers = (
            rf"${b} x+y-z={a}$",
            rf"${b} x+y+z=3\cdot {a}$",
            rf"${b} x-z={a}$",
            rf"${a} x+y-z=0$",
        )
        return kc_spec(
            stem_zh=rf"求曲面 $z={a} x^2+y$ 在 $(1,0,{a})$ 的切平面。",
            stem_en=rf"Find the tangent plane to $z={a} x^2+y$ at $(1,0,{a})$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_tangent_plane_normal_swap",
                "uc_partial_var_not_fixed",
                "coefficient_dropped",
            ),
            explanation_zh=rf"取法向量 $({b},1,-1)$，平面满足 ${b}(x-1)+y-(z-{a})=0$。",
            explanation_en=rf"With normal $({b},1,-1)$ the plane satisfies ${b}(x-1)+y-(z-{a})=0$.",
        )
    return kc_spec(
        stem_zh="曲面 $z = x^2 + 2y^2$ 在点 $(1, 1, 3)$ 处的切平面法向量与切平面方程分别为：",
        stem_en="Find a normal vector and the tangent plane to the surface $z = x^2 + 2y^2$ at $(1, 1, 3)$:",
        correct_zh="法向量 $(2, 4, -1)$，切平面 $2x + 4y - z = 3$",
        correct_en="Normal $(2, 4, -1)$, tangent plane $2x + 4y - z = 3$",
        distractors_zh=[
            "法向量 $(2, 4, 1)$，切平面 $2x + 4y + z = 9$",
            "法向量 $(1, 2, -1)$，切平面 $x + 2y - z = 0$",
            "法向量 $(2, 2, -1)$，切平面 $2x + 2y - z = 1$",
        ],
        distractors_en=[
            "Normal $(2, 4, 1)$, tangent plane $2x + 4y + z = 9$",
            "Normal $(1, 2, -1)$, tangent plane $x + 2y - z = 0$",
            "Normal $(2, 2, -1)$, tangent plane $2x + 2y - z = 1$",
        ],
        explanation_zh="设 $F(x,y,z)=x^2+2y^2-z=0$，梯度 $\\nabla F = (2x, 4y, -1)$ 在 $(1,1,3)$ 为 $(2, 4, -1)$，代入点法式得 $2x+4y-z=3$。",
        explanation_en="$\\nabla(x^2+2y^2-z) = (2x, 4y, -1)$ evaluates to $(2, 4, -1)$ at $(1,1,3)$. The point-normal form gives $2x+4y-z=3$.",
        misc_codes=(
            "uc_partial_var_not_fixed",
            "uc_diff_vs_cont_converse",
            "uc_multivar_limit_path",
        ),
    )


def _uc_m8_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = 5 * a
        c = 25 * a
        answers = (rf"${b}$", rf"${c}$", rf"$-{b}$", "$0$")
        return kc_spec(
            stem_zh=rf"在点 $(0,0)$ 沿向量 $(3,4)$ 的方向求 $f={a}(3x+4y)$ 的方向导数（每单位长度）。",
            stem_en=rf"Find the derivative of $f={a}(3x+4y)$ at the origin per unit length in the direction of $(3,4)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_grad_dir_deriv_unit",
                "uc_vec_unit_dir_cos_err",
                "uc_vec_dot_vs_cross_mix",
            ),
            explanation_zh=rf"将方向向量除以模长 $5$，再与梯度 ${a}(3,4)$ 作内积。",
            explanation_en=rf"Divide the direction vector by its length $5$, then dot with the gradient ${a}(3,4)$.",
        )
    a, b, r = rng.choice([(3, 4, 5), (6, 8, 10), (5, 12, 13)])
    return kc_spec(
        stem_zh=f"函数 $f(x, y) = \\frac{{{a}}}{{2}}x^2 + \\frac{{{b}}}{{2}}y^2$ 在点 $(1, 1)$ 处沿各方向的方向导数的最大值为：",
        stem_en=f"Find the maximum directional derivative of $f(x, y) = \\frac{{{a}}}{{2}}x^2 + \\frac{{{b}}}{{2}}y^2$ at $(1, 1)$:",
        correct_zh=f"${r}$",
        correct_en=f"${r}$",
        distractors_zh=[f"${a + b}$", f"${fmt_frac(Fraction(a + b, r))}$", f"${r * r}$"],
        distractors_en=[f"${a + b}$", f"${fmt_frac(Fraction(a + b, r))}$", f"${r * r}$"],
        explanation_zh=f"最大方向导数等于梯度模长：$\\nabla f(1,1) = ({a}, {b})$，故 $\\|\\nabla f\\| = \\sqrt{{{a}^2+{b}^2}} = {r}$。",
        explanation_en=f"Maximum directional derivative equals $\\|\\nabla f(1,1)\\| = \\|({a},{b})\\| = {r}$.",
        misc_codes=("uc_grad_dir_deriv_unit", "uc_partial_var_not_fixed", "uc_multivar_limit_path"),
    )


def _uc_m8_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        return kc_spec(
            stem_zh=rf"判别 $f=x^2-{a} y^2$ 在原点的驻点类型。",
            stem_en=rf"Classify the stationary point at the origin of $f=x^2-{a} y^2$.",
            correct_zh="鞍点，沿两轴异号",
            correct_en="Saddle, with opposite signs on the axes",
            distractors_zh=["严格极大点", "严格极小点", "非严格极小点"],
            distractors_en=["Strict maximum", "Strict minimum", "Nonstrict minimum"],
            misc_codes=(
                "uc_hessian_ac_b2_sign_err",
                "uc_inflection_f2_zero_only",
                "uc_fermat_boundary_non_diff",
            ),
            explanation_zh=rf"两轴上分别为 $x^2$ 与 $-{a} y^2$，任一原点邻域内都有正负值。",
            explanation_en=rf"The restrictions $x^2$ and $-{a} y^2$ show opposite signs in every neighborhood.",
        )
    return kc_spec(
        stem_zh="设二元函数在内点的邻域具有连续二阶偏导。用二阶充分条件判别该驻点 $(x_0, y_0)$（记 $A=f_{xx}, B=f_{xy}, C=f_{yy}$）：若 $AC - B^2 > 0$ 且 $A > 0$，则该驻点为：",
        stem_en="At an interior stationary point of a $C^2$ function with $B=f_{xy}$ and $C=f_{yy}$, if $AC - B^2 > 0$ and $A = f_{xx} > 0$, the point is a:",
        correct_zh="严格极小值点",
        correct_en="Strict local minimum",
        distractors_zh=["严格极大值点", "鞍点", "二阶判据无法判定"],
        distractors_en=["Strict local maximum", "Saddle point", "Inconclusive"],
        explanation_zh="黑塞行列式 $AC-B^2 > 0$ 保证同号（定号），再由 $A > 0$ 知二阶全微分正定，故为极小值点。",
        explanation_en="$AC-B^2>0$ and $A>0$ means the Hessian is positive definite, yielding a local minimum.",
        misc_codes=("uc_grad_dir_deriv_unit", "uc_partial_var_not_fixed", "uc_multivar_limit_path"),
    )


def _uc_m9_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = a * a
        answers = (
            r"$0\le x\le\sqrt y$",
            rf"$\sqrt y\le x\le {a}$",
            r"$-\sqrt y\le x\le\sqrt y$",
            r"$0\le x\le y^2$",
        )
        return kc_spec(
            stem_zh=rf"区域 $0\le x\le {a},\ x^2\le y\le {b}$ 换为先积 $x$ 时，$0\le y\le {b}$ 所对应的 $x$ 范围是什么？",
            stem_en=rf"Reverse the order on $0\le x\le {a},\ x^2\le y\le {b}$. For $0\le y\le {b}$, what is the inner $x$ range?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_double_int_order_bounds",
                "uc_double_int_sym_region_err",
                "integral_bounds_not_updated",
            ),
            explanation_zh=r"固定高度 $y$，由 $x^2\le y$ 和 $x\ge0$ 得到左端点 $0$ 和右端点 $\sqrt y$。",
            explanation_en=r"At fixed height $y$, intersect $x^2\le y$ with $x\ge0$ to obtain endpoints $0$ and $\sqrt y$.",
        )
    return kc_spec(
        stem_zh="设 $f$ 在单位正方形上连续。交换累次积分 $\\int_0^1 dx \\int_x^1 f(x, y)\\,dy$ 的积分次序，正确的改写结果是：",
        stem_en="For arbitrary $f$ continuous on the unit square, reverse the order of integration for $\\int_0^1 dx \\int_x^1 f(x, y)\\,dy$:",
        correct_zh="$\\int_0^1 dy \\int_0^y f(x, y)\\,dx$",
        correct_en="$\\int_0^1 dy \\int_0^y f(x, y)\\,dx$",
        distractors_zh=[
            "$\\int_0^1 dy \\int_y^1 f(x, y)\\,dx$",
            "$\\int_0^1 dy \\int_0^1 f(x, y)\\,dx$",
            "$\\int_0^1 dy \\int_0^{1-y} f(x, y)\\,dx$",
        ],
        distractors_en=[
            "$\\int_0^1 dy \\int_y^1 f(x, y)\\,dx$",
            "$\\int_0^1 dy \\int_0^1 f(x, y)\\,dx$",
            "$\\int_0^1 dy \\int_0^{1-y} f(x, y)\\,dx$",
        ],
        explanation_zh="原积分区域为 $0 \\le x \\le y \\le 1$（直线 $y=x$ 上方三角形），改写为先对 $x$ 从 $0$ 积到 $y$。",
        explanation_en="Region $0 \\le x \\le y \\le 1$ integrates $x$ from $0$ to $y$ for $y \\in [0, 1]$.",
        misc_codes=(
            "uc_double_int_polar_r",
            "integral_bounds_not_updated",
            "uc_line_surf_orient_miss",
        ),
    )


def _uc_m9_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = a * a
        c = a**3
        answers = (rf"${c}\pi/6$", rf"${b}\pi/4$", rf"${c}\pi/3$", "$0$")
        return kc_spec(
            stem_zh=rf"在第一象限内的四分之一圆盘 $D:x^2+y^2\le {b}$ 上求 $\iint_D\sqrt{{x^2+y^2}}\,dA$。",
            stem_en=rf"Evaluate $\iint_D\sqrt{{x^2+y^2}}\,dA$ on the first-quadrant quarter disk $x^2+y^2\le {b}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_double_int_polar_r",
                "uc_double_int_polar_theta_lim",
                "uc_double_int_sym_region_err",
            ),
            explanation_zh=rf"极角跨度是 $\pi/2$。含面积因子后的径向积分为 $\int_0^{{{a}}}r^2\,dr={c}/3$。",
            explanation_en=rf"The angular span is $\pi/2$ and the radial integral including the Jacobian is $\int_0^{{{a}}}r^2\,dr={c}/3$.",
        )
    R = rng.choice([2, 3])
    ans = Fraction(R**4, 2)
    ans_s = (
        f"{ans.numerator}\\pi/{ans.denominator}" if ans.denominator != 1 else f"{ans.numerator}\\pi"
    )
    d1 = Fraction(2 * R**3, 3)
    d1_s = f"{d1.numerator}\\pi/{d1.denominator}" if d1.denominator != 1 else f"{d1.numerator}\\pi"
    return kc_spec(
        stem_zh=f"利用极坐标计算二重积分 $\\iint_{{x^2+y^2\\le {R * R}}} (x^2+y^2)\\,dx\\,dy$ 等于：",
        stem_en=f"Use polar coordinates to evaluate $\\iint_{{x^2+y^2\\le {R * R}}} (x^2+y^2)\\,dx\\,dy$:",
        correct_zh=f"${ans_s}$",
        correct_en=f"${ans_s}$",
        distractors_zh=[f"${d1_s}$", f"${R**4}\\pi$", f"$-{ans_s}$"],
        distractors_en=[f"${d1_s}$", f"${R**4}\\pi$", f"$-{ans_s}$"],
        explanation_zh=f"极坐标下 $dx\\,dy = r\\,dr\\,d\\theta$，积分变为 $\\int_0^{{2\\pi}} d\\theta \\int_0^{{{R}}} r^3 dr = 2\\pi\\cdot \\frac{{{R}^4}}{{4}} = {fmt_frac(ans)}\\pi$。",
        explanation_en=f"In polar coordinates, $dx\\,dy = r\\,dr\\,d\\theta$, giving $2\\pi \\int_0^{{{R}}} r^3 dr = {fmt_frac(ans)}\\pi$.",
        misc_codes=(
            "uc_double_int_polar_r",
            "integral_bounds_not_updated",
            "uc_line_surf_orient_miss",
        ),
    )


def _uc_m9_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = a * a
        c = 2 * b
        answers = (rf"$-{c}\pi$", rf"${c}\pi$", rf"$-{b}\pi$", "$0$")
        return kc_spec(
            stem_zh=rf"沿圆 $x^2+y^2={b}$ 顺时针一周，求 $\oint(x\,dy-y\,dx)$。",
            stem_en=rf"Evaluate $\oint(x\,dy-y\,dx)$ once clockwise around $x^2+y^2={b}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_line_surf_orient_miss",
                "uc_green_hole_orient_sign",
                "uc_line_int2_dir_sign_err",
            ),
            explanation_zh=rf"格林公式的旋度项为 $2$。给定方向与正向相反，故为 $-2\cdot {b}\pi$。",
            explanation_en=rf"Green's theorem gives twice the area for positive orientation. The clockwise integral is $-2\cdot {b}\pi$.",
        )
    R = rng.choice([1, 2, 3])
    ans = 2 * R * R
    return kc_spec(
        stem_zh=f"设 $L$ 为圆周 $x^2 + y^2 = {R * R}$ 的正向（逆时针），利用格林公式计算曲线积分 $\\oint_L (-y\\,dx + x\\,dy)$ 的值为：",
        stem_en=f"Let $L$ be the counterclockwise circle $x^2+y^2={R * R}$. Use Green's theorem to compute $\\oint_L (-y\\,dx + x\\,dy)$:",
        correct_zh=f"${ans}\\pi$",
        correct_en=f"${ans}\\pi$",
        distractors_zh=[f"${R * R}\\pi$", f"$-{R * R}\\pi$", f"${-ans}\\pi$"],
        distractors_en=[f"${R * R}\\pi$", f"$-{R * R}\\pi$", f"${-ans}\\pi$"],
        explanation_zh=f"由格林公式 $\\oint_L Pdx+Qdy = \\iint_D (\\frac{{\\partial Q}}{{\\partial x}}-\\frac{{\\partial P}}{{\\partial y}})dxdy = \\iint_D (1 - (-1))dxdy = 2\\cdot \\pi {R}^2 = {ans}\\pi$。",
        explanation_en=f"Green's theorem gives $\\iint_D (1 - (-1))dA = 2(\\pi {R}^2) = {ans}\\pi$.",
        misc_codes=("uc_line_surf_orient_miss", "uc_improper_sing_missed", "uc_double_int_polar_r"),
    )


def _uc_m9_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((5, 6, 7))
        b = 2 * a
        answers = (rf"${b}\pi$", "$0$", rf"$-{a}\pi$", rf"${a}\pi$")
        return kc_spec(
            stem_zh=rf"在去原点平面上，求 $\omega={a}(x\,dy-y\,dx)/(x^2+y^2)$ 沿逆时针单位圆一周的积分。",
            stem_en=rf"On the punctured plane, integrate $\omega={a}(x\,dy-y\,dx)/(x^2+y^2)$ once counterclockwise around the unit circle.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_path_indep_simply_conn",
                "uc_line_int2_dir_sign_err",
                "uc_line_surf_orient_miss",
            ),
            explanation_zh=rf"令 $x=\cos t,y=\sin t$，得 $\omega={a}\,dt$。闭路积分非零，故虽处处无旋，仍无全域单值势函数。",
            explanation_en=rf"With $x=\cos t,y=\sin t$, one gets $\omega={a}\,dt$. The nonzero circulation excludes a global potential despite vanishing curl.",
        )
    return kc_spec(
        stem_zh="在全平面 $\\mathbb{R}^2$ 上，平面曲线积分 $\\int_L P(x,y)\\,dx + Q(x,y)\\,dy$ 与积分路径无关的充要条件（$P, Q$ 具有一阶连续偏导）是：",
        stem_en="On $\\mathbb{R}^2$, $\\int_L P\\,dx + Q\\,dy$ is path-independent iff (for $C^1$ functions $P, Q$):",
        correct_zh="$\\frac{\\partial Q}{\\partial x} \\equiv \\frac{\\partial P}{\\partial y}$",
        correct_en="$\\frac{\\partial Q}{\\partial x} \\equiv \\frac{\\partial P}{\\partial y}$",
        distractors_zh=[
            "$\\frac{\\partial P}{\\partial x} + \\frac{\\partial Q}{\\partial y} \\equiv 0$",
            "$\\frac{\\partial P}{\\partial x} \\equiv \\frac{\\partial Q}{\\partial y}$",
            "$P(x, y) + Q(x, y) \\equiv 0$",
        ],
        distractors_en=[
            "$\\frac{\\partial P}{\\partial x} + \\frac{\\partial Q}{\\partial y} \\equiv 0$",
            "$\\frac{\\partial P}{\\partial x} \\equiv \\frac{\\partial Q}{\\partial y}$",
            "$P(x, y) + Q(x, y) \\equiv 0$",
        ],
        explanation_zh="单连通区域内保守场（存在势函数 $du = Pdx + Qdy$）的充要条件为混合偏导相等：$\\partial Q/\\partial x = \\partial P/\\partial y$。",
        explanation_en="On a simply connected domain, path independence holds iff the curl vanishes: $\\partial Q/\\partial x = \\partial P/\\partial y$.",
        misc_codes=(
            "uc_line_surf_orient_miss",
            "uc_partial_var_not_fixed",
            "uc_double_int_polar_r",
        ),
    )


def _uc_m9_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = a * a
        answers = (rf"${b}\pi$", "$0$", rf"$-{b}\pi$", r"$\pi$")
        return kc_spec(
            stem_zh=rf"求常向量场 $(0,0,1)$ 穿过上半球面 $x^2+y^2+z^2={b},\ z\ge0$ 外侧的通量。",
            stem_en=rf"Find the outward flux of $(0,0,1)$ across the curved upper hemisphere $x^2+y^2+z^2={b},\ z\ge0$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_gauss_open_surf_no_cap",
                "uc_surf_int2_side_sign_err",
                "uc_triple_cyl_sph_jacobian",
            ),
            explanation_zh=rf"补底面后总通量由散度为零得零，外法向朝下的底面通量为 $-{b}\pi$，相减即得。底面半径为 ${a}$，面积要计入半径的平方。",
            explanation_en=rf"The divergence is zero. Subtract the downward flux $-{b}\pi$ of the closing disk from zero. Its area scales with the square of the radius ${a}$.",
        )
    R = rng.choice([2, 4])
    flux_coeff = 4 * R**3
    return kc_spec(
        stem_zh=f"利用高斯公式计算向量场 $\\vec{{F}}=(x, y, z)$ 穿过球面 $x^2+y^2+z^2={R * R}$ 外侧的通量 $\\oiint_\\Sigma x\\,dy\\,dz + y\\,dz\\,dx + z\\,dx\\,dy$ 为：",
        stem_en=f"Use Gauss's divergence theorem to find the outward flux of $\\vec{{F}}=(x,y,z)$ across sphere $x^2+y^2+z^2={R * R}$:",
        correct_zh=f"${flux_coeff}\\pi$",
        correct_en=f"${flux_coeff}\\pi$",
        distractors_zh=[f"${4 * R * R}\\pi$", f"${fmt_frac(Fraction(4 * R**3, 3))}\\pi$", "$0$"],
        distractors_en=[f"${4 * R * R}\\pi$", f"${fmt_frac(Fraction(4 * R**3, 3))}\\pi$", "$0$"],
        explanation_zh=f"散度 $\\nabla\\cdot\\vec{{F}} = 1+1+1 = 3$，由高斯公式通量 $= \\iiint_\\Omega 3\\,dV = 3\\cdot \\frac{{4}}{{3}}\\pi {R}^3 = {flux_coeff}\\pi$。",
        explanation_en=f"$\\nabla\\cdot\\vec{{F}} = 3$, so flux $= 3 \\times \\frac{{4}}{{3}}\\pi {R}^3 = {flux_coeff}\\pi$.",
        misc_codes=(
            "uc_line_surf_orient_miss",
            "uc_double_int_polar_r",
            "chain_rule_missing_inner",
        ),
    )


def _uc_m10_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        return kc_spec(
            stem_zh=rf"对级数 $\sum_{{n=1}}^\infty n/({a} n+1)$，哪项判断成立？",
            stem_en=rf"Which statement holds for $\sum_{{n=1}}^\infty n/({a} n+1)$?",
            correct_zh=rf"通项趋于 $1/{a}$，故发散",
            correct_en=rf"Diverges since terms tend to $1/{a}$",
            distractors_zh=["通项有界故收敛", "与 $1/n^2$ 同阶故收敛", "相邻项之比趋于 $1$ 故收敛"],
            distractors_en=[
                "Bounded terms imply convergence",
                "Converges by comparison with $1/n^2$ of the same order",
                "Converges since the limiting ratio is one",
            ],
            misc_codes=(
                "uc_series_nth_test_rev",
                "uc_pos_series_comp_dir_err",
                "uc_pos_series_ratio_eq1",
            ),
            explanation_zh="分子分母同除以 $n$，所得极限非零，违反级数收敛必要条件。",
            explanation_en="Divide numerator and denominator by $n$. The nonzero limit violates the necessary condition for convergence.",
        )
    return kc_spec(
        stem_zh="通项趋于零是无穷级数 $\\sum_{n=1}^{\\infty} u_n$ 收敛的什么条件？",
        stem_en="How does $\\lim_{n\\to\\infty} u_n = 0$ relate to the convergence of $\\sum_{n=1}^{\\infty} u_n$?",
        correct_zh="必要非充分条件",
        correct_en="Necessary but not sufficient",
        distractors_zh=["充分必要条件", "充分非必要条件", "既非充分也非必要条件"],
        distractors_en=[
            "Necessary and sufficient condition",
            "Sufficient but not necessary condition",
            "Neither necessary nor sufficient",
        ],
        explanation_zh="级数收敛必有通项趋于零（必要）；但 $\\sum \\frac{1}{n}$ 满足 $\\lim 1/n = 0$ 却发散，故非充分。",
        explanation_en="Convergence implies $u_n\\to 0$, but the harmonic series $\\sum 1/n$ has $u_n\\to 0$ yet diverges.",
        misc_codes=("uc_series_nth_test_rev", "uc_alt_series_abs_cond", "uc_power_series_endpt"),
    )


def _uc_m10_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        answers = (rf"$p>{a}+1$", rf"$p\ge {a}+1$", rf"$p>{a}$", "$p>1$")
        return kc_spec(
            stem_zh=rf"对实数 $p$，$\sum_{{n=1}}^\infty n^{{{a}}}/n^p$ 在什么条件下恰好收敛？",
            stem_en=rf"For real $p$, when exactly does $\sum_{{n=1}}^\infty n^{{{a}}}/n^p$ converge?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_pos_series_comp_dir_err",
                "uc_series_nth_test_rev",
                "uc_pos_series_ratio_eq1",
            ),
            explanation_zh=rf"通项是 $1/n^{{p-{a}}}$。要求 $p-{a}>1$，等号时是调和级数。",
            explanation_en=rf"Write the term as $1/n^{{p-{a}}}$. Convergence requires $p-{a}>1$. Equality gives the harmonic series.",
        )
    return kc_spec(
        stem_zh="已知 $p$-级数 $\\sum_{n=1}^{\\infty} \\frac{1}{n^p}$ 的敛散性取决于参数 $p$，其精确判据为：",
        stem_en="For what values of $p$ does the $p$-series $\\sum_{n=1}^{\\infty} \\frac{1}{n^p}$ converge?",
        correct_zh="当 $p > 1$ 时收敛，当 $p \\le 1$ 时发散",
        correct_en="Converges for $p > 1$, diverges for $p \\le 1$",
        distractors_zh=[
            "当 $p \\ge 1$ 时收敛，当 $p < 1$ 时发散",
            "当 $p > 0$ 时均收敛，当 $p \\le 0$ 时发散",
            "当 $p > 2$ 时收敛，当 $p \\le 2$ 时发散",
        ],
        distractors_en=[
            "Converges for $p \\ge 1$, diverges for $p < 1$",
            "Converges for $p > 0$, diverges for $p \\le 0$",
            "Converges for $p > 2$, diverges for $p \\le 2$",
        ],
        explanation_zh="调和级数（$p=1$）发散；当 $p\\le0$ 时通项不趋零。对 $p>0$ 用积分判别法， $\\int_1^\\infty x^{-p}dx$ 收敛当且仅当 $p > 1$。",
        explanation_en="For $p\\le0$ the terms do not tend to zero. For $p>0$ apply the integral test, $\\int_1^\\infty x^{-p}dx$ converges iff $p > 1$ (harmonic series $p=1$ diverges).",
        misc_codes=("uc_series_nth_test_rev", "uc_alt_series_abs_cond", "uc_power_series_endpt"),
    )


def _uc_m10_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        return kc_spec(
            stem_zh=rf"按敛散性分类 $\sum_{{n=1}}^\infty (-1)^n/n^{{{a}}}$。",
            stem_en=rf"Classify $\sum_{{n=1}}^\infty (-1)^n/n^{{{a}}}$.",
            correct_zh="绝对收敛且和为负",
            correct_en="Absolutely convergent with negative sum",
            distractors_zh=["只条件收敛", "通项不趋零而发散", "绝对收敛且和为零"],
            distractors_en=[
                "Conditionally convergent only",
                "Diverges because terms do not vanish",
                "Absolutely convergent with zero sum",
            ],
            misc_codes=(
                "uc_alt_series_abs_cond",
                "uc_series_nth_test_rev",
                "uc_pos_series_comp_dir_err",
            ),
            explanation_zh=rf"绝对值级数是指数大于 $1$ 的$p$ 级数 $\sum 1/n^{{{a}}}$。从首项起两两配对，每对和均为负。",
            explanation_en="The absolute series is a convergent $p$-series. Each consecutive pair, starting with the first term, has negative sum.",
        )
    return kc_spec(
        stem_zh="判断交错级数 $\\sum_{n=1}^{\\infty} (-1)^{n-1} \\frac{1}{n}$ 的收敛性质，正确的结论是：",
        stem_en="Classify the alternating harmonic series $\\sum_{n=1}^{\\infty} (-1)^{n-1} \\frac{1}{n}$:",
        correct_zh="条件收敛",
        correct_en="Conditionally convergent",
        distractors_zh=["绝对收敛", "发散", "收敛且级数和为 $0$"],
        distractors_en=["Absolutely convergent", "Divergent", "Convergent to $0$"],
        explanation_zh="$1/n$ 单调递减趋于 $0$，满足莱布尼茨准则故收敛；但 $\\sum |(-1)^{n-1}/n| = \\sum 1/n$ 发散，故为条件收敛。",
        explanation_en="By the alternating series test it converges, whereas $\\sum 1/n$ diverges—making it conditionally convergent.",
        misc_codes=("uc_alt_series_abs_cond", "uc_series_nth_test_rev", "uc_power_series_endpt"),
    )


def _uc_m10_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        answers = (rf"$[1-{a},1+{a})$", rf"$(1-{a},1+{a})$", rf"$(1-{a},1+{a}]$", rf"$[-{a},{a})$")
        return kc_spec(
            stem_zh=rf"求幂级数 $\sum_{{n=1}}^\infty (x-1)^n/(n\cdot {a}^n)$ 的完整收敛区间。",
            stem_en=rf"Find the full convergence interval of $\sum_{{n=1}}^\infty (x-1)^n/(n\cdot {a}^n)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_power_series_endpt",
                "uc_alt_series_abs_cond",
                "uc_power_series_radius_gap",
            ),
            explanation_zh=rf"比值法给 $|x-1|<{a}$ 时绝对收敛，区间外部发散。左端点给交错调和级数，右端点给调和级数。",
            explanation_en=rf"The ratio test gives absolute convergence for $|x-1|<{a}$ and divergence beyond. The left endpoint gives an alternating harmonic series and the right the harmonic series.",
        )
    k = rng.choice([2, 3, 4])
    return kc_spec(
        stem_zh=f"求幂级数 $\\sum_{{n=1}}^{{\\infty}} \\frac{{x^n}}{{n\\cdot {k}^n}}$ 的收敛半径 $R$ 为：",
        stem_en=f"Find the radius of convergence $R$ of $\\sum_{{n=1}}^{{\\infty}} \\frac{{x^n}}{{n\\cdot {k}^n}}$:",
        correct_zh=f"${k}$",
        correct_en=f"${k}$",
        distractors_zh=[f"$\\frac{{1}}{{{k}}}$", f"${k * k}$", "$+\\infty$"],
        distractors_en=[f"$\\frac{{1}}{{{k}}}$", f"${k * k}$", "$+\\infty$"],
        explanation_zh=f"由比值判别 $\\rho = \\lim_{{n\\to\\infty}} \\left|\\frac{{a_{{n+1}}}}{{a_n}}\\right| = \\frac{{1}}{{{k}}}$，收敛半径 $R = \\frac{{1}}{{\\rho}} = {k}$。",
        explanation_en=f"Ratio limit $\\rho = 1/{k}$, so radius of convergence $R = 1/\\rho = {k}$.",
        misc_codes=("uc_power_series_endpt", "uc_alt_series_abs_cond", "uc_series_nth_test_rev"),
    )


def _uc_m1_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((3, 4, 5))
        answers = (
            rf"$\varepsilon/{a}$",
            rf"${a}\varepsilon$",
            r"$\varepsilon$",
            rf"$2\varepsilon/{a}$",
        )
        return kc_spec(
            stem_zh=rf"用定义证明 $\lim_{{x\to1}} {a} x={a}$。给定任意 $\varepsilon>0$，下列哪一个是能保证误差小于 $\varepsilon$ 的最大去心邻域半径？",
            stem_en=rf"In an epsilon-delta proof of $\lim_{{x\to1}} {a} x={a}$, what is the largest radius ensuring an error below an arbitrary $\varepsilon>0$?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_eps_delta_quantifier",
                "coefficient_dropped",
                "uc_limit_arith_exist_req",
            ),
            explanation_zh=rf"误差为 ${a}|x-1|$。临界距离等于 $\varepsilon/{a}$，去心邻域不含边界，任何更大半径却会包含该临界点。",
            explanation_en=rf"The error is ${a}|x-1|$. The endpoint at distance $\varepsilon/{a}$ is excluded by the strict inequality. Every larger radius includes it.",
        )
    return kc_spec(
        stem_zh=r"在函数极限的 $\varepsilon\text{-}\delta$ 严格定义「$\lim_{x\to x_0} f(x) = A$」中，关于量词顺序与去心邻域条件，以下哪种表述准确？",
        stem_en=r"In the formal $\varepsilon\text{-}\delta$ definition of $\lim_{x\to x_0} f(x) = A$, which quantifier and neighborhood statement is exact?",
        correct_zh=r"$\forall \varepsilon > 0,\; \exists \delta > 0$，当 $0 < |x - x_0| < \delta$ 时，恒有 $|f(x) - A| < \varepsilon$",
        correct_en=r"$\forall \varepsilon > 0,\; \exists \delta > 0$ such that $0 < |x - x_0| < \delta \implies |f(x) - A| < \varepsilon$",
        distractors_zh=[
            r"$\exists \delta > 0,\; \forall \varepsilon > 0$，当 $0 < |x - x_0| < \delta$ 时，恒有 $|f(x) - A| < \varepsilon$",
            r"$\forall \varepsilon > 0,\; \exists \delta > 0$，当 $|x - x_0| < \delta$ 时，恒有 $|f(x) - A| < \varepsilon$",
            r"$\forall \delta > 0,\; \exists \varepsilon > 0$，当 $0 < |x - x_0| < \delta$ 时，恒有 $|f(x) - A| < \varepsilon$",
        ],
        distractors_en=[
            r"$\exists \delta > 0,\; \forall \varepsilon > 0$ such that $0 < |x - x_0| < \delta \implies |f(x) - A| < \varepsilon$",
            r"$\forall \varepsilon > 0,\; \exists \delta > 0$ such that $|x - x_0| < \delta \implies |f(x) - A| < \varepsilon$",
            r"$\forall \delta > 0,\; \exists \varepsilon > 0$ such that $0 < |x - x_0| < \delta \implies |f(x) - A| < \varepsilon$",
        ],
        misc_codes=(
            "uc_eps_delta_quantifier",
            "uc_limit_arith_exist_req",
            "uc_discontinuity_type_err",
        ),
        explanation_zh=r"必须先任取 $\varepsilon > 0$，再存在依赖 $\varepsilon$ 的 $\delta > 0$；且极限不考察 $x = x_0$ 处的函数值，故须写去心邻域 $0 < |x - x_0| < \delta$。",
        explanation_en=r"$\delta$ depends on arbitrary $\varepsilon > 0$, and the punctured neighborhood $0 < |x - x_0| < \delta$ excludes $x = x_0$.",
        steps_zh=(
            r"第1步（定 $\varepsilon$-$\delta$ 量词顺序）：先 $\forall\varepsilon>0$（任意误差容限），再 $\exists\delta>0$（对应控制半径）。",
            r"第2步（定去心邻域）：极限只看 $x \to x_0$ 的趋势，不看 $f(x_0)$ 是否存在，因此必有 $0 < |x - x_0| < \delta$。",
            r"第3步（排除错项）：量词颠倒或漏掉 $0 <$ 均破坏极限定义。",
        ),
    )


def _uc_m1_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 4, 6))
        b = a + 1
        answers = (rf"$-{b}<f(x)<-1$", rf"$f(x)<-{a}$", "$f(x)>0$", rf"$f(x)=-{a}$")
        return kc_spec(
            stem_zh=rf"若 $\lim_{{x\to0}}f(x)=-{a}$，则 $0<|x|<\delta$ 时，哪一个界对某个 $\delta>0$ 必成立？",
            stem_en=rf"Suppose $\lim_{{x\to0}}f(x)=-{a}$. Which bound must hold throughout some punctured neighborhood of zero?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_local_sign_rev_strict",
                "uc_limit_arith_exist_req",
                "uc_eps_delta_quantifier",
            ),
            explanation_zh=rf"误差取 $1$ 即可保证所给宽界。函数 $-{a}+x$ 说明不能要求函数值恒等于极限或只落在极限一侧。",
            explanation_en=rf"Use tolerance $1$. The function $-{a}+x$ shows why equality or a strict one-sided bound at the limit cannot be required.",
        )
    lim_val = rng.choice([2, 3, 5])
    return kc_spec(
        stem_zh=rf"已知 $\lim_{{x\to x_0}} f(x) = {lim_val} > 0$，关于极限四则运算与局部保号性，下列判断正确的是：",
        stem_en=rf"Given $\lim_{{x\to x_0}} f(x) = {lim_val} > 0$, which statement about limit arithmetic and local sign preservation holds?",
        correct_zh=r"存在 $x_0$ 的某去心邻域内恒有 $f(x) > 0$；对一般函数 $u,v$，若仅知 $\lim [u(x)+v(x)]$ 存在而 $\lim u(x),\lim v(x)$ 未必存在，不可随意拆成和",
        correct_en=r"$f(x) > 0$ on some punctured neighborhood of $x_0$; for arbitrary $u,v$, splitting $\lim[u(x)+v(x)]$ requires both $\lim u(x)$ and $\lim v(x)$ to exist",
        distractors_zh=[
            r"对一般函数 $u,v$，只要 $\lim [u(x)+v(x)]$ 存在，则 $\lim u(x)$ 与 $\lim v(x)$ 各自必存在",
            r"对一般函数 $u$，若在 $x_0$ 去心邻域内 $u(x) > 0$ 且 $\lim u(x)$ 存在，则极限值保持严格大于 $0$",
            r"对一般函数 $u,v$，当 $\lim v(x) = 0$ 时，极限 $\lim [u(x)/v(x)]$ 均不存在",
        ],
        distractors_en=[
            r"For arbitrary $u,v$, whenever $\lim [u(x)+v(x)]$ exists, both $\lim u(x)$ and $\lim v(x)$ must exist individually",
            r"For arbitrary $u$, if $u(x) > 0$ near $x_0$ and $\lim u(x)$ exists, then $\lim u(x) > 0$ strictly",
            r"For arbitrary $u,v$, if $\lim v(x) = 0$, then $\lim [u(x)/v(x)]$ does not exist",
        ],
        misc_codes=(
            "uc_limit_arith_exist_req",
            "uc_eps_delta_quantifier",
            "uc_squeeze_mono_bound_miss",
        ),
        explanation_zh=rf"由极限局部保号性，$\lim f(x)={lim_val}>0$ 可推在某去心邻域内 $f(x)>0$（对一般函数 $u$，逆向仅能推 $\lim u(x)\ge 0$）；极限四则拆分要求两分项极限分别存在，且 $0/0$ 型商极限也可能存在。",
        explanation_en=r"Local sign preservation guarantees $f(x) > 0$ on a punctured neighborhood; conversely $u(x) > 0$ only implies $\lim u(x) \ge 0$, limit arithmetic requires each sublimit to exist, and $0/0$ quotients can still converge.",
        steps_zh=(
            rf"第1步（应用局部保号性）：因为 $\lim f(x) = {lim_val} > 0$，取 $\varepsilon = {lim_val}/2$ 即得某去心邻域内 $f(x) > {lim_val}/2 > 0$。",
            r"第2步（验极限四则前提）：对一般函数 $u,v$，四则运算法则仅当 $\lim u(x)$ 与 $\lim v(x)$ 都存在（且商的分母极限非零）时才可拆。",
            r"第3步（排除常见反例）：$u(x)=(x-x_0)^2>0\ (x\neq x_0)$ 极限为 $0$，且 $u(x)=v(x)=x-x_0$ 时 $\lim[u(x)/v(x)]=1$，排除其余错误论断。",
        ),
    )


def _uc_m3_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4, 5))
        b = rng.choice((1, 2))
        c = 2 * a
        answers = (
            rf"${c} x e^{{{a} x^2-{b}}}$",
            rf"$e^{{{a} x^2-{b}}}$",
            rf"${a} x e^{{{a} x^2-{b}}}$",
            rf"$({a} x^2-{b})e^{{{a} x^2-{b}-1}}$",
        )
        return kc_spec(
            stem_zh=rf"求 $y=e^{{{a} x^2-{b}}}$ 的导数。",
            stem_en=rf"Differentiate $y=e^{{{a} x^2-{b}}}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "chain_rule_missing_inner",
                "coefficient_dropped",
                "uc_log_diff_power_exp_mix",
            ),
            explanation_zh=rf"设 $u={a} x^2-{b}$，由 $(e^u)'=e^u u'$ 和 $u'={c} x$ 得解。",
            explanation_en=rf"Put $u={a} x^2-{b}$. Use $(e^u)'=e^u u'$ with $u'={c} x$.",
        )
    k = rng.choice([2, 3, 4, 5])
    a = rng.choice([1, 2])
    return kc_spec(
        stem_zh=rf"利用复合函数链式法则，求函数 $f(x) = e^{{{k}x + {a}}}$ 的导数 $f'(x)$：",
        stem_en=rf"Differentiate the composite function $f(x) = e^{{{k}x + {a}}}$ using the chain rule:",
        correct_zh=rf"${k}e^{{{k}x + {a}}}$",
        correct_en=rf"${k}e^{{{k}x + {a}}}$",
        distractors_zh=[
            rf"$e^{{{k}x + {a}}}$",
            rf"$-{k}e^{{{k}x + {a}}}$",
            rf"$({k}x + {a})e^{{{k}x + {a} - 1}}$",
        ],
        distractors_en=[
            rf"$e^{{{k}x + {a}}}$",
            rf"$-{k}e^{{{k}x + {a}}}$",
            rf"$({k}x + {a})e^{{{k}x + {a} - 1}}$",
        ],
        misc_codes=(
            "chain_rule_missing_inner",
            "uc_quotient_rule_sign_denom",
            "coefficient_dropped",
        ),
        explanation_zh=rf"令外层 $e^u$、内层 $u = {k}x + {a}$，由链式法则 $[e^u]' \cdot u' = e^{{{k}x + {a}}} \cdot {k} = {k}e^{{{k}x + {a}}}$，不可漏乘内层导数 ${k}$。",
        explanation_en=rf"By the chain rule, $(e^{{{k}x+{a}}})' = e^{{{k}x+{a}}} \cdot ({k}x+{a})' = {k}e^{{{k}x+{a}}}$.",
        steps_zh=(
            rf"第1步（拆外层与内层）：设 $y = e^u$，内层 $u(x) = {k}x + {a}$。",
            rf"第2步（补乘内层导数）：$f'(x) = e^u \cdot u'(x) = e^{{{k}x + {a}}} \cdot {k}$。",
            rf"第3步（整理核验）：整理得 $f'(x) = {k}e^{{{k}x + {a}}}$。",
        ),
    )


def _uc_m3_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((3, 5, 7))
        answers = (rf"$({a}-x)e^{{-x}}$", "$(1-x)e^{-x}$", "$-xe^{-x}$", rf"$(x+{a})e^{{-x}}$")
        return kc_spec(
            stem_zh=rf"求 $xe^{{-x}}$ 的 ${a}$ 阶导数。",
            stem_en=rf"Find the derivative of order ${a}$ of $xe^{{-x}}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("uc_leibniz_binom_miss", "coefficient_dropped", "chain_rule_missing_inner"),
            explanation_zh=rf"莱布尼茨公式中只有 $x$ 不求导或求一次导两项非零，阶数为奇数，故得 $-xe^{{-x}}+{a} e^{{-x}}$。",
            explanation_en=rf"In the product formula only zero or one derivative can hit $x$. The order is odd, giving $-xe^{{-x}}+{a} e^{{-x}}$.",
        )
    # (x^2 * e^x)^(n) at general n >= 2 using Leibniz rule:
    # C(n,0) x^2 e^x + C(n,1) (2x) e^x + C(n,2) (2) e^x = (x^2 + 2nx + n(n-1)) e^x
    n = rng.choice([4, 5, 6])
    c1 = 2 * n
    c0 = n * (n - 1)
    return kc_spec(
        stem_zh=rf"应用莱布尼茨高阶导数公式，求乘积函数 $y = x^2 e^x$ 的 ${n}$ 阶导数 $y^{{({n})}}$：",
        stem_en=rf"Using the Leibniz formula, find the ${n}$-th derivative $y^{{({n})}}$ of $y = x^2 e^x$:",
        correct_zh=rf"$(x^2 + {c1}x + {c0})e^x$",
        correct_en=rf"$(x^2 + {c1}x + {c0})e^x$",
        distractors_zh=[
            r"$(x^2 + 2x + 2)e^x$",
            rf"$(x^2 + {2}x + {c0 // 2})e^x$",
            rf"$(x^2 + {c1}x + {n * n})e^x$",
        ],
        distractors_en=[
            r"$(x^2 + 2x + 2)e^x$",
            rf"$(x^2 + {2}x + {c0 // 2})e^x$",
            rf"$(x^2 + {c1}x + {n * n})e^x$",
        ],
        misc_codes=("uc_leibniz_binom_miss", "chain_rule_missing_inner", "coefficient_dropped"),
        explanation_zh=rf"由莱布尼茨公式 $(uv)^{{({n})}} = \sum_{{k=0}}^{{{n}}} \binom{{{n}}}{{k}} u^{{(k)}} v^{{({n}-k)}}$，取 $u=x^2$（$k\ge 3$ 导数为 $0$），得 $e^x\left[x^2 + {n}(2x) + \frac{{{n}({n}-1)}}{{2}}(2)\right] = (x^2 + {c1}x + {c0})e^x$。",
        explanation_en=rf"Leibniz rule gives $\binom{{{n}}}{{0}}x^2 e^x + \binom{{{n}}}{{1}}(2x)e^x + \binom{{{n}}}{{2}}(2)e^x = (x^2 + {c1}x + {c0})e^x$.",
        steps_zh=(
            r"第1步（选截断因子）：令 $u = x^2, v = e^x$，因 $(x^2)^{(k)} = 0\ (k\ge 3)$，莱布尼茨公式只剩前 3 项。",
            rf"第2步（代入组合数）：$\binom{{{n}}}{{0}}x^2 e^x + \binom{{{n}}}{{1}}(2x)e^x + \binom{{{n}}}{{2}}\cdot 2 e^x$。",
            rf"第3步（合并系数）：得 $(x^2 + {c1}x + {c0})e^x$。",
        ),
    )


def _uc_m4_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        answers = (
            rf"$e^\xi(x-{a})^3/6$",
            r"$e^\xi x^3/6$",
            rf"$e^\xi(x-{a})^2/2$",
            rf"$e^\xi(x-{a})^3/3$",
        )
        return kc_spec(
            stem_zh=rf"求 $e^x$ 在 $x_0={a}$ 的二阶泰勒多项式所对应的拉格朗日余项，其中 $\xi$ 介于 ${a}$ 与 $x$ 之间。",
            stem_en=rf"Which Lagrange remainder follows the quadratic Taylor polynomial of $e^x$ centered at ${a}$, with $\xi$ between ${a}$ and $x$?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_taylor_center_shift_err",
                "uc_taylor_remainder_order",
                "coefficient_dropped",
            ),
            explanation_zh=rf"三阶导数为 $e^\xi$，位移为 $x-{a}$，分母是 $3!=6$。",
            explanation_en=rf"Use the third derivative $e^\xi$, displacement $x-{a}$ and denominator $3!=6$.",
        )
    # Taylor polynomial of ln(1+x) or e^x Lagrange remainder at order n
    n = rng.choice([2, 3, 4])
    denom = 1
    for i in range(1, n + 2):
        denom *= i
    return kc_spec(
        stem_zh=rf"函数 $f(x) = e^x$ 在 $x_0 = 0$ 处展开到 ${n}$ 阶泰勒多项式后，其拉格朗日型余项 $R_{{{n}}}(x)$（其中 $\xi$ 介于 $0$ 与 $x$ 之间）为：",
        stem_en=rf"For the order-${n}$ Taylor expansion of $f(x) = e^x$ at $x_0 = 0$, what is the Lagrange remainder $R_{{{n}}}(x)$ ($\xi$ between $0$ and $x$)?",
        correct_zh=rf"$\frac{{e^\xi}}{{{denom}}} x^{{{n + 1}}}$",
        correct_en=rf"$\frac{{e^\xi}}{{{denom}}} x^{{{n + 1}}}$",
        distractors_zh=[
            rf"$\frac{{e^\xi}}{{{denom // (n + 1)}}} x^{{{n}}}$",
            rf"$\frac{{e^\xi}}{{{n + 1}}} x^{{{n + 1}}}$",
            rf"$\frac{{e^\xi}}{{{denom // (n + 1)}}} x^{{{n + 1}}}$",
        ],
        distractors_en=[
            rf"$\frac{{e^\xi}}{{{denom // (n + 1)}}} x^{{{n}}}$",
            rf"$\frac{{e^\xi}}{{{n + 1}}} x^{{{n + 1}}}$",
            rf"$\frac{{e^\xi}}{{{denom // (n + 1)}}} x^{{{n + 1}}}$",
        ],
        misc_codes=("uc_taylor_remainder_order", "uc_leibniz_binom_miss", "coefficient_dropped"),
        explanation_zh=rf"$n$ 阶泰勒公式的拉格朗日余项为 $R_n(x) = \frac{{f^{{(n+1)}}(\xi)}}{{(n+1)!}}(x-x_0)^{{n+1}}$。此处 $n={n}$，$(n+1)! = {n + 1}! = {denom}$，故 $R_{{{n}}}(x) = \frac{{e^\xi}}{{{denom}}}x^{{{n + 1}}}$。",
        explanation_en=rf"Lagrange remainder at order $n={n}$ is $\frac{{f^{{({n + 1})}}(\xi)}}{{({n + 1})!}}x^{{{n + 1}}} = \frac{{e^\xi}}{{{denom}}}x^{{{n + 1}}}$.",
        steps_zh=(
            r"第1步（写出通式）：$n$ 阶展开的拉格朗日余项含 $(n+1)$ 阶导数与 $(n+1)!$ 分母。",
            rf"第2步（代入 $n={n}$）：$f^{{({n + 1})}}(\xi) = e^\xi$，且 $({n + 1})! = {denom}$。",
            rf"第3步（组合校验）：$R_{{{n}}}(x) = \frac{{e^\xi}}{{{denom}}} x^{{{n + 1}}}$。",
        ),
    )


def _uc_m5_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        answers = (
            rf"$-{a}\cot(x/2)+C$",
            rf"${a}\cot(x/2)+C$",
            rf"$-{a}\cot(x)+C$",
            rf"${a}\tan(x/2)+C$",
        )
        return kc_spec(
            stem_zh=rf"令 $t=\tan(x/2)$，在 $0<x<\pi$ 上求 $\int\frac{{{a}\,dx}}{{1-\cos x}}$。",
            stem_en=rf"Use $t=\tan(x/2)$ to find $\int\frac{{{a}\,dx}}{{1-\cos x}}$ on $0<x<\pi$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("coefficient_dropped", "uc_trig_subst_back_var", "trig_function_swap"),
            explanation_zh=rf"$1-\cos x=2t^2/(1+t^2)$，化为 $\int {a} t^{{-2}}\,dt=-{a}/t+C$，回代即得。",
            explanation_en=rf"Since $1-\cos x=2t^2/(1+t^2)$, integrate ${a} t^{{-2}}$ to obtain $-{a}/t+C$ and substitute back.",
        )
    return kc_spec(
        stem_zh=r"使用三角有理式万能代换 $t = \tan\frac{x}{2}$（$x \in (-\pi, \pi)$）化简不定积分 $\int \frac{dx}{1 + \cos x}$ 时，哪项给出了正确的代换并把积分结果写回 $x$？",
        stem_en=r"Using the Weierstrass substitution $t = \tan(x/2)$ in $\int \frac{dx}{1 + \cos x}$, which substitution and final result in $x$ are correct for $-\pi<x<\pi$?",
        correct_zh=r"$\cos x = \frac{1 - t^2}{1 + t^2},\; dx = \frac{2\,dt}{1 + t^2}$，积分化为 $\int dt = \tan\frac{x}{2} + C$",
        correct_en=r"$\cos x = \frac{1 - t^2}{1 + t^2},\; dx = \frac{2\,dt}{1 + t^2}$, yielding $\tan(x/2) + C$",
        distractors_zh=[
            r"$\cos x = \frac{1 - t^2}{1 + t^2},\; dx = \frac{dt}{1 + t^2}$，积分化为 $\frac{1}{2}\tan\frac{x}{2} + C$",
            r"$\cos x = \frac{2t}{1 + t^2},\; dx = \frac{2\,dt}{1 + t^2}\ \Rightarrow -2/(1+\tan(x/2))+C$",
            r"$\cos x = \frac{1 - t^2}{1 + t^2},\; dx = \frac{2\,dt}{1 + t^2}$，回代为 $\tan x+C$",
        ],
        distractors_en=[
            r"$\cos x = \frac{1 - t^2}{1 + t^2},\; dx = \frac{dt}{1 + t^2}$, yielding $\tan(x/2)/2+C$",
            r"$\cos x = \frac{2t}{1 + t^2},\; dx = \frac{2\,dt}{1 + t^2}\ \Rightarrow -2/(1+\tan(x/2))+C$",
            r"$\cos x = \frac{1 - t^2}{1 + t^2},\; dx = \frac{2\,dt}{1 + t^2}$, yielding $\tan x+C$",
        ],
        misc_codes=("uc_trig_subst_back_var", "uc_partial_frac_deg_err", "coefficient_dropped"),
        explanation_zh=r"由 $t = \tan\frac{x}{2}$ 得 $x = 2\arctan t \implies dx = \frac{2\,dt}{1+t^2}$、$\cos x = \frac{1-t^2}{1+t^2}$；代入得 $\int \frac{2\,dt/(1+t^2)}{2/(1+t^2)} = \int dt = t + C = \tan\frac{x}{2} + C$。",
        explanation_en=r"$x = 2\arctan t \implies dx = \frac{2\,dt}{1+t^2}$ and $\cos x = \frac{1-t^2}{1+t^2}$; simplifying yields $\int dt = \tan(x/2) + C$.",
        steps_zh=(
            r"第1步（写出万能替换公式）：$\sin x = \frac{2t}{1+t^2}$，$\cos x = \frac{1-t^2}{1+t^2}$，$dx = \frac{2\,dt}{1+t^2}$。",
            r"第2步（化简被积式）：$1 + \cos x = \frac{2}{1+t^2}$，分子分母消去 $\frac{2}{1+t^2}$ 得 $\int 1\,dt = t + C$。",
            r"第3步（回代原变量）：将 $t = \tan\frac{x}{2}$ 回代得 $\tan\frac{x}{2} + C$。",
        ),
    )


def _uc_m5_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = a * a
        answers = (
            rf"$\arctan({a} x)+C$",
            rf"$\ln(1+{b} x^2)+C$",
            rf"$\arctan({a} x)/{a}+C$",
            rf"$\arctan({a} x)$",
        )
        return kc_spec(
            stem_zh=rf"求 $\int\frac{{{a}\,dx}}{{1+{b} x^2}}$ 的完整原函数族。",
            stem_en=rf"Find the full family of antiderivatives for ${a}/(1+{b} x^2)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_integral_table_arctan_ln",
                "coefficient_dropped",
                "uc_indef_const_c_missing",
            ),
            explanation_zh=rf"复合求导得 $(\arctan({a} x))'={a}/(1+{b} x^2)$，再补任意常数。",
            explanation_en=rf"The chain rule gives $(\arctan({a} x))'={a}/(1+{b} x^2)$. Add an arbitrary constant.",
        )
    k = rng.choice([2, 3, 5])
    # Verify derivative of candidate antiderivative of 1/(x^2 + k^2)
    return kc_spec(
        stem_zh=rf"利用积分表并通过求导逆向验算，验证不定积分 $\int \frac{{dx}}{{x^2 + {k * k}}}$ 的正确原函数族是：",
        stem_en=rf"Verify by differentiating back which antiderivative family matches $\int \frac{{dx}}{{x^2 + {k * k}}}$:",
        correct_zh=rf"$\frac{{1}}{{{k}}}\arctan\frac{{x}}{{{k}}} + C$",
        correct_en=rf"$\frac{{1}}{{{k}}}\arctan\frac{{x}}{{{k}}} + C$",
        distractors_zh=[
            rf"$\arctan\frac{{x}}{{{k}}} + C$",
            rf"$\frac{{1}}{{{k}}}\arctan\frac{{x}}{{{k}}}$",
            rf"$\frac{{1}}{{{2 * k}}}\ln\left|\frac{{x - {k}}}{{x + {k}}}\right| + C$",
        ],
        distractors_en=[
            rf"$\arctan\frac{{x}}{{{k}}} + C$",
            rf"$\frac{{1}}{{{k}}}\arctan\frac{{x}}{{{k}}}$",
            rf"$\frac{{1}}{{{2 * k}}}\ln\left|\frac{{x - {k}}}{{x + {k}}}\right| + C$",
        ],
        misc_codes=("coefficient_dropped", "uc_indef_const_c_missing", "chain_rule_missing_inner"),
        explanation_zh=rf"对 $\frac{{1}}{{{k}}}\arctan\frac{{x}}{{{k}}} + C$ 求导得 $\frac{{1}}{{{k}}}\cdot\frac{{1}}{{1+(x/{k})^2}}\cdot\frac{{1}}{{{k}}} = \frac{{1}}{{x^2+{k * k}}}$，恰好还原被积函数；注意系数 $\frac{{1}}{{{k}}}$ 与常数 $+C$ 缺一不可。",
        explanation_en=rf"Differentiating $\frac{{1}}{{{k}}}\arctan(x/{k}) + C$ gives $\frac{{1}}{{{k}^2 + x^2}}$; keep both $\frac{{1}}{{{k}}}$ and $+C$.",
        steps_zh=(
            rf"第1步（套用积分表结构）：$\int \frac{{dx}}{{x^2 + a^2}} = \frac{{1}}{{a}}\arctan\frac{{x}}{{a}} + C$（此处 $a = {k}$）。",
            rf"第2步（求导逆向验算）：$\left(\frac{{1}}{{{k}}}\arctan\frac{{x}}{{{k}}}\right)' = \frac{{1}}{{{k}}}\cdot\frac{{1}}{{1+(x/{k})^2}}\cdot\frac{{1}}{{{k}}} = \frac{{1}}{{x^2 + {k * k}}}$。",
            r"第3步（检查常数 $+C$）：不定积分必须附带任意常数 $+C$。",
        ),
    )


def _uc_m6_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((3, 5, 7))
        b = a * (2 + a)
        answers = (rf"${b}/2$", "$3/2$", rf"${a}^2/2$", rf"$-{b}/2$")
        return kc_spec(
            stem_zh=rf"求 $\lim_{{n\to\infty}}\frac{{{a}}}n\sum_{{i=1}}^n(1+{a} i/n)$。",
            stem_en=rf"Evaluate $\lim_{{n\to\infty}}\frac{{{a}}}n\sum_{{i=1}}^n(1+{a} i/n)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_riemann_sum_dx_range",
                "coefficient_dropped",
                "uc_defint_signed_area_mix",
            ),
            explanation_zh=rf"步长为 ${a}/n$，在 $[1,1+{a}]$ 上取右端点，得到 $\int_1^{{1+{a}}}x\,dx={b}/2$。",
            explanation_en=rf"These are right endpoint sums with width ${a}/n$ giving $\int_1^{{1+{a}}}x\,dx={b}/2$.",
        )
    b = rng.choice([2, 3, 4])
    return kc_spec(
        stem_zh=rf"根据定积分的黎曼和定义，极限 $\lim_{{n\to\infty}} \frac{{{b}}}{{n}} \sum_{{i=1}}^{{n}} \left(\frac{{{b}i}}{{n}}\right)^2$ 对应的定积分及数值分别是：",
        stem_en=rf"By the Riemann sum definition, express and evaluate $\lim_{{n\to\infty}} \frac{{{b}}}{{n}} \sum_{{i=1}}^{{n}} \left(\frac{{{b}i}}{{n}}\right)^2$:",
        correct_zh=rf"$\int_0^{{{b}}} x^2\,dx = {fmt_frac(Fraction(b**3, 3))}$",
        correct_en=rf"$\int_0^{{{b}}} x^2\,dx = {fmt_frac(Fraction(b**3, 3))}$",
        distractors_zh=[
            r"$\int_0^1 x^2\,dx = \frac{1}{3}$",
            rf"$\int_0^{{{b}}} x^2\,dx = {b**3}$",
            rf"$\int_0^{{{b}}} x\,dx = {fmt_frac(Fraction(b * b, 2))}$",
        ],
        distractors_en=[
            r"$\int_0^1 x^2\,dx = \frac{1}{3}$",
            rf"$\int_0^{{{b}}} x^2\,dx = {b**3}$",
            rf"$\int_0^{{{b}}} x\,dx = {fmt_frac(Fraction(b * b, 2))}$",
        ],
        misc_codes=(
            "uc_defint_sym_wallis_err",
            "integral_bounds_not_updated",
            "coefficient_dropped",
        ),
        explanation_zh=rf"区间 $[0, {b}]$ 等分为 $n$ 份，步长 $\Delta x = \frac{{{b}}}{{n}}$，右端点 $x_i = \frac{{{b}i}}{{n}}$，故和式极限即为 $\int_0^{{{b}}} x^2\,dx = \left[\frac{{x^3}}{{3}}\right]_0^{{{b}}} = {fmt_frac(Fraction(b**3, 3))}$。",
        explanation_en=rf"With $\Delta x = {b}/n$ and $x_i = {b}i/n$ over $[0, {b}]$, the limit equals $\int_0^{{{b}}} x^2\,dx = {fmt_frac(Fraction(b**3, 3))}$.",
        steps_zh=(
            rf"第1步（识别区间与步长）：$\Delta x = \frac{{{b}}}{{n}}$、样本点 $x_i = \frac{{{b}i}}{{n}}$ 对应区间 $[0, {b}]$。",
            rf"第2步（还原被积函数）：和式 $\sum f(x_i)\Delta x$ 对应 $\int_0^{{{b}}} x^2\,dx$。",
            rf"第3步（计算面积定积分）：$\left.\frac{{x^3}}{{3}}\right|_0^{{{b}}} = {fmt_frac(Fraction(b**3, 3))}$。",
        ),
    )


def _uc_m7_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4, 5))
        b = 2 * a
        answers = ("$40$", r"$36$", "$100$", "$20$")
        return kc_spec(
            stem_zh=rf"设 $T'=-k(T-20)$、$k>0$，$T(0)=100$ 且 $T({a})=60$，求 $T({b})$。",
            stem_en=rf"If $T'=-k(T-20)$ with $k>0$, $T(0)=100$ and $T({a})=60$, find $T({b})$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_ode_homog_only",
                "uc_ode_linear_int_factor_sign",
                "coefficient_dropped",
            ),
            explanation_zh=rf"温差 $T-20$ 按指数衰减，每过 ${a}$ 个时间单位减半，两次后温差为 $20$。",
            explanation_en=rf"The excess $T-20$ decays exponentially and halves every ${a}$ time units. After two such intervals the excess is $20$.",
        )
    y0 = rng.choice([100, 200])
    half_t = rng.choice([3, 5])
    # y(t) = y0 * (1/2)^(t/half_t); at t = 2*half_t -> y0 / 4
    y_after = y0 // 4
    return kc_spec(
        stem_zh=rf"某物理量的变化率满足微分方程建模 $\frac{{dy}}{{dt}} = -k y$（$k > 0$，指数衰减模型）。若初始值 $y(0) = {y0}$，经过 $t = {half_t}$ 时衰减为 ${y0 // 2}$，则当 $t = {2 * half_t}$ 时 $y$ 的值为：",
        stem_en=rf"A quantity obeys $\frac{{dy}}{{dt}} = -ky$ ($k>0$) with $y(0)={y0}$ and $y({half_t})={y0 // 2}$. Find $y({2 * half_t})$:",
        correct_zh=rf"${y_after}$",
        correct_en=rf"${y_after}$",
        distractors_zh=[r"$0$", rf"${y0}/3$", rf"${y0}/8$"],
        distractors_en=[r"$0$", rf"${y0}/3$", rf"${y0}/8$"],
        misc_codes=("uc_ode_homog_only", "uc_ode_char_root_mult", "uc_indef_const_c_missing"),
        explanation_zh=rf"分离变量解得 $y(t) = {y0}e^{{-kt}}$；由 $y({half_t}) = {y0 // 2}$ 得 $e^{{-k\cdot {half_t}}} = \frac{{1}}{{2}}$，故 $y({2 * half_t}) = {y0}\left(\frac{{1}}{{2}}\right)^2 = {y_after}$。",
        explanation_en=rf"Solving $\frac{{dy}}{{dt}} = -ky$ gives $y(t) = {y0}e^{{-kt}}$; $e^{{-{half_t}k}} = 1/2$ implies $y({2 * half_t}) = {y_after}$.",
        steps_zh=(
            r"第1步（求解指数模型）：由 $\frac{dy}{dt}=-ky$ 分离变量积分得 $y(t) = C e^{-kt}$。",
            rf"第2步（代入初值与半衰期）：$y(0)={y0} \implies C={y0}$；$y({half_t})={y0 // 2} \implies e^{{-{half_t}k}} = \frac{{1}}{{2}}$。",
            rf"第3步（计算目标时刻）：$y({2 * half_t}) = {y0}(e^{{-{half_t}k}})^2 = {y0}\times \frac{{1}}{{4}} = {y_after}$。",
        ),
    )


def _uc_m8_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        answers = (rf"${a} v-u$", rf"${a} v$", "$-u$", "$v-u$")
        return kc_spec(
            stem_zh=rf"令 $z=uv,\ u=x+{a} y,\ v=x-y$。求 $z_y$。",
            stem_en=rf"Let $z=uv,\ u=x+{a} y,\ v=x-y$. Find $z_y$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_multivar_chain_2nd_deriv",
                "uc_partial_var_not_fixed",
                "chain_rule_missing_inner",
            ),
            explanation_zh=rf"对 $y$ 求偏导，两条路径贡献分别为 $v\cdot {a}$ 和 $u\cdot(-1)$。",
            explanation_en=rf"For differentiation with respect to $y$, the two branches contribute $v\cdot {a}$ and $u\cdot(-1)$.",
        )
    a = rng.choice([2, 3, 4])
    # z = u*v, u = x + a*y, v = x - y -> dz/dx = dz/du * 1 + dz/dv * 1 = v + u = 2x + (a-1)y
    return kc_spec(
        stem_zh=rf"设二元复合函数 $z = u v$，其中中间变量 $u = x + {a}y$、$v = x - y$，按多元链式求导树状图，偏导数 $\frac{{\partial z}}{{\partial x}}$ 等于：",
        stem_en=rf"Let $z = uv$ with $u = x + {a}y$ and $v = x - y$. Using the multivariable chain rule, find $\frac{{\partial z}}{{\partial x}}$:",
        correct_zh=rf"$2x + {a - 1}y$" if a != 2 else "$2x + y$",
        correct_en=rf"$2x + {a - 1}y$" if a != 2 else "$2x + y$",
        distractors_zh=[
            r"$x - y$",
            rf"$x + {a}y$",
            rf"$2x + {a + 1}y$",
        ],
        distractors_en=[
            r"$x - y$",
            rf"$x + {a}y$",
            rf"$2x + {a + 1}y$",
        ],
        misc_codes=(
            "uc_partial_var_not_fixed",
            "chain_rule_missing_inner",
            "uc_multivar_limit_path",
        ),
        explanation_zh=rf"树状图两条路径相加：$\frac{{\partial z}}{{\partial x}} = \frac{{\partial z}}{{\partial u}}\frac{{\partial u}}{{\partial x}} + \frac{{\partial z}}{{\partial v}}\frac{{\partial v}}{{\partial x}} = v\cdot 1 + u\cdot 1 = (x-y) + (x+{a}y) = 2x + {a - 1}y$。",
        explanation_en=rf"Sum both branches: $\frac{{\partial z}}{{\partial u}}\frac{{\partial u}}{{\partial x}} + \frac{{\partial z}}{{\partial v}}\frac{{\partial v}}{{\partial x}} = v + u = 2x + {a - 1}y$.",
        steps_zh=(
            r"第1步（画分支树状图）：$z$ 通过 $u$ 和 $v$ 两条支路依赖 $x$。",
            rf"第2步（按枝乘再相加）：$\frac{{\partial z}}{{\partial x}} = v\cdot \frac{{\partial u}}{{\partial x}} + u\cdot \frac{{\partial v}}{{\partial x}} = (x-y)\cdot 1 + (x+{a}y)\cdot 1$。",
            rf"第3步（合并同类项）：化简得 $2x + {a - 1}y$。",
        ),
    )


def _uc_m9_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = a * a
        answers = (
            r"$\rho^2\cos\lambda$",
            r"$\rho^2\sin\lambda$",
            r"$\rho\cos\lambda$",
            rf"${b}\cos\lambda$",
        )
        return kc_spec(
            stem_zh=rf"在半径为 ${a}$ 的球内，若纬度 $\lambda\in[-\pi/2,\pi/2]$ 从赤道面量起，$z=\rho\sin\lambda$，球坐标体积元的雅可比绝对值是什么？",
            stem_en=rf"In a ball of radius ${a}$, latitude $\lambda\in[-\pi/2,\pi/2]$ is measured from the equator so $z=\rho\sin\lambda$. What is the absolute spherical Jacobian?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "uc_triple_cyl_sph_jacobian",
                "uc_double_int_polar_r",
                "uc_triple_int_proj_slice_err",
            ),
            explanation_zh=r"余纬 $\varphi=\pi/2-\lambda$，且 $|d\varphi/d\lambda|=1$。将 $\sin\varphi$ 换为 $\cos\lambda$。",
            explanation_en=r"Colatitude is $\varphi=\pi/2-\lambda$ with absolute derivative one. Thus $\sin\varphi=\cos\lambda$.",
        )
    r = rng.choice([2, 3])
    # Volume or integral in spherical coords: dV = rho^2 sin(phi) d rho d phi d theta
    # Integrate f = 1 over sphere of radius r -> 4/3 pi r^3, or ask Jacobian factor
    return kc_spec(
        stem_zh=rf"在球面坐标变换 $(x,y,z) = (\rho\sin\varphi\cos\theta,\, \rho\sin\varphi\sin\theta,\, \rho\cos\varphi)$ 下，计算半径为 $R = {r}$ 的球体三重积分 $\iiint_\Omega f\,dV$ 时，含雅可比因子的体积微元 $dV$ 是哪一项？",
        stem_en=rf"In spherical coordinates $(x,y,z)=(\rho\sin\varphi\cos\theta, \rho\sin\varphi\sin\theta, \rho\cos\varphi)$ on a ball of radius $R={r}$, what is the volume element $dV$?",
        correct_zh=r"$\rho^2\sin\varphi\,d\rho\,d\varphi\,d\theta$（其中 $\varphi \in [0, \pi]$）",
        correct_en=r"$\rho^2\sin\varphi\,d\rho\,d\varphi\,d\theta$ with $\varphi \in [0, \pi]$",
        distractors_zh=[
            r"$\rho\,d\rho\,d\varphi\,d\theta$",
            r"$\rho^2\,d\rho\,d\varphi\,d\theta$",
            r"$\rho^2\cos\varphi\,d\rho\,d\varphi\,d\theta$（且 $\varphi \in [0, 2\pi]$）",
        ],
        distractors_en=[
            r"$\rho\,d\rho\,d\varphi\,d\theta$",
            r"$\rho^2\,d\rho\,d\varphi\,d\theta$",
            r"$\rho^2\cos\varphi\,d\rho\,d\varphi\,d\theta$ with $\varphi \in [0, 2\pi]$",
        ],
        misc_codes=(
            "uc_double_int_polar_r",
            "uc_line_surf_orient_miss",
            "integral_bounds_not_updated",
        ),
        explanation_zh=rf"柱面坐标微元为 $r\,dr\,d\theta\,dz$；球面坐标雅可比行列式绝对值为 $\rho^2\sin\varphi$（极角 $\varphi\in[0,\pi]$ 保证 $\sin\varphi\ge 0$），在 $\rho\in[0,{r}]$ 上积分 $1$ 恰好得 $\frac{{4}}{{3}}\pi {r}^3$。",
        explanation_en=rf"The spherical Jacobian is $\rho^2\sin\varphi$ with $\varphi\in[0,\pi]$ and $\theta\in[0,2\pi]$, giving ball volume $\frac{{4}}{{3}}\pi {r}^3$.",
        steps_zh=(
            r"第1步（区分柱面与球面坐标）：柱面微元为 $r\,dr\,d\theta\,dz$，球面微元来自三正交弧元乘积。",
            r"第2步（算雅可比因子）：沿 $\rho$ 方向为 $d\rho$，沿 $\varphi$ 为 $\rho\,d\varphi$，沿 $\theta$ 为 $\rho\sin\varphi\,d\theta$，相乘得 $\rho^2\sin\varphi\,d\rho\,d\varphi\,d\theta$。",
            rf"第3步（定角度范围检验）：$\varphi \in [0,\pi],\, \theta \in [0,2\pi],\, \rho \in [0,{r}]$。",
        ),
    )


def _uc_m10_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((5, 7, 11, 13))
        b = rng.choice((3, 4))
        c = b * b
        d = a * (2 * b - 1)
        answers = (rf"${a}/{b}$", rf"${a}$", rf"${a}/{c}$", rf"${d}/{b}$")
        return kc_spec(
            stem_zh=rf"设级数自第 $1$ 项起的部分和为 $S_n={a}(1-{b}^{{-n}})$，求从第 $2$ 项起的无穷和。",
            stem_en=rf"A series has partial sums $S_n={a}(1-{b}^{{-n}})$ starting at index $1$. Find the infinite sum starting at index $2$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("uc_series_tail_ops_err", "uc_series_nth_test_rev", "coefficient_dropped"),
            explanation_zh=rf"部分和趋于 ${a}$。去掉第一项 ${a}(1-1/{b})$ 后，余下的和为 ${a}/{b}$。",
            explanation_en=rf"Subtract the first term ${a}(1-1/{b})$ from the limit ${a}$ to get ${a}/{b}$.",
        )
    # Partial sum S_n = a * n / (n + b) -> converges to a
    a = rng.choice([3, 4, 5, 7])
    b = rng.choice([1, 2])
    return kc_spec(
        stem_zh=rf"已知常数项级数 $\sum_{{n=1}}^{{\infty}} u_n$ 的前 $n$ 项部分和数列为 $S_n = \frac{{{a}n}}{{n + {b}}}$，则由级数收敛定义，该级数的敛散性与和分别为：",
        stem_en=rf"A constant-term series $\sum_{{n=1}}^\infty u_n$ has $n$-th partial sum $S_n = \frac{{{a}n}}{{n + {b}}}$. Determine convergence and sum:",
        correct_zh=rf"收敛，且级数和为 ${a}$",
        correct_en=rf"Converges with sum ${a}$",
        distractors_zh=[
            rf"收敛，且级数和为 ${fmt_frac(Fraction(a, 1 + b))}$",
            r"发散，因为部分和极限不存在",
            r"收敛，且级数和为 $0$",
        ],
        distractors_en=[
            rf"Converges with sum ${fmt_frac(Fraction(a, 1 + b))}$",
            r"Diverges because partial sums have no finite limit",
            r"Converges with sum $0$ because $\lim u_n = 0$",
        ],
        misc_codes=(
            "uc_series_nth_test_rev",
            "uc_squeeze_mono_bound_miss",
            "uc_limit_arith_exist_req",
        ),
        explanation_zh=rf"常数项级数收敛定义为部分和数列极限存在：$\lim_{{n\to\infty}} S_n = \lim_{{n\to\infty}} \frac{{{a}n}}{{n+{b}}} = {a}$，故级数收敛且和等于 ${a}$（不可把 $S_1$ 或 $\lim u_n=0$ 当作级数和）。",
        explanation_en=rf"By definition, $\sum u_n = \lim_{{n\to\infty}} S_n = \lim_{{n\to\infty}} \frac{{{a}n}}{{n+{b}}} = {a}$.",
        steps_zh=(
            r"第1步（明确定义）：级数收敛等价于其部分和数列 $\{S_n\}$ 收敛，级数和即 $\lim_{n\to\infty} S_n$。",
            rf"第2步（求部分和极限）：$\lim_{{n\to\infty}} \frac{{{a}n}}{{n+{b}}} = \lim_{{n\to\infty}} \frac{{{a}}}{{1+{b}/n}} = {a}$。",
            rf"第3步（排除误区）：${fmt_frac(Fraction(a, 1 + b))}$ 只是首项 $u_1=S_1$，非级数总和；级数和为「${a}$」。",
        ),
    )


# ---------------------------------------------------------------------------
# v2 Union (16 flagships ∪ 34 A-tier anchors = 47 Sub-KCs)
# ---------------------------------------------------------------------------


def _uc_u01_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 5])
        s_zh = rf"设 $x_n=({k}n+1)/n$，$a={k}$。关于数列极限 $\varepsilon$-$N$ 定义（$\lim_{{n\to\infty}} \frac{{{k}n+1}}{{n}} = {k}$）中的量词顺序与唯一性、有界性，下列叙述完全严密的是："
        s_en = rf"Let $x_n=({k}n+1)/n$ and $a={k}$. Regarding the $\varepsilon$-$N$ quantifier order, uniqueness, and boundedness for $\lim_{{n\to\infty}} \frac{{{k}n+1}}{{n}} = {k}$:"
        c_zh = r"先任意给定 $\varepsilon > 0$，再存在可依赖于误差的正整数 $N$，使得 $n > N$ 时 $\lvert x_n - a\rvert < \varepsilon$；收敛数列极限唯一且必有界"
        c_en = r"For every $\varepsilon > 0$ there exists $N(\varepsilon)$ so $n > N \implies |x_n - a| < \varepsilon$; limit is unique and sequence is bounded"
        d_zh = [
            r"先存在固定正整数 $N$，再对任意 $\varepsilon > 0$ 满足 $\lvert x_n - a\rvert < \varepsilon$",
            r"有界数列的任意子列必定收敛到同一极限",
            r"若仅对 $\varepsilon = 0.01$ 存在 $N$，即可断定数列唯一收敛于 $a$",
        ]
        d_en = [
            r"There exists a fixed $N$ for every $\varepsilon > 0$ simultaneously",
            r"Every subsequence of a bounded sequence must converge to the same limit",
            r"Satisfying the bound for $\varepsilon = 0.01$ alone guarantees convergence",
        ]
        ex_zh = r"$\varepsilon$-$N$ 语言必须「$\forall\varepsilon>0,\;\exists N(\varepsilon)$」，本例可取任意正整数 $N>1/\varepsilon$；收敛可推唯一性与有界性，反之有界未必收敛。"
        ex_en = r"Quantifier order $\forall \varepsilon > 0, \exists N(\varepsilon)$ is strict; convergence implies uniqueness and boundedness, not the converse."
    else:
        b = rng.choice([3, 4, 7])
        s_zh = rf"考察数列 $a_n = (-1)^n + \frac{{{b}}}{{n}}$ 的有界性与数列极限唯一性，依据 $\varepsilon$-$N$ 定义可得："
        s_en = rf"Analyze boundedness and limit uniqueness of $a_n = (-1)^n + \frac{{{b}}}{{n}}$ via the $\varepsilon$-$N$ definition:"
        c_zh = rf"数列 $\{{a_n\}}$ 有界（$\lvert a_n\rvert \le {b + 1}$），但因奇偶子列分别趋于 $-1$ 与 $+1$ 故发散"
        c_en = rf"$\{{a_n\}}$ is bounded ($|a_n| \le {b + 1}$) yet diverges since even/odd subsequences tend to $+1$ and $-1$"
        d_zh = [
            rf"因为 $\lvert a_n\rvert \le {b + 1}$ 有界，所以数列极限存在且唯一",
            r"奇子列收敛于 $-1$ 就足以保证原数列存在极限 $-1$",
            r"因为数列无界，所以不存在收敛子列",
        ]
        d_en = [
            r"Boundedness implies the sequence converges uniquely",
            r"Convergence of the odd subsequence suffices for overall convergence",
            r"The sequence is unbounded and has no convergent subsequence",
        ]
        ex_zh = r"收敛数列必有界，但有界数列未必收敛；若两个子列收敛到不同极限，则由极限唯一性知原数列发散。"
        ex_en = r"Boundedness is necessary but not sufficient for convergence; two subsequences with distinct limits force divergence."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_eps_delta_quantifier",
            "uc_seq_subseq_conv_err",
            "uc_squeeze_mono_bound_miss",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（核查量词顺序）：$\forall\varepsilon>0$ 在前，$\exists N$ 在后，$N$ 允许依赖于 $\varepsilon$。",
            r"第2步（区分必要与充分）：收敛 $\implies$ 唯一且有界；有界或单子列收敛 $\not\implies$ 原数列收敛。",
            r"第3步（子列反证）：奇偶子列极限不等直接排除原数列收敛可能。",
        ),
    )


def _uc_u01_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        x0, val = rng.choice([(2, 5), (3, 7), (4, 9)])
        s_zh = rf"在函数极限 $\varepsilon$-$\delta$ 定义中，设 $f(x) = {x0}x + 1$（当 $x\neq {x0}$）而 $f({x0}) = {val + 10}$，为何限定去心邻域 $0 < \lvert x - {x0}\rvert < \delta$？"
        s_en = rf"In the $\varepsilon$-$\delta$ limit of $f(x) = {x0}x + 1$ ($x \neq {x0}$) with $f({x0}) = {val + 10}$, why require $0 < |x - {x0}| < \delta$?"
        c_zh = rf"使极限 $\lim_{{x\to {x0}}} f(x) = {x0 * x0 + 1}$ 仅取决于 $x={x0}$ 附近趋势，与 $f({x0})$ 是否定义或取值 ${val + 10}$ 无关"
        c_en = rf"So $\lim_{{x\to {x0}}} f(x) = {x0 * x0 + 1}$ depends only on nearby behavior, independent of $f({x0}) = {val + 10}$"
        d_zh = [
            rf"若去掉 $0 < \lvert x - {x0}\rvert$ 限制，极限值就会变成 $f({x0}) = {val + 10}$",
            r"因为 $\delta$ 必须大于 $\varepsilon$ 才能保证极限存在",
            r"因为去心邻域意味着函数在该点必定无定义",
        ]
        d_en = [
            rf"Dropping $0 < |x - {x0}|$ would shift the limit to $f({x0}) = {val + 10}$",
            r"Because $\delta$ must exceed $\varepsilon$ for the limit to exist",
            r"Because punctured neighborhoods forbid $f$ from being defined at $x_0$",
        ]
        ex_zh = r"去心条件 $0 < \lvert x - x_0\rvert < \delta$ 排除了 $x=x_0$ 单点取值，允许函数在 $x_0$ 无定义或有不同的点值。"
        ex_en = r"The punctured condition $0 < |x - x_0| < \delta$ excludes $x = x_0$ itself so the limit ignores $f(x_0)$."
    else:
        c = rng.choice([2, 3, 4])
        s_zh = rf"利用 $\varepsilon$-$\delta$ 定义验证线性函数 $\lim_{{x\to 1}} ({c}x + 1) = {c + 1}$，对任意 $\varepsilon > 0$，下列哪个去心邻域半径可用？"
        s_en = rf"To verify $\lim_{{x\to 1}} ({c}x + 1) = {c + 1}$ via $\varepsilon$-$\delta$ on $0 < |x - 1| < \delta$, choose $\delta$:"
        c_zh = rf"$\delta = \frac{{\varepsilon}}{{{c}}}$"
        c_en = rf"$\delta = \varepsilon / {c}$"
        d_zh = [
            rf"$\delta = {c}\varepsilon$",
            r"$\delta = \varepsilon$",
            r"$\delta = 0$",
        ]
        d_en = [
            rf"$\delta = {c}\varepsilon$",
            r"$\delta = \varepsilon$",
            r"$\delta = 0$",
        ]
        ex_zh = rf"由 $\lvert f(x) - L\rvert = {c}\lvert x - 1\rvert < \varepsilon$ 反解得 $\lvert x - 1\rvert < \frac{{\varepsilon}}{{{c}}}$，故取 $\delta = \frac{{\varepsilon}}{{{c}}}$。"
        ex_en = rf"Solving ${c}|x - 1| < \varepsilon$ gives $\delta = \varepsilon / {c}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_eps_delta_quantifier",
            "uc_discontinuity_type_err",
            "uc_seq_subseq_conv_err",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（理解去心邻域）：$0 < |x - x_0| < \delta$ 刻意排除了中心点 $x = x_0$。",
            r"第2步（列出控制不等式）：将 $|f(x) - L| < \varepsilon$ 化为关于 $|x - x_0|$ 的上界。",
            r"第3步（反解 $\delta$）：确定仅依赖 $\varepsilon$ 的正数 $\delta$ 并回代检验。",
        ),
    )


def _uc_u01_t03_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        s_zh = rf"考察函数 $f(x) = e^{{{a}/x}}$ 在 $x \to 0$ 处的单侧极限分叉，正确的结论是："
        s_en = rf"Examine the one-sided limits of $f(x) = e^{{{a}/x}}$ as $x \to 0$:"
        c_zh = r"$x \to 0^+$ 时极限为 $+\infty$，$x \to 0^-$ 时极限为 $0$，双侧极限不存在"
        c_en = (
            r"$\to +\infty$ as $x \to 0^+$, $\to 0$ as $x \to 0^-$, two-sided limit does not exist"
        )
        d_zh = [
            r"$x \to 0^+$ 与 $x \to 0^-$ 时极限均为 $+\infty$",
            r"$x \to 0^+$ 时极限为 $0$，$x \to 0^-$ 时极限为 $+\infty$",
            r"$x \to 0$ 时极限存在且等于 $1$",
        ]
        d_en = [
            r"Both one-sided limits equal $+\infty$",
            r"$\to 0$ as $x \to 0^+$ and $\to +\infty$ as $x \to 0^-$",
            r"Two-sided limit exists and equals $1$",
        ]
        ex_zh = rf"$x \to 0^+$ 时 ${a}/x \to +\infty$ 故 $e^{{{a}/x}} \to +\infty$；$x \to 0^-$ 时 ${a}/x \to -\infty$ 故 $e^{{{a}/x}} \to 0$。"
        ex_en = rf"As $x \to 0^+$, ${a}/x \to +\infty$ ($e^{{{a}/x}} \to +\infty$); as $x \to 0^-$, ${a}/x \to -\infty$ ($e^{{{a}/x}} \to 0$)."
    else:
        k = rng.choice([1, 2, 4])
        coef = "" if k == 2 else fmt_frac(Fraction(k, 2))
        s_zh = rf"计算函数 $g(x) = {'' if k == 1 else k}\arctan\!\left(\frac{{1}}{{x}}\right)$ 在 $x \to 0^-$ 与 $x \to 0^+$ 处的左右极限，并判别分叉行为："
        s_en = rf"Compute the left and right limits of $g(x) = {'' if k == 1 else k}\arctan(1/x)$ as $x \to 0^\pm$ and classify the point:"
        c_zh = rf"左极限为 $-{coef}\pi$，右极限为 $+{coef}\pi$，在 $x=0$ 处为跳跃间断点"
        c_en = rf"Left limit $-{coef}\pi$, right limit $+{coef}\pi$, a jump"
        d_zh = [
            rf"左极限为 $+{coef}\pi$，右极限为 $-{coef}\pi$",
            r"左右极限均为 $0$，在 $x=0$ 处连续",
            r"左右极限均为 $+\infty$，属于第二类无穷间断点",
        ]
        d_en = [
            rf"Left limit $+{coef}\pi$, right limit $-{coef}\pi$",
            r"Both one-sided limits equal $0$",
            r"Both one-sided limits diverge to $+\infty$",
        ]
        ex_zh = r"$x \to 0^-$ 时 $1/x \to -\infty \implies \arctan(1/x) \to -\frac{\pi}{2}$；$x \to 0^+$ 时 $1/x \to +\infty \implies \arctan(1/x) \to \frac{\pi}{2}$。再乘原式系数，两侧极限有限且不等。"
        ex_en = r"As $1/x \to -\infty$, $\arctan(1/x) \to -\pi/2$; as $1/x \to +\infty$, $\arctan(1/x) \to \pi/2$. Scaling by the positive coefficient preserves the jump."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_one_sided_lim_sign",
            "uc_discontinuity_type_err",
            "uc_piecewise_abs_domain_err",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（判断内层符号）：分别考察 $x \to 0^+$ 与 $x \to 0^-$ 时 $1/x$ 趋向 $+\infty$ 还是 $-\infty$。",
            r"第2步（代入外层渐近）：利用 $e^u$ 与 $\arctan u$ 在 $\pm\infty$ 处的极限值分别计算。",
            r"第3步（比对左右极限）：左右极限不相等时总极限不存在。",
        ),
    )


def _uc_u01_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        p = rng.choice([2, 4, 6])
        s_zh = rf"关于函数极限局部保号性及其逆向退化：若在 $x=0$ 的某去心邻域内恒有 $f(x) = x^{{{p}}} > 0$，则由局部保号性可得："
        s_en = rf"On a punctured neighborhood of $0$, $f(x) = x^{{{p}}} > 0$. Local sign preservation implies:"
        c_zh = r"$\lim_{x\to 0} f(x) \ge 0$"
        c_en = r"$\lim_{x\to 0} f(x) \ge 0$"
        d_zh = [
            r"$\lim_{x\to 0} f(x) > 0$ 必须严格成立",
            r"因为 $\lim_{x\to 0} f(x) = 0$，所以邻域内必定存在点使 $f(x) < 0$",
            r"无法确定极限的符号，可能小于 $0$",
        ]
        d_en = [
            r"$\lim_{x\to 0} f(x) > 0$ must hold strictly",
            r"Because the limit is $0$, $f(x)$ must take negative values nearby",
            r"The limit could be strictly negative",
        ]
        ex_zh = rf"$x \neq 0$ 时 $x^{{{p}}} > 0$，但 $\lim_{{x\to 0}} x^{{{p}}} = 0$，说明「去心邻域严格正且极限存在 $\implies$ 极限非负（含等于 $0$）」。"
        ex_en = rf"Even though $x^{{{p}}} > 0$ for $x \neq 0$, its limit is $0$, proving $\ge 0$ cannot be tightened to $> 0$."
    else:
        a = rng.choice([2, 3, 5])
        s_zh = rf"已知 $\lim_{{x\to 0}} g(x) = {a} > 0$，依据函数极限局部保号性的正向结论，必定存在 $\delta > 0$ 使得当 $0 < \lvert x\rvert < \delta$ 时："
        s_en = rf"Given $\lim_{{x\to 0}} g(x) = {a} > 0$, by local sign preservation there exists $\delta > 0$ such that on $0 < |x| < \delta$:"
        c_zh = rf"$g(x) > \frac{{{a}}}{{2}} > 0$"
        c_en = rf"$g(x) > \frac{{{a}}}{{2}} > 0$ on that sufficiently small punctured neighborhood"
        d_zh = [
            r"对所有实数 $x \in (-\infty, +\infty)$ 均满足 $g(x) > 0$",
            r"在中心点必有 $g(0) > 0$",
            r"只能推出 $g(x) \ge 0$，无法推出严格大于 $0$",
        ]
        d_en = [
            r"$g(x) > 0$ holds globally for all real $x$",
            r"We must also have $g(0) > 0$ at the limit point itself",
            r"Only $g(x) \ge 0$ holds locally",
        ]
        ex_zh = rf"正向保号性由极限 $A={a}>0$ 取 $\varepsilon = {a}/2$ 得去心邻域内 $g(x) > {a}/2 > 0$，既不约束全局也不约束 $g(0)$。"
        ex_en = rf"Taking $\varepsilon = {a}/2$ gives $g(x) > {a}/2 > 0$ on $0 < |x| < \delta$, without constraining $g(0)$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_local_sign_rev_strict",
            "uc_eps_delta_quantifier",
            "uc_limit_arith_exist_req",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（分清方向）：极限严格正 $\implies$ 局部去心邻域严格正；反之，局部严格正且极限存在时只能推极限非负。",
            r"第2步（校验反例）：用 $f(x) = x^2 > 0\;(x\neq 0)$ 但极限为 $0$ 排除严格正的断言。",
            r"第3步（限定范围）：去心邻域结论不针对中心点 $x_0$ 与全局区间做承诺。",
        ),
    )


def _uc_u01_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([1, 4, 9])
        r = round(math.sqrt(a))
        ans = Fraction(1, 2 * r)
        s_zh = rf"利用有理化共轭消元法计算含根式 $0/0$ 型极限 $\lim_{{x\to 0}} \frac{{\sqrt{{x + {a}}} - {r}}}{{x}}$："
        s_en = rf"Use conjugate rationalization to evaluate $\lim_{{x\to 0}} \frac{{\sqrt{{x + {a}}} - {r}}}{{x}}$:"
        c_zh = rf"${fmt_frac(ans)}$"
        c_en = rf"${fmt_frac(ans)}$"
        d_zh = [rf"$-{fmt_frac(Fraction(1, r))}$", rf"${2 * r}$", rf"$-{fmt_frac(ans)}$"]
        d_en = [rf"$-{fmt_frac(Fraction(1, r))}$", rf"${2 * r}$", rf"$-{fmt_frac(ans)}$"]
        ex_zh = rf"分子分母同乘共轭因子 $\sqrt{{x+{a}}} + {r}$ 得 $\frac{{x}}{{x(\sqrt{{x+{a}}}+{r})}} \to \frac{{1}}{{2\cdot {r}}} = {fmt_frac(ans)}$。"
        ex_en = rf"Multiply by $\sqrt{{x+{a}}}+{r}$ to cancel $x$, yielding $\frac{{1}}{{2\cdot {r}}} = {fmt_frac(ans)}$."
    else:
        b = rng.choice([2, 4, 6])
        ans = Fraction(b, 2)
        s_zh = rf"利用有理化共轭消元法计算 $\infty - \infty$ 型极限 $\lim_{{x\to +\infty}} \left(\sqrt{{x^2 + {b}x}} - x\right)$："
        s_en = rf"Use conjugate rationalization to evaluate $\lim_{{x\to +\infty}} (\sqrt{{x^2 + {b}x}} - x)$:"
        c_zh = rf"${fmt_frac(ans)}$"
        c_en = rf"${fmt_frac(ans)}$"
        d_zh = [rf"${b}$", r"$+\infty$", rf"$-{b}$"]
        d_en = [rf"${b}$", r"$+\infty$", rf"$-{b}$"]
        ex_zh = rf"分子分母同乘 $\sqrt{{x^2+{b}x}} + x$ 得 $\frac{{{b}x}}{{\sqrt{{x^2+{b}x}}+x}} = \frac{{{b}}}{{\sqrt{{1+{b}/x}}+1}} \to {fmt_frac(ans)}$。"
        ex_en = rf"Rationalizing gives $\frac{{{b}x}}{{\sqrt{{x^2+{b}x}}+x}} \to \frac{{{b}}}{{2}} = {fmt_frac(ans)}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_limit_arith_exist_req", "uc_one_sided_lim_sign", "coefficient_dropped"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（识别类型）：确认是根式 $0/0$ 或 $\infty-\infty$ 未定式。",
            r"第2步（共轭有理化）：分子分母同乘共轭根式，利用平方差消去零因子或主项。",
            r"第3步（约分求极限）：消去公共因子后注意分母两项相加的系数 $2$。",
        ),
    )


def _uc_u01_t05_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        c = rng.choice([1, 2, 3])
        s_zh = rf"复合函数极限变量代换中，设 $f(u) = \begin{{cases}} 1, & u \neq {c} \\ 0, & u = {c} \end{{cases}}$ 而内层 $g(x) = {c}$（常函数），为何不能直接用复合运算法则把 $\lim_{{x\to 0}} f(g(x))$ 算作 $\lim_{{u\to {c}}} f(u) = 1$？"
        s_en = rf"Let $f(u) = 1$ ($u \neq {c}$), $f({c}) = 0$, and $g(x) = {c}$. Why is the following identity invalid here? $\lim_{{x\to 0}} f(g(x)) = \lim_{{u\to {c}}} f(u)$?"
        c_zh = rf"违反内层去心条件 $g(x) \neq {c}$：实际上 $f(g(x)) \equiv f({c}) = 0$，极限为 $0$ 而非 $1$"
        c_en = rf"Violates the punctured condition $g(x) \neq {c}$: $f(g(x)) \equiv 0$, so the limit is $0$, not $1$"
        d_zh = [
            r"因为外层函数 $f(u)$ 在 $u = 0$ 处极限不存在",
            r"因为常函数 $g(x)$ 在 $x \to 0$ 时不满足连续性",
            r"实际上复合极限定理无需任何去心条件，结果就是 $1$",
        ]
        d_en = [
            r"Because the outer function $f(u)$ has no limit at $u = 0$",
            r"Because the constant function $g(x)$ is discontinuous",
            r"No punctured condition is needed; the true limit is $1$",
        ]
        ex_zh = rf"复合极限换元定理要求 $x$ 在 $x_0$ 的某去心邻域内满足 $g(x) \neq u_0$（或者 $f$ 在 $u_0$ 连续），此处 $g(x) \equiv {c}$ 恒等于外层函数的间断点。"
        ex_en = rf"Composite limit substitution requires $g(x) \neq {c}$ near $x_0$ (or continuity of $f$ at ${c}$)."
    else:
        a = rng.choice([2, 3, 4])
        s_zh = rf"关于复合函数极限变量代换：设 $f$ 在 ${a}$ 的某邻域内有定义，$\lim_{{u\to {a}}} f(u) = 5$，若内层函数 $g(x) = {a} + x\sin\frac{{1}}{{x}}$（$x\neq 0$），能否直接写出 $\lim_{{x\to 0}} f(g(x)) = 5$？"
        s_en = rf"If $f$ is defined in a neighborhood of ${a}$, $\lim_{{u\to {a}}} f(u) = 5$ and $g(x) = {a} + x\sin(1/x)$, can we conclude $\lim_{{x\to 0}} f(g(x)) = 5$ without checking $f({a})$?"
        c_zh = rf"不能直接断定：因为 $x_n = \frac{{1}}{{n\pi}} \to 0$ 时 $g(x_n) = {a}$ 无限次取到 $u_0={a}$，需额外检验 $f({a}) = 5$"
        c_en = rf"Not without checking $f({a}) = 5$: $g(1/(n\pi)) = {a}$ hits the center point infinitely often"
        d_zh = [
            r"可以直接断定为 $5$，因为 $\lim_{x\to 0} g(x)$ 存在就够了",
            r"极限必定为 $0$，因为 $x\sin(1/x)$ 趋于 $0$",
            r"因为 $g(x)$ 无界，所以复合极限不存在",
        ]
        d_en = [
            rf"Yes, existence of $\lim_{{x\to 0}} g(x) = {a}$ alone suffices",
            r"The composite limit must be $0$",
            r"Because $g(x)$ is unbounded, the limit fails to exist",
        ]
        ex_zh = rf"$g(x)$ 在 $0$ 的任意去心邻域内均反复取到 ${a}$，破坏了 $g(x)\neq {a}$ 的去心条件，必须 $f$ 在 $u={a}$ 连续才能保证极限为 $5$。"
        ex_en = rf"Since $g(x) = {a}$ along $x_n = 1/(n\pi) \to 0$, continuity of $f$ at ${a}$ is required."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_comp_lim_inner_eq_miss",
            "uc_discontinuity_type_err",
            "uc_limit_arith_exist_req",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（核验内层趋向）：确认 $\lim_{x\to x_0} g(x) = u_0$。",
            r"第2步（检查去心条件）：检验在 $x_0$ 的某去心邻域内是否满足 $g(x) \neq u_0$。",
            r"第3步（补救判据）：若有趋向 $x_0$ 的去心点列使 $g(x)=u_0$ 且 $f(u_0)$ 有定义，要沿用外层极限值就要核验 $f$ 在 $u_0$ 连续。",
        ),
    )


def _uc_u01_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a, b = rng.choice([(3, 5), (2, 7), (4, 9)])
        m = max(a, b)
        s_zh = rf"利用最大项放缩夹逼求 $n$ 次方根极限 $\lim_{{n\to\infty}} \sqrt[n]{{{a}^n + {b}^n}}$："
        s_en = rf"Use squeeze theorem via the dominant term to find $\lim_{{n\to\infty}} ({a}^n + {b}^n)^{{1/n}}$:"
        c_zh = rf"${m}$"
        c_en = rf"${m}$"
        d_zh = [rf"${a + b}$", rf"$\sqrt{{{a * b}}}$", rf"${min(a, b)}$"]
        d_en = [rf"${a + b}$", rf"$\sqrt{{{a * b}}}$", rf"${min(a, b)}$"]
        ex_zh = rf"由 ${m}^n < {a}^n + {b}^n \le 2\cdot {m}^n$ 开 $n$ 次方得 ${m} < \sqrt[n]{{{a}^n+{b}^n}} \le \sqrt[n]{{2}}\cdot {m}$，两端均趋于 ${m}$。"
        ex_en = rf"Squeeze between ${m}$ and $2^{{1/n}}\cdot {m}$; both tend to ${m}$."
    else:
        k = rng.choice([2, 3, 4])
        s_zh = rf"利用和式放缩夹逼计算 $n$ 项和式极限 $\lim_{{n\to\infty}} \sum_{{i=1}}^{{n}} \frac{{{k}}}{{\sqrt{{n^2 + i}}}}$："
        s_en = rf"Use squeeze theorem on the $n$-term sum $\lim_{{n\to\infty}} \sum_{{i=1}}^{{n}} \frac{{{k}}}{{\sqrt{{n^2 + i}}}}$:"
        c_zh = rf"${k}$"
        c_en = rf"${k}$"
        d_zh = ["$0$", rf"${k}/\sqrt{{2}}$", r"$+\infty$"]
        d_en = ["$0$", rf"${k}/\sqrt{{2}}$", r"$+\infty$"]
        ex_zh = rf"放大分母放小项、缩小分母放大项得 $\frac{{{k}n}}{{\sqrt{{n^2+n}}}} \le S_n \le \frac{{{k}n}}{{\sqrt{{n^2+1}}}}$，两端均趋于 ${k}$。"
        ex_en = rf"Bounding each term by $i=n$ and $i=1$ sandwiches the sum between $\frac{{{k}n}}{{\sqrt{{n^2+n}}}}$ and $\frac{{{k}n}}{{\sqrt{{n^2+1}}}}$, both $\to {k}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_squeeze_mono_bound_miss",
            "uc_limit_arith_exist_req",
            "coefficient_dropped",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（识别最大/最小项）：确定和式或根式中的主控边界项。",
            r"第2步（构造双边不等式）：写出严密的上界与下界数列。",
            r"第3步（核验同极限）：确认上下界趋于同一有限值后由夹逼准则得解。",
        ),
    )


def _uc_u01_t06_s4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 6, 12])
        lim = round((1 + math.sqrt(1 + 4 * a)) / 2)
        s_zh = rf"已知递推数列 $x_1 = \sqrt{{{a}}}$，$x_{{n+1}} = \sqrt{{{a} + x_n}}$，运用单调有界准则并解不动点方程可得其极限为："
        s_en = rf"For recursive sequence $x_1 = \sqrt{{{a}}}$, $x_{{n+1}} = \sqrt{{{a} + x_n}}$, apply monotone convergence and fixed-point equation:"
        c_zh = rf"单调递增且有上界，解 $L = \sqrt{{{a}+L}}$ 取正根得极限 $L = {lim}$"
        c_en = rf"Monotone increasing and bounded above; positive fixed point $L = {lim}$"
        d_zh = [
            rf"解得不动点 $L = {1 - lim}$",
            r"数列严格单调递减，极限为 $0$",
            r"只解不动点方程就足够，无需证明单调性与有界性",
        ]
        d_en = [
            rf"Negative fixed point $L = {1 - lim}$ is the limit",
            r"Strictly decreasing with limit $0$",
            r"Solving the fixed-point equation alone suffices without proving monotonicity or boundedness",
        ]
        ex_zh = rf"由 $x_2 > x_1$ 与数学归纳法知递增，由 $x_1<{lim}$ 且 $x_n<{lim}$ 推得 $x_{{n+1}}<\sqrt{{{a}+{lim}}}={lim}$，故有上界；再令 $n\to\infty$ 解 $L^2 - L - {a} = 0$ 并舍去负根得 $L = {lim}$。"
        ex_en = rf"Induction gives $x_n$ increasing and bounded above; solving $L^2 - L - {a} = 0$ with $L > 0$ yields $L = {lim}$."
    else:
        c = rng.choice([3, 6, 9])
        s_zh = rf"设递推数列满足 $x_1 = 1$，$x_{{n+1}} = \frac{{1}}{{2}}x_n + {c}$，利用单调有界定理求其不动点极限："
        s_en = rf"For $x_1 = 1$, $x_{{n+1}} = \frac{{1}}{{2}}x_n + {c}$, prove monotone bounded convergence and find its limit:"
        c_zh = (
            rf"单调递增且以 ${2 * c}$ 为上界，解 $L = \frac{{1}}{{2}}L + {c}$ 得极限 $L = {2 * c}$"
        )
        c_en = rf"Increasing and bounded above by ${2 * c}$; fixed point $L = {2 * c}$"
        d_zh = [
            rf"不动点极限为 $L = {c}$",
            rf"单调递减且有下界 $0$，极限为 ${c // 2}$",
            r"数列发散趋于 $+\infty$",
        ]
        d_en = [
            rf"Fixed point limit is $L = {c}$",
            rf"Decreasing toward ${c // 2}$",
            r"The sequence diverges to $+\infty$",
        ]
        ex_zh = rf"归纳可得 $x_n < {2 * c}$ 且 $x_{{n+1}} - x_n = {c} - \frac{{1}}{{2}}x_n > 0$，由单调有界定理极限存在，解不动点得 $L = {2 * c}$。"
        ex_en = rf"Since $x_n < {2 * c}$ and $x_{{n+1}} - x_n > 0$, it converges to $L = 2\cdot {c} = {2 * c}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_squeeze_mono_bound_miss",
            "uc_local_sign_rev_strict",
            "uc_limit_arith_exist_req",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（先证单调性）：比较 $x_{n+1} - x_n$（或归纳法）确定递增或递减方向。",
            r"第2步（再证同向界）：递增找上界、递减找下界，不可找错方向。",
            r"第3步（解不动点）：在极限存在前提下令 $x_{n+1}, x_n \to L$ 解方程并按符号舍根。",
        ),
    )


def _uc_u01_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        b = rng.choice([1, 4])
        s_zh = rf"利用第二重要极限与 $1^\infty$ 幂指型标准公式 $e^{{\lim (u-1)v}}$，计算 $\lim_{{x\to\infty}} \left(\frac{{x + {a}}}{{x - {b}}}\right)^x$："
        s_en = rf"Use the $1^\infty$ formula $e^{{\lim(u-1)v}}$ to evaluate $\lim_{{x\to\infty}} \left(\frac{{x + {a}}}{{x - {b}}}\right)^x$:"
        c_zh = rf"$e^{{{a + b}}}$"
        c_en = rf"$e^{{{a + b}}}$"
        d_zh = [rf"$e^{{{a - b}}}$", rf"$e^{{{a}}}$", "$1$"]
        d_en = [rf"$e^{{{a - b}}}$", rf"$e^{{{a}}}$", "$1$"]
        ex_zh = rf"$u - 1 = \frac{{x+{a}}}{{x-{b}}} - 1 = \frac{{{a + b}}}{{x-{b}}}$，乘以指数 $v = x$ 取极限得 ${a + b}$，故原极限为 $e^{{{a + b}}}$。"
        ex_en = rf"$(u-1)v = \frac{{{a + b}x}}{{x-{b}}} \to {a + b}$, giving $e^{{{a + b}}}$."
    else:
        k = rng.choice([2, 3, 4])
        s_zh = rf"计算 $1^\infty$ 型幂指极限 $\lim_{{x\to 0}} (1 + {k}\sin x)^{{1/x}}$："
        s_en = rf"Evaluate the $1^\infty$ limit $\lim_{{x\to 0}} (1 + {k}\sin x)^{{1/x}}$:"
        c_zh = rf"$e^{{{k}}}$"
        c_en = rf"$e^{{{k}}}$"
        d_zh = ["$e$", "$1$", rf"$e^{{1/{k}}}$"]
        d_en = ["$e$", "$1$", rf"$e^{{1/{k}}}$"]
        ex_zh = rf"此为 $1^\infty$ 型：$\lim_{{x\to 0}} (1 + {k}\sin x - 1)\cdot \frac{{1}}{{x}} = \lim_{{x\to 0}} \frac{{{k}\sin x}}{{x}} = {k}$，故原极限为 $e^{{{k}}}$。"
        ex_en = rf"Standard $1^\infty$ reduction gives $\exp(\lim_{{x\to 0}} \frac{{{k}\sin x}}{{x}}) = e^{{{k}}}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_important_lim_form", "uc_limit_arith_exist_req", "coefficient_dropped"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定型）：核实底数 $u \to 1$ 且指数的绝对值 $|v| \to +\infty$，确认为 $1^\infty$ 型。",
            r"第2步（化指数）：计算 $\lim (u - 1)v$（注意通分减 $1$ 不可漏分母变化）。",
            r"第3步（还原幂）：在上述乘积极限存在且有限时，结果为 $e^{\lim(u-1)v}$。",
        ),
    )


def _uc_u01_t08_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        pair = rng.choice(
            [
                (r"1 - \cos x", r"\frac{1}{2}x^2", r"x^2", r"\frac{1}{2}x", r"-x^2"),
                (r"(1+x)^\alpha-1", r"\alpha x", r"-\alpha x", r"\alpha x^2", r"\alpha x/2"),
                (r"e^x - 1", r"x", r"x^2", r"e", r"\frac{1}{2}x"),
            ]
        )
        expr, ok, w1, w2, w3 = pair
        s_zh = rf"用等价无穷小比较主项（若式中出现 $\alpha$，则它是非零实常数）。当 $x \to 0$ 时，${expr}$ 等价于："
        s_en = rf"Assume any exponent $\alpha$ appearing here is a nonzero real constant. As $x \to 0$, ${expr}$ is asymptotically equivalent to:"
        c_zh = rf"${ok}$"
        c_en = rf"${ok}$"
        d_zh = [rf"${w1}$", rf"${w2}$", rf"${w3}$"]
        d_en = [rf"${w1}$", rf"${w2}$", rf"${w3}$"]
        ex_zh = rf"当 $x\to 0$ 时，$\lim \frac{{{expr}}}{{{ok}}} = 1$，所以两式等价。"
        ex_en = rf"As $x \to 0$, the ratio of ${expr}$ to ${ok}$ approaches $1$."
    else:
        a = rng.choice([2, 3, 5])
        s_zh = rf"运用基本等价无穷小替换，计算乘除极限 $\lim_{{x\to 0}} \frac{{\ln(1 + {a}x)}}{{\arcsin x}}$："
        s_en = rf"Use basic equivalent infinitesimals to evaluate $\lim_{{x\to 0}} \frac{{\ln(1 + {a}x)}}{{\arcsin x}}$:"
        c_zh = rf"${a}$"
        c_en = rf"${a}$"
        d_zh = ["$1$", rf"$\ln {a}$", rf"$\frac{{1}}{{{a}}}$"]
        d_en = ["$1$", rf"$\ln {a}$", rf"$\frac{{1}}{{{a}}}$"]
        ex_zh = rf"$x\to 0$ 时 $\ln(1+{a}x)\sim {a}x$ 且 $\arcsin x \sim x$，乘除因子可安全替换，故比值极限为 ${a}$。"
        ex_en = rf"Since $\ln(1+{a}x) \sim {a}x$ and $\arcsin x \sim x$ as $x \to 0$, the limit is ${a}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_infinitesimal_order_swap", "uc_equiv_inf_in_sum", "coefficient_dropped"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（核对趋零条件）：确认内层变量确实趋于 $0$。",
            r"第2步（匹配基本等价表）：$\sin u, \tan u, \arcsin u, \arctan u, e^u-1, \ln(1+u) \sim u$，$1-\cos u \sim \frac{1}{2}u^2$。",
            r"第3步（乘除替换计算）：仅在纯乘除因式处安全替换求比值。",
        ),
    )


def _uc_u01_t08_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        item = rng.choice(
            [
                (
                    r"\tan x - \sin x",
                    r"\frac{1}{2}x^3",
                    r"\frac{1}{6}x^3",
                    r"-\frac{1}{6}x^3",
                    r"0",
                ),
                (r"x - \ln(1+x)", r"\frac{1}{2}x^2", r"\frac{1}{6}x^3", r"-\frac{1}{2}x^2", r"x^2"),
                (r"\arcsin x - x", r"\frac{1}{6}x^3", r"-\frac{1}{6}x^3", r"\frac{1}{2}x^2", r"0"),
            ]
        )
        expr, ok, w1, w2, w3 = item
        s_zh = rf"在二阶、三阶主项比较中，当 $x \to 0$ 时，${expr}$ 的主部等价无穷小为："
        s_en = rf"For comparison of quadratic and cubic leading terms as $x \to 0$, ${expr}$ is equivalent to:"
        c_zh = rf"${ok}$"
        c_en = rf"${ok}$"
        d_zh = [rf"${w1}$", rf"${w2}$", rf"${w3}$"]
        d_en = [rf"${w1}$", rf"${w2}$", rf"${w3}$"]
        ex_zh = rf"由泰勒展开消去一阶主项后可得 ${expr} \sim {ok}$（$x\to 0$）。"
        ex_en = rf"Expanding to the first non-canceling term gives ${expr} \sim {ok}$ as $x \to 0$."
    else:
        c = rng.choice([2, 3, 4])
        ans = Fraction(c * c * c, 3)
        s_zh = rf"利用三阶主项比较计算极限 $\lim_{{x\to 0}} \frac{{\tan({c}x) - {c}x}}{{x^3}}$："
        s_en = rf"Use a cubic expansion to evaluate $\lim_{{x\to 0}} \frac{{\tan({c}x) - {c}x}}{{x^3}}$:"
        c_zh = rf"${fmt_frac(ans)}$"
        c_en = rf"${fmt_frac(ans)}$"
        d_zh = [
            "$0$",
            rf"${fmt_frac(Fraction(c * c * c, 6))}$",
            f"${fmt_frac(Fraction(2 * c**3, 15))}$",
        ]
        d_en = [
            "$0$",
            rf"${fmt_frac(Fraction(c * c * c, 6))}$",
            f"${fmt_frac(Fraction(2 * c**3, 15))}$",
        ]
        ex_zh = rf"$\tan({c}x) - {c}x \sim \frac{{({c}x)^3}}{{3}} = {fmt_frac(ans)}x^3$，比 $x^3$ 极限为 ${fmt_frac(ans)}$。"
        ex_en = (
            rf"$\tan({c}x) - {c}x \sim \frac{{({c}x)^3}}{{3}}$, so the limit is ${fmt_frac(ans)}$."
        )
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_equiv_inf_in_sum", "uc_taylor_remainder_order", "coefficient_dropped"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（展开至首非零项）：分别写出差式各项的泰勒展开直到一次项抵消后的首项。",
            r"第2步（保留系数与正负号）：如 $\tan x - \sin x \sim \frac{1}{2}x^3$、$x - \sin x \sim \frac{1}{6}x^3$。",
            r"第3步（比值定阶）：将首项与候选式相除，极限为 $1$ 才等价。若求商的极限，还须比较分子与分母的阶。",
        ),
    )


def _uc_u01_t09_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        ans = Fraction(-a * a, 2)
        s_zh = rf"识破加减相消禁区：计算极限 $\lim_{{x\to 0}} \frac{{{a}x - (e^{{{a}x}} - 1)}}{{x^2}}$ 时，为何不能直接用 $e^{{{a}x}}-1 \sim {a}x$ 替换并写出正确结果？"
        s_en = rf"Avoid additive cancellation trap in $\lim_{{x\to 0}} \frac{{{a}x - (e^{{{a}x}} - 1)}}{{x^2}}$ and compute the true limit:"
        c_zh = rf"两项之比趋于 $1$，保留二次项得 ${fmt_frac(ans)}$"
        c_en = rf"The ratio tends to $1$. The quadratic term gives ${fmt_frac(ans)}$"
        d_zh = [
            r"直接等价替换得 $0$",
            rf"分子的二次项系数为正，极限为 ${fmt_frac(-ans)}$",
            rf"二次项系数等于二阶导数，极限为 $-{a * a}$",
        ]
        d_en = [
            r"Direct replacement yields $0$",
            rf"The numerator has positive quadratic coefficient, giving ${fmt_frac(-ans)}$",
            rf"The quadratic coefficient equals the second derivative, giving $-{a * a}$",
        ]
        ex_zh = rf"$e^{{{a}x}} - 1 = {a}x + \frac{{{a * a}x^2}}{{2}} + o(x^2)$，减法相消后分子主项为 $-\frac{{{a * a}x^2}}{{2}}$，故极限为 ${fmt_frac(ans)}$。"
        ex_en = rf"Since $e^{{{a}x}} - 1 = {a}x + \frac{{{a * a}}}{{2}}x^2 + o(x^2)$, subtracting from ${a}x$ leaves ${fmt_frac(ans)}x^2$."
    else:
        k = rng.choice([2, 3, 4])
        ans = Fraction(-k * k * k, 6)
        s_zh = rf"为防加减抵消伪零，计算极限 $\lim_{{x\to 0}} \frac{{\sin({k}x) - {k}x}}{{x^3}}$ 的精确值为："
        s_en = rf"Preventing additive cancellation, evaluate $\lim_{{x\to 0}} \frac{{\sin({k}x) - {k}x}}{{x^3}}$:"
        c_zh = rf"${fmt_frac(ans)}$"
        c_en = rf"${fmt_frac(ans)}$"
        d_zh = ["$0$", rf"${fmt_frac(-ans)}$", rf"${fmt_frac(Fraction(-k, 6))}$"]
        d_en = ["$0$", rf"${fmt_frac(-ans)}$", rf"${fmt_frac(Fraction(-k, 6))}$"]
        ex_zh = rf"$\sin({k}x) - {k}x = -\frac{{{k}^3 x^3}}{{6}} + o(x^3)$，不可用 $\sin({k}x)\sim {k}x$ 消成伪零，正确极限为 ${fmt_frac(ans)}$。"
        ex_en = rf"Taylor expanding $\sin({k}x)$ to $x^3$ yields ${fmt_frac(ans)}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_equiv_inf_in_sum", "uc_taylor_remainder_order", "coefficient_dropped"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（查禁区条件）：加减两项 $\alpha - \beta$ 若满足 $\lim \alpha/\beta = 1$，严禁只替低阶。",
            r"第2步（高阶展开）：找出分子相消后的首个非零项，再与分母比较阶数。",
            r"第3步（抵消定值）：消去抵消项后提取首项系数比值。",
        ),
    )


def _uc_u01_t11_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        b = rng.choice([1, 4])
        c = -a - b
        k_val = a + 1 - b
        s_zh = rf"已知分段函数 $f(x) = \begin{{cases}} x^2 + {a}, & x < 1 \\ {b}x + k, & x \ge 1 \end{{cases}}$ 在接缝处 $x = 1$ 连续，则待定常数 $k$ 为："
        s_en = rf"If $f(x) = \begin{{cases}} x^2 + {a}, & x < 1 \\ {b}x + k, & x \ge 1 \end{{cases}}$ is continuous at $x = 1$, find $k$:"
        c_zh = rf"${k_val}$"
        c_en = rf"${k_val}$"
        d_zh = [rf"${c}$", rf"${a - b}$", rf"${a + 1 + b}$"]
        d_en = [rf"${c}$", rf"${a - b}$", rf"${a + 1 + b}$"]
        ex_zh = rf"左极限 $1 + {a} = {a + 1}$，右极限与函数值 $f(1) = {b} + k$，令其相等得 $k = {a + 1 - b}$。"
        ex_en = rf"Matching left limit $1 + {a}$ with $f(1) = {b} + k$ gives $k = {a + 1 - b}$."
    else:
        m = rng.choice([2, 4, 6])
        s_zh = rf"分段函数 $g(x) = \begin{{cases}} \frac{{\sin({m}x)}}{{x}}, & x \neq 0 \\ a, & x = 0 \end{{cases}}$ 在 $x = 0$ 处连续，则待定常数 $a$ 为："
        s_en = rf"Find $a$ so $g(x) = \frac{{\sin({m}x)}}{{x}}$ ($x \neq 0$), $g(0) = a$, is continuous at $x = 0$:"
        c_zh = rf"${m}$"
        c_en = rf"${m}$"
        d_zh = ["$1$", f"${fmt_frac(Fraction(-(m**3), 6))}$", rf"${-m}$"]
        d_en = ["$1$", f"${fmt_frac(Fraction(-(m**3), 6))}$", rf"${-m}$"]
        ex_zh = rf"由连续性定义 $\lim_{{x\to 0}} \frac{{\sin({m}x)}}{{x}} = {m} = g(0) = a$。"
        ex_en = rf"Continuity requires $a = g(0) = \lim_{{x\to 0}} \frac{{\sin({m}x)}}{{x}} = {m}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_discontinuity_type_err",
            "uc_piecewise_abs_domain_err",
            "uc_important_lim_form",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（算左右极限）：分别求分段点 $x_0^-$ 与 $x_0^+$ 处的单侧极限。",
            r"第2步（读函数值）：读取分段点 $f(x_0)$ 所在分支表达式。",
            r"第3步（三者相等）：令左极限 = 右极限 = $f(x_0)$ 解出待定常数。",
        ),
    )


def _uc_u01_t12_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([1, 2, 3])
        b = a + 2
        s_zh = rf"找出初等分式 $f(x) = \frac{{x - {a}}}{{(x - {a})(x - {b})}}$ 的全部间断点并精确分类："
        s_en = rf"Find and classify all discontinuities of $f(x) = \frac{{x - {a}}}{{(x - {a})(x - {b})}}$:"
        c_zh = rf"$x = {a}$ 为第一类可去间断点，$x = {b}$ 为第二类无穷间断点"
        c_en = rf"$x = {a}$ is removable; $x = {b}$ is infinite"
        d_zh = [
            rf"$x = {a}$ 与 $x = {b}$ 均为第二类无穷间断点",
            rf"$x = {a}$ 为第一类跳跃间断点，$x = {b}$ 为可去间断点",
            rf"约分后仅剩 $x = {b}$ 一个间断点，$x = {a}$ 处连续",
        ]
        d_en = [
            rf"Both $x = {a}$ and $x = {b}$ are infinite discontinuities",
            rf"$x = {a}$ is jump and $x = {b}$ is removable",
            rf"After canceling $(x-{a})$, $f$ is continuous at $x = {a}$",
        ]
        ex_zh = rf"在 $x={a}$ 无定义但 $\lim_{{x\to {a}}} f(x) = \frac{{1}}{{{a - b}}}$ 有限，故为可去间断点；在 $x={b}$，左右极限分别为 $-\infty$ 和 $+\infty$，故为无穷间断点。"
        ex_en = rf"At $x={a}$, $f$ is undefined with finite limit (removable); at $x={b}$, $|f(x)| \to \infty$ (infinite)."
    else:
        c = rng.choice([1, 2, 4])
        s_zh = rf"函数 $g(x) = \frac{{\lvert x - {c}\rvert}}{{x - {c}}}$ 在 $x = {c}$ 处所属的间断点精确分类是："
        s_en = (
            rf"Classify the discontinuity of $g(x) = \frac{{|x - {c}|}}{{x - {c}}}$ at $x = {c}$:"
        )
        c_zh = r"第一类跳跃间断点"
        c_en = r"Jump discontinuity of the first kind"
        d_zh = [
            r"第一类可去间断点",
            r"第二类无穷间断点",
            r"连续且在该点取值为 $1$",
        ]
        d_en = [
            r"Removable discontinuity",
            r"Infinite discontinuity",
            r"Continuous with value $1$",
        ]
        ex_zh = rf"在 $x={c}$ 左右极限均为有限常数 $-1$ 与 $+1$ 但不相等，故属第一类跳跃间断点。"
        ex_en = r"Finite unequal one-sided limits $-1$ and $+1$ define a jump discontinuity."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_discontinuity_type_err",
            "uc_one_sided_lim_sign",
            "uc_domain_comp_inv_miss",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（找无定义点）：列出分母为零、分段接缝及奇异函数点，约分前先记无定义点。",
            r"第2步（求左右极限）：若在间断点左右极限均有限，为第一类（相等可去、不等跳跃）。",
            r"第3步（判第二类）：只要有一侧极限为 $\infty$ 或振荡不存在，即为第二类。",
        ),
    )


def _uc_u01_t14_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        b = rng.choice([1, 2, 3])
        s_zh = rf"关于闭区间有界性与最值定理的前提核验：函数 $f(x) = \frac{{1}}{{x}}$ 在开区间 $(0, {b})$ 上连续，为什么它在 $(0, {b})$ 上无界且取不到最大值？"
        s_en = rf"Why is $f(x) = 1/x$ unbounded on open $(0, {b})$ despite being continuous there?"
        c_zh = rf"违背了闭区间条件：区间 $(0, {b})$ 非闭区间，且 $x\to 0^+$ 时无界"
        c_en = r"As $x\to0^+$, $1/x\to+\infty$ at the omitted endpoint"
        d_zh = [
            r"因为 $1/x$ 不是初等函数",
            r"因为最值定理只对多项式函数成立",
            r"因为该函数在该开区间内存在跳跃间断点",
        ]
        d_en = [
            r"Because $1/x$ is not an elementary function",
            r"Because the Extreme Value Theorem holds only for polynomials",
            r"Because $1/x$ has a jump discontinuity inside the interval",
        ]
        ex_zh = r"有界性与最值定理要求「闭区间」且「每点连续（含端点单侧连续）」，本题取 $x=1/n$ 在区间内使函数值任意大。"
        ex_en = r"A closed bounded interval with continuity suffices. Here $x=1/n$ for large integers $n$ gives arbitrarily large values."
    else:
        a = rng.choice([2, 3, 4])
        s_zh = rf"考察分段函数 $h(x) = \begin{{cases}} x, & 0 \le x < {a} \\ 0, & x = {a} \end{{cases}}$ 在闭区间 $[0, {a}]$ 上为何取不到上确界 ${a}$？"
        s_en = rf"Why does $h(x) = x$ ($0 \le x < {a}$), $h({a}) = 0$, fail to attain a maximum on $[0, {a}]$?"
        c_zh = rf"值域为 $[0,{a})$，右端点处不连续"
        c_en = rf"The range is $[0,{a})$ and continuity fails at the right endpoint"
        d_zh = [
            r"违背了区间有界性前提",
            r"实际上最大值就是 $0$",
            r"因为闭区间最值定理允许端点出现跳跃间断",
        ]
        d_en = [
            r"Violates boundedness of the domain",
            r"The absolute maximum is $0$",
            r"Jump discontinuities at endpoints are permitted",
        ]
        ex_zh = rf"区间虽为闭区间 $[0,{a}]$，但 $h(x)$ 在 $x={a}$ 不左连续（$\lim_{{x\to {a}^-}} h(x) = {a} \neq 0$），值域为 $[0,{a})$，故无最大值。"
        ex_en = rf"At ${a}$ continuity fails. The range $[0,{a})$ omits its supremum."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_ivt_rolle_endpt_miss",
            "uc_discontinuity_type_err",
            "uc_domain_comp_inv_miss",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（核验闭区间）：检查左右端点是否被包含在定义区间内。",
            r"第2步（核验连续性）：检查区间内部及两端点（单侧）是否全部连续。",
            r"第3步（排除反例）：条件缺失时不能直接引用定理，须另查值域。",
        ),
    )


def _uc_u01_t14_s4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 5])
        s_zh = rf"要证明在闭区间 $[0, 1]$ 上连续的函数 $f(x)$（满足 $f(0) = 1, f(1) = 0$）必存在等值点 $f(\xi) = {k}\xi - 1$，应构造的差函数 $F(x)$ 是："
        s_en = rf"Given continuous $f$ on $[0, 1]$ with $f(0)=1, f(1)=0$, which difference function $F(x)$ proves $f(\xi) = {k}\xi - 1$?"
        c_zh = rf"$F(x) = f(x) - ({k}x - 1)$"
        c_en = rf"$F(x) = f(x) - ({k}x - 1)$"
        d_zh = [
            rf"$F(x) = f(x) + ({k}x - 1)$",
            r"$F(x) = f(x)$",
            rf"$F(x) = \frac{{f(x)}}{{{k}x - 1}}$",
        ]
        d_en = [
            rf"$F(x) = f(x) + ({k}x - 1)$",
            r"$F(x) = f(x)$",
            rf"$F(x) = f(x)/({k}x - 1)$",
        ]
        ex_zh = rf"令 $F(x) = f(x) - ({k}x - 1)$，$F$ 在 $[0,1]$ 连续且 $F(0)F(1) < 0$，由零点定理必存在 $\xi \in (0,1)$ 使 $F(\xi) = 0$。"
        ex_en = rf"$F(x) = f(x) - ({k}x - 1)$ is continuous with $F(0) > 0 > F(1)$, yielding a root by IVT."
    else:
        n = rng.choice([2, 3, 4])
        s_zh = rf"已知连续函数 $f: [0, 1] \to [0, 1]$，为证明存在等值点使得 $f(\xi) = \xi^{{{n}}}$，构造差函数 $F(x) = f(x) - x^{{{n}}}$ 后端点符号为："
        s_en = rf"For continuous $f: [0, 1] \to [0, 1]$, check the endpoint signs of $F(x) = f(x) - x^{{{n}}}$ to show $f(\xi) = \xi^{{{n}}}$:"
        c_zh = r"$F(0) = f(0) \ge 0$ 且 $F(1) = f(1) - 1 \le 0$，在闭区间内必有零点"
        c_en = r"$F(0) = f(0) \ge 0$ and $F(1) = f(1) - 1 \le 0$, guaranteeing a root in $[0, 1]$"
        d_zh = [
            r"$F(0) < 0$ 且 $F(1) > 0$",
            r"若 $F(0) = 0$，则区间中无零点",
            r"$F(0) + F(1) = 0$ 才可应用零点定理",
        ]
        d_en = [
            r"$F(0) < 0$ and $F(1) > 0$",
            r"If $F(0) = 0$, no root can exist",
            r"Requires $F(0) + F(1) = 0$ instead of opposite signs",
        ]
        ex_zh = r"因为 $f(x) \in [0, 1]$，所以 $F(0) = f(0) \ge 0$ 且 $F(1) = f(1)-1 \le 0$，取等直接得根，严格异号由零点定理得根。"
        ex_en = (
            r"Since $0 \le f(x) \le 1$, $F(0) \ge 0$ and $F(1) \le 0$, yielding a root in $[0, 1]$."
        )
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_ivt_rolle_endpt_miss", "uc_local_sign_rev_strict", "uc_one_sided_lim_sign"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（移项造差函数）：将待证方程改写为 $F(x) = f(x) - g(x) = 0$。",
            r"第2步（验连续性）：确认 $F(x)$ 在闭区间 $[a, b]$ 上连续。",
            r"第3步（判端点符号）：验证 $F(a)F(b) \le 0$ 即可锁定根的存在性。",
        ),
    )


def _uc_u02_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([1, 2, 3])
        s_zh = rf"关于可导与连续、导函数连续性的辨析：考察 $f(x) = \lvert x - {a}\rvert$ 在 $x = {a}$ 处的性质，正确的是："
        s_en = rf"Examine continuity and differentiability of $f(x) = |x - {a}|$ at $x = {a}$:"
        c_zh = rf"在 $x = {a}$ 处连续，但因左导数 $-1 \neq$ 右导数 $+1$ 而不可导"
        c_en = rf"Continuous at $x = {a}$ but not differentiable ($f'_- = -1 \neq +1 = f'_+$)"
        d_zh = [
            r"连续必可导，因此在该点必定可导且导数为 $0$",
            r"在该点既不连续也不可导",
            r"左导数等于右导数均为 $1$",
        ]
        d_en = [
            rf"Continuity implies differentiability with $f'({a}) = 0$",
            r"Neither continuous nor differentiable",
            r"Both one-sided derivatives equal $1$",
        ]
        ex_zh = rf"可导 $\implies$ 连续，但逆命题不成立：$\lvert x - {a}\rvert$ 在折角 $x = {a}$ 处连续却不可导。"
        ex_en = rf"Differentiability implies continuity, but the corner at $x = {a}$ shows the converse fails."
    else:
        p = rng.choice([2, 3, 4])
        s_zh = rf"考察 $g(x) = \begin{{cases}} x^{{{p}}} \sin\frac{{1}}{{x}}, & x \neq 0 \\ 0, & x = 0 \end{{cases}}$ 在 $x = 0$ 处的可导性与导函数连续性，正确的是："
        s_en = rf"For $g(x) = x^{{{p}}}\sin(1/x)$ ($x \neq 0$), $g(0)=0$, analyze differentiability at $0$ and continuity of $g'$:"
        if p == 2:
            c_zh = r"在 $x = 0$ 处可导（$g'(0) = 0$），但导函数 $g'(x)$ 在 $x = 0$ 处不连续"
            c_en = r"Differentiable at $0$ ($g'(0) = 0$), yet $g'$ is discontinuous at $0$"
            d_zh = [
                r"在 $x = 0$ 处不可导，因为 $\sin(1/x)$ 振荡",
                r"只要函数处处可导，其导函数必处处连续",
                r"在 $x = 0$ 处不连续，从而不可导",
            ]
            d_en = [
                r"Not differentiable at $0$ due to $\sin(1/x)$ oscillation",
                r"Everywhere differentiable implies continuous derivative $g'$",
                r"Discontinuous at $x = 0$",
            ]
            ex_zh = r"$x^2\sin(1/x)$ 在 $0$ 处导数为 $0$，但 $g'(x) = 2x\sin(1/x) - \cos(1/x)$ 在 $x\to 0$ 时振荡无极限，证明可导未必导函数连续。"
            ex_en = r"$g'(0)=0$ exists, while $g'(x) = 2x\sin(1/x) - \cos(1/x)$ oscillates without limit as $x\to 0$."
        else:
            c_zh = r"在 $x = 0$ 处可导（$g'(0) = 0$），且因两项均有正次幂因子，故 $g'(x)$ 在 $x = 0$ 处连续"
            c_en = r"Differentiable with $g'(0) = 0$, and both oscillating terms vanish so $g'$ is continuous at $0$"
            d_zh = [
                r"在 $x = 0$ 处不可导，因为含 $\sin(1/x)$",
                r"在 $x = 0$ 处可导但 $g'(x)$ 在 $0$ 处必定振荡间断",
                r"在 $x = 0$ 处 $g'(0) = 1$",
            ]
            d_en = [
                r"Not differentiable at $0$ because of $\sin(1/x)$",
                r"Differentiable at $0$ but $g'$ must still be discontinuous at $0$",
                r"Derivative at $0$ equals $1$",
            ]
            ex_zh = rf"差商 $h^{{{p - 1}}}\sin(1/h)\to0$。因指数 ${p} \ge 3$，$g'(x) = {p}x^{{{p - 1}}}\sin(1/x) - x^{{{p - 2}}}\cos(1/x) \to 0 = g'(0)$，故导函数在 $0$ 连续。"
            ex_en = rf"For power ${p} \ge 3$, $x^{{{p - 2}}}\cos(1/x) \to 0$, so $g'$ is continuous at $0$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_diff_vs_cont_converse",
            "uc_deriv_func_lim_converse",
            "uc_deriv_def_h_scale_err",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（判逻辑链）：可导 $\implies$ 连续，但连续 $\not\implies$ 可导，且可导 $\not\implies$ 导函数连续。",
            r"第2步（分段/定义求导）：对含分叉或振荡项的点必须用导数定义 $\lim_{h\to 0} \frac{f(x_0+h)-f(x_0)}{h}$。",
            r"第3步（检导函数极限）：比较 $\lim_{x\to x_0} f'(x)$ 与 $f'(x_0)$ 是否存在且相等。",
        ),
    )


def _uc_u02_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 5])
        s_zh = rf"在 $\sin({k}x)>0$ 处，运用链式法则对三层复合函数 $f(x) = \ln(\sin({k}x))$ 逐层求导，$f'(x)$ 是哪一项？"
        s_en = rf"For $\sin({k}x)>0$, apply the chain rule to $f(x) = \ln(\sin({k}x))$:"
        c_zh = rf"${k}\cot({k}x)$"
        c_en = rf"${k}\cot({k}x)$"
        d_zh = [rf"$\cot({k}x)$", rf"$-{k}\cot({k}x)$", rf"$\frac{{{k}}}{{\sin({k}x)}}$"]
        d_en = [rf"$\cot({k}x)$", rf"$-{k}\cot({k}x)$", rf"$\frac{{{k}}}{{\sin({k}x)}}$"]
        ex_zh = rf"外层 $(\ln u)'=\frac{{1}}{{u}}$、中层 $(\sin v)'=\cos v$、内层 $({k}x)'={k}$，逐层相乘得 $\frac{{1}}{{\sin({k}x)}}\cdot\cos({k}x)\cdot {k} = {k}\cot({k}x)$。"
        ex_en = rf"Multiplying derivatives $\frac{{1}}{{\sin({k}x)}} \cdot \cos({k}x) \cdot {k}$ yields ${k}\cot({k}x)$."
    else:
        a = rng.choice([2, 3, 4])
        s_zh = rf"运用复合函数链式法则求 $g(x) = e^{{\cos({a}x)}}$ 的导数 $g'(x)$："
        s_en = rf"Differentiate $g(x) = e^{{\cos({a}x)}}$ via the chain rule:"
        c_zh = rf"$-{a}\sin({a}x)e^{{\cos({a}x)}}$"
        c_en = rf"$-{a}\sin({a}x)e^{{\cos({a}x)}}$"
        d_zh = [
            rf"${a}\sin({a}x)e^{{\cos({a}x)}}$",
            rf"$-\sin({a}x)e^{{\cos({a}x)}}$",
            rf"$-{a}\cos({a}x)e^{{\cos({a}x)}}$",
        ]
        d_en = [
            rf"${a}\sin({a}x)e^{{\cos({a}x)}}$",
            rf"$-\sin({a}x)e^{{\cos({a}x)}}$",
            rf"$-{a}\cos({a}x)e^{{\cos({a}x)}}$",
        ]
        ex_zh = rf"外层 $e^u$ 导数保持，乘以中层 $(\cos({a}x))' = -{a}\sin({a}x)$，得 $-{a}\sin({a}x)e^{{\cos({a}x)}}$。"
        ex_en = rf"Chain rule gives $e^{{\cos({a}x)}} \cdot (-\sin({a}x)) \cdot {a} = -{a}\sin({a}x)e^{{\cos({a}x)}}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("chain_rule_missing_inner", "trig_function_swap", "coefficient_dropped"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（剥离层级）：从外到内标出每一层复合中间变量。",
            r"第2步（逐层求导）：外层导数在中间变量处取值，再乘下一层导数。",
            r"第3步（补全内层系数）：确认最内层线性导数与三角函数正负号未遗漏。",
        ),
    )


def _uc_u02_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        c = 1 + a + 1
        s_zh = rf"由隐函数方程 $x^2 + {a}xy + y^2 = {c}$ 确定 $y=y(x)$，求在点 $(1, 1)$ 处的切线斜率 $y'(1)$："
        s_en = rf"For $x^2 + {a}xy + y^2 = {c}$, use implicit differentiation to find $y'$ at $(1, 1)$:"
        c_zh = r"$-1$"
        c_en = r"$-1$"
        d_zh = [
            "$1$",
            f"${fmt_frac(Fraction(-2, (2 + a) ** 2))}$",
            rf"${fmt_frac(Fraction(2, a + 2))}$",
        ]
        d_en = [
            "$1$",
            f"${fmt_frac(Fraction(-2, (2 + a) ** 2))}$",
            rf"${fmt_frac(Fraction(2, a + 2))}$",
        ]
        ex_zh = rf"两边对 $x$ 求导得 $2x + {a}(y + xy') + 2yy' = 0$，代入 $(1,1)$ 得 $({2 + a}) + ({a + 2})y' = 0 \implies y' = -1$。"
        ex_en = rf"Differentiating gives $2x + {a}y + {a}xy' + 2yy' = 0$; at $(1,1)$, $y' = -1$."
    else:
        b = rng.choice([2, 3, 5])
        s_zh = (
            rf"隐函数方程 $e^y + {b}xy = e$ 确定 $y = y(x)$，求在点 $(0, 1)$ 处的切线斜率 $y'(0)$："
        )
        s_en = rf"Implicitly differentiate $e^y + {b}xy = e$ to find $y'$ at $(0, 1)$:"
        c_zh = rf"$-{b}e^{{-1}}$"
        c_en = rf"$-{b}e^{{-1}}$"
        d_zh = [rf"${b}e^{{-1}}$", "$-1$", rf"$-{b}$"]
        d_en = [rf"${b}e^{{-1}}$", "$-1$", rf"$-{b}$"]
        ex_zh = rf"对 $x$ 求导得 $e^y y' + {b}(y + xy') = 0$，代入 $(0, 1)$ 得 $e y' + {b} = 0 \implies y'(0) = -{b}e^{{-1}}$。"
        ex_en = rf"Differentiating gives $e^y y' + {b}y + {b}xy' = 0$; at $(0, 1)$, $ey' + {b} = 0 \implies y' = -{b}e^{{-1}}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_implicit_y_prime_miss", "chain_rule_missing_inner", "coefficient_dropped"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（视 $y$ 为 $x$ 的函数）：等式两边同时对 $x$ 求导。",
            r"第2步（防漏乘积项）：含 $xy$ 或 $e^y$ 项必须用乘积法则与链式法则补乘 $y'$。",
            r"第3步（先代点再解）：核对点在曲线上且 $F_y\ne0$，再把 $(x_0,y_0)$ 代入求导后的方程解 $y'$。",
        ),
    )


def _uc_u03_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        s_zh = rf"设 $f$ 在 $[0,1]$ 连续、在 $(0,1)$ 可导。要借助罗尔定理证明方程 $f'(x) + {a}f(x) = 0$ 在 $(0, 1)$ 内至少有一实根（已知 $f(0) = f(1) = 0$ 或更一般 $f(0) = e^{{{a}}}f(1)$），应构造的微分方程积分因子还原辅助函数 $F(x)$ 是："
        s_en = rf"Let $f$ be continuous on $[0,1]$ and differentiable on $(0,1)$. To prove $f'(x) + {a}f(x) = 0$ has a root in $(0, 1)$ via Rolle's theorem (given $f(0) = e^{{{a}}}f(1)$), which auxiliary function gives the desired derivative?"
        c_zh = rf"$F(x) = e^{{{a}x}} f(x)$"
        c_en = rf"$F(x) = e^{{{a}x}} f(x)$"
        d_zh = [
            rf"$F(x) = e^{{-{a}x}} f(x)$",
            rf"$F(x) = x^{{{a}}} f(x)$",
            rf"$F(x) = f(x) + {a}x$",
        ]
        d_en = [
            rf"$F(x) = e^{{-{a}x}} f(x)$",
            rf"$F(x) = x^{{{a}}} f(x)$",
            rf"$F(x) = f(x) + {a}x$",
        ]
        ex_zh = rf"一阶线性方程积分因子为 $e^{{\int {a}\,dx}} = e^{{{a}x}}$，求导得 $F'(x) = e^{{{a}x}}[f'(x) + {a}f(x)]$ 且 $F(0)=F(1)$。"
        ex_en = rf"Integrating factor $e^{{{a}x}}$ gives $F'(x) = e^{{{a}x}}(f'(x) + {a}f(x))$ with $F(0) = F(1)$."
    else:
        k = rng.choice([2, 3, 4])
        s_zh = rf"设 $0<a<b$，$f$ 在 $[a,b]$ 连续、在 $(a,b)$ 可导，$f(a)=f(b)=0$。为应用罗尔定理证明 $x f'(x) + {k} f(x) = 0$ 在 $(a,b)$ 内有根，哪个辅助函数的导数可写成左端乘以非零因子？"
        s_en = rf"Assume $0<a<b$, $f$ continuous on $[a,b]$ and differentiable on $(a,b)$, with $f(a)=f(b)=0$. For Rolle's theorem, which auxiliary function $F(x)$ converts $xf'(x) + {k}f(x) = 0$ into $F'(x) = 0$?"
        c_zh = rf"$F(x) = x^{{{k}}} f(x)$"
        c_en = rf"$F(x) = x^{{{k}}} f(x)$"
        d_zh = [
            rf"$F(x) = x^{{-{k}}} f(x)$",
            rf"$F(x) = e^{{{k}x}} f(x)$",
            rf"$F(x) = x^{{{k + 1}}} f(x)$",
        ]
        d_en = [
            rf"$F(x) = x^{{-{k}}} f(x)$",
            rf"$F(x) = e^{{{k}x}} f(x)$",
            rf"$F(x) = x^{{{k + 1}}} f(x)$",
        ]
        ex_zh = rf"辅助函数两端值均为零。将方程化为 $f'(x) + \frac{{{k}}}{{x}}f(x) = 0$，积分因子 $e^{{\int ({k}/x)dx}} = x^{{{k}}}$，于是 $(x^{{{k}}}f(x))' = x^{{{k}-1}}(xf'(x)+{k}f(x))$。"
        ex_en = rf"Equal endpoint values follow from the two zeros. The factor $e^{{\int ({k}/x)dx}} = x^{{{k}}}$ yields $(x^{{{k}}}f(x))' = x^{{{k}-1}}(xf'+{k}f)$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_ivt_rolle_endpt_miss",
            "uc_domain_comp_inv_miss",
            "chain_rule_missing_inner",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（化为线性标准型）：写出 $f'(x) + P(x)f(x) = 0$ 中的系数函数 $P(x)$。",
            r"第2步（算积分因子）：计算 $\mu(x) = e^{\int P(x)dx}$，构造 $F(x) = \mu(x)f(x)$。",
            r"第3步（求导验边界）：验证 $F'(x) = \mu(x)[f'(x)+P(x)f(x)]$ 与端点 $F(a)=F(b)$。",
        ),
    )


def _uc_u03_t05_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 5])
        s_zh = rf"考察洛必达法则三大前提：为何对极限 $\lim_{{x\to \infty}} \frac{{{k}x + \sin x}}{{x}}$不能套用洛必达法则求导成 $\lim_{{x\to\infty}} ({k} + \cos x)$？"
        s_en = rf"Why does L'Hopital's rule fail on $\lim_{{x\to\infty}} \frac{{{k}x + \sin x}}{{x}}$ even though it is $\infty/\infty$?"
        c_zh = rf"违反“导数比极限存在”前提：${k} + \cos x$ 振荡而无极限，但原极限本身存在"
        c_en = rf"Ratio of derivatives ${k} + \cos x$ oscillates without limit, while the original limit equals ${k}$"
        d_zh = [
            r"因为 $\infty/\infty$ 型根本不能使用洛必达法则",
            r"导数比极限不存在，故原极限必定也不存在",
            r"因为分子分母在 $\infty$ 邻域不可导",
        ]
        d_en = [
            r"L'Hopital's rule applies only to $0/0$ forms",
            r"Oscillation of $f'/g'$ forces the original limit not to exist",
            r"Numerator and denominator are not differentiable",
        ]
        ex_zh = rf"在其余前提满足时，洛必达法则保证「导数比极限存在 $\implies$ 原极限存在且相等」，导数比振荡不能逆推原极限不存在，应拆为 ${k} + \frac{{\sin x}}{{x}} \to {k}$。"
        ex_en = rf"When $f'/g'$ oscillates without a limit, L'Hopital is inconclusive; dividing by $x$ directly gives ${k}$."
    else:
        a = rng.choice([2, 4, 6])
        s_zh = rf"评估极限 $\lim_{{x\to 1}} \frac{{x^2 + {a}}}{{x + 1}}$ 时若误用洛必达法则分子分母分别求导得 $\frac{{2x}}{{1}} \to 2$，错误出在违反了哪一条洛必达法则前提？"
        s_en = rf"Differentiating top and bottom of $\lim_{{x\to 1}} \frac{{x^2 + {a}}}{{x + 1}}$ wrongly gives $2$. Which L'Hopital premise is violated?"
        c_zh = rf"违反“$0/0$ 或 $\infty/\infty$ 未定式”前提：代入 $x=1$ 为确定比值 $\frac{{{a + 1}}}{{2}}$"
        c_en = rf"Not an indeterminate $0/0$ or $\infty/\infty$ form: direct substitution gives $\frac{{{a + 1}}}{{2}}$"
        d_zh = [
            r"违反了去心邻域可导前提",
            r"违反了导数比极限存在前提",
            r"求导计算出错，正确结果确为 $2$",
        ]
        d_en = [
            r"Violates differentiability near $x = 1$",
            r"Violates existence of $\lim f'/g'$",
            r"The true limit really is $2$",
        ]
        ex_zh = rf"分母在 $x\to 1$ 时趋于 $2 \neq 0$，并非未定式，绝不可套用洛必达法则，直接代入得 $\frac{{{a + 1}}}{{2}}$。"
        ex_en = rf"The quotient is determinate at $x = 1$, evaluating directly to $\frac{{{a + 1}}}{{2}}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_lhopital_not_indet",
            "uc_lhopital_dne_converse",
            "uc_limit_arith_exist_req",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（判未定式）：每次求导前必须先检验是否为 $0/0$ 或 $\infty/\infty$。",
            r"第2步（检去心可导）：确认去心邻域内可导且 $g'(x) \neq 0$。",
            r"第3步（知极限逆推禁区）：$\lim f'/g'$ 不存在时绝不能反推原极限不存在。",
        ),
    )


def _uc_u03_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        exact = Fraction(a - 6 * a * a, 12)
        s_zh = rf"按“上下同阶”原则用泰勒展开求解极限 $\lim_{{x\to 0}} \frac{{\ln(1 + {a}x^2) - {2 * a}(1 - \cos x)}}{{x^4}}$："
        s_en = rf"Match denominator order $x^4$ via Taylor expansion to evaluate $\lim_{{x\to 0}} \frac{{\ln(1 + {a}x^2) - {2 * a}(1 - \cos x)}}{{x^4}}$:"
        c_zh = rf"${fmt_frac(exact)}$"
        c_en = rf"${fmt_frac(exact)}$"
        d_zh = ["$0$", rf"${fmt_frac(Fraction(-a * a, 2))}$", rf"${fmt_frac(-exact)}$"]
        d_en = ["$0$", rf"${fmt_frac(Fraction(-a * a, 2))}$", rf"${fmt_frac(-exact)}$"]
        ex_zh = rf"分母为 $x^4$，展开至 $x^4$：$\ln(1+{a}x^2)={a}x^2-\frac{{{a * a}}}{{2}}x^4+o(x^4)$，${2 * a}(1-\cos x)={a}x^2-\frac{{{a}}}{{12}}x^4+o(x^4)$，相减得 ${fmt_frac(exact)}$。"
        ex_en = rf"Expanding both numerator terms to $x^4$ cancels $x^2$ and leaves coefficient ${fmt_frac(exact)}$."
    else:
        c = rng.choice([1, 2, 3])
        # (cos(cx) - 1 + c^2 x^2 / 2) / x^4 = c^4 / 24
        exact = Fraction(c**4, 24)
        s_zh = rf"按“上下同阶”原则展开至 $x^4$ 阶求极限 $\lim_{{x\to 0}} \frac{{\cos({c}x) - 1 + \frac{{{c * c}}}{{2}}x^2}}{{x^4}}$："
        s_en = rf"Using Taylor expansion up to $x^4$, evaluate $\lim_{{x\to 0}} \frac{{\cos({c}x) - 1 + \frac{{{c * c}}}{{2}}x^2}}{{x^4}}$:"
        c_zh = rf"${fmt_frac(exact)}$"
        c_en = rf"${fmt_frac(exact)}$"
        d_zh = ["$0$", rf"$-{fmt_frac(exact)}$", rf"${fmt_frac(Fraction(c**4, 6))}$"]
        d_en = ["$0$", rf"$-{fmt_frac(exact)}$", rf"${fmt_frac(Fraction(c**4, 6))}$"]
        ex_zh = rf"由 $\cos({c}x) = 1 - \frac{{{c * c}}}{{2}}x^2 + \frac{{{c**4}}}{{24}}x^4 + o(x^4)$，抵消前两项后比 $x^4$ 得 ${fmt_frac(exact)}$。"
        ex_en = rf"Expanding $\cos({c}x)$ to $x^4$ cancels $1 - \frac{{{c * c}}}{{2}}x^2$ and leaves $\frac{{{c**4}}}{{24}} = {fmt_frac(exact)}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_taylor_remainder_order", "uc_equiv_inf_in_sum", "coefficient_dropped"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定分母阶数）：先看分母幂次 $x^m$，确定分子各项目标展开阶数 $m$。",
            r"第2步（逐项展开至同阶）：写出直到 $o(x^m)$ 的泰勒多项式。",
            r"第3步（合并抵消求比）：低阶项完全相消后提取 $x^m$ 系数。",
        ),
    )


def _uc_u04_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        s_zh = rf"考察原函数是否存在。对于分段函数 $f(x) = \begin{{cases}} -{a}, & x < 0 \\ {a}, & x \ge 0 \end{{cases}}$，在包含 $0$ 的区间 $(-1, 1)$ 上："
        s_en = rf"For $f(x) = -{a}$ ($x < 0$), $f(x) = {a}$ ($x \ge 0$) on $(-1, 1)$:"
        c_zh = r"不存在原函数"
        c_en = r"Has no antiderivative on $(-1, 1)$"
        d_zh = [
            rf"存在原函数 $F(x) = {a}\lvert x\rvert + C$",
            r"只要在区间内有界且分片连续就必定存在原函数",
            r"仅在 $x=0$ 处改写函数值即可造出原函数",
        ]
        d_en = [
            rf"$F(x) = {a}|x| + C$ is a valid antiderivative everywhere on $(-1, 1)$",
            r"Every piecewise continuous bounded function has an antiderivative",
            r"Changing $f(0)$ alone creates an antiderivative on $(-1, 1)$",
        ]
        ex_zh = (
            r"连续函数必有原函数。这里左右两侧函数值异号，却取不到中间值零，与导数的介值性矛盾。"
        )
        ex_en = r"Continuous functions possess antiderivatives, whereas jump discontinuities violate Darboux's theorem for derivatives."
    else:
        c = rng.choice([2, 3, 4])
        s_zh = rf"若 $F_1(x)$ 与 $F_2(x)$ 均为连续函数 $f(x) = {c}x$ 在区间 $(-\infty, +\infty)$ 上的原函数，则在几何上 $F_1(x)$ 与 $F_2(x)$ 的图像必有什么关系？"
        s_en = rf"If $F_1(x)$ and $F_2(x)$ are two antiderivatives of $f(x) = {c}x$ on $\mathbb{{R}}$, which relationship must hold between their graphs?"
        c_zh = r"两者之差恒为某个常数 $C$，几何上是同一族曲线沿铅直方向上下平移"
        c_en = r"They differ by a constant $C$, representing vertical translates of the same curve family"
        d_zh = [
            r"两曲线沿水平方向左右平移相差常数 $C$",
            r"在区间内只能有唯一一个原函数，不存在 $+C$",
            r"两者之比恒为常数 $C$",
        ]
        d_en = [
            r"They are horizontal shifts of one another",
            r"Antiderivatives are unique without $+C$",
            r"Their ratio is constant",
        ]
        ex_zh = r"同一区间上任意两个原函数相差一个常数 $C$，因此不定积分表示一族互相铅直平移的积分曲线。"
        ex_en = r"On an interval, any two antiderivatives differ by an additive constant $+C$ (vertical shift)."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_indef_const_c_missing",
            "uc_discontinuity_type_err",
            "uc_diff_vs_cont_converse",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（牢记存在定理）：区间上连续函数必有原函数；区间内部有跳跃或可去间断点时，导数的介值性排除了原函数的存在。",
            r"第2步（理解 $+C$ 几何意义）：$F(x)+C$ 代表沿着 $y$ 轴上下平移的曲线族。",
            r"第3步（排除错构）：尖点函数 $|x|$ 在 $0$ 不可导，不能作跳跃函数原函数。",
        ),
    )


def _uc_u04_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        b = rng.choice([1, 4])
        s_zh = rf"利用线性内层 $ax+b$ 凑微分标准计算不定积分 $\int \cos({a}x + {b})\,dx$："
        s_en = rf"Evaluate $\int \cos({a}x + {b})\,dx$ by linear $u$-substitution:"
        c_zh = rf"$\frac{{1}}{{{a}}}\sin({a}x + {b}) + C$"
        c_en = rf"$\frac{{1}}{{{a}}}\sin({a}x + {b}) + C$"
        d_zh = [
            rf"${a}\sin({a}x + {b}) + C$",
            rf"$-\frac{{1}}{{{a}}}\sin({a}x + {b}) + C$",
            rf"$\frac{{1}}{{{a}}}\sin({a}x + {b})$",
        ]
        d_en = [
            rf"${a}\sin({a}x + {b}) + C$",
            rf"$-\frac{{1}}{{{a}}}\sin({a}x + {b}) + C$",
            rf"$\frac{{1}}{{{a}}}\sin({a}x + {b})$",
        ]
        ex_zh = rf"凑微分 $dx = \frac{{1}}{{{a}}}d({a}x+{b})$，原积分化为 $\frac{{1}}{{{a}}}\int \cos u\,du = \frac{{1}}{{{a}}}\sin({a}x+{b}) + C$。"
        ex_en = rf"Substitute $u = {a}x + {b}$ ($dx = du/{a}$) to get $\frac{{1}}{{{a}}}\sin({a}x+{b}) + C$."
    else:
        k = rng.choice([2, 3, 4])
        s_zh = rf"利用凑微分标准计算含反三角结构的不定积分 $\int \frac{{1}}{{1 + ({k}x)^2}}\,dx$："
        s_en = rf"Evaluate $\int \frac{{1}}{{1 + ({k}x)^2}}\,dx$ via substitution:"
        c_zh = rf"$\frac{{1}}{{{k}}}\arctan({k}x) + C$"
        c_en = rf"$\frac{{1}}{{{k}}}\arctan({k}x) + C$"
        d_zh = [
            rf"$\arctan({k}x) + C$",
            rf"${k}\arctan({k}x) + C$",
            rf"$\frac{{1}}{{{k}}}\ln(1 + {k * k}x^2) + C$",
        ]
        d_en = [
            rf"$\arctan({k}x) + C$",
            rf"${k}\arctan({k}x) + C$",
            rf"$\frac{{1}}{{{k}}}\ln(1 + {k * k}x^2) + C$",
        ]
        ex_zh = rf"令 $u = {k}x$，则 $dx = \frac{{1}}{{{k}}}du$，故 $\frac{{1}}{{{k}}}\int \frac{{du}}{{1+u^2}} = \frac{{1}}{{{k}}}\arctan({k}x) + C$。"
        ex_en = rf"Setting $u = {k}x$ ($dx = du/{k}$) yields $\frac{{1}}{{{k}}}\arctan({k}x) + C$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("coefficient_dropped", "uc_indef_const_c_missing", "uc_antideriv_abs_ln_miss"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（识别内层线性）：当 $a\ne0$ 时，令 $u = ax + b$，写出 $du = a\,dx$。",
            r"第2步（补出倒数因子）：将 $dx$ 替换为 $\frac{1}{a}du$（严防乘反或漏除 $a$）。",
            r"第3步（套表并加 $+C$）：套用基本积分公式并加上任意常数 $+C$。",
        ),
    )


def _uc_u04_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        s_zh = rf"用分部积分标准计算不定积分 $\int x e^{{{a}x}}\,dx$，结果为："
        s_en = rf"Use integration by parts to evaluate $\int x e^{{{a}x}}\,dx$:"
        c_zh = rf"$\frac{{x}}{{{a}}}e^{{{a}x}} - \frac{{1}}{{{a * a}}}e^{{{a}x}} + C$"
        c_en = rf"$\frac{{x}}{{{a}}}e^{{{a}x}} - \frac{{1}}{{{a * a}}}e^{{{a}x}} + C$"
        d_zh = [
            rf"$\frac{{x}}{{{a}}}e^{{{a}x}} + \frac{{1}}{{{a * a}}}e^{{{a}x}} + C$",
            rf"$x e^{{{a}x}} - e^{{{a}x}} + C$",
            rf"$\frac{{x}}{{{a}}}e^{{{a}x}} - \frac{{1}}{{{a}}}e^{{{a}x}} + C$",
        ]
        d_en = [
            rf"$\frac{{x}}{{{a}}}e^{{{a}x}} + \frac{{1}}{{{a * a}}}e^{{{a}x}} + C$",
            rf"$x e^{{{a}x}} - e^{{{a}x}} + C$",
            rf"$\frac{{x}}{{{a}}}e^{{{a}x}} - \frac{{1}}{{{a}}}e^{{{a}x}} + C$",
        ]
        ex_zh = rf"按“反对幂指三”取 $u=x, dv=e^{{{a}x}}dx$（$v=\frac{{1}}{{{a}}}e^{{{a}x}}$），得 $\frac{{x}}{{{a}}}e^{{{a}x}} - \int \frac{{1}}{{{a}}}e^{{{a}x}}dx = \frac{{x}}{{{a}}}e^{{{a}x}} - \frac{{1}}{{{a * a}}}e^{{{a}x}} + C$。"
        ex_en = rf"Choose $u = x, dv = e^{{{a}x}}dx$; integrating by parts once yields $\left(\frac{{x}}{{{a}}} - \frac{{1}}{{{a * a}}}\right)e^{{{a}x}} + C$."
    else:
        k = rng.choice([2, 3, 4])
        s_zh = rf"用分部积分标准计算 $\int \ln({k}x)\,dx$（$x > 0$），结果为："
        s_en = rf"Evaluate $\int \ln({k}x)\,dx$ ($x > 0$) using integration by parts:"
        c_zh = rf"$x\ln({k}x) - x + C$"
        c_en = rf"$x\ln({k}x) - x + C$"
        d_zh = [
            rf"$x\ln({k}x) + x + C$",
            rf"$\frac{{1}}{{{k}x}} + C$",
            rf"$x\ln({k}x) - {k}x + C$",
        ]
        d_en = [
            rf"$x\ln({k}x) + x + C$",
            rf"$\frac{{1}}{{{k}x}} + C$",
            rf"$x\ln({k}x) - {k}x + C$",
        ]
        ex_zh = rf"取 $u = \ln({k}x), dv = dx \implies v = x, du = \frac{{1}}{{x}}dx$，得 $x\ln({k}x) - \int 1\,dx = x\ln({k}x) - x + C$。"
        ex_en = rf"With $u = \ln({k}x), dv = dx$, $uv - \int v\,du = x\ln({k}x) - x + C$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_ibp_sign_or_uv_swap", "coefficient_dropped", "trig_function_swap"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（选定 $u, dv$）：遵循「反对幂指三」顺序优先把指数/三角放入 $dv$，把对数/反三角/幂留作 $u$。",
            r"第2步（套分部公式）：$\int u\,dv = uv - \int v\,du$，切记中间为减号。",
            r"第3步（求导验算）：对结果求导核对是否还原被积函数。",
        ),
    )


def _uc_u05_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        p = a * 2
        s_zh = rf"利用变上下限积分求导公式，计算 $\frac{{d}}{{dx}} \int_{{0}}^{{x^{{{a}}}}} \cos t\,dt$："
        s_en = rf"Evaluate the derivative $\frac{{d}}{{dx}} \int_{{0}}^{{x^{{{a}}}}} \cos t\,dt$:"
        c_zh = rf"${a}x^{{{a - 1}}}\cos(x^{{{a}}})$"
        c_en = rf"${a}x^{{{a - 1}}}\cos(x^{{{a}}})$"
        d_zh = [
            rf"$\cos(x^{{{a}}})$",
            rf"$-{a}x^{{{a - 1}}}\cos(x^{{{a}}})$",
            rf"${a}x^{{{a - 1}}}\sin(x^{{{a}}})$",
        ]
        d_en = [
            rf"$\cos(x^{{{a}}})$",
            rf"$-{a}x^{{{a - 1}}}\cos(x^{{{a}}})$",
            rf"${a}x^{{{a - 1}}}\sin(x^{{{a}}})$",
        ]
        ex_zh = rf"由 $\frac{{d}}{{dx}}\int_a^{{g(x)}} f(t)dt = f(g(x))g'(x)$，得 $\cos(x^{{{a}}})\cdot {a}x^{{{a - 1}}}$。"
        ex_en = rf"By the Fundamental Theorem plus chain rule, $\cos(x^{{{a}}}) \cdot (x^{{{a}}})' = {a}x^{{{a - 1}}}\cos(x^{{{a}}})$."
    else:
        k = rng.choice([2, 3, 5])
        s_zh = rf"计算双变限积分导数 $\frac{{d}}{{dx}} \int_{{x}}^{{{k}x}} e^{{t^2}}\,dt$："
        s_en = rf"Compute $\frac{{d}}{{dx}} \int_{{x}}^{{{k}x}} e^{{t^2}}\,dt$:"
        c_zh = rf"${k}e^{{{k * k}x^2}} - e^{{x^2}}$"
        c_en = rf"${k}e^{{{k * k}x^2}} - e^{{x^2}}$"
        d_zh = [
            rf"$e^{{{k * k}x^2}} - e^{{x^2}}$",
            rf"${k}e^{{{k * k}x^2}} + e^{{x^2}}$",
            rf"$e^{{x^2}} - {k}e^{{{k * k}x^2}}$",
        ]
        d_en = [
            rf"$e^{{{k * k}x^2}} - e^{{x^2}}$",
            rf"${k}e^{{{k * k}x^2}} + e^{{x^2}}$",
            rf"$e^{{x^2}} - {k}e^{{{k * k}x^2}}$",
        ]
        ex_zh = rf"按 $\Phi'(x) = f(g(x))g'(x) - f(h(x))h'(x)$，上限 $g(x)={k}x$ 导数为 ${k}$，下限 $h(x)=x$ 导数为 $1$，得 ${k}e^{{{k * k}x^2}} - e^{{x^2}}$。"
        ex_en = rf"Apply $f(g(x))g'(x) - f(h(x))h'(x)$ with $g(x)={k}x$ and $h(x)=x$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_var_upper_int_chain",
            "chain_rule_missing_inner",
            "integral_bounds_not_updated",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（分离被积变量）：确保被积函数中只含哑变量 $t$ 而无 $x$。",
            r"第2步（代入上下限）：分别写出 $f(g(x))$ 与 $f(h(x))$。",
            r"第3步（链式补导数）：乘以上限导数 $g'(x)$ 减去乘以下限导数 $h'(x)$。",
        ),
    )


def _uc_u05_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 4, 6])
        ans = Fraction(a * a, 4)
        s_zh = rf"运用三角代换同步更新上下限求定积分 $\int_0^{{{a}}} \sqrt{{{a * a} - x^2}}\,dx$（令 $x = {a}\sin t,\ 0\le t\le\pi/2$）："
        s_en = rf"Use $x = {a}\sin t,\ 0\le t\le\pi/2$ with updated bounds to evaluate $\int_0^{{{a}}} \sqrt{{{a * a} - x^2}}\,dx$:"
        c_zh = rf"${fmt_frac(ans)}\pi$"
        c_en = rf"${fmt_frac(ans)}\pi$"
        d_zh = [
            rf"${a * a}\pi$",
            rf"${fmt_frac(Fraction(a * a, 2))}\pi$",
            rf"${fmt_frac(Fraction(a, 4))}\pi$",
        ]
        d_en = [
            rf"${a * a}\pi$",
            rf"${fmt_frac(Fraction(a * a, 2))}\pi$",
            rf"${fmt_frac(Fraction(a, 4))}\pi$",
        ]
        ex_zh = rf"换元 $x={a}\sin t$：$x=0\implies t=0$，$x={a}\implies t=\frac{{\pi}}{{2}}$，积分化为 ${a * a}\int_0^{{\pi/2}}\cos^2 t\,dt = {fmt_frac(ans)}\pi$。"
        ex_en = rf"Bounds map $[0,{a}] \to [0, \pi/2]$; ${a * a}\int_0^{{\pi/2}} \cos^2 t\,dt = {fmt_frac(ans)}\pi$."
    else:
        k = rng.choice([3, 8, 15])
        # int_0^1 2x / (1 + x^2) dx = ln 2; let's use int_0^{sqrt(k)} 2x (x^2 + 1) dx or int_1^2 2x / (x^2 + k) dx
        s_zh = rf"利用凑微换元同步更新上下限求定积分 $\int_{{0}}^{{1}} \frac{{2x}}{{x^2 + {k}}}\,dx$（令 $u = x^2 + {k}$）："
        s_en = rf"Evaluate $\int_{{0}}^{{1}} \frac{{2x}}{{x^2 + {k}}}\,dx$ by substituting $u = x^2 + {k}$ and updating bounds:"
        c_zh = rf"$\ln\frac{{{k + 1}}}{{{k}}}$"
        c_en = rf"$\ln\frac{{{k + 1}}}{{{k}}}$"
        d_zh = [
            rf"$\ln\frac{{{k}}}{{{k + 1}}}$",
            rf"$\ln({k + 1})$",
            rf"$2\ln\frac{{{k + 1}}}{{{k}}}$",
        ]
        d_en = [
            rf"$\ln\frac{{{k}}}{{{k + 1}}}$",
            rf"$\ln({k + 1})$",
            rf"$2\ln\frac{{{k + 1}}}{{{k}}}$",
        ]
        ex_zh = rf"令 $u = x^2+{k}$，下限 $x=0\implies u={k}$，上限 $x=1\implies u={k + 1}$，得 $\int_{{{k}}}^{{{k + 1}}} \frac{{du}}{{u}} = \ln\frac{{{k + 1}}}{{{k}}}$。"
        ex_en = rf"With $u = x^2+{k}$, $u$ runs from ${k}$ to ${k + 1}$, giving $\ln\frac{{{k + 1}}}{{{k}}}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "integral_bounds_not_updated",
            "uc_subst_sqrt_quad_sign",
            "coefficient_dropped",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定换元关系）：设 $u = \varphi(x)$ 并求出微分关系 $dx \leftrightarrow du$。",
            r"第2步（同步改上下限）：$x=a \to u=\varphi(a)$，$x=b \to u=\varphi(b)$，严禁混用原限。",
            r"第3步（新变量求值）：直接在新限上用牛顿-莱布尼茨公式求值，无需回代 $x$。",
        ),
    )


def _uc_u05_t10_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        s_zh = rf"考察含区间内部无界瑕点的广义积分 $\int_{{-{a}}}^{{{a}}} \frac{{1}}{{x^2}}\,dx$，正确的诊断与结论是："
        s_en = rf"Examine the improper integral $\int_{{-{a}}}^{{{a}}} \frac{{1}}{{x^2}}\,dx$ with an interior singularity:"
        c_zh = r"在 $x=0$ 处分开后两段各自发散"
        c_en = r"Both one-sided integrals at $x=0$ diverge"
        d_zh = [
            rf"收敛，且由牛顿-莱布尼茨公式直接得 $-\frac{{2}}{{{a}}}$",
            r"收敛于 $0$，因为被积函数在对称区间上是偶函数",
            r"取柯西主值即可代表积分收敛",
        ]
        d_en = [
            rf"Converges to $-2/{a}$ by direct Fundamental Theorem evaluation",
            r"Converges to $0$ by symmetry",
            r"Cauchy principal value implies ordinary convergence",
        ]
        ex_zh = rf"$x=0$ 为区间 $(-{a},{a})$ 内部无穷间断点，被积函数恒正而错误直代竟得负值 $-\frac{{2}}{{{a}}}$！拆分后 $p=2 > 1$ 故发散。"
        ex_en = r"Integrate up to distance $\varepsilon$ from the singularity on either side. Each part grows like $1/\varepsilon$, so both diverge."
    else:
        b = rng.choice([2, 3, 4])
        s_zh = rf"判断含区间内部瑕点 $x = 0$ 的反常积分 $\int_{{-1}}^{{{b}}} \frac{{1}}{{x}}\,dx$ 的敛散性："
        s_en = rf"Determine convergence of $\int_{{-1}}^{{{b}}} \frac{{1}}{{x}}\,dx$ across interior singularity $x = 0$:"
        c_zh = r"在 $0$ 的左右两侧分别发散"
        c_en = r"Diverges: splitting at $x = 0$ yields two divergent integrals ($p=1$)"
        d_zh = [
            rf"收敛于 $\ln {b}$，因为 $\ln\lvert x\rvert\big|_{{-1}}^{{{b}}} = \ln {b}$",
            r"收敛于 $0$",
            r"仅左段发散、右段收敛",
        ]
        d_en = [
            rf"Converges to $\ln {b}$ via $\ln|x|$ across $0$",
            r"Converges to $0$",
            r"Only the left half diverges",
        ]
        ex_zh = rf"必须在瑕点 $0$ 拆成两段独立反常积分：要求两段同时收敛原积分才收敛，此处均发散（$\ln {b}$ 只是柯西主值）。"
        ex_en = r"Both one-sided improper integrals around $0$ diverge ($p=1$), so the integral diverges."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_improper_sing_missed",
            "uc_improper_cauchy_pv_mix",
            "uc_one_sided_lim_sign",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（扫描区间内瑕点）：在 $[a, b]$ 上找出分母为零或无界的所有点。",
            r"第2步（在瑕点拆段）：拆成 $\int_a^c + \int_c^b$，严禁跨瑕点直套牛顿-莱布尼茨公式。",
            r"第3步（独立判敛）：两段同时独立收敛才收敛，不可用对称抵消的柯西主值替代。",
        ),
    )


def _uc_u06_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        # Area between y = x^2 and y = a x: intersection at x = 0, x = a. Area = a^3 / 6
        ans = Fraction(a**3, 6)
        s_zh = rf"求抛物线 $y = x^2$ 与直线 $y = {a}x$ 围成封闭平面图形的面积："
        s_en = rf"Find the area enclosed by $y = x^2$ and $y = {a}x$:"
        c_zh = rf"${fmt_frac(ans)}$"
        c_en = rf"${fmt_frac(ans)}$"
        d_zh = [
            rf"${fmt_frac(-ans)}$",
            rf"${fmt_frac(Fraction(a**3, 2))}$",
            f"${fmt_frac(Fraction(5 * a**3, 6))}$",
        ]
        d_en = [
            rf"${fmt_frac(-ans)}$",
            rf"${fmt_frac(Fraction(a**3, 2))}$",
            f"${fmt_frac(Fraction(5 * a**3, 6))}$",
        ]
        ex_zh = rf"联立交点 $x=0$ 与 $x={a}$，在 $[0,{a}]$ 上直线在上方，面积 $S = \int_0^{{{a}}} ({a}x - x^2)dx = {fmt_frac(ans)}$。"
        ex_en = rf"Intersections are $x=0$ and $x={a}$; $\int_0^{{{a}}} ({a}x - x^2)\,dx = {fmt_frac(ans)}$."
    else:
        b = rng.choice([2, 4, 6])
        # Area between x = y^2 and x = b y -> same integral int_0^b (by - y^2) dy = b^3 / 6
        ans = Fraction(b**3, 6)
        s_zh = rf"以 $y$ 为积分变量免拆段，计算曲线 $x = y^2$ 与直线 $x = {b}y$ 所围封闭平面图形的面积："
        s_en = (
            rf"Integrate with respect to $y$ to find the area enclosed by $x = y^2$ and $x = {b}y$:"
        )
        c_zh = rf"${fmt_frac(ans)}$"
        c_en = rf"${fmt_frac(ans)}$"
        d_zh = [rf"${fmt_frac(Fraction(b**3, 3))}$", rf"${fmt_frac(Fraction(b**3, 2))}$", "$0$"]
        d_en = [rf"${fmt_frac(Fraction(b**3, 3))}$", rf"${fmt_frac(Fraction(b**3, 2))}$", "$0$"]
        ex_zh = rf"以 $y$ 作积分变量在 $[0,{b}]$ 上右界 $x={b}y$、左界 $x=y^2$，面积 $\int_0^{{{b}}}({b}y-y^2)dy = {fmt_frac(ans)}$。"
        ex_en = rf"Integrating $({b}y - y^2)\,dy$ from $0$ to ${b}$ avoids splitting and gives ${fmt_frac(ans)}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_defint_signed_area_mix",
            "integral_bounds_not_updated",
            "uc_piecewise_abs_domain_err",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（联立求交点）：解方程组确定图形封闭边界交点。",
            r"第2步（优选积分轴）：选择无需拆段的 $x$ 型或 $y$ 型积分变量。",
            r"第3步（上减下或右减左）：确保被积函数恒非负再定积分。",
        ),
    )


def _uc_u06_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        h = rng.choice([2, 3, 4])
        # Volume of y = x^2 on [0, h] rotated around x-axis: pi * int_0^h x^4 dx = pi * h^5 / 5
        ans = Fraction(h**5, 5)
        s_zh = rf"由曲线 $y = x^2$、直线 $x = {h}$ 与 $x$ 轴围成的曲边梯形绕 $x$ 轴旋转一周，所得旋转体体积为："
        s_en = rf"Find the volume of revolution when the region under $y = x^2$ on $[0, {h}]$ is rotated around the $x$-axis:"
        c_zh = rf"${fmt_frac(ans)}\pi$"
        c_en = rf"${fmt_frac(ans)}\pi$"
        d_zh = [
            rf"${fmt_frac(Fraction(h**3, 3))}\pi$",
            rf"${fmt_frac(Fraction(2 * (h**4), 4))}\pi$",
            rf"${fmt_frac(ans)}$",
        ]
        d_en = [
            rf"${fmt_frac(Fraction(h**3, 3))}\pi$",
            rf"${fmt_frac(Fraction(2 * (h**4), 4))}\pi$",
            rf"${fmt_frac(ans)}$",
        ]
        ex_zh = rf"圆盘法体积 $V_x = \pi\int_0^{{{h}}} [f(x)]^2\,dx = \pi\int_0^{{{h}}} x^4\,dx = {fmt_frac(ans)}\pi$。"
        ex_en = rf"Disk method around $x$-axis: $V = \pi\int_0^{{{h}}} (x^2)^2\,dx = {fmt_frac(ans)}\pi$."
    else:
        r = rng.choice([1, 2, 3])
        # Region under y = x on [0, r] rotated around y-axis -> shell method: 2*pi * int_0^r x * x dx = 2/3 pi r^3
        ans = Fraction(2 * (r**3), 3)
        s_zh = rf"用柱壳法求直线 $y = x$、$x = {r}$ 与 $x$ 轴所围三角形绕 $y$ 轴旋转一周所得旋转体体积："
        s_en = rf"Use the cylindrical shell method to find the volume when the triangle under $y = x$ on $[0, {r}]$ rotates around the $y$-axis:"
        c_zh = rf"${fmt_frac(ans)}\pi$"
        c_en = rf"${fmt_frac(ans)}\pi$"
        d_zh = [
            rf"${fmt_frac(Fraction(r**3, 3))}\pi$",
            rf"${r**3}\pi$",
            rf"${fmt_frac(ans)}$",
        ]
        d_en = [
            rf"${fmt_frac(Fraction(r**3, 3))}\pi$",
            rf"${r**3}\pi$",
            rf"${fmt_frac(ans)}$",
        ]
        ex_zh = rf"柱壳法公式 $V_y = 2\pi\int_0^{{{r}}} x\cdot x\,dx = {fmt_frac(ans)}\pi$。"
        ex_en = rf"Cylindrical shells give $2\pi\int_0^{{{r}}} x\cdot x\,dx = {fmt_frac(ans)}\pi$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_rev_shell_vs_disk_mix",
            "uc_rev_vol_washer_sub_err",
            "integral_bounds_not_updated",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（选定旋转法）：绕 $x$ 轴常用垫圈法 $\pi(R^2-r^2)dx$（圆盘取 $r=0$）；绕 $y$ 轴可用柱壳法 $2\pi x y\,dx$。",
            r"第2步（核验因子）：圆盘法有 $\pi$ 与半径平方，柱壳法有 $2\pi$ 与半径乘高度。",
            r"第3步（定限积分）：按半径或高度的取值范围完成定积分，检验体积单位。",
        ),
    )


def _uc_u07_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        b = rng.choice([1, 5])
        s_zh = rf"用常数变易法求一阶线性微分方程 $y' + {a}y = {a * b}$ 的通解为："
        s_en = rf"Find the general solution of the first-order linear ODE $y' + {a}y = {a * b}$:"
        c_zh = rf"$y = C e^{{-{a}x}} + {b}$"
        c_en = rf"$y = C e^{{-{a}x}} + {b}$"
        d_zh = [
            rf"$y = C e^{{{a}x}} + {b}$",
            rf"$y = C e^{{-{a}x}}$",
            rf"$y = e^{{-{a}x}} + {b}$",
        ]
        d_en = [
            rf"$y = C e^{{{a}x}} + {b}$",
            rf"$y = C e^{{-{a}x}}$",
            rf"$y = e^{{-{a}x}} + {b}$",
        ]
        ex_zh = rf"设齐次解中的常数为待定函数，得到通解公式 $y = e^{{-{a}x}}\left(\int {a * b}e^{{{a}x}}dx + C\right) = e^{{-{a}x}}({b}e^{{{a}x}} + C) = Ce^{{-{a}x}} + {b}$。"
        ex_en = rf"Using $e^{{-{a}x}}(\int {a * b}e^{{{a}x}}dx + C)$ gives $Ce^{{-{a}x}} + {b}$."
    else:
        k = rng.choice([2, 3, 5])
        s_zh = rf"用常数变易法或积分因子法求一阶线性方程的通解 $y' - \frac{{1}}{{x}}y = {k}x$（$x > 0$）："
        s_en = rf"Find the general solution of $y' - \frac{{1}}{{x}}y = {k}x$ ($x > 0$) using the integrating factor formula:"
        c_zh = rf"$y = {k}x^2 + Cx$"
        c_en = rf"$y = {k}x^2 + Cx$"
        d_zh = [
            rf"$y = {k}x^2 + \frac{{C}}{{x}}$",
            rf"$y = {k}x + Cx$",
            rf"$y = {k}x^2$",
        ]
        d_en = [
            rf"$y = {k}x^2 + \frac{{C}}{{x}}$",
            rf"$y = {k}x + Cx$",
            rf"$y = {k}x^2$",
        ]
        ex_zh = rf"$P(x) = -\frac{{1}}{{x}}$ 得 $\int Pdx = -\ln x$，故通解 $y = x\left(\int {k}x \cdot \frac{{1}}{{x}}dx + C\right) = {k}x^2 + Cx$。"
        ex_en = rf"Integrating factor $1/x$ yields $y = x(\int {k}\,dx + C) = {k}x^2 + Cx$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_ode_linear_int_factor_sign",
            "uc_ode_homog_only",
            "uc_indef_const_c_missing",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（化标准形）：化为 $y' + P(x)y = Q(x)$，注意保留 $P(x)$ 正负号。",
            r"第2步（代入通解式）：$y = e^{-\int Pdx}(\int Q e^{\int Pdx}dx + C)$。",
            r"第3步（乘开 $+C$ 项）：$C$ 在大括号内，展开时必乘 $e^{-\int Pdx}$。",
        ),
    )


def _uc_u07_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        r = rng.choice([2, 3, 4])
        s_zh = rf"构造特征根为二重实根的二阶常系数齐次微分方程 $y'' - {2 * r}y' + {r * r}y = 0$ 的通解："
        s_en = rf"Find the general solution of $y'' - {2 * r}y' + {r * r}y = 0$ (repeated characteristic root):"
        c_zh = rf"$y = (C_1 + C_2 x)e^{{{r}x}}$"
        c_en = rf"$y = (C_1 + C_2 x)e^{{{r}x}}$"
        d_zh = [
            rf"$y = (C_1 + C_2)e^{{{r}x}}$",
            rf"$y = C_1 e^{{{r}x}} + C_2 e^{{-{r}x}}$",
            rf"$y = e^{{{r}x}}(C_1\cos x + C_2\sin x)$",
        ]
        d_en = [
            rf"$y = (C_1 + C_2)e^{{{r}x}}$",
            rf"$y = C_1 e^{{{r}x}} + C_2 e^{{-{r}x}}$",
            rf"$y = e^{{{r}x}}(C_1\cos x + C_2\sin x)$",
        ]
        ex_zh = rf"特征方程 $(\lambda - {r})^2 = 0$ 得二重实根 $\lambda_1=\lambda_2 = {r}$，可将首个解再乘 $x$，通解为 $(C_1 + C_2 x)e^{{{r}x}}$。"
        ex_en = rf"Double root $\lambda = {r}$ requires an $x$ factor: $(C_1 + C_2 x)e^{{{r}x}}$."
    else:
        alpha, beta = rng.choice([(1, 2), (2, 3), (3, 1)])
        b_coef = -2 * alpha
        c_coef = alpha * alpha + beta * beta
        s_zh = rf"特征方程为 $\lambda^2 {b_coef:+d}\lambda + {c_coef} = 0$（共轭复根 $\lambda = {alpha} \pm {beta}i$）的齐次微分方程通解为："
        s_en = rf"For characteristic equation $\lambda^2 {b_coef:+d}\lambda + {c_coef} = 0$ ($\lambda = {alpha} \pm {beta}i$), the general solution is:"
        c_zh = rf"$y = e^{{{alpha}x}}(C_1\cos {beta}x + C_2\sin {beta}x)$"
        c_en = rf"$y = e^{{{alpha}x}}(C_1\cos {beta}x + C_2\sin {beta}x)$"
        d_zh = [
            rf"$y = C_1\cos {beta}x + C_2\sin {beta}x$",
            rf"$y = e^{{-{alpha}x}}(C_1\cos {beta}x + C_2\sin {beta}x)$",
            rf"$y = (C_1 + C_2 x)e^{{{alpha}x}}$",
        ]
        d_en = [
            rf"$y = C_1\cos {beta}x + C_2\sin {beta}x$",
            rf"$y = e^{{-{alpha}x}}(C_1\cos {beta}x + C_2\sin {beta}x)$",
            rf"$y = (C_1 + C_2 x)e^{{{alpha}x}}$",
        ]
        ex_zh = rf"共轭复根 $\alpha \pm \beta i = {alpha} \pm {beta}i$ 对应通解 $e^{{\alpha x}}(C_1\cos\beta x + C_2\sin\beta x)$，不可漏乘 $e^{{{alpha}x}}$。"
        ex_en = rf"Complex conjugate roots $\alpha \pm \beta i$ yield $e^{{{alpha}x}}(C_1\cos {beta}x + C_2\sin {beta}x)$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_ode_char_root_mult", "uc_ode_superposition_err", "coefficient_dropped"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（列特征方程）：将 $y'', y', y$ 对应替换为 $\lambda^2, \lambda, 1$。",
            r"第2步（判别根型）：区分相异实根、二重实根、共轭复根三类情形。",
            r"第3步（构造通解）：二重根乘 $x$，复根提取实部指数因子 $e^{\alpha x}$。",
        ),
    )


def _uc_u07_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        # y'' - 3y' + 2y = a * e^(3x): char roots 1, 2 (3 is not a root).
        # y_p = A e^(3x) -> (9 - 9 + 2) A = a => A = a/2
        coef = Fraction(a, 2)
        s_zh = rf"求第一类非齐次常系数微分方程 $y'' - 3y' + 2y = {a}e^{{3x}}$ 的完整通解（齐通 + 特解）："
        s_en = rf"Find the complete general solution of $y'' - 3y' + 2y = {a}e^{{3x}}$:"
        c_zh = rf"$y = C_1 e^x + C_2 e^{{2x}} + {fmt_frac(coef)}e^{{3x}}$"
        c_en = rf"$y = C_1 e^x + C_2 e^{{2x}} + {fmt_frac(coef)}e^{{3x}}$"
        d_zh = [
            r"$y = C_1 e^x + C_2 e^{2x}$",
            rf"$y = C_1 e^x + C_2 e^{{2x}} + {fmt_frac(coef)}xe^{{3x}}$",
            rf"$y = C_1 e^x + C_2 e^{{2x}} + {a}e^{{3x}}$",
        ]
        d_en = [
            r"$y = C_1 e^x + C_2 e^{2x}$",
            rf"$y = C_1 e^x + C_2 e^{{2x}} + {fmt_frac(coef)}xe^{{3x}}$",
            rf"$y = C_1 e^x + C_2 e^{{2x}} + {a}e^{{3x}}$",
        ]
        ex_zh = rf"特征根 $1, 2 \neq 3$（共振重数 $k=0$），设特解 $y_p = Ae^{{3x}}$ 代回得 $(9-9+2)A = {a} \implies A = {fmt_frac(coef)}$，通解为齐通加特解。"
        ex_en = rf"Since $3$ is not a characteristic root, $y_p = Ae^{{3x}}$ gives $2A = {a} \implies A = {fmt_frac(coef)}$, added to the homogeneous solution."
    else:
        b = rng.choice([2, 4, 6])
        # y'' - 2y' + y = b e^x: char root r=1 has multiplicity 2 => y_p = A x^2 e^x, y_p'' - 2y_p' + y_p = 2A e^x = b e^x => A = b/2
        coef = Fraction(b, 2)
        s_zh = rf"针对共振情形求解非齐次微分方程 $y'' - 2y' + y = {b}e^x$ 的特解与完整通解："
        s_en = rf"Solve the resonant nonhomogeneous ODE $y'' - 2y' + y = {b}e^x$:"
        c_zh = rf"$y = (C_1 + C_2 x)e^x + {fmt_frac(coef)}x^2 e^x$"
        c_en = rf"$y = (C_1 + C_2 x)e^x + {fmt_frac(coef)}x^2 e^x$"
        d_zh = [
            rf"$y = (C_1 + C_2 x)e^x + {b}x^2e^x$",
            rf"$y = (C_1 + C_2 x)e^x - {b // 2}x^2e^x$",
            r"$y = (C_1 + C_2 x)e^x$",
        ]
        d_en = [
            rf"$y = (C_1 + C_2 x)e^x + {b}x^2e^x$",
            rf"$y = (C_1 + C_2 x)e^x - {b // 2}x^2e^x$",
            r"$y = (C_1 + C_2 x)e^x$",
        ]
        ex_zh = rf"特征根 $\lambda=1$ 为二重根（$k=2$），特解必设 $y_p = Ax^2e^x$，代回得 $2Ae^x = {b}e^x \implies A = {fmt_frac(coef)}$。"
        ex_en = rf"Because $1$ is a double root ($k=2$), $y_p = Ax^2 e^x$ gives $2A = {b} \implies A = {fmt_frac(coef)}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_ode_particular_resonance_k", "uc_ode_homog_only", "uc_ode_char_root_mult"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（先求齐次通解）：解出特征根并写出 $Y_{\text{齐}}$。",
            r"第2步（定特解共振次数 $k$）：比对自由项指数 $\alpha$ 在特征根中的重数 $k \in \{0,1,2\}$ 设出 $y_p$。",
            r"第3步（代回并相加）：代回原方程定系数后合写完整通解 $Y_{\text{齐}} + y_p$。",
        ),
    )


def _uc_u08_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        # (1, a, 0) x (0, 1, 2) = (2a, -2, 1)
        s_zh = rf"利用三阶行列式计算 $\vec{{a}} = (1, {a}, 0)$ 与 $\vec{{b}} = (0, 1, 2)$ 的向量积 $\vec{{a}} \times \vec{{b}}$："
        s_en = rf"Compute the cross product $\vec{{a}} \times \vec{{b}}$ for $\vec{{a}} = (1, {a}, 0)$ and $\vec{{b}} = (0, 1, 2)$:"
        c_zh = rf"$({2 * a}, -2, 1)$"
        c_en = rf"$({2 * a}, -2, 1)$"
        d_zh = [rf"$({2 * a}, 2, 1)$", rf"$(-{2 * a}, 2, -1)$", rf"${a}$"]
        d_en = [rf"$({2 * a}, 2, 1)$", rf"$(-{2 * a}, 2, -1)$", rf"${a}$"]
        ex_zh = rf"按 $\begin{{vmatrix}}\vec{{i}}&\vec{{j}}&\vec{{k}}\\1&{a}&0\\0&1&2\end{{vmatrix}}$ 展开：$\vec{{i}}$ 系数 $2\cdot{a}$，$\vec{{j}}$ 系数 $-(1\cdot 2 - 0) = -2$，$\vec{{k}}$ 系数 $1$。"
        ex_en = rf"Determinant expansion gives $(2\cdot{a}, -(2-0), 1-0) = ({2 * a}, -2, 1)$."
    else:
        b = rng.choice([2, 3, 5])
        # (1, 0, b) x (2, 1, 0) = (-b, 2b, 1)
        s_zh = rf"求同时垂直于 $\vec{{u}} = (1, 0, {b})$ 与 $\vec{{v}} = (2, 1, 0)$ 的公垂向量 $\vec{{u}} \times \vec{{v}}$："
        s_en = rf"Find a mutually orthogonal vector $\vec{{u}} \times \vec{{v}}$ for $\vec{{u}} = (1, 0, {b})$ and $\vec{{v}} = (2, 1, 0)$:"
        c_zh = rf"$(-{b}, {2 * b}, 1)$"
        c_en = rf"$(-{b}, {2 * b}, 1)$"
        d_zh = [rf"$(-{b}, -{2 * b}, 1)$", rf"$({b}, {2 * b}, -1)$", "$2$"]
        d_en = [rf"$(-{b}, -{2 * b}, 1)$", rf"$({b}, {2 * b}, -1)$", "$2$"]
        ex_zh = rf"三阶行列式计算得 $\vec{{i}}(0-{b}) - \vec{{j}}(0-{2 * b}) + \vec{{k}}(1-0) = (-{b}, {2 * b}, 1)$，与两向量点积均为 $0$。"
        ex_en = rf"Cross product gives $(-{b}, {2 * b}, 1)$, whose dot product with both vectors is $0$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_cross_prod_sign_err", "uc_vec_dot_vs_cross_mix", "coefficient_dropped"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（排三阶行列式）：第一行 $\vec{i}, \vec{j}, \vec{k}$，第二、三行依次放 $\vec{a}, \vec{b}$ 分量。",
            r"第2步（严守 $j$ 项负号）：第二个代数余子式的符号因子是 $(-1)^{1+2}=-1$，分量本身可正可负或为零。",
            r"第3步（正交验证）：检验结果向量与原两向量点积是否为 $0$。",
        ),
    )


def _uc_u08_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        # Planes: x + y + z = a and x - y + z = 0
        # Normals: (1, 1, 1) x (1, -1, 1) = (2, 0, -2) -> direction (1, 0, -1)
        # Set z=0: x+y=a, x-y=0 => x=a/2, y=a/2; or set y=a/2: wait choose even a or point: let's make a = 2*k!
        k = a
        c_rhs = 2 * k
        # x+y+z = 2k, x-y+z = 0 -> at z=0: x=k, y=k
        s_zh = rf"将两平面交线（一般式）$\begin{{cases}} x + y + z = {c_rhs} \\ x - y + z = 0 \end{{cases}}$ 化为对称式直线方程，正确的是："
        s_en = rf"Convert the intersection line of $x + y + z = {c_rhs}$ and $x - y + z = 0$ into symmetric form:"
        c_zh = rf"$y={k},\quad x-{k}=-z$"
        c_en = rf"$y={k},\quad x-{k}=-z$"
        d_zh = [
            rf"$y={k},\quad x-{k}=z$",
            rf"$\frac{{x - {k}}}{{1}} = \frac{{y - {k}}}{{1}} = \frac{{z}}{{1}}$",
            r"$y=0,\quad x=-z$",
        ]
        d_en = [
            rf"$y={k},\quad x-{k}=z$",
            rf"$\frac{{x - {k}}}{{1}} = \frac{{y - {k}}}{{1}} = \frac{{z}}{{1}}$",
            r"$y=0,\quad x=-z$",
        ]
        ex_zh = rf"方向向量 $\vec{{s}} = (1,1,1)\times(1,-1,1) = (2,0,-2) \parallel (1,0,-1)$；令 $z=0$ 解得交线上定点 $({k}, {k}, 0)$。"
        ex_en = rf"Direction $(1,1,1)\times(1,-1,1) = (2,0,-2) \parallel (1,0,-1)$, passing through $({k},{k},0)$."
    else:
        m = rng.choice([2, 3, 5])
        # Planes: x + 2y + z = m, 2x + 4y + z = 2m
        # Normals: (1,2,1) x (2,4,1) = (-2, 1, 0) -> dir (-2, 1, 0) or (2, -1, 0)
        # Set y=0: x+z=m, 2x+z=2m => x=m, z=0 => point (m, 0, 0)
        s_zh = rf"求两平面 $x + 2y + z = {m}$ 与 $2x + 4y + z = {2 * m}$ 交线的方向向量 $\vec{{s}} = \vec{{n}}_1 \times \vec{{n}}_2$ 与一个定点："
        s_en = rf"Find a direction vector and point on the intersection line of $x + 2y + z = {m}$ and $2x + 4y + z = {2 * m}$:"
        c_zh = rf"方向向量 $\vec{{s}} = (-2, 1, 0)$，定点 $({m}, 0, 0)$"
        c_en = rf"Direction $\vec{{s}} = (-2, 1, 0)$, point $({m}, 0, 0)$"
        d_zh = [
            rf"方向向量 $\vec{{s}} = (-2, -1, 0)$，定点 $({m}, 0, 0)$",
            rf"方向向量 $\vec{{s}} = (1, 2, 1)$，定点 $(0, 0, {m})$",
            rf"方向向量 $\vec{{s}} = (-2, 1, 0)$，定点 $(0, 0, {m})$",
        ]
        d_en = [
            rf"Direction $(-2, -1, 0)$, point $({m}, 0, 0)$",
            rf"Direction $(1, 2, 1)$, point $(0, 0, {m})$",
            rf"Direction $(-2, 1, 0)$, point $(0, 0, {m})$",
        ]
        ex_zh = rf"$\vec{{n}}_1\times\vec{{n}}_2 = (1,2,1)\times(2,4,1) = (-2,1,0)$；令 $y=0$ 解二元方程得 $x={m}, z=0$。"
        ex_en = rf"$(1,2,1)\times(2,4,1) = (-2,1,0)$; setting $y=0$ yields $x={m}, z=0$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_line_general_dir_vec_err",
            "uc_cross_prod_sign_err",
            "uc_plane_line_normal_dir",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（取两法向量）：从两平面方程读出 $\vec{n}_1, \vec{n}_2$。",
            r"第2步（叉积求方向）：计算 $\vec{s} = \vec{n}_1 \times \vec{n}_2$（留意 $j$ 项负号）。",
            r"第3步（找定点写对称式）：选方向分量非零的坐标置零求交线上一点。若某方向分量为零，该坐标恒定，单列等式。",
        ),
    )


def _uc_u09_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 4, 5])
        # f(x, y) = x^a * y^2 + 3xy -> f_xy = 2a * x^(a-1) * y + 3 -> at (1, 1) = 2a + 3
        val = 2 * a + 3
        s_zh = rf"设多元函数 $f(x, y) = x^{{{a}}}y^2 + 3xy$，则二阶混合偏导数 $\frac{{\partial^2 f}}{{\partial x\partial y}}$ 在点 $(1, 1)$ 处的值为："
        s_en = rf"For $f(x, y) = x^{{{a}}}y^2 + 3xy$, evaluate $\frac{{\partial^2 f}}{{\partial x\partial y}}(1, 1)$:"
        c_zh = rf"${val}$"
        c_en = rf"${val}$"
        d_zh = [rf"${2 * a}$", rf"${a * (a - 1)}$", rf"${5 * (a + 3)}$"]
        d_en = [rf"${2 * a}$", rf"${a * (a - 1)}$", rf"${5 * (a + 3)}$"]
        ex_zh = rf"多项式混合偏导可交换次序。先固定 $y$ 求 $\frac{{\partial f}}{{\partial x}} = {a}x^{{{a - 1}}}y^2 + 3y$，再固定 $x$ 对 $y$ 求偏导得 $2\cdot{a}x^{{{a - 1}}}y + 3$，代入 $(1,1)$ 得 ${val}$。"
        ex_en = rf"$f_x = {a}x^{{{a - 1}}}y^2 + 3y$, then $f_{{xy}} = {2 * a}x^{{{a - 1}}}y + 3$, evaluating to ${val}$ at $(1,1)$."
    else:
        k = rng.choice([2, 3, 5])
        # f(x, y) = (x - 1) * e^(k*y + x^2): at (1, 0), f_x(1, 0) using fix y=0 first: f(x, 0) = (x - 1)e^(x^2), f_x(1, 0) = e!
        s_zh = rf"利用“先代后求”定点速算法，设 $f(x, y) = (x - 1)e^{{{k}y + x^2}}$，求偏导数 $f_x(1, 0)$ 的精确值为："
        s_en = rf"Using the evaluate-first shortcut on $f(x, y) = (x - 1)e^{{{k}y + x^2}}$, compute $f_x(1, 0)$:"
        c_zh = r"$e$"
        c_en = r"$e$"
        d_zh = [rf"${k}e$", "$0$", "$1$"]
        d_en = [rf"${k}e$", "$0$", "$1$"]
        ex_zh = r"固定 $y=0$ 先代得一元函数 $\varphi(x) = f(x, 0) = (x - 1)e^{x^2}$，求导 $\varphi'(x) = e^{x^2} + 2x(x-1)e^{x^2}$，在 $x=1$ 得 $e$。"
        ex_en = r"Fixing $y=0$ gives $\varphi(x) = (x-1)e^{x^2}$ with $\varphi'(1) = e$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_partial_var_not_fixed", "chain_rule_missing_inner", "coefficient_dropped"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（固定其余自变量）：对 $x$ 求偏导时将其余变量全视为常数。",
            r"第2步（定点可先代后求）：求一阶偏导时可先代入其余坐标。求混合偏导须保留后续求导所需的变量。",
            r"第3步（逐阶计算核验）：代入坐标点核对混合偏导数值。",
        ),
    )


def _uc_u09_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        s_zh = rf"设 $f$ 可微，$f'_1,f'_2$ 分别指对第一、第二个自变量的偏导。令 $z = f(x, u)$ 其中 $u = x^{{{a}}} + y$（显式变量与中间变量混杂），则偏导数 $\frac{{\partial z}}{{\partial x}}$ 等于："
        s_en = rf"Let $f$ be differentiable with partials $f'_1,f'_2$ and $z = f(x, u)$ where $u = x^{{{a}}} + y$. Express $\frac{{\partial z}}{{\partial x}}$:"
        c_zh = rf"$f'_1 + {a}x^{{{a - 1}}} f'_2$"
        c_en = rf"$f'_1 + {a}x^{{{a - 1}}} f'_2$"
        d_zh = [
            rf"${a}x^{{{a - 1}}} f'_2$",
            r"$f'_1 + f'_2$",
            rf"$f'_1 + {a}x^{{{a - 1}}} f'_2 + f'_2$",
        ]
        d_en = [
            rf"${a}x^{{{a - 1}}} f'_2$",
            r"$f'_1 + f'_2$",
            rf"$f'_1 + {a}x^{{{a - 1}}} f'_2 + f'_2$",
        ]
        ex_zh = rf"$x$ 同时出现在 $f$ 的第一位置与第二位置 $u$ 中，故两路求和：$f'_1\cdot 1 + f'_2\cdot \frac{{\partial u}}{{\partial x}} = f'_1 + {a}x^{{{a - 1}}}f'_2$。"
        ex_en = (
            rf"Chain rule over both branches containing $x$ yields $f'_1 + {a}x^{{{a - 1}}}f'_2$."
        )
    else:
        k = rng.choice([2, 3, 5])
        s_zh = rf"设 $z = f(x, {k}xy)$（$f$ 具连续偏导数），利用位置记号 $f'_1, f'_2$ 表示 $\frac{{\partial z}}{{\partial x}}$ 为："
        s_en = rf"For $f$ with continuous partials and $z = f(x, {k}xy)$, express $\frac{{\partial z}}{{\partial x}}$ in terms of $f'_1$ and $f'_2$:"
        c_zh = rf"$f'_1 + {k}y f'_2$"
        c_en = rf"$f'_1 + {k}y f'_2$"
        d_zh = [
            rf"${k}y f'_2$",
            rf"$f'_1 + {k}x f'_2$",
            rf"$f'_1 + {k}xy f'_2$",
        ]
        d_en = [
            rf"${k}y f'_2$",
            rf"$f'_1 + {k}x f'_2$",
            rf"$f'_1 + {k}xy f'_2$",
        ]
        ex_zh = rf"令 $u = x, v = {k}xy$，则 $\frac{{\partial z}}{{\partial x}} = f'_1\frac{{\partial u}}{{\partial x}} + f'_2\frac{{\partial v}}{{\partial x}} = f'_1 + {k}y f'_2$。"
        ex_en = rf"With $u=x, v={k}xy$, $\frac{{\partial z}}{{\partial x}} = f'_1(1) + f'_2({k}y)$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_multivar_chain_2nd_deriv",
            "uc_partial_var_not_fixed",
            "chain_rule_missing_inner",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（画树状依赖图）：用位置符号 $f'_1, f'_2$ 代替模糊的 $\partial f/\partial x$。",
            r"第2步（列出所有支路）：凡含自变量 $x$ 的每个位置均引出一条链式支路。",
            r"第3步（相加合并）：将全部支路乘积相加。",
        ),
    )


def _uc_u09_t11_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        # f(x, y) = x^2 + y^2 - 2ax - 2y -> stat point (a, 1); A=2, B=0, C=2 => AC-B^2=4>0, A>0 => local min
        s_zh = rf"记 $A=f_{{xx}},B=f_{{xy}},C=f_{{yy}}$。求二元函数 $f(x, y) = x^2 + y^2 - {2 * a}x - 2y$ 的驻点并用 $AC - B^2$ 判定极值类型："
        s_en = rf"Write $A=f_{{xx}},B=f_{{xy}},C=f_{{yy}}$. Find the stationary point of $f(x, y) = x^2 + y^2 - {2 * a}x - 2y$ and classify via $AC - B^2$:"
        c_zh = rf"驻点 $({a}, 1)$，$AC - B^2 = 4 > 0$ 且 $A = 2 > 0$，为极小值点"
        c_en = rf"Stationary point $({a}, 1)$ with $AC - B^2 = 4 > 0$, $A = 2 > 0$: local minimum"
        d_zh = [
            rf"驻点 $({a}, 1)$，$AC - B^2 = 4 > 0$ 且 $A = 2 > 0$，为极大值点",
            rf"驻点 $(1, {a})$，为鞍点",
            rf"驻点 $({a}, 1)$，$AC - B^2 = 0$，无法判定",
        ]
        d_en = [
            rf"Stationary point $({a}, 1)$ with $AC-B^2=4>0$ and $A=2>0$, a local maximum",
            rf"Stationary point $(1, {a})$: saddle point",
            rf"Stationary point $({a}, 1)$: inconclusive ($AC - B^2 = 0$)",
        ]
        ex_zh = rf"令 $f_x=2x-{2 * a}=0, f_y=2y-2=0$ 得驻点 $({a},1)$；$A=2, B=0, C=2$，$AC-B^2=4>0$ 且 $A>0$ 故为极小值点。"
        ex_en = rf"Stationary point is $({a},1)$; $A=2, B=0, C=2$ gives $AC-B^2 = 4 > 0$ and $A>0$ (local minimum)."
    else:
        b = rng.choice([3, 4, 5])
        # f(x, y) = 2*b*x*y + x^2 - y^2 -> A=2, B=2b, C=-2 => AC-B^2 = -4 - 4b^2 < 0 => saddle point at (0,0)
        disc = -4 - 4 * b * b
        s_zh = rf"记 $A=g_{{xx}},B=g_{{xy}},C=g_{{yy}}$。二元函数 $g(x, y) = x^2 + {2 * b}xy - y^2$ 在驻点 $(0, 0)$ 处的 $AC - B^2$ 值为 ${disc} < 0$，由此判定 $(0, 0)$ 为："
        s_en = rf"Write $A=g_{{xx}},B=g_{{xy}},C=g_{{yy}}$. For $g(x, y) = x^2 + {2 * b}xy - y^2$, at stationary point $(0, 0)$ we have $AC - B^2 = {disc} < 0$. Classify $(0, 0)$:"
        c_zh = r"鞍点"
        c_en = r"Saddle point"
        d_zh = [
            r"极小值点",
            r"极大值点",
            r"不能判定，需检查三阶偏导",
        ]
        d_en = [
            r"Local minimum because $A = 2 > 0$",
            r"Local maximum because $C = -2 < 0$",
            r"Inconclusive without higher derivatives",
        ]
        ex_zh = rf"当 $AC - B^2 = {disc} < 0$ 时，海森矩阵不定，该驻点必为鞍点（非极值点）。"
        ex_en = (
            r"Whenever $AC - B^2 < 0$, the stationary point is a saddle point (not an extremum)."
        )
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_hessian_ac_b2_sign_err", "uc_partial_var_not_fixed", "coefficient_dropped"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（求全部驻点）：联立 $f_x = 0, f_y = 0$ 解出驻点。",
            r"第2步（算二阶偏导）：求 $A = f_{xx}, B = f_{xy}, C = f_{yy}$ 并代入驻点。",
            r"第3步（判 $AC - B^2$）：$>0$ 为极值（$A>0$ 极小、$A<0$ 极大），$<0$ 为鞍点，等于零时此判据无结论。",
        ),
    )


def _uc_u10_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([1, 2, 3])
        # int_0^1 dy int_y^1 e^(x^2) dx -> int_0^1 dx int_0^x e^(x^2) dy = int_0^1 x e^(x^2) dx = (e - 1)/2
        # Parameterize by a: int_0^a dy int_y^a e^(x^2) dx = int_0^a x e^(x^2) dx = (e^(a^2) - 1)/2
        s_zh = rf"内层被积函数没有初等原函数。请交换积分次序求 $\int_0^{{{a}}} dy \int_y^{{{a}}} e^{{x^2}}\,dx$，交换后内层与外层积分限及结果为："
        s_en = rf"Reverse the order of integration to evaluate $\int_0^{{{a}}} dy \int_y^{{{a}}} e^{{x^2}}\,dx$:"
        c_zh = rf"$\int_0^{{{a}}} dx \int_0^x e^{{x^2}}\,dy = \frac{{e^{{{a * a}}} - 1}}{{2}}$"
        c_en = rf"$\int_0^{{{a}}} dx \int_0^x e^{{x^2}}\,dy = \frac{{e^{{{a * a}}} - 1}}{{2}}$"
        d_zh = [
            rf"$\int_0^{{{a}}} dx \int_x^{{{a}}} e^{{x^2}}\,dy = \frac{{e^{{{a * a}}} - 1}}{{2}}$",
            rf"$\int_0^{{{a}}} dx \int_0^x e^{{x^2}}\,dy = e^{{{a * a}}} - 1$",
            rf"$\int_0^{{{a}}} dx \int_0^{{{a}}} e^{{x^2}}\,dy = e^{{{a * a}}}$",
        ]
        d_en = [
            rf"$\int_0^{{{a}}} dx \int_x^{{{a}}} e^{{x^2}}\,dy = \frac{{e^{{{a * a}}} - 1}}{{2}}$",
            rf"$\int_0^{{{a}}} dx \int_0^x e^{{x^2}}\,dy = e^{{{a * a}}} - 1$",
            rf"$\int_0^{{{a}}} dx \int_0^{{{a}}} e^{{x^2}}\,dy = e^{{{a * a}}}$",
        ]
        ex_zh = rf"积分区域为 $0 \le y \le x \le {a}$，换序后 $x \in [0,{a}]$、$y \in [0,x]$，内层积出 $x$ 得 $\int_0^{{{a}}} xe^{{x^2}}dx = \frac{{e^{{{a * a}}}-1}}{{2}}$。"
        ex_en = rf"Region $0 \le y \le x \le {a}$ becomes $0 \le x \le {a}, 0 \le y \le x$, integrating to $\frac{{e^{{{a * a}}}-1}}{{2}}$."
    else:
        b = rng.choice([2, 3, 4])
        # int_0^b dx int_x^b (sin y)/y dy -> int_0^b dy int_0^y (sin y)/y dx = int_0^b sin y dy = 1 - cos(b)
        s_zh = rf"令 $\sin y/y$ 在 $y=0$ 处取连续延拓值。请交换积分次序计算 $\int_0^{{{b}}} dx \int_x^{{{b}}} \frac{{\sin y}}{{y}}\,dy$："
        s_en = rf"Extend $\sin y/y$ continuously at zero and reverse the order of integration to evaluate $\int_0^{{{b}}} dx \int_x^{{{b}}} \frac{{\sin y}}{{y}}\,dy$:"
        c_zh = rf"$\int_0^{{{b}}} dy \int_0^y \frac{{\sin y}}{{y}}\,dx = 1 - \cos {b}$"
        c_en = rf"$\int_0^{{{b}}} dy \int_0^y \frac{{\sin y}}{{y}}\,dx = 1 - \cos {b}$"
        d_zh = [
            rf"$\int_0^{{{b}}} dy \int_0^y \frac{{\sin y}}{{y}}\,dx = 1 + \cos {b}$",
            rf"$\int_0^{{{b}}} dy \int_0^y \frac{{\sin y}}{{y}}\,dx = \cos {b} - 1$",
            rf"$\int_0^{{{b}}} dy \int_y^{{{b}}} \frac{{\sin y}}{{y}}\,dx = 1 - \cos {b}$",
        ]
        d_en = [
            rf"$\int_0^{{{b}}} dy \int_0^y \frac{{\sin y}}{{y}}\,dx = 1 + \cos {b}$",
            rf"$\int_0^{{{b}}} dy \int_0^y \frac{{\sin y}}{{y}}\,dx = \cos {b} - 1$",
            rf"$\int_0^{{{b}}} dy \int_y^{{{b}}} \frac{{\sin y}}{{y}}\,dx = 1 - \cos {b}$",
        ]
        ex_zh = rf"区域为 $0 \le x \le y \le {b}$，换序为 $\int_0^{{{b}}} dy \int_0^y \frac{{\sin y}}{{y}}dx = \int_0^{{{b}}} \sin y\,dy = 1 - \cos {b}$。"
        ex_en = rf"Swapping to $0 \le x \le y \le {b}$ gives $\int_0^{{{b}}} \sin y\,dy = 1 - \cos {b}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_double_int_order_bounds",
            "integral_bounds_not_updated",
            "coefficient_dropped",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（画积分域草图）：由原上下限不等式画出平面区域 $D$。",
            r"第2步（重新切片定限）：沿新外层方向定常数限，再穿区域写出新内层上下限。",
            r"第3步（先积内层）：完成内层积分后再化简计算外层。",
        ),
    )


def _uc_u10_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        # Circle x^2 + y^2 <= 2ax (origin on boundary): theta in [-pi/2, pi/2], r in [0, 2a cos theta]
        s_zh = rf"针对原点在边界上的偏心圆域 $D: x^2 + y^2 \le {2 * a}x$，要求每个角度的非负极径区间都非空。在极坐标下其极角 $\theta$ 与极径 $r$ 的定限为："
        s_en = rf"For the disk $D: x^2 + y^2 \le {2 * a}x$ with origin on the boundary, give polar integration bounds with a nonempty radial interval at every angle $(\theta, r)$:"
        c_zh = rf"$\theta \in [-\frac{{\pi}}{{2}}, \frac{{\pi}}{{2}}],\; 0 \le r \le {2 * a}\cos\theta$"
        c_en = rf"$\theta \in [-\pi/2, \pi/2],\; 0 \le r \le {2 * a}\cos\theta$"
        d_zh = [
            rf"$\theta \in [0, 2\pi],\; 0 \le r \le {2 * a}\cos\theta$",
            rf"$\theta \in [-\frac{{\pi}}{{2}}, \frac{{\pi}}{{2}}],\; 0 \le r \le {a}$",
            rf"$\theta \in [0, \pi],\; 0 \le r \le {2 * a}\sin\theta$",
        ]
        d_en = [
            rf"$\theta \in [0, 2\pi],\; 0 \le r \le {2 * a}\cos\theta$",
            rf"$\theta \in [-\pi/2, \pi/2],\; 0 \le r \le {a}$",
            rf"$\theta \in [0, \pi],\; 0 \le r \le {2 * a}\sin\theta$",
        ]
        ex_zh = rf"将 $x = r\cos\theta, y = r\sin\theta$ 代入得 $r \le {2 * a}\cos\theta$，要求 $\cos\theta \ge 0$ 即 $\theta \in [-\frac{{\pi}}{{2}}, \frac{{\pi}}{{2}}]$。"
        ex_en = rf"$0\le r \le {2 * a}\cos\theta$ forces $\theta \in [-\pi/2, \pi/2]$."
    else:
        r_val = rng.choice([2, 3, 5])
        # Ring r in [1, r_val] in first quadrant: theta in [0, pi/2], int r dr dtheta = pi/2 * (r_val^2 - 1)/2
        ans = Fraction(r_val * r_val - 1, 4)
        s_zh = rf"利用极坐标计算第一象限圆环 $1 \le x^2 + y^2 \le {r_val * r_val},\; x \ge 0,\; y \ge 0$ 上 $\iint_D 1\,dxdy$ 的值："
        s_en = rf"Evaluate $\iint_D 1\,dxdy$ in polar coordinates over the first-quadrant annulus $1 \le x^2 + y^2 \le {r_val * r_val}$:"
        c_zh = rf"${fmt_frac(ans)}\pi$"
        c_en = rf"${fmt_frac(ans)}\pi$"
        d_zh = [
            rf"${fmt_frac(Fraction(r_val - 1, 2))}\pi$",
            rf"${fmt_frac(ans * 4)}\pi$",
            rf"${fmt_frac(Fraction(r_val * r_val, 4))}\pi$",
        ]
        d_en = [
            rf"${fmt_frac(Fraction(r_val - 1, 2))}\pi$",
            rf"${fmt_frac(ans * 4)}\pi$",
            rf"${fmt_frac(Fraction(r_val * r_val, 4))}\pi$",
        ]
        ex_zh = rf"第一象限 $\theta \in [0, \frac{{\pi}}{{2}}]$，$r \in [1, {r_val}]$，不要漏乘 $r$：$\frac{{\pi}}{{2}}\int_1^{{{r_val}}} r\,dr = {fmt_frac(ans)}\pi$。"
        ex_en = rf"With $\theta \in [0, \pi/2]$ and $r \in [1, {r_val}]$, $\frac{{\pi}}{{2}}\int_1^{{{r_val}}} r\,dr = {fmt_frac(ans)}\pi$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_double_int_polar_theta_lim",
            "uc_double_int_polar_r",
            "integral_bounds_not_updated",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（判原点位置）：对圆盘可用切线判定极角，还要结合象限、内外圆等限制。",
            r"第2步（射穿定极径）：从原点发射线穿入穿出区域定 $r_1(\theta) \le r \le r_2(\theta)$。",
            r"第3步（补雅可比因子）：面积微元必写成 $r\,dr\,d\theta$。",
        ),
    )


def _uc_u10_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        R = rng.choice([1, 2, 3])
        # Volume of ball x^2+y^2+z^2 <= R^2: 4/3 pi R^3
        ans = Fraction(4 * (R**3), 3)
        s_zh = rf"取 $\varphi$ 为自正 $z$ 轴量起的天顶角，用球坐标计算球体 $\Omega: x^2 + y^2 + z^2 \le {R * R}$ 的体积 $\iiint_\Omega dV$，球坐标微元与结果分别为："
        s_en = rf"With polar angle $\varphi$ measured from the positive $z$-axis, give the volume element and volume of the ball $x^2+y^2+z^2 \le {R * R}$:"
        c_zh = rf"微元 $\rho^2\sin\varphi\,d\rho\,d\varphi\,d\theta$，$\varphi\in[0,\pi]$，体积 ${fmt_frac(ans)}\pi$"
        c_en = rf"Element $\rho^2\sin\varphi\,d\rho\,d\varphi\,d\theta$, $\varphi\in[0,\pi]$, volume ${fmt_frac(ans)}\pi$"
        d_zh = [
            rf"微元 $\rho\sin\varphi\,d\rho\,d\varphi\,d\theta$，体积 ${R * R}\pi$",
            rf"微元 $\rho^2\,d\rho\,d\varphi\,d\theta$，体积 ${2 * (R**3)}\pi$",
            rf"微元 $\rho^2\sin\varphi\,d\rho\,d\varphi\,d\theta$，$\varphi\in[0,2\pi]$，体积 ${fmt_frac(ans * 2)}\pi$",
        ]
        d_en = [
            rf"Element $\rho\sin\varphi\,d\rho\,d\varphi\,d\theta$, volume ${R * R}\pi$",
            rf"Element $\rho^2\,d\rho\,d\varphi\,d\theta$, volume ${2 * (R**3)}\pi$",
            rf"Element $\rho^2\sin\varphi\,d\rho\,d\varphi\,d\theta$, $\varphi\in[0,2\pi]$, volume ${fmt_frac(ans * 2)}\pi$",
        ]
        ex_zh = rf"球坐标体积微元为 $\rho^2\sin\varphi\,d\rho\,d\varphi\,d\theta$，完整球体 $\theta\in[0,2\pi], \varphi\in[0,\pi], \rho\in[0,{R}]$，得 ${fmt_frac(ans)}\pi$。"
        ex_en = rf"With $\theta\in[0,2\pi], \varphi\in[0,\pi], \rho\in[0,{R}]$, integrating $\rho^2\sin\varphi$ yields ${fmt_frac(ans)}\pi$."
    else:
        R = rng.choice([2, 3, 4])
        # Cone z = sqrt(x^2+y^2) cuts ball x^2+y^2+z^2 <= R^2 -> z >= sqrt(x^2+y^2) => tan(phi) <= 1 => phi in [0, pi/4]
        s_zh = rf"取天顶角 $\varphi$、方位角 $\theta$。求圆锥 $z = \sqrt{{x^2+y^2}}$ 上方且位于球体 $x^2+y^2+z^2 \le {R * R}$ 内部的区域 $\Omega$ 在球坐标下的积分范围。"
        s_en = rf"For the region above the cone $z = \sqrt{{x^2+y^2}}$ in the ball $x^2+y^2+z^2 \le {R * R}$, give the ranges of azimuth $\theta$, polar angle $\varphi$ and radius:"
        c_zh = rf"$\theta \in [0, 2\pi],\; \varphi \in [0, \frac{{\pi}}{{4}}],\; \rho \in [0, {R}]$"
        c_en = rf"$\theta \in [0, 2\pi],\; \varphi \in [0, \pi/4],\; \rho \in [0, {R}]$"
        d_zh = [
            rf"$\theta \in [0, 2\pi],\; \varphi \in [\frac{{\pi}}{{4}}, \frac{{\pi}}{{2}}],\; \rho \in [0, {R}]$",
            rf"$\theta \in [0, \frac{{\pi}}{{4}}],\; \varphi \in [0, 2\pi],\; \rho \in [0, {R}]$",
            rf"$\theta \in [0, 2\pi],\; \varphi \in [0, \frac{{\pi}}{{2}}],\; \rho \in [0, {R}]$",
        ]
        d_en = [
            rf"$\theta \in [0, 2\pi],\; \varphi \in [\pi/4, \pi/2],\; \rho \in [0, {R}]$",
            rf"$\theta \in [0, \pi/4],\; \varphi \in [0, 2\pi],\; \rho \in [0, {R}]$",
            rf"$\theta \in [0, 2\pi],\; \varphi \in [0, \pi/2],\; \rho \in [0, {R}]$",
        ]
        ex_zh = r"在 $\rho>0$ 时，由 $z \ge \sqrt{x^2+y^2}$ 得 $\rho\cos\varphi \ge \rho\sin\varphi \implies \tan\varphi \le 1$，故天顶角 $\varphi \in [0, \frac{\pi}{4}]$。"
        ex_en = r"For $\rho>0$, $\rho\cos\varphi \ge \rho\sin\varphi$ restricts polar angle $\varphi$ to $[0, \pi/4]$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_triple_cyl_sph_jacobian",
            "uc_triple_int_proj_slice_err",
            "integral_bounds_not_updated",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（牢记球坐标雅可比）：$dV = \rho^2\sin\varphi\,d\rho\,d\varphi\,d\theta$。",
            r"第2步（区分 $\varphi$ 与 $\theta$）：天顶角 $\varphi \in [0,\pi]$ 由 $z$ 轴正方向量起；方位角 $\theta \in [0,2\pi]$。",
            r"第3步（代入边界定限）：把圆锥/球面方程转为 $\varphi$ 或 $\rho$ 边界。",
        ),
    )


def _uc_u11_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        # oint_C (y dx + (a+1)x dy) around unit disk positive (CCW): int int ((a+1) - 1) dx dy = a * pi
        s_zh = rf"沿单位圆周 $x^2 + y^2 = 1$「逆时针」（正向）取闭曲线，利用格林公式计算 $\oint_L y\,dx + {a + 1}x\,dy$："
        s_en = rf"Using Green's theorem along the counterclockwise unit circle $x^2+y^2=1$, evaluate $\oint_L y\,dx + {a + 1}x\,dy$:"
        c_zh = rf"${a}\pi$"
        c_en = rf"${a}\pi$"
        d_zh = [rf"$-{a}\pi$", rf"${a + 2}\pi$", "$0$"]
        d_en = [rf"$-{a}\pi$", rf"${a + 2}\pi$", "$0$"]
        ex_zh = rf"$Q_x - P_y = ({a + 1}) - 1 = {a}$，正向逆时针取正号，积分 $\iint_D {a}\,dxdy = {a}\pi$。"
        ex_en = rf"$Q_x - P_y = {a}$ with positive CCW orientation over area $\pi$ gives ${a}\pi$."
    else:
        b = rng.choice([2, 3, 4])
        # Clockwise (negative): oint (-y dx + b x dy) => -(b - (-1)) * area(radius=2 -> 4pi) = -4(b+1)pi
        ans = -4 * (b + 1)
        s_zh = rf"沿圆周 $x^2 + y^2 = 4$「顺时针」方向（负向），套用格林公式计算 $\oint_L -y\,dx + {b}x\,dy$："
        s_en = rf"Evaluate $\oint_L -y\,dx + {b}x\,dy$ clockwise around $x^2 + y^2 = 4$ via Green's theorem:"
        c_zh = rf"${ans}\pi$"
        c_en = rf"${ans}\pi$"
        d_zh = [rf"${-ans}\pi$", rf"${-(b + 1)}\pi$", rf"${-4 * (b - 1)}\pi$"]
        d_en = [rf"${-ans}\pi$", rf"${-(b + 1)}\pi$", rf"${-4 * (b - 1)}\pi$"]
        ex_zh = rf"$Q_x - P_y = {b} - (-1) = {b + 1}$，因顺时针定向需加负号，圆面积 $4\pi$，得 $-({b + 1})\cdot 4\pi = {ans}\pi$。"
        ex_en = rf"Clockwise orientation adds a minus sign to $(Q_x - P_y)\cdot 4\pi$, yielding ${ans}\pi$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_line_surf_orient_miss", "coefficient_dropped", "uc_double_int_polar_r"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（验封闭与定向）：核对场在含内部的邻域为 $C^1$，本题圆周逆时针取正向，顺时针取负向。",
            r"第2步（算旋度偏导）：精确计算 $\frac{\partial Q}{\partial x} - \frac{\partial P}{\partial y}$。",
            r"第3步（面积或二重积分）：化为区域 $D$ 上二重积分求解。",
        ),
    )


def _uc_u11_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 4])
        # P = k*x*y + y^2, Q = a*x^2 + 2xy -> P_y = k x + 2 y, Q_x = 2a x + 2 y => 2a = k => a = k/2 (pick even k or keep 2k)
        c2 = 2 * k
        # P = 2k*x*y + y^2, Q = a*x^2 + 2xy => P_y = 2kx + 2y = Q_x = 2ax + 2y => a = k
        s_zh = rf"在单连通平面区域 $\mathbb{{R}}^2$ 上，为使曲线积分 $\int ( {c2}xy + y^2 )dx + ( a x^2 + 2xy )dy$ 与路径无关，待定参数 $a$ 应取："
        s_en = rf"On simply connected $\mathbb{{R}}^2$, find $a$ so $\int ({c2}xy + y^2)dx + (ax^2 + 2xy)dy$ is path-independent:"
        c_zh = rf"$a = {k}$"
        c_en = rf"$a = {k}$"
        d_zh = [rf"$a = {c2}$", rf"$a = -{k}$", r"$a = 1$"]
        d_en = [rf"$a = {c2}$", rf"$a = -{k}$", r"$a = 1$"]
        ex_zh = rf"由 $P_y = {c2}x + 2y$，$Q_x = 2ax + 2y$，令 $Q_x \equiv P_y$ 得 $2a = {c2} \implies a = {k}$。"
        ex_en = rf"Setting $Q_x = 2ax + 2y$ equal to $P_y = {c2}x + 2y$ yields $a = {k}$."
    else:
        b = rng.choice([2, 3, 5])
        # P = 2xy + b, Q = x^2 + 3y^2 => u(x,y) = x^2 y + b x + y^3 + C
        s_zh = (
            rf"用偏积分法恢复微分式 $du = (2xy + {b})dx + (x^2 + 3y^2)dy$ 的二元势函数 $u(x, y)$："
        )
        s_en = rf"Recover the potential function $u(x, y)$ for $(2xy + {b})dx + (x^2 + 3y^2)dy$:"
        c_zh = rf"$u(x, y) = x^2 y + {b}x + y^3 + C$"
        c_en = rf"$u(x, y) = x^2 y + {b}x + y^3 + C$"
        d_zh = [
            rf"$u(x, y) = x^2 y + {b}x + 3y^2 + C$",
            rf"$u(x, y) = 2x^2 y + {b}x + y^3 + C$",
            rf"$u(x, y) = x^2 y + {b}y + y^3 + C$",
        ]
        d_en = [
            rf"$u(x, y) = x^2 y + {b}x + 3y^2 + C$",
            rf"$u(x, y) = 2x^2 y + {b}x + y^3 + C$",
            rf"$u(x, y) = x^2 y + {b}y + y^3 + C$",
        ]
        ex_zh = rf"验证 $Q_x=2x=P_y$ 且全域单连通；对 $P$ 偏积分得 $u = x^2y + {b}x + \varphi(y)$，再对 $y$ 求导比对 $Q$ 得 $\varphi'(y) = 3y^2 \implies \varphi(y) = y^3 + C$。"
        ex_en = rf"Integrating $P$ wrt $x$ gives $x^2 y + {b}x + \varphi(y)$; matching $u_y = Q$ yields $\varphi(y) = y^3 + C$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_path_indep_simply_conn",
            "uc_partial_var_not_fixed",
            "uc_indef_const_c_missing",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（验单连通与 $Q_x=P_y$）：本题用单连通域上 $C^1$ 场的判据。若域有洞，仍可由显式势函数证明路径无关。",
            r"第2步（偏积分找框架）：$u(x,y) = \int P(x,y)dx + \varphi(y)$。",
            r"第3步（求 $\varphi'(y)$ 收尾）：对 $y$ 求偏导匹配 $Q$ 并积分得势函数。",
        ),
    )


def _uc_u11_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a, b, c = rng.choice([(1, 2, 3), (2, 2, 2), (1, 1, 4)])
        R = rng.choice([1, 2])
        div_val = a + b + c
        # Flux of (ax, by, cz) out of ball radius R: div = a+b+c; vol = 4/3 pi R^3 => flux = 4/3 (a+b+c) R^3 pi
        ans = Fraction(4 * div_val * (R**3), 3)
        s_zh = rf"利用高斯公式计算向量场 $\vec{{F}} = ({a}x, {b}y, {c}z)$ 穿过球面 $x^2+y^2+z^2 = {R * R}$ 外侧的封闭曲面通量："
        s_en = rf"Use Gauss's divergence theorem to find outward flux of $\vec{{F}} = ({a}x, {b}y, {c}z)$ across sphere $x^2+y^2+z^2 = {R * R}$:"
        c_zh = rf"${fmt_frac(ans)}\pi$"
        c_en = rf"${fmt_frac(ans)}\pi$"
        d_zh = [
            rf"${4 * div_val * (R**3)}\pi$",
            rf"${div_val * (R**2)}\pi$",
            rf"$-{fmt_frac(ans)}\pi$",
        ]
        d_en = [
            rf"${4 * div_val * (R**3)}\pi$",
            rf"${div_val * (R**2)}\pi$",
            rf"$-{fmt_frac(ans)}\pi$",
        ]
        ex_zh = rf"球面封闭且定向外侧，散度 $P_x+Q_y+R_z = {a}+{b}+{c} = {div_val}$，乘球体体积 $\frac{{4}}{{3}}\pi\cdot {R}^3$ 得 ${fmt_frac(ans)}\pi$。"
        ex_en = rf"Divergence is ${div_val}$; multiplying by sphere volume $\frac{{4}}{{3}}\pi\cdot {R}^3$ gives ${fmt_frac(ans)}\pi$."
    else:
        k = rng.choice([2, 3, 4])
        # Open hemisphere z = sqrt(1 - x^2 - y^2) (z >= 0) upper side, F = (0, 0, k*z) -> cap at z=0 has F_z=0 so cap flux=0!
        # Volume of upper hemisphere radius 1 is 2/3 pi, div = k => flux = 2k/3 pi
        ans = Fraction(2 * k, 3)
        s_zh = rf"对非封闭上半球面 $\Sigma: z = \sqrt{{1 - x^2 - y^2}}$ 取上侧，补盖面 $z = 0$（下侧）并利用高斯公式计算 $\iint_\Sigma {k}z\,dxdy$："
        s_en = rf"Cap the open upper hemisphere $\Sigma: z = \sqrt{{1-x^2-y^2}}$ with upward orientation and a downward disk at $z=0$ to evaluate $\iint_\Sigma {k}z\,dxdy$ via Gauss's theorem:"
        c_zh = rf"${fmt_frac(ans)}\pi$"
        c_en = rf"${fmt_frac(ans)}\pi$"
        d_zh = [
            rf"${fmt_frac(ans * 2)}\pi$",
            rf"$-{fmt_frac(ans)}\pi$",
            rf"${k}\pi$",
        ]
        d_en = [
            rf"${fmt_frac(ans * 2)}\pi$",
            rf"$-{fmt_frac(ans)}\pi$",
            rf"${k}\pi$",
        ]
        ex_zh = rf"补 $z=0$ 下侧盖面得封闭区域，盖面上 $z=0$ 故盖面通量为 $0$；散度 $R_z={k}$，乘上半球体积 $\frac{{2}}{{3}}\pi$ 得 ${fmt_frac(ans)}\pi$。"
        ex_en = rf"Adding cap $z=0$ (zero flux) encloses the upper hemisphere of volume $2\pi/3$ with divergence ${k}$, giving ${fmt_frac(ans)}\pi$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_gauss_open_surf_no_cap",
            "uc_line_surf_orient_miss",
            "uc_triple_cyl_sph_jacobian",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（验封闭与外侧）：用高斯公式时，先核验封闭、定向及整个区域的光滑性。补面后须减去补面通量。",
            r"第2步（计算散度）：求 $\operatorname{div}\vec{F} = P_x + Q_y + R_z$。",
            r"第3步（化三重积分）：在所围空间域 $\Omega$ 上完成三重积分。",
        ),
    )


def _uc_u12_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        s_zh = rf"考察级数收敛的必要条件，结合调和级数判断 $\sum_{{n=1}}^\infty \frac{{{a}n}}{{n + 1}}$ 与 $\sum_{{n=1}}^\infty \frac{{1}}{{n}}$ 的敛散性："
        s_en = rf"Classify $\sum_{{n=1}}^\infty \frac{{{a}n}}{{n+1}}$ and $\sum_{{n=1}}^\infty \frac{{1}}{{n}}$ using the term test where applicable and a separate argument for the harmonic series:"
        c_zh = (
            rf"两者均发散：前者通项极限为 ${a} \neq 0$ 由逆否命题发散；后者虽通项趋于 $0$ 但仍发散"
        )
        c_en = rf"Both diverge: the terms of the first tend to ${a} \neq 0$, and the harmonic series diverges despite terms $\to 0$"
        d_zh = [
            r"前者发散，后者因为 $\lim (1/n) = 0$ 而收敛",
            r"两者均收敛",
            r"仅当通项趋于无穷大时级数才发散",
        ]
        d_en = [
            r"First diverges, second converges since $1/n \to 0$",
            r"Both series converge",
            r"A series diverges only if its terms go to $\infty$",
        ]
        ex_zh = r"$\lim u_n = 0$ 仅是收敛的必要非充分条件：$\lim u_n \neq 0$ 必发散，而调和级数 $\sum 1/n$ 是 $\lim u_n = 0$ 却发散的经典反例。按 $2^j<n\le2^{j+1}$ 分组，每组和至少为 $1/2$。"
        ex_en = rf"A zero term limit is necessary. Here $\frac{{{a}n}}{{n+1}} \to {a}\neq 0$ rules out convergence of the first series. In $\sum 1/n$, each dyadic block adds at least $1/2$."
    else:
        k = rng.choice([2, 4, 6])
        s_zh = rf"判断级数 $\sum_{{n=1}}^\infty \cos\!\left(\frac{{{k}}}{{n}}\right)$ 的敛散性并说明依据："
        s_en = rf"Test convergence of $\sum_{{n=1}}^\infty \cos\!\left(\frac{{{k}}}{{n}}\right)$:"
        c_zh = rf"发散：因为一般项极限 $\lim_{{n\to\infty}} \cos({k}/n) = 1 \neq 0$，不满足收敛必要条件"
        c_en = rf"Diverges because $\lim_{{n\to\infty}} \cos({k}/n) = 1 \neq 0$"
        d_zh = [
            rf"收敛，因为 $\cos({k}/n)$ 有界",
            rf"发散，因为 $\lim_{{n\to\infty}} \cos({k}/n) = 0$",
            r"条件收敛",
        ]
        d_en = [
            rf"Converges because $\cos({k}/n)$ is bounded",
            rf"Diverges because $\lim \cos({k}/n) = 0$",
            r"Conditionally convergent",
        ]
        ex_zh = rf"当 $n\to\infty$ 时 ${k}/n \to 0 \implies \cos({k}/n) \to 1 \neq 0$，由必要条件逆否命题直接判发散。"
        ex_en = rf"As $n \to \infty$, $\cos({k}/n) \to 1 \neq 0$, so the series diverges."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("uc_series_nth_test_rev", "uc_seq_subseq_conv_err", "uc_limit_arith_exist_req"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（先算通项极限）：求 $\lim_{n\to\infty} u_n$。",
            r"第2步（用逆否判发散）：若极限非零或不存在，立即判定级数发散。",
            r"第3步（防逆用谬误）：若极限为 $0$，切记「不能断定收敛」，须改用其他判别法或对比调和级数。",
        ),
    )


def _uc_u12_t07_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        # sum_{n=1}^inf x^n / (n * a^n): R = a; at x = a => sum 1/n (diverges); at x = -a => sum (-1)^n/n (converges) => [-a, a)
        s_zh = rf"求幂级数 $\sum_{{n=1}}^\infty \frac{{x^n}}{{n\cdot {a}^n}}$ 的收敛半径 $R$ 及含端点完整收敛域："
        s_en = rf"Find the radius and full domain of convergence (including endpoints) for $\sum_{{n=1}}^\infty \frac{{x^n}}{{n\cdot {a}^n}}$:"
        c_zh = rf"$R = {a}$，收敛域为 $[-{a}, {a})$（左闭右开）"
        c_en = rf"$R = {a}$, domain $[-{a}, {a})$"
        d_zh = [
            rf"$R = {a}$，收敛域为 $(-{a}, {a})$",
            rf"$R = {a}$，收敛域为 $[-{a}, {a}]$",
            rf"$R = \frac{{1}}{{{a}}}$，收敛域为 $\left[-\frac{{1}}{{{a}}}, \frac{{1}}{{{a}}}\right)$",
        ]
        d_en = [
            rf"$R = {a}$, domain $(-{a}, {a})$",
            rf"$R = {a}$, domain $[-{a}, {a}]$",
            rf"$R = 1/{a}$, domain $[-1/{a}, 1/{a})$",
        ]
        ex_zh = rf"由比值法得 $R = {a}$；代入 $x = {a}$ 成调和级数发散，代入 $x = -{a}$ 成莱布尼茨交错级数收敛，故收敛域为 $[-{a}, {a})$。"
        ex_en = rf"$R = {a}$; $x = {a}$ gives the divergent harmonic series while $x = -{a}$ gives the convergent alternating harmonic series."
    else:
        b = rng.choice([4, 9, 16])
        r_true = round(math.sqrt(b))
        # sum_{n=1}^inf x^(2n) / (n^2 * b^n): |x^2 / b| < 1 => |x| < sqrt(b) = r_true; at +-r_true: sum 1/n^2 converges => [-r_true, r_true]
        s_zh = rf"针对缺项幂级数 $\sum_{{n=1}}^\infty \frac{{x^{{2n}}}}{{n^2 \cdot {b}^n}}$，注意开方求收敛半径 $R$ 并检验端点，其完整收敛域为："
        s_en = rf"Find the radius and full interval of convergence for the lacunary power series $\sum_{{n=1}}^\infty \frac{{x^{{2n}}}}{{n^2 \cdot {b}^n}}$:"
        c_zh = rf"$R = {r_true}$，收敛域为 $[-{r_true}, {r_true}]$"
        c_en = rf"$R = {r_true}$, domain $[-{r_true}, {r_true}]$"
        d_zh = [
            rf"$R = {b}$，收敛域为 $[-{b}, {b}]$",
            rf"$R = {r_true}$，收敛域为 $(-{r_true}, {r_true})$",
            rf"$R = {r_true}$，收敛域为 $[-{r_true}, {r_true})$",
        ]
        d_en = [
            rf"$R = {b}$, domain $[-{b}, {b}]$",
            rf"$R = {r_true}$, domain $(-{r_true}, {r_true})$",
            rf"$R = {r_true}$, domain $[-{r_true}, {r_true})$",
        ]
        ex_zh = rf"中心 $x=0$ 直接收敛。当 $x\ne0$ 时，本题可用实际相邻两项的比值 $\lim \left|\frac{{u_{{n+1}}}}{{u_n}}\right| = \frac{{x^2}}{{{b}}} < 1 \implies \lvert x\rvert < {r_true}$；两端点成 $\sum 1/n^2$ 收敛，故闭区间 $[-{r_true},{r_true}]$。"
        ex_en = rf"At zero all terms vanish. Elsewhere the ratio of consecutive terms gives $x^2/{b} < 1 \implies R = {r_true}$; both endpoints yield convergent $\sum 1/n^2$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_power_series_endpt",
            "uc_power_series_radius_gap",
            "uc_alt_series_abs_cond",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（求收敛半径 $R$）：本题先验中心点。其余点用实际相邻两项比值的极限，保留幂次差。小于一绝对收敛，大于一发散。",
            r"第2步（代入左右端点）：把 $x = x_0 \pm R$ 分别代入化为常数项级数。",
            r"第3步（判端点定开闭）：能收敛即取闭括号，发散取开括号。",
        ),
    )


def _uc_u12_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        # S(x) = sum_{n=1}^inf (a * x^n) / n on (-1, 1) -> S'(x) = sum_{n=0}^inf a x^n = a/(1-x) -> S(x) = -a ln(1-x) + C, S(0)=0 => C=0
        s_zh = rf"采用“先逐项求导再积分”化归几何级数，求幂级数 $S(x) = \sum_{{n=1}}^\infty \frac{{{a}x^n}}{{n}}$ 在 $(-1, 1)$ 内的和函数："
        s_en = rf"Differentiate term-by-term then integrate to sum $S(x) = \sum_{{n=1}}^\infty \frac{{{a}x^n}}{{n}}$ on $(-1, 1)$:"
        c_zh = rf"$-{a}\ln(1 - x)$"
        c_en = rf"$-{a}\ln(1 - x)$"
        d_zh = [
            rf"${a}\ln(1 - x)$",
            rf"$\frac{{{a}}}{{1 - x}}$",
            rf"$-{a}\ln(1 + x)$",
        ]
        d_en = [
            rf"${a}\ln(1 - x)$",
            rf"$\frac{{{a}}}{{1 - x}}$",
            rf"$-{a}\ln(1 + x)$",
        ]
        ex_zh = rf"逐项求导得 $S'(x) = \sum_{{n=1}}^\infty {a}x^{{n-1}} = \frac{{{a}}}{{1-x}}$，积分并代 $S(0)=0$ 定常数 $C=0$ 得 $-{a}\ln(1-x)$。"
        ex_en = rf"$S'(x) = \frac{{{a}}}{{1-x}}$; integrating from $0$ with $S(0)=0$ gives $-{a}\ln(1-x)$."
    else:
        k = rng.choice([2, 3, 4])
        # S(x) = sum_{n=0}^inf (n+1) * k * x^n = k * d/dx (sum x^(n+1)) = k * d/dx (x/(1-x)) = k / (1-x)^2
        s_zh = rf"采用“先逐项积分再求导”化归几何级数，求幂级数 $S(x) = \sum_{{n=0}}^\infty {k}(n+1)x^n$ 在 $(-1, 1)$ 内的和函数："
        s_en = rf"Integrate term-by-term then differentiate to sum $S(x) = \sum_{{n=0}}^\infty {k}(n+1)x^n$ on $(-1, 1)$:"
        c_zh = rf"$\frac{{{k}}}{{(1 - x)^2}}$"
        c_en = rf"$\frac{{{k}}}{{(1 - x)^2}}$"
        d_zh = [
            rf"$\frac{{{k}}}{{1 - x}}$",
            rf"$\frac{{{k}x}}{{(1 - x)^2}}$",
            rf"$-\frac{{{k}}}{{(1 - x)^2}}$",
        ]
        d_en = [
            rf"$\frac{{{k}}}{{1 - x}}$",
            rf"$\frac{{{k}x}}{{(1 - x)^2}}$",
            rf"$-\frac{{{k}}}{{(1 - x)^2}}$",
        ]
        ex_zh = rf"设逐项积分 $F(x) = \int_0^x S(t)dt = \sum_{{n=0}}^\infty {k}x^{{n+1}} = \frac{{{k}x}}{{1-x}}$，再求导得 $S(x) = F'(x) = \frac{{{k}}}{{(1-x)^2}}$。"
        ex_en = rf"Integrating gives $\frac{{{k}x}}{{1-x}}$; differentiating yields $\frac{{{k}}}{{(1-x)^2}}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "uc_power_series_sum_const",
            "uc_power_series_endpt",
            "uc_indef_const_c_missing",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定微积分方向）：先把指数配齐。分母有 $n$ 配 $x^n$ 求导，系数有 $n+1$ 配 $x^n$ 从零积分。",
            r"第2步（化归几何级数）：套用 $\sum_{n=0}^\infty x^n = \frac{1}{1-x}\;(|x|<1)$。",
            r"第3步（反向还原并定常数）：积分回代务必用 $S(0)$ 定出积分常数，若中途曾除以 $x$，还须直接代 $x=0$ 核验。",
        ),
    )


TEMPLATES: dict[str, KcSpecFn] = {
    "u_calc.m1.k1": _uc_m1_k1,
    "u_calc.m1.k2": _uc_m1_k2,
    "u_calc.m1.k3": _uc_m1_k3,
    "u_calc.m1.k4": _uc_m1_k4,
    "u_calc.m1.k5": _uc_m1_k5,
    "u_calc.m1.k6": _uc_m1_k6,
    "u_calc.m1.k7": _uc_m1_k7,
    "u_calc.m2.k1": _uc_m2_k1,
    "u_calc.m2.k2": _uc_m2_k2,
    "u_calc.m2.k3": _uc_m2_k3,
    "u_calc.m2.k4": _uc_m2_k4,
    "u_calc.m2.k5": _uc_m2_k5,
    "u_calc.m3.k1": _uc_m3_k1,
    "u_calc.m3.k2": _uc_m3_k2,
    "u_calc.m3.k3": _uc_m3_k3,
    "u_calc.m3.k4": _uc_m3_k4,
    "u_calc.m3.k5": _uc_m3_k5,
    "u_calc.m3.k6": _uc_m3_k6,
    "u_calc.m3.k7": _uc_m3_k7,
    "u_calc.m4.k1": _uc_m4_k1,
    "u_calc.m4.k2": _uc_m4_k2,
    "u_calc.m4.k3": _uc_m4_k3,
    "u_calc.m4.k4": _uc_m4_k4,
    "u_calc.m4.k5": _uc_m4_k5,
    "u_calc.m4.k6": _uc_m4_k6,
    "u_calc.m5.k1": _uc_m5_k1,
    "u_calc.m5.k2": _uc_m5_k2,
    "u_calc.m5.k3": _uc_m5_k3,
    "u_calc.m5.k4": _uc_m5_k4,
    "u_calc.m5.k5": _uc_m5_k5,
    "u_calc.m5.k6": _uc_m5_k6,
    "u_calc.m5.k7": _uc_m5_k7,
    "u_calc.m6.k1": _uc_m6_k1,
    "u_calc.m6.k2": _uc_m6_k2,
    "u_calc.m6.k3": _uc_m6_k3,
    "u_calc.m6.k4": _uc_m6_k4,
    "u_calc.m6.k5": _uc_m6_k5,
    "u_calc.m6.k6": _uc_m6_k6,
    "u_calc.m7.k1": _uc_m7_k1,
    "u_calc.m7.k2": _uc_m7_k2,
    "u_calc.m7.k3": _uc_m7_k3,
    "u_calc.m7.k4": _uc_m7_k4,
    "u_calc.m7.k5": _uc_m7_k5,
    "u_calc.m7.k6": _uc_m7_k6,
    "u_calc.m8.k1": _uc_m8_k1,
    "u_calc.m8.k2": _uc_m8_k2,
    "u_calc.m8.k3": _uc_m8_k3,
    "u_calc.m8.k4": _uc_m8_k4,
    "u_calc.m8.k5": _uc_m8_k5,
    "u_calc.m8.k6": _uc_m8_k6,
    "u_calc.m9.k1": _uc_m9_k1,
    "u_calc.m9.k2": _uc_m9_k2,
    "u_calc.m9.k3": _uc_m9_k3,
    "u_calc.m9.k4": _uc_m9_k4,
    "u_calc.m9.k5": _uc_m9_k5,
    "u_calc.m9.k6": _uc_m9_k6,
    "u_calc.m10.k1": _uc_m10_k1,
    "u_calc.m10.k2": _uc_m10_k2,
    "u_calc.m10.k3": _uc_m10_k3,
    "u_calc.m10.k4": _uc_m10_k4,
    "u_calc.m10.k5": _uc_m10_k5,
    # v2 Union (16 flagships ∪ 34 A-tier anchors = 47 Sub-KCs)
    "u_calc.u01.t02.s1": _uc_u01_t02_s1,
    "u_calc.u01.t03.s1": _uc_u01_t03_s1,
    "u_calc.u01.t03.s3": _uc_u01_t03_s3,
    "u_calc.u01.t04.s2": _uc_u01_t04_s2,
    "u_calc.u01.t05.s2": _uc_u01_t05_s2,
    "u_calc.u01.t05.s3": _uc_u01_t05_s3,
    "u_calc.u01.t06.s2": _uc_u01_t06_s2,
    "u_calc.u01.t06.s4": _uc_u01_t06_s4,
    "u_calc.u01.t07.s2": _uc_u01_t07_s2,
    "u_calc.u01.t08.s1": _uc_u01_t08_s1,
    "u_calc.u01.t08.s3": _uc_u01_t08_s3,
    "u_calc.u01.t09.s3": _uc_u01_t09_s3,
    "u_calc.u01.t11.s2": _uc_u01_t11_s2,
    "u_calc.u01.t12.s2": _uc_u01_t12_s2,
    "u_calc.u01.t14.s1": _uc_u01_t14_s1,
    "u_calc.u01.t14.s4": _uc_u01_t14_s4,
    "u_calc.u02.t02.s1": _uc_u02_t02_s1,
    "u_calc.u02.t04.s2": _uc_u02_t04_s2,
    "u_calc.u02.t07.s2": _uc_u02_t07_s2,
    "u_calc.u03.t02.s2": _uc_u03_t02_s2,
    "u_calc.u03.t05.s1": _uc_u03_t05_s1,
    "u_calc.u03.t08.s2": _uc_u03_t08_s2,
    "u_calc.u04.t01.s1": _uc_u04_t01_s1,
    "u_calc.u04.t03.s2": _uc_u04_t03_s2,
    "u_calc.u04.t07.s2": _uc_u04_t07_s2,
    "u_calc.u05.t04.s2": _uc_u05_t04_s2,
    "u_calc.u05.t06.s2": _uc_u05_t06_s2,
    "u_calc.u05.t10.s3": _uc_u05_t10_s3,
    "u_calc.u06.t02.s2": _uc_u06_t02_s2,
    "u_calc.u06.t04.s2": _uc_u06_t04_s2,
    "u_calc.u07.t04.s2": _uc_u07_t04_s2,
    "u_calc.u07.t08.s2": _uc_u07_t08_s2,
    "u_calc.u07.t09.s2": _uc_u07_t09_s2,
    "u_calc.u08.t03.s2": _uc_u08_t03_s2,
    "u_calc.u08.t06.s2": _uc_u08_t06_s2,
    "u_calc.u09.t03.s2": _uc_u09_t03_s2,
    "u_calc.u09.t05.s2": _uc_u09_t05_s2,
    "u_calc.u09.t11.s2": _uc_u09_t11_s2,
    "u_calc.u10.t03.s2": _uc_u10_t03_s2,
    "u_calc.u10.t05.s2": _uc_u10_t05_s2,
    "u_calc.u10.t09.s2": _uc_u10_t09_s2,
    "u_calc.u11.t03.s2": _uc_u11_t03_s2,
    "u_calc.u11.t05.s2": _uc_u11_t05_s2,
    "u_calc.u11.t09.s2": _uc_u11_t09_s2,
    "u_calc.u12.t02.s1": _uc_u12_t02_s1,
    "u_calc.u12.t07.s3": _uc_u12_t07_s3,
    "u_calc.u12.t08.s2": _uc_u12_t08_s2,
}
