"""Architectural boundary tests for TARN Core and R74 P1.4 god-file decompositions."""

from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest

from deeptutor import tarn_core
from deeptutor.tarn_core.manifest import TARN_CORE_DOMAINS, TARN_CORE_MODULES

DEEPTUTOR_ROOT = Path(__file__).resolve().parents[2] / "deeptutor"

DECOMPOSED_PACKAGES = (
    (
        "deeptutor.services.practice.closed_loop_engine",
        DEEPTUTOR_ROOT / "services" / "practice" / "closed_loop_engine",
    ),
    ("deeptutor.api.routers.practice", DEEPTUTOR_ROOT / "api" / "routers" / "practice"),
    ("deeptutor.api.routers.knowledge", DEEPTUTOR_ROOT / "api" / "routers" / "knowledge"),
)


def _iter_python_files_for_module(mod_name: str) -> list[Path]:
    rel = Path(*mod_name.split(".")[1:])
    pkg_dir = DEEPTUTOR_ROOT / rel
    if pkg_dir.is_dir():
        return sorted(pkg_dir.rglob("*.py"))
    py_file = pkg_dir.with_suffix(".py")
    assert py_file.is_file(), f"Expected source file for {mod_name} at {py_file}"
    return [py_file]


def _find_forbidden_api_imports(py_file: Path) -> list[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    hits: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "deeptutor.api" or alias.name.startswith("deeptutor.api."):
                    hits.append(f"{py_file.name}:{node.lineno}: import {alias.name}")
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module == "deeptutor.api" or node.module.startswith("deeptutor.api."):
                hits.append(f"{py_file.name}:{node.lineno}: from {node.module} import ...")
    return hits


def test_tarn_core_domains_and_manifest_modules_import_cleanly() -> None:
    domain_names = [spec.domain for spec in TARN_CORE_DOMAINS]
    assert domain_names == ["memory", "pedagogy", "verification", "harvest"]
    assert len(TARN_CORE_MODULES) == len(set(TARN_CORE_MODULES))

    for domain in domain_names:
        assert hasattr(tarn_core, domain)

    for mod_name in TARN_CORE_MODULES:
        mod = importlib.import_module(mod_name)
        assert mod is not None


def test_tarn_core_has_no_api_backimports() -> None:
    violations: list[str] = []
    for py_file in sorted((DEEPTUTOR_ROOT / "tarn_core").rglob("*.py")):
        violations.extend(_find_forbidden_api_imports(py_file))
    for mod_name in TARN_CORE_MODULES:
        for py_file in _iter_python_files_for_module(mod_name):
            violations.extend(_find_forbidden_api_imports(py_file))
    assert violations == [], f"Forbidden deeptutor.api back-imports in TARN Core: {violations}"


@pytest.mark.parametrize(("pkg_name", "pkg_dir"), DECOMPOSED_PACKAGES)
def test_decomposed_packages_stay_modular_without_god_files(pkg_name: str, pkg_dir: Path) -> None:
    assert pkg_dir.is_dir(), f"{pkg_name} must remain a package directory"
    assert not pkg_dir.with_suffix(".py").exists(), f"Monolithic {pkg_dir.with_suffix('.py')} must not return"

    py_files = sorted(pkg_dir.glob("*.py"))
    assert len(py_files) >= 5, f"Expected modular submodules under {pkg_name}, found {len(py_files)}"
    oversized = [
        (f.name, len(f.read_text(encoding="utf-8").splitlines()))
        for f in py_files
        if len(f.read_text(encoding="utf-8").splitlines()) >= 2000
    ]
    assert oversized == [], f"Oversized submodules in {pkg_name}: {oversized}"


def test_router_packages_expose_flat_routes() -> None:
    practice_router = importlib.import_module("deeptutor.api.routers.practice")
    knowledge_router = importlib.import_module("deeptutor.api.routers.knowledge")

    for name, router in (
        ("practice.router", practice_router.router),
        ("knowledge.router", knowledge_router.router),
        ("knowledge.ws_router", knowledge_router.ws_router),
    ):
        assert len(router.routes) > 0, f"{name} has no registered routes"
        nested = [r for r in router.routes if not hasattr(r, "path")]
        assert nested == [], f"{name} must expose flat routes without lazy _IncludedRouter wrappers"


def test_facade_module_propagates_monkeypatch_to_submodules(monkeypatch: pytest.MonkeyPatch) -> None:
    knowledge = importlib.import_module("deeptutor.api.routers.knowledge")
    knowledge_files = importlib.import_module("deeptutor.api.routers.knowledge.files")
    original = knowledge.get_kb_manager

    sentinel = lambda: None  # noqa: E731
    monkeypatch.setattr(knowledge, "get_kb_manager", sentinel)
    assert knowledge.get_kb_manager is sentinel
    assert knowledge_files.get_kb_manager is sentinel

    monkeypatch.undo()
    assert knowledge.get_kb_manager is original
    assert knowledge_files.get_kb_manager is original
