"""Read static MarginNote exports for normal knowledge-base ingestion."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from typing import BinaryIO
import zipfile

from deeptutor.utils.archive_extractor import safe_extract_zip
from deeptutor.utils.document_validator import DocumentValidator

_DOCUMENT_TYPES = frozenset({".pdf", ".epub", ".docx", ".md", ".txt", ".html", ".htm", ".opml"})
_MAX_NOTE_BYTES = 8 * 1024**2


def _notes(database: Path) -> str:
    """Project plain text from traditional Core Data ZBOOKNOTE tables."""
    uri = database.resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, _MAX_NOTE_BYTES)
        if not any(
            row[1:3] == ("ZBOOKNOTE", "table") for row in db.execute("PRAGMA main.table_list")
        ):
            return ""
        # SQLite preserves the first occurrence of each column in a subquery.
        # Older MarginNote schemas get NULL for fields they don't contain.
        query = """
            SELECT ZNOTETITLE, ZHIGHLIGHT_TEXT, ZNOTES_TEXT
              FROM (SELECT ZBOOKNOTE.*, NULL AS ZNOTETITLE, NULL AS ZHIGHLIGHT_TEXT,
                           NULL AS ZNOTES_TEXT FROM main.ZBOOKNOTE)
        """
        notes = []
        length = 0
        for row in db.execute(query):
            text = "\n\n".join(
                value.strip() for value in row if isinstance(value, str) and value.strip()
            )
            if text:
                length += len(text.encode("utf-8")) + 2
                if length > _MAX_NOTE_BYTES:
                    raise ValueError("The exported notes exceed the text import limit.")
                notes.append(text)
        return "\n\n".join(notes)


def import_marginnote(
    stream: BinaryIO,
    destination: Path,
    allowed_extensions: set[str],
    created: list[Path],
) -> list[Path]:
    """Keep the original and add only indexable documents to the KB upload."""
    readable = _DOCUMENT_TYPES.intersection(allowed_extensions)
    if not readable:
        raise ValueError("This parser accepts no documents from a MarginNote export.")
    stream.seek(0)
    with destination.open("xb") as original:
        created.append(destination)
        count = 0
        while chunk := stream.read(65536):
            count += len(chunk)
            if count > DocumentValidator.MAX_FILE_SIZE:
                raise ValueError("MarginNote export exceeds the upload limit.")
            original.write(chunk)
    with TemporaryDirectory(prefix="marginnote-import-") as directory:
        work = Path(directory)
        if zipfile.is_zipfile(destination):
            members = safe_extract_zip(
                destination, work, allowed_extensions=readable | {".sqlite", ".mn4"}
            ).extracted
        else:
            members = [destination]
        inputs = []
        for member in members:
            if member.suffix.lower() in readable:
                inputs.append(member)
                continue
            with member.open("rb") as source:
                if source.read(16) != b"SQLite format 3\x00":
                    continue
            output_type = next((ext for ext in (".md", ".txt") if ext in readable), None)
            if output_type is None:
                continue
            notes = _notes(member)
            if notes:
                note_file = work / (member.stem + "-notes" + output_type)
                with note_file.open("x", encoding="utf-8") as output:
                    output.write(notes + "\n")
                inputs.append(note_file)
        if not inputs:
            raise ValueError(
                "This MarginNote export contains no supported documents or plain-text notes."
            )
        documents = []
        for source in inputs:
            target = destination.parent / source.name
            with source.open("rb") as reader, target.open("xb") as output:
                created.append(target)
                shutil.copyfileobj(reader, output)
            documents.append(target)
        return documents
