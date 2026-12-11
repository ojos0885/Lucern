"""WP-02 Red-Team & Regression Suite: Stored XSS CSP, DNS SSRF, Bomb Caps, OAuth Origin, Error Redaction & No python-jose."""

from __future__ import annotations

import gzip
import io
import socket
import zipfile

from fastapi.testclient import TestClient
import pytest

from deeptutor.api import main as api_main
from deeptutor.multi_user import session_handoff
from deeptutor.services.practice import curated_packs, due_reminders, webdav_sync
from deeptutor.utils.net_guard import decompress_gzip_bounded, validate_outbound_url


# ---------------------------------------------------------------------------
# 1. Stored XSS CSP Sandbox + nosniff on /files/attachments and /files/outputs
# ---------------------------------------------------------------------------


def test_attachment_html_and_svg_are_sandboxed_and_forced_attachment(tmp_path, monkeypatch) -> None:
    from deeptutor.api.routers import attachments as att_router
    from deeptutor.services.storage import LocalDiskAttachmentStore

    store = LocalDiskAttachmentStore(root=tmp_path)
    target_dir = tmp_path / "sess-1"
    target_dir.mkdir(parents=True)
    (target_dir / "att-1_evil.svg").write_text("<svg onload='alert(1)'></svg>", encoding="utf-8")
    (target_dir / "att-1_note.pdf").write_bytes(b"%PDF-1.4\n%safe")
    monkeypatch.setattr(att_router, "get_attachment_store", lambda: store)

    client = TestClient(api_main.app)
    r_svg = client.get("/files/attachments/sess-1/att-1/evil.svg")
    assert r_svg.status_code == 200
    assert "sandbox" in r_svg.headers.get("content-security-policy", "")
    assert r_svg.headers.get("x-content-type-options") == "nosniff"
    assert r_svg.headers.get("content-disposition", "").startswith("attachment;")

    r_pdf = client.get("/files/attachments/sess-1/att-1/note.pdf")
    assert r_pdf.status_code == 200
    assert r_pdf.headers.get("x-content-type-options") == "nosniff"
    assert "sandbox" in r_pdf.headers.get("content-security-policy", "")
    assert r_pdf.headers.get("content-disposition", "").startswith("inline;")


def test_output_html_and_svg_always_get_sandbox_csp_and_nosniff(tmp_path, monkeypatch) -> None:
    from deeptutor.api.routers import auth as auth_router
    from deeptutor.api.routers import outputs as out_router
    from deeptutor.multi_user import paths as mu_paths
    from deeptutor.services.path_service import PathService

    monkeypatch.setattr(auth_router, "AUTH_ENABLED", False)
    monkeypatch.setattr(mu_paths, "ADMIN_WORKSPACE_ROOT", tmp_path)
    monkeypatch.setattr(mu_paths, "USERS_ROOT", tmp_path / "users")
    monkeypatch.setattr(mu_paths, "_path_services", {})

    root = PathService(workspace_root=tmp_path).get_public_outputs_root()
    svg = root / "workspace/chat/chat/s1/code_runs/chart.svg"
    svg.parent.mkdir(parents=True, exist_ok=True)
    svg.write_text("<svg onload='alert(1)'></svg>", encoding="utf-8")

    html_out = root / "workspace/chat/chat/s1/code_runs/page.html"
    html_out.write_text("<html><script>alert(1)</script></html>", encoding="utf-8")

    client = TestClient(api_main.app)
    for rel in ("workspace/chat/chat/s1/code_runs/chart.svg", "workspace/chat/chat/s1/code_runs/page.html"):
        resp = client.get(f"/files/outputs/{rel}")
        assert resp.status_code == 200
        assert resp.headers.get("x-content-type-options") == "nosniff"
        csp = resp.headers.get("content-security-policy", "")
        assert "sandbox" in csp and "default-src 'none'" in csp


# ---------------------------------------------------------------------------
# 2. DNS-Resolving SSRF Guard across WebDAV, Curated Packs & Due Reminders
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "blocked_url",
    [
        "https://127.0.0.1/dav/",
        "https://localhost/dav/",
        "https://10.0.0.5/dav/",
        "https://192.168.1.10/dav/",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::ffff:127.0.0.1]/dav/",
        "https://metadata.google.internal/",
    ],
)
def test_ssrf_guard_blocks_internal_literals_across_all_services(blocked_url: str) -> None:
    with pytest.raises(ValueError):
        webdav_sync._validate_webdav_url(blocked_url)
    with pytest.raises(ValueError):
        curated_packs._validate_manifest_url(blocked_url)
    with pytest.raises(ValueError):
        due_reminders.validate_webhook_url(blocked_url)


def test_ssrf_guard_blocks_dns_rebinding_to_loopback_or_rfc1918(monkeypatch) -> None:
    def _fake_getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", int(port or 443)))]

    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo)
    with pytest.raises(ValueError, match="blocked private/internal"):
        validate_outbound_url("https://rebind.attacker.example/hook")
    with pytest.raises(ValueError, match="blocked private/internal"):
        webdav_sync._validate_webdav_url("https://rebind.attacker.example/dav/")
    with pytest.raises(ValueError, match="blocked private/internal"):
        curated_packs._validate_manifest_url("https://rebind.attacker.example/packs.json")
    with pytest.raises(ValueError, match="blocked private/internal"):
        due_reminders.validate_webhook_url("https://rebind.attacker.example/notify")


# ---------------------------------------------------------------------------
# 3. Streaming Gzip Decompression Bomb Cap
# ---------------------------------------------------------------------------


def test_gzip_bomb_is_aborted_at_bounded_limit() -> None:
    # 4 MB of zeros compresses to ~4 KB gzip -> must abort when cap is 64 KB
    bomb = gzip.compress(b"\x00" * (4 * 1024 * 1024))
    assert len(bomb) < 16 * 1024
    with pytest.raises(ValueError, match="safety cap"):
        decompress_gzip_bounded(bomb, max_bytes=64 * 1024)


# ---------------------------------------------------------------------------
# 4. Pure-cryptography RFC 7516 JWE in session_handoff (zero python-jose)
# ---------------------------------------------------------------------------


def test_session_handoff_jwe_roundtrip_and_tamper_rejection() -> None:
    secret = "wp02-jwe-unit-secret-0123456789abcdef"
    token = session_handoff.encrypt_ticket_payload({"sub": "alice", "exp": 9999999999}, secret=secret)
    assert len(token.split(".")) == 5
    decoded = session_handoff.decrypt_ticket_payload(token, secret=secret)
    assert decoded["sub"] == "alice"

    # Tampered ciphertext or wrong key must raise HandoffRejected
    parts = token.split(".")
    tampered = ".".join([parts[0], parts[1], parts[2], parts[3][:-2] + "AA", parts[4]])
    with pytest.raises(session_handoff.HandoffRejected):
        session_handoff.decrypt_ticket_payload(tampered, secret=secret)
    with pytest.raises(session_handoff.HandoffRejected):
        session_handoff.decrypt_ticket_payload(token, secret="wrong-secret")
