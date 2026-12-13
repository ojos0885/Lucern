"""Per-KC parameterized STEM templates for ``h_math``."""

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


def _hm_m1_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6))
        return _math_choices(
            stem_zh=rf"全集 $U=\{{1,2,\ldots,{n+2}\}}$。满足 $\{{1,2\}}\subseteq A\subseteq U$ 的集合 $A$ 有多少个？",
            stem_en=rf"Let $U=\{{1,2,\ldots,{n+2}\}}$. How many sets $A$ satisfy $\{{1,2\}}\subseteq A\subseteq U$?",
            choices=(rf"{2**n}", rf"{2**n-1}", rf"{2**(n+2)}", rf"{n}"),
            explanation_zh=rf"必须选入 $1,2$，余下 ${n}$ 个元素各有取、舍两种选择，两端的集合都允许，故有 $2^{{{n}}}={2**n}$ 个。",
            explanation_en=rf"The two required elements leave ${n}$ independent binary choices, hence $2^{{{n}}}={2**n}$ sets.",
            misc_codes=(
                "hm_empty_set_omitted",
                "hm_set_rep_var_confused",
                "hm_set_unique_violated",
            ),
        )
    a = rng.choice([2, 3, 4])
    return kc_spec(
        stem_zh=f"已知集合 $A = \\{{x \\mid x^2 - {a * a} = 0\\}}$，$B = \\{{x \\mid mx - 1 = 0\\}}$，若 $B \\subseteq A$，则实数 $m$ 的所有可能取值构成的集合含元素个数为：",
        stem_en=f"Let $A = \\{{x \\mid x^2 - {a * a} = 0\\}}$ and $B = \\{{x \\mid mx - 1 = 0\\}}$. If $B \\subseteq A$, how many real values of $m$ exist?",
        correct_zh="$3$ 个",
        correct_en="$3$ values",
        distractors_zh=["$2$ 个", "$1$ 个", "$4$ 个"],
        distractors_en=["$2$ values", "$1$ value", "$4$ values"],
        explanation_zh=f"$A=\\{{-{a},{a}\\}}$。当 $B=\\emptyset$ 时 $m=0$ 满足 $\\emptyset\\subseteq A$；当 $B\\neq\\emptyset$ 时 $1/m = \\pm {a} \\implies m=\\pm 1/{a}$，共 $3$ 个。",
        explanation_en=f"$B=\\emptyset$ when $m=0$, plus $1/m = \\pm {a}$, giving $3$ valid values of $m$.",
        misc_codes=("hm_empty_set_omitted", "hm_set_unique_violated", "converse_confusion"),
    )


def _hm_m1_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"对实数 $x$，要使 $x>a$ 是 $x^2>{n*n}$ 的充分条件，实数 $a$ 的最小值是多少？",
            stem_en=rf"For real $x$, what is the least real $a$ for which $x>a$ is sufficient for $x^2>{n*n}$?",
            choices=(rf"{n}", rf"-{n}", rf"{n*n}", r"0"),
            explanation_zh=rf"要有 $(a,+\infty)\subseteq(-\infty,-{n})\cup({n},+\infty)$。取 $a={n}$ 已满足，若再小，$x={n}$ 就是反例。",
            explanation_en=rf"The ray $(a,+\infty)$ must lie in the solution set. The boundary $a={n}$ works. For any smaller $a$, $x={n}$ is a counterexample.",
            misc_codes=("converse_confusion", "hm_ineq_endpt_eq_err", "hm_abs_neg_branch_drop"),
        )
    k = rng.choice([1, 2, 3])
    return kc_spec(
        stem_zh=f"设 $x \\in \\mathbb{{R}}$，则「$x > {k + 2}$」是「$x^2 > {k * k}$」的：",
        stem_en=f"For $x \\in \\mathbb{{R}}$, '$x > {k + 2}$' is a ______ condition for '$x^2 > {k * k}$':",
        correct_zh="充分不必要条件",
        correct_en="Sufficient but not necessary",
        distractors_zh=["必要不充分条件", "充要条件", "既不充分也不必要条件"],
        distractors_en=[
            "Necessary but not sufficient",
            "Necessary and sufficient",
            "Neither sufficient nor necessary",
        ],
        explanation_zh=f"$x > {k + 2} \\implies x^2 > {(k + 2) ** 2} > {k * k}$ 充分；反之 $x^2 > {k * k}$ 也可由 $x < -{k}$ 满足，故不必要。",
        explanation_en=f"$x>{k + 2}$ implies $x^2>{(k + 2) ** 2}>{k * k}$, while $x^2>{k * k}$ also holds for $x<-{k}$, so it is sufficient but not necessary.",
        misc_codes=("converse_confusion", "hm_quantifier_neg_err", "hm_empty_set_omitted"),
    )


def _hm_m1_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6))
        return _math_choices(
            stem_zh=rf"命题“每个整数 $x$ 都满足 $x^2>{n*n}$”的否定中，符合该存在命题的整数 $x$ 共有多少个？",
            stem_en=rf"Negate “Every integer $x$ satisfies $x^2>{n*n}$.” How many integers witness the resulting statement?",
            choices=(rf"{2*n+1}", rf"{2*n-1}", rf"{n}", rf"{2*n}"),
            explanation_zh=rf"否定是“存在整数 $x$，使 $x^2\le {n*n}$”。从 $-{n}$ 到 ${n}$ 包括两个端点和 $0$，共有 ${2*n+1}$ 个。",
            explanation_en=rf"The negation is $\exists x\in\mathbb Z,\ x^2\le {n*n}$. Include both endpoints of $[-{n},{n}]$ and zero to obtain ${2*n+1}$ integers.",
            misc_codes=("hm_ineq_endpt_eq_err", "hm_abs_neg_branch_drop", "hm_quantifier_neg_err"),
        )
    c = rng.choice([2, 3, 4])
    return kc_spec(
        stem_zh=f"命题「$\\forall x \\in \\mathbb{{R}},\\; x^2 - {c}x + {c} > 0$」的否定是：",
        stem_en=f"What is the negation of $\\forall x \\in \\mathbb{{R}},\\; x^2 - {c}x + {c} > 0$?",
        correct_zh=f"$\\exists x_0 \\in \\mathbb{{R}},\\; x_0^2 - {c}x_0 + {c} \\le 0$",
        correct_en=f"$\\exists x_0 \\in \\mathbb{{R}},\\; x_0^2 - {c}x_0 + {c} \\le 0$",
        distractors_zh=[
            f"$\\exists x_0 \\in \\mathbb{{R}},\\; x_0^2 - {c}x_0 + {c} < 0$",
            f"$\\forall x \\in \\mathbb{{R}},\\; x^2 - {c}x + {c} \\le 0$",
            f"$\\forall x \\in \\mathbb{{R}},\\; x^2 - {c}x + {c} < 0$",
        ],
        distractors_en=[
            f"$\\exists x_0 \\in \\mathbb{{R}},\\; x_0^2 - {c}x_0 + {c} < 0$",
            f"$\\forall x \\in \\mathbb{{R}},\\; x^2 - {c}x + {c} \\le 0$",
            f"$\\forall x \\in \\mathbb{{R}},\\; x^2 - {c}x + {c} < 0$",
        ],
        explanation_zh="全称命题否定规则为“改量词、否结论”，$\\forall$ 变为 $\\exists$，$>0$ 的否定为 $\\le 0$。",
        explanation_en="Negating a universal statement switches $\\forall$ to $\\exists$ and negates $>0$ to $\\le 0$.",
        misc_codes=("hm_quantifier_neg_err", "converse_confusion", "hm_empty_set_omitted"),
    )


def _hm_m1_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((3, 4, 5, 6, 7, 8))
        return _math_choices(
            stem_zh=rf"长方形周长为 ${4*n}$，两边长均为正数，面积最大是多少？",
            stem_en=rf"A rectangle has perimeter ${4*n}$ and positive side lengths. What is its maximum area?",
            choices=(rf"{n*n}", rf"{4*n*n}", rf"{2*n}", rf"{n*n-1}"),
            explanation_zh=rf"设边长为 $x,y$，则 $x+y={2*n}$。由基本不等式，$xy\le ((x+y)/2)^2={n*n}$，当且仅当 $x=y={n}$ 时取到。",
            explanation_en=rf"For sides $x,y>0$, $x+y={2*n}$. AM–GM gives $xy\le((x+y)/2)^2={n*n}$ with equality exactly at $x=y={n}$.",
            misc_codes=(
                "hm_am_gm_eq_unverified",
                "hm_am_gm_sign_neg_miss",
                "domain_boundary_omitted",
            ),
        )
    a = rng.choice([9, 16, 25])
    r = int(math.isqrt(a))
    min_v = 2 * r + 1
    return kc_spec(
        stem_zh=f"已知 $x > 1$，则函数 $y = x + \\frac{{{a}}}{{x - 1}}$ 的最小值为：",
        stem_en=f"For $x > 1$, find the minimum value of $y = x + \\frac{{{a}}}{{x - 1}}$:",
        correct_zh=f"${min_v}$",
        correct_en=f"${min_v}$",
        distractors_zh=[f"${2 * r}$", f"${min_v - 2}$", f"${a + 1}$"],
        distractors_en=[f"${2 * r}$", f"${min_v - 2}$", f"${a + 1}$"],
        explanation_zh=f"由基本不等式配凑定积：$y = (x - 1) + \\frac{{{a}}}{{x - 1}} + 1 \\ge 2\\sqrt{{{a}}} + 1 = {min_v}$，当且仅当 $x-1={r}$，即 $x={r+1}$ 时等号成立。",
        explanation_en=f"By AM-GM, rewrite as $(x-1) + \\frac{{{a}}}{{x-1}} + 1 \\ge 2\\sqrt{{{a}}} + 1 = {min_v}$. Equality holds precisely at $x={r+1}$.",
        misc_codes=("hm_am_gm_eq_unverified", "domain_boundary_omitted", "converse_confusion"),
    )


def _hm_m1_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6))
        return _math_choices(
            stem_zh=rf"求不等式 $\lvert 2x+{2*n}\rvert\le 2$ 的实数解集。",
            stem_en=rf"Solve $\lvert 2x+{2*n}\rvert\le 2$ over the reals.",
            choices=(rf"[{-n-1},{1-n}]", rf"({-n-1},{1-n})", rf"[{n-1},{n+1}]", rf"[{-n-2},{2-n}]"),
            explanation_zh=rf"两边同除以 $2$ 得 $-1\le x+{n}\le1$，再减去 ${n}$ 得 ${-n-1}\le x\le{1-n}$。",
            explanation_en=rf"Divide by $2$ and write $-1\le x+{n}\le1$. Subtract ${n}$ throughout to get $[{-n-1},{1-n}]$.",
            misc_codes=("hm_ineq_endpt_eq_err", "hm_abs_neg_branch_drop", "hm_frac_ineq_cross_mul"),
        )
    c = rng.choice([2, 3, 4])
    k = rng.choice([1, 2])
    return kc_spec(
        stem_zh=f"绝对值不等式 $|x - {k}| > {c}$ 的实数解集为：",
        stem_en=f"Solve the inequality $|x - {k}| > {c}$:",
        correct_zh=f"$(-\\infty, {k - c}) \\cup ({k + c}, +\\infty)$",
        correct_en=f"$(-\\infty, {k - c}) \\cup ({k + c}, +\\infty)$",
        distractors_zh=[
            f"$({k - c}, {k + c})$",
            f"$({k + c}, +\\infty)$",
            f"$(-\\infty, -{c}) \\cup ({c}, +\\infty)$",
        ],
        distractors_en=[
            f"$({k - c}, {k + c})$",
            f"$({k + c}, +\\infty)$",
            f"$(-\\infty, -{c}) \\cup ({c}, +\\infty)$",
        ],
        explanation_zh=f"大于取两边：$x - {k} > {c}$ 或 $x - {k} < -{c}$，解得 $x > {k + c}$ 或 $x < {k - c}$。",
        explanation_en=f"$x - {k} > {c}$ or $x - {k} < -{c}$ gives $(-\\infty, {k - c}) \\cup ({k + c}, +\\infty)$.",
        misc_codes=("hm_ineq_endpt_eq_err", "hm_abs_neg_branch_drop", "hm_func_shift_reflect_err"),
    )


def _hm_m2_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((4, 5, 6, 7, 8, 9))
        return _math_choices(
            stem_zh=rf"求函数 $g(x)=\dfrac{{\sqrt{{x-2}}}}{{\sqrt{{{n}-x}}}}$ 的定义域。",
            stem_en=rf"What is the domain of $g(x)=\dfrac{{\sqrt{{x-2}}}}{{\sqrt{{{n}-x}}}}$?",
            choices=(rf"[2,{n})", rf"(2,{n}]", rf"[2,{n}]", rf"(2,{n})"),
            explanation_zh=rf"分子的被开方数可以为零，分母的被开方数必须为正，由 $x-2\ge0$ 且 ${n}-x>0$ 得 $[2,{n})$。",
            explanation_en=rf"The numerator may vanish but the denominator cannot. Intersect $x\ge2$ with $x<{n}$ to obtain $[2,{n})$.",
            misc_codes=(
                "domain_boundary_omitted",
                "hm_power_func_quad_dom_err",
                "hm_ineq_endpt_eq_err",
            ),
        )
    a = rng.choice([1, 2, 3])
    b = a + rng.choice([2, 3])
    return kc_spec(
        stem_zh=f"函数 $f(x) = \\frac{{\\sqrt{{x - {a}}}}}{{x - {b}}}$ 的定义域为：",
        stem_en=f"Find the domain of $f(x) = \\frac{{\\sqrt{{x - {a}}}}}{{x - {b}}}$:",
        correct_zh=f"$[{a}, {b}) \\cup ({b}, +\\infty)$",
        correct_en=f"$[{a}, {b}) \\cup ({b}, +\\infty)$",
        distractors_zh=[
            f"$({a}, {b}) \\cup ({b}, +\\infty)$",
            f"$[{a}, +\\infty)$",
            f"$({a}, +\\infty)$",
        ],
        distractors_en=[
            f"$({a}, {b}) \\cup ({b}, +\\infty)$",
            f"$[{a}, +\\infty)$",
            f"$({a}, +\\infty)$",
        ],
        explanation_zh=f"偶次根式要求被开方数 $x - {a} \\ge 0$ 且分母 $x - {b} \\neq 0$，故为 $[{a},{b})\\cup({b},+\\infty)$。",
        explanation_en=f"Require $x - {a} \\ge 0$ and $x - {b} \\neq 0$, giving $[{a},{b})\\cup({b},+\\infty)$.",
        misc_codes=(
            "hm_ineq_endpt_eq_err",
            "domain_boundary_omitted",
            "hm_power_func_quad_dom_err",
        ),
    )


def _hm_m2_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"已知 $f$ 是定义在 $\mathbb R$ 上的偶函数，且 $f(0)=1$，$f({n})={n+3}$。求 $f(-{n})-f(0)$。",
            stem_en=rf"An even function $f$ on $\mathbb R$ has $f(0)=1$ and $f({n})={n+3}$. Find $f(-{n})-f(0)$.",
            choices=(rf"{n+2}", rf"{-n-4}", rf"{n+3}", rf"{n+4}"),
            explanation_zh=rf"偶函数满足 $f(-{n})=f({n})={n+3}$，故所求为 ${n+3}-1={n+2}$。",
            explanation_en=rf"Evenness gives $f(-{n})=f({n})={n+3}$. Subtract $1$ to get ${n+2}$.",
            misc_codes=(
                "hm_parity_domain_sym_miss",
                "domain_boundary_omitted",
                "hm_func_shift_reflect_err",
            ),
        )
    a = rng.choice([2, 3, 5])
    x0 = rng.choice([2, 3])
    val = a * x0**3 + x0
    return kc_spec(
        stem_zh=f"已知定义在 $\\mathbb{{R}}$ 上的奇函数 $f(x)$ 在 $x > 0$ 时满足 $f(x) = {a}x^3 + x$，则 $f(-{x0})$ 等于：",
        stem_en=f"An odd function $f$ on $\\mathbb{{R}}$ satisfies $f(x) = {a}x^3 + x$ for $x > 0$. Evaluate $f(-{x0})$:",
        correct_zh=f"${-val}$",
        correct_en=f"${-val}$",
        distractors_zh=[f"${val}$", f"${-a * x0 ** 3 + x0}$", f"${a * x0 ** 3 - x0}$"],
        distractors_en=[f"${val}$", f"${-a * x0 ** 3 + x0}$", f"${a * x0 ** 3 - x0}$"],
        explanation_zh=f"奇函数满足 $f(-{x0}) = -f({x0}) = -({a}\\cdot {x0}^3 + {x0}) = {-val}$。",
        explanation_en=f"Since $f$ is odd, $f(-{x0}) = -f({x0}) = -{val}$.",
        misc_codes=(
            "hm_parity_domain_sym_miss",
            "hm_monotone_interval_union",
            "domain_boundary_omitted",
        ),
    )


def _hm_m2_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4))
        return _math_choices(
            stem_zh=rf"定义在 $\mathbb R$ 上的函数满足 $f(x+{n})=-f(x)$ 且 $f(1)={n+2}$。求 $f({5*n+1})+f({2*n+1})$。",
            stem_en=rf"For all real $x$, $f(x+{n})=-f(x)$ and $f(1)={n+2}$. Find $f({5*n+1})+f({2*n+1})$.",
            choices=(r"0", rf"{2*n+4}", rf"{-n-2}", rf"{n+2}"),
            explanation_zh=rf"每平移 ${n}$ 个单位函数值变号一次。两个自变量比 $1$ 分别多 $5$ 个和 $2$ 个这样的单位段，故两值互为相反数。",
            explanation_en=rf"Each shift by ${n}$ reverses the sign. Starting at $1$, five shifts and two shifts give opposite values whose sum is zero.",
            misc_codes=(
                "hm_sym_period_formula_swap",
                "hm_func_shift_reflect_err",
                "hm_parity_domain_sym_miss",
            ),
        )
    v1 = rng.choice([3, 5, 7])
    return kc_spec(
        stem_zh=f"已知定义在 $\\mathbb{{R}}$ 上的奇函数 $f(x)$ 满足 $f(x + 2) = -f(x)$，且 $f(1) = {v1}$，则 $f(7)$ 的值为：",
        stem_en=f"An odd function $f$ on $\\mathbb{{R}}$ satisfies $f(x+2)=-f(x)$ and $f(1)={v1}$. Find $f(7)$:",
        correct_zh=f"${-v1}$",
        correct_en=f"${-v1}$",
        distractors_zh=[f"${v1}$", "$0$", f"${2 * v1}$"],
        distractors_en=[f"${v1}$", "$0$", f"${2 * v1}$"],
        explanation_zh=f"由 $f(x+4)=-f(x+2)=f(x)$ 知 $4$ 是它的一个周期，故 $f(7) = f(7-8) = f(-1) = -f(1) = {-v1}$。",
        explanation_en=f"$f(x+4)=f(x)$ gives period $4$, so $f(7) = f(-1) = -f(1) = {-v1}$.",
        misc_codes=(
            "hm_sym_period_formula_swap",
            "hm_parity_domain_sym_miss",
            "hm_func_shift_reflect_err",
        ),
    )


def _hm_m2_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6))
        return _math_choices(
            stem_zh=rf"函数 $f$ 的定义域为 $[1,{n*n})$，求 $f(x^2)$ 在实数范围内的定义域。",
            stem_en=rf"The domain of $f$ is $[1,{n*n})$. Find the real domain of $f(x^2)$.",
            choices=(
                rf"(-{n},-1]\cup[1,{n})",
                rf"[1,{n})",
                rf"[-{n},-1)\cup(1,{n}]",
                rf"(-{n},{n})",
            ),
            explanation_zh=rf"由 $1\le x^2<{n*n}$ 得 $1\le \lvert x\rvert<{n}$，故两支为 $(-{n},-1]$ 和 $[1,{n})$。",
            explanation_en=rf"The condition $1\le x^2<{n*n}$ means $1\le \lvert x\rvert<{n}$ and gives both intervals $(-{n},-1]$ and $[1,{n})$.",
            misc_codes=("hm_abs_neg_branch_drop", "hm_ineq_endpt_eq_err", "hm_composite_inner_dom"),
        )
    b = rng.choice([4, 6, 8])
    return kc_spec(
        stem_zh=f"已知函数 $f(x)$ 的定义域为 $[0, {b}]$，则复合函数 $g(x) = f(2x)$ 的定义域是：",
        stem_en=f"If the domain of $f(x)$ is $[0, {b}]$, find the domain of $g(x) = f(2x)$:",
        correct_zh=f"$[0, {b // 2}]$",
        correct_en=f"$[0, {b // 2}]$",
        distractors_zh=[f"$[0, {2 * b}]$", f"$[0, {b}]$", f"$[{b // 2}, {b}]$"],
        distractors_en=[f"$[0, {2 * b}]$", f"$[0, {b}]$", f"$[{b // 2}, {b}]$"],
        explanation_zh=f"令内层 $2x$ 落在 $f$ 的定义域 $[0, {b}]$ 内，即 $0 \\le 2x \\le {b} \\implies 0 \\le x \\le {b // 2}$。",
        explanation_en=f"Require $0 \\le 2x \\le {b}$, giving $0 \\le x \\le {b // 2}$.",
        misc_codes=("hm_composite_inner_dom", "hm_piecewise_branch_err", "domain_boundary_omitted"),
    )


def _hm_m2_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"在 $[0,+\infty)$ 上，函数 $f(x)=x^2+x-{n*n+n+1}$ 的零点在哪个区间内？",
            stem_en=rf"Which interval contains the nonnegative zero of $f(x)=x^2+x-{n*n+n+1}$?",
            choices=(rf"({n},{n+1})", rf"({n-1},{n})", rf"({n+1},{n+2})", rf"({n+2},{n+3})"),
            explanation_zh=rf"函数在非负半轴上连续且严格递增。因 $f({n})=-1$，$f({n+1})={2*n+1}>0$，故唯一的非负零点在 $({n},{n+1})$ 内。",
            explanation_en=rf"On $[0,+\infty)$ the function is continuous and strictly increasing. Since $f({n})=-1$ and $f({n+1})={2*n+1}$ there is exactly one zero in $({n},{n+1})$.",
            misc_codes=(
                "hm_zero_thm_endpt_miss",
                "hm_monotone_interval_union",
                "domain_boundary_omitted",
            ),
        )
    c, lo, hi = rng.choice([(5, 1, 2), (10, 2, 3), (18, 3, 4)])
    return kc_spec(
        stem_zh=f"单调递增函数 $f(x) = 2^x + x - {c}$ 的唯一零点所在的开区间是：",
        stem_en=f"In which integer interval does the unique zero of $f(x) = 2^x + x - {c}$ lie?",
        correct_zh=f"$({lo}, {hi})$",
        correct_en=f"$({lo}, {hi})$",
        distractors_zh=[f"$({lo - 1}, {lo})$", f"$({hi}, {hi + 1})$", f"$({hi + 1}, {hi + 2})$"],
        distractors_en=[f"$({lo - 1}, {lo})$", f"$({hi}, {hi + 1})$", f"$({hi + 1}, {hi + 2})$"],
        explanation_zh=f"计算端点值：$f({lo}) = {2 ** lo + lo - c} < 0$ 而 $f({hi}) = {2 ** hi + hi - c} > 0$，函数连续且严格递增，由零点存在定理知零点在 $({lo},{hi})$。",
        explanation_en=f"$f({lo})={2 ** lo + lo - c}<0$ and $f({hi})={2 ** hi + hi - c}>0$, so by IVT the root lies in $({lo},{hi})$.",
        misc_codes=(
            "hm_zero_thm_endpt_miss",
            "hm_monotone_interval_union",
            "domain_boundary_omitted",
        ),
    )


def _hm_m3_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"计算 $({n*n*n})^{{-2/3}}$。",
            stem_en=rf"Evaluate $({n*n*n})^{{-2/3}}$.",
            choices=(
                rf"\frac{{1}}{{{n*n}}}",
                rf"{n*n}",
                rf"-\frac{{1}}{{{n*n}}}",
                rf"\frac{{1}}{{{n}}}",
            ),
            explanation_zh=rf"正数 ${n*n*n}$ 的立方根是 ${n}$，负指数表示取倒数，故原式 $={n}^{{-2}}=\frac{{1}}{{{n*n}}}$。",
            explanation_en=rf"Take the cube root ${n}$ and then the reciprocal of its square, giving ${n}^{{-2}}=\frac{{1}}{{{n*n}}}$.",
            misc_codes=(
                "hm_exp_base_mono_swap",
                "hm_power_func_quad_dom_err",
                "hm_even_root_abs_drop",
            ),
        )
    base = rng.choice([3, 4, 5])
    return kc_spec(
        stem_zh=f"计算分数指数幂 $({base}^3)^{{2/3}} + {base}^0$ 的精确值为：",
        stem_en=f"Evaluate $({base}^3)^{{2/3}} + {base}^0$:",
        correct_zh=f"${base * base + 1}$",
        correct_en=f"${base * base + 1}$",
        distractors_zh=[f"${base * base}$", f"${base * 2 + 1}$", f"${base ** 3 + 1}$"],
        distractors_en=[f"${base * base}$", f"${base * 2 + 1}$", f"${base ** 3 + 1}$"],
        explanation_zh=f"$({base}^3)^{{2/3}} = {base}^2 = {base * base}$，且 ${base}^0 = 1$，相加得 ${base * base + 1}$。",
        explanation_en=f"$({base}^3)^{{2/3}} = {base}^2 = {base * base}$ and ${base}^0 = 1$, sum $= {base * base + 1}$.",
        misc_codes=("hm_even_root_abs_drop", "hm_power_func_quad_dom_err", "hm_exp_base_mono_swap"),
    )


def _hm_m3_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6))
        return _math_choices(
            stem_zh=rf"已知 $a>0$，$a\ne1$，$y=a^x$ 在 $[0,2]$ 上的最小值是 $\dfrac{{1}}{{{n*n}}}$，求 $a$。",
            stem_en=rf"For $a>0$, $a\ne1$, the minimum of $a^x$ on $[0,2]$ is $\dfrac{{1}}{{{n*n}}}$. Find $a$.",
            choices=(
                rf"\frac{{1}}{{{n}}}",
                rf"{n}",
                rf"\frac{{1}}{{{n*n}}}",
                rf"-\frac{{1}}{{{n}}}",
            ),
            explanation_zh=rf"最小值小于 $a^0=1$，所以 $0<a<1$，在右端点有 $a^2=1/{n*n}$，取正根得 $a=1/{n}$。",
            explanation_en=rf"The minimum lies below $a^0=1$, so $0<a<1$. Thus $a^2=1/{n*n}$ at the right endpoint and $a=1/{n}$.",
            misc_codes=(
                "hm_exp_base_mono_swap",
                "hm_even_root_abs_drop",
                "domain_boundary_omitted",
            ),
        )
    k = rng.choice([2, 3])
    rhs = Fraction(k * k + 1, k)
    return kc_spec(
        stem_zh=f"指数函数 $y = a^x$（$a>0, a\\neq 1$）在 $[-1, 1]$ 上的最大值与最小值之和为 ${fmt_frac(rhs)}$，则底数 $a$ 等于：",
        stem_en=f"If $y = a^x$ ($a>0, a\\neq 1$) on $[-1, 1]$ satisfies $\\max y + \\min y = {fmt_frac(rhs)}$, find $a$:",
        correct_zh=f"${k}$ 或 $\\frac{{1}}{{{k}}}$",
        correct_en=f"${k}$ or $\\frac{{1}}{{{k}}}$",
        distractors_zh=[
            f"仅 ${k}$",
            f"仅 $\\frac{{1}}{{{k}}}$",
            f"${k + 1}$ 或 $\\frac{{1}}{{{k + 1}}}$",
        ],
        distractors_en=[
            f"Only ${k}$",
            f"Only $\\frac{{1}}{{{k}}}$",
            f"${k + 1}$ or $\\frac{{1}}{{{k + 1}}}$",
        ],
        explanation_zh=f"无论 $a>1$ 还是 $0<a<1$，最值均在 $x=\\pm 1$ 取到，故 $a + \\frac{{1}}{{a}} = {fmt_frac(rhs)}$，解得 $a = {k}$ 或 $a = \\frac{{1}}{{{k}}}$。",
        explanation_en=f"Extrema occur at $x=\\pm 1$, so $a + 1/a = {fmt_frac(rhs)} \\implies a = {k}$ or $1/{k}$.",
        misc_codes=("hm_exp_base_mono_swap", "hm_func_shift_reflect_err", "hm_log_arg_domain_drop"),
    )


def _hm_m3_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"求实数 $x$，使 $\log_{{{n}}}(x-1)+\log_{{{n}}}(x+1)=2$。",
            stem_en=rf"Solve $\log_{{{n}}}(x-1)+\log_{{{n}}}(x+1)=2$ over the reals.",
            choices=(
                rf"x=\sqrt{{{n*n+1}}}",
                rf"x=\pm\sqrt{{{n*n+1}}}",
                rf"x={n}",
                rf"x=\sqrt{{{n*n-1}}}",
            ),
            explanation_zh=rf"两个真数均为正要求 $x>1$。合并对数得 $x^2-1={n*n}$，只有正根 $\sqrt{{{n*n+1}}}$ 满足条件。",
            explanation_en=rf"Both arguments must be positive, so $x>1$. Combining the logs gives $x^2-1={n*n}$ and only $\sqrt{{{n*n+1}}}$ is admissible.",
            misc_codes=(
                "hm_log_arg_domain_drop",
                "hm_log_sum_as_prod_err",
                "hm_log_change_base_err",
            ),
        )
    p, q = rng.choice([(2, 3), (2, 5), (3, 5), (4, 3), (4, 5)])
    ans = Fraction(q, p)
    return kc_spec(
        stem_zh=f"利用对数换底公式化简计算 $\\log_{{2^{{{p}}}}} 2^{{{q}}} \\cdot \\log_3 9$ 的值为：",
        stem_en=f"Evaluate $\\log_{{2^{{{p}}}}} 2^{{{q}}} \\cdot \\log_3 9$:",
        correct_zh=f"${fmt_frac(2 * ans)}$",
        correct_en=f"${fmt_frac(2 * ans)}$",
        distractors_zh=[
            f"${fmt_frac(ans)}$",
            f"${fmt_frac(Fraction(2 * p, q))}$",
            f"${2 * p * q}$",
        ],
        distractors_en=[
            f"${fmt_frac(ans)}$",
            f"${fmt_frac(Fraction(2 * p, q))}$",
            f"${2 * p * q}$",
        ],
        explanation_zh=f"由换底公式 $\\log_{{a^m}} b^n = \\frac{{n}}{{m}}\\log_a b$，得 $\\frac{{{q}}}{{{p}}} \\times 2 = {fmt_frac(2 * ans)}$。",
        explanation_en=f"$\\log_{{2^{{{p}}}}} 2^{{{q}}} = {q}/{p}$ and $\\log_3 9 = 2$, product is ${fmt_frac(2 * ans)}$.",
        misc_codes=("hm_log_change_base_err", "hm_log_arg_domain_drop", "hm_exp_base_mono_swap"),
    )


def _hm_m3_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6))
        return _math_choices(
            stem_zh=rf"当 $a>0$ 且 $a\ne1$ 时，所有曲线 $y=\log_a({n}-x)+2$ 都经过哪个点？",
            stem_en=rf"Which point lies on every graph $y=\log_a({n}-x)+2$ for $a>0$, $a\ne1$?",
            choices=(rf"({n-1},2)", rf"({n},2)", rf"({n+1},2)", rf"({n-1},0)"),
            explanation_zh=rf"令真数 ${n}-x=1$，则 $x={n-1}$，此时 $y=\log_a 1+2=2$ 与底数无关。",
            explanation_en=rf"Set the argument ${n}-x$ equal to $1$. Then $x={n-1}$ and $y=2$ for every allowed base.",
            misc_codes=(
                "hm_log_arg_domain_drop",
                "hm_func_shift_reflect_err",
                "hm_exp_log_inv_sym_err",
            ),
        )
    a = rng.choice([1, 2, 3])
    return kc_spec(
        stem_zh=f"对数函数 $f(x) = \\log_{{a}}(x - {a})$（$a>0$ 且 $a\\neq 1$）的定义域及图像恒过的定点分别是：",
        stem_en=f"Find the domain and common point of $f(x) = \\log_{{a}}(x - {a})$ ($a>0, a\\neq 1$):",
        correct_zh=f"$({a}, +\\infty)$，定点 $({a + 1}, 0)$",
        correct_en=f"$({a}, +\\infty)$, common point $({a + 1}, 0)$",
        distractors_zh=[
            f"$[{a}, +\\infty)$，定点 $({a + 1}, 0)$",
            f"$({a}, +\\infty)$，定点 $({a}, 1)$",
            "$(0, +\\infty)$，定点 $(1, 0)$",
        ],
        distractors_en=[
            f"$[{a}, +\\infty)$, common point $({a + 1}, 0)$",
            f"$({a}, +\\infty)$, common point $({a}, 1)$",
            "$(0, +\\infty)$, common point $(1, 0)$",
        ],
        explanation_zh=f"真数 $x - {a} > 0 \\implies x > {a}$；令 $x - {a} = 1$ 得 $x = {a + 1}, y = \\log_a 1 = 0$。",
        explanation_en=f"Argument $x-{a}>0$ gives domain $({a},+\\infty)$; setting $x-{a}=1$ yields common point $({a + 1}, 0)$.",
        misc_codes=("hm_log_arg_domain_drop", "hm_log_change_base_err", "hm_exp_base_mono_swap"),
    )


def _hm_m3_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"幂函数 $f(x)=x^{{-2}}$ 在 $[1,{n}]$ 上的值域是什么？",
            stem_en=rf"Find the range of $f(x)=x^{{-2}}$ on $[1,{n}]$.",
            choices=(
                rf"[\frac{{1}}{{{n*n}}},1]",
                rf"[1,{n*n}]",
                rf"[\frac{{1}}{{{n}}},1]",
                r"(0,1]",
            ),
            explanation_zh=rf"在正半轴上，$1/x^2$ 连续且严格递减。两端的函数值为 $1$ 和 $1/{n*n}$，均可取得。",
            explanation_en=rf"On the positive axis $1/x^2$ is continuous and strictly decreasing. The two endpoint values $1$ and $1/{n*n}$ are attained.",
            misc_codes=(
                "hm_exp_base_mono_swap",
                "hm_power_func_quad_dom_err",
                "domain_boundary_omitted",
            ),
        )
    case = rng.choice(
        [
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
                r"定义域为 $[0, +\infty)$，在 $[0, +\infty)$ 上单调递增",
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
        ]
    )
    return kc_spec(
        stem_zh=rf"关于常见幂函数 {case[0]} 的定义域与单调性特征，下列说法正确的是：",
        stem_en=rf"Which property holds for the power function {case[1]}?",
        correct_zh=case[2],
        correct_en=case[3],
        distractors_zh=case[4],
        distractors_en=case[5],
        misc_codes=(
            "domain_boundary_omitted",
            "hm_parity_domain_sym_miss",
            "hm_exp_base_mono_swap",
        ),
        explanation_zh=case[6],
        explanation_en=case[7],
    )


def _hm_m3_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"若 $x={n}$，求增长因子 $\dfrac{{2^{{x+1}}}}{{2^x}}$ 与 $\dfrac{{(x+1)^2}}{{x^2}}$ 的差（前者减后者）。",
            stem_en=rf"At $x={n}$, subtract the one-step growth factor $(x+1)^2/x^2$ from $2^{{x+1}}/2^x$.",
            choices=(
                rf"{fmt_frac(Fraction(n*n-2*n-1,n*n))}",
                rf"{fmt_frac(Fraction(2*n+1-n*n,n*n))}",
                r"2",
                rf"{fmt_frac(Fraction((n+1)**2,n*n))}",
            ),
            explanation_zh=rf"指数函数的相邻值之比恒为 $2$，而平方函数在这里的比值为 ${((n+1)**2)}/{n*n}$，差为 ${fmt_frac(Fraction(n*n-2*n-1,n*n))}$。",
            explanation_en=rf"The exponential ratio is $2$. The quadratic ratio here is ${((n+1)**2)}/{n*n}$, so the difference is ${fmt_frac(Fraction(n*n-2*n-1,n*n))}$.",
            misc_codes=(
                "hm_exp_base_mono_swap",
                "hm_composite_inner_dom",
                "domain_boundary_omitted",
            ),
        )
    return kc_spec(
        stem_zh="当自变量 $x \\to +\\infty$ 时，比较三类基本初等函数 $y_1 = 2^x$、$y_2 = x^{10}$、$y_3 = \\log_2 x$ 的增长速度，由快到慢排列是：",
        stem_en="As $x \\to +\\infty$, order $y_1 = 2^x$, $y_2 = x^{10}$, and $y_3 = \\log_2 x$ from fastest to slowest growth:",
        correct_zh="$2^x > x^{10} > \\log_2 x$",
        correct_en="$2^x > x^{10} > \\log_2 x$",
        distractors_zh=[
            "$x^{10} > 2^x > \\log_2 x$",
            "$2^x > \\log_2 x > x^{10}$",
            "$\\log_2 x > x^{10} > 2^x$",
        ],
        distractors_en=[
            "$x^{10} > 2^x > \\log_2 x$",
            "$2^x > \\log_2 x > x^{10}$",
            "$\\log_2 x > x^{10} > 2^x$",
        ],
        explanation_zh="在趋于无穷大时，底数大于 $1$ 的指数函数增长速度最终超过任何固定正指数的幂函数，后者又超过对数函数 $\\log_2 x$。",
        explanation_en="Asymptotically as $x\\to+\\infty$, exponential growth dominates any fixed positive power of $x$, which in turn dominates $\\log_2 x$.",
        misc_codes=("hm_exp_base_mono_swap", "hm_zero_thm_endpt_miss", "hm_log_arg_domain_drop"),
    )


def _hm_m4_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((3, 4, 5))
        return _math_choices(
            stem_zh=rf"扇形面积为 ${n*n}$，弧长为 ${2*n}$。它的圆心角是多少弧度？",
            stem_en=rf"A sector has area ${n*n}$ and arc length ${2*n}$. What is its central angle in radians?",
            choices=(r"2", r"1", r"\frac{1}{2}", r"4"),
            explanation_zh=rf"由 $S=lr/2$ 求得半径 $r=2S/l={n}$，再由弧长公式得 $\alpha=l/r=2$。",
            explanation_en=rf"First find $r=2S/l={n}$ from $S=lr/2$. The angle is $l/r=2$ radians.",
            misc_codes=(
                "hm_radian_deg_mix_formula",
                "hm_trig_omega_bound_err",
                "hm_trig_double_angle_err",
            ),
        )
    alpha = rng.choice([2, 3, 4])
    r = rng.choice([3, 4, 5])
    area = Fraction(alpha * r * r, 2)
    return kc_spec(
        stem_zh=f"已知扇形的圆心角为 ${alpha}\\text{{ rad}}$，半径为 ${r}$，则该扇形的面积为：",
        stem_en=f"A sector has central angle ${alpha}\\text{{ rad}}$ and radius ${r}$. Find its area:",
        correct_zh=f"${fmt_frac(area)}$",
        correct_en=f"${fmt_frac(area)}$",
        distractors_zh=[f"${alpha * r}$", f"${alpha * r * r}$", f"${fmt_frac(area)}\\pi$"],
        distractors_en=[f"${alpha * r}$", f"${alpha * r * r}$", f"${fmt_frac(area)}\\pi$"],
        explanation_zh=f"弧度制扇形面积公式 $S = \\frac{{1}}{{2}}\\alpha R^2 = \\frac{{1}}{{2}}\\times {alpha}\\times {r}^2 = {fmt_frac(area)}$（无需再乘 $\\pi$）。",
        explanation_en=f"In radians, $S = \\frac{{1}}{{2}}\\alpha R^2 = \\frac{{1}}{{2}}({alpha})({r}^2) = {fmt_frac(area)}$.",
        misc_codes=(
            "hm_radian_deg_mix_formula",
            "hm_trig_omega_bound_err",
            "hm_trig_double_angle_err",
        ),
    )


def _hm_m4_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4))
        return _math_choices(
            stem_zh=rf"角 $\alpha$ 的终边经过点 $(-{3*n},-{4*n})$，求 $\sin\alpha+\cos\alpha$。",
            stem_en=rf"The terminal ray of $\alpha$ passes through $(-{3*n},-{4*n})$. Evaluate $\sin\alpha+\cos\alpha$.",
            choices=(r"-\frac75", r"\frac75", r"-\frac15", r"\frac15"),
            explanation_zh=rf"点到原点的距离为 ${5*n}$。第三象限内正弦、余弦都为负，故和为 $-\frac45-\frac35=-\frac75$。",
            explanation_en=rf"The radius is ${5*n}$. Both coordinates are negative, so the sum is $-\frac45-\frac35=-\frac75$.",
            misc_codes=("hm_trig_quadrant_sign", "hm_trig_induction_sign", "hm_trig_aux_angle_err"),
        )
    a, b, c = rng.choice([(3, 4, 5), (5, 12, 13)])
    return kc_spec(
        stem_zh=f"已知 $\\alpha$ 为第二象限角，且 $\\sin\\alpha = \\frac{{{a}}}{{{c}}}$，则 $\\cos\\alpha$ 与 $\\tan\\alpha$ 分别是：",
        stem_en=f"$\\alpha$ is in Quadrant II with $\\sin\\alpha = \\frac{{{a}}}{{{c}}}$. Find $\\cos\\alpha$ and $\\tan\\alpha$:",
        correct_zh=f"$-\\frac{{{b}}}{{{c}}}$ 与 $-\\frac{{{a}}}{{{b}}}$",
        correct_en=f"$-\\frac{{{b}}}{{{c}}}$ and $-\\frac{{{a}}}{{{b}}}$",
        distractors_zh=[
            f"$\\frac{{{b}}}{{{c}}}$ 与 $\\frac{{{a}}}{{{b}}}$",
            f"$-\\frac{{{b}}}{{{c}}}$ 与 $\\frac{{{a}}}{{{b}}}$",
            f"$\\frac{{{b}}}{{{c}}}$ 与 $-\\frac{{{a}}}{{{b}}}$",
        ],
        distractors_en=[
            f"$\\frac{{{b}}}{{{c}}}$ and $\\frac{{{a}}}{{{b}}}$",
            f"$-\\frac{{{b}}}{{{c}}}$ and $\\frac{{{a}}}{{{b}}}$",
            f"$\\frac{{{b}}}{{{c}}}$ and $-\\frac{{{a}}}{{{b}}}$",
        ],
        explanation_zh=f"第二象限 $\\cos\\alpha < 0$，由 $\\sin^2\\alpha+\\cos^2\\alpha=1$ 得 $\\cos\\alpha=-\\frac{{{b}}}{{{c}}}$，$\\tan\\alpha = \\frac{{\\sin\\alpha}}{{\\cos\\alpha}} = -\\frac{{{a}}}{{{b}}}$。",
        explanation_en=f"In QII $\\cos\\alpha < 0$, so $\\cos\\alpha = -{b}/{c}$ and $\\tan\\alpha = -{a}/{b}$.",
        misc_codes=("hm_trig_quadrant_sign", "hm_trig_induction_sign", "hm_trig_phase_shift_dir"),
    )


def _hm_m4_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"已知 $\tan\alpha={n}$，求 $\sin 2\alpha$。",
            stem_en=rf"If $\tan\alpha={n}$, evaluate $\sin 2\alpha$.",
            choices=(
                rf"{fmt_frac(Fraction(2*n,n*n+1))}",
                rf"{fmt_frac(Fraction(n,n*n+1))}",
                rf"{fmt_frac(Fraction(1-n*n,n*n+1))}",
                rf"{2*n}",
            ),
            explanation_zh=rf"由 $\sin 2\alpha=2\sin\alpha\cos\alpha$，先除以 $\sin^2\alpha+\cos^2\alpha=1$，再将分子分母同除以 $\cos^2\alpha$ 得 $\frac{{2\tan\alpha}}{{1+\tan^2\alpha}}={fmt_frac(Fraction(2*n,n*n+1))}$。",
            explanation_en=rf"Divide $2\sin\alpha\cos\alpha/(\sin^2\alpha+\cos^2\alpha)$ through by $\cos^2\alpha$ to get $\frac{{2\tan\alpha}}{{1+\tan^2\alpha}}={fmt_frac(Fraction(2*n,n*n+1))}$.",
            misc_codes=(
                "hm_trig_double_angle_err",
                "hm_trig_induction_sign",
                "hm_tan_asymp_domain_miss",
            ),
        )
    num, den = rng.choice([(1, 3), (1, 4), (2, 5)])
    ans = Fraction(1) - 2 * Fraction(num, den) ** 2
    return kc_spec(
        stem_zh=f"已知 $\\sin\\alpha = \\frac{{{num}}}{{{den}}}$，则二倍角 $\\cos 2\\alpha$ 的值为：",
        stem_en=f"Given $\\sin\\alpha = \\frac{{{num}}}{{{den}}}$, compute $\\cos 2\\alpha$:",
        correct_zh=f"${fmt_frac(ans)}$",
        correct_en=f"${fmt_frac(ans)}$",
        distractors_zh=[
            f"${fmt_frac(2 * Fraction(num, den))}$",
            f"${fmt_frac(1 - Fraction(num, den) ** 2)}$",
            f"${fmt_frac(2 * Fraction(num, den) ** 2 - 1)}$",
        ],
        distractors_en=[
            f"${fmt_frac(2 * Fraction(num, den))}$",
            f"${fmt_frac(1 - Fraction(num, den) ** 2)}$",
            f"${fmt_frac(2 * Fraction(num, den) ** 2 - 1)}$",
        ],
        explanation_zh=f"由二倍角公式 $\\cos 2\\alpha = 1 - 2\\sin^2\\alpha = 1 - 2\\times \\frac{{{num * num}}}{{{den * den}}} = {fmt_frac(ans)}$。",
        explanation_en=f"$\\cos 2\\alpha = 1 - 2\\sin^2\\alpha = {fmt_frac(ans)}$.",
        misc_codes=("hm_trig_double_angle_err", "hm_trig_induction_sign", "hm_trig_quadrant_sign"),
    )


def _hm_m4_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4))
        return _math_choices(
            stem_zh=rf"将曲线 $y=\cos({n}x)$ 向右平移 $\dfrac{{\pi}}{{{2*n}}}$ 个单位，求新曲线在 $x=\pi/{2*n}$ 处的纵坐标。",
            stem_en=rf"Shift the graph of $y=\cos({n}x)$ right by $\dfrac{{\pi}}{{{2*n}}}$. Find its new ordinate at $x=\pi/{2*n}$.",
            choices=(r"1", r"0", r"-1", rf"\cos\frac{{\pi}}{{{2*n}}}"),
            explanation_zh=rf"将 $x$ 换成 $x-\pi/{2*n}$，新函数为 $y=\cos({n}x-\pi/2)$，所以 $y(\pi/{2*n})=1$。",
            explanation_en=rf"Replace $x$ by $x-\pi/{2*n}$. At $x=\pi/{2*n}$ the result is $\cos 0=1$.",
            misc_codes=(
                "hm_trig_phase_shift_dir",
                "hm_trig_induction_sign",
                "hm_trig_omega_bound_err",
            ),
        )
    w = rng.choice([2, 3])
    shift_den = rng.choice([6, 12])
    phi_num = w
    phi = Fraction(w, shift_den)
    phi_str = (
        f"\\frac{{\\pi}}{{{phi.denominator}}}"
        if phi.numerator == 1
        else f"\\frac{{{phi.numerator}\\pi}}{{{phi.denominator}}}"
    )
    wrong_no_w = f"\\frac{{\\pi}}{{{shift_den}}}"
    return kc_spec(
        stem_zh=f"将函数 $y = \\sin({w}x)$ 的图像向左平移 $\\frac{{\\pi}}{{{shift_den}}}$ 个单位，所得图像对应的函数解析式为：",
        stem_en=f"Shift $y = \\sin({w}x)$ left by $\\frac{{\\pi}}{{{shift_den}}}$. Resulting function:",
        correct_zh=f"$y = \\sin\\left({w}x + {phi_str}\\right)$",
        correct_en=f"$y = \\sin\\left({w}x + {phi_str}\\right)$",
        distractors_zh=[
            f"$y = \\sin\\left({w}x + {wrong_no_w}\\right)$",
            f"$y = \\sin\\left({w}x - {phi_str}\\right)$",
            f"$y = \\sin\\left({w}x - {wrong_no_w}\\right)$",
        ],
        distractors_en=[
            f"$y = \\sin\\left({w}x + {wrong_no_w}\\right)$",
            f"$y = \\sin\\left({w}x - {phi_str}\\right)$",
            f"$y = \\sin\\left({w}x - {wrong_no_w}\\right)$",
        ],
        explanation_zh=f"相位平移只针对 $x$ 本身替换：$x \\mapsto x + \\frac{{\\pi}}{{{shift_den}}}$，展开即 ${w}\\left(x+\\frac{{\\pi}}{{{shift_den}}}\\right) = {w}x + {phi_str}$。",
        explanation_en=f"Replace $x$ with $x + \\frac{{\\pi}}{{{shift_den}}}$ inside $\\sin({w}x)$ to get $\\sin({w}x + {phi_str})$.",
        misc_codes=(
            "hm_trig_phase_shift_dir",
            "hm_func_shift_reflect_err",
            "hm_trig_quadrant_sign",
        ),
    )


def _hm_m4_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"求 $y={3*n}\sin x-{4*n}\cos x+2$ 在实数范围内的最小值。",
            stem_en=rf"Find the minimum of $y={3*n}\sin x-{4*n}\cos x+2$ over the reals.",
            choices=(rf"{2-5*n}", rf"{2+5*n}", rf"{-5*n}", rf"{2-7*n}"),
            explanation_zh=rf"正弦与余弦的线性组合可写成振幅为 $\sqrt{{{3*n}^2+{4*n}^2}}={5*n}$ 的正弦函数，故最小值为 $2-{5*n}={2-5*n}$。",
            explanation_en=rf"The sinusoidal part has amplitude $\sqrt{{{3*n}^2+{4*n}^2}}={5*n}$. Its minimum is $-{5*n}$, giving the overall minimum ${2-5*n}$.",
            misc_codes=(
                "hm_trig_quadrant_sign",
                "hm_func_shift_reflect_err",
                "hm_trig_aux_angle_err",
            ),
        )
    a, b, r = rng.choice([(3, 4, 5), (1, 1, 0), (5, 12, 13)])
    if r == 0:
        max_s = "\\sqrt{2}"
        w1, w2, w3 = ("2", "1", "2\\sqrt{2}")
    else:
        max_s = str(r)
        w1, w2, w3 = (str(a + b), str(b), str(abs(b - a)))
    return kc_spec(
        stem_zh=f"函数 $f(x) = {a}\\sin x + {b}\\cos x$ 的最大值为：",
        stem_en=f"Find the maximum value of $f(x) = {a}\\sin x + {b}\\cos x$:",
        correct_zh=f"${max_s}$",
        correct_en=f"${max_s}$",
        distractors_zh=[f"${w1}$", f"${w2}$", f"${w3}$"],
        distractors_en=[f"${w1}$", f"${w2}$", f"${w3}$"],
        explanation_zh=f"由辅助角公式 $a\\sin x + b\\cos x = \\sqrt{{a^2+b^2}}\\sin(x+\\varphi)$，最大值为 $\\sqrt{{{a}^2+{b}^2}} = {max_s}$。",
        explanation_en=f"By harmonic addition, max value is $\\sqrt{{{a}^2+{b}^2}} = {max_s}$.",
        misc_codes=("hm_trig_aux_angle_err", "hm_trig_double_angle_err", "hm_trig_quadrant_sign"),
    )


def _hm_m5_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((3, 4, 5, 6, 7, 8))
        return _math_choices(
            stem_zh=rf"已知 $A(1,2)$，$B(3,5)$，$C({1+2*n},t)$。三点共线时，$t$ 等于多少？",
            stem_en=rf"Points $A(1,2)$, $B(3,5)$ and $C({1+2*n},t)$ are collinear. Find $t$.",
            choices=(rf"{2+3*n}", rf"{3*n}", rf"{2-3*n}", rf"{2+2*n}"),
            explanation_zh=rf"由 $\overrightarrow{{AB}}=(2,3)$，$\overrightarrow{{AC}}=({2*n},t-2)$ 的横坐标知倍数为 ${n}$，所以 $t-2={3*n}$，$t={2+3*n}$。",
            explanation_en=rf"The first coordinates give $\overrightarrow{{AC}}={n}\overrightarrow{{AB}}$. Thus $t-2={3*n}$ and $t={2+3*n}$.",
            misc_codes=(
                "hm_vec_collinear_coord_err",
                "hm_vector_angle_origin",
                "hm_space_coord_axis_nonorthog",
            ),
        )
    x1 = rng.choice([2, 4])
    y1 = rng.choice([3, 5])
    k = rng.choice([2, -2, 3])
    y2 = k * y1
    x2 = k * x1
    return kc_spec(
        stem_zh=f"已知平面向量 $\\vec{{a}} = ({x1}, {y1})$，$\\vec{{b}} = (m, {y2})$，若 $\\vec{{a}} \\parallel \\vec{{b}}$，则实数 $m$ 的值为：",
        stem_en=f"Given $\\vec{{a}} = ({x1}, {y1})$ and $\\vec{{b}} = (m, {y2})$ with $\\vec{{a}} \\parallel \\vec{{b}}$, find $m$:",
        correct_zh=f"${x2}$",
        correct_en=f"${x2}$",
        distractors_zh=[f"${-x2}$", f"${fmt_frac(Fraction(-y1 * y2, x1))}$", f"${x2 + 1}$"],
        distractors_en=[f"${-x2}$", f"${fmt_frac(Fraction(-y1 * y2, x1))}$", f"${x2 + 1}$"],
        explanation_zh=f"两向量共线满足 $x_1 y_2 - x_2 y_1 = 0$，即 ${x1}\\times ({y2}) - {y1}m = 0 \\implies m = {x2}$。",
        explanation_en=f"Collinearity requires ${x1}({y2}) - {y1}m = 0 \\implies m = {x2}$.",
        misc_codes=(
            "hm_vec_collinear_coord_err",
            "hm_vector_angle_origin",
            "hm_law_sine_ambiguous",
        ),
    )


def _hm_m5_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"已知 $\vec u=(2,-{n})$，$\vec v=(x,4)$。当 $\vec u\perp\vec v$ 时，求 $x$。",
            stem_en=rf"Let $\vec u=(2,-{n})$ and $\vec v=(x,4)$. Find $x$ if $\vec u\perp\vec v$.",
            choices=(rf"{2*n}", rf"{-2*n}", rf"{4*n}", rf"{n}"),
            explanation_zh=rf"两个向量均非零，垂直等价于数量积为零。由 $2x-{4*n}=0$ 得 $x={2*n}$。",
            explanation_en=rf"For these nonzero vectors perpendicularity is equivalent to a zero dot product. Hence $2x-{4*n}=0$ and $x={2*n}$.",
            misc_codes=(
                "hm_vector_angle_origin",
                "hm_vec_dot_cancel_law",
                "hm_vec_collinear_coord_err",
            ),
        )
    s = rng.choice([2, 4, 6])
    ans = -(s * s) // 2
    return kc_spec(
        stem_zh=f"在边长为 ${s}$ 的正三角形 $ABC$ 中，数量积 $\\overrightarrow{{AB}} \\cdot \\overrightarrow{{BC}}$ 的值为：",
        stem_en=f"In an equilateral triangle $ABC$ of side ${s}$, compute $\\overrightarrow{{AB}} \\cdot \\overrightarrow{{BC}}$:",
        correct_zh=f"${ans}$",
        correct_en=f"${ans}$",
        distractors_zh=[f"${-ans}$", f"${s * s}$", "$0$"],
        distractors_en=[f"${-ans}$", f"${s * s}$", "$0$"],
        explanation_zh=f"$\\overrightarrow{{AB}}$ 与 $\\overrightarrow{{BC}}$ 共起点时夹角为 $180^\\circ - 60^\\circ = 120^\\circ$，故 $\\overrightarrow{{AB}}\\cdot\\overrightarrow{{BC}} = {s}\\times {s}\\cos 120^\\circ = {ans}$。",
        explanation_en=f"Placing $\\overrightarrow{{AB}}$ and $\\overrightarrow{{BC}}$ tail-to-tail gives angle $120^\\circ$, so dot product is ${s}^2\\cos 120^\\circ = {ans}$.",
        misc_codes=(
            "hm_vector_angle_origin",
            "hm_vec_collinear_coord_err",
            "hm_law_sine_ambiguous",
        ),
    )


def _hm_m5_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((3, 4, 5))
        return _math_choices(
            stem_zh=rf"在 $\triangle ABC$ 中，$A=30^\circ$，对边 $a={n}$，$b={n+1}$。满足条件的角 $B$ 有多少个可能值？",
            stem_en=rf"In $\triangle ABC$, $A=30^\circ$, $a={n}$ and $b={n+1}$ with sides opposite the corresponding angles. How many values of $B$ are possible?",
            choices=(r"2", r"1", r"0", r"3"),
            explanation_zh=rf"正弦定理给出 $\sin B=\frac{{{n+1}}}{{{2*n}}}$，介于 $1/2$ 与 $1$ 之间。锐角解在 $(30^\circ,90^\circ)$ 内，其补角小于 $150^\circ$，两解均使 $A+B<180^\circ$。",
            explanation_en=rf"The sine rule gives $\sin B={n+1}/{2*n}$ in $(1/2,1)$. The acute solution exceeds $30^\circ$ and its supplement is below $150^\circ$. Both leave a positive third angle.",
            misc_codes=(
                "hm_law_sine_ambiguous",
                "hm_tri_acute_cond_incomplete",
                "hm_trig_quadrant_sign",
            ),
        )
    a = rng.choice([4, 5, 7, 9])
    return kc_spec(
        stem_zh=f"在 $\\triangle ABC$ 中，已知边 $a = {a}$ 所对内角 $A = 30^\\circ$，则 $\\triangle ABC$ 的外接圆半径 $R$ 为：",
        stem_en=f"In $\\triangle ABC$, side $a = {a}$ is opposite $\\angle A = 30^\\circ$. Circumradius $R$:",
        correct_zh=f"${a}$",
        correct_en=f"${a}$",
        distractors_zh=[f"${2 * a}$", f"${fmt_frac(Fraction(a, 2))}$", f"${a}\\sqrt{{3}}$"],
        distractors_en=[f"${2 * a}$", f"${fmt_frac(Fraction(a, 2))}$", f"${a}\\sqrt{{3}}$"],
        explanation_zh=f"由正弦定理 $\\frac{{a}}{{\\sin A}} = 2R$，得 $2R = \\frac{{{a}}}{{1/2}} = {2 * a} \\implies R = {a}$。",
        explanation_en=f"By the Law of Sines, $2R = a/\\sin 30^\\circ = {2 * a}$, so $R = {a}$.",
        misc_codes=("hm_law_sine_ambiguous", "hm_trig_quadrant_sign", "hm_law_cos_sign_or_2ab_err"),
    )


def _hm_m5_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6))
        return _math_choices(
            stem_zh=rf"在 $\triangle ABC$ 中，$b={n}$，$c={2*n}$，夹角 $A=120^\circ$。求边长 $a$ 的平方。",
            stem_en=rf"In $\triangle ABC$, $b={n}$ and $c={2*n}$ enclose $A=120^\circ$. Find $a^2$.",
            choices=(rf"{7*n*n}", rf"{3*n*n}", rf"{5*n*n}", rf"{9*n*n}"),
            explanation_zh=rf"由余弦定理，$a^2=b^2+c^2-2bc\cos A={5*n*n}+{2*n*n}={7*n*n}$，其中 $\cos120^\circ=-1/2$。",
            explanation_en=rf"Since $\cos120^\circ=-1/2$, the cosine rule gives $a^2=b^2+c^2-2bc\cos A={7*n*n}$.",
            misc_codes=(
                "hm_trig_quadrant_sign",
                "hm_vector_angle_origin",
                "hm_law_cos_sign_or_2ab_err",
            ),
        )
    scale = rng.choice([1, 2, 3])
    a, b, c = (3 * scale, 5 * scale, 7 * scale)
    return kc_spec(
        stem_zh=f"在 $\\triangle ABC$ 中，三边长分别为 $a={a}, b={b}, c={c}$，则最大角 $C$ 的度数为：",
        stem_en=f"A triangle has sides $a={a}, b={b}, c={c}$. Find the largest angle $C$:",
        correct_zh="$120^\\circ$",
        correct_en="$120^\\circ$",
        distractors_zh=["$60^\\circ$", "$150^\\circ$", "$135^\\circ$"],
        distractors_en=["$60^\\circ$", "$150^\\circ$", "$135^\\circ$"],
        explanation_zh=f"由余弦定理 $\\cos C = \\frac{{{a}^2+{b}^2-{c}^2}}{{2\\cdot {a}\\cdot {b}}} = -\\frac{{1}}{{2}}$，故 $C = 120^\\circ$。",
        explanation_en=f"Law of Cosines gives $\\cos C = \\frac{{{a}^2+{b}^2-{c}^2}}{{2({a})({b})}} = -1/2$, so $C = 120^\\circ$.",
        misc_codes=(
            "hm_law_cos_sign_or_2ab_err",
            "hm_trig_quadrant_sign",
            "hm_tri_acute_cond_incomplete",
        ),
    )


def _hm_m6_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6))
        return _math_choices(
            stem_zh=rf"数列的前 $k$ 项和为 $S_k=2k^2-{n}$（$k\ge1$）。求 $a_1+a_4$。",
            stem_en=rf"A sequence has partial sums $S_k=2k^2-{n}$ for $k\ge1$. Find $a_1+a_4$.",
            choices=(rf"{16-n}", r"16", rf"{34-2*n}", rf"{14-n}"),
            explanation_zh=rf"首项为 $S_1={2-n}$。由 $a_4=S_4-S_3=14$ 得 $a_1+a_4={16-n}$。",
            explanation_en=rf"Use $a_1=S_1={2-n}$ and $a_4=S_4-S_3=14$. Their sum is ${16-n}$.",
            misc_codes=(
                "hm_seq_n1_not_checked",
                "hm_arith_sum_quad_const_miss",
                "hm_arith_geom_index_err",
            ),
        )
    c = rng.choice([1, 2, 3])
    a1 = 1 + c
    a3 = 2 * 3 - 1
    return kc_spec(
        stem_zh=f"已知数列 $\\{{a_n\\}}$ 的前 $n$ 项和 $S_n = n^2 + {c}$，则 $a_1$ 与 $a_3$ 的值分别是：",
        stem_en=f"A sequence has partial sums $S_n = n^2 + {c}$. Find $a_1$ and $a_3$:",
        correct_zh=f"$a_1 = {a1},\\; a_3 = {a3}$",
        correct_en=f"$a_1 = {a1},\\; a_3 = {a3}$",
        distractors_zh=[
            f"$a_1 = 1,\\; a_3 = {a3}$",
            f"$a_1 = {a1},\\; a_3 = {a3 + c}$",
            f"$a_1 = {1 + c},\\; a_3 = {9 + c}$",
        ],
        distractors_en=[
            f"$a_1 = 1,\\; a_3 = {a3}$",
            f"$a_1 = {a1},\\; a_3 = {a3 + c}$",
            f"$a_1 = {1 + c},\\; a_3 = {9 + c}$",
        ],
        explanation_zh=f"$n=1$ 时必须用 $a_1 = S_1 = {a1}$；$n\\ge 2$ 时 $a_n = S_n - S_{{n-1}} = 2n-1$，故 $a_3 = {a3}$。",
        explanation_en=f"At $n=1$, $a_1 = S_1 = {a1}$; for $n\\ge 2$, $a_n = S_n - S_{{n-1}} = 2n-1$, so $a_3 = {a3}$.",
        misc_codes=("hm_seq_n1_not_checked", "hm_arith_geom_index_err", "hm_geom_sum_q1_omitted"),
    )


def _hm_m6_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"等差数列满足 $a_3=1$，$a_7={4*n+1}$。求 $a_{{10}}$。",
            stem_en=rf"An arithmetic sequence has $a_3=1$ and $a_7={4*n+1}$. Find $a_{{10}}$.",
            choices=(rf"{7*n+1}", rf"{6*n+1}", rf"{8*n+1}", rf"{7*n}"),
            explanation_zh=rf"从第 $3$ 项到第 $7$ 项相隔 $4$ 个公差，由 $4d={4*n}$ 得 $d={n}$，故 $a_{{10}}=a_7+3d={7*n+1}$。",
            explanation_en=rf"There are four steps from $a_3$ to $a_7$, so $d={n}$. Thus $a_{{10}}=a_7+3d={7*n+1}$.",
            misc_codes=(
                "hm_arith_geom_index_err",
                "hm_seq_n1_not_checked",
                "hm_seq_recur_const_shift_err",
            ),
        )
    a4 = rng.choice([6, 8, 10])
    s7 = 7 * a4
    return kc_spec(
        stem_zh=f"在等差数列 $\\{{a_n\\}}$ 中，已知 $a_2 + a_6 = {2 * a4}$，则该数列前 $7$ 项和 $S_7$ 为：",
        stem_en=f"In an arithmetic sequence with $a_2 + a_6 = {2 * a4}$, find $S_7$:",
        correct_zh=f"${s7}$",
        correct_en=f"${s7}$",
        distractors_zh=[f"${s7 * 2}$", f"${a4 * 6}$", f"${a4 * 8}$"],
        distractors_en=[f"${s7 * 2}$", f"${a4 * 6}$", f"${a4 * 8}$"],
        explanation_zh=f"由等差中项性质 $2a_4 = a_2 + a_6 = {2 * a4} \\implies a_4 = {a4}$，故 $S_7 = \\frac{{7(a_1+a_7)}}{{2}} = 7a_4 = {s7}$。",
        explanation_en=f"$2a_4 = a_2 + a_6 \\implies a_4 = {a4}$, hence $S_7 = 7a_4 = {s7}$.",
        misc_codes=("hm_arith_geom_index_err", "hm_seq_n1_not_checked", "hm_geom_sum_q1_omitted"),
    )


def _hm_m6_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6))
        return _math_choices(
            stem_zh=rf"等比数列满足 $a_1={n}$，$q=-2$。求前 $4$ 项和。",
            stem_en=rf"A geometric sequence starts at ${n}$ with ratio $-2$. Find the sum of the first four terms.",
            choices=(rf"{-5*n}", rf"{5*n}", rf"{15*n}", rf"{-8*n}"),
            explanation_zh=rf"公比为负，相邻两项异号。故 $S_4={n}(1-2+4-8)={-5*n}$。",
            explanation_en=rf"Successive terms alternate in sign, so $S_4={n}(1-2+4-8)={-5*n}$.",
            misc_codes=(
                "hm_geom_mean_single_sign",
                "hm_geom_sum_q1_omitted",
                "hm_arith_geom_index_err",
            ),
        )
    a1 = rng.choice([2, 3, 5])
    n = rng.choice([4, 5, 6])
    return kc_spec(
        stem_zh=f"等比数列首项 $a_1 = {a1}$，当公比 $q = 1$ 时，前 ${n}$ 项和 $S_{{{n}}}$ 等于：",
        stem_en=f"A geometric sequence has $a_1 = {a1}$ and ratio $q = 1$. Find sum $S_{{{n}}}$:",
        correct_zh=f"${a1 * n}$",
        correct_en=f"${a1 * n}$",
        distractors_zh=["$0$", f"${a1}$", f"${a1 * (n - 1)}$"],
        distractors_en=["$0$", f"${a1}$", f"${a1 * (n - 1)}$"],
        explanation_zh=f"$q=1$ 时等比数列为常数列，不可直接套 $\\frac{{a_1(1-q^n)}}{{1-q}}$，应按 $S_n = n a_1 = {a1 * n}$ 计算。",
        explanation_en=f"At $q=1$ every term equals $a_1$, so $S_{{{n}}} = {n}\\cdot {a1} = {a1 * n}$.",
        misc_codes=("hm_geom_sum_q1_omitted", "hm_arith_geom_index_err", "hm_seq_n1_not_checked"),
    )


def _hm_m6_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((4, 5, 6, 7, 8))
        return _math_choices(
            stem_zh=rf"计算 $\displaystyle\sum_{{k=2}}^{{{n}}}\frac{{2}}{{k(k+1)}}$。",
            stem_en=rf"Compute $\displaystyle\sum_{{k=2}}^{{{n}}}\frac{{2}}{{k(k+1)}}$.",
            choices=(
                rf"{fmt_frac(Fraction(n-1,n+1))}",
                rf"{fmt_frac(Fraction(n,n+1))}",
                rf"{fmt_frac(Fraction(n-1,2*(n+1)))}",
                rf"{fmt_frac(Fraction(n-2,n))}",
            ),
            explanation_zh=rf"由 $\frac2{{k(k+1)}}=\frac2k-\frac2{{k+1}}$，相消后只剩 $\frac22-\frac2{{{n+1}}}={fmt_frac(Fraction(n-1,n+1))}$。",
            explanation_en=rf"Split the summand as $2/k-2/(k+1)$. The endpoints give $1-2/{n+1}={fmt_frac(Fraction(n-1,n+1))}$.",
            misc_codes=(
                "hm_seq_n1_not_checked",
                "hm_seq_telescoping_rem",
                "hm_arith_geom_index_err",
            ),
        )
    n = rng.choice([9, 15, 24])
    ans = Fraction(n, n + 1)
    return kc_spec(
        stem_zh=f"利用裂项相消法计算数列前 ${n}$ 项和 $\\sum_{{k=1}}^{{{n}}} \\frac{{1}}{{k(k+1)}}$ 的结果是：",
        stem_en=f"Use telescoping sums to evaluate $\\sum_{{k=1}}^{{{n}}} \\frac{{1}}{{k(k+1)}}$:",
        correct_zh=f"${fmt_frac(ans)}$",
        correct_en=f"${fmt_frac(ans)}$",
        distractors_zh=[
            f"${fmt_frac(Fraction(1, n + 1))}$",
            f"${fmt_frac(Fraction(n + 1, n))}$",
            f"${fmt_frac(Fraction(n - 1, n))}$",
        ],
        distractors_en=[
            f"${fmt_frac(Fraction(1, n + 1))}$",
            f"${fmt_frac(Fraction(n + 1, n))}$",
            f"${fmt_frac(Fraction(n - 1, n))}$",
        ],
        explanation_zh=f"因为 $\\frac{{1}}{{k(k+1)}} = \\frac{{1}}{{k}} - \\frac{{1}}{{k+1}}$，前后相消后得 $1 - \\frac{{1}}{{{n + 1}}} = {fmt_frac(ans)}$。",
        explanation_en=f"Since $\\frac{{1}}{{k(k+1)}} = \\frac{{1}}{{k}} - \\frac{{1}}{{k+1}}$, telescoping leaves $1 - \\frac{{1}}{{{n + 1}}} = {fmt_frac(ans)}$.",
        misc_codes=("hm_seq_telescoping_rem", "hm_geom_sum_q1_omitted", "hm_seq_n1_not_checked"),
    )


def _hm_m7_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    variant = "frustum" if unseen else rng.choice(["sphere", "cone", "cuboid_sphere"])
    if variant == "sphere":
        r = rng.choice([3, 6])
        surf = 4 * r * r
        vol = Fraction(4 * r**3, 3)
        return kc_spec(
            stem_zh=f"已知一个实心球的半径 $R = {r}$，则该球的表面积 $S$ 与体积 $V$ 分别为：",
            stem_en=f"A solid sphere has radius $R = {r}$. Find its surface area $S$ and volume $V$:",
            correct_zh=f"$S = {surf}\\pi,\\; V = {fmt_frac(vol)}\\pi$",
            correct_en=f"$S = {surf}\\pi,\\; V = {fmt_frac(vol)}\\pi$",
            distractors_zh=[
                f"$S = {r * r}\\pi,\\; V = {fmt_frac(vol)}\\pi$",
                f"$S = {surf}\\pi,\\; V = {4 * r ** 3}\\pi$",
                f"$S = {2 * r * r}\\pi,\\; V = {fmt_frac(Fraction(2 * r ** 3, 3))}\\pi$",
            ],
            distractors_en=[
                f"$S = {r * r}\\pi,\\; V = {fmt_frac(vol)}\\pi$",
                f"$S = {surf}\\pi,\\; V = {4 * r ** 3}\\pi$",
                f"$S = {2 * r * r}\\pi,\\; V = {fmt_frac(Fraction(2 * r ** 3, 3))}\\pi$",
            ],
            explanation_zh=f"球表面积 $S = 4\\pi R^2 = 4\\pi\\cdot {r}^2 = {surf}\\pi$，球体积 $V = \\frac{{4}}{{3}}\\pi R^3 = {fmt_frac(vol)}\\pi$。",
            explanation_en=f"Sphere surface area $4\\pi R^2 = {surf}\\pi$ and volume $\\frac{{4}}{{3}}\\pi R^3 = {fmt_frac(vol)}\\pi$.",
            misc_codes=(
                "hm_solid_cone_frustum_slant",
                "hm_circum_sphere_center_err",
                "hm_solid_geom_perp_miss",
            ),
        )
    if variant == "cone":
        scale = rng.choice([1, 2])
        r, h, slant = (3 * scale, 4 * scale, 5 * scale)
        lat = r * slant
        vol = r * r * h // 3
        return kc_spec(
            stem_zh=f"圆锥的底面半径 $r = {r}$，高 $h = {h}$，则该圆锥的侧面积与体积分别是：",
            stem_en=f"A right circular cone has base radius $r = {r}$ and height $h = {h}$. Find lateral area and volume:",
            correct_zh=f"侧面积 ${lat}\\pi$，体积 ${vol}\\pi$",
            correct_en=f"Lateral area ${lat}\\pi$, volume ${vol}\\pi$",
            distractors_zh=[
                f"侧面积 ${r * h}\\pi$，体积 ${vol}\\pi$",
                f"侧面积 ${lat}\\pi$，体积 ${3 * vol}\\pi$",
                f"侧面积 ${2 * lat}\\pi$，体积 ${vol}\\pi$",
            ],
            distractors_en=[
                f"Lateral area ${r * h}\\pi$, volume ${vol}\\pi$",
                f"Lateral area ${lat}\\pi$, volume ${3 * vol}\\pi$",
                f"Lateral area ${2 * lat}\\pi$, volume ${vol}\\pi$",
            ],
            explanation_zh=f"母线 $l = \\sqrt{{r^2+h^2}} = {slant}$，侧面积 $S_{{\\text{{侧}}}} = \\pi r l = {lat}\\pi$，体积 $V = \\frac{{1}}{{3}}\\pi r^2 h = {vol}\\pi$。",
            explanation_en=f"Slant height $l=\\sqrt{{r^2+h^2}}={slant}$, lateral area $\\pi r l = {lat}\\pi$, volume $\\frac{{1}}{{3}}\\pi r^2 h = {vol}\\pi$.",
            misc_codes=(
                "hm_solid_cone_frustum_slant",
                "hm_circum_sphere_center_err",
                "hm_solid_geom_perp_miss",
            ),
        )
    if variant == "frustum":
        k = rng.choice([1, 2, 3, 4, 5])
        s1, s2, h = (k * k, 4 * k * k, 6)
        geom = int(math.isqrt(s1 * s2))
        vol = h * (s1 + s2 + geom) // 3
        return kc_spec(
            stem_zh=f"一个棱台的上底面面积 $S_1 = {s1}$，下底面面积 $S_2 = {s2}$，高 $h = {h}$，则该棱台的体积为：",
            stem_en=f"A frustum has top area $S_1 = {s1}$, bottom area $S_2 = {s2}$, and height $h = {h}$. Find its volume:",
            correct_zh=f"${vol}$",
            correct_en=f"${vol}$",
            distractors_zh=[
                f"${h * (s1 + s2) // 2}$",
                f"${h * (s1 + s2) // 3}$",
                f"${h * (s1 + s2 + geom)}$",
            ],
            distractors_en=[
                f"${h * (s1 + s2) // 2}$",
                f"${h * (s1 + s2) // 3}$",
                f"${h * (s1 + s2 + geom)}$",
            ],
            explanation_zh=f"棱台体积公式 $V = \\frac{{1}}{{3}}h(S_1 + S_2 + \\sqrt{{S_1 S_2}}) = \\frac{{1}}{{3}}\\times {h}({s1}+{s2}+{geom}) = {vol}$。",
            explanation_en=f"Frustum volume $V = \\frac{{1}}{{3}}h(S_1 + S_2 + \\sqrt{{S_1 S_2}}) = {vol}$.",
            misc_codes=(
                "hm_solid_cone_frustum_slant",
                "hm_circum_sphere_center_err",
                "hm_solid_geom_perp_miss",
            ),
        )
    a, b, c, diag = rng.choice([(2, 3, 6, 7), (1, 2, 2, 3), (3, 4, 12, 13)])
    return kc_spec(
        stem_zh=f"长方体的长、宽、高分别为 ${a}, {b}, {c}$，其八个顶点都在同一个球面上，则该外接球的表面积为：",
        stem_en=f"A rectangular box has edges ${a}, {b}, {c}$. Find the surface area of its circumscribed sphere:",
        correct_zh=f"${diag * diag}\\pi$",
        correct_en=f"${diag * diag}\\pi$",
        distractors_zh=[
            f"${4 * diag * diag}\\pi$",
            f"${fmt_frac(Fraction(diag * diag, 4))}\\pi$",
            f"${2 * (a * b + b * c + a * c)}\\pi$",
        ],
        distractors_en=[
            f"${4 * diag * diag}\\pi$",
            f"${fmt_frac(Fraction(diag * diag, 4))}\\pi$",
            f"${2 * (a * b + b * c + a * c)}\\pi$",
        ],
        explanation_zh=f"长方体外接球直径等于体对角线 $2R = \\sqrt{{{a}^2+{b}^2+{c}^2}} = {diag}$，故球表面积 $S = 4\\pi R^2 = \\pi(2R)^2 = {diag * diag}\\pi$。",
        explanation_en=f"Sphere diameter equals space diagonal $2R = \\sqrt{{{a}^2+{b}^2+{c}^2}} = {diag}$, so surface area is $4\\pi R^2 = {diag * diag}\\pi$.",
        misc_codes=(
            "hm_solid_cone_frustum_slant",
            "hm_circum_sphere_center_err",
            "hm_solid_geom_perp_miss",
        ),
    )


def _hm_m7_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="在正方体 $ABCD-A_1B_1C_1D_1$ 中，直线 $AD_1$ 与 $BC_1$ 的位置关系，以及 $AD_1$ 与 $DC_1$ 所成角的大小分别是：",
            stem_en="In cube $ABCD-A_1B_1C_1D_1$, find the relationship between $AD_1, BC_1$ and the angle between skew lines $AD_1$ and $DC_1$:",
            correct_zh="平行，$60^\\circ$",
            correct_en="Parallel, $60^\\circ$",
            distractors_zh=["异面，$90^\\circ$", "平行，$45^\\circ$", "相交，$60^\\circ$"],
            distractors_en=[
                "Skew, $90^\\circ$",
                "Parallel, $45^\\circ$",
                "Intersecting, $60^\\circ$",
            ],
            explanation_zh="$AD_1 \\parallel BC_1$（面对角线同向平行）；把 $DC_1$ 平移为 $AB_1$，在等边 $\\triangle AB_1D_1$ 中 $\\angle B_1AD_1 = 60^\\circ$。",
            explanation_en="$AD_1 \\parallel BC_1$; shifting $DC_1$ to $AB_1$ forms equilateral $\\triangle AB_1D_1$, giving angle $60^\\circ$.",
            misc_codes=(
                "hm_skew_line_def_non_coplanar",
                "hm_solid_geom_perp_miss",
                "converse_confusion",
            ),
        )
    return kc_spec(
        stem_zh="空间中直线与平面的位置关系中，能唯一确定一个平面的条件是：",
        stem_en="Which condition uniquely determines a plane in 3D space?",
        correct_zh="两条平行直线或三个不共线的点",
        correct_en="Two parallel lines, or three non-collinear points",
        distractors_zh=[
            "空间中任意三个不同的点",
            "一条直线与该直线上的一个点",
            "空间中互相垂直的两条异面直线",
        ],
        distractors_en=[
            "Any three distinct points in space",
            "A line and one point lying on that line",
            "Two perpendicular skew lines in space",
        ],
        explanation_zh="公理推论：不共线三点、一条直线与线外一点、两条相交直线或两条平行直线可唯一确定一个平面。",
        explanation_en="Three non-collinear points or two parallel/intersecting lines uniquely determine a plane.",
        misc_codes=(
            "hm_skew_line_def_non_coplanar",
            "hm_solid_geom_perp_miss",
            "converse_confusion",
        ),
    )


def _hm_m7_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="若直线 $l \\parallel$ 平面 $\\alpha$，且平面 $\\beta$ 经过直线 $l$ 并与 $\\alpha$ 交于直线 $m$，则直线 $l$ 与 $m$ 的位置关系是：",
            stem_en="If line $l \\parallel$ plane $\\alpha$ and plane $\\beta$ contains $l$ with $\\beta \\cap \\alpha = m$, how are $l$ and $m$ related?",
            correct_zh="$l \\parallel m$",
            correct_en="$l \\parallel m$",
            distractors_zh=[
                "$l$ 与 $m$ 异面但不相交",
                "$l$ 与 $m$ 垂直相交",
                "$l$ 与 $m$ 可能平行也可能相交",
            ],
            distractors_en=[
                "$l$ and $m$ are skew",
                "$l$ and $m$ intersect orthogonally",
                "$l$ and $m$ may be parallel or intersecting",
            ],
            explanation_zh="线面平行性质定理：一条直线与平面平行，则过该直线的任一平面与此平面的交线与该直线平行。",
            explanation_en="By the line-plane parallelism property, $l \\subset \\beta, l \\parallel \\alpha, \\alpha \\cap \\beta = m \\implies l \\parallel m$.",
            misc_codes=(
                "hm_solid_geom_perp_miss",
                "hm_vec_collinear_coord_err",
                "domain_boundary_omitted",
            ),
        )
    return kc_spec(
        stem_zh="判定两个平面 $\\alpha \\parallel \\beta$ 成立的充分条件是：",
        stem_en="Which condition guarantees two planes $\\alpha$ and $\\beta$ are parallel?",
        correct_zh="平面 $\\alpha$ 内有两条相交直线均平行于平面 $\\beta$",
        correct_en="Two intersecting lines in $\\alpha$ are both parallel to $\\beta$",
        distractors_zh=[
            "平面 $\\alpha$ 内有无数条直线均平行于平面 $\\beta$",
            "平面 $\\alpha$ 内有一条直线平行于平面 $\\beta$",
            "平面 $\\alpha$ 与 $\\beta$ 同时垂直于同一平面 $\\gamma$",
        ],
        distractors_en=[
            "Infinitely many parallel lines in $\\alpha$ are parallel to $\\beta$",
            "One line in $\\alpha$ is parallel to $\\beta$",
            "Both $\\alpha$ and $\\beta$ are perpendicular to plane $\\gamma$",
        ],
        explanation_zh="面面平行判定定理要求两条「相交」直线；若无数条直线互相平行，两平面仍可能相交。",
        explanation_en="The plane-plane parallelism theorem requires two intersecting lines in $\\alpha$ parallel to $\\beta$.",
        misc_codes=(
            "hm_solid_geom_perp_miss",
            "hm_vec_collinear_coord_err",
            "domain_boundary_omitted",
        ),
    )


def _hm_m7_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="已知 $PA \\perp$ 平面 $ABC$，且在平面 $ABC$ 内过点 $A$ 作 $AD \\perp BC$ 垂足为 $D$，连接 $PD$，则下列关系中一定成立的是：",
            stem_en="Given $PA \\perp$ plane $ABC$ and $AD \\perp BC$ in plane $ABC$, where $D$ lies on $BC$, which conclusion necessarily follows?",
            correct_zh="$PD \\perp BC$",
            correct_en="$PD \\perp BC$",
            distractors_zh=[
                "$PD \\perp AB$ 且 $PD \\parallel BC$",
                "$PB \\perp AC$ 且 $PC \\perp AB$",
                "$BC \\perp$ 平面 $PAB$",
            ],
            distractors_en=[
                "$PD \\perp AB$ and $PD \\parallel BC$",
                "$PB \\perp AC$ and $PC \\perp AB$",
                "$BC \\perp$ plane $PAB$",
            ],
            explanation_zh="因 $PA \\perp$ 面 $ABC$ 得 $PA \\perp BC$，又 $AD \\perp BC$ 且 $PA \\cap AD = A$，故 $BC \\perp$ 面 $PAD$，从而 $BC \\perp PD$。",
            explanation_en="Since $PA \\perp BC$ and $AD \\perp BC$, $BC \\perp$ plane $PAD$, hence $PD \\perp BC$.",
            misc_codes=(
                "hm_solid_geom_perp_miss",
                "hm_vector_angle_origin",
                "domain_boundary_omitted",
            ),
        )
    return kc_spec(
        stem_zh="设 $m, n$ 为两条不同直线，$\\alpha, \\beta$ 为两个不同平面，下列关于空间垂直的命题正确的是：",
        stem_en="Let $m, n$ be distinct lines and $\\alpha, \\beta$ distinct planes. Which perpendicularity statement is true?",
        correct_zh="若 $m \\perp \\alpha$ 且 $m \\subset \\beta$，则 $\\alpha \\perp \\beta$",
        correct_en="If $m \\perp \\alpha$ and $m \\subset \\beta$, then $\\alpha \\perp \\beta$",
        distractors_zh=[
            "若 $m \\perp n$ 且 $n \\subset \\alpha$，则 $m \\perp \\alpha$",
            "若 $\\alpha \\perp \\gamma$ 且 $\\beta \\perp \\gamma$，则 $\\alpha \\parallel \\beta$",
            "若 $m \\perp \\alpha$ 且 $n \\perp m$，则 $n \\subset \\alpha$",
        ],
        distractors_en=[
            "If $m \\perp n$ and $n \\subset \\alpha$, then $m \\perp \\alpha$",
            "If $\\alpha \\perp \\gamma$ and $\\beta \\perp \\gamma$, then $\\alpha \\parallel \\beta$",
            "If $m \\perp \\alpha$ and $n \\perp m$, then $n \\subset \\alpha$",
        ],
        explanation_zh="面面垂直判定定理：一个平面过另一个平面的垂线，则这两个平面互相垂直。一条垂线不足以判定线面垂直；两个竖直墙面可能相交；直线也可能在给定平面外与它平行。",
        explanation_en="A plane containing a line perpendicular to another plane is perpendicular to that plane.",
        misc_codes=("hm_solid_geom_perp_miss", "hm_vector_angle_origin", "domain_boundary_omitted"),
    )


def _hm_m7_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6))
        return _math_choices(
            stem_zh=rf"平面 $\alpha$ 的一个法向量为 $(1,-2,{n})$。直线 $l$ 的方向向量为 $(t,1,1)$，且 $l$ 上一点不在 $\alpha$ 内。若 $l\parallel\alpha$，求 $t$。",
            stem_en=rf"A plane has normal $(1,-2,{n})$ and a line with direction $(t,1,1)$ contains a point outside the plane. Find $t$ if the line is parallel to the plane.",
            choices=(rf"{2-n}", rf"{2+n}", rf"{-n-2}", rf"{n}"),
            explanation_zh=rf"方向向量与法向量垂直，故 $t-2+{n}=0$，解得 $t={2-n}$。题设的面外点排除了直线在平面内的情形。",
            explanation_en=rf"Orthogonality to the normal gives $t-2+{n}=0$, so $t={2-n}$. The outside point rules out containment.",
            misc_codes=(
                "hm_normal_vec_zero_or_sign",
                "hm_vec_collinear_coord_err",
                "hm_line_plane_sin_cos_swap",
            ),
        )
    a = rng.choice([1, 2, 3])
    b = rng.choice([1, 2, 4])
    return kc_spec(
        stem_zh=f"在空间直角坐标系中，平面 $\\alpha$ 内两个不共线向量为 $\\vec{{u}} = (1, 0, {a})$ 和 $\\vec{{v}} = (0, 1, {b})$，则平面 $\\alpha$ 的一个法向量 $\\vec{{n}}$ 可以是：",
        stem_en=f"In 3D coordinates, plane $\\alpha$ contains $\\vec{{u}} = (1, 0, {a})$ and $\\vec{{v}} = (0, 1, {b})$. A normal vector $\\vec{{n}}$ is:",
        correct_zh=f"$({a}, {b}, -1)$",
        correct_en=f"$({a}, {b}, -1)$",
        distractors_zh=[f"$({a}, {b}, 1)$", f"$(1, 1, {a + b})$", f"$({-a}, {b}, 1)$"],
        distractors_en=[f"$({a}, {b}, 1)$", f"$(1, 1, {a + b})$", f"$({-a}, {b}, 1)$"],
        explanation_zh=f"设 $\\vec{{n}}=(x,y,z)$，由 $\\vec{{n}}\\cdot\\vec{{u}} = x + {a}z = 0$ 与 $\\vec{{n}}\\cdot\\vec{{v}} = y + {b}z = 0$，取 $z=-1$ 得 $\\vec{{n}} = ({a},{b},-1)$。",
        explanation_en=f"Solving $x+{a}z=0$ and $y+{b}z=0$ with $z=-1$ gives $\\vec{{n}}=({a},{b},-1)$.",
        misc_codes=(
            "hm_normal_vec_zero_or_sign",
            "hm_vec_collinear_coord_err",
            "hm_solid_geom_perp_miss",
        ),
    )


def _hm_m7_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    choice = "dihedral" if unseen else rng.choice(["line_plane_angle", "point_to_plane"])
    if choice == "line_plane_angle":
        k = rng.choice([1, 2])
        return kc_spec(
            stem_zh=f"已知直线 $l$ 的方向向量 $\\vec{{d}} = ({k}, {k}, 0)$，平面 $\\alpha$ 的法向量 $\\vec{{n}} = ({k}, 0, {k})$，则直线 $l$ 与平面 $\\alpha$ 所成的角 $\\theta$ 为：",
            stem_en=f"Line $l$ has direction $\\vec{{d}} = ({k}, {k}, 0)$ and plane $\\alpha$ has normal $\\vec{{n}} = ({k}, 0, {k})$. Line-plane angle $\\theta$:",
            correct_zh="$30^\\circ$",
            correct_en="$30^\\circ$",
            distractors_zh=["$60^\\circ$", "$45^\\circ$", "$150^\\circ$"],
            distractors_en=["$60^\\circ$", "$45^\\circ$", "$150^\\circ$"],
            explanation_zh=f"线面角满足 $\\sin\\theta = |\\cos\\langle\\vec{{d}},\\vec{{n}}\\rangle| = \\frac{{|\\vec{{d}}\\cdot\\vec{{n}}|}}{{|\\vec{{d}}||\\vec{{n}}|}} = \\frac{{{k}^2}}{{\\sqrt{{{2*k*k}}}\\cdot \\sqrt{{{2*k*k}}}}} = \\frac{{1}}{{2}}$，因 $\\theta\\in[0^\\circ,90^\\circ]$ 故 $\\theta = 30^\\circ$。",
            explanation_en="$\\sin\\theta = \\frac{|\\vec{d}\\cdot\\vec{n}|}{|\\vec{d}||\\vec{n}|} = \\frac{1}{2}$, so $\\theta = 30^\\circ$ (not $\\cos\\theta=1/2$).",
            misc_codes=(
                "hm_line_plane_sin_cos_swap",
                "hm_point_plane_dist_norm_drop",
                "hm_dihedral_acute_obtuse_blind",
            ),
        )
    if choice == "dihedral":
        k = rng.choice([1, 2, 3, 4, 5])
        return kc_spec(
            stem_zh=f"两平面的法向量分别为 $\\vec{{n}}_1 = ({k}, {k}, 0)$ 与 $\\vec{{n}}_2 = (0, {k}, {k})$，则这两个平面所成锐二面角的大小为：",
            stem_en=f"Two planes have normals $\\vec{{n}}_1 = ({k}, {k}, 0)$ and $\\vec{{n}}_2 = (0, {k}, {k})$. Find the acute dihedral angle:",
            correct_zh="$60^\\circ$",
            correct_en="$60^\\circ$",
            distractors_zh=["$30^\\circ$", "$45^\\circ$", "$120^\\circ$"],
            distractors_en=["$30^\\circ$", "$45^\\circ$", "$120^\\circ$"],
            explanation_zh=f"锐二面角 $\\varphi$ 满足 $\\cos\\varphi = \\frac{{|\\vec{{n}}_1\\cdot\\vec{{n}}_2|}}{{|\\vec{{n}}_1||\\vec{{n}}_2|}} = \\frac{{{k}^2}}{{\\sqrt{{{2*k*k}}}\\cdot \\sqrt{{{2*k*k}}}}} = \\frac{{1}}{{2}}$，故 $\\varphi = 60^\\circ$。",
            explanation_en="Acute dihedral angle satisfies $\\cos\\varphi = \\frac{|\\vec{n}_1\\cdot\\vec{n}_2|}{|\\vec{n}_1||\\vec{n}_2|} = \\frac{1}{2} \\implies \\varphi = 60^\\circ$.",
            misc_codes=(
                "hm_line_plane_sin_cos_swap",
                "hm_point_plane_dist_norm_drop",
                "hm_dihedral_acute_obtuse_blind",
            ),
        )
    k = rng.choice([1, 2, 3])
    return kc_spec(
        stem_zh=f"平面 $\\alpha$ 过原点 $O(0,0,0)$ 且法向量为 $\\vec{{n}}=(1, 2, 2)$，则点 $P({k}, {2 * k}, {2 * k})$ 到平面 $\\alpha$ 的距离为：",
        stem_en=f"Plane $\\alpha$ passes through $(0,0,0)$ with normal $\\vec{{n}}=(1,2,2)$. Distance from $P({k}, {2 * k}, {2 * k})$ to $\\alpha$:",
        correct_zh=f"${3 * k}$",
        correct_en=f"${3 * k}$",
        distractors_zh=[f"${9 * k}$", f"${k}$", f"${fmt_frac(Fraction(3 * k, 2))}$"],
        distractors_en=[f"${9 * k}$", f"${k}$", f"${fmt_frac(Fraction(3 * k, 2))}$"],
        explanation_zh=f"点到平面距离公式 $d = \\frac{{|\\overrightarrow{{OP}}\\cdot\\vec{{n}}|}}{{|\\vec{{n}}|}} = \\frac{{|{k}+{4 * k}+{4 * k}|}}{{\\sqrt{{1+4+4}}}} = \\frac{{{9 * k}}}{{3}} = {3 * k}$。",
        explanation_en=f"Distance $d = \\frac{{|\\overrightarrow{{OP}}\\cdot\\vec{{n}}|}}{{|\\vec{{n}}|}} = \\frac{{{9 * k}}}{{3}} = {3 * k}$.",
        misc_codes=(
            "hm_line_plane_sin_cos_swap",
            "hm_point_plane_dist_norm_drop",
            "hm_dihedral_acute_obtuse_blind",
        ),
    )


def _hm_m8_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6))
        return _math_choices(
            stem_zh=rf"过 $P({n},-1)$ 且垂直于直线 $x={n+1}$ 的直线方程是什么？",
            stem_en=rf"Which line passes through $P({n},-1)$ and is perpendicular to $x={n+1}$?",
            choices=(r"y=-1", rf"x={n}", rf"y={n}", rf"y=x-{n+1}"),
            explanation_zh=r"已知直线竖直，垂线水平，所有点的纵坐标都等于 $-1$，故所求直线为 $y=-1$。",
            explanation_en=r"The given line is vertical. Its perpendicular through $P$ is horizontal, with equation $y=-1$.",
            misc_codes=(
                "hm_line_slope_undef",
                "hm_line_intercept_zero_miss",
                "hm_inclination_slope_mono_break",
            ),
        )
    x0 = rng.choice([2, 3, 4])
    y0 = rng.choice([1, 5])
    return kc_spec(
        stem_zh=f"过点 $P({x0}, {y0})$ 且倾斜角为 $90^\\circ$ 的直线方程为：",
        stem_en=f"Equation of the line through $P({x0}, {y0})$ with inclination $90^\\circ$:",
        correct_zh=f"$x = {x0}$",
        correct_en=f"$x = {x0}$",
        distractors_zh=[f"$y = {y0}$", f"$y - {y0} = x - {x0}$", f"$x + y = {x0 + y0}$"],
        distractors_en=[f"$y = {y0}$", f"$y - {y0} = x - {x0}$", f"$x + y = {x0 + y0}$"],
        explanation_zh=f"倾斜角为 $90^\\circ$ 的直线垂直于 $x$ 轴、斜率不存在，无法写成点斜式，其方程为 $x = {x0}$。",
        explanation_en=f"A $90^\\circ$ line is vertical with undefined slope, giving $x = {x0}$.",
        misc_codes=("hm_line_slope_undef", "hm_vec_collinear_coord_err", "hm_conic_focus_ecc_err"),
    )


def _hm_m8_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6))
        return _math_choices(
            stem_zh=rf"直线 $3x+4y=c$ 与圆 $x^2+y^2={n*n}$ 相切，且 $c>0$。求 $c$。",
            stem_en=rf"The line $3x+4y=c$ is tangent to $x^2+y^2={n*n}$ and $c>0$. Find $c$.",
            choices=(rf"{5*n}", rf"{-5*n}", rf"{n}", rf"{25*n}"),
            explanation_zh=rf"圆心到切线的距离等于半径 ${n}$，故 $\lvert c\rvert/5={n}$。由 $c>0$ 取 $c={5*n}$。",
            explanation_en=rf"The distance from the center to the tangent is $\lvert c\rvert/5={n}$. Since $c>0$, take $c={5*n}$.",
            misc_codes=(
                "domain_boundary_omitted",
                "hm_circle_tangent_ext_one_line",
                "hm_parallel_lines_dist_coef",
            ),
        )
    scale = rng.choice([1, 2])
    r = 5 * scale
    d = 3 * scale
    chord = 8 * scale
    c_val = 5 * d
    return kc_spec(
        stem_zh=f"圆 $x^2 + y^2 = {r * r}$ 被直线 $3x + 4y - {c_val} = 0$ 所截得的弦长为：",
        stem_en=f"Find the chord length cut from $x^2 + y^2 = {r * r}$ by $3x + 4y - {c_val} = 0$:",
        correct_zh=f"${chord}$",
        correct_en=f"${chord}$",
        distractors_zh=[f"${chord // 2}$", f"${d}$", f"${2 * r}$"],
        distractors_en=[f"${chord // 2}$", f"${d}$", f"${2 * r}$"],
        explanation_zh=f"圆心 $(0,0)$ 到直线距离 $d = \\frac{{|{c_val}|}}{{\\sqrt{{3^2+4^2}}}} = {d}$，弦长 $= 2\\sqrt{{{r}^2 - {d}^2}} = {chord}$。",
        explanation_en=f"Distance from origin is $d = {c_val}/5 = {d}$, so chord length $= 2\\sqrt{{{r}^2 - {d}^2}} = {chord}$.",
        misc_codes=(
            "hm_chord_len_sqrt_1k2_miss",
            "hm_parallel_lines_dist_coef",
            "hm_circle_general_cond_miss",
        ),
    )


def _hm_m8_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((1, 2, 3, 4, 5))
        return _math_choices(
            stem_zh=rf"椭圆 $\dfrac{{x^2}}{{{9*n*n}}}+\dfrac{{y^2}}{{{25*n*n}}}=1$ 的两焦点为 $F_1,F_2$。点 $P$ 在椭圆上，且与两个焦点共线，求 $\lvert y_P\rvert$。",
            stem_en=rf"Let $F_1,F_2$ be the foci of $\dfrac{{x^2}}{{{9*n*n}}}+\dfrac{{y^2}}{{{25*n*n}}}=1$. A point $P$ on the ellipse is collinear with the foci. Find $\lvert y_P\rvert$.",
            choices=(rf"{5*n}", rf"{4*n}", rf"{3*n}", r"0"),
            explanation_zh=rf"较大的分母在 $y^2$ 下，焦点在 $y$ 轴上。三点共线时 $x_P=0$，代入得 $y_P^2={25*n*n}$，故 $\lvert y_P\rvert={5*n}$。",
            explanation_en=rf"The major axis is vertical. Collinearity forces $x_P=0$, so $y_P^2={25*n*n}$ and $\lvert y_P\rvert={5*n}$.",
            misc_codes=(
                "hm_conic_focus_ecc_err",
                "hm_hyperb_asymp_axis_swap",
                "hm_ellipse_hyperb_def_boundary",
            ),
        )
    a, b, c = rng.choice([(5, 4, 3), (5, 3, 4), (10, 6, 8)])
    e = Fraction(c, a)
    return kc_spec(
        stem_zh=f"椭圆 $\\frac{{x^2}}{{{a * a}}} + \\frac{{y^2}}{{{b * b}}} = 1$ 的左、右焦点分别是 $F_1,F_2$，点 $P$ 是椭圆上不在 $x$ 轴上的一点。求椭圆的离心率 $e$ 与焦点三角形 $\\triangle PF_1F_2$ 的周长。",
        stem_en=f"For ellipse $\\frac{{x^2}}{{{a * a}}} + \\frac{{y^2}}{{{b * b}}} = 1$ with foci $F_1,F_2$, let $P$ lie on the ellipse off the $x$-axis. Find eccentricity $e$ and focal triangle $\\triangle PF_1F_2$ perimeter:",
        correct_zh=f"$e = {fmt_frac(e)}$，周长 ${2 * a + 2 * c}$",
        correct_en=f"$e = {fmt_frac(e)}$, perimeter ${2 * a + 2 * c}$",
        distractors_zh=[
            f"$e = {fmt_frac(Fraction(b, a))}$，周长 ${2 * a + 2 * c}$",
            f"$e = {fmt_frac(e)}$，周长 ${2 * a}$",
            f"$e = {fmt_frac(Fraction(c, b))}$，周长 ${2 * a + 2 * c}$",
        ],
        distractors_en=[
            f"$e = {fmt_frac(Fraction(b, a))}$, perimeter ${2 * a + 2 * c}$",
            f"$e = {fmt_frac(e)}$, perimeter ${2 * a}$",
            f"$e = {fmt_frac(Fraction(c, b))}$, perimeter ${2 * a + 2 * c}$",
        ],
        explanation_zh=f"$a={a}, b={b}, c=\\sqrt{{a^2-b^2}}={c}$，故 $e=\\frac{{c}}{{a}}={fmt_frac(e)}$；周长 $|PF_1|+|PF_2|+|F_1F_2| = 2a+2c = {2 * a + 2 * c}$。",
        explanation_en=f"$c=\\sqrt{{{a}^2-{b}^2}}={c}$, $e=c/a={fmt_frac(e)}$, and perimeter $=2a+2c={2 * a + 2 * c}$.",
        misc_codes=(
            "hm_conic_focus_ecc_err",
            "hm_ellipse_hyperb_def_boundary",
            "hm_hyperb_asymp_axis_swap",
        ),
    )


def _hm_m8_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((1, 2, 3, 4, 5))
        return _math_choices(
            stem_zh=rf"双曲线 $\dfrac{{y^2}}{{{9*n*n}}}-\dfrac{{x^2}}{{{16*n*n}}}=1$ 的两焦点之间的距离是多少？",
            stem_en=rf"Find the distance between the two foci of $\dfrac{{y^2}}{{{9*n*n}}}-\dfrac{{x^2}}{{{16*n*n}}}=1$.",
            choices=(rf"{10*n}", rf"{5*n}", rf"{6*n}", rf"{8*n}"),
            explanation_zh=rf"双曲线满足 $c^2=a^2+b^2={25*n*n}$，故 $c={5*n}$。焦距为 $2c={10*n}$。",
            explanation_en=rf"For a hyperbola $c^2=a^2+b^2={25*n*n}$. The foci are $2c={10*n}$ apart.",
            misc_codes=(
                "hm_conic_focus_ecc_err",
                "hm_ellipse_hyperb_def_boundary",
                "hm_hyperb_asymp_axis_swap",
            ),
        )
    a = rng.choice([2, 3, 4])
    b = rng.choice([3, 5])
    if a == b:
        b += 1
    slope = Fraction(b, a)
    return kc_spec(
        stem_zh=f"双曲线 $\\frac{{x^2}}{{{a * a}}} - \\frac{{y^2}}{{{b * b}}} = 1$ 的渐近线方程为：",
        stem_en=f"Asymptotes of the hyperbola $\\frac{{x^2}}{{{a * a}}} - \\frac{{y^2}}{{{b * b}}} = 1$:",
        correct_zh=f"$y = \\pm {fmt_frac(slope)}x$",
        correct_en=f"$y = \\pm {fmt_frac(slope)}x$",
        distractors_zh=[
            f"$y = \\pm {fmt_frac(Fraction(a, b))}x$",
            f"$y = \\pm \\frac{{{b * b}}}{{{a * a}}}x$",
            f"$y = \\pm \\frac{{{a * a}}}{{{b * b}}}x$",
        ],
        distractors_en=[
            f"$y = \\pm {fmt_frac(Fraction(a, b))}x$",
            f"$y = \\pm \\frac{{{b * b}}}{{{a * a}}}x$",
            f"$y = \\pm \\frac{{{a * a}}}{{{b * b}}}x$",
        ],
        explanation_zh=f"令双曲线右端为 $0$：$\\frac{{x^2}}{{{a * a}}} - \\frac{{y^2}}{{{b * b}}} = 0 \\implies y = \\pm {fmt_frac(slope)}x$。",
        explanation_en=f"Setting the right-hand side to $0$ yields $y = \\pm {fmt_frac(slope)}x$.",
        misc_codes=("hm_hyperb_asymp_axis_swap", "hm_conic_focus_ecc_err", "hm_line_slope_undef"),
    )


def _hm_m8_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"抛物线 $x^2=-{4*n}y$ 的准线方程是什么？",
            stem_en=rf"Find the directrix of $x^2=-{4*n}y$.",
            choices=(rf"y={n}", rf"y=-{n}", rf"y={2*n}", rf"x={n}"),
            explanation_zh=rf"开口向下。写成 $x^2=-2py$，有 $p={2*n}$，焦点为 $(0,-{n})$，准线为 $y=p/2={n}$。",
            explanation_en=rf"The parabola opens downward. Write $x^2=-2py$ with $p={2*n}$. Its focus is $(0,-{n})$ and its directrix is $y={n}$.",
            misc_codes=(
                "hm_conic_focus_ecc_err",
                "hm_parabola_2p_half_p_err",
                "hm_hyperb_asymp_axis_swap",
            ),
        )
    p = rng.choice([2, 4, 6])
    x0 = rng.choice([3, 4, 5])
    dist = Fraction(2 * x0 + p, 2)
    return kc_spec(
        stem_zh=f"抛物线 $y^2 = {2 * p}x$ 上横坐标为 $x_0 = {x0}$ 的一点 $P$ 到其焦点 $F$ 的距离 $|PF|$ 为：",
        stem_en=f"Point $P$ on parabola $y^2 = {2 * p}x$ has $x_0 = {x0}$. Find focal distance $|PF|$:",
        correct_zh=f"${fmt_frac(dist)}$",
        correct_en=f"${fmt_frac(dist)}$",
        distractors_zh=[f"${x0 + p}$", f"${x0}$", f"${fmt_frac(Fraction(2 * x0 - p, 2))}$"],
        distractors_en=[f"${x0 + p}$", f"${x0}$", f"${fmt_frac(Fraction(2 * x0 - p, 2))}$"],
        explanation_zh=f"$2p = {2 * p} \\implies p = {p}$，准线 $x = -\\frac{{p}}{{2}}$，由焦半径公式 $|PF| = x_0 + \\frac{{p}}{{2}} = {fmt_frac(dist)}$。",
        explanation_en=f"Here $p = {p}$, so focal radius $|PF| = x_0 + p/2 = {fmt_frac(dist)}$.",
        misc_codes=(
            "hm_parabola_2p_half_p_err",
            "hm_conic_focus_ecc_err",
            "hm_hyperb_asymp_axis_swap",
        ),
    )


def _hm_m9_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"过点 $P(0,-{n*n})$ 作抛物线 $y=x^2$ 的切线，其中斜率为正的切线斜率是多少？",
            stem_en=rf"A tangent to $y=x^2$ passes through $P(0,-{n*n})$. What is the positive slope possible for this tangent?",
            choices=(rf"{2*n}", rf"{-2*n}", rf"{n}", r"0"),
            explanation_zh=rf"设切点横坐标为 $t$，切线为 $y=2tx-t^2$。代入 $P$ 得 $t^2={n*n}$。取正斜率，故 $t={n}$，斜率为 ${2*n}$。",
            explanation_en=rf"At abscissa $t$ the tangent is $y=2tx-t^2$. Substitution of $P$ gives $t^2={n*n}$. The positive slope is $2t={2*n}$.",
            misc_codes=(
                "domain_boundary_omitted",
                "hm_deriv_x_vs_fx_value_swap",
                "hm_tangent_point_vs_pass",
            ),
        )
    a = rng.choice([1, 2])
    slope = 3 - a
    return kc_spec(
        stem_zh=f"曲线 $y = x^3 - {a}x$ 在点 $(1, {1 - a})$ 处的切线方程为：",
        stem_en=f"Find the tangent line to $y = x^3 - {a}x$ at $(1, {1 - a})$:",
        correct_zh=f"$y = {slope}x - 2$",
        correct_en=f"$y = {slope}x - 2$",
        distractors_zh=[
            f"$y = {slope}x + 2$",
            f"$y = {3 - 2 * a}x - 1$",
            f"$y = {slope + 1}x - 3$",
        ],
        distractors_en=[
            f"$y = {slope}x + 2$",
            f"$y = {3 - 2 * a}x - 1$",
            f"$y = {slope + 1}x - 3$",
        ],
        explanation_zh=f"求导 $y' = 3x^2 - {a}$，在 $x=1$ 处切线斜率 $k = 3 - {a} = {slope}$，点斜式得 $y - ({1 - a}) = {slope}(x-1)$，即 $y = {slope}x - 2$。",
        explanation_en=f"$y'(1) = 3(1)^2 - {a} = {slope}$; point-slope form yields $y = {slope}x - 2$.",
        misc_codes=(
            "hm_tangent_point_vs_pass",
            "hm_deriv_elem_formula_err",
            "hm_deriv_secant_vs_tangent",
        ),
    )


def _hm_m9_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"设 $f(x)=\ln(1+{n}x)$，求 $f'(1)$。",
            stem_en=rf"If $f(x)=\ln(1+{n}x)$, find $f'(1)$.",
            choices=(
                rf"{fmt_frac(Fraction(n,n+1))}",
                rf"{fmt_frac(Fraction(1,n+1))}",
                rf"{n}",
                rf"{fmt_frac(Fraction(n+1,n))}",
            ),
            explanation_zh=rf"定义域为 $x>-1/{n}$，包含 $1$。由链式法则，$f'(x)=\frac{{{n}}}{{1+{n}x}}$，故 $f'(1)={fmt_frac(Fraction(n,n+1))}$。",
            explanation_en=rf"The domain $x>-1/{n}$ contains $1$. By the chain rule $f'(x)={n}/(1+{n}x)$, giving $f'(1)={fmt_frac(Fraction(n,n+1))}$.",
            misc_codes=(
                "hm_deriv_chain_inner_drop",
                "hm_deriv_elem_formula_err",
                "hm_deriv_prod_quot_rule_err",
            ),
        )
    k = rng.choice([2, 3, 4])
    return kc_spec(
        stem_zh=f"设函数 $f(x) = e^{{{k}x}} \\cdot x$，则其一阶导数 $f'(x)$ 等于：",
        stem_en=f"Differentiate $f(x) = x\\, e^{{{k}x}}$:",
        correct_zh=f"$({k}x + 1)e^{{{k}x}}$",
        correct_en=f"$({k}x + 1)e^{{{k}x}}$",
        distractors_zh=[f"${k}e^{{{k}x}}$", f"$(x + 1)e^{{{k}x}}$", f"$({k}x - 1)e^{{{k}x}}$"],
        distractors_en=[f"${k}e^{{{k}x}}$", f"$(x + 1)e^{{{k}x}}$", f"$({k}x - 1)e^{{{k}x}}$"],
        explanation_zh=f"由乘积与链式法则：$f'(x) = 1\\cdot e^{{{k}x}} + x\\cdot {k}e^{{{k}x}} = ({k}x + 1)e^{{{k}x}}$。",
        explanation_en=f"Product and chain rules yield $e^{{{k}x}} + {k}xe^{{{k}x}} = ({k}x+1)e^{{{k}x}}$.",
        misc_codes=(
            "hm_deriv_prod_quot_rule_err",
            "hm_deriv_chain_inner_drop",
            "hm_deriv_elem_formula_err",
        ),
    )


def _hm_m9_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4))
        return _math_choices(
            stem_zh=rf"函数 $f(x)=(x-{n})^3$ 在 $\mathbb R$ 上有多少个极值点？",
            stem_en=rf"How many local extrema does $f(x)=(x-{n})^3$ have on $\mathbb R$?",
            choices=(r"0", r"1", r"2", r"3"),
            explanation_zh=rf"唯一驻点是 $x={n}$。因 $f'(x)=3(x-{n})^2$ 在其两侧均为正，函数在这里没有极值。",
            explanation_en=rf"The only stationary point is at $x={n}$. The derivative $3(x-{n})^2$ is positive on both sides, so there is no extremum.",
            misc_codes=(
                "hm_deriv_sign_not_checked",
                "hm_deriv_param_root_order_miss",
                "hm_monotone_interval_union",
            ),
        )
    a = rng.choice([1, 2, 3])
    min_val = -2 * a**3
    return kc_spec(
        stem_zh=f"函数 $f(x) = x^3 - {3 * a * a}x$ 的极小值点与极小值分别为：",
        stem_en=f"Find the local minimum point and value of $f(x) = x^3 - {3 * a * a}x$:",
        correct_zh=f"$x = {a}$，极小值 ${min_val}$",
        correct_en=f"$x = {a}$, local min ${min_val}$",
        distractors_zh=[
            f"$x = -{a}$，极小值 ${-min_val}$",
            f"$x = {a}$，极小值 ${-min_val}$",
            "$x = 0$，极小值 $0$",
        ],
        distractors_en=[
            f"$x = -{a}$, local min ${-min_val}$",
            f"$x = {a}$, local min ${-min_val}$",
            "$x = 0$, local min $0$",
        ],
        explanation_zh=f"$f'(x) = 3(x-{a})(x+{a})$，在 $(-{a},{a})$ 内 $f'<0$，在 $({a},+\\infty)$ 内 $f'>0$，故 $x={a}$ 为极小值点，$f({a}) = {min_val}$。",
        explanation_en=f"$f'(x)=3(x-{a})(x+{a})$ changes from $-$ to $+$ at $x={a}$, giving local min $f({a})={min_val}$.",
        misc_codes=(
            "hm_deriv_sign_not_checked",
            "hm_deriv_x_vs_fx_value_swap",
            "hm_deriv_param_root_order_miss",
        ),
    )


def _hm_m9_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"求 $f(x)=x^3-3x$ 在 $[-1,{n+1}]$ 上的最大值。",
            stem_en=rf"Find the maximum of $f(x)=x^3-3x$ on $[-1,{n+1}]$.",
            choices=(rf"{(n+1)**3-3*(n+1)}", r"2", r"-2", rf"{(n+1)**3}"),
            explanation_zh=rf"由 $f'(x)=3(x^2-1)$，区间内部只有驻点 $1$。比较 $f(-1)=2$，$f(1)=-2$，$f({n+1})={(n+1)**3-3*(n+1)}$，最大值在右端点取得。",
            explanation_en=rf"The only interior stationary point is $1$ because $f'(x)=3(x^2-1)$. Compare $2,-2,{(n+1)**3-3*(n+1)}$ at $-1,1,{n+1}$ respectively. The right endpoint yields the maximum.",
            misc_codes=(
                "hm_deriv_closed_int_endpt_miss",
                "hm_deriv_sign_not_checked",
                "hm_deriv_x_vs_fx_value_swap",
            ),
        )
    c = rng.choice([3, 5, 7])
    return kc_spec(
        stem_zh=f"函数 $f(x) = x^3 - 3x + {c}$ 在闭区间 $[0, 2]$ 上的最大值与最小值分别是：",
        stem_en=f"Find the absolute maximum and minimum of $f(x) = x^3 - 3x + {c}$ on $[0, 2]$:",
        correct_zh=f"最大值 ${c + 2}$，最小值 ${c - 2}$",
        correct_en=f"max ${c + 2}$, min ${c - 2}$",
        distractors_zh=[
            f"最大值 ${c}$，最小值 ${c - 2}$",
            f"最大值 ${c + 2}$，最小值 ${c}$",
            f"最大值 ${c + 4}$，最小值 ${c - 2}$",
        ],
        distractors_en=[
            f"max ${c}$, min ${c - 2}$",
            f"max ${c + 2}$, min ${c}$",
            f"max ${c + 4}$, min ${c - 2}$",
        ],
        explanation_zh=f"驻点为 $x=1\\in[0,2]$，$f(0)={c}, f(1)={c - 2}, f(2)={c + 2}$，比较端点与极值点得最大 ${c + 2}$、最小 ${c - 2}$。",
        explanation_en=f"Comparing $f(0)={c}, f(1)={c - 2}, f(2)={c + 2}$ gives max ${c + 2}$ and min ${c - 2}$.",
        misc_codes=(
            "hm_deriv_closed_int_endpt_miss",
            "hm_deriv_sign_not_checked",
            "hm_deriv_x_vs_fx_value_swap",
        ),
    )


def _hm_m9_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6))
        return _math_choices(
            stem_zh=rf"函数 $f(x)=x^2-2ax$ 在 $[{n},+\infty)$ 上单调递增。实数 $a$ 的最大值是多少？",
            stem_en=rf"Suppose $f(x)=x^2-2ax$ is strictly increasing on $[{n},+\infty)$. What is the largest admissible $a$?",
            choices=(rf"{n}", rf"{n-1}", rf"{n+1}", rf"{2*n}"),
            explanation_zh=rf"由 $f'(x)=2(x-a)$，当 $a\le{n}$ 时函数在区间内部导数为正。若 $a>{n}$，则在 $({n},a)$ 上递减，故最大允许值为 ${n}$。",
            explanation_en=rf"The derivative $2(x-a)$ is positive in the interior if $a\le{n}$. For larger $a$ it is negative on $({n},a)$. Thus the largest admissible value is ${n}$.",
            misc_codes=(
                "hm_mono_param_eq_boundary_drop",
                "hm_deriv_sign_not_checked",
                "hm_deriv_chain_inner_drop",
            ),
        )
    b = rng.choice([2, 4])
    h = b // 2
    min_poly = -(h * h)
    req_a = h * h
    return kc_spec(
        stem_zh=f"若不等式 $x^2 - {b}x + a \\ge 0$ 对任意 $x \\in [0, {b + 1}]$ 恒成立，则实数 $a$ 的最小值为：",
        stem_en=f"If $x^2 - {b}x + a \\ge 0$ holds for all $x \\in [0, {b + 1}]$, find the minimum possible value of $a$:",
        correct_zh=f"${req_a}$",
        correct_en=f"${req_a}$",
        distractors_zh=["$0$", f"${req_a + 1}$", f"${-req_a}$"],
        distractors_en=["$0$", f"${req_a + 1}$", f"${-req_a}$"],
        explanation_zh=f"分离参数得 $a \\ge -x^2 + {b}x$，右侧在 $x={h}\\in[0,{b + 1}]$ 处取得最大值 ${req_a}$，故 $a \\ge {req_a}$。",
        explanation_en=f"$a \\ge -x^2 + {b}x$, whose maximum on $[0,{b + 1}]$ is ${req_a}$ at $x={h}$.",
        misc_codes=(
            "hm_mono_param_eq_boundary_drop",
            "hm_deriv_closed_int_endpt_miss",
            "hm_const_hold_exist_quant_swap",
        ),
    )


def _hm_m10_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((5, 6, 7, 8, 9, 10))
        return _math_choices(
            stem_zh=rf"从 ${n}$ 人中选 $2$ 人参赛，甲和乙不能同时入选。不区分两人的次序，共有多少种选法？",
            stem_en=rf"Choose an unordered team of two from ${n}$ people. Two specific people may not be on the team together. How many teams are allowed?",
            choices=(
                rf"{math.comb(n,2)-1}",
                rf"{math.comb(n,2)}",
                rf"{math.comb(n-2,2)}",
                rf"{n*(n-1)-2}",
            ),
            explanation_zh=rf"不计次序，先得 $\binom{{{n}}}{{2}}={math.comb(n,2)}$ 种，再排除甲乙这一对，余下 ${math.comb(n,2)-1}$ 种。",
            explanation_en=rf"There are $\binom{{{n}}}{{2}}={math.comb(n,2)}$ unordered teams. Exclude the forbidden pair to obtain ${math.comb(n,2)-1}$.",
            misc_codes=(
                "hm_counting_overlap_or_omit",
                "hm_set_unique_violated",
                "hm_comb_perm_order_err",
            ),
        )
    n = rng.choice([4, 5])
    ans = math.factorial(n - 1) * 2
    return kc_spec(
        stem_zh=f"将 ${n}$ 名同学排成一排照相，要求甲、乙两名同学必须相邻，共有多少种不同的排法？",
        stem_en=f"In how many ways can ${n}$ students stand in a row if Alice and Bob must sit together?",
        correct_zh=f"${ans}$ 种",
        correct_en=f"${ans}$",
        distractors_zh=[
            f"${math.factorial(n - 1)}$ 种",
            f"${math.factorial(n)}$ 种",
            f"${math.factorial(n - 2) * 2}$ 种",
        ],
        distractors_en=[
            f"${math.factorial(n - 1)}$",
            f"${math.factorial(n)}$",
            f"${math.factorial(n - 2) * 2}$",
        ],
        explanation_zh=f"用捆绑法把甲乙视作 $1$ 个整体，与其余 ${n - 2}$ 人全排列有 $A_{{{n - 1}}}^{{{n - 1}}}={math.factorial(n - 1)}$ 种，再乘甲乙内部排列 $2$，共 ${ans}$ 种。",
        explanation_en=f"Bind Alice and Bob as one unit: $({n - 1})! \\times 2! = {ans}$.",
        misc_codes=(
            "hm_comb_perm_order_err",
            "hm_counting_overlap_or_omit",
            "hm_set_unique_violated",
        ),
    )


def _hm_m10_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"求 $(1-{n}x)^5$ 展开式中 $x^3$ 的系数。",
            stem_en=rf"Find the coefficient of $x^3$ in $(1-{n}x)^5$.",
            choices=(rf"{-10*n**3}", rf"{10*n**3}", r"10", rf"{-n**3}"),
            explanation_zh=rf"从五个因式中选三个提供 $-{n}x$，系数为 $\binom53(-{n})^3={-10*n**3}$。",
            explanation_en=rf"Choose three factors to supply $-{n}x$. The coefficient is $\binom53(-{n})^3={-10*n**3}$.",
            misc_codes=(
                "hm_binom_coeff_vs_term",
                "hm_comb_perm_order_err",
                "hm_counting_overlap_or_omit",
            ),
        )
    a = rng.choice([2, 3, 4])
    const_term = 6 * a * a
    return kc_spec(
        stem_zh=f"二项式 $\\left(x + \\frac{{{a}}}{{x}}\\right)^4$ 展开式中的常数项为：",
        stem_en=f"Find the constant term in the expansion of $\\left(x + \\frac{{{a}}}{{x}}\\right)^4$:",
        correct_zh=f"${const_term}$",
        correct_en=f"${const_term}$",
        distractors_zh=[f"${4 * a}$", f"${6 * a}$", f"${a ** 4}$"],
        distractors_en=[f"${4 * a}$", f"${6 * a}$", f"${a ** 4}$"],
        explanation_zh=f"通项 $T_{{r+1}} = \\binom{{4}}{{r}} x^{{4-2r}} {a}^r$，令 $4-2r=0 \\implies r=2$，常数项为 $\\binom{{4}}{{2}}\\cdot {a}^2 = {const_term}$。",
        explanation_en=f"Setting $4-2r=0$ gives $r=2$, so constant term $= \\binom{{4}}{{2}}({a})^2 = {const_term}$.",
        misc_codes=("hm_binom_coeff_vs_term", "hm_comb_perm_order_err", "domain_boundary_omitted"),
    )


def _hm_m10_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((3, 4, 5, 6, 7, 8))
        return _math_choices(
            stem_zh=rf"独立抛掷一枚均匀硬币 ${n}$ 次，恰有一次正面朝上的概率是多少？",
            stem_en=rf"In ${n}$ independent tosses of a fair coin, what is the probability of exactly one head?",
            choices=(
                rf"{fmt_frac(Fraction(n,2**n))}",
                rf"{fmt_frac(Fraction(1,2**n))}",
                rf"{fmt_frac(Fraction(2**n-1,2**n))}",
                r"\frac12",
            ),
            explanation_zh=rf"共有 $2^{{{n}}}$ 个等可能序列，恰有一次正面时正面的位置有 ${n}$ 种选择，故概率为 ${fmt_frac(Fraction(n,2**n))}$。",
            explanation_en=rf"Among the $2^{{{n}}}$ equally likely sequences, ${n}$ have a single head. The probability is ${fmt_frac(Fraction(n,2**n))}$.",
            misc_codes=(
                "hm_comb_perm_order_err",
                "hm_prob_union_double_count",
                "hm_classical_prob_not_equiprob",
            ),
        )
    n = rng.choice([3, 4])
    denom = 2**n
    prob = Fraction(denom - 1, denom)
    return kc_spec(
        stem_zh=f"连续抛掷一枚质地均匀的硬币 ${n}$ 次，至少出现一次正面的概率为：",
        stem_en=f"A fair coin is tossed ${n}$ times. Probability of getting at least one heads:",
        correct_zh=f"${fmt_frac(prob)}$",
        correct_en=f"${fmt_frac(prob)}$",
        distractors_zh=[
            f"${fmt_frac(Fraction(1, denom))}$",
            f"${fmt_frac(Fraction(n, denom))}$",
            f"${fmt_frac(Fraction(1, 2))}$",
        ],
        distractors_en=[
            f"${fmt_frac(Fraction(1, denom))}$",
            f"${fmt_frac(Fraction(n, denom))}$",
            f"${fmt_frac(Fraction(1, 2))}$",
        ],
        explanation_zh=f"利用对立事件：全反面的概率为 $\\left(\\frac{{1}}{{2}}\\right)^{{{n}}} = \\frac{{1}}{{{denom}}}$，故至少一次正面的概率为 $1 - \\frac{{1}}{{{denom}}} = {fmt_frac(prob)}$。",
        explanation_en=f"Complement of all tails: $1 - (1/2)^{{{n}}} = {fmt_frac(prob)}$.",
        misc_codes=(
            "hm_counting_overlap_or_omit",
            "hm_comb_perm_order_err",
            "hm_classical_prob_not_equiprob",
        ),
    )


def _hm_m10_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((3, 4, 5, 6, 7, 8))
        return _math_choices(
            stem_zh=rf"独立事件 $A,B$ 的概率分别为 $1/{n}$ 和 $1/2$。只有 $A$ 发生而 $B$ 不发生的概率是多少？",
            stem_en=rf"Independent events $A,B$ have probabilities $1/{n}$ and $1/2$. What is the probability that $A$ occurs and $B$ does not?",
            choices=(
                rf"{fmt_frac(Fraction(1,2*n))}",
                rf"{fmt_frac(Fraction(1,n))}",
                r"\frac12",
                rf"{fmt_frac(Fraction(n+1,2*n))}",
            ),
            explanation_zh=rf"由独立性，$P(A\cap\overline B)=P(A)(1-P(B))=\frac1{{{n}}}\cdot\frac12={fmt_frac(Fraction(1,2*n))}$。",
            explanation_en=rf"Independence gives $P(A\cap\overline B)=P(A)(1-P(B))={fmt_frac(Fraction(1,2*n))}$.",
            misc_codes=(
                "hm_mutually_excl_vs_indep",
                "hm_cond_prob_swap_given",
                "hm_prob_union_double_count",
            ),
        )
    p1, p2 = rng.choice(
        [
            (Fraction(2, 5), Fraction(1, 2)),
            (Fraction(1, 3), Fraction(2, 5)),
            (Fraction(2, 5), Fraction(3, 4)),
            (Fraction(3, 5), Fraction(4, 5)),
        ]
    )
    ans = 1 - (1 - p1) * (1 - p2)
    return kc_spec(
        stem_zh=f"甲、乙两人独立破译同一份密码，各自成功的概率分别为 ${fmt_frac(p1)}$ 和 ${fmt_frac(p2)}$，则密码被成功破译的概率为：",
        stem_en=f"Alice and Bob independently try to decode a message with probabilities ${fmt_frac(p1)}$ and ${fmt_frac(p2)}$. Probability at least one succeeds:",
        correct_zh=f"${fmt_frac(ans)}$",
        correct_en=f"${fmt_frac(ans)}$",
        distractors_zh=[
            f"${fmt_frac(p1 * p2)}$",
            f"${fmt_frac((1 - p1) * (1 - p2))}$",
            f"${fmt_frac(p1 + p2 - p1 * p2 * 2)}$",
        ],
        distractors_en=[
            f"${fmt_frac(p1 * p2)}$",
            f"${fmt_frac((1 - p1) * (1 - p2))}$",
            f"${fmt_frac(p1 + p2 - p1 * p2 * 2)}$",
        ],
        explanation_zh=f"均未破译的概率为 $(1-{fmt_frac(p1)})(1-{fmt_frac(p2)}) = {fmt_frac((1 - p1) * (1 - p2))}$，故至少一人破译的概率为 ${fmt_frac(ans)}$。",
        explanation_en=f"Neither succeeds with prob ${fmt_frac((1 - p1) * (1 - p2))}$, so at least one succeeds with prob ${fmt_frac(ans)}$.",
        misc_codes=(
            "hm_mutually_excl_vs_indep",
            "hm_cond_prob_swap_given",
            "hm_prob_union_double_count",
        ),
    )


def _hm_m10_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((3, 4, 5, 6, 7, 8))
        return _math_choices(
            stem_zh=rf"袋中有 ${n}$ 个红球和 $2$ 个白球。每次等可能地摸出一个球，不放回连摸两次。已知第一次摸到红球，求第二次也摸到红球的概率。",
            stem_en=rf"A bag holds ${n}$ red and $2$ white balls. Two balls are drawn uniformly without replacement. Given that the first was red, what is the probability the second is red?",
            choices=(
                rf"{fmt_frac(Fraction(n-1,n+1))}",
                rf"{fmt_frac(Fraction(n,n+2))}",
                rf"{fmt_frac(Fraction(n-1,n+2))}",
                rf"{fmt_frac(Fraction(n,n+1))}",
            ),
            explanation_zh=rf"第一次摸到红球后，剩下 ${n+1}$ 个球，其中红球有 ${n-1}$ 个。因此条件概率为 ${fmt_frac(Fraction(n-1,n+1))}$。",
            explanation_en=rf"After a red draw there are ${n-1}$ red balls among ${n+1}$ remaining balls. The conditional probability is ${fmt_frac(Fraction(n-1,n+1))}$.",
            misc_codes=(
                "hm_binom_vs_hypergeom_mix",
                "hm_cond_prob_swap_given",
                "hm_classical_prob_not_equiprob",
            ),
        )
    pa, pab = rng.choice(
        [
            (Fraction(3, 5), Fraction(1, 5)),
            (Fraction(3, 4), Fraction(1, 4)),
            (Fraction(2, 3), Fraction(1, 6)),
            (Fraction(4, 5), Fraction(1, 5)),
        ]
    )
    pba = pab / pa
    return kc_spec(
        stem_zh=f"已知事件 $A, B$ 满足 $P(A) = {fmt_frac(pa)}$，$P(AB) = {fmt_frac(pab)}$，则条件概率 $P(B \\mid A)$ 等于：",
        stem_en=f"Given $P(A) = {fmt_frac(pa)}$ and $P(AB) = {fmt_frac(pab)}$, find $P(B \\mid A)$:",
        correct_zh=f"${fmt_frac(pba)}$",
        correct_en=f"${fmt_frac(pba)}$",
        distractors_zh=[f"${fmt_frac(pab * pa)}$", f"${fmt_frac(pa - pab)}$", f"${fmt_frac(pab)}$"],
        distractors_en=[f"${fmt_frac(pab * pa)}$", f"${fmt_frac(pa - pab)}$", f"${fmt_frac(pab)}$"],
        explanation_zh=f"由条件概率公式 $P(B\\mid A) = \\frac{{P(AB)}}{{P(A)}} = \\frac{{{fmt_frac(pab)}}}{{{fmt_frac(pa)}}} = {fmt_frac(pba)}$。",
        explanation_en=f"By definition, $P(B\\mid A) = P(AB)/P(A) = {fmt_frac(pba)}$.",
        misc_codes=(
            "hm_mutually_excl_vs_indep",
            "hm_prob_union_double_count",
            "hm_cond_prob_swap_given",
        ),
    )


def _hm_m2_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((3, 4, 5, 6, 7, 8))
        return _math_choices(
            stem_zh=rf"设 $g(x)=\begin{{cases}}x+{n},&x<0\\ x^2-1,&x\ge0\end{{cases}}$，求 $g(g(-1))$。",
            stem_en=rf"Given $g(x)=\begin{{cases}}x+{n},&x<0\\ x^2-1,&x\ge0\end{{cases}}$, evaluate $g(g(-1))$.",
            choices=(rf"{(n-1)**2-1}", rf"{2*n-1}", rf"{n-1}", rf"{(n-1)**2}"),
            explanation_zh=rf"先用负半轴上的解析式得到 $g(-1)={n-1}>0$，再换用另一段，$g({n-1})={n-1}^2-1={(n-1)**2-1}$。",
            explanation_en=rf"First $g(-1)={n-1}>0$. Switch to the second branch to compute $g({n-1})={n-1}^2-1={(n-1)**2-1}$.",
            misc_codes=(
                "hm_piecewise_branch_err",
                "hm_composite_inner_dom",
                "domain_boundary_omitted",
            ),
        )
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
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6, 7))
        return _math_choices(
            stem_zh=rf"以 $\vec e_1=(1,1)$ 和 $\vec e_2=(1,-1)$ 为基底。若 $({2*n+1},1)=a\vec e_1+b\vec e_2$，求有序数对 $(a,b)$。",
            stem_en=rf"In the basis $\vec e_1=(1,1)$ and $\vec e_2=(1,-1)$, write $({2*n+1},1)=a\vec e_1+b\vec e_2$. Find $(a,b)$.",
            choices=(rf"({n+1},{n})", rf"({n},{n+1})", rf"({2*n+1},1)", rf"({n+1},-{n})"),
            explanation_zh=rf"两基向量不共线，表示唯一。按坐标比较得 $a+b={2*n+1}$，$a-b=1$，解得 $a={n+1}$，$b={n}$。",
            explanation_en=rf"The basis vectors are noncollinear. Solving $a+b={2*n+1}$ and $a-b=1$ gives $a={n+1}$ and $b={n}$.",
            misc_codes=(
                "hm_vec_collinear_coord_err",
                "hm_space_coord_axis_nonorthog",
                "hm_vector_angle_origin",
            ),
        )
    c1 = rng.choice([2, 3])
    c2 = rng.choice([4, 5])
    return kc_spec(
        stem_zh=rf"已知 $\vec{{e}}_1, \vec{{e}}_2$ 是平面内两个不共线的向量，若向量 $\vec{{a}} = {c1}\vec{{e}}_1 + {c2}\vec{{e}}_2$ 与 $\vec{{b}} = (m-1)\vec{{e}}_1 + {c2}\vec{{e}}_2$ 相等，求实数 $m$ 及向量 $(3,4)$ 在标准正交基 $\vec{{i}}, \vec{{j}}$ 下的分解。",
        stem_en=rf"If $\vec{{e}}_1, \vec{{e}}_2$ are non-collinear and ${c1}\vec{{e}}_1 + {c2}\vec{{e}}_2 = (m-1)\vec{{e}}_1 + {c2}\vec{{e}}_2$, find $m$ and the orthogonal decomposition of $(3, 4)$:",
        correct_zh=rf"$m = {c1 + 1}$；$3\vec{{i}} + 4\vec{{j}}$",
        correct_en=rf"$m = {c1 + 1}$; $3\vec{{i}} + 4\vec{{j}}$",
        distractors_zh=[
            rf"$m = {c1}$；$3\vec{{i}} + 4\vec{{j}}$",
            rf"$m = {c1 + 1}$；$4\vec{{i}} + 3\vec{{j}}$",
            r"$m$ 可取任意实数；$3\vec{i} + 4\vec{j}$",
        ],
        distractors_en=[
            rf"$m = {c1}$; $3\vec{{i}} + 4\vec{{j}}$",
            rf"$m = {c1 + 1}$; $4\vec{{i}} + 3\vec{{j}}$",
            r"$m$ can be arbitrary; $3\vec{i} + 4\vec{j}$",
        ],
        misc_codes=("hm_vec_collinear_coord_err", "hm_vector_angle_origin", "converse_confusion"),
        explanation_zh=rf"由平面向量基本定理，向量在给定基底下的分解系数唯一，故 $m - 1 = {c1} \implies m = {c1 + 1}$；正交分解 $(3,4)$ 即 $3\vec{{i}} + 4\vec{{j}}$。",
        explanation_en=rf"By the Planar Vector Basis Theorem, coefficients on non-collinear vectors are unique: $m-1={c1} \implies m={c1 + 1}$. In the standard basis $(3,4)=3\vec i+4\vec j$.",
        steps_zh=(
            r"第1步（应用平面向量基本定理）：同一平面内任意向量在一组不共线基底下的分解系数唯一。",
            rf"第2步（比对基底系数）：令 $\vec{{e}}_1$ 系数相等得 $m - 1 = {c1} \implies m = {c1 + 1}$。",
            r"第3步（正交分解坐标对应）：$(3,4)$ 对应横纵正交基组合 $3\vec{i}+4\vec{j}$。",
        ),
    )


def _hm_m6_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4, 5, 6))
        return _math_choices(
            stem_zh=rf"数列满足 $a_1={n}$，$a_{{k+1}}=1-a_k$。求前 $101$ 项的和。",
            stem_en=rf"A sequence satisfies $a_1={n}$ and $a_{{k+1}}=1-a_k$. Find the sum of the first $101$ terms.",
            choices=(rf"{50+n}", r"50", rf"{51-n}", rf"{101*n}"),
            explanation_zh=rf"递推两次可得 $a_{{k+2}}=a_k$。每两项之和为 $1$，前 $100$ 项组成 $50$ 对，还需加上 $a_{{101}}={n}$。",
            explanation_en=rf"Since $a_{{k+2}}=a_k$, the first $100$ terms form $50$ pairs of sum $1$. The remaining term is $a_{{101}}={n}$.",
            misc_codes=(
                "hm_seq_n1_not_checked",
                "hm_arith_geom_index_err",
                "hm_seq_recur_const_shift_err",
            ),
        )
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
        misc_codes=(
            "hm_seq_n1_not_checked",
            "hm_arith_geom_index_err",
            "hm_seq_recur_const_shift_err",
        ),
        explanation_zh=rf"依次算出 $a_1={k},\; a_2={fmt_frac(a2)},\; a_3={fmt_frac(a3)},\; a_4={k}=a_1$，发现周期 $T=3$。因为 ${n_idx} \equiv {rem} \pmod 3$，故 $a_{{{n_idx}}} = {ans_str}$。",
        explanation_en=rf"Terms repeat with period $T=3$: $a_1={k}, a_2={fmt_frac(a2)}, a_3={fmt_frac(a3)}, a_4={k}$; ${n_idx}\bmod 3 = {rem}$ gives ${ans_str}$.",
        steps_zh=(
            rf"第1步（计算前 4 项）：$a_1={k}$，$a_2={fmt_frac(a2)}$，$a_3={fmt_frac(a3)}$，$a_4={k}$。",
            r"第2步（确定递推周期）：因 $a_4 = a_1$，数列周期为 $T = 3$。",
            rf"第3步（求余定值）：${n_idx} \bmod 3 = {rem}$，对应周期内第 {'3' if rem == 0 else str(rem)} 项为「${ans_str}$」。",
        ),
    )


def _hm_m10_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((3, 4, 5, 6, 7, 8))
        return _math_choices(
            stem_zh=rf"社团有 ${n}$ 款上衣和 $2$ 款长裤。搭配一套衣服时，只有指定的一款上衣与指定的一款长裤不能搭配。共有多少种搭配？",
            stem_en=rf"Choose one of ${n}$ shirts and one of $2$ pairs of trousers. Exactly one specific shirt–trouser combination is forbidden. How many outfits are allowed?",
            choices=(rf"{2*n-1}", rf"{2*n}", rf"{2*n-2}", rf"{2*n+1}"),
            explanation_zh=rf"按上衣、长裤分两步选，共有 ${n}\times2$ 种组合，扣去唯一禁配的一种，得 ${2*n-1}$ 种。",
            explanation_en=rf"There are ${n}\times2$ pairs before restrictions. Removing the one forbidden pair leaves ${2*n-1}$ outfits.",
            misc_codes=(
                "hm_counting_overlap_or_omit",
                "hm_comb_perm_order_err",
                "hm_prob_union_double_count",
            ),
        )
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
        misc_codes=(
            "hm_counting_overlap_or_omit",
            "hm_comb_perm_order_err",
            "hm_set_unique_violated",
        ),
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
                r"$2$ 个",
                "$1$ 个",
                r"$4$ 个",
            ],
            distractors_en=[
                r"$2$ values",
                "$1$ value",
                r"$4$ values",
            ],
            misc_codes=("hm_empty_set_omitted", "hm_ineq_endpt_eq_err", "hm_set_unique_violated"),
            explanation_zh=rf"$A=\{{-{k},{k}\}}$。当 $B=\emptyset$ 时 $m=0$ 满足 $\emptyset\subseteq A$；当 $B\neq\emptyset$ 时 $\frac{{2}}{{m}}=\pm {k}\implies m=\pm\frac{{2}}{{{k}}}$，共 $3$ 个。",
            explanation_en=rf"$B=\emptyset$ gives $m=0$, and $2/m=\pm {k}$ gives $m=\pm 2/{k}$, totaling $3$ values.",
            steps_zh=(
                "第1步（先验空集情形）：令 $m=0$ 得 $B=\\emptyset$，空集是任何集合的子集。",
                rf"第2步（非空时解方程）：当 $m\neq 0$ 时 $\frac{{2}}{{m}}\in\{{-{k},{k}\}}$，解得 $m=\pm\frac{{2}}{{{k}}}$。",
                "第3步（合并计数）：共有 $3$ 个合法实数 $m$。",
            ),
        )
    a = rng.choice([3, 4, 5])
    return kc_spec(
        stem_zh=rf"已知闭区间集合 $A = [-2, {a}]$，含参集合 $B = \{{x\in\mathbb R\mid a\le x\le2a-1\}}$，若 $B \subseteq A$，则实数 $a$ 的取值范围是：",
        stem_en=rf"Given $A = [-2, {a}]$ and $B = \{{x\in\mathbb R\mid a\le x\le2a-1\}}$, find the real range of $a$ such that $B \subseteq A$:",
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
            "第1步（讨论 $B=\\emptyset$）：由下界大于上界 $a > 2a-1$ 得 $a < 1$。",
            rf"第2步（讨论 $B\neq\emptyset$）：联立 $a \ge 1, a \ge -2, 2a-1 \le {a}$ 得 $1 \le a \le {fmt_frac(Fraction(a + 1, 2))}$。",
            rf"第3步（合并区间）：两支并集为 $(-\infty, {fmt_frac(Fraction(a + 1, 2))}]$。",
        ),
    )


def _hm_u01_t04_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r = rng.choice([2, 3, 4])
    if unseen:
        return kc_spec(
            stem_zh=rf"已知命题 $p$: $x \in (1, {r + 1})$，$q$: $x \in (0, {r + 3})$。$q$ 是 $p$ 的什么条件？",
            stem_en=rf"Given $p: x \in (1, {r + 1})$ and $q: x \in (0, {r + 3})$, by set inclusion, $q$ is a ______ condition for $p$:",
            correct_zh="必要不充分条件",
            correct_en="Necessary but not sufficient",
            distractors_zh=["充分不必要条件", "充要条件", "既不充分也不必要条件"],
            distractors_en=[
                "Sufficient but not necessary",
                "Necessary and sufficient",
                "Neither sufficient nor necessary",
            ],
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
        stem_zh=rf"对实数 $x$，设命题 $p$: $1 < x < {r + 1}$ 与命题 $q$: $0 < x < {r + 2}$。$p$ 是 $q$ 的什么条件？",
        stem_en=rf"Let $p: 1 < x < {r + 1}$ and $q: 0 < x < {r + 2}$. What condition is $p$ for $q$?",
        correct_zh="充分不必要条件",
        correct_en="Sufficient but not necessary",
        distractors_zh=["必要不充分条件", "充要条件", "既不充分也不必要条件"],
        distractors_en=[
            "Necessary but not sufficient",
            "Necessary and sufficient",
            "Neither sufficient nor necessary",
        ],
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
            misc_codes=(
                "hm_am_gm_eq_unverified",
                "hm_am_gm_sign_neg_miss",
                "domain_boundary_omitted",
            ),
            explanation_zh=rf"配凑定积：$y = (x - {a}) + \frac{{{c}}}{{x - {a}}} + {a} \ge 2\sqrt{{{c}}} + {a} = {ans}$，当且仅当 $x-{a}={r}$ 即 $x={a+r}$ 时取等，此时 $x>{a}$。",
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
        stem_zh=rf"已知正实数 $x, y > 0$ 且满足 $x + y = {s}$，则乘积 $xy$ 的最大值是多少？",
        stem_en=rf"For positive reals $x, y > 0$ with $x + y = {s}$, find the maximum of $xy$:",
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
            misc_codes=(
                "domain_boundary_omitted",
                "hm_ineq_endpt_eq_err",
                "hm_frac_ineq_cross_mul",
            ),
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
        explanation_zh=rf"联立 $x - {a} \ge 0$ 与分母 $x - {b} \neq 0$，得 $[{a}, {b}) \cup ({b}, +\infty)$（保留端点 ${a}$，排除 ${b}$）。",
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
            misc_codes=(
                "hm_monotone_interval_union",
                "hm_frac_ineq_cross_mul",
                "domain_boundary_omitted",
            ),
            explanation_zh=rf"$f(x_1)-f(x_2)=(x_1-x_2)+\frac{{{k}(x_2-x_1)}}{{x_1 x_2}}=\frac{{(x_1-x_2)(x_1 x_2-{k})}}{{x_1 x_2}}$，因 $x_1x_2>{k*k}>{k}$ 且 $x_1-x_2>0$，差为正。",
            explanation_en=rf"$f(x_1)-f(x_2)=\frac{{(x_1-x_2)(x_1 x_2-{k})}}{{x_1 x_2}}$.",
            steps_zh=(
                f"第1步（取值）：任取 $x_1 > x_2 > {k}$。",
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
            "只检验两点 $x=1$ 与 $x=2$ 的函数值大小即可证明",
            "作差通分后只看分子即可判断符号，无须考虑分母 $x_1 x_2$",
        ],
        distractors_en=[
            "Decreasing on $(-\\infty, 0) \\cup (0, +\\infty)$",
            "Checking two sample points suffices",
            "Only numerator sign matters without $x_1 x_2$",
        ],
        misc_codes=(
            "hm_monotone_interval_union",
            "hm_frac_ineq_cross_mul",
            "domain_boundary_omitted",
        ),
        explanation_zh=rf"在任一给定区间内取 $x_1<x_2$，则 $x_1x_2>0$，作差得 $f(x_1)-f(x_2)={k}(x_2-x_1)/(x_1x_2)>0$。所以函数在两个区间上分别递减。由于 $f(-1)=-{k}<f(1)={k}$，函数在两区间的并集上不具有这种单调性。",
        explanation_en="Within either interval, $x_1<x_2$ gives $x_1x_2>0$ and $f(x_1)>f(x_2)$. The property fails on their union since $f(-1)<f(1)$.",
        steps_zh=(
            "第1步（取值）：在同一区间中任取 $x_1<x_2$，有 $x_1x_2>0$。",
            rf"第2步（作差定号）：$f(x_1)-f(x_2)=\frac{{{k}(x_2-x_1)}}{{x_1 x_2}}$。",
            "第3步（分别下结论）：分别在 $(-\\infty, 0)$ 和 $(0, +\\infty)$ 上单调递减。",
        ),
    )


def _hm_u02_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    b = rng.choice([4, 6, 8])
    if unseen:
        return kc_spec(
            stem_zh=rf"已知复合函数 $f(2x - 1)$ 的定义域为 $[1, {b // 2 + 1}]$，求函数 $f$ 的定义域：",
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
            misc_codes=(
                "hm_composite_inner_dom",
                "domain_boundary_omitted",
                "hm_ineq_endpt_eq_err",
            ),
            explanation_zh=rf"内层线性式能遍取实数。由 $1 \le x \le {b // 2 + 1}$ 算出内层 $2x-1 \in [1, {b + 1}]$，这就是 $f$ 的定义域为 $[1, {b + 1}]$。",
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
        explanation_zh=rf"令内层式子的值落在 $[0, {b}]$ 内：由 $0 \le x + 1 \le {b}$ 解得 $-1 \le x \le {b - 1}$。",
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
            misc_codes=(
                "hm_log_change_base_err",
                "hm_log_sum_as_prod_err",
                "hm_log_arg_domain_drop",
            ),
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
            stem_en=rf"Find the domain and common point of $f(x) = \log_a(x - {k}) + 2$ ($a > 0, a \neq 1$):",
            correct_zh=rf"$({k}, +\infty)$，定点 $({k + 1}, 2)$",
            correct_en=rf"$({k}, +\infty)$, common point $({k + 1}, 2)$",
            distractors_zh=[
                rf"$[{k}, +\infty)$，定点 $({k + 1}, 2)$",
                rf"$({k}, +\infty)$，定点 $({k}, 2)$",
                r"$(0, +\infty)$，定点 $(1, 0)$",
            ],
            distractors_en=[
                rf"$[{k}, +\infty)$, common point $({k + 1}, 2)$",
                rf"$({k}, +\infty)$, common point $({k}, 2)$",
                r"$(0, +\infty)$, common point $(1, 0)$",
            ],
            misc_codes=(
                "hm_log_arg_domain_drop",
                "hm_exp_base_mono_swap",
                "domain_boundary_omitted",
            ),
            explanation_zh=rf"真数严格大于零：$x - {k} > 0 \implies x > {k}$；令真数等于 $1$ 即 $x - {k} = 1 \implies x = {k + 1}$，此时 $f({k + 1}) = 0 + 2 = 2$。",
            explanation_en=rf"Argument $x - {k} > 0$ gives $({k}, +\infty)$; setting $x - {k} = 1$ gives $({k + 1}, 2)$.",
            steps_zh=(
                rf"第1步（定定义域）：真数 $x - {k} > 0$（开区间）。",
                rf"第2步（令真数为 $1$）：$x = {k + 1}$ 时对数项归零。",
                rf"第3步（求定点纵坐标）：$y = 0 + 2 = 2$，定点 $({k + 1}, 2)$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"已知对数型函数 $y = \log_{{a - 1}}(x - {k})$ 有意义且恒过定点，则参数 $a$ 的完整取值范围与定点坐标分别是：",
        stem_en=rf"For $y = \log_{{a - 1}}(x - {k})$, find the range of the parameter $a$ and the common point:",
        correct_zh=rf"$a > 1$ 且 $a \neq 2$，定点 $({k + 1}, 0)$",
        correct_en=rf"$a > 1$ and $a \neq 2$, common point $({k + 1}, 0)$",
        distractors_zh=[
            rf"$a > 1$，定点 $({k + 1}, 0)$",
            rf"$a > 0$ 且 $a \neq 1$，定点 $({k}, 1)$",
            r"$a > 1$ 且 $a \neq 2$，定点 $(1, 0)$",
        ],
        distractors_en=[
            rf"$a > 1$, common point $({k + 1}, 0)$",
            rf"$a > 0$ and $a \neq 1$, common point $({k}, 1)$",
            r"$a > 1$ and $a \neq 2$, common point $(1, 0)$",
        ],
        misc_codes=("hm_log_arg_domain_drop", "hm_exp_base_mono_swap", "domain_boundary_omitted"),
        explanation_zh=rf"对数底数满足 $a - 1 > 0$ 且 $a - 1 \neq 1 \implies a > 1$ 且 $a \neq 2$；令真数 $x - {k} = 1$ 得定点 $({k + 1}, 0)$。",
        explanation_en=rf"Base $a - 1 > 0, \neq 1 \implies a > 1, a \neq 2$; common point is $({k + 1}, 0)$.",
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
            stem_zh=rf"已知 $\tan\alpha = {t}$，利用齐次整式“补 $1$”（$1=\sin^2\alpha+\cos^2\alpha$）弦化切求 $\sin^2\alpha - \cos^2\alpha$ 的值为：",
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
                "第2步（齐次弦化切）：分子分母同除以 $\\cos^2\\alpha$。",
                rf"第3步（代值）：$\frac{{{t*t}-1}}{{{t*t}+1}} = {fmt_frac(val)}$。",
            ),
        )
    a, b, c = rng.choice([(3, 4, 5), (5, 12, 13)])
    return kc_spec(
        stem_zh=rf"同角“知一求二”：已知 $\alpha$ 是第四象限角且 $\cos\alpha = \frac{{{b}}}{{{c}}}$，则 $\sin\alpha$ 与齐次分式 $\frac{{2\sin\alpha + \cos\alpha}}{{\sin\alpha - \cos\alpha}}$ 的值分别为：",
        stem_en=rf"If $\alpha$ is in QIV with $\cos\alpha = \frac{{{b}}}{{{c}}}$, find $\sin\alpha$ and $\frac{{2\sin\alpha + \cos\alpha}}{{\sin\alpha - \cos\alpha}}$:",
        correct_zh=rf"$\sin\alpha = -\frac{{{a}}}{{{c}}}$，${fmt_frac(Fraction(2*a-b,a+b))}$",
        correct_en=rf"$\sin\alpha = -\frac{{{a}}}{{{c}}}$, ${fmt_frac(Fraction(2*a-b,a+b))}$",
        distractors_zh=[
            rf"$\sin\alpha = \frac{{{a}}}{{{c}}}$，${fmt_frac(Fraction(2*a+b,a-b))}$",
            rf"$\sin\alpha = -\frac{{{a}}}{{{c}}}$，${fmt_frac(Fraction(b-2*a,a+b))}$",
            rf"$\sin\alpha = -\frac{{{a}}}{{{c}}}$，$\frac{{{2 * a + b}}}{{{a + b}}}$",
        ],
        distractors_en=[
            rf"$\sin\alpha = \frac{{{a}}}{{{c}}}$, ${fmt_frac(Fraction(2*a+b,a-b))}$",
            rf"$\sin\alpha = -\frac{{{a}}}{{{c}}}$, ${fmt_frac(Fraction(b-2*a,a+b))}$",
            rf"$\sin\alpha = -\frac{{{a}}}{{{c}}}$, $\frac{{{2 * a + b}}}{{{a + b}}}$",
        ],
        misc_codes=("hm_trig_quadrant_sign", "domain_boundary_omitted", "formula_misapplied"),
        explanation_zh=rf"第四象限 $\sin\alpha < 0$，得 $\sin\alpha = -\frac{{{a}}}{{{c}}}, \tan\alpha = -\frac{{{a}}}{{{b}}}$；齐次式分子分母同除 $\cos\alpha$ 得 $\frac{{2(-{a}/{b})+1}}{{(-{a}/{b})-1}} = {fmt_frac(Fraction(2*a-b,a+b))}$。",
        explanation_en=rf"In QIV, $\sin\alpha = -{a}/{c}$ and $\tan\alpha = -{a}/{b}$, giving $\frac{{{2*a-b}}}{{{a+b}}}$.",
        steps_zh=(
            rf"第1步（定象限符号）：第四象限 $\sin\alpha = -\frac{{{a}}}{{{c}}}$。",
            r"第2步（齐次弦化切）：$\frac{2\tan\alpha + 1}{\tan\alpha - 1}$。",
            rf"第3步（代值化简）：结果为 ${fmt_frac(Fraction(2*a-b,a+b))}$。",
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
            misc_codes=(
                "hm_trig_double_angle_err",
                "hm_trig_quadrant_sign",
                "hm_even_root_abs_drop",
            ),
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
            misc_codes=(
                "hm_trig_phase_shift_dir",
                "hm_trig_induction_sign",
                "hm_func_shift_reflect_err",
            ),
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
        stem_zh=rf"将函数 $y = \sin\left({w}x - \frac{{\pi}}{{{shift_den}}}\right)$ 的图像沿水平方向向左平移，最少平移多少个单位可得到函数 $y = \sin({w}x)$？",
        stem_en=rf"What is the smallest leftward shift by which $y = \sin\left({w}x - \frac{{\pi}}{{{shift_den}}}\right)$ can be translated to obtain $y = \sin({w}x)$?",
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
        misc_codes=(
            "hm_trig_phase_shift_dir",
            "hm_trig_induction_sign",
            "hm_func_shift_reflect_err",
        ),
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
        explanation_zh=rf"把两个向量平移到同一起点。$\overrightarrow{{AB}}$ 与 $\overrightarrow{{BC}}$ 夹角为 $180^\circ - 60^\circ = 120^\circ$，故数量积为 ${s}\times {s}\cos 120^\circ = {ans}$。",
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
                "第1步（边化角）：$\\sin B\\cos C + \\sin C\\cos B = {k}\\sin A\\cos A$。".replace(
                    "{k}", str(k)
                ),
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
            misc_codes=(
                "hm_complex_mod_vs_square",
                "hm_complex_imag_part_with_i",
                "sign_inversion",
            ),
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
            misc_codes=(
                "hm_complex_div_conj_sign",
                "hm_complex_imag_part_with_i",
                "hm_complex_mod_vs_square",
            ),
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
        misc_codes=(
            "hm_complex_div_conj_sign",
            "hm_complex_imag_part_with_i",
            "hm_complex_mod_vs_square",
        ),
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
            misc_codes=(
                "hm_solid_cone_frustum_slant",
                "hm_radian_deg_mix_formula",
                "hm_oblique_draw_area_ratio",
            ),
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
        misc_codes=(
            "hm_solid_cone_frustum_slant",
            "hm_radian_deg_mix_formula",
            "hm_oblique_draw_area_ratio",
        ),
        explanation_zh=rf"母线 $l = \sqrt{{r^2+h^2}} = {l_slant}$（勿用高 $h={h}$ 代母线），侧面积 $\pi rl = {lat}\pi$；用弧度表示圆心角 $\theta$，弧长等于底面周长 $2\pi r = \theta\cdot l$ 得圆心角 $\frac{{r}}{{l}}\times 360^\circ = {deg}^\circ$。",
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
    mean_v = float(
        Fraction(1, 5) * Fraction(mid1)
        + Fraction(3, 5) * Fraction(mid2)
        + Fraction(1, 5) * Fraction(mid3)
    )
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
            misc_codes=(
                "hm_mutually_excl_vs_indep",
                "hm_prob_union_double_count",
                "converse_confusion",
            ),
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
        misc_codes=(
            "hm_mutually_excl_vs_indep",
            "hm_prob_union_double_count",
            "converse_confusion",
        ),
        explanation_zh=rf"互斥意味着不能同时发生即 $P(AB)=0$；而 $P(A)P(B)={fmt_frac(p1*p2)} > 0$，不满足相互独立的充要条件 $P(AB)=P(A)P(B)$，故正概率两事件互斥必不独立！",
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
        # A normal to (1,a,0) and (0,b,c) is (ac,-c,b).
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
            misc_codes=(
                "hm_normal_vec_zero_or_sign",
                "hm_vec_collinear_coord_err",
                "hm_space_coord_axis_nonorthog",
            ),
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
        misc_codes=(
            "hm_normal_vec_zero_or_sign",
            "hm_vec_collinear_coord_err",
            "hm_space_coord_axis_nonorthog",
        ),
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
            misc_codes=(
                "hm_line_plane_sin_cos_swap",
                "hm_normal_vec_zero_or_sign",
                "hm_space_coord_axis_nonorthog",
            ),
            explanation_zh=rf"先算线面角正弦值 $\sin\theta = |\cos\langle\vec{{d}},\vec{{n}}\rangle| = \frac{{{k}^2}}{{\sqrt{{{2*k*k}}}\cdot\sqrt{{{2*k*k}}}}} = \frac{{1}}{{2}}$，因 $\theta\in[0,\frac{{\pi}}{{2}}]$ 故 $\cos\theta = \sqrt{{1-\sin^2\theta}} = \frac{{\sqrt{{3}}}}{{2}}$。",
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
        misc_codes=(
            "hm_line_plane_sin_cos_swap",
            "hm_normal_vec_zero_or_sign",
            "hm_space_coord_axis_nonorthog",
        ),
        explanation_zh=rf"线面角正弦值公式 $\sin\theta = \frac{{|\vec{{d}}\cdot\vec{{n}}|}}{{|\vec{{d}}||\vec{{n}}|}} = \frac{{{2 * k}}}{{\sqrt{{{k}^2+{2*k}^2+{2*k}^2}}\cdot 1}} = \frac{{{2 * k}}}{{{3 * k}}} = \frac{{2}}{{3}}$。",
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
            misc_codes=(
                "hm_line_slope_undef",
                "hm_line_intercept_zero_miss",
                "hm_inclination_slope_mono_break",
            ),
            explanation_zh=rf"点斜式只能表示斜率存在的直线；检验垂直于 $x$ 轴的直线 $x = {x0}$，原点到其距离恰好等于 ${x0}$，故漏掉 $x = {x0}$。",
            explanation_en=rf"Point-slope form omits vertical lines; checking $x = {x0}$ gives distance ${x0}$ from origin.",
            steps_zh=(
                "第1步（意识点斜式盲区）：点斜式无法表示斜率不存在的直线。",
                rf"第2步（单列竖直分支）：检验 $x = {x0}$ 到原点距离为 $|{x0}| = {x0}$。",
                rf"第3步（补全方程）：必须补上 $x = {x0}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"求过点 $P({x0}, {y0})$ 且斜率不存在的直线方程。",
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
        misc_codes=(
            "hm_line_slope_undef",
            "hm_line_intercept_zero_miss",
            "hm_inclination_slope_mono_break",
        ),
        explanation_zh=rf"倾斜角为 $90^\circ$ 的直线斜率不存在，所有点横坐标恒为 $x_0={x0}$，方程为 $x = {x0}$。",
        explanation_en=rf"A vertical line through $({x0}, {y0})$ has undefined slope and equation $x = {x0}$.",
        steps_zh=(
            "第1步（分两类讨论）：先区分斜率不存在和斜率为零这两种情况。",
            rf"第2步（写竖直直线）：过点 $({x0}, {y0})$ 且垂直于 $x$ 轴的直线为 $x = {x0}$。",
            "第3步（防混淆）：$y = y_0$ 是水平直线（斜率为 $0$）。",
        ),
    )


def _hm_u10_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r = rng.choice([3, 4, 5])
    if unseen:
        # Use Pythagorean triples for the radius, tangent length and distance to the center.
        pc, r_c, tlen = rng.choice([(5, 3, 4), (13, 5, 12), (10, 6, 8)])
        return kc_spec(
            stem_zh=rf"已知圆 $C$ 的半径为 $r = {r_c}$，圆外一点 $P$ 到圆心 $C$ 的距离 $|PC| = {pc}$，则过点 $P$ 向圆 $C$ 所作切线的条数及切线长分别为：",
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
            misc_codes=(
                "hm_circle_tangent_ext_one_line",
                "hm_line_slope_undef",
                "formula_misapplied",
            ),
            explanation_zh=rf"过圆外一点必有两条切线（若用点斜式只解出一个 $k$，另一条必为斜率不存在的竖直线）；切线长公式 $l = \sqrt{{|PC|^2 - r^2}} = \sqrt{{{pc}^2 - {r_c}^2}} = {tlen}$。",
            explanation_en=rf"From outside a circle there are $2$ tangents, each of length $\sqrt{{|PC|^2 - r^2}} = {tlen}$.",
            steps_zh=(
                "第1步（定切线条数）：圆外一点必有 $2$ 条切线。",
                rf"第2步（算切线长）：$\sqrt{{|PC|^2 - r^2}} = \sqrt{{{pc}^2 - {r_c}^2}} = {tlen}$。",
                "第3步（防漏解）：用点斜式求切线时，还应检验过该点的竖直直线是否与圆相切。",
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
    a, b, c = rng.choice(
        [(5, 3, 4), (10, 6, 8), (13, 5, 12)] if unseen else [(5, 4, 3), (5, 3, 4), (10, 6, 8)]
    )
    if unseen:
        # A right focal triangle can occur only when b <= c.
        return kc_spec(
            stem_zh=rf"椭圆 $\frac{{x^2}}{{{a * a}}} + \frac{{y^2}}{{{b * b}}} = 1$ 上一点 $P$ 与两焦点 $F_1, F_2$ 构成焦点三角形 $\triangle PF_1F_2$，若 $\angle F_1PF_2 = 90^\circ$，则 $\triangle PF_1F_2$ 的面积为：",
            stem_en=rf"On $\frac{{x^2}}{{{a*a}}}+\frac{{y^2}}{{{b*b}}}=1$ let $P$ be a point on the ellipse such that $\angle F_1PF_2=90^\circ$. Find the area of $\triangle PF_1F_2$.",
            correct_zh=rf"${b * b}$",
            correct_en=rf"${b * b}$",
            distractors_zh=[rf"${2 * b * b}$", rf"${a * b}$", rf"${c * c}$"],
            distractors_en=[rf"${2 * b * b}$", rf"${a * b}$", rf"${c * c}$"],
            misc_codes=(
                "hm_conic_focus_ecc_err",
                "hm_ellipse_hyperb_def_boundary",
                "formula_misapplied",
            ),
            explanation_zh=rf"设两条焦半径为 $u,v$。由椭圆定义 $u+v={2*a}$，由勾股定理 $u^2+v^2={4*c*c}$。将前式平方后减去后式，可得焦点三角形面积 $uv/2=((u+v)^2-u^2-v^2)/4={b*b}$。",
            explanation_en=rf"Focal triangle area $S = b^2\tan(\theta/2) = b^2\tan 45^\circ = {b * b}$.",
            steps_zh=(
                rf"第1步（联立椭圆定义与勾股）：$|PF_1|+|PF_2|={2*a}$ 且 $|PF_1|^2+|PF_2|^2=4c^2$。",
                rf"第2步（求乘积）：$|PF_1||PF_2| = 2b^2 = {2 * b * b}$。",
                rf"第3步（求面积）：$S = \frac{{1}}{{2}}|PF_1||PF_2| = b^2 = {b * b}$。",
            ),
        )
    e = Fraction(c, a)
    return kc_spec(
        stem_zh=rf"椭圆 $\frac{{x^2}}{{{a * a}}} + \frac{{y^2}}{{{b * b}}} = 1$ 的左右焦点为 $F_1, F_2$，$P$ 为椭圆上不在 $x$ 轴上的一点，则焦点三角形 $\triangle PF_1F_2$ 的周长与椭圆离心率分别是：",
        stem_en=rf"For $\frac{{x^2}}{{{a*a}}}+\frac{{y^2}}{{{b*b}}}=1$ with foci $F_1,F_2$, let $P$ lie on the ellipse off the $x$-axis. Find the perimeter of $\triangle PF_1F_2$ and eccentricity $e$.",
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
        misc_codes=(
            "hm_conic_focus_ecc_err",
            "hm_ellipse_hyperb_def_boundary",
            "formula_misapplied",
        ),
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
            misc_codes=(
                "hm_hyperb_asymp_axis_swap",
                "hm_conic_focus_ecc_err",
                "hm_abs_neg_branch_drop",
            ),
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
        misc_codes=(
            "hm_hyperb_asymp_axis_swap",
            "hm_conic_focus_ecc_err",
            "hm_abs_neg_branch_drop",
        ),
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
            stem_zh=rf"一条直线与抛物线 $y^2={2*k}x$ 相交于两个不同的点。要在联立消元时保留竖直直线，并用韦达定理处理两交点的纵坐标，可采用哪种方法？",
            stem_en=rf"A line meets $y^2={2*k}x$ in two distinct points. Which procedure covers vertical lines and permits Vieta’s formulas for their ordinates?",
            correct_zh=rf"反设 $x = my + t$，消去 $x$ 得 $y^2 - {2 * k}my - {2 * k}t = 0$，再验 $\Delta > 0$",
            correct_en=rf"Set $x=my+t$, eliminate $x$ to get $y^2-{2*k}my-{2*k}t=0$, then check $\Delta>0$",
            distractors_zh=[
                r"直接设 $y = kx + b$ 消元，无需考虑斜率不存在且无需验 $\Delta > 0$",
                r"设 $x=my+t$，只要 $\Delta\ge0$ 就能保证得到两个不同交点",
                "反设 $x = my + t$ 同样会漏掉斜率不存在的竖直直线",
            ],
            distractors_en=[
                "Use $y=kx+b$ without checking undefined slope or $\\Delta>0$",
                r"With $x=my+t$, the condition $\Delta\ge0$ guarantees two distinct points",
                "Using $x=my+t$ also misses vertical lines",
            ],
            misc_codes=(
                "hm_conic_vieta_delta_miss",
                "hm_line_slope_undef",
                "hm_quad_ineq_param_a0_miss",
            ),
            explanation_zh=r"水平直线 $y=d$ 与该抛物线只有一个交点。设 $x=my+t$ 可表示其余直线，包括 $m=0$ 的竖直直线。消元后首项系数为 $1$，两个不同实根的条件是 $\Delta>0$。",
            explanation_en=r"A horizontal line has just one intersection. The form $x=my+t$ includes vertical lines at $m=0$. The resulting monic quadratic has two distinct real roots exactly when $\Delta>0$.",
            steps_zh=(
                "第1步（选反设）：设 $x = my + t$ 覆盖竖直线。",
                rf"第2步（消元化标准型）：$y^2 - {2*k}my - {2*k}t = 0$。",
                "第3步（验 $\\Delta>0$ 后写韦达）：保证两交点真实存在。",
            ),
        )
    return kc_spec(
        stem_zh=rf"在直线 $y = kx + {k}$ 与双曲线 $x^2 - y^2 = 1$ 联立消元得到 $(1 - k^2)x^2 - {2 * k}kx - {k * k + 1} = 0$ 后，欲求两曲线有两个不同交点的充要条件，应用韦达定理前必须检验哪两项？",
        stem_en=rf"After eliminating $y$ between $y=kx+{k}$ and $x^2-y^2=1$ to get $(1-k^2)x^2-{2*k}kx-{k*k+1}=0$, what two checks precede Vieta's formulas for 2 distinct intersections?",
        correct_zh="先验二次项系数 $1 - k^2 \\neq 0$，再验判别式 $\\Delta > 0$",
        correct_en="Check leading coefficient $1 - k^2 \\neq 0$ and discriminant $\\Delta > 0$",
        distractors_zh=[
            "只需检验 $\\Delta \\ge 0$，二次项系数 $1 - k^2$ 可任意取值",
            "直接写出 $x_1 + x_2 = \\frac{2k^2}{1 - k^2}$，无需检验 $\\Delta$ 符号",
            r"两个不同交点存在的充要条件是 $1-k^2>0$",
        ],
        distractors_en=[
            "Only $\\Delta \\ge 0$ is needed",
            "Write Vieta directly without checking $\\Delta$",
            r"Two distinct intersections exist if and only if $1-k^2>0$",
        ],
        misc_codes=(
            "hm_conic_vieta_delta_miss",
            "hm_line_slope_undef",
            "hm_quad_ineq_param_a0_miss",
        ),
        explanation_zh=rf"消元后先排除 $k=\pm1$ 的一次方程情形，再检验判别式 $\Delta=4({k*k+1}-k^2)>0$。两条件同时满足时，才有两个不同实根对应两个交点。",
        explanation_en=rf"Require $k\ne\pm1$ to retain a quadratic, then $\Delta=4({k*k+1}-k^2)>0$ for two distinct real roots.",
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
            stem_zh=rf"已知数列 $\{{a_n\}}$ 的前 $n$ 项和 $S_n = 2^n + {c}$，下列通项公式中正确的是：",
            stem_en=rf"A sequence has partial sums $S_n = 2^n + {c}$. Find its general term $a_n$:",
            correct_zh=rf"$a_n = \begin{{cases}} {a1}, & n = 1 \\ 2^{{n-1}}, & n \ge 2 \end{{cases}}$",
            correct_en=rf"$a_1={a1}$ and $a_n=2^{{n-1}}$ for $n \ge 2$",
            distractors_zh=[
                "$a_n = 2^{n-1}$（$n \\in \\mathbb{N}^*$）",
                rf"$a_n = 2^{{n-1}} + {c}$（$n \in \mathbb{{N}}^*$）",
                r"$a_n = \begin{cases} 0, & n = 1 \\ 2^{n-1}, & n \ge 2 \end{cases}$",
            ],
            distractors_en=[
                "$a_n = 2^{n-1}$ for all $n \\ge 1$",
                rf"$a_n = 2^{{n-1}} + {c}$ for all $n \ge 1$",
                "$a_1 = 0$ and $a_n = 2^{n-1}$ for $n \\ge 2$",
            ],
            misc_codes=("hm_seq_n1_not_checked", "sign_inversion", "hm_piecewise_branch_err"),
            explanation_zh=rf"当 $n=1$ 时 $a_1 = S_1 = 2^1+{c}={a1}$；当 $n\ge 2$ 时 $a_n = S_n - S_{{n-1}} = 2^{{n-1}}$。因 $n=1$ 代入 $2^{{n-1}}$ 得 $1 \neq {a1}$，故要单列首项。",
            explanation_en=rf"$a_1=S_1={a1}$ while $S_n-S_{{n-1}}=2^{{n-1}}$ gives $1$ at $n=1$, so the first term needs separate treatment.",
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
            r"$a_n = \begin{cases} 0, & n = 1 \\ 2n - 1, & n \ge 2 \end{cases}$",
        ],
        distractors_en=[
            "$a_n = 2n - 1$ for all $n \\ge 1$",
            rf"$a_n = 2n - 1 + {c}$ for all $n \ge 1$",
            "$a_1 = 0$ and $a_n = 2n - 1$ for $n \\ge 2$",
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
            stem_zh=rf"用错位相减或分类法求公比 $q\ne0$ 的等比数列前 ${n}$ 项和 $S_{{{n}}} = \sum_{{k=0}}^{{{n-1}}}{a1}q^k$，下列完整分类表达式正确的是：",
            stem_en=rf"Express the partial sum $S_{{{n}}} = \sum_{{k=0}}^{{{n-1}}} {a1}q^k$ with separate cases for the nonzero ratio $q$:",
            correct_zh=rf"当 $q=1$ 时 $S_{{{n}}}={a1 * n}$；当 $q\neq 1$ 时 $S_{{{n}}}=\frac{{{a1}(1-q^{{{n}}})}}{{1-q}}$",
            correct_en=rf"If $q=1$, $S_{{{n}}}={a1 * n}$; if $q\neq 1$, $S_{{{n}}}=\frac{{{a1}(1-q^{{{n}}})}}{{1-q}}$",
            distractors_zh=[
                rf"对一切非零实数 $q$ 均有 $S_{{{n}}} = \frac{{{a1}(1 - q^{{{n}}})}}{{1 - q}}$",
                rf"当 $q=1$ 时 $S_{{{n}}}={a1}$；当 $q\neq 1$ 时 $S_{{{n}}}=\frac{{{a1}(1-q^{{{n}}})}}{{1-q}}$",
                rf"当 $q=1$ 时无意义；当 $q\neq 1$ 时 $S_{{{n}}}=\frac{{{a1}(1-q^{{{n-1}}})}}{{1-q}}$",
            ],
            distractors_en=[
                rf"$S_{{{n}}}=\frac{{{a1}(1-q^{{{n}}})}}{{1-q}}$ for every nonzero $q$",
                rf"If $q=1$, $S_{{{n}}}={a1}$. Otherwise, $S_{{{n}}}=\frac{{{a1}(1-q^{{{n}}})}}{{1-q}}$",
                rf"Undefined when $q=1$. Otherwise, $S_{{{n}}}=\frac{{{a1}(1-q^{{{n-1}}})}}{{1-q}}$",
            ],
            misc_codes=("hm_geom_sum_q1_omitted", "domain_boundary_omitted", "formula_misapplied"),
            explanation_zh=rf"当 $q=1$ 时，各项都等于 ${a1}$，所以 $S_{{{n}}}={n}a_1={a1 * n}$。当 $q\ne1$ 时，将原式减去它的 $q$ 倍，得 $(1-q)S_{{{n}}}={a1}(1-q^{{{n}}})$，两边同除以 $1-q$ 即可。",
            explanation_en=rf"When $q=1$ it is constant ($S_{{{n}}}={a1*n}$); when $q\neq 1$ apply $\frac{{{a1}(1-q^{{{n}}})}}{{1-q}}$.",
            steps_zh=(
                rf"第1步（先判 $q=1$）：此时各项均为 ${a1}$，和为 ${a1 * n}$。",
                rf"第2步（再算 $q\neq 1$）：$S_{{{n}}} = \frac{{{a1}(1 - q^{{{n}}})}}{{1 - q}}$。",
                "第3步，检查分母。$q=1$ 时 $1-q=0$，此时分式无意义，但原数列仍然可以求和。",
            ),
        )
    return kc_spec(
        stem_zh=rf"含参等比数列首项 $a_1 = {a1}$，当公比恰好取 $q = 1$ 时，其前 ${n}$ 项和 $S_{{{n}}}$ 应如何求解及结果为何？",
        stem_en=rf"A geometric sequence has $a_1 = {a1}$ and ratio $q = 1$. Find $S_{{{n}}}$:",
        correct_zh=rf"按常数列求和，$S_{{{n}}} = {n}a_1 = {a1 * n}$",
        correct_en=rf"Constant sequence sum: $S_{{{n}}} = {n}a_1 = {a1 * n}$",
        distractors_zh=[
            "$0$",
            rf"${a1}$",
            rf"${a1 * (n - 1)}$",
        ],
        distractors_en=[
            "$0$",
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
        stem_zh=rf"在 $x>0$ 时，利用基本初等函数导数公式求 $f(x) = {a}^x - \sqrt{{x}}$ 的导数 $f'(x)$：",
        stem_en=rf"For $x>0$ differentiate $f(x) = {a}^x - \sqrt{{x}}$:",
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
            explanation_zh=rf"在 $x\ne-{k}$ 时，由商法则得$f'(x) = \frac{{1\cdot (x+{k}) - x\cdot 1}}{{(x+{k})^2}} = \frac{{{k}}}{{(x+{k})^2}}$（分子中间为减号且分母须平方）。",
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
        explanation_zh=rf"按乘积法则得 $(x^{{{k}}})'\sin x + x^{{{k}}}(\sin x)' = {k}x^{{{k - 1}}}\sin x + x^{{{k}}}\cos x$。",
        explanation_en=rf"Product rule gives ${k}x^{{{k-1}}}\sin x + x^{{{k}}}\cos x$.",
        steps_zh=(
            rf"第1步（拆 $u, v$）：$u=x^{{{k}}},\; v=\sin x$。",
            rf"第2步，用 $(uv)'=u'v+uv'$ 算得 ${k}x^{{{k-1}}}\sin x + x^{{{k}}}\cos x$。",
            "第3步，核对两项。第一项只对 $u$ 求导，第二项只对 $v$ 求导。",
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
            misc_codes=(
                "hm_deriv_chain_inner_drop",
                "formula_misapplied",
                "hm_deriv_elem_formula_err",
            ),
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
        # For P=(a,a³), the tangency condition factors as (t-a)²(2t+a)=0.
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
                "第2步（设切点列方程）：记 $P$ 的横坐标为 $x_0$，将点坐标代入切线方程得 $(t-x_0)^2(2t+x_0)=0$。",
                "第3步（统计不同切点）：$2$ 个相异切点对应 $2$ 条切线。",
            ),
        )
    x0 = rng.choice([1, 2])
    y0 = x0**3
    slope = 3 * x0 * x0
    inter = y0 - slope * x0
    return kc_spec(
        stem_zh=rf"求曲线 $y = x^3$ 在点 $P({x0}, {y0})$ 处的切线方程：",
        stem_en=rf"Find the tangent line to $y = x^3$ at point $P({x0}, {y0})$:",
        correct_zh=rf"$y = {slope}x - {-inter}$",
        correct_en=rf"$y = {slope}x - {-inter}$",
        distractors_zh=[
            rf"$y = {slope}x + {-inter}$",
            rf"$y = {slope}x - {slope * x0}$",
            rf"$y = {3 * x0 * x0 + 1}x - {3 * x0 * x0}$",
        ],
        distractors_en=[
            rf"$y = {slope}x + {-inter}$",
            rf"$y = {slope}x - {slope * x0}$",
            rf"$y = {3 * x0 * x0 + 1}x - {3 * x0 * x0}$",
        ],
        misc_codes=("hm_tangent_point_vs_pass", "hm_line_slope_undef", "sign_inversion"),
        explanation_zh=rf"题设指定切点为 $P({x0}, {y0})$，斜率 $k = y'|_{{x={x0}}} = 3({x0})^2 = {slope}$，点斜式得 $y = {slope}x - {-inter}$。",
        explanation_en=rf"Tangent at $P({x0},{y0})$ has unique contact point $P$, slope $3({x0})^2={slope}$, equation $y={slope}x-{-inter}$.",
        steps_zh=(
            "第1步（明确切点）：题干说“在某点处”，直接令 $x_0 = " + str(x0) + "$。",
            rf"第2步（求切线斜率）：$y' = 3x^2 \implies k = {slope}$。",
            rf"第3步（点斜式化简）：$y = {slope}x - {-inter}$。",
        ),
    )


def _hm_u13_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice([2, 3, 4])
        # The sign of the derivative is the sign of a+1-x.
        # f(x) = (x - a) / e^x -> f'(x) = (1 - x + a) / e^x; >0 on (-oo, a+1), <0 on (a+1, +oo)
        crit = a + 1
        return kc_spec(
            stem_zh=rf"按“定域→求导通分→求驻点→列表”标准步骤求分式指数函数 $f(x) = \frac{{x - {a}}}{{e^x}}$ 的单调递增区间与单调递减区间：",
            stem_en=rf"Find the increasing and decreasing intervals of $f(x) = (x - {a})/e^x$:",
            correct_zh=rf"在 $(-\infty, {crit})$ 上单调递增，在 $({crit}, +\infty)$ 上单调递减",
            correct_en=rf"Increasing on $(-\infty, {crit})$, decreasing on $({crit}, +\infty)$",
            distractors_zh=[
                rf"在 $(-\infty,{crit})\cup({crit},+\infty)$ 上单调递增",
                rf"在 $(-\infty,{crit})$ 上单调递减，在 $({crit},+\infty)$ 上单调递增",
                rf"在 $(-\infty, {a})$ 上单调递增，在 $({a}, +\infty)$ 上单调递减",
            ],
            distractors_en=[
                rf"Increasing on $(-\infty,{crit})\cup({crit},+\infty)$",
                rf"Decreasing on $(-\infty,{crit})$ and increasing on $({crit},+\infty)$",
                rf"Increasing on $(-\infty, {a})$, decreasing on $({a}, +\infty)$",
            ],
            misc_codes=(
                "hm_monotone_interval_union",
                "hm_log_arg_domain_drop",
                "domain_boundary_omitted",
            ),
            explanation_zh=rf"定义域为 $\mathbb{{R}}$，$f'(x) = \frac{{1 - (x - {a})}}{{e^x}} = \frac{{{crit} - x}}{{e^x}}$；令 $f'(x) = 0$ 得驻点 $x = {crit}$，列表知 $(-\infty, {crit})$ 上 $f'(x) > 0$ 单调递增，$({crit}, +\infty)$ 上 $f'(x) < 0$ 单调递减。",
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
        correct_zh=rf"定义域为 $(0, +\infty)$，在 $(0, {a})$ 上单调递减，在 $({a}, +\infty)$ 上单调递增",
        correct_en=rf"Domain $(0,+\infty)$; decreasing on $(0,{a})$, increasing on $({a},+\infty)$",
        distractors_zh=[
            rf"在 $(-\infty, {a})$ 上单调递减，在 $({a}, +\infty)$ 上单调递增",
            rf"在 $(0, {a}) \cup ({a}, +\infty)$ 上单调递减",
            rf"仅在 $(0, {a})$ 上单调递增，在 $({a}, +\infty)$ 上单调递减",
        ],
        distractors_en=[
            rf"Decreasing on $(-\infty, {a})$, increasing on $({a}, +\infty)$",
            rf"Decreasing on $(0,{a})\cup({a},+\infty)$",
            rf"Increasing on $(0, {a})$ and decreasing on $({a}, +\infty)$",
        ],
        misc_codes=(
            "hm_log_arg_domain_drop",
            "hm_monotone_interval_union",
            "domain_boundary_omitted",
        ),
        explanation_zh=rf"第一步先锁定义域 $x \in (0, +\infty)$；第二步求导通分得 $f'(x) = 1 - \frac{{{a}}}{{x}} = \frac{{x - {a}}}{{x}}$；第三步令分子为零得驻点 $x = {a}$；第四步列表判号得 $(0, {a})$ 递减、$({a}, +\infty)$ 递增。",
        explanation_en=rf"Lock domain $x > 0$, differentiate $f'(x) = (x - {a})/x$: decreasing on $(0, {a})$, increasing on $({a}, +\infty)$.",
        steps_zh=(
            r"第1步（定义域为）：$\ln x$ 真数必须满足 $x > 0$。",
            rf"第2步（求导通分定驻点）：$f'(x) = \frac{{x - {a}}}{{x}} = 0 \implies x = {a}$。",
            rf"第3步（列表写出单调区间）：$(0, {a})$ 递减，$({a}, +\infty)$ 递增。",
        ),
    )


def _hm_u13_t05_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    if unseen:
        # The derivative 3x² + 2ax + k² is nonnegative iff a² ≤ 3k².
        c = k * k
        b_lim = rf"{k}\sqrt{{3}}"
        return kc_spec(
            stem_zh=rf"已知三次函数 $f(x) = x^3 + ax^2 + {c}x + 1$ 在 $\mathbb{{R}}$ 上单调递增，反求实数 $a$ 的取值范围：",
            stem_en=rf"If $f(x) = x^3 + ax^2 + {c}x + 1$ increases on $\mathbb{{R}}$, find the range of $a$:",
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
            misc_codes=(
                "hm_mono_param_eq_boundary_drop",
                "hm_quad_ineq_param_a0_miss",
                "hm_abs_neg_branch_drop",
            ),
            explanation_zh=rf"若在 $\mathbb{{R}}$ 上严格递增，就要有 $f'(x)=3x^2+2ax+{k*k}\ge0$ 恒成立。判别式 $4a^2-12\cdot {k*k}\le0$ 等价于 $-{b_lim}\le a\le{b_lim}$。反过来，此时导数非负且至多有一个零点，故函数严格递增。",
            explanation_en=rf"The derivative $3x^2+2ax+{k*k}$ must be nonnegative throughout. Thus $4a^2\le12\cdot {k*k}$, giving $[-{b_lim},{b_lim}]$. This suffices since the derivative is positive except possibly at a single point.",
            steps_zh=(
                rf"第1步（列导数非负）：$f'(x) = 3x^2 + 2ax + {c} \ge 0$。",
                r"第2步（验可取等号）：$\Delta = 0$ 时 $f'(x)$ 仅在孤立点为零，不恒为零。",
                rf"第3步（解判别式）：$a^2\le{3*c}\implies a\in[-{b_lim},{b_lim}]$。",
            ),
        )
    # For x >= 1 and m > 0, a >= m/x for all x iff a >= m.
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
        misc_codes=(
            "hm_mono_param_eq_boundary_drop",
            "hm_quad_ineq_param_a0_miss",
            "hm_abs_neg_branch_drop",
        ),
        explanation_zh=rf"由 $f'(x) = a - \frac{{{m}}}{{x}} \ge 0$ 在 $[1, +\infty)$ 恒成立，得 $a \ge \left(\frac{{{m}}}{{x}}\right)_{{\max}} = {m}$；当 $a={m}$ 时 $f'(x)={m}-\frac{{{m}}}{{x}}$ 在 $x>1$ 时严格为正，故可取等。",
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
            stem_zh=rf"可导函数 $f(x)=x^3-{3*k*k}x$ 的定义域为 $\mathbb R$。下列关于极值点与全局最值的判断，哪一项成立？",
            stem_en=rf"Which statement about the local and global extrema of $f(x)=x^3-{3*k*k}x$ on $\mathbb R$ holds?",
            correct_zh=rf"在 $x=-{k}$ 处取得极大值，但没有最大值",
            correct_en=rf"There is a local maximum at $x=-{k}$ but no global maximum",
            distractors_zh=[
                rf"在 $x={k}$ 处取得极大值，但没有最大值",
                rf"在 $x=-{k}$ 处取得最大值 ${2*k**3}$",
                rf"在 $x={k}$ 处取得最小值 ${-2*k**3}$",
            ],
            distractors_en=[
                rf"There is a local maximum at $x={k}$ but no global maximum",
                rf"The global maximum ${2*k**3}$ occurs at $x=-{k}$",
                rf"The global minimum ${-2*k**3}$ occurs at $x={k}$",
            ],
            misc_codes=("hm_deriv_sign_not_checked", "converse_confusion", "formula_misapplied"),
            explanation_zh=rf"导数 $f'(x)=3(x-{k})(x+{k})$ 在 $-{k}$ 处由正变负，在 ${k}$ 处由负变正，依次对应极大值点和极小值点。函数值既无上界也无下界，所以没有全局最值。",
            explanation_en=rf"The derivative $3(x-{k})(x+{k})$ changes from positive to negative at $-{k}$, and from negative to positive at ${k}$. The function is unbounded in both directions.",
            steps_zh=(
                rf"第1步（求驻点）：令导数为零，解得 $x=\pm{k}$。",
                rf"第2步（看导数变号）：在 $x=-{k}$ 处由正变负，故这里取得极大值 ${2*k**3}$。",
                r"第3步（考察全域）：$x\to+\infty$ 时 $f(x)\to+\infty$，故不存在最大值。",
            ),
        )
    k = rng.choice([1, 2, 3])
    return kc_spec(
        stem_zh=rf"对于函数 $f(x) = (x - {k})^3$，在 $x_0 = {k}$ 处满足 $f'({k}) = 0$，则 $x = {k}$ 是否为 $f(x)$ 的极值点？",
        stem_en=rf"For $f(x) = (x - {k})^3$, we have $f'({k}) = 0$. Is $x = {k}$ an extremum?",
        correct_zh=r"不是极值点",
        correct_en=r"Not an extremum",
        distractors_zh=[
            r"是极小值点",
            r"是极大值点",
            "既是极大值点也是极小值点",
        ],
        distractors_en=[
            "Local minimum",
            "Local maximum",
            "Both local max and min",
        ],
        misc_codes=("hm_deriv_sign_not_checked", "converse_confusion", "formula_misapplied"),
        explanation_zh=rf"$f'(x) = 3(x - {k})^2$ 在 $x={k}$ 左侧和右侧均大于零，导数符号未发生正负变化，所以 $x={k}$ 不是极值点。对可导函数，内点处导数为零只是取极值的必要条件。",
        explanation_en=rf"$f'(x)=3(x-{k})^2 > 0$ on both sides of $x={k}$, so $x={k}$ is not an extremum.",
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
            misc_codes=(
                "hm_deriv_closed_int_endpt_miss",
                "hm_deriv_x_vs_fx_value_swap",
                "sign_inversion",
            ),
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
        misc_codes=(
            "hm_deriv_closed_int_endpt_miss",
            "hm_deriv_x_vs_fx_value_swap",
            "sign_inversion",
        ),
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
            misc_codes=(
                "hm_deriv_param_root_order_miss",
                "hm_monotone_interval_union",
                "hm_log_arg_domain_drop",
            ),
            explanation_zh=rf"由 $0 < a < \frac{{1}}{{{k}}}$ 得 $\frac{{1}}{{a}} > {k}$；结合 $a > 0$ 分子二次函数开口向上，故 $(0,{k})$ 与 $(\frac{{1}}{{a}},+\infty)$ 上 $f'>0$ ，函数分别在这两个区间上递增，$({k},\frac{{1}}{{a}})$ 上递减。",
            explanation_en=rf"Since $0 < a < 1/{k}$, $1/a > {k}$; $a > 0$ makes $f'>0$ on $(0,{k})$ and $(1/a,+\infty)$.",
            steps_zh=(
                rf"第1步（定两根大小）：$0 < a < \frac{{1}}{{{k}}} \implies {k} < \frac{{1}}{{a}}$。",
                "第2步（看首项符号）：$a > 0$，两根之间取负、两侧取正。",
                "第3步（规范写区间）：两增区间之间用“和”字隔开。",
            ),
        )
    return kc_spec(
        stem_zh="已知定义在 $(0, +\\infty)$ 上的函数导数为 $f'(x) = \\frac{(x - 1)(ax - 1)}{x}$（$a \\in \\mathbb{R}$），在分类讨论其单调区间时，下列哪种分法能完整区分导数零点的个数和顺序？",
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
        misc_codes=(
            "hm_deriv_param_root_order_miss",
            "hm_monotone_interval_union",
            "hm_log_arg_domain_drop",
        ),
        explanation_zh=r"在正半轴上，若 $a\le0$，则 $ax-1<0$，只有 $x=1$ 是导数零点。若 $a>0$，再比较 $1/a$ 与 $1$，得到 $0<a<1$、$a=1$ 和 $a>1$ 三类。中间一类的导数为 $(x-1)^2/x\ge0$。",
        explanation_en=r"For $a\le0$ the factor $ax-1$ is negative on the positive axis. For $a>0$ compare $1/a$ with $1$, giving the three cases $0<a<1$, $a=1$, and $a>1$.",
        steps_zh=(
            "第1步（判第二根是否在定义域）：$a \\le 0$ 时无第二正根。",
            "第2步（判两正根大小与重根）：$a=1$ 重根，$0<a<1$ 时 $1/a > 1$，$a>1$ 时 $1/a < 1$。",
            "第3步（汇总四分支）：$a\\le 0$，$0<a<1$，$a=1$，$a>1$。",
        ),
    )


def _hm_u13_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        k = rng.choice((2, 3, 4))
        return _math_choices(
            stem_zh=rf"为证明对任意 $x>0$ 都有 $\ln(x/{k})\le x/{k}-1$，构造辅助函数 $g(x)=x/{k}-1-\ln(x/{k})$。求最小值点与最小值组成的有序数对。",
            stem_en=rf"To prove $\ln(x/{k})\le x/{k}-1$ for $x>0$, set $g(x)=x/{k}-1-\ln(x/{k})$. Find the pair (minimizer, minimum).",
            choices=(f"({k},0)", "(1,0)", f"({k},1)", f"(0,{k})"),
            misc_codes=(
                "hm_deriv_chain_inner_drop",
                "hm_deriv_x_vs_fx_value_swap",
                "hm_log_arg_domain_drop",
            ),
            explanation_zh=rf"由 $g'(x)=(x-{k})/({k}x)$ 知，$g$ 在 $(0,{k})$ 上递减，在 $({k},+\infty)$ 上递增。最小值为 $g({k})=0$，原不等式成立。",
            explanation_en=rf"The derivative $(x-{k})/({k}x)$ changes from negative to positive at ${k}$. Thus $g({k})=0$ is the global minimum.",
            steps_zh=(
                r"第1步：真数为正要求 $x>0$。",
                rf"第2步：$g'(x)=1/{k}-1/x$，只有 $x={k}$ 使它为零。",
                rf"第3步：比较导数符号，函数先减后增，故 $g(x)\ge g({k})=0$。",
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
            misc_codes=(
                "hm_ineq_endpt_eq_err",
                "hm_const_hold_exist_quant_swap",
                "hm_deriv_x_vs_fx_value_swap",
            ),
            explanation_zh=rf"“存在 $x\in[1,2]$ 使 $a \le f(x)$ 成立”等价于 $a \le f(x)_{{\max}}$（能成立取最大，恒成立才取最小），在 $[1,2]$ 上 $x^2+{k}$ 最大值为 $2^2+{k}={max_v}$，故 $a \le {max_v}$。",
            explanation_en=rf"Existential $a \le f(x)$ means $a \le \max f = {max_v}$.",
            steps_zh=(
                "第1步（辨别存在量词）：存在性问题对应“能成立”。",
                rf"第2步（定最值方向）：$a \le (x^2 + {k})_{{\max}} = {max_v}$。",
                rf"第3步（包含上界）：$a \in (-\infty, {max_v}]$。",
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
        misc_codes=(
            "hm_ineq_endpt_eq_err",
            "hm_const_hold_exist_quant_swap",
            "hm_deriv_x_vs_fx_value_swap",
        ),
        explanation_zh=rf"因 $x > 1$ 故 $x - 1 > 0$，同除 $(x - 1)$ 不变号得 $a \le x + \frac{{{c}}}{{x - 1}} = (x - 1) + \frac{{{c}}}{{x - 1}} + 1$，右侧最小值为 $2\sqrt{{{c}}} + 1 = {min_v}$，在 $x={r+1}$ 时取到，故 $a \le {min_v}$。",
        explanation_en=rf"Dividing by $x - 1 > 0$ yields $a \le (x-1) + \frac{{{c}}}{{x-1}} + 1$, whose min is ${min_v}$.",
        steps_zh=(
            "第1步（先判分母符号）：$x - 1 > 0$，不等号不反转。",
            rf"第2步（参变分离求最值）：$a \le \left(x + \frac{{{c}}}{{x-1}}\right)_{{\min}} = {min_v}$。",
            rf"第3步（验等号）：$x = {r + 1}$ 取到，故 $(-\infty, {min_v}]$。",
        ),
    )


def _hm_u13_t09_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    if unseen:
        return kc_spec(
            stem_zh=rf"已知 $f(x)=e^{{{k}x}}-1-ax$。若对任意 $x\ge0$ 都有 $f(x)\ge0$，先利用左端点求必要条件，再验证充分性，求实数 $a$ 的完整范围。",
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
            misc_codes=(
                "hm_deriv_chain_inner_drop",
                "hm_const_hold_exist_quant_swap",
                "converse_confusion",
            ),
            explanation_zh=rf"因为 $f(x)\ge f(0)=0$ 对所有 $x\ge0$ 成立，端点右侧的差商非负，故 $f'(0)={k}-a\ge0$，即 $a\le{k}$。反过来，此时 $f'(x)={k}e^{{{k}x}}-a\ge{k}-a\ge0$，所以 $f(x)\ge f(0)=0$。",
            explanation_en=rf"Since $f(x)\ge f(0)=0$ for $x\ge0$, the right derivative ${k}-a$ must be nonnegative. Conversely, if $a\le{k}$ then $f'(x)\ge{k}-a\ge0$ throughout, so $f(x)\ge0$.",
            steps_zh=(
                rf"第1步（必要性）：对 $h>0$ 有 $(f(h)-f(0))/h\ge0$，令 $h\to0^+$ 得 $f'(0)={k}-a\ge0$。",
                rf"第2步（充分性补证）：$a \le {k}$ 时 $f'(x)={k}e^{{{k}x}}-a \ge 0$。",
                rf"第3步（定结论）：$a \in (-\infty, {k}]$。",
            ),
        )
    return kc_spec(
        stem_zh=r"设 $f$ 在 $[x_0,+\infty)$ 上有定义，$f(x_0)=0$ 且右导数存在。若要证明 $f(x)\ge0$ 在整个区间成立，为什么由左端点得到 $f'_+(x_0)\ge0$ 后还需验证充分性？",
        stem_en=r"Assume $f(x_0)=0$ and the right derivative exists. Why does $f'_+(x_0)\ge0$ require a further check to prove $f(x)\ge0$ on $[x_0,+\infty)$?",
        correct_zh=r"右导数非负是必要条件，不能保证函数在整个区间非负",
        correct_en="A nonnegative right derivative is necessary and the function may still become negative",
        distractors_zh=[
            r"右导数非负与函数在整个区间非负等价",
            r"只需检验右侧的一个小邻域就能推出全区间非负",
            r"右导数为正时，函数在整个区间内必然递增",
        ],
        distractors_en=[
            r"A nonnegative right derivative is equivalent to nonnegativity on the entire interval",
            r"It suffices to check a small neighborhood to the right",
            r"A positive right derivative ensures that the function increases throughout the interval",
        ],
        misc_codes=(
            "hm_deriv_chain_inner_drop",
            "hm_const_hold_exist_quant_swap",
            "converse_confusion",
        ),
        explanation_zh=r"若 $f(x)\ge f(x_0)=0$，右侧差商非负，极限也非负。取 $x_0=0$，函数 $-x^2$ 的右导数在原点为零，当 $x>0$ 时函数值却为负。函数 $x-x^2$ 在原点的右导数为 $1$，但在 $x>1$ 时函数值也为负。",
        explanation_en=r"Nonnegative right difference quotients have a nonnegative limit. At $0$ the functions $-x^2$ and $x-x^2$ have right derivatives $0$ and $1$ respectively, yet both functions are negative at $2$.",
        steps_zh=(
            r"第1步：若对 $h>0$ 都有 $f(x_0+h)\ge f(x_0)$，则右侧差商非负。",
            r"第2步：取极限得到右导数非负，反向推理还需证明。",
            "第3步（充分性补证）：验证在该参数下整个区间满足 $f(x)\\ge 0$。",
        ),
    )


def _hm_u13_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        k = rng.choice((2, 3, 4))
        return _math_choices(
            stem_zh=rf"在 $x>0$ 时，方程 ${k}\ln x/x=m$ 恰有两个不同实根。利用函数图像求参数 $m$ 的取值范围。",
            stem_en=rf"For which real $m$ does ${k}\ln x/x=m$ have two distinct positive roots?",
            choices=(
                rf"(0,\frac{{{k}}}{{e}})",
                rf"(-\infty,\frac{{{k}}}{{e}})",
                rf"[0,\frac{{{k}}}{{e}})",
                rf"(0,\frac{{{k}}}{{e}}]",
            ),
            misc_codes=(
                "hm_zero_deriv_limit_trend_miss",
                "hm_ineq_endpt_eq_err",
                "hm_deriv_x_vs_fx_value_swap",
            ),
            explanation_zh=rf"令 $g(x)={k}\ln x/x$。因 $g'(x)={k}(1-\ln x)/x^2$，函数在 $(0,e)$ 递增，在 $(e,+\infty)$ 递减，最大值为 ${k}/e$。又 $g(1)=0$，当 $x\to+\infty$ 时从正侧趋于 $0$，故两交点要求 $0<m<{k}/e$。",
            explanation_en=rf"The derivative ${k}(1-\ln x)/x^2$ changes sign from positive to negative at $e$. The maximum is ${k}/e$. The graph crosses the axis at $1$ and tends to $0$ from above at infinity. Thus $0<m<{k}/e$.",
            steps_zh=(
                rf"第1步：用导数定出唯一极大值 $g(e)={k}/e$。",
                r"第2步：$m=0$ 只有 $x=1$ 一根，取最大值也只有一根。",
                rf"第3步：当 $0<m<{k}/e$ 时，水平线与两支各有一个交点。",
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
        misc_codes=(
            "hm_zero_deriv_limit_trend_miss",
            "hm_ineq_endpt_eq_err",
            "hm_deriv_x_vs_fx_value_swap",
        ),
        explanation_zh=rf"$g'(x)={a}(1-x)e^{{-x}}$，所以 $g$ 在 $(-\infty,1)$ 增、$(1,+\infty)$ 减，极大值 $g(1)=\frac{{{a}}}{{e}}$；由于 $x>0$ 时 $g(x)>0$ 且 $x\to+\infty$ 时 $g(x)\to 0^+$，故恰有两根须 $0 < m < \frac{{{a}}}{{e}}$。",
        explanation_en=rf"$g(x)$ peaks at $g(1)={a}/e$ and approaches $0^+$ as $x\to+\infty$, yielding $2$ roots on $(0, {a}/e)$.",
        steps_zh=(
            rf"第1步（求极值点）：$g'(x)=0 \implies x=1$，极大值 $\frac{{{a}}}{{e}}$。",
            "第2步（看渐近极限）：$x\\to -\\infty$ 趋于 $-\\infty$，$x\\to +\\infty$ 趋于 $0^+$。",
            rf"第3步（定两根范围）：$0 < m < \frac{{{a}}}{{e}}$。",
        ),
    )


def _hm_u13_t11_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k = rng.choice((2, 3, 4))
    if unseen:
        return _math_choices(
            stem_zh=rf"设 $f(x)=e^x-{k}\ln x$（$x>0$），导函数的唯一零点为 $x_0$。用隐零点方程作整体代换，可将 $\ln x_0$ 写成下列哪个式子？",
            stem_en=rf"Let $x_0$ be the unique zero of the derivative of $f(x)=e^x-{k}\ln x$ on $x>0$. Which expression equals $\ln x_0$?",
            choices=(rf"\ln {k}-x_0", rf"\ln {k}+x_0", rf"x_0-\ln {k}", rf"-\ln {k}-x_0"),
            explanation_zh=rf"由 $f'(x_0)=0$ 得 $x_0 e^{{x_0}}={k}$。因 $x_0>0$，两边取自然对数，得 $\ln x_0+x_0=\ln {k}$，所以 $\ln x_0=\ln {k}-x_0$。",
            explanation_en=rf"The derivative vanishes when $x_0 e^{{x_0}}={k}$. Both sides are positive. Taking logs gives $\ln x_0=\ln {k}-x_0$.",
            misc_codes=(
                "hm_deriv_hidden_zero_subst_err",
                "sign_inversion",
                "hm_log_sum_as_prod_err",
            ),
            steps_zh=(
                rf"第1步：导数 $e^x-{k}/x$ 在正半轴严格递增，从负值变为正值，故零点唯一。",
                rf"第2步：整理零点方程为 $x_0e^{{x_0}}={k}$。",
                rf"第3步：两边取自然对数并移项，得 $\ln x_0=\ln {k}-x_0$。",
            ),
        )
    return _math_choices(
        stem_zh=rf"函数 $f(x)=e^{{{k}x}}-\ln({k}x)$（$x>0$）在 $x_0$ 处取得最小值。利用导数的隐零点方程消去指数与对数，求 $f(x_0)$ 的代数表达式。",
        stem_en=rf"The minimum of $f(x)=e^{{{k}x}}-\ln({k}x)$ on $x>0$ occurs at $x_0$. Use the derivative equation to express $f(x_0)$ algebraically.",
        choices=(
            rf"\frac{{1}}{{{k}x_0}}+{k}x_0",
            rf"\frac{{1}}{{{k}x_0}}-{k}x_0",
            rf"{k}x_0-\frac{{1}}{{{k}x_0}}",
            rf"\frac{{1}}{{x_0}}+{k}x_0",
        ),
        explanation_zh=rf"由 ${k}e^{{{k}x_0}}=1/x_0$ 得 $e^{{{k}x_0}}=1/({k}x_0)$。取对数得 $-\ln({k}x_0)={k}x_0$。合并得 $f(x_0)=\frac{{1}}{{{k}x_0}}+{k}x_0$。",
        explanation_en=rf"From ${k}e^{{{k}x_0}}=1/x_0$ we get $e^{{{k}x_0}}=1/({k}x_0)$ and $-\ln({k}x_0)={k}x_0$. Add these expressions.",
        misc_codes=(
            "hm_deriv_hidden_zero_subst_err",
            "sign_inversion",
            "hm_deriv_chain_inner_drop",
        ),
        steps_zh=(
            rf"第1步：$f'(x)={k}e^{{{k}x}}-1/x$ 严格递增且有唯一零点。",
            rf"第2步：零点处 $e^{{{k}x_0}}=1/({k}x_0)$。",
            rf"第3步：对等式两边取对数得 $-\ln({k}x_0)={k}x_0$，再代回原式。",
        ),
    )


def _hm_u13_t12_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    p = rng.choice((2, 3, 4))
    s = p * p
    if unseen:
        return _math_choices(
            stem_zh=rf"设 $f(x)=\ln x+{p}/x$（$x>0$），且 $f(x_1)=f(x_2)$，$0<x_1<{p}<x_2$。要证明极值点偏移 $x_1x_2>{s}$，把它写成 $x_2>u(x_1)$。下列哪个式子是按 $F(x)=f(x)-f(u(x))$ 构造的辅助函数？",
            stem_en=rf"For $f(x)=\ln x+{p}/x$ and $0<x_1<{p}<x_2$ with $f(x_1)=f(x_2)$, rewrite $x_1x_2>{s}$ as $x_2>u(x_1)$. Which function equals $f(x)-f(u(x))$?",
            choices=(rf"f(x)-f({s}/x)", rf"f(x)-f({2*p}-x)", rf"f({s}/x)-f(x)", rf"f(x)-f({p}/x)"),
            explanation_zh=rf"取 $u(x)={s}/x$。代入得 $F'(x)=-(x-{p})^2/({p}x^2)$，所以 $F(x_1)>F({p})=0$。由 $f'(x)=(x-{p})/x^2$ 知 $f$ 在 $({p},+\infty)$ 上严格递增，故 $f(x_2)>f({s}/x_1)$ 推出 $x_2>{s}/x_1$。",
            explanation_en=rf"Take $u(x)={s}/x$. Since $F'(x)=-(x-{p})^2/({p}x^2)$, $F(x_1)>F({p})=0$. Strict increase of $f$ beyond ${p}$ implies $x_2>{s}/x_1$.",
            misc_codes=(
                "hm_extremum_shift_sym_dir_err",
                "sign_inversion",
                "domain_boundary_omitted",
            ),
            steps_zh=(
                rf"第1步：由 $x_1>0$ 将目标改写为 $x_2>{s}/x_1$。",
                rf"第2步：构造差函数 $F(x)=f(x)-f({s}/x)$，在 $(0,{p})$ 上有 $F'(x)<0$。",
                rf"第3步：由 $F(x_1)>0$ 及右侧单调性得 $x_1x_2>{s}$。",
            ),
        )
    return _math_choices(
        stem_zh=rf"设 $f(x)=x-{p}\ln x$（$x>0$），$f(x_1)=f(x_2)$ 且 $0<x_1<{p}<x_2$。为研究极值点偏移，构造辅助函数 $F(x)=f(x)-f({2*p}-x)$。比较 $F(x_1)$ 与 $0$，以及 $x_1+x_2$ 与 ${2*p}$ 的大小。",
        stem_en=rf"Let $f(x)=x-{p}\ln x$, $f(x_1)=f(x_2)$ and $0<x_1<{p}<x_2$. For $F(x)=f(x)-f({2*p}-x)$, compare $F(x_1)$ to $0$ and $x_1+x_2$ to ${2*p}$.",
        choices=(
            rf"F(x_1)>0,\ x_1+x_2>{2*p}",
            rf"F(x_1)<0,\ x_1+x_2<{2*p}",
            rf"F(x_1)=0,\ x_1+x_2={2*p}",
            rf"F(x_1)>0,\ x_1+x_2<{2*p}",
        ),
        explanation_zh=rf"当 $0<x<{p}$ 时，$F'(x)=2-{p}/x-{p}/({2*p}-x)=-2(x-{p})^2/[x({2*p}-x)]<0$。所以 $F(x_1)>F({p})=0$，即 $f(x_2)>f({2*p}-x_1)$。两自变量均大于 ${p}$，在 $f$ 的递增区间内，故 $x_1+x_2>{2*p}$。",
        explanation_en=rf"On $(0,{p})$ we have $F'(x)=-2(x-{p})^2/[x({2*p}-x)]<0$. Thus $F(x_1)>0$. Since $f$ increases strictly beyond ${p}$, $x_2>{2*p}-x_1$.",
        misc_codes=("hm_deriv_chain_inner_drop", "hm_extremum_shift_sym_dir_err", "sign_inversion"),
        steps_zh=(
            rf"第1步：$f'(x)=1-{p}/x$，函数在 $({p},+\infty)$ 上递增。",
            rf"第2步：由 $F'(x)<0$ 得 $F(x_1)>F({p})=0$。",
            rf"第3步：比较 $x_2$ 和 ${2*p}-x_1$ 对应的函数值，再利用单调性。",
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
            misc_codes=(
                "hm_counting_overlap_or_omit",
                "hm_empty_set_omitted",
                "converse_confusion",
            ),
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
    p_b1, p_a1, p_a2 = rng.choice(
        [
            (Fraction(3, 5), Fraction(1, 10), Fraction(1, 20)),
            (Fraction(7, 10), Fraction(1, 5), Fraction(1, 10)),
            (Fraction(4, 5), Fraction(1, 20), Fraction(1, 10)),
        ]
    )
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
            misc_codes=(
                "hm_total_prob_partition_gap",
                "hm_cond_prob_swap_given",
                "formula_misapplied",
            ),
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
            stem_zh=rf"某批产品共有 ${n_tot}$ 件，其中次品有 ${m_def}$ 件，每次等可能地抽取一件，放回并充分混匀后再抽。共抽取 ${k_draw}$ 件，记抽到的次品数为 $X$，则 $X$ 服从的分布及期望 $E(X)$ 分别是：",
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
            misc_codes=(
                "hm_binom_vs_hypergeom_mix",
                "hm_rv_pmf_sum_not_one",
                "hm_mutually_excl_vs_indep",
            ),
            explanation_zh=rf"各次抽取相互独立，抽到次品的概率恒为 $p = \frac{{{m_def}}}{{{n_tot}}}$，故服从二项分布 $B({k_draw}, p)$，期望 $E(X) = np = {fmt_frac(Fraction(k_draw * m_def, n_tot))}$。",
            explanation_en=rf"Sampling with replacement keeps probability constant, giving Binomial $B({k_draw}, {m_def}/{n_tot})$.",
            steps_zh=(
                "第1步（判放回方式）：有放回抽样各次试验相互独立。",
                rf"第2步（定二项分布）：$n={k_draw},\; p={fmt_frac(Fraction(m_def, n_tot))}$。",
                rf"第3步（求期望）：$E(X)=np={fmt_frac(Fraction(k_draw * m_def, n_tot))}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"从 ${n_tot}$ 件产品（其中含 ${m_def}$ 件次品）中不放回地等可能抽取 ${k_draw}$ 件，记其中次品件数为 $X$，则随机变量 $X$ 服从的分布类型是：",
        stem_en=rf"From ${n_tot}$ items (${m_def}$ defective), draw ${k_draw}$ without replacement. What distribution does defect count $X$ follow?",
        correct_zh=r"超几何分布",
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
        misc_codes=(
            "hm_binom_vs_hypergeom_mix",
            "hm_rv_pmf_sum_not_one",
            "hm_mutually_excl_vs_indep",
        ),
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
