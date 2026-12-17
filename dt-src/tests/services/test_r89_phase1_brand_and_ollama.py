"""Phase 1 (R89) Regression Tests: Lucern Brand Assets & Capability-Probed Ollama/LM Studio (RT-09, RT-13, RT-14)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import httpx
import pytest

from deeptutor.api import main as api_main
from deeptutor.services.local_runtime_probe import (
    classify_local_model_slots,
    probe_local_runtimes,
    validate_loopback_runtime_url,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_local_runtime_probe_enforces_loopback_only_ssrf_guard() -> None:
    """RT-09 security: local runtime probe must reject non-loopback hosts."""
    assert validate_loopback_runtime_url("http://127.0.0.1:11434/", "http://127.0.0.1:11434") == "http://127.0.0.1:11434"
    assert validate_loopback_runtime_url("http://localhost:1234/v1", "http://127.0.0.1:1234/v1") == "http://localhost:1234/v1"

    for bad in [
        "http://169.254.169.254/latest/meta-data",
        "http://192.168.1.50:11434",
        "https://evil.example.com",
        "file:///etc/passwd",
    ]:
        with pytest.raises(ValueError, match="localhost"):
            validate_loopback_runtime_url(bad, "http://127.0.0.1:11434")


def test_local_runtime_probe_classifies_slots_and_flags_4096_ctx_truncation(monkeypatch) -> None:
    """RT-09: classifies Chat/Embed/Vision and warns on Ollama default 4096 num_ctx."""
    assert classify_local_model_slots("bge-m3:latest") == ["embedding"]
    assert classify_local_model_slots("qwen2.5vl:7b") == ["chat", "vision"]
    assert classify_local_model_slots("qwen2.5:14b") == ["chat"]

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/api/tags"):
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "qwen2.5:14b", "size": 9_000_000_000, "details": {"parameter_size": "14B"}},
                        {"name": "bge-m3:latest", "size": 1_200_000_000, "details": {"parameter_size": "568M"}},
                        {"name": "qwen2.5vl:7b", "size": 5_000_000_000, "details": {"parameter_size": "7B"}},
                    ]
                },
            )
        if url.endswith("/api/ps"):
            return httpx.Response(200, json={"models": []})
        if url.endswith("/api/show"):
            body = json.loads(request.content.decode("utf-8"))
            name = body.get("name", "")
            if "vl" in name:
                return httpx.Response(
                    200,
                    json={
                        "capabilities": ["completion", "vision"],
                        "model_info": {"qwen2vl.context_length": 32768},
                        "parameters": "",
                    },
                )
            if "bge" in name:
                return httpx.Response(200, json={"capabilities": ["embedding"], "model_info": {}})
            return httpx.Response(
                200,
                json={
                    "capabilities": ["completion"],
                    "model_info": {"qwen2.context_length": 32768},
                    "parameters": "",
                },
            )
        if url.endswith("/v1/models"):
            return httpx.Response(404)
        return httpx.Response(404)

    transport = httpx.MockTransport(_mock_handler)
    orig_client = httpx.AsyncClient
    monkeypatch.setattr(
        "deeptutor.services.local_runtime_probe.httpx.AsyncClient",
        lambda **kwargs: orig_client(transport=transport, timeout=kwargs.get("timeout", 2.0)),
    )

    result = asyncio.run(probe_local_runtimes())
    assert result["detected_any"] is True
    rec = result["recommended"]
    assert rec["runtime"] == "ollama"
    assert rec["chat_model"] == "qwen2.5:14b"
    assert rec["embed_model"] == "bge-m3:latest"
    assert rec["vision_model"] == "qwen2.5vl:7b"
    assert rec["effective_num_ctx"] == 4096
    assert rec["low_context_warning"] is False
    assert rec["verified_16k"] is False
    assert rec["ctx_upgrade_hint"] == ""
    assert len(result["steps"]) == 3


def test_settings_local_runtimes_probe_requires_admin(monkeypatch) -> None:
    """Only admins may invoke /api/settings/local-runtimes/probe."""
    monkeypatch.setattr(
        "deeptutor.api.routers.settings_domains.common.get_current_user",
        lambda: SimpleNamespace(is_admin=False, id="u-learner", username="learner"),
    )
    client = TestClient(api_main.app)
    res_denied = client.get("/api/settings/local-runtimes/probe")
    assert res_denied.status_code == 403

    monkeypatch.setattr(
        "deeptutor.api.routers.settings_domains.common.get_current_user",
        lambda: SimpleNamespace(is_admin=True, id="u-admin", username="admin"),
    )

    async def offline_transport(self, request):
        raise httpx.ConnectError("Local runtime is offline", request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", offline_transport)
    res_ok = client.get("/api/settings/local-runtimes/probe")
    assert res_ok.status_code == 200
    probe = res_ok.json()
    assert probe["detected_any"] is False
    assert {runtime["id"] for runtime in probe["runtimes"]} == {"ollama", "lmstudio"}
    assert all(not runtime["reachable"] for runtime in probe["runtimes"])
    assert probe["runtime_state"] in {"not_installed", "installed_stopped"}
    assert probe["recommended"]["verified_16k"] is False
    assert probe["recommended"]["embed_dimension"] is None


def test_lucern_brand_assets_and_apkg_model_name(tmp_path) -> None:
    """R89-B / RT-14: single-SVG generated assets exist on disk and APKG exports Lucern Basic."""
    brand_dir = REPO_ROOT / "dt-src" / "web" / "public" / "brand"
    desktop_root = REPO_ROOT / "dt-src" / "apps" / "desktop"
    desktop_assets = desktop_root / "assets"
    for required in [
        brand_dir / "lucern-mark.svg",
        brand_dir / "lucern-mark-light.svg",
        brand_dir / "lucern-wordmark.svg",
        brand_dir / "favicon-16x16.png",
        brand_dir / "favicon-32x32.png",
        brand_dir / "favicon.ico",
        brand_dir / "apple-touch-icon.png",
        brand_dir / "lucern-192.png",
        brand_dir / "lucern-512.png",
        desktop_assets / "icon.ico",
        desktop_assets / "icon.icns",
        desktop_assets / "icon.png",
        desktop_assets / "mark.png",
        desktop_assets / "wordmark.png",
        desktop_root / "platforms" / "windows-x64" / "local-launcher" / "native" / "brand-mark.png",
    ]:
        assert required.is_file(), f"Missing generated Lucern brand asset: {required}"
        assert required.stat().st_size > 100

    assert (desktop_assets / "icon.icns").read_bytes()[:4] == b"icns"
    desktop_pkg = json.loads((desktop_root / "package.json").read_text(encoding="utf-8"))
    assert desktop_pkg["productName"] == "Lucern"
    assert desktop_pkg["name"] == "lucern-desktop"
    assert "name: 'Lucern'" in (desktop_root / "scripts" / "lib" / "stage.mjs").read_text(encoding="utf-8")
    assert 'public const string AppName = "Lucern";' in (
        desktop_root / "platforms" / "windows-x64" / "setup-ui" / "LucernSetup.cs"
    ).read_text(encoding="utf-8")
    assert "label: 'Lucern'" in (desktop_root / "src" / "main.mjs").read_text(encoding="utf-8")
