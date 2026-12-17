"""ADR-AUDIO-2.0 Phase 0 invariants: ADR-NET-001, brand hygiene, edge-tts removal, HTTP errors."""

from __future__ import annotations

import ast
from pathlib import Path

import httpx
import pytest

from deeptutor.services.backup.engine import _persistent_file
from deeptutor.services.voice.adapters.dashscope import DashScopeTTSAdapter
from deeptutor.services.voice.adapters.minimax import MiniMaxTTSAdapter
from deeptutor.services.voice.adapters.openai_compat import OpenAICompatTTSAdapter
from deeptutor.services.voice.adapters.volcengine import VolcengineTTSAdapter
from deeptutor.services.voice.base import VoiceProviderHTTPError
from deeptutor.services.voice.config import TTSConfig

REPO_ROOT = Path(__file__).resolve().parents[2]
VOICE_DIR = REPO_ROOT / "deeptutor" / "services" / "voice"


def test_voice_service_zero_raw_http_clients_adr_net_001() -> None:
    """AST scan: services/voice/** must NEVER construct bare httpx.AsyncClient, requests, or urllib."""
    violations: list[str] = []
    for py_file in sorted(VOICE_DIR.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        rel = py_file.relative_to(REPO_ROOT).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    if top in {"requests", "urllib"}:
                        violations.append(f"{rel}:{node.lineno} imports {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".", 1)[0]
                if top in {"requests"} or node.module.startswith("urllib.request"):
                    violations.append(f"{rel}:{node.lineno} imports from {node.module}")
            elif isinstance(node, ast.Call):
                fn = node.func
                if (
                    isinstance(fn, ast.Attribute)
                    and fn.attr in {"AsyncClient", "Client"}
                    and isinstance(fn.value, ast.Name)
                    and fn.value.id == "httpx"
                ):
                    violations.append(f"{rel}:{node.lineno} constructs bare httpx.{fn.attr}")
    assert violations == []


def test_voice_service_zero_legacy_deeptutor_brand_strings() -> None:
    leaks: list[str] = []
    for py_file in sorted(VOICE_DIR.rglob("*.py")):
        rel = py_file.relative_to(REPO_ROOT).as_posix()
        for lineno, line in enumerate(py_file.read_text(encoding="utf-8").splitlines(), 1):
            if "DeepTutor" in line:
                leaks.append(f"{rel}:{lineno}: {line.strip()}")
    assert leaks == []


def test_edge_tts_completely_absent_from_runtime_and_packaging() -> None:
    assert not (VOICE_DIR / "adapters" / "edge.py").exists()
    assert not (REPO_ROOT / "requirements" / "edge-tts.txt").exists()
    pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "edge-tts" not in pyproject_text
    video_req = (REPO_ROOT / "requirements" / "video-lesson.txt").read_text(encoding="utf-8")
    assert "edge-tts" not in video_req


def test_backup_excludes_voice_and_model_caches_and_installer_cleans_model_cache() -> None:
    assert _persistent_file("data/model_cache/voice/kokoro/model.onnx") is False
    assert _persistent_file("data/audio_brief_cache/ep_1.wav") is False
    assert _persistent_file("data/workspace/.episode-jobs/ep_1/0000.pcm") is False
    assert _persistent_file("data/notes/study.md") is True

    uninst_text = (
        REPO_ROOT / "apps" / "desktop" / "platforms" / "windows-x64" / "setup-ui" / "LucernUninstaller.cs"
    ).read_text(encoding="utf-8")
    assert 'Path.Combine(wsDataDir, "model_cache")' in uninst_text


@pytest.mark.asyncio
async def test_cloud_adapters_preserve_voice_provider_http_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    orig_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: orig_client(**{**kw, "transport": httpx.MockTransport(lambda r: httpx.Response(429, text="rate limited"))}),
    )

    with pytest.raises(VoiceProviderHTTPError) as mm:
        await MiniMaxTTSAdapter().synthesize(
            "hi",
            TTSConfig(
                model="speech-2.8-hd",
                api_key="k",
                base_url="https://api.minimax.io/v1",
                voice="v",
            ),
        )
    assert mm.value.status_code == 429

    with pytest.raises(VoiceProviderHTTPError) as volc:
        await VolcengineTTSAdapter().synthesize(
            "hi",
            TTSConfig(
                model="seed-tts-2.0",
                api_key="k",
                base_url="https://openspeech.bytedance.com/api/v3",
                voice="v",
            ),
        )
    assert volc.value.status_code == 429

    with pytest.raises(VoiceProviderHTTPError) as or_err:
        await OpenAICompatTTSAdapter().synthesize(
            "hi",
            TTSConfig(
                model="openai/gpt-4o-mini-tts",
                provider_name="openrouter",
                api_key="k",
                base_url="https://openrouter.ai/api/v1",
                voice="alloy",
            ),
        )
    assert or_err.value.status_code == 429


@pytest.mark.asyncio
async def test_dashscope_qwen3_tts_octet_stream_defaults_to_wav(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(
                200,
                json={"output": {"audio": {"url": "https://cdn.example.com/clip"}}},
            )
        return httpx.Response(
            200,
            content=b"RIFF\x00\x00\x00\x00WAVE",
            headers={"content-type": "application/octet-stream"},
        )

    orig_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: orig_client(**{**kw, "transport": httpx.MockTransport(handler)}),
    )
    _audio, ctype = await DashScopeTTSAdapter().synthesize(
        "hello",
        TTSConfig(
            model="qwen3-tts-flash",
            provider_name="dashscope",
            adapter="dashscope",
            base_url="https://dashscope.aliyuncs.com/api/v1",
            api_key="k",
            voice="Cherry",
            response_format="mp3",
        ),
    )
    assert ctype == "audio/wav"
