"""Per-KC parameterized STEM templates for ``u_prob``."""

from __future__ import annotations

from fractions import Fraction
import math
import random

from . import KcSpecFn, KcTemplateSpec, fmt_frac, kc_spec


def _up_m1_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    pa = Fraction(rng.choice([4, 5]), 10)
    pb = Fraction(rng.choice([3, 4]), 10)
    pab = Fraction(1, 10)
    p_union = pa + pb - pab
    return kc_spec(stem_zh=f'已知随机事件 $A, B$ 满足 $P(A)={float(pa):g},\\; P(B)={float(pb):g},\\; P(AB)={float(pab):g}$，则并事件概率 $P(A \\cup B)$ 等于：', stem_en=f'Given $P(A)={float(pa):g}, P(B)={float(pb):g}, P(AB)={float(pab):g}$, compute $P(A \\cup B)$:', correct_zh=f'${float(p_union):g}$', correct_en=f'${float(p_union):g}$', distractors_zh=[f'${float(pa + pb):g}$', f'${float(pa + pb + pab):g}$', f'${float(1 - p_union):g}$'], distractors_en=[f'${float(pa + pb):g}$', f'${float(pa + pb + pab):g}$', f'${float(1 - p_union):g}$'], explanation_zh=f'由概率加法（容斥）公式 $P(A\\cup B) = P(A)+P(B)-P(AB) = {float(pa):g}+{float(pb):g}-{float(pab):g} = {float(p_union):g}$。', explanation_en=f'$P(A\\cup B) = P(A) + P(B) - P(AB) = {float(p_union):g}$.', misc_codes=('up_prob_out_of_bounds', 'up_indep_vs_mut_excl', 'up_cond_vs_joint_swap'))


def _up_m1_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    p1_n = rng.choice([2, 3, 4])
    p2_n = rng.choice([1, 2])
    if p1_n == p2_n:
        p1_n += 1
    ans = Fraction(p1_n, p1_n + p2_n)
    return kc_spec(stem_zh=f'两台同型号机床产量各占一半（各 $1/2$），甲机床次品率为 $0.{p1_n}$，乙机床次品率为 $0.{p2_n}$。现随机抽检一件发现是次品，则它由甲机床生产的概率为：', stem_en=f'Machines $M_1, M_2$ each produce half of items with defect rates $0.{p1_n}$ and $0.{p2_n}$. Given an item is defective, probability it came from $M_1$:', correct_zh=f'${fmt_frac(ans)}$', correct_en=f'${fmt_frac(ans)}$', distractors_zh=[f'${fmt_frac(Fraction(p2_n, p1_n + p2_n))}$', f'${fmt_frac(Fraction(p1_n, 10))}$', f'${fmt_frac(Fraction(p1_n + p2_n, 20))}$'], distractors_en=[f'${fmt_frac(Fraction(p2_n, p1_n + p2_n))}$', f'${fmt_frac(Fraction(p1_n, 10))}$', f'${fmt_frac(Fraction(p1_n + p2_n, 20))}$'], explanation_zh=f'由全概率与贝叶斯公式：$P(M_1\\mid D) = \\frac{{0.5\\times 0.{p1_n}}}{{0.5\\times 0.{p1_n} + 0.5\\times 0.{p2_n}}} = \\frac{{{p1_n}}}{{{p1_n + p2_n}}} = {fmt_frac(ans)}$。', explanation_en=f"Bayes' rule gives $\\frac{{0.5(0.{p1_n})}}{{0.5(0.{p1_n})+0.5(0.{p2_n})}} = {fmt_frac(ans)}$.", misc_codes=('up_total_prob_branch_miss', 'up_cond_vs_joint_swap', 'up_prob_out_of_bounds'))


def _up_m1_k7(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='设事件 $A, B$ 均满足 $0 < P(A) < 1$ 且 $0 < P(B) < 1$，关于「相互独立」与「互不相容（互斥）」的关系，正确的是：', stem_en='For events $A, B$ with $0 < P(A), P(B) < 1$, which relates independence and mutual exclusivity?', correct_zh='互斥与独立不能同时成立', correct_en='They cannot both hold ($P(AB)=0 \\neq P(A)P(B)$)', distractors_zh=['事件互斥则相互独立', '事件相互独立则必互不相容', '独立与互斥在概率论中是完全等价的同义概念'], distractors_en=['Mutually exclusive events are independent', 'Independent events are mutually exclusive', 'Independence and mutual exclusivity are equivalent'], explanation_zh='互斥意味着 $P(AB)=0$（发生一个另一个必不发生，强负相关）；正概率事件独立要求 $P(AB)=P(A)P(B)>0$，矛盾。', explanation_en='Positive-probability disjoint events have $P(AB)=0 < P(A)P(B)$, so they are strongly dependent.', misc_codes=('up_indep_vs_mut_excl', 'up_cond_vs_joint_swap', 'up_prob_out_of_bounds'))


def _up_m2_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n = rng.choice([20, 40, 50])
    p = Fraction(1, 5)
    ex = n * p
    var = n * p * (1 - p)
    return kc_spec(stem_zh=f'设随机变量 $X \\sim B({n}, 0.2)$ 服从二项分布，则数学期望 $E(X)$ 与方差 $\\mathrm{{Var}}(X)$ 分别为：', stem_en=f'For binomial $X \\sim B({n}, 0.2)$, find $E(X)$ and $\\text{{Var}}(X)$:', correct_zh=f'$E(X) = {float(ex):g},\\; \\mathrm{{Var}}(X) = {float(var):g}$', correct_en=f'$E(X) = {float(ex):g},\\; \\text{{Var}}(X) = {float(var):g}$', distractors_zh=[f'$E(X) = {float(ex):g},\\; \\mathrm{{Var}}(X) = {float(ex):g}$', f'$E(X) = {float(var):g},\\; \\mathrm{{Var}}(X) = {float(ex):g}$', f'$E(X) = {float(ex):g},\\; \\mathrm{{Var}}(X) = {float(n * p * p):g}$'], distractors_en=[f'$E(X) = {float(ex):g},\\; \\text{{Var}}(X) = {float(ex):g}$', f'$E(X) = {float(var):g},\\; \\text{{Var}}(X) = {float(ex):g}$', f'$E(X) = {float(ex):g},\\; \\text{{Var}}(X) = {float(n * p * p):g}$'], explanation_zh=f'二项分布 $B(n,p)$ 期望 $np={float(ex):g}$、方差 $np(1-p)={n}\\times 0.2\\times 0.8={float(var):g}$。', explanation_en=f'For $B(n,p)$, $E(X)=np={float(ex):g}$ and $\\text{{Var}}(X)=np(1-p)={float(var):g}$.', misc_codes=('up_binom_poisson_param', 'up_pmf_pdf_norm_const', 'up_normal_std_var_sd'))


def _up_m2_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='某电子元件寿命 $X$ 服从参数为 $\\lambda$ 的指数分布。已知该元件已正常工作了 $100$ 小时，它能继续工作至少 $50$ 小时的条件概率 $P(X > 150 \\mid X > 100)$ 等于：', stem_en='Component lifetime $X \\sim \\text{Exp}(\\lambda)$. Given it lasted $100$ hours, probability it lasts at least $50$ more hours ($P(X>150\\mid X>100)$):', correct_zh='$P(X > 50) = e^{-50\\lambda}$', correct_en='$P(X > 50) = e^{-50\\lambda}$', distractors_zh=['$P(X > 150) = e^{-150\\lambda}$', '$P(X > 100) = e^{-100\\lambda}$', '$1 - e^{-50\\lambda}$'], distractors_en=['$P(X > 150) = e^{-150\\lambda}$', '$P(X > 100) = e^{-100\\lambda}$', '$1 - e^{-50\\lambda}$'], explanation_zh='指数分布具有无记忆性：$P(X > s+t \\mid X > s) = P(X > t)$，剩余寿命分布与已使用时长无关。', explanation_en='By the memoryless property of Exponential($\\lambda$), $P(X>150\\mid X>100) = P(X>50) = e^{-50\\lambda}$.', misc_codes=('up_exp_memoryless_err', 'up_pmf_pdf_norm_const', 'up_normal_std_var_sd'))


def _up_m2_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    mu = rng.choice([10, 20, 50])
    sd = rng.choice([2, 3, 4])
    var = sd * sd
    x = mu + 2 * sd
    return kc_spec(stem_zh=f'设随机变量 $X \\sim N({mu}, {var})$（第二参数为方差 $\\sigma^2$），将观测值 $X = {x}$ 标准化为 $Z \\sim N(0, 1)$ 等于：', stem_en=f'Let $X \\sim N({mu}, {var})$ (second parameter is variance $\\sigma^2$). Standardize $X = {x}$ to $Z$:', correct_zh='$2$', correct_en='$2$', distractors_zh=[f'${fmt_frac(Fraction(x - mu, var))}$', f'${x - mu}$', '$-2$'], distractors_en=[f'${fmt_frac(Fraction(x - mu, var))}$', f'${x - mu}$', '$-2$'], explanation_zh=f'标准差 $\\sigma = \\sqrt{{{var}}} = {sd}$，标准化公式 $Z = \\frac{{X - \\mu}}{{\\sigma}} = \\frac{{{x} - {mu}}}{{{sd}}} = 2$（切勿误除方差 $\\sigma^2$）。', explanation_en=f'Standard deviation $\\sigma = \\sqrt{{{var}}} = {sd}$, so $Z = ({x}-{mu})/{sd} = 2$.', misc_codes=('up_normal_std_var_sd', 'up_var_scale_no_square', 'up_pmf_pdf_norm_const'))


def _up_m3_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='设二维连续型随机变量 $(X, Y)$ 联合密度为 $f(x, y) = k$（当 $0 < x < 2,\\; 0 < y < 3$ 时），其余为 $0$，则归一化常数 $k$ 等于：', stem_en='$(X, Y)$ has constant joint PDF $f(x, y) = k$ on $0<x<2,\\; 0<y<3$ and $0$ elsewhere. Find $k$:', correct_zh='$\\frac{1}{6}$', correct_en='$\\frac{1}{6}$', distractors_zh=['$6$', '$\\frac{1}{5}$', '$\\frac{1}{3}$'], distractors_en=['$6$', '$\\frac{1}{5}$', '$\\frac{1}{3}$'], explanation_zh='联合密度在全平面积分必须等于 $1$：$\\iint f(x,y)dxdy = k \\times (2\\times 3) = 1 \\implies k = 1/6$。', explanation_en='Total integral over the $2\\times 3$ rectangle must equal $1$, so $k = 1/6$.', misc_codes=('up_joint_pdf_region_lim', 'up_marginal_int_var_swap', 'up_cond_pdf_denom_miss'))


def _up_m3_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='设二维连续型随机变量 $(X, Y)$ 在区域 $D = \\{(x,y) \\mid 0 < x < y < 1\\}$ 上服从均匀分布，则 $X$ 的边缘概率密度 $f_X(x)$ 在 $0 < x < 1$ 内的表达式为：', stem_en='$(X, Y)$ is uniform on triangle $0 < x < y < 1$. Find the marginal PDF $f_X(x)$ for $0 < x < 1$:', correct_zh='$2(1 - x)$', correct_en='$2(1 - x)$', distractors_zh=['$2x$', '$1$', '$1 - x$'], distractors_en=['$2x$', '$1$', '$1 - x$'], explanation_zh='三角形面积为 $1/2$，故联合密度 $f(x,y)=2$；积分 $f_X(x) = \\int_x^1 2\\,dy = 2(1 - x)$。', explanation_en='Joint PDF is $2$ on the triangle of area $1/2$, so $f_X(x) = \\int_x^1 2\\,dy = 2(1 - x)$.', misc_codes=('up_marginal_int_var_swap', 'up_joint_pdf_region_lim', 'up_cond_pdf_denom_miss'))


def _up_m3_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='关于条件期望 $E[Y \\mid X]$ 与全期望公式的关系，下列恒等式（当期望存在时）成立的是：', stem_en='By the Law of Total Expectation (when expectations exist), which identity holds for $E[Y]$?', correct_zh='$E[Y] = E[E[Y \\mid X]]$', correct_en='$E[Y] = E[E[Y \\mid X]]$', distractors_zh=['$E[Y] = E[Y \\mid X] + E[X]$', '$\\mathrm{Var}(Y) = E[\\mathrm{Var}(Y \\mid X)]$', '$E[Y \\mid X] = E[Y] / E[X]$'], distractors_en=['$E[Y] = E[Y \\mid X] + E[X]$', '$\\text{Var}(Y) = E[\\text{Var}(Y \\mid X)]$', '$E[Y \\mid X] = E[Y] / E[X]$'], explanation_zh='全期望公式 $E[Y] = E[E[Y\\mid X]]$（重期望定理）；方差分解还需加上 $\\mathrm{Var}(E[Y\\mid X])$。', explanation_en='Tower property states $E[Y] = E[E[Y\\mid X]]$; total variance includes an extra $\\text{Var}(E[Y\\mid X])$ term.', misc_codes=('up_cond_pdf_denom_miss', 'up_expect_var_e_x2_err', 'up_joint_pdf_region_lim'))


def _up_m4_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    l1 = rng.choice([2, 3])
    l2 = rng.choice([4, 5])
    lsum = l1 + l2
    return kc_spec(stem_zh=f'设独立随机变量 $X \\sim P({l1})$ 与 $Y \\sim P({l2})$ 均服从泊松分布，则和 $Z = X + Y$ 的分布及方差 $\\mathrm{{Var}}(Z)$ 分别为：', stem_en=f'If independent $X \\sim \\text{{Poisson}}({l1})$ and $Y \\sim \\text{{Poisson}}({l2})$, find the distribution and variance of $Z = X + Y$:', correct_zh=f'$P({lsum})$，方差 ${lsum}$', correct_en=f'$\\text{{Poisson}}({lsum})$, variance ${lsum}$', distractors_zh=[f'$P({l1 * l2})$，方差 ${l1 * l2}$', f'$P({lsum})$，方差 ${l1 * l1 + l2 * l2}$', f'$P({abs(l2 - l1)})$，方差 ${lsum}$'], distractors_en=[f'$\\text{{Poisson}}({l1 * l2})$, variance ${l1 * l2}$', f'$\\text{{Poisson}}({lsum})$, variance ${l1 * l1 + l2 * l2}$', f'$\\text{{Poisson}}({abs(l2 - l1)})$, variance ${lsum}$'], explanation_zh=f'独立泊松分布具有可加性：$X+Y \\sim P({l1}+{l2}) = P({lsum})$，且泊松分布方差等于参数 ${lsum}$。', explanation_en=f'Independent Poissons add: $X+Y \\sim \\text{{Poisson}}({lsum})$, whose variance equals ${lsum}$.', misc_codes=('up_binom_poisson_param', 'up_conv_z_bounds_err', 'up_max_min_cdf_power'))


def _up_m4_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='设 $X_1, X_2$ 相互独立且均服从 $[0, 1]$ 上的均匀分布，令 $M = \\max(X_1, X_2)$，则在 $z \\in [0, 1]$ 上 $M$ 的分布函数 $F_M(z)$ 为：', stem_en='Let $X_1, X_2 \\stackrel{\\text{iid}}{\\sim} \\text{Uniform}(0, 1)$ and $M = \\max(X_1, X_2)$. Find CDF $F_M(z)$ for $z \\in [0, 1]$:', correct_zh='$z^2$', correct_en='$z^2$', distractors_zh=['$1 - (1 - z)^2$', '$2z$', '$z$'], distractors_en=['$1 - (1 - z)^2$', '$2z$', '$z$'], explanation_zh='$\\max(X_1, X_2) \\le z$ 等价于 $X_1 \\le z$ 且 $X_2 \\le z$，由独立性得 $F_M(z) = F_{X_1}(z)F_{X_2}(z) = z^2$。', explanation_en='$P(\\max(X_1,X_2) \\le z) = P(X_1\\le z)P(X_2\\le z) = z^2$.', misc_codes=('up_max_min_cdf_power', 'up_conv_z_bounds_err', 'up_uncorr_vs_indep_trap'))


def _up_m4_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='关于随机变量「不相关（$\\mathrm{Cov}(X,Y)=0$）」与「相互独立」之间的逻辑关系，下列说法正确的是：', stem_en='Which statement accurately connects uncorrelateness ($\\text{Cov}(X,Y)=0$) and statistical independence?', correct_zh='独立必不相关；一般分布不相关未必独立，但二维正态分布不相关等价于独立', correct_en='Independence implies zero covariance; converse holds for jointly normal $(X,Y)$ but not in general', distractors_zh=['对任何随机变量，不相关都等价于相互独立', '二维正态分布不相关时依然可能相互不独立', '相互独立时协方差可以不为零'], distractors_en=['Zero covariance implies independence for all distributions', 'Jointly normal uncorrelated variables can still be dependent', 'Independent variables may have nonzero covariance'], explanation_zh='例如 $X\\sim U(-1,1), Y=X^2$ 满足 $\\mathrm{Cov}(X,Y)=0$ 却强函数相关；仅在联合正态时两者等价。', explanation_en='For $(X, X^2)$ with symmetric $X$, $\\text{Cov}=0$ despite functional dependence; joint normality forces equivalence.', misc_codes=('up_uncorr_vs_indep_trap', 'up_var_sum_drop_cov', 'up_conv_z_bounds_err'))


def _up_m5_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a = rng.choice([2, 3, 4])
    b = rng.choice([5, 7])
    v = rng.choice([2, 3])
    ans = a * a * v
    return kc_spec(stem_zh=f'已知随机变量方差 $\\mathrm{{Var}}(X) = {v}$，则线性变换后的方差 $\\mathrm{{Var}}({a}X + {b})$ 等于：', stem_en=f'Given $\\text{{Var}}(X) = {v}$, compute $\\text{{Var}}({a}X + {b})$:', correct_zh=f'${ans}$', correct_en=f'${ans}$', distractors_zh=[f'${a * v}$', f'${a * v + b}$', f'${ans + b}$'], distractors_en=[f'${a * v}$', f'${a * v + b}$', f'${ans + b}$'], explanation_zh=f'常数平移 ${b}$ 不改变离散度、比例系数 ${a}$ 需平方：$\\mathrm{{Var}}({a}X+{b}) = {a}^2\\mathrm{{Var}}(X) = {ans}$。', explanation_en=f'$\\text{{Var}}({a}X+{b}) = {a}^2\\text{{Var}}(X) = {ans}$.', misc_codes=('up_var_scale_no_square', 'up_expect_var_e_x2_err', 'up_var_sum_drop_cov'))


def _up_m5_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    vx = rng.choice([4, 5])
    vy = rng.choice([3, 6])
    cov = rng.choice([1, 2])
    ans = vx + vy - 2 * cov
    return kc_spec(stem_zh=f'已知 $\\mathrm{{Var}}(X) = {vx},\\; \\mathrm{{Var}}(Y) = {vy}$，协方差 $\\mathrm{{Cov}}(X, Y) = {cov}$，则 $\\mathrm{{Var}}(X - Y)$ 等于：', stem_en=f'Given $\\text{{Var}}(X)={vx}, \\text{{Var}}(Y)={vy}, \\text{{Cov}}(X, Y)={cov}$, compute $\\text{{Var}}(X - Y)$:', correct_zh=f'${ans}$', correct_en=f'${ans}$', distractors_zh=[f'${vx - vy}$', f'${vx + vy + 2 * cov}$', f'${vx + vy}$'], distractors_en=[f'${vx - vy}$', f'${vx + vy + 2 * cov}$', f'${vx + vy}$'], explanation_zh=f'方差差公式 $\\mathrm{{Var}}(X-Y) = \\mathrm{{Var}}(X) + \\mathrm{{Var}}(Y) - 2\\mathrm{{Cov}}(X,Y) = {vx} + {vy} - 2\\times {cov} = {ans}$。', explanation_en=f'$\\text{{Var}}(X-Y) = \\text{{Var}}(X)+\\text{{Var}}(Y)-2\\text{{Cov}}(X,Y) = {ans}$.', misc_codes=('up_var_sum_drop_cov', 'up_var_scale_no_square', 'up_expect_var_e_x2_err'))


def _up_m5_k7(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    sd = rng.choice([3, 5])
    eps = 2 * sd
    return kc_spec(stem_zh=f'已知随机变量 $X$ 的方差 $\\mathrm{{Var}}(X) = {sd * sd}$，利用切比雪夫不等式估计概率 $P(|X - E(X)| \\ge {eps})$ 的上界为：', stem_en=f"If $\\text{{Var}}(X) = {sd * sd}$, use Chebyshev's inequality to upper-bound $P(|X - E(X)| \\ge {eps})$:", correct_zh='$1/4$', correct_en='$1/4$', distractors_zh=[f'$1/{eps}$', '$3/4$', f'$1/{sd}$'], distractors_en=[f'$1/{eps}$', '$3/4$', f'$1/{sd}$'], explanation_zh=f'切比雪夫不等式：$P(|X-\\mu|\\ge \\varepsilon) \\le \\frac{{\\sigma^2}}{{\\varepsilon^2}} = \\frac{{{sd}^2}}{{{eps}^2}} = \\frac{{1}}{{4}}$。', explanation_en=f'Chebyshev gives $P(|X-\\mu|\\ge {eps}) \\le \\frac{{\\sigma^2}}{{\\varepsilon^2}} = \\frac{{{sd * sd}}}{{{eps * eps}}} = \\frac{{1}}{{4}}$.', misc_codes=('up_chebyshev_bound_dir', 'up_expect_var_e_x2_err', 'up_var_scale_no_square'))


def _up_m6_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='辛钦大数定律揭示了独立同分布随机变量序列（数学期望 $\\mu$ 存在）的算术平均值 $\\bar{X}_n = \\frac{1}{n}\\sum_{i=1}^n X_i$ 在 $n\\to\\infty$ 时的收敛方式是：', stem_en="Khinchin's Law of Large Numbers states that for i.i.d. $X_i$ with finite mean $\\mu$, $\\bar{X}_n$ converges to $\\mu$:", correct_zh='依概率收敛于期望 $\\mu$', correct_en='In probability to $\\mu$ ($\\bar{X}_n \\xrightarrow{P} \\mu$)', distractors_zh=['依分布收敛于标准正态分布 $N(0, 1)$', '对于任意有限样本量 $n$ 严格等于 $\\mu$', '依概率收敛于总体方差 $\\sigma^2$'], distractors_en=['In distribution to standard normal $N(0, 1)$', 'Exactly equal to $\\mu$ for any finite $n$', 'In probability to the population variance $\\sigma^2$'], explanation_zh='大数定律刻画样本均值依概率收敛于期望 $\\mu$（中心极限定理才刻画标准化后依分布收敛于 $N(0,1)$）。', explanation_en='LLN establishes convergence in probability of $\\bar{X}_n$ to $\\mu$; CLT gives asymptotic normality.', misc_codes=('up_chebyshev_bound_dir', 'up_clt_sqrt_n_scale_err', 'up_prob_out_of_bounds'))


def _up_m6_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    mu = rng.choice([50, 60])
    sd = rng.choice([3, 5])
    n = rng.choice([16, 36])
    se = Fraction(sd, int(math.isqrt(n)))
    return kc_spec(stem_zh=f'设独立同分布样本均值 $\\bar{{X}}$ 来自均值为 $\\mu={mu}$、标准差为 $\\sigma={sd}$ 的总体，样本容量 $n={n}$，由中心极限定理，$\\bar{{X}}$ 近似服从的正态分布的方差为：', stem_en=f'Sample mean $\\bar{{X}}$ comes from $n={n}$ i.i.d. draws with mean $\\mu={mu}$ and $\\sigma={sd}$. By CLT, what is the variance of $\\bar{{X}}$?', correct_zh=f'${fmt_frac(se * se)}$', correct_en=f'${fmt_frac(se * se)}$', distractors_zh=[f'${sd * sd}$', f'${fmt_frac(Fraction(sd, n))}$', f'${fmt_frac(se)}$'], distractors_en=[f'${sd * sd}$', f'${fmt_frac(Fraction(sd, n))}$', f'${fmt_frac(se)}$'], explanation_zh=f'样本均值方差为 $\\mathrm{{Var}}(\\bar{{X}}) = \\frac{{\\sigma^2}}{{n}} = \\frac{{{sd}^2}}{{{n}}} = {fmt_frac(se * se)}$。', explanation_en=f'$\\text{{Var}}(\\bar{{X}}) = \\sigma^2/n = {sd}^2/{n} = {fmt_frac(se * se)}$.', misc_codes=('up_clt_sqrt_n_scale_err', 'up_normal_std_var_sd', 'up_prob_out_of_bounds'))


def _up_m7_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n = rng.choice([10, 16, 25])
    return kc_spec(stem_zh=f'从总体抽取容量为 $n = {n}$ 的样本计算无偏样本方差 $S^2$ 时，离差平方和 $\\sum_{{i=1}}^{{{n}}} (X_i - \\bar{{X}})^2$ 应当除以：', stem_en=f'For a sample of size $n = {n}$, unbiased sample variance $S^2$ divides $\\sum (X_i - \\bar{{X}})^2$ by:', correct_zh=f'${n - 1}$', correct_en=f'${n - 1}$', distractors_zh=[f'${n}$', f'${n + 1}$', f'${n - 2}$'], distractors_en=[f'${n}$', f'${n + 1}$', f'${n - 2}$'], explanation_zh=f'用样本均值 $\\bar{{X}}$ 替代总体均值 $\\mu$ 消耗了 $1$ 个自由度，故分母须为 $n - 1 = {n - 1}$ 才满足 $E[S^2] = \\sigma^2$。', explanation_en=f'Estimating $\\mu$ with $\\bar{{X}}$ consumes $1$ degree of freedom, requiring $n - 1 = {n - 1}$ for unbiasedness.', misc_codes=('up_sample_var_n_vs_n1', 'up_expect_var_e_x2_err', 'up_chi2_t_f_dof_err'))


def _up_m7_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n = rng.choice([5, 8, 10])
    return kc_spec(stem_zh=f'设随机变量 $Y \\sim \\chi^2({n})$（自由度为 ${n}$ 的卡方分布），则 $Y$ 的数学期望 $E(Y)$ 与方差 $\\mathrm{{Var}}(Y)$ 分别是：', stem_en=f'If $Y \\sim \\chi^2({n})$, find $E(Y)$ and $\\text{{Var}}(Y)$:', correct_zh=f'$E(Y) = {n},\\; \\mathrm{{Var}}(Y) = {2 * n}$', correct_en=f'$E(Y) = {n},\\; \\text{{Var}}(Y) = {2 * n}$', distractors_zh=[f'$E(Y) = {n},\\; \\mathrm{{Var}}(Y) = {n}$', f'$E(Y) = {2 * n},\\; \\mathrm{{Var}}(Y) = {n}$', f'$E(Y) = 0,\\; \\mathrm{{Var}}(Y) = {n}$'], distractors_en=[f'$E(Y) = {n},\\; \\text{{Var}}(Y) = {n}$', f'$E(Y) = {2 * n},\\; \\text{{Var}}(Y) = {n}$', f'$E(Y) = 0,\\; \\text{{Var}}(Y) = {n}$'], explanation_zh=f'$\\chi^2(n)$ 是 $n$ 个独立标准正态平方和，其期望为自由度 $n={n}$，方差为 $2n={2 * n}$。', explanation_en=f'For $\\chi^2(n)$, mean is $n={n}$ and variance is $2n={2 * n}$.', misc_codes=('up_chi2_t_f_dof_err', 'up_sample_var_n_vs_n1', 'up_prob_out_of_bounds'))


def _up_m7_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    m = rng.choice([4, 6])
    n = rng.choice([8, 10])
    return kc_spec(stem_zh=f'若随机变量 $F \\sim F({m}, {n})$，则倒数随机变量 $1/F$ 所服从的分布是：', stem_en=f'If $F \\sim F({m}, {n})$, what distribution does $1/F$ follow?', correct_zh=f'$F({n}, {m})$', correct_en=f'$F({n}, {m})$', distractors_zh=[f'$F({m}, {n})$', f'$t({n - m})$', f'$\\chi^2({m + n})$'], distractors_en=[f'$F({m}, {n})$', f'$t({n - m})$', f'$\\chi^2({m + n})$'], explanation_zh=f'由 $F$ 分布比值定义，分子分母互换即自由度对调，故 $1/F \\sim F({n}, {m})$。', explanation_en=f'Inverting an $F({m},{n})$ ratio swaps numerator and denominator degrees of freedom to $F({n},{m})$.', misc_codes=('up_chi2_t_f_dof_err', 'up_sample_var_n_vs_n1', 'up_prob_out_of_bounds'))


def _up_m7_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n = rng.choice([8, 12, 16])
    return kc_spec(stem_zh=f'设 $X_1,\\dots,X_{{{n}}}$ 为来自正态总体 $N(\\mu, \\sigma^2)$ 的简单随机样本，$S^2$ 为样本方差，则统计量 $\\frac{{({n}-1)S^2}}{{\\sigma^2}}$ 服从：', stem_en=f'Let $X_1,\\dots,X_{{{n}}} \\stackrel{{\\text{{iid}}}}{{\\sim}} N(\\mu, \\sigma^2)$. What distribution does $\\frac{{({n}-1)S^2}}{{\\sigma^2}}$ follow?', correct_zh=f'$\\chi^2({n - 1})$ 分布', correct_en=f'$\\chi^2({n - 1})$', distractors_zh=[f'$\\chi^2({n})$ 分布', f'$t({n - 1})$ 分布', '$N(0, 1)$ 分布'], distractors_en=[f'$\\chi^2({n})$', f'$t({n - 1})$', '$N(0, 1)$'], explanation_zh=f'正态总体抽样定理：$\\frac{{(n-1)S^2}}{{\\sigma^2}} \\sim \\chi^2(n-1) = \\chi^2({n - 1})$，且 $\\bar{{X}}$ 与 $S^2$ 相互独立。', explanation_en=f"By Cochran's / sampling theorem, $(n-1)S^2/\\sigma^2 \\sim \\chi^2({n - 1})$.", misc_codes=('up_chi2_t_f_dof_err', 'up_clt_sqrt_n_scale_err', 'up_sample_var_n_vs_n1'))


def _up_m8_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='设总体 $X$ 服从参数为 $\\lambda > 0$ 的泊松分布 $P(\\lambda)$（已知 $E(X)=\\lambda$），样本均值为 $\\bar{X}$，则 $\\lambda$ 的矩估计量为：', stem_en='For an i.i.d. sample from $\\text{Poisson}(\\lambda)$ with sample mean $\\bar{X}$, what is the method-of-moments estimator $\\hat{\\lambda}$?', correct_zh='$\\hat{\\lambda} = \\bar{X}$', correct_en='$\\hat{\\lambda} = \\bar{X}$', distractors_zh=['$\\hat{\\lambda} = 1/\\bar{X}$', '$\\hat{\\lambda} = \\bar{X}^2$', '$\\hat{\\lambda} = S^2 / \\bar{X}$'], distractors_en=['$\\hat{\\lambda} = 1/\\bar{X}$', '$\\hat{\\lambda} = \\bar{X}^2$', '$\\hat{\\lambda} = S^2 / \\bar{X}$'], explanation_zh='令一阶总体矩 $E(X)=\\lambda$ 等于一阶样本矩 $\\bar{X}$，直接解得 $\\hat{\\lambda} = \\bar{X}$。', explanation_en='Equating first population moment $E(X)=\\lambda$ to sample mean $\\bar{X}$ gives $\\hat{\\lambda}=\\bar{X}$.', misc_codes=('up_mle_log_deriv_miss', 'up_sample_var_n_vs_n1', 'up_ci_known_vs_unknown_s'))


def _up_m8_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='设总体 $X \\sim U(0, \\theta)$（均匀分布，$\\theta > 0$ 未知），样本观察值为 $x_1, \\dots, x_n$，则未知参数 $\\theta$ 的极大似然估计（MLE）为：', stem_en='For an i.i.d. sample $x_1, \\dots, x_n$ from $\\text{Uniform}(0, \\theta)$, find the MLE $\\hat{\\theta}_{\\text{MLE}}$:', correct_zh='$\\max(x_1, \\dots, x_n)$', correct_en='$\\max(x_1, \\dots, x_n)$', distractors_zh=['$2\\bar{x}$', '$\\bar{x}$', '$\\min(x_1, \\dots, x_n)$'], distractors_en=['$2\\bar{x}$', '$\\bar{x}$', '$\\min(x_1, \\dots, x_n)$'], explanation_zh='似然函数 $L(\\theta)=\\theta^{-n}\\mathbf{1}_{\\theta \\ge \\max x_i}$ 在 $\\theta \\ge \\max x_i$ 上单调递减，故在边界 $\\hat{\\theta}=\\max(x_1,\\dots,x_n)$ 取极大值。', explanation_en='$L(\\theta)=\\theta^{-n}$ for $\\theta \\ge \\max x_i$ decreases with $\\theta$, so it is maximized at $\\hat{\\theta}=\\max x_i$.', misc_codes=('up_mle_log_deriv_miss', 'up_rv_func_jacobian_err', 'up_ci_known_vs_unknown_s'))


def _up_m8_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='设 $\\hat{\\theta}_1$ 和 $\\hat{\\theta}_2$ 都是未知参数 $\\theta$ 的无偏估计量，若在一切样本容量下均有 $\\mathrm{Var}(\\hat{\\theta}_1) < \\mathrm{Var}(\\hat{\\theta}_2)$，则称：', stem_en='If $\\hat{\\theta}_1$ and $\\hat{\\theta}_2$ are both unbiased for $\\theta$ with $\\text{Var}(\\hat{\\theta}_1) < \\text{Var}(\\hat{\\theta}_2)$, then $\\hat{\\theta}_1$ is:', correct_zh='$\\hat{\\theta}_1$ 比 $\\hat{\\theta}_2$ 更有效', correct_en='More efficient than $\\hat{\\theta}_2$', distractors_zh=['$\\hat{\\theta}_1$ 是有偏估计但相合性更强', '$\\hat{\\theta}_2$ 比 $\\hat{\\theta}_1$ 更有效', '两者无偏故精度完全等价'], distractors_en=['Biased but more consistent', 'Less efficient than $\\hat{\\theta}_2$', 'Equally precise since both are unbiased'], explanation_zh='评价点估计量三大标准：无偏性（期望等于真值）、有效性（同为无偏时方差更小者更优）、相合性（依概率收敛于真值）。', explanation_en='Among unbiased estimators, smaller variance defines higher efficiency.', misc_codes=('up_sample_var_n_vs_n1', 'up_mle_log_deriv_miss', 'up_ci_known_vs_unknown_s'))


def _up_m8_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='对正态总体 $N(\\mu, \\sigma^2)$（其中总体方差 $\\sigma^2$ **未知**）构建均值 $\\mu$ 的 $95\\%$ 置信区间时，枢轴量应使用：', stem_en='When constructing a $95\\%$ confidence interval for $\\mu$ of $N(\\mu, \\sigma^2)$ with **unknown** $\\sigma^2$, which pivotal distribution is used?', correct_zh='自由度为 $n - 1$ 的 $t$ 分布（$t_{n-1}$）', correct_en='$t$-distribution with $n - 1$ degrees of freedom', distractors_zh=['标准正态分布 $N(0, 1)$', '自由度为 $n$ 的卡方分布 $\\chi^2(n)$', '自由度为 $n$ 的 $t$ 分布（$t_n$）'], distractors_en=['Standard normal $N(0, 1)$', 'Chi-square $\\chi^2(n)$ distribution', '$t$-distribution with $n$ degrees of freedom'], explanation_zh='方差未知时用样本标准差 $S$ 替代 $\\sigma$，枢轴量 $\\frac{\\bar{X}-\\mu}{S/\\sqrt{n}} \\sim t(n - 1)$。', explanation_en='Replacing unknown $\\sigma$ with $S$ yields $(\\bar{X}-\\mu)/(S/\\sqrt{n}) \\sim t(n-1)$.', misc_codes=('up_ci_known_vs_unknown_s', 'up_normal_std_var_sd', 'up_mle_log_deriv_miss'))


def _up_m9_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    alpha = rng.choice([0.05, 0.01])
    p_val = 0.004 if alpha == 0.01 else 0.021
    return kc_spec(stem_zh=f'在某显著性水平 $\\alpha = {alpha}$ 的假设检验中，算得检验的 $p$ 值为 $p = {p_val}$，则统计决策结论应为：', stem_en=f'In a hypothesis test at significance level $\\alpha = {alpha}$, the observed $p$-value is $p = {p_val}$. Decision:', correct_zh=f'因为 $p \\le \\alpha$，在水平 $\\alpha={alpha}$ 下拒绝原假设 $H_0$', correct_en=f'Reject $H_0$ at $\\alpha={alpha}$ because $p \\le \\alpha$', distractors_zh=['因为 $p < \\alpha$，接受原假设 $H_0$ 并拒绝 $H_1$', f'因为 $p$ 值很小，证明 $H_0$ 为真的概率是 ${p_val}$', '需将显著性水平调高至 $0.5$ 才能做检验决策'], distractors_en=['Accept $H_0$ because $p < \\alpha$', f'Conclude $P(H_0\\\\text{{ is true}}) = {p_val}$', 'Cannot reject $H_0$ unless $p > \\alpha$'], explanation_zh='$p$ 值是在 $H_0$ 成立前提下出现比当前样本更极端结果的概率；当 $p \\le \\alpha$ 时拒绝原假设 $H_0$。', explanation_en=f'When $p = {p_val} \\le \\alpha = {alpha}$, the data is unlikely under $H_0$, so reject $H_0$.', misc_codes=('up_pval_reject_inverted', 'up_type1_alpha_type2_beta', 'up_ols_reg_slope_denom'))


def _up_m9_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='在假设检验中，第一类错误（$\\alpha$ 错误，“弃真”）与第二类错误（$\\beta$ 错误，“存伪”）的正确定义分别是：', stem_en='In hypothesis testing, Type I error ($\\alpha$) and Type II error ($\\beta$) correspond respectively to:', correct_zh='$\\alpha$ 为原假设 $H_0$ 为真却被拒绝；$\\beta$ 为 $H_0$ 为假却未被拒绝', correct_en='$\\alpha$: rejecting a true $H_0$; $\\beta$: failing to reject a false $H_0$', distractors_zh=['$\\alpha$ 为 $H_0$ 为假却被接受；$\\beta$ 为 $H_0$ 为真却被拒绝', '在样本量 $n$ 固定时可以同时将 $\\alpha$ 和 $\\beta$ 降到零', '显著性水平 $\\alpha$ 等于“接受备择假设时出错的绝对后验概率”'], distractors_en=['$\\alpha$: accepting false $H_0$; $\\beta$: rejecting true $H_0$', 'At fixed $n$, both $\\alpha$ and $\\beta$ can shrink simultaneously to zero', '$\\alpha$ is the posterior probability that $H_0$ is true'], explanation_zh='第一类错误是“弃真”（$H_0$ 真而拒绝 $H_0$），概率不超过显著性水平 $\\alpha$；第二类错误是“存伪”（$H_0$ 假而未拒绝）。', explanation_en='Type I error is a false positive (rejecting true $H_0$); Type II error is a false negative (failing to reject false $H_0$).', misc_codes=('up_type1_alpha_type2_beta', 'up_pval_reject_inverted', 'up_ols_reg_slope_denom'))


def _up_m9_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    x_bar = rng.choice([4, 5])
    y_bar = rng.choice([11, 13, 17])
    b1 = rng.choice([2, 3])
    b0 = y_bar - b1 * x_bar
    return kc_spec(stem_zh=f'一元线性回归样本均值 $(\\bar{{x}}, \\bar{{y}}) = ({x_bar}, {y_bar})$，最小二乘斜率估计 $\\hat{{\\beta}}_1 = {b1}$，则回归直线方程的截距估计 $\\hat{{\\beta}}_0$ 为：', stem_en=f'In simple linear regression with $(\\bar{{x}}, \\bar{{y}}) = ({x_bar}, {y_bar})$ and slope $\\hat{{\\beta}}_1 = {b1}$, find intercept $\\hat{{\\beta}}_0$:', correct_zh=f'${b0}$', correct_en=f'${b0}$', distractors_zh=[f'${y_bar + b1 * x_bar}$', f'${y_bar}$', f'${b1 * x_bar - y_bar}$'], distractors_en=[f'${y_bar + b1 * x_bar}$', f'${y_bar}$', f'${b1 * x_bar - y_bar}$'], explanation_zh=f'最小二乘回归直线必过样本中心点 $(\\bar{{x}}, \\bar{{y}})$，故 $\\hat{{\\beta}}_0 = \\bar{{y}} - \\hat{{\\beta}}_1\\bar{{x}} = {y_bar} - {b1}\\times {x_bar} = {b0}$。', explanation_en=f'The OLS line passes through $(\\bar{{x}}, \\bar{{y}})$, so $\\hat{{\\beta}}_0 = {y_bar} - {b1}({x_bar}) = {b0}$.', misc_codes=('up_ols_reg_slope_denom', 'up_var_sum_drop_cov', 'up_pval_reject_inverted'))


def _up_m9_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    sst = rng.choice([100, 200])
    ssr = rng.choice([80, 90]) if sst == 100 else rng.choice([160, 180])
    r2 = round(ssr / sst, 2)
    return kc_spec(stem_zh=f'在一元线性回归方差分析中，总离差平方和 $\\mathrm{{SST}} = {sst}$，回归平方和 $\\mathrm{{SSR}} = {ssr}$，则决定系数 $R^2$ 为：', stem_en=f'In linear regression ANOVA with total sum of squares $\\text{{SST}} = {sst}$ and regression $\\text{{SSR}} = {ssr}$, find $R^2$:', correct_zh=f'${r2:g}$', correct_en=f'${r2:g}$', distractors_zh=[f'${round(1.0 - r2, 2):g}$', f'${round(sst / ssr, 2):g}$', f'${round(r2 / 2, 2):g}$'], distractors_en=[f'${round(1.0 - r2, 2):g}$', f'${round(sst / ssr, 2):g}$', f'${round(r2 / 2, 2):g}$'], explanation_zh=f'决定系数 $R^2 = \\frac{{\\mathrm{{SSR}}}}{{\\mathrm{{SST}}}} = 1 - \\frac{{\\mathrm{{SSE}}}}{{\\mathrm{{SST}}}} = \\frac{{{ssr}}}{{{sst}}} = {r2:g}$。', explanation_en=f'Coefficient of determination $R^2 = \\text{{SSR}}/\\text{{SST}} = {ssr}/{sst} = {r2:g}$.', misc_codes=('up_ols_reg_slope_denom', 'up_pval_reject_inverted', 'up_type1_alpha_type2_beta'))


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
        s_zh = rf"设事件 $A \subset B$ 且 $P(A) = {pa},\; P(B) = {pb}$，关于概率单调性与德摩根律 $\overline{{A \cup B}}$ 的概率，正确的是："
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_prob_out_of_bounds", "up_event_op_demorgan_err", "up_indep_vs_mut_excl"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（互斥分解）：由 $A \subset B$ 写出 $B = A \cup (B - A)$ 且两项互斥。",
            r"第2步（公理推单调）：$P(B) = P(A) + P(B-A) \ge P(A)$。",
            r"第3步（对立事件）：$P(\bar{E}) = 1 - P(E)$，任何概率均须落于 $[0,1]$。",
        ),
    )


def _up_u01_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        pa = Fraction(rng.choice([1, 2]), 2) if False else Fraction(rng.choice([2, 3, 4]), 5)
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
        ex_zh = rf"第一次红球概率 $\frac{{{n_red}}}{{{n_tot}}}$，不放回下第二次条件概率 $\frac{{{n_red-1}}}{{{n_tot-1}}}$，乘积为 ${fmt_frac(ans)}$。"
        ex_en = rf"$P(R_1)P(R_2\mid R_1) = \frac{{{n_red}}}{{{n_tot}}}\cdot\frac{{{n_red-1}}}{{{n_tot-1}}} = {fmt_frac(ans)}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_cond_vs_joint_swap", "up_sampling_replace_mix", "up_prob_out_of_bounds"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（定条件链）：按时间或因果顺序写出 $P(ABC)=P(A)P(B\mid A)P(C\mid AB)$。",
            r"第2步（更新样本空间）：不放回抽样每次条件事件都要缩减分母与对应分子。",
            r"第3步（防乘反除反）：$P(B\mid A) = \frac{P(AB)}{P(A)}$，条件概率分母是已知条件事件概率。",
        ),
    )


def _up_u01_t10_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        pa, pb = rng.choice([(0.3, 0.4), (0.2, 0.5), (0.4, 0.6)])
        s_zh = rf"设随机事件 $A, B$ 满足 $P(A) = {pa},\; P(B) = {pb}$（均严格正概率）。关于「$A, B$ 相互独立」与「$A, B$ 互不相容」，本质辨析正确的是："
        s_en = rf"For events $A, B$ with $P(A)={pa} > 0$ and $P(B)={pb} > 0$, relate mutual independence and mutual exclusivity:"
        c_zh = rf"两者绝对不能共存：独立要求 $P(AB) = {round(pa * pb, 2):g} > 0$，而互不相容要求 $P(AB) = 0$"
        c_en = rf"Cannot coexist: independence requires $P(AB) = {round(pa * pb, 2):g} > 0$, whereas disjointness forces $P(AB) = 0$"
        d_zh = [
            r"互不相容的随机事件没有交集，因此必定相互独立",
            r"相互独立的随机事件互不影响，因此必定互不相容",
            r"两者在概率论中是等价的概念",
        ]
        d_en = [
            r"Mutually exclusive events have no overlap and are therefore independent",
            r"Independent events do not affect each other and are mutually exclusive",
            r"Independence and mutual exclusivity are equivalent",
        ]
        ex_zh = r"对正概率事件，互斥意味 $A$ 发生则 $B$ 必不发生（最强负相关，$P(B\mid A)=0 \neq P(B)$），与独立 $P(B\mid A)=P(B)$ 彻底冲突。"
        ex_en = r"With $P(A),P(B)>0$, disjointness implies $P(B\mid A)=0 \neq P(B)$, directly contradicting independence."
    else:
        p = rng.choice([0.3, 0.4, 0.5])
        s_zh = rf"已知随机事件 $A, B$ 互不相容（互斥），且 $P(A) = {p},\; P(B) = 0.2$，则条件概率 $P(A \mid B)$ 及二者是否相互独立的结论是："
        s_en = rf"If $A$ and $B$ are mutually exclusive with $P(A)={p}$ and $P(B)=0.2$, determine $P(A \mid B)$ and independence:"
        c_zh = r"$P(A \mid B) = 0$，且 $A, B$ 必不相互独立"
        c_en = r"$P(A \mid B) = 0$, and $A, B$ are strictly dependent ($P(A\mid B) \neq P(A)$)"
        d_zh = [
            rf"$P(A \mid B) = {p}$，且 $A, B$ 相互独立",
            rf"$P(A \mid B) = {round(p * 0.2, 2):g}$",
            r"$P(A \mid B) = 1$，因为 $B$ 发生决定了 $A$",
        ]
        d_en = [
            rf"$P(A \mid B) = {p}$ and $A, B$ are independent",
            rf"$P(A \mid B) = {round(p * 0.2, 2):g}$",
            r"$P(A \mid B) = 1$",
        ]
        ex_zh = rf"互不相容得 $AB = \varnothing \implies P(AB)=0$，故 $P(A\mid B)=0 \neq {p}=P(A)$，绝不独立。"
        ex_en = rf"Disjointness gives $P(AB)=0$, so $P(A\mid B)=0 \neq {p}=P(A)$, proving dependence."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_indep_vs_mut_excl", "up_cond_vs_joint_swap", "up_prob_out_of_bounds"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（写各自等式）：互斥 $\iff P(AB)=0$；独立 $\iff P(AB)=P(A)P(B)$。",
            r"第2步（正概率比对）：当 $P(A)>0, P(B)>0$ 时 $P(A)P(B)>0$ 不可能等于 $0$。",
            r"第3步（极值特例）：仅当至少一个事件概率为 $0$ 时两者才可同时成立。",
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
        ex_zh = r"由 $F(x)=P(X\le x)$ 包含等号（左闭右开累积），跳跃点处函数值取右极限，故规范三性质为单调不减、两端极限 $0$ 和 $1$、以及右连续。"
        ex_en = r"Because $F(x)=P(X\le x)$ includes the point $x$, $F$ is right-continuous, non-decreasing, with limits $0$ and $1$."
    else:
        c = rng.choice([2, 3, 4])
        s_zh = rf"某离散型随机变量 $X$ 在 $x={c}$ 处有概率跳跃 $P(X={c}) = 0.3$，记左极限 $F({c}^-) = 0.4$，则其分布函数在该点的值 $F({c})$ 必须满足右连续性等于："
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_cdf_three_props_miss", "up_cdf_left_vs_right_cont", "up_prob_out_of_bounds"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
        s_zh = rf"设随机变量 $X \sim N({mu}, {var})$（第二参数为方差 $\sigma^2$），将观测值 $X = {x}$ 标准化为 $Z = \frac{{X - \mu}}{{\sigma}} \sim N(0, 1)$ 等于（严防误除方差 $\sigma^2$）："
        s_en = rf"Let $X \sim N({mu}, {var})$ (second param is variance $\sigma^2$). Standardize $X={x}$ to $Z = (X-\mu)/\sigma$:"
        c_zh = r"$2$"
        c_en = r"$2$"
        d_zh = [
            rf"${wrong_var}$",
            rf"${x - mu}$",
            r"$-2$",
        ]
        d_en = [
            rf"${wrong_var}$",
            rf"${x - mu}$",
            r"$-2$",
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_normal_std_var_sd", "up_var_scale_no_square", "up_normal_sym_quantile_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（先开方取标准差）：$N(\mu, \sigma^2)$ 中第二参数是方差，务必先算 $\sigma = \sqrt{\sigma^2}$。",
            r"第2步（代入标准化）：$Z = \frac{X - \mu}{\sigma} \sim N(0, 1)$。",
            r"第3步（对称性转化）：$\Phi(-a) = 1 - \Phi(a)$，$P(|Z|\le a) = 2\Phi(a)-1$。",
        ),
    )


def _up_u02_t11_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        s_zh = rf"设 $X \sim U(0, 1)$（密度 $f_X(x)=1, 0<x<1$），作严格单调变换 $Y = {a}X + 1$。用密度公式法 $f_Y(y) = f_X(h(y))\lvert h'(y)\rvert$ 求 $f_Y(y)$ 及其支集范围："
        s_en = rf"For $X \sim \mathrm{{Uniform}}(0,1)$ and $Y = {a}X + 1$, use $f_Y(y) = f_X(h(y))|h'(y)|$ to find $f_Y(y)$ and its support:"
        c_zh = rf"$f_Y(y) = \frac{{1}}{{{a}}}$（当 $1 < y < {a + 1}$ 时），其余为 $0$"
        c_en = rf"$f_Y(y) = \frac{{1}}{{{a}}}$ for $1 < y < {a + 1}$, and $0$ elsewhere"
        d_zh = [
            rf"$f_Y(y) = 1$",
            rf"$f_Y(y) = \frac{{1}}{{{a}}}$",
            rf"$f_Y(y) = {a}$",
        ]
        d_en = [
            rf"$f_Y(y) = 1$ on $1 < y < {a+1}$",
            rf"$f_Y(y) = 1/{a}$ on $0 < y < 1$",
            rf"$f_Y(y) = {a}$",
        ]
        ex_zh = rf"反解 $x = h(y) = \frac{{y-1}}{{{a}}}$，$h'(y) = \frac{{1}}{{{a}}}$；且 $0<x<1$ 同步映射为 $1 < y < {a+1}$。"
        ex_en = rf"Inverse $h(y)=(y-1)/{a}$ gives $|h'(y)|=1/{a}$, and $0<x<1$ maps to support $1 < y < {a+1}$."
    else:
        lam = rng.choice([2, 3, 5])
        s_zh = rf"设 $X$ 在 $(0, 1)$ 上服从密度 $f_X(x) = 1$，令严格递减函数 $Y = -\frac{{1}}{{{lam}}}\ln X$。用公式法求 $f_Y(y)$ 与支撑集区间："
        s_en = rf"Let $X \sim \mathrm{{Uniform}}(0,1)$ and $Y = -\frac{{1}}{{{lam}}}\ln X$. Find $f_Y(y)$ and its support:"
        c_zh = rf"$f_Y(y) = {lam} e^{{-{lam}y}}$（当 $y > 0$ 时），其余为 $0$"
        c_en = rf"$f_Y(y) = {lam} e^{{-{lam}y}}$ for $y > 0$, and $0$ elsewhere"
        d_zh = [
            rf"$f_Y(y) = -{lam} e^{{-{lam}y}}$",
            rf"$f_Y(y) = e^{{-{lam}y}}$",
            rf"$f_Y(y) = {lam} e^{{-{lam}y}}$（当 $0 < y < 1$ 时）",
        ]
        d_en = [
            rf"$f_Y(y) = -{lam} e^{{-{lam}y}}$",
            rf"$f_Y(y) = e^{{-{lam}y}}$",
            rf"$f_Y(y) = {lam} e^{{-{lam}y}}$ on $0 < y < 1$",
        ]
        ex_zh = rf"反函数 $x = h(y) = e^{{-{lam}y}}$，导数绝对值 $\lvert h'(y)\rvert = {lam}e^{{-{lam}y}} > 0$，当 $x\in(0,1)$ 时 $y\in(0,+\infty)$。"
        ex_en = rf"$h(y) = e^{{-{lam}y}}$ has $|h'(y)| = {lam}e^{{-{lam}y}}$ and maps $(0,1)$ onto $y > 0$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_rv_func_jacobian_err", "up_rv_func_support_drop", "up_pmf_pdf_norm_const"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（反解与求导）：由 $y=g(x)$ 反解出 $x=h(y)$，务必取绝对值 $|h'(y)|$。",
            r"第2步（代入密度公式）：$f_Y(y) = f_X(h(y)) |h'(y)|$。",
            r"第3步（同步映射支集）：由 $x$ 的非零区间严格映射到 $y$ 的新支撑集。",
        ),
    )


def _up_u03_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = Fraction(rng.choice([1, 2, 3]), 10)
        b = Fraction(2, 10)
        c = Fraction(1, 10)
        # p11=a, p12=0.2, p21=0.1, p22=x -> x = 0.7 - a (0.6, 0.5, 0.4)
        x_val = 1 - a - b - c
        s_zh = rf"设二维离散型随机变量 $(X, Y)$ 联合分布律矩阵为 $P = \begin{{pmatrix}} {float(a):g} & 0.2 \\ 0.1 & p_{{22}} \end{{pmatrix}}$（行对应 $X=0,1$，列对应 $Y=0,1$）。利用边缘约束与归一化反求缺失未知项 $p_{{22}}$ 及边缘概率 $P(Y=1)$："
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
        s_zh = rf"已知二维离散联合分布律满足 $P(X=1) = 0.5$、$P(Y=1) = 0.6$，且已知左上角 $P(X=0, Y=0) = {p1}$，利用边缘约束求左上行右格 $P(X=0, Y=1)$ 与右下格 $P(X=1, Y=1)$："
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_discrete_marginal_row_col", "up_prob_out_of_bounds", "up_cond_vs_joint_swap"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
        s_zh = rf"设 $(X, Y)$ 在三角形支撑域 $D = \{{(x, y) \mid 0 < x < y < {a}\}}$ 上服从均匀分布（联合密度 $f(x,y) = \frac{{2}}{{{a*a}}}$），固定 $x \in (0, {a})$ 竖向切片定 $y$ 限求边缘密度 $f_X(x)$："
        s_en = rf"$(X, Y)$ is uniform on triangle $0 < x < y < {a}$ (PDF $\frac{{2}}{{{a*a}}}$). Fix $x \in (0, {a})$ and integrate over $y$ to find marginal $f_X(x)$:"
        c_zh = rf"$\int_x^{{{a}}} \frac{{2}}{{{a*a}}}\,dy = \frac{{2({a} - x)}}{{{a*a}}}$"
        c_en = rf"$\int_x^{{{a}}} \frac{{2}}{{{a*a}}}\,dy = \frac{{2({a} - x)}}{{{a*a}}}$"
        d_zh = [
            rf"$\int_0^x \frac{{2}}{{{a*a}}}\,dy = \frac{{2x}}{{{a*a}}}$",
            rf"$\int_0^{{{a}}} \frac{{2}}{{{a*a}}}\,dy = \frac{{2}}{{{a}}}$",
            rf"$\frac{{2({a} - x)}}{{{a}}}$",
        ]
        d_en = [
            rf"$\int_0^x \frac{{2}}{{{a*a}}}\,dy = \frac{{2x}}{{{a*a}}}$",
            rf"$\int_0^{{{a}}} \frac{{2}}{{{a*a}}}\,dy = \frac{{2}}{{{a}}}$",
            rf"$\frac{{2({a} - x)}}{{{a}}}$",
        ]
        ex_zh = rf"固定 $x \in (0, {a})$ 画竖直线穿过三角形区域 $x < y < {a}$，故 $y$ 从下边界 $y=x$ 积到上边界 $y={a}$。"
        ex_en = rf"Fixing $x \in (0, {a})$, the vertical slice runs from $y=x$ up to $y={a}$, giving $\frac{{2({a}-x)}}{{{a*a}}}$."
    else:
        b = rng.choice([1, 2, 4])
        # triangle 0 < x < y < b -> f_Y(y) = int_0^y 2/b^2 dx = 2y / b^2
        s_zh = rf"在同一个三角形支撑域 $0 < x < y < {b}$（联合密度为 $\frac{{2}}{{{b*b}}}$）上，改为固定 $y \in (0, {b})$ 水平切片定 $x$ 限求 $Y$ 的边缘密度 $f_Y(y)$："
        s_en = rf"On the triangle $0 < x < y < {b}$ (joint PDF $\frac{{2}}{{{b*b}}}$), fix $y \in (0, {b})$ to find marginal $f_Y(y)$:"
        c_zh = rf"$\int_0^y \frac{{2}}{{{b*b}}}\,dx = \frac{{2y}}{{{b*b}}}$"
        c_en = rf"$\int_0^y \frac{{2}}{{{b*b}}}\,dx = \frac{{2y}}{{{b*b}}}$"
        d_zh = [
            rf"$\int_y^{{{b}}} \frac{{2}}{{{b*b}}}\,dx = \frac{{2({b}-y)}}{{{b*b}}}$",
            rf"$\int_0^{{{b}}} \frac{{2}}{{{b*b}}}\,dx = \frac{{2}}{{{b}}}$",
            rf"$\frac{{y}}{{{b*b}}}$",
        ]
        d_en = [
            rf"$\int_y^{{{b}}} \frac{{2}}{{{b*b}}}\,dx = \frac{{2({b}-y)}}{{{b*b}}}$",
            rf"$\int_0^{{{b}}} \frac{{2}}{{{b*b}}}\,dx = \frac{{2}}{{{b}}}$",
            rf"$\frac{{y}}{{{b*b}}}$",
        ]
        ex_zh = rf"固定 $y \in (0, {b})$ 画水平线穿过区域 $0 < x < y$，故 $x$ 限为 $[0, y]$，积分得 $\frac{{2y}}{{{b*b}}}$。"
        ex_en = rf"Fixing $y \in (0, {b})$, the horizontal slice runs from $x=0$ to $x=y$, yielding $\frac{{2y}}{{{b*b}}}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_marginal_int_var_swap", "up_joint_pdf_region_lim", "up_cond_pdf_denom_miss"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（画支撑域图）：先画出 $0 < x < y < a$ 的三角形区域边界。",
            r"第2步（切片定上下限）：求 $f_X(x)$ 须固定 $x$ 竖向找 $y$ 的上下边界。",
            r"第3步（积分并检验）：积出 $f_X(x)$ 后验证 $\int_0^a f_X(x)\,dx = 1$。",
        ),
    )


def _up_u03_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([1, 2, 3])
        s_zh = rf"已知 $(X, Y)$ 在区域 $0 < x < y < {a}$ 上服从均匀分布（边缘密度 $f_X(x) = \frac{{2({a}-x)}}{{{a*a}}}$），先求边缘再除以 $f_X(x)$ 得条件密度 $f_{{Y\mid X}}(y\mid x)$ 及随 $x$ 变化的区间为："
        s_en = rf"$(X, Y)$ is uniform on $0 < x < y < {a}$ with $f_X(x) = \frac{{2({a}-x)}}{{{a*a}}}$. Find conditional PDF $f_{{Y\mid X}}(y\mid x)$ and its $y$-interval:"
        c_zh = rf"$f_{{Y\mid X}}(y\mid x) = \frac{{1}}{{{a} - x}}$（区间 $x < y < {a}$），即在 $(x, {a})$ 上均匀分布"
        c_en = rf"$f_{{Y\mid X}}(y\mid x) = \frac{{1}}{{{a} - x}}$ on $x < y < {a}$"
        d_zh = [
            rf"$f_{{Y\mid X}}(y\mid x) = \frac{{2}}{{{a*a}}}$",
            rf"$f_{{Y\mid X}}(y\mid x) = \frac{{1}}{{{a} - x}}$",
            r"$f_{Y\mid X}(y\mid x) = \frac{1}{x}$",
        ]
        d_en = [
            rf"$f_{{Y\mid X}}(y\mid x) = \frac{{2}}{{{a*a}}}$",
            rf"$f_{{Y\mid X}}(y\mid x) = \frac{{1}}{{{a} - x}}$ on $0 < y < {a}$",
            r"$f_{Y\mid X}(y\mid x) = \frac{1}{x}$",
        ]
        ex_zh = rf"$f_{{Y\mid X}}(y\mid x) = \frac{{f(x,y)}}{{f_X(x)}} = \frac{{2/{a*a}}}{{2({a}-x)/{a*a}}} = \frac{{1}}{{{a}-x}}$，且必须标出随 $x$ 依赖的区间 $x < y < {a}$。"
        ex_en = rf"Dividing $f(x,y)=\frac{{2}}{{{a*a}}}$ by $f_X(x)=\frac{{2({a}-x)}}{{{a*a}}}$ gives $\frac{{1}}{{{a}-x}}$ on $x < y < {a}$."
    else:
        b = rng.choice([2, 3, 5])
        s_zh = rf"设 $(X, Y)$ 在三角形 $0 < x < y < {b}$ 上均匀分布，对任意固定 $y \in (0, {b})$（已知 $f_Y(y) = \frac{{2y}}{{{b*b}}}$），求条件密度 $f_{{X\mid Y}}(x \mid y)$ 及 $x$ 随 $y$ 的区间："
        s_en = rf"For $(X, Y)$ uniform on $0 < x < y < {b}$ ($f_Y(y) = \frac{{2y}}{{{b*b}}}$), find $f_{{X\mid Y}}(x \mid y)$ and its $x$-range:"
        c_zh = r"$f_{X\mid Y}(x \mid y) = \frac{1}{y}$（当 $0 < x < y$ 时）"
        c_en = r"$f_{X\mid Y}(x \mid y) = \frac{1}{y}$ for $0 < x < y$"
        d_zh = [
            rf"$f_{{X\mid Y}}(x \mid y) = \frac{{2}}{{{b*b}}}$",
            rf"$f_{{X\mid Y}}(x \mid y) = \frac{{1}}{{y}}$（当 $0 < x < {b}$ 时）",
            rf"$f_{{X\mid Y}}(x \mid y) = \frac{{1}}{{{b}-y}}$（当 $0 < x < y$ 时）",
        ]
        d_en = [
            rf"$f_{{X\mid Y}}(x \mid y) = \frac{{2}}{{{b*b}}}$",
            rf"$f_{{X\mid Y}}(x \mid y) = \frac{{1}}{{y}}$ on $0 < x < {b}$",
            rf"$f_{{X\mid Y}}(x \mid y) = \frac{{1}}{{{b}-y}}$ on $0 < x < y$",
        ]
        ex_zh = rf"$f_{{X\mid Y}}(x\mid y) = \frac{{2/{b*b}}}{{2y/{b*b}}} = \frac{{1}}{{y}}$，在 $0 < x < y$ 上积分恰好等于 $1$。"
        ex_en = r"$f_{X\mid Y}(x\mid y) = f(x,y)/f_Y(y) = 1/y$ for $0 < x < y$, integrating to $1$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_cond_pdf_denom_miss", "up_joint_pdf_region_lim", "up_marginal_int_var_swap"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（先算边缘密度）：沿被条件变量切片积分得 $f_X(x) > 0$。",
            r"第2步（再除得条件密度）：$f_{Y\mid X}(y\mid x) = \frac{f(x,y)}{f_X(x)}$。",
            r"第3步（标明随 $x$ 区间）：非矩形支撑域中 $y$ 的有效范围依赖 $x$，须明确写出并检验积分为 $1$。",
        ),
    )


def _up_u04_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([1, 2, 3])
        s_zh = rf"设二维随机变量 $(X, Y)$ 在三角形区域 $D = \{{(x, y) \mid 0 < x < y < {a}\}}$ 上服从均匀分布（联合密度 $f(x,y) = \frac{{2}}{{{a*a}}}$）。无需复杂积分秒判 $X$ 与 $Y$ 是否相互独立及其充要条件，结论是："
        s_en = rf"$(X, Y)$ is uniform on triangle $0 < x < y < {a}$. Without full integration, determine independence of $X$ and $Y$:"
        c_zh = r"不独立；连续型随机变量独立要求 $f(x,y)=f_X(x)f_Y(y)$，因此非零支撑域必须为矩形"
        c_en = r"Dependent; independence requires $f(x,y)=f_X(x)f_Y(y)$ on a rectangular product support"
        d_zh = [
            r"相互独立，因为联合密度在区域 $D$ 上是常数",
            r"相互独立，因为 $f_X(x)$ 与 $f_Y(y)$ 都存在且连续",
            r"只有当 $F(x,y) = F_X(x)+F_Y(y)$ 时才相互独立",
        ]
        d_en = [
            r"Independent because the joint PDF is constant on $D$",
            r"Independent because both marginal PDFs are continuous",
            r"Independent iff $F(x,y) = F_X(x) + F_Y(y)$",
        ]
        ex_zh = r"独立充要条件 $F(x,y)=F_X(x)F_Y(y)$ 等价于 $f(x,y)=f_X(x)f_Y(y)$；若 $X,Y$ 独立，非零支撑域必是矩形 $I_X \times I_Y$。"
        ex_en = r"Factorization $f(x,y)=f_X(x)f_Y(y)$ forces the support to be a Cartesian rectangle; non-rectangular supports rule out independence."
    else:
        b = rng.choice([2, 3, 4])
        s_zh = rf"若二维随机变量 $(X, Y)$ 在单位圆盘 $x^2 + y^2 \le {b*b}$ 上服从均匀分布，应用支撑域矩形秒判法判断 $X$ 与 $Y$ 的独立性与相关性："
        s_en = rf"$(X, Y)$ is uniform on disk $x^2 + y^2 \le {b*b}$. Compare independence and correlation:"
        c_zh = r"$\mathrm{Cov}(X, Y) = 0$，但因圆形支撑域非矩形故**绝不**独立"
        c_en = r"Uncorrelated ($\mathrm{Cov}(X,Y)=0$), yet strictly dependent because the disk support is not a rectangle"
        d_zh = [
            r"既不相关也相互独立，因为关于坐标轴对称",
            r"相关且不独立",
            r"圆形支撑域满足 $f(x,y)=f_X(x)f_Y(y)$ 故相互独立",
        ]
        d_en = [
            r"Both uncorrelated and independent by symmetry",
            r"Correlated and dependent",
            r"Independent because $f(x,y)$ factors on a disk",
        ]
        ex_zh = r"对称性使 $\mathrm{Cov}(X,Y)=0$，但圆盘不是矩形 $I_X\times I_Y$（知道 $X=b$ 立即锁定 $Y=0$），故不独立。"
        ex_en = r"Symmetry gives zero covariance, yet knowing $X=b$ forces $Y=0$; non-rectangular disk support proves dependence."
    # clean ** in c_zh above
    c_zh = c_zh.replace("**", "")
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_indep_nonrect_support", "up_uncorr_vs_indep_trap", "up_joint_pdf_region_lim"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（看支撑域形状）：若非零支撑域不是平行坐标轴的矩形（如三角形/圆盘），秒判不独立。",
            r"第2步（矩形再验因子）：支撑域为矩形时还需核验 $f(x,y) = f_X(x)f_Y(y)$（或 $F(x,y)=F_X(x)F_Y(y)$）。",
            r"第3步（区分不相关）：$\mathrm{Cov}(X,Y)=0$ 不能推出独立（如圆盘均匀分布）。",
        ),
    )


def _up_u04_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        s_zh = rf"设 $X, Y$ 独立同分布且均服从 $[0, {a}]$ 上的均匀分布，用卷积公式 $f_Z(z) = \int f_X(x) f_Y(z - x)\,dx$ 求和 $Z = X + Y$ 密度时，当 ${a} < z < {2 * a}$ 分段下的 $x$ 积分上下限是："
        s_en = rf"If $X, Y \stackrel{{\text{{iid}}}}{{\sim}} \mathrm{{Uniform}}(0, {a})$, what are the convolution integral limits for $Z=X+Y$ when ${a} < z < {2 * a}$?"
        c_zh = rf"$\int_{{z - {a}}}^{{{a}}} \frac{{1}}{{{a*a}}}\,dx = \frac{{{2 * a} - z}}{{{a*a}}}$"
        c_en = rf"$\int_{{z - {a}}}^{{{a}}} \frac{{1}}{{{a*a}}}\,dx = \frac{{{2 * a} - z}}{{{a*a}}}$"
        d_zh = [
            rf"$\int_0^{{{a}}} \frac{{1}}{{{a*a}}}\,dx = \frac{{1}}{{{a}}}$",
            rf"$\int_0^z \frac{{1}}{{{a*a}}}\,dx = \frac{{z}}{{{a*a}}}$",
            rf"$\int_{{{a}}}^z \frac{{1}}{{{a*a}}}\,dx$",
        ]
        d_en = [
            rf"$\int_0^{{{a}}} \frac{{1}}{{{a*a}}}\,dx = \frac{{1}}{{{a}}}$",
            rf"$\int_0^z \frac{{1}}{{{a*a}}}\,dx = \frac{{z}}{{{a*a}}}$",
            rf"$\int_{{{a}}}^z \frac{{1}}{{{a*a}}}\,dx$",
        ]
        ex_zh = rf"由双支撑域交集 $0 < x < {a}$ 且 $0 < z - x < {a} \iff z - {a} < x < z$，当 ${a}<z<{2*a}$ 时交集为 $[z-{a}, {a}]$。"
        ex_en = rf"Intersecting $0<x<{a}$ with $z-{a}<x<z$ for ${a}<z<{2*a}$ yields limits $[z-{a}, {a}]$."
    else:
        b = rng.choice([2, 3, 5])
        s_zh = rf"若 $X \sim \mathrm{{Exp}}({b})$ 与 $Y \sim \mathrm{{Exp}}({b})$ 相互独立（仅 $x>0, y>0$ 时密度非零），按卷积支撑域交集 $x \in \mathrm{{supp}}(X)$ 且 $z - x \in \mathrm{{supp}}(Y)$ 确定 $Z=X+Y$（$z>0$）积分限及密度为："
        s_en = rf"For independent $X, Y \sim \mathrm{{Exp}}({b})$, find the convolution integral limits and PDF of $Z = X + Y$ for $z > 0$:"
        c_zh = rf"限为 $[0, z]$，$f_Z(z) = \int_0^z {b}e^{{-{b}x}} \cdot {b}e^{{-{b}(z-x)}}\,dx = {b*b} z e^{{-{b}z}}$"
        c_en = rf"Limits $[0, z]$, $f_Z(z) = \int_0^z {b}e^{{-{b}x}}\cdot {b}e^{{-{b}(z-x)}}\,dx = {b*b} z e^{{-{b}z}}$"
        d_zh = [
            rf"限为 $[0, \infty)$，$f_Z(z) = {b}e^{{-{b}z}}$",
            rf"限为 $[z, \infty)$，$f_Z(z) = {b}e^{{-{b}z}}$",
            rf"限为 $[0, z]$，$f_Z(z) = {b}z e^{{-{b}z}}$",
        ]
        d_en = [
            rf"Limits $[0, \infty)$, $f_Z(z) = {b}e^{{-{b}z}}$",
            rf"Limits $[z, \infty)$, $f_Z(z) = {b}e^{{-{b}z}}$",
            rf"Limits $[0, z]$, $f_Z(z) = {b}z e^{{-{b}z}}$",
        ]
        ex_zh = rf"$x > 0$ 与 $z - x > 0 \implies 0 < x < z$，积分被积函数恰为与 $x$ 无关的常数 ${b*b}e^{{-{b}z}}$，乘区间长 $z$ 得 ${b*b}ze^{{-{b}z}}$。"
        ex_en = rf"Conditions $x>0$ and $z-x>0$ intersect to $0<x<z$, yielding $\int_0^z {b*b}e^{{-{b}z}}\,dx = {b*b}ze^{{-{b}z}}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_conv_z_bounds_err", "up_rv_func_support_drop", "up_joint_pdf_region_lim"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（列交集不等式）：写出 $x \in \mathrm{supp}(X)$ 与 $z - x \in \mathrm{supp}(Y)$。",
            r"第2步（按 $z$ 分段）：求两区间交集 $[\max(\dots), \min(\dots)]$ 并分 $z$ 讨论非空段。",
            r"第3步（积分并验归一）：积分后验证 $\int_{-\infty}^{+\infty} f_Z(z)\,dz = 1$。",
        ),
    )


def _up_u04_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([3, 4, 5])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}}$ 独立同分布且均服从 $[0, 1]$ 上的均匀分布（$F(z)=z$ on $[0,1]$），令最大值 $M = \max(X_1, \dots, X_{{{n}}})$、最小值 $N = \min(X_1, \dots, X_{{{n}}})$，则 $z \in [0, 1]$ 上 $F_M(z)$ 与 $F_N(z)$ 分别为："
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
        s_zh = rf"设 $X_1, \dots, X_{{{n}}}$ 独立同分布且均服从参数 $\lambda = 2$ 的指数分布 $\mathrm{{Exp}}(2)$，则最小值 $N = \min(X_1, \dots, X_{{{n}}})$ 的分布及密度（$z>0$）为："
        s_en = rf"If $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} \mathrm{{Exp}}(2)$, find the distribution and PDF of $N = \min(X_1,\dots,X_{{{n}}})$ ($z>0$):"
        c_zh = rf"服从 $\mathrm{{Exp}}({2 * n})$，密度 $f_N(z) = {2 * n} e^{{-{2 * n}z}}$"
        c_en = rf"$\mathrm{{Exp}}({2 * n})$, PDF $f_N(z) = {2 * n} e^{{-{2 * n}z}}$"
        d_zh = [
            r"服从 $\mathrm{Exp}(2)$，密度 $f_N(z) = 2 e^{-2z}$",
            rf"服从 $\mathrm{{Exp}}({2 * n})$，分布函数 $F_N(z) = e^{{-{2 * n}z}}$",
            rf"服从 $\mathrm{{Exp}}(2/{n})$，密度 $f_N(z) = \frac{{2}}{{{n}}}e^{{-2z/{n}}}$",
        ]
        d_en = [
            r"$\mathrm{Exp}(2)$, PDF $f_N(z) = 2 e^{-2z}$",
            rf"$\mathrm{{Exp}}({2 * n})$, CDF $F_N(z) = e^{{-{2 * n}z}}$",
            rf"$\mathrm{{Exp}}(2/{n})$, PDF $f_N(z) = \frac{{2}}{{{n}}}e^{{-2z/{n}}}$",
        ]
        ex_zh = rf"$P(N > z) = \prod P(X_i > z) = (e^{{-2z}})^{n} = e^{{-{2*n}z}}$，故 $F_N(z)=1-e^{{-{2*n}z}}$，求导得 $f_N(z)={2*n}e^{{-{2*n}z}}$。"
        ex_en = rf"$P(\min X_i > z) = (e^{{-2z}})^{n} = e^{{-{2*n}z}}$, so $N \sim \mathrm{{Exp}}({2*n})$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_max_min_cdf_power", "up_rv_func_support_drop", "up_exp_memoryless_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（最大值直接乘）：$F_M(z) = P(\max X_i \le z) = [F(z)]^n$。",
            r"第2步（最小值取对立）：$F_N(z) = 1 - P(\min X_i > z) = 1 - [1 - F(z)]^n$。",
            r"第3步（求导得密度）：对 $F_M(z), F_N(z)$ 求导得到 $f_M(z), f_N(z)$。",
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
        ex_zh = rf"期望线性性 $E[aX+bY+c] = aE(X)+bE(Y)+c$ 对任意联合分布（无论独立与否）恒成立，得 ${a}({ex}) + ({b})({ey}) + {c} = {ans}$。"
        ex_en = rf"$E[{a}X+({b})Y+{c}] = {a}({ex})+({b})({ey})+{c} = {ans}$ holds without independence."
    else:
        ex, ey, cov = rng.choice([(2, 3, 4), (3, 4, -2), (5, 3, 4)])
        exy = ex * ey + cov
        s_zh = rf"已知 $E(X) = {ex},\; E(Y) = {ey}$，且协方差 $\mathrm{{Cov}}(X, Y) = {cov}$（非零，故不独立），则乘积期望 $E(XY)$ 等于："
        s_en = rf"Given $E(X)={ex}, E(Y)={ey}$, and $\mathrm{{Cov}}(X,Y)={cov}$, compute $E(XY)$:"
        c_zh = rf"${exy}$"
        c_en = rf"${exy}$"
        d_zh = [
            rf"${ex * ey}$",
            rf"${ex * ey - cov}$",
            rf"${ex + ey + cov}$",
        ]
        d_en = [
            rf"${ex * ey}$",
            rf"${ex * ey - cov}$",
            rf"${ex + ey + cov}$",
        ]
        ex_zh = rf"乘积期望仅在独立（或不相关）时才可拆为 $E(X)E(Y)$；一般情况必须加上协方差：$E(XY) = {ex}\cdot {ey} + ({cov}) = {exy}$。"
        ex_en = rf"In general, $E(XY) = E(X)E(Y) + \mathrm{{Cov}}(X,Y) = {ex}({ey}) + ({cov}) = {exy}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_expect_prod_nonindep", "up_lotus_nonlinear_swap", "up_var_sum_drop_cov"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（线性性无条件）：$E[aX+bY+c] = aE(X)+bE(Y)+c$ 永不需要独立。",
            r"第2步（乘积需验独立）：$E(XY) = E(X)E(Y) + \mathrm{Cov}(X,Y)$，非独立不可直接相乘。",
            r"第3步（非线性不可换）：一般 $E[g(X)] \neq g(E(X))$。",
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
        ex_zh = rf"$E(X)={fmt_frac(Fraction(a,2))}$，$E(X^2)=\int_0^{a} \frac{{x^2}}{{{a}}}\,dx={fmt_frac(ex2_f)}$，故 $\mathrm{{Var}}(X)={fmt_frac(ex2_f)}-{fmt_frac(Fraction(a*a,4))}={fmt_frac(var_f)}$。"
        ex_en = rf"$E(X)={fmt_frac(Fraction(a,2))}$ and $E(X^2)={fmt_frac(ex2_f)}$, so $\mathrm{{Var}}(X) = {fmt_frac(var_f)}$."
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
            rf"${ex * ex}$",
        ]
        d_en = [
            rf"${var + ex}$",
            rf"${ex * ex - var}$",
            rf"${ex * ex}$",
        ]
        ex_zh = rf"$E(X^2) = \mathrm{{Var}}(X) + [E(X)]^2 = {var} + {ex}^2 = {ex2}$。"
        ex_en = rf"$E(X^2) = \mathrm{{Var}}(X) + [E(X)]^2 = {var} + {ex*ex} = {ex2}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_expect_var_e_x2_err", "up_lotus_nonlinear_swap", "up_var_scale_no_square"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（算一阶矩）：先求期望 $E(X)$。",
            r"第2步（用 LOTUS 算 $E(X^2)$）：$\sum x_i^2 p_i$ 或 $\int x^2 f(x)\,dx$（绝非 $[E(X)]^2$）。",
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
        ex_zh = rf"$\mathrm{{Var}}(2X-3Y) = 4\mathrm{{Var}}(X) + 9\mathrm{{Var}}(Y) - 12\mathrm{{Cov}}(X,Y) = {4*vx} + {9*vy} - {12*cov} = {ans}$。"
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
            rf"${ans + 5}$",
        ]
        d_en = [
            rf"${vx + vy}$",
            rf"${vx + vy + 2 * cov}$",
            rf"${ans + 5}$",
        ]
        ex_zh = rf"常数平移 $+5$ 方差贡献为 $0$，而 $(-1)^2\mathrm{{Var}}(Y)=\mathrm{{Var}}(Y)$、交叉项带 $2(1)(-1)\mathrm{{Cov}}(X,Y)={-2*cov}$，得 ${ans}$。"
        ex_en = rf"Constant $+5$ has zero variance; $\mathrm{{Var}}(X-Y) = {vx}+{vy}-2({cov}) = {ans}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_var_sum_drop_cov", "up_var_scale_no_square", "up_expect_var_e_x2_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（系数全平方）：$\mathrm{Var}(aX+bY+c)$ 中各项方差系均为 $a^2, b^2$，常数 $c$ 消去。",
            r"第2步（展开交叉项）：加上 $2ab\,\mathrm{Cov}(X,Y)$（注意 $a,b$ 带各自正负号）。",
            r"第3步（检验独立）：仅当独立或不相关时交叉项才为零。",
        ),
    )


def _up_u06_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        c = rng.choice([2, 3, 5])
        s_zh = rf"应用切比雪夫大数定律证明随机变量序列 $\{{X_n\}}$（方差满足 $\mathrm{{Var}}(X_i) \le {c} < \infty$）的算术平均 $\bar{{X}}_n$ 依概率收敛于 $\frac{{1}}{{n}}\sum E(X_i)$ 时，必须满足的充分条件是："
        s_en = rf"When applying Chebyshev's Law of Large Numbers to $\bar{{X}}_n$ with $\mathrm{{Var}}(X_i) \le {c} < \infty$, what correlation/independence condition suffices?"
        c_zh = r"序列 $\{X_i\}$ 两两不相关（或相互独立），且存在共同常数 $C$ 使方差一致有界 $\mathrm{Var}(X_i) \le C$"
        c_en = r"Pairwise uncorrelated with uniformly bounded variances $\mathrm{Var}(X_i) \le C < \infty$"
        d_zh = [
            r"必须要求 $\{X_i\}$ 严格同分布且服从正态分布",
            r"不需方差有界，只要数学期望存在即可由切比雪夫不等式推出",
            r"直接推出依分布收敛于标准正态分布 $N(0,1)$",
        ]
        d_en = [
            r"Variables must be identically distributed normal random variables",
            r"Variances need not be bounded as long as expectations exist",
            r"Proves convergence in distribution to $N(0,1)$",
        ]
        ex_zh = rf"切比雪夫大数定律不要求同分布，只需「两两不相关 + 方差一致有界 $\le {c}$」使 $\mathrm{{Var}}(\bar{{X}}_n) \le \frac{{{c}}}{{n}} \to 0$，再用切比雪夫不等式即得依概率收敛。"
        ex_en = rf"Chebyshev's LLN requires pairwise uncorrelateness and $\mathrm{{Var}}(X_i)\le {c}$ so $\mathrm{{Var}}(\bar{{X}}_n)\le {c}/n \to 0$."
    else:
        sd = rng.choice([3, 5, 6])
        eps = 2 * sd
        s_zh = rf"设随机变量 $X$ 方差 $\mathrm{{Var}}(X) = {sd * sd}$，利用切比雪夫不等式给出的概率上界 $P(|X - E(X)| \ge {eps}) \le \text{{上界}}$ 为："
        s_en = rf"If $\mathrm{{Var}}(X) = {sd * sd}$, give Chebyshev's upper bound on $P(|X - E(X)| \ge {eps})$:"
        c_zh = rf"$1/4$"
        c_en = rf"$1/4$ ($\mathrm{{Var}}(X) / {eps}^2 = {sd*sd}/{eps*eps}$)"
        d_zh = [
            r"$3/4$",
            rf"$1/{eps}$",
            rf"$1/{sd}$",
        ]
        d_en = [
            r"$3/4$",
            rf"$1/{eps}$",
            rf"$1/{sd}$",
        ]
        ex_zh = rf"切比雪夫不等式：$P(|X-\mu| \ge \varepsilon) \le \frac{{\sigma^2}}{{\varepsilon^2}} = \frac{{{sd}^2}}{{(2\cdot {sd})^2}} = \frac{{1}}{{4}}$。"
        ex_en = rf"Chebyshev's inequality bounds the tail $P(|X-\mu|\ge {eps}) \le {sd}^2/{eps}^2 = 1/4$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_chebyshev_bound_dir", "up_lln_vs_clt_confuse", "up_conv_prob_vs_sure"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（核对两前提）：切比雪夫大数定律要求「两两不相关 + 方差一致有界」。",
            r"第2步（推导方差缩减）：$\mathrm{Var}(\bar{X}_n) = \frac{1}{n^2}\sum \mathrm{Var}(X_i) \le \frac{C}{n} \to 0$。",
            r"第3步（不等式封尾）：代入 $P(|\bar{X}_n - E(\bar{X}_n)|\ge \varepsilon) \le \frac{C}{n\varepsilon^2} \to 0$（区分依概率收敛与 CLT）。",
        ),
    )


def _up_u06_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        mu = rng.choice([20, 40, 60])
        sd = rng.choice([2, 3, 5])
        n = rng.choice([16, 25, 36])
        sq_n = int(math.isqrt(n))
        se = fmt_frac(Fraction(sd, sq_n))
        s_zh = rf"设总体均值 $\mu = {mu}$、标准差 $\sigma = {sd}$，抽取容量 $n = {n}$ 的独立同分布样本。区分样本和 $S_n = \sum_{{i=1}}^{{{n}}} X_i$ 与样本均值 $\bar{{X}}$，由中心极限定理，$S_n$ 与 $\bar{{X}}$ 近似正态分布的标准差分别是："
        s_en = rf"For $n={n}$ i.i.d. draws with mean $\mu={mu}$ and $\sigma={sd}$, compare the CLT standard deviations of sample sum $S_n$ and sample mean $\bar{{X}}$:"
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
        ex_zh = rf"方差加和 $\mathrm{{Var}}(S_n) = n\sigma^2 \implies \mathrm{{SD}}(S_n) = \sqrt{{n}}\sigma = {sd*sq_n}$；样本均值标准误 $\mathrm{{SD}}(\bar{{X}}) = \frac{{\sigma}}{{\sqrt{{n}}}} = {se}$。"
        ex_en = rf"$\mathrm{{Var}}(S_n)=n\sigma^2 \implies \mathrm{{SD}}(S_n)=\sqrt{{n}}\sigma={sd*sq_n}$, while $\mathrm{{SD}}(\bar{{X}})=\sigma/\sqrt{{n}}={se}$."
    else:
        n = rng.choice([25, 36, 49])
        sq_n = int(math.isqrt(n))
        s_zh = rf"某元件平均寿命 $\mu = 100$ 小时、标准差 $\sigma = 10$ 小时，随机抽检 $n = {n}$ 个求样本均值 $\bar{{X}}$ 超过 $100 + \frac{{20}}{{{sq_n}}}$ 的近似概率时，标准化统计量 $Z$ 的值等于："
        s_en = rf"For $n={n}$ items with $\mu=100, \sigma=10$, standardize sample mean threshold $\bar{{X}} = 100 + \frac{{20}}{{{sq_n}}}$:"
        c_zh = r"$Z = 2$"
        c_en = r"$Z = 2$ ($\frac{20/\sqrt{n}}{10/\sqrt{n}}$)"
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_clt_sqrt_n_scale_err", "up_normal_std_var_sd", "up_lln_vs_clt_confuse"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（定目标对象）：看清题目求样本和 $\sum X_i$ 还是样本均值 $\bar{X}$。",
            r"第2步（用对 $\sqrt{n}$）：$\sum X_i$ 标准差为 $\sqrt{n}\sigma$，$\bar{X}$ 标准误为 $\sigma/\sqrt{n}$。",
            r"第3步（查正态分布）：标准化为 $Z \approx N(0,1)$ 后用 $\Phi$ 计算概率。",
        ),
    )


def _up_u07_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([5, 10, 15])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}}$ 为来自未知总体 $N(\mu, \sigma^2)$ 的样本，以下哪个表达式属于合法的「统计量」（不含任何未知总体参数）？"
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
        ex_zh = r"统计量定义为「不含任何未知总体参数的样本函数」，只要表达式出现未知 $\mu$ 或 $\sigma^2$（枢轴量），它就不是统计量。"
        ex_en = r"A statistic is a function of the sample alone with zero unknown population parameters ($\mu$ or $\sigma$)."
    else:
        n = rng.choice([8, 12, 20])
        s_zh = rf"关于总体参数（如 $\mu, \sigma^2$）与容量 $n={n}$ 的样本统计量（如 $\bar{{X}}, S^2$）的根本属性区别，正确的是："
        s_en = rf"Contrast unknown population parameters ($\mu, \sigma^2$) with sample statistics ($\bar{{X}}, S^2$ for $n={n}$):"
        c_zh = r"总体参数是确定但未知的非随机常数；统计量是不含未知参数的随机变量，其分布称为抽样分布"
        c_en = r"Population parameters are fixed unknown constants; statistics are parameter-free random variables with sampling distributions"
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_param_vs_stat_confuse", "up_sample_var_n_vs_n1", "up_ci_prob_interp_fallacy"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（扫未知参数）：检查表达式中是否残留未知 $\mu, \sigma, \theta$。",
            r"第2步（区分枢轴量）：含未知参数的样本函数可作枢轴量构造区间，但不是统计量。",
            r"第3步（定随机归属）：统计量是随机变量，总体参数是未知定值。",
        ),
    )


def _up_u07_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 4, 6])
        # sample: [0, a, 2a] -> mean = a, sum (x_i - xbar)^2 = a^2 + 0 + a^2 = 2a^2 -> S^2 = 2a^2 / 2 = a^2
        s_zh = rf"已知样本观测值为 $0,\; {a},\; {2 * a}$（样本容量 $n = 3$），求无偏样本方差 $S^2 = \frac{{1}}{{n - 1}} \sum_{{i=1}}^n (x_i - \bar{{x}})^2$ 的精确值："
        s_en = rf"For sample observations $0, {a}, {2 * a}$ ($n=3$), compute the unbiased sample variance $S^2 = \frac{{1}}{{n-1}}\sum (x_i - \bar{{x}})^2$:"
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
        ex_zh = rf"样本均值 $\bar{{x}} = {a}$，离差平方和 $(0-{a})^2 + ({a}-{a})^2 + ({2*a}-{a})^2 = {2*a*a}$，除以 $n-1=2$ 得 $S^2 = {a*a}$。"
        ex_en = rf"Sample mean $\bar{{x}}={a}$, sum of squares is ${2*a*a}$, and dividing by $n-1=2$ gives $S^2 = {a*a}$."
    else:
        n = rng.choice([5, 10, 12])
        s_zh = rf"在样本容量 $n = {n}$ 下计算离差平方和 $\sum_{{i=1}}^{{{n}}} (X_i - \bar{{X}})^2$ 的简算恒等式及其满足 $E[S^2] = \sigma^2$ 的分母分别为："
        s_en = rf"For sample size $n = {n}$, give the shortcut identity for $\sum_{{i=1}}^{{{n}}}(X_i - \bar{{X}})^2$ and the unbiased denominator for $S^2$:"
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
        ex_zh = rf"$\sum(X_i-\bar{{X}})^2 = \sum X_i^2 - n\bar{{X}}^2$（不可漏乘系数 $n$）；用 $\bar{{X}}$ 代替 $\mu$ 消耗 $1$ 个自由度，故分母为 $n-1={n-1}$。"
        ex_en = rf"$\sum(X_i-\bar{{X}})^2 = \sum X_i^2 - n\bar{{X}}^2$, and $1$ degree of freedom is lost estimating $\mu$, so divide by $n-1={n-1}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_sample_var_n_vs_n1", "up_expect_var_e_x2_err", "up_chi2_t_f_dof_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（先算样本均值）：$\bar{x} = \frac{1}{n}\sum x_i$。",
            r"第2步（求离差平方和）：用定义或简算式 $\sum x_i^2 - n\bar{x}^2$。",
            r"第3步（除以自由度 $n-1$）：无偏样本方差 $S^2$ 必须除以 $n - 1$。",
        ),
    )


def _up_u07_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([10, 16, 25])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} N(\mu, \sigma^2)$，利用 Cochran 定理给出的 $\bar{{X}} \perp S^2$（独立性）拼装 Student-$t$ 枢轴量，其严格表达式与自由度为："
        s_en = rf"For $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} N(\mu, \sigma^2)$ with $\bar{{X}} \perp S^2$, assemble the Student-$t$ pivot and its degrees of freedom:"
        c_zh = rf"$\frac{{\bar{{X}} - \mu}}{{S / \sqrt{{{n}}}}} \sim t({n - 1})$"
        c_en = rf"$\frac{{\bar{{X}} - \mu}}{{S / \sqrt{{{n}}}}} \sim t({n - 1})$"
        d_zh = [
            rf"$\frac{{\bar{{X}} - \mu}}{{S / \sqrt{{{n}}}}} \sim t({n})$",
            rf"$\frac{{\bar{{X}} - \mu}}{{S / {n}}} \sim t({n - 1})$",
            rf"任何总体均有 $\bar{{X}}$ 与 $S^2$ 严格独立且服从 $t({n-1})$",
        ]
        d_en = [
            rf"$\frac{{\bar{{X}} - \mu}}{{S / \sqrt{{{n}}}}} \sim t({n})$",
            rf"$\frac{{\bar{{X}} - \mu}}{{S / {n}}} \sim t({n - 1})$",
            r"$\bar{X}$ and $S^2$ are independent for any non-normal distribution as well",
        ]
        ex_zh = rf"正态总体才有 $\bar{{X}} \perp S^2$，从而 $Z = \frac{{\bar{{X}}-\mu}}{{\sigma/\sqrt{{n}}}}$ 与 $Y = \frac{{({n}-1)S^2}}{{\sigma^2}} \sim \chi^2({n-1})$ 独立，$\frac{{Z}}{{\sqrt{{Y/({n-1})}}}} = \frac{{\bar{{X}}-\mu}}{{S/\sqrt{{{n}}}}} \sim t({n-1})$。"
        ex_en = rf"Normality implies $\bar{{X}} \perp S^2$, yielding $Z/\sqrt{{Y/({n-1})}} = \frac{{\bar{{X}}-\mu}}{{S/\sqrt{{{n}}}}} \sim t({n-1})$."
    else:
        n = rng.choice([9, 13, 19])
        s_zh = rf"已知 $X_1, \dots, X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} N(\mu, \sigma^2)$，利用 $\frac{{({n}-1)S^2}}{{\sigma^2}} \sim \chi^2({n-1})$ 推导无偏样本方差 $S^2$ 的方差 $\mathrm{{Var}}(S^2)$ 等于："
        s_en = rf"Given $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} N(\mu, \sigma^2)$ and $\frac{{({n}-1)S^2}}{{\sigma^2}} \sim \chi^2({n-1})$, find $\mathrm{{Var}}(S^2)$:"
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
        ex_zh = rf"因 $\mathrm{{Var}}(\chi^2(k)) = 2k$，故 $\mathrm{{Var}}\left(\frac{{{n-1}}}{{\sigma^2}} S^2\right) = 2({n-1}) \implies \mathrm{{Var}}(S^2) = \frac{{2({n-1})\sigma^4}}{{({n-1})^2}} = \frac{{2\sigma^4}}{{{n-1}}}$。"
        ex_en = rf"Using $\mathrm{{Var}}(\chi^2({n-1})) = 2({n-1})$ and scaling by $\frac{{\sigma^4}}{{({n-1})^2}}$ yields $\frac{{2\sigma^4}}{{{n-1}}}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_t_dist_indep_req", "up_chi2_t_f_dof_err", "up_ci_known_vs_unknown_s"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（验证正态前提）：仅正态总体保证 $\bar{X}$ 与 $S^2$ 独立。",
            r"第2步（分式消 $\sigma$）：分子 $Z\sim N(0,1)$ 与分母 $\sqrt{\chi^2(n-1)/(n-1)}$ 独立相除消去未知 $\sigma$。",
            r"第3步（锁定自由度）：$t$ 与 $\chi^2$ 自由度均为 $n - 1$，且 $\mathrm{Var}(S^2) = \frac{2\sigma^4}{n-1}$。",
        ),
    )


def _up_u08_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        s_zh = rf"设总体 $X \sim U(-\theta, \theta)$（对称均匀分布，$\theta > 0$ 未知），现抽得样本 $X_1, \dots, X_n$ 且发现一阶总体矩 $E(X) = 0$ 不含 $\theta$。此时求 $\theta$ 的矩估计量（设样本二阶原点矩 $A_2 = {a}$ 时给出数值或通式）："
        s_en = rf"For $X \sim \mathrm{{Uniform}}(-\theta, \theta)$ ($E(X)=0$ has no $\theta$), derive the method-of-moments estimator $\hat{{\theta}}$ (and evaluate when $A_2 = {a}$):"
        c_zh = rf"改用二阶原点矩 $E(X^2) = \frac{{\theta^2}}{{3}} = A_2 \implies \hat{{\theta}} = \sqrt{{3 A_2}}$"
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
        ex_zh = r"一阶矩不含待估参数时自动升用二阶原点矩 $E(X^2) = \mathrm{Var}(X) + [E(X)]^2 = \frac{(2\theta)^2}{12} = \frac{\theta^2}{3}$，令其等于样本二阶原点矩 $A_2 = \frac{1}{n}\sum X_i^2$。"
        ex_en = r"When $E(X)=0$ is independent of $\theta$, equate $E(X^2)=\theta^2/3$ to the second sample moment $A_2 = \frac{1}{n}\sum X_i^2$."
    else:
        n = rng.choice([4, 5, 8])
        s_zh = rf"设总体 $X \sim N(0, \sigma^2)$（已知均值 $\mu=0$，方差 $\sigma^2$ 未知），由样本容量 $n = {n}$ 构造 $\sigma^2$ 的矩估计量，正确的样本矩匹配式是："
        s_en = rf"For $X \sim N(0, \sigma^2)$ (known $\mu=0$, unknown $\sigma^2$) with $n={n}$, which moment equation gives the MoM estimator of $\sigma^2$?"
        c_zh = rf"用二阶原点矩 $E(X^2) = \sigma^2 = A_2 = \frac{{1}}{{{n}}}\sum_{{i=1}}^{{{n}}} X_i^2$"
        c_en = rf"Second origin moment $E(X^2) = \sigma^2 = A_2 = \frac{{1}}{{{n}}}\sum_{{i=1}}^{{{n}}} X_i^2$"
        d_zh = [
            rf"必须用无偏样本方差 $S^2 = \frac{{1}}{{{n - 1}}}\sum (X_i - \bar{{X}})^2$ 作为二阶原点矩",
            r"一阶矩 $\bar{X} = \sigma^2$",
            rf"$\hat{{\sigma}}^2 = \frac{{1}}{{{n}}}\sum (X_i - \bar{{X}})^2$",
        ]
        d_en = [
            rf"Use unbiased $S^2 = \frac{{1}}{{{n - 1}}}\sum (X_i - \bar{{X}})^2$ as the second origin moment",
            r"First moment $\bar{X} = \sigma^2$",
            rf"$\hat{{\sigma}}^2 = \frac{{1}}{{{n}}}\sum (X_i - \bar{{X}})^2$",
        ]
        ex_zh = r"总体一阶矩 $E(X)=0$ 不含 $\sigma^2$，自动升用二阶原点矩 $E(X^2)=\sigma^2$ 匹配样本二阶原点矩 $A_2=\frac{1}{n}\sum X_i^2$。"
        ex_en = r"Since $E(X)=0$ has no $\sigma^2$, equate $E(X^2)=\sigma^2$ to the sample second origin moment $A_2 = \frac{1}{n}\sum X_i^2$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_mom_sample_moment_err", "up_origin_vs_central_moment", "up_sample_var_n_vs_n1"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（查一阶矩）：若 $E(X)$ 含参数直接令 $E(X)=\bar{X}$；若为 $0$ 或常数则升阶。",
            r"第2步（升用二阶原点矩）：用 $E(X^2)=\mathrm{Var}(X)+[E(X)]^2$ 匹配样本二阶原点矩 $A_2=\frac{1}{n}\sum X_i^2$。",
            r"第3步（严防混中心矩）：矩估计默认匹配原点矩 $A_k$，不可随意替换成 $S^2$（分母 $n-1$）。",
        ),
    )


def _up_u08_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([4, 6, 8])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}}$ 为来自指数分布 $\mathrm{{Exp}}(\lambda)$（密度 $f(x;\lambda) = \lambda e^{{-\lambda x}}, x>0$）的样本，对数似然 $\ell(\lambda) = \ln L(\lambda)$ 求导解驻点并检二阶符号，得 $\lambda$ 的极大似然估计（MLE）为："
        s_en = rf"For $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} \mathrm{{Exp}}(\lambda)$ ($f=\lambda e^{{-\lambda x}}$), maximize log-likelihood $\ell(\lambda)$ to find $\hat{{\lambda}}_{{\text{{MLE}}}}$:"
        c_zh = rf"$\ell(\lambda) = {n}\ln\lambda - \lambda \sum x_i$，$\ell''(\lambda) = -\frac{{{n}}}{{\lambda^2}} < 0$，得 $\hat{{\lambda}}_{{\text{{MLE}}}} = \frac{{1}}{{\bar{{X}}}}$"
        c_en = rf"$\ell(\lambda) = {n}\ln\lambda - \lambda \sum x_i$, $\ell''(\lambda) = -{n}/\lambda^2 < 0 \implies \hat{{\lambda}}_{{\text{{MLE}}}} = 1/\bar{{X}}$"
        d_zh = [
            rf"$\ell(\lambda) = \ln\lambda - \lambda\sum x_i$",
            r"$\hat{\lambda}_{\text{MLE}} = \bar{X}$",
            r"只需令 $\ell'(\lambda) = 0$ 解出驻点即可，无需检验 $\ell''(\lambda) < 0$ 极大性",
        ]
        d_en = [
            r"$\ell(\lambda) = \ln\lambda - \lambda\sum x_i$",
            r"$\hat{\lambda}_{\text{MLE}} = \bar{X}$",
            r"No need to check $\ell''(\lambda) < 0$ at stationary points",
        ]
        ex_zh = rf"$\ln\prod_{{i=1}}^{n} \lambda e^{{-\lambda x_i}} = {n}\ln\lambda - \lambda\sum x_i$，导数为 $\frac{{{n}}}{{\lambda}} - \sum x_i = 0 \implies \hat{{\lambda}} = \frac{{1}}{{\bar{{X}}}}$，且二阶导 $<0$ 确为极大值。"
        ex_en = rf"Taking $\ln$ of the product turns $\lambda^{n}$ into ${n}\ln\lambda$; setting $\ell'(\lambda)=0$ with $\ell''<0$ gives $\hat{{\lambda}}=1/\bar{{X}}$."
    else:
        n = rng.choice([5, 10, 12])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}}$ 为来自泊松分布 $P(\lambda)$（$P(X=k)=\frac{{\lambda^k e^{{-\lambda}}}}{{k!}}$）的样本，对数似然函数 $\ell(\lambda)$ 求导并检验二阶导符号可得 $\hat{{\lambda}}_{{\text{{MLE}}}}$ 为："
        s_en = rf"For $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} \mathrm{{Poisson}}(\lambda)$, differentiate log-likelihood $\ell(\lambda)$ and verify concavity to find $\hat{{\lambda}}_{{\text{{MLE}}}}$:"
        c_zh = rf"$\ell'(\lambda) = \frac{{\sum x_i}}{{\lambda}} - {n} = 0$，且 $\ell''(\lambda) = -\frac{{\sum x_i}}{{\lambda^2}} < 0$，故 $\hat{{\lambda}}_{{\text{{MLE}}}} = \bar{{X}}$"
        c_en = rf"$\ell'(\lambda) = \frac{{\sum x_i}}{{\lambda}} - {n} = 0$ with $\ell''(\lambda) < 0$, yielding $\hat{{\lambda}}_{{\text{{MLE}}}} = \bar{{X}}$"
        d_zh = [
            rf"$\ell'(\lambda) = \frac{{\sum x_i}}{{\lambda}} - 1 = 0$",
            r"$\hat{\lambda}_{\text{MLE}} = 1/\bar{X}$",
            r"$\hat{\lambda}_{\text{MLE}} = S^2$",
        ]
        d_en = [
            r"$\ell'(\lambda) = \frac{\sum x_i}{\lambda} - 1 = 0$",
            r"$\hat{\lambda}_{\text{MLE}} = 1/\bar{X}$",
            r"$\hat{\lambda}_{\text{MLE}} = S^2$",
        ]
        ex_zh = rf"似然乘积中 $e^{{-\lambda}}$ 连乘 ${n}$ 次化为 $-{n}\lambda$，故 $\ell'(\lambda) = \frac{{\sum x_i}}{{\lambda}} - {n} = 0 \implies \hat{{\lambda}}=\bar{{X}}$。"
        ex_en = rf"Product of $n$ terms gives $-{n}\lambda + (\sum x_i)\ln\lambda + \text{{const}}$, yielding $\hat{{\lambda}} = \bar{{X}}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_mle_log_prod_to_sum", "up_mle_second_deriv_skip", "up_mle_log_deriv_miss"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（连乘转对数和）：写出 $L(\theta)=\prod f(x_i;\theta)$ 后取对数 $\ell(\theta)=\sum \ln f(x_i;\theta)$。",
            r"第2步（求导解驻点）：解 $\ell'(\theta)=0$（常数因子如 $e^{-n\theta}$ 切莫漏掉 $n$）。",
            r"第3步（验二阶符号）：确认 $\ell''(\hat{\theta}) < 0$ 保证取得严格极大值。",
        ),
    )


def _up_u08_t06_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 5])
        s_zh = rf"考察随机变量分布族 $X \sim U(0, \theta)$（密度 $f(x;\theta)=\frac{{1}}{{\theta}}\mathbf{{1}}_{{0 < x < \theta}}$）或平移指数分布 $f(x;\theta)=e^{{-(x-\theta)}}\mathbf{{1}}_{{x \ge \theta}}$（如平移边界 $\theta={a}$ 附近）。若直接对 $\ell(\theta)$ 求导令 $\ell'(\theta) = 0$，会发生什么根本错误？"
        s_en = rf"For distributions whose support depends on parameter $\theta$ (like $\mathrm{{Uniform}}(0,\theta)$ or shifted exponential $x \ge \theta \approx {a}$), what goes wrong if you naively solve $\ell'(\theta) = 0$?"
        c_zh = r"参数出现在支集边界属于非正则似然函数，$\ell(\theta)$ 在可行边界处单调取极值，盲目令 $\ell'(\theta) = 0$ 会无解或错判极小值"
        c_en = r"Support depends on $\theta$: $\ell(\theta)$ is monotonic on its feasible domain and peaks at the boundary"
        d_zh = [
            r"令 $\ell'(\theta) = 0$ 总能得出极大似然估计 $\hat{\theta} = \bar{X}$",
            r"均匀分布指示函数 $\mathbf{1}_{0<x<\theta}$ 可以忽略，直接求导得 $\hat{\theta} \to +\infty$",
            r"非正则似然函数不存在极大似然估计",
        ]
        d_en = [
            r"Solving $\ell'(\theta)=0$ yields $\hat{\theta} = \bar{X}$",
            r"Indicator $\mathbf{1}_{0<x<\theta}$ can be ignored when differentiating",
            r"Non-regular likelihoods have no MLE",
        ]
        ex_zh = r"当支撑域边界依赖 $\theta$ 时，似然函数不光滑且含指示约束 $\theta \ge \max x_i$（或 $\theta \le \min x_i$），必须沿可行区间看单调性取端点。"
        ex_en = r"Parameter-dependent support introduces indicator bounds ($\theta \ge \max x_i$ or $\theta \le \min x_i$), so optimization takes place at the boundary."
    else:
        n = rng.choice([4, 6, 8])
        s_zh = rf"识别以下四组样本量 $n = {n}$ 的参数估计模型中，哪一个属于「参数出现在支集边界」的非正则似然函数（严禁直接令 $\ell'(\theta)=0$）？"
        s_en = rf"Among these $n={n}$ models, which one has a non-regular likelihood where $\theta$ appears in the support boundary (do NOT set $\ell'(\theta)=0$)?"
        c_zh = r"$f(x; \theta) = e^{-(x - \theta)}$（当 $x \ge \theta$ 时），其余为 $0$"
        c_en = r"$f(x; \theta) = e^{-(x - \theta)}$ for $x \ge \theta$, and $0$ otherwise"
        d_zh = [
            r"正态分布 $N(\theta, 1)$",
            r"指数分布 $f(x; \theta) = \theta e^{-\theta x}$",
            r"泊松分布 $P(\theta)$",
        ]
        d_en = [
            r"Normal $N(\theta, 1)$",
            r"Exponential $\mathrm{Exp}(\theta)$",
            r"Poisson$(\theta)$",
        ]
        ex_zh = r"前三者支撑域与 $\theta$ 无关，可正常微分；唯有平移指数分布支撑域 $[ \theta, +\infty )$ 直接由 $\theta$ 定界，属非正则似然。"
        ex_en = r"Only the shifted exponential $x \ge \theta$ has support boundaries depending on $\theta$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_mle_log_deriv_miss", "up_mle_second_deriv_skip", "up_rv_func_support_drop"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（先查支集边界）：观察定义域不等式中是否出现未知参数 $\theta$。",
            r"第2步（转成样本极值约束）：$\forall i,\; x_i \le \theta \iff \theta \ge \max x_i$。",
            r"第3步（判单调取端点）：在可行区间内分析 $L(\theta)$ 单调性，在边界取得最大值。",
        ),
    )


def _up_u08_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([5, 8, 10])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} U(\theta_1, \theta_2)$（双参数未知均匀分布，$\theta_1 < \theta_2$），写出指示域约束转化及区间端点 $(\hat{{\theta}}_1, \hat{{\theta}}_2)_{{\text{{MLE}}}}$ 为："
        s_en = rf"For $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} \mathrm{{Uniform}}(\theta_1, \theta_2)$, convert the indicator bounds to find $(\hat{{\theta}}_1, \hat{{\theta}}_2)_{{\text{{MLE}}}}$:"
        c_zh = rf"$\theta_1 \le \min X_i$ 且 $\theta_2 \ge \max X_i$，最大化 $(\theta_2-\theta_1)^{{-{n}}}$ 得 $\hat{{\theta}}_1 = \min X_i,\; \hat{{\theta}}_2 = \max X_i$"
        c_en = rf"$\theta_1 \le \min X_i$ and $\theta_2 \ge \max X_i$; maximizing $(\theta_2-\theta_1)^{{-{n}}}$ gives $(\min X_i, \max X_i)$"
        d_zh = [
            r"$\hat{\theta}_1 = \bar{X} - \sqrt{3}S,\; \hat{\theta}_2 = \bar{X} + \sqrt{3}S$",
            r"$\hat{\theta}_1 = \max X_i,\; \hat{\theta}_2 = \min X_i$",
            r"$\hat{\theta}_1 = 0,\; \hat{\theta}_2 = 2\bar{X}$",
        ]
        d_en = [
            r"$\hat{\theta}_1 = \bar{X} - \sqrt{3}S,\; \hat{\theta}_2 = \bar{X} + \sqrt{3}S$",
            r"$\hat{\theta}_1 = \max X_i,\; \hat{\theta}_2 = \min X_i$",
            r"$\hat{\theta}_1 = 0,\; \hat{\theta}_2 = 2\bar{X}$",
        ]
        ex_zh = rf"似然函数 $L(\theta_1,\theta_2) = (\theta_2-\theta_1)^{{-{n}}}$ 当所有样本落入 $[\theta_1,\theta_2]$ 时非零，要使区间长 $\theta_2-\theta_1$ 尽量小，上下界紧贴样本极值。"
        ex_en = rf"$L(\theta_1,\theta_2)=(\theta_2-\theta_1)^{{-{n}}}$ on $\theta_1\le \min X_i \le \max X_i \le \theta_2$ is maximized by shrinking interval length to $[\min X_i, \max X_i]$."
    else:
        n = rng.choice([4, 6, 9])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} U(0, \theta)$（$\theta > 0$ 未知），写出似然指示域约束与单调极值 MLE $\hat{{\theta}}_{{\text{{MLE}}}}$ 为："
        s_en = rf"For $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} \mathrm{{Uniform}}(0, \theta)$, derive $\hat{{\theta}}_{{\text{{MLE}}}}$ from the indicator constraint:"
        c_zh = rf"$L(\theta) = \theta^{{-{n}}}\mathbf{{1}}_{{\theta \ge \max X_i}}$ 在 $[\max X_i, +\infty)$ 单调递减，故 $\hat{{\theta}}_{{\text{{MLE}}}} = \max(X_1, \dots, X_{{{n}}})$"
        c_en = rf"$L(\theta) = \theta^{{-{n}}}\mathbf{{1}}_{{\theta \ge \max X_i}}$ decreases on $[\max X_i, \infty)$, so $\hat{{\theta}}_{{\text{{MLE}}}} = \max(X_1, \dots, X_{{{n}}})$"
        d_zh = [
            r"$\hat{\theta}_{\text{MLE}} = 2\bar{X}$",
            r"$\hat{\theta}_{\text{MLE}} = \min(X_1, \dots, X_n)$",
            r"$\hat{\theta}_{\text{MLE}} = \bar{X}$",
        ]
        d_en = [
            r"$\hat{\theta}_{\text{MLE}} = 2\bar{X}$",
            r"$\hat{\theta}_{\text{MLE}} = \min(X_1, \dots, X_n)$",
            r"$\hat{\theta}_{\text{MLE}} = \bar{X}$",
        ]
        ex_zh = rf"指示约束要求 $\theta$ 大于等于所有观测值即 $\theta \ge \max X_i$；又 $\theta^{{-{n}}}$ 严格递减，故在左端点 $\max X_i$ 取得最大值。"
        ex_en = rf"Feasible set is $\theta \ge \max X_i$, and $\theta^{{-{n}}}$ decreases strictly, attaining its maximum at $\max X_i$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_mle_log_deriv_miss", "up_mom_vs_mle_confuse", "up_rv_func_support_drop"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（合写指示域）：把 $\prod \mathbf{1}_{\theta_1 \le x_i \le \theta_2}$ 合并为 $\theta_1 \le \min x_i$ 且 $\theta_2 \ge \max x_i$。",
            r"第2步（判单调极值）：密度分母 $(\theta_2-\theta_1)^n$ 越小，似然值越大。",
            r"第3步（区分矩估计）：$U(0,\theta)$ 中 $2\bar{X}$ 是矩估计，MLE 必为 $\max X_i$。",
        ),
    )


def _up_u08_t08_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([4, 5, 7])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} U(0, \theta)$，已知最大值统计量 $X_{{({n})}} = \max X_i$ 的期望为 $E[X_{{({n})}}] = \frac{{{n}}}{{{n + 1}}}\theta$。给有偏估计 $X_{{({n})}}$ 乘常数纠偏后的无偏估计量是："
        s_en = rf"For $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} \mathrm{{Uniform}}(0,\theta)$, given $E[\max X_i] = \frac{{{n}}}{{{n+1}}}\theta$, rescale $\max X_i$ to be unbiased:"
        c_zh = rf"$\hat{{\theta}}_u = \frac{{{n + 1}}}{{{n}}} X_{{({n})}}$"
        c_en = rf"$\hat{{\theta}}_u = \frac{{{n + 1}}}{{{n}}} \max X_i$ ($E[\hat{{\theta}}_u] = \theta$)"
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
        ex_zh = rf"由于 $X_{{({n})}}$ 总是低估右端点 $\theta$（期望偏小 $\frac{{{n}}}{{{n+1}}}$），乘上倒数因子 $\frac{{{n+1}}}{{{n}}}$ 即实现无偏纠偏。"
        ex_en = rf"Multiplying $\max X_i$ by $\frac{{{n+1}}}{{{n}}}$ cancels the $\frac{{{n}}}{{{n+1}}}$ bias, yielding $E[\hat{{\theta}}_u] = \theta$."
    else:
        n = rng.choice([6, 8, 12])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} N(\mu, \sigma^2)$，极大型似然估计给出 $\hat{{\sigma}}^2_{{\text{{MLE}}}} = \frac{{1}}{{{n}}}\sum_{{i=1}}^{{{n}}} (X_i - \bar{{X}})^2$，检验其无偏性并乘常数纠偏得到无偏估计为："
        s_en = rf"For $X_1,\dots,X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} N(\mu,\sigma^2)$, rescale the biased MLE $\hat{{\sigma}}^2_{{\text{{MLE}}}} = \frac{{1}}{{{n}}}\sum(X_i-\bar{{X}})^2$ to make it unbiased:"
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
        ex_zh = rf"因 $E[\sum(X_i-\bar{{X}})^2] = ({n}-1)\sigma^2$，故除 ${n}$ 有偏，乘上 $\frac{{{n}}}{{{n-1}}}$ 转化为无偏样本方差 $S^2$。"
        ex_en = rf"Since $E[\sum(X_i-\bar{{X}})^2]=({n}-1)\sigma^2$, multiplying $\hat{{\sigma}}^2_{{\text{{MLE}}}}$ by $\frac{{{n}}}{{{n-1}}}$ produces unbiased $S^2$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_sample_var_n_vs_n1", "up_mle_var_biased_n", "up_consistency_vs_unbiased"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（算期望检无偏）：计算 $E(\hat{\theta})$ 是否恒等于真值 $\theta$。",
            r"第2步（定比例偏差）：若 $E(\hat{\theta}) = c\,\theta$（$c\neq 1$），则属于有偏估计。",
            r"第3步（乘倒数纠偏）：构造 $\tilde{\theta} = \frac{1}{c}\hat{\theta}$ 使 $E(\tilde{\theta})=\theta$。",
        ),
    )


def _up_u08_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([20, 50, 100])
        s_zh = rf"设 $X_1, \dots, X_{{{n}}} \stackrel{{\text{{iid}}}}{{\sim}} N(\mu, \sigma^2)$，比较单样本观测值 $\hat{{\mu}}_1 = X_1$ 与样本方差极大似然估计 $\hat{{\sigma}}^2_{{\text{{MLE}}}} = \frac{{1}}{{{n}}}\sum(X_i - \bar{{X}})^2$ 的无偏性与相合性（$n \to \infty$）："
        s_en = rf"Compare $\hat{{\mu}}_1 = X_1$ and $\hat{{\sigma}}^2_{{\text{{MLE}}}} = \frac{{1}}{{{n}}}\sum(X_i-\bar{{X}})^2$ ($n={n} \to \infty$) for unbiasedness and consistency:"
        c_zh = r"$X_1$ 无偏但不相合；$\hat{\sigma}^2_{\text{MLE}}$ 有偏但相合"
        c_en = r"$X_1$ is unbiased yet inconsistent ($\mathrm{Var}(X_1)=\sigma^2 \not\to 0$); $\hat{\sigma}^2_{\text{MLE}}$ is biased yet consistent"
        d_zh = [
            r"凡是无偏估计量就必然具有相合性",
            r"有偏估计量绝不可能是相合估计量",
            r"$\bar{X}$ 与 $X_1$ 均既无偏又相合",
        ]
        d_en = [
            r"Every unbiased estimator is automatically consistent",
            r"A biased estimator can never be consistent",
            r"Both $\bar{X}$ and $X_1$ are unbiased and consistent",
        ]
        ex_zh = r"无偏性考察有限样本期望，相合性考察 $n\to\infty$ 极限依概率收敛：$X_1$ 不随 $n$ 收集更多信息故方差不缩，不相合；$\hat{\sigma}^2_{\text{MLE}} = \frac{n-1}{n}S^2 \xrightarrow{P} \sigma^2$ 渐近无偏且相合。"
        ex_en = r"$X_1$ keeps variance $\sigma^2$ as $n\to\infty$ (inconsistent), whereas $\hat{\sigma}^2_{\text{MLE}}=\frac{n-1}{n}S^2 \xrightarrow{P}\sigma^2$ (consistent)."
    else:
        k = rng.choice([2, 3, 4])
        s_zh = rf"设 $\hat{{\theta}}_n$ 为参数 $\theta$ 的一个估计序列，当 $n \to \infty$ 时满足 $E(\hat{{\theta}}_n) = \theta + \frac{{{k}}}{{n}}$ 且 $\mathrm{{Var}}(\hat{{\theta}}_n) = \frac{{{k}}}{{n}}$，判定 $\hat{{\theta}}_n$ 的相合性："
        s_en = rf"If estimator $\hat{{\theta}}_n$ satisfies $E(\hat{{\theta}}_n) = \theta + \frac{{{k}}}{{n}}$ and $\mathrm{{Var}}(\hat{{\theta}}_n) = \frac{{{k}}}{{n}}$, determine consistency:"
        c_zh = r"有偏，但它是**相合**估计量"
        c_en = r"Biased for finite $n$, yet consistent"
        d_zh = [
            r"既无偏又相合",
            r"因为有限样本有偏，所以一定不相合",
            r"仅当方差严格等于 $0$ 时才相合",
        ]
        d_en = [
            r"Both unbiased and consistent",
            r"Biased estimators cannot be consistent",
            r"Consistent only when variance is zero for finite $n$",
        ]
        ex_zh = rf"由均方误差 $\mathrm{{MSE}} = (\text{{偏差}})^2 + \mathrm{{Var}} = \frac{{{k}^2}}{{n^2}} + \frac{{{k}}}{{n}} \to 0$，利用切比雪夫不等式即证 $\hat{{\theta}}_n \xrightarrow{{P}} \theta$（相合）。"
        ex_en = rf"$\mathrm{{MSE}} = ({k}/n)^2 + {k}/n \to 0$ implies convergence in probability ($\hat{{\theta}}_n \xrightarrow{{P}} \theta$)."
        c_zh = c_zh.replace("**", "").replace(r"\frac{k}{n}", rf"\frac{{{k}}}{{n}}")
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_consistency_vs_unbiased", "up_mle_var_biased_n", "up_chebyshev_bound_dir"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（辨析两概念）：无偏性是有限 $n$ 下 $E(\hat{\theta})=\theta$；相合性是 $n\to\infty$ 时 $\hat{\theta}_n \xrightarrow{P} \theta$。",
            r"第2步（用 MSE 判相合）：若 $E(\hat{\theta}_n)\to\theta$ 且 $\mathrm{Var}(\hat{\theta}_n)\to 0$，则必相合。",
            r"第3步（记清经典反例）：$X_1$ 无偏不相合；$\hat{\sigma}^2_{\text{MLE}}$ 有偏但相合。",
        ),
    )


def _up_u09_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        conf = rng.choice([90, 95, 99])
        s_zh = rf"某批样本算得总体均值 $\mu$ 的一个具体实现 ${conf}\%$ 置信区间为 $[12.4,\; 15.8]$。关于该置信区间的严格频率学派诠释，下列叙述完全正确的是："
        s_en = rf"A concrete ${conf}\%$ confidence interval for population mean $\mu$ is $[12.4, 15.8]$. Which frequentist interpretation is correct?"
        c_zh = rf"随机区间方法在大量重复抽样中有 ${conf}\%$ 的比例会覆盖真值 $\mu$；具体区间 $[12.4, 15.8]$ 要么包含 $\mu$，要么不包含"
        c_en = rf"In repeated sampling, ${conf}\%$ of random intervals cover fixed $\mu$; this specific $[12.4, 15.8]$ either contains $\mu$ or not"
        d_zh = [
            rf"未知参数 $\mu$ 落入具体区间 $[12.4, 15.8]$ 的概率恰好等于 ${conf}\%$",
            r"未来抽取的单个新样本观测值有 $95\%$ 的概率落入 $[12.4, 15.8]$",
            r"均值 $\mu$ 是一个随机变量，以 $95\%$ 概率在 $[12.4, 15.8]$ 之间波动",
        ]
        d_en = [
            rf"The probability that $\mu$ lies inside $[12.4, 15.8]$ is ${conf}\%$",
            rf"${conf}\%$ of future individual observations fall in $[12.4, 15.8]$",
            rf"The parameter $\mu$ varies randomly within $[12.4, 15.8]$ with probability ${conf}\%$",
        ]
        ex_zh = rf"定值参数 $\mu$ 非随机，随机性在抽样产生的置信区间端点 $[\hat{{\theta}}_L, \hat{{\theta}}_U]$；一旦代入具体数据变成定数区间，就不再谈覆盖概率而是谈「置信度 ${conf}\%$」。"
        ex_en = rf"$\mu$ is a fixed constant, not a random variable; coverage probability ${conf}\%$ applies to the random interval procedure before observing data."
    else:
        n_rep = rng.choice([100, 200, 1000])
        s_zh = rf"若用相同程序独立重复抽样 ${n_rep}$ 次，每次构造真值 $\theta$ 的 $95\%$ 置信区间，则关于这些区间与参数 $\theta$ 的频率诠释正确的是："
        s_en = rf"If we draw ${n_rep}$ independent samples and construct a $95\%$ confidence interval for $\theta$ each time, what does $95\%$ refer to?"
        c_zh = rf"期望大约有 ${round(0.95 * n_rep):g}$ 个随机区间会覆盖固定真值 $\theta$"
        c_en = rf"Roughly ${round(0.95 * n_rep):g}$ of those ${n_rep}$ random intervals are expected to cover the fixed parameter $\theta$"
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_ci_prob_interp_fallacy", "up_param_vs_stat_confuse", "up_ht_ci_duality_mismatch"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（定随机角色）：参数 $\theta$ 是固定常数，区间端点 $[L(X), U(X)]$ 才是随机变量。",
            r"第2步（区分前与后）：抽样前 $P(L \le \theta \le U) = 1-\alpha$；代入数据后只说置信水平。",
            r"第3步（排除数据占比误区）：置信区间针对参数 $\theta$，不是样本个体分布范围。",
        ),
    )


def _up_u09_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n, x_bar, s = rng.choice([(16, 50, 4), (25, 60, 5), (9, 40, 3)])
        sq_n = int(math.isqrt(n))
        se = fmt_frac(Fraction(s, sq_n))
        s_zh = rf"总体 $X \sim N(\mu, \sigma^2)$（方差 $\sigma^2$ 未知），测得容量 $n = {n}$ 样本的均值 $\bar{{x}} = {x_bar}$、样本标准差 $s = {s}$，构造 $\mu$ 的 $95\%$ 置信区间（用 $t_{{\alpha/2}}(df)$ 表示分位数）为："
        s_en = rf"From $n={n}$ normal draws (unknown $\sigma^2$) with $\bar{{x}}={x_bar}$ and sample SD $s={s}$, construct the $95\%$ CI for $\mu$:"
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
        ex_zh = rf"未知 $\sigma^2$ 时用 $s={s}$ 代替 $\sigma$，枢轴量服从自由度 $n-1={n-1}$ 的 $t$ 分布，半宽为 $t_{{0.025}}({n-1})\frac{{{s}}}{{\sqrt{{{n}}}}} = t_{{0.025}}({n-1})\cdot {se}$。"
        ex_en = rf"With unknown $\sigma$, use $t_{{0.025}}({n-1})$ and standard error $s/\sqrt{{{n}}} = {se}$."
    else:
        a = rng.choice([2, 4, 6])
        # sample: [10-a, 10, 10, 10+a] -> n=4, xbar=10, sumsq=2a^2, s^2=2a^2/3
        s_zh = rf"已知正态总体（$\sigma^2$ 未知）的小样本数据为 ${10 - a},\; 10,\; 10,\; {10 + a}$（$n=4$），为构造 $\mu$ 的 $95\%$ $t$ 置信区间，算得 $\bar{{x}}$、样本标准差 $s$ 与 $t$ 分布自由度分别为："
        s_en = rf"For small normal sample ${10 - a}, 10, 10, {10 + a}$ ($n=4$, unknown $\sigma^2$), compute $\bar{{x}}$, $s$, and $t$-CI df:"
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
        ex_zh = rf"样本均值 $\bar{{x}}=10$，离差平方和 $a^2+0+0+a^2={2*a*a}$，除以 $n-1=3$ 再开方得 $s = {s_str}$，对应 $t(3)$ 分布。"
        ex_en = rf"$\bar{{x}}=10$, sum of squares ${2*a*a}$, divided by $n-1=3$ gives $s={s_str}$ and $t(3)$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_ci_known_vs_unknown_s", "up_sample_var_n_vs_n1", "up_chi2_t_f_dof_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（算 $\bar{x}$ 与无偏 $s$）：用 $n-1$ 算 $s^2$ 后开方得样本标准差 $s$。",
            r"第2步（选定 $t$ 枢轴量）：$\sigma$ 未知必选 $t_{\alpha/2}(n-1)$ 而非 $z_{\alpha/2}$。",
            r"第3步（拼写完整区间）：$\bar{x} \pm t_{\alpha/2}(n-1)\frac{s}{\sqrt{n}}$。",
        ),
    )


def _up_u09_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([10, 15, 20])
        s_zh = rf"设正态总体均值 $\mu$ 未知，由容量 $n = {n}$ 的样本（样本方差 $s^2$）构造方差 $\sigma^2$ 的 $1 - \alpha$ 双侧置信区间。由枢轴量 $\frac{{({n}-1)S^2}}{{\sigma^2}} \sim \chi^2({n}-1)$ 倒数反解后，正确区间（注意左右分位数大小）为："
        s_en = rf"For normal sample size $n={n}$ (unknown $\mu$) and sample variance $s^2$, invert $\frac{{({n}-1)S^2}}{{\sigma^2}} \sim \chi^2({n}-1)$ to find the $1-\alpha$ CI for $\sigma^2$:"
        c_zh = rf"$\left[\frac{{{n-1}\, s^2}}{{\chi^2_{{\alpha/2}}({n-1})}},\; \frac{{{n-1}\, s^2}}{{\chi^2_{{1-\alpha/2}}({n-1})}}\right]$"
        c_en = rf"$\left[\frac{{{n-1}\, s^2}}{{\chi^2_{{\alpha/2}}({n-1})}},\; \frac{{{n-1}\, s^2}}{{\chi^2_{{1-\alpha/2}}({n-1})}}\right]$"
        d_zh = [
            rf"$\left[\frac{{{n-1}\, s^2}}{{\chi^2_{{1-\alpha/2}}({n-1})}},\; \frac{{{n-1}\, s^2}}{{\chi^2_{{\alpha/2}}({n-1})}}\right]$",
            rf"$\left[\frac{{{n}\, s^2}}{{\chi^2_{{\alpha/2}}({n})}},\; \frac{{{n}\, s^2}}{{\chi^2_{{1-\alpha/2}}({n})}}\right]$",
            rf"$\left[\frac{{s^2}}{{\chi^2_{{\alpha/2}}({n-1})}},\; \frac{{s^2}}{{\chi^2_{{1-\alpha/2}}({n-1})}}\right]$",
        ]
        d_en = [
            rf"$\left[\frac{{{n-1}\, s^2}}{{\chi^2_{{1-\alpha/2}}({n-1})}},\; \frac{{{n-1}\, s^2}}{{\chi^2_{{\alpha/2}}({n-1})}}\right]$",
            rf"$\left[\frac{{{n}\, s^2}}{{\chi^2_{{\alpha/2}}({n})}},\; \frac{{{n}\, s^2}}{{\chi^2_{{1-\alpha/2}}({n})}}\right]$",
            rf"$\left[\frac{{s^2}}{{\chi^2_{{\alpha/2}}({n-1})}},\; \frac{{s^2}}{{\chi^2_{{1-\alpha/2}}({n-1})}}\right]$",
        ]
        ex_zh = rf"上侧分位数记号满足 $\chi^2_{{\alpha/2}} > \chi^2_{{1-\alpha/2}}$；对 $\chi^2_{{1-\alpha/2}} \le \frac{{({n}-1)s^2}}{{\sigma^2}} \le \chi^2_{{\alpha/2}}$ 取倒数不等号反向，故大除数放左、小除数放右。"
        ex_en = r"Since $\chi^2_{\alpha/2} > \chi^2_{1-\alpha/2}$, taking reciprocals reverses inequalities, putting the larger quantile in the left denominator."
    else:
        n = rng.choice([12, 16, 25])
        s_zh = rf"已知正态样本 $n = {n}$，若上侧卡方分位数为 $\chi^2_{{0.025}}({n - 1}) = a$、$\chi^2_{{0.975}}({n - 1}) = b$（已知 $a > b > 0$），则总体标准差 $\sigma$ 的 $95\%$ 置信区间上下限是："
        s_en = rf"For normal sample $n={n}$ with upper chi-square quantiles $\chi^2_{{0.025}}({n-1})=a > \chi^2_{{0.975}}({n-1})=b > 0$, find the $95\%$ CI for $\sigma$:"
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_ci_var_chi2_bounds_swap", "up_upper_vs_lower_quantile", "up_chi2_t_f_dof_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
        s_zh = rf"在双独立正态总体等方差（$n_1={n1}, n_2={n2}$，自由度 ${df}$）下已算得合并标准差 $S_w$，则 $\mu_1 - \mu_2$ 的 $1-\alpha$ 置信区间标准误（乘在 $t_{{\alpha/2}}({df})$ 后的因子）为："
        s_en = rf"With pooled SD $S_w$ from independent samples $n_1={n1}, n_2={n2}$ ($\mathrm{{df}}={df}$), give the standard error factor multiplying $t_{{\alpha/2}}({df})$:"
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
        ex_zh = rf"独立样本差 $\bar{{X}}-\bar{{Y}}$ 方差等于方差之和 $\sigma^2\left(\frac{{1}}{{n_1}}+\frac{{1}}{{n_2}}\right)$，代入 $S_w$ 开方得 $S_w\sqrt{{\frac{{1}}{{{n1}}}+\frac{{1}}{{{n2}}}}}$。"
        ex_en = rf"$\mathrm{{Var}}(\bar{{X}}-\bar{{Y}})=\sigma^2(1/n_1 + 1/n_2)$, giving standard error $S_w\sqrt{{1/{n1}+1/{n2}}}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_ci_pooled_var_sw_err", "up_ci_known_vs_unknown_s", "up_chi2_t_f_dof_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（判等方差）：两独立正态总体方差未知但相等时构造合并方差 $S_w^2$。",
            r"第2步（按自由度加权）：$S_w^2 = \frac{(n_1-1)S_1^2 + (n_2-1)S_2^2}{n_1+n_2-2}$，自由度为 $n_1+n_2-2$。",
            r"第3步（写标准误）：$(\bar{X}-\bar{Y}) \pm t_{\alpha/2}(n_1+n_2-2)\, S_w\sqrt{\frac{1}{n_1}+\frac{1}{n_2}}$。",
        ),
    )


def _up_u09_t09_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([100, 400, 900])
        s_zh = rf"在市场调研预算固定（样本容量上限锁定为 $n = {n}$）的约束下，关于均值置信区间的「精度（半宽窄）」与「置信度 $1 - \alpha$」的折中设计，正确的是："
        s_en = rf"With sample budget fixed at $n = {n}$, describe the trade-off between precision (narrow margin of error) and confidence level $1-\alpha$:"
        c_zh = r"提高置信度 $1-\alpha$ 会增大分位数 $z_{\alpha/2}$，导致误差限变宽；唯一能同时兼顾高精度与高置信度的途径是增大样本量 $n$"
        c_en = r"Raising confidence $1-\alpha$ enlarges $z_{\alpha/2}$ and widens the interval; only increasing $n$ improves both"
        d_zh = [
            r"在样本量 $n$ 固定时，提高置信度可以同时把置信区间变得更窄",
            r"将置信区间宽度减半，只需把样本量 $n$ 增大为原来的 $2$ 倍即可",
            r"把置信度从 $95\%$ 降到 $90\%$ 会使样本量需求翻倍",
        ]
        d_en = [
            r"At fixed $n$, higher confidence yields a narrower interval simultaneously",
            r"Halving the margin of error requires only doubling $n$",
            r"Lowering confidence from $95\%$ to $90\%$ doubles required sample size",
        ]
        ex_zh = rf"半宽 $E = z_{{\alpha/2}}\frac{{\sigma}}{{\sqrt{{n}}}}$；$n={n}$ 固定时置信度与精度不可兼得，且因分母是 $\sqrt{{n}}$，欲将误差限减半需将 $n$ 扩至 $4$ 倍。"
        ex_en = rf"Margin of error $E = z_{{\alpha/2}}\sigma/\sqrt{{n}}$ trades off confidence vs width at fixed $n={n}$, and halving $E$ demands $4n$."
    else:
        sd = rng.choice([10, 15, 20])
        e_lim = sd // 2
        # n >= (2 * sd / e_lim)^2 = 16 (taking z_0.025 approx 2)
        s_zh = rf"某质量抽检已知总体标准差 $\sigma = {sd}$，要求以约 $95\%$ 置信度（取 $z_{{0.025}} \approx 2$）将平均误差限控制在 $E \le {e_lim}$ 以内，最少所需样本量 $n = \lceil (z\sigma/E)^2 \rceil$ 为："
        s_en = rf"For $\sigma={sd}$ and $95\%$ confidence ($z_{{0.025}} \approx 2$), find the minimum sample size $n$ to achieve margin of error $E \le {e_lim}$:"
        c_zh = r"$n \ge 16$"
        c_en = r"$n \ge 16$ ($\left(\frac{2\sigma}{E}\right)^2 = 4^2 = 16$)"
        d_zh = [
            r"$n \ge 4$",
            r"$n \ge 8$",
            r"$n \ge 32$",
        ]
        d_en = [
            r"$n \ge 4$",
            r"$n \ge 8$",
            r"$n \ge 32$",
        ]
        ex_zh = rf"由 $E = z_{{0.025}}\frac{{\sigma}}{{\sqrt{{n}}}} \le {e_lim}$ 反解并向上取整得 $n \ge \left(\frac{{2\cdot {sd}}}{{{e_lim}}}\right)^2 = 16$。"
        ex_en = rf"Solving $2\cdot {sd}/\sqrt{{n}} \le {e_lim}$ gives $n \ge 4^2 = 16$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_ci_sample_size_floor", "up_ci_prob_interp_fallacy", "up_clt_sqrt_n_scale_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（写出误差限式）：$E = z_{\alpha/2}\frac{\sigma}{\sqrt{n}}$。",
            r"第2步（权衡固定预算）：$n$ 不变时，置信度升高 $\implies z_{\alpha/2}$ 变大 $\implies$ 精度下降。",
            r"第3步（反解最小 $n$）：$n \ge \lceil (z_{\alpha/2}\sigma / E)^2 \rceil$（必须向上取整，绝不可向下舍去）。",
        ),
    )


def _up_u10_t01_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        alpha = rng.choice([0.05, 0.01, 0.10])
        s_zh = rf"在显著性水平 $\alpha = {alpha}$ 下对假设检验执行标准 5 步骨架，关于第一步「立原假设 $H_0$ 与备择假设 $H_1$」的规范原则是："
        s_en = rf"In step $1$ of the $5$-step hypothesis testing framework at $\alpha = {alpha}$, how should $H_0$ and $H_1$ be formulated?"
        c_zh = r"$H_0$ 必须包含等号，把需要数据强证据支持的待证明新论断放入 $H_1$"
        c_en = r"$H_0$ contains equality, while the research claim seeking evidence goes into $H_1$"
        d_zh = [
            r"可以把研究者急切想证明的新差异直接放入 $H_0$ 以便拒绝",
            r"先看样本均值 $\bar{x}$ 落在 $\mu_0$ 哪一侧，再决定 $H_1$ 写成单侧还是双侧",
            r"$H_0$ 和 $H_1$ 都不应该包含等号",
        ]
        d_en = [
            r"Place the strict inequality claim you want to prove directly in $H_0$",
            r"Inspect sample mean $\bar{x}$ first before choosing one-sided vs two-sided $H_1$",
            r"Neither $H_0$ nor $H_1$ should contain equality",
        ]
        ex_zh = r"假设检验逻辑是「疑罪从无」：受保护的基准等号归入 $H_0$，有罪推论/新效应放入 $H_1$，且假设必须在看数据前确定。"
        ex_en = r"$H_0$ holds the baseline equality (presumed until refuted), and $H_1$ holds the target claim prior to inspecting data."
    else:
        alpha = rng.choice([0.05, 0.01, 0.02])
        s_zh = rf"执行标准 5 步假设检验骨架（水平 $\alpha = {alpha}$）：立假设 $\to$ 选检验统计量 $\to$ 定拒绝域 $\to$ 算观测值或 $p$ 值 $\to$ 下结论。其中第二步确定统计量分布的前提是："
        s_en = rf"In the $5$-step hypothesis testing skeleton at $\alpha = {alpha}$, under what assumption is the test statistic distribution derived?"
        c_zh = r"在「原假设 $H_0$ 为真」的前提下推导检验统计量的精确抽样分布"
        c_en = r"Derived under the assumption that the null hypothesis $H_0$ is true"
        d_zh = [
            r"在「备择假设 $H_1$ 为真」的前提下推导检验统计量分布",
            r"与 $H_0$ 真假无关，直接用样本自由度分布",
            r"当样本值落入拒绝域时，拒绝 $H_0$ 即证明 $H_1$ 以 $100\%$ 概率绝对为真",
        ]
        d_en = [
            r"Derived assuming the alternative hypothesis $H_1$ is true",
            r"Independent of whether $H_0$ or $H_1$ holds",
            r"Rejecting $H_0$ proves $H_1$ with $100\%$ certainty",
        ]
        ex_zh = r"检验统计量及 $p$ 值全部是在 $H_0$ 成立的零分布下计算，若观测值在此分布下属极小概率（落入拒绝域），则拒绝 $H_0$。"
        ex_en = r"The null distribution of the test statistic and $p$-value are evaluated assuming $H_0$ holds."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_h0_h1_claim_placement", "up_pval_reject_inverted", "up_accept_h0_proves_true"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（立假设）：$H_0$ 必含等号，待证效应放 $H_1$（先于看数据）。",
            r"第2步（定统计量与拒绝域）：在 $H_0$ 为真下写出统计量分布及 $\alpha$ 拒绝域。",
            r"第3步（算值下结论）：算观测值或 $p$ 值并与临界值/$\alpha$ 比较作科学决策。",
        ),
    )


def _up_u10_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        alpha = rng.choice([0.05, 0.01, 0.10])
        p_val = {0.10: 0.032, 0.05: 0.018, 0.01: 0.004}[alpha]
        s_zh = rf"在显著性水平 $\alpha = {alpha}$ 的假设检验中算得 $p = {p_val}$，则依据 $p$ 值做出统计决策的准确表述是："
        s_en = rf"In a hypothesis test at $\alpha = {alpha}$, the observed $p$-value is $p = {p_val}$. Choose the accurate decision:"
        c_zh = rf"因为 $p = {p_val} \le \alpha = {alpha}$，在水平 $\alpha$ 下拒绝原假设 $H_0$"
        c_en = rf"Since $p = {p_val} \le \alpha = {alpha}$, reject $H_0$ at significance level $\alpha$"
        d_zh = [
            r"因为 $p < \alpha$，应当接受原假设 $H_0$",
            rf"证明原假设 $H_0$ 为真的概率是 ${p_val}$",
            r"仅当 $p > \alpha$ 时才能拒绝 $H_0$",
        ]
        d_en = [
            r"Accept $H_0$ because $p < \alpha$",
            rf"Conclude $P(H_0\text{{ is true}}) = {p_val}$",
            r"Reject $H_0$ only when $p > \alpha$",
        ]
        ex_zh = r"$p$ 值越小代表样本与 $H_0$ 矛盾越强；$p \le \alpha$ 落入拒绝域故拒绝 $H_0$；$p$ 值不是 $H_0$ 为真的条件概率。"
        ex_en = r"Smaller $p$ means stronger evidence against $H_0$; $p \le \alpha$ rejects $H_0$ (never interpret $p$ as $P(H_0 \mid \text{data})$)."
    else:
        alpha = rng.choice([0.05, 0.01, 0.10])
        p_one = rng.choice([0.03, 0.04, 0.06])
        p_two = round(2 * p_one, 2)
        s_zh = rf"某双侧正态检验 $H_1: \mu \neq \mu_0$（水平 $\alpha = {alpha}$）中，算出单尾尾部概率 $P(Z > |z_0|) = {p_one}$，则双侧 $p$ 值及最终决策（不可说“证明 $H_0$ 为真”）为："
        s_en = rf"In a two-sided $z$-test ($H_1: \mu \neq \mu_0$, $\alpha={alpha}$), one-tail probability $P(Z > |z_0|) = {p_one}$. Find the two-sided $p$-value and decision:"
        dec_zh = "拒绝 $H_0$" if p_two <= alpha else "不能拒绝 $H_0$"
        dec_en = "reject $H_0$" if p_two <= alpha else "fail to reject $H_0$"
        c_zh = rf"双侧 $p = 2\times {p_one} = {p_two:g}$，结论为{dec_zh}"
        c_en = rf"Two-sided $p = {p_two:g}$; {dec_en}"
        d_zh = [
            rf"直接取单侧 $p = {p_one}$，结论错判为因此改变",
            rf"双侧 $p = {p_two:g}$，因为 $p > 0.05$ 或其他原因直接证明了 $H_0$ 为真",
            rf"双侧 $p = {round(p_one / 2, 3):g}$",
        ]
        d_en = [
            rf"Use one-sided $p = {p_one}$ instead of doubling",
            rf"Two-sided $p = {p_two:g}$, which proves $H_0$ is true",
            rf"Two-sided $p = {round(p_one / 2, 3):g}$",
        ]
        ex_zh = rf"双侧检验须汇总双尾更极端概率 $p = 2P(Z > |z_0|) = {p_two:g}$；当 $p > \alpha$ 时只能说「不能拒绝 $H_0$」（证据不足），绝不说「证明 $H_0$ 为真」。"
        ex_en = rf"Two-sided $p$-value doubles the tail area to ${p_two:g}$; $p > \alpha$ means fail to reject $H_0$, never proving $H_0$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_pval_reject_inverted", "up_one_vs_two_tail_crit", "up_accept_h0_proves_true"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（判单双侧 $p$ 值）：双侧检验 $p = 2 P(Z > |z_0|)$，单侧只取单尾。",
            r"第2步（$p \le \alpha$ 拒绝）：越小越反 $H_0$；$p \le \alpha$ 拒绝 $H_0$，$p > \alpha$ 不能拒绝 $H_0$。",
            r"第3步（严守科学措辞）：$p$ 值不是 $P(H_0\text{ 真})$；未拒绝不等于证明 $H_0$ 为真。",
        ),
    )


def _up_u10_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        alpha = rng.choice([0.01, 0.05, 0.10])
        s_zh = rf"在传染病高危筛查或航空关键部件断裂质检设计中（起始第一类错误基线设为 $\alpha={alpha}$，$H_0$：部件合格无故障，$H_1$：部件存在危险缺陷），若放过真缺陷（第二类错误 $\beta$，“存伪”）会造成灾难后果，则此时应优先控制："
        s_en = rf"In safety-critical screening (baseline $\alpha={alpha}$, $H_0$: safe/no defect, $H_1$: dangerous defect), missing a true defect (Type II error $\beta$) is catastrophic. What should design prioritize?"
        c_zh = rf"优先降低第二类错误概率 $\beta$，为此可适当放宽 $\alpha$并增大样本量 $n$"
        c_en = r"Minimize Type II error $\beta$, even by relaxing $\alpha$ or increasing sample size $n$"
        d_zh = [
            r"一味把显著性水平 $\alpha$ 压得越小越好",
            r"在固定样本量 $n$ 下可以同时让 $\alpha \to 0$ 且 $\beta \to 0$",
            r"将第一类错误定义为「把有故障当合格放行」",
        ]
        d_en = [
            r"Shrink $\alpha$ as tiny as possible even if $\beta$ surges",
            r"Reduce both $\alpha$ and $\beta$ to $0$ simultaneously at fixed $n$",
            r"Type I error means failing to detect a true defect",
        ]
        ex_zh = r"固定 $n$ 时 $\alpha$ 与 $\beta$ 此消彼长（压低 $\alpha$ 缩窄拒绝域必增大 $\beta$ 漏检风险）；安全质检最怕漏检（$\beta$ 错误），应提高功效或扩大 $n$。"
        ex_en = r"At fixed $n$, $\alpha$ and $\beta$ trade off; when false negatives ($\beta$) are fatal, raise power $1-\beta$ via $\alpha$ or larger $n$."
    else:
        n = rng.choice([30, 50, 100])
        s_zh = rf"在固定样本容量 $n = {n}$ 的假设检验中，某质检方案将显著性水平从 $\alpha = 0.05$ 严控降为 $\alpha = 0.01$（第一类错误“弃真”降低），则第二类错误概率 $\beta$（“存伪”）与检验功效 $1-\beta$ 如何变化？"
        s_en = rf"At fixed sample size $n={n}$, tightening $\alpha$ from $0.05$ to $0.01$ changes Type II error $\beta$ and power $1-\beta$ how?"
        c_zh = r"第二类错误概率 $\beta$ 增大，检验功效 $1 - \beta$ 降低"
        c_en = r"Type II error $\beta$ increases and statistical power $1 - \beta$ decreases"
        d_zh = [
            r"第二类错误 $\beta$ 也随之减小，检验功效升高",
            r"$\beta$ 保持不变，因为 $\alpha$ 与 $\beta$ 相互独立",
            r"只有增大效应量才会影响 $\alpha$",
        ]
        d_en = [
            r"Type II error $\beta$ also decreases and power rises",
            r"$\beta$ stays unchanged because $\alpha$ and $\beta$ are independent",
            r"Effect size determines $\alpha$",
        ]
        ex_zh = rf"样本量 $n={n}$ 不变时降低 $\alpha$ 使拒绝域缩小，从而更容易未拒绝假的 $H_0$，导致 $\beta$ 增大、功效 $1-\beta$ 下降。"
        ex_en = rf"At fixed $n={n}$, smaller $\alpha$ shrinks the rejection region, increasing false negatives $\beta$ and lowering power $1-\beta$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_type1_alpha_type2_beta", "up_power_beta_shift_dir", "up_h0_h1_claim_placement"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（分清 $\alpha$ 与 $\beta$）：$\alpha = P(\text{拒真})$，$\beta = P(\text{存伪})$。",
            r"第2步（权衡代价成本）：看清题干中“误报成本”与“漏检成本”哪方更致命。",
            r"第3步（掌握此消彼长）：固定 $n$ 时 $\alpha\downarrow \implies \beta\uparrow$；双降唯靠增大 $n$。",
        ),
    )


def _up_u10_t04_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        mu0 = rng.choice([48, 50, 52])
        s_zh = rf"已知某批样本算得总体均值 $\mu$ 的双侧 $95\%$ 置信区间为 $[49.2,\; 53.6]$，据此无需重算检验统计量即可直接回答水平 $\alpha = 0.05$ 的双侧检验 $H_0: \mu = {mu0}$ 是否被拒绝（置信区间与假设检验对偶）："
        s_en = rf"A $95\%$ two-sided CI for $\mu$ is $[49.2, 53.6]$. Using CI-hypothesis testing duality at $\alpha = 0.05$, test $H_0: \mu = {mu0}$ ($H_1: \mu \neq {mu0}$):"
        inside = 49.2 <= mu0 <= 53.6
        c_zh = (
            rf"因为 ${mu0} \in [49.2, 53.6]$，在 $\alpha=0.05$ 下**不能拒绝** $H_0$"
            if inside
            else rf"因为 ${mu0} \notin [49.2, 53.6]$，在 $\alpha=0.05$ 下**拒绝** $H_0$"
        ).replace("**", "")
        c_en = (
            rf"Since ${mu0} \in [49.2, 53.6]$, fail to reject $H_0$ at $\alpha = 0.05$"
            if inside
            else rf"Since ${mu0} \notin [49.2, 53.6]$, reject $H_0$ at $\alpha = 0.05$"
        )
        d_zh = [
            rf"因为 ${mu0} \in [49.2, 53.6]$，拒绝 $H_0$" if inside else rf"因为 ${mu0} \notin [49.2, 53.6]$，不能拒绝 $H_0$",
            r"置信区间只用于点估计，不能与假设检验互相推出结论",
            r"双侧 $95\%$ 置信区间对应水平 $\alpha = 0.025$ 的单侧检验而非双侧 $0.05$ 检验",
        ]
        d_en = [
            rf"Since ${mu0} \in [49.2, 53.6]$, reject $H_0$" if inside else rf"Since ${mu0} \notin [49.2, 53.6]$, fail to reject $H_0$",
            r"Confidence intervals and hypothesis tests cannot determine each other",
            r"A $95\%$ two-sided CI corresponds to a one-sided test at $\alpha=0.025$",
        ]
        ex_zh = r"严格对偶定理：$\theta_0$ 落入双侧 $1-\alpha$ 置信区间 $\iff |\text{枢轴量}(\theta_0)| \le \text{临界值} \iff$ 在水平 $\alpha$ 下不拒绝 $H_0:\theta=\theta_0$。"
        ex_en = r"Exact duality: $\theta_0 \in \mathrm{CI}_{1-\alpha}$ iff the two-sided test of $H_0: \theta=\theta_0$ fails to reject at $\alpha$."
    else:
        conf = rng.choice([90, 95, 99])
        alpha_str = fmt_frac(Fraction(100 - conf, 100))
        s_zh = rf"关于双侧 $1 - \alpha = {conf}\%$ 置信区间 $[L, U]$ 与对应双侧假设检验 $H_0: \mu = \mu_0$ 之间的严格等价对偶，匹配的显著性水平 $\alpha$ 与判断规则是："
        s_en = rf"State the matching significance level $\alpha$ and duality rule between a two-sided ${conf}\%$ CI $[L, U]$ and two-sided test $H_0: \mu = \mu_0$:"
        c_zh = rf"$\alpha = {round((100 - conf)/100, 2):g}$；当且仅当 $\mu_0 \notin [L, U]$ 时在水平 $\alpha$ 下拒绝 $H_0$"
        c_en = rf"$\alpha = {round((100 - conf)/100, 2):g}$; reject $H_0$ iff $\mu_0 \notin [L, U]$"
        d_zh = [
            rf"$\alpha = {round((100 - conf)/200, 3):g}$；当 $\mu_0 \notin [L, U]$ 时不能拒绝 $H_0$",
            rf"$\alpha = {round((100 - conf)/100, 2):g}$；当 $\mu_0 \in [L, U]$ 时拒绝 $H_0$",
            rf"$\alpha = {alpha_str}$；但置信区间中心必须等于 $\mu_0$",
        ]
        d_en = [
            rf"$\alpha = {round((100 - conf)/200, 3):g}$; fail to reject when $\mu_0 \notin [L, U]$",
            rf"$\alpha = {round((100 - conf)/100, 2):g}$; reject when $\mu_0 \in [L, U]$",
            r"The center of the CI must equal $\mu_0$",
        ]
        ex_zh = rf"同一枢轴量不等式 $|T(\mu_0)| \le c_{{\alpha/2}}$ 既定义 $1-\alpha={conf}\%$ 置信区间又定义水平 $\alpha={round((100-conf)/100,2):g}$ 的双侧接受域，故外部即拒绝域。"
        ex_en = rf"The exact same inequality $|T(\mu_0)| \le c_{{\alpha/2}}$ defines both the ${conf}\%$ CI and the acceptance region at $\alpha$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_ht_ci_duality_mismatch", "up_ci_prob_interp_fallacy", "up_one_vs_two_tail_crit"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（配平显著水平）：双侧 $1-\alpha$ 置信区间对应双侧水平 $\alpha$ 检验。",
            r"第2步（区间内不拒）：若原假设值 $\mu_0 \in [L, U]$，等价于落入接受域，不能拒绝 $H_0$。",
            r"第3步（区间外拒绝）：若 $\mu_0 \notin [L, U]$，在水平 $\alpha$ 下拒绝 $H_0$。",
        ),
    )


def _up_u10_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n, mu0, x_bar, s = rng.choice([(16, 50, 53, 4), (25, 40, 43, 5), (9, 30, 34, 3)])
        sq_n = int(math.isqrt(n))
        t_obs = Fraction(x_bar - mu0, 1) / Fraction(s, sq_n)
        s_zh = rf"对单正态总体 $N(\mu, \sigma^2)$（方差 $\sigma^2$ 未知），在 $\alpha = 0.05$ 下检验 $H_0: \mu = {mu0},\; H_1: \mu \neq {mu0}$。已知 $n = {n},\; \bar{{x}} = {x_bar},\; s = {s}$，若临界值 $t_{{0.025}}({n-1}) = 2.13$（$n=16$ 时约 $2.13$，或记为 $t_{{0.025}}({n-1}) < 2.4$），则检验统计量观测值与自由度为："
        s_en = rf"Test $H_0: \mu={mu0}$ vs $H_1: \mu\neq {mu0}$ for normal $X$ (unknown $\sigma^2$) with $n={n}, \bar{{x}}={x_bar}, s={s}$. Find the test statistic $t_0$ and df:"
        c_zh = rf"$t_0 = {fmt_frac(t_obs)}$，自由度 $\mathrm{{df}} = {n - 1}$，拒绝 $H_0$"
        c_en = rf"$t_0 = {fmt_frac(t_obs)}$, $\mathrm{{df}} = {n - 1}$, reject $H_0$"
        d_zh = [
            rf"$t_0 = {fmt_frac(Fraction(x_bar - mu0, s))}$，自由度 ${n - 1}$",
            rf"$t_0 = {fmt_frac(t_obs)}$，自由度 $\mathrm{{df}} = {n}$",
            rf"$z_0 = {fmt_frac(t_obs)}$，直接使用标准正态分位数 $z_{{0.025}} = 1.96$",
        ]
        d_en = [
            rf"$t_0 = {fmt_frac(Fraction(x_bar - mu0, s))}$, $\mathrm{{df}} = {n - 1}$",
            rf"$t_0 = {fmt_frac(t_obs)}$, $\mathrm{{df}} = {n}$",
            rf"$z_0 = {fmt_frac(t_obs)}$, using normal $z_{{0.025}} = 1.96$",
        ]
        ex_zh = rf"$\sigma$ 未知必用 $t$ 检验：$t_0 = \frac{{\bar{{x}}-\mu_0}}{{s/\sqrt{{n}}}} = \frac{{{x_bar}-{mu0}}}{{{s}/{sq_n}}} = {fmt_frac(t_obs)}$，查 $t({n-1})$ 分布拒绝域 $|t_0| \ge t_{{0.025}}({n-1})$。"
        ex_en = rf"Unknown $\sigma$ requires $t$-test: $t_0 = \frac{{{x_bar}-{mu0}}}{{{s}/{sq_n}}} = {fmt_frac(t_obs)}$ with $\mathrm{{df}} = {n - 1}$."
    else:
        n = rng.choice([12, 15, 20])
        s_zh = rf"在单正态总体均值未知 $\sigma$ 的右侧单边 $t$ 检验中（$H_0: \mu \le \mu_0,\; H_1: \mu > \mu_0$，样本量 $n = {n}$，水平 $\alpha = 0.05$），第 3 步确定拒绝域的正确写法是："
        s_en = rf"In a right-tailed $t$-test ($H_0: \mu \le \mu_0$ vs $H_1: \mu > \mu_0$) with $n={n}$ at $\alpha=0.05$, specify the rejection region:"
        c_zh = rf"$t_0 = \frac{{\bar{{x}} - \mu_0}}{{s / \sqrt{{{n}}}}} \ge t_{{0.05}}({n - 1})$"
        c_en = rf"$t_0 = \frac{{\bar{{x}} - \mu_0}}{{s / \sqrt{{{n}}}}} \ge t_{{0.05}}({n - 1})$"
        d_zh = [
            rf"$t_0 \ge t_{{0.025}}({n - 1})$",
            rf"$t_0 \ge t_{{0.05}}({n})$",
            rf"$|t_0| \ge t_{{0.05}}({n - 1})$",
        ]
        d_en = [
            rf"$t_0 \ge t_{{0.025}}({n - 1})$",
            rf"$t_0 \ge t_{{0.05}}({n})$",
            rf"$|t_0| \ge t_{{0.05}}({n - 1})$",
        ]
        ex_zh = rf"右侧单边检验全部显著水平 $\alpha=0.05$ 集中于右尾，临界值为 $t_{{0.05}}({n-1})$，当 $t_0 \ge t_{{0.05}}({n-1})$ 时拒绝 $H_0$。"
        ex_en = rf"A right-tailed test puts all $\alpha=0.05$ in the upper tail with df $n-1={n-1}$: reject when $t_0 \ge t_{{0.05}}({n-1})$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_ci_known_vs_unknown_s", "up_chi2_t_f_dof_err", "up_one_vs_two_tail_crit"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（立双/单侧假设）：确定 $\alpha$ 还是 $\alpha/2$。",
            r"第2步（选未知方差 $t$ 量）：$t_0 = \frac{\bar{x}-\mu_0}{s/\sqrt{n}} \sim t(n-1)$。",
            r"第3步（比临界值决断）：比较 $|t_0|$（或 $t_0$）与 $t_{\alpha/2}(n-1)$（或 $t_\alpha(n-1)$）下结论。",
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
        s_zh = rf"投掷某 ${k}$ 面均匀骰子共 $n = {n_tot}$ 次做均匀分布（参数完全已知）$\chi^2$ 拟合优度检验（各面理论频数 $E_i = {e_i}$）。若第 $1$ 面出现 ${e_i + 4}$ 次、第 $2$ 面出现 ${e_i - 4}$ 次，其余各面均为 ${e_i}$ 次，则统计量 $\chi^2$ 值与自由度分别为："
        s_en = rf"Test goodness-of-fit of a fair ${k}$-sided die over $n={n_tot}$ rolls ($E_i={e_i}$). Observed counts are ${e_i+4}, {e_i-4}$ and remaining ${e_i}$. Find $\chi^2$ and df:"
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
        s_zh = rf"若把连续分布分成 $k = {k}$ 个区间进行 $\chi^2$ 拟合优度检验，且理论分布中有 $r = {r}$ 个未知参数需要由样本先进行估计，则检验自由度 $\mathrm{{df}}$ 应调整为："
        s_en = rf"In a $\chi^2$ goodness-of-fit test with $k={k}$ bins where $r={r}$ distribution parameters are estimated from the sample, find $\mathrm{{df}}$:"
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_chi2_gof_dof_param_miss", "up_chi2_t_f_dof_err", "up_pval_reject_inverted"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（算期望频数）：$E_i = n p_i$（确保各组 $E_i \ge 5$）。",
            r"第2步（代入拟合公式）：$\chi^2 = \sum \frac{(O_i - E_i)^2}{E_i}$（分母是 $E_i$ 非 $n$）。",
            r"第3步（锁定自由度）：$\mathrm{df} = k - 1 - r$（参数已知时 $r=0$，有估计时扣 $r$）。",
        ),
    )


def _up_u11_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        r, n = rng.choice([(3, 15), (4, 24), (3, 18)])
        sa, se = rng.choice([(40, 24), (60, 36), (80, 48)]) if r == 3 else rng.choice([(60, 40), (90, 60), (120, 80)])
        st = sa + se
        df_a = r - 1
        df_e = n - r
        msa = fmt_frac(Fraction(sa, df_a))
        mse = fmt_frac(Fraction(se, df_e))
        s_zh = rf"在单因素方差分析（共 $r = {r}$ 组、总样本量 $n = {n}$）中，已知组间平方和 $S_A = {sa}$、组内误差平方和 $S_E = {se}$，则总离差 $S_T$、自由度 $(df_A, df_E)$ 及均方 $(MS_A, MS_E)$ 分别为："
        s_en = rf"In one-way ANOVA ($r={r}$ groups, $n={n}$) with $SS_A={sa}$ and $SS_E={se}$, find $SS_T$, dfs $(df_A, df_E)$, and mean squares $(MS_A, MS_E)$:"
        c_zh = rf"$S_T = {st}$；自由度 $({df_a}, {df_e})$；$MS_A = {msa},\; MS_E = {mse}$"
        c_en = rf"$SS_T = {st}$; df $({df_a}, {df_e})$; $MS_A = {msa}, MS_E = {mse}$"
        d_zh = [
            rf"$S_T = {st}$；自由度 $({r}, {n - 1})$；$MS_A = {fmt_frac(Fraction(sa, r))}$",
            rf"$S_T = {sa - se}$；自由度 $({df_a}, {df_e})$",
            rf"$S_T = {st}$；直接用 $F = S_A / S_E$",
        ]
        d_en = [
            rf"$SS_T = {st}$; df $({r}, {n - 1})$; $MS_A = {fmt_frac(Fraction(sa, r))}$",
            rf"$SS_T = {sa - se}$; df $({df_a}, {df_e})$",
            rf"$SS_T = {st}$; $F = SS_A / SS_E$",
        ]
        ex_zh = rf"离差分解 $S_T = S_A + S_E = {st}$；自由度分解 $n-1 = (r-1)+(n-r) = {df_a}+{df_e}$；均方即平方和除以对应自由度。"
        ex_en = rf"$SS_T = {sa}+{se} = {st}$, dfs are $(r-1, n-r) = ({df_a}, {df_e})$, and $MS = SS/\mathrm{{df}}$."
    else:
        r, n = rng.choice([(4, 24), (3, 15), (5, 25)])
        df_a, df_e = r - 1, n - r
        s_zh = rf"已知单因素方差分析中组数 $r = {r}$、总观测数 $n = {n}$，若算得组间均方 $MS_A = 12$、组内均方 $MS_E = 3$，则 $F$ 检验统计量值与临界分布为："
        s_en = rf"In one-way ANOVA ($r={r}$ groups, $n={n}$), $MS_A = 12$ and $MS_E = 3$. Find the $F$-statistic and null distribution:"
        c_zh = rf"$F = \frac{{MS_A}}{{MS_E}} = 4 \sim F({df_a}, {df_e})$"
        c_en = rf"$F = MS_A / MS_E = 4 \sim F({df_a}, {df_e})$"
        d_zh = [
            rf"$F = 4 \sim F({r}, {n})$",
            rf"$F = 4 \sim F({df_e}, {df_a})$",
            rf"$F = \frac{{12\cdot {df_a}}}{{3\cdot {df_e}}}$",
        ]
        d_en = [
            rf"$F = 4 \sim F({r}, {n})$",
            rf"$F = 4 \sim F({df_e}, {df_a})$",
            rf"$F = \frac{{12\cdot {df_a}}}{{3\cdot {df_e}}}$",
        ]
        ex_zh = rf"$F = MS_A / MS_E = 12/3 = 4$，组间自由度 $r-1={df_a}$ 在分子，组内自由度 $n-r={df_e}$ 在分母。"
        ex_en = rf"$F = MS_A / MS_E = 4$ follows $F(r-1, n-r) = F({df_a}, {df_e})$ under $H_0$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_anova_ss_decomp_err", "up_anova_f_ms_vs_ss", "up_sample_var_n_vs_n1"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（验证平方和分解）：$S_T = S_A + S_E$。",
            r"第2步（定自由度拆分）：$n - 1 = (r - 1) + (n - r)$。",
            r"第3步（求均方比）：$MS_A = S_A/(r-1),\; MS_E = S_E/(n-r),\; F = MS_A/MS_E \sim F(r-1, n-r)$。",
        ),
    )


def _up_u11_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([10, 15, 20])
        s_zh = rf"在容量 $n = {n}$ 的一元线性回归中，用最小二乘准则最小化残差平方和 $Q(\beta_0, \beta_1) = \sum_{{i=1}}^{{{n}}} (y_i - \beta_0 - \beta_1 x_i)^2$，对 $\beta_0, \beta_1$ 求偏导令为零导出正规方程组后，斜率 $\hat{{\beta}}_1$ 与截距 $\hat{{\beta}}_0$ 的唯一解为："
        s_en = rf"Minimizing OLS loss $\sum_{{i=1}}^{{{n}}}(y_i - \beta_0 - \beta_1 x_i)^2$ via partial derivatives yields normal equations. What are $\hat{{\beta}}_1$ and $\hat{{\beta}}_0$?"
        c_zh = r"$\hat{\beta}_1 = \frac{\sum (x_i - \bar{x})(y_i - \bar{y})}{\sum (x_i - \bar{x})^2} = \frac{L_{xy}}{L_{xx}}$，$\hat{\beta}_0 = \bar{y} - \hat{\beta}_1 \bar{x}$"
        c_en = r"$\hat{\beta}_1 = \frac{\sum (x_i - \bar{x})(y_i - \bar{y})}{\sum (x_i - \bar{x})^2}$, $\hat{\beta}_0 = \bar{y} - \hat{\beta}_1 \bar{x}$"
        d_zh = [
            r"$\hat{\beta}_1 = \frac{L_{xy}}{L_{yy}}$，$\hat{\beta}_0 = \bar{y} - \hat{\beta}_1 \bar{x}$",
            r"$\hat{\beta}_1 = \frac{L_{xy}}{L_{xx}}$，$\hat{\beta}_0 = \bar{x} - \hat{\beta}_1 \bar{y}$",
            r"最小化 $\sum (x_i - \hat{x}_i)^2$",
        ]
        d_en = [
            r"$\hat{\beta}_1 = \frac{L_{xy}}{L_{yy}}$, $\hat{\beta}_0 = \bar{y} - \hat{\beta}_1 \bar{x}$",
            r"$\hat{\beta}_1 = \frac{L_{xy}}{L_{xx}}$, $\hat{\beta}_0 = \bar{x} - \hat{\beta}_1 \bar{y}$",
            r"Minimize $\sum (x_i - \hat{x}_i)^2$ instead of vertical residuals",
        ]
        ex_zh = r"由 $\frac{\partial Q}{\partial \beta_0} = 0$ 直接得 $\hat{\beta}_0 = \bar{y} - \hat{\beta}_1\bar{x}$（回归线必过样本中心 $(\bar{x},\bar{y})$），回代 $\frac{\partial Q}{\partial \beta_1} = 0$ 得 $\hat{\beta}_1 = L_{xy}/L_{xx}$。"
        ex_en = r"$\partial Q/\partial\beta_0 = 0$ forces the line through $(\bar{x},\bar{y})$, and $\partial Q/\partial\beta_1 = 0$ gives $\hat{\beta}_1 = S_{xy}/S_{xx}$."
    else:
        lxx, lxy = rng.choice([(10, 25), (8, 20), (12, 30)])
        x_bar, y_bar = 4, 15
        b1 = Fraction(lxy, lxx)
        b0 = y_bar - b1 * x_bar
        s_zh = rf"已知样本中心 $(\bar{{x}}, \bar{{y}}) = ({x_bar}, {y_bar})$，且中心化乘积和 $L_{{xx}} = {lxx},\; L_{{xy}} = {lxy},\; L_{{yy}} = 90$，用最小二乘正规方程求回归直线 $\hat{{y}} = \hat{{\beta}}_0 + \hat{{\beta}}_1 x$："
        s_en = rf"Given $(\bar{{x}}, \bar{{y}})=({x_bar}, {y_bar})$ with $S_{{xx}}={lxx}, S_{{xy}}={lxy}, S_{{yy}}=90$, compute the OLS line $\hat{{y}} = \hat{{\beta}}_0 + \hat{{\beta}}_1 x$:"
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
        ex_en = rf"$\hat{{\beta}}_1 = S_{{xy}}/S_{{xx}} = {fmt_frac(b1)}$ and $\hat{{\beta}}_0 = {y_bar} - ({fmt_frac(b1)})({x_bar}) = {fmt_frac(b0)}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_ols_reg_slope_denom", "up_expect_var_e_x2_err", "up_reg_resid_dof_n2"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
        s_zh = rf"在一元线性回归方差分析中，已知总平方和 $\mathrm{{SST}} = {sst}$、残差平方和 $\mathrm{{SSE}} = {sse}$，计算决定系数 $R^2$ 并说明其严格解释含义："
        s_en = rf"In linear regression with $\mathrm{{SST}}={sst}$ and $\mathrm{{SSE}}={sse}$, compute $R^2$ and state its meaning:"
        c_zh = rf"$R^2 = {r2:g}$，表示响应变量 $y$ 总变异中有 ${int(round(r2*100))}\%$ 可由线性回归模型解释，但不等同于因果关系"
        c_en = rf"$R^2 = {r2:g}$, meaning ${int(round(r2*100))}\%$ of $y$-variation is explained by the linear model, not causation"
        d_zh = [
            rf"$R^2 = {round(1 - r2, 2):g}$，表示模型解释了 ${int(round((1 - r2)*100))}\%$ 的总变异",
            rf"$R^2 = {r2:g}$，证明 $x$ 与 $y$ 之间存在必然的因果关系",
            rf"$R^2 = {round(sst / ssr, 2):g}$，表示回归解释比例超过 $100\%$",
        ]
        d_en = [
            rf"$R^2 = {round(1 - r2, 2):g}$, meaning ${int(round((1 - r2)*100))}\%$ of $y$-variation is explained",
            rf"$R^2 = {r2:g}$, proving $x$ causes $y$",
            rf"$R^2 = {round(sst / ssr, 2):g}$, exceeding $1$",
        ]
        ex_zh = rf"$R^2 = 1 - \frac{{\mathrm{{SSE}}}}{{\mathrm{{SST}}}} = 1 - \frac{{{sse}}}{{{sst}}} = {r2:g}$；在一元回归中 $R^2 = r^2$，仅度量线性解释比例而不证明因果。"
        ex_en = rf"$R^2 = 1 - \mathrm{{SSE}}/\mathrm{{SST}} = {r2:g}$ measures explained variance proportion, never causation."
    else:
        r_corr = rng.choice([-0.8, -0.9, 0.7])
        r2 = round(r_corr * r_corr, 2)
        s_zh = rf"已知一元线性回归中样本相关系数 $r = {r_corr}$，则决定系数 $R^2 = \frac{{\mathrm{{SSR}}}}{{\mathrm{{SST}}}}$ 等于（及回归直线斜率符号）："
        s_en = rf"In simple linear regression with sample correlation $r = {r_corr}$, find $R^2 = \mathrm{{SSR}}/\mathrm{{SST}}$ and the sign of slope $\hat{{\beta}}_1$:"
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("up_reg_r2_causation_trap", "up_ols_reg_slope_denom", "up_reg_resid_dof_n2"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
