"""Offline, cross-layer invariants for KS write contracts and cold startup."""

import ast
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_published_cap_and_all_nested_sheet_write_schemas_are_closed():
    spec = json.loads((ROOT / "web/contracts/schema/openapi.json").read_text(encoding="utf-8"))
    visited = set()

    def walk(value):
        if isinstance(value, list):
            for item in value:
                walk(item)
        if not isinstance(value, dict):
            return
        if "$ref" in value:
            name = value["$ref"].split("/")[-1]
            if name not in visited:
                visited.add(name)
                schema = spec["components"]["schemas"][name]
                if schema.get("type") == "object":
                    assert schema.get("additionalProperties") is False, name
                walk(schema)
        for child in value.values():
            walk(child)

    # Keep the main browser/admin cap separate from the explicitly approved
    # course pilot. A new course route must pass the same method/path list as CI.
    budget = (ROOT / "web/scripts/contract-domains.mjs").read_text(encoding="utf-8")
    operations = budget.split("const studyOperations = new Set(", 1)[1].split("]);", 1)[0]
    course_allowlist = {line.strip().strip('",') for line in operations.splitlines() if '"' in line}
    assert len(course_allowlist) == 22
    study = set()
    published = 0
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            if not isinstance(op, dict):
                continue
            if path.startswith("/api/courses/{course_id}/study"):
                assert op.get("x-contract-surface") == "browser"
                study.add(f"{method.upper()} {path}")
            elif op.get("x-contract-surface") in {"browser", "admin"}:
                published += 1
            if "knowledge-sheets" in path and method in {"post", "put", "patch"}:
                walk(op["requestBody"]["content"]["application/json"]["schema"])
    assert 0 < published <= 678
    assert study == course_allowlist
    assert {"PatchOverridesRequest", "FigureOverrideInput", "RollbackSnapshotRequest"} <= visited


def test_sheet_api_and_all_reading_sheet_modules_keep_heavy_imports_lazy():
    package = ROOT / "deeptutor"
    files = [
        *sorted((package / "reading").glob("*sheet*.py")),
        package / "reading/figure_locator.py",
        package / "reading/concept_map.py",
        package / "api/routers/reading_knowledge_sheet.py",
    ]
    forbidden = {"sympy", "jsonschema", "torch", "tensorflow", "transformers", "sentence_transformers"}
    errors = []
    for path in files:
        pending = [ast.parse(path.read_text(encoding="utf-8"))]
        while pending:
            node = pending.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [n.name for n in node.names]
                for module in names:
                    if module.partition(".")[0] in forbidden:
                        errors.append((path.name, node.lineno, module))
            pending.extend(ast.iter_child_nodes(node))
    assert not errors
