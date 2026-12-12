"""TARN Practice Exporter (Phase 2 · Batch 2.2).

Exports practice / mistake cards without extra third-party runtime dependencies:
1. Anki 2.1+ ``.apkg`` archive built via Python stdlib ``sqlite3`` + ``zipfile``
   with MathJax formula normalization, options A-D, explanations, KC tags, and
   source page provenance;
2. Optional ``AnkiConnect`` (``http://127.0.0.1:8765``) direct sync;
3. Clean Markdown & UTF-8 CSV exports;
4. Structured worksheet payload for frontend dual-section A4 print/PDF rendering.
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal
from urllib.parse import urlsplit
import urllib.request
import zipfile

from deeptutor.multi_user.learning_access import (
    assigned_reading_material_ids,
    notebook_entry_acl_sql,
    notebook_entry_material_sql,
)
from deeptutor.services.storage.sqlite_conn import open_sqlite

from .storage import _DUE_AT_SQL, _IS_UNSEEN_BANK_SQL
from .sync_identity import entry_sync_key

logger = logging.getLogger(__name__)

ExportFormat = Literal["apkg", "markdown", "csv", "worksheet_json"]
ExportScope = Literal["mistakes", "due", "all"]

_DISPLAY_MATH_RE = re.compile(r"\$\$([\s\S]+?)\$\$")
_INLINE_MATH_RE = re.compile(r"(?<!\$)\$(?!\$)([^$\n]+?)(?<!\$)\$(?!\$)")


def latex_to_anki_mathjax(text: str) -> str:
    """Convert Markdown ``$...$`` / ``$$...$$`` delimiters to Anki MathJax ``\\(...\\)`` / ``\\[...\\]``."""
    if not text:
        return ""
    step1 = _DISPLAY_MATH_RE.sub(lambda m: f"\\[{m.group(1).strip()}\\]", text)
    return _INLINE_MATH_RE.sub(lambda m: f"\\({m.group(1).strip()}\\)", step1)


def _html_card_text(value):
    from deeptutor.notes.anki_export import markdown_to_anki_html

    return markdown_to_anki_html(str(value or ""))


def _source_citation(row: dict[str, Any]) -> str:
    mat_title = str(row.get("material_title") or "").strip()
    sec_title = str(row.get("section_title") or "").strip()
    sec_id = str(row.get("section_id") or "").strip()
    clean_sec = re.sub(r"\s*\[bbox:[^\]]+\]", "", sec_title).strip()
    if not clean_sec and sec_id.isdigit():
        clean_sec = f"p.{sec_id}"
    if mat_title and clean_sec:
        return f"{mat_title} · {clean_sec}"
    return mat_title or clean_sec


def _imported_anki_sources(conn, rows):
    ids = [row["id"] for row in rows if row.get("origin_ref") == "practice-import"]
    if (
        not ids
        or not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_anki_sources'"
        ).fetchone()
    ):
        return {}
    return {
        row["entry_id"]: {
            "deck_path": row["deck_name"].split("::"),
            "citation": row["citation"],
            "source": row["source"],
            "lucern_sync_key": row["sync_key"],
        }
        for row in conn.execute(
            "SELECT * FROM practice_anki_sources WHERE entry_id IN (SELECT value FROM json_each(?))",
            (json.dumps(ids),),
        )
    }


def _export_kc_labels(conn, ids):
    if (
        not ids
        or not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cognitive_kcs'"
        ).fetchone()
    ):
        return {}
    from deeptutor.services.cognition.identity import scope_keys

    return dict(
        conn.execute(
            """SELECT kc_id, display_name FROM cognitive_kcs
           WHERE user_id=? AND workspace_id=? AND deleted_at IS NULL
             AND kc_id IN (SELECT value FROM json_each(?))""",
            (*scope_keys(None, None), json.dumps(list(ids))),
        )
    )


def load_export_rows(
    db_path: Path,
    *,
    scope: ExportScope = "mistakes",
    entry_ids: list[int] | None = None,
    material_id: str = "",
    kc_tag: str = "",
    grade_band: str = "",
    subject_id: str = "",
    module_id: str = "",
    misconception_code: str = "",
    limit: int = 200,
    allowed_material_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Query ``notebook_entries`` joined with ``practice_review_state`` for export."""
    if entry_ids == [] or not db_path.exists():
        return []
    now = time.time()
    capped = max(1, min(int(limit), 500))
    with open_sqlite(db_path, timeout=10) as conn:
        conn.row_factory = sqlite3.Row
        has_entries = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_entries:
            return []
        has_state = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
        ).fetchone()

        state_join = (
            "LEFT JOIN practice_review_state r ON r.entry_id = n.id"
            if has_state
            else "LEFT JOIN (SELECT NULL AS entry_id, NULL AS due_at, NULL AS review_count, "
                 "NULL AS suspended) r ON r.entry_id = n.id"
        )
        state_cols = (
            "COALESCE(r.is_mistake, CASE WHEN n.is_correct = 0 THEN 1 ELSE 0 END) AS is_mistake, "
            "COALESCE(r.lapses, 0) AS lapses"
            if has_state
            else "CASE WHEN n.is_correct = 0 THEN 1 ELSE 0 END AS is_mistake, 0 AS lapses"
        )

        from .learner_model import exclude_paper_fsrs_entry_sql
        from .taxonomy import PracticeScopeFilter, build_taxonomy_scope_sql

        clauses = [
            "(n.session_id IS NULL OR s.deleted_at IS NULL)",
            exclude_paper_fsrs_entry_sql(conn, alias="n"),
        ]
        allowed = (
            allowed_material_ids
            if allowed_material_ids is not None
            else assigned_reading_material_ids()
        )
        visible, grants = notebook_entry_acl_sql(allowed, alias="n", leading_and=False)
        if visible:
            clauses.append(visible)
        params: list[Any] = list(grants)
        if entry_ids:
            placeholders = ",".join("?" for _ in entry_ids)
            clauses.append(f"n.id IN ({placeholders})")
            params.extend(int(x) for x in entry_ids)
        elif scope == "mistakes":
            clauses.append(f"(NOT {_IS_UNSEEN_BANK_SQL})")
            if has_state:
                clauses.append(
                    "(COALESCE(r.is_mistake, 0) = 1 OR n.is_correct = 0) AND COALESCE(r.suspended, 0) = 0"
                )
            else:
                clauses.append("n.is_correct = 0")
        elif scope == "due":
            clauses.append(
                f"(NOT {_IS_UNSEEN_BANK_SQL}) AND {_DUE_AT_SQL} <= ? AND COALESCE(r.suspended, 0) = 0"
            )
            params.append(now)

        clean_mat = (material_id or "").strip()
        if clean_mat:
            clauses.append(f"(({notebook_entry_material_sql()}) = ? OR n.material_title = ?)")
            params.extend([clean_mat, clean_mat])
        clean_kc = (kc_tag or "").strip()
        if clean_kc:
            matching = [clean_kc]
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='kc_aliases'").fetchone():
                from deeptutor.services.cognition.identity import normalize_label, scope_keys

                matching.extend(
                    row[0]
                    for row in conn.execute(
                        """SELECT kc_id FROM kc_aliases WHERE user_id=? AND workspace_id=? AND alias_norm=?""",
                        (*scope_keys(None, None), normalize_label(clean_kc)),
                    )
                )
            clauses.append("n.knowledge_point_id IN (SELECT value FROM json_each(?))")
            params.append(json.dumps(matching))

        tax_scope = PracticeScopeFilter(
            grade_band=grade_band,
            subject_id=subject_id,
            module_id=module_id,
            misconception_code=misconception_code,
        )
        tax_sql, tax_params = build_taxonomy_scope_sql(
            conn, tax_scope, alias="n", leading_and=False
        )
        if tax_sql:
            clauses.append(tax_sql)
            params.extend(tax_params)

        sql = f"""
            SELECT n.*, {state_cols}
            FROM notebook_entries n LEFT JOIN sessions s ON s.id = n.session_id
            {state_join}
            WHERE {" AND ".join(clauses)}
            ORDER BY n.updated_at DESC, n.id DESC
            LIMIT ?
        """
        params.append(capped)
        raw_rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

        labels = _export_kc_labels(conn, {row["knowledge_point_id"] for row in raw_rows})
        anki_sources = _imported_anki_sources(conn, raw_rows)

    normalized: list[dict[str, Any]] = []
    for row in raw_rows:
        raw_opts = row.get("options") or row.get("options_json")
        opts: dict[str, str] = {}
        if isinstance(raw_opts, str) and raw_opts.strip():
            try:
                parsed = json.loads(raw_opts)
                if isinstance(parsed, dict):
                    opts = {str(k): str(v) for k, v in parsed.items()}
            except ValueError:
                opts = {}
        elif isinstance(raw_opts, dict):
            opts = {str(k): str(v) for k, v in raw_opts.items()}

        normalized.append(
            {
                "id": int(row["id"]),
                "sync_key": entry_sync_key(row),
                "source": str(row.get("source") or ""),
                "question": str(row.get("question") or "").strip(),
                "question_type": str(
                    row.get("question_type") or ("choice" if opts else "short_answer")
                ),
                "options": opts,
                "correct_answer": str(row.get("correct_answer") or "").strip(),
                "explanation": str(row.get("explanation") or "").strip(),
                "user_answer": str(row.get("user_answer") or "").strip(),
                "kc_tag": labels.get(row["knowledge_point_id"])
                or str(row.get("knowledge_point_id") or "").strip(),
                "citation": _source_citation(row),
                **anki_sources.get(row["id"], {}),
                "lapses": int(row.get("lapses") or 0),
                "is_mistake": bool(row.get("is_mistake")),
            }
        )
    return [r for r in normalized if r["question"]]


def list_export_filters(
    db_path: Path, *, allowed_material_ids: set[str] | None = None
) -> dict[str, Any]:
    """Return available textbooks/materials and knowledge-point tags for scoped export."""
    if not db_path.exists():
        return {"materials": [], "kcs": []}
    with open_sqlite(db_path, timeout=10) as conn:
        conn.row_factory = sqlite3.Row
        has_entries = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_entries:
            return {"materials": [], "kcs": []}
        allowed = (
            allowed_material_ids
            if allowed_material_ids is not None
            else assigned_reading_material_ids()
        )
        from .learner_model import exclude_paper_fsrs_entry_sql

        acl_sql, bindings = notebook_entry_acl_sql(allowed, alias="n")
        paper_guard = exclude_paper_fsrs_entry_sql(conn, alias="n")
        material = notebook_entry_material_sql()
        mat_rows = conn.execute(
            # The material expression and grant clauses use fixed columns and bind material IDs.
            f"""
            SELECT
                CASE WHEN ({material}) != '' THEN ({material}) ELSE TRIM(n.material_title) END AS mat_key,
                MAX(CASE WHEN TRIM(COALESCE(n.material_title, '')) != '' THEN TRIM(n.material_title) ELSE ({material}) END) AS title,
                COUNT(*) AS cnt
            FROM notebook_entries n
            LEFT JOIN sessions s ON s.id = n.session_id
            WHERE (({material}) != '' OR TRIM(COALESCE(n.material_title, '')) != '')
              AND (n.session_id IS NULL OR s.deleted_at IS NULL)
              AND {paper_guard}
              {acl_sql}
            GROUP BY mat_key
            ORDER BY cnt DESC, title ASC
            LIMIT 80
            """,  # nosec B608
            bindings,
        ).fetchall()
        kc_rows = conn.execute(
            # The material expression and grant clauses use fixed columns and bind material IDs.
            f"""
            SELECT TRIM(n.knowledge_point_id) AS tag, COUNT(*) AS cnt
            FROM notebook_entries n
            LEFT JOIN sessions s ON s.id = n.session_id
            WHERE TRIM(COALESCE(n.knowledge_point_id, '')) != ''
              AND (n.session_id IS NULL OR s.deleted_at IS NULL)
              AND {paper_guard}
              {acl_sql}
            GROUP BY tag
            ORDER BY cnt DESC, tag ASC
            LIMIT 120
            """,  # nosec B608
            bindings,
        ).fetchall()
        labels = _export_kc_labels(conn, [row["tag"] for row in kc_rows])
    return {
        "materials": [
            {"id": str(r["mat_key"]), "title": str(r["title"]), "count": int(r["cnt"])}
            for r in mat_rows
            if r["mat_key"]
        ],
        "kcs": [
            {"tag": labels.get(r["tag"]) or str(r["tag"]), "count": int(r["cnt"])}
            for r in kc_rows
            if r["tag"]
        ],
    }


def _stable_int_id(seed: str, bits: int = 46) -> int:
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    val = int.from_bytes(digest[:8], "big") & ((1 << bits) - 1)
    return max(1_000_000, val)


def build_apkg_bytes(rows: list[dict[str, Any]], *, deck_name: str = "Lucern · Spaced Review") -> bytes:
    """Build a valid Anki 2.1+ ``.apkg`` zip bundle using stdlib ``sqlite3`` + ``zipfile``."""
    from deeptutor.notes.anki_export import encode_practice_metadata, practice_deck_path

    deck_name = "::".join(practice_deck_path(deck_name or "Lucern · Spaced Review"))
    now_sec = int(time.time())
    deck_id = _stable_int_id(f"tarn-deck:{deck_name}")
    model_id = _stable_int_id("tarn-note-model-v1")

    note_model = {
        str(model_id): {
            "id": model_id,
            "name": "Lucern Study Card",
            "type": 0,
            "mod": now_sec,
            "usn": -1,
            "sortf": 0,
            "did": deck_id,
            "tmpls": [
                {
                    "name": "Card 1",
                    "ord": 0,
                    "qfmt": "<div class='tarn-q'>{{Front}}</div>",
                    "afmt": "{{FrontSide}}<hr id=answer><div class='tarn-a'>{{Back}}</div><div class='tarn-src'>{{Source}}</div>",
                    "bqfmt": "",
                    "bafmt": "",
                    "did": None,
                    "bfont": "",
                    "bsize": 0,
                }
            ],
            "flds": [
                {"name": name, "ord": idx, "sticky": False, "rtl": False, "font": "Arial", "size": 18, "media": []}
                for idx, name in enumerate(("Front", "Back", "Source", "LucernMeta"))
            ],
            "css": (
                ".card { font-family: system-ui, serif; font-size: 17px; line-height: 1.6; color: #1f2328; background: #fcfbf8; padding: 16px; }\n"
                ".tarn-opts { margin-top: 10px; font-size: 15px; }\n"
                ".tarn-src { margin-top: 12px; font-size: 12px; color: #6b7280; }"
            ),
            "latexPre": "",
            "latexPost": "",
            "latexsvg": False,
            "req": [[0, "all", [0]]],
            "tags": [],
            "vers": [],
        }
    }

    decks = {
        "1": {"id": 1, "mod": now_sec, "name": "Default", "usn": -1, "lrnToday": [0, 0], "revToday": [0, 0], "newToday": [0, 0], "timeToday": [0, 0], "collapsed": False, "browserCollapsed": False, "desc": "", "dyn": 0, "conf": 1, "extendNew": 0, "extendRev": 0},
        str(deck_id): {"id": deck_id, "mod": now_sec, "name": deck_name, "usn": -1, "lrnToday": [0, 0], "revToday": [0, 0], "newToday": [0, 0], "timeToday": [0, 0], "collapsed": False, "browserCollapsed": False, "desc": "Exported from Lucern", "dyn": 0, "conf": 1, "extendNew": 0, "extendRev": 0},
    }
    card_decks = []
    for row in rows:
        path = practice_deck_path(row.get("deck_path", row.get("deck_name", deck_name)))
        name = "::".join(path)
        did = _stable_int_id(f"tarn-deck:{name}")
        decks[str(did)] = {**decks[str(deck_id)], "id": did, "name": name}
        card_decks.append((did, path))
    dconf = {
        "1": {"id": 1, "mod": 0, "name": "Default", "usn": 0, "maxTaken": 60, "autoplay": True, "timer": 0, "replayq": True, "new": {"bury": False, "delays": [1, 10], "initialFactor": 2500, "ints": [1, 4, 0], "order": 1, "perDay": 20}, "rev": {"bury": False, "ease4": 1.3, "ivlFct": 1.0, "maxIvl": 36500, "perDay": 200, "hardFactor": 1.2}, "lapse": {"delays": [10], "leechAction": 1, "leechFails": 8, "minInt": 1, "mult": 0}}
    }
    conf = {"activeDecks": [deck_id], "curDeck": deck_id, "newSpread": 0, "collapseTime": 1200, "timeLim": 0, "estTimes": True, "dueCounts": True, "curModel": str(model_id), "nextPos": 1, "sortType": "noteFld", "sortBackwards": False, "addToCur": True}

    conn = sqlite3.connect(":memory:")
    try:
        conn.execute(
            "CREATE TABLE col (id integer primary key, crt integer not null, mod integer not null, scm integer not null, ver integer not null, dty integer not null, usn integer not null, ls integer not null, conf text not null, models text not null, decks text not null, dconf text not null, tags text not null)"
        )
        conn.execute(
            "CREATE TABLE notes (id integer primary key, guid text not null, mid integer not null, mod integer not null, usn integer not null, tags text not null, flds text not null, sfld integer not null, csum integer not null, flags integer not null, data text not null)"
        )
        conn.execute(
            "CREATE TABLE cards (id integer primary key, nid integer not null, did integer not null, ord integer not null, mod integer not null, usn integer not null, type integer not null, queue integer not null, due integer not null, ivl integer not null, factor integer not null, reps integer not null, lapses integer not null, left integer not null, odue integer not null, odid integer not null, flags integer not null, data text not null)"
        )
        conn.execute(
            "CREATE TABLE revlog (id integer primary key, cid integer not null, usn integer not null, ease integer not null, ivl integer not null, lastIvl integer not null, factor integer not null, time integer not null, type integer not null)"
        )
        conn.execute("CREATE TABLE graves (usn integer not null, oid integer not null, type integer not null)")

        conn.execute(
            "INSERT INTO col VALUES (1, ?, ?, ?, 11, 0, -1, 0, ?, ?, ?, ?, '{}')",
            (
                now_sec,
                now_sec * 1000,
                now_sec * 1000,
                json.dumps(conf),
                json.dumps(note_model),
                json.dumps(decks),
                json.dumps(dconf),
            ),
        )

        for idx, item in enumerate(rows, 1):
            card_deck_id, path = card_decks[idx - 1]
            sync_key = (
                item.get("lucern_sync_key")
                or item.get("sync_key")
                or entry_sync_key(
                    {
                        **item,
                        "origin_ref": item.get("origin_ref") or "::".join(path),
                    }
                )
            )
            lucern_meta = encode_practice_metadata(item, path, sync_key)
            front_parts = [_html_card_text(item["question"])]
            if item["options"]:
                opt_lines = [
                    f"<div><strong>{html.escape(k)}.</strong> {_html_card_text(v)}</div>"
                    for k, v in sorted(item["options"].items())
                ]
                front_parts.append(f"<div class='tarn-opts'>{''.join(opt_lines)}</div>")
            front_html = "".join(front_parts)

            back_parts = []
            if item["correct_answer"]:
                back_parts.append(f"<div><strong>Answer:</strong> {_html_card_text(item['correct_answer'])}</div>")
            if item["explanation"]:
                back_parts.append(f"<div style='margin-top:8px'>{_html_card_text(item['explanation'])}</div>")
            back_html = "".join(back_parts) or "—"
            src_html = html.escape(item["citation"]) if item["citation"] else ""

            flds = "\x1f".join((front_html, back_html, src_html, lucern_meta))
            note_id = now_sec * 1000 + idx * 2
            card_id = note_id + 1
            guid = "lc_" + sync_key[:16]
            csum = int(hashlib.sha1(front_html.encode("utf-8"), usedforsecurity=False).hexdigest()[:8], 16)
            clean_tag = re.sub(r"\s+", "_", item["kc_tag"]) if item["kc_tag"] else "Lucern"
            sk_tag = f"lucern::sk_{sync_key}"
            tag_str = f" {clean_tag} {sk_tag} "

            conn.execute(
                "INSERT INTO notes VALUES (?, ?, ?, ?, -1, ?, ?, ?, ?, 0, '')",
                (note_id, guid, model_id, now_sec, tag_str, flds, item["question"][:64], csum),
            )
            conn.execute(
                "INSERT INTO cards VALUES (?, ?, ?, 0, ?, -1, 0, 0, ?, 0, 0, 0, ?, 0, 0, 0, 0, '')",
                (card_id, note_id, card_deck_id, now_sec, idx, item["lapses"]),
            )
        conn.commit()
        anki_bytes = conn.serialize()
    finally:
        conn.close()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("collection.anki2", anki_bytes)
        zf.writestr("media", "{}")
    return buf.getvalue()


def build_markdown_export(rows: list[dict[str, Any]], *, title: str = "Lucern 错题与间隔复习汇编") -> str:
    lines = [f"# {title}", ""]
    for idx, item in enumerate(rows, 1):
        lines.append(f"## {idx}. {item['question']}")
        if item["options"]:
            lines.append("")
            for k, v in sorted(item["options"].items()):
                lines.append(f"- **{k}.** {v}")
        lines.append("")
        if item["citation"]:
            lines.append(f"- **出处**：{item['citation']}")
        if item["kc_tag"]:
            lines.append(f"- **考点标签**：`{item['kc_tag']}`")
        lines.append(f"- **标准答案**：{item['correct_answer'] or '—'}")
        if item["explanation"]:
            lines.append(f"- **解析**：{item['explanation']}")
        lines.append("")
    return "\n".join(lines)


def _neutralize_csv_cell(value: Any) -> Any:
    """BUG-19 + R7-LOW-01: Defense-in-depth neutralization against spreadsheet formula/CSV injection on export."""
    if not isinstance(value, str) or not value:
        return value
    if value[0] in {"=", "+", "-", "@", "\t", "\r"} or value.lstrip(" \t\r\n")[:1] in {"=", "+", "-", "@"}:
        return "'" + value
    return value


def build_csv_export(rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "question", "options", "correct_answer", "explanation", "kc_tag", "source"])
    for item in rows:
        opts_str = " | ".join(f"{k}. {v}" for k, v in sorted(item["options"].items()))
        writer.writerow(
            [
                _neutralize_csv_cell(item["id"]),
                _neutralize_csv_cell(item["question"]),
                _neutralize_csv_cell(opts_str),
                _neutralize_csv_cell(item["correct_answer"]),
                _neutralize_csv_cell(item["explanation"]),
                _neutralize_csv_cell(item["kc_tag"]),
                _neutralize_csv_cell(item["citation"]),
            ]
        )
    return buf.getvalue()


class _NoAnkiRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def push_to_anki_connect(
    rows: list[dict[str, Any]],
    *,
    deck_name: str = "Lucern::Spaced Review",
    endpoint: str = "http://127.0.0.1:8765",
) -> dict[str, Any]:
    """Push cards directly to a running local desktop Anki via AnkiConnect (127.0.0.1:8765)."""
    parsed = urlsplit(endpoint)
    allowed_ports = {8765}
    raw_extra_port = os.environ.get("DEEPTUTOR_ANKI_CONNECT_PORT", "").strip()
    if raw_extra_port.isdigit():
        allowed_ports.add(int(raw_extra_port))
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in allowed_ports
        or (parsed.path not in {"", "/"})
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "AnkiConnect endpoint must be http://127.0.0.1:8765 (or configured DEEPTUTOR_ANKI_CONNECT_PORT) with root path '/'."
        )
    safe_endpoint = f"http://{parsed.hostname}:{parsed.port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoAnkiRedirects())

    def _rpc(action: str, params: dict[str, Any] | None = None) -> Any:
        body = json.dumps({"action": action, "version": 6, "params": params or {}}).encode("utf-8")
        req = urllib.request.Request(
            safe_endpoint,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req, timeout=4.0) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if payload.get("error"):
            raise RuntimeError(str(payload["error"]))
        return payload.get("result")

    _rpc("createDeck", {"deck": deck_name})
    notes = []
    for item in rows:
        front = _html_card_text(item["question"])
        if item["options"]:
            opts = "".join(
                f"<div><strong>{html.escape(k)}.</strong> {_html_card_text(v)}</div>"
                for k, v in sorted(item["options"].items())
            )
            front = f"{front}<div style='margin-top:8px'>{opts}</div>"
        back = _html_card_text(item["correct_answer"] or "—")
        if item["explanation"]:
            back = f"<strong>{back}</strong><br><br>{_html_card_text(item['explanation'])}"
        if item["citation"]:
            back = f"{back}<br><small>{html.escape(item['citation'])}</small>"
        sync_key = str(item.get("sync_key") or entry_sync_key(item))
        tags = ["Lucern", f"lucern::sk_{sync_key}"]
        if item["kc_tag"]:
            tags.append(re.sub(r"\s+", "_", item["kc_tag"]))
        notes.append(
            {
                "deckName": deck_name,
                "modelName": "Basic",
                "fields": {"Front": front, "Back": back},
                "options": {"allowDuplicate": False},
                "tags": tags,
            }
        )
    added = _rpc("addNotes", {"notes": notes}) or []
    created_count = sum(1 for item in added if item is not None)
    return {
        "added": created_count,
        "pushed": created_count,
        "duplicates_or_skipped": max(0, len(notes) - created_count),
        "total": len(notes),
        "deck_name": deck_name,
    }


# ── R83-B1: A4 Blank Self-Test Worksheet & 8-Slide Journal Club PPT Outline ───


def build_blank_self_test_markdown(
    rows: list[dict[str, Any]],
    *,
    title: str = "",
    language: str = "zh",
) -> str:
    """0-Token A4 Blank Self-Test Markdown (Questions first, Answer Key strictly separated at end)."""
    zh = (language or "zh").lower().startswith("zh")
    resolved_title = (title or "").strip() or (
        "Lucern A4 空白自测卷（先作答，后对答案）" if zh else "Lucern A4 Blank Self-Test Worksheet"
    )
    lines: list[str] = [
        f"# {resolved_title}",
        "",
        f"> {'题量' if zh else 'Items'}: {len(rows)} · {'姓名 / 日期' if zh else 'Name / Date'}: ____________________",
        "",
        "## " + ("第一部分：空白自测题" if zh else "Part I: Blank Self-Test"),
        "",
    ]
    for idx, item in enumerate(rows, 1):
        cite = f" *({item['citation']})*" if item.get("citation") else ""
        lines.append(f"### {idx}. {item['question']}{cite}")
        if item.get("options"):
            lines.append("")
            for k, v in sorted(item["options"].items()):
                lines.append(f"- [ ] **{k}.** {v}")
        lines.extend(
            [
                "",
                "_" * 64,
                "",
                "_" * 64,
                "",
            ]
        )

    lines.extend(
        [
            "---",
            "",
            '<div style="page-break-before: always;"></div>',
            "",
            "## " + ("第二部分：参考答案与解析（附页）" if zh else "Part II: Answer Key & Explanations"),
            "",
        ]
    )
    for idx, item in enumerate(rows, 1):
        ans = item.get("correct_answer") or "—"
        exp = item.get("explanation") or ""
        lines.append(f"- **Q{idx}**: {ans}")
        if exp:
            lines.append(f"  - {exp}")
    return "\n".join(lines) + "\n"


def _katex_print_head_tags():
    from deeptutor.utils.latex.print_math import local_math_styles

    return local_math_styles()


def build_blank_self_test_html(
    rows: list[dict[str, Any]],
    *,
    title: str = "",
    language: str = "zh",
    worksheet_id: str = "",
    include_qr: bool = True,
) -> str:
    """Standalone printable A4 MathML worksheet with optional unobtrusive header QR & clean Q1..QN anchors."""
    from deeptutor.services.practice.pocket_server import generate_qr_svg

    zh = (language or "zh").lower().startswith("zh")
    resolved_title = (title or "").strip() or (
        "Lucern A4 空白自测卷" if zh else "Lucern A4 Blank Self-Test Worksheet"
    )
    entry_ids = [int(item.get("id") or 0) for item in rows if int(item.get("id") or 0) > 0]
    ws_seed = ",".join(str(eid) for eid in entry_ids) or f"ws-{len(rows)}"
    resolved_ws_id = (worksheet_id or "").strip() or (
        f"lws_{hashlib.sha256(ws_seed.encode('utf-8')).hexdigest()[:10]}"
    )
    qr_ids: list[int] = []
    # The scanner uses positions, so never shift an ID across a missing question.
    for item in rows[:40]:
        entry_id = int(item.get("id") or 0)
        if entry_id <= 0:
            break
        qr_ids.append(entry_id)
    truncated = len(qr_ids) < len(rows)
    qr_payload = {
        "v": 1,
        "kind": "lucern_worksheet",
        "ws": resolved_ws_id,
        "ids": qr_ids,
        "total": len(rows),
        "truncated": truncated,
    }
    qr_svg = (
        generate_qr_svg(json.dumps(qr_payload, separators=(",", ":")))
        if include_qr and qr_ids
        else ""
    )

    from deeptutor.utils.latex.print_math import printable_math

    q_blocks: list[str] = []
    a_blocks: list[str] = []
    failures: dict[int, set[str]] = {}
    for idx, item in enumerate(rows, 1):
        issues: set[str] = set()
        eid = int(item.get("id") or 0)
        opts_html = ""
        if item.get("options"):
            opt_items = "".join(
                f"<li><strong>{html.escape(k)}.</strong> {printable_math(v, failures=issues)}</li>"
                for k, v in sorted(item["options"].items())
            )
            opts_html = f"<ul class='opts'>{opt_items}</ul>"
        cite_html = f"<span class='cite'>{html.escape(item['citation'])}</span>" if item.get("citation") else ""
        scratch_lines = (
            "<div class='scratch'></div>"
            if item.get("options")
            else "<div class='scratch'></div><div class='scratch'></div><div class='scratch'></div>"
        )
        id_badge = f" <span class='q-id'>#{eid}</span>" if eid > 0 else ""
        anchor_tag = f"<span class='q-anchor' data-q-index='{idx}' data-entry-id='{eid}'>[#Q{idx}]</span>{id_badge}"
        q_blocks.append(
            f"<article class='q-card' data-entry-id='{eid}'>"
            f"<div class='q-head'>{anchor_tag} <strong>Q{idx}.</strong> {printable_math(item['question'], failures=issues)} {cite_html}</div>"
            f"{opts_html}<div class='answer-box'>{scratch_lines}</div>"
            f"</article>"
        )
        exp_html = (
            f"<div class='exp'>{printable_math(item['explanation'], failures=issues)}</div>"
            if item.get("explanation")
            else ""
        )
        a_blocks.append(
            f"<div class='a-row'><strong>Q{idx}:</strong> {printable_math(item.get('correct_answer') or '—', failures=issues)}{exp_html}</div>"
        )
        if issues:
            failures[idx] = issues

    notices = []
    if failures:
        numbers = ", ".join(f"Q{i}" for i in failures)
        missing = any("dependency" in reasons for reasons in failures.values())
        if zh:
            reason = "缺少公式渲染组件" if missing else "部分公式无法转换"
            notices.append(f"{reason}，以下题目或答案保留了原公式及定界符：{numbers}。")
        else:
            reason = (
                "Math renderer unavailable" if missing else "Some formulas could not be converted"
            )
            notices.append(
                f"{reason}. Original notation retained in questions or answers for {numbers}."
            )

    part1 = "第一部分：空白自测区" if zh else "Part I: Self-Test Questions"
    part2 = "第二部分：参考答案与解析" if zh else "Part II: Answer Key & Explanations"
    print_btn = "打印 / 另存 A4 PDF" if zh else "Print / Save A4 PDF"
    covered = f"Q1–Q{len(qr_ids)}"
    qr_caption = f"{'卷号' if zh else 'Sheet'} {resolved_ws_id} · {covered}"
    if include_qr and not qr_ids:
        notices.append(
            "题目缺少编号，未生成二维码。" if zh else "No QR code. Missing question IDs."
        )
    elif include_qr and truncated:
        notices.append(
            f"二维码映射已截断，仅覆盖 {covered}，共 {len(rows)} 题。"
            if zh
            else f"QR mapping truncated. Covers only {covered} of {len(rows)} questions."
        )
    notice_html = "".join(f'<p class="notice">{html.escape(msg)}</p>' for msg in notices)
    meta_line = (
        f"共 {len(rows)} 题 · 姓名：__________ · 日期：__________ · 得分：______"
        if zh
        else f"{len(rows)} items · Name: __________ · Date: __________ · Score: ______"
    )
    qr_block_html = (
        f'<div class="ws-qr" data-worksheet-qr="{html.escape(resolved_ws_id)}">'
        f"{qr_svg}"
        f'<span class="ws-qr-cap">{html.escape(qr_caption)}</span>'
        f"</div>"
        if include_qr and qr_svg
        else ""
    )
    return f"""<!DOCTYPE html>
<html lang="{'zh-CN' if zh else 'en'}">
<head>
<meta charset="utf-8" />
<title>{html.escape(resolved_title)}</title>
{_katex_print_head_tags()}
<style>
  @page {{ size: A4; margin: 18mm 16mm; }}
  body {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif; color: #111827; line-height: 1.6; margin: 0 auto; max-width: 210mm; padding: 20px; background: #fff; }}
  @media print {{ body {{ padding: 0; }} .no-print {{ display: none !important; }} }}
  .topbar {{ display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }}
  .ws-qr {{ display: flex; flex-direction: column; align-items: center; gap: 2px; border: 1px solid #d1d5db; border-radius: 6px; padding: 4px 6px; }}
  .ws-qr svg {{ width: 58px; height: 58px; display: block; }}
  .ws-qr-cap {{ font-size: 9px; color: #4b5563; font-family: ui-monospace, monospace; }}
  .q-anchor {{ display: inline-block; font-family: ui-monospace, monospace; font-size: 10.5px; font-weight: 700; padding: 1px 5px; border: 1px solid #9ca3af; border-radius: 4px; color: #374151; margin-right: 4px; }}
  .answer-box {{ border-left: 2px solid #e5e7eb; padding-left: 10px; margin-top: 6px; }}
  .print-btn {{ border: 1px solid #111827; background: #111827; color: #fff; border-radius: 8px; padding: 6px 14px; font-size: 12.5px; font-weight: 600; cursor: pointer; }}
  h1 {{ font-size: 20px; margin: 0 0 6px; }}
  h2 {{ font-size: 15px; border-bottom: 1.5px solid #111827; padding-bottom: 4px; margin: 20px 0 12px; break-after: avoid; }}
  .meta {{ font-size: 12px; color: #4b5563; margin-bottom: 16px; }}
  .notice {{ font-size: 13px; font-weight: bold; }}
  .math-fallback {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
  .q-card, math[display="block"] {{ break-inside: avoid; page-break-inside: avoid; }}
  .q-card {{ margin-bottom: 18px; }}
  .q-head {{ font-size: 13.5px; white-space: pre-wrap; }}
  .cite {{ font-size: 11px; color: #6b7280; margin-left: 6px; }}
  .opts {{ list-style: none; padding-left: 16px; margin: 6px 0 10px; font-size: 13px; }}
  .scratch {{ border-bottom: 1px dashed #9ca3af; height: 26px; margin-top: 4px; }}
  .answer-key {{ page-break-before: always; break-before: page; }}
  .a-row {{ font-size: 12.5px; margin-bottom: 10px; break-inside: avoid; }}
  .exp {{ color: #374151; font-size: 12px; margin-top: 2px; padding-left: 14px; white-space: pre-wrap; }}
</style>
</head>
<body data-worksheet-id="{html.escape(resolved_ws_id)}" data-entry-ids="{html.escape(ws_seed)}">
  <div class="topbar">
    <div>
      <h1>{html.escape(resolved_title)}</h1>
      <div class="meta">{html.escape(meta_line)}</div>
    </div>
    <div style="display:flex;align-items:center;gap:10px;">
      <button type="button" class="print-btn no-print" onclick="window.print()">{html.escape(print_btn)}</button>
      {qr_block_html}
    </div>
  </div>
  {notice_html}
  <h2>{html.escape(part1)}</h2>
  {''.join(q_blocks)}
  <section class="answer-key">
    <h2>{html.escape(part2)}</h2>
    {''.join(a_blocks)}
  </section>
</body>
</html>
"""
