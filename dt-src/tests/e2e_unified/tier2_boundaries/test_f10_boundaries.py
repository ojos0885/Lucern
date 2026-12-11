"""Tier 2 boundary, negative, and security tests for F10 (Security Perimeter, Multi-User & Surface Contracts)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.e2e_unified.helpers import seed_reading_material


def test_f10_local_origin_host_guard_blocks_untrusted_host_origin_cross_site_and_415(
    e2e_client,
) -> None:
    """LocalOriginHostGuardMiddleware rejects untrusted Host, bad Origin, cross-site fetch, and form 415."""
    client, _env = e2e_client

    bad_host = client.get("/health/live", headers={"Host": "evil.attacker.example"})
    assert bad_host.status_code == 403

    bad_origin = client.put(
        "/api/settings/ui",
        headers={"Origin": "https://evil.attacker.example"},
        json={"theme": "dark"},
    )
    assert bad_origin.status_code == 403

    cross_site = client.put(
        "/api/settings/ui",
        headers={"Sec-Fetch-Site": "cross-site"},
        json={"theme": "dark"},
    )
    assert cross_site.status_code == 403

    form_csrf = client.post(
        "/api/settings/mcp",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        content=b"cmd=evil",
    )
    assert form_csrf.status_code == 415


def test_f10_workspace_header_vs_query_mismatch_400_and_unknown_workspace_404(
    e2e_client,
    isolated_workspace: dict,
) -> None:
    """Conflicting X-DeepTutor-Workspace vs ?dt_workspace returns 400; unknown workspace returns 404."""
    client = isolated_workspace["client"]
    ws_id = isolated_workspace["workspace_id"]

    mismatch = client.get(
        "/api/reading/materials?dt_workspace=other_ws_id",
        headers={"X-DeepTutor-Workspace": ws_id},
    )
    assert mismatch.status_code == 400

    unknown = client.get(
        "/api/reading/materials",
        headers={"X-DeepTutor-Workspace": "ws_does_not_exist_999"},
    )
    assert unknown.status_code == 404


def test_f10_learner_blocked_on_admin_and_non_allowlisted_settings_403(
    e2e_auth_app,
) -> None:
    """Learner accounts receive 403 on admin/non-allowlisted /api/settings/* while keeping /learning-profile."""
    e2e_auth_app.seed_user("learner_sec", role="learner")
    headers = e2e_auth_app.make_headers("learner_sec")

    for method, path, kwargs in (
        ("GET", "/api/settings", {}),
        ("POST", "/api/settings/backup/export?profile=full", {}),
        (
            "PUT",
            "/api/settings/chat-attachments",
            {"json": {"max_file_mb": 10, "max_total_mb": 20, "max_chars_per_doc": 50000, "max_chars_total": 100000}},
        ),
        ("GET", "/api/settings/diagnostics/bundle/preview", {}),
    ):
        resp = e2e_auth_app.client.request(method, path, headers=headers, **kwargs)
        assert resp.status_code == 403, (method, path, resp.status_code, resp.text)

    allowed = e2e_auth_app.client.get("/api/settings/learning-profile", headers=headers)
    assert allowed.status_code == 200, allowed.text


def test_f10_cross_user_403_reading_mastery(
    e2e_auth_app,
) -> None:
    """Unassigned reading/mastery resources return 403 for cross-user learner access."""
    e2e_auth_app.seed_user("bob_iso", role="learner")
    bob_hdrs = e2e_auth_app.make_headers("bob_iso")

    mat = seed_reading_material(
        e2e_auth_app.env,
        title="Admin Material",
        pages_text=["Chapter 1: Private textbook page."],
        material_kind="textbook",
        owner_user_id="local-admin",
    )
    assert (
        e2e_auth_app.client.get(
            f"/api/reading/materials/{mat['material_id']}",
            headers=bob_hdrs,
        ).status_code
        == 403
    )
    assert (
        e2e_auth_app.client.get(
            "/api/mastery-paths/topics/foreign_book_01/sessions",
            headers=bob_hdrs,
        ).status_code
        == 403
    )


def test_f10_zero_pymupdf_or_fitz_imports_across_deeptutor() -> None:
    """C7: AST scan across all of deeptutor/ confirms zero pymupdf or fitz imports."""
    pkg_root = Path(__file__).resolve().parents[3] / "deeptutor"
    assert pkg_root.is_dir()

    forbidden = {"fitz", "pymupdf"}
    offenders: list[str] = []
    for py_file in pkg_root.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0].lower() in forbidden:
                        offenders.append(f"{py_file}:{node.lineno}:{alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.split(".")[0].lower() in forbidden:
                    offenders.append(f"{py_file}:{node.lineno}:{node.module}")

    assert offenders == []
