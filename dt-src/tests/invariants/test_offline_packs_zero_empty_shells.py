"""Permanent RL-3 invariant gate: zero empty-shell readers in offline_tutor_store & asset_path_resolver."""

from __future__ import annotations

import ast
from pathlib import Path

from deeptutor.learning.atlas import offline_tutor_store
from deeptutor.services import asset_path_resolver

_DEEPTUTOR_ROOT = Path(__file__).resolve().parents[2] / "deeptutor"
_STORE_PATH = Path(offline_tutor_store.__file__).resolve()
_RESOLVER_PATH = Path(asset_path_resolver.__file__).resolve()

_REQUIRED_STORE_READERS: tuple[str, ...] = (
    "get_feynman_card",
    "get_tutor_tree",
    "get_diagram_v2",
    "get_whiteboard_frames",
    "get_unit_boss_problems",
    "get_bridge_micro_lesson",
    "get_kaoyan_bilingual",
    "get_kaoyan_enrichment",
    "get_variant_specs",
    "get_source_slice_refs",
    "list_international_courses",
    "get_international_kcs",
    "get_international_whiteboard",
    "validate_diagram_v2_visual_quality",
)


def _collect_ast_symbol_references(py_file: Path) -> set[str]:
    src = py_file.read_text(encoding="utf-8", errors="ignore")
    tree = ast.parse(src, filename=str(py_file))
    refs: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            refs.add(node.id)
        elif isinstance(node, ast.Attribute):
            refs.add(node.attr)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                refs.add(alias.name)
    return refs


def test_offline_packs_and_asset_resolver_have_zero_empty_shells() -> None:
    store_callers: dict[str, list[str]] = {fn: [] for fn in _REQUIRED_STORE_READERS}
    resolver_callers: list[str] = []

    for py_file in sorted(_DEEPTUTOR_ROOT.rglob("*.py")):
        resolved = py_file.resolve()
        if "tests" in resolved.parts:
            continue
        rel = str(resolved.relative_to(_DEEPTUTOR_ROOT))
        refs = _collect_ast_symbol_references(resolved)
        if resolved != _STORE_PATH:
            for fn in _REQUIRED_STORE_READERS:
                if fn in refs:
                    store_callers[fn].append(rel)
        if resolved != _RESOLVER_PATH and "resolve_asset_path" in refs:
            resolver_callers.append(rel)

    missing_store = {fn: callers for fn, callers in store_callers.items() if not callers}
    assert not missing_store, f"Empty-shell offline_tutor_store readers with 0 callers: {missing_store}"
    assert resolver_callers, "asset_path_resolver.resolve_asset_path has 0 production callers"
