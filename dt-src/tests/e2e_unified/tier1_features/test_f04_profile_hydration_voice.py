"""Tier 1 Feature Tests — F4: Learning Profile API, Hydration & Voice <40ms Structurer."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from types import SimpleNamespace
from typing import Any


def _start_local_stt_server(transcript: str) -> tuple[ThreadingHTTPServer, int]:
    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or "0")
            if length > 0:
                self.rfile.read(length)
            body = json.dumps({"text": transcript}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def _configure_local_stt(client: Any, port: int) -> None:
    resp = client.post(
        "/api/settings/apply/provider",
        json={
            "service": "stt",
            "profile": {
                "id": "local-vllm-stt",
                "name": "Local vLLM STT",
                "binding": "vllm",
                "base_url": f"http://127.0.0.1:{port}/v1",
                "api_key": "",
                "models": [
                    {
                        "id": "whisper-local",
                        "name": "Whisper Local",
                        "model": "whisper-local",
                    }
                ],
            },
            "active_model_id": "whisper-local",
            "activate": True,
        },
    )
    assert resp.status_code == 200, resp.text


def test_learning_profile_get_put_scopes_across_roles_zero_403(e2e_auth_app) -> None:
    app = e2e_auth_app
    app.seed_user("admin_u", role="admin")
    app.seed_user("std_u", role="user")
    app.seed_user("lrn_u", role="learner")

    for uname in ("admin_u", "std_u", "lrn_u"):
        hdrs = app.make_headers(uname)
        get_resp = app.client.get("/api/settings/learning-profile?scope=effective", headers=hdrs)
        assert get_resp.status_code == 200, f"{uname}: {get_resp.text}"
        body = get_resp.json()
        assert body["scope"] == "effective"
        assert body["effective"]["cognitive_band"] == "undergrad_exam"

        put_acc = app.client.put(
            "/api/settings/learning-profile",
            headers=hdrs,
            json={
                "scope": "account",
                "initialized": True,
                "cognitive_band": "foundational",
                "sub_band": "junior_high",
                "ui_surface_preset": "focused_study",
                "learning_worldview": {"preset": "cafe_ops", "custom_domain": ""},
            },
        )
        assert put_acc.status_code == 200, f"{uname}: {put_acc.text}"
        assert put_acc.json()["account"]["cognitive_band"] == "foundational"
        assert put_acc.json()["effective"]["source_scope"] == "account"

    lrn_hdrs = app.make_headers("lrn_u")
    put_ws = app.client.put(
        "/api/settings/learning-profile",
        headers=lrn_hdrs,
        json={
            "scope": "workspace",
            "cognitive_band": "research_pro",
            "ui_surface_preset": "research_studio",
        },
    )
    assert put_ws.status_code == 200, put_ws.text
    ws_data = put_ws.json()
    assert ws_data["workspace"]["cognitive_band"] == "research_pro"
    assert ws_data["effective"]["source_scope"] == "workspace"
    assert ws_data["effective"]["cognitive_band"] == "research_pro"

    acc_only = app.client.get("/api/settings/learning-profile?scope=account", headers=lrn_hdrs)
    assert acc_only.status_code == 200
    assert acc_only.json()["account"]["cognitive_band"] == "foundational"

    clear_ws = app.client.put(
        "/api/settings/learning-profile",
        headers=lrn_hdrs,
        json={"scope": "workspace", "clear": True},
    )
    assert clear_ws.status_code == 200
    assert clear_ws.json()["effective"]["cognitive_band"] == "foundational"
    assert clear_ws.json()["effective"]["source_scope"] == "account"


def test_onboarding_readiness_hydration_and_band_ordered_sample_packs(e2e_client) -> None:
    client, _env = e2e_client

    client.put(
        "/api/settings/learning-profile",
        json={"scope": "account", "initialized": True, "cognitive_band": "foundational"},
    )
    r_found = client.get("/api/settings/onboarding/readiness?probe_local=false")
    assert r_found.status_code == 200, r_found.text
    d_found = r_found.json()
    assert d_found["cognitive_profile"]["cognitive_band"] == "foundational"
    assert d_found["cognitive_profile"]["initialized"] is True
    assert d_found["sample_packs"][0] == "stem_math"

    client.put(
        "/api/settings/learning-profile",
        json={"scope": "account", "initialized": True, "cognitive_band": "undergrad_exam"},
    )
    r_exam = client.get("/api/settings/onboarding/readiness?probe_local=false")
    assert r_exam.status_code == 200
    assert r_exam.json()["sample_packs"][0] == "exam_cert"

    client.put(
        "/api/settings/learning-profile",
        json={"scope": "account", "initialized": True, "cognitive_band": "research_pro"},
    )
    r_pro = client.get("/api/settings/onboarding/readiness?probe_local=false")
    assert r_pro.status_code == 200
    assert r_pro.json()["sample_packs"][0] == "humanities_reading"


def test_dashboard_continue_learning_hydration(e2e_client) -> None:
    client, _env = e2e_client

    client.put(
        "/api/settings/learning-profile",
        json={
            "scope": "account",
            "initialized": True,
            "cognitive_band": "research_pro",
            "ui_surface_preset": "research_studio",
        },
    )
    resp = client.get("/api/dashboard/continue-learning")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["cognitive_profile"]["initialized"] is True
    assert body["cognitive_profile"]["cognitive_band"] == "research_pro"
    assert body["cognitive_profile"]["ui_surface_preset"] == "research_studio"
    assert body["sample_packs"][0] == "humanities_reading"


def test_voice_capabilities_reports_stt_tier_and_is_local(e2e_client) -> None:
    client, _env = e2e_client

    before = client.get("/api/voice/capabilities")
    assert before.status_code == 200, before.text
    before_json = before.json()
    assert before_json["stt_tier"] in {"none", "browser_fallback", "local_endpoint", "cloud"}
    assert isinstance(before_json["stt_is_local"], bool)

    _configure_local_stt(client, 18999)

    after = client.get("/api/voice/capabilities")
    assert after.status_code == 200, after.text
    after_json = after.json()
    assert after_json["stt_configured"] is True
    assert after_json["stt_tier"] == "local_endpoint"
    assert after_json["stt_is_local"] is True


def test_voice_stt_local_endpoint_happy_path(e2e_client) -> None:
    client, _env = e2e_client
    server, port = _start_local_stt_server("本地语音转写完成")
    try:
        _configure_local_stt(client, port)
        resp = client.post(
            "/api/voice/stt",
            files={"file": ("question.webm", b"RIFF0000WAVEfmt ", "audio/webm")},
            data={"language": "zh"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"text": "本地语音转写完成"}
    finally:
        server.shutdown()
        server.server_close()


def test_voice_structure_question_3_elements_and_rule_fallback(e2e_client, monkeypatch) -> None:
    from openai.resources.chat.completions import AsyncCompletions

    client, _env = e2e_client

    async def _fail_llm(self: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("Offline fallback verification")

    monkeypatch.setattr(AsyncCompletions, "create", _fail_llm)

    zh_resp = client.post(
        "/api/voice/structure-question",
        json={
            "transcript": "我已知条件概率是缩小样本空间，但是为什么独立和互斥不能同时成立，请问怎么判断？",
            "language": "zh",
        },
    )
    assert zh_resp.status_code == 200, zh_resp.text
    zh_data = zh_resp.json()
    assert zh_data["used_llm"] is False
    assert zh_data["known"]
    assert zh_data["stuck_point"]
    assert zh_data["goal"]
    assert "【已知】" in zh_data["formatted_prompt"]
    assert "【卡点】" in zh_data["formatted_prompt"]
    assert "【目标】" in zh_data["formatted_prompt"]

    en_resp = client.post(
        "/api/voice/structure-question",
        json={
            "transcript": "I already know the chain rule, but I am confused about Jacobian scaling, how should I check it?",
            "language": "en",
        },
    )
    assert en_resp.status_code == 200, en_resp.text
    en_data = en_resp.json()
    assert en_data["used_llm"] is False
    assert "Known:" in en_data["formatted_prompt"]
    assert "Stuck point:" in en_data["formatted_prompt"]
    assert "Goal:" in en_data["formatted_prompt"]

    apply_llm = client.post(
        "/api/settings/apply/provider",
        json={
            "service": "llm",
            "profile": {
                "id": "e2e-openai-llm",
                "name": "E2E OpenAI",
                "binding": "openai",
                "base_url": "https://api.openai.com/v1",
                "api_key": "sk-test",
                "models": [
                    {
                        "id": "gpt-4o-mini",
                        "name": "gpt-4o-mini",
                        "model": "gpt-4o-mini",
                    }
                ],
            },
            "active_model_id": "gpt-4o-mini",
            "activate": True,
        },
    )
    assert apply_llm.status_code == 200, apply_llm.text

    async def _ok_llm(self: Any, **_kwargs: Any) -> Any:
        content = '{"known": "chain rule", "stuck_point": "Jacobian scaling", "goal": "verify sign"}'
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=content, tool_calls=None),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(prompt_tokens=8, completion_tokens=8, total_tokens=16),
        )

    monkeypatch.setattr(AsyncCompletions, "create", _ok_llm)
    llm_resp = client.post(
        "/api/voice/structure-question",
        json={
            "transcript": "I already know the chain rule, but I am confused about Jacobian scaling.",
            "language": "en",
        },
    )
    assert llm_resp.status_code == 200, llm_resp.text
    llm_data = llm_resp.json()
    assert llm_data["used_llm"] is True
    assert llm_data["known"] == "chain rule"
    assert llm_data["stuck_point"] == "Jacobian scaling"
    assert llm_data["goal"] == "verify sign"
