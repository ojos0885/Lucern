"""Read a TeX group without consuming malformed or unterminated input."""

import re


def read_group(
    text: str, start: int, opening: str = "{", closing: str = "}"
) -> tuple[str, int] | None:
    if start >= len(text) or text[start] != opening:
        return None
    cursor = start + 1
    depth = 1
    braces = 0
    while cursor < len(text):
        char = text[cursor]
        if char == "\\":
            cursor += 2
            continue
        if opening != "{" and char == "{":
            braces += 1
        elif opening != "{" and char == "}" and braces:
            braces -= 1
        elif not braces and char == opening:
            depth += 1
        elif not braces and char == closing:
            depth -= 1
            if not depth:
                return text[start + 1 : cursor], cursor + 1
        cursor += 1
    return None


def skip_spaces(text: str, start: int) -> int:
    while start < len(text) and text[start].isspace():
        start += 1
    return start


_TEX_TOKEN = re.compile(r"\\(?:[a-zA-Z]+|.|$)|[{}^_]")


def incomplete_math_body(body: str) -> bool:
    """Check grouping and required operands, without evaluating the formula.

    Record group ends once so deeply nested fractions need no recursive scans.
    A group, a control sequence or a single literal can each supply one operand.
    """
    stack: list[tuple[str, int]] = []
    groups: dict[int, int] = {}
    operands: list[tuple[int, int]] = []
    for match in _TEX_TOKEN.finditer(body):
        token, pos = match[0], match.end()
        if token == "\\":
            return True
        if token in (r"\left", r"\right"):
            pos = skip_spaces(body, pos)
            if pos == len(body) or body[pos] not in r"\[]()<>|/.":
                return True
        if token in (r"\begin", r"\end"):
            name = read_group(body, skip_spaces(body, pos))
            if not name or not name[0].strip():
                return True
            if token == r"\begin":
                stack.append((r"\end" + name[0], match.start()))
            elif not stack or stack.pop()[0] != r"\end" + name[0]:
                return True
        elif token in ("{", r"\left"):
            stack.append(("}" if token == "{" else r"\right", match.start()))
        elif token in ("}", r"\right"):
            if not stack:
                return True
            expected, start = stack.pop()
            if expected != token:
                return True
            if token == "}":
                groups[start] = pos
        elif token in (r"\frac", r"\dfrac", r"\tfrac", r"\sqrt", "_", "^"):
            if token == r"\sqrt":
                pos = skip_spaces(body, pos)
                if body.startswith("[", pos):
                    index = read_group(body, pos, "[", "]")
                    if not index:
                        return True
                    pos = index[1]
            operands.append((pos, 2 if token.endswith("frac") else 1))
    if stack:
        return True
    for pos, count in operands:
        for _ in range(count):
            pos = skip_spaces(body, pos)
            if pos == len(body) or body[pos] in "}^_":
                return True
            if body[pos] == "{":
                if skip_spaces(body, pos + 1) == groups[pos] - 1:
                    return True
                pos = groups[pos]
            elif command := _TEX_TOKEN.match(body, pos):
                if command[0] in (r"\right", r"\end", r"\\"):
                    return True
                pos = command.end()
            else:
                pos += 1
    return False
