"""Private arithmetic evidence for a learner checking one linear division step."""

from collections.abc import Mapping, Sequence
from fractions import Fraction
import re

_NUMBER = r"[+-]?\d{1,12}(?:\.\d{1,8})?"
_STEP = re.compile(
    rf"(?P<a>{_NUMBER})?(?P<x>[a-zA-Z])\s*(?P<op><=|>=|[<>=≤≥]|\\(?:leq?|geq?)\b)"
    rf"\s*(?P<b>{_NUMBER})"
)
_FLIP = {">": "<", "<": ">", ">=": "<=", "<=": ">=", "=": "="}
_NORMAL = {"≤": "<=", "≥": ">=", r"\le": "<=", r"\leq": "<=", r"\ge": ">=", r"\geq": ">="}
# Accept only whole relations. Subexpressions, units and chained inequalities
# cannot be verified using this small rule.
_LEAD = re.compile(r"(?:[+\-*/^\\=<>×÷≥≤.±∓√(₀-₉²³]|\d)\s*$|[a-zA-Z_]\Z")
_END = re.compile(
    r"^\s*(?:\$|\\\))?\s*(?:$|[，。？！；,!?;:]|\.(?!\d)|[\u4e00-\u9fff]|\b(?:and|is|by|then|to|after|when|from)\b)",
    re.I,
)


def _relations(text: str):
    text = text.replace("−", "-")
    for m in _STEP.finditer(text):
        prefix = text[: m.start()].rstrip("$")
        if m["a"] and m["a"][0] in "+-" and re.search(r"(?:\b[a-zA-Z]|[)\]}])\s*$", prefix):
            continue
        suffix = text[m.end() :]
        if re.match(
            r"^\s*(?:\$|\\\))?\s*(?:米|厘|千|毫|克|元|秒|分|时|个|度|倍|万|亿|人|升|天|次)", suffix
        ):
            continue
        if _LEAD.search(prefix) or not _END.match(suffix):
            continue
        yield m["a"], m["x"], _NORMAL.get(m["op"], m["op"]), m["b"]


# An explicit pair such as 3(x-2)=9 -> x-2=3 can be checked without
# solving for x. Require exactly the same group, including variable case.
_GROUP_PAIR = re.compile(
    r"(?P<factor>[+-]?\d{1,9})\s*\(\s*(?P<var>[a-zA-Z])\s*"
    r"(?P<op>[-+])\s*(?P<n>\d{1,9})\s*\)\s*=\s*(?P<total>[+-]?\d{1,9})"
    r"\s*\$?\s*(?:[，,]\s*)?(?:到|成|(?:改写|改|化简|化|变|写|简化)(?:为|成|作)了?|"
    r"→|->|to|into|as)\s*\$?\s*"
    r"(?P=var)\s*(?P=op)\s*(?P=n)\s*=\s*(?P<value>[+-]?\d{1,9})"
    r"(?=\s*\$?\s*(?:$|[，。？！；,!?;:]|\.(?!\d)|对吗|对不对|这样|了[，。]))"
)


def _group_review(text: str, language: str) -> str:
    """Give the tutor a witness for this submission, never a corrected result."""
    if text.count("=") != 2 or "(" not in text:
        return ""
    normalized = text.replace("−", "-")
    pair = _GROUP_PAIR.search(normalized)
    if not pair:
        return ""
    prefix = normalized[: pair.start()].rstrip("$")
    # A leading sign can belong to a larger sum, e.g. v -3(x-2)=9.
    if _LEAD.search(prefix) or re.search(r"(?:\b[a-zA-Z]|[)\]}])\s*$", prefix):
        return ""
    a, total, proposed = (int(pair[k]) for k in ("factor", "total", "value"))
    if not a:
        return ""
    product = a * proposed

    def factor(n: int) -> str:
        return f"({n})" if n < 0 else str(n)

    witness = f"{factor(a)} × {factor(proposed)} = {product}"
    if language.startswith("zh"):
        result = "与原式相符" if product == total else f"与原式的 {total} 不符"
        return (
            f"教师核验（由你代回）：{witness}，{result}。"
            "学生只写了改写式，保留了括号整体。用这一个乘积说明判断，"
            "不推测中间算法，也不把验算归功于学生。"
        )
    result = "matches" if product == total else "is a mismatch with"
    return (
        f"Tutor check: {witness}. This {result} the original {total}. "
        "The learner kept the group intact. Use this product as your sole reason. "
        "Attribute the check to yourself and leave their unshown arithmetic open."
    )


def division_review(text: str, history: Sequence[Mapping], language: str) -> str:
    """Compare with one explicit user-authored source, never a model-generated claim."""
    group_evidence = _group_review(text, language)
    if group_evidence:
        return group_evidence
    current = list(_relations(text))
    if not current or len(current) > 2 or current[-1][0] is not None:
        return ""
    _, variable, op, rhs = current[-1]
    source = current[:-1]
    submitted = None
    if not source:
        for row in reversed(history[-6:]):
            if not isinstance(row, Mapping) or row.get("role") != "user":
                continue
            prev = row.get("content")
            if not isinstance(prev, str):
                break
            if prev.strip() == text.strip():
                continue
            prior = list(_relations(prev))
            if len(prior) <= 2 and all(r[1] == variable for r in prior):
                source = [r for r in prior if r[0] is not None]
                if (
                    len(prior) == 2
                    and prior[0][0] is not None
                    and prior[1][0] is None
                    and (prior[1][2] == "=") == (op == "=")
                ):
                    submitted = prior[1]
            break
    if len(source) != 1:
        return ""
    a, x, original_op, b = source[0]
    if a is None or x != variable or not Fraction(a) or (op == "=") != (original_op == "="):
        return ""
    coefficient = Fraction(a)
    valid_endpoint = Fraction(rhs) * coefficient == Fraction(b)
    valid_order = op == (_FLIP[original_op] if coefficient < 0 else original_op)
    zh = language.startswith("zh")
    if not (valid_endpoint and valid_order):
        issue = (
            ("除数的符号和商" if zh else "the signed divisor and quotient")
            if not valid_endpoint
            else ("不等号方向" if zh else "inequality direction")
        )
        return (
            f"学生这步还需检查{issue}。只指出这一点，不写出改正后的式子。"
            if zh
            else f"The revision still needs a check of {issue}. Flag just this, leaving the correction implicit."
        )
    # All operands, including the submitted result, belong to the learner.
    # Describe only observable edits. A correct value may have been there
    # all along. Notation changes such as <= to ≤ or 4 to 4.0 do not count.
    change_note = ""
    if submitted is not None:
        _, _, prior_op, prior_rhs = submitted
        if Fraction(prior_rhs) == Fraction(rhs):
            if prior_op != op:
                change_note = (
                    f"右侧的数 {rhs} 原来就对，这次只改了不等号。"
                    if zh
                    else f"Only the comparison sign changed. The correct value {rhs} is unchanged. "
                )
            else:
                change_note = "这步与上次相比没有变化。" if zh else "The step is unchanged. "
        elif prior_op == op:
            change_note = (
                "这次只改了右侧的数，关系符号保持不变。"
                if zh
                else "The learner kept the same comparison and changed only the value. "
            )
    fact = f"{b} ÷ ({a}) = {rhs}"
    if zh:
        return f"学生这一步正确。{change_note}内部核对依据为 {fact}，除数是 {a}。仅说明依据即可，算式若出现须保留每个正负号。"
    return f"The student's step is correct. {change_note}Private check: {fact}. The divisor is {a}. If shown, keep every sign."
