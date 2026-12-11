"""Tier 2 boundary, negative, and security tests for F4 (Learning Profile API, Hydration & Voice)."""

from __future__ import annotations

from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sqlite3
import threading
from typing import Any

from deeptutor.multi_user.paths import get_account_path_service, user_context
from deeptutor.services.config import get_model_catalog_service


class _LocalSttHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length > 0:
            self.rfile.read(length)
        body = json.dumps({"text": "local loopback stt transcript"}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


def test_f04_put_learning_profile_rejects_xss_control_chars_length_and_enums(e2e_client) -> None:
    """PUT /api/settings/learning-profile enforces 422 on XSS, control chars, >60 chars, and invalid enums."""
    client, _env = e2e_client

    for bad_payload in (
        {"scope": "account", "learning_worldview": {"preset": "custom", "custom_domain": "<script>x</script>"}},
        {"scope": "account", "learning_worldview": {"preset": "custom", "custom_domain": "cafe>ops"}},
        {"scope": "account", "learning_worldview": {"preset": "custom", "custom_domain": "bad\x00domain"}},
        {"scope": "account", "learning_worldview": {"preset": "custom", "custom_domain": "bad\ndomain"}},
        {"scope": "account", "learning_worldview": {"preset": "custom", "custom_domain": "a" * 61}},
        {"scope": "account", "cognitive_band": "genius_mode"},
        {"scope": "account", "sub_band": "phd_track"},
        {"scope": "account", "ui_surface_preset": "arcade_mode"},
        {"scope": "account", "learning_worldview": {"preset": "space_opera"}},
        {"scope": "account", "pedagogy_rhythm": {"feynman_first": "always"}},
        {"scope": "account", "pedagogy_rhythm": {"one_bite": "strict"}},
        {"scope": "account", "unknown_extra": True},
    ):
        resp = client.put("/api/settings/learning-profile", json=bad_payload)
        assert resp.status_code == 422, (bad_payload, resp.text)

    max_valid = client.put(
        "/api/settings/learning-profile",
        json={
            "scope": "account",
            "initialized": True,
            "cognitive_band": "research_pro",
            "learning_worldview": {"preset": "custom", "custom_domain": "d" * 60},
        },
    )
    assert max_valid.status_code == 200, max_valid.text
    assert max_valid.json()["effective"]["learning_worldview"]["custom_domain"] == "d" * 60


def test_f04_get_learning_profile_invalid_scope_and_uninitialized_defaults(e2e_client) -> None:
    """GET /api/settings/learning-profile rejects invalid scope (422) and defaults uninitialized to undergrad_exam."""
    client, _env = e2e_client

    bad = client.get("/api/settings/learning-profile?scope=invalid")
    assert bad.status_code == 422

    default_resp = client.get("/api/settings/learning-profile?scope=effective")
    assert default_resp.status_code == 200, default_resp.text
    eff = default_resp.json()["effective"]
    assert eff["initialized"] is False
    assert eff["cognitive_band"] == "undergrad_exam"
    assert eff["ui_surface_preset"] == "exam_prep"
    assert eff["source_scope"] == "default"


def test_f04_voice_stt_empty_oversize_and_learner_cloud_quota_vs_local_exemption(
    e2e_auth_app,
) -> None:
    """STT returns 400 on 0B, 413 on >25MB, 429 after 100 cloud calls for learner, and 200 for local STT."""
    e2e_auth_app.seed_user("learner1", role="learner")
    headers = e2e_auth_app.make_headers("learner1")

    empty_resp = e2e_auth_app.client.post(
        "/api/voice/stt",
        headers=headers,
        files={"file": ("empty.webm", b"", "audio/webm")},
    )
    assert empty_resp.status_code == 400

    oversize_resp = e2e_auth_app.client.post(
        "/api/voice/stt",
        headers=headers,
        files={"file": ("huge.webm", b"x" * (25 * 1024 * 1024 + 1), "audio/webm")},
    )
    assert oversize_resp.status_code == 413

    # Seed learner1's daily voice usage at 100 (limit)
    from deeptutor.multi_user.identity import get_user
    from deeptutor.multi_user.models import CurrentUser
    from deeptutor.multi_user.paths import scope_for_user

    rec = get_user("learner1")
    assert rec is not None
    learner_obj = CurrentUser(
        id=str(rec["id"]),
        username="learner1",
        role="user",
        scope=scope_for_user(str(rec["id"]), is_admin=False),
    )
    with user_context(learner_obj):
        acct_settings_dir = get_account_path_service().get_settings_dir()
    acct_settings_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.now(timezone.utc).date().isoformat()
    with sqlite3.connect(acct_settings_dir / "voice_usage.sqlite3") as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS daily_calls (day TEXT PRIMARY KEY, used INTEGER NOT NULL)")
        conn.execute("INSERT OR REPLACE INTO daily_calls(day, used) VALUES (?, 100)", (today,))
        conn.commit()

    catalog_svc = get_model_catalog_service()
    base_catalog = catalog_svc.load()
    base_catalog.setdefault("services", {})["stt"] = {
        "active_profile_id": "cloud_stt",
        "profiles": [
            {
                "id": "cloud_stt",
                "name": "OpenAI Cloud",
                "binding": "openai",
                "base_url": "https://api.openai.com/v1",
                "api_key": "sk-test-cloud",
                "models": [{"id": "gpt-4o-mini-transcribe", "model": "gpt-4o-mini-transcribe"}],
                "active_model_id": "gpt-4o-mini-transcribe",
            }
        ],
    }
    catalog_svc.save(base_catalog)

    quota_resp = e2e_auth_app.client.post(
        "/api/voice/stt",
        headers=headers,
        files={"file": ("clip.webm", b"RIFF0000WAVEfmt ", "audio/webm")},
    )
    assert quota_resp.status_code == 429, quota_resp.text

    server = ThreadingHTTPServer(("127.0.0.1", 0), _LocalSttHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_catalog["services"]["stt"] = {
            "active_profile_id": "local_stt",
            "profiles": [
                {
                    "id": "local_stt",
                    "name": "Local Whisper",
                    "binding": "openai",
                    "base_url": f"http://127.0.0.1:{port}/v1",
                    "api_key": "sk-local",
                    "models": [{"id": "whisper-1", "model": "whisper-1"}],
                    "active_model_id": "whisper-1",
                }
            ],
        }
        catalog_svc.save(base_catalog)

        local_resp = e2e_auth_app.client.post(
            "/api/voice/stt",
            headers=headers,
            files={"file": ("clip.webm", b"RIFF0000WAVEfmt ", "audio/webm")},
        )
        assert local_resp.status_code == 200, local_resp.text
        assert local_resp.json()["text"] == "local loopback stt transcript"
    finally:
        server.shutdown()
        server.server_close()


def test_f04_voice_structure_question_boundaries_and_extra_fields(e2e_client) -> None:
    """POST /api/voice/structure-question rejects <4 chars, >4000 chars, bad language, and extra fields."""
    client, _env = e2e_client

    for bad_body in (
        {"transcript": "abc"},
        {"transcript": "  xy  "},
        {"transcript": "x" * 4001},
        {"transcript": "valid transcript", "context_excerpt": "c" * 1201},
        {"transcript": "valid transcript", "language": "de"},
        {"transcript": "valid transcript", "unexpected": "field"},
    ):
        resp = client.post("/api/voice/structure-question", json=bad_body)
        assert resp.status_code == 422, (bad_body, resp.text)

    min_ok = client.post(
        "/api/voice/structure-question",
        json={"transcript": "abcd", "language": "en"},
    )
    assert min_ok.status_code == 200, min_ok.text
    assert min_ok.json()["used_llm"] is False


def test_f04_blueprint_shorthand_urls_404_vs_real_mounted_routes(e2e_client) -> None:
    """E1: Shorthand URLs /api/onboarding/readiness and /api/learning/continue 404; real mounts 200."""
    client, _env = e2e_client

    assert client.get("/api/onboarding/readiness").status_code == 404
    assert client.get("/api/learning/continue").status_code == 404

    readiness = client.get("/api/settings/onboarding/readiness?probe_local=false")
    assert readiness.status_code == 200, readiness.text

    cont = client.get("/api/dashboard/continue-learning")
    assert cont.status_code == 200, cont.text
