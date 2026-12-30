"""Ground a small class of zero limits in the existing pure-math worker.

Only an entire, unambiguous quotient qualifies. A solvable subexpression
inside a larger problem must not give that problem a verification badge.
"""

from __future__ import annotations

from collections.abc import Callable
from fractions import Fraction
import re
from typing import Any

from deeptutor.utils.latex.compact_commands import expand_compact_commands, restore_decoded_commands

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
    r"(?:此时|求导后|求导一次后|一次求导后|导数比|现在)[，,]?(?:已|已经)?(?:不再[是为]|不是|不属于|不再属于)"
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
# Only the punctured neighborhood matters. A zero derivative at x=0
# itself is allowed.
_NEAR_ZERO = r"(?:在[^。；，,]{0,12}(?:去心邻域|附近|邻域)(?:内|中)?)?(?:处处|都|恒)?"
_WRONG_HOPITAL = re.compile(
    r"(?:分母(?:在[^。；，,导]{0,22})?(?:不(?:等于|为)|非|≠|\\neq?)(?:0|零)"
    rf"|分母的?导数{_NEAR_ZERO}(?:不存在|(?:等于|是|为|=)(?:0|零))"
    rf"|分[子母]{_NEAR_ZERO}(?:不可导|无法求导))"
    r"[，,]?(?:所以|因此|故|则|但是?)?(?:我们)?(?:仍然?|依然)?(?:即|就)?(?:可以|可|能)?(?:直接)?"
    r"(?:使用|应用|用)?洛[必比]达(?!(?:法则)?[吗么呢?？])"
    r"|(?:(?<!derivativeofthe)(?<!derivativeof)denominator(?:is)?(?:nonzero|notzero|≠0)"
    r"|(?:denominatorderivative|derivativeof(?:the)?denominator)(?:iszero|=0|doesnotexist)"
    r"|(?:numerator|denominator)is(?:notdifferentiable|nondifferentiable))"
    r",?(?:so|thus|hence|therefore|then)(?:we)?(?:can|may)?(?:apply|use)?l['’]?h[oô]pital(?!(?:['’]srule)?[?？])",
    re.I,
)
# A conditional or a question about a possible limit is not a claim.
_CLAIM = r"(?:^|[。；，,;：:！!]|所以|因此|故|可得|得到|算得|代入得|可知|可见|thus|hence|therefore)"
_SUBJECT = (
    r"(?:本题的?|这里的?)?(?:原式(?:的极限)?|(?:原|所求|该)极限|最终的?(?:值|答案|结果|极限)|the(?:original)?limit"
    r"|(?:左(?:、?右(?:两侧)?|极限[和与、]右)|[左右]侧?)极限"
    r"|(?:both)?(?:the)?(?:(?:left|right)(?:-?hand)?limit|(?:one-sided|left-?andright(?:-?hand)?)limits))"
)
_COPULA = r"(?:(?:都|均|却)?(?:存在且)?(?:就?是|为|等于|趋于|[=＝])|is|are|equals?)"
_END = r"(?=$|[。；;，,！!（]|\.(?!\d))"
_NONFINITE = re.compile(
    _CLAIM
    + _SUBJECT
    + r"(?:(?:都|均|存在但|并)?(?:不相等|不同|不等|不存在|不收敛|发散(?:到[正负]?无穷大?)?)"
    r"|differ|are(?:unequal|different)|do(?:es)?(?:not|n['’]t)exist|diverges?"
    rf"|{_COPULA}(?:不存在|(?:[正负+-]|negative|positive)?(?:无穷大?|\\infty|∞|infinity)|infinite|undefined))"
    + _END,
    re.I,
)
_NUMBER = r"[-+]?(?:\\frac\{[-+]?\d{1,8}\}\{[-+]?\d{1,8}\}|\d{1,8}(?:[./]\d{1,8})?|\.\d{1,8}|零)|[零一二三四五六七八九]分之[零一二三四五六七八九]"
_VALUE = re.compile(
    _CLAIM
    + _SUBJECT
    + rf"(?:(?P<negated>不是|不为|不等于|≠|isnot|arenot|doesnotequal)|(?:分别)?{_COPULA})"
    rf"(?P<value>{_NUMBER})(?:(?:和|与|、|and|，|,)(?P<other>{_NUMBER}))?" + _END,
    re.I,
)


_LIMIT_DIGITS = str.maketrans("０１２３４５６７８９．／−－", "0123456789./--")


def _limit_form(text: str) -> str:
    text = expand_compact_commands(restore_decoded_commands(text))
    text = text.translate(_LIMIT_DIGITS)
    text = re.sub(r"\\(?:[,;:! ]|q?quad\b)", "", text)
    # Ignore Markdown emphasis, but never turn a product into a decimal.
    text = re.sub(r"(?<=\d)\s*\*+\s*(?=\d)", "×", text)
    text = re.sub(r"[\s$*]|\\[()[\]]|\\displaystyle", "", text)
    text = re.sub(r"\\boxed\{(-?(?:\\[dt]?frac\{[-+]?\d+\}\{\d+\}|[\d./]+))\}", r"\1", text)
    text = re.sub(r"\\[dt]frac", r"\\frac", text)
    text = re.sub(r"\\rightarrow|→", r"\\to", text)
    text = re.sub(r"\^\{([1-8])\}", r"^\1", text)
    # The worker verifies a finite, common value from both directions.
    # Compare the *entire* normalized target, never an unrelated example.
    return re.sub(r"(\\lim_\{x\\to0)\^?(?:\{[+-]\}|[+⁺⁻-])\}", r"\1}", text)


def _claim_form(text: str) -> str:
    # Preserve boundaries between list items and sentences before removing
    # spaces. A hypothetical does not assert either of its alternatives.
    text = re.sub(r"\.[ \t]+(?=[A-Za-z])", "。", text)
    text = re.sub(
        r"(^|[。；;！!?？])\s*(?:如果|若|假如|假设|if\b|suppose\b)"
        r"(?!\s*(?:分[子母]|(?:the\s+)?(?:numerator|denominator)))[^。；;！!?？]*",
        r"\1",
        text,
        flags=re.I,
    )
    text = re.sub(
        rf"(?:^|\n+)[ \t]*(?:[-*+>#]+[ \t]+)?(?={_SUBJECT}|(?:both|the|left|right)\b|\$+\\lim)",
        "。",
        text,
        flags=re.I,
    )
    compact = _limit_form(text)
    return re.sub(rf"(?:而|(?<=[0-9}}])and)(?={_SUBJECT})", "，", compact, flags=re.I)


def _limit_number(number: str) -> Fraction:
    if "分之" in number:
        digits = "零一二三四五六七八九"
        bottom, top = number.split("分之")
        return Fraction(digits.index(top), digits.index(bottom))
    fraction = re.fullmatch(r"([-+]?)\\frac\{([-+]?\d+)\}\{([-+]?\d+)\}", number)
    if fraction:
        sign = -1 if fraction[1] == "-" else 1
        return Fraction(sign * int(fraction[2]), int(fraction[3]))
    return Fraction(number.replace("零", "0"))


_DIRECT_QUESTION_TERMS = re.compile(
    r"请问?|直接|你|算出|求|计算|写出|整个|这道题|结果|几|分式|原式|这个|该|本题|所求|[左右]侧?极限|极限|等于|是多少|多少|的|值|为|是|趋于"
    r"|what|is|this|the|give|following|original|(?:left|right)(?:-?hand)?limit|limit|does|expression|quotient|approach|find|compute|evaluate|value|of"
    r"|[?？。：:，,.;；=＝]",
    re.I,
)


def contradicts_check(question: str, key: str, values: dict[str, Any], target: str) -> bool:
    """Check a scalar key only for a direct request for the verified quotient.

    A new example, a question about the numerator or an operation on the
    limit can all require a different key.
    """
    if values.get("kind") != "power_limit" or not target:
        return False
    expression = _limit_form(target)
    if not expression:
        return False
    before, match, after = _limit_form(question).partition(expression)
    if not match or _DIRECT_QUESTION_TERMS.sub("", before + after):
        return False
    key = re.sub(r"^(?:L|答案|结果|answer)[:：=]", "", _limit_form(key), flags=re.I)
    if re.fullmatch(
        r"(?:无极限|不收敛|发散|DNE|does(?:not|n['’]t)exist|diverges?)[.。]?", key, flags=re.I
    ):
        return True
    return contradicts("所求极限=" + key, values)


def contradicts(text: str, values: dict[str, Any], target: str = "") -> bool:
    """Check a generated frame before publishing it to the lecture stream."""
    if values.get("kind") != "power_limit":
        return False
    compact = _claim_form(text)
    if _WRONG_HOPITAL.search(compact) or re.search(r"\\ne\^|≠\^|\\int_\{?0\}?\^\{?0\}?=0", compact):
        return True
    wrong_form = _WRONG_FORM if values["derivative_zero_over_zero"] else _STILL_ZERO_OVER_ZERO
    plain = compact.replace("{", "").replace("}", "")
    for form in wrong_form.finditer(plain):
        if not re.match(r"型?[吗呢么?？]", plain[form.end() : form.end() + 2]):
            return True
    if values["integral"] and r"\begin{cases}" in compact:
        # For an integrand of order m, divide x^(m+1) by x^n.
        for row in compact.split(r"\\"):
            if re.search(
                r"(?:^|\})0[,，]?&[,，]?n>[km]\+1|(?:\\infty|∞)[,，]?&[,，]?n<[km]\+1", row
            ):
                return True

    if target:
        expression = _limit_form(target)
        compact = compact.replace(expression + "=", "所求极限=")
    if _NONFINITE.search(compact):
        return True
    for match in _VALUE.finditer(compact):
        for number in (match["value"], match["other"]):
            if not number:
                continue
            try:
                matches = _limit_number(number) == Fraction(values["final_answer"])
            except (ValueError, ZeroDivisionError):
                return True
            if match["negated"]:
                matches = not matches
            if not matches:
                return True
    return False
