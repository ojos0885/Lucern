"""Ground a small class of zero limits in the existing pure-math worker.

Only an entire, unambiguous quotient qualifies. A solvable subexpression
inside a larger problem must not give that problem a verification badge.
"""

from __future__ import annotations

from collections.abc import Callable
from fractions import Fraction
import re
from typing import Any

_LIMIT = re.compile(
    r"(?:\\displaystyle\s*)?\\lim\s*_\s*\{\s*x\s*(?:\\to|\\rightarrow|→)\s*0\s*\}"
    r"\s*\\[dt]?frac\s*\{(?P<num>[^=$\n]{1,260})\}\s*"
    r"\{\s*x(?:\s*\^\s*(?:(?P<n>[1-8])|\{(?P<braced>[1-8])\}))?\s*\}"
)
_INTEGRAL = re.compile(
    r"\\int\s*_\s*(?:0|\{0\})\s*\^\s*(?:x|\{x\})\s*(?P<f>.+?)"
    r"(?:\\[,;!]|\s)*(?:\\(?:mathrm|text)\{d\}|(?<![A-Za-z\\])d)\s*t"
)


def _part_of_larger_problem(context: str, target: str) -> bool:
    """Inspect adjacent terms at this formula's delimiters, not later working."""
    before, _, after = context.partition(target)
    before = re.sub(r"(?:\${1,2}|\\\(|\\\[)\s*$", "", before).rstrip()
    after = re.sub(r"^\s*(?:\${1,2}|\\\)|\\\])", "", after).lstrip()
    return bool(
        re.search(r"[+*/^×÷−-]$|\\(?:times|cdot)$", before)
        or re.match(
            r"[=＝+*/^×÷−-]|\\(?:times|cdot)|的?(?:平方|立方|倒数)|"
            r"(?:和|及|与|以及|and\b)\s*(?:求|计算|find\b)?\s*(?:\$|\\\(|\\\[)",
            after,
            re.I,
        )
    )


def extract(
    segments: list[str],
    compile_expr: Callable[[str, set[str]], str | None],
    context: str = "",
) -> dict[str, Any] | None:
    limits = [part for part in segments if r"\lim" in part]
    if len(limits) != 1 or not (match := _LIMIT.fullmatch(limits[0])):
        return None
    if context and _part_of_larger_problem(context, limits[0]):
        return None
    numerator = match["num"].strip()
    integral = _INTEGRAL.fullmatch(numerator)
    arg = "t" if integral else "x"
    source = integral["f"].strip() if integral else numerator
    # Restrict the grammar to analytic inputs near zero. A pole, radical,
    # arbitrary power or logarithm of unknown sign needs domain analysis.
    if not source or len(source) > 160 or source.count("{") != source.count("}"):
        return None
    shape = re.sub(r"\\(?:sin|cos|exp|left|right|cdot|times)\b", "", source)
    shape = re.sub(rf"\\ln\s*\(\s*1\s*[+-]\s*\d{{0,3}}\s*{arg}\s*\)", arg, shape)
    if not re.fullmatch(rf"[0-9{arg}e+*()^{{}}\s-]+", shape):
        return None
    # Allow e^{x^2} but reject variable powers and stacked exponents before
    # delegating to the more general expression compiler.
    if (
        "**" in shape
        or re.search(r"(?<!e)\^(?!\{[1-8]\}|[1-8](?!\d))", shape)
        or re.search(r"\^(?:[a-z0-9]|\{[^{}]*\})\s*\^", shape)
    ):
        return None
    compiled = compile_expr(source, {arg})
    if not compiled:
        return None
    return {
        "kind": "power_limit",
        "expression": limits[0],
        "sympy_expr": compiled,
        "integral": bool(integral),
        "degree": int(match["n"] or match["braced"] or "1"),
    }


def script(spec: dict[str, Any], prefix: str) -> str:
    """Use only the AST compiler's expression. Never interpolate the original TeX."""
    var = "t" if spec["integral"] else "x"
    n = int(spec["degree"])
    # For the integral, compare f(x) / (n x^(n-1)) by FTC and L'Hôpital.
    # Independently integrate the leading term and require agreement.
    return f"""import sympy as sp
x = sp.Symbol('x', real=True)
t = sp.Symbol('t', real=True)
f = {spec["sympy_expr"]}
z = {var}
n = {n}
integral = {bool(spec["integral"])}
h = f
fac = 1
m = -1
for k in range(n + 2):
    a = sp.simplify(h.subs(z, 0) / fac)
    if a != 0:
        m = k
        break
    h = sp.diff(h, z)
    fac = fac * (k+1)
p = m+1 if integral else m
if m >= 0 and p >= n and a.is_real is True and a.is_finite is True:
    ratio = f / (n*z**(n-1)) if integral else f / z**n
    # At zero the default is a right-hand limit. Reflect the variable
    # to compute the left-hand limit as h approaches zero from above.
    left = sp.limit(ratio.subs(z, -z), z, 0)
    right = sp.limit(ratio, z, 0)
    c = sp.simplify(a/p) if integral else a
    check = c if n == p else sp.Integer(0)
    if left == right and right == check and check.is_finite is True:
        out = {{
            'kind':'power_limit', 'domain':'calculus', 'variable':'x',
            'integral':integral, 'denominator_power':n, 'numerator_order':p,
            'leading_term_latex':sp.latex(a*z**m),
            'numerator_term_latex':sp.latex(c*x**p),
            'derivative_zero_over_zero':n > 1 and p > 1,
            'left':str(left), 'right':str(right), 'value_latex':sp.latex(check),
        }}
        print({prefix!r} + repr(out))"""


def derivation(cv: dict[str, Any], en: bool, *, defer_value: bool = False) -> tuple[str, str]:
    """Explain the order of the numerator, including integration if present."""
    p, n = cv["numerator_order"], cv["denominator_power"]
    term, value = cv["numerator_term_latex"], cv["value_latex"]
    if cv["integral"]:
        lead = "$" + cv["leading_term_latex"] + "$"
        start = (
            f"The integrand starts with {lead}. Integration raises the power to {p} and divides the coefficient by {p}."
            if en
            else f"被积函数的首项为 {lead}。从 0 积到 $x$，次数增到 {p}，系数也要除以 {p}。"
        )
        start += (
            "\n\n"
            + rf"$$\int_0^x \left({cv['leading_term_latex']}\right)\,dt={term}$$"
            + "\n\n"
            + (
                f"The remaining terms integrate to $o(x^{{{p}}})$."
                if en
                else f"余项的积分是 $o(x^{{{p}}})$，不影响这一项的系数。"
            )
        )
    else:
        start = (
            f"After cancellation the numerator starts with ${term}$."
            if en
            else f"合并同类项后，分子的首项是 ${term}$。"
        )
    equation = rf"$$\lim_{{x\to0}}\frac{{{term}+o(x^{{{p}}})}}{{x^{{{n}}}}}={value}$$"
    comparison = (
        f"The numerator has order {p} and the denominator has order {n}."
        if en
        else f"分子是 {p} 阶，分母是 {n} 阶。"
    )
    if cv["derivative_zero_over_zero"]:
        tip = (
            "Substitution after one differentiation still gives $0/0$. Compare leading terms before evaluating."
            if en
            else "分子、分母各求导一次再代入，仍是 $0/0$ 型。先比较首项的次数，再看系数。"
        )
    else:
        tip = (
            "The initial $0/0$ is a form, not a value. Check the derivative of the denominator before taking the limit."
            if en
            else "起初的 $0/0$ 只说明直接代值不能确定极限。若选求导，先检查分母的导数。"
        )
    tip += (
        " For L’Hôpital’s rule both functions must be differentiable near zero, excluding zero, "
        "with nonzero denominator derivative there. Establish the derivative-ratio limit before concluding."
        if en
        else " 若用洛必达法则，须先确认分子、分母在零点的去心邻域内可导，分母的导数在那里不为零。"
        "先求出导数比的极限，再回推原极限。"
    )
    if defer_value:
        # The standard deck checks the quotient on the final board. Explain
        # how far to expand here without evaluating that quotient in advance.
        if cv["integral"]:
            target = (
                f"The denominator is $x^{{{n}}}$. Integration adds one power, so look for "
                f"the term of degree {n - 1} or lower in the integrand first."
                if en
                else f"分母是 $x^{{{n}}}$。积分会让次数加一，先看被积函数在 {n - 1} 次及以下有没有非零项。"
            )
        else:
            target = (
                f"The denominator is $x^{{{n}}}$. Collect like powers through degree {n} "
                "to see what survives division."
                if en
                else f"分母是 $x^{{{n}}}$。先把分子展开到 {n} 次，合并同次项，看看约分后还剩什么。"
            )
        return f"{target}\n\n{start}\n\n{comparison}", tip
    return f"{start}\n\n{comparison}\n\n{equation}", tip


# Reject direct contradictions of the checked quantity. Neither arbitrary
# prose nor additional examples receive a verification badge of their own.
_WRONG_FORM = re.compile(
    r"(?:此时|求导后|求导一次后|导数比|现在)(?:已|已经)?(?:不再是|不是|不属于|不再属于)"
    r"(?:0/0|零比零|\\[dt]?frac00)|"
    r"(?:not|nolonger)(?:of(?:the)?form)?0/0",
    re.I,
)
_STILL_ZERO_OVER_ZERO = re.compile(
    r"(?:(?:求导(?:一次)?后|导数比)[，,]?(?:仍然?|依然|还)(?:是|为|得到)|"
    r"after(?:differentiating(?:once)?|onedifferentiation),?(?:we)?still(?:get|have|gives?))"
    r"(?:0/0|零比零|\\[dt]?frac00)",
    re.I,
)
# A nonzero divisor alone does not justify applying L’Hôpital’s rule.
_WRONG_HOPITAL = re.compile(
    r"(?:分母(?:在[^。；，,导]{0,22})?(?:不(?:等于|为)|非|≠|\\neq?)(?:0|零)"
    r"|分母的?导数(?:在[^。；，,]{0,22}内)?(?:不存在|恒?(?:等于|为|=)(?:0|零)))"
    r"[，,]?(?:所以|因此|故|仍)?(?:即|就)?(?:可以|可|能)?(?:使用|应用|用)?洛[必比]达"
    r"|denominator(?:(?:is)?(?:nonzero|notzero|≠0)|derivative(?:iszero|=0|doesnotexist))"
    r"[,]?(?:so|thus|hence|therefore)"
    r"(?:we)?(?:can|may)?(?:apply|use)?l['’]?h[oô]pital",
    re.I,
)
_DISAGREE = re.compile(
    r"(?:^|[。；，,;]|所以|因此|故)(?:左(?:右|极限与右)极限(?:不相等|不同|不等)|"
    r"(?:the)?(?:one-sided|leftandright)limits(?:differ|areunequal))(?=$|[。；，,;.!！])",
    re.I,
)
_VALUE = re.compile(
    r"(?:原式(?:的极限)?|所求极限|最终(?:的)?(?:值|答案|结果|极限)|the(?:original)?limit"
    r"|(?:^|[。；，,;]|所以|因此|故)(?:[左右]极限|(?:the)?(?:left|right)(?:-?hand)?limit))"
    r"(?:就?是|为|等于|趋于|[=＝]|is|equals)"
    r"(?P<value>[-+]?(?:\\[dt]?frac\{[-+]?\d{1,8}\}\{\d{1,8}\}|\d{1,8}(?:[./]\d{1,8})?))"
    r"(?=$|[.。；;，,！!])",
    re.I,
)


def contradicts(text: str, values: dict[str, Any], target: str = "") -> bool:
    """Check a generated frame before publishing it to the lecture stream."""
    if values.get("kind") != "power_limit":
        return False
    compact = re.sub(r"[\s$*]", "", text).replace("−", "-")
    if _WRONG_HOPITAL.search(compact) or re.search(r"\\ne\^|≠\^|\\int_\{?0\}?\^\{?0\}?=0", compact):
        return True
    wrong_form = _WRONG_FORM if values["derivative_zero_over_zero"] else _STILL_ZERO_OVER_ZERO
    if wrong_form.search(compact.replace("{", "").replace("}", "")):
        return True
    if _DISAGREE.search(compact):
        return True
    if values["integral"] and r"\begin{cases}" in compact:
        # For an integrand of order m, divide x^(m+1) by x^n.
        for row in compact.split(r"\\"):
            if re.search(
                r"(?:^|\})0[,，]?&[,，]?n>[km]\+1|(?:\\infty|∞)[,，]?&[,，]?n<[km]\+1", row
            ):
                return True

    if target:
        expression = re.sub(r"[\s$*]", "", target).replace("−", "-")
        compact = compact.replace(expression + "=", "所求极限=")
    for match in _VALUE.finditer(compact):
        raw = re.sub(r"\\[dt]?frac\{([-+]?\d+)\}\{(\d+)\}", r"\1/\2", match["value"])
        try:
            if Fraction(raw) != Fraction(values["final_answer"]):
                return True
        except (ValueError, ZeroDivisionError):
            return True
    return False
