"""Chinese MathSpeak rendering of the normalized Presentation MathML tree."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re

_LEXICON_PATH = Path(__file__).resolve().with_name("mathspeak_lexicon.json")


@lru_cache(maxsize=1)
def _load_zh_leaves() -> dict[str, str]:
    data = json.loads(_LEXICON_PATH.read_text(encoding="utf-8"))
    leaves: dict[str, str] = {
        "/": "除以",
        "(": "左括号",
        ")": "右括号",
        "[": "左方括号",
        "]": "右方括号",
        "!": "阶乘",
        "%": "百分号",
    }
    for section in ("unicode_operators", "greek", "functions"):
        for symbol, pair in data.get(section, {}).items():
            if isinstance(pair, list) and len(pair) >= 2:
                leaves[symbol] = str(pair[1])
    return leaves


_LEAVES = _load_zh_leaves()

_BIG_OPERATORS = {"∫", "∬", "∭", "∮", "∑", "∏"}
_BIG_OPERATOR_NAMES = {
    "∫": "积分",
    "∬": "二重积分",
    "∭": "三重积分",
    "∮": "闭合积分",
    "∑": "求和",
    "∏": "连乘",
}
_ORDINAL_ZH = {
    "2": "二阶",
    "3": "三阶",
    "4": "四阶",
    "n": "n 阶",
}


def _tag(node) -> str:
    return node.tag.rsplit("}", 1)[-1]


def _raw_text(node) -> str:
    return "".join(node.itertext()).strip()


def _visible_children(node) -> list:
    return [c for c in node if not c.tag.endswith("annotation")]


def _is_atomic_sqrt(node) -> bool:
    """Return True when <msqrt> wraps a single simple number/identifier like \\sqrt{2} or \\sqrt{x}."""
    kids = _visible_children(node)
    if len(kids) == 1 and _tag(kids[0]) == "mrow":
        kids = _visible_children(kids[0])
    if len(kids) == 1 and _tag(kids[0]) in {"mn", "mi"}:
        txt = (kids[0].text or "").strip()
        return len(txt) <= 4
    return False


def _extract_differential(node, symbol: str) -> tuple[str, str] | None:
    """Detect ``∂ f``, ``∂^2 u``, ``d y``, ``d^2 y`` inside a fraction side.

    Returns ``(order, target_expr)`` where ``order`` is ``""`` for first-order
    or e.g. ``"2"`` for higher order, or ``None`` if the node is not a differential.
    """
    kids = _visible_children(node)
    if len(kids) == 1 and _tag(kids[0]) == "mrow":
        kids = _visible_children(kids[0])
    if not kids:
        return None
    first = kids[0]
    first_tag = _tag(first)
    order = ""
    rest = kids[1:]

    if first_tag in {"mo", "mi"} and (first.text or "").strip() == symbol:
        pass
    elif first_tag == "msup":
        sup_kids = _visible_children(first)
        if len(sup_kids) == 2 and _raw_text(sup_kids[0]) == symbol:
            order = _raw_text(sup_kids[1])
        else:
            return None
    elif first_tag == "mi" and symbol == "d":
        # latex2mathml sometimes glues `dy` or `dx` into a single <mi>
        raw = (first.text or "").strip()
        if len(raw) == 2 and raw[0] == "d" and raw[1].isalpha() and not rest:
            return "", raw[1]
        return None
    else:
        return None

    # Ignore invisible function application / multiplication operators in rest
    filtered = [
        c
        for c in rest
        if not (_tag(c) == "mo" and (c.text or "").strip() in {"\u2061", "\u2062", ""})
    ]
    if not filtered:
        return order, ""
    # Denominator like ∂ x^2 has trailing power on variable; strip matching order
    if len(filtered) == 1 and _tag(filtered[0]) == "msup":
        sup_kids = _visible_children(filtered[0])
        if len(sup_kids) == 2:
            var_order = _raw_text(sup_kids[1])
            return (order or var_order), speak(sup_kids[0])
    return order, " ".join(speak(c) for c in filtered if speak(c))


def _speak_derivative_fraction(num_node, den_node) -> str | None:
    """Recognize ∂f/∂x, ∂^2 u/∂x^2, dy/dx, d^2 y/dx^2 in Chinese MathSpeak."""
    for sym, kind in (("∂", "偏导数"), ("d", "导数")):
        num_diff = _extract_differential(num_node, sym)
        den_diff = _extract_differential(den_node, sym)
        if num_diff is None or den_diff is None:
            continue
        num_order, target = num_diff
        den_order, var = den_diff
        if not var:
            continue
        order = num_order or den_order
        order_prefix = _ORDINAL_ZH.get(order, f"{order} 阶") if order else ""
        if target:
            return f"{target} 对 {var} 的{order_prefix}{kind}"
        return f"对 {var} 的{order_prefix}{kind}"
    return None


def _speak_mrow_clean(node) -> str:
    """Speak <mrow>, softening redundant '左括号 / 右括号' on function calls like f(x)."""
    kids = _visible_children(node)
    out: list[str] = []
    i = 0
    n = len(kids)
    while i < n:
        child = kids[i]
        # Pattern: <mi>f</mi> [<mo>&#x2061;</mo>] (<mo>(</mo> ... <mo>)</mo> or <mrow>(...)</mrow>)
        if _tag(child) == "mi" and i + 1 < n:
            fn_name = speak(child)
            nxt_idx = i + 1
            if _tag(kids[nxt_idx]) == "mo" and (kids[nxt_idx].text or "").strip() == "\u2061":
                nxt_idx += 1
            if nxt_idx < n:
                # Case A: direct '(' ... ')' siblings inside the same mrow
                if _tag(kids[nxt_idx]) == "mo" and (kids[nxt_idx].text or "").strip() == "(":
                    depth = 0
                    close_idx = -1
                    for j in range(nxt_idx, n):
                        if _tag(kids[j]) == "mo":
                            tok = (kids[j].text or "").strip()
                            if tok == "(":
                                depth += 1
                            elif tok == ")":
                                depth -= 1
                                if depth == 0:
                                    close_idx = j
                                    break
                    if close_idx != -1:
                        inner = " ".join(
                            speak(c) for c in kids[nxt_idx + 1 : close_idx] if speak(c)
                        )
                        out.append(f"{fn_name} {inner}".strip())
                        i = close_idx + 1
                        continue
                # Case B: wrapped <mrow>( ... )</mrow>
                if _tag(kids[nxt_idx]) == "mrow":
                    sub_kids = _visible_children(kids[nxt_idx])
                    if (
                        len(sub_kids) >= 2
                        and _tag(sub_kids[0]) == "mo"
                        and (sub_kids[0].text or "").strip() == "("
                        and _tag(sub_kids[-1]) == "mo"
                        and (sub_kids[-1].text or "").strip() == ")"
                    ):
                        inner = " ".join(speak(c) for c in sub_kids[1:-1] if speak(c))
                        out.append(f"{fn_name} {inner}".strip())
                        i = nxt_idx + 1
                        continue
        token = speak(child)
        if token:
            out.append(token)
        i += 1
    return " ".join(out)


def _speak_superscript(base: str, raw_exp: str, spoken_exp: str) -> str:
    clean_raw = raw_exp.replace(" ", "")
    if clean_raw in {"T", "⊤", "⊺"}:
        return f"{base} 的转置"
    if clean_raw in {"-1", "−1"} or spoken_exp in {"减 1", "减1"}:
        return f"{base} 的逆"
    if clean_raw in {"*", "†", "∗"}:
        return f"{base} 的共轭转置"
    if clean_raw in {"'", "′"} or spoken_exp == "一阶导数":
        return f"{base} 一阶导数"
    if clean_raw in {"''", "″"} or spoken_exp == "二阶导数":
        return f"{base} 二阶导数"
    if clean_raw in {"'''", "‴"} or spoken_exp == "三阶导数":
        return f"{base} 三阶导数"
    if clean_raw == "2" or spoken_exp == "2":
        return f"{base} 的平方"
    if clean_raw == "3" or spoken_exp == "3":
        return f"{base} 的立方"
    if clean_raw in {"°", "∘"} or spoken_exp == "度":
        return f"{base} 度"
    return f"{base} 的 {spoken_exp} 次方"


def _speak_accent_zh(base: str, raw_accent: str, spoken_accent: str) -> str | None:
    acc = raw_accent.strip()
    if acc in {"→", "\u20d7", "⃗", "⟶"} or spoken_accent == "趋于":
        return f"向量 {base}"
    if acc in {"^", "ˆ", "\u0302", "̂"}:
        return f"{base} 尖帽"
    if acc in {"¯", "ˉ", "‾", "-", "−", "\u0304", "̄"}:
        return f"{base} 均值"
    if acc in {"~", "˜", "∼", "\u0303", "̃"}:
        return f"{base} 波浪"
    if acc in {"˙", "·", ".", "\u0307"}:
        return f"{base} 时间导数"
    if acc in {"¨", "\u0308"}:
        return f"{base} 二阶时间导数"
    return None


def speak(node) -> str:
    tag = _tag(node)
    raw_kids = _visible_children(node)

    if tag in {"mi", "mo", "mn", "ms", "mtext"}:
        raw = (node.text or "").strip()
        if raw in {"\u2061", "\u2062"}:
            return ""
        return _LEAVES.get(raw, raw)
    if tag == "mspace":
        return " "
    if tag == "mrow":
        return _speak_mrow_clean(node)

    if tag == "mfrac":
        if len(raw_kids) >= 2:
            deriv = _speak_derivative_fraction(raw_kids[0], raw_kids[1])
            if deriv is not None:
                return deriv
        children = [speak(c) for c in raw_kids]
        num = children[0] if len(children) > 0 else ""
        den = children[1] if len(children) > 1 else ""
        if re.match(r"^0(?:\.0*)?(?:px|pt|em)?$", node.get("linethickness", "")):
            return f"从 {num} 中选 {den}"
        return f"{den} 分之 {num}"

    if tag == "msqrt":
        inner = " ".join(speak(c) for c in raw_kids if speak(c))
        if _is_atomic_sqrt(node):
            return f"根号 {inner}"
        return f"根号 {inner} 根号结束"

    if tag == "mroot":
        children = [speak(c) for c in raw_kids]
        base = children[0] if len(children) > 0 else ""
        deg = children[1] if len(children) > 1 else ""
        return f"{base} 的 {deg} 次方根"

    if tag in {"msub", "msup", "msubsup"}:
        children = [speak(c) for c in raw_kids]
        base_raw = _raw_text(raw_kids[0]) if raw_kids else ""
        base = children[0] if children else ""
        # Big operator limits (∫, ∑, ∏, ∬, ∭, ∮)
        if base_raw in _BIG_OPERATORS:
            op_name = _BIG_OPERATOR_NAMES.get(base_raw, base)
            if tag == "msubsup" and len(children) >= 3:
                return f"从 {children[1]} 到 {children[2]} 的 {op_name}"
            if tag == "msub" and len(children) >= 2:
                return f"下限 {children[1]} 的 {op_name}"
            if tag == "msup" and len(children) >= 2:
                return f"上限 {children[1]} 的 {op_name}"
        # Limit operator lim_{x->0}
        if base_raw == "lim" and tag == "msub" and len(children) >= 2:
            return f"当 {children[1]} 时的极限"
        if tag == "msub":
            sub = children[1] if len(children) > 1 else ""
            return f"{base} 下标 {sub}"
        if tag == "msup":
            raw_exp = _raw_text(raw_kids[1]) if len(raw_kids) > 1 else ""
            spoken_exp = children[1] if len(children) > 1 else ""
            return _speak_superscript(base, raw_exp, spoken_exp)
        # Normal mmsubsup (e.g., x_i^2)
        sub = children[1] if len(children) > 1 else ""
        raw_exp = _raw_text(raw_kids[2]) if len(raw_kids) > 2 else ""
        spoken_exp = children[2] if len(children) > 2 else ""
        return _speak_superscript(f"{base} 下标 {sub}", raw_exp, spoken_exp)

    if tag in {"mover", "munder", "munderover"}:
        children = [speak(c) for c in raw_kids]
        base_raw = _raw_text(raw_kids[0]) if raw_kids else ""
        base = children[0] if children else ""
        if tag == "mover" and len(raw_kids) >= 2:
            accent_raw = _raw_text(raw_kids[1])
            accent_spoken = children[1]
            accented = _speak_accent_zh(base, accent_raw, accent_spoken)
            if accented is not None:
                return accented
            return f"{base} 上限 {accent_spoken}"
        if base_raw in _BIG_OPERATORS:
            op_name = _BIG_OPERATOR_NAMES.get(base_raw, base)
            if tag == "munderover" and len(children) >= 3:
                return f"从 {children[1]} 到 {children[2]} 的 {op_name}"
            if tag == "munder" and len(children) >= 2:
                return f"下限 {children[1]} 的 {op_name}"
        if base_raw == "lim" and tag == "munder" and len(children) >= 2:
            return f"当 {children[1]} 时的极限"
        part1 = children[1] if len(children) > 1 else ""
        part2 = children[2] if len(children) > 2 else ""
        return (
            base
            + (" 上限 " if tag == "mover" else " 下限 ")
            + part1
            + (" 上限 " + part2 if tag == "munderover" else "")
        )

    if tag in {"mtable", "mtr"}:
        children = [speak(c) for c in raw_kids]
        if tag == "mtable":
            rows = [f"第 {idx + 1} 行：{row}" for idx, row in enumerate(children) if row]
            return "矩阵，" + "；".join(rows) + "，矩阵结束"
        return "，".join(c for c in children if c)

    if tag == "menclose":
        return "方框内 " + " ".join(speak(c) for c in raw_kids if speak(c))

    return " ".join(speak(c) for c in raw_kids if speak(c))
