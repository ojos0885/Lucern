import pytest

from deeptutor.services.doc_hub import DocumentHub
from deeptutor.services.rag.document_primitives import RetrievalScope, doc_read
from tests._pdf_fixtures import PdfFixture


@pytest.mark.parametrize("legacy", (False, True))
@pytest.mark.parametrize("external", (False, True))
def test_reader_returns_embedded_labels_only_for_the_granted_document(tmp_path, legacy, external):
    source = tmp_path / "chapter.pdf"
    with PdfFixture() as pdf:
        for text in ("Contents", "Preface", "Exercises"):
            pdf.add_page().text((40, 60), text)
        pdf.page_labels(
            [
                {"startpage": 0, "style": "r", "firstpagenum": 1},
                {"startpage": 2, "prefix": "A-", "style": "D", "firstpagenum": 92},
            ]
        )
        pdf.save(source)
    hub = DocumentHub(tmp_path / "owner")
    doc_id = hub.register(source, external=external)
    hub.attach(doc_id, "kb", "class")
    scope = RetrievalScope(frozenset({"class"}), frozenset({doc_id}))
    if legacy:
        with hub.connect() as conn:
            conn.execute(
                "UPDATE ir_source_meta SET metadata_json=json_remove(metadata_json, '$.page_labels') WHERE doc_id=?",
                (doc_id,),
            )
    assert not doc_read(hub, RetrievalScope(scope.kb_ids, frozenset()), doc_id, 1)
    assert [(r["physical_page"], r["page_label"]) for r in doc_read(hub, scope, doc_id, 2, 3)] == [
        (2, "ii"),
        (3, "A-92"),
    ]
    if legacy and external:
        source.write_bytes(b"Changed external source")
        (row,) = doc_read(hub, scope, doc_id, 3)
        assert row["physical_page"] == 3 and "page_label" not in row
