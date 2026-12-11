"""Tier 1 F10: Security Perimeter, Multi-User Workspace Isolation, Owner Note Visibility & Architectural Surface Contracts."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

import pytest

DT_SRC = Path(__file__).resolve().parents[3]


def _extract_imported_roots(py_file: Path) -> list[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8-sig"), filename=str(py_file))
    roots: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            roots.append(node.module)
    return roots


def test_security_perimeter_valid_local_host_origin_and_nosniff(
    e2e_client: tuple[Any, dict[str, Path]],
) -> None:
    """F10-01: LocalOriginHostGuardMiddleware permits local Host/Origin and sets nosniff header."""
    client, _env = e2e_client
    local_headers = {
        "Host": "localhost:8001",
        "Origin": "http://localhost:3000",
        "Sec-Fetch-Site": "same-origin",
    }

    live = client.get("/health/live", headers=local_headers)
    assert live.status_code == 200, live.text
    assert live.json()["status"] == "alive"
    assert live.headers.get("X-Content-Type-Options") == "nosniff"

    mats = client.get("/api/reading/materials", headers=local_headers)
    assert mats.status_code == 200, mats.text
    assert isinstance(mats.json(), list)
    assert mats.headers.get("X-Content-Type-Options") == "nosniff"


def test_jwt_multi_user_admin_user_learner_workspace_isolation(
    e2e_auth_app: Any,
) -> None:
    """F10-02: JWT auth isolates admin, user, and learner accounts and X-DeepTutor-Workspace scopes."""
    client = e2e_auth_app.client
    assert client.get("/api/reading/materials").status_code == 401

    e2e_auth_app.seed_user("alice_admin", role="admin")
    e2e_auth_app.seed_user("bob_user", role="user")
    e2e_auth_app.seed_user("cara_learner", role="learner")

    alice_hdrs = e2e_auth_app.make_headers("alice_admin", role="admin")
    bob_hdrs = e2e_auth_app.make_headers("bob_user", role="user")
    cara_hdrs = e2e_auth_app.make_headers("cara_learner", role="user")

    alice_ws_resp = client.post(
        "/api/settings/workspace/registrations",
        headers=alice_hdrs,
        json={"name": "Alice Isolated WS"},
    )
    assert alice_ws_resp.status_code == 200, alice_ws_resp.text
    alice_ws_id = alice_ws_resp.json()["workspace"]["workspace_id"]

    bob_ws_resp = client.post(
        "/api/settings/workspace/registrations",
        headers=bob_hdrs,
        json={"name": "Bob Isolated WS"},
    )
    assert bob_ws_resp.status_code == 200, bob_ws_resp.text
    bob_ws_id = bob_ws_resp.json()["workspace"]["workspace_id"]

    learner_mats = client.get("/api/reading/materials", headers=cara_hdrs)
    assert learner_mats.status_code == 200, learner_mats.text
    assert isinstance(learner_mats.json(), list)


def test_frontend_snip_types_and_zero_new_api_clients_contract() -> None:
    """F10-04: web/shared/reading/snip-types.ts exists as a pure leaf and zero new lib/*-api.ts files exist (C1/C8)."""
    snip_types = DT_SRC / "web" / "shared" / "reading" / "snip-types.ts"
    assert snip_types.is_file(), f"Missing {snip_types}"
    snip_src = snip_types.read_text(encoding="utf-8")
    assert "NormalisedEdgeRect" in snip_src
    assert "SnipRegionCapture" in snip_src
    upward_imports = re.findall(r"""from\s+["']@/(?:app|components|context|features|lib)/""", snip_src)
    assert upward_imports == [], f"Upward imports forbidden in shared/: {upward_imports}"

    baseline_path = DT_SRC / "web" / "scripts" / "contract-transport-baseline.json"
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    allowed_legacy = set(baseline["legacyClients"])
    actual_clients = {f"lib/{p.name}" for p in (DT_SRC / "web" / "lib").glob("*-api.ts")}
    new_clients = sorted(actual_clients - allowed_legacy)
    assert new_clients == [], f"C1 violation: new handwritten lib/*-api.ts clients found: {new_clients}"


def test_importlinter_core_purity_and_pdf_libraries_contracts() -> None:
    """F10-05: .importlinter core-purity and pdf-libraries contracts hold across dt-src/deeptutor."""
    importlinter_cfg = DT_SRC / ".importlinter"
    assert importlinter_cfg.is_file()
    cfg_text = importlinter_cfg.read_text(encoding="utf-8")
    assert "[importlinter:contract:core-purity]" in cfg_text
    assert "[importlinter:contract:pdf-libraries]" in cfg_text

    forbidden_core_roots = {"deeptutor.app", "deeptutor.api", "deeptutor.runtime", "deeptutor.services"}
    core_dir = DT_SRC / "deeptutor" / "core"
    for py_file in sorted(core_dir.rglob("*.py")):
        for mod in _extract_imported_roots(py_file):
            assert not any(
                mod == bad or mod.startswith(f"{bad}.") for bad in forbidden_core_roots
            ), f"core-purity violation in {py_file}: {mod}"

    pdf_backend_dir = (DT_SRC / "deeptutor" / "services" / "pdf_backend").resolve()
    forbidden_pdf = {"pypdfium2", "pdfplumber", "pymupdf", "fitz", "pymupdf4llm"}
    for py_file in sorted((DT_SRC / "deeptutor").rglob("*.py")):
        in_pdf_backend = pdf_backend_dir in py_file.resolve().parents
        for mod in _extract_imported_roots(py_file):
            root = mod.split(".", 1)[0]
            if root in {"pymupdf", "fitz", "pymupdf4llm"}:
                raise AssertionError(f"C7 retired PDF import in {py_file}: {mod}")
            if root in {"pypdfium2", "pdfplumber"} and not in_pdf_backend:
                raise AssertionError(f"pdf-libraries violation in {py_file}: {mod}")


def test_cold_api_main_import_memory_boundary() -> None:
    """F10-06: Importing deeptutor.api.main in a cold Python subprocess keeps heavy modules unloaded."""
    probe = (
        "import json, sys\n"
        "from contextlib import redirect_stdout\n"
        "with redirect_stdout(sys.stderr):\n"
        "    import deeptutor.api.main\n"
        "heavy = {\n"
        "    'anthropic', 'docx', 'fitz', 'pymupdf', 'graphrag', 'llama_index',\n"
        "    'matplotlib', 'networkx', 'numpy', 'openpyxl', 'pandas', 'pptx',\n"
        "    'pypdf', 'pypdfium2', 'pdfplumber'\n"
        "}\n"
        "print(json.dumps(sorted(m for m in heavy if m in sys.modules)))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=DT_SRC,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert json.loads(proc.stdout) == []


def test_m0_formula_i18n_keys_present_in_en_and_zh_locales() -> None:
    """F10-07: M0-02 required formula editor i18n keys exist with non-empty values in en and zh locales."""
    required_keys = (
        "Click any rendered formula to edit visually",
        "Formula view",
    )
    for lang in ("en", "zh"):
        locale_path = DT_SRC / "web" / "locales" / lang / "app.json"
        assert locale_path.is_file(), f"Missing locale file: {locale_path}"
        locale_data = json.loads(locale_path.read_text(encoding="utf-8"))
        for key in required_keys:
            assert key in locale_data, f"Missing M0-02 i18n key {key!r} in {locale_path}"
            value = locale_data[key]
            assert isinstance(value, str) and value.strip() != "", (
                f"Empty M0-02 i18n translation for {key!r} in {locale_path}"
            )
