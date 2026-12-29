"""Per-KC parameterized STEM templates for ``u_prob``."""

from __future__ import annotations

from fractions import Fraction
import math
import random

from . import KcSpecFn, KcTemplateSpec, fmt_frac, kc_spec


def _up_m1_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((5, 7))
        b = rng.choice((12, 14))
        c = 40 - a - b + 3
        d = 40 - a - b
        e = d - 3
        f = a + b - 3
        answers = (
            rf"$\frac{{{c}}}{{40}}$",
            rf"$\frac{{{f}}}{{40}}$",
            rf"$\frac{{{d}}}{{40}}$",
            rf"$\frac{{{e}}}{{40}}$",
        )
        return kc_spec(
            stem_zh=rf"一组四十份答卷，第一题有 ${a}$ 份答错，第二题有 ${b}$ 份答错，两题都错的有三份。等可能抽一份，两题都对的概率是多少？",
            stem_en=rf"Of forty scripts, ${a}$ miss the first item and ${b}$ miss the second. Three miss both. What is the probability a uniformly chosen script gets both right?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_event_op_demorgan_err", "up_indep_vs_mut_excl", "sign_inversion"),
            explanation_zh=rf"至少错一题的有 ${a}+{b}-3={f}$ 份，取补集得 ${c}$ 份，两题都对的概率为 ${c}/40$。",
            explanation_en=rf"Inclusion and exclusion give ${a}+{b}-3={f}$ scripts with an error. The other ${c}$ have no error, so the probability is ${c}/40$.",
        )
    pa = Fraction(rng.choice([4, 5]), 10)
    pb = Fraction(rng.choice([3, 4]), 10)
    pab = Fraction(1, 10)
    p_union = pa + pb - pab
    return kc_spec(
        stem_zh=f"已知随机事件 $A, B$ 满足 $P(A)={float(pa):g},\\; P(B)={float(pb):g},\\; P(AB)={float(pab):g}$，则并事件概率 $P(A \\cup B)$ 等于：",
        stem_en=f"Given $P(A)={float(pa):g}, P(B)={float(pb):g}, P(AB)={float(pab):g}$, compute $P(A \\cup B)$:",
        correct_zh=f"${float(p_union):g}$",
        correct_en=f"${float(p_union):g}$",
        distractors_zh=[
            f"${float(pa + pb):g}$",
            f"${float(pa + pb + pab):g}$",
            f"${float(1 - p_union):g}$",
        ],
        distractors_en=[
            f"${float(pa + pb):g}$",
            f"${float(pa + pb + pab):g}$",
            f"${float(1 - p_union):g}$",
        ],
        explanation_zh=f"由概率加法（容斥）公式 $P(A\\cup B) = P(A)+P(B)-P(AB) = {float(pa):g}+{float(pb):g}-{float(pab):g} = {float(p_union):g}$。",
        explanation_en=f"$P(A\\cup B) = P(A) + P(B) - P(AB) = {float(p_union):g}$.",
        misc_codes=("up_indep_vs_mut_excl", "sign_inversion", "up_event_op_demorgan_err"),
    )


def _up_m1_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((1, 2, 3, 4, 5))
        b = 3 * a
        c = b + 2
        d = a + 2
        answers = (
            rf"$\frac{{{b}}}{{{c}}}$",
            rf"$\frac{{{a}}}{{{d}}}$",
            rf"$\frac{{{a}}}{{20}}$",
            rf"$\frac{{{b}}}{{80}}$",
        )
        return kc_spec(
            stem_zh=rf"订单中甲店占四分之三，乙店占余下部分。甲、乙的退货率依次为 ${a}/20$ 与 $2/20$。在所有退货中等可能抽一件，它来自甲店的概率是多少？",
            stem_en=rf"Shop A receives three quarters of all orders and B the rest. Their return rates are ${a}/20$ and $2/20$ respectively. What is the probability a randomly selected return came from A?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "up_bayes_base_rate_neglect",
                "up_bayes_inverse_confusion",
                "up_cond_vs_joint_swap",
            ),
            explanation_zh=rf"按八十份订单的比例折算，甲、乙的退货权重分别为 ${b}$ 与二。以总退货权重 ${c}$ 为分母。",
            explanation_en=rf"Per eighty orders the return weights are ${b}$ for A and two for B. Divide the first by their sum ${c}$.",
        )
    p1_n = rng.choice([2, 3, 4])
    p2_n = rng.choice([1, 2])
    if p1_n == p2_n:
        p1_n = 5
    ans = Fraction(p1_n, p1_n + p2_n)
    return kc_spec(
        stem_zh=f"两台同型号机床产量各占一半（各 $1/2$），甲机床次品率为 $0.{p1_n}$，乙机床次品率为 $0.{p2_n}$。现随机抽检一件发现是次品，则它由甲机床生产的概率为：",
        stem_en=f"Machines $M_1, M_2$ each produce half the items with defect rates $0.{p1_n}$ and $0.{p2_n}$. Given an item is defective, what is the probability it came from $M_1$?",
        correct_zh=f"${fmt_frac(ans)}$",
        correct_en=f"${fmt_frac(ans)}$",
        distractors_zh=[
            f"${fmt_frac(Fraction(p2_n, p1_n + p2_n))}$",
            f"${fmt_frac(Fraction(p1_n, 10))}$",
            f"${fmt_frac(Fraction(p1_n + p2_n, 20))}$",
        ],
        distractors_en=[
            f"${fmt_frac(Fraction(p2_n, p1_n + p2_n))}$",
            f"${fmt_frac(Fraction(p1_n, 10))}$",
            f"${fmt_frac(Fraction(p1_n + p2_n, 20))}$",
        ],
        explanation_zh=f"由全概率与贝叶斯公式：$P(M_1\\mid D) = \\frac{{0.5\\times 0.{p1_n}}}{{0.5\\times 0.{p1_n} + 0.5\\times 0.{p2_n}}} = {fmt_frac(ans)}$。",
        explanation_en=f"Bayes' rule gives $\\frac{{0.5(0.{p1_n})}}{{0.5(0.{p1_n})+0.5(0.{p2_n})}} = {fmt_frac(ans)}$.",
        misc_codes=(
            "up_event_op_demorgan_err",
            "up_bayes_inverse_confusion",
            "up_cond_vs_joint_swap",
        ),
    )


def _up_m1_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh=r"在 $[0,1]$ 均匀取点 $U$，事件 $A=\{U=1/2\}, B=\{U\ge1/2\}$。二者有何关系？",
            stem_en=r"Draw $U$ uniformly on $[0,1]$. How are $A=\{U=1/2\}$ and $B=\{U\ge1/2\}$ related?",
            correct_zh="独立但不互斥",
            correct_en="Independent but not disjoint",
            distractors_zh=["互斥但不独立", "既不独立也不互斥", "既独立又互斥"],
            distractors_en=[
                "Disjoint but dependent",
                "Dependent and not disjoint",
                "Independent and disjoint",
            ],
            misc_codes=("up_indep_vs_mut_excl", "converse_confusion", "domain_boundary_omitted"),
            explanation_zh="交集就是 $A$，并非空集，但其概率为零，恰等于两边缘概率之积。",
            explanation_en="Their intersection equals the nonempty event $A$. Its probability is zero and equals the product of the marginal probabilities.",
        )
    return kc_spec(
        stem_zh="设事件 $A, B$ 均满足 $0 < P(A) < 1$ 且 $0 < P(B) < 1$，关于「相互独立」与「互不相容（互斥）」的关系，正确的是：",
        stem_en="For events $A, B$ with $0 < P(A), P(B) < 1$, which statement about independence and mutual exclusivity holds in general?",
        correct_zh="互斥与独立不能同时成立",
        correct_en="They cannot both hold.",
        distractors_zh=[
            "事件互斥则相互独立",
            "事件相互独立则必互不相容",
            "独立与互斥在概率论中是完全等价的同义概念",
        ],
        distractors_en=[
            "Mutually exclusive events are independent",
            "Independent events are mutually exclusive",
            "Independence and mutual exclusivity are equivalent",
        ],
        explanation_zh="互斥意味着 $P(AB)=0$（发生一个时另一个必不发生）；正概率事件独立要求 $P(AB)=P(A)P(B)>0$，矛盾。",
        explanation_en="Positive-probability disjoint events have $P(AB)=0 < P(A)P(B)$, so they are dependent.",
        misc_codes=("up_indep_vs_mut_excl", "up_cond_vs_joint_swap", "up_prob_out_of_bounds"),
    )


def _up_m2_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        k = rng.choice((1, 2, 3))
        n = 16 * k
        a = 4 * k
        b = 3 * k
        answers = (rf"${k}$", rf"${a * a + b}$", rf"${b}$", rf"${a}$")
        return kc_spec(
            stem_zh=rf"独立发送 ${n}$ 个数据包，每包丢失的概率为四分之一。记丢包数为 $X$，求 $E(X)-D(X)$。",
            stem_en=rf"Each of ${n}$ packets is lost independently with probability one quarter. Let $X$ count losses. Find $E(X)-\mathrm{{Var}}(X)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_binom_poisson_param", "up_expect_var_e_x2_err", "formula_misapplied"),
            explanation_zh=rf"二项计数的均值为 ${a}$，方差为 ${a}\cdot3/4={b}$，相减得 ${k}$。",
            explanation_en=rf"The binomial mean is ${a}$ and its variance is ${a}\cdot3/4={b}$. Their difference is ${k}$.",
        )
    n = rng.choice([20, 40, 50])
    p = Fraction(1, 5)
    ex = n * p
    var = n * p * (1 - p)
    return kc_spec(
        stem_zh=f"设随机变量 $X \\sim B({n}, 0.2)$ 服从二项分布，则数学期望 $E(X)$ 与方差 $\\mathrm{{Var}}(X)$ 分别为：",
        stem_en=f"For binomial $X \\sim B({n}, 0.2)$, find $E(X)$ and $\\text{{Var}}(X)$:",
        correct_zh=f"$E(X) = {float(ex):g},\\; \\mathrm{{Var}}(X) = {float(var):g}$",
        correct_en=f"$E(X) = {float(ex):g},\\; \\text{{Var}}(X) = {float(var):g}$",
        distractors_zh=[
            f"$E(X) = {float(ex):g},\\; \\mathrm{{Var}}(X) = {float(ex):g}$",
            f"$E(X) = {float(var):g},\\; \\mathrm{{Var}}(X) = {float(ex):g}$",
            f"$E(X) = {float(ex):g},\\; \\mathrm{{Var}}(X) = {float(n * p * p):g}$",
        ],
        distractors_en=[
            f"$E(X) = {float(ex):g},\\; \\text{{Var}}(X) = {float(ex):g}$",
            f"$E(X) = {float(var):g},\\; \\text{{Var}}(X) = {float(ex):g}$",
            f"$E(X) = {float(ex):g},\\; \\text{{Var}}(X) = {float(n * p * p):g}$",
        ],
        explanation_zh=f"二项分布 $B(n,p)$ 期望 $np={float(ex):g}$、方差 $np(1-p)={n}\\times 0.2\\times 0.8={float(var):g}$。",
        explanation_en=f"For $B(n,p)$, $E(X)=np={float(ex):g}$ and $\\text{{Var}}(X)=np(1-p)={float(var):g}$.",
        misc_codes=("up_binom_poisson_param", "up_pmf_pdf_norm_const", "up_normal_std_var_sd"),
    )


def _up_m2_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$1-e^{-1/4}$", "$1-e^{-7/4}$", "$e^{-1/4}$", "$1-e^{-16}$")
        return kc_spec(
            stem_zh="设等待时间 $X$ 服从均值为八分钟的指数分布，已等待十二分钟仍未到达。接下来两分钟内到达的条件概率是多少？",
            stem_en="A waiting time $X$ is exponential with mean eight minutes. Given no arrival in twelve minutes, find the probability of arrival within the next two minutes.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_exp_memoryless_err", "up_event_op_demorgan_err", "formula_misapplied"),
            explanation_zh="无记忆性给出剩余时间的速率仍为 $1/8$，两分钟内到达的概率为 $1-e^{-2/8}$。",
            explanation_en="The remaining wait is exponential with rate $1/8$ by memorylessness. The probability is $1-e^{-2/8}$.",
        )
    return kc_spec(
        stem_zh="某电子元件寿命 $X$ 服从速率为 $\\lambda>0$ 的指数分布。已知该元件已正常工作了 $100$ 小时，它能继续工作至少 $50$ 小时的条件概率 $P(X > 150 \\mid X > 100)$ 的通式是哪一项？",
        stem_en="With rate $\\lambda>0$, component lifetime $X \\sim \\text{Exp}(\\lambda)$. Given it lasted $100$ hours, give the general formula for the probability it lasts at least $50$ more hours ($P(X>150\\mid X>100)$):",
        correct_zh="$P(X > 50) = e^{-50\\lambda}$",
        correct_en="$P(X > 50) = e^{-50\\lambda}$",
        distractors_zh=[
            "$P(X > 150) = e^{-150\\lambda}$",
            "$P(X > 100) = e^{-100\\lambda}$",
            "$1 - e^{-50\\lambda}$",
        ],
        distractors_en=[
            "$P(X > 150) = e^{-150\\lambda}$",
            "$P(X > 100) = e^{-100\\lambda}$",
            "$1 - e^{-50\\lambda}$",
        ],
        explanation_zh="指数分布具有无记忆性：$P(X > s+t \\mid X > s) = P(X > t)$，剩余寿命分布与已使用时长无关。",
        explanation_en="By the memoryless property of Exponential($\\lambda$), $P(X>150\\mid X>100) = P(X>50) = e^{-50\\lambda}$.",
        misc_codes=("up_exp_memoryless_err", "up_pmf_pdf_norm_const", "up_normal_std_var_sd"),
    )


def _up_m2_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        m = rng.choice((50, 60, 70))
        s = rng.choice((2, 3, 4))
        v = s * s
        a = m - 2 * s
        b = m - 2 * v
        c = m + 2 * s
        d = m - 2
        answers = (rf"${a}$", rf"${b}$", rf"${c}$", rf"${d}$")
        return kc_spec(
            stem_zh=rf"设 $X\sim N({m},{v})$，第二参数为方差。标准化值为 $-2$ 时原观测值是多少？",
            stem_en=rf"Let $X\sim N({m},{v})$ with variance as the second parameter. Which observation has a standardized value of $-2$?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_normal_std_var_sd", "sign_inversion", "formula_misapplied"),
            explanation_zh=rf"标准差是 ${s}$，由 $x={m}-2\cdot{s}$ 得到 ${a}$。",
            explanation_en=rf"The standard deviation is ${s}$. The observation is ${m}-2\cdot{s}={a}$.",
        )
    mu = rng.choice([10, 20, 50])
    sd = rng.choice([2, 3, 4])
    var = sd * sd
    x = mu + 2 * sd
    return kc_spec(
        stem_zh=f"设随机变量 $X \\sim N({mu}, {var})$（第二参数为方差 $\\sigma^2$），观测值 $x={x}$ 对应的标准化数值是多少？",
        stem_en=f"Let $X \\sim N({mu}, {var})$ (second parameter is variance $\\sigma^2$). Standardize $X = {x}$ to $Z$:",
        correct_zh="$2$",
        correct_en="$2$",
        distractors_zh=[
            f"${fmt_frac(Fraction(x - mu, var))}$",
            f"${x - mu}$",
            f"${fmt_frac(Fraction(x - mu, mu))}$",
        ],
        distractors_en=[
            f"${fmt_frac(Fraction(x - mu, var))}$",
            f"${x - mu}$",
            f"${fmt_frac(Fraction(x - mu, mu))}$",
        ],
        explanation_zh=f"标准差 $\\sigma = \\sqrt{{{var}}} = {sd}$，标准化公式 $Z = \\frac{{X - \\mu}}{{\\sigma}} = \\frac{{{x} - {mu}}}{{{sd}}} = 2$（切勿误除方差 $\\sigma^2$）。",
        explanation_en=f"Standard deviation $\\sigma = \\sqrt{{{var}}} = {sd}$, so $Z = ({x}-{mu})/{sd} = 2$.",
        misc_codes=("up_normal_std_var_sd", "formula_misapplied", "up_origin_vs_central_moment"),
    )


def _up_m3_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$1/8$", "$1/16$", "$8$", r"$1/32$")
        return kc_spec(
            stem_zh="在三角形 $0<y<x<4$ 上联合密度恒为 $c$，其余处为零，求 $c$。",
            stem_en="A joint density equals $c$ on $0<y<x<4$ and vanishes elsewhere. Find $c$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "up_joint_pdf_region_lim",
                "up_pmf_pdf_norm_const",
                "up_marginal_int_var_swap",
            ),
            explanation_zh=r"竖切宽度为 $x$，面积为 $\int_0^4x\,dx=8$，密度为面积的倒数。",
            explanation_en="A vertical section has length $x$. Integrate to get area $8$ and take its reciprocal.",
        )
    return kc_spec(
        stem_zh="设二维连续型随机变量 $(X, Y)$ 联合密度为 $f(x, y) = k$（当 $0 < x < 2,\\; 0 < y < 3$ 时），其余为 $0$，则归一化常数 $k$ 等于：",
        stem_en="$(X, Y)$ has constant joint PDF $f(x, y) = k$ on $0<x<2,\\; 0<y<3$ and $0$ elsewhere. Find $k$:",
        correct_zh="$\\frac{1}{6}$",
        correct_en="$\\frac{1}{6}$",
        distractors_zh=["$6$", "$\\frac{1}{5}$", "$\\frac{1}{3}$"],
        distractors_en=["$6$", "$\\frac{1}{5}$", "$\\frac{1}{3}$"],
        explanation_zh="联合密度在全平面积分必须等于 $1$：$\\iint f(x,y)dxdy = k \\times (2\\times 3) = 1 \\implies k = 1/6$。",
        explanation_en="Total integral over the $2\\times 3$ rectangle must equal $1$, so $k = 1/6$.",
        misc_codes=(
            "up_joint_pdf_region_lim",
            "up_marginal_int_var_swap",
            "up_cond_pdf_denom_miss",
        ),
    )


def _up_m3_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$(2-y)/2$", "$y/2$", "$1/2$", "$2-y$")
        return kc_spec(
            stem_zh=r"在 $0<x<2,\;0<y<2-x$ 上按面积均匀取点，求 $0<y<2$ 内的边缘密度 $f_Y(y)$。",
            stem_en=r"Draw a point uniformly by area on $0<x<2,\;0<y<2-x$. Find the marginal density of $Y$ for $0<y<2$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "up_marginal_int_var_swap",
                "up_joint_pdf_region_lim",
                "up_pmf_pdf_norm_const",
            ),
            explanation_zh="总面积为二，水平截线长为 $2-y$，横向积分给出 $(2-y)/2$。",
            explanation_en="The area is two and the horizontal section has length $2-y$. Integrate along this section to obtain $(2-y)/2$.",
        )
    return kc_spec(
        stem_zh="设二维连续型随机变量 $(X, Y)$ 在区域 $D = \\{(x,y) \\mid 0 < x < y < 1\\}$ 上服从均匀分布，则 $X$ 的边缘概率密度 $f_X(x)$ 在 $0 < x < 1$ 内的表达式为：",
        stem_en="$(X, Y)$ is uniform on triangle $0 < x < y < 1$. Find the marginal PDF $f_X(x)$ for $0 < x < 1$:",
        correct_zh="$2(1 - x)$",
        correct_en="$2(1 - x)$",
        distractors_zh=["$2x$", "$1$", "$1 - x$"],
        distractors_en=["$2x$", "$1$", "$1 - x$"],
        explanation_zh="三角形面积为 $1/2$，故联合密度 $f(x,y)=2$；积分 $f_X(x) = \\int_x^1 2\\,dy = 2(1 - x)$。",
        explanation_en="Joint PDF is $2$ on the triangle of area $1/2$, so $f_X(x) = \\int_x^1 2\\,dy = 2(1 - x)$.",
        misc_codes=(
            "up_marginal_int_var_swap",
            "up_joint_pdf_region_lim",
            "up_cond_pdf_denom_miss",
        ),
    )


def _up_m3_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$7$", "$6$", "$5$", f"${fmt_frac(Fraction(20, 3))}$")
        return kc_spec(
            stem_zh=r"设 $X$ 以概率 $1/3$ 取零，以概率 $2/3$ 取三。给定 $E(Y\mid X)=1+X^2$，求 $E(Y)$。",
            stem_en=r"Let $X$ take zero and three with probabilities $1/3$ and $2/3$. Given $E(Y\mid X)=1+X^2$, find $E(Y)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "up_total_expect_var_drop",
                "up_lotus_nonlinear_swap",
                "formula_misapplied",
            ),
            explanation_zh="两个条件均值为一和十，加权得 $1/3+20/3=7$。",
            explanation_en="Weight the two conditional means, one and ten, to get $1/3+20/3=7$.",
        )
    return kc_spec(
        stem_zh="设 $X,Y$ 二阶矩有限，$E(X)\\ne0$。关于条件期望 $E[Y \\mid X]$ 与全期望公式的关系，下列恒等式（当期望存在时）成立的是：",
        stem_en="Let $X,Y$ have finite second moments with $E(X)\\ne0$. Which identity always holds?",
        correct_zh="$E[Y] = E[E[Y \\mid X]]$",
        correct_en="$E[Y] = E[E[Y \\mid X]]$",
        distractors_zh=[
            "$E[Y] = E[Y \\mid X] + E[X]$",
            "$\\mathrm{Var}(Y) = E[\\mathrm{Var}(Y \\mid X)]$",
            "$E[Y \\mid X] = E[Y] / E[X]$",
        ],
        distractors_en=[
            "$E[Y] = E[Y \\mid X] + E[X]$",
            "$\\text{Var}(Y) = E[\\text{Var}(Y \\mid X)]$",
            "$E[Y \\mid X] = E[Y] / E[X]$",
        ],
        explanation_zh="全期望公式 $E[Y] = E[E[Y\\mid X]]$（重期望定理）；方差分解还需加上 $\\mathrm{Var}(E[Y\\mid X])$。",
        explanation_en="Tower property states $E[Y] = E[E[Y\\mid X]]$; total variance includes an extra $\\text{Var}(E[Y\\mid X])$ term.",
        misc_codes=("up_param_vs_stat_confuse", "up_total_expect_var_drop", "formula_misapplied"),
    )


def _up_m4_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3))
        b = rng.choice((5, 7))
        c = a + b
        d = a * b
        answers = (
            rf"${c} e^{{-{c}}}$",
            rf"${d} e^{{-{d}}}$",
            rf"${a} e^{{-{c}}}$",
            rf"$1-e^{{-{c}}}$",
        )
        return kc_spec(
            stem_zh=rf"甲乙两路的每小时来电数相互独立，分别服从参数为 ${a},{b}$ 的泊松分布。两路合计一小时内恰好一次的概率是多少？",
            stem_en=rf"Independent hourly call counts on two lines are Poisson with means ${a},{b}$. Find the probability of exactly one call in total.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "up_binom_poisson_param",
                "up_total_prob_branch_miss",
                "up_event_op_demorgan_err",
            ),
            explanation_zh=rf"两路合计服从参数为 ${a}+{b}={c}$ 的泊松分布，取一次的概率为 ${c} e^{{-{c}}}$。",
            explanation_en=rf"The independent counts add to a Poisson count with mean ${c}$. Its mass at one is ${c} e^{{-{c}}}$.",
        )
    l1 = rng.choice([2, 3])
    l2 = rng.choice([4, 5])
    lsum = l1 + l2
    return kc_spec(
        stem_zh=f"设独立随机变量 $X \\sim P({l1})$ 与 $Y \\sim P({l2})$ 均服从泊松分布，则和 $Z = X + Y$ 的分布及方差 $\\mathrm{{Var}}(Z)$ 分别为：",
        stem_en=f"If independent $X \\sim \\text{{Poisson}}({l1})$ and $Y \\sim \\text{{Poisson}}({l2})$, find the distribution and variance of $Z = X + Y$:",
        correct_zh=f"$P({lsum})$，方差 ${lsum}$",
        correct_en=f"$\\text{{Poisson}}({lsum})$, variance ${lsum}$",
        distractors_zh=[
            f"$P({l1 * l2})$，方差 ${l1 * l2}$",
            f"$P({lsum})$，方差 ${l1 * l1 + l2 * l2}$",
            f"$P({abs(l2 - l1)})$，方差 ${lsum}$",
        ],
        distractors_en=[
            f"$\\text{{Poisson}}({l1 * l2})$, variance ${l1 * l2}$",
            f"$\\text{{Poisson}}({lsum})$, variance ${l1 * l1 + l2 * l2}$",
            f"$\\text{{Poisson}}({abs(l2 - l1)})$, variance ${lsum}$",
        ],
        explanation_zh=f"独立泊松分布具有可加性：$X+Y \\sim P({l1}+{l2}) = P({lsum})$，且泊松分布方差等于参数 ${lsum}$。",
        explanation_en=f"The sum of independent Poisson counts is Poisson. $X+Y \\sim \\text{{Poisson}}({lsum})$, whose variance equals ${lsum}$.",
        misc_codes=("up_binom_poisson_param", "up_conv_z_bounds_err", "up_max_min_cdf_power"),
    )


def _up_m4_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$1-(1-t/2)^3$", "$(t/2)^3$", "$(1-t/2)^3$", "$1-(1-t)^3$")
        return kc_spec(
            stem_zh="三件产品的寿命独立且均服从 $U(0,2)$。最早失效时刻的分布函数在 $0<t<2$ 内是什么？",
            stem_en="Three independent lifetimes are uniform on $(0,2)$. Find the CDF of the first failure time for $0<t<2$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_max_min_cdf_power", "up_event_op_demorgan_err", "formula_misapplied"),
            explanation_zh="最小值大于 $t$ 要求三件都存活，故取 $(1-t/2)^3$ 的补概率。",
            explanation_en="For the minimum to exceed $t$ all three must survive. Take the complement of $(1-t/2)^3$.",
        )
    return kc_spec(
        stem_zh="设 $X_1, X_2$ 相互独立且均服从 $[0, 1]$ 上的均匀分布，令 $M = \\max(X_1, X_2)$，则在 $z \\in [0, 1]$ 上 $M$ 的分布函数 $F_M(z)$ 为：",
        stem_en="Let $X_1, X_2 \\stackrel{\\text{iid}}{\\sim} \\text{Uniform}(0, 1)$ and $M = \\max(X_1, X_2)$. Find CDF $F_M(z)$ for $z \\in [0, 1]$:",
        correct_zh="$z^2$",
        correct_en="$z^2$",
        distractors_zh=["$1 - (1 - z)^2$", "$2z$", "$z$"],
        distractors_en=["$1 - (1 - z)^2$", "$2z$", "$z$"],
        explanation_zh="$\\max(X_1, X_2) \\le z$ 等价于 $X_1 \\le z$ 且 $X_2 \\le z$，由独立性得 $F_M(z) = F_{X_1}(z)F_{X_2}(z) = z^2$。",
        explanation_en="$P(\\max(X_1,X_2) \\le z) = P(X_1\\le z)P(X_2\\le z) = z^2$.",
        misc_codes=("up_max_min_cdf_power", "up_conv_z_bounds_err", "up_uncorr_vs_indep_trap"),
    )


def _up_m4_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="设 $X$ 等可能取 $-1,0,1$，令 $Y=X^2$。计算协方差并判断独立性。",
            stem_en=r"Let $X$ be uniform on $\{-1,0,1\}$ and put $Y=X^2$. Find the covariance and determine independence.",
            correct_zh="协方差为零但不独立",
            correct_en="Zero covariance and dependent",
            distractors_zh=[
                "协方差为零且独立",
                "协方差为 $2/3$ 且不独立",
                "协方差为 $-2/3$ 且不独立",
            ],
            distractors_en=[
                "Zero covariance and independent",
                "Covariance $2/3$ and dependent",
                "Covariance $-2/3$ and dependent",
            ],
            misc_codes=(
                "up_uncorr_vs_indep_trap",
                "up_var_sum_drop_cov",
                "up_expect_prod_nonindep",
            ),
            explanation_zh="对称性给出 $E(X)=E(X^3)=0$。给定 $X=0$ 后，$Y=0$ 的概率从三分之一变为一。",
            explanation_en="Symmetry gives $E(X)=E(X^3)=0$. Given $X=0$, the probability of $Y=0$ changes from one third to one.",
        )
    return kc_spec(
        stem_zh="假定两变量二阶矩有限且方差为正。关于随机变量「不相关（$\\mathrm{Cov}(X,Y)=0$）」与「相互独立」之间的逻辑关系，下列说法正确的是：",
        stem_en="For variables with finite positive variances, which statement connects zero covariance ($\\text{Cov}(X,Y)=0$) and statistical independence?",
        correct_zh="独立必不相关；一般分布不相关未必独立，但二维正态分布不相关等价于独立",
        correct_en="Independence implies zero covariance; converse holds for jointly normal $(X,Y)$ but not in general",
        distractors_zh=[
            "对任何随机变量，不相关都等价于相互独立",
            "二维正态分布不相关时依然可能相互不独立",
            "相互独立时协方差可以不为零",
        ],
        distractors_en=[
            "Zero covariance implies independence for all distributions",
            "Jointly normal uncorrelated variables can still be dependent",
            "Independent variables may have nonzero covariance",
        ],
        explanation_zh="例如 $X\\sim U(-1,1), Y=X^2$ 满足 $\\mathrm{Cov}(X,Y)=0$ 却存在函数依赖。联合正态是保证两者等价的一种条件。",
        explanation_en="For $(X,X^2)$ with $X\\sim U(-1,1)$, $\\text{Cov}=0$ despite functional dependence; joint normality forces equivalence.",
        misc_codes=("up_uncorr_vs_indep_trap", "up_var_sum_drop_cov", "up_conv_z_bounds_err"),
    )


def _up_m5_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = rng.choice((5, 7))
        v = rng.choice((3, 5))
        d = a * a * v
        c = a * v
        f = d + b
        answers = (rf"${v}$", rf"${c}$", rf"${d}$", rf"$\frac{{{f}}}{{{a}^2}}$")
        return kc_spec(
            stem_zh=rf"已知 $D({b}-{a} X)={d}$，求 $D(X)$。",
            stem_en=rf"Given $\mathrm{{Var}}({b}-{a} X)={d}$, find $\mathrm{{Var}}(X)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_var_scale_no_square", "up_expect_var_e_x2_err", "formula_misapplied"),
            explanation_zh=rf"平移抵消，方差按系数的平方缩放。将 ${d}$ 除以 ${a}^2$ 得 ${v}$。",
            explanation_en=rf"Translation has no effect. Divide ${d}$ by the squared coefficient ${a}^2$ to obtain ${v}$.",
        )
    a = rng.choice([2, 3, 4])
    b = rng.choice([5, 7])
    v = rng.choice([2, 3])
    ans = a * a * v
    return kc_spec(
        stem_zh=f"已知随机变量方差 $\\mathrm{{Var}}(X) = {v}$，则线性变换后的方差 $\\mathrm{{Var}}({a}X + {b})$ 等于：",
        stem_en=f"Given $\\text{{Var}}(X) = {v}$, compute $\\text{{Var}}({a}X + {b})$:",
        correct_zh=f"${ans}$",
        correct_en=f"${ans}$",
        distractors_zh=[f"${a * v}$", f"${a * v + b}$", rf"${ans + b * b}$"],
        distractors_en=[f"${a * v}$", f"${a * v + b}$", rf"${ans + b * b}$"],
        explanation_zh=f"常数平移 ${b}$ 不改变离散度、比例系数 ${a}$ 需平方：$\\mathrm{{Var}}({a}X+{b}) = {a}^2\\mathrm{{Var}}(X) = {ans}$。",
        explanation_en=f"$\\text{{Var}}({a}X+{b}) = {a}^2\\text{{Var}}(X) = {ans}$.",
        misc_codes=("up_var_scale_no_square", "up_expect_var_e_x2_err", "up_var_sum_drop_cov"),
    )


def _up_m5_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((4, 5))
        b = rng.choice((6, 8))
        c = rng.choice((1, 2))
        s = 4 * a + b
        v = s + 4 * c
        f = s - 4 * c
        answers = (rf"${v}$", rf"${s}$", rf"${f}$", rf"${s + c}$")
        return kc_spec(
            stem_zh=rf"已知 $D(X)={a},D(Y)={b},\mathrm{{Cov}}(X,Y)=-{c}$，求 $D(2X-Y)$。",
            stem_en=rf"If $\mathrm{{Var}}(X)={a},\mathrm{{Var}}(Y)={b},\mathrm{{Cov}}(X,Y)=-{c}$, find $\mathrm{{Var}}(2X-Y)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_var_sum_drop_cov", "sign_inversion", "up_var_scale_no_square"),
            explanation_zh=rf"交叉项为 $-4\mathrm{{Cov}}(X,Y)$，代入得 $4\cdot {a}+{b}+4\cdot {c}={v}$。",
            explanation_en=rf"The cross term is $-4\mathrm{{Cov}}(X,Y)$. Substitution gives $4\cdot {a}+{b}+4\cdot {c}={v}$.",
        )
    vx = rng.choice([4, 5])
    vy = rng.choice([3, 6])
    cov = rng.choice([1, 2])
    ans = vx + vy - 2 * cov
    return kc_spec(
        stem_zh=f"已知 $\\mathrm{{Var}}(X) = {vx},\\; \\mathrm{{Var}}(Y) = {vy}$，协方差 $\\mathrm{{Cov}}(X, Y) = {cov}$，则 $\\mathrm{{Var}}(X - Y)$ 等于：",
        stem_en=f"Given $\\text{{Var}}(X)={vx}, \\text{{Var}}(Y)={vy}, \\text{{Cov}}(X, Y)={cov}$, compute $\\text{{Var}}(X - Y)$:",
        correct_zh=f"${ans}$",
        correct_en=f"${ans}$",
        distractors_zh=[
            rf"${vx * vx + vy * vy - 2 * cov * cov}$",
            f"${vx + vy + 2 * cov}$",
            f"${vx + vy}$",
        ],
        distractors_en=[
            rf"${vx * vx + vy * vy - 2 * cov * cov}$",
            f"${vx + vy + 2 * cov}$",
            f"${vx + vy}$",
        ],
        explanation_zh=f"方差差公式 $\\mathrm{{Var}}(X-Y) = \\mathrm{{Var}}(X) + \\mathrm{{Var}}(Y) - 2\\mathrm{{Cov}}(X,Y) = {vx} + {vy} - 2\\times {cov} = {ans}$。",
        explanation_en=f"$\\text{{Var}}(X-Y) = \\text{{Var}}(X)+\\text{{Var}}(Y)-2\\text{{Cov}}(X,Y) = {ans}$.",
        misc_codes=("up_var_sum_drop_cov", "up_var_scale_no_square", "up_expect_var_e_x2_err"),
    )


def _up_m5_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        s = rng.choice((2, 5))
        h = 3 * s
        answers = ("$8/9$", "$1/9$", "$2/3$", "$1/3$")
        return kc_spec(
            stem_zh=rf"已知 $D(X)={s}^2$。用切比雪夫不等式求 $P(|X-E(X)|<{h})$ 能保证的最大下界。",
            stem_en=rf"Let $\mathrm{{Var}}(X)={s}^2$. What is the largest lower bound on $P(|X-E(X)|<{h})$ guaranteed by Chebyshev's inequality?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_chebyshev_bound_dir", "up_var_scale_no_square", "sign_inversion"),
            explanation_zh=rf"补事件含两个端点，概率至多为 ${s}^2/{h}^2=1/9$，所以中心概率至少为 $8/9$。",
            explanation_en=rf"The complement includes both endpoints. Its probability is at most ${s}^2/{h}^2=1/9$, giving a central probability of at least $8/9$.",
        )
    sd = rng.choice([3, 5])
    eps = 2 * sd
    return kc_spec(
        stem_zh=f"已知随机变量 $X$ 的方差 $\\mathrm{{Var}}(X) = {sd * sd}$，切比雪夫不等式直接给出概率 $P(|X - E(X)| \\ge {eps})$ 的哪个最紧上界？",
        stem_en=f"If $\\text{{Var}}(X) = {sd * sd}$, what is the tightest direct Chebyshev upper bound for $P(|X - E(X)| \\ge {eps})$?",
        correct_zh="$1/4$",
        correct_en="$1/4$",
        distractors_zh=[f"$1/{4 * sd}$", "$3/4$", f"${fmt_frac(Fraction(1, 16))}$"],
        distractors_en=[f"$1/{4 * sd}$", "$3/4$", f"${fmt_frac(Fraction(1, 16))}$"],
        explanation_zh=f"切比雪夫不等式：$P(|X-\\mu|\\ge \\varepsilon) \\le \\frac{{\\sigma^2}}{{\\varepsilon^2}} = \\frac{{{sd}^2}}{{{eps}^2}} = \\frac{{1}}{{4}}$。",
        explanation_en=f"Chebyshev gives $P(|X-\\mu|\\ge {eps}) \\le \\frac{{\\sigma^2}}{{\\varepsilon^2}} = \\frac{{{sd * sd}}}{{{eps * eps}}} = \\frac{{1}}{{4}}$.",
        misc_codes=("up_chebyshev_bound_dir", "up_expect_var_e_x2_err", "up_var_scale_no_square"),
    )


def _up_m6_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="独立同分布变量 $X_i$ 的均值为六，方差为正无穷。辛钦大数定律对样本均值给出什么结论？",
            stem_en="The i.i.d. variables $X_i$ have mean six and infinite variance. What does Khinchin's law of large numbers imply about their average?",
            correct_zh="依概率趋于六",
            correct_en="It converges in probability to six",
            distractors_zh=[
                "因方差无穷而不能应用该定律",
                "依分布趋于标准正态分布",
                "超过某个固定样本量后恒为六",
            ],
            distractors_en=[
                "Infinite variance makes the law inapplicable",
                "It converges in distribution to the standard normal",
                "It equals six for every sample size past a fixed threshold",
            ],
            misc_codes=("up_clt_finite_var_cond", "up_lln_vs_clt_confuse", "up_conv_prob_vs_sure"),
            explanation_zh="有限均值已满足可积性要求，即使二阶矩发散，样本均值仍依概率收敛。",
            explanation_en="Finite mean suffices for integrability. The average converges in probability even though its second moment is infinite.",
        )
    return kc_spec(
        stem_zh="辛钦大数定律揭示了独立同分布随机变量序列（有限均值 $\\mu$）的算术平均值 $\\bar{X}_n = \\frac{1}{n}\\sum_{i=1}^n X_i$ 在 $n\\to\\infty$ 时必然满足哪项结论？",
        stem_en="Khinchin's Law of Large Numbers states that for i.i.d. $X_i$ with finite mean $\\mu$, $\\bar{X}_n$ has which guaranteed property?",
        correct_zh="依概率收敛于期望 $\\mu$",
        correct_en="In probability to $\\mu$ ($\\bar{X}_n \\xrightarrow{P} \\mu$)",
        distractors_zh=[
            "依分布收敛于标准正态分布 $N(0, 1)$",
            "对于任意有限样本量 $n$ 严格等于 $\\mu$",
            "依概率收敛于总体方差 $\\sigma^2$",
        ],
        distractors_en=[
            "In distribution to standard normal $N(0, 1)$",
            "Exactly equal to $\\mu$ for any finite $n$",
            "In probability to the population variance $\\sigma^2$",
        ],
        explanation_zh="大数定律刻画样本均值依概率收敛于期望 $\\mu$。若另有有限正方差，经典中心极限定理才适用于通常的标准化均值。",
        explanation_en="LLN establishes convergence in probability of $\\bar{X}_n$ to $\\mu$. With finite positive variance the classical CLT also gives asymptotic normality after standardization.",
        misc_codes=("up_chebyshev_bound_dir", "up_clt_sqrt_n_scale_err", "up_prob_out_of_bounds"),
    )


def _up_m6_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        m = rng.choice((3, 5))
        s = rng.choice((2, 4))
        h = rng.choice((5, 7))
        n = h * h
        v = s * s
        a = m * n
        b = a - 2 * h * s
        c = -2 * h
        d = fmt_frac(Fraction(-2, s))
        answers = ("$-2$", rf"${c}$", rf"${d}$", "$2$")
        return kc_spec(
            stem_zh=rf"独立同分布观测的均值为 ${m}$，方差为 ${v}$。${n}$ 项的和为 ${b}$。为作正态近似，将这个和标准化后得多少？",
            stem_en=rf"Independent identically distributed observations have mean ${m}$ and variance ${v}$. Their sum over ${n}$ observations is ${b}$. Standardize the sum for a normal approximation.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_clt_sqrt_n_scale_err", "up_normal_std_var_sd", "sign_inversion"),
            explanation_zh=rf"和的均值为 ${a}$，标准差为 ${h}\cdot {s}$。先减均值再除以这个标准差，得 $-2$。",
            explanation_en=rf"The sum has mean ${a}$ and standard deviation ${h}\cdot {s}$. Subtract the mean and divide by this standard deviation to get $-2$.",
        )
    mu = rng.choice([50, 60])
    sd = rng.choice([3, 5])
    n = rng.choice([16, 36])
    se = Fraction(sd, int(math.isqrt(n)))
    return kc_spec(
        stem_zh=f"设独立同分布样本均值 $\\bar{{X}}$ 来自均值为 $\\mu={mu}$、标准差为 $\\sigma={sd}$ 的总体，样本容量 $n={n}$，若用中心极限定理作正态近似，应代入的样本均值精确方差是多少？",
        stem_en=f"Sample mean $\\bar{{X}}$ comes from $n={n}$ i.i.d. draws with mean $\\mu={mu}$ and $\\sigma={sd}$. For a CLT approximation, what is the exact variance of $\\bar{{X}}$?",
        correct_zh=f"${fmt_frac(se * se)}$",
        correct_en=f"${fmt_frac(se * se)}$",
        distractors_zh=[f"${sd * sd}$", f"${fmt_frac(Fraction(sd, n))}$", f"${fmt_frac(se)}$"],
        distractors_en=[f"${sd * sd}$", f"${fmt_frac(Fraction(sd, n))}$", f"${fmt_frac(se)}$"],
        explanation_zh=f"方差由独立性精确得到，正态近似的精度另取决于总体与样本量。样本均值方差为 $\\mathrm{{Var}}(\\bar{{X}}) = \\frac{{\\sigma^2}}{{n}} = \\frac{{{sd}^2}}{{{n}}} = {fmt_frac(se * se)}$。",
        explanation_en=f"Independence gives the exact variance, even when a normal approximation is poor. $\\text{{Var}}(\\bar{{X}}) = \\sigma^2/n = {sd}^2/{n} = {fmt_frac(se * se)}$.",
        misc_codes=("up_clt_sqrt_n_scale_err", "up_normal_std_var_sd", "up_prob_out_of_bounds"),
    )


def _up_m7_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((11, 17, 23))
        d = n - 1
        a = n - 2
        answers = (rf"${n}$", rf"${d}$", rf"${a}$", rf"${n * n}$")
        return kc_spec(
            stem_zh=rf"已知总体均值 $\mu$，总体方差有限且为正。独立同分布抽取 ${n}$ 个观测。将 $\sum_i(X_i-\mu)^2$ 除以哪个数得到方差的无偏估计？",
            stem_en=rf"The population mean $\mu$ is known and the variance is finite and positive. For ${n}$ i.i.d. observations, which divisor makes $\sum_i(X_i-\mu)^2$ an unbiased estimator of the variance?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_sample_var_n_vs_n1", "up_chi2_t_f_dof_err", "up_expect_var_e_x2_err"),
            explanation_zh=rf"每个平方项的期望都等于总体方差，没有从样本拟合均值。应除以项数 ${n}$。",
            explanation_en=rf"Each squared deviation has expectation equal to the variance. The mean was not fitted, so divide by the number of terms ${n}$.",
        )
    n = rng.choice([10, 16, 25])
    return kc_spec(
        stem_zh=f"从方差有限且为正的总体独立抽取容量为 $n = {n}$ 的样本计算无偏样本方差 $S^2$ 时，离差平方和 $\\sum_{{i=1}}^{{{n}}} (X_i - \\bar{{X}})^2$ 应当除以：",
        stem_en=f"Assume finite positive population variance. For an i.i.d. sample of size $n = {n}$, unbiased sample variance $S^2$ divides $\\sum (X_i - \\bar{{X}})^2$ by:",
        correct_zh=f"${n - 1}$",
        correct_en=f"${n - 1}$",
        distractors_zh=[f"${n}$", f"${n + 1}$", rf"${(n - 1) ** 2}$"],
        distractors_en=[f"${n}$", f"${n + 1}$", rf"${(n - 1) ** 2}$"],
        explanation_zh=f"用样本均值 $\\bar{{X}}$ 替代总体均值 $\\mu$ 消耗了 $1$ 个自由度，故分母须为 $n - 1 = {n - 1}$ 才满足 $E[S^2] = \\sigma^2$。",
        explanation_en=f"Estimating $\\mu$ with $\\bar{{X}}$ consumes $1$ degree of freedom, requiring $n - 1 = {n - 1}$ for unbiasedness.",
        misc_codes=("up_sample_var_n_vs_n1", "up_expect_var_e_x2_err", "up_chi2_t_f_dof_err"),
    )


def _up_m7_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((4, 9, 12))
        d = 8 * n
        c = 2 * n
        answers = (rf"${d}$", rf"${c}$", rf"${16 * n * n}$", rf"${4 * n * (n + 2)}$")
        return kc_spec(
            stem_zh=rf"令 $Z_1,\ldots,Z_{{{n}}}$ 为独立标准正态变量。求 $D(2\sum_i Z_i^2)$。",
            stem_en=rf"Let $Z_1,\ldots,Z_{{{n}}}$ be independent standard normal variables. Find $\mathrm{{Var}}(2\sum_i Z_i^2)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_chi2_t_f_dof_err", "up_var_scale_no_square", "up_expect_var_e_x2_err"),
            explanation_zh=rf"平方和的方差是 $2\cdot {n}={c}$，再乘二的平方得 ${d}$。",
            explanation_en=rf"The sum of squares has variance ${c}$. Multiplication by two scales variance by four to ${d}$.",
        )
    n = rng.choice([5, 8, 10])
    return kc_spec(
        stem_zh=f"设随机变量 $Y \\sim \\chi^2({n})$（自由度为 ${n}$ 的卡方分布），则 $Y$ 的数学期望 $E(Y)$ 与方差 $\\mathrm{{Var}}(Y)$ 分别是：",
        stem_en=f"If $Y \\sim \\chi^2({n})$, find $E(Y)$ and $\\text{{Var}}(Y)$:",
        correct_zh=f"$E(Y) = {n},\\; \\mathrm{{Var}}(Y) = {2 * n}$",
        correct_en=f"$E(Y) = {n},\\; \\text{{Var}}(Y) = {2 * n}$",
        distractors_zh=[
            f"$E(Y) = {n},\\; \\mathrm{{Var}}(Y) = {n}$",
            f"$E(Y) = {2 * n},\\; \\mathrm{{Var}}(Y) = {n}$",
            f"$E(Y) = 0,\\; \\mathrm{{Var}}(Y) = {n}$",
        ],
        distractors_en=[
            f"$E(Y) = {n},\\; \\text{{Var}}(Y) = {n}$",
            f"$E(Y) = {2 * n},\\; \\text{{Var}}(Y) = {n}$",
            f"$E(Y) = 0,\\; \\text{{Var}}(Y) = {n}$",
        ],
        explanation_zh=f"$\\chi^2(n)$ 是 $n$ 个独立标准正态平方和，其期望为自由度 $n={n}$，方差为 $2n={2 * n}$。",
        explanation_en=f"For $\\chi^2(n)$, mean is $n={n}$ and variance is $2n={2 * n}$.",
        misc_codes=("up_chi2_t_f_dof_err", "up_sample_var_n_vs_n1", "up_prob_out_of_bounds"),
    )


def _up_m7_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((5, 9))
        b = rng.choice((12, 16))
        c = a - 1
        d = b - 1
        answers = (rf"$F({b},{a})$", rf"$F({a},{b})$", rf"$F({d},{c})$", rf"$t({a})$")
        return kc_spec(
            stem_zh=rf"令 $U,V$ 独立，依次服从 $\chi^2({a}),\chi^2({b})$。${a} V/({b} U)$ 服从什么分布？",
            stem_en=rf"Let independent $U,V$ have laws $\chi^2({a}),\chi^2({b})$ respectively. Find the law of ${a} V/({b} U)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_chi2_t_f_dof_err", "up_sample_var_n_vs_n1", "up_t_dist_indep_req"),
            explanation_zh=rf"写成 $(V/{b})/(U/{a})$，已标准化的分子对应第一个自由度 ${b}$。",
            explanation_en=rf"Rewrite as $(V/{b})/(U/{a})$. The standardized numerator supplies the first degree of freedom ${b}$.",
        )
    m = rng.choice([4, 6])
    n = rng.choice([8, 10])
    return kc_spec(
        stem_zh=f"若随机变量 $F \\sim F({m}, {n})$，则倒数随机变量 $1/F$ 所服从的分布是：",
        stem_en=f"If $F \\sim F({m}, {n})$, what distribution does $1/F$ follow?",
        correct_zh=f"$F({n}, {m})$",
        correct_en=f"$F({n}, {m})$",
        distractors_zh=[f"$F({m}, {n})$", f"$t({n - m})$", f"$\\chi^2({m + n})$"],
        distractors_en=[f"$F({m}, {n})$", f"$t({n - m})$", f"$\\chi^2({m + n})$"],
        explanation_zh=f"由 $F$ 分布比值定义，分子分母互换即自由度对调，故 $1/F \\sim F({n}, {m})$。",
        explanation_en=f"Inverting an $F({m},{n})$ ratio swaps numerator and denominator degrees of freedom to $F({n},{m})$.",
        misc_codes=("up_chi2_t_f_dof_err", "up_sample_var_n_vs_n1", "up_prob_out_of_bounds"),
    )


def _up_m7_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((7, 10, 14))
        m = n - 1
        answers = (rf"$\chi^2({n})$", rf"$\chi^2({m})$", rf"$t({m})$", "$N(0,1)$")
        return kc_spec(
            stem_zh=rf"从均值已知为二、方差为 $\sigma^2>0$ 的正态总体独立抽样 ${n}$ 次。$\sum_i(X_i-2)^2/\sigma^2$ 服从哪一分布？",
            stem_en=rf"Take ${n}$ independent observations from a normal population with known mean two and variance $\sigma^2>0$. Find the law of $\sum_i(X_i-2)^2/\sigma^2$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_sample_var_n_vs_n1", "up_chi2_t_f_dof_err", "up_chi2_std_norm_req"),
            explanation_zh=rf"每项都以真均值中心化，得到 ${n}$ 个独立标准正态变量的平方和。",
            explanation_en=rf"Centering at the true mean gives a sum of ${n}$ independent squared standard normal variables.",
        )
    n = rng.choice([8, 12, 16])
    return kc_spec(
        stem_zh=f"设 $X_1,\\dots,X_{{{n}}}$ 为来自正态总体 $N(\\mu, \\sigma^2)$ 的简单随机样本，$\\sigma>0$。$S^2$ 为无偏样本方差，则枢轴量 $\\frac{{({n}-1)S^2}}{{\\sigma^2}}$ 服从：",
        stem_en=f"Let $X_1,\\dots,X_{{{n}}} \\stackrel{{\\text{{iid}}}}{{\\sim}} N(\\mu, \\sigma^2)$. Assume $\\sigma>0$ and let $S^2$ be the unbiased sample variance. What distribution does $\\frac{{({n}-1)S^2}}{{\\sigma^2}}$ follow?",
        correct_zh=f"$\\chi^2({n - 1})$ 分布",
        correct_en=f"$\\chi^2({n - 1})$",
        distractors_zh=[f"$\\chi^2({n})$ 分布", f"$t({n - 1})$ 分布", "$N(0, 1)$ 分布"],
        distractors_en=[f"$\\chi^2({n})$", f"$t({n - 1})$", "$N(0, 1)$"],
        explanation_zh=f"正态总体抽样定理：$\\frac{{(n-1)S^2}}{{\\sigma^2}} \\sim \\chi^2(n-1) = \\chi^2({n - 1})$，且 $\\bar{{X}}$ 与 $S^2$ 相互独立。",
        explanation_en=f"By Cochran's theorem, $(n-1)S^2/\\sigma^2 \\sim \\chi^2({n - 1})$.",
        misc_codes=("up_chi2_t_f_dof_err", "up_clt_sqrt_n_scale_err", "up_sample_var_n_vs_n1"),
    )


def _up_m8_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = (r"$\ln 4$", "$1/4$", r"$-\ln 4$", r"$\ln(4/3)$")
        return kc_spec(
            stem_zh=r"独立观测的泊松计数均值为 $\lambda>0$。若只记录每次是否出现零次，观察到零次的频率为 $1/4$。用零次指示变量的一阶矩估计 $\lambda$。",
            stem_en=r"Independent Poisson counts have mean $\lambda>0$. Only the indicator of a zero count is recorded. Its sample mean is $1/4$. Match its first moment to estimate $\lambda$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_mom_sample_moment_err", "up_mle_log_deriv_miss", "formula_misapplied"),
            explanation_zh=r"指示变量的期望为 $e^{-\lambda}$。令它等于 $1/4$ 得 $\hat\lambda=\ln4$。",
            explanation_en=r"The expectation of the indicator is $e^{-\lambda}$. Equate it to $1/4$ and solve to get $\ln4$.",
        )
    return kc_spec(
        stem_zh="设总体 $X$ 服从参数为 $\\lambda > 0$ 的泊松分布 $P(\\lambda)$（已知 $E(X)=\\lambda$），独立样本量至少为二，$S^2$ 为无偏样本方差，样本均值为 $\\bar{X}$，则 $\\lambda$ 的一阶矩估计公式是哪项（不限制估计结果为正）？",
        stem_en="For an i.i.d. sample from $\\text{Poisson}(\\lambda)$ with sample mean $\\bar{X}$, let $S^2$ be the unbiased sample variance for at least two observations. Which formula gives the first-moment estimate of the rate without enforcing positivity of $\\hat{\\lambda}$?",
        correct_zh="$\\hat{\\lambda} = \\bar{X}$",
        correct_en="$\\hat{\\lambda} = \\bar{X}$",
        distractors_zh=[
            "$\\hat{\\lambda} = 1/\\bar{X}$",
            "$\\hat{\\lambda} = \\bar{X}^2$",
            "$\\hat{\\lambda} = S^2 / \\bar{X}$",
        ],
        distractors_en=[
            "$\\hat{\\lambda} = 1/\\bar{X}$",
            "$\\hat{\\lambda} = \\bar{X}^2$",
            "$\\hat{\\lambda} = S^2 / \\bar{X}$",
        ],
        explanation_zh="令一阶总体矩 $E(X)=\\lambda$ 等于一阶样本矩 $\\bar{X}$，直接解得 $\\hat{\\lambda} = \\bar{X}$。",
        explanation_en="Equating first population moment $E(X)=\\lambda$ to sample mean $\\bar{X}$ gives $\\hat{\\lambda}=\\bar{X}$.",
        misc_codes=(
            "up_mom_sample_moment_err",
            "up_origin_vs_central_moment",
            "formula_misapplied",
        ),
    )


def _up_m8_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$2$", "$7$", "$0$", f"${fmt_frac(Fraction(9, 2))}$")
        return kc_spec(
            stem_zh=r"总体在 $[\theta,10]$ 上均匀，两个端点也取常密度。独立观测为二、六、七，求未知下界 $\theta<10$ 的极大似然估计。",
            stem_en=r"The density is uniform on $[\theta,10]$, including both endpoints. For independent observations two, six and seven, find the MLE of the unknown lower endpoint $\theta<10$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "up_rv_func_support_drop",
                "up_mom_vs_mle_confuse",
                "up_mle_log_deriv_miss",
            ),
            explanation_zh=r"可行域要求 $\theta\le2$，在此域上 $(10-\theta)^{-3}$ 严格递增，最大点为二。",
            explanation_en=r"The data require $\theta\le2$. On this domain $(10-\theta)^{-3}$ increases strictly, so the maximum is at two.",
        )
    return kc_spec(
        stem_zh="设总体 $X \\sim U(0, \\theta)$（均匀分布，$\\theta > 0$ 未知），取右端点密度为 $1/\\theta$。独立抽得至少两个正观测 $x_1, \\dots, x_n$，则未知参数 $\\theta$ 的极大似然估计通式是哪项？",
        stem_en="For an i.i.d. sample of at least two positive observations $x_1, \\dots, x_n$ from $\\text{Uniform}(0, \\theta)$, take the density at the upper endpoint as $1/\\theta$. Find the general formula for the MLE $\\hat{\\theta}_{\\text{MLE}}$:",
        correct_zh="$\\max(x_1, \\dots, x_n)$",
        correct_en="$\\max(x_1, \\dots, x_n)$",
        distractors_zh=["$2\\bar{x}$", "$\\bar{x}$", "$\\min(x_1, \\dots, x_n)$"],
        distractors_en=["$2\\bar{x}$", "$\\bar{x}$", "$\\min(x_1, \\dots, x_n)$"],
        explanation_zh="似然函数 $L(\\theta)=\\theta^{-n}\\mathbf{1}_{\\theta \\ge \\max x_i}$ 在 $\\theta \\ge \\max x_i$ 上单调递减，故在边界 $\\hat{\\theta}=\\max(x_1,\\dots,x_n)$ 取极大值。",
        explanation_en="$L(\\theta)=\\theta^{-n}$ for $\\theta \\ge \\max x_i$ decreases with $\\theta$, so it is maximized at $\\hat{\\theta}=\\max x_i$.",
        misc_codes=("up_mom_vs_mle_confuse", "up_mle_log_deriv_miss", "up_rv_func_support_drop"),
    )


def _up_m8_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$4/13$", "$9/13$", "$1/2$", "$2/5$")
        return kc_spec(
            stem_zh="同一参数的两个无偏估计量 $A,B$ 相互独立，方差分别为九和四。在 $wA+(1-w)B$ 中，哪一个 $w$ 使方差最小？",
            stem_en="Independent unbiased estimators $A,B$ of the same parameter have variances nine and four. Which $w$ minimizes the variance of $wA+(1-w)B$?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "up_unbiased_lin_comb_sum1",
                "up_var_sum_drop_cov",
                "up_expect_var_e_x2_err",
            ),
            explanation_zh="组合仍无偏。方差 $9w^2+4(1-w)^2$ 对 $w$ 求导得 $26w-8$，二阶导为正。",
            explanation_en="The combination remains unbiased. Its variance $9w^2+4(1-w)^2$ has derivative $26w-8$ and positive second derivative.",
        )
    return kc_spec(
        stem_zh="设 $\\hat{\\theta}_1$ 和 $\\hat{\\theta}_2$ 都是未知参数 $\\theta$ 的无偏估计量，若对所有允许的参数值及样本量，方差有限且满足 $\\mathrm{Var}(\\hat{\\theta}_1) < \\mathrm{Var}(\\hat{\\theta}_2)$，则称：",
        stem_en="If $\\hat{\\theta}_1$ and $\\hat{\\theta}_2$ are both unbiased for $\\theta$ and for every admissible parameter and sample size their finite variances satisfy $\\text{Var}(\\hat{\\theta}_1) < \\text{Var}(\\hat{\\theta}_2)$, then $\\hat{\\theta}_1$ is:",
        correct_zh="$\\hat{\\theta}_1$ 比 $\\hat{\\theta}_2$ 更有效",
        correct_en="More efficient than $\\hat{\\theta}_2$",
        distractors_zh=[
            "$\\hat{\\theta}_1$ 是有偏估计但相合性更强",
            "$\\hat{\\theta}_2$ 比 $\\hat{\\theta}_1$ 更有效",
            "两者无偏故精度完全等价",
        ],
        distractors_en=[
            "Biased but more consistent",
            "Less efficient than $\\hat{\\theta}_2$",
            "Equally precise since both are unbiased",
        ],
        explanation_zh="评价点估计量三大标准：无偏性（期望等于真值）、有效性（同为无偏时方差更小者更优）、相合性（依概率收敛于真值）。",
        explanation_en="Among unbiased estimators, smaller variance defines higher efficiency.",
        misc_codes=("up_consistency_vs_unbiased", "sign_inversion", "formula_misapplied"),
    )


def _up_m8_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$t_{0.05}(13)$", "$t_{0.05}(14)$", "$t_{0.10}(13)$", "$z_{0.05}$")
        return kc_spec(
            stem_zh=r"从方差未知且为正的正态总体独立抽样十四次。构造均值的双侧等尾 $90\%$ 学生区间，记下标为上侧概率。半宽中的临界值是什么？",
            stem_en=r"For fourteen independent normal observations with unknown positive variance, form the equal-tailed two-sided $90\%$ Student interval for the mean. With upper-tail subscripts, which critical value enters its half-width?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "up_chi2_t_f_dof_err",
                "up_ci_one_sided_alpha_half",
                "up_ci_known_vs_unknown_s",
            ),
            explanation_zh="用样本均值中心化后残差自由度为十三。两尾各占 $0.05$，故查 $t_{0.05}(13)$。",
            explanation_en="Centering at the sample mean leaves thirteen residual degrees of freedom. Each tail has probability $0.05$.",
        )
    return kc_spec(
        stem_zh="对正态总体 $N(\\mu, \\sigma^2)$（其中总体方差 $\\sigma^2$ 为正且未知，独立抽样 $n\\ge2$ 次）构建均值 $\\mu$ 的 $95\\%$ 置信区间时，用样本标准差将均值学生化，所得枢轴量服从什么分布？",
        stem_en="When constructing a $95\\%$ confidence interval for $\\mu$ of $N(\\mu, \\sigma^2)$ with unknown positive $\\sigma^2$, which distribution does the usual studentized mean follow for $n\\ge2$ independent observations?",
        correct_zh="自由度为 $n - 1$ 的 $t$ 分布（$t_{n-1}$）",
        correct_en="$t$-distribution with $n - 1$ degrees of freedom",
        distractors_zh=[
            "标准正态分布 $N(0, 1)$",
            "自由度为 $n$ 的卡方分布 $\\chi^2(n)$",
            "自由度为 $n$ 的 $t$ 分布（$t_n$）",
        ],
        distractors_en=[
            "Standard normal $N(0, 1)$",
            "Chi-square $\\chi^2(n)$ distribution",
            "$t$-distribution with $n$ degrees of freedom",
        ],
        explanation_zh="方差未知时用样本标准差 $S$ 替代 $\\sigma$，枢轴量 $\\frac{\\bar{X}-\\mu}{S/\\sqrt{n}} \\sim t(n - 1)$。",
        explanation_en="Replacing unknown $\\sigma$ with $S$ yields $(\\bar{X}-\\mu)/(S/\\sqrt{n}) \\sim t(n-1)$.",
        misc_codes=("up_ci_known_vs_unknown_s", "up_normal_std_var_sd", "up_chi2_t_f_dof_err"),
    )


def _up_m9_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((7, 9))
        return kc_spec(
            stem_zh=rf"预先规定显著性水平 $0.05$。检验给出 $p=0.0{a}$，应该如何报告？",
            stem_en=rf"The significance level was set at $0.05$. How should a test result of $p=0.0{a}$ be reported?",
            correct_zh="未能拒绝原假设",
            correct_en="Fail to reject the null",
            distractors_zh=[
                "已达到拒绝原假设的标准",
                rf"原假设为真的概率是 $0.0{a}$",
                "已证明原假设为真",
            ],
            distractors_en=[
                "Reject the null at the specified level",
                rf"The null has probability $0.0{a}$ of being true",
                "The null is proved true",
            ],
            misc_codes=(
                "up_pval_reject_inverted",
                "up_pval_as_prob_h0_true",
                "up_accept_h0_proves_true",
            ),
            explanation_zh=rf"$0.0{a}>0.05$，证据不足以拒绝原假设，也没有证明它成立。",
            explanation_en=rf"Since $0.0{a}>0.05$, the evidence is insufficient to reject the null. This does not establish its truth.",
        )
    alpha = rng.choice([0.05, 0.01])
    p_val = 0.004 if alpha == 0.01 else 0.021
    return kc_spec(
        stem_zh=f"在某显著性水平 $\\alpha = {alpha}$ 的假设检验中，算得检验的 $p$ 值为 $p = {p_val}$，则统计决策结论应为：",
        stem_en=f"In a hypothesis test at significance level $\\alpha = {alpha}$, the observed $p$-value is $p = {p_val}$. Decision:",
        correct_zh=f"因为 $p \\le \\alpha$，在水平 $\\alpha={alpha}$ 下拒绝原假设 $H_0$",
        correct_en=f"Reject $H_0$ at $\\alpha={alpha}$ because $p \\le \\alpha$",
        distractors_zh=[
            "因为 $p < \\alpha$，接受原假设 $H_0$ 并拒绝 $H_1$",
            f"因为 $p$ 值很小，证明 $H_0$ 为真的概率是 ${p_val}$",
            "既然显著，就能断定效应在实际应用中很大",
        ],
        distractors_en=[
            "Accept $H_0$ because $p < \\alpha$",
            f"Conclude $P(H_0\\text{{ is true}}) = {p_val}$",
            "A significant result guarantees a large practical effect",
        ],
        explanation_zh="$p$ 值是在 $H_0$ 成立前提下出现至少与当前观测同样极端结果的概率；当 $p \\le \\alpha$ 时拒绝原假设 $H_0$。",
        explanation_en=f"When $p = {p_val} \\le \\alpha = {alpha}$, the tail probability under $H_0$ is below the threshold. Reject $H_0$.",
        misc_codes=("up_pval_reject_inverted", "up_pval_as_prob_h0_true", "converse_confusion"),
    )


def _up_m9_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$(0.04,0.15)$", "$(0.15,0.04)$", "$(0.96,0.15)$", "$(0.04,0.85)$")
        return kc_spec(
            stem_zh="某规则在原假设下以 $0.04$ 的概率拒绝，在给定的备择真值下以 $0.85$ 的概率拒绝。两类错误的概率依次是多少？",
            stem_en="A rule rejects with probability $0.04$ under the null and $0.85$ at a specified alternative. Give the probabilities of Type I and Type II errors in that order.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "up_type1_alpha_type2_beta",
                "up_pval_reject_inverted",
                "up_power_beta_shift_dir",
            ),
            explanation_zh="第一类错误是在原假设下拒绝，第二类是在备择下未拒绝，后者的概率为 $1-0.85=0.15$。",
            explanation_en="The first is a rejection under the null. The second is a failure to reject under the alternative and has probability $1-0.85=0.15$.",
        )
    return kc_spec(
        stem_zh="在假设检验中，第一类错误（$\\alpha$ 错误，“弃真”）与第二类错误（$\\beta$ 错误，“存伪”）的正确定义分别是：",
        stem_en="In hypothesis testing, Type I error ($\\alpha$) and Type II error ($\\beta$) correspond respectively to:",
        correct_zh="$\\alpha$ 为原假设 $H_0$ 为真却被拒绝；$\\beta$ 为 $H_0$ 为假却未被拒绝",
        correct_en="$\\alpha$: rejecting a true $H_0$; $\\beta$: failing to reject a false $H_0$",
        distractors_zh=[
            "$\\alpha$ 为 $H_0$ 为假却被接受；$\\beta$ 为 $H_0$ 为真却被拒绝",
            "样本量不变时，收紧拒绝域会同时降低弃真与存伪的概率",
            "显著性水平 $\\alpha$ 等于“接受备择假设时出错的绝对后验概率”",
        ],
        distractors_en=[
            "$\\alpha$: accepting false $H_0$; $\\beta$: rejecting true $H_0$",
            "At fixed sample size, narrowing the rejection region reduces both error probabilities",
            "$\\alpha$ is the posterior probability that $H_0$ is true",
        ],
        explanation_zh="第一类错误是“弃真”（$H_0$ 真而拒绝 $H_0$），概率不超过显著性水平 $\\alpha$；第二类错误是“存伪”（$H_0$ 假而未拒绝）。",
        explanation_en="Type I error is a false positive (rejecting true $H_0$); Type II error is a false negative (failing to reject false $H_0$).",
        misc_codes=(
            "up_type1_alpha_type2_beta",
            "up_power_beta_shift_dir",
            "up_pval_as_prob_h0_true",
        ),
    )


def _up_m9_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        x = rng.choice((4, 6))
        y = rng.choice((23, 27, 31))
        s = rng.choice((2, 3))
        t = x + 2
        v = y - 2 * s
        d = y + 2 * s
        f = y + s * x
        g = y - s * t
        answers = (rf"${v}$", rf"${d}$", rf"${f}$", rf"${g}$")
        return kc_spec(
            stem_zh=rf"对非常数自变量作含截距的普通最小二乘拟合。样本中心为 $({x},{y})$，斜率为 $-{s}$。在 $x={t}$ 时，拟合值是多少？",
            stem_en=rf"A simple OLS line with intercept and a nonconstant predictor has centroid $({x},{y})$ and slope $-{s}$. Find the fitted value at $x={t}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("sign_inversion", "up_ols_reg_slope_denom", "formula_misapplied"),
            explanation_zh=rf"直线过样本中心。横坐标增加二，纵坐标减少 $2\cdot {s}$，得 ${v}$。",
            explanation_en=rf"The fitted line passes through the centroid. Moving two units to the right lowers its value by $2\cdot {s}$ to ${v}$.",
        )
    x_bar = rng.choice([4, 5])
    y_bar = rng.choice([11, 13, 17])
    b1 = rng.choice([2, 3])
    b0 = y_bar - b1 * x_bar
    return kc_spec(
        stem_zh=f"含截距的一元线性回归中，自变量不全相同，样本均值 $(\\bar{{x}}, \\bar{{y}}) = ({x_bar}, {y_bar})$，最小二乘斜率估计 $\\hat{{\\beta}}_1 = {b1}$，则回归直线方程的截距估计 $\\hat{{\\beta}}_0$ 为：",
        stem_en=f"For an OLS line with intercept and nonconstant predictor, given $(\\bar{{x}}, \\bar{{y}}) = ({x_bar}, {y_bar})$ and slope $\\hat{{\\beta}}_1 = {b1}$, find intercept $\\hat{{\\beta}}_0$:",
        correct_zh=f"${b0}$",
        correct_en=f"${b0}$",
        distractors_zh=[
            f"${y_bar + b1 * x_bar}$",
            f"${y_bar}$",
            f"${fmt_frac(Fraction(y_bar, x_bar))}$",
        ],
        distractors_en=[
            f"${y_bar + b1 * x_bar}$",
            f"${y_bar}$",
            f"${fmt_frac(Fraction(y_bar, x_bar))}$",
        ],
        explanation_zh=f"最小二乘回归直线必过样本中心点 $(\\bar{{x}}, \\bar{{y}})$，故 $\\hat{{\\beta}}_0 = \\bar{{y}} - \\hat{{\\beta}}_1\\bar{{x}} = {y_bar} - {b1}\\times {x_bar} = {b0}$。",
        explanation_en=f"The OLS line passes through $(\\bar{{x}}, \\bar{{y}})$, so $\\hat{{\\beta}}_0 = {y_bar} - {b1}({x_bar}) = {b0}$.",
        misc_codes=("sign_inversion", "up_ols_reg_slope_denom", "formula_misapplied"),
    )


def _up_m9_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((3, 5))
        b = rng.choice((7, 9))
        c = 10 * b
        d = 10 * a
        f = c + d
        v = fmt_frac(Fraction(a, a + b))
        g = fmt_frac(Fraction(b, a + b))
        h = fmt_frac(Fraction(a, b))
        answers = (rf"${v}$", rf"${g}$", rf"${h}$", f"${fmt_frac(Fraction(b * b, (a + b) ** 2))}$")
        return kc_spec(
            stem_zh=rf"含截距的普通最小二乘回归给出残差平方和 ${c}$，回归平方和 ${d}$。求决定系数。",
            stem_en=rf"An OLS regression with intercept gives residual sum of squares ${c}$ and explained sum of squares ${d}$. Find the coefficient of determination.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_anova_ss_decomp_err", "formula_misapplied", "up_reg_resid_dof_n2"),
            explanation_zh=rf"总平方和为 ${c}+{d}={f}$。回归平方和除以总平方和，得到 ${v}$。",
            explanation_en=rf"The total sum of squares is ${f}$. Divide the explained sum by that total to obtain ${v}$.",
        )
    sst = rng.choice([100, 200])
    ssr = rng.choice([80, 90]) if sst == 100 else rng.choice([160, 180])
    r2 = round(ssr / sst, 2)
    return kc_spec(
        stem_zh=f"在含截距的一元最小二乘回归中，总离差平方和 $\\mathrm{{SST}} = {sst}$，回归平方和 $\\mathrm{{SSR}} = {ssr}$，则决定系数 $R^2$ 为：",
        stem_en=f"For an OLS regression with intercept, given total sum of squares $\\text{{SST}} = {sst}$ and regression $\\text{{SSR}} = {ssr}$, find $R^2$:",
        correct_zh=f"${r2:g}$",
        correct_en=f"${r2:g}$",
        distractors_zh=[
            f"${round(1.0 - r2, 2):g}$",
            f"${round(sst / ssr, 2):g}$",
            f"${round(r2 / 2, 2):g}$",
        ],
        distractors_en=[
            f"${round(1.0 - r2, 2):g}$",
            f"${round(sst / ssr, 2):g}$",
            f"${round(r2 / 2, 2):g}$",
        ],
        explanation_zh=f"决定系数 $R^2 = \\frac{{\\mathrm{{SSR}}}}{{\\mathrm{{SST}}}} = 1 - \\frac{{\\mathrm{{SSE}}}}{{\\mathrm{{SST}}}} = \\frac{{{ssr}}}{{{sst}}} = {r2:g}$。",
        explanation_en=f"Coefficient of determination $R^2 = \\text{{SSR}}/\\text{{SST}} = {ssr}/{sst} = {r2:g}$.",
        misc_codes=("up_anova_ss_decomp_err", "formula_misapplied", "up_reg_resid_dof_n2"),
    )


# ---------------------------------------------------------------------------
# v2 Union (16 flagships ∪ 32 A-tier anchors = 40 Sub-KCs)
# ---------------------------------------------------------------------------


def _up_u01_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        pa, pb = rng.choice([(0.3, 0.7), (0.4, 0.8), (0.2, 0.6)])
        p_diff = round(pb - pa, 2)
        s_zh = rf"已知事件 $A \subset B$，且 $P(A) = {pa},\; P(B) = {pb}$，由概率公理与单调性求差事件概率 $P(B - A)$ 与对立事件 $P(\bar{{B}})$："
        s_en = rf"If $A \subset B$ with $P(A)={pa}$ and $P(B)={pb}$, compute $P(B - A)$ and complement $P(\bar{{B}})$:"
        c_zh = rf"$P(B - A) = {p_diff:g},\; P(\bar{{B}}) = {round(1 - pb, 2):g}$"
        c_en = rf"$P(B - A) = {p_diff:g},\; P(\bar{{B}}) = {round(1 - pb, 2):g}$"
        d_zh = [
            rf"$P(B - A) = {round(pb + pa, 2):g},\; P(\bar{{B}}) = {round(1 - pb, 2):g}$",
            rf"$P(B - A) = {round(pa - pb, 2):g},\; P(\bar{{B}}) = {round(1 - pa, 2):g}$",
            rf"$P(B - A) = {p_diff:g},\; P(\bar{{B}}) = {pb:g}$",
        ]
        d_en = [
            rf"$P(B - A) = {round(pb + pa, 2):g},\; P(\bar{{B}}) = {round(1 - pb, 2):g}$",
            rf"$P(B - A) = {round(pa - pb, 2):g},\; P(\bar{{B}}) = {round(1 - pa, 2):g}$",
            rf"$P(B - A) = {p_diff:g},\; P(\bar{{B}}) = {pb:g}$",
        ]
        ex_zh = rf"因 $A \subset B$，故 $B = A \cup (B - A)$ 互斥分解得 $P(B-A)=P(B)-P(A)={p_diff:g} \ge 0$，由规范性得 $P(\bar{{B}})=1-P(B)$。"
        ex_en = rf"Since $A \subset B$, $P(B-A) = P(B)-P(A) = {p_diff:g}$ and $P(\bar{{B}}) = 1 - P(B)$."
    else:
        pa, pb = rng.choice([(0.3, 0.5), (0.2, 0.4), (0.35, 0.65)])
        s_zh = rf"设事件 $A \subset B$ 且 $P(A) = {pa},\; P(B) = {pb}$，关于概率的单调性和两事件都不发生的概率，哪项正确？"
        s_en = rf"Given $A \subset B$ with $P(A)={pa}$ and $P(B)={pb}$, evaluate monotonicity and $P(\overline{{A \cup B}})$:"
        c_zh = rf"$P(A) \le P(B)$ 恒成立，且 $P(\overline{{A \cup B}}) = P(\bar{{B}}) = {round(1 - pb, 2):g}$"
        c_en = rf"$P(A) \le P(B)$ holds, and $P(\overline{{A \cup B}}) = P(\bar{{B}}) = {round(1 - pb, 2):g}$"
        d_zh = [
            rf"$P(\overline{{A \cup B}}) = 1 - P(A) - P(B) = {round(1 - pa - pb, 2):g}$",
            r"$P(\overline{A \cup B}) = P(\bar{A}) + P(\bar{B})$",
            r"$P(A) \le P(B)$ 仅在 $A, B$ 独立时才成立",
        ]
        d_en = [
            rf"$P(\overline{{A \cup B}}) = 1 - P(A) - P(B) = {round(1 - pa - pb, 2):g}$",
            r"$P(\overline{A \cup B}) = P(\bar{A}) + P(\bar{B})$",
            r"Monotonicity $P(A) \le P(B)$ requires independence",
        ]
        ex_zh = rf"由 $A \subset B$ 得 $A \cup B = B$，故 $P(\overline{{A \cup B}}) = P(\bar{{B}}) = 1 - {pb} = {round(1 - pb, 2):g}$；非负性与有限可加性直接推出单调性 $P(A)\le P(B)$。"
        ex_en = rf"Since $A \subset B$, $A \cup B = B$, so $P(\overline{{A \cup B}}) = 1 - P(B) = {round(1 - pb, 2):g}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_event_op_demorgan_err", "up_prob_out_of_bounds", "up_indep_vs_mut_excl")
        if unseen
        else ("up_prob_out_of_bounds", "up_event_op_demorgan_err", "up_indep_vs_mut_excl"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（互斥分解）：由 $A \subset B$ 写出 $B = A \cup (B - A)$ 且两项互斥。",
            r"第2步（公理推单调）：$P(B) = P(A) + P(B-A) \ge P(A)$。",
            r"第3步（对立事件）：$P(\bar{E}) = 1 - P(E)$，任何概率均须落于 $[0,1]$。",
        ),
    )


def _up_u01_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        pa = Fraction(rng.choice([2, 3, 4]), 5)
        pb_a = Fraction(1, 2)
        pc_ab = Fraction(1, 4)
        ans = pa * pb_a * pc_ab
        s_zh = rf"利用多阶段条件概率链式乘法公式计算 $P(ABC)$：已知 $P(A) = {fmt_frac(pa)}$，$P(B\mid A) = {fmt_frac(pb_a)}$，$P(C\mid AB) = {fmt_frac(pc_ab)}$，则 $P(ABC)$ 等于："
        s_en = rf"Use the chain rule of conditional probability to compute $P(ABC)$ given $P(A)={fmt_frac(pa)}, P(B\mid A)={fmt_frac(pb_a)}, P(C\mid AB)={fmt_frac(pc_ab)}$:"
        c_zh = rf"${fmt_frac(ans)}$"
        c_en = rf"${fmt_frac(ans)}$"
        d_zh = [
            rf"${fmt_frac(pa * pb_a)}$",
            rf"${fmt_frac(pa + pb_a + pc_ab)}$",
            rf"${fmt_frac(ans * 2)}$",
        ]
        d_en = [
            rf"${fmt_frac(pa * pb_a)}$",
            rf"${fmt_frac(pa + pb_a + pc_ab)}$",
            rf"${fmt_frac(ans * 2)}$",
        ]
        ex_zh = rf"链式乘法公式：$P(ABC) = P(A)P(B\mid A)P(C\mid AB) = {fmt_frac(pa)}\times {fmt_frac(pb_a)}\times {fmt_frac(pc_ab)} = {fmt_frac(ans)}$。"
        ex_en = rf"Chain rule: $P(ABC) = P(A)P(B\mid A)P(C\mid AB) = {fmt_frac(ans)}$."
    else:
        n_red, n_tot = rng.choice([(3, 10), (4, 10), (5, 12)])
        ans = Fraction(n_red * (n_red - 1), n_tot * (n_tot - 1))
        wrong_rep = Fraction(n_red * n_red, n_tot * n_tot)
        s_zh = rf"袋中共有 ${n_tot}$ 个球，其中 ${n_red}$ 个红球。不放回地连续抽取 $2$ 次，利用条件概率乘法公式求两次都抽到红球的概率："
        s_en = rf"An urn has ${n_tot}$ balls (${n_red}$ red). Drawing $2$ balls without replacement, find the probability both are red:"
        c_zh = rf"${fmt_frac(ans)}$"
        c_en = rf"${fmt_frac(ans)}$"
        d_zh = [
            rf"${fmt_frac(wrong_rep)}$",
            rf"${fmt_frac(Fraction(n_red, n_tot))}$",
            rf"${fmt_frac(Fraction(n_red - 1, n_tot - 1))}$",
        ]
        d_en = [
            rf"${fmt_frac(wrong_rep)}$",
            rf"${fmt_frac(Fraction(n_red, n_tot))}$",
            rf"${fmt_frac(Fraction(n_red - 1, n_tot - 1))}$",
        ]
        ex_zh = rf"第一次红球概率 $\frac{{{n_red}}}{{{n_tot}}}$，不放回下第二次条件概率 $\frac{{{n_red - 1}}}{{{n_tot - 1}}}$，乘积为 ${fmt_frac(ans)}$。"
        ex_en = rf"$P(R_1)P(R_2\mid R_1) = \frac{{{n_red}}}{{{n_tot}}}\cdot\frac{{{n_red - 1}}}{{{n_tot - 1}}} = {fmt_frac(ans)}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_sampling_replace_mix", "up_prob_out_of_bounds", "up_cond_vs_joint_swap")
        if unseen
        else ("up_cond_vs_joint_swap", "up_prob_out_of_bounds", "up_sampling_replace_mix"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定条件链）：若 $P(AB)>0$，按给定条件的次序写出 $P(ABC)=P(A)P(B\mid A)P(C\mid AB)$。",
            r"第2步（更新样本空间）：不放回抽样时，总数每次减一。目标颜色的球数只在抽走该颜色时减一。",
            r"第3步（查条件）：$P(B\mid A) = \frac{P(AB)}{P(A)}$，分母是条件事件的概率，必须大于零。",
        ),
    )


def _up_u01_t10_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        pa, pb = rng.choice([(0.3, 0.4), (0.2, 0.5), (0.4, 0.6)])
        s_zh = rf"设随机事件 $A, B$ 满足 $P(A) = {pa},\; P(B) = {pb}$（两个事件概率均为正）。关于「$A, B$ 相互独立」与「$A, B$ 互不相容」，哪项成立？"
        s_en = rf"For events $A, B$ with $P(A)={pa} > 0$ and $P(B)={pb} > 0$, relate mutual independence and mutual exclusivity:"
        c_zh = rf"两者不能同时成立，因为独立要求 $P(AB) = {round(pa * pb, 2):g} > 0$，而互不相容要求 $P(AB) = 0$"
        c_en = rf"Cannot coexist: independence requires $P(AB) = {round(pa * pb, 2):g} > 0$, whereas disjointness forces $P(AB) = 0$"
        d_zh = [
            r"互不相容的随机事件没有交集，因此必定相互独立",
            r"相互独立的随机事件互不影响，因此必定互不相容",
            r"只要边缘概率之和不超过一，就能既独立又互斥",
        ]
        d_en = [
            r"Mutually exclusive events have no overlap and are therefore independent",
            r"Independent events do not affect each other and are mutually exclusive",
            r"The two properties can coexist whenever the marginal probabilities sum to at most one",
        ]
        ex_zh = r"对正概率事件，互斥意味 $A$ 发生则 $B$ 必不发生（$P(B\mid A)=0 \neq P(B)$），与独立 $P(B\mid A)=P(B)$ 彻底冲突。"
        ex_en = r"With $P(A),P(B)>0$, disjointness implies $P(B\mid A)=0 \neq P(B)$, directly contradicting independence."
    else:
        p = rng.choice([0.3, 0.4, 0.5])
        s_zh = rf"已知随机事件 $A, B$ 互不相容（互斥），且 $P(A) = {p},\; P(B) = 0.2$，则条件概率 $P(A \mid B)$ 及二者是否相互独立的结论是："
        s_en = rf"If $A$ and $B$ are mutually exclusive with $P(A)={p}$ and $P(B)=0.2$, determine $P(A \mid B)$ and independence:"
        c_zh = r"$P(A \mid B) = 0$，且 $A, B$ 必不相互独立"
        c_en = r"$P(A \mid B) = 0$, and $A, B$ are dependent"
        d_zh = [
            rf"$P(A \mid B) = {p}$，且 $A, B$ 相互独立",
            rf"$P(A \mid B) = {round(p * 0.2, 2):g}$，且不独立",
            r"$P(A \mid B) = 1$，且不独立",
        ]
        d_en = [
            rf"$P(A \mid B) = {p}$ and $A, B$ are independent",
            rf"$P(A \mid B) = {round(p * 0.2, 2):g}$ and dependent",
            r"$P(A \mid B) = 1$ and dependent",
        ]
        ex_zh = rf"互不相容得 $AB = \varnothing \implies P(AB)=0$，故 $P(A\mid B)=0 \neq {p}=P(A)$，绝不独立。"
        ex_en = (
            rf"Disjointness gives $P(AB)=0$, so $P(A\mid B)=0 \neq {p}=P(A)$, proving dependence."
        )
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_indep_vs_mut_excl", "up_cond_vs_joint_swap", "up_prob_out_of_bounds"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（写各自等式）：互斥指 $A\cap B=\varnothing$，推出 $P(AB)=0$。零概率交集未必为空；独立 $\iff P(AB)=P(A)P(B)$。",
            r"第2步（正概率比对）：当 $P(A)>0, P(B)>0$ 时 $P(A)P(B)>0$ 不可能等于 $0$。",
            r"第3步（零概率情形）：仅当至少一个事件概率为 $0$ 时两者才可同时成立。",
        ),
    )


def _up_u02_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        s_zh = rf"设随机变量 $X$ 的分布函数为 $F(x) = P(X \le x)$（例如 $F(x) = \frac{{1}}{{2}} + \frac{{1}}{{\pi}}\arctan(x/{a})$），则任何合法分布函数必须满足的规范三性质是："
        s_en = rf"For any cumulative distribution function $F(x) = P(X \le x)$ (such as $\frac{{1}}{{2}} + \frac{{1}}{{\pi}}\arctan(x/{a})$), which three properties must hold?"
        c_zh = r"单调不减；$\lim_{x\to -\infty}F(x)=0$ 且 $\lim_{x\to +\infty}F(x)=1$；在每点右连续"
        c_en = r"Non-decreasing; $\lim_{x\to -\infty}F(x)=0$ and $\lim_{x\to +\infty}F(x)=1$; right-continuous everywhere"
        d_zh = [
            r"严格单调递增且必须处处连续",
            r"单调不减，且在每点满足左连续而非右连续",
            r"$\lim_{x\to +\infty} F(x) = 1$，但左极限 $\lim_{x\to -\infty} F(x)$ 可取任意非负数",
        ]
        d_en = [
            r"Strictly increasing and continuous everywhere with no jumps",
            r"Non-decreasing and left-continuous instead of right-continuous",
            r"$\lim_{x\to +\infty} F(x)=1$ while $\lim_{x\to -\infty}F(x)$ can be positive",
        ]
        ex_zh = r"当 $h\downarrow0$ 时，事件 $\{X\le x+h\}$ 递减到 $\{X\le x\}$，故跳跃点也取右极限。三项性质是单调不减、两端极限 $0$ 和 $1$、以及右连续。"
        ex_en = r"As $h\downarrow0$, the events $\{X\le x+h\}$ decrease to $\{X\le x\}$. This gives right continuity. The CDF is nondecreasing with limits zero and one."
    else:
        c = rng.choice([2, 3, 4])
        s_zh = rf"某离散型随机变量 $X$ 在 $x={c}$ 处有概率跳跃 $P(X={c}) = 0.3$，记左极限 $F({c}^-) = 0.4$，求该点的分布函数值 $F({c})$。"
        s_en = rf"A discrete RV $X$ jumps by $P(X={c})=0.3$ with left limit $F({c}^-)=0.4$. By right-continuity, find $F({c})$:"
        c_zh = r"$0.7$"
        c_en = r"$0.7$"
        d_zh = [
            r"$0.4$",
            r"$0.55$",
            r"$0.3$",
        ]
        d_en = [
            r"$0.4$",
            r"$0.55$",
            r"$0.3$",
        ]
        ex_zh = rf"$P(X={c}) = F({c}) - F({c}^-) = 0.3$，由右连续性 $F({c}) = 0.4 + 0.3 = 0.7$。"
        ex_en = rf"By definition $P(X \le {c}) = P(X < {c}) + P(X = {c}) = 0.4 + 0.3 = 0.7$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_cdf_left_vs_right_cont", "up_cdf_three_props_miss", "up_prob_out_of_bounds")
        if unseen
        else ("up_cdf_three_props_miss", "up_cdf_left_vs_right_cont", "up_prob_out_of_bounds"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（判单调与范围）：$x_1 < x_2 \implies 0 \le F(x_1) \le F(x_2) \le 1$。",
            r"第2步（验两端极限）：$F(-\infty) = 0,\; F(+\infty) = 1$（由此可定未知归一化常数）。",
            r"第3步（抓右连续）：$F(x_0) = F(x_0^+)$，点概率 $P(X=x_0) = F(x_0) - F(x_0^-)$。",
        ),
    )


def _up_u02_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        mu = rng.choice([10, 20, 50])
        sd = rng.choice([2, 3, 4])
        var = sd * sd
        x = mu + 2 * sd
        wrong_var = fmt_frac(Fraction(x - mu, var))
        s_zh = rf"设随机变量 $X \sim N({mu}, {var})$（第二参数为方差 $\sigma^2$），观测 $x={x}$ 对应的标准化值是多少？"
        s_en = rf"Let $X \sim N({mu}, {var})$ (second param is variance $\sigma^2$). Find the standardized value of the observation $x={x}$."
        c_zh = r"$2$"
        c_en = r"$2$"
        d_zh = [
            rf"${wrong_var}$",
            rf"${x - mu}$",
            f"${fmt_frac(Fraction(mu - x, mu))}$",
        ]
        d_en = [
            rf"${wrong_var}$",
            rf"${x - mu}$",
            f"${fmt_frac(Fraction(mu - x, mu))}$",
        ]
        ex_zh = rf"正态分布记号 $N(\mu, \sigma^2)$ 第二参数是方差 ${var}$，标准差 $\sigma = \sqrt{{{var}}} = {sd}$，故 $Z = \frac{{{x}-{mu}}}{{{sd}}} = 2$。"
        ex_en = rf"Here $\sigma = \sqrt{{{var}}} = {sd}$, so $Z = ({x} - {mu}) / {sd} = 2$ (do not divide by $\sigma^2={var}$)."
    else:
        mu = rng.choice([60, 70, 80])
        sd = rng.choice([3, 4, 5])
        var = sd * sd
        x_lo, x_hi = mu - sd, mu + sd
        s_zh = rf"若 $X \sim N({mu}, {var})$（方差为 ${var}$），将区间概率 $P({x_lo} \le X \le {x_hi})$ 标准化为标准正态分布函数 $\Phi$ 表达式，结果为："
        s_en = rf"For $X \sim N({mu}, {var})$, express $P({x_lo} \le X \le {x_hi})$ in terms of the standard normal CDF $\Phi$:"
        c_zh = r"$2\Phi(1) - 1$"
        c_en = r"$2\Phi(1) - 1$"
        d_zh = [
            rf"$\Phi(1/{sd}) - \Phi(-1/{sd})$",
            r"$\Phi(1)$",
            r"$1 - \Phi(1)$",
        ]
        d_en = [
            rf"$\Phi(1/{sd}) - \Phi(-1/{sd})$",
            r"$\Phi(1)$",
            r"$1 - \Phi(1)$",
        ]
        ex_zh = rf"$\sigma = {sd}$，端点标准化分别为 $\frac{{{x_lo}-{mu}}}{{{sd}}} = -1$ 与 $\frac{{{x_hi}-{mu}}}{{{sd}}} = 1$，由对称性 $\Phi(1)-\Phi(-1) = 2\Phi(1)-1$。"
        ex_en = rf"Standardizing by $\sigma={sd}$ yields $P(-1 \le Z \le 1) = \Phi(1) - \Phi(-1) = 2\Phi(1) - 1$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_normal_std_var_sd", "up_var_scale_no_square", "formula_misapplied"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（先开方取标准差）：$N(\mu, \sigma^2)$ 中第二参数是方差，务必先算 $\sigma = \sqrt{\sigma^2}$。",
            r"第2步（代入标准化）：$Z = \frac{X - \mu}{\sigma} \sim N(0, 1)$。",
            r"第3步（对称性转化）：$\Phi(-a) = 1 - \Phi(a)$，当 $a\ge0$ 时有 $P(|Z|\le a) = 2\Phi(a)-1$。",
        ),
    )


def _up_u02_t11_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        s_zh = rf"设 $X \sim U(0, 1)$（密度 $f_X(x)=1, 0<x<1$），作严格单调变换 $Y = {a}X + 1$。求 $f_Y(y)$ 及其非零区间，选项所列区间外密度均取零。"
        s_en = rf"For $X \sim \mathrm{{Uniform}}(0,1)$ and $Y = {a}X + 1$, find the density and its nonzero interval. Each option is zero elsewhere."
        c_zh = rf"$f_Y(y) = \frac{{1}}{{{a}}}$（当 $1 < y < {a + 1}$ 时）"
        c_en = rf"$f_Y(y) = \frac{{1}}{{{a}}}$ for $1 < y < {a + 1}$"
        d_zh = [
            rf"$f_Y(y) = 1$（当 $1 < y < {a + 1}$ 时）",
            rf"$f_Y(y) = \frac{{1}}{{{a}}}$（当 $0 < y < 1$ 时）",
            rf"$f_Y(y) = {a}$（当 $1 < y < {a + 1}$ 时）",
        ]
        d_en = [
            rf"$f_Y(y) = 1$ on $1 < y < {a + 1}$",
            rf"$f_Y(y) = 1/{a}$ on $0 < y < 1$",
            rf"$f_Y(y) = {a}$ on $1 < y < {a + 1}$",
        ]
        ex_zh = rf"反解 $x = h(y) = \frac{{y-1}}{{{a}}}$，$h'(y) = \frac{{1}}{{{a}}}$；且 $0<x<1$ 同步映射为 $1 < y < {a + 1}$。"
        ex_en = rf"Inverse $h(y)=(y-1)/{a}$ gives $|h'(y)|=1/{a}$, and $0<x<1$ maps to support $1 < y < {a + 1}$."
    else:
        lam = rng.choice([2, 3, 5])
        s_zh = rf"设 $X\sim U(0,1)$，作严格递减变换 $Y = -\frac{{1}}{{{lam}}}\ln X$。求 $f_Y(y)$ 及其非零区间，选项所列区间外密度均取零。"
        s_en = rf"Let $X \sim \mathrm{{Uniform}}(0,1)$ and $Y = -\frac{{1}}{{{lam}}}\ln X$. Find the density and its nonzero interval. Each option is zero elsewhere."
        c_zh = rf"$f_Y(y) = {lam} e^{{-{lam}y}}$（当 $y > 0$ 时）"
        c_en = rf"$f_Y(y) = {lam} e^{{-{lam}y}}$ for $y > 0$"
        d_zh = [
            rf"$f_Y(y) = -{lam} e^{{-{lam}y}}$（当 $y>0$ 时）",
            rf"$f_Y(y) = e^{{-{lam}y}}$（当 $y>0$ 时）",
            rf"$f_Y(y) = {lam} e^{{-{lam}y}}$（当 $0 < y < 1$ 时）",
        ]
        d_en = [
            rf"$f_Y(y) = -{lam} e^{{-{lam}y}}$ on $y>0$",
            rf"$f_Y(y) = e^{{-{lam}y}}$ on $y>0$",
            rf"$f_Y(y) = {lam} e^{{-{lam}y}}$ on $0 < y < 1$",
        ]
        ex_zh = rf"反函数 $x = h(y) = e^{{-{lam}y}}$，导数绝对值 $\lvert h'(y)\rvert = {lam}e^{{-{lam}y}} > 0$，当 $x\in(0,1)$ 时 $y\in(0,+\infty)$。"
        ex_en = rf"$h(y) = e^{{-{lam}y}}$ has $|h'(y)| = {lam}e^{{-{lam}y}}$. This inverse maps $y>0$ onto $(0,1)$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_rv_func_jacobian_err", "up_pmf_pdf_norm_const", "up_rv_func_support_drop")
        if unseen
        else ("up_rv_func_jacobian_err", "up_rv_func_support_drop", "up_pmf_pdf_norm_const"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（反解与求导）：由 $y=g(x)$ 反解出 $x=h(y)$，务必取绝对值 $|h'(y)|$。",
            r"第2步（代入密度公式）：$f_Y(y) = f_X(h(y)) |h'(y)|$。",
            r"第3步（同步映射支集）：把原密度的非零区间按单调方向映射，核对端点及积分。",
        ),
    )


def _up_u03_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = Fraction(rng.choice([1, 2, 3]), 10)
        b = Fraction(2, 10)
        c = Fraction(1, 10)
        # p11=a, p12=0.2, p21=0.1, p22=x -> x = 0.7 - a (0.6, 0.5, 0.4)
        x_val = 1 - a - b - c
        s_zh = rf"设二维离散型随机变量 $(X, Y)$ 联合分布律矩阵为 $P = \begin{{pmatrix}} {float(a):g} & 0.2 \\ 0.1 & p_{{22}} \end{{pmatrix}}$（行对应 $X=0,1$，列对应 $Y=0,1$）。利用归一化求缺失项 $p_{{22}}$ 及边缘概率 $P(Y=1)$："
        s_en = rf"Joint PMF matrix is $\begin{{pmatrix}} {float(a):g} & 0.2 \\ 0.1 & p_{{22}} \end{{pmatrix}}$ (rows $X=0,1$, cols $Y=0,1$). Find $p_{{22}}$ and marginal $P(Y=1)$:"
        py1 = b + x_val
        c_zh = rf"$p_{{22}} = {float(x_val):g},\; P(Y=1) = {float(py1):g}$"
        c_en = rf"$p_{{22}} = {float(x_val):g},\; P(Y=1) = {float(py1):g}$"
        d_zh = [
            rf"$p_{{22}} = {float(x_val):g},\; P(Y=1) = {float(c + x_val):g}$",
            rf"$p_{{22}} = {float(x_val + Fraction(1, 10)):g},\; P(Y=1) = {float(py1):g}$",
            rf"$p_{{22}} = {float(x_val):g},\; P(Y=1) = {float(a + c):g}$",
        ]
        d_en = [
            rf"$p_{{22}} = {float(x_val):g},\; P(Y=1) = {float(c + x_val):g}$",
            rf"$p_{{22}} = {float(x_val + Fraction(1, 10)):g},\; P(Y=1) = {float(py1):g}$",
            rf"$p_{{22}} = {float(x_val):g},\; P(Y=1) = {float(a + c):g}$",
        ]
        ex_zh = rf"全表总和为 $1 \implies p_{{22}} = 1 - {float(a):g} - 0.2 - 0.1 = {float(x_val):g}$；$P(Y=1)$ 为第 $2$ 列之和 $0.2 + {float(x_val):g} = {float(py1):g}$。"
        ex_en = rf"Total probability $1$ gives $p_{{22}}={float(x_val):g}$; summing column $Y=1$ gives $0.2+{float(x_val):g}={float(py1):g}$."
    else:
        p1 = rng.choice([0.1, 0.15, 0.35])
        s_zh = rf"设 $X,Y$ 都取零和一，行对应 $X$、列对应 $Y$，各按零、一排列。已知 $P(X=1) = 0.5$、$P(Y=1) = 0.6$，且 $P(X=0, Y=0) = {p1}$，利用边缘约束求右上格 $P(X=0, Y=1)$ 与右下格 $P(X=1, Y=1)$："
        s_en = rf"Given marginal $P(X=1)=0.5$, $P(Y=1)=0.6$, and $P(X=0, Y=0)={p1}$ on $\{{0,1\}}^2$, find $P(X=0, Y=1)$ and $P(X=1, Y=1)$:"
        p01 = round(0.5 - p1, 2)
        p11 = round(0.6 - p01, 2)
        c_zh = rf"$P(X=0, Y=1) = {p01:g},\; P(X=1, Y=1) = {p11:g}$"
        c_en = rf"$P(X=0, Y=1) = {p01:g},\; P(X=1, Y=1) = {p11:g}$"
        d_zh = [
            rf"$P(X=0, Y=1) = {round(0.6 - p1, 2):g},\; P(X=1, Y=1) = {p1:g}$",
            rf"$P(X=0, Y=1) = {p11:g},\; P(X=1, Y=1) = {p01:g}$",
            rf"$P(X=0, Y=1) = {round(1 - p1, 2):g},\; P(X=1, Y=1) = 0.1$",
        ]
        d_en = [
            rf"$P(X=0, Y=1) = {round(0.6 - p1, 2):g},\; P(X=1, Y=1) = {p1:g}$",
            rf"$P(X=0, Y=1) = {p11:g},\; P(X=1, Y=1) = {p01:g}$",
            rf"$P(X=0, Y=1) = {round(1 - p1, 2):g},\; P(X=1, Y=1) = 0.1$",
        ]
        ex_zh = rf"由 $P(X=0)=1-0.5=0.5$ 得 $P(X=0,Y=1)=0.5-{p1}={p01:g}$；再由列和 $P(Y=1)=0.6$ 得 $P(X=1,Y=1)=0.6-{p01:g}={p11:g}$。"
        ex_en = rf"$P(X=0)=0.5 \implies P(0,1)=0.5-{p1}={p01:g}$; column sum $0.6 \implies P(1,1)=0.6-{p01:g}={p11:g}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "up_discrete_marginal_row_col",
            "up_event_op_demorgan_err",
            "up_pmf_pdf_norm_const",
        )
        if unseen
        else ("up_discrete_marginal_row_col", "up_pmf_pdf_norm_const", "up_event_op_demorgan_err"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定行和列和）：$X$ 的边缘分布按行求和，$Y$ 的边缘分布按列求和。",
            r"第2步（用归一总和）：全表所有格概率之和恒等于 $1$。",
            r"第3步（校验非负性）：解出未知格概率后核对每项均在 $[0,1]$ 内。",
        ),
    )


def _up_u03_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([1, 2, 3])
        # triangle 0 < x < y < a -> area = a^2 / 2 -> f = 2/a^2, f_X(x) = int_x^a 2/a^2 dy = 2(a-x)/a^2
        s_zh = rf"设 $(X, Y)$ 在三角形支撑域 $D = \{{(x, y) \mid 0 < x < y < {a}\}}$ 上服从均匀分布（联合密度 $f(x,y) = \frac{{2}}{{{a * a}}}$），固定 $x \in (0, {a})$，用竖向切片求边缘密度 $f_X(x)$："
        s_en = rf"$(X, Y)$ is uniform on triangle $0 < x < y < {a}$ (PDF $\frac{{2}}{{{a * a}}}$). Fix $x \in (0, {a})$ and integrate over $y$ to find marginal $f_X(x)$:"
        c_zh = rf"$\int_x^{{{a}}} \frac{{2}}{{{a * a}}}\,dy = \frac{{2({a} - x)}}{{{a * a}}}$"
        c_en = rf"$\int_x^{{{a}}} \frac{{2}}{{{a * a}}}\,dy = \frac{{2({a} - x)}}{{{a * a}}}$"
        d_zh = [
            rf"$\int_0^x \frac{{2}}{{{a * a}}}\,dy = \frac{{2x}}{{{a * a}}}$",
            rf"$\int_0^{{{a}}} \frac{{2}}{{{a * a}}}\,dy = \frac{{2}}{{{a}}}$",
            rf"$\frac{{{a} - x}}{{{a * a}}}$",
        ]
        d_en = [
            rf"$\int_0^x \frac{{2}}{{{a * a}}}\,dy = \frac{{2x}}{{{a * a}}}$",
            rf"$\int_0^{{{a}}} \frac{{2}}{{{a * a}}}\,dy = \frac{{2}}{{{a}}}$",
            rf"$\frac{{{a} - x}}{{{a * a}}}$",
        ]
        ex_zh = rf"固定 $x \in (0, {a})$ 画竖直线穿过三角形区域 $x < y < {a}$，故 $y$ 从下边界 $y=x$ 积到上边界 $y={a}$。"
        ex_en = rf"Fixing $x \in (0, {a})$, the vertical slice runs from $y=x$ up to $y={a}$, giving $\frac{{2({a}-x)}}{{{a * a}}}$."
    else:
        b = rng.choice([1, 2, 4])
        # triangle 0 < x < y < b -> f_Y(y) = int_0^y 2/b^2 dx = 2y / b^2
        s_zh = rf"在三角形区域 $0 < x < y < {b}$（联合密度为 $\frac{{2}}{{{b * b}}}$）上，固定 $y \in (0, {b})$，用水平切片求 $Y$ 的边缘密度 $f_Y(y)$："
        s_en = rf"On the triangle $0 < x < y < {b}$ (joint PDF $\frac{{2}}{{{b * b}}}$), fix $y \in (0, {b})$ to find marginal $f_Y(y)$:"
        c_zh = rf"$\int_0^y \frac{{2}}{{{b * b}}}\,dx = \frac{{2y}}{{{b * b}}}$"
        c_en = rf"$\int_0^y \frac{{2}}{{{b * b}}}\,dx = \frac{{2y}}{{{b * b}}}$"
        d_zh = [
            rf"$\int_y^{{{b}}} \frac{{2}}{{{b * b}}}\,dx = \frac{{2({b}-y)}}{{{b * b}}}$",
            rf"$\int_0^{{{b}}} \frac{{2}}{{{b * b}}}\,dx = \frac{{2}}{{{b}}}$",
            rf"$\frac{{y}}{{{b * b}}}$",
        ]
        d_en = [
            rf"$\int_y^{{{b}}} \frac{{2}}{{{b * b}}}\,dx = \frac{{2({b}-y)}}{{{b * b}}}$",
            rf"$\int_0^{{{b}}} \frac{{2}}{{{b * b}}}\,dx = \frac{{2}}{{{b}}}$",
            rf"$\frac{{y}}{{{b * b}}}$",
        ]
        ex_zh = rf"固定 $y \in (0, {b})$ 画水平线穿过区域 $0 < x < y$，故 $x$ 限为 $[0, y]$，积分得 $\frac{{2y}}{{{b * b}}}$。"
        ex_en = rf"Fixing $y \in (0, {b})$, the horizontal slice runs from $x=0$ to $x=y$, yielding $\frac{{2y}}{{{b * b}}}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_marginal_int_var_swap", "up_joint_pdf_region_lim", "up_pmf_pdf_norm_const"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（画支撑域图）：记题中的上界为 $a$，画出 $0 < x < y < a$ 的三角形边界。",
            r"第2步（切片定上下限）：求 $f_X$ 时固定 $x$ 沿竖线积分，求 $f_Y$ 时固定 $y$ 沿水平线积分。",
            r"第3步（积分并检验）：检查所得边缘密度在 $(0,a)$ 上的积分等于一。",
        ),
    )


def _up_u03_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([1, 2, 3])
        s_zh = rf"已知 $(X, Y)$ 在区域 $0 < x < y < {a}$ 上服从均匀分布。固定 $0<x<{a}$，求条件密度 $f_{{Y\mid X}}(y\mid x)$ 及其非零区间，所列区间外密度取零。"
        s_en = rf"$(X, Y)$ is uniform on $0 < x < y < {a}$ . Fix $0<x<{a}$. Find the conditional density $f_{{Y\mid X}}(y\mid x)$ and its nonzero interval. Each option is zero elsewhere."
        c_zh = rf"$f_{{Y\mid X}}(y\mid x) = \frac{{1}}{{{a} - x}}$（区间 $x < y < {a}$）"
        c_en = rf"$f_{{Y\mid X}}(y\mid x) = \frac{{1}}{{{a} - x}}$ on $x < y < {a}$"
        d_zh = [
            rf"$f_{{Y\mid X}}(y\mid x) = \frac{{2}}{{{a * a}}}$（当 $x < y < {a}$ 时）",
            rf"$f_{{Y\mid X}}(y\mid x) = \frac{{1}}{{{a} - x}}$（当 $0 < y < {a}$ 时）",
            r"$f_{Y\mid X}(y\mid x) = \frac{1}{x}$（当 $0 < y < x$ 时）",
        ]
        d_en = [
            rf"$f_{{Y\mid X}}(y\mid x) = \frac{{2}}{{{a * a}}}$ on $x < y < {a}$",
            rf"$f_{{Y\mid X}}(y\mid x) = \frac{{1}}{{{a} - x}}$ on $0 < y < {a}$",
            r"$f_{Y\mid X}(y\mid x) = \frac{1}{x}$ on $0 < y < x$",
        ]
        ex_zh = rf"$f_{{Y\mid X}}(y\mid x) = \frac{{f(x,y)}}{{f_X(x)}} = \frac{{2/{a * a}}}{{2({a}-x)/{a * a}}} = \frac{{1}}{{{a}-x}}$，且必须标出随 $x$ 依赖的区间 $x < y < {a}$。"
        ex_en = rf"Dividing $f(x,y)=\frac{{2}}{{{a * a}}}$ by $f_X(x)=\frac{{2({a}-x)}}{{{a * a}}}$ gives $\frac{{1}}{{{a}-x}}$ on $x < y < {a}$."
    else:
        b = rng.choice([2, 3, 5])
        s_zh = rf"设 $(X, Y)$ 在三角形 $0 < x < y < {b}$ 上均匀分布，对任意固定 $y \in (0, {b})$（已知 $f_Y(y) = \frac{{2y}}{{{b * b}}}$），求条件密度 $f_{{X\mid Y}}(x \mid y)$ 及其非零区间，所列区间外密度取零。"
        s_en = rf"For $(X, Y)$ uniform on $0 < x < y < {b}$ ($f_Y(y) = \frac{{2y}}{{{b * b}}}$), find $f_{{X\mid Y}}(x \mid y)$ and its nonzero interval for $0<y<{b}$. Each option is zero elsewhere."
        c_zh = r"$f_{X\mid Y}(x \mid y) = \frac{1}{y}$（当 $0 < x < y$ 时）"
        c_en = r"$f_{X\mid Y}(x \mid y) = \frac{1}{y}$ for $0 < x < y$"
        d_zh = [
            rf"$f_{{X\mid Y}}(x \mid y) = \frac{{2}}{{{b * b}}}$（当 $0 < x < y$ 时）",
            rf"$f_{{X\mid Y}}(x \mid y) = \frac{{1}}{{y}}$（当 $0 < x < {b}$ 时）",
            rf"$f_{{X\mid Y}}(x \mid y) = \frac{{1}}{{{b}-y}}$（当 $0 < x < y$ 时）",
        ]
        d_en = [
            rf"$f_{{X\mid Y}}(x \mid y) = \frac{{2}}{{{b * b}}}$ on $0 < x < y$",
            rf"$f_{{X\mid Y}}(x \mid y) = \frac{{1}}{{y}}$ on $0 < x < {b}$",
            rf"$f_{{X\mid Y}}(x \mid y) = \frac{{1}}{{{b}-y}}$ on $0 < x < y$",
        ]
        ex_zh = rf"$f_{{X\mid Y}}(x\mid y) = \frac{{2/{b * b}}}{{2y/{b * b}}} = \frac{{1}}{{y}}$，在 $0 < x < y$ 上积分恰好等于 $1$。"
        ex_en = r"$f_{X\mid Y}(x\mid y) = f(x,y)/f_Y(y) = 1/y$ for $0 < x < y$, integrating to $1$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "up_cond_pdf_denom_miss",
            "up_joint_pdf_region_lim",
            "up_marginal_int_var_swap",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（先算边缘密度）：固定被给定的坐标，对另一坐标积分，得到条件所用的有限正边缘密度。",
            r"第2步（再除得条件密度）：已知 $X=x$ 时除以 $f_X(x)$，已知 $Y=y$ 时除以 $f_Y(y)$。",
            r"第3步（核对取值范围）：把切片给出的区间写全，验证条件密度在该区间上的积分为一。",
        ),
    )


def _up_u04_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        b = rng.choice([2, 3, 4])
        return kc_spec(
            stem_zh=rf"设 $b={b}$，$(X,Y)$ 在圆盘 $x^2+y^2\le b^2$ 内均匀分布。以下对独立性和协方差的判断与理由哪项都正确？",
            stem_en=rf"Let $b={b}$. A point $(X,Y)$ is uniform on the disk $x^2+y^2\le b^2$. Which conclusion about independence and covariance is correctly justified?",
            correct_zh="协方差为零但不独立，两个坐标不能同时超过 $3b/4$",
            correct_en="Zero covariance but dependent, as both coordinates cannot exceed $3b/4$ together",
            distractors_zh=[
                "相互独立且协方差为零，圆盘内密度是常数",
                "协方差为零，故两个坐标必然相互独立",
                "协方差为正且不独立，第一象限的乘积为正",
            ],
            distractors_en=[
                "Independent with zero covariance because the density inside the disk is constant",
                "Zero covariance, which implies that the two coordinates are independent",
                "Positive covariance and dependent because the product is positive in the first quadrant",
            ],
            misc_codes=(
                "up_indep_nonrect_support",
                "up_uncorr_vs_indep_trap",
                "up_joint_pdf_region_lim",
            ),
            explanation_zh="关于两坐标轴的对称性给出 $EX=EY=E(XY)=0$。圆盘有面积为正的右侧和上侧弓形，分别满足 $x>3b/4$ 和 $y>3b/4$，但同时满足时 $x^2+y^2>9b^2/8$，与圆盘条件矛盾。",
            explanation_en="Reflections give $EX=EY=E(XY)=0$. The right and upper caps each have positive area. A point in both would have $x^2+y^2>9b^2/8$, outside the disk.",
            steps_zh=(
                "第1步（对称性）：沿坐标轴反射，成对抵消奇函数积分。",
                "第2步（检验独立）：比较两个弓形的面积与它们的交集。",
                "第3步（区分结论）：两个正概率事件不可能同时发生，因而这里虽不相关却不独立。",
            ),
        )
    a = rng.choice([1, 2, 3])
    return kc_spec(
        stem_zh=rf"设 $a={a}$，$(X,Y)$ 在三角形 $0<x<y<a$ 上均匀分布。以下对独立性的判断和理由哪项都正确？",
        stem_en=rf"Let $a={a}$. A point $(X,Y)$ is uniform on the triangle $0<x<y<a$. Which conclusion about independence is correctly justified?",
        correct_zh="不独立，$X>2a/3$ 与 $Y<a/3$ 各有正概率却不能同现",
        correct_en="Dependent, as $X>2a/3$ and $Y<a/3$ each have positive probability but cannot coincide",
        distractors_zh=[
            "相互独立，三角形内的密度不随坐标变化",
            "相互独立，交换两个坐标时协方差不变",
            "不独立，两个边缘分布的取值区间互不相交",
        ],
        distractors_en=[
            "Independent, since the density inside the triangle is constant",
            "Independent, since interchanging the coordinates preserves the covariance",
            "Dependent, since the two marginal ranges are disjoint",
        ],
        misc_codes=(
            "up_indep_nonrect_support",
            "up_uncorr_vs_indep_trap",
            "up_joint_pdf_region_lim",
        ),
        explanation_zh="两个边缘取值区间均为 $(0,a)$。所选事件各对应一个面积非零的小三角形，交集却为空，故交集概率小于概率之积。独立等价于联合分布函数处处等于两边缘分布函数之积，有联合密度时只需密度等式几乎处处成立。",
        explanation_en="Both coordinates range over $(0,a)$. Each indicated event cuts out a triangle of positive area, yet their intersection is empty. Independence requires CDF factorization everywhere or, for a joint density, density factorization almost everywhere.",
        steps_zh=(
            "第1步（投影）：三角形在两轴上的投影都是 $(0,a)$。",
            "第2步（构造事件）：考察 $X>2a/3$ 和 $Y<a/3$ 能否在 $x<y$ 内相遇。",
            "第3步（检验乘法）：各自概率为正而交集概率为零。独立时密度的正值集在忽略零测集后为直积，两轴上的集合未必都是区间。",
        ),
    )


def _up_u04_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        s_zh = rf"设 $X, Y$ 独立同分布且均服从 $[0, {a}]$ 上的均匀分布，用卷积公式 $f_Z(z) = \int f_X(x) f_Y(z - x)\,dx$ 求和 $Z = X + Y$ 密度时，当 ${a} < z < {2 * a}$ 分段下的 $x$ 积分上下限是："
        s_en = rf"If $X, Y \stackrel{{\text{{iid}}}}{{\sim}} \mathrm{{Uniform}}(0, {a})$, what are the convolution integral limits for $Z=X+Y$ when ${a} < z < {2 * a}$?"
        c_zh = rf"$\int_{{z - {a}}}^{{{a}}} \frac{{1}}{{{a * a}}}\,dx = \frac{{{2 * a} - z}}{{{a * a}}}$"
        c_en = rf"$\int_{{z - {a}}}^{{{a}}} \frac{{1}}{{{a * a}}}\,dx = \frac{{{2 * a} - z}}{{{a * a}}}$"
        d_zh = [
            rf"$\int_0^{{{a}}} \frac{{1}}{{{a * a}}}\,dx = \frac{{1}}{{{a}}}$",
            rf"$\int_0^z \frac{{1}}{{{a * a}}}\,dx = \frac{{z}}{{{a * a}}}$",
            rf"$\int_{{{a}}}^z \frac{{1}}{{{a * a}}}\,dx$",
        ]
        d_en = [
            rf"$\int_0^{{{a}}} \frac{{1}}{{{a * a}}}\,dx = \frac{{1}}{{{a}}}$",
            rf"$\int_0^z \frac{{1}}{{{a * a}}}\,dx = \frac{{z}}{{{a * a}}}$",
            rf"$\int_{{{a}}}^z \frac{{1}}{{{a * a}}}\,dx$",
        ]
        ex_zh = rf"由双支撑域交集 $0 < x < {a}$ 且 $0 < z - x < {a} \iff z - {a} < x < z$，当 ${a}<z<{2 * a}$ 时交集为 $(z-{a}, {a})$，端点取舍不影响积分。"
        ex_en = rf"Intersecting $0<x<{a}$ with $z-{a}<x<z$ for ${a}<z<{2 * a}$ gives $(z-{a}, {a})$. Endpoints do not affect the integral."
    else:
        b = rng.choice([2, 3, 5])
        s_zh = rf"若 $X \sim \mathrm{{Exp}}({b})$ 与 $Y \sim \mathrm{{Exp}}({b})$ 相互独立，指数分布采用率参数（仅 $x>0, y>0$ 时密度非零），按卷积支撑域交集 $x \in \mathrm{{supp}}(X)$ 且 $z - x \in \mathrm{{supp}}(Y)$ 确定 $Z=X+Y$（$z>0$）积分限及密度为："
        s_en = rf"For independent $X, Y \sim \mathrm{{Exp}}({b})$ with rate ${b}$, find the convolution integral limits and PDF of $Z = X + Y$ for $z > 0$:"
        c_zh = rf"限为 $[0, z]$，$f_Z(z) = \int_0^z {b}e^{{-{b}x}} \cdot {b}e^{{-{b}(z-x)}}\,dx = {b * b} z e^{{-{b}z}}$"
        c_en = rf"Limits $[0, z]$, $f_Z(z) = \int_0^z {b}e^{{-{b}x}}\cdot {b}e^{{-{b}(z-x)}}\,dx = {b * b} z e^{{-{b}z}}$"
        d_zh = [
            rf"限为 $[0, \infty)$，$f_Z(z) = {b}e^{{-{b}z}}$",
            rf"限为 $[z, \infty)$，$f_Z(z) = {2 * b}e^{{-{2 * b}z}}$",
            rf"限为 $[0, z]$，$f_Z(z) = {b}z e^{{-{b}z}}$",
        ]
        d_en = [
            rf"Limits $[0, \infty)$, $f_Z(z) = {b}e^{{-{b}z}}$",
            rf"Limits $[z, \infty)$, $f_Z(z) = {2 * b}e^{{-{2 * b}z}}$",
            rf"Limits $[0, z]$, $f_Z(z) = {b}z e^{{-{b}z}}$",
        ]
        ex_zh = rf"$x > 0$ 与 $z - x > 0 \implies 0 < x < z$，积分被积函数恰为与 $x$ 无关的常数 ${b * b}e^{{-{b}z}}$，乘区间长 $z$ 得 ${b * b}ze^{{-{b}z}}$。"
        ex_en = rf"Conditions $x>0$ and $z-x>0$ intersect to $0<x<z$, yielding $\int_0^z {b * b}e^{{-{b}z}}\,dx = {b * b}ze^{{-{b}z}}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_conv_z_bounds_err", "up_rv_func_support_drop", "up_joint_pdf_region_lim"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（列交集不等式）：写出 $x \in \mathrm{supp}(X)$ 与 $z - x \in \mathrm{supp}(Y)$。",
            r"第2步（按 $z$ 分段）：把第二个区间反射后平移 $z$，下限取两个下界的较大者，上限取两个上界的较小者。分段检查上下限次序。",
            r"第3步（积分并验归一）：积分后验证 $\int_{-\infty}^{+\infty} f_Z(z)\,dz = 1$。",
        ),
    )


def _up_u04_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([3, 4, 5])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}}$ 独立同分布且均服从 $[0, 1]$ 上的均匀分布（在 $[0,1]$ 上有 $F(z)=z$），令最大值 $M = \max(X_1, \dots, X_{{{n}}})$、最小值 $N = \min(X_1, \dots, X_{{{n}}})$，则 $z \in [0, 1]$ 上 $F_M(z)$ 与 $F_N(z)$ 分别为："
        s_en = rf"For $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} \mathrm{{Uniform}}(0,1)$, find CDFs $F_M(z)$ of $\max$ and $F_N(z)$ of $\min$ for $z \in [0, 1]$:"
        c_zh = rf"$F_M(z) = z^{{{n}}},\; F_N(z) = 1 - (1 - z)^{{{n}}}$"
        c_en = rf"$F_M(z) = z^{{{n}}},\; F_N(z) = 1 - (1 - z)^{{{n}}}$"
        d_zh = [
            rf"$F_M(z) = 1 - (1 - z)^{{{n}}},\; F_N(z) = z^{{{n}}}$",
            rf"$F_M(z) = z^{{{n}}},\; F_N(z) = (1 - z)^{{{n}}}$",
            rf"$F_M(z) = {n}z,\; F_N(z) = 1 - {n}(1-z)$",
        ]
        d_en = [
            rf"$F_M(z) = 1 - (1 - z)^{{{n}}},\; F_N(z) = z^{{{n}}}$",
            rf"$F_M(z) = z^{{{n}}},\; F_N(z) = (1 - z)^{{{n}}}$",
            rf"$F_M(z) = {n}z,\; F_N(z) = 1 - {n}(1-z)$",
        ]
        ex_zh = rf"$\max \le z \iff$ 全员 $\le z$ 得 $[F(z)]^{n}=z^{n}$；$\min \le z$ 用对立事件 $1 - P(\text{{全员}} > z) = 1 - [1-F(z)]^{n}$。"
        ex_en = rf"$\max \le z$ requires all $X_i \le z$ ($z^{n}$); $\min > z$ requires all $X_i > z$ ($(1-z)^{n}$)."
    else:
        n = rng.choice([3, 4, 6])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}}$ 独立同分布且均服从率参数 $\lambda = 2$ 的指数分布 $\mathrm{{Exp}}(2)$，则最小值 $N = \min(X_1, \dots, X_{{{n}}})$ 的分布及密度（$z>0$）为："
        s_en = rf"If $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} \mathrm{{Exp}}(2)$ with rate 2, find the distribution and PDF of $N = \min(X_1,\dots,X_{{{n}}})$ ($z>0$):"
        c_zh = rf"服从 $\mathrm{{Exp}}({2 * n})$，密度 $f_N(z) = {2 * n} e^{{-{2 * n}z}}$"
        c_en = rf"$\mathrm{{Exp}}({2 * n})$, PDF $f_N(z) = {2 * n} e^{{-{2 * n}z}}$"
        d_zh = [
            r"服从 $\mathrm{Exp}(2)$，密度 $f_N(z) = 2 e^{-2z}$",
            rf"服从 $\mathrm{{Exp}}({2 * n})$，密度 $f_N(z) = e^{{-{2 * n}z}}$",
            rf"服从 $\mathrm{{Exp}}(2/{n})$，密度 $f_N(z) = \frac{{2}}{{{n}}}e^{{-2z/{n}}}$",
        ]
        d_en = [
            r"$\mathrm{Exp}(2)$, PDF $f_N(z) = 2 e^{-2z}$",
            rf"$\mathrm{{Exp}}({2 * n})$, PDF $f_N(z) = e^{{-{2 * n}z}}$",
            rf"$\mathrm{{Exp}}(2/{n})$, PDF $f_N(z) = \frac{{2}}{{{n}}}e^{{-2z/{n}}}$",
        ]
        ex_zh = rf"$P(N > z) = \prod P(X_i > z) = (e^{{-2z}})^{n} = e^{{-{2 * n}z}}$，故 $F_N(z)=1-e^{{-{2 * n}z}}$，求导得 $f_N(z)={2 * n}e^{{-{2 * n}z}}$。"
        ex_en = rf"$P(\min X_i > z) = (e^{{-2z}})^{n} = e^{{-{2 * n}z}}$, so $N \sim \mathrm{{Exp}}({2 * n})$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_max_min_cdf_power", "up_pmf_pdf_norm_const", "up_exp_memoryless_err")
        if unseen
        else ("up_max_min_cdf_power", "up_exp_memoryless_err", "up_pmf_pdf_norm_const"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（最大值直接乘）：$F_M(z) = P(\max X_i \le z) = [F(z)]^n$。",
            r"第2步（最小值取对立）：$F_N(z) = 1 - P(\min X_i > z) = 1 - [1 - F(z)]^n$。",
            r"第3步（求导得密度）：在区间内部对 $F_M(z), F_N(z)$ 求导得到 $f_M(z), f_N(z)$。",
        ),
    )


def _up_u05_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a, b = rng.choice([(2, -3), (3, -2), (4, 5)])
        ex, ey = 5, 4
        c = 7
        ans = a * ex + b * ey + c
        s_zh = rf"设随机变量 $X, Y$ 满足 $E(X) = {ex},\; E(Y) = {ey}$（未说明是否独立），则由期望线性性求 $E[{a}X + ({b})Y + {c}]$ 等于："
        s_en = rf"Given $E(X)={ex}$ and $E(Y)={ey}$ (not necessarily independent), evaluate $E[{a}X + ({b})Y + {c}]$:"
        c_zh = rf"${ans}$"
        c_en = rf"${ans}$"
        d_zh = [
            r"题目未告知 $X, Y$ 是否独立，无法确定该线性组合的期望",
            rf"${a * ex + b * ey}$",
            rf"${a * a * ex + b * b * ey + c}$",
        ]
        d_en = [
            r"Cannot be determined without knowing whether $X$ and $Y$ are independent",
            rf"${a * ex + b * ey}$",
            rf"${a * a * ex + b * b * ey + c}$",
        ]
        ex_zh = rf"期望线性性 $E[aX+bY+c] = aE(X)+bE(Y)+c$ 在期望有限时对任意联合分布都成立，得 ${a}({ex}) + ({b})({ey}) + {c} = {ans}$。"
        ex_en = (
            rf"$E[{a}X+({b})Y+{c}] = {a}({ex})+({b})({ey})+{c} = {ans}$ holds without independence."
        )
    else:
        ex, ey, cov = rng.choice([(2, 3, 4), (3, 4, -2), (5, 3, 4)])
        exy = ex * ey + cov
        s_zh = rf"已知 $E(X) = {ex},\; E(Y) = {ey}$，且协方差 $\mathrm{{Cov}}(X, Y) = {cov}$（非零，故不独立），则乘积期望 $E(XY)$ 等于："
        s_en = rf"Given $E(X)={ex}, E(Y)={ey}$, and $\mathrm{{Cov}}(X,Y)={cov}$, compute $E(XY)$:"
        c_zh = rf"${exy}$"
        c_en = rf"${exy}$"
        d_zh = [
            rf"${ex * ey}$",
            rf"${ex * ey + cov * cov}$",
            rf"${ex + ey + cov}$",
        ]
        d_en = [
            rf"${ex * ey}$",
            rf"${ex * ey + cov * cov}$",
            rf"${ex + ey + cov}$",
        ]
        ex_zh = rf"乘积期望仅在独立（或不相关）时才可拆为 $E(X)E(Y)$；一般情况必须加上协方差：$E(XY) = {ex}\cdot {ey} + ({cov}) = {exy}$。"
        ex_en = (
            rf"In general, $E(XY) = E(X)E(Y) + \mathrm{{Cov}}(X,Y) = {ex}({ey}) + ({cov}) = {exy}$."
        )
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_expect_prod_nonindep", "up_var_scale_no_square", "formula_misapplied")
        if unseen
        else ("up_expect_prod_nonindep", "formula_misapplied", "up_var_scale_no_square"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（期望有限）：$E[aX+bY+c] = aE(X)+bE(Y)+c$ 无需独立性。",
            r"第2步（乘积看协方差）：$E(XY) = E(X)E(Y) + \mathrm{Cov}(X,Y)$，在各期望有限时，协方差为零即可直接相乘。",
            r"第3步（非线性不可换）：若 $g$ 非线性，不能直接把 $E[g(X)]$ 写成 $g(E(X))$。",
        ),
    )


def _up_u05_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([3, 4, 6])
        # X uniform on [0, a]: E[X] = a/2, E[X^2] = a^2/3, Var = a^2/12
        var_f = Fraction(a * a, 12)
        ex2_f = Fraction(a * a, 3)
        s_zh = rf"设 $X \sim U(0, {a})$（连续均匀分布），利用方差计算公式 $\mathrm{{Var}}(X) = E(X^2) - [E(X)]^2$ 计算 $E(X^2)$ 与 $\mathrm{{Var}}(X)$："
        s_en = rf"For $X \sim \mathrm{{Uniform}}(0, {a})$, use $\mathrm{{Var}}(X) = E(X^2) - [E(X)]^2$ to compute $E(X^2)$ and $\mathrm{{Var}}(X)$:"
        c_zh = rf"$E(X^2) = {fmt_frac(ex2_f)},\; \mathrm{{Var}}(X) = {fmt_frac(var_f)}$"
        c_en = rf"$E(X^2) = {fmt_frac(ex2_f)},\; \mathrm{{Var}}(X) = {fmt_frac(var_f)}$"
        d_zh = [
            rf"$E(X^2) = {fmt_frac(Fraction(a * a, 4))},\; \mathrm{{Var}}(X) = 0$",
            rf"$E(X^2) = {fmt_frac(ex2_f)},\; \mathrm{{Var}}(X) = {fmt_frac(ex2_f - Fraction(a, 2))}$",
            rf"$E(X^2) = {fmt_frac(Fraction(a * a, 2))},\; \mathrm{{Var}}(X) = {fmt_frac(Fraction(a * a, 4))}$",
        ]
        d_en = [
            rf"$E(X^2) = {fmt_frac(Fraction(a * a, 4))},\; \mathrm{{Var}}(X) = 0$",
            rf"$E(X^2) = {fmt_frac(ex2_f)},\; \mathrm{{Var}}(X) = {fmt_frac(ex2_f - Fraction(a, 2))}$",
            rf"$E(X^2) = {fmt_frac(Fraction(a * a, 2))},\; \mathrm{{Var}}(X) = {fmt_frac(Fraction(a * a, 4))}$",
        ]
        ex_zh = rf"$E(X)={fmt_frac(Fraction(a, 2))}$，$E(X^2)=\int_0^{a} \frac{{x^2}}{{{a}}}\,dx={fmt_frac(ex2_f)}$，故 $\mathrm{{Var}}(X)={fmt_frac(ex2_f)}-{fmt_frac(Fraction(a * a, 4))}={fmt_frac(var_f)}$。"
        ex_en = rf"$E(X)={fmt_frac(Fraction(a, 2))}$ and $E(X^2)={fmt_frac(ex2_f)}$, so $\mathrm{{Var}}(X) = {fmt_frac(var_f)}$."
    else:
        ex, var = rng.choice([(3, 4), (4, 9), (5, 11)])
        ex2 = var + ex * ex
        s_zh = rf"已知离散随机变量 $X$ 满足 $E(X) = {ex}$ 且 $\mathrm{{Var}}(X) = {var}$，利用方差计算公式 $\mathrm{{Var}}(X) = E(X^2) - [E(X)]^2$ 反求二阶原点矩 $E(X^2)$："
        s_en = rf"If a discrete RV $X$ has $E(X)={ex}$ and $\mathrm{{Var}}(X)={var}$, compute $E(X^2)$:"
        c_zh = rf"${ex2}$"
        c_en = rf"${ex2}$"
        d_zh = [
            rf"${var + ex}$",
            rf"${ex * ex - var}$",
            rf"${var**2 + ex**2}$",
        ]
        d_en = [
            rf"${var + ex}$",
            rf"${ex * ex - var}$",
            rf"${var**2 + ex**2}$",
        ]
        ex_zh = rf"$E(X^2) = \mathrm{{Var}}(X) + [E(X)]^2 = {var} + {ex}^2 = {ex2}$。"
        ex_en = rf"$E(X^2) = \mathrm{{Var}}(X) + [E(X)]^2 = {var} + {ex * ex} = {ex2}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_expect_var_e_x2_err", "up_lotus_nonlinear_swap", "up_var_scale_no_square")
        if unseen
        else ("up_lotus_nonlinear_swap", "up_expect_var_e_x2_err", "up_var_scale_no_square"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（算一阶矩）：先求期望 $E(X)$。",
            r"第2步（用 LOTUS 算 $E(X^2)$）：$\sum x_i^2 p_i$ 或 $\int x^2 f(x)\,dx$（只有方差为零时才等于 $[E(X)]^2$）。",
            r"第3步（套计算恒等式）：$\mathrm{Var}(X) = E(X^2) - [E(X)]^2 \ge 0$（注意减号与平方）。",
        ),
    )


def _up_u05_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        vx, vy, cov = rng.choice([(4, 9, 2), (5, 7, 1), (6, 8, 3)])
        a, b = 2, -3
        ans = a * a * vx + b * b * vy + 2 * a * b * cov
        no_cov = a * a * vx + b * b * vy
        plus_cov = a * a * vx + b * b * vy - 2 * a * b * cov
        s_zh = rf"已知 $\mathrm{{Var}}(X) = {vx},\; \mathrm{{Var}}(Y) = {vy}$，协方差 $\mathrm{{Cov}}(X, Y) = {cov}$，计算线性组合方差 $\mathrm{{Var}}(2X - 3Y)$："
        s_en = rf"Given $\mathrm{{Var}}(X)={vx}, \mathrm{{Var}}(Y)={vy}, \mathrm{{Cov}}(X,Y)={cov}$, compute $\mathrm{{Var}}(2X - 3Y)$:"
        c_zh = rf"${ans}$"
        c_en = rf"${ans}$"
        d_zh = [
            rf"${no_cov}$",
            rf"${plus_cov}$",
            rf"${2 * vx - 3 * vy}$",
        ]
        d_en = [
            rf"${no_cov}$",
            rf"${plus_cov}$",
            rf"${2 * vx - 3 * vy}$",
        ]
        ex_zh = rf"$\mathrm{{Var}}(2X-3Y) = 4\mathrm{{Var}}(X) + 9\mathrm{{Var}}(Y) - 12\mathrm{{Cov}}(X,Y) = {4 * vx} + {9 * vy} - {12 * cov} = {ans}$。"
        ex_en = rf"$4({vx}) + 9({vy}) + 2(2)(-3)({cov}) = {ans}$."
    else:
        vx, vy, cov = rng.choice([(3, 5, 1), (4, 6, 2), (5, 8, 2)])
        # Var(X - Y + 5)
        ans = vx + vy - 2 * cov
        s_zh = rf"若 $\mathrm{{Var}}(X) = {vx},\; \mathrm{{Var}}(Y) = {vy}$ 且 $\mathrm{{Cov}}(X, Y) = {cov}$，则 $\mathrm{{Var}}(X - Y + 5)$ 等于："
        s_en = rf"If $\mathrm{{Var}}(X)={vx}, \mathrm{{Var}}(Y)={vy}, \mathrm{{Cov}}(X,Y)={cov}$, find $\mathrm{{Var}}(X - Y + 5)$:"
        c_zh = rf"${ans}$"
        c_en = rf"${ans}$"
        d_zh = [
            rf"${vx + vy}$",
            rf"${vx + vy + 2 * cov}$",
            rf"${ans**2}$",
        ]
        d_en = [
            rf"${vx + vy}$",
            rf"${vx + vy + 2 * cov}$",
            rf"${ans**2}$",
        ]
        ex_zh = rf"常数平移 $+5$ 方差贡献为 $0$，而 $(-1)^2\mathrm{{Var}}(Y)=\mathrm{{Var}}(Y)$、交叉项带 $2(1)(-1)\mathrm{{Cov}}(X,Y)={-2 * cov}$，得 ${ans}$。"
        ex_en = (
            rf"Constant $+5$ has zero variance; $\mathrm{{Var}}(X-Y) = {vx}+{vy}-2({cov}) = {ans}$."
        )
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_var_sum_drop_cov", "sign_inversion", "up_var_scale_no_square"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（系数全平方）：$\mathrm{Var}(aX+bY+c)$ 中两项方差的系数分别为 $a^2, b^2$，常数 $c$ 消去。",
            r"第2步（展开交叉项）：加上 $2ab\,\mathrm{Cov}(X,Y)$（注意 $a,b$ 带各自正负号）。",
            r"第3步（检查交叉项）：当 $ab\ne0$ 时，交叉项为零当且仅当协方差为零，无须独立。",
        ),
    )


def _up_u06_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice([3, 5, 6])
        b = 2 * a
        c = a * a
        answers = ("$1/4$", "$3/4$", rf"$1/{b}$", f"${fmt_frac(Fraction(1, b * b))}$")
        return kc_spec(
            stem_zh=rf"设 $\mathrm{{Var}}(X)={c}$。由切比雪夫不等式直接算出的 $P(|X-E(X)|\ge {b})$ 上界是多少？",
            stem_en=rf"If $\mathrm{{Var}}(X)={c}$, what upper bound does Chebyshev's inequality give directly for $P(|X-E(X)|\ge {b})$?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_chebyshev_bound_dir", "up_lln_vs_clt_confuse", "up_conv_prob_vs_sure"),
            explanation_zh=rf"取 $\varepsilon={b}$，用方差除以偏差阈值的平方，得 ${c}/{b}^2=1/4$。",
            explanation_en=rf"Divide the variance by the squared threshold to obtain ${c}/{b}^2=1/4$.",
            steps_zh=(
                rf"第1步（辨尾部）：目标是双侧偏离均值至少 ${b}$ 的事件。",
                "第2步（非负化）：对离差平方应用马尔可夫不等式。",
                rf"第3步（代入）：离差平方的期望为 ${c}$，阈值为 ${b}^2$，两者之比给出上界。",
            ),
        )
    c = rng.choice([2, 3, 5])
    return kc_spec(
        stem_zh=rf"随机变量序列满足 $\mathrm{{Var}}(X_i)\le {c}$。用切比雪夫大数定律说明 $\bar X_n-E(\bar X_n)$ 依概率趋于零，补充哪个条件就足够？",
        stem_en=rf"Suppose $\mathrm{{Var}}(X_i)\le {c}$ for all $i$. Which extra condition is sufficient for Chebyshev's weak law to give $\bar X_n-E(\bar X_n)\to0$ in probability?",
        correct_zh="任意不同两项的协方差均为零",
        correct_en="All distinct pairs have covariance zero",
        distractors_zh=[
            "每一项都有相同的有限期望",
            "每项的边缘分布都是标准正态",
            "各项的绝对值几乎处处都不超过 1",
        ],
        distractors_en=[
            "All terms have the same finite mean",
            "Each marginal distribution is standard normal",
            "Every term has absolute value at most 1 almost surely",
        ],
        misc_codes=("up_chebyshev_bound_dir", "up_lln_vs_clt_confuse", "up_conv_prob_vs_sure"),
        explanation_zh=rf"两两不相关使 $\mathrm{{Var}}(\bar X_n)\le {c}/n$，从而偏差达到任意固定正数的概率趋于零。反之，若每项都复制同一个标准正态变量或同一个等概率正负一变量，取平均并不减小波动。",
        explanation_en=rf"Pairwise zero covariances give $\mathrm{{Var}}(\bar X_n)\le {c}/n$. The other conditions allow copies of the same standard normal or fair random sign, whose average retains its variance.",
        steps_zh=(
            "第1步（中心化）：考虑均值相对其期望的偏差。",
            rf"第2步（控制方差）：两两不相关使交叉项消失，平均值的方差至多为 ${c}/n$。",
            rf"第3步（应用不等式）：对任意固定 $\varepsilon>0$，偏差绝对值达到 $\varepsilon$ 的概率至多为 ${c}/(n\varepsilon^2)$，趋于零。",
        ),
    )


def _up_u06_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        mu = rng.choice([20, 40, 60])
        sd = rng.choice([2, 3, 5])
        n = rng.choice([16, 25, 36])
        sq_n = int(math.isqrt(n))
        se = fmt_frac(Fraction(sd, sq_n))
        s_zh = rf"设总体均值 $\mu = {mu}$、标准差 $\sigma = {sd}$，抽取容量 $n = {n}$ 的独立同分布样本。区分样本和 $S_n = \sum_{{i=1}}^{{{n}}} X_i$ 与样本均值 $\bar{{X}}$。在用中心极限定理作近似之前，二者的精确标准差分别是多少？"
        s_en = rf"For $n={n}$ i.i.d. draws with mean $\mu={mu}$ and $\sigma={sd}$, before applying the CLT, find the exact standard deviations of sample sum $S_n$ and sample mean $\bar{{X}}$:"
        c_zh = rf"$\mathrm{{SD}}(S_n) = {sd * sq_n},\; \mathrm{{SD}}(\bar{{X}}) = {se}$"
        c_en = rf"$\mathrm{{SD}}(S_n) = {sd * sq_n},\; \mathrm{{SD}}(\bar{{X}}) = {se}$"
        d_zh = [
            rf"$\mathrm{{SD}}(S_n) = {sd * n},\; \mathrm{{SD}}(\bar{{X}}) = {fmt_frac(Fraction(sd, n))}$",
            rf"$\mathrm{{SD}}(S_n) = {sd},\; \mathrm{{SD}}(\bar{{X}}) = {sd}$",
            rf"$\mathrm{{SD}}(S_n) = {se},\; \mathrm{{SD}}(\bar{{X}}) = {sd * sq_n}$",
        ]
        d_en = [
            rf"$\mathrm{{SD}}(S_n) = {sd * n},\; \mathrm{{SD}}(\bar{{X}}) = {fmt_frac(Fraction(sd, n))}$",
            rf"$\mathrm{{SD}}(S_n) = {sd},\; \mathrm{{SD}}(\bar{{X}}) = {sd}$",
            rf"$\mathrm{{SD}}(S_n) = {se},\; \mathrm{{SD}}(\bar{{X}}) = {sd * sq_n}$",
        ]
        ex_zh = rf"方差加和 $\mathrm{{Var}}(S_n) = n\sigma^2 \implies \mathrm{{SD}}(S_n) = \sqrt{{n}}\sigma = {sd * sq_n}$；样本均值标准误 $\mathrm{{SD}}(\bar{{X}}) = \frac{{\sigma}}{{\sqrt{{n}}}} = {se}$。"
        ex_en = rf"$\mathrm{{Var}}(S_n)=n\sigma^2 \implies \mathrm{{SD}}(S_n)=\sqrt{{n}}\sigma={sd * sq_n}$, while $\mathrm{{SD}}(\bar{{X}})=\sigma/\sqrt{{n}}={se}$."
    else:
        n = rng.choice([25, 36, 49])
        sq_n = int(math.isqrt(n))
        s_zh = rf"某元件平均寿命 $\mu = 100$ 小时、标准差 $\sigma = 10$ 小时，独立同分布地抽检 $n = {n}$ 个。求样本均值 $\bar{{X}}$ 超过 $100 + \frac{{20}}{{{sq_n}}}$ 的近似概率时，对应的标准化阈值等于多少？"
        s_en = rf"For $n={n}$ i.i.d. lifetimes with $\mu=100, \sigma=10$, standardize sample mean threshold $\bar{{X}} = 100 + \frac{{20}}{{{sq_n}}}$:"
        c_zh = r"$Z = 2$"
        c_en = r"$Z = 2$"
        d_zh = [
            rf"$Z = \frac{{2}}{{{sq_n}}}$",
            rf"$Z = {2 * sq_n}$",
            rf"$Z = 2 \cdot {n}$",
        ]
        d_en = [
            rf"$Z = \frac{{2}}{{{sq_n}}}$",
            rf"$Z = {2 * sq_n}$",
            rf"$Z = 2 \cdot {n}$",
        ]
        ex_zh = rf"$\bar{{X}}$ 标准化除以 $\sigma/\sqrt{{n}} = 10/{sq_n}$，故 $Z = \frac{{20/{sq_n}}}{{10/{sq_n}}} = 2$。"
        ex_en = rf"Standardizing $\bar{{X}}$ divides by $\sigma/\sqrt{{n}} = 10/{sq_n}$, giving $Z = 2$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_clt_sqrt_n_scale_err", "up_normal_std_var_sd", "up_lln_vs_clt_confuse"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定目标对象）：看清题目求样本和 $\sum X_i$ 还是样本均值 $\bar{X}$。",
            r"第2步（用对 $\sqrt{n}$）：$\sum X_i$ 标准差为 $\sqrt{n}\sigma$，$\bar{X}$ 标准误为 $\sigma/\sqrt{n}$。",
            r"第3步（区分精确与近似）：标准差公式是精确的。用标准正态近似标准化后的分布时，精度还取决于总体分布和样本量。",
        ),
    )


def _up_u07_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([5, 10, 15])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}}$ 为来自总体 $N(\mu, \sigma^2)$ 的简单随机样本，$\mu,\sigma^2$ 均未知，以下哪个表达式属于合法的「统计量」（不含任何未知总体参数）？"
        s_en = rf"For a sample $X_1,\dots,X_{{{n}}}$ from $N(\mu, \sigma^2)$ with unknown $\mu, \sigma^2$, which expression is a valid statistic?"
        c_zh = rf"$\frac{{1}}{{{n}}} \sum_{{i=1}}^{{{n}}} (X_i - \bar{{X}})^2$"
        c_en = rf"$\frac{{1}}{{{n}}} \sum_{{i=1}}^{{{n}}} (X_i - \bar{{X}})^2$"
        d_zh = [
            r"$\bar{X} - \mu$",
            rf"$\frac{{\bar{{X}} - \mu}}{{\sigma / \sqrt{{{n}}}}}$",
            rf"$\frac{{1}}{{{n} - 1}} \sum_{{i=1}}^{{{n}}} (X_i - \mu)^2$",
        ]
        d_en = [
            r"$\bar{X} - \mu$",
            rf"$\frac{{\bar{{X}} - \mu}}{{\sigma / \sqrt{{{n}}}}}$",
            rf"$\frac{{1}}{{{n} - 1}} \sum_{{i=1}}^{{{n}}} (X_i - \mu)^2$",
        ]
        ex_zh = r"统计量定义为「不含任何未知总体参数的样本函数」，其余三个式子化简后仍依赖未知的 $\mu$ 或 $\sigma$，无法仅由样本算出。"
        ex_en = r"A statistic is a function of the sample alone with zero unknown population parameters ($\mu$ or $\sigma$)."
    else:
        n = rng.choice([8, 12, 20])
        s_zh = rf"按频率学派的观点，对方差有限且为正的总体作简单随机抽样。关于待估总体参数（如 $\mu, \sigma^2$）与容量 $n={n}$ 的样本统计量（如 $\bar{{X}}, S^2$）的根本属性区别，正确的是："
        s_en = rf"For an i.i.d. sample with finite positive population variance, contrast fixed unknown population parameters ($\mu, \sigma^2$) with sample statistics ($\bar{{X}}, S^2$ for $n={n}$):"
        c_zh = (
            r"总体参数是确定但未知的非随机常数；统计量是不含未知参数的随机变量，其分布称为抽样分布"
        )
        c_en = r"Population parameters are fixed unknown constants; statistics are functions of the data alone and have sampling distributions"
        d_zh = [
            r"总体参数 $\mu$ 本身是随机变量，而样本均值 $\bar{X}$ 是确定常数",
            r"只要包含样本 $X_i$ 的任何算式都叫做统计量",
            r"$\bar{X}$ 与 $\mu$ 一样每次抽样取值完全固定不变",
        ]
        d_en = [
            r"Population mean $\mu$ is random while sample mean $\bar{X}$ is fixed",
            r"Any formula involving $X_i$ is a statistic",
            r"$\bar{X}$ takes the exact same value across repeated samples",
        ]
        ex_zh = r"频率学派视角：$\mu, \sigma^2$ 为待估固定真值，随机性来自抽样；统计量随样本而变且可由数据直接算出。"
        ex_en = r"In frequentist inference, parameters are fixed unknown constants while statistics vary randomly across samples."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_param_vs_stat_confuse", "domain_boundary_omitted", "up_sample_var_n_vs_n1"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（扫未知参数）：检查表达式中是否残留未知 $\mu, \sigma, \theta$。",
            r"第2步（区分枢轴量）：含未知参数的量若分布已知且不依赖未知参数，可作为枢轴量构造区间。",
            r"第3步（定随机归属）：统计量是随机变量，总体参数是未知定值。",
        ),
    )


def _up_u07_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 4, 6])
        # sample: [0, a, 2a] -> mean = a, sum (x_i - xbar)^2 = a^2 + 0 + a^2 = 2a^2 -> S^2 = 2a^2 / 2 = a^2
        s_zh = rf"设总体方差有限且为正，简单随机样本的观测值为 $0,\; {a},\; {2 * a}$（样本容量 $n = 3$），求无偏样本方差 $S^2 = \frac{{1}}{{n - 1}} \sum_{{i=1}}^n (x_i - \bar{{x}})^2$ 的精确值："
        s_en = rf"For i.i.d. observations from a population with finite positive variance, given $0, {a}, {2 * a}$ ($n=3$), compute the unbiased sample variance $S^2 = \frac{{1}}{{n-1}}\sum (x_i - \bar{{x}})^2$:"
        wrong_n = fmt_frac(Fraction(2 * a * a, 3))
        c_zh = rf"${a * a}$"
        c_en = rf"${a * a}$"
        d_zh = [
            rf"${wrong_n}$",
            rf"${2 * a * a}$",
            rf"${a}$",
        ]
        d_en = [
            rf"${wrong_n}$",
            rf"${2 * a * a}$",
            rf"${a}$",
        ]
        ex_zh = rf"样本均值 $\bar{{x}} = {a}$，离差平方和 $(0-{a})^2 + ({a}-{a})^2 + ({2 * a}-{a})^2 = {2 * a * a}$，除以 $n-1=2$ 得 $S^2 = {a * a}$。"
        ex_en = rf"Sample mean $\bar{{x}}={a}$, sum of squares is ${2 * a * a}$, and dividing by $n-1=2$ gives $S^2 = {a * a}$."
    else:
        n = rng.choice([5, 10, 12])
        s_zh = rf"总体方差有限且为正。在简单随机样本容量 $n = {n}$ 下计算离差平方和 $\sum_{{i=1}}^{{{n}}} (X_i - \bar{{X}})^2$ 的简算恒等式，并选择使样本方差满足 $E[S^2] = \sigma^2$ 的分母。哪组配对正确？"
        s_en = rf"For an i.i.d. sample with finite positive population variance and size $n = {n}$, give the shortcut identity for $\sum_{{i=1}}^{{{n}}}(X_i - \bar{{X}})^2$ and the unbiased denominator for $S^2$:"
        c_zh = rf"$\sum_{{i=1}}^{{{n}}} X_i^2 - {n}\bar{{X}}^2$，无偏分母为 $n - 1 = {n - 1}$"
        c_en = rf"$\sum_{{i=1}}^{{{n}}} X_i^2 - {n}\bar{{X}}^2$, unbiased denominator $n - 1 = {n - 1}$"
        d_zh = [
            rf"$\sum_{{i=1}}^{{{n}}} X_i^2 - \bar{{X}}^2$，分母为 ${n - 1}$",
            rf"$\sum_{{i=1}}^{{{n}}} X_i^2 - {n}\bar{{X}}^2$，无偏分母为 $n = {n}$",
            rf"$\sum_{{i=1}}^{{{n}}} X_i^2 + {n}\bar{{X}}^2$，分母为 ${n - 1}$",
        ]
        d_en = [
            rf"$\sum_{{i=1}}^{{{n}}} X_i^2 - \bar{{X}}^2$, denominator ${n - 1}$",
            rf"$\sum_{{i=1}}^{{{n}}} X_i^2 - {n}\bar{{X}}^2$, unbiased denominator $n = {n}$",
            rf"$\sum_{{i=1}}^{{{n}}} X_i^2 + {n}\bar{{X}}^2$, denominator ${n - 1}$",
        ]
        ex_zh = rf"$\sum(X_i-\bar{{X}})^2 = \sum X_i^2 - n\bar{{X}}^2$（不可漏乘系数 $n$）；用 $\bar{{X}}$ 代替 $\mu$ 消耗 $1$ 个自由度，故分母为 $n-1={n - 1}$。"
        ex_en = rf"$\sum(X_i-\bar{{X}})^2 = \sum X_i^2 - n\bar{{X}}^2$, and $1$ degree of freedom is lost estimating $\mu$, so divide by $n-1={n - 1}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_expect_var_e_x2_err", "up_sample_var_n_vs_n1", "up_chi2_t_f_dof_err")
        if unseen
        else ("up_sample_var_n_vs_n1", "up_expect_var_e_x2_err", "up_chi2_t_f_dof_err"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（先算样本均值）：$\bar{x} = \frac{1}{n}\sum x_i$。",
            r"第2步（求离差平方和）：用定义或简算式 $\sum x_i^2 - n\bar{x}^2$。",
            r"第3步（除以自由度 $n-1$）：无偏样本方差 $S^2$ 必须除以 $n - 1$。",
        ),
    )


def _up_u07_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([10, 16, 25])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} N(\mu, \sigma^2)$，$\sigma>0$，$S^2$ 为无偏样本方差。利用 Cochran 定理给出的 $\bar{{X}} \perp S^2$（独立性）构造 Student-$t$ 枢轴量，其严格表达式与自由度为："
        s_en = rf"For $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} N(\mu, \sigma^2)$ with $\sigma>0$ and unbiased sample variance $S^2$ independent of $\bar{{X}}$, assemble the Student-$t$ pivot and its degrees of freedom:"
        c_zh = rf"$\frac{{\bar{{X}} - \mu}}{{S / \sqrt{{{n}}}}} \sim t({n - 1})$"
        c_en = rf"$\frac{{\bar{{X}} - \mu}}{{S / \sqrt{{{n}}}}} \sim t({n - 1})$"
        d_zh = [
            rf"$\frac{{\bar{{X}} - \mu}}{{S / \sqrt{{{n}}}}} \sim t({n})$",
            rf"$\frac{{\bar{{X}} - \mu}}{{S / {n}}} \sim t({n - 1})$",
            r"任何非正态总体也保证 $\bar{X}$ 与 $S^2$ 相互独立",
        ]
        d_en = [
            rf"$\frac{{\bar{{X}} - \mu}}{{S / \sqrt{{{n}}}}} \sim t({n})$",
            rf"$\frac{{\bar{{X}} - \mu}}{{S / {n}}} \sim t({n - 1})$",
            r"$\bar{X}$ and $S^2$ are independent for any non-normal distribution as well",
        ]
        ex_zh = rf"由正态样本得到 $\bar{{X}} \perp S^2$，从而 $Z = \frac{{\bar{{X}}-\mu}}{{\sigma/\sqrt{{n}}}}$ 与 $Y = \frac{{({n}-1)S^2}}{{\sigma^2}} \sim \chi^2({n - 1})$ 独立，$\frac{{Z}}{{\sqrt{{Y/({n - 1})}}}} = \frac{{\bar{{X}}-\mu}}{{S/\sqrt{{{n}}}}} \sim t({n - 1})$。"
        ex_en = rf"Normality implies $\bar{{X}} \perp S^2$, yielding $Z/\sqrt{{Y/({n - 1})}} = \frac{{\bar{{X}}-\mu}}{{S/\sqrt{{{n}}}}} \sim t({n - 1})$."
    else:
        n = rng.choice([9, 13, 19])
        s_zh = rf"已知 $X_1, \dots, X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} N(\mu, \sigma^2)$，利用 $\frac{{({n}-1)S^2}}{{\sigma^2}} \sim \chi^2({n - 1})$ 推导无偏样本方差 $S^2$ 的方差 $\mathrm{{Var}}(S^2)$ 等于："
        s_en = rf"Given $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} N(\mu, \sigma^2)$ and $\frac{{({n}-1)S^2}}{{\sigma^2}} \sim \chi^2({n - 1})$, find $\mathrm{{Var}}(S^2)$:"
        c_zh = rf"$\frac{{2\sigma^4}}{{{n - 1}}}$"
        c_en = rf"$\frac{{2\sigma^4}}{{{n - 1}}}$"
        d_zh = [
            rf"$\frac{{2\sigma^4}}{{{n}}}$",
            rf"$\frac{{\sigma^4}}{{{n - 1}}}$",
            rf"$\frac{{2\sigma^2}}{{{n - 1}}}$",
        ]
        d_en = [
            rf"$\frac{{2\sigma^4}}{{{n}}}$",
            rf"$\frac{{\sigma^4}}{{{n - 1}}}$",
            rf"$\frac{{2\sigma^2}}{{{n - 1}}}$",
        ]
        ex_zh = rf"因 $\mathrm{{Var}}(\chi^2(k)) = 2k$，故 $\mathrm{{Var}}\left(\frac{{{n - 1}}}{{\sigma^2}} S^2\right) = 2({n - 1}) \implies \mathrm{{Var}}(S^2) = \frac{{2({n - 1})\sigma^4}}{{({n - 1})^2}} = \frac{{2\sigma^4}}{{{n - 1}}}$。"
        ex_en = rf"Using $\mathrm{{Var}}(\chi^2({n - 1})) = 2({n - 1})$ and scaling by $\frac{{\sigma^4}}{{({n - 1})^2}}$ yields $\frac{{2\sigma^4}}{{{n - 1}}}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_chi2_t_f_dof_err", "up_t_dist_indep_req", "up_normal_sample_indep_general"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（验证正态前提）：正态总体的简单随机样本保证 $\bar{X}$ 与 $S^2$ 独立。",
            r"第2步（分式消 $\sigma$）：分子 $Z\sim N(0,1)$ 与分母 $\sqrt{\chi^2(n-1)/(n-1)}$ 独立相除消去未知 $\sigma$。",
            r"第3步（锁定自由度）：这里两种分布的自由度均为 $n - 1$。反求样本方差的方差时，将卡方变量的方差乘以尺度因子的平方。",
        ),
    )


def _up_u08_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        s_zh = rf"设总体 $X \sim U(-\theta, \theta)$（对称均匀分布，$\theta > 0$ 未知），现抽得样本 $X_1, \dots, X_n$ 且发现一阶总体矩 $E(X) = 0$ 不含 $\theta$。样本二阶原点矩为 $A_2 = {a}$。用二阶原点矩法估计 $\theta$，哪个推导和结果都正确？"
        s_en = rf"For $X \sim \mathrm{{Uniform}}(-\theta, \theta)$ ($E(X)=0$ has no $\theta$), assuming $\theta>0$, derive the second raw moment estimator $\hat{{\theta}}$ (and evaluate when $A_2 = {a}$):"
        c_zh = rf"改用二阶原点矩 $E(X^2) = \frac{{\theta^2}}{{3}} = A_2 \implies \hat{{\theta}} = \sqrt{{3 A_2}}=\sqrt{{{3 * a}}}$"
        c_en = rf"Use second moment $E(X^2) = \theta^2/3 = A_2 \implies \hat{{\theta}} = \sqrt{{3 A_2}}$ ($\sqrt{{{3 * a}}}$)"
        d_zh = [
            r"因一阶矩方程 $0 = \bar{X}$ 解不出 $\theta$，故无法使用矩估计法",
            r"令 $E(X^2) = \frac{\theta^2}{3} = S^2$，即必须使用中心样本方差而不可用 $A_2$",
            rf"令 $E(X^2) = \theta^2 = A_2 \implies \hat{{\theta}} = \sqrt{{A_2}} = \sqrt{{{a}}}$",
        ]
        d_en = [
            r"Method of moments fails whenever $E(X) = 0$",
            r"Must equate $E(X^2)$ to sample variance $S^2$ instead of $A_2$",
            rf"Set $E(X^2) = \theta^2 = A_2 \implies \hat{{\theta}} = \sqrt{{{a}}}$",
        ]
        ex_zh = r"一阶矩不含待估参数时本题可用二阶原点矩 $E(X^2) = \mathrm{Var}(X) + [E(X)]^2 = \frac{(2\theta)^2}{12} = \frac{\theta^2}{3}$，令其等于样本二阶原点矩 $A_2 = \frac{1}{n}\sum X_i^2$。"
        ex_en = r"When $E(X)=0$ is independent of $\theta$, equate $E(X^2)=\theta^2/3$ to the second sample moment $A_2 = \frac{1}{n}\sum X_i^2$."
    else:
        n = rng.choice([4, 5, 8])
        s_zh = rf"设总体 $X \sim N(0, \sigma^2)$（已知均值 $\mu=0$，方差 $\sigma^2$ 未知），由样本容量 $n = {n}$ 构造 $\sigma^2$ 的矩估计量，按二阶原点矩匹配，正确的方程是："
        s_en = rf"For $X \sim N(0, \sigma^2)$ (known $\mu=0$, unknown $\sigma^2$) with $n={n}$, which second raw moment equation gives the MoM estimator of $\sigma^2$?"
        c_zh = (
            rf"用二阶原点矩 $E(X^2) = \sigma^2 = A_2 = \frac{{1}}{{{n}}}\sum_{{i=1}}^{{{n}}} X_i^2$"
        )
        c_en = rf"Second raw moment $E(X^2) = \sigma^2 = A_2 = \frac{{1}}{{{n}}}\sum_{{i=1}}^{{{n}}} X_i^2$"
        d_zh = [
            rf"必须用无偏样本方差 $S^2 = \frac{{1}}{{{n - 1}}}\sum (X_i - \bar{{X}})^2$ 作为二阶原点矩",
            r"一阶矩 $\bar{X} = \sigma^2$",
            rf"$\hat{{\sigma}}^2 = \frac{{1}}{{{n}}}\sum (X_i - \bar{{X}})^2$",
        ]
        d_en = [
            rf"Use unbiased $S^2 = \frac{{1}}{{{n - 1}}}\sum (X_i - \bar{{X}})^2$ as the second raw moment",
            r"First moment $\bar{X} = \sigma^2$",
            rf"$\hat{{\sigma}}^2 = \frac{{1}}{{{n}}}\sum (X_i - \bar{{X}})^2$",
        ]
        ex_zh = r"总体一阶矩 $E(X)=0$ 不含 $\sigma^2$，本题用二阶原点矩 $E(X^2)=\sigma^2$ 匹配样本二阶原点矩 $A_2=\frac{1}{n}\sum X_i^2$。"
        ex_en = r"Since $E(X)=0$ has no $\sigma^2$, equate $E(X^2)=\sigma^2$ to the sample second raw moment $A_2 = \frac{1}{n}\sum X_i^2$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "up_sample_var_n_vs_n1",
            "up_mom_sample_moment_err",
            "up_origin_vs_central_moment",
        )
        if unseen
        else ("up_mom_sample_moment_err", "up_sample_var_n_vs_n1", "up_origin_vs_central_moment"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（查一阶矩）：检查一阶矩能否唯一确定未知参数。若不能，寻找存在且能识别参数的其他矩。",
            r"第2步（升用二阶原点矩）：用 $E(X^2)=\mathrm{Var}(X)+[E(X)]^2$ 匹配样本二阶原点矩 $A_2=\frac{1}{n}\sum X_i^2$。",
            r"第3步（严防混中心矩）：题目要求匹配样本原点矩 $A_k$，不可随意替换成 $S^2$（分母 $n-1$）。",
        ),
    )


def _up_u08_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice([5, 10, 12])
        answers = (
            rf"$\ell'=T/\lambda-{a},\quad\hat\lambda=T/{a}$",
            r"$\ell'=T/\lambda-1,\quad\hat\lambda=T$",
            rf"$\ell'=T/\lambda-{a},\quad\hat\lambda=\max(1,T/{a})$",
            rf"$\ell'={a}/\lambda-T,\quad\hat\lambda={a}/T$",
        )
        return kc_spec(
            stem_zh=rf"取 ${a}$ 个来自泊松分布的独立同分布观测，参数 $\lambda\ge0$，$\lambda=0$ 时在零点退化。设 $T=\sum x_i$。哪一组给出了 $\lambda>0$ 上对数似然的导数和全参数空间上的极大似然估计？",
            stem_en=rf"Take ${a}$ i.i.d. Poisson observations with $\lambda\ge0$, including the point mass at zero when $\lambda=0$. Write $T=\sum x_i$. Which pair gives the log-likelihood derivative for $\lambda>0$ and the MLE over the full parameter space?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "up_mle_log_prod_to_sum",
                "up_mle_second_deriv_skip",
                "up_mle_log_deriv_miss",
            ),
            explanation_zh=rf"在正半轴上对数似然为 $T\ln\lambda-{a}\lambda$ 加常数。若 $T>0$，则 $\ell''=-T/\lambda^2<0$ 且零处似然为零，故最大点为 $T/{a}$。若 $T=0$，似然 $e^{{-{a}\lambda}}$ 递减，在零点最大，结论仍适用。",
            explanation_en=rf"For positive rates the log-likelihood is $T\ln\lambda-{a}\lambda$ plus a constant. If $T>0$, strict concavity and zero likelihood at zero give the maximum at $T/{a}$. For $T=0$, $e^{{-{a}\lambda}}$ is maximal at zero.",
            steps_zh=(
                r"第1步（合并因子）：合并各观测中 $\lambda$ 的幂和指数项。",
                "第2步（求驻点）：总数为正时在正半轴求导，二阶导数为负。",
                "第3步（核对边界）：总数为零时所有观测均为零，直接比较原似然在闭端点和正半轴上的值。",
            ),
        )
    a = rng.choice([4, 6, 8])
    answers = (
        rf"$\ell'={a}/\lambda-T,\quad\hat\lambda={a}/T$",
        r"$\ell'=1/\lambda-T,\quad\hat\lambda=1/T$",
        rf"$\ell'=T-{a}/\lambda,\quad\hat\lambda={a}/T$",
        rf"$\ell'=T/\lambda-{a},\quad\hat\lambda=T/{a}$",
    )
    return kc_spec(
        stem_zh=rf"取 ${a}$ 个独立同分布的正观测值，总体密度为 $f(x;\lambda)=\lambda e^{{-\lambda x}}$（$x>0,\lambda>0$）。令 $T=\sum x_i$，$\ell$ 为对数似然。以下哪个式子同时给出正确的得分函数 $\ell'(\lambda)$ 与率参数的极大似然估计？",
        stem_en=rf"For ${a}$ i.i.d. positive observations with density $f(x;\lambda)=\lambda e^{{-\lambda x}}$ on $x>0$, $\lambda>0$, write $T=\sum x_i$. Which pair gives the log-likelihood derivative and the rate MLE?",
        correct_zh=answers[0],
        correct_en=answers[0],
        distractors_zh=answers[1:],
        distractors_en=answers[1:],
        misc_codes=("up_mle_log_prod_to_sum", "up_mle_second_deriv_skip", "up_mle_log_deriv_miss"),
        explanation_zh=rf"似然 $\lambda^{{{a}}}e^{{-\lambda T}}$ 取对数得 ${a}\ln\lambda-\lambda T$。令导数为零得 ${a}/T$，整个正半轴上 $\ell''=-{a}/\lambda^2<0$，所以这是唯一最大点。",
        explanation_en=rf"The log-likelihood is ${a}\ln\lambda-\lambda T$, strictly concave since $\ell''=-{a}/\lambda^2<0$. Its unique maximum occurs at ${a}/T$.",
        steps_zh=(
            "第1步（连乘）：每个观测贡献一个率参数因子，指数中的观测值相加。",
            "第2步（取对数）：对数项的系数是样本量，线性项的系数是负的观测总和。",
            "第3步（验证最大点）：在正半轴解得分方程并检查对数似然的严格凹性。",
        ),
    )


def _up_u08_t06_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice([4, 6, 8])
        return kc_spec(
            stem_zh=rf"有 ${a}$ 个独立同分布的观测，参数 $\theta>0$。哪一模型的支集边界随参数变化，求极大似然估计时必须保留这个约束？",
            stem_en=rf"With ${a}$ i.i.d. observations and $\theta>0$, which model has a support boundary that moves with the parameter and must be retained in likelihood maximization?",
            correct_zh=r"平移指数分布 $f=e^{-(x-\theta)}\mathbf{1}_{x\ge\theta}$",
            correct_en=r"Shifted exponential $f=e^{-(x-\theta)}\mathbf{1}_{x\ge\theta}$",
            distractors_zh=[
                r"正态分布 $N(\theta,1)$",
                r"率为 $\theta$ 的指数分布 $f=\theta e^{-\theta x}\mathbf{1}_{x>0}$",
                r"泊松分布 $P(X=k)=e^{-\theta}\theta^k/k!$，$k\ge0$ 为整数",
            ],
            distractors_en=[
                r"Normal $N(\theta,1)$",
                r"Exponential $f=\theta e^{-\theta x}\mathbf{1}_{x>0}$ with rate $\theta$",
                r"Poisson $P(X=k)=e^{-\theta}\theta^k/k!$ for integer $k\ge0$",
            ],
            misc_codes=(
                "up_mle_log_deriv_miss",
                "up_mle_second_deriv_skip",
                "up_rv_func_support_drop",
            ),
            explanation_zh=rf"平移指数分布的支集从 $\theta$ 开始。样本使 $0<\theta\le\min x_i$，似然在该区间内与 $e^{{{a}\theta}}$ 成正比。其他三个模型的支集固定。",
            explanation_en=rf"Only the shifted exponential has a moving endpoint. The feasible range is $0<\theta\le\min x_i$, where likelihood is proportional to $e^{{{a}\theta}}$. All other supports are fixed.",
            steps_zh=(
                "第1步（查边界）：区分参数在密度表达式中出现和在取值约束中出现。",
                "第2步（合并约束）：平移指数分布的每个观测都不小于平移量。",
                "第3步（检验单调性）：此时似然随平移量增大，在最小观测值处达到最大。",
            ),
        )
    a = rng.choice([2, 3, 5])
    return kc_spec(
        stem_zh=rf"对独立同分布样本 $1,{a}$ 分别考虑两种密度。甲为 $\theta^{{-1}}\mathbf{{1}}_{{0<x<\theta}}$（$\theta>0$），乙为 $e^{{-(x-\theta)}}\mathbf{{1}}_{{x\ge\theta}}$（$\theta\in\mathbb R$）。按给定密度版本，直接解 $\ell'(\theta)=0$ 会漏掉什么？",
        stem_en=rf"Fit two models separately to the i.i.d. sample $1,{a}$. A uses $\theta^{{-1}}\mathbf{{1}}_{{0<x<\theta}}$ for $\theta>0$. B uses $e^{{-(x-\theta)}}\mathbf{{1}}_{{x\ge\theta}}$ for real $\theta$. With these density versions, what does a stationary-point search miss?",
        correct_zh=r"甲有上确界但无最大值，乙在 $\theta=1$ 取最大值",
        correct_en=r"A has an unattained supremum and B is maximized at $\theta=1$",
        distractors_zh=[
            "两者均在样本均值处取得最大值",
            "两者均无驻点，因此均无最大值",
            rf"甲在 $\theta={a}$ 取最大值，乙在 $\theta=1$ 取最大值",
        ],
        distractors_en=[
            "Both likelihoods attain their maxima at the sample mean",
            "Neither has a stationary point, so neither has a maximum",
            rf"A is maximized at $\theta={a}$ and B at $\theta=1$",
        ],
        misc_codes=("up_mle_log_deriv_miss", "up_mle_second_deriv_skip", "up_rv_func_support_drop"),
        explanation_zh=rf"甲的似然 $\theta^{{-2}}$ 在 $\theta>{a}$ 上递减，端点处似然为零，不能取到上确界。乙的似然在 $\theta\le1$ 上与 $e^{{2\theta}}$ 成正比，递增至可取的右端点。",
        explanation_en=rf"A decreases as $\theta^{{-2}}$ for $\theta>{a}$ and has zero likelihood at the excluded endpoint. B increases proportionally to $e^{{2\theta}}$ for $\theta\le1$ and attains its maximum at the included endpoint.",
        steps_zh=(
            "第1步（保留指示函数）：逐个代入两个样本值，辨认开、闭端点。",
            "第2步（考察单调性）：甲在可行域内递减，乙在可行域内递增。",
            r"第3步（比较端点）：甲若改用 $0<x\le\theta$ 的密度版本才会在样本最大值处取到最大值。",
        ),
    )


def _up_u08_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice([4, 6, 9])
        answers = (
            r"$\theta\ge U,\quad\hat\theta=U$",
            r"$\theta\ge U,\quad\hat\theta=\bar X$",
            r"$\theta\ge U,\quad\hat\theta=2\bar X$",
            r"$\theta\ge L,\quad\hat\theta=L$",
        )
        return kc_spec(
            stem_zh=rf"从 $U(0,\theta)$ 独立抽取 ${a}$ 个正观测值，$\theta>0$ 未知，密度采用 $\theta^{{-1}}\mathbf{{1}}_{{0<x\le\theta}}$。设样本最小值、最大值分别为 $L,U$，均值为 $\bar X$。哪一组给出非零似然的约束和极大似然估计通式？",
            stem_en=rf"For ${a}$ independent positive observations from $U(0,\theta)$ with density $\theta^{{-1}}\mathbf{{1}}_{{0<x\le\theta}}$, write $L,U,\bar X$ for the sample minimum, maximum and mean. Which pair gives the positive-likelihood constraint and the general MLE?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "up_mle_log_deriv_miss",
                "up_mom_vs_mle_confuse",
                "up_rv_func_support_drop",
            ),
            explanation_zh=rf"只有 $\theta\ge U$ 时似然非零，且为 $\theta^{{-{a}}}$，因此在左端点取最大值。$2\bar X$ 来自一阶矩匹配。",
            explanation_en=rf"Likelihood equals $\theta^{{-{a}}}$ for $\theta\ge U$ and zero otherwise. The maximum occurs at the left endpoint. The first moment gives $2\bar X$.",
            steps_zh=(
                "第1步（约束）：每个观测都不能超过右端点。",
                "第2步（单调性）：在可行域内检查似然随右端点的变化方向。",
                "第3步（核对端点）：给定密度在右端点仍为正，故样本最大值是可取的估计。",
            ),
        )
    a = rng.choice([5, 8, 10])
    answers = ("$(L,U)$", "$(U,L)$", r"$(\bar X-\sqrt3 S,\bar X+\sqrt3 S)$", r"$(0,2\bar X)$")
    return kc_spec(
        stem_zh=rf"从均匀分布 $U(\theta_1,\theta_2)$ 抽取 ${a}$ 个独立观测，$\theta_1<\theta_2$ 均未知，密度在两端点也取区间长度的倒数。样本最小值 $L$ 小于最大值 $U$，$S$ 是样本标准差。由似然的指示约束求 $(\hat\theta_1,\hat\theta_2)$，通式是什么？",
        stem_en=rf"Take ${a}$ independent draws from a uniform law with unknown $\theta_1<\theta_2$. Use the constant density including both endpoints. Write $L<U$ for the sample minimum and maximum and $S$ for the sample standard deviation. Which general formula gives the MLE pair?",
        correct_zh=answers[0],
        correct_en=answers[0],
        distractors_zh=answers[1:],
        distractors_en=answers[1:],
        misc_codes=("up_mle_log_deriv_miss", "up_mom_vs_mle_confuse", "up_rv_func_support_drop"),
        explanation_zh=rf"非零似然要求 $\theta_1\le L$ 且 $\theta_2\ge U$，此时似然为 $(\theta_2-\theta_1)^{{-{a}}}$。最短可行区间为 $[L,U]$，长度为正。若样本全等，长度可趋于零，便无有限最大值。",
        explanation_en=rf"The likelihood is $(\theta_2-\theta_1)^{{-{a}}}$ for $\theta_1\le L$ and $\theta_2\ge U$, and zero otherwise. The shortest feasible interval is $[L,U]$. With all observations equal, the likelihood would be unbounded.",
        steps_zh=(
            "第1步（合并约束）：区间要包含全部数据。",
            "第2步（判单调性）：区间越短，非零似然越大。",
            "第3步（检查存在性）：样本极差为正且允许两端点，最短区间才可取到。",
        ),
    )


def _up_u08_t08_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([4, 5, 7])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} U(0, \theta)$，已知最大值统计量 $X_{{({n})}} = \max X_i$ 的期望为 $E[X_{{({n})}}] = \frac{{{n}}}{{{n + 1}}}\theta$。给有偏估计 $X_{{({n})}}$ 乘常数纠偏后的无偏估计量是："
        s_en = rf"For $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} \mathrm{{Uniform}}(0,\theta)$, given $E[\max X_i] = \frac{{{n}}}{{{n + 1}}}\theta$, rescale $\max X_i$ to be unbiased:"
        c_zh = rf"$\hat{{\theta}}_u = \frac{{{n + 1}}}{{{n}}} X_{{({n})}}$"
        c_en = rf"$\hat{{\theta}}_u = \frac{{{n + 1}}}{{{n}}} \max X_i$"
        d_zh = [
            rf"$\hat{{\theta}}_u = \frac{{{n}}}{{{n + 1}}} X_{{({n})}}$",
            rf"$\hat{{\theta}}_u = X_{{({n})}} + \frac{{1}}{{{n}}}$",
            rf"$\hat{{\theta}}_u = \frac{{{n}}}{{{n - 1}}} X_{{({n})}}$",
        ]
        d_en = [
            rf"$\hat{{\theta}}_u = \frac{{{n}}}{{{n + 1}}} \max X_i$",
            rf"$\hat{{\theta}}_u = \max X_i + \frac{{1}}{{{n}}}$",
            rf"$\hat{{\theta}}_u = \frac{{{n}}}{{{n - 1}}} \max X_i$",
        ]
        ex_zh = rf"由于 $X_{{({n})}}$ 几乎必然小于右端点 $\theta$（期望为真值的 $\frac{{{n}}}{{{n + 1}}}$），乘上倒数因子 $\frac{{{n + 1}}}{{{n}}}$ 即实现无偏纠偏。"
        ex_en = rf"Multiplying $\max X_i$ by $\frac{{{n + 1}}}{{{n}}}$ cancels the factor $\frac{{{n}}}{{{n + 1}}}$ in the expectation, yielding $E[\hat{{\theta}}_u] = \theta$."
    else:
        n = rng.choice([6, 8, 12])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} N(\mu, \sigma^2)$，均值和方差均未知，极大似然估计给出 $\hat{{\sigma}}^2_{{\text{{MLE}}}} = \frac{{1}}{{{n}}}\sum_{{i=1}}^{{{n}}} (X_i - \bar{{X}})^2$，检验其无偏性并乘常数纠偏得到无偏估计为："
        s_en = rf"For $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} N(\mu,\sigma^2)$, with both parameters unknown, assess and rescale the MLE $\hat{{\sigma}}^2_{{\text{{MLE}}}} = \frac{{1}}{{{n}}}\sum(X_i-\bar{{X}})^2$ to make it unbiased:"
        c_zh = rf"$E[\hat{{\sigma}}^2_{{\text{{MLE}}}}] = \frac{{{n - 1}}}{{{n}}}\sigma^2$，乘 $\frac{{{n}}}{{{n - 1}}}$ 纠偏得 $S^2 = \frac{{1}}{{{n - 1}}}\sum (X_i - \bar{{X}})^2$"
        c_en = rf"$E[\hat{{\sigma}}^2_{{\text{{MLE}}}}] = \frac{{{n - 1}}}{{{n}}}\sigma^2$ (biased); multiply by $\frac{{{n}}}{{{n - 1}}}$ to get $S^2$"
        d_zh = [
            r"$\hat{\sigma}^2_{\text{MLE}}$ 本身就已经满足 $E[\hat{\sigma}^2_{\text{MLE}}] = \sigma^2$",
            rf"乘以 $\frac{{{n - 1}}}{{{n}}}$ 即可纠偏",
            rf"加常数 $\frac{{1}}{{{n}}}$ 即可纠偏",
        ]
        d_en = [
            r"$\hat{\sigma}^2_{\text{MLE}}$ is already unbiased",
            rf"Multiply by $\frac{{{n - 1}}}{{{n}}}$ to remove bias",
            rf"Add $\frac{{1}}{{{n}}}$ to remove bias",
        ]
        ex_zh = rf"因 $E[\sum(X_i-\bar{{X}})^2] = ({n}-1)\sigma^2$，故除 ${n}$ 有偏，乘上 $\frac{{{n}}}{{{n - 1}}}$ 转化为无偏样本方差 $S^2$。"
        ex_en = rf"Since $E[\sum(X_i-\bar{{X}})^2]=({n}-1)\sigma^2$, multiplying $\hat{{\sigma}}^2_{{\text{{MLE}}}}$ by $\frac{{{n}}}{{{n - 1}}}$ produces unbiased $S^2$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_sample_var_n_vs_n1", "up_mle_var_biased_n", "domain_boundary_omitted")
        if unseen
        else ("up_mle_var_biased_n", "domain_boundary_omitted", "up_sample_var_n_vs_n1"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（算期望检无偏）：计算 $E(\hat{\theta})$ 是否恒等于真值 $\theta$。",
            r"第2步（定比例偏差）：若 $E(\hat{\theta}) = c\,\theta$（$c\ne 0,1$ 为已知常数且 $\theta>0$），则属于有偏估计。",
            r"第3步（乘倒数纠偏）：构造 $\tilde{\theta} = \frac{1}{c}\hat{\theta}$ 使 $E(\tilde{\theta})=\theta$。",
        ),
    )


def _up_u08_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice([2, 3, 4])
        return kc_spec(
            stem_zh=rf"对每个样本量 $n$，估计量 $\hat\theta_n$ 满足 $E\hat\theta_n=\theta+{a}/n$ 和 $\mathrm{{Var}}(\hat\theta_n)={a}/n$。如何判断它的偏差与相合性？",
            stem_en=rf"For every sample size $n$, $E\hat\theta_n=\theta+{a}/n$ and $\mathrm{{Var}}(\hat\theta_n)={a}/n$. Determine its bias and consistency.",
            correct_zh="有限样本有偏但相合",
            correct_en="Biased at finite sample sizes but consistent",
            distractors_zh=[
                "无偏且相合",
                "有限样本有偏且不相合",
                "仅当某个有限样本量下方差已为零才相合",
            ],
            distractors_en=[
                "Unbiased and consistent",
                "Biased at finite sample sizes and inconsistent",
                "Consistent only if the variance is zero at some finite sample size",
            ],
            misc_codes=(
                "up_consistency_vs_unbiased",
                "up_mle_var_biased_n",
                "up_chebyshev_bound_dir",
            ),
            explanation_zh=rf"偏差 ${a}/n$ 非零，而均方误差 $({a}/n)^2+{a}/n$ 趋于零。对误差平方用马尔可夫不等式可得依概率收敛。",
            explanation_en=rf"The bias ${a}/n$ is nonzero but the mean squared error $({a}/n)^2+{a}/n$ tends to zero. Apply Markov's inequality to the squared error.",
            steps_zh=(
                "第1步（有限样本）：将估计量期望减去真值。",
                "第2步（均方误差）：把偏差平方和方差相加。",
                "第3步（收敛性）：用均方误差除以正阈值的平方，控制绝对误差超过该阈值的概率。",
            ),
        )
    a = rng.choice([20, 50, 100])
    return kc_spec(
        stem_zh=rf"从均值未知、方差 $\sigma^2>0$ 未知的正态总体独立同分布抽样，令样本量 $n$ 从 ${a}$ 起逐渐增大。用 $X_1$ 估计均值，用极大似然估计 $V_n=n^{{-1}}\sum(X_i-\bar X)^2$ 估计方差。两者的无偏性与相合性如何？",
        stem_en=rf"For an i.i.d. normal sample with unknown mean and unknown positive variance, let $n$ increase from ${a}$. Compare $X_1$ for the mean and the MLE $V_n=n^{{-1}}\sum(X_i-\bar X)^2$ for the variance in terms of bias and consistency.",
        correct_zh="$X_1$ 无偏但不相合，$V_n$ 有偏但相合",
        correct_en="$X_1$ is unbiased but inconsistent, $V_n$ biased but consistent",
        distractors_zh=[
            "两者都无偏且都相合",
            "$X_1$ 无偏但不相合，$V_n$ 无偏且相合",
            "$X_1$ 无偏且相合，$V_n$ 有偏且不相合",
        ],
        distractors_en=[
            "Both are unbiased and consistent",
            "$X_1$ is unbiased but inconsistent, $V_n$ unbiased and consistent",
            "$X_1$ is unbiased and consistent, $V_n$ biased and inconsistent",
        ],
        misc_codes=("up_consistency_vs_unbiased", "up_mle_var_biased_n", "up_chebyshev_bound_dir"),
        explanation_zh=r"$EX_1=\mu$，但 $P(|X_1-\mu|>\sigma)$ 是固定正数。$EV_n=(1-1/n)\sigma^2$，而 $V_n$ 是二阶样本原点矩减样本均值平方，由大数定律依概率趋于 $\sigma^2$。",
        explanation_en=r"$EX_1=\mu$, yet $P(|X_1-\mu|>\sigma)$ stays positive and constant. Although $EV_n=(1-1/n)\sigma^2$, the law of large numbers applied to both raw moments yields consistency.",
        steps_zh=(
            "第1步（期望）：分别计算两个估计量在有限样本下的期望。",
            "第2步（偏差事件）：固定偏差阈值，检查只用第一次观测时的概率是否变化。",
            "第3步（大数定律）：分别考察样本二阶原点矩和样本均值的依概率极限。",
        ),
    )


def _up_u09_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        conf = rng.choice([90, 95, 99])
        s_zh = rf"用覆盖率恰为 ${conf}\%$ 的方法估计总体均值 $\mu$，本次得到的置信区间为 $[12.4,\; 15.8]$。关于该置信区间的严格频率学派诠释，下列叙述完全正确的是："
        s_en = rf"An interval from a procedure with exact ${conf}\%$ coverage for population mean $\mu$ is $[12.4, 15.8]$. Which frequentist interpretation is correct?"
        c_zh = rf"独立重复抽样时，覆盖真值 $\mu$ 的区间比例长期趋于 ${conf}\%$；具体区间 $[12.4, 15.8]$ 要么包含 $\mu$，要么不包含"
        c_en = rf"With independent repetitions, the fraction covering fixed $\mu$ tends to ${conf}\%$; this specific $[12.4, 15.8]$ either contains $\mu$ or not"
        d_zh = [
            rf"未知参数 $\mu$ 落入具体区间 $[12.4, 15.8]$ 的概率恰好等于 ${conf}\%$",
            rf"未来抽取的单个新样本观测值有 ${conf}\%$ 的概率落入 $[12.4, 15.8]$",
            rf"均值 $\mu$ 是一个随机变量，以 ${conf}\%$ 概率在 $[12.4, 15.8]$ 之间波动",
        ]
        d_en = [
            rf"The probability that $\mu$ lies inside $[12.4, 15.8]$ is ${conf}\%$",
            rf"${conf}\%$ of future individual observations fall in $[12.4, 15.8]$",
            rf"The parameter $\mu$ varies randomly within $[12.4, 15.8]$ with probability ${conf}\%$",
        ]
        ex_zh = rf"定值参数 $\mu$ 非随机，随机性在抽样产生的置信区间端点 $[\hat{{\theta}}_L, \hat{{\theta}}_U]$；一旦代入具体数据变成定数区间，该区间的覆盖指示量已固定。方法的置信水平仍为「 ${conf}\%$」。"
        ex_en = rf"$\mu$ is a fixed constant, not a random variable; coverage probability ${conf}\%$ applies to the random interval procedure before observing data."
    else:
        n_rep = rng.choice([100, 200, 1000])
        s_zh = rf"若用相同程序独立重复抽样 ${n_rep}$ 次，每次构造参数 $\theta$ 的精确 $95\%$ 置信区间，则关于这些区间与参数 $\theta$ 的频率诠释正确的是："
        s_en = rf"If we draw ${n_rep}$ independent samples and construct an exact $95\%$ confidence interval for $\theta$ each time, what does $95\%$ refer to?"
        c_zh = rf"期望有 ${round(0.95 * n_rep):g}$ 个随机区间会覆盖固定真值 $\theta$"
        c_en = rf"In expectation, ${round(0.95 * n_rep):g}$ of those ${n_rep}$ random intervals cover the fixed parameter $\theta$"
        d_zh = [
            r"参数 $\theta$ 会在每次抽样时以 $95\%$ 概率跳进同一个区间",
            r"每个区间内部都包含 $95\%$ 的总体个体数据",
            rf"这 ${n_rep}$ 个区间必定全部精确等于同一个数值区间",
        ]
        d_en = [
            r"Parameter $\theta$ jumps inside a single fixed interval with $95\%$ probability",
            r"Each interval encloses $95\%$ of the population individuals",
            rf"All ${n_rep}$ intervals have identical numerical endpoints",
        ]
        ex_zh = r"置信水平 $1-\alpha = 0.95$ 刻画的是长期重复抽样下随机区间覆盖固定参数 $\theta$ 的相对频率（约 $95\%$）。"
        ex_en = r"Confidence level $0.95$ is the long-run coverage frequency of the random interval estimator over repeated samples."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "up_param_vs_stat_confuse",
            "domain_boundary_omitted",
            "up_ci_prob_interp_fallacy",
        )
        if unseen
        else ("up_ci_prob_interp_fallacy", "domain_boundary_omitted", "up_param_vs_stat_confuse"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定随机角色）：参数 $\theta$ 是固定常数，区间端点 $[L(X), U(X)]$ 才是随机变量。",
            r"第2步（区分前与后）：精确区间在抽样前满足 $P(L \le \theta \le U) = 1-\alpha$；代入数据后只说置信水平。",
            r"第3步（排除数据占比误区）：置信区间针对参数 $\theta$，不是样本个体分布范围。",
        ),
    )


def _up_u09_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n, x_bar, s = rng.choice([(16, 50, 4), (25, 60, 5), (9, 40, 3)])
        sq_n = int(math.isqrt(n))
        se = fmt_frac(Fraction(s, sq_n))
        s_zh = rf"总体 $X \sim N(\mu, \sigma^2)$（方差 $\sigma^2$ 未知），测得容量 $n = {n}$ 简单随机样本的均值 $\bar{{x}} = {x_bar}$、样本标准差 $s = {s}$，构造 $\mu$ 的 $95\%$ 等尾置信区间（分位数下标表示上尾概率）为："
        s_en = rf"From $n={n}$ i.i.d. normal draws (unknown $\sigma^2$) with $\bar{{x}}={x_bar}$ and sample SD $s={s}$, construct the equal-tailed $95\%$ CI for $\mu$ using upper-tail quantiles:"
        c_zh = rf"${x_bar} \pm t_{{0.025}}({n - 1}) \cdot {se}$"
        c_en = rf"${x_bar} \pm t_{{0.025}}({n - 1}) \cdot {se}$"
        d_zh = [
            rf"${x_bar} \pm z_{{0.025}} \cdot {se}$",
            rf"${x_bar} \pm t_{{0.025}}({n}) \cdot {se}$",
            rf"${x_bar} \pm t_{{0.05}}({n - 1}) \cdot {se}$",
        ]
        d_en = [
            rf"${x_bar} \pm z_{{0.025}} \cdot {se}$",
            rf"${x_bar} \pm t_{{0.025}}({n}) \cdot {se}$",
            rf"${x_bar} \pm t_{{0.05}}({n - 1}) \cdot {se}$",
        ]
        ex_zh = rf"未知 $\sigma^2$ 时用 $s={s}$ 代替 $\sigma$，枢轴量服从自由度 $n-1={n - 1}$ 的 $t$ 分布，半宽为 $t_{{0.025}}({n - 1})\frac{{{s}}}{{\sqrt{{{n}}}}} = t_{{0.025}}({n - 1})\cdot {se}$。"
        ex_en = rf"With unknown $\sigma$, use $t_{{0.025}}({n - 1})$ and standard error $s/\sqrt{{{n}}} = {se}$."
    else:
        a = rng.choice([2, 4, 6])
        # sample: [10-a, 10, 10, 10+a] -> n=4, xbar=10, sumsq=2a^2, s^2=2a^2/3
        s_zh = rf"已知正态总体（$\sigma^2$ 未知）的简单随机样本为 ${10 - a},\; 10,\; 10,\; {10 + a}$（$n=4$），为构造 $\mu$ 的 $95\%$ $t$ 置信区间，算得 $\bar{{x}}$、样本标准差 $s$ 与 $t$ 分布自由度分别为："
        s_en = rf"For an i.i.d. normal sample ${10 - a}, 10, 10, {10 + a}$ ($n=4$, unknown $\sigma^2$), compute $\bar{{x}}$, $s$, and $t$-CI df:"
        s_str = rf"\sqrt{{\frac{{{2 * a * a}}}{{3}}}}"
        c_zh = rf"$\bar{{x}} = 10,\; s = {s_str},\; \mathrm{{df}} = 3$"
        c_en = rf"$\bar{{x}} = 10,\; s = {s_str},\; \mathrm{{df}} = 3$"
        d_zh = [
            rf"$\bar{{x}} = 10,\; s = \sqrt{{\frac{{{2 * a * a}}}{{4}}}},\; \mathrm{{df}} = 4$",
            rf"$\bar{{x}} = 10,\; s = {s_str},\; \mathrm{{df}} = 4$",
            rf"$\bar{{x}} = 10,\; s = \frac{{{2 * a * a}}}{{3}},\; \mathrm{{df}} = 3$",
        ]
        d_en = [
            rf"$\bar{{x}} = 10,\; s = \sqrt{{\frac{{{2 * a * a}}}{{4}}}},\; \mathrm{{df}} = 4$",
            rf"$\bar{{x}} = 10,\; s = {s_str},\; \mathrm{{df}} = 4$",
            rf"$\bar{{x}} = 10,\; s = \frac{{{2 * a * a}}}{{3}},\; \mathrm{{df}} = 3$",
        ]
        ex_zh = rf"样本均值 $\bar{{x}}=10$，离差平方和 $(-{a})^2+0+0+{a}^2={2 * a * a}$，除以 $n-1=3$ 再开方得 $s = {s_str}$，对应 $t(3)$ 分布。"
        ex_en = rf"$\bar{{x}}=10$, sum of squares ${2 * a * a}$, so dividing by $n-1=3$ and taking the square root gives $s={s_str}$ and $t(3)$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_sample_var_n_vs_n1", "up_chi2_t_f_dof_err", "up_ci_known_vs_unknown_s")
        if unseen
        else ("up_ci_known_vs_unknown_s", "up_chi2_t_f_dof_err", "up_sample_var_n_vs_n1"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（算 $\bar{x}$ 与样本标准差 $s$）：用 $n-1$ 算 $s^2$ 后开方得样本标准差 $s$。",
            r"第2步（选定 $t$ 枢轴量）：这里总体正态且 $\sigma$ 未知，等尾区间用上侧分位数 $t_{\alpha/2}(n-1)$。",
            r"第3步（拼写完整区间）：$\bar{x} \pm t_{\alpha/2}(n-1)\frac{s}{\sqrt{n}}$。",
        ),
    )


def _up_u09_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([10, 15, 20])
        s_zh = rf"设正态总体均值 $\mu$ 未知，由容量 $n = {n}$ 的简单随机样本（无偏样本方差 $s^2>0$）构造方差 $\sigma^2$ 的 $1 - \alpha$ 双侧等尾置信区间。分位数下标表示上尾概率。由枢轴量 $\frac{{({n}-1)S^2}}{{\sigma^2}} \sim \chi^2({n}-1)$ 倒数反解后，正确区间（注意左右分位数大小）为："
        s_en = rf"Using upper-tail quantiles for an i.i.d. normal sample of size $n={n}$ (unknown $\mu$) and positive unbiased sample variance $s^2$, invert $\frac{{({n}-1)S^2}}{{\sigma^2}} \sim \chi^2({n}-1)$ to find the equal-tailed $1-\alpha$ CI for $\sigma^2$:"
        c_zh = rf"$\left[\frac{{{n - 1}\, s^2}}{{\chi^2_{{\alpha/2}}({n - 1})}},\; \frac{{{n - 1}\, s^2}}{{\chi^2_{{1-\alpha/2}}({n - 1})}}\right]$"
        c_en = rf"$\left[\frac{{{n - 1}\, s^2}}{{\chi^2_{{\alpha/2}}({n - 1})}},\; \frac{{{n - 1}\, s^2}}{{\chi^2_{{1-\alpha/2}}({n - 1})}}\right]$"
        d_zh = [
            rf"$\left[\frac{{{n - 1}\, s^2}}{{\chi^2_{{1-\alpha/2}}({n - 1})}},\; \frac{{{n - 1}\, s^2}}{{\chi^2_{{\alpha/2}}({n - 1})}}\right]$",
            rf"$\left[\frac{{{n}\, s^2}}{{\chi^2_{{\alpha/2}}({n})}},\; \frac{{{n}\, s^2}}{{\chi^2_{{1-\alpha/2}}({n})}}\right]$",
            rf"$\left[\frac{{s^2}}{{\chi^2_{{\alpha/2}}({n - 1})}},\; \frac{{s^2}}{{\chi^2_{{1-\alpha/2}}({n - 1})}}\right]$",
        ]
        d_en = [
            rf"$\left[\frac{{{n - 1}\, s^2}}{{\chi^2_{{1-\alpha/2}}({n - 1})}},\; \frac{{{n - 1}\, s^2}}{{\chi^2_{{\alpha/2}}({n - 1})}}\right]$",
            rf"$\left[\frac{{{n}\, s^2}}{{\chi^2_{{\alpha/2}}({n})}},\; \frac{{{n}\, s^2}}{{\chi^2_{{1-\alpha/2}}({n})}}\right]$",
            rf"$\left[\frac{{s^2}}{{\chi^2_{{\alpha/2}}({n - 1})}},\; \frac{{s^2}}{{\chi^2_{{1-\alpha/2}}({n - 1})}}\right]$",
        ]
        ex_zh = rf"上侧分位数记号满足 $\chi^2_{{\alpha/2}} > \chi^2_{{1-\alpha/2}}$；对 $\chi^2_{{1-\alpha/2}} \le \frac{{({n}-1)s^2}}{{\sigma^2}} \le \chi^2_{{\alpha/2}}$ 取倒数不等号反向，故大除数放左、小除数放右。"
        ex_en = r"Since $\chi^2_{\alpha/2} > \chi^2_{1-\alpha/2}$, taking reciprocals reverses inequalities, putting the larger quantile in the left denominator."
    else:
        n = rng.choice([12, 16, 25])
        s_zh = rf"正态总体均值未知，简单随机样本容量 $n = {n}$，无偏样本方差 $s^2>0$，若上侧卡方分位数为 $\chi^2_{{0.025}}({n - 1}) = a$、$\chi^2_{{0.975}}({n - 1}) = b$（已知 $a > b > 0$），则总体标准差 $\sigma$ 的 $95\%$ 置信区间上下限是："
        s_en = rf"For an i.i.d. normal sample (unknown mean, $n={n}$, unbiased sample variance $s^2>0$) with upper chi-square quantiles $\chi^2_{{0.025}}({n - 1})=a > \chi^2_{{0.975}}({n - 1})=b > 0$, find the $95\%$ CI for $\sigma$:"
        c_zh = rf"$\left[\sqrt{{\frac{{{n - 1}\, s^2}}{{a}}}},\; \sqrt{{\frac{{{n - 1}\, s^2}}{{b}}}}\right]$"
        c_en = rf"$\left[\sqrt{{\frac{{{n - 1}\, s^2}}{{a}}}},\; \sqrt{{\frac{{{n - 1}\, s^2}}{{b}}}}\right]$"
        d_zh = [
            rf"$\left[\sqrt{{\frac{{{n - 1}\, s^2}}{{b}}}},\; \sqrt{{\frac{{{n - 1}\, s^2}}{{a}}}}\right]$",
            rf"$\left[\frac{{{n - 1}\, s}}{{a}},\; \frac{{{n - 1}\, s}}{{b}}\right]$",
            rf"$\left[\sqrt{{\frac{{{n}\, s^2}}{{a}}}},\; \sqrt{{\frac{{{n}\, s^2}}{{b}}}}\right]$",
        ]
        d_en = [
            rf"$\left[\sqrt{{\frac{{{n - 1}\, s^2}}{{b}}}},\; \sqrt{{\frac{{{n - 1}\, s^2}}{{a}}}}\right]$",
            rf"$\left[\frac{{{n - 1}\, s}}{{a}},\; \frac{{{n - 1}\, s}}{{b}}\right]$",
            rf"$\left[\sqrt{{\frac{{{n}\, s^2}}{{a}}}},\; \sqrt{{\frac{{{n}\, s^2}}{{b}}}}\right]$",
        ]
        ex_zh = r"先得 $\sigma^2$ 区间（大除数 $a$ 放左，小除数 $b$ 放右），再对区间两端整体开平方根即得 $\sigma$ 置信区间。"
        ex_en = rf"Divide $({n}-1)s^2$ by larger quantile $a$ on the left and smaller $b$ on the right, then take square roots for $\sigma$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_ci_var_chi2_bounds_swap", "formula_misapplied", "up_chi2_t_f_dof_err")
        if unseen
        else ("up_ci_var_chi2_bounds_swap", "up_chi2_t_f_dof_err", "formula_misapplied"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定 $\chi^2$ 枢轴量）：$\frac{(n-1)S^2}{\sigma^2} \sim \chi^2(n-1)$。",
            r"第2步（比大小定方向）：$\chi^2_{\alpha/2} > \chi^2_{1-\alpha/2}$，倒数反解时大除数放左、小除数放右。",
            r"第3步（按需开平方）：若求 $\sigma$ 而非 $\sigma^2$，对整个区间两端开方。",
        ),
    )


def _up_u09_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n1, n2 = rng.choice([(10, 12), (8, 10), (12, 16)])
        df = n1 + n2 - 2
        s_zh = rf"设两独立正态总体方差未知但相等（$\sigma_1^2 = \sigma_2^2$），样本容量分别为 $n_1 = {n1}, n_2 = {n2}$，样本方差为 $S_1^2, S_2^2$。求均值差 $\mu_1 - \mu_2$ 置信区间所用的合并方差 $S_w^2$ 与 $t$ 分布自由度分别为："
        s_en = rf"Two independent normal samples ($n_1={n1}, n_2={n2}$) have unknown equal variances ($\sigma_1^2=\sigma_2^2$). Find pooled variance $S_w^2$ and $t$ df for $\mu_1-\mu_2$:"
        c_zh = rf"$S_w^2 = \frac{{({n1}-1)S_1^2 + ({n2}-1)S_2^2}}{{{df}}}$，自由度为 $n_1 + n_2 - 2 = {df}$"
        c_en = rf"$S_w^2 = \frac{{({n1}-1)S_1^2 + ({n2}-1)S_2^2}}{{{df}}}$, $\mathrm{{df}} = {df}$"
        d_zh = [
            rf"$S_w^2 = \frac{{S_1^2 + S_2^2}}{{2}}$，自由度为 ${df}$",
            rf"$S_w^2 = \frac{{({n1}-1)S_1^2 + ({n2}-1)S_2^2}}{{{df}}}$，自由度为 ${n1 + n2}$",
            rf"$S_w^2 = \frac{{S_1^2}}{{{n1}}} + \frac{{S_2^2}}{{{n2}}}$，自由度为 ${df}$",
        ]
        d_en = [
            rf"$S_w^2 = \frac{{S_1^2 + S_2^2}}{{2}}$, $\mathrm{{df}} = {df}$",
            rf"$S_w^2 = \frac{{({n1}-1)S_1^2 + ({n2}-1)S_2^2}}{{{df}}}$, $\mathrm{{df}} = {n1 + n2}$",
            rf"$S_w^2 = \frac{{S_1^2}}{{{n1}}} + \frac{{S_2^2}}{{{n2}}}$, $\mathrm{{df}} = {df}$",
        ]
        ex_zh = rf"合并方差按自由度 $n_1-1$ 与 $n_2-1$ 加权平均，分母与 $t$ 分布自由度均为 $n_1 + n_2 - 2 = {df}$。"
        ex_en = rf"Pooled variance weights $S_1^2, S_2^2$ by $(n_1-1)$ and $(n_2-1)$ over total df $= {df}$."
    else:
        n1, n2 = rng.choice([(5, 7), (6, 8), (9, 11)])
        df = n1 + n2 - 2
        s_zh = rf"两个独立正态样本来自等方差总体（$n_1={n1}, n_2={n2}$，自由度 ${df}$），已算得合并标准差 $S_w$，则 $\mu_1 - \mu_2$ 的 $1-\alpha$ 置信区间标准误（乘在上侧分位数 $t_{{\alpha/2}}({df})$ 后的因子）为："
        s_en = rf"With pooled SD $S_w$ from independent normal samples with common variance, $n_1={n1}, n_2={n2}$ ($\mathrm{{df}}={df}$), give the standard error factor multiplying the upper critical value $t_{{\alpha/2}}({df})$:"
        c_zh = rf"$S_w \sqrt{{\frac{{1}}{{{n1}}} + \frac{{1}}{{{n2}}}}}$"
        c_en = rf"$S_w \sqrt{{\frac{{1}}{{{n1}}} + \frac{{1}}{{{n2}}}}}$"
        d_zh = [
            rf"$S_w \sqrt{{\frac{{1}}{{{n1} + {n2}}}}}$",
            rf"$S_w \left(\frac{{1}}{{{n1}}} + \frac{{1}}{{{n2}}}\right)$",
            rf"$\sqrt{{\frac{{S_w^2}}{{{n1}}} - \frac{{S_w^2}}{{{n2}}}}}$",
        ]
        d_en = [
            rf"$S_w \sqrt{{\frac{{1}}{{{n1} + {n2}}}}}$",
            rf"$S_w \left(\frac{{1}}{{{n1}}} + \frac{{1}}{{{n2}}}\right)$",
            rf"$\sqrt{{\frac{{S_w^2}}{{{n1}}} - \frac{{S_w^2}}{{{n2}}}}}$",
        ]
        ex_zh = rf"独立样本差 $\bar{{X}}-\bar{{Y}}$ 方差等于方差之和 $\sigma^2\left(\frac{{1}}{{n_1}}+\frac{{1}}{{n_2}}\right)$，用 $S_w^2$ 估计共同方差再开方得 $S_w\sqrt{{\frac{{1}}{{{n1}}}+\frac{{1}}{{{n2}}}}}$。"
        ex_en = rf"$\mathrm{{Var}}(\bar{{X}}-\bar{{Y}})=\sigma^2(1/n_1 + 1/n_2)$, giving standard error $S_w\sqrt{{1/{n1}+1/{n2}}}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_ci_pooled_var_sw_err", "up_ci_known_vs_unknown_s", "up_chi2_t_f_dof_err")
        if unseen
        else ("up_ci_pooled_var_sw_err", "up_chi2_t_f_dof_err", "up_ci_known_vs_unknown_s"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（判等方差）：两独立正态总体方差未知但相等时构造合并方差 $S_w^2$。",
            r"第2步（按自由度加权）：$S_w^2 = \frac{(n_1-1)S_1^2 + (n_2-1)S_2^2}{n_1+n_2-2}$，自由度为 $n_1+n_2-2$。",
            r"第3步（用上侧分位数写等尾区间）：$(\bar{X}-\bar{Y}) \pm t_{\alpha/2}(n_1+n_2-2)\, S_w\sqrt{\frac{1}{n_1}+\frac{1}{n_2}}$。",
        ),
    )


def _up_u09_t09_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice([10, 15, 20])
        b = a // 2
        c = 4 * a * a
        d = b * b
        h = (c + d - 1) // d
        j = h - 1
        answers = (rf"${h}$", rf"${j}$", rf"${(c + b - 1) // b}$", rf"${4 * h}$")
        return kc_spec(
            stem_zh=rf"独立抽检正态总体，已知标准差 $\sigma={a}$。对总体均值构造约 $95\%$ 的双侧置信区间，按题设固定取上侧临界值 $z=2$。要使区间半宽不超过 ${b}$，最少需要多少个样本？",
            stem_en=rf"For i.i.d. normal data with known $\sigma={a}$, use the prescribed critical value $z=2$ for an approximately $95\%$ two-sided mean interval. What is the smallest sample size for a margin of error at most ${b}$?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "up_ci_sample_size_floor",
                "up_clt_sqrt_n_scale_err",
                "up_ci_prob_interp_fallacy",
            ),
            explanation_zh=rf"要求 $2\cdot {a}/\sqrt n\le {b}$，即 $n\ge {c}/{d}$。向上取整得 ${h}$。检查 ${j}\cdot {d}<{c}\le {h}\cdot {d}$，少抽一个便不够。",
            explanation_en=rf"The margin requirement gives $n\ge {c}/{d}$. Since ${j}\cdot {d}<{c}\le {h}\cdot {d}$, the minimum is ${h}$.",
            steps_zh=(
                "第1步（阈值）：把给定的临界值与已知标准差相乘。",
                "第2步（反解）：用该乘积除以规定的半宽上限，再对比值平方。",
                "第3步（取整）：向上取整并核对前一个整数是否满足误差要求。",
            ),
        )
    a = rng.choice([100, 400, 900])
    b = 4 * a
    c = 2 * a
    return kc_spec(
        stem_zh=rf"从正态总体独立同分布抽样，标准差 $\sigma>0$ 已知且固定。当前样本量为 ${a}$。构造双侧等尾均值置信区间时，提高置信度对当前半宽有何影响？另在置信度不变时，若要把半宽减半，样本量应增至多少？",
        stem_en=rf"For i.i.d. normal data with known fixed $\sigma>0$ and current sample size ${a}$, how does a higher confidence level affect the current equal-tailed mean interval's half-width? Separately, at unchanged confidence, what sample size halves that width?",
        correct_zh=rf"半宽增大，需 ${b}$ 个",
        correct_en=rf"Wider, ${b}$ observations",
        distractors_zh=[
            rf"半宽增大，需 ${c}$ 个",
            rf"半宽减小，需 ${b}$ 个",
            rf"半宽不变，需 ${c}$ 个",
        ],
        distractors_en=[
            rf"Wider, ${c}$ observations",
            rf"Narrower, ${b}$ observations",
            rf"Unchanged, ${c}$ observations",
        ],
        misc_codes=(
            "up_clt_sqrt_n_scale_err",
            "up_ci_prob_interp_fallacy",
            "up_ci_sample_size_floor",
        ),
        explanation_zh=rf"半宽为 $z_{{\alpha/2}}\sigma/\sqrt n$，分位数下标表示上尾概率。提高置信度会增大临界值。在置信度不变时，半宽减半要求样本量变为原来的四倍，即 ${b}$。",
        explanation_en=rf"For upper-tail notation the margin is $z_{{\alpha/2}}\sigma/\sqrt n$. Raising confidence increases the critical value. At fixed confidence a fourfold sample size, ${b}$, halves the margin.",
        steps_zh=(
            "第1步（写出半宽）：使用已知标准差和标准正态上侧分位数。",
            "第2步（固定样本量）：置信度升高时，两尾各自的概率变小。",
            "第3步（固定置信度）：用新旧半宽之比反求样本量之比，记得平方。",
        ),
    )


def _up_u10_t01_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice([0.05, 0.01, 0.02])
        return kc_spec(
            stem_zh=rf"已知正态总体的标准差，抽取简单随机样本，拟用双侧检验比较均值与给定值。立好假设 $H_0:\mu=\mu_0$ 后，要为水平 $\alpha={a}$ 的检验确定临界值，依据哪种分布？",
            stem_en=rf"With known population standard deviation and i.i.d. normal data, consider a two-sided test of $H_0:\mu=\mu_0$. Which reference distribution sets the critical values at level $\alpha={a}$?",
            correct_zh="原假设成立时标准化样本均值的抽样分布",
            correct_en="Sampling distribution of the standardized mean under the null",
            distractors_zh=[
                "某个备择均值下标准化样本均值的抽样分布",
                "观测到的样本值组成的经验分布",
                "把原假设为真看成随机事件所得的后验分布",
            ],
            distractors_en=[
                "Sampling distribution of the standardized mean at an alternative mean",
                "Empirical distribution of individual observations",
                "Posterior distribution over whether the null holds",
            ],
            misc_codes=(
                "up_h0_h1_claim_placement",
                "up_pval_reject_inverted",
                "up_accept_h0_proves_true",
            ),
            explanation_zh=r"要控制原假设成立时的误拒概率，先在 $\mu=\mu_0$ 下标准化独立样本均值，得到标准正态分布，再将显著性水平平分给两尾。备择分布可用于计算功效。",
            explanation_en=r"For an i.i.d. sample under $\mu=\mu_0$, the standardized mean is standard normal. Split the significance level between the tails to control false rejection. Alternative distributions determine power.",
            steps_zh=(
                "第1步（区分角色）：观测值由样本计算，临界值由参考分布确定。",
                "第2步（控制误拒）：在原假设下计算双尾拒绝概率。",
                "第3步（作决策）：将标准化均值的绝对值与上侧临界值比较。",
            ),
        )
    a = rng.choice([0.05, 0.01, 0.10])
    answers = (
        r"$H_0:\mu\le\mu_0,\quad H_1:\mu>\mu_0$",
        r"$H_0:\mu>\mu_0,\quad H_1:\mu\le\mu_0$",
        r"$H_0:\mu=\mu_0,\quad H_1:\mu\ne\mu_0$",
        r"$H_0:\mu<\mu_0,\quad H_1:\mu\ge\mu_0$",
    )
    return kc_spec(
        stem_zh=rf"研究者希望用水平为 $\alpha={a}$ 的单侧检验寻找总体均值超过基准 $\mu_0$ 的证据。按假设检验步骤，应怎样在抽样前划分所有可能的均值？",
        stem_en=rf"A one-sided test at level $\alpha={a}$ seeks evidence that a population mean exceeds $\mu_0$. How should all possible means be partitioned before sampling?",
        correct_zh=answers[0],
        correct_en=answers[0],
        distractors_zh=answers[1:],
        distractors_en=answers[1:],
        misc_codes=(
            "up_h0_h1_claim_placement",
            "up_pval_reject_inverted",
            "up_accept_h0_proves_true",
        ),
        explanation_zh=r"目标是识别严格超过基准的情形，故把 $\mu>\mu_0$ 放入备择假设。其补集包括等号，原假设覆盖所有未超过基准的情形。检验方向须在观察结果前选定。",
        explanation_en=r"The target is a strict increase, so the alternative is $\mu>\mu_0$. Its complement includes equality. Choose the direction before seeing the results.",
        steps_zh=(
            "第1步（确定目标）：写出需要样本支持的严格增大效应。",
            "第2步（划分参数空间）：将剩下的均值归入原假设，边界处没有增大。",
            "第3步（核对方向）：选择右尾检验，不能根据样本均值事后换尾。",
        ),
    )


def _up_u10_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice([0.05, 0.01, 0.10])
        p = rng.choice([0.03, 0.04, 0.06])
        b = round(2 * p, 2)
        c = "拒绝" if b <= a else "不能拒绝"
        d = "reject" if b <= a else "fail to reject"
        f = "不能拒绝" if b <= a else "拒绝"
        g = "fail to reject" if b <= a else "reject"
        h = "拒绝" if p <= a else "不能拒绝"
        i = "reject" if p <= a else "fail to reject"
        return kc_spec(
            stem_zh=rf"双侧正态检验取显著性水平 $\alpha={a}$，在原假设下 $Z\sim N(0,1)$，观测到单尾概率 $P(Z>|z_0|)={p}$。双侧 $p$ 值及决策是什么？",
            stem_en=rf"In a two-sided normal test at level $\alpha={a}$, $Z\sim N(0,1)$ under the null and $P(Z>|z_0|)={p}$. Give the two-sided p-value and decision.",
            correct_zh=rf"$p={b}$，{c}原假设",
            correct_en=rf"$p={b}$, {d} the null",
            distractors_zh=[
                rf"$p={b}$，{f}原假设",
                rf"$p={p}$，{h}原假设",
                rf"$p={b}$，证明原假设为真",
            ],
            distractors_en=[
                rf"$p={b}$, {g} the null",
                rf"$p={p}$, {i} the null",
                rf"$p={b}$, proving the null is true",
            ],
            misc_codes=(
                "up_pval_reject_inverted",
                "up_one_vs_two_tail_crit",
                "up_accept_h0_proves_true",
            ),
            explanation_zh=rf"标准正态分布对称，两个尾部的概率相同。故 $p=2\times {p}={b}$，按 $p\le\alpha$ 时拒绝的规则，本次{c}原假设。",
            explanation_en=rf"By symmetry $p=2\times {p}={b}$. Comparing with $\alpha={a}$, we {d} the null.",
            steps_zh=(
                "第1步（确定两尾）：这里以统计量绝对值衡量极端程度。",
                "第2步（计算概率）：将两侧同样极端的尾部概率相加。",
                "第3步（核对结论）：与给定水平比较，证据不足时只能说未能拒绝。",
            ),
        )
    a = rng.choice([0.05, 0.01, 0.10])
    p = {0.10: 0.032, 0.05: 0.018, 0.01: 0.004}[a]
    return kc_spec(
        stem_zh=rf"在预先指定的显著性水平 $\alpha={a}$ 下检验原假设，算得 $p={p}$。按 $p$ 值作出的决策与解释哪项正确？",
        stem_en=rf"A prespecified test at level $\alpha={a}$ gives $p={p}$. Which decision and interpretation are valid?",
        correct_zh="$p$ 小于显著性水平，拒绝原假设",
        correct_en="Reject the null because the p-value is below the level",
        distractors_zh=[
            "$p$ 小于显著性水平，故不拒绝原假设",
            "必须先把已给出的 $p$ 值再乘二才可比较",
            rf"原假设为真的概率恰为 ${p}$",
        ],
        distractors_en=[
            "Do not reject because the p-value is below the level",
            "The reported p-value must be doubled before comparison",
            rf"The probability that the null is true equals ${p}$",
        ],
        misc_codes=(
            "up_pval_reject_inverted",
            "up_one_vs_two_tail_crit",
            "up_accept_h0_proves_true",
        ),
        explanation_zh=rf"已给出完整的 $p$ 值，直接比较 ${p}<{a}$ 即拒绝原假设。这个尾部概率不代表原假设为真的概率。",
        explanation_en=rf"The reported p-value already accounts for the test's tails. Since ${p}<{a}$, reject the null. The p-value is not a posterior probability.",
        steps_zh=(
            "第1步（识别数据）：确认给出的已是检验的 $p$ 值。",
            r"第2步（比较）：按 $p\le\alpha$ 的准则判断。",
            "第3步（解释）：拒绝只说明在该显著性水平下证据足够。",
        ),
    )


def _up_u10_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice([30, 50, 100])
        return kc_spec(
            stem_zh=rf"在模拟质检中，关注总体均值是否超过上限。从已知正方差的正态总体中独立抽取 $n={a}$ 个观测，作右侧均值检验 $H_0:\mu\le\mu_0$。固定一个 $\mu>\mu_0$，显著性水平从 $0.05$ 降到 $0.01$，仍用同一标准化样本均值，第二类错误概率 $\beta$ 与功效如何变化？",
            stem_en=rf"In a simulated inspection for excessive levels, for $n={a}$ i.i.d. normal observations with known positive variance, test $H_0:\mu\le\mu_0$ against larger means. At a fixed $\mu>\mu_0$, how do Type II error $\beta$ and power change when the level of the same upper-tail z-test falls from $0.05$ to $0.01$?",
            correct_zh=r"$\beta$ 增大，功效降低",
            correct_en=r"$\beta$ increases and power decreases",
            distractors_zh=[
                r"$\beta$ 减小，功效升高",
                r"$\beta$ 与功效都不变",
                r"$\beta$ 与功效都降低",
            ],
            distractors_en=[
                r"$\beta$ decreases and power increases",
                "Both remain unchanged",
                "Both decrease",
            ],
            misc_codes=(
                "up_power_beta_shift_dir",
                "up_type1_alpha_type2_beta",
                "up_h0_h1_claim_placement",
            ),
            explanation_zh=r"标准正态上侧临界值增大，右尾拒绝域严格缩小。固定备择下，删去的区间具有正概率，故功效下降，$\beta$ 上升。",
            explanation_en=r"The upper critical value increases. The removed interval has positive probability under the fixed normal alternative, so power falls and $\beta$ rises.",
            steps_zh=(
                "第1步（固定条件）：保持样本量、标准差和备择均值不变。",
                "第2步（比较拒绝域）：右尾概率越小，对应临界值越大。",
                "第3步（比较功效）：在同一备择分布下比较两个拒绝域的概率，并取补得到第二类错误概率。",
            ),
        )
    a = rng.choice([0.01, 0.05, 0.10])
    return kc_spec(
        stem_zh=rf"在一项模拟质检中，原假设为产品合格，备择假设为存在某种指定缺陷。第一类错误概率不得超过 $\alpha={a}$。若优先减少漏检，应在满足上限的方案中怎样选择？",
        stem_en=rf"In a simulated inspection, the null is conformance and the alternative is a specified defect. Type I error must not exceed $\alpha={a}$. Which design objective prioritizes avoiding missed defects within this limit?",
        correct_zh=r"降低第二类错误概率 $\beta$，提高功效",
        correct_en=r"Minimize Type II error $\beta$ and increase power",
        distractors_zh=[
            "将漏检当成第一类错误，压低误报率",
            r"降低功效 $1-\beta$ 以减少漏检",
            "将未拒绝合格假设视为已证明合格",
        ],
        distractors_en=[
            "Treat misses as Type I errors and minimize false alarms",
            r"Reduce power $1-\beta$ to prevent misses",
            "Regard failure to reject conformance as proof of conformance",
        ],
        misc_codes=(
            "up_type1_alpha_type2_beta",
            "up_power_beta_shift_dir",
            "up_h0_h1_claim_placement",
        ),
        explanation_zh=r"漏检是存在指定缺陷时未拒绝原假设，概率为 $\beta$。在误报率上限不变时，应提高该备择下的拒绝概率 $1-\beta$，可评估扩大样本量的效果。",
        explanation_en=r"Missing the specified defect means failing to reject a false null. Its probability is $\beta$. Subject to the false-alarm limit, maximize power $1-\beta$ at this alternative.",
        steps_zh=(
            "第1步（原假设）：合格时误报属于第一类错误。",
            "第2步（备择）：有缺陷时未检出属于第二类错误。",
            "第3步（比较方案）：先满足误报上限，再比较指定备择下的功效。",
        ),
    )


def _up_u10_t04_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        mu0 = rng.choice([48, 50, 52])
        s_zh = rf"用同一对称枢轴量的双侧检验反演得到总体均值 $\mu$ 的双侧 $95\%$ 置信区间为 $[49.2,\; 53.6]$，据此无需重算检验统计量即可直接回答水平 $\alpha = 0.05$ 的双侧检验 $H_0: \mu = {mu0}$ 是否被拒绝（置信区间与假设检验对偶）："
        s_en = rf"The $95\%$ CI obtained by inverting the same two-sided symmetric pivot test for $\mu$ is $[49.2, 53.6]$. Using CI-hypothesis testing duality at $\alpha = 0.05$, test $H_0: \mu = {mu0}$ ($H_1: \mu \neq {mu0}$):"
        inside = 49.2 <= mu0 <= 53.6
        c_zh = (
            rf"因为 ${mu0} \in [49.2, 53.6]$，在 $\alpha=0.05$ 下不能拒绝 $H_0$"
            if inside
            else rf"因为 ${mu0} \notin [49.2, 53.6]$，在 $\alpha=0.05$ 下拒绝 $H_0$"
        ).replace("**", "")
        c_en = (
            rf"Since ${mu0} \in [49.2, 53.6]$, fail to reject $H_0$ at $\alpha = 0.05$"
            if inside
            else rf"Since ${mu0} \notin [49.2, 53.6]$, reject $H_0$ at $\alpha = 0.05$"
        )
        d_zh = [
            rf"因为 ${mu0} \in [49.2, 53.6]$，拒绝 $H_0$"
            if inside
            else rf"因为 ${mu0} \notin [49.2, 53.6]$，不能拒绝 $H_0$",
            r"置信区间只用于点估计，不能与假设检验互相推出结论",
            r"双侧 $95\%$ 置信区间对应水平 $\alpha = 0.025$ 的单侧检验而非双侧 $0.05$ 检验",
        ]
        d_en = [
            rf"Since ${mu0} \in [49.2, 53.6]$, reject $H_0$"
            if inside
            else rf"Since ${mu0} \notin [49.2, 53.6]$, fail to reject $H_0$",
            r"Confidence intervals and hypothesis tests cannot determine each other",
            r"The entire $95\%$ interval is the non-rejection set of a single one-sided test at $\alpha=0.025$",
        ]
        ex_zh = r"用同一个检验反演区间时，$\theta_0$ 落入双侧 $1-\alpha$ 置信区间 $\iff |\text{枢轴量}(\theta_0)| \le \text{临界值} \iff$ 在水平 $\alpha$ 下不拒绝 $H_0:\theta=\theta_0$。"
        ex_en = r"Exact duality: $\theta_0 \in \mathrm{CI}_{1-\alpha}$ iff the two-sided test of $H_0: \theta=\theta_0$ fails to reject at $\alpha$."
    else:
        conf = rng.choice([90, 95, 99])
        alpha_str = fmt_frac(Fraction(100 - conf, 100))
        s_zh = rf"对同一对称枢轴量，临界点归入不拒绝域。关于双侧 $1 - \alpha = {conf}\%$ 置信区间 $[L, U]$ 与对应双侧假设检验 $H_0: \mu = \mu_0$ 之间的严格等价对偶，匹配的显著性水平 $\alpha$ 与判断规则是："
        s_en = rf"For a symmetric pivot with the critical endpoints included in the non-rejection region, state the matching significance level $\alpha$ and duality rule between a two-sided ${conf}\%$ CI $[L, U]$ and two-sided test $H_0: \mu = \mu_0$:"
        c_zh = rf"$\alpha = {round((100 - conf) / 100, 2):g}$；当且仅当 $\mu_0 \notin [L, U]$ 时在水平 $\alpha$ 下拒绝 $H_0$"
        c_en = (
            rf"$\alpha = {round((100 - conf) / 100, 2):g}$; reject $H_0$ iff $\mu_0 \notin [L, U]$"
        )
        d_zh = [
            rf"$\alpha = {round((100 - conf) / 200, 3):g}$；当 $\mu_0 \notin [L, U]$ 时不能拒绝 $H_0$",
            rf"$\alpha = {round((100 - conf) / 100, 2):g}$；当 $\mu_0 \in [L, U]$ 时拒绝 $H_0$",
            rf"$\alpha = {alpha_str}$；但置信区间中心必须等于 $\mu_0$",
        ]
        d_en = [
            rf"$\alpha = {round((100 - conf) / 200, 3):g}$; fail to reject when $\mu_0 \notin [L, U]$",
            rf"$\alpha = {round((100 - conf) / 100, 2):g}$; reject when $\mu_0 \in [L, U]$",
            rf"$\alpha = {alpha_str}$ and the center of the CI must equal $\mu_0$",
        ]
        ex_zh = rf"同一枢轴量不等式 $|T(\mu_0)| \le c_{{\alpha/2}}$ 既定义 $1-\alpha={conf}\%$ 置信区间又定义水平 $\alpha={round((100 - conf) / 100, 2):g}$ 的双侧不拒绝域，故外部即拒绝域。"
        ex_en = rf"The exact same inequality $|T(\mu_0)| \le c_{{\alpha/2}}$ defines both the ${conf}\%$ CI and the non-rejection region at $\alpha$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "up_one_vs_two_tail_crit",
            "up_ht_ci_duality_mismatch",
            "up_ci_prob_interp_fallacy",
        )
        if unseen
        else ("up_ht_ci_duality_mismatch", "up_ci_prob_interp_fallacy", "up_one_vs_two_tail_crit"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（匹配显著性水平）：双侧 $1-\alpha$ 置信区间对应构造该区间的双侧水平 $\alpha$ 检验。",
            r"第2步（区间内不拒）：若原假设值 $\mu_0 \in [L, U]$，等价于落入不拒绝域，不能拒绝 $H_0$。",
            r"第3步（区间外拒绝）：若 $\mu_0 \notin [L, U]$，在水平 $\alpha$ 下拒绝 $H_0$。",
        ),
    )


def _up_u10_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice([12, 15, 20])
        d = n - 1
        answers = (
            rf"$T\ge t_{{0.05}}({d})$",
            rf"$T\ge t_{{0.025}}({d})$",
            rf"$T\ge t_{{0.05}}({n})$",
            rf"$|T|\ge t_{{0.05}}({d})$",
        )
        return kc_spec(
            stem_zh=rf"正态总体方差未知，用容量 ${n}$ 的简单随机样本作右侧检验 $H_0:\mu\le\mu_0$ 对 $H_1:\mu>\mu_0$。统计量为 $T=(\bar X-\mu_0)/(S/\sqrt{{{n}}})$，$S^2$ 为无偏样本方差，分位数下标为上尾概率。水平 $0.05$ 的常规拒绝域是哪一个？",
            stem_en=rf"Use an i.i.d. normal sample of size ${n}$ with unknown variance to test $H_0:\mu\le\mu_0$ against $H_1:\mu>\mu_0$. Take $T=(\bar X-\mu_0)/(S/\sqrt{{{n}}})$ with unbiased sample variance $S^2$. In upper-tail notation, give the usual rejection region of size $0.05$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "up_ci_known_vs_unknown_s",
                "up_chi2_t_f_dof_err",
                "up_one_vs_two_tail_crit",
            ),
            explanation_zh=rf"原假设边界 $\mu=\mu_0$ 处，$T\sim t({d})$。拒绝概率在该边界达到最大，故把 $0.05$ 全放在右尾。",
            explanation_en=rf"At the null boundary $\mu=\mu_0$, $T\sim t({d})$ and the rejection probability is largest. Allocate the entire $0.05$ to the upper tail.",
            steps_zh=(
                "第1步（判断方向）：均值增大对应统计量变大。",
                "第2步（取边界）：只在原假设边界套用中心 t 分布。",
                "第3步（自由度）：估计均值耗去一个自由度，选用右尾临界值。",
            ),
        )
    n, a, b, c = rng.choice([(16, 50, 53, 4), (25, 40, 43, 5), (9, 30, 34, 3)])
    d = n - 1
    t = b - a
    f = fmt_frac(Fraction(t, c))
    h = {16: "2.131", 25: "2.064", 9: "2.306"}[n]
    return kc_spec(
        stem_zh=rf"正态总体方差未知，简单随机样本给出 $n={n},\bar x={b},s={c}$，$s^2$ 按 $n-1$ 作分母。在 $\alpha=0.05$ 下检验 $H_0:\mu={a}$ 对 $H_1:\mu\ne {a}$。已知上侧分位数 $t_{{0.025}}({d})\approx {h}$。哪组检验统计量观测值、自由度与决策均正确？",
        stem_en=rf"An i.i.d. normal sample with unknown variance has $n={n},\bar x={b},s={c}$ using divisor $n-1$ for the variance. Test $H_0:\mu={a}$ against $H_1:\mu\ne {a}$ at $\alpha=0.05$ using the upper quantile $t_{{0.025}}({d})\approx {h}$. Give the observed t-statistic, degrees of freedom and decision.",
        correct_zh=rf"$t_0={t},\ \mathrm{{df}}={d}$，拒绝原假设",
        correct_en=rf"$t_0={t},\ \mathrm{{df}}={d}$, reject the null",
        distractors_zh=[
            rf"$t_0={f},\ \mathrm{{df}}={d}$，不能拒绝原假设",
            rf"$t_0={t},\ \mathrm{{df}}={n}$，拒绝原假设",
            rf"$t_0={t},\ \mathrm{{df}}={d}$，不能拒绝原假设",
        ],
        distractors_en=[
            rf"$t_0={f},\ \mathrm{{df}}={d}$, fail to reject the null",
            rf"$t_0={t},\ \mathrm{{df}}={n}$, reject the null",
            rf"$t_0={t},\ \mathrm{{df}}={d}$, fail to reject the null",
        ],
        misc_codes=("up_ci_known_vs_unknown_s", "up_chi2_t_f_dof_err", "up_one_vs_two_tail_crit"),
        explanation_zh=rf"标准误为 ${c}/\sqrt{{{n}}}=1$，故 $t_0=({b}-{a})/1={t}$。原假设下统计量服从 $t({d})$，观测值的绝对值超过双侧临界值 ${h}$，故拒绝。",
        explanation_en=rf"The standard error is ${c}/\sqrt{{{n}}}=1$, giving $t_0={t}$. The null reference law is $t({d})$. The absolute statistic exceeds ${h}$, so reject.",
        steps_zh=(
            "第1步（辨两尾）：备择允许两个方向，每尾用一半的显著性水平。",
            "第2步（标准化）：用样本均值与原假设均值之差除以估计标准误。",
            "第3步（比较）：将观测值的绝对值与相应自由度的上侧临界值比较。",
        ),
    )


def _up_u10_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([4, 5, 6])
        # Suppose k equal categories, total N = 10*k, observed counts have +2/-2/+2/-2... or first 2 deviate by +d, -d
        n_tot = 20 * k
        e_i = 20
        # Two cells deviate by +4 and -4 => chi2 = 16/20 + 16/20 = 32/20 = 8/5 = 1.6
        chi2_v = fmt_frac(Fraction(32, e_i))
        s_zh = rf"独立投掷某 ${k}$ 面骰子共 $n = {n_tot}$ 次做均匀分布（参数完全已知）$\chi^2$ 拟合优度检验（各面理论频数 $E_i = {e_i}$）。若第 $1$ 面出现 ${e_i + 4}$ 次、第 $2$ 面出现 ${e_i - 4}$ 次，其余各面均为 ${e_i}$ 次，则统计量 $\chi^2$ 值与自由度分别为："
        s_en = rf"Test goodness-of-fit of a fair ${k}$-sided die over $n={n_tot}$ independent rolls ($E_i={e_i}$). Observed counts are ${e_i + 4}, {e_i - 4}$ and remaining ${e_i}$. Find $\chi^2$ and df:"
        c_zh = rf"$\chi^2 = {chi2_v}$，自由度 $\mathrm{{df}} = {k - 1}$"
        c_en = rf"$\chi^2 = {chi2_v}$, $\mathrm{{df}} = {k - 1}$"
        d_zh = [
            rf"$\chi^2 = {chi2_v}$，自由度 $\mathrm{{df}} = {k}$",
            rf"$\chi^2 = {fmt_frac(Fraction(32, n_tot))}$，自由度 $\mathrm{{df}} = {k - 1}$",
            rf"$\chi^2 = 0$，自由度 $\mathrm{{df}} = {k - 1}$",
        ]
        d_en = [
            rf"$\chi^2 = {chi2_v}$, $\mathrm{{df}} = {k}$",
            rf"$\chi^2 = {fmt_frac(Fraction(32, n_tot))}$, $\mathrm{{df}} = {k - 1}$",
            rf"$\chi^2 = 0$, $\mathrm{{df}} = {k - 1}$",
        ]
        ex_zh = rf"$\chi^2 = \sum \frac{{(O_i-E_i)^2}}{{E_i}} = \frac{{4^2}}{{20}} + \frac{{(-4)^2}}{{20}} = {chi2_v}$；理论概率完全已知（无待估参数 $r=0$），故 $\mathrm{{df}} = k - 1 - 0 = {k - 1}$。"
        ex_en = rf"$\chi^2 = \frac{{16}}{{20}} + \frac{{16}}{{20}} = {chi2_v}$, and with $0$ estimated parameters, $\mathrm{{df}} = {k} - 1 = {k - 1}$."
    else:
        k, r = rng.choice([(6, 1), (8, 2), (7, 1)])
        df = k - 1 - r
        s_zh = rf"若把连续分布分成 $k = {k}$ 个区间进行 $\chi^2$ 拟合优度检验，且理论分布中有 $r = {r}$ 个可识别参数由分组频数作正则极大似然估计，各组概率为正且参数在内部，则渐近卡方分布自由度 $\mathrm{{df}}$ 应调整为："
        s_en = rf"In a $\chi^2$ goodness-of-fit test with $k={k}$ bins where $r={r}$ identifiable parameters are estimated by regular interior maximum likelihood from the grouped counts with positive bin probabilities, find $\mathrm{{df}}$:"
        c_zh = rf"$\mathrm{{df}} = k - 1 - r = {df}$"
        c_en = rf"$\mathrm{{df}} = k - 1 - r = {df}$"
        d_zh = [
            rf"$\mathrm{{df}} = k - 1 = {k - 1}$",
            rf"$\mathrm{{df}} = k - r = {k - r}$",
            rf"$\mathrm{{df}} = {k}$",
        ]
        d_en = [
            rf"$\mathrm{{df}} = k - 1 = {k - 1}$",
            rf"$\mathrm{{df}} = k - r = {k - r}$",
            rf"$\mathrm{{df}} = {k}$",
        ]
        ex_zh = rf"拟合优度卡方检验自由度通式 $\mathrm{{df}} = k - 1 - r$：参数完全已知时 $r=0 \implies k-1$，此处 $r={r}$ 故 $\mathrm{{df}}={df}$。"
        ex_en = rf"Chi-square goodness-of-fit degrees of freedom follow $\mathrm{{df}} = k - 1 - r = {k} - 1 - {r} = {df}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_chi2_gof_dof_param_miss", "up_chi2_t_f_dof_err", "up_pval_reject_inverted")
        if unseen
        else ("up_chi2_t_f_dof_err", "up_chi2_gof_dof_param_miss", "up_pval_reject_inverted"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（算期望频数）：$E_i = n p_i$（确保各组 $E_i \ge 5$）。",
            r"第2步（代入拟合公式）：$\chi^2 = \sum \frac{(O_i - E_i)^2}{E_i}$（分母是 $E_i$ 非 $n$）。",
            r"第3步（锁定自由度）：$\mathrm{df} = k - 1 - r$（参数已知时 $r=0$，由分组频数作正则极大似然估计时扣除独立参数个数 $r$）。",
        ),
    )


def _up_u11_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        r, n = rng.choice([(4, 24), (3, 15), (5, 25)])
        d = r - 1
        f = n - r
        k = fmt_frac(Fraction(12 * d, 3 * f))
        z = fmt_frac(Fraction(12 * d + 3 * f, 3 * d))
        answers = (
            rf"$F_{{\rm obs}}=4,\quad F\sim F({d},{f})$",
            rf"$F_{{\rm obs}}={z},\quad F\sim F({d},{f})$",
            rf"$F_{{\rm obs}}={k},\quad F\sim F({d},{f})$",
            rf"$F_{{\rm obs}}=4,\quad F\sim F({f},{d})$",
        )
        return kc_spec(
            stem_zh=rf"单因素方差分析中，${r}$ 个非空组共有 ${n}$ 个独立观测，组内正态且具有相同的正方差。组间、组内均方分别为 $12,3$。给出检验各组均值相等的统计量观测值 $F_{{\rm obs}}$，以及原假设下统计量 $F$ 的分布。",
            stem_en=rf"In one-way ANOVA there are ${r}$ nonempty groups and ${n}$ independent normal observations with common positive variance. Between and within mean squares are $12,3$ respectively. Give the observed statistic and its distribution under equal group means.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("up_anova_ss_decomp_err", "up_anova_f_ms_vs_ss", "up_chi2_t_f_dof_err"),
            explanation_zh=rf"用均方相除得到观测值 $12/3=4$。在原假设下，两个平方和除以共同方差后相互独立，分别服从自由度 ${d},{f}$ 的卡方分布，故统计量服从 $F({d},{f})$。",
            explanation_en=rf"The observed ratio is $12/3=4$. Under equal means the independent scaled sums of squares are chi-squared with ${d},{f}$ degrees of freedom, giving the statistic an $F({d},{f})$ distribution.",
            steps_zh=(
                "第1步（模型）：核对独立性、正态性、等方差和均值相等的原假设。",
                "第2步（均方比）：分子用组间均方，分母用组内均方。",
                "第3步（区分对象）：观测值是数，零分布描述重复取样下的统计量。",
            ),
        )
    r, n = rng.choice([(3, 15), (4, 24), (3, 18)])
    a, e = (
        rng.choice([(40, 24), (60, 36), (80, 48)])
        if r == 3
        else rng.choice([(60, 40), (90, 60), (120, 80)])
    )
    t = a + e
    b = a - e
    d = r - 1
    f = n - r
    h = n - 1
    p = fmt_frac(Fraction(a, d))
    q = fmt_frac(Fraction(e, f))
    u = fmt_frac(Fraction(a, r))
    v = fmt_frac(Fraction(e, h))
    answers = (
        rf"$({t},{d},{f},{p},{q})$",
        rf"$({b},{d},{f},{p},{q})$",
        rf"$({t},{d},{f},{a},{e})$",
        rf"$({t},{r},{h},{u},{v})$",
    )
    return kc_spec(
        stem_zh=rf"单因素方差分析中有 $r={r}$ 个非空组，共 $n={n}$ 个观测，组间平方和 $S_A={a}$，组内平方和 $S_E={e}$。按总离差平方和、组间和组内自由度、组间和组内均方的顺序，五元组 $(S_T,d_A,d_E,MS_A,MS_E)$ 是什么？",
        stem_en=rf"One-way ANOVA has $r={r}$ nonempty groups, $n={n}$ observations, between-group sum of squares $S_A={a}$ and within-group sum of squares $S_E={e}$. Find the total sum of squares, between and within degrees of freedom and corresponding mean squares as $(S_T,d_A,d_E,MS_A,MS_E)$.",
        correct_zh=answers[0],
        correct_en=answers[0],
        distractors_zh=answers[1:],
        distractors_en=answers[1:],
        misc_codes=("up_anova_ss_decomp_err", "up_anova_f_ms_vs_ss", "up_chi2_t_f_dof_err"),
        explanation_zh=rf"总离差平方和为 ${a}+{e}={t}$。自由度满足 ${h}={d}+{f}$，组间和组内均方分别为 ${a}/{d}={p}$ 与 ${e}/{f}={q}$。",
        explanation_en=rf"The sums of squares add to ${t}$. Split the total ${h}$ degrees of freedom as ${d}+{f}$. Dividing by these respective degrees of freedom gives ${p}$ and ${q}$.",
        steps_zh=(
            "第1步（平方和分解）：把各观测相对全体观测的均值的离差分成组内离差和组均值的离差。",
            "第2步（核对自由度）：组间为 $r-1$，组内为 $n-r$。",
            "第3步（均方）：用各自的平方和除以相应自由度。",
        ),
    )


def _up_u11_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([10, 15, 20])
        s_zh = rf"在容量 $n = {n}$ 的一元线性回归中，$x_i$ 不全相同。记 $L_{{uv}}=\sum (u_i-\bar u)(v_i-\bar v)$。用最小二乘准则最小化残差平方和 $Q(\beta_0, \beta_1) = \sum_{{i=1}}^{{{n}}} (y_i - \beta_0 - \beta_1 x_i)^2$，对 $\beta_0, \beta_1$ 求偏导令为零导出正规方程组后，斜率 $\hat{{\beta}}_1$ 与截距 $\hat{{\beta}}_0$ 的唯一解为："
        s_en = rf"Let the predictors vary and write $L_{{uv}}=\sum(u_i-\bar u)(v_i-\bar v)$. Minimizing OLS loss $\sum_{{i=1}}^{{{n}}}(y_i - \beta_0 - \beta_1 x_i)^2$ via partial derivatives yields normal equations. What are $\hat{{\beta}}_1$ and $\hat{{\beta}}_0$?"
        c_zh = r"$\hat{\beta}_1 = \frac{\sum (x_i - \bar{x})(y_i - \bar{y})}{\sum (x_i - \bar{x})^2} = \frac{L_{xy}}{L_{xx}}$，$\hat{\beta}_0 = \bar{y} - \hat{\beta}_1 \bar{x}$"
        c_en = r"$\hat{\beta}_1 = \frac{\sum (x_i - \bar{x})(y_i - \bar{y})}{\sum (x_i - \bar{x})^2}$, $\hat{\beta}_0 = \bar{y} - \hat{\beta}_1 \bar{x}$"
        d_zh = [
            r"$\hat{\beta}_1 = \frac{L_{xy}}{L_{yy}}$，$\hat{\beta}_0 = \bar{y} - \hat{\beta}_1 \bar{x}$",
            r"$\hat{\beta}_1 = \frac{L_{xy}}{L_{xx}}$，$\hat{\beta}_0 = \bar{x} - \hat{\beta}_1 \bar{y}$",
            r"$\hat{\beta}_1=\frac{L_{xx}}{L_{xy}}$，$\hat{\beta}_0=\bar y-\hat{\beta}_1\bar x$",
        ]
        d_en = [
            r"$\hat{\beta}_1 = \frac{L_{xy}}{L_{yy}}$, $\hat{\beta}_0 = \bar{y} - \hat{\beta}_1 \bar{x}$",
            r"$\hat{\beta}_1 = \frac{L_{xy}}{L_{xx}}$, $\hat{\beta}_0 = \bar{x} - \hat{\beta}_1 \bar{y}$",
            r"$\hat{\beta}_1=\frac{L_{xx}}{L_{xy}}$, $\hat{\beta}_0=\bar y-\hat{\beta}_1\bar x$",
        ]
        ex_zh = r"由 $\frac{\partial Q}{\partial \beta_0} = 0$ 直接得 $\hat{\beta}_0 = \bar{y} - \hat{\beta}_1\bar{x}$（回归线必过样本中心 $(\bar{x},\bar{y})$），回代 $\frac{\partial Q}{\partial \beta_1} = 0$ 得 $\hat{\beta}_1 = L_{xy}/L_{xx}$。"
        ex_en = r"$\partial Q/\partial\beta_0 = 0$ forces the line through $(\bar{x},\bar{y})$, and $\partial Q/\partial\beta_1 = 0$ gives $\hat{\beta}_1 = L_{xy}/L_{xx}$."
    else:
        lxx, lxy = rng.choice([(10, 25), (8, 20), (12, 30)])
        x_bar, y_bar = 4, 15
        b1 = Fraction(lxy, lxx)
        b0 = y_bar - b1 * x_bar
        s_zh = rf"已知样本中心 $(\bar{{x}}, \bar{{y}}) = ({x_bar}, {y_bar})$，且中心化乘积和 $L_{{xx}} = {lxx},\; L_{{xy}} = {lxy},\; L_{{yy}} = 90$，用最小二乘正规方程求回归直线 $\hat{{y}} = \hat{{\beta}}_0 + \hat{{\beta}}_1 x$："
        s_en = rf"Given $(\bar{{x}}, \bar{{y}})=({x_bar}, {y_bar})$ with $L_{{xx}}={lxx}, L_{{xy}}={lxy}, L_{{yy}}=90$, compute the OLS line $\hat{{y}} = \hat{{\beta}}_0 + \hat{{\beta}}_1 x$:"
        c_zh = rf"$\hat{{\beta}}_1 = {fmt_frac(b1)},\; \hat{{\beta}}_0 = {fmt_frac(b0)}$"
        c_en = rf"$\hat{{\beta}}_1 = {fmt_frac(b1)},\; \hat{{\beta}}_0 = {fmt_frac(b0)}$"
        d_zh = [
            rf"$\hat{{\beta}}_1 = {fmt_frac(Fraction(lxy, 90))},\; \hat{{\beta}}_0 = {fmt_frac(y_bar - Fraction(lxy, 90) * x_bar)}$",
            rf"$\hat{{\beta}}_1 = {fmt_frac(b1)},\; \hat{{\beta}}_0 = {fmt_frac(y_bar + b1 * x_bar)}$",
            rf"$\hat{{\beta}}_1 = {fmt_frac(Fraction(lxx, lxy))},\; \hat{{\beta}}_0 = {fmt_frac(y_bar - Fraction(lxx, lxy) * x_bar)}$",
        ]
        d_en = [
            rf"$\hat{{\beta}}_1 = {fmt_frac(Fraction(lxy, 90))},\; \hat{{\beta}}_0 = {fmt_frac(y_bar - Fraction(lxy, 90) * x_bar)}$",
            rf"$\hat{{\beta}}_1 = {fmt_frac(b1)},\; \hat{{\beta}}_0 = {fmt_frac(y_bar + b1 * x_bar)}$",
            rf"$\hat{{\beta}}_1 = {fmt_frac(Fraction(lxx, lxy))},\; \hat{{\beta}}_0 = {fmt_frac(y_bar - Fraction(lxx, lxy) * x_bar)}$",
        ]
        ex_zh = rf"$\hat{{\beta}}_1 = \frac{{L_{{xy}}}}{{L_{{xx}}}} = \frac{{{lxy}}}{{{lxx}}} = {fmt_frac(b1)}$，再由 $\hat{{\beta}}_0 = \bar{{y}} - \hat{{\beta}}_1\bar{{x}} = {y_bar} - {fmt_frac(b1)}\times {x_bar} = {fmt_frac(b0)}$。"
        ex_en = rf"$\hat{{\beta}}_1 = L_{{xy}}/L_{{xx}} = {fmt_frac(b1)}$ and $\hat{{\beta}}_0 = {y_bar} - ({fmt_frac(b1)})({x_bar}) = {fmt_frac(b0)}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_ols_reg_slope_denom", "up_expect_var_e_x2_err", "formula_misapplied"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（写损失函数）：$Q(\beta_0,\beta_1)=\sum (y_i - \beta_0 - \beta_1 x_i)^2$。",
            r"第2步（导正规方程）：令 $\frac{\partial Q}{\partial \beta_0}=0,\;\frac{\partial Q}{\partial \beta_1}=0$ 得中心约束与斜率。",
            r"第3步（锁定分母 $L_{xx}$）：$\hat{\beta}_1 = \frac{L_{xy}}{L_{xx}}$，切莫误除 $L_{yy}$。",
        ),
    )


def _up_u11_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        sst, ssr = rng.choice([(100, 81), (200, 128), (100, 64)])
        sse = sst - ssr
        r2 = round(ssr / sst, 2)
        s_zh = rf"在带截距的一元最小二乘回归中，自变量取值不全相同，已知总平方和 $\mathrm{{SST}} = {sst}$、残差平方和 $\mathrm{{SSE}} = {sse}$，计算决定系数 $R^2$ 并说明其严格解释含义："
        s_en = rf"In simple OLS with an intercept and a nonconstant predictor, given $\mathrm{{SST}}={sst}$ and $\mathrm{{SSE}}={sse}$, compute $R^2$ and state its meaning:"
        c_zh = rf"$R^2 = {r2:g}$，表示响应变量 $y$ 总变异中有 ${int(round(r2 * 100))}\%$ 可由线性回归模型解释，但不等同于因果关系"
        c_en = rf"$R^2 = {r2:g}$, meaning ${int(round(r2 * 100))}\%$ of $y$-variation is explained by the linear model, not causation"
        d_zh = [
            rf"$R^2 = {round(1 - r2, 2):g}$，表示模型解释了 ${int(round((1 - r2) * 100))}\%$ 的总变异",
            rf"$R^2 = {r2:g}$，证明 $x$ 与 $y$ 之间存在必然的因果关系",
            rf"$R^2 = {round(sst / ssr, 2):g}$，表示回归解释比例超过 $100\%$",
        ]
        d_en = [
            rf"$R^2 = {round(1 - r2, 2):g}$, meaning ${int(round((1 - r2) * 100))}\%$ of $y$-variation is explained",
            rf"$R^2 = {r2:g}$, proving $x$ causes $y$",
            rf"$R^2 = {round(sst / ssr, 2):g}$, exceeding $1$",
        ]
        ex_zh = rf"$R^2 = 1 - \frac{{\mathrm{{SSE}}}}{{\mathrm{{SST}}}} = 1 - \frac{{{sse}}}{{{sst}}} = {r2:g}$；在本题带截距的一元回归中 $R^2 = r^2$，仅度量线性解释比例而不证明因果。"
        ex_en = rf"$R^2 = 1 - \mathrm{{SSE}}/\mathrm{{SST}} = {r2:g}$ measures explained variance proportion, never causation."
    else:
        r_corr = rng.choice([-0.8, -0.9, 0.7])
        r2 = round(r_corr * r_corr, 2)
        s_zh = rf"在带截距的一元最小二乘回归中，已知样本相关系数 $r = {r_corr}$，则决定系数 $R^2 = \frac{{\mathrm{{SSR}}}}{{\mathrm{{SST}}}}$ 等于（及回归直线斜率符号）："
        s_en = rf"In simple OLS with an intercept and sample correlation $r = {r_corr}$, find $R^2 = \mathrm{{SSR}}/\mathrm{{SST}}$ and the sign of slope $\hat{{\beta}}_1$:"
        sign_zh = "负" if r_corr < 0 else "正"
        sign_en = "negative" if r_corr < 0 else "positive"
        opp_zh = "正" if r_corr < 0 else "负"
        opp_en = "positive" if r_corr < 0 else "negative"
        c_zh = rf"$R^2 = {r2:g}$，且斜率 $\hat{{\beta}}_1$ 为{sign_zh}值"
        c_en = rf"$R^2 = {r2:g}$, and slope $\hat{{\beta}}_1$ is {sign_en}"
        d_zh = [
            rf"$R^2 = {r_corr}$",
            rf"$R^2 = {r2:g}$，且斜率 $\hat{{\beta}}_1$ 为{opp_zh}值",
            rf"$R^2 = {round(1 - r2, 2):g}$",
        ]
        d_en = [
            rf"$R^2 = {r_corr}$",
            rf"$R^2 = {r2:g}$, and slope $\hat{{\beta}}_1$ is {opp_en}",
            rf"$R^2 = {round(1 - r2, 2):g}$",
        ]
        ex_zh = rf"一元回归中 $R^2 = r^2 = ({r_corr})^2 = {r2:g} \in [0,1]$，且斜率 $\hat{{\beta}}_1 = r\sqrt{{L_{{yy}}/L_{{xx}}}}$ 与 $r$ 同号。"
        ex_en = rf"$R^2 = r^2 = {r2:g} \ge 0$, and $\hat{{\beta}}_1$ carries the exact same sign as $r$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("up_reg_r2_causation_trap", "up_ols_reg_slope_denom", "up_anova_ss_decomp_err")
        if unseen
        else ("up_anova_ss_decomp_err", "up_reg_r2_causation_trap", "up_ols_reg_slope_denom"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（变异分解）：$\mathrm{SST} = \mathrm{SSR} + \mathrm{SSE}$。",
            r"第2步（计算 $R^2$）：$R^2 = \mathrm{SSR}/\mathrm{SST} = 1 - \mathrm{SSE}/\mathrm{SST} = r^2 \in [0, 1]$。",
            r"第3步（规避因果陷阱）：高 $R^2$ 仅表示强线性相关与拟合解释比例，绝不自动推因果。",
        ),
    )


TEMPLATES: dict[str, KcSpecFn] = {
    "u_prob.m1.k2": _up_m1_k2,
    "u_prob.m1.k6": _up_m1_k6,
    "u_prob.m1.k7": _up_m1_k7,
    "u_prob.m2.k2": _up_m2_k2,
    "u_prob.m2.k5": _up_m2_k5,
    "u_prob.m2.k6": _up_m2_k6,
    "u_prob.m3.k1": _up_m3_k1,
    "u_prob.m3.k3": _up_m3_k3,
    "u_prob.m3.k6": _up_m3_k6,
    "u_prob.m4.k2": _up_m4_k2,
    "u_prob.m4.k4": _up_m4_k4,
    "u_prob.m4.k5": _up_m4_k5,
    "u_prob.m5.k4": _up_m5_k4,
    "u_prob.m5.k6": _up_m5_k6,
    "u_prob.m5.k7": _up_m5_k7,
    "u_prob.m6.k1": _up_m6_k1,
    "u_prob.m6.k3": _up_m6_k3,
    "u_prob.m7.k2": _up_m7_k2,
    "u_prob.m7.k3": _up_m7_k3,
    "u_prob.m7.k5": _up_m7_k5,
    "u_prob.m7.k6": _up_m7_k6,
    "u_prob.m8.k1": _up_m8_k1,
    "u_prob.m8.k2": _up_m8_k2,
    "u_prob.m8.k3": _up_m8_k3,
    "u_prob.m8.k4": _up_m8_k4,
    "u_prob.m9.k2": _up_m9_k2,
    "u_prob.m9.k3": _up_m9_k3,
    "u_prob.m9.k5": _up_m9_k5,
    "u_prob.m9.k6": _up_m9_k6,
    # v2 Union (16 flagships ∪ 32 A-tier anchors = 40 Sub-KCs)
    "u_prob.u01.t02.s2": _up_u01_t02_s2,
    "u_prob.u01.t07.s2": _up_u01_t07_s2,
    "u_prob.u01.t10.s1": _up_u01_t10_s1,
    "u_prob.u02.t02.s1": _up_u02_t02_s1,
    "u_prob.u02.t09.s2": _up_u02_t09_s2,
    "u_prob.u02.t11.s2": _up_u02_t11_s2,
    "u_prob.u03.t03.s2": _up_u03_t03_s2,
    "u_prob.u03.t05.s2": _up_u03_t05_s2,
    "u_prob.u03.t07.s2": _up_u03_t07_s2,
    "u_prob.u04.t01.s1": _up_u04_t01_s1,
    "u_prob.u04.t04.s2": _up_u04_t04_s2,
    "u_prob.u04.t06.s2": _up_u04_t06_s2,
    "u_prob.u05.t02.s2": _up_u05_t02_s2,
    "u_prob.u05.t05.s2": _up_u05_t05_s2,
    "u_prob.u05.t08.s2": _up_u05_t08_s2,
    "u_prob.u06.t02.s1": _up_u06_t02_s1,
    "u_prob.u06.t04.s2": _up_u06_t04_s2,
    "u_prob.u07.t01.s1": _up_u07_t01_s1,
    "u_prob.u07.t05.s2": _up_u07_t05_s2,
    "u_prob.u07.t10.s2": _up_u07_t10_s2,
    "u_prob.u08.t02.s2": _up_u08_t02_s2,
    "u_prob.u08.t04.s2": _up_u08_t04_s2,
    "u_prob.u08.t06.s1": _up_u08_t06_s1,
    "u_prob.u08.t06.s2": _up_u08_t06_s2,
    "u_prob.u08.t08.s1": _up_u08_t08_s1,
    "u_prob.u08.t10.s2": _up_u08_t10_s2,
    "u_prob.u09.t01.s1": _up_u09_t01_s1,
    "u_prob.u09.t03.s2": _up_u09_t03_s2,
    "u_prob.u09.t04.s2": _up_u09_t04_s2,
    "u_prob.u09.t06.s2": _up_u09_t06_s2,
    "u_prob.u09.t09.s3": _up_u09_t09_s3,
    "u_prob.u10.t01.s3": _up_u10_t01_s3,
    "u_prob.u10.t02.s2": _up_u10_t02_s2,
    "u_prob.u10.t03.s2": _up_u10_t03_s2,
    "u_prob.u10.t04.s1": _up_u10_t04_s1,
    "u_prob.u10.t05.s2": _up_u10_t05_s2,
    "u_prob.u10.t10.s2": _up_u10_t10_s2,
    "u_prob.u11.t02.s2": _up_u11_t02_s2,
    "u_prob.u11.t05.s2": _up_u11_t05_s2,
    "u_prob.u11.t07.s2": _up_u11_t07_s2,
}
