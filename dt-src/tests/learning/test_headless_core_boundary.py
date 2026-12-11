"""AST boundary gate for the Apache-2.0 Headless Core Engine SDK."""

from __future__ import annotations

import ast
from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[2]
DEEPTUTOR_ROOT = SRC_ROOT / "deeptutor"

HEADLESS_CORE_SUBSYSTEMS = (
    "learning",
    "notes",
    "services/practice",
    "services/cognition",
    "services/wiki",
    "core",
)

FORBIDDEN_TOP_MODULES = ("fastapi", "electron")


def _is_forbidden_module(module_name: str) -> bool:
    if not module_name:
        return False
    if module_name == "deeptutor.api" or module_name.startswith("deeptutor.api."):
        return True
    top = module_name.split(".", 1)[0]
    return top in FORBIDDEN_TOP_MODULES


def _resolve_import_from(
    *,
    rel_parts: tuple[str, ...],
    node: ast.ImportFrom,
) -> list[str]:
    if node.level == 0:
        if node.module == "deeptutor":
            return [f"deeptutor.{alias.name}" for alias in node.names]
        return [node.module or ""]

    is_package = rel_parts[-1] == "__init__.py"
    pkg_parts = ["deeptutor", *rel_parts[:-1]] if is_package else ["deeptutor", *rel_parts[:-1]]
    ascend = max(0, node.level - 1)
    prefix = pkg_parts[: max(0, len(pkg_parts) - ascend)]
    if node.module:
        return [".".join([*prefix, node.module])]
    return [".".join([*prefix, alias.name]) for alias in node.names]


def test_headless_core_has_zero_api_fastapi_or_electron_imports() -> None:
    """Assert 0 imports of deeptutor.api, fastapi, or electron across the ~175k LOC headless core."""
    checked_files = 0
    violations: list[str] = []

    for subsystem in HEADLESS_CORE_SUBSYSTEMS:
        sub_dir = DEEPTUTOR_ROOT / subsystem
        assert sub_dir.is_dir(), f"Missing headless core subsystem: {sub_dir}"
        for py_file in sorted(sub_dir.rglob("*.py")):
            if "__pycache__" in py_file.parts:
                continue
            checked_files += 1
            rel = py_file.relative_to(DEEPTUTOR_ROOT)
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                imported: list[str] = []
                if isinstance(node, ast.Import):
                    imported = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    imported = _resolve_import_from(rel_parts=rel.parts, node=node)
                for mod in imported:
                    if _is_forbidden_module(mod):
                        violations.append(
                            f"deeptutor/{rel.as_posix()}:{node.lineno} imports forbidden module {mod!r}"
                        )

    assert checked_files >= 100, f"Unexpectedly few headless core files scanned: {checked_files}"
    assert not violations, "Headless core boundary violations:\n" + "\n".join(violations)


def test_atlas_has_zero_agents_config_fastapi_or_electron_imports() -> None:
    """Assert 0 imports of deeptutor.agents, deeptutor.config, deeptutor.api, fastapi, or electron under atlas/."""
    atlas_dir = DEEPTUTOR_ROOT / "learning" / "atlas"
    assert atlas_dir.is_dir(), f"Missing atlas dir: {atlas_dir}"
    forbidden_prefixes = (
        "fastapi",
        "starlette",
        "electron",
        "deeptutor.api",
        "deeptutor.agents",
        "deeptutor.config",
    )
    checked = 0
    violations: list[str] = []
    for py_file in sorted(atlas_dir.rglob("*.py")):
        if "__pycache__" in py_file.parts:
            continue
        checked += 1
        rel = py_file.relative_to(DEEPTUTOR_ROOT)
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            imported: list[str] = []
            if isinstance(node, ast.Import):
                imported = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                imported = _resolve_import_from(rel_parts=rel.parts, node=node)
            for mod in imported:
                top = mod.split(".", 1)[0]
                if top in {"fastapi", "starlette", "electron"} or any(
                    mod == p or mod.startswith(p + ".") for p in forbidden_prefixes
                ):
                    violations.append(
                        f"deeptutor/{rel.as_posix()}:{node.lineno} imports forbidden module {mod!r}"
                    )
    assert checked >= 10
    assert not violations, "Atlas open-core boundary violations:\n" + "\n".join(violations)


def test_offline_tutor_store_strict_pure_stdlib() -> None:
    """Assert offline_tutor_store.py stays 100% pure Python stdlib (zero deeptutor.* or 3rd-party imports)."""
    target = DEEPTUTOR_ROOT / "learning" / "atlas" / "offline_tutor_store.py"
    tree = ast.parse(target.read_text(encoding="utf-8"), filename=str(target))
    allowed_top = {"__future__", "functools", "gzip", "json", "pathlib", "re", "typing"}
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                imported.add("<relative>")
            elif node.module:
                imported.add(node.module.split(".")[0])
    assert imported <= allowed_top, f"Disallowed imports in offline_tutor_store.py: {sorted(imported - allowed_top)}"
