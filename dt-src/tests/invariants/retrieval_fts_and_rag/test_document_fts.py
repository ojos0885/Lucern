from contextlib import closing
import sqlite3

import pytest

from deeptutor.services.rag.doc_fts import DocumentFtsIndex, encode_fts_tokens


def test_tokens_and_math_identities(tmp_path):
    words = encode_fts_tokens(r"eigenvalue \sum α 2.13 矩阵分解 P(A|B) 习题 2.13")
    assert {
        "w_eigenvalue",
        "m_sum",
        "s_α",
        "n_2_13",
        "c1_矩",
        "c2_矩阵",
        "c3_矩阵分",
        "r_ex_2_13",
    } <= set(words)
    conditional = next(x for x in words if x.startswith("e_"))
    assert len(conditional) == 12 and conditional not in encode_fts_tokens("P(A,B)")
    assert "c1_矩" not in encode_fts_tokens("矩阵", query=True)
    assert "c1_矩" in encode_fts_tokens("矩", query=True)
    index = DocumentFtsIndex(tmp_path / "doc_fts.sqlite3")
    index.replace_chunks(
        kb_id="math",
        doc_id="d",
        revision="r1",
        chunks=[("joint", 1, "P(A,B)"), ("conditional", 2, "P(A|B)")],
    )
    assert (
        index.search_chunks("P(A|B)", kb_ids={"math"}, allowed_doc_ids=None)[0].chunk_id
        == "conditional"
    )
    with closing(sqlite3.connect(index.db_path)) as con:
        vocab = {r[0] for r in con.execute("SELECT term FROM doc_chunks_vocab")}
    assert conditional in vocab


def test_scoped_refresh_and_notes(tmp_path):
    index = DocumentFtsIndex(tmp_path / "doc_fts.sqlite3")
    for doc, repeat in [("assigned", 1), ("private", 20)]:
        index.replace_chunks(
            kb_id="math",
            doc_id=doc,
            revision="r1",
            chunks=((f"{doc}:{n}", n, "matrix eigenvalue " * n) for n in range(1, repeat + 1)),
        )
    assert not index.search_chunks("eigenvalue", kb_ids={"math"}, allowed_doc_ids=set())
    assert not index.search_chunks("eigenvalue", kb_ids={"other"}, allowed_doc_ids=None)
    assert [
        r.chunk_id
        for r in index.search_chunks(
            "eigenvalue", kb_ids={"math"}, allowed_doc_ids={"assigned"}, top_k=1
        )
    ] == ["assigned:1"]
    assert not index.search_chunks(
        "eigenvalue", kb_ids={"math"}, allowed_doc_ids={"assigned"}, page_window=(2, 3)
    )

    def unexpected():
        pytest.fail("attaching an indexed revision consumed chunk text")
        yield

    assert (
        index.replace_chunks(kb_id="second", doc_id="assigned", revision="r1", chunks=unexpected())
        == 0
    )
    index.detach_document(kb_id="math", doc_id="assigned")
    index.replace_chunk_page(
        doc_id="assigned", locator=1, revision="r2", chunks=[("new", 1, "orthogonal complement")]
    )
    assert not index.search_chunks("eigenvalue", kb_ids={"second"}, allowed_doc_ids=None)
    assert [
        r.chunk_id
        for r in index.search_chunks("orthogonal", kb_ids={"second"}, allowed_doc_ids=None)
    ] == ["new"]
    with pytest.raises(ValueError):
        index.replace_chunk_page(
            doc_id="assigned", locator=1, revision="r3", chunks=[("wrong", 2, "incorrect update")]
        )
    index.upsert_annotation_entry(
        entry_id="hand",
        material_id="assigned",
        locator=1,
        source_kind="handwritten_derivation",
        text="marginalia",
    )
    assert (
        index.search_annotations_fts(query="marginalia", allowed_material_ids={"assigned"})[0][
            "epistemic_role"
        ]
        == "learner_hypothesis_verify_against_source"
    )
    assert not index.search_chunks("marginalia", kb_ids={"second"}, allowed_doc_ids=None)
    assert not index.search_annotations_fts(query="marginalia", allowed_material_ids={"private"})


def test_historical_filename_preserves_unreconstructible_notes_and_readonly_sources(tmp_path):
    old = tmp_path / "reading_fts.sqlite3"
    with closing(sqlite3.connect(old)) as con, con:
        con.executescript("""CREATE VIRTUAL TABLE reading_units_fts USING fts5(material_id UNINDEXED,material_title,locator UNINDEXED,body,search_tokens);
                CREATE VIRTUAL TABLE reading_annotations_fts USING fts5(entry_id UNINDEXED,material_id UNINDEXED,locator UNINDEXED,source_kind UNINDEXED,body,search_tokens);
                INSERT INTO reading_units_fts VALUES('d','Algebra',4,'Eigenvalue decomposition','eigenvalue decomposition');
                INSERT INTO reading_annotations_fts VALUES('sketch','d',4,'handwritten_derivation','My conjecture','conjecture');""")
    before = old.read_bytes()
    reader = DocumentFtsIndex(old, read_only=True)
    assert (
        reader.search_units_fts(query="eigenvalue", allowed_material_ids={"d"})[0]["locator"] == 4
    )
    assert not (tmp_path / "doc_fts.sqlite3").exists()
    migrated = DocumentFtsIndex(old)
    assert migrated.db_path == tmp_path / "doc_fts.sqlite3" and old.read_bytes() == before
    assert (
        migrated.search_annotations_fts(query="conjecture", allowed_material_ids={"d"})[0][
            "source_kind"
        ]
        == "handwritten_derivation"
    )
    assert not migrated.search_annotations_fts(
        query="conjecture", allowed_material_ids={"d"}, page_window=(8, 12)
    )
    assert not migrated.search_units_fts(query="conjecture")
