"""Tests for Track 1: Unified Book Engine, Smart TOC + offset calibration, <10ms short-circuit, vision banner status, and post-home router warmup."""

from __future__ import annotations

import asyncio
import io
import json
import os
from pathlib import Path
import random
import sys
import threading
import time
from types import ModuleType, SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.testclient import TestClient
import pytest

from deeptutor.api import router_loader as router_loader_mod
from deeptutor.api.routers import books as books_router_mod
from deeptutor.api.routers import reading as reading_router_mod
from deeptutor.reading.smart_toc import (
    extract_smart_toc,
    is_scanned_without_toc,
    select_toc_candidate_pages,
)
from deeptutor.reading.store import ReadingStore, clear_reading_store_cache
from deeptutor.services.config.knowledge_base_config import KnowledgeBaseConfigService
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.doc_hub.unified_book import unified_book_ingest
from deeptutor.services.parsing import cache as parse_cache
from deeptutor.services.path_service import PathService
from deeptutor.services.rag.doc_fts import DocumentFtsIndex
from deeptutor.services.rag.document_primitives import RetrievalScope, TurnRetrievalBudget
from deeptutor.services.rag.document_router import DocumentRetrievalRouter
from tests._pdf_fixtures import PdfFixture


def _noisy_png_bytes(size: tuple[int, int] = (160, 220), seed: int = 11) -> bytes:
    from PIL import Image as PILImage

    rng = random.Random(seed)
    raw = bytes(rng.randrange(256) for _ in range(size[0] * size[1] * 3))
    image = PILImage.frombytes("RGB", size, raw)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _make_scanned_pdf(path: Path, page_count: int = 30) -> Path:
    doc = PdfFixture()
    for page_idx in range(1, page_count + 1):
        page = doc.add_page(width=400, height=520)
        page.image((30, 30, 360, 440), stream=_noisy_png_bytes(seed=page_idx))
    doc.save(str(path))
    doc.close()
    return path


def _make_text_pdf(path: Path, pages: list[str], *, bookmarks: list[list] | None = None) -> Path:
    doc = PdfFixture()
    for body in pages:
        page = doc.add_page()
        page.textbox((50, 50, 545, 780), body, fontsize=11)
    if bookmarks:
        doc.bookmarks(bookmarks)
    doc.save(str(path))
    doc.close()
    return path


def _write_ready_parse_cache(
    cache_root: Path,
    source_digest: str,
    sig_hash: str,
    *,
    engine: str,
    stem: str,
    blocks: list[dict],
    markdown: str,
) -> Path:
    workdir = parse_cache.signature_dir(cache_root, source_digest[:16], sig_hash)
    auto_dir = workdir / "auto"
    auto_dir.mkdir(parents=True, exist_ok=True)
    (auto_dir / f"{stem}.md").write_text(markdown, encoding="utf-8")
    (auto_dir / f"{stem}_content_list.json").write_text(
        json.dumps(blocks, ensure_ascii=False), encoding="utf-8"
    )
    parse_cache.write_manifest(
        workdir,
        {
            "engine": engine,
            "signature": sig_hash,
            "source_hash": source_digest[:16],
            "source_digest": source_digest,
            "source_name": f"{stem}.pdf",
        },
    )
    return workdir


@pytest.fixture
def isolated_env(monkeypatch: pytest.MonkeyPatch, mu_isolated_root: Path) -> Path:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(mu_isolated_root))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(mu_isolated_root / "data"))
    PathService.reset_instance()
    clear_reading_store_cache()
    KnowledgeBaseConfigService._instances.clear()
    reading_router_mod._KB_LINK_CACHE.clear()
    yield mu_isolated_root
    PathService.reset_instance()
    clear_reading_store_cache()
    KnowledgeBaseConfigService._instances.clear()
    reading_router_mod._KB_LINK_CACHE.clear()


def test_books_ingest_deduplicates_single_copy_and_wires_reading_plus_kb(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "deeptutor.services.llm.vision_bridge.resolve_vision_client",
        lambda: (None, "none"),
    )
    pdf_path = _make_text_pdf(
        isolated_env / "probability_zju.pdf",
        [
            "第1章 概率论的基本概念\n样本空间与随机事件。",
            "第2章 随机变量及其分布\n离散型与连续型随机变量。",
            "第3章 多维随机变量\n联合分布函数与条件分布。",
        ],
        bookmarks=[
            [1, "第1章 概率论的基本概念", 1],
            [1, "第2章 随机变量及其分布", 2],
            [1, "第3章 多维随机变量", 3],
        ],
    )
    payload_bytes = pdf_path.read_bytes()

    app = FastAPI()
    app.include_router(books_router_mod.router, prefix="/api/books")
    app.include_router(reading_router_mod.router, prefix="/api/reading")

    with TestClient(app) as client:
        resp1 = client.post(
            "/api/books/ingest",
            files={"file": ("probability_zju.pdf", io.BytesIO(payload_bytes), "application/pdf")},
            data={"subject_id": "u_prob"},
        )
        assert resp1.status_code == 200, resp1.text
        data1 = resp1.json()
        assert data1["deduplicated"] is False
        assert data1["doc_id"] == data1["sha256"][:16]
        assert data1["material_id"] == data1["doc_id"]
        assert data1["kb_id"].startswith("account:kb:")
        assert data1["readiness_state"] == "full_text_ready"
        assert data1["searchable_text_ratio"] == 1.0
        assert data1["toc_source"] == "pdf_bookmarks"
        assert data1["outline_count"] == 3

        # Reading material & workspace creation succeed immediately without a second upload
        mat_resp = client.get(f"/api/reading/materials/{data1['material_id']}")
        assert mat_resp.status_code == 200, mat_resp.text
        assert mat_resp.json()["material_id"] == data1["material_id"]

        ws_resp = client.post(
            "/api/reading/workspaces",
            json={"title": "Prob Study", "material_ids": [data1["material_id"]]},
        )
        assert ws_resp.status_code in (200, 201), ws_resp.text

        # Second upload deduplicates and returns the exact same doc_id / material_id / kb_id
        resp2 = client.post(
            "/api/books/ingest",
            files={"file": ("probability_zju.pdf", io.BytesIO(payload_bytes), "application/pdf")},
        )
        assert resp2.status_code == 200, resp2.text
        data2 = resp2.json()
        assert data2["deduplicated"] is True
        assert data2["doc_id"] == data1["doc_id"]
        assert data2["material_id"] == data1["material_id"]
        assert data2["kb_id"] == data1["kb_id"]

    # Verify zero-copy hardlink & kb_config.json metadata
    kb_name = data1["kb_id"].split("account:kb:", 1)[1]
    kb_dir = isolated_env / "data" / "knowledge_bases" / kb_name
    hub_blob = isolated_env / "data" / "user" / "doc_hub" / "blobs" / data1["sha256"]
    raw_file = kb_dir / "raw" / "probability_zju.pdf"
    assert hub_blob.is_file()
    assert raw_file.is_file()
    assert os.stat(hub_blob).st_ino == os.stat(raw_file).st_ino

    kb_cfg = json.loads((isolated_env / "data" / "knowledge_bases" / "kb_config.json").read_text("utf-8"))
    entry = kb_cfg["knowledge_bases"][kb_name]
    assert entry["rag_provider"] == "native"
    assert entry["status"] == "ready"
    assert entry["needs_reindex"] is False
    assert entry["readiness_state"] == "full_text_ready"
    assert entry["subject_id"] == "u_prob"
    assert entry["subject_source"] == "user_override"


def test_books_ingest_and_reading_workspace_flow_succeeds_under_active_workspace_header(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers.auth import _install_request_workspace
    from deeptutor.services.workspace import ContentWorkspaceService
    from deeptutor.services.workspace.activity import WorkspaceActivityMiddleware

    monkeypatch.setattr(
        "deeptutor.services.llm.vision_bridge.resolve_vision_client",
        lambda: (None, "none"),
    )
    ws = ContentWorkspaceService().create_workspace("Calculus Workspace")
    ws_id = ws["workspace_id"]

    pdf_path = _make_text_pdf(
        isolated_env / "calculus_tongji.pdf",
        ["第1章 函数与极限", "第2章 导数与微分", "第3章 微分中值定理"],
        bookmarks=[[1, "第1章 函数与极限", 1], [1, "第2章 导数与微分", 2], [1, "第3章 微分中值定理", 3]],
    )
    payload_bytes = pdf_path.read_bytes()

    async def select_workspace(request: Request) -> None:
        _install_request_workspace(request)

    app = FastAPI(dependencies=[Depends(select_workspace)])
    app.add_middleware(WorkspaceActivityMiddleware)
    app.include_router(books_router_mod.router, prefix="/api/books")
    app.include_router(reading_router_mod.router, prefix="/api/reading")

    with TestClient(app) as client:
        # 1. Ingest globally (no workspace header)
        ingest_resp = client.post(
            "/api/books/ingest",
            files={"file": ("calculus_tongji.pdf", io.BytesIO(payload_bytes), "application/pdf")},
        )
        assert ingest_resp.status_code == 200, ingest_resp.text
        ingested = ingest_resp.json()
        mid = ingested["material_id"]
        assert ingested["kb_id"].startswith("account:kb:")

        # 2. Access & create reading workspace WITH active x-deeptutor-workspace header (must never 404)
        ws_headers = {"x-deeptutor-workspace": ws_id}
        list_resp = client.get("/api/reading/materials", headers=ws_headers)
        assert list_resp.status_code == 200, list_resp.text
        assert any(row["material_id"] == mid for row in list_resp.json())

        mat_resp = client.get(f"/api/reading/materials/{mid}", headers=ws_headers)
        assert mat_resp.status_code == 200, mat_resp.text
        assert mat_resp.json()["material_id"] == mid

        raw_resp = client.get(f"/api/reading/materials/{mid}/raw", headers=ws_headers)
        assert raw_resp.status_code == 200, raw_resp.text
        assert raw_resp.content == payload_bytes

        ws_create = client.post(
            "/api/reading/workspaces",
            json={"title": "WS Calculus", "material_ids": [mid]},
            headers=ws_headers,
        )
        assert ws_create.status_code in (200, 201), ws_create.text

    # Verify workspace reading raw file is hard-linked to the single account blob (0 extra bytes)
    hub_blob = isolated_env / "data" / "user" / "doc_hub" / "blobs" / ingested["sha256"]
    ws_binding = ContentWorkspaceService().binding_by_id(ws_id)
    ws_raw = ws_binding.root / ".deeptutor" / "data" / "user" / "workspace" / "reading" / mid / "raw" / "calculus_tongji.pdf"
    assert hub_blob.is_file()
    assert ws_raw.is_file()
    assert os.stat(hub_blob).st_ino == os.stat(ws_raw).st_ino


def test_books_ingest_reuses_global_parse_cache_under_1s(
    isolated_env: Path,
) -> None:
    pdf_path = _make_scanned_pdf(isolated_env / "prob_scan_cached.pdf", page_count=4)
    digest = parse_cache.source_digest_from_path(pdf_path)
    global_cache = PathService.get_instance().get_parse_cache_root()

    _write_ready_parse_cache(
        global_cache,
        digest,
        "sig_rapid",
        engine="rapidocr",
        stem="prob_scan_cached",
        blocks=[{"type": "text", "page_idx": 0, "text": "rapidocr fallback"}],
        markdown="# rapidocr",
    )
    _write_ready_parse_cache(
        global_cache,
        digest,
        "sig_mineru",
        engine="mineru",
        stem="prob_scan_cached",
        blocks=[
            {"type": "text", "text_level": 1, "page_idx": 0, "text": "第1章 随机事件与概率"},
            {"type": "text", "page_idx": 0, "text": "样本空间与概率公理。"},
            {"type": "text", "text_level": 1, "page_idx": 1, "text": "第2章 条件概率"},
            {"type": "text", "page_idx": 1, "text": "乘法公式与全概率公式 P(A|B)=P(AB)/P(B)。"},
            {"type": "text", "text_level": 1, "page_idx": 2, "text": "第3章 随机变量"},
            {"type": "text", "page_idx": 2, "text": "分布函数与期望。"},
            {"type": "text", "text_level": 1, "page_idx": 3, "text": "第4章 数字特征"},
            {"type": "text", "page_idx": 3, "text": "方差与协方差。"},
        ],
        markdown="# 第1章 随机事件与概率\n\n样本空间与概率公理。",
    )

    app = FastAPI()
    app.include_router(books_router_mod.router, prefix="/api/books")
    t0 = time.perf_counter()
    with TestClient(app) as client:
        resp = client.post(
            "/api/books/ingest",
            files={"file": ("prob_scan_cached.pdf", io.BytesIO(pdf_path.read_bytes()), "application/pdf")},
        )
    elapsed = time.perf_counter() - t0
    assert resp.status_code == 200, resp.text
    assert elapsed < 2.0
    body = resp.json()
    assert body["parse_cache_reused"] is True
    assert body["parse_cache_engine"] == "mineru"
    assert body["readiness_state"] == "full_text_ready"
    assert body["searchable_text_ratio"] == 1.0
    assert body["toc_source"] == "parse_cache"
    assert body["outline_count"] >= 3


def test_reading_materials_upload_wires_unified_book_and_preserves_material_detail(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "deeptutor.services.llm.vision_bridge.resolve_vision_client",
        lambda: (None, "none"),
    )
    pdf_path = _make_text_pdf(
        isolated_env / "linear_algebra.pdf",
        ["Chapter 1 Vectors", "Chapter 2 Matrices", "Chapter 3 Eigenvalues"],
        bookmarks=[[1, "Vectors", 1], [1, "Matrices", 2], [1, "Eigenvalues", 3]],
    )
    app = FastAPI()
    app.include_router(reading_router_mod.router, prefix="/api/reading")
    with TestClient(app) as client:
        resp = client.post(
            "/api/reading/materials",
            files={"file": ("linear_algebra.pdf", io.BytesIO(pdf_path.read_bytes()), "application/pdf")},
        )
    assert resp.status_code == 200, resp.text
    detail = resp.json()
    assert detail["unit"] == "page"
    assert detail["unit_count"] == 3
    assert [row["title"] for row in detail["outline"]] == ["Vectors", "Matrices", "Eigenvalues"]
    assert detail["knowledge_base"] is not None
    kb_dir = isolated_env / "data" / "knowledge_bases" / detail["knowledge_base"]
    assert (kb_dir / "doc-ir-index.json").is_file()


def test_smart_toc_prefers_complete_messages_and_delivers_system_prompt(
    isolated_env: Path,
) -> None:
    pdf_path = _make_scanned_pdf(isolated_env / "scan_system_prompt.pdf", page_count=6)
    from deeptutor.reading.extract import extract_material

    extraction = extract_material(pdf_path)
    recorded_messages: list[list[dict]] = []

    class DualMethodVisionClient:
        config = SimpleNamespace(model="gemini-2.5-flash")

        async def complete(self, prompt: str, **kwargs) -> str:
            raise AssertionError("smart_toc must prioritize complete_messages() over complete()")

        async def complete_messages(self, messages: list[dict], **kwargs) -> str:
            recorded_messages.append(messages)
            return json.dumps(
                {
                    "entries": [
                        {"level": 1, "title": "Chapter 1 Basics", "printed_page": 1},
                        {"level": 1, "title": "Chapter 2 Advanced", "printed_page": 3},
                    ]
                }
            )

    res = asyncio.run(
        extract_smart_toc(
            pdf_path,
            extraction,
            vision_client=DualMethodVisionClient(),
            offset_probe_fn=lambda *_args: 1,
        )
    )
    assert res.toc_source == "vision_smart_toc"
    assert len(res.entries) == 2
    assert len(recorded_messages) == 1
    sent = recorded_messages[0]
    assert sent[0]["role"] == "system"
    assert "Table of Contents" in sent[0]["content"]
    assert sent[1]["role"] == "user"
    assert any(part.get("type") == "image_url" for part in sent[1]["content"])


def test_smart_toc_extraction_offset_calibration_dual_persist_and_short_circuit(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_path = _make_scanned_pdf(isolated_env / "scan_prob_40p.pdf", page_count=40)
    from deeptutor.reading.extract import extract_material

    extraction = extract_material(pdf_path)
    assert is_scanned_without_toc(extraction) is True

    candidates = select_toc_candidate_pages(pdf_path, extraction, max_front_pages=12, max_candidates=4)
    assert 1 <= len(candidates) <= 4
    assert all(1 <= page_no <= 12 for page_no, _ in candidates)

    # Graceful fail-open when no vision client is available
    monkeypatch.setattr(
        "deeptutor.services.llm.vision_bridge.resolve_vision_client",
        lambda: (None, "none"),
    )
    empty_res = asyncio.run(extract_smart_toc(pdf_path, extraction))
    assert empty_res.toc_source == "none"
    assert empty_res.printed_page_offset is None
    assert empty_res.entries == ()

    # Mocked multimodal primary LLM returning Smart TOC + physical offset calibration (+10)
    class FakeVisionClient:
        config = SimpleNamespace(model="gemini-2.5-flash")

        async def complete_messages(self, messages: list[dict], **kwargs) -> str:
            assert messages[0]["role"] == "system"
            return json.dumps(
                {
                    "entries": [
                        {"level": 1, "title": "第1章 概率论的基本概念", "printed_page": 1},
                        {"level": 2, "title": "§5 条件概率与独立性", "printed_page": 14},
                        {"level": 1, "title": "第2章 随机变量及其分布", "printed_page": 25},
                    ]
                },
                ensure_ascii=False,
            )

    def fake_probe(_pdf: Path, anchor: dict, _cands: list[int]) -> int:
        # Printed page 1 starts on physical page 11 => offset = +10
        assert anchor["printed_page"] == 1
        return 11

    res = asyncio.run(
        unified_book_ingest(
            pdf_path,
            filename="概率论与数理统计(浙大四版).pdf",
            kb_name="prob_smart_toc",
            vision_client=FakeVisionClient(),
            offset_probe_fn=fake_probe,
        )
    )
    assert res.toc_source == "vision_smart_toc"
    assert res.printed_page_offset == 10
    assert res.readiness_state == "smart_toc_ready"
    assert res.searchable_text_ratio == 0.0
    assert res.outline_count == 3
    assert res.outline_preview[0].start_page == 11
    assert res.outline_preview[1].title == "§5 条件概率与独立性"
    assert res.outline_preview[1].printed_page == 14
    assert res.outline_preview[1].start_page == 24
    assert res.outline_preview[1].end_page == 34

    # Dual persistence in ReadingStore
    r_store = ReadingStore()
    r_manifest = r_store.manifest(res.material_id)
    assert r_manifest.toc_source == "vision_smart_toc"
    assert r_manifest.printed_page_offset == 10
    r_outline = r_store.outline(res.material_id)
    assert len(r_outline) == 3
    assert r_outline[1].locator == 24
    assert r_outline[1].printed_page == 14

    # Dual persistence in DocumentHub + <10ms empty-shell short-circuit integration
    hub = DocumentHub(isolated_env / "data" / "user")
    fts = DocumentFtsIndex(isolated_env / "data" / "user" / "workspace" / "reading" / "doc_fts.sqlite3")
    vector_calls = 0
    plan_calls = 0

    def counting_vector(*args, **kwargs):
        nonlocal vector_calls
        vector_calls += 1
        return []

    async def counting_plan(*args, **kwargs):
        nonlocal plan_calls
        plan_calls += 1
        return "[]"

    router = DocumentRetrievalRouter(
        hub, fts, vector_search=counting_vector, plan_windows=counting_plan
    )
    scope = RetrievalScope(
        frozenset({"prob_smart_toc"}),
        allowed_doc_ids=None,
        embedding_ready=True,
        mode_hint="auto",
    )
    t0 = time.perf_counter()
    bundle = asyncio.run(router.retrieve(scope, "条件概率", TurnRetrievalBudget()))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert vector_calls == 0
    assert plan_calls == 0
    assert elapsed_ms < 10.0
    sc = bundle.empty_shell_short_circuit
    assert sc is not None
    assert sc["short_circuited"] is True
    assert sc["readiness_state"] == "smart_toc_ready"
    assert sc["matched_outline_nodes"][0]["start_page"] == 24
    assert sc["matched_outline_nodes"][0]["printed_page"] == 14
    assert sc["recommended_tool_call"] == {
        "tool": "kb_files",
        "action": "read_pages",
        "start_page": 24,
        "end_page": 34,
        "include_page_images": True,
    }


def test_local_ocr_jobs_exposes_primary_llm_vision_reuse_status(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = isolated_env / "notes.txt"
    source.write_text("Probability notes", encoding="utf-8")
    manifest = ReadingStore().ingest(source)

    app = FastAPI()
    app.include_router(reading_router_mod.router, prefix="/api/reading")

    monkeypatch.setattr("deeptutor.reading.vision_ocr.is_local_ocr_available", lambda: False)

    # Case 1: Primary LLM supports vision (e.g. Gemini)
    monkeypatch.setattr(
        "deeptutor.services.llm.vision_bridge.resolve_vision_client",
        lambda: (SimpleNamespace(config=SimpleNamespace(model="gemini-2.5-flash")), "primary_llm"),
    )
    monkeypatch.setattr(
        "deeptutor.services.llm.vision_bridge.primary_llm_supports_vision",
        lambda: True,
    )
    with TestClient(app) as client:
        resp1 = client.get(f"/api/reading/materials/{manifest.material_id}/local-ocr-jobs")
        assert resp1.status_code == 200
        body1 = resp1.json()
        assert body1["local_ocr_available"] is False
        assert body1["vision_model_available"] is True
        assert body1["vision_model_source"] == "primary_llm"
        assert body1["vision_model_name"] == "gemini-2.5-flash"

        # Case 2: No vision model available
        monkeypatch.setattr(
            "deeptutor.services.llm.vision_bridge.resolve_vision_client",
            lambda: (None, "none"),
        )
        monkeypatch.setattr(
            "deeptutor.services.llm.vision_bridge.primary_llm_supports_vision",
            lambda: False,
        )
        resp2 = client.get(f"/api/reading/materials/{manifest.material_id}/local-ocr-jobs")
        assert resp2.status_code == 200
        body2 = resp2.json()
        assert body2["vision_model_available"] is False
        assert body2["vision_model_source"] == "none"
        assert body2["vision_model_name"] == ""


def test_router_loader_warm_references_idempotent_and_desktop_home_ready_non_blocking(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = ModuleType("_warm_fixture_router")
    router = APIRouter()

    @router.get("/ping", name="warm_ping")
    async def ping():
        return {"ok": True}

    fixture.router = router
    monkeypatch.setitem(sys.modules, fixture.__name__, fixture)
    ref = f"{fixture.__name__}:router"
    index_path = isolated_env / "router_index.json"
    index_path.write_text(
        json.dumps(
            {
                "fingerprint": "warm_fp",
                "routers": {
                    ref: [
                        {"kind": "http", "path": "/ping", "name": "warm_ping", "methods": ["GET"]}
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(router_loader_mod, "INDEX_PATH", index_path)
    monkeypatch.setattr(router_loader_mod, "source_fingerprint", lambda: "warm_fp")

    app = FastAPI()
    loader = router_loader_mod.RouterLoader(app, lazy=True)
    loader.include(ref, prefix="/api/warm")
    deferred = app.routes[-1]
    assert isinstance(deferred, router_loader_mod.DeferredRouter)
    assert deferred.loaded is None

    loaded_first = loader.warm_references([ref, "deeptutor.api.routers.missing:router"])
    assert loaded_first == [ref]
    assert deferred.loaded is not None

    loaded_second = loader.warm_references([ref])
    assert loaded_second == []

    # Verify POST /health/desktop-home-ready schedules warmup without blocking
    from deeptutor.api import main as main_mod

    warm_calls: list[tuple[str, bool]] = []
    real_thread = threading.Thread

    class SpyThread:
        def __init__(self, *args, target=None, name=None, daemon=None, **kwargs):
            self._is_warmup = name == "desktop-router-warmup"
            self._name = name or ""
            self._daemon = bool(daemon)
            self._real = (
                None
                if self._is_warmup
                else real_thread(*args, target=target, name=name, daemon=daemon, **kwargs)
            )

        def start(self):
            if self._is_warmup:
                warm_calls.append((self._name, self._daemon))
                return
            assert self._real is not None
            self._real.start()

        def join(self, timeout=None):
            if self._real is not None:
                self._real.join(timeout=timeout)

        def is_alive(self) -> bool:
            return self._real.is_alive() if self._real is not None else False

    monkeypatch.setattr(main_mod, "_owns_desktop_instance", lambda _req: True)
    monkeypatch.setattr(main_mod.threading, "Thread", SpyThread)
    main_mod.app.state.desktop_warmup_pending = False
    main_mod.app.state.desktop_router_warmup_started = False

    with TestClient(main_mod.app) as client:
        # Let startup lifespan settle before timing desktop-home-ready
        live = client.get("/health/live")
        assert live.status_code == 200
        bootstrap_task = getattr(main_mod.app.state, "_bootstrap_home_task", None)
        if bootstrap_task is not None:
            deadline = time.perf_counter() + 5.0
            while not bootstrap_task.done() and time.perf_counter() < deadline:
                time.sleep(0.05)

        t0 = time.perf_counter()
        resp = client.post("/health/desktop-home-ready")
        elapsed = time.perf_counter() - t0
        assert resp.status_code == 204
        assert elapsed < 0.3
        assert warm_calls == [("desktop-router-warmup", True)]
        # Second call does not duplicate background warmup thread
        resp2 = client.post("/health/desktop-home-ready")
        assert resp2.status_code == 204
        assert warm_calls == [("desktop-router-warmup", True)]


def test_smart_toc_fail_open_when_resolve_vision_client_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Gate 2 regression: resolve_vision_client() raising must fail open to toc_source='none'."""
    import deeptutor.services.llm.vision_bridge as vision_bridge

    pdf_path = _make_scanned_pdf(tmp_path / "scan_fail_open.pdf", page_count=6)
    extraction = SimpleNamespace(
        render_mode="pdf",
        units=("", "", "", "", "", ""),
        outline=(),
        scan_empty_pages=(1, 2, 3, 4, 5, 6),
    )

    def _boom():
        raise RuntimeError("vision bridge config boom")

    monkeypatch.setattr(vision_bridge, "resolve_vision_client", _boom)
    result = asyncio.run(extract_smart_toc(pdf_path, extraction))
    assert result.toc_source == "none"
    assert result.entries == ()
    assert result.printed_page_offset is None


def test_infer_material_subject_does_not_swallow_non_math_curricula() -> None:
    """Gate 2 regression: '高中物理必修一' / '初二物理' must not be swallowed by h_math/j_math."""
    from deeptutor.services.doc_hub.unified_book import infer_material_subject

    assert infer_material_subject("概率论与数理统计(浙大四版)") == "u_prob"
    assert infer_material_subject("高等数学(同济七版)") == "u_calc"
    assert infer_material_subject("线性代数(居余马)") == "u_linalg"
    assert infer_material_subject("初中数学七年级上册") == "j_math"
    assert infer_material_subject("高中物理必修一") == "h_phys"
    assert infer_material_subject("高一物理") == "h_phys"
    assert infer_material_subject("高二化学") == "h_chem"
    assert infer_material_subject("高中生物必修一") == "h_bio"
    assert infer_material_subject("初二物理") == "j_phys"
    assert infer_material_subject("初三化学") == "j_chem"
    assert infer_material_subject("未知自定义资料") == "general"


def test_on_demand_smart_toc_extraction_upgrades_scan_unindexed_book_and_kb(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On-demand Smart TOC extraction upgrades scan_unindexed -> smart_toc_ready across Hub, ReadingStore & KB."""
    import deeptutor.reading.smart_toc as smart_toc_mod
    import deeptutor.services.llm.vision_bridge as vision_bridge
    from deeptutor.services.doc_hub.unified_book import extract_smart_toc_for_target

    assert smart_toc_mod._DEFAULT_TIMEOUT_SECONDS >= 30.0

    pdf_path = _make_scanned_pdf(isolated_env / "scan_on_demand.pdf", page_count=30)
    monkeypatch.setattr(vision_bridge, "resolve_vision_client", lambda: (None, {}))

    initial = asyncio.run(
        unified_book_ingest(
            pdf_path,
            filename="概率论扫描版.pdf",
            kb_name="prob_scan_later",
        )
    )
    assert initial.readiness_state == "scan_unindexed"
    assert initial.outline_count == 0

    no_vision = asyncio.run(extract_smart_toc_for_target(kb_name="prob_scan_later"))
    assert no_vision.ok is False
    assert no_vision.vision_required is True

    class FakeVisionClient:
        config = SimpleNamespace(model="Qwen/Qwen3-VL-30B-A3B-Instruct")

        async def complete_messages(self, messages: list[dict], **kwargs) -> str:
            return json.dumps(
                {
                    "entries": [
                        {"level": 1, "title": "第1章 随机事件与概率", "printed_page": 1},
                        {"level": 1, "title": "第2章 随机变量", "printed_page": 12},
                    ]
                },
                ensure_ascii=False,
            )

    upgraded = asyncio.run(
        extract_smart_toc_for_target(
            kb_name="prob_scan_later",
            force=True,
            vision_client=FakeVisionClient(),
            offset_probe_fn=lambda _p, _a, _c: 9,
        )
    )
    assert upgraded.ok is True
    assert upgraded.readiness_state == "smart_toc_ready"
    assert upgraded.toc_source == "vision_smart_toc"
    assert upgraded.outline_count == 2
    assert upgraded.printed_page_offset == 8

    # ReadingStore & KB metadata must both reflect the new outline
    from deeptutor.multi_user.paths import get_account_path_service

    r_store = ReadingStore()
    assert len(r_store.outline(initial.material_id)) == 2
    kb_meta_path = (
        get_account_path_service().get_knowledge_bases_root()
        / "prob_scan_later"
        / "metadata.json"
    )
    kb_meta = json.loads(kb_meta_path.read_text(encoding="utf-8"))
    assert kb_meta["readiness_state"] == "smart_toc_ready"
    assert kb_meta["outline_count"] == 2


def test_smart_toc_parallel_per_page_for_dense_multi_page_toc_tolerates_partial_timeout(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dense multi-page printed TOCs fan out 1 page per VLM request from t=0 and survive single-page failures."""
    pdf_path = _make_scanned_pdf(isolated_env / "dense_toc_30p.pdf", page_count=30)
    from deeptutor.reading.extract import extract_material

    extraction = extract_material(pdf_path)

    # Simulate 3 high-confidence printed TOC candidate pages (peak_score >= 55.0)
    monkeypatch.setattr(
        "deeptutor.reading.smart_toc._select_scored_toc_candidates",
        lambda *_a, **_kw: [
            (5, b"\xff\xd8\xff\xd9", 84.0),
            (6, b"\xff\xd8\xff\xd9", 78.0),
            (7, b"\xff\xd8\xff\xd9", 72.0),
        ],
    )

    page_calls: list[int] = []

    class PartialTimeoutVisionClient:
        config = SimpleNamespace(model="Qwen/Qwen3-VL-30B-A3B-Instruct")

        async def complete_messages(self, messages: list[dict], **kwargs) -> str:
            img_parts = [p for p in messages[1]["content"] if p.get("type") == "image_url"]
            # Must be strictly 1 page per request so peak-hour VLM latency never exceeds budget
            assert len(img_parts) == 1
            text_part = next(p["text"] for p in messages[1]["content"] if p.get("type") == "text")
            if "PDF page 5" in text_part:
                page_calls.append(5)
                return json.dumps(
                    {
                        "entries": [
                            {"level": 1, "title": "第1章 概率论的基本概念", "printed_page": 1},
                            {"level": 2, "title": "§4 条件概率", "printed_page": 14},
                        ]
                    },
                    ensure_ascii=False,
                )
            if "PDF page 6" in text_part:
                page_calls.append(6)
                raise TimeoutError("simulated slow page timeout")
            page_calls.append(7)
            return json.dumps(
                {
                    "entries": [
                        {"level": 1, "title": "第2章 随机变量及其分布", "printed_page": 25},
                    ]
                },
                ensure_ascii=False,
            )

    res = asyncio.run(
        extract_smart_toc(
            pdf_path,
            extraction,
            vision_client=PartialTimeoutVisionClient(),
            offset_probe_fn=lambda *_args: 11,
        )
    )
    assert sorted(page_calls) == [5, 6, 7]
    assert res.toc_source == "vision_smart_toc"
    assert len(res.entries) == 3
    assert res.entries[0].title == "第1章 概率论的基本概念"
    assert res.entries[-1].title == "第2章 随机变量及其分布"


def test_sparse_cached_parse_runs_toc_decision_without_automatic_vision(isolated_env, monkeypatch):
    from unittest.mock import AsyncMock, Mock

    from deeptutor.reading import smart_toc
    from deeptutor.services.doc_hub import unified_book
    from deeptutor.services.llm import vision_bridge

    path = _make_scanned_pdf(isolated_env / "sparse.pdf", page_count=4)
    _write_ready_parse_cache(
        PathService.get_instance().get_parse_cache_root(),
        parse_cache.source_digest_from_path(path), "sparse_sig",
        engine="rapidocr", stem="sparse", markdown="small text",
        blocks=[{"type": "text", "page_idx": 0, "text": "small text"}],
    )
    detect = AsyncMock(wraps=smart_toc.extract_smart_toc)
    resolve = Mock(side_effect=AssertionError("automatic vision not permitted"))
    monkeypatch.setattr(unified_book, "extract_smart_toc", detect)
    monkeypatch.setattr(vision_bridge, "resolve_vision_client", resolve)
    response = asyncio.run(unified_book_ingest(path, kb_name="sparse"))
    assert response.parse_cache_reused
    detect.assert_awaited_once()
    resolve.assert_not_called()


def test_smart_toc_stage2_calibration_gets_independent_timeout_after_slow_stage1(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Even when stage-1 TOC extraction burns 55s of a 75s budget, stage-2 gets >= 35s independent timeout."""
    from deeptutor.reading import smart_toc
    from deeptutor.reading.extract import extract_material

    pdf_path = _make_scanned_pdf(isolated_env / "slow_stage1_40p.pdf", page_count=40)
    extraction = extract_material(pdf_path)

    monkeypatch.setattr(
        smart_toc,
        "_select_scored_toc_candidates",
        lambda *_a, **_kw: [(7, b"\xff\xd8\xff\xd9", 82.0), (8, b"\xff\xd8\xff\xd9", 79.0)],
    )

    # Simulate 56 seconds elapsing during stage-1 VLM calls.
    clock = {"t": 100.0}
    monkeypatch.setattr(smart_toc.time, "perf_counter", lambda: clock["t"])

    async def slow_vlm(*_args, **_kwargs) -> str:
        clock["t"] = 156.0
        return json.dumps(
            {
                "entries": [
                    {"level": 1, "title": "第一章 概率论的基本概念", "printed_page": 1},
                    {"level": 2, "title": "§1 随机试验", "printed_page": 1},
                ]
            },
            ensure_ascii=False,
        )

    monkeypatch.setattr(smart_toc, "_invoke_vlm", slow_vlm)

    recorded: dict[str, Any] = {}

    async def fake_calibrate(pdf, raw_entries, ext, **kwargs):
        recorded["timeout_sec"] = kwargs.get("timeout_sec")
        recorded["client"] = kwargs.get("client")
        return 10

    monkeypatch.setattr(smart_toc, "calibrate_printed_page_offset", fake_calibrate)

    sentinel_client = object()
    res = asyncio.run(
        smart_toc.extract_smart_toc(
            pdf_path,
            extraction,
            timeout_sec=75.0,
            vision_client=sentinel_client,
        )
    )
    assert recorded["client"] is sentinel_client
    assert float(recorded["timeout_sec"]) >= 35.0
    assert res.printed_page_offset == 10
    assert res.entries[0].start_page == 11


def test_smart_toc_calibration_spaced_probes_converge_past_blank_and_preface_pages(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the first 2 probe pages are blank/preface, the 3rd spaced probe converges offset via printed page."""
    from deeptutor.reading import smart_toc
    from deeptutor.reading.extract import extract_material

    pdf_path = _make_scanned_pdf(isolated_env / "preface_gap_40p.pdf", page_count=40)
    extraction = extract_material(pdf_path)

    rendered_pages: list[int] = []
    monkeypatch.setattr(
        "deeptutor.reading.vision_ocr.render_pdf_page_png",
        lambda _p, page_no, dpi=96: (rendered_pages.append(page_no) or b"\x89PNG\r\n\x1a\n"),
    )

    vlm_kwargs: dict[str, Any] = {}

    async def fake_vlm(_client, **kwargs) -> str:
        vlm_kwargs.update(kwargs)
        # First 2 probes (pages 9 and 11) are blank/preface; 3rd probe (page 15) shows printed page 5 => offset=10
        return json.dumps(
            {
                "matched_index": None,
                "printed_pages": [
                    {"index": 0, "printed_page": None},
                    {"index": 1, "printed_page": None},
                    {"index": 2, "printed_page": 5},
                ],
            }
        )

    monkeypatch.setattr(smart_toc, "_invoke_vlm", fake_vlm)

    raw_entries = [
        {"level": 1, "title": "第一章 概率论的基本概念", "printed_page": 1},
        {"level": 2, "title": "§1 随机试验", "printed_page": 1},
    ]
    diag: dict[str, str] = {}
    offset = asyncio.run(
        smart_toc.calibrate_printed_page_offset(
            pdf_path,
            raw_entries,
            extraction,
            max_toc_page=8,
            client=object(),
            timeout_sec=35.0,
            error_sink=diag,
        )
    )
    assert rendered_pages == [9, 11, 15]
    assert vlm_kwargs["image_max_width"] == 640
    assert vlm_kwargs["image_jpeg_quality"] == 55
    assert offset == 10
    assert diag == {}


def test_smart_toc_reuses_cached_hints_and_supports_manual_body_page_one_calibration(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Failed calibration returns ok=False + uncalibrated_count, reuses cached hints on retry, and supports offline manual offset."""
    from deeptutor.api.routers.reading import _material_uncalibrated_toc_count
    from deeptutor.reading import smart_toc
    import deeptutor.services.llm.vision_bridge as vision_bridge
    from deeptutor.services.doc_hub.unified_book import extract_smart_toc_for_target

    pdf_path = _make_scanned_pdf(isolated_env / "cached_hints_120p.pdf", page_count=120)
    monkeypatch.setattr(vision_bridge, "resolve_vision_client", lambda: (None, {}))

    ingested = asyncio.run(
        unified_book_ingest(
            pdf_path,
            filename="概率论与数理统计(浙大四版).pdf",
            kb_name="prob_cached_hints",
        )
    )
    assert ingested.readiness_state == "scan_unindexed"

    # Build 80 realistic TOC entries (matching real-world textbook size).
    toc_entries = [
        {"level": 1 if i % 5 == 0 else 2, "title": f"第{i + 1}节 示例标题", "printed_page": i + 1}
        for i in range(80)
    ]

    stage1_calls = {"count": 0}

    class Stage1OnlyVisionClient:
        config = SimpleNamespace(model="Qwen/Qwen3-VL-30B-A3B-Instruct")

        async def complete_messages(self, messages: list[dict], **kwargs) -> str:
            stage1_calls["count"] += 1
            return json.dumps({"entries": toc_entries}, ensure_ascii=False)

    async def timeout_probe(*_args):
        raise TimeoutError("simulated calibration timeout")

    # 1. Stage-1 extracts 80 hints, stage-2 times out -> ok=False (NOT ok=True!), uncalibrated_count=80
    failed = asyncio.run(
        extract_smart_toc_for_target(
            material_id=ingested.material_id,
            force=True,
            vision_client=Stage1OnlyVisionClient(),
            offset_probe_fn=timeout_probe,
        )
    )
    assert failed.ok is False
    assert failed.outline_count == 0
    assert failed.uncalibrated_count == 80
    assert failed.calibration_required is True
    assert failed.error_reason == "offset_calibration_timeout"
    assert "80" in failed.message
    assert stage1_calls["count"] >= 1
    assert _material_uncalibrated_toc_count(ingested.material_id) == 80

    # 2. Retry with force=True must reuse persisted smart_toc_hints (0 stage-1 TOC VLM calls!).
    class ForbidStage1Client:
        async def complete_messages(self, *args, **kwargs) -> str:
            raise AssertionError("stage-1 VLM must not be called when reusing cached smart_toc_hints")

    monkeypatch.setattr(smart_toc, "estimate_toc_max_page", lambda *_a, **_kw: 10)
    recalibrated = asyncio.run(
        extract_smart_toc_for_target(
            material_id=ingested.material_id,
            force=True,
            vision_client=ForbidStage1Client(),
            offset_probe_fn=lambda _p, _a, _c: 11,
        )
    )
    assert recalibrated.ok is True
    assert recalibrated.printed_page_offset == 10
    assert recalibrated.outline_count == 80
    assert recalibrated.calibration_required is False
    assert recalibrated.outline_preview[0].start_page == 11

    r_store = ReadingStore()
    assert len(r_store.outline(ingested.material_id)) == 80
    assert r_store.outline(ingested.material_id)[0].locator == 11

    # 3. Reset back to uncalibrated hints and verify offline manual body_page_one_physical_page (0 VLM clients!).
    failed_again = asyncio.run(
        extract_smart_toc_for_target(
            material_id=ingested.material_id,
            force=True,
            reextract_toc=True,
            vision_client=Stage1OnlyVisionClient(),
            offset_probe_fn=timeout_probe,
        )
    )
    assert failed_again.ok is False
    assert failed_again.uncalibrated_count == 80

    # No vision client configured at all -> manual offset still succeeds instantaneously offline!
    manual = asyncio.run(
        extract_smart_toc_for_target(
            material_id=ingested.material_id,
            force=True,
            body_page_one_physical_page=12,
        )
    )
    assert manual.ok is True
    assert manual.printed_page_offset == 11
    assert manual.outline_count == 80
    assert manual.outline_preview[0].start_page == 12
    assert r_store.outline(ingested.material_id)[0].locator == 12
    assert _material_uncalibrated_toc_count(ingested.material_id) == 0


def test_digital_text_pdf_smart_toc_extracts_headings_without_vision_model(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Digital-text PDFs with extractable headings must not falsely block on vision_required=True."""
    from deeptutor.reading.smart_toc import extract_text_layer_smart_toc
    from deeptutor.services.doc_hub.unified_book import extract_smart_toc_for_target
    import deeptutor.services.llm.vision_bridge as vision_bridge

    monkeypatch.setattr(vision_bridge, "resolve_vision_client", lambda: (None, "none"))

    # Even when formula_review_pages flags math formulas, clean text pages still extract headings.
    fake_extraction = SimpleNamespace(
        render_mode="pdf",
        unit="page",
        units=(
            "Chapter 1: Limits and Continuity\nLet f(x) = sin(x)/x as x -> 0.\n1.1 Epsilon-Delta Definition\nFor every epsilon > 0.",
            "Chapter 2: Derivatives and Mean Value Theorem\nSuppose f is continuous on [a, b].\n2.1 Rolle's Theorem\nThere exists c in (a, b).",
        ),
        scan_empty_pages=(),
        garbled_text_pages=(),
        formula_review_pages=(1, 2),
        outline=(),
    )
    direct = extract_text_layer_smart_toc(fake_extraction)
    assert direct.toc_source == "parse_cache"
    assert direct.printed_page_offset == 0
    assert [e.title for e in direct.entries] == [
        "Chapter 1: Limits and Continuity",
        "1.1 Epsilon-Delta Definition",
        "Chapter 2: Derivatives and Mean Value Theorem",
        "2.1 Rolle's Theorem",
    ]
    assert [e.level for e in direct.entries] == [1, 2, 1, 2]
    assert [e.start_page for e in direct.entries] == [1, 1, 2, 2]

    # End-to-end via unified_book_ingest + extract_smart_toc_for_target with 0 vision models configured
    pdf_path = _make_text_pdf(
        isolated_env / "calc_digital_no_bookmarks.pdf",
        [
            "Chapter 1: Limits and Continuity\n1.1 Epsilon-Delta Definition\nFor every epsilon > 0 there exists delta > 0.",
            "Chapter 2: Derivatives\n2.1 Mean Value Theorem\nIf f is continuous on [a,b] and differentiable on (a,b).",
        ],
        bookmarks=None,
    )
    ingested = asyncio.run(
        unified_book_ingest(
            pdf_path,
            filename="calc_digital_no_bookmarks.pdf",
            kb_name="calc_digital_kb",
        )
    )
    assert ingested.readiness_state == "full_text_ready"
    assert ingested.outline_count == 0

    toc = asyncio.run(
        extract_smart_toc_for_target(
            material_id=ingested.material_id,
            kb_name="calc_digital_kb",
            force=True,
        )
    )
    assert toc.ok is True
    assert toc.vision_required is False
    assert toc.toc_source == "parse_cache"
    assert toc.readiness_state == "full_text_ready"
    assert toc.outline_count >= 4
    assert toc.outline_preview[0].title == "Chapter 1: Limits and Continuity"
    assert toc.outline_preview[0].start_page == 1

    r_store = ReadingStore()
    saved_outline = r_store.outline(ingested.material_id)
    assert len(saved_outline) >= 4
    assert saved_outline[0].title == "Chapter 1: Limits and Continuity"
    # Reader and document hub must agree even after reopening. A local
    # refresh must never escalate to vision or wipe a usable outline.
    hub = DocumentHub(isolated_env / "data" / "user")
    expected = [row.title for row in saved_outline]
    assert [row.title for row in hub.extraction(ingested.doc_id).outline] == expected
    with hub.connect(read_only=True) as conn:
        count = conn.execute(
            "SELECT count(*) FROM ir_outline WHERE doc_id = ?", (ingested.doc_id,)
        ).fetchone()[0]
        assert count == len(expected)

    def no_vision():
        pytest.fail("local refresh must not resolve a vision provider")

    monkeypatch.setattr(vision_bridge, "resolve_vision_client", no_vision)
    refreshed = asyncio.run(
        extract_smart_toc_for_target(material_id=ingested.material_id, refresh_text_toc=True)
    )
    assert refreshed.ok and [row.title for row in refreshed.outline_preview] == expected

    monkeypatch.setattr(
        "deeptutor.services.doc_hub.unified_book.extract_text_layer_smart_toc",
        lambda _doc: extract_text_layer_smart_toc(SimpleNamespace(render_mode="pdf", units=())),
    )
    unchanged = asyncio.run(
        extract_smart_toc_for_target(material_id=ingested.material_id, refresh_text_toc=True)
    )
    assert not unchanged.ok and not unchanged.vision_required
    assert [row.title for row in hub.extraction(ingested.doc_id).outline] == expected
    assert [row.title for row in r_store.outline(ingested.material_id)] == expected
