"""Permanent CI gate enforcing zero heavy ML dependencies across deeptutor/."""

from __future__ import annotations

import ast
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import tomllib

import pytest

DT_SRC_ROOT = Path(__file__).resolve().parents[3]
PACKAGE_ROOT = DT_SRC_ROOT / "deeptutor"

FORBIDDEN_TOP_LEVEL_MODULES = frozenset(
    {
        "llama_index",
        "faiss",
        "sentence_transformers",
        "bm25s",
        "lightrag",
        "graphrag",
    }
)

RETIRED_PACKAGES = frozenset(
    {
        "llama-index-core",
        "faiss-cpu",
        "sentence-transformers",
        "graphrag",
        "lightrag-hku",
        "bm25s",
    }
)

DELETED_OPTIONAL_EXTRAS = frozenset(
    {
        "graphrag",
        "rag-lightrag",
        "rag-legacy-faiss",
        "rag-eval",
        "rag-rerank",
    }
)


def _imported_roots(tree: ast.AST) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root in FORBIDDEN_TOP_LEVEL_MODULES:
                    hits.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            root = mod.split(".", 1)[0]
            if root in FORBIDDEN_TOP_LEVEL_MODULES:
                hits.append((node.lineno, mod))
    return hits


def test_zero_heavy_ml_imports_in_production_ast() -> None:
    """No production module in dt-src/deeptutor/ may import heavy ML packages."""
    violations: list[str] = []
    for path in sorted(PACKAGE_ROOT.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        src = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(src, filename=str(path))
        for lineno, name in _imported_roots(tree):
            rel = path.relative_to(DT_SRC_ROOT).as_posix()
            violations.append(f"{rel}:{lineno}: {name}")
    assert not violations, "Forbidden heavy ML imports found:\n" + "\n".join(violations)


def test_runtime_imports_never_load_torch_or_heavy_ml(tmp_path: Path) -> None:
    """Isolated subprocesses verify NativeRagPipeline, lecture_workbench, and FSRS default never load torch."""
    db_path = tmp_path / "fsrs.sqlite3"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE practice_review_events (
                entry_id INTEGER NOT NULL,
                rating TEXT NOT NULL,
                reviewed_at REAL NOT NULL,
                outcome_json TEXT,
                hint_level_used INTEGER DEFAULT 0,
                answer_revealed INTEGER DEFAULT 0,
                undone_at REAL
            )
            """
        )
        conn.commit()

    script = f"""
import sys
from pathlib import Path
from deeptutor.services.rag.pipelines.native.pipeline import NativeRagPipeline
from deeptutor.video_learning import lecture_workbench
from deeptutor.services.practice.fsrs_optimizer_local import fit_personalized_fsrs_weights

_ = NativeRagPipeline
_ = lecture_workbench._resolve_whisper_tier()
fit_personalized_fsrs_weights(Path({str(db_path)!r}))

forbidden = {{"torch", "llama_index", "sentence_transformers", "faiss", "bm25s", "lightrag", "graphrag"}}
loaded = sorted({{m.split(".")[0] for m in sys.modules}} & forbidden)
assert not loaded, f"Loaded forbidden modules: {{loaded}}"
"""
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(DT_SRC_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Subprocess failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"


def test_packaging_and_manifest_declare_zero_heavy_ml() -> None:
    pyproject = tomllib.loads((DT_SRC_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    core_deps = pyproject["project"]["dependencies"]
    opt_deps = pyproject["tool"]["deeptutor"]["optional-dependencies"]

    assert DELETED_OPTIONAL_EXTRAS.isdisjoint(opt_deps), (
        f"Deleted extras still present: {sorted(DELETED_OPTIONAL_EXTRAS & set(opt_deps))}"
    )

    all_pyproject_specs = list(core_deps)
    for specs in opt_deps.values():
        all_pyproject_specs.extend(specs)

    for spec in all_pyproject_specs:
        pkg = spec.split("[", 1)[0].split(">", 1)[0].split("<", 1)[0].split("=", 1)[0].strip().lower()
        assert pkg not in RETIRED_PACKAGES, f"Retired package {pkg!r} found in pyproject.toml: {spec}"

    knowledge_manifest = json.loads(
        (PACKAGE_ROOT / "modules" / "manifests" / "knowledge.json").read_text(encoding="utf-8")
    )
    for req in knowledge_manifest.get("requirements", []):
        pkg = req.split("[", 1)[0].split(">", 1)[0].split("<", 1)[0].split("=", 1)[0].strip().lower()
        assert pkg not in RETIRED_PACKAGES, f"Retired package {pkg!r} found in knowledge.json: {req}"


def test_chunk_types_llamaindex_014_json_roundtrip_and_hash_parity() -> None:
    from deeptutor.services.rag.chunk_types import (
        Document,
        ImageNode,
        MetadataMode,
        NodeRelationship,
        RelatedNodeInfo,
        TextNode,
        doc_to_json,
        json_to_doc,
    )

    # Empty-text Document hash parity with LlamaIndex 0.14.25
    empty_doc = Document(text="", metadata={})
    assert empty_doc.hash == sha256(b"").hexdigest()

    meta_only_doc = Document(text="", metadata={"source": "book.pdf"})
    assert meta_only_doc.hash == sha256("source: book.pdf".encode("utf-8")).hexdigest()

    doc = Document(
        id_="doc-1",
        text="Kirchhoff loop theorem",
        metadata={"document_key": "circuits.pdf", "page_index": 0},
        excluded_embed_metadata_keys=["page_index"],
    )
    expected_meta_str = doc.get_metadata_str(mode=MetadataMode.ALL)
    expected_text_hash = sha256(b"Kirchhoff loop theorem").hexdigest()
    assert doc.hash == sha256(f"{expected_meta_str}-{expected_text_hash}".encode("utf-8")).hexdigest()

    # LlamaIndex 0.14.25 wire payload using text_resource
    legacy_payload = {
        "__type__": "4",
        "__data__": {
            "id_": "doc-legacy",
            "metadata": {"document_key": "legacy.pdf"},
            "excluded_embed_metadata_keys": ["document_key"],
            "excluded_llm_metadata_keys": [],
            "relationships": {},
            "text_resource": {
                "embeddings": None,
                "text": "Recovered from text_resource",
                "path": None,
                "url": None,
                "mimetype": None,
            },
            "class_name": "Document",
        },
    }
    restored_doc = json_to_doc(legacy_payload)
    assert isinstance(restored_doc, Document)
    assert restored_doc.node_id == "doc-legacy"
    assert restored_doc.text == "Recovered from text_resource"
    assert restored_doc.excluded_embed_metadata_keys == ["document_key"]

    # Explicit "text" field takes precedence over text_resource (fts_compat contract)
    override_payload = {
        "__type__": "4",
        "__data__": {
            "id_": "doc-override",
            "text": "Injected FTS text",
            "text_resource": {"text": "Stale text"},
            "metadata": {},
            "class_name": "Document",
        },
    }
    assert json_to_doc(override_payload).text == "Injected FTS text"

    # TextNode source_node relationship round-trip
    child = TextNode(
        id_="chunk-1",
        text="Algebraic sum of currents is zero.",
        metadata={"document_key": "circuits.pdf", "page_index": 0},
        relationships={
            NodeRelationship.SOURCE: RelatedNodeInfo(
                node_id="doc-1", node_type="4", metadata={"document_key": "circuits.pdf"}
            )
        },
    )
    round_child = json_to_doc(doc_to_json(child))
    assert isinstance(round_child, TextNode)
    assert round_child.source_node is not None
    assert round_child.source_node.node_id == "doc-1"
    assert round_child.ref_doc_id == "doc-1"

    # ImageNode round-trip
    img = ImageNode(
        id_="img-1",
        text="Figure 1",
        image_path="/tmp/fig1.png",
        image_url="https://example.test/fig1.png",
        image_mimetype="image/png",
        metadata={"page_index": 1},
    )
    round_img = json_to_doc(doc_to_json(img))
    assert isinstance(round_img, ImageNode)
    assert round_img.image_path == "/tmp/fig1.png"
    assert round_img.image_url == "https://example.test/fig1.png"
    assert round_img.image_mimetype == "image/png"


def test_native_pipeline_e2e_routing_warmup_and_backup_header_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api import warmup
    from deeptutor.services.backup import engine as backup_engine
    from deeptutor.services.path_service import PathService, get_path_service
    from deeptutor.services.rag.chunk_types import MockEmbedding, Settings
    from deeptutor.services.rag.factory import (
        _PIPELINE_CACHE,
        DEFAULT_PROVIDER,
        get_pipeline,
        list_pipelines,
        normalize_provider_name,
    )
    from deeptutor.services.rag.pipelines.native import config as native_config, slab_index
    from deeptutor.services.rag.pipelines.native.pipeline import NativeRagPipeline

    # 1. Factory + warmup routing for both "llamaindex" and "native"
    assert normalize_provider_name("llamaindex") == DEFAULT_PROVIDER
    assert normalize_provider_name("native") == DEFAULT_PROVIDER
    assert {p["id"] for p in list_pipelines()} == {DEFAULT_PROVIDER, "pageindex-oss"}
    routed_dir = str(tmp_path / "routed")
    assert get_pipeline("llamaindex", kb_base_dir=routed_dir) is get_pipeline("native", kb_base_dir=routed_dir)
    _PIPELINE_CACHE.pop((routed_dir, DEFAULT_PROVIDER), None)

    kb_root = tmp_path / "kbs"
    kb_root.mkdir()
    for name in ("kb_legacy", "kb_native", "kb_pageindex"):
        (kb_root / name).mkdir()
    (kb_root / "kb_config.json").write_text(
        json.dumps(
            {
                "defaults": {"default_kb": "kb_legacy"},
                "knowledge_bases": {
                    "kb_legacy": {"rag_provider": "llamaindex", "status": "ready"},
                    "kb_native": {"rag_provider": "native", "status": "ready"},
                    "kb_pageindex": {"rag_provider": "pageindex-oss", "status": "ready"},
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    PathService.reset_instance()
    native_config.clear_retrieval_config_cache()
    slab_index.clear_slab_cache()
    monkeypatch.setattr(get_path_service(), "get_knowledge_bases_root", lambda: kb_root)
    candidates = [name for name, _ in warmup._kb_candidates()]
    assert candidates == ["kb_legacy", "kb_native"]

    # 2. NativeRagPipeline end-to-end build + FTS5/vector hybrid retrieval
    source_dir = tmp_path / "source"
    source_dir.mkdir(parents=True)
    doc_path = source_dir / "physics.txt"
    doc_path.write_text(
        "Noether theorem links continuous symmetries to conservation laws.\n\n"
        "Kirchhoff voltage rule governs closed electrical circuits.",
        encoding="utf-8",
    )

    prev_embed = Settings._embed_model
    Settings.embed_model = MockEmbedding(embed_dim=4)
    try:
        pipe = get_pipeline("native", kb_base_dir=str(kb_root), signature_provider=lambda: None)
        assert isinstance(pipe, NativeRagPipeline)
        monkeypatch.setattr(pipe, "_configure_settings", lambda: None)

        async def _noop() -> None:
            return None

        monkeypatch.setattr(pipe, "_verify_embedding_connectivity", _noop)
        ok = asyncio.run(pipe.initialize("kb_native", [str(doc_path)]))
        assert ok is True
        res = asyncio.run(pipe.search("Noether theorem", "kb_native", top_k=2))
        assert res["sources"]
        assert "Noether theorem" in res["sources"][0]["evidence_text"]
    finally:
        Settings._embed_model = prev_embed
        native_config.clear_retrieval_config_cache()
        slab_index.clear_slab_cache()
        PathService.reset_instance()

    # 3. Backup _is_binary_vector_store validates FAISS headers without faiss installed
    for magic in (b"IxFI", b"IHNf"):
        rel = "knowledge_bases/kb_native/version-1/default__vector_store.json"
        vec_file = tmp_path / rel
        vec_file.parent.mkdir(parents=True, exist_ok=True)
        vec_file.write_bytes(struct.pack("<4siq", magic, 4, 2) + b"\x00" * 61)
        assert backup_engine._is_binary_vector_store(vec_file, rel) is True

    for bad_payload in (
        b"IxFIshort",
        struct.pack("<4siq", b"IxFI", 0, 1) + b"\x00" * 64,
        struct.pack("<4siq", b"IxFI", 70000, 1) + b"\x00" * 64,
        struct.pack("<4siq", b"IxFI", 4, 10) + b"\x00" * 32,
    ):
        rel = "knowledge_bases/kb_native/version-1/default__vector_store.json"
        vec_file = tmp_path / rel
        vec_file.write_bytes(bad_payload)
        with pytest.raises(backup_engine.BackupValidationError, match="Cannot validate binary"):
            backup_engine._is_binary_vector_store(vec_file, rel)


def test_chunk_types_and_docstore_regressions() -> None:
    from enum import Enum

    from deeptutor.services.rag.chunk_types import (
        Document,
        NativeSentenceSplitter,
        TextNode,
        json_to_doc,
    )
    from deeptutor.services.rag.pipelines.native.retrievers import NativeDocumentStore

    # 1. NativeSentenceSplitter protected math/code block overlap-crawl regression
    math_block = "$$" + " + ".join(f"x_{i}" for i in range(40)) + "$$"
    prefix = "Lead context before formula. "
    suffix = " Trailing sentence after formula with enough tokens to split cleanly."
    doc = Document(text=prefix + math_block + suffix)
    splitter = NativeSentenceSplitter(chunk_size=30, chunk_overlap=10)
    chunks = splitter.get_nodes_from_documents([doc])
    assert 2 <= len(chunks) <= 12
    starts = [c.start_char_idx for c in chunks]
    assert starts == sorted(starts) and len(set(starts)) == len(starts)
    # Verify no 1-char-step suffix crawl inside/after the protected block.
    assert all((b - a) > 1 for a, b in zip(starts, starts[1:]))
    assert all(doc.text[c.start_char_idx : c.end_char_idx] == c.text for c in chunks)

    # 2. NativeDocumentStore.get_node() parity (present, raise_error=True, raise_error=False)
    store = NativeDocumentStore()
    node = TextNode(id_="n1", text="stored text")
    store.add_documents([node])
    assert store.get_node("n1") is node
    assert store.get_node("missing", raise_error=False) is None
    with pytest.raises((KeyError, ValueError)):
        store.get_node("missing", raise_error=True)

    # 3. json_to_doc() handles Enum __type__ values (e.g., ObjectType.DOCUMENT with .value == "4")
    class _ObjectType(str, Enum):
        DOCUMENT = "4"

    restored = json_to_doc(
        {
            "__type__": _ObjectType.DOCUMENT,
            "__data__": {
                "id_": "enum-doc",
                "text": "Enum typed document",
                "metadata": {},
            },
        }
    )
    assert isinstance(restored, Document)
    assert restored.node_id == "enum-doc"
    assert restored.text == "Enum typed document"
