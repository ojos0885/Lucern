"""AST import boundary tests enforcing .importlinter and C6/C7 architectural invariants."""

from __future__ import annotations

import ast
from pathlib import Path
import sys

DEEPTUTOR_ROOT = Path(__file__).resolve().parents[2] / "deeptutor"


def _module_name_for_path(path: Path) -> str:
    rel = path.relative_to(DEEPTUTOR_ROOT.parent).with_suffix("")
    parts = list(rel.parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _resolve_import_targets(file_path: Path, node: ast.AST) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom):
        mod = node.module or ""
        if node.level == 0:
            if mod:
                return [mod]
            return []
        pkg_parts = _module_name_for_path(file_path).split(".")
        if file_path.name != "__init__.py":
            pkg_parts = pkg_parts[:-1]
        up = node.level - 1
        base_parts = pkg_parts[: len(pkg_parts) - up] if up <= len(pkg_parts) else []
        if mod:
            return [".".join([*base_parts, mod]) if base_parts else mod]
        return [
            ".".join([*base_parts, alias.name]) if base_parts else alias.name
            for alias in node.names
        ]
    return []


def _iter_module_imports(package_dir: Path) -> list[tuple[Path, str, list[str]]]:
    records: list[tuple[Path, str, list[str]]] = []
    for py_file in sorted(package_dir.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        mod_name = _module_name_for_path(py_file)
        targets: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                targets.extend(_resolve_import_targets(py_file, node))
        records.append((py_file, mod_name, targets))
    return records


def test_core_purity_import_boundary() -> None:
    forbidden_prefixes = (
        "deeptutor.app",
        "deeptutor.api",
        "deeptutor.runtime",
        "deeptutor.services",
    )
    violations: list[str] = []
    for py_file, mod_name, targets in _iter_module_imports(DEEPTUTOR_ROOT / "core"):
        for target in targets:
            if target in forbidden_prefixes or any(
                target.startswith(prefix + ".") for prefix in forbidden_prefixes
            ):
                violations.append(f"{mod_name} ({py_file.name}) -> {target}")
    assert not violations, f"core-purity violation(s): {violations}"


def test_academic_contracts_uses_only_pydantic_and_stdlib() -> None:
    contracts_path = DEEPTUTOR_ROOT / "core" / "academic_contracts.py"
    assert contracts_path.is_file()
    tree = ast.parse(contracts_path.read_text(encoding="utf-8"), filename=str(contracts_path))
    allowed_roots = set(sys.stdlib_module_names) | {"__future__", "pydantic"}
    disallowed: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root not in allowed_roots:
                    disallowed.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                disallowed.append(f"relative:{'.' * node.level}{node.module or ''}")
            elif node.module:
                root = node.module.split(".", 1)[0]
                if root not in allowed_roots:
                    disallowed.append(node.module)
    assert not disallowed, f"academic_contracts.py must import only stdlib+pydantic, found: {disallowed}"


def test_pdf_libraries_isolation_and_no_pymupdf() -> None:
    pdf_backend_prefix = "deeptutor.services.pdf_backend"
    pdf_lib_violations: list[str] = []
    pymupdf_violations: list[str] = []

    for py_file, mod_name, targets in _iter_module_imports(DEEPTUTOR_ROOT):
        in_pdf_backend = mod_name == pdf_backend_prefix or mod_name.startswith(
            pdf_backend_prefix + "."
        )
        for target in targets:
            root = target.split(".", 1)[0]
            if root in {"pymupdf", "fitz"}:
                pymupdf_violations.append(f"{mod_name} ({py_file.name}) -> {target}")
            if root in {"pypdfium2", "pdfplumber"} and not in_pdf_backend:
                pdf_lib_violations.append(f"{mod_name} ({py_file.name}) -> {target}")

    assert not pymupdf_violations, f"Forbidden pymupdf/fitz import(s): {pymupdf_violations}"
    assert not pdf_lib_violations, f"pdf-libraries boundary violation(s): {pdf_lib_violations}"


def test_zero_notes_reading_circular_imports() -> None:
    notes_records = _iter_module_imports(DEEPTUTOR_ROOT / "notes")
    reading_records = _iter_module_imports(DEEPTUTOR_ROOT / "reading")
    all_records = notes_records + reading_records
    known_modules = {mod_name for _f, mod_name, _t in all_records}

    graph: dict[str, set[str]] = {}
    notes_imports_reading: list[str] = []
    rd_imports_notes: list[str] = []

    for _py_file, mod_name, targets in all_records:
        edges = graph.setdefault(mod_name, set())
        is_notes = mod_name == "deeptutor.notes" or mod_name.startswith("deeptutor.notes.")
        is_rd = mod_name == "deeptutor.reading" or mod_name.startswith("deeptutor.reading.")
        for target in targets:
            if target in known_modules:
                edges.add(target)
            if is_notes and (target == "deeptutor.reading" or target.startswith("deeptutor.reading.")):
                notes_imports_reading.append(f"{mod_name} -> {target}")
            if is_rd and (target == "deeptutor.notes" or target.startswith("deeptutor.notes.")):
                rd_imports_notes.append(f"{mod_name} -> {target}")

    # Direct bidirectional check: notes <-> reading cannot form a cross-package cycle
    assert not (notes_imports_reading and rd_imports_notes), (
        f"Bidirectional notes <-> reading imports detected: "
        f"notes->reading={notes_imports_reading}, reading->notes={rd_imports_notes}"
    )

    # Tarjan SCCs on the notes + reading module subgraph
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    mixed_cycles: list[list[str]] = []

    def strongconnect(node: str) -> None:
        nonlocal index_counter
        indices[node] = index_counter
        lowlink[node] = index_counter
        index_counter += 1
        stack.append(node)
        on_stack.add(node)

        for nxt in sorted(graph.get(node, ())):
            if nxt not in indices:
                strongconnect(nxt)
                lowlink[node] = min(lowlink[node], lowlink[nxt])
            elif nxt in on_stack:
                lowlink[node] = min(lowlink[node], indices[nxt])

        if lowlink[node] == indices[node]:
            scc: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                scc.append(w)
                if w == node:
                    break
            if len(scc) > 1:
                has_notes = any(m == "deeptutor.notes" or m.startswith("deeptutor.notes.") for m in scc)
                has_rd = any(m == "deeptutor.reading" or m.startswith("deeptutor.reading.") for m in scc)
                if has_notes and has_rd:
                    mixed_cycles.append(sorted(scc))

    for mod in sorted(known_modules):
        if mod not in indices:
            strongconnect(mod)

    assert not mixed_cycles, f"Circular dependency between notes and reading: {mixed_cycles}"
