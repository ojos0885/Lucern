"""Comprehensive tests for Lucern v1.3.2 Boost #5C:
1. 8GB thin-and-light laptop short-lived subprocess RSS isolation (SymPy + PDF batch),
   timeout process-tree hard kill, Windows EmptyWorkingSet / RSS high-water reclaim & diagnostics;
2. Deterministic Top-20 frequent mistakes A4 redo worksheet (lapses + recency + KC frequency,
   textbook/subject filters, <20 actual count, QR + worksheet_id return-grading round-trip);
3. Comprehensive export privacy sanitization (.apkg SQLite + media, markdown, csv,
   worksheet_json, blank self-test HTML/MD, notes/anki_export) with zero false positives on
   $10 prices & LaTeX formulas and lossless image occlusion intact;
4. /btw and /btw/stream pre-first-token transient 502/503/connection-reset single retry (0.6s
   backoff), mid-stream canvas preservation (no duplicate concat), and weak-model graceful
   degradation matrix obeying Iron Rule 4 (never downgrade reasoning_effort, mandatory >= medium).
"""

from __future__ import annotations

import asyncio
import base64
from contextlib import closing
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
from typing import Any
import zipfile

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest

from deeptutor.api.routers.btw import router as btw_router
from deeptutor.api.routers.practice.ecosystem_routes import router as practice_eco_router
from deeptutor.api.routers.practice.worksheet_routes import _grade_and_commit_worksheet_return
from deeptutor.core.pure_math_sandbox import (
    WindowsJobObject,
    _minimal_child_env,
    is_heavy_pure_math_workload,
    run_ephemeral_sympy_worker_async,
    run_pure_math_python_async,
)
from deeptutor.notes.anki_export import (
    deck_name as anki_note_deck_name,
    markdown_to_anki_html,
    note_tags as anki_note_tags,
    render_anki_export,
    scrub_export_privacy,
)
from deeptutor.runtime import memory_reclaim
from deeptutor.services.llm.exceptions import (
    LLMAPIError,
    LLMAuthenticationError,
    LLMProviderTransportError,
)
from deeptutor.services.llm.weak_model_degrade import (
    SCENE_COMPLEX_HTML_DIAGRAM,
    SCENE_MATRIX_SCAFFOLD,
    TIER_HIGH,
    TIER_LOCAL_SMALL,
    TIER_MID,
    enforce_reasoning_effort_invariant,
    reasoning_effort_rank,
    render_deterministic_static_svg_template,
    resolve_weak_model_degradation,
    simplify_matrix_scaffold_spec,
)
from deeptutor.services.practice.exporter import (
    TOP20_FREQUENT_PRESET,
    build_apkg_bytes,
    build_blank_self_test_html,
    build_blank_self_test_markdown,
    build_csv_export,
    build_markdown_export,
    build_top20_frequent_worksheet_export,
    list_export_filters,
    load_export_rows,
    sanitize_worksheet_export_rows,
)
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session import btw_service
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_minimal_multipage_pdf(path: Path, page_texts: list[str]) -> Path:
    """Create a valid multi-page PDF using pure stdlib bytes (no external PDF writer needed)."""
    objs: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objs.append(body)
        return len(objs)

    catalog_id = add_obj(b"")  # placeholder 1
    pages_id = add_obj(b"")  # placeholder 2
    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    page_ids: list[int] = []
    for text in page_texts:
        safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET\n".encode("latin-1")
        content_id = add_obj(
            f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"endstream"
        )
        pid = add_obj(
            (
                f"<< /Type /Page /Parent {pages_id} 0 R "
                f"/MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")
        )
        page_ids.append(pid)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objs[pages_id - 1] = (
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
    )
    objs[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for idx, body in enumerate(objs, 1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        (
            f"trailer\n<< /Size {len(objs) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    path.write_bytes(bytes(out))
    return path


def _make_png_data_url(width: int = 80, height: int = 60) -> str:
    im = Image.new("RGB", (width, height), (245, 248, 250))
    draw = ImageDraw.Draw(im)
    draw.rectangle((10, 10, 40, 35), fill=(37, 99, 235))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _parse_sse(raw_text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].strip())
        if data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events


# ---------------------------------------------------------------------------
# 1. 8GB Laptop Short-Lived Subprocess Isolation & RSS Reclamation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sympy_isolated_subprocess_safepath_job_object_and_timeout_kill() -> None:
    memory_reclaim.reset_memory_reclaim_diagnostics()

    child_env = _minimal_child_env()
    assert child_env.get("PYTHONSAFEPATH") == "1"
    assert child_env.get("PYTHONDONTWRITEBYTECODE") == "1"
    assert "OPENAI_API_KEY" not in child_env

    # Heavy SymPy workload detection vs tiny arithmetic
    sympy_code = (
        "import sympy as sp\n"
        "x = sp.Symbol('x')\n"
        "print(sp.integrate(x**3 + 2*x, x))\n"
    )
    light_code = "import math\nprint(int(math.sqrt(144)))\n"
    assert is_heavy_pure_math_workload(sympy_code) is True
    assert is_heavy_pure_math_workload(light_code) is False

    # Short light arithmetic below high-water stays fast in-process
    light_out = await memory_reclaim.run_sympy_with_memory_guard(
        light_code,
        high_water_mb=4096.0,
    )
    assert light_out.exit_code == 0
    assert light_out.mode == "builtin_pure_math_inprocess"
    assert light_out.stdout.strip() == "12"

    # Heavy SymPy automatically isolates in a short-lived worker subprocess
    sym_out = await memory_reclaim.run_sympy_with_memory_guard(
        sympy_code,
        timeout_s=15.0,
        high_water_mb=4096.0,
    )
    assert sym_out.exit_code == 0, sym_out.stderr or sym_out.error
    assert sym_out.mode == "builtin_pure_math_subprocess"
    assert "x**4/4 + x**2" in sym_out.stdout
    assert sym_out.child_peak_rss_bytes > 0
    if sys.platform == "win32":
        assert sym_out.job_object_used is True

    # Timeout infinite loop MUST be hard-killed promptly with exit_code=124
    t0 = time.monotonic()
    timeout_out = await run_ephemeral_sympy_worker_async(
        "while True:\n    pass\n",
        timeout_s=0.8,
    )
    elapsed = time.monotonic() - t0
    assert timeout_out.timed_out is True
    assert timeout_out.exit_code == 124
    assert elapsed < 6.0

    # Also verify timeout tracked through memory_guard diagnostics
    guarded_timeout = await memory_reclaim.run_sympy_with_memory_guard(
        "while True:\n    pass\n",
        timeout_s=0.7,
        force_subprocess=True,
    )
    assert guarded_timeout.timed_out is True
    diag = memory_reclaim.get_memory_reclaim_diagnostics()
    assert diag["inprocess_fast_runs"] >= 1
    assert diag["isolated_worker_sympy_runs"] >= 2
    assert diag["isolated_worker_timeouts"] >= 1
    assert diag["isolated_worker_peak_rss_bytes"] > 0


@pytest.mark.asyncio
async def test_pdf_batch_isolated_subprocess_and_rss_high_water_reclaim(tmp_path: Path) -> None:
    memory_reclaim.reset_memory_reclaim_diagnostics()

    pdf_path = _make_minimal_multipage_pdf(
        tmp_path / "textbook_sample.pdf",
        [
            "Chapter 1 Mean Value Theorem",
            "Chapter 2 Eigenvalues and Diagonalization",
            "Chapter 3 Central Limit Theorem",
        ],
    )

    # Multi-batch isolated extraction spawns fresh short-lived child workers per batch
    res = await memory_reclaim.extract_pdf_pages_isolated_async(
        pdf_path,
        batch_size=2,
        timeout_s=20.0,
        force_subprocess=True,
    )
    assert res["mode"] == "ephemeral_subprocess"
    assert res["page_count"] == 3
    assert res["batches"] == 2
    assert len(res["worker_pids"]) == 2
    assert all(pid != os.getpid() for pid in res["worker_pids"])
    assert res["child_peak_rss_bytes"] > 0
    assert "Mean Value Theorem" in res["pages"][1]
    assert "Eigenvalues" in res["pages"][2]
    assert "Central Limit Theorem" in res["pages"][3]

    # Empty page list and missing file edge cases
    empty_res = await memory_reclaim.extract_pdf_pages_isolated_async(
        pdf_path, page_numbers=[], force_subprocess=True
    )
    assert empty_res["pages"] == {}
    with pytest.raises(FileNotFoundError):
        await memory_reclaim.extract_pdf_pages_isolated_async(tmp_path / "nonexistent.pdf")

    # RSS high-water trigger below threshold -> noop
    no_trigger = memory_reclaim.check_rss_high_water_and_reclaim(
        high_water_mb=1024.0,
        rss_bytes_override=128 * 1024 * 1024,
    )
    assert no_trigger["triggered"] is False
    assert no_trigger["strategy"] == "noop"

    # RSS high-water trigger above threshold -> aggressive GC + OS trim (Windows EmptyWorkingSet)
    junk = [bytearray(256 * 1024) for _ in range(40)]  # ~10 MB transient buffer
    del junk
    triggered = memory_reclaim.check_rss_high_water_and_reclaim(
        high_water_mb=64.0,
        rss_bytes_override=512 * 1024 * 1024,
    )
    assert triggered["triggered"] is True
    assert triggered["os_trimmed"] is True
    assert triggered["rss_after_bytes"] > 0
    if os.name == "nt":
        assert triggered["strategy"] in {"empty_working_set", "set_working_set_size"}

    diag = memory_reclaim.get_memory_reclaim_diagnostics(high_water_mb=512.0)
    assert diag["rss_bytes"] > 0
    assert diag["high_water_triggers"] >= 1
    assert diag["isolated_worker_pdf_runs"] >= 2
    if os.name == "nt":
        assert diag["empty_working_set_calls"] >= 1

    # High RSS pressure automatically forces ephemeral worker routing even for tiny code
    use_sub, reason = memory_reclaim.should_use_ephemeral_worker(
        "sympy",
        code="print(1 + 1)",
        rss_bytes=600 * 1024 * 1024,
        high_water_mb=512.0,
    )
    assert use_sub is True
    assert reason == "rss_high_water"


# ---------------------------------------------------------------------------
# 2. Top-20 Frequent Mistakes A4 Redo Worksheet & Return-Grading Compatibility
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_top20_frequent_mistakes_deterministic_ranking_a4_html_and_return_grade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "top20.db"
    store = SQLiteSessionStore(db_path)
    pstore = PracticeStore(db_path)
    fixed_now = 1_750_000_000.0

    entries: list[dict[str, Any]] = []
    # Seed 25 active mistakes across 2 textbooks / 2 subjects
    for idx in range(1, 26):
        is_calc = idx <= 19
        kc = "u_calc.u02.chain_rule" if idx in {1, 2, 3, 4, 5} else (
            f"u_calc.u03.t{idx}" if is_calc else f"u_linalg.u01.t{idx}"
        )
        entries.append(
            {
                "origin_type": "external_import",
                "origin_ref": "calc_book" if is_calc else "linalg_book",
                "question_id": f"q_freq_{idx:02d}",
                "question": f"Mistake #{idx}: Compute $\\frac{{d}}{{dx}}(x^{{{idx % 5 + 2}}})$ (cost $10).",
                "question_type": "short_answer",
                "correct_answer": f"{idx % 5 + 2}*x**{idx % 5 + 1}",
                "explanation": f"Apply power rule for item {idx}.",
                "is_correct": False,
                "result": "wrong",
                "source": "practice",
                "material_id": "mat_calc_01" if is_calc else "mat_linalg_02",
                "material_title": "Calculus Vol.1" if is_calc else "Linear Algebra",
                "section_id": str(idx),
                "section_title": f"p.{idx}",
                "knowledge_point_id": kc,
            }
        )
    # Add 3 mastered non-mistake cards & 2 suspended mistake cards
    for idx in range(26, 29):
        entries.append(
            {
                "origin_type": "external_import",
                "origin_ref": "calc_book",
                "question_id": f"q_mastered_{idx}",
                "question": f"Mastered card #{idx}",
                "correct_answer": "1",
                "is_correct": True,
                "result": "correct",
                "source": "practice",
                "material_id": "mat_calc_01",
                "knowledge_point_id": "u_calc.u01.basics",
            }
        )
    for idx in range(29, 31):
        entries.append(
            {
                "origin_type": "external_import",
                "origin_ref": "calc_book",
                "question_id": f"q_suspended_{idx}",
                "question": f"Suspended mistake #{idx}",
                "correct_answer": "0",
                "is_correct": False,
                "result": "wrong",
                "source": "practice",
                "material_id": "mat_calc_01",
                "knowledge_point_id": "u_calc.u02.chain_rule",
            }
        )

    await store.upsert_notebook_entries(None, entries)
    with pstore.connect() as conn:
        id_by_qid = {
            r["question_id"]: int(r["id"])
            for r in conn.execute("SELECT id, question_id FROM notebook_entries").fetchall()
        }
        # Set explicit lapses & timestamps:
        # - q_freq_05: highest lapses (9) + recent wrong + clustered KC -> MUST be #1
        # - q_freq_03: high lapses (7) + very recent -> MUST be #2
        # - q_freq_20..25 (linalg): 6 cards with lapses 6,5,4,3,2,1
        # - q_freq_15..19: 0 lapses and very old -> MUST fall outside Top 20!
        for idx in range(1, 26):
            qid = f"q_freq_{idx:02d}"
            eid = id_by_qid[qid]
            if idx == 5:
                lapses, last_rev = 9, fixed_now - 3600
            elif idx == 3:
                lapses, last_rev = 7, fixed_now - 7200
            elif idx >= 20:
                lapses, last_rev = 26 - idx, fixed_now - 86400 * 2
            elif idx >= 15:
                lapses, last_rev = 0, fixed_now - 86400 * 120
            else:
                lapses, last_rev = max(1, 6 - (idx % 5)), fixed_now - 86400 * idx
            conn.execute(
                """INSERT INTO practice_review_state
                   (entry_id, is_mistake, first_wrong_at, due_at, lapses, review_count, last_review_at, suspended)
                   VALUES (?, 1, ?, ?, ?, ?, ?, 0)
                   ON CONFLICT(entry_id) DO UPDATE SET
                     is_mistake=1, lapses=excluded.lapses, last_review_at=excluded.last_review_at, suspended=0""",
                (eid, fixed_now - 86400 * 30, fixed_now, lapses, lapses + 1, last_rev),
            )
            conn.execute(
                "UPDATE notebook_entries SET updated_at=? WHERE id=?",
                (last_rev, eid),
            )
            if idx in {5, 3}:
                conn.execute(
                    """INSERT INTO practice_review_events
                       (request_id, entry_id, rating, answer, reviewed_at, outcome_json)
                       VALUES (?, ?, 'again', 'wrong', ?, '{}')""",
                    (f"ev_{qid}_1", eid, fixed_now - 1800),
                )
        for idx in range(29, 31):
            eid = id_by_qid[f"q_suspended_{idx}"]
            conn.execute(
                """INSERT INTO practice_review_state
                   (entry_id, is_mistake, first_wrong_at, due_at, lapses, review_count, suspended)
                   VALUES (?, 1, ?, ?, 50, 50, 1)
                   ON CONFLICT(entry_id) DO UPDATE SET lapses=50, suspended=1""",
                (eid, fixed_now, fixed_now),
            )
        conn.commit()

    # Deterministic Top 20 selection across repeated calls
    run1 = load_export_rows(db_path, preset=TOP20_FREQUENT_PRESET, now_ts=fixed_now)
    run2 = load_export_rows(db_path, preset=TOP20_FREQUENT_PRESET, now_ts=fixed_now)
    assert len(run1) == 20
    assert [r["id"] for r in run1] == [r["id"] for r in run2]
    assert run1[0]["id"] == id_by_qid["q_freq_05"]
    assert run1[1]["id"] == id_by_qid["q_freq_03"]
    # Mastered & suspended cards excluded; weakest old 0-lapse cards excluded
    top20_ids = {r["id"] for r in run1}
    assert id_by_qid["q_mastered_26"] not in top20_ids
    assert id_by_qid["q_suspended_29"] not in top20_ids
    assert id_by_qid["q_freq_19"] not in top20_ids

    # Material / subject filter with < 20 mistakes returns ALL matching + explicit actual_count
    pkg_linalg = build_top20_frequent_worksheet_export(
        db_path,
        material_id="mat_linalg_02",
        language="zh",
        now_ts=fixed_now,
    )
    assert pkg_linalg["preset"] == "top20_frequent"
    assert pkg_linalg["requested_limit"] == 20
    assert pkg_linalg["actual_count"] == 6
    assert pkg_linalg["total"] == 6
    assert pkg_linalg["worksheet_id"].startswith("lws_")

    # Printable A4 HTML contains @page A4, anchors, blank area, separate answer key, QR & worksheet_id
    a4_html = pkg_linalg["html"]
    assert "@page { size: A4;" in a4_html
    assert f'data-worksheet-id="{pkg_linalg["worksheet_id"]}"' in a4_html
    assert f'data-worksheet-qr="{pkg_linalg["worksheet_id"]}"' in a4_html
    assert "<svg" in a4_html
    assert "[#Q1]" in a4_html
    assert "class='answer-box'" in a4_html
    assert '<section class="answer-key">' in a4_html
    assert "page-break-before: always" in a4_html
    assert "$10" in a4_html

    # Filters expose mistake_count & total_count for frontend empty-bank pre-disable
    filters = list_export_filters(db_path)
    assert filters["mistake_count"] == 25
    assert filters["total_count"] == 30

    # Round-trip compatibility with worksheet_routes._grade_and_commit_worksheet_return
    first_item = pkg_linalg["items"][0]
    grade_res = _grade_and_commit_worksheet_return(
        db_path,
        worksheet_id=pkg_linalg["worksheet_id"],
        items=[{"entry_id": first_item["id"], "transcribed_answer": first_item["correct_answer"]}],
        timezone="UTC",
        language="zh",
        owner_id="local",
        workspace_id="default",
    )
    assert grade_res["worksheet_id"] == pkg_linalg["worksheet_id"]
    assert grade_res["graded_count"] == 1
    assert grade_res["correct_count"] == 1

    # API route test (/export and /export/blank-self-test with preset="top20_frequent")
    monkeypatch.setattr(
        "deeptutor.api.routers.practice.ecosystem_routes.get_sqlite_session_store",
        lambda: store,
    )
    app = FastAPI()
    app.include_router(practice_eco_router, prefix="/api/question-notebook/practice")
    client = TestClient(app)

    resp_json = client.post(
        "/api/question-notebook/practice/export",
        json={"format": "worksheet_json", "preset": "top20_frequent"},
    )
    assert resp_json.status_code == 200
    body = resp_json.json()
    assert body["total"] == 20
    assert body["actual_count"] == 20
    assert body["preset"] == "top20_frequent"
    assert body["worksheet_id"].startswith("lws_")

    resp_html = client.post(
        "/api/question-notebook/practice/export/blank-self-test",
        json={
            "format": "html",
            "preset": "top20_frequent",
            "material_id": "mat_linalg_02",
            "language": "zh",
        },
    )
    assert resp_html.status_code == 200
    assert resp_html.headers["x-lucern-preset"] == "top20_frequent"
    assert resp_html.headers["x-lucern-item-count"] == "6"
    assert resp_html.headers["x-lucern-worksheet-id"].startswith("lws_")
    assert 'data-worksheet-qr="' in resp_html.text


# ---------------------------------------------------------------------------
# 3. .apkg & Full Export Privacy Sanitization (Zero PII/Secret Leaks + Intact Math)
# ---------------------------------------------------------------------------


def test_apkg_and_all_export_channels_scrub_pii_secrets_while_preserving_math_and_occlusion(
    tmp_path: Path,
) -> None:
    png_url = _make_png_data_url()
    leaks = [
        "alice_secret_user",
        "bob_private_user",
        "carol_hidden_user",
        "alice.student@university.edu",
        "bob@school.org",
        "owner_secret_9912",
        "usr_hidden_4455",
        "acct_private_7788",
        "chen_hidden_acct",
        "127.0.0.1",
        "tok_loopback_999",
        "pocketsid12345",
        "sk-proj-AbCdEfGhIjKlMnOpQrStUvWxYz123456",
        "eyJhbGciOiJIUzI1NiJ9",
        "Bearer eyJhbGci",
    ]

    rows: list[dict[str, Any]] = [
        {
            "id": 501,
            "owner_id": "acct_private_7788",
            "username": "chen_hidden_acct",
            "email": "alice.student@university.edu",
            "question": (
                r"A book costs $10 and a pen costs $5. Solve $x^2 - 4 = 0$ and "
                r"$$\int_0^1 x^2\,dx = \frac{1}{3}$$. "
                r"Path C:\Users\alice_secret_user\Desktop\exam.pdf and C:\Users\alice_secret_user "
                "from alice.student@university.edu owner_id=owner_secret_9912 "
                "http://127.0.0.1:8001/api/session?token=tok_loopback_999 "
                "key sk-proj-AbCdEfGhIjKlMnOpQrStUvWxYz123456 "
                "auth Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyMSJ9.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c "
                f"![C:\\Users\\alice_secret_user\\plot.png]({png_url})"
            ),
            "question_type": "single_choice",
            "options": {
                "A": "x = 2 (contact mailto:bob@school.org, user_id=usr_hidden_4455)",
                "B": "Price $10 with /Users/bob_private_user/hw.tex and /Users/bob_private_user",
            },
            "correct_answer": "$x = \\pm 2$ (cost $10, see /home/carol_hidden_user/ans.pdf)",
            "explanation": (
                "By chen_hidden_acct via http://localhost:8765/?tarn_pocket_sid=pocketsid12345 "
                "and /home/carol_hidden_user"
            ),
            "user_answer": "owner_id=owner_secret_9912 sk-proj-AbCdEfGhIjKlMnOpQrStUvWxYz123456",
            "citation": r"C:\Users\alice_secret_user\Docs\calc.pdf · alice.student@university.edu",
            "kc_tag": "calc.integral alice.student@university.edu",
            "source": "/Users/bob_private_user/source.pdf",
            "origin_ref": "/home/carol_hidden_user/ref",
            "material_title": r"C:\Users\alice_secret_user\textbook.pdf",
            "section_title": "p.7 owner_secret_9912",
            "deck_name": "Lucern::alice.student@university.edu::C:\\Users\\alice_secret_user\\Deck",
            "lapses": 2,
            "is_mistake": True,
        },
        {
            "id": 502,
            "question": "Recall masked anatomy label ($E = mc^2$, $10)",
            "question_type": "image_occlusion",
            "options": {},
            "correct_answer": "Region A",
            "explanation": "Owned by usr_hidden_4455 at alice.student@university.edu",
            "citation": "Atlas · p.12",
            "kc_tag": "bio.anatomy",
            "lapses": 1,
            "is_mistake": True,
            "occlusion": {
                "image_data_url": png_url,
                "mode": "hide_all_guess_one",
                "active_box_id": "b1",
                "boxes": [
                    {
                        "id": "b1",
                        "x0": 0.1,
                        "y0": 0.1,
                        "x1": 0.5,
                        "y1": 0.5,
                        "label": "Region A (alice.student@university.edu)",
                    }
                ],
            },
        },
    ]

    # 1. .apkg archive: unpack SQLite & inspect EVERY table + media map + zip filenames
    apkg = build_apkg_bytes(
        rows,
        deck_name="Lucern::alice.student@university.edu::sk-proj-AbCdEfGhIjKlMnOpQrStUvWxYz123456",
    )
    with zipfile.ZipFile(io.BytesIO(apkg), "r") as zf:
        names = zf.namelist()
        media_raw = zf.read("media").decode("utf-8")
        media_map = json.loads(media_raw)
        assert len(media_map) >= 3  # inline PNG + front/back occlusion PNGs preserved!
        for fname in media_map.values():
            assert re.fullmatch(r"lucern_[a-z]+_[0-9a-f]{16}\.(?:png|jpg|webp|svg)", fname)
        anki_bytes = zf.read("collection.anki2")

    anki_file = tmp_path / "privacy_audit.anki2"
    anki_file.write_bytes(anki_bytes)
    with sqlite3.connect(anki_file) as conn:
        col_dump = json.dumps(conn.execute("SELECT * FROM col").fetchall(), ensure_ascii=False)
        notes_rows = conn.execute("SELECT guid, tags, flds, sfld FROM notes").fetchall()
        notes_dump = "\n".join(
            f"{guid}\n{tags}\n{flds}\n{sfld}" for guid, tags, flds, sfld in notes_rows
        )
        cards_dump = json.dumps(conn.execute("SELECT * FROM cards").fetchall(), ensure_ascii=False)
        all_anki_text = "\n".join(names) + "\n" + media_raw + "\n" + col_dump + "\n" + notes_dump + "\n" + cards_dump

    for forbidden in leaks:
        assert forbidden not in all_anki_text, f"Privacy leak {forbidden!r} found in .apkg SQLite/media!"
    # Math & prices intact in .apkg
    assert "$10" in notes_dump and "$5" in notes_dump
    assert r"\(x^2 - 4 = 0\)" in notes_dump
    assert r"\[\int_0^1 x^2\,dx = \frac{1}{3}\]" in notes_dump
    assert r"\(E = mc^2\)" in notes_dump

    # 2. Markdown, CSV, Worksheet JSON, Blank Self-Test HTML & Markdown
    md = build_markdown_export(rows, title="Deck alice.student@university.edu sk-proj-AbCdEfGhIjKlMnOpQrStUvWxYz123456")
    csv_out = build_csv_export(rows)
    ws_json = json.dumps(sanitize_worksheet_export_rows(rows), ensure_ascii=False)
    blank_html = build_blank_self_test_html(
        rows, title="Sheet alice.student@university.edu", language="en", include_qr=True
    )
    blank_md = build_blank_self_test_markdown(
        rows, title="Sheet owner_id=owner_secret_9912", language="en"
    )

    for label, payload in (
        ("markdown", md),
        ("csv", csv_out),
        ("worksheet_json", ws_json),
        ("blank_html", blank_html),
        ("blank_md", blank_md),
    ):
        for forbidden in leaks:
            assert forbidden not in payload, f"Privacy leak {forbidden!r} found in {label}!"
        assert "$10" in payload, f"Price $10 damaged in {label}!"

    assert "owner_id" not in json.loads(ws_json)[0]
    assert "email" not in json.loads(ws_json)[0]
    assert "username" not in json.loads(ws_json)[0]

    # 3. notes/anki_export.py TSV channel
    tsv = render_anki_export(
        [
            {
                "front": "Cost $10, solve $x^2=9$, contact alice.student@university.edu key sk-proj-AbCdEfGhIjKlMnOpQrStUvWxYz123456",
                "back": r"From C:\Users\alice_secret_user\hw.pdf and http://127.0.0.1:8001/?token=tok_loopback_999",
                "page_title": "Calculus alice.student@university.edu",
                "card_id": "flash:1",
                "owner_id": "acct_private_7788",
            }
        ]
    )
    for forbidden in (
        "alice.student@university.edu",
        "sk-proj-AbCdEfGhIjKlMnOpQrStUvWxYz123456",
        "alice_secret_user",
        "127.0.0.1",
        "tok_loopback_999",
    ):
        assert forbidden not in tsv
    assert "$10" in tsv
    assert r"\(x^2=9\)" in tsv
    assert "alice.student" not in anki_note_deck_name("Notes alice.student@university.edu")
    assert "alice" not in anki_note_tags("Notes alice.student@university.edu")
    assert scrub_export_privacy("Price $10 and $x^2 + y^2 = 1$") == "Price $10 and $x^2 + y^2 = 1$"
    assert r"\(x^2 + y^2 = 1\)" in markdown_to_anki_html("Price $10 and $x^2 + y^2 = 1$")


# ---------------------------------------------------------------------------
# 4. /btw & /btw/stream Transient 502 Retry + Weak Model Degradation Matrix
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_btw_and_stream_retry_once_on_transient_502_and_preserve_canvas_midstream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleep_delays: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleep_delays.append(delay)

    monkeypatch.setattr(btw_service.asyncio, "sleep", fake_sleep)

    # Case A: Normal /btw fails once with HTTP 502 -> retries once (0.6s) -> succeeds!
    attempts_btw = 0

    async def flaky_502_complete(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
        nonlocal attempts_btw
        attempts_btw += 1
        assert kwargs.get("max_retries") == 0
        if attempts_btw == 1:
            raise LLMAPIError("Bad Gateway", status_code=502, provider="openai")
        return "导数衡量函数在某一点的瞬时变化率，公式为 $f'(x)$。"

    monkeypatch.setattr(btw_service, "complete", flaky_502_complete)
    res_ok = await btw_service.answer_btw_question(question="导数的直觉？", language="zh")
    assert res_ok["status"] == "ok"
    assert attempts_btw == 2
    assert sleep_delays == [pytest.approx(0.6)]
    assert "瞬时变化率" in res_ok["answer"]

    # Case B: Non-retryable 401 -> ZERO retries
    sleep_delays.clear()
    attempts_401 = 0

    async def auth_fail_complete(*args: Any, **kwargs: Any) -> str:
        nonlocal attempts_401
        attempts_401 += 1
        raise LLMAuthenticationError("Invalid API key")

    monkeypatch.setattr(btw_service, "complete", auth_fail_complete)
    res_401 = await btw_service.answer_btw_question(question="什么是极限？", language="zh")
    assert res_401["status"] == "error"
    assert attempts_401 == 1
    assert sleep_delays == []

    # Case C: Persistent 502 -> bounded to max_retries=1 (exactly 2 attempts total)
    sleep_delays.clear()
    attempts_double_502 = 0

    async def always_502_complete(*args: Any, **kwargs: Any) -> str:
        nonlocal attempts_double_502
        attempts_double_502 += 1
        raise LLMAPIError("Bad Gateway", status_code=502)

    monkeypatch.setattr(btw_service, "complete", always_502_complete)
    res_fail = await btw_service.answer_btw_question(question="什么是连续？", language="zh")
    assert res_fail["status"] == "error"
    assert attempts_double_502 == 2
    assert sleep_delays == [pytest.approx(0.6)]

    # Case D: /btw/stream pre-first-token 503/502 -> retries once (0.6s) and succeeds cleanly
    sleep_delays.clear()
    stream_attempts = 0

    async def flaky_502_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        nonlocal stream_attempts
        stream_attempts += 1
        if stream_attempts == 1:
            if False:
                yield ""
            raise LLMAPIError("Bad Gateway", status_code=502)
        yield "夹逼准则把目标数列夹在两个同极限数列之间。"
        yield "\n[[PREREQ]] 数列极限 | 单调有界"

    monkeypatch.setattr(btw_service, "stream", flaky_502_stream)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)

    app = FastAPI()
    app.include_router(btw_router, prefix="/api/chat")
    client = TestClient(app)

    resp = client.post(
        "/api/chat/btw/stream",
        json={"question": "夹逼准则怎么理解？", "language": "zh"},
    )
    assert resp.status_code == 200
    events = _parse_sse(resp.text)
    assert stream_attempts == 2
    assert sleep_delays == [pytest.approx(0.6)]
    done_ev = [data for name, data in events if name == "done"][0]
    assert done_ev["status"] == "ok"
    assert done_ev["answer"].count("夹逼准则") == 1

    # Case E: /btw/stream mid-stream ConnectionResetError AFTER visible output ->
    # MUST NOT retry/duplicate and MUST preserve already streamed canvas content!
    sleep_delays.clear()
    midstream_attempts = 0

    async def midstream_reset_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        nonlocal midstream_attempts
        midstream_attempts += 1
        yield "第一段已经稳定输出的内容。"
        raise ConnectionResetError("Connection reset by peer")

    monkeypatch.setattr(btw_service, "stream", midstream_reset_stream)
    resp_mid = client.post(
        "/api/chat/btw/stream",
        json={"question": "拉格朗日中值定理？", "language": "zh"},
    )
    assert resp_mid.status_code == 200
    mid_events = _parse_sse(resp_mid.text)
    assert midstream_attempts == 1  # NEVER retried after first token!
    assert sleep_delays == []
    deltas = [data["text"] for name, data in mid_events if name == "delta"]
    assert "".join(deltas) == "第一段已经稳定输出的内容。"
    err_ev = [data for name, data in mid_events if name == "error"][0]
    assert err_ev["partial_preserved"] is True
    assert "第一段已经稳定输出的内容。" in err_ev["preserved_answer"]

    # Case F: Transport error pre-first-token retries once
    sleep_delays.clear()
    transport_attempts = 0

    async def transport_flaky_complete(*args: Any, **kwargs: Any) -> str:
        nonlocal transport_attempts
        transport_attempts += 1
        if transport_attempts == 1:
            raise LLMProviderTransportError("Remote protocol error")
        return "Recovered after transport reset."

    monkeypatch.setattr(btw_service, "complete", transport_flaky_complete)
    res_transport = await btw_service.answer_btw_question(question="Test reset", language="en")
    assert res_transport["status"] == "ok"
    assert transport_attempts == 2


def test_weak_model_degradation_matrix_and_iron_rule_4_reasoning_effort_never_downgraded() -> None:
    # 1. TIER_HIGH frontier models: no degradation on complex matrix scaffold or HTML diagram
    high_matrix = resolve_weak_model_degradation(
        SCENE_MATRIX_SCAFFOLD,
        binding="openai",
        model="gpt-5",
        requested_reasoning_effort="high",
    )
    assert high_matrix.tier == TIER_HIGH
    assert high_matrix.degraded is False
    assert high_matrix.policy.allow_nested_matrix_schema is True
    assert high_matrix.effective_reasoning_effort == "high"
    assert high_matrix.reasoning_effort_downgraded is False

    high_html = resolve_weak_model_degradation(
        SCENE_COMPLEX_HTML_DIAGRAM,
        binding="anthropic",
        model="claude-opus-4",
        requested_reasoning_effort="high",
    )
    assert high_html.tier == TIER_HIGH
    assert high_html.degraded is False
    assert high_html.policy.allow_custom_js is True
    assert high_html.policy.use_static_svg_template is False

    # 2. TIER_MID models: degrade to focused single-step scaffold & constrained SVG template
    mid_matrix = resolve_weak_model_degradation(
        SCENE_MATRIX_SCAFFOLD,
        binding="openai",
        model="gpt-4o-mini",
        requested_reasoning_effort="medium",
    )
    assert mid_matrix.tier == TIER_MID
    assert mid_matrix.degraded is True
    assert mid_matrix.policy.max_steps_per_turn == 1
    assert mid_matrix.policy.max_blanks_per_turn == 2
    assert mid_matrix.policy.allow_nested_matrix_schema is False
    assert mid_matrix.effective_reasoning_effort == "medium"
    assert mid_matrix.reasoning_effort_downgraded is False

    mid_html = resolve_weak_model_degradation(
        SCENE_COMPLEX_HTML_DIAGRAM,
        binding="deepseek",
        model="deepseek-v4-flash",
        requested_reasoning_effort="low",  # Mandatory thinking model MUST enforce >= medium!
    )
    assert mid_html.tier == TIER_MID
    assert mid_html.degraded is True
    assert mid_html.policy.use_static_svg_template is True
    assert mid_html.policy.allow_custom_js is False
    assert mid_html.is_reasoning_model is True
    assert mid_html.effective_reasoning_effort == "medium"
    assert mid_html.reasoning_effort_downgraded is False

    # 3. TIER_LOCAL_SMALL models: atomic 1-blank step & pure zero-JS static SVG template
    local_matrix = resolve_weak_model_degradation(
        SCENE_MATRIX_SCAFFOLD,
        binding="ollama",
        model="deepseek-r1:7b",
        base_url="http://127.0.0.1:11434/v1",
        requested_reasoning_effort="high",
    )
    assert local_matrix.tier == TIER_LOCAL_SMALL
    assert local_matrix.degraded is True
    assert local_matrix.policy.max_steps_per_turn == 1
    assert local_matrix.policy.max_blanks_per_turn == 1
    assert local_matrix.is_reasoning_model is True
    assert local_matrix.effective_reasoning_effort == "high"  # NEVER lowered!
    assert local_matrix.reasoning_effort_downgraded is False

    local_html = resolve_weak_model_degradation(
        SCENE_COMPLEX_HTML_DIAGRAM,
        binding="ollama",
        model="qwen3:8b",
        base_url="http://127.0.0.1:11434/v1",
        requested_reasoning_effort="medium",
    )
    assert local_html.tier == TIER_LOCAL_SMALL
    assert local_html.degraded is True
    assert local_html.policy.visual_mode == "static_svg_template"
    assert local_html.policy.allow_custom_js is False
    assert local_html.policy.max_interactive_controls == 0
    assert local_html.effective_reasoning_effort == "medium"

    # 4. Exhaustive Iron Rule 4 check across mandatory-thinking models and all effort inputs
    for model_name in ("gemini-4-pro", "deepseek-v4-pro", "deepseek-r1:7b", "o3-mini", "qwq-32b"):
        for req_effort in (None, "none", "minimal", "low", "medium", "high", "xhigh"):
            eff = enforce_reasoning_effort_invariant(
                req_effort, model=model_name, is_reasoning_model=True
            )
            eff_rank = reasoning_effort_rank(eff)
            assert eff_rank is not None and eff_rank >= reasoning_effort_rank("medium")
            req_rank = reasoning_effort_rank(req_effort)
            if req_rank is not None:
                assert eff_rank >= req_rank, f"Downgraded {model_name}: {req_effort} -> {eff}"

    # 5. Deterministic scaffold simplifier & static SVG template renderer
    complex_spec = {
        "problem_id": "mat_01",
        "steps": [
            {
                "step_id": "s1",
                "blanks": ["b1", "b2", "b3", "b4"],
                "matrix": [["1", "2"], ["3", "4"]],
            },
            {
                "step_id": "s2",
                "blanks": ["b5", "b6"],
            },
        ],
    }
    simplified_local = simplify_matrix_scaffold_spec(complex_spec, local_matrix)
    assert simplified_local["degraded"] is True
    assert len(simplified_local["steps"]) == 1
    assert len(simplified_local["steps"][0]["blanks"]) == 1
    assert "matrix" not in simplified_local["steps"][0]
    assert simplified_local["deferred_steps_count"] == 1
    assert simplified_local["deferred_blanks_count"] == 5

    svg_matrix = render_deterministic_static_svg_template(
        kind="matrix_grid",
        title="Matrix <script>alert(1)</script>",
        matrix_rows=[["a", "b"], ["c", "d"]],
        language="en",
    )
    assert svg_matrix.startswith("<svg ")
    assert "<script>" not in svg_matrix
    assert "&lt;script&gt;" in svg_matrix
    assert 'href="http' not in svg_matrix and 'src="http' not in svg_matrix and "https://" not in svg_matrix

    svg_curve = render_deterministic_static_svg_template(
        kind="coordinate_curve",
        title="Quadratic Curve",
        points=[(0, 0), (1, 1), (2, 4)],
        language="en",
    )
    assert "<polyline" in svg_curve
    assert "<script" not in svg_curve

    # Non-finite coordinates & empty matrix rows degrade safely without nan/inf
    svg_nan = render_deterministic_static_svg_template(
        kind="coordinate_curve",
        title="Noisy Points",
        points=[(0, 0), (float("nan"), 1), (2, float("inf")), (3, 9)],
        language="en",
    )
    assert "<polyline" in svg_nan
    assert "nan" not in svg_nan.lower() and "inf" not in svg_nan.lower()

    svg_all_nan = render_deterministic_static_svg_template(
        kind="coordinate_curve",
        title="Fallback Curve",
        points=[(float("nan"), 1), (float("inf"), 2)],
        language="en",
    )
    assert "<svg " in svg_all_nan
    assert "<polyline" not in svg_all_nan
    assert "nan" not in svg_all_nan.lower() and "inf" not in svg_all_nan.lower()

    svg_empty_matrix = render_deterministic_static_svg_template(
        kind="matrix_grid",
        title="Empty Matrix",
        matrix_rows=[[], []],
        language="en",
    )
    assert "<svg " in svg_empty_matrix


# ---------------------------------------------------------------------------
# 5. Adversarial Red-Team Regressions (PDF Routing, Job Tree Kill, Privacy,
#    Top-20 Subject Weighting, Chained /btw Errors & Rescue Mid-Stream Guard)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pdf_auto_routing_small_vs_large_bool_pages_and_job_grandchild_kill(
    tmp_path: Path,
) -> None:
    tiny_pdf = _make_minimal_multipage_pdf(tmp_path / "tiny2.pdf", ["Page 1", "Page 2"])
    tiny_res = await memory_reclaim.extract_pdf_pages_isolated_async(
        tiny_pdf,
        high_water_mb=4096.0,
    )
    assert tiny_res["mode"] == "inprocess"
    assert tiny_res["reason"] == "small_pdf_inprocess"
    assert tiny_res["page_count"] == 2

    # 30-page PDF with small batch_size=10 MUST still auto-isolate into ephemeral workers
    big_pdf = _make_minimal_multipage_pdf(
        tmp_path / "big30.pdf", [f"Textbook page {i}" for i in range(1, 31)]
    )
    big_res = await memory_reclaim.extract_pdf_pages_isolated_async(
        big_pdf,
        batch_size=10,
        high_water_mb=4096.0,
    )
    assert big_res["mode"] == "ephemeral_subprocess"
    assert big_res["reason"] == "large_pdf_page_count"
    assert big_res["batches"] == 3
    assert len(big_res["pages"]) == 30
    assert all(pid != os.getpid() for pid in big_res["worker_pids"])

    # Boolean True in page_numbers must NOT be coerced to page 1
    bool_res = await memory_reclaim.extract_pdf_pages_isolated_async(
        tiny_pdf,
        page_numbers=[True, 2],  # type: ignore[list-item]
        force_subprocess=True,
    )
    assert list(bool_res["pages"].keys()) == [2]

    # Verify Windows Job Object terminates spawned grandchild processes atomically
    if sys.platform == "win32":
        pid_file = tmp_path / "grandchild.pid"
        child_script = (
            "import subprocess, sys, time; "
            "gc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
            f"open({str(pid_file)!r}, 'w', encoding='utf-8').write(str(gc.pid)); "
            "time.sleep(30)"
        )
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            child_script,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        job = WindowsJobObject()
        try:
            assert job.assign_pid(proc.pid) is True
            for _ in range(50):
                if pid_file.is_file() and pid_file.read_text(encoding="utf-8").strip():
                    break
                await asyncio.sleep(0.1)
            gc_pid = int(pid_file.read_text(encoding="utf-8").strip())
            assert job.terminate(1) is True
            await asyncio.wait_for(proc.wait(), timeout=3.0)
        finally:
            job.close()
        await asyncio.sleep(0.25)
        chk = subprocess.run(
            ["tasklist", "/FI", f"PID eq {gc_pid}", "/NH"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert str(gc_pid) not in chk.stdout


def test_top20_ranking_honors_internal_subject_and_kp_ids_with_display_kc_labels() -> None:
    from deeptutor.services.practice.exporter import rank_frequent_mistakes

    rows_with_underscore = [
        {"id": 10, "lapses": 2, "kc_tag": "链式法则", "_knowledge_point_id": "u_calc.u02.chain", "_subject_id": "u_calc"},
        {"id": 11, "lapses": 2, "kc_tag": "矩阵乘法", "_knowledge_point_id": "u_linalg.u01.mul", "_subject_id": "u_linalg"},
        {"id": 12, "lapses": 2, "kc_tag": "特征值", "_knowledge_point_id": "u_linalg.u02.eig", "_subject_id": "u_linalg"},
        {"id": 13, "lapses": 2, "kc_tag": "行列式", "_knowledge_point_id": "u_linalg.u03.det", "_subject_id": "u_linalg"},
        {"id": 14, "lapses": 2, "kc_tag": "矩阵秩", "_knowledge_point_id": "u_linalg.u04.rank", "_subject_id": "u_linalg"},
    ]
    ranked = rank_frequent_mistakes(rows_with_underscore, now_ts=1_750_000_000.0)
    score_by_id = {r["id"]: r["frequency_score"] for r in ranked}
    # u_linalg has 4 mistakes vs u_calc's 1 mistake, so u_linalg items must score higher
    assert score_by_id[11] > score_by_id[10]
    assert ranked[-1]["id"] == 10
    assert "_subject_id" not in ranked[0]
    assert "_knowledge_point_id" not in ranked[0]


def test_adversarial_privacy_scrub_and_cross_row_isolation(tmp_path: Path) -> None:
    adversarial_cases = [
        (r"\\my-laptop\Users\alice_secret\exam.pdf", "alice_secret"),
        ("/mnt/c/Users/alice_secret/Desktop/exam.pdf", "alice_secret"),
        ("/c/Users/alice_secret/Desktop/exam.pdf", "alice_secret"),
        ("file://C:/Users/alice_secret/exam.pdf", "alice_secret"),
        (r"C:\Users\Alice Secret\Desktop\exam.pdf", "Secret"),
        ("/Users/Alice Secret/Desktop/exam.pdf", "Secret"),
        (r"C:\Users\张三\Desktop\考试.pdf", "张三"),
        ("alice@example.com_backup", "alice@example.com"),
        ("contact alice&#64;university.edu now", "university.edu"),
        ("https://example.com/?email=alice%40university.edu", "alice%40university.edu"),
        ("http://192.168.1.10:8001/pocket?token=secret_lan_tok_999", "secret_lan_tok_999"),
        ("Server 127.0.0.1 bound", "127.0.0.1"),
        ("[::1]:8001/api?token=secret12345", "[::1]:8001"),
        ("hf_AbCdEfGhIjKlMnOpQrStUvWxYz123456", "hf_AbCd"),
        ("gsk_AbCdEfGhIjKlMnOpQrStUvWxYz123456", "gsk_AbCd"),
        ("Authorization: Basic dXNlcjpwYXNzd29yZDEyMw==", "dXNlcjp"),
        (r"C:\\\\Users\\\\alice_secret\\\\hw.pdf", "alice_secret"),
    ]
    for payload, forbidden in adversarial_cases:
        cleaned = scrub_export_privacy(payload)
        assert forbidden not in cleaned, f"{forbidden!r} leaked in {cleaned!r} (from {payload!r})"
    assert scrub_export_privacy("file://C:/Users/alice_secret/exam.pdf") == "exam.pdf"

    # Zero false positives on legitimate math & prose
    preserved_samples = [
        r"Price $10 and $5.50",
        r"$$\begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix}$$",
        r"$P(A \mid B) = \frac{P(A \cap B)}{P(B)}$",
        r"Compute $A @ B$ where $x_1 = 2$",
        "Basic calculus and localhost concepts",
    ]
    for sample in preserved_samples:
        assert scrub_export_privacy(sample) == sample

    # ReDoS timing guard on long space-heavy path-like text
    t0 = time.perf_counter()
    scrub_export_privacy("C:\\Users\\" + ("a b " * 2500))
    assert (time.perf_counter() - t0) < 0.25

    # Cross-row PII union, sync_key user_* rejection, nested URL scrub & HTML base64 stripping
    png = _make_png_data_url()
    rows = [
        {
            "id": 901,
            "username": "alice_secret_name",
            "question": f"Q1 plot ![C:\\Users\\alice_secret_name\\p.png]({png})",
            "correct_answer": "1",
            "sync_key": "user_secret_123456",
        },
        {
            "id": 902,
            "email": "bob@school.org",
            "question": "Q2 references alice_secret_name directly",
            "correct_answer": "2",
            "user_answer_images": [
                {
                    "url": "http://127.0.0.1:8001/files/attachments/s/a/b.png?token=tok999",
                    "filename": "C:\\Users\\alice_secret_name\\hand.png",
                }
            ],
        },
    ]
    ws_dump = json.dumps(sanitize_worksheet_export_rows(rows), ensure_ascii=False)
    for leak in ("alice_secret_name", "bob@school.org", "user_secret_123456", "127.0.0.1", "tok999"):
        assert leak not in ws_dump

    apkg_bytes = build_apkg_bytes(rows)
    with zipfile.ZipFile(io.BytesIO(apkg_bytes), "r") as zf:
        anki_bytes = zf.read("collection.anki2")
    db_file = tmp_path / "cross_row.anki2"
    db_file.write_bytes(anki_bytes)
    with closing(sqlite3.connect(db_file)) as conn:
        notes_dump = str(conn.execute("SELECT guid, tags, flds, sfld FROM notes").fetchall())
    for leak in ("alice_secret_name", "bob@school.org", "user_secret_123456", "127.0.0.1", "tok999"):
        assert leak not in notes_dump

    blank_html = build_blank_self_test_html(rows, language="en")
    assert "data:image/png;base64," not in blank_html
    assert "alice_secret_name" not in blank_html


@pytest.mark.asyncio
async def test_btw_chained_api_connection_error_retry_and_rescue_midstream_preserve(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleep_delays: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleep_delays.append(delay)

    monkeypatch.setattr(btw_service.asyncio, "sleep", fake_sleep)

    class APIConnectionError(Exception):
        pass

    attempts = 0

    async def chained_conn_complete(*args: Any, **kwargs: Any) -> str:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            err = APIConnectionError("Connection error.")
            err.__cause__ = ConnectionResetError("Connection reset by peer")
            raise err
        return "Recovered from chained APIConnectionError."

    monkeypatch.setattr(btw_service, "complete", chained_conn_complete)
    res = await btw_service.answer_btw_question(question="What is a limit?", language="en")
    assert res["status"] == "ok"
    assert attempts == 2
    assert sleep_delays == [pytest.approx(0.6)]

    # Reasoning-headroom rescue stream failing mid-stream MUST preserve streamed partial output
    rescue_calls = 0

    async def rescue_midstream_fail(*args: Any, **kwargs: Any):
        nonlocal rescue_calls
        rescue_calls += 1
        if rescue_calls == 1:
            yield "<think>long reasoning only</think>"
            return
        yield "Partial rescued explanation."
        raise ConnectionResetError("peer reset mid-rescue")

    monkeypatch.setattr(btw_service, "stream", rescue_midstream_fail)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)
    events = [ev async for ev in btw_service.stream_btw_question(question="Explain MVT", language="en")]
    assert rescue_calls == 2
    err_evs = [ev["data"] for ev in events if ev["event"] == "error"]
    assert len(err_evs) == 1
    assert err_evs[0]["partial_preserved"] is True
    assert "Partial rescued explanation." in err_evs[0]["preserved_answer"]


def test_anki_connect_route_does_not_crash_on_missing_taxonomy_attrs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "ac.db"
    store = SQLiteSessionStore(db_path)
    monkeypatch.setattr(
        "deeptutor.api.routers.practice.ecosystem_routes.get_sqlite_session_store",
        lambda: store,
    )
    monkeypatch.setattr(
        "deeptutor.api.routers.practice.ecosystem_routes._assert_local_ecosystem_admin",
        lambda: None,
    )
    monkeypatch.setattr(
        "deeptutor.services.practice.exporter.push_to_anki_connect",
        lambda rows, **kwargs: {
            "added": len(rows),
            "pushed": len(rows),
            "duplicates_or_skipped": 0,
            "total": len(rows),
            "deck_name": kwargs.get("deck_name", "Lucern"),
        },
    )
    app = FastAPI()
    app.include_router(practice_eco_router, prefix="/api/question-notebook/practice")
    client = TestClient(app)
    resp = client.post(
        "/api/question-notebook/practice/export/anki-connect",
        json={"scope": "mistakes"},
    )
    assert resp.status_code == 200
    assert resp.json()["total"] == 0


def test_host_path_scrub_never_corrupts_adjacent_prose_or_latex_math() -> None:
    """Host path scrubbing must never consume adjacent prose, divisions, or LaTeX formulas."""
    collision_cases = [
        # Exact 6 review collision cases
        (
            r"From C:\Users\alice\hw.pdf compute $x/y = 3$ and price $10",
            r"From hw.pdf compute $x/y = 3$ and price $10",
        ),
        (
            "Refer to /Users/alice/ch1.pdf where $x/y = 2$",
            "Refer to ch1.pdf where $x/y = 2$",
        ),
        (
            r"Path C:\Users\Alice Secret\Desktop\exam.pdf has formula $a/b = 2$ and price $10",
            r"Path exam.pdf has formula $a/b = 2$ and price $10",
        ),
        (
            "Check /Users/Alice Secret/Desktop/hw1.pdf then solve $x/2 = 5$",
            "Check hw1.pdf then solve $x/2 = 5$",
        ),
        (
            r"From C:\Users\alice\exam.pdf (note: a/b = 1)",
            r"From exam.pdf (note: a/b = 1)",
        ),
        (
            r"From C:\Users\alice\exam.pdf solve $\frac{1}{2} + \frac{3}{4}$",
            r"From exam.pdf solve $\frac{1}{2} + \frac{3}{4}$",
        ),
        # Additional multi-path, directory-without-extension, UNC/WSL/file:// & CJK collisions
        (
            r"Compare C:\Users\alice\a.pdf and C:\Users\bob\b.pdf",
            r"Compare a.pdf and b.pdf",
        ),
        (
            "Compare /Users/alice/a.pdf and /Users/bob/b.pdf",
            "Compare a.pdf and b.pdf",
        ),
        (
            "See /Users/alice/docs and compute a/b = 2",
            "See docs and compute a/b = 2",
        ),
        (
            "See /Users/alice/Desktop and/or Documents",
            "See Desktop and/or Documents",
        ),
        (
            "See /Users/alice/Desktop Input/Output",
            "See Desktop Input/Output",
        ),
        (
            "See /Users/alice where a/b = 2",
            "See [local-path] where a/b = 2",
        ),
        (
            r"From C:\Users\alice\Desktop solve \frac{1}{2}",
            r"From Desktop solve \frac{1}{2}",
        ),
        (
            "参考 /Users/alice/docs 计算 a/b = 2",
            "参考 docs 计算 a/b = 2",
        ),
        (
            r"\\my-laptop\Users\Alice Secret\Desktop\exam.pdf solve $\frac{1}{2}$",
            r"exam.pdf solve $\frac{1}{2}$",
        ),
        (
            r"/mnt/c/Users/Alice Secret/Desktop/exam.pdf where $x/y = 2$",
            r"exam.pdf where $x/y = 2$",
        ),
        (
            r"file://C:/Users/Alice Secret/Desktop/exam.pdf where $x/y = 2$",
            r"exam.pdf where $x/y = 2$",
        ),
        (
            r"C:\\\\Users\\\\alice_secret\\\\hw.pdf compute $x/y = 3$",
            r"hw.pdf compute $x/y = 3$",
        ),
        (
            r"C:\Users\Alice Secret\My Documents\exam.pdf",
            "exam.pdf",
        ),
        (
            r"From C:\Users\alice\hw.pdf$x/y = 3$",
            r"From hw.pdf$x/y = 3$",
        ),
    ]
    for raw, expected in collision_cases:
        assert scrub_export_privacy(raw) == expected

    # Verify end-to-end Anki MathJax rendering keeps formulas and $10 intact
    html_div = markdown_to_anki_html(
        r"From C:\Users\alice\hw.pdf compute $x/y = 3$ and price $10"
    )
    assert "alice" not in html_div.lower()
    assert r"\(x/y = 3\)" in html_div
    assert "$10" in html_div

    html_frac = markdown_to_anki_html(
        r"From C:\Users\alice\exam.pdf solve $\frac{1}{2} + \frac{3}{4}$"
    )
    assert "alice" not in html_frac.lower()
    assert r"\(\frac{1}{2} + \frac{3}{4}\)" in html_frac


@pytest.mark.asyncio
async def test_db_loaded_exports_scrub_active_current_user_across_all_channels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DB-loaded rows omit owner_id/username columns; active CurrentUser must still be scrubbed everywhere."""
    from deeptutor.multi_user.context import reset_current_user, set_current_user
    from deeptutor.multi_user.models import CurrentUser, UserScope
    from deeptutor.services.practice.exporter import push_to_anki_connect

    db_path = tmp_path / "active_user_export.db"
    store = SQLiteSessionStore(db_path)

    active_username = "zhang_wei_private"
    active_uid = "98a7bc12ef"
    await store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": f"import_{active_username}",
                "question_id": "q_auth_scrub_1",
                "question": (
                    f"Prepared by {active_username} (id {active_uid}): "
                    r"compute $x/y = 2$ costing $10."
                ),
                "question_type": "single_choice",
                "options": {
                    "A": f"{active_username} option A ($x/y = 2$)",
                    "B": f"id {active_uid} option B ($10)",
                },
                "correct_answer": f"$x/y = 2$ (verified by {active_username})",
                "explanation": f"Owned by {active_username}, account {active_uid}.",
                "is_correct": False,
                "result": "wrong",
                "source": f"notes/{active_username}",
                "material_id": "mat_priv_1",
                "material_title": f"{active_username} Calculus Notes",
                "section_id": "5",
                "section_title": f"p.5 {active_uid}",
                "knowledge_point_id": f"calc.{active_username}",
            }
        ],
    )

    user = CurrentUser(
        id=active_uid,
        username=active_username,
        role="student",
        scope=UserScope(kind="user", user_id=active_uid, root=tmp_path / "user_root"),
    )
    tok = set_current_user(user)
    try:
        rows = load_export_rows(db_path, scope="all", allowed_material_ids={"mat_priv_1"})
        # Confirm DB-loaded rows indeed lack explicit owner_id/username columns
        assert len(rows) == 1
        assert "owner_id" not in rows[0]
        assert "username" not in rows[0]

        # 1. .apkg SQLite + media
        apkg_bytes = build_apkg_bytes(rows, deck_name=f"Lucern::{active_username}")
        with zipfile.ZipFile(io.BytesIO(apkg_bytes), "r") as zf:
            anki_bytes = zf.read("collection.anki2")
            media_raw = zf.read("media").decode("utf-8")
        anki_file = tmp_path / "active_user.anki2"
        anki_file.write_bytes(anki_bytes)
        with closing(sqlite3.connect(anki_file)) as conn:
            apkg_dump = (
                media_raw
                + "\n"
                + json.dumps(conn.execute("SELECT * FROM col").fetchall(), ensure_ascii=False)
                + "\n"
                + json.dumps(conn.execute("SELECT * FROM notes").fetchall(), ensure_ascii=False)
                + "\n"
                + json.dumps(conn.execute("SELECT * FROM cards").fetchall(), ensure_ascii=False)
            )

        # 2. Markdown, CSV, Worksheet JSON, Blank Self-Test HTML & MD, Top-20 bundle
        md = build_markdown_export(rows, title=f"Notes for {active_username}")
        csv_out = build_csv_export(rows)
        ws_json = json.dumps(sanitize_worksheet_export_rows(rows), ensure_ascii=False)
        blank_html = build_blank_self_test_html(
            rows, title=f"Sheet {active_username} {active_uid}", language="en"
        )
        blank_md = build_blank_self_test_markdown(
            rows, title=f"Sheet {active_username} {active_uid}", language="en"
        )
        top20_pkg = build_top20_frequent_worksheet_export(
            db_path,
            title=f"Redo {active_username} {active_uid}",
            language="en",
            allowed_material_ids={"mat_priv_1"},
        )
        top20_dump = json.dumps(top20_pkg, ensure_ascii=False)

        # 3. AnkiConnect RPC payload
        captured_rpc: list[dict[str, Any]] = []

        class _FakeResp:
            def __init__(self, body: bytes) -> None:
                self._body = body

            def read(self) -> bytes:
                return self._body

            def __enter__(self) -> _FakeResp:
                return self

            def __exit__(self, *args: Any) -> bool:
                return False

        class _FakeOpener:
            def open(self, req: Any, timeout: float = 4.0) -> _FakeResp:
                payload = json.loads(req.data.decode("utf-8"))
                captured_rpc.append(payload)
                if payload["action"] == "addNotes":
                    return _FakeResp(json.dumps({"result": [101], "error": None}).encode("utf-8"))
                return _FakeResp(json.dumps({"result": 1, "error": None}).encode("utf-8"))

        monkeypatch.setattr("urllib.request.build_opener", lambda *a, **kw: _FakeOpener())
        push_to_anki_connect(rows, deck_name=f"Lucern::{active_username}")
        anki_connect_dump = json.dumps(captured_rpc, ensure_ascii=False)

        # 4. notes/anki_export.render_anki_export
        tsv = render_anki_export(
            [
                {
                    "front": f"Card by {active_username} ({active_uid}) $10",
                    "back": f"Answer $x/y = 2$ for {active_username}",
                    "page_title": f"{active_username} Deck",
                    "card_id": "flash:active-user",
                }
            ]
        )

        for channel, dump in (
            ("apkg", apkg_dump),
            ("markdown", md),
            ("csv", csv_out),
            ("worksheet_json", ws_json),
            ("blank_html", blank_html),
            ("blank_md", blank_md),
            ("top20_pkg", top20_dump),
            ("anki_connect", anki_connect_dump),
            ("anki_tsv", tsv),
        ):
            assert active_username not in dump, f"Active username leaked in {channel}!"
            assert active_uid not in dump, f"Active user id leaked in {channel}!"
            assert "$10" in dump, f"Price $10 damaged in {channel}!"
    finally:
        reset_current_user(tok)

    # Generic stopwords (local, local-admin, admin) and short (< 4 char) IDs must NOT be redacted!
    for generic_id, generic_name in (("local-admin", "local"), ("u12", "bob"), ("admin", "usr")):
        generic_user = CurrentUser(
            id=generic_id,
            username=generic_name,
            role="admin",
            scope=UserScope(kind="admin", user_id=generic_id, root=tmp_path / "admin_root"),
        )
        gtok = set_current_user(generic_user)
        try:
            sample = [
                {
                    "id": 77,
                    "question": "A local admin and bob check local-admin policy with u12 ($10).",
                    "correct_answer": "local",
                    "explanation": "Keep bob and local intact.",
                }
            ]
            md_generic = build_markdown_export(sample, title="Local Admin Notes")
            assert "local-admin" in md_generic
            assert "bob" in md_generic
            assert "u12" in md_generic
            assert "[redacted-account]" not in md_generic
        finally:
            reset_current_user(gtok)


@pytest.mark.asyncio
async def test_pure_math_child_stdout_shielding_and_last_json_frame_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Stray stdout output before/around the child JSON frame must not corrupt result or peak RSS."""
    import deeptutor.core.pure_math_sandbox as pms

    # 1. Direct unit test of _child_main_from_stdin stdout shielding + restoration
    orig_out = io.StringIO()
    err_buf = io.StringIO()
    fake_in = io.StringIO(
        json.dumps({"code": "print(6 * 7)", "stdin": "", "timeout_s": 5.0, "max_output_chars": 4096})
    )

    real_exec = pms._execute_verified_code_sync

    def _noisy_exec(*args: Any, **kwargs: Any) -> pms.PureMathExecOutcome:
        # Simulate a C/Python library writing to sys.stdout outside user print capture
        sys.stdout.write("STRAY_LIBRARY_STDOUT_NOISE\n")
        return real_exec(*args, **kwargs)

    monkeypatch.setattr(sys, "stdin", fake_in)
    monkeypatch.setattr(sys, "stdout", orig_out)
    monkeypatch.setattr(sys, "stderr", err_buf)
    monkeypatch.setattr(pms, "_execute_verified_code_sync", _noisy_exec)

    pms._child_main_from_stdin()
    assert sys.stdout is orig_out  # Restored cleanly in finally!
    assert "STRAY_LIBRARY_STDOUT_NOISE" in err_buf.getvalue()
    assert "STRAY_LIBRARY_STDOUT_NOISE" not in orig_out.getvalue()
    frame = json.loads(orig_out.getvalue().strip())
    assert frame["exit_code"] == 0
    assert frame["stdout"].strip() == "42"
    assert isinstance(frame["child_peak_rss_bytes"], int)

    # 2. _parse_child_json_frame tolerates stray leading/trailing lines & non-protocol dicts
    noisy_stdout = (
        "OpenBLAS WARNING - could not determine L2 cache size\n"
        '{"unrelated": "debug_log"}\n'
        '{"stdout": "99\\n", "stderr": "", "exit_code": 0, "timed_out": false, '
        '"error": "", "child_peak_rss_bytes": 12345678}\n'
        "atexit cleanup notice\n"
    )
    parsed = pms._parse_child_json_frame(noisy_stdout)
    assert parsed is not None
    assert parsed["stdout"] == "99\n"
    assert parsed["exit_code"] == 0
    assert parsed["child_peak_rss_bytes"] == 12345678

    # 3. End-to-end run_pure_math_python_async recovers structured result & RSS despite stray stdout
    class _StrayStdoutProc:
        pid = 0
        returncode = 0

        async def communicate(self, input: bytes | None = None) -> tuple[bytes, bytes]:
            payload = (
                b"Native BLAS banner without trailing newline\n"
                b'{"stdout": "x**3/3\\n", "stderr": "", "exit_code": 0, '
                b'"timed_out": false, "error": "", "child_peak_rss_bytes": 24681012}\n'
            )
            return payload, b""

    async def _fake_spawn(*args: Any, **kwargs: Any) -> _StrayStdoutProc:
        return _StrayStdoutProc()

    monkeypatch.setattr(pms.asyncio, "create_subprocess_exec", _fake_spawn)
    outcome = await run_pure_math_python_async("print(1 + 1)", timeout_s=5.0)
    assert outcome.exit_code == 0
    assert outcome.stdout == "x**3/3\n"
    assert outcome.child_peak_rss_bytes == 24681012
    assert outcome.mode == "builtin_pure_math_subprocess"


def test_privacy_scrub_protects_latex_macros_markers_longest_first_and_direct_anki_helpers(
    tmp_path: Path,
) -> None:
    """extra_redactions / active CurrentUser must never break LaTeX macros or redaction markers."""
    from deeptutor.multi_user.context import reset_current_user, set_current_user
    from deeptutor.multi_user.models import CurrentUser, UserScope
    from deeptutor.notes.anki_export import deck_name, note_tags

    # 1. Pure ASCII-alpha usernames matching LaTeX macros or marker words never corrupt math/markers
    for tok_name in ("frac", "sqrt", "alpha", "cdot", "text", "account", "redacted"):
        raw = rf"Compute $\frac{{1}}{{2}} + \sqrt{{4}} + \alpha \cdot x$ for {tok_name} (alice@example.com)"
        cleaned = scrub_export_privacy(raw, extra_redactions=(tok_name,))
        assert r"\frac{1}{2}" in cleaned
        assert r"\sqrt{4}" in cleaned
        assert r"\alpha \cdot x" in cleaned
        assert "[redacted-email]" in cleaned
        assert "[[redacted" not in cleaned
        if tok_name not in ("account", "redacted"):
            assert f"for [redacted-account]" in cleaned

    # 2. Longest-first ordering prevents partial suffix leak on hyphenated/compound IDs
    assert (
        scrub_export_privacy(
            "Owner alice-chen-2026 uploaded file by alice",
            extra_redactions=("alice", "alice-chen-2026"),
        )
        == "Owner [redacted-account] uploaded file by [redacted-account]"
    )

    # 3. CJK username scrubbing preserves LaTeX
    assert (
        scrub_export_privacy(r"这是张伟同学的错题，求$\frac{1}{2}$", extra_redactions=("张伟同学",))
        == r"这是[redacted-account]的错题，求$\frac{1}{2}$"
    )

    # 4. Active CurrentUser named 'frac' preserves MathJax \frac across .apkg/MD/CSV/JSON
    frac_user = CurrentUser(
        id="usr_frac_9876",
        username="frac",
        role="student",
        scope=UserScope(kind="user", user_id="usr_frac_9876", root=tmp_path / "u_frac"),
    )
    tok = set_current_user(frac_user)
    try:
        row = {
            "id": 301,
            "question": r"From C:\Users\alice\hw.pdf solve $\frac{1}{2} + x/y = 3$ ($10) for frac",
            "options": {"A": r"$\frac{1}{2}$", "B": "$10"},
            "correct_answer": r"$\frac{1}{2}$",
            "explanation": r"从/Users/alice/hw.pdf计算x/y=2，账号 usr_frac_9876",
            "kc_tag": "math.fractions",
            "citation": r"C:\Users\alice\book.pdf",
            "lapses": 3,
            "is_mistake": True,
        }
        apkg_bytes = build_apkg_bytes([row], deck_name=r"C:\Users\alice\Deck::frac")
        with zipfile.ZipFile(io.BytesIO(apkg_bytes), "r") as zf:
            db_bytes = zf.read("collection.anki2")
        anki_file = tmp_path / "frac_user.anki2"
        anki_file.write_bytes(db_bytes)
        with closing(sqlite3.connect(anki_file)) as conn:
            flds = conn.execute("SELECT flds FROM notes").fetchone()[0]
        assert r"\(\frac{1}{2} + x/y = 3\)" in flds
        assert "从hw.pdf计算x/y=2" in flds
        assert "usr_frac_9876" not in flds
        assert "alice" not in flds.lower()
        assert "$10" in flds

        md = build_markdown_export([row])
        csv_out = build_csv_export([row])
        ws_json = json.dumps(sanitize_worksheet_export_rows([row]), ensure_ascii=False)
        for out in (md, csv_out, ws_json):
            assert "frac{1}{2}" in out
            assert "[redacted-account]{1}{2}" not in out
            assert "从hw.pdf计算x/y=2" in out
            assert "usr_frac_9876" not in out
            assert "$10" in out
    finally:
        reset_current_user(tok)

    # 5. Direct anki_export helpers (deck_name, note_tags, markdown_to_anki_html) scrub active CurrentUser
    priv_user = CurrentUser(
        id="usr_direct_5555",
        username="alice_secret_99",
        role="student",
        scope=UserScope(kind="user", user_id="usr_direct_5555", root=tmp_path / "u_direct"),
    )
    tok2 = set_current_user(priv_user)
    try:
        assert "alice_secret_99" not in deck_name("alice_secret_99 Calculus")
        assert "alice_secret_99" not in note_tags("alice_secret_99 Calculus")
        rendered = markdown_to_anki_html("Note by alice_secret_99: $x/y = 2$")
        assert "alice_secret_99" not in rendered
        assert r"\(x/y = 2\)" in rendered
    finally:
        reset_current_user(tok2)


def test_host_path_scrub_cjk_attached_prose_spaced_titles_parens_and_json_quotes() -> None:
    """Host path scrubbing handles CJK-attached prose, spaced initials/parens, and JSON escaped quotes."""
    cases = [
        # CJK prose immediately attached without space
        (r"从/Users/alice/hw.pdf计算x/y=2", r"从hw.pdf计算x/y=2"),
        (r"见C:\Users\alice\Desktop\exam.pdf里的\alpha和\beta", r"见exam.pdf里的\alpha和\beta"),
        (r"从C:\Users\alice\hw.pdf求解\frac{1}{2}", r"从hw.pdf求解\frac{1}{2}"),
        (r"来自/Users/alice/notes.md的题目，求$x/y=2$", r"来自notes.md的题目，求$x/y=2$"),
        (r"打开C:\Users\alice\Desktop\math.pdf查看公式a/b=3和$10", r"打开math.pdf查看公式a/b=3和$10"),
        (r"用户/Users/alice的笔记", r"用户[local-path]的笔记"),
        (r"路径C:\Users\alice\Desktop\数学 笔记\第1章.pdf求x/y=2", r"路径第1章.pdf求x/y=2"),
        (r"C:\Users\alice的目录\hw.pdf", "hw.pdf"),
        # Spaced directory bridging must never eat prose ratios or LaTeX
        ("From /Users/alice take Velocity/Time = 2", "From [local-path] take Velocity/Time = 2"),
        ("See /Users/alice miles/hour = 60", "See [local-path] miles/hour = 60"),
        (r"Check C:\Users\alice\work graph SetA\SetB", r"Check work graph SetA\SetB"),
        (r"Check C:\Users\alice alpha\beta", r"Check [local-path] alpha\beta"),
        ("From /Users/alice a/b c/d", "From [local-path] a/b c/d"),
        (r"From C:\Users\alice\hw.pdf\frac{1}{2}", r"From hw.pdf\frac{1}{2}"),
        (r"From C:\Users\alice\hw.pdf. Then a/b = 2", r"From hw.pdf. Then a/b = 2"),
        (r"From C:\Users\alice\hw.pdf\\x/y = 2", r"From hw.pdf\\x/y = 2"),
        # Spaced usernames/folders with initials, titles, parentheses & chained spaces
        (r"C:\Users\J. Smith\Desktop\exam.pdf", "exam.pdf"),
        (r"C:\Users\Dr. Alice\Desktop\exam.pdf", "exam.pdf"),
        (r"C:\Users\Alice (Admin)\Desktop\exam.pdf", "exam.pdf"),
        (r"C:\Users\Alice Secret\my notes\exam.pdf", "exam.pdf"),
        ("/Users/Alice Secret/my notes/exam.pdf", "exam.pdf"),
        (r"C:\Users\alice\My Docs\subdir (v2)\sub2\exam.pdf", "exam.pdf"),
        (r"C:\Users\alice\Program Files (x86)\tool.exe", "tool.exe"),
        (r"See C:\Users\alice\work (Note) and x/y = 2", r"See work (Note) and x/y = 2"),
        (r"See C:\Users\alice\work (x/y) = 2", r"See work (x/y) = 2"),
    ]
    for raw, expected in cases:
        assert scrub_export_privacy(raw) == expected

    # JSON escaped quotes after trailing Windows backslash must remain valid JSON
    raw_json_trailing = json.dumps({"path": "C:\\Users\\alice\\"})
    assert json.loads(scrub_export_privacy(raw_json_trailing)) == {"path": "[local-path]"}
    raw_json_escaped_quote = json.dumps({"path": 'C:\\Users\\alice\\"'})
    assert json.loads(scrub_export_privacy(raw_json_escaped_quote)) == {"path": '[local-path]"'}


@pytest.mark.asyncio
async def test_child_frame_parsers_handle_same_line_noise_bogus_json_and_pdf_stdout_restore(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both pure-math and PDF worker framers tolerate same-line noise, bogus JSON, and restore stdout."""
    import deeptutor.core.pure_math_sandbox as pms
    import deeptutor.runtime.memory_reclaim as mr

    # 1. Pure-math parser ignores non-int exit_code, prefers tagged frame, and handles same-line prefix
    tagged_vs_stray = (
        'Native banner without newline{"stdout": "ok\\n", "stderr": "", "exit_code": 0, '
        '"timed_out": false, "error": "", "child_peak_rss_bytes": 556677, "_pure_math_frame": 1}\n'
        '{"exit_code": "bogus"}\n'
        '{"exit_code": 99}\n'
    )
    parsed_pm = pms._parse_child_json_frame(tagged_vs_stray)
    assert parsed_pm is not None
    assert parsed_pm["exit_code"] == 0
    assert parsed_pm["stdout"] == "ok\n"
    assert parsed_pm["child_peak_rss_bytes"] == 556677

    # End-to-end run_pure_math_python_async with same-line banner & trailing bogus JSON
    class _NoisySameLineProc:
        pid = 0
        returncode = 0

        async def communicate(self, input: bytes | None = None) -> tuple[bytes, bytes]:
            return tagged_vs_stray.encode("utf-8"), b""

    async def _fake_spawn(*args: Any, **kwargs: Any) -> _NoisySameLineProc:
        return _NoisySameLineProc()

    monkeypatch.setattr(pms.asyncio, "create_subprocess_exec", _fake_spawn)
    outcome = await run_pure_math_python_async("print(1 + 1)", timeout_s=5.0)
    assert outcome.exit_code == 0
    assert outcome.stdout == "ok\n"
    assert outcome.child_peak_rss_bytes == 556677

    # 2. PDF batch worker restores sys.stdout in finally and emits tagged frame resilient to noise
    orig_out = io.StringIO()
    err_buf = io.StringIO()
    monkeypatch.setattr(sys, "stdout", orig_out)
    monkeypatch.setattr(sys, "stderr", err_buf)
    monkeypatch.setattr(sys, "stdin", io.StringIO("invalid-json-payload"))
    mr._pdf_batch_worker_main_from_stdin()
    assert sys.stdout is orig_out
    raw_pdf_frame = orig_out.getvalue()
    parsed_pdf = mr._parse_pdf_worker_json_frame(
        "stray pdfium banner" + raw_pdf_frame + '\n{"ok": "bogus"}\n{"ok": true}\n'
    )
    assert parsed_pdf is not None
    assert parsed_pdf["ok"] is False
    assert parsed_pdf.get("_pdf_worker_frame") == 1
    assert "invalid payload" in parsed_pdf["error"]
