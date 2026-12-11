"""API tests for Track T3 Reading OCR capabilities/extract, audio-chunks & +0 extensions."""

from __future__ import annotations

import ast
import base64
import inspect
from pathlib import Path
import sys
from types import ModuleType
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import reading as reading_router
from deeptutor.reading import media_jobs as media_jobs_mod


def _make_client(monkeypatch) -> TestClient:
    monkeypatch.setattr(reading_router, "assert_learning_material", lambda _mid: None)
    monkeypatch.setattr(reading_router, "assert_learning_material_mutation", lambda _mid: None)
    app = FastAPI()
    app.include_router(reading_router.router, prefix="/api/reading")
    return TestClient(app)


def _install_fake_umi_ocr(
    monkeypatch,
    *,
    caps: dict | None = None,
    extract_res: dict | None = None,
):
    mod = ModuleType("deeptutor.services.ocr.umi_ocr")
    get_caps = AsyncMock(
        return_value=caps
        or {
            "local_formula_ocr_available": True,
            "umi_ocr_available": False,
            "umi_ocr_url": "http://127.0.0.1:1224",
            "vlm_available": False,
            "active_pack_id": "ocr-umi-rapid-v1",
            "recommended_engine": "formula",
            "probe_reason": "disabled_or_not_running",
        }
    )
    extract_fn = AsyncMock(
        return_value=extract_res
        or {
            "ok": True,
            "markdown": "$$\\int_0^1 x^2\\,dx = \\frac{1}{3}$$",
            "latex": "\\int_0^1 x^2\\,dx = \\frac{1}{3}",
            "engine": "rapid_latex_onnx",
            "elapsed_ms": 42.5,
            "reason": "",
        }
    )
    mod.get_ocr_capabilities = get_caps
    mod.extract_ocr_markdown = extract_fn
    monkeypatch.setitem(sys.modules, "deeptutor.services.ocr.umi_ocr", mod)
    return get_caps, extract_fn


def test_media_extensions_include_opus() -> None:
    assert ".opus" in reading_router._MEDIA_EXTENSIONS


def test_get_reading_ocr_capabilities_forwards_force_probe(monkeypatch) -> None:
    get_caps, _ = _install_fake_umi_ocr(monkeypatch)
    client = _make_client(monkeypatch)

    resp = client.get("/api/reading/ocr/capabilities?force_probe=true")
    assert resp.status_code == 200
    body = resp.json()
    assert body["local_formula_ocr_available"] is True
    assert body["umi_ocr_available"] is False
    assert body["umi_ocr_url"] == "http://127.0.0.1:1224"
    assert body["recommended_engine"] == "formula"
    get_caps.assert_awaited_once_with(force_probe=True)


def test_extract_reading_ocr_and_save_to_wiki_preserves_fsrs_isolation(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    _, extract_fn = _install_fake_umi_ocr(monkeypatch)
    client = _make_client(monkeypatch)

    png_stub = base64.b64encode(b"\x89PNG\r\n\x1a\nfake-png-bytes").decode("ascii")
    resp = client.post(
        "/api/reading/ocr/extract",
        json={
            "image_base64": f"data:image/png;base64,{png_stub}",
            "mode": "formula",
            "language": "zh",
            "material_id": "mat_ocr_test",
            "page_1based": 3,
            "bbox_norm": [0.1, 0.2, 0.8, 0.4],
            "save_to_wiki": True,
            "wiki_title": "Calculus Formula Clip",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["engine"] == "rapid_latex_onnx"
    assert "\\int_0^1" in body["latex"]
    assert body["ingest_id"]
    assert body["mutates_verified_mastered"] is False
    assert body["mutates_fsrs"] is False
    extract_fn.assert_awaited_once()

    # Verify invalid base64 is rejected cleanly with 400
    bad = client.post(
        "/api/reading/ocr/extract",
        json={"image_base64": "!!!not-base64!!!", "mode": "auto"},
    )
    assert bad.status_code == 400


def test_upload_reading_audio_chunk_offloads_to_media_job_service(
    monkeypatch,
    tmp_path: Path,
) -> None:
    recorded_calls: list[dict] = []

    class FakeMediaJobService:
        def __init__(self, store) -> None:
            self.store = store

        def append_audio_chunk(
            self,
            material: str,
            *,
            chunk_index: int,
            pcm16_bytes: bytes,
            sample_rate: int = 16000,
            channels: int = 1,
            chunk_start_ms: int = 0,
            duration_ms: int = 0,
            total_chunks: int | None = None,
            finalize: bool = False,
            language: str = "auto",
        ) -> dict:
            recorded_calls.append(
                {
                    "material": material,
                    "chunk_index": chunk_index,
                    "pcm_len": len(pcm16_bytes),
                    "sample_rate": sample_rate,
                    "channels": channels,
                    "chunk_start_ms": chunk_start_ms,
                    "duration_ms": duration_ms,
                    "total_chunks": total_chunks,
                    "finalize": finalize,
                    "language": language,
                }
            )
            return {
                "material_id": material,
                "job_id": "job_asr_123",
                "chunk_index": chunk_index,
                "received_chunks": chunk_index + 1,
                "total_chunks": total_chunks or 1,
                "status": "queued" if finalize else "receiving",
            }

    monkeypatch.setattr(media_jobs_mod, "MediaJobService", FakeMediaJobService)
    monkeypatch.setattr(reading_router, "_store", lambda: tmp_path)
    client = _make_client(monkeypatch)

    pcm_payload = b"\x00\x01" * 1600
    resp = client.post(
        "/api/reading/materials/mat_audio_1/audio-chunks",
        data={
            "chunk_index": "0",
            "total_chunks": "2",
            "sample_rate": "16000",
            "channels": "1",
            "chunk_start_ms": "0",
            "duration_ms": "120000",
            "finalize": "false",
            "language": "zh",
        },
        files={"audio_chunk": ("chunk_0.pcm", pcm_payload, "application/octet-stream")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["job_id"] == "job_asr_123"
    assert body["status"] == "receiving"
    assert body["received_chunks"] == 1
    assert recorded_calls[0]["pcm_len"] == 3200
    assert recorded_calls[0]["finalize"] is False

    bad_idx = client.post(
        "/api/reading/materials/mat_audio_1/audio-chunks",
        data={"chunk_index": "2", "total_chunks": "2"},
        files={"audio_chunk": ("chunk_2.pcm", pcm_payload, "application/octet-stream")},
    )
    assert bad_idx.status_code == 400


def test_vision_ocr_mode_and_local_ocr_job_capabilities(monkeypatch) -> None:
    _install_fake_umi_ocr(
        monkeypatch,
        caps={
            "local_formula_ocr_available": True,
            "umi_ocr_available": True,
            "umi_ocr_url": "http://127.0.0.1:1224",
            "vlm_available": False,
            "recommended_engine": "formula",
        },
    )
    from deeptutor.reading import vision_ocr as vision_ocr_mod

    ocr_spy = AsyncMock(
        return_value={
            "ok": True,
            "cached": False,
            "vision_required": False,
            "locator": 2,
            "bbox_key": "formula_onnx:full",
            "markdown": "$$x^2$$",
            "model_used": "rapid_latex_onnx",
            "page_hash": "abc",
            "applied": True,
            "revision": 2,
            "fts_reindexed": False,
            "glossary_entry_count": 0,
        }
    )
    monkeypatch.setattr(vision_ocr_mod, "ocr_pdf_page", ocr_spy)
    monkeypatch.setattr(vision_ocr_mod, "get_local_ocr_job", lambda _mid: None)
    monkeypatch.setattr(vision_ocr_mod, "is_local_ocr_available", lambda: False)
    monkeypatch.setattr(
        reading_router,
        "_resolve_vision_capability_status",
        lambda: {
            "vision_model_available": False,
            "vision_model_source": "none",
            "vision_model_name": "",
        },
    )

    client = _make_client(monkeypatch)

    ocr_resp = client.post(
        "/api/reading/materials/mat_ocr_2/pages/2/vision-ocr",
        json={"mode": "formula", "language": "zh", "apply_to_store": True},
    )
    assert ocr_resp.status_code == 200
    assert ocr_spy.await_args.kwargs["mode"] == "formula"

    job_resp = client.get("/api/reading/materials/mat_ocr_2/local-ocr-jobs")
    assert job_resp.status_code == 200
    job_body = job_resp.json()
    assert job_body["local_formula_ocr_available"] is True
    assert job_body["umi_ocr_available"] is True


def test_new_reading_routes_are_browser_surface_and_await_properly() -> None:
    src = Path(inspect.getfile(reading_router)).read_text(encoding="utf-8")
    tree = ast.parse(src)
    target_fns = {
        "get_reading_ocr_capabilities_endpoint",
        "extract_reading_ocr_endpoint",
        "upload_reading_audio_chunk_endpoint",
    }
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncFunctionDef) and node.name in target_fns:
            found.add(node.name)
            has_await = any(isinstance(sub, ast.Await) for sub in ast.walk(node))
            assert has_await, f"{node.name} must contain at least one await"
    assert found == target_fns

    routes_by_op = {
        getattr(r, "operation_id", None): r
        for r in reading_router.router.routes
        if getattr(r, "operation_id", None)
        in {
            "get_reading_ocr_capabilities",
            "extract_reading_ocr",
            "upload_reading_audio_chunk",
        }
    }
    assert len(routes_by_op) == 3
    for op_id, route in routes_by_op.items():
        extra = getattr(route, "openapi_extra", None) or {}
        assert extra.get("x-contract-surface") == "browser", op_id
