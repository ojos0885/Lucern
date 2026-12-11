"""E1 T3 Natural Voice Quickwin — backend & security contract tests."""

from __future__ import annotations

from contextlib import contextmanager
import importlib.util
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api import local_origin_guard
from deeptutor.api.routers import auth as auth_router
from deeptutor.api.routers import voice as voice_router
from deeptutor.api.routers.settings_domains import common as settings_common
from deeptutor.multi_user.context import reset_current_user, set_current_user
from deeptutor.multi_user.models import CurrentUser, UserScope
from deeptutor.services.config import provider_runtime
from deeptutor.services.config.model_catalog import ModelCatalogService
from deeptutor.services.config.settings_draft import SettingsDraftService
from deeptutor.services.voice.base import build_auth_headers
from deeptutor.services.voice.local_g2p import (
    _FALLBACK_COMMON_HANZI_PINYIN,
    _pinyin_syllable_to_kokoro,
    text_to_kokoro_phonemes,
)
from deeptutor.services.voice.options import voice_options


@contextmanager
def _as_user(user: CurrentUser):
    tok = set_current_user(user)
    try:
        yield
    finally:
        reset_current_user(tok)


def test_local_g2p_pypinyin_and_expanded_fallback_avoid_de5_degradation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stem_sentence = "今天我们学习微积分导数、线性代数特征值与概率密度函数。"
    daily_sentence = "请打开课本第三章，认真思考并回答这个问题。"

    # 1. With pypinyin available (normal env)
    ph_pypinyin = text_to_kokoro_phonemes(stem_sentence, language="zh")
    assert ph_pypinyin
    assert "ㄉㄜ5" not in ph_pypinyin

    # 2. Without pypinyin or misaki (clean-room fallback table only)
    real_find_spec = importlib.util.find_spec

    def no_pypinyin_find_spec(name: str, package: str | None = None):
        if name in {"pypinyin", "misaki"}:
            return None
        return real_find_spec(name, package)

    monkeypatch.setattr(importlib.util, "find_spec", no_pypinyin_find_spec)
    ph_fallback_stem = text_to_kokoro_phonemes(stem_sentence, language="zh")
    ph_fallback_daily = text_to_kokoro_phonemes(daily_sentence, language="zh")

    assert len(_FALLBACK_COMMON_HANZI_PINYIN) >= 1500
    assert ph_fallback_stem and len(ph_fallback_stem) > 10
    assert ph_fallback_daily and len(ph_fallback_daily) > 10
    # Neither sentence contains '的'; fallback must have ZERO 'de5' ('ㄉㄜ5') degradation.
    assert "ㄉㄜ5" not in ph_fallback_stem
    assert "ㄉㄜ5" not in ph_fallback_daily
    assert _pinyin_syllable_to_kokoro("lv4").startswith("ㄌㄩ")
    assert _pinyin_syllable_to_kokoro("yo1").startswith("ㄧㄛ")


def test_local_openai_tts_provider_and_options_contract() -> None:
    spec = provider_runtime.TTS_PROVIDERS["local_openai_tts"]
    assert spec.adapter == "openai_compat"
    assert spec.auth_style == "none"
    assert spec.default_model == "tts-1"
    assert spec.default_api_base == "http://127.0.0.1:8080/v1"
    assert spec.is_local is True

    catalog = {
        "version": 1,
        "connections": [],
        "services": {
            "tts": {
                "active_profile_id": "local-tts",
                "active_model_id": "m1",
                "profiles": [
                    {
                        "id": "local-tts",
                        "binding": "local_openai_tts",
                        "base_url": "http://127.0.0.1:8880/v1",
                        "api_key": "",
                        "models": [{"id": "m1", "model": "kokoro", "voice": "zf_001"}],
                    }
                ],
            }
        },
    }
    cfg = provider_runtime.resolve_tts_runtime_config(catalog=catalog)
    assert cfg.provider_name == "local_openai_tts"
    assert cfg.auth_style == "none"
    assert cfg.api_key == ""
    assert build_auth_headers(cfg.auth_style, cfg.api_key) == {}

    sf_models = [m["id"] for m in voice_options("siliconflow", "tts")["models"]]
    assert sf_models == [
        "FunAudioLLM/CosyVoice2-0.5B",
        "IndexTeam/IndexTTS-2",
        "fishaudio/fish-speech-1.5",
    ]

    ds_models = [m["id"] for m in voice_options("dashscope", "tts")["models"]]
    assert ds_models[0] == "qwen3-tts-flash"
    assert "qwen3-tts-instruct-flash" in ds_models
    assert any(m.startswith("qwen-audio-3.0-tts-") for m in ds_models)


def test_voice_capabilities_reports_quality_and_reusable_providers_without_plaintext_keys(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cat_service = ModelCatalogService(path=tmp_path / "model_catalog.json")
    cat_service.save(
        {
            "version": 1,
            "connections": [
                {
                    "id": "conn-sf",
                    "name": "My SiliconFlow",
                    "provider": "siliconflow",
                    "api_key": "sk-secret-sf-do-not-leak",
                    "base_url": "https://api.siliconflow.cn/v1",
                }
            ],
            "services": {
                "llm": {
                    "active_profile_id": "p-ds",
                    "active_model_id": "m-ds",
                    "profiles": [
                        {
                            "id": "p-ds",
                            "name": "DashScope LLM",
                            "binding": "dashscope",
                            "api_key": "sk-secret-ds-do-not-leak",
                            "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                            "models": [{"id": "m-ds", "model": "qwen-plus"}],
                        }
                    ],
                },
                "tts": {"active_profile_id": None, "active_model_id": None, "profiles": []},
            },
        }
    )
    monkeypatch.setattr(
        "deeptutor.services.config.model_catalog.get_model_catalog_service",
        lambda: cat_service,
    )
    monkeypatch.setattr(provider_runtime, "_is_offline_mode_enabled", lambda: False)
    monkeypatch.setattr(
        provider_runtime,
        "resolve_tts_runtime_config",
        lambda **_: SimpleNamespace(provider_name="os_native"),
    )
    monkeypatch.setattr(
        provider_runtime,
        "resolve_stt_runtime_config",
        lambda: (_ for _ in ()).throw(ValueError("no stt")),
    )

    app = FastAPI()
    app.include_router(voice_router.router, prefix="/api/voice")
    client = TestClient(app)

    resp = client.get("/api/voice/capabilities")
    assert resp.status_code == 200
    body = resp.json()
    assert body["active_voice_quality"] == "os_robotic"
    assert "System Offline Voice" in body["active_tts_label"]
    providers = {item["provider"]: item for item in body["reusable_tts_providers"]}
    assert set(providers.keys()) == {"siliconflow", "dashscope"}
    assert providers["siliconflow"]["has_saved_key"] is True
    assert providers["siliconflow"]["recommended_model"] == "FunAudioLLM/CosyVoice2-0.5B"
    assert providers["dashscope"]["has_saved_key"] is True
    assert providers["dashscope"]["recommended_model"] == "qwen3-tts-flash"

    # Zero plaintext API keys leaked in capabilities response
    raw_text = resp.text
    assert "sk-secret-sf-do-not-leak" not in raw_text
    assert "sk-secret-ds-do-not-leak" not in raw_text
    assert "api_key" not in raw_text


def test_quick_enable_enforces_admin_and_lan_companion_boundary(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cat_service = ModelCatalogService(path=tmp_path / "model_catalog.json")
    cat_service.save({"version": 1, "connections": [], "services": {}})
    draft_service = SettingsDraftService(path=tmp_path / "settings_draft.json")
    monkeypatch.setattr(
        "deeptutor.services.config.model_catalog.get_model_catalog_service",
        lambda: cat_service,
    )
    monkeypatch.setattr(
        "deeptutor.services.config.settings_draft.get_settings_draft_service",
        lambda: draft_service,
    )

    app = FastAPI()
    app.include_router(voice_router.router, prefix="/api/voice")
    client = TestClient(app)

    # 1. Paired LAN companion device (dt_lan_...) must be rejected with 403 even if AUTH_ENABLED=false
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", False)
    tok_lan = local_origin_guard._LAN_COMPANION_DEVICE.set({"device_id": "dt_lan_test"})
    try:
        lan_resp = client.post(
            "/api/voice/quick-enable",
            json={"mode": "local_openai_tts", "base_url": "http://127.0.0.1:8080/v1"},
        )
        assert lan_resp.status_code == 403
    finally:
        local_origin_guard._LAN_COMPANION_DEVICE.reset(tok_lan)

    # 2. Non-admin learner must be rejected with 403
    learner = CurrentUser(
        id="u-learner",
        username="learner",
        role="user",
        scope=UserScope(kind="user", user_id="u-learner", root=tmp_path),
    )
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", True)
    monkeypatch.setattr(
        auth_router,
        "decode_token",
        lambda _token: SimpleNamespace(
            user_id=learner.id,
            username=learner.username,
            role="user",
            device_credential_id="",
        ),
    )
    monkeypatch.setattr(auth_router, "user_from_token_payload", lambda _p: learner)
    learner_resp = client.post(
        "/api/voice/quick-enable",
        headers={"Authorization": "Bearer fake-learner-jwt"},
        json={"mode": "local_openai_tts", "base_url": "http://127.0.0.1:8080/v1"},
    )
    assert learner_resp.status_code == 403

    # 3. Also verify common._require_settings_admin() directly blocks non-admin even if dependency bypassed
    with _as_user(learner):
        with pytest.raises(Exception) as exc_info:
            settings_common._require_settings_admin()
        assert getattr(exc_info.value, "status_code", None) == 403


def test_quick_enable_reuse_key_and_ssrf_loopback_validation(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cat_service = ModelCatalogService(path=tmp_path / "model_catalog.json")
    cat_service.save(
        {
            "version": 1,
            "connections": [
                {
                    "id": "conn-sf",
                    "name": "SF",
                    "provider": "siliconflow",
                    "api_key": "sk-sf-real-key-999",
                    "base_url": "https://api.siliconflow.cn/v1",
                }
            ],
            "services": {
                "embedding": {
                    "active_profile_id": "p-emb",
                    "active_model_id": "m-emb",
                    "profiles": [
                        {
                            "id": "p-emb",
                            "name": "Aliyun Emb",
                            "binding": "aliyun",
                            "api_key": "sk-ds-real-key-888",
                            "base_url": "https://dashscope.aliyuncs.com/api/v1/embeddings",
                            "models": [{"id": "m-emb", "model": "qwen3-vl-embedding"}],
                        }
                    ],
                },
                "tts": {"active_profile_id": None, "active_model_id": None, "profiles": []},
            },
        }
    )
    draft_service = SettingsDraftService(path=tmp_path / "settings_draft.json")
    monkeypatch.setattr(
        "deeptutor.services.config.model_catalog.get_model_catalog_service",
        lambda: cat_service,
    )
    monkeypatch.setattr(
        "deeptutor.services.config.settings_draft.get_settings_draft_service",
        lambda: draft_service,
    )
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", False)

    app = FastAPI()
    app.include_router(voice_router.router, prefix="/api/voice")
    client = TestClient(app)

    # 1. Reuse SiliconFlow key -> FunAudioLLM/CosyVoice2-0.5B, 0 key echo
    sf_resp = client.post(
        "/api/voice/quick-enable",
        json={"mode": "reuse_key", "provider": "siliconflow"},
    )
    assert sf_resp.status_code == 200
    sf_data = sf_resp.json()
    assert sf_data["model"] == "FunAudioLLM/CosyVoice2-0.5B"
    assert sf_data["active_voice_quality"] == "neural_cloud"
    assert "sk-sf-real-key-999" not in sf_resp.text

    # 2. Reuse DashScope key -> must select qwen3-tts-flash (even if cosyvoice-v2 hint is passed)
    ds_resp = client.post(
        "/api/voice/quick-enable",
        json={"mode": "reuse_key", "provider": "dashscope", "model": "cosyvoice-v2"},
    )
    assert ds_resp.status_code == 200
    ds_data = ds_resp.json()
    assert ds_data["model"] == "qwen3-tts-flash"
    assert ds_data["active_voice_quality"] == "neural_cloud"
    assert "sk-ds-real-key-888" not in ds_resp.text
    resolved_ds = provider_runtime.resolve_tts_runtime_config(catalog=cat_service.load())
    assert resolved_ds.base_url == "https://dashscope.aliyuncs.com/api/v1"
    assert resolved_ds.api_key == "sk-ds-real-key-888"

    # 3. SSRF protection on local_openai_tts: reject non-loopback targets
    for bad_url in (
        "http://169.254.169.254/latest/meta-data",
        "http://192.168.1.50:8080/v1",
        "http://10.0.0.5:8080/v1",
        "https://evil.example.com/v1",
        "http://127.0.0.2:8080/v1",
        "file:///etc/passwd",
        "http://user:pass@127.0.0.1:8080/v1",
    ):
        bad_resp = client.post(
            "/api/voice/quick-enable",
            json={"mode": "local_openai_tts", "base_url": bad_url},
        )
        assert bad_resp.status_code == 400, f"Expected 400 for {bad_url}, got {bad_resp.status_code}"

    # 4. Valid loopback URL succeeds and sets local_openai_endpoint
    for good_url in (
        "http://127.0.0.1:8880/v1/audio/speech",
        "http://localhost:8080/v1",
        "http://[::1]:8080/v1",
    ):
        ok_resp = client.post(
            "/api/voice/quick-enable",
            json={"mode": "local_openai_tts", "base_url": good_url, "model": "kokoro"},
        )
        assert ok_resp.status_code == 200, ok_resp.text
        ok_data = ok_resp.json()
        assert ok_data["active_tier"] == "local_openai"
        assert ok_data["active_voice_quality"] == "local_openai_endpoint"


def test_local_openai_tts_tampered_catalog_url_blocked_at_runtime_and_tts_route(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tampered_catalog = {
        "version": 1,
        "connections": [],
        "services": {
            "tts": {
                "active_profile_id": "tampered",
                "active_model_id": "m1",
                "profiles": [
                    {
                        "id": "tampered",
                        "binding": "local_openai_tts",
                        "base_url": "http://169.254.169.254/latest/meta-data",
                        "api_key": "",
                        "models": [{"id": "m1", "model": "tts-1"}],
                    }
                ],
            }
        },
    }
    with pytest.raises(ValueError, match="loopback"):
        provider_runtime.resolve_tts_runtime_config(catalog=tampered_catalog)

    cat_service = ModelCatalogService(path=tmp_path / "model_catalog.json")
    cat_service.save(tampered_catalog)
    monkeypatch.setattr(
        "deeptutor.services.config.model_catalog.get_model_catalog_service",
        lambda: cat_service,
    )
    monkeypatch.setattr(
        provider_runtime,
        "get_model_catalog_service",
        lambda: cat_service,
    )
    monkeypatch.setattr(voice_router, "_reserve_learner_voice_call", lambda: None)

    app = FastAPI()
    app.include_router(voice_router.router, prefix="/api/voice")
    client = TestClient(app)
    resp = client.post("/api/voice/tts", json={"text": "test ssrf"})
    assert resp.status_code == 400
    assert "loopback" in resp.json()["detail"].lower()


def test_tts_endpoint_emits_x_lucern_tts_tier_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_synth(*_args: Any, **_kwargs: Any):
        return b"RIFF\x00\x00\x00\x00WAVE", "audio/wav"

    monkeypatch.setattr(voice_router, "synthesize_speech", fake_synth)
    monkeypatch.setattr(voice_router, "_active_tts_is_local", lambda _hint="": True)

    app = FastAPI()
    app.include_router(voice_router.router, prefix="/api/voice")
    client = TestClient(app)

    for provider_name, base_url, expected_tier in (
        ("os_native", "", "os_native"),
        ("local_onnx", "", "local_onnx"),
        ("local_openai_tts", "http://127.0.0.1:8080/v1", "local_openai"),
        ("siliconflow", "https://api.siliconflow.cn/v1", "cloud"),
    ):
        monkeypatch.setattr(
            provider_runtime,
            "resolve_tts_runtime_config",
            lambda pn=provider_name, bu=base_url, **_: SimpleNamespace(
                provider_name=pn, base_url=bu
            ),
        )
        resp = client.post("/api/voice/tts", json={"text": "测试语音层级"})
        assert resp.status_code == 200
        assert resp.headers.get("X-Lucern-TTS-Tier") == expected_tier


def test_quick_enable_applies_catalog_syncs_draft_and_invalidates_caches(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    initial_catalog = {
        "version": 1,
        "connections": [
            {
                "id": "conn-sf",
                "name": "SF",
                "provider": "siliconflow",
                "api_key": "sk-sf-apply-test-123",
                "base_url": "https://api.siliconflow.cn/v1",
            }
        ],
        "services": {
            "tts": {"active_profile_id": None, "active_model_id": None, "profiles": []},
        },
    }
    cat_service = ModelCatalogService(path=tmp_path / "model_catalog.json")
    cat_service.save(initial_catalog)
    draft_service = SettingsDraftService(path=tmp_path / "settings_draft.json")

    # Seed a stale catalog draft matching pre-quick-enable state
    draft_service.save(
        {
            "version": 1,
            "catalog": cat_service.load(),
            "extensions": {},
        }
    )
    assert draft_service.path.exists()

    apply_calls: list[dict[str, Any]] = []
    orig_apply = cat_service.apply

    def spy_apply(catalog: dict[str, Any] | None = None) -> dict[str, Any]:
        if catalog is not None:
            apply_calls.append(catalog)
        return orig_apply(catalog)

    readiness_calls = 0
    llm_cache_calls = 0

    def spy_invalidate_readiness() -> None:
        nonlocal readiness_calls
        readiness_calls += 1

    def spy_clear_llm_cache() -> None:
        nonlocal llm_cache_calls
        llm_cache_calls += 1

    monkeypatch.setattr(cat_service, "apply", spy_apply)
    monkeypatch.setattr(
        "deeptutor.services.config.model_catalog.get_model_catalog_service",
        lambda: cat_service,
    )
    monkeypatch.setattr(
        "deeptutor.services.config.settings_draft.get_settings_draft_service",
        lambda: draft_service,
    )
    monkeypatch.setattr(
        "deeptutor.services.onboarding.readiness.invalidate_model_readiness",
        spy_invalidate_readiness,
    )
    monkeypatch.setattr(
        "deeptutor.services.llm.config.clear_llm_config_cache",
        spy_clear_llm_cache,
    )
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", False)

    app = FastAPI()
    app.include_router(voice_router.router, prefix="/api/voice")
    client = TestClient(app)

    resp = client.post(
        "/api/voice/quick-enable",
        json={"mode": "reuse_key", "provider": "siliconflow"},
    )
    assert resp.status_code == 200, resp.text
    assert len(apply_calls) == 1
    assert readiness_calls == 1
    assert llm_cache_calls == 1
    # Stale catalog draft that had no other edits is completely cleared
    assert not draft_service.path.exists()
    assert draft_service.load()["catalog"] is None

    # Now seed a draft with an unrelated extension + pending LLM edit:
    # quick-enable must preserve those while advancing draft.services.tts to live.
    pending_catalog = cat_service.load()
    pending_catalog["services"]["llm"] = {
        "active_profile_id": "pending-llm",
        "active_model_id": None,
        "profiles": [],
    }
    pending_catalog["services"]["tts"] = {
        "active_profile_id": None,
        "active_model_id": None,
        "profiles": [],
    }
    draft_service.save(
        {
            "version": 1,
            "catalog": pending_catalog,
            "extensions": {"ui": {"language": "zh"}},
        }
    )

    resp2 = client.post(
        "/api/voice/quick-enable",
        json={"mode": "local_openai_tts", "base_url": "http://127.0.0.1:8080/v1", "model": "tts-1"},
    )
    assert resp2.status_code == 200, resp2.text
    assert len(apply_calls) == 2
    assert readiness_calls == 2
    assert llm_cache_calls == 2
    reloaded_draft = draft_service.load()
    assert reloaded_draft["extensions"] == {"ui": {"language": "zh"}}
    assert reloaded_draft["catalog"] is not None
    assert reloaded_draft["catalog"]["services"]["llm"]["active_profile_id"] == "pending-llm"
    assert (
        reloaded_draft["catalog"]["services"]["tts"]["active_profile_id"]
        == "quick-local-openai-tts"
    )
