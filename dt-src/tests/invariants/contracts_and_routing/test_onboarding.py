from __future__ import annotations

from pathlib import Path

import pytest

from deeptutor.services.onboarding import zero_key_onboarding as zko
from deeptutor.services.onboarding.zero_key_onboarding import (
    detect_smart_paste,
    get_zero_key_readiness,
    parse_web_ai_reply_to_cards,
    parse_web_ai_reply_with_meta,
    recommend_local_model_for_hardware,
    translate_connection_error,
)
from deeptutor.services.practice.card_inbox import get_card_inbox_overview, stage_card_to_inbox
from deeptutor.services.practice.sample_packs import SAMPLE_PACK_SPECS


def test_wave1_four_lane_zero_key_onboarding(tmp_path: Path) -> None:
    # Lane 1: exam_cert starter pack + zero-key readiness
    assert "exam_cert" in SAMPLE_PACK_SPECS
    readiness = get_zero_key_readiness(llm_configured=False, probe_local=False)
    assert readiness["zero_key_ready"] is True
    assert "exam_cert" in readiness["sample_packs"]
    assert len(readiness["zero_key_capabilities"]) >= 4

    # Lane 2: Hardware-matched local free model tiers (GPU-aware R10-MED-05)
    assert (
        recommend_local_model_for_hardware(ram_gb=8.0, gpu_vram_gb=0.0)["recommended_model"]
        == "qwen2.5:3b"
    )
    assert (
        recommend_local_model_for_hardware(ram_gb=16.0, gpu_vram_gb=0.0)["recommended_model"]
        == "qwen2.5:3b"
    )
    assert (
        recommend_local_model_for_hardware(ram_gb=16.0, gpu_vram_gb=6.0)["recommended_model"]
        == "qwen2.5:7b"
    )
    # CPU-only 32GB laptop MUST NOT get pushed into sluggish 14B!
    assert (
        recommend_local_model_for_hardware(ram_gb=32.0, gpu_vram_gb=0.0)["recommended_model"]
        == "qwen2.5:7b"
    )
    # 32GB RAM + 12GB discrete/unified GPU cleanly unlocks 14B!
    assert (
        recommend_local_model_for_hardware(ram_gb=32.0, gpu_vram_gb=12.0)["recommended_model"]
        == "qwen2.5:14b"
    )

    # Lane 3: Smart-Paste + Beginner Error Translator + 6-digit PIN AES-256-GCM Handoff
    sp_env = detect_smart_paste("OPENAI_API_KEY=sk-proj-TestKeyValue1234567890abcdef")
    assert sp_env["detected"] is True
    assert sp_env["provider_id"] == "openai"
    assert sp_env["extracted_key"] == "sk-proj-TestKeyValue1234567890abcdef"

    sp_curl = detect_smart_paste(
        'curl https://openrouter.ai/api/v1/chat -H "Authorization: Bearer sk-or-v1-abcdef1234567890abcdef123456"'
    )
    assert sp_curl["detected"] is True
    assert sp_curl["provider_id"] == "openrouter"

    err_zh = translate_connection_error(401, "Invalid authentication credentials", language="zh")
    assert err_zh["category"] == "auth"
    assert "Key" in err_zh["title"] or "密钥" in err_zh["title"]

    reply = (
        "问：CPA 收入确认五步法的核心时点是什么？\n"
        "答：客户取得相关商品或服务控制权时。\n\n"
        "Q: 诉讼时效中断后期间如何重新计算？\n"
        "A: 自中断、有关程序终结时起，诉讼时效期间重新计算。"
    )
    parsed = parse_web_ai_reply_to_cards(reply, source_title="CPA 会计实务", page=3)
    assert len(parsed) == 2

    db = tmp_path / "onboarding.db"
    for c in parsed:
        stage_card_to_inbox(
            db, question=c["question"], correct_answer=c["answer"], source_kind="web_ai_bridge"
        )
    overview = get_card_inbox_overview(db)
    assert overview["pending_count"] == 2


def test_v20_onboarding_mixed_cards_and_ipv6_loopback():
    mixed = parse_web_ai_reply_with_meta(
        "问：牛顿第二定律是什么？\n答：F=ma\n\n牛顿第一定律是什么？ :: 惯性定律\n提示：请结合课本例题理解"
    )
    assert len(mixed["cards"]) == 2
    assert mixed["cards"][0]["question"].startswith("牛顿第二定律")
    assert mixed["cards"][1]["question"].startswith("牛顿第一定律")
    assert mixed["unparsed_count"] == 1
    assert (
        len(
            parse_web_ai_reply_to_cards(
                "问：牛顿第二定律是什么？\n答：F=ma\n\n牛顿第一定律是什么？ :: 惯性定律"
            )
        )
        == 2
    )

    v6 = detect_smart_paste("http://[::1]:11434/v1")
    assert v6["url_only_detected"] is True
    assert v6["base_url"] == "http://[::1]:11434/v1"
    assert v6["extracted_key"] == ""


@pytest.mark.parametrize(
    "bare_url",
    [
        "http://localhost:11434/v1",
        "http://localhost:8080/v1/chat/completions",
        "https://relay.example.com/v1/chat/completions",
        "https://api.deepseek.com/v1",
    ],
)
def test_codex_m02_r16_low01_smart_paste_bare_url_never_becomes_api_key(bare_url: str):
    res = detect_smart_paste(bare_url)
    assert res["detected"] is False
    assert res["url_only_detected"] is True
    assert res["extracted_key"] == ""
    assert res["masked_key"] == ""
    assert res["base_url"].startswith("http")


def test_r12_med03_smart_paste_preserves_custom_proxy_chat_completions_url() -> None:
    raw = (
        "curl https://my-proxy.example.com/v1/chat/completions "
        '-H "Authorization: Bearer sk-testproxy1234567890abcdef"'
    )
    res = detect_smart_paste(raw)
    assert res["detected"] is True
    assert res["provider_id"] == "custom"
    assert res["base_url"] == "https://my-proxy.example.com/v1"
    assert res["extracted_key"] == "sk-testproxy1234567890abcdef"


def test_codex_m12_and_r13_low01_hw_cache_and_smart_paste_custom_localhost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """M12: GPU VRAM detection cached; R13-LOW-01: localhost URL allowed & no empty backticks on custom relay."""
    # R13-LOW-01: localhost URL & custom relay hint
    p_local = zko.detect_smart_paste(
        "curl http://localhost:8080/v1/chat/completions -H 'Authorization: Bearer sk-custom-relay-token-12345678'"
    )
    assert p_local["detected"] is True
    assert p_local["provider_id"] == "custom"
    assert p_local["base_url"] == "http://localhost:8080/v1"
    assert "``" not in p_local["hint_zh"]
    assert "``" not in p_local["hint_en"]

    from deeptutor.services.hardware import probe

    calls = []

    def observe(home):
        calls.append(home)
        return {
            "memory": {"installed_bytes": 16 * probe.GIB, "total_bytes": 16 * probe.GIB},
            "gpus": [{"memory_kind": "dedicated", "total_bytes": 8 * probe.GIB}],
        }

    monkeypatch.setattr(probe, "_cache", {})
    monkeypatch.setattr(probe, "observe_hardware", observe)
    first = zko.recommend_local_model_for_hardware()
    second = zko.recommend_local_model_for_hardware()
    assert first["gpu_vram_gb"] == second["gpu_vram_gb"] == 8.0
    assert len(calls) == 1
