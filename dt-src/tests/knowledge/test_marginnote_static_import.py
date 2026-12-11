from io import BytesIO
from pathlib import Path
import sqlite3
import zipfile

from fastapi import HTTPException, UploadFile
import pytest

from deeptutor.api.routers.knowledge.shared import _save_uploaded_files


def note_database(tmp_path: Path) -> bytes:
    source = tmp_path / "fixture.sqlite"
    db = sqlite3.connect(source)
    try:
        db.execute(
            "CREATE TABLE ZBOOKNOTE (ZNOTETITLE TEXT, ZHIGHLIGHT_TEXT TEXT, ZNOTES_TEXT TEXT)"
        )
        db.execute(
            "INSERT INTO ZBOOKNOTE VALUES (?, ?, ?)", ("Optics", "A ray reflects.", "Exercise 4")
        )
        db.commit()
    finally:
        db.close()
    return source.read_bytes()


@pytest.mark.parametrize("packaged", [True, False])
def test_static_export_preserves_source_and_indexes_documents_and_notes(tmp_path, packaged):
    source = note_database(tmp_path)
    name = "lecture.mn4"
    stream = BytesIO(source)
    if packaged:
        name = "lecture.marginpkg"
        stream = BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("MN4NotebookDatabase/Lecture.sqlite", source)
            archive.writestr("Documents/companion.txt", "Assigned reading")
    original = stream.getvalue()
    upload = UploadFile(stream, filename=name)
    raw = tmp_path / "raw"
    raw.mkdir()
    files, paths = _save_uploaded_files([upload], raw, {".md", ".txt", ".marginpkg", ".mn4"})
    assert (raw / name).read_bytes() == original
    assert name not in files
    notes = next(Path(path) for path in paths if path.endswith("-notes.md"))
    assert notes.read_text(encoding="utf-8") == "Optics\n\nA ray reflects.\n\nExercise 4\n"
    assert ("companion.txt" in files) == packaged


def test_unreadable_export_rolls_back_without_replacing_existing_documents(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    existing = raw / "lecture-notes.md"
    existing.write_text("Existing", encoding="utf-8")
    upload = UploadFile(BytesIO(note_database(tmp_path)), filename="lecture.mn4")
    with pytest.raises(HTTPException) as raised:
        _save_uploaded_files([upload], raw, {".md", ".mn4"})
    assert raised.value.status_code == 400
    assert list(raw.iterdir()) == [existing]
    assert existing.read_text(encoding="utf-8") == "Existing"
