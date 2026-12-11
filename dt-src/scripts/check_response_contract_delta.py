"""Require typed success responses for new and modified FastAPI route functions."""

import argparse
import ast
import json
from pathlib import Path
import re
import subprocess


def is_typed(doc, schema, seen=frozenset()):
    if not isinstance(schema, dict):
        return False
    if ref := schema.get("$ref"):
        if ref in seen:
            return True
        target = doc.get("components", {}).get("schemas", {}).get(ref.rsplit("/", 1)[-1])
        return is_typed(doc, target, seen | {ref})
    if variants := schema.get("anyOf") or schema.get("oneOf") or schema.get("allOf"):
        return all(is_typed(doc, variant, seen) for variant in variants)
    if schema.get("type") == "array":
        return is_typed(doc, schema.get("items"), seen)
    if schema.get("type") == "object" or "properties" in schema:
        fields = schema.get("properties", {})
        payload_keys = fields.keys() & {"data", "items", "rows", "entries", "result", "payload"}
        if any(not is_typed(doc, fields[key], seen) for key in payload_keys):
            return False
        return any(is_typed(doc, value, seen) for value in fields.values()) or is_typed(
            doc, schema.get("additionalProperties"), seen
        )
    return (
        schema.get("type") in {"integer", "number", "string", "boolean", "null"}
        or bool(schema.get("enum"))
        or "const" in schema
    )


def success_contracts(doc):
    states = {}
    for url, item in doc["paths"].items():
        for method, op in item.items():
            if not isinstance(op, dict) or "responses" not in op:
                continue
            for status, response in op["responses"].items():
                if not status.startswith("2"):
                    continue
                for media, description in response.get("content", {}).items():
                    if media != "application/json" and not media.endswith("+json"):
                        continue
                    schema = description.get("schema") or {}
                    typed = schema.get("type") != "null" and is_typed(doc, schema)
                    states[(method, url, status, media)] = (typed, op.get("operationId", ""))
    return states


def quality(doc):
    return {
        (method, url): value
        for (method, url, status, media), value in success_contracts(doc).items()
        if status == "200" and media == "application/json"
    }


def changed_functions(base, repo):
    args = [
        "git",
        "-C",
        str(repo),
        "diff",
        "--no-ext-diff",
        "--unified=0",
        base,
        "--",
        "dt-src/deeptutor",
    ]
    lines = subprocess.check_output(args, text=True, encoding="utf8").splitlines()
    by_file = {}
    path = None
    for line in lines:
        if line.startswith("+++ b/"):
            path = repo / line[6:]
            by_file.setdefault(path, [])
        elif path and (match := re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", line)):
            start = int(match[1])
            by_file[path].append((start, start + max(int(match[2] or 1), 1) - 1))
    affected = set()
    for file, spans in by_file.items():
        if file.suffix != ".py" or not file.is_file():
            continue
        tree = ast.parse(file.read_text(encoding="utf-8-sig"))
        for fn in tree.body:
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            decorators = [
                d
                for d in fn.decorator_list
                if isinstance(d, ast.Call)
                and isinstance(d.func, ast.Attribute)
                and d.func.attr in {"get", "post", "patch", "delete", "put", "head", "options"}
            ]
            if decorators and any(
                start <= fn.end_lineno and end >= decorators[0].lineno for start, end in spans
            ):
                affected.add(fn.name)
    return affected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--base")
    parser.add_argument("--min-typed", type=float, default=0.85)
    args = parser.parse_args()
    previous_doc = json.loads(args.old.read_text(encoding="utf8"))
    current_doc = json.loads(args.new.read_text(encoding="utf8"))
    before = success_contracts(previous_doc)
    after = success_contracts(current_doc)
    repo = Path(__file__).resolve().parents[2]
    names = changed_functions(args.base, repo) if args.base else set()
    errors = []
    for key, (typed, operation) in after.items():
        if not typed and (
            key not in before or before[key][0] or any(operation.startswith(n + "_") for n in names)
        ):
            errors.append(f"{key[0].upper()} {key[1]} lacks a typed {key[2]} {key[3]} response")
    coverage = quality(current_doc)
    count = sum(1 for typed, _ in coverage.values() if typed)
    print(
        f"Typed 200 JSON responses: {count}/{len(coverage)} ({count / max(1, len(coverage)):.1%})"
    )
    if count / max(1, len(coverage)) < args.min_typed:
        errors.append("Typed response coverage is below the configured minimum")
    for message in errors:
        print(message)
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
