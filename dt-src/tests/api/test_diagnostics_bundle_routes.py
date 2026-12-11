"""Exercise the local admin ZIP and preview surfaces through the installed ASGI app."""

import io
import zipfile

import httpx
import pytest


@pytest.fixture
def diagnostics_app(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "workspace"))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "workspace/data"))
    monkeypatch.setenv("LUCERN_VAULT_PATH", str(tmp_path / "vault/kek.json"))
    from deeptutor.api import main
    from deeptutor.api.routers import auth

    monkeypatch.setattr(auth, "AUTH_ENABLED", False)
    return main.app


def _client(app):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 42420)),
        base_url="http://localhost",
        trust_env=False,
    )


@pytest.mark.asyncio
async def test_local_preview_and_verified_zip(diagnostics_app):
    options = {"include_beta_telemetry": False, "include_logs": False}
    base = "/api/settings/diagnostics/bundle"
    async with _client(diagnostics_app) as api:
        preview = await api.get(base + "/preview", params=options)
        assert preview.status_code == 200, preview.text
        assert preview.headers["cache-control"] == "no-store"
        assert preview.json()["redaction_gate"]["zero_leak_verified"]
        assert "manifest.json" in {item["name"] for item in preview.json()["members"]}
        archive = await api.post(base + "/export", json=options)
        assert archive.status_code == 200, archive.content[:200]
        assert archive.headers["cache-control"] == "no-store"
        assert archive.headers["content-type"] == "application/zip"
        assert "lucern-diagnostics-" in archive.headers["content-disposition"]
        with zipfile.ZipFile(io.BytesIO(archive.content)) as files:
            assert files.testzip() is None and "manifest.json" in files.namelist()


@pytest.mark.asyncio
async def test_diagnostics_rejects_untrusted_requests_and_suppresses_blocked_content(
    diagnostics_app, monkeypatch
):
    from deeptutor.services.diagnostics.bundle import (
        DiagnosticsBundleBuilder,
        DiagnosticsRedactionGateError,
    )

    def blocked(_self, **_kwargs):
        raise DiagnosticsRedactionGateError("manifest.json", "fixture-only")

    monkeypatch.setattr(DiagnosticsBundleBuilder, "export", blocked)
    path = "/api/settings/diagnostics/bundle/export"
    async with _client(diagnostics_app) as api:
        foreign = await api.post(path, json={}, headers={"Origin": "https://foreign.invalid"})
        assert foreign.status_code == 403
        paired = await api.post(path, json={}, headers={"Authorization": "Bearer dt_lan_unissued"})
        assert paired.status_code in (401, 403)
        denied = await api.post(path, json={})
        assert denied.status_code == 500 and denied.json()["code"] == "diagnostics_redaction_gate_blocked"
        assert "fixture-only" not in denied.text and "content-disposition" not in denied.headers
        marker = "invalid-sensitive-fixture"
        invalid = await api.post(path, json={"desktop_log_tail": {marker: marker}})
        assert invalid.status_code == 422 and marker not in invalid.text
