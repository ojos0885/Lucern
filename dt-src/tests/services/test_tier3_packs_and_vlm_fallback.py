"""Track 2 tests: --mmproj 1x1 PNG probe, 60s local VLM timeout, L1-L4 zero-500 fallback, vector governor sweep & Tier-3 resolver."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from deeptutor.api.routers.practice import closed_loop_routes
from deeptutor.services import local_runtime_probe as probe_mod
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.llm import vision_bridge
from deeptutor.services.path_service import PathService
from deeptutor.services.practice.closed_loop_engine import (
    RubricUnavailableError,
    llm_helpers,
    rubric_and_staging,
)
from deeptutor.services.rag import vector_retrieval as vr_mod
from deeptutor.services.rag.memory_governor import governor as memory_governor
from deeptutor.services.session.sqlite_store import SQLiteSessionStore

_TINY_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


@pytest.mark.asyncio
async def test_llamacpp_mmproj_1x1_png_probe_loaded_and_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    captured_payloads: list[dict] = []

    def _make_transport(chat_status: int):
        def _handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/models"):
                return httpx.Response(
                    200,
                    json={"data": [{"id": "lucern-vl-8b-v2-Q4_K_M", "capabilities": ["vision"]}]},
                )
            if path.endswith("/chat/completions"):
                captured_payloads.append(json.loads(request.content.decode("utf-8")))
                if chat_status == 200:
                    return httpx.Response(
                        200,
                        json={"choices": [{"message": {"role": "assistant", "content": "."}}]},
                    )
                return httpx.Response(400, json={"error": {"message": "mmproj not loaded"}})
            return httpx.Response(404)

        return httpx.MockTransport(_handler)

    # 1. With --mmproj loaded (HTTP 200)
    async with httpx.AsyncClient(transport=_make_transport(200)) as client:
        res_ok = await probe_mod._probe_llamacpp(client, "http://127.0.0.1:8080")
    assert res_ok["reachable"] is True
    assert res_ok["models"][0]["mmproj_loaded"] is True
    assert len(captured_payloads) == 1
    assert captured_payloads[0]["max_tokens"] == 1
    assert "data:image/png;base64," in captured_payloads[0]["messages"][0]["content"][1]["image_url"]["url"]

    # 2. Without --mmproj (HTTP 400 -> mmproj_loaded: False)
    async with httpx.AsyncClient(transport=_make_transport(400)) as client:
        res_missing = await probe_mod._probe_llamacpp(client, "http://127.0.0.1:8080")
    assert res_missing["reachable"] is True
    assert res_missing["models"][0]["mmproj_loaded"] is False

    # 3. probe_local_runtimes propagates vision_mmproj_loaded onto recommended
    async def _offline(*_a, **_kw):
        return {"id": "other", "label": "Other", "base_url": "", "binding": "ollama", "reachable": False, "models": []}

    monkeypatch.setattr(probe_mod, "_probe_ollama", _offline)
    monkeypatch.setattr(probe_mod, "_probe_lmstudio", _offline)
    monkeypatch.setattr(probe_mod, "_probe_vllm", _offline)

    async def _fake_llamacpp(_client, _url, *, lightweight: bool):
        assert not lightweight
        return {
            "id": "llamacpp",
            "label": "llama.cpp",
            "base_url": "http://127.0.0.1:8080/v1",
            "binding": "llama_cpp",
            "reachable": True,
            "models": [
                {
                    "name": "lucern-vl-8b-v2",
                    "runtime": "llamacpp",
                    "slots": ["chat", "vision"],
                    "mmproj_loaded": False,
                    "effective_num_ctx": 8192,
                }
            ],
        }

    monkeypatch.setattr(probe_mod, "_probe_llamacpp", _fake_llamacpp)
    summary = await probe_mod.probe_local_runtimes(llamacpp_url="http://127.0.0.1:8080")
    assert summary["recommended"]["vision_model"] == "lucern-vl-8b-v2"
    assert summary["recommended"]["vision_runtime"] == "llamacpp"
    assert summary["recommended"]["vision_mmproj_loaded"] is False


@pytest.mark.asyncio
async def test_local_vs_cloud_vision_timeout_and_tier_classification(monkeypatch: pytest.MonkeyPatch) -> None:
    seen_timeouts: list[float] = []

    monkeypatch.setattr(vision_bridge, "primary_llm_supports_vision", lambda: False)

    async def _fake_bridge(*_args, **kwargs):
        seen_timeouts.append(float(kwargs.get("timeout_sec", 0.0)))
        return {"ok": True, "vision_required": False, "text": "x = 2", "engine": "local"}

    monkeypatch.setattr(vision_bridge, "transcribe_image_with_vision_bridge", _fake_bridge)
    monkeypatch.setattr(
        "deeptutor.services.llm.complete",
        lambda *_a, **_kw: __import__("asyncio").sleep(0, result='{"rubric_items": []}'),
    )

    # Local llama.cpp endpoint -> 60.0s timeout preserved
    local_client = SimpleNamespace(
        config=SimpleNamespace(
            binding="llama_cpp",
            provider_mode="local",
            base_url="http://127.0.0.1:8080/v1",
            effective_url="http://127.0.0.1:8080/v1",
        )
    )
    monkeypatch.setattr(vision_bridge, "resolve_vision_client", lambda: (local_client, "image_description_model"))
    tier_local, is_local = llm_helpers.resolve_active_vision_tier()
    assert tier_local == "l1_local_llamacpp"
    assert is_local is True
    await llm_helpers._call_llm_json(
        "sys",
        "usr",
        timeout_sec=60.0,
        image_data_url=f"data:image/png;base64,{_TINY_PNG_B64}",
    )
    assert seen_timeouts[-1] == 60.0

    # Local Ollama endpoint -> l2_local_ollama + 60.0s
    ollama_client = SimpleNamespace(
        config=SimpleNamespace(
            binding="ollama",
            provider_mode="local",
            base_url="http://localhost:11434/v1",
            effective_url="http://localhost:11434/v1",
        )
    )
    monkeypatch.setattr(vision_bridge, "resolve_vision_client", lambda: (ollama_client, "image_description_model"))
    tier_ol, is_ol_local = llm_helpers.resolve_active_vision_tier()
    assert tier_ol == "l2_local_ollama"
    assert is_ol_local is True

    # Cloud endpoint -> l3_cloud_byok + capped at 22.0s
    cloud_client = SimpleNamespace(
        config=SimpleNamespace(
            binding="openai",
            provider_mode="standard",
            base_url="https://api.openai.com/v1",
            effective_url="https://api.openai.com/v1",
        )
    )
    monkeypatch.setattr(vision_bridge, "resolve_vision_client", lambda: (cloud_client, "image_description_model"))
    tier_cloud, is_cloud_local = llm_helpers.resolve_active_vision_tier()
    assert tier_cloud == "l3_cloud_byok"
    assert is_cloud_local is False
    await llm_helpers._call_llm_json(
        "sys",
        "usr",
        timeout_sec=60.0,
        image_data_url=f"data:image/png;base64,{_TINY_PNG_B64}",
    )
    assert seen_timeouts[-1] == 22.0


@pytest.mark.asyncio
async def test_l1_to_l4_zero_500_fallback_with_image_and_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "vlm_fallback.sqlite3"
    sstore = SQLiteSessionStore(db_path=db_path)
    await sstore.ensure_notebook_session("sess_vlm", "VLM Fallback")
    await sstore.upsert_notebook_entries(
        "sess_vlm",
        [
            {
                "question_id": "vlm_q1",
                "question": "Compute derivative of x^2",
                "question_type": "short_answer",
                "correct_answer": "2x",
                "is_correct": False,
                "subject_id": "u_calc",
            }
        ],
    )
    row = await sstore.find_notebook_entry("sess_vlm", "vlm_q1")
    assert row is not None
    entry_id = int(row["id"])

    monkeypatch.setattr(rubric_and_staging, "resolve_active_vision_tier", lambda: ("l4_archived_text_fallback", False))

    async def _raise_unavailable(*_a, **_kw):
        raise RubricUnavailableError("no mmproj")

    monkeypatch.setattr(rubric_and_staging, "_call_llm_json", _raise_unavailable)

    # 1. Image only + VLM unavailable -> L4 symbolic_partial archived photo, NEVER raises RubricUnavailableError / 500
    from deeptutor.api.routers.practice import shared as practice_shared

    monkeypatch.setattr(closed_loop_routes, "get_sqlite_session_store", lambda: sstore)
    monkeypatch.setattr(practice_shared, "get_sqlite_session_store", lambda: sstore)
    monkeypatch.setattr("deeptutor.multi_user.learning_access.assigned_reading_material_ids", lambda: None)
    app = FastAPI()
    app.include_router(closed_loop_routes.router, prefix="/api/question-notebook/practice")
    client = TestClient(app)

    resp_img_only = client.post(
        f"/api/question-notebook/practice/{entry_id}/grade-submission",
        json={
            "user_answer": "",
            "image_base64": f"data:image/png;base64,{_TINY_PNG_B64}",
            "language": "zh",
        },
    )
    assert resp_img_only.status_code == 200, resp_img_only.text
    body1 = resp_img_only.json()
    assert body1["grading_mode"] == "symbolic_partial"
    assert body1["vision_tier_used"] == "l4_archived_text_fallback"
    assert body1["passed"] is False
    assert body1["score_earned"] == 0.0
    assert len(body1["scratchpad_image_urls"]) == 1
    assert "SymPy" in body1["feedback_summary"]

    # 2. Image + non-empty ans_text where deterministic grading returns None (undetermined prose) -> still ZERO 500!
    resp_prose = client.post(
        f"/api/question-notebook/practice/{entry_id}/grade-submission",
        json={
            "user_answer": "see handwritten work on photo",
            "image_base64": f"data:image/png;base64,{_TINY_PNG_B64}",
            "language": "en",
        },
    )
    assert resp_prose.status_code == 200, resp_prose.text
    body2 = resp_prose.json()
    assert body2["grading_mode"] == "symbolic_partial"
    assert body2["vision_tier_used"] == "l4_archived_text_fallback"
    assert body2["transcribed_steps"] == ["see handwritten work on photo"]
    assert len(body2["scratchpad_image_urls"]) == 1

    # 3. Image + valid SymPy key expression ("2*x") while VLM is down -> SymPy fallback verifies it!
    resp_sympy = client.post(
        f"/api/question-notebook/practice/{entry_id}/grade-submission",
        json={
            "user_answer": "2*x",
            "image_base64": f"data:image/png;base64,{_TINY_PNG_B64}",
            "language": "zh",
        },
    )
    assert resp_sympy.status_code == 200, resp_sympy.text
    body3 = resp_sympy.json()
    assert body3["grading_mode"] == "symbolic_verified"
    assert body3["passed"] is True
    assert body3["vision_tier_used"] == "l4_archived_text_fallback"
    assert len(body3["scratchpad_image_urls"]) == 1

    # 4. Text-only submission (no image) with unavailable LLM still raises RubricUnavailableError
    with pytest.raises(RubricUnavailableError):
        await rubric_and_staging.grade_subjective_submission(
            db_path,
            entry={"id": entry_id, "question": "Explain continuity", "correct_answer": "limit equals value"},
            user_answer="it is smooth everywhere",
        )


@pytest.mark.asyncio
async def test_vector_append_rows_sweeps_memory_governor_every_8_batches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    vr_mod.clear_vector_binding_cache()

    kb_id = "gov_kb"
    kb_dir = PathService().get_knowledge_bases_root() / kb_id
    kb_dir.mkdir(parents=True, exist_ok=True)
    hub = DocumentHub.for_kb(kb_dir)

    src = tmp_path / "book.txt"
    src.write_text("dummy", encoding="utf-8")
    from deeptutor.reading.extract import Extraction

    ext = Extraction(units=("page 1",), unit="page", extractor="test", title="book", render_mode="pdf")
    doc_id = hub.register(src, extraction=ext)
    hub.mount_kb(doc_id, kb_id)

    monkeypatch.setattr(
        vr_mod,
        "_binding",
        lambda _h, _k, *, write: ("gov-sig", SimpleNamespace(dim=8)),
    )

    class _FakeEmbedder:
        def supports_multimodal_contents(self) -> bool:
            return False

        async def embed(self, texts, input_type="search_document"):
            _ = input_type
            return [[1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0] for _ in texts]

    monkeypatch.setattr("deeptutor.services.embedding.client.get_embedding_client", lambda _c=None: _FakeEmbedder())

    sweeps = 0
    orig_sweep = memory_governor.sweep

    def _spy_sweep(*args, **kwargs):
        nonlocal sweeps
        sweeps += 1
        return orig_sweep(*args, **kwargs)

    monkeypatch.setattr(memory_governor, "sweep", _spy_sweep)

    chunks = [
        {"chunk_id": f"cid_{i:04d}", "locator": (i % 10) + 1, "text": f"chunk text {i}"}
        for i in range(550)
    ]
    res = await vr_mod.index_native_vectors(hub, kb_id=kb_id, doc_id=doc_id, chunks=chunks)
    assert res["embedded"] == 550
    assert sweeps >= 1, "Expected memory_governor.sweep() at batch 8 (512 chunks)"


def test_headless_tier3_asset_resolver_and_local_packs_integration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    resolver_mod = pytest.importorskip("deeptutor.services.asset_path_resolver")
    from deeptutor.services.voice import local_packs

    forge_root = tmp_path / "forge_ro"
    target_file = forge_root / "s2c_ecosystem" / "audio_briefings" / "h_math.tar"
    target_file.parent.mkdir(parents=True, exist_ok=True)
    target_file.write_bytes(b"tar-stub")

    monkeypatch.setenv("LUCERN_DEV_FORGE_ROOT", str(forge_root))
    hit = resolver_mod.resolve_asset_path(
        install_pack_id="audio-briefings-v1",
        forge_relpath="s2c_ecosystem/audio_briefings/h_math.tar",
        install_dir_rel="model_cache/audio_briefings/v1",
        runtime_home=tmp_path / "runtime",
    )
    assert hit["resolved"] is True
    assert hit["source"] == "forge_direct_mount"
    assert hit["readonly"] is True
    assert hit["copy_performed"] is False

    # Traversal attempt rejected
    with pytest.raises(ValueError):
        resolver_mod.resolve_asset_path(
            install_pack_id="audio-briefings-v1",
            forge_relpath="../escape.tar",
            install_dir_rel="model_cache/audio_briefings/v1",
            runtime_home=tmp_path / "runtime",
        )

    assert local_packs.get_pack_spec("kokoro-v1.1-zh-q8")["pack_id"] == "kokoro-v1.1-zh-q8"
