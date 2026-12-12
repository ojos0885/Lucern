"""Batch X1 Track T2 tests: Offline Lecture ASR (SenseVoice + Silero VAD) & Qwen3-TTS-12Hz-0.6B."""

from __future__ import annotations

import ast
import asyncio
import hashlib
import io
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import wave

import numpy as np
import pytest

from deeptutor.api.routers import local_packs as local_packs_router
from deeptutor.api.routers import voice as voice_router
from deeptutor.reading import asr_onnx_worker, ingestion, media_jobs, spoken_math_normalizer, video_subtitles
from deeptutor.reading.catalog_models import SourceKind
from deeptutor.reading.fts_index import FTS_DB_FILENAME, ReadingFtsIndex
from deeptutor.reading.media_jobs import MediaJobService
from deeptutor.reading.store import ReadingStore
from deeptutor.runtime import heavy_engine_mutex
from deeptutor.runtime.resource_guard import GB, MB, NORMAL, PRESSURE, HostMemorySample, get_resource_guard
from deeptutor.services.assets import pack_manager
from deeptutor.services.voice import (
    VoiceProviderError,
    local_packs,
    options as voice_options_mod,
    synthesize_speech,
)
from deeptutor.services.voice.adapters import TTS_ADAPTERS
from deeptutor.services.voice.adapters import local_qwen3_tts
from deeptutor.services.voice.config import TTSConfig
from deeptutor.services.wiki.ingest import ingest_external_clip

REPO_ROOT = Path(__file__).resolve().parents[3]
DT_SRC = REPO_ROOT / "dt-src"

T2_PY_FILES = [
    DT_SRC / "deeptutor" / "services" / "voice" / "adapters" / "local_qwen3_tts.py",
    DT_SRC / "deeptutor" / "reading" / "asr_onnx_worker.py",
    DT_SRC / "deeptutor" / "reading" / "spoken_math_normalizer.py",
    DT_SRC / "deeptutor" / "services" / "voice" / "local_packs.py",
    DT_SRC / "deeptutor" / "services" / "voice" / "options.py",
    DT_SRC / "deeptutor" / "services" / "voice" / "__init__.py",
    DT_SRC / "deeptutor" / "services" / "voice" / "adapters" / "__init__.py",
    DT_SRC / "deeptutor" / "services" / "assets" / "pack_manager.py",
    DT_SRC / "deeptutor" / "reading" / "ingestion.py",
    DT_SRC / "deeptutor" / "reading" / "media_jobs.py",
    DT_SRC / "deeptutor" / "reading" / "video_subtitles.py",
]

FORBIDDEN_TOP_LEVEL = {
    "onnxruntime",
    "PIL",
    "numpy",
    "torch",
    "sympy",
    "mpmath",
    "pypdfium2",
    "jsonschema",
}


@pytest.fixture(autouse=True)
def _reset_t2_state(monkeypatch: pytest.MonkeyPatch):
    heavy_engine_mutex.reset_heavy_engine_mutex()
    local_qwen3_tts.unload_qwen3_tts_engine()
    local_qwen3_tts.clear_last_qwen3_fallback_notice()
    asr_onnx_worker.unload_asr_onnx_engine()
    if hasattr(local_packs._load_pack_catalog, "cache_clear"):
        local_packs._load_pack_catalog.cache_clear()
    with local_packs._STATE_LOCK:
        local_packs._RUNTIME_STATES.clear()
        local_packs._ACTIVE_TASKS.clear()
        local_packs._CANCEL_EVENTS.clear()
        local_packs._UNLOAD_HOOKS.clear()
    yield
    heavy_engine_mutex.reset_heavy_engine_mutex()
    local_qwen3_tts.unload_qwen3_tts_engine()
    local_qwen3_tts.clear_last_qwen3_fallback_notice()
    asr_onnx_worker.unload_asr_onnx_engine()
    if hasattr(local_packs._load_pack_catalog, "cache_clear"):
        local_packs._load_pack_catalog.cache_clear()
    with local_packs._STATE_LOCK:
        local_packs._RUNTIME_STATES.clear()
        local_packs._ACTIVE_TASKS.clear()
        local_packs._CANCEL_EVENTS.clear()
        local_packs._UNLOAD_HOOKS.clear()


def _make_pcm16_wav_bytes(duration_sec: float, sample_rate: int = 16000, channels: int = 1) -> bytes:
    n_samples = int(round(duration_sec * sample_rate))
    t = np.linspace(0.0, duration_sec, num=n_samples, endpoint=False, dtype=np.float32)
    tone = (0.25 * np.sin(2.0 * np.pi * 440.0 * t) * 32767.0).astype("<i2")
    if channels > 1:
        tone = np.repeat(tone[:, None], channels, axis=1)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(tone.tobytes())
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 1. Cleanroom, Lazy-Import & Headless Boundary Guardrails
# ---------------------------------------------------------------------------


def test_t2_cleanroom_zero_sherpa_zero_indextts_and_zero_top_level_heavy_imports() -> None:
    manifest_text = (
        DT_SRC / "deeptutor" / "services" / "voice" / "local_packs.json"
    ).read_text(encoding="utf-8")
    assert "sherpa_onnx" not in manifest_text.lower()
    assert "sherpa-onnx" not in manifest_text.lower()
    assert "indextts-2.5" not in manifest_text.lower()

    for py_path in T2_PY_FILES:
        src = py_path.read_text(encoding="utf-8")
        assert "sherpa_onnx" not in src.lower(), f"Forbidden sherpa_onnx in {py_path}"
        assert "sherpa-onnx" not in src.lower(), f"Forbidden sherpa-onnx in {py_path}"
        assert "indextts-2.5" not in src.lower(), f"Forbidden IndexTTS-2.5 in {py_path}"

        tree = ast.parse(src, filename=str(py_path))
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    assert top not in FORBIDDEN_TOP_LEVEL, f"Top-level import {top} in {py_path}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".", 1)[0]
                assert top not in FORBIDDEN_TOP_LEVEL, f"Top-level import {top} in {py_path}"

    for headless_path in (
        DT_SRC / "deeptutor" / "reading" / "asr_onnx_worker.py",
        DT_SRC / "deeptutor" / "reading" / "spoken_math_normalizer.py",
    ):
        tree = ast.parse(headless_path.read_text(encoding="utf-8"), filename=str(headless_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    assert top not in {"fastapi", "starlette", "electron"}
                    assert not alias.name.startswith("deeptutor.api")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".", 1)[0]
                assert top not in {"fastapi", "starlette", "electron"}
                assert not node.module.startswith("deeptutor.api")


# ---------------------------------------------------------------------------
# 2. local_packs v2 Catalog, Aliases, Artifact Detection & Unload Hooks
# ---------------------------------------------------------------------------


def test_local_packs_qwen3_tts_aliases_and_strict_6_status_enum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(tmp_path / "model_cache"))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)

    packs_v2 = pack_manager.list_packs_v2()
    by_id = {p["pack_id"]: p for p in packs_v2}
    assert list(by_id.keys())[0] == "kokoro-v1.1-zh-q8"

    ocr = by_id["ocr-umi-rapid-v1"]
    assert ocr["asset_domain"] == "ocr_formula"
    assert ocr["engine"] == "onnxruntime"
    assert ocr["license_spdx"] == "MIT"
    assert "rapid-latex-ocr-onnx-v1" in ocr["aliases"]
    assert ocr["files"] == []
    assert ocr["pending_sources"]
    assert ocr["runtime_state"]["status"] == "not_installed"

    asr = by_id["sensevoice-small-int8-onnx"]
    assert asr["asset_domain"] == "asr_lecture"
    assert asr["engine"] == "onnxruntime"
    assert asr["license_spdx"] == "Apache-2.0"
    assert asr["mutex_group"] == "heavy_local_llm"
    assert asr["files"] == []
    assert asr["pending_sources"]
    assert asr["runtime_state"]["status"] == "not_installed"

    qwen = by_id["qwen3-tts-12hz-0.6b"]
    assert qwen["asset_domain"] == "voice_tts"
    assert qwen["engine"] == "local_qwen3_tts"
    assert qwen["license_spdx"] == "Apache-2.0"
    assert qwen["gpl_free_verified"] is True
    assert qwen["mutex_group"] == "heavy_local_llm"
    assert qwen["min_ram_gb"] == 12
    assert qwen["sample_rate"] == 24000
    assert qwen["languages"] == ["zh", "en"]
    assert qwen["fallback_pack_id"] == "kokoro-v1.1-zh-q8"
    assert [v["id"] for v in qwen["voices"]] == ["vivian", "ryan", "serena"]
    assert qwen["files"] == []
    assert qwen["revision"] == "0" * 40
    assert any("modelscope.cn" in s["url"] for s in qwen["pending_sources"])
    assert any("huggingface.co" in s["url"] for s in qwen["pending_sources"])
    assert qwen["runtime_state"]["status"] == "not_installed"

    # Both v1 and v2 router serializers must accept every pack cleanly.
    for v1_item in local_packs.list_local_voice_packs():
        voice_router._to_pack_model(v1_item)
    for v2_item in packs_v2:
        local_packs_router._to_pack_v2_model(v2_item)

    # Alias normalization resolves rapid-latex-ocr-onnx-v1 -> ocr-umi-rapid-v1
    assert pack_manager.resolve_pack_id("rapid-latex-ocr-onnx-v1") == "ocr-umi-rapid-v1"
    alias_spec = local_packs.get_pack_spec("rapid-latex-ocr-onnx-v1")
    assert alias_spec["pack_id"] == "ocr-umi-rapid-v1"
    ocr_dir = local_packs.pack_install_dir("rapid-latex-ocr-onnx-v1")
    ocr_dir.mkdir(parents=True, exist_ok=True)
    (ocr_dir / "encoder.onnx").write_bytes(b"enc")
    (ocr_dir / "decoder.onnx").write_bytes(b"dec")
    (ocr_dir / "tokenizer.json").write_text("{}", encoding="utf-8")

    detected_ocr = pack_manager.detect_local_pack_artifacts("rapid-latex-ocr-onnx-v1")
    assert detected_ocr["installed"] is True
    assert detected_ocr["pack_id"] == "ocr-umi-rapid-v1"
    assert pack_manager.get_pack_v2("rapid-latex-ocr-onnx-v1")["runtime_state"]["status"] == "ready"


@pytest.mark.asyncio
async def test_uninstall_pack_dispatches_unload_hooks_by_asset_domain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(tmp_path / "model_cache"))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)

    hook_calls: list[tuple[str, str]] = []
    pack_manager.register_pack_unload_hook("ocr_formula", lambda pid: hook_calls.append(("ocr_formula", pid)))
    pack_manager.register_pack_unload_hook("asr_lecture", lambda pid: hook_calls.append(("asr_lecture", pid)))
    pack_manager.register_pack_unload_hook("voice_tts", lambda pid: hook_calls.append(("voice_tts", pid)))

    for pid in ("ocr-umi-rapid-v1", "sensevoice-small-int8-onnx", "qwen3-tts-12hz-0.6b"):
        pdir = local_packs.pack_install_dir(pid)
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "dummy.onnx").write_bytes(b"weights")
        res = await pack_manager.uninstall_pack(pid)
        assert res["runtime_state"]["status"] == "not_installed"
        assert not pdir.exists()

    assert hook_calls == [
        ("ocr_formula", "ocr-umi-rapid-v1"),
        ("asr_lecture", "sensevoice-small-int8-onnx"),
        ("voice_tts", "qwen3-tts-12hz-0.6b"),
    ]


# ---------------------------------------------------------------------------
# 3. LocalQwen3TTSAdapter: 12GB Fallback, Mutex, ResourceGuard & Voice Wiring
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_qwen3_tts_ram_lt_12gb_and_missing_weights_fallback_to_kokoro(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(tmp_path / "model_cache"))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)

    # Case A: Host RAM < 12 GB -> explicit degraded fallback notice + delegates to kokoro
    guard = get_resource_guard()
    monkeypatch.setattr(
        guard,
        "_last_sample",
        HostMemorySample(
            total_phys_bytes=8 * GB,
            avail_phys_bytes=4 * GB,
            avail_commit_bytes=6 * GB,
            macos_vm_pressure=None,
            python_rss_bytes=200 * MB,
            tree_private_bytes=None,
            cgroup_utilization=None,
        ),
    )

    from deeptutor.services.voice.adapters import local_onnx

    monkeypatch.setattr(local_onnx, "is_local_onnx_runtime_available", lambda: True)
    monkeypatch.setattr(local_qwen3_tts, "is_local_voice_pack_ready", lambda pid: pid == "kokoro-v1.1-zh-q8")

    fallback_calls: list[TTSConfig] = []

    async def fake_kokoro_synth(self, text: str, cfg: TTSConfig):
        fallback_calls.append(cfg)
        return _make_pcm16_wav_bytes(0.2, sample_rate=24000), "audio/wav"

    monkeypatch.setattr(local_onnx.LocalOnnxTTSAdapter, "synthesize", fake_kokoro_synth)

    adapter = TTS_ADAPTERS["local_qwen3_tts"]
    assert isinstance(adapter, local_qwen3_tts.LocalQwen3TTSAdapter)
    cfg = TTSConfig(
        model="qwen3-tts-12hz-0.6b",
        provider_name="local_onnx",
        adapter="local_qwen3_tts",
        voice="vivian",
        response_format="wav",
        language="zh",
    )
    with pytest.warns(RuntimeWarning, match="kokoro-v1.1-zh-q8"):
        wav_bytes, ctype = await adapter.synthesize("特征值分解", cfg)
    assert ctype == "audio/wav" and len(wav_bytes) > 44
    assert len(fallback_calls) == 1
    assert fallback_calls[0].model == "kokoro-v1.1-zh-q8"
    notice = local_qwen3_tts.get_last_qwen3_fallback_notice()
    assert notice is not None
    assert notice["degraded"] is True
    assert notice["reason"] == "insufficient_ram_lt_12gb"
    assert notice["fallback_pack_id"] == "kokoro-v1.1-zh-q8"

    # Case B: Strict mode (allow_fallback=False) raises explicit VoiceProviderError
    strict_adapter = local_qwen3_tts.LocalQwen3TTSAdapter(allow_fallback=False)
    with pytest.warns(RuntimeWarning):
        with pytest.raises(VoiceProviderError, match="insufficient_ram_lt_12gb"):
            await strict_adapter.synthesize("hello", cfg)


@pytest.mark.asyncio
async def test_qwen3_tts_mutex_eviction_and_voice_options_dispatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(tmp_path / "model_cache"))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)

    guard = get_resource_guard()
    monkeypatch.setattr(
        guard,
        "_last_sample",
        HostMemorySample(
            total_phys_bytes=16 * GB,
            avail_phys_bytes=10 * GB,
            avail_commit_bytes=12 * GB,
            macos_vm_pressure=None,
            python_rss_bytes=200 * MB,
            tree_private_bytes=None,
            cgroup_utilization=None,
        ),
    )

    qwen_dir = local_packs.pack_install_dir("qwen3-tts-12hz-0.6b")
    qwen_dir.mkdir(parents=True, exist_ok=True)
    (qwen_dir / "model.onnx").write_bytes(b"fake-onnx")
    (qwen_dir / "tokenizer.json").write_text("{}", encoding="utf-8")

    # Seed an active heavy owner (4B LLM) on the mutex and verify Qwen3-TTS evicts it cleanly.
    mutex = heavy_engine_mutex.get_heavy_engine_mutex()
    evicted: list[str] = []
    await mutex.acquire("lucern-tutor-4b-v2-q4km", 3200, lambda: evicted.append("4b"))

    class FakeSession:
        def get_inputs(self):
            return [SimpleNamespace(name="input_ids"), SimpleNamespace(name="speaker_id")]

        def run(self, _out, feeds):
            assert feeds["speaker_id"].tolist() == [1]  # ryan -> 1
            return [np.ones((1, 2400), dtype=np.float32) * 0.1]

    class FakeOrt:
        class SessionOptions:
            pass

        @staticmethod
        def InferenceSession(*_a, **_kw):
            return FakeSession()

    import sys

    monkeypatch.setitem(sys.modules, "onnxruntime", FakeOrt)
    monkeypatch.setattr(local_qwen3_tts, "is_local_qwen3_onnx_runtime_available", lambda: True)

    catalog = {
        "version": 1,
        "connections": [],
        "services": {
            "tts": {
                "active_profile_id": "local",
                "active_model_id": "qwen3",
                "profiles": [
                    {
                        "id": "local",
                        "binding": "local_onnx",
                        "models": [
                            {
                                "id": "qwen3",
                                "model": "qwen3-tts-12hz-0.6b",
                                "voice": "ryan",
                                "response_format": "wav",
                            }
                        ],
                    }
                ],
            }
        },
    }
    wav_bytes, ctype = await synthesize_speech("Hello calculus", catalog=catalog, language="en")
    assert ctype == "audio/wav"
    assert evicted == ["4b"]
    assert mutex.current_owner() == "local_qwen3_tts"
    assert local_qwen3_tts.is_qwen3_tts_session_loaded() is True

    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        assert wf.getframerate() == 24000
        assert wf.getnchannels() == 1

    # ResourceGuard PRESSURE immediately unloads Qwen3-TTS
    local_qwen3_tts._RUNTIME._on_resource_level_change(PRESSURE)
    assert local_qwen3_tts.is_qwen3_tts_session_loaded() is False
    local_qwen3_tts._RUNTIME._on_resource_level_change(NORMAL)

    # Options advertise both kokoro (default first) and qwen3-tts-12hz-0.6b
    opts = voice_options_mod.voice_options("local_onnx", "tts")
    assert [m["id"] for m in opts["models"]] == ["kokoro-v1.1-zh-q8", "qwen3-tts-12hz-0.6b"]
    qwen_opt = voice_options_mod.voice_model_options("local_onnx", "tts", "qwen3-tts-12hz-0.6b")
    assert [v["id"] for v in qwen_opt["voices"]] == ["vivian", "ryan", "serena"]


def test_qwen3_tts_cross_event_loop_asyncio_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUCERN_MODEL_CACHE_DIR", str(tmp_path / "model_cache"))
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)

    guard = get_resource_guard()
    monkeypatch.setattr(
        guard,
        "_last_sample",
        HostMemorySample(
            total_phys_bytes=16 * GB,
            avail_phys_bytes=10 * GB,
            avail_commit_bytes=12 * GB,
            macos_vm_pressure=None,
            python_rss_bytes=200 * MB,
            tree_private_bytes=None,
            cgroup_utilization=None,
        ),
    )

    qwen_dir = local_packs.pack_install_dir("qwen3-tts-12hz-0.6b")
    qwen_dir.mkdir(parents=True, exist_ok=True)
    (qwen_dir / "model.onnx").write_bytes(b"fake-onnx")
    (qwen_dir / "tokenizer.json").write_text("{}", encoding="utf-8")

    class FakeSession:
        def get_inputs(self):
            return [SimpleNamespace(name="input_ids"), SimpleNamespace(name="speaker_id")]

        def run(self, _out, _feeds):
            return [np.ones((1, 1200), dtype=np.float32) * 0.1]

    class FakeOrt:
        class SessionOptions:
            pass

        @staticmethod
        def InferenceSession(*_a, **_kw):
            return FakeSession()

    import sys

    monkeypatch.setitem(sys.modules, "onnxruntime", FakeOrt)
    monkeypatch.setattr(local_qwen3_tts, "is_local_qwen3_onnx_runtime_available", lambda: True)

    adapter = local_qwen3_tts.LocalQwen3TTSAdapter()
    cfg = TTSConfig(
        model="qwen3-tts-12hz-0.6b",
        provider_name="local_onnx",
        adapter="local_qwen3_tts",
        voice="vivian",
        response_format="wav",
        language="zh",
    )

    wav1, ctype1 = asyncio.run(adapter.synthesize("第一次事件循环", cfg))
    wav2, ctype2 = asyncio.run(adapter.synthesize("第二次事件循环", cfg))
    assert ctype1 == "audio/wav" and len(wav1) > 44
    assert ctype2 == "audio/wav" and len(wav2) > 44


# ---------------------------------------------------------------------------
# 4. Offline Lecture ASR: .opus, L1/L2/L3 Streaming, Checkpoint Resume & Mutex
# ---------------------------------------------------------------------------


def test_opus_ingestion_suffix_and_identity() -> None:
    assert ".opus" in ingestion._AUDIO_SUFFIXES
    kind, mode, mime = ingestion._media_identity("lecture_01.opus")
    assert kind is SourceKind.AUDIO
    assert mode == "audio"
    assert mime == "audio/opus"


def test_l1_wave_and_l2_ffmpeg_120s_streaming_decode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # L1: 5-second stereo 44.1 kHz WAV streamed in 2-second bounded windows -> 3 windows
    wav_path = tmp_path / "lecture.wav"
    wav_path.write_bytes(_make_pcm16_wav_bytes(5.0, sample_rate=44100, channels=2))
    l1_windows = list(asr_onnx_worker.stream_decode_wav_windows(wav_path, window_seconds=2))
    assert len(l1_windows) == 3
    assert l1_windows[0]["tier"] == "L1_wave"
    assert l1_windows[0]["start_sec"] == 0.0
    assert abs(l1_windows[0]["end_sec"] - 2.0) < 0.01
    assert l1_windows[0]["samples"].shape[0] == 32000

    # L2: ffmpeg streaming pipe (mocked Popen stdout pipe, never normalize_wav)
    opus_path = tmp_path / "lecture.opus"
    opus_path.write_bytes(b"OggS-mock")
    monkeypatch.setattr(asr_onnx_worker.shutil, "which", lambda name: "ffmpeg" if name == "ffmpeg" else None)

    pcm_2_5s = b"\x01\x00" * (16000 * 2 + 8000)  # 2.5 seconds of 16 kHz mono PCM16
    seen_cmd: list[str] = []

    class FakePipeProc:
        def __init__(self, cmd, **_kw):
            seen_cmd.extend(cmd)
            self.stdout = io.BytesIO(pcm_2_5s)
            self.stderr = io.BytesIO(b"")
            self._rc = None

        def poll(self):
            return self._rc

        def wait(self, timeout=None):
            self._rc = 0
            return 0

        def terminate(self):
            self._rc = 0

        def kill(self):
            self._rc = -9

    monkeypatch.setattr(asr_onnx_worker.subprocess, "Popen", FakePipeProc)
    l2_windows = list(asr_onnx_worker.stream_decode_ffmpeg_windows(opus_path, window_seconds=2))
    assert "-f" in seen_cmd and "s16le" in seen_cmd and "pipe:1" in seen_cmd
    assert len(l2_windows) == 2
    assert l2_windows[0]["tier"] == "L2_ffmpeg_pipe"
    assert l2_windows[0]["samples"].shape[0] == 32000
    assert l2_windows[1]["samples"].shape[0] == 8000


@pytest.mark.asyncio
async def test_l3_append_audio_chunk_and_checkpoint_resume_and_mutex(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ReadingStore(tmp_path / "reading")
    mid = "b" * 16
    pcm_chunk_0 = b"\x10\x00" * (16000 * 2)  # 2s @ 16 kHz mono
    pcm_chunk_1 = b"\x20\x00" * (16000 * 2)  # 2s @ 16 kHz mono
    store.ingest_units(
        mid,
        filename="lecture.opus",
        units=["[Transcribing...]"],
        unit="segment",
        extractor="media-pending",
        render_mode="audio",
        raw_data=b"OggS-header",
    )
    service = MediaJobService(store)

    spawned_rows: list[dict] = []

    def fake_spawn(root, material, row):
        spawned_rows.append({"root": root, "material": material, "row": row})
        return None

    monkeypatch.setattr(media_jobs, "_spawn_asr_worker", fake_spawn)

    r0 = service.append_audio_chunk(
        mid,
        chunk_index=0,
        pcm16_bytes=pcm_chunk_0,
        sample_rate=16000,
        channels=1,
        chunk_start_ms=0,
        duration_ms=2000,
        total_chunks=2,
        finalize=False,
        language="zh",
    )
    assert r0["status"] == "receiving"
    assert r0["received_chunks"] == 1
    assert r0["total_chunks"] == 2
    assert spawned_rows == []

    r1 = service.append_audio_chunk(
        mid,
        chunk_index=1,
        pcm16_bytes=pcm_chunk_1,
        sample_rate=16000,
        channels=1,
        chunk_start_ms=2000,
        duration_ms=2000,
        total_chunks=2,
        finalize=True,
        language="zh",
    )
    assert r1["status"] == "failed"
    assert r1["error"] in {"asr_pack_not_installed", "onnxruntime_not_installed"}
    assert service.status(mid)["job"]["state"] == "failed"
    assert r1["received_chunks"] == 2
    assert r1["job_id"] == r0["job_id"]
    assert len(spawned_rows) == 1

    assert not list((service.directory(mid) / "audio_chunks").glob("*/*.pcm"))
    # A new upload can retry after installation. Use a living PID without spawning a model.
    monkeypatch.setattr(
        media_jobs, "_spawn_asr_worker", lambda *_: SimpleNamespace(pid=media_jobs.os.getpid())
    )
    for index, data in enumerate([pcm_chunk_0, pcm_chunk_1]):
        service.append_audio_chunk(
            mid, chunk_index=index, pcm16_bytes=data, total_chunks=2,
            chunk_start_ms=index * 2000, duration_ms=2000, language="zh",
            upload_id="retry", finalize=index == 1,
        )
    chunks_dir = service.chunks_dir(mid, service._read(mid))
    ckpt_path = service.directory(mid) / asr_onnx_worker.CHECKPOINT_FILENAME

    transcribed_windows: list[int] = []

    class MockAsrBackend:
        def detect_speech_spans(self, pcm_float32, *, sample_rate=16000):
            return [(0.0, min(1.5, len(pcm_float32) / float(sample_rate)))]

        def transcribe_span(self, pcm_float32, *, sample_rate=16000, language="auto"):
            transcribed_windows.append(len(pcm_float32))
            return {"text": "当 x 趋近于 0 时，梯度下酱收敛", "language": "zh"}

        def unload(self):
            pass

    # Pre-seed heavy mutex owner to confirm ASR acquires mutex (est_ram_mb=450) and evicts prior owner
    mutex = heavy_engine_mutex.get_heavy_engine_mutex()
    evicted: list[str] = []
    await mutex.acquire("local_qwen3_tts", 1800, lambda: evicted.append("qwen3"))

    monkeypatch.setattr(asr_onnx_worker, "WINDOW_SECONDS", 2)
    await asr_onnx_worker.transcribe_audio_streaming(
        chunks_dir=chunks_dir, checkpoint_path=ckpt_path, mode="l3",
        language="zh", backend=MockAsrBackend(),
    )
    first = ckpt_path.read_text(encoding="utf-8").splitlines()[0]
    ckpt_path.write_text(first + "\n{torn_trailing_json", encoding="utf-8")
    transcribed_windows.clear()
    res = await asr_onnx_worker.transcribe_audio_streaming(
        chunks_dir=chunks_dir,
        checkpoint_path=ckpt_path,
        mode="l3",
        language="zh",
        backend=MockAsrBackend(),
    )
    assert evicted == ["qwen3"]
    assert res["reused_windows"] == 1
    assert res["processed_windows"] == 1
    assert len(transcribed_windows) == 1  # Window 0 skipped via checkpoint!
    assert len(res["cues"]) == 2
    assert res["cues"][1]["raw_text"] == "当 x 趋近于 0 时，梯度下酱收敛"
    assert "梯度下降" in res["cues"][1]["normalized_text"]
    assert any(r"\lim_{x \to 0}" in d["latex"] for d in res["cues"][1]["formula_drafts"])
    assert mutex.current_owner() is None


# ---------------------------------------------------------------------------
# 5. Spoken Math Normalizer, #t=<sec> + FTS5 & Wiki Lecture ASR Ingest
# ---------------------------------------------------------------------------


def test_spoken_math_normalizer_len_ge_4_and_nondestructive_formula_drafts() -> None:
    # Short hotwords (< 4 chars) MUST NOT trigger corrections!
    short_seg = spoken_math_normalizer.normalize_lecture_segment(
        "这里讨论熵和特征值的概念，以及 sin 函数和矩阵的导数。",
        hotwords=["熵", "导数", "特征值", "sin", "cos", "矩阵"],
    )
    assert short_seg["raw_text"] == "这里讨论熵和特征值的概念，以及 sin 函数和矩阵的导数。"
    assert short_seg["normalized_text"] == short_seg["raw_text"]
    assert short_seg["corrections"] == []

    # len >= 4 hotwords ARE corrected conservatively, while raw_text stays untouched and formula_drafts emit
    raw = "我们利用马尔科夫链分析傅立叶变换，计算 x 的平方除以 2，以及从 0 到 1 对 f(x) 积分。"
    seg = spoken_math_normalizer.normalize_lecture_segment(
        raw,
        hotwords=["马尔可夫", "傅里叶变换"],
    )
    assert seg["raw_text"] == raw  # Non-destructive!
    assert "马尔可夫" in seg["normalized_text"]
    assert "傅里叶变换" in seg["normalized_text"]
    assert len(seg["corrections"]) >= 2
    latex_list = [d["latex"] for d in seg["formula_drafts"]]
    assert any("x^2" in lx for lx in latex_list)
    assert any(r"\int_{0}^{1}" in lx for lx in latex_list)
    assert all(d["status"] == "draft" for d in seg["formula_drafts"])


def test_lecture_asr_reading_store_t_href_fts5_and_wiki_ingest(tmp_path: Path) -> None:
    store = ReadingStore(tmp_path / "reading")
    mid = "c" * 16
    store.ingest_units(
        mid,
        filename="calc_lecture.opus",
        units=["[Transcribing...]"],
        unit="segment",
        extractor="media-pending",
        render_mode="audio",
        raw_data=b"OggS-mock",
    )
    service = MediaJobService(store)
    applied = service.apply(
        mid,
        [
            {
                "start": 12.5,
                "end": 18.0,
                "text": "当 x 趋近于 0 时，拉格朗日乘数法给出极值条件。",
                "raw_text": "当 x 趋近于 0 时，拉格朗日城市法给出极值条件。",
                "formula_drafts": [{"draft_id": "fd_1", "latex": r"\lim_{x \to 0}", "status": "draft"}],
            }
        ],
        base_revision=1,
        engine="sensevoice-onnx",
        language="zh",
    )
    assert applied == {"revision": 2, "segments": 1}

    refs = store.unit_references(mid)
    assert refs[0].source_href == "#t=12.500"

    # FTS5 search indexes the new transcript units immediately
    fts = ReadingFtsIndex(store.root / FTS_DB_FILENAME)
    hits = fts.search_units_fts(query="拉格朗日", limit=5)
    assert any(h.get("material_id") == mid for h in hits)

    # Wiki ingest payload aligns with ExternalWikiClipInput (lecture_asr, no mastery/FSRS mutation)
    payload = video_subtitles.build_lecture_wiki_ingest_payload(
        material_id=mid,
        title="微积分讲座",
        excerpt_markdown="当 x 趋近于 0 时，拉格朗日乘数法给出极值条件。",
        audio_timestamp_sec=12.5,
        locator=1,
        formula_drafts=[{"draft_id": "fd_1", "latex": r"\lim_{x \to 0}", "status": "draft"}],
    )
    assert payload["source_kind"] == "lecture_asr"
    assert payload["source_href"] == "#t=12.5"
    assert payload["mutates_verified_mastered"] is False
    assert payload["mutates_fsrs"] is False

    conn = sqlite3.connect(":memory:")
    try:
        res = ingest_external_clip(conn, payload)
        assert res["ingest_id"].startswith("wi_")
        assert res["mutates_verified_mastered"] is False
        assert res["mutates_fsrs"] is False
        row = conn.execute(
            "SELECT source_kind, audio_timestamp_sec FROM wiki_external_ingest_items WHERE ingest_id = ?",
            (res["ingest_id"],),
        ).fetchone()
        assert row == ("lecture_asr", 12.5)
    finally:
        conn.close()
