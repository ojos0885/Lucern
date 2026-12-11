import asyncio
from types import SimpleNamespace

from tests._pdf_fixtures import PdfFixture


def test_document_hub_reuses_embeddings_and_denies_unassigned(tmp_path, monkeypatch):
    from deeptutor.services.rag import vector_retrieval as native

    policy = {"a": {"doc"}, "b": {"doc"}}
    hub = SimpleNamespace(
        root=tmp_path / "doc_hub",
        collection_ids=lambda kb, allowed_doc_ids=None: (
            policy[kb] if allowed_doc_ids is None else policy[kb] & set(allowed_doc_ids)
        ),
    )
    monkeypatch.setattr(native, "_binding", lambda hub, kb, write: None)
    rows = [{"chunk_id": "id", "locator": 1, "text": "Visible algebra."}]
    assert (
        asyncio.run(native.index_native_vectors(hub, kb_id="a", doc_id="doc", chunks=rows))["mode"]
        == "lexical"
    )
    monkeypatch.setattr(native, "_binding", lambda hub, kb, write: ("sig", SimpleNamespace(dim=2)))
    calls = []

    async def embed(texts, *, input_type):
        calls.append(input_type)
        return [[1, 0] for _ in texts]

    monkeypatch.setattr(
        "deeptutor.services.embedding.client.get_embedding_client",
        lambda config: SimpleNamespace(embed=embed),
    )
    assert (
        asyncio.run(native.index_native_vectors(hub, kb_id="a", doc_id="doc", chunks=rows))[
            "embedded"
        ]
        == 1
    )
    assert (
        asyncio.run(native.index_native_vectors(hub, kb_id="b", doc_id="doc", chunks=rows))[
            "reused"
        ]
        == 1
    )
    assert not native.search_native_vectors(hub, "algebra", kb_ids=["a"], allowed_doc_ids=set())
    hits = native.search_native_vectors(hub, "algebra", kb_ids=["b"], allowed_doc_ids={"doc"})
    assert [(h.chunk_id, h.kb_id, h.score) for h in hits] == [("id", "b", 1)]
    assert calls == ["search_document", "search_query"]


def test_invalidate_page_retries_across_historical_signatures_without_embedding(
    tmp_path, monkeypatch
):
    from deeptutor.services.rag import vector_retrieval as native
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    hub = SimpleNamespace(root=tmp_path)
    registry = native._registry(hub)

    def unexpected(*args, **kwargs):
        raise AssertionError("A page edit must not use a provider")

    monkeypatch.setattr("deeptutor.services.embedding.client.get_embedding_client", unexpected)
    for signature, policy, modality in (
        ("first", "earlier", "text"),
        ("second", "current", "image"),
    ):
        with open_sqlite(registry) as db:
            db.execute("INSERT INTO pools VALUES (?,?,?,2)", (signature, policy, modality))
        pool = native._pool(hub, signature, policy, modality, 2)
        pool.append(
            kb_id="a",
            doc_id="book",
            chunk_ids=["before", "untouched"],
            vectors=[[1, 0], [0, 1]],
            metadata=[{"locator": 1}, {"locator": 2}],
        )
        pool.attach_existing(kb_id="b", doc_id="book", chunk_ids=["before", "untouched"])
        pool.append(
            kb_id="a",
            doc_id="other",
            chunk_ids=["other"],
            vectors=[[1, 0]],
            metadata=[{"locator": 1}],
        )
    assert native.invalidate_native_page(hub, doc_id="book", locator=1) == 2
    assert native.invalidate_native_page(hub, doc_id="book", locator=1) == 0
    for sig, policy, mod in (("first", "earlier", "text"), ("second", "current", "image")):
        pool = native._pool(hub, sig, policy, mod, 2)
        for kb in ["a", "b"]:
            assert not pool.has_members(kb_id=kb, allowed_doc_ids={"book"}, page_window=(1, 1))
            assert {
                h.chunk_id for h in pool.search([0, 1], kb_ids=[kb], allowed_doc_ids={"book"})
            } == {"untouched"}
        assert {
            h.chunk_id for h in pool.search([1, 0], kb_ids=["a"], allowed_doc_ids={"other"})
        } == {"other"}

    assert native.detach_native_document(hub, kb_id="a", doc_id="book") == 0
    assert native.detach_native_document(hub, kb_id="a", doc_id="book") == 0
    for sig, policy, mod in (("first", "earlier", "text"), ("second", "current", "image")):
        pool = native._pool(hub, sig, policy, mod, 2)
        assert not pool.has_members(kb_id="a", allowed_doc_ids={"book"})
        assert pool.has_members(kb_id="b", allowed_doc_ids={"book"})
        assert pool.has_members(kb_id="a", allowed_doc_ids={"other"})
    assert native.detach_native_document(hub, kb_id="b", doc_id="book") == 2


def test_unregistered_optional_binding_does_not_open_a_vector_store(tmp_path, monkeypatch):
    from deeptutor.core.errors import AccessError
    from deeptutor.services.rag.vector_retrieval import index_native_vectors

    def absent(kb):
        raise AccessError(status_code=404, detail="Unknown knowledge base")

    monkeypatch.setattr("deeptutor.multi_user.knowledge_access.assert_writable", absent)
    hub = SimpleNamespace(root=tmp_path / "doc_hub")
    outcome = asyncio.run(index_native_vectors(hub, kb_id="unregistered", doc_id="book", chunks=[]))
    assert outcome == {"mode": "lexical", "embedded": 0, "reused": 0}
    assert not hub.root.exists()


def test_extracted_pdf_image_is_embedded_once_and_cited_from_active_ir(tmp_path, monkeypatch):
    from base64 import b64decode
    from io import BytesIO

    from PIL import Image, ImageDraw

    from deeptutor.services.doc_hub.catalog import DocumentHub
    from deeptutor.services.rag import vector_retrieval as native
    from deeptutor.services.rag.doc_fts import DocumentFtsIndex
    from deeptutor.services.rag.document_primitives import RetrievalScope, TurnRetrievalBudget
    from deeptutor.services.rag.document_router import DocumentRetrievalRouter

    drawing = Image.new("RGB", (320, 220), "white")
    ImageDraw.Draw(drawing).polygon([(20, 185), (140, 20), (270, 185)], fill="blue")
    buffer = BytesIO()
    drawing.save(buffer, "PNG")
    source = tmp_path / "optics.pdf"
    with PdfFixture() as pdf:
        pdf.add_page().text((40, 80), "Optics and geometric experiments.")
        page = pdf.add_page()
        page.text((40, 80), "Figure of the teaching apparatus.")
        page.image((40, 120, 360, 340), stream=buffer.getvalue())
        pdf.save(source)
    hub = DocumentHub(tmp_path / "account")
    doc = hub.register(source)
    for kb in ("a", "b"):
        hub.attach(doc, "kb", kb)
    assets = list(hub.iter_image_chunks(doc, allowed_doc_ids={doc}))
    assert len(assets) == 1 and assets[0]["locator"] == 2
    fts = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3")
    chunks = list(hub.iter_chunks(doc))
    fts.replace_chunks(
        kb_id="b",
        doc_id=doc,
        revision="1",
        chunks=((c["chunk_id"], c["locator"], c["text"]) for c in chunks),
    )
    sent_images = []
    text_calls = []

    async def embed(texts, *, input_type):
        text_calls.append((input_type, len(texts)))
        return [[1, 0] if input_type == "search_query" else [0, 1] for text in texts]

    async def embed_contents(contents):
        for item in contents:
            header, encoded = item["image"].split(",", 1)
            assert header.startswith("data:image/")
            with Image.open(BytesIO(b64decode(encoded))) as image:
                sent_images.append(image.size)
        return [[1, 0] for item in contents]

    client = SimpleNamespace(
        embed=embed, embed_contents=embed_contents, supports_multimodal_contents=lambda: True
    )
    monkeypatch.setattr(
        native, "_binding", lambda *args, **kwargs: ("visual", SimpleNamespace(dim=2))
    )
    monkeypatch.setattr(
        "deeptutor.services.embedding.client.get_embedding_client", lambda config: client
    )
    first = asyncio.run(native.index_native_vectors(hub, kb_id="a", doc_id=doc, chunks=chunks))
    second = asyncio.run(native.index_native_vectors(hub, kb_id="b", doc_id=doc, chunks=chunks))
    assert first["embedded"] == second["reused"] == len(chunks) + 1
    assert second["embedded"] == 0
    assert sent_images == [(320, 220)]
    assert text_calls == [("search_document", len(chunks))]

    router = DocumentRetrievalRouter(hub, fts, vector_search=native.search_native_vectors)
    scope = RetrievalScope(
        frozenset({"b"}), frozenset({doc}), embedding_ready=True, mode_hint="hybrid"
    )
    result = asyncio.run(router.retrieve(scope, "blue triangle", TurnRetrievalBudget()))
    assert result.stage == 2
    source = result.sources[0]
    assert (source["locator"], source["chunk_id"]) == (2, assets[0]["source_chunk_id"])
    assert (source["image_name"], source["image_mime"]) == (
        assets[0]["asset_name"],
        assets[0]["mime"],
    )
    assert text_calls[-1] == ("search_query", 1)
    assert not native.search_native_vectors(hub, "triangle", kb_ids=["b"], allowed_doc_ids=set())

    # A previously saved image that is now unavailable must not prevent text indexing.
    (hub.root / "assets" / assets[0]["asset_sha256"]).unlink()
    missing = asyncio.run(router.retrieve(scope, "blue triangle", TurnRetrievalBudget()))
    assert all("image_name" not in row for row in missing.sources)
    monkeypatch.setattr(
        native, "_binding", lambda *args, **kwargs: ("replacement", SimpleNamespace(dim=2))
    )
    last = asyncio.run(native.index_native_vectors(hub, kb_id="b", doc_id=doc, chunks=chunks))
    assert last["embedded"] == len(chunks) and len(sent_images) == 1
