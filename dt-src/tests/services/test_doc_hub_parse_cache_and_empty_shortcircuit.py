"""Tests for P0 global/workspace parse_cache reuse, scanned PDF placeholder suppression, and <10ms empty-shell short-circuit."""

from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path
import random
import time

import pytest

from deeptutor.reading.extract import Extraction, extract_material
from deeptutor.reading.models import OutlineEntry
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.doc_hub.ingest import ingest_kb_sources
from deeptutor.services.parsing import cache as parse_cache
from deeptutor.services.rag.doc_fts import DocumentFtsIndex
from deeptutor.services.rag.document_primitives import RetrievalScope, TurnRetrievalBudget
from deeptutor.services.rag.document_router import DocumentRetrievalRouter
from deeptutor.services.rag.document_tools import _strip_placeholders
from tests._pdf_fixtures import PdfFixture


def _noisy_png_bytes(size: tuple[int, int] = (150, 120), seed: int = 42) -> bytes:
    from PIL import Image as PILImage

    rng = random.Random(seed)
    raw = bytes(rng.randrange(256) for _ in range(size[0] * size[1] * 3))
    image = PILImage.frombytes("RGB", size, raw)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _make_scanned_pdf(path: Path, page_count: int = 3) -> Path:
    doc = PdfFixture()
    for page_idx in range(1, page_count + 1):
        page = doc.add_page(width=400, height=500)
        page.image((30, 30, 360, 420), stream=_noisy_png_bytes(seed=page_idx))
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


def test_lookup_best_ready_prefers_mineru_and_validates_digest(tmp_path: Path) -> None:
    pdf_path = _make_scanned_pdf(tmp_path / "prob.pdf", page_count=2)
    digest = parse_cache.source_digest_from_path(pdf_path)

    global_root = tmp_path / "global_data" / "parse_cache"
    ws_root = tmp_path / "workspace_a" / "parse_cache"

    # Lower-priority rapidocr in workspace
    _write_ready_parse_cache(
        ws_root,
        digest,
        "sig_rapid",
        engine="rapidocr",
        stem="prob",
        blocks=[{"type": "text", "page_idx": 0, "text": "rapidocr text"}],
        markdown="# rapidocr",
    )
    # Higher-priority docling in global
    _write_ready_parse_cache(
        global_root,
        digest,
        "sig_docling",
        engine="docling",
        stem="prob",
        blocks=[{"type": "text", "page_idx": 0, "text": "docling text"}],
        markdown="# docling",
    )
    # Highest-priority mineru in global
    mineru_dir = _write_ready_parse_cache(
        global_root,
        digest,
        "sig_mineru",
        engine="mineru",
        stem="prob",
        blocks=[{"type": "text", "page_idx": 0, "text": "mineru text"}],
        markdown="# mineru",
    )
    # Corrupt / mismatched source_digest entry should be ignored even if marked mineru
    bad_dir = _write_ready_parse_cache(
        ws_root,
        digest,
        "sig_bad",
        engine="mineru",
        stem="prob",
        blocks=[{"type": "text", "page_idx": 0, "text": "wrong book"}],
        markdown="# wrong",
    )
    manifest_path = bad_dir / parse_cache.MANIFEST_FILENAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["source_digest"] = "0" * 64
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    hit = parse_cache.lookup_best_ready(digest, cache_roots=(ws_root, global_root))
    assert hit == mineru_dir


def test_cross_workspace_global_mineru_parse_cache_reused_when_text_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    global_cache = tmp_path / "account_data" / "parse_cache"
    ws_root = tmp_path / "workspaces" / "ws_math" / ".deeptutor" / "data"
    kb_dir = ws_root / "knowledge_bases" / "prob_kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)

    pdf_path = _make_scanned_pdf(raw_dir / "prob_book.pdf", page_count=3)
    digest = parse_cache.source_digest_from_path(pdf_path)

    blocks = [
        {"type": "text", "text_level": 1, "page_idx": 0, "text": "第1章 随机事件与概率"},
        {"type": "text", "page_idx": 0, "text": "样本空间与基本事件的定义。"},
        {"type": "text", "text_level": 1, "page_idx": 1, "text": "第2章 随机变量及其分布"},
        {"type": "text", "page_idx": 1, "text": "条件概率公式 P(A|B) = P(AB)/P(B)。"},
        {"type": "text", "text_level": 1, "page_idx": 2, "text": "第3章 多维随机变量"},
        {"type": "text", "page_idx": 2, "text": "联合分布函数与边缘分布。"},
    ]
    _write_ready_parse_cache(
        global_cache,
        digest,
        "sig_mineru_global",
        engine="mineru",
        stem="prob_book",
        blocks=blocks,
        markdown="# 第1章 随机事件与概率\n\n样本空间与基本事件的定义。\n",
    )

    from deeptutor.services import path_service
    from deeptutor.services.path_service import PathService

    ws_paths = PathService(workspace_root=ws_root)
    monkeypatch.setattr(path_service, "get_path_service", lambda: ws_paths)
    monkeypatch.setattr(
        path_service,
        "get_parse_cache_roots",
        lambda: (ws_paths.get_parse_cache_root(), global_cache),
    )

    class FakeParser:
        def active_engine(self) -> str:
            return "text_only"

        def supports(self, source_path, *, engine=None) -> bool:
            return False

    monkeypatch.setattr("deeptutor.services.parsing.get_parse_service", lambda: FakeParser())

    async def fake_vectors(hub, *, kb_id, doc_id, chunks):
        return {"embedded": 0, "reused": 0, "mode": "disabled"}

    monkeypatch.setattr("deeptutor.services.rag.vector_retrieval.index_native_vectors", fake_vectors)

    t0 = time.perf_counter()
    ok = asyncio.run(ingest_kb_sources(kb_dir, [pdf_path], replace=True))
    elapsed = time.perf_counter() - t0
    assert ok is True
    assert elapsed < 2.0

    hub = DocumentHub.for_kb(kb_dir)
    doc_id = digest[:16]
    with hub.connect(read_only=True) as conn:
        meta_json = json.loads(
            conn.execute("SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (doc_id,)).fetchone()[0]
        )
        assert meta_json["searchable_text_ratio"] == 1.0
        assert meta_json["parse_cache_reused"] is True
        assert meta_json["parse_cache_engine"] == "mineru"

        unit_texts = [
            r[0]
            for r in conn.execute(
                "SELECT canonical_text FROM ir_units WHERE doc_id=? ORDER BY locator", (doc_id,)
            ).fetchall()
        ]
        assert "条件概率公式" in unit_texts[1]

        outline_titles = [
            r[0]
            for r in conn.execute(
                "SELECT title FROM ir_outline WHERE doc_id=? ORDER BY start_page", (doc_id,)
            ).fetchall()
        ]
        assert any("第2章" in title for title in outline_titles)

    # Catalog.extraction() must cleanly filter extra metadata keys like searchable_text_ratio.
    extracted = hub.extraction(doc_id)
    assert extracted.extractor == "mineru"
    assert len(extracted.units) == 3


def test_pure_scanned_pdf_suppresses_placeholder_chunks_and_preserves_ir_assets(
    tmp_path: Path,
) -> None:
    pdf_path = _make_scanned_pdf(tmp_path / "scan_only.pdf", page_count=3)
    extraction = extract_material(pdf_path)

    assert extraction.extractor == "pdfbackend+scan_pending"
    assert len(extraction.units) == 3
    assert all(unit == "" for unit in extraction.units)
    assert all("[图片" not in unit for unit in extraction.units)
    assert len(extraction.media) == 3
    assert [m.locator for m in extraction.media] == [1, 2, 3]

    hub = DocumentHub(tmp_path / "hub")
    doc_id = hub.register(pdf_path, extraction=extraction)
    chunks = list(hub.iter_chunks(doc_id))
    assert chunks == []

    with hub.connect(read_only=True) as conn:
        assets = conn.execute("SELECT locator, name FROM ir_assets WHERE doc_id=? ORDER BY locator", (doc_id,)).fetchall()
        assert len(assets) == 3
        meta = json.loads(
            conn.execute("SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (doc_id,)).fetchone()[0]
        )
        assert meta["searchable_text_ratio"] == 0.0

    # Placeholder stripping helper in document_tools.py
    assert _strip_placeholders("[图片 1: image-01.png]\n  [图片 2: image-02.png] ") == ""
    assert _strip_placeholders("实际正文内容 [图片 1: image-01.png]") == "实际正文内容"


def test_empty_shell_retrieval_short_circuits_under_10ms_with_zero_vector_or_llm_calls(
    tmp_path: Path,
) -> None:
    hub = DocumentHub(tmp_path / "hub")
    fts = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3")

    # Case A: Scanned book with genuine smart_toc outline -> smart_toc_ready
    raw_toc = tmp_path / "scan_with_toc.pdf"
    raw_toc.write_bytes(b"%PDF-1.4\n%scan-with-toc")
    extraction_toc = Extraction(
        units=tuple("" for _ in range(40)),
        unit="page",
        extractor="pdfbackend+scan_pending",
        render_mode="pdf",
        outline=(
            OutlineEntry(locator=1, title="第1章 概率论的基本概念", level=1),
            OutlineEntry(locator=12, title="第2章 随机变量及其分布", level=1),
            OutlineEntry(locator=24, title="第5节 条件概率与独立性", level=2),
        ),
    )
    doc_toc = hub.register(raw_toc, extraction=extraction_toc)
    hub.attach(doc_toc, "kb", "prob_toc")

    # Case B: Scanned book with NO outline (models.py synthesized 1-10 / 11-20 buckets) -> scan_unindexed
    raw_no_toc = tmp_path / "scan_no_toc.pdf"
    raw_no_toc.write_bytes(b"%PDF-1.4\n%scan-no-toc")
    extraction_no_toc = Extraction(
        units=tuple("" for _ in range(25)),
        unit="page",
        extractor="pdfbackend+scan_pending",
        render_mode="pdf",
        outline=(),
    )
    doc_no_toc = hub.register(raw_no_toc, extraction=extraction_no_toc)
    hub.attach(doc_no_toc, "kb", "prob_raw")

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

    scope_toc = RetrievalScope(
        frozenset({"prob_toc"}),
        allowed_doc_ids=None,
        embedding_ready=True,
        mode_hint="auto",
    )
    t0 = time.perf_counter()
    bundle_toc = asyncio.run(router.retrieve(scope_toc, "条件概率", TurnRetrievalBudget()))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert vector_calls == 0
    assert plan_calls == 0
    assert elapsed_ms < 10.0
    assert bundle_toc.sources == []
    assert bundle_toc.fallback_reason == "empty_shell_short_circuit"
    assert bundle_toc.empty_shell_short_circuit is not None
    sc = bundle_toc.empty_shell_short_circuit
    assert sc["short_circuited"] is True
    assert sc["latency_ms"] < 10.0
    assert sc["readiness_state"] == "smart_toc_ready"
    assert len(sc["matched_outline_nodes"]) >= 1
    assert sc["matched_outline_nodes"][0]["start_page"] == 24
    assert sc["recommended_tool_call"] == {
        "tool": "kb_files",
        "action": "read_pages",
        "start_page": 24,
        "end_page": 40,
        "include_page_images": True,
    }

    # Verify RetrievalBundle.as_result(query) caller contract compatibility
    result_dict = bundle_toc.as_result("条件概率")
    assert result_dict["short_circuited"] is True
    assert result_dict["readiness_state"] == "smart_toc_ready"
    assert result_dict["sources"] == []
    assert result_dict["abstained"] is True

    # Case B: Synthesized "1-10" buckets must NOT trigger smart_toc_ready
    scope_no_toc = RetrievalScope(
        frozenset({"prob_raw"}),
        allowed_doc_ids=None,
        embedding_ready=True,
        mode_hint="auto",
    )
    bundle_no_toc = asyncio.run(router.retrieve(scope_no_toc, "条件概率", TurnRetrievalBudget()))
    assert vector_calls == 0
    assert plan_calls == 0
    assert bundle_no_toc.empty_shell_short_circuit is not None
    assert bundle_no_toc.empty_shell_short_circuit["readiness_state"] == "scan_unindexed"
    assert bundle_no_toc.empty_shell_short_circuit["matched_outline_nodes"] == []
    assert bundle_no_toc.empty_shell_short_circuit["recommended_tool_call"] is None


def test_detach_kb_purges_unreferenced_blobs_assets_and_preserves_shared_refs(
    tmp_path: Path,
) -> None:
    pdf_path = _make_scanned_pdf(tmp_path / "gc_book.pdf", page_count=2)
    extraction = extract_material(pdf_path)
    hub = DocumentHub(tmp_path / "hub")
    doc_id = hub.register(pdf_path, extraction=extraction)
    hub.mount_kb(doc_id, "kb_one")
    hub.mount_kb(doc_id, "kb_two")

    with hub.connect(read_only=True) as conn:
        blob_sha = conn.execute("SELECT sha256 FROM documents WHERE doc_id=?", (doc_id,)).fetchone()[0]
        asset_shas = [
            r[0]
            for r in conn.execute("SELECT blob_sha256 FROM ir_assets WHERE doc_id=?", (doc_id,)).fetchall()
        ]
    assert len(asset_shas) == 2
    assert (hub.root / "blobs" / blob_sha).is_file()
    assert (hub.root / "docs" / doc_id).is_dir()

    # Detaching only kb_one must keep document intact because kb_two still references it.
    hub.detach_kb(doc_id, "kb_one")
    assert (hub.root / "blobs" / blob_sha).is_file()
    assert (hub.root / "docs" / doc_id).is_dir()
    with hub.connect(read_only=True) as conn:
        assert conn.execute("SELECT count(*) FROM documents WHERE doc_id=?", (doc_id,)).fetchone()[0] == 1

    # Detaching the last reference (kb_two) must purge DB rows, blob, docs dir, and assets.
    hub.detach_kb(doc_id, "kb_two")
    assert not (hub.root / "blobs" / blob_sha).exists()
    assert not (hub.root / "docs" / doc_id).exists()
    for asset_sha in asset_shas:
        assert not (hub.root / "assets" / asset_sha).exists()
    with hub.connect(read_only=True) as conn:
        assert conn.execute("SELECT count(*) FROM documents WHERE doc_id=?", (doc_id,)).fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM ir_assets WHERE doc_id=?", (doc_id,)).fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM ir_units WHERE doc_id=?", (doc_id,)).fetchone()[0] == 0


def test_missing_parse_cache_is_rechecked_and_never_added_from_another_account(
    tmp_path, monkeypatch
):
    from deeptutor.multi_user import paths as multi_paths
    from deeptutor.services import auth, path_service
    from deeptutor.services.parsing import cache

    workspace = path_service.PathService(tmp_path / "active")
    account = path_service.PathService(tmp_path / "account")
    admin = path_service.PathService(tmp_path / "administrator")
    monkeypatch.setattr(path_service, "get_path_service", lambda: workspace)
    monkeypatch.setattr(multi_paths, "get_account_path_service", lambda: account)
    monkeypatch.setattr(multi_paths, "get_admin_path_service", lambda: admin)
    monkeypatch.setattr(multi_paths, "ADMIN_WORKSPACE_ROOT", admin.workspace_root)
    monkeypatch.setattr(auth, "AUTH_ENABLED", True)
    doc = "bcee000001234567"
    roots = path_service.get_parse_cache_roots()
    assert roots == (workspace.get_parse_cache_root(), account.get_parse_cache_root())
    (admin.get_parse_cache_root() / doc[:2] / doc).mkdir(parents=True)
    assert not cache.may_have_entry(doc)
    (account.get_parse_cache_root() / doc[:2] / doc).mkdir(parents=True)
    assert cache.may_have_entry(doc)
    assert path_service.get_parse_cache_roots() == roots
    monkeypatch.setattr(auth, "AUTH_ENABLED", False)
    assert path_service.get_parse_cache_roots() == (*roots, admin.get_parse_cache_root())


def test_dangling_parse_cache_link_still_uses_physical_root(tmp_path):
    from deeptutor.services.path_service import _parse_cache_path

    target = tmp_path / "not-created"
    link = tmp_path / "parse_cache"
    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory symlink creation unavailable")
    assert _parse_cache_path(link) == target.resolve()
    target.mkdir()
    assert _parse_cache_path(link) == target.resolve()


def test_local_parse_cache_does_not_bootstrap_auth_for_an_already_allowed_root(
    tmp_path, monkeypatch
):
    import builtins

    from deeptutor.multi_user import paths as multi_paths
    from deeptutor.services import path_service

    local = path_service.PathService(tmp_path)
    monkeypatch.setattr(path_service, "get_path_service", lambda: local)
    monkeypatch.setattr(multi_paths, "get_account_path_service", lambda: local)
    monkeypatch.setattr(multi_paths, "ADMIN_WORKSPACE_ROOT", local.workspace_root)
    original_import = builtins.__import__
    imports = []

    def track_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "deeptutor.services.auth" or (
            name == "deeptutor.services" and "auth" in (fromlist or ())
        ):
            imports.append(name)
        return original_import(name, globals, locals, fromlist, level)

    with monkeypatch.context() as patch:
        patch.setattr(builtins, "__import__", track_import)
        roots = path_service.get_parse_cache_roots()
    assert roots == (local.get_parse_cache_root(),)
    assert not imports
