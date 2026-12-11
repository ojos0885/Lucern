"""Read a TeX group without consuming malformed or unterminated input."""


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
