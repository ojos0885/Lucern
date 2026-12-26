"""Private arithmetic evidence for a learner checking one linear division step."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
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
    r"(?P<factor>[+-]?\d{1,9})\s*\(\s*(?P<coef>\d{0,9})\s*(?P<var>[a-zA-Z])\s*"
    r"(?P<op>[-+])\s*(?P<n>\d{1,9})\s*\)\s*=\s*(?P<total>[+-]?\d{1,9})"
    r"\s*\$?\s*(?:时?我?(?:在)?两边同时(?:减|加|乘|除以)了?\s*[+-]?\d{1,9}\s*)?"
    r"(?:[，,]\s*)?(?:到|成|(?:改写|改|化简|化|变|写|简化)(?:为|成|作)了?|"
    r"→|->|to|into|as|with)\s*\$?\s*"
    r"(?P=coef)\s*(?P=var)\s*(?P=op)\s*(?P=n)\s*=\s*(?P<value>[+-]?\d{1,9})"
    r"(?=\s*\$?\s*(?:$|[，。？！；,!?;:]|\.(?!\d)|对吗|对不对|这样|了[，。]))"
)


def _compact_math(text: str) -> str:
    math = text.replace("−", "-").replace(r"\times", "×").replace(r"\cdot", "×")
    return re.sub(r"[\s{}$]", "", math)


def _signed(n: int) -> str:
    return f"({n})" if n < 0 else str(n)


@dataclass(frozen=True)
class GroupStep:
    """A reversible check of the group, without solving for the unknown."""

    factor: int
    group: str
    total: int
    proposed: int

    @property
    def valid(self) -> bool:
        return self.factor * self.proposed == self.total

    @property
    def witness(self) -> str:
        return f"{_signed(self.factor)} × {_signed(self.proposed)} = {self.factor * self.proposed}"

    def guidance(self, language: str, *, review: bool) -> str:
        if language.startswith("zh"):
            result = "与原式相符" if self.valid else f"与原式的 {self.total} 不符"
            action = (
                "学生保留了括号整体。只用这一个乘积说明判断，不推测中间算法，也不把验算归功于学生。"
                if review
                else "只问学生把自己写的数乘回原系数能否还原右边。不要估大小、改写等式或说出乘积。"
            )
            return f"教师核验（由你代回）：{self.witness}，{result}。{action}"
        result = "matches" if self.valid else "is a mismatch with"
        action = (
            "The learner kept the group intact. Use this product as your sole reason. "
            "Attribute the check to yourself and leave their unshown arithmetic open."
            if review
            else "Ask whether multiplying their value back by the outer factor restores "
            "the right side. Give no estimate, rewritten equation or product."
        )
        return f"Tutor check: {self.witness}. This {result} the original {self.total}. {action}"

    def _unsafe_equation(self, body: str) -> bool:
        compact = _compact_math(body)
        # For a one-step hint keep only the learner's two versions of this group.
        eqs = re.findall(
            r"([+-]?\d{1,10}\()?\(?" + re.escape(self.group) + r"\)?=([+-]?\d{1,18})", compact
        )
        for a, b in eqs:
            if a:
                if (int(a[:-1]), int(b)) != (self.factor, self.total):
                    return True
            elif int(b) != self.proposed:
                return True
        products = re.findall(r"(-?\d{1,10})\)?[×*]\(?(-?\d{1,10})\)?=(-?\d{1,18})", compact)
        if any(int(a) * int(b) != int(c) for a, b, c in products):
            return True
        return bool(re.search(r"(?:÷|/|\\div)" + re.escape(_signed(self.factor)) + r"=", compact))

    def checked_reply(
        self,
        body: str,
        language: str,
        *,
        review: bool,
        incomplete: bool = False,
        encouragement: bool = False,
    ) -> str:
        """Replace a risky comparison, wrong check or disclosed correction before streaming."""
        if review and "\n\n" in body:
            lead = body.split("\n\n", 1)[0].rstrip()
            compact = _compact_math(lead)
            # Keep the actual tutor's words when its first paragraph already
            # gives the complete, verified reason.
            if (
                self.witness.replace(" ", "") in compact
                and re.search(r"(?<!\d)" + re.escape(str(self.total)) + r"(?!\d)", compact)
                and lead.endswith((".", "。", "!", "！"))
            ):
                body = lead
        estimate = re.search(
            r"大于|小于|比.{0,12}[大小高低多少]|[<>≈]|\b(?:larger|greater|smaller|bigger|less|more|higher|lower) than\b",
            body,
            re.I,
        )
        verdict = re.match(
            r"[\s*]*(?:这一步|这步|改写|等式|结果|that step is |this is )?"
            r"(?:(?P<bad>不对|不正确|不成立|有误|错了|no\b|incorrect\b|wrong\b|not (?:right|correct)\b)"
            r"|正确|对的|对了|成立|没错|yes\b|correct\b|right\b)",
            body,
            re.I,
        )
        contradiction = verdict and bool(verdict["bad"]) == self.valid
        # A verdict plus one reason is sufficient. A third instruction often
        # supplies the correction the learner explicitly reserved for themselves.
        continues = review and len(re.findall(r"[。？！]|[.!?](?=\s|$)", body)) > 2
        # One choice can be acknowledged even for a wrong submission: both
        # equations preserved the exact same group.
        missing_credit = (
            review
            and encouragement
            and not re.search(
                r"(?:整体|保留|括号).{0,24}(?:对|好|正确|稳妥)|(?:对|好|正确).{0,16}(?:整体|保留|括号)|"
                r"\b(?:kept|preserved|treated|left|handled)\b.{0,32}\b(?:group|bracket|parentheses|together|intact|unit)\b|"
                r"\byou (?:correctly |rightly )?(?:divided|scaled) both sides\b",
                body,
                re.I,
            )
        )
        if not (
            incomplete
            or estimate
            or contradiction
            or continues
            or missing_credit
            or self._unsafe_equation(body)
        ):
            return body
        if review and encouragement:
            if language.startswith("zh"):
                credit = f"你把 ${self.group}$ 整体保留下来，这点做对了。"
                if self.valid:
                    return credit + f"乘回去得 {self.witness}，正好还原原式右边的数。"
                return credit + f"再看右边，乘回去得 {self.witness}，和原来的 {self.total} 对不上。"
            credit = f"You kept the group ${self.group}$ intact, which was a good choice. "
            if self.valid:
                return credit + f"Your step checks out because {self.witness}."
            return (
                credit
                + f"The numbers still need a check because {self.witness}, while the original right side is {self.total}."
            )
        if language.startswith("zh"):
            if not review:
                return f"把你写的 {self.proposed} 乘回 {_signed(self.factor)}，能得到原式右边的 {self.total} 吗？"
            if self.valid:
                return f"这一步正确。乘回去核对，{self.witness}，与原式右边相等。"
            return f"你保留了括号整体。乘回去核对，{self.witness}，与原式右边的 {self.total} 不符。"
        if not review:
            return f"If you multiply your {self.proposed} by {_signed(self.factor)}, do you get the original {self.total}?"
        if self.valid:
            return f"Correct. You kept the group intact, and multiplying back gives {self.witness}."
        return f"You kept the group intact. Multiplying back gives {self.witness}, which differs from the original {self.total}."


def grouped_step(text: str) -> GroupStep | None:
    if text.count("=") != 2 or "(" not in text:
        return None
    normalized = text.replace("−", "-")
    pair = _GROUP_PAIR.search(normalized)
    if not pair:
        return None
    prefix = normalized[: pair.start()].rstrip("$")
    # A leading sign can belong to a larger sum, e.g. v -3(x-2)=9.
    if _LEAD.search(prefix) or re.search(r"(?:\b[a-zA-Z]|[)\]}])\s*$", prefix):
        return None
    a, total, proposed = (int(pair[k]) for k in ("factor", "total", "value"))
    if not a or int(pair["coef"] or 1) == 0:
        return None
    group = "".join(pair[k] for k in ("coef", "var", "op", "n"))
    return GroupStep(a, group, total, proposed)


def group_hint(text: str, language: str) -> str:
    group = grouped_step(text)
    return group.guidance(language, review=False) if group else ""


def division_review(text: str, history: Sequence[Mapping], language: str) -> str:
    """Compare with one explicit user-authored source, never a model-generated claim."""
    group = grouped_step(text)
    if group:
        return group.guidance(language, review=True)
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
