"""Round 73 Phase 0 regression tests (P0-1 through P0-6)."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sqlite3
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import memory as memory_router
from deeptutor.api.routers import practice as practice_router
from deeptutor.api.routers import voice as voice_router
from deeptutor.learning.models import (
    ErrorRecord,
    ErrorType,
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    RetryAttempt,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.config.provider_runtime import resolve_tts_runtime_config
from deeptutor.services.memory.paths import memory_path_service_override
from deeptutor.services.memory.temporal_cognition import (
    get_temporal_cognition_snapshot,
    load_temporal_edges,
    sync_temporal_cognition_from_learning,
    temporal_file,
)
from deeptutor.services.model_network import (
    is_domestic_direct_host,
    model_route,
)
from deeptutor.services.network_gateway import NetworkGateway, application_http_options
from deeptutor.services.path_service import PathService
from deeptutor.services.practice.closed_loop_engine import (
    RubricUnavailableError,
    _call_llm_json,
    build_learner_blindspot_radar,
)
from deeptutor.services.practice.ecosystem_sync import (
    import_bibliography_into_reading,
    import_from_obsidian_vault,
    sync_to_obsidian_vault,
)
from deeptutor.services.practice.pocket_server import (
    start_pocket_session,
    stop_pocket_session,
)
from deeptutor.services.rag.index_probe import inspect_provider_index
from deeptutor.services.rag.pipelines.native.storage import (
    create_lexical_only_index,
    retrieve_lexical_only_nodes,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def test_p0_1_lexical_only_rag_fallback_works_without_embedding(tmp_path: Path) -> None:
    from deeptutor.services.rag.chunk_types import Document

    kb_dir = tmp_path / "kb_lex"
    kb_dir.mkdir(parents=True)
    docs = [
        Document(
            text="拉格朗日中值定理要求函数在闭区间连续且开区间可导。",
            metadata={"source": "calculus.pdf", "page": 12},
        ),
        Document(
            text="特征值分解仅对满足对角化条件的方阵成立。",
            metadata={"source": "linalg.pdf", "page": 35},
        ),
    ]
    create_lexical_only_index(docs, kb_dir)
    status = inspect_provider_index("llamaindex", kb_dir)
    assert status.ready is True

    hits = retrieve_lexical_only_nodes(kb_dir, "拉格朗日中值定理 可导", top_k=2)
    assert hits and "拉格朗日中值定理" in hits[0].get_content()


def test_p0_2_ecosystem_security_blocks_symlink_and_plain_bibtex_local_pdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.reading.store import ReadingStore

    outside = tmp_path / "outside_secret"
    outside.mkdir()
    secret_file = outside / "secret.md"
    secret_file.write_text("# Secret\nDo not leak", encoding="utf-8")
    secret_pdf = outside / "secret.pdf"
    secret_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")

    vault = tmp_path / "vault"
    vault.mkdir()
    monkeypatch.setenv("DEEPTUTOR_LINKED_FOLDER_ROOTS", str(vault))

    class _StubCatalog:
        def __init__(self) -> None:
            self.registered: list[str] = []

        def register_manifest(self, manifest) -> None:
            self.registered.append(manifest.material_id)

        def rename_material(self, _mid: str, _title: str) -> None:
            pass

        def create_workspace(self, title: str, material_ids: list[str] | None = None, **_kw):
            from types import SimpleNamespace

            return SimpleNamespace(workspace_id="ws_1", title=title, material_ids=list(material_ids or []))

    # Plain BibTeX text with local `file={...}` must NEVER read local files by default.
    bib = f"@article{{k1, title={{Test}}, file={{PDF:{secret_pdf}:application/pdf}}}}"
    rstore = ReadingStore(tmp_path / "reading_store")
    rcat = _StubCatalog()
    res = import_bibliography_into_reading(
        reading_store=rstore,
        catalog=rcat,
        bib_text=bib,
        allow_local_pdf_ingest=False,
    )
    assert res.get("pdf_count", 0) == 0

    db_path = tmp_path / "sec.db"

    # Syncing to an unallowlisted directory outside allowed roots must raise PermissionError/ValueError.
    with pytest.raises((PermissionError, ValueError)):
        sync_to_obsidian_vault(db_path, vault_path=str(outside))

    # Symlink pointing outside vault must not be traversed or written through.
    link_md = vault / "escape.md"
    try:
        os.symlink(secret_file, link_md)
    except OSError:
        # On unprivileged Windows, os.symlink may fail; allowlist & BibTeX checks above still ran.
        return

    imp = asyncio.run(import_from_obsidian_vault(db_path, str(vault)))
    assert imp["imported_count"] == 0


@pytest.mark.asyncio
async def test_p0_3_handwritten_grading_no_nameerror_and_temporal_read_only_repair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Text-only primary model + unconfigured VLM raises clear RubricUnavailableError (not swallowed NameError).
    from deeptutor.services.llm import vision_bridge

    monkeypatch.setattr(vision_bridge, "primary_llm_supports_vision", lambda: False)

    async def fake_vlm(*_a, **_kw):
        return {
            "ok": False,
            "vision_required": True,
            "text": "",
            "engine": "none",
            "message": "请配置视觉模型",
        }

    monkeypatch.setattr(vision_bridge, "transcribe_image_with_vision_bridge", fake_vlm)
    with pytest.raises(RubricUnavailableError, match="视觉模型"):
        await _call_llm_json(
            "sys",
            "usr",
            image_data_url="data:image/png;base64,iVBORw0KGgo=",
            purpose="scratchpad_grading",
            language="zh",
            raise_on_vision_required=True,
        )

    # 2. Corrupted legacy v1 temporal_cognition.json auto-repairs to v2 once, then 10x GET does zero writes.
    ps = PathService(workspace_root=tmp_path / "ws")
    with memory_path_service_override(ps):
        tpath = temporal_file()
        tpath.parent.mkdir(parents=True, exist_ok=True)
        corrupted = {
            "version": 1,
            "edges": [
                {
                    "edge_id": "tc_1",
                    "concept_key": "kp:p1:k1",
                    "concept_label": "SVD",
                    "surface": "quiz",
                    "epistemic_state": "misconception",
                    "summary": "old bug",
                    "evidence_ref": "quiz:q1",
                    "valid_from": "2026-11-10T10:00:00Z",
                    "invalid_at": "2026-11-12T10:00:00Z",
                    "superseded_by": "tc_2",
                    "supersedes": None,
                },
                {
                    "edge_id": "tc_2",
                    "concept_key": "kp:p1:k1",
                    "concept_label": "SVD",
                    "surface": "quiz",
                    "epistemic_state": "mastered",
                    "summary": "mastered",
                    "evidence_ref": "quiz:p1:k1",
                    "valid_from": "2026-11-12T10:00:00Z",
                    "invalid_at": "2026-11-10T10:00:00Z",  # inverted!
                    "superseded_by": "tc_3",
                    "supersedes": "tc_1",
                },
                {
                    "edge_id": "tc_3",
                    "concept_key": "kp:p1:k1",
                    "concept_label": "SVD",
                    "surface": "quiz",
                    "epistemic_state": "misconception",
                    "summary": "old bug",
                    "evidence_ref": "quiz:q1",
                    "valid_from": "2026-11-10T10:00:00Z",
                    "invalid_at": "2026-11-12T10:00:00Z",
                    "superseded_by": "tc_4",
                    "supersedes": "tc_2",
                },
                {
                    "edge_id": "tc_4",
                    "concept_key": "kp:p1:k1",
                    "concept_label": "SVD",
                    "surface": "quiz",
                    "epistemic_state": "mastered",
                    "summary": "mastered",
                    "evidence_ref": "quiz:p1:k1",
                    "valid_from": "2026-11-12T10:00:00Z",
                    "invalid_at": None,
                    "superseded_by": None,
                    "supersedes": "tc_3",
                },
            ],
        }
        tpath.write_text(json.dumps(corrupted), encoding="utf-8")

        repaired = load_temporal_edges()
        assert len(repaired) == 2
        assert repaired[0].epistemic_state == "misconception"
        assert repaired[1].epistemic_state == "mastered"
        assert repaired[0].invalid_at >= repaired[0].valid_from
        assert (
            json.loads(tpath.read_text(encoding="utf-8"))["version"] == 1
        )  # original source retained after SQL migration

        mtime_before = tpath.stat().st_mtime_ns
        raw_before = tpath.read_text(encoding="utf-8")
        app = FastAPI()
        app.include_router(memory_router.router, prefix="/api/memory")
        client = TestClient(app)
        for _ in range(10):
            r = client.get("/api/memory/temporal")
            assert r.status_code == 200
            assert r.json()["stats"]["total_edges"] == 2
        assert tpath.stat().st_mtime_ns == mtime_before
        assert tpath.read_text(encoding="utf-8") == raw_before

        # 3. Also verify prompt injection uses limit=3 (no TypeError from max_items=3).
        ctx = build_learner_blindspot_radar(tmp_path / "empty.db", user_text="SVD", language="zh")
        assert "认知演变" in ctx and "已突破" in ctx and "SVD" in ctx

        # 4. Repeated sync_temporal_cognition_from_learning is idempotent (0 extra edges).
        lstore = LearningStore(tmp_path / "learning")
        lstore.save(
            LearningProgress(
                book_id="p1",
                modules=[
                    LearningModule(
                        id="m1",
                        name="M1",
                        order=1,
                        knowledge_points=[
                            KnowledgePoint(id="k1", name="SVD", type=KnowledgeType.CONCEPT, module_id="m1")
                        ],
                    )
                ],
                mastery_levels={"k1": 0.9},
                error_records=[
                    ErrorRecord(
                        id="e1",
                        question_id="q1",
                        knowledge_point_id="k1",
                        module_id="m1",
                        error_type=ErrorType.UNDERSTANDING_DEVIATION,
                        status="graduated",
                        created_at=1_795_000_000.0,
                        retry_history=[RetryAttempt(timestamp=1_795_005_600.0, is_correct=True, attempt_number=1)],
                    )
                ],
            )
        )
        e_a = sync_temporal_cognition_from_learning(lstore)
        e_b = sync_temporal_cognition_from_learning(lstore)
        assert len(e_a) == len(e_b) == 2


def test_p0_4_smart_domestic_direct_local_proxy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services import network_gateway

    gw = NetworkGateway(tmp_path / "gw")
    monkeypatch.setattr(network_gateway, "get_network_gateway", lambda: gw)

    # Enable global local_proxy with Smart Domestic Direct ON (default).
    st = gw.change(revision="0", mode="local_proxy", local_proxy_url="http://127.0.0.1:7897")
    assert st["mode"] == "local_proxy"
    assert st["local_proxy_url"] == "http://127.0.0.1:7897"
    assert st["smart_domestic_direct"] is True

    # Domestic hosts bypass proxy cleanly; overseas hosts use local_proxy.
    assert is_domestic_direct_host("api.deepseek.com") is True
    assert is_domestic_direct_host("www.bilibili.com") is True
    assert model_route("https://api.deepseek.com/v1") == {"mode": "direct"}
    assert model_route("https://api.openai.com/v1") == {"mode": "proxy", "proxy_url": "http://127.0.0.1:7897"}
    assert application_http_options("https://www.bilibili.com/video/BV1xx") == {"trust_env": False}
    assert application_http_options("https://www.youtube.com/watch?v=123") == {
        "trust_env": False,
        "proxy": "http://127.0.0.1:7897",
    }



@pytest.mark.asyncio
async def test_p0_6_edge_tts_fallback_capabilities_and_pocket_katex_ttl(tmp_path: Path) -> None:
    # 1. Legacy Edge TTS is retired (D-L1-3); fallback resolves to local offline TTS or raises cleanly.
    empty_cat = {"version": 1, "services": {"tts": {"profiles": []}}}
    try:
        cfg = resolve_tts_runtime_config(catalog=empty_cat, allow_offline_fallback=True, text_hint="微积分中值定理")
    except ValueError:
        pass
    else:
        assert cfg.adapter in {"local_onnx", "os_native"}

    app = FastAPI()
    app.include_router(voice_router.router, prefix="/api/voice")
    vc = TestClient(app)
    caps = vc.get("/api/voice/capabilities").json()
    assert {"tts_configured", "tts_free_fallback", "stt_configured"}.issubset(set(caps.keys()))

    store = SQLiteSessionStore(tmp_path / "pocket_ttl.db")
    started = await start_pocket_session(
        store.db_path,
        workspace_id="ws_k",
        timezone="Asia/Shanghai",
        partner_id="suhe",
        bind_host="127.0.0.1",
    )
    try:
        from deeptutor.services.practice import pocket_server

        assert pocket_server._ACTIVE_POCKET is not None
        pocket_server._ACTIVE_POCKET.last_activity_at = 1000.0
        reader, writer = await asyncio.open_connection("127.0.0.1", int(started["port"]))
        writer.write(b"GET /pocket HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        await writer.drain()
        raw = await reader.read()
        writer.close()
        await writer.wait_closed()
        assert b"401 Unauthorized" in raw
        # Unauthenticated request MUST NOT renew last_activity_at!
        assert pocket_server._ACTIVE_POCKET.last_activity_at == 1000.0
    finally:
        await stop_pocket_session(store.db_path)
