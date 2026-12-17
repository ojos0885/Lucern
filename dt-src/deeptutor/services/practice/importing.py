"""Bounded, non-executing parsers for the learner's CSV, XLSX and JSON files."""

from __future__ import annotations

import csv
import hashlib
import html as _html
import io
import json
from pathlib import Path
import re
import sqlite3
import zipfile

MAX_BYTES = 5 * 1024 * 1024
MAX_APKG_BYTES = 15 * 1024 * 1024
MAX_ROWS = 500
MAX_CELL = 20000
MAX_COLUMNS = 64
ALIASES = {
    "question": ("question", "front", "concept", "题目", "题干"),
    "question_type": ("question_type", "type", "题型"),
    "correct_answer": ("correct_answer", "answer", "back", "definition", "答案", "正确答案"),
    "explanation": ("explanation", "解析"),
    "difficulty": ("difficulty", "难度"),
    "tags": ("tags", "标签", "分类"),
    "user_answer": ("user_answer", "我的答案", "作答"),
    "options": ("options", "选项"),
}
TYPES = {
    "single_choice": "single_choice",
    "multiple_choice": "single_choice",
    "mcq": "single_choice",
    "单选": "single_choice",
    "单选题": "single_choice",
    "multi_choice": "multi_choice",
    "多选": "multi_choice",
    "多选题": "multi_choice",
    "true_false": "true_false",
    "判断": "true_false",
    "判断题": "true_false",
    "fill_blank": "fill_blank",
    "填空": "fill_blank",
    "填空题": "fill_blank",
    "short_answer": "short_answer",
    "简答": "short_answer",
    "简答题": "short_answer",
    "essay": "short_answer",
    "free_response": "short_answer",
}


def _cell(value: object) -> str:
    text = "" if value is None else str(value).strip()
    if len(text) > MAX_CELL:
        raise ValueError("A cell exceeds 20,000 characters")
    return text


_HTML_TAG_RE = re.compile(r"<[^>]+>")
_HTML_BR_RE = re.compile(r"(?i)<(?:br\s*/?|/p|/div|/li)>")
_ANKI_CLOZE_RE = re.compile(r"\{\{c\d+::(.*?)(?:::(.*?))?\}\}", re.DOTALL)
# BUG-19: Formula/CSV injection detector covering `=` plus string-typed `+`/`-`/`@` & `\t`/`\r` smuggling
# while preserving legitimate signed numbers/fractions like `-9/2`, `-5`, `+3.14`, `-273.15°C`.
_SAFE_SIGNED_NUMBER_RE = re.compile(
    r"^[+-]\s*(?:\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)?|\d+(?:\.\d+)?[eE][+-]?\d+|∞|inf|pi|π|√\d+)"
    r"(?:\s*(?:%|°[CF]?|℃|℉|[A-Za-z]{1,6}(?:/[A-Za-z0-9^]{1,6})?))?$"
)
_DANGEROUS_FORMULA_TEXT_RE = re.compile(
    r"(?:^[=\x09\x0d]|"
    r"^@(?=[A-Za-z0-9_=(+!|])|"
    r"^[+-]\s*(?:[A-Za-z_][A-Za-z0-9_.]*\s*\(|"
    r"(?:cmd|powershell|mshta|wscript|cscript|rundll32|msexcel)\b|"
    r"[^\n]*\|[^\n]*!|"
    r"\d+(?:\.\d+)?\s*[+\-*]\s*\d+))",
    re.IGNORECASE,
)


def _is_dangerous_formula_cell(value: object) -> bool:
    """Return True if a spreadsheet/CSV cell carries a formula or DDE/CSV injection payload."""
    if not isinstance(value, str) or not value:
        return False
    # Leading Tab/CR smuggling (`\t=1+1`, `\r+cmd|...`)
    if value[0] in {"\t", "\r"} and value.lstrip(" \t\r\n")[:1] in {"=", "+", "-", "@"}:
        return True
    stripped = value.lstrip(" \t\r\n")
    if not stripped:
        return False
    if stripped[0] == "=":
        return True
    if _SAFE_SIGNED_NUMBER_RE.fullmatch(stripped):
        return False
    return bool(_DANGEROUS_FORMULA_TEXT_RE.search(stripped))


def _anki_html_to_markdown(raw: str) -> str:
    from deeptutor.utils.latex.text_safe import sub_outside_math

    text = str(raw or "")
    # Convert Anki MathJax delimiters back to standard Markdown LaTeX
    text = re.sub(r"\\\[(.+?)\\\]", lambda m: f"$${m.group(1).strip()}$$", text, flags=re.DOTALL)
    text = re.sub(r"\\\((.+?)\\\)", lambda m: f"${m.group(1).strip()}$", text, flags=re.DOTALL)
    text = _HTML_BR_RE.sub("\n", text)
    # Strip only real HTML tags strictly OUTSIDE math spans so `<u, v>` and `a < b` survive intact!
    text = sub_outside_math(r"</?[A-Za-z][^>]*>", "", text)
    text = _html.unescape(text)
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


_MAX_ANKI_DB_BYTES = 40 * 1024 * 1024


def _read_zip_member_bounded(archive: zipfile.ZipFile, name: str, max_bytes: int = _MAX_ANKI_DB_BYTES) -> bytes:
    buf = bytearray()
    with archive.open(name, "r") as src:
        while True:
            chunk = src.read(65536)
            if not chunk:
                break
            buf.extend(chunk)
            if len(buf) > max_bytes:
                raise ValueError(f"Anki archive entry '{name}' exceeds {max_bytes // (1024 * 1024)} MB limit")
    return bytes(buf)


def _decompress_anki21b(raw: bytes) -> bytes:
    try:
        import zstandard as zstd  # type: ignore[import-not-found]

        return zstd.ZstdDecompressor().decompress(raw, max_output_size=_MAX_ANKI_DB_BYTES)
    except ImportError:
        pass
    try:
        from compression import zstd as py_zstd  # type: ignore[import-not-found]

        decompressor = py_zstd.ZstdDecompressor()
        out = decompressor.decompress(raw, max_length=_MAX_ANKI_DB_BYTES + 1)
        if len(out) > _MAX_ANKI_DB_BYTES or not decompressor.eof:
            raise ValueError("Decompressed collection.anki21b exceeds 40 MB safety limit")
        return out
    except ImportError as exc:
        raise ValueError(
            "This Anki package uses compressed collection.anki21b (zstd). "
            "Please re-export from Anki with 'Support older Anki versions (.anki21)' checked, "
            "or install optional 'zstandard' in your Python environment."
        ) from exc


def _anki_deck_paths(conn, tables):
    """Read both legacy col.decks and modern decks without requiring either."""
    from deeptutor.notes.anki_export import practice_deck_path

    if "cards" not in tables:
        return {}
    decks = {}
    try:
        if "decks" in tables:
            names = conn.execute("SELECT id, name FROM decks")
        elif "col" in tables:
            row = conn.execute("SELECT decks FROM col LIMIT 1").fetchone()
            raw = json.loads(row[0]) if row and len(row[0]) <= 2_000_000 else {}
            if not isinstance(raw, dict):
                return {}
            names = ((k, d.get("name")) for k, d in raw.items() if isinstance(d, dict))
        else:
            return {}
        for did, name in names:
            if isinstance(name, str):
                try:
                    decks[int(did)] = practice_deck_path(name.replace("\x1f", "::"))
                except (ValueError, TypeError):
                    continue
        # A legacy cloze note may have several cards. Keep one note/history as before.
        return {
            nid: decks[did]
            for nid, did in conn.execute("SELECT nid, MIN(did) FROM cards GROUP BY nid")
            if did in decks
        }
    except (sqlite3.DatabaseError, ValueError, TypeError, RecursionError):
        return {}


def _parse_apkg_rows_with_meta(data: bytes, *, existing_match=None) -> tuple[list[tuple[int, dict]], dict]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
        if len(infos) > 5000:
            raise ValueError("The Anki package contains too many archive entries")
        if sum(item.file_size for item in infos) > 80 * 1024 * 1024:
            raise ValueError("The expanded Anki package exceeds 80 MB")
        names = set(archive.namelist())
        if "collection.anki21b" in names:
            db_bytes = _decompress_anki21b(_read_zip_member_bounded(archive, "collection.anki21b"))
        elif "collection.anki21" in names:
            db_bytes = _read_zip_member_bounded(archive, "collection.anki21")
        elif "collection.anki2" in names:
            db_bytes = _read_zip_member_bounded(archive, "collection.anki2")
        else:
            raise ValueError("No valid Anki collection database found inside .apkg")

    conn = sqlite3.connect(":memory:")
    revlog_by_nid: dict[int, dict] = {}
    revlog_events_by_nid: dict[int, list[dict]] = {}
    warnings: list[str] = []
    omitted_events = 0
    history_incomplete = False
    try:
        conn.deserialize(db_bytes)
        conn.create_collation(
            "unicase",
            lambda a, b: ((a or "").lower() > (b or "").lower()) - ((a or "").lower() < (b or "").lower()),
        )
        cnt_row = conn.execute("SELECT COUNT(*) FROM notes").fetchone()
        total_notes = int(cnt_row[0]) if cnt_row else 0
        note_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(notes)").fetchall()}
        guid_expr = "guid" if "guid" in note_cols else "'' AS guid"
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        has_history = {"cards", "revlog"} <= tables
        history_ids = set()
        if has_history and existing_match is None and total_notes > MAX_ROWS:
            try:
                history_ids = {row[0] for row in conn.execute(
                    "SELECT DISTINCT c.nid FROM cards c JOIN revlog r ON r.cid=c.id"
                )}
            except sqlite3.DatabaseError:
                pass  # The history reader below reports schema mismatches.
        selected: dict[int, dict] = {}
        parsed = _read_anki_notes(
            conn.execute(f"SELECT id, {guid_expr}, flds, tags FROM notes ORDER BY id"),  # nosec B608
            existing_match,
            history_ids,
            selected,
            _anki_deck_paths(conn, tables),
            warnings,
        )
        if not parsed:
            raise ValueError("No importable cards were found in this .apkg deck")

        # Stream reviews newest-first within each note. Keep the most recent
        # 5,000 per note, then restore chronological order for replay.
        try:
            raw_rev_rows = conn.execute(
                """
                SELECT c.nid, r.id AS rev_ms, r.ease, r.ivl, r.lastIvl, r.factor, r.time, r.type
                FROM cards c JOIN revlog r ON r.cid = c.id
                ORDER BY c.nid, r.id DESC
                """
            ) if has_history else ()
            for nid, rev_ms, ease, ivl, last_ivl, factor, time_ms, rev_type in raw_rev_rows:
                rev_type_int = int(rev_type if rev_type is not None else 1)
                ease_int = int(ease if ease is not None else 0)
                if rev_type_int == 4 or ease_int not in {1, 2, 3, 4}:
                    continue
                is_cram = rev_type_int == 3
                nid_int = int(nid)
                if nid_int not in selected:
                    continue
                if len(revlog_events_by_nid.get(nid_int, ())) >= 5000:
                    omitted_events += 1
                    continue
                rev_ms_int = int(rev_ms or 0)
                ivl_int = int(ivl or 0)
                revlog_events_by_nid.setdefault(nid_int, []).append(
                    {
                        "rev_ms": rev_ms_int,
                        "ease": ease_int,
                        "ivl": ivl_int,
                        "last_ivl": int(last_ivl or 0),
                        "factor": int(factor or 0),
                        "time_ms": int(time_ms or 0),
                        "type": rev_type_int,
                        "is_cram": is_cram,
                    }
                )
                summary = revlog_by_nid.setdefault(
                    nid_int,
                    {
                        "reviews": 0,
                        "last_interval_days": 0,
                        "lapses": 0,
                        "last_reviewed_ms": 0,
                    },
                )
                summary["reviews"] += 1
                if not is_cram:
                    summary["last_interval_days"] = max(summary["last_interval_days"], max(0, ivl_int))
                    if ease_int == 1:
                        summary["lapses"] += 1
                summary["last_reviewed_ms"] = max(summary["last_reviewed_ms"], rev_ms_int)
        except (sqlite3.DatabaseError, ValueError, TypeError, OverflowError):
            history_incomplete = True
            warnings.append("Anki review history could not be read. Only cards will be imported.")
            revlog_by_nid = {}
            revlog_events_by_nid = {}
    except sqlite3.DatabaseError as exc:
        raise ValueError(f"Unreadable Anki SQLite collection: {exc}") from exc
    finally:
        conn.close()

    for nid, events in revlog_events_by_nid.items():
        selected[nid]["anki_revlog_events"] = list(reversed(events))
        selected[nid]["anki_review_history"] = revlog_by_nid[nid]
    omitted = total_notes - len(parsed)
    if omitted:
        warnings.append(
            f"{omitted} of {total_notes} Anki notes omitted. Check empty fields or split "
            f"the deck into batches of up to {MAX_ROWS} new cards."
        )
    if omitted_events:
        warnings.append(f"{omitted_events} older reviews omitted. Up to 5000 reviews per note are retained.")
    if revlog_by_nid:
        warnings.append(f"Review history detected for {len(revlog_by_nid)} Anki notes.")
    return parsed, {
        "source_total": total_notes,
        "total_rows": total_notes,
        "truncated": bool(omitted or omitted_events or history_incomplete),
        "omitted_count": omitted,
        "omitted_rows": omitted,
        "match_only_count": sum(bool(row.get("_existing_match_only")) for _, row in parsed),
        "max_rows": MAX_ROWS,
        "revlog_cards_detected": len(revlog_by_nid),
        "revlog_omitted_count": omitted_events,
        "warnings": warnings,
    }


def _read_anki_notes(note_rows, existing_match, history_ids, selected, decks, warnings):
    from deeptutor.notes.anki_export import MAX_LUCERN_META, practice_metadata

    parsed: list[tuple[int, dict]] = []
    new_ids: set[str] = set()
    simplified = 0
    for idx, (nid, anki_guid_raw, flds, raw_tags) in enumerate(note_rows, 1):
        parts = str(flds or "").split("\x1f")
        front_raw = parts[0] if len(parts) >= 1 else ""
        back_raw = parts[1] if len(parts) >= 2 else ""
        meta_sync_key = ""
        meta = None
        extra_parts: list[str] = []
        for part in parts[2:]:
            stripped_part = part.strip()
            if stripped_part.startswith("{") and '"sync_key"' in stripped_part:
                try:
                    if len(stripped_part) > MAX_LUCERN_META:
                        continue
                    parsed_meta = json.loads(stripped_part)
                    if isinstance(parsed_meta, dict):
                        if "version" in parsed_meta:
                            candidate = practice_metadata(parsed_meta)
                            # Validate the type and the option/answer relationship too.
                            # A bad hidden field must not discard a usable front/back.
                            normalize_question(candidate)
                            meta = candidate
                            meta_sync_key = meta["sync_key"]
                        elif isinstance(parsed_meta.get("sync_key"), str) and not meta:
                            legacy_key = parsed_meta["sync_key"].strip()
                            if re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", legacy_key):
                                meta_sync_key = legacy_key
                except (ValueError, RecursionError):
                    pass
                continue
            extra_parts.append(part)
        extra_raw = "\n".join(extra_parts)

        tag_sync_key = ""
        tags: list[str] = []
        for tok in str(raw_tags or "").split():
            clean_tok = tok.strip()
            if not clean_tok:
                continue
            if clean_tok.lower().startswith("lucern::sk_"):
                if not tag_sync_key:
                    tag_sync_key = clean_tok[len("lucern::sk_") :].strip()
                continue
            if clean_tok.upper() == "TARN":
                continue
            if len(tags) < 20:
                tags.append(clean_tok)

        anki_guid = str(anki_guid_raw or "").strip()
        lucern_sync_key = meta_sync_key or tag_sync_key
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", lucern_sync_key):
            lucern_sync_key = ""
        nid_int = int(nid)
        if meta:
            question = meta["question"]
            correct_answer = meta["correct_answer"]
            explanation = meta["explanation"]
            q_type = meta["question_type"]
        elif _ANKI_CLOZE_RE.search(front_raw):
            answers = [m.group(1).strip() for m in _ANKI_CLOZE_RE.finditer(front_raw) if m.group(1).strip()]
            stem = _ANKI_CLOZE_RE.sub(
                lambda m: f"____({m.group(2).strip()})" if (m.group(2) and m.group(2).strip()) else "____",
                front_raw,
            )
            question = _anki_html_to_markdown(stem)
            correct_answer = _anki_html_to_markdown("; ".join(answers))
            explanation = _anki_html_to_markdown("\n".join(p for p in (back_raw, extra_raw) if p))
            q_type = "fill_blank"
        else:
            question = _anki_html_to_markdown(front_raw)
            back_md = _anki_html_to_markdown(back_raw)
            extra_md = _anki_html_to_markdown(extra_raw)
            from deeptutor.utils.latex.text_safe import collapse_display_math

            back_safe = collapse_display_math(back_md, allow_inline_demotion=False)
            if "\n" in back_safe:
                first_line, rest = back_safe.split("\n", 1)
                correct_answer = first_line.strip()
                explanation = "\n".join(p for p in (rest.strip(), extra_md) if p).strip()
            else:
                correct_answer = back_safe
                explanation = extra_md
            correct_answer = re.sub(r"^(?:Answer|答案)\s*[:：]\s*", "", correct_answer, flags=re.IGNORECASE).strip()
            q_type = "short_answer"

        if not question or not correct_answer:
            continue
        row_obj: dict = {
            "question": question[:MAX_CELL],
            "question_type": q_type,
            "correct_answer": correct_answer[:MAX_CELL],
            "explanation": explanation[:MAX_CELL],
            "tags": tags,
        }
        if meta:
            row_obj["options"] = meta["options"]
            row_obj["citation"] = meta["citation"]
            row_obj["source"] = meta["source"]
            row_obj["deck_path"] = meta["deck_path"]
        else:
            # A plain, two-field Anki Basic note already is a question/answer.
            # Warn when we had to flatten a richer note or a legacy Lucern export.
            if (
                len(parts) > 2
                or nid_int in decks
                or lucern_sync_key
                or anki_guid.startswith("lc_")
                or _ANKI_CLOZE_RE.search(front_raw)
                or "tarn-opts" in front_raw
            ):
                simplified += 1
            if nid_int in decks:
                row_obj["deck_path"] = decks[nid_int]
        if anki_guid:
            row_obj["anki_guid"] = anki_guid[:128]
        if lucern_sync_key:
            row_obj["lucern_sync_key"] = lucern_sync_key[:128]
        # A local match never takes a new-card slot, even at the front of the deck.
        # Without a store (standalone parser) keep overflow key candidates for
        # the existing commit-time lookup, without allowing them to create rows.
        try:
            normalized = normalize_question(row_obj)
        except (ValueError, TypeError):
            parsed.append((idx, row_obj))
            continue
        qid = normalized["question_id"]
        if existing_match and existing_match(normalized):
            row_obj["_existing_match_only"] = True
        elif qid not in new_ids and len(new_ids) >= MAX_ROWS:
            if existing_match or not (lucern_sync_key or anki_guid.startswith("lc_") or nid_int in history_ids):
                continue
            row_obj["_existing_match_only"] = True
        else:
            new_ids.add(qid)
        selected[nid_int] = row_obj
        parsed.append((idx, row_obj))
    if simplified:
        warnings.append(
            f"{simplified} Anki notes used simplified front/back import because structured "
            "Lucern metadata was missing or invalid. Check choices and sources."
        )
    return parsed


def _parse_apkg_rows(data: bytes) -> list[tuple[int, dict]]:
    rows, _meta = _parse_apkg_rows_with_meta(data)
    return rows


def _resolve_csv_delimiter(content: str, suffix: str) -> str:
    """Choose a CSV/TSV delimiter safely without letting csv.Sniffer break on RFC 4180 quotes (#3548)."""
    if suffix == ".tsv":
        return "\t"
    known_headers = {alias.lower() for group in ALIASES.values() for alias in group}
    best_delimiter = ","
    best_score = (-1, -1, -1)
    for delimiter in (",", ";", "\t"):
        sample_rows: list[list[str]] = []
        try:
            reader = csv.reader(
                io.StringIO(content, newline=""),
                delimiter=delimiter,
                quotechar='"',
                doublequote=True,
                skipinitialspace=(delimiter != "\t"),
            )
            for row in reader:
                if any(cell.strip() for cell in row):
                    sample_rows.append(row)
                if len(sample_rows) >= 5:
                    break
        except csv.Error:
            continue
        if not sample_rows:
            continue
        header_cols = len(sample_rows[0])
        if header_cols < 2:
            continue
        header_hits = sum(1 for cell in sample_rows[0] if cell.strip().lower() in known_headers)
        consistent = sum(1 for row in sample_rows[1:] if len(row) == header_cols)
        score = (header_hits, consistent, header_cols)
        if score > best_score:
            best_score = score
            best_delimiter = delimiter
    return best_delimiter


def _parse_rows_csv(content: str, suffix: str) -> list[list[str]]:
    delimiter = _resolve_csv_delimiter(content, suffix)
    rows: list[list[str]] = []
    for row in csv.reader(
        io.StringIO(content, newline=""),
        delimiter=delimiter,
        quotechar='"',
        doublequote=True,
        skipinitialspace=(delimiter != "\t"),
    ):
        if not rows and not any(cell.strip() for cell in row):
            continue
        if len(row) > MAX_COLUMNS:
            raise ValueError("Import at most 64 columns at a time")
        if any(_is_dangerous_formula_cell(val) for val in row):
            raise ValueError(
                "Replace spreadsheet formulas or dangerous formula prefixes (=, +, -, @) with plain values before importing"
            )
        rows.append(row)
        if len(rows) > MAX_ROWS + 1:
            raise ValueError("Import at most 500 questions at a time")
    return rows


def parse_rows(data: bytes, filename: str) -> list[tuple[int, dict]]:
    suffix = Path(filename).suffix.lower()
    max_limit = MAX_APKG_BYTES if suffix == ".apkg" else MAX_BYTES
    if not data or len(data) > max_limit:
        mb = max_limit // (1024 * 1024)
        raise ValueError(f"Choose a non-empty file up to {mb} MB")
    if suffix == ".apkg":
        return _parse_apkg_rows(data)
    if suffix == ".json":
        rows = json.loads(data.decode("utf-8-sig"))
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError("JSON must contain an array of question objects")
        if len(rows) > MAX_ROWS:
            raise ValueError("Import at most 500 questions at a time")
        return list(enumerate(rows, 1))
    if suffix in {".csv", ".tsv"}:
        try:
            content = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            content = data.decode("gb18030")
        try:
            rows = _parse_rows_csv(content, suffix)
        except csv.Error as exc:
            raise ValueError("Invalid CSV data or a cell exceeds the supported size") from exc
    elif suffix == ".xlsx":
        from openpyxl import load_workbook

        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 30 * 1024 * 1024:
                raise ValueError("The expanded workbook exceeds 30 MB")
            if len(archive.infolist()) > 2000:
                raise ValueError("The workbook contains too many parts")
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
        try:
            result = []
            for sheet in book.worksheets:
                if sheet.sheet_state != "visible":
                    continue
                if (sheet.max_column or 0) > MAX_COLUMNS:
                    raise ValueError("Import at most 64 columns at a time")
                headers = None
                for row_number, cells in enumerate(sheet.iter_rows(), 1):
                    values = [cell.value for cell in cells]
                    if not any(_cell(value) for value in values):
                        continue
                    if len(values) > MAX_COLUMNS:
                        raise ValueError("Import at most 64 columns at a time")
                    if any(
                        cell.data_type == "f" or _is_dangerous_formula_cell(cell.value)
                        for cell in cells
                    ):
                        raise ValueError(
                            "Replace spreadsheet formulas or dangerous formula prefixes (=, +, -, @) with plain values before importing"
                        )
                    if headers is None:
                        headers = _column_names(values)
                        continue
                    result.append((row_number, dict(zip(headers, values, strict=False))))
                    if len(result) > MAX_ROWS:
                        raise ValueError("Import at most 500 questions at a time")
            if not result:
                raise ValueError("The workbook has no visible question rows")
            return result
        finally:
            book.close()
    else:
        raise ValueError("Supported formats: .xlsx, .csv, .tsv, .json and .apkg")
    if not rows:
        raise ValueError("The file is empty")
    headers = _column_names(rows[0])
    if len(rows) > MAX_ROWS + 1:
        raise ValueError("Import at most 500 questions at a time")
    return [
        (n, dict(zip(headers, row, strict=False)))
        for n, row in enumerate(rows[1:], 2)
        if any(_cell(value) for value in row)
    ]


def _column_names(values):
    headers = [_cell(value).lower() for value in values]
    nonempty = [header for header in headers if header]
    if len(nonempty) != len(set(nonempty)):
        raise ValueError("Column names must be unique")
    return headers


def normalize_question(raw: dict) -> dict:
    row = {str(key).strip().lower(): value for key, value in raw.items()}
    fields = {key: next((row[a] for a in names if a in row), "") for key, names in ALIASES.items()}
    question, answer = _cell(fields["question"]), _cell(fields["correct_answer"])
    if not question or not answer:
        raise ValueError("Question and correct answer are required")
    options = fields["options"] or {}
    if isinstance(options, str):
        options = json.loads(options)
    if isinstance(options, list):
        options = {chr(65 + i): value for i, value in enumerate(options)}
    if not isinstance(options, dict) or len(options) > 10:
        raise ValueError("Options must contain at most 10 named choices")
    options = {
        str(key).strip().upper(): _cell(value) for key, value in options.items() if _cell(value)
    }
    for letter in "ABCDEFGHIJ":
        value = row.get(letter.lower(), row.get(f"选项{letter.lower()}", ""))
        if _cell(value):
            options[letter] = _cell(value)
    raw_type = _cell(fields["question_type"]).lower()
    kind = TYPES.get(raw_type) if raw_type else ("single_choice" if options else "short_answer")
    if kind is None:
        raise ValueError("Unknown question type")
    if kind == "true_false":
        truths = {"true", "正确", "对", "是", "t", "1", "yes", "y", "√", "✔"}
        falses = {"false", "错误", "错", "否", "f", "0", "no", "n", "×", "✘"}
        resolved = answer.strip()
        ans_upper = resolved.upper()
        # BUG-17: When options A/B (or 1/2) are provided on true_false questions (e.g. A="正确", B="错误"),
        # deterministically resolve option keys via their option text first.
        if options:
            if ans_upper in options and options[ans_upper].strip().lower() in truths | falses:
                resolved = options[ans_upper].strip()
            elif ans_upper in {"1", "2"}:
                alt_key = "A" if ans_upper == "1" else "B"
                if alt_key in options and options[alt_key].strip().lower() in truths | falses:
                    resolved = options[alt_key].strip()
        if resolved.lower() not in truths | falses:
            raise ValueError("A true/false answer must be true or false")
        options = {"T": "True", "F": "False"}
        answer = "T" if resolved.lower() in truths else "F"
    if kind in {"single_choice", "multi_choice"}:
        if len(options) < 2:
            raise ValueError("Choice questions need at least two options")
        if answer in options.values():
            answer = next(key for key, text in options.items() if text == answer)
        keys = [key.strip().upper() for key in re.split(r"[,;，；\s]+", answer) if key.strip()]
        if kind == "multi_choice" and len(keys) == 1 and keys[0] not in options:
            keys = list(keys[0])
        if (
            not keys
            or any(key not in options for key in keys)
            or (kind == "single_choice" and len(keys) != 1)
        ):
            raise ValueError("The answer must name existing option keys (multi-choice: A,C)")
        answer = ",".join(sorted(set(keys)))
    tags_value = fields["tags"]
    tags = tags_value if isinstance(tags_value, list) else re.split(r"[,;，；]", _cell(tags_value))
    tags = list(dict.fromkeys(_cell(tag) for tag in tags if _cell(tag)))
    if len(tags) > 20 or any(len(tag) > 100 for tag in tags):
        raise ValueError("Use at most 20 tags, each up to 100 characters")
    result = dict(
        question=question,
        question_type=kind,
        options=options,
        correct_answer=answer,
        explanation=_cell(fields["explanation"]),
        difficulty=_cell(fields["difficulty"]),
        user_answer=_cell(fields["user_answer"]),
        tags=tags,
    )
    identity = {
        key: result[key] for key in ("question", "question_type", "options", "correct_answer")
    }
    if "deck_path" in raw:
        from deeptutor.notes.anki_export import practice_deck_path

        path = practice_deck_path(raw["deck_path"])
        identity["deck_path"] = result["deck_path"] = path
        identity["note"] = raw.get("lucern_sync_key") or raw.get("anki_guid") or ""
        result["deck_name"] = "::".join(path)
        result["citation"] = _cell(raw.get("citation"))
        result["source"] = _cell(raw.get("source"))
    result["question_id"] = (
        "import:"
        + hashlib.sha256(
            json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
    )
    if isinstance(raw.get("anki_review_history"), dict):
        result["anki_review_history"] = dict(raw["anki_review_history"])
    if raw.get("anki_guid"):
        result["anki_guid"] = str(raw["anki_guid"]).strip()[:128]
    if raw.get("lucern_sync_key"):
        result["lucern_sync_key"] = str(raw["lucern_sync_key"]).strip()[:128]
    if isinstance(raw.get("anki_revlog_events"), list):
        result["anki_revlog_events"] = [dict(ev) for ev in raw["anki_revlog_events"] if isinstance(ev, dict)]
    if raw.get("_existing_match_only"):
        result["_existing_match_only"] = True
    return result


def preview(data: bytes, filename: str, *, existing_match=None) -> dict:
    questions, errors = [], []
    suffix = Path(filename).suffix.lower()
    apkg_meta: dict | None = None
    if suffix == ".apkg":
        if not data or len(data) > MAX_APKG_BYTES:
            mb = MAX_APKG_BYTES // (1024 * 1024)
            raise ValueError(f"Choose a non-empty file up to {mb} MB")
        raw_rows, apkg_meta = _parse_apkg_rows_with_meta(data, existing_match=existing_match)
    else:
        raw_rows = parse_rows(data, filename)
    for number, row in raw_rows:
        try:
            questions.append(normalize_question(row))
        except (ValueError, TypeError) as exc:
            errors.append({"row": number, "message": str(exc)})
    if not questions and not errors:
        raise ValueError("The file contains no questions")
    out: dict = {"questions": questions, "errors": errors}
    if apkg_meta is not None:
        out.update(apkg_meta)
    return out
