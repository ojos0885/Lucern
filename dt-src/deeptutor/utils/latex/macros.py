"""Normalize academic macros for consumers with a smaller LaTeX vocabulary."""

import re

from .balanced import read_group, skip_spaces
from .spec_loader import academic_spec

_COMMAND = re.compile(r"\\[A-Za-z]+")
_ENV = re.compile(r"\\(begin|end)\{([A-Za-z]+)\*?\}")


def normalize_extended_latex(tex: str) -> str:
    environments = academic_spec()["environments"]

    def rename(match):
        bound, name = match.groups()
        return "\\" + bound + "{" + environments[name] + "}" if name in environments else match[0]

    tex = _ENV.sub(rename, tex)
    return re.sub(r"\\(?:nonumber|notag)\b", "", tex.replace(r"\mbox{", r"\text{"))


def expand_macros(tex: str, *, max_depth: int = 16) -> str:
    spec = academic_spec()
    macros = spec["katex_macros"] | spec["extended_macros"]
    tex = normalize_extended_latex(tex)
    for _ in range(min(max_depth, 16)):
        out = []
        pos = 0
        for match in _COMMAND.finditer(tex):
            if match.start() < pos:
                continue
            template = macros.get(match[0])
            if template is None:
                continue
            cursor = match.end()
            args = []
            count = max((int(i) for i in re.findall(r"#([1-9])", template)), default=0)
            for _ in range(count):
                cursor = skip_spaces(tex, cursor)
                delimiters = {"{": "}", "(": ")", "[": "]"} if match[0] == r"\qty" else {"{": "}"}
                opening = tex[cursor : cursor + 1]
                if opening not in delimiters:
                    break
                group = read_group(tex, cursor, opening, delimiters[opening])
                if not group:
                    break
                value, cursor = group
                args.append(value)
                if match[0] == r"\qty" and opening == "[":
                    template = r"\left[#1\right]"
            if len(args) != count:
                continue
            out.extend(
                (
                    tex[pos : match.start()],
                    re.sub(r"#([1-9])", lambda m: args[int(m[1]) - 1], template),
                )
            )
            pos = cursor
        if not out:
            break
        expanded = "".join((*out, tex[pos:]))
        if expanded == tex or len(expanded) > max(65536, len(tex) * 4):
            break
        tex = expanded
    return tex
