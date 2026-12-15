"""Fallback parser for DeepSeek's text-format ("DSML") tool calls.

Some DeepSeek deployments (notably local/source setups whose OpenAI-compatible
endpoint doesn't advertise native function calling) emit tool calls as markup in
the assistant *content* channel instead of as structured ``delta.tool_calls``.
The markup mirrors the ``invoke`` / ``parameter`` dialect but wraps each tag in
DeepSeek's fullwidth special-token bars, e.g.::

    <｜｜DSML｜｜tool_calls>
      <｜｜DSML｜｜invoke name="exec">
        <｜｜DSML｜｜parameter name="code" string="true">print("...")</｜｜DSML｜｜parameter>
        <｜｜DSML｜｜parameter name="language" string="true">python</｜｜DSML｜｜parameter>
      </｜｜DSML｜｜invoke>
    </｜｜DSML｜｜tool_calls>

Left unparsed, this markup streams to the user as the final answer and the tool
never runs (issue #666). :func:`extract_dsml_tool_calls` turns the markup back
into structured tool calls so the normal dispatch path executes them.

The streaming lexer distinguishes top-level actions from quoted, code and
reasoning regions. Only recognized protocol tags can open an action.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
import json
import re
from typing import Any

from deeptutor.runtime.agentic.think_stream import THINK_CLOSE_RE, THINK_OPEN_RE

# A real text tool-call tag (not prose that merely mentions "tool_calls"):
# - DeepSeek DSML (`<...DSML...>` / `<...invoke name="...">`)
# - Qwen2.5/Qwen3/Hermes (`<tool_call>...</tool_call>`)
# - Llama 3.x (`<function=tool_name>...</function>`)
DSML_SIGNAL_RE = re.compile(
    r"<[^>]*DSML[^>]*>|<[^>]*?invoke\s+name\s*=\s*\"|<tool_call\b[^>]*>|<function=[A-Za-z_][A-Za-z0-9_.:-]*",
    re.IGNORECASE,
)

_INVOKE_RE = re.compile(
    r"<[^>]*?invoke\s+name\s*=\s*\"(?P<name>[^\"]+)\"[^>]*>(?P<body>.*?)</[^>]*?invoke\s*>",
    re.IGNORECASE | re.DOTALL,
)
_QWEN_TOOL_CALL_RE = re.compile(
    r"<tool_call\b[^>]*>(?P<body>.*?)</tool_call\s*>",
    re.IGNORECASE | re.DOTALL,
)
_LLAMA_FUNC_RE = re.compile(
    r"<function=(?P<name>[A-Za-z_][A-Za-z0-9_.:-]*)(?:\s*,\s*(?P<inline>[^>]*))?\s*>(?P<body>.*?)</function\s*>",
    re.IGNORECASE | re.DOTALL,
)
_PARAM_RE = re.compile(
    r"<[^>]*?parameter\s+name\s*=\s*\"(?P<pname>[^\"]+)\"(?P<attrs>[^>]*)>(?P<pval>.*?)</[^>]*?parameter\s*>",
    re.IGNORECASE | re.DOTALL,
)
_QWEN_OPEN_TAG_RE = re.compile(r"<tool_call\b[^>]*>", re.IGNORECASE)
_QWEN_CLOSE_TAG_RE = re.compile(r"</tool_call\s*>", re.IGNORECASE)
_LLAMA_OPEN_TAG_RE = re.compile(r"<function=[A-Za-z_][A-Za-z0-9_.:-]*[^>]*>", re.IGNORECASE)
_LLAMA_CLOSE_TAG_RE = re.compile(r"</function\s*>", re.IGNORECASE)

# Token boundaries must not depend on the provider's chunk sizes. Hold only
# unfinished angle tags and delimiter runs, plus the current action payload.
_PAIRS = {"“": "”", "‘": "’", "「": "」", "『": "』", '"': '"', "'": "'"}
_TOKENS = re.compile(r"""<[^<>\n]{0,512}>?|`+|~+|[^\n<`~>“”‘’「」『』"']+|.""", re.S)
_DSML_PREFIX = r"\s*[｜|]+\s*DSML\s*[｜|]+\s*"
_PREFIX = rf"(?:{_DSML_PREFIX})?"
_DSML_TAG_PREFIX_RE = re.compile(rf"<{_DSML_PREFIX}", re.I)
_WRAPPER = re.compile(
    rf"<\s*(/?)(?:{_DSML_PREFIX}(?:(?:tool|function)_)?calls|tool_calls)\s*>",
    re.I,
)
_INVOKE = re.compile(rf'<{_PREFIX}invoke\s+name\s*=\s*"([^"]+)"[^>]*>', re.I)
_INVOKE_END = re.compile(rf"<\s*/{_PREFIX}invoke\s*>", re.I)
_PARAM_OPEN = re.compile(rf"<{_PREFIX}parameter\b[^>]*>", re.I)
_PARAM_END = re.compile(rf"<\s*/{_PREFIX}parameter\s*>", re.I)
_QUOTE = re.compile(r"<(/?)(?:blockquote|q|pre|code|example)\b[^>]*>", re.I)


class DSMLStreamFilter:
    """One incremental lexer for display and dispatch. Payloads are opaque."""

    def __init__(
        self, tool_schemas: Iterable[dict[str, Any]] | None = None, *,
        enabled: bool = True, suppress_invalid: bool = False,
    ) -> None:
        self._enabled = enabled
        self._suppress_invalid = suppress_invalid
        self._schemas = _parameter_schemas(tool_schemas)
        self._tail = ""
        self._fence = ""
        self._closing_fence = False
        self._inline = ""
        self._quoted_line = False
        self._quote_depth = 0
        self._quote_end = ""
        self._thinking = 0
        self._line_start = True
        self._space = False
        self._previous = ""
        self._adjacent = False
        self._wrapper = ""
        self._wrapped_call = False
        self._pending: list[str] = []
        self._end: re.Pattern[str] | None = None
        self._offset = self._start = 0
        self._in_string = self._escaped = self._in_parameter = False
        self.spans: list[tuple[int, int]] = []
        self.calls: list[dict[str, Any]] = []
        self.invalid_arguments = False

    def _ends_action(self, token: str) -> bool:
        """A tag inside a JSON string or an invoke parameter is data."""
        assert self._end is not None
        if self._end is _INVOKE_END:
            if self._in_parameter:
                self._in_parameter = not _PARAM_END.fullmatch(token)
                return False
            self._in_parameter = bool(_PARAM_OPEN.fullmatch(token))
        elif self._in_string or '"' in token:
            # The lexer can split an escape pair or group several quotes
            # inside a literal angle tag. Carry both bits across chunks.
            for char in token:
                if self._escaped:
                    self._escaped = False
                elif char == "\\" and self._in_string:
                    self._escaped = True
                elif char == '"':
                    self._in_string = not self._in_string
            return False
        return bool(self._end.fullmatch(token))

    def _literal(self, token: str) -> str:
        if token == "\n":
            if self._closing_fence:
                self._fence = ""
            self._closing_fence = self._quoted_line = False
            self._line_start = True
        elif token.strip():
            self._line_start = False
            self._previous = token.rstrip()[-1]
            self._adjacent = False
        self._space = token[-1:].isspace()
        return token

    def _consume(self, token: str) -> str:
        self._offset += len(token)
        if self._end is not None:
            self._pending.append(token)
            if not self._ends_action(token):
                return ""
            block = "".join(self._pending)
            self._pending.clear()
            self._end = None
            # One forward scan across dialects. An open span owns its
            # entire payload, so nested markers cannot reserve an ID.
            overlap = self.spans and self._start < self.spans[-1][1]
            call = None if overlap else _parse_action(block, self._schemas, len(self.calls))
            if call is None:
                self.invalid_arguments = True
                return "" if self._suppress_invalid else self._literal(block)
            self.spans.append((self._start, self._offset))
            self.calls.append(call)
            self._adjacent = True
            self._line_start = False
            return ""

        if self._thinking:
            if THINK_OPEN_RE.fullmatch(token):
                self._thinking += 1
            elif THINK_CLOSE_RE.fullmatch(token):
                self._thinking -= 1
                self._literal(token)
                self._adjacent = True
                return token
            return self._literal(token)
        if self._fence:
            if token.strip():
                self._closing_fence = self._line_start and token.startswith(self._fence)
            return self._literal(token)
        if self._inline:
            if token == self._inline:
                self._inline = ""
            return self._literal(token)
        if self._quoted_line or (self._line_start and token == ">"):
            self._quoted_line = True
            return self._literal(token)
        if self._quote_end:
            if token == self._quote_end:
                self._quote_end = ""
            return self._literal(token)
        if quote := _QUOTE.fullmatch(token):
            self._quote_depth = max(0, self._quote_depth + (-1 if quote[1] else 1))
            return self._literal(token)
        if self._quote_depth:
            return self._literal(token)
        if token in _PAIRS and (
            token not in {"'", '"'} or self._line_start or self._space or self._previous in ":："
        ):
            self._quote_end = _PAIRS[token]
        elif THINK_OPEN_RE.fullmatch(token):
            self._thinking = 1
        elif THINK_CLOSE_RE.fullmatch(token):
            self._literal(token)
            self._adjacent = True
            return token
        elif self._line_start and len(token) >= 3 and token[0] in "`~":
            self._fence = token
        elif token.startswith("`"):
            self._inline = token

        if not self._enabled:
            return self._literal(token)
        wrapper = _WRAPPER.fullmatch(token)
        if wrapper and wrapper[1] and self._wrapped_call:
            self._wrapped_call = False
            self._adjacent = True
            return ""
        # A complete action may follow narration or a previous action. A
        # space inside a prose example alone is not a protocol boundary.
        # CJK terminal punctuation (。！？) never inserts a space before the
        # following token, and explicit DSML-bar tags (<｜DSML｜...>) are
        # unambiguous protocol boundaries outside protected quote/code regions.
        has_dsml_bar = bool(_DSML_TAG_PREFIX_RE.match(token))
        after_sentence = (
            (self._space and self._previous in ".!?。！？")
            or self._previous in "。！？"
        )
        not_after_quote_or_tag = self._previous not in "\"'“‘「『:：>"
        envelope = wrapper and (self._space or has_dsml_bar) and not_after_quote_or_tag
        dsml_boundary = has_dsml_bar and not_after_quote_or_tag
        if self._line_start or self._adjacent or after_sentence or envelope or dsml_boundary:
            if wrapper and not wrapper[1]:
                self._wrapper = token
                self._wrapped_call = False
                self._adjacent = True
                return ""
            if _INVOKE.fullmatch(token):
                self._end = _INVOKE_END
            elif _QWEN_OPEN_TAG_RE.fullmatch(token):
                self._end = _QWEN_CLOSE_TAG_RE
            elif _LLAMA_OPEN_TAG_RE.fullmatch(token):
                self._end = _LLAMA_CLOSE_TAG_RE
            if self._end is not None:
                self._start = self._offset - len(token)
                self._in_string = self._escaped = self._in_parameter = False
                self._pending = [token]
                return ""
        return self._literal(token)

    def scan(self, chunk: str, *, final: bool = False) -> Iterator[tuple[str, bool]]:
        """Yield filtered text, marking literal think tags inside examples."""
        data, self._tail = self._tail + chunk, ""
        visible = []
        for match in _TOKENS.finditer(data):
            token = match[0]
            if not final and match.end() == len(data) and (
                token[0] in "`~" or (
                    token.startswith("<") and not token.endswith(">") and len(token) <= 512
                )
            ):
                self._tail = token
                break
            before = len(self.calls)
            literal_tag = (
                (self._fence or self._inline or self._quoted_line or self._quote_depth
                 or self._quote_end)
                and (THINK_OPEN_RE.fullmatch(token) or THINK_CLOSE_RE.fullmatch(token))
            )
            output = self._consume(token)
            if self._wrapper:
                if len(self.calls) > before:
                    self._wrapped_call = True
                    self._wrapper = ""
                elif output.strip():
                    output = self._wrapper + output
                    self._wrapper = ""
                else:
                    self._wrapper += output
                    continue
            if literal_tag:
                if visible:
                    yield "".join(visible), False
                    visible.clear()
                yield output, True
            elif output:
                visible.append(output)
        if final:
            if self._end is not None:
                self.invalid_arguments = True
            if not (self._suppress_invalid and self.invalid_arguments):
                visible.append(self._wrapper + "".join(self._pending))
            self._wrapper = ""
            self._pending.clear()
            self._end = None
        if visible:
            yield "".join(visible), False

    def feed(self, chunk: str) -> str:
        return "".join(text for text, _ in self.scan(chunk))

    def flush(self) -> str:
        return "".join(text for text, _ in self.scan("", final=True))


def _looks_like_string(attrs: str) -> bool:
    normalized = attrs.replace("'", '"')
    return 'string="true"' in normalized.lower()


def _schema_types(schema: dict[str, Any] | None) -> set[str]:
    if not isinstance(schema, dict):
        return set()
    value = schema.get("type")
    if isinstance(value, str):
        types = {value}
    elif isinstance(value, list):
        types = {item for item in value if isinstance(item, str)}
    else:
        types = set()
    if "properties" in schema:
        types.add("object")
    if "items" in schema:
        types.add("array")
    for keyword in ("anyOf", "oneOf", "allOf"):
        alternatives = schema.get(keyword)
        if isinstance(alternatives, list):
            for alternative in alternatives:
                types.update(_schema_types(alternative))
    return {str(item) for item in types}


def _coerce_param_value(
    raw: str,
    attrs: str,
    schema: dict[str, Any] | None = None,
) -> Any:
    stripped = raw.strip()
    schema_types = _schema_types(schema)
    expects_container = bool(schema_types & {"array", "object"})
    explicitly_string = schema_types == {"string"}

    # DeepSeek commonly marks every DSML parameter ``string=true``, including
    # JSON arrays and objects. A declared container schema wins over that wire
    # hint. Without a schema, retain the provider's explicit string contract.
    if expects_container:
        try:
            parsed = json.loads(stripped)
        except (TypeError, ValueError):
            pass
        else:
            matches_array = "array" in schema_types and isinstance(parsed, list)
            matches_object = "object" in schema_types and isinstance(parsed, dict)
            if matches_array or matches_object:
                return parsed

    if _looks_like_string(attrs) or explicitly_string:
        return raw
    # Unmarked scalars (numbers, bools, JSON objects/arrays) are parsed; on any
    # failure the raw string is kept verbatim.
    try:
        return json.loads(raw.strip())
    except Exception:
        return raw


def has_dsml_tool_calls(text: str | None) -> bool:
    """Cheap check for whether ``text`` carries DSML tool-call markup."""
    if not text:
        return False
    return bool(DSML_SIGNAL_RE.search(text))


def _parameter_schemas(
    tool_schemas: Iterable[dict[str, Any]] | None,
) -> dict[str, dict[str, dict[str, Any]]]:
    by_tool: dict[str, dict[str, dict[str, Any]]] = {}
    for tool in tool_schemas or []:
        function = tool.get("function") if isinstance(tool, dict) else None
        if not isinstance(function, dict):
            continue
        name = str(function.get("name") or "").strip()
        parameters = function.get("parameters")
        properties = parameters.get("properties") if isinstance(parameters, dict) else None
        if not name or not isinstance(properties, dict):
            continue
        by_tool[name] = {
            str(param_name): param_schema
            for param_name, param_schema in properties.items()
            if isinstance(param_schema, dict)
        }
    return by_tool


def _parse_json_object_lenient(raw: str) -> dict[str, Any] | None:
    text = str(raw or "").strip()
    # Strip optional ```json ... ``` wrapper emitted by local Qwen/Llama checkpoints
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except (TypeError, ValueError, RecursionError):
        return None


def _parse_action(
    block: str, schemas: dict[str, dict[str, dict[str, Any]]], index: int
) -> dict[str, Any] | None:
    if match := _INVOKE_RE.fullmatch(block):
        name = match["name"].strip()
        args = {}
        for param in _PARAM_RE.finditer(match["body"]):
            key = param["pname"].strip()
            args[key] = _coerce_param_value(
                param["pval"], param["attrs"] or "", schemas.get(name, {}).get(key)
            )
        if _PARAM_RE.sub("", match["body"]).strip():
            return None
        prefix = "dsml"
    elif match := _QWEN_TOOL_CALL_RE.fullmatch(block):
        payload = _parse_json_object_lenient(match["body"])
        if not payload:
            return None
        name = payload["name"].strip() if isinstance(payload.get("name"), str) else ""
        args = payload.get("arguments")
        if isinstance(args, str):
            args = _parse_json_object_lenient(args)
        prefix = "qwen_tc"
    elif match := _LLAMA_FUNC_RE.fullmatch(block):
        name = match["name"]
        args = _parse_json_object_lenient(match["body"].strip() or match["inline"] or "")
        prefix = "llama_fn"
    else:
        return None
    if not name or not isinstance(args, dict):
        return None
    return {
        "id": f"{prefix}_{index}",
        "name": name,
        "arguments": json.dumps(args, ensure_ascii=False),
    }


def extract_dsml_tool_calls(
    text: str | None,
    tool_schemas: Iterable[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Use the same lexer as the live round, including protected regions."""
    raw = text or ""
    if not has_dsml_tool_calls(raw):
        return [], raw
    scanner = DSMLStreamFilter(tool_schemas)
    cleaned = scanner.feed(raw) + scanner.flush()
    if not scanner.calls or scanner.invalid_arguments:
        return [], raw
    return scanner.calls, cleaned.strip()


__all__ = [
    "DSMLStreamFilter",
    "extract_dsml_tool_calls",
    "has_dsml_tool_calls",
    "DSML_SIGNAL_RE",
]
