"""A bounded check of numeric equalities, not a general mathematical oracle.

Only explicit math expressions in reference answers/explanations are checked.
Symbolic statements, domains, premises and prose still need content review.
No generated text is evaluated as Python code.
"""

from __future__ import annotations

import ast
from fractions import Fraction
import re

_MATH = re.compile(r"\$\$(.*?)\$\$|(?<!\\)\$(?!\$)(.*?)(?<!\\)\$", re.S)
_FALSE_EXAMPLE = re.compile(
    r"(?:incorrect|wrong|false|counterexample|contradiction|错误|误写|误算|反例|矛盾|不成立|并非)\s*[:：]?\s*$",
    re.I,
)
_FALSE_EXAMPLE_AFTER = re.compile(
    r"^\s*[,，;；:]?\s*(?:(?:is|which is)\s+(?:false|incorrect)|(?:是|为)?(?:错误|矛盾|不成立))",
    re.I,
)


def _number(expression: str) -> Fraction | None:
    text = expression.strip().replace("−", "-")
    for command in (r"\left", r"\right", r"\,", r"\!", r"\;"):
        text = text.replace(command, "")
    text = text.replace(r"\times", "*").replace(r"\cdot", "*").replace(r"\div", "/")
    for _ in range(6):
        replaced = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"((\1)/(\2))", text)
        if replaced == text:
            break
        text = replaced
    text = text.replace("^", "**").strip()
    if not text or len(text) > 160 or not re.fullmatch(r"[0-9\s.()+*/-]+", text):
        return None
    try:
        tree = ast.parse(text, mode="eval")
        if sum(1 for _ in ast.walk(tree)) > 64:
            return None

        def calculate(node):
            if isinstance(node, ast.Constant) and type(node.value) in (int, float):
                # ast.Constant already rounded decimal tokens to float.
                # Read the original token to keep the check exact.
                value = Fraction(ast.get_source_segment(text, node))
            elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
                value = calculate(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
            elif isinstance(node, ast.BinOp):
                a, b = calculate(node.left), calculate(node.right)
                if isinstance(node.op, ast.Add):
                    value = a + b
                elif isinstance(node.op, ast.Sub):
                    value = a - b
                elif isinstance(node.op, ast.Mult):
                    value = a * b
                elif isinstance(node.op, ast.Div):
                    value = a / b
                elif isinstance(node.op, ast.Pow) and b.denominator == 1 and abs(b) <= 12:
                    if a == 0 and b <= 0:
                        raise ValueError("Undefined or ambiguous power")
                    value = a ** int(b)
                else:
                    raise ValueError("Unsupported arithmetic")
            else:
                raise ValueError("Unsupported syntax")
            if abs(value.numerator).bit_length() > 256 or value.denominator.bit_length() > 256:
                raise ValueError("Arithmetic exceeds check budget")
            return value

        return calculate(tree.body)
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, RecursionError):
        return None


def numeric_identity_issues(payload: dict) -> list[str]:
    """Find provably false numeric identities; never inspect distractor options.

    An immediately labelled false example is allowed. An unlabelled false
    identity in a reference answer must be repaired or kept from publication.
    A clean result means only that this small check found no contradiction.
    """
    issues = []
    for field in ("correct_answer", "explanation"):
        text = str(payload.get(field) or "")[:64000]
        for match in _MATH.finditer(text):
            prefix = text[max(0, match.start() - 100) : match.start()]
            if _FALSE_EXAMPLE.search(prefix):
                continue
            if _FALSE_EXAMPLE_AFTER.search(text[match.end() : match.end() + 80]):
                continue
            expression = match.group(1) if match.group(1) is not None else match.group(2)
            parts = expression.split("=")
            for left, right in zip(parts, parts[1:]):
                a, b = _number(left), _number(right)
                if a is not None and b is not None and a != b:
                    issues.append(
                        f"numeric_identity_mismatch:{field}:{left.strip()}={right.strip()} ({a} != {b})"
                    )
                    if len(issues) == 8:
                        return issues
    return issues
