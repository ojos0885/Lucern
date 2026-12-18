from __future__ import annotations

import json
from pathlib import Path

import pytest

from deeptutor.knowledge.manager import KnowledgeBaseManager


class _Signature:
    def __init__(self, sig_hash: str = "active-signature") -> None:
        self._hash = sig_hash

    def hash(self) -> str:
        return self._hash


def _patch_active_embedding(
    monkeypatch: pytest.MonkeyPatch, sig_hash: str = "active-signature"
) -> None:
    from deeptutor.knowledge import manager as manager_module
    from deeptutor.services.rag import embedding_signature

    monkeypatch.setattr(
        manager_module, "_get_embedding_fingerprint", lambda: ("embed-active", 4096)
    )
    monkeypatch.setattr(
        embedding_signature,
        "signature_from_embedding_config",
        lambda: _Signature(sig_hash),
    )


def test_in_progress_empty_version_dir_does_not_mark_new_kb_reindex(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_active_embedding(monkeypatch)

    manager = KnowledgeBaseManager(base_dir=str(tmp_path))
    manager.update_kb_status(
        name="new-kb",
        status="processing",
        progress={
            "stage": "processing_documents",
            "message": "Embedding chunks",
            "percent": 20,
        },
    )

    # The LlamaIndex writer allocates version-N before it has persisted docstore.json.
    (tmp_path / "new-kb" / "version-1").mkdir(parents=True)

    reloaded = KnowledgeBaseManager(base_dir=str(tmp_path))
    entry = reloaded.config["knowledge_bases"]["new-kb"]
    assert entry.get("needs_reindex", False) is False
    assert entry.get("embedding_mismatch", False) is False

    info = reloaded.get_info("new-kb")
    assert info["status"] == "processing"
    assert info["statistics"]["needs_reindex"] is False


def test_ready_version_without_active_signature_marks_reindex(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_active_embedding(monkeypatch, sig_hash="active-signature")

    kb_dir = tmp_path / "old-kb"
    version_dir = kb_dir / "version-1"
    version_dir.mkdir(parents=True)
    (version_dir / "docstore.json").write_text("{}", encoding="utf-8")
    (version_dir / "index_store.json").write_text("{}", encoding="utf-8")
    (version_dir / "meta.json").write_text(
        json.dumps({"signature": "old-signature", "version": "version-1"}),
        encoding="utf-8",
    )

    manager = KnowledgeBaseManager(base_dir=str(tmp_path))
    manager.config.setdefault("knowledge_bases", {})["old-kb"] = {
        "path": "old-kb",
        "rag_provider": "llamaindex",
    }
    manager._save_config()

    reloaded = KnowledgeBaseManager(base_dir=str(tmp_path))
    entry = reloaded.config["knowledge_bases"]["old-kb"]
    assert entry["needs_reindex"] is True
    assert entry["embedding_mismatch"] is True


def test_ready_non_embedding_provider_version_does_not_mark_reindex(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_active_embedding(monkeypatch, sig_hash="active-signature")

    kb_dir = tmp_path / "page-kb"
    version_dir = kb_dir / "version-1"
    version_dir.mkdir(parents=True)
    (version_dir / "pageindex_docs.json").write_text(
        json.dumps({"provider": "pageindex-oss", "docs": {"a.pdf": {"doc_id": "doc-1"}}}),
        encoding="utf-8",
    )
    doc_dir = version_dir / "pageindex" / "docs" / "doc-1"
    doc_dir.mkdir(parents=True)
    for name in ("doc.json", "tree.json", "pages.json"):
        (doc_dir / name).write_text("{}", encoding="utf-8")
    (version_dir / "meta.json").write_text(
        json.dumps(
            {
                "provider": "pageindex-oss",
                "signature": "pageindex-oss",
                "version": "version-1",
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "kb_config.json").write_text(
        json.dumps(
            {
                "knowledge_bases": {
                    "page-kb": {
                        "path": "page-kb",
                        "rag_provider": "pageindex-oss",
                        "needs_reindex": True,
                        "embedding_mismatch": True,
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    manager = KnowledgeBaseManager(base_dir=str(tmp_path))
    entry = manager.config["knowledge_bases"]["page-kb"]
    assert entry["rag_provider"] == "pageindex-oss"
    assert entry.get("needs_reindex", False) is False
    assert entry.get("embedding_mismatch", False) is False
    assert entry["index_versions"][0]["signature"] == "pageindex-oss"


def test_ready_status_records_last_indexed_only_when_index_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_active_embedding(monkeypatch)
    manager = KnowledgeBaseManager(base_dir=str(tmp_path))

    manager.update_kb_status(
        name="kb",
        status="ready",
        progress={
            "stage": "completed",
            "timestamp": "2026-05-04T10:00:00",
            "indexed_count": 2,
            "index_changed": True,
            "index_action": "upload",
        },
    )

    entry = KnowledgeBaseManager(base_dir=str(tmp_path)).config["knowledge_bases"]["kb"]
    assert entry["last_indexed_at"] == "2026-05-04T10:00:00"
    assert entry["last_indexed_count"] == 2
    assert entry["last_indexed_action"] == "upload"

    manager.update_kb_status(
        name="kb",
        status="ready",
        progress={
            "stage": "completed",
            "timestamp": "2026-05-04T11:00:00",
            "indexed_count": 0,
            "index_changed": False,
            "index_action": "upload",
        },
    )

    info = KnowledgeBaseManager(base_dir=str(tmp_path)).get_info("kb")
    assert info["metadata"]["last_indexed_at"] == "2026-05-04T10:00:00"
    assert info["metadata"]["last_indexed_count"] == 2


def test_document_ir_scanned_kb_does_not_mark_embedding_mismatch_or_reindex(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Scanned/no-text Document-IR KBs (layout='document_ir') must never be flagged as embedding_mismatch."""
    _patch_active_embedding(monkeypatch, sig_hash="active-signature")

    kb_dir = tmp_path / "prob-scan"
    kb_dir.mkdir(parents=True)
    (kb_dir / "doc-ir-index.json").write_text(
        json.dumps(
            {
                "schema": "lucern.doc-ir.v1",
                "ready": True,
                "readiness_state": "scan_unindexed",
                "doc_count": 1,
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "kb_config.json").write_text(
        json.dumps(
            {
                "knowledge_bases": {
                    "prob-scan": {
                        "path": "prob-scan",
                        "rag_provider": "native",
                        "status": "ready",
                        "readiness_state": "scan_unindexed",
                        "searchable_text_ratio": 0.0,
                        "scan_ocr_required": True,
                        "vector_status": {
                            "doc1": {
                                "mode": "no_text",
                                "expected_chunks": 0,
                                "confirmed_chunks": 0,
                                "last_error": None,
                            }
                        },
                        "needs_reindex": False,
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    reloaded = KnowledgeBaseManager(base_dir=str(tmp_path))
    entry = reloaded.config["knowledge_bases"]["prob-scan"]
    assert entry.get("embedding_mismatch", False) is False
    assert entry.get("needs_reindex", False) is False
    assert any(v.get("layout") == "document_ir" for v in entry.get("index_versions", []))


def test_document_ir_scanned_kb_self_heals_legacy_v140_dirty_flags(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Existing v1.4.0 scanned KBs previously dirtied with embedding_mismatch/needs_reindex self-heal on load."""
    from deeptutor.knowledge.manager import _reconcile_embedding_flags

    _patch_active_embedding(monkeypatch, sig_hash="active-signature")

    kb_dir = tmp_path / "prob-dirty"
    kb_dir.mkdir(parents=True)
    (kb_dir / "doc-ir-index.json").write_text(
        json.dumps(
            {
                "schema": "lucern.doc-ir.v1",
                "ready": True,
                "readiness_state": "scan_unindexed",
                "doc_count": 1,
            }
        ),
        encoding="utf-8",
    )
    dirty_kbs = {
        "prob-dirty": {
            "path": "prob-dirty",
            "rag_provider": "native",
            "status": "ready",
            "readiness_state": "scan_unindexed",
            "needs_reindex": True,
            "embedding_mismatch": True,
        }
    }
    assert _reconcile_embedding_flags(dirty_kbs, tmp_path) is True
    assert "embedding_mismatch" not in dirty_kbs["prob-dirty"]
    assert dirty_kbs["prob-dirty"]["needs_reindex"] is False

    # Also verify KnowledgeBaseManager persists the healed state back to kb_config.json.
    (tmp_path / "kb_config.json").write_text(
        json.dumps(
            {
                "knowledge_bases": {
                    "prob-dirty": {
                        "path": "prob-dirty",
                        "rag_provider": "native",
                        "status": "ready",
                        "readiness_state": "scan_unindexed",
                        "needs_reindex": True,
                        "embedding_mismatch": True,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    reloaded = KnowledgeBaseManager(base_dir=str(tmp_path))
    entry = reloaded.config["knowledge_bases"]["prob-dirty"]
    assert entry.get("embedding_mismatch", False) is False
    assert entry.get("needs_reindex", False) is False
    persisted = json.loads((tmp_path / "kb_config.json").read_text(encoding="utf-8"))
    persisted_entry = persisted["knowledge_bases"]["prob-dirty"]
    assert persisted_entry.get("embedding_mismatch", False) is False
    assert persisted_entry.get("needs_reindex", False) is False


def test_native_kb_with_mismatched_stored_embedding_model_still_flags_reindex(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression guard: real vector KBs with mismatched embedding model/dim still flag embedding_mismatch."""
    _patch_active_embedding(monkeypatch, sig_hash="active-signature")

    kb_dir = tmp_path / "text-kb"
    kb_dir.mkdir(parents=True)
    (kb_dir / "doc-ir-index.json").write_text(
        json.dumps({"schema": "lucern.doc-ir.v1", "ready": True, "doc_count": 1}),
        encoding="utf-8",
    )
    (tmp_path / "kb_config.json").write_text(
        json.dumps(
            {
                "knowledge_bases": {
                    "text-kb": {
                        "path": "text-kb",
                        "rag_provider": "native",
                        "status": "ready",
                        "embedding_model": "embed-legacy-old",
                        "embedding_dim": 1536,
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    reloaded = KnowledgeBaseManager(base_dir=str(tmp_path))
    entry = reloaded.config["knowledge_bases"]["text-kb"]
    assert entry["embedding_mismatch"] is True
    assert entry["needs_reindex"] is True


def test_document_ir_scanned_kb_self_heals_even_without_active_embedding_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When no embedding API key is configured, stale v1.4.0 flags on Document-IR KBs still heal,
    while real vector KBs keep their mismatch flag untouched."""
    from deeptutor.knowledge import manager as manager_module
    from deeptutor.services.rag import embedding_signature

    monkeypatch.setattr(manager_module, "_get_embedding_fingerprint", lambda: None)
    monkeypatch.setattr(embedding_signature, "signature_from_embedding_config", lambda: None)

    scan_dir = tmp_path / "prob-no-key"
    scan_dir.mkdir(parents=True)
    (scan_dir / "doc-ir-index.json").write_text(
        json.dumps(
            {
                "schema": "lucern.doc-ir.v1",
                "ready": True,
                "readiness_state": "scan_unindexed",
                "doc_count": 1,
            }
        ),
        encoding="utf-8",
    )

    vec_dir = tmp_path / "vec-no-key"
    version_dir = vec_dir / "version-1"
    version_dir.mkdir(parents=True)
    (version_dir / "docstore.json").write_text("{}", encoding="utf-8")
    (version_dir / "index_store.json").write_text("{}", encoding="utf-8")
    (version_dir / "meta.json").write_text(
        json.dumps({"signature": "old-sig", "version": "version-1"}),
        encoding="utf-8",
    )

    (tmp_path / "kb_config.json").write_text(
        json.dumps(
            {
                "knowledge_bases": {
                    "prob-no-key": {
                        "path": "prob-no-key",
                        "rag_provider": "native",
                        "status": "ready",
                        "readiness_state": "scan_unindexed",
                        "needs_reindex": True,
                        "embedding_mismatch": True,
                    },
                    "vec-no-key": {
                        "path": "vec-no-key",
                        "rag_provider": "llamaindex",
                        "status": "ready",
                        "needs_reindex": True,
                        "embedding_mismatch": True,
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    reloaded = KnowledgeBaseManager(base_dir=str(tmp_path))
    scan_entry = reloaded.config["knowledge_bases"]["prob-no-key"]
    assert scan_entry.get("embedding_mismatch", False) is False
    assert scan_entry.get("needs_reindex", False) is False

    vec_entry = reloaded.config["knowledge_bases"]["vec-no-key"]
    assert vec_entry.get("embedding_mismatch") is True
    assert vec_entry.get("needs_reindex") is True
