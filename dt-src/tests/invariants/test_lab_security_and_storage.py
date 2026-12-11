"""Static security & storage invariant tests for Interactive Learning Lab 2.0 (ADR-LAB-2.0)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from deeptutor.reading.bilinks import extract_outline_links_and_cards
from deeptutor.services.diagnostics.sqlite_preflight import SUPPORTED_STORE_VERSIONS
from deeptutor.services.lab.snapshots import (
    LabSnapshotError,
    validate_and_sanitize_lab_svg,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
LAB_FILES = [
    REPO_ROOT / "deeptutor" / "api" / "routers" / "lab.py",
    REPO_ROOT / "deeptutor" / "services" / "lab" / "__init__.py",
    REPO_ROOT / "deeptutor" / "services" / "lab" / "snapshots.py",
    REPO_ROOT / "deeptutor" / "services" / "lab" / "verifier.py",
]

FORBIDDEN_SYMBOLS = frozenset(
    {
        "SandboxService",
        "RestrictedSubprocessBackend",
        "subprocess",
        "eval",
        "exec",
    }
)


def test_lab_backend_never_imports_or_calls_host_sandbox_or_eval():
    """HARD REDLINE: /api/lab/* must NEVER touch RestrictedSubprocessBackend, subprocess, eval, or exec."""
    for file_path in LAB_FILES:
        src = file_path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(file_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not any(
                        bad in alias.name for bad in ("sandbox", "subprocess")
                    ), f"Forbidden import '{alias.name}' in {file_path}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert "sandbox" not in mod and "subprocess" not in mod, (
                    f"Forbidden import-from '{mod}' in {file_path}"
                )
                for alias in node.names:
                    assert alias.name not in FORBIDDEN_SYMBOLS, (
                        f"Forbidden imported symbol '{alias.name}' in {file_path}"
                    )
            elif isinstance(node, ast.Name):
                assert node.id not in FORBIDDEN_SYMBOLS, (
                    f"Forbidden symbol reference '{node.id}' in {file_path}"
                )


def test_sqlite_preflight_registers_lab_snapshots_version():
    assert SUPPORTED_STORE_VERSIONS.get("lab_snapshots") == 1


def test_server_svg_sanitizer_rejects_malicious_payloads_and_accepts_clean_svg():
    good = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path d="M0 0 L10 10" fill="none" stroke="currentColor" /></svg>'
    assert validate_and_sanitize_lab_svg(good) == good
    assert validate_and_sanitize_lab_svg("") == ""

    for evil in [
        '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg"><foreignObject><body/></foreignObject></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><rect width="10" height="10"/></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg"><a href="javascript:alert(1)"><rect width="10" height="10"/></a></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg"><image href="data:text/html;base64,PHNjcmlwdD4="/></svg>',
    ]:
        with pytest.raises(LabSnapshotError):
            validate_and_sanitize_lab_svg(evil)


def test_bilinks_classifies_lab_snapshot_wikilinks():
    md = "Observe the tangent slope in [[lab:lab_01J9Z4K5M6N7P8Q9R0S1T2V3W4|Parabola]] and [[Regular Note]]."
    parsed = extract_outline_links_and_cards(md)
    by_kind = {item["target_kind"]: item for item in parsed["links"]}
    assert "lab_snapshot" in by_kind
    assert by_kind["lab_snapshot"]["target_raw"] == "lab:lab_01J9Z4K5M6N7P8Q9R0S1T2V3W4"
    assert "wikilink" in by_kind
