"""Deterministic Chinese/mathematics tokens; no dictionaries or downloads."""

from __future__ import annotations

import re
import unicodedata

TOKENIZER_POLICY = "cjk-math-v1"
TOKENIZER_SPEC = {
    "policy": TOKENIZER_POLICY,
    "normalization": "NFKC",
    "cjk_ngrams": [2, 3],
    "cjk_unigram_frequency": "once_per_document",
    "english": "casefold_without_stemming",
    "single_latin_and_greek": "retained",
    "math_function_expressions": "normalized_preserving_argument_operators",
    "standalone_punctuation": "excluded",
}

_CJK = "\\u3400-\\u4dbf\\u4e00-\\u9fff\\U00020000-\\U0002fa1f"
_PARTS = re.compile(rf"\\[A-Za-z]+|[{_CJK}]+|[A-Za-z]+|[0-9]+(?:\.[0-9]+)*|[\u0370-\u03ff]|[∑∏∫∞√]")
_CJK_WORD = re.compile(rf"[{_CJK}]+")
_CHAPTER_REFERENCE = re.compile(r"第\s*([0-9]+(?:\.[0-9]+)*)\s*(章|节)")
_EXERCISE_REFERENCE = re.compile(r"(?:习题|例题|例)\s*([0-9]+(?:\.[0-9]+)*)")
_FORMAT = {
    "left",
    "right",
    "big",
    "Big",
    "bigg",
    "Bigg",
    "displaystyle",
    "textstyle",
    "scriptstyle",
    "scriptscriptstyle",
    "mathrm",
    "mathbf",
    "mathit",
    "operatorname",
    "begin",
    "end",
    "tag",
    "quad",
    "qquad",
    "limits",
    "nolimits",
    "mid",
    "vert",
}
_GREEK = dict(
    zip(
        (
            "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau upsilon phi chi psi omega"
        ).split(),
        "αβγδεζηθικλμνξοπρστυφχψω",
    )
)
_GREEK.update({name.capitalize(): value.upper() for name, value in tuple(_GREEK.items())})
_GREEK.update(varepsilon="ε", vartheta="θ", varphi="φ", varPhi="Φ", varrho="ρ", varsigma="σ")
_MATH = {"∑": "sum", "∏": "prod", "∫": "int", "∞": "infty", "√": "sqrt"}
_TERM_BOUNDARY = re.compile(r"[\W_]+|什么是|是什么|(?<=\w)[与和或](?=\w)")
_FUNCTION = re.compile(
    r"(?<![A-Za-z\u0370-\u03ff])([A-Za-z\u0370-\u03ff][A-Za-z\u0370-\u03ff0-9_]*)"
    r"\s*[({]([A-Za-z\u0370-\u03ff0-9_\s|,+*^=<>./!−-]{1,80})[)}]"
)


def tokenize_lexical(text: str) -> list[str]:
    """Use one policy for corpus and query, including short mathematical queries."""
    normalized = unicodedata.normalize("NFKC", str(text))
    tokens: list[str] = []
    unigrams: set[str] = set()
    for match in _PARTS.finditer(normalized):
        value = match.group()
        if _CJK_WORD.fullmatch(value):
            for character in value:
                if character not in unigrams:
                    tokens.append("c1:" + character)
                    unigrams.add(character)
            for size in (2, 3):
                tokens.extend(
                    f"c{size}:" + value[i : i + size] for i in range(len(value) - size + 1)
                )
        elif value.startswith("\\"):
            command = value[1:]
            if command in _GREEK:
                tokens.append("sym:" + _GREEK[command])
            elif command not in _FORMAT:
                tokens.append("math:" + command)
        elif value in _MATH:
            tokens.append("math:" + _MATH[value])
        elif value[0].isdigit():
            tokens.append("num:" + value)
        elif len(value) == 1:
            tokens.append("sym:" + value)
        else:
            tokens.append("word:" + value.casefold())

    canonical = normalized.replace("\\mid", "|").replace("\\vert", "|")
    canonical = canonical.replace("\\left", "").replace("\\right", "")
    canonical = canonical.replace("\\{", "{").replace("\\}", "}")
    if "\\" in canonical:
        for command, symbol in _GREEK.items():
            canonical = re.sub(r"\\" + command + r"\b", lambda unused, value=symbol: value, canonical)
    for match in _FUNCTION.finditer(canonical):
        body = re.sub(r"\s+", "", match[2]).replace("−", "-")
        if body:
            tokens.append(f"expr:{match[1]}({body})")
    for match in _CHAPTER_REFERENCE.finditer(normalized):
        tokens.append("reference:" + match[2] + ":" + match[1])
    for match in _EXERCISE_REFERENCE.finditer(normalized):
        tokens.append("reference:exercise:" + match[1])
    return tokens


def lexical_query_tokens(query: str) -> list[str]:
    """Use indexed phrases for multi-character words; keep intentional single terms."""
    tokens = tokenize_lexical(query)
    aliases = dict.fromkeys(
        _GREEK[token[5:]] for token in tokens if token.startswith("word:") and token[5:] in _GREEK
    )
    tokens.extend("sym:" + symbol for symbol in aliases)
    if not any(token.startswith("c2:") for token in tokens):
        return tokens
    isolated = {part for part in _TERM_BOUNDARY.split(query) if len(part) == 1}
    in_phrases = {char for token in tokens if token.startswith("c2:") for char in token[3:]}
    return [
        token
        for token in tokens
        if not token.startswith("c1:") or token[3:] not in in_phrases or token[3:] in isolated
    ]
