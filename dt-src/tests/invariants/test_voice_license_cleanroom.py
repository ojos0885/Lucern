"""ADR-AUDIO-2.0 Phase 1 clean-room commercial license & zero-GPL/LGPL CI gate."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[2]
VOICE_DIR = REPO_ROOT / "deeptutor" / "services" / "voice"

FORBIDDEN_PACKAGE_TOKENS = (
    "espeak",
    "espeak-ng",
    "espeakng-loader",
    "phonemizer",
    "num2words",
    "piper-tts",
    "edge-tts",
    "edge_tts",
    "spacy",
    "chattts",
    "f5-tts",
    "misaki[en]",
)
FORBIDDEN_LICENSE_TOKENS = (
    "gpl",
    "agpl",
    "lgpl",
    "cc-by-nc",
    "openrail",
)


def test_voice_local_requirements_strictly_cleanroom_apache_mit_bsd() -> None:
    req_path = REPO_ROOT / "requirements" / "voice-local.txt"
    assert req_path.is_file()
    active_lines = [
        line.strip().lower()
        for line in req_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert any(line.startswith("onnxruntime") for line in active_lines)
    for line in active_lines:
        for bad in FORBIDDEN_PACKAGE_TOKENS:
            assert bad not in line, f"Forbidden dependency {bad!r} in voice-local.txt: {line}"


def test_pyproject_and_local_packs_manifest_zero_copyleft_or_noncommercial() -> None:
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8").lower()
    for bad in ("edge-tts", "espeak", "num2words", "phonemizer", "piper-tts", "misaki[en]"):
        assert bad not in pyproject

    manifest = json.loads((VOICE_DIR / "local_packs.json").read_text(encoding="utf-8"))
    packs = manifest.get("packs") or []
    assert len(packs) >= 1
    for pack in packs:
        assert pack["gpl_free_verified"] is True
        lic = str(pack["license_spdx"]).lower()
        for bad_lic in FORBIDDEN_LICENSE_TOKENS:
            assert bad_lic not in lic
        assert re.fullmatch(r"[0-9a-f]{40}", str(pack["revision"])), "Upstream HF revision must be pinned 40-hex SHA"
        for f in pack["files"]:
            assert int(f["size_bytes"]) > 0
            assert re.fullmatch(r"[0-9a-f]{64}", str(f["sha256"])), f"File {f['relative_path']} must pin 64-hex SHA-256"


def test_voice_python_sources_never_import_forbidden_g2p_or_copyleft_modules() -> None:
    forbidden_roots = {
        "espeakng_loader",
        "phonemizer",
        "num2words",
        "spacy",
        "edge_tts",
        "piper",
    }
    violations: list[str] = []
    for py_file in sorted(VOICE_DIR.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        rel = py_file.relative_to(REPO_ROOT).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".", 1)[0] in forbidden_roots or alias.name == "misaki.en":
                        violations.append(f"{rel}:{node.lineno} imports {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if (
                    node.module.split(".", 1)[0] in forbidden_roots
                    or node.module == "misaki.en"
                    or node.module.startswith("misaki.en.")
                ):
                    violations.append(f"{rel}:{node.lineno} imports from {node.module}")
    assert violations == []
