"""WP-14 Engineering Foundation & Hygiene regression tests:
1. TARN Core manifest governs retained R82-R91 & M3 core modules with 0 deeptutor.api back-imports.
2. High-risk hot-path modules contain zero bare `except Exception: pass` silent swallowers.
3. Removed zero-reference frontend dependencies (`html2canvas`, `react-chartjs-2`) stay out of package.json.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from deeptutor.tarn_core.manifest import TARN_CORE_MODULES

DEEPTUTOR_ROOT = Path(__file__).resolve().parents[2] / "deeptutor"
WEB_PACKAGE_JSON = Path(__file__).resolve().parents[2] / "web" / "package.json"


def test_tarn_core_manifest_includes_retained_r82_to_m3_core_modules() -> None:
    expected = {
        "deeptutor.tarn_core.cognition",
        "deeptutor.reading.fts_index",
        "deeptutor.reading.formula_repair",
        "deeptutor.reading.vision_ocr",
        "deeptutor.services.practice.webdav_sync",
        "deeptutor.services.practice.fsrs_optimizer_local",
    }
    missing = expected - set(TARN_CORE_MODULES)
    assert missing == set(), f"Missing core modules in TARN_CORE_MODULES: {missing}"


@pytest.mark.parametrize(
    "rel_path",
    [
        "api/routers/auth.py",
        "services/practice/webdav_sync.py",
        "services/practice/exporter.py",
        "services/practice/scheduler.py",
        "services/practice/fsrs_optimizer_local.py",
        "services/practice/pocket_server.py",
        "reading/formula_repair.py",
        "tarn_core/cognition.py",
    ],
)
def test_critical_hot_paths_have_zero_silent_except_exception_pass(rel_path: str) -> None:
    path = DEEPTUTOR_ROOT / rel_path
    assert path.is_file(), f"Missing {path}"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    silent_lines: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            is_broad = node.type is None or (
                isinstance(node.type, ast.Name) and node.type.id in {"Exception", "BaseException"}
            )
            if is_broad and len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                silent_lines.append(node.lineno)
    assert silent_lines == [], f"Found bare silent `except Exception: pass` in {rel_path} at lines {silent_lines}"


def test_removed_dead_web_dependencies_are_absent_from_package_json() -> None:
    pkg = json.loads(WEB_PACKAGE_JSON.read_text(encoding="utf-8"))
    deps = set(pkg.get("dependencies", {}).keys()) | set(pkg.get("devDependencies", {}).keys())
    for dead in ("html2canvas", "react-chartjs-2", "three", "@react-three/fiber", "@react-three/drei", "@types/three"):
        assert dead not in deps, f"Dead frontend dependency returned: {dead}"
