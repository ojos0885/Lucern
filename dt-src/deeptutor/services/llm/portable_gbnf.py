"""Portable subset JSON-Schema-to-GBNF compiler (< 150 LOC, Patch #11)."""

from __future__ import annotations

import json
import re
from typing import Any

_DISALLOWED_PURPOSES = ("visualize", "visualizer", "html", "svg", "mermaid", "notebook")
_UNSUPPORTED_KEYS = frozenset({"pattern", "patternProperties", "$ref", "oneOf", "allOf", "not", "if", "then", "else"})
_GBNF_PRIMITIVES = (
    'ws ::= [ \\t\\n\\r]*\n'
    'string ::= "\\"" ( [^"\\\\\\x7F\\x00-\\x1F] | "\\\\" (["\\\\/bfnrt] | "u" [0-9a-fA-F]{4}) )* "\\"" ws\n'
    'integer ::= ("-"? ([0-9] | [1-9] [0-9]*)) ws\n'
    'number ::= ("-"? ([0-9] | [1-9] [0-9]*)) ("." [0-9]+)? ([eE] [-+]? [0-9]+)? ws\n'
    'boolean ::= ("true" | "false") ws\n'
    'null ::= "null" ws'
)


def _unwrap_nullable(node: dict[str, Any]) -> tuple[dict[str, Any] | None, bool]:
    if "anyOf" in node:
        branches = node["anyOf"]
        if not isinstance(branches, list) or len(branches) > 2:
            return None, False
        non_null = [b for b in branches if isinstance(b, dict) and b.get("type") != "null"]
        has_null = any(isinstance(b, dict) and b.get("type") == "null" for b in branches)
        return (non_null[0], has_null) if len(non_null) == 1 else (None, False)
    raw_type = node.get("type")
    if isinstance(raw_type, list):
        non_null_t = [t for t in raw_type if t != "null"]
        if len(non_null_t) != 1:
            return None, False
        return {**node, "type": non_null_t[0]}, "null" in raw_type
    return node, False


def _check_node(node: Any, depth: int, max_depth: int) -> bool:
    if not isinstance(node, dict) or depth > max_depth or any(k in node for k in _UNSUPPORTED_KEYS):
        return False
    inner, _ = _unwrap_nullable(node)
    if inner is None:
        return False
    if "enum" in inner:
        vals = inner["enum"]
        return isinstance(vals, list) and 1 <= len(vals) <= 64 and all(isinstance(v, (str, int, float, bool)) for v in vals)
    t = inner.get("type", "object" if "properties" in inner else None)
    if t in {"string", "integer", "number", "boolean", "null"}:
        return True
    if t == "array":
        items = inner.get("items")
        return True if items is None else _check_node(items, depth + 1, max_depth)
    if t == "object":
        props = inner.get("properties")
        return isinstance(props, dict) and bool(props) and all(_check_node(v, depth + 1, max_depth) for v in props.values())
    return False


def is_portable_gbnf_eligible(schema: dict[str, Any], *, purpose: str = "", max_depth: int = 3) -> bool:
    """Return True iff *schema* is a short, flat JSON schema safe for GBNF."""
    p_low = (purpose or "").strip().lower()
    if any(tok in p_low for tok in _DISALLOWED_PURPOSES) or not isinstance(schema, dict) or max_depth < 1:
        return False
    if schema.get("type") not in {"object", "array"} and "properties" not in schema:
        return False
    return _check_node(schema, 0, max_depth)


def _gbnf_lit(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def compile_json_schema_to_gbnf(schema: dict[str, Any], *, max_depth: int = 3) -> str:
    """Compile a bounded JSON Schema dict into a llama.cpp GBNF grammar string."""
    if not is_portable_gbnf_eligible(schema, max_depth=max_depth):
        raise ValueError("Schema is not eligible for portable GBNF compilation")
    rules: list[str] = []
    counter = [0]

    def _next_name(prefix: str) -> str:
        counter[0] += 1
        return f"{re.sub(r'[^a-zA-Z0-9_]', '_', prefix).strip('_') or 'node'}_{counter[0]}"

    def _emit(node: dict[str, Any], hint: str) -> str:
        inner, nullable = _unwrap_nullable(node)
        assert inner is not None
        if "enum" in inner:
            alts = " | ".join(f"{_gbnf_lit(json.dumps(v))} ws" for v in inner["enum"])
            rname = _next_name(hint)
            rules.append(f"{rname} ::= ({alts})" + (" | null" if nullable else ""))
            return rname
        t = inner.get("type", "object" if "properties" in inner else "string")
        if t in {"string", "integer", "number", "boolean", "null"}:
            if nullable and t != "null":
                rname = _next_name(hint)
                rules.append(f"{rname} ::= {t} | null")
                return rname
            return t
        if t == "array":
            item_rule = _emit(inner["items"], f"{hint}_item") if isinstance(inner.get("items"), dict) else "string"
            rname = _next_name(hint)
            rules.append(f'{rname} ::= "[" ws ({item_rule} ("," ws {item_rule})*)? "]" ws' + (" | null" if nullable else ""))
            return rname
        props = inner.get("properties") or {}
        rname = _next_name(hint)
        parts = [f'{(" " + chr(34) + "," + chr(34) + " ws ") if i > 0 else ""}{_gbnf_lit(json.dumps(k))} ws ":" ws {_emit(v, f"{hint}_{k}")}' for i, (k, v) in enumerate(props.items())]
        rules.append(f'{rname} ::= "{{" ws {" ".join(parts)} "}}" ws' + (" | null" if nullable else ""))
        return rname

    top_rule = _emit(schema, "root_val")
    rules.insert(0, f"root ::= ws {top_rule}")
    rules.append(_GBNF_PRIMITIVES)
    return "\n".join(rules) + "\n"


__all__ = ["compile_json_schema_to_gbnf", "is_portable_gbnf_eligible"]
