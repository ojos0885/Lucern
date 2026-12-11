from __future__ import annotations

from pathlib import Path
import sqlite3
from unittest.mock import patch

from deeptutor.services.practice.ecosystem_sync import (
    parse_bibtex_entries,
    parse_bibtex_entries_with_meta,
    read_zotero_sqlite_snapshot,
    read_zotero_sqlite_snapshot_with_meta,
)


def _make_mini_zotero_db(path: Path, count: int) -> None:
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(
            """
            CREATE TABLE itemTypes (itemTypeID INTEGER PRIMARY KEY, typeName TEXT);
            CREATE TABLE items (itemID INTEGER PRIMARY KEY, itemTypeID INTEGER, key TEXT, dateModified TEXT);
            CREATE TABLE fields (fieldID INTEGER PRIMARY KEY, fieldName TEXT);
            CREATE TABLE itemDataValues (valueID INTEGER PRIMARY KEY, value TEXT);
            CREATE TABLE itemData (itemID INTEGER, fieldID INTEGER, valueID INTEGER);
            INSERT INTO itemTypes VALUES (1, 'journalArticle'), (2, 'attachment');
            INSERT INTO fields VALUES (1, 'title'), (2, 'DOI'), (3, 'date');
            """
        )
        vid = 1
        for i in range(1, count + 1):
            conn.execute(
                "INSERT INTO items VALUES (?, 1, ?, ?)",
                (i, f"ZKEY{i:04d}", f"2026-01-{(i % 28) + 1:02d} 00:00:00"),
            )
            for fid, val in (
                (1, f"Synthetic Paper Title {i}"),
                (2, f"10.1000/zot.{i:04d}"),
                (3, "2025"),
            ):
                conn.execute("INSERT INTO itemDataValues VALUES (?, ?)", (vid, val))
                conn.execute("INSERT INTO itemData VALUES (?, ?, ?)", (i, fid, vid))
                vid += 1
        conn.commit()
    finally:
        conn.close()


def test_bibtex_and_zotero_limits(tmp_path: Path):
    bib_lines = [
        f"@article{{ref{i:03d}, title={{Paper {i}}}, author={{Author {i}}}, year={{2025}}, doi={{10.1000/bib.{i:03d}}}}}"
        for i in range(1, 111)
    ]
    bib_raw = "\n".join(bib_lines)
    all_bib = parse_bibtex_entries(bib_raw)
    assert len(all_bib) == 110
    meta_bib = parse_bibtex_entries_with_meta(bib_raw, limit=25)
    assert meta_bib["returned_count"] == 25
    assert meta_bib["total_count"] == 110
    assert meta_bib["truncated"] is True

    z_db = tmp_path / "zotero.sqlite"
    _make_mini_zotero_db(z_db, 55)
    with patch(
        "deeptutor.services.rag.linked_kb.assert_file_path_allowed",
        side_effect=lambda p: Path(p).resolve(),
    ):
        all_z = read_zotero_sqlite_snapshot(str(z_db), limit=100)
        assert len(all_z) == 55
        assert all_z[0]["zotero_key"] == all_z[0]["citekey"]
        meta_z = read_zotero_sqlite_snapshot_with_meta(str(z_db), limit=20)
        assert meta_z["returned_count"] == 20
        assert meta_z["total_count"] == 55
        assert meta_z["truncated"] is True


def test_bibtex_macro_and_zotero_creator_identity(tmp_path: Path):
    bib = """
    @string{jmlr = "Journal of Machine Learning Research"}
    @string(siam = {SIAM Journal on Optimization})
    @article(smith2024,
      author = {Smith, Alice and Lee, Bob},
      title = {Acoustic (Wave) Guides},
      journal = jmlr,
      year = {2024}
    )
    @book{strang2023,
      author = {Strang, Gilbert},
      title = {Linear Algebra},
      journal = siam # " (Special Issue)",
      year = {2023}
    }
    """
    meta = parse_bibtex_entries_with_meta(bib)
    assert meta["total_count"] == 2
    assert meta["skipped_count"] == 0
    assert meta["entries"][0]["venue"] == "Journal of Machine Learning Research"
    assert meta["entries"][1]["venue"] == "SIAM Journal on Optimization (Special Issue)"

    # Synthetic Zotero SQLite with 2 items sharing a DOI + multi-author creators
    zdb = tmp_path / "zotero.sqlite"
    with sqlite3.connect(zdb) as conn:
        conn.executescript(
            """
            CREATE TABLE itemTypes(itemTypeID INTEGER PRIMARY KEY, typeName TEXT);
            CREATE TABLE items(itemID INTEGER PRIMARY KEY, itemTypeID INTEGER, key TEXT, dateModified TEXT);
            CREATE TABLE fields(fieldID INTEGER PRIMARY KEY, fieldName TEXT);
            CREATE TABLE itemDataValues(valueID INTEGER PRIMARY KEY, value TEXT);
            CREATE TABLE itemData(itemID INTEGER, fieldID INTEGER, valueID INTEGER);
            CREATE TABLE creators(creatorID INTEGER PRIMARY KEY, firstName TEXT, lastName TEXT);
            CREATE TABLE itemCreators(itemID INTEGER, creatorID INTEGER, orderIndex INTEGER);
            INSERT INTO itemTypes VALUES (1, 'journalArticle');
            INSERT INTO fields VALUES (1, 'title'), (2, 'DOI'), (3, 'date');
            INSERT INTO items VALUES (1, 1, 'ZKEY001', '2024-01-01'), (2, 1, 'ZKEY002', '2024-01-02');
            INSERT INTO itemDataValues VALUES
                (1, 'Original Study A'), (2, '10.5555/shared.doi'), (3, '2024'),
                (4, 'Companion Erratum B');
            INSERT INTO itemData VALUES (1,1,1),(1,2,2),(1,3,3),(2,1,4),(2,2,2),(2,3,3);
            INSERT INTO creators VALUES (1, 'Alice', 'Chen'), (2, 'Bob', 'Wang');
            INSERT INTO itemCreators VALUES (1, 1, 0), (1, 2, 1), (2, 2, 0);
            """
        )
    zmeta = read_zotero_sqlite_snapshot_with_meta(str(zdb), limit=50)
    assert len(zmeta["entries"]) == 2
    by_key = {e["zotero_key"]: e for e in zmeta["entries"]}
    assert by_key["ZKEY001"]["authors"] == ["Alice Chen", "Bob Wang"]
    assert by_key["ZKEY002"]["authors"] == ["Bob Wang"]


def test_v20_1_bug43_bibtex_latex_umlaut_and_nested_quotes():
    entries_src = [
        '@string{ann = "Annalen der Physik"}',
        '@article{muller2024,\n  author = {M{\\"u}ller, Hans and H{\\"u}tter, Frank},\n  title = {A "Quoted" Study of {Schr{\\"o}dinger} and {G{\\"o}del}},\n  journal = ann,\n  year = {2024}\n}',
        '@inproceedings(goedel2025,\n  author = "G{\\"o}del, Kurt and Schr{\\"o}dinger, Erwin",\n  title = "On \\"Quoted\\" (Parenthesized) Bounds\\\\",\n  booktitle = {Symposium on Logic (2025)},\n  year = 2025\n)',
    ]
    for idx in range(3, 121):
        entries_src.append(
            f'@article{{k{idx:03d}, author = {{M{{\\"u}}ller-{idx}, A.}}, title = {{Paper {idx} with \\"accent\\"}}, year = {{2024}}}}'
        )
    meta = parse_bibtex_entries_with_meta("\n\n".join(entries_src))
    assert meta["total_count"] == 120
    assert meta["returned_count"] == 120
    assert meta["skipped_count"] == 0
    assert meta["entries"][0]["citekey"] == "muller2024"
    assert meta["entries"][0]["venue"] == "Annalen der Physik"
    assert meta["entries"][1]["citekey"] == "goedel2025"
    assert meta["entries"][-1]["citekey"] == "k120"
